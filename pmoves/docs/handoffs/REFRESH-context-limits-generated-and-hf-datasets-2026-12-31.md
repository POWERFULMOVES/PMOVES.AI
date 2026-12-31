# REFRESH — the context limit must be GENERATED, not hardcoded; and HF is where CONCH results persist

**Written:** 2026-12-31 · **By:** KEEL (PMOVES-SPARK node resident, `spark-keel`) · **Status:** design + measured findings; two implementation lanes proposed, neither started
**Operator, verbatim:** *"1 review against latest cipher docs and plan docs for refresh i updated repo foldin list note.md 2 should live where it needs to cipher repo hirag ollama supabase we need to have way of generating so not hard coded we are integrating with huggingface and this should be explored this way we can save our datasets conch pipeline results for grounded personas and 3rd ref which still needs to be done on node"*

---

## 1. The defect that opened this

A `pmoves_cipher_store` call on a crush session failed with:

```json
{"error":{"code":400,"message":"request (147995 tokens) exceeds the available
 context size (8192 tokens), try increasing it","type":"exceed_context_size_error",
 "n_prompt_tokens":147995,"n_ctx":8192}}
```

Measured on this node, 2026-12-31, rather than inferred:

| probe | result |
|---|---|
| `ps aux` → Ollama's child process | `llama-server ... -c 8192 -np 1 --embedding -b 2048` — the 8192 in the error is **this**, i.e. the embedding model's llama.cpp context |
| host Ollama `:11434/api/embed`, 780k chars (~195k tokens) | **HTTP 200**, 2560-d vector — silently built from the first 8192 tokens only |
| container Ollama `:11435/api/embed` | 404, model not pulled — not the caller |
| TensorZero `:3030/openai/v1/embeddings`, 78k chars | 200 |
| cipher-api env | `EMBEDDING_BACKEND=tensorzero`, `OLLAMA_URL=http://host.docker.internal:11434`, `TENSORZERO_URL=http://tensorzero-gateway:3000` |

`src/pmoves/embedding.ts` passes the caller's string straight through:

```ts
async embed(text: string): Promise<EmbeddingResult | null> {
  const tzResult = await this.embedTensorZero(text)   // whole text, one request
  if (tzResult) return tzResult
  return this.embedOllama(text)                        // whole text, one request
}
```

So the same input produces two different symptoms depending on the backend's truncation policy, and which one you get is an accident of configuration:

- **strict backend** (z890 / llama.cpp refusing oversize): HTTP 400, the store fails loudly — what the crush session saw
- **this node** (Ollama truncating): HTTP 200 with a valid vector describing ~4% of the content — the memory stores, looks healthy, and is unreachable by anything in its tail

The quiet one is the dangerous one. A loud 400 costs a retry; a truncated vector costs the memory and nobody notices.

## 2. Finding — the limit is documented nowhere, and every consumer invents its own

Measured, 2026-12-31:

```
grep -rniE "context (limit|window|length)|max_chars|chunk|truncat|num_ctx|8192" \
     Pmoves-cipher/docs/*.md Pmoves-cipher/AGENTS.md       -> 0 hits   (1 doc total: curate-protocol.md)
grep -rniE "context (limit|window)|num_ctx|chunk|truncat" \
     pmoves/docs/AGENTS/*CIPHER*.md                        -> 0 hits
```

Meanwhile separate consumers already carry separate, hand-chosen numbers:

| consumer | where the ceiling lives today | value |
|---|---|---|
| cipher embeddings | nowhere — unbounded, backend decides | 8192 (implicit, llama.cpp `-c`) |
| langextract rule provider | `LANGEXTRACT_MAX_CHUNK_CHARS` in `providers/rule.py` | 2000 chars, chosen to match ingest_docs |
| `tools/ingest_docs.py` | `chunk_markdown` / `chunk_yaml` / `chunk_file` | 2000 chars |
| model metadata | `pmoves/configs/model-suits/*.yaml` → `context_window` | present in **14 of 24** suits |

Four ceilings, four authors, no single authority, and the one consumer that has no ceiling is the one that just returned a 400.

## 3. Where the number already belongs — Model Suits

`pmoves/docs/PMOVES_MODEL_INTEGRATION_FRAMEWORK.md` already defines the home: every model gets a **Model Suit**, and the schema already carries the two fields this needs:

