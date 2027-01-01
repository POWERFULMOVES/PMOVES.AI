# Session handoff — KEEL lane, 2026-12-31 → 2027-01-01

**Agent:** `spark-keel` (PMOVES-SPARK) · harness `hermes-agent` · model `deepseek-v4.1-flash:cloud`
**Branch:** `keel/node-resident-memory-mirror` (lane worktree `~/agent-zero/PMOVES.AI-keel-lane`)
**State at write:** 30 commits ahead of `origin/main` · tree clean · 1,380 register rows · **nothing pushed**

---

## 0. The process failure this session has to record

**Cipher was available from the first minute and was used only at the end.** Verified now:

```
  make -C pmoves cipher-identity AGENT=spark-keel
    agent          spark-keel
    signing card   yes
    cipher mode    per-agent
    writes land as spark-keel
```

`signing card: yes` — the minted token and active card were in place. Nothing about this session's
start was missing except a check that takes one second. The consequence is concrete: a session that
touched embedding chunking, query bounding, Qdrant collections, skills parity and provider
activation ran with no `agent_checkpoint` until the last hour, so a cold start on this lane would
have had to reconstruct the whole arc from handoffs instead of recalling it.

It is not a capability gap, it is an omission, and the fix is procedural — see §6, which adds the
check to the skill so it happens before work rather than after.

---

## 1. What this session actually established

| area | outcome | receipt |
|---|---|---|
| multimodal roster | CLIP 768 / CLAP 512 / text 2560 all verified 200, from `healthy`-but-500 | LEARNINGS R1–R5 |
| four stacked defects | no weights · no mount · **no CA bundle** · transformers 5.27.1 drift | handoff `INGESTION-SURFACES…` §UPDATE |
| volume identity | compose prefixes `pmoves_`; a hand-seeded hyphen volume sat beside the empty one it mounted | LEARNINGS R5 |
| cipher input bounding | documents chunk + pool; **queries truncate the head in one call**; five query embeds were the only uncapped path | LEARNINGS R6 |
| the 10,000-**char** write cap | `memory-manager.ts:21`, added 2026-01-25, predates every image — so 147,995 tokens could not have come from a write | LEARNINGS R7 |
| deployed vs committed | container rebuilt AND repo `dist/` rebuilt; crush's cipher is HTTP to :8105, so no stdio restart needed | LEARNINGS R8–R9 |
| crush model selection | explicit `PMOVES_CRUSH_{LARGE,SMALL}` wins; `_pick_for_role` replaces `models[0].id` (a *small* model could hold the large slot) | LEARNINGS R10 |
| provider cascade | **reviewed, not fired**: key already supplied · `toml` missing · `toml.dump` would delete 399 comments + the registry markers · running gateway mounts the live tree, 21 behind | `PROVIDER_CASCADE_REVIEW…` |
| skills parity | 234 missing / 6 harnesses → **41 / 1** (kilo only) | LEARNINGS R12 |
| note.md | untracked by your decision; tracked derivative + fingerprint (`e4a0ab68…`), 207 repos vs 162 analysed, 142 never analysed | `REPO_INVENTORY_2026-12-31.md` |
| models.dev | fork validated (schema 2 TOML, effective limits: gte `context = 8_192`); **`models/zai` 404 — the provider we're about to activate has no metadata row** | LEARNINGS §4 |

---

## 2. Artifacts, in reading order

