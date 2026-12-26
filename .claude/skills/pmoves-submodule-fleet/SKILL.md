---
name: pmoves-submodule-fleet
description: Audit 58+ git submodules — detached HEADs, commits-behind-tracked-branch, stale gitlink pins. Fast local audit (no network fetch). Use fork-sync.yml for upstream drift.
---

# pmoves-submodule-fleet

PMOVES.AI is a meta-repo with 58+ git submodules (`PMOVES-Archon`, `PMOVES-Agent-Zero`, `skills/*`, etc.). Detached HEADs, drifted gitlinks, and dirty working trees accumulate silently. This skill prints a single-screen audit so a worker can decide whether to propose a batch promotion commit.

## When to use

- Before a "promote submodules" maintenance commit (the recurring `chore(submodules): promote N pointers` pattern in git log)
- After a long-running session where multiple submodule branches advanced upstream
- When `git status` in the top-level shows mystery `(modified content)` lines
- Once a week as fleet hygiene

## How to run

```bash
bash .claude/skills/pmoves-submodule-fleet/scripts/fleet_audit.sh

# Opt-in: refresh each audited submodule's origin refs first (deletes stale
# refs/remotes/origin/* for branches gone from origin; pins/HEAD/local
# branches untouched)
bash .claude/skills/pmoves-submodule-fleet/scripts/fleet_audit.sh --prune
```

## What the script does (updated 2026-08-05)

1. Runs `git submodule status` (**top-level only, NOT `--recursive`**) — recursive hangs on 60+ nested submodules
2. Reads `pmoves/config/fork_registry.json` to identify `sync=false` forks and skips them
3. For each submodule: reads `.gitmodules` tracked branch, compares HEAD against it using **local refs only** (no `git fetch` — that hangs). With `--prune`, does one `git -C <sub> fetch --prune --quiet origin` first and re-resolves `origin/HEAD` if it became dangling.
4. Prints: path, HEAD SHA, behind count, dirty flag, tracked branch name
5. **Always exits 0** — informational

## For upstream drift (fork vs upstream)

This script does NOT fetch from upstream. For fresh upstream drift data, use the GitHub App-powered workflow:

```bash
# Dry-run audit (reports STALE/CRITICAL per fork):
gh workflow run fork-sync.yml --ref main -f dry_run=true -f max_forks=40

# Real sync (creates PRs per fork):
gh workflow run fork-sync.yml --ref main -f dry_run=false -f max_forks=12
```

The fork-sync workflow uses the PMOVES GitHub App token and handles the `.gitmodules` tracked branch automatically.

## Refreshing stale remote-tracking refs (`fetch --prune`)

The audit is local-only, so its `behind` counts are only as fresh as the local
`refs/remotes/origin/*` refs. When a per-submodule plain `fetch origin` runs
(for example from an older copy of `scripts/fleet_audit.sh`, which fetched each
submodule before the 2026-08-05 no-fetch rewrite), branches deleted on origin
leave stale `refs/remotes/origin/<branch>` entries behind. They inflate the
enumeration and can make the audit compare against a branch that no longer
exists remotely.

Refresh one submodule or all of them with prune, then re-resolve `origin/HEAD`:

```bash
git -C <submodule-path> fetch --prune origin
git -C <submodule-path> remote set-head origin --auto   # only if origin/HEAD became dangling
```

Why `--prune` is safe for this fleet (measured 2026-12-26 on PMOVES-SPARK):

- It only deletes `refs/remotes/origin/*` entries whose branch is gone from the
  remote; gitlinks in the superproject, the checked-out `HEAD`, and local
  `refs/heads/*` branches are never rewritten.
- Measured on `PMOVES-DoX`, `PMOVES-n8n`, `PMOVES-tensorzero`: 16 stale refs
  pruned, `git ls-tree HEAD` / index gitlink pins, `HEAD`, and local branches
  were unchanged, working trees stayed clean.
- One caveat this measurement surfaced: a submodule whose local default branch
  no longer exists on origin (PMOVES-n8n had `origin/main` deleted and a real
  remote default of `master`) leaves `refs/remotes/origin/HEAD` pointing at a
  deleted ref. `git remote set-head origin --auto` fixes it; otherwise the
  next fetch prints a dangling-symref warning.

Do not run prune without first confirming there is no uncommitted or unpushed
work in the submodule whose refs would be dropped.

## Output

```
path                                           | HEAD         | behind    | dirty | tracked-branch
-----------------------------------------------+--------------+-----------+-------+-------------------------
PMOVES-Agent-Zero                              | 70e5953      | 0         | n     | PMOVES.AI-Edition-Hardened
PMOVES-Archon                                  | 3d6e9b3      | 0         | y     | PMOVES.AI-Edition-Hardened
PMOVES-A2UI                                    | 2bac549      | 487       | y     | PMOVES.AI-Edition-Hardened
PMOVES-BoTZ                                    | e1d81eb      | 40        | y     | PMOVES.AI-Edition-Hardened
PMOVES-ClawZ                                   | skip         | skip      | skip  | sync=false
...

Notes:
  - Top-level only (NOT recursive). Use fork-sync.yml for upstream audit.
  - 'skip' = fork_registry.json marks this fork sync=false
  - 'behind' uses local refs only (no network fetch). Run fork-sync for fresh data.
```

## Promoting gitlinks

After fork-sync PRs merge, promote each gitlink ONLY when it's a clean fast-forward:

```bash
cur=$(git ls-tree HEAD <submodule-path> | awk '{print $3}')
new=$(gh api repos/POWERFULMOVES/<fork>/git/ref/heads/PMOVES.AI-Edition-Hardened --jq .object.sha)
gh api repos/POWERFULMOVES/<fork>/compare/$cur...$new --jq .status   # must be "ahead"; "diverged" = STOP
git update-index --cacheinfo 160000,$new,<submodule-path>
```

Commit as `chore(submodules): promote …` and PR. Batch multiple gitlinks per PR.

## Citations

- `.gitmodules` — pointer registry (58+ submodules)
- `pmoves/config/fork_registry.json` — 53 forks with sync=true/false decisions
- `pmoves/docs/operations/GITHUB_APP.md` — GitHub App token Known Road
- `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md` — claim collision check before bulk promotion
- `.claude/skills/fleet-fork-sync/SKILL.md` — the fork-sync workflow skill (companion)
