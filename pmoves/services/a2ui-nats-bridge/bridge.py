"""
A2UI NATS Bridge

Bridges A2UI (Google Agent-to-User Interface) events to the PMOVES NATS geometry bus.

A2UI Format (v0.9):
- createSurface: Initialize a new UI surface
- updateComponents: Add/update UI components
- updateDataModel: Update data bindings
- Events published to: a2ui.render.v1
- Geometry subscription: geometry.> (for bidirectional)

NATS WebSocket: ws://localhost:9223
Author: PMOVES.AI
Date: 2025-12-30
"""

import asyncio
import dataclasses
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
import nats
from nats.js.errors import NotFoundError
from prometheus_client import Counter, Gauge, generate_latest

# Configuration
NATS_URL = os.getenv("NATS_URL", "nats://nats:4222")
A2UI_WS_URL = os.getenv("A2UI_WS_URL", "ws://localhost:9223")
A2UI_RENDER_SUBJECT = os.getenv("A2UI_RENDER_SUBJECT", "a2ui.render.v1")
A2UI_REQUEST_SUBJECT = os.getenv("A2UI_REQUEST_SUBJECT", "a2ui.request.v1")
GEOMETRY_WILDCARD = os.getenv("GEOMETRY_WILDCARD", "geometry.>")
GEOMETRY_CGP_SUBJECT = os.getenv("GEOMETRY_CGP_SUBJECT", "geometry.cgp.v1")
GEOMETRY_WS_ROOM = os.getenv("GEOMETRY_WS_ROOM", "geometry")
# P7 room-aware stage manager subjects (open-room lane, 2026-07-20).
# `room.session.updated.v1` is emitted on every room stage transition;
# `pmoves.config.rooms.reloaded.v1` is emitted when the catalog is re-read
# from disk. The A2UI bridge subscribes per-client and forwards both as
# room envelopes so the A2UI renderer can show room lifecycle in real-time.
P7_ROOM_SESSION_UPDATED_SUBJECT = os.getenv(
    "P7_ROOM_SESSION_UPDATED_SUBJECT", "room.session.updated.v1"
)
P7_CONFIG_RELOADED_SUBJECT = os.getenv(
    "P7_CONFIG_RELOADED_SUBJECT", "pmoves.config.rooms.reloaded.v1"
)
P7_WS_ROOM = os.getenv("P7_WS_ROOM", "p7-rooms")
PORT = int(os.getenv("PORT", "9224"))

# JetStream stream that persists A2UI traffic. "a2ui.>" is always captured;
# configured subjects are only added when it does not already cover them --
# NATS rejects a stream whose subjects overlap (err_code 10052).
A2UI_STREAM_NAME = "A2UI"
A2UI_STREAM_WILDCARD = "a2ui.>"
A2UI_STREAM_DESCRIPTION = "A2UI (Agent-to-User Interface) events"
# /healthz re-checks the stream at most this often (seconds), with a short
# timeout, so the probe stays fast and a deleted stream is noticed.
A2UI_STREAM_CHECK_TTL_SECONDS = float(os.getenv("A2UI_STREAM_CHECK_TTL_SECONDS", "30"))
A2UI_STREAM_CHECK_TIMEOUT_SECONDS = float(os.getenv("A2UI_STREAM_CHECK_TIMEOUT_SECONDS", "1.0"))

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("a2ui-nats-bridge")

# CHIT signature gate (consumer edge) — canonical verification via
# services.common (single source of truth: pmoves.tools.chit_security).
# The bridge is the last hop before geometry reaches the frontend; when a
# signing key is available, tampered packets are dropped here. Unsigned
# packets pass through unless CHIT_REQUIRE_SIGNATURE flips fail-closed.
# Images that do not package the wrappers degrade to the historical
# trust-passthrough behavior (dev mode).
try:
    from services.common.geometry_decoder import verify_cgp
    CHIT_AVAILABLE = True
except ImportError:
    CHIT_AVAILABLE = False


try:
    from services.common.env import get_secret
except ImportError:  # pragma: no cover - narrow test/sys.path contexts
    from pmoves.services.common.env import get_secret

try:
    from services.common.nats_client import redact_url, redact_url_in_text
except ImportError:  # pragma: no cover - image or test layout without services/ on the path
    from pmoves.services.common.nats_client import redact_url, redact_url_in_text


