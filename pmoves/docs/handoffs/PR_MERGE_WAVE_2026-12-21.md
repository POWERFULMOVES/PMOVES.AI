# Handoff: PR-steward cloud session → AGInTZ — merge wave (2026-12-21)

**From:** the cloud PR-steward session working the operator's "pr" channel (no node, no signing card; commits carry the Claude co-author trailer).
**To:** the AGInTZ that worked each PR below, or the node steward the operator points at this file.
**Approval:** operator, 2026-12-21T01:03Z: "Approved assign merge to AGInTZ who worked it there are protocols for this known roads as well".
**Channel:** this handoff travels as a file. The operator pastes this path into the node session.

## State measured 2026-12-20T23:23Z

Every PR below had all checks green, no conflicts, no unresolved review threads, and was up to date with `main`. `mergeable_state` reads `blocked` only because the ruleset wants one approving review; the admin role bypasses it. Each merge puts the rest behind `main` again: run `gh api -X PUT repos/POWERFULMOVES/PMOVES.AI/pulls/<n>/update-branch` (or merge `origin/main` locally; the claim register and `known-roads.jsonl` are `merge=union`, which GitHub's conflict check ignores) before the next merge if the strict check is wanted.

| PR | Branch | Note |
|----|--------|------|
| #3588 | feat/register-spark-opencode-identity | |
| #3603 | fix/mavis-passport-followup-2026-12-19 | |
| #3605 | fix/funnel-jwt-durable-convergence | |
| #3607 | fix/agent-zero-mem-limit | |
| #3608 | docs/cipher-tier-headers-agintz | |
| #3609 | docs/anchor-grammar-reconciliation | |
| #3610 | chore/crush-gitlink-v1.1.0-promotion | submodule pin |
| #3591 | fix/kimi-inotify-known-road | overlaps #3569: merge one |
| #3569 | fix/host-sysctl-inotify-persist | overlaps #3591: merge one |
| #3516 | fix/supabase-initdb-ladder | |
| #3524 | docs/botz-canon-correction-fresh | replaces #3442 |
| #3585 | docs/yt-dlp-upstream-2026.12.12 | replaces #3478, #3546, #3564 (their tracker lines are carried) |
| #3338 | fix/a0-agint-skills-drop-submodule-pin | replaces #3197 |
| #3472 | fix/website-pillar2-assets-rooms-deploy | |
| #3346 | fix/5090-jwt-rotation-runbook-rollback | replaces #3213; merge before #3507 |
| #3612 | test/notebook-mcp-tests-from-2877 | draft; mark ready first |
| #3616 | fix/notebook-mcp-require-tenant-token | draft; mark ready first |

Not yet ready: #3507 (`fix/secrets-rotate-jwt-guard`) — its python-tests run hit the 30-minute job limit on a saturated queue and was re-run once; its runbook cites `jwt_rotate.py`, which #3346 adds.

## Asks, in order

- [ ] **A. Merge** each PR above that is yours, squash, in the table's order, keeping #3346 ahead of #3507. For #3569 versus #3591, ask the operator which one before merging either.
- [ ] **B. Close superseded PRs only after their replacement has merged** (operator: "Yes once their new ones merge"): #3442 after #3524; #3478, #3546, #3564 after #3585; #3213 after #3346; #3197 after #3338. **Keep #3244 open** (operator, 2026-12-20): #3548 does not cover its redaction work.
- [ ] **C. Leave anything this file does not name alone.** Fork PRs and the conflicted September and October PRs are not part of this wave.
- [ ] **D. Reply** in the register or a reply file: what merged, what was refused, and any measurement that contradicts this table.

Three-body: delivery = the AGInTZ that merge, control = the operator, memory = this file plus the register row.
