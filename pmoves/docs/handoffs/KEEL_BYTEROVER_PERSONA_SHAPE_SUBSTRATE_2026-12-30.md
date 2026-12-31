# ByteRover / Pmoves-cipher — Persona & Shape Substrate

**KNOWN_ROAD** `domain:handoff:KEEL_BYTEROVER_PERSONA_SHAPE_SUBSTRATE_2026-12-30` · **Date** 2026-12-30 · **Lane** KEEL
**Subject** `Pmoves-cipher/` submodule at `a63831e968bfb47661e90aadcc7d0fd6969b0502` ("fix(announce): routable announce host + 60s heartbeat (#37)", 2026-12-17), superproject `/home/powerfulmoves/agent-zero/PMOVES.AI`
**Author** Hermes subagent, read-only lane · **Status** reference-complete; several named capabilities resolve to *absent*

## 1. Purpose, status, what this authorises

The operator has settled that ByteRover/Cipher **is** the persona-and-shape substrate. This brief does not re-evaluate
that. It records mechanically — with citations, and with absences stated as absences — **whether the current code
delivers** each named capability, so later lanes build on fact rather than vocabulary.

| Operator's term | Verdict | Where the truth lives |
|---|---|---|
| grounded personas | **PARTIAL** — real but emergent, never a first-class object | `<bv-fact>` extraction → context-tree topic files |
| shape workers vs shape store | **PRESENT under other names** — stateless worker pool vs store + signals sidecar | `map/worker-pool.ts`, `map/context-tree-store.ts` |
| hyperdimensions / latent control knobs | **ABSENT as named**; a real low-dimensional control vector exists | `RuntimeSignals` + `memory-scoring.ts` |
| CHIT render | **ABSENT as named**; three genuine render surfaces exist | `render/{writer,reader}`, `context-tree/index-generator.ts` |
| Neo4j mind map | **PARTIAL** — category-cooccurrence graph over 200-char previews | `src/pmoves/graph.ts` |
| multi-embedding / multimodal / multi-dimensional | **PARTIAL** — one dense model live + sparse BM25; multimodal is chat-only | `pmoves/embedding.ts`, `tensorzero.toml` |

**Authorises:** citing the mechanisms below as existing behaviour; using the citations as an index instead of
re-grepping; treating the named absences (hyperdimensions, latent knobs, CHIT, multimodal embedding) as **new work**,
not rediscovery.

**Does NOT authorise:** any write to the live Cipher API (the lane's bootstrap bearer writes into a shared `bootstrap`
corpus — §3.4); any claim that a persona object, shape worker, latent knob or CHIT renderer exists as a named or
schema'd entity (none does); any statement about *stored data* inside the running Qdrant or Neo4j (nothing here was
read out of either — all data claims are claims about code that would write it); or re-litigating the substrate decision.

## 2. Evidence grades

| Grade | Meaning |
|---|---|
| **MEASURED** | Produced by a command run 2026-12-30 against this tree; command shown. |
| **READ** | Read from a file at the stated `path:line`. Not executed. |
| **UNVERIFIED** | Externally sourced or inferred from a comment; not confirmed by code or command. |

**2.1 Containers** — `docker ps --format '{{.Names}}\t{{.Status}}\t{{.Ports}}'` (**MEASURED**): `pmoves-cipher-api-1`
Up 25h (healthy) `127.0.0.1:8105->8105`; `pmoves-neo4j` Up 25h (healthy) `7473-7474,7687`; `pmoves-qdrant-1` Up 25h
(healthy) `127.0.0.1:6333`; `pmoves-hi-rag-gateway-v2-1` Up 25h (healthy) `127.0.0.1:8086`;
`pmoves-hi-rag-gateway-v2-gpu-1` Up 25h (healthy) `127.0.0.1:8087->8086`; `pmoves-tensorzero-gateway-1` Up 23h
(healthy) `127.0.0.1:3030->3000`. The `/health` 200 and `/mcp/sse` 200 on `:8105` are **MEASURED (operator-supplied,
not re-derived)** — the API was not queried on this lane.

**2.2 Term census** — `grep -rIn --exclude-dir=node_modules src/`, case-insensitive (**MEASURED**):

| Term | Hits | Reading |
|---|---|---|
| `hyperdim` / `latent` / `mindmap` / `mind map` / `cypher` | **0 each** | absent; Cypher exists only as inline template strings in `graph.ts` |
| `chit` | 86 | **all** are "ar**chit**ecture". Zero real hits. |
| `knob` | 1 | prose, `server/templates/skill/curate.md:131` (Codex `sandbox_mode`) |
| `dimension` | 8 | all unrelated: terminal size (`tui/hooks/use-terminal-breakpoint.ts:25`), task filter dims (`server/infra/process/task-router.ts:207`), transport filter dims (`server/core/domain/transport/schemas.ts:826`) |
| `persona` | 44 | 16 in `server/templates/skill/onboarding.md`; remainder are fact-category values and prompt prose. **Zero** as an entity in any `core/domain/`. |
| `neo4j` | 20 | all in `src/pmoves/` (the shim); none in upstream ByteRover modules |
| `multimodal` | 24 | all multimodal **chat** (LLM formatters, base64 file reads); none embedding |
| `embedding` | 79 | concentrated in `src/pmoves/{embedding,memory-routes,mcp-sse}.ts` |

## 3. The persona model — created and persisted, mechanically

**3.1 There is no persona entity.** **READ**: `grep -rn 'persona' src/*/core/domain/` returns nothing. No `Persona`
type, table, store or schema. The word has exactly three functional roles: (a) prose in a skill template that instructs
an agent to learn one (`server/templates/skill/onboarding.md:3`, `:29`, `:162`, `:280`); (b) a **category value**
`'personal'` (`agent/infra/sandbox/curation-helpers.ts:23`); (c) a swarm routing regex `PERSONAL_SIGNALS`
(`agent/infra/swarm/swarm-router.ts:6`, `:17`).

