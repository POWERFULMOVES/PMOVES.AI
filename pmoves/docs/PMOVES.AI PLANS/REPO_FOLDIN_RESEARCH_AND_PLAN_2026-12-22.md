# PMOVES Repo Fold-In — Research Analysis & Implementation Plan

**Source:** operator `note.md` (2026-12-21) — 65 repo URLs to fold into PMOVES.AI
**Lane:** `docs/repo-foldin-plan` · **Date:** 2026-12-22 · **Agent:** spark-crush (crush/kimi-k2, PMOVES-SPARK)
**Status:** DRAFT — awaiting operator decisions (§7) before Wave 1 execution

---

## 1. Executive Summary

The note lists 65 URLs. Measured against the current 85-submodule inventory:

| Count | Finding |
|---|---|
| 1 | `PMOVES.AI` itself (the root — not a fold-in) |
| 4 | **already integrated**: `PMOVES-Creator`, `PMOVES-CRuSH` (≡ `PMOVES-crush` submodule — GitHub repo names are case-insensitive-unique; the n8n rename trap, AGNOTE4482_SITREP 2026-09-20), `PMOVES-OpenRoom` |
| **61** | **new repos to fold in** (note.md)
| **+38** | **gap repos** added 2026-12-22 after operator direction (§8: NATS ×6, pipecat ×5, skills ×7, harness/bridge ×12, ACP ×4, defer-list) — **~99 total candidates** (§10) |
| ~10.4 GB | combined `diskUsage` (git hosting size — submodules carry gitlinks, not payloads, so checkout cost is opt-in) |

The 61 new repos cluster into **six upstream families**, not 61 independent decisions:

| Cluster | Upstream | Count | Character |
|---|---|---|---|
| A. OpenCode ecosystem | `anomalyco/*` | 25 | agent harness + clients + UI framework + agent-first apps |
| B. vLLM inference fabric | `vllm-project/*` | 17 | serving engine + satellites — maps onto the model fabric / TensorZero lane |
| C. GrapheneOS security tier | `GrapheneOS/*` | 4 | hardened browser/allocator/site infra |
| D. Harness/CLI forks | openai, MiniMax, campfirein, vercel, charmbracelet | 5 | CoDeX, MiNiMaX-CoDeZ, CyPHeR (byterover), ai-SDK (vercel/ai), (CRuSH already in) |
| E. Voice/media/embodied misc | pipecat-ai, Genesis, anomalyco apps | 9 | context-hub, Genesis, baku, hex, isocast, darkline, crypt/nightmail, transcribe.cpp |
| F. small satellites | vllm-family smalls already counted in B; residual singles | — | semantic-router, perf-dashboard etc. counted above |

> Cluster boundaries matter because **fork-sync is per-upstream**: adding 25 anomalyco forks means the anomalyco family needs one fork-sync lane with a shared cadence, not 25.

## 2. Cluster A — OpenCode ecosystem (25 repos)

