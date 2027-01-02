# PMOVES.AI • Platform Roadmap

_Last updated: 2026-12-20_

## Vision

A local-first, multi-node, multi-model orchestration lattice for creative, research, and autonomous agent workloads across workstations (Z890, 5090, 4090, B850/Knuckles), unified-memory edge superchips (DGX SPARK GB10, Jetson Orin Nano Super), and Hostinger KVMs — organized as **rooms on a stage** managed by **P7 (Pinokio 7)** and governed by the **Three-Body / Village Rule** over **CHIT** provenance and **NATS** eventing.

---

## Branch, Governance & Closeout Contract

- **Superproject integration branch:** **`main`**. All root `PMOVES.AI` PRs target `main` and merge exclusively through the guarded closeout contract in [`../operations/PR_CLOSEOUT.md`](../operations/PR_CLOSEOUT.md) (`pmoves/tools/pr_closeout.py`, `make -C pmoves pr-closeout-audit` / `pr-closeout-merge`, `#3595`).
- **Submodule fork branch convention:** `PMOVES.AI-Edition-Hardened` is the hardened overlay branch inside **submodule forks** (e.g., `PMOVES-Open-Notebook`, `Pmoves-cipher`, `PMOVES-HiRAG`, `PMOVES-ToKenism-Multi`), **not** the root `PMOVES.AI` integration branch. Always run `make -C pmoves submodule-integrity` before and after gitlink updates.
- **Identity & Multi-Lane Baton Governance:** Every work lane follows **claim → work → sign → release** in [`../AGENTS/AGNOTE4482PHI.t1.md`](../AGENTS/AGNOTE4482PHI.t1.md) (`make -C pmoves register-claim` / `register-release`), gated by [`../../config/identity_vocabulary.yaml`](../../config/identity_vocabulary.yaml). Under the **Multi-Lane / Stale-TTL Layup Doctrine**, expired TTLs are cross-node baton pickups (`BATON_FROM=`), never single-owner silos.

---

## Platform Baseline (Verified `origin/main`, 2026-12-20)

Full wave-by-wave shipping history (Apr–Dec 2026, through PR `#3602`) is maintained in [`../AGENTS/AGNOTE4482_SITREP.md`](../AGENTS/AGNOTE4482_SITREP.md) § *Convergence Wave Index*.

