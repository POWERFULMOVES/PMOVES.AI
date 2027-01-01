# Qdrant: what we actually run, what the settings do, and what to change

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** measured review + retraction of one premise
**Operator, verbatim:** *"after cross reference with respective docs we forked qdrant and should review settings to fully leverage we started with shim compose before full fork submodule work so is opportunity to properly setup as well as leverage foldin repos"*

---

## 0. Correction first: there is no Qdrant fork

Before reviewing settings against a fork, the fork has to exist. It does not.

```
  gh repo list POWERFULMOVES --limit 700   -> 700 repos, 12 private
  any repo name containing "qdrant"        -> NONE (public or private)
  .gitmodules                              -> no qdrant entry
  note.md (213 GitHub URLs)                -> zero qdrant mentions
  fold-in plan (540 lines)                 -> zero qdrant/vector/hi-rag mentions
  docker inspect pmoves-qdrant-1           -> image=qdrant/qdrant:v1.16.0  (upstream, by tag)
```

The one doc line that reads like a fork is `pmoves/docs/plans/CIPHER_NODE_CAPACITY_PROFILES_2026-10-11.md:62`:

```
| named vectors + payload fields | `Pmoves-cipher` fork (`embedding.ts`, Qdrant provisioning) | submodule PR, then gitlink bump |
```

That is a row about the **`Pmoves-cipher` fork's Qdrant integration** — named vectors, payload fields, the provisioning script — not a fork of Qdrant. Those are ours and they are real. Qdrant itself is stock upstream.

**Consequence, and it changes the plan:** "full fork submodule work" has no upstream to point at. There is no fork branch to rebase, no patches to carry, no submodule to bump. What remains of the intent — *stop running this from a shim compose stanza and configure it properly* — is entirely achievable without a fork, and is more durable than one, because nothing has to be re-based when Qdrant releases.

## 1. What is actually running

```
  image            qdrant/qdrant:v1.16.0        tag-pinned, NOT digest-pinned
  volumes          pmoves_qdrant-data -> /qdrant/storage      (named volume, on ROOT)
  config           /qdrant/config/config.yaml as shipped — no override mounted
  env              QDRANT__SERVICE__API_KEY only
  storage          61 MB
  root disk        764G used / 106G free / 88%
  archive disk     3.0T free   (holds vLLM weights + the multimodal weights volume source)
  networks         pmoves_data · pmoves_api · pmoves_bus · pmoves_public
  caps             cap_drop ALL, +NET_BIND_SERVICE +CHOWN +SETGID, no-new-privileges
  stop_grace       30s  (Segment flush)
```

The hardening here is good and was clearly done deliberately. What is missing is *tuning*: every collection-level setting is Qdrant's default.

## 2. Every collection, every setting, measured

| | `pmoves_cipher_memory` | `pmoves_chunks_qwen3` | `pmoves_images_clip` | `pmoves_audio_clap` |
|---|---|---|---|---|
| points | 112 | 1,035 | 0 | 0 |
| vectors | `{dense: 2560 Cosine}` | 2560 Cosine (unnamed) | `{dense: 768 Cosine}` | `{dense: 512 Cosine}` |
| sparse | `{bm25: idf}` | none | none | none |
| **payload indexes** | **0** | **0** | **0** | **0** |
| hnsw | m=16 · ef_construct=100 · full_scan=10000 · on_disk=false | same | same | same |
| optimizer | memmap=null · indexing=10000 | same | same | same |
| quantization | **none** | **none** | **none** | **none** |
| shard / repl | 1 / 1 | 1 / 1 | 1 / 1 | 1 / 1 |
| on_disk_payload | true | true | true | true |

The two multimodal collections were created by `provision_qdrant_multimodal.py` this session and are already verified by round-trip.

## 3. What to change, in order of what it buys

**1. Payload indexes — the only one that is a defect rather than a tuning choice.**
Both 2560-d collections have zero. Cipher filters by `agentId` and `memoryId` on *every* search and delete (`embedding.ts::search/deleteVector` construct a payload filter each time). With 112 points that is invisible; it is a full payload scan per query once the corpus is real. Qdrant builds no index automatically — it must be requested:

```
  PUT /collections/pmoves_cipher_memory/index  {"field_name": "agentId",  "field_schema": "keyword"}
  PUT /collections/pmoves_cipher_memory/index  {"field_name": "memoryId", "field_schema": "keyword"}
```

`pmoves_chunks_qwen3` needs the same treatment for whatever hi-rag filters on (source, doc id, modality), which should be read from `hi-rag-gateway-v2/clients/qdrant.py` before guessing.

This belongs inside the provisioners, not as a manual step — a collection that is correct on creation and unindexed in practice is the same failure shape as the clip/clap services: present, healthy, not doing its job.