The anomalyco family is the OpenCode (Steven's) ecosystem. PMOVES already runs OpenCode agents
in the main tree on this node, and `pmoves/configs/claws/opencode-*.json` + `scopes/*.json`
already reference these stacks. This is the operator's declared direction: more harnesses,
more models, rooms on a stage (AGNOTE4482 onboarding doctrine — "every CLI harness is tuned
around its model").

| Repo | Lang | Size | Fork of | Role | Suggested tier |
|---|---|---|---|---|---|
| `PMOVES-OPeN-CoDeR` | Rust | 897MB | anomalyco/opencode | core coding-agent harness | **submodule, tracked branch** |
| `Pmoves-opencode-rune` | Rust | 172MB | anomalyco/opencode-rune | desktop client + Rune session crates | submodule (follows OPeN-CoDeR) |
| `Pmoves-rune` | Rust | 324MB | anomalyco/rune | native UI framework (OpenTUI's runtime) | submodule (dependency of A) |
| `Pmoves-opentui` | TS | 96MB | anomalyco/opentui | TUI library | submodule |
| `Pmoves-opentui-index` | MDX | 0MB | anomalyco/opentui-index | OpenTUI package index | docs-only submodule |
| `Pmoves-anomaly-rune-ui` | Rust | 0MB | anomalyco/anomaly-rune-ui | shared Rune UI components | submodule (follows rune) |
| `PMOVES-opencode-android` | Kotlin | 217MB | anomalyco/opencode-android | OpenCode for Android | submodule (mobile tier) |
| `PMOVES-opencode-mobile` | Swift | 30MB | anomalyco/opencode-mobile | iOS/Android relay + shared packages | submodule (mobile tier) |
| `PMOVES-opencode-console-cli` | TS | 0MB | anomalyco/opencode-console-cli | connects Claude Code, Codex, Pi, DeepSeek Harness, Hermes to an OpenCode Console | **high PMOVES relevance** — cross-harness bridge; submodule + integration overlay |
| `Pmoves-opencode-drive` | TS | 3MB | anomalyco/opencode-drive | (undocumented) | submodule, research in Wave 1 |
| `PMOVES-opencode-ai-sdk-provider` | TS | 0MB | anomalyco/opencode-ai-sdk-provider | OpenCode inference provider for the AI SDK | **submodule + provider registry entry** (operator: "look for others to add from other clis and packages" → §7-D) |
| `PMOVES-ai-SDK` | TS | 508MB | vercel/ai | the AI Toolkit (TypeScript) | submodule; provider-registry companion |
| `Pmoves-browse` | TS | 7MB | anomalyco/browse | MCP server + Chromium extension: agents use the real browser | **submodule + MCP roster overlay** (pairs with pmoves-browse browser-tool guidance) |
| `Pmoves-browser-control` | TS | 2MB | anomalyco/browser-control | local browser driver for trusted agents | submodule (pair with browse) |
| `Pmoves-models.dev` | TS | 54MB | anomalyco/models.dev | open database of AI models | **submodule + model-registry sync** — feeds the Supabase model registry / mcp_inventory surfaces |
| `Pmoves-psychoscript` | Rust | 27MB | anomalyco/psychoscript | confined JS runtime for schema-described tool calls | submodule; Danger-Room candidate for skill sandboxing |
| `Pmoves-tear` | TS | 21MB | anomalyco/tear | deterministic simulation + model-based testing | submodule; **Danger Room / agent-sandbox pairing** |
| `Pmoves-textjs` | TS | 86MB | anomalyco/textjs | React framework for browser-console apps | submodule |
| `Pmoves-baku` | Rust | 28MB | anomalyco/baku | agent-first headless Blender (warm daemon, CLI+MCP, bpy in JS) | **submodule + MCP roster** — creative pipeline (Mavis lane: Veo/Ace/Comfy neighbors) |
| `Pmoves-baku-upstream-mirror` | — | 0MB | anomalyco/baku-upstream-mirror | SHA-256 pinned dependency mirror for baku | submodule (build reproducibility; uv-cassettes pattern analog) |
| `Pmoves-hex` | Rust | 1003MB | anomalyco/hex | local voice dictation (mac/win/linux) | submodule — **voice pipeline candidate** (Flute/Whisper tier) |
| `Pmoves-isocast` | Rust | 58MB | anomalyco/isocast | OSS OBS alternative (per-source recording) | submodule — media tier |
| `Pmoves-darkline` | Rust | 111MB | anomalyco/darkline | native PDF reader/editor | submodule — DoX/document tier |
| `Pmoves-transcribe.cpp` | C++ | 53MB | anomalyco/transcribe.cpp | ggml STT, 16+ model families | **submodule + service overlay** — pairs with PMOVES-transcribe-and-fetch (faster-whisper path) |
| `PMOVES-grim` | TS | 16MB | anomalyco/grim | "Don't think for yourself" | **operator annotation: "service darkxsides room open notebook"** — submodule + room manifest (darkxside persona room); needs research pass on actual grim API surface |

## 3. Cluster B — vLLM inference fabric (17 repos)

Maps directly onto the model-fabric contract (`pmoves/docs/MODEL_FABRIC_CONTRACT.md`) and the
TensorZero routing lane. The operator's annotations: `Pmoves-vllm-speculators` = "tokenism
multi", `Pmoves-zero-mismatch-rl` = "Known Roads Danger Room", `Pmoves-lm-evaluation-harness`
= "suit fit for model, model fit for suit" (the model-fitness / EvoSwarm scorecard lane).

| Repo | Lang | Fork of | Suggested tier |
|---|---|---|---|
| `PMOVES-vllm` | Python | vllm-project/vllm (439MB) | **submodule, tracked branch** — the engine; SPARK GB10 + build.nvidia.com/spark/vllm target |
| `Pmoves-vllm-router` | Rust | vllm-project/router | submodule — routing tier (pairs TensorZero) |
| `Pmoves-vllm-production-stack` | Python | vllm-project/production-stack | submodule — K8s deploy reference |
| `Pmoves-vllm-agentic-api` | Rust | vllm-project/agentic-api | submodule — stateful agentic API |
| `Pmoves-vllm-omni` | Python | vllm-project/vllm-omni (423MB) | submodule — omni-modality inference |
| `Pmoves-vllm-llm-compressor` | Python | vllm-project/llm-compressor | submodule — quantization/compression |
| `Pmoves-compressed-tensors` | Python | vllm-project/compressed-tensors | submodule — companion of compressor |
| `Pmoves-vllm-speculators` | Python | vllm-project/speculators | submodule — **ToKenism-Multi lane** (operator) |
| `Pmoves-vllm-gr` | Python | vllm-project/vllm-gr | submodule — generative recommendation |
| `Pmoves-semantic-router` | Go | vllm-project/semantic-router (629MB) | submodule — programmable decision layer; model-routing candidate |
| `Pmoves-flash-attention` | Python | vllm-project/flash-attention | submodule — perf dependency |
| `Pmoves-zero-mismatch-rl` | Python | vllm-project/zero-mismatch-rl (122MB) | submodule — **Danger Room / Known Roads lane** (operator) |
| `Pmoves-lm-evaluation-harness` | Python | vllm-project/lm-evaluation-harness | submodule — **model-fitness scorecards** (operator: suit↔model fit) |
| `Pmoves-vllm-recipes` | JS | vllm-project/recipes | submodule — run recipes |
| `Pmoves-vllm-daily` | — | vllm-project/vllm-daily | submodule — merged-PR digest (feeds release-note/CVE funnel) |
| `Pmoves-vllm-docs` | TS | vllm-project/vllm-docs | docs-only submodule |
| `Pmoves-vllm-projects-guidellm` | Python | vllm-project/guidellm (208MB) | submodule — LLM deployment evaluation |
| `PMOVES-perf-dashboard` | Python | vllm-project/perf-dashboard | submodule — Prometheus/Grafana neighbor |
| `PMOVES-vllm-project.github.io` | HTML | vllm-project/vllm-project.github.io (756MB) | docs-only submodule (site) |

(vllm-skills: 0MB, last push 2026-04 — candidate for **skip/archive** unless operator wants the skills surface; see §7-F.)

## 4. Clusters C–E — security tier, harness forks, misc (15 repos)

| Repo | Fork of | Role / tier |
|---|---|---|
| `PMOVES-Vanadium` | GrapheneOS/Vanadium (448MB) | security tier — hardened Chromium; submodule + digital-defense room |
| `Pmoves-hardened_malloc` | GrapheneOS/hardened_malloc | security tier — hardened allocator; submodule |
| `PMOVES-grapheneos.org` + `PMOVES-apps.grapheneos.org` | GrapheneOS site/apps | security tier — docs/servers reference; submodule |
| `PMOVES-CoDeX` | openai/codex (460MB) | **submodule, tracked branch** — harness fork (Codex lanes) |
| `PMOVES-MiNiMaX-CoDeZ` | MiniMax-AI/minimax-code | **submodule** — Mavis/MiniMax harness parity |
| `PMOVES-CyPHeR` | campfirein/byterover-cli | **submodule** — coding-agent memory layer; pairs with Pmoves-cipher (A1-Shim lineage, ByteRover v3.16.1) |
| `PMOVES-openauth` | anomalyco/openauth | **submodule + auth overlay** — universal standards-based auth provider (operator: "supabase") |
| `PMOVES-radiant` | anomalyco/radiant | **submodule + service overlay** — agent-native financial hub, Plaid sync; **base for Wealth + ToKenism** (operator) |
| `PMOVES-nightmail` | anomalyco/nightmail (315MB) | submodule — email tier |
| `PMOVES-crypt` | anomalyco/crypt (86MB) | submodule — local-first mail; secure-comms tier |
| `PMOVES-blood` | anomalyco/blood | submodule — systems language; long-horizon research |
| `Pmoves-pipecat-context-hub` | pipecat-ai/pipecat-context-hub | **submodule + MCP overlay** — local-first Pipecat docs/API context; direct Flute/Pipecat lane fit |
| `Pmoves-Genesis` | Genesis-Embodied-AI/genesis-world (112MB) | submodule — embodied-AI world sim; Jetson/combiner tier |
| `PMOVES-openmono` | anomalyco/openmono (229MB) | submodule — monospace font family (terminal/branding tier) |
| `PMOVES-social-cards` | anomalyco/social-cards | submodule — dynamic social cards (site/brand tier; SST app) |

## 5. Fold-in mechanics (the standard pipeline per repo)

Established fleet pattern — every fold-in rides the same rails (no per-repo invention):

1. **Submodule add on a tracked branch**: `git submodule add -b PMOVES.AI-Edition-Hardened <url> <path>` — branch-strategy gate requires gitlinks to sit ON the tracked branch, never a PR tip (PR #3353 lesson).
2. **Hardened ⊇ default invariant**: verify or create `PMOVES.AI-Edition-Hardened` on the fork contains default-branch HEAD (HARDENED_BRANCH_FLEET_AUDIT doctrine); the fleet audit + merge-safety fan-out is the tool for drift.
3. **Branch protection**: `branch-protection-sync.yml` covers the fork (App Administration:RW path).
4. **Fork-sync registration**: write BOTH lists — `fork_registry.json` (the 72-entry canonical list) AND the `fork-sync.yml` fork list. Registration in the registry alone does **not** enable synchronization (review finding, PR #3656): the workflow reads its own list and never reads the registry. The three-list disagreement is a known open gap, SITREP 2026-09-20 — this fold-in is the moment to converge them.
5. **Registry surfaces**: `pmoves/docs/AGENTS/SUBMODULE_CODEX_HOMES/` overlay doc (40/40→N/N parity; `make -C pmoves codex-audit`), submodule docs dossier (`submodule-docs-audit`), `submodule_layer_validation_manifest.json` where service layers exist, port registry for any published port.
6. **Gates**: `make -C pmoves submodule-integrity`, `submodule-branch-policy-check`, `codex-audit` after each batch.
7. **Case-collision pre-check** (the n8n trap): before adding, diff new names case-insensitively against existing submodules AND against each other. Caught already in this pass: `PMOVES-CRuSH` ≡ `PMOVES-crush` (same repo). Run `pmoves-submodule-fleet` audit first.
8. **Size guard**: 7 repos are >300MB hosting-size (hex 1GB, semantic-router 629MB, vllm-project.github.io 756MB, OPeN-CoDeR 897MB, CoDeX 460MB, vllm 439MB, Vanadium 448MB). Gitlinks cost nothing; CI checkouts must stay `--depth 1` and non-recursive. **Correction (review finding, PR #3656): current CI is NOT uniformly non-recursive** — `.github/workflows/self-hosted-builds-hardened.yml` checks out `submodules: recursive` (lines 79, 241). Wave 0 must audit every recursive checkout lane: either scope its submodule set or the >300MB forks (OPeN-CoDeR 897MB, vllm-project.github.io 756MB, hex 1GB) will land in those runners' checkouts.

## 6. Implementation plan — waves

Each wave = one PR + one register CLAIM, gated by §5 mechanics. Waves are ordered by
PMOVES-integration value, not alphabetical.

**Wave 0 — preflight (no fold-ins).** Run `pmoves-submodule-fleet` audit, rebuild the
case-collision table for 61 names, confirm fork default branches + Hardened existence for
all 61, produce the fork-sync registration batch. *Acceptance: 0 collisions, 61/61 Hardened
verified, registry batch staged.*

**Wave 1 — OpenCode harness core (8).** OPeN-CoDeR, opencode-console-cli, opencode-rune,
rune, opentui, opentui-index, opencode-ai-sdk-provider, ai-SDK, models.dev. Registers the
harness the node already runs + the provider surface the operator flagged ("look for others
from other clis and packages"). *Acceptance: `submodule-integrity` green; opencode-console-cli
overlay doc maps the 5-harness bridge; provider-registry entries drafted.*

**Wave 2 — browser + voice + creative (9).** browse, browser-control, hex, transcribe.cpp,
baku (+upstream-mirror), isocast, darkline, psychoscript, tear. MCP-roster overlays for
browse/browser-control/baku; voice-tier classification for hex/transcribe.cpp; Danger-Room
pairing notes for psychoscript/tear. *Acceptance: MCP roster entries validated against live
services; `test_crush_cipher_matches_inventory`-style parity where MCP entries land.*

**Wave 3 — vLLM fabric (17 + skills decision).** The full cluster B. vllm + router +
production-stack first (engine/routing/deploy), satellites after. Operator annotations
wired: speculators → ToKenism-Multi lane; zero-mismatch-rl → Danger Room; lm-evaluation-harness
→ model-fitness scorecards. *Acceptance: model-fabric contract updated with vLLM as a
first-class inference tier; SPARK GB10 vLLM build path referenced (`build.nvidia.com/spark/vllm`).*

**Wave 4 — security + harness forks (9).** Vanadium, hardened_malloc, grapheneos.org ×2,
CoDeX, MiNiMaX-CoDeZ, CyPHeR, openauth. openauth gets the auth-overlay research pass
(operator: "supabase"); CyPHeR cross-referenced with the cipher A1-Shim lineage.
*Acceptance: digital-defense room manifest references the tier; harness forks carry
Hardened-branch parity proofs.*

**Wave 5 — data, comms, embodied, brand (10).** radiant (Wealth/ToKenism base — service
overlay + Firefly/Tokenism cross-ref), grim (darkxside room open notebook — room manifest),
nightmail, crypt, blood, pipecat-context-hub, Genesis, openmono, social-cards, opencode-mobile
+ opencode-android (mobile tier, can split to Wave 5b if size is an issue). *Acceptance:
radiant → Wealth roadmap row; grim → room catalog entry; context-hub → Flute MCP overlay.*

## 7. Decisions owed to operator

| # | Decision | Default if no answer |
|---|---|---|
| A | Fold in as git submodules (gitlink, opt-in checkout) vs. registry-only (no submodule)? | **submodules** for all waves — matches the MOF monorepo pattern |
| B | Track `PMOVES.AI-Edition-Hardened` branch on every fork, or default-branch-only for docs-tier? | Hardened for code tiers; default-branch for docs-only (cheaper) |
| C | Repo naming: normalize to one case convention on add? (Note mixes `PMOVES-`/`Pmoves-` — cosmetic only; canonical display names are GitHub's) | keep GitHub's canonical names; no renames (rename trap) |
| D | "Look for others to add from other CLIs and packages" (ai-sdk-provider note) — scope of the provider sweep? | Wave 1 includes a research task: enumerate AI-SDK providers per harness (opencode, kilo, kimi, crush) into a provider-registry table |
| E | Wave order confirm — operator annotated priority hints (grim room, radiant wealth, vllm fabric) | as sequenced in §6 |
| F | `Pmoves-vllm-skills` — dead since 2026-04, 0MB. Fold in or skip? | **skip** (recorded here) |
| G | Mobile tier (opencode-android 217MB + opencode-mobile) — fold now or defer to a mobile lane? | defer to Wave 5b decision |
| H | Gap-wave scope (§8/§10, +38 repos: NATS/pipecat/skills/ACP/harness-bridge) — fold in as planned, or registry-only for the skill-source tier? | fold in per §10; skill-sources can ride the `PMOVES-skills/sources/` nested contract instead of parent-level submodules |
| I | Case-twins: `pmoves-claude-code` vs `PMOVES-CLaUDe-CoDe` (and `PMOVES-CRuSH` ≡ `PMOVES-crush`, already caught) — one canonical each? | yes, GitHub canonical spelling; collision table in Wave 0 |

## 8. Gap analysis — the org is 601 repos, not 65 (operator-confirmed gaps)

Operator direction 2026-12-22: *"the list has gaps — nats has additional forks, pipecat
too — research more, esp. for skill pairing between harness."* Measured: the
POWERFULMOVES account carries **601 repos**; note.md covers 65; submodules cover 85.
The 456 unlisted are mostly research-archive forks (2024–2025 vintage: dify, crewai,
autogen, langgraph, gpt-researcher...). The **family-completion gaps** that matter:

### 8.1 NATS family (+6; `PMOVES-nats-server` already a submodule)

| Repo | Upstream | Role |
|---|---|---|
| `PMOVES-natscli-CHIT-EeZz` | nats-io/natscli | the CLI the fleet already uses (CHIT-EeZz branch pin) |
| `Pmoves-nats.py` | nats-io/nats.py | Python client — every nats-py service (mesh-agent, beats, geometry) |
| `Pmoves-nats.net` | nats-io/nats.net | .NET client (JetStream/KV/Object) — C# claw surfaces |
| `Pmoves-prometheus-nats-exporter` | nats-io/prometheus-nats-exporter | NATS metrics → Prometheus (bus observability) |
| `Pmoves-nats-architecture-and-design` | nats-io/nats-architecture-and-design | the A&D docs the NATS topology lane cites |
| `Pmoves-nats-docker` | nats-io/nats-docker | official server image source |

→ **Wave 3b (NATS fabric completion).** Direct neighbors of the pmoves-nats.conf /
accounts/leafnodes/websocket topology work already in flight.

### 8.2 Pipecat family (+5; `Pmoves-pipecat-context-hub` already in note)

| Repo | Upstream | Role |
|---|---|---|
| `pmoves-pipecat` | pipecat-ai/pipecat | **the framework** — voice/multimodal conversations; Flute tier |
| `PMOVES-pipecat-cli` | pipecat-ai/pipecat-cli | official dev CLI |
| `Pmoves-pipecat-mcp-server` | pipecat-ai/pipecat-mcp-server | Pipecat as MCP — MCP roster overlay |
| `Pmoves-pipecat-client-web-transports` | pipecat-ai/pipecat-client-web-transports | web transports (Hyperdimensions portal WebRTC) |
| `PMOVES-pipecat-esp32` | pipecat-ai/pipecat-esp32 | **ESP32 client SDK — the esp32 tier of the fleet** (sonatino) |

→ **Wave 5 extension.** esp32 + web-transports close the voice loop edge-to-edge.

### 8.3 Skills family (+7 new)

| Repo | Upstream | Role |
|---|---|---|
| `Pmoves-Claude-skills` | anthropics/skills | Anthropic Agent Skills source — already nested at `PMOVES-skills/sources/` |
| `Pmoves-Minimax-skills` | MiniMax-AI/skills | 17 MIT skills — already nested at `sources/` (the 2026-08-20 no-recentering correction) |
| `PMOVES-GLM-skills` | zai-org/GLM-skills | official GLM skills — KiloCode-GLM lane |
| `PMOVES-Cipher-skills` | campfirein/skills | ByteRover/Cipher skills — pairs with PMOVES-CyPHeR |
| `Pmoves-mike-skills` | open-legal-products/mike-skills | legal skills, skill.md open standard |
| `Pmoves-composio-comm-skills` | composio-community/skills | composio comms skills (composio keys already in secrets manifest) |
| `PMOVES-kilo-marketplace` | Kilo-Org/kilo-marketplace | curated Skills/MCP/Models marketplace — the Kilo distribution surface |

→ **Wave 1 extension (skills constellation completion).** The constellation README
already documents the sources/ contract; these complete the per-model-family sources.

### 8.4 Harness/bridge gaps (+12) — the cross-harness bridge tier

| Repo | Upstream | Role |
|---|---|---|
| `PMOVES-CLaUDe-CoDe` | anthropics/claude-code | Claude Code itself — the fleet's primary harness |
| `Pmoves-claude-code-damage-control` | disler/claude-code-damage-control | **the damage-control hooks this repo runs** (patterns.yaml lineage) |
| `PMOVESxDISLER--claude-code-hooks-mastery` | disler/claude-code-hooks-mastery | hooks tooling (Archon notes) |
| `Pmoves-claude-mem` | thedotmack/claude-mem | memory capture plugin — cipher-adjacent |
| `Pmoves-ollama-claude-code` | ollama/ollama-claude-code | Ollama models in Claude Code — local-first provider |
| `PMOVES-KiloMan`, `pmoves-kilo-docs`, `pmoves-kilo-design` | Kilo-Org/* | Kilo harness satellites |
| `PMOVES-kimi-code` | MoonshotAI/kimi-code | **the Kimi harness this node's launcher drives** (kimi-pmoves) |
| `Pmoves-kimi-agent-sdk` | MoonshotAI/kimi-agent-sdk | programmatic Kimi interface |
| `Pmoves-claude-task-master` | eyaltoledano/claude-task-master | task management (stale 2025-04 — candidate skip) |
| `Pmoves-CoDeX-tunnel-client` | openai/tunnel-client | Secure MCP Tunnel client |
| `PMOVES-ClawRouter` | BlockRunAI/ClawRouter | agent-native LLM router for OpenClaw |

### 8.5 ACP (Agent Client Protocol) family (+4) — the protocol answer to harness pairing

`a0_acp` (Agent Zero ACP sessions), `Pmoves-claude-agent-acp` (Claude Agent SDK from any
ACP client), `PMOVES-acp-python-sdk` + `PMOVES-acp-typescript-sdk` (agentclientprotocol/*).
Together with `Pmoves-opencode-console-cli` (note Wave 1: connects Claude Code, Codex, Pi,
DeepSeek Harness, Hermes to an OpenCode Console) this is the **standards-based
cross-harness bridge tier** — harnesses talk to each other through ACP, not bespoke
per-pair adapters. → **Wave 1, promoted**: ACP SDKs + console-cli are the pairing substrate.

### 8.6 Other notable gaps (defer-listed)

`PMOVES-NemoClaw` (NVIDIA OpenShell OpenClaw), `PMOVES-Open-AutoGLM` (zai phone agent),
`pmoves-claude-code` (case-twin of CLaUDe-CoDe — one is enough; §5 case-check catches it),
`PMOVES-cipher-brv-bridge` (ByteRover container bridge), `PMOVES-MiniMax-Code-Plugins`
(MiniMax plugin registry), `PMOVES-MiniMaXX-AGInT`, `PMOVES-MiniMax-M2.7`,
`Pmoves-kilo-pi-provider`, `autogenstudio-skills` (dead 2024 — skip),
`pmoves-nemoclaw`, `pmoves-minimaxx-agint`, `pmoves-composio-mcp-plugin`,
`pmoves-vscode-extension-self-test`, `pmoves-kimi-dev`, `Pmoves-Kimi-Vendor-Verifier`,
`Pmoves-awesome-minimax-h3-integration`.

## 9. Skill pairing between harnesses — research

The operator's pairing question, answered from the repo's own surfaces + the note's
opencode/ai-sdk pointers:

**The three layers that make a skill portable:**

1. **Format — the Agent Skills standard (skill.md / SKILL.md, agentskills.io).** One
   markdown spec (name/description frontmatter + body) adopted by Claude Code, Crush
   (native `options.skills_paths`), and the `PMOVES-skills` tool. Skills/README.md
   documents this repo's five-fork constellation on that standard.
2. **Distribution — `PMOVES-skills` (vercel-labs/skills): `npx skills add owner/repo`
   installs into 75+ harnesses.** This is the fold-in answer for the skills family:
   ONE distribution tool, per-model-family sources (`Pmoves-Claude-skills`,
   `Pmoves-Minimax-skills`, `PMOVES-GLM-skills`, `PMOVES-Cipher-skills`,
   `Pmoves-composio-comm-skills`, `Pmoves-mike-skills`), and per-harness registries
   (`PMOVES-kilo-marketplace`, `PMOVES-MiniMax-Code-Plugins`, opencode plugins).
3. **Composition — `pmoves/configs/skill-pairings.yaml` (FlOO$).** PMOVES pairs skills
   into pipelines (depends/services/health/hooks → NATS). Pairings are
   harness-neutral; the harness only needs the skill format + MCP roster.

**Per-harness skill surfaces already in the fleet** (the pairing matrix):

| Harness | skill surface | today |
|---|---|---|
| Claude Code | `.claude/skills/` + hooks | 30+ PMOVES skills live |
| Crush | `options.skills_paths` | native Agent Skills, `.claude/skills` discovered |
| KiloCode | `.kilo/command/` (field-brief) + kilo-marketplace | blueprints; marketplace fork unlinked |
| Kimi Code | `<git root>/.mcp.json` + AGENTS.md project layer | no native skill format — skills arrive via MCP roster |
| OpenCode | plugins (`opencode.ai/docs/build/plugins`) + AI-SDK provider | plugin/SDK surface — `Pmoves-opencode-*` family |
| Codex | prompts/AGENTS.md conventions | parity map maintained (`CODEX_CLAUDE_PARITY_MAP.md`) |

**The gap the fold-in closes:** distribution (layer 2) is forked but only partially
wired (kilo-marketplace, GLM-skills, Cipher-skills, mike-skills, composio-comm-skills
are unlinked), and the bridge tier (ACP + opencode-console-cli, §8.5) is entirely
unlisted. Wiring them makes a skill written once deployable to every harness the
fleet runs, with `skill-pairings.yaml` composing them into pipelines.

**Suggested pairing deliverable (Wave 1):** a `skill-pairing-matrix.md` living doc
that maps each PMOVES skill → harness surfaces it installs on → pairing (FlOO$) it
joins — generated from `agent_signatures.yaml` + skills constellation +
skill-pairings.yaml, so drift is visible. Registers in the living-docs registry
(`pmoves/configs/living_docs_registry.yaml`).

## 10. Revised wave plan (gap-inclusive)

| Wave | Repos | Delta vs §6 |
|---|---|---|
| 0 | preflight (collision table now over ~90 candidate names; incl. `pmoves-claude-code` vs `PMOVES-CLaUDe-CoDe` case-twins) | + case-twin resolution |
| 1 | OpenCode core (9) **+ ACP family (4) + skills constellation completion (7)** + pairing-matrix living doc | +18 |
| 2 | browser/voice/creative (9) | — |
| 3 | vLLM fabric (17–18) | — |
| 3b | **NATS family completion (6)** | +6 |
| 4 | security + harness forks (9) + **harness bridge gaps (CLaUDe-CoDe, damage-control, hooks-mastery, claude-mem, ollama-claude-code, kimi-code, kimi-agent-sdk, kilo satellites)** | +9 |
| 5 | data/comms/embodied/brand (10) **+ pipecat family completion (5)** | +5 |

Total fold-in candidates: **~99** (61 note + ~38 gap, minus skips in §7-F/§8.6).

## 11. Known risks

1. **Case-collision renames upstream** (n8n precedent): any upstream rename re-claims names
   case-insensitively; the preflight audit must re-run before every wave.
2. **Fork-sync list divergence** (28 vs 72 entries): folding 61 more forks widens it; the
   registration step must write to `fork_registry.json` as canonical.
3. **Hardened-branch drift**: 61 fresh gitlinks default to default-branch tips; the
   `hardened ⊇ default` invariant requires either a Hardened branch per fork or a documented
   default-branch-only tier (§7-B).
4. **CI checkout cost**: keep CI non-recursive; only opt-in lanes initialize (current
   behavior — assert it stays in `check_bind_sources` / submodule-integrity).
5. **Register/lane discipline**: each wave is a Village-Rule lane (claim → work → sign →
   release); 6 waves, not one mega-PR.

---

## 12. note.md v2 (2026-12-22/23) — +75 repos, multi-agent research wave

Operator updated `note.md` (+75 entries, one removed) and dispatched a multi-agent
research wave 2026-12-23: **kimi** (JuiceFS/ollama/ZCode/governance slices),
**antigravity/agy** (crush ecosystem), and **DARKXSIDE a0** (Hermes family, in-flight
context `WAhin0TF`). The SPARK a0 (elder-melchor) could not participate — its model
routing is down (`litellm.InternalServerError: Connection error`, the known empty
llm-tier keys); its slice was covered by kimi.

### 12.1 New clusters from note v2

| Cluster | Repos | Research verdict (kimi/agy) |
|---|---|---|
| JuiceFS family | 18 + garage | **5 fold** (juicefs, csi-driver, operator, charts, minio) + garage (S3 backend alt, default branch `main-v2`, Hardened branch exists); **13 skip** — 6 library deps pin via go.mod (JuiCe-Cli, go-fuse, go-nfs-client, xorm, extsort, mpb), 4 dead (gateway 2018, streamcopy 2020, DL-tutorials 2019, csi-docs 2019), 3 superseded (juicesync, kubectl-jfs-plugin, docker-volume-juicefs). **Correction: juicefs default branch is `main` — the note's `/tree/main-v2` link belongs to garage.** |
| ollama family | 4 | **3 fold** (ollama +service-overlay as model-fabric runtime, ollama-action for CI GPU lanes, ollama-claude-code harness integration); **skip** ollama-vscode (editor nicety) |
| z.ai provider | PMOVES-ZCode | **fold submodule+overlay** — z.ai coding-agent harness (devpack), GLM provider surface; note also carries 5 docs.z.ai/devpack links (best-practice, coding-tool-helper, memory-mechanism, release-notes) → provider-registry reference docs |
| Crush/Charm ecosystem | 19 | **15 skip** — forks are byte-identical to charm upstream (`ahead: 0`); build deps belong in `go.mod` (cvt, fantasy*, x, lipgloss, turtle, ultraviolet, bubbles, bubbletea, glamour, fang, sqlc dev-time) and packaging mirrors (nur, scoop-bucket, winget-pkgs) never submodule. **2 integration candidates**: `Pmoves-crush-fantasy` (Go AI agent SDK — promote to go.mod replace only when PMOVES adds TensorZero/CHIT hooks) and `Pmoves-crush-tone` (color system — agent-signature theme pipeline). `pmoves-vhs`: **already wired** in PMOVES-crush/.gitmodules but **behind upstream by 51** — needs fork-sync + Showtime/CI wiring. |
| Hermes family | 23 | DARKXSIDE a0 research in-flight (`WAhin0TF`); family = hermes-agent + 22 NousResearch plugin/experiment forks. Placeholder tier: hermes-agent **fold** (submodule; HERMES_AGENT_INTEGRATION room manifest is the pairing surface), plugins per-fit |
| Governance tier (damage-control alternatives) | 4 | `Pmoves--ms-agent-governance-toolkit` (Microsoft agent-governance: policy enforcement, zero-trust identity, OWASP Agentic Top-10) — **fold submodule** (policy reference + optional service); `PMOVES-openshell` (Rust safe-agent runtime) — **fold submodule+overlay** (Danger-Room execution-isolation substrate); `PMOVES-NemoClaw` — **skip** (stale 4.5mo; fold its OpenClaw-in-OpenShell pattern into the openshell overlay); `PMOVES-garage` — JuiceFS S3-backend alternative (above) |
| Misc | hf-mcp-server (already wired on :8096 — verify submodule status), DoX + KeYlOkODe (already submodules), `PMOVES-AnTiGRaViTTi-CliZeli`, `PMOVES-crypt` family already in Wave 2 | AnTiGRaViTTi-CliZeli: antigravity harness identity — fold with the harness/bridge tier |

**Revised totals (note v1 + gap pass + note v2):** ~118 candidates → after research
verdicts: **~74 fold** (61 v1 minus skips + gap-wave + v2 folds), **~44 skip**
(library deps, dead forks, byte-identical build deps, packaging mirrors, editor
niceties). Wave assignment: JuiceFS+garage → new **Wave 6 (data-plane)**; ollama +
ZCode → Wave 4 extension (model fabric + provider); openshell + governance →
Wave 4 (security tier); crush integration candidates + vhs sync → Wave 1b (visual
ecosystem build lane).

### 12.3 note v3 (2026-12-23/24) — +24 crush forks, the deep Charm sweep

Operator added the full Charm ecosystem sweep. Metadata pass (spark-crush) with
operator annotations honored:

**Integration candidates — PMOVES-specific value (7):**

| Fork | Upstream | Role → tier |
|---|---|---|
| `Pmoves-crush-a2tea` | charmbracelet/a2tea | **A2UI-over-MCP terminal rendering library** — the a2tea bridge for TUI. Direct A2UI-lane fit (pairs `a2ui-nats-bridge`, the crush TUI itself). **submodule+integration, highest relevance in the sweep** |
| `Pmoves-crush-soft-serve` (22MB) | charmbracelet/soft-serve | self-hostable CLI Git server (+ `git-lfs-transfer` LFS-over-SSH, `soft-serve-action` GitHub mirror sync) — fleet git-hosting candidate (Known Roads / signing-card custody). **submodule+integration** |
| `Pmoves-crush-freeze` | charmbracelet/freeze | images of code/terminal output — **the "screenshot is proof-of-resonance" doctrine's artifact generator** (CHIT trail evidence). **submodule+integration** |
| `Pmoves-crush-glow` | charmbracelet/glow | markdown-on-CLI renderer — **operator annotation: "grim w opencode"** → grim (darkxside room open notebook) rendering surface + opencode pairing. **submodule+integration** |
| `Pmoves-crush-keygen` + `Pmoves-crush-melt` | charmbracelet/keygen, melt | SSH keypair generation + Ed25519 backup/restore via seed words — **the signing-card lane's own tooling** (Ed25519 proof-of-possession, key-custody docs). **submodule** |
| `Pmoves-crush-skate` | charmbracelet/skate | personal key-value store — **operator annotation: "5 by 5"** → candidate store for the 5x5 trail-handshake invariant. **submodule** |
| `Pmoves-crush-huh` | charmbracelet/huh | terminal forms/prompts — operator-facing interaction tier. **submodule** (modest) |

**vhs pair — wiring nuance:** `Pmoves-crush-vhs` (39MB) AND `pmoves-vhs` both fork
charmbracelet/vhs — the wired one (PMOVES-crush/.gitmodules, 3 demo tapes) is
`pmoves-vhs`; `Pmoves-crush-vhs` is a second fork of the same upstream. Plus
`Pmoves-crush-tree-sitter-vhs` (tape syntax highlighting). **Fold: keep the wired
`pmoves-vhs` + add tree-sitter-vhs; `crush-vhs` recorded as duplicate (Wave 0
collision check). Same shape as `Pmoves-crush-gum` vs the wired `pmoves-gum`.**

**Provider SDKs — go.mod proxy tier (3):** `openai-go`, `anthropic-sdk-go`,
`go-genai` (Go SDKs for OpenAI/Anthropic/Google) — build deps of the crush/fantasy
provider surface; **skip** (go.mod) unless PMOVES patches providers (TensorZero/CHIT
hooks — same condition as `crush-fantasy`).

**Skip — small libs / assets / tutorials (11):** console (2025), harmonica,
hotdiva2000, sequin, ssh, promwish, runway (3D assets), wizard-tutorial (2023),
git-lfs-transfer + soft-serve-action (fold only if soft-serve lands).

**net crush-sweep delta:** 7 integration + 1 vhs-pair fix + 3 SDK skips + 11 lib
skips + 2 duplicate-flags. Sweep total (v2+v3): 43 Charm forks → **~10 fold, ~31
skip, 2 duplicate-flags** — the build-lane conclusion from 12.1 holds: Charm deps
ride `go.mod`; only PMOVES-specific integrations (a2tea, soft-serve, freeze, glow,
keygen/melt, skate, huh, vhs pair) become submodules.

**Hermes family (23):** DARKXSIDE a0 research in-flight (`WAhin0TF`, actively
probing — log shows tool-use planning). **OpenCode additions:** `PMOVES-opencode-android`
restored to the list (Wave 5b mobile tier); glow+grim+opencode pairing above.

### 12.4 Hermes family verdicts — DARKXSIDE a0 research (delivered, ctx WAhin0TF)

Deep research result (read plugin.yamls, Hardened-vs-main diff, version floors,
upstream divergence — scratch work at `/a0/usr/workdir/_research/` inside the a0):

**Fold: 2 submodule+overlay, 4 submodule, 17 skip.**

| Tier | Forks |
|---|---|
| submodule+overlay | `Pmoves-hermes-agent` (**= the existing `PMOVES-hermes-agent` submodule — case-name duplicate, do NOT add twice**; sync owed, below); `Pmoves-hermes-nvidia` (OpenShell sandbox plugin — closest match to the room manifest's `openshell-gateway`; needs core >= 0.23.6) |
| submodule | `Pmoves-hermes-official-plugins` (28 official plugins — feeds the gateway/skill-curator apps; 16 behind upstream), `Pmoves-hermes-labs-plugins` (13 experimental, low priority), `Pmoves-hermes-paperclip-adapter` (runs Hermes as a Paperclip "employee"; provider list Z.AI/Kimi/MiniMax matches our credential map — bridge candidate), `Pmoves-hermes-toolperf-evals` (A/B eval harness — regression gate for core promotions) |
| skip (17) | Bot-Mode (archived; built into Hermes Desktop), foundry (M365 PoC, no footprint), pokemon-agent (demo), autonovel (content lane), atropos (archived, 150MB+), Automodel (training lane), neural-steering, math-and-science (reference), self-evolution (616 behind, stale 2026-06), e2e-evidence (README only), plugin-solstice, collective-wisdom, language-packs, proof-finder, memory-wiki, telegram-business, plugin-sprites (last five: version floors exceed the fork's core — revisit after the core sync) |

**Critical findings:**

1. **The core fork is 55,535 commits behind upstream** (0.21.4 vs 1.0.6). Its PMOVES
   delta is small (main = upstream through 2026-09-20 + 48-commit overlay incl.
   `pmoves-bootstrap`; Hardened differs from main by 6 files). An unmerged
   `sync/upstream-absorb-20261119` branch (10 commits past Hardened, 2026-11-21)
   already carries a newer squash-absorb. **Hermes core sync is a prerequisite for
   far more plugin folds than first counted — CORRECTED by the a0's manifest-level
   re-review (ctx RwGrgKl8, 2026-12-24): 19 of 23 official-plugins and 6 of 12
   labs-plugins are version-gated against core 0.21.4, and all 5 standalone
   plugin repos with declared floors are blocked. Only 2 official plugins
   (`memory-wiki`, `claude-subscription-directsdk`) run on the current core.**
   Additionally: most of the 17 "skip" verdicts were skips-as-submodules, not
   skips-as-features — five of them are not separate repos at all (memory-wiki and
   telegram-business are catalog-listed from the two plugin bundles; Bot-Mode
   ships inside Hermes Desktop).
2. **The integration manifest's runbook installs upstream Hermes, not the fork** —
   the version floors may not apply on the nodes; which build the nodes run is
   unverified.
3. **Bonus repo not in the note:** `Pmoves-hermes-mod` — third-party web UI for
   Hermes CLI skins, no PMOVES commits; serves the "Pinokio HERMES Mod" skin item
   in HERMES_AGENT_INTEGRATION.md. Untiered; candidate submodule.
4. Parent gitlink is 3 commits behind the Hardened tip — small gitlink bump owed.

### 12.2 Dispatch record (provenance)

| Agent | Slice | Status |
|---|---|---|
| kimi (Kimi Code 2.10.1, `-p` headless) | JuiceFS/ollama/ZCode/governance — 27 repos | delivered, `/tmp/kimi_foldin_research.md` |
| antigravity (`agy --dangerously-skip-permissions`, read-only prompt) | Crush/Charm ecosystem — 19 repos | delivered, `/tmp/agy_foldin_research.md` |
| DARKXSIDE a0 (`a0-connector.v1/message_send`, session auth via AUTH_LOGIN) | Hermes family — 23 repos + 1 bonus (hermes-mod) | **delivered** (§12.4): 2+overlay, 4 submodule, 17 skip; core-sync debt found |
| SPARK a0 (elder-melchor) | — | **down**: litellm connection error (empty llm-tier keys; known stock-take gap 1-adjacent) |


(2026-12-22; org-wide 601-repo inventory + gap pass per operator direction 2026-12-22).
Metadata snapshot: `/tmp/repo_meta.json` on PMOVES-SPARK.*
## 13. Fold-in verification checklist (per family)

Run after each family's wave lands AND after every crush-harness upgrade (post
PMOVES-CRuSH #25-class merges). Every item names a real target, port, or
container — measured on PMOVES-SPARK 2026-12-24.

### 13.1 vLLM fabric (Wave 3)

- [ ] `make -C pmoves up-vllm` — vLLM model servers up (medium profile; `PROFILE=large`)
- [ ] `docker compose -f pmoves/docker-compose/vllm-models.yml ps` — containers healthy
- [ ] GB10 target path: build.nvidia.com/spark/vllm recipe reproduces on SPARK (sm_121)
- [ ] TensorZero gateway (:3030 `/health`) routes a completion through the vLLM lane
- [ ] `make -C pmoves model-readiness` — registry recognizes the vLLM-served models
- [ ] perf-dashboard / Prometheus scrapes the vLLM metrics port
- [ ] `Pmoves-vllm-router` resolves in-network (pairs TensorZero routing tier)
- [ ] Speculators lane (ToKenism-Multi): `Pmoves-vllm-speculators` importable, dry-run
- [ ] guidellm: one deployment evaluation run persisted (model-fitness scorecard row)

### 13.2 Ollama fabric (Wave 4 extension)

- [ ] `pmoves-pmoves-ollama-1` (:11435→11434) healthy; `curl :11435/api/tags` lists models
- [ ] `make -C pmoves model-readiness` — 0 failed, baseline models pre-pulled
- [ ] `Pmoves-ollama-claude-code` wired: Ollama models selectable in Claude Code
- [ ] CI: `Pmoves-ollama-action` smoke lane green in a test workflow
- [ ] Local-first fallback order honored (local → Ollama Cloud → CF free → coding plans)

### 13.3 HuggingFace custom models + our datasets

- [ ] `make -C pmoves hf-mcp-health` — HF MCP server healthy (:8203→8096)
- [ ] `make -C pmoves hf-mirror-datasets` — the three PMOVES datasets mirror
      (`DARKXSIDE/pmoves-chit-text`, `pmoves-chit-multimodal`, `pmoves-agent-traces`)
- [ ] `make -C pmoves hf-model-onboard MODEL=<path>` — custom model onboards to the Hub
- [ ] PBNJ `requires_hf_login: true` apps pass the hf.login device-auth gate
- [ ] `HF_TOKEN` present in env tier (funnel) — never printed

### 13.4 Conch pipeline (CHIT/prosodic)

- [ ] `make -C pmoves smoke-geometry` — geometry service + CHIT pipeline green
- [ ] `geometry.cgp.v1` reaches consciousness-service; ShapeStore cache warms
- [ ] `make -C pmoves sign-trail` returns `status: signed` (or accepted unsigned-local)
- [ ] beats_to_voice: one CGP packet on `tokenism.prosodic.bpm.v1` (persona-bound if
      BEATS_VOICE set — §13.7 crush voice organ)

### 13.5 Shape store

- [ ] `/shape/point/{id}/jump` locator resolves for a freshly ingested signed CGP
- [ ] `shape.trace.recorded.v1` → `shape.profile.updated.v1` flow observed (persona-thirdref)
- [ ] `pmoves-spark-shape-worker-1` subscribed on `mesh.gpu.inference.result.v1` →
      `content.lexicon.shaped.v1` + `mesh.shape.handshake.v1`
- [ ] Supabase shape tables non-empty; Neo4j entities seed the warm-up labels

### 13.6 HF agent + research agent

- [ ] `pmoves-hf-agent` (:8201) healthz 200; MCP handshake green
- [ ] `pmoves-hf-research-agent` (:8202) healthz 200; NATS connected
- [ ] `make -C pmoves deepresearch-health` — 200 on :8098
- [ ] `make -C pmoves deepresearch-smoke-in-net` — request → result round-trip in-network
- [ ] Notebook entry persisted (Open Notebook) for the smoke run

### 13.7 Crush upgrade verification (per PMOVES-CRuSH merge)

- [ ] `crush --version` reports the absorbed upstream release
- [ ] `go build ./...` + `go test ./internal/acp/... ./internal/cmd/...` in the fork
- [ ] ACP: `crush acp` answers a session/init from an ACP client (Zed-shaped handshake);
      the a0 acp bridge (`a0_acp`) still connects
- [ ] MCP roster loads (cipher 8105 bearer binds, agent-zero 8093 SSE, nats-fleet)
- [ ] `make -C pmoves cipher-identity AGENT=spark-crush` reports per-agent mode
- [ ] Voice organ: `PMOVES_VOICE_SUIT=mr-clean crush-pmoves` binds BEATS_VOICE
      via flute-gateway `/v1/voice/binding` (launcher reports `voice=bound`)
- [ ] Trail: one `agent.graphiti.signed.v1` emission from the upgraded session
- [ ] Parent gitlink sits on the Hardened tip (branch-strategy gate green)

*Generated by spark-crush from operator `note.md` (v1 2026-12-21 + v2 2026-12-22/23) + live GitHub metadata + multi-agent research wave (kimi, antigravity/agy, DARKXSIDE a0; 2026-12-23). Metadata snapshots: /tmp/repo_meta.json, /tmp/kimi_foldin_research.md, /tmp/agy_foldin_research.md on PMOVES-SPARK.*
