#!/usr/bin/env python3
"""Run the Python test suite and ratchet it: fail on NEW failures, not old ones.

Why this exists
---------------
The `python-tests` job in `.github/workflows/merge-gate.yml` was a required
status check on `main` that could not fail:

    find . -name 'test_*.py' ... | head -20 | xargs pytest --tb=short -q || true

`head -20` handed pytest at most 20 of the repo's 264 test files, chosen by
filesystem order (which puts `.claude/hooks/`, `.minimax/` and
`CATACLYSM_STUDIOS_INC/` first, so the service tests mostly never ran), and
`|| true` discarded the exit code. A representative run reported *pass* on
`collected 455 items / 4 errors / 2 skipped` — zero tests executed.

Removing `|| true` alone would turn `main` red across 264 files at once, and the
honest response to a wall of red is to revert the gate. So this follows the same
ratchet the repo already uses for command anchors, Dockerfile paths and
composes: record today's failures as a baseline, then fail the build on anything
NEW, and on anything baselined that has since been FIXED (a stale entry), so the
count can only go down.

Baselined is not approved. Every entry is a real failing test or a module that
cannot even be imported.

Usage
-----
    python pmoves/tools/pytest_ratchet.py                  # gate (CI)
    python pmoves/tools/pytest_ratchet.py --write-baseline # re-record
    python pmoves/tools/pytest_ratchet.py --json           # machine-readable
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
PMOVES = REPO_ROOT / "pmoves"
BASELINE = PMOVES / "configs" / "pytest_ratchet" / "_known_failures.yaml"

# Per-group wall clock. A gate has to be bounded: some suites reach for a live
# service and block until their own timeout, and one of those must not be able to
# eat the job budget. A group that exceeds this is recorded as a finding, so a
# hang is visible and ratchetable instead of being an infrastructure mystery.
GROUP_TIMEOUT_SECONDS = int(os.environ.get("PYTEST_RATCHET_GROUP_TIMEOUT", "120"))

# Groups are further chunked so that one hang hides as little as possible. The
# pmoves/tests group alone holds 88 files; when it timed out, every result in it
# collapsed into a single "no report" entry and real findings inside it -- such
# as the hyphen-in-import-path syntax error in test_issue_triage.py -- were
# invisible. Chunking does not change semantics: the same conftest still
# applies to each file.
CHUNK_SIZE = int(os.environ.get("PYTEST_RATCHET_CHUNK_SIZE", "20"))

# When a chunk times out, pytest is killed before it writes its JUnit report, so
# EVERY result in that chunk is lost -- passes and failures alike, not just the
# hang. Measured 2026-08-19: `pmoves/tests [1]` timed out on every run on record,
# and the 20 files inside it included 66 failures in test_docker_hardening.py and
# 25 in test_gateway_agent_integration.py that had never once been reported. The
# baseline recorded the silence; it could not record what the silence contained.
#
# So a timed-out chunk is now re-run one file at a time. Only the file that
# actually hangs stays unmeasured; the other 19 report normally. The cost is paid
# only when a chunk times out, and is bounded by FALLBACK_BUDGET_SECONDS so a
# chunk full of hangs cannot eat the job.
FALLBACK_FILE_TIMEOUT = int(os.environ.get("PYTEST_RATCHET_FILE_TIMEOUT", "60"))
FALLBACK_BUDGET_SECONDS = int(os.environ.get("PYTEST_RATCHET_FALLBACK_BUDGET", "600"))

# Declared-slow files: repo-relative path -> EXTRA seconds. Sibling of the
# baseline, same directory, same dependency-free parse.
#
# The budget model above used FILE COUNT as a proxy for COST, and a file that
# is legitimately slow does not fit that proxy: it was killed, and reported as
# BROKEN rather than as slow. This config says which files declare themselves
# slow, and by how much. See the file's own header for the full story.
SLOW_FILES = PMOVES / "configs" / "pytest_ratchet" / "_slow_files.yaml"

# Mirrors the workflow's original discovery exactly, minus the `head -20` cap.
# Kept identical on purpose: this change removes a cap and adds a ratchet, it
# does not silently redefine which tests are in scope.
#
# `.claude` is excluded for a reason that only bites OFF CI: git worktrees live
# under `.claude/worktrees/`, each a full copy of the repo. In CI's fresh
# checkout there are none, so this changes nothing there. On a developer machine
# with worktrees checked out, discovery went from 29 groups to 427 — every test
# file counted once per worktree. That matters because the gate's own failure
# message instructs you to run `make -C pmoves python-tests-baseline`, and doing
# so from a machine with worktrees would have written a baseline full of
# duplicated, worktree-scoped keys that CI can never reproduce. The documented
# recovery command has to be safe to actually run.
EXCLUDE_PARTS = (
    "venv",
    "node_modules",
    ".git",
    "__pycache__",
    "site-packages",
    ".claude",
)


def discover_test_files() -> List[Path]:
    """Every `test_*.py` in the parent repo, excluding vendored trees.

    In CI `actions/checkout` runs with `submodules: false`, so submodule
    directories are empty and contribute nothing here.
    """
    found: List[Path] = []
    for p in REPO_ROOT.rglob("test_*.py"):
        rel = p.relative_to(REPO_ROOT)
        if any(part in EXCLUDE_PARTS for part in rel.parts):
            continue
        found.append(rel)
    return sorted(found)


def _as_text(value) -> str:
    """Decode a subprocess stream that may be str, bytes, or None."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def group_files(files: List[Path]) -> Dict[str, List[Path]]:
    """Group tests by their nearest ancestor `conftest.py` directory.

    Runs are per-group rather than one session over all 264 files because a
    conftest that cannot be imported aborts the entire session --
    `--continue-on-collection-errors` does not cover conftest import failures.
    One service with a missing dependency would otherwise hide every other
    test in the repo, which is the exact failure mode this gate exists to end.
    Grouping also keeps two conftests from colliding in one plugin registry.
    """
    groups: Dict[str, List[Path]] = {}
    for f in files:
        anchor = f.parent
        probe = f.parent
        while True:
            if (REPO_ROOT / probe / "conftest.py").is_file():
                anchor = probe
                break
            if probe == Path(".") or probe.parent == probe:
                break
            probe = probe.parent
        groups.setdefault(anchor.as_posix(), []).append(f)

    chunked: Dict[str, List[Path]] = {}
    for name, gfiles in groups.items():
        if len(gfiles) <= CHUNK_SIZE:
            chunked[name] = gfiles
            continue
        for i in range(0, len(gfiles), CHUNK_SIZE):
            part = i // CHUNK_SIZE + 1
            chunked[f"{name} [{part}]"] = gfiles[i:i + CHUNK_SIZE]
    return chunked


