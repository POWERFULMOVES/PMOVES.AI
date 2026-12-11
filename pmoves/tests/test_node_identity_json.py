"""`node_identity.py --format json`: the one machine form hooks and helpers read.

Lane C (TAC_HARNESS_OVERLAY_MAP.md § Claude Code native seams): SessionStart /
SubagentStart hooks and the former hostname re-derivers call the resolver
instead of guessing from the hostname. These tests pin the contract they read:
every key present on every path, null-with-a-reason when unresolved, and a
role tag that never changes who the session acts for.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RESOLVER = REPO_ROOT / "pmoves" / "tools" / "node_identity.py"

KEYS = {
    "schema", "ok", "harness", "node", "identity", "identity_name",
    "register_form", "cipher_agent_id", "cipher_agent_id_source", "role", "acting_as",
    "host_roots", "why",
}
WHY_KEYS = {"identity", "cipher_agent_id", "register_form", "host_roots", "role"}
OVERRIDES = (
    "PMOVES_NODE_ID", "PMOVES_NODE_IDENTITY", "PMOVES_CIPHER_AGENT_ID",
    "PMOVES_REGISTER_IDENTITY",
)


def _run(*args: str, **env_over: str) -> tuple[int, dict, str]:
    env = {k: v for k, v in os.environ.items() if k not in OVERRIDES}
    env.update(env_over)
    proc = subprocess.run(
        [sys.executable, str(RESOLVER), "--format", "json", *args],
        capture_output=True, text=True, env=env, timeout=60,
    )
    return proc.returncode, json.loads(proc.stdout or "{}"), proc.stderr


def _shell(**env_over: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in OVERRIDES}
    env.update(env_over)
    proc = subprocess.run(
        [sys.executable, str(RESOLVER), "--format", "cmd"],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)


def test_resolved_node_carries_every_key():
    rc, rec, err = _run(PMOVES_NODE_ID="pmoves-b850")
    assert rc == 0, err
    assert set(rec) == KEYS
    assert set(rec["why"]) == WHY_KEYS
    assert rec["schema"] == "pmoves.node_identity.v1"
    assert rec["ok"] is True
    assert rec["node"] == "knuckles"
    assert rec["cipher_agent_id"] and rec["register_form"]
    # No role: the session acts as itself, no tag appended.
    assert rec["role"] is None
    assert rec["acting_as"] == rec["register_form"]


def test_unresolved_node_is_null_with_reasons_never_a_guess():
    rc, rec, err = _run(PMOVES_NODE_ID="definitely-not-a-declared-node")
    assert rc == 0, err  # json always exits 0; consumers read `ok`
    assert set(rec) == KEYS
    assert rec["ok"] is False
    for key in ("identity", "identity_name", "register_form", "cipher_agent_id", "acting_as"):
        assert rec[key] is None, (key, rec[key])
    assert all(rec["why"][k] for k in WHY_KEYS), rec["why"]


def test_role_tags_acting_as_but_never_changes_the_card():
    _, plain, _ = _run(PMOVES_NODE_ID="pmoves-b850")
    _, tagged, _ = _run("--role", "delivery-agent", PMOVES_NODE_ID="pmoves-b850")
    assert tagged["role"] == "delivery-agent"
    assert tagged["acting_as"] == f"{plain['register_form']} / delivery-agent"
    # Negative control on behaviour: the role must not leak into the identity
    # cipher sees, the registry key, or the owner string itself.
    for key in ("cipher_agent_id", "identity", "identity_name", "register_form"):
        assert tagged[key] == plain[key], key


@pytest.mark.parametrize("role", ["", "   "])
def test_blank_role_is_no_role(role):
    _, rec, _ = _run(f"--role={role}", PMOVES_NODE_ID="pmoves-b850")
    assert rec["role"] is None
    assert rec["acting_as"] == rec["register_form"]


@pytest.mark.parametrize("node_id", ["pmoves-b850", "pmoves-5090", "definitely-not-a-declared-node"])
def test_json_agrees_with_the_shell_form(node_id):
    """One resolver, two output forms: they must never disagree."""
    _, rec, _ = _run(PMOVES_NODE_ID=node_id)
    sh = _shell(PMOVES_NODE_ID=node_id)
    assert (rec["node"] or "") == sh["PMOVES_NODE"]
    assert (rec["identity"] or "") == sh["PMOVES_RESOLVED_IDENTITY"]
    assert (rec["cipher_agent_id"] or "") == sh["PMOVES_CIPHER_AGENT_ID"]
    assert (rec["register_form"] or "") == sh["PMOVES_REGISTER_FORM"]
    assert (rec["identity_name"] or "") == sh["PMOVES_IDENTITY_NAME"]


@pytest.mark.parametrize("role", ["bad role", "x'; touch /tmp/p", "a" * 65, "-leading-dash", "role/slash"])
def test_unknown_shaped_role_is_refused_not_echoed(role):
    _, rec, _ = _run(f"--role={role}", PMOVES_NODE_ID="pmoves-b850")
    assert rec["role"] is None
    assert rec["acting_as"] == rec["register_form"]
    assert role not in json.dumps(rec)
    assert rec["why"]["role"].startswith("role refused")


@pytest.mark.parametrize("role", ["Explore", "general-purpose", "my-plugin:reviewer", "delivery-agent"])
def test_agent_type_names_are_accepted(role):
    _, rec, _ = _run(f"--role={role}", PMOVES_NODE_ID="pmoves-b850")
    assert rec["role"] == role


def test_registry_vocabulary_mismatch_is_unresolved_not_guessed():
    """An identity declared for the node but absent from agent_registry.yaml."""
    _, rec, _ = _run(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="not_a_registry_key")
    assert rec["ok"] is False
    assert rec["identity"] is None and rec["register_form"] is None and rec["acting_as"] is None
    assert "not in agent_registry.yaml" in rec["why"]["identity"]
    # Review P2-a: never the node default's card for an unresolved identity.
    assert rec["cipher_agent_id"] is None
    assert "identity is unresolved" in rec["why"]["cipher_agent_id"]


def test_typo_identity_yields_no_card_in_the_json_record_only():
    """identity_required applies to the JSON record the Claude hooks read. The
    shell/cmd output every harness launcher reads keeps origin/main's
    behaviour, the node default's card (#3577 ruling 2f: this lane speaks only
    for its own bodies)."""
    _, rec, _ = _run(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo")
    assert rec["ok"] is False and rec["cipher_agent_id"] is None
    sh = _shell(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo")
    assert sh["PMOVES_RESOLVED_IDENTITY"] == ""
    assert sh["PMOVES_CIPHER_AGENT_ID"] == "b850-claude"


def test_operator_card_override_still_wins_when_identity_unresolved():
    """PMOVES_CIPHER_AGENT_ID is the operator knowing better; it stays first, and
    the record says so (review r2 P3-a), so consumers can honour it too."""
    _, rec, _ = _run(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo",
                     PMOVES_CIPHER_AGENT_ID="b850-claude")
    assert rec["ok"] is False and rec["cipher_agent_id"] == "b850-claude"
    assert rec["cipher_agent_id_source"] == "override"
    assert "explicit operator override" in rec["why"]["cipher_agent_id"]


@pytest.mark.parametrize("env,source", [
    ({"PMOVES_NODE_ID": "pmoves-b850"}, "declared"),
    ({"PMOVES_NODE_ID": "pmoves-b850", "PMOVES_CIPHER_AGENT_ID": "b850-claude"}, "override"),
    ({"PMOVES_NODE_ID": "pmoves-b850", "PMOVES_NODE_IDENTITY": "claude_typo"}, None),
])
def test_cipher_agent_id_source_says_where_the_card_came_from(env, source):
    _, rec, _ = _run(**env)
    assert rec["cipher_agent_id_source"] == source
