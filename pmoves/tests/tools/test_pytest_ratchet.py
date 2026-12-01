"""Tests for the python-tests ratchet itself.

The gate this tool replaced reported PASS while running none of the suite, so
the replacement should not be the one untested thing in the repo. These cover
the comparison logic that decides whether CI goes red — pure functions only, no
pytest subprocess and no network.
"""
import ast
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "pmoves" / "tools"))

import pytest_ratchet  # noqa: E402


F_FAIL = {"kind": "FAIL", "where": "tests.test_thing", "name": "test_a", "detail": "x"}
F_ERR = {"kind": "ERROR", "where": "tests.test_broken", "name": "<collection-error>", "detail": "y"}


class TestKey(unittest.TestCase):
    def test_key_shape_matches_the_other_ratchets(self):
        self.assertEqual(pytest_ratchet._key(F_FAIL), "FAIL|tests.test_thing|test_a")
        self.assertEqual(
            pytest_ratchet._key(F_ERR), "ERROR|tests.test_broken|<collection-error>"
        )

    def test_key_ignores_the_failure_message(self):
        """Messages change with library versions; the set of broken things does not."""
        a = dict(F_FAIL, detail="AssertionError: 1 != 2")
        b = dict(F_FAIL, detail="AssertionError: 3 != 4")
        self.assertEqual(pytest_ratchet._key(a), pytest_ratchet._key(b))


class TestBaselineRoundTrip(unittest.TestCase):
    def test_written_baseline_loads_back_identically(self):
        original = pytest_ratchet.BASELINE
        try:
            import tempfile

            with tempfile.TemporaryDirectory() as tmp:
                pytest_ratchet.BASELINE = Path(tmp) / "b.yaml"
                pytest_ratchet.write_baseline([F_FAIL, F_ERR])
                loaded = pytest_ratchet.load_baseline()
            self.assertEqual(
                loaded, {pytest_ratchet._key(F_FAIL), pytest_ratchet._key(F_ERR)}
            )
        finally:
            pytest_ratchet.BASELINE = original

    def test_missing_baseline_is_an_empty_set_not_a_crash(self):
        original = pytest_ratchet.BASELINE
        try:
            pytest_ratchet.BASELINE = Path("does") / "not" / "exist.yaml"
            self.assertEqual(pytest_ratchet.load_baseline(), set())
        finally:
            pytest_ratchet.BASELINE = original

    def test_the_committed_baseline_parses(self):
        """The real file must load — an unparseable baseline would silently
        become an empty set, i.e. every finding 'new'."""
        self.assertTrue(pytest_ratchet.BASELINE.is_file())
        self.assertGreater(len(pytest_ratchet.load_baseline()), 0)


class TestRatchetDecision(unittest.TestCase):
    """new = fails the build; stale = also fails, so the count only goes down."""

    @staticmethod
    def _decide(findings, baseline):
        live = {pytest_ratchet._key(f) for f in findings}
        new = [f for f in findings if pytest_ratchet._key(f) not in baseline]
        stale = sorted(baseline - live)
        return new, stale

    def test_baselined_failure_does_not_fail_the_build(self):
        new, stale = self._decide([F_FAIL], {pytest_ratchet._key(F_FAIL)})
        self.assertEqual((new, stale), ([], []))

    def test_a_new_failure_is_reported(self):
        new, stale = self._decide([F_FAIL, F_ERR], {pytest_ratchet._key(F_FAIL)})
        self.assertEqual([pytest_ratchet._key(f) for f in new], [pytest_ratchet._key(F_ERR)])
        self.assertEqual(stale, [])

    def test_a_fixed_test_still_listed_is_stale(self):
        """The half that makes the count go down: a repaired test must be
        removed from the baseline, so it cannot regress back in silently."""
        new, stale = self._decide([], {pytest_ratchet._key(F_FAIL)})
        self.assertEqual(new, [])
        self.assertEqual(stale, [pytest_ratchet._key(F_FAIL)])

    def test_empty_baseline_makes_everything_new(self):
        new, stale = self._decide([F_FAIL, F_ERR], set())
        self.assertEqual(len(new), 2)
        self.assertEqual(stale, [])


class TestGrouping(unittest.TestCase):
    def test_chunks_are_bounded(self):
        files = [Path("pmoves/tests") / f"test_{i}.py" for i in range(45)]
        groups = pytest_ratchet.group_files(files)
        self.assertTrue(all(len(v) <= pytest_ratchet.CHUNK_SIZE for v in groups.values()))
        self.assertEqual(sum(len(v) for v in groups.values()), 45)

    def test_every_file_lands_in_exactly_one_group(self):
        files = [Path("a/test_1.py"), Path("b/test_2.py"), Path("a/test_3.py")]
        groups = pytest_ratchet.group_files(files)
        placed = [f for v in groups.values() for f in v]
        self.assertEqual(sorted(placed), sorted(files))


