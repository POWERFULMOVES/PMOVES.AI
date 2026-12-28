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


# --------------------------------------------------------------------------
# review nits on #3642
# --------------------------------------------------------------------------
def _findings_in(rep: dict, file: str) -> set[tuple[int, str, str]]:
    return {(f["line"], f["kind"], f["reference"]) for f in rep["findings"] if f["file"] == file}


def test_narrowed_range_is_could_not_measure_not_silent(tmp_path):
    """--old-base is a Hardened commit that ALREADY merged part of upstream.
    The merge-base fallback then starts the range after the deletion; the
    overlay's import of the deleted module must surface as exit 3 + WARNING,
    not be skipped as 'not an upstream module'."""
    repo = tmp_path / "narrow"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "upstream")
    write(repo, "pkg/__init__.py", "")
    write(repo, "pkg/weight/__init__.py", "")
    write(repo, "pkg/weight/models.py", WEIGHT_MODELS)
    write(repo, "pkg/core.py", CORE_NEW)
    u0 = commit(repo, "u0")
    git(repo, "checkout", "-q", "-b", "hardened")
    write(repo, "pkg/obs/__init__.py", "")
    write(repo, "pkg/obs/signals.py", "from pkg.weight.models import WeightEntry\nfrom pkg.core import helper\n")
    h0 = commit(repo, "overlay")
    git(repo, "checkout", "-q", "upstream")
    (repo / "pkg/weight/models.py").unlink()
    u1 = commit(repo, "u1 deletes weight models")
    git(repo, "checkout", "-q", "hardened")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "upstream")
    h1 = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "upstream")
    write(repo, "pkg/core.py", CORE_NEW + "\n\ndef later():\n    return 3\n")
    u2 = commit(repo, "u2 unrelated")
    git(repo, "checkout", "-q", "hardened")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "upstream")
    h2 = git(repo, "rev-parse", "HEAD")

    # narrowed: old-base h1 already contains u1 -> range u1..u2 misses the deletion
    rc, rep = run_gate(repo, "--upstream", u2, "--hardened", h2, "--old-base", h1)
    assert rc == 3, rep
    assert rep["old_base"] == u1 and rep["old_base_fallback"] is True
    assert rep["upstream_range"] == f"{u1}..{u2}" and rep["upstream_commits"] == 1
    assert rep["warnings"] and "NARROWER" in rep["warnings"][0]
    assert any("pkg.weight.models.WeightEntry" in u and "BEFORE the measured range" in u
               for u in rep["unmeasured"])

    # full range: old-base h0 -> merge-base u0 -> the deletion is attributed
    rc, rep = run_gate(repo, "--upstream", u2, "--hardened", h2, "--old-base", h0)
    assert rc == 1, rep
    assert rep["old_base"] == u0 and rep["upstream_commits"] == 2
    assert _findings_in(rep, "pkg/obs/signals.py") == {(1, "module-removed", "pkg.weight.models.WeightEntry")}

    # text mode prints the range and the WARNING prominently
    proc = subprocess.run([sys.executable, str(TOOL), "--repo", str(repo), "--upstream", u2,
                           "--hardened", h2, "--old-base", h1], capture_output=True, text=True)
    assert proc.returncode == 3
    assert f"UPSTREAM RANGE {u1[:12]}..{u2[:12]}  (1 commits)" in proc.stdout
    assert "\nWARNING: old-base fallback fired" in proc.stdout


def test_third_party_imports_are_not_unmeasured(fork):
    """The new could-not-measure rule must not fire for modules outside the repo."""
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    write(repo, SIG, OVERLAY_SIGNALS_FIXED + "\nimport requests\nfrom nats.aio import client\n")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "upstream")
    head = commit(repo, "fixed overlay with third-party imports")
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", head, "--old-base", fork["hardened"])
    assert rc == 0, rep


OVERLAY_EXTRAS = '''\
import importlib
from typing import TYPE_CHECKING

from django.apps import apps
from django.db.models.signals import post_save

try:
    from pkg.weight.models import WeightEntry
except ImportError:
    WeightEntry = None

if TYPE_CHECKING:
    from pkg.core import old_helper

post_save.connect(print, sender="weight.WeightEntry")
Weight = apps.get_model("weight", "WeightEntry")
Session = apps.get_model("manager.WorkoutSession")
mod = importlib.import_module("pkg.weight.models")
LEVEL = "logging.INFO"
'''