**2. Pin by digest, not tag.** `v1.16.0` can be re-pushed. Every other pinned artifact in this repo uses a digest; this one does not.

**3. Disable telemetry explicitly.** The shipped `config.yaml` carries `telemetry_disabled`; we mount no override, so we are on whatever the image default is. Sovereignty rule: state it.

**4. Quantization when the corpora grow.** Scalar int8 is ~4× smaller with recall loss in the noise for these dims; binary is ~32× and is the right call for CLIP-scale image search specifically (that is what it was designed for). Not worth doing at 61 MB — worth knowing it is the lever when RAM becomes the constraint, and it must be set at creation, i.e. the provisioner is where it goes.

**5. Snapshots off root.** There is no snapshot mount, so `POST /collections/{c}/snapshots` writes into `/qdrant/storage` — on the same 88%-full root disk that holds the live data. A backup that shares a device with its source is not a backup. Mount a snapshots volume on the archive (3.0T free) as `snapshots_path`.

**6. HNSW per collection, not per default.** `ef_construct=100` is conservative for 2560-d; 200 costs build time and buys recall. `full_scan_threshold=10000` means collections under 10k points skip the index entirely — correct today (`pmoves_chunks_qwen3` at 1,035 rows is doing brute force, by design), and it should be revisited only when the row counts say so.

**7. Do NOT add replication or shards.** Single node, single writer. `shard_number=1, replication_factor=1` is right and setting them higher would only add overhead.

## 4. What "proper setup instead of shim compose" means here

Since there is no fork, the durable version of that intent is four things, three of which are cheap:

```
  1  a mounted config (pmoves/config/qdrant/config.yaml) holding what we actually decided:
     telemetry_disabled, storage optimizers, snapshots_path, max_request_size_mb
     — versioned in-repo instead of relying on image defaults  [not done]
  2  digest pin on the image                                    [not done]
  3  provisioners reachable from a Known Road: Make targets AND an init container,
     because a script without one is exactly what the sibling's own post-mortem blames
     for provision_qdrant_pmoves_chunks_qwen3.py never running   [DONE for multimodal]
  4  payload indexes created with the collection, not later      [not done — see §3.1]
```

## 5. Fold-in repos: there is nothing to fold for Qdrant

Checked twice, deliberately: 700 repos scanned for a name match, and the 540-line fold-in plan grepped for `qdrant | vector store | hi-rag | hirag` with zero hits. The vector layer's integration surface in this estate is **our own code** — `Pmoves-cipher`'s `embedding.ts`, `hi-rag-gateway-v2/clients/qdrant.py`, and the provisioning scripts. "Leverage fold-in repos" has no target here; the leverage is configuration and the three client-side files above.

That is worth saying plainly rather than inventing a fold target to look productive.

## 6. What was done this session

```
  pmoves/scripts/provision_qdrant_multimodal.py   NEW   both collections, idempotent,
                                                        exit-code contract 0/1/2/3,
                                                        --self-test round trip
  pmoves/Makefile                                 qdrant-provision-multimodal
                                                  qdrant-verify-multimodal
  live store                                      4 collections, verified:
                                                    pmoves_images_clip   768d  (created, self-tested)
                                                    pmoves_audio_clap    512d  (created, self-tested)
                                                    pmoves_cipher_memory 2560d (untouched)
                                                    pmoves_chunks_qwen3  2560d (untouched)
```

Second run is a no-op (`matches`, exit 0), which is the property that makes it safe in an init container.

## Provenance

Operator directive 2026-12-31. Measured: `gh repo list --limit 700` (700 repos, 12 private, 0 qdrant); `.gitmodules`; `note.md`; the 540-line fold-in plan; `docker inspect pmoves-qdrant-1`; `GET /collections` and `GET /collections/{c}` for all four collections (payload_schema, hnsw_config, optimizer_config, quantization_config, params); `du -sh /qdrant/storage` = 61 MB; `df` on root and archive; `CIPHER_NODE_CAPACITY_PROFILES_2026-10-11.md:62` for the "fork" wording. Provisioner run live inside `pmoves-extract-worker-1` (python3 + `pmoves_data`) — created both collections, round-tripped both probes, second run a no-op. Attested by `spark-keel`, card `…0058`.

---

## UPDATE (2026-12-31, later the same day)

§6 recorded the provisioner and the two collections. Confirmed live and idempotent: the store
holds four collections (`pmoves_cipher_memory` 2560, `pmoves_chunks_qwen3` 2560,
`pmoves_images_clip` 768, `pmoves_audio_clap` 512), both multimodal ones created and round-tripped
by `provision_qdrant_multimodal.py`, and a second run is a clean no-op.

§3's ordering is unchanged and none of it is done yet — the payload indexes remain the one
**defect** rather than tuning choice, followed by the digest pin, explicit telemetry, and a
snapshots volume that does not share a device with the live data.