**3.2 The actual five-stage mechanism**

| # | Stage | Mechanism | Citation |
|---|---|---|---|
| 1 | Elicitation | Template tells the agent to interview, then run `brv curate "<identity + pain>"` | `onboarding.md:86`, `:89` |
| 2 | Extraction | During curation the model MUST emit each fact as `<bv-fact subject=… category=… value=…>` | `agent/resources/prompts/system-prompt.yml:400`, `:416`, `:424` |
| 3 | Validation | `category` is a closed enum `personal\|project\|preference\|convention\|team\|environment\|other`; `subject`/`value` free-form | `render/elements/bv-fact/schema.ts:14-26`; registry `render/elements/registry.ts:114-125` |
| 4 | Persistence | Written as an HTML topic file under `.brv/context-tree/`; persona facts are directed to a `facts/` domain (`facts/personal`) | `render/writer/html-writer.ts:15-33`; `system-prompt.yml:427`; `.brv` root `server/constants.ts:1` |
| 5 | Grounding | `brv query` injects up to 5 docs scoring > 0.7 into the prompt; `brv search` is pure BM25 | `executor/query-executor.ts:43-47`; `executor/search-executor.ts:1-18` |

A "grounded persona" today is therefore **a set of `<bv-fact category="personal">` rows inside one or more HTML topic
files, ranked at query time by a BM25+signals blend and injected as prompt text.** A document convention, not a schema.
Nothing enforces that it exists, is complete, is unique, or is current.

**3.3 The MCP surface has no persona concept at all.** **READ** — nine categories, none identity-shaped: `code_pattern,
decision, context, submodule, architecture, reasoning, agent_plan, agent_checkpoint, agent_completion`
(`src/pmoves/mcp-sse.ts:469-479`). The closest durable artefacts are reasoning traces (`pmoves_cipher_store_reasoning`,
`mcp-sse.ts:768-779`) and session checkpoints (`pmoves_cipher_session_save`, `:814-826`, recalled `:829-858`). Both are
*per-session* durability, not *per-agent* identity: an agent that only ever calls MCP never accumulates a persona.

**3.4 Why this lane must not write — the bootstrap corpus.** **READ**, `src/pmoves/auth.ts:106-110`: when the legacy
`CIPHER_API_TOKEN` is presented, `// No Supabase lookup — the token maps to agentId "bootstrap"` and returns
`{agentId: 'bootstrap', scopes: […all six…]}`. Every record written with that bearer carries `metadata.agentId =
'bootstrap'`, indistinguishable from any other operator's. Per-agent tokens resolve via PostgREST (`auth.ts:136`) and
are the only safe write path. The restriction is mechanical, not arbitrary.

**3.5 Deduplication is the only guard against persona drift by accretion.** **READ**, `memory-deduplicator.ts:4-30`: a
three-way LLM decision per draft — `CREATE` / `MERGE(targetId, mergedContent)` / `SKIP`. LLM-judgement, not
deterministic; not applied on the MCP store path.

## 4. Shape workers vs shape store

No split named "shape" exists (**MEASURED**: `grep -rn 'shape'` → only TypeScript "data shape" comments and
`hirag-client.ts:79` "an unknown shape"). The functional split the operator describes does exist, under other nouns.

| Role | Implementation | Nature | Citation |
|---|---|---|---|
| **Workers** (transient) | `runMapWorkerPool` | N parallel async workers, shared index counter; single-process by design; explicitly replaces a prior file-backed multi-process design | `map/worker-pool.ts:42-54`, `:55-119` |
| | `runLlmMapMemory` | stateless per-item LLM calls, 8-way default, in-memory items | `map/llm-map-memory.ts:1-12`, `:30-36` |
| | `AgenticMapService` | sub-agent sessions; `HARD_MAX_DEPTH = 3`, `DEFAULT_CONCURRENCY = 4`, nesting registry | `map/agentic-map-service.ts:25-37` |
| **Store** (durable) | `ContextTreeStore` | bounded in-memory buffer, `tauHard` eviction, one-shot compaction after the pool drains | `map/context-tree-store.ts:1-19`, `:38-52` |
| | `.brv/context-tree/<domain>/<topic>.html` | the real durable substrate | `server/constants.ts:28`; `render/writer/html-writer.ts:15-33` |
| | runtime-signals sidecar | per-path ranking state, `IKeyStorage` keys `["signals", ...pathSegments]` | `runtime-signals-schema.ts:1-9`; `AGENTS.md:111` |

**Reading:** the split is *compute vs persist*, and the store is two-layered (hot buffer → cold HTML + sidecar). If
"shape workers / shape store" are wanted as first-class nouns, the work is **extraction and renaming**, not invention:
`runMapWorkerPool` already is the worker contract (`processItem`, `onProgress`, `abortSignal`) and `ContextTreeStore`
already is the store contract (`store()` hot / `compact()` cold).

## 5. Hyperdimensions / latent control knobs

**5.1 Absent as named.** `hyperdim` = 0, `latent` = 0, `knob` = 1 unrelated prose hit (§2.2). No hyperdimensional
projection, latent space, learned control direction, manifold, VAE or steering vector. Nothing here should be described
as hyperdimensional.

**5.2 Nearest real mechanism: a 5-field control state plus a fixed scoring law.** This is genuinely a control surface
and is what any "latent knob" work must extend rather than replace.

`RuntimeSignals`, one instance per context-tree path (**READ**, `runtime-signals-schema.ts:29-35`): `importance` ∈
[0,100] default 50 · `maturity` ∈ {draft, validated, core} default draft · `recency` ∈ [0,1] default 1 · `accessCount`
≥ 0 · `updateCount` ≥ 0. Control law (**READ**, `server/core/domain/knowledge/memory-scoring.ts:19-57`):
`score = (W_RELEVANCE·bm25 + W_IMPORTANCE·importance/100 + W_RECENCY·recency) · TIER_BOOST[maturity]`.