class TestDeclaredSlowFiles(unittest.TestCase):
    """A declared-slow file must be MEASURED, not lost.

    The budget model used file COUNT as a proxy for cost, so a healthy but
    slow file was killed by the chunk timeout, killed again by the per-file
    isolation timeout, and then REPORTED AS BROKEN -- the exact inversion this
    gate exists to prevent. `_slow_files.yaml` names the files that are
    legitimately slow, and these tests pin both what it buys and what it must
    NOT buy.
    """

    HARNESS = "pmoves/tests/tools/test_mavis_ratchet_mutation_kill.py"
    OTHER = "pmoves/tests/tools/test_pytest_ratchet.py"
    ALLOWANCE = 600

    #: The four mutation harnesses this lane added, with the allowance each
    #: was given. MEASURED on this host (Windows, Python 3.12.10, pytest
    #: 9.1.1) with the ratchet's OWN invocation
    #: (pmoves/tools/pytest_ratchet.py:run_pytest): the encoding harness
    #: 102.6s, the mmx harness 80.5s, the gh-app harness 41.4s, the
    #: image-staleness harness 39.6s. The basis for each number is stated in
    #: pmoves/configs/pytest_ratchet/_slow_files.yaml.
    LANE_ENTRIES = {
        "pmoves/tests/tools/test_windows_encoding_ratchet_mutation_kill.py": 200,
        "pmoves/tests/tools/test_mmx_surface_parity_mutation_kill.py": 450,
        "pmoves/tests/tools/test_gh_app_installation_audit_mutation_kill.py": 60,
        "pmoves/tools/tests/test_image_staleness_ratchet_mutation_kill.py": 60,
    }

    def test_the_committed_config_declares_the_harness(self):
        allowances = pytest_ratchet.load_slow_file_allowances()
        self.assertEqual(allowances.get(self.HARNESS), self.ALLOWANCE)

    def test_every_declared_entry_carries_a_reason(self):
        """A declared cost with no stated reason is a budget raise nobody
        signed off on."""
        entries = pytest_ratchet.load_slow_file_entries()
        self.assertTrue(entries)
        for path, (_seconds, reason) in entries.items():
            self.assertTrue(reason.strip(), f"{path} declares no reason")

    def test_every_declared_path_exists_in_the_tree(self):
        """A declared path that no longer exists is a STALE budget raise: it
        keeps widening the budget of a chunk that no longer contains it, and
        it hides the fact that the file it was written for is gone."""
        entries = pytest_ratchet.load_slow_file_entries()
        missing = [
            path for path in entries
            if not (pytest_ratchet.REPO_ROOT / path).is_file()
        ]
        self.assertEqual(missing, [], f"declared-slow paths that do not exist: {missing}")

    def test_every_declared_path_is_a_test_file(self):
        """The ratchet only ever runs TEST files, so only a test file can be
        the thing whose budget needed widening."""
        entries = pytest_ratchet.load_slow_file_entries()
        not_tests = [
            path for path in entries
            if not Path(path).name.startswith("test_")
        ]
        self.assertEqual(not_tests, [], f"declared-slow paths that are not test files: {not_tests}")

    def test_the_lane_harnesses_are_declared_with_their_measured_allowances(self):
        """The four mutation harnesses this lane added, with the allowance
        each was given.

        MEASURED on this host (Windows, Python 3.12.10, pytest 9.1.1) with the
        ratchet's OWN invocation (pmoves/tools/pytest_ratchet.py:run_pytest):
        the encoding harness 102.6s, the mmx harness 80.5s, the gh-app
        harness 41.4s, the image-staleness harness 39.6s. The basis for each
        number is stated in pmoves/configs/pytest_ratchet/_slow_files.yaml.
        """
        allowances = pytest_ratchet.load_slow_file_allowances()
        for path, expected in self.LANE_ENTRIES.items():
            self.assertEqual(allowances.get(path), expected, path)

    def test_the_lane_allowances_widen_the_chunk_that_holds_each_harness(self):
        """The allowance must reach the CHUNK, not just the file. The chunk
        is what binds: the tools [3] chunk measured 284.7s against a 120s
        budget, so a per-file allowance alone would still have been killed.
        """
        groups = pytest_ratchet.group_files(pytest_ratchet.discover_test_files())
        for key, members in groups.items():
            for path, allowance in self.LANE_ENTRIES.items():
                if not any(str(m).replace("\\", "/").endswith(path) for m in members):
                    continue
                budget = pytest_ratchet.chunk_timeout_seconds(members)
                self.assertGreaterEqual(
                    budget,
                    pytest_ratchet.GROUP_TIMEOUT_SECONDS + allowance,
                    f"{key} does not carry the allowance for {path}",
                )

    def test_a_declared_mutation_count_is_the_measured_one(self):
        """A mutation count in the config's WHY block is a CLAIM.

        MEASURED 2026-11-02, on the review of this pull request: the config
        said the encoding harness "has 7 mutations" and "costs 21 pytest
        startups", and the harness defines FIFTEEN -- so the basis was
        fiction. The allowance was never sized on that arithmetic, but the
        block is what a future editor re-reads when re-sizing the budget,
        and a file whose own footer says "a number in prose is a claim"
        cannot hold one.
        """
        entries = pytest_ratchet.load_slow_file_entries()
        checked = 0
        for path, (_seconds, reason) in entries.items():
            match = re.search(r"(\d+)\s+mutations?\b", reason)
            if match is None:
                continue
            harness = pytest_ratchet.REPO_ROOT / path
            self.assertTrue(harness.is_file(), f"{path} does not exist")
            measured = self._count_mutations(harness)
            self.assertEqual(
                int(match.group(1)),
                measured,
                f"{path}'s config reason claims {match.group(1)} mutations; "
                f"the file defines {measured}",
            )
            checked += 1
        self.assertGreater(checked, 0, "no declared entry states a mutation count")

    @staticmethod
    def _count_mutations(path: Path) -> int:
        """Count `Mutation(...)` entries by AST -- the same shape the
        lane's own asset-count gate uses."""
        tree = ast.parse(path.read_text(encoding="utf-8"))
        total = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = getattr(func, "id", None) or getattr(func, "attr", None)
                if name == "Mutation":
                    total += 1
        return total

    def test_a_missing_config_is_an_empty_mapping_not_a_crash(self):
        missing = Path("does") / "not" / "exist.yaml"
        self.assertEqual(pytest_ratchet.load_slow_file_allowances(missing), {})

    def test_chunk_timeout_for_an_allowed_file_is_the_default_plus_the_allowance(self):
        timeout = pytest_ratchet.chunk_timeout_seconds([Path(self.HARNESS)])
        self.assertEqual(
            timeout, pytest_ratchet.GROUP_TIMEOUT_SECONDS + self.ALLOWANCE
        )

    def test_chunk_timeout_without_an_allowance_is_exactly_the_default(self):
        """The default path must be PROVABLY unchanged, not merely unchanged."""
        timeout = pytest_ratchet.chunk_timeout_seconds([Path(self.OTHER)])
        self.assertEqual(timeout, pytest_ratchet.GROUP_TIMEOUT_SECONDS)

    def test_the_chunk_allowance_is_the_sum_over_the_files_in_it(self):
        files = [Path(self.OTHER), Path(self.HARNESS)]
        self.assertEqual(
            pytest_ratchet.chunk_timeout_seconds(files),
            pytest_ratchet.GROUP_TIMEOUT_SECONDS + self.ALLOWANCE,
        )

    def test_file_timeout_for_an_allowed_file_is_the_default_plus_the_allowance(self):
        timeout = pytest_ratchet.file_timeout_seconds(Path(self.HARNESS))
        self.assertEqual(
            timeout, pytest_ratchet.FALLBACK_FILE_TIMEOUT + self.ALLOWANCE
        )

    def test_file_timeout_without_an_allowance_is_exactly_the_default(self):
        timeout = pytest_ratchet.file_timeout_seconds(Path(self.OTHER))
        self.assertEqual(timeout, pytest_ratchet.FALLBACK_FILE_TIMEOUT)

    def test_the_allowance_is_driven_by_the_config_not_by_the_code(self):
        """NEGATIVE CONTROL: remove the entry from the config and the budgets
        fall back to EXACTLY the old values. If this failed, the extra time
        would be hardcoded rather than declared -- and could never be taken
        back."""
        original = pytest_ratchet.SLOW_FILES
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cfg = Path(tmp) / "_slow_files.yaml"
                cfg.write_text(
                    "# the harness entry deliberately absent\n"
                    "slow_files:\n"
                    "  pmoves/tests/tools/test_something_else.py: 30\n",
                    encoding="utf-8",
                )
                pytest_ratchet.SLOW_FILES = cfg
                self.assertEqual(
                    pytest_ratchet.chunk_timeout_seconds([Path(self.HARNESS)]),
                    pytest_ratchet.GROUP_TIMEOUT_SECONDS,
                )
                self.assertEqual(
                    pytest_ratchet.file_timeout_seconds(Path(self.HARNESS)),
                    pytest_ratchet.FALLBACK_FILE_TIMEOUT,
                )
        finally:
            pytest_ratchet.SLOW_FILES = original

    def test_the_chunk_run_actually_receives_the_allowance(self):
        """The widened budget must reach the subprocess, not just a helper."""
        captured = {}

        class _Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        def fake_run(cmd, **kwargs):
            captured.update(kwargs)
            return _Proc()

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(pytest_ratchet.subprocess, "run", fake_run):
                pytest_ratchet.run_pytest(
                    [Path(self.HARNESS)], Path(tmp) / "report.xml"
                )
        self.assertEqual(
            captured.get("timeout"),
            pytest_ratchet.GROUP_TIMEOUT_SECONDS + self.ALLOWANCE,
        )

    def test_the_isolation_pass_gives_the_allowed_file_its_allowance(self):
        """The per-file budget must widen too, or the file is lost TWICE."""
        calls = []

        def fake_run(files, junit, timeout=None):
            calls.append(([str(f) for f in files], timeout))
            if len(files) > 1:
                return -1, "TIMEOUT"
            junit.write_text("<testsuites/>", encoding="utf-8")
            return 0, ""

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(pytest_ratchet, "run_pytest", fake_run):
                findings, dead = pytest_ratchet.run_chunk_with_fallback(
                    "grp", [Path(self.HARNESS), Path(self.OTHER)], Path(tmp), 1
                )
        self.assertEqual(dead, [])
        self.assertEqual(findings, [])
        _chunk, *file_calls = calls
        self.assertEqual(
            file_calls[0][1], pytest_ratchet.FALLBACK_FILE_TIMEOUT + self.ALLOWANCE
        )
        self.assertEqual(file_calls[1][1], pytest_ratchet.FALLBACK_FILE_TIMEOUT)

    def test_the_isolation_PASS_budget_is_allowance_aware(self):
        """THE ESCAPE HATCH MUST NOT HAVE A TRAPDOOR.

        The per-file budget is FALLBACK_FILE_TIMEOUT + allowance, so ONE
        declared-slow file can legally consume more than the flat pass
        budget on its own. If the pass still counted in the old currency it
        could exhaust its budget BEFORE reaching that file -- and the
        "fallback budget exhausted" path would then re-declare the very file
        the allowance exists to defend as BROKEN, with less signal than
        before.
        """
        self.assertEqual(
            pytest_ratchet.fallback_budget_seconds([Path(self.HARNESS)]),
            pytest_ratchet.FALLBACK_BUDGET_SECONDS + self.ALLOWANCE,
        )

    def test_a_declared_slow_file_is_still_measured_when_the_pass_budget_is_gone(self):
        """THE SAME THING, THROUGH THE WIRING.

        A test that only exercises the pure helper would still be GREEN if
        the CALL SITE reverted to the flat budget -- the helper would be
        intact and correct while the runner kept using the old currency.
        So this drives `run_chunk_with_fallback` itself, with the pass
        budget already exhausted, and requires the declared-slow file to
        still be MEASURED rather than declared dead.

        With the flat budget the loop breaks on its first check and the file
        lands in `dead` -- which the runner reports as BROKEN. That is the
        trapdoor, and it is exactly what this test forbids.
        """
        calls = []

        def fake_run(files, junit, timeout=None):
            calls.append(([str(f) for f in files], timeout))
            if len(files) > 1:
                # The CHUNK times out, so the isolation pass runs.
                return -1, "TIMEOUT"
            junit.write_text("<testsuites/>", encoding="utf-8")
            return 0, ""

        original = pytest_ratchet.FALLBACK_BUDGET_SECONDS
        try:
            # The pass budget is already spent.
            pytest_ratchet.FALLBACK_BUDGET_SECONDS = 0
            with tempfile.TemporaryDirectory() as tmp:
                with mock.patch.object(pytest_ratchet, "run_pytest", fake_run):
                    findings, dead = pytest_ratchet.run_chunk_with_fallback(
                        "grp",
                        [Path(self.HARNESS), Path(self.OTHER)],
                        Path(tmp),
                        1,
                    )
        finally:
            pytest_ratchet.FALLBACK_BUDGET_SECONDS = original
        self.assertEqual(
            dead, [],
            "the declared-slow file was declared BROKEN because the flat "
            "pass budget was exhausted -- the allowance has a trapdoor",
        )
        self.assertEqual(findings, [])
        measured = [
            f.replace(chr(92), "/") for call, _timeout in calls for f in call
        ]
        self.assertIn(self.HARNESS, measured, "the isolation pass never ran")

    def test_the_isolation_PASS_budget_without_an_allowance_is_exactly_the_default(self):
        """The default path must be PROVABLY unchanged."""
        self.assertEqual(
            pytest_ratchet.fallback_budget_seconds([Path(self.OTHER)]),
            pytest_ratchet.FALLBACK_BUDGET_SECONDS,
        )

    def test_the_isolation_PASS_budget_is_the_sum_over_the_files_in_the_chunk(self):
        self.assertEqual(
            pytest_ratchet.fallback_budget_seconds(
                [Path(self.OTHER), Path(self.HARNESS)]
            ),
            pytest_ratchet.FALLBACK_BUDGET_SECONDS + self.ALLOWANCE,
        )

    def test_the_pass_budget_falls_back_exactly_when_the_entry_is_removed(self):
        """NEGATIVE CONTROL for the pass budget: with the entry gone from the
        config, the pass budget falls back to EXACTLY the old value."""
        original = pytest_ratchet.SLOW_FILES
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cfg = Path(tmp) / "_slow_files.yaml"
                cfg.write_text(
                    "slow_files:\n"
                    "  pmoves/tests/tools/test_something_else.py: 30\n",
                    encoding="utf-8",
                )
                pytest_ratchet.SLOW_FILES = cfg
                self.assertEqual(
                    pytest_ratchet.fallback_budget_seconds([Path(self.HARNESS)]),
                    pytest_ratchet.FALLBACK_BUDGET_SECONDS,
                )
        finally:
            pytest_ratchet.SLOW_FILES = original

    def test_an_unparseable_entry_is_reported_not_silently_dropped(self):
        """A budget-owning line that fails to parse must NOT vanish.

        A typo'd path means the file silently loses its allowance, and CI
        re-reports it as BROKEN with less signal than before. The parser
        quotes the raw line so the mistake is visible.
        """
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "_slow_files.yaml"
            cfg.write_text(
                "slow_files:\n"
                "  pmoves/tests/tools/test_typo.py: 600s\n",
                encoding="utf-8",
            )
            stderr = io.StringIO()
            with mock.patch.object(pytest_ratchet.sys, "stderr", stderr):
                entries = pytest_ratchet.load_slow_file_entries(cfg)
        self.assertEqual(entries, {})
        self.assertIn("test_typo.py", stderr.getvalue())
        self.assertIn("600s", stderr.getvalue())

    def test_a_prose_line_outside_the_block_is_not_reported(self):
        """Only a line INSIDE the block is a budget-owning line. A top-level
        key that is not `slow_files:` is not this parser's business."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "_slow_files.yaml"
            cfg.write_text(
                "other_section:\n"
                "  something: not-a-number\n"
                "slow_files:\n"
                "  pmoves/tests/tools/test_ok.py: 30\n",
                encoding="utf-8",
            )
            stderr = io.StringIO()
            with mock.patch.object(pytest_ratchet.sys, "stderr", stderr):
                entries = pytest_ratchet.load_slow_file_entries(cfg)
        self.assertIn("pmoves/tests/tools/test_ok.py", entries)
        self.assertNotIn("not-a-number", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()


# ── per-file fallback for a timed-out chunk ─────────────────────────────────
#
# A timed-out chunk is killed before pytest writes its JUnit report, so treating
# the timeout as one opaque "no report" discards every result in the chunk.
# Measured on 2026-08-19: `pmoves/tests [1]` timed out on every run on record,
# and isolating its 20 files per-file recovered 113 findings (104 FAIL, 9 ERROR)
# that had never once been reported, narrowing the unmeasured set to the 3 files
# that actually hang.

class _FakeRun:
    """Stands in for run_pytest: writes a report for every file except the hangs.

    `aborts` names files that make pytest exit 3 (INTERNALERROR). Like the real
    thing, an aborting run still WRITES a report -- partial -- which is the
    whole trap: a chunk containing one abort returns 3 with a report present.
    """

    def __init__(self, hangs, chunk_times_out=True, aborts=(), abort_writes_report=True):
        self.hangs = set(hangs)
        self.aborts = set(aborts)
        self.chunk_times_out = chunk_times_out
        self.abort_writes_report = abort_writes_report
        self.calls = []

    def _abort(self, junit):
        if self.abort_writes_report:
            junit.write_text("<testsuites/>", encoding="utf-8")
        return 3, "INTERNALERROR> SystemExit: 1"

    def __call__(self, files, junit, timeout=None):
        self.calls.append(([str(f) for f in files], timeout))
        if len(files) > 1:
            if any(str(f) in self.aborts for f in files):
                return self._abort(junit)
            if self.chunk_times_out:
                return -1, "TIMEOUT"
            junit.write_text("<testsuites/>", encoding="utf-8")
            return 0, ""
        if str(files[0]) in self.hangs:
            return -1, "TIMEOUT"
        if str(files[0]) in self.aborts:
            return self._abort(junit)
        junit.write_text("<testsuites/>", encoding="utf-8")
        return 0, ""


def _run_fallback(monkeypatch, tmp_path, files, fake, parsed=None):
    monkeypatch.setattr(pytest_ratchet, "run_pytest", fake)
    monkeypatch.setattr(pytest_ratchet, "parse_junit",
                        lambda j: list(parsed or []))
    return pytest_ratchet.run_chunk_with_fallback("grp", [Path(f) for f in files], tmp_path, 1)


def test_timed_out_chunk_is_retried_per_file(monkeypatch, tmp_path):
    files = ["a.py", "b.py", "c.py"]
    fake = _FakeRun(hangs=[])
    findings, dead = _run_fallback(monkeypatch, tmp_path, files, fake)
    assert dead == []
    # one chunk attempt + one per file
    assert len(fake.calls) == 1 + len(files)


def test_only_the_hanging_file_stays_unmeasured(monkeypatch, tmp_path):
    """The whole point: 1 hang must not cost the other files their results."""
    files = ["a.py", "hang.py", "c.py"]
    fake = _FakeRun(hangs=["hang.py"])
    findings, dead = _run_fallback(monkeypatch, tmp_path, files, fake)
    assert dead == ["hang.py"]


def test_dead_label_names_the_file_not_the_chunk(monkeypatch, tmp_path):
    """A positional label like `pmoves/tests [1]` cannot tell anyone WHAT hangs."""
    fake = _FakeRun(hangs=["hang.py"])
    _, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "hang.py"], fake)
    assert dead == ["hang.py"]
    assert not any("[" in d for d in dead)


def test_findings_from_reporting_files_are_kept(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=["hang.py"])
    finding = {"kind": "FAIL", "where": "x", "name": "y", "detail": ""}
    findings, _ = _run_fallback(monkeypatch, tmp_path, ["a.py", "hang.py"], fake,
                                parsed=[finding])
    # a.py reports (1 finding); hang.py does not
    assert findings == [finding]


def test_fallback_uses_the_shorter_per_file_timeout(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=[])
    _run_fallback(monkeypatch, tmp_path, ["a.py", "b.py"], fake)
    chunk_call, *file_calls = fake.calls
    assert chunk_call[1] is None                      # chunk uses the group default
    assert all(t == pytest_ratchet.FALLBACK_FILE_TIMEOUT for _, t in file_calls)


def test_no_fallback_when_the_chunk_reports(monkeypatch, tmp_path):
    """A healthy chunk must not pay the isolation cost."""
    fake = _FakeRun(hangs=[], chunk_times_out=False)
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "b.py"], fake)
    assert dead == []
    assert len(fake.calls) == 1


def test_non_timeout_failure_is_not_retried(monkeypatch, tmp_path):
    """An unimportable conftest fails identically per file — isolating it would
    burn the budget to learn nothing, so the group is reported as-is."""
    def broken(files, junit, timeout=None):
        return 4, "conftest ImportError"
    monkeypatch.setattr(pytest_ratchet, "run_pytest", broken)
    findings, dead = pytest_ratchet.run_chunk_with_fallback(
        "grp", [Path("a.py"), Path("b.py")], tmp_path, 1)
    assert dead == ["grp"] and findings == []


def test_single_file_group_is_not_retried(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=["only.py"])
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["only.py"], fake)
    assert dead == ["grp"]
    assert len(fake.calls) == 1


def test_budget_exhaustion_reports_the_rest_as_unmeasured(monkeypatch, tmp_path):
    """Stopping silently at the budget would reintroduce exactly the defect this
    function exists to fix."""
    monkeypatch.setattr(pytest_ratchet, "FALLBACK_BUDGET_SECONDS", 0)
    fake = _FakeRun(hangs=[])
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "b.py"], fake)
    assert set(dead) == {"a.py", "b.py"}
    assert len(fake.calls) == 1        # chunk only; no file ever ran


# ── a chunk aborted by pytest INTERNALERROR (exit 3) ────────────────────────
#
# Unlike a timeout, an aborted session still writes its JUnit report, holding
# only what was collected before the abort. Measured 2026-11-25 (Merge Gate
# python-tests, run 45044058125): pmoves/tools/test_all_tts_engines.py called
# sys.exit(1) at import, chunk `pmoves [4]` returned 3 with a report of 3
# collection errors, and the other 19 files read as having no failures. When a
# new test file shifted the chunk boundary, 11 baselined errors moved into that
# chunk and were reported STALE -- "fixed". A partial report is not a report.

def _internal_errors(findings):
    return [f for f in findings if f["name"] == "<internal-error>"]


def test_partial_report_after_an_abort_is_not_trusted(monkeypatch, tmp_path):
    """The trap: exit 3 WITH a report present. The chunk must still be isolated."""
    fake = _FakeRun(hangs=[], aborts=["abort.py"])
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "abort.py", "c.py"], fake)
    assert len(fake.calls) == 1 + 3          # chunk, then one per file
    assert dead == []                        # nothing is unmeasured: we know what aborted


def test_the_aborting_file_is_a_finding_keyed_on_the_file(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=[], aborts=["abort.py"])
    findings, _ = _run_fallback(monkeypatch, tmp_path, ["a.py", "abort.py", "c.py"], fake)
    errs = _internal_errors(findings)
    assert [f["where"] for f in errs] == ["abort.py"]
    assert errs[0]["kind"] == "ERROR"
    assert pytest_ratchet._key(errs[0]) == "ERROR|abort.py|<internal-error>"
    assert "SystemExit" in errs[0]["detail"]


def test_siblings_of_an_aborting_file_keep_their_results(monkeypatch, tmp_path):
    """The point of isolating: one sys.exit must not cost 19 files their results."""
    fake = _FakeRun(hangs=[], aborts=["abort.py"])
    finding = {"kind": "FAIL", "where": "x", "name": "y", "detail": ""}
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "abort.py"], fake,
                                   parsed=[finding])
    # a.py reports its finding; abort.py reports its (partial) report AND the abort
    assert findings.count(finding) == 2
    assert len(_internal_errors(findings)) == 1
    assert dead == []


def test_single_file_abort_is_recorded_not_dead(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=[], aborts=["only.py"])
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["only.py"], fake)
    assert dead == []
    assert [f["where"] for f in _internal_errors(findings)] == ["only.py"]
    assert len(fake.calls) == 1


def test_abort_and_hang_in_one_chunk_are_told_apart(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=["hang.py"], aborts=["abort.py"])
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "abort.py", "hang.py"], fake)
    assert dead == ["hang.py"]
    assert [f["where"] for f in _internal_errors(findings)] == ["abort.py"]


def test_abort_without_any_report_is_still_a_finding(monkeypatch, tmp_path):
    """pytest usually writes a partial report on INTERNALERROR; when it does not
    (killed harder, or junitxml itself is what broke), the abort is still keyed
    on the file rather than lost."""
    fake = _FakeRun(hangs=[], aborts=["abort.py"], abort_writes_report=False)
    finding = {"kind": "FAIL", "where": "x", "name": "y", "detail": ""}
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "abort.py"], fake,
                                   parsed=[finding])
    assert dead == []
    assert findings.count(finding) == 1          # a.py only; abort.py had no report
    assert [f["where"] for f in _internal_errors(findings)] == ["abort.py"]


def test_single_file_abort_without_a_report_is_recorded_not_dead(monkeypatch, tmp_path):
    fake = _FakeRun(hangs=[], aborts=["only.py"], abort_writes_report=False)
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["only.py"], fake)
    assert dead == []
    assert [f["where"] for f in _internal_errors(findings)] == ["only.py"]


def test_every_file_aborting_alone_is_one_dead_group_not_n_findings(monkeypatch, tmp_path):
    """A conftest or plugin hook raising fails identically for every file. That is
    the session, not a file; N per-file findings would key one breakage N ways."""
    fake = _FakeRun(hangs=[], aborts=["a.py", "b.py", "c.py"])
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "b.py", "c.py"], fake)
    assert dead == ["grp"]
    assert findings == []
    assert len(fake.calls) == 1 + 3            # it still had to look, per file


def test_internal_error_detail_is_the_last_output_line_capped(monkeypatch, tmp_path):
    out = "junk\nINTERNALERROR> " + "x" * 400 + "\n\n"
    f = pytest_ratchet._internal_error_finding(Path("abort.py"), out)
    assert f["detail"].startswith("INTERNALERROR>")
    assert len(f["detail"]) == 160
    assert pytest_ratchet._internal_error_finding(Path("abort.py"), "")["detail"] \
        == "pytest exited 3 (INTERNALERROR)"


# ── a partial report is not a complete one (residual gap after #3517) ───────
#
# #3517 stopped trusting the report of an exit-3 (INTERNALERROR) session. Exit 3
# is not the only early stop that leaves a report on disk: `pytest.exit()` mid-
# session returns whatever code it is given (0 included), and a KeyboardInterrupt
# returns 2. Both write a JUnit report holding only what ran before the stop.
# Measured locally with pytest 9 on the exact flags run_pytest() passes:
#   pytest.exit("stop", returncode=0) in the 2nd of 3 tests -> rc 0, "1 passed",
#       then "!!!!! _pytest.outcomes.Exit: stop !!!!!" as the last line
#   raise KeyboardInterrupt -> rc 2, "!!!!! KeyboardInterrupt !!!!!"
#   module-level pytest.exit() -> rc 1, "ERROR test_x.py - _pytest.outcomes.Exit"
#       (a collection error; the rest of the session runs; NOT an abort)

EXIT_BANNER = "!!!!!!!!!!!!!!!!!!!! _pytest.outcomes.Exit: stop here !!!!!!!!!!!!!!!!!!!!"
KBD_BANNER = "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!! KeyboardInterrupt !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"


def _report(tmp_path, name="r.xml"):
    p = tmp_path / name
    p.write_text("<testsuites/>", encoding="utf-8")
    return p


def test_complete_report_needs_an_allowed_exit_code(tmp_path):
    junit = _report(tmp_path)
    for rc in (0, 1, 5):
        assert pytest_ratchet.report_is_complete(junit, rc, "1 passed in 0.1s")
    for rc in (2, 3, 4, -1, 7, -11):
        assert not pytest_ratchet.report_is_complete(junit, rc, "")


def test_complete_report_needs_a_report_on_disk(tmp_path):
    assert not pytest_ratchet.report_is_complete(tmp_path / "missing.xml", 0, "")


def test_an_abort_banner_makes_exit_0_untrusted(tmp_path):
    """pytest.exit(returncode=0) mid-session: exit 0, a report, and a banner."""
    junit = _report(tmp_path)
    out = ".\n1 passed in 0.19s\n" + EXIT_BANNER + "\n"
    assert not pytest_ratchet.report_is_complete(junit, 0, out)
    assert not pytest_ratchet.report_is_complete(junit, 1, out)
    assert pytest_ratchet.session_aborted(junit, 0, out)


def test_interrupt_and_internalerror_banners_are_aborts(tmp_path):
    junit = _report(tmp_path)
    for out in (KBD_BANNER,
                "!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!",
                "INTERNALERROR> Traceback (most recent call last):"):
        assert not pytest_ratchet.report_is_complete(junit, 0, out), out
        assert pytest_ratchet.session_aborted(junit, 1, out), out


def test_banner_words_mid_line_are_not_a_banner(tmp_path):
    """Line-anchored on purpose. A module-level pytest.exit() is reported as a
    collection error of that module, and a test may be NAMED after an abort."""
    junit = _report(tmp_path)
    out = ("ERROR test_c.py - _pytest.outcomes.Exit: module level\n"
           "FAILED test_x.py::test_KeyboardInterrupt_is_handled - assert 0\n"
           "FAILED test_y.py::test_z - AssertionError: INTERNALERROR> in a message\n"
           "1 failed, 1 error in 0.05s\n")
    assert pytest_ratchet.report_is_complete(junit, 1, out)
    assert not pytest_ratchet.session_aborted(junit, 1, out)


def test_session_aborted_excludes_timeouts_and_usage_errors(tmp_path):
    junit = _report(tmp_path)
    assert not pytest_ratchet.session_aborted(junit, -1, "TIMEOUT")
    assert not pytest_ratchet.session_aborted(tmp_path / "none.xml", 4, "usage")
    assert pytest_ratchet.session_aborted(tmp_path / "none.xml", 2, "")
    assert pytest_ratchet.session_aborted(tmp_path / "none.xml", 3, "")
    # a report on disk under a code a completed session never gives
    assert pytest_ratchet.session_aborted(junit, 7, "")
    # a crash that wrote nothing is not an abort: it stays a dead unit
    assert not pytest_ratchet.session_aborted(tmp_path / "none.xml", -11, "")


class _ScriptedRun:
    """run_pytest stand-in. `chunk` and `per_file` are (rc, output, writes_report)."""

    def __init__(self, chunk, per_file=None, default=(0, "", True)):
        self.chunk = chunk
        self.per_file = dict(per_file or {})
        self.default = default
        self.calls = []

    def __call__(self, files, junit, timeout=None):
        self.calls.append([str(f) for f in files])
        rc, out, writes = (self.chunk if len(files) > 1
                           else self.per_file.get(str(files[0]), self.default))
        if writes:
            junit.write_text("<testsuites/>", encoding="utf-8")
        return rc, out


def test_chunk_stopped_by_pytest_exit_0_is_isolated(monkeypatch, tmp_path):
    """The residual gap: rc 0 with a partial report used to be the whole chunk."""
    exit_out = ".\n1 passed in 0.1s\n" + EXIT_BANNER
    fake = _ScriptedRun(chunk=(0, exit_out, True),
                        per_file={"stop.py": (0, exit_out, True)})
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "stop.py", "c.py"], fake)
    assert len(fake.calls) == 1 + 3            # chunk, then one per file
    assert dead == []
    errs = _internal_errors(findings)
    assert [pytest_ratchet._key(f) for f in errs] == ["ERROR|stop.py|<internal-error>"]
    assert "_pytest.outcomes.Exit" in errs[0]["detail"]   # the banner, not "1 passed"


def test_chunk_stopped_by_pytest_exit_1_is_isolated(monkeypatch, tmp_path):
    exit_out = "F\n1 failed in 0.1s\n" + EXIT_BANNER
    fake = _ScriptedRun(chunk=(1, exit_out, True),
                        per_file={"stop.py": (1, exit_out, True)})
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "stop.py"], fake)
    assert len(fake.calls) == 1 + 2
    assert [f["where"] for f in _internal_errors(findings)] == ["stop.py"]


def test_keyboard_interrupt_chunk_is_isolated(monkeypatch, tmp_path):
    fake = _ScriptedRun(chunk=(2, KBD_BANNER, True),
                        per_file={"kbd.py": (2, KBD_BANNER, True)})
    finding = {"kind": "FAIL", "where": "x", "name": "y", "detail": ""}
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "kbd.py"], fake,
                                   parsed=[finding])
    assert dead == []
    assert [f["where"] for f in _internal_errors(findings)] == ["kbd.py"]
    assert findings.count(finding) == 2        # a.py, and kbd.py's partial report


def test_single_file_interrupt_is_a_finding_not_a_pass(monkeypatch, tmp_path):
    fake = _ScriptedRun(chunk=None, per_file={"only.py": (2, KBD_BANNER, True)})
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["only.py"], fake)
    assert dead == []
    errs = _internal_errors(findings)
    assert [pytest_ratchet._key(f) for f in errs] == ["ERROR|only.py|<internal-error>"]
    assert "KeyboardInterrupt" in errs[0]["detail"]


def test_single_file_interrupt_without_a_report_is_still_a_finding(monkeypatch, tmp_path):
    fake = _ScriptedRun(chunk=None, per_file={"only.py": (2, "", False)})
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["only.py"], fake)
    assert dead == []
    assert _internal_errors(findings)[0]["detail"] == "pytest session aborted (exit 2)"


def test_module_level_exit_is_trusted_as_a_collection_error(monkeypatch, tmp_path):
    """Not an abort: the session ran, so the chunk is NOT re-run per file."""
    out = ("F\nERROR test_c.py - _pytest.outcomes.Exit: module level\n"
           "1 failed, 1 error in 0.05s\n")
    fake = _ScriptedRun(chunk=(1, out, True))
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "test_c.py"], fake)
    assert len(fake.calls) == 1 and dead == []
    assert _internal_errors(findings) == []


def test_report_under_an_undefined_exit_code_is_not_trusted(monkeypatch, tmp_path):
    fake = _ScriptedRun(chunk=(7, "", True), per_file={"odd.py": (7, "", True)})
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "odd.py"], fake)
    assert len(fake.calls) == 1 + 2
    assert [f["where"] for f in _internal_errors(findings)] == ["odd.py"]


def test_usage_error_with_a_report_stays_a_dead_group(monkeypatch, tmp_path):
    """Exit 4 is the conftest/plugin failing for every file: not isolated."""
    fake = _ScriptedRun(chunk=(4, "ERROR: usage", True))
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "b.py"], fake)
    assert dead == ["grp"] and findings == []
    assert len(fake.calls) == 1


def _pinned_report(tmp_path):
    """Root the child pytest at tmp_path; return the JUnit path to write.

    Without an ini, rootdir stays at the repo root (run_pytest's cwd), and the
    confcutdir defaults to it (`_pytest/config/__init__.py`, 9.2.0). When the
    repo and %TEMP% sit on different drives, every ancestor of tmp_path then
    passes `_is_in_confcutdir`, so collection (`_pytest/main.py`, the
    argpath.parents loop) scans the SHARED system Temp folder -- and another
    process deleting a `.tmpXXXX` mid-scan turned into a FileNotFoundError
    collection error: 4 of 20 local loops. With a `pytest.ini` here,
    locate_config() finds it first, rootdir and confcutdir become tmp_path,
    and the `-o` overrides run_pytest passes still apply on top of it."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    return tmp_path / "r.xml"


def test_real_pytest_exit_0_leaves_a_report_that_is_not_trusted(tmp_path):
    """Against a REAL pytest, with the flags run_pytest() passes: the banner the
    regex keys on is what pytest actually prints, and the report really is on
    disk with exit 0 -- the shape that used to be read as complete."""
    test = tmp_path / "test_stops.py"
    test.write_text(
        "import pytest\n"
        "def test_one():\n    pass\n"
        "def test_two():\n    pytest.exit('stop here', returncode=0)\n"
        "def test_three():\n    assert False\n", encoding="utf-8")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest([test], junit, timeout=120)
    assert rc == 0 and junit.is_file(), out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    assert pytest_ratchet.session_aborted(junit, rc, out)


def test_real_module_level_exit_is_a_trusted_collection_error(tmp_path):
    (tmp_path / "test_mod_exit.py").write_text(
        "import pytest\npytest.exit('module level', returncode=0)\n", encoding="utf-8")
    (tmp_path / "test_fails.py").write_text(
        "def test_f():\n    assert False\n", encoding="utf-8")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest(
        [tmp_path / "test_mod_exit.py", tmp_path / "test_fails.py"], junit, timeout=120)
    assert rc == 1, out
    assert pytest_ratchet.report_is_complete(junit, rc, out), out


# ── the stale check while a unit produced no report ─────────────────────────
#
# A unit with no report takes its baselined failures out of `live` without
# fixing them. Reporting them STALE told the operator to delete real entries,
# re-blinding the gate the moment the unit reported again. They are withheld
# from the stale list instead -- printed in full, and still failing the gate.
# NARROWED to the dead units' own files, because CI has a baselined hang on
# every run (test_voice_relay_e2e.py, Merge Gate run 46310609839, "1 produced
# no report"): a blanket skip would turn the stale check off for the whole repo.
# Withholding is the fail-open direction, so an ambiguous key is STALE.

import json  # noqa: E402
import os  # noqa: E402

HANG = "pmoves/tests/integration/test_voice_relay_e2e.py"
GROUP = "pmoves/services/semantic-cache/tests"
CACHE = f"{GROUP}/test_cache.py"
CACHE_EXTRA = "pmoves/services/semantic-cache/tests_more/test_cache_extra.py"
CACHE_EXTRA_SAME_DIR = f"{GROUP}/test_cache_extra.py"
BRIDGE = "pmoves/tests/a2ui/test_bridge.py"
PLANS = "pmoves/docs/PMOVES.AI PLANS/PMOVES/yt/test_integration.py"
FILES = [Path(p) for p in (HANG, CACHE, CACHE_EXTRA, BRIDGE, PLANS)]

K_HARNESS = f"ERROR|{HANG}|<pytest-harness>"
K_GROUP_HARNESS = f"ERROR|{GROUP}|<pytest-harness>"
K_HIDDEN = "ERROR|services.semantic-cache.tests.test_cache.TestCache|test_hit"
K_SIBLING = "FAIL|services.semantic-cache.tests_more.test_cache_extra.T|test_x"
K_FIXED = "FAIL|tests.a2ui.test_bridge|test_fixed_elsewhere"
K_LIVE = pytest_ratchet._key(F_FAIL)


def _gate(monkeypatch, capsys, findings, dead, baseline, argv=(), files=FILES,
          groups=None):
    """Drive main() with run_chunk_with_fallback stubbed. Like the real loop,
    main() itself adds the `<pytest-harness>` finding for every dead label.

    `groups` maps group label -> files; `dead` maps group label -> the dead
    labels that group returns (a list means: all from the first group)."""
    groups = groups or {"grp": list(files)}
    if not isinstance(dead, dict):
        dead = {next(iter(groups)): list(dead)}
    first = next(iter(sorted(groups)))
    monkeypatch.setattr(pytest_ratchet, "discover_test_files", lambda: list(files))
    monkeypatch.setattr(pytest_ratchet, "group_files", lambda fs: dict(groups))
    monkeypatch.setattr(
        pytest_ratchet, "run_chunk_with_fallback",
        lambda group, gfiles, tmp, i: (list(findings) if group == first else [],
                                       list(dead.get(group, []))))
    monkeypatch.setattr(pytest_ratchet, "load_baseline", lambda: set(baseline))
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py", *argv])
    rc = pytest_ratchet.main()
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


# A group whose chunk [2] is dead as a whole (usage error / crash / every file
# aborting): the dead unit is THOSE files, never the group directory.
G_FILES = {
    "pmoves [1]": [Path(BRIDGE), Path(HANG)],
    "pmoves [2]": [Path(CACHE), Path(CACHE_EXTRA)],
}
G_ALL = [f for fs in G_FILES.values() for f in fs]


def test_key_files_resolves_dotted_and_path_keys():
    kf = pytest_ratchet.key_files
    assert kf(K_HIDDEN, FILES) == [CACHE]                     # rootdir pmoves/
    assert kf("FAIL|pmoves.tests.a2ui.test_bridge|t", FILES) == [BRIDGE]  # rootdir = repo
    assert kf(f"ERROR|{CACHE}|<internal-error>", FILES) == [CACHE]        # path key
    assert kf(K_GROUP_HARNESS, FILES) == [CACHE]              # directory path key
    assert kf("ERROR|docs.PMOVES.AI PLANS.PMOVES.yt.test_integration|t", FILES) == [PLANS]
    assert kf("FAIL|services.gone.tests.test_deleted|t", FILES) == []
    assert kf(f"ERROR|{GROUP}/test_gone.py|<internal-error>", FILES) == []


def test_sibling_module_with_a_shared_prefix_is_not_withheld():
    """tests.test_cache vs tests.test_cache_extra: whole parts, never a prefix."""
    stale, withheld = pytest_ratchet.split_stale({K_SIBLING}, [CACHE], FILES)
    assert withheld == [] and stale == [K_SIBLING]
    # and a dotted key for the dead file itself IS withheld
    stale, withheld = pytest_ratchet.split_stale({K_HIDDEN}, [CACHE], FILES)
    assert withheld == [K_HIDDEN] and stale == []


def test_same_dir_sibling_file_with_a_shared_prefix_is_not_withheld_dotted():
    """Dead unit .../tests/test_cache.py; stale key in .../tests/test_cache_extra."""
    files = [*FILES, Path(CACHE_EXTRA_SAME_DIR)]
    key = "FAIL|services.semantic-cache.tests.test_cache_extra.TestX|test_y"
    assert pytest_ratchet.key_files(key, files) == [CACHE_EXTRA_SAME_DIR]
    stale, withheld = pytest_ratchet.split_stale({key}, [CACHE], files)
    assert withheld == [] and stale == [key]


def test_same_dir_sibling_file_with_a_shared_prefix_is_not_withheld_path():
    """Same, for a path-shaped key: `test_cache.py` is not a prefix of
    `test_cache_extra.py` for matching purposes."""
    files = [*FILES, Path(CACHE_EXTRA_SAME_DIR)]
    key = f"ERROR|{CACHE_EXTRA_SAME_DIR}|<internal-error>"
    stale, withheld = pytest_ratchet.split_stale({key}, [CACHE], files)
    assert withheld == [] and stale == [key]
    # control: the dead file's own path key IS withheld
    own = f"ERROR|{CACHE}|<internal-error>"
    assert pytest_ratchet.split_stale({own}, [CACHE], files) == ([], [own])


def test_an_ambiguous_key_is_stale_not_withheld():
    """`test_cache.T` could be the dead file OR a same-named file elsewhere.
    Withholding is fail-open, so ambiguity resolves to STALE."""
    twin = Path("pmoves/other/test_cache.py")
    stale, withheld = pytest_ratchet.split_stale(
        {"FAIL|test_cache.T|t"}, [CACHE], [*FILES, twin])
    assert withheld == [] and stale == ["FAIL|test_cache.T|t"]


def test_a_dotted_key_for_a_deleted_file_is_stale():
    stale, withheld = pytest_ratchet.split_stale(
        {"FAIL|services.semantic-cache.tests.test_gone|t"}, [CACHE], FILES)
    assert stale and not withheld


def test_a_path_key_for_a_deleted_file_inside_a_dead_directory_is_stale():
    """The docstring's promise: a file that is gone is obsolete, dead dir or not."""
    key = f"ERROR|{GROUP}/test_gone.py|<internal-error>"
    stale, withheld = pytest_ratchet.split_stale({key}, [CACHE], FILES)
    assert stale == [key] and withheld == []


def test_dead_chunk_is_scoped_to_its_own_files_not_its_group(monkeypatch, capsys):
    """`pmoves [2]` dead must not withhold a fixed key from `pmoves [1]`. The
    harness key strips the chunk suffix (`ERROR|pmoves|<pytest-harness>`), and
    scoping by that would make all of pmoves/ one dead unit."""
    baseline = {K_LIVE, K_FIXED, K_HIDDEN, "ERROR|pmoves|<pytest-harness>"}
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], {"pmoves [2]": ["pmoves [2]"]},
                       baseline, argv=["--json"], files=G_ALL, groups=G_FILES)
    payload = json.loads(out)
    assert rc == 1
    assert payload["stale_baseline"] == [K_FIXED]       # bridge is in chunk [1]
    assert payload["stale_withheld"] == [K_HIDDEN]      # test_cache is in chunk [2]
    assert payload["no_report_units"] == ["pmoves [2]"]


