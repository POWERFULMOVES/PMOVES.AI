import json

from pmoves.tools import nats_agent_inbox


def test_parse_subjects_defaults_when_empty():
    assert nats_agent_inbox.parse_subjects(None) == list(nats_agent_inbox.DEFAULT_SUBJECTS)
    assert nats_agent_inbox.parse_subjects(" , ") == list(nats_agent_inbox.DEFAULT_SUBJECTS)


def test_parse_subjects_splits_and_strips():
    assert nats_agent_inbox.parse_subjects("claw.task.assign.v1, branch.>") == [
        "claw.task.assign.v1",
        "branch.>",
    ]


def test_append_record_writes_jsonl(tmp_path):
    path = tmp_path / "inbox" / "5090-CODEX.jsonl"
    record = {"subject": "claw.task.assign.v1", "payload": {"task": "smoke"}}

    nats_agent_inbox.append_record(path, record)

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == record


def test_inbox_path_sanitizes_agent_id(tmp_path):
    path = nats_agent_inbox.inbox_path("5090/CODEX test", str(tmp_path))
    assert path.name == "5090_CODEX_test.jsonl"


def test_resolve_host_nats_url_rewrites_docker_dns(monkeypatch):
    monkeypatch.delenv("PMOVES_NATS_NO_HOST_REWRITE", raising=False)
    assert (
        nats_agent_inbox.resolve_host_nats_url("nats://nats:s3cr3t@nats:4222")
        == "nats://nats:s3cr3t@127.0.0.1:4222"
    )


# --- agent identity resolution -------------------------------------------
# On node 5090 (2026-11-23) the inbox connected as pmoves-agent-inbox-5090-CODEX
# and wrote 5090-CODEX.jsonl because "5090-CODEX" was the hardcoded default.
# Order now: PMOVES_AGENT_ID, PMOVES_REGISTER_IDENTITY, the canonical node
# resolver (agent_terminal_theme._resolve_whoami, what node-sitrep prints),
# then "<hostname>-agent". Never a fixed agent string.

import socket

import pytest

_IDENTITY_ENV = ("PMOVES_AGENT_ID", "PMOVES_REGISTER_IDENTITY")


@pytest.fixture
def clean_identity_env(monkeypatch):
    for name in _IDENTITY_ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_agent_id_env_wins_over_everything(clean_identity_env):
    clean_identity_env.setenv("PMOVES_AGENT_ID", "spark-claude")
    clean_identity_env.setenv("PMOVES_REGISTER_IDENTITY", "B850-CLAUDE-FUNNEL")
    clean_identity_env.setattr(nats_agent_inbox, "_canonical_identity", lambda: "5090-claude")
    assert nats_agent_inbox.resolve_agent_id() == ("spark-claude", "PMOVES_AGENT_ID")


def test_register_identity_is_second(clean_identity_env):
    clean_identity_env.setenv("PMOVES_REGISTER_IDENTITY", "B850-CLAUDE-FUNNEL")
    clean_identity_env.setattr(nats_agent_inbox, "_canonical_identity", lambda: "5090-claude")
    assert nats_agent_inbox.resolve_agent_id() == ("B850-CLAUDE-FUNNEL", "PMOVES_REGISTER_IDENTITY")


def test_canonical_resolver_is_third(clean_identity_env):
    clean_identity_env.setattr(nats_agent_inbox, "_canonical_identity", lambda: "5090-claude")
    assert nats_agent_inbox.resolve_agent_id() == ("5090-claude", "whoami")


def test_hostname_fallback_is_last_and_never_codex(clean_identity_env):
    clean_identity_env.setattr(nats_agent_inbox, "_canonical_identity", lambda: None)
    clean_identity_env.setattr(socket, "gethostname", lambda: "test-box")
    assert nats_agent_inbox.resolve_agent_id() == ("test-box-agent", "hostname")


def test_blank_env_values_fall_through(clean_identity_env):
    clean_identity_env.setenv("PMOVES_AGENT_ID", "  ")
    clean_identity_env.setenv("PMOVES_REGISTER_IDENTITY", "")
    clean_identity_env.setattr(nats_agent_inbox, "_canonical_identity", lambda: "5090-claude")
    assert nats_agent_inbox.resolve_agent_id() == ("5090-claude", "whoami")


def test_canonical_identity_treats_unknown_as_unresolved(clean_identity_env):
    clean_identity_env.setattr(nats_agent_inbox, "_load_whoami", lambda: (lambda: "unknown"))
    assert nats_agent_inbox._canonical_identity() is None


def test_canonical_identity_survives_a_broken_resolver(clean_identity_env):
    def boom():
        raise RuntimeError("resolver exploded")

    clean_identity_env.setattr(nats_agent_inbox, "_load_whoami", lambda: boom)
    assert nats_agent_inbox._canonical_identity() is None


