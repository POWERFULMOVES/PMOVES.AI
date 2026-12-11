"""Lane C: the shared hook identity helper and the hooks that read it.

Every test runs against a FAKE resolver (PMOVES_HOOK_IDENTITY_RESOLVER) and a
temp CLAUDE_ENV_FILE, so nothing here reads the node's real identity, env
files or tokens. The bash-hook tests copy the hook into a temp tree whose
pmoves/tools stand-ins record their argv instead of signing or publishing.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pmoves.tools.bash_resolver import find_bash, resolve_bash

REPO_ROOT = Path(__file__).resolve().parents[3]
HOOKS = REPO_ROOT / ".claude" / "hooks"
HELPER = HOOKS / "identity" / "hook_identity.py"

RESOLVED = {
    "schema": "pmoves.node_identity.v1", "ok": True, "harness": "claude-code",
    "node": "testnode", "identity": "claude_testnode", "identity_name": "TEST-CLAUDE",
    "register_form": "TEST-CLAUDE (Testnode)", "cipher_agent_id": "test-claude",
    "role": None, "acting_as": "TEST-CLAUDE (Testnode)", "host_roots": [],
    "why": {"identity": "fake", "cipher_agent_id": "fake", "register_form": "fake", "host_roots": "fake"},
}
# Deliberately KEEPS a card beside ok:false (review P2-a): a resolver that
# leaks the node default's card must not be able to mask a helper that forgets
# to check `ok`. The helper has to refuse the card on its own.
UNRESOLVED = dict(RESOLVED, ok=False, node=None, identity=None, identity_name=None,
                  register_form=None, acting_as=None,
                  why={k: "fake: node unidentified" for k in RESOLVED["why"]})

FAKE_RESOLVER = r'''
import json, os, sys, time
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
rc = int(os.environ.get("FAKE_RC", "0"))
if rc:
    sys.exit(rc)
if os.environ.get("FAKE_GARBAGE"):
    print("not json"); sys.exit(0)
rec = json.loads(os.environ["FAKE_IDENTITY_JSON"])
args = sys.argv[1:]
roles = [a.split("=", 1)[1] for a in args if a.startswith("--role=")]
if roles:
    role = roles[0].strip() or None
    rec["role"] = role
    if role and rec.get("register_form"):
        rec["acting_as"] = rec["register_form"] + " / " + role
print(json.dumps(rec))
'''

IDENTITY_ENV = ("PMOVES_AGENT_ID", "AGENT_ID", "PM_IDENT_CIPHER_ID", "PMOVES_REGISTER_IDENTITY",
                "PMOVES_HARNESS", "CLAUDE_ENV_FILE", "PMOVES_NODE_ID", "PMOVES_NODE_IDENTITY",
                "PMOVES_CIPHER_AGENT_ID")


@pytest.fixture
def fake(tmp_path):
    resolver = tmp_path / "fake_resolver.py"
    resolver.write_text(FAKE_RESOLVER, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in IDENTITY_ENV}
    env["PMOVES_HOOK_IDENTITY_RESOLVER"] = str(resolver)
    env["FAKE_IDENTITY_JSON"] = json.dumps(RESOLVED)
    return env


def _helper(env, *args, stdin=""):
    proc = subprocess.run([sys.executable, str(HELPER), *args], input=stdin,
                          capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return proc


def _context(proc, event):
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == event
    return out["additionalContext"]


def _exports(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return dict(line[len("export "):].split("=", 1) for line in lines if line.startswith("export "))


# ---------------------------------------------------------------- SessionStart
def test_session_start_discloses_identity_and_exports_env(fake, tmp_path):
    envf = tmp_path / "env"
    envf.touch()
    fake["CLAUDE_ENV_FILE"] = str(envf)
    ctx = _context(_helper(fake, "session-start", stdin='{"source":"startup"}'), "SessionStart")
    # Identity reaches the model through additionalContext ...
    assert "TEST-CLAUDE (Testnode)" in ctx and "'test-claude'" in ctx
    # ... and the env file carries only what no resolver/launcher reads as input.
    assert _exports(envf) == {"PMOVES_HARNESS": "claude-code"}


def test_session_start_appends_and_explicit_env_wins(fake, tmp_path):
    envf = tmp_path / "env"
    envf.write_text("export OTHER_HOOK=1\n", encoding="utf-8")
    fake["CLAUDE_ENV_FILE"] = str(envf)
    fake["PMOVES_HARNESS"] = "operator-choice"
    _helper(fake, "session-start", stdin="{}")
    exported = _exports(envf)
    assert exported["OTHER_HOOK"] == "1"          # appended, not truncated
    assert "PMOVES_HARNESS" not in exported        # explicit env not overridden


@pytest.mark.parametrize("case", ["resolved", "with-role", "operator-env-unset", "unresolved"])
def test_session_start_never_exports_the_operator_opt_ins(fake, tmp_path, case):
    """Review r2: PMOVES_AGENT_ID switches on persona's per-turn publish and
    AGENT_ID overrides the sign-trail signer. Both stay explicit operator acts,
    so the SessionStart env file must never contain either."""
    envf = tmp_path / "env"
    envf.touch()
    fake["CLAUDE_ENV_FILE"] = str(envf)
    stdin = "{}"
    if case == "with-role":
        stdin = '{"agent_type":"delivery-agent"}'
    if case == "unresolved":
        fake["FAKE_IDENTITY_JSON"] = json.dumps(UNRESOLVED)
    _helper(fake, "session-start", stdin=stdin)
    text = envf.read_text(encoding="utf-8")
    names = {line.split("=", 1)[0].split()[-1] for line in text.splitlines() if "=" in line}
    assert not names & {"PMOVES_AGENT_ID", "AGENT_ID"}, text
    # Final review P2: nothing any resolver or launcher reads as INPUT.
    assert not names & {"PMOVES_REGISTER_IDENTITY", "PM_IDENT_CIPHER_ID",
                        "PMOVES_NODE_IDENTITY", "PMOVES_CIPHER_AGENT_ID", "PMOVES_NODE_ID"}, text
    assert names <= {"PMOVES_HARNESS"}, text


@pytest.mark.parametrize("breakage", [
    {"FAKE_IDENTITY_JSON": json.dumps(UNRESOLVED)},
    {"FAKE_RC": "3"},
    {"FAKE_GARBAGE": "1"},
    {"PMOVES_HOOK_IDENTITY_RESOLVER": "/nonexistent/resolver.py"},
])
def test_session_start_unresolved_discloses_and_never_guesses(fake, tmp_path, breakage):
    envf = tmp_path / "env"
    envf.touch()
    fake["CLAUDE_ENV_FILE"] = str(envf)
    fake.update(breakage)
    ctx = _context(_helper(fake, "session-start", stdin="{}"), "SessionStart")
    assert "UNRESOLVED" in ctx
    assert "test-claude" not in ctx
    assert envf.read_text(encoding="utf-8") == ""   # nothing exported for a guess


@pytest.mark.parametrize("bad", ["claude-code\n", "claude-code\nexport EVIL=1", "Bad Name'$(x)"])
def test_env_values_use_fullmatch_and_say_what_was_withheld(bad, capsys):
    """Review P3: `^...$` with re.match accepts a trailing newline. The only
    export left is the constant PMOVES_HARNESS, so the guard is exercised on
    env_exports directly with a patched value."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("hook_identity_mod", HELPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.HARNESS = bad
    assert mod.env_exports(RESOLVED, environ={}) == {}
    assert "PMOVES_HARNESS not exported" in capsys.readouterr().err