def test_two_dead_chunks_are_listed_once_each_by_their_own_label(monkeypatch, capsys):
    groups = {"pmoves [1]": [Path(BRIDGE)], "pmoves [2]": [Path(CACHE)]}
    dead = {"pmoves [1]": ["pmoves [1]"], "pmoves [2]": ["pmoves [2]"]}
    rc, out, err = _gate(monkeypatch, capsys, [F_FAIL], dead,
                         {K_LIVE, "ERROR|pmoves|<pytest-harness>"}, argv=["--json"],
                         files=[Path(BRIDGE), Path(CACHE)], groups=groups)
    payload = json.loads(out)
    assert payload["no_report_units"] == ["pmoves [1]", "pmoves [2]"]
    assert "stale check narrowed: 2 unit(s) produced no report; 0 withheld" in err
    assert rc == 0


def test_stale_inside_a_no_report_unit_is_withheld_and_printed_in_full(monkeypatch, capsys):
    baseline = {K_LIVE, K_HIDDEN, f"ERROR|{CACHE}|<pytest-harness>"}
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [CACHE], baseline)
    assert rc == 1                                  # still fails, as it did when "stale"
    assert "STALE BASELINE" not in out
    assert "UNCONFIRMED" in out and f"  {K_HIDDEN}\n" in out   # the full key
    assert "Do NOT drop these" in out
    assert "stale check narrowed: 1 unit(s) produced no report; 1 withheld" in out


