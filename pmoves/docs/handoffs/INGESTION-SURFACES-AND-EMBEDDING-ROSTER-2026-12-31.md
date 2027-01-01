# Ingestion surfaces, the embedding roster, and the PR-review repo shortlist

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** measured inventory + fill plan. One defect found worth acting on immediately.
**Operator, verbatim:** *"we will also need to review any other place where ingestion takes place hirag multi dimensions multi modal we have can run all three on this node as well look to fill embeddings roster clip clap media audio video ffmpeg … we have multiple pr review repos in note.md in claude code as well as hermes we need to stratgeically clone foldin locally verify and open pr"*

---

## 1. Every place ingestion happens (measured 2026-12-31)

`ls pmoves/services | grep -iE "ingest|extract|hi-rag|hirag"` plus the runtime state:

| entry point | container | state | what it does |
|---|---|---|---|
| `extract-worker` | pmoves-extract-worker-1 | **Up 2 days (healthy)** | the only writer into Qdrant + Meilisearch + Neo4j. Consumes NATS; embeds via TensorZero |
| `ffmpeg-whisper` | pmoves-ffmpeg-whisper-1 | **Up 2 days (healthy)** | audio/video → text (ffmpeg extract → Whisper). This is how *video* enters the system |
| `pdf-ingest` | pmoves-pdf-ingest-1 | **Up 2 days (healthy)** | PDF → text → queue |
| `langextract` | pmoves-langextract-1 | **Up 2 days (healthy)** | structure extraction; the 2000-char chunk ceiling we already touched |
| `hi-rag-gateway` (v1) | — | legacy | query path only, superseded by v2 |
| `hi-rag-gateway-v2` | query path :8086/8087 | live | consumer, not an ingester |
| `clip-embed` | pmoves-clip-embed-1 | **Up 2 days (healthy) — BROKEN, see §2** | image/text → 768-d |
| `clap-embed` | pmoves-clap-embed-1 | **Up 2 days (healthy) — BROKEN, see §2** | audio → 512-d |
| **outside `services/`** | | | |
| `PMOVES-transcribe-and-fetch` | separate repo | — | YouTube/web fetch + transcript upsert into **Supabase** (`video_transcriptions_full`, segments) — a second, parallel ingestion path that does **not** go through extract-worker |
| `Pmoves-cipher` `memory-routes.ts` | pmoves-cipher-api-1 | Up 2 days (healthy) | agent memory → cipher + Qdrant `pmoves_cipher_memory` (dense + BM25) — a **third** ingestion path, written by agents rather than by media |

So ingestion is **three parallel paths**, not one: media→text→extract-worker, fetch/transcribe→Supabase, agent→cipher→Qdrant. Nothing coordinates their chunk sizes — which is exactly why the 3000-token contract had to come from transcribe-and-fetch and be adopted by cipher rather than invented.

`extract-worker/CLAUDE.md` documents the contract worth citing, because it is where a dimension mismatch would bite:

```
✅ http://tensorzero:3030/openai/v1/embeddings   model tensorzero::embedding_model_name::qwen3_embedding_4b_local
❌ http://tensorzero:3030/v1/embeddings          (404)
qwen3_embedding_4b_local -> 2560d       qwen3_embedding_8b_local -> 4096d
Hi-RAG-v2 assumes 2560d unless overridden.
It also states: "there's no incremental reindex tool yet — full pipeline replay required
(TODO: add a reindex target — it does not exist yet, so it must not be written as a runnable command)" and "Embedded chunks should be
CHIT-signed before persistence" (CHIT status: Partial).
```

## 2. The embedding roster — one modality works, two are impostors

Probed with real payloads on 2026-12-31, not by reading `/healthz`:

| modality | service | endpoint | declared model | dim | healthz | **real call** |
|---|---|---|---|---|---|---|
| text | extract-worker → TensorZero | `:3030/openai/v1/embeddings` | `qwen3_embedding_4b_local` (Ollama `qwen3-embedding:4b-pmoves`) | 2560 | healthy | **works** (verified earlier: 2560-d on 78k chars) |
| image | clip-embed `:8109` | `/embed/image`, `/embed/text` | `openai/clip-vit-large-patch14` | 768 | **200** | **HTTP 500** |
| audio | clap-embed `:8108` | `/embed/audio` | `laion/larger_clap_music` | 512 | **200** | **HTTP 500** |
| video | *(none)* | — | — | — | — | by design: ffmpeg → Whisper → text → extract-worker |

Both failures are the same shape:

```
OSError: Can't load the model for 'openai/clip-vit-large-patch14'. ... make sure ...
         is the correct path to a directory containing a file named pytorch_model.bin.
OSError: Can't load the model for 'laion/larger_clap_music'. ...
```

**Two distinct defects, and the second is the one that matters:**

1. **Weights are absent.** The HF cache contains exactly two repos, both chat models:
   `Qwen/Qwen3-30B-A3B-Instruct-2507`, `Qwen/Qwen3.5-35B-A3B`. No CLIP, no CLAP. Nothing ever pulled them.
2. **Neither service mounts a persistent cache.** `docker-compose.yml:2173-2181` gives clap-embed its `CLAP_MODEL_ID` and nothing else — no `HF_HOME`, no volume. hi-rag-gpu by contrast has `hi-rag-gpu-hf-cache:/data/huggingface` (`docker-compose.agents.yml:867`). So even a successful download would vanish on the next `docker compose up -d --force-recreate`, and the container would be broken again with no trace.
3. **`/healthz` cannot detect either defect** — it never touches the model. "Up 2 days (healthy)" has been true while every image and audio embedding call has failed with 500. That is the same class of lie as the embedding truncation: a green signal that describes something other than the thing you care about.

Also worth a decision before pulling: CLAP's default here is `laion/larger_clap_music`. For "media audio video" the general checkpoint (`laion/larger_clap_general`) is the better default; `music` is tuned to music. The operator should pick, because re-embedding an entire audio corpus later is the expensive part.

## 3. Fill plan — smallest change that makes all three real

```
  step 1  mount a persistent weights volume for both services, mirroring the existing
          hi-rag-gpu-hf-cache pattern:
            clip-embed / clap-embed:  volumes: [pmoves-hf-weights:/root/.cache/huggingface]
            (or HF_HOME=/media/powerfulmoves/pmoves-archive/models/hf-cache — the archive
             now has 3.0T free and already holds vLLM's weights)
  step 2  pre-pull the two checkpoints into that cache ONCE, deliberately:
            openai/clip-vit-large-patch14   (~1.7 GB)
            laion/larger_clap_general       (~2.5 GB)   [or larger_clap_music, operator's call]
          Use the hf CLI in a throwaway container against the mounted cache; do not let the
          serving container do a lazy download inside a request (that is what turned a cold
          start into a 500 with no timeout budget).
  step 3  make /healthz tell the truth: have it report model-loaded vs not (a one-line
          change per service), so "healthy" stops meaning "the process is running".
  step 4  verify with real payloads, and record the dims:
            ffmpeg -f lavfi -i color=c=blue:s=224x224 -frames:v 1 /tmp/p.png
            ffmpeg -f lavfi -i "sine=frequency=440:duration=3" -ar 48000 /tmp/p.wav
            curl -F file=@/tmp/p.png  :8109/embed/image   -> expect 768
            curl -F file=@/tmp/p.wav  :8108/embed/audio   -> expect 512
  step 5  decide the Qdrant side: a separate collection per modality (different dims cannot
          share the 2560-d collection) — 768 and 512 need their own collections and named
          vectors, which the cipher/Qdrant schema does not currently express.
```

Step 5 is the one with design consequences: the current collection is `pmoves_cipher_memory` with `dense` 2560-d + `bm25`. CLIP (768) and CLAP (512) cannot live in it. Multi-dimensional retrieval means either separate collections with a federated query, or Qdrant named vectors per modality on one point — and that choice decides how persona grounding joins image and audio to text.

## 4. PR-review repos — shortlist, not a sweep

`note.md` names **37** repos whose names touch review / action / security / codex / opencode / claude-code / hermes. Folding all 37 would repeat the `Pmoves-juicesync` mistake at scale. Only **one** is present locally (`PMOVES-hermes-agent`, as a submodule).

Grouped by what they actually are:

| group | repos | fold? |
|---|---|---|
| **GitHub Action reviewers** — these post reviews on PRs | `Pmoves-claude-code-action`, `Pmoves-claude-code-base-action`, `Pmoves-claude-code-security-review`, `Pmoves-claude-oss-scanner`, `Pmoves-ollama-action`, `Pmoves-crush-soft-serve-action` | **read first** — 6 repos, each has an `action.yml` stating its inputs and whether it needs a key. This is the group the operator's "open pr" workflow needs |
| **Harness forks that can review** | `PMOVES-CLaUDe-CoDe`, `PMOVES-CoDeX`, `PMOVES-opencode-{console-cli,mobile,drive,rune,ai-sdk-provider}`, `PMOVESxDISLER--claude-code-hooks-mastery` | one at a time, only if a reviewer slot is empty. Codex is already "connected for PR review" per the operator |
| **Hermes family** (19) | `hermes-agent` (present), `toolperf-evals`, `e2e-evidence`, `proof-finder`, `paperclip-adapter` | the first is ours already; the next four are *evidence* tooling, which matters more than another reviewer |
| **exclude** | `hermes-{telegram-business,pokemon-agent,plugin-sprites,plugin-solstice,math-and-science,language-packs,memory-wiki,Automodel,collective-wisdom,neural-steering,nvidia,foundry,labs-plugins,official-plugins,Bot-Mode,agent-self-evolution}`, `opencode-android` | not review infrastructure. Folding them adds gitlinks for capability we do not need on this node |

**Strategy, in the operator's own terms:** clone → verify → open PR, done per group, not per repo.

```
  1  clone the 6 action reviewers shallow (git clone --depth 1) into a scratch dir,
     NOT as submodules yet — the fold plan (§5) requires the verification pass before
     a gitlink exists
  2  verify each by reading action.yml + README: what triggers it, what it needs
     (token/permissions), whether it can post a review, and whether it duplicates
     another. One table row each, no verdicts before the read
  3  fold only the ones that survive step 2, as submodules under their own names,
     each with the standard pipeline
  4  open ONE PR per folded group, with the verification table as the body
```

That is the same discipline as the chunk contract: read what exists before building, and never let a name imply a capability.

## 5. What is blocked on the operator

1. **CLAP checkpoint** — `larger_clap_general` (right for media) or `larger_clap_music` (current default)?
2. **Weights location** — a new named volume, or the archive path (`/media/powerfulmoves/pmoves-archive/models/hf-cache`, 3.0T free, where vLLM's weights now live)?
3. **Qdrant layout for 768/512** — separate collections with federated query, or named vectors on one point? This decides how persona grounding joins modalities.
4. **PR reviewers** — confirm the 6 action repos are the right shortlist, or name the ones that actually get used today so we fold those.

## Provenance

Operator directive 2026-12-31. Measured: `docker ps` for all seven ingest-path containers; `docker port`; real HTTP probes at `/healthz` (200) and `/embed/{image,audio,text}` (500) with ffmpeg-generated PNG (751 B) and WAV (288,078 B); container logs quoting both `OSError` model-load failures; `docker-compose.yml:2173-2181` for clap-embed env and the absence of a weights volume; HF cache listing (2 repos, both chat); `note.md` 37 review-adjacent repos, 1 present locally. Prior: `MODEL-FABRIC-DEPENDENCY-PUZZLE-2026-12-31.md`, `REFRESH-context-limits-generated-and-hf-datasets-2026-12-31.md`. Attested by `spark-keel`, card `…0058`.

---

## UPDATE (2026-12-31, later the same day) — the roster is filled

§2 listed CLIP and CLAP as `healthy` + every call 500. Both are fixed and **verified with real
payloads**, not with `/healthz`:

```
  text   qwen3_embedding_4b_local   2560-d   HTTP 200
  image  clip-vit-large-patch14      768-d   HTTP 200   (was 500)
  audio  larger_clap_general         512-d   HTTP 200   (was 500)
```

Four defects, in the order they had to be fixed (each one masked the next):

1. no weights in the cache — pulled host-side (7.2 GB) and seeded into the pinned volume
2. no persistent mount — `multimodal-hf-cache` added to both services, `HF_HOME` + `HF_HUB_OFFLINE=1`
3. **no CA bundle in either image** — `SSL: CERTIFICATE_VERIFY_FAILED`, so `from_pretrained` could
   never have downloaded even with a mount and open egress
4. transformers 5.27.1: `get_*_features()` returns `BaseModelOutputWithPooling` (not a tensor),
   `self.model(**inputs)` with one modality raises `You have to specify input_ids`, `audios=` →
   `audio=` raises, and `pooler_output` is already the projected embedding

Plus the trap that looked like defect 1 and was not: `docker compose -p pmoves` prefixes named
volumes (`pmoves_multimodal-hf-cache`), so a hand-seeded `pmoves-multimodal-hf-cache` sat next to
the **empty** one compose actually mounted. Pinned with `name:`.

**Still open from §3:** `ca-certificates` in both Dockerfiles, and `/healthz` still cannot tell
"process running" from "model loaded".
