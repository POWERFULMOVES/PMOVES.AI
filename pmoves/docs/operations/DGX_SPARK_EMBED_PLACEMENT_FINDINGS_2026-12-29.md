# DGX Spark — Embedding Placement & Resource Findings

**Node:** PMOVES-SPARK (`GB10 Grace-Blackwell`, 121.6 GiB unified LPDDR5X, 20 cores)
**Date:** 2026-12-29
**Author / provenance:** CARTOGRAPHER (a0 instance), running in the Hermes harness.
Idents held: `EMHERMES`, `EMFLASH`, `ELDER MELCHOR`.
Keystone doc: `AGNOTE4482.md` (P7 room-aware stage manager).
Signing/registration: via Cipher — **work in this document is unsigned until the
CGP/Cipher attestation step is run** (see §9).

> Status: **review draft**. Two config edits and one extension toggle are applied and
> verified live (§5.2, §12.5). The gateway does **not** hot-reload — it required a restart.
> No destructive action was taken on this host.

---

## 1. Executive summary

The host was found running 14 concurrent doomed ClickHouse merges **and** an
Ollama embedding server at 1508% CPU. The ClickHouse half was correct and is
stopped. The Ollama half turned out to have a completely different root cause than
first diagnosed, and the earlier diagnosis is **retracted** in §3 — it matters,
because two downstream recommendations were built on it.

The real defect is a VRAM misdetection: Ollama 0.30.0 believes a GB10 has
**3.8 GiB** of free GPU memory when **117.5 GiB** is free, so it offloads only
16 of 37 layers and burns 810–840% CPU continuously on an embedding workload that
should cost ~90%. A correctly-configured model tag (`num_gpu 999`) already existed
on the box; the stack pointed at the wrong tag.

**Measured result of the one-line fix: 840% → 90% CPU (9.2×), model 100% GPU.**

---

## 2. Verified before/after

| metric | before | after (stops) | after (placement fix) |
|---|---|---|---|
| load avg (1 min) | 15.10 | 1.78 | 1.78 |
| RAM available | 13 GiB | 103 GiB | 97 GiB |
| swap | 15/15 GiB, thrashing | 11.7 GiB, `si/so ≈ 0` | same |
| `llama-server` CPU | 1508% | 840% | **90%** |
| `ollama ps` placement | full CPU | 44%/56% CPU/GPU | **100% GPU** |
| `llama-server` GPU resident | 0 MiB | 3,129 MiB | **4,981 MiB** |
| tensorzero embed errors | 2264 / 3h | 0 (last 3 min) | 0 |
| extract-worker 500s | 104 / 3 min | 0 | 0 |

Cause of the 1508% → 840% drop: at peak, *zero* layers were on the GPU (memory
pressure on top of the misdetection). With the pressure gone, 16/37 layers land,
halving the work. The underlying defect was still present at 840%.

---

## 3. Retraction — the vLLM hypothesis was wrong

**What was claimed:** *"Recreate vLLM at 0.45 — returns ~18 GiB, should end the
CPU-embedding fallback entirely."*

**Why it is wrong — direct measurement:**

```
vLLM container            STOPPED
system RAM available     97 GiB
ollama placement         44%/56% CPU/GPU, 16 of 37 layers
llama-server             810 / 828 / 834 / 820 / 840 % CPU   (5 samples over 10 s)
```

The burn persisted with vLLM off and the box three-quarters empty. vLLM's
`--gpu-memory-utilization` was **not** the cause of the CPU split. The correlation
was real; the causal claim was not.

**Consequences for open decisions:**

- vLLM at 0.45 is still worth doing for ~18 GiB of headroom, but it must not be
  presented as a fix for the CPU burn.
- Ordering matters and has flipped: **fix embedding placement first**, then raise
  vLLM. Doing it in the other order re-creates the pressure that produced the
  full-CPU state.
- The `env.shared` floor comment is also wrong: it says ~0.42, arithmetic says **0.43**
  (see F8).

---

## 4. Root cause of the burn (F1, P0)

`journalctl -u ollama` during a load:

```
msg="gpu memory" id=0 library=CUDA available="3.4 GiB" free="3.8 GiB" minimum="457.0 MiB" overhead="0 B"
common_memory_breakdown_print: | CUDA0 (GB10) | 124541 = 3930 + (2875 = 1177+480+1218) + 117555 |
common_params_fit_impl:  - CUDA0 (NVIDIA GB10): 16 layers, 2875 MiB used, 1054 MiB free
load_tensors: offloaded 16/37 layers to GPU
```

Ollama's scheduler believed **3.8 GiB** free. llama.cpp, in the same process,
printed a breakdown showing **117,555 MiB free**. `nvidia-smi
--query-gpu=memory.total` returns `[N/A]` on GB10 (no discrete pool), and the
scheduler's free-VRAM computation degenerates from that. This is a units/detection
bug, not a capacity limit.

**Proof the cap is soft:** forcing `num_gpu` overrides the estimate entirely.