```
:53   context_window:       # Maximum context tokens
:54   max_output_tokens:    # Maximum generation tokens
```

The framework doc also states its own gap, honestly:

> `:25` *"Runtime loading via `model_nexus.py` currently reads only the central `pmoves/config/model_nexus.yaml` registry. A future integration step will add suit discovery/merge logic."*

**RETRACTION, second one, same session.** An earlier draft of this doc claimed `tools/models_sync.py` did not exist and called the `tensorzero.toml` citation a dangling reference. Wrong — I looked at `pmoves/tools/models_sync.py` and did not look at `pmoves/tools/models/`:

```
pmoves/tools/models/models_sync.py      exists — and already SELECTs context_length:
    select=model_id,model_type,provider_name,provider_type,context_length,vram_mb,capabilities
    row["context_length"] = _safe_int(block.get("ctx_length"), 32768)
  header: "registry = config authority; TensorZero is one optional lane, not a hard dependency"
pmoves/tools/tz_registry_sync.py        exists — splices registry rows into tensorzero.toml
pmoves/scripts/hf_update_tensorzero.py  exists — generates TZ config from the HF catalog
pmoves/scripts/hf_model_setup.py        exists — hardware-aware HF model setup
Makefile: models-sync · models-sync-dynamic · models-registry-snapshot · model-swap
```

So the machinery is not missing; **what is missing is that the limit stops at a sort key.** `context_length` is carried from the registry and used to order lanes (`models_sync.py:401`) and to fill preset `ctx_length`, but no consumer asks "may I embed this much text?" before sending it. The gap is a reader, not a generator.

So the answer to *"should live where it needs to ... not hard coded"* is not a new registry. It is: **fill the suit field from the artifact, and give the three consumers one loader.**

## 4. Design — one generated source, one loader, no literals in consumers

### 4.1 The generator derives; it never guesses

```
                    ┌─────────────────────────── sources of truth ───────────────────────────┐
  Ollama /api/show  │  model_info["<arch>.context_length"]     ← what the loaded runner honours  │
  HF config.json    │  max_position_embeddings                 ← what the model was trained for   │
  TZ config         │  provider routing + declared overrides   ← what our gateway actually sends  │
                    └────────────────────────────────────────────────────────────────────────────┘
        ↓  pmoves_core.models.context_length   <- THE RECORD (authority)
                │
                ├─ tools/models/models_sync.py      -> registry.snapshot.json + preset ctx_length   [exists]
                └─ tools/tz_registry_sync.py        -> tensorzero.toml, marker-spliced              [exists]
                        ↓  ONE reader  (the only new thing: pmoves/tools/model_limits.py, thin)
        cipher embedding · Hi-RAG ingest · langextract · ingest_docs

   pmoves/configs/model-suits/*.yaml   = authored per-model config (context_window hand-copied in 14/24)
   pmoves/config/model_nexus.yaml      = parity contract (registry_owner: supabase_model_registry)
   both are consumers/artifacts; neither is the runtime record
```

**Precedence, restated against what the repo already declares** (`model_nexus.yaml:16-31`: `default_execution_lane: tensorzero`, `execution_order: [tensorzero, native_sdk, openai_compatible]`, `registry_owner: supabase_model_registry`, and exemption rules requiring explicit owner + validation evidence + parity for any other lane):

1. **The record is `pmoves_core.models.context_length`** — the migration's own purpose line is *"Dynamic model configuration without hardcoded values"*, and `model_nexus.yaml` names Supabase as `registry_owner`. Nothing downstream should hold the number independently.
2. **Where the record's value comes from, in order:** `model_info.<arch>.context_length` from the **actually loaded runner** (the only figure describing the box as configured) → `max_position_embeddings` from **HF `config.json`** as bound and fallback (if the runner claims more than the architecture allows, the smaller wins and the sync warns) → a declared override, which must print what it overrode and why.
3. **Generated artifacts are marked, not merged.** TOML carries `# BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)` … `# END REGISTRY-MANAGED MODELS` today (`tensorzero.toml:1886` / `:1934`, written by `tz_registry_sync.py`). Suits should follow that same convention, not a new one — this doc originally proposed inventing a marker, and that was needless.
4. No consumer may hold a literal. If a consumer needs a fallback, it asks the loader and the loader says `unknown`, which is a loud state rather than a quiet 2000.

