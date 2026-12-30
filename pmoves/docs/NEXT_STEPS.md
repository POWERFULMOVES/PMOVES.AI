# PMOVES.AI • NEXT STEPS (Rolling Operational Priorities)

_Last updated: 2026-12-20_

> **Rolling sprint pointer.** Do not accumulate multi-month changelogs here. What already shipped lives in [`AGENTS/AGNOTE4482_SITREP.md`](AGENTS/AGNOTE4482_SITREP.md) (§ *Convergence Wave Index*). Who holds an active lane right now lives in [`AGENTS/AGNOTE4482PHI.t1.md`](AGENTS/AGNOTE4482PHI.t1.md), queried read-only via `uv run --script pmoves/tools/register_status.py`.

---

## Live Coordination & Closeout Surfaces

| Surface | Canonical Path / Tool | Rule |
|---------|-----------------------|------|
| **Cold-Start Orientation & Wave History** | [`pmoves/docs/AGENTS/AGNOTE4482_SITREP.md`](AGENTS/AGNOTE4482_SITREP.md) | Read first on fresh sessions; holds the Apr–Dec 2026 Convergence Wave Index. |
| **Gateway & Doctrine** | [`pmoves/docs/AGENTS/AGNOTE4482.md`](AGENTS/AGNOTE4482.md) | Canonical pointers, P7 stage manager (`:8120`), Three-Body / Village Rule, AGInTZ awareness ledger. |
| **Active Claim Register** | [`pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`](AGENTS/AGNOTE4482PHI.t1.md) | Query open/expired claims via `uv run --script pmoves/tools/register_status.py`. File claims/releases via `make -C pmoves register-claim` / `register-release` (`pmoves/config/identity_vocabulary.yaml` gates authors). |
| **Guarded PR Merge Gate** | [`pmoves/docs/operations/PR_CLOSEOUT.md`](operations/PR_CLOSEOUT.md) | Executable contract (`pmoves/tools/pr_closeout.py`, `make -C pmoves pr-closeout-audit` / `pr-closeout-merge`). Outranks all generic merge routes on `PMOVES.AI` (`#3595`). |
| **Production Three-Body ACK Ledger** | [`pmoves/docs/AGENTS/AGNOTE4482_SIGNOFF_CHECKLIST.md`](AGENTS/AGNOTE4482_SIGNOFF_CHECKLIST.md) | Wave/production signoffs (`[ACK: delivery] [ACK: control] [ACK: memory]`). |
| **4-Lane Operator Execution Plan** | [`pmoves/docs/PMOVES.AI PLANS/ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md`](PMOVES.AI%20PLANS/ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md) | Dry-run-first operator roadmap (`#3353`): Composio KVM2, SPARK VSS + Flute voice, Jetson combiner, Voice + Sentinel + Jev sweep, autoresearch. |
| **Platform Roadmap & Plan Index** | [`pmoves/docs/PMOVES.AI PLANS/ROADMAP.md`](PMOVES.AI%20PLANS/ROADMAP.md) · [`README_DOCS_INDEX.md`](PMOVES.AI%20PLANS/README_DOCS_INDEX.md) | Macro milestones and consolidated plan index. |

---

## Multi-Lane / Stale-TTL Layup Doctrine (DARKXSIDE, 2026-12-20)

- **Expired TTLs are layups, not dead weight.** When a node goes offline or a provider hits a token/quota ceiling, its expired `CLAIM` row in `AGNOTE4482PHI.t1.md` becomes an open baton — that resilience is why PMOVES is multi-node, multi-provider, and multi-model (MOF capacity-class lattice, `pmoves/docs/architecture/PMOVES_MOF_ARCHITECTURE.md`).
- **Lanes are multi-lane batons, never single-owner silos.** Any available node/harness with matching capacity may inspect `uv run --script pmoves/tools/register_status.py`, verify and peer-close already-merged layups via `make -C pmoves register-release BATON_FROM='<prior-holder>'`, or pick up and finish open draft PRs/branches through `PR_CLOSEOUT.md`.

---

## Immediate Priorities (Dec 2026 → Q1 2027)

### 1. Multi-Lane Layup Drain (`AGNOTE4482PHI.t1.md`)
- Sweep expired claims surfaced by `uv run --script pmoves/tools/register_status.py`: peer-close already-merged PR claims (`BATON_FROM=`) and triage active draft-PR layups (`#3317` AGInT passport design, `#3431` Invidious compose keys, `#3535` NATS inbox, `#3567`/`#3570` 5090 ops reconciliation, `#3573` LEDGE, `#3407`/`#3412` SPARK fixes, `#3372` mention routing).

