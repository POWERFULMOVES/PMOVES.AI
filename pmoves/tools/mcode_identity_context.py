#!/usr/bin/env python3
"""SessionStart context for MiniMax Code (harness key ``minimax-code``).

The desktop app does not run ``deploy/provision/minimax-pmoves.sh``, so the
node identity resolved by that launcher never reaches the model through env
alone. This wrapper is the session-start surface: the project hook
(``.minimax/hooks.json``) runs it and its plain stdout is added to context.

Contract:
  * prints the resolver's identity, cipher agentId and register form;
  * always exits 0 -- an unresolved identity prints the resolver's reason
    (fail-open, always loud), and even a wrapper error prints one line;
  * reads ``PMOVES_NODE_ID`` from the environment, falling back to
    ``.claude/settings.local.json``'s ``env`` block (the same fallback
    pm-node-identity.sh uses for hosts whose hostname is a vocabulary
    collision).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS = "minimax-code"
NODE_ID_FALLBACK = REPO_ROOT / ".claude" / "settings.local.json"


def _apply_node_id_fallback() -> None:
    """Read PMOVES_NODE_ID from settings.local.json when the env has none."""
    if (os.environ.get("PMOVES_NODE_ID") or "").strip():
        return
    try:
        data = json.loads(NODE_ID_FALLBACK.read_text(encoding="utf-8"))
        node_id = str(((data.get("env") or {}).get("PMOVES_NODE_ID")) or "").strip()
        if node_id:
            os.environ["PMOVES_NODE_ID"] = node_id
    except Exception:
        # A missing or malformed settings file is not this wrapper's failure;
        # the resolver answers unresolved with its reason and the hook stays 0.
        pass


def _render() -> str:
    _apply_node_id_fallback()
    tools_dir = str(REPO_ROOT / "pmoves" / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import node_identity  # noqa: PLC0415 -- local import so errors stay inside _render

    record = node_identity.identity_record(HARNESS)
    node = record.get("node") or "unknown"
    if record.get("ok"):
        identity = record.get("identity")
        name = record.get("identity_name") or identity
        register_form = record.get("register_form")
        cipher = record.get("cipher_agent_id") or "none"
        return "\n".join([
            f"PMOVES node identity (harness {HARNESS}):",
            f"node: {node}",
            f"identity: {identity}",
            f"name: {name}",
            f"register_form: {register_form}",
            f"cipher_agent_id: {cipher}",
            "",
            f"You are {name}, signing the register as '{register_form}'.",
            f"When calling Cipher MCP tools, pass agentId '{cipher}'.",
        ])
    why = record.get("why") or {}
    return "\n".join([
        f"PMOVES node identity (harness {HARNESS}): unresolved on node {node}",
        f"why: {why.get('identity') or 'no reason given'}",
        f"cipher_agent_id: none ({why.get('cipher_agent_id') or 'no reason'})",
    ])


def main() -> int:
    try:
        text = _render()
    except Exception as exc:  # noqa: BLE001 -- fail-open: context line, never a failed hook
        text = (
            f"PMOVES node identity (harness {HARNESS}): unresolved "
            f"(wrapper error: {type(exc).__name__}: {exc})"
        )
    try:
        print(text)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
