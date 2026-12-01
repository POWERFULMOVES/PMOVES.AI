import asyncio
import contextlib
import hmac
from contextlib import asynccontextmanager
import logging
import os
import shlex
import signal
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import httpx
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Path as FPath, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
# Bootstrap import paths using shared module
from services.common.bootstrap import bootstrap_import_paths

bootstrap_import_paths()


# NATS service announcement integration
try:
    from services.common.nats_service_listener import announce_service, ServiceTier
    NATS_ANNOUNCE_AVAILABLE = True
except ImportError:
    NATS_ANNOUNCE_AVAILABLE = False

logger = logging.getLogger("pmoves.agent_zero.service")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))


# ---------------------------------------------------------------------------
# Configuration helpers — imported from shared modules
# ---------------------------------------------------------------------------
from services.common.config import env_bool as _env_bool
from services.common.tensorzero import sync_openai_compat_env as _sync_openai_compat_env
from services.common.nats_client import redact_url

try:
    from jsonschema import ValidationError as _PayloadValidationError
    from services.common.events import UnknownTopicError, known_topics as _known_topics
except ImportError:  # pragma: no cover - controller falls back to an unvalidated envelope
    class UnknownTopicError(KeyError):  # type: ignore[no-redef]
        topic = ""

    class _PayloadValidationError(Exception):  # type: ignore[no-redef]
        message = ""
        absolute_path: list = []

    def _known_topics() -> list[str]:  # type: ignore[no-redef]
        return []

_sync_openai_compat_env()

from services.agent_zero.controller import AgentZeroController, ControllerSettings
from services.common.forms import (
    DEFAULT_AGENT_FORM,
    DEFAULT_AGENT_FORMS_DIR,
    resolve_form_name,
    resolve_forms_dir,
)

import mcp_server

# A2A protocol integration
try:
    from python.features.a2a.server import create_a2a_router
    _A2A_ROUTER_AVAILABLE = True
except ImportError:
    create_a2a_router = None
    _A2A_ROUTER_AVAILABLE = False

_A2A_ENABLED = os.environ.get("A2A_ENABLED", "true").lower() in ("true", "1", "yes", "on")


# Runtime flags whose values are safe to display. These are the flags upstream
# Agent Zero's argparse defines (helpers/runtime.py: --port, --host,
# --cloudflare_tunnel, --development) plus the ones it reads via get_arg
# (dockerized, tunnel_api_port). Names match EXACTLY as A0 stores them: its
# runtime.initialize() keeps `key.lstrip("-")` unchanged and argparse names
# are exact, so `--tunnel-api-port` / `--PORT` are not these flags. Upstream
# also accepts ANY other `--key=value` into its args dict, so a denylist of
# "secret-looking" names cannot be complete; everything else is masked.
_SAFE_RUNTIME_FLAGS = frozenset(
    {"port", "host", "dockerized", "development", "cloudflare_tunnel", "tunnel_api_port"}
)
_REDACTED_ARG = "<redacted>"


def _is_flag(token: str) -> bool:
    return token.startswith("-") and len(token) > 1


def _is_safe_flag(token: str) -> bool:
    if not token.startswith("--"):
        return False
    return token.split("=", 1)[0].lstrip("-") in _SAFE_RUNTIME_FLAGS


def redact_runtime_args(args: Iterable[str]) -> List[str]:
    """Return *args* safe to log or return from an unauthenticated endpoint.

    Fail-closed. Only ``--name`` / ``--name=v`` with *name* exactly in
    ``_SAFE_RUNTIME_FLAGS`` is shown verbatim. ``--other=v`` becomes
    ``--other=<redacted>``; any other flag-shaped token (a bare ``--other``,
    single-dash forms such as ``-kVALUE``) is masked whole, and so is the
    token after it. After a bare safe flag the next token is its value: kept
    if it is not flag-shaped, processed normally if it is itself a safe flag,
    masked otherwise. Stray positionals are masked. Display only -- the
    subprocess is always launched with the raw list.
    """
    out: List[str] = []
    state: Optional[str] = None  # "safe_value" | "mask_value" | None
    for token in args:
        if state == "mask_value":
            out.append(_REDACTED_ARG)
            state = None
            continue
        if state == "safe_value":
            state = None
            if not _is_flag(token):
                out.append(token)
                continue
            if not _is_safe_flag(token):
                out.append(_REDACTED_ARG)
                continue
        if _is_safe_flag(token):
            out.append(token)
            state = None if "=" in token else "safe_value"
        elif _is_flag(token):
            if token.startswith("--") and "=" in token:
                out.append(f"{token.split('=', 1)[0]}={_REDACTED_ARG}")
            else:
                out.append(_REDACTED_ARG)
                state = "mask_value"
        else:
            out.append(_REDACTED_ARG)
    return out


