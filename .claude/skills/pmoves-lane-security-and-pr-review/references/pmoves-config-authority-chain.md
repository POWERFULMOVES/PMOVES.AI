# PMOVES config authority chain — where a model limit actually lives

Measured 2026-12-31 on PMOVES-SPARK while diagnosing a `pmoves_cipher_store` 400. Use this instead
of re-deriving the chain; re-verify with the commands at the bottom before quoting numbers.

## The chain (authority → artifacts → consumers)

```
pmoves_core.models.context_length          <- THE RECORD (SQL: 'Maximum context window in tokens')
   migration pmoves/supabase/migrations/20260115_model_registry.sql
     purpose line: "Dynamic model configuration without hardcoded values"
                    "TensorZero TOML generation from database"
     tables: model_providers(type: openai_compatible|anthropic|ollama|vllm|custom)
             models(model_type: chat|embedding|reranker|vl|tts|audio|image,
                    capabilities JSONB, vram_mb, context_length)
             model_aliases(model_id, context e.g. agent_zero|deepresearch|coding|default)
   ↓
pmoves/tools/models/models_sync.py         EXISTS (note the models/ subdirectory)
     subcommands: sync | sync-dynamic | swap | seed-list | registry-snapshot
     SQL: select=model_id,model_type,provider_name,provider_type,context_length,vram_mb,capabilities
     header: "registry = config authority; TensorZero is one optional lane, not a hard dependency"
     --check exit codes: 0 clean · 1 drift · 2 UNDECIDED (an outage is never reported as drift)
   ↓
pmoves/tools/tz_registry_sync.py           EXISTS
     splices only [models.registry_*] tables into tensorzero.toml
     docstring: "The static file owns everything outside the marker pair; the registry owns
                 everything inside."
   ↓
# BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)   tensorzero.toml:1886
# END REGISTRY-MANAGED MODELS                                    tensorzero.toml:1934
   ↓
consumers: cipher embedding · Hi-RAG ingest · langextract rule.py · tools/ingest_docs.py
```

`pmoves/config/model_nexus.yaml` (8,969 bytes) is a **parity contract**, not a loader:

```
:16  default_execution_lane: tensorzero
:18  registry_owner: supabase_model_registry
:24  execution_order: [tensorzero, native_sdk, openai_compatible]
:28  exemption_rules: native SDK lanes need an explicit owner, validation evidence, and the
      same logical event/metrics fields; if parity cannot be held, route back through TensorZero
```

`pmoves/tools/model_nexus.py` genuinely does not exist — and nothing needs it. The framework doc's
line about "runtime loading via `model_nexus.py`" describes a tool that was never written; treat
`model_nexus.yaml` as declarative policy.

`pmoves/configs/model-suits/*.yaml` is authored per-model config; `context_window` is hand-copied
and present in only **14 of 24** suits — i.e. the drift the marker convention exists to prevent.

## Four catalogs, not one — "who owns the number" is a reconciliation problem

Measured 2026-12-31. The same context window is available from four machine-readable sources, and
they disagree silently. Do not frame this as TensorZero-vs-Ollama; frame it as a reconciliation:

| source | shape | written by hand? |
|---|---|---|
| Supabase `pmoves_core.models.context_length` | INTEGER column + `metadata` JSONB | no — registry row |
| Ollama `/api/show` → `model_info.<arch>.context_length` | JSON | no — the **loaded runner** (the only figure describing the box as configured) |
| HF `config.json` → `max_position_embeddings` | JSON | no — the model itself (use as the bound) |
| **LiteLLM `model_info.max_input_tokens`** | Python dict via the provider catalog | no — provider catalog |

The fourth is easy to miss because it lives outside `pmoves/`:

```python
# PMOVES-transcribe-and-fetch/backend/app/utils/llm_registry_service.py:176-178
context_window = model_info.get("max_input_tokens")
if context_window is None:
    context_window = model_info.get("max_tokens")   # Common fallback field name
```

Precedence that survives all four: loaded-runner value wins for anything we execute; the HF
architecture value is the sanity bound (if the runner claims more than the model supports, the
smaller wins and the sync should warn); a declared override must print what it overrode and why.

## The chunk contract — TOKENS with a RATE, and it already exists

Do **not** invent a chunk size. The estate's chunker is `PMOVES-transcribe-and-fetch/backend/app`,
and it answers the question the embedding path fails to ask:

