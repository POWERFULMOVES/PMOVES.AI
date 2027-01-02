# pmoves/tools/tests/test_service_test_gate.py
"""Tests for service_test_gate.py, the collection gate for service test suites.

The gate has to:
  1. PASS on the real tree: every pmoves/services/*/tests is either a cassette or
     a KNOWN_GAPS entry. This is the declaration half of the gate, and it runs
     here -- under pmoves/tools/tests/, which the merge gate's ratchet executes on
     every PR -- so a new suite with undeclared dependencies fails a REQUIRED
     check, not only the advisory python-tests.yml job.
  2. FAIL a suite that has tests but no cassette and is not declared.
  3. FAIL a KNOWN_GAPS entry that no longer names a gap (the list only shrinks).
  4. NOT accept a requirements-dev.txt without its lock as a cassette.
  5. Read python-tests.yml's pytest step correctly, so a gap is reported with
     where it is still run instead of reading as "untested".
  6. Parse every summary line `pytest --collect-only -q` prints, and judge a
     collection by pytest's own rule: exit 0 AND at least one test collected.
  7. Run a real collection against a suite that cannot import and report the
     missing module -- the exact channel-monitor failure, end to end.
  8. Keep its environments outside the tree (a populated submodule is not ours
     to litter, and PMOVES-Spark-VSS does not ignore .venv).
  9. Agree with the submodules it registers, where they are checked out.

Hermetic: no network, no uv, no docker. The two real-pytest cases run the test
process's own interpreter, which has pytest by definition.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parents[1] / "service_test_gate.py"
REPO_ROOT = Path(__file__).resolve().parents[3]

_SPEC = importlib.util.spec_from_file_location("service_test_gate", GATE)
gate = importlib.util.module_from_spec(_SPEC)
# Register BEFORE executing: dataclasses resolves the module's string annotations
# through sys.modules[cls.__module__], which is None for an unregistered module.
sys.modules["service_test_gate"] = gate
_SPEC.loader.exec_module(gate)


def _service(root: Path, name: str, *, test_body: str = "def test_ok():\n    pass\n",
             dev_reqs: bool = False, dev_lock: bool = False) -> Path:
    """Create ``root/<name>/tests/test_x.py`` plus optional cassette halves."""
    service = root / name
    (service / "tests").mkdir(parents=True)
    (service / "tests" / "test_x.py").write_text(test_body, encoding="utf-8")
    if dev_reqs:
        (service / "requirements-dev.txt").write_text("pytest>=8,<9\n", encoding="utf-8")
    if dev_lock:
        (service / "requirements-dev.lock").write_text("pytest==8.4.2\n", encoding="utf-8")
    return service


# ── 1. the declaration gate, on the real tree ───────────────────────────────

def test_every_suite_is_a_cassette_or_a_declared_gap():
    """The real tree must satisfy the ratchet: no undeclared gap, no stale entry."""
    suites = gate.discover_services()
    assert suites, "discovered no service suites under pmoves/services"
    assert gate.declaration_problems(suites) == []


def test_channel_monitor_carries_a_requirements_cassette():
    """The service this gate was cut for is recognised as cassette-backed."""
    suite = next(s for s in gate.discover_services() if s.key == "channel-monitor")
    assert suite.cassette is not None
    assert suite.cassette.kind == "requirements"
    assert suite.cassette.lock.is_file()
    assert "channel-monitor" not in gate.KNOWN_GAPS


def test_discovery_skips_services_without_tests():
    """A service with no test file is not a suite and owes no cassette."""
    for suite in gate.discover_services():
        assert suite.test_files >= 1


# ── 2-4. the ratchet's two failure directions ───────────────────────────────

def test_an_undeclared_suite_fails_the_declaration_gate(tmp_path):
    """Tests without a cassette and without a KNOWN_GAPS entry: red, with the fix."""
    _service(tmp_path, "alpha")
    _service(tmp_path, "beta", dev_reqs=True, dev_lock=True)
    suites = gate.discover_services(tmp_path)
    assert [s.key for s in suites] == ["alpha", "beta"]
    problems = gate.declaration_problems(suites, known_gaps=frozenset())
    assert len(problems) == 1
    assert "alpha" in problems[0] and "service-test-lock SVC=alpha" in problems[0]


def test_a_stale_known_gaps_entry_fails_the_gate(tmp_path):
    """A KNOWN_GAPS name whose suite is fixed or gone must be removed, not kept."""
    _service(tmp_path, "alpha", dev_reqs=True, dev_lock=True)
    suites = gate.discover_services(tmp_path)
    problems = gate.declaration_problems(suites, known_gaps=frozenset({"alpha", "ghost"}))
    assert len(problems) == 2  # alpha is a cassette now; ghost has no suite at all
    assert all("only shrink" in p for p in problems)
    assert "alpha" in problems[0] and "ghost" in problems[1]


def test_a_selection_is_not_judged_for_stale_entries(tmp_path):
    """Against a selection, unselected names must not read as stale."""
    _service(tmp_path, "alpha", dev_reqs=True, dev_lock=True)
    selected = gate.discover_services(tmp_path)
    assert gate.declaration_problems(selected, known_gaps=frozenset({"beta"}), complete=False) == []


def test_a_requirements_file_without_its_lock_is_not_a_cassette(tmp_path):
    """Declared but unpinned is still a gap: nothing pins the versions."""
    _service(tmp_path, "alpha", dev_reqs=True)
    suite = gate.discover_services(tmp_path)[0]
    assert suite.gap
    assert gate.declaration_problems([suite], known_gaps=frozenset()) != []


# ── 5. where a gap is still run ─────────────────────────────────────────────

def test_workflow_targets_distinguishes_targeted_from_ignored():
    """python-tests.yml's pytest step is read: targets vs --ignore, not the install list."""
    targets = gate.workflow_targets()
    assert targets.get("channel-monitor") == "target"
    assert targets.get("media-audio") == "ignored"
    assert "common" in targets  # has no requirements.txt, so the install step cannot name it


