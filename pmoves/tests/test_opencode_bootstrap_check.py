"""Tests for pmoves.tools.opencode_bootstrap_check.

Every test runs off the network: ``cipher_preflight._urlopen`` is the one seam
both the shared probe and the tool's own GETs go through, so patching it takes
the whole tool offline. ``HOME`` is redirected so the global skill roots are
hermetic. A canary token rides the session environment and the token store in
every scenario, and ``test_output_is_names_only`` fails if any of it reaches a
line or the JSON payload.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
from pathlib import Path

import pytest

from pmoves.tools import opencode_bootstrap_check as obc
from pmoves.tools.bash_resolver import resolve_bash

CANARY_TOKEN = "cipher_0123456789abcdef0123456789abcdef"
CANARY_A0 = "t-canary-a0-token"
CANARY_NATS = "nats://canary-user:canary-pass@example.invalid:4222"

AGENT = "spark-opencode"
STORE_KEY = "CIPHER_TOKEN_SPARK_OPENCODE"


class _Response:
    """The slice of a urllib response the tool reads: status, a bounded body, a context."""

    def __init__(self, status: int, body: bytes = b"") -> None:
        self.status = status
        self._body = body

    def read(self, n: int = -1) -> bytes:
        """Return at most *n* bytes, like a socket-backed response."""
        return self._body if n is None or n < 0 else self._body[:n]

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeNet:
    """A route table for ``cipher_preflight._urlopen`` that records every request."""

    def __init__(self, routes: dict[str, object] | None = None) -> None:
        self.routes = routes or {}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, request, timeout=None):
        """Answer from the route table; an unknown URL is a refused connection."""
        method, url = request.get_method(), request.full_url
        self.calls.append((method, url))
        if url not in self.routes:
            raise urllib.error.URLError("connection refused (fake)")
        answer = self.routes[url]
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        if status >= 400:
            raise urllib.error.HTTPError(url, status, "fake", {}, None)
        return _Response(status, body)

    def urls(self) -> list[str]:
        """Every URL asked for, in order."""
        return [url for _, url in self.calls]


GREEN_ROUTES = {
    "http://localhost:8105/mcp": (200, b""),
    f"http://localhost:8081/mcp/t-{CANARY_A0}/http": (200, b""),
    "http://localhost:8091/api/health": (200, b'{"status":"ok","adapter":"web"}'),
    "http://localhost:3030/health": (200, b'{"gateway":"ok"}'),
    "http://localhost:3030/openai/v1/chat/completions": (405, b""),
    "http://localhost:3030/openai/v1/models": (404, b""),
    "http://localhost:3030/v1/models": (404, b""),
    "http://localhost:11434/api/tags": (
        200,
        json.dumps({"models": [{"name": "nemotron-3-super:120b"}, {"name": "qwen3:8b"}]}).encode(),
    ),
}

GREEN_ENV = {
    "CIPHER_API_TOKEN": CANARY_TOKEN,
    "AGENT_ZERO_MCP_TOKEN": CANARY_A0,
    "NATS_URL": CANARY_NATS,
}

IDENTITY = {
    "ok": True,
    "node": "spark",
    "identity": "opencode_spark",
    "identity_name": "PMOVES-SPARK-OPENCODE",
    "register_form": "PMOVES-SPARK-OPENCODE",
    "cipher_agent_id": AGENT,
    "why": {"identity": "node spark via hostname", "cipher_agent_id": "declared"},
}

GREEN_CONFIG = """{
  "$schema": "https://opencode.ai/config.json",
  // a comment, because the file is JSONC
  "model": "ollama/nemotron-3-super:120b",
  "providers": {
    "tensorzero": {
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": { "baseURL": "http://localhost:3030/openai/v1", },
    },
  },
  "mcp": {
    "servers": {
      "pmoves-cipher-local": {
        "type": "remote", "url": "http://localhost:8105/mcp", "oauth": false,
        "headers": { "Authorization": "Bearer {env:CIPHER_API_TOKEN}" },
      },
      "agent-zero": { "type": "remote", "url": "http://localhost:8081/mcp/t-{env:AGENT_ZERO_MCP_TOKEN}/http" },
      "pmoves-nats-fleet": { "type": "local", "command": ["uv", "--directory", "./pmoves-nats-mcp", "run", "python", "-m", "nats_mcp.server"], "environment": { "NATS_URL": "{env:NATS_URL}" } },
      "pmoves-hirag-mcp": { "type": "local", "command": ["uv", "--directory", "./pmoves-hirag-mcp", "run", "python", "-m", "hirag_mcp.server"] },
      "pmoves-supabase": { "type": "local", "command": ["npx", "-y", "@supabase/mcp-server-postgrest@0.1.1", "--apiKey", "{env:SUPABASE_SERVICE_ROLE_KEY}"] },
    },
  },
}
"""


def _write(path: Path, text: str = "") -> None:
    """Write a file, creating parents."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """A hermetic repo root in which every required item is green."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    root = tmp_path / "repo"
    _write(root / ".opencode" / "opencode.jsonc", GREEN_CONFIG)
    for name in ("pmoves-nats-mcp", "pmoves-hirag-mcp"):
        (root / name).mkdir()
    _write(root / ".claude" / "skills" / "known-roads" / "SKILL.md", "---\nname: known-roads\n---\n")
    _write(
        root / "pmoves" / "configs" / "model-suits" / "nemotron-3-super.yaml",
        "name: nemotron-3-super\nmodel_config:\n  model_name: nemotron-3-super:120b\nserving:\n  placement: offline\n",
    )
    net = FakeNet(dict(GREEN_ROUTES))
    monkeypatch.setattr(obc.cipher_preflight, "_urlopen", net)
    # the tool imports the resolver by its bare module name (the tools-dir
    # convention); patch THAT object, or a node whose real identity resolves
    # would pass these tests with the patch doing nothing
    monkeypatch.setattr(obc.node_identity, "identity_record", lambda harness, role=None: dict(IDENTITY))
    monkeypatch.setattr(obc, "_cli_version", lambda check_cmd, binary="": "opencode v2.6.5")
    bins = {"opencode": "/usr/bin/opencode", "uv": "/usr/bin/uv", "npx": "/usr/bin/npx"}
    monkeypatch.setattr(obc.shutil, "which", lambda name: bins.get(name))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("the check must not spawn processes"))

    def run(**overrides):
        """Run against the hermetic root with the green environment by default."""
        environ = dict(GREEN_ENV)
        environ.update(overrides.pop("env", {}))
        for key in overrides.pop("unset", ()):
            environ.pop(key, None)
        return obc.run(root=root, environ=environ, **overrides), net

    return {"root": root, "run": run, "net": net}