def test_the_dead_units_own_harness_key_is_never_stale_or_withheld(monkeypatch, capsys):
    """main() adds ERROR|<unit>|<pytest-harness> to `live` for every dead unit."""
    cases = (
        ({"grp": FILES}, [HANG], K_HARNESS),                          # a file
        ({GROUP: [Path(CACHE)]}, {GROUP: [GROUP]}, K_GROUP_HARNESS),  # a group
        (G_FILES, {"pmoves [2]": ["pmoves [2]"]}, "ERROR|pmoves|<pytest-harness>"),
    )
    for groups, dead, key in cases:
        files = [f for fs in groups.values() for f in fs]
        rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], dead, {K_LIVE, key},
                           argv=["--json"], files=files, groups=groups)
        payload = json.loads(out)
        assert key not in payload["stale_baseline"], key
        assert key not in payload["stale_withheld"], key
        assert rc == 0, key


def test_real_ci_shape_one_baselined_hang_and_a_fix_elsewhere_fails(monkeypatch, capsys):
    """Merge Gate run 46310609839: 1 unit produced no report (the voice-relay
    hang), its harness key baselined. A baselined failure that was FIXED
    elsewhere must still be STALE and still fail the gate."""
    baseline = {K_LIVE, K_HARNESS, K_FIXED}
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [HANG], baseline)
    assert rc == 1
    assert "STALE BASELINE" in out and f"  {K_FIXED}\n" in out
    assert "UNCONFIRMED" not in out
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [HANG], baseline, argv=["--json"])
    payload = json.loads(out)
    assert rc == 1
    assert payload["stale_baseline"] == [K_FIXED]
    assert payload["stale_withheld"] == []
    assert payload["stale_check_narrowed"] is True
    assert payload["no_report_units"] == [HANG]