| Constant | Value | Line | Constant | Value | Line |
|---|---|---|---|---|---|
| `W_RELEVANCE` | 0.60 | `:32` | `DECAY_RECENCY_FACTOR` | 30 d | `:20` |
| `W_IMPORTANCE` | 0.20 | `:35` | `DECAY_IMPORTANCE_FACTOR` | 0.995/d | `:23` |
| `W_RECENCY` | 0.20 | `:38` | `ACCESS_IMPORTANCE_BONUS` | +3/hit | `:26` |
| `TIER_BOOST.core` | 1.15 | `:54` | `UPDATE_IMPORTANCE_BONUS` | +5/update | `:29` |
| `TIER_BOOST.validated` | 1.00 | `:56` | `PROMOTE_TO_VALIDATED` | 65 | `:41` |
| `TIER_BOOST.draft` | 0.85 | `:55` | `PROMOTE_TO_CORE` | 85 | `:44` |
| `DEMOTE_FROM_CORE` | 60 | `:47` | `DEMOTE_FROM_VALIDATED` | 35 | `:50` |

Decay and promotion are pure functions (`:91-104`, `:119-135`); promotion uses a hysteresis gap (in at 85, out at 60 for
`core`) to prevent flapping. **Honest characterisation:** a **5-dimensional hand-tuned control state with a fixed weight
vector** — *not* a latent space. The knobs are 3 weights, 2 decay constants, 2 bonus constants, 4 thresholds and 3
multipliers; all compile-time constants with no settings key or env override (**READ**: the only `brv settings` keys are
`agentPool.*`, `llm.*`, `taskHistory.*`, `update.*` — `AGENTS.md:133`).

**5.3 The one genuinely high-dimensional object is not a control surface.** The 2560-d Qdrant vector is
high-dimensional, but nothing writes an interpretable latent direction into it and nothing reads one back. The substrate
has **one high-dimensional space for similarity and one 5-dimensional space for control, unconnected.**

## 6. CHIT render

**6.1 Absent as named.** `chit` has zero real occurrences (§2.2 — all 86 are "ar**chit**ecture"). No CHIT transcript, no
per-turn content hash, no CHIT envelope, no CHIT renderer.

**6.2 Three genuine render surfaces exist.**

| Surface | Direction | What it does | Citation |
|---|---|---|---|
| Authoring render | text → HTML | Validates the model's `<bv-*>` output against a closed registry, strips code fences (~70% of the time on Sonnet 4.5 per the comment), requires exactly one `<bv-topic>` root with `path`, writes atomically | `render/writer/html-writer.ts:15-33` |
| Read render | HTML → LLM text | Flattens `<bv-topic>` attributes and children into markdown for the model | `render/reader/html-renderer.ts:30-42` |
| Index render | tree → `index.html` | Deterministic, no-LLM walk; groups topics by domain; emits a `<bv-index>` navigation document at the tree root; byte-stable except the generated timestamp | `context-tree/index-generator.ts:1-19` |

The element vocabulary is closed and data-driven — 20 `<bv-*>` elements, one `{schema,validator}` pair each, walked
generically by writer, reader, indexer and prompt-template generator (**READ**, `render/elements/registry.ts:24-45`):
`bv-topic, bv-task, bv-structure, bv-rule, bv-reason, bv-pattern, bv-highlights, bv-flow, bv-fix, bv-files, bv-fact,
bv-examples, bv-diagram, bv-dependencies, bv-decision, bv-changes, bv-bug, bv-author, bv-timestamp`. The registry
doc-comment explicitly forbids `switch (elementName)` in the render layer (`:33-35`). `bv-diagram` is an element *schema*
for a diagram section, not a plotter (`render/elements/bv-diagram/schema.ts`) — no canvas, SVG or image output exists
anywhere in the render layer.

**Reading:** if "CHIT render" means "deterministically render a context artefact to a human-viewable surface", the index
generator is the nearest exemplar — pure function of tree state, byte-stable output. If it means anything else, it is
unbuilt.

## 7. Neo4j mind map

**7.1 Location.** Entirely in the PMOVES shim, **not** upstream ByteRover: `src/pmoves/graph.ts` (223 lines) plus call
sites in `src/pmoves/mcp-sse.ts`. **MEASURED**: all 20 `neo4j` hits are in `src/pmoves/`. Upstream ByteRover's "map" is
the context tree (§4) — a filesystem hierarchy, not a graph database.

**7.2 Schema** (**READ**, `graph.ts:161-183`, `:189-190`):

```cypher
CREATE CONSTRAINT memory_id_unique IF NOT EXISTS FOR (m:Memory) REQUIRE m.id IS UNIQUE
CREATE INDEX memory_agent_category IF NOT EXISTS FOR (m:Memory) ON (m.agentId, m.category)
MERGE (m:Memory {id:$id}) SET m.agentId, m.category, m.tags, m.contentPreview, m.ts
```

`:Memory` is the only label. Properties: `id` (nanoid, unique), `agentId` (tenant scope, indexed with `category`),
`category` (one of the nine MCP categories), `tags`, `contentPreview` (**truncated to 200 chars at the write site**,
`mcp-sse.ts:727`), `ts` (ISO). Exactly **one** edge type exists:

| Edge | Properties | Creation rule | Citation |
|---|---|---|---|
| `:SAME_CATEGORY` | `{inferred: true, ts: datetime()}` | same `agentId` AND same `category` AND not already adjacent; `LIMIT 50` candidates per store | `graph.ts:137-147` |

