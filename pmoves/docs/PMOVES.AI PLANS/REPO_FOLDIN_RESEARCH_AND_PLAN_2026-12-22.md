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
| **61** | **new repos to fold in** |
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
4. **Fork-sync registration**: add to `fork_registry.json` (the 72-entry canonical list — NOT only `fork-sync.yml`'s 28; the three-list disagreement is a known open gap, SITREP 2026-09-20).
5. **Registry surfaces**: `pmoves/docs/AGENTS/SUBMODULE_CODEX_HOMES/` overlay doc (40/40→N/N parity; `make -C pmoves codex-audit`), submodule docs dossier (`submodule-docs-audit`), `submodule_layer_validation_manifest.json` where service layers exist, port registry for any published port.
6. **Gates**: `make -C pmoves submodule-integrity`, `submodule-branch-policy-check`, `codex-audit` after each batch.
7. **Case-collision pre-check** (the n8n trap): before adding, diff new names case-insensitively against existing submodules AND against each other. Caught already in this pass: `PMOVES-CRuSH` ≡ `PMOVES-crush` (same repo). Run `pmoves-submodule-fleet` audit first.
8. **Size guard**: 7 repos are >300MB hosting-size (hex 1GB, semantic-router 629MB, vllm-project.github.io 756MB, OPeN-CoDeR 897MB, CoDeX 460MB, vllm 439MB, Vanadium 448MB). Gitlinks cost nothing; CI checkouts must stay `--depth 1` and non-recursive (current CI already checks out without submodules — keep it that way; only lanes that need source opt in).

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

## 8. Known risks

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

*Generated by spark-crush from operator `note.md` (2026-12-21) + live GitHub metadata
(2026-12-22). Metadata snapshot: `/tmp/repo_meta.json` on PMOVES-SPARK.*
