"""Generate PMOVES MCP server configs for every supported agent stack.

Reads pmoves/config/mcp_inventory.json and emits client-native snippets for:
  - Claude Code / Kimi Code CLI  ->  mcp.json  (mcpServers)
  - KiloCode                    ->  kilo.json fragment (mcp + permission)
  - Hermes Agent                ->  Hermes config.yaml mcp_servers block
  - Crush CLI                   ->  crush.json mcp block
  - MiniMax Code                ->  ~/.minimax/mcp/mcp.json (mcpServers)

The generator is idempotent and safe to run from any bootstrap path.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pmoves.tools.node_gateway_profile import (  # noqa: E402
    ENV_OVERRIDE as _GATEWAY_PROFILE_VAR,
    resolve as resolve_node_gateway_profile,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PMOVES_DIR = PROJECT_ROOT / "pmoves"
INVENTORY_PATH = PMOVES_DIR / "config" / "mcp_inventory.json"

# Map of client -> default output path relative to repo root
DEFAULT_OUTPUTS = {
    "claude": PROJECT_ROOT / ".claude" / "mcp.json",
    "kimi": PROJECT_ROOT / ".kimi" / "mcp.json",
    "kilocode": PROJECT_ROOT / "kilo.json",
    "opencode": PROJECT_ROOT / ".opencode" / "config.json",
    "hermes": Path.home() / ".hermes" / "profiles" / "pmoves-hermes" / "config.yaml",
    "crush": Path.home() / ".config" / "crush" / "crush.json",
    # MiniMax Code keeps TWO files under the runtime data dir:
    #   ~/.minimax/mcp.json    -- the USER-ROSTER (this is the one to write)
    #   ~/.minimax/mcp/mcp.json -- the runtime's BUILT-IN servers
    #                             (matrix, playwright, cu, trash), owned by
    #                             the runtime. Writing here would clobber them.
    "minimax": Path.home() / ".minimax" / "mcp.json",
}


class MCPConfigError(Exception):
    pass


@dataclass
class ServerSpec:
    key: str
    description: str
    transport: str
    url: Optional[str] = None
    command: Optional[str] = None
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    headers: Dict[str, str] = field(default_factory=dict)
    timeout: Optional[int] = None
    clients: Optional[List[str]] = None
    endpoint: Optional[str] = None
    endpoint_prefix: Optional[str] = None
    endpoint_pinned: bool = False
    disabled: bool = False

    def supports_client(self, client: str) -> bool:
        if self.clients is None:
            return True
        return client in self.clients


def load_inventory(path: Optional[Path] = None) -> Dict[str, Any]:
    path = path or INVENTORY_PATH
    if not path.exists():
        raise MCPConfigError(f"MCP inventory not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise MCPConfigError(f"Unsupported inventory version: {data.get('version')}")
    return data


def _expand(value: str, env: Dict[str, str], *, allow_os_environ: bool = True) -> str:
    """Expand ${VAR} and ${VAR:-default} placeholders.

    Resolution order: explicit ``env`` (from --set) first, then ``os.environ``
    (only when *allow_os_environ* is True).

    When *allow_os_environ* is False (tracked config generation), unresolved
    placeholders are preserved as-is so secret values never leak into
    committed files.
    """
    result: List[str] = []
    i = 0
    while i < len(value):
        if value[i] != "$" or i + 1 >= len(value) or value[i + 1] != "{":
            result.append(value[i])
            i += 1
            continue

        # Find matching closing brace, honoring nesting.
        start = i
        depth = 1
        i += 2
        while i < len(value) and depth > 0:
            if value[i] == "{":
                depth += 1
            elif value[i] == "}":
                depth -= 1
            i += 1
        inner = value[start + 2 : i - 1]

        # Split var from :-default.
        colon_dash = inner.find(":-")
        if colon_dash >= 0:
            var = inner[:colon_dash]
            default = inner[colon_dash + 2 :]
        else:
            var = inner
            default = ""

        val = env.get(var)
        if not val and allow_os_environ:
            val = os.environ.get(var)
        if val:
            result.append(val)
        elif default:
            if allow_os_environ:
                # Recursively expand default so nested fallbacks resolve.
                result.append(_expand(default, env))
            else:
                # Tracked config: preserve the full ${VAR:-default} placeholder so
                # secrets and local overrides are not committed to the repo.
                result.append(value[start:i])
        else:
            result.append(value[start:i])

    return "".join(result)


def _split_command_args(command: str, args: List[str]) -> Tuple[str, List[str]]:
    """Return executable + args.

    Commands are kept as declared (npx, uv, docker, etc.) so generated configs
    remain portable across nodes and merge cleanly with existing hand-written
    entries that use the same short names.
    """
    return command, list(args)


def _collect_servers(inventory: Dict[str, Any], client: str, endpoint: str) -> List[ServerSpec]:
    specs: List[ServerSpec] = []
    defaults = inventory.get("defaults", {})

    for group in inventory.get("groups", {}).values():
        for server in group.get("servers", []):
            spec = ServerSpec(
                key=server["key"],
                description=server.get("description", ""),
                transport=server["transport"],
                url=server.get("url"),
                command=server.get("command"),
                # client_args replaces args for one client only, so a client can run
                # the same server in a narrower mode without forking the entry.
                args=server.get("client_args", {}).get(client, server.get("args", [])),
                env=server.get("env", {}),
                headers=server.get("headers", {}),
                timeout=server.get("timeout"),
                clients=server.get("clients"),
                endpoint=server.get("endpoint"),
                endpoint_prefix=server.get("endpoint_prefix"),
                endpoint_pinned=server.get("endpoint_pinned", False),
                # disabled_clients emits the entry disabled for those clients only.
                disabled=server.get("disabled", False) or client in server.get("disabled_clients", []),
            )
            if not spec.supports_client(client):
                continue
            # Resolve endpoint-specific URL defaults for groups that define them.
            # The caller's endpoint preference overrides the server's default so
            # the same server key can be rendered for fleet (Tailscale) or local
            # (localhost) consumers without duplicating inventory entries.
            # An entry may instead PIN its endpoint. A pinned entry is not a
            # server rendered at whichever endpoint the caller wants -- it
            # exists to sit alongside its sibling at the other endpoint, so
            # letting the caller rewrite it would collapse the pair into two
            # copies of one URL and silently drop the endpoint it was added for.
            if spec.endpoint_pinned and spec.endpoint:
                target_endpoint = spec.endpoint
            else:
                target_endpoint = endpoint or spec.endpoint
            if target_endpoint and spec.url is None:
                prefix = spec.endpoint_prefix or spec.key.split("-")[0]
                key = f"{prefix}_{target_endpoint}_url"
                if key in defaults:
                    spec.url = defaults[key]
            specs.append(spec)
    return specs


def _render_env(env: Dict[str, str], context: Dict[str, str], **kw: Any) -> Dict[str, str]:
    return {k: _expand(v, context, **kw) for k, v in env.items()}


def _render_headers(headers: Dict[str, str], context: Dict[str, str], **kw: Any) -> Dict[str, str]:
    return {k: _expand(v, context, **kw) for k, v in headers.items()}


def _render_args(args: List[str], context: Dict[str, str], **kw: Any) -> List[str]:
    return [_expand(a, context, **kw) for a in args]


# ---------------------------------------------------------------------------
# Client renderers
# ---------------------------------------------------------------------------


def render_claude_kimi(specs: List[ServerSpec], context: Dict[str, str], **kw: Any) -> Dict[str, Any]:
    """Render mcpServers block for Claude Code / Kimi Code CLI."""
    servers: Dict[str, Any] = {}
    for spec in specs:
        entry: Dict[str, Any] = {}
        if spec.description:
            entry["description"] = spec.description
        if spec.transport in ("sse", "http"):
            entry["type"] = spec.transport
            entry["url"] = _expand(spec.url or "", context, **kw)
            if spec.headers:
                entry["headers"] = _render_headers(spec.headers, context, **kw)
        elif spec.transport == "stdio":
            command, args = _split_command_args(spec.command or "", spec.args)
            entry["command"] = command
            entry["args"] = _render_args(args, context, **kw)
            if spec.env:
                entry["env"] = _render_env(spec.env, context, **kw)
            if spec.timeout:
                entry["timeout"] = spec.timeout
        else:
            continue
        if spec.disabled:
            entry["disabled"] = True
        servers[spec.key] = entry
    return {"mcpServers": servers}


def render_kilocode(specs: List[ServerSpec], context: Dict[str, str], **kw: Any) -> Dict[str, Any]:
    """Render KiloCode mcp + permission blocks."""
    mcp: Dict[str, Any] = {}
    permissions: Dict[str, str] = {}
    for spec in specs:
        entry: Dict[str, Any] = {}
        if spec.transport in ("sse", "http"):
            entry["type"] = "remote"
            entry["url"] = _expand(spec.url or "", context, **kw)
            if spec.headers:
                entry["headers"] = _render_headers(spec.headers, context, **kw)
        elif spec.transport == "stdio":
            command, args = _split_command_args(spec.command or "", spec.args)
            entry["type"] = "local"
            entry["command"] = [command, *_render_args(args, context, **kw)]
            if spec.env:
                entry["environment"] = _render_env(spec.env, context, **kw)
        else:
            continue
        if spec.disabled:
            # Kilo's MCP schema (McpLocalConfig / McpRemoteConfig at
            # https://app.kilo.ai/config.json) has `enabled`, not `disabled`,
            # and sets additionalProperties false.
            entry["enabled"] = False
        mcp[spec.key] = entry
        permissions[f"{spec.key}_*"] = "allow"
    return {"mcp": mcp, "permission": permissions}


def render_hermes(specs: List[ServerSpec], context: Dict[str, str], **kw: Any) -> Dict[str, Any]:
    """Render Hermes Agent config.yaml mcp_servers block."""
    servers: Dict[str, Any] = {}
    for spec in specs:
        entry: Dict[str, Any] = {"enabled": not spec.disabled}
        if spec.transport in ("sse", "http"):
            entry["type"] = spec.transport
            entry["url"] = _expand(spec.url or "", context, **kw)
            if spec.headers:
                entry["headers"] = _render_headers(spec.headers, context, **kw)
        elif spec.transport == "stdio":
            command, args = _split_command_args(spec.command or "", spec.args)
            entry["type"] = "stdio"
            entry["command"] = command
            entry["args"] = _render_args(args, context, **kw)
            if spec.env:
                entry["env"] = _render_env(spec.env, context, **kw)
        else:
            continue
        servers[spec.key] = entry
    return {"mcp_servers": servers}


def render_crush(specs: List[ServerSpec], context: Dict[str, str], **kw: Any) -> Dict[str, Any]:
    """Render Crush CLI crush.json mcp block."""
    mcp: Dict[str, Any] = {}
    for spec in specs:
        entry: Dict[str, Any] = {}
        if spec.transport == "sse":
            entry["type"] = "sse"
            entry["url"] = _expand(spec.url or "", context, **kw)
            if spec.headers:
                entry["headers"] = _render_headers(spec.headers, context, **kw)
        elif spec.transport == "http":
            entry["type"] = "http"
            entry["url"] = _expand(spec.url or "", context, **kw)
            if spec.headers:
                entry["headers"] = _render_headers(spec.headers, context, **kw)
        elif spec.transport == "stdio":
            command, args = _split_command_args(spec.command or "", spec.args)
            entry["type"] = "stdio"
            entry["command"] = command
            entry["args"] = _render_args(args, context, **kw)
            if spec.env:
                entry["env"] = _render_env(spec.env, context, **kw)
        else:
            continue
        if spec.timeout:
            entry["timeout"] = spec.timeout
        if spec.disabled:
            entry["disabled"] = True
        mcp[spec.key] = entry
    return {"mcp": mcp}


MINIMAX_LAUNCHER = PROJECT_ROOT / "pmoves" / "scripts" / "mcp-minimax" / "launch.py"


def _auth_spec(headers: Dict[str, str]) -> tuple[Optional[str], str, str]:
    """The credential variable, header name and value prefix of a remote entry.

    PMOVES is not uniform about auth. Cipher wants
    ``Authorization: Bearer <token>``; the flute gateway wants
    ``X-API-Key: <token>`` with no prefix. The inventory records the header
    map, so the shape is derived from it rather than assumed.

    Returns ``(var, header_name, value_prefix)``; ``var`` is None when the
    entry carries no credential.
    """
    for name, value in (headers or {}).items():
        match = re.search(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", value or "")
        if not match:
            continue
        prefix = ""
        head = (value or "").split("${", 1)[0].strip()
        if head:
            # "Bearer " or "Token " style prefix sits before the placeholder.
            prefix = head if head.endswith((" ", "-")) else head + " "
        return match.group(1), name, prefix
    return None, "", ""


_CREDENTIAL_SUFFIXES = ("_TOKEN", "_KEY", "_SECRET", "_PASSWORD", "_CREDENTIAL", "_API_KEY")


def _url_credential_vars(url: str) -> set:
    """Credential variables embedded in a URL.

    Agent Zero mounts its token in the URL PATH
    (``/mcp/t-<token>/sse``) rather than in a header, so a header-only
    check would miss it and leave a live placeholder in the generated
    config. Names are matched on PMOVES' credential naming convention.
    """
    found = set()
    for match in re.finditer(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", url or ""):
        name = match.group(1)
        if name.endswith(_CREDENTIAL_SUFFIXES):
            found.add(name)
    return found


def _expand_except(value: str, context: Dict[str, str], skip: set, **kw: Any) -> str:
    """Expand every ${VAR} in *value* except the names in *skip*.

    Non-secret references (node hostnames, ports) are resolved at generation
    time so the emitted entry is concrete. A secret reference is left
    literal so the launcher can resolve it at launch.
    """
    if not value:
        return value

    def repl(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name in skip:
            return match.group(0)
        return _expand(match.group(0), context, **kw)

    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", repl, value)


def render_minimax(
    specs: List[ServerSpec],
    context: Dict[str, str],
    *,
    launcher: Optional[Path] = None,
    **kw: Any,
) -> Dict[str, Any]:
    """Render the MiniMax Code MCP roster.

    MiniMax Code reads ``~/.minimax/mcp/mcp.json``. Its entry shape is close
    to Claude Code's, with two differences that matter:

    * a remote http entry is typed ``streamable-http``, not ``http``;
    * a remote entry carries its Authorization header IN THE CONFIG FILE.

    The second is why this renderer does not reuse ``render_claude_kimi``.
    PMOVES credentials do not belong in a config file an agent can read, so
    every entry that needs a credential is emitted as a stdio entry that
    hands the credential's NAME to
    ``pmoves/scripts/mcp-minimax/launch.py``, which resolves it from the
    node environment at launch. That is the same seam the fleet launcher
    uses, so the MiniMax roster and the Claude roster stop being two
    different exposure stories for one credential.

    stdio entries are wrapped too, for the same reason: their ``env`` block
    is a list of placeholders, and the launcher is what turns those into
    real values.

    Unauthenticated remote entries are rendered natively, because there is no
    secret to move.
    """
    launcher_path = launcher or MINIMAX_LAUNCHER
    servers: Dict[str, Any] = {}
    for spec in specs:
        entry: Dict[str, Any] = {}
        if spec.transport == "stdio":
            command, args = _split_command_args(spec.command or "", spec.args)
            entry["command"] = "uv"
            entry["args"] = [
                "run",
                "--quiet",
                str(launcher_path),
                "stdio",
                command,
                *args,
            ]
            # The launcher owns the environment: it loads the node env the
            # way the fleet launcher does. The declared env block is NOT
            # re-emitted here -- an unresolved ${VAR} in this file would
            # OVERRIDE the real value the launcher just exported, and the
            # server would receive the literal placeholder.
            entry["env"] = {}
        elif spec.transport in ("sse", "http"):
            header_var, header_name, prefix = _auth_spec(spec.headers)
            path_vars = _url_credential_vars(spec.url or "")
            if header_var or path_vars:
                # Secret-safe: the launcher resolves the credential at launch.
                skip = {header_var} if header_var else set()
                skip |= path_vars
                url = _expand_except(spec.url or "", context, skip, **kw)
                transport = "sse-only" if spec.transport == "sse" else "http-only"
                entry["command"] = "uv"
                entry["args"] = [
                    "run",
                    "--quiet",
                    str(launcher_path),
                    "bridge",
                    transport,
                    url,
                    header_var or "-",
                    header_name or "-",
                    prefix,
                ]
                entry["env"] = {}
            else:
                entry["type"] = "sse" if spec.transport == "sse" else "streamable-http"
                entry["url"] = _expand(spec.url or "", context, **kw)
                if spec.headers:
                    entry["headers"] = _render_headers(spec.headers, context, **kw)
        else:
            continue
        if spec.description:
            entry["description"] = spec.description
        # MiniMax disables a server with `enabled: false`, not `disabled`.
        entry["enabled"] = not spec.disabled
        servers[spec.key] = entry
    return {"mcpServers": servers}


RENDERERS = {
    "claude": render_claude_kimi,
    "kimi": render_claude_kimi,
    "opencode": render_claude_kimi,
    "kilocode": render_kilocode,
    "hermes": render_hermes,
    "crush": render_crush,
    "minimax": render_minimax,
}


# ---------------------------------------------------------------------------
# Merge / write helpers
# ---------------------------------------------------------------------------


def _deep_merge(base: Any, overlay: Any, *, _key: Optional[str] = None) -> Any:
    """Recursively merge overlay into base.

    Dicts are merged. For lists, the merge behavior depends on context:
    - 'args' values are ordered command-line arguments: overlay replaces base.
    - Other lists are concatenated with duplicates removed.
    """
    if isinstance(base, dict) and isinstance(overlay, dict):
        result = dict(base)
        for key, value in overlay.items():
            result[key] = _deep_merge(result.get(key), value, _key=key)
        return result
    if isinstance(base, list) and isinstance(overlay, list):
        if _key == "args":
            return list(overlay)
        return list(base) + [item for item in overlay if item not in base]
    return overlay


def _load_json_or_empty(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise MCPConfigError(f"Invalid JSON in {path}: {exc}")


def _backup_once(path: Path) -> None:
    backup = Path(str(path) + ".pre-mcp-bootstrap.bak")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)


def generate_for_client(
    client: str,
    *,
    inventory: Optional[Dict[str, Any]] = None,
    endpoint: str = "fleet",
    context: Optional[Dict[str, str]] = None,
    allow_os_environ: bool = True,
) -> Dict[str, Any]:
    inventory = inventory or load_inventory()
    context = context or {}
    if client not in RENDERERS:
        raise MCPConfigError(f"Unknown client: {client}")
    specs = _collect_servers(inventory, client, endpoint)
    return RENDERERS[client](specs, context, allow_os_environ=allow_os_environ)


def write_client_config(
    client: str,
    output_path: Path,
    *,
    merge: bool = True,
    inventory: Optional[Dict[str, Any]] = None,
    endpoint: str = "fleet",
    context: Optional[Dict[str, str]] = None,
    allow_os_environ: bool = True,
) -> Path:
    """Generate and write config for a single client.

    For JSON clients (Claude, Kimi, KiloCode, Crush) the output is merged with
    the existing file when merge=True. For Hermes, a YAML mcp_servers snippet
    is printed to stdout; callers are responsible for injecting it into the
    Hermes config.yaml because YAML round-tripping is left to the Hermes
    bootstrap script.
    """
    rendered = generate_for_client(client, inventory=inventory, endpoint=endpoint, context=context,
                                   allow_os_environ=allow_os_environ)

    if client == "hermes":
        # Hermes is YAML; write a snippet file for the bootstrap script to merge.
        # NEVER overwrite the real config.yaml directly.
        snippet_path = output_path.with_suffix(".mcp_snippet.json") if output_path.suffix == ".yaml" else output_path
        snippet_path.parent.mkdir(parents=True, exist_ok=True)
        snippet_path.write_text(
            "# PMOVES MCP servers (auto-generated by mcp_config_generator.py)\n"
            "# Merge this into your Hermes config.yaml under the top-level `mcp_servers:` key.\n"
            + json.dumps(rendered, indent=2),
            encoding="utf-8",
        )
        return snippet_path

    if merge:
        _backup_once(output_path)
        existing = _load_json_or_empty(output_path)
        final = _deep_merge(existing, rendered)
    else:
        final = rendered

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(final, indent=2) + "\n", encoding="utf-8")
    return output_path


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate PMOVES MCP configs for agent stacks."
    )
    parser.add_argument(
        "--client",
        choices=list(RENDERERS.keys()) + ["all"],
        required=True,
        help="Target agent stack (or 'all').",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output file path (default: client-specific known path).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="When --client=all, write each client config into this directory.",
    )
    parser.add_argument(
        "--endpoint",
        choices=["local", "fleet"],
        default="fleet",
        help="Prefer local URLs (localhost) or fleet URLs (Tailscale) where applicable.",
    )
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="Overwrite the output file instead of merging with existing config.",
    )
    parser.add_argument(
        "--inventory",
        type=Path,
        default=INVENTORY_PATH,
        help="Path to mcp_inventory.json.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print rendered config to stdout instead of writing files.",
    )
    parser.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        default=[],
        help="Override context variable for ${...} expansion (can be repeated).",
    )
    args = parser.parse_args(argv)

    inventory = load_inventory(args.inventory)
    context: Dict[str, str] = {}
    for item in args.set:
        if "=" not in item:
            print(f"ERROR: --set expects KEY=VALUE, got: {item}", file=sys.stderr)
            return 2
        k, v = item.split("=", 1)
        context[k] = v

    # Seed THIS NODE's Docker MCP gateway profile.
    #
    # The inventory carries ${PMOVES_MCP_PROFILE_ID} rather than a profile name
    # because there is no fleet-wide one: it used to hold the literal
    # `pmoves_5090_web`, so every node rendered a config that launched the
    # 5090's gateway. Seeding the CONTEXT rather than special-casing the
    # gateway's server key keeps this in the expansion path every other value
    # already uses -- no key-specific branch to keep in sync with the inventory.
    #
    # setdefault, so an explicit `--set PMOVES_MCP_PROFILE_ID=...` still wins;
    # _expand also consults os.environ, but only for clients that allow it, and
    # the placeholder has to resolve for the tracked ones too.
    if _GATEWAY_PROFILE_VAR not in context:
        resolved, why = resolve_node_gateway_profile()
        if resolved:
            context[_GATEWAY_PROFILE_VAR] = resolved
        else:
            # Loud, and specific about the consequence. Silently emitting a
            # literal `${PMOVES_MCP_PROFILE_ID}` into a client config is the
            # kind of well-formed-but-dead entry this generator exists to avoid.
            print(
                f"WARNING: {_GATEWAY_PROFILE_VAR} unresolved ({why}); the Docker MCP "
                f"gateway entry will keep the literal placeholder and will not start. "
                f"Pass --set {_GATEWAY_PROFILE_VAR}=<profile> or declare "
                f"docker_mcp.gateway_profile in this node's pmoves/config/profiles/<id>.yaml.",
                file=sys.stderr,
            )

    clients = list(RENDERERS.keys()) if args.client == "all" else [args.client]

    # Reject --client all with a single --output: each client would overwrite
    # the same file, leaving only the last client's config.
    if args.client == "all" and args.output and not args.output_dir:
        print("ERROR: --client all requires --output-dir, not --output "
              "(clients would overwrite each other)", file=sys.stderr)
        return 2

    # Determine whether this is a tracked-config write (repo-relative paths).
    # Tracked configs must preserve ${VAR} placeholders, never expand secrets.
    tracked_clients = {"claude", "kimi", "kilocode", "opencode"}

    for client in clients:
        output = args.output
        if output is None:
            if args.client == "all" and args.output_dir:
                output = args.output_dir / f"mcp.{client}.json"
            else:
                output = DEFAULT_OUTPUTS[client]

        is_tracked = client in tracked_clients and output.is_relative_to(PROJECT_ROOT)
        rendered = generate_for_client(
            client, inventory=inventory, endpoint=args.endpoint, context=context,
            allow_os_environ=not is_tracked,
        )

        if args.dry_run:
            print(f"# --- {client} -> {output} ---")
            print(json.dumps(rendered, indent=2))
            continue

        written = write_client_config(
            client,
            output,
            merge=not args.no_merge,
            inventory=inventory,
            endpoint=args.endpoint,
            context=context,
            allow_os_environ=not is_tracked,
        )
        print(f"OK Wrote {client} MCP config to {written}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
