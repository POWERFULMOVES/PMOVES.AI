# Commit & PR-Readiness Auditor — Delivery Review (2026-10-14)

**Lane:** local-review infra (plans/LOCAL_REVIEW_INFRA_PLAN_2026-10-12.md §4) — deterministic layer under the future local-model reviewer.
**Body:** Delivery (a0-sidecar). Control verifies independently.
**Tool:** `scripts/commit_pr_audit.py` v1.0.0 — zero-LLM, zero-network, stdlib-only, Python 3.11+.

## Design summary

Architecture mirrors `scripts/runbook_drift.py` exactly: named checks produce per-claim
verdict records → each record sealed with sha256 chained to the previous digest → chain
tip becomes `run_digest` → JSON report (`run_digest`, `inputs`, `counts`, `records[]`;
record shape source/kind/claim/verdict/evidence/ts/seal). Verdict vocabulary is
PASS/FAIL/WARN/UNDECIDED (runbook_drift's VERIFIED/DRIFTED/UNDECIDED mapped to the
PR-gate semantics).

Fail-closed contract enforced three ways:
1. every check body defaults to UNDECIDED; PASS/FAIL/WARN require positive evidence;
2. `safe_check()` wraps all 12 checks — any exception collapses that check to UNDECIDED, never PASS (unit-proven);
3. git probe failures at run level (bad revspec, not a repo, unparsable show) exit 2 (operational error).

Secret masking: any token-pattern or secret-class assignment match is rendered as a
4-char prefix + `…(len=N)`, in stdout, report, and evidence. Subject lines are masked a
second time at load (defense-in-depth). Fixture grep proved raw fakes never reach disk.

CLI: `commit_pr_audit.py [rev] [--repo DIR] [--report PATH] [--range A..B]`.
Default `HEAD~1..HEAD`. Bare rev = exactly that commit; `..` = range; exit 0 no FAIL /
1 any FAIL / 2 operational. Human summary prints every non-PASS record with ref:line.

## Check table (all 12 implemented)

