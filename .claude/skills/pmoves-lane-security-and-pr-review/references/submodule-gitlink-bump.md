# Bumping a submodule gitlink onto a lane branch

When you commit inside a submodule from the shared checkout, the parent repo shows ` M <submodule>`.
That marker must not be committed in the shared checkout — it carries several lanes' dirt — but it
also must not be left dangling. The bump belongs on the lane branch, with the PR.

The trap: **a worktree's submodule is usually a fresh clone with its own object store.** A commit
you made in `PMOVES.AI/Pmoves-cipher` does not exist in
`PMOVES.AI-keel-lane/Pmoves-cipher`. So the obvious sequence fails:

```bash
cd ~/agent-zero/PMOVES.AI-keel-lane
git submodule update --init Pmoves-cipher     # -> checks out the RECORDED sha (e.g. a63831e9)
git -C Pmoves-cipher checkout 6ea2cb7c        # -> error: pathspec did not match any file(s)
git add Pmoves-cipher && git commit           # -> "nothing to commit, working tree clean"
```

The last line is the dangerous one: it looks like success. `git status --porcelain` stays at 0 and
the gitlink still points at the old SHA — a silent no-op.

## Correct procedure

```bash
# 1. confirm the lane's submodule state ("-<sha>" prefix = NOT initialized)
cd ~/agent-zero/PMOVES.AI-keel-lane
git submodule status Pmoves-cipher            # -a63831e9... Pmoves-cipher

# 2. prove where the commit actually lives (the main checkout's submodule repo)
git -C ~/agent-zero/PMOVES.AI/.git/modules/Pmoves-cipher cat-file -t <new-sha>   # commit
git -C ~/agent-zero/PMOVES.AI/Pmoves-cipher log --oneline -1                     # same sha

# 3. init if needed, then fetch from the LOCAL CLONE (no network, no remote push required)
git submodule update --init Pmoves-cipher
git -C Pmoves-cipher fetch -q ~/agent-zero/PMOVES.AI/Pmoves-cipher <branch>
git -C Pmoves-cipher checkout -q FETCH_HEAD

# 4. verify the work is really there before committing the pointer
git -C Pmoves-cipher rev-parse --short HEAD
ls Pmoves-cipher/<the-file-you-changed>

# 5. commit the gitlink on the lane
git add Pmoves-cipher
git commit -m "chore(submodule): bump <sub> to <sha> (<what it contains>)"
```

## Why fetch-by-path beats pushing first

`git fetch <path-to-local-repo> <branch>` needs no remote, no credentials and no approval, and it
keeps the work inside the lane until the operator green-lights a push. Pushing the submodule branch
first would publish before review, which the PR gate forbids.

## Aftermath

- The shared checkout keeps showing ` M Pmoves-cipher`. That is correct: the live tree still points
  at the old SHA, and the lane carries the bump. The marker disappears when the lane merges.
- Do not "fix" the live tree by reverting the submodule — the fork's code is what makes the running
  service work; reverting the pointer is not the same as reverting the files, and either way it is
  not yours to do under four other lanes.
- Record the bump in the lane's handoff with both SHAs, so a reviewer can see exactly what moved.

## Shipping it: pushing the branch is necessary, merging it is what unblocks the lane

`submodule-gitlink-gate` runs `.github/scripts/validate_submodule_gitlinks.sh`, which resolves the
tracked branch from `submodule.<path>.branch` in `.gitmodules` and compares it against your gitlink
through the GitHub compare API:

```
  behind | identical  -> pass        gitlink is ON the tracked branch
  ahead               -> FAIL        "commits not merged to the tracked branch (off-strategy)"
  diverged            -> FAIL        dangling
  error / unreachable -> FAIL        force-pushed away, or never pushed to this fork
```

So a pushed feature branch is **not** enough — `ahead` fails by name. Order:

```bash
git config -f .gitmodules --get-regexp "submodule\.Pmoves-cipher\.(path|branch|url)"   # read it
git -C Pmoves-cipher push -u origin <fork-branch>      # 1. publish (operator approval)
#                                                      # 2. open the submodule PR
#                                                      # 3. MERGE it (operator)
git -C <lane-wt> push -u origin <lane-branch>          # 4. only now can the lane pass the gate
```

## The dead-ref trap: prune before believing an ahead/behind count

On 2026-12-31 `Pmoves-cipher` measured **3,153 ahead / 808 behind** its base, which looks like a
catastrophic branch. It was a stale local ref. `git fetch --prune origin` reported:

```
 - [deleted]           (none)     -> origin/main
```

The remote has **no `main`** at all — the default is `PMOVES.AI-Edition-Hardened`. After the prune
the same branch measured **2 ahead, 0 behind**. A stale ref is indistinguishable from a monstrous
diff, and that number was one step away from going into a PR body.

```bash
git ls-remote --symref origin HEAD          # what the remote ACTUALLY points at
git branch -r --format='%(refname:short)' | head -25
for b in $(git branch -r --format='%(refname:short)' | grep -v HEAD); do
  printf "%-52s %s\n" "$b" "$(git rev-list --count "$b..HEAD" 2>/dev/null)"
done | sort -k2 -n | head -3                # which remote branch is really the nearest ancestor
```

## Related

- `references/fork-change-checklist.md` — the change that produced the commit in the first place
  (TDD loop, lint gate, post-commit-hook re-verification).
- `pmoves-config-authority-chain.md` — why a fork is an integration surface, not a black box, so a
  submodule bump is a normal change and not something to route around.
