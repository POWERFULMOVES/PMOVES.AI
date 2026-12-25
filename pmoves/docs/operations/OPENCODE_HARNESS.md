# OpenCode V2 Harness — PMOVES Session Bootstrap

> Status: **canonical** for the V2 wiring (2026-12-21). Owner lane: `feat/opencode-bootstrap-deps-and-suit`, stacked on #3588 (the `spark-opencode` identity and launcher family).
> Scope: what OpenCode **V2** (v2.6.5 measured on PMOVES-SPARK) reads natively, where PMOVES overlays onto it, how a SPARK session bootstraps itself, and what was measured versus declared. The V1-era reference files (`pmoves/configs/claws/opencode-*.json`) are not a launch config (TAC_HARNESS_OVERLAY_MAP.md, the Kilo/OpenCode row).

## TL;DR

An OpenCode V2 session opened in this repo reads `.opencode/opencode.jsonc` by itself -- no `--config` flag, no `OPENCODE_CONFIG` (#3588 measured both). That one file now carries the four overlay layers the harness map allows:

| Layer | Where | Source of truth |
|---|---|---|
| identity | bound by the launcher, not by a file: `opencode-pmoves-spark.sh` → `pm_node_identity` (harness `opencode` → `opencode_spark`, cipher id `spark-opencode`) | `pmoves/config/node-vocabulary.yaml`, `agent_registry.yaml` (#3588) |
| env | `{env:NAME}` substitution at config load; the launcher loads `env.shared` and binds the per-agent cipher token | `pmoves/scripts/pm-node-identity.sh`, `pm-cipher-token-bind.sh` (#3588) |
| MCP roster | `.opencode/opencode.jsonc` → `mcp.servers`, **generated** from `pmoves/config/mcp_inventory.json` | the generator's default `--client opencode` |
| routing | `providers.tensorzero` registered (gateway path); `model` pinned to the interactive serving path (`ollama/qwen3-coder:30b`) | the suits' `serving:` blocks, `pmoves/config/provider_catalog.yaml`, `pmoves/tensorzero/config/tensorzero.toml` |

`make -C pmoves opencode-bootstrap-check` reports, read-only, whether THIS session can use all of it.

## What OpenCode V2 reads (native surfaces, read 2026-12-21)

| Surface | Fact | Source |
|---|---|---|
| Config files | global `~/.config/opencode/opencode.json(c)`; project `opencode.json(c)` or `.opencode/opencode.jsonc`, searched from the cwd to the filesystem root; a `.opencode` file overrides a direct one in the same tree | https://opencode.ai/docs/config |
| Variables | `{env:NAME}` and `{file:path}` inside JSON strings; an unset variable becomes an empty string | https://opencode.ai/docs/config |
| MCP | `mcp.servers.<name>`; `type: "local"` (`command[]`, `cwd`, `environment`) or `type: "remote"` (`url`, `headers`, `oauth: false`), remote = Streamable HTTP; "V2 does not place server names directly under `mcp`" | https://opencode.ai/docs/mcp-servers |
| Providers | `providers.<id>` with `package: "@opencode/ai/providers/openai-compatible"`, `settings.baseURL`, explicit `models` or `discovery`; Ollama at `127.0.0.1:11434` is discovered natively as `ollama/<tag>` | https://opencode.ai/docs/providers, /docs/models |
| Skills | Global `~/.config/opencode/skills`; global compatibility `~/.claude/skills`, `~/.agents/skills`; project `.opencode/skills`; project compatibility `.claude/skills`, `.agents/skills` (cwd up to root); extra `skills: [...]` entries | https://opencode.ai/docs/skills |
| Agents | `.opencode/agents/<name>.md` with frontmatter `description`, `mode`, `model`, `permissions` (`edit` covers edit/write/patch) | https://opencode.ai/docs/agents |
| Plugins | `.opencode/plugins/` auto-load; `plugins` array; `<global-config>/plugins` | https://opencode.ai/docs/build/plugins, /docs/cli/plugins |
| Project instructions | `AGENTS.md` loads natively; `instructions: [...]` adds more | https://opencode.ai/docs/config |

Plugins are **not** wired by this lane (a PMOVES-owned plugin package is its own repo; see G1). Identity therefore still arrives through the launcher, as for every non-Claude harness.

## What this wiring adds

| Surface | Change |
|---|---|
| `pmoves/tools/mcp_config_generator.py` | `opencode` client renders **V2** (`mcp.servers`, `{env:NAME}`) to `.opencode/opencode.jsonc`; the V1 `mcpServers` render is behind `--opencode-v1` / `opencode_v1=True` (used by `bootstrap_opencode.py` and `bootstrap_openclaw_scopes.py`) |
| `pmoves/config/mcp_inventory.json` | `client_transport` / `client_url` (per-client, like `client_args`): `agent-zero` declares its Streamable-HTTP form `/mcp/t-${AGENT_ZERO_MCP_TOKEN}/http` (the path `PMOVES-Agent-Zero/helpers/mcp_server.py:321` declares, mounted at `/mcp` by `helpers/ui_server.py:242`); `pmoves-cipher-local` and `pmoves-hirag-mcp` allow `opencode`; seven process-spawning entries are `disabled_clients: ["opencode"]` (below) |
| `.opencode/opencode.jsonc` | `mcp.servers` (generated) + `providers.tensorzero` + `model` |
| `pmoves/tools/opencode_bootstrap_check.py` | the read-only check; `make -C pmoves opencode-bootstrap-check` |
| `pmoves/configs/model-suits/qwen3-coder-30b.yaml` | new: the interactive suit (already the fleet's declared local coding model; it had no suit) with its `serving:` paths and an unmeasured `fit_verdict` |
| `pmoves/configs/model-suits/nemotron-3-super.yaml` | a `serving:` block (placement **offline**) and an unmeasured `fit_verdict`; no `fit.opencode` observation |
| `pmoves/configs/agent-profiles/opencode_spark.yaml` | the SPARK identity's agent profile: node affinity, the interactive suit, the offline suit |
| `pmoves/tests/data/kong_route_identity.json` | regenerated for the new suit (24 → 25; 0 changed, 0 removed) |
| `.opencode/agents/`, `.opencode/README.md` | Three-Body delivery / control / memory as V2 agents; claim → sign → release |
| `.gitignore` | `.opencode/` narrowed to `.opencode/*` with `opencode.jsonc`, `agents/`, `README.md` re-included |

## The suit is a serving path

A model suit for a harness is three things together: the **provider surface** OpenCode calls, the **server** behind it, and the **model**. A pulled Ollama tag is none of them. Each suit carries its paths under `serving:` with what is measured and what is not; both suits' two-part fit verdict is **unmeasured** and recorded as such.

### Chosen for OpenCode sessions on SPARK (2026-12-21, read-only)

**Provider surface:** OpenCode's built-in `ollama` provider (OpenAI-compatible `http://127.0.0.1:11434/v1`, auto-discovered as `ollama/<tag>`). **Server:** Ollama 0.30.0, native on the node. **Model:** `qwen3-coder:30b` (suit `qwen3-coder-30b`, 18.6 GB). The TensorZero route is registered beside it for observability (`tensorzero::model_name::qwen3_coder_30b_local`), and is not the default.

Why this path and not another, in order of what the node can actually do today:

| Candidate | Provider surface | Server | Model | Measured on this node | Unmeasured |
|---|---|---|---|---|---|
| **A. Ollama direct** *(chosen, default)* | built-in `ollama` provider | Ollama 0.30.0 | `qwen3-coder:30b` | tag pulled, 18.6 GB, Q4_K_M, 30.5B params; declares context 262144; Ollama answers on `localhost:11434` and `pmoves-spark:11434`; 17.3 GiB < 32.4 GiB `MemAvailable`, so it can co-reside with the stack | both fit halves; the context Ollama allocates at run time; tokens/s; KV size |
| A′. Ollama direct, heavyweight | built-in `ollama` provider | Ollama 0.30.0 | `nemotron-3-super:120b` | tag pulled, 86.8 GB, Q4_K_M, 123.6B params; **cannot co-reside**: 80.9 GiB of weights against 32.4 GiB available (11 GiB already in swap; the operator's lighter figure was ~66 GiB) | whether it loads with the stack quiesced; both fit halves -- **offline work only** |
| B. TensorZero route | `providers.tensorzero` → `http://localhost:3030/openai/v1` | TensorZero 2026.1.8 → `ollama_local` / `ollama_spark` at `host.docker.internal:11434/v1` / `pmoves-spark:11434/v1` | `qwen3_coder_30b_local`, `ollama_spark_nemotron3_super_120b_nvfp4` (both declared in `tensorzero.toml`) | gateway `/health` 200; `/openai/v1/chat/completions` is a route (405 on GET); the same Ollama, so the same size limit | whether the gateway accepts either id (no inference call); both fit halves through the gateway |
| C. OpenCode provider plugin | a PMOVES provider package (`providers.<id>.package`) built from the `PMOVES-opencode-ai-sdk-provider` shape (`src/index.ts`: a `ProviderV4` whose `chat()` is OpenAI Chat via `@ai-sdk/openai-compatible`; `createOpenCode({apiKey, baseURL, headers, fetch, sessionId})`) | any | any | the shape exists upstream | the package is not written. **Not needed** for OpenAI-compatible routes: the built-in `@opencode/ai/providers/openai-compatible` already is that. It buys something only for a Claude-shaped `/v1/messages` (`Pmoves-vllm-agentic-api`) or PMOVES routing/telemetry in the request path |
| D. vLLM | an OpenAI-compatible provider at the vLLM `/v1` (built-in package, or the plugin above) | vLLM. **`nemotron-3-super` has an NVIDIA-validated DGX Spark recipe** ([recipe.yaml](https://raw.githubusercontent.com/NVIDIA/local-ai-inference-recipes/main/models/nvidia/nemotron-3-super-120b-a12b/dgx-spark/linux/vllm/recipe.yaml), read 2026-12-22: status optimized, validated 2026-10-14, NVFP4, vLLM 0.31.0, concurrency 8, `min_vidmem_gb: 128`, `--gpu-memory-utilization 0.8`, image `vllm/vllm-openai:v0.31.0` whose Docker Hub digest equals the `runtime_revision` in NVIDIA's `performance.yaml`; arm64 published). **`qwen3-coder:30b` has none** -- not in `Pmoves-vllm-recipes@53d2e913e0ab`, nor in NVIDIA's repository (`models/qwen`: qwen3.5-9b, qwen3.6-27b, qwen3.6-35b-a3b, qwen3.8-27b, qwen3.8-flash-next, qwen4-35b-a3b). The playbook pin `nvcr.io/nvidia/vllm:26.10.pre1-py3@sha256:cb38bbef…39b929` belongs to the `nvidia/Qwen3.8-27B-NVFP4` recipe | no vLLM listener (8131 is `NATS_EVENT_BUS_PORT`; 8000/8083/8100 are other services); no vLLM image on the node | everything on this node: image, checkpoint, a registered port, serve, both fit halves. For nemotron in this form also unmeasured: **whether it fits beside the running stack** (the recipe declares 128 GB and 0.8 utilization, about 97 GiB of 121.6 GiB, against ~33 GiB free) |

Nemotron is therefore **reserved for offline work on the Ollama path** (stack quiesced, batch and scheduled lanes), reachable as `ollama/nemotron-3-super:120b` or through the gateway key; neither is the session default. That verdict stands on the measured memory numbers for the 86.8 GB Q4_K_M GGUF. **Under vLLM with NVIDIA's validated NVFP4 recipe it is a candidate**, and whether it fits beside the running stack in that form is unmeasured.

Correction, 2026-12-22 (control review): an earlier revision said this model was not NVIDIA-validated on Spark. That read the playbook tab (which lists Nemotron 3 Super under Station) and the recipes mirror's vendor pages; NVIDIA's own recipe repository validates it on DGX Spark. The mirror does carry `models/nvidia/NVIDIA-Nemotron-3-Super-120B-A12B-BF16.yaml` (BF16), not this recipe.

### The two-part fit verdict (applied; result: unmeasured)

Protocol (G2, `/tmp/opencode/opencode-agint/g2-vllm-inference.md` §5; operator note on `Pmoves-lm-evaluation-harness`: "suit fit for model, model fit for suit"):

- **A -- harness fits the model.** `lm-eval@0.4.13` with `--model local-chat-completions` against the **same OpenAI endpoint the harness uses** (`--apply_chat_template --fewshot_as_multiturn`, `--max_length` ≤ the server's and the suit's context). Checks: the `/v1/models` id equals the suit's `model_name`; a canary task scores above chance; the tool-call probe returns `finish_reason: tool_calls`; the reasoning parser splits. A harness failure is **unmeasured, never fail**. The knobs that change numerics (image digest, `--kv-cache-dtype`, parsers, seed, temperature 0) are part of the harness identity.
- **B -- model fits the suit.** The suit's task scores plus `guidellm@0.9.0` at the suit's `context_window`, concurrency 1 and 8, the suit's output length; every component measured (no 0.5 defaults in `normalize_model_fitness()`).

**Result: both halves unmeasured for every candidate.** Both load a model; on 2026-12-21 Ollama had only `qwen3-embedding:4b` resident (`GET /api/ps`), no vLLM was listening, and this lane runs no benchmark that loads a model.

Constraints the control review added (recorded in each suit as `fit_verdict.constraints`):

- **Half A proves the protocol layer, not the agent loop.** It shows the endpoint speaks chat completions with this model -- id, canary, tool-call shape, reasoning split. Correctness and performance are never measured end to end by this protocol; an agent-loop benchmark is a separate step that does not exist yet.
- **`context_window: 262144` is declared, not served.** The verdict runs at the *served* context, read from the server (vLLM `--max-model-len`, Ollama's allocated `num_ctx`, or the `/v1/models` entry). GuideLLM at 262144 and concurrency 8 beside about 33 GiB free is likely infeasible; that is a limit of the run, not a result.
- **Classify a harness failure before calling it unmeasured.** Infra fault (endpoint, transport, template, auth) or model fault. An infra fault is unmeasured, never fail; a model fault is the result it is.
- **The canary is a generative task.** Chat-completion endpoints cannot run loglikelihood or multiple-choice tasks, so `lm-eval` is limited to `generate_until` tasks.

**Where it is recorded, and why not under `fit:`.** Each suit carries `fit_verdict: {status, harness_fit, model_fit, method: lm-eval@0.4.13+guidellm@0.9.0, run: none, pins}` beside `serving:`. The fitting gate accepts only `method: hand | measured` (`pmoves/scripts/validate_agent_registry.py:395-400`) and `fittings.py` `FIT_ORDER` has no `unmeasured` verdict (`test_fit_resolution.py` rejects one), so "unmeasured with the pins named" cannot be an observation: an unmeasured pairing has **no** `fit.<harness>` observation. The first revision of this binding recorded a hand verdict because the tag was pulled; that was removed. Extending the gate's vocabulary so an unmeasured verdict can live inside `fit` is an operator decision (below).

## MCP roster (V2)

`mcp.servers` is the generator's render of the inventory, so the two can be diffed (`test_tracked_opencode_jsonc_matches_the_generator`). Fourteen entries are named; **six are enabled**:

| Enabled | Why |
|---|---|
| `pmoves-cipher-local` | loopback cipher, `Bearer {env:CIPHER_API_TOKEN}`; the token store is per node |
| `agent-zero` | `…/mcp/t-{env:AGENT_ZERO_MCP_TOKEN}/http` (Streamable HTTP) |
| `pmoves-nats-fleet`, `pmoves-hirag-mcp` | `uv run` stdio servers |
| `pmoves-cipher`, `flute-voice-mcp` | fleet URLs behind `{env:TS_Z890}`: inert until a session exports it |

**Eight are `disabled`**: `flute-voice` (SSE-only; V2 remote is Streamable HTTP) and the seven `disabled_clients` entries (`pmoves-supabase`, `supabase-db`, `huggingface`, `tailscale`, `hostinger`, `e2b-danger-room`, `pmoves-docker-gateway`). V2 has no roster normalizer and substitutes `""` for an unresolved `{env:NAME}`, so an enabled entry needing a launcher variable would start an unauthenticated `npx` / `uvx` / `node` process -- or a `docker` command -- in every session. Remove `"opencode"` from that entry's `disabled_clients` to opt in, then regenerate.

**Archon is not an MCP server here.** It is REST-only (fleet decision #2303; "0.6.0 has no MCP transport", PR #2943; `.claude/skills/a0-archon-bridge`: "Do not wire MCP clients to Archon"). Its REST API is a bootstrap dependency and is probed as one: `GET /api/health` must answer JSON (`{"status":"ok"}` measured on this node) -- a bare 200 is the SPA catch-all, which answers 200 HTML to ANY path (`/mcp`, `/healthz` included; PR #3308's lesson).

## Skills

- **Source:** `skills/PMOVES-skills` (the package fork, branch `PMOVES.AI-Edition-Hardened`). Nothing is added to any skills directory by this lane; the root-level consolidation is the `feat/skills-constellation-root-fold` lane (`WORKORDER-skills-constellation-root-fold-2026-12-17.md`).
- **Discovery:** https://opencode.ai/docs/skills (table above). This repo's `.claude/skills` (39) is already visible to V2 as *project compatibility*; `~/.openclaw-autoclaw/skills` (the managed install dir) is **not** a V2 discovery root.
- **Projection step a launcher needs:** the PMOVES-skills CLI's `opencode` agent target (`skills/PMOVES-skills/src/agents.ts`: `skillsDir: '.agents/skills'`, `globalSkillsDir: ~/.config/opencode/skills`), i.e. `npx skills add <source> -a opencode [-g] [--copy]`, run from the `opencode-pmoves` bootstrap step the way `crush_configurator.py` regenerates `crush.json` (overlay map § Skills seam, items 2-3). Not built here; it lands with the root-fold lane because the source path is in motion.
- New skills are minted through Archon (`archon:mint-skill`), verified in the agent sandbox, then promoted into PMOVES-skills (operator, 2026-12-17). The vLLM skills fork in the operator's note (`Pmoves-vllm-skills`: `vllm-deploy-simple`, `-docker`, `-k8s`, `vllm-bench-serve`, `-bench-random-synthetic`, `-prefix-cache-bench`) is not a gitlink and not cloned here; adding it needs per-URL authorization and that road.

## Session bootstrap check

```bash
make -C pmoves opencode-bootstrap-check            # names only; never a value
python pmoves/tools/opencode_bootstrap_check.py --json
python pmoves/tools/opencode_bootstrap_check.py --no-probe   # exit 3: could not measure
```

It composes the existing owners (`node_identity.identity_record`, `session_check.classify`, `cipher_preflight.probe`, `install_tools`, `skills_parity`, `crush_configurator`) and prints one line per item. Exit `0` only when every **required** item is green, `1` findings, `3` could-not-measure (`make` shows any non-zero as 2; run the tool directly for the code). Required: the binary is V2; an identity resolves; a per-agent cipher token is present; the V2 config names and reaches `pmoves-cipher-local`, `pmoves-nats-fleet`, `agent-zero`, `pmoves-hirag-mcp`; Archon's REST health is JSON; the pinned provider answers; the TensorZero gateway answers; the bound suit's tag is pulled **and its weights fit in `MemAvailable`** (a default that cannot be resident beside the stack is red); at least one skill is discoverable. `suit.fit` is advisory: it reports a recorded `fit.opencode` or says UNMEASURED with the pending method.

The cipher token store (`pmoves/.env.local`, key `CIPHER_TOKEN_<AGENT_ID>`) is per checkout: a git worktree does not carry it, so a session started in a worktree reports the token absent until it is launched from a checkout that has it.

## Deploy posture

- **SPARK:** `deploy/provision/opencode-pmoves-spark.sh` (or `opencode-pmoves` after `install-opencode-pmoves-command.sh`), run from a checkout that carries `pmoves/.env.local`. The launcher binds the identity and the token; the config is read from the checkout.
- **Other nodes:** the same config applies; entries whose endpoint is not running there are reported by the check, and the model pin falls back when the tag is absent.
- **Review gates:** `opencode.jsonc` `mcp` block, `mcp_inventory.json` and the generator ride together; regenerate with `make -C pmoves mcp-config-bootstrap` and keep `test_tracked_opencode_jsonc_matches_the_generator` green.

## Open questions (not built until answered)

- **Q1: per-node pin.** V2 has no node-conditional config; `{env:…}` in `model` would be empty in a launcher-less session. Until measured, the pin is repo-wide with the documented fallback.
- **Q5: the fitting vocabulary.** Let an unmeasured two-part verdict be recorded inside `fit` (a `method` that names its pins, or a non-verdict status) rather than in `fit_verdict` beside it.
- **Q6: the vLLM path.** One registered port (8131 is the NATS event bus) and the image pull. For `nemotron-3-super` the recipe exists (NVIDIA, vLLM 0.31.0, NVFP4) and the open question is whether it fits beside the running stack; for `qwen3-coder:30b` there is no recipe, so it is a recipe of our own or NVIDIA's validated `nvidia/Qwen3.8-27B-NVFP4` as a new suit.
- **Q2: `{env:NAME}` inside `mcp.servers[].url`.** Documented for `environment` and `headers`; the config page's Variables section is general. `agent-zero` depends on it. Verify with `opencode debug config` in a throwaway directory (it may start the background service).
- **Q3: identity without the launcher.** A bare `opencode` session carries no `PMOVES_LAUNCHER_SESSION`, no token, no identity sentence. The V2 surface for that is a plugin's session hook -- a PMOVES-owned package, not a fork.
- **Q4: skills projection.** Waits on the root-fold lane's path decision.

## Verification log (2026-12-21, PMOVES-SPARK, read-only)

- `opencode --version` → v2.6.5. `node_identity.py --harness opencode --format json` → node `spark`, identity `opencode_spark`, cipher id `spark-opencode`, register form `PMOVES-SPARK-OPENCODE`.
- Ollama `:11434/api/tags` 200, 19 tags; `nemotron-3-super:120b` present. `.claude/CATALOG.md` lists no Ollama port (one prose mention); 11434 is the port in `crush_configurator.OLLAMA_SPEC`, `ports.yaml` `pmoves-ollama`, and `model_readiness_check`.
- TensorZero `:3030` version 2026.1.8: `/health` 200; `/v1/models` **404**; `/v1/chat/completions` **404**; `/openai/v1/chat/completions` 405; `/openai/v1/embeddings` 405; `/inference` 405. The registered base is `/openai/v1`.
- Cipher `:8105`: `/health` 200, `/mcp` 401 (enforcing). Agent Zero `:8080` / `:8081`: refused (not running on this node). Archon `/api/health` JSON on 8091 and 3090; `:8091/healthz` is the SPA. Hi-RAG `:8086` / `:8087` `/hirag/admin/stats` 200.
- `make -C pmoves opencode-bootstrap-check`: required 14 green, 2 red (`cipher_token`: no per-agent token in a launcher-less worktree session; `agent-zero`: down on this node), 0 unmeasured, exit 1.
- Memory: `MemTotal` 121.6 GiB, `MemAvailable` 33.3 GiB, 11 GiB of 16 in swap with the stack running (`free -g`, `/proc/meminfo`). Ollama 0.30.0; `/api/ps`: one resident model, `qwen3-embedding:4b`. Tag sizes from `/api/tags`: `qwen3-coder:30b` 18,556,700,761 bytes; `nemotron-3-super:120b` 86,827,834,104 bytes.
- `docker images` (read-only): no vLLM image on the node. vLLM ports: 8131 no listener; 8000 → 401 (Kong); 8083 / 8100 → other services.
- 2026-12-22, control review: fetched NVIDIA's recipe `https://raw.githubusercontent.com/NVIDIA/local-ai-inference-recipes/main/models/nvidia/nemotron-3-super-120b-a12b/dgx-spark/linux/vllm/recipe.yaml` (blob `db55441f5828`, 3560 bytes) and the `performance.yaml` beside it; `vllm/vllm-openai:v0.31.0` on Docker Hub reports digest `sha256:c1c9f6fd…e67c3` and `linux/arm64`. NVIDIA's recipe repository `models/qwen` has no Qwen3-Coder-30B entry.
- Tests: `pmoves/tests/test_opencode_bootstrap_check.py` 28; `pmoves/tests/test_opencode_suit_binding.py` 9; `pmoves/tests/test_mcp_config_generator.py` 33; registry validator OK (no `fit.opencode` observation on either suit).