No `:PARENT_OF`, `:MENTIONS`, `:FOLLOWS`, no domain hierarchy. Topic-to-topic `related=` exists only as an HTML
attribute in the context tree (`dream/tool-mode/link-candidates.ts:13-16` parses it); nothing mirrors it into Neo4j.

**7.3 Traversal** (**READ**, `graph.ts:96-104`): undirected `-[*1..$depth]-`, depth clamped to 3 at both the call site
(`mcp-sse.ts:899`) and inside the query (`:97`), agent-scoped on **both** endpoints, `ORDER BY depth LIMIT 20`.

**7.4 What it actually is.** An **agent-scoped category-cooccurrence graph over 200-character previews**, populated only
when a memory of the same category is stored. It answers one question — *"what else did this agent file under this
category?"* A defensible first graph layer and a useful recall expander; not a connected model of a persona or a
project. No visualisation exists in `src/webui/` or `src/tui/` (**MEASURED**: no graph, cytoscape, d3 or force-directed
reference in either tree).

**7.5 Three integrity defects in the graph layer**

| # | Defect | Evidence |
|---|---|---|
| **M4** | **Orphan nodes on delete.** REST `DELETE /api/memory/:id` removes the blob and the Qdrant vector but never the Neo4j node. `Neo4jGraphClient.deleteMemory` exists (`graph.ts:62-72`) with **no caller anywhere in `src/`**. | `memory-routes.ts:194-196`; **MEASURED** `grep -rn 'deleteMemory(' src/` → definition plus an unrelated private method at `memory-manager.ts:556` |
| **M6** | **Env-var name mismatch.** Compose sets `NEO4J_URI`; the client reads `NEO4J_URL`. Works only because the fallback default `bolt://neo4j:7687` resolves on the compose network; a mesh-donor deployment would silently go dark. | `docker-compose.yml:4265` vs `graph.ts:44` (**MEASURED**, both greps) |
| **M7** | **Three of four write paths never touch the graph.** Only `pmoves_cipher_store` writes a node. REST `POST /api/memory`, `store_reasoning` and `session_save` do not — so reasoning traces and session checkpoints, the richest persona material, are invisible to `graph_expand`. | `mcp-sse.ts:725-729`; `memory-routes.ts:52-63`; `mcp-sse.ts:769-779`, `:815-826` |

## 8. Embedding surface

**8.1 One model, two vector fields.** **READ** + **MEASURED** (`docker-compose.yml:4271-4273`):
`QDRANT_COLLECTION=pmoves_cipher_memory`, `EMBEDDING_MODEL=tensorzero::embedding_model_name::qwen3_embedding_4b_local`,
`EMBEDDING_DIM=2560`. The collection carries a named dense vector `dense` (`size=2560`, `Cosine`) and a named sparse
vector `bm25` (`modifier=idf`, tokenised server-side by Qdrant as `qdrant/bm25`) — shape at `embedding.ts:116-126`,
mirrored in `pmoves/scripts/provision_qdrant_cipher_memory.py:33-45`. Retrieval is dense-prefetch + BM25-prefetch fused
by Reciprocal Rank Fusion (`{fusion:'rrf'}`, `limit*3` per arm — `embedding.ts:154-177`). Fallback chain: TensorZero
`/openai/v1/embeddings` → direct Ollama `/api/embed` → fail-open lexical listing over blob storage
(`embedding.ts:90-94`, `:235-283`; `memory-routes.ts:121-126`).

**8.2 The models in TensorZero.** **MEASURED**: `pmoves/tensorzero/config/tensorzero.toml` declares **22**
`[embedding_models.*]` blocks. The locally-hosted Ollama set is **five**, not four — the operator's four plus
`archon_nomic_embed_local`:

| TensorZero key | Ollama model | Dim | Dim source |
|---|---|---|---|
| `qwen3_embedding_4b_local` | `qwen3-embedding:4b-pmoves` | **2560** | `compose:4273`, `embedding.ts:17` (**MEASURED**) |
| `qwen3_embedding_8b_local` | `qwen3-embedding:8b` | **4096** | comment `tensorzero.toml:894` (**READ**) |
| `bge_m3_local` | `bge-m3` | **1024** | comment `tensorzero.toml:906` "BGE-M3 (568M, 1024d dense + sparse + ColBERT)" (**READ**) |
| `gemma_embed_local` | `embeddinggemma:300m` | 768 | **UNVERIFIED** — no dimension stated in-repo |
| `archon_nomic_embed_local` | `nomic-embed-text` | 768 | **UNVERIFIED** — no dimension stated in-repo |

The other 17 blocks are remote providers (Together, OpenAI, OpenRouter, Venice). All five locals share one provider
block (`ollama_local_embedding`, `api_base=http://host.docker.internal:11434/v1`). The 4B entry carries a load-bearing
warning not to drop the `-pmoves` tag (**READ**, `tensorzero.toml:880-891`): the bare tag let Ollama compute 3.4 GiB
available from a device reporting N/A, offloaded 16/37 layers and pinned 810–840% CPU; `-pmoves` carries `num_gpu 999`,
loads fully, and measured 840% → 90% CPU.

**8.3 Multi-embedding is not implemented on the Cipher side.** Cipher uses **exactly one** dense model at a time and
stores **exactly one** dense vector per point (`embedding.ts:213-220`: `vector: {bm25: …, dense: …}`). No second dense
field, no per-model multi-vector, no late-interaction storage — even though BGE-M3 *produces* ColBERT vectors and the
toml advertises them (`:905`). "Multi-embedding" is a property of the **model fleet**, not of the **Cipher schema**.

