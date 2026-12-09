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

# Subjects every SSE stream subscribes to. This is exactly the list main has
# always used: per-surface A2UI renders are NOT here.
SSE_SUBJECTS = [
    "a2ui.render.v1",
    "geometry.cgp.v1",
    "geometry.packet.encoded.v1",
    "ingest.>",
    "botz.heartbeat.v1",
    "showtime.>",
]

# Per-surface A2UI renders, opt-in.
#
# The A2UI NATS bridge publishes ``a2ui.render.v1.<surfaceId>`` whenever a
# render names a surface, and the bare ``a2ui.render.v1`` only when it does not
# (pmoves/services/a2ui-nats-bridge/bridge.py). ``/sse/events`` is
# unauthenticated and has no surface filter, so forwarding every surface would
# hand private room state (e.g. darkxsides) to any client that can reach it.
# Least privilege is therefore enforced at the subscription, not by a filter:
#
#   SHOWTIME_A2UI_SURFACES unset/empty -> no per-surface subscription at all
#                                         (identical to main)
#   SHOWTIME_A2UI_SURFACES=a,b         -> exact a2ui.render.v1.a and .b only
#   SHOWTIME_A2UI_SURFACES=*           -> a2ui.render.v1.> (every surface)
A2UI_RENDER_SUBJECT = "a2ui.render.v1"
A2UI_SURFACES_ENV = "SHOWTIME_A2UI_SURFACES"
_SUBJECT_TOKEN_FORBIDDEN = frozenset(".*>")


def a2ui_surface_subjects(raw: str | None) -> tuple[str, ...]:
    """Per-surface render subjects allowed by a ``SHOWTIME_A2UI_SURFACES`` value.

    Empty or unset yields nothing. The literal ``*`` (alone or among ids) yields
    the single wildcard ``a2ui.render.v1.>``. Otherwise each comma-separated id
    becomes one exact subject. An id that is not a single NATS subject token
    (contains ``.``, ``*``, ``>`` or whitespace) is skipped, so a typo can never
    widen the subscription.
    """
    items = [item.strip() for item in (raw or "").split(",")]
    items = [item for item in items if item]
    if not items:
        return ()
    if "*" in items:
        return (f"{A2UI_RENDER_SUBJECT}.>",)
    subjects = []
    for item in items:
        if _SUBJECT_TOKEN_FORBIDDEN & set(item) or any(ch.isspace() for ch in item):
            logger.warning(
                "Ignoring invalid %s entry (not a single subject token)", A2UI_SURFACES_ENV
            )
            continue
        subjects.append(f"{A2UI_RENDER_SUBJECT}.{item}")
    return unique_subjects(subjects)


def a2ui_surface_mode(surface_subjects) -> str:
    """Human-readable mode for logs: ``off``, ``all`` or ``allowlist(n)``."""
    if not surface_subjects:
        return "off"
    if surface_subjects == (f"{A2UI_RENDER_SUBJECT}.>",):
        return "all"
    return f"allowlist({len(surface_subjects)})"


def stream_subjects(raw: str | None = None) -> tuple[str, ...]:
    """Subjects one SSE stream subscribes to: ``SSE_SUBJECTS`` plus the allowed surfaces."""
    if raw is None:
        raw = os.environ.get(A2UI_SURFACES_ENV, "")
    return unique_subjects(list(SSE_SUBJECTS) + list(a2ui_surface_subjects(raw)))


def log_a2ui_surface_mode() -> str:
    """Log which per-surface mode is active (subjects only, never payloads)."""
    surface_subjects = a2ui_surface_subjects(os.environ.get(A2UI_SURFACES_ENV, ""))
    mode = a2ui_surface_mode(surface_subjects)
    if mode == "all":
        logger.warning(
            "A2UI per-surface renders: ALL surfaces (%s=*). /sse/events is "
            "unauthenticated; keep it on loopback.",
            A2UI_SURFACES_ENV,
        )
    else:
        logger.info(
            "A2UI per-surface renders: %s %s",
            mode,
            list(surface_subjects) if surface_subjects else "",
        )
    return mode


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
    ``stream_subjects()``, de-duplicated in order, which makes the guarantee
    unconditional.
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
    # subscribed, so a later mutation of SSE_SUBJECTS (or the allowlist env)
    # cannot make every subscription defer to a pattern nobody holds and drop
    # silently.
    subjects = stream_subjects()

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


# Startup: report the per-surface mode once per process.
log_a2ui_surface_mode()