# ── declared-slow files: the budget model's escape hatch ──────────────────
#
# A budget measured in FILE COUNT is not a budget measured in COST. A chunk
# of up to CHUNK_SIZE files gets GROUP_TIMEOUT_SECONDS of wall clock, and a
# file re-run in isolation gets FALLBACK_FILE_TIMEOUT. Nothing in that model
# could say "this one file is legitimately expensive", so a healthy but slow
# file was killed and then REPORTED AS BROKEN -- the exact inversion this
# gate exists to prevent.
#
# `_slow_files.yaml` names those files and says how much extra wall clock
# each one gets. It is a sibling of the baseline, it is parsed by hand (no
# pyyaml, same as _known_failures.yaml), and a MISSING FILE IS AN EMPTY
# ALLOWANCE rather than an error: an optional config must not be able to
# break the gate.

# A `path: seconds` entry, with an optional trailing `# reason`.
_SLOW_ENTRY_RE = re.compile(
    r"^(?P<key>[^:#\s][^:]*):\s*(?P<seconds>\d+)\s*(?:#\s*(?P<inline>.*))?$"
)


def load_slow_file_entries(
        path: Optional[Path] = None) -> Dict[str, Tuple[int, str]]:
    """Parse the declared-slow config: path -> (extra seconds, reason).

    Hand-parsed on purpose: the runner does not depend on pyyaml, and neither
    does the file it reads. A missing file is an empty mapping, never an
    error.
    """
    cfg = SLOW_FILES if path is None else Path(path)
    if not cfg.is_file():
        return {}
    seconds_by_key: Dict[str, int] = {}
    reasons: Dict[str, List[str]] = {}
    current: Optional[str] = None
    in_block = False
    for raw in cfg.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            # A reason line, belonging to the entry above it.
            if current is not None:
                reasons[current].append(stripped.lstrip("#").strip())
            continue
        if not raw[:1].isspace():
            # A top-level key. `slow_files:` opens the block that is read.
            in_block = stripped.split(":", 1)[0].strip() == "slow_files"
            current = None
            continue
        if not in_block:
            continue
        match = _SLOW_ENTRY_RE.match(stripped)
        if not match:
            # A line INSIDE the block that does not parse is a budget-owning
            # line, not prose: a typo'd path, "600s" instead of "600", a
            # mis-nested entry. Skipping it quietly would silently strip the
            # file's allowance, and CI would then report that file as BROKEN
            # with LESS signal than before. Say so, and quote the raw line.
            sys.stderr.write(
                "--- slow-files config: unparseable entry, IGNORED: %s%s"
                % (stripped, chr(10)))
            continue
        key = match.group("key").strip().strip('"').strip("'")
        extra = int(match.group("seconds"))
        if not key or extra <= 0:
            continue
        seconds_by_key[key] = extra
        reasons[key] = []
        current = key
        inline = (match.group("inline") or "").strip()
        if inline:
            reasons[key].append(inline)
    return {
        key: (seconds_by_key[key], " ".join(reasons.get(key, [])).strip())
        for key in seconds_by_key
    }


def load_slow_file_allowances(path: Optional[Path] = None) -> Dict[str, int]:
    """Repo-relative path -> EXTRA seconds allowed for that file."""
    return {key: value[0] for key, value in load_slow_file_entries(path).items()}


def _config_key(file) -> str:
    """The repo-relative, forward-slash key a config entry is written under."""
    return Path(file).as_posix()


def chunk_timeout_seconds(files, allowances: Optional[Dict[str, int]] = None) -> int:
    """Wall clock for ONE chunk: the group default plus every allowance in it.

    Pure, so the budget model itself can be asserted. A chunk with no
    declared-slow file gets EXACTLY GROUP_TIMEOUT_SECONDS -- the default path
    is unchanged, and hang detection for every other file is untouched.
    """
    allow = load_slow_file_allowances() if allowances is None else allowances
    return GROUP_TIMEOUT_SECONDS + sum(
        allow.get(_config_key(f), 0) for f in files
    )


def file_timeout_seconds(file, allowances: Optional[Dict[str, int]] = None) -> int:
    """Wall clock for ONE file in the isolation pass: the default plus its own.

    Pure, so the budget model itself can be asserted. A file with no
    allowance gets EXACTLY FALLBACK_FILE_TIMEOUT.
    """
    allow = load_slow_file_allowances() if allowances is None else allowances
    return FALLBACK_FILE_TIMEOUT + allow.get(_config_key(file), 0)


