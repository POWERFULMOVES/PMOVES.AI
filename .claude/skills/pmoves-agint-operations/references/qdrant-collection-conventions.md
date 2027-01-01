# Qdrant collections in this estate — layout, indexes, provisioning

Measured 2026-12-31 on PMOVES-SPARK. Written after the operator asked to "review the settings of
our qdrant fork" — which produced a correction worth recording first.

## First: verify the fork premise

There is **no Qdrant fork**. Evidence, in the order it settles the question:

```bash
gh repo list POWERFULMOVES --limit 700 --json name,isPrivate   # 700 repos, 12 private, 0 *qdrant*
grep -i qdrant .gitmodules note.md                              # nothing
docker inspect pmoves-qdrant-1 --format '{{.Config.Image}}'      # qdrant/qdrant:v1.16.0 — upstream, by TAG
```

(Also: `gh repo list --limit N` caps at 300 silently; paginate `users/ORG/repos?per_page=100&page=N`
or you will "not find" a repo that exists.)

The line that reads like a fork — `CIPHER_NODE_CAPACITY_PROFILES_2026-10-11.md:62`, *"named vectors
+ payload fields | `Pmoves-cipher` fork (embedding.ts, Qdrant provisioning)"* — describes **our
cipher-side integration**, not a fork of Qdrant. Consequence: "full fork/submodule work" has no
upstream to rebase, so the durable form of that intent is config-as-code + digest pin +
provisioners wired as Known Roads.

## Layout: one collection per model, named vectors within

Live store, four collections:

```
pmoves_cipher_memory   {dense: 2560 Cosine} + {bm25: idf}   112 points   (cipher)
pmoves_chunks_qwen3     2560 Cosine, flat/unnamed         1035 points   (hi-rag ingest)
pmoves_images_clip     {dense: 768 Cosine}                   0 points   (CLIP)
pmoves_audio_clap      {dense: 512 Cosine}                   0 points   (CLAP)
```

- **Across models → separate collections.** A dense size is fixed at creation and Qdrant cannot
  widen it, so 768 and 512 physically cannot live in a 2560-d collection. Recreating is the only
  reconciliation, i.e. a full re-embed.
- **Within a model → named vectors.** `dense` + `bm25` coexist because both describe the same
  text and are fused with RRF. Putting CLIP and CLAP as named vectors on one *point* would assert
  that a point is both an image and a sound; no caller believes that.
- **No `bm25` for media.** `qdrant/bm25` tokenises the document text you send. An audio window is
  not text. CLIP's text tower returns a dense vector and belongs in the CLIP collection.
- Note `pmoves_chunks_qwen3` uses the **flat unnamed** vector layout while cipher uses named. The
  provisioner's own docstring calls the flat layout "a genuine mismatch for Cipher: `storeVector`
  upserts named vectors" — the two clients simply disagree, and each collection matches its writer.

## Payload indexes: the one real defect

Every collection had **0 payload indexes**, while `embedding.ts::search`/`deleteVector` construct a
payload filter on `agentId`/`memoryId` on **every** call. Invisible at 112 points; a full payload
scan per query once the corpus is real. Qdrant never indexes automatically:

```
PUT /collections/<c>/index   {"field_name": "agentId",  "field_schema": "keyword"}
PUT /collections/<c>/index   {"field_name": "memoryId", "field_schema": "keyword"}
```

Create them **inside the provisioner**. A collection that is correct at creation and unindexed in
practice is the same failure shape as a healthy-but-500ing embedder.

## Defaults in force (so you know what you are NOT buying)

```
hnsw        m=16  ef_construct=100  full_scan_threshold=10000  on_disk=false
optimizer   memmap_threshold=null   indexing_threshold=10000
quantization none              shard_number=1   replication_factor=1
on_disk_payload true
```

Value order when tuning: payload indexes → digest pin → explicit `telemetry_disabled` → quantization
(**must be set at creation**, so provisioner territory) → snapshots off the source disk →
`ef_construct=200` on 2560-d. Do **not** add shards or replication on a single-node, single-writer
deployment.

Quantization notes: scalar int8 ≈ 4× smaller with recall loss in the noise at these dims; binary
≈ 32× and is the right call for CLIP-scale image search specifically.

## Snapshots must not share a disk with the source

Default `snapshots_path` is under `/qdrant/storage` — here an 88%-full root device that also holds
the live data. A backup sharing a device with its source is not a backup. Mount a snapshots path on
the archive drive.

## Provisioner contract (copy this shape)

`pmoves/scripts/provision_qdrant_multimodal.py` is the reference implementation:

- **Idempotent** — second run prints `matches` and exits 0. This is what makes it safe as an init
  container.
- **Exit codes** — 0 ok / 1 auth-or-network / 2 schema mismatch (never auto-drop; print how to
  force it) / 3 unexpected. Matches the cipher sibling's contract.
- **`--self-test`** — upsert a **synthetic unit vector**, query it back, delete by payload filter.
  Synthetic is the point: it proves the collection accepts what the writer sends, on a node whose
  embedder may be down.
- **Dims from the same env the service reads** (`CLIP_EMBED_DIM`, `CLAP_EMBED_DIM`) so a model swap
  moves writer and collection together instead of leaving a mismatch.
- **A Make target AND an init container.** `provision_qdrant_pmoves_chunks_qwen3.py` has neither,
  and its own post-mortem says that is why nothing ever runs it.

Run pattern used (python3 + the Qdrant network, no secret in the shell):

```bash
docker exec -i pmoves-extract-worker-1 python3 - --self-test < pmoves/scripts/provision_qdrant_multimodal.py
```

## Fold-in: nothing to fold here

700 repos and the 540-line fold-in plan contain **zero** qdrant/vector/hi-rag hits. The vector
layer's integration surface is our own code: `Pmoves-cipher/src/pmoves/embedding.ts`,
`hi-rag-gateway-v2/clients/qdrant.py`, and the two provisioning scripts. Say that plainly rather
than inventing a fold target to look productive.