def _by_item(report: obc.Report) -> dict[str, obc.Line]:
    """Lines keyed by item name."""
    return {line.item: line for line in report.lines}


# --- V2 config --------------------------------------------------------------


def test_jsonc_loads_comments_trailing_commas_and_strings() -> None:
    """JSONC parses; a string that LOOKS like a comment or a trailing comma survives."""
    text = '''
{
  "url": "http://example.invalid/a", // trailing comment
  "weird": "not // a comment, } nor /* this */",
  "esc": "a \\" quoted // x",
  "list": [1, 2, /* inline */ 3,],
  "nested": {"a": "b",},
}'''
    assert obc.jsonc_loads(text) == {
        "url": "http://example.invalid/a",
        "weird": "not // a comment, } nor /* this */",
        "esc": 'a " quoted // x',
        "list": [1, 2, 3],
        "nested": {"a": "b"},
    }
    plain = '{"a": [1, 2], "b": "x, }"}'
    assert obc.jsonc_loads(plain) == json.loads(plain)


def test_load_v2_config_reports_why_without_raising(tmp_path: Path) -> None:
    """A missing file and a broken file each come back as a reason, never an exception."""
    config, why = obc.load_v2_config(tmp_path / "absent.jsonc")
    assert config is None and "unreadable" in why
    bad = tmp_path / "bad.jsonc"
    bad.write_text('{"a": ', encoding="utf-8")
    config, why = obc.load_v2_config(bad)
    assert config is None and "unparseable" in why
    arr = tmp_path / "arr.json"
    arr.write_text("[]", encoding="utf-8")
    config, why = obc.load_v2_config(arr)
    assert config is None and "not an object" in why


