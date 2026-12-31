# Changing code inside a PMOVES fork and landing it cleanly

Applies to `Pmoves-cipher`, `PMOVES-HiRAG`, `PMOVES-transcribe-and-fetch` and the other forked
submodules: repos we own, with their own `AGENTS.md`, their own lint gate, their own test runner,
and a parent repo that tracks them as a gitlink.

Worked end-to-end on 2026-12-31 in `Pmoves-cipher` (commit `6ea2cb7c`, branch
`feat/embedding-chunk-contract`): the embedding input-size fix.

---

## 1. Read the fork's AGENTS.md before writing anything

Each fork declares its own non-negotiables. `Pmoves-cipher/AGENTS.md` states **strict TDD is
mandatory** (tests first, confirm red for the right reason, then implement) and an **Outside-In**
rule (start from the consumer; flag any design where entities precede a consumer). Violating
either is a review failure, not a style preference.

Also read the import-boundary rules — `Pmoves-cipher` ESLint-forbids `tui/` importing from
`server/`, `agent/`, `oclif/`. An edit that "works" but crosses a boundary will fail the gate.

## 2. Red → green, with the right red

```bash
cd Pmoves-cipher
npx mocha --forbid-only "test/unit/pmoves/<name>.test.ts"
```

Red must be `error TS2307: Cannot find module '…'` (the implementation genuinely does not
exist). A red for a syntax error or a bad import path is not a red, it is a typo — fix it and run
again before writing implementation.

## 3. Lint is stricter than most repos — expect to argue, not to silence

`npx eslint <files>` surfaces `perfectionist/sort-objects`, `sort-union-types`,
`@stylistic/padding-line-between-statements`, `unicorn/no-new-array`, `no-await-in-loop`, and
`mocha/max-top-level-suites`. `npx eslint --fix` resolves most of them. The rest must be disabled
**with a stated reason**, because an unexplained disable is a review thread:

```ts
// Sequential on purpose. These chunks all land on the SAME model behind one GPU, so fanning
// out with Promise.all would queue them on the runtime anyway while making partial failure
// ambiguous; an ordered loop lets a failed chunk be counted and reported.
// eslint-disable-next-line no-await-in-loop -- see above; ordering is the point
let result = await this.embedTensorZero(chunk)
```

```ts
/* eslint-disable mocha/max-top-level-suites -- this file holds three independent contracts
   (token counting, splitting, limits) plus the sidecar's use of them. Nesting them under one
   outer describe would add indentation without changing what fails or how it reads. */
```

Rule of thumb: if the lint rule is right about the *shape* but wrong about the *intent*, disable
locally and state the intent. If it is right about both, change the code.

## 4. Typecheck before committing

```bash
timeout 420 npm run typecheck     # tsc --noEmit && tsc --noEmit -p src/webui/tsconfig.json
```

Silent exit 0 is the pass. Budget several minutes on these repos; run it before the commit, not
after, so the commit message can honestly claim it.

## 5. THE COMMIT HOOK REWRITES YOUR FILES — verify after, not before

`lint-staged` runs `npm run lint:fix` **after** staging and then re-stages. Observed on
`6ea2cb7c`:

```
[STARTED]  Running tasks for staged files...
[STARTED]  npm run lint:fix
[COMPLETED] Applying modifications from tasks...
```

So a green test/lint run *before* `git commit` is not evidence about what landed. Re-run on the
committed tree:

```bash
git status --porcelain | wc -l          # must be 0
npx mocha --forbid-only "test/unit/pmoves/<name>.test.ts" | grep -E "passing|failing"
npx eslint <files> | grep -E "error|✖"
```

Report the post-hook numbers, never the pre-hook ones. This is the single cheapest way to avoid
telling someone "checks green" about a commit that is not.

## 6. A fork commit moves the parent's gitlink — do not smuggle the bump

Committing inside `Pmoves-cipher` leaves the parent PMOVES.AI tree showing:

```
 M Pmoves-cipher
```

That is the gitlink moving from the old submodule commit to the new one. It belongs on the lane
branch that carries the PR, not in the live checkout — committing it in the shared tree mixes a
submodule move into four other lanes' dirty state. Leave it uncommitted and say so explicitly in
the handoff:

> the gitlink now points at `<new sha>` instead of `<old sha>`; that bump belongs on a lane branch
> with the PR, so I have left it uncommitted rather than smuggling a submodule move into the
> working checkout.

### Landing that bump on the lane branch — the fresh-clone trap

When the operator then says "address it", expect this to fail first:

```bash
cd ~/agent-zero/PMOVES.AI-keel-lane
git submodule status Pmoves-cipher          #  -a63831e9…   the leading '-' means NOT populated
git submodule update --init Pmoves-cipher   # clones a FRESH repo with its OWN object store
git -C Pmoves-cipher checkout <new-sha>     # error: pathspec did not match any file(s) known to git
```