def test_baselined_hang_alone_still_passes(monkeypatch, capsys):
    """Today's main: 1 unit produced no report, every key baselined -> PASS."""
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [HANG], {K_LIVE, K_HARNESS})
    assert rc == 0
    assert "PASS" in out
    assert "stale check narrowed: 1 unit(s) produced no report; 0 withheld" in out


def test_json_reports_the_narrowing_and_every_withheld_key(monkeypatch, capsys):
    baseline = {K_LIVE, K_HIDDEN, K_FIXED, K_SIBLING, f"ERROR|{CACHE}|<pytest-harness>"}
    rc, out, err = _gate(monkeypatch, capsys, [F_FAIL], [CACHE], baseline, argv=["--json"])
    payload = json.loads(out)                       # the WHOLE stdout, no slicing
    assert rc == 1
    assert payload["stale_check_narrowed"] is True
    assert "stale_check_skipped" not in payload
    assert payload["stale_withheld"] == [K_HIDDEN]
    assert payload["stale_baseline"] == sorted([K_FIXED, K_SIBLING])
    assert payload["no_report_units"] == [CACHE]
    assert "stale check narrowed" in err            # the human line went to stderr


def test_json_withheld_alone_still_fails(monkeypatch, capsys):
    baseline = {K_LIVE, K_HIDDEN, f"ERROR|{CACHE}|<pytest-harness>"}
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [CACHE], baseline, argv=["--json"])
    payload = json.loads(out)
    assert rc == 1 and payload["stale_baseline"] == [] and payload["new"] == []
    assert payload["stale_withheld"] == [K_HIDDEN]