def test_to_dollar_and_classify_v2_name_the_refs(world) -> None:
    """``{env:X}`` refs classify through the shared expander: names, never values."""
    entry = {
        "type": "remote",
        "url": "http://{env:TS_Z890}:8105/mcp",
        "headers": {"Authorization": "Bearer {env:CIPHER_API_TOKEN}"},
    }
    assert obc.to_dollar(entry["url"]) == "http://${TS_Z890}:8105/mcp"
    # V2 substitutes "" for an unset variable, so a set-but-empty value and an
    # absent one are the same condition to the session: both are named unset.
    unset, empty = obc.classify_v2(entry, {"CIPHER_API_TOKEN": ""})
    assert unset == ["CIPHER_API_TOKEN", "TS_Z890"] and empty == []
    unset, empty = obc.classify_v2(entry, {"CIPHER_API_TOKEN": "x", "TS_Z890": "h"})
    assert unset == [] and empty == []
    local = {"type": "local", "command": ["npx", "--apiKey", "{env:SUPABASE_SERVICE_ROLE_KEY}"], "environment": {"A": "{env:A}"}}
    assert obc.classify_v2(local, {}) == (["A", "SUPABASE_SERVICE_ROLE_KEY"], [])


# --- network ----------------------------------------------------------------


def test_remote_probe_is_a_get_that_reads_only_the_status_line(world) -> None:
    """The shared probe runs in its GET shape; 401 is an answer; an unresolved url sends nothing."""
    report, net = world["run"]()
    line = _by_item(report)["mcp.pmoves-cipher-local"]
    assert line.status == "ok" and "unauthorized" not in line.detail
    assert ("GET", "http://localhost:8105/mcp") in net.calls
    assert not any(m != "GET" for m, _ in net.calls), "a read-only check sends no POST"

    asked = len(net.calls)
    report, _ = world["run"](unset=["AGENT_ZERO_MCP_TOKEN"])
    line = _by_item(report)["mcp.agent-zero"]
    assert line.status == "FAIL" and "missing AGENT_ZERO_MCP_TOKEN" in line.detail
    # nothing was asked for the agent-zero entry: an unresolved url is not a request
    assert not any("/mcp/t-" in url for _, url in net.calls[asked:])

    net.routes["http://localhost:8105/mcp"] = urllib.error.URLError("down")
    report, _ = world["run"]()
    assert _by_item(report)["mcp.pmoves-cipher-local"].status == "FAIL"


def test_a_401_is_reachable_but_unauthenticated(world) -> None:
    """Cipher up and enforcing with no bearer: reachable, and the missing NAME is on the line."""
    world["net"].routes["http://localhost:8105/mcp"] = (401, b"")
    report, _ = world["run"](unset=["CIPHER_API_TOKEN"])
    line = _by_item(report)["mcp.pmoves-cipher-local"]
    assert line.status == "ok" and "HTTP 401" in line.detail and "unset: CIPHER_API_TOKEN" in line.detail


def test_a_401_with_presented_bearer_fails_required(world) -> None:
    """Review finding (PR #3646): a PRESENTED bearer refused by the server must FAIL a required MCP check.

    The probe proves routing, never credentials: 401 with no bearer sent stays
    ok-with-note (the unset env is diagnosed in refs), but 401 after a bearer was
    presented means the credential is wrong -- the server cannot serve the session.
    """
    world["net"].routes["http://localhost:8105/mcp"] = (401, b"")
    report, _ = world["run"]()  # CIPHER_API_TOKEN set by the fixture => bearer presented
    line = _by_item(report)["mcp.pmoves-cipher-local"]
    assert line.status == "FAIL" and "bearer refused" in line.detail and "HTTP 401" in line.detail


def test_local_entries_are_checked_without_being_started(world) -> None:
    """Launchability is PATH + cwd + ./paths + not disabled; nothing is spawned (the fixture fails on spawn)."""
    report, _ = world["run"]()
    lines = _by_item(report)
    assert lines["mcp.pmoves-nats-fleet"].status == "ok"
    assert lines["mcp.pmoves-hirag-mcp"].status == "ok"
    assert lines["mcp.pmoves-supabase"].status == "ok"  # advisory, unset env named
    assert "unset: SUPABASE_SERVICE_ROLE_KEY" in lines["mcp.pmoves-supabase"].detail

    entry = {"type": "local", "command": ["uv", "--directory", "./pmoves-nats-mcp", "run"]}
    assert obc.launchable_local(entry, world["root"])["launchable"] is True
    assert obc.launchable_local({**entry, "cwd": "./nowhere"}, world["root"])["launchable"] is False
    assert obc.launchable_local({**entry, "command": ["nope", "./pmoves-nats-mcp"]}, world["root"])["launchable"] is False
    assert obc.launchable_local({**entry, "command": ["uv", "--directory", "./pmoves-gone"]}, world["root"])["missing_paths"] == ["./pmoves-gone"]
    assert obc.launchable_local({**entry, "disabled": True}, world["root"])["launchable"] is False


# --- cipher token -----------------------------------------------------------


