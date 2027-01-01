# Learnings & receipts — 2026-12-31 (KEEL lane)

**For:** `pr-learnings-encode` · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Purpose:** every claim below carries a command a reviewer can re-run, and the output that was actually observed

---

## 1. Receipts — verified fixes

Each row is *claim → command → observed*. If a receipt does not reproduce, the fix is not real.

| # | claim | command | observed |
|---|---|---|---|
| R1 | image embedding works at 768 | `curl -F file=@/tmp/probe.png http://127.0.0.1:8109/embed/image` | `HTTP 200`, dim 768 (was `500 OSError: Can't load the model`) |
| R2 | audio embedding works at 512 | `curl -F file=@/tmp/probe.wav http://127.0.0.1:8108/embed/audio` | `HTTP 200`, dim 512 (was `500`) |
| R3 | text embedding unchanged at 2560 | `curl :3030/openai/v1/embeddings` | `200`, dim 2560 |
| R4 | probe media is synthetic, not reused | `ffmpeg -f lavfi -i color=c=blue:s=224x224 -frames:v 1 /tmp/probe.png` | 751 B PNG; `sine 440/3 s/48 kHz` → 288 KB WAV |
| R5 | multimodal volume is pinned, not project-prefixed | `docker inspect pmoves-clip-embed-1 --format '{{range .Mounts}}{{.Name}}{{end}}'` | `pmoves-multimodal-hf-cache`; before the `name:` pin it mounted an **empty** `pmoves_multimodal-hf-cache` |
| R6 | query embeds are bounded | 300,030-char query → `pmoves_cipher_search` | `HTTP 200` + log `pmoves-embed: query truncated to ~3000 tokens (was ~75008)` |
| R7 | writes are capped at 10,000 **chars** | `pmoves_cipher_store` with a large payload | `{"code":"too_big","maximum":10000,"path":["content"]}`; cap dated `92110661` 2026-01-25 |
| R8 | chunking is in the deployed image | `docker exec pmoves-cipher-api-1 grep -c splitForEmbedding /app/dist/pmoves/embedding.js` | 11 refs; container rebuilt 2026-12-31 |
| R9 | `embedQuery` is in the deployed image | same, `embedQuery` | 2 refs |
| R10 | crush selection is deterministic + explicit | `pytest pmoves/tests/test_crush_model_selection.py` | 6 passed; 15 existing crush tests pass |
| R11 | provider cascade refuses to destroy markers | `pytest pmoves/tests/test_provider_cascade_markers.py` | 3 passed; against the real 2,048-line file: REFUSED, `dump()` reached 0, byte-identical |
| R12 | skills parity improved | `make -C pmoves skills-parity` | 234 missing / 6 harnesses → **41 missing / 1 harness** (`kilo`) |
| R13 | FlOO$ pairing is valid | `make -C pmoves floos-pr-monitor-validate` | `[PASS]`, 4 steps in order |
| R14 | inventory is deterministic | `python3 pmoves/scripts/gen_repo_inventory.py` twice | byte-identical JSON; 207 repos |

---

## 2. Known Roads — what changed

`pmoves/docs/operations/KNOWN_ROADS_LANES_PRS_FLOOS.md` (new) records all of it, resolved not grepped.

- **Lanes** — no target by design: register `CLAIM` row + `git worktree add` + closing `NOTE`.
- **PRs** — `pr-monitor{,-strict,-chit-packet}`, `pr-trim-analyze` (classify threads *before* arguing), `pr-trim-resolve/report`, `pr-trim`, `pr-closeout-audit PR=N EXPECTED_HEAD=<full-sha>`, `pr-closeout-merge … CONFIRM='MERGE #N @ sha'`.
- **FlOO$** — `floos-status` (3 pairings OK, v1.0.0), `floos-pr-monitor-validate` `[PASS]`, `floos-pr-monitor-run-dry` (completion `skills.pipeline.pr-monitor-graphiti-chit.v1`).
- **Provider** — `provider-list` / `provider-check` / `provider-activate`; `zai` is a first-class provider with `glm_coding_plan`.
- **Ordering rule discovered** — `validate_submodule_gitlinks.sh:114`: a gitlink **ahead** of the tracked branch fails as *"commits not merged to the tracked branch (off-strategy)"*. `Pmoves-cipher`'s tracked branch is `PMOVES.AI-Edition-Hardened`, and the remote has **no `main`** — a stale local `origin/main` once reported the branch as 3,153 commits ahead until `git fetch --prune` deleted it.

---

## 3. Runbooks that need refreshing

| runbook | what is now wrong or missing |
|---|---|
| `pmoves/docs/skills/PMOVES_SKILLS_REVIEW.md` | refreshed this session: delta reconciled to APPLIED, projection status measured, 15-repo inventory added. Then needs the kilo resolution once its contract is decided. |
| `.claude/PATTERNS.md` (Known Roads) | should point at `KNOWN_ROADS_LANES_PRS_FLOOS.md`; it currently predates the provider roads being enumerated |
| `pmoves/docs/operations/MERGE_MECHANICS.md` | should carry the gitlink **ordering** rule (ahead ⇒ FAIL ⇒ merge the submodule PR first); it currently covers threads-vs-CI only |
| `pmoves/docs/operations/PR_CLOSEOUT.md` | step for submodule gitlinks belongs in the fail-closed list |
| multimodal runbook (none exists) | the four-defect sequence (weights · mount · **CA bundle** · transformers 5.x) is now written down only in a handoff; it belongs in a service page beside `services/flute-gateway/README.md` |
| `env.shared` / secrets docs | record that `provider-activate` needs **no** `KEY=` once the funnel has run — passing one puts the secret in argv |