**Dimensionality hazard.** `ensureCollection()` returns `true` as soon as the collection exists (`embedding.ts:106-109`)
with **no** dimension check. Changing `EMBEDDING_MODEL`/`EMBEDDING_DIM` on a live collection therefore does not error at
startup — stores silently fail with a Qdrant 400 logged to stderr (`:226-229`) while retrieval keeps serving old-model
neighbours. The provisioning script is the intended guard: it compares live schema to
`{dense:{size:EMBEDDING_DIM}, bm25:{idf}}` and **exits 2** on mismatch, leaving data intact
(`provision_qdrant_cipher_memory.py:88-93`, `:165-178`). Nothing runs it automatically.

**8.4 Multimodal: chat yes, embedding no.** **MEASURED**: all 24 `multimodal` hits are on the **chat** path — provider
formatters (`llm/formatters/{openrouter,claude,gemini}-formatter.ts`), capability flags (`core/domain/llm/types.ts:30`,
`:54-55`), and base64 file reads for vision (`tools/implementations/read-file-tool.ts:34`, `:51`;
`resources/tools/read_file.txt:15`). **Embedding is text-only:** `EmbeddingSidecar.embed(text: string)` accepts a string
and nothing else (`embedding.ts:90`), and every call site passes text (`memory-routes.ts:58`; `mcp-sse.ts:721`, `:775`,
`:823`). Attachments *are* persisted — `memory-manager.ts:150-190` stores blobs and records `{blobKey, type, size,
name}` in `metadata.attachments` — but **no attachment is ever embedded or indexed**. An image is reachable only through
its record's text, never by its pixels.

**Multi-dimensional**, if it means several distinct embedding spaces coexisting: partially real, but across services
rather than within Cipher — `pmoves_cipher_memory` 2560d (Cipher, `compose:4271-4273`), `pmoves_chunks_qwen3` 2560d
(Hi-RAG/extract-worker, `provision_qdrant_pmoves_chunks_qwen3.py:40`; `compose:1881`), `pmoves_hybrid` referenced at
`tensorzero.toml:907` but schema not read here (**UNVERIFIED**). Cipher reaches Hi-RAG by HTTP, not by shared collection
(`hirag-client.ts:62-91`). Two defects: `hirag-client.ts:82` **hard-codes** `collection:'pmoves_chunks_qwen3'` on every
row regardless of what Hi-RAG returned; and `pmoves_cipher_hybrid_search` fuses the two sources by a raw score sort
(`mcp-sse.ts:882-885`) rather than RRF, comparing a Qdrant-RRF score against a Hi-RAG rerank score on incomparable scales.

## 9. Reconciled against the 4-tier memory architecture doc

`pmoves/docs/AGENTS/HERMES_CIPHER_LOCAL_ARCHITECTURE.md` (124 lines, status **PLANNED**, last updated 2026-07-12).

**9.1 Where it is right.** L1 = local Cipher + Neo4j, L3 = Hi-RAG + Qdrant, kept separate as graph-vs-similarity
(`:25-27`, `:115`) — **agrees**: `graph.ts` and `embedding.ts` are independent and Hi-RAG is a separate HTTP service
(`hirag-client.ts:4-7`). `pmoves_cipher_store` → Cipher → Neo4j (`:31`) agrees, subject to M7. The reasoning tools as
the L1 reasoning surface (`:107-108`) agrees (`mcp-sse.ts:768-812`). NATS-not-direct-API (`:114`) agrees in the **emit**
direction only (`nats-emitter.ts:1-13`).

**9.2 Mismatches**

| # | Doc says | Code says | Severity |
|---|---|---|---|
| **M1** | Heading "Three-Tier Memory Architecture" (`:18`) above a **four**-level table L0–L3 (`:22-27`) | the table is right, the heading is wrong | cosmetic, but it titles the section everyone cites |
| **M2** | "Cipher source: `Pmoves-cipher/src/app/api/server.ts`" (`:121`) | path **does not exist** (**MEASURED** `ls src/app` → *No such file or directory*). Entry point is `src/pmoves/rest-server.ts`. | stale pointer; costs a reader their first ten minutes |
| **M3** | "`pmoves_cipher_search` → Cipher → **Neo4j + embedding search**" (`:32`) | search never reads Neo4j — vector + BM25 only (`mcp-sse.ts:735-766`). The graph is reached solely through `graph_expand`. | material: implies graph-boosted recall that does not exist |
| **M4** | "Ollama embeddings … `nomic-embed-text`" (`:74`, `:116`) | code and compose default to `qwen3-embedding:4b` @ 2560 (`embedding.ts:33`, `compose:4273`); nomic is only the `archon_nomic_embed_local` entry | material: wrong model and wrong dim (768 vs 2560) in the onboarding instructions |
| **M5** | "Each agent creates its own mind map — **Neo4j graph per node**" (`:113`) | one shared Neo4j; agents separated **logically** by an `agentId` property filter on both endpoints (`graph.ts:80`, `:98`), not physically | medium: the isolation is a WHERE clause, not a boundary — a `*` wildcard or omitted `agentId` would cross it |
| **M6** | L1 → L2 fallback on Cipher failure (`:35`, `:106`) | **no fallback code in the submodule**: no Tailscale address, no fleet endpoint, no retry-elsewhere path | material: the resilience claim is unimplemented |
| **M7** | "Z890 Cipher **subscribes**" to `hermes.cron.executed.v1` (`:34`) | no subscriber in this repo; the only confirmed live subscriber is `services.announce.v1` (`src/pmoves/README.md:98`) | material: fleet sync is one-way, and only for announce |
| **M8** | L0 = Hermes `state.db` (SQLite) (`:24`) | outside this repo — ByteRover's own storage is file-blob + key storage, no SQLite (`AGENTS.md:153`) | correct, but state the boundary: **ByteRover cannot see L0** |

