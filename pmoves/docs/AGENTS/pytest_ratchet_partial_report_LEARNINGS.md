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
  - **Any number of bangs.** The banner is matched with `!+`, never `!{3,}`. pytest centres the
    title in `max((80 - len(title) - 2) // 2, 1)` bangs per side. A `pytest.exit()` reason of 50
    or more characters prints two bangs, and 52 or more prints one.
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
    hang was dead in every CI run until 2026-12-28 (its nats probes are bounded now), and its
    harness key was baselined for that whole time. A blanket "any dead unit,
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