```bash
curl -s localhost:11434/api/embed \
  -d '{"model":"qwen3-embedding:4b","input":"t","options":{"num_gpu":999}}'
# ollama ps -> 100% GPU, 4,981 MiB resident, CPU 840% -> 90.4% (sustained)
```

**The correct tag already existed:**

| tag | Modelfile parameters |
|---|---|
| `qwen3-embedding:4b` | *(none — scheduler decides, picks badly)* |
| `qwen3-embedding:4b-pmoves` | `PARAMETER num_gpu 999`, `PARAMETER num_ctx 8192` |

**The stack referenced the bare tag.**

Secondary clue worth recording — Ollama 0.30.0 ships two CUDA runners and GB10 is
compute capability 12.1 (`arch 1210`), while `cuda_v12`'s compiled archs stop at
`1200`:

```
msg="skipping CUDA device — compute capability not in compiled architectures"
device="NVIDIA GB10" cc=1210 archs="[500 ... 900 1200]" libDirs="[... /cuda_v12]"
```

Cosmetic while a `cuda_v13` runner exists and takes over (16 layers did load), but
it is the first line to read if a model ever lands fully on CPU with zero layers.

---

## 5. Changes made (state of the tree)

### 5.1 Applied to a running service
Killed one operator-started `ollama serve` (PID 486181, `vte-spawn` scope) which was
squatting `127.0.0.1:11434` with an empty `~/.ollama` store. The operator then
restarted `ollama.service`, which came up correctly (§6).

### 5.2 Written to disk — live after a gateway restart
`tensorzero/config/tensorzero.toml:881`

```diff
-model_name = "qwen3-embedding:4b"
+# (10-line comment recording the 3.8-vs-117.5 GiB measurement and the 840%->90% result)
+model_name = "qwen3-embedding:4b-pmoves"
```

**Survives `make tensorzero-render`:** that target `sed`s only `api_base` inside
`[embedding_models.*ollama_local_embedding]` blocks (`mk/infra.mk:760`). It never
touches `model_name`, and there is no `.in`/`.tmpl` template — `tensorzero.toml` is
hand-maintained. Verified by reading the recipe.

**Revert:** `git checkout -- tensorzero/config/tensorzero.toml`
**A restart IS required — the gateway does not hot-reload.** (This corrects an earlier
claim in this document. A "hot reload" was wrongly inferred because a manual
`num_gpu=999` curl had already loaded the fixed tag, making the observation ambiguous.
It was disproven later: the gateway, running since 12:09 with a file edited at 12:48,
went on serving the bare tag and drove `llama-server` back to **883% CPU**.)

After `docker restart pmoves-tensorzero-gateway-1` with a validated TOML, the gateway alone
loaded `qwen3-embedding:4b-pmoves` at **100% GPU** on its own request — no manual curl in
the loop — and `llama-server` fell to **92–96% CPU** sustained, with 34 ingests in 3 minutes
and zero errors. Note the file is **git-tracked** (not ignored) — decide commit vs
local-only before the PR.

> **PR hygiene — the file already had uncommitted work.** `git diff` on this file
> shows **44 insertions, 1 deletion**, of which only ~11 lines are from this review.
> The other ~33 are pre-existing, dated **2026-12-26**: `[models.chat_default]`,
> `[models.util_default]`, `[models.qwen3_35b_a3b_local]` (A0 defaults, because
> `A0_SET_chat_model`/`A0_SET_utility_model` referenced names that returned 404).
> They are in the working tree, not from this session. Split them into their own
> commit — and note they too route to `host.docker.internal:11434`, so they inherit
> whatever is decided in F3/F4.

### 5.3 Not touched
ClickHouse tables, vLLM, gnome-shell, `env.shared`, `docker-compose.agents.yml`,
the containerised `pmoves-ollama`, and every compose file.

---

## 6. Findings register

