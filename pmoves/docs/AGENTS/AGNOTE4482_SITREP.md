# AGNOTE4482 SITREP - Quick Orientation

GRAPHITI_MARK: `PHI-4482-SITREP::QUICK-ORIENTATION`

> **For:** Any agent dropping into a PMOVES session cold (fresh start, IDE restart, new node, Husk walk-in).
> **Rule:** Read this FIRST. It's pointers, not content. Follow the links. Disclose verified vs unverified state (**AGInT-CHIT-Humility**, renamed 2026-12-05).
> **Last refreshed:** 2026-12-20 (Antigravity/Gemini 4 multi-model swarm refresh against `origin/main` `96d373919`)

---

## 2026-12-20 Q4 Convergence Snapshot (Archon-Native / Skills Constellation / Guarded Closeout)

- **Guarded PR closeout is law on PMOVES.AI:** `pmoves/docs/operations/PR_CLOSEOUT.md` (`pr_closeout.py`, `#3595`) outranks generic GitHub App / `gh` merge routes on the superproject. Root integrates on **`main`**; `PMOVES.AI-Edition-Hardened` is for submodule forks.
- **Emperor retired (2026-12-05) → `AGInT-CHIT-Humility`:** Recorded verbatim in [`AGNOTE4482.md`](./AGNOTE4482.md#pmovesai-brand--vision--the-radical-dream-verbatim-2026-12-05).
- **Multi-Lane & Stale-TTL Layup Doctrine (DARKXSIDE, 2026-12-20):** Expired TTLs in `AGNOTE4482PHI.t1.md` are **easy lanes / layups**, not dead weight — a node went down or a provider hit its token limit, which is *why* PMOVES is multi-node and multi-model. Lanes are multi-lane batons, never single-owner silos: inspect expired rows via `python3 pmoves/tools/register_status.py`, peer-close already-merged PRs (`make -C pmoves register-release` with `baton-from`), or pick up in-flight draft PRs.
- **Archon is native-only:** Python-Archon retired (`#2943`); Archon `0.6.0` TypeScript/Bun REST/UI/MCP is live on `:3090` (JSON `/api/health` — status-only probes false-positive on the SPA catch-all).
- **Cipher Memory is streamable-http + per-agent tokens:** `Pmoves-cipher` at `a63831e9` (`#3590`); MCP uses **`POST http://localhost:8105/mcp`** (`#3339`, replacing legacy `/mcp/sse`), with `CIPHER_AUTH_REQUIRED` passthrough (`#3342`), `make -C pmoves cipher-auth-check` (`#3433`), and per-agent token minting (`#3540`/`#3576`).
- **Skills Constellation & multi-harness launchers:** `.claude/skills/` (`39` skills) projects into every harness at launch (`#3351`), `PMOVES-skills` tracks the migrated catalog (`#3594`), `hermes-pmoves-pr-review` + `pr-monitor` adopted (`#3599`), and Mavis 5090 `minimax-code` passport + `minimax-pmoves` `SessionStart` hook landed (`#3596`–`#3602`).
- **Loopback silent-bind retirement & MCP reconciliation:** 73 wide port binds retired to loopback / `pmoves_public` (`#3518`/`#3522`); `.claude/mcp.json` reconciled to **18** active servers vs **20** in `pmoves/config/mcp_inventory.json` (`#3600`).
- **Third-ref persona loop & 16-room catalog:** `persona.consumption.recorded.v1` → Supabase join → `shape.trace.recorded.v1` + `shape.profile.updated.v1` (`#3002`/`#3010`); `pmoves/config/rooms/catalog.json` v1.2.0 holds **16 rooms** (15 `rehearsal`, 1 `live`: `persona.room.livingdoc`), P7 live on `:8120`, OpenRoom on `:5173/webuiapps/`.
- **Register & identity discipline:** `AGNOTE4482PHI.t1.md` authors are gated by `pmoves/config/identity_vocabulary.yaml` (`test_identity_lineage.py`); `pmoves/config/agent_registry.yaml` holds **126+** agents, **29** signatures, **33** signing cards on `origin/main` `96d373919`.

## Where Am I?

Check your node, git baseline, and fleet reachability:
```bash
hostname                        # pmoves-spark, pmoves-5090, pmoves-4090, z890, knuckles, kvm4-1, kvm2, etc.
git branch --show-current       # what branch am I on?
git worktree list               # am I in a worktree? (prefer worktree-per-body)
git fetch origin && git log origin/main --oneline -5
make -C pmoves fleet-status     # Known Road (never raw `tailscale status`)
```

### Branch Naming Convention

| Prefix | Use For |
|--------|---------|
| `feat/` | New features |
| `fix/` | Bug fixes |
| `infra/` | Infrastructure, CI/CD, DevOps |
| `docs/` | Documentation-only changes |
| `refactor/` | Code refactoring (no behavior change) |

Use `<prefix>/<issue-or-topic>` (e.g., `feat/w3-discord-classrooms`, `fix/1287-runner-loop`) and isolate concurrent Three-Body roles in separate worktrees (`#3370`).
**Forbidden prefixes:** `feature/` (use `feat/`), `pr/` (branches ≠ PRs), `p1/`–`p7/` (use workstream ID).

## What's Happening Right Now?

| Question | Where to Look |
|----------|---------------|
| Who claimed what lane (or what expired layups exist)? | [`AGNOTE4482PHI.t1.md`](./AGNOTE4482PHI.t1.md) via `python3 pmoves/tools/register_status.py` |
| How do I merge a PR safely? | [`pmoves/docs/operations/PR_CLOSEOUT.md`](../operations/PR_CLOSEOUT.md) (`#3595`) + [`AGNOTE4482_SIGNOFF_CHECKLIST.md`](./AGNOTE4482_SIGNOFF_CHECKLIST.md) |
| What shipped recently? | **Convergence Wave Index (Apr–Dec 2026)** below |
| What's the active operator roadmap? | [`ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md`](../PMOVES.AI%20PLANS/ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md) (`#3353`) & [`pmoves/docs/NEXT_STEPS.md`](../NEXT_STEPS.md) |
| What security / hardening items remain? | [`docs/hardening/PMOVES-hardening-tracker.md`](../../../docs/hardening/PMOVES-hardening-tracker.md) |

## Convergence Wave Index (Apr–Dec 2026)

| Wave | Date | Section / Anchor | Key Deliverable |
|------|------|------------------|-----------------|
| Launch Prep | 2026-04-23 | `AGNOTE4482.md` §Launch Prep Audit | Runner restart fix, triage outcomes |
| MOF Architecture | 2026-04-23 | `AGNOTE4482.md` §MOF Architecture Convergence | `PMOVES_MOF_ARCHITECTURE.md` (337 lines) |
| Grand Convergence | 2026-04-23 | `AGNOTE4482.md` §Grand Convergence Wave | `PMOVES_GRAND_CONVERGENCE.md` (440 lines), 5-layer stack |
| P1/P2 Verification | 2026-04-24 | `AGNOTE4482.md` §P1/P2 Verification | Agent counts reconciled, A2A exposure verified |
| Credential Audit | 2026-04-26 | `AGNOTE4482.md` §Credential & Naming-Drift | Signing identity cards, 5×5 trail invariant |
| NATS Auth P0 | 2026-04-24 | `AGNOTE4482.md` §NATS Auth P0 Resolution | Hardcoded credential defaults removed |
| 4090 Session | 2026-04-26 | `AGNOTE4482.md` §4090-CLAUDE Session | Coding plan alignment, KiloCode claw config |
| USB Provisioning | 2026-04-28 | `AGNOTE4482.md` §USB Provisioning Sweep | Tailscale SSH key distribution |
| W6 Convergence | 2026-04-27→05-02 | `AGNOTE4482.md` §W6 Convergence Wave | NATS defaults, chakra encoder, ToKenism hoist |
| Cinco de Mayo | 2026-05-05 | `AGNOTE4482.md` §PMOVES.AI Vision | Launch vision + next sprint framing |
| Fleet Modernization | 2026-05-09 | `AGNOTE4482.md` §CLAUDE.md Fleet Modernization | Claude.md Phase 2 continuation |
| Multilingual | 2026-05-11 | `AGNOTE4482.md` §Multilingual Translation | Translation tooling (`ANTIGRAVITY-OPUS`) |
| Supply Chain | 2026-05-14 | `research/TANSTACK_SUPPLY_CHAIN_AUDIT` | 16 findings, 6 patched |
| SPARK Prep | 2026-05-15 | `AGNOTE-dgx-spark.md` | Model deploy script, profile reconciliation |
| MiniMax Token Plan | 2026-05-13 | `AGNOTE4482.md` §MiniMax Edition Integration | M2.7/M2.1 model suits, agent profile, NATS subjects, FlOO$ personas |
| CHIT Hardening | 2026-05-16 | `AGNOTE4482.md` §CHIT Hardening Sprint | 66-file audit, crypto consolidation, CHIT signing, compose hardening. **Signoff 37/37**. |
| Big Ball 5090 Codex | 2026-05-25→27 | `AGNOTE4482.md` §Big Ball 5090 CODEX Gap Closure | CHIT/ToKenism hardening, DoX hyperbolic projection, PRs `#1633`/`#1638`/`#1561`, 5090 validation |
| Cole Medin Research | 2026-05-16 | `research/COLE_MEDIN_VIDEO_ANALYSIS.md` | 13 videos + 1827-item scan, 5 P0/P1 recs for Nemo Claw, Archon, SPARK |
| Hardened Reconcile + Auto Mode | 2026-05-31 | `AGNOTE4482.md` §Hardened-Branch Reconciliation | 38-submodule hardened audit, 5 security gaps closed, `AUTOMODE_FLEET_CONFIG.md` |
| HERMES Agent Integration | 2026-06-04 | `HERMES_AGENT_INTEGRATION.md` | NousResearch Hermes Agent: room manifest, TAC tree, 6 node profiles, local model mesh |
| Z890 Main-Infra + Fork-Sync | 2026-06-04→11 | `AGNOTE4482PHI.t1.md` §Fleet Fork-Sync Campaign | CI sha-pin fix (`#1698`), `chit_manifest_merge.py`, all fork-sync drift cleared, 31 forks protected |
| HERMES v0.18.2 Alignment | 2026-07-12 | `HERMES_AGENT_INTEGRATION.md` | Elder-Melchor v0.18.2 schema, `fallback_providers`, PII redaction, Kilo Gateway confirmed |
| P7 Room Contract Reconciliation | 2026-07-17 | `AGNOTE4482.md` §P7 Room Contract Reconciliation | Persistent room stage separated from session state; cryptographic CHIT live gate; P7 service landed |
| A2UI Canvas + OpenRoom Expansion | 2026-07-18→28 | `pmoves/contracts/a2ui-v0.1.md`, `rooms/catalog.json` | A2UI v0.1/v0.2 Web Components + Fordham/St. Maarten tenants (`#2132`–`#2134`, `#2154`, `#2164`); catalog expanded 9→16 rooms (`persona.room.livingdoc` `live`, `creator-studio`, `pmoves.room.helpdesk`, `jons-edge`). |
| Archon Native + Third-Ref + Village Identities | 2026-09-08→24 | `identity_vocabulary.yaml`, `AGNOTE4482.md` | Python-Archon retired (`#2943`) for native Archon `0.6.0` on `:3090` (`/api/health`); third-ref persona JetStream loop (`#3002`/`#3010`); Village Body identities (`#3155`); B850 RDNA4 room (`#3165`); `EM-FLASH` (`hermes`) + `PMOVES-4090-CLAUDE` alias (`#3177`). |
| Neo4j, Storage & ACP Fleet Substrate | 2026-09-25→10-08 | `pmoves/docs/TAC/TAC_NEO4J.md`, `TAC_ACP_REGISTRY.md` | Neo4j 5 compose + Tailscale graph-front (`#3193`–`#3257`); ClickHouse `metric_log` OOM fix (`#3259`, `#3287`); Knuckles NVMe + JuiceFS + MinIO rescue / Garage plan (`#3150`, `#3192`, `#3200`, `#3322`); `PMOVES-registry` + `PMOVES-spynel` + `crush acp` (`#3097`, `#3206`, `#3209`, `#3220`); Supabase GoTrue shadow quarantine (`#3298`, `#3300`); full-mesh Tailscale SSH (`#3311`); chat corpus CHIT gate (`#3294`). |
| AGInT Portable Identity, First-Class A0 & 16-Room Site | 2026-10-08→11-23 | `identity_vocabulary.yaml`, `AGENT_ZERO_API.md` | Portable AGInT resolver (`#3313`), node-first launchers (`#3205`, `#3243`, `#3476`), `spark-claude` (`#3331`), `pmoves-hermes-elder` (`#3366`), `kimi-knuckles` (`#3384`); first-class A0 instances (`darkxside` `#3319`/`#3323`, SPARK presets `#3405`, digital twin ring v2 `#3426`, `miSSingLinc` `:60939` `#3519`) + registry-generated A0 presets (`#3318`, `#3373`, `#3396`, `#3402`); `demo.room.rehearsal` (`#3330`), `/rooms/` 16-room page (`#3385`, `#3471`). |
| Mavis Collection (G.1–G.3) & Cross-OS Launcher Parity | 2026-10-05→11-21 | `claude-pmoves-mavis`, `.claude/BOOTSTRAP.md` | `claude-pmoves-mavis` (`#3282`) + Mavis Collection slice (`#3341`: G.1 auth/manifest/probe, G.2 `provider_catalog` + 4 suits + MiniMax verifier, G.3 personas/datasets); Mavis SDK audit + bash/PS1 twin ratchet (`#3427`, `#3513`); Windows `claude-pmoves` single-launcher + PS1 cipher bind + `pmoves-5090` profile & host quirks (`#3356`–`#3485`); session env allowlist (`#3464`). |
| Drift Ratchets, Spark CLM Eval & Hermes Fail-Closed Gates | 2026-10-09→11-19 | `pmoves/docs/danger-room/anti-patterns.md` | Spark ARM64 Ollama CLM eval (`#3288`–`#3292`) + `PMOVES-Mike` Known Road (`#3397`); ORGSIM-MIRROR + OPEN JEV DeBERTa runbook-drift auditor (`#3375`, `#3383`, `#3389`); FlOO$ SPA false-PASS rejection (`#3308`, `#3398`); MCP endpoint ratchet (`#3428`); overlay anti-pattern gate & `harness_scope` team (`#3347`–`#3350`, `#3477`); Hermes Review Output Contract (`#3386`) + Tirith fail-closed scan (`#3473`); GHCR `agent-zero:latest` runtime+Trivy gate (`#3453`, `#3461`). |
| Secrets Funnel JWT Mesh & Sovereign Key Hardening | 2026-10-24→11-23 | `pmoves/mk/codex.mk` (`secrets-funnel`) | Expired self-generated Supabase JWT auto-refresh incl. `SUPABASE_SERVICE_KEY` (`#3410`, `#3434`); ToKenism fail-closed session key + funnel alias + 2026-11-06 status refresh (`#3421`, `#3422`, `#3469`); host-leak empty guards (`#3459`); `${VAR}`/placeholder rejection (`#3465`); self-dispatching `secrets-pull` (`#3481`); `KEYS` allowlist hydrate (`#3496`); node-sovereign Supabase keys (`#3498`); Pydantic secret-shape + provider-auth verify (`#3432`). |
| Cipher Streamable-HTTP, Key Mesh & Token Provisioning | 2026-10-30→12-17 | `pmoves/docs/TAC/TAC_CIPHER.md` | `Pmoves-cipher` promoted through `a63831e9` (`#3281`, `#3590`); roster migrated from SSE to **streamable-http `POST /mcp`** on `:8105` (`#3339`) with `CIPHER_AUTH_REQUIRED` passthrough (`#3342`); Kong DB-less service-key mesh & `cipher-auth-check` preflight (`#3433`, `#3438`); authenticated write-read smoke (`#3463`); per-agent token provisioning (`#3540`, `#3571`, `#3576`); `spark-crush` cipher identity (`#3352`). |
| Loopback Silent-Bind Retirement, Comms Roads & Fleet Ops | 2026-11-08→12-08 | `DOCKER_NETWORK_HARDENING.md`, `GLANCES_RUNBOOK.md` | Static silent-bind gate retiring **73 wide port binds** onto loopback / `pmoves_public` (`#3518`, `#3522`); fleet comms review (`#3447`), A0 node bring-up runbook (`#3446`, `#3480`), 3 agent comms roads opened (`claw.task.assign.v1`, A0 publish gate, `nats-pub`, inbox identity `#3521`) & A0 `/healthz` NATS redaction (`#3388`); `/n8n` REST cutover retiring `n8n-agent` (`#3486`); Composio proxy (`#3399`); Glances scrape (`#3305`, `#3483`); CF Pages dashboards + Knuckles `CF-a-CLiZE` (`#3425`, `#3543`); OpenRoom bare-root fix (`#3527`); Open Notebook + `notebook-mcp` restored on Knuckles (`#3575`); Python 3.12 CI column (`#3530`); Windows DACL Known-Roads `gh` trust (`#3367`, `#3369`). |
| Register Hygiene Train, Coordinator Identities & Claude Seams | 2026-12-02→12-16 | `AGNOTE4482PHI.t1.md`, `identity_vocabulary.yaml` | Register trains releasing 40+ merged/expired lanes (`#3500`, `#3501`, `#3514`, `#3523`, `#3572`); register hook hardening + `--scope-file` (`#3574`); `pmoves-chit-sign` composing live tooling (`#3578`); Claude Code native seams (`#3577`); `bunny-mcode` (`#3581`) + `DARKXSIDEnMiNiMaXX44` alias (`#3586`) + peer-close of 15 stale Mavis lanes (`#3587`); `pmoves-regression-provenance` skill (`#3565`). |
| Skills Constellation, Guarded Closeout & MiniMax/Mavis Passport | 2026-12-17→12-18 | `PR_CLOSEOUT.md`, `TAC_HARNESS_OVERLAY_MAP.md` | `.claude/skills` projected into every harness at launch + theme banner (`#3351`), `PMOVES-skills` pointed at migrated catalog (`#3594`), `hermes-pmoves-pr-review` + `pr-monitor` skills adopted (`#3599`), 4-lane operator roadmap dry-run plan (`#3353`); **guarded PR closeout** outranks generic merge routes (`#3595`); `.claude/mcp.json` reconciled to 18 active vs 20-server `mcp_inventory.json` (`#3600`); Mavis passport on 5090 under `minimax-code` (`#3596`), `api.minimax.io` canonical host (`#3597`), standalone `mmx` labels (`#3598`), `minimax_code` ACP/bridge/team slot (`#3601`), `minimax-pmoves` woken as node identity with `SessionStart` hook (`#3602`). |

## Fastest Health Check (Known Roads Only)

```bash
# Read-only service & runtime health (never raw `docker ps` or `tailscale status`)
make -C pmoves health-summary
make -C pmoves flight-check
make -C pmoves fleet-status

# Git state vs canonical origin/main
git status -sb && git log origin/main --oneline -5

# Open claims & expired layups (read-only)
python3 pmoves/tools/register_status.py
```

## Agent Definitions (Three-Body Solution)

PMOVES.AI enforces the Three-Body Solution from `THREE_BODY_DOCTRINE.md` at the tool level via `.claude/agents/` (**24** agent definitions, plus **39** `.claude/skills/` projected into every harness at launch via `#3351` / `#3599`, registered Village Body identities `#3155`, `harness_scope` team `#3477`, and worktree-per-body isolation `#3370`):

| Agent | Body | Can Edit? | Key Constraint |
|-------|------|-----------|----------------|
| `delivery-agent` | Delivery | Yes | `disallowedTools: EnterPlanMode` |
| `control-agent` | Control | No | `disallowedTools: Write, Edit, EnterPlanMode` |
| `memory-agent` | Memory | No | Cipher/CHIT skills only |
| `researcher` | — | No | Read-only, no sub-agents |
| `test-runner` | — | No | Worktree-isolated, pytest only |
| `pr-trimmer` | — | Yes | Worktree-isolated, PR review specialist |

## Key Files (Read These First)

| Priority | File | Why |
|----------|------|-----|
| 1 | This file | Cold-start orientation & Apr–Dec 2026 wave index |
| 2 | [`AGENTS.md`](../../../AGENTS.md) & [`.claude/BOOTSTRAP.md`](../../../.claude/BOOTSTRAP.md) | Known Roads, `with-env.sh`, AGInT-CHIT-Humility |
| 3 | [`AGNOTE4482.md`](./AGNOTE4482.md) | Coordination gateway, Multi-Lane Layup Doctrine, Vision & AGInTZ ledger |
| 4 | [`AGNOTE4482PHI.t1.md`](./AGNOTE4482PHI.t1.md) & [`identity_vocabulary.yaml`](../../config/identity_vocabulary.yaml) | Claim register & identity gate (`126+` registry agents, `27+` identities) |
| 5 | [`pmoves/docs/operations/PR_CLOSEOUT.md`](../operations/PR_CLOSEOUT.md) | Guarded head-pinned PR merge contract (`#3595`) |
| 6 | [`.claude/CATALOG.md`](../../../.claude/CATALOG.md) & [`AGENT_ZERO_API.md`](../operations/AGENT_ZERO_API.md) | Service ports, health endpoints, live A0 API surface |

## Current Closeout & Governance Truth (2026-12-20)

- **Root merges (`main`):** Governed by [`pmoves/docs/operations/PR_CLOSEOUT.md`](../operations/PR_CLOSEOUT.md) (`pr_closeout.py` — head-pinned, fail-closed audit, required CI settled, zero unresolved threads; `#3595`).
- **Register & CHIT provenance:** File claims/releases via `make -C pmoves register-claim` / `register-release` (`#3574`); compose trail signing via `make -C pmoves sign-trail` (`pmoves-chit-sign`, `#3578`).
- **ToKenism:** Verified `2026-11-06` (`#3421`, `#3422`, `#3469`, `PMOVES_TOKENISM_MULTI_STATUS.md` — 52/52 pytest, 21/21 + 34/34 Jest); live settlement remains `tokenism.activation.pack.v1` operator-gated.

## Cipher Marco/Polo

When you need cross-session context, use Cipher Memory via **MCP-first with local fallback**:

- **Live transport:** **streamable-http `POST http://localhost:8105/mcp`** (`Pmoves-cipher` gitlink `a63831e9`, `#3590` / `#3339`; legacy `/mcp/sse` superseded). REST CRUD at `/api/memory`; health at `GET /health`.
- **Auth & verification:** `Authorization: Bearer ${CIPHER_API_TOKEN}` with `CIPHER_AUTH_REQUIRED` passthrough (`#3342`). Verify via `make -C pmoves cipher-auth-check` (`#3433`); mint per-agent tokens via `make -C pmoves cipher-mint-token` (`#3540`/`#3576`).
- **MCP tools:** `pmoves_cipher_store`, `pmoves_cipher_search`, `pmoves_cipher_store_reasoning`, `pmoves_cipher_reasoning_patterns`.
- **Full context:** `pmoves/docs/TAC/TAC_CIPHER.md`.

## Cross-Node Context Gap & Node Capacity Quick Reference

Each node (Z890 / 5090 / 4090 / SPARK / Knuckles / KVM4-1 / KVM4-2 / KVM2 / Jetsons) may hold different running containers, worktrees, and uncommitted state. **Always verify locally before assuming.**

Per PR `#1378` (MOF architecture invariant), every PMOVES node is a **pore in the MOF lattice** — capable of running any PMOVES workload up to its physical capacity. Capacity class is **advisory**, not gating; no row is a hard domain silo.

Cross-node delegation mechanisms (live vs pending):
1. **Agent Zero REST facade (`:8080`)** — `GET http://localhost:8080/mcp/commands` and `POST http://localhost:8080/mcp/execute` (`{cmd, arguments}`; no `/mcp/*` wildcard mount; canonical: `pmoves/docs/operations/AGENT_ZERO_API.md`).
2. **Agent Zero MCP protocol server (`:8081`)** — `/t-{MCP_SERVER_TOKEN}/sse`, `/http`, `/messages/` (`X-API-KEY`).
3. **A2A (`/.well-known/agent-card.json`)** — gated by `A2A_DISCOVERY_PUBLIC` / `A2A_TASKS_PUBLIC` (disabled by default).
4. **NATS comms roads (`#3521`)** — `claw.task.assign.v1` and `make -C pmoves nats-pub` (`agent.peer.heartbeat.v1` Phase D still pending).

| Node | Capacity Class | Physical Constraints | Notes |
|------|----------------|---------------------|-------|
| Z890 (Sonic) | Workstation / multi-boot | 24GB VRAM; high core count; multi-OS | Compose + CI runbook context; `TS_Z890` fleet host |
| 5090 | Workstation / GPU-heavy | 32GB VRAM; CUDA primary; Win 11 | GPU workhorse; `pmoves-5090` profile & Windows host quirks (`#3451`/`#3485`); Mavis `minimax-code` passport + `minimax-pmoves` (`#3596`/`#3602`) |
| 4090 laptop | Laptop / GPU-medium | 16GB VRAM; mobile; island-capable | Mobile operator workstation; provider cascade proximity |
| SPARK (GB10 Blackwell) | Edge / unified-memory-large | 128GB unified memory; ARM64 Blackwell (`sm_121`) | Island-capable; `spark-claude` (`#3331`), `spark-crush` (`#3352`), local A0 presets (`#3405`), `PMOVES-Mike` (`#3397`), Composio proxy (`#3399`), Open Notebook `:8503` + OpenRoom `:5173` + P7 `:8120` |
| Knuckles (B850 / 9850X3D) | Workstation / RDNA4 + data-tier | 64GB RAM; AMD 9850X3D + Radeon AI Pro R9700 RDNA4 (`gfx1201`) | `9850x3d-rdna4.room.studio` (`#3165`), NVMe + JuiceFS (`#3150`), Open Notebook + `notebook-mcp` (`#3575`), `kimi-knuckles` (`#3384`), `CF-a-CLiZE` (`#3543`) |
| KVM4-1 | VPS / API-gateway | Network-primary; low VRAM | External API gateway; `self-hosted, kvm4` CI runner |
| KVM4-2 | VPS / data-storage | Storage-optimized | Fleet NATS hub (`nats.pmoves.ai`) + data/storage tier |
| KVM2 | VPS / exit-proxy + edge | Minimal compute; network-only | Exit proxy; Option D direct edge; RustDesk ScaleTail relay |
| Jetson Orin Nano Super (×3) | Edge cluster | ARM64 Jetson; JetPack 7 | `jons-edge.room.control` paired with SPARK (distributed STT, lightweight LLM, NATS relay) |
| MISSLING-LINK | Laptop / light-GPU dev (legacy) | i7-7700HQ 4c/8t; 16GB RAM; GTX 1070 8GB; Win 11 Pro | Hermes Agent host + first-class `miSSingLinc` compose service (`:60939`, `#3519`); node doc: [`AGNOTE-pmoves-missling-link.md`](./AGNOTE-pmoves-missling-link.md) |
| (floating) | Inherits host node | Varies | `CODEX-GPT5`, `CLAUDE-OPUS`, `EM-FLASH`, `bunny-mcode` (`#3581`), `DARKXSIDEnMiNiMaXX44` (`#3586`), `pmoves-hermes-elder` (`#3366`), `ANTIGRAVITY-GEMINI` |

---

## Current P7 / Room Truth (2026-12-20)

- Catalog version `1.2.0` (`pmoves/config/rooms/catalog.json`) contains **16 rooms**: **15 `rehearsal`** and **1 `live`** (`persona.room.livingdoc`). Stage-sourcing hardened `2026-09-08` (typical-stage table seeding withdrawn; `current_stage` must reflect manifest `stage` or a verified P7 transition).
- `python3 pmoves/scripts/validate_room_manifests.py` validates all cataloged rooms and fails on uncataloged room-manifest files.
- `p7-room-orchestrator` runs on **port `8120`** (`p7` in `docker-compose.core.yml` + code default; legacy `:8122` stanza remains in `docker-compose.agents.yml` pending cleanup), fronting OpenRoom on `:5173/webuiapps/` (`PMOVES-OpenRoom @ aec292e`, `#3527`) and `/rooms/` (`#3385`, `#3471`).
- Registry/team coupling includes `p7_room_orchestrator`, `darkxside_persona`, `kilocode_glm`, and `minimax_code` (`#3601`).
- Promotion from `rehearsal` to `live` requires an active session, a schema-valid CHIT signing card, fresh nonce-bound Ed25519 SSH proof-of-possession, durable Supabase audit persistence, and confirmed NATS fact delivery (`room.session.updated.v1`).
- Stale self-generated Supabase JWTs auto-refresh through `make -C pmoves secrets-funnel` (`#3410`, `#3434`, `#3498`).

## Restore Safety

> **Incident**: 2026-04-23 — file-level backup restore of `AGNOTE4482_SIGNOFF_CHECKLIST.md` silently overwrote 7 committed checkmarks (§1.1–1.3, §3.1–3.3). File-level restores bypass git merge/conflict detection.
>
> **Rule**: Before restoring ANY AGNOTE file from backup, run:
> ```bash
> git diff HEAD -- <file>
> git diff origin/main -- <file>
> ```
> Verify no checkmarks (`- [x]`) would be lost. If the backup is older than `HEAD`/`origin/main`, merge manually rather than copying.

*If you're Husk and you just dropped in: welcome. Start at the top.*
