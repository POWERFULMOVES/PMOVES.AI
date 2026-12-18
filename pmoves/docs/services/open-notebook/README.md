# Open Notebook - Service Guide

Status: optional external integration (UI + API), with PMOVES automation hooks.

Last verified: 2026-03-06.

## Official documentation references
- Upstream repo: `https://github.com/lfnovo/open-notebook`
- API reference (v1.8.0): `https://github.com/lfnovo/open-notebook/blob/v1.8.0/docs/7-DEVELOPMENT/api-reference.md`
- Environment reference (v1.8.0): `https://github.com/lfnovo/open-notebook/blob/v1.8.0/docs/5-CONFIGURATION/environment-reference.md`
- Docker install guide (v1.8.0): `https://github.com/lfnovo/open-notebook/blob/v1.8.0/docs/1-INSTALLATION/docker-compose.md`

## Image policy for PMOVES
- **Default in PMOVES compose/env templates: `ghcr.io/powerfulmoves/pmoves-open-notebook:pmoves-latest`** (Phase 9L, 2026-04-15)
- Upstream reference image: `ghcr.io/lfnovo/open-notebook:1.8.0` (use only as a comparison/escape hatch)
- Current version state (verified 2026-04-15):
  - Upstream latest release: `v1.8.0` (published 2026-02-27)
  - PMOVES fork base: upstream 1.8 + 70 upstream commits merged via `5cc0ba4`, plus
    TensorZero provider mode, fail-closed auth, USER directive, /healthz + /metrics,
    Fernet credential encryption, Phase C hardening (NATS auth, no root SurrealDB defaults)
  - Fork commit tracked by submodule gitlink at `PMOVES-Open-Notebook @ 0533c8a`

Recommendation:
- Use the PMOVES fork image as the default. The `OPEN_NOTEBOOK_IMAGE` env var still exists as
  an override for pinning to a specific SHA tag or testing an upstream build.
- When bumping the PMOVES fork, bump the gitlink on `PMOVES.AI-Edition-Hardened`
  and let the GHCR build workflow publish a fresh `:pmoves-latest` + `:YYYYMMDD-sha7` tag.

## Compose wiring
- File: `pmoves/docker-compose.open-notebook.yml`
- Service: `open-notebook`
- Container name: `pmoves-open-notebook` (since Phase 9L, 2026-04-15)
- Network aliases: `pmoves-open-notebook` (canonical), `open-notebook` (short), and
  `cataclysm-open-notebook` (legacy alias retained per migration-safe topology policy,
  see `pmoves/docs/ARC/network_fabric.md` and `pmoves/tools/topology_chit_gate.py`).
- Ports (host -> container):
  - UI `${OPEN_NOTEBOOK_UI_PORT:-8503}:8502` (Next.js UI)
  - API `${OPEN_NOTEBOOK_API_PORT:-5055}:5055` (FastAPI backend)
- Networks: `pmoves-net`, `cataclysm-net`, `pmoves_api`, `pmoves_app` (all compatibility-mapped).

## PMOVES expected compatibility (with evidence level)
The following paths are expected to work against upstream `1.8.0` and PMOVES `1.6.2`.
- `pmoves/scripts/yt_transcripts_to_notebook.py` (manual dry-run verification)
- `pmoves/scripts/mindmap_to_notebook.py` (docs-verified API contract)
- `pmoves/scripts/hirag_search_to_notebook.py` (docs-verified API contract)
- `pmoves/services/notebook-sync/sync.py` (runtime integration via `notebook-sync`)
- `pmoves/services/deepresearch/worker.py` (runtime integration via `OPEN_NOTEBOOK_API_URL`)
- `pmoves/services/agent-zero/mcp_server.py` (contract-level compatibility)
- `pmoves/ui/app/api/notebook/sources/route.ts` (live probe through Notebook Workbench API route)

Compatibility expectations:
- API base must include port `5055`.
- Search API for v1.8 uses `POST /api/search` (legacy fallback remains `POST /api/v1/notebooks/search` for older deployments).
- Source creation endpoint `/api/sources/json` is supported.
- API auth is bearer token (`Authorization: Bearer <OPEN_NOTEBOOK_API_TOKEN>`).
- PMOVES keeps `OPEN_NOTEBOOK_API_TOKEN` and `OPEN_NOTEBOOK_PASSWORD` aligned by default to avoid credential drift.

Supporting operator checks:
- `make -C pmoves notebook-workbench-smoke`
- `curl -s http://localhost:5055/health`
- `curl -s http://localhost:4482/api/notebook/sources`

SurrealDB env note:
- Upstream docs use `SURREAL_PASSWORD`.
- PMOVES compose uses `SURREAL_PASS`, and PMOVES Open Notebook code supports fallback (`SURREAL_PASSWORD` or `SURREAL_PASS`).

### Recovery: API down, frontend up, `gaierror` on `open-notebook-surrealdb-ext`
Symptom (measured on knuckles 2026-12-10): `:8503` serves the UI, `:5055` resets the
connection, and the container log shows the `api` and `worker` programs crash-looping on
`gaierror: [Errno -3]` for host `open-notebook-surrealdb-ext`, then `entered FATAL state`.
The frontend's `wait-for-api.sh` gives up after 300 s and starts anyway, so the container
still reads `Up`.