def fallback_budget_seconds(files, allowances: Optional[Dict[str, int]] = None) -> int:
    """Wall clock for the WHOLE isolation pass: the default plus the chunk's.

    THE ESCAPE HATCH MUST NOT HAVE A TRAPDOOR. The per-file budget is
    ``FALLBACK_FILE_TIMEOUT + allowance``, so ONE declared-slow file can
    legally consume more than the flat pass budget on its own. A pass that
    still counted in the old currency could exhaust its budget BEFORE
    reaching that file -- and the "fallback budget exhausted" path then
    re-declared the very file the allowance exists to defend as BROKEN,
    with less signal than before.

    So the pass budget is allowance-aware too: a declared-slow file can never
    be priced out of the very pass its own allowance enlarged.

    Pure, so the budget model itself can be asserted. A chunk with no
    declared-slow file gets EXACTLY FALLBACK_BUDGET_SECONDS.
    """
    allow = load_slow_file_allowances() if allowances is None else allowances
    return FALLBACK_BUDGET_SECONDS + sum(
        allow.get(_config_key(f), 0) for f in files
    )


def run_pytest(files: List[Path], junit: Path,
                timeout: Optional[int] = None) -> tuple[int, str]:
    """Run pytest over `files`, collecting results into a JUnit XML report.

    `--continue-on-collection-errors` matters: without it a single unimportable
    module aborts the whole run, which is how 4 collection errors were able to
    hide 455 collected tests.

    With no explicit `timeout`, the run gets the CHUNK budget for the files it
    was handed: GROUP_TIMEOUT_SECONDS plus the declared allowances of those
    files. A chunk holding a declared-slow file is therefore not killed
    before that file can report; a chunk holding no allowance gets exactly
    the old GROUP_TIMEOUT_SECONDS.
    """
    effective_timeout = chunk_timeout_seconds(files) if timeout is None else timeout
    cmd = [
        sys.executable, "-m", "pytest",
        # Every option is set explicitly rather than inherited from whichever
        # config file pytest happens to discover. Passing files from the repo
        # root moves rootdir off pmoves/, so pmoves/pyproject.toml's
        # [tool.pytest.ini_options] may not apply at all -- and silently losing
        # import-mode/asyncio-mode is the kind of environment-dependence this
        # gate exists to stop.
        "-o", "addopts=",              # drop inherited -v/--tb/--strict-markers
        "-o", "asyncio_mode=auto",     # pmoves tests rely on this
        # Two different tests/conftest.py both resolved to the module name
        # "tests.conftest" and pytest aborted the whole session with
        # "Plugin already registered under a different name". Considering
        # namespace packages derives the module name from the full path.
        "-o", "consider_namespace_packages=true",
        "--import-mode=importlib",     # 264 files across the repo share basenames;
                                       # prepend-mode makes those a hard error
        "--continue-on-collection-errors",
        "-p", "no:cacheprovider",
        f"--junit-xml={junit}",
        "--tb=no", "-q",
        *[str(f) for f in files],
    ]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    # PYTEST_ADDOPTS is read by pytest on top of the command line, and `-o
    # addopts=` does not clear it. `-x`/`--maxfail` would stop the run early
    # (exit 1, a partial report), and `-k`/`-m`/`--deselect` would shrink it
    # with no trace in the report. Neither is the gate's to inherit.
    env.pop("PYTEST_ADDOPTS", None)
    # Same reasoning for colour. PY_COLORS=1 / FORCE_COLOR=1 in the caller's
    # shell makes pytest prefix its red banners with ESC[31m, and the output
    # the banner check reads is then not the output it was written against.
    # pytest reads PY_COLORS before FORCE_COLOR, so "0" wins over both.
    env["PY_COLORS"] = "0"
    try:
        proc = subprocess.run(cmd, cwd=REPO_ROOT, env=env, text=True,
                              capture_output=True,
                              timeout=effective_timeout)
    except subprocess.TimeoutExpired as exc:
        # subprocess returns TimeoutExpired.stdout/.stderr as raw bytes on some
        # platforms even with text=True, so each is decoded on its own rather
        # than concatenated first (that raised "can't concat str to bytes" on
        # Linux CI while being fine locally on Windows).
        partial = _as_text(exc.stdout) + _as_text(exc.stderr)
        return -1, f"TIMEOUT after {effective_timeout}s{chr(10)}{partial}"
    # Pytest output is returned, never written to stdout: stdout carries only
    # this tool's report (and --json must stay parseable). Callers surface it
    # on stderr for groups that actually failed to produce a report.
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def parse_junit(junit: Path) -> List[dict]:
    """Extract failures and collection errors from the JUnit report.

    JUnit XML is used rather than scraping the terminal summary because the
    attribute set is stable across pytest versions; the summary format is not.
    """
    if not junit.is_file():
        return []
    findings: List[dict] = []
    root = ET.parse(junit).getroot()
    for case in root.iter("testcase"):
        kind = None
        detail = ""
        for child in case:
            if child.tag == "failure":
                kind = "FAIL"
            elif child.tag == "error":
                kind = "ERROR"
            else:
                continue
            detail = (child.get("message") or "").strip().splitlines()[0][:160] \
                if child.get("message") else ""
            break
        if kind is None:
            continue
        # classname first: it is a dotted module path, so it carries no OS path
        # separator and a baseline recorded on Linux CI matches a local Windows
        # run. `file` is the fallback for collection errors with no classname.
        where = case.get("classname") or case.get("file") or ""
        name = case.get("name") or "<unknown>"
        if not where:
            # A collection error has no classname; pytest puts the module's
            # dotted path in `name`. Move it to `where` so the baseline reads as
            # "this module cannot be imported" rather than "<unknown>".
            where, name = name, "<collection-error>"
        findings.append({
            "kind": kind,
            "where": where.replace(chr(92), "/"),
            "name": name,
            "detail": detail,
        })
    return findings