def test_guards_string_models_get_model_and_import_module(fork):
    repo = fork["repo"]
    git(repo, "checkout", "-q", "hardened")
    write(repo, "pkg/obs/extras.py", OVERLAY_EXTRAS)
    head = commit(repo, "extras")
    rc, rep = run_gate(repo, "--upstream", fork["tip"], "--hardened", head)
    assert rc == 1, rep
    got = _findings_in(rep, "pkg/obs/extras.py")
    assert got == {
        (8, "module-removed", "pkg.weight.models.WeightEntry"),   # try/except ImportError
        (13, "name-removed", "pkg.core.old_helper"),              # TYPE_CHECKING
        (15, "model-removed", "weight.WeightEntry"),              # string sender
        (16, "model-removed", "weight.WeightEntry"),              # get_model('weight', 'WeightEntry')
        (18, "module-removed", "pkg.weight.models"),              # import_module constant
    }
    details = {f["line"]: f["detail"] for f in rep["findings"] if f["file"] == "pkg/obs/extras.py"}
    assert "guarded by try/except ImportError" in details[8]
    assert "guarded by TYPE_CHECKING" in details[13]
    assert "string 'weight.WeightEntry'" in details[15]
    assert "get_model(...)" in details[16]
    # still-existing model (manager.WorkoutSession) and a non-model label (logging.INFO) are not flagged
    assert not any(r in {"manager.WorkoutSession", "logging.INFO"} for _, _, r in got)


# --------------------------------------------------------------------------
# registry lookup
# --------------------------------------------------------------------------
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("fork_overlay_gate", TOOL)
fog = importlib.util.module_from_spec(_spec)
sys.modules["fork_overlay_gate"] = fog
_spec.loader.exec_module(fog)

REGISTRY = {
    "forks": {
        "Pmoves-Health-wger": {"upstream": "wger-project/wger", "branch": "PMOVES.AI-Edition-Hardened"},
        "PMOVES-awesome-agent-skills": {"upstream": "x/awesome", "branch": "main"},
        "PMOVES-headscale": {"upstream": "juanfont/headscale"},
        "PMOVES-Archon": {"upstream": "coleam00/Archon"},
        "PMOVES-N8N": {"upstream": "n8n-io/n8n"},
        "PMOVES-mike": {"upstream": "a/mike"},
        "PMOVES-Mike": {"upstream": "b/Mike"},
    },
    "_first_party": ["PMOVES-BoTZ", "Workflows-FP"],
    "_excluded": {"Pmoves-cipher": "reason"},
}


@pytest.mark.parametrize(
    "path,url,match,key",
    [
        ("Pmoves-Health-wger", "https://github.com/O/Pmoves-Health-wger.git", "exact", "Pmoves-Health-wger"),
        # The five skill submodules moved from skills/<name> to repo root on
        # 2026-12-28 (chore/skills-submodules-root), so the root path is an
        # EXACT match now; the basename case uses a nested path instead.
        ("vendor/PMOVES-awesome-agent-skills", "https://github.com/O/PMOVES-awesome-agent-skills.git",
         "basename", "PMOVES-awesome-agent-skills"),
        ("PMOVES-awesome-agent-skills", "https://github.com/O/PMOVES-awesome-agent-skills.git",
         "exact", "PMOVES-awesome-agent-skills"),
        ("pmoves/integrations/archon", "https://github.com/O/PMOVES-Archon.git", "repo", "PMOVES-Archon"),
        ("Headscale-Dir", "https://github.com/O/pmoves-HEADSCALE.git", "casefold", "PMOVES-headscale"),
        # (a) path casefolds to a key but the url's repo name does not agree: refused
        ("PMOVES-Headscale", "https://github.com/O/some-other-name.git", "none", None),
        ("PMOVES-n8n", "https://github.com/O/PMOVES-n8n-FlooS.git", "none", None),
        # (b) a name that casefolds to two keys: every non-exact match refused, exact still wins
        ("PMOVES-MIKE", "https://github.com/O/PMOVES-MIKE.git", "ambiguous", None),
        ("vendor/PMOVES-mike", "https://github.com/O/PMOVES-mike.git", "ambiguous", None),
        ("PMOVES-Mike", "https://github.com/O/PMOVES-Mike.git", "exact", "PMOVES-Mike"),
        # a refused casefold falls through to _first_party when the url's repo is listed there
        ("PMOVES-n8n", "https://github.com/O/Workflows-FP.git", "first-party", None),
        ("PMOVES-BoTZ", "https://github.com/O/PMOVES-BoTZ.git", "first-party", None),
        ("Pmoves-cipher", "https://github.com/O/Pmoves-cipher.git", "excluded", None),
        ("Mystery-Fork", "https://github.com/O/Mystery-Fork.git", "none", None),
    ],
)
def test_resolve_fork_match_order(path, url, match, key):
    res = fog.resolve_fork(path, REGISTRY, url)
    assert (res["match"], res["key"]) == (match, key)
    if match in ("exact", "basename", "repo", "casefold"):
        assert res["upstream"]


