# pytest_ratchet_partial_report_LEARNINGS.md

**Lane:** the python-tests ratchet's residual blind spots after #3517. It still read a partial
pytest report as a complete one, called entries inside an unmeasured unit "fixed", and mixed
prose into `--json` stdout.
**Branch:** `fix/pytest-ratchet-blind-chunk`.
**Author:** Z890-CLAUDE.
**Operator:** DARKXSIDE.
**Active dates:** 2026-11-21 → 2026-11-30 (UTC).
**Companion CLAIM row:** `2026-11-30T02:30:28Z` CLAIM `Z890-CLAUDE` branch
`fix/pytest-ratchet-blind-chunk` in `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`, via PR #3508. It
renews the `2026-11-21T18:40:53Z` CLAIM.
**PR:** #3511. It was rebuilt on top of #3517 and replaces the original #3511 design.

## 1. What was blind, and how it was found

PR #3388 (still OPEN) touches three test files. One of them is new:
`pmoves/services/agent_zero/tests/test_controller_connect_log.py`. The other two are modified:
`agent-zero/tests/test_main.py` and `tests/test_common/test_nats_client.py`. In its CI runs the
new file moved the chunk boundary, and the semantic-cache tests landed in the same 20-file chunk as `pmoves/tools/test_all_tts_engines.py`, which called
`sys.exit(1)` at import when `gradio_client` was missing. pytest turned that into INTERNALERROR
(exit 3). The JUnit report came back holding only what was collected before the abort, and the
ratchet trusted it. Every test in the chunk went unmeasured, and 11 baselined semantic-cache
entries were reported **STALE**, with "drop them" as the remedy.

Once the chunk was measured, CI run 44939025760 showed 17 more failures (`test_cipher_layer` 9
FAIL, `test_proxy` 8 ERROR) that had never been measured.

**Credit.** 5090-CLAUDE found the same blind chunk on its own while adopting #3517. The
register NOTE of `2026-11-25T07:20:02Z` records the scope correction: the 11 entries are
**not** fixed and will **not** be dropped. The overlap NOTE of `2026-11-25T10:26:46Z` disclosed
that #3511 had diagnosed the problem two days earlier, and listed what #3511 still carried that
should land. That list, starting with the report-completeness allowlist, is the basis for this
rebuild.

## 2. What #3517 fixed, and the design it chose

#3517 (`14899a382`) stopped trusting the report of an exit-3 session. The chunk is re-run one
file at a time, and the aborting file is recorded as `ERROR|<file>|<internal-error>`.
**Design choice: an abort is a ratchetable finding.** It is visible, keyed on the file, and
baselinable. The original #3511 design was an unbaselinable UNMEASURED kind. The operator chose
#3517's design, so this PR does not bring UNMEASURED back.

## 3. Residual gaps this PR closes