def _key(f: dict) -> str:
    """`KIND|path|test-name` — same shape as the other ratchets in this repo.

    The failure *message* is deliberately excluded: it changes with library
    versions and would churn the baseline without the set of broken things
    having changed.
    """
    return f"{f['kind']}|{f['where']}|{f['name']}"


def load_baseline() -> Set[str]:
    if not BASELINE.is_file():
        return set()
    keys: Set[str] = set()
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("- "):
            keys.add(line[2:].strip().strip('"'))
    return keys


def write_baseline(findings: List[dict]) -> None:
    BASELINE.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Baselined Python test failures — pytest_ratchet.py",
        "#",
        "# Each entry is a test that FAILS or a module that cannot be imported,",
        "# as of the day the gate was made capable of failing. They are recorded",
        "# so `python-tests` can be enforced today without turning main red in a",
        "# single step. They are NOT approved, and none of them is 'expected'.",
        "#",
        "# The list may shrink and must never silently grow. Removing an entry is",
        "# the goal; adding one should require saying why in the PR.",
        "#",
        "# Regenerate: make -C pmoves python-tests-baseline",
        "known_failures:",
    ]
    for k in sorted({_key(f) for f in findings}):
        lines.append(f'  - "{k}"')
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")


# pytest's ExitCode.INTERNAL_ERROR. Raised for an exception that escapes the
# session itself -- the one that matters here is SystemExit during COLLECTION:
# a `test_*.py` that is really a CLI script and calls `sys.exit(1)` at import
# when a dependency is missing. `--continue-on-collection-errors` does not cover
# it (it is not a collection error, it is the interpreter being told to stop).
# pytest still writes the JUnit report on the way out, holding ONLY what was
# collected before the abort, so the report is partial and looks complete.
#
# MEASURED 2026-11-25 (Merge Gate python-tests, run 45044058125):
# pmoves/tools/test_all_tts_engines.py did exactly this to chunk `pmoves [4]`.
# Every test in that 20-file chunk was unmeasured on every run on record, and
# when a new test file elsewhere shifted the chunk boundary, 11 baselined
# semantic-cache errors moved INTO the aborted chunk and this tool reported
# them as STALE -- "fixed" -- with the recommended remedy being to drop them.
# A partial report after exit 3 is therefore never taken at face value.
PYTEST_INTERNAL_ERROR = 3

# Exit 3 is not the only way a session ends early with a report on disk. A test
# calling `pytest.exit(returncode=0)` (or 1) mid-session, and a KeyboardInterrupt
# (exit 2, "Interrupted"), both make pytest write a JUnit report holding only
# what ran before the stop -- and exit 0/1 is what a COMPLETE run returns too.
# So trust is an ALLOWLIST: a report is read at face value only when the exit
# code is one a completed session gives AND pytest printed no abort banner,
# because pytest.exit() can pick any return code. Everything else that is not a
# timeout takes the abort path above: isolated per file, the aborting file
# recorded as an `<internal-error>` finding, never read as passing.
#
# A module-level pytest.exit() is NOT an abort under
# --continue-on-collection-errors: pytest reports it as a collection error of
# that one module and the rest of the session runs, with no banner.
COMPLETE_EXIT_CODES = frozenset({0, 1, 5})   # passed / tests failed / none collected
PYTEST_INTERRUPTED = 2
# A usage error -- which is also what an unimportable conftest gives -- fails
# the same way for every file, so isolating it per file would learn nothing.
PYTEST_USAGE_ERROR = 4
# What an abort banner IS, from pytest's own source -- verified against pytest
# 9.2.0 (CI installs pytest UNPINNED; the real-pytest tests in
# test_pytest_ratchet.py are what detect drift in a later release). Every `!` banner is one call, `TerminalWriter.sep("!", title)`
# (`_pytest/_io/terminalwriter.py`), from one of four sites in
# `_pytest/terminal.py`: `session.shouldfail` (maxfail's "stopping after N
# failures", or ANY text a plugin sets), `session.shouldstop`, the
# KeyboardInterrupt / pytest.exit() report, and --collect-only's "collection
# failures" (never used here). sep() builds
#
#     N    = max((fullwidth - len(title) - 2) // 2, 1)
#     line = "!" * N + " " + title + " " + "!" * N      [+ "!" if it still fits]
#
# so the trailing fill is N or N+1 bangs, never zero, even for a title wider
# than the terminal (N is floored at 1 and the extra bang no longer fits).
# fullwidth is $COLUMNS, else 80 for a pipe (anything under 40 also becomes
# 80), minus 1 on Windows. That is why the bang count is never a minimum: a
# `pytest.exit()` reason of 50+ characters prints two leading bangs at 80
# columns, and 52+ prints ONE (on Windows, where sep() subtracts 1, 51 already
# prints one). A `!{3,}` pattern read that run's partial report as complete.
#
# Matching the banner by SHAPE rather than by keyword, because the keywords
# were incomplete: a plugin that sets `session.shouldfail = "<anything>"` stops
# the session with exit 1 and a partial report, and its banner names none of
# Exit / KeyboardInterrupt / Interrupted / "stopping after".
#
# NOT "trailing bangs on the same line". The title is written raw, so a
# multi-line reason -- `pytest.exit("a\nb", returncode=0)` -- puts the opening
# fill on the FIRST physical line and the closing fill on the LAST. Measured:
# rc 0, first line `!!!!!!!!!!!!!!!! _pytest.outcomes.Exit: first line` with no
# trailing bang. A same-line anchor reads that partial report as COMPLETE. So
# an opening line is paired with a closing fill of N or N+1 bangs on the same
# line or on any later line.
#
# The cost of that pairing is the one false positive it keeps: a non-pytest
# line that starts with `! ` followed, somewhere later, by a line ending in
# ` !` or ` !!`. That fails CLOSED (the chunk is isolated; a spurious red, never
# a false pass). A lone `! note: Interrupted handler registered` is no longer
# matched, which the old keyword pattern did.
#
# ANSI colour is stripped first. maxfail's and shouldfail's banners are written
# `red=True`; with PY_COLORS=1 or FORCE_COLOR=1 inherited from the caller's
# shell they begin with ESC[31m, and a `^!` anchor misses them. run_pytest()
# also pins PY_COLORS=0, so this is a second wall, not the only one.
#
# One abort draws NO rule at all. A pytest.exit() raised from
# pytest_sessionfinish (or before the session starts) is caught in
# `_pytest/main.py` wrap_session, which writes `f"{type(exc).__name__}: {exc}"`
# -- i.e. `Exit: <reason>` -- straight to STDERR (main.py:346, :357, :373 in
# 9.2.0) and returns the exit's own code. Measured: a conftest that sets
# maxfail=1 and exits from a trylast sessionfinish hook gives rc 1, one of
# three cases in the report, no `!` rule, and `Exit: late` on stderr. The
# terminal summary that would have drawn maxfail's banner never runs. Only
# `Exit` is ever written there; run_pytest() returns stdout + stderr, so the
# line is visible here.
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_RULE_OPEN = re.compile(r"(!+) ")
_RULE_CLOSE = re.compile(r" (!+)$")
_WRAP_SESSION_EXIT = "Exit: "


