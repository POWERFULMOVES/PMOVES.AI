# PMOVES Repo Fold-In — Composition Map v0

## How the `note.md` groups work together: PBNJ service stacks × AGInT level 11

- **Source:** operator `note.md` (2026-12-24, 162 unique repos) and the direction given the same day: review *how these can work together*, expand the hints in the doc, treat the note as a PBNJ reference point for mapping each group of repos to services, and take each AGInT in the ecosystem to level 11.
- **Companions:** the plan (PR #3656, spark-crush, re-checked at head `e7bb068a0`) and the `note.md` v3 review (this branch). The plan says which repos to fold. This map says what they form and how the pieces connect.
- **Lane:** shared with spark-crush. It owns the per-repo research and the plan file; this document owns the composition layer. Nothing was folded or deployed.
- **Evidence:** PMOVES state is measured from the tree at `origin/main` `970394257` and from the GitHub API. Upstream capabilities come from README extracts gathered in three research passes; every claim that changes a verdict or a port was re-read verbatim. Interpretations of the operator's hints are marked as readings.

---

## 1. The two axes

### 1.1 PBNJ is the unit for "a group of repos delivered as a service"

The framework defines it (`pmoves/docs/PMOVES_MODEL_INTEGRATION_FRAMEWORK.md` §4.2): "PBNJ manages service stacks (Agent Zero, NATS, Supabase) but not individual model pull/load cycles. This may change as PBNJ evolves to include GPU mesh management."

One hosted thing is one entry in `pmoves/configs/pinokio-apps/` (`schema/pinokio-app.v1.schema.json`). An entry carries a launcher; a runtime block (GPU required, minimum VRAM, GPU arch, a VRAM reservation, and whether it is `concurrent` or `exclusive`); a primary endpoint with a health path, plus alternates; four network-exposure levels (`l1_venv`, `l2_container_same_host`, `l3_mesh`, `l4_public`); and a skill reference. The schema allows no extra top-level keys.

| App | Owner | GPU (min / reserved MiB) | Mode | Arch | Endpoint → health |
|---|---|---|---|---|---|
| `ace-step` | pinokio | 8192 / 8192 | concurrent | sm_120, sm_121 | `dynamic` → `/gradio_api/info` |
| `comfyui-desktop` | pinokio | 16384 / 16384 | concurrent | sm_120, sm_121 | `8188` → `/system_stats` |
| `crush` | **pmoves** | none (harness) | — | — | none declared (terminal agent) |
| `customokio` | pinokio | none | concurrent | — | `dynamic` → — |
| `lightonocr-2-1b` | pinokio | 2048 / 2048 | concurrent | sm_120, sm_121, sm_89 | `dynamic` → `/gradio_api/info` |
| `n8n` | pinokio | none | concurrent | — | `dynamic` → `/healthz` |
| `qwen3-tts` | pinokio | 4096 / 4096 | concurrent | sm_120, sm_121 | `dynamic` → `/gradio_api/info` |
| `sillytavern` | pinokio | 4096 / 4096 | concurrent | sm_120, sm_121 | `dynamic` → — |
| `ultimate-tts-studio` | pinokio | 6144 / 6144 | concurrent | sm_120, sm_121 | `7860` → `/gradio_api/info` |
| `unsloth` | pinokio | 24000 / 24000 | exclusive | sm_120, sm_121, sm_90 | `dynamic` → — |
| `vibevoice-realtime` | pinokio | 4096 / 4096 | concurrent | sm_120, sm_121 | `dynamic` → — |
| `voxforge-pro` | pinokio | 4096 / 4096 | concurrent | sm_120, sm_121 | `dynamic` → `/gradio_api/info` |
| `wan` | pinokio | 24000 / 24000 | exclusive | sm_120, sm_121, sm_90 | `dynamic` → — |

What the inventory shows:

- **13 entries, all single-process apps on one node.** Twelve are `owner: pinokio` media, voice, OCR and fine-tuning apps, plus `n8n` and `customokio`.
- **`crush` is the only `owner: pmoves` entry and the only harness packaged as an app.** It is also the only entry that does not match the v1 shape: six required keys are missing (a shape check on required keys, not a full validation). "Every harness as a PBNJ app" would start from it.
- **Reservations are single-node.** `unsloth` and `wan` each take 24 GiB exclusively; the rest share. Nothing schedules VRAM across nodes.

Most groups in the note are things a current entry cannot hold:

| Kind | Examples | Why the current entry cannot hold it |
|---|---|---|
| Multi-process stack | vllm + router + agentic-api | one launcher, one runtime block, one reservation per entry |
| Mesh-wide data service | JuiceFS, garage | exposure levels exist; there is no mount or volume concept |
| Host tool that is also an MCP server | browse, hex, baku, isocast, darkline, grim | there is no "tool" kind — `crush` had to leave the shape |
| Bridge or control service | opencode-console, openauth, radiant | fits as a service, but needs `l3`/`l4` exposure and secrets |

That makes the note the reference point for PBNJ's next tier, including the GPU mesh management the framework already anticipates.

**Port collisions, measurable now.** Every new entry needs a line in `pmoves/configs/ports.yaml`.

| Component | Port | Already held by |
|---|---|---|
| vLLM ecosystem examples (`guidellm` README target) | 8000 | Supabase Kong |
| `agentic-api` | 9000 | MinIO (`MINIO_PORT`) |
| ZCode web backend (its README's default) | 3030 | TensorZero gateway — the primary model provider |
| `hermes-foundry` gateway | 8080 | Agent Zero API |
| `router` and its metrics | 30000 / 29000 | not found in `ports.yaml` |

### 1.2 Level 11 is HyPeRAGInT

`pmoves/docs/AGENTS/AGNOTE4482.md` (L1797): "**HyPeRAGInTZ** (moniker, 2026-09-17): the integrated fabric — harness + config + model support + PMOVES.AI integration — with HiRAG v2 and cipher as first-class organs, governed by the Registry catalogs."

`pmoves/configs/agents/forms/hyperagint.yaml` calls level-11 the per-agent identity. The awareness ledger that follows it in `AGNOTE4482.md` states the rule this lane relies on: "Shared lanes are the point."

To take each harness there, every organ needs a footprint that can be measured in the tree:

| Organ | Footprint measured |
|---|---|
| Harness | the fork linked as a submodule in `.gitmodules` |
| Config | a `*-pmoves` wrapper (`pmoves/configs/cli_tools.yaml`), a claw config (`pmoves/configs/claws/`), an agent profile (`agent-profiles/`), and the harness-facing project files at the repo root |
| Model support | a model suit `cross_agent` key for that harness (`pmoves/configs/model-suits/`) |
| PMOVES.AI integration | an identity and a declared harness in `identity_vocabulary.yaml`, and a row in the AGInTZ awareness ledger |
| Hi-RAG v2 and Cipher | the harness's own config naming Cipher and Hi-RAG |
| Governed by the Registry catalogs | the keys and registries the organs above already read |

The config organ already has a canonical map: `TAC_HARNESS_OVERLAY_MAP.md`, "which surface each coding harness exposes for configuration and control, and which seam PMOVES overlays onto it". It records the operator's canon for it (2026-10-11, verbatim): "PMOVES connects and overlays it does not break shim or paper over".

Today's direction has a precedent in the same file. On skills (2026-10-11, verbatim): "needs to be resolved at root which means parrity across AGInTZ skills cant only work for one". The map's finding: "So today a PMOVES skill works for exactly one AGInT."

### 1.3 Where the axes meet: four contracts

A service stack can only matter to a harness through what it hands over. In this note that is always one of four things. A new repo slots into the map by naming the contract it provides or consumes.

| Contract | What travels | Providers in the note | Consumers |
|---|---|---|---|
| **Inference endpoint** | model calls | vllm, router, agentic-api, semantic-router, vllm-omni, ollama | every harness |
| **MCP** | tools | browse, hex, baku, isocast, darkline, grim, radiant, crypt, nightmail, pipecat-context-hub, a2tea, the Hermes `mcp-serve` and `nvidia-*` plugins; already in the fleet: Cipher, Archon, NATS fleet | every harness with an MCP client: claude-code, opencode, crush, kilocode, kimi, hermes, minimax-code |
| **Harness bridge** | sessions, and the distribution of models, MCP servers, skills and instructions | `crush acp`, `mcode acp`, opencode-console, the ACP SDKs (plan §8.5), the AI SDK provider, the governance-toolkit installers, the ollama-claude-code plugin | ACP editors and agents; each harness |
| **Files in Git** | notes, skills, suits, configs, weights | grim, the skills constellation, model suits and vLLM recipes, JuiceFS mounts | all |

## 2. Service stacks — the groups of the note

| # | Stack | Repos that would be folded | Provides | Existing PMOVES surface |
|---|---|---|---|---|
| S1 | Serving fabric | `PMOVES-vllm`, `vllm-router`, `vllm-agentic-api`, `semantic-router`, `vllm-production-stack`, `vllm-omni` | inference endpoint; MCP hosting | TensorZero `:3030`, model-registry, the suits' `tensorzero_config` |
| S2 | Model bring-up and fit | `vllm-llm-compressor`, `compressed-tensors`, `vllm-speculators`, `vllm-recipes`, `lm-evaluation-harness`, `guidellm`, `perf-dashboard`, `vllm-daily`, `zero-mismatch-rl` | tools and evidence | 24 model suits, the `model-benchmark-viz` pairing, the `unsloth` app |
| S3 | Local-first runtime | `PMOVES-ollama` (already linked), `ollama-claude-code`, `ollama-action` | inference endpoint, a Claude Code plugin, a PR-review action | `PMOVES-ollama` submodule, host CLI `ollama` |
| S4 | Harness on-ramp | the ten harness forks and their plugins | harness | 8 wrappers, 10 claw configs, 28 identities (§5) |
| S5 | Cross-harness bridge | `opencode-console-cli`, `opencode-ai-sdk-provider`, `PMOVES-ai-SDK`, `models.dev`, ACP family, skills constellation (plan §8) | harness bridge | `.claude/skills`, `.kimi/skills`, `.kilo/command`, `acp_registry_map.json` |
| S6 | Voice loop | `hex`, `transcribe.cpp`, `vllm-omni`, `pipecat-context-hub` | MCP, an STT engine, realtime audio | the `voice-synthesis` pairing, flute-gateway `:8055`, cast-tts-gateway `:8060`, `5090-voice.room.studio` |
| S7 | Browser and agent tooling | `browse`, `baku`, `psychoscript`, `tear`, `opencode-drive` | MCP, confined scripting, deterministic testing | the MCP roster, the `agent-sandbox` skill, the E2B Danger Room |
| S8 | Creative and evidence | `PMOVES-Creator` (already linked), `social-cards`, `freeze`, `isocast`, `darkline`, `textjs`, `opentui`, `rune`, `opencode-rune`, `tone`, `openmono` | artifacts and render targets | the `agent-card-gen` and `research-summarize-render` pairings, `creator-studio.room.collab`, the `comfyui-desktop` app |
| S9 | Data plane | JuiceFS core, `csi-driver`, `operator`, `charts`, `juicefs-minio`, `PMOVES-garage` | files on every node | Supabase Storage S3, MinIO `:9000` |
| S10 | Trust boundary | `openshell`, `ms-agent-governance-toolkit`; OS tier: `Vanadium`, `hardened_malloc` | a sandbox per agent; cross-harness policy | damage-control hooks, the E2B Danger Room |
| S11 | Identity, comms, value | `openauth`, `radiant`, `crypt`, `nightmail`, `crush-keygen` (already linked), `crush-melt`, `crush-skate` | an OAuth issuer, a financial MCP, mail, key tooling | the A2A JWT surface, PMOVES-Wealth, `tokenism.room.exchange` |
| S12 | Agent-writable notebook | `grim`, `crush-glow` | MCP, a web UI, Markdown in Git | Open Notebook `:8503`, `darkxsides.room`, the living docs |
| S13 | Embodied (optional) | `Genesis` | a Python library | the Jetson tier |

### S1 — Serving fabric

One vLLM server already speaks several harness protocols. Its README: "OpenAI-compatible API server, plus Anthropic Messages API and gRPC support". `agentic-api` adds the stateful layer on `:9000` (Responses, Messages, conversations, files, vector stores, MCP, OpenTelemetry). Its README: "Point OpenAI Codex at Agentic API and drive it entirely with open models served by vLLM. No OpenAI account required."

`semantic-router` sits in front and chooses the model per call. Its README names Claude Code and OpenCode (`vllm-sr connect`). `router` fans out to workers on `:30000` and exposes Prometheus metrics on `:29000`.

In PMOVES this is a provider behind TensorZero, not a replacement for it. **First slice:** one `vllm serve` on SPARK, registered in `ports.yaml`, added as a TensorZero provider, measured with `guidellm`.

### S2 — Model bring-up and fit

This is the "model support" organ, and it is a pipeline. `llm-compressor` writes checkpoints in `compressed-tensors` format that vLLM loads. `speculators` trains draft models that deploy with `vllm serve`. `recipes` is "how to run model X on hardware Y for task Z" in YAML — the same shape as a model suit. `lm-evaluation-harness` and `guidellm` then measure the served model.

The suits already have a place for the result: 9 of the 24 carry a `fit` field, and all nine are filled. The other 15, `glm-5.3` among them, have none. **First slice:** run `lm_eval` and `guidellm` against the S1 slice and write the result into that suit's `fit`.

`zero-mismatch-rl` is not a service. Its README describes "an agent-executable workflow" plus per-model recipes, on GB200/H100-class hardware. It enters as a skill, on the minting road (§7).

### S3 — Local-first runtime

`PMOVES-ollama` is already a submodule, a host CLI and a TensorZero provider, so the runtime is in place. `ollama-claude-code` is a Claude Code plugin and marketplace with slash commands (`/ollama model`, `/ollama subagent`); it is a client of a local or remote Ollama server. It is the cheapest "model support" organ the Claude Code harness can gain.

`ollama-action` is a GitHub Action that reviews pull requests through Ollama Cloud. It needs an Ollama API key in Actions secrets. The plan describes it as CI tooling for GPU lanes; its README says otherwise.

### S4 — Harness on-ramp

Ten harnesses appear in the note. §5 measures their organs.

### S5 — Cross-harness bridge

`opencode-console-cli` connects "Claude Code, Pi, Codex, DeepSeek Harness, Hermes Agent and OpenClaw to an OpenCode Console workspace. They then use the workspace's models and any MCP servers, skills and instructions it has". That is one distribution point for three of the four organs, and it is Cloudflare-shaped, which matches the `opencode.ai/docs/build/sdk/cloudflare` link in the note.

`vercel/ai` is one TypeScript provider interface, with a TUI UI package. `opencode-ai-sdk-provider` is one package through which "One key reaches every model OpenCode serves". `models.dev` is the model catalog as a JSON API.

### S6 — Voice loop

The `voice-synthesis` pairing covers only the output half today: text → prosody → TTS → cast. The note supplies the input half. `hex` is local dictation with an MCP server for meetings; `transcribe.cpp` is an STT engine with a C API and bindings; `vllm-omni` adds a realtime audio API (its release notes describe "full-duplex serving").

### S7 — Browser and agent tooling

`browse` is a native MCP server plus a Chromium extension. `baku` is a headless Blender MCP server with GPU render workers. `psychoscript` is a confined, resumable JavaScript interpreter. `tear` finds concurrency, state and protocol bugs, and ships an agent skill. `opencode-drive` drives OpenCode TUIs with scripted hosts and simulated models.

Two of these are the verification substrate the skills minting road needs: `opencode-drive` to drive a harness reproducibly, `tear` to test what it drives.

`AGENTS.md` prefers `autoglm-browser-agent` for browser work and treats other tools as fallbacks, so `browse` joins as a fallback-class tool.

### S8 — Creative and evidence

`agent-card-gen` is already a three-step pairing: theme lookup → ComfyUI art → A2UI card. `social-cards` would be a fourth step that renders the card to a share image. `freeze`, `vhs` and `isocast` make stills, GIFs and per-source video. The plan's §12.3 names the doctrine they serve ("screenshot is proof-of-resonance").

This note also gives A2UI three more render targets. `a2tea` renders to the terminal. `rune`: "Every app can run headless, so an agent can render to PNG". `textjs` renders in the browser console.

### S9 — Data plane

JuiceFS and garage give the fleet one mount for weights, datasets and media. Today PBNJ "apps auto-pull from HF on first use" (`DARKMATTER_FACTORY.md`), once per node. With S9 the pull happens once per mesh. This is the "GPU mesh management" step in its simplest form.

### S10 — Trust boundary

Two layers, stated by their own READMEs. `agent-governance-toolkit` intercepts "every tool call, message send, and delegation" and does so "at the application middleware layer, not at the OS kernel level". It ships installers for Claude Code, Codex CLI and OpenCode. `openshell` is the kernel side: "Each agent runs in an isolated sandbox." `hermes-nvidia` includes an `openshell` plugin that runs a Hermes backend inside an NVIDIA OpenShell sandbox.

`Vanadium` and `grapheneos.org` are GrapheneOS-only. `hardened_malloc` runs on generic Linux glibc. The first two only matter if a GrapheneOS device tier exists.

### S11 — Identity, comms, value

- **Keys.** `crush-keygen` (already the `pmoves-keygen` submodule) generates SSH keypairs; `crush-melt` backs up Ed25519 keys as seed words. `AGNOTE4482.md` lists "Per-identity Ed25519 signing, so memory and ACKs travel without per-node tokens" as a deferred gap (AGInT passport #3317). These are that road's tools.
- **Value.** `radiant` is a remote MCP server (`/mcp`, OAuth 2.1) over financial data with Plaid, on Cloudflare Workers and PlanetScale.
- **Auth.** `openauth` is an OAuth 2.0 issuer, standalone or embedded.
- **Mail.** `nightmail` exposes "one public API shared by the dashboard, SDK, and MCP server" and needs Amazon SES. `crypt` is a local-first mail client "written in Blood". That makes `PMOVES-blood` a build toolchain, not a research fold-in.

### S12 — Agent-writable notebook

`grim`: "Your notes are plain Markdown files, saved in Git". Agents get full access over MCP: "for full access (new notes, renames), connect it over MCP". That is the same model as this repo's own docs — files in Git, with the trail in the history — and it sits naturally beside Open Notebook and the living docs.

### S13 — Embodied

`Genesis` is a Python simulation library with optional GPU. Registry-only until a Jetson lane wants it.

## 3. Pairing edges — how the stacks work together

| From → to | Contract | What it enables |
|---|---|---|
| S1 → every harness | inference endpoint | Codex and Claude Code run on served models with no cloud account; crush takes "Anthropic-compatible APIs", hermes "your own endpoint", minimax-code "self-hosted endpoints" |
| semantic-router → S1 | inference endpoint | per-call model choice for Claude Code and OpenCode |
| S2 → S1 | files | compressed checkpoints and speculators load in vLLM |
| S2 → model suits | files | `lm_eval` and `guidellm` results land in the suit's `fit` |
| `models.dev` → suits, model-registry, identity vocabulary | files | a provider catalog; the vocabulary note for `spark-opencode` records that "no provider-catalog entry declares that id yet" |
| `recipes` ↔ model suits | files | both describe model × hardware × task |
| opencode-console → Claude Code, Codex, Hermes, OpenClaw, Pi, DeepSeek Harness | harness bridge | one place for models, MCP servers, skills and instructions |
| AI SDK provider ← S1 | inference endpoint | one provider interface for TypeScript clients |
| `crush acp`, `mcode acp`, ACP SDKs → `acp_registry_map.json` | harness bridge | sessions across harnesses through one protocol |
| governance toolkit → claude-code, codex, opencode | harness bridge | the same policy on three harnesses |
| openshell → any harness; `hermes-nvidia` `openshell` plugin → hermes | sandbox | a kernel-level boundary under the application layer |
| Hermes `mcp-serve` → Claude Code, Cursor, Codex | MCP | Hermes as a tool for other harnesses |
| Hermes labs ByteRover plugin ↔ `Pmoves-cipher` | MCP / `brv` CLI | a memory provider for Hermes on the upstream of the fleet's Cipher fork |
| `a2tea` → crush | MCP / A2UI | the terminal leg of the A2UI surface (`a2ui-nats-bridge`) |
| `rune`, `textjs` → A2UI | files | native-headless and browser render targets |
| `hex`, `transcribe.cpp` → `voice-synthesis` | MCP, audio | closes the voice loop on the input side |
| `agent-card-gen` → `social-cards` | files | a share image per agent card |
| `freeze`, `vhs`, `isocast` → CHIT trail | files | evidence artifacts |
| S12 grim ← any harness; `glow` → terminal | MCP, files | agents write the room's notebook; people read it in the terminal |
| S9 → S1, S3, PBNJ apps | files | weights pulled once, mounted everywhere |
| `crush-keygen`, `crush-melt` → AGInT passport | files | per-identity signing material |
| `opencode-drive` + `tear` → skills minting road | harness bridge | reproducible harness runs and deterministic tests before promotion |

## 4. The hints, expanded

Eleven lines in `note.md` carry an operator annotation. Each maps to one stack.

| Line · repo | Hint (verbatim) | Stack | Reading | What it needs |
|---|---|---|---|---|
| L35 `PMOVES-grim` | service darkxsides room open notebook | S12 | run grim as the notebook service for `darkxsides.room`, beside Open Notebook | Bun and Git; a registered port; a room manifest |
| L36 `Pmoves-browser-control` | service | S7 | the service is `browse` — its relay and MCP server. Upstream: "browser-control is no longer maintained" | fold `browse`, not `browser-control` |
| L37 `PMOVES-social-cards` | agent cards snapz | S8 | a renderer for share images of agent cards, as a fourth step on `agent-card-gen` | AWS (SST) as shipped, or a port |
| L38 `PMOVES-openauth` | supabase | S11 | an OAuth issuer in front of Supabase for third-party clients | a KV store; it is beta |
| L39 `PMOVES-radiant` | base for wealth and tokenism | S11 | a financial data hub with a remote MCP server | Cloudflare Workers, PlanetScale, Plaid |
| L40 `PMOVES-opencode-ai-sdk-provider` | pmoves sdk look for others to add from other clis and packages | S5 | repeat the provider per harness, and give each harness a suit `cross_agent` key | one provider per harness |
| L91 `Pmoves-vllm-speculators` | tokenism multi | S2 | speculative decoding changes the token cost per generated token, which is a ToKenism-Multi question | the S1 stack |
| L100 `Pmoves-zero-mismatch-rl` | known roads Danger Room | S2, S10 | it is a skill with recipes; it enters on the minting road | the skills minting lane |
| L103 `Pmoves-lm-evaluation-harness` | suit fit for model model fit for suit | S2 | `lm_eval` and `guidellm` are the instruments; the suit's `fit` field is the record, and 15 of the 24 suits do not have it yet | S1 |
| L133 `Pmoves-crush-glow` | grim w opencode | S12 | glow renders grim's Markdown in the terminal, from opencode or crush | grim first; the fork is 13 commits behind |
| L143 `Pmoves-crush-skate` | 5 by 5 | S11 | unresolved. The plan's §12.3 reads it as the 5×5 trail-handshake invariant; skate is a local key-value store | operator |

The L91 and L133 readings are mine; the others follow from the READMEs.

The interleaved doc links are hints too: the OpenCode plugin docs beside the AI SDK provider (S5), the Cloudflare SDK doc beside pipecat-context-hub (S5 and S6 on the edge), the z.ai memory-mechanism doc beside ZCode (a Cipher organ for that harness), and the LM Studio doc beside ollama (a second local runtime in the S3 slot).

## 5. AGInT level-11 matrix (measured)

Twelve footprints per harness, from §1.2. The last column counts the footprints with evidence; it is a footprint count, not a maturity score. Skills parity counts as evidence only where the canonical set reaches the harness.

| Harness | fork linked | wrapper | claw configs | agent profiles | project files at root | identities | harness declared | ledger row | suit `cross_agent` key | Cipher / Hi-RAG in harness config | skills parity (of 39) | evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `claude-code` | fork only | yes | — | — | CLAUDE.md, .claude/settings.json | 9 | yes | yes | — | Cipher + Hi-RAG | 39 | **7 / 12** |
| `opencode` | fork only | yes | 8 | — | AGENTS.md | 1 | yes | yes | — | Cipher only | 0 | **7 / 12** |
| `crush` | yes | yes | 2 | — | CRUSH.md | 2 | yes | yes | — | — † | 0 | **7 / 12** |
| `kilocode` | yes | yes | — | 2 | kilo.json, .kilo/agent | 2 | yes | — | `kilocode` (6 suits) | Cipher only | 0 (24 of its own) | **8 / 12** |
| `kimi` | fork only | yes | — | — | .kimi/config.toml, .kimi/AGENTS.md | 2 | — | yes | `kimi_coder` (4 suits) | Cipher only | 0 | **6 / 12** |
| `codex` | fork only | yes | — | — | AGENTS.md | 1 | — | — | — | — | 0 | **3 / 12** |
| `hermes` | yes | yes | — | — | — | 3 | yes | yes | `hermes` (4 suits) | Cipher + Hi-RAG | 0 | **7 / 12** |
| `minimax-code` | fork only | yes | — | 2 | .minimax | 2 ‡ | — | yes | — | — | not in table | **5 / 12** |
| `zcode` | fork only | — | — | — | — | — | — | — | — | — | not in table | **0 / 12** |
| `antigravity` | fork only | — | — | — | GEMINI.md | — | — | — | — | — | not in table | **1 / 12** |

† Crush reaches Cipher through its launcher (PR #3649), which is not visible to a search of the files above.
‡ `mavis` (5090) keeps a `mavis_collection` and the MiniMax edition profiles, `agent_signatures.yaml` lists `minimax` and `mavis` together, and minimax-code's own README lists `MAVIS_DATA_DIR` as an alias. The mapping is likely, not confirmed.

What the matrix says:

- **No harness has all twelve.** Kilo leads at 8. Claude Code, OpenCode, Crush and Hermes have 7. ZCode has none beyond a fork.
- **Model support is the widest gap.** No suit carries a `cross_agent` key for claude-code, opencode, crush, codex, minimax-code, zcode or antigravity. The keys that exist (`kilocode`, `kimi_coder`, `hermes`, `glm_coder`) sit only on the six MiniMax suits. `glm_coder` names no harness in the file.
- **Five of the ten are not declared as harnesses** in `identity_vocabulary.yaml`: kimi, codex, minimax-code, zcode, antigravity.
- **Four have no ledger row:** kilocode, codex, zcode, antigravity.
- **A linked fork is the exception:** only crush, kilocode and hermes have their fork as a submodule.
- **Skills reach exactly one harness.** `make -C pmoves skills-parity` reports `PARITY GAP: 234 missing placements across 6 harnesses`.

**Three more footprints, counted separately.** They are not in the twelve above, because each already has a canonical source: `agent_signatures.yaml`, `pmoves/docs/TAC/TAC_HARNESS_OVERLAY_MAP.md`, and `make -C pmoves skills-parity`.

| Harness | Signature presentations | Row in `TAC_HARNESS_OVERLAY_MAP.md` | Skills parity |
|---|---|---|---|
| `claude-code` | 6 | yes | 39 |
| `opencode` | 1 | yes (with kilocode) | 0 |
| `crush` | 2 | yes | 0 |
| `kilocode` | 2 | yes (with opencode) | 0 (24 of its own) |
| `kimi` | — | yes | 0 |
| `codex` | 2 | yes | 0 |
| `hermes` | 2 | yes | 0 |
| `minimax-code` | 2 | — | not in table |
| `zcode` | — | — | not in table |
| `antigravity` | — | — | not in table |

- Without a signature presentation a harness cannot sign a trail as itself. Measured on this node: `sign-trail` run with an id that is not in that file falls back to a generic glyph and says so.
- Without an overlay-map row, the map's own rule applies: "a PR touching that harness must map it first and add the row".
- Skills parity: the canonical set is `.claude/skills` (39 skills). Every other harness in the table is missing all 39. Kilo carries 24 skills of its own, none shared by name. minimax-code, zcode and antigravity are not in the table.

Per harness, the cheapest closures, with the note repos that supply them:

| Harness | Gap | Repos that close it |
|---|---|---|
| claude-code | fork not linked; no suit key | link the fork (its Hardened branch holds a launcher commit and is 617 behind `main`); `ollama-claude-code` as model support; S1 serves its Messages API |
| opencode | fork not linked; no agent profile; no suit key; no skills surface | link the fork; `opencode-console-cli`, `opencode-ai-sdk-provider`, `opencode-drive`, `browse` |
| crush | no suit key; Hi-RAG organ not evidenced | `a2tea` (A2UI), `freeze` and `vhs` (evidence), `glow` (S12) |
| kilocode | no claw config; no ledger row | `PMOVES-kilo-marketplace` (plan §8.3); Kilo's CLI is a fork of OpenCode, so S5 applies twice |
| kimi | harness not declared; no signature presentation | `PMOVES-kimi-code`, `Pmoves-kimi-agent-sdk` (plan §8.4) |
| codex | no ledger row; no suit key; harness not declared; no Cipher organ | S1 `agentic-api`; `Pmoves-CoDeX-tunnel-client` (plan §8.4) |
| hermes | no project files at root; no claw config; skills parity 0 of 39 | `hermes-nvidia` (plan §12.4: submodule + overlay), `hermes-official-plugins` (`mcp-serve`). `collective-wisdom` and `plugin-solstice` wait on the Hermes core sync |
| minimax-code | fork not linked; harness not declared; no suit key; no overlay-map row | `mcode acp` → the ACP registry map; the Plugin V1 marketplace |
| zcode | everything: signature presentation, overlay-map row, parity-table entry | `PMOVES-ZCode`; see the cautions below |
| antigravity | wrapper, identity, ledger, signature presentation, overlay-map row | `PMOVES-AnTiGRaViTTi-CliZeli`; `agy` already runs on SPARK but is not in `cli_tools.yaml` |

**Two cautions for ZCode.** Its backend defaults to port 3030, the TensorZero gateway's. And its README names `.env` and `.env.local` as its config files — the names PMOVES uses for operator-local secrets. Where it reads them from must be measured before it runs in this tree.

## 6. What the list does not yet cover

Each is a slot the composition needs and the note does not fill, phrased as a question.

1. **GPU mesh management.** Nothing in the note schedules VRAM across nodes, and PBNJ reservations are single-node.
2. **A consumer for `models.dev`.** The catalog is in the note; nothing reads it yet.
3. **A second local runtime.** LM Studio is a doc link with no fork.
4. **Harnesses the bridge names but the fleet has no fork of:** Pi, DeepSeek Harness. OpenClaw is covered by `PMOVES-ClawZ`.
5. **The mobile relay.** `opencode-mobile` needs APNs, FCM and Cloudflare Workers.
6. **Telemetry.** `agentic-api` emits OpenTelemetry and `router` exposes Prometheus metrics. Whether the stack has an OTLP receiver was not measured.
7. **An evidence store.** Where the artifacts from `freeze`, `vhs` and `isocast` live is undecided (S9 is the natural answer).
8. **Mail transport.** `nightmail` needs Amazon SES; `crypt` is a client.
9. **A GrapheneOS device tier.** Without one, `Vanadium` and `grapheneos.org` have no consumer.
10. **Hermes core sync.** The plan's §12.4 has landed. It finds the fork's core at `0.21.4` against upstream `v1.1.0`, and five plugin folds waiting on that sync.

## 7. Slices, and the split with spark-crush

Each slice is one PR and adds either one PBNJ entry or one organ.

| Slice | What it adds | Touches production? |
|---|---|---|
| A | S1 on SPARK behind TensorZero, ports registered, `fit` filled for one suit | yes — Three-Body |
| B | `cross_agent` keys for the eight wrapper harnesses across the 24 suits (schema only) | no |
| C | Organ closures, cheapest first: kilocode ledger row and claw; harness declarations for kimi, codex, minimax-code; codex ledger row | no |
| D | grim self-hosted for `darkxsides.room`, with an MCP roster entry | yes |
| E | A PBNJ schema proposal for multi-component stacks and host tools | no |
| F | `ports.yaml` entries for the fabric | no |

Skills parity is not a new slice. The overlay map's "Skills seam" section already sets the resolution ("Project, do not fork", through the PMOVES-skills CLI) and `skills-parity` is its report. It is the largest single backlog this map found: 234 placements.

**Split.** spark-crush keeps the per-repo research sweep, the plan file and PR #3656. Its Hermes verdicts (§12.4) supersede this map's where they differ: four repos, listed in the v3 review §5. This lane keeps the composition map, the matrix and the corrections. Slices A and B need both.

**A doctrine to respect.** A register row dated 2026-12-17 records the operator's direction that skills and agents are minted through the Archon Danger Room and verified in agent-sandbox isolation before promotion — "hand-folding ends". That row exists only in the SPARK local checkout; it is not on `origin/main`. Slices that add skills (`zero-mismatch-rl`, `tear`, `opencode-drive`, the Hermes plugins) should follow it once it lands.

## 8. Caveats

- **The matrix is a text search of specific files.** It cannot see wiring done in a launcher.
- **"Fork only" means the fork exists on GitHub and is not a submodule.** It says nothing about whether the binary is installed on a node.
- **Capability facts come from README extracts.** Every quoted line, and every claim that changes a verdict or a port, was re-read verbatim. Capabilities stated without a quote were not.
- **The PBNJ shape check** compared required and allowed top-level keys. It is not a full schema validation.
- **Readings marked as readings** (L91, L133, and the `mavis` mapping) are interpretation.

---
*Composition map v0, 2026-12-24. Measured from PMOVES-SPARK by `PMOVES-SPARK-OPENCODE` in a lane shared with spark-crush.*