| # | kind | scope | FAIL | WARN | evidence |
|---|------|-------|------|------|----------|
| 1 | conventional_commit | subject | non-conventional | merge commit | subject |
| 2 | branch_prefix | current branch | feature/, pr/, p1–p7 | detached/unknown/off-set | branch name |
| 3 | subject_hygiene | subject+body | — | >72 subject, >72 body lines, trailing period, continuation-word opener | line lens |
| 4 | atomicity_heuristic | file set | fix: + empty body + >15 files + ≥3 top dirs | ≥3 concern buckets, body-justification noted | bucket/dir list |
| 5 | secrets_in_diff | added lines | token pattern or secret-class literal | merge not auditable | file:line, masked |
| 6 | env_files_not_committed | changed paths | env.shared/.env*/env.tier-*/*.pem/*.key (no .example) | merge | path list |
| 7 | known_roads | added lines | — | raw docker volume rm / compose up/restart / tailscale status / gh workflow run (make-routed lines exempt) | file:line + canonical target |
| 8 | fail_closed_guards | added lines | ${SECRET_KEY,CHIT_*,MCP_SERVER_TOKEN,NATS_PASS_*,TENSORZERO_*,OPENAI_API_KEY*:-} in compose/env context | same outside compose (PR #3348 precedent) | file:line + var |
| 9 | submodule_pointers | gitlinks (160000) | — | pointer change → run make -C pmoves submodule-integrity | path list |
| 10 | tests_co_change | pmoves/*.py | — | source w/o test co-change (informational) | path list |
| 11 | generated_files | changed paths | — | *.generated, __pycache__/, .pytest_cache/, *.pyc, *.lock outside allowlist | path list |
| 12 | large_commit | size vs body | — | >20 files or >400 insertions without multi-line body | counts |

Merge commits: diff-based checks emit an honest WARN (combined diff not attributable);
recommend auditing parents via `--range p1..p2`. Seals verified reproducible: for both
fixture reports, recomputing sha256(chain+payload) per record reproduces every seal and
the run_digest exactly.

## Fixture evidence (throwaway repo /tmp/cpa_fixture, synthetic tokens only)

Six synthetic commits + clean control + merge:

| fixture commit | planted defect | fired verdicts (abridged) |
|---|---|---|
| C1 3b27901 `feat(tools): add audit helper` | none (control) | 11 PASS, 1 WARN (branch `main` — honest, not in allowed prefix set); exit 0 |
| C2 e0268c0 `feat(config): add provider keys` | fake ghp_ + sk-ant tokens; `${SECRET_KEY:-master_key}` in compose override | secrets_in_diff FAIL x2 (masked `ghp_…(len=40)`, `sk-a…(len=45)`), fail_closed_guards FAIL (compose context), exit 1 |
| C3 a1aa641 `updated stuff.` | non-conventional subject + trailing period | conventional_commit FAIL, subject_hygiene WARN |
| C4 9ac353e `chore: add local env` | `.env.local` + `server.pem` | env_files_not_committed FAIL |
| C5 217daf2 `docs: add runbook notes` | raw `docker volume rm`, `tailscale status`, `docker compose up` | known_roads WARN x3 citing canonical make targets |
| C6 0c48202 `fix: stuff` (empty body) | 18 files across alpha/beta/gamma | atomicity_heuristic FAIL (mechanical contradiction) |
| C7 a4a4803 `chore: bulk files` | 21 files, empty body | large_commit WARN |
| merge 3240830 `Merge branch "side"` | merge commit | all 12 checks WARN honestly, exit 0 |

Masking proof: `grep -c 'ghp_FAKE0123456789…'` over the C2 report = 0 (raw absent);
masked forms present. Exit codes verified pipe-free: bad commits → 1, control by SHA → 0.
Seal chain: recomputation reproduced all seals + run_digest for both reports.

Unit probes (imported module): exception → UNDECIDED; make-routed line exempt from
known_roads; `TENSORZERO_` prefix secret-class; `env.tier-agent` flagged / `.example`
exempt; `uv.lock` allowlisted / stray `vendor.lock` flagged; URL/$ values excluded from
the generic-assignment heuristic while a 24-char literal still FAILs.

Mid-build correction (recorded honestly): initial run flagged
`TENSORZERO_URL=http://tensorzero-gateway:3000` (b3e461f63) as secrets FAIL. That value
is a declared service endpoint, not a secret — the spec did not define the generic-
assignment heuristic, so I calibrated my own extension: values beginning `http://`,
`https://`, `$` are not secret-like. Token patterns (ghp_ etc.) unchanged and still
FAIL. Single-commit mode was also corrected to audit exactly the named commit
(`rev-list -1`), per the input contract; `--range A..B` added as the spec'd alias.

## Real run (deliverable 2)

`scripts/commit_pr_audit.py 'HEAD~10..HEAD'` on this sidecar repo,
branch `docs/persona-corpus-refresh-2026-09-25`, 2026-10-14:

- commits=10, records=120 — **PASS=104 FAIL=0 WARN=16 UNDECIDED=0**, exit 0
- report: `research/commit_pr_audit_report.json`, run_digest `f0a017158868b46e…`
- WARN texture: 8 subject_hygiene (long subjects/bodies — cosmetic), 2 atomicity
  (multi-bucket with multi-line bodies), 2 known_roads (register NOTE rows quoting raw
  commands as history — the lines quote, not execute), 1 submodule_pointers
  (PMOVES-hermes-agent bump — reminder satisfied by that PR's own integrity run),
  1 fail_closed_guards WARN in register-doc prose (non-compose context).
- The earlier pre-calibration run measured FAIL=1 — that was the tool's own extension
  misfiring on a URL, not repo drift; final sealed run above is authoritative.

## Limitations (honest)

1. Heuristics, not proof: concern buckets, imperative-mood, and test-path detection are
   syntactic. A determined author can shape around them; that is inherent to a
   deterministic layer (the local-model reviewer sits above this per plan §4).
2. secrets_in_diff covers the spec'd token patterns + a conservative generic-assignment
   heuristic; it is not gitleaks. The chat-corpus lane's gitleaks gate remains the
   authoritative secret scanner; this check catches the gross cases pre-push.
3. Merge commits are not diff-audited (honest WARN per check); audit parents directly.
4. known_roads matches the five AGENTS.md Known Roads rows; the register's quoted
   historical commands fire WARN — triage context, not gates (exit 0 unless FAIL).
5. branch_prefix evaluates the current checkout branch, applied to every record in a
   range run — the branch gate is only fully meaningful pre-push on the live branch.
6. The tool flags report files themselves if committed (fixture merge run showed it
   flagging its own JSON) — keep reports out of commits.
7. Fail-closed guards var list is the spec'd set; ${PASSPHRASE:-x} for an unlisted name
   will not fire (extensible via SECRET_VAR_EXACT/PREFIXES).

## Usage

```bash
python3 scripts/commit_pr_audit.py                    # HEAD~1..HEAD, report to research/
python3 scripts/commit_pr_audit.py HEAD~10..HEAD      # range
python3 scripts/commit_pr_audit.py --range A..B       # spec'd alias
python3 scripts/commit_pr_audit.py <sha>              # single commit only
python3 scripts/commit_pr_audit.py HEAD~5..HEAD --repo /path/to/clone --report /tmp/r.json
```

Exit: 0 no FAIL · 1 any FAIL (blocker for the PR-readiness box) · 2 operational.
Standalone stdlib tool; no venv, no network, no model. Register/claim-lane updates and
CHIT signing are owned by the caller per lane contract.

## v1.1.0 addendum — 2026-10-14 (same lane, operator-approved wave)

1. **Structured `loc` citations:** every non-PASS record now carries
   `loc: {commit, path, line}` — parsed first from the record's `claim` field
   (line-scoped checks pass `path:line` there), then from evidence. Sealed
   inside the chain, so citations are tamper-evident. PASS records stay loc-free.
2. **`--format md`:** beside the JSON, emits a findings table citing
   commit · path:line · kind · verdict for every non-PASS record — the
   operator's timestamp-RAG pattern (cite the exact spot or it is a story) as
   a review receipt. Backward compatible; default remains current output.
3. **Closeout gate integration (separate commit, authored by the delegated
   developer body):** `pmoves/tools/pr_closeout.py` gains opt-in
   `--commit-audit` — auditor over merge-base..head; FAIL/UNDECIDED →
   blockers; WARNs → itemised advisories; transport failure → blocker
   (fail-closed). 43/43 closeout tests green in clean-room run (borrowed
   titanmail venv, isolated rootdir per the borrowed-conftest lesson).
4. **Provenance note:** the delegated build went dark >20 min after reading
   the 962-line closeout module; Control cancelled on the 2-attempt circuit
   rule and took over — on takeover the worktree carried the child's
   completed, uncommitted gate + tests (verified: compile, clean-room 43/43,
   live-call smoke). Committed with explicit attribution; the stall was
   likely silence during long-context reading, not absence of work — lesson
   recorded: probe for in-progress writes AND give one bounded grace await
   before cancelling delegated work.
5. **Dogfood result on this branch (4 commits):** PASS=22 FAIL=0 WARN=3 —
   every WARN is the documented evidence-quote class in this review doc
   (citing fixture commands), each now carrying exact `loc` receipts.