def abort_banners(output: str) -> List[str]:
    """Every abort banner in pytest's output, first physical line of each.

    An `INTERNALERROR>` line, an `Exit: ` line (wrap_session's stderr report),
    or a `!` rule as TerminalWriter.sep() draws it: an opening run of N bangs
    and a space at the start of a line, closed by a space and N or N+1 bangs
    at the end of that line or a later one.

    One backward pass: `after` holds the closing-run lengths of every line
    below the current one, so pairing is a set lookup rather than a rescan.
    """
    lines = _ANSI_ESCAPE.sub("", output or "").split(chr(10))
    banners: List[str] = []
    after: Set[int] = set()
    for line in reversed(lines):
        closed = _RULE_CLOSE.search(line)
        if line.startswith(("INTERNALERROR>", _WRAP_SESSION_EXIT)):
            banners.append(line)
        else:
            opened = _RULE_OPEN.match(line)
            if opened:
                n = len(opened.group(1))
                same_line = _RULE_CLOSE.search(line, opened.end())
                if (same_line and len(same_line.group(1)) in (n, n + 1)) \
                        or n in after or n + 1 in after:
                    banners.append(line)
        if closed:
            after.add(len(closed.group(1)))
    banners.reverse()
    return banners


def report_is_complete(junit: Path, rc: int, output: str) -> bool:
    """True only for a report written by a session that ran to completion."""
    return (junit.is_file() and rc in COMPLETE_EXIT_CODES
            and not abort_banners(output))


def session_aborted(junit: Path, rc: int, output: str) -> bool:
    """True for a session that stopped early rather than failing to start.

    Exit 3 (INTERNALERROR) and exit 2 (interrupted) always count. So does an
    abort banner under any exit code, and a report on disk under an exit code a
    completed session does not give. A timeout is not an abort (it has its own
    path), and neither is a usage error (the conftest/plugin failing for every
    file alike).
    """
    if rc in (-1, PYTEST_USAGE_ERROR):
        return False
    if rc in (PYTEST_INTERNAL_ERROR, PYTEST_INTERRUPTED):
        return True
    if abort_banners(output):
        return True
    return junit.is_file() and rc not in COMPLETE_EXIT_CODES


def _internal_error_finding(path: Path, output: str,
                            rc: int = PYTEST_INTERNAL_ERROR) -> dict:
    """The abort itself, as a finding: visible, keyed on the file, ratchetable."""
    lines = [ln for ln in output.strip().splitlines() if ln.strip()]
    fallback = ("pytest exited 3 (INTERNALERROR)" if rc == PYTEST_INTERNAL_ERROR
                else "pytest session aborted (exit %d)" % rc)
    # Prefer the abort banner itself: after a pytest.exit() the last line is
    # the summary ("1 passed in 0.1s"), which says nothing about the stop.
    banners = abort_banners(output)
    detail = (banners[-1].strip() if banners
              else lines[-1].strip() if lines else fallback)
    return {
        "kind": "ERROR",
        "where": str(path).replace(chr(92), "/"),
        "name": "<internal-error>",
        "detail": detail[:160],
    }