| Pillar | Shipped Baseline (`2026-12-20`) | Canonical Reference |
|--------|---------------------------------|---------------------|
| **MOF Architecture & Lattice** | Capacity-class pores (not expertise silos); 6-tier Docker Compose layering (`base` + `core`/`agents`/`media`/`ui`/`workers`/`apps`); 73 wide binds retired to loopback / `pmoves_public` (`#3518`, `#3522`). | [`../architecture/PMOVES_MOF_ARCHITECTURE.md`](../architecture/PMOVES_MOF_ARCHITECTURE.md) · [`../operations/COMPOSE_LAYERING_RUNBOOK.md`](../operations/COMPOSE_LAYERING_RUNBOOK.md) |
| **Agents, Identity & Harnesses** | `126` registry agents + `19` external contributors (`v1.5.0`); `27` canonical identities; ACP & native overlay seams across Claude Code, Crush, Hermes, Kilo, Codex, MiniMax Code (`minimax-pmoves` `#3602`, Mavis passport `#3596`), and Antigravity; launch-projected `.claude/skills` (`#3351`, `#3594`). | [`../../config/agent_registry.yaml`](../../config/agent_registry.yaml) · [`../TAC/TAC_HARNESS_OVERLAY_MAP.md`](../TAC/TAC_HARNESS_OVERLAY_MAP.md) |
| **Agent Zero & Native Archon** | Agent Zero `:8080` REST facade (`/mcp/commands`, `/mcp/execute`) + `:8081` MCP server + first-class compose instances (`darkxside` `#3319`, SPARK `#3405`, twin v2 `#3426`, `miSSingLinc` `:60939` `#3519`). Native TypeScript/Bun Archon `0.6.0` on `:3090` (`/api/health`, `#2943`). | [`../operations/AGENT_ZERO_API.md`](../operations/AGENT_ZERO_API.md) |
| **Cipher Memory & Secrets Funnel** | `Pmoves-cipher` (`a63831e9`, `#3590`) on streamable-http `POST :8105/mcp` (`#3339`), Kong service-key preflight (`cipher-auth-check` `#3433`), per-agent `cipher-token-provision` (`#3540`, `#3576`). `make -C pmoves secrets-funnel` (`pmoves/mk/codex.mk`) with expired-JWT auto-refresh (`#3410`, `#3434`) and Pydantic secret shapes (`#3432`). | [`../TAC/TAC_CIPHER.md`](../TAC/TAC_CIPHER.md) |
| **Rooms on a Stage & P7** | `pmoves/config/rooms/catalog.json` `v1.2.0` with **16 rooms** (`15 rehearsal`, `1 live` `persona.room.livingdoc`), `room-catalog-stage-check`, generated `/rooms/` page (`#3385`), OpenRoom (`aec292e`, `#3527`), A2UI v0.1/v0.2 Web Components (`#2132`–`#2134`), and P7 orchestrator (`:8120`). | [`../ROOMS_ON_A_STAGE.md`](../ROOMS_ON_A_STAGE.md) · [`../ROOM_MANIFEST_CONTRACT.md`](../ROOM_MANIFEST_CONTRACT.md) |
| **Data, Retrieval & Media** | Supabase CLI/Compose guardrails + GoTrue shadow-table quarantine (`#3298`), Neo4j 5 Tailscale graph-front (`#3201`, `#3251`), Hi-RAG v2 + SupaSerch + DeepResearch, `persona-thirdref` JetStream loop (`#3002`), Flute prosodic voice (`:8055`), `PMOVES.YT` + Jellyfin bridge + `PMOVES-n8n` REST cutover (`#3486`). | [`MODEL_FABRIC_CONTRACT.md`](../MODEL_FABRIC_CONTRACT.md) · [`CREATOR_NETWORK_CONTROL_PLANE.md`](CREATOR_NETWORK_CONTROL_PLANE.md) |
| **ToKenism & Cooperative Attribution** | Ed25519 multisig `TallySigner`, Mode-A secret-ballot ingestion, Firefly HMAC verifier, fail-closed session key via `secrets-funnel` (`#3421`, `#3422`), and 107/107 green backend/Jest suites (`2026-11-06`, `#3469`). Live settlement remains gated on `tokenism.activation.pack.v1`. | [`PMOVES_TOKENISM_MULTI_STATUS.md`](PMOVES_TOKENISM_MULTI_STATUS.md) · [`../TOKENISM_PRODUCTION_ACTIVATION_PACK_2026-05-27.md`](../TOKENISM_PRODUCTION_ACTIVATION_PACK_2026-05-27.md) |

---

## Active Program Tracks (Q1 2027)

### Track 1 — 4-Lane Operator Dry-Run Program (`#3353`)
Canonical spec: [`ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md`](ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md)
1. **Composio MCP on KVMs:** Deploy `#3399` Composio proxy kit (`supergateway 4.2.0`) from SPARK canary onto KVM2 (`mcp_inventory.json` alignment).
2. **SPARK VSS ↔ Flute Voice Junction:** Wire `PMOVES-Spark-VSS` agent (`:8204`) against TensorZero/Ollama VLMs and Flute (`:8055`) spoken video-query synthesis.
3. **Jetson Edge Combiner (`jons-edge.room.control`):** Sequenced JetPack 7 / compose verification (`make -C pmoves jetson-verify`) across the 3 Orin Nano Super nodes paired with SPARK.
4. **Voice + Fleet Sentinel + Open Jev Sweep:** Stand up `fleet-sentinel` (`:8116`), ROCm/CUDA voice verification across nodes, and local AgentJev-0.6B ONNX / OPEN JEV DeBERTa (`#3375`) turn advisories.
5. **Autoresearch Onboarding (Adjacent):** Submodule + integration-contract onboarding for `PMOVES-autoresearch` (`nats_reporter.py`).