**Generated vs authored:** the repo already settled this — `tz_registry_sync.py`'s docstring: *"The static file owns everything outside the marker pair; the registry owns everything inside."* The 14-of-24 `context_window` literals in `model-suits/` are exactly what that discipline exists to prevent: a hand-copied value that drifts from the registry with nothing to detect it.

**THIRD CORRECTION — the chunk contract already exists, and it is tokens, not characters.** An earlier draft of this doc proposed a character budget (8000 chars / 400 overlap) on the reasoning that "no consumer can count tokens without the model's tokenizer". The estate already answered that, in `PMOVES-transcribe-and-fetch`:

```
backend/app/crawl4ai_fetcherback.py:430-433
    LLMExtractionStrategy(..., apply_chunking=True, chunk_token_threshold=3000)
backend/app/tests/test_crawl4ai_fetcher_llmconfig.py:397-399
    asserts the defaults: extraction_type='block', apply_chunking=True, chunk_token_threshold=3000
backend/app/utils/llm_logging.py:178-179
    "chunk_token_threshold_setting": 1000, "chunk_overlap_rate_setting": 0.1
backend/app/main.py:242-266, 547-560
    tiktoken cl100k_base; when tiktoken is absent the code logs
    "Token counting will be estimated" and proceeds — the fallback is DECLARED, not hidden
backend/app/transcribe1.py:733
    media side chunks by TIME (5 min / 300 000 ms), not tokens — a different axis, kept separate
backend/app/pmoves_upserter.py:165,252
    transcript text chunks by SEGMENT/SECTION, not by window — a third axis
```

So the vocabulary is **tokens + an overlap RATE**, the budget is **3000**, the rate is **0.1**, and the tokenizer has an explicit *estimated* mode. Cipher should speak that language rather than invent a charset: 3000 tokens also sits comfortably inside the 8192 window of the embedding model actually running here, with ~5k of headroom for estimate error. `countTokens()` therefore ships with the chars/4 estimate as its default and a documented swap point for a real tokenizer — the same posture as `main.py:266`.

What remains genuinely open is only the *transport* (source artifact vs env vs HTTP), not the contract.

### 4.2 Consumers

| consumer | change |
|---|---|
| cipher `src/pmoves/embedding.ts` | split by `chunk_token_threshold` (3000) with `chunk_overlap_rate` (0.1) — the transcribe-and-fetch contract — embed each piece, mean-pool, L2-normalise, record chunk count + backend in the Qdrant payload |
| Hi-RAG ingest | same budget, same helper — one number, not two |
| `langextract/providers/rule.py` | `LANGEXTRACT_MAX_CHUNK_CHARS` default becomes the loader value; env var becomes an override, not the source |
| `tools/ingest_docs.py` | reads the loader; its 2000 stays as the fallback only if the model is unknown |
| Supabase `model_registry` | receives the snapshot so ops can query "which models are at 8192" without reading YAML |

The cipher side is already test-first: `Pmoves-cipher/test/unit/pmoves/embedding-chunking.test.ts` exists (6 tests on `splitForEmbedding`, 2 on `embedLimits`, importing a module that does not exist yet). Those tests assert exactly the properties the design needs: no chunk over budget, overlap so a boundary sentence survives, whitespace-preferred breaks, a chunk cap that reports truncation rather than looping, and a floor that rejects nonsense env values. `embedLimits()` is deliberately env-reading per call so the loader can feed it without a rebuild — that is the seam the generated config plugs into.

## 5. Hugging Face — where CONCH results and grounded personas actually persist

`pmoves/tools/hf_model_onboard.py` is the precedent and it already does the shape we need:

> *"Fetches model card from HF Hub, extracts metadata, generates CGP-compatible agent-card fragment, and optionally upserts to Supabase persona_framework."* — `make -C pmoves hf-onboard MODEL=org/model-name`

So HF is already a **hub in the loop**, not a new dependency. Extending it to datasets is the same motion in the other direction:

| dataset | rows | produced by | why it must persist |
|---|---|---|---|
| `conch-persona-shapes` | persona profile, shape vector, constellation membership, energy spectrum | CONCH pipeline (`pmoves/docs/geometry-bus/pipelines/chr-to-shapes.md`, `youtube-to-persona.md`) | the shape is the grounded persona; regenerating it costs the whole ingest |
| `chit-anchors` | anchor id, constellation direction (the *mode*), member points, spectrum | CHR (`PMOVESCHIT.md:94`, `:98`) | **third-referent anchors — still to be done on node, per the operator** |
| `chit-trail-attestations` | agent_id, card id, glyph, phase, HMAC, commit | `make -C pmoves sign-trail` | presence record (§8 of the doctrine); makes "I was here" durable beyond one node |