@dataclass
class AgentZeroRuntimeConfig:
    """Configuration container for the Agent Zero runtime wrapper."""

    root: Path = field(
        default_factory=lambda: Path(
            os.environ.get("AGENT_ZERO_ROOT", "/a0")
        )
    )
    entrypoint: str = field(
        default_factory=lambda: os.environ.get("AGENT_ZERO_ENTRYPOINT", "run_ui.py")
    )
    python_executable: str = field(
        default_factory=lambda: os.environ.get("AGENT_ZERO_PYTHON", sys.executable)
    )
    extra_args: List[str] = field(default_factory=list)
    api_base_url: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_API_BASE", "http://127.0.0.1:5000"
        )
    )
    api_key: Optional[str] = field(
        default_factory=lambda: os.environ.get("AGENT_ZERO_API_KEY")
    )
    health_path: str = field(
        default_factory=lambda: os.environ.get("AGENT_ZERO_HEALTH_PATH", "/healthz")
    )
    health_path_fallback: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_HEALTH_PATH_FALLBACK", "/health"
        )
    )
    startup_timeout: float = field(
        default_factory=lambda: float(
            os.environ.get("AGENT_ZERO_STARTUP_TIMEOUT", "180")
        )
    )
    health_timeout: float = field(
        default_factory=lambda: float(os.environ.get("AGENT_ZERO_HEALTH_TIMEOUT", "5"))
    )
    message_timeout: float = field(
        default_factory=lambda: float(
            os.environ.get("AGENT_ZERO_MESSAGE_TIMEOUT", "600")
        )
    )
    health_method: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_HEALTH_METHOD", "GET"
        ).upper()
    )
    message_path: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_MESSAGE_PATH", "/api_message"
        )
    )
    log_path: str = field(
        default_factory=lambda: os.environ.get("AGENT_ZERO_LOG_PATH", "/api_log_get")
    )
    memory_list_path: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_MEMORY_LIST_PATH", "/api/memory/list"
        )
    )
    memory_create_path: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_MEMORY_CREATE_PATH", "/api/memory"
        )
    )
    memory_detail_path: str = field(
        default_factory=lambda: os.environ.get(
            "AGENT_ZERO_MEMORY_DETAIL_PATH", "/api/memory/{memory_id}"
        )
    )
    capture_subprocess_output: bool = field(
        default_factory=lambda: _env_bool("AGENT_ZERO_CAPTURE_OUTPUT", False)
    )

    def __post_init__(self) -> None:
        extra = os.environ.get("AGENT_ZERO_EXTRA_ARGS")
        if extra:
            self.extra_args = shlex.split(extra)

    @property
    def resolved_entrypoint(self) -> Path:
        """Return the resolved entrypoint path, checking common fallbacks."""

        candidates: Iterable[Path] = (
            Path(self.entrypoint),
            self.root / self.entrypoint,
            self.root / "run_ui.py",
            self.root / "agent.py",
        )
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        raise FileNotFoundError(
            f"Unable to locate Agent Zero entrypoint. Looked for {self.entrypoint!r} "
            f"within {self.root}"
        )

    @property
    def command(self) -> List[str]:
        return [self.python_executable, str(self.resolved_entrypoint), *self.extra_args]

    @property
    def display_command(self) -> List[str]:
        """``command`` with extra-arg values masked; never pass this to exec."""
        return [
            self.python_executable,
            str(self.resolved_entrypoint),
            *redact_runtime_args(self.extra_args),
        ]

    @property
    def runtime_env(self) -> Dict[str, str]:
        env = os.environ.copy()
        # Allow callers to forward prefixed environment variables to the runtime.
        for key, value in list(env.items()):
            if key.startswith("AGENT_ZERO_RUNTIME_"):
                runtime_key = key.replace("AGENT_ZERO_RUNTIME_", "", 1)
                env[runtime_key] = value
        return env


class AgentZeroServiceConfig(BaseModel):
    """Configuration exposed via the public Agent Zero API."""

    port: int = Field(default=8080, description="Port the FastAPI service listens on")
    nats_url: str = Field(
        default="nats://nats:4222", description="NATS connection string"
    )
    geometry_gateway_url: str = Field(
        default="http://localhost:8086",
        description="Base URL for the geometry gateway runtime",
    )
    youtube_ingest_url: str = Field(
        default="http://localhost:8077",
        description="Base URL for the YouTube ingest runtime",
    )
    render_webhook_url: str = Field(
        default="http://localhost:8085",
        description="Webhook endpoint for ComfyUI renders",
    )
    open_notebook_api_url: Optional[str] = Field(
        default=None,
        description="Base URL for the Open Notebook API searched by Agent Zero",
    )
    open_notebook_workspace: Optional[str] = Field(
        default=None,
        description="Default Open Notebook workspace applied to MCP searches",
    )
    open_notebook_token_present: bool = Field(
        default=False,
        description="Indicates whether an Open Notebook API token is configured",
    )
    agent_form: str = Field(
        default=DEFAULT_AGENT_FORM, description="Default MCP form name"
    )
    agent_forms_dir: str = Field(
        default=DEFAULT_AGENT_FORMS_DIR,
        description="Directory containing Agent Zero YAML form definitions",
    )
    knowledge_base_dir: str = Field(
        default="runtime/knowledge",
        description="Local directory for Agent Zero knowledge base artifacts",
    )
    mcp_runtime_dir: str = Field(
        default="runtime/mcp",
        description="Directory used by MCP runtime shims (logs, pipes, sockets)",
    )


