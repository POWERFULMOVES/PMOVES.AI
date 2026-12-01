"""Subscription tests for the Showtime NATS -> SSE bridge.

Regression guard: the A2UI NATS bridge publishes ``a2ui.render.v1.<surfaceId>``
for every render that names a surface and the bare ``a2ui.render.v1`` only when
it does not. Showtime subscribed the exact subject alone, so per-surface renders
never reached the SSE stream. These tests drive ``nats_event_generator`` against
an in-process fake NATS client (no network, no live service) and assert that
both subject forms are forwarded, each exactly once.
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


class _FakeMsg:
    def __init__(self, subject: str, data: bytes):
        self.subject = subject
        self.data = data


class _FakeSub:
    def __init__(self, client, subject, cb):
        self._client = client
        self.subject = subject
        self.cb = cb
        self.unsubscribed = False

    async def unsubscribe(self):
        self.unsubscribed = True


class _FakeNATS:
    """Delivers one copy per matching subscription, as core NATS does."""

    instances: list["_FakeNATS"] = []

    def __init__(self):
        self.subs: list[_FakeSub] = []
        self.is_connected = False
        self.drained = False
        _FakeNATS.instances.append(self)

    async def connect(self, url):
        self.is_connected = True

    async def subscribe(self, subject, cb):
        sub = _FakeSub(self, subject, cb)
        self.subs.append(sub)
        return sub

    async def publish(self, subject: str, payload: dict) -> int:
        delivered = 0
        for sub in self.subs:
            if _nats_match(sub.subject, subject):
                await sub.cb(_FakeMsg(subject, json.dumps(payload).encode()))
                delivered += 1
        return delivered

    async def drain(self):
        self.drained = True
        self.is_connected = False


@pytest.fixture(autouse=True)
def _fake_nats(monkeypatch):
    _FakeNATS.instances.clear()
    monkeypatch.setattr(nats_sse, "NATS", _FakeNATS)
    yield


async def _next(gen, timeout=2.0):
    return await asyncio.wait_for(gen.__anext__(), timeout)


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


def _event_name(frame: str) -> str:
    return frame.split("\n", 1)[0].removeprefix("event: ")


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
        ("ingest.>", "ingest.file.added.v1", True),
    ],
)
def test_subject_matches_follows_nats_wildcard_rules(pattern, subject, expected):
    assert nats_sse.subject_matches(pattern, subject) is expected


def test_sse_subjects_cover_bare_and_per_surface_a2ui_renders():
    assert "a2ui.render.v1" in nats_sse.SSE_SUBJECTS
    assert "a2ui.render.v1.>" in nats_sse.SSE_SUBJECTS


def test_exact_subject_alone_misses_per_surface_renders():
    """Documents the defect: the pre-fix subject list matched no per-surface render."""
    pre_fix = [s for s in nats_sse.SSE_SUBJECTS if s != "a2ui.render.v1.>"]
    assert nats_sse._owning_pattern("a2ui.render.v1.darkxsides", pre_fix) is None


# --- generator behaviour ----------------------------------------------------


def test_generator_forwards_per_surface_and_bare_renders_once_each():
    async def scenario():
        gen = nats_sse.nats_event_generator()
        connected = await _next(gen)
        assert _event_name(connected) == "showtime.connected"
        nc = _FakeNATS.instances[-1]
        subscribed = [s.subject for s in nc.subs]
        assert "a2ui.render.v1" in subscribed
        assert "a2ui.render.v1.>" in subscribed

        assert await nc.publish("a2ui.render.v1.darkxsides", {"surfaceId": "darkxsides"}) == 1
        assert await nc.publish("a2ui.render.v1", {"surfaceId": None}) == 1
        events = await _events_until_sentinel(gen, nc)
        await gen.aclose()
        return nc, events

    nc, events = asyncio.run(scenario())
    assert [_event_name(e) for e in events] == [
        "a2ui.render.v1.darkxsides",
        "a2ui.render.v1",
    ]
    assert json.loads(events[0].split("data: ", 1)[1]) == {"surfaceId": "darkxsides"}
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
        assert await nc.publish("a2ui.render.v1.darkxsides", {"n": 1}) == 2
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
