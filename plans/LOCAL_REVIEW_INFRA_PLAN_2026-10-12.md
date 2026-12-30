# Local-Model Review Infra Plan — Spark + Knuckles — 2026-10-12

> [!NOTE]
> **2026-12-20 Reconciliation & Policy Scrub:**
> 1. **Tailnet hygiene:** Raw Tailscale IPs and MagicDNS domain literals have been replaced with `${TS_SPARK}` and `${TS_B850}` placeholders (`make -C pmoves fleet-status` is the Known Road; committed docs never carry tailnet topology literals).
> 2. **CI & Review Integration:** Rather than introducing a standalone `.github/workflows/local-review.yml`, local Spark/Knuckles coding endpoints power the `spark-local` leg of the shipped fleet review fallback chain (`kilo -> spark-local (if online) -> kilo-alternate`, PR `#3169`), the Hermes Review Output Contract (`#3386`), and the adopted `hermes-pmoves-pr-review` / `pr-monitor` skills (`.claude/skills/`, `#3599`) ahead of guarded closeout (`pmoves/docs/operations/PR_CLOSEOUT.md`, `#3595`).
> 3. **SPARK roster update (measured 2026-12-20):** `pmoves-spark` now serves 19 Ollama models including `qwen3-coder:30b`, `qwen2.5-coder:32b`, `qwen3.5:35b-a3b-q8_0`, `gemma4:26b`, and `nemotron-3-super:120b`. Knuckles (`pmoves-b850-ai-top`) RDNA4 `llama-server` deployment (`Lane B`) remains an active hardware layup.

**Status:** PARTIALLY DELIVERED (`#3169`, `#3386`, `#3599`, SPARK models live) — Lane B Knuckles RDNA4 `llama-server` & `spark-local` calibration remain open
**Goal:** coding-plan and PR review served by LOCAL models on Spark (`pmoves-spark`) and Knuckles (`pmoves-b850-ai-top`) — feeding `#3169`'s `spark-local` fallback leg and `#3599` local review skills with zero API burn (operator directive 2026-10-12).
**Lane owner:** a0-sidecar (multi-lane baton layup) · **Reviewer gate:** operator → then Three-Body via `PR_CLOSEOUT.md`.

## 1. Measured node state (probed read-only 2026-10-12 12:45 EDT)

### Spark — PMOVES-SPARK (`${TS_SPARK}`, runner label `spark`)

| Item | Measured |
|---|---|
| Ollama service | **active** |
| GPU | NVIDIA GB10, 128GB unified memory |
| Archive mount | **HEALTHY** — /dev/sdb 3.6T, 10% used (10-09 I/O event resolved at mount level) |
| Serving roster (api/tags) | qwen3-embedding:4b, qwen3-embedding:8b ONLY |
| Manifest store on disk | ALSO shows gemma4, hermes3, kimi-k2.6, nemotron-3-super, llama3.2 → **roster/store mismatch: non-embedding blobs damaged by the 10-09 I/O error, dropped from roster** |
| Root disk | 78% used, 196G free (enough for P0 pulls) |
| CI runner | `runs-on: spark` proven (clm-eval-spark.yml); actions-runner + actions-runner-spark on node (10-07 register row) |
| Deploy script | `scripts/spark_deploy_models.sh` — P0: `qwen3.5:35b-a3b-q4_K_M` (~20GB), `qwen2.5-coder:32b` (~19GB) |

### Knuckles — PMOVES-B850-AI-TOP (`${TS_B850}`)

| Item | Measured |
|---|---|
| SSH | pmoves@ works (passwordless, verified this session) |
| PMOVES stack | tensorzero-ui/gateway/clickhouse, cipher, nats, neo4j — all Up healthy |
| llama.cpp | build tree `/opt/llama.cpp-rdna4` exists; **no llama-server containers, no GGUFs found, haproxy inactive** |
| Ports | 8000/8080/8081 listening **loopback-only**; :8081 answers 404 HTML (not llama.cpp) — external review traffic impossible today |
| Deploy script | `scripts/pmoves-b850-ai-top.sh` ready — Gemma 4 31B Q4_K_M (~18GB) primary, dual R9700 64GB VRAM, HAProxy :8000 TLS |

**Verdict:** Spark = one model-pull away from being the review brain. Knuckles = one deployment away (script exists, never executed). Neither serves a coding model today.

## 2. Lane A — Spark review brain (first, fastest path)

1. **Roster repair:** `ollama pull qwen2.5-coder:32b` then `qwen3.5:35b-a3b-q4_K_M` (P0 per spark_deploy_models.sh). Do NOT trust the damaged manifests — pull fresh; delete broken entries after verify.
2. **Verify:** api/tags shows both; `/api/generate` smoke on qwen2.5-coder with a trivial review prompt; `/v1/embeddings` re-probe.
3. **Expose:** tailscale serve `/ollama` already proven ON (10-07 lane) — re-verify from sidecar; review consumers hit `https://${TS_SPARK_FQDN}/ollama/v1` (OpenAI-compatible, MagicDNS resolved via environment).
4. **CI & skill wiring:** wire into the existing fleet review fallback chain (`kilo -> spark-local (if online) -> kilo-alternate`, `#3169`) and `.claude/skills/hermes-pmoves-pr-review` (`#3386`, `#3599`); on-node `runs-on: spark` steps call `http://127.0.0.1:11434` directly (no tailnet hop in CI). Output posts structured review verdicts per `#3386`. **Zero API tokens anywhere.**
5. **Fallback ladder:** qwen2.5-coder:32b (primary) → gemma4 roster repair → nemotron-3-super (on disk, pull if blobs bad). Circuit breaker: 2 failed pulls on one model → skip to next in ladder, log, continue.

