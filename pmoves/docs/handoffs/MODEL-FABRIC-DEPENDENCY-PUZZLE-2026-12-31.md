# The model-fabric dependency puzzle — mapped, not resolved

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** inventory + exploration procedure. **No verdicts.** TensorZero is *not* hereby the authority.
**Operator, verbatim:** *"tensorzero may be superseded by combination of whats in note.md we have not properly explored each repo to crystalize i mentioned this in previous session the list is a dependency puzzle that we should untangle"* … *"thats why we forked there are multiple integrations and customizations for cipher this one is not overlay neither is hirag or many of the mem layer components and should be throughoughly explored"*

---

## 0. Two corrections this document makes to its predecessor

**(a) "TensorZero is the authority" was premature.** It is what `model_nexus.yaml` and `LLM_GATEWAY_ENTRY_POINT_DECISION` currently *say*, which is a fact about today's config, not a finding about what the estate should run. The decision record itself scoped its claim narrowly — it answered "LiteLLM vs TensorZero at the entry point", not "is TensorZero the right fabric". Treating it as settled was overreach.

**(b) The fork is the integration surface, not a black box.** The predecessor doc argued the limit reader "cannot be a shared module because cipher lives in its own repo and runs in a container". That reasoning is wrong for a *fork we own*. Cipher and Hi-RAG are forked precisely so integrations and customisations can live in-tree; `Pmoves-cipher/src/pmoves/` (`embedding.ts`, `hirag-client.ts`, `memory-routes.ts`, `nats-emitter.ts`, `graph.ts`) is our code, not vendored upstream. A contract can be carried into the fork — as source, as a mounted generated artifact, or as an HTTP read — and choosing between those is a design detail, not a constraint imposed by the repo boundary. Env injection remains a legitimate *option* (the `embedLimits()` seam already reads env per call); it is not the only one, and it should not have been framed as the answer.

---

## 1. What is actually in the model layer today

Measured on this node, 2026-12-31. "files mentioning" counts `.py/.yml/.yaml/.md/.ts` under `pmoves/` excluding `.venv` — a proxy for how entangled a term already is, not for quality of support.

```
  unsloth        43 files      fine-tuning path, already referenced
  e2b           155 files      sandbox / execution infra (code execution, not routing)
  minimax       269 files      provider lane, by far the most-referenced third-party provider
  clip          235 files      multimodal embedding (the "clef in ollama" family)
  conch          41 files      persona/shape pipeline
  needle         29 files      model work already landed
  litellm        22 files      in-process alias shim inside A0
  agentjev        7 files      + /media/.../pmoves-archive/models/agentjev = 1.1 GB ON DISK
  deberta         5 files      classifier/reranker work
```

Repos named in `note.md` that sit in this layer (37 unique, and this is *only* the ones whose names make the layer obvious):

```
vLLM family (15)   PMOVES-vllm · Pmoves-vllm-agentic-api · PMOVES-vllm-daily · Pmoves-vllm-docs
                   Pmoves-vllm-gr · Pmoves-vllm-llm-compressor · Pmoves-vllm-omni
                   PMOVES-vllm-production-stack · PMOVES-vllm-project.github.io
                   Pmoves-vllm-projects-guidellm · Pmoves-vllm-recipes · Pmoves-vllm-router
                   Pmoves-vllm-skills · Pmoves-vllm-speculators
ollama family (4)  PMOVES-ollama · Pmoves-ollama-action · Pmoves-ollama-claude-code
                   Pmoves-ollama-vscode
deepseek (13)      DeepSeek-LLM · DeepSeek-Math-V2 · DeepSeek-MoE · DeepSpec · EPLB · Engram
                   DreamCraft3D · dsh-node-addon-require-builtin · open-infra-index
                   profile-data · recipe · smallpond · awesome-deepseek-coder
platform (5)       PMOVES-hf-mcp-server · PMOVES-litellm · Pmoves-litellm-skills
                   PMOVES-MiNiMaX-CoDeZ · Pmoves-hermes-paperclip-adapter
```

Two names in that list are **routing or observing layers**, which is exactly TensorZero's claimed territory:

- `Pmoves-vllm-router` — a router over the serving engines
- `Pmoves-vllm-projects-guidellm` — guided decoding / constrained generation
- and, outside the vLLM family, the **MiniMax provider verifier** the operator named, which occupies the *verification* lane against 269 files of existing minimax touch points