def test_json_when_everything_reported(monkeypatch, capsys):
    rc, out, err = _gate(monkeypatch, capsys, [F_FAIL], [], {K_LIVE, K_FIXED},
                         argv=["--json"])
    payload = json.loads(out)
    assert rc == 1
    assert payload["stale_baseline"] == [K_FIXED]
    assert payload["stale_check_narrowed"] is False
    assert payload["stale_withheld"] == [] and payload["no_report_units"] == []
    assert "stale check narrowed" not in out + err


def test_json_stdout_is_one_document_with_new_findings(monkeypatch, capsys):
    rc, out, err = _gate(monkeypatch, capsys, [F_FAIL, F_ERR], [HANG], {K_HARNESS},
                         argv=["--json"])
    payload = json.loads(out)
    assert rc == 1 and len(payload["new"]) == 2
    assert "Groups run" in err


def test_json_write_baseline_emits_one_json_document(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(pytest_ratchet, "BASELINE", tmp_path / "kf.yaml")
    monkeypatch.setattr(pytest_ratchet, "REPO_ROOT", tmp_path)
    rc, out, err = _gate(monkeypatch, capsys, [F_FAIL, F_FAIL, F_ERR], [], set(),
                         argv=["--json", "--write-baseline"])
    assert rc == 0
    payload = json.loads(out)                       # the WHOLE stdout: one document
    assert payload == {"kind": "baseline_written", "rc": 0,
                       "baseline_written": 2, "path": "kf.yaml"}
    assert "Baseline written" in err and "Baseline written" not in out
    assert (tmp_path / "kf.yaml").is_file()


def test_json_early_return_with_no_files_emits_one_json_document(monkeypatch, capsys):
    monkeypatch.setattr(pytest_ratchet, "discover_test_files", lambda: [])
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py", "--json"])
    rc = pytest_ratchet.main()
    captured = capsys.readouterr()
    assert rc == 2
    payload = json.loads(captured.out)              # the WHOLE stdout: one document
    assert payload["kind"] == "error" and payload["rc"] == rc == 2
    assert payload["test_files"] == 0
    assert payload["error"] == "no test files discovered"
    assert "no test_*.py discovered" in captured.err
    assert "no test_*.py discovered" not in captured.out


def test_text_mode_early_return_with_no_files_prints_no_json(monkeypatch, capsys):
    monkeypatch.setattr(pytest_ratchet, "discover_test_files", lambda: [])
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py"])
    assert pytest_ratchet.main() == 2
    assert capsys.readouterr().out == ""


# ── banner width, PYTEST_ADDOPTS, and the per-file trust check ──────────────

def _pytest_rule(title, fullwidth=80):
    """pytest's TerminalWriter.sep("!", title), from `_pytest/_io/terminalwriter.py`
    -- verified against 9.2.0 (CI installs pytest unpinned; the real-pytest
    tests below detect drift) -- including the extra trailing bang it
    appends when one more still fits, so the right side is N or N+1."""
    n = max((fullwidth - len(title) - 2) // 2, 1)
    line = "!" * n + " " + title + " " + "!" * n
    if len(line) + 1 <= fullwidth:
        line += "!"
    return line


def test_exit_banner_matches_at_every_reason_length():
    """The rule narrows as the reason grows: 3 bangs at 49 chars, 2 at 50, 1 at
    52+. A minimum bang count read a long-reason pytest.exit() as complete."""
    for n in (1, 49, 50, 51, 52, 60, 120):
        title = "_pytest.outcomes.Exit: " + "r" * n
        line = _pytest_rule(title)
        assert pytest_ratchet.abort_banners("1 passed\n" + line) == [line], n
    assert _pytest_rule("_pytest.outcomes.Exit: " + "r" * 49).startswith("!!! ")
    assert _pytest_rule("_pytest.outcomes.Exit: " + "r" * 50).startswith("!! ")
    assert _pytest_rule("_pytest.outcomes.Exit: " + "r" * 52).startswith("! ")


def test_maxfail_banner_is_an_abort_at_any_width(tmp_path):
    junit = _report(tmp_path)
    for line in ("!!!!!!!!!! stopping after 1 failures !!!!!!!!!!",
                 "! stopping after 2 failures !"):
        assert not pytest_ratchet.report_is_complete(junit, 1, "F\n" + line), line
        assert pytest_ratchet.session_aborted(junit, 1, line), line


def test_real_long_exit_reason_with_returncode_0_is_not_trusted(tmp_path):
    reason = "x" * 64          # pytest prints this with ONE bang each side
    test = tmp_path / "test_long_stop.py"
    test.write_text(
        "import pytest\n"
        "def test_one():\n    pass\n"
        f"def test_two():\n    pytest.exit({reason!r}, returncode=0)\n"
        "def test_three():\n    assert False\n", encoding="utf-8")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest([test], junit, timeout=120)
    assert rc == 0 and junit.is_file(), out
    assert any(ln.startswith("! _pytest.outcomes.Exit") for ln in out.splitlines()), out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out


def test_real_pytest_addopts_x_does_not_shrink_the_run(tmp_path, monkeypatch):
    for i in range(3):
        (tmp_path / f"test_f{i}.py").write_text(
            "def test_f():\n    assert False\n", encoding="utf-8")
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x -k f0")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest(sorted(tmp_path.glob("test_f*.py")), junit,
                                        timeout=120)
    assert rc == 1, out
    assert pytest_ratchet.report_is_complete(junit, rc, out), out
    assert len(pytest_ratchet.parse_junit(junit)) == 3, out
    assert os.environ["PYTEST_ADDOPTS"] == "-x -k f0"     # the caller's env is untouched


def test_real_conftest_maxfail_stop_is_not_trusted(tmp_path):
    (tmp_path / "conftest.py").write_text(
        "def pytest_configure(config):\n    config.option.maxfail = 1\n", encoding="utf-8")
    for i in range(2):
        (tmp_path / f"test_m{i}.py").write_text(
            "def test_m():\n    assert False\n", encoding="utf-8")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest(sorted(tmp_path.glob("test_m*.py")), junit,
                                        timeout=120)
    assert rc == 1 and junit.is_file(), out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    assert pytest_ratchet.session_aborted(junit, rc, out)


def test_real_shouldstop_rc2_is_still_an_abort(tmp_path):
    """pmoves/tests/conftest.py stops the session via `session.shouldstop` when
    the docker guard trips. That must keep reading as an abort (exit 2)."""
    (tmp_path / "conftest.py").write_text(
        "def pytest_runtest_teardown(item, nextitem):\n"
        "    item.session.shouldstop = 'destructive docker call blocked'\n",
        encoding="utf-8")
    test = tmp_path / "test_s.py"
    test.write_text("def test_a():\n    pass\ndef test_b():\n    pass\n", encoding="utf-8")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest([test], junit, timeout=120)
    assert rc == 2, out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    assert pytest_ratchet.session_aborted(junit, rc, out)


def test_per_file_report_under_a_usage_error_is_not_trusted(monkeypatch, tmp_path):
    """In isolation, a file that exits 4 WITH a report on disk is a dead unit.
    "A report exists" is not the trust check; completeness is."""
    fake = _ScriptedRun(chunk=(-1, "TIMEOUT", False),
                        per_file={"bad.py": (4, "ERROR: usage", True)})
    findings, dead = _run_fallback(monkeypatch, tmp_path, ["a.py", "bad.py"], fake)
    assert dead == ["bad.py"]
    assert _internal_errors(findings) == []


# ── --json: one envelope for every document (review nit N1 on #3511) ───────
#
# Three paths print a --json document and their payloads differ. Each one now
# also carries `kind` and `rc` (the exit code main() returns), so a consumer
# branches on `kind` rather than on which keys happen to be present. Additive:
# the old keys are all still there.

def test_every_json_document_carries_kind_and_rc(monkeypatch, capsys, tmp_path):
    docs = []
    # report, passing
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [], {K_LIVE}, argv=["--json"])
    docs.append((rc, json.loads(out), "report", 0))
    # report, failing (a new finding)
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL, F_ERR], [], {K_LIVE}, argv=["--json"])
    docs.append((rc, json.loads(out), "report", 1))
    # --write-baseline
    monkeypatch.setattr(pytest_ratchet, "BASELINE", tmp_path / "kf.yaml")
    monkeypatch.setattr(pytest_ratchet, "REPO_ROOT", tmp_path)
    rc, out, _ = _gate(monkeypatch, capsys, [F_FAIL], [], set(),
                       argv=["--json", "--write-baseline"])
    docs.append((rc, json.loads(out), "baseline_written", 0))
    # no test files
    monkeypatch.setattr(pytest_ratchet, "discover_test_files", lambda: [])
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py", "--json"])
    rc = pytest_ratchet.main()
    docs.append((rc, json.loads(capsys.readouterr().out), "error", 2))

    for rc, payload, kind, want_rc in docs:
        assert payload["kind"] == kind, payload
        assert payload["kind"] in pytest_ratchet.JSON_KINDS
        assert payload["rc"] == rc == want_rc, payload
    # additive: each document still carries its pre-envelope keys
    assert {"test_files", "total", "new", "stale_baseline"} <= set(docs[0][1])
    assert {"baseline_written", "path"} <= set(docs[2][1])
    assert {"test_files", "error"} <= set(docs[3][1])