**9.3 Declared-vs-actual inside ByteRover's own `AGENTS.md`.** That file is the contract future agents read first, and
two of its architecture claims do not hold: `AGENTS.md:110` places dream operations in
`server/infra/dream/operations/` (synthesize, consolidate, prune) but **no `operations/` directory exists**
(**MEASURED**) — the actual location is `server/infra/dream/tool-mode/`, with `dream-session.ts` orchestrating four
candidate generators `link`, `merge`, `prune`, `synthesize` (`:33`, `:35`). And `AGENTS.md:65` lists dream as an
executor module, but it is a **candidate scanner**: `scanDreamCandidates` returns a bundle, the **agent** decides per
candidate, then calls `finalizeDreamSession`; the session id is opaque and explicitly not persisted in v1
(`dream-session.ts:1-12`).

## 10. Gaps and open questions

1. **Persona as a first-class object.** Today a persona is an emergent set of `<bv-fact category="personal">` rows. Do you want a real `Persona` record (subject→value map, versioned, agent-scoped), or is "facts in a topic file" the intended forever-shape? This decides whether §3 work is *extraction tuning* or *schema introduction*.
2. **Persona on the MCP surface.** Eight of nine MCP categories are project-shaped; none is identity-shaped. Should `pmoves_cipher_store` gain a `persona` category, or does persona stay curate-only? MCP is what PMOVES agents actually call, and §3.3 shows they accumulate no persona there.
3. **Graph write coverage (M7).** Add graph writes to `store_reasoning` and `session_save`, or accept the graph as a project-memory-only layer?
4. **Graph delete (M4).** `deleteMemory` has no caller — wire it into REST DELETE, or accept orphans?
5. **`NEO4J_URI` vs `NEO4J_URL` (M6).** Fix the compose key or the code read? Today the graph works only because the default resolves on the compose network.
6. **Control-knob exposure.** The §5.2 law is compile-time only. Promote `importance`/`maturity`/weights into `brv settings` so a lane can retune persona recall without a rebuild? This is the honest first step toward "latent control knobs".
7. **Multi-embedding for real.** ColBERT vectors and the 4096-d 8B model are provisioned but unstored. One collection per model (re-embed and switch), or a genuinely multi-vector point (`dense_qwen4b` + `dense_qwen8b` + `colbert`)? The latter needs a provisioning-script and `storeVector` change; the former needs a migration and a re-embed budget.
8. **Dimension guard.** Should `ensureCollection()` fail loudly on a live-dimension mismatch instead of short-circuiting (`embedding.ts:106-109`)? As written, a model swap fails into stderr and presents as "search got worse".
9. **Multimodal embedding.** Attachments are stored but never embedded (§8.4). In scope for the persona substrate, or explicitly out?
10. **CHIT definition.** "CHIT render" has no code referent. Does it mean (a) a deterministic render of conversation state — in which case `index-generator.ts` is the pattern to extend — or (b) something outside this repo? The answer decides whether the work belongs here at all.
11. **Fleet fallback (M6).** Is L1→L2 failover still intended? There is no code for it. If it moved to a gateway/sidecar, say where, and this brief should be updated rather than the doc.
12. **Fusion correctness in `hybrid_search`.** Raw sort across Qdrant-RRF and Hi-RAG-rerank scores (`mcp-sse.ts:882-885`) is not principled fusion. Adopt RRF/normalisation, or accept and document it?

## 11. How to use this brief as a Known Road anchor

`KNOWN_ROAD=domain:handoff:KEEL_BYTEROVER_PERSONA_SHAPE_SUBSTRATE_2026-12-30`

Use it as the provability anchor for any lane touching persona persistence, context-tree shape, runtime signals, the
Neo4j graph layer, or Cipher's embedding surface. It is self-contained: every positive claim carries a `path:line`, and
every absence is stated as an absence rather than implied.

**Anchor procedure.** (1) Check the submodule SHA against the header (`a63831e`); if it moved, re-run the §2.2 census and
diff before trusting any citation — line numbers drift. (2) For any claim you intend to build on, open the cited line;
`READ` means "read on 2026-12-30", not "still true". (3) For any container fact, re-run `docker ps --format …`; §2.1
uptimes are a snapshot.

**A downstream lane may assert without re-deriving:** persona has no schema, it is `<bv-fact category="personal">` in the
context tree · there is no worker/store split named "shape", the functional equivalent is `runMapWorkerPool` /
`ContextTreeStore` + `.brv/context-tree/` · there is no hyperdimensional or latent mechanism, the control surface is the
5-field `RuntimeSignals` vector plus the constants in §5.2 · there is no CHIT renderer, there are three HTML round-trip
surfaces (§6.2) · the Neo4j "mind map" is `:Memory` nodes joined only by `:SAME_CATEGORY` over 200-char previews, written
from one of four write paths, with no delete path · embedding is single-model 2560-d dense plus BM25 sparse, RRF-fused,
text-only, fail-open, with no dimension guard.

**It may NOT assert:** anything about the *contents* of the live Neo4j or Qdrant instances (not read) · anything about
Hi-RAG's internal schema beyond the collection name and port · that any of the above is stable across a submodule bump.

**Provenance.** Evidence gathered read-only on 2026-12-30. No file in `Pmoves-cipher/` or `pmoves/` was modified; the only
write was this document. The live Cipher API was **not** queried (lane constraint, mechanism at §3.4). No
`docker`/`systemctl`/`compose` mutation was issued — the sole container command was a read-only `docker ps`.

---

## 12. CORRECTION — measured 2026-12-30 after first publication

**Read this before §3, §4, §6 or §8.** Those sections were reached by reading
`Pmoves-cipher/` alone. The operator pointed at layers outside that submodule, and three
of the verdicts above are wrong in a way that would mislead a future lane. This section
supersedes them. Evidence grade: **READ** (file:line given for every claim).

### 12.1 Grounded personas are a Supabase schema, not an emergent behaviour