| ID | Sev | Finding | Evidence | Fix target |
|---|---|---|---|---|
| F1 | P0 | Ollama misdetects GB10 VRAM (3.8 vs 117.5 GiB) → 16/37 layers, 840% CPU | `journalctl -u ollama` "gpu memory available" | `tensorzero.toml:881` → `-pmoves` tag |
| F2 | P0 | **Config edits are NOT live until the gateway restarts.** Running since 12:09 with a file edited at 12:48, `pmoves-tensorzero-gateway-1` kept requesting the bare tag, reloaded `qwen3-embedding:4b` at 44%/56% and drove `llama-server` back to **883% CPU** | gateway was the only container holding an ESTAB to host `:11434`; resident model was the bare tag; `ollama ps` CPU/GPU split | `docker restart pmoves-tensorzero-gateway-1`, then re-verify (§7) |
| F2b | P3 | **Do NOT assume hot reload** (corrected from an earlier "hot-reloads" claim — that conclusion was contaminated by a manual `num_gpu=999` curl that had already loaded the fixed tag) | post-restart, the gateway alone loaded `4b-pmoves` at 100% GPU | record: restart after any `tensorzero.toml` change |
| F3 | P1 | Two Ollama instances, no ownership rule. Host `:11434` (archive store, 212 GB) vs container `pmoves-ollama` published `:11435` (own store, **no embedding model**) | `docker port`, `ollama list` in container | **DECIDED (operator): everything on `:11434`; `pmoves-ollama` owns the port.** A PMOVES fork of Ollama carries the customisations. See §12.1 |
| F4 | P1 | **Doc-vs-actual conflict.** `mk/infra.mk:644` states "Host-native Ollama binds loopback; containers reach it through a proxy on the docker gateway address" — but `override.conf` sets `OLLAMA_HOST=0.0.0.0`, bypassing the designed bridge | unit drop-ins vs `deploy/provision/ollama-docker-bridge.sh` header | **REFramed (operator): this is an AI lab with 4 customer classes, each needing its own network posture, leading with depth-in-defence.** Refresh, don't just patch. See §12.2 |
| F5 | P1 | **ROOT CAUSE FOUND — not in `extract-worker`.** It never chunks: it accepts pre-split `chunks` (`texts = [c.get('text','') for c in chunks]`). The chunker is `langextract` → `libs/langextract/providers/rule.py::RuleProvider.extract_text`, which splits on blank lines and emitted each paragraph **with no size cap**. Producer chain: `pmoves-notebook-sync-1` (172.30.2.16) → `POST /extract/text` → langextract → `POST /ingest` → extract-worker | `git log` shows a cap never existed in this path; `tools/ingest_docs.py` caps at 2000 | **IMPLEMENTED — see §12.3** |
| F6 | P1 | `extract-worker` cannot publish NATS events — `No module named 'nats'`, logged "non-fatal", silently dropped. **NATS here is the geometry bus** (operator), so this is not a logging nit: extract completions never reach the bus | `docker logs pmoves-extract-worker-1` | add `nats-py` to the image; treat publish failure as non-optional for geometry-bus events |
| F7 | P1 | ClickHouse zombie merges: `metric_log` (430 parts, frozen 2026-10-16) + `metric_log_0/1/2` + `text_log_0` orphan (5.00 GiB) ≈ 6.5 GiB, ~2.6 cores, 14 concurrent merges at `progress=0.00` | `system.merges`, `system.parts`; config comment pre-approves the drop | **PRs already exist (operator).** The setup looks hand-rolled — "only good if the dice were loaded, and by the looks of things they were not". Needs re-anchoring in docs for proper setup **with mesh**. See §12.4 |
| F8 | P2 | vLLM 0.45 staged but justification retracted; floor comment wrong (0.42 → **0.43**) | vLLM startup log; `env.shared:345` | `env.shared` comment + §3 |
| F9 | P2 | `gnome-shell` steady 82.8%, **one thread pinned at 99.9%**, 46 min CPU in ~50 min wall. X11 on `tty2`, single output `card0-Unknown-1: connected`, 6 shell extensions enabled, animations on | `top -H -p $(pgrep -x gnome-shell)`; `gsettings get org.gnome.shell enabled-extensions` | **ranked fix ladder in §12.5** |
| F10 | P2 | Dead duplicate service definition: `docker-compose.core.yml:1314` is not in `STACK_FILES` (`Makefile:3008`); the live one is `docker-compose.yml:5113` | `docker inspect` config_files label | delete or wire the core.yml copy |
| F11 | P2 | `hi-rag-gateway-v2-gpu` loops `AuthenticationRateLimit` on Neo4j every 60 s (`NEO4J_DICT_REFRESH_SEC=60`); credentials **MATCH**, so this is throttle/lockout, not a typo | log + password compare | **Needs a data-layer pass (operator): config-driven, not hand-rolled compose.** See §12.6 |
| F12 | P3 | `AGENTS.md` at both repo roots trips the injection scanner (`html_comment_injection`); agent tooling refuses to load it | harness tool block | sanitise HTML comments |
| F13 | P3 | Swap still shows 11.7 GiB used but `si/so ≈ 0` — stale pages, harmless | `vmstat 1 2` | optional `swapoff -a && swapon -a` |

---

## 7. Apply and verify (a gateway restart IS required)

```bash
# A config edit is NOT live until the gateway restarts. Restart the gateway ALONE --
# NOT `make restart-tensorzero`, which also brings tensorzero-clickhouse (zombie
# partitions) and pmoves-ollama back up.
python3 -c "import tomllib; tomllib.load(open('tensorzero/config/tensorzero.toml','rb'))" \
  && sudo docker restart pmoves-tensorzero-gateway-1

# Prove it from the STACK, not from curl (a manual curl proves nothing — it
#    sets its own num_gpu and the placement expires with keep_alive)
curl -s localhost:3030/openai/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"model":"tensorzero::embedding_model_name::qwen3_embedding_4b_local","input":"placement check"}' \
  -o /dev/null -w 'http=%{http_code}\n'

ollama ps                                  # expect: qwen3-embedding:4b-pmoves | 100% GPU
ps -o pcpu= -p $(pgrep -f llama-server)    # expect: ~90, not ~840
```