## 3. Lane B — Knuckles review node (parallel, second capacity)

1. Execute `pmoves-b850-ai-top.sh` as designed (Gemma 4 31B Q4_K_M, dual R9700, llama.cpp HIP containers).
2. **Bind fix:** HAProxy :8000 must listen on the node's tailnet interface (`${TS_B850}`), not loopback — the measured loopback-only bind is why nothing external can reach it. Edit haproxy frontend `bind` before service start (never bind `0.0.0.0`, preserving `#3518`/`#3522` silent-bind rules).
3. **Verify:** from sidecar, `https://${TS_B850}:8000/v1/models` returns JSON (llama.cpp OpenAI-compat), then one real review completion.
4. **Register:** add `runs-on: knuckles` runner (or reuse the kimi harness lane's existing runner if present) + wire Knuckles as secondary local endpoint in the `#3169` review fallback chain.

## 4. Review workflow design (both lanes)

- Trigger: PR opened/synchronize, label-gated first (`local-review` label) to control runner burn, then expand.
- Context assembly: `git diff origin/main...HEAD` + PR body — **coding-plan review prompt**: correctness risks, missing Testing section, Known Roads violations (raw docker/tailscale commands), secrets-in-diff check.
- Model call: OpenAI-compatible chat completion against localhost endpoint (spark: :11434 ollama; knuckles: :8000 haproxy→llama.cpp).
- Output: structured verdict (APPROVE / CHANGES-REQUIRED / QUESTION) + findings list, posted as review comment tagged `[local-review:<model>]`.
- Governance: **Control-body assist only** — never approves merges; Three-Body review still gates. Signed review comments (CHIT) once a runner signing card exists (follow-up).
- Fail-open + fall-through: endpoint down or empty review → post `[local-review: SKIPPED — <node> unreachable]` (loud, distinct state, exit 0) and **fall through to the next configured reviewer** (knuckles → secondary model → hosted reviewer). 'No reviewer available' must be a distinct loud state, never a pass. Review infrastructure must never block merges.
- **Registry compliance (repo rule):** no hardcoded models or host endpoints in the workflow — model + endpoint resolve from the model registry (`pmoves/config/models.yaml` surface / `model-registry-1` service); workflow reads a `review_model` input via the registry, defaults resolved at run time. *(2026-10-14 drift-audit fix: was `model_registry.yaml` — file doesn't exist, real surface is `models.yaml`.)*

## 5. KiloClaw tie-in

Self-hosted OpenClaw (KILOCLAW_RECOVERY_PLAN Lane 2) points its model config at these same local endpoints for utility tasks — the claw's coding-plan drafting gets reviewed by Spark/Knuckles locally. Hosted-claw credit drain drops to zero for internal review traffic.

## 6. Sequencing

1. ~~A1 roster repair (pulls ~40GB total, ~30-60 min)~~ — **DONE on SPARK** (`qwen3-coder:30b`, `qwen2.5-coder:32b`, `qwen3.5:35b-a3b-q8_0`, `gemma4:26b`, `nemotron-3-super:120b` verified in `/api/tags` 2026-12-20)
2. A2/A3 verify + Tailscale serve `/ollama` re-check (minutes)
3. A4 connect `spark-local` in `#3169` fleet-review fallback chain + `#3599` `hermes-pmoves-pr-review` calibration
4. B1-B3 Knuckles RDNA4 deployment (`pmoves-b850-ai-top.sh`, HIP build + 18GB pull) — parallel hardware layup, don't block Lane A
5. Sign-trail after each lane delivery

## 7. Success criteria

- [x] Spark serves `qwen2.5-coder:32b` / `qwen3-coder:30b` (roster repaired, verified 2026-12-20)
- [ ] `#3169` `spark-local` leg + `#3599` review skill post a `#3386`-compliant `[local-review:*]` verdict on a test PR, zero API calls
- [ ] Knuckles HAProxy answers `/v1/models` on `${TS_B850}:8000` over tailnet with Gemma 4 31B listed
- [ ] Fail-open proven: stop ollama on spark → PR review step SKIPPED, merge flow unaffected (`PR_CLOSEOUT.md` still gates)
- [ ] Register rows CLAIM/RELEASE per lane; CHIT trail signed

## 8. Open items

1. Damaged-blob cleanup policy on Spark (default: pull-over, delete after verify)
2. Knuckles runner registration (new self-hosted runner vs reuse kimi-harness runner)
3. Review prompt calibration set — use PRs #3263/#3255/#3317 (already Control-reviewed, ground-truth labels exist)
4. Jetsons: out of scope for review lane (RAM-bound); lightweight browser tier per fleet plan only