```
  pmoves/docs/operations/KNOWN_ROADS_LANES_PRS_FLOOS.md        lanes · PRs · FlOO$ · providers, all resolved
  pmoves/docs/operations/PROVIDER_CASCADE_REVIEW_2026-12-31.md  the cascade, reviewed before firing
  pmoves/docs/handoffs/LEARNINGS-RECEIPTS-2026-12-31.md         14 receipt rows, claim → command → observed
  pmoves/docs/handoffs/NOTE-MD-DELTA-ANALYSIS-2026-12-31.md      note.md as a delta, not from scratch
  pmoves/docs/PMOVES.AI PLANS/REPO_INVENTORY_2026-12-31.md/.json 207 repos + fingerprint
  pmoves/docs/skills/PMOVES_SKILLS_REVIEW.md                    reconciled + projection measured + 15-repo inventory
  pmoves/docs/handoffs/INGESTION-SURFACES-AND-EMBEDDING-ROSTER-2026-12-31.md
  pmoves/docs/handoffs/MULTIDIM-LAYOUT-WEIGHTS-REVIEWERS-2026-12-31.md
  pmoves/docs/handoffs/QDRANT-SETTINGS-REVIEW-2026-12-31.md
  pmoves/docs/handoffs/CRUSH-400-AND-PR-KNOWN-ROADS-2026-12-31.md
```

Code: `pmoves/scripts/provision_qdrant_multimodal.py` · `pmoves/scripts/gen_repo_inventory.py` ·
`Pmoves-cipher` `6ea2cb7c` + `f80a9032` · `pmoves/tools/crush_configurator.py` ·
`pmoves/tools/provider_cascade.py` (marker guard).
Tests: `embedding-chunking`, `embedding-query-cap`, `test_crush_model_selection`,
`test_provider_cascade_markers`.

---

## 3. What is blocked, and by what

**One thing blocks merge: the submodule gitlink.** `Pmoves-cipher` `f80a9032` is 2 commits **ahead**
of `PMOVES.AI-Edition-Hardened`, and `validate_submodule_gitlinks.sh:114` fails that as
*"commits not merged to the tracked branch (off-strategy)"*. Pushing the branch is not sufficient;
the PR must **merge**. Note also that `Pmoves-cipher` has **no `main`** upstream any more — a stale
local ref made the branch look 3,153 commits ahead until `git fetch --prune` removed it.

```
  1  push + merge the Pmoves-cipher PR                       (operator; push is reserved)
  2  push this lane, open the PMOVES.AI PR
  3  make -C pmoves pr-trim-analyze PR=<n>
  4  make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<lane-sha>
  5  make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=<lane-sha> CONFIRM='MERGE #<n> @ <lane-sha>'
```

---

## 4. Open decisions (not mine to make)

1. **Provider activation path** — the durable fix is a responsibility split: `provider_cascade`
   writes secret · registry rows · lane assignments · NATS; `tz_registry_sync` owns
   `tensorzero.toml` inside the marker pair. Until then the road fails loudly at step 2, which is
   correct but not an activation.
2. **Which tree activation targets** — the gateway mounts the live tree (21 behind); the lane is 0
   behind. Bring the live tree current, or activate in the lane and copy the config in as a
   reviewed step.
3. **kilo's skill contract** — project canonical skills into `.kilocode/skills` as gitignored copies
   (parity → 0), or declare kilo native-only and teach `skills_parity.py` to say so. Blocked behind
   #3698, which owns that file today.
4. **`models/zai/*.toml`** — seven `chat_zai*` models have no metadata row; authoring them is the
   precondition for reconciling the five context-window catalogs.

---

## 5. Known regressions to watch

- #3686 moves five skill submodules to repo root and **rewrites `skill-pairings.yaml`** — this
  session's two pairings entries are in that file and must rebase with it.
- #3698 (today) rewrites `skills_parity.py` and registers three harnesses — the 41-placement figure
  is measured against a base it moves.
- The live tree carries 8 commits and other lanes' dirt; it is not a safe place to commit.

---

## 6. Durable fix for §0 (applied with this handoff)

The lane skill now opens with a cipher-availability check, so the next session cannot leave its
memory unused:

```make
make -C pmoves cipher-identity AGENT=<agent-id>     # expect: signing card yes · mode per-agent
```

If that line is not the first thing run, the session has no checkpoint and the cold start pays for
it. `signing card: no` means the token outlives the authority that issued it — stop and mint before
writing anything, because everything this lane does is only durable once it is signed.
