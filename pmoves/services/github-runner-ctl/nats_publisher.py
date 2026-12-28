"""
NATS event publishing for GitHub Runner Controller.

Following PMOVES SDK pattern: standardized event envelope format
with correlation IDs, versioning, and source attribution.
"""

import asyncio
import json
import logging
import re
import uuid
import datetime
from datetime import timezone
from typing import Any, Dict, Optional
from urllib.parse import urlsplit, urlunsplit

from nats.aio.client import Client as NATS

from metrics import NATS_EVENTS_PUBLISHED, NATS_EVENTS_FAILED

logger = logging.getLogger("github-runner-ctl")


#: Replaces userinfo that could not be split safely.
_REDACTED = "<redacted>"
#: A scheme-less server address is read as if it carried this scheme; nats-py does the same.
_ASSUMED_SCHEME = "nats://"
#: A run of non-blank characters inside free text: a URL or an address ends at
#: whitespace or at a quote.
_TOKEN_IN_TEXT = re.compile(r"[^\s'\"<>]+")
#: Trailing punctuation of a token: kept out of the redaction and put back after it.
_TOKEN_TAIL = ".,;:!?)])"
#: ``host:port`` (or ``[v6-host]:port``) as the authority of a URL.
_HOST_PORT = re.compile(r"^(?:\[[^\]]*\]|[^:/]+):[0-9]+$")


def _strip_userinfo(url: str) -> str:
    """Return *url* without the ``user:password@`` part of its netloc."""
    parts = urlsplit(url)
    if not parts.netloc or "@" not in parts.netloc:
        return url
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = host
    if parts.port is not None:
        netloc = f"{netloc}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def redact_nats_url(url: str) -> str:
    """Return *url* with its userinfo removed, safe to put in a log line.

    ``NATS_URL`` carries the broker password in the URL, so the URL as
    configured must never be logged. A value without userinfo comes back
    unchanged::

        nats://nats:4222              ->  nats://nats:4222
        nats://<user>:<password>@nats:4222  ->  nats://nats:4222

    A scheme-less value such as ``user:secret@nats:4222`` is redacted as if
    it were ``nats://...`` and returned without the added scheme. Anything
    that cannot be split safely -- a password containing an unescaped ``/``,
    ``?`` or ``#``, a comma-separated server list, an unparseable port, an
    ``@`` left over after the split -- becomes ``<redacted>`` rather than
    risk echoing part of a credential.

    Never raises.
    """
    try:
        if not url or "@" not in url:
            return url
        if "://" in url:
            result = _strip_userinfo(url)
        else:
            result = _strip_userinfo(f"{_ASSUMED_SCHEME}{url}")
            if not result.startswith(_ASSUMED_SCHEME):
                return _REDACTED
            result = result[len(_ASSUMED_SCHEME):]
        return result if "@" not in result else _REDACTED
    except Exception:
        return _REDACTED


def _redact_token(token: str) -> str:
    """Return one token of free text with its credentials removed. Fail-closed.

    A token holding an ``@`` is an address, with or without a scheme, and goes
    through :func:`redact_nats_url`: everything before the ``@`` goes, because
    after a password was cut short by a space or a quote that is where its
    last piece sits (``frag@host``), and a username is no loss in a log line.
    A URL whose authority is not a plain ``host:port`` and holds no ``@`` is
    such a cut password too (``scheme://user:frag``), so it becomes
    ``<redacted>``. Anything else is left alone.
    """
    body = token.rstrip(_TOKEN_TAIL)
    tail = token[len(body):]
    if "://" in body:
        if "@" not in body:
            authority = body.split("://", 1)[1]
            for delimiter in "/?#":
                authority = authority.split(delimiter, 1)[0]
            if ":" in authority and not _HOST_PORT.match(authority):
                return _REDACTED + tail
            return token
    elif "@" not in body:
        return token
    return redact_nats_url(body) + tail


def redact_nats_url_in_text(text: str) -> str:
    """Return *text* with every credentialed URL, or ``user:password@host`` address, redacted.

    For exception messages from a connect attempt, which can quote the
    server they were given. Only those tokens are rewritten, so the rest of
    the message stays readable::

        could not connect to nats://<user>:<password>@nats:4222
          ->  could not connect to nats://nats:4222

    A token with no ``@`` (``host:4222``) is left alone; one with an ``@``
    loses everything before it, username included. Never raises.
    """
    try:
        if not text or ("@" not in text and "://" not in text):
            return text
        return _TOKEN_IN_TEXT.sub(lambda match: _redact_token(match.group(0)), text)
    except Exception:
        return _REDACTED