def run_chunk_with_fallback(group: str, gfiles: List[Path], tmp: Path,
                            index: int) -> tuple[List[dict], List[str]]:
    """Run a group; if it is lost, re-run it one file at a time.

    Returns (findings, dead_labels). `dead_labels` names whatever stayed
    unmeasured -- the whole group if the fallback could not run, or the specific
    files that hang.

    A chunk is LOST two ways. A timed-out chunk is killed before pytest writes
    its JUnit report, so treating the timeout as one opaque "no report" discards
    every result in the chunk. A chunk that pytest aborts -- INTERNALERROR
    (exit 3), an interrupt (exit 2), or pytest.exit() under any code, 0
    included (see session_aborted) -- DOES get a report, but a partial one,
    and reading it as complete turns every test after the stop into a silent
    pass. Isolating per file narrows
    either loss to the file that actually hangs or aborts; an aborting file is
    recorded as an `<internal-error>` finding rather than as nothing.

    The per-file budget is FALLBACK_FILE_TIMEOUT plus the file's own declared
    allowance, so a file that is merely SLOW is measured in the isolation pass
    too, and not lost there as well.
    """
    junit = tmp / f"report-{index}.xml"
    rc, output = run_pytest(gfiles, junit)
    # Trusted only when the session ran to completion: an allowed exit code AND
    # no abort banner. A partial report from pytest.exit() or an interrupt
    # returns 0/1/2 with a report on disk, and used to be read as the whole
    # chunk. See COMPLETE_EXIT_CODES.
    if report_is_complete(junit, rc, output):
        return parse_junit(junit), []
    aborted_session = session_aborted(junit, rc, output)

    if aborted_session and len(gfiles) <= 1:
        # Nothing left to split. Keep whatever the partial report holds and
        # record the abort against the file, so it cannot read as passing.
        sys.stderr.write("--- %s aborted pytest (exit %d) ---%s%s%s" % (
            group, rc, chr(10), output[-1500:], chr(10)))
        return parse_junit(junit) + [
            _internal_error_finding(gfiles[0], output, rc)], []

    if not (rc == -1 or aborted_session) or len(gfiles) <= 1:
        # Not a timeout or an abort (unimportable conftest, usage error, crash),
        # or nothing left to split. Per-file isolation cannot help either case.
        sys.stderr.write("--- no report for %s (exit %d) ---%s%s%s" % (
            group, rc, chr(10), output[-1500:], chr(10)))
        return [], [group]

    # The pass budget is allowance-aware: see fallback_budget_seconds(). A
    # declared-slow file can consume more than the flat default on its own,
    # so the pass must be able to afford it.
    pass_budget = fallback_budget_seconds(gfiles)
    reason = "timed out" if rc == -1 else "aborted pytest (exit %d)" % rc
    sys.stderr.write(
        "--- %s %s; isolating %d files (budget %ds) ---%s" % (
            group, reason, len(gfiles), pass_budget, chr(10)))

    findings: List[dict] = []
    dead: List[str] = []
    aborted: List[str] = []
    spent = 0.0
    for j, f in enumerate(gfiles):
        if spent >= pass_budget:
            # Honest about what was NOT measured. Silently stopping here would
            # reintroduce the defect this function exists to fix.
            remaining = [str(x).replace(chr(92), "/") for x in gfiles[j:]]
            sys.stderr.write(
                "--- fallback budget exhausted; %d files unmeasured ---%s" % (
                    len(remaining), chr(10)))
            dead.extend(remaining)
            break
        sub = tmp / f"report-{index}-{j}.xml"
        start = time.monotonic()
        frc, foutput = run_pytest([f], sub, timeout=file_timeout_seconds(f))
        spent += time.monotonic() - start
        label = str(f).replace(chr(92), "/")
        if sub.is_file():
            findings.extend(parse_junit(sub))
        if session_aborted(sub, frc, foutput):
            # The report (if any) holds what was collected before the abort;
            # the abort itself is the finding. Not a dead label: we know
            # exactly which file did it and why.
            sys.stderr.write("---   %s aborted pytest (exit %d) ---%s%s%s" % (
                label, frc, chr(10), foutput[-600:], chr(10)))
            findings.append(_internal_error_finding(f, foutput, frc))
            aborted.append(label)
            continue
        if report_is_complete(sub, frc, foutput):
            continue
        sys.stderr.write("---   no report for %s (exit %d) ---%s%s%s" % (
            label, frc, chr(10), foutput[-600:], chr(10)))
        dead.append(label)
    if len(gfiles) > 1 and len(aborted) == len(gfiles):
        # EVERY file aborts alone: that is not one file's sys.exit, it is the
        # session itself (a conftest or plugin hook raising). Per-file findings
        # would key the same breakage N ways and churn the baseline; the group
        # is reported once, the same way an unimportable conftest is.
        sys.stderr.write(
            "--- every file in %s aborts pytest alone; reporting the group ---%s" % (
                group, chr(10)))
        return [], [group]
    return findings, dead


def _module_parts(text: str) -> List[str]:
    """`a/b/test_x.py` and `a.b.test_x` both -> ["a", "b", "test_x"]."""
    text = text.replace(chr(92), "/").removesuffix(".py")
    return [p for p in text.replace("/", ".").split(".") if p]


def _path_inside(path: str, unit: str) -> bool:
    """`path` is the unit itself, or a file under the unit's directory."""
    path = path.replace(chr(92), "/")
    unit = unit.replace(chr(92), "/").rstrip("/")
    return path == unit or path.startswith(unit + "/")