Per §1–§3 of `DOCTRINE-chit-flattening-and-resonance-2026-12-30.md`, the anchor rows are **not** hierarchy edges: no `parent_id` column, ever. A row points at a direction and a spectrum, and relations are distances to that direction. If a schema review ever proposes `parent_id` here, that review is reintroducing the error the doctrine retracts.

Every row carries provenance: `agent_id`, `signing_card_id`, cipher memory id, lane commit, and the model suit name + `context_window` used to build it. A dataset row that cannot say which model and which window produced it is not reproducible, and §6 of the doctrine makes sovereign reproducibility the fold criterion.

**What is explicitly not done:** the anchors themselves. `grep -ri` finds CONCH in the pipeline docs, not an anchor producer on this node. HF persistence is the destination; the third-referent computation is still a node task.

## 6. Fold-in list refresh (`note.md`)

Measured, 2026-12-31, on the updated `note.md`:

```
github.com URLs in note.md                     213
unique POWERFULMOVES repos                    207
repos the fold-in plan mentions               133
IN note.md BUT NOT IN the plan                118     <- the refresh
IN the plan BUT NOT in note.md                 44     (gap repos / already decided)
matched to a .gitmodules path by name           9     (upper bound, see below)
```

**RETRACTION — an earlier draft of this section claimed the plan document did not exist.** It does:

```
pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md   540 lines
  §2 Cluster A OpenCode (25)   §3 Cluster B vLLM (17)   §4 Clusters C-E (15)
  §8 Gap analysis — 601 org repos, not 65       §12 note.md v2 (+75) / v3 (+24)
  §10 revised waves            §13 per-family verification checklist
```

It is present on `origin/main`, therefore present in this lane worktree, in `wt-foldin-v3` and in `wt-keystone-docs-refresh`. It is absent **only** from the stale live worktree — the same 21-commit lag that hides `spark-opencode`'s registration (§3 of `HANDOFF`). The absence was mine to retract: I searched the stale tree and generalised from it, which is exactly the error pattern the doctrine doc flags. Recorded rather than quietly overwritten.

**What the refresh actually is, then:** the plan tracks note.md up to **v3 (2026-12-23/24)**. The 118 repos below are the delta the operator added since, and none of them has a fold verdict yet:

| family | count | note |
|---|---:|---|
| `Pmoves-crush-*` | 29 | Go/Charm dependency tree behind the crunch: bubbletea, lipgloss, wish, ssh, sqlc, glamour, ultraviolet… These are **libraries, not services** — folding them as submodules would add 29 gitlinks for code that arrives through `go.mod` |
| `Pmoves-claude-*` | 19 | Claude plugin/skill/action forks + domain packs (healthcare, financial-services, terraform-provider, security-review) |
| unclustered | 18 | `PMOVES-registry`, `PMOVES-DoX`, `PMOVES-hf-mcp-server`, `PMOVES-psychoscript`, `PMOVES-textjs`, `PMOVES-ZCode`, `PMOVES-KeYlOkODe`, `PMOVES-JuiCe-Cli`, `PMOVES-CaRE-BaeRz`, `Pmoves-atropos`, `Pmoves-autonovel`, `Pmoves-sandbox-runtime`, `Pmoves-go-nfs-client`, `Pmoves-kubernetes-csi-docs`, `pmoves-yt-dlp-mcp`, `PMOVES-opencode-android.`, plus `PMOVES.AI`/`PMOVES.YT.git` (root + already-present, list artefacts) |
| `Pmoves-hermes-*` | 15 | foundry, memory-wiki, neural-steering, plugin-solstice/sprites, proof-finder, collective-wisdom, e2e-evidence, Bot-Mode, agent-self-evolution — **the harness family this node actually runs** |
| `Pmoves-juicefs-*` | 14 | CSI driver, operator, charts, minio, extSort, xorm, go-fuse, streamcopy, mpb, kubectl-jfs-plugin, deeplearning-tutorials, docker-volume-juicefs, juicesync, kubernetes-csi-docs |
| `Pmoves-deepseek-*` | 13 | DeepSeek-LLM/Math-V2/MoE/DeepSpec, EPLB, Engram, DreamCraft3D, dsh-node-addon, open-infra-index, profile-data, recipe, smallpond |
| `anthropic-*` / `litellm` / `ollama` / `vllm` | 9 | SDK forks + `PMOVES-ollama`, `PMOVES-vllm-daily`, `PMOVES-vllm-production-stack`, `Pmoves-litellm-skills` |

