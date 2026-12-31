# Moving lane work: 3-way rebase, never a copy

## The situation

Lane edits accumulate in the main checkout because it is where the session runs. The main
checkout sits on a branch that is not the lane's — typically `fix/ui-next-public-build-args`,
which is itself 8 ahead / 21 behind `origin/main` and carries four other lanes' work. Nothing
is pushed. So a working identity (signature + card + vocabulary declaration) can exist only as
uncommitted diff on a foreign branch, one `git checkout` away from oblivion.

## Step 0 — the check that saves another lane's work

```bash
git diff --stat HEAD origin/main -- <files you intend to move>
```

**Non-empty output means `origin/main` has newer content in the same files.** That is normal
here — other lanes merge into main while you work. It means a whole-file copy
(`cp`, or `git checkout <file> -- file` across worktrees) will **revert** their work.

Measured 2026-12-31: `origin/main` already carried `spark-opencode`'s registration inside
`agent_signatures.yaml`, `signing_identity_cards.yaml`, `node-vocabulary.yaml`, and
`AGNOTE4482PHI.t1.md`. A whole-file copy of the KEEL lane files would have deleted another
AGInT's identity registration and reported success.

## Step 1 — clean worktree on the lane's own branch

```bash
git worktree add -b keel/node-resident-memory-mirror \
    /home/powerfulmoves/agent-zero/PMOVES.AI-keel-lane origin/main
```

Verify: `git -C <wt> log --oneline -1` should be the `origin/main` tip, and
`git -C <wt> status --porcelain` should be empty. Submodules stay uninitialised — fine when the
lane only touches `pmoves/` files.

## Step 2 — apply only the delta

```bash
# in the main checkout
git diff HEAD -- <file> > /tmp/keel-patches/<file flattened>.patch
# in the lane worktree
git apply --3way /tmp/keel-patches/<...>.patch
```

`--3way` needs the blobs, which exist because worktrees share one object store. Files whose
main and HEAD versions are identical apply clean; files where main moved ahead conflict — and
that conflict is the feature.

## Step 3 — resolve as a union

