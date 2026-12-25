from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import socket
import time
import uuid
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib.parse import quote_plus, urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Response
from nats.aio.client import Client as NATS
from nats.aio.msg import Msg
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

# The image ships services/common (Dockerfile: COPY services/common,
# PYTHONPATH=/app), so use the shared, fail-closed redactor.
from services.common.nats_client import redact_url as _redact_url


# Connect-failure exception text, scrubbed. nats-py hands ws:// and wss:// URLs
# to aiohttp, whose errors (ClientResponseError, InvalidURL) quote the URL WITH
# its userinfo, so logging ``exc`` next to a redacted URL still leaks. Same body
# in every service that has it; pmoves/tests/test_common/test_redactor_parity.py
# pins the copies together and checks each connect-failure log site uses it.
_URL_USERINFO_RX = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^\s'\"<>]*@")


def _scrub_exc(exc: BaseException, url: "str | None" = None) -> str:
    """``Type: message`` for *exc* with credentials removed; fails closed to ``Type``."""
    name = type(exc).__name__
    try:
        msg = str(exc)
        if url:
            msg = msg.replace(url, _redact_url(url) or "")
        msg = _URL_USERINFO_RX.sub(r"\1", msg)
        if "@" in msg:  # userinfo the pattern could not anchor (e.g. scheme-less)
            return name
        if url and "@" in url:
            userinfo = url.split("://", 1)[-1].rsplit("@", 1)[0]
            if any(s and s in msg for s in (userinfo, userinfo.partition(":")[2])):
                return name
        return f"{name}: {msg}" if msg else name
    except Exception:
        return name

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# CGP (CHIT Geometry Packet) publish configuration.
# When CGP_PUBLISH_ENABLED is False, _emit_cgp_packet short-circuits and returns False.
# CGP_SUBJECT is the NATS subject the geometry bus listens on (default geometry.cgp.v1).
CGP_PUBLISH_ENABLED = os.getenv("CGP_PUBLISH_ENABLED", "true").strip().lower() == "true"
CGP_SUBJECT = os.getenv("CGP_SUBJECT", "geometry.cgp.v1")


# Module-level task reference for proper cleanup
_nats_task: Optional[asyncio.Task[None]] = None


