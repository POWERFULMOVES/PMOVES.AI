"""
NATS event publishing for GitHub Runner Controller.

Following PMOVES SDK pattern: standardized event envelope format
with correlation IDs, versioning, and source attribution.
"""

import asyncio
import json
import logging
import uuid
import datetime
from datetime import timezone
from typing import Any, Dict, Optional

from nats.aio.client import Client as NATS

from metrics import NATS_EVENTS_PUBLISHED, NATS_EVENTS_FAILED

logger = logging.getLogger("github-runner-ctl")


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

    #: Seconds one connect attempt may take before it counts as failed.
    CONNECT_TIMEOUT: float = 5.0
    #: Seconds closing a client may take before it is left alone. Closing a
    #: client that is still retrying waits for that retry, up to nats-py's own
    #: reconnect_time_wait (2 s by default).
    CLOSE_TIMEOUT: float = 10.0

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
            # Close the client this call replaces BEFORE dialling a new one. A
            # client that lost NATS keeps retrying on its own inside nats-py,
            # and a client whose connect failed, timed out or was cut short
            # keeps what it had opened. Left alone, the old client comes back
            # as an orphan that nobody publishes on or closes. Measured
            # 2026-12-26 against nats-py with a stand-in server: one extra
            # live connection per NATS restart, still open after close().
            await self._close_client(self._nc)
            self._connected = False
            client = NATS()
            self._nc = client
            try:
                # Bounded on purpose: without a timeout a connect that never
                # completes blocks its caller forever.
                await asyncio.wait_for(
                    client.connect(self.nats_url), timeout=self.CONNECT_TIMEOUT
                )
                self._connected = True
                logger.info(f"Connected to NATS at {self.nats_url}")
                return True
            except asyncio.CancelledError:
                # Cut short (the caller's timeout fired, or the app is
                # stopping): this attempt's client is spent in the same way.
                await self._close_client(client)
                if client is self._nc:
                    self._nc = None
                raise
            except Exception as e:
                logger.warning(f"NATS connection failed: {e}")
                # This attempt's client is spent: close it for the same reason.
                await self._close_client(client)
                if client is self._nc:
                    self._nc = None
                if not retry:
                    return False
                logger.info(f"Retrying in {backoff:.1f}s...")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, max_backoff)

    async def _close_client(self, client: Optional[NATS]) -> None:
        """Close one nats-py client, bounded in time; never raises."""
        if client is None:
            return
        try:
            await asyncio.wait_for(client.close(), timeout=self.CLOSE_TIMEOUT)
        except Exception as e:
            logger.warning(f"Error closing NATS connection: {e.__class__.__name__}")

    async def close(self) -> None:
        """Close NATS connection."""
        client, self._nc = self._nc, None
        self._connected = False
        await self._close_client(client)
        if client is not None:
            logger.info("NATS connection closed")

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
