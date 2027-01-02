"""cipher_token_provision: the token goes minter -> pipe -> env_local_key, unseen.

Every collaborator that could touch a real system is a FAKE that speaks the
real one's contract: the minter (``--emit fd --emit-fd N``), the revoker
(``--agent``/``--token-uuid``), the MCP probe (status code or None) and the
node's declared cipher agentIds. env_local_key is the REAL tool, aimed at
tmp_path files only (``--env-file`` here, ``ENV_LOCAL_KEY_AUDIT`` for its audit
log). Nothing here reaches Supabase, cipher, or the node's own overlay.

Every negative control fails on BEHAVIOUR -- a fake that records what it was
asked to do -- never on a symbol that does not exist yet.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "pmoves" / "scripts" / "cipher_token_provision.py"
FAKE = "cipher_" + "ab" * 16
FAKE_UUID = "abababab-abab-abab-abab-abababababab"
OLD = "cipher_" + "cd" * 16
OLD_UUID = "cdcdcdcd-cdcd-cdcd-cdcd-cdcdcdcdcdcd"
NODE = {"4090-claude": "claude-code", "coder_claw": "claude-code"}


def _load():
    spec = importlib.util.spec_from_file_location("cipher_token_provision", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


P = _load()


class FakeMinter:
    def __init__(self, token=FAKE, rc=0):
        self.token, self.rc, self.argv = token, rc, None

    def main(self):
        self.argv = list(sys.argv)
        fd = int(sys.argv[sys.argv.index("--emit-fd") + 1])
        if self.rc == 0:
            with os.fdopen(os.dup(fd), "w", closefd=True) as fh:
                fh.write(self.token)
        print("AGENT=x\nSCOPES=y\nTOKEN_WRITTEN_TO=fd:%d" % fd)
        return self.rc


class FakeRevoker:
    """Records every revoke. ``narrowed`` is the uuid or None for agent-wide."""

    def __init__(self, rc=0):
        self.rc, self.calls = rc, []

    def main(self):
        a = list(sys.argv)
        uuid_ = a[a.index("--token-uuid") + 1] if "--token-uuid" in a else None
        self.calls.append({"agent": a[a.index("--agent") + 1], "uuid": uuid_,
                           "rest_url": a[a.index("--rest-url") + 1] if "--rest-url" in a else None})
        return self.rc

    @property
    def uuids(self):
        return [c["uuid"] for c in self.calls]


class FakeProbe:
    """Control bearer (never minted) -> ``control``; minted bearer -> ``status``."""

    def __init__(self, status=200, control=401):
        self.status, self.control, self.calls = status, control, []

    def __call__(self, url, token):
        self.calls.append((url, token))
        return self.status if token in (FAKE, OLD) else self.control


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    # env_local_key's own default audit log is pmoves/data/audit/; never here.
    monkeypatch.setenv("ENV_LOCAL_KEY_AUDIT", str(tmp_path / "audit" / "env_local_edits.jsonl"))
    for var in ("PMOVES_CIPHER_AGENT_ID", P.AGENT_ENV, P.SCOPES_ENV, P.REST_URL_ENV, P.PROBE_URL_ENV):
        monkeypatch.delenv(var, raising=False)


def run(env, *extra, agent="4090-claude", **kw):
    kw.setdefault("minter", FakeMinter())
    kw.setdefault("revoker", FakeRevoker())
    kw.setdefault("probe", FakeProbe())
    kw.setdefault("node_agents", dict(NODE))
    rc = P.main(["--agent", agent, "--env-file", str(env), "--probe-url", "http://probe.test/mcp",
                 *extra], **kw)
    return rc, kw


def audit_rows(tmp_path):
    p = tmp_path / "audit" / "env_local_edits.jsonl"
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# ------------------------------------------------------------------ basics ---

def test_env_key_matches_the_launcher_spelling():
    assert P.env_key("4090-claude") == "CIPHER_TOKEN_4090_CLAUDE"
    assert P.env_key("knuckles-kimi") == "CIPHER_TOKEN_KNUCKLES_KIMI"


def test_provision_writes_only_its_key_and_never_prints_the_token(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_bytes(b"# operator file\r\nFOO=bar\r\nCIPHER_DB_SERVICE_KEY=${X}\r\n")
    rc, kw = run(env)
    assert rc == 0
    out = capsys.readouterr()
    for secret in (FAKE, FAKE_UUID, FAKE[7:]):
        assert secret not in out.out + out.err
    argv = kw["minter"].argv
    assert argv[argv.index("--emit") + 1] == "fd"
    # every other byte kept; env_local_key appends with \n (with-env.sh strips \r)
    assert env.read_bytes() == (b"# operator file\r\nFOO=bar\r\nCIPHER_DB_SERVICE_KEY=${X}\r\n"
                                + f"CIPHER_TOKEN_4090_CLAUDE={FAKE}\n".encode())
    assert "initialize -> 200" in out.out


def test_existing_key_is_refused_without_replace_and_minter_never_runs(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    rc, kw = run(env)
    assert rc == 2
    assert kw["minter"].argv is None  # no second live row was minted
    assert env.read_text(encoding="utf-8") == f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n"


@pytest.mark.parametrize("token,rc", [("", 1), ("not-a-token", 0), (FAKE, 1)])
def test_failed_or_malformed_mint_leaves_the_file_untouched(tmp_path, capsys, token, rc):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    assert run(env, minter=FakeMinter(token=token, rc=rc))[0] != 0
    assert env.read_text(encoding="utf-8") == "A=1\n"
    out = capsys.readouterr()
    assert "not-a-token" not in out.out + out.err


def test_registry_spelling_is_refused_before_minting(tmp_path):
    rc, kw = run(tmp_path / "e", agent="claude_4090")
    assert rc == 2 and kw["minter"].argv is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_new_file_is_created_0600(tmp_path):
    env = tmp_path / ".env.local"
    assert run(env)[0] == 0
    assert (env.stat().st_mode & 0o777) == 0o600


def test_every_active_card_is_accepted_including_underscore_ids(tmp_path):
    # Codex P2 on #3540: coder_claw is an ACTIVE card the old [a-z0-9-] regex refused.
    cards, err = P.active_cards()
    assert err is None and "coder_claw" in cards
    env = tmp_path / ".env.local"
    assert run(env, agent="coder_claw")[0] == 0
    assert f"CIPHER_TOKEN_CODER_CLAW={FAKE}" in env.read_text(encoding="utf-8")


def test_two_cards_sharing_one_env_key_are_refused(tmp_path):
    rc, kw = run(tmp_path / "e", agent="a-b", cards={"a-b", "a_b"},
                 node_agents={"a-b": "claude-code"})
    assert rc == 2 and kw["minter"].argv is None


# ----------------------------------------------------- P1-1: the REST URL ---

def _real_minter(monkeypatch, urlopen):
    m = P._load_minter()
    monkeypatch.setattr(m.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "svc-key-not-for-output")
    return m


def test_the_minter_is_pointed_at_the_host_rest_url_not_the_inherited_one(tmp_path, monkeypatch):
    # with-env.sh's value. A minter left to its own default would dial this.
    monkeypatch.setenv("SUPABASE_REST_URL", "http://supabase-kong:8000/rest/v1")
    dialled = []

    def refuse(req, *a, **kw):
        dialled.append(req.full_url)
        raise urllib.error.URLError(OSError(111, "Connection refused"))

    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    run(env, minter=_real_minter(monkeypatch, refuse))
    assert dialled == ["http://localhost:8000/rest/v1/cipher_agent_tokens"], dialled


def test_rest_url_override_reaches_the_minter_and_the_revoker(tmp_path, monkeypatch):
    dialled = []

    def refuse(req, *a, **kw):
        dialled.append(req.full_url)
        raise urllib.error.URLError(OSError(111, "Connection refused"))

    run(tmp_path / ".env.local", "--rest-url", "http://supabase.split.example:8000/rest/v1",
        minter=_real_minter(monkeypatch, refuse))
    assert dialled == ["http://supabase.split.example:8000/rest/v1/cipher_agent_tokens"]
    env = tmp_path / "b.env"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    rc, kw = run(env, "--replace", "--rest-url", "http://supabase.split.example:8000/rest/v1")
    assert rc == 0
    assert [c["rest_url"] for c in kw["revoker"].calls] == ["http://supabase.split.example:8000/rest/v1"]


def test_an_unreachable_rest_url_is_a_clean_exit_and_the_file_is_untouched(tmp_path, monkeypatch, capsys):
    def unresolvable(req, *a, **kw):
        raise urllib.error.URLError(OSError(-2, "Name or service not known"))

    env = tmp_path / ".env.local"
    env.write_bytes(b"A=1\n")
    rc, kw = run(env, minter=_real_minter(monkeypatch, unresolvable))
    assert rc != 0
    assert env.read_bytes() == b"A=1\n"
    assert kw["revoker"].calls == []  # nothing was minted, so nothing to retire
    out = capsys.readouterr()
    assert "Traceback" not in out.err
    assert "could not reach Supabase" in out.err
    assert "svc-key-not-for-output" not in out.out + out.err


# --------------------------------------------------------- P1-2: REPLACE ---

def test_replace_revokes_exactly_the_old_uuid_and_never_the_new_one(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_text(f"A=1\nCIPHER_TOKEN_4090_CLAUDE={OLD}\nB=2\n", encoding="utf-8")
    rc, kw = run(env, "--replace")
    assert rc == 0
    assert env.read_text(encoding="utf-8") == f"A=1\nCIPHER_TOKEN_4090_CLAUDE={FAKE}\nB=2\n"
    # exactly one revoke, narrowed to the OLD row; the agent-wide filter (uuid
    # None) would have taken the token just bound (#3540 review P1-2)
    assert kw["revoker"].uuids == [OLD_UUID]
    assert FAKE_UUID not in kw["revoker"].uuids and None not in kw["revoker"].uuids
    out = capsys.readouterr()
    assert "REPLACED" in out.out
    for secret in (OLD, OLD_UUID, OLD[7:], FAKE, FAKE_UUID):
        assert secret not in out.out + out.err


def test_replace_revokes_the_old_row_only_after_the_new_one_verified(tmp_path):
    order = []
    env = tmp_path / ".env.local"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")

    class Probe(FakeProbe):
        def __call__(self, url, token):
            order.append(("probe", token == FAKE))
            return super().__call__(url, token)

    class Rev(FakeRevoker):
        def main(self):
            order.append(("revoke", env.read_text(encoding="utf-8").strip().endswith(FAKE)))
            return super().main()

    assert run(env, "--replace", probe=Probe(), revoker=Rev())[0] == 0
    # control probe, then the NEW token's probe, then the revoke -- with the
    # new token already bound when the old row goes
    assert order == [("probe", False), ("probe", True), ("revoke", True)]


def test_replace_whose_new_token_fails_the_probe_keeps_the_old_one(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_text(f"A=1\nCIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    rc, kw = run(env, "--replace", probe=FakeProbe(status=401))
    assert rc == 1
    assert env.read_text(encoding="utf-8") == f"A=1\nCIPHER_TOKEN_4090_CLAUDE={OLD}\n"
    assert kw["revoker"].uuids == [FAKE_UUID]  # the new one, and only it
    assert "previous binding was restored" in capsys.readouterr().err


def test_replace_refuses_an_old_value_whose_row_cannot_be_identified(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("CIPHER_TOKEN_4090_CLAUDE=placeholder\n", encoding="utf-8")
    rc, kw = run(env, "--replace")
    assert rc == 1 and kw["minter"].argv is None and kw["revoker"].calls == []


def test_a_failed_old_revoke_is_reported_not_swallowed(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    rc, kw = run(env, "--replace", revoker=FakeRevoker(rc=1))
    assert rc == 1
    assert "stays VALID" in capsys.readouterr().err
    assert kw["revoker"].uuids == [OLD_UUID]


def test_revoke_minted_always_narrows(monkeypatch):
    rev = FakeRevoker()
    P.revoke_minted("4090-claude", FAKE, revoker=rev)
    assert rev.uuids == [FAKE_UUID]


# ------------------------------------------------- P2: the post-bind probe ---

def test_a_failed_probe_rolls_back_a_fresh_binding(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    rc, kw = run(env, probe=FakeProbe(status=401))
    assert rc == 1
    assert env.read_text(encoding="utf-8") == "A=1\n"
    assert kw["revoker"].uuids == [FAKE_UUID]
    out = capsys.readouterr()
    assert "initialize -> 401" in out.out
    assert FAKE not in out.out + out.err


def test_probe_that_stops_answering_after_bind_rolls_back_and_exits_3(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    rc, kw = run(env, probe=FakeProbe(status=None))
    assert rc == 3
    assert env.read_text(encoding="utf-8") == "A=1\n"
    assert kw["revoker"].uuids == [FAKE_UUID]


@pytest.mark.parametrize("control", [None, 200, 404])
def test_a_probe_that_cannot_discriminate_stops_before_minting(tmp_path, control):
    # None: cipher down. 200: fail-open, a never-minted bearer is accepted, so a
    # 200 for the real token would prove nothing. 404: not the MCP endpoint.
    env = tmp_path / ".env.local"
    rc, kw = run(env, probe=FakeProbe(control=control))
    assert rc == 3
    assert kw["minter"].argv is None and kw["revoker"].calls == []
    assert not env.exists()


def _serve(expect_bearer):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body["method"])
            ok = self.headers.get("Authorization") == f"Bearer {expect_bearer}"
            self.send_response(200 if ok else 401)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def test_probe_mcp_posts_initialize_and_returns_only_the_status():
    srv, seen = _serve(FAKE)
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
        assert P.probe_mcp(url, FAKE) == 200
        assert P.probe_mcp(url, OLD) == 401
        assert seen == ["initialize", "initialize"]
    finally:
        srv.shutdown()
    assert P.probe_mcp(url, FAKE, timeout=1) is None  # nothing listening now


def test_the_default_probe_url_is_the_launchers_local_cipher_entry():
    url, how = P.launcher_probe_url()
    assert url == "http://localhost:8105/mcp" and P.LAUNCHER_SERVER in how


# ------------------------------------------------- P2: this node's identity ---

def test_a_foreign_node_identity_is_refused_and_the_allowed_ids_named(tmp_path, capsys):
    rc, kw = run(tmp_path / ".env.local", agent="4090-claude",
                 node_agents={"b850-claude": "claude-code", "knuckles-kimi": "kimi"})
    assert rc == 1
    assert kw["minter"].argv is None and kw["probe"].calls == []
    err = capsys.readouterr().err
    assert "b850-claude" in err and "knuckles-kimi" in err


def test_an_unidentified_node_is_could_not_measure(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "node_cipher_agents", lambda: (None, "hostname 'x' is not declared"))
    minter = FakeMinter()
    rc = P.main(["--agent", "4090-claude", "--env-file", str(tmp_path / "e")],
                minter=minter, probe=FakeProbe(), revoker=FakeRevoker())
    assert rc == 3 and minter.argv is None


@pytest.mark.parametrize("node,want", [
    ("pmoves-b850-ai-top", {"b850-claude": "claude-code", "knuckles-crush": "crush", "knuckles-kimi": "kimi"}),
    ("PMOVES-Z890", {"z890-claude": "claude-code"}),
    ("pmoves-4090", {"4090-claude": "claude-code"}),
])
def test_node_agents_come_from_the_vocabulary(monkeypatch, node, want):
    monkeypatch.setenv("PMOVES_NODE_ID", node)
    agents, how = P.node_cipher_agents()
    assert agents == want, how


def test_the_node_gate_runs_on_the_real_resolver(tmp_path, monkeypatch):
    # no node_agents injected: the vocabulary decides
    monkeypatch.setenv("PMOVES_NODE_ID", "knuckles")
    minter = FakeMinter()
    rc = P.main(["--agent", "4090-claude", "--env-file", str(tmp_path / "e"),
                 "--probe-url", "http://probe.test/mcp"],
                minter=minter, probe=FakeProbe(), revoker=FakeRevoker())
    assert rc == 1 and minter.argv is None


@pytest.mark.parametrize("harness,override,warns", [
    ("claude-code", "", False), ("kimi", "", False),
    ("codex", "", True), ("codex", "x-codex", False), ("kilo", "", True),
    ("crush", "", True), ("hermes", "", True), ("agent-zero", "", True),
])
def test_reader_warning_per_harness(harness, override, warns):
    msg = P.reader_warning("x-codex", harness, env={"PMOVES_CIPHER_AGENT_ID": override})
    assert (msg is not None) == warns


def test_a_token_no_launcher_reads_is_warned_not_refused(tmp_path, capsys):
    env = tmp_path / ".env.local"
    rc, _ = run(env, agent="crush", cards={"crush"}, node_agents={"crush": "crush"})
    assert rc == 0
    assert "no launcher for harness 'crush'" in capsys.readouterr().err


# --------------------------------------- P2: the env_local_key write path ---

def test_a_symlinked_env_local_is_written_through(tmp_path):
    real = tmp_path / "store" / "env.local.real"
    real.parent.mkdir()
    real.write_text("A=1\n", encoding="utf-8")
    link = tmp_path / ".env.local"
    link.symlink_to(real)
    assert run(link)[0] == 0
    assert link.is_symlink(), "os.replace flattened the symlink"
    assert real.read_text(encoding="utf-8") == f"A=1\nCIPHER_TOKEN_4090_CLAUDE={FAKE}\n"


def test_the_bind_writes_an_audit_row_and_a_backup_without_the_value(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    assert run(env, "--replace")[0] == 0
    rows = audit_rows(tmp_path)
    assert [(r["key"], r["action"]) for r in rows] == [("CIPHER_TOKEN_4090_CLAUDE", "set")]
    blob = (tmp_path / "audit" / "env_local_edits.jsonl").read_text(encoding="utf-8")
    for secret in (FAKE, OLD, FAKE[7:], OLD[7:]):
        assert secret not in blob
    assert list(tmp_path.glob(".env.local.bak-*")), "no backup before the replace"


def test_a_rollback_is_audited_too(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    run(env, probe=FakeProbe(status=401))
    assert [r["action"] for r in audit_rows(tmp_path)] == ["set", "unset"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits")
def test_mode_is_preserved_on_an_existing_file(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    env.chmod(0o640)
    assert run(env)[0] == 0
    assert (env.stat().st_mode & 0o777) == 0o640


@pytest.mark.parametrize("brc,says", [(1, "was revoked"), (3, "was revoked")])
def test_a_failed_bind_revokes_exactly_the_token_just_minted(tmp_path, monkeypatch, capsys, brc, says):
    monkeypatch.setattr(P, "bind", lambda *a, **k: brc)
    env = tmp_path / ".env.local"
    rc, kw = run(env)
    assert rc == 1 and not env.exists()
    assert kw["revoker"].uuids == [FAKE_UUID]
    assert kw["revoker"].calls[0]["agent"] == "4090-claude"
    out = capsys.readouterr()
    assert says in out.err
    for secret in (FAKE, FAKE_UUID, FAKE[7:]):
        assert secret not in out.out + out.err


def test_a_failed_bind_whose_revoke_also_fails_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(P, "bind", lambda *a, **k: 1)
    rc, kw = run(tmp_path / ".env.local", revoker=FakeRevoker(rc=1))
    assert rc == 1 and "could NOT be revoked" in capsys.readouterr().err


def test_an_inert_export_form_is_refused_before_minting(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text(f"export CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    rc, kw = run(env, "--replace")
    assert rc == 1 and kw["minter"].argv is None


@pytest.mark.skipif(os.name == "nt", reason="fcntl")
def test_a_concurrent_run_is_blocked_by_the_lock(tmp_path, capsys):
    import fcntl
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    holder = os.open(tmp_path / ".env.local.provision.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)  # the "other run"
    try:
        rc, kw = run(env)
    finally:
        os.close(holder)
    assert rc == 1
    assert kw["minter"].argv is None
    assert env.read_text(encoding="utf-8") == "A=1\n"
    assert "holds" in capsys.readouterr().err
    assert run(env)[0] == 0  # and the lock is free again afterwards


@pytest.mark.skipif(os.name == "nt", reason="fcntl")
def test_the_lock_is_held_across_mint_and_bind(tmp_path):
    import fcntl
    env = tmp_path / ".env.local"
    held = []

    class Probing(FakeMinter):
        def main(self):
            fd = os.open(tmp_path / ".env.local.provision.lock", os.O_RDWR)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held.append(False)
            except OSError:
                held.append(True)
            finally:
                os.close(fd)
            return super().main()

    assert run(env, minter=Probing())[0] == 0
    assert held == [True]


# ------------------------------------------------ P3: AGENT shape, no shell ---

@pytest.mark.parametrize("agent", [
    "b850-claude';touch /tmp/pwn;'", "b850-claude$(id)", "b850-claude`id`",
    "b850 claude", "b850-claude\nX=1", "-rf", "",
])
def test_an_agent_with_shell_metacharacters_is_refused_before_anything_runs(
        tmp_path, monkeypatch, capsys, agent):
    def explode(*a, **k):  # pragma: no cover - must never run
        raise AssertionError("a gate ran on an unvalidated AGENT")

    monkeypatch.setattr(P, "active_cards", explode)
    monkeypatch.setattr(P, "node_cipher_agents", explode)
    monkeypatch.setenv(P.AGENT_ENV, agent)
    minter, probe = FakeMinter(), FakeProbe()
    with pytest.raises(SystemExit) if agent in ("", "-rf") else _nullcontext():
        rc = P.main(["--env-file", str(tmp_path / "e")] if agent != "-rf"
                    else ["--agent", "-rf", "--env-file", str(tmp_path / "e")],
                    minter=minter, probe=probe, revoker=FakeRevoker())
        assert rc == 2
    assert minter.argv is None and probe.calls == []
    err = capsys.readouterr().err
    if agent.strip():
        assert agent not in err  # never echoed back


class _nullcontext:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_agent_reaches_python_through_the_environment():
    monkey = {P.AGENT_ENV: "4090-claude"}
    old = {k: os.environ.get(k) for k in monkey}
    os.environ.update(monkey)
    try:
        minter = FakeMinter()
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            rc = P.main(["--env-file", str(Path(d) / ".env.local"),
                         "--audit-log", str(Path(d) / "audit.jsonl"),
                         "--probe-url", "http://probe.test/mcp"],
                        minter=minter, probe=FakeProbe(), revoker=FakeRevoker(),
                        node_agents=dict(NODE))
        assert rc == 0 and minter.argv[minter.argv.index("--agent") + 1] == "4090-claude"
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


# ----------------------------------------------------------- Make target ---

def _recipe():
    mk = (REPO_ROOT / "pmoves" / "Makefile").read_text(encoding="utf-8")
    start = mk.index("cipher-token-provision: export")
    return mk[start:mk.index("cipher-revoke-token:", start)]


def test_make_target_loads_only_the_service_key_and_calls_the_script():
    recipe = _recipe()
    assert "with-env.sh" in recipe and "scripts/cipher_token_provision.py" in recipe
    assert "--emit" not in recipe  # the script owns the emit mode, not the caller
    # with-env.sh runs in a SUBSHELL whose only output is the service key; the
    # python process is not started from a shell that sourced it (#3540 P1-1).
    assert not [ln for ln in recipe.splitlines()
                if "with-env.sh" in ln and "cipher_token_provision.py" in ln]
    assert 'SUPABASE_SERVICE_KEY="$$svc"' in recipe
    assert "$(PYTHON_YAML) scripts/cipher_token_provision.py" in recipe


def test_make_recipe_never_contains_the_agent_text():
    recipe = _recipe()
    body = [ln for ln in recipe.splitlines() if ln.startswith("\t")]
    for ln in body:
        for var in ("$(AGENT)", "$(SCOPES)", "$(REST_URL)", "$(PROBE_URL)"):
            assert var not in ln, ln
    assert "export CIPHER_PROVISION_AGENT = $(value AGENT)" in recipe


@pytest.mark.skipif(sys.platform == "win32", reason="GNU make + bash")
def test_make_dry_run_shows_no_agent_text(tmp_path, stub_docker_path):
    # -n: nothing in the recipe runs. The recipe has no $(MAKE) line, and the
    # stub env keeps any docker call a recorder (tests/_destructive_docker_guard).
    hostile = "b850-claude';touch " + str(tmp_path / "pwned") + ";'"
    proc = subprocess.run(["make", "-n", "-s", "-C", str(REPO_ROOT / "pmoves"),
                           "cipher-token-provision", f"AGENT={hostile}"],
                          capture_output=True, text=True, timeout=60, env=stub_docker_path)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert hostile not in proc.stdout and "touch" not in proc.stdout
    assert not (tmp_path / "pwned").exists()


# ------------- rollback restores the binding whatever revocation does --------
# Codex P2 on #3576 (thread at :482): rollback revoked FIRST, and the real
# revoker had no timeout and no handler on the response read, so a Supabase
# that stopped answering aborted (or hung) the rollback with the REJECTED
# bearer still bound. These run the REAL revoker with its network faked.

class _ReadTimesOut:
    def read(self):
        raise TimeoutError("The read operation timed out")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _real_revoker(monkeypatch):
    rev = P._load(P.REVOKER, "_pmoves_revoke_cipher_token_under_test")
    monkeypatch.setattr(rev.urllib.request, "urlopen", lambda req, *a, **k: _ReadTimesOut())
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "svc-key-not-for-output")
    return rev


@pytest.mark.parametrize("existing", [True, False])
def test_a_revoker_response_timeout_still_restores_the_previous_binding(
        tmp_path, monkeypatch, capsys, existing):
    env = tmp_path / ".env.local"
    before = f"A=1\nCIPHER_TOKEN_4090_CLAUDE={OLD}\n" if existing else "A=1\n"
    env.write_text(before, encoding="utf-8")
    try:
        rc, _ = run(env, *(["--replace"] if existing else []),
                    revoker=_real_revoker(monkeypatch), probe=FakeProbe(status=401))
    except BaseException as exc:  # the defect: rollback aborted mid-way
        rc = f"raised {type(exc).__name__}"
    assert env.read_text(encoding="utf-8") == before, "the rejected bearer is still bound"
    assert rc == 3, rc
    out = capsys.readouterr()
    for secret in (FAKE, FAKE_UUID, FAKE[7:], OLD, OLD_UUID, "svc-key-not-for-output"):
        assert secret not in out.out + out.err
    # existence stated, value withheld, and an operator road that is real
    assert "could NOT be revoked" in out.err and "still live" in out.err
    assert ".bak-" in out.err and "cipher-revoke-token AGENT=4090-claude TOKEN_UUID=" in out.err


def test_a_revoker_that_raises_does_not_stop_the_restore(tmp_path, capsys):
    class Boom(FakeRevoker):
        def main(self):
            super().main()
            raise RuntimeError("revoker exploded")

    env = tmp_path / ".env.local"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    rc, kw = run(env, "--replace", revoker=Boom(), probe=FakeProbe(status=401))
    assert env.read_text(encoding="utf-8") == f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n"
    assert rc == 3 and kw["revoker"].uuids == [FAKE_UUID]


def test_restore_happens_before_the_revoke(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text(f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n", encoding="utf-8")
    seen = []

    class Rev(FakeRevoker):
        def main(self):
            seen.append(env.read_text(encoding="utf-8"))
            return super().main()

    run(env, "--replace", revoker=Rev(), probe=FakeProbe(status=401))
    assert seen == [f"CIPHER_TOKEN_4090_CLAUDE={OLD}\n"]
