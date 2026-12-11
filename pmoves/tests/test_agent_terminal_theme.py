"""Tests for agent_terminal_theme.py — W1 Agent Theming renderer."""
import json
import re
import os
import subprocess
import sys

import pytest

_SCRIPT = os.path.join(os.path.dirname(__file__), "..", "tools", "agent_terminal_theme.py")


def _run(args: list[str], env_override: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run the theme script and return result."""
    env = {**os.environ, "PYTHONUTF8": "1", **(env_override or {})}
    return subprocess.run(
        [sys.executable, _SCRIPT, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=10,
    )


# ---------------------------------------------------------------------------
# Banner output
# ---------------------------------------------------------------------------
class TestBanner:
    def test_known_agent_banner(self):
        result = _run(["--agent", "4090-claude", "--banner"])
        assert result.returncode == 0
        assert "4090 Claude" in result.stdout
        assert "noise-reducer" in result.stdout

    def test_unknown_agent_fails(self):
        result = _run(["--agent", "nonexistent-agent", "--banner"])
        assert result.returncode == 1
        assert "not found" in result.stderr

    def test_no_color_strips_ansi(self):
        result = _run(["--agent", "claude-opus", "--banner"], env_override={"NO_COLOR": "1"})
        assert result.returncode == 0
        assert "\033[" not in result.stdout
        assert "Claude Opus" in result.stdout


# ---------------------------------------------------------------------------
# Status bar
# ---------------------------------------------------------------------------
class TestStatusBar:
    def test_status_output(self):
        result = _run(["--agent", "4090-claude", "--status", "P7 live, 11/20 TAC"])
        assert result.returncode == 0
        assert "P7 live" in result.stdout
        assert "4090 Claude" in result.stdout


# ---------------------------------------------------------------------------
# Session header
# ---------------------------------------------------------------------------
class TestSessionHeader:
    def test_session_with_node(self):
        result = _run(["--agent", "4090-claude", "--session"])
        assert result.returncode == 0
        assert "RTX 4090" in result.stdout
        assert "noise-reducer" in result.stdout


# ---------------------------------------------------------------------------
# JSON output
# ---------------------------------------------------------------------------
class TestJsonOutput:
    def test_agent_json(self):
        result = _run(["--agent", "4090-claude", "--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["agent_id"] == "4090-claude"
        assert data["color"] == "#0D9488"
        assert data["glyph"] == "\u25c9"
        assert "noise-reducer" == data["specialization"]

    def test_session_json_includes_node(self):
        result = _run(["--agent", "z890-claude", "--session", "--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["agent_id"] == "z890-claude"
        assert "node" in data
        assert data["node"]["hardware"]["gpu"] == "RTX 3090 Ti 24GB"

    def test_roster_json(self):
        result = _run(["--roster", "--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert isinstance(data, list)
        assert len(data) >= 10
        ids = [a["agent_id"] for a in data]
        assert "claude-opus" in ids
        assert "4090-claude" in ids

    def test_demo_json(self):
        result = _run(["--demo", "--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert isinstance(data, list)
        assert all("glyph" in a for a in data)


# ---------------------------------------------------------------------------
# Whoami
# ---------------------------------------------------------------------------
class TestWhoami:
    def test_whoami_with_env(self):
        result = _run(["--whoami", "--json"], env_override={"PMOVES_AGENT_ID": "4090-claude"})
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["agent_id"] == "4090-claude"
        assert data["source"] == "env"
        assert data["theme"]["color"] == "#0D9488"

    def test_whoami_heuristic_fallback(self):
        """Without PMOVES_AGENT_ID, whoami uses hostname heuristic."""
        env = {k: v for k, v in os.environ.items() if k != "PMOVES_AGENT_ID"}
        env["PYTHONUTF8"] = "1"
        result = subprocess.run(
            [sys.executable, _SCRIPT, "--whoami", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=10,
        )
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "agent_id" in data
        assert data["source"] in ("resolver", "gateway", "fallback")

    def test_whoami_uses_the_node_identity_resolver(self):
        """Node -> card comes from node-vocabulary.yaml via node_identity.py."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("PMOVES_AGENT_ID", "PMOVES_NODE_IDENTITY", "PMOVES_CIPHER_AGENT_ID")}
        env.update(PYTHONUTF8="1", PMOVES_NODE_ID="pmoves-4090")
        result = subprocess.run(
            [sys.executable, _SCRIPT, "--whoami", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=10,
        )
        data = json.loads(result.stdout)
        assert (data["agent_id"], data["source"]) == ("4090-claude", "resolver")

    def test_unresolvable_node_says_why_instead_of_guessing(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("PMOVES_AGENT_ID", "PMOVES_NODE_IDENTITY", "PMOVES_CIPHER_AGENT_ID")}
        env.update(PYTHONUTF8="1", PMOVES_NODE_ID="definitely-not-a-node",
                   BOTZ_GATEWAY_URL="http://127.0.0.1:9")
        result = subprocess.run(
            [sys.executable, _SCRIPT, "--whoami", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=10,
        )
        data = json.loads(result.stdout)
        assert (data["agent_id"], data["source"]) == ("unresolved", "resolver")
        assert "node-vocabulary.yaml" in result.stderr

    def test_typo_identity_is_unresolved_not_the_node_default_card(self):
        """Review P2-a: a known node with a typo'd identity must not borrow its card."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("PMOVES_AGENT_ID", "PMOVES_CIPHER_AGENT_ID")}
        env.update(PYTHONUTF8="1", PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo",
                   BOTZ_GATEWAY_URL="http://127.0.0.1:9")
        result = subprocess.run(
            [sys.executable, _SCRIPT, "--whoami", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=10,
        )
        data = json.loads(result.stdout)
        assert data["agent_id"] == "unresolved"
        assert "claude_typo" in result.stderr

    def test_operator_card_override_is_honoured_when_identity_unresolved(self):
        """Review r2 P3-a: same answer as the record."""
        env = {k: v for k, v in os.environ.items() if k != "PMOVES_AGENT_ID"}
        env.update(PYTHONUTF8="1", PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo",
                   PMOVES_CIPHER_AGENT_ID="b850-claude", BOTZ_GATEWAY_URL="http://127.0.0.1:9")
        result = subprocess.run(
            [sys.executable, _SCRIPT, "--whoami", "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=10,
        )
        data = json.loads(result.stdout)
        assert (data["agent_id"], data["source"]) == ("b850-claude", "resolver")


# ---------------------------------------------------------------------------
# Remote fallback
# ---------------------------------------------------------------------------
class TestRemoteFallback:
    def test_remote_falls_back_to_local(self):
        """When gateway is unreachable, --remote should fallback to local YAML."""
        result = _run(
            ["--agent", "claude-opus", "--remote", "--banner"],
            env_override={"BOTZ_GATEWAY_URL": "http://localhost:19999"},
        )
        assert result.returncode == 0
        assert "Claude Opus" in result.stdout
        assert "falling back" in result.stderr.lower()


# ---------------------------------------------------------------------------
# Demo and roster
# ---------------------------------------------------------------------------
class TestDemoRoster:
    def test_demo_renders_all(self):
        result = _run(["--demo"])
        assert result.returncode == 0
        assert "Claude Opus" in result.stdout
        assert "4090 Claude" in result.stdout
        assert "Agent Roster" in result.stdout

    def test_roster_compact(self):
        result = _run(["--roster"])
        assert result.returncode == 0
        assert "Agent Roster" in result.stdout

    def test_no_args_shows_help(self):
        result = _run([])
        assert result.returncode == 1
        assert "usage:" in result.stdout.lower() or "usage:" in result.stderr.lower()


def test_no_hostname_identity_map_survives_in_tools():
    """Lane C: node identity has ONE source, node_identity.py + the vocabulary.

    `_HOST_MAP` lived here and botz_cli once kept a byte-identical copy ("two
    maps, one fix"). The fix for two maps is zero maps: a populated hostname ->
    identity literal anywhere in pmoves/tools is a second source of truth.
    """
    tools = os.path.join(os.path.dirname(__file__), "..", "tools")
    definitions = []
    for name in os.listdir(tools):
        if not name.endswith(".py"):
            continue
        text = open(os.path.join(tools, name), encoding="utf-8").read()
        # A POPULATED literal only (an empty `host_map = {}` guard is not one).
        # Any *HOST_MAP name, so a prefixed copy cannot slip past the ratchet.
        if re.search(r"^\s*\w*host_?map\s*=\s*\{\s*(?:$|[\"'])", text, re.M | re.I):
            definitions.append(name)
    # ONE sanctioned exception, temporary: the NATS inbox keeps origin/main's
    # chain byte-equivalent until the operator decides the 5090's
    # node-vocabulary entry (POWERFULMOVES is `kind: unresolved`), or the 5090
    # inbox would listen as POWERFULMOVES-agent. Follow-up in PR #3577.
    assert definitions in ([], ["nats_agent_inbox.py"]), (
        f"hostname identity maps reintroduced in {definitions}")