So the honest statement is: **TensorZero is one of at least three routing candidates, and one of at least two verification candidates, and none of the alternatives has been read.** That is the puzzle.

### 1.1 A fourth metadata source nobody listed: LiteLLM's own model_info

Found in `PMOVES-transcribe-and-fetch/backend/app/utils/llm_registry_service.py:176-178` while chasing the chunking contract:

```python
context_window = model_info.get("max_input_tokens")
if context_window is None:
    context_window = model_info.get("max_tokens")   # Common fallback field name
```

`model_info` there is LiteLLM's model metadata. So the estate already has **four** places a context window can come from, and three of them are machine-readable catalogs rather than hand-written YAML:

| source | shape | written by hand? |
|---|---|---|
| `pmoves_core.models.context_length` (Supabase) | INTEGER column + `metadata` JSONB | no — registry row |
| Ollama `/api/show` → `model_info.<arch>.context_length` | JSON | no — the loaded runner |
| HF `config.json` → `max_position_embeddings` | JSON | no — the model itself |
| **LiteLLM `model_info.max_input_tokens`** | Python dict via the provider catalog | no — provider catalog |

Consequence for the puzzle: "who owns the number" is not a choice between TensorZero and Ollama. It is a *reconciliation* across four catalogs that already disagree silently. Whatever the route layer turns out to be, it will be the place those four get compared — which is a stronger argument for keeping a gateway in the route layer than any vendor preference.

---

## 2. The layer map — seven capabilities, named candidates, exploration status

This is the untangling frame: a tool supersedes another only if it occupies the *same layer* with less cost. Nothing is a verdict until its row has been read and measured.

| layer | what it must own | candidates | status |
|---|---|---|---|
| **Serve** | tokens out of weights onto a socket | Ollama (host, `-c 8192`) · vLLM (`pmoves-vllm`, exited 137) · `PMOVES-vllm-production-stack` · `PMOVES-vllm-daily` | Ollama **live and measured**; vLLM **code fix landed** (`4496f91e8`) but container dead on this host |
| **Route** | pick a provider per request; alias resolution; **and reconcile the four context-window catalogs** (§1.1) | TensorZero (`:3000`, configured) · LiteLLM (in-process lib, already supplies `model_info`) · `Pmoves-vllm-router` · `Pmoves-vllm-projects-guidellm` | TZ **configured and running**; LiteLLM **in use as a metadata source** at `llm_registry_service.py:176`; the other two **unread** |
| **Verify** | prove a provider behaves as declared | MiniMax provider verifier · TZ observability/metrics | verifier **unread**; TZ claims the lane in `model_nexus.yaml` |
| **Embed** | text/image → vector, with a size contract | Ollama `qwen3-embedding:4b` (truncating at 8192) · TZ `qwen3_embedding_4b_local` · CLIP/CONCH multimodal (235/41 files) · agentjev/deberta/needle | one dense model live; **the size contract does not exist anywhere** |
| **Fine-tune** | produce or adapt weights | Unsloth (43 files) · DeepSeek recipes (`recipe`, `smallpond`, `Engram`, `EPLB`, `DeepSpec`) · `Pmoves-vllm-llm-compressor` | **entirely unread** as a layer |
| **Execute** | run agent-authored code safely | E2B (155 files) · sandbox runtime · OpenCode/Codex harnesses | unread as a *model-fabric* concern, may be orthogonal |
| **Store** | keep weights/caches reachable across the stack | `pmoves-archive` (3.6T, 345G used) · JuiceFS 1.0P virtual (60K used) · HF Hub | archive **established** (`ollama/` 212G, `models/agentjev` 1.1 GB); JuiceFS mounted but empty |

The first useful conclusion is structural, not a winner: **the layers are not competing, and the puzzle is the seams between them** — chiefly *route ↔ serve* (who declares the context window, who enforces it) and *store ↔ serve* (which store is canonical for deployable weights). TensorZero does not own serve or store, so "superseded" can only be true of the route layer.

---

## 3. Exploration procedure — per repo, five questions

For each candidate, and only then a verdict. The output of each pass is a short row, not an essay.

