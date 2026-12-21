"""Unit tests for A2UI NATS Bridge.

Tests cover:
- A2UIEvent validation
- Health endpoint behavior
- Metrics endpoint behavior
"""
import sys
from pathlib import Path
import pytest

# Add bridge service to path (absolute, cwd-independent).
# parents[2] resolves from pmoves/tests/a2ui/test_bridge.py up to pmoves/,
# then down into services/a2ui-nats-bridge where bridge.py lives.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "a2ui-nats-bridge"))

import bridge as bridge_mod
from bridge import A2UIEvent, app
from fastapi.testclient import TestClient

client = TestClient(app)


class TestA2UIEventValidation:
    """Test A2UIEvent validation."""

    def test_from_a2ui_dict_valid_create_surface(self):
        """Test valid createSurface A2UI event parsing."""
        data = {"createSurface": {"surfaceId": "test-123"}}
        event = A2UIEvent.from_a2ui_dict(data)
        assert event.event_type == "createSurface"
        assert event.surface_id == "test-123"
        assert event.payload == {"surfaceId": "test-123"}

    def test_from_a2ui_dict_valid_surface_update(self):
        """Test valid surfaceUpdate A2UI event parsing."""
        data = {
            "surfaceUpdate": {
                "surfaceId": "test-surface",
                "components": [{"id": "root", "component": "Column"}]
            }
        }
        event = A2UIEvent.from_a2ui_dict(data)
        assert event.event_type == "surfaceUpdate"
        assert event.surface_id == "test-surface"
        assert len(event.payload["components"]) == 1

    def test_from_a2ui_dict_invalid_type_string(self):
        """Test rejection of non-dict input (string)."""
        with pytest.raises(TypeError, match="Expected dict"):
            A2UIEvent.from_a2ui_dict("not a dict")

    def test_from_a2ui_dict_invalid_type_none(self):
        """Test rejection of None input."""
        with pytest.raises(TypeError, match="Expected dict"):
            A2UIEvent.from_a2ui_dict(None)

    def test_from_a2ui_dict_empty(self):
        """Test rejection of empty dict."""
        with pytest.raises(ValueError, match="Empty A2UI"):
            A2UIEvent.from_a2ui_dict({})

    def test_from_a2ui_dict_invalid_payload_string(self):
        """Test rejection of non-dict payload (string)."""
        with pytest.raises(TypeError, match="Expected payload dict"):
            A2UIEvent.from_a2ui_dict({"createSurface": "not a dict"})

    def test_from_a2ui_dict_invalid_payload_none(self):
        """Test rejection of None payload."""
        with pytest.raises(TypeError, match="Expected payload dict"):
            A2UIEvent.from_a2ui_dict({"createSurface": None})

    def test_from_a2ui_dict_no_surface_id(self):
        """Test event without surfaceId still works."""
        data = {"updateComponents": {"components": []}}
        event = A2UIEvent.from_a2ui_dict(data)
        assert event.event_type == "updateComponents"
        assert event.surface_id == ""  # Empty default
        assert event.payload == {"components": []}

    def test_to_nats_message(self):
        """Test conversion to NATS message format."""
        event = A2UIEvent(
            surface_id="test-surface",
            event_type="createSurface",
            payload={"surfaceId": "test-surface"}
        )
        message = event.to_nats_message()
        assert isinstance(message, bytes)
        import json
        data = json.loads(message.decode())
        assert data["surface_id"] == "test-surface"
        assert data["event_type"] == "createSurface"
        assert data["version"] == "0.9"

    def test_timestamp_auto_generated(self):
        """Test timestamp is auto-generated on init."""
        event = A2UIEvent(
            surface_id="test",
            event_type="test"
        )
        assert event.timestamp != ""
        assert "T" in event.timestamp  # ISO format