def _subject_covers(pattern: str, subject: str) -> bool:
    """True when every subject matched by *subject* is also matched by *pattern*.

    NATS tokens: ``*`` matches exactly one token, ``>`` one or more trailing
    tokens. A wildcard in *subject* is only covered by an equal-or-broader
    wildcard in *pattern* at the same position.
    """
    p_tokens = pattern.split(".")
    s_tokens = subject.split(".")
    for i, tok in enumerate(p_tokens):
        if tok == ">":
            return len(s_tokens) > i
        if i >= len(s_tokens):
            return False
        s_tok = s_tokens[i]
        if tok == "*":
            if s_tok == ">":
                return False
            continue
        if tok != s_tok:
            return False
    return len(p_tokens) == len(s_tokens)


def _subjects_overlap(a: str, b: str) -> bool:
    """True when at least one concrete subject is matched by both *a* and *b*.

    Exact for NATS token rules: ``>`` at a position overlaps anything that has
    a token there, ``*`` overlaps any single token, literals must be equal.
    This is the relation NATS rejects within one stream (err_code 10052).
    """
    a_tokens = a.split(".")
    b_tokens = b.split(".")
    for i in range(max(len(a_tokens), len(b_tokens))):
        if i >= len(a_tokens) or i >= len(b_tokens):
            return False
        at, bt = a_tokens[i], b_tokens[i]
        if at == ">" or bt == ">":
            return True
        if at == "*" or bt == "*" or at == bt:
            continue
        return False
    return True


def build_a2ui_stream_subjects(*configured: str | None) -> list[str]:
    """Subject list for the A2UI stream: ``a2ui.>`` plus uncovered extras.

    Blank and duplicate entries are dropped; a configured subject already
    covered by one in the list is skipped, and one that is broader than an
    existing extra replaces it. The result never contains two subjects where
    one covers the other.

    Known limitation: a configured subject that only PARTIALLY overlaps
    another (e.g. ``*.render.v1`` against ``a2ui.>`` -- they share
    ``a2ui.render.v1`` but neither covers the other) cannot be expressed
    without broadening one of them, so it is passed through unchanged. NATS
    then rejects the stream (10052) and /healthz reports ``a2ui_stream:
    false``. The defaults, and any override to a different literal prefix,
    never hit this case.
    """
    subjects: list[str] = [A2UI_STREAM_WILDCARD]
    for raw in configured:
        subject = (raw or "").strip()
        if not subject:
            continue
        if any(_subject_covers(existing, subject) for existing in subjects):
            continue
        subjects = [e for e in subjects if not _subject_covers(subject, e)]
        subjects.append(subject)
    return subjects


def desired_a2ui_stream_subjects() -> list[str]:
    """Subjects this bridge writes to: the request subject, the render subject,
    and ``<render>.<surface_id>`` (see publish_a2ui_event)."""
    return build_a2ui_stream_subjects(
        A2UI_RENDER_SUBJECT,
        f"{A2UI_RENDER_SUBJECT}.>",
        A2UI_REQUEST_SUBJECT,
    )


def _chit_signing_key() -> str:
    """Canonical signing-key chain; empty string = dev mode (no verification)."""
    return get_secret("CHIT_SIGNING_KEY") or get_secret("CHIT_PASSPHRASE", "") or ""