def create_event_envelope(
    topic: str,
    payload: Dict[str, Any],
    source: str = "github-runner-ctl",
    correlation_id: Optional[str] = None,
    parent_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a PMOVES-standard event envelope.

    Args:
        topic: NATS subject for this event
        payload: Event data
        source: Service publishing this event
        correlation_id: Optional correlation ID for tracing
        parent_id: Optional parent event ID for causality

    Returns:
        Dictionary with PMOVES envelope structure
    """
    return {
        "id": str(uuid.uuid4()),
        "topic": topic,
        "ts": datetime.datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "version": "v1",
        "source": source,
        "payload": payload,
        "correlation_id": correlation_id,
        "parent_id": parent_id,
    }


class NATSPublisher:
    """NATS event publisher with connection management."""

    def __init__(self, nats_url: str):
        """Initialize NATS publisher.

        Args:
            nats_url: NATS connection URL (e.g., "nats://nats:4222")
        """
        self.nats_url = nats_url
        self._nc: Optional[NATS] = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        """Check if NATS client is connected."""
        return self._connected and self._nc is not None and self._nc.is_connected

    async def connect(self, retry: bool = True) -> bool:
        """Connect to NATS with exponential backoff.

        Args:
            retry: Whether to retry on connection failure

        Returns:
            True if connected, False otherwise
        """
        backoff = 1.0
        max_backoff = 30.0

        while True:
            try:
                self._nc = NATS()
                await self._nc.connect(self.nats_url)
                self._connected = True
                logger.info(f"Connected to NATS at {redact_nats_url(self.nats_url)}")
                return True
            except Exception as e:
                logger.warning(f"NATS connection failed: {redact_nats_url_in_text(str(e))}")
                if not retry:
                    return False
                logger.info(f"Retrying in {backoff:.1f}s...")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)

    async def close(self) -> None:
        """Close NATS connection."""
        if self._nc:
            try:
                await self._nc.close()
                logger.info("NATS connection closed")
            except Exception as e:
                logger.warning(f"Error closing NATS connection: {redact_nats_url_in_text(str(e))}")
            finally:
                self._connected = False
                self._nc = None

    async def publish(
        self,
        subject: str,
        payload: Dict[str, Any],
        source: str = "github-runner-ctl",
        correlation_id: Optional[str] = None,
        parent_id: Optional[str] = None,
    ) -> bool:
        """Publish an event to NATS.

        Args:
            subject: NATS subject to publish to
            payload: Event data
            source: Service name publishing the event
            correlation_id: Optional correlation ID for tracing
            parent_id: Optional parent event ID for causality

        Returns:
            True if published successfully, False otherwise
        """
        if not self.is_connected:
            # Log event details when dropping due to no connection
            payload_summary = str(payload)[:200] if payload else 'empty'
            logger.warning(
                f"NATS not connected, dropping event: {subject} | "
                f"correlation_id={correlation_id} | payload_preview={payload_summary}"
            )
            NATS_EVENTS_FAILED.labels(subject=subject, reason="not_connected").inc()
            return False

        try:
            envelope = create_event_envelope(
                topic=subject,
                payload=payload,
                source=source,
                correlation_id=correlation_id,
                parent_id=parent_id,
            )
            await self._nc.publish(subject, json.dumps(envelope).encode())
            NATS_EVENTS_PUBLISHED.labels(subject=subject, status="success").inc()
            logger.debug(f"Published {subject}: {envelope['id']}")
            return True
        except Exception as e:
            # Log full error details including payload for debugging
            payload_preview = json.dumps(payload, default=str)[:300]
            logger.error(
                f"Failed to publish {subject}: {e.__class__.__name__}: {e} | "
                f"envelope_id={envelope.get('id', 'unknown')} | "
                f"payload_preview={payload_preview}"
            )
            NATS_EVENTS_FAILED.labels(subject=subject, reason="publish_error").inc()
            return False

    async def publish_runner_event(
        self,
        event_type: str,
        runner: str,
        data: Dict[str, Any],
    ) -> bool:
        """Publish a runner lifecycle event.

        Args:
            event_type: Type of event (registered, removed, enabled, disabled)
            runner: Runner name/ID
            data: Additional event data

        Returns:
            True if published successfully
        """
        subject = f"github.runner.{event_type}.v1"
        payload = {
            "runner": runner,
            "timestamp": datetime.datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            **data
        }
        return await self.publish(subject, payload)

    async def publish_job_event(
        self,
        event_type: str,
        runner: str,
        repository: str,
        job_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Publish a job lifecycle event.

        Args:
            event_type: Type of event (queued, started, completed, failed)
            runner: Runner name/ID
            repository: Repository name
            job_id: Optional job identifier
            data: Additional event data

        Returns:
            True if published successfully
        """
        subject = f"github.job.{event_type}.v1"
        payload = {
            "runner": runner,
            "repository": repository,
            "job_id": job_id,
            "timestamp": datetime.datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            **(data or {})
        }
        return await self.publish(subject, payload)

    async def publish_alert(
        self,
        alert_type: str,
        runner: str,
        message: str,
        severity: str = "warning",
        data: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Publish a resource alert event.

        Args:
            alert_type: Type of alert (cpu_high, memory_high, disk_low, queue_backlog)
            runner: Runner name/ID
            message: Alert message
            severity: Alert severity (info, warning, critical)
            data: Additional alert data

        Returns:
            True if published successfully
        """
        subject = f"github.runner.{alert_type}.v1"
        payload = {
            "runner": runner,
            "severity": severity,
            "message": message,
            "timestamp": datetime.datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            **(data or {})
        }
        return await self.publish(subject, payload)