class TestHealthEndpoint:
    """Test /healthz endpoint."""

    def test_healthz_returns_json(self):
        """Test healthz returns proper JSON structure."""
        response = client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "nats_connected" in data
        # Verify nats_connected is boolean, not method object
        assert isinstance(data["nats_connected"], bool)
        assert "active_websockets" in data
        assert "timestamp" in data
        assert "active_surfaces" in data

    def test_healthz_status_is_degraded_when_nats_disconnected(self, monkeypatch):
        """Test status is 'degraded' when NATS disconnected."""
        monkeypatch.setattr(bridge_mod, "nc", None)
        monkeypatch.setattr(bridge_mod, "js", None)
        response = client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["nats_connected"] is False
        assert data["a2ui_stream"] is False

    def test_healthz_active_websockets_count(self):
        """Test active_websockets is a number."""
        response = client.get("/healthz")
        data = response.json()
        assert isinstance(data["active_websockets"], int)
        assert data["active_websockets"] >= 0

    def test_healthz_active_surfaces_is_list(self):
        """Test active_surfaces is a list."""
        response = client.get("/healthz")
        data = response.json()
        assert isinstance(data["active_surfaces"], list)


class TestMetricsEndpoint:
    """Test /metrics endpoint."""

    def test_metrics_returns_prometheus_format(self):
        """Test /metrics returns Prometheus text format."""
        response = client.get("/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers["content-type"]
        content = response.text
        # Verify key metrics are present
        assert "a2ui_events_published_total" in content
        assert "a2ui_events_received_total" in content
        assert "a2ui_geometry_events_forwarded_total" in content
        assert "a2ui_active_websockets" in content
        assert "a2ui_nats_connected" in content

    def test_metrics_help_text_present(self):
        """Test Prometheus metrics have HELP text."""
        response = client.get("/metrics")
        content = response.text
        # Prometheus format includes HELP comments
        assert "# HELP" in content
        assert "# TYPE" in content


class TestAPIEndpoints:
    """Test REST API endpoints."""

    def test_a2ui_endpoint_with_valid_event(self):
        """Test /api/v1/a2ui with valid event."""
        # This will fail with 503 if NATS not connected, but should validate input
        response = client.post(
            "/api/v1/a2ui",
            json={"createSurface": {"surfaceId": "test-surface"}}
        )
        # Either 200 (published) or 503 (NATS not connected) is acceptable
        assert response.status_code in (200, 503)

    def test_a2ui_endpoint_with_invalid_event(self):
        """Test /api/v1/a2ui rejects empty dict."""
        response = client.post("/api/v1/a2ui", json={})
        # Should return 400 (bad request) for validation error
        assert response.status_code == 400

    def test_simulate_endpoint(self):
        """Test /api/v1/simulate creates test event."""
        response = client.post("/api/v1/simulate")
        # Either 200 (published) or 503 (NATS not connected)
        assert response.status_code in (200, 503)

    def test_user_action_endpoint(self):
        """Test /api/v1/action handles user action."""
        response = client.post(
            "/api/v1/action",
            json={
                "name": "click",
                "surfaceId": "test",
                "context": {"target": "button"}
            }
        )
        # Should always return 200 even if NATS disconnected (logs warning)
        assert response.status_code == 200


class TestWebSocketEndpoints:
    """Test WebSocket endpoints (basic connection tests)."""

    def test_a2ui_websocket_path_exists(self):
        """Test /ws/a2ui route is registered."""
        # Just verify the route exists by checking app routes
        routes = [route.path for route in app.routes]
        assert "/ws/a2ui" in routes

    def test_client_websocket_path_exists(self):
        """Test /ws/client route is registered."""
        routes = [route.path for route in app.routes]
        assert "/ws/client" in routes


# --------------------------------------------------------------------------- #
# A2UI JetStream stream setup (regression: err_code 10052 overlapping subjects)
# --------------------------------------------------------------------------- #
#
# Measured on knuckles 2026-12-21: connect_nats() asked NATS for
# subjects=[a2ui.render.v1, a2ui.request.v1, "a2ui.>"]. "a2ui.>" already covers
# both literals, so the server rejected the stream (err_code 10052), the except
# branch re-raised, the connect loop retried 5 times, and the stream never
# existed -- while /healthz kept answering "healthy" off nc.is_connected alone.
#
# The fakes below model the server's rules independently of the bridge's own
# helper, so these tests do not grade the fix against itself.

import asyncio
from types import SimpleNamespace

from nats.js.api import StreamConfig
from nats.js.errors import BadRequestError, NotFoundError, ServiceUnavailableError


def _nats_subject_covers(pattern: str, subject: str) -> bool:
    """Independent model of NATS subject matching ('*' one token, '>' the rest)."""
    p, s = pattern.split("."), subject.split(".")
    for i, tok in enumerate(p):
        if tok == ">":
            return len(s) > i
        if i >= len(s) or (tok != "*" and tok != s[i]):
            return False
    return len(p) == len(s)


def _subjects_overlap(subjects):
    for i, a in enumerate(subjects):
        for j, b in enumerate(subjects):
            if i != j and (a == b or _nats_subject_covers(a, b)):
                return True
    return False


class _FakeJetStream:
    """Enough of a NATS JetStream manager to reproduce the server's verdicts."""

    def __init__(self, existing=None, unavailable=False):
        self.streams = dict(existing or {})
        self.unavailable = unavailable
        self.add_calls = 0
        self.info_calls = 0
        self.update_calls = 0

    def _check(self, subjects):
        if self.unavailable:
            raise ServiceUnavailableError(code=503, description="JetStream not enabled")
        if _subjects_overlap(subjects):
            raise BadRequestError(code=400, err_code=10052, description="subjects overlap")

    async def stream_info(self, name, subjects_filter=None):
        self.info_calls += 1
        if self.unavailable:
            raise ServiceUnavailableError(code=503, description="JetStream not enabled")
        if name not in self.streams:
            raise NotFoundError(code=404, err_code=10059, description="stream not found")
        return SimpleNamespace(config=StreamConfig(name=name, subjects=list(self.streams[name])))

    async def add_stream(self, config=None, **params):
        self.add_calls += 1
        cfg = config or StreamConfig(**params)
        self._check(cfg.subjects)
        if cfg.name in self.streams:
            if sorted(self.streams[cfg.name]) == sorted(cfg.subjects):
                return SimpleNamespace(config=cfg)
            raise BadRequestError(
                code=400,
                err_code=10058,
                description="stream name already in use with a different configuration",
            )
        self.streams[cfg.name] = list(cfg.subjects)
        return SimpleNamespace(config=cfg)

    async def update_stream(self, config=None, **params):
        self.update_calls += 1
        cfg = config or StreamConfig(**params)
        self._check(cfg.subjects)
        if cfg.name not in self.streams:
            raise NotFoundError(code=404, err_code=10059, description="stream not found")
        self.streams[cfg.name] = list(cfg.subjects)
        return SimpleNamespace(config=cfg)


class _FakeNC:
    def __init__(self, js):
        self._js = js
        self.is_connected = True

    def jetstream(self):
        return self._js

    async def close(self):
        self.is_connected = False


@pytest.fixture
def fake_nats(monkeypatch):
    """Patch nats.connect + backoff sleep; restore bridge globals afterwards."""

    def install(js):
        state = SimpleNamespace(connects=0, js=js, connect_kwargs={})

        async def fake_connect(*args, **kwargs):
            state.connects += 1
            state.connect_kwargs = kwargs
            return _FakeNC(js)

        async def no_sleep(*args, **kwargs):
            return None

        monkeypatch.setattr(bridge_mod.nats, "connect", fake_connect)
        monkeypatch.setattr(bridge_mod.asyncio, "sleep", no_sleep)
        monkeypatch.setattr(bridge_mod, "nc", None)
        monkeypatch.setattr(bridge_mod, "js", None)
        monkeypatch.setattr(bridge_mod, "_a2ui_stream_ready", False)
        monkeypatch.setattr(bridge_mod, "_a2ui_stream_checked_at", 0.0, raising=False)
        return state

    return install


class TestA2UIStreamSetup:
    """connect_nats() must actually create (or reconcile) the A2UI stream."""

    def test_default_subjects_create_stream_without_overlap(self, fake_nats):
        state = fake_nats(_FakeJetStream())
        asyncio.run(bridge_mod.connect_nats())

        assert "A2UI" in state.js.streams, "stream was never created"
        subjects = state.js.streams["A2UI"]
        assert not _subjects_overlap(subjects)
        # Everything the bridge publishes must still land in the stream.
        for subject in ("a2ui.render.v1", "a2ui.render.v1.surface-1", "a2ui.request.v1"):
            assert any(_nats_subject_covers(p, subject) for p in subjects), subject
        assert state.connects == 1, "stream setup must not burn connect retries"

    def test_existing_stream_with_stale_subjects_is_reconciled(self, fake_nats):
        state = fake_nats(_FakeJetStream(existing={"A2UI": ["a2ui.render.v1"]}))
        asyncio.run(bridge_mod.connect_nats())

        subjects = state.js.streams["A2UI"]
        assert any(_nats_subject_covers(p, "a2ui.request.v1") for p in subjects)
        assert any(_nats_subject_covers(p, "a2ui.render.v1.surface-1") for p in subjects)
        assert not _subjects_overlap(subjects)

    def test_existing_matching_stream_is_left_alone(self, fake_nats):
        state = fake_nats(_FakeJetStream(existing={"A2UI": ["a2ui.>"]}))
        asyncio.run(bridge_mod.connect_nats())

        assert state.js.streams["A2UI"] == ["a2ui.>"]
        assert state.js.update_calls == 0
        assert state.connects == 1

    def test_healthz_degraded_when_stream_unavailable(self, fake_nats):
        state = fake_nats(_FakeJetStream(unavailable=True))
        asyncio.run(bridge_mod.connect_nats())

        response = client.get("/healthz")
        # 200 is kept on purpose: the compose/Dockerfile healthchecks use
        # urllib.urlopen, which only distinguishes 2xx from error.
        assert response.status_code == 200
        data = response.json()
        # The pre-fix bridge answered "healthy" here: it read nc.is_connected only.
        assert data["status"] == "degraded", data
        assert data["nats_connected"] is True
        assert data["a2ui_stream"] is False

        # The NATS connection itself is fine and must be kept, not re-dialled.
        assert state.connects == 1
        assert bridge_mod.nc is not None and bridge_mod.nc.is_connected

    def test_healthz_healthy_when_stream_ready(self, fake_nats):
        fake_nats(_FakeJetStream())
        asyncio.run(bridge_mod.connect_nats())

        data = client.get("/healthz").json()
        assert data["status"] == "healthy", data
        assert data["nats_connected"] is True
        assert data["a2ui_stream"] is True


class _ExplodingJetStream(_FakeJetStream):
    async def stream_info(self, name, subjects_filter=None):
        raise RuntimeError("unexpected bug in stream setup")


class TestA2UIStreamLiveness:
    """The ready flag must follow the stream after startup, not latch."""

    def test_stream_deleted_after_startup_turns_healthz_degraded(self, fake_nats, monkeypatch):
        state = fake_nats(_FakeJetStream())
        asyncio.run(bridge_mod.connect_nats())
        monkeypatch.setattr(bridge_mod, "A2UI_STREAM_CHECK_TTL_SECONDS", 0.0, raising=False)
        assert client.get("/healthz").json()["status"] == "healthy"

        del state.js.streams["A2UI"]  # e.g. NATS restarted without its store

        data = client.get("/healthz").json()
        assert data["status"] == "degraded", data
        assert data["a2ui_stream"] is False
        assert data["nats_connected"] is True
        assert bridge_mod.a2ui_stream_ready._value.get() == 0

    def test_stream_losing_its_subjects_turns_healthz_degraded(self, fake_nats, monkeypatch):
        state = fake_nats(_FakeJetStream())
        asyncio.run(bridge_mod.connect_nats())
        monkeypatch.setattr(bridge_mod, "A2UI_STREAM_CHECK_TTL_SECONDS", 0.0, raising=False)

        state.js.streams["A2UI"] = ["unrelated.>"]

        assert client.get("/healthz").json()["a2ui_stream"] is False

    def test_healthz_check_is_cached(self, fake_nats, monkeypatch):
        state = fake_nats(_FakeJetStream())
        asyncio.run(bridge_mod.connect_nats())
        monkeypatch.setattr(bridge_mod, "A2UI_STREAM_CHECK_TTL_SECONDS", 3600.0, raising=False)
        calls_after_startup = state.js.info_calls

        for _ in range(3):
            assert client.get("/healthz").json()["a2ui_stream"] is True
        assert state.js.info_calls == calls_after_startup

    def test_reconnect_recreates_a_lost_stream(self, fake_nats):
        state = fake_nats(_FakeJetStream())
        asyncio.run(bridge_mod.connect_nats())
        reconnected_cb = state.connect_kwargs.get("reconnected_cb")
        assert reconnected_cb is not None, "connect must register a reconnected_cb"

        del state.js.streams["A2UI"]
        asyncio.run(reconnected_cb())

        assert "A2UI" in state.js.streams
        assert bridge_mod._a2ui_stream_ready is True

    def test_unexpected_setup_error_keeps_connection_and_degrades(self, fake_nats):
        state = fake_nats(_ExplodingJetStream())
        asyncio.run(bridge_mod.connect_nats())  # must not raise

        assert state.connects == 1
        assert bridge_mod.nc is not None and bridge_mod.nc.is_connected
        data = client.get("/healthz").json()
        assert data["status"] == "degraded"
        assert data["a2ui_stream"] is False


class TestReconcileMerge:
    """Reconcile keeps hand-added subjects that do not overlap the desired set."""

    def test_hand_added_subject_survives_reconcile(self, fake_nats):
        state = fake_nats(
            _FakeJetStream(existing={"A2UI": ["a2ui.render.v1", "ops.audit.>"]})
        )
        asyncio.run(bridge_mod.connect_nats())

        subjects = state.js.streams["A2UI"]
        assert "ops.audit.>" in subjects
        assert "a2ui.>" in subjects
        assert "a2ui.render.v1" not in subjects  # overlaps a2ui.>, must go
        assert not _subjects_overlap(subjects)

    def test_merge_drops_partial_wildcard_overlap(self):
        merged = bridge_mod.merge_a2ui_stream_subjects(
            ["*.render.v1", "ops.audit.>"], ["a2ui.>"]
        )
        assert merged == ["a2ui.>", "ops.audit.>"]


class TestBuildStreamSubjects:
    """Pure helper: a2ui.> plus anything it does not already cover."""

    def test_defaults_collapse_to_wildcard(self):
        assert bridge_mod.build_a2ui_stream_subjects("a2ui.render.v1", "a2ui.request.v1") == ["a2ui.>"]

    def test_foreign_prefix_override_is_added(self):
        subjects = bridge_mod.build_a2ui_stream_subjects("ui.render.v1", "a2ui.request.v1")
        assert subjects[0] == "a2ui.>"
        assert "ui.render.v1" in subjects
        assert not _subjects_overlap(subjects)

    def test_duplicates_and_blanks_are_dropped(self):
        subjects = bridge_mod.build_a2ui_stream_subjects("x.req", "x.req", "", "  ")
        assert subjects == ["a2ui.>", "x.req"]

    def test_broader_override_absorbs_narrower(self):
        subjects = bridge_mod.build_a2ui_stream_subjects("x.req", "x.>")
        assert subjects == ["a2ui.>", "x.>"]
        assert not _subjects_overlap(subjects)