def test_gap_reason_names_where_the_suite_is_still_run(tmp_path):
    """The reason follows the workflow's verdict for that suite."""
    service = _service(tmp_path, "alpha")
    suite = gate.Suite(key="alpha", tests_dir=service / "tests", cwd=service, rootdir=service,
                       test_files=1, cassette=None)
    targeted = gate.gap_reason(suite, {"alpha": "target"})
    ignored = gate.gap_reason(suite, {"alpha": "ignored"})
    unseen = gate.gap_reason(suite, {})
    assert "runs it strictly" in targeted
    assert "ignores it" in ignored
    assert "not collected by python-tests.yml" in unseen


# ── 6. reading pytest's verdict ─────────────────────────────────────────────

@pytest.mark.parametrize(
    ("line", "collected", "errors"),
    [
        ("========================= 92 tests collected in 0.21s ==========================", 92, 0),
        ("========================== 1 test collected in 0.01s ===========================", 1, 0),
        ("============================ no tests collected in 0.01s ============================", 0, 0),
        ("=========================== no tests collected, 1 error in 0.02s ============================", 0, 1),
        ("============================ 2 tests collected, 1 error in 0.02s ============================", 2, 1),
        ("============================== 2 tests collected, 3 errors in 0.02s ================================", 2, 3),
    ],
)
def test_parse_summary_reads_every_shape_pytest_prints(line, collected, errors):
    """Each summary line pytest 8 prints for --collect-only -q, decorated or not."""
    assert gate.parse_summary("noise\n" + line + "\n") == (collected, errors)


def test_parse_summary_of_nothing_is_zero():
    """No summary line (pytest crashed before printing one) reads as nothing collected."""
    assert gate.parse_summary("") == (0, 0)


@pytest.mark.parametrize(
    ("returncode", "collected", "ok"),
    [(0, 92, True), (0, 1, True), (0, 0, False), (1, 46, False), (2, 0, False), (5, 0, False), (-1, 0, False)],
)
def test_collection_verdict_is_pytests_rule(returncode, collected, ok):
    """Exit 0 AND at least one test; a partial collection with errors is not a pass."""
    assert gate.CollectResult(returncode, collected, 0, "").ok is ok