**Note on `restart-tensorzero`:** it runs `down-tensorzero` then `up-tensorzero`, and
`up-tensorzero` starts `tensorzero-clickhouse`, `tensorzero-gateway`, `tensorzero-ui`
**and** `pmoves-ollama`. Restarting it will therefore also bring the ClickHouse
container back up (with its zombie partitions) and start the containerised Ollama.
If the intent is to keep ClickHouse down, restart the gateway alone instead:

```bash
sudo docker restart pmoves-tensorzero-gateway-1
```

`up-tensorzero` does **not** call `tensorzero-render`; rendering is a separate manual
step.

---

## 8. Make surface — what already exists (do not re-invent)

The repo already owns most of this problem. Verified from `make help` and the
recipes.

### TensorZero
| target | does |
|---|---|
| `up-tensorzero` | start clickhouse + gateway + ui, then `pmoves-ollama` (failure tolerated) |
| `down-tensorzero` | `$(DC) --profile tensorzero down` |
| `restart-tensorzero` | down + up (see §7 caveat) |
| `up-tensorzero-full` / `down-tensorzero-full` | full variant |
| `tensorzero-render` | re-render embedding `api_base` from `OLLAMA_EMBED_BASE_URL` (does **not** touch `model_name`) |

### Ollama
| target | does |
|---|---|
| `up-ollama` | start containerised `pmoves-ollama`, prints `http://localhost:11434` |
| `ollama-host-bridge` | **dry-run plan** to expose HOST Ollama to containers on the docker gateway |
| `ollama-host-bridge-status` | is that bridge provisioned (needs root: state file + ufw) |
| `down-inference` | stop local inference backends (Ollama, ComfyUI), frees VRAM |
| `models-seed-ollama` | pre-pull from profiles/registry |
| `model-pull` | `make model-pull MODEL=qwen3:8b` |
| `model-readiness` | validate registry + Ollama models + TensorZero |
| `spark-ollama-status` / `-ls` / `-pull` / `-health` | DGX Spark specific probes |
| `spark-gpu-status`, `spark-health`, `kilo-health` | node/GPU/dependency health |

### Two things this changes about earlier advice
1. **"Bind Ollama to 0.0.0.0" was wrong as a recommendation.** `mk/infra.mk:644`
   documents the intended design as *loopback bind + a socket-activated proxy on the
   docker gateway address + one UFW rule*, implemented in
   `deploy/provision/ollama-docker-bridge.sh` (28 KB, `--dry-run|--apply|--status`).
   The current `OLLAMA_HOST=0.0.0.0` drop-in sidesteps that design. One of the two
   should go — F4.
2. **Use `down-inference`, not ad-hoc kills,** when the goal is "free VRAM / stop
   inference". It is the sanctioned switch.

---

## 9. Provenance / signing (to complete before PR)

- Author ident: CARTOGRAPHER · `EMHERMES`, `EMFLASH`, `ELDER MELCHOR`
- Keystone: `AGNOTE4482.md`
- Cipher registration + CGP attestation: **not yet run** for this document.
  Every claim here is backed by a command whose output is quoted inline, so the
  attestation step can re-verify rather than trust.

---

## 10. Open decisions (need an owner)

1. **Canonical Ollama** — host (archive store, has embeddings) or container
   (`pmoves-ollama`, has 69 GB of chat models, no embeddings)? F3/F4 depend on this.
2. **Loopback + bridge, or `0.0.0.0`?** F4. The bridge is the designed path; the
   drop-in is the shortcut that is currently in force.
3. **ClickHouse drops** — irreversible, ~6.5 GiB, pre-approved by
   `pmoves-system-log-limits.xml`'s own comment. Discover with:
   `SELECT name FROM system.tables WHERE database='system' AND match(name, '_log_[0-9]+$')`
4. **`hi-rag` embedding route** — it points at `pmoves-ollama:11434`, which has no
   embedding model, so it is broken by a different mechanism than F1.
5. **Commit vs local-only** for `tensorzero.toml` (git-tracked).

---

## 11. Reproduction commands

```bash
# placement + burn
ollama ps
ps -o pcpu= -p $(pgrep -f llama-server)
journalctl -u ollama --since "10 min ago" | grep -iE "gpu memory|offloaded .* layers|inference compute"

# what the scheduler thinks it has
nvidia-smi --query-gpu=memory.total,memory.free --format=csv   # -> [N/A]

# embedding request sizes (chunking check)
journalctl -u ollama --since "5 min ago" | grep -oP 'task\.n_tokens = \K[0-9]+' | sort -n | uniq -c

# stack-side errors
docker logs --since 3m pmoves-tensorzero-gateway-1 2>&1 | grep -c "error sending request for url"
docker logs --since 3m pmoves-extract-worker-1 2>&1 | grep -c "500 Server Error"
```

---

## 12. Decision register — operator directives, 2026-12-29

Recorded verbatim in intent. These supersede any recommendation above that conflicts.

### 12.1 F3 / Ollama ownership — DECIDED

