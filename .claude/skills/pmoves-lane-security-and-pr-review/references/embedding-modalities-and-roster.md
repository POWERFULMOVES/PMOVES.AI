# Embedding modalities, the roster, and the three ingestion paths

Measured on PMOVES-SPARK, 2026-12-31. Read this before adding, changing or debugging any
embedder or ingest path.

## 1. Ingestion is three parallel paths, not one

| path | entry | writes to | notes |
|---|---|---|---|
| media | `ffmpeg-whisper` · `pdf-ingest` · `langextract` → **`extract-worker`** | Qdrant + Meilisearch + Neo4j | `extract-worker` is the **only** writer to all three |
| fetch | `PMOVES-transcribe-and-fetch` | **Supabase** `video_transcriptions_full`, segments | separate repo, does not touch extract-worker |
| agent | `Pmoves-cipher/src/pmoves/memory-routes.ts` | Qdrant `pmoves_cipher_memory` (dense + BM25) | written by agents, not by media |

**Video has no embedder by design**: `ffmpeg` extracts, Whisper transcribes, text embeds. There is
no video-vector modality to fill.

Consequence worth remembering: none of the three shares a chunk contract, which is exactly why the
3000-token/0.1-rate contract had to be *adopted from transcribe-and-fetch into cipher* rather than
invented. See `pmoves-config-authority-chain.md` § The chunk contract.

## 2. The extract-worker embedding contract (where a dimension bug bites)

From `pmoves/services/extract-worker/CLAUDE.md`:

```
✅ http://tensorzero:3030/openai/v1/embeddings
     model = tensorzero::embedding_model_name::qwen3_embedding_4b_local
❌ http://tensorzero:3030/v1/embeddings      -> 404
qwen3_embedding_4b_local -> 2560d            qwen3_embedding_8b_local -> 4096d
Hi-RAG-v2 assumes 2560d unless overridden.
```

The same file records two open gaps in its own words — quote them rather than rediscovering them:

- *"there's no incremental reindex tool yet — full pipeline replay required (TODO: add a
  `reindex` target — not written yet, which is why this is a TODO and not a command)"*
- *"Embedded chunks should be CHIT-signed before persistence"* (CHIT status: Partial)

## 3. The roster as measured — and why /healthz is not evidence

```
modality  service        model                           dim   /healthz   real call
text      extract→TZ     qwen3_embedding_4b_local        2560    200        WORKS
image     clip-embed     openai/clip-vit-large-patch14    768    200        500
audio     clap-embed     laion/larger_clap_music          512    200        500
video     —              ffmpeg → Whisper → text           —      —         by design
```

