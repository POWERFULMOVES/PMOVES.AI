"""Lane C Q1 (a): the per-node root .mcp.json road.

`make -C pmoves mcp-root-roster` merges the PMOVES roster into the root
`.mcp.json` that Claude Code reads natively; `mcp-toolkit-connect` writes the
MCP_DOCKER entry into the same file. These tests run both against a TEMP
project root (PMOVES_MCP_PROJECT_ROOT) with a stub `docker`, so nothing here
reads or writes a real .mcp.json.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from pmoves.tools.bash_resolver import find_bash, resolve_bash

from pmoves.tools import mcp_config_generator as gen

REPO_ROOT = Path(__file__).resolve().parents[2]
ROSTER = REPO_ROOT / "pmoves" / "scripts" / "mcp-root-roster.sh"
CONNECT = REPO_ROOT / "pmoves" / "scripts" / "mcp-toolkit-connect.sh"
INVENTORY = REPO_ROOT / "pmoves" / "config" / "mcp_inventory.json"
SENTINEL = "sentinel-value-must-never-reach-disk"

MCP_DOCKER = {"command": "docker", "args": ["mcp", "gateway", "run", "--profile", "testprof"]}

STUB_DOCKER = r'''#!/usr/bin/env bash
# Stand-in for `docker mcp` (Docker's own client writes .mcp.json in cwd).
case "$*" in
  "mcp version") exit 0 ;;
  "mcp profile ls") printf 'ID\n--\ntestprof\n'; exit 0 ;;
  "mcp client ls") echo "claude-code: connected"; exit 0 ;;
  "mcp client connect claude-code --profile testprof")
    python3 - "$STUB_DOCKER_MODE" <<'EOF'
import json, os, sys
entry = {"command": "docker", "args": ["mcp", "gateway", "run", "--profile", "testprof"]}
doc = {}
if sys.argv[1] == "merge" and os.path.exists(".mcp.json"):
    doc = json.load(open(".mcp.json"))
doc.setdefault("mcpServers", {})["MCP_DOCKER"] = entry
json.dump(doc, open(".mcp.json", "w"), indent=2)
EOF
    exit 0 ;;
esac
echo "stub docker: unexpected $*" >&2; exit 9
'''


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    docker = bindir / "docker"
    docker.write_text(STUB_DOCKER, encoding="utf-8")
    docker.chmod(docker.stat().st_mode | stat.S_IXUSR)
    env = dict(os.environ)
    env.update(
        PMOVES_MCP_PROJECT_ROOT=str(root),
        PMOVES_ROSTER_INVENTORY=str(INVENTORY),
        PROFILE="testprof",
        PATH=f"{bindir}{os.pathsep}{env['PATH']}",
        CIPHER_API_TOKEN=SENTINEL,
        AGENT_ZERO_MCP_TOKEN=SENTINEL,
        STUB_DOCKER_MODE="clobber",
    )
    return root, env


def _run(script: Path, env: dict) -> subprocess.CompletedProcess:
    proc = subprocess.run([resolve_bash(), str(script)], capture_output=True, text=True, env=env,
                          timeout=120, cwd=str(REPO_ROOT / "pmoves"))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def _servers(root: Path) -> dict:
    return json.loads((root / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]


def _rendered() -> dict:
    inventory = gen.load_inventory(INVENTORY)
    return gen.generate_for_client("claude", inventory=inventory, endpoint="fleet",
                                   allow_os_environ=False)["mcpServers"]


def _expected() -> dict:
    """Only servers that resolve without env (review P2-b)."""
    return {k: v for k, v in _rendered().items() if "${" not in json.dumps(v)}


def _needs_env() -> set:
    return {k for k, v in _rendered().items() if "${" in json.dumps(v)}


def test_roster_merges_and_keeps_mcp_docker(project):
    root, env = project
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"MCP_DOCKER": MCP_DOCKER}}),
                                    encoding="utf-8")
    proc = _run(ROSTER, env)
    servers = _servers(root)
    assert servers["MCP_DOCKER"] == MCP_DOCKER
    expected = _expected()
    assert expected, "inventory has no env-free server; the test would prove nothing"
    excluded_line = [l for l in proc.stderr.splitlines() if "needs launcher env" in l]
    assert excluded_line and all(k in excluded_line[0] for k in _needs_env())
    assert set(expected) <= set(servers)
    for key, entry in expected.items():
        for field in ("type", "url", "command", "args", "headers"):
            assert servers[key].get(field) == entry.get(field), (key, field)
    assert (root / ".mcp.json.pre-mcp-bootstrap.bak").exists()
    assert stat.S_IMODE((root / ".mcp.json").stat().st_mode) == 0o600


def test_roster_never_writes_a_secret_or_a_placeholder(project):
    """Review P2-b: a plain session (no launcher) reads this file, so a ${VAR}
    entry would connect with the literal text -- fail-open. None may land."""
    root, env = project
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"MCP_DOCKER": MCP_DOCKER}}),
                                    encoding="utf-8")
    _run(ROSTER, env)
    text = (root / ".mcp.json").read_text(encoding="utf-8")
    assert SENTINEL not in text
    assert "${" not in text
    servers = _servers(root)
    assert servers["MCP_DOCKER"] == MCP_DOCKER
    assert not {"pmoves-cipher", "pmoves-cipher-local"} & set(servers)  # cipher auth is parked


def test_roster_removes_a_needs_env_server_an_earlier_run_wrote(project):
    """The root roster must not keep alive a server the launcher would drop.
    An earlier (pre-filter) run wrote the generator's own rendering, so the
    entry is the generator's and is removed."""
    root, env = project
    stale = _rendered()["pmoves-cipher-local"]
    hand = {"type": "http", "url": "http://127.0.0.1:1/mcp"}
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "pmoves-cipher-local": stale, "MCP_DOCKER": MCP_DOCKER, "hand-added": hand}}),
        encoding="utf-8")
    _run(ROSTER, env)
    servers = _servers(root)
    assert "pmoves-cipher-local" not in servers
    assert servers["hand-added"] == hand and servers["MCP_DOCKER"] == MCP_DOCKER