def _chit_signature_required() -> bool:
    """Fail-closed switch — same env contract as gateway/Hi-RAG consumers."""
    return os.getenv("CHIT_REQUIRE_SIGNATURE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def cgp_passes_signature_gate(payload: Any) -> tuple[bool, str]:
    """Decide whether a geometry payload may be forwarded to WebSocket clients.

    Returns (passes, reject_reason). Rules:
    - non-dict payloads carry no verifiable signature: they pass in dev mode
      and are rejected fail-closed ("non-dict");
    - with a key: invalid signatures are ALWAYS rejected ("invalid");
      unsigned payloads pass in dev mode, rejected fail-closed ("unsigned");
    - without a key (or wrappers): everything passes in dev mode, everything
      is rejected fail-closed ("unverifiable").
    """
    if not isinstance(payload, dict):
        return (not _chit_signature_required()), "non-dict"
    key = _chit_signing_key()
    require = _chit_signature_required()
    if not (CHIT_AVAILABLE and key):
        return (not require), "unverifiable"
    if "sig" not in payload:
        return (not require), "unsigned"
    if verify_cgp(payload, passphrase=key):
        return True, ""
    return False, "invalid"

# Prometheus Metrics
a2ui_events_published = Counter("a2ui_events_published_total", "A2UI events published to NATS", ["event_type"])
a2ui_events_received = Counter("a2ui_events_received_total", "Events received from A2UI agents")
a2ui_events_forwarded = Counter("a2ui_events_forwarded_total", "A2UI events forwarded to WebSocket clients")
geometry_events_forwarded = Counter("a2ui_geometry_events_forwarded_total", "Geometry CGP events forwarded to WebSocket clients")
geometry_events_rejected = Counter("a2ui_geometry_events_rejected_total", "Geometry CGP events dropped by the CHIT signature gate", ["reason"])
room_session_events_forwarded = Counter(
    "a2ui_room_session_events_forwarded_total",
    "P7 room.session.updated.v1 events forwarded to WebSocket clients",
)
room_config_reloaded_events_forwarded = Counter(
    "a2ui_room_config_reloaded_events_forwarded_total",
    "P7 pmoves.config.rooms.reloaded.v1 events forwarded to WebSocket clients",
)
active_websockets = Gauge("a2ui_active_websockets", "Active WebSocket connections")
nats_connected = Gauge("a2ui_nats_connected", "NATS connection status")
a2ui_stream_ready = Gauge(
    "a2ui_jetstream_stream_ready",
    "1 when the A2UI JetStream stream exists with the expected subjects, else 0",
)

# A2UI Event Types
A2UI_CREATE_SURFACE = "createSurface"
A2UI_BEGIN_RENDERING = "beginRendering"
A2UI_SURFACE_UPDATE = "surfaceUpdate"
A2UI_UPDATE_COMPONENTS = "updateComponents"
A2UI_UPDATE_DATA_MODEL = "updateDataModel"
A2UI_DATA_MODEL_UPDATE = "dataModelUpdate"
A2UI_USER_ACTION = "userAction"
A2UI_CLOSE_SURFACE = "closeSurface"


# --------------------------------------------------------------------------- #
# P7 room-lifecycle handlers (module-level so unit tests can call them directly)
# --------------------------------------------------------------------------- #

async def forward_room_session_event(msg, websocket) -> None:
    """Forward P7 ``room.session.updated.v1`` events to a WebSocket client.

    Wraps the payload in a ``p7-rooms`` envelope so the A2UI renderer can
    route it to the room-lifecycle surface. The payload (per P7 service
    spec §6.3) carries ``room_id``, ``previous_stage``, ``new_stage``,
    ``reason``, ``requester``, and a ``chit`` envelope; clients use the
    ``previous_stage`` → ``new_stage`` delta to update their room card /
    list / detail views.

    Module-level (not a closure) so unit tests in
    ``tests/test_room_envelope.py`` can call it directly. Named
    ``forward_*`` (not ``*_handler``) to avoid shadowing the per-client
    closure in ``client_websocket``.
    """
    try:
        payload = json.loads(msg.data.decode())
        envelope = {
            "room": P7_WS_ROOM,
            "subject": msg.subject,
            "data": payload,
        }
        await websocket.send_text(json.dumps(envelope) + "\n")
        room_session_events_forwarded.inc()
    except Exception as e:
        logger.warning(f"Failed to forward {msg.subject}: {e}")


async def forward_config_reloaded_event(msg, websocket) -> None:
    """Forward P7 ``pmoves.config.rooms.reloaded.v1`` events to a WebSocket client.

    Carries ``schema_version`` + ``rooms_loaded``; the A2UI renderer uses
    this to invalidate cached catalog snapshots and re-fetch.

    Module-level (not a closure) so unit tests can call it directly.
    """
    try:
        payload = json.loads(msg.data.decode())
        envelope = {
            "room": P7_WS_ROOM,
            "subject": msg.subject,
            "data": payload,
        }
        await websocket.send_text(json.dumps(envelope) + "\n")
        room_config_reloaded_events_forwarded.inc()
    except Exception as e:
        logger.warning(f"Failed to forward {msg.subject}: {e}")


@dataclass
class A2UIEvent:
    """A2UI event wrapper for NATS transport."""
    version: str = "0.9"
    source: str = "a2ui"
    timestamp: str = ""
    surface_id: str = ""
    event_type: str = ""
    payload: dict[str, Any] = None

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        if self.payload is None:
            self.payload = {}

    def to_nats_message(self) -> bytes:
        """Convert to NATS message format."""
        return json.dumps(asdict(self)).encode()

    @classmethod
    def from_a2ui_dict(cls, data: dict[str, Any]) -> "A2UIEvent":
        """Create A2UIEvent from A2UI dictionary format.

        Args:
            data: A2UI event dictionary (e.g., {"createSurface": {...}})

        Returns:
            A2UIEvent instance

        Raises:
            ValueError: If data is invalid or missing required fields
            TypeError: If data is not a dictionary
        """
        if not isinstance(data, dict):
            raise TypeError(f"Expected dict, got {type(data).__name__}")

        if not data:
            raise ValueError("Empty A2UI event data")

        event_type = list(data.keys())[0]
        payload = data[event_type]

        if not isinstance(payload, dict):
            raise TypeError(f"Expected payload dict for {event_type}, got {type(payload).__name__}")

        # Extract surfaceId from payload
        surface_id = payload.get("surfaceId", "")

        return cls(
            surface_id=surface_id,
            event_type=event_type,
            payload=payload
        )


# Global state
nc: Optional[nats.aio.client.Client] = None
js: Optional["nats.js.client.JetStreamContext"] = None
active_ws_connections: set[WebSocket] = set()
connected_a2ui_surfaces: dict[str, str] = {}  # surface_id -> client_id
_js_geom_sub_active: bool = False  # True when startup JetStream geometry sub succeeded
_a2ui_stream_ready: bool = False  # True while the A2UI stream exists with the desired subjects
_a2ui_stream_checked_at: float = 0.0  # time.monotonic() of the last stream check


def merge_a2ui_stream_subjects(current: list[str], desired: list[str]) -> list[str]:
    """Desired subjects plus any existing subject that overlaps none of them.

    Hand-added subjects on the stream survive a reconcile; ones that overlap
    the desired set are dropped (keeping them would make NATS reject the
    update with 10052).
    """
    kept = [
        c for c in current
        if not any(_subjects_overlap(c, d) for d in desired)
    ]
    merged = list(desired)
    for subject in kept:
        if subject not in merged:
            merged.append(subject)
    return merged


def _set_stream_ready(ready: bool) -> None:
    global _a2ui_stream_ready, _a2ui_stream_checked_at
    _a2ui_stream_ready = ready
    _a2ui_stream_checked_at = time.monotonic()
    a2ui_stream_ready.set(1 if ready else 0)


async def ensure_a2ui_stream(js_ctx) -> None:
    """Create the A2UI stream, or reconcile an existing one's subjects.

    Idempotent: an existing stream that already carries the desired subjects
    is left untouched. Otherwise the stream is updated in place (messages are
    kept) to the desired subjects MERGED with any existing subject that does
    not overlap them, so hand-added subjects survive. Raises whatever the
    JetStream API raises; callers decide whether that is fatal.
    """
    desired = desired_a2ui_stream_subjects()
    try:
        info = await js_ctx.stream_info(A2UI_STREAM_NAME)
    except NotFoundError:
        await js_ctx.add_stream(
            name=A2UI_STREAM_NAME,
            subjects=desired,
            description=A2UI_STREAM_DESCRIPTION,
        )
        logger.info("Created NATS stream '%s' subjects=%s", A2UI_STREAM_NAME, desired)
        return

    current = list(info.config.subjects or [])
    merged = merge_a2ui_stream_subjects(current, desired)
    if sorted(current) == sorted(merged):
        logger.info("NATS stream '%s' already exists with subjects=%s", A2UI_STREAM_NAME, current)
        return

    await js_ctx.update_stream(config=dataclasses.replace(info.config, subjects=merged))
    added = [x for x in merged if x not in current]
    dropped = [x for x in current if x not in merged]
    logger.info(
        "Reconciled NATS stream '%s' subjects: added=%s dropped=%s kept=%s",
        A2UI_STREAM_NAME,
        added,
        dropped,
        [x for x in current if x in merged],
    )


async def setup_a2ui_stream() -> bool:
    """Run ensure_a2ui_stream against the live connection and record the result.

    Never raises: any failure keeps the NATS connection, clears the ready
    flag and gauge, and is logged with its traceback. Called at startup and
    from the NATS reconnected callback (a server restart without persistent
    storage loses the stream).
    """
    if js is None:
        _set_stream_ready(False)
        return False
    try:
        await ensure_a2ui_stream(js)
    # Deliberately broad: whatever goes wrong here (a JetStream API error, a
    # timeout, or an unexpected bug) must not crash startup or the reconnect
    # callback. It is not silent -- traceback logged, gauge 0, /healthz degraded.
    except Exception:  # noqa: BLE001
        logger.exception("A2UI JetStream stream setup failed; publishes will fail")
        _set_stream_ready(False)
        return False
    _set_stream_ready(True)
    return True


async def check_a2ui_stream() -> bool:
    """Cheap, cached re-check of the stream for /healthz.

    At most once per A2UI_STREAM_CHECK_TTL_SECONDS, calls stream_info with a
    short timeout and confirms every desired subject is still captured.
    A missing stream, a timeout or any error clears the flag. Read-only: it
    never creates or edits the stream (that happens at startup/reconnect).
    """
    if js is None:
        return False
    if time.monotonic() - _a2ui_stream_checked_at < A2UI_STREAM_CHECK_TTL_SECONDS:
        return _a2ui_stream_ready
    try:
        info = await asyncio.wait_for(
            js.stream_info(A2UI_STREAM_NAME), timeout=A2UI_STREAM_CHECK_TIMEOUT_SECONDS
        )
        current = list(info.config.subjects or [])
        ready = all(
            any(_subject_covers(c, d) for c in current)
            for d in desired_a2ui_stream_subjects()
        )
        if not ready:
            logger.warning(
                "NATS stream '%s' no longer captures the A2UI subjects (has %s)",
                A2UI_STREAM_NAME,
                current,
            )
    except NotFoundError:
        logger.warning("NATS stream '%s' is gone", A2UI_STREAM_NAME)
        ready = False
    except Exception as e:  # noqa: BLE001 - a probe must answer, not raise
        logger.warning("A2UI stream health check failed: %s", e)
        ready = False
    _set_stream_ready(ready)
    return ready


async def _on_nats_reconnected() -> None:
    logger.info("NATS reconnected; re-checking A2UI stream")
    await setup_a2ui_stream()


async def connect_nats() -> None:
    """Connect to NATS with JetStream enabled.

    Establishes the connection, then creates or reconciles the A2UI stream.

    Connecting retries up to 5 times with linear backoff (5s, 10s, 15s, 20s,
    25s). Stream setup runs after a successful connect and on every NATS
    reconnect, and is NOT part of that retry loop: a stream failure keeps the
    connection and is reported via `_a2ui_stream_ready`, the
    `a2ui_jetstream_stream_ready` gauge and /healthz.

    Side effects:
        - Sets global `nc`, `js`, `_a2ui_stream_ready`
        - Updates `nats_connected` and `a2ui_jetstream_stream_ready` gauges
    """
    global nc, js
    retry_count = 0
    max_retries = 5

    while retry_count < max_retries:
        try:
            logger.info(f"Connecting to NATS at {redact_url(NATS_URL)}...")
            nc = await nats.connect(NATS_URL, reconnected_cb=_on_nats_reconnected)
            js = nc.jetstream()
            break
        except Exception as e:
            retry_count += 1
            logger.warning(f"NATS connection failed (attempt {retry_count}/{max_retries}): {redact_url_in_text(e)}")
            await asyncio.sleep(5 * retry_count)
    else:
        logger.error("Failed to connect to NATS after max retries")
        nats_connected.set(0)
        _set_stream_ready(False)
        return

    nats_connected.set(1)
    logger.info("NATS connection established")

    # Stream setup is separate from the connect loop: a JetStream failure
    # must not re-dial NATS (the old loop opened a new connection per retry
    # without closing the last) or be mistaken for a connection failure. The
    # connection is kept and the failure is surfaced through /healthz and the
    # a2ui_jetstream_stream_ready gauge.
    await setup_a2ui_stream()

    # No durable JetStream geometry consumer is registered here. The old
    # one named stream "GEOMETRY" (never created; the stream is
    # GEOMETRY_CGP) and had no callback, so it either failed or would
    # have built an undrained backlog. Per-connection core NATS subs do
    # the forwarding (_js_geom_sub_active stays False); a durable belongs
    # here only together with a callback that forwards and acks.


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan.

    Args:
        app: FastAPI application instance.

    Yields:
        None: Control yields after startup completes, before shutdown begins.

    Startup actions:
        - Connect to NATS with JetStream
        - Create A2UI stream
        - Subscribe to geometry events

    Shutdown actions:
        - Close NATS connection
        - Reset connection gauge
    """
    # Startup
    await connect_nats()
    yield
    # Shutdown
    global nc
    if nc:
        await nc.close()
        nats_connected.set(0)


# FastAPI App
app = FastAPI(
    title="A2UI NATS Bridge",
    description="Bridges A2UI (Agent-to-User Interface) events to PMOVES NATS geometry bus",
    version="1.0.0",
    lifespan=lifespan
)


async def publish_a2ui_event(event: A2UIEvent) -> None:
    """Publish A2UI event to NATS.

    Raises:
        ConnectionError: If NATS is not connected
        RuntimeError: If publish fails
    """
    if nc is None:
        raise ConnectionError("NATS not connected, cannot publish event")

    try:
        # Publish to render subject
        subject = f"{A2UI_RENDER_SUBJECT}.{event.surface_id}" if event.surface_id else A2UI_RENDER_SUBJECT
        await js.publish(subject, event.to_nats_message(), stream=A2UI_STREAM_NAME)

        a2ui_events_published.labels(event_type=event.event_type).inc()
        logger.info(f"Published A2UI event: {event.event_type} (surface: {event.surface_id})")

    except Exception as e:
        logger.error(f"Failed to publish A2UI event: {e}")
        raise RuntimeError(f"NATS publish failed: {e}") from e


async def handle_user_action(action: dict[str, Any]) -> None:
    """Handle user action from UI, forward to A2UI agent.

    Raises:
        ConnectionError: If NATS is not connected
        RuntimeError: If publish fails
    """
    action_name = action.get("name", "unknown")
    surface_id = action.get("surfaceId", "")
    action.get("context", {})

    logger.info(f"User action: {action_name} on surface {surface_id}")

    # Publish user action for agents to handle
    event = A2UIEvent(
        surface_id=surface_id,
        event_type=A2UI_USER_ACTION,
        payload=action
    )
    await publish_a2ui_event(event)


@app.get("/healthz")
async def health_check():
    """Health check endpoint.

    Returns 'healthy' only if NATS is connected AND the A2UI JetStream stream
    is set up; 'degraded' otherwise. HTTP status stays 200 either way: the
    compose and Dockerfile healthchecks use urllib.urlopen, which treats any
    non-2xx as a failed probe, and a missing stream is a degraded bridge
    (WebSocket forwarding still works), not a dead one.

    The stream state is re-checked at most every A2UI_STREAM_CHECK_TTL_SECONDS
    (short timeout), so a stream deleted after startup turns this degraded.
    """
    nats_status = bool(nc and nc.is_connected)
    stream_status = bool(nats_status and await check_a2ui_stream())
    overall_status = "healthy" if stream_status else "degraded"

    return {
        "status": overall_status,
        "nats_connected": nats_status,
        "a2ui_stream": stream_status,
        "active_websockets": len(active_ws_connections),
        "active_surfaces": list(connected_a2ui_surfaces.keys()),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint."""
    return Response(content=generate_latest(), media_type="text/plain")


@app.post("/api/v1/a2ui")
async def a2ui_endpoint(data: dict[str, Any]):
    """REST endpoint for A2UI events.

    Accepts A2UI JSON format and publishes to NATS.
    """
    a2ui_events_received.inc()
    try:
        event = A2UIEvent.from_a2ui_dict(data)
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        await publish_a2ui_event(event)
    except (ConnectionError, RuntimeError) as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    return {
        "status": "published",
        "surface_id": event.surface_id,
        "event_type": event.event_type
    }


@app.post("/api/v1/action")
async def user_action_endpoint(action: dict[str, Any]):
    """Handle user action from UI.

    Returns 200 even if NATS unavailable (logs warning for debugging).
    """
    try:
        await handle_user_action(action)
    except (ConnectionError, RuntimeError) as e:
        logger.warning(f"User action failed to publish: {e}")
        # Return 200 to avoid disrupting UI, but log the error
    return {"status": "handled"}


@app.post("/api/v1/simulate")
async def simulate_a2ui_event():
    """Simulate an A2UI event for testing."""
    mock_event = A2UIEvent(
        surface_id="test_surface",
        event_type=A2UI_SURFACE_UPDATE,
        payload={
            "surfaceId": "test_surface",
            "components": [
                {
                    "id": "root",
                    "component": "Column",
                    "children": ["title", "button"]
                },
                {
                    "id": "title",
                    "component": "Text",
                    "text": "Hello from A2UI!"
                },
                {
                    "id": "button_text",
                    "component": "Text",
                    "text": "Click Me"
                },
                {
                    "id": "button",
                    "component": "Button",
                    "child": "button_text",
                    "action": {"name": "test_action"}
                }
            ]
        }
    )
    try:
        await publish_a2ui_event(mock_event)
    except (ConnectionError, RuntimeError) as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    return {
        "status": "simulated",
        "surface_id": mock_event.surface_id,
        "nats_subject": A2UI_RENDER_SUBJECT
    }


@app.websocket("/ws/a2ui")
async def a2ui_agent_websocket(websocket: WebSocket):
    """WebSocket for A2UI agents to push UI updates.

    Accepts A2UI JSONL format (one JSON object per line).
    """
    await websocket.accept()
    active_ws_connections.add(websocket)
    active_websockets.set(len(active_ws_connections))
    client_id = f"{websocket.client.host}:{websocket.client.port}"
    logger.info(f"A2UI agent WebSocket connected: {client_id}")

    try:
        while True:
            data = await websocket.receive_text()

            # Handle JSONL format (one JSON per line)
            lines = data.strip().split("\n")
            for line in lines:
                line = line.strip()
                if not line:
                    continue

                try:
                    a2ui_dict = json.loads(line)
                    a2ui_events_received.inc()

                    # Extract event type and surface ID
                    event_type = list(a2ui_dict.keys())[0] if a2ui_dict else "unknown"
                    payload = a2ui_dict[event_type] if event_type else {}
                    surface_id = payload.get("surfaceId", "")

                    # Track surface
                    if surface_id and event_type in (A2UI_CREATE_SURFACE, A2UI_BEGIN_RENDERING):
                        connected_a2ui_surfaces[surface_id] = client_id
                        logger.info(f"Surface registered: {surface_id} from {client_id}")
                    elif surface_id and event_type == A2UI_CLOSE_SURFACE:
                        connected_a2ui_surfaces.pop(surface_id, None)
                        logger.info(f"Surface closed: {surface_id}")

                    # Create and publish event
                    event = A2UIEvent.from_a2ui_dict(a2ui_dict)
                    await publish_a2ui_event(event)

                except json.JSONDecodeError as e:
                    logger.warning(f"Invalid JSON from agent: {e}")
                    await websocket.send_json({"error": "Invalid JSON format"})
                except (ValueError, TypeError) as e:
                    logger.warning(f"Invalid A2UI event: {e}")
                    await websocket.send_json({"error": f"Invalid event: {e}"})
                except (ConnectionError, RuntimeError) as e:
                    logger.error(f"NATS error: {e}")
                    await websocket.send_json({"error": "NATS unavailable"})
                except Exception as e:
                    logger.warning(f"Error processing A2UI event: {e}")

    except WebSocketDisconnect:
        logger.info(f"A2UI agent WebSocket disconnected: {client_id}")
    finally:
        active_ws_connections.discard(websocket)
        active_websockets.set(len(active_ws_connections))
        # Remove surfaces from this client
        to_remove = [sid for sid, cid in connected_a2ui_surfaces.items() if cid == client_id]
        for sid in to_remove:
            connected_a2ui_surfaces.pop(sid, None)


@app.websocket("/ws/client")
async def client_websocket(websocket: WebSocket):
    """WebSocket for PMOVES UI clients to receive A2UI updates.

    Clients connect here to receive real-time UI updates from A2UI agents.
    """
    await websocket.accept()
    active_ws_connections.add(websocket)
    active_websockets.set(len(active_ws_connections))
    client_id = f"{websocket.client.host}:{websocket.client.port}"
    logger.info(f"Client WebSocket connected: {client_id}")

    # Subscribe to NATS messages
    async def a2ui_handler(msg):
        """Forward NATS A2UI messages to WebSocket client."""
        try:
            data = json.loads(msg.data.decode())
            # Send as JSONL (one JSON per line) for A2UI format compatibility
            line = json.dumps(data)
            await websocket.send_text(line + "\n")
            a2ui_events_forwarded.inc()
        except Exception as e:
            logger.warning(f"Failed to forward A2UI message: {e}")

    async def geometry_handler(msg):
        """Forward NATS geometry.cgp.v1 messages to WebSocket client.

        Wraps the payload in a room envelope so the frontend can route it
        to the geometry/cymatic visualization room.
        """
        try:
            payload = json.loads(msg.data.decode())
            passes, reject_reason = cgp_passes_signature_gate(payload)
            if not passes:
                geometry_events_rejected.labels(reason=reject_reason).inc()
                logger.warning(
                    f"Dropped geometry message from {msg.subject}: "
                    f"CHIT signature gate rejected it ({reject_reason})"
                )
                return
            envelope = {
                "room": GEOMETRY_WS_ROOM,
                "subject": msg.subject,
                "data": payload,
            }
            await websocket.send_text(json.dumps(envelope) + "\n")
            geometry_events_forwarded.inc()
        except Exception as e:
            logger.warning(f"Failed to forward geometry message: {e}")

    async def room_session_handler(msg):
        """Per-client NATS callback. Delegates to the module-level
        ``forward_room_session_event`` so unit tests can call the canonical
        implementation directly. The closure captures ``websocket`` so the
        nats-py callback signature is preserved.
        """
        return await forward_room_session_event(msg, websocket)

    async def config_reloaded_handler(msg):
        """Per-client NATS callback. Same pattern as ``room_session_handler``."""
        return await forward_config_reloaded_event(msg, websocket)

    sub = None
    geom_sub = None
    room_session_sub = None
    config_reloaded_sub = None
    try:
        if nc:
            # Subscribe to all A2UI events
            sub = await nc.subscribe("a2ui.>", cb=a2ui_handler)
            logger.info(f"Forwarding A2UI events to {client_id}")

            # Subscribe to geometry CGP events only when the startup JetStream
            # consumer is not active; otherwise that consumer handles delivery.
            if not _js_geom_sub_active:
                geom_sub = await nc.subscribe(GEOMETRY_CGP_SUBJECT, cb=geometry_handler)
                logger.info(f"Forwarding {GEOMETRY_CGP_SUBJECT} -> room '{GEOMETRY_WS_ROOM}' to {client_id}")

            # P7 room lifecycle (open-room lane, 2026-07-20).
            # Per-client subscription mirrors the geometry pattern; the A2UI
            # renderer can subscribe to the p7-rooms envelope and reflect
            # room stage transitions in real-time.
            room_session_sub = await nc.subscribe(
                P7_ROOM_SESSION_UPDATED_SUBJECT, cb=room_session_handler
            )
            logger.info(
                f"Forwarding {P7_ROOM_SESSION_UPDATED_SUBJECT} -> room "
                f"'{P7_WS_ROOM}' to {client_id}"
            )
            config_reloaded_sub = await nc.subscribe(
                P7_CONFIG_RELOADED_SUBJECT, cb=config_reloaded_handler
            )
            logger.info(
                f"Forwarding {P7_CONFIG_RELOADED_SUBJECT} -> room "
                f"'{P7_WS_ROOM}' to {client_id}"
            )

            # Keep connection alive
            while True:
                await asyncio.sleep(30)
                await websocket.send_json({"type": "heartbeat"})

    except WebSocketDisconnect:
        logger.info(f"Client WebSocket disconnected: {client_id}")
    finally:
        active_ws_connections.discard(websocket)
        active_websockets.set(len(active_ws_connections))
        if sub:
            await sub.unsubscribe()
        if geom_sub:
            await geom_sub.unsubscribe()
        if room_session_sub:
            await room_session_sub.unsubscribe()
        if config_reloaded_sub:
            await config_reloaded_sub.unsubscribe()


def main() -> None:
    """Run the A2UI NATS bridge server.

    Starts the uvicorn server on all interfaces (0.0.0.0) with the configured PORT.

    Environment variables:
        PORT: Server port (default: 9224)
        NATS_URL: NATS server URL (default: nats://nats:4222)
    """
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
