# Lane push readiness — what actually gates a lane with a submodule bump

Read this before telling anyone a lane is ready to push, and before writing ahead/behind numbers
into a PR body. Everything here was measured on 2026-12-31 against
`keel/node-resident-memory-mirror` (superproject) + `Pmoves-cipher` (submodule).

## 1. The gate: `submodule-gitlink-gate`

Workflow `.github/workflows/submodule-gitlink-gate.yml` → checks out shallow, fetches the PR base
SHA, then runs `.github/scripts/validate_submodule_gitlinks.sh "$BASE_SHA"`.

For each submodule whose gitlink changed, the script:

1. reads `head_link` = the gitlink SHA in your HEAD, `base_link` = the gitlink in the base;
2. resolves the **tracked branch** from `.gitmodules` → `submodule.<path>.branch`
   (for `Pmoves-cipher` this is `PMOVES.AI-Edition-Hardened`, *not* `main`);
3. requires `refs/heads/<tracked-branch>` to exist on the fork;
4. compares with the GitHub compare API and applies this table:

| compare status | verdict |
|---|---|
| `behind` / `identical` | **pass** — the gitlink commit is on the tracked branch |
| `ahead` | **FAIL** — `commits not merged to the tracked branch (off-strategy)` |
| `diverged` | **FAIL** — dangling, not on the tracked branch |
| `error` | **FAIL** — unreachable: force-pushed away, or never pushed to this fork |

So: **a pushed feature branch does not satisfy the gate.** The submodule commits must be *merged*
into the tracked branch. This is the step the old one-line pitfall missed.

## 2. The resolution order (do not reorder)

```
  1  push the submodule feature branch to its own remote
       git -C Pmoves-cipher push -u origin feat/<topic>
  2  open the submodule PR:  feat/<topic> -> PMOVES.AI-Edition-Hardened
       this is where the code review of the fork change actually happens
  3  MERGE it (operator — merge is operator-reserved)
  4  now the lane's gitlink is reachable ON the tracked branch, so the gate passes
       git -C <lane-wt> push -u origin <lane-branch>
  5  open the superproject PR, then:
       make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<full-sha>
```

Step 5's `EXPECTED_HEAD` is not optional: closeout condition 2 fails closed when the reviewed head
SHA is not the live head SHA.

## 3. Stale refs make divergence numbers meaningless

Observed the same session: the submodule reported **`behind=808  ahead=3153`** against
`origin/main`. Both numbers were garbage — `git fetch --prune origin` printed

```
 - [deleted]  (none)  -> origin/main
```

`Pmoves-cipher` no longer has a `main` branch upstream at all; its default is
`PMOVES.AI-Edition-Hardened` (`git ls-remote --symref origin HEAD` →
`ref: refs/heads/PMOVES.AI-Edition-Hardened`). Against the real base the branch was
`2 ahead, 0 behind`.

Rules:

```bash
git -C <repo> fetch --prune origin                     # first, always
git ls-remote --symref origin HEAD                     # what IS the default branch?
git config -f .gitmodules --get submodule.<path>.branch # what does the gate expect?
git log -1 --format='%h %ad %s' --date=short origin/<tracked>
```

The number to report is against the tracked branch, not whatever `origin/main` happens to be.

Beware the mirror-image trap: a stale local ref makes a small branch look enormous, and a stale
*submodule checkout* makes an existing file look absent. Both are the same failure — measuring the
local view instead of the remote.

## 4. What to hand the operator

Push is operator-reserved. When the review is done, hand back:

- the **ordered** steps (§2), because the ordering is a hard gate, not a preference;
- what each step changes (branch on the fork → PR → merge → lane push → superproject PR);
- the fact that nothing has been pushed;
- one sentence on what would make it fail: *"if the submodule PR is not merged first, the lane PR
  fails `submodule-gitlink-gate` by name even though the commit is fetchable."*

If a push/build is denied mid-task, stop on that axis and hand over the literal command — do not
route around it into an equivalent invocation (see the SKILL.md pitfall of the same name).

## 5. Cheap pre-flight, one call

```bash
cd <lane-wt>
git status --porcelain | wc -l                                  # 0 = clean lane
git rev-list --count origin/<superproject-base>..HEAD          # commits to review
git ls-tree HEAD <submodule-path>                              # the gitlink SHA
git -C <submodule> log --oneline origin/<tracked>..HEAD        # must be only YOUR commits
git -C <submodule> ls-remote --heads origin '*<topic>*'        # empty = branch not pushed yet
```

If the last one is empty, step 1 has not happened and every later number is provisional.
