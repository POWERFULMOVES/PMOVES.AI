#!/usr/bin/env python3
"""Shape Attestation Bridge — closes the raw→shaped→attested→HiRAG pipeline.

Subscribes to content.lexicon.shaped.v1 (published by spark-shape-worker and
content-provenance-gate), CHIT-signs each packet, and republishes to:
  - content.provenance.attested.v1 (CHIT-attested shaped packets)
  - content.hirag.accepted.v1 (ready for HiRAG indexing)

This bridges the gap where spark-shape-worker publishes shaped packets but
nobody attests them or forwards to HiRAG.

Pipeline: raw → shaped (spark-shape-worker) → attested (this bridge) → accepted → HiRAG

Health
------
``GET /healthz`` on the loopback interface (``HEALTH_BIND``:``HEALTH_PORT``,
default ``127.0.0.1:8127``) reports READINESS, not existence: 200 only while the
NATS leg is connected AND the subscription is in place, 503 otherwise. That is
what the compose healthcheck probes, so a dead broker marks the container
unhealthy instead of leaving it green -- the ``green-healthz-dead-deps`` trap in
``pmoves/docs/danger-room/anti-patterns.md``. A probe that only asked whether
PID 1 existed could never report the broker's death.

Environment:
  - NATS_URL (or NATS_HOST / NATS_PORT, or NATS_URL_FILE)
  - CHIT_PASSPHRASE (or CHIT_PASSPHRASE_FILE) — absent means advisory (unsigned) mode
  - ATTEST_SUBSCRIBE_SUBJECT, ATTESTED_SUBJECT, ACCEPTED_SUBJECT
  - HEALTH_BIND (default 127.0.0.1), HEALTH_PORT (default 8127)
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
import signal
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from nats.aio.client import Client as NATS

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

SERVICE_NAME = "shape-attestation-bridge"
SERVICE_VERSION = "1.0.0"
HEALTH_BIND = os.environ.get("HEALTH_BIND", "127.0.0.1")
# Container-internal only: never published, so it is not a host-port registry slot.
HEALTH_PORT = int(os.environ.get("HEALTH_PORT", "8127"))
_HEALTH_PATH = "/healthz"
_STATUS_LINES = {200: "200 OK", 404: "404 Not Found", 503: "503 Service Unavailable"}
_MAX_REQUEST_LINES = 64

EXIT_OK = 0
EXIT_NATS_UNAVAILABLE = 1


def _load_secret(key: str, default: str = "") -> str:
    val = os.environ.get(key)
    if val:
        return val
    file_path = os.environ.get(f"{key}_FILE")
    if file_path and os.path.exists(file_path):
        with open(file_path, encoding="utf-8") as fh:
            return fh.read().strip()
    return default


def _resolve_nats_url() -> str:
    url = _load_secret("NATS_URL")
    if url:
        return url
    host = os.environ.get("NATS_HOST", "nats")
    port = os.environ.get("NATS_PORT", "4222")
    return f"nats://{host}:{port}"


def _redact_url(url: str) -> str:
    try:
        parsed = urlparse(url)
        if parsed.password:
            netloc = parsed.netloc.replace(f":{parsed.password}@", ":***@")
            return url.replace(parsed.netloc, netloc)
    except Exception:
        pass
    return url


def _nats_host(url: str) -> str:
    """Return ``scheme://host:port`` for a NATS URL, with any userinfo dropped.

    The /healthz body carries this instead of the URL: the URL embeds the
    broker password, and a health endpoint is readable by anything that can
    reach it.
    """
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "nats"
        port = parsed.port or 4222
        return f"{parsed.scheme or 'nats'}://{host}:{port}"
    except Exception:
        return "nats://nats:4222"


def _chit_attest(payload: dict, passphrase: str) -> dict:
    """CHIT HMAC-SHA256 attestation for shaped content packets."""
    ts = datetime.now(timezone.utc).isoformat()
    attest_id = str(uuid.uuid4())
    payload["attestation"] = {
        "id": attest_id,
        "timestamp": ts,
        "agent": SERVICE_NAME,
        "node": os.environ.get("PMOVES_NODE_ID", "unknown"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    sig = hmac.new(passphrase.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    payload["attestation"]["sig"] = {
        "alg": "HMAC-SHA256",
        "kid": SERVICE_NAME,
        "hmac": sig,
    }
    return payload


def _build_accepted_packet(attested: dict) -> dict:
    """Build HiRAG accepted packet preserving all content contract fields."""
    packet = {
        "id": attested.get("id", f"hirag-accept-{attested.get('attestation', {}).get('id', str(uuid.uuid4())[:8])}"),
        "timestamp": attested.get("timestamp", datetime.now(timezone.utc).isoformat()),
        "source": {
            "agent": SERVICE_NAME,
            "original_source": attested.get("source", {}),
        },
        "attestation": attested.get("attestation", {}),
        "hirag_namespace": os.environ.get("HIRAG_NAMESPACE", "default"),
        "status": "accepted",
    }
    # Preserve all content contract fields from the shaped packet
    for key in ("content", "lexicon", "anchors", "semantic_density", "noise_score", "metadata"):
        if key in attested:
            packet[key] = attested[key]
    return packet


class BridgeState:
    """Readiness state shared between the NATS loop and the /healthz responder.

    ``nc`` is set once the broker connection is established and ``subscribed``
    once the subscription is in place; the health responder reads both, so it
    reports what the bridge can actually do right now.

    A plain class rather than a dataclass on purpose: the unit tests load this
    file through ``importlib`` without registering it in ``sys.modules``, and a
    dataclass resolves its own module there at class-creation time.
    """

    def __init__(self, started_at: float) -> None:
        """Record the monotonic start time; every other field starts unready."""
        self.started_at = started_at
        self.nc: Optional[NATS] = None
        self.subscribed = False
        self.subscribe_subject = ""
        self.attested_subject = ""
        self.accepted_subject = ""
        self.nats_host = ""
        self.chit_strict = False
        self.processed = 0
        self.attested = 0
        self.errors = 0

    @property
    def connected(self) -> bool:
        """True while the NATS client reports a live connection."""
        return self.nc is not None and bool(self.nc.is_connected)

    @property
    def ready(self) -> bool:
        """True when a shaped packet arriving now would be attested and forwarded."""
        return self.connected and self.subscribed

    def health(self) -> Dict[str, Any]:
        """Return the /healthz body: readiness plus the per-dependency NATS leg."""
        return {
            "status": "ok" if self.ready else "degraded",
            "service": SERVICE_NAME,
            "version": SERVICE_VERSION,
            "ready": self.ready,
            "uptime_seconds": round(time.monotonic() - self.started_at, 1),
            "nats": {
                "connected": self.connected,
                "subscribed": self.subscribed,
                "host": self.nats_host,
            },
            "subjects": {
                "subscribe": self.subscribe_subject,
                "publish": [self.attested_subject, self.accepted_subject],
            },
            "chit_strict": self.chit_strict,
            "counters": {
                "processed": self.processed,
                "attested": self.attested,
                "errors": self.errors,
            },
        }


async def _handle_health(state: BridgeState, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Answer ``GET /healthz`` with the state snapshot; 404 for anything else.

    200 only when ``state.ready`` -- a degraded bridge answers 503, which makes
    the compose probe (``urllib.request.urlopen``) exit non-zero. The request
    headers are drained before the reply because closing a socket that still
    holds unread bytes sends RST, and the probe can lose a response it should
    have read.
    """
    try:
        request_line = await asyncio.wait_for(reader.readline(), timeout=5)
        for _ in range(_MAX_REQUEST_LINES):
            try:
                line = await asyncio.wait_for(reader.readline(), timeout=5)
            except asyncio.TimeoutError:
                break
            if line in (b"", b"\r\n", b"\n"):
                break
        method, _, rest = request_line.decode("latin-1").strip().partition(" ")
        path = rest.split(" ", 1)[0].split("?", 1)[0]
        if method == "GET" and path == _HEALTH_PATH:
            code = 200 if state.ready else 503
            payload = json.dumps(state.health()).encode("utf-8")
        else:
            code = 404
            payload = b'{"error":"not found"}'
        writer.write(
            (
                f"HTTP/1.1 {_STATUS_LINES[code]}\r\n"
                "Content-Type: application/json\r\n"
                "Cache-Control: no-store\r\n"
                f"Content-Length: {len(payload)}\r\n"
                "Connection: close\r\n\r\n"
            ).encode("ascii")
            + payload
        )
        await writer.drain()
    except Exception as e:  # noqa: BLE001 — a failed probe must not kill the loop
        logger.warning("health request failed: %s", type(e).__name__)
    finally:
        writer.close()
        with contextlib.suppress(Exception):  # pragma: no cover - platform dependent
            await writer.wait_closed()