- **(a) Partial reports trusted as complete.** After #3517 the trust rule was `report exists and
  rc != 3`. `pytest.exit(returncode=0|1)` called mid-session, and a KeyboardInterrupt (exit 2),
  also leave a partial report. Measured locally: rc 0, `1 passed`, then
  `!!! _pytest.outcomes.Exit` as the last line.
  A report is now trusted only when both of these hold:
  - rc is 0, 1 or 5;
  - the output has no line-anchored abort banner.

  Anything else that is not a timeout or a usage error goes through #3517's isolation path.
  A module-level `pytest.exit()` is still a trusted collection error: it prints no banner, and
  the rest of the session runs.
  - **Any number of bangs.** The banner is matched with `!+`, never `!{3,}`. pytest puts
    `max((fullwidth - len(title) - 2) // 2, 1)` bangs before the title. A `pytest.exit()` reason
    of 50 or more characters prints two leading bangs at 80 columns, and 52 or more prints one.
    On Windows, where `sep()` subtracts one column, 51 already prints one. The reason is counted
    without the 23-character `_pytest.outcomes.Exit: ` prefix. See §6 for
    the exact geometry, which includes the trailing side and the width.
  - **-x / --maxfail.** `stopping after N failures` (exit 1) counts as an abort.
  - **PYTEST_ADDOPTS is stripped** from the subprocess env. `-o addopts=` does not clear it, so
    `-x` or `-k` from the caller's shell would otherwise stop or shrink the run without leaving
    a trace in the report.
  - **Per-file trust.** In the per-file pass, a file is trusted on report completeness, not on
    "a report exists".
- **(b) Stale check while a unit produced no report.** A baselined key inside such a unit is
  now **withheld**. It is printed in full as UNCONFIRMED ("do NOT drop"), and it still fails the
  gate.
  - **The check is narrowed, not skipped.** Merge Gate python-tests run 46310609839 (PR #3544, on
    main's code) shows `Groups run: 44 (1 produced no report)`. The `test_voice_relay_e2e.py`
    hang is dead in every CI run, and its harness key is baselined. A blanket "any dead unit,
    skip stale" rule would therefore have disabled the stale check permanently.
  - **Matching is kept narrow, because withholding fails open.** A key is withheld only if every
    discovered file it can resolve to is one of the dead units' own files. A dead chunk
    contributes its own file list, never its group directory: `pmoves [4]` is 20 files, not all
    of `pmoves/`. Matching compares whole path parts, so `test_cache` never matches
    `test_cache_extra`.
  - **Ambiguous keys stay STALE, and so do keys for deleted files**, whether the key is a path or
    a dotted name.
  - **Wording.** The output says "stale check narrowed: N unit(s) produced no report; K
    withheld", and the JSON field is `stale_check_narrowed`. It prints on every CI run because
    of the hang, so "skipped" would have been false.
- **(c) JSON purity.** Under `--json`, every human-readable line goes to stderr. That includes
  the narrowing notice, "Baseline written", and the early return when no test files are
  discovered. The tests `json.loads` the whole stdout.
  - **One envelope (follow-up, §6).** Each of the three documents carries `kind` and `rc`:

    | `kind` | `rc` | When | Other keys |
    |---|---|---|---|
    | `report` | 0 or 1 | the gate ran | `test_files`, `total`, `baselined`, `new`, `stale_baseline`, `stale_check_narrowed`, `stale_withheld`, `no_report_units` |
    | `error` | 2 | no `test_*.py` discovered | `test_files` (0), `error` |
    | `baseline_written` | 0 | `--write-baseline` | `baseline_written` (entry count), `path` |

    `rc` is the exit code the process returns. Branch on `kind`. Every key a document carried
    before the envelope is still there, so the change is additive.

## 4. Provenance

- `pmoves/docs/audit/CI_ENFORCEMENT_2026-08-10.md` (#2525): the audit that found python-tests
  could not fail.
- #2526: the ratchet that made it capable of failing.
- `pmoves/docs/audit/INSTRUMENT_TRUST_AUDIT_2026-08-15.md` (#2572, which covers #2538):
  instruments that reported confidently and were wrong.
- Issue #3510: main's red python-tests (flute-gateway / httpx shim), closed by #3517.
- The old #3511 implementation is commit `72dc7fa22`. `git show 72dc7fa22:pmoves/tools/pytest_ratchet.py`
  shows it.
- The pre-rebuild PR head `27e6d0588` is saved as `refs/backup/3511-pre-rebuild`. That ref is
  local only, in the Z890 worktree.
- `pmoves/docs/operations/MERGE_MECHANICS.md`: required checks and how they gate.

## 5. Learnings

- **A dead unit must never be read as a fix.** If a baselined key is missing because nothing ran
  it, that is silence, not a pass. Trust needs proof that the session ran to completion. "A
  report exists" is not that proof.
- **A check that is always true in CI (the dead hang) turns a safety skip into a disabled gate;
  measure CI's real shape before specifying.** The first spec for (b) read as correct, and it
  would have switched the stale check off on every run.
- **Banner width depends on the reason length.** pytest narrows the `!` rule as the title
  grows, so a pattern with a minimum bang count misses long reasons. Test against real pytest
  output, with long reasons, not against a banner copied from one short example.
- **Exit codes cannot be trusted on their own.** `pytest.exit()` chooses its own return code, so
  rc 0 can mean "stopped early". Pair the code with the banner the session actually printed, and
  test it against a real pytest subprocess, not only a fake.

## 6. Follow-up: review nits on #3511 (branch `fix/pytest-ratchet-json-envelope-banner`)

The independent review approved #3511 with two P3 nits. Both were checked against pytest's
source before any edit. The version checked is pytest 9.2.0, which is what CI's unpinned
`pip install -r .github/requirements-tests.txt` resolved in Merge Gate run 46582963108.

- **N1 (three `--json` shapes).** No program consumes `--json` today. The only caller is the
  human-facing `make -C pmoves python-tests-json`. The envelope in §3(c) was added anyway, so
  the first consumer does not have to probe for keys.
- **N2 (the banner pattern was broad).** The review suggested anchoring on pytest's symmetric
  trailing bangs. **Implemented as suggested, that would fail open.** Each point below is from
  the source, and each was confirmed with a real run through `run_pytest()`:
  - Every `!` banner is one `TerminalWriter.sep("!", title)` call. It writes
    `"!"*N + " " + title + " " + "!"*N` and adds one more `!` if that still fits, so the
    trailing side has N or N+1 bangs. N is `max((fullwidth - len(title) - 2) // 2, 1)`. A title
    wider than the terminal therefore gets one bang on each side, never zero. `fullwidth` is
    `$COLUMNS`, or 80 when stdout is a pipe (any value under 40 also becomes 80). On Windows it
    is one less.
  - **The title is written raw.** A multi-line reason such as `pytest.exit("a\nb",
    returncode=0)` puts the opening bangs on the first physical line and the closing bangs on the
    last. Measured result: rc 0, and the first line is
    `!!!!!!!!!!!!!!!! _pytest.outcomes.Exit: first line` with no trailing bang. An anchor that
    requires the closing bangs on the same line reads that partial report as complete.
  - **Fix.** `abort_banners()` matches the shape. A line that opens with N bangs and a space
    counts as a banner only if a closing run of N or N+1 bangs, after a space, ends that line or
    a later one. This catches every form `sep()` can draw. The review's lone
    `! note: Interrupted handler registered` no longer matches. One false positive remains: a
    stray `! x` line followed later by a line ending in ` !`. It is pinned by a test, and it
    fails closed.
- **Two fail-open gaps found during the check, both closed here:**
  - **Custom `session.shouldfail`.** `shouldfail` is not only maxfail's message. Any plugin can
    set it to any text, which stops the session with exit 1 and leaves a partial report. Its
    banner contains none of the old keywords (Exit / KeyboardInterrupt / Interrupted /
    "stopping after"). Measured: `tests="1"` out of 2, and the report was trusted. Matching on
    shape closes this.
  - **Colour.** maxfail and shouldfail banners are drawn with `red=True`. If the caller's shell
    has `PY_COLORS=1` or `FORCE_COLOR=1`, each banner starts with `ESC[31m` and the `^!` anchor
    misses it. Measured: a maxfail stop was trusted. `run_pytest()` now pins `PY_COLORS=0`
    (pytest reads it before `FORCE_COLOR`), and `abort_banners()` strips ANSI escapes as well.
    CI sets neither variable today.
- `Interrupted: N errors during collection` never appears under
  `--continue-on-collection-errors` (`_pytest/main.py`, `pytest_runtestloop`). If it did, it
  would be exit 2, which is already untrusted by exit code alone.
- **Learning: a reviewer's tightening is a spec too, and it needs checking against the source.**
  "Anchor to the symmetric bangs" sounded strictly safer than the pattern it replaced. Checked
  against `sep()`, it opened a false-pass path that the broad pattern had kept closed.

## 7. Review of #3551 (APPROVE-WITH-NITS, no P1)

The review fuzzed pytest 9.2.0's real `sep()` with 580k renders and found no false negatives in
`abort_banners()`. Each nit was checked against the 9.2.0 source before any change.

- **P2: the real-pytest tests were flaky on Windows.** A loop of 20 runs gave 4 failures on
  this host. Each failure was a child collection `FileNotFoundError` on a transient
  `%TEMP%\.tmpXXXX`. The cause has three parts:
  - With no ini file, rootdir stays at the repo root (the `cwd` of `run_pytest`).
  - confcutdir defaults to rootdir (`config/__init__.py`). With the repo on `D:` and `%TEMP%`
    on `C:`, every ancestor of `tmp_path` passes `_is_in_confcutdir`.
  - So the `argpath.parents` loop in `main.py` collects the shared Temp folder, and another
    process can delete a file there mid-scan.

  **Fix.** A `[pytest]` ini is written into `tmp_path` for every real-pytest test: the six from
  #3511 and the newer ones that go through `_real_run`. `locate_config` now finds the ini
  first, rootdir and confcutdir become `tmp_path`, and the `-o` overrides still apply on top
  (a test pins this). Result after the fix: 0 failures in 20. Wall time for the file dropped
  from about 20s to about 9s.
- **P3-A: an exit with no banner.** If `pytest.exit()` is raised from `pytest_sessionfinish`
  (or before the session starts), `wrap_session` writes `Exit: <reason>` to **stderr**
  (`main.py:346/357/373`) and returns the exit's own code. The terminal summary, which would
  have drawn maxfail's banner, never runs. Measured: rc 1, 1 of 3 cases in the report, no `!`
  rule, and the report was trusted. `abort_banners()` now also matches a line that starts with
  `Exit: `. That is the only type name written at those three sites. `run_pytest()` already
  returns stdout plus stderr.
- **P3-B: `--json` on every path.** An argument error and an uncaught exception now each emit
  `kind: "error"`, rc 2. argparse's usage message and the traceback still go to stderr.
  Detecting `--json` follows argparse's prefix rule, so `--js` and `--json=x` count. `--help`
  is the one path left as prose.
- **P3-C / P3-D.** The comments now say "verified against 9.2.0" (CI installs pytest unpinned,
  and the real-pytest tests catch drift) and note the Windows 51-character case.
- **P3-E.** `abort_banners()` is now a single backward pass with a set of closing-run lengths.
  Its behaviour is unchanged: it is checked for equality against the old forward
  implementation on 5000 seeded random inputs and on every `sep()` width.
- **Colour env in the repo.** `pmoves/tools/agent_terminal_theme.py` and `botz_cli.py`, and
  their tests, read only `NO_COLOR` / `FORCE_COLOR`, not `PY_COLORS`. The `PY_COLORS=0` pin
  only reaches pytest's own terminal.
