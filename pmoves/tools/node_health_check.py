#!/usr/bin/env python3
"""node-health-check: this node reports on itself, and says so when it can't.

Why this exists. On 2026-11-30 the 4090 had been quietly broken for weeks:
expired Supabase keys, cipher in bootstrap mode, four services never started,
and its stack split across three checkouts. Every one of those had a check
(`kong-routes-check`, `supa-jwt-check`, `cipher-auth-check`) or was visible in
`docker ps` -- nothing ran them, and nothing would have told anyone if it had.
`fleet-sentinel` cannot fill that gap: it learns about a service only when the
service announces itself, so a service that never started is invisible to it.

This starts from the other side. The node profile DECLARES what should run
(`expected_services`); the check compares that against `docker ps` and adds:

* checkout  -- every compose container was started from THIS checkout, and
               not from WSL (`/mnt/c/...`), per the no-cross-running doctrine
* kong-routes, supabase-jwt, cipher-auth -- the existing make checks, by
               exit code (their output is never forwarded: they promise not to
               print keys, and this tool does not widen that promise)

Reporting:
* stdout       -- one line per failing check, always
* NATS         -- `mesh.node.health.v1` on every run with --notify (telemetry)
* Discord      -- only when the set of failing checks CHANGES (incl. recovery),
                  plus a reminder every --remind-hours while still failing. An
                  alert that fires every 15 minutes gets muted within a day.

Exit: 0 healthy, 1 one or more checks failing (including "could not check"),
2 usage error. A check that cannot run is a FAILING check, never a skipped one.

    make -C pmoves node-health-check PROFILE=laptop-4090 [NOTIFY=1]
    make -C pmoves node-health-install-task PROFILE=laptop-4090   # Windows, every 15 min
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

PMOVES_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PMOVES_DIR.parent
SUBJECT = "mesh.node.health.v1"

# (check id, make target + args). Pass/fail is the exit code alone.
MAKE_CHECKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("kong-routes", ("kong-routes-check",)),
    ("supabase-jwt", ("supa-jwt-check",)),
    ("cipher-auth", ("cipher-auth-check", "CONTAINER=1", "PROBE=1")),
)

PS_FORMAT = "\t".join((  # noqa: FLY002 - one field per line reads better
    "{{.Names}}", "{{.State}}", "{{.Status}}",
    '{{.Label "com.docker.compose.project"}}',
    '{{.Label "com.docker.compose.service"}}',
    '{{.Label "com.docker.compose.project.working_dir"}}',
))


@dataclass
class Check:
    id: str
    ok: bool
    detail: str


@dataclass
class Container:
    name: str
    state: str
    status: str
    project: str
    service: str
    working_dir: str


Runner = Callable[[Sequence[str], int], tuple[int, str]]


def run(cmd: Sequence[str], timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(list(cmd), check=False, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# ── inputs ──────────────────────────────────────────────────────────────────

def load_expected(profile: str | None) -> dict[str, list[str]] | None:
    """`expected_services` from config/profiles/<profile>.yaml, or None."""
    if not profile:
        return None
    path = PMOVES_DIR / "config" / "profiles" / f"{profile}.yaml"
    if not path.exists():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw = data.get("expected_services")
    if not isinstance(raw, dict):
        return None
    return {str(k): [str(s) for s in (v or [])] for k, v in raw.items()}


def list_containers(runner: Runner) -> list[Container] | None:
    rc, out = runner(["docker", "ps", "-a", "--no-trunc", "--format", PS_FORMAT], 30)
    if rc != 0:
        return None
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 6:
            rows.append(Container(*parts))
    return rows


def norm_path(p: str) -> str:
    """One spelling for C:\\x, C:/x, /c/x and /mnt/c/x, case-folded."""
    s = p.strip().replace("\\", "/").rstrip("/")
    m = re.match(r"^(?:/mnt)?/([a-zA-Z])(/.*)?$", s)
    if m:
        s = f"{m.group(1)}:{m.group(2) or ''}"
    return s.lower()


def tilde(p: str) -> str:
    """Display form: forward slashes, drive letter, home folded to ~ (any spelling)."""
    s = p.strip().replace("\\", "/").rstrip("/")
    m = re.match(r"^(?:/mnt)?/([a-zA-Z])(/.*)?$", s)
    if m:
        s = f"{m.group(1).upper()}:{m.group(2) or ''}"
    home = norm_path(str(Path.home()))
    low = s.lower()
    return "~" + s[len(home):] if low == home or low.startswith(home + "/") else s


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_REDACT = (re.compile(r"eyJ[\w-]{8,}\.[\w-]+\.?[\w-]*"),                 # JWT-shaped
           re.compile(r"\b100\.(?:\d{1,3}\.){2}\d{1,3}\b"))              # tailnet address


def _demojibake(s: str) -> str:
    """Undo UTF-8 read back as cp1252 ('âœ—' -> '✗'), as Windows make output arrives."""
    if "â" not in s:
        return s
    try:
        return s.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return s


def last_line(out: str, limit: int = 160) -> str:
    """The check's own last meaningful line, for the alert. Defence in depth:
    the wrapped checks already promise never to print a key; this still strips
    anything JWT- or tailnet-shaped before it can reach Discord or NATS."""
    lines = [_demojibake(_ANSI.sub("", ln).strip()) for ln in out.splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith(("make:", "make["))]
    if not lines:
        return ""
    verdict = [ln for ln in lines if ln.startswith("CIPHER_AUTH_VERDICT=")]
    marked = [ln for ln in lines if ln.startswith(("✗", "FAIL", "ERROR"))]
    if verdict:  # machine-readable verdict: name the findings, not a truncated blob
        try:
            s = "findings: " + ", ".join(json.loads(verdict[-1].split("=", 1)[1]).get("findings", []))
        except ValueError:
            s = verdict[-1]
    else:  # a check's own failure marker beats its trailing remediation hint
        s = marked[0] if marked else lines[-1]
    s = " ".join(s.split())  # collapse column padding
    for rx in _REDACT:
        s = rx.sub("[redacted]", s)
    return s if len(s) <= limit else s[: limit - 1] + "…"


# ── checks ──────────────────────────────────────────────────────────────────

def check_services(expected: dict[str, list[str]] | None, rows: list[Container]) -> list[Check]:
    if expected is None:
        return [Check("profile", False,
                      "no expected_services declared for this node: nothing to compare against")]
    out = []
    for project, services in expected.items():
        for svc in services:
            mine = [r for r in rows if r.project == project and r.service == svc]
            cid = f"service:{project}/{svc}"
            if not mine:
                out.append(Check(cid, False, "absent (never created, or removed)"))
                continue
            running = [r for r in mine if r.state == "running"]
            if not running:
                out.append(Check(cid, False, f"{mine[0].state}: {mine[0].status}"))
            elif any("(unhealthy)" in r.status for r in running):
                out.append(Check(cid, False, "running but unhealthy"))
            else:
                out.append(Check(cid, True, running[0].status))
    return out


def check_checkout(rows: list[Container], root: Path) -> Check:
    want = norm_path(str(root))
    foreign: dict[str, list[str]] = {}
    wsl: list[str] = []
    for r in rows:
        if r.state != "running" or not r.working_dir:
            continue
        if r.working_dir.startswith("/mnt/"):
            wsl.append(r.service or r.name)
        wd = norm_path(r.working_dir)
        if not (wd == want or wd.startswith(want + "/")):
            # group by the normalized path, so C:\x and /mnt/c/x are one checkout
            foreign.setdefault(tilde(r.working_dir), []).append(r.service or r.name)
    if not foreign and not wsl:
        return Check("checkout", True, f"all compose containers run from {tilde(str(root))}")
    parts = [f"{len(v)} from {k}" for k, v in sorted(foreign.items(), key=lambda kv: -len(kv[1]))]
    if wsl:
        parts.append(f"{len(wsl)} started from WSL")
    return Check("checkout", False, "; ".join(parts) + f" (expected {tilde(str(root))})")


def check_make(runner: Runner, make: str, has_env: bool = True) -> list[Check]:
    if not has_env:
        # A worktree or fresh clone has no env: the checks would fail for a
        # reason that says nothing about the node. Say that, as one finding.
        return [Check("env", False, f"no env.shared in {tilde(str(PMOVES_DIR))}: Kong/JWT/cipher "
                                    "checks need the checkout that holds this node's env")]
    out = []
    for cid, target in MAKE_CHECKS:
        rc, text = runner([make, "-s", "-C", str(PMOVES_DIR), *target], 120)
        if rc == 0:
            detail = "pass"
        elif rc == 124:
            detail = "timed out"
        else:  # make collapses every failure to 2: the check's own last line is the finding
            detail = last_line(text) or f"make {target[0]} exited {rc}"
        out.append(Check(cid, rc == 0, detail))
    return out


def collect(profile: str | None, runner: Runner, make: str, root: Path,
            skip_make: bool = False) -> list[Check]:
    rows = list_containers(runner)
    if rows is None:
        checks = [Check("docker", False, "docker unreachable: cannot see any container")]
    else:
        checks = check_services(load_expected(profile), rows) + [check_checkout(rows, root)]
    if not skip_make:
        checks += check_make(runner, make, has_env=(PMOVES_DIR / "env.shared").exists())
    return checks


# ── state + notify ──────────────────────────────────────────────────────────

def state_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "pmoves" / "node-health"


def decide(prev: dict, failing: list[str], now: float, remind_s: float) -> str | None:
    """'change' / 'remind' / None. A first run that is healthy says nothing."""
    before = sorted(prev.get("failing", []))
    if sorted(failing) != before:
        return "change" if (failing or before) else None
    if failing and now - float(prev.get("notified_at", 0)) >= remind_s:
        return "remind"
    return None


def discord_text(node: str, checks: list[Check], prev_failing: list[str], why: str) -> str:
    failing = [c for c in checks if not c.ok]
    recovered = sorted(set(prev_failing) - {c.id for c in failing})
    head = (f"🔴 **{node}** node health: {len(failing)} failing" if failing
            else f"🟢 **{node}** node health: all {len(checks)} checks pass")
    if why == "remind":
        head += " (still failing)"
    lines = [head] + [f"• `{c.id}` {c.detail}" for c in failing]
    if recovered:
        lines.append("recovered: " + ", ".join(f"`{r}`" for r in recovered))
    text = "\n".join(lines)
    return text if len(text) <= 1900 else text[:1880] + "\n… (truncated)"


def post_discord(url: str, text: str) -> str:
    body = json.dumps({"username": "PMOVES node-health", "content": text}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "pmoves-node-health"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return f"discord {resp.status}"
    except (OSError, ValueError) as exc:  # URLError is an OSError; report, never raise
        return f"discord FAILED ({type(exc).__name__})"


# ── main ────────────────────────────────────────────────────────────────────

def report(node: str, checks: list[Check], root: Path) -> dict:
    failing = [c.id for c in checks if not c.ok]
    return {
        "schema": SUBJECT, "node": node, "hostname": socket.gethostname(),
        "ts": int(time.time()), "status": "degraded" if failing else "ok",
        "checkout": tilde(str(root)), "failing": failing,
        "checks": [asdict(c) for c in checks],
    }


def install_task(profile: str, make: str) -> int:
    if os.name != "nt":
        print("Linux/macOS: add to crontab -e:\n"
              f"*/15 * * * * {make} -s -C {PMOVES_DIR} node-health-check "
              f"PROFILE={profile} NOTIFY=1 >> {state_dir()}/task.log 2>&1")
        return 0
    bash = shutil.which("bash")
    if not bash:
        print("error: bash not found (Git Bash required)", file=sys.stderr)
        return 2
    sd = state_dir()
    sd.mkdir(parents=True, exist_ok=True)
    wrapper = sd / "node-health-task.cmd"
    pm = PMOVES_DIR.as_posix()
    wrapper.write_text(
        "@echo off\r\n"
        f'"{bash}" -lc "\'{Path(make).as_posix()}\' -s -C \'{pm}\' node-health-check '
        f'PROFILE={profile} NOTIFY=1" >> "{sd / "task.log"}" 2>&1\r\n', encoding="utf-8")
    rc, out = run(["schtasks", "/Create", "/F", "/SC", "MINUTE", "/MO", "15",
                   "/TN", "PMOVES node-health", "/TR", f'"{wrapper}"'], 30)
    print(out.strip())
    print(f"task runs {wrapper} every 15 min; log {sd / 'task.log'}")
    return 0 if rc == 0 else 1


def main(argv: list[str] | None = None, runner: Runner = run) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default=os.environ.get("PMOVES_NODE_PROFILE") or None)
    ap.add_argument("--node", default=os.environ.get("PMOVES_NODE_ID") or None)
    ap.add_argument("--root", default=str(REPO_ROOT),
                    help="the checkout every compose container should run from")
    ap.add_argument("--json", action="store_true", help="print the full report as JSON")
    ap.add_argument("--notify", action="store_true", help="publish to NATS; Discord on change")
    ap.add_argument("--remind-hours", type=float, default=6.0)
    ap.add_argument("--skip-make-checks", action="store_true")
    ap.add_argument("--install-task", action="store_true")
    args = ap.parse_args(argv)
    make = os.environ.get("MAKE") or shutil.which("make") or "make"
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.install_task:
        if not args.profile:
            print("error: --install-task needs --profile", file=sys.stderr)
            return 2
        return install_task(args.profile, make)

    # A drive-letter root is already absolute; resolve() on a POSIX host would
    # treat it as relative and prefix the cwd, so the checkout check could never match.
    root = Path(args.root) if re.match(r"^[A-Za-z]:[\\/]", args.root) else Path(args.root).resolve()
    node = args.node or args.profile or platform.node()
    checks = collect(args.profile, runner, make, root, skip_make=args.skip_make_checks)
    rep = report(node, checks, root)

    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        bad = [c for c in checks if not c.ok]
        print(f"node-health {node}: {len(checks) - len(bad)}/{len(checks)} pass")
        for c in bad:
            print(f"  FAIL {c.id}: {c.detail}")

    if args.notify:
        rc, _ = runner([make, "-s", "-C", str(PMOVES_DIR), "nats-pub",
                        f"SUBJECT={SUBJECT}", f"PAYLOAD={json.dumps(rep, separators=(',', ':'))}"], 60)
        print(f"nats {SUBJECT}: {'published' if rc == 0 else f'FAILED (exit {rc})'}")

        sd = state_dir()
        state_file = sd / "last.json"
        try:
            prev = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
        now = time.time()
        why = decide(prev, rep["failing"], now, args.remind_hours * 3600)
        # The stored set is what the operator has been TOLD. Until an alert
        # lands it keeps the old set, so a missed change (a recovery included)
        # is retried on the next run instead of being silently absorbed.
        told, notified_at = prev.get("failing", []), prev.get("notified_at", 0)
        if why is None:
            told = rep["failing"]
        else:
            url = os.environ.get("NODE_HEALTH_DISCORD_WEBHOOK_URL") or os.environ.get("DISCORD_WEBHOOK_URL")
            if url:
                result = post_discord(url, discord_text(node, checks, prev.get("failing", []), why))
                print(result)
                if "FAILED" not in result:
                    told, notified_at = rep["failing"], now
            else:
                print("discord: no webhook configured (DISCORD_WEBHOOK_URL); alert NOT sent")
        sd.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({"failing": told, "notified_at": notified_at,
                                          "checked_at": now}), encoding="utf-8")

    return 1 if rep["failing"] else 0


if __name__ == "__main__":
    sys.exit(main())