```
crawl4ai_fetcherback.py:430-433
    LLMExtractionStrategy(..., apply_chunking=True, chunk_token_threshold=3000)
tests/test_crawl4ai_fetcher_llmconfig.py:397-399
    asserts the defaults: extraction_type='block', apply_chunking=True, chunk_token_threshold=3000
utils/llm_logging.py:178-179
    "chunk_token_threshold_setting": 1000, "chunk_overlap_rate_setting": 0.1
main.py:242-266, 547-560
    tiktoken cl100k_base; if tiktoken is absent it logs
    "Token counting will be estimated" and proceeds   <- estimate is a DECLARED mode
```

**Three axes, deliberately separate — do not unify them:**

| axis | unit | where |
|---|---|---|
| text extraction / embeddings | tokens, 3000 threshold, 0.1 overlap **rate** | `crawl4ai_fetcherback.py` |
| media | **time** — 5 min / 300,000 ms windows | `transcribe1.py:733`, `process_audio_in_chunks(chunk_duration_ms=300000)` |
| transcripts | **segment / section** units, not windows | `pmoves_upserter.py:165,252` |

`pmoves_upserter.py` is **not** the embed path — it writes Supabase transcript tables
(`video_transcriptions_full`, segments), not vectors. `vector_search.py` only counts tokens for
accounting (`self.tokenizer.encode(...)`).

Budget arithmetic that makes 3000 the right default: the embedding model this node runs has an
8192-token window (`llama-server -c 8192 --embedding`), so 3000 tokens with a 0.1 rate leaves ~5k
of headroom for tokenizer-estimate error. A consumer's splitter should therefore be
`{maxTokens: 3000, overlapRate: 0.1}` with a `countTokens()` that defaults to a chars/4 estimate
and documents the swap point for a real tokenizer — mirroring `main.py:266`, not hiding it.

## The embedding failure this chain explains

`Pmoves-cipher/src/pmoves/embedding.ts` sent the whole string in one request:

```ts
async embed(text: string) {
  const tz = await this.embedTensorZero(text)   // no size handling
  if (tz) return tz
  return this.embedOllama(text)                 // no size handling
}
```

Same input, two symptoms, depending only on the backend's truncation policy:

| backend | behaviour | evidence |
|---|---|---|
| strict llama.cpp / z890 | HTTP 400 `{"type":"exceed_context_size_error","n_prompt_tokens":147995,"n_ctx":8192}` | the crush session's store call |
| this node's Ollama (`llama-server -c 8192 --embedding`) | **HTTP 200**, 2560-d vector, built from the first 8192 tokens only | 78k / 260k / 780k-char probes all returned 200 |
| TensorZero `:3030/openai/v1/embeddings` | 200 at 78k chars | probe |

Interpretation rule that generalises: **a 200 does not mean the vector represents the input.**
Assume truncation, guard client-side to a chunk budget, then embed each chunk and pool. Confirm
the backend's context with `ps aux | grep llama-server` — Ollama's child process prints `-c <ctx>
--embedding`, which is the number that appears in the error.

## Where HF already sits (for dataset work)

- `pmoves/tools/hf_model_onboard.py` — fetches a model card, builds a CGP agent-card fragment,
  optionally upserts `persona_framework`. the HF onboarding flow (a proposed entry point; no `hf-onboard` target exists in this tree).
- registry API `POST /api/models/{id}/enrich-hf` — pulls `config.json` for dimensions, tags, CUDA.
- `pmoves/scripts/hf_update_tensorzero.py`, `hf_model_setup.py` — HF as a catalog source.
- Nothing in the tree **publishes datasets**; `HF_TOKEN` is in the env contract (names only).
  Visibility policy is unstated ⇒ recommend private org by default (MOF P2: selective
  permeability), public only where the artifact is a contribution rather than identity material.

## Re-verify (cheap)

```bash
find pmoves -name "models_sync.py" -o -name "tz_registry_sync.py" | grep -v node_modules
grep -nE "BEGIN REGISTRY-MANAGED" pmoves/tensorzero/config/tensorzero.toml
grep -nE "registry_owner|default_execution_lane|exemption_rules" pmoves/config/model_nexus.yaml
grep -c context_length pmoves/supabase/migrations/20260115_model_registry.sql
grep -l context_window pmoves/configs/model-suits/*.yaml | wc -l    # 14 of 24 on 2026-12-31
ps aux | grep -o "\-c [0-9]* --embedding"                           # the real embed context
```

Probe the endpoint itself with `scripts/probe-embed-context-limit.py`.