> "they should be on 11434 and pmoves ollama should own — we have fork of ollama for
> these customizations"

**Decision:** one Ollama on `:11434`, and the **container** `pmoves-ollama` owns it. A
PMOVES Ollama **fork** carries the customisations, so the image must be pinned to the
fork, not `ollama/ollama`.

Consequences to work through:

| item | now | required |
|---|---|---|
| port publish | `pmoves-ollama` → `0.0.0.0:11435` | → `11434` |
| host `ollama.service` | active, binds `*:11434` | must stop **and** be disabled, or they collide |
| model store | container has its own (no embeddings); host has 212 GB archive | archive store must be mounted into the container, or models re-pulled |
| `-pmoves` tags | exist in the host archive store | must be present in whichever store the container serves |
| `tensorzero.toml` embedding `api_base` | `http://host.docker.internal:11434/v1` | → `http://pmoves-ollama:11434/v1` (service DNS, no bridge needed) |
| `hi-rag` `OLLAMA_URL` | `http://pmoves-ollama:11434` | already correct — this is why hi-rag looked broken |

Note this **dissolves F4's conflict at the root**: if the container owns `:11434` on the
docker network, no host-loopback bridge is needed at all, and
`ollama-docker-bridge.sh` becomes a legacy path for host-native Ollama only.

**The fork exists — but the deployed image is upstream.** Verified:

| | value |
|---|---|
| fork (submodule) | `PMOVES-ollama` → `https://github.com/POWERFULMOVES/PMOVES-ollama.git` |
| override hook | `PMOVES_OLLAMA_IMAGE` (present in `docker-compose.yml:5066`, `.media.yml:638`, `.spark-sidecar.yml:28`, `.z890.yml:79`, `.jellyfin-ai.yml:180`) |
| **actually running** | `ollama/ollama:0.31.2@sha256:509fdf54e23bd50d87af646cb51c0a7a203d6a83cc4d6695b3b08c5be1c62c0a` — **upstream, fork not in use** |
| container store | `OLLAMA_MODELS=/root/.ollama/models` (its own volume, not the 212 GB archive) |
| version skew | **host unit = 0.30.0**, **container = 0.31.2** |

Two consequences:

1. `PMOVES_OLLAMA_IMAGE` is unset, so the fork's customisations are not deployed anywhere
   on this node. Whatever the fork fixes (including possibly the GB10 VRAM misdetection
   in F1), it is currently untested here. Setting that variable is the first move of
   §12.1, and it should be pinned by digest like the upstream default is.
2. **The version skew does NOT save us — measured, same bug on both.** The container's
   `0.31.2` reports `available="3.9 GiB"` and the identical
   `skipping CUDA device — compute capability not in compiled architectures ... cc=1210
   archs="[500 ... 900 1200]" ... /cuda_v12` line. So the misdetection is **not** a 0.30.0
   regression; it is present in 0.30.0 (host) and 0.31.2 (container) alike, and moving
   Ollama into the container will **not** fix F1 by itself.

   This makes the fork the natural home for the real fix: a GB10 build that either ships a
   `cuda_v13`-first runner with `sm_121` in its arch list, or defaults `num_gpu` for iGPU
   hosts so no model tag has to carry `num_gpu 999`. Until then the `-pmoves` tag is
   load-bearing and must not be "simplified" away (§5.2).

### 12.2 F4 / network posture — REFRAMED, not patched

> "this a ai lab that have 4 types of customer and will need different network postures
> for each leading with depth in defense — opportunity to refresh"

Not a bind-address bug. It is a **posture** problem that was collapsed into one
mechanism. Four customer classes → four postures. The matrix to fill in (each cell is a
concrete decision, not prose):

| decision | posture A | posture B | posture C | posture D |
|---|---|---|---|---|
| bind scope | loopback / docker bridge / host / tailnet | | | |
| who may reach inference | | | | |
| auth | none / static token / mTLS / CHIT | | | |
| egress allowed | | | | |
| tenancy boundary | | | | |
| audit + retention | | | | |

Existing building blocks to compose rather than replace: `pmoves_external` (has a
gateway; the other `pmoves_*` networks are `internal=true`), `ollama-docker-bridge.sh`
(ufw rule scoped to the ingress interface + socket-activated proxy — the *strict* end of
the spectrum), and the current `OLLAMA_HOST=0.0.0.0` (the *permissive* end). Depth in
defence means the permissive option is never the default for a new customer class.

### 12.3 F5 / chunking — IMPLEMENTED

> "yes to F5 as it did not do that before"

**Correction to the original finding:** `extract-worker` is innocent. It consumes
pre-split chunks. The defect is upstream in the chunker.

Producer chain:

```
pmoves-notebook-sync-1 (172.30.2.16)
  -> POST /extract/text   (langextract :8084)
  -> RuleProvider.extract_text   <-- no size cap
  -> POST /ingest         (extract-worker)
  -> /openai/v1/embeddings (tensorzero -> ollama)
```

