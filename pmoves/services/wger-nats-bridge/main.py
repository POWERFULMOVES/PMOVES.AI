#!/usr/bin/env python3
"""wger NATS Bridge — polls wger API and publishes health events to NATS.

Phase 4.3: Polls wger API v2 for workout completions, weight entries, measurements.
Phase 4.4: CHIT-signs all NATS publishes (advisory mode if CHIT_PASSPHRASE absent).

NATS subjects published:
  - health.metrics.updated.v1 (weight + measurements)
  - health.workout.completed.v1 (workout logs)
  - health.weekly.summary.v1 (aggregated weekly summary)

Runtime: Standalone sidecar alongside wger service. Shares pmoves_bus network.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import signal
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

import aiohttp
from nats.aio.client import Client as NATS

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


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


# A placeholder the secrets pipeline writes until an operator mints a real key
# (pmoves/tools/brand_defaults.py). Sending it would only earn a 401.
_WGER_TOKEN_PLACEHOLDERS = {"", "GENERATE_FROM_WGER_UI"}
WGER_PAGE_LIMIT = 100  # wger caps `limit` at 999 (WgerLimitOffsetPagination.max_limit)
WGER_MAX_PAGES = 10  # per poll and endpoint; the rest is picked up by the next poll


class _PollFailed(Exception):
    """A wger request failed; the caller must not advance its watermark."""


def _id_key(value):
    """Sort key for a wger primary key.

    wger's WorkoutLog and Measurement (which also backs `weightentry`) use
    UUIDv7 primary keys: time-ordered, and the database orders them the same
    way the key below does. Integer ids, which older wger releases and
    persisted watermarks from earlier bridge builds use, sort as integers. A
    value that is neither returns None, which the caller treats as "no
    watermark".
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return (0, value)
    if isinstance(value, str):
        if value.isdigit():
            return (0, int(value))
        try:
            return (1, uuid.UUID(value).int)
        except ValueError:
            return None
    return None


def _resolve_wger_token() -> str:
    token = _load_secret("WGER_API_TOKEN").strip()
    return "" if token in _WGER_TOKEN_PLACEHOLDERS else token