Real resolutions from the KEEL lane (both keep main's lane alive):

`pmoves/configs/node-vocabulary.yaml`

```yaml
       opencode: opencode_spark      # main's lane, preserved
       hermes: keel_spark            # this lane, added
     cipher_agent_id:
       claude-code: spark-claude
       crush: spark-crush
       opencode: spark-opencode      # main's lane, preserved
       hermes: spark-keel            # this lane, added
```

`pmoves/scripts/cipher_token_provision.py` — main had added `opencode` to `READS_DECLARED`;
the lane patch rewrote the same line with an older, corrected comment. Resolution keeps
**main's set membership** and the **lane's comment**:

```python
READS_DECLARED = frozenset({"claude-code", "kimi", "opencode"})
```

Dropping `opencode` would have reintroduced a false "token will be unread" warning for the
other lane's harness, because `opencode` *does* declare a `cipher_agent_id` — which is exactly
what `READS_DECLARED` means (see the branch at `:186-198`).

**Rule: when in doubt in a shared config file, keep both lanes' declarations.** A superset is
recoverable; a deletion of another agent's identity is not.

## Step 4 — append-only files are not merged

`pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md` is the register. 3-way merging it duplicates or drops
other lanes' rows because both sides append at the same tail. Handle it by hand, in three
moves:

**(a) Filter to your own rows.** `git diff HEAD -- <register>` hands you *every* uncommitted
row in the checkout, not just yours. Measured 2026-12-31: the diff returned 16 rows — 9 belonged
to `PMOVES-SPARK-CLAUDE`, 7 to `KEEL`. Committing all 16 would have attributed another agent's
work to this lane.

```bash
git diff HEAD -- pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md \
  | grep -E "^\+- \`2026-" | sed 's/^+//' > /tmp/rows.txt
grep -c "<YOUR IDENT>" /tmp/rows.txt        # keep only these; leave the rest uncommitted
```

**(b) Check for duplicates before inserting.** A row already on main must not be added again.
Match on the row's `date + kind + ident` prefix against the target file, not on the whole line.

**(c) Insert at the locally-correct point — do not append blindly, and do not globally sort.**
The register is **not** globally chronological (measured: 157 out-of-order adjacent pairs), so a
global sort would rewrite unrelated history. But the *tail* usually is ordered, so insert after
the last entry whose timestamp is `<=` your first row. Measured case: the 7 KEEL rows
(2026-12-30T12:43Z … 21:05Z) went between the `2026-12-29T09:02:01Z` and
`2026-12-31T09:38:24Z` entries — not at EOF, where they would have read as the newest rows.

```python
import re
lines = open(p).read().split("\n")
idx = [i for i,l in enumerate(lines) if re.match(r"^- `2026-12-29T09:02:01Z`", l)][0]
assert re.match(r"^- `2026-12-31T09:38:24Z`", lines[idx+1])   # confirm the seam before inserting
lines[idx+1:idx+1] = my_rows
```

Same rule for any TTL'd CLAIM/NOTE log: own rows only, correct position, never a wholesale merge.

## Step 5 — do not revert the live copies

`make -C pmoves cipher-identity` reads `pmoves/config/*.yaml` from the **main checkout**. If
you `git checkout --` those files there to "clean up", identity resolution breaks in the
running estate. Leave both copies, record the duplication in a handoff, and note that the
main-checkout copies are removable only after the lane branch merges. Detect drift by hash:

```bash
sha256sum <main>/pmoves/config/agent_signatures.yaml <wt>/pmoves/config/agent_signatures.yaml
```

## Step 6 — verify, and distrust post-patch LSP output

```bash
grep -rnE '^(<{7}|={7}|>{7})' <files>              # no conflict markers
python3 -c "import yaml; yaml.safe_load(open('pmoves/configs/node-vocabulary.yaml'))"
python3 -m py_compile pmoves/scripts/cipher_token_provision.py
```

### Prove you deleted nothing of theirs — before every commit

Passing the three checks above only proves *your* file parses. It does not prove you did not
drop another lane's registration while resolving a conflict. Run this against the **staged**
tree, not the worktree:

```bash
# 1. no deletion anywhere in the diff mentions the other lane's token
git diff --cached --unified=0 | grep -E "^-[^-]" | grep -ci "opencode"     # expect 0
# 2. the other lane's id still resolves in the tree you are about to commit
git show :pmoves/config/agent_signatures.yaml     | grep -c "spark-opencode"   # expect >0
git show :pmoves/configs/node-vocabulary.yaml     | grep -c "spark-opencode"   # expect >0
# 3. eyeball every deletion — each one should be YOUR own code being replaced
git diff --cached --numstat
git diff --cached --unified=0 | grep -E "^-[^-]" | head -40
```

The 2026-12-31 lane run: 0 deletion hits for `opencode`, 3 hits in the staged signatures blob,
and every one of the 41 deleted lines was the lane's own code (chunk-splitter rewrite, corrected
warnings, one model tag). That is what "moved cleanly" looks like when it is measured rather
than assumed.

LSP diagnostics emitted right after resolving a conflict can cite the **line numbers of the
deleted conflict block** (e.g. "Block scalar header includes extra characters: >>>>>>>" at the
line where the marker used to be). That is a stale buffer. Do not report a file as clean or
broken on that evidence alone — run the three commands above.

## Pitfalls

- `git worktree add` prints thousands of `Updating files: N%` progress lines; pipe through
  `tail` if the noise matters.
- Untracked lane artifacts (doctrine docs, handoffs, launcher scripts) do not exist on main —
  check with `git cat-file -e origin/main:<path>` and just copy those, no patch needed.
- Do not run `git worktree prune` or remove other agents' worktrees while reconciling; the
  repo legitimately carries dozens, including `/tmp/*` ones marked prunable.
- Commit inside the lane worktree only when approved. Never push, merge, or rebase shared
  branches without separate operator approval.