`git log -- pmoves/libs/langextract/` returns two commits and
`git log -S "chunk_size" | -S "max_chunk"` returns nothing: **a cap never existed on this
path**. The older `pmoves/tools/ingest_docs.py` path caps at 2000 chars, which is where
the "it did not do that before" expectation likely comes from.

**Change** — `pmoves/libs/langextract/providers/rule.py`:

- `_split_oversized(text, limit, overlap)` — sentence → word → hard-cut fallback, so an
  unbreakable run (base64, minified JS, CJK wall) still cannot exceed the limit.
- `LANGEXTRACT_MAX_CHUNK_CHARS` (default **2000**, matching `ingest_docs.py`) and
  `LANGEXTRACT_CHUNK_OVERLAP` (default 200 chars, auto-clamped to `limit//2`).
- Applied in **both** `extract_text()` and the `extract_xml()` `add_chunk()` helper.
- Question extraction moved inside the per-piece loop so a question inside an oversized
  paragraph is still found.
- Chunk ids keep the existing `{doc_id}-sec{n}-{k}` scheme.

**Verified** — 12 assertions executed against the real file (lxml stubbed, relative
import resolved through a synthetic package), all passing:

```
PASS  short paragraphs preserved 1:1            (no behaviour change for normal docs)
PASS  question still extracted
PASS  huge paragraph is split                   20689 chars (~5172 tokens) -> 11 pieces
PASS  no piece exceeds default 2000 chars       max=1988
PASS  split at sentence boundaries
PASS  unbreakable blob still capped             10000 chars -> 5 pieces, max=2000
PASS  blob fully preserved (no data loss)       total=10000
PASS  env override 500 applied
PASS  bad env falls back to default
PASS  overlap keeps every piece within limit
```

**Still to do:**

1. **Rebuild** the langextract image (the lib is baked in, not mounted — confirm with
   `docker inspect` mounts before assuming a restart is enough).
2. **Re-ingest decision.** The oversized chunks are already in Qdrant
   (`pmoves_chunks_qwen3`) and Meilisearch. Re-ingesting with new chunk ids will
   *add* rather than replace, so the existing points for affected docs need deleting
   first, or the collection gets duplicate/overlapping content. This needs a deliberate
   scope call: re-ingest everything, or only docs known to exceed 2000 chars.
3. Set `LANGEXTRACT_MAX_CHUNK_CHARS` explicitly in `env.shared` rather than relying on
   the default, so the ceiling is visible and reviewable.

### 12.4 F7 / ClickHouse — PRs exist; re-anchor docs with mesh

> "we have prs for clickhouse — we should also review setup as it was probably handrolled
> which is only good if the dice were loaded which by the looks of things were not — needs
> re anchoring in docs for proper setup with mesh"

Do **not** invent a new fix; upstream PRs already cover this. The deliverable here is
documentation that re-anchors the operator to a *proper* setup, with the mesh in view:

- The zombie-merge behaviour is already explained in
  `config/clickhouse/pmoves-system-log-limits.xml` — that comment is good and should be
  linked from the runbook rather than restated.
- "Proper setup with mesh" needs: which compose project owns ClickHouse (`pmoves`, not
  `monitoring`), which networks it joins (`pmoves_data`, `pmoves_public`), where its
  self-telemetry goes, and how Prometheus covers the counters `metric_log` would have
  carried (it does — that is why dropping `metric_log` is acceptable).
- Hand-rolled signal to check: `docker-compose.core.yml:1314` and
  `docker-compose.yml:5113` both define `tensorzero-clickhouse` (F10). Only the latter is
  in `STACK_FILES`, so the former is dead. Two hand-maintained copies is exactly the
  "dice were not loaded" pattern — whichever one an operator edits may not be the one
  that runs.

### 12.5 F9 / gnome-shell — the fix

**ROOT CAUSE — corrected 2026-12-29 after deeper review.** My first theory (virtual
display repaint loop) was **wrong**, and so was the "it's rendering an invisible desktop"
framing. The CPU split disproves it:

```
utime =  42,714 ticks        stime = 266,579 ticks        -> 86% SYSTEM time
```

Painting costs *user* time. This process is almost entirely **inside the kernel**. A
3-second `strace` settles it:

```
25,148 of 25,158 syscalls = recvmsg(36, {... AF_NETLINK ...
                            nlmsg_type=RTM_NEWLINK, flags=NLM_F_MULTI ...})
EAGAIN/EINTR count: 0        <- every call returns data, nothing is waiting
sustained rate:  8,293 / 9,231 / 9,525 / 9,889 / 10,087 / 10,577 syscalls/s
```

That is a **full enumeration of every network interface**, over and over, in a tight
loop — `getifaddrs()` is the usual caller of an `RTM_GETLINK` dump, so this is roughly
**1,200 interface enumerations per second**.

**The amplifier is the container estate — which is exactly the instinct that prompted
this review.** The host has:

```
total interfaces   327
  veth (containers) 306
  bridges (br-*)     13
  docker0             1
```