§3 says "PARTIAL — no `Persona` entity anywhere". That is true of `Pmoves-cipher/core/domain/`
and **irrelevant**, because personas are persisted in Supabase, not in ByteRover:

```
pmoves/supabase/migrations/20250101000000_grounded_personas_kb.sql:96
  CREATE TABLE IF NOT EXISTS pmoves_core.personas (
    persona_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name          text NOT NULL,
    version       text NOT NULL DEFAULT '1.0',
    description   text,
    runtime       jsonb NOT NULL DEFAULT '{}'::jsonb,
    default_packs text[] NOT NULL DEFAULT '{}',
    boosts        jsonb NOT NULL DEFAULT '{}'::jsonb,
    filters       jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at    timestamptz NOT NULL DEFAULT now()
  );
  uq_persona_name_version ON (name, version)

:109
  CREATE TABLE IF NOT EXISTS pmoves_core.persona_eval_gates (
    persona_id uuid REFERENCES pmoves_core.personas ON DELETE CASCADE,
    dataset_id text NOT NULL,
    metric     text NOT NULL,
    threshold  real NOT NULL,
    last_run   timestamptz,
    pass       boolean,
    PRIMARY KEY (persona_id, dataset_id, metric)
  );
```

A persona is therefore: runtime config + named decoder packs + retrieval boosts + retrieval
filters, versioned under a unique (name, version) key, and **gated by per-dataset/per-metric
thresholds**. That gate table is the mechanism the word "grounded" was pointing at — a persona
is grounded because it must clear measured thresholds on named datasets, not because it is a
tall stack of retrieved text.

The supporting migration series shows this is a maintained surface, not a stub:

```
20250101500000_persona_columns_compat.sql        column compatibility
20250103000000_persona_enhancements.sql          pmoves_core.persona_enhancements
20250105000000_seed_standard_personas.sql        standard persona seeds
20250107000000_grounded_personas_seed.sql        grounded persona seeds
20250115_persona_agent_creation.sql              persona -> agent creation (:23, :226)
20250110000000_voice_messages.sql                voice_personas (:85)
20260301002000_persona_model_resolution.sql      persona -> model resolution
20260218_model_spotlight.sql
```

**Superseded verdict:** §3 "grounded personas PARTIAL / emergent". Correct verdict:
**first-class, versioned, eval-gated Supabase schema**, with seeds and model resolution.
ByteRover's `bv-fact` rows are a *different* store — working memory, not the persona.

### 12.2 ShapeStore is implemented, and it is in the geometry bus

§4 says the shape worker/store split is "present under other names" in ByteRover
(`runMapWorkerPool` / `ContextTreeStore`). The named thing also exists in its own right:

```
pmoves/docs/PMOVESCHIT/02_GEOMETRY_BUS.md:73-79
  Step 4  ShapeStore caches the CGP
          shape_store.on_geometry_event() indexes all constellations and their points
          in memory for fast lookup
  Step 5  The CGP is persisted
          written to data/{shape_id}.json on disk, optionally synced to Supabase
```

So `ShapeStore` is a real component with a real entry point, not a renaming of ByteRover's
store. **Superseded verdict:** §4 — the split exists both places, and the geometry-bus
`ShapeStore` is the one the term refers to.

### 12.3 "CHIT render" exists — as shape visualisation and decode

§6 says CHIT render is ABSENT (all 86 `chit` hits being "ar**chit**ecture"). In ByteRover that
holds. In the geometry bus the render and decode surfaces are explicit:

```
02_GEOMETRY_BUS.md:81-88   Step 6  The CGP is queryable
  /geometry/decode/text              decode text from the shape
  /viz/shape/{shape_id}.svg          visualise constellations
  /shape/point/{pid}/jump            jump to source media
  /geometry/calibration/report       calibration report
```

**Superseded verdict:** §6 "CHIT render ABSENT". Correct verdict: **present as shape SVG
visualisation plus text decode plus point-to-media jump**, served by the geometry-bus service.

### 12.4 Multimodality is CGP-mediated, not `embed()`-mediated

§8 says "Multimodal is chat-only: `embed()` takes a string, so stored attachments are never
embedded." That describes one function in one submodule and misses the actual path. CHIT/CGP
is an **arbitrary encoder**: it carries a spectrum, an anchor projection, per-point confidences
and a `units_mode`/`backend` metadata block, so a packet can describe audio, video frames, text
or any other modality, and it is used to **sign, encode, decode and redact**. Multimodality
therefore enters the system as *packets on the geometry bus*, not as vectors through one
`embed()` call.

The services that feed it are already running on this node (measured, `docker ps`):

```
pmoves-ffmpeg-whisper-1        audio/video -> transcript
pmoves-transcribe-backend-1    transcription service
pmoves-transcribe-frontend-1   transcription UI
pmoves-jellyfin                media library (backfill source)
pmoves-botz-gateway-1          BoTZ gateway
pmoves-botz-mcp-bridge
pmoves-tokenism-simulator-1    ToKenism multi / attribution
pmoves-tokenism-ui-1
pmoves-hi-rag-gateway-v2-1     Hi-RAG, CPU lane
pmoves-hi-rag-gateway-v2-gpu-1 Hi-RAG, GPU lane   (two, as stated)
pmoves-n8n / -runners / -db    n8n (contracts, health wger flows)
pmoves-wger / -nginx / -db-1   health wger
pmoves-nats-1 · pmoves-nats-event-bus · nats-echo-req/res · a2ui-nats-bridge
```

**Superseded verdict:** §8 "multimodal absent / chat-only". Correct verdict: **multimodal is
carried as CGP, produced by ffmpeg-whisper / transcribe / jellyfin backfill / glance / gaze /
BoTZ / ToKenism, and routed over NATS.** One dense text embedding model plus BM25 remains a
correct description of *the text-retrieval lane only*.

