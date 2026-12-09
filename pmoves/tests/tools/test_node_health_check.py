"""node_health_check: the node reports on itself; a check that cannot run fails.

The runner is injected, so no test touches docker, make, NATS or Discord.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "pmoves" / "tools" / "node_health_check.py"


def _load():
    spec = importlib.util.spec_from_file_location("node_health_check", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


H = _load()
ROOT = "C:\\dev\\PMOVES.AI"


def _row(svc, state="running", status="Up 1 hour (healthy)", project="pmoves",
         wd=ROOT + "\\pmoves"):
    return "\t".join((f"pmoves-{svc}-1", state, status, project, svc, wd))


def _runner(rows, make_rc=None, docker_rc=0, calls=None):
    make_rc = make_rc or {}

    def run(cmd, timeout):
        if calls is not None:
            calls.append(list(cmd))
        if cmd[0] == "docker":
            return docker_rc, "\n".join(rows)
        target = cmd[4] if len(cmd) > 4 else ""
        return make_rc.get(target, 0), ""
    return run


def test_norm_path_unifies_windows_msys_and_wsl_spellings():
    want = "c:/dev/pmoves.ai/pmoves"
    for p in ("C:\\dev\\PMOVES.AI\\pmoves", "C:/dev/PMOVES.AI/pmoves/", "/c/dev/PMOVES.AI/pmoves",
              "/mnt/c/dev/PMOVES.AI/pmoves"):
        assert H.norm_path(p) == want
    assert H.norm_path("/usr/local/x") == "/usr/local/x"


def test_absent_exited_and_unhealthy_services_fail():
    rows = [_row("nats"), _row("qdrant", "exited", "Exited (1) 2 days ago"),
            _row("kong", status="Up 3 hours (unhealthy)")]
    got = {c.id: c for c in H.check_services(
        {"pmoves": ["nats", "qdrant", "kong", "agent-zero"]},
        [H.Container(*r.split("\t")) for r in rows])}
    assert got["service:pmoves/nats"].ok
    assert not got["service:pmoves/qdrant"].ok and "exited" in got["service:pmoves/qdrant"].detail
    assert got["service:pmoves/kong"].detail == "running but unhealthy"
    assert got["service:pmoves/agent-zero"].detail.startswith("absent")


def test_no_profile_is_a_failing_check_not_a_silent_skip():
    (c,) = H.check_services(None, [])
    assert c.id == "profile" and not c.ok


def test_checkout_flags_other_checkouts_and_wsl_starts():
    rows = [H.Container(*_row(s).split("\t")) for s in ("a", "b")]
    assert H.check_checkout(rows, Path(ROOT)).ok
    rows.append(H.Container(*_row("db", wd="C:\\Users\\x\\OneDrive\\PMOVES.AI\\pmoves").split("\t")))
    rows.append(H.Container(*_row("n8n", wd="/mnt/c/dev/PMOVES.AI/pmoves").split("\t")))
    c = H.check_checkout(rows, Path(ROOT))
    assert not c.ok
    assert "1 from" in c.detail and "OneDrive" in c.detail and "1 started from WSL" in c.detail


def test_docker_unreachable_is_a_failing_check(capsys):
    run = _runner([], docker_rc=1)
    rc = H.main(["--profile", "nope", "--root", ROOT, "--json", "--skip-make-checks"], runner=run)
    rep = json.loads(capsys.readouterr().out)
    assert rc == 1 and rep["failing"] == ["docker"]


def test_make_checks_report_the_checks_own_last_line_redacted():
    addr = ".".join(("100", "64", "1", "2"))  # noqa: FLY002 - no literal address in the repo
    out = {"supa-jwt-check": "\x1b[0;31mNo boot JWT configured\x1b[0m\nmake: *** [Makefile:824] Error 1\n",
           "cipher-auth-check": f"key eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoieCJ9.sig at {addr}\n"}

    def run(cmd, timeout):
        t = cmd[4]
        return (0, "") if t == "kong-routes-check" else (2, out[t])
    got = {c.id: c for c in H.check_make(run, "make", has_env=True)}
    assert got["kong-routes"].ok
    assert got["supabase-jwt"].detail == "No boot JWT configured"
    d = got["cipher-auth"].detail
    assert "eyJ" not in d and addr not in d and d.count("[redacted]") == 2


def test_checkout_without_env_says_so_instead_of_failing_opaquely():
    (c,) = H.check_make(lambda cmd, t: (2, ""), "make", has_env=False)
    assert c.id == "env" and not c.ok and "env.shared" in c.detail


def test_one_checkout_under_two_spellings_is_one_group(monkeypatch):
    monkeypatch.setattr(H.Path, "home", staticmethod(lambda: Path("C:/Users/x")))
    wd_win, wd_wsl = "C:\\Users\\x\\OneDrive\\P\\pmoves", "/mnt/c/Users/x/OneDrive/P/pmoves"
    rows = [H.Container(*_row("a", wd=wd_win).split("\t")),
            H.Container(*_row("b", wd=wd_wsl).split("\t"))]
    c = H.check_checkout(rows, Path(ROOT))
    assert "2 from ~/OneDrive/P/pmoves" in c.detail and "Users" not in c.detail


def test_decide_alerts_on_change_and_reminds_but_not_every_run():
    assert H.decide({}, [], 0, 3600) is None                      # healthy first run: quiet
    assert H.decide({}, ["a"], 0, 3600) == "change"
    assert H.decide({"failing": ["a"], "notified_at": 100}, ["a"], 200, 3600) is None
    assert H.decide({"failing": ["a"], "notified_at": 100}, ["a"], 4000, 3600) == "remind"
    assert H.decide({"failing": ["a"], "notified_at": 100}, [], 200, 3600) == "change"  # recovery


def test_notify_publishes_nats_every_run_and_keeps_untold_state_when_discord_fails(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(H, "state_dir", lambda: tmp_path)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.invalid/hook")
    monkeypatch.setattr(H, "post_discord", lambda url, text: "discord FAILED (URLError)")
    calls: list = []
    run = _runner([_row("nats")], calls=calls)
    monkeypatch.setattr(H, "load_expected", lambda p: {"pmoves": ["nats", "agent-zero"]})
    assert H.main(["--profile", "x", "--root", ROOT, "--notify", "--skip-make-checks"], runner=run) == 1
    pubs = [c for c in calls if "nats-pub" in c]
    assert len(pubs) == 1 and "SUBJECT=mesh.node.health.v1" in pubs[0]
    payload = json.loads(next(a for a in pubs[0] if a.startswith("PAYLOAD="))[8:])
    assert payload["failing"] == ["service:pmoves/agent-zero"]
    # the alert did not land, so the stored set is still the old (empty) one: retried next run
    assert json.loads((tmp_path / "last.json").read_text(encoding="utf-8"))["failing"] == []


def test_a_drive_letter_root_is_not_resolved_against_the_cwd(capsys):
    # CI runs on Linux, where resolve() turned C:\dev\... into <cwd>/C:\dev\...
    run = _runner([_row("nats")])
    H.main(["--profile", "x", "--root", ROOT, "--json", "--skip-make-checks"], runner=run)
    rep = json.loads(capsys.readouterr().out)
    assert "checkout" not in rep["failing"]


def test_discord_text_names_failures_and_recoveries_and_stays_under_limit():
    checks = [H.Check("service:pmoves/x", False, "absent"), H.Check("kong-routes", True, "pass")]
    t = H.discord_text("laptop-4090", checks, ["cipher-auth"], "change")
    assert "1 failing" in t and "`service:pmoves/x` absent" in t and "recovered: `cipher-auth`" in t
    many = [H.Check(f"service:p/{i}", False, "x" * 80) for i in range(100)]
    assert len(H.discord_text("n", many, [], "change")) <= 1900


def test_make_targets_and_profile_wire_the_tool():
    mk = (REPO_ROOT / "pmoves" / "mk" / "infra.mk").read_text(encoding="utf-8")
    assert "node-health-check:" in mk and "tools/node_health_check.py" in mk
    assert H.load_expected("laptop-4090")["pmoves"]  # the 4090 declares what it runs


def test_last_line_prefers_the_failure_marker_and_names_verdict_findings():
    kong = "=== Kong ===\n✗ 1 upstream unresolvable: storage\n  → add a network alias\n"
    assert H.last_line(kong) == "✗ 1 upstream unresolvable: storage"
    cipher = 'FINDING x\nCIPHER_AUTH_VERDICT={"exit": 1, "findings": ["expired", "kong_live_mismatch"]}\n'
    assert H.last_line(cipher) == "findings: expired, kong_live_mismatch"


def test_last_line_repairs_windows_mojibake_before_matching_the_marker():
    garbled = "✗ studio:3000 UNREACHABLE".encode().decode("cp1252")
    assert H.last_line(f"ok\n  {garbled}\n  → hint\n".replace("→", "x")) == "✗ studio:3000 UNREACHABLE"