A worktree's submodule does not share the main checkout's `.git/modules`, so a commit that exists
only in the main tree's submodule clone is invisible here. Fetch it from the local clone — no
network, no push:

```bash
git -C Pmoves-cipher fetch /home/powerfulmoves/agent-zero/PMOVES.AI/Pmoves-cipher feat/<branch>
git -C Pmoves-cipher checkout -q FETCH_HEAD
cd .. && git add Pmoves-cipher && git commit -m "chore(submodule): bump Pmoves-cipher to <sha> (<why>)"
```

Verify by the files, not the sha: `ls Pmoves-cipher/src/pmoves/<new-file> | wc -l`. Then the lane
is clean and the live tree still shows ` M Pmoves-cipher` — which is now *correct*, because the
marker disappears when the lane merges.

## 7. Branch, don't detach

These forks often sit at a **detached HEAD** (`git branch --show-current` prints nothing). Create
a branch before committing:

```bash
git checkout -b feat/<class-of-change>
git add <explicit files>
git commit -F - <<'MSG'
... subject + what was measured + what was deliberately not done ...
MSG
```

Push only with explicit operator approval; submodule pushes also need the parent gitlink bump
coordinated, or the next `git submodule update` silently reverts your work.

---

## Container-written data directories are root-owned

Not a broken environment — Docker on Linux writes as root into bind mounts, and a directory the
container populated will be owned by `root:root`. Consequence for any relocation or cleanup:

```bash
# inspect first
ls -ld <dir>            # e.g. drwxr-xr-x 3 root root … vllm
find <dir> -maxdepth 1 -newer … -user root | head

# removal of a root-owned tree needs sudo
sudo -n rm -rf <dir>

# and the PARENT must be writable before a symlink can replace it
sudo -n chown "$(id -u):$(id -g)" <parent-dir>
ln -s <new-location> <dir>
```

Observed 2026-12-31: `rm -rf` produced ~150 `Permission denied` lines (every model blob,
`.locks/*`, the xet chunk-cache), `sudo -n rm -rf` then succeeded, and `ln -s` still failed with
`Permission denied` until `pmoves/data/vllm/` itself was chowned.

Same reason a *copy* of such a tree can fail: `rsync` exits 23 on the root-owned files while
transferring everything else at full speed (71 GB at 917 MB/s here). Recover the stragglers with
`sudo cp -p <src>/<rel> <dst>/<rel>` and then prove parity — see
`scripts/verify-move-parity.py`.

---

## Editing a 6,500-line compose file: assert, don't nudge

`pmoves/docker-compose.yml` is ~6,500 lines with anchors, repeated service blocks and long
comment runs. On 2026-12-31 three edit attempts failed in a row there: the patch tool reported
**"Found 3 matches"** for an anchor that `grep -c` said occurred **once**, because its fuzzy
matching normalises whitespace and will happily anchor on neighbouring regions. Then a `V4A` hunk
that contained a no-op (old == new) aborted the whole patch with a message about an unrelated hunk.

The reliable recipe is a throwaway python script that refuses to guess:

```python
def apply(path):
    text = open(path).read()
    for name, old, new in EDITS:
        if text.count(old) == 0 and ALREADY in text:   # idempotent re-run
            continue
        if text.count(old) != 1:
            return 1                                    # FAIL, print the count
        text = text.replace(old, new)
    open(path, "w").write(text)
    # post-conditions on the RESULT, not on intent
    assert text.count("multimodal-hf-cache:/cache/huggingface") == 2
```

Take the target paths as `argv` so the *same* script applies to the lane worktree and the live
tree, then prove they agree:

```bash
diff <(sed -n '/^  clip-embed:/,/^  clap-embed:/p' <lane>/pmoves/docker-compose.yml) \
     <(sed -n '/^  clip-embed:/,/^  clap-embed:/p' <live>/pmoves/docker-compose.yml)
```

**Anchor trap that cost two runs:** include *every* line between the two things you believe are
adjacent. The clip-embed block has `- PMOVES_NETWORKS=pmoves_api,pmoves_bus,pmoves_external`
between `MODEL_REGISTRY_URL=…` and `ports:`. Copying the anchor out of a `sed` printout rather
than retyping it from memory is the fix.

**Validation trap:** `docker compose config` fails in this repo without `make brand-defaults`
(`required variable MINIO_USER is missing a value`), which looks like your edit broke the file.
Validate the change itself with a YAML parse and assert the keys you touched:

```python
d = yaml.safe_load(open(p))
c, a = d["services"]["clip-embed"], d["services"]["clap-embed"]
assert c["volumes"] == ["multimodal-hf-cache:/cache/huggingface"]
assert "multimodal-hf-cache" in d["volumes"]
```

**Over-strict assertions are their own failure mode.** A check that counted
`"HF_HUB_OFFLINE=1"` occurrences failed at 3 instead of 2 because a *comment* mentioned the same
string. Assert on parsed structure (the env list, the volumes list), never on raw substring counts
that comments can inflate.