Cause: the managed SurrealDB (`open-notebook-surrealdb` in
`docker-compose.open-notebook.yml`, added in #2324) was never created on that node. The
`open-notebook` container's config hash had drifted from the current compose, so it was
created by an older invocation, and `make up-open-notebook` had not been run since. Its
`depends_on` therefore never pulled the database up. Tell-tale: `pmoves/data/open-notebook/surreal_data` does not
exist.

Fix: run `make -C pmoves up-open-notebook`. It starts the managed SurrealDB and recreates
`open-notebook` if its config has drifted. Do not use `make up-external` for this. It starts
the `-ext` SurrealDB, which has the same `container_name` and `surreal_data` path, and that
risks two writers on one database. `supervisorctl` restarts are not available inside this
image (the supervisord config has no control socket), so a container restart or recreate is
the smallest action that brings `api` and `worker` back.
Proof: `curl -s http://127.0.0.1:5055/health` returns `{"status":"healthy"}`. On a fresh
database, the api log shows migrations running up to the current version (23 at the time of
writing).

## notebook-mcp (MCP wrapper for agents)
`pmoves-notebook-mcp` (`docker-compose.agents.yml`, source `pmoves/services/notebook-mcp/`)
exposes `save_note` / `search_notes` over streamable-http on
`${NOTEBOOK_MCP_BIND:-127.0.0.1}:${NOTEBOOK_MCP_PORT:-8207}` -> `/mcp`. Bring it up after
Open Notebook is healthy with `make -C pmoves recreate-svc SVC=notebook-mcp`. That is a
single service with `--no-deps`; `up-agents` would also touch agent-zero, archon and the rest.
Claude Code sessions get it through the `notebook-mcp` entry in `.claude/mcp.json`
(source of truth: `pmoves/config/mcp_inventory.json`). The wrapper does no inbound
auth of its own: it forwards a caller's bearer if one is sent, and otherwise uses its own
`OPEN_NOTEBOOK_API_TOKEN`. Keep notebook-mcp on loopback. Only notebook-mcp is
loopback-bound: Open Notebook itself (`pmoves-open-notebook`) publishes `0.0.0.0:5055` and
`0.0.0.0:8503` through `OPEN_NOTEBOOK_API_PORT` / `OPEN_NOTEBOOK_UI_PORT`. Those binds are
pre-existing and tracked separately; the `127.0.0.1:5055` in the proof above is just the
address the host-side probe uses.

If `save_note` / `search_notes` return `HTTP 401 {"detail":"Invalid password"}`, the token
pair has drifted. The fork's `api/auth.py` validates the bearer against
`OPEN_NOTEBOOK_PASSWORD` only. notebook-mcp, the `pmoves_notes` plugin and the other
consumers send `OPEN_NOTEBOOK_API_TOKEN`. `Invalid password` (not
`Missing authorization header`) means a non-empty bearer was sent and did not match, so both
names are set and hold different values. Measured on knuckles 2026-12-10. Fix this by
realigning the pair through the secrets pipeline, not by editing consumers one at a time.

## Make targets
- `make up-open-notebook`
- `make down-open-notebook`
- `make notebook-up`
- `make notebook-down`
- `make notebook-logs`
- `make notebook-set-password PASSWORD="<your-secret>"` (reuse the generated Open Notebook credential from your install/bootstrap flow)
- `make notebook-seed-models`

## PMOVES.YT transcript sync
`scripts/yt_transcripts_to_notebook.py` mirrors unsynced transcripts into Open Notebook and writes back:
- `notebook_source_id`
- `notebook_synced_at`

Required env:
- `SUPA_REST_URL` or `SUPABASE_REST_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `OPEN_NOTEBOOK_API_URL`
- `OPEN_NOTEBOOK_API_TOKEN`
- `YOUTUBE_NOTEBOOK_ID` (or `MINDMAP_NOTEBOOK_ID`)

Run:
```bash
python pmoves/scripts/yt_transcripts_to_notebook.py --limit 5 --dry-run
python pmoves/scripts/yt_transcripts_to_notebook.py --limit 25
```

## Quick validation commands
```bash
# health
curl -s http://localhost:${OPEN_NOTEBOOK_API_PORT:-5055}/health

# auth + source list
curl -s -H "Authorization: Bearer ${OPEN_NOTEBOOK_API_TOKEN}" \
  "http://localhost:${OPEN_NOTEBOOK_API_PORT:-5055}/api/sources?limit=1"

# provider catalog after seeding
curl -s -H "Authorization: Bearer ${OPEN_NOTEBOOK_API_TOKEN}" \
  "http://localhost:${OPEN_NOTEBOOK_API_PORT:-5055}/api/models/providers"
```

## Troubleshooting
- Port conflict: adjust `OPEN_NOTEBOOK_UI_PORT` and/or `OPEN_NOTEBOOK_API_PORT`.
- Auth failures (401): ensure `OPEN_NOTEBOOK_API_TOKEN` matches `OPEN_NOTEBOOK_PASSWORD`.
- Missing embeddings provider: run sync helpers with `--no-embed`, or configure local provider (`OLLAMA_API_BASE`) and rerun `make notebook-seed-models`.
- Missing notebook-sync updates: confirm `NOTEBOOK_SYNC_MODE=live`, then restart worker:
  `docker compose -f pmoves/docker-compose.yml --profile workers restart notebook-sync`