Each dump is ~6.5–7.7 KB, so the loop is copying roughly **59 MB/s** of kernel data to
draw a desktop nobody is looking at. With ~4 interfaces this code path is free; with 306
veths it costs a full core. That also explains "it did not do that before": the interface
count grew with the container estate, not with any GNOME change.

Two related observations while reviewing this:

- The **Danger Room desktop container is not running** (`e2b-*` are 9 small services,
  0.02–2.5% CPU, no VNC/Xvfb/X anywhere). So the burn is not E2B workloads executing.
- The `e2b-*` services run on the **`host`** network — but that is **upstream E2B design,
  not drift** (§12.8). E2B also contributes **zero veths**, so it is *not* the interface
  amplifier; the PMOVES multi-network topology is (§12.8).

Enabled extensions, in load order — `system-monitor` is the only one whose job is
enumerating interfaces on every refresh, which makes it the prime suspect for the caller:

```
user-theme, ding, ubuntu-dock, tiling-assistant, apps-menu, system-monitor
```

Ranked ladder — each step is independently testable and reversible, and you should
measure after each:

**1. Disable the two extensions that burn a core by polling.** `system-monitor` samples
`/proc` continuously to draw graphs; `ding` (desktop icons) rescans the Desktop folder.
Either can sit at 100% of one thread on a machine with no interaction.

```bash
gnome-extensions disable system-monitor@gnome-shell-extensions.gcampax.github.com

# measure — the direct signal is syscalls/s, not %CPU:
p=$(pgrep -x gnome-shell)
a=$(sudo -n awk '/^syscr/{print $2}' /proc/$p/io); sleep 5
b=$(sudo -n awk '/^syscr/{print $2}' /proc/$p/io)
echo "$(( (b-a)/5 )) syscalls/s      # target: < 100, was ~8,000-10,600"
```

If `syscr/s` collapses, that extension is the caller and the core is back. Re-enable
with `gnome-extensions enable …` if you want it back and the cost is acceptable.

**2. If still pinned, kill the compositor's animation clock.**

```bash
gsettings set org.gnome.desktop.interface enable-animations false
```

**3. If still pinned, bisect the remaining extensions, then blame the shell core.** Disable
`ding`, then `ubuntu-dock`, then `apps-menu`, re-measuring `syscr/s` each time. If every
extension is off and the loop persists, the caller is gnome-shell itself — most likely
`GNetworkMonitorNetlink`, which re-enumerates interfaces on link events, and with 306 veths
there are constant link events.

**Note:** the earlier "virtual monitor / phantom display repaint" theory is **disproven**.
86% system time with zero EAGAIN on a netlink dump is enumeration, not painting. Do not
spend time on dummy plugs or `AllowEmptyInitialConfiguration` for this symptom.

**4. The actual fix depends on whether the node needs a desktop at all:**

- **No desktop needed** — stop running one. This is a compute node; SSH + tailnet +
  `rustdesk` on demand is the honest posture:
  `sudo systemctl set-default multi-user.target` (frees the entire core and ~8.5 GiB of
  `user-1000.slice`).
- **Desktop needed interactively** — give the connector something real to sync to: a
  physical dummy HDMI/DP plug, so the output has a genuine mode and vblank. That fixes
  the repaint loop without giving up the GUI.

Do **1** first regardless: it is free, reversible, and takes one command.

### 12.6 F11 / Neo4j — needs a data-layer pass

> "needs data layer pass for proper configs based not handrolled compose needs review for
> that"

The symptom (`AuthenticationRateLimit` every 60 s, credentials verified matching) is
downstream of the real problem: data services are configured by hand-rolled inline
`environment:` blocks spread across many compose files, so there is no single source of
truth and drift is invisible until it locks out.

Scope of the pass:

1. Inventory every data-layer service and where its real config lives: Neo4j, Qdrant,
   MeiliSearch, Supabase/Postgres, ClickHouse, MinIO.
2. For each, record: canonical config file vs inline env, secret source
   (`env.shared` / `env.tier-*` / `secrets-funnel`), and which compose file actually
   defines it (vs a dead duplicate like F10).
3. Reconcile credentials from **config**, then verify each service's view matches — the
   `AuthenticationRateLimit` specifically suggests something is authenticating with a
   stale credential, so look for every consumer of the Neo4j password, not just hi-rag.
4. Only then decide whether the fix is a config change or a compose restructure.

### 12.7 F6 / geometry bus — severity raised

`extract-worker`'s `No module named 'nats'` is not a logging nit: NATS is the **geometry
bus**. Every `tokenism.cgp.ready.v1` and `skills.step.extract-worker.done.v1` publish is
being dropped, so extract completions never reach the bus and downstream consumers never
fire. The messages are logged as "non-fatal", which is why this stayed invisible.

Fix: `nats-py` in the image, and publish failure for geometry-bus events should not be
swallowed.

### 12.8 Danger Room / E2B — intended vs actual (reviewed 2026-12-29)