def test_session_start_survives_bad_stdin(fake):
    ctx = _context(_helper(fake, "session-start", stdin="{{not json"), "SessionStart")
    assert "TEST-CLAUDE" in ctx


# ---------------------------------------------------------------- SubagentStart
def test_subagent_acts_for_parent_with_role_tag(fake, tmp_path):
    envf = tmp_path / "env"
    envf.touch()
    fake["CLAUDE_ENV_FILE"] = str(envf)   # must be ignored: SubagentStart has no env file
    stdin = json.dumps({"hook_event_name": "SubagentStart", "agent_id": "a1", "agent_type": "delivery-agent"})
    ctx = _context(_helper(fake, "subagent-start", stdin=stdin), "SubagentStart")
    assert "'delivery-agent' subagent acting FOR TEST-CLAUDE (Testnode)" in ctx
    assert "'TEST-CLAUDE (Testnode) / delivery-agent'" in ctx
    assert "agentId 'test-claude'" in ctx and "role:delivery-agent" in ctx
    assert "agentId 'delivery-agent'" not in ctx
    assert envf.read_text(encoding="utf-8") == ""


def test_subagent_unresolved_says_so(fake):
    fake["FAKE_RC"] = "1"
    ctx = _context(_helper(fake, "subagent-start", stdin='{"agent_type":"researcher"}'), "SubagentStart")
    assert "UNRESOLVED" in ctx and "test-claude" not in ctx


