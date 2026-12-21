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
| routing | `providers.tensorzero` registered (gateway path); `model` pinned to the local suit | `pmoves/config/provider_catalog.yaml`, `pmoves/configs/model-suits/` |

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
| `pmoves/configs/model-suits/nemotron-3-super.yaml` | a `fit.opencode` observation (the framework's harness binding) |
| `pmoves/configs/agent-profiles/opencode_spark.yaml` | the SPARK identity's agent profile: node affinity + the suit it wears |
| `.opencode/agents/`, `.opencode/README.md` | Three-Body delivery / control / memory as V2 agents; claim → sign → release |
| `.gitignore` | `.opencode/` narrowed to `.opencode/*` with `opencode.jsonc`, `agents/`, `README.md` re-included |

## Model lane map (grounded)

| Lane | Model id | Surface | Suit |
|---|---|---|---|
| SPARK session default | `ollama/nemotron-3-super:120b` | `.opencode/opencode.jsonc` `model` (OpenCode's native Ollama discovery) | `nemotron-3-super.yaml` |
| Gateway path (registered, not selected) | `tensorzero/ollama_spark_nemotron3_super_120b_nvfp4` → `tensorzero::model_name::…` | `providers.tensorzero` | `provider_catalog.yaml:913-926` |
| Gateway general lanes (registered) | `tensorzero/chat_default`, `tensorzero/util_default` | `providers.tensorzero` | `brand_defaults.py:420-425` |

On ids: OpenCode splits `provider/model` at the **first** `/` and both parts are case-sensitive (https://opencode.ai/docs/models). The Ollama tag is used verbatim.

### Fit evidence: measured versus unmeasured (PMOVES-SPARK, 2026-12-21, read-only)

| Claim | Status |
|---|---|
| `nemotron-3-super:120b` is pulled (Ollama `GET /api/tags`, 86.8 GB) | **measured** |
| Ollama answers at `localhost:11434` (OpenCode's default probe) | **measured** |
| `gemma4:31b` and `qwen3.6:27b-q4_K_M` -- the framework's default Spark pairing -- are not pulled | **measured** (absent from `/api/tags`) |
| the tag is the SPARK model in the provider catalog ("actual Ollama tag on pmoves-spark", soak, weight 0.1) | declared (`provider_catalog.yaml`) |
| context 32768 / output 8192, "native tool calling support", structured prompt style | declared by the suit |
| OpenCode can drive the model through a coding session (tool-call round trip, tokens/s on this node) | **unmeasured** -- no session has run on it |
| the tag's `capabilities` include tools | **unmeasured** -- Ollama reports them on `POST /api/show`, not sent |
| the suit's 20-28 GB KV-cache ceiling holds for a long agentic session beside the node's other GPU tenants | **unmeasured** |
| the gateway accepts the `tensorzero::model_name::…` ids | **unmeasured** -- no inference call was made |

Hence `fit.opencode` records `verdict: limited, method: hand` with those facts in its note: `fittings.py` allows no "untested" verdict, and an unmeasured pairing must not be recorded as `full`.

The pin is repo-wide because V2 has no per-node config switch (see the open questions); on a node without the tag OpenCode "falls back to the newest available supported model" (https://opencode.ai/docs/models). The node-scoped statement is the agent profile (`node_affinity: [spark]`).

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

It composes the existing owners (`node_identity.identity_record`, `session_check.classify`, `cipher_preflight.probe`, `install_tools`, `skills_parity`, `crush_configurator`) and prints one line per item. Exit `0` only when every **required** item is green, `1` findings, `3` could-not-measure (`make` shows any non-zero as 2; run the tool directly for the code). Required: the binary is V2; an identity resolves; a per-agent cipher token is present; the V2 config names and reaches `pmoves-cipher-local`, `pmoves-nats-fleet`, `agent-zero`, `pmoves-hirag-mcp`; Archon's REST health is JSON; the pinned provider answers; the TensorZero gateway answers; the bound suit's tag is pulled; at least one skill is discoverable.

The cipher token store (`pmoves/.env.local`, key `CIPHER_TOKEN_<AGENT_ID>`) is per checkout: a git worktree does not carry it, so a session started in a worktree reports the token absent until it is launched from a checkout that has it.

## Deploy posture

- **SPARK:** `deploy/provision/opencode-pmoves-spark.sh` (or `opencode-pmoves` after `install-opencode-pmoves-command.sh`), run from a checkout that carries `pmoves/.env.local`. The launcher binds the identity and the token; the config is read from the checkout.
- **Other nodes:** the same config applies; entries whose endpoint is not running there are reported by the check, and the model pin falls back when the tag is absent.
- **Review gates:** `opencode.jsonc` `mcp` block, `mcp_inventory.json` and the generator ride together; regenerate with `make -C pmoves mcp-config-bootstrap` and keep `test_tracked_opencode_jsonc_matches_the_generator` green.

## Open questions (not built until answered)

- **Q1: per-node pin.** V2 has no node-conditional config; `{env:…}` in `model` would be empty in a launcher-less session. Until measured, the pin is repo-wide with the documented fallback.
- **Q2: `{env:NAME}` inside `mcp.servers[].url`.** Documented for `environment` and `headers`; the config page's Variables section is general. `agent-zero` depends on it. Verify with `opencode debug config` in a throwaway directory (it may start the background service).
- **Q3: identity without the launcher.** A bare `opencode` session carries no `PMOVES_LAUNCHER_SESSION`, no token, no identity sentence. The V2 surface for that is a plugin's session hook -- a PMOVES-owned package, not a fork.
- **Q4: skills projection.** Waits on the root-fold lane's path decision.

## Verification log (2026-12-21, PMOVES-SPARK, read-only)

- `opencode --version` → v2.6.5. `node_identity.py --harness opencode --format json` → node `spark`, identity `opencode_spark`, cipher id `spark-opencode`, register form `PMOVES-SPARK-OPENCODE`.
- Ollama `:11434/api/tags` 200, 19 tags; `nemotron-3-super:120b` present. `.claude/CATALOG.md` lists no Ollama port (one prose mention); 11434 is the port in `crush_configurator.OLLAMA_SPEC`, `ports.yaml` `pmoves-ollama`, and `model_readiness_check`.
- TensorZero `:3030` version 2026.1.8: `/health` 200; `/v1/models` **404**; `/v1/chat/completions` **404**; `/openai/v1/chat/completions` 405; `/openai/v1/embeddings` 405; `/inference` 405. The registered base is `/openai/v1`.
- Cipher `:8105`: `/health` 200, `/mcp` 401 (enforcing). Agent Zero `:8080` / `:8081`: refused (not running on this node). Archon `/api/health` JSON on 8091 and 3090; `:8091/healthz` is the SPA. Hi-RAG `:8086` / `:8087` `/hirag/admin/stats` 200.
- `make -C pmoves opencode-bootstrap-check`: required 14 green, 2 red (`cipher_token`: no per-agent token in a launcher-less worktree session; `agent-zero`: down on this node), 0 unmeasured, exit 1.
- Tests: `pmoves/tests/test_opencode_bootstrap_check.py` 25; `pmoves/tests/test_mcp_config_generator.py` 33; registry validator OK with the new `fit.opencode` observation.