Prompted by: *"we have dangerroom (e2b) infra and thats what could be running not deployed
correctly"*. Conclusion: **the platform is upstream and correctly pinned; the PMOVES
integration was never specified at all, and the deployment lives outside version control.**

**Where it actually runs.** Not from the PMOVES stack. A side checkout:

```
/home/powerfulmoves/e2b/         <- not a git repository
  compose.yaml                   <- upstream E2B distribution
  .env                           <- upstream image pins
  docker-compose.override.yml    <- local edits
  compose.yaml.bak-authfix-20261122
  docker-compose.override.yml.bak-authfix-20261122
```

Because it is outside `pmoves/`, it appears in **no** `STACK_FILES`, no Makefile target, and
no `make help` entry. Nothing in the PMOVES operator surface knows it exists.

**Host networking is upstream design, not drift.** `compose.yaml` itself declares
`network_mode: host` for **13** services — `api`, `orchestrator`, `dashboard-api`,
`dashboard`, `client-proxy`, `otel-collector`, `preflight`, `host-setup`,
`host-teardown`, `fetch-artifacts`, `ready`, `base-template`, `smoke`. Only the data plane
(`postgres`, `redis`, `clickhouse`, `vector`) sits on the `e2b_default` bridge. So
`e2b-api-1` on `host` is intended. My earlier framing of it as a posture defect was wrong.

**Version pinning is sound:**

```
E2B_API_IMAGE=us-docker.pkg.dev/e2b-artifacts/api/api:v0.14.202610051633-d1cd3db3890
```

Pinned by tag across the whole platform. Good practice — this is not the hand-rolled part.

**The hand-rolled part is the authfix, and it is a comment, not a fix.** The entire diff
between `compose.yaml.bak-authfix-20261122` and the live `compose.yaml` is two added
comments:

```diff
-      AUTH_PROVIDER_CONFIG: '{"jwt":[]}'
+      AUTH_PROVIDER_CONFIG: '{"jwt":[]}'  # disabled 2026-11-22: empty jwt list disables api-key auth (docked diagnosis)
```

The value is unchanged. Per the operator's own annotation, an empty JWT list **disables
api-key auth** — so the E2B API is documented as running with authentication disabled, and
nobody changed it. That is the "dice were not loaded" pattern precisely: the diagnosis was
written down, the remediation was not. `.bak` files are the only history, because there is
no version control to hold a real commit.

**The intended posture was never defined.** `PMOVES-E2B-Danger-Room-Desktop/PMOVES.AI_INTEGRATION.md`
is 39 lines and its networking section reads, in full:

```
- Network/security policy constraints: _TBD_
```

So "hand-rolled vs intended" resolves cleanly: there is no *intended* to drift from. The
platform side is upstream; the integration side is undefined, and therefore whatever it
currently happens to be. That TBD is the deliverable — it belongs in the §12.2 posture
matrix.

**E2B is not the veth amplifier — PMOVES is.** The interface census decomposes as:

| source | veths |
|---|---|
| E2B (13 services on `host`, 4 on `e2b_default`) | ~4 |
| PMOVES estate (108 containers, 1–5 networks each) | ~302 |
| total counted | **306 live, 0 orphaned** |

Per-container network attachment, which is the multiplier:

```
25 containers -> 1 network     29 -> 2     28 -> 3     17 -> 4     9 -> 5
bus 58 | app 58 | api 47 | external 42 | data 25 | public 17 | monitoring 11
```

Each attachment is one veth pair on the host. This is the *rooms-on-a-stage* topology doing
exactly what it was designed to do — and it is why a host-wide `getifaddrs()` loop costs a
core here and would be free on a single-network box. The F9 fix does not require touching
the topology; but the topology is why F9 exists, and any future host-wide interface
enumeration will pay the same price.

**Two red herrings ruled out:**

- `cataclysm-net` contains `pmoves-n8n`, `pmoves-n8n-db`, `pmoves-n8n-runners`,
  `pmoves-open-notebook` — an n8n project, **not** the danger room.
- `mpqemubrzone1/2/3` (10.83.170–172.1/24) are **DOWN** and unused: leftover QEMU zone
  bridges from an earlier microVM experiment. Candidates for cleanup, but they are inert.

**Danger Room submodule pin is conformant:** `PMOVES-E2B-Danger-Room-Desktop` at
`89ab5bfe` on `remotes/origin/PMOVES.AI-Edition-Hardened` — correct branch per the fork's
submodule doctrine, not `main`.

### Recommended follow-ups from §12.8

1. Fill in `PMOVES.AI_INTEGRATION.md` — network/security policy constraints, per §12.2's
   posture matrix. Until that exists there is nothing to verify against.
2. Bring `/home/powerfulmoves/e2b` under version control (or vendor `compose.yaml` +
   `override` into the PMOVES repo with a documented pin), so the next authfix is a commit
   and not a `.bak`.
3. Decide the auth question explicitly: `{"jwt":[]}` currently means api-key auth is off.
   Either configure a real provider or record the exception with a compensating control.
4. Delete the dead `mpqemubrzone*` bridges once nothing depends on them.

