#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyyaml"]
# ///
#
# PyYAML is declared because the resolver (pmoves/tools/node_identity.py) reads
# the node vocabulary and registry YAML; the hook commands are bare `uv run`.
"""One identity helper for every Claude Code hook (lane C, native seams).

Claude Code's native seams, read 2026-12-10 (TAC_HARNESS_OVERLAY_MAP.md
§ Claude Code native seams):

  * SessionStart / SubagentStart may return `additionalContext`;
  * only SessionStart (and Setup/CwdChanged/FileChanged) may append exports to
    $CLAUDE_ENV_FILE, and those reach the model's Bash commands ONLY -- not
    other hooks, MCP servers or headersHelper.

So identity has one source, `node_identity.py --format json`, and two kinds of
caller: the session/subagent hooks below, and the other hooks, which ask this
helper directly (`field <key>`) instead of expecting an env var no launcher
exports or re-deriving it from the hostname.

Modes:
    hook_identity.py session-start      # stdin: SessionStart hook JSON
    hook_identity.py subagent-start     # stdin: SubagentStart hook JSON
    hook_identity.py field <key> [--role R]   # one value, empty if unresolved

Rules:
  * Never guess. An unresolved identity is disclosed with the resolver's own
    reason; nothing is exported for it.
  * Explicit env wins. A key the session already carries is not re-exported.
  * Never fail the session. Every path exits 0.
  * A subagent acts FOR the identity that spawned it, with a role tag. It keeps
    the parent's card; the role never becomes an agentId.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
RESOLVER = REPO_ROOT / "pmoves" / "tools" / "node_identity.py"
# Test seam: point at a fake resolver. Same contract (prints one
# pmoves.node_identity.v1 object for `--format json`).
RESOLVER_ENV = "PMOVES_HOOK_IDENTITY_RESOLVER"
# Fixed on purpose, not inferred: these hooks are registered in
# .claude/settings.json and load only in Claude Code (CLI, SDK and the ACP
# adapter, which reads project settings). They never run under crush, kimi,
# codex or hermes, so they never resolve another harness's identity.
HARNESS = "claude-code"
def _timeout() -> float:
    """Resolver budget. A caller inside a tight hook timeout lowers it."""
    try:
        return max(0.5, float(os.environ.get("PMOVES_HOOK_IDENTITY_TIMEOUT", "8")))
    except ValueError:
        return 8.0


TIMEOUT_S = _timeout()

# Values written to $CLAUDE_ENV_FILE are kept to the character set Claude Code
# copies into PowerShell commands as-is (unquoted letters, digits, _@%+=:,./-).
# Anything else is withheld rather than quoted, so one odd value can never
# make every variable disappear from PowerShell (hooks doc, CLAUDE_ENV_FILE).
_PLAIN = re.compile(r"^[A-Za-z0-9_@%+=:,./-]+$")


def _unresolved(reason: str, role: Optional[str] = None) -> Dict[str, Any]:
    return {
        "schema": "pmoves.node_identity.v1", "ok": False, "harness": HARNESS,
        "node": None, "identity": None, "identity_name": None,
        "register_form": None, "cipher_agent_id": None,
        # Never the raw role: only the resolver validates one.
        "role": None, "acting_as": None, "host_roots": [],
        "why": {"identity": reason, "cipher_agent_id": reason,
                "register_form": reason, "host_roots": reason},
    }


def resolve(role: Optional[str] = None) -> Dict[str, Any]:
    """Run the ONE resolver. Any failure becomes an unresolved record."""
    resolver = os.environ.get(RESOLVER_ENV) or str(RESOLVER)
    cmd = [sys.executable, resolver, "--harness", HARNESS, "--format", "json"]
    if role:
        cmd.append(f"--role={role}")  # `=` form: a role starting with '-' is a value, not a flag
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=str(REPO_ROOT),
        )
    except subprocess.TimeoutExpired:
        return _unresolved(f"identity resolver timed out after {TIMEOUT_S:g}s", role)
    except (OSError, subprocess.SubprocessError) as exc:
        return _unresolved(f"identity resolver did not run ({type(exc).__name__})", role)
    if proc.returncode != 0:
        return _unresolved(f"identity resolver exited {proc.returncode}", role)
    try:
        rec = json.loads(proc.stdout)
    except ValueError:
        return _unresolved("identity resolver printed no JSON", role)
    if not isinstance(rec, dict) or rec.get("schema") != "pmoves.node_identity.v1":
        return _unresolved("identity resolver printed an unknown schema", role)
    return rec


def _read_hook_input() -> Dict[str, Any]:
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        return {}
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _why(rec: Dict[str, Any], key: str) -> str:
    why = rec.get("why") if isinstance(rec.get("why"), dict) else {}
    return str(why.get(key) or "no reason given")


def override_card(rec: Dict[str, Any]) -> Optional[str]:
    """The operator's explicit PMOVES_CIPHER_AGENT_ID, as the record reports it.

    Honoured even when the identity is unresolved: an explicit operator
    declaration is not a guess (review r2 P3-a). A card with any OTHER source
    beside ok:false is refused.
    """
    card = rec.get("cipher_agent_id")
    if rec.get("cipher_agent_id_source") == "override" and isinstance(card, str) and card:
        return card
    return None


def usable_value(rec: Dict[str, Any], key: str) -> str:
    """A field a consumer may use: anything when resolved; when unresolved,
    only the operator-override card."""
    if rec.get("ok"):
        value = rec.get(key)
    elif key == "cipher_agent_id":
        value = override_card(rec)
    else:
        value = None
    return value if isinstance(value, str) and "\t" not in value else ""


def _override_sentence(rec: Dict[str, Any]) -> str:
    card = override_card(rec)
    if not card:
        return ""
    return (f" The operator set PMOVES_CIPHER_AGENT_ID explicitly: pass Cipher agentId "
            f"'{card}' (an operator declaration, honoured while identity is unresolved).")


def session_context(rec: Dict[str, Any]) -> str:
    if not rec.get("ok"):
        return (
            "PMOVES identity is UNRESOLVED this session (pmoves/tools/node_identity.py: "
            f"{_why(rec, 'identity')}). Say so at session start. Do not claim or sign "
            "under a guessed name: ask the operator which owner string to use."
            + _override_sentence(rec)
        )
    parts = [
        f"PMOVES identity (resolved at session start by pmoves/tools/node_identity.py): "
        f"you are {rec.get('identity_name') or rec.get('identity')}, registry key "
        f"{rec.get('identity')}, on node '{rec.get('node')}'.",
    ]
    if rec.get("register_form"):
        parts.append(f"Sign the claim register as '{rec['register_form']}'.")
    else:
        parts.append(f"No register owner string resolved: {_why(rec, 'register_form')}.")
    if rec.get("role"):
        parts.append(
            f"This session runs as the '{rec['role']}' agent: you act FOR "
            f"{rec.get('register_form')}, and sign as '{rec.get('acting_as')}'."
        )
    if rec.get("cipher_agent_id"):
        parts.append(
            f"When calling the Cipher MCP tools, pass agentId '{rec['cipher_agent_id']}' "
            "on every call (the signing-card spelling, not the registry key)."
        )
    else:
        parts.append(
            "You have NO declared Cipher agentId: declare one per call and say so. "
            f"Reason: {_why(rec, 'cipher_agent_id')}."
        )
    parts.append(
        f"When you call pmoves_cipher_session_save, pass harness '{HARNESS}' and "
        "your own exact model id."
    )
    return " ".join(parts)


def subagent_context(rec: Dict[str, Any], agent_type: str) -> str:
    # The RESOLVER's role, not the raw hook input: node_identity.py refuses an
    # agent type outside the name shape, and the raw text must not reach prose.
    role = rec.get("role") or "unnamed"
    if not rec.get("ok"):
        return (
            f"You are a '{role}' subagent, and the identity you act for is UNRESOLVED "
            f"(pmoves/tools/node_identity.py: {_why(rec, 'identity')}). Do not claim or "
            "sign under a guessed name; report it to the agent that spawned you."
            + _override_sentence(rec)
        )
    parts = [
        f"You are a '{role}' subagent acting FOR {rec.get('register_form') or rec.get('identity')}. "
        "You have no identity of your own.",
    ]
    if rec.get("acting_as"):
        parts.append(f"Where you sign, sign as '{rec['acting_as']}'.")
    if rec.get("cipher_agent_id"):
        parts.append(
            f"When calling the Cipher MCP tools, pass agentId '{rec['cipher_agent_id']}' "
            f"(the spawning identity's card) and tag stored content 'role:{role}'."
        )
    else:
        parts.append(f"No Cipher agentId is declared: {_why(rec, 'cipher_agent_id')}.")
    return " ".join(parts)


def env_exports(rec: Dict[str, Any], environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The exports for $CLAUDE_ENV_FILE. Empty when unresolved (never guess)."""
    environ = os.environ if environ is None else environ
    if not rec.get("ok"):
        return {}
    # RULE: export only values that NO resolver or launcher reads as INPUT.
    # Everything in $CLAUDE_ENV_FILE reaches every command the model runs,
    # including other harnesses' launchers (crush-pmoves, kimi-pmoves, ...),
    # so an identity input exported here would make those sessions speak as
    # B850-CLAUDE. Identity reaches the model through additionalContext only.
    # Not exported, and why:
    #   PMOVES_AGENT_ID / AGENT_ID -- explicit operator opt-ins (persona's
    #     per-turn publish; the sign-trail signer) (review r2);
    #   PMOVES_REGISTER_IDENTITY -- node_identity.resolve_register_name's input
    #     override and nats_agent_inbox's second source: crush/kimi launched
    #     from Claude's Bash would sign the register as B850-CLAUDE, and the
    #     inbox would listen as it (final review P2, measured);
    #   PM_IDENT_CIPHER_ID -- read as input by deploy/provision/claude-pmoves.sh
    #     (:467, token bind) when that inner launcher is called directly; it is
    #     only reset where pm-node-identity.sh runs first.
    # Exported, and why it is safe:
    #   PMOVES_HARNESS -- no resolver or launcher reads it as input (it is
    #     only ever SET, by claude-pmoves.sh / .ps1, to this same value).
    wanted = {
        "PMOVES_HARNESS": HARNESS,
    }
    out: Dict[str, str] = {}
    for key, value in wanted.items():
        if not value or environ.get(key):
            continue  # unresolved field, or explicit env wins
        # fullmatch, not match: `$` in re.match also accepts a trailing newline,
        # which would write a second line into the env file.
        if not _PLAIN.fullmatch(str(value)):
            print(f"[hook-identity] {key} not exported: value outside the plain "
                  "env-file character set (withheld, not printed)", file=sys.stderr)
            continue
        out[key] = str(value)
    return out