### Track 2 — HyPeRAGInTZ Portability, Registry & Danger Room Stage
Canonical charter: [`../../../plans/HYPERAGINTZ_ORCHESTRATION_SCOPE_2026-09-19.md`](../../../plans/HYPERAGINTZ_ORCHESTRATION_SCOPE_2026-09-19.md)
- **ACP Registry & Harnesses:** Publish custom `PMOVES-registry` entries (`pmoves-agent-zero` via [`../../../plans/ACP_REGISTRY_MANIFEST_DRAFT_2026-10-07.md`](../../../plans/ACP_REGISTRY_MANIFEST_DRAFT_2026-10-07.md), Archon `:3090` ACP adapter `W1-6`) and extend Pinokio PowerGlove → `PMOVES-skills` projection across all CLI/IDE harnesses.
- **Living-Docs & Open Notebook (`v1.14 → v1.16`):** Complete `PMOVES-Open-Notebook` promotion, close `shape-attestation-bridge` → Hi-RAG v2 compose attestation, and ingest verified living docs via `notebook-mcp` (`:8207`).
- **E2B Danger Room Stage (`W2`/`W3`):** Probe Linux `x86_64` `/dev/kvm` hosts (KVMs / `PMOVES-omarchy`), keep E2B cloud + SPARK `:3001` webview active in the interim, and wire `danger-room-test` worktree sandboxes.

### Track 3 — Data Mesh, Capacity Profiles & Distillation
- **Cipher Per-Node Capacity Profiles:** Implement `cipher_profile` (`node-vocabulary.yaml`), Qdrant named vectors (`q06b_1024` fleet + `q4b_2560` GPU-large), and `brv` edge floor per [`../plans/CIPHER_NODE_CAPACITY_PROFILES_2026-10-11.md`](../plans/CIPHER_NODE_CAPACITY_PROFILES_2026-10-11.md).
- **Fleet-Wide Garage Object Mesh:** Execute the operator-gated `pmoves-media` MinIO → Garage migration across Tier-1 always-on (`kvm2`, `kvm4-1`, `kvm4-2`, `pmoves-spark`) and Tier-2 desktop nodes per [`../architecture/JUICEFS_GARAGE_MIGRATION_PLAN.md`](../architecture/JUICEFS_GARAGE_MIGRATION_PLAN.md).
- **Unsloth & Model Fitness Loop:** Complete `pmoves/tools/unsloth_finetune.py` LoRA distillation on SPARK/5090 and persist `model.fitness.recorded.v1` scorecards from TensorZero + HF Research (`:8202`).

### Track 4 — Room Promotion, Village Gate & Guarded Settlement
- **Individual Room Activations:** Advance selected rehearsal rooms to `live` via P7 (`:8120`), signed CHIT cards, and Supabase/NATS audit proofs — one room per operator acceptance gate.
- **Required `village-gate` & ToKenism Staging Dry-Run:** Flip `village-gate` to required in branch protection (operator step) and execute the staged `tokenism.activation.pack.v1` dry-run prior to any live ledger settlement.

---

## Historical Archives

- Founding W1–W6 workstream blueprint (Mar–Jul 2026): [`../AGENTS/AGNOTE4482_ROADMAP_W1-W5.md`](../AGENTS/AGNOTE4482_ROADMAP_W1-W5.md)
- Archived Oct 2025 – Mar 2026 roadmap audit & M1/M2 sprint logs: [`../archive/ROADMAP_AUDIT_2025-10_TO_2026-03.md`](../archive/ROADMAP_AUDIT_2025-10_TO_2026-03.md)
- Rolling sprint priorities: [`../NEXT_STEPS.md`](../NEXT_STEPS.md)