def key_files(key: str, files) -> List[str]:
    """Every DISCOVERED test file the key could have come from.

    Keys come in two shapes. Harness and abort keys carry a repo-relative path
    (`ERROR|pmoves/tools/x.py|<internal-error>`, or a directory for a group's
    harness key): that resolves to the discovered files at or under it. Test
    keys carry pytest's dotted classname, relative to the ROOTDIR rather than
    the repo root (`services.semantic-cache.tests.test_cache.TestX` for
    `pmoves/services/semantic-cache/tests/test_cache.py`), optionally followed
    by class names. So a file is a candidate when some trailing run of its
    path parts, ending at the module name, is a prefix of the key's parts.
    Matching is on whole parts: `test_cache` never matches `test_cache_extra`.

    Only discovered files count, for both shapes: a key whose file is gone
    resolves to nothing.
    """
    parts = key.split("|")
    where = parts[1] if len(parts) >= 3 else key
    posix = [Path(f).as_posix() for f in files]
    if "/" in where:
        return [f for f in posix if _path_inside(f, where)]
    w = _module_parts(where)
    found: List[str] = []
    for f in posix:
        p = _module_parts(f)
        for start in range(len(p)):
            tail = p[start:]
            if w[:len(tail)] == tail:
                found.append(f)
                break
    return found


def split_stale(candidates, dead_files, files) -> Tuple[List[str], List[str]]:
    """(stale, withheld): baselined keys that did not occur, split by whether a
    unit that produced no report could be what hid them.

    `dead_files` is the set of test files that sat in a unit with no report --
    a dead chunk contributes ITS OWN file list, never its group directory
    (`pmoves [4]` is 20 files, not all of `pmoves/`).

    Withheld is a fail-OPEN direction -- a withheld key is not called stale --
    so it is kept narrow. A key is withheld only when it resolves to at least
    one discovered file AND every file it could resolve to is a dead file. An
    ambiguous key (one candidate dead, one not) is stale, and so is a key that
    resolves to no discovered file at all, path-shaped or dotted (the test
    file is gone, so the entry really is obsolete).
    """
    dead = {Path(f).as_posix() for f in dead_files}
    stale: List[str] = []
    withheld: List[str] = []
    for k in sorted(candidates):
        homes = key_files(k, files) if dead else []
        hidden = bool(homes) and all(h in dead for h in homes)
        (withheld if hidden else stale).append(k)
    return stale, withheld


# The --json envelope. Three paths print a document -- the gate report, the
# no-test-files error, and --write-baseline -- and they carry different
# payloads. Every one also carries `kind` (which of the three it is) and `rc`
# (the exit code this process returns), so a consumer branches on `kind`
# instead of probing for keys. Additive: every key a document had before is
# still there, unchanged.
JSON_KINDS = ("report", "error", "baseline_written")


def _emit_json(kind: str, rc: int, payload: dict) -> None:
    """Print THE one JSON document for this run on stdout."""
    if kind not in JSON_KINDS:
        raise ValueError(f"unknown --json kind: {kind!r}")
    print(json.dumps({"kind": kind, "rc": rc, **payload}, indent=2))


def _asked_for_json(argv: List[str]) -> bool:
    """Whether argv requests --json, by argparse's own rule (a unique prefix
    of a long option counts), WITHOUT parsing -- so it can be answered on the
    very path where parsing failed."""
    opts = [a.split("=", 1)[0] for a in argv]     # `--json=x` still asked
    return any(o == "--json" or (len(o) > 2 and "--json".startswith(o))
               for o in opts)