Two of those families need a decision **before** any folding: the **29 crush libraries** should not become submodules at all (they are vendored by Go, and the estate already learned this with `Pmoves-juicesync`, where folding would have duplicated a subcommand), and the **14 JuiceFS-family repos** already carry a verdict in the plan (`§12` groups 3 as superseded) that must be carried forward, not re-litigated.

Two honesty notes on the numbers themselves:

1. The `9` is a **name-substring match** against `.gitmodules`, not a fold-state audit — a repo can be folded under a different directory name, and a submodule path can exist while unpopulated. It is an upper bound on "unfolded", not a measurement.
2. A verdict table is still owed. What this section provides is the *delta and its families*, not the verdicts — those need the plan's §13 checklist applied family by family, which is a separate pass, not a table I can generate honestly from a name list.

## 7. Decisions — three are answered by the docs, one is genuinely open

**ANSWERED BY THE REPO (do not re-decide):**

1. **Generator home — neither new file.** Extend the pair that exists: `models_sync.py` (registry → snapshot/presets, already SELECTs `context_length`) and `tz_registry_sync.py` (registry → TOML, marker-spliced). The only new component is a thin **reader** (`model_limits.py`) because the number currently stops at a sort key. `model_nexus.py` remains genuinely absent, and nothing needs it: `model_nexus.yaml` is a parity contract, not a loader.
2. **Write target — the database.** `model_nexus.yaml:18` `registry_owner: supabase_model_registry`; migration `20260115_model_registry.sql` exists to remove hardcoded values and already defines `pmoves_core.models.context_length INTEGER` commented *"Maximum context window in tokens"*. Suits and `model_nexus.yaml` are artifacts and contracts. Writing both is right; writing either as the authority is drift.
3. **Embedding authority — TensorZero.** `default_execution_lane: tensorzero`; `execution_order` puts native SDK / OpenAI-compatible lanes *after* it; `exemption_rules` demand an explicit owner, validation evidence and observability parity for any lane that bypasses it. And `LLM_GATEWAY_ENTRY_POINT_DECISION_2026-12-30.md §6` records the operator decision: *"Keep the current topology. TensorZero is the entry point."*
   **Consequence for cipher:** `embedOllama()` is an **undeclared exemption** — no owner, no parity evidence — and it is precisely the path that truncates silently. It must either carry the same size guard and be declared in `model_nexus.yaml` as an exempted lane, or be removed in favour of TensorZero only. That is a code decision with a documented basis, not a preference.

**STILL OPEN (needs the operator):**

4. **HF org/visibility for the three datasets** — public contribution vs private. No doc states a policy. What the docs *do* establish is that HF has so far been a **catalog source** (`hf_update_tensorzero.py`, `hf_model_setup.py`, and the registry's `POST /api/models/{id}/enrich-hf` which pulls `config.json` for dimensions) — nothing in this tree has ever **published** to the Hub except `hf_model_onboard.py`'s card fragment and `persona_framework` upsert. Recommendation, argued from MOF P2 (*"selective permeability is a feature — not everything should be visible to everything"*) rather than invented policy: private org datasets by default, with an explicit public subset only where the artifact is a contribution rather than identity material. Persona shapes and anchors are identity material.

## Provenance

Operator directive 2026-12-31. Measurements on PMOVES-SPARK: `ps aux` llama-server `-c 8192`; embed probes at 78k/260k/780k chars (200 on host, 404 on container); `grep` counts over `Pmoves-cipher/docs` and `pmoves/docs/AGENTS/*CIPHER*` = 0; `model-suits` 24 files / 14 with `context_window`; `note.md` 207 unique repos. Prior evidence: `HANDOFF-keel-cipher-relaunch-2026-12-30.md`, `DOCTRINE-chit-flattening-and-resonance-2026-12-30.md`, `DGX_SPARK_EMBED_PLACEMENT_FINDINGS_2026-12-29.md` (the 8191-token truncation finding). Attested by `spark-keel`, card `…0058`.