async def _start_health_server(state: BridgeState) -> asyncio.AbstractServer:
    """Bind the loopback /healthz responder. A failed bind raises (loud at startup)."""
    server = await asyncio.start_server(
        lambda reader, writer: _handle_health(state, reader, writer), HEALTH_BIND, HEALTH_PORT
    )
    logger.info("healthz listening on http://%s:%d%s", HEALTH_BIND, HEALTH_PORT, _HEALTH_PATH)
    return server


async def run_bridge(state: BridgeState, stop_event: asyncio.Event) -> int:
    """Connect, subscribe and pump until ``stop_event``; return a process exit code."""
    nc = NATS()
    nats_url = _resolve_nats_url()
    chit_passphrase = _load_secret("CHIT_PASSPHRASE")
    sub_subject = os.environ.get("ATTEST_SUBSCRIBE_SUBJECT", "content.lexicon.shaped.v1")
    attested_subject = os.environ.get("ATTESTED_SUBJECT", "content.provenance.attested.v1")
    accepted_subject = os.environ.get("ACCEPTED_SUBJECT", "content.hirag.accepted.v1")
    state.subscribe_subject = sub_subject
    state.attested_subject = attested_subject
    state.accepted_subject = accepted_subject
    state.nats_host = _nats_host(nats_url)
    state.chit_strict = bool(chit_passphrase)
    # nats-py invokes closed_cb for OUR OWN drain/close too, so the two close
    # paths are told apart by these flags rather than by the callback.
    closed_for_good = False
    shutting_down = False

    async def _on_disconnected() -> None:
        logger.warning("NATS connection lost — reconnecting")

    async def _on_reconnected() -> None:
        logger.info("NATS reconnected at %s", _redact_url(nats_url))

    async def _on_closed() -> None:
        nonlocal closed_for_good
        if shutting_down:
            return
        # The client has given up reconnecting; this process can never resume,
        # so stop and let the restart policy start a fresh one (health stays 503
        # until then).
        closed_for_good = True
        state.subscribed = False
        logger.error("NATS connection closed for good — exiting so the service restarts")
        stop_event.set()

    async def message_handler(msg) -> None:
        """Attest one shaped packet and publish the attested + accepted forms."""
        try:
            payload = json.loads(msg.data.decode())
            if not isinstance(payload, dict):
                logger.warning("Non-object JSON on %s — skipping", msg.subject)
                state.errors += 1
                return

            # CHIT attest the shaped packet
            if chit_passphrase:
                attested = _chit_attest(payload.copy(), chit_passphrase)
                state.attested += 1
            else:
                logger.debug("CHIT_PASSPHRASE not set — forwarding unsigned (advisory mode)")
                attested = payload

            # Publish attested packet
            await nc.publish(attested_subject, json.dumps(attested, default=str).encode())

            # Build and publish accepted packet for HiRAG
            accepted = _build_accepted_packet(attested)
            await nc.publish(accepted_subject, json.dumps(accepted, default=str).encode())

            state.processed += 1
            shaped_id = payload.get("id", "unknown")
            logger.info("Attested %s → %s + %s", shaped_id, attested_subject, accepted_subject)

        except json.JSONDecodeError:
            logger.error("JSON decode error on %s", msg.subject)
            state.errors += 1
        except Exception as e:  # noqa: BLE001
            logger.error("Error attesting packet: %s", type(e).__name__)
            state.errors += 1

    try:
        await nc.connect(
            nats_url,
            connect_timeout=10,
            disconnected_cb=_on_disconnected,
            reconnected_cb=_on_reconnected,
            closed_cb=_on_closed,
        )
    except Exception as e:
        logger.error("Failed to connect to NATS: %s", type(e).__name__)
        return EXIT_NATS_UNAVAILABLE
    state.nc = nc
    logger.info("Connected to NATS at %s", _redact_url(nats_url))
    logger.info("CHIT strict mode: %s", state.chit_strict)

    await nc.subscribe(sub_subject, cb=message_handler)
    state.subscribed = True
    logger.info("Subscribed to %s, publishing to %s + %s", sub_subject, attested_subject, accepted_subject)

    try:
        await stop_event.wait()
    finally:
        state.subscribed = False
        shutting_down = True
        with contextlib.suppress(Exception):  # drain refuses while reconnecting / already closed
            await nc.drain()
        if not nc.is_closed:
            with contextlib.suppress(Exception):  # pragma: no cover - transport teardown
                await nc.close()
    return EXIT_NATS_UNAVAILABLE if closed_for_good else EXIT_OK


async def main() -> int:
    """Serve /healthz and run the bridge; return the process exit code."""
    state = BridgeState(started_at=time.monotonic())
    server = await _start_health_server(state)
    stop_event = asyncio.Event()

    def _signal_handler(*_: Any) -> None:
        """Request a clean drain on SIGTERM / SIGINT."""
        stop_event.set()

    signal.signal(signal.SIGTERM, _signal_handler)
    signal.signal(signal.SIGINT, _signal_handler)

    try:
        return await run_bridge(state, stop_event)
    finally:
        logger.info(
            "Processed=%d Attested=%d Errors=%d — closing", state.processed, state.attested, state.errors
        )
        server.close()
        await server.wait_closed()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