def test_an_unknown_json_kind_is_refused():
    try:
        pytest_ratchet._emit_json("partial", 0, {})
    except ValueError:
        return
    raise AssertionError("_emit_json accepted a kind outside JSON_KINDS")


# ── the abort banner, validated against pytest's own sep() (nit N2) ────────
#
# The review suggested anchoring on pytest's symmetric trailing bangs to drop
# the false positive `! note: Interrupted handler registered`. Read against
# pytest 9.2.0's TerminalWriter.sep(), a SAME-LINE anchor is fail-open: the
# title is written raw, so a multi-line reason puts the closing bangs on a
# later physical line. abort_banners() pairs the opening run with a closing
# run of N or N+1 bangs on that line or a later one. These run REAL pytest
# through run_pytest() so the banner checked is the banner pytest prints.

import pytest  # noqa: E402

_EXIT_PREFIX = "_pytest.outcomes.Exit: "


def _real_run(tmp_path, test_src, conftest=None):
    if conftest is not None:
        (tmp_path / "conftest.py").write_text(conftest, encoding="utf-8")
    test = tmp_path / "test_banner.py"
    test.write_text(test_src, encoding="utf-8")
    junit = _pinned_report(tmp_path)
    rc, out = pytest_ratchet.run_pytest([test], junit, timeout=120)
    return rc, out, junit


def _fullwidth(columns=80):
    # sep() takes one column off on Windows (see terminalwriter.py).
    return columns - (1 if sys.platform == "win32" else 0)


@pytest.mark.parametrize("title_len, columns", [
    (24, 80),     # short: a wide rule
    (50, 80),     # ~50
    (52, 80),     # ~52
    (77, 80),     # one bang a side; the extra trailing bang no longer fits
    (123, 80),    # wider than the terminal: floored at ONE bang each side
    (123, 200),   # $COLUMNS is honoured: the same title, a wide rule
])
def test_real_exit_banner_is_detected_at_every_title_width(
        tmp_path, monkeypatch, title_len, columns):
    if columns == 80:
        monkeypatch.delenv("COLUMNS", raising=False)
    else:
        monkeypatch.setenv("COLUMNS", str(columns))
    reason = "r" * (title_len - len(_EXIT_PREFIX))
    rc, out, junit = _real_run(
        tmp_path,
        "import pytest\n"
        "def test_one():\n    pass\n"
        f"def test_two():\n    pytest.exit({reason!r}, returncode=0)\n"
        "def test_three():\n    assert False\n")
    assert rc == 0 and junit.is_file(), out
    expected = _pytest_rule(_EXIT_PREFIX + reason, _fullwidth(columns))
    # the transcription of sep() is exactly what pytest printed
    assert pytest_ratchet.abort_banners(out) == [expected], out
    lead = len(expected) - len(expected.lstrip("!"))
    trail = len(expected) - len(expected.rstrip("!"))
    assert lead >= 1 and trail in (lead, lead + 1)
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out


def test_real_multiline_exit_reason_is_detected(tmp_path, monkeypatch):
    """The case a same-line anchor would read as COMPLETE: rc 0, a report on
    disk, and an opening line with no trailing bang at all."""
    monkeypatch.delenv("COLUMNS", raising=False)
    rc, out, junit = _real_run(
        tmp_path,
        "import pytest\n"
        "def test_one():\n    pass\n"
        "def test_two():\n    pytest.exit('first line\\nsecond line', returncode=0)\n"
        "def test_three():\n    assert False\n")
    assert rc == 0 and junit.is_file(), out
    opening = [ln for ln in out.splitlines() if ln.startswith("!")]
    assert len(opening) == 1 and not opening[0].rstrip().endswith("!"), out
    assert any(ln.startswith("second line !") for ln in out.splitlines()), out
    assert pytest_ratchet.abort_banners(out) == opening
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    detail = pytest_ratchet._internal_error_finding(Path("x.py"), out, rc)["detail"]
    assert detail.endswith(_EXIT_PREFIX + "first line"), detail