def test_roster_is_idempotent(project):
    root, env = project
    _run(ROSTER, env)
    first = (root / ".mcp.json").read_bytes()
    _run(ROSTER, env)
    assert (root / ".mcp.json").read_bytes() == first


@pytest.mark.parametrize("docker_mode", ["clobber", "merge"])
def test_connect_and_roster_compose_in_either_order(project, tmp_path, docker_mode):
    root, env = project
    env["STUB_DOCKER_MODE"] = docker_mode
    # Order A: roster, then connect.
    _run(ROSTER, env)
    _run(CONNECT, env)
    order_a = _servers(root)
    # Order B, fresh tree: connect, then roster.
    (root / ".mcp.json").unlink()
    for bak in root.glob("*.bak"):
        bak.unlink()
    _run(CONNECT, env)
    _run(ROSTER, env)
    order_b = _servers(root)
    assert order_a == order_b
    assert order_a["MCP_DOCKER"] == MCP_DOCKER
    assert set(_expected()) <= set(order_a)


def _newest_backup(root: Path) -> Path:
    # Name-agnostic on purpose (any pre-toolkit-connect backup counts), so the
    # assertion is about RECOVERABILITY, not about the file-name scheme.
    baks = sorted(root.glob(".mcp.json.pre-toolkit-connect*.bak"),
                  key=lambda p: (p.stat().st_mtime_ns, p.name))
    assert baks, "no timestamped backup was taken"
    return baks[-1]


def test_connect_takes_a_fresh_backup_every_run_and_hand_entries_are_recoverable(project):
    """Review P3: docker's connect may CLOBBER the file. A hand entry added after
    the first connect must be recoverable from the newest backup, which means a
    fresh backup per run -- the old once-only backup held only the first state."""
    import time
    root, env = project  # STUB_DOCKER_MODE=clobber
    first = {"type": "http", "url": "http://127.0.0.1:1/mcp"}
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"hand-1": first}}), encoding="utf-8")
    (root / ".mcp.json").chmod(0o600)
    _run(CONNECT, env)
    assert "hand-1" not in _servers(root)          # the clobber really happened
    assert json.loads(_newest_backup(root).read_text(encoding="utf-8"))["mcpServers"]["hand-1"] == first

    # A second hand entry, added after the first connect, then a second connect.
    doc = json.loads((root / ".mcp.json").read_text(encoding="utf-8"))
    second = {"type": "http", "url": "http://127.0.0.1:2/mcp"}
    doc["mcpServers"]["hand-2"] = second
    (root / ".mcp.json").write_text(json.dumps(doc), encoding="utf-8")
    time.sleep(1.1)  # distinct timestamp; the name also carries the pid
    _run(CONNECT, env)
    assert "hand-2" not in _servers(root)
    newest = _newest_backup(root)
    assert json.loads(newest.read_text(encoding="utf-8"))["mcpServers"].get("hand-2") == second, (
        "the hand entry added after the first connect is in no backup")
    assert len(list(root.glob(".mcp.json.pre-toolkit-connect*.bak"))) == 2
    assert stat.S_IMODE(newest.stat().st_mode) == 0o600