1. **What does it own?** one sentence, quoted from its README, not inferred from its name. (`Pmoves-vllm-router` "router" could be a load balancer, a model registry front-end, or a request rewriter.)
2. **What does it require to run?** process, port, state store, GPU, credentials. Anything requiring a new datastore on a 94%-full node enters with a cost.
3. **What does it overlap, exactly?** name the TZ/LiteLLM/Ollama feature it duplicates — `[functions.*]`/variants, aliases, fallbacks, OTEL, per-provider auth.
4. **What is the integration cost in *our* forks?** `Pmoves-cipher/src/pmoves/embedding.ts` + `hirag-client.ts` + A0's `model_providers.yaml` are the places that would have to change. Count the files.
5. **What would we lose?** the honest reverse: what does today's choice do that the candidate does not.

Order of work, cheapest first: **route layer** (`Pmoves-vllm-router`, `guidellm`, MiniMax verifier) → **serve** (production-stack vs daily vs the compose we have) → **embed** (CLIP/CONCH vs the text embedder) → **fine-tune** (unsloth, deepseek recipes). Do not start with fine-tune; it is the largest and least blocking.

---

## 4. What this means for the decision that is actually blocking today

The 8,192-truncation defect does **not** wait for the puzzle. Two facts are independent of which router wins:

1. **A serve layer has a context window, and its consumer must respect it.** Whichever of Ollama/vLLM serves the embedding, the caller must ask before sending. The contract belongs to the *serve* layer; the enforcement belongs in the *consumer* forks (cipher, Hi-RAG) because we own them.
2. **Silent truncation is worse than a 400** regardless of vendor. Verified here: 780k chars → HTTP 200 with a vector describing ~4% of the input.

So the sequencing that respects both the defect and the puzzle:

```
  step 1  cipher: chunk in embed() so both backends behave identically   (blocked, tests written)
  step 2  cipher: read the budget from a generated artifact, not a literal — HOW is now open
          again, because the fork may carry a reader in-tree:
            (a) generated JSON snapshot mounted into the container   (models_sync.py already emits one)
            (b) env injected by compose from that snapshot           (models_sync.py already writes env overrides)
            (c) HTTP read of the registry API                        (runtime truth, needs the API up)
          all three are legitimate in a fork; (a) is the most testable, (c) the most current
  step 3  route layer exploration (§3 order) — then, and only then, revisit who owns the number
```

Step 1 is not a vote for TensorZero. It is the minimum that makes the two backends stop disagreeing about what a vector means.

---

## 5. Open questions, for the operator rather than for a doc

1. **`Pmoves-vllm-router` vs TensorZero route** — is the router intended to sit *in front of* TZ, or to replace its routing? This one question decides whether the rest of the vLLM family is additive or substitutive.
2. **MiniMax verifier vs TZ observability** — verify at the provider edge (per-provider probe) or at the gateway (per-request metrics)? They answer different questions; is the intent both?
3. **Decision models** — "a0 has one, orgism, open jev deberta needle": are these *routing* decision models (a learned router competing with TZ routing) or *task* models (a capability the fabric must serve)? `agentjev` being 1.1 GB on the archive suggests a real artifact is already in play.
4. **CLIP/CONCH in the embed layer** — is multimodal embedding a second collection alongside `pmoves_cipher_memory` (dense+BM25), or does it replace the text embedder for persona work? This changes the Qdrant schema, so it should be decided before the third dataset lands.
5. **Store canonicality** — `pmoves-archive` holds Ollama (212G) and agentjev (1.1 GB); JuiceFS is mounted but empty. Which is the deployable-weights store for "ready to serve across the stack"? Right now the answer is "whichever directory something was put in".

## Provenance

Operator directive 2026-12-31. Measured: `grep -rli` file counts per term; `lsblk` (`sda` 3.6T ext4 → `/media/powerfulmoves/pmoves-archive`, 345G used, 3.1T free); `du -sh` archive stores (`ollama` 212G, `models/agentjev` 1.1 GB); `note.md` repo inventory (37 model-layer repos of 207). Prior: `REFRESH-context-limits-generated-and-hf-datasets-2026-12-31.md` (§3/§4/§7 corrections), `LLM_GATEWAY_ENTRY_POINT_DECISION_2026-12-30.md` (scoped to the entry point only). Attested by `spark-keel`, card `…0058`.