def test_first_party_by_url_repo_name_beats_casefold():
    """Path PMOVES-n8n, url PMOVES-n8n-FlooS. The registry declares the url's repo
    first-party, AND a forks key casefolds to that same repo name. The declaration
    must win: the case-insensitive step must never map a declared first-party repo
    onto a forks entry (and its upstream)."""
    registry = {
        "forks": {
            "PMOVES-N8N": {"upstream": "n8n-io/n8n"},
            "pmoves-n8n-floos": {"upstream": "n8n-io/n8n"},  # casefold twin of the url repo
        },
        "_first_party": ["PMOVES-n8n-FlooS"],
    }
    res = fog.resolve_fork("PMOVES-n8n", registry, "https://github.com/O/PMOVES-n8n-FlooS.git")
    assert (res["match"], res["via"], res["key"], res["upstream"]) == ("first-party", "repo", None, None)
    # same ordering for _excluded
    registry = {"forks": {"pmoves-x": {"upstream": "a/x"}}, "_excluded": {"PMOVES-X": "reason"}}
    res = fog.resolve_fork("some/path", registry, "https://github.com/O/PMOVES-X.git")
    assert (res["match"], res["via"], res["upstream"]) == ("excluded", "repo", None)


def test_registry_lookup_cli_names_unmatched(tmp_path):
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps(REGISTRY), encoding="utf-8")
    gm = tmp_path / ".gitmodules"
    gm.write_text('[submodule "Mystery-Fork"]\n\tpath = Mystery-Fork\n\turl = https://github.com/O/Mystery-Fork.git\n'
                  '[submodule "PMOVES-Headscale"]\n\tpath = PMOVES-Headscale\n'
                  '\turl = https://github.com/O/PMOVES-headscale.git\n', encoding="utf-8")
    base = [sys.executable, str(TOOL), "--registry", str(reg), "--gitmodules", str(gm), "--registry-lookup"]
    hit = subprocess.run(base + ["PMOVES-Headscale"], capture_output=True, text=True)
    assert hit.returncode == 0
    assert json.loads(hit.stdout)["match"] == "repo" and json.loads(hit.stdout)["upstream"] == "juanfont/headscale"
    miss = subprocess.run(base + ["Mystery-Fork"], capture_output=True, text=True)
    assert miss.returncode == 3
    assert json.loads(miss.stdout)["match"] == "none"
    assert "Mystery-Fork" in miss.stderr and "not gated" in miss.stderr
    gm.write_text(gm.read_text(encoding="utf-8") + '[submodule "PMOVES-n8n"]\n\tpath = PMOVES-n8n\n'
                  '\turl = https://github.com/O/PMOVES-n8n-FlooS.git\n'
                  '[submodule "vendor/PMOVES-mike"]\n\tpath = vendor/PMOVES-mike\n'
                  '\turl = https://github.com/O/PMOVES-mike.git\n', encoding="utf-8")
    n8n = subprocess.run(base + ["PMOVES-n8n"], capture_output=True, text=True)
    assert n8n.returncode == 3 and json.loads(n8n.stdout)["match"] == "none"
    assert "PMOVES-n8n" in n8n.stderr and "PMOVES-n8n-FlooS" in n8n.stderr
    mike = subprocess.run(base + ["vendor/PMOVES-mike"], capture_output=True, text=True)
    assert mike.returncode == 3
    assert json.loads(mike.stdout)["candidates"] == ["PMOVES-Mike", "PMOVES-mike"]
    assert "more than one" in mike.stderr


def test_every_real_submodule_resolves():
    """Against the repo's own .gitmodules + fork_registry.json: nothing is silently
    unmatched (11+ paths only match by basename or repo name)."""
    registry = json.loads((REPO_ROOT / "pmoves/config/fork_registry.json").read_text(encoding="utf-8"))
    urls = fog.gitmodules_urls((REPO_ROOT / ".gitmodules").read_text(encoding="utf-8"))
    results = {p: fog.resolve_fork(p, registry, u) for p, u in urls.items()}
    assert urls
    assert [p for p, r in results.items() if r["match"] in ("none", "ambiguous")] == []
    # PMOVES-n8n (url PMOVES-n8n-FlooS, not a GitHub fork) is the workflows repo the registry
    # lists in _first_party. It must NOT inherit PMOVES-N8N's upstream n8n-io/n8n through a
    # case-insensitive match of its path -- which is what the d8fde660 resolver did.
    assert results["PMOVES-n8n"]["match"] == "first-party"
    assert results["PMOVES-n8n"]["via"] == "repo"  # via the url repo name PMOVES-n8n-FlooS
    assert results["PMOVES-n8n"]["upstream"] is None
    # 11 before 2026-12-28; the five skill submodules moved from skills/<name>
    # to repo root, which turns their basename match into an exact match, so the
    # non-exact population legitimately drops by five.
    assert sum(r["match"] in ("basename", "repo", "casefold") for r in results.values()) >= 6