def _chit_sign(payload: dict, passphrase: str) -> dict:
    """CHIT HMAC-SHA256 signing for NATS payloads."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    sig = hmac.new(passphrase.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    payload["sig"] = {"alg": "HMAC-SHA256", "kid": "wger-nats-bridge", "hmac": sig}
    return payload


class WgerNatsBridge:
    def __init__(self):
        self.nats_url = _resolve_nats_url()
        self.wger_url = os.environ.get("WGER_API_URL", "http://wger:8000")
        # wger's REST API authenticates with `Authorization: Token <key>` (DRF
        # TokenAuthentication), session cookies, or JWT. It has NO Basic auth
        # backend, so the user/password pair this bridge used to send was
        # silently ignored and every poll ran anonymous.
        self.wger_token = _resolve_wger_token()
        self.chit_passphrase = _load_secret("CHIT_PASSPHRASE")
        self.poll_interval = int(os.environ.get("WGER_POLL_INTERVAL", "60"))
        self.watermark_file = os.environ.get("WGER_WATERMARK_FILE", "/tmp/wger_watermark.json")
        # endpoint -> id of the last entry published (UUIDv7 string or int)
        self.watermark: dict[str, str | int] = {}
        self._load_watermark()
        self.nc: NATS | None = None

    def _load_watermark(self):
        try:
            with open(self.watermark_file) as f:
                self.watermark = json.load(f)
        except Exception:
            self.watermark = {}

    def _save_watermark(self):
        try:
            with open(self.watermark_file, "w") as f:
                json.dump(self.watermark, f)
        except Exception:
            pass

    def _api_headers(self) -> dict[str, str]:
        return {"Authorization": f"Token {self.wger_token}"} if self.wger_token else {}

    async def _publish(self, subject: str, payload: dict):
        if not self.nc:
            logger.warning("NATS not connected — skipping publish to %s", subject)
            return
        if self.chit_passphrase:
            payload = _chit_sign(payload, self.chit_passphrase)
        else:
            logger.debug("CHIT_PASSPHRASE not set — publishing unsigned (advisory mode)")
        await self.nc.publish(subject, json.dumps(payload, default=str).encode())
        logger.info("Published to %s", subject)

    async def _get(self, session: aiohttp.ClientSession, url: str, params: dict | None) -> dict:
        async with session.get(
            url,
            params=params,
            headers=self._api_headers(),
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status != 200:
                if resp.status in (401, 403) and not self.wger_token:
                    logger.warning("wger API %s returned %d: WGER_API_TOKEN is not set", url, resp.status)
                else:
                    logger.warning("wger API %s returned %d", url, resp.status)
                raise _PollFailed(resp.status)
            return await resp.json()

    async def _poll_endpoint(
        self, session: aiohttp.ClientSession, path: str, after=None
    ) -> list[dict]:
        """Entries of `path` with an id above `after`, OLDEST first, contiguous.

        The result always starts at the first unseen entry and has no holes,
        so the caller can advance its watermark to the last entry returned
        even when the per-poll cap truncated it: the next poll resumes there.
        A newest-first read cannot promise that. When more entries are unseen
        than one poll reads, newest-first returns the newest ones, and
        advancing past them skips the older unread entries for good.

        wger's filtersets have no `id__gt`, so the first unseen entry is located
        by binary search over `?ordering=id&offset=` (log2(count) requests).
        The steady state costs one request: the newest id is checked first.

        Any failed request returns NOTHING, so the watermark cannot move past
        entries that were never read.
        """
        url = f"{self.wger_url}/api/v2/{path}/"
        after_key = _id_key(after) if after is not None else None
        try:
            newest = await self._get(session, url, {"ordering": "-id", "limit": "1"})
            top = newest.get("results", [])
            if not top:
                return []
            if after_key is not None and _id_key(top[0].get("id")) <= after_key:
                return []  # nothing new

            # first offset whose id is above the watermark
            count = int(newest.get("count", 0))
            lo, hi = 0, count
            if after_key is not None:
                while lo < hi:
                    mid = (lo + hi) // 2
                    probe = await self._get(
                        session, url, {"ordering": "id", "limit": "1", "offset": str(mid)}
                    )
                    rows = probe.get("results", [])
                    if not rows:
                        hi = mid
                        continue
                    if _id_key(rows[0].get("id")) > after_key:
                        hi = mid
                    else:
                        lo = mid + 1

            # Start one page early: a row deleted below the boundary between the
            # search and this read would otherwise shift the first unseen entry
            # out of the window. The filter below drops the overlap.
            offset = max(0, lo - WGER_PAGE_LIMIT) if after_key is not None else 0
            next_url: str | None = url
            params: dict | None = {
                "ordering": "id",
                "limit": str(WGER_PAGE_LIMIT),
                "offset": str(offset),
            }
            collected: list[dict] = []
            for _ in range(WGER_MAX_PAGES):
                if not next_url:
                    break
                data = await self._get(session, next_url, params)
                for row in data.get("results", []):
                    key = _id_key(row.get("id"))
                    if key is not None and (after_key is None or key > after_key):
                        collected.append(row)
                next_url = data.get("next")
                params = None  # `next` already carries the query string
            if next_url:
                logger.info(
                    "wger API %s: %d new entries read this poll, more remain for the next",
                    path,
                    len(collected),
                )
            return collected
        except _PollFailed:
            return []
        except Exception as e:
            logger.error("wger API error for %s: %s", path, type(e).__name__)
            return []

    async def _poll_and_publish(self, session: aiohttp.ClientSession):
        ts = datetime.now(timezone.utc).isoformat()

        # Poll workouts
        new_workouts = await self._poll_endpoint(
            session, "workoutlog", self.watermark.get("workout")
        )
        for w in new_workouts:  # oldest first, the order they happened
            await self._publish("health.workout.completed.v1", {
                "id": "health-workout-" + str(w.get("id")),
                "timestamp": w.get("date", ts),
                "source": {"agent": "wger-nats-bridge", "endpoint": "workoutlog"},
                "data": {"workout_id": w.get("id"), "date": w.get("date")},
            })
        if new_workouts:
            # contiguous from the old watermark, so the last one is the new boundary
            self.watermark["workout"] = new_workouts[-1].get("id")

        # Poll weight entries
        new_weights = await self._poll_endpoint(
            session, "weightentry", self.watermark.get("weight")
        )
        if new_weights:
            await self._publish("health.metrics.updated.v1", {
                "id": "health-metrics-" + str(int(time.time())),
                "timestamp": ts,
                "namespace": "wger",
                "source": {"agent": "wger-nats-bridge", "type": "weightentry"},
                "metrics": [{"weight": w.get("weight"), "date": w.get("date")} for w in new_weights[-5:]],
            })
            self.watermark["weight"] = new_weights[-1].get("id")

        # Poll measurements
        new_meas = await self._poll_endpoint(
            session, "measurement", self.watermark.get("measurement")
        )
        if new_meas:
            self.watermark["measurement"] = new_meas[-1].get("id")

        self._save_watermark()

        if new_workouts or new_weights:
            logger.info("Poll: workouts=%d weights=%d measurements=%d", len(new_workouts), len(new_weights), len(new_meas))

    async def run(self):
        self.nc = NATS()
        try:
            await self.nc.connect(self.nats_url, connect_timeout=10)
            logger.info("Connected to NATS at %s", _redact_url(self.nats_url))
        except Exception as e:
            logger.error("Failed to connect to NATS: %s", type(e).__name__)
            return

        stop_event = asyncio.Event()
        def _signal_handler(*_):
            stop_event.set()
        signal.signal(signal.SIGTERM, _signal_handler)
        signal.signal(signal.SIGINT, _signal_handler)

        async with aiohttp.ClientSession() as session:
            logger.info("wger NATS bridge started (poll=%ds, chit=%s)", self.poll_interval, bool(self.chit_passphrase))
            while not stop_event.is_set():
                try:
                    await self._poll_and_publish(session)
                except Exception as e:
                    logger.error("Poll cycle error: %s", type(e).__name__)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=self.poll_interval)
                except asyncio.TimeoutError:
                    pass

        logger.info("Shutting down wger NATS bridge")
        await self.nc.drain()


if __name__ == "__main__":
    bridge = WgerNatsBridge()
    asyncio.run(bridge.run())
