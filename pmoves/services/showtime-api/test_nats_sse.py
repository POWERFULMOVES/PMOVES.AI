"""Subscription tests for the Showtime NATS -> SSE bridge.

Regression guard: the A2UI NATS bridge publishes ``a2ui.render.v1.<surfaceId>``
for every render that names a surface and the bare ``a2ui.render.v1`` only when
it does not. Showtime subscribed the exact subject alone, so per-surface renders
never reached the SSE stream. These tests drive ``nats_event_generator`` against
an in-process fake NATS client (no network, no live service) and assert that
both subject forms are forwarded, each exactly once, and that subscriptions are
always released.
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest

# Make the service module importable in isolation (mirrors test_cors.py).
sys.path.insert(0, str(Path(__file__).parent))

import nats_sse  # noqa: E402


def _nats_match(pattern: str, subject: str) -> bool:
    """Independent reference matcher for the fake broker.

    Kept separate from ``nats_sse.subject_matches`` so the fake does not borrow
    the code under test to decide what gets delivered.
    """
    p, t = pattern.split("."), subject.split(".")
    if p[-1] == ">":
        return len(t) >= len(p) and all(a in ("*", b) for a, b in zip(p[:-1], t))
    return len(p) == len(t) and all(a in ("*", b) for a, b in zip(p, t))


def _envelope(surface_id: str = "", event_type: str = "updateComponents", payload=None) -> dict:
    """The shape ``A2UIEvent.to_nats_message`` emits (a2ui-nats-bridge/bridge.py)."""
    return {
        "version": "0.9",
        "source": "a2ui",
        "timestamp": "2026-12-01T05:10:00Z",
        "surface_id": surface_id,
        "event_type": event_type,
        "payload": payload if payload is not None else {"components": []},
    }


class _FakeMsg:
    def __init__(self, subject: str, data: bytes):
        self.subject = subject
        self.data = data


class _FakeSub:
    def __init__(self, subject, cb):
        self.subject = subject
        self.cb = cb
        self.unsubscribed = False

    async def unsubscribe(self):
        self.unsubscribed = True


class _FakeNATS:
    """Delivers one copy per matching subscription, as core NATS does."""

    instances: list["_FakeNATS"] = []
    # Test hooks: the subscribe call index that blocks until cancelled, or raises.
    block_on_subscribe: int | None = None
    fail_on_subscribe: int | None = None

    def __init__(self):
        self.subs: list[_FakeSub] = []
        self.subscribe_calls = 0
        self.is_connected = False
        self.drained = False
        self.closed_cb = None
        self.disconnected_cb = None
        self.blocked = asyncio.Event()
        _FakeNATS.instances.append(self)

    async def connect(self, url, disconnected_cb=None, closed_cb=None, **kwargs):
        self.disconnected_cb = disconnected_cb
        self.closed_cb = closed_cb
        self.is_connected = True

    async def subscribe(self, subject, cb):
        idx = self.subscribe_calls
        self.subscribe_calls += 1
        if idx == _FakeNATS.fail_on_subscribe:
            raise RuntimeError("subscribe refused")
        if idx == _FakeNATS.block_on_subscribe:
            self.blocked.set()
            await asyncio.Event().wait()  # until cancelled
        sub = _FakeSub(subject, cb)
        self.subs.append(sub)
        return sub

    async def publish(self, subject: str, payload: dict) -> int:
        delivered = 0
        for sub in self.subs:
            if _nats_match(sub.subject, subject):
                await sub.cb(_FakeMsg(subject, json.dumps(payload).encode()))
                delivered += 1
        return delivered

    async def fire_closed(self):
        self.is_connected = False
        if self.closed_cb is not None:
            await self.closed_cb()

    async def drain(self):
        self.drained = True
        self.is_connected = False


@pytest.fixture(autouse=True)
def _fake_nats(monkeypatch):
    _FakeNATS.instances.clear()
    _FakeNATS.block_on_subscribe = None
    _FakeNATS.fail_on_subscribe = None
    monkeypatch.setattr(nats_sse, "NATS", _FakeNATS)
    # Hermetic: the per-surface allowlist is opt-in and must not leak in from
    # the shell running the tests.
    monkeypatch.delenv(nats_sse.A2UI_SURFACES_ENV, raising=False)
    yield


async def _next(gen, timeout=2.0):
    return await asyncio.wait_for(gen.__anext__(), timeout)


def _event_name(frame: str) -> str:
    return frame.split("\n", 1)[0].removeprefix("event: ")


def _event_data(frame: str) -> dict:
    return json.loads(frame.split("data: ", 1)[1])


SENTINEL = "showtime.test.sentinel"


async def _events_until_sentinel(gen, nc, limit=10):
    """Publish a sentinel, then read events up to and excluding it.

    Reading a fixed boundary avoids timing out ``__anext__``: a timeout cancels
    the generator, which treats cancellation as shutdown and stops iterating.
    """
    await nc.publish(SENTINEL, {"sentinel": True})
    events = []
    for _ in range(limit):
        frame = await _next(gen)
        if frame.startswith(": keepalive"):
            continue
        if _event_name(frame) == SENTINEL:
            return events
        events.append(frame)
    raise AssertionError(f"sentinel not seen within {limit} events: {events}")


# --- subject matching -------------------------------------------------------


@pytest.mark.parametrize(
    "pattern,subject,expected",
    [
        ("a2ui.render.v1", "a2ui.render.v1", True),
        ("a2ui.render.v1", "a2ui.render.v1.surface-1", False),
        ("a2ui.render.v1.>", "a2ui.render.v1.surface-1", True),
        ("a2ui.render.v1.>", "a2ui.render.v1.surface-1.extra", True),
        # ``>`` needs at least one more token, so the two forms are disjoint.
        ("a2ui.render.v1.>", "a2ui.render.v1", False),
        ("a2ui.*.v1", "a2ui.render.v1", True),
        ("a2ui.*.v1", "a2ui.render.v2", False),
        # ``*`` is exactly one token, never zero.
        ("a.*", "a", False),
        ("a.*", "a.b", True),
        # A bare ``>`` matches any non-empty subject.
        (">", "a", True),
        (">", "a2ui.render.v1.surface-1", True),
        (">", "", False),
        ("ingest.>", "ingest.file.added.v1", True),
    ],
)
def test_subject_matches_follows_nats_wildcard_rules(pattern, subject, expected):
    assert nats_sse.subject_matches(pattern, subject) is expected


# The subject list main subscribes today; the empty-allowlist default must equal it.
MAIN_SSE_SUBJECTS = [
    "a2ui.render.v1",
    "geometry.cgp.v1",
    "geometry.packet.encoded.v1",
    "ingest.>",
    "botz.heartbeat.v1",
    "showtime.>",
]


def test_default_sse_subjects_are_exactly_main():
    assert nats_sse.SSE_SUBJECTS == MAIN_SSE_SUBJECTS
    assert nats_sse.stream_subjects("") == tuple(MAIN_SSE_SUBJECTS)
    assert nats_sse.stream_subjects() == tuple(MAIN_SSE_SUBJECTS)


def test_exact_subject_alone_misses_per_surface_renders():
    """Documents the original defect, which is still the default: without an
    allowlist, no subscribed pattern matches a per-surface render."""
    assert nats_sse._owning_pattern("a2ui.render.v1.darkxsides", nats_sse.stream_subjects("")) is None


# --- per-surface allowlist (SHOWTIME_A2UI_SURFACES) -------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, ()),
        ("", ()),
        (" , ,", ()),
        ("darkxsides", ("a2ui.render.v1.darkxsides",)),
        (" darkxsides , studio ", ("a2ui.render.v1.darkxsides", "a2ui.render.v1.studio")),
        ("studio,studio", ("a2ui.render.v1.studio",)),
        ("*", ("a2ui.render.v1.>",)),
        # ``*`` anywhere means every surface; ids beside it are redundant.
        ("darkxsides,*", ("a2ui.render.v1.>",)),
        # Not single subject tokens: skipped so a typo can never widen the scope.
        ("a.b", ()),
        ("a*", ()),
        (">", ()),
        ("dark xsides", ()),
        ("ok,a.>,good", ("a2ui.render.v1.ok", "a2ui.render.v1.good")),
    ],
)
def test_a2ui_surface_subjects_parsing(raw, expected):
    assert nats_sse.a2ui_surface_subjects(raw) == expected


@pytest.mark.parametrize(
    "raw,mode",
    [("", "off"), ("darkxsides,studio", "allowlist(2)"), ("*", "all")],
)
def test_a2ui_surface_mode_is_logged(monkeypatch, caplog, raw, mode):
    monkeypatch.setenv(nats_sse.A2UI_SURFACES_ENV, raw)
    with caplog.at_level("INFO", logger="showtime.nats_sse"):
        assert nats_sse.log_a2ui_surface_mode() == mode
    text = caplog.text
    assert "A2UI per-surface renders" in text
    if mode == "all":
        assert "ALL surfaces" in text


def _subscribed_after_connect(monkeypatch, raw):
    if raw is not None:
        monkeypatch.setenv(nats_sse.A2UI_SURFACES_ENV, raw)

    async def scenario():
        gen = nats_sse.nats_event_generator()
        connected = await _next(gen)
        nc = _FakeNATS.instances[-1]
        return gen, nc, connected

    return scenario


def test_empty_allowlist_subscribes_no_per_surface_subject(monkeypatch):
    async def run():
        gen, nc, connected = await _subscribed_after_connect(monkeypatch, None)()
        subscribed = [s.subject for s in nc.subs]
        delivered = await nc.publish("a2ui.render.v1.darkxsides", _envelope("darkxsides"))
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return subscribed, connected, delivered, events

    subscribed, connected, delivered, events = asyncio.run(run())
    assert subscribed == MAIN_SSE_SUBJECTS
    assert not any(s.startswith("a2ui.render.v1.") for s in subscribed)
    assert _event_data(connected)["subjects"] == MAIN_SSE_SUBJECTS
    assert delivered == 0
    assert events == []


def test_two_ids_subscribe_two_exact_subjects_and_drop_a_third_surface(monkeypatch):
    async def run():
        gen, nc, _ = await _subscribed_after_connect(monkeypatch, "darkxsides,studio")()
        subscribed = [s.subject for s in nc.subs]
        third = await nc.publish("a2ui.render.v1.private-other", _envelope("private-other"))
        first = await nc.publish("a2ui.render.v1.darkxsides", _envelope("darkxsides"))
        second = await nc.publish("a2ui.render.v1.studio", _envelope("studio"))
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return subscribed, third, first, second, events

    subscribed, third, first, second, events = asyncio.run(run())
    per_surface = [s for s in subscribed if s.startswith("a2ui.render.v1.")]
    assert per_surface == ["a2ui.render.v1.darkxsides", "a2ui.render.v1.studio"]
    assert "a2ui.render.v1.>" not in subscribed
    # Least privilege at the subscription: the broker never hands us the third surface.
    assert third == 0
    assert (first, second) == (1, 1)
    assert [_event_name(e) for e in events] == [
        "a2ui.render.v1.darkxsides",
        "a2ui.render.v1.studio",
    ]


def test_star_subscribes_the_wildcard(monkeypatch):
    async def run():
        gen, nc, _ = await _subscribed_after_connect(monkeypatch, "*")()
        subscribed = [s.subject for s in nc.subs]
        delivered = await nc.publish("a2ui.render.v1.anything", _envelope("anything"))
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return subscribed, delivered, events

    subscribed, delivered, events = asyncio.run(run())
    per_surface = [s for s in subscribed if s.startswith("a2ui.render.v1.")]
    assert per_surface == ["a2ui.render.v1.>"]
    assert delivered == 1
    assert [_event_name(e) for e in events] == ["a2ui.render.v1.anything"]


def test_unique_subjects_preserves_first_occurrence_order():
    assert nats_sse.unique_subjects(["b.>", "a", "b.>", "c", "a"]) == ("b.>", "a", "c")


def test_duplicate_entry_shares_one_owner_pattern():
    """Why de-duplication is needed: with a repeated entry, two subscriptions
    share the owner pattern, and each would forward its own copy."""
    patterns = ["a2ui.render.v1.>", "a2ui.render.v1.>"]
    owner = nats_sse._owning_pattern("a2ui.render.v1.x", patterns)
    assert [p for p in patterns if p == owner] == patterns


# --- generator behaviour ----------------------------------------------------


def test_generator_forwards_per_surface_and_bare_renders_once_each(monkeypatch):
    monkeypatch.setenv(nats_sse.A2UI_SURFACES_ENV, "*")

    async def scenario():
        gen = nats_sse.nats_event_generator()
        connected = await _next(gen)
        assert _event_name(connected) == "showtime.connected"
        nc = _FakeNATS.instances[-1]
        subscribed = [s.subject for s in nc.subs]
        assert "a2ui.render.v1" in subscribed
        assert "a2ui.render.v1.>" in subscribed

        assert await nc.publish("a2ui.render.v1.darkxsides", _envelope("darkxsides")) == 1
        assert await nc.publish("a2ui.render.v1", _envelope("")) == 1
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return nc, events

    nc, events = asyncio.run(scenario())
    assert [_event_name(e) for e in events] == [
        "a2ui.render.v1.darkxsides",
        "a2ui.render.v1",
    ]
    first = _event_data(events[0])
    assert first["surface_id"] == "darkxsides"
    assert set(first) == {"version", "source", "timestamp", "surface_id", "event_type", "payload"}
    assert _event_data(events[1])["surface_id"] == ""
    assert all(s.unsubscribed for s in nc.subs)
    assert nc.drained


def test_overlapping_subscriptions_do_not_duplicate_events(monkeypatch):
    monkeypatch.setattr(
        nats_sse, "SSE_SUBJECTS", ["a2ui.>", "a2ui.render.v1.>", "showtime.>"]
    )

    async def scenario():
        gen = nats_sse.nats_event_generator()
        await _next(gen)
        nc = _FakeNATS.instances[-1]
        # Both subscriptions match, so NATS hands the client two copies.
        assert await nc.publish("a2ui.render.v1.darkxsides", _envelope("darkxsides")) == 2
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return events

    events = asyncio.run(scenario())
    assert [_event_name(e) for e in events] == ["a2ui.render.v1.darkxsides"]


def test_duplicate_entries_are_subscribed_once_and_forward_once(monkeypatch):
    monkeypatch.setattr(
        nats_sse,
        "SSE_SUBJECTS",
        ["a2ui.render.v1.>", "a2ui.render.v1.>", "showtime.>", "showtime.>"],
    )

    async def scenario():
        gen = nats_sse.nats_event_generator()
        connected = await _next(gen)
        nc = _FakeNATS.instances[-1]
        assert [s.subject for s in nc.subs] == ["a2ui.render.v1.>", "showtime.>"]
        assert _event_data(connected)["subjects"] == ["a2ui.render.v1.>", "showtime.>"]
        assert await nc.publish("a2ui.render.v1.darkxsides", _envelope("darkxsides")) == 1
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return events

    events = asyncio.run(scenario())
    assert [_event_name(e) for e in events] == ["a2ui.render.v1.darkxsides"]


def test_mid_stream_mutation_of_sse_subjects_does_not_drop_events(monkeypatch):
    monkeypatch.setenv(nats_sse.A2UI_SURFACES_ENV, "darkxsides")

    async def scenario():
        gen = nats_sse.nats_event_generator()
        await _next(gen)
        nc = _FakeNATS.instances[-1]
        # If the owner check re-read the module global, ``a2ui.>`` (held by no
        # live subscription) would own every a2ui subject and all copies drop.
        monkeypatch.setattr(nats_sse, "SSE_SUBJECTS", ["a2ui.>", "showtime.>"])
        await nc.publish("a2ui.render.v1.darkxsides", _envelope("darkxsides"))
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return events

    events = asyncio.run(scenario())
    assert [_event_name(e) for e in events] == ["a2ui.render.v1.darkxsides"]


def test_repeated_identical_messages_are_not_collapsed():
    """The de-duplication is per-subscription, never content-based."""

    async def scenario():
        gen = nats_sse.nats_event_generator()
        await _next(gen)
        nc = _FakeNATS.instances[-1]
        await nc.publish("botz.heartbeat.v1", {"beat": 1})
        await nc.publish("botz.heartbeat.v1", {"beat": 1})
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return events

    events = asyncio.run(scenario())
    assert [_event_name(e) for e in events] == ["botz.heartbeat.v1", "botz.heartbeat.v1"]


# --- cleanup and connection lifecycle ---------------------------------------


def test_aclose_at_first_frame_unsubscribes_and_drains():
    """A client that disconnects right after the connected frame must not leak subscriptions."""

    async def scenario():
        gen = nats_sse.nats_event_generator()
        connected = await _next(gen)
        assert _event_name(connected) == "showtime.connected"
        await gen.aclose()
        return _FakeNATS.instances[-1]

    nc = asyncio.run(scenario())
    assert nc.subs and all(s.unsubscribed for s in nc.subs)
    assert nc.drained


def test_cancel_before_first_yield_unsubscribes_and_drains():
    """Cancelled mid-subscribe, before the connected frame was ever yielded."""
    _FakeNATS.block_on_subscribe = 2

    async def scenario():
        gen = nats_sse.nats_event_generator()
        task = asyncio.ensure_future(gen.__anext__())
        await asyncio.sleep(0)
        nc = _FakeNATS.instances[-1]
        await asyncio.wait_for(nc.blocked.wait(), 2.0)
        task.cancel()
        with pytest.raises((asyncio.CancelledError, StopAsyncIteration)):
            await task
        return nc

    nc = asyncio.run(scenario())
    assert len(nc.subs) == 2
    assert all(s.unsubscribed for s in nc.subs)
    assert nc.drained


def test_partial_subscribe_failure_unsubscribes_and_drains():
    _FakeNATS.fail_on_subscribe = 3

    async def scenario():
        gen = nats_sse.nats_event_generator()
        with pytest.raises(RuntimeError, match="subscribe refused"):
            await _next(gen)
        return _FakeNATS.instances[-1]

    nc = asyncio.run(scenario())
    assert len(nc.subs) == 3
    assert all(s.unsubscribed for s in nc.subs)
    assert nc.drained


def test_closed_connection_ends_the_stream(monkeypatch):
    monkeypatch.setattr(nats_sse, "KEEPALIVE_SECONDS", 0.05)

    async def scenario():
        gen = nats_sse.nats_event_generator()
        await _next(gen)
        nc = _FakeNATS.instances[-1]
        assert nc.closed_cb is not None and nc.disconnected_cb is not None
        await nc.fire_closed()
        with pytest.raises(StopAsyncIteration):
            await _next(gen)
        return nc

    nc = asyncio.run(scenario())
    assert all(s.unsubscribed for s in nc.subs)


def test_idle_open_connection_still_sends_keepalive(monkeypatch):
    monkeypatch.setattr(nats_sse, "KEEPALIVE_SECONDS", 0.05)

    async def scenario():
        gen = nats_sse.nats_event_generator()
        await _next(gen)
        frame = await _next(gen)
        await gen.aclose()
        return frame

    assert asyncio.run(scenario()) == ": keepalive\n\n"