def test_subagent_role_is_validated_by_the_real_resolver(fake):
    """No fake here: the real node_identity.py refuses an odd agent_type."""
    fake.pop("PMOVES_HOOK_IDENTITY_RESOLVER")
    fake["PMOVES_NODE_ID"] = "pmoves-b850"
    ctx = _context(_helper(fake, "subagent-start", stdin='{"agent_type":"-x bad role"}'), "SubagentStart")
    assert "-x bad role" not in ctx.split("subagent acting FOR", 1)[1]
    assert "/ -x bad role" not in ctx


# ---------------------------------------------------------------- field mode
def test_field_mode_prints_one_value_or_empty(fake):
    assert _helper(fake, "field", "cipher_agent_id").stdout.strip() == "test-claude"
    fake["FAKE_RC"] = "1"
    assert _helper(fake, "field", "cipher_agent_id").stdout.strip() == ""


def test_field_mode_refuses_a_card_beside_ok_false(fake):
    fake["FAKE_IDENTITY_JSON"] = json.dumps(UNRESOLVED)
    assert json.loads(fake["FAKE_IDENTITY_JSON"])["cipher_agent_id"] == "test-claude"
    proc = _helper(fake, "field", "cipher_agent_id")
    assert proc.stdout.strip() == ""
    assert "identity unresolved" in proc.stderr


def test_field_mode_honours_the_operator_override_beside_ok_false(fake):
    """Review r2 P3-a: an explicit PMOVES_CIPHER_AGENT_ID is honoured by the
    record AND the consumers -- consistently, and said so on stderr."""
    fake["FAKE_IDENTITY_JSON"] = json.dumps(dict(UNRESOLVED, cipher_agent_id_source="override"))
    proc = _helper(fake, "field", "cipher_agent_id,register_form")
    assert proc.stdout.rstrip("\n").split("\t") == ["test-claude", ""]
    assert "honoured" in proc.stderr
    ctx = _context(_helper(fake, "session-start", stdin="{}"), "SessionStart")
    assert "UNRESOLVED" in ctx and "'test-claude'" in ctx and "PMOVES_CIPHER_AGENT_ID" in ctx


def test_field_mode_override_through_the_real_resolver(fake):
    fake.pop("PMOVES_HOOK_IDENTITY_RESOLVER")
    fake.update(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo",
                PMOVES_CIPHER_AGENT_ID="b850-claude")
    assert _helper(fake, "field", "cipher_agent_id").stdout.strip() == "b850-claude"


