#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""launch.py -- run a PMOVES MCP server with the node environment loaded.

WHY THIS EXISTS
  PMOVES credentials live in `pmoves/env.shared`, which the fleet keeps OUT
  of every agent-readable config: the launcher sources it and starts the
  client with the environment already populated. A client started from a
  desktop GUI never gets that for free.

  MiniMax Code stores its MCP server list in a local config file, so a
  credential placed there would be a credential written to disk in clear.
  This launcher avoids that: the MCP entry stores a COMMAND, and the
  credential exists only in the child process environment for the lifetime
  of that server.

  It is also the bridge for the SSE servers. MiniMax can speak SSE
  natively, but an SSE entry carries its Authorization header in the
  config file -- exactly where a credential must not live. The `sse` mode
  instead hands the URL and the token to `mcp-remote`, which presents the
  token as a header and serves stdio to the client.

USAGE
  launch.py stdio <command> [args...]
  launch.py sse <url> <token-var> [extra mcp-remote args...]

  In `stdio` mode, `$VAR` / `${VAR}` references in <args> are expanded
  AFTER the environment is loaded, so an argument may name a secret
  without carrying it:

      launch.py stdio npx @supabase/mcp-server-postgrest \
          --apiUrl '$SUPABASE_REST_URL' --apiKey '$SUPABASE_SERVICE_ROLE_KEY'

  In `sse` mode the URL may contain the same references, which is how the
  Agent Zero token (mounted in the URL PATH) is supplied:

      launch.py sse 'http://z890:8081/mcp/t-${AGENT_ZERO_MCP_TOKEN}/sse' \
          AGENT_ZERO_MCP_TOKEN

ENVIRONMENT LOADING
  The file order mirrors `pmoves/scripts/with-env.sh`, which is the
  fleet's sanctioned loader: shared defaults, then the per-node
  `env.shared`, then the tier overlays, then the local overlays.

  `env.shared` is per NODE, not per checkout, so it is read from the main
  checkout (the git common dir) when the current tree does not carry one.
  The command itself runs against the CURRENT tree, so a worktree's
  `pmoves-nats-mcp/` is the code that gets exercised.

  The parser is PMOVES' own `pmoves/tools/_secrets_common.py` -- the
  single source of truth for env-file semantics. It is imported from
  disk rather than reimplemented so the two loaders cannot drift.
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]  # pmoves/scripts/mcp-minimax -> repo root

# File order mirrors with-env.sh.
ENV_FILES = [
    "env.shared.generated",
    "env.shared",
    "env.tier-data",
    "env.tier-supabase",
    "env.tier-api",
    "env.tier-llm",
    "env.tier-media",
    "env.tier-agent",
    "env.tier-worker",
    "env.tier-ui",
    "env.tier-supabase.urlencoded",
    ".env.generated",
    ".env.local",
]

VAR_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
# ${VAR:-default} -- the default may itself contain a ${OTHER} reference.
VAR_DEFAULT = re.compile(
    r"\$\{([A-Za-z_][A-Za-z0-9_]*):-((?:[^{}]|\$\{[^{}]*\})*)\}"
)


def load_secrets_common():
    """Import pmoves/tools/_secrets_common.py by path."""
    target = REPO_ROOT / "pmoves" / "tools" / "_secrets_common.py"
    spec = importlib.util.spec_from_file_location("pmoves_secrets_common", target)
    module = importlib.util.module_from_spec(spec)
    sys.modules["pmoves_secrets_common"] = module
    spec.loader.exec_module(module)
    return module


def pmoves_dir() -> Path:
    """The pmoves/ dir that holds this NODE's environment files."""
    candidate = REPO_ROOT / "pmoves"
    if (candidate / "env.shared").exists():
        return candidate
    try:
        common = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=20,
        )
        git_common = (common.stdout or "").strip()
    except Exception:  # noqa: BLE001
        git_common = ""
    if git_common:
        main_root = (Path(git_common) / "..").resolve()
        if (main_root / "pmoves" / "env.shared").exists():
            return main_root / "pmoves"
    return candidate


def load_env() -> dict:
    """Build the node environment: parsed env files over the inherited env."""
    env = dict(os.environ)
    try:
        secrets = load_secrets_common()
    except Exception as exc:  # noqa: BLE001
        print(f"pmoves-mcp: env parser unavailable ({exc})", file=sys.stderr)
        return env

    base = pmoves_dir()
    values = {}
    for name in ENV_FILES:
        path = base / name
        if not path.exists():
            continue
        try:
            values.update(secrets.parse_env_file(path))
        except Exception as exc:  # noqa: BLE001
            print(f"pmoves-mcp: could not parse {name}: {exc}", file=sys.stderr)

    # Forward references (SUPABASE_ANON_KEY=${ANON_KEY}) resolve in a
    # second pass, as with-env.sh's temporary file does.
    for _ in range(3):
        changed = False
        for key, value in list(values.items()):
            if not isinstance(value, str) or "${" not in value:
                continue

            def sub(match):
                ref = match.group(1) or match.group(2)
                return values.get(ref, match.group(0))

            resolved = VAR_REF.sub(sub, value)
            if resolved != value:
                values[key] = resolved
                changed = True
        if not changed:
            break

    env.update(values)
    return env