def test_first_missing_module_is_extracted():
    """The module name is pulled out of pytest's traceback for the report."""
    output = "E   ModuleNotFoundError: No module named 'googleapiclient'\n"
    assert gate.first_missing_module(output) == "googleapiclient"
    assert gate.first_missing_module("all good") == ""


# ── 7. a real collection, end to end ────────────────────────────────────────

def _suite_at(service: Path) -> object:
    """A Suite for a hermetic service directory, run from its own directory."""
    return gate.Suite(key=service.name, tests_dir=service / "tests", cwd=service,
                      rootdir=service, test_files=1, cassette=None)


def test_collect_passes_a_suite_that_imports(tmp_path):
    """The happy path with the test process's own interpreter."""
    result = gate.collect(Path(sys.executable), _suite_at(_service(tmp_path, "good")))
    assert result.ok and result.collected == 1 and result.returncode == 0


def test_collect_reports_the_module_a_failing_suite_cannot_import(tmp_path):
    """The channel-monitor failure: one bad import, the whole suite does not collect."""
    broken = _service(tmp_path, "broken", test_body="import does_not_exist_xyz\n")
    result = gate.collect(Path(sys.executable), _suite_at(broken))
    assert not result.ok and result.returncode != 0
    assert result.detail == "No module named 'does_not_exist_xyz'"


def test_collect_counts_a_single_bad_file_and_keeps_going(tmp_path):
    """--continue-on-collection-errors: the good file is still counted beside the error."""
    service = _service(tmp_path, "mixed")
    (service / "tests" / "test_bad.py").write_text("import also_missing_abc\n", encoding="utf-8")
    result = gate.collect(Path(sys.executable), _suite_at(service))
    assert (result.collected, result.errors) == (1, 1)
    assert result.detail == "No module named 'also_missing_abc'"


def test_gate_cli_exits_nonzero_when_a_selected_suite_is_undeclared(tmp_path):
    """The command CI runs exits 1 for a selected suite with tests but no cassette.

    No environment is built here, so the test is hermetic: the declaration half
    is what is under test, and ``--probe-gaps`` is what reports the missing module.
    """
    _service(tmp_path, "broken", test_body="import nope_not_here\n")
    proc = subprocess.run(
        [sys.executable, str(GATE), "--services-dir", str(tmp_path), "--service", "broken",
         "--probe-gaps"],
        text=True, capture_output=True)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "has no test cassette" in proc.stdout
    assert "No module named 'nope_not_here'" in proc.stdout


# ── 8-9. where environments live, and what the gate runs outside the tree ────

def test_cassette_environments_live_outside_the_tree():
    """Default cache root is under the user's cache, never inside the repository."""
    root = gate.env_root(None)
    assert not root.is_relative_to(REPO_ROOT)
    assert root.name == "service-test-envs"
    assert gate.env_root("/explicit/elsewhere") == Path("/explicit/elsewhere")


def test_lock_digest_tracks_content(tmp_path):
    """A changed lock is a different environment; a missing lock is the empty digest."""
    lock = tmp_path / "requirements-dev.lock"
    assert gate.lock_digest(lock) == ""
    lock.write_text("a==1\n")
    first = gate.lock_digest(lock)
    lock.write_text("a==2\n")
    assert first != gate.lock_digest(lock) and len(first) == 64


@pytest.mark.parametrize("name", sorted(gate.SUBMODULE_PROJECTS))
def test_registered_submodule_projects_match_their_checkout(name):
    """Each registered project has pyproject + uv.lock and the dependency groups named.

    Skipped where the submodule is not checked out (a CI checkout has none): "could
    not check" is not "broken". Where it IS checked out the registration is asserted.
    """
    spec = gate.SUBMODULE_PROJECTS[name]
    project = REPO_ROOT / name / spec["project"]
    pyproject = project / "pyproject.toml"
    if not pyproject.is_file():
        pytest.skip(f"{name} is not checked out here")
    assert (project / "uv.lock").is_file()
    body = pyproject.read_text(encoding="utf-8")
    assert "[dependency-groups]" in body
    for group in spec["groups"]:
        assert f"{group} = [" in body, f"{name}: dependency group {group!r} not declared"