def _store(root: Path, text: str) -> Path:
    """Write the per-agent token store under the hermetic repo root."""
    path = root / "pmoves" / ".env.local"
    _write(path, text)
    return path


def test_cipher_token_store_key_name_mirrors_the_launcher(world) -> None:
    """The key the launcher binds from: the id uppercased with '-' -> '_'."""
    assert obc.store_key_for("spark-opencode") == STORE_KEY == "CIPHER_TOKEN_SPARK_OPENCODE"
    assert obc.store_key_for("b850.claude+*x") == "CIPHER_TOKEN_B850.CLAUDE+*X"


def test_cipher_token_presence_forms(world) -> None:
    """Per-agent env form wins; the bootstrap form is not the agent's; the store binds only well-formed values."""
    root = world["root"]
    env_file = root / "pmoves" / ".env.local"

    got = obc.cipher_token_presence(AGENT, {"CIPHER_API_TOKEN": CANARY_TOKEN}, env_file)
    assert got["present"] and got["source"].startswith("session env") and got["env_form"] == "per-agent"

    got = obc.cipher_token_presence(AGENT, {"CIPHER_API_TOKEN": "node-bootstrap-bearer"}, env_file)
    assert not got["present"] and got["env_form"] == "bootstrap"

    got = obc.cipher_token_presence(AGENT, {}, env_file)
    assert not got["present"] and got["store_shape"] == "absent" and got["key_name"] == STORE_KEY

    _store(root, f"OTHER=x\n{STORE_KEY}={CANARY_TOKEN} # minted\n")
    got = obc.cipher_token_presence(AGENT, {}, env_file)
    assert got["present"] and got["source"].startswith("store") and got["store_shape"] == "well_formed"

    _store(root, f'{STORE_KEY}="{CANARY_TOKEN}"\n')
    assert obc.cipher_token_presence(AGENT, {}, env_file)["present"] is True

    for bad in (f"{STORE_KEY}=cipher_abc def\n", f"{STORE_KEY}=\n", f"{STORE_KEY}=notcipher_abc\n"):
        _store(root, bad)
        got = obc.cipher_token_presence(AGENT, {}, env_file)
        assert not got["present"], bad
        assert got["store_shape"] in ("malformed", "not_prefixed")


def test_cipher_token_store_match_is_an_exact_key_not_a_pattern(world) -> None:
    """A key that is a PREFIX of another line's name is not that key; the first exact line wins."""
    env_file = _store(world["root"], f"{STORE_KEY}_EXTRA=cipher_aaaaaaaaaaaa\nX{STORE_KEY}=cipher_bbbbbbbbbbbb\n")
    assert obc.read_store_key(env_file, STORE_KEY) == (False, "absent")
    _store(world["root"], f"{STORE_KEY}=cipher_cccccccccccc\n{STORE_KEY}=cipher_dddddddddddd\n")
    assert obc.read_store_key(env_file, STORE_KEY) == (True, "well_formed")