def test_field_mode_typo_identity_through_the_real_resolver(fake):
    """No fake: PMOVES_NODE_IDENTITY=claude_typo on a known node -> no card."""
    fake.pop("PMOVES_HOOK_IDENTITY_RESOLVER")
    fake.update(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo")
    proc = _helper(fake, "field", "cipher_agent_id")
    assert proc.stdout.strip() == ""
    assert "claude_typo" in proc.stderr


# ---------------------------------------------------------------- bash hooks
def _hook_tree(tmp_path: Path, hook: str) -> Path:
    root = tmp_path / "tree"
    (root / ".claude" / "hooks" / "identity").mkdir(parents=True)
    for name in (hook, "resolve-python.sh"):
        shutil.copy2(HOOKS / name, root / ".claude" / "hooks" / name)
    shutil.copy2(HELPER, root / ".claude" / "hooks" / "identity" / "hook_identity.py")
    (root / "pmoves" / "tools").mkdir(parents=True)
    return root


def _run_hook(root: Path, hook: str, env: dict, stdin: str) -> subprocess.CompletedProcess:
    # PATH without uv, so the hook takes its python fallback and runs the
    # copied helper with this interpreter (no network, no dependency install).
    path = os.pathsep.join([str(Path(sys.executable).parent), "/usr/bin", "/bin"])
    env = dict(env, PATH=path, PMOVES_PYTHON_CMD=sys.executable)
    return subprocess.run([resolve_bash(), str(root / ".claude" / "hooks" / hook)], input=stdin,
                          capture_output=True, text=True, env=env, timeout=60)


SIGN_STUB = r'''
import json, sys
out = sys.argv[1:]
open(__file__ + ".argv", "w").write(json.dumps(out))
print(json.dumps({"ok": True}))
'''


@pytest.mark.skipif(find_bash() is None, reason="bash required")
@pytest.mark.parametrize("explicit,stdin_extra,expect_agent,expect_role", [
    (None, {}, "test-claude", None),
    ("operator-choice", {}, "operator-choice", None),
    (None, {"agent_type": "delivery-agent"}, "test-claude", "delivery-agent"),
])
def test_sign_trail_signs_as_resolved_card_not_placeholder(fake, tmp_path, explicit, stdin_extra,
                                                          expect_agent, expect_role):
    root = _hook_tree(tmp_path, "post-tool-sign-trail.sh")
    stub = root / "pmoves" / "tools" / "sign_trail.py"
    stub.write_text(SIGN_STUB, encoding="utf-8")
    if explicit:
        fake["AGENT_ID"] = explicit
    stdin = json.dumps(dict({"tool_input": {"file_path": "/x/AGENT_TRAIL.md"}}, **stdin_extra))
    proc = _run_hook(root, "post-tool-sign-trail.sh", fake, stdin)
    assert proc.returncode == 0, proc.stderr
    argv = json.loads(Path(str(stub) + ".argv").read_text(encoding="utf-8"))
    agent = argv[argv.index("--agent-id") + 1]
    assert agent == expect_agent
    assert agent != "claude-opus"
    summary = argv[argv.index("--summary") + 1]
    assert (f"(role: {expect_role})" in summary) if expect_role else ("role:" not in summary)


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_sign_trail_typo_identity_signs_unresolved_through_the_real_resolver(fake, tmp_path):
    root = _hook_tree(tmp_path, "post-tool-sign-trail.sh")
    stub = root / "pmoves" / "tools" / "sign_trail.py"
    stub.write_text(SIGN_STUB, encoding="utf-8")
    fake["PMOVES_HOOK_IDENTITY_RESOLVER"] = str(REPO_ROOT / "pmoves" / "tools" / "node_identity.py")
    fake.update(PMOVES_NODE_ID="pmoves-b850", PMOVES_NODE_IDENTITY="claude_typo")
    proc = _run_hook(root, "post-tool-sign-trail.sh", fake,
                     json.dumps({"tool_input": {"file_path": "/x/AGENT_TRAIL.md"}}))
    assert proc.returncode == 0
    argv = json.loads(Path(str(stub) + ".argv").read_text(encoding="utf-8"))
    assert argv[argv.index("--agent-id") + 1] == "unresolved"


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_sign_trail_summary_uses_the_validated_role_not_raw_agent_type(fake, tmp_path):
    root = _hook_tree(tmp_path, "post-tool-sign-trail.sh")
    stub = root / "pmoves" / "tools" / "sign_trail.py"
    stub.write_text(SIGN_STUB, encoding="utf-8")
    fake["PMOVES_HOOK_IDENTITY_RESOLVER"] = str(REPO_ROOT / "pmoves" / "tools" / "node_identity.py")
    fake["PMOVES_NODE_ID"] = "pmoves-b850"
    stdin = json.dumps({"tool_input": {"file_path": "/x/AGENT_TRAIL.md"}, "agent_type": "x; bad role"})
    proc = _run_hook(root, "post-tool-sign-trail.sh", fake, stdin)
    assert proc.returncode == 0
    argv = json.loads(Path(str(stub) + ".argv").read_text(encoding="utf-8"))
    summary = argv[argv.index("--summary") + 1]
    assert "bad role" not in summary and "role:" not in summary
    assert argv[argv.index("--agent-id") + 1] == "b850-claude"


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_sign_trail_resolver_budget_fits_the_hook_timeout(fake, tmp_path):
    """Review P3: resolve (3s) + sign (6s) must fit the 10s PostToolUse timeout,
    and a resolver timeout is disclosed, then signs `unresolved`."""
    import time
    root = _hook_tree(tmp_path, "post-tool-sign-trail.sh")
    stub = root / "pmoves" / "tools" / "sign_trail.py"
    stub.write_text(SIGN_STUB, encoding="utf-8")
    fake["FAKE_SLEEP"] = "20"
    t0 = time.monotonic()
    proc = _run_hook(root, "post-tool-sign-trail.sh", fake,
                     json.dumps({"tool_input": {"file_path": "/x/AGENT_TRAIL.md"}}))
    elapsed = time.monotonic() - t0
    assert proc.returncode == 0
    assert elapsed < 4.5, f"resolve step took {elapsed:.1f}s; the hook has 10s for resolve + sign"
    argv = json.loads(Path(str(stub) + ".argv").read_text(encoding="utf-8"))
    assert argv[argv.index("--agent-id") + 1] == "unresolved"
    assert "timed out" in proc.stderr or "budget" in proc.stderr


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_sign_trail_unresolved_is_stated_not_guessed(fake, tmp_path):
    root = _hook_tree(tmp_path, "post-tool-sign-trail.sh")
    stub = root / "pmoves" / "tools" / "sign_trail.py"
    stub.write_text(SIGN_STUB, encoding="utf-8")
    fake["FAKE_RC"] = "1"
    proc = _run_hook(root, "post-tool-sign-trail.sh", fake,
                     json.dumps({"tool_input": {"file_path": "/x/AGENT_TRAIL.md"}}))
    assert proc.returncode == 0
    argv = json.loads(Path(str(stub) + ".argv").read_text(encoding="utf-8"))
    assert argv[argv.index("--agent-id") + 1] == "unresolved"
    assert "identity unresolved" in proc.stderr


PERSONA_STUB = r'''
import json, os, sys
open(os.environ["PERSONA_ARGV_OUT"], "w").write(json.dumps(sys.argv[1:]))
'''


def _persona_tree(tmp_path):
    root = _hook_tree(tmp_path, "persona-session-hook.sh")
    pkg = root / "pmoves" / "tools"
    (root / "pmoves" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "persona_consumption.py").write_text(PERSONA_STUB, encoding="utf-8")
    return root


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_persona_hook_is_opt_in_no_publish_without_explicit_agent_id(fake, tmp_path):
    """Review P1: Stop fires every TURN. Persona publishing is telemetry, outside
    the four overlay layers, so it stays OPT-IN: no PMOVES_AGENT_ID, no attempt --
    even when the resolver WOULD resolve an identity (the fake does)."""
    import time
    root = _persona_tree(tmp_path)
    out = tmp_path / "persona.argv"
    fake.update(PERSONA_ARGV_OUT=str(out), NATS_URL="nats://127.0.0.1:1")
    t0 = time.monotonic()
    proc = _run_hook(root, "persona-session-hook.sh", fake, '{"session_id":"s1"}')
    elapsed = time.monotonic() - t0
    assert proc.returncode == 0, proc.stderr
    assert not out.exists(), "publish attempted without an explicit PMOVES_AGENT_ID"
    assert "PMOVES_AGENT_ID unset" in proc.stderr
    assert elapsed < 3.0, f"opt-out path took {elapsed:.1f}s"


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_persona_hook_stays_opt_in_with_the_real_resolver(fake, tmp_path):
    """Review addendum 2: the REAL resolver resolves this node, and the hook
    still makes no publish attempt without an explicit PMOVES_AGENT_ID."""
    real = str(REPO_ROOT / "pmoves" / "tools" / "node_identity.py")
    fake["PMOVES_HOOK_IDENTITY_RESOLVER"] = real
    fake["PMOVES_NODE_ID"] = "pmoves-b850"
    pre = subprocess.run([sys.executable, real, "--format", "json"], capture_output=True,
                         text=True, env=fake, timeout=60)
    assert json.loads(pre.stdout)["cipher_agent_id"], "precondition: the resolver must resolve here"
    root = _persona_tree(tmp_path)
    out = tmp_path / "persona.argv"
    fake.update(PERSONA_ARGV_OUT=str(out), NATS_URL="nats://127.0.0.1:1")
    proc = _run_hook(root, "persona-session-hook.sh", fake, '{"session_id":"s1"}')
    assert proc.returncode == 0, proc.stderr
    assert not out.exists(), "publish attempted on a resolved identity without opt-in"


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_persona_hook_publishes_when_explicitly_opted_in(fake, tmp_path):
    root = _persona_tree(tmp_path)
    out = tmp_path / "persona.argv"
    fake.update(PERSONA_ARGV_OUT=str(out), NATS_URL="nats://127.0.0.1:1",
                PMOVES_AGENT_ID="explicit-agent")
    proc = _run_hook(root, "persona-session-hook.sh", fake, '{"session_id":"s1"}')
    assert proc.returncode == 0, proc.stderr
    argv = json.loads(out.read_text(encoding="utf-8"))
    assert argv[argv.index("--agent") + 1] == "explicit-agent"


# ---------------------------------------------------------------- registration
def test_settings_register_both_hooks_through_the_helper():
    settings = json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hooks = settings["hooks"]

    def commands(event):
        return [h["command"] for m in hooks.get(event, []) for h in m.get("hooks", [])]

    assert any("hook_identity.py\" session-start" in c for c in commands("SessionStart"))
    assert any("hook_identity.py\" subagent-start" in c for c in commands("SubagentStart"))
    compact = [m for m in hooks["SessionStart"]
               if any("session-start" in h["command"] for h in m["hooks"])]
    assert "compact" in compact[0]["matcher"]  # identity is re-injected after compaction


# ---------------------------------------------------------------- final review P2
# The reviewer's scenario: a Claude session's SessionStart hook writes its env
# file (REAL resolver, a resolved node), then the model's Bash runs another
# harness's identity resolution or the NATS inbox. Sourcing the env file must
# change NOTHING for them: this lane speaks only for its own bodies.

def _real_env_file(fake, tmp_path):
    fake.pop("PMOVES_HOOK_IDENTITY_RESOLVER")
    fake["PMOVES_NODE_ID"] = "pmoves-b850"
    envf = tmp_path / "claude_env"
    envf.touch()
    fake["CLAUDE_ENV_FILE"] = str(envf)
    ctx = _context(_helper(fake, "session-start", stdin="{}"), "SessionStart")
    assert "B850-CLAUDE" in ctx, "precondition: the real resolver resolved this session"
    fake.pop("CLAUDE_ENV_FILE")
    return envf


def _bash(env, script, *args):
    proc = subprocess.run([resolve_bash(), "-c", script, "probe", *args],
                          capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


@pytest.mark.skipif(find_bash() is None, reason="bash required")
@pytest.mark.parametrize("harness", ["crush", "kimi"])
def test_sourcing_the_env_file_does_not_change_another_harness_identity(fake, tmp_path, harness):
    envf = _real_env_file(fake, tmp_path)
    resolver = str(REPO_ROOT / "pmoves" / "tools" / "node_identity.py")
    cmd = '"$2" "$3" --harness "$4" --format shell'
    without = _bash(fake, cmd, "", sys.executable, resolver, harness)
    with_env = _bash(fake, '. "$1"; ' + cmd, str(envf), sys.executable, resolver, harness)
    assert with_env == without


@pytest.mark.skipif(find_bash() is None, reason="bash required")
def test_sourcing_the_env_file_does_not_change_the_inbox_identity(fake, tmp_path):
    envf = _real_env_file(fake, tmp_path)
    tools = str(REPO_ROOT / "pmoves" / "tools")
    fake["BOTZ_GATEWAY_URL"] = "http://127.0.0.1:9"
    probe = ('"$2" -c "import json,sys; sys.path.insert(0, sys.argv[1]); import nats_agent_inbox as n; '
             'print(json.dumps(list(n.resolve_agent_id())))" "$3"')
    without = _bash(fake, probe, "", sys.executable, tools)
    with_env = _bash(fake, '. "$1"; ' + probe, str(envf), sys.executable, tools)
    assert with_env == without
