# PMOVES model fabric — layer map and exploration procedure

Companion to `pmoves/docs/handoffs/MODEL-FABRIC-DEPENDENCY-PUZZLE-2026-12-31.md` in the repo.
Read this **before** writing any sentence of the form "X is the authority" or "X supersedes Y".

## Why the frame exists

Operator, 2026-12-31: *"tensorzero may be superseded by combination of whats in note.md we have
not properly explored each repo to crystalize … the list is a dependency puzzle that we should
untangle."* The estate's `note.md` is a raw list of org repos; the fold-in plans classify them by
*wave*, not by *layer*, which is why the list reads as an undifferentiated 200-item puzzle.

The useful reduction: **a tool can only supersede another tool that occupies the same layer.**
Everything else is additive or orthogonal.

## The seven layers

| layer | what it must own | candidates named in `note.md` / in-tree | status as of 2026-12-31 |
|---|---|---|---|
| **Serve** | tokens out of weights onto a socket | Ollama (host `-c 8192`) · vLLM (`pmoves-vllm`) · `PMOVES-vllm-production-stack` · `PMOVES-vllm-daily` | Ollama live and measured; vLLM code fix landed (`4496f91e8`) but container dead on SPARK |
| **Route** | pick a provider per request, resolve aliases | TensorZero (`:3000`) · LiteLLM (in-process lib in A0) · `Pmoves-vllm-router` · `Pmoves-vllm-projects-guidellm` | TZ configured and running; **the other three never read** |
| **Verify** | prove a provider behaves as declared | MiniMax provider verifier · TZ metrics/observability | verifier never read; TZ claims the lane in `model_nexus.yaml` |
| **Embed** | text/image/audio → vector **with a size contract** | Ollama `qwen3-embedding:4b` · TZ `qwen3_embedding_4b_local` · CLIP 768-d · CLAP 512-d · agentjev / deberta / needle | one dense 2560-d model live and verified; **contract now implemented** in cipher (`6ea2cb7c`: split to 3000 tokens / 0.1 overlap, per the transcribe-and-fetch contract) — image and audio embedders are healthy-but-unfilled, see `references/embedding-modalities-and-roster.md` |
| **Fine-tune** | produce or adapt weights | Unsloth (43 files mention it) · DeepSeek recipes (`recipe`, `smallpond`, `Engram`, `EPLB`, `DeepSpec`, `DeepSeek-MoE`) · `Pmoves-vllm-llm-compressor` | entirely unread as a layer |
| **Execute** | run agent-authored code safely | E2B (155 files) · sandbox runtime · OpenCode/Codex harnesses | possibly orthogonal to the model fabric |
| **Store** | keep weights/caches reachable across the stack | `pmoves-archive` (3.6T) · JuiceFS (1.0P virtual) · HF Hub | archive established; JuiceFS mounted but empty |

## Measured inventory (2026-12-31, PMOVES-SPARK)

`note.md`: 213 github URLs → 207 unique `POWERFULMOVES` repos. Of those, **37 sit in the model
layer** by name alone — vLLM family 15, ollama 4, deepseek 13, platform 5 (`hf-mcp-server`,
`litellm`, `litellm-skills`, `MiniMax-CoDeZ`, `paperclip-adapter`). The fold-in plan covers 133
repos; the delta is 118 unclassified.

In-tree entanglement, `.py/.yml/.yaml/.md/.ts` under `pmoves/` excluding `.venv` — a proxy for how
much work already depends on a term, not a quality signal:

```
minimax 269 · clip 235 · e2b 155 · unsloth 43 · conch 41 · needle 29 · litellm 22 · agentjev 7 · deberta 5
```

`agentjev` is not hypothetical: `/media/powerfulmoves/pmoves-archive/models/agentjev` is 1.1 GB on
disk, and the archive's `ollama/` holds 212 GB.

## Exploration procedure — five questions per repo

1. **What does it own?** One sentence **quoted from its README**, never inferred from its name.
   (`Pmoves-vllm-router` could be a load balancer, a registry front-end, or a request rewriter;
   `guidellm` is guided decoding, not a router.)
2. **What does it need to run?** Process, port, state store, GPU, credentials. Anything needing a
   new datastore enters with a cost on a 94%-full node.
3. **What exactly does it overlap?** Name the TZ/LiteLLM/Ollama feature it duplicates —
   `[functions.*]` + variants, aliases, fallbacks, OTEL, per-provider auth.
4. **Integration cost in OUR forks** — the files that would change:
   `Pmoves-cipher/src/pmoves/{embedding,hirag-client,memory-routes}.ts`,
   `PMOVES-Agent-Zero/conf/model_providers.yaml`.
5. **What would we lose?** The honest reverse: what today's choice does that the candidate does not.

Order: **route → serve → embed → fine-tune**. Route first because `Pmoves-vllm-router` decides
whether the rest of the vLLM family is additive or substitutive. Fine-tune last: largest and least
blocking.

## Questions only the operator can answer — two of five were answered in-session

**ANSWERED (do not re-ask):**

3. **Decision models — they are task models, not routers.** `research/TF_MASTERPLAN_AND_PLAYLIST_MAP_2026-10-21.md`:
   *"Typesafe Jev is the recommended stage-2 detector. AgentJev-0.6B (ONNX, calibrated,
   129 ms/decision) is the fleet-local fallback"*, with the pipeline
   `composio enumerates → yt :8077 transcribes → AgentJev-0.6B classifies`. So `agentjev` is a
   0.6B ONNX **classifier** the fabric must serve — a *task* model in the Embed/execute layer, not
   a rival to the route layer. At 129 ms it is also cheap enough to act as a pre-router, which is a
   possible use, not its declared role. Weights: `models/agentjev` = 1.1 GB on the archive.
4. **CLIP/CONCH layout — per-model collections, joined at the packet layer.** See
   `references/embedding-modalities-and-roster.md` § 5: the live store has exactly two collections,
   the convention is one per model with named vectors inside, and audio already joins text through
   `clap_embedding` as a CGP field rather than through a shared vector space.
5. **Store canonicality — a new named volume**, per operator direction 2026-12-31, mirroring
   `hi-rag-gpu-hf-cache:/data/huggingface` rather than a host path, because the archive drive is a
   node fact and a named volume keeps compose portable. The operator's own boundary: HF MCP,
   Composio, Docker MCP and KVMs exist, but **stack-local servers and gateways are preferred**,
   mesh as reach not dependency — sovereign reproducibility applied to gateways.

**STILL OPEN:**

1. `Pmoves-vllm-router` vs TensorZero — in *front of* TZ, or replacing its routing?
2. MiniMax verifier vs TZ observability — verify at the provider edge or at the gateway, or both?

## What the puzzle does NOT block

The embedding size contract. A serve layer has a window and its consumer must respect it,
regardless of which router wins. That work proceeds independently — see
`references/pmoves-config-authority-chain.md` for the authority chain and
`scripts/probe-embed-context-limit.py` for measuring a backend's real ceiling.
