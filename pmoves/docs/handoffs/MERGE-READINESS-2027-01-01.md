# Merge readiness — KEEL lane `keel/node-resident-memory-mirror`

**Reviewed:** 2027-01-01 · **By:** KEEL (`spark-keel`) · **Verdict: READY except for one hard gate that is not mine to open**

---

## Scope

```
  32 commits · 74 files · +13,925 / −59
  deleted lines: 59   (no mass deletion — the 3-way-apply discipline held)

  .claude/skills   30 files   the two lane skills, canonically landed, scripts executable
  pmoves/docs      25 files   handoffs, operations, plans, skills review, register
  pmoves/scripts    4 files   provision_qdrant_multimodal.py, gen_repo_inventory.py
  pmoves/tools      2 files   crush_configurator.py, provider_cascade.py
  pmoves/tests      2 files   9 new tests
  pmoves/services   2 files   clip-embed + clap-embed embedder.py
  pmoves/config(2)  2 files   agent_signatures.yaml, signing_identity_cards.yaml
  pmoves/configs    2 files   node-vocabulary.yaml, skill-pairings.yaml
  pmoves/Makefile   1 file    qdrant-provision/verify-multimodal targets
  pmoves/tensorzero 1 file    +45 lines, three *_default models (see §2)
```

---

## 1. Gates that pass

| gate | evidence |
|---|---|
| new tests | 9 pass, including under CI's own invocation `--import-mode=importlib --rootdir=.` with `PYTHONPATH=".:pmoves/services/agent-zero:pmoves"` |
| touched-area tests | 19 pass: `test_skills_parity` 4 · `test_crush_node_identity` 10 · `test_crush_ts_guard` 5 |
| total local | **28 tests green** |
| secrets in diff | none — scanned for `sk-…`, `ghp_…`, `xox[bp]-`, `AKIA…`, PEM private keys |
| stray artifacts | none — no `.tmp`, `.orig`, `.bak`, `.rej`, `__pycache__`, `.pyc` in the diff |
| working tree | clean (0 dirty entries) |
| ratchet neutrality | the baseline's collection errors for `services.{clip,clap}-embed.tests.*` **still occur** (`ModuleNotFoundError: No module named 'embedder'`, pre-existing) → no stale entry, and my `embedder.py` edits introduce no new failure |

## 2. The one unexpected file, explained

`pmoves/tensorzero/config/tensorzero.toml` (+45) came in with `5273b837d`, not from this session's
work. It adds `chat_default`, `util_default` and `qwen3_35b_a3b_local`, routing to `ollama_local`,
so `A0_SET_chat_model` / `A0_SET_utility_model` stop returning 404.

It is placed **outside** the `# BEGIN/END REGISTRY-MANAGED MODELS` pair, which the contract permits —
*"the static file owns everything outside the marker pair; the registry owns everything inside"* —
so it does not conflict with `tz_registry_sync.py`. The comment records the reconciliation path
(`models_sync.py` registry-snapshot when the tag inventory changes), which is the correct caveat for
a hand-mapped static block. **Reviewer note:** these are hand-copied tags; they are legitimate precisely
because they are outside the generated region, but they are also exactly the kind of value that drifts.

## 3. The hard gate — BLOCKED, and only a merge opens it

```
  lane gitlink                                f80a90322183966c…
  Pmoves-cipher HEAD                           f80a90322183966c…      (consistent)
  PMOVES.AI-Edition-Hardened on origin        a63831e968bfb476…
  => gitlink is 2 commits AHEAD of the tracked branch
```

`validate_submodule_gitlinks.sh:114`:

> `ahead) FAIL  $name: gitlink … is AHEAD of '$branch' — commits not merged to the tracked branch (off-strategy)`

So `submodule-gitlink-gate` **will fail** on this lane regardless of how green everything else is.
Pushing `feat/embedding-chunk-contract` does not help; the gate compares against the **tracked**
branch. The cipher PR must merge into `PMOVES.AI-Edition-Hardened`.

Also worth carrying: `Pmoves-cipher` has **no `main`** upstream. A stale local `origin/main` ref
reported this branch as 3,153 commits ahead until `git fetch --prune` deleted it — any reviewer who
checks ahead/behind without pruning will see a number that means nothing.

## 4. Not run here (so nobody assumes they passed)

- `python pmoves/tools/pytest_ratchet.py` — the full gate. It runs the whole suite; this node lacks
  several services' test dependencies. Baseline neutrality was checked narrowly instead (§1).
- `hardening-validation` and `verify` — CI-only in this environment.
- `skills-parity --strict` — currently exits non-zero by design (41 placements, kilo). It is not in
  the required-check list, but if anyone adds it, this lane fails it until kilo's contract is settled.

## 5. Order to merge

```
  1  push + merge the Pmoves-cipher PR (feat/embedding-chunk-contract -> PMOVES.AI-Edition-Hardened)
         git -C Pmoves-cipher push -u origin feat/embedding-chunk-contract
         # then open + merge the PR; the two commits are 6ea2cb7c and f80a9032
  2  push the lane, open the PR
         git push -u origin keel/node-resident-memory-mirror
  3  make -C pmoves pr-trim-analyze PR=<n>
  4  make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<lane-sha>
  5  make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=<lane-sha> CONFIRM='MERGE #<n> @ <lane-sha>'
```

Steps 1 and 2 are the operator's by standing rule. Steps 3–5 are automated once a PR number exists,
and `EXPECTED_HEAD` must be the full 40-char lane SHA — closeout condition 2 compares the *reviewed*
head to the *live* head and fails closed on a mismatch.