def test_a_tailnet_url_server_is_excluded_and_cannot_come_back(project, tmp_path):
    """Review addendum 2: a server whose url holds ${TS_Z890} needs launcher env.
    The launcher's normaliser drops it when TS_Z890 is unset; the root roster
    must not render it, and must remove a copy an earlier run left behind."""
    root, env = project
    inventory = {
        "version": 1,
        "defaults": {},
        "groups": {"g": {"servers": [
            {"key": "fleet-only", "description": "x", "transport": "http",
             "url": "http://${TS_Z890}:9999/mcp"},
            {"key": "env-free", "description": "y", "transport": "http",
             "url": "http://127.0.0.1:9998/mcp"},
        ]}},
    }
    inv = tmp_path / "inventory.json"
    inv.write_text(json.dumps(inventory), encoding="utf-8")
    env["PMOVES_ROSTER_INVENTORY"] = str(inv)
    env["TS_Z890"] = "tailnet-host-value-must-not-be-written"
    stale = {"description": "x", "type": "http", "url": "http://${TS_Z890}:9999/mcp"}  # as generated
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "fleet-only": stale, "MCP_DOCKER": MCP_DOCKER}}), encoding="utf-8")
    proc = _run(ROSTER, env)
    servers = _servers(root)
    text = (root / ".mcp.json").read_text(encoding="utf-8")
    assert "fleet-only" not in servers
    assert servers["env-free"]["url"] == "http://127.0.0.1:9998/mcp"
    assert servers["MCP_DOCKER"] == MCP_DOCKER
    assert "${" not in text and "tailnet-host-value" not in text
    assert "fleet-only" in [l for l in proc.stderr.splitlines() if "needs launcher env" in l][0]


def test_hand_entries_under_inventory_keys_survive(project):
    """Review r2 P3-b: a working hand `huggingface` entry was deleted. The
    generator now removes/replaces ONLY entries it wrote; a hand entry under an
    inventory key -- excluded (needs env) or env-free -- is kept untouched."""
    root, env = project
    assert "huggingface" in _needs_env() and "composio" in _expected()
    hand_hf = {"type": "http", "url": "https://hf.example/mcp",
               "headers": {"Authorization": "Bearer hand-pasted-by-operator"}}
    hand_composio = {"type": "http", "url": "http://127.0.0.1:7777/mcp"}
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "huggingface": hand_hf, "composio": hand_composio, "MCP_DOCKER": MCP_DOCKER}}),
        encoding="utf-8")
    proc = _run(ROSTER, env)
    servers = _servers(root)
    assert servers["huggingface"] == hand_hf
    assert servers["composio"] == hand_composio
    assert servers["MCP_DOCKER"] == MCP_DOCKER
    kept = [l for l in proc.stderr.splitlines() if l.startswith("KEPT hand-configured")]
    assert kept and "huggingface" in kept[0] and "composio" in kept[0]


def test_an_entry_the_generator_wrote_earlier_is_replaced_by_manifest(project):
    """Ownership survives an inventory change: an entry whose hash the sidecar
    recorded is the generator's even though it no longer equals the rendering."""
    import hashlib
    root, env = project
    old = {"type": "http", "url": "http://127.0.0.1:1/old-generated"}
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"composio": old}}), encoding="utf-8")
    sha = hashlib.sha256(json.dumps(old, sort_keys=True).encode("utf-8")).hexdigest()
    (root / ".mcp.json.pmoves-generated.json").write_text(
        json.dumps({"entries": {"composio": sha}}), encoding="utf-8")
    _run(ROSTER, env)
    assert _servers(root)["composio"] == _expected()["composio"]
    manifest = root / ".mcp.json.pmoves-generated.json"
    assert stat.S_IMODE(manifest.stat().st_mode) == 0o600
    assert set(json.loads(manifest.read_text(encoding="utf-8"))["entries"]) == set(_expected())