def load_service_config() -> AgentZeroServiceConfig:
    return AgentZeroServiceConfig(
        port=int(os.environ.get("PORT", 8080)),
        nats_url=os.environ.get("NATS_URL", "nats://nats:4222"),
        geometry_gateway_url=os.environ.get(
            "HIRAG_URL", os.environ.get("GATEWAY_URL", "http://localhost:8086")
        ),
        youtube_ingest_url=os.environ.get("YT_URL", "http://localhost:8077"),
        render_webhook_url=os.environ.get(
            "RENDER_WEBHOOK_URL", "http://localhost:8085"
        ),
        open_notebook_api_url=os.environ.get(
            "OPEN_NOTEBOOK_API_URL", os.environ.get("NOTEBOOK_API_URL")
        ),
        open_notebook_workspace=os.environ.get(
            "OPEN_NOTEBOOK_WORKSPACE", os.environ.get("NOTEBOOK_WORKSPACE")
        ),
        open_notebook_token_present=bool(
            os.environ.get("OPEN_NOTEBOOK_API_TOKEN")
            or os.environ.get("NOTEBOOK_API_TOKEN")
        ),
        agent_form=resolve_form_name(),
        agent_forms_dir=resolve_forms_dir(),
        knowledge_base_dir=os.environ.get(
            "AGENT_KNOWLEDGE_BASE_DIR", "runtime/knowledge"
        ),
        mcp_runtime_dir=os.environ.get("AGENT_MCP_RUNTIME_DIR", "runtime/mcp"),
    )


# ---------------------------------------------------------------------------
# Runtime client
# ---------------------------------------------------------------------------


