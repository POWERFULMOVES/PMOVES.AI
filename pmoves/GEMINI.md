# PMOVES.AI Service Development — Gemini & Antigravity Guide

_Refreshed 2026-12-30 · Subtree companion to [`../GEMINI.md`](../GEMINI.md) and [`AGENTS.md`](AGENTS.md)_

This directory contains core platform services, Docker Compose overlays, configs, contracts, tools, and tests.

## 1. Agent Registry & Taxonomy (v1.5.0)

- **Single source of truth:** [`config/agent_registry.yaml`](config/agent_registry.yaml) (paired with [`configs/agent-teams.yaml`](configs/agent-teams.yaml), [`config/identity_vocabulary.yaml`](config/identity_vocabulary.yaml), and [`config/signing_identity_cards.yaml`](config/signing_identity_cards.yaml)).
- **Validate coupling:** `python3 pmoves/scripts/validate_agent_registry.py`
- **Query / regenerate topology:** `python3 -m pmoves.tools.agent_taxonomy_helper show <agent_name>`

## 2. Service Implementation Patterns

- **HTTP API:** FastAPI + uvicorn with `/healthz` and `/metrics` endpoints (see [`docs/operations/SERVICE_HEALTH_ENDPOINTS.md`](docs/operations/SERVICE_HEALTH_ENDPOINTS.md)).
- **LLM Routing:** Route LLM & embedding calls through **TensorZero Gateway** (`:3030`; OpenAI-compat embeddings at `/openai/v1/embeddings`).
- **Event Bus:** Authenticated **NATS JetStream** (`domain.entity.action.v{n}`, catalog in [`../.claude/context/nats-subjects.md`](../.claude/context/nats-subjects.md)).
- **Data Tier Ports:** Qdrant `:6333` · Neo4j `:7474`/`:7687` · Meilisearch `:7700` · Supabase Kong `:8000` / PostgREST `:3000` / Studio `:54323` · MinIO `:9000`/`:9001` · Open Notebook `:8503` (API `:5055`).
- **Rooms & Multimodal:** P7 Room Orchestrator `:8120` · OpenRoom `:5173/webuiapps/` · Flute-Gateway `:8055` (`services/flute-gateway/`) · Cipher Memory `:8105` (streamable-http `POST /mcp`).

## 3. MCP & Skills Surfaces

- **MCP Inventory:** [`config/mcp_inventory.json`](config/mcp_inventory.json) (reconciled with [`../.claude/mcp.json`](../.claude/mcp.json)) — do not hand-add ad-hoc MCP env keys.
- **Harness Overlays & Skills:** [`docs/TAC/TAC_HARNESS_OVERLAY_MAP.md`](docs/TAC/TAC_HARNESS_OVERLAY_MAP.md) & [`../skills/README.md`](../skills/README.md).

## 4. Development & Verification Workflow (Known Roads)

- **Environment loading:** `env.shared` is Docker `env_file` format, NOT bash — run scripts/pytest via `bash pmoves/scripts/with-env.sh <cmd>`. Never commit secrets or edit generated `env.tier-*` files.
- **Stack bring-up:** `make -C pmoves overlay-up-<tier>` (`core` / `agents` / `media` / `ui` / `workers` / `apps`), `make -C pmoves rebuild-svc SVC=<svc>`, `make -C pmoves secrets-funnel`, `make -C pmoves smoke`.
- **Tests & CI gates:** `bash pmoves/scripts/with-env.sh pytest ...` (≥80% docstring coverage on new Python), `make -C pmoves submodule-integrity`, `python3 pmoves/tools/validate_command_anchors.py`.
- **Observability:** Prometheus `:9090` · Grafana `:3002` · Loki `:3100`.

## 5. Directory Structure

- `pmoves/services/` — Microservices (FastAPI / TypeScript)
- `pmoves/contracts/` — Versioned event schemas (`*.v{n}.schema.json`) and topic maps
- `pmoves/config/` & `pmoves/configs/` — Registries, rooms catalog, model suits, TAC trees
- `pmoves/docs/` — Operations, architecture, AGENTS coordination (`AGNOTE4482*`), and audits
- `pmoves/tests/` — Unit, smoke, integration, and hardening tests

---

_See [`docs/AGENTS/PMOVES_AGENT_CLASS_TAXONOMY.md`](docs/AGENTS/PMOVES_AGENT_CLASS_TAXONOMY.md) and [`docs/operations/PR_CLOSEOUT.md`](docs/operations/PR_CLOSEOUT.md) before opening a PR._