---

## 4. Validation backlog — new knowledge worth verifying

From `note.md`'s upstream links, in order of how much they would change a decision.

**`Pmoves-models.dev` — the fork of models.dev (432,460-byte `models.json`, `models/<provider>/`, own 33,109-byte `AGENTS.md`)**

This is the most consequential item on the list and it is already forked. The estate has **four disagreeing context-window catalogs** (Supabase `context_length`, Ollama `model_info`, HF `max_position_embeddings`, LiteLLM `max_input_tokens`). models.dev is a fifth — purpose-built, community-maintained, per-model **context limits, capabilities, modalities and pricing**. It may be the reconciliation source nobody wired:

```bash
# does the fork cover the models this node actually runs?
curl -s https://models.dev/api.json | jq '."zai".models."glm-5.2".limit.context'   # validate, do not assume
```

Validation that matters: for our five running models, compare models.dev's `limit.context` against all four existing catalogs. If it agrees with the *effective* limit we measured (8,192 for the embedding backend), it can replace hand-maintained values; if it reports the *nominal* 500k, it is a sixth opinion rather than a resolution — and that is worth knowing before anyone cites it.

**VALIDATED, not assumed (2026-12-31):**

```
  schema        models/<provider>/<model>.toml · schema = 2 · v2_only = true
                  type = embedding|decision|chat… · name · family · description
                  open_weights · release_date · license
                  [modalities] input/output   [capabilities] tools/reasoning/temperature/top_p/top_k
                  [limit] context / output    [[weights]] label + url
                and — the part that makes it trustworthy — a comment header citing the source URL and
                the date it was accessed, e.g. "Repository created 2024-04-20 (Hugging Face API createdAt)"

  coverage      models/alibaba exists (gte-large-en-v1.5 → context = 8_192, output = 0, weights → HF)
                models/zai · models/z-ai · models/zhipu · models/glm  ->  ALL 404
```

Two consequences worth carrying:

1. **The provider we just activated has zero metadata coverage.** `provider-activate PROVIDER=zai` adds
   seven `chat_zai*` models to TensorZero, and the model-metadata layer — the one that carries
   `[limit] context` — has no row for any of them. So the context limit for `chat_zai_glm52` will come
   from the provider's own docs or from a hand-written TZ block, not from a curated source. That is the
   same seam as the four disagreeing catalogs, now with a fifth opinion that is simply absent.
2. **`[limit] context = 8_192` on an embedding model is the number this node actually runs.** The gte
   row states the model's real ceiling; our embedding backend runs `llama-server -c 8192`. Those agreeing
   is the first evidence that models.dev expresses *effective* limits rather than marketing ones — which
   is exactly the property that would let it reconcile the other four.

So the validation task is now concrete rather than a research note: add `models/zai/*.toml` for the seven
`chat_zai*` models (with sourced comments), then diff models.dev's `limit.context` against Supabase
`models.context_length`, Ollama `/api/show`, HF `max_position_embeddings` and LiteLLM `max_input_tokens`
for the five models this node runs. Four disagreeing catalogs plus one curated, sourced database is a
reconcilable set; five opinions with one blank is not.

**Others, one line each:**

- `docs.z.ai/release-notes/new-released` ×2 + `devpack/resources/memory-mechanism` + `best-practice` — new GLM releases and the memory/context behaviour; the provider road activates `glm-5.2`, so its documented context policy is the one to check against.
- `docs.litellm.ai/docs/agent_resources` + `/decisions` — LiteLLM is one of the four catalogs and owns `max_input_tokens`; its "decisions" page may already state the reconciliation rule.
- `build.nvidia.com/spark/vllm` ×2 — the Spark serving guide; relevant because `pmoves-vllm` is `Exited (137)` and the version decision (0.53/0.55 @32k vs 0.49 @16k) is still open.
- `huggingface` MCP (`PMOVES-hf-mcp-server` in the inventory, 3 config references) — model discovery/metadata from the HF side; the third of the four catalogs.
- Ollama API — `/api/show` → `model_info.<arch>.context_length`; **already proven unreliable here**: the host server runs `-c 8192` and silently truncates while reporting success.
- YouTube ×2 — line 21 `ai playlist`, line 25 **`missing link validation playlist`**. The second is literally a validation task someone already named; it should become a `pmoves/docs/validation/` checklist rather than a playlist.

---

## 5. What is still blocking merge

```
  Pmoves-cipher f80a9032 is 2 commits AHEAD of PMOVES.AI-Edition-Hardened
  -> submodule-gitlink-gate fails "off-strategy" until that PR MERGES (not merely is pushed)

  1  push + merge the Pmoves-cipher PR                 (operator)
  2  push this lane; open the PMOVES.AI PR
  3  make -C pmoves pr-trim-analyze PR=<n>
  4  make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<lane-sha>
  5  make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=<lane-sha> CONFIRM='MERGE #<n> @ <lane-sha>'
```

Lane state at write time: **28 commits ahead**, clean tree, 1,379 register rows, nothing pushed.