def main() -> int:
    """--json promises exactly one JSON document on stdout on EVERY path. The
    gate's own paths keep it in _run(); this wrapper keeps it on the two paths
    that never reach them -- an argument error, and an uncaught exception.
    Either becomes `kind: "error"`, rc 2, with the detail on stderr as before.
    `--help` is the one exception: it is an explicit request for prose."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    argv = sys.argv[1:]
    want_json = _asked_for_json(argv)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-baseline", action="store_true")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        # argparse has already written its usage error to stderr.
        if not want_json or exc.code in (0, None):
            raise
        _emit_json("error", 2, {"error": "invalid arguments: " + " ".join(argv)})
        return 2
    try:
        return _run(args)
    except Exception as exc:
        if not args.json:
            raise
        import traceback
        traceback.print_exc(file=sys.stderr)
        _emit_json("error", 2, {"error": f"{type(exc).__name__}: {exc}"})
        return 2


def _run(args) -> int:
    files = discover_test_files()
    if not files:
        print("ERROR: no test_*.py discovered — wrong repo root?", file=sys.stderr)
        if args.json:
            # --json promises exactly one JSON document on stdout, on EVERY
            # path. An empty stdout is not a document; a consumer would choke.
            _emit_json("error", 2, {
                "test_files": 0,
                "error": "no test files discovered",
            })
        return 2

    groups = group_files(files)
    findings: List[dict] = []
    dead_groups = 0
    # Units with no report, by their OWN label (a chunk keeps its "[4]"), and
    # the files each one held. The stale check is narrowed by FILE, so a dead
    # chunk withholds keys from its own 20 files only, not its whole group.
    no_report_units: List[str] = []
    dead_files: Set[str] = set()
    with tempfile.TemporaryDirectory() as tmp:
        for i, (group, gfiles) in enumerate(sorted(groups.items()), 1):
            sys.stderr.write("[%d/%d] %s (%d files)%s" % (i, len(groups), group, len(gfiles), chr(10)))
            gfindings, dead = run_chunk_with_fallback(group, gfiles, Path(tmp), i)
            findings.extend(gfindings)
            for label in dead:
                # pytest never wrote a report for this unit: a conftest that
                # cannot be imported, a usage error, a crash, or a hang that
                # survived per-file isolation. Recorded as a finding so it is
                # visible and ratchetable, rather than being mistaken for
                # "no failures here".
                dead_groups += 1
                if label not in no_report_units:
                    no_report_units.append(label)
                scope = gfiles if label == group else [Path(label)]
                dead_files.update(Path(f).as_posix() for f in scope)
                findings.append({
                    "kind": "ERROR",
                    # Chunk suffix stripped: "[2]" is a positional label, so
                    # keying on it would churn the baseline every time a test
                    # file is added anywhere earlier in the group. A per-file
                    # label carries no such suffix and needs no stripping --
                    # and, unlike the chunk label, it names the actual hang.
                    "where": label.split(" [")[0],
                    "name": "<pytest-harness>",
                    "detail": "pytest produced no report for this unit",
                })
    # stderr: stdout must stay pure so --json is parseable.
    sys.stderr.write("Groups run: %d%s%s" % (
        len(groups),
        (" (%d produced no report)" % dead_groups) if dead_groups else "",
        chr(10)))

    # Under --json, stdout carries exactly one JSON document; every
    # human-readable line goes to stderr.
    human = sys.stderr if args.json else sys.stdout

    if args.write_baseline:
        write_baseline(findings)
        n = len({_key(f) for f in findings})
        rel = BASELINE.relative_to(REPO_ROOT).as_posix()
        print(f"Baseline written: {n} entries -> {rel}", file=human)
        if args.json:
            _emit_json("baseline_written", 0, {"baseline_written": n, "path": rel})
        return 0

    baseline = load_baseline()
    live = {_key(f) for f in findings}
    new = [f for f in findings if _key(f) not in baseline]
    # A baselined entry that no longer occurs was FIXED. Leaving it would let
    # the same breakage return silently, which contradicts the count-only-down
    # claim this ratchet makes.
    #
    # Not trusted inside a unit that produced no report: a baselined failure in
    # that unit is missing from `live` because nothing measured it, not because
    # it was fixed, and "drop it" would re-blind the gate the moment the unit
    # reports again. Those keys are WITHHELD from the stale list -- and still
    # fail the gate, exactly as they did when they were reported stale, but
    # with the honest instruction (make the unit report) instead of "delete".
    #
    # Scoped, not blanket: CI has a baselined hang on every run on record
    # (test_voice_relay_e2e.py, Merge Gate run 46310609839, "1 produced no
    # report"). A blanket skip would switch the stale check off for the whole
    # repo, permanently.
    stale, withheld = split_stale(baseline - live, dead_files, files)
    # NARROWED, not skipped: the check runs everywhere except the dead units'
    # own files. In CI this prints on every run (the baselined hang).
    stale_check_narrowed = bool(no_report_units)

    if stale_check_narrowed:
        print(f"stale check narrowed: {len(no_report_units)} unit(s) produced no"
              f" report; {len(withheld)} withheld:", file=human)
        for label in no_report_units:
            print(f"  {label}", file=human)

    if args.json:
        rc = 1 if (new or stale or withheld) else 0
        _emit_json("report", rc, {
            "test_files": len(files),
            "total": len(findings),
            "baselined": len(findings) - len(new),
            "new": new,
            "stale_baseline": stale,
            "stale_check_narrowed": stale_check_narrowed,
            "stale_withheld": withheld,
            "no_report_units": no_report_units,
        })
        return rc

    by_kind: Dict[str, int] = {}
    for f in findings:
        by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
    print(f"Test files run: {len(files)}")
    print("Findings by kind: " + (", ".join(f"{k}={v}" for k, v in sorted(by_kind.items())) or "none"))
    print(f"Test findings: {len(findings)} total, {len(findings) - len(new)} baselined, {len(new)} new")

    if new:
        print(f"\nNEW failures — {len(new)} not in the baseline:")
        # Printed in exact baseline-key form so a deliberate re-baseline can be
        # lifted straight out of a CI log without retyping.
        for f in new[:500]:
            print(f"  {_key(f)}")
            if f["detail"]:
                print(f"        {f['detail']}")
        if len(new) > 500:
            print(f"  ... and {len(new) - 500} more (raise the cap to re-baseline)")
        print("\nFix them, or — if they are pre-existing and you are only moving them —")
        print("record them deliberately:")
        print("  make -C pmoves python-tests-baseline")

    if stale:
        print(f"\nSTALE BASELINE — {len(stale)} entr{'y' if len(stale) == 1 else 'ies'} no longer fail:")
        # Printed in FULL, deliberately unlike `new` above. The stale list is the
        # only actionable output this branch produces: `--write-baseline` cannot be
        # run anywhere but CI (discovery walks git worktrees under .claude/ and
        # populated submodules, neither of which exists in CI's checkout — a
        # developer machine reported 398 groups against CI's 29). So the operator
        # has to prune these by hand from the CI log, and truncating at 40 removed
        # exactly the information needed to do it. A list you are told to act on
        # should not be abbreviated.
        for k in stale:
            print(f"  {k}")
        print("\nThese were fixed. Drop them so the same breakage cannot return silently:")
        print("  make -C pmoves python-tests-baseline   (CI only — see note above)")

    if withheld:
        print(f"\nUNCONFIRMED — {len(withheld)} baselined entr{'y' if len(withheld) == 1 else 'ies'}"
              " did not occur, but sit inside a unit that produced no report:")
        for k in withheld:
            print(f"  {k}")
        print("\nDo NOT drop these: nothing measured them. Make the unit report"
              " (fix the hang / abort above), then re-run.")

    if not new and not stale and not withheld:
        print("PASS — no failures outside the baseline, no stale entries.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
