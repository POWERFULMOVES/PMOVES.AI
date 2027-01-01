# Multi-dimensional layout, weights, reviewers, and the multimodal fabric — answered from the repo

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** three of four questions answered by existing repo evidence; one narrowed
**Operator, verbatim:** *"check repo and prs cipher uses diff models those models have diiff embeddings dim and is reflected in hirag and qdrant … cipher also has brv w qdrant … looking at longbow fork to send cgps and chit bundles … repo docs should have some answers cipher known roads … a new named volume … review geometry bus nats chit encoders decoders and open jev multi modal difuse sparse as well as multi modal embedders other AGInTZ active on node"*

---

## 1. Qdrant layout — the estate already made this decision, twice

I proposed a choice. The repo had already answered it, and the live store confirms it.

**Measured live store** (auth'd `GET /collections`, key resolved from cipher-api's env, never printed):

```
  pmoves_cipher_memory        <- cipher memory: dense 2560 (qwen3-embedding:4b) + bm25, RRF-fused
  pmoves_chunks_qwen3         <- hi-rag ingest: text chunks, qwen3
  (2 collections. nothing else.)
```

**The convention is one collection per model**, and it is written down twice:

```
pmoves/scripts/provision_qdrant_cipher_memory.py
  "Provision the Qdrant collection Cipher Memory writes into (pmoves_cipher_memory)."
  schema: vectors {"dense": {size: EMBEDDING_DIM, distance: Cosine}}
          sparse_vectors {"bm25": {modifier: idf}}
  "The sibling script provision_qdrant_pmoves_chunks_qwen3.py is the pattern this follows —
   including its exit-code contract. Note that script has no Make target and no init container,
   which is why nothing ever runs it."
  "Qdrant cannot add a sparse-vector field to a live collection, so reconciling means a
   recreate, and that is the operator's call, not this script's."
  on the single-unnamed-vector layout: "a genuine mismatch for Cipher:
   storeVector upserts named vectors."

Pmoves-cipher/src/pmoves/embedding.ts::ensureCollection()
  creates the collection lazily from storeVector() — and only there, which is why the
  provisioner exists (if embed() returns null, the collection is never created and nothing says so).
```

So the answer is **both, at two different levels**, and neither is a new idea:

1. **Across models → one collection per embedder.** 768-d CLIP and 512-d CLAP cannot share a 2560-d collection, and Qdrant's collection-level vector config is fixed at creation. This is already the estate's pattern (`pmoves_chunks_qwen3` and `pmoves_cipher_memory` are separate for exactly this reason).
2. **Within a collection → named vectors.** `dense` + `bm25` with RRF fusion is what cipher writes today.

**Concretely what is missing** is not a layout decision, it is two collections that were never provisioned:

```
  pmoves_images_clip   vectors {"dense": {size: 768, distance: Cosine}}   (no bm25 — no text to tokenize)
  pmoves_audio_clap    vectors {"dense": {size: 512, distance: Cosine}}
  each with a provision_qdrant_<name>.py sibling, a Make target AND an init container
  (the sibling script's own post-mortem is that a script with no target never runs)
```

**How persona grounding joins the modalities — and this is the important part:** *not* by sharing a vector space. The estate already joins them at the **packet** layer. `pmoves/tools/beats_to_cgp.py` carries `clap_embedding` (512) as a **field inside a CGP**, alongside `loudness_LRA`, `mfcc`, `chroma` — and `analyze_beats.py:695` validates `len(clap_embedding) == 512`. So audio semantics travel as CHIT geometry packets, not as Qdrant points. That is consistent with the doctrine: anchors and packets, not a single embedding space with everything crammed into it.

Recommended join, therefore:

```
  text  -> pmoves_chunks_qwen3 / pmoves_cipher_memory   (retrieval)
  image -> pmoves_images_clip                            (retrieval, 768)
  audio -> pmoves_audio_clap                             (retrieval, 512) AND clap_embedding inside CGP
  join  -> by memoryId / anchor id / CGP member reference, federated at the application layer
           (hi-rag already does RRF *within* a collection; across collections is app-level)
```

The **`longbow` fork for sending CGPs and CHIT bundles** the operator mentioned is the transport for exactly that join: packets are how a modality that is not a vector row still reaches the graph.

## 2. Weights location — a new named volume, and the reason the old one failed

Operator's answer: new named volume. Recorded, with the two facts that make it necessary:

- Neither `clip-embed` nor `clap-embed` mounts **any** cache today (`docker-compose.yml:2173-2181` gives clap-embed `CLAP_MODEL_ID` and nothing else). That is why a download would die on recreate, and why "healthy" never became "working".
- The precedent to copy is `hi-rag-gpu-hf-cache:/data/huggingface` (`docker-compose.agents.yml:867`) — a named volume, not a host path, because the archive drive is a *node* fact and a named volume keeps the compose file portable to nodes that do not have `/media/powerfulmoves/...`.

Also recorded from the operator: the estate has Hugging Face MCP, Composio MCP, Docker MCP gateway and KVMs — but **stack-local servers and gateways are preferred** for anything the stack itself runs, with the mesh as the reach not the dependency. That is the same rule as sovereign reproducibility (doctrine §6): local gateways that also work on the mesh, never a gateway that only exists on the mesh.

## 3. PR reviewers — the known roads already define this, and the six actions are not it

`pmoves/docs/operations/PAIR_REVIEW_RECIPROCITY.md` (originated 2026-05-20/21 across PRs #1555/#1559/#1560/#1567, ~21 improvements over 7 PRs) defines **four orthogonal reviewer surfaces**:

| surface | reviewer | catches | misses |
|---|---|---|---|
| peer agent session | mirror session, any harness — Claude Code, Crush, Codex CLI, **Hermes**, KiloCode, DeepSeek | reasoning gaps, semantic-naming drift, harness-assumption drift (env vars one launcher sources and another does not) | contract-correctness against schemas; own-style drift |
| automated | `chatgpt-codex-connector`, **CodeRabbit** | schema/field/type mismatches, doc-vs-code contradictions, security flags | semantic intent, naming drift, architectural choices |
| self | post-fix re-read | rushed work, copy-paste residue, own-style drift | recency blindness |
| operator (Control) | DARKXSIDE / POWERFULMOVES | that the task itself was wrong | nothing systematic — a gate, not a scale surface |

Plus **local/private passes**, and two of these are live on this node right now:

```
  pmoves-archon-1         Up 2 days (healthy)   Archon 0.6.0 — can drive a whole structured
                                                review pass with tool-using turns against a diff;
                                                probe GET /api/health and read the BODY (the SPA
                                                catch-all answers 200-HTML to any path)
  pmoves-hf-agent         Up 2 days (healthy)   :8201 model discovery feed — NOT a recommender
  pmoves-hf-research-agent Up 2 days (healthy)
  Ollama via TensorZero                         private by construction: a pass that never leaves
                                                the node — the right one for topology/secrets-adjacent diffs
```

**Guardrail, quoted because it matters:** *"on-node observations are leads, not verdicts — every finding must be re-verified by a session before it enters the review body. Never the Control angle; the operator gate stays human."*

**Therefore:** my six-repo shortlist was the wrong frame. The `Pmoves-claude-code-*` forks are *CI-integrated* reviewers — a fifth, optional surface — not the process. The process is peer session + Codex/CodeRabbit + self + operator, and on this node the peer surface can be Archon or a Hermes session, today, with no cloning at all. Before folding anything, read `PAIR_REVIEW_RECIPROCITY.md` § "When to apply" and `PR_CLOSEOUT.md` (five closeout steps) and `MERGE_MECHANICS.md:106` — *"BLOCKED is almost always waiting on review threads, not CI."*

## 4. Geometry bus, CHIT encode/decode, AgentJev, and who else is awake

**Geometry bus subjects** (`pmoves/docs/geometry-bus/nats-subjects.md`), the ones a multimodal path would use:

```
  chit.encode.v1                  encode request
  chit.cgp.v1.0 · geometry.cgp.v1  the packet itself
  geometry.packet.encoded.v1       transport after encode
  geometry.cgp.calibration.v1      calibration
  geometry.swarm.meta.v1          swarm metadata
  tokenism.cgp.ready.v1 · tokenism.cgp.weekly.v1   downstream consumers
```

**CHIT tooling, by what it does** (no guessing from names — these are the docstrings):

```
  chit_backend.py           "CHIT CGP Auto-Mapper — transforms consciousness-chunks JSONL into a CGP geometry packet"
  cgp_v2_build.py           "Pure builders for CGP v2 extension blocks: hyperbolic, attribution, Merkle. No I/O, no network"
  chit_decode_secrets.py    "Decode a CHIT Geometry Packet (CGP) back into environment secrets"
  beats_to_cgp.py           audio features (loudness_LRA, clap_embedding, mfcc, chroma) -> CGP
```

So CHIT already has: encode (arbitrary → packet), typed v2 blocks (hyperbolic + attribution + Merkle), and decode (packet → secrets). "Multi-modal, multi-dimension, encodes anything" is not aspirational — `chit_backend.py` maps arbitrary JSONL and `cgp_v2_build.py` supplies the geometry. That is what makes the packet layer the right join point for CLIP/CLAP rather than forcing everything into one vector space.

**AgentJev — the decision model, and it is already placed:**

```
  "Typesafe Jev is the recommended stage-2 detector. AgentJev-0.6B (ONNX, calibrated,
   129 ms/decision) is the fleet-local fallback."          research/TF_MASTERPLAN…
  pipeline: composio enumerates -> yt :8077 transcribes -> AgentJev-0.6B classifies
  weights: /media/powerfulmoves/pmoves-archive/models/agentjev = 1.1 GB, already on the archive
```

That answers the earlier "decision models" question: AgentJev is a **0.6B ONNX classifier**, a *task* model in the fabric (stage-2 detection), not a competitor to the router. Being ONNX and 129 ms means it can also serve as a cheap pre-router.

**AGInTZ awake on this node** (12, all healthy, `docker ps`):

```
  pmoves-agent-zero-1 · pmoves-archon-1 · pmoves-botz-gateway-1 · pmoves-botz-mcp-bridge
  pmoves-mesh-agent-1 · pmoves-gateway-agent-1 · pmoves-hf-agent · pmoves-hf-research-agent
  pmoves-flute-gateway-1 · pmoves-consciousness-service-1 · pmoves-mai-ui-agent-1
  pmoves-a0-elder-melchor        <- an ELDER-MELCHOR A0 instance is running on SPARK
```

That last line is worth its own note: `pmoves/data/a0-elder-usr` exists and the container is up, so "elder-melchor runs on the laptop" is not the whole story — this node is hosting an elder-melchor instance. Any review-pass routing should ask it too.

## 5. What this changes

```
  CLOSED  Qdrant layout: per-model collection (existing convention) + named vectors within;
          join modalities at the CGP/anchor layer, not in one vector space
  CLOSED  PR reviewers: use PAIR_REVIEW_RECIPROCITY's four surfaces; Archon and hf-agent are
          live here; the six claude-code-action forks are an optional fifth surface, not the process
  CLOSED  weights: new named volume, mirroring hi-rag-gpu-hf-cache
  OPEN    CLAP checkpoint (larger_clap_general vs larger_clap_music) — still the operator's call,
          and still the expensive-to-reverse one
  OPEN    provision the two missing collections + a Make target AND init container for each
          (a script with no target is the sibling's documented post-mortem)
  OPEN    make /healthz report model-loaded, so "healthy" stops meaning "process running"
```

## Provenance

Operator directive 2026-12-31. Measured: `GET /collections` against `127.0.0.1:6333` with the key resolved from `pmoves-cipher-api-1`'s env (43 chars, never printed) → exactly 2 collections; `provision_qdrant_cipher_memory.py` header and `_describe()` docstring; `docker-compose.yml:2173-2181` and `docker-compose.agents.yml:867`; `PAIR_REVIEW_RECIPROCITY.md` § reviewer table and local-pass list; `MERGE_MECHANICS.md:106`, `PR_CLOSEOUT.md:20,45`; `geometry-bus/nats-subjects.md`; CHIT tool docstrings; `TF_MASTERPLAN_AND_PLAYLIST_MAP_2026-10-21.md` for AgentJev-0.6B; `docker ps` for 12 healthy AGInTZ containers; `beats_to_cgp.py:124,281,312` and `analyze_beats.py:695` for `clap_embedding` as a CGP field. Attested by `spark-keel`, card `…0058`.

---

## UPDATE (2026-12-31, later the same day) — the collections exist

§1 said `pmoves_images_clip` (768) and `pmoves_audio_clap` (512) "were never provisioned".
They now exist, created by `pmoves/scripts/provision_qdrant_multimodal.py` and verified
end-to-end:

```
  [ok] created pmoves_images_clip (dense 768d, Cosine)
  [self-test] ok — upsert, query and delete all worked
  [ok] created pmoves_audio_clap (dense 512d, Cosine)
  [self-test] ok — upsert, query and delete all worked
  second run -> "matches", exit 0        (the property that makes it init-container safe)
```

Wired as Known Roads, because the sibling script's own post-mortem is that a script with no
target never runs: `make -C pmoves qdrant-provision-multimodal` and `qdrant-verify-multimodal`.

**Still open:** payload indexes (0 on all four collections while `embedding.ts` filters on
`agentId`/`memoryId` on every search), digest pin, `telemetry_disabled`, and a snapshots volume
off the 88%-full root disk.