def test_cipher_token_presence_agrees_with_the_bash_fragment(tmp_path: Path) -> None:
    """The Python verdict equals what ``pm_cipher_token_bind`` would bind, case by case.

    The launcher reads the store through that fragment, so a check that read it
    differently would report a token the launch cannot use.
    """
    fragment = Path(__file__).resolve().parents[2] / "pmoves" / "scripts" / "pm-cipher-token-bind.sh"
    if not fragment.is_file():
        pytest.skip("pm-cipher-token-bind.sh not present")
    cases = {
        f"{STORE_KEY}={CANARY_TOKEN}\n": True,
        f"{STORE_KEY}={CANARY_TOKEN}   # minted 2026-12\n": True,
        f'{STORE_KEY}="{CANARY_TOKEN}"\n': True,
        f"{STORE_KEY}='{CANARY_TOKEN}'\n": True,
        f"{STORE_KEY}=cipher_abc def\n": False,
        f"{STORE_KEY}=cipher_\n": False,
        f"{STORE_KEY}=bootstrap-style\n": False,
        "UNRELATED=cipher_aaaaaaaaaaaa\n": False,
        "": False,
    }
    root = tmp_path / "fragment-root"
    (root / "pmoves").mkdir(parents=True)
    env_file = root / "pmoves" / ".env.local"
    script = (
        '. "$1"; pm_cipher_token_bind "$2" "$3" >/dev/null 2>&1; '
        'printf "%s\\n" "$PM_CARRY_BIND_OK"'
    )
    for text, expected in cases.items():
        _write(env_file, text)
        out = subprocess.run(
            [resolve_bash(), "-c", script, "sh", str(fragment), str(root), AGENT],
            capture_output=True, text=True, timeout=20, check=False,
            # A token already in THIS process's env would make the fragment
            # report "already per-agent" for every case; give it only a PATH.
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        assert out.stdout.strip() == ("1" if expected else "0"), (text, out.stdout, out.stderr)
        assert obc.cipher_token_presence(AGENT, {}, env_file)["present"] is expected, text


# --- the run ----------------------------------------------------------------


def test_green_world_exits_zero(world, capsys: pytest.MonkeyPatch) -> None:
    """Every required item green -> 0, and the facts name the suit and the model."""
    report, _ = world["run"]()
    lines = _by_item(report)
    for item in ("binary", "identity", "cipher_token", "mcp.config", "mcp.pmoves-cipher-local", "mcp.agent-zero",
                 "mcp.pmoves-nats-fleet", "mcp.pmoves-hirag-mcp", "archon-rest", "provider.model", "provider.default",
                 "tensorzero.gateway", "tensorzero.openai_route", "suit.bound", "suit.tags", "skills"):
        assert lines[item].status == "ok", (item, lines[item].detail)
    assert report.exit_code() == 0
    assert report.facts["suit"] == {"name": "nemotron-3-super", "tag": "nemotron-3-super:120b", "via": "ollama", "placement": "offline"}
    assert lines["suit.fit"].status == "skip" and lines["suit.fit"].required is False  # unmeasured is not a pass
    assert lines["suit.size"].status == "skip" and lines["suit.size"].required is False  # the fake tags carry no size
    assert report.facts["model"] == {"provider": "ollama", "model": "nemotron-3-super:120b"}
    obc._print(report)
    assert "exit 0" in capsys.readouterr().out


def test_output_is_names_only(world, capsys: pytest.MonkeyPatch) -> None:
    """No canary VALUE reaches a line, the JSON payload or stdout; the NAMES of what is missing do."""
    report, _ = world["run"](unset=["AGENT_ZERO_MCP_TOKEN", "NATS_URL"])
    text = json.dumps([line.as_dict() for line in report.lines]) + json.dumps(report.facts, default=str)
    obc._print(report)
    text += capsys.readouterr().out
    for value in (CANARY_TOKEN, CANARY_A0, CANARY_NATS, "canary-user", "canary-pass"):
        assert value not in text, value
    assert "AGENT_ZERO_MCP_TOKEN" in text and "NATS_URL" in text
    # the expanded agent-zero URL carries the token in its path: the literal is shown, not that
    assert "{env:AGENT_ZERO_MCP_TOKEN}" in text


def test_required_red_gives_one_advisory_red_does_not(world) -> None:
    """The exit code follows the required set only."""
    report, _ = world["run"](unset=["CIPHER_API_TOKEN"])
    lines = _by_item(report)
    assert lines["cipher_token"].status == "FAIL" and lines["cipher_token"].required
    assert lines["mcp.pmoves-cipher-local"].status == "ok"  # 200 with no bearer in the fake
    assert report.exit_code() == 1

    assert _by_item(world["run"]()[0])["tensorzero.v1_prefix"].status == "FAIL"
    assert _by_item(world["run"]()[0])["tensorzero.model_list"].status == "FAIL"
    assert world["run"]()[0].exit_code() == 0  # both are advisory


def test_no_probe_marks_required_items_unmeasured(world) -> None:
    """``--no-probe`` makes no network call and exits 3, never 0."""
    report, net = world["run"](probe_enabled=False)
    assert net.calls == []
    lines = _by_item(report)
    assert lines["mcp.pmoves-cipher-local"].status == "skip"
    assert lines["tensorzero.gateway"].status == "skip"
    assert report.exit_code() == 3


def test_a_required_server_missing_from_the_config_is_red(world) -> None:
    """Each dependency must be NAMED by the V2 config."""
    config = world["root"] / ".opencode" / "opencode.jsonc"
    data = obc.jsonc_loads(config.read_text(encoding="utf-8"))
    del data["mcp"]["servers"]["pmoves-hirag-mcp"]
    config.write_text(json.dumps(data), encoding="utf-8")
    report, _ = world["run"]()
    assert _by_item(report)["mcp.pmoves-hirag-mcp"].status == "FAIL"
    assert report.exit_code() == 1


def test_disabled_required_entry_is_red_and_advisory_disabled_is_fine(world) -> None:
    """``disabled`` is honoured: red for a dependency, fine for anything else."""
    config = world["root"] / ".opencode" / "opencode.jsonc"
    data = obc.jsonc_loads(config.read_text(encoding="utf-8"))
    data["mcp"]["servers"]["pmoves-supabase"]["disabled"] = True
    config.write_text(json.dumps(data), encoding="utf-8")
    report, _ = world["run"]()
    lines = _by_item(report)
    assert lines["mcp.pmoves-supabase"].status == "ok" and "disabled" in lines["mcp.pmoves-supabase"].detail
    data["mcp"]["servers"]["agent-zero"]["disabled"] = True
    config.write_text(json.dumps(data), encoding="utf-8")
    assert _by_item(world["run"]()[0])["mcp.agent-zero"].status == "FAIL"


def test_unreadable_config_marks_dependent_items_not_measurable(world) -> None:
    """With no V2 config the config-derived items are red and name the remedy; the rest still measure."""
    (world["root"] / ".opencode" / "opencode.jsonc").unlink()
    report, _ = world["run"]()
    lines = _by_item(report)
    assert "generate it" in lines["mcp.config"].detail
    for item in ("mcp.pmoves-cipher-local", "mcp.pmoves-nats-fleet", "mcp.agent-zero", "mcp.pmoves-hirag-mcp", "suit.bound", "provider.model"):
        assert lines[item].status == "FAIL", item
    assert lines["identity"].status == "ok" and lines["archon-rest"].status == "ok"
    assert report.exit_code() == 1


def test_identity_and_cipher_id_come_from_the_one_resolver(world, monkeypatch: pytest.MonkeyPatch) -> None:
    """An unresolved identity is red with the resolver's reason; a missing cipher id is named, not guessed."""
    broken = dict(IDENTITY, ok=False, identity=None, cipher_agent_id=None)
    broken["why"] = {"identity": "no identity is declared for harness 'opencode'", "cipher_agent_id": "no cipher agentId: the node itself is unidentified"}
    monkeypatch.setattr(obc.node_identity, "identity_record", lambda harness, role=None: broken)
    report, _ = world["run"]()
    lines = _by_item(report)
    assert lines["identity"].status == "FAIL" and "no identity is declared" in lines["identity"].detail
    assert lines["identity.cipher-id"].required is False
    assert lines["cipher_token"].status == "FAIL" and "no cipher agentId" in lines["cipher_token"].detail


def test_a_v1_binary_is_red_and_a_v1_config_is_flagged(world, monkeypatch: pytest.MonkeyPatch) -> None:
    """V1 cannot read the V2 config; a leftover V1 file is said, as an advisory."""
    monkeypatch.setattr(obc, "_cli_version", lambda check_cmd, binary="": "opencode 1.18.31")
    report, _ = world["run"]()
    assert _by_item(report)["binary"].status == "FAIL"
    _write(world["root"] / ".opencode" / "config.json", "{}")
    report, _ = world["run"]()
    lines = _by_item(report)
    assert lines["binary.v1-config"].status == "FAIL" and lines["binary.v1-config"].required is False


def test_archon_needs_json_ok_not_a_bare_200(world) -> None:
    """The SPA catch-all answers 200 HTML to any path; only JSON ok counts, on whichever port answers."""
    world["net"].routes["http://localhost:8091/api/health"] = (200, b"<!doctype html><html>Archon</html>")
    report, _ = world["run"]()
    line = _by_item(report)["archon-rest"]
    assert line.status == "FAIL" and "8091->200 not-JSON-ok" in line.detail and "3090" in line.detail

    world["net"].routes["http://localhost:3090/api/health"] = (200, b'{"ok":true}')
    report, _ = world["run"]()
    line = _by_item(report)["archon-rest"]
    assert line.status == "ok" and "localhost:3090/api/health" in line.detail and "ok:true" in line.detail


def test_tensorzero_route_rules(world) -> None:
    """405 on GET is a route; 404 is not; the registered base wins over the Crush spec; env wins over both."""
    world["net"].routes["http://localhost:3030/openai/v1/chat/completions"] = (404, b"")
    assert _by_item(world["run"]()[0])["tensorzero.openai_route"].status == "FAIL"

    report, net = world["run"](env={"TENSORZERO_BASE_URL": "http://127.0.0.1:3030"})
    assert "http://127.0.0.1:3030/health" in net.urls()
    assert _by_item(report)["tensorzero.gateway"].status == "FAIL"  # the fake only knows localhost


def test_provider_answer_rules(world) -> None:
    """A gateway provider is green when either its model list or its chat route answers."""
    world["net"].routes["http://localhost:11434/api/tags"] = urllib.error.URLError("down")
    assert _by_item(world["run"]()[0])["provider.default"].status == "FAIL"

    config = world["root"] / ".opencode" / "opencode.jsonc"
    data = obc.jsonc_loads(config.read_text(encoding="utf-8"))
    data["model"] = {"providerID": "tensorzero", "model": "chat_default"}
    data["providers"]["tensorzero"]["models"] = {"chat_default": {"modelID": "tensorzero::model_name::chat_default"}}
    data["providers"]["tensorzero"]["settings"]["baseURL"] = "http://localhost:3030/openai/v1"
    config.write_text(json.dumps(data), encoding="utf-8")
    report, _ = world["run"]()
    lines = _by_item(report)
    assert lines["provider.model"].detail.startswith("tensorzero/chat_default")
    assert lines["provider.default"].status == "ok"  # /models 404 but the chat route is 405
    # a gateway id that no suit names as a tag is a red binding, and it is not a tag lookup
    assert lines["suit.bound"].status == "FAIL" and "tensorzero::model_name::chat_default" in lines["suit.bound"].detail


def test_suit_tag_must_be_pulled(world) -> None:
    """The suit is read by its tag; an unpulled tag is red and names nothing to pull automatically."""
    world["net"].routes["http://localhost:11434/api/tags"] = (200, json.dumps({"models": [{"name": "qwen3:8b"}]}).encode())
    line = _by_item(world["run"]()[0])["suit.tags"]
    assert line.status == "FAIL" and "nemotron-3-super:120b" in line.detail and "qwen3:8b" not in line.detail
    world["net"].routes["http://localhost:11434/api/tags"] = urllib.error.URLError("down")
    assert _by_item(world["run"]()[0])["suit.tags"].status == "FAIL"


# --- skills -----------------------------------------------------------------


def test_count_skills_follows_the_v2_rule(tmp_path: Path) -> None:
    """Root *.md and nested SKILL.md count; hidden, node_modules, inside-a-skill and too-deep do not; symlinks do."""
    root = tmp_path / "skills"
    _write(root / "review.md")
    _write(root / "git-release" / "SKILL.md")
    _write(root / "git-release" / "references" / "SKILL.md")  # inside a skill: not a skill
    _write(root / "teams" / "release" / "SKILL.md")
    _write(root / ".hidden" / "x" / "SKILL.md")
    _write(root / "node_modules" / "pkg" / "SKILL.md")
    deep = root
    for level in range(7):
        deep = deep / f"d{level}"
    _write(deep / "SKILL.md")
    assert obc.count_skills(root) == 3  # review.md, git-release, teams/release
    assert obc.count_skills(tmp_path / "absent") == 0

    elsewhere = tmp_path / "elsewhere"
    _write(elsewhere / "one" / "SKILL.md")
    (root / "linked").symlink_to(elsewhere, target_is_directory=True)
    (root / "loop").symlink_to(root, target_is_directory=True)
    assert obc.count_skills(root) == 4  # + linked/one; the cycle adds nothing and does not hang


def test_skill_roots_are_low_to_high_with_config_entries(tmp_path: Path) -> None:
    """Global roots, then the project walk from the start dir upward, then ``skills:`` entries."""
    start = tmp_path / "a" / "b"
    start.mkdir(parents=True)
    (start / ".claude" / "skills").mkdir(parents=True)
    roots = obc.skill_roots({"skills": ["./team", "~/shared", "https://example.invalid/x/"]}, start)
    scopes = [(scope, rel) for scope, rel, _ in roots]
    assert scopes[:3] == [("global", d) for d in obc.GLOBAL_SKILL_DIRS]
    assert scopes[3:6] == [("project", ".opencode/skills"), ("project", ".claude/skills"), ("project", ".agents/skills")]
    assert ("config `skills`", "./team") in scopes and ("config `skills`", "~/shared") in scopes
    assert not any("example.invalid" in rel for _, rel in scopes)  # an HTTP catalog is not walked
    # the walk starts at the start dir and climbs: the first project roots are its own
    project = [(rel, path) for scope, rel, path in roots if scope == "project"]
    assert project[1] == (".claude/skills", start / ".claude" / "skills")
    assert project[3][1].parent.parent == start.parent  # then the parent's


def test_size_rule_a_default_that_cannot_be_resident_is_red(world, monkeypatch: pytest.MonkeyPatch) -> None:
    """Weights vs MemAvailable: the 86.8 GB tag on a 33 GiB node is red; an 18.6 GB tag is green."""
    gib = 1 << 30
    monkeypatch.setattr(obc, "mem_available_bytes", lambda: 33 * gib + 300 * (1 << 20))
    world["net"].routes["http://localhost:11434/api/tags"] = (
        200,
        json.dumps({"models": [{"name": "nemotron-3-super:120b", "size": 86827834104}, {"name": "qwen3-coder:30b", "size": 18556700761}]}).encode(),
    )
    report, _ = world["run"]()  # the world pins the heavyweight
    line = _by_item(report)["suit.size"]
    assert line.status == "FAIL" and line.required and "CANNOT co-reside" in line.detail and "offline" in line.detail
    assert report.exit_code() == 1

    config = world["root"] / ".opencode" / "opencode.jsonc"
    data = obc.jsonc_loads(config.read_text(encoding="utf-8"))
    data["model"] = "ollama/qwen3-coder:30b"
    config.write_text(json.dumps(data), encoding="utf-8")
    _write(world["root"] / "pmoves" / "configs" / "model-suits" / "qwen3-coder-30b.yaml",
           "name: qwen3-coder-30b\nmodel_config:\n  model_name: qwen3-coder:30b\nserving:\n  placement: interactive\n")
    report, _ = world["run"]()
    line = _by_item(report)["suit.size"]
    assert line.status == "ok" and "17.3 GiB < 33.3 GiB" in line.detail and "before KV cache" in line.detail
    assert report.facts["suit"]["placement"] == "interactive"


def test_size_rule_is_unmeasured_not_green_when_a_number_is_missing(world, monkeypatch: pytest.MonkeyPatch) -> None:
    """No MemAvailable (non-Linux) or no tag size: SKIP and advisory, so the exit code is not decided by ignorance."""
    world["net"].routes["http://localhost:11434/api/tags"] = (
        200, json.dumps({"models": [{"name": "nemotron-3-super:120b", "size": 86827834104}]}).encode(),
    )
    monkeypatch.setattr(obc, "mem_available_bytes", lambda: None)
    report, _ = world["run"]()
    line = _by_item(report)["suit.size"]
    assert line.status == "skip" and not line.required and "not readable" in line.detail
    assert report.exit_code() == 0  # the heavyweight is not waved through; it is simply not this platform's question

    monkeypatch.setattr(obc, "mem_available_bytes", lambda: 1 << 40)
    world["net"].routes["http://localhost:11434/api/tags"] = (200, json.dumps({"models": [{"name": "nemotron-3-super:120b"}]}).encode())
    line = _by_item(world["run"]()[0])["suit.size"]
    assert line.status == "skip" and "no size" in line.detail

    config = world["root"] / ".opencode" / "opencode.jsonc"
    data = obc.jsonc_loads(config.read_text(encoding="utf-8"))
    data["model"] = {"providerID": "tensorzero", "model": "chat_default"}
    data["providers"]["tensorzero"]["models"] = {"chat_default": {"modelID": "tensorzero::model_name::chat_default"}}
    config.write_text(json.dumps(data), encoding="utf-8")
    # the size rule is about Ollama-served models: a gateway id has no tag to weigh
    assert _by_item(world["run"]()[0])["suit.bound"].status == "FAIL"


def test_fit_line_reads_the_gate_block_and_names_the_pending_method(world) -> None:
    """A recorded fit.opencode is reported with its method; none is reported UNMEASURED with the pending method."""
    suit = world["root"] / "pmoves" / "configs" / "model-suits" / "nemotron-3-super.yaml"
    _write(suit, "name: nemotron-3-super\nmodel_config:\n  model_name: nemotron-3-super:120b\n"
                 "fit_verdict:\n  status: unmeasured\n  method: lm-eval@0.4.13+guidellm@0.9.0\n  run: none\n")
    line = _by_item(world["run"]()[0])["suit.fit"]
    assert line.status == "skip" and "UNMEASURED" in line.detail and "lm-eval@0.4.13+guidellm@0.9.0" in line.detail
    _write(suit, "name: nemotron-3-super\nmodel_config:\n  model_name: nemotron-3-super:120b\n"
                 "fit:\n  opencode:\n    \"*\":\n      - {verdict: limited, by: someone, method: measured, \"on\": 2026-01-01}\n")
    line = _by_item(world["run"]()[0])["suit.fit"]
    assert line.status == "ok" and "limited/measured by someone" in line.detail and not line.required
