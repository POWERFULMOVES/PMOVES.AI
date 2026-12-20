#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""install-profile.py -- register the PMOVES MCP servers in MiniMax Code.

WHY A SCRIPT
  The MiniMax Code MCP list lives at {{DATA_DIR}}/mcp/mcp.json. Registering
  the PMOVES servers means pointing each entry at THIS checkout's
  pmoves/scripts/mcp-minimax/launch.py, so the path changes whenever the
  checkout moves -- a merged worktree, a re-clone, a different node.

  Re-running this script re-points the entries at the current checkout
  without touching anything else in the file.

WHAT IT REGISTERS
  Every entry is a stdio server whose command is the PMOVES launcher. The
  launcher loads the node environment and execs the real server, so NO
  credential is written into the MiniMax config -- only the name of the
  environment variable to read.

USAGE
  python install-profile.py [--data-dir <dir>] [--dry-run]

  --data-dir  MiniMax Code data directory. Defaults to $MINIMAX_DATA_DIR,
              then the platform default.
  --dry-run   print the resulting entries and the target file; write
              nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
LAUNCHER = SCRIPT_DIR / "launch.py"

# The PMOVES MCP servers this node can actually serve.
#
# Cipher is reached through the LOCAL entry: this node publishes 8105 on
# 127.0.0.1, so the fleet entry (TS_Z890:8105) is refused. Agent Zero's
# MCP protocol server is NOT registered here -- see the note below.
#
# Every entry is a stdio server whose command is the PMOVES launcher. The
# launcher loads the node environment and execs the real server, so NO
# credential is written into the MiniMax config -- only the name of the
# environment variable to read.
#
# NOT REGISTERED, AND WHY
#   agent-zero      The A0 MCP protocol server is DISABLED on this node, so
#                   every session would fail. The URL shape is right --
#                   upstream A0 mounts the MCP proxy at /mcp and documents
#                   /mcp/t-<token>/sse on the same port as the Web UI -- but
#                   the running container is stale: A0_SET_mcp_server_enabled
#                   is absent, so A0 refuses with 403 "MCP server is
#                   disabled", and A0_SET_mcp_server_token is empty, so A0
#                   auto-generates a token no host client knows. Fixed by
#                   recreating the container through the canonical road
#                   (make -C pmoves up-a0-archon-scoped SERVICES=agent-zero),
#                   which resolves the token via --env-file.
#   huggingface     @llmindset/hf-mcp-server@0.3.30 fails to start on
#                   Node 20 (ESM export mismatch with @llmindset/hf-mcp),
#                   and the official @modelcontextprotocol/server-huggingface
#                   is not on npm. Not PMOVES-critical.
#   pmoves-hirag-mcp  Its submodule is now initialized, but the server
#                   still fails to start: hirag_mcp/server.py raises
#                   AttributeError: 'Server' object has no attribute
#                   'list_tools' against the installed mcp SDK. That is
#                   a defect in the submodule, not in this config.
SERVERS = {
    "pmoves-cipher-local": {
        "mode": "bridge",
        "args": [
            "sse-only",
            "http://localhost:8105/mcp/sse",
            "CIPHER_API_TOKEN",
            "Authorization",
            "Bearer ",
        ],
        "description": (
            "PMOVES Cipher memory (local node entry). bearer from "
            "CIPHER_API_TOKEN, resolved at launch. agentId must be this "
            "node's signing card id."
        ),
    },
    "pmoves-nats-fleet": {
        "mode": "stdio",
        "args": [
            "uv",
            "--directory",
            str(REPO_ROOT / "pmoves-nats-mcp"),
            "run",
            "python",
            "-m",
            "nats_mcp.server",
        ],
        "description": (
            "PMOVES NATS fleet control. Uses NATS_URL / NATS_CREDS from "
            "the node environment, resolved at launch."
        ),
    },
    "pmoves-supabase": {
        "mode": "stdio",
        "args": [
            "npx",
            "-y",
            "@supabase/mcp-server-postgrest@0.1.1",
            "--apiUrl",
            "$SUPABASE_REST_URL",
            "--apiKey",
            "$SUPABASE_SERVICE_ROLE_KEY",
            "--schema",
            "public",
        ],
        "description": (
            "PMOVES Supabase PostgREST. Credentials are resolved at "
            "launch; they are not stored in this config."
        ),
    },
    "hostinger-mcp": {
        "mode": "stdio",
        "args": [
            "npx",
            "-y",
            "github:POWERFULMOVES/pmoves-hostinger-api-mcp-server#094e38c",
        ],
        "description": (
            "Hostinger API MCP, pinned to commit 094e38c. HOSTINGER_API_KEY "
            "is resolved at launch."
        ),
    },
}


def default_data_dir() -> Path:
    env = os.environ.get("MINIMAX_DATA_DIR")
    if env:
        return Path(env)
    home = Path.home()
    if os.name == "nt":
        return home / ".minimax"
    return home / ".minimax"


def default_target() -> Path:
    """The MiniMax Code USER roster file.

    MiniMax Code keeps TWO files under the runtime data dir:

      ~/.minimax/mcp.json     -- the user roster, the one this script writes
      ~/.minimax/mcp/mcp.json -- the runtime's BUILT-IN servers
                                (matrix, playwright, cu, trash), owned by the
                                runtime. Writing here would clobber them.
    """
    return default_data_dir() / "mcp.json"


def build_entries() -> dict:
    entries = {}
    for name, spec in SERVERS.items():
        args = ["run", "--quiet", str(LAUNCHER), spec["mode"]] + list(spec["args"])
        entries[name] = {
            "command": "uv",
            "args": args,
            "env": {},
            "enabled": True,
            "configured": True,
            "description": spec["description"],
        }
    return entries


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--output", default=None,
                        help="Target file. Defaults to <data-dir>/mcp.json, the "
                             "MiniMax Code USER roster (NOT mcp/mcp.json, which "
                             "holds the runtime's built-in servers).")
    parser.add_argument("--dry-run", action="store_true")
    opts = parser.parse_args()

    data_dir = Path(opts.data_dir) if opts.data_dir else default_data_dir()
    target = Path(opts.output) if opts.output else default_target()
    entries = build_entries()

    if opts.dry_run:
        print(f"target: {target}")
        print(json.dumps(entries, indent=2))
        return 0

    if not target.exists():
        print(f"install-profile: {target} does not exist", file=sys.stderr)
        return 1

    backup = target.with_suffix(".json.bak")
    shutil.copy2(target, backup)

    config = json.loads(target.read_text(encoding="utf-8"))
    servers = config.setdefault("mcpServers", {})
    for name, entry in entries.items():
        servers[name] = entry

    target.write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"install-profile: registered {len(entries)} PMOVES MCP servers -> {target}")
    print(f"install-profile: previous file backed up to {backup}")
    for name in entries:
        print(f"  - {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
