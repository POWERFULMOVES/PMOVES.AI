"""Tests for shape-attestation-bridge — shaped→attested→HiRAG gate."""
import asyncio
import importlib.util
import json
import pathlib
import threading
import time
import urllib.error
import urllib.request

import pytest

_HERE = pathlib.Path(__file__).resolve().parent
_SVC_DIR = _HERE / "../../../services/shape-attestation-bridge"


@pytest.fixture(scope="module")
def main_mod():
    """Load the service main.py as a unique module, deferred to test time."""
    mod_path = _SVC_DIR / "main.py"
    spec = importlib.util.spec_from_file_location("sab_main", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_chit_attest_adds_signature(main_mod):
    payload = {"id": "shaped-1", "content": "test"}
    attested = main_mod._chit_attest(payload.copy(), "test_pass")
    assert "attestation" in attested
    assert attested["attestation"]["agent"] == "shape-attestation-bridge"
    assert attested["attestation"]["sig"]["alg"] == "HMAC-SHA256"
    assert len(attested["attestation"]["sig"]["hmac"]) == 64

def test_chit_attest_same_payload_same_struct(main_mod):
    payload = {"id": "shaped-1"}
    a1 = main_mod._chit_attest(payload.copy(), "pass")
    a2 = main_mod._chit_attest(payload.copy(), "pass")
    assert a1["attestation"]["agent"] == a2["attestation"]["agent"]
    assert a1["attestation"]["sig"]["alg"] == a2["attestation"]["sig"]["alg"]

def test_chit_attest_different_passphrase(main_mod):
    payload = {"id": "shaped-1"}
    a1 = main_mod._chit_attest(payload.copy(), "pass1")
    a2 = main_mod._chit_attest(payload.copy(), "pass2")
    assert a1["attestation"]["sig"]["hmac"] != a2["attestation"]["sig"]["hmac"]

def test_build_accepted_packet_has_required_fields(main_mod):
    attested = {
        "id": "shaped-1",
        "content": {"text": "hello"},
        "lexicon": {"terms": ["hello"]},
        "attestation": {"id": "att-123", "sig": {"hmac": "abc"}},
    }
    accepted = main_mod._build_accepted_packet(attested)
    assert accepted["status"] == "accepted"
    assert accepted["hirag_namespace"] == "default"
    assert accepted["content"] == {"text": "hello"}
    assert accepted["attestation"]["id"] == "att-123"

def test_load_secret_env(main_mod, monkeypatch):
    monkeypatch.setenv("TEST_SAB", "val")
    assert main_mod._load_secret("TEST_SAB") == "val"

def test_load_secret_default(main_mod, monkeypatch):
    monkeypatch.delenv("TEST_SAB", raising=False)
    assert main_mod._load_secret("TEST_SAB", "def") == "def"

def test_redact_url_with_creds(main_mod):
    url = "nats://nats:secret@nats:4222"
    assert "secret" not in main_mod._redact_url(url)

def test_redact_url_no_creds(main_mod):
    url = "nats://nats:4222"
    assert main_mod._redact_url(url) == url


# ---------------------------------------------------------------------------
# /healthz: readiness, not existence (danger-room/anti-patterns.md
# `green-healthz-dead-deps`). The compose healthcheck probes this endpoint, so
# the contract under test is: 200 only while NATS is connected AND subscribed.
# ---------------------------------------------------------------------------

class _FakeNATS:
    """Stand-in for nats.aio.client.Client — the health path reads ``is_connected`` only."""

    def __init__(self, connected: bool) -> None:
        """Create a client whose connection state is whatever the test needs."""
        self.is_connected = connected


def _state(main_mod, connected=None, subscribed: bool = True):
    """Build a BridgeState one step away from ready in whichever leg the test names."""
    state = main_mod.BridgeState(started_at=time.monotonic() - 5)
    state.nc = _FakeNATS(connected) if connected is not None else None
    state.subscribed = subscribed
    state.nats_host = main_mod._nats_host("nats://nats:secret@nats:4222")
    state.subscribe_subject = "content.lexicon.shaped.v1"
    state.attested_subject = "content.provenance.attested.v1"
    state.accepted_subject = "content.hirag.accepted.v1"
    return state


def _get(port: int, path: str = "/healthz"):
    """Return ``(status, body)`` from the responder; an HTTP error is a result, not a raise."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


@pytest.fixture
def health_server_factory():
    """Run the real ``_handle_health`` responder on an ephemeral loopback port.

    The server owns its thread and event loop so the test thread can make a
    blocking ``urllib`` call — the same client the compose healthcheck uses.
    """
    started = []

    def _start(main_mod, state) -> int:
        """Bind the responder for ``state`` and return the port it listens on."""
        loop = asyncio.new_event_loop()
        ready = threading.Event()
        box = {}

        async def _serve():
            server = await asyncio.start_server(
                lambda reader, writer: main_mod._handle_health(state, reader, writer), "127.0.0.1", 0
            )
            box["server"] = server
            box["stop"] = asyncio.Event()
            box["port"] = server.sockets[0].getsockname()[1]
            ready.set()
            await box["stop"].wait()
            server.close()
            await server.wait_closed()
            # Let the in-flight _handle_health tasks finish their close(), then
            # cancel whatever is left so the thread's loop ends cleanly.
            await asyncio.sleep(0.05)
            pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

        thread = threading.Thread(target=loop.run_until_complete, args=(_serve(),), daemon=True)
        thread.start()
        assert ready.wait(5), "health responder did not bind"
        started.append((loop, box["stop"], thread))
        return box["port"]

    yield _start

    for loop, stop, thread in started:
        loop.call_soon_threadsafe(stop.set)
        thread.join(5)
        assert not thread.is_alive(), "health responder thread did not stop"
        loop.close()


@pytest.mark.parametrize(
    "connected,subscribed,expected",
    [
        (True, True, True),
        (True, False, False),   # connected but not yet subscribed
        (False, True, False),   # subscription exists, broker gone
        (None, True, False),    # never connected
    ],
)
def test_ready_requires_connected_and_subscribed(main_mod, connected, subscribed, expected):
    """A shaped packet is only attested when BOTH legs are up; readiness says so."""
    state = _state(main_mod, connected=connected, subscribed=subscribed)
    assert state.ready is expected
    body = state.health()
    assert body["status"] == ("ok" if expected else "degraded")
    assert body["ready"] is expected
    assert body["nats"] == {
        "connected": bool(connected),
        "subscribed": subscribed,
        "host": state.nats_host,
    }


def test_health_body_names_each_dependency_leg_without_credentials(main_mod):
    """The body carries the NATS leg and the subjects, and never the broker password."""
    state = _state(main_mod, connected=True)
    body = state.health()
    assert body["service"] == "shape-attestation-bridge"
    assert body["version"] == main_mod.SERVICE_VERSION
    assert body["nats"]["host"] == "nats://nats:4222"
    assert body["subjects"] == {
        "subscribe": "content.lexicon.shaped.v1",
        "publish": ["content.provenance.attested.v1", "content.hirag.accepted.v1"],
    }
    assert body["counters"] == {"processed": 0, "attested": 0, "errors": 0}
    assert "secret" not in json.dumps(body)


def test_nats_host_drops_userinfo(main_mod):
    """``_nats_host`` keeps scheme/host/port and drops ``user:password@``."""
    assert main_mod._nats_host("nats://nats:secret@nats:4222") == "nats://nats:4222"
    assert main_mod._nats_host("nats://hub:4223") == "nats://hub:4223"
    assert main_mod._nats_host("nats://hub") == "nats://hub:4222"


def test_healthz_answers_200_with_json_when_ready(main_mod, health_server_factory):
    """Ready bridge: the probe gets HTTP 200 and the readiness body."""
    port = health_server_factory(main_mod, _state(main_mod, connected=True))
    status, body = _get(port)
    assert status == 200
    assert body["status"] == "ok"
    assert body["ready"] is True


@pytest.mark.parametrize(
    "connected,subscribed",
    [(True, False), (False, True), (None, True)],
)
def test_healthz_answers_503_when_not_ready(main_mod, health_server_factory, connected, subscribed):
    """Not ready — whichever leg is down — the probe gets HTTP 503 and fails."""
    port = health_server_factory(
        main_mod, _state(main_mod, connected=connected, subscribed=subscribed)
    )
    status, body = _get(port)
    assert status == 503
    assert body["status"] == "degraded"
    assert body["ready"] is False


def test_healthz_flips_to_503_when_the_broker_dies(main_mod, health_server_factory):
    """The same running responder goes 200 → 503 → 200 as the NATS leg drops and returns.

    This is the property an existence probe cannot have: it reports the death
    of the dependency behind the service.
    """
    state = _state(main_mod, connected=True)
    port = health_server_factory(main_mod, state)
    assert _get(port)[0] == 200
    state.nc.is_connected = False
    status, body = _get(port)
    assert status == 503
    assert body["nats"]["connected"] is False
    state.nc.is_connected = True
    assert _get(port)[0] == 200


def test_healthz_unknown_path_is_404(main_mod, health_server_factory):
    """Only ``/healthz`` is served; anything else is a 404 with a JSON body."""
    port = health_server_factory(main_mod, _state(main_mod, connected=True))
    status, body = _get(port, "/metrics")
    assert status == 404
    assert body == {"error": "not found"}


# ---------------------------------------------------------------------------
# run_bridge lifecycle: the exit code and the stop path
# ---------------------------------------------------------------------------


class _DeadNATS:
    """A client whose broker is unreachable."""

    async def connect(self, *_args, **_kwargs):
        """Refuse the connection, as nats-py does for an unreachable broker."""
        raise OSError("connection refused")


def test_run_bridge_exits_nonzero_when_nats_unreachable(main_mod, monkeypatch):
    """No broker at startup: the bridge reports unready and returns a failure code."""
    monkeypatch.setattr(main_mod, "NATS", _DeadNATS)
    monkeypatch.setenv("NATS_URL", "nats://nats:secret@nats:4222")
    state = main_mod.BridgeState(started_at=time.monotonic())
    rc = asyncio.run(main_mod.run_bridge(state, asyncio.Event()))
    assert rc == main_mod.EXIT_NATS_UNAVAILABLE
    assert state.ready is False
    assert state.nats_host == "nats://nats:4222"


class _LiveNATS:
    """A connected client that records how it was closed."""

    is_connected = True

    def __init__(self) -> None:
        """Start open, with no recorded callbacks."""
        self.is_closed = False
        self.callbacks = {}
        self.drained = False

    async def connect(self, _url, **kwargs) -> None:
        """Accept the connection and keep the lifecycle callbacks the bridge passed."""
        self.callbacks = kwargs

    async def subscribe(self, _subject, cb=None) -> None:
        """Accept the subscription."""
        self.is_connected = True

    async def drain(self) -> None:
        """Record a clean drain and mark the client closed."""
        self.drained = True
        self.is_closed = True

    async def close(self) -> None:
        """Mark the client closed without a drain."""
        self.is_closed = True


async def test_run_bridge_is_ready_once_subscribed(main_mod, monkeypatch):
    """After connect + subscribe the state is ready, with the subjects it was given."""
    monkeypatch.setattr(main_mod, "NATS", _LiveNATS)
    monkeypatch.setenv("NATS_URL", "nats://nats:secret@nats:4222")
    state = main_mod.BridgeState(started_at=time.monotonic())
    stop = asyncio.Event()
    task = asyncio.create_task(main_mod.run_bridge(state, stop))
    await asyncio.sleep(0.05)
    assert state.ready is True
    assert state.health()["subjects"]["subscribe"] == "content.lexicon.shaped.v1"
    stop.set()
    assert await task == main_mod.EXIT_OK


async def test_run_bridge_exits_when_nats_closes_for_good(main_mod, monkeypatch):
    """Once nats-py gives up reconnecting the bridge drains and exits non-zero.

    Left running it could never resume; exiting lets the restart policy start
    a fresh process instead of an unhealthy one sitting on a dead connection.
    """
    monkeypatch.setattr(main_mod, "NATS", _LiveNATS)
    monkeypatch.setenv("NATS_URL", "nats://nats:secret@nats:4222")
    state = main_mod.BridgeState(started_at=time.monotonic())
    stop = asyncio.Event()
    task = asyncio.create_task(main_mod.run_bridge(state, stop))
    await asyncio.sleep(0.05)
    assert state.ready is True
    await state.nc.callbacks["closed_cb"]()
    assert await task == main_mod.EXIT_NATS_UNAVAILABLE
    assert state.nc.drained is True
    assert state.ready is False
