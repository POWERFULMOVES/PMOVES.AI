# Gemini & Antigravity Integration — PMOVES.AI Ecosystem

_Refreshed 2026-12-20 · Companion keystone to [`AGENTS.md`](AGENTS.md) and [`.claude/BOOTSTRAP.md`](.claude/BOOTSTRAP.md)_

Welcome to the PMOVES.AI multi-node **Metal-Organic Framework (MOF)** ecosystem. PMOVES runs a **rooms-on-a-stage** topology with **P7 (Pinokio 7)** as the room-aware stage manager (`rehearsal → live → review → archive`) across a multi-model, multi-harness fleet (Antigravity IDE/CLI, Gemini CLI, Claude Code, Codex, Kilo/OpenCode, Kimi Code, Crush, Hermes, MiniMax Code).

## 1. Read First (Cold-Start Sequence)

1. **[`AGENTS.md`](AGENTS.md)** — Universal repository contract: Known Roads, `with-env.sh`, compose overlay layering, `secrets-funnel`, testing & PR rules.
2. **[`pmoves/docs/AGENTS/AGNOTE4482_SITREP.md`](pmoves/docs/AGENTS/AGNOTE4482_SITREP.md)** — Cold-start orientation and Apr–Dec 2026 Convergence Wave Index.
3. **[`pmoves/docs/AGENTS/AGNOTE4482.md`](pmoves/docs/AGENTS/AGNOTE4482.md)** — Multi-agent coordination gateway, Three-Body / Village Rule, Multi-Lane Layup Doctrine, Brand & Vision, and AGInTZ Awareness Ledger.
4. **[`pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`](pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md)** — Active claim register (inspect read-only via `python3 pmoves/tools/register_status.py`).
5. **[`.claude/BOOTSTRAP.md`](.claude/BOOTSTRAP.md)** & **[`.claude/CATALOG.md`](.claude/CATALOG.md)** — AGInT-CHIT-Humility disclosure checklist, MCP entrypoints, and service ports.

## 2. Operating Guardrails (Load-Bearing)

- **Known Roads:** Never invoke raw `docker`, `tailscale status`, `netsh`, or `gh workflow` commands when a Make target exists (`make -C pmoves help`, `fleet-status`, `rebuild-svc SVC=...`, `overlay-up-<tier>`, `secrets-funnel`).
- **`env.shared` is NOT bash:** Always run commands needing repo env through `bash pmoves/scripts/with-env.sh <cmd>`. Never hand-edit generated `env.tier-*` files or `pmoves/.env.local`.
- **MOF Capacity Invariant & Multi-Lane Layups:** Every node is a pore in the lattice (capacity-class, not expertise-lane). Expired TTLs in `AGNOTE4482PHI.t1.md` are **multi-lane layups / baton pickups** (a node dropped or a provider hit token limits) — verify & peer-close already-merged work (`baton-from`) or pick up in-flight draft PRs.
- **Three-Body / Village Rule & Guarded Closeout:** Production/multi-file lanes separate Delivery, Control (read-only review), and Memory (CHIT/Cipher). Root integration targets **`main`** via guarded head-pinned closeout ([`pmoves/docs/operations/PR_CLOSEOUT.md`](pmoves/docs/operations/PR_CLOSEOUT.md)); `PMOVES.AI-Edition-Hardened` is for submodule forks.
- **AGInT-CHIT-Humility:** Disclose verified vs unverified state explicitly; never approximate missing measurements. Sign significant work with `make -C pmoves sign-trail SUMMARY="..." AGENT=<id> PHASE="..."`.

## 3. Agent Taxonomy, Harnesses & Skills

- **Agent Registry (v1.5.0):** [`pmoves/config/agent_registry.yaml`](pmoves/config/agent_registry.yaml) is the single source of truth (4 classes: `POWERFULMOVES`, `PMOVES-`, `Pmoves-`, `pmoves-`; 7 tiers: Data, API, LLM, Worker, Media, Agent, UI — check the file rather than hardcoding counts).
- **Identity & Signing Gate:** [`pmoves/config/identity_vocabulary.yaml`](pmoves/config/identity_vocabulary.yaml) & [`pmoves/config/signing_identity_cards.yaml`](pmoves/config/signing_identity_cards.yaml) govern claim-register authors (`test_identity_lineage.py`).
- **Harness Overlay & Skills Constellation:** [`pmoves/docs/TAC/TAC_HARNESS_OVERLAY_MAP.md`](pmoves/docs/TAC/TAC_HARNESS_OVERLAY_MAP.md) & [`skills/README.md`](skills/README.md). Antigravity IDE (`~/.gemini/antigravity/skills/`), Antigravity CLI (`~/.gemini/antigravity-cli/skills/`), and Gemini CLI (`~/.gemini/skills/`) share project `.agents/skills/` projected from `.claude/skills/` (`PMOVES-skills`).

## 4. Communication Planes & Live Surfaces

- **Agent Zero:** REST facade at `GET http://localhost:8080/mcp/commands` & `POST http://localhost:8080/mcp/execute` (`{cmd, arguments}`); MCP protocol server on port **8081** (authenticated); A2A `/.well-known/agent-card.json` (gated). Canonical reference & auth details: [`pmoves/docs/operations/AGENT_ZERO_API.md`](pmoves/docs/operations/AGENT_ZERO_API.md).
- **Cipher Memory:** Streamable-HTTP `POST http://localhost:8105/mcp` (see [`pmoves/docs/TAC/TAC_CIPHER.md`](pmoves/docs/TAC/TAC_CIPHER.md) for auth and token provisioning).
- **NATS & CHIT Geometry Bus:** Authenticated NATS event bus ([`.claude/context/nats-subjects.md`](.claude/context/nats-subjects.md)) carrying CGP packets and room/shape facts.
- **P7 & Rooms-on-a-Stage:** [`pmoves/config/rooms/catalog.json`](pmoves/config/rooms/catalog.json) (`1.2.0`), P7 orchestrator on `:8120` (`/api/p7/rooms`), OpenRoom desktop on `:5173/webuiapps/`, Open Notebook on `:8503` (API `:5055`).
- **Multimodal (Flute):** Real-time voice/prosody/multimodal gateway on `:8055` (Pipecat, Whisper, TTS engines).

## 5. Verification Before PR

- Run targeted `pytest` suites under `bash pmoves/scripts/with-env.sh pytest ...` (docstring coverage **≥ 80%** on new Python).
- Run `make -C pmoves submodule-integrity` on submodule pointer changes and `make -C pmoves docs-reconcile` after merges.
- Follow [`pmoves/docs/operations/PR_CLOSEOUT.md`](pmoves/docs/operations/PR_CLOSEOUT.md) and [`pmoves/docs/AGENTS/AGNOTE4482_SIGNOFF_CHECKLIST.md`](pmoves/docs/AGENTS/AGNOTE4482_SIGNOFF_CHECKLIST.md).