### 12.5 NATS is the carrier, so node -> hub -> leaf is a priority lane

Geometry-bus subjects (02_GEOMETRY_BUS.md:91-104), all routed over NATS:

```
tokenism.cgp.ready.v1          -> Hi-RAG, Discord, ShapeStore
tokenism.cgp.weekly.v1         -> Discord, Hi-RAG          (weekly ToKenism export)
tokenism.attribution.recorded.v1 -> Discord, analytics
tokenism.geometry.event.v1     -> Hi-RAG                   (voice/modality attribution)
tokenism.swarm.population.v1   -> analytics, Discord       (EVO SWARM state)
geometry.cgp.v1                -> Hi-RAG via Supabase Realtime
geometry.event.v1              -> ShapeStore               (persistent geometry storage)
geometry.swarm.meta.v1         -> Hi-RAG                   (decoder pack metadata)
```

Because every multimodal and every persona-attribution path crosses NATS, the **node -> hub ->
leaf topology is on the critical path for any PR touching geometry, personas or ToKenism**.
A leaf that cannot publish cannot contribute a shape, and a hub that does not forward breaks
cross-node persona continuity — which is precisely the property that lets an agent be woken on
another node and still be itself.

### 12.6 What this correction does NOT change

Still accurate above: the four defects (M4 graph delete unreachable, M6 `NEO4J_URI` vs
`NEO4J_URL`, M7 `store_reasoning`/`session_save` never writing to the graph, the
`ensureCollection()` dimensionality hazard), the TensorZero count correction (22 declared, 5
local), and the architecture-doc mismatches. Those are defects in the ByteRover lane and they
are unaffected by where personas are stored.

### 12.7 Revised open question

The question is no longer "how are personas persisted" (answered: Supabase, eval-gated). It is:
**how does a Supabase persona bind to a ByteRover/Cipher agent session and to a CGP shape?**
`20250115_persona_agent_creation.sql` and `20260301002000_persona_model_resolution.sql` are the
candidates and are not yet read. That is the next read for this lane.

---

## 13. The persona is a complete agent identity spec (§12.7 answered)

§12.7 left one question open: *how does a Supabase persona bind to an agent session and to a
CGP shape?* Both migrations have now been read. Evidence grade: **READ**.

### 13.1 What a persona actually carries

`pmoves/supabase/migrations/20250115_persona_agent_creation.sql` enriches
`pmoves_core.personas` with ten columns (lines 36-175, one `ALTER TABLE ... ADD COLUMN` each):

```
thread_type            model_preference       temperature          max_tokens
system_prompt_template tools_access           behavior_weights     nats_subjects
eval_gates             is_active
```

Taken with §12.1's base columns (`runtime`, `default_packs`, `boosts`, `filters`, `version`),
a persona is not a label. It is a **complete, versioned agent identity specification**: which
model, at what temperature and token budget, under which system prompt, with which tool access,
with which behaviour weights, publishing on which NATS subjects, gated by which eval thresholds,
and active or not. That is the "grounded persona".

### 13.2 `behavior_weights` is the latent control surface — supersedes §5

§5 recorded hyperdimensions/latent control knobs as **ABSENT**, with the nearest real mechanism
being ByteRover's 5-field `RuntimeSignals` plus a fixed scoring law. That was the wrong layer
again. The control surface is on the persona record:

```
behavior_weights   jsonb     per-persona behaviour weighting
temperature        real      sampling control
boosts / filters   jsonb     retrieval control
default_packs      text[]    decoder selection
```

So "latent control knobs" maps onto **`behavior_weights` plus the persona's sampling and
retrieval parameters** — a real, persisted, per-persona control vector, versioned with the
persona. **Superseded verdict:** §5 "hyperdimensions / latent knobs ABSENT". Correct verdict:
the named word still does not appear in code, but the mechanism it describes exists on the
persona record. ByteRover's `RuntimeSignals` is a second, session-scoped control surface, not
the only one.

### 13.3 `nats_subjects` on the persona is why NATS topology is a persona concern

A persona carries its own `nats_subjects`. That is the binding between identity and the geometry
bus: a persona publishes and subscribes on subjects it owns. It follows directly that
**node -> hub -> leaf NATS topology is not merely a transport concern — it is a persona
continuity concern.** An agent woken on another node keeps its persona only if that persona's
subjects are reachable there. This is the mechanism behind "an agent can be woken elsewhere and
still be itself".

### 13.4 `persona_model_resolution` is the suit-agnostic mechanism

`pmoves/supabase/migrations/20260301002000_persona_model_resolution.sql:3-7` — its own header:

> "Runtime view joining persona -> model -> provider for grounded agent identity resolution.
> This SQL view resolves persona->model->provider in a single query. This view enables runtime
> resolution of which provider/API endpoint to call for each persona."

The join is `m.model_id = p.model_preference` (:38), projecting `model_id`, `model_name`,
`model_identifier`, `provider_id`, `provider_name`, `provider_type`.

This is the answer to a much larger question than it looks. **The persona holds the specification;
the view resolves which model and provider serves it.** Change the model, keep the persona.
Change the provider, keep the persona. That is the mechanical basis for a persona preserving
its fit across suits — the same identity served by whichever model is assigned, with the
persona's own temperature, prompt, tools, weights and gates travelling with it.

### 13.5 Open question, revised again

Not whether personas are grounded (they are: eval gates) and not how they bind (model
preference -> resolution view, and `nats_subjects` -> bus). The remaining question is
**operational, not architectural**: are these migrations actually applied to the live Supabase
on this node, and are the persona rows seeded? Every claim in §12 and §13 is a claim about
schema on disk. Nothing here has been verified against the running database. That requires a
read-only `information_schema` / `SELECT count(*)` against the Supabase Postgres on :54322,
which this lane has not done and should do next.