@pytest.mark.parametrize("reason", ["custom plugin stop", "stop\\nhere"])
def test_real_custom_shouldfail_stop_is_not_trusted(tmp_path, monkeypatch, reason):
    """`session.shouldfail` is not only maxfail's "stopping after N failures":
    any plugin may set it to any text. The session stops (exit 1, a partial
    report) and the banner names no keyword the old pattern knew."""
    monkeypatch.delenv("COLUMNS", raising=False)
    rc, out, junit = _real_run(
        tmp_path,
        "def test_a():\n    pass\ndef test_b():\n    pass\n",
        conftest=(
            "import pytest\n"
            "@pytest.hookimpl(trylast=True)\n"
            "def pytest_runtest_teardown(item, nextitem):\n"
            f"    item.session.shouldfail = '{reason}'\n"))
    assert rc == 1 and junit.is_file(), out
    assert 'tests="1"' in junit.read_text(encoding="utf-8")   # test_b never ran
    assert pytest_ratchet.abort_banners(out), out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    assert pytest_ratchet.session_aborted(junit, rc, out)


def test_real_run_pins_colour_off_whatever_the_shell_says(tmp_path, monkeypatch):
    """PY_COLORS=1 / FORCE_COLOR=1 in the caller's shell made maxfail's red
    banner start with ESC[31m, and that partial report read as complete."""
    monkeypatch.setenv("PY_COLORS", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    rc, out, junit = _real_run(
        tmp_path,
        "def test_a():\n    assert False\ndef test_b():\n    assert False\n",
        conftest="def pytest_configure(config):\n    config.option.maxfail = 1\n")
    assert rc == 1 and junit.is_file(), out
    assert "\x1b[" not in out, out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    assert os.environ["PY_COLORS"] == "1"          # the caller's env is untouched


def test_a_coloured_banner_is_still_a_banner(tmp_path):
    """The second wall: if colour gets through anyway, it is stripped."""
    junit = _report(tmp_path)
    rule = _pytest_rule("stopping after 1 failures")
    out = "\x1b[31mF\x1b[0m\n\x1b[31m" + rule + "\x1b[0m\n1 failed in 0.1s\n"
    assert pytest_ratchet.abort_banners(out) == [rule]
    assert not pytest_ratchet.report_is_complete(junit, 1, out)


def test_a_bang_prefixed_line_without_a_closing_rule_is_not_a_banner(tmp_path):
    """The review's example. The old keyword pattern matched it (fail-closed,
    but a spurious red); sep() never draws a rule without its closing bangs."""
    junit = _report(tmp_path)
    out = ("! note: Interrupted handler registered\n"
           "!! KeyboardInterrupt handler installed\n"
           ".\n1 passed in 0.1s\n")
    assert pytest_ratchet.abort_banners(out) == []
    assert pytest_ratchet.report_is_complete(junit, 0, out)


def test_the_accepted_false_positive_fails_closed(tmp_path):
    """Pinned on purpose: pairing an opening line with a LATER closing rule is
    what catches a multi-line reason, and its price is that a stray `! x`
    followed by a line ending ` !` also pairs. That direction is a spurious
    red (the chunk is isolated), never a false pass."""
    junit = _report(tmp_path)
    out = "! note: retrying\nall done !\n1 passed in 0.1s\n"
    assert pytest_ratchet.abort_banners(out) == ["! note: retrying"]
    assert not pytest_ratchet.report_is_complete(junit, 0, out)


# ── review of #3551: P2 flake, P3-A late exit, P3-B --json scope, P3-E ─────

def test_the_pinned_ini_does_not_override_the_ratchets_own_options(tmp_path):
    """_pinned_report() drops a pytest.ini into the run. The `-o` overrides
    run_pytest passes must still win over it (`_pytest/config/findpaths.py`:
    override_ini is applied to inicfg last), or the pinning would quietly
    change what the ratchet measures."""
    junit = _pinned_report(tmp_path)
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\naddopts = -x -k nothing\nasyncio_mode = strict\n", encoding="utf-8")
    test = tmp_path / "test_opts.py"
    test.write_text(
        "def test_a():\n    assert False\n"
        "def test_b():\n    assert False\n"
        "async def test_c():\n    pass\n", encoding="utf-8")
    rc, out = pytest_ratchet.run_pytest([test], junit, timeout=120)
    assert rc == 1, out
    xml = junit.read_text(encoding="utf-8")
    assert 'tests="3"' in xml and 'failures="2"' in xml, xml   # no -x, no -k
    assert 'skipped="0"' in xml, xml       # asyncio_mode=auto ran the async test
    assert pytest_ratchet.report_is_complete(junit, rc, out), out


def test_real_exit_from_sessionfinish_is_not_trusted(tmp_path, monkeypatch):
    """No `!` rule at all: wrap_session writes `Exit: late` to STDERR and
    returns the exit's own code. Before this, rc 1 with one of three cases in
    the report and no banner was read as a complete run."""
    monkeypatch.delenv("COLUMNS", raising=False)
    rc, out, junit = _real_run(
        tmp_path,
        "def test_a():\n    assert 0\ndef test_b():\n    assert 0\n"
        "def test_c():\n    assert 0\n",
        conftest=(
            "import pytest\n"
            "def pytest_configure(config):\n    config.option.maxfail = 1\n"
            "@pytest.hookimpl(trylast=True)\n"
            "def pytest_sessionfinish(session, exitstatus):\n"
            "    pytest.exit('late', returncode=1)\n"))
    assert rc == 1 and junit.is_file(), out
    assert 'tests="1"' in junit.read_text(encoding="utf-8")
    assert not any(ln.startswith("!") for ln in out.splitlines()), out
    assert pytest_ratchet.abort_banners(out) == ["Exit: late"], out
    assert not pytest_ratchet.report_is_complete(junit, rc, out), out
    assert pytest_ratchet.session_aborted(junit, rc, out)


def test_exit_word_mid_line_is_not_the_wrap_session_report(tmp_path):
    junit = _report(tmp_path)
    out = "ERROR test_c.py - _pytest.outcomes.Exit: module level\n1 error in 0.1s\n"
    assert pytest_ratchet.abort_banners(out) == []
    assert pytest_ratchet.report_is_complete(junit, 1, out)


@pytest.mark.parametrize("argv", [["--json", "--bogus"], ["--js", "--bogus"],
                                  ["--json=yes"]])
def test_json_bad_flag_still_emits_one_json_document(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py", *argv])
    rc = pytest_ratchet.main()
    captured = capsys.readouterr()
    assert rc == 2
    payload = json.loads(captured.out)              # the WHOLE stdout
    assert payload["kind"] == "error" and payload["rc"] == 2, payload
    assert "usage:" in captured.err                 # argparse's own message, on stderr


def test_text_mode_bad_flag_is_argparses_usual_exit(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py", "--bogus"])
    try:
        pytest_ratchet.main()
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("a bad flag without --json must still exit 2")
    assert capsys.readouterr().out == ""


def _malformed_junit_gate(monkeypatch, argv):
    def fake_run(files, junit, timeout=None):
        junit.write_text("<testsuites><testsuite", encoding="utf-8")   # truncated
        return 0, "1 passed in 0.1s"
    monkeypatch.setattr(pytest_ratchet, "discover_test_files", lambda: [Path("t.py")])
    monkeypatch.setattr(pytest_ratchet, "group_files", lambda fs: {"g": list(fs)})
    monkeypatch.setattr(pytest_ratchet, "run_pytest", fake_run)
    monkeypatch.setattr(pytest_ratchet, "load_baseline", lambda: set())
    monkeypatch.setattr(sys, "argv", ["pytest_ratchet.py", *argv])
    return pytest_ratchet.main()


def test_json_uncaught_exception_still_emits_one_json_document(monkeypatch, capsys):
    rc = _malformed_junit_gate(monkeypatch, ["--json"])
    captured = capsys.readouterr()
    assert rc == 2
    payload = json.loads(captured.out)
    assert payload["kind"] == "error" and payload["rc"] == 2, payload
    assert payload["error"].startswith("ParseError: "), payload
    assert "Traceback (most recent call last)" in captured.err


def test_text_mode_uncaught_exception_still_raises(monkeypatch, capsys):
    import xml.etree.ElementTree as ET
    try:
        _malformed_junit_gate(monkeypatch, [])
    except ET.ParseError:
        pass
    else:
        raise AssertionError("text mode must not swallow the exception")
    assert "{" not in capsys.readouterr().out


def _abort_banners_reference(output):
    """The pre-P3-E implementation (forward pass, `closing[i + 1:]` slice), with
    the P3-A `Exit: ` line added, kept verbatim as the equality oracle."""
    lines = pytest_ratchet._ANSI_ESCAPE.sub("", output or "").split(chr(10))
    closing = []
    for line in lines:
        m = pytest_ratchet._RULE_CLOSE.search(line)
        closing.append(len(m.group(1)) if m else 0)
    banners = []
    for i, line in enumerate(lines):
        if line.startswith(("INTERNALERROR>", "Exit: ")):
            banners.append(line)
            continue
        opened = pytest_ratchet._RULE_OPEN.match(line)
        if not opened:
            continue
        n = len(opened.group(1))
        same_line = pytest_ratchet._RULE_CLOSE.search(line, opened.end())
        if same_line and len(same_line.group(1)) in (n, n + 1):
            banners.append(line)
        elif any(c in (n, n + 1) for c in closing[i + 1:]):
            banners.append(line)
    return banners


def test_the_backward_pass_matches_the_forward_reference():
    import random
    rng = random.Random(3551)
    tokens = ["!", "!!", "!!!", "!!!!", " ", "  ", "x", "title", "\n", "\n",
              "Exit: ", "INTERNALERROR>", "\x1b[31m", "\x1b[0m"]
    for _ in range(5000):
        out = "".join(rng.choice(tokens) for _ in range(rng.randint(0, 40)))
        assert pytest_ratchet.abort_banners(out) == _abort_banners_reference(out), repr(out)
    for t in range(1, 130):          # and every real sep() width
        rule = _pytest_rule("r" * t)
        assert pytest_ratchet.abort_banners(rule) == _abort_banners_reference(rule) == [rule]
