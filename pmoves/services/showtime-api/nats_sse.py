"""NATS to SSE bridge.

Subscribes to multiple NATS subjects and fans out messages
as Server-Sent Events via FastAPI StreamingResponse.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import AsyncGenerator

from nats.aio.client import Client as NATS

from prometheus_client import Counter

logger = logging.getLogger("showtime.nats_sse")

SSE_MESSAGES_DROPPED = Counter(
    "showtime_sse_messages_dropped_total",
    "SSE messages dropped due to full queue",
)

NATS_URL = os.environ.get("NATS_URL", "nats://localhost:4222")

# Subjects to subscribe to for the SSE stream.
#
# The A2UI NATS bridge publishes ``a2ui.render.v1.<surfaceId>`` whenever a
# render names a surface, and the bare ``a2ui.render.v1`` only when it does not
# (pmoves/services/a2ui-nats-bridge/bridge.py). Subscribing to the exact subject
# alone meant every per-surface render was invisible to Showtime, so both forms
# are listed. Under NATS wildcard rules ``a2ui.render.v1.>`` needs at least one
# more token, so the two patterns are disjoint. ``_owning_pattern`` keeps any
# overlap between two entries here from producing a duplicate event.
SSE_SUBJECTS = [
    "a2ui.render.v1",
    "a2ui.render.v1.>",
    "geometry.cgp.v1",
    "geometry.packet.encoded.v1",
    "ingest.>",
    "botz.heartbeat.v1",
    "showtime.>",
]

# Seconds between keepalive comments while the queue is idle.
KEEPALIVE_SECONDS = 15.0


def subject_matches(pattern: str, subject: str) -> bool:
    """Return True when ``subject`` matches the NATS subscription ``pattern``.

    ``*`` matches exactly one token; ``>`` matches one or more trailing tokens.
    An empty subject matches nothing.
    """
    if not subject:
        return False
    p_tokens = pattern.split(".")
    s_tokens = subject.split(".")
    for i, tok in enumerate(p_tokens):
        if tok == ">":
            return len(s_tokens) > i
        if i >= len(s_tokens):
            return False
        if tok != "*" and tok != s_tokens[i]:
            return False
    return len(p_tokens) == len(s_tokens)


def unique_subjects(patterns) -> tuple[str, ...]:
    """``patterns`` with repeated entries removed, first occurrence kept, in order."""
    return tuple(dict.fromkeys(patterns))


def _owning_pattern(subject: str, patterns) -> str | None:
    """First pattern in ``patterns`` that matches ``subject``.

    NATS delivers one copy of a message per matching subscription. Only the
    subscription whose pattern owns the subject forwards its copy. Given a
    pattern list with no repeated entries, that is exactly one SSE event per
    message. A repeated entry would make two subscriptions share one owner
    pattern and double-forward, so ``nats_event_generator`` subscribes to
    ``unique_subjects(SSE_SUBJECTS)``, which makes the guarantee unconditional.
    The check is per-subscription, never content-based, so a legitimately
    repeated message is not collapsed.
    """
    for pattern in patterns:
        if subject_matches(pattern, subject):
            return pattern
    return None


async def nats_event_generator() -> AsyncGenerator[str, None]:
    """Connect to NATS and yield SSE-formatted events."""
    nc = NATS()
    queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue(maxsize=256)
    closed = asyncio.Event()
    _drop_count = 0

    # Captured once: the owner check must use exactly the list that was
    # subscribed, so a later mutation of SSE_SUBJECTS cannot make every
    # subscription defer to a pattern nobody holds and drop silently.
    subjects = unique_subjects(SSE_SUBJECTS)

    async def _disconnected_cb():
        logger.warning("NATS disconnected for SSE bridge; client will try to reconnect")

    async def _closed_cb():
        logger.info("NATS connection closed for SSE bridge; ending SSE stream")
        closed.set()

    try:
        await nc.connect(
            NATS_URL,
            disconnected_cb=_disconnected_cb,
            closed_cb=_closed_cb,
        )
        logger.info("NATS connected for SSE bridge at %s", NATS_URL)
    except Exception as exc:
        logger.error("NATS connection failed: %s", exc)
        yield f"event: showtime.error\ndata: {json.dumps({'error': 'NATS connection failed', 'detail': str(exc)})}\n\n"
        return

    def _make_handler(pattern: str):
        async def _handler(msg):
            nonlocal _drop_count
            owner = _owning_pattern(msg.subject, subjects)
            if owner is not None and owner != pattern:
                # Another subscription owns this subject and forwards its own
                # copy; skip ours to avoid a duplicate event.
                return
            try:
                queue.put_nowait((msg.subject, msg.data))
            except asyncio.QueueFull:
                SSE_MESSAGES_DROPPED.inc()
                _drop_count += 1
                if _drop_count % 100 == 1:
                    logger.warning("SSE queue full, dropped %d messages total", _drop_count)

        return _handler

    subs = []
    # Subscribing and the first yield sit inside the try so a partial
    # subscribe failure, a cancellation mid-subscribe, or a client that
    # disconnects at the first frame still unsubscribes and drains.
    try:
        for subject in subjects:
            sub = await nc.subscribe(subject, cb=_make_handler(subject))
            subs.append(sub)

        # Send initial connection event
        yield f"event: showtime.connected\ndata: {json.dumps({'subjects': list(subjects)})}\n\n"

        while True:
            try:
                subject, data = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SECONDS)
            except asyncio.TimeoutError:
                if closed.is_set():
                    # The connection is gone for good; end the stream rather
                    # than send keepalives over a dead subscription forever.
                    break
                # Send keepalive comment to prevent connection timeout
                yield ": keepalive\n\n"
                continue
            try:
                payload = json.loads(data)
            except (json.JSONDecodeError, UnicodeDecodeError):
                payload = {"raw": data.decode("utf-8", errors="replace")}
            yield f"event: {subject}\ndata: {json.dumps(payload)}\n\n"
    except asyncio.CancelledError:
        pass
    finally:
        for sub in subs:
            try:
                await sub.unsubscribe()
            except Exception as exc:
                logger.debug("Failed to unsubscribe: %s", exc)
        if nc.is_connected:
            await nc.drain()