def write_env_file(exports: Dict[str, str], path: Optional[str]) -> Optional[str]:
    """Append exports. Returns a reason string when nothing could be written."""
    if not exports:
        return None
    if not path:
        return "CLAUDE_ENV_FILE not provided"
    try:
        with open(path, "a", encoding="utf-8") as handle:
            for key, value in exports.items():
                handle.write(f"export {key}={value}\n")
    except OSError as exc:
        return f"CLAUDE_ENV_FILE not writable ({type(exc).__name__})"
    return None


def _emit(event: str, context: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}))


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    try:
        if mode == "session-start":
            data = _read_hook_input()
            role = data.get("agent_type") if isinstance(data.get("agent_type"), str) else None
            rec = resolve(role)
            context = session_context(rec)
            failed = write_env_file(env_exports(rec), os.environ.get("CLAUDE_ENV_FILE"))
            if failed:
                print(f"[hook-identity] env exports not written: {failed}", file=sys.stderr)
            _emit("SessionStart", context)
            return 0
        if mode == "subagent-start":
            data = _read_hook_input()
            agent_type = data.get("agent_type") if isinstance(data.get("agent_type"), str) else ""
            rec = resolve(agent_type or None)
            _emit("SubagentStart", subagent_context(rec, agent_type))
            return 0
        if mode == "field" and len(argv) > 2:
            # field <key>[,<key>...] [--role=<agent_type>]  -> values, tab-separated
            keys = [k for k in argv[2].split(",") if k]
            role = None
            for arg in argv[3:]:
                if arg.startswith("--role="):
                    role = arg[len("--role="):]
            rec = resolve(role)
            if not rec.get("ok"):
                # An unresolved identity yields NO value, whatever the record
                # carries -- except the operator's explicit card override.
                kept = " (operator PMOVES_CIPHER_AGENT_ID honoured)" if override_card(rec) else ""
                print(f"[hook-identity] {argv[2]}: identity unresolved ({_why(rec, 'identity')}){kept}",
                      file=sys.stderr)
            print("\t".join(usable_value(rec, k) for k in keys))
            return 0
        print(f"[hook-identity] unknown mode {mode!r}", file=sys.stderr)
        return 0
    except Exception as exc:  # never fail the session; say why
        print(f"[hook-identity] {mode}: {type(exc).__name__}: identity not provided", file=sys.stderr)
        if mode == "session-start":
            _emit("SessionStart", session_context(_unresolved(f"hook error {type(exc).__name__}")))
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