def expand(text: str, env: dict) -> str:
    """Expand $VAR / ${VAR} / ${VAR:-default} in one argument.

    Unknown names pass through unchanged. Defaults are themselves expanded,
    so ${A:-${B}} resolves B when A is unset.
    """
    if not text:
        return text

    def default_sub(match):
        name = match.group(1)
        if env.get(name):
            return match.group(0)
        return expand(match.group(2), env)

    text = VAR_DEFAULT.sub(default_sub, text)

    def sub(match):
        ref = match.group(1) or match.group(2)
        return env.get(ref, match.group(0))

    return VAR_REF.sub(sub, text)


def npx_command() -> list:
    """The command that runs npx, on Windows and POSIX alike."""
    found = resolve_exec("npx")
    if not found:
        print("pmoves-mcp: npx is not on PATH", file=sys.stderr)
        sys.exit(1)
    return found


def resolve_exec(command: str) -> list:
    """Resolve a bare command name to something the OS can actually start.

    On Windows the npm CLIs install as npx.CMD / npx.ps1, and
    CreateProcess cannot start a .cmd directly -- it has to go through
    cmd.exe. Python's shutil.which can hand back the .ps1 shim, which
    cannot be executed either, so the .cmd sibling is preferred.
    """
    if os.sep in command or "/" in command:
        return [command]

    if os.name == "nt":
        for ext in (".cmd", ".exe", ".bat"):
            found = shutil.which(command + ext)
            if found:
                if ext in (".cmd", ".bat"):
                    return ["cmd", "/c", found]
                return [found]

    found = shutil.which(command)
    if not found:
        return [command]
    if os.name == "nt" and found.lower().endswith((".cmd", ".bat")):
        return ["cmd", "/c", found]
    return [found]


def run_stdio(env: dict, argv: list) -> int:
    if not argv:
        print("usage: launch.py stdio <command> [args...]", file=sys.stderr)
        return 64
    command = resolve_exec(argv[0]) + [expand(a, env) for a in argv[1:]]
    proc = subprocess.Popen(command, env=env, cwd=str(REPO_ROOT))
    return proc.wait()


def run_bridge(env: dict, argv: list) -> int:
    """Bridge a remote MCP server (sse or streamable-http) to stdio.

    argv: <transport> <url> <token-var> [header-name] [value-prefix]

    The transport is passed through to mcp-remote as --transport, so
    `sse-only` and `http-only` are both expressible. Pinning it matters:
    mcp-remote's default http-first strategy probes the URL with a request
    that never returns against a live SSE stream, which is why an
    unpinned bridge hangs.

    header-name / value-prefix carry the auth shape, because PMOVES is not
    uniform: Cipher wants `Authorization: Bearer <token>` while the flute
    gateway wants `X-API-Key: <token>` with no prefix. A token var of "-"
    means the credential lives in the URL path instead of a header -- Agent
    Zero mounts it as /mcp/t-<token>/sse -- and then no auth header is sent.
    """
    if len(argv) < 3:
        print(
            "usage: launch.py bridge <sse-only|http-only> <url> <token-var> "
            "[header-name] [value-prefix]",
            file=sys.stderr,
        )
        return 64
    transport = argv[0]
    url = expand(argv[1], env)
    token_var = argv[2]
    header_name = argv[3] if len(argv) > 3 else ""
    value_prefix = argv[4] if len(argv) > 4 else ""
    extra = argv[5:]

    token = env.get(token_var, "") if token_var != "-" else ""
    if token_var != "-" and not token:
        print(
            f"pmoves-mcp: token var {token_var} is empty or unset",
            file=sys.stderr,
        )
        return 1

    command = npx_command() + ["-y", "mcp-remote", url]
    if token and header_name and header_name != "-":
        command += ["--header", f"{header_name}:{value_prefix}{token}"]
    command += [
        "--transport", transport,
        # These endpoints are plain http on the node's loopback / tailnet.
        "--allow-http",
        # Keeps the bridge's stderr out of the MCP channel.
        "--silent",
        # A bounded connect, so an unreachable endpoint fails fast instead of
        # hanging the MCP server.
        "--connect-timeout", "20",
    ]
    command += extra

    proc = subprocess.Popen(command, env=env, cwd=str(REPO_ROOT))
    return proc.wait()


def run_sse(env: dict, argv: list) -> int:
    """Shorthand for `bridge sse-only` with the common bearer auth shape.

    Keeps `Authorization: Bearer <token>` as the default so an entry
    written against the short form keeps working. Use `bridge` directly
    when the server wants a different header (X-API-Key) or a token in
    the URL path.
    """
    if len(argv) < 2:
        print("usage: launch.py sse <url> <token-var> [args...]", file=sys.stderr)
        return 64
    return run_bridge(env, ["sse-only"] + list(argv[:2]) + ["Authorization", "Bearer "] + list(argv[2:]))


def main(argv: list) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 64
    mode = argv[0]
    env = load_env()
    if mode == "stdio":
        return run_stdio(env, argv[1:])
    if mode == "sse":
        return run_sse(env, argv[1:])
    if mode == "bridge":
        return run_bridge(env, argv[1:])
    print(f"pmoves-mcp: unknown mode {mode!r}", file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