### 2. Open Notebook `v1.14 → v1.16` Upgrade & Curated `darkxside` Ingest
- Complete the staged `PMOVES-Open-Notebook` promotion (`v1.8.0` live GHCR → `v1.14.0` fork overlay w/ SurrealDB migrations 12→23, UID 1000 data ownership, funneled `OPEN_NOTEBOOK_ENCRYPTION_KEY`, and `TENSORZERO_BASE_URL=http://tensorzero-gateway:3000/openai/v1` → upstream `v1.16.0`).
- Bring up `notebook-mcp` (`127.0.0.1:8207`, `make -C pmoves recreate-svc SVC=notebook-mcp`), run `make -C pmoves notebook-seed-models`, and ingest refreshed keystone/service docs (`type="text"`) into the `darkxside` notebook (`pmoves/docs/services/open-notebook/README.md`).

### 3. SPARK Stack, Harness Parity & Model Fabric Alignment
- Wire `shape-attestation-bridge` into the worker tier (`spark-shape-worker → CHIT attestation → Hi-RAG v2`), complete `pmoves/tools/unsloth_finetune.py` dataset/trainer execution, and verify GPU-backed `Hi-RAG v2` (`:8086`), `Agent Zero` (`:8080`), `hf-mcp-server` (`:8203`), and `hf-research-agent` (`:8202`) on `pmoves-spark`.
- Extend Pinokio PowerGlove + `PMOVES-skills` launch projection (`#3351`, `#3594`) and `pmoves/config/identity_vocabulary.yaml` across all active harnesses (including Antigravity / Gemini CLI, `minimax-pmoves` `#3602`, `crush-pmoves`, `kilo-pmoves`, and Hermes).
- Reconcile `pmoves/config/provider_catalog.yaml`, `pmoves/tensorzero/config/tensorzero.toml`, and `pmoves/configs/model-suits/` against live `pmoves-spark` Ollama models and frontier provider catalogs (`pmoves/tools/provider_verifier_gate.py`).

### 4. 4-Lane Operator Dry-Run Execution (`#3353`) & Per-Room CHIT Activation
- Execute the dry-run-gated lanes in `ROADMAP_4LANE_RESEARCH_DRYRUN_2026-10-11.md`: Composio MCP proxy (`#3399`) on KVM2, `PMOVES-Spark-VSS` ↔ Flute (`:8055`) voice junction, sequenced Jetson Orin Nano Super (`jons-edge.room.control`) updates, and `fleet-sentinel` (`:8116`) + AgentJev watcher bring-up.
- Promote individual rehearsal rooms in `pmoves/config/rooms/catalog.json` (16 rooms: 15 `rehearsal`, 1 `live` `persona.room.livingdoc`) through the cryptographic CHIT live gate (`pmoves/docs/ROOM_MANIFEST_CONTRACT.md`, `make -C pmoves room-catalog-stage-check`) — never bulk-promote.

### 5. Governance & Settlement Gates (Operator-Gated)
- Promote `village-gate` to a required GitHub branch-protection status check once its GitHub-hosted green track record is accepted (`AGNOTE4482_SIGNOFF_CHECKLIST.md`).
- Keep live ToKenism / Firefly settlement gated behind a signed `tokenism.activation.pack.v1` staging dry-run (`pmoves/docs/TOKENISM_PRODUCTION_ACTIVATION_PACK_2026-05-27.md`, `pmoves/docs/PMOVES.AI PLANS/PMOVES_TOKENISM_MULTI_STATUS.md`).
- Execute the operator-gated JuiceFS → fleet-wide Garage object-store migration (`pmoves/docs/architecture/JUICEFS_GARAGE_MIGRATION_PLAN.md`) and Cipher per-node capacity embedding profiles (`pmoves/docs/plans/CIPHER_NODE_CAPACITY_PROFILES_2026-10-11.md`).

---

## Historical Snapshots

- Archived `2025-10` → `2026-07-17` changelog & checklists: [`archive/NEXT_STEPS_2026-07-17.md`](archive/NEXT_STEPS_2026-07-17.md)
- Archived `2025-09-08` snapshot: [`archive/NEXT_STEPS_2025-09-08.md`](archive/NEXT_STEPS_2025-09-08.md)