class AgentZeroRequestError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class AgentZeroClient:
    def __init__(self, config: AgentZeroRuntimeConfig) -> None:
        self._config = config

    @property
    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {}
        if self._config.api_key:
            headers["X-API-KEY"] = self._config.api_key
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        url = self._config.api_base_url.rstrip("/")
        request_path = path
        async with httpx.AsyncClient(base_url=url, timeout=timeout or 60.0) as client:
            try:
                response = await client.request(
                    method,
                    request_path,
                    params=params,
                    json=json_body,
                    headers=self._headers,
                )
            except httpx.HTTPError as exc:
                message = str(exc)
                status_code = getattr(getattr(exc, "response", None), "status_code", 503)
                raise AgentZeroRequestError(
                    status_code,
                    f"Request to Agent Zero failed: {message}",
                ) from exc
        if response.status_code >= 400:
            message = response.text
            try:
                payload = response.json()
            except Exception:  # pragma: no cover - best effort to decode JSON
                payload = None
            if isinstance(payload, dict) and payload.get("error"):
                message = str(payload.get("error"))
            raise AgentZeroRequestError(response.status_code, message)
        if "application/json" in response.headers.get("content-type", ""):
            return response.json()
        return response.text

    async def health(self) -> Dict[str, Any]:
        try:
            result = await self._request(
                self._config.health_method,
                self._config.health_path,
                timeout=self._config.health_timeout,
            )
            if isinstance(result, dict):
                return result
            return {"status": "ok", "raw": result}
        except AgentZeroRequestError as exc:
            # 404 means the server IS running but has no health endpoint.
            # This is expected for PMOVES-Agent-Zero fork — treat as healthy.
            if exc.status_code == 404:
                logger.info(
                    "Agent Zero health endpoint returned 404 — "
                    "server is responding, treating as healthy"
                )
                return {"status": "ok", "note": "health endpoint not found (404)"}
            fallback = self._config.health_path_fallback
            if (
                fallback
                and fallback != self._config.health_path
            ):
                try:
                    result = await self._request(
                        "GET",
                        fallback,
                        timeout=self._config.health_timeout,
                    )
                    if isinstance(result, dict):
                        return result
                    return {"status": "ok", "raw": result}
                except AgentZeroRequestError as fallback_exc:
                    # Same 404 heuristic for fallback path
                    if fallback_exc.status_code == 404:
                        logger.info(
                            "Agent Zero fallback health endpoint returned 404 — "
                            "server is responding, treating as healthy"
                        )
                        return {"status": "ok", "note": "health endpoint not found (404)"}
                    logger.debug(
                        "Agent Zero fallback health check failed: %s", fallback_exc
                    )
                    raise
            logger.debug("Agent Zero health check failed: %s", exc)
            raise

    async def send_message(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        # Fail fast, and say why. The inner runtime auto-generates its own
        # mcp_server_token when AGENT_ZERO_MCP_TOKEN and MCP_SERVER_TOKEN are
        # both unset -- a supported mode for UI/MCP discovery, but one the
        # wrapper cannot participate in, because it never learns the generated
        # value. `_headers` then omits X-API-KEY and every message POST is
        # rejected. Without this guard the operator gets a bare 401 (or, with
        # no runtime up, "All connection attempts failed") from a request that
        # could never have succeeded, and nothing points at the cause.
        if not self._config.api_key:
            raise AgentZeroRequestError(
                503,
                "Agent Zero message endpoint requires a pinned API key, but none "
                "is configured. The inner runtime auto-generates a token the "
                "wrapper cannot read, so this request would be rejected. Set "
                "AGENT_ZERO_MCP_TOKEN (or the legacy MCP_SERVER_TOKEN) to the "
                "same value on both sides.",
            )
        result = await self._request(
            "POST",
            self._config.message_path,
            json_body=payload,
            timeout=self._config.message_timeout,
        )
        if not isinstance(result, dict):
            raise AgentZeroRequestError(
                500, "Unexpected response from Agent Zero message endpoint"
            )
        return result

    async def fetch_log(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        result = await self._request("POST", self._config.log_path, json_body=payload)
        if not isinstance(result, dict):
            raise AgentZeroRequestError(
                500, "Unexpected response from Agent Zero log endpoint"
            )
        return result

    async def list_memories(self, params: Dict[str, Any]) -> Any:
        return await self._request("GET", self._config.memory_list_path, params=params)

    async def create_memory(self, payload: Dict[str, Any]) -> Any:
        return await self._request(
            "POST", self._config.memory_create_path, json_body=payload
        )

    async def get_memory(self, memory_id: str) -> Any:
        path = self._config.memory_detail_path.format(memory_id=memory_id)
        return await self._request("GET", path)

    async def update_memory(self, memory_id: str, payload: Dict[str, Any]) -> Any:
        path = self._config.memory_detail_path.format(memory_id=memory_id)
        return await self._request("PUT", path, json_body=payload)

    async def delete_memory(self, memory_id: str) -> Any:
        path = self._config.memory_detail_path.format(memory_id=memory_id)
        return await self._request("DELETE", path)


# ---------------------------------------------------------------------------
# Process manager
# ---------------------------------------------------------------------------


class AgentZeroProcessManager:
    """Manage the lifecycle of the Agent Zero subprocess."""

    def __init__(self, config: AgentZeroRuntimeConfig, client: AgentZeroClient) -> None:
        self._config = config
        self._client = client
        self._process: Optional[asyncio.subprocess.Process] = None
        self._lock = asyncio.Lock()
        self._watchdog_task: Optional[asyncio.Task[None]] = None
        self._ready = asyncio.Event()
        self._stopping = False
        self._last_returncode: Optional[int] = None

    @property
    def command(self) -> List[str]:
        return self._config.command

    @property
    def display_command(self) -> List[str]:
        return self._config.display_command

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    @property
    def last_returncode(self) -> Optional[int]:
        return self._last_returncode

    async def start(self) -> None:
        async with self._lock:
            if self.is_running:
                return
            entrypoint = self._config.resolved_entrypoint
            if not entrypoint.exists():
                raise FileNotFoundError(
                    f"Agent Zero entrypoint not found at {entrypoint}"
                )
            logger.info(
                "Starting Agent Zero runtime: %s", " ".join(self.display_command)
            )
            stdout = (
                asyncio.subprocess.PIPE
                if self._config.capture_subprocess_output
                else None
            )
            stderr = (
                asyncio.subprocess.PIPE
                if self._config.capture_subprocess_output
                else None
            )
            self._process = await asyncio.create_subprocess_exec(
                *self.command,
                cwd=str(entrypoint.parent),
                env=self._config.runtime_env,
                stdout=stdout,
                stderr=stderr,
            )
            self._ready.clear()
            self._stopping = False
            self._watchdog_task = asyncio.create_task(
                self._watchdog(), name="agent-zero-watchdog"
            )
        await self._wait_until_ready()

    async def _wait_until_ready(self) -> None:
        deadline = asyncio.get_event_loop().time() + self._config.startup_timeout
        while asyncio.get_event_loop().time() < deadline:
            if self._stopping:
                return
            if self._process and self._process.returncode is not None:
                self._last_returncode = self._process.returncode
                raise RuntimeError(
                    f"Agent Zero process exited prematurely with code {self._process.returncode}"
                )
            try:
                await self._client.health()
            except AgentZeroRequestError:
                await asyncio.sleep(1)
                continue
            else:
                self._ready.set()
                logger.info("Agent Zero runtime is ready")
                return
        raise TimeoutError("Timed out waiting for Agent Zero runtime to become healthy")

    async def stop(self) -> None:
        async with self._lock:
            self._stopping = True
            process = self._process
            if not process:
                return
            if process.returncode is None:
                logger.info("Stopping Agent Zero runtime (pid=%s)", process.pid)
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=15)
                except asyncio.TimeoutError:
                    logger.warning("Agent Zero runtime did not exit in time, killing")
                    process.kill()
                    await process.wait()
            self._last_returncode = process.returncode
            self._process = None
            self._ready.clear()
            if self._watchdog_task:
                self._watchdog_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._watchdog_task
                self._watchdog_task = None

    async def _watchdog(self) -> None:
        assert self._process is not None
        process = self._process
        try:
            await process.wait()
            self._last_returncode = process.returncode
            if not self._stopping:
                logger.error(
                    "Agent Zero runtime exited unexpectedly with code %s",
                    process.returncode,
                )
        except asyncio.CancelledError:  # pragma: no cover - normal shutdown path
            raise

    async def ensure_running(self) -> None:
        if not self.is_running:
            await self.start()
        elif not self._ready.is_set():
            await self._wait_until_ready()


# ---------------------------------------------------------------------------
# FastAPI schemas
# ---------------------------------------------------------------------------


class Attachment(BaseModel):
    filename: str
    base64: str


class SessionRequest(BaseModel):
    message: str = Field(..., description="Prompt or instruction to send to Agent Zero")
    context_id: Optional[str] = Field(
        None, description="Existing conversation identifier"
    )
    attachments: List[Attachment] = Field(default_factory=list)
    lifetime_hours: Optional[float] = Field(
        None, description="How long Agent Zero should retain the session"
    )


class TaskSubmissionRequest(BaseModel):
    message: str
    attachments: List[Attachment] = Field(default_factory=list)
    lifetime_hours: Optional[float] = None
    metadata: Dict[str, Any] = Field(
        default_factory=dict, description="Additional task metadata"
    )


class MemoryPayload(BaseModel):
    payload: Dict[str, Any] = Field(default_factory=dict)


class EventPublishRequest(BaseModel):
    topic: str = Field(..., description="NATS topic to publish to")
    payload: Dict[str, Any] = Field(
        default_factory=dict, description="Event payload body"
    )
    correlation_id: Optional[str] = Field(
        default=None, description="Correlation identifier to include in the envelope"
    )
    parent_id: Optional[str] = Field(
        default=None, description="Parent envelope identifier"
    )
    source: Optional[str] = Field(
        default=None,
        description="Override the source field on the published envelope",
    )


class MCPExecuteRequest(BaseModel):
    cmd: str = Field(..., description="MCP command name")
    arguments: Dict[str, Any] = Field(
        default_factory=dict, description="Arguments for the command"
    )


class MCPExecuteResponse(BaseModel):
    cmd: str
    result: Dict[str, Any]


# ---------------------------------------------------------------------------
# Application setup
# ---------------------------------------------------------------------------


service_config = load_service_config()
# Re-sync OpenAI-compatible endpoints after configuration load, as some helpers may
# populate default OpenAI-compatible URLs while constructing the config.
_sync_openai_compat_env()
runtime_config = AgentZeroRuntimeConfig()
client = AgentZeroClient(runtime_config)
process_manager = AgentZeroProcessManager(runtime_config, client)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage Agent Zero application lifespan."""
    # Declare globals for assignment
    global _controller_task

    # Get service configuration for announcement
    port = service_config.port
    hostname = os.getenv("HOSTNAME", socket.gethostname())
    slug = os.getenv("SERVICE_SLUG", "agent-zero")
    name = os.getenv("SERVICE_NAME", "PMOVES Agent Zero")
    url = os.getenv("SERVICE_URL") or f"http://{hostname}:{port}"
    health_check = f"{url}/healthz"

    # Announce service on NATS (only in docked mode with JetStream)
    if NATS_ANNOUNCE_AVAILABLE and _env_bool("AGENTZERO_JETSTREAM"):
        try:
            await announce_service(
                nats_url=os.getenv("NATS_URL", "nats://nats:4222"),
                slug=slug,
                name=name,
                url=url,
                health_check=health_check,
                tier=ServiceTier.AGENT,
                port=port,
                metadata={"version": "1.0.0", "publishes": ["geometry.*", "tokenism.*"]},
                retry=True,
            )
            logger.info("NATS service announcement published: %s at %s", slug, url)
        except Exception as e:
            logger.warning("Failed to publish NATS service announcement: %s", e)

    # Startup
    _warn_missing_notebook_config()
    await process_manager.start()
    _controller_shutdown.clear()
    if _env_bool("AGENTZERO_JETSTREAM"):
        _controller_task = asyncio.create_task(
            _controller_connect_loop(), name="agent-zero-controller-connect"
        )
    else:
        logger.info("JetStream disabled — skipping NATS controller connect loop")
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(
                sig, lambda s=sig: asyncio.create_task(process_manager.stop())
            )
        except (NotImplementedError, RuntimeError, ValueError):
            # Tests run event loops in worker threads where signal handlers are unsupported.
            logger.debug("Skipping signal handler registration for %s", sig)

    yield

    # Shutdown
    await process_manager.stop()
    _controller_shutdown.set()
    if _controller_task:
        with contextlib.suppress(asyncio.CancelledError):
            await _controller_task
        _controller_task = None
    if event_controller.is_started:
        with contextlib.suppress(Exception):
            await event_controller.stop()


app = FastAPI(title="Agent Zero Supervisor", lifespan=lifespan)

# Mount A2A protocol routes
if _A2A_ROUTER_AVAILABLE and _A2A_ENABLED:
    a2a_router = create_a2a_router()
    app.include_router(a2a_router)
    logger.info("A2A protocol routes mounted (/.well-known/agent-card.json, /a2a/v1/*)")
else:
    if not _A2A_ROUTER_AVAILABLE:
        logger.warning("A2A router not available — python.features.a2a.server import failed")
    else:
        logger.info("A2A protocol routes disabled via A2A_ENABLED=false")

# Prometheus metrics
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    Counter,
    Histogram,
    generate_latest,
)


def _get_or_create_counter(
    name: str, description: str, labelnames: Optional[List[str]] = None
) -> Counter:
    if name in REGISTRY._names_to_collectors:
        return REGISTRY._names_to_collectors[name]
    if labelnames:
        return Counter(name, description, labelnames=labelnames)
    return Counter(name, description)


def _get_or_create_histogram(name: str, description: str) -> Histogram:
    if name in REGISTRY._names_to_collectors:
        return REGISTRY._names_to_collectors[name]
    return Histogram(name, description)

http_requests_total = _get_or_create_counter(
    "agent_zero_http_requests_total",
    "Total HTTP requests",
    labelnames=["method", "endpoint", "status"],
)
http_request_duration = _get_or_create_histogram(
    "agent_zero_http_request_duration_seconds", "HTTP request duration"
)
mcp_commands_total = _get_or_create_counter(
    "agent_zero_mcp_commands_total",
    "MCP commands executed",
    labelnames=["command", "status"],
)
mcp_execute_duration = _get_or_create_histogram(
    "agent_zero_mcp_execute_duration_seconds", "MCP command execution duration"
)
tasks_created_total = _get_or_create_counter(
    "agent_zero_tasks_created_total", "Agent tasks created"
)
tasks_completed_total = _get_or_create_counter(
    "agent_zero_tasks_completed_total", "Agent tasks completed"
)
memory_operations_total = _get_or_create_counter(
    "agent_zero_memory_operations_total",
    "Memory operations",
    labelnames=["operation"],
)

controller_settings = ControllerSettings(nats_url=service_config.nats_url)
event_controller = AgentZeroController(controller_settings)
_controller_task: Optional[asyncio.Task[None]] = None
_controller_shutdown = asyncio.Event()
_controller_ready = asyncio.Event()


def get_service_config() -> AgentZeroServiceConfig:
    return service_config


async def ensure_runtime_running() -> None:
    await process_manager.ensure_running()


async def _controller_connect_loop() -> None:
    backoff = 1.0
    while not _controller_shutdown.is_set():
        try:
            await event_controller.start()
        except Exception:  # pragma: no cover - connectivity issues
            _controller_ready.clear()
            logger.exception("Failed to start Agent Zero controller")
            try:
                await asyncio.wait_for(_controller_shutdown.wait(), timeout=backoff)
            except asyncio.TimeoutError:
                backoff = min(backoff * 2, 30.0)
            continue
        else:
            _controller_ready.set()
            try:
                await _controller_shutdown.wait()
            finally:
                _controller_ready.clear()
            break


def _warn_missing_notebook_config() -> None:
    """Log startup warnings for missing Open Notebook configuration."""
    nb_url = service_config.open_notebook_api_url
    nb_token = service_config.open_notebook_token_present
    if not nb_url:
        logger.warning(
            "OPEN_NOTEBOOK_API_URL not configured; notebook.search MCP command will fail. "
            "Set OPEN_NOTEBOOK_API_URL to enable notebook integration."
        )
    elif not nb_token:
        logger.warning(
            "OPEN_NOTEBOOK_API_TOKEN not configured; notebook.search MCP command will fail. "
            "Set OPEN_NOTEBOOK_API_TOKEN to enable notebook integration."
        )
    elif nb_url and nb_token:
        logger.info("Open Notebook integration configured: %s", redact_url(nb_url))


@app.get("/healthz")
async def healthz() -> Dict[str, Any]:
    running = process_manager.is_running
    status = "ok" if running else "stopped"
    detail: Dict[str, Any] = {
        "status": status,
        # Unauthenticated: extra-arg values are masked (the launch uses the raw list).
        "command": process_manager.display_command,
        "pid": getattr(process_manager._process, "pid", None),
        "last_returncode": process_manager.last_returncode,
    }
    detail["nats"] = {
        # /healthz is unauthenticated and tailnet-served: never return userinfo.
        "url": redact_url(service_config.nats_url),
        "connected": event_controller.is_connected,
        "controller_started": event_controller.is_started,
        "use_jetstream": controller_settings.use_jetstream,
        "subjects": list(controller_settings.subjects),
        "stream": controller_settings.stream_name
        if controller_settings.use_jetstream
        else None,
    }
    if event_controller.is_started:
        detail["nats"]["metrics"] = event_controller.metrics
    if running:
        try:
            runtime_health = await client.health()
            detail["runtime"] = runtime_health
        except AgentZeroRequestError as exc:
            # Expose only the exception type to clients; full detail stays in logs.
            logger.warning("Runtime health check failed: %s", exc)
            detail["runtime"] = {"status": "error", "detail": type(exc).__name__}
    if not running:
        # Inner runtime down: a 200 here kept Docker's healthcheck green while
        # every message call failed (green-while-dead). Surface the real state;
        # ensure_runtime_running on the next functional request lazily relaunches.
        http_requests_total.labels(method='GET', endpoint='/healthz', status='503').inc()
        return JSONResponse(status_code=503, content=detail)
    http_requests_total.labels(method='GET', endpoint='/healthz', status='200').inc()
    return detail


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus metrics endpoint."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


_CONFIG_URL_FIELDS = (
    "nats_url",
    "geometry_gateway_url",
    "youtube_ingest_url",
    "render_webhook_url",
    "open_notebook_api_url",
)


@app.get("/config/environment", response_model=AgentZeroServiceConfig)
def get_environment_endpoint() -> AgentZeroServiceConfig:
    # Unauthenticated like /healthz: return a copy with userinfo stripped from
    # every URL. NATS userinfo is a NATS credential; HTTP userinfo is one too
    # (httpx/requests turn it into Basic auth). The runtime keeps the raw values.
    config = get_service_config()
    return config.model_copy(
        update={name: redact_url(getattr(config, name)) for name in _CONFIG_URL_FIELDS}
    )


@app.get("/mcp/commands")
def list_mcp_commands(
    config: AgentZeroServiceConfig = Depends(get_service_config),
) -> Dict[str, Any]:
    return {
        "default_form": config.agent_form,
        "forms_dir": config.agent_forms_dir,
        "runtime": {
            "knowledge_base_dir": config.knowledge_base_dir,
            "mcp_runtime_dir": config.mcp_runtime_dir,
        },
        "commands": mcp_server.list_commands(),
    }


async def _execute_command(cmd: str, args: Dict[str, Any]) -> Dict[str, Any]:
    return await mcp_server.execute_command_async(cmd, args)


@app.post("/mcp/execute", response_model=MCPExecuteResponse)
async def execute_mcp_command(request: MCPExecuteRequest) -> MCPExecuteResponse:
    cmd_name = request.cmd
    if cmd_name not in mcp_server.COMMAND_REGISTRY:
        mcp_commands_total.labels(command=cmd_name, status='404').inc()
        http_requests_total.labels(method='POST', endpoint='/mcp/execute', status='404').inc()
        raise HTTPException(
            status_code=404, detail=f"Unknown MCP command: {cmd_name}"
        )
    try:
        with mcp_execute_duration.time():
            result = await _execute_command(cmd_name, request.arguments)
        mcp_commands_total.labels(command=cmd_name, status='200').inc()
        http_requests_total.labels(method='POST', endpoint='/mcp/execute', status='200').inc()
    except ValueError as exc:
        mcp_commands_total.labels(command=cmd_name, status='400').inc()
        http_requests_total.labels(method='POST', endpoint='/mcp/execute', status='400').inc()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        mcp_commands_total.labels(command=cmd_name, status='500').inc()
        http_requests_total.labels(method='POST', endpoint='/mcp/execute', status='500').inc()
        raise
    return MCPExecuteResponse(cmd=cmd_name, result=result)


# Command-class topics instruct another agent to act, so they are not open to
# every caller of this unauthenticated REST route (security review 2026-11-23,
# when claw.task.assign.v1 became publishable here). They require the
# supervisor's existing key -- the X-API-KEY header and AGENT_ZERO_API_KEY value
# it already uses toward the runtime -- and fail closed when that key is unset.
# The envelope source is set here, never taken from the client; payload `from`
# is data, not an identity. Raw NATS publishes are governed by bus credentials.
_COMMAND_TOPIC_PREFIXES = ("claw.",)
_COMMAND_TOPIC_SOURCE = "agent-zero-supervisor"


def _is_command_topic(topic: str) -> bool:
    return topic.startswith(_COMMAND_TOPIC_PREFIXES)


def _authorize_command_publish(topic: str, presented_key: Optional[str]) -> None:
    expected = runtime_config.api_key or ""
    if not expected:
        logger.warning(
            "Refusing command-topic publish %s: AGENT_ZERO_API_KEY is not configured", topic
        )
    # Compare bytes: hmac.compare_digest on str raises TypeError for non-ASCII input,
    # which would turn a bad key into a 500 instead of this 403.
    if not (
        expected
        and presented_key
        and hmac.compare_digest(presented_key.encode("utf-8"), expected.encode("utf-8"))
    ):
        raise HTTPException(
            status_code=403,
            detail={
                "error": "forbidden",
                "topic": topic,
                "message": (
                    "Command-class topics (claw.*) require an X-API-KEY header matching "
                    "the supervisor's AGENT_ZERO_API_KEY."
                ),
            },
        )


@app.post("/events/publish", response_model=Dict[str, str])
async def events_publish(
    body: EventPublishRequest,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-KEY"),
) -> Dict[str, str]:
    command_topic = _is_command_topic(body.topic)
    if command_topic:
        _authorize_command_publish(body.topic, x_api_key)
    if not (_controller_ready.is_set() and event_controller.is_connected):
        raise HTTPException(status_code=503, detail="NATS controller not ready")
    try:
        env = await event_controller.publish(
            body.topic,
            body.payload,
            correlation_id=body.correlation_id,
            parent_id=body.parent_id,
            source=_COMMAND_TOPIC_SOURCE if command_topic else (body.source or "agent-zero"),
        )
    except UnknownTopicError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unknown_topic",
                "topic": body.topic,
                "message": (
                    f"Topic {body.topic!r} is not registered in pmoves/contracts/topics.json; "
                    "register it with a payload schema before publishing."
                ),
                "known_topics": _known_topics(),
            },
        ) from exc
    except _PayloadValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_payload",
                "topic": body.topic,
                "message": exc.message,
                "path": [str(part) for part in exc.absolute_path],
            },
        ) from exc
    response: Dict[str, str] = {"published": body.topic}
    envelope_id = env.get("id")
    if envelope_id:
        response["id"] = envelope_id
    return response


@app.post("/sessions")
async def send_session_message(
    request: SessionRequest, _: None = Depends(ensure_runtime_running)
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "message": request.message,
    }
    if request.context_id:
        payload["context_id"] = request.context_id
    if request.attachments:
        payload["attachments"] = [
            attachment.dict() for attachment in request.attachments
        ]
    if request.lifetime_hours is not None:
        payload["lifetime_hours"] = request.lifetime_hours
    try:
        return await client.send_message(payload)
    except AgentZeroRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.post("/tasks")
async def submit_task(
    request: TaskSubmissionRequest, _: None = Depends(ensure_runtime_running)
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "message": request.message,
    }
    if request.attachments:
        payload["attachments"] = [
            attachment.dict() for attachment in request.attachments
        ]
    if request.lifetime_hours is not None:
        payload["lifetime_hours"] = request.lifetime_hours
    payload.update(request.metadata)
    try:
        result = await client.send_message(payload)
        tasks_created_total.inc()
        http_requests_total.labels(method='POST', endpoint='/tasks', status='200').inc()
        return result
    except AgentZeroRequestError as exc:
        http_requests_total.labels(method='POST', endpoint='/tasks', status=str(exc.status_code)).inc()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.get("/jobs/{context_id}")
async def job_status(
    context_id: str = FPath(..., description="Agent Zero context identifier"),
    length: int = Query(
        100, ge=1, le=1000, description="Number of recent log entries to retrieve"
    ),
    _: None = Depends(ensure_runtime_running),
) -> Dict[str, Any]:
    payload = {"context_id": context_id, "length": length}
    try:
        return await client.fetch_log(payload)
    except AgentZeroRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.get("/memory")
async def list_memories(
    query: Optional[str] = Query(None, description="Optional memory query"),
    limit: Optional[int] = Query(None, ge=1, description="Limit number of results"),
    offset: Optional[int] = Query(None, ge=0, description="Offset for pagination"),
    _: None = Depends(ensure_runtime_running),
) -> Any:
    params: Dict[str, Any] = {}
    if query is not None:
        params["query"] = query
    if limit is not None:
        params["limit"] = limit
    if offset is not None:
        params["offset"] = offset
    try:
        result = await client.list_memories(params)
        memory_operations_total.labels(operation='list').inc()
        http_requests_total.labels(method='GET', endpoint='/memory', status='200').inc()
        return result
    except AgentZeroRequestError as exc:
        http_requests_total.labels(method='GET', endpoint='/memory', status=str(exc.status_code)).inc()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.get("/memory/{memory_id}")
async def get_memory(
    memory_id: str,
    _: None = Depends(ensure_runtime_running),
) -> Any:
    try:
        result = await client.get_memory(memory_id)
        memory_operations_total.labels(operation='get').inc()
        http_requests_total.labels(method='GET', endpoint='/memory/{id}', status='200').inc()
        return result
    except AgentZeroRequestError as exc:
        http_requests_total.labels(method='GET', endpoint='/memory/{id}', status=str(exc.status_code)).inc()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.post("/memory")
async def create_memory(
    body: MemoryPayload = Body(...),
    _: None = Depends(ensure_runtime_running),
) -> Any:
    try:
        result = await client.create_memory(body.payload)
        memory_operations_total.labels(operation='create').inc()
        http_requests_total.labels(method='POST', endpoint='/memory', status='200').inc()
        return result
    except AgentZeroRequestError as exc:
        http_requests_total.labels(method='POST', endpoint='/memory', status=str(exc.status_code)).inc()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.put("/memory/{memory_id}")
async def update_memory(
    memory_id: str,
    body: MemoryPayload = Body(...),
    _: None = Depends(ensure_runtime_running),
) -> Any:
    try:
        result = await client.update_memory(memory_id, body.payload)
        memory_operations_total.labels(operation='update').inc()
        http_requests_total.labels(method='PUT', endpoint='/memory/{id}', status='200').inc()
        return result
    except AgentZeroRequestError as exc:
        http_requests_total.labels(method='PUT', endpoint='/memory/{id}', status=str(exc.status_code)).inc()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@app.delete("/memory/{memory_id}")
async def delete_memory(
    memory_id: str,
    _: None = Depends(ensure_runtime_running),
) -> Any:
    try:
        result = await client.delete_memory(memory_id)
        memory_operations_total.labels(operation='delete').inc()
        http_requests_total.labels(method='DELETE', endpoint='/memory/{id}', status='200').inc()
        return result
    except AgentZeroRequestError as exc:
        http_requests_total.labels(method='DELETE', endpoint='/memory/{id}', status=str(exc.status_code)).inc()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=service_config.port)
