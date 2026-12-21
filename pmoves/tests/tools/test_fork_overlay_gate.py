"""Offline tests for pmoves/tools/fork_overlay_gate.py.

Each test builds a tiny real git repository with the shape of the 2026-12-21
wger failure: upstream deletes a module and renames model fields; a fork-only
overlay file still imports the module and reads the old fields.

The tests drive the tool through its CLI (subprocess) and assert on exit codes
and on the specific file:line findings. A stub that always exits 0, or a gate
that only intersects changed files (what agent-zero-upstream-check.yml does),
fails these assertions on behaviour -- see test_file_intersection_is_blind,
which proves the fixture is exactly that blind spot.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOL = REPO_ROOT / "pmoves" / "tools" / "fork_overlay_gate.py"

UP_INIT = ""
WEIGHT_MODELS = '''\
from django.db import models


class WeightEntry(models.Model):
    weight = models.DecimalField()
    date = models.DateField()
'''
MANAGER_MODELS_OLD = '''\
from django.db import models


class AbstractThing(models.Model):
    created = models.DateTimeField()


class WorkoutSession(AbstractThing):
    date = models.DateField()
    time_start = models.TimeField()
    time_end = models.TimeField()
    notes = models.TextField()

    def duration(self):
        return 0
'''
MANAGER_MODELS_NEW = '''\
from django.db import models


class AbstractThing(models.Model):
    created = models.DateTimeField()


class WorkoutSession(AbstractThing):
    datetime_start = models.DateTimeField()
    datetime_end = models.DateTimeField()
    notes = models.TextField()

    def duration(self):
        return 0
'''
MANAGER_PKG_INIT = "from .session import WorkoutSession\n"
CORE_OLD = '''\
def helper():
    return 1


def old_helper():
    return 2
'''
CORE_NEW = '''\
def helper():
    return 1
'''

OVERLAY_SIGNALS_BROKEN = '''\
from django.db.models.signals import post_save
from django.dispatch import receiver

from pkg.weight.models import WeightEntry
from pkg.manager.models import WorkoutSession
from pkg.core import helper, old_helper
import pkg.core as core


@receiver(post_save, sender=WorkoutSession)
def session_handler(sender, instance, created, **kwargs):
    started = instance.time_start
    when = instance.date
    note = instance.notes
    total = instance.duration()
    made = instance.created
    return started, when, note, total, made, core.old_helper()


def recent():
    return WorkoutSession.objects.filter(time_end__isnull=False).order_by("-date")
'''
OVERLAY_SIGNALS_FIXED = '''\
from django.db.models.signals import post_save
from django.dispatch import receiver

from pkg.manager.models import WorkoutSession
from pkg.core import helper
import pkg.core as core


@receiver(post_save, sender=WorkoutSession)
def session_handler(sender, instance, created, **kwargs):
    started = instance.datetime_start
    note = instance.notes
    return started, note, core.helper()


def recent():
    return WorkoutSession.objects.filter(datetime_end__isnull=False).order_by("-datetime_start")
'''


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "PATH": "/usr/bin:/bin:/usr/local/bin",
        },
    )
    return proc.stdout.strip()


def write(repo: Path, rel: str, text: str) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def commit(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-verify", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def fork(tmp_path: Path) -> dict[str, str | Path]:
    """upstream: base -> tip (deletes weight/models.py, renames fields, drops old_helper).
    hardened: base + overlay (pkg/obs/signals.py on the OLD API)."""
    repo = tmp_path / "fork"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "upstream")
    write(repo, "pkg/__init__.py", UP_INIT)
    write(repo, "pkg/weight/__init__.py", UP_INIT)
    write(repo, "pkg/weight/models.py", WEIGHT_MODELS)
    write(repo, "pkg/manager/__init__.py", UP_INIT)
    write(repo, "pkg/manager/models/__init__.py", MANAGER_PKG_INIT)
    write(repo, "pkg/manager/models/session.py", MANAGER_MODELS_OLD)
    write(repo, "pkg/core.py", CORE_OLD)
    write(repo, "README.md", "upstream\n")
    base = commit(repo, "upstream base")

    git(repo, "checkout", "-q", "-b", "hardened")
    write(repo, "pkg/obs/__init__.py", "")
    write(repo, "pkg/obs/signals.py", OVERLAY_SIGNALS_BROKEN)
    write(repo, "pkg/obs/templates/x.html", "<p></p>\n")
    hardened = commit(repo, "overlay")

    git(repo, "checkout", "-q", "upstream")
    (repo / "pkg/weight/models.py").unlink()
    write(repo, "pkg/manager/models/session.py", MANAGER_MODELS_NEW)
    write(repo, "pkg/core.py", CORE_NEW)
    write(repo, "README.md", "upstream v2\n")
    tip = commit(repo, "upstream tip")
    return {"repo": repo, "base": base, "hardened": hardened, "tip": tip}


def run_gate(repo: Path, *args: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(TOOL), "--repo", str(repo), "--json", *args],
        capture_output=True,
        text=True,
    )
    return proc.returncode, json.loads(proc.stdout)


def kinds(report: dict) -> set[tuple[str, int, str, str]]:
    return {(f["file"], f["line"], f["kind"], f["reference"]) for f in report.get("findings", [])}


SIG = "pkg/obs/signals.py"
EXPECTED_BROKEN = {
    (SIG, 4, "module-removed", "pkg.weight.models.WeightEntry"),
    (SIG, 6, "name-removed", "pkg.core.old_helper"),
    (SIG, 17, "name-removed", "pkg.core.old_helper"),  # core.old_helper() via `import pkg.core as core`
    (SIG, 12, "field-removed", "WorkoutSession.time_start"),
    (SIG, 13, "field-removed", "WorkoutSession.date"),
    (SIG, 21, "field-removed", "WorkoutSession.time_end"),  # ORM kwarg time_end__isnull
    (SIG, 21, "field-removed", "WorkoutSession.date"),  # order_by("-date")
}


def test_pre_merge_flags_every_removed_edge(fork):
    rc, rep = run_gate(fork["repo"], "--upstream", fork["tip"], "--hardened", fork["hardened"])
    assert rc == 1, rep
    assert rep["verdict"] == "FINDINGS"
    assert kinds(rep) == EXPECTED_BROKEN
    assert rep["old_base"] == fork["base"]
    assert "merge not yet made" in rep["target"]
    # surviving members are NOT flagged: notes (field), duration (method), created (base-class field)
    flagged = {f["reference"] for f in rep["findings"]}
    assert not flagged & {"WorkoutSession.notes", "WorkoutSession.duration", "WorkoutSession.created"}
    # the rename hint names the replacement fields
    detail = next(f["detail"] for f in rep["findings"] if f["reference"] == "WorkoutSession.date")
    assert "datetime_start" in detail and "datetime_end" in detail
    # non-Python overlay files are disclosed as not analysed
    assert "pkg/obs/templates/x.html" in rep["not_analysed"]


def test_post_merge_without_fix_still_flags(fork):
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "upstream")
    merged = git(repo, "rev-parse", "HEAD")
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", merged,
                       "--old-base", fork["hardened"])
    assert rc == 1, rep
    assert kinds(rep) == EXPECTED_BROKEN
    assert "already contains the upstream tip" in rep["target"]
    # a Hardened commit as --old-base is replaced by its merge-base with upstream, and said so
    assert rep["old_base"] == fork["base"]
    assert any("not on upstream's history" in n for n in rep["notes"])


def test_post_merge_with_fix_is_clean(fork):
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "upstream")
    write(repo, SIG, OVERLAY_SIGNALS_FIXED)
    fixed = commit(repo, "port overlay to new API")
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", fixed,
                       "--old-base", fork["hardened"])
    assert rc == 0, rep
    assert rep["findings"] == [] and rep["unmeasured"] == []
    assert rep["references_checked"] > 0 and rep["field_uses_checked"] > 0


def test_empty_upstream_range_is_could_not_measure_not_pass(fork):
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "upstream")
    merged = git(repo, "rev-parse", "HEAD")
    # no --old-base: merge-base(merged, tip) == tip -> nothing to compare
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", merged)
    assert rc == 3
    assert rep["verdict"] == "COULD-NOT-MEASURE"


def test_unresolvable_ref_is_could_not_measure(fork):
    rc, rep = run_gate(fork["repo"], "--upstream", "no-such-ref", "--hardened", fork["hardened"])
    assert rc == 3 and "no-such-ref" in rep["error"]


def test_unparseable_overlay_file_is_could_not_measure(fork):
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    write(repo, SIG, OVERLAY_SIGNALS_FIXED)
    write(repo, "pkg/obs/broken.py", "def oops(:\n")
    head = commit(repo, "fixed overlay plus a syntax error")
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", head)
    assert rc == 3, rep
    assert rep["findings"] == []
    assert any("pkg/obs/broken.py" in u for u in rep["unmeasured"])


def test_findings_outrank_unmeasured(fork):
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    write(repo, "pkg/obs/broken.py", "def oops(:\n")
    head = commit(repo, "broken overlay plus a syntax error")
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", head)
    assert rc == 1
    assert rep["unmeasured"]


def test_text_mode_names_file_and_line(fork):
    proc = subprocess.run(
        [sys.executable, str(TOOL), "--repo", str(fork["repo"]), "--upstream", fork["tip"],
         "--hardened", fork["hardened"]],
        capture_output=True, text=True,
    )
    assert proc.returncode == 1
    assert f"{SIG}:4: [module-removed]" in proc.stdout
    assert "pkg/weight/models.py was deleted upstream" in proc.stdout
    assert "verdict: FINDINGS (exit 1)" in proc.stdout


def test_file_intersection_is_blind(fork):
    """Behavioural control: the conflict-surface method in
    agent-zero-upstream-check.yml (files the overlay changed INTERSECT files
    upstream changed) is empty for this fixture, yet the overlay cannot boot.
    This is the blind spot the gate exists to close."""
    repo = fork["repo"]
    overlay = set(git(repo, "diff", "--name-only", fork["base"], fork["hardened"]).split())
    upstream = set(git(repo, "diff", "--name-only", fork["base"], fork["tip"]).split())
    assert overlay & upstream == set()
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", fork["hardened"])
    assert rc == 1 and rep["findings"]