def test_canonical_identity_reuses_the_sitrep_resolver(clean_identity_env):
    """The real agent_terminal_theme resolver, via its hostname map (no gateway call)."""
    clean_identity_env.setattr(socket, "gethostname", lambda: "PMOVES-4090")
    assert nats_agent_inbox._load_whoami() is not None
    assert nats_agent_inbox._canonical_identity() == "4090-claude"


def test_parser_default_is_lazy_and_not_codex():
    args = nats_agent_inbox.build_parser().parse_args([])
    assert args.agent_id is None
    assert "CODEX" not in (nats_agent_inbox.build_parser().format_help())


# --- lane C (#3577 review): the inbox stays byte-equivalent to origin/main --
# agent_terminal_theme's whoami moved onto node_identity.py, where the 5090's
# hostname POWERFULMOVES is `kind: unresolved`. The inbox must NOT follow it
# until the operator decides that vocabulary entry: on origin/main a
# POWERFULMOVES host with no env listens as 5090-claude.

@pytest.mark.parametrize("hostname,expected", [
    ("POWERFULMOVES", "5090-claude"),
    ("PMOVES-4090", "4090-claude"),
    ("PMOVES-Z890", "z890-claude"),
])
def test_inbox_identity_matches_origin_main_for_known_hostnames(clean_identity_env, hostname, expected):
    clean_identity_env.setattr(socket, "gethostname", lambda: hostname)
    assert nats_agent_inbox.resolve_agent_id() == (expected, "whoami")


def test_inbox_ignores_node_identity_overrides_like_origin_main(clean_identity_env):
    """origin/main's chain never read PMOVES_NODE_ID; neither does the inbox yet."""
    clean_identity_env.setattr(socket, "gethostname", lambda: "POWERFULMOVES")
    clean_identity_env.setenv("PMOVES_NODE_ID", "definitely-not-a-node")
    assert nats_agent_inbox.resolve_agent_id() == ("5090-claude", "whoami")


# --- review r2 P1: probe exactly as the reviewer did -----------------------
# A subprocess per case: faked hostname, EVERY identity env unset (or one set),
# the BoTZ gateway on a closed port, and no monkeypatching of
# _canonical_identity -- the whole chain runs as it does in production.
# Expected values are origin/main's, measured with this same probe against a
# throwaway origin/main worktree (2026-12-10).
_PROBE = r"""
import json, socket, sys
socket.gethostname = lambda: sys.argv[1]
sys.path.insert(0, sys.argv[2])
import nats_agent_inbox
print(json.dumps(list(nats_agent_inbox.resolve_agent_id())))
"""
_ALL_IDENTITY_ENV = ("PMOVES_AGENT_ID", "PMOVES_REGISTER_IDENTITY", "PMOVES_NODE_ID",
                     "PMOVES_NODE_IDENTITY", "PMOVES_CIPHER_AGENT_ID", "PMOVES_HARNESS")


def _probe(hostname, **env_set):
    import os
    import subprocess
    import sys as _sys
    from pathlib import Path
    tools = Path(nats_agent_inbox.__file__).resolve().parent
    env = {k: v for k, v in os.environ.items() if k not in _ALL_IDENTITY_ENV}
    env.update(BOTZ_GATEWAY_URL="http://127.0.0.1:9", **env_set)
    proc = subprocess.run([_sys.executable, "-c", _PROBE, hostname, str(tools)],
                          capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return tuple(json.loads(proc.stdout.strip().splitlines()[-1]))


@pytest.mark.parametrize("hostname,env_set,expected", [
    ("POWERFULMOVES", {}, ("5090-claude", "whoami")),
    ("some-laptop", {}, ("4090-claude", "whoami")),
    ("pmoves-b850", {}, ("pmoves-b850-agent", "hostname")),
    ("PMOVES-4090", {}, ("4090-claude", "whoami")),
    ("POWERFULMOVES", {"PMOVES_AGENT_ID": "explicit-id"}, ("explicit-id", "PMOVES_AGENT_ID")),
    ("pmoves-b850", {"PMOVES_REGISTER_IDENTITY": "B850-CLAUDE"}, ("B850-CLAUDE", "PMOVES_REGISTER_IDENTITY")),
    ("pmoves-b850", {"PMOVES_NODE_ID": "pmoves-b850"}, ("pmoves-b850-agent", "hostname")),
    ("POWERFULMOVES", {"PMOVES_NODE_IDENTITY": "claude_b850"}, ("5090-claude", "whoami")),
])
def test_inbox_resolution_equals_origin_main(hostname, env_set, expected):
    assert _probe(hostname, **env_set) == expected