def test_roster_takes_a_fresh_0600_backup_every_run(project):
    import time
    root, env = project
    hand = {"type": "http", "url": "http://127.0.0.1:3/mcp"}
    (root / ".mcp.json").write_text(json.dumps({"mcpServers": {"hand": hand}}), encoding="utf-8")
    _run(ROSTER, env)
    time.sleep(1.1)
    _run(ROSTER, env)
    baks = sorted(root.glob(".mcp.json.pre-root-roster.*.bak"))
    assert len(baks) == 2
    for bak in baks:
        assert stat.S_IMODE(bak.stat().st_mode) == 0o600
        assert json.loads(bak.read_text(encoding="utf-8"))["mcpServers"]["hand"] == hand


def test_a_failed_backup_aborts_the_write_and_leaves_the_file_untouched(project, tmp_path):
    """Final review P3: the backup must not be an &&-list that set -e ignores."""
    root, env = project
    original = json.dumps({"mcpServers": {"hand": {"type": "http", "url": "http://127.0.0.1:4/mcp"}}})
    (root / ".mcp.json").write_text(original, encoding="utf-8")
    failbin = tmp_path / "failbin"
    failbin.mkdir()
    cp = failbin / "cp"
    cp.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    cp.chmod(0o755)
    env["PATH"] = f"{failbin}{os.pathsep}{env['PATH']}"
    proc = subprocess.run([resolve_bash(), str(ROSTER)], capture_output=True, text=True, env=env,
                          timeout=120, cwd=str(REPO_ROOT / "pmoves"))
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert (root / ".mcp.json").read_text(encoding="utf-8") == original
    assert not (root / ".mcp.json.pmoves-generated.json").exists()
    assert "nothing written" in proc.stderr


def _inventory(tmp_path, name, servers):
    inv = tmp_path / name
    inv.write_text(json.dumps({"version": 1, "defaults": {}, "groups": {"g": {"servers": [
        {"key": k, "description": k, "transport": "http", "url": u} for k, u in servers]}}}),
        encoding="utf-8")
    return inv


@pytest.mark.parametrize("hand_edited", [False, True])
def test_an_owned_entry_whose_server_leaves_the_inventory(project, tmp_path, hand_edited):
    """Final review P3: an entry the generator owned and the inventory later
    deletes entirely is REMOVED (its ownership lives in the old sidecar), not
    reclassified as hand-configured. If it was hand-edited since, it is kept."""
    root, env = project
    env["PMOVES_ROSTER_INVENTORY"] = str(_inventory(tmp_path, "inv1.json", [
        ("keep-me", "http://127.0.0.1:9001/mcp"), ("goes-away", "http://127.0.0.1:9002/mcp")]))
    _run(ROSTER, env)
    assert "goes-away" in _servers(root)
    if hand_edited:
        doc = json.loads((root / ".mcp.json").read_text(encoding="utf-8"))
        doc["mcpServers"]["goes-away"]["url"] = "http://127.0.0.1:9999/hand"
        (root / ".mcp.json").write_text(json.dumps(doc), encoding="utf-8")
    env["PMOVES_ROSTER_INVENTORY"] = str(_inventory(tmp_path, "inv2.json", [
        ("keep-me", "http://127.0.0.1:9001/mcp")]))
    proc = _run(ROSTER, env)
    servers = _servers(root)
    assert "keep-me" in servers
    if hand_edited:
        assert servers["goes-away"]["url"] == "http://127.0.0.1:9999/hand"
        assert any("goes-away" in l for l in proc.stderr.splitlines() if l.startswith("KEPT"))
    else:
        assert "goes-away" not in servers


def test_root_roster_is_gitignored():
    for name in (".mcp.json", ".mcp.json.pmoves-generated.json",
                 ".mcp.json.pre-root-roster.20261211T000000Z-1.bak"):
        proc = subprocess.run(["git", "check-ignore", "-q", name], cwd=str(REPO_ROOT))
        assert proc.returncode == 0, f"{name} must stay gitignored (per node)"