# ─────────────────────────────────────────────────────────────────────────────
# Lifecycle Management
# ─────────────────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan.

    Startup:
        - Initialize NATS connection and start connection task

    Shutdown:
        - Cancel connection task, drain and close NATS connection
    """
    global _nats_task
    # Startup
    app.state.nats = None
    _nats_task = asyncio.create_task(_connect_nats())

    yield

    # Shutdown
    if _nats_task is not None:
        _nats_task.cancel()
        with suppress(asyncio.CancelledError):
            await _nats_task
        _nats_task = None

    nc: Optional[NATS] = getattr(app.state, "nats", None)
    if nc is not None and not nc.is_closed:
        try:
            await nc.drain()
        finally:
            NATS_CONNECTION_GAUGE.set(0)


app = FastAPI(title="PMOVES-SUPASERCH", version="0.1.0", lifespan=lifespan)


# Prometheus metrics -------------------------------------------------------
REQUEST_COUNTER = Counter(
    "supaserch_requests_total",
    "Total SupaSerch requests processed",
    labelnames=("channel",),
)
REQUEST_ERRORS = Counter(
    "supaserch_request_errors_total",
    "Total SupaSerch request errors",
    labelnames=("channel", "reason"),
)
REQUEST_LATENCY = Histogram(
    "supaserch_request_latency_seconds",
    "Latency of SupaSerch aggregation pipeline",
    labelnames=("channel",),
)
FALLBACK_COUNTER = Counter(
    "supaserch_http_fallback_total",
    "HTTP fallback invocations grouped by status",
    labelnames=("status",),
)
FALLBACK_LATENCY = Histogram(
    "supaserch_http_fallback_latency_seconds",
    "Latency of HTTP fallback invocations",
    labelnames=("status",),
)
NATS_CONNECTION_GAUGE = Gauge(
    "supaserch_nats_connected",
    "NATS connection status (1=connected, 0=disconnected)",
)


@dataclass
class SupaSerchContext:
    """Context for a SupaSerch request.

    Attributes:
        request_id: Unique identifier for this search request.
        channel: Source channel (e.g., nats, http).
        correlation_id: Optional correlation ID for tracing.
    """

    request_id: str
    channel: str
    correlation_id: Optional[str]


def _build_cgp_packet(
    query: str,
    context: SupaSerchContext,
    plan: list,
    fallback: Dict[str, Any],
) -> Dict[str, Any]:
    """Build a CGP (CHIT Geometry Packet) from SupaSerch aggregation results.

    Converts multimodal search orchestration into the GEOMETRY BUS standard format
    for downstream attribution and knowledge graph integration.

    Args:
        query: Original search query
        context: Request context with IDs
        plan: Pipeline stage execution plan
        fallback: HTTP fallback result

    Returns:
        Dict conforming to chit.cgp.v0.1 schema
    """
    # Build points from pipeline stages
    # Status-to-projection mapping for readability
    status_proj_map = {"complete": 1.0, "pending": 0.5}
    points = []
    for i, stage in enumerate(plan):
        status = stage.get("status", "pending")
        points.append({
            "id": f"stage:{stage.get('stage', f'step-{i}')}",
            "modality": "latent",
            "proj": status_proj_map.get(status, 0.0),
            "conf": 0.9 if status == "complete" else 0.5,
            "summary": stage.get("summary", "")[:200],
            "meta": {
                "stage_name": stage.get("stage"),
                "status": status,
                "step_index": i,
            }
        })

    # Compute spectrum from stage completion
    completed_count = sum(1 for s in plan if s.get("status") == "complete")
    spectrum = [
        completed_count / len(plan) if plan else 0.0,  # Pipeline completion ratio
        1.0 if fallback.get("status") == "ok" else 0.0,  # Fallback success
        min(1.0, len(query) / 100.0),  # Query complexity (normalized)
    ]

    return {
        "spec": "chit.cgp.v0.1",
        "summary": f"SupaSerch multimodal aggregation: {query[:100]}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "super_nodes": [
            {
                "id": f"supaserch:{context.request_id}",
                "label": context.channel,
                "summary": "Multimodal research aggregation",
                "x": 0.0,
                "y": 0.0,
                "r": 0.3,
                "constellations": [
                    {
                        "id": f"supaserch.plan.{context.request_id}",
                        "summary": f"Aggregation pipeline ({len(points)} stages)",
                        "anchor": [0.5, 0.5, 0.5],
                        "spectrum": spectrum,
                        "points": points,
                        "meta": {
                            "namespace": "supaserch",
                            "channel": context.channel,
                            "correlation_id": context.correlation_id,
                            "query": query,
                        }
                    }
                ],
            }
        ],
        "meta": {
            "source": "supaserch.result.v1",
            "fallback_status": fallback.get("status"),
            "tags": ["supaserch", "multimodal", "aggregation"],
        }
    }


async def _emit_cgp_packet(
    query: str,
    context: SupaSerchContext,
    plan: list,
    fallback: Dict[str, Any],
) -> bool:
    """Emit CGP packet to GEOMETRY BUS.

    Returns True if successfully published, False if:
    - CGP_PUBLISH_ENABLED is False
    - NATS client is not connected
    - Building the CGP packet failed (logged at ERROR)
    - Publishing raised an exception (logged at WARNING)
    """
    if not CGP_PUBLISH_ENABLED:
        return False

    nc: Optional[NATS] = getattr(app.state, "nats", None)
    if nc is None or not nc.is_connected:
        logger.warning("Cannot publish CGP: NATS not connected")
        return False

    # Build the CGP packet (errors here indicate bugs)
    cgp_packet = None
    try:
        cgp_packet = _build_cgp_packet(query, context, plan, fallback)
    except (TypeError, AttributeError, KeyError) as build_exc:
        logger.error(
            "CGP packet build failed (bug in _build_cgp_packet): %s (request_id=%s)",
            build_exc, context.request_id, exc_info=True
        )
        return False
    except Exception as build_exc:  # noqa: BLE001
        logger.error(
            "Unexpected error building CGP packet: %s (request_id=%s)",
            build_exc, context.request_id, exc_info=True
        )
        return False

    # Publish to NATS (errors here indicate infrastructure issues)
    try:
        await nc.publish(CGP_SUBJECT, json.dumps(cgp_packet).encode("utf-8"))
        logger.info("Published CGP packet to %s for request_id=%s", CGP_SUBJECT, context.request_id)
        return True
    except Exception as pub_exc:  # noqa: BLE001
        logger.warning(
            "Failed to publish CGP packet to NATS: %s (request_id=%s, nats_connected=%s)",
            pub_exc, context.request_id, nc.is_connected if nc else False
        )
        return False


def _default_fallback_url() -> str:
    """Return the default fallback endpoint."""

    port = os.getenv("SUPASERCH_PORT", "8099")
    return os.getenv("SUPASERCH_HTTP_FALLBACK_URL", f"http://127.0.0.1:{port}/healthz")


SUPASERCH_HTTP_FALLBACK_ALLOWED_HOSTS = {
    host.strip().lower()
    for host in os.getenv("SUPASERCH_HTTP_FALLBACK_ALLOWED_HOSTS", "").split(",")
    if host.strip()
}
SUPASERCH_HTTP_FALLBACK_ALLOW_PRIVATE = (
    os.getenv("SUPASERCH_HTTP_FALLBACK_ALLOW_PRIVATE", "true").strip().lower() == "true"
)


def _host_is_private_or_internal(hostname: str) -> bool:
    host = (hostname or "").strip().lower()
    if not host:
        return True
    if host in {"localhost"} or host.endswith(".local"):
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    seen: set[str] = set()
    for _, _, _, _, sockaddr in infos:
        ip_raw = sockaddr[0]
        if ip_raw in seen:
            continue
        seen.add(ip_raw)
        try:
            ip_obj = ipaddress.ip_address(ip_raw)
        except ValueError:
            return True
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            return True
    return False


def _validate_fallback_url(target_url: str) -> str:
    parsed = urlparse(target_url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"invalid fallback URL scheme: {parsed.scheme or '<none>'}")
    if not parsed.hostname:
        raise ValueError("fallback URL host is required")
    if parsed.username or parsed.password:
        raise ValueError("fallback URL credentials are not allowed")

    host = parsed.hostname.lower()
    if SUPASERCH_HTTP_FALLBACK_ALLOWED_HOSTS and host not in SUPASERCH_HTTP_FALLBACK_ALLOWED_HOSTS:
        raise ValueError(f"fallback host not allowed: {host}")
    if (
        not SUPASERCH_HTTP_FALLBACK_ALLOWED_HOSTS
        and not SUPASERCH_HTTP_FALLBACK_ALLOW_PRIVATE
        and _host_is_private_or_internal(host)
    ):
        raise ValueError(f"private/internal fallback host blocked: {host}")
    return target_url


async def run_http_fallback(query: str, *, request_id: str) -> Dict[str, Any]:
    """Invoke the HTTP fallback, returning diagnostics for observability."""

    fallback_url_template = _default_fallback_url().strip()
    if not fallback_url_template:
        FALLBACK_COUNTER.labels(status="stub").inc()
        FALLBACK_LATENCY.labels(status="stub").observe(0.0)
        return {
            "status": "ok",
            "url": None,
            "via": "stub",
            "request_id": request_id,
            "latency_ms": 0.0,
            "payload": {
                "message": "No HTTP fallback configured; returning static guidance.",
                "suggestions": [
                    "Set SUPASERCH_HTTP_FALLBACK_URL to a search API endpoint",
                    "Or rely on the default /healthz probe for availability checks",
                ],
            },
        }
    include_query_param = False
    encoded_query = quote_plus(query)
    if "{encoded_query}" in fallback_url_template:
        target_url = fallback_url_template.replace("{encoded_query}", encoded_query)
    elif "{query}" in fallback_url_template:
        # `{query}` is treated as URL-encoded input to avoid raw path/query injection.
        target_url = fallback_url_template.replace("{query}", encoded_query)
    else:
        target_url = fallback_url_template
        include_query_param = True
    try:
        target_url = _validate_fallback_url(target_url)
    except ValueError as exc:
        FALLBACK_COUNTER.labels(status="invalid_url").inc()
        FALLBACK_LATENCY.labels(status="invalid_url").observe(0.0)
        logger.warning("HTTP fallback URL rejected: %s", exc)
        return {
            "status": "error",
            "url": target_url,
            "via": "http",
            # Do not expose exception text in API payloads.
            "error": "invalid_fallback_url",
            "latency_ms": 0.0,
            "request_id": request_id,
        }

    status_label = "error"
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=float(os.getenv("SUPASERCH_FALLBACK_TIMEOUT", "6.0"))) as client:
            response = await client.get(target_url, params={"q": query} if include_query_param else None)
        latency = time.perf_counter() - start
        payload: Any
        try:
            payload = response.json()
        except json.JSONDecodeError:
            payload = response.text[:2048]
        status_label = "ok" if response.is_success else "http_error"
        return {
            "status": "ok" if response.is_success else "error",
            "status_code": response.status_code,
            "url": target_url,
            "via": "http",
            "latency_ms": round(latency * 1000, 2),
            "payload": payload,
            "request_id": request_id,
        }
    except Exception as exc:  # noqa: BLE001
        latency = time.perf_counter() - start
        logger.warning("HTTP fallback failed: %s", exc)
        return {
            "status": "error",
            "url": target_url,
            "via": "http",
            # Keep client payload generic; details are in server logs.
            "error": "http_fallback_failed",
            "latency_ms": round(latency * 1000, 2),
            "request_id": request_id,
        }
    finally:
        FALLBACK_COUNTER.labels(status=status_label).inc()
        FALLBACK_LATENCY.labels(status=status_label).observe(latency)


def _stub_multimodal_plan(query: str) -> list[Dict[str, Any]]:
    """Return the staged plan describing the multimodal aggregation pipeline."""

    return [
        {
            "stage": "seed_intent",
            "summary": "Capture user intent and metadata from the SupaSerch request envelope.",
            "status": "complete",
            "artifacts": {"query": query},
        },
        {
            "stage": "deepresearch",
            "summary": "Coordinate DeepResearch worker runs (OpenRouter/local models) for broad retrieval.",
            "status": "pending",
        },
        {
            "stage": "archon_agent_zero",
            "summary": "Invoke Archon/Agent Zero MCP tools for repo analysis, summarisation, and enrichment.",
            "status": "pending",
        },
        {
            "stage": "geometry_cgp",
            "summary": "Emit CGP packets onto the Geometry Bus and Supabase tables for downstream consumers.",
            "status": "pending",
        },
        {
            "stage": "http_fallback",
            "summary": "Sustain availability by querying the configured HTTP search fallback.",
            "status": "pending",
        },
    ]


async def run_pipeline(query: str, context: SupaSerchContext, *, envelope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Execute the multimodal aggregation pipeline."""

    plan = _stub_multimodal_plan(query)
    fallback = await run_http_fallback(query, request_id=context.request_id)
    plan[-1]["status"] = "complete" if fallback.get("status") == "ok" else "error"

    # Emit CGP packet and update geometry_cgp stage
    cgp_success = await _emit_cgp_packet(query, context, plan, fallback)
    for stage in plan:
        if stage.get("stage") == "geometry_cgp":
            stage["status"] = "complete" if cgp_success else "error"
            break

    return {
        "request_id": context.request_id,
        "query": query,
        "channel": context.channel,
        "received_at": datetime.now(timezone.utc).isoformat(),
        "correlation_id": context.correlation_id,
        "plan": plan,
        "fallback": fallback,
        "envelope": envelope or {},
    }


