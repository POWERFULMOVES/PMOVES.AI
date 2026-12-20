---
name: pr-monitor
description: >
  FlOO$ PR monitor flow — capture merge blockers and review learnings for
  open PRs, classify them (actionable / nitpick / out-of-diff), encode the
  learnings as a CHIT packet, and gate merge readiness through the strict
  flow. Harness-neutral companion to the pr-monitor-graphiti-chit skill
  pairing (pmoves/configs/skill-pairings.yaml). Wraps the canonical make
  targets and adds the retry loop the GitHub API needs on flaky links
  (measured on B850 2026-09-22: 4 transient `error connecting to
  api.github.com` deaths in one flow run, 5th attempt clean — the tool
  itself has no retry).
---

# pr-monitor — FlOO$ PR review flow

## When to invoke

- After opening a PR (this lane's own PRs included)
- Before any merge attempt (`chit-flow-pr-monitor-strict` is the merge gate)
- When `make -C pmoves pr-monitor` dies on transient GitHub API errors

## The flow (pairing: `pr-monitor-graphiti-chit`)

1. **Monitor with retry.** The tool iterates every open PR; one transient
   API error kills the whole run, so drive it with a retry wrapper. (`gh` has no
   built-in retry, so the wrapper is ours. Originated: Crush lane, 2026-09-22,
   PR #3150, from a measured flaky run: 4 transient connection deaths in one
   flow run, 5th attempt clean, per that PR's skill commit. No run ID was
   recorded.)

   Set the target repo explicitly: without `PR_MONITOR_REPO` the tool reads
   the checkout's `origin`, which in a fork is the fork, not the repo the PR
   targets. Scope the run to the PR you are working on with `--pr` (repeatable):
   without it the tool lists only open PRs on `PR_MONITOR_BASE` (default
   `main`), so a PR based on a feature branch is left out.

   Run from the PMOVES.AI checkout root. Each block stands alone, so it works
   when every block runs in a fresh shell:

   ```bash
   export PR_MONITOR_REPO=POWERFULMOVES/PMOVES.AI
   N=<N>
   ok=0
   for i in 1 2 3 4 5; do
     make -C pmoves pr-monitor ARGS="--pr=$N" && { ok=1; break; }
     echo "[pr-monitor-skill] attempt $i failed"
     [ "$i" -lt 5 ] && { echo "backing off 20s"; sleep 20; }
   done
   [ "$ok" = 1 ] || { echo "[pr-monitor-skill] all 5 attempts failed; the reports below are stale, stop here" >&2; false; }
   ```

2. **Read the artifacts** (regenerated each run, never committed by default):

   - `pmoves/docs/logs/pr_monitor_latest.json` — machine record
   - `pmoves/docs/logs/pr_monitor_learnings_latest.md` — review learnings

   If the run printed `No PRs found for repo=... base=...`, it exited 0
   **without writing either file**, so whatever is on disk is from an earlier
   run. Check the repo, `PR_MONITOR_BASE` (default `main`) and `--pr`, and do
   not read stale artifacts as this run's result.

3. **Classify** every unresolved thread into the four buckets (see
   `pmoves/docs/templates/PR_LEARNINGS.template.md` for the full taxonomy):
   missed-signal / fix-pattern / wrong-suggestion / already-addressed.
   The monitor artifacts skip resolved threads and summarize the rest, so
   fetch the per-thread list for each PR you classify:

   ```bash
   PR_TRIM_REPO=POWERFULMOVES/PMOVES.AI make -C pmoves pr-trim-analyze PR=<N>
   # → pmoves/docs/logs/pr_trim_<N>_threads.json
   ```

   Resolved threads are not in either output; read them on the PR if a
   learning depends on one.
   Route other lanes' actionables to their authors — do not widen your own
   lane to absorb them.

4. **Encode the CHIT packet** (only when learnings are worth carrying):

   ```bash
   PR_MONITOR_REPO=POWERFULMOVES/PMOVES.AI \
     make -C pmoves pr-monitor-chit-packet ARGS="--pr=<N>"
   ```

   → `pmoves/docs/logs/pr_monitor_learnings_latest.cgp.json`

   This target re-runs `pr-monitor` (so it needs the same repo and PR scope
   as step 1, even in a fresh shell) and encodes the monitor's own
   `pr_monitor_learnings_latest.md`, not the classification you wrote in
   step 3. To carry your classified notes, encode that file directly
   (from `pmoves/`):

   ```bash
   cat <your-classified-learnings>.md | python tools/chit_encode_hook.py --pretty \
     > docs/logs/<name>.cgp.json
   ```

5. **Gate** before merge, scoped to the PR you are merging:

   ```bash
   PR_MONITOR_REPO=POWERFULMOVES/PMOVES.AI \
     make -C pmoves pr-monitor-strict ARGS="--pr=<N>"
   ```

   Non-zero means that PR still has blockers: do not merge.

   The full FlOO$ flow (`make -C pmoves chit-flow-pr-monitor-strict`) checks
   every open PR on the base, plus the pairing's dependencies. Do not pass
   `ARGS` to it: make forwards `ARGS` to the `floos-pr-monitor-*` steps too,
   and they reject `--pr`. Strict RED there is correct behavior while other
   lanes' actionables remain — the gate reports them; it is not yours to
   force green.

## Artifacts and subjects

| Artifact | Path |
|---|---|
| Monitor report | `pmoves/docs/logs/pr_monitor_latest.json` |
| Learnings | `pmoves/docs/logs/pr_monitor_learnings_latest.md` |
| CHIT packet | `pmoves/docs/logs/pr_monitor_learnings_latest.cgp.json` |
| NATS completion | `skills.pipeline.pr-monitor-graphiti-chit.v1` (defined in `services/graphiti/nats_subject_registry.py`; not emitted by this dry-run flow) |

## Provenance

- Pairing definition: `pmoves/configs/skill-pairings.yaml` §pr-monitor-graphiti-chit
- Make targets: `pmoves/mk/preflight.mk` (pr-monitor, pr-monitor-strict),
  `pmoves/mk/codex.mk` (chit-flow-pr-monitor-strict, pr-monitor-chit-packet)
- Tool: `pmoves/tools/pr_monitor.py`
- This skill replaces the Claude-Code-command-only access path with a
  harness-neutral surface (any agent with bash + the repo can run it).
- Tracked copy of `skills/PMOVES-skills@e43f720` (`skills/github/pr-monitor/SKILL.md`)
  so harnesses that read `.claude/skills` directly see it without launcher
  projection; the `pr-trim` companion flow lives in `.claude/commands/pr-trim.md`.
