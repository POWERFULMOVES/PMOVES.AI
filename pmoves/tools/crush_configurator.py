"""Generate PMOVES CLI configuration tailored for PMOVES deployment."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    from pmoves.tools.bash_resolver import BashNotFoundError, resolve_bash
except ImportError:  # loaded by file path (spec_from_file_location), not as a package
    # Load the sibling by path too, rather than putting pmoves/tools on
    # sys.path, where its ~360 modules could shadow unrelated imports.
    import importlib.util as _ilu

    _spec = _ilu.spec_from_file_location(
        "_pmoves_bash_resolver", Path(__file__).resolve().parent / "bash_resolver.py"
    )
    _bash_resolver = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_bash_resolver)
    BashNotFoundError = _bash_resolver.BashNotFoundError
    resolve_bash = _bash_resolver.resolve_bash

try:
    from pmoves.tools import node_gateway_profile as _ngp
except ImportError:
    import importlib.util as _ilu2

    _spec2 = _ilu2.spec_from_file_location(
        "_pmoves_node_gateway_profile",
        Path(__file__).resolve().parent / "node_gateway_profile.py",
    )
    _ngp = _ilu2.module_from_spec(_spec2)
    _spec2.loader.exec_module(_ngp)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_CANDIDATES = [
    PROJECT_ROOT / ".env.generated",
    PROJECT_ROOT / "env.shared.generated",
    PROJECT_ROOT / ".env",
    PROJECT_ROOT / "env.shared",
    PROJECT_ROOT / "pmoves" / "env.shared",
    PROJECT_ROOT / "pmoves" / "env.tier-llm",
    PROJECT_ROOT / "pmoves" / "env.tier-llm.generated",
]
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "crush" / "crush.json"


def _load_env_file(path: Path) -> Dict[str, str]:
    data: Dict[str, str] = {}
    if not path.exists():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.strip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip()
    return data


def _lookup_env(name: str, caches: Dict[Path, Dict[str, str]]) -> Optional[str]:
    value = os.getenv(name)
    if value:
        return value
    for path, content in caches.items():
        if name in content and content[name]:
            return content[name]
    return None


@dataclass
class ModelSpec:
    id: str
    name: str
    role: str  # "large" or "small" or "general"
    context_window: Optional[int] = None
    default_max_tokens: Optional[int] = None
    can_reason: bool = False

    def to_dict(self) -> Dict[str, object]:
        payload: Dict[str, object] = {"id": self.id, "name": self.name}
        if self.context_window:
            payload["context_window"] = self.context_window
        if self.default_max_tokens:
            payload["default_max_tokens"] = self.default_max_tokens
        if self.can_reason:
            payload["can_reason"] = True
        return payload


@dataclass
class ProviderSpec:
    id: str
    name: str
    base_url: str
    type: str = "openai"
    env_var: Optional[str] = None
    extra_headers: Dict[str, str] = field(default_factory=dict)
    models: List[ModelSpec] = field(default_factory=list)
    default_large: Optional[str] = None
    default_small: Optional[str] = None


# TensorZero is the primary provider - it routes to all backends
# Models are discovered dynamically from TensorZero, not hardcoded here
TENSORZERO_SPEC = ProviderSpec(
    id="tensorzero",
    name="TensorZero Gateway",
    base_url="http://localhost:3030/v1",
    type="openai",
    env_var=None,  # TensorZero handles auth internally
)

# Z.AI Coding Plan direct provider — used when TensorZero is unavailable
# or when operators want direct GLM access without the gateway hop.
# Endpoint-locked: Coding Plan keys only work on /api/coding/paas/v4.
ZAI_SPEC = ProviderSpec(
    id="zai",
    name="Z.AI Coding Plan",
    base_url="https://api.z.ai/api/coding/paas/v4",
    type="openai",
    env_var="Z_AI_API_KEY",
    models=[
        ModelSpec(id="glm-5.2", name="GLM-5.2", role="large", can_reason=True),
        ModelSpec(id="glm-5-turbo", name="GLM-5-Turbo", role="small"),
    ],
    default_large="glm-5.2",
    default_small="glm-5-turbo",
)



# Ollama (local) provider — used on SPARK and other local-inference nodes when
# TensorZero is unavailable. Model list is discovered dynamically.
OLLAMA_SPEC = ProviderSpec(
    id="ollama",
    name="Ollama",
    base_url="http://localhost:11434/v1",
    type="openai",
    env_var=None,
    models=[],
    default_large=None,
    default_small=None,
)



def _fetch_ollama_models(base_url: str = "http://localhost:11434") -> List[ModelSpec]:
    """Fetch available chat models from the local Ollama API.

    Queries Ollama's /api/tags endpoint to discover locally pulled models. Only
    models that advertise the 'completion' capability are included, so embedding
    models are not surfaced as chat candidates. Roles are inferred from the model's
    reported parameter_size (>= 30B or 'T' units → large), falling back to naming
    patterns only when the size field is missing.
    """
    import re
    import urllib.request
    import urllib.error

    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=5) as resp:
            data = json.loads(resp.read().decode())
            models = []
            for model in data.get("models", []):
                model_id = model.get("name", "")
                if not model_id:
                    continue
                capabilities = model.get("capabilities", [])
                # Ollama API doesn't always include a capabilities field.
                # If absent, assume the model supports completion (chat).
                # Only skip models explicitly declaring non-completion capabilities
                # (e.g. embedding-only models that list only "embed").
                if capabilities and "completion" not in capabilities:
                    continue
                role = "small"
                details = model.get("details") or {}
                param_size = details.get("parameter_size", "")
                match = re.match(r"([\d.]+)\s*([A-Za-z]+)", str(param_size))
                if match:
                    value = float(match.group(1))
                    unit = match.group(2).upper()
                    if unit == "T" or (unit == "B" and value >= 30.0):
                        role = "large"
                else:
                    # Fallback to naming heuristics when Ollama omits size metadata
                    name_lower = model_id.lower()
                    if any(
                        x in name_lower
                        for x in ["32b", "70b", "120b", "claude", "gpt-4o", "glm-5", "glm-4.7", "nemotron", "hermes3:70b"]
                    ):
                        role = "large"
                models.append(ModelSpec(id=model_id, name=model_id, role=role))
            return models
    except (urllib.error.URLError, TimeoutError):
        return []



def _detect_node(env_cache: Dict[Path, Dict[str, str]]) -> str:
    """Detect whether this node is the DGX Spark sidecar.

    Returns 'spark' when the environment (SPARK_CHAT_MODEL, SPARK_PORT) or the
    hostname (HOSTNAME, NODE_NAME, platform.node()) indicates 'pmoves-spark'.
    Otherwise returns 'fleet' for fleet/Tailscale defaults.
    """
    if any(
        (_lookup_env(var, env_cache) or os.getenv(var))
        for var in ("SPARK_CHAT_MODEL", "SPARK_PORT")
    ):
        return "spark"
    for var in ("HOSTNAME", "NODE_NAME"):
        val = os.getenv(var, "")
        if val and "pmoves-spark" in val.lower():
            return "spark"
    if "pmoves-spark" in platform.node().lower():
        return "spark"
    return "fleet"



def _fetch_tensorzero_models() -> List[ModelSpec]:
    """Fetch available models from TensorZero API dynamically.

    Queries the TensorZero Gateway /v1/models endpoint to discover all available
    models, eliminating the need for hardcoded model lists. Model roles (large/small)
    are inferred from naming patterns.

    Returns:
        List of ModelSpec objects representing available models. Each spec includes:
            - id: Model identifier (e.g., "claude-sonnet-4-5", "qwen3_8b")
            - name: Human-readable model name
            - role: Either "large" (complex reasoning) or "small" (fast tasks)

    Raises:
        urllib.error.URLError: If TensorZero API endpoint is unreachable.
        TimeoutError: If API request exceeds 5 second timeout.
        json.JSONDecodeError: If API response is not valid JSON.

    Example:
        >>> models = _fetch_tensorzero_models()
        >>> large_models = [m for m in models if m.role == "large"]
        >>> print(f"Found {len(large_models)} large models")

    Note:
        - Role inference pattern: Models with "32b", "70b", "claude", "gpt-4o" → "large"
        - All other models → "small"
        - Fallback defaults returned if TensorZero unavailable:
            * qwen3_8b (small)
            * claude-sonnet-4-5 (large, can_reason=True)
    """
    import urllib.request
    import urllib.error

    base_url = os.getenv("TENSORZERO_BASE_URL", "http://localhost:3030")
    try:
        with urllib.request.urlopen(f"{base_url}/v1/models", timeout=5) as resp:
            data = json.loads(resp.read().decode())
            models = []
            for model in data.get("data", []):
                model_id = model.get("id", "")
                # Infer role from model name patterns
                role = "small"
                if any(x in model_id.lower() for x in ["32b", "70b", "claude", "gpt-4o", "glm-5", "glm-4.7"]):
                    role = "large"
                models.append(ModelSpec(id=model_id, name=model_id, role=role))
            return models
    except (urllib.error.URLError, TimeoutError):
        # Fallback defaults if TensorZero not reachable
        return [
            ModelSpec(id="qwen3_8b", name="Qwen3 8B (Local)", role="small"),
            ModelSpec(id="claude-sonnet-4-5", name="Claude Sonnet 4.5", role="large", can_reason=True),
        ]


# Legacy provider specs - only used if TensorZero unavailable
PROVIDER_SPECS: List[ProviderSpec] = [TENSORZERO_SPEC]


@dataclass
class MCPSpec:
    key: str
    config: Dict[str, object]
    required_commands: List[str] = field(default_factory=list)
    required_env: Optional[str] = None
    required_envs: List[str] = field(default_factory=list)
    required_container: Optional[str] = None
    required_docker_subcommand: Optional[str] = None
    npm_global_entry: Optional[Tuple[str, str]] = None

    def missing_envs(self, env_cache: Dict[Path, Dict[str, str]]) -> List[str]:
        keys = list(self.required_envs)
        if self.required_env:
            keys.append(self.required_env)
        return [
            key
            for key in keys
            if not _lookup_env(key, env_cache)
        ]


MCP_SPECS: List[MCPSpec] = [
    MCPSpec(
        key="pmoves-mini",
        config={
            "type": "stdio",
            "command": "pmoves-mini",
            "args": ["mcp", "serve"],
            "timeout": 120,
        },
        required_commands=["pmoves-mini"],
    ),
    # Cipher URL + bearer are MIRRORED from pmoves/config/mcp_inventory.json,
    # which is canonical and was already correct. This generator does not read it,
    # which is exactly how it kept two defects the inventory had fixed: the path
    # (/api/mcp/sse answers 404; /mcp/sse answers 200 -- a property of the server,
    # not of one container) and the bearer (an unset ${VAR} is sent LITERALLY, and
    # the shim 401s any non-empty token, so cipher never connected). #2729 fixed
    # both for claude/kilo through the inventory; crush was missed because nothing
    # linked it. test_crush_cipher_matches_inventory.py now fails if they diverge.
    # TRANSPORT 2026-10-10 (5090): both cipher entries are streamable-http
    # (type http, POST /mcp) -- the legacy SSE pair 400s "stream is not readable"
    # on any container built before fork PR #27 (pin a0ee2314), while POST /mcp
    # works on pre- and post-pin builds (measured on 5090; see .claude/mcp.json
    # pmoves-cipher _note TRANSPORT). Mirrored in the inventory the same day.
    MCPSpec(
        key="pmoves-cipher",
        config={
            "type": "http",
            "url": "http://${TS_Z890}:8105/mcp",
            "headers": {"Authorization": "Bearer ${CIPHER_API_TOKEN}"},
            "timeout": 30,
        },
        # Still NO required_env -- but the 2026-08 reasoning for it is now dead
        # and must not be quoted again. That reasoning was: "the shim accepts an
        # EMPTY bearer, which is exactly what the `:-` default in the header
        # above exists to send." Both halves have expired. There is no `:-`
        # default any more (removed 2026-09-02), and once CIPHER_API_TOKEN is
        # set on the serving node an empty bearer is a MEASURED 401, not a 200.
        #
        # The decision stands on a different, still-true argument:
        # missing_envs() -> `disabled: True`, i.e. the entry DISAPPEARS from the
        # generated config on a tokenless node. That is the silently-tool-less
        # outcome this lane exists to end, and it is strictly worse than an entry
        # that is present and 401s where session_check can name it.
        #
        # The counter-argument is real and deliberately not taken here: unlike
        # `_pmoves_roster_verdicts`, `disabled: True` IS a durable, greppable,
        # diffable record, so for crush specifically the gate would be a better
        # observability channel than the 401. Reversing #2762's un-gating is a
        # behaviour change on every tokenless node and belongs in a lane that can
        # measure crush end-to-end; it is not free-riding on this one.
        # See pmoves/docs/operations/CIPHER_AUTH_RUNBOOK.md §6/§6a.
    ),
    MCPSpec(
        key="pmoves-cipher-local",
        config={
            "type": "http",
            "url": "http://localhost:8105/mcp",
            "headers": {"Authorization": "Bearer ${CIPHER_API_TOKEN}"},
            "timeout": 30,
        },
        # See pmoves-cipher above: still no required_env, and for the reason
        # stated there -- NOT for the retired "the empty bearer is supported by
        # the server", which is false once the token is set.
    ),
    MCPSpec(
        key="agent-zero",
        config={
            "type": "sse",
            "url": "http://localhost:8081/mcp/t-${AGENT_ZERO_MCP_TOKEN}/sse",
            "timeout": 30,
        },
        required_env="AGENT_ZERO_MCP_TOKEN",
    ),
    MCPSpec(
        key="pmoves-nats-fleet",
        config={
            "type": "stdio",
            "command": "uv",
            "args": [
                "--directory",
                "./pmoves-nats-mcp",
                "run",
                "python",
                "-m",
                "nats_mcp.server",
            ],
            "timeout": 60,
        },
        required_commands=["uv"],
        required_env="NATS_URL",
    ),
    MCPSpec(
        key="pmoves-supabase",
        config={
            "type": "stdio",
            "command": "npx",
            "args": [
                "-y",
                "@supabase/mcp-server-postgrest@0.2.1",
                "--apiUrl",
                "${SUPABASE_REST_URL:-http://localhost:8000/rest/v1}",
                "--apiKey",
                "${SUPABASE_SERVICE_ROLE_KEY:-${SUPABASE_SERVICE_KEY}}",
                "--schema",
                "public",
            ],
            "timeout": 60,
        },
        required_commands=["npx"],
    ),
    MCPSpec(
        key="supabase-db",
        config={
            "type": "stdio",
            "command": "uvx",
            "args": [
                "postgres-mcp@0.3.0",
                "--access-mode=unrestricted",
            ],
            "timeout": 60,
        },
        required_commands=["uvx"],
        required_env="SUPABASE_DB_URI",
    ),
    MCPSpec(
        key="huggingface",
        config={
            "type": "stdio",
            "command": "npx",
            "args": [
                "-y",
                "@llmindset/hf-mcp-server@0.5.8",
            ],
            "timeout": 60,
        },
        required_commands=["npx"],
        required_env="HF_TOKEN",
    ),
    MCPSpec(
        key="tailscale",
        config={
            "type": "stdio",
            "command": "node",
            "args": [],
            "timeout": 60,
        },
        # tailscale-mcp@2026.4.10-1 (the latest release) ships dist/index.js
        # with a JSDoc header and NO shebang: exec'ing the bin falls back to
        # /bin/sh and dies on the first JS line, so `npx -y` can never start
        # it on Linux (measured 2026-11-20 on knuckles; npm's global bin link
        # is a plain symlink to the same file, so it cannot start it either).
        # The gate rewrites this entry to `node <entry file>` when the package
        # is installed under the fnm default alias, else disables it with the
        # install hint.
        npm_global_entry=("tailscale-mcp", "dist/index.js"),
        required_envs=["TAILSCALE_API_KEY", "TAILSCALE_TAILNET"],
    ),
    MCPSpec(
        key="pmoves-docker-gateway",
        config={
            "type": "stdio",
            "command": "docker",
            "args": [
                "mcp",
                "gateway",
                "run",
                "--profile",
                "pmoves_5090_web",
            ],
            "timeout": 60,
        },
        required_commands=["docker"],
        # `docker mcp` is a CLI plugin (ships with Docker Desktop), not part
        # of the docker CLI itself. On nodes without it the command dies with
        # "unknown command" and the MCP entry EOFs at connect (measured
        # 2026-11-20 on knuckles, where the gateway runs containerized on
        # :8189 instead). The profile is resolved per node through
        # node_gateway_profile (PMOVES_MCP_PROFILE_ID), never a second name.
        required_docker_subcommand="mcp",
    ),
    MCPSpec(
        key="docker",
        config={
            "type": "stdio",
            "command": "mcp-docker",
            "timeout": 60,
        },
        required_commands=["mcp-docker", "docker"],
    ),
    MCPSpec(
        key="n8n",
        config={
            "type": "http",
            "url": "http://localhost:5678/mcp",
            "headers": {"x-api-key": "$N8N_API_KEY"},
            "timeout": 30,
        },
        required_env="N8N_API_KEY",
    ),
    MCPSpec(
        key="hostinger",
        config={
            "type": "stdio",
            "command": "docker",
            "args": ["exec", "-i", "pmz-hostinger", "hostinger-api-mcp"],
            "timeout": 60,
        },
        required_commands=["docker"],
        required_env="HOSTINGER_API_TOKEN",
        # The token lives in the funnel and exists on every node, but the
        # container does not; `docker exec` then dies instantly and the entry
        # EOFs at connect (measured 2026-11-20 on knuckles, which has no
        # pmz-hostinger container). Gate on the thing being enabled.
        required_container="pmz-hostinger",
    ),
]


def _explicit_choice(env_name: str, available: Dict[str, ProviderSpec]) -> Optional[Tuple[str, str]]:
    """Read an explicit decision: `PMOVES_CRUSH_LARGE=provider:model`.

    Returns None (never raises) when the variable is absent, unparsable, names a provider
    this node does not have, or names a model that provider is not offering. A malformed
    override must fall through to the heuristic rather than blank out a working config —
    this runs inside the launcher, where an exception means the operator gets no harness.
    """
    raw = (os.environ.get(env_name) or "").strip()
    if not raw or ":" not in raw:
        return None
    provider_id, model_id = raw.split(":", 1)
    provider_id, model_id = provider_id.strip(), model_id.strip()
    if not provider_id or not model_id or provider_id not in available:
        return None
    declared = {m.id for m in available[provider_id].models}
    # An empty declared list means the provider's models are discovered at launch (Ollama,
    # TensorZero), so we cannot second-guess the operator's model id.
    if declared and model_id not in declared:
        return None
    return provider_id, model_id


def _pick_for_role(models: List[ModelSpec], role: str) -> Optional[str]:
    """Deterministically pick a model for `role`.

    MEASURED 2026-12-31: the previous fallback was `models[0].id` — the first entry from an
    unordered `ollama /api/tags` response. On this node that returned a SMALL model
    (`glm4:9b`) for the "large" slot, and it silently changed from `qwen3-coder:30b` to
    `glm-5.4:cloud` when cloud GLMs were pulled. Prefer the requested role, then sort by id
    so the same model set always yields the same choice.
    """
    candidates = [m for m in models if m.role == role]
    if not candidates:
        candidates = list(models)
    if not candidates:
        return None
    return sorted(candidates, key=lambda m: m.id)[0].id


def _select_models(available: Dict[str, ProviderSpec], provider_models: Dict[str, List[ModelSpec]], node: str) -> Dict[str, Dict[str, str]]:
    """Select models — explicit decision first, then TensorZero, then node-local Ollama, then Z.AI.

    An explicit `PMOVES_CRUSH_LARGE` / `PMOVES_CRUSH_SMALL` (`provider:model`) wins over every
    heuristic on every node. Without it the heuristics below still apply, but the Ollama
    fallback is now order-independent and role-aware.
    """
    explicit_large = _explicit_choice("PMOVES_CRUSH_LARGE", available)
    explicit_small = _explicit_choice("PMOVES_CRUSH_SMALL", available)

    # TensorZero is the preferred gateway
    if "tensorzero" in available:
        tz_spec = available["tensorzero"]
        chosen = {
            "large": {"provider": "tensorzero", "model": tz_spec.default_large or "claude-sonnet-4-5"},
            "small": {"provider": "tensorzero", "model": tz_spec.default_small or "qwen3_8b_local"},
        }
        if explicit_large:
            chosen["large"] = {"provider": explicit_large[0], "model": explicit_large[1]}
        if explicit_small:
            chosen["small"] = {"provider": explicit_small[0], "model": explicit_small[1]}
        return chosen

    # On Spark, local Ollama is the preferred fallback over cloud providers — unless the
    # operator has said otherwise.
    if node == "spark" and "ollama" in available:
        ollama_spec = available["ollama"]
        chosen = {
            "large": {
                "provider": "ollama",
                "model": ollama_spec.default_large or _pick_for_role(ollama_spec.models, "large") or "",
            },
            "small": {
                "provider": "ollama",
                "model": ollama_spec.default_small or _pick_for_role(ollama_spec.models, "small") or "",
            },
        }
        if explicit_large:
            chosen["large"] = {"provider": explicit_large[0], "model": explicit_large[1]}
        if explicit_small:
            chosen["small"] = {"provider": explicit_small[0], "model": explicit_small[1]}
        return chosen

    # Z.AI direct fallback when TensorZero is absent
    large: Optional[Tuple[str, str]] = None
    small: Optional[Tuple[str, str]] = None
    for provider_id, provider in available.items():
        if not large and provider.default_large:
            large = (provider_id, provider.default_large)
        if not small and provider.default_small:
            small = (provider_id, provider.default_small)
    if not large and available:
        pid, models = next(iter(provider_models.items()))
        picked = _pick_for_role(models, "large")
        if picked:
            large = (pid, picked)
    if not small:
        small = large
    if explicit_large:
        large = explicit_large
    if explicit_small:
        small = explicit_small
    models_config: Dict[str, Dict[str, str]] = {}
    if large:
        models_config["large"] = {"provider": large[0], "model": large[1]}
    if small:
        models_config["small"] = {"provider": small[0], "model": small[1]}
    return models_config


# ---------------------------------------------------------------------------
# Pair-review finding (2026-08-26): the same unresolvable-${TS_*} bug that
# PR #2769 killed for Claude's roster was still live here. `pmoves-cipher`
# emits http://${TS_Z890}:8105/mcp; on a node without the tailscale CLI,
# Crush receives the literal string as a hostname -- a silent 404 in the exact
# harness whose cipher fix (#2762) had just deliberately dropped required_env.
# #2762 removed the token gate; this restores a *narrower* one for the hostname.
# ---------------------------------------------------------------------------

# Only cross-node hostnames. Credential vars stay OUT of this gate: the shim
# accepts an empty bearer, and credentials were #2762's decision to un-gate.
_TS_VAR_RE = re.compile(r"\$\{(TS_[A-Za-z0-9_]+)[^}]*\}")

TS_HELPER = PROJECT_ROOT / "scripts" / "tailscale-node-ips.sh"


def _resolve_ts_vars(names, env):
    """Resolve TS_* names from env, falling back to the shared tailscale helper.

    The helper is the ONE definition (crush-env.sh and claude-pmoves.sh both
    source it); running it here rather than reimplementing keeps this from
    becoming a third copy of the resolution. Never fatal: a missing helper or
    a failed run just leaves the name unresolved.
    """
    resolved = {name: (env.get(name) or "").strip() for name in names}
    missing = [n for n, v in resolved.items() if not v]
    if not missing or not TS_HELPER.is_file():
        return resolved
    listing = " ".join(missing)
    # Built by concatenation, not one f-string: the shell's ${!n} indirection
    # is not parseable inside f-string braces.
    cmd = (
        f'source "{TS_HELPER}" >/dev/null 2>&1 || exit 0; '
        + "for n in "
        + listing
        + '; do printf "%s=%s\\n" "$n" "${!n}"; done'
    )
    try:
        # resolve_bash(), not "bash": on Windows a bare "bash" is System32's WSL
        # stub, which cannot `source` a D:\ path, hits `|| exit 0`, and so
        # resolved nothing while looking like a clean run.
        proc = subprocess.run(
            [resolve_bash(), "-c", cmd], capture_output=True, text=True, timeout=30,
            env={k: v for k, v in env.items() if k != "PMOVES_PYTHON"},
        )
        for line in proc.stdout.splitlines():
            name, _, value = line.partition("=")
            if name in resolved and not resolved[name] and value.strip():
                resolved[name] = value.strip()
    except (OSError, subprocess.SubprocessError, BashNotFoundError):
        pass
    return resolved


def guard_unresolvable_ts(mcp_config, env=None):
    """Disable any spec whose URL references an unresolvable ${TS_*} var.

    Deliberately does NOT bake the resolved IP into the config: the runtime env
    (crush-env.sh sources the same helper) carries live resolution on every
    launch, and persisting tailnet topology into ~/.config/crush.json would
    leak what the helper itself is careful never to hardcode. The guard only
    converts the would-be-silent case (var unresolvable at generation time)
    into a disabled entry with a named reason on stderr.
    """
    env = dict(os.environ) if env is None else dict(env)
    names = sorted({
        m.group(1)
        for cfg in mcp_config.values()
        if isinstance(cfg, dict)
        for m in _TS_VAR_RE.finditer(str(cfg.get("url", "")))
    })
    if not names:
        return []
    resolved = _resolve_ts_vars(names, env)
    notes = []
    for key, cfg in mcp_config.items():
        if not isinstance(cfg, dict) or cfg.get("disabled"):
            continue
        for m in _TS_VAR_RE.finditer(str(cfg.get("url", ""))):
            var = m.group(1)
            if not resolved.get(var):
                cfg["disabled"] = True
                notes.append(
                    f"{key}: disabled — {var} unresolvable (env + tailscale helper "
                    f"both empty); the url would be handed to Crush as the literal "
                    f"${{{var}}} and 404 silently"
                )
                break
    for note in notes:
        print(f"[crush-config] {note}", file=sys.stderr)
    return notes


def _stable_which(cmd: str) -> str:
    """Resolve a bare command name to a path that survives shell churn.

    fnm hands every shell its own multishell bin dir under
    /run/user/<uid>/fnm_multishells/, and that directory dies with its shell.
    A stored bare command is resolved against whatever PATH the launching
    shell had, so an stdio MCP entry generated from one shell can EOF forever
    once that shell is gone (measured 2026-11-20 on knuckles: the huggingface
    entry, whose npx is perfectly healthy from a live shell). Prefer stable
    homes before trusting PATH.
    """
    if os.sep in cmd or (os.altsep and os.altsep in cmd):
        return cmd
    home = Path.home()
    for stable in (
        home / ".local" / "share" / "fnm" / "aliases" / "default" / "bin" / cmd,
        home / ".local" / "bin" / cmd,
    ):
        if stable.is_file():
            return str(stable)
    return shutil.which(cmd) or cmd


def _docker_probe(argv: List[str]) -> bool:
    """True when `docker <argv...>` exits 0. Never raises."""
    try:
        proc = subprocess.run(["docker", *argv], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def _docker_probe_output(argv: List[str]) -> Optional[str]:
    """Stripped stdout of `docker <argv...>` on exit 0, else None. Never raises."""
    try:
        proc = subprocess.run(["docker", *argv], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or ""


def _docker_container_exists(name: str) -> bool:
    # `docker inspect` succeeds for STOPPED containers too, but `docker exec`
    # (what the entry actually runs) only works while the primary process is
    # running — so gate on State.Running, not on existence.
    return _docker_probe_output(["inspect", "-f", "{{.State.Running}}", name]) == "true"


_DOCKER_CLI_PLUGIN_SYSTEM_DIRS = (
    Path("/usr/local/lib/docker/cli-plugins"),
    Path("/usr/local/libexec/docker/cli-plugins"),
    Path("/usr/lib/docker/cli-plugins"),
    Path("/usr/libexec/docker/cli-plugins"),
)


def _docker_cli_plugin_dirs() -> List[Path]:
    """Docker's own CLI-plugin discovery set: the config dir, dirs configured
    via cliPluginsExtraDirs in ~/.docker/config.json, and the four system dirs
    (cli-plugins/manager/manager_unix.go upstream). NOT arbitrary PATH entries
    — `docker <sub>` does not search PATH for docker-<sub> binaries, so a PATH
    hit proves nothing about whether the command will work."""
    dirs = [Path.home() / ".docker" / "cli-plugins"]
    try:
        config = json.loads((Path.home() / ".docker" / "config.json").read_text(encoding="utf-8"))
        for extra in config.get("cliPluginsExtraDirs") or []:
            if isinstance(extra, str):
                dirs.append(Path(extra))
    except (OSError, ValueError):
        pass
    dirs.extend(_DOCKER_CLI_PLUGIN_SYSTEM_DIRS)
    return dirs


def _docker_subcommand_available(sub: str) -> bool:
    # `docker <sub> --help` is useless as a probe: for an unknown subcommand the
    # CLI prints its own top-level help and exits 0 (measured: `docker mcp
    # --help` on a node without the plugin). Only the plugin binary's presence
    # in docker's own discovery set is meaningful here.
    for plugin_dir in _docker_cli_plugin_dirs():
        if (plugin_dir / f"docker-{sub}").is_file():
            return True
    return False


_NPM_ROOT_CACHE: Optional[Path] = None


def _npm_global_root() -> Optional[Path]:
    """Active global npm root (`npm root -g`), or None. Cached per process."""
    global _NPM_ROOT_CACHE
    if _NPM_ROOT_CACHE is None:
        try:
            proc = subprocess.run(
                ["npm", "root", "-g"], capture_output=True, text=True, timeout=20
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if proc.returncode != 0:
            return None
        root = proc.stdout.strip().splitlines()
        if not root or not root[-1]:
            return None
        _NPM_ROOT_CACHE = Path(root[-1])
    return _NPM_ROOT_CACHE


def _npm_global_entry_path(package: str, entry_rel: str) -> Optional[Path]:
    """Entry file of a globally-installed npm package.

    Prefers the fnm default alias (a stable path that survives shell churn),
    then falls back to the ACTIVE global npm root so nodes using system npm,
    nvm, or Volta still find a valid install."""
    candidates = [
        Path.home()
        / ".local"
        / "share"
        / "fnm"
        / "aliases"
        / "default"
        / "lib"
        / "node_modules"
        / package
        / entry_rel,
    ]
    root = _npm_global_root()
    if root is not None:
        candidates.append(root / package / entry_rel)
    for entry in candidates:
        if entry.is_file():
            return entry
    return None


def _apply_mcp_gates(
    spec: MCPSpec, config: Dict[str, object], env_cache: Dict[Path, Dict[str, str]]
) -> Tuple[bool, Optional[str]]:
    """Enablement gates for one MCPSpec. Returns (disabled, note).

    The older gates (required_commands, required_envs) check the CLIENT side:
    a binary on PATH, a var in env. The gates added 2026-11-20 check the thing
    being enabled: a docker container that must exist, a docker CLI plugin
    that must be installed, an npm package whose bin must be exec'able. Each
    new gate disables with a named reason instead of an entry that EOFs at
    connect. Mutates config (npm entry rewrite, absolute command resolution)
    only when the spec stays enabled.
    """
    disabled = bool(config.pop("disabled", False))
    note: Optional[str] = None
    if spec.npm_global_entry is not None:
        package, entry_rel = spec.npm_global_entry
        entry = _npm_global_entry_path(package, entry_rel)
        if entry is None:
            disabled = True
            note = (
                f"{spec.key}: disabled — {package} is not installed under the "
                f"fnm default alias (npm i -g {package}); its published bin "
                "has no shebang, so npx cannot exec it on Linux"
            )
        else:
            config["command"] = _stable_which("node")
            config["args"] = [str(entry)]
    if spec.required_commands and not all(shutil.which(cmd) for cmd in spec.required_commands):
        disabled = True
    if spec.missing_envs(env_cache):
        disabled = True
    if spec.required_container is not None and not _docker_container_exists(spec.required_container):
        disabled = True
        note = note or (
            f"{spec.key}: disabled — docker container {spec.required_container} "
            "does not exist on this node; the entry would EOF at connect"
        )
    if spec.required_docker_subcommand is not None and not _docker_subcommand_available(
        spec.required_docker_subcommand
    ):
        disabled = True
        note = note or (
            f"{spec.key}: disabled — docker {spec.required_docker_subcommand} CLI "
            "plugin is not installed on this node"
        )
    command = config.get("command")
    if (
        not disabled
        and config.get("type") == "stdio"
        and isinstance(command, str)
        and os.sep not in command
        and not (os.altsep and os.altsep in command)
    ):
        config["command"] = _stable_which(command)
    return disabled, note


def _load_model_suit(spec_id: str) -> Optional[Dict[str, object]]:
    """Read pmoves/configs/model-suits/<id>.yaml -- the fleet's source of truth
    for context windows and output budgets. Returns the model_suit mapping or
    None (missing file, unreadable YAML, no PyYAML); callers fall back to the
    spec's built-in defaults rather than failing the bootstrap."""
    suit_path = PROJECT_ROOT / "configs" / "model-suits" / f"{spec_id}.yaml"
    try:
        import yaml

        doc = yaml.safe_load(suit_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(doc, dict):
        return None
    suit = doc.get("model_suit")
    return suit if isinstance(suit, dict) else None


def _zai_models_from_suits() -> List[Dict[str, object]]:
    """Per-model entries for the zai provider, sourced from the model suits.

    Without these, Crush falls back to its bundled registry for known model
    ids -- and glm-5.2 is not in upstream's registry, so the harness would
    assume a small default window and compact sessions long before the
    model's real limit. effective_window (not max_window) is the deployable
    figure: Crush counts system prompt + output inside this budget, and the
    suit's max is the provider's headline number. Understating fires
    compaction early; overstating risks provider 400s at the margin."""
    entries: List[Dict[str, object]] = []
    for spec in ZAI_SPEC.models:
        entry: Dict[str, object] = {"id": spec.id, "name": spec.name}
        suit = _load_model_suit(spec.id)
        if suit:
            context = suit.get("context") or {}
            defaults = suit.get("defaults") or {}
            advanced = suit.get("advanced") or {}
            if context.get("effective_window"):
                entry["context_window"] = context["effective_window"]
            if defaults.get("max_tokens"):
                entry["default_max_tokens"] = defaults["max_tokens"]
            if advanced.get("enable_thinking"):
                entry["can_reason"] = True
        if spec.can_reason:
            entry["can_reason"] = True
        entries.append(entry)
    return entries


def build_config() -> Tuple[Dict[str, object], Dict[str, ProviderSpec]]:
    """Build Crush config with TensorZero as the preferred provider.

    This function dynamically discovers all available models from the TensorZero
    Gateway API, eliminating hardcoded model lists. TensorZero serves as the
    single source of truth for model routing and observability.

    The configuration is node-aware: on the DGX Spark sidecar, local Ollama is
    used as the fallback provider and the generated MCP server URLs point to the
    local Cipher and Agent Zero sidecar endpoints instead of the fleet Tailscale
    hosts.

    The configuration includes:
    - TensorZero as the preferred gateway (all models route through it when reachable)
    - Ollama local fallback on SPARK when TensorZero is unavailable
    - MCP servers (pmoves-mini, docker, n8n) with auto-detection
    - Context paths for PMOVES.AI documentation
    - LSP servers for Python, TypeScript, and Go
    - Tool permissions and attribution settings

    Returns:
        A tuple of:
            - Dict[str, object]: Complete Crush configuration ready for JSON serialization
            - Dict[str, ProviderSpec]: Mapping of provider IDs to ProviderSpec objects
                for runtime inspection. Keys vary by node (e.g. {"tensorzero"} or
                {"ollama"}).

    Raises:
        urllib.error.URLError: If TensorZero API is unreachable during model discovery.
        TimeoutError: If TensorZero API request times out (5 second timeout).
        json.JSONDecodeError: If TensorZero API returns invalid JSON.

    Example:
        >>> config, providers = build_config()
        >>> print(f"Found {len(providers.get('tensorzero', providers['ollama']).models)} models")
        >>> with open("~/.config/crush/crush.json", "w") as f:
        ...     json.dump(config, f, indent=2)

    Note:
        - MCP servers are automatically disabled if required commands or env vars are missing
        - Context paths are filtered to only include files that exist
        - Fallback models used if TensorZero unavailable: qwen3_8b, claude-sonnet-4-5
        - On SPARK, Ollama models are discovered from the local /api/tags endpoint
    """
    env_cache = {path: _load_env_file(path) for path in ENV_CANDIDATES}
    node = _detect_node(env_cache)

    base_url_env = _lookup_env("TENSORZERO_BASE_URL", env_cache) or "http://localhost:3030"
    base_url = f"{base_url_env.rstrip('/')}/v1"

    providers_dict: Dict[str, object] = {}
    available_specs: Dict[str, ProviderSpec] = {}
    provider_models: Dict[str, List[ModelSpec]] = {}

    # Fetch models dynamically from TensorZero
    models = _fetch_tensorzero_models()
    tensorzero_reachable = bool(models) and any(
        m.id not in ("qwen3_8b", "claude-sonnet-4-5") for m in models
    )

    # Only add TensorZero provider if the gateway is actually reachable
    # (not returning fallback defaults). When TensorZero is down and
    # Z_AI_API_KEY is present, Z.AI becomes the primary provider.
    if tensorzero_reachable:
        # Find large and small models from dynamic list
        large_models = [m for m in models if m.role == "large"]
        small_models = [m for m in models if m.role == "small"]
        default_large = large_models[0].id if large_models else "claude-sonnet-4-5"
        default_small = small_models[0].id if small_models else "qwen3_8b"

        providers_dict["tensorzero"] = {
            "name": "TensorZero Gateway",
            "base_url": base_url,
            "type": "openai",
            "models": [model.to_dict() for model in models],
        }

        tensorzero_spec = ProviderSpec(
            id="tensorzero",
            name="TensorZero Gateway",
            base_url=base_url,
            type="openai",
            models=models,
            default_large=default_large,
            default_small=default_small,
        )
        available_specs["tensorzero"] = tensorzero_spec
        provider_models["tensorzero"] = models

    # Conditionally add Z.AI direct provider when API key is present
    zai_key = _lookup_env("Z_AI_API_KEY", env_cache)
    if zai_key:
        zai_spec = ProviderSpec(
            id="zai",
            name="Z.AI Coding Plan",
            base_url=ZAI_SPEC.base_url,
            type="openai",
            env_var="Z_AI_API_KEY",
            models=ZAI_SPEC.models,
            default_large=ZAI_SPEC.default_large,
            default_small=ZAI_SPEC.default_small,
        )
        # NO `api_key` VALUE. Crush reads ZAI_API_KEY from the environment (its
        # own README documents that name), and crush-pmoves bridges the funnel's
        # Z_AI_API_KEY onto it. Writing the resolved secret here put it in
        # ~/.config/crush/crush.json in plaintext, at rest, where rotating the
        # funnel value changed nothing -- the config kept serving the stale one.
        #
        # The presence of Z_AI_API_KEY is still what GATES adding the provider;
        # only the value is no longer copied out of the environment onto disk.
        providers_dict["zai"] = {
            "id": "zai",
            "name": "Z.AI Coding Plan",
            "base_url": zai_spec.base_url,
            # Suit-sourced windows/budgets (see _zai_models_from_suits). Without
            # these, glm-5.2 is unknown to Crush's bundled registry and sessions
            # compact at a fraction of the model's real context.
            "models": _zai_models_from_suits(),
        }
        available_specs["zai"] = zai_spec
        provider_models["zai"] = zai_spec.models

    # On the DGX Spark sidecar, prefer local Ollama over a remote TensorZero gateway.
    # Only add Ollama as a provider when we can actually discover its pulled models
    # from the local /api/tags endpoint — no hardcoded model tags.
    if node == "spark":
        raw_ollama_base = (
            _lookup_env("OLLAMA_SPARK_BASE_URL", env_cache)
            or _lookup_env("SPARK_CHAT_API_BASE", env_cache)
            or "http://localhost:11434"
        )
        ollama_base_url = f"{raw_ollama_base.rstrip('/')}/v1"
        ollama_models = _fetch_ollama_models(raw_ollama_base)

        if ollama_models:
            ollama_large = [m for m in ollama_models if m.role == "large"]
            ollama_small = [m for m in ollama_models if m.role == "small"]
            ollama_default_large = ollama_large[0].id if ollama_large else ollama_models[0].id
            ollama_default_small = ollama_small[0].id if ollama_small else ollama_default_large

            providers_dict["ollama"] = {
                "name": "Ollama",
                "base_url": ollama_base_url,
                "type": "openai",
                "models": [model.to_dict() for model in ollama_models],
            }
            ollama_spec = ProviderSpec(
                id="ollama",
                name="Ollama",
                base_url=ollama_base_url,
                type="openai",
                env_var=None,
                models=ollama_models,
                default_large=ollama_default_large,
                default_small=ollama_default_small,
            )
            available_specs["ollama"] = ollama_spec
            provider_models["ollama"] = ollama_models

    models_config = _select_models(available_specs, provider_models, node)

    mcp_config: Dict[str, Dict[str, object]] = {}
    gate_notes: List[str] = []
    for spec in MCP_SPECS:
        config = dict(spec.config)
        if node == "spark":
            if spec.key in ("pmoves-cipher", "pmoves-cipher-local"):
                config["url"] = "http://localhost:8105/mcp"
            elif spec.key == "agent-zero":
                config["url"] = "http://localhost:8093/mcp"
        # Normalize agent-zero to SSE with token auth on every node (Spark uses :8093,
        # others use :8081). Only applies if the URL hasn't already been set to SSE.
        if spec.key == "agent-zero" and "/t-" not in str(config.get("url", "")):
            port = "8093" if node == "spark" else "8081"
            config["url"] = f"http://localhost:{port}/mcp/t-${{AGENT_ZERO_MCP_TOKEN}}/sse"
            config["type"] = "sse"
        if spec.key == "pmoves-docker-gateway" and isinstance(config.get("args"), list):
            args = config["args"]
            if "--profile" in args:
                # The gateway profile is node-specific and the fleet already
                # has ONE resolver: node_gateway_profile.resolve() (env
                # override PMOVES_MCP_PROFILE_ID -> pinned profile -> hardware
                # detection -> refuse). Reuse it; do not mint a second variable
                # name. When it cannot resolve, the roster literal stands
                # (pre-change behavior) rather than guessing.
                profile, reason = _ngp.resolve()
                if profile:
                    idx = args.index("--profile")
                    args[idx + 1] = profile
                    if profile not in gate_notes:
                        gate_notes.append(
                            f"pmoves-docker-gateway: profile {profile} via node_gateway_profile ({reason})"
                        )
        disabled, note = _apply_mcp_gates(spec, config, env_cache)
        if note:
            gate_notes.append(note)
        if disabled:
            config["disabled"] = True
        mcp_config[spec.key] = config
    for gate_note in gate_notes:
        print(f"[crush-config] {gate_note}", file=sys.stderr)

    # Pair-review finding: ${TS_*} in a url with no resolution is the silent-404
    # class this roster shares with Claude's; guard it the same way (drop with a
    # named reason, never silently). Credential vars are deliberately NOT gated
    # here — that is #2762's un-gating decision and it stands.
    guard_unresolvable_ts(mcp_config)

    repo_root = PROJECT_ROOT.parent
    context_candidates = [
        Path("CRUSH.md"),
        Path("docs/AGENT_TRAIL.md"),
        Path("pmoves/docs/AGENTS/AI_GRAPHITI_PROTOCOL.md"),
        Path("pmoves/config/agent_signatures.yaml"),
        Path("docs/LOCAL_DEV.md"),
        Path("docs/LOCAL_TOOLING_REFERENCE.md"),
        Path("pmoves/docs/ROADMAP.md"),
        Path("pmoves/docs/NEXT_STEPS.md"),
        Path("pmoves/docs/SMOKETESTS.md"),
        Path("pmoves/chit/secrets_manifest.yaml"),
        Path("docs/PMOVES_MINI_CLI_SPEC.md"),
        # CHIT-aware governance set. AGNOTE4482.md carries the Village Rule
        # (claim -> work -> sign -> release) and the signoff contract; the
        # SITREP is the cold-start digest. Both are context_paths because
        # they are NOT project-root instruction files -- the same class as
        # ROADMAP/NEXT_STEPS above.
        # Two deliberate ABSENCES:
        #   AGENTS.md -- Crush auto-loads root instruction files (AGENTS.md,
        #     CLAUDE.md, GEMINI.md, .cursorrules) natively; listing it here
        #     would double-load it into every session.
        #   AGNOTE4482PHI.t1.md -- the ACTIVE claims register, ~921KB
        #     (~230k tokens). The SITREP digest pays that down; the register
        #     is read on demand, it does not ride the system prompt.
        Path("pmoves/docs/AGENTS/AGNOTE4482.md"),
        Path("pmoves/docs/AGENTS/AGNOTE4482_SITREP.md"),
        # Written at launch by crush-pmoves (node_identity.py resolver). Crush
        # has no --append-system-prompt, so this generated context file is how
        # the session's node identity reaches the model. exists() keeps nodes
        # that never ran the launcher clean. Gitignored runtime state.
        # ABSOLUTE, unlike every other candidate: Crush joins relative
        # context_paths to its working directory, so launching from a repo
        # subdirectory would resolve a nested pmoves/data/... that never
        # exists and silently drop the identity (review P2). The committed
        # candidates are repo-relative because they predate this concern and
        # are read from the project root; runtime state gets the robust form.
        (repo_root / "pmoves/data/identity/node-identity.md").resolve(),
    ]

    # EMIT WHAT WAS VALIDATED. The filter below resolves relative candidates
    # against repo_root, but the emitted value used to be `candidate.as_posix()`
    # -- still relative. Crush joins relative context_paths to its LAUNCH working
    # directory, and crush-pmoves does not cd to the repo root first: it runs
    # `make -C "$REPO_ROOT/pmoves" crush-bootstrap` (which changes make's
    # directory, not the shell's) and then `exec crush "$@"`. Launch it from
    # pmoves/ and `pmoves/docs/AGENTS/AGNOTE4482.md` resolves to
    # `pmoves/pmoves/docs/...`, which does not exist and is silently dropped --
    # so the CHIT-aware boot this change exists to provide boots unaware.
    #
    # The two neighbours already learned this: the node-identity candidate above
    # is `.resolve()`d, and skills_paths below carries the same note verbatim
    # ("relative entries resolve from the launch cwd, and crush-pmoves does not
    # cd to the repo root first"). The committed candidates were left relative on
    # the premise that they "are read from the project root" -- a premise the
    # launcher never enforces. Resolving here makes the emitted path match the
    # path the filter actually checked.
    context_paths = [
        (candidate if candidate.is_absolute() else (repo_root / candidate).resolve()).as_posix()
        for candidate in context_candidates
        if (candidate.is_absolute() and candidate.exists())
        or (not candidate.is_absolute() and (repo_root / candidate).exists())
    ]

    # Native Agent Skills discovery (agentskills.io). Crush scans
    # .claude/skills, .crush/skills, .agents/skills and .cursor/skills in the
    # project automatically -- the constellation's mirrored forks
    # (agent-sandbox, fork-repository, claude-d3js) load through .claude/skills
    # already. The PMOVES-skills package fork sits outside every default scan
    # path, so it gets an explicit skills_paths entry. ABSOLUTE for the same
    # reason as the identity file above: relative entries resolve from the
    # launch cwd, and crush-pmoves does not cd to the repo root first.
    skills_paths = [
        path.as_posix()
        for path in [(repo_root / "skills/PMOVES-skills/skills").resolve()]
        if path.is_dir()
    ]

    config = {
        "$schema": "https://charm.land/crush.json",
        "providers": providers_dict,
        "models": models_config,
        "mcp": mcp_config,
        "options": {
            "context_paths": context_paths,
            "skills_paths": skills_paths,
            "tui": {"compact_mode": True},
            "attribution": {"generated_with": True, "co_authored_by": False},
        },
        "permissions": {
            "allowed_tools": ["bash", "ls", "view"],
        },
        "tools": {"ls": {"max_depth": 4, "max_items": 400}},
        "lsp": {
            "gopls": {"command": "gopls"},
            "pyright": {"command": "pyright-langserver", "args": ["--stdio"]},
            "typescript": {"command": "typescript-language-server", "args": ["--stdio"]},
        },
    }
    return config, available_specs


def write_config(path: Path = DEFAULT_CONFIG_PATH) -> Tuple[Path, Dict[str, ProviderSpec]]:
    config, providers = build_config()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path, providers


def config_status(path: Path = DEFAULT_CONFIG_PATH) -> Dict[str, object]:
    exists = path.exists()
    providers = {}
    if exists:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            providers = data.get("providers", {})
        except Exception:
            providers = {}
    return {
        "path": str(path),
        "exists": exists,
        "providers": list(providers.keys()),
    }