# --------------------------------------------------------------------------
# Codex P2s on #3642: two false CLEANs
# --------------------------------------------------------------------------
def _mini_repo(tmp_path: Path, base_files: dict[str, str], overlay_files: dict[str, str],
               tip_changes: dict[str, str | None]) -> tuple[Path, str, str]:
    """upstream base -> tip (None = delete); hardened = base + overlay. Returns (repo, tip, hardened)."""
    repo = tmp_path / "mini"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "upstream")
    for rel, text in base_files.items():
        write(repo, rel, text)
    commit(repo, "base")
    git(repo, "checkout", "-q", "-b", "hardened")
    for rel, text in overlay_files.items():
        write(repo, rel, text)
    hardened = commit(repo, "overlay")
    git(repo, "checkout", "-q", "upstream")
    for rel, text in tip_changes.items():
        if text is None:
            (repo / rel).unlink()
        else:
            write(repo, rel, text)
    tip = commit(repo, "tip")
    return repo, tip, hardened


def test_reexport_through_unchanged_module_to_deleted_module(tmp_path):
    """r5006233697: pkg/api.py (unchanged) does `from .legacy import Removed`; upstream
    deletes pkg/legacy.py. `from pkg.api import Removed` in the overlay must not be CLEAN."""
    repo, tip, hardened = _mini_repo(
        tmp_path,
        {"pkg/__init__.py": "", "pkg/api.py": "from .legacy import Removed\nfrom json import dumps\n",
         "pkg/legacy.py": "class Removed:\n    pass\n", "pkg/other.py": "X = 1\n"},
        {"pkg/obs/__init__.py": "", "pkg/obs/use.py": "from pkg.api import Removed\nfrom pkg.api import dumps\n"},
        {"pkg/legacy.py": None, "pkg/other.py": "X = 2\n"},
    )
    rc, rep = run_gate(repo, "--upstream", tip, "--hardened", hardened)
    assert rc == 1, rep
    assert _findings_in(rep, "pkg/obs/use.py") == {(1, "reexport-broken", "pkg.api.Removed")}
    detail = rep["findings"][0]["detail"]
    assert "pkg.legacy" in detail and "deleted upstream" in detail
    # the third-party re-export (json.dumps) is not flagged


def test_reexport_target_name_removed(tmp_path):
    """Same shape, but legacy.py survives and only the re-exported name is removed."""
    repo, tip, hardened = _mini_repo(
        tmp_path,
        {"pkg/__init__.py": "", "pkg/api.py": "from pkg.legacy import Removed, Kept\n",
         "pkg/legacy.py": "class Removed:\n    pass\n\n\nclass Kept:\n    pass\n"},
        {"pkg/obs/__init__.py": "", "pkg/obs/use.py": "from pkg.api import Removed, Kept\n"},
        {"pkg/legacy.py": "class Kept:\n    pass\n"},
    )
    rc, rep = run_gate(repo, "--upstream", tip, "--hardened", hardened)
    assert rc == 1, rep
    assert _findings_in(rep, "pkg/obs/use.py") == {(1, "reexport-broken", "pkg.api.Removed")}


def test_namespace_package_submodule_deleted(tmp_path):
    """r5006233705: `ns/` has no __init__.py (PEP 420). `from ns import legacy` must be
    flagged when upstream deletes ns/legacy.py, not skipped as an unindexed parent."""
    repo, tip, hardened = _mini_repo(
        tmp_path,
        {"ns/legacy.py": "def f():\n    return 1\n", "ns/keep.py": "def g():\n    return 2\n"},
        {"ovl/use.py": "from ns import legacy\nfrom ns import keep\nimport ns.keep\n"},
        {"ns/legacy.py": None},
    )
    rc, rep = run_gate(repo, "--upstream", tip, "--hardened", hardened)
    assert rc == 1, rep
    assert _findings_in(rep, "ovl/use.py") == {(1, "module-removed", "ns.legacy")}


def test_namespace_package_whole_dir_deleted(tmp_path):
    repo, tip, hardened = _mini_repo(
        tmp_path,
        {"ns/legacy.py": "def f():\n    return 1\n", "core.py": "A = 1\n"},
        {"ovl/use.py": "from ns import legacy\n"},
        {"ns/legacy.py": None, "core.py": "A = 2\n"},
    )
    rc, rep = run_gate(repo, "--upstream", tip, "--hardened", hardened)
    assert rc == 1, rep
    assert (1, "module-removed", "ns.legacy") in _findings_in(rep, "ovl/use.py")