async def process_request(query: str, *, context: SupaSerchContext, envelope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Common entrypoint used by HTTP and NATS pipelines."""

    if not query:
        raise ValueError("query is required")
    return await run_pipeline(query, context, envelope=envelope)


async def _handle_nats_message(msg: Msg) -> None:
    REQUEST_COUNTER.labels(channel="nats").inc()
    start = time.perf_counter()
    try:
        data = json.loads(msg.data.decode("utf-8"))
        query = data.get("query") or data.get("payload", {}).get("query")
        request_id = data.get("request_id") or uuid.uuid4().hex
        correlation_id = data.get("correlation_id") or data.get("payload", {}).get("correlation_id")
        context = SupaSerchContext(request_id=request_id, channel="nats", correlation_id=correlation_id)
        result = await process_request(query, context=context, envelope=data)
        nc: Optional[NATS] = getattr(app.state, "nats", None)
        if nc is not None and nc.is_connected:
            await nc.publish("supaserch.result.v1", json.dumps(result).encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        REQUEST_ERRORS.labels(channel="nats", reason=exc.__class__.__name__).inc()
        logger.exception("Error handling NATS SupaSerch request")
    finally:
        REQUEST_LATENCY.labels(channel="nats").observe(time.perf_counter() - start)


async def _connect_nats() -> None:
    url = os.getenv("NATS_URL", "nats://nats:4222")
    nc = NATS()
    try:
        await nc.connect(url)
        app.state.nats = nc
        await nc.subscribe("supaserch.request.v1", cb=_handle_nats_message)
        NATS_CONNECTION_GAUGE.set(1)
        logger.info("Connected to NATS at %s", _redact_url(url))
    except Exception as exc:  # noqa: BLE001
        NATS_CONNECTION_GAUGE.set(0)
        logger.warning("Failed to connect to NATS at %s: %s", _redact_url(url), _scrub_exc(exc, url))


@app.get("/healthz")
async def healthz() -> Dict[str, Any]:
    """Health check endpoint for Kubernetes probes."""
    nc: Optional[NATS] = getattr(app.state, "nats", None)
    return {
        "status": "ok",
        "service": "pmoves-supaserch",
        "nats": bool(nc and nc.is_connected),
        "http_fallback": _default_fallback_url(),
    }


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus metrics endpoint."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/v1/search")
async def search(q: str = Query(..., min_length=1, description="Search query")) -> Dict[str, Any]:
    """Execute multimodal holographic search via HTTP."""
    channel = "http"
    REQUEST_COUNTER.labels(channel=channel).inc()
    start = time.perf_counter()
    context = SupaSerchContext(request_id=uuid.uuid4().hex, channel=channel, correlation_id=None)
    try:
        result = await process_request(q, context=context, envelope={"query": q, "channel": channel})
        return result
    except ValueError:
        REQUEST_ERRORS.labels(channel=channel, reason="ValueError").inc()
        raise HTTPException(status_code=400, detail="Invalid search request") from None
    except Exception as exc:  # noqa: BLE001
        REQUEST_ERRORS.labels(channel=channel, reason=exc.__class__.__name__).inc()
        logger.exception("HTTP search failed")
        raise HTTPException(status_code=500, detail="pipeline_error") from None
    finally:
        REQUEST_LATENCY.labels(channel=channel).observe(time.perf_counter() - start)