Probe used (generate the media, don't trust the check):

```bash
ffmpeg -y -f lavfi -i color=c=blue:s=224x224 -frames:v 1 /tmp/p.png
ffmpeg -y -f lavfi -i "sine=frequency=440:duration=3" -ar 48000 /tmp/p.wav
curl -s -F file=@/tmp/p.png http://127.0.0.1:8109/embed/image
curl -s -F file=@/tmp/p.wav http://127.0.0.1:8108/embed/audio
```

Both failures were the same:

```
OSError: Can't load the model for 'openai/clip-vit-large-patch14' ... pytorch_model.bin
OSError: Can't load the model for 'laion/larger_clap_music'      ... pytorch_model.bin
```

Four defects, ascending severity:

1. **weights absent** — the HF cache held exactly two repos, both chat models.
2. **no persistent mount** — `docker-compose.yml:2173-2181` gives clap-embed `CLAP_MODEL_ID` and no
   `HF_HOME`/volume. hi-rag-gpu by contrast has `hi-rag-gpu-hf-cache:/data/huggingface`. A lazy
   download dies on the next recreate and leaves no trace but the 500.
3. **`/healthz` never touches the model**, so `Up 2 days (healthy)` was true through every failed
   call. Same class of lie as an embedding that returns 200 for a truncated vector.
4. **no CA bundle in either image** — measured inside both containers:

   ```
   SSL: CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate
   ```

   Egress resolves and TCP connects, but the cert chain fails, so `from_pretrained` could never
   have downloaded anything *even with* a persistent mount and open network. This is why the 500
   came back in ~1.6 s rather than after a timeout, and why the compose comment's own words —
   *"Neither service has ever been run"* — stayed true. **Check TLS before concluding "no weights
   and no volume"; the network path being present is not evidence it works.**

**STATUS: the roster table above is the *pre-repair* measurement and is kept as evidence.** After
the repair (same day) all three modalities verify:

```
text   TensorZero qwen3_embedding_4b_local   2560-d   HTTP 200
image  CLIP openai/clip-vit-large-patch14     768-d   HTTP 200   (was 500)
audio  CLAP laion/larger_clap_general         512-d   HTTP 200   (was 500)
```

…but only after two defects the table does not show, both of which live *below* the mount:
transformers 5.x returns `BaseModelOutputWithPooling` instead of a tensor, and a host-side
`NATS_URL=localhost` leaked into the CLAP container so its responder blocked and `:8108` never
bound. Full symptom→layer table, the version drift, the give-away error strings and the rebuild
loop: `references/multimodal-embedder-repair.md`. Read that before debugging any 500 that survives
the fill plan below.


## 4. Endpoint shapes (for probing)

| service | endpoint | payload | response key |
|---|---|---|---|
| clip-embed `:8109` | `/embed/text` | JSON `{texts: [...]}` | `embeddings` |
| clip-embed `:8109` | `/embed/image` | multipart `file=@...` | `embedding` |
| clap-embed `:8108` | `/embed/audio` | multipart `file=@...` | `embedding` |
| both | `/healthz`, `/metrics` | GET | — (note: `/health`, not `/healthz`, is 404) |

## 5. The dimension consequence — ANSWERED by the repo, not a choice to make

**The live store settles it** (`GET /collections` with the key from `pmoves-cipher-api-1`'s env —
never printed; the host port 6333 requires `api-key` and returns 401 without it):

```
pmoves_cipher_memory     dense 2560 + bm25, RRF-fused     (cipher agent memory)
pmoves_chunks_qwen3      text chunks, qwen3              (hi-rag ingest)
exactly two. nothing else.
```

So the convention is **one collection per model**, with **named vectors inside** a collection —
both levels, neither new:

- across models → separate collection (768-d and 512-d cannot share the 2560-d collection, and
  Qdrant's collection-level vector config is fixed at creation)
- within a model → named vectors: `dense` + `bm25` with RRF, which is exactly what
  `embedding.ts::storeVector` upserts

Citations worth quoting rather than paraphrasing (`pmoves/scripts/provision_qdrant_cipher_memory.py`):

```
"Provision the Qdrant collection Cipher Memory writes into (pmoves_cipher_memory)."
"The sibling script provision_qdrant_pmoves_chunks_qwen3.py is the pattern this follows —
 including its exit-code contract. Note that script has no Make target and no init container,
 which is why nothing ever runs it."            <- a script with no target never runs
"Qdrant cannot add a sparse-vector field to a live collection, so reconciling means a recreate,
 and that is the operator's call, not this script's."
on the flat single-unnamed-vector layout: "a genuine mismatch for Cipher: storeVector upserts
 named vectors."
```

**What is actually missing** is therefore not a layout decision but two collections nobody
provisioned — each needing a `provision_qdrant_<name>.py` **and** a Make target **and** an init
container:

```
pmoves_images_clip    vectors {"dense": {size: 768, distance: Cosine}}    (no bm25 — no text)
pmoves_audio_clap     vectors {"dense": {size: 512, distance: Cosine}}
```

### The modalities do not join in a vector space — they join in a packet

`pmoves/tools/beats_to_cgp.py:124` carries `"clap_embedding"` (512) as a **field inside a CGP**,
beside `loudness_LRA`, `mfcc`, `chroma`; `analyze_beats.py:695` validates
`len(clap_embedding) == 512`. Audio semantics already travel as CHIT geometry packets, not as
Qdrant points.

Recommended join, consistent with anchors-not-hierarchy:

```
text   → pmoves_chunks_qwen3 / pmoves_cipher_memory     (retrieval)
image  → pmoves_images_clip                              (retrieval, 768)
audio  → pmoves_audio_clap  AND  clap_embedding in CGP  (retrieval, 512, plus packet payload)
join   → memoryId / anchor id / CGP member reference, federated at the application layer
         (hi-rag does RRF only WITHIN a collection)
```

The `longbow` fork for sending CGPs and CHIT bundles is the transport for that join. The CHIT
surface it rides on, verified by docstring rather than by name:

| tool | what it does |
|---|---|
| `tools/chit_backend.py` | "CHIT CGP Auto-Mapper — transforms consciousness-chunks JSONL into a CGP geometry packet" |
| `tools/cgp_v2_build.py` | "Pure builders for CGP v2 extension blocks: hyperbolic, attribution, Merkle. No I/O, no network" |
| `tools/chit_decode_secrets.py` | "Decode a CHIT Geometry Packet (CGP) back into environment secrets" |

Subjects (`docs/geometry-bus/nats-subjects.md`): `chit.encode.v1` · `geometry.cgp.v1` ·
`geometry.packet.encoded.v1` · `geometry.cgp.calibration.v1` · `geometry.swarm.meta.v1` ·
`tokenism.cgp.ready.v1` / `.weekly.v1`.

**Do not "resolve" this into one shared vector space.** One space is the option the estate
rejected by construction: packets carry the semantics, anchors carry the referent.

## 6. Fill plan for a "healthy but unfilled" modality

```
1  mount a persistent weights cache as a NAMED VOLUME, not a host path
2  pre-pull the checkpoint ONCE, host-side or in a throwaway container against that mount —
   never lazily inside a serving request (that is how a cold start becomes an untimed 500)
3  set HF_HUB_OFFLINE=1 at runtime, so a missing weight fails LOUDLY at load instead of 500ing
   on the first real request
4  make /healthz report model-loaded vs not, so "healthy" stops meaning "process is running"
5  verify with real payloads and record the dimension
6  decide the Qdrant layout (§5) before the first row is written
```

**Settled shape (operator decisions, 2026-12-31)** — apply this to any unfilled modality:

```yaml
  clip-embed:
    environment:
    - HF_HOME=/cache/huggingface
    - HF_HUB_OFFLINE=1          # images have no CA bundle (defect 4) — never let it try
    volumes:
    - multimodal-hf-cache:/cache/huggingface
  clap-embed:                   # same two env vars and the same volume
    environment:
    - CLAP_MODEL_ID=${CLAP_MODEL_ID:-laion/larger_clap_general}
  volumes:
  multimodal-hf-cache:
    # PIN THE NAME. `docker compose -p pmoves` otherwise registers the volume as
    # pmoves_multimodal-hf-cache (underscore); a volume you seeded by hand as
    # pmoves-multimodal-hf-cache (hyphen) then sits next to an EMPTY one that compose
    # actually mounts. Symptom: HF_HOME set, `ls $HF_HOME/hub` empty inside the
    # container, and transformers blames a missing preprocessor_config.json while the
    # weights demonstrably exist. Measured 2026-12-31; cost an hour.
    name: pmoves-multimodal-hf-cache
```

Why a **named volume** and not `/media/powerfulmoves/pmoves-archive/...` even where that drive is
bigger and already holds vLLM's weights: the archive path is a *node* fact, and a named volume
keeps the compose file portable to nodes that do not have the drive. Use the archive as the
*staging* copy when the pull is slow, then seed the volume from it.

Checkpoint choice is an operator decision with a re-embedding cost: `laion/larger_clap_music` is
music-tuned; `laion/larger_clap_general` is the right default for mixed media (**operator picked
general 2026-12-31**). Changing it later means re-embedding the whole audio corpus.

Follow-up that a compose-only change does not cover: install `ca-certificates` in both
Dockerfiles. `HF_HUB_OFFLINE=1` is the mitigation, not the repair — without the CA bundle these
images cannot reach HF at all, so any future model pull needs the image rebuilt.


## 7. PR-review repos — shortlist, not a sweep

**Corrected 2026-12-31, before using this section:** the *process* is not in these repos. See
`references/pr-review-topology.md` — four documented surfaces (peer session · Codex/CodeRabbit ·
self · operator-as-Control) plus local passes, and none of them require cloning anything. The
repos below are an optional **fifth, CI-integrated** surface. Read that file first; use this one
only to decide which action repo is worth opening.

`note.md` named 37 repos whose names touch review / action / security / codex / opencode /
claude-code / hermes. Exactly **one** was present locally. Folding all 37 repeats the
`Pmoves-juicesync` mistake at scale (a gitlink for capability that arrives another way).

| group | repos | action |
|---|---|---|
| GitHub Action reviewers | `Pmoves-claude-code-action`, `-base-action`, `-security-review`, `Pmoves-claude-oss-scanner`, `Pmoves-ollama-action`, `Pmoves-crush-soft-serve-action` | **read first** — each `action.yml` states its inputs and whether it needs a key |
| harness forks that can review | `PMOVES-CLaUDe-CoDe`, `PMOVES-CoDeX`, `PMOVES-opencode-*` | only if a reviewer slot is empty |
| evidence tooling (arguably worth more) | `hermes-toolperf-evals`, `hermes-e2e-evidence`, `hermes-proof-finder`, `hermes-paperclip-adapter` | candidates after the reviewers |
| exclude | `hermes-{telegram-business,pokemon-agent,plugin-sprites,plugin-solstice,math-and-science,language-packs,memory-wiki,Automodel,collective-wisdom,neural-steering,nvidia,foundry,labs-plugins,official-plugins,Bot-Mode,agent-self-evolution}`, `opencode-android` | not review infrastructure |

Procedure per **group**, not per repo: shallow-clone the six actions into scratch (not submodules
yet) → read `action.yml` + README → one table row each → fold only survivors → one PR per folded
group with the verification table as the body.
