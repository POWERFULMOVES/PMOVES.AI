# Agent Zero — Live API Reference

> **This is the canonical Agent Zero API reference.** Route list re-verified against
> `pmoves/services/agent-zero/main.py` on 2026-08-14; endpoint summaries were probed
> from `http://pmoves-powerfulmoves:8080/openapi.json` and `/mcp/commands` on 2026-05-16.
> `.claude/context/mcp-api.md` is **SUPERSEDED** — it documents six endpoints that were
> never implemented and an `MCP_CLIENT_SECRET` Bearer scheme that authenticates nothing.
>
> The **Launcher instances and provenance** section is a separate measurement (2026-11-18);
> it does not re-probe the routes above, whose dates stand as stated.
>
> Use this when driving Agent Zero from a CLI — e.g., from B850-CLAUDE (Knuckles) over Tailscale.

## Endpoint base + auth

**Production endpoint** (2026-05-17): `http://pmoves-powerfulmoves:8080` (5090 / POWERFULMOVES Windows host; reachable from any Tailscale peer).

| Health field | Value |
|--------------|-------|
| FastAPI title | `Agent Zero Supervisor` |
| Version | `0.1.0` (FastAPI app); `v0.9.8.2` (AZ runtime) |
| Runtime branch / commit | `main` / `fa65fa3ddc12b46efed05bd7884a5aa64209901e` (2026-02-24) |
| NATS URL | `${NATS_URL}` (set via env; default `nats://localhost:4222`) |
| JetStream stream | `AGENTZERO` |
| Subjects | `agentzero.task.v1`, `agentzero.memory.update` |

**Auth**: the 14 core routes take **no inbound auth**. `main.py` declares no auth
dependency, no security scheme and no middleware; `MCP_CLIENT_SECRET` /
`MCP_CLIENT_ID` appear nowhere under `pmoves/services/`. (`brand_defaults.py`
auto-generates an `MCP_CLIENT_SECRET` into tier env files, but nothing reads it.)
Do not send `Authorization: Bearer $MCP_CLIENT_SECRET` — it authenticates nothing.

The supervisor forwards `X-API-KEY` (`AGENT_ZERO_API_KEY`, `main.py:84` and
`main.py:265-266`) *outbound* to the A0 runtime, which validates it against
`mcp_server_token`. Two surfaces that do authenticate inbound:

| Surface | Header |
|---|---|
| A0 runtime on 8081 (incl. `/t-{token}/sse`) | `X-API-KEY` (or `api_key` in the JSON body) |
| A2A routes on 8080 | `Authorization: Bearer <supabase-jwt>` — see below |

A 401 on a core route means an ingress in front of 8080 added auth, not this service.

## REST endpoint inventory (14 core endpoints + 8 A2A)

Verified via `GET /openapi.json` on 2026-05-16. Method → path → summary:

| Method | Path | Summary |
|--------|------|---------|
| `GET` | `/healthz` | Returns NATS connection + git info + pid + runtime version |
| `GET` | `/config/environment` | Active environment / form configuration |
| `GET` | `/metrics` | Prometheus-style metrics |
| `GET` | `/mcp/commands` | List 17 MCP commands available |
| `POST` | `/mcp/execute` | Execute named MCP command with arguments |
| `POST` | `/tasks` | Submit task with `TaskSubmissionRequest` body |
| `GET` | `/jobs/{context_id}` | Job status by context id |
| `POST` | `/sessions` | Send session message (interactive chat-style) |
| `GET` | `/memory` | List memories (query `limit`, etc.) |
| `POST` | `/memory` | Create memory record |
| `GET` | `/memory/{memory_id}` | Get specific memory |
| `PUT` | `/memory/{memory_id}` | Update memory |
| `DELETE` | `/memory/{memory_id}` | Delete memory |
| `POST` | `/events/publish` | Validate `{topic, payload}` against `pmoves/contracts/topics.json` and publish an envelope to NATS. Unregistered topic → `422` `unknown_topic` with the sorted `known_topics` list; payload failing the topic schema → `422` `invalid_payload`. Before 2026-11-23 both were an unhandled `500`. Command-class `claw.*` topics need an `X-API-KEY` header equal to the supervisor's `AGENT_ZERO_API_KEY` (`403` otherwise, including when the key is unset), and their envelope `source` is fixed to `agent-zero-supervisor`. Every other topic is unchanged and needs no key. |

### `TaskSubmissionRequest` body shape

```jsonc
{
  "message": "string",                  // required: task description
  "attachments": [/* Attachment[] */],  // optional
  "lifetime_hours": 24.0,               // optional, number | null
  "metadata": {                          // optional, arbitrary additional fields
    "any": "key"
  }
}
```

## MCP command inventory (17 commands)

Verified via `GET /mcp/commands` on 2026-05-16:

| Command | Description |
|---------|-------------|
| `a2a.strategic_handoff` | Handoff complex reasoning tasks to the Gemini Cognitive Core (context, task) |
| `comfy.render` | Trigger a ComfyUI render via render webhook |
| `e2b.desktop.create` | Create a new E2B desktop sandbox with GUI access (duration, memory_mb, resolution) |
| `e2b.sandbox.create` | Create a new E2B sandbox for code execution (duration, memory_mb, cpu_limit) |
| `e2b.sandbox.execute` | Execute code in an existing E2B sandbox (sandbox_id, language, code) |
| `e2b.sandbox.terminate` | Terminate an existing E2B sandbox (sandbox_id) |
| `e2b.spell.execute` | Execute an E2B spell (predefined code pattern) (spell_name, parameters, timeout) |
| `e2b.surf.scrape` | Scrape/web surf a URL and extract content (url, depth, extract_content, follow_links) |
| `form.get` | Return the currently configured MCP form |
| `form.switch` | Switch the active MCP form |
| `geometry.calibration.report` | Send calibration results to geometry gateway |
| `geometry.decode_text` | Decode text embeddings (mode, constellation_id, k=5, optional shape_id) |
| `geometry.jump` | Jump to a geometry point by ID |
| `geometry.publish_cgp` | Publish a constellation graph program to the geometry gateway |
| `ingest.youtube` | Ingest a YouTube URL via the ingest pipeline |
| `media.transcribe` | Generate or fetch transcript for a video |
| `notebook.search` | Search Open Notebook for curated notes |

**Default form**: `POWERFULMOVES` (5090 box). Runtime knowledge_base dir: `runtime/knowledge`. MCP runtime dir: `runtime/mcp`. Forms directory: `configs/agents/forms`.

## CLI invocation patterns

All examples use `pmoves-powerfulmoves` as the Tailscale hostname; substitute as needed.

> **Auth caveat**: none of the core routes below take inbound auth, so the examples send no auth header — that is correct, not brevity. See the Auth section above.

> **Health endpoint convention**: `/healthz` is the repo-wide standard (200+ references). Some services use `/health` or `/api/health` — see `agent_registry.yaml` or `NEXT_PUBLIC_*_HEALTH_PATH` env vars for per-service overrides. The AZ supervisor has fallback logic: `/healthz` → `/api/health` → `/`.

### Health probe
```bash
curl -s http://pmoves-powerfulmoves:8080/healthz | jq '.nats, .runtime'
```

### List MCP commands
```bash
curl -s http://pmoves-powerfulmoves:8080/mcp/commands | jq '.commands[] | {name, description}'
```

### Execute an MCP command — `notebook.search`
```bash
curl -sXPOST http://pmoves-powerfulmoves:8080/mcp/execute \
  -H 'content-type: application/json' \
  -d '{
    "name": "notebook.search",
    "arguments": {"query": "enhanced script"}
  }'
```

### Execute an MCP command — `ingest.youtube`
```bash
curl -sXPOST http://pmoves-powerfulmoves:8080/mcp/execute \
  -H 'content-type: application/json' \
  -d '{
    "name": "ingest.youtube",
    "arguments": {"url": "https://www.youtube.com/playlist?list=PL..."}
  }'
```

### Submit a free-form task
```bash
curl -sXPOST http://pmoves-powerfulmoves:8080/tasks \
  -H 'content-type: application/json' \
  -d '{
    "message": "Review enhanced scripts from playlist X and hand off to Archon mint",
    "metadata": {
      "source_node": "B850-CLAUDE",
      "downstream": ["archon"]
    }
  }' | jq '.context_id'
```

### Poll a job
```bash
curl -s "http://pmoves-powerfulmoves:8080/jobs/<context_id>" | jq
```

### List recent memories
```bash
curl -s "http://pmoves-powerfulmoves:8080/memory?limit=10" | jq
```

## NATS subjects (subscriber side)

AZ subscribes (per `/healthz`):
- `agentzero.task.v1` — task submission/coordination
- `agentzero.memory.update` — memory write events

JetStream stream `AGENTZERO` retains these. Other PMOVES NATS subjects (e.g. `archon.mint.*.v1`, `chit.signed.v1`, `tokenism.*`, `geometry.*`) are publisher-side or consumed by other services — see `.claude/context/nats-subjects.md` for the catalog.

### Receive path for fire-and-forget subjects

`claw.task.assign.v1` and the other coordination subjects (`branch.>`, `chit.>`, `p7.>`, `owner.presence.>`) are core NATS, not JetStream. A message published while nothing is subscribed is dropped, and the publisher gets no error. A node has **no receiver** for them until `make -C pmoves nats-agent-inbox` (or an equivalent agent runtime) is running there. Check with the NATS monitor's `connz?subs=1` before assuming delivery.

- **Measured 2026-11-23 on node 5090:** 32 client connections, 0 subscribers on any of those subjects until the inbox was started.
- **Inbox identity:** the inbox listens and writes its JSONL as `PMOVES_AGENT_ID`, else `PMOVES_REGISTER_IDENTITY`, else the node resolver `pmoves/tools/agent_terminal_theme.py --whoami` (the identity node-sitrep prints), else `<hostname>-agent`. It used to default to the literal `5090-CODEX` on every node.
- **Publishing:** `make -C pmoves nats-pub SUBJECT=... PAYLOAD='<json>'` takes JSON with spaces, apostrophes, and `$` intact.
- **Authorization:** publishing `claw.*` over HTTP (`POST /events/publish`) requires the supervisor API key; a raw NATS publish, including `make nats-pub`, still needs the bus credentials.

## A2A protocol routes (8 paths, conditionally mounted)

Not part of the 14 above and **absent from `/openapi.json` when the A2A import
fails** — `main.py:54-57` sets `create_a2a_router = None` on ImportError, and
`main.py:673-674` only includes the router when it loaded. Source:
`pmoves/services/agent-zero/python/features/a2a/server.py`.

| Method | Path |
|--------|------|
| `GET` | `/.well-known/agent-card.json` |
| `GET` | `/.well-known/agent.json` (legacy alias, `include_in_schema=False`) |
| `POST` | `/a2a/v1/tasks` |
| `GET` | `/a2a/v1/tasks` |
| `GET` | `/a2a/v1/tasks/{task_id}` |
| `POST` | `/a2a/v1/tasks/{task_id}/cancel` |
| `POST` | `/a2a/v1/tasks/{task_id}/artifacts` |
| `POST` | `/a2a/v1/discover` |

**Auth (differs from the core routes):** these require
`Authorization: Bearer <supabase-jwt>`, validated against `SUPABASE_JWT_SECRET`
via python-jose (`server.py:72-90`). Gated by `A2A_DISCOVERY_PUBLIC` and
`A2A_TASKS_PUBLIC` — both default `false` in compose, so auth is required
unless explicitly opened.

## Launcher instances and provenance

Measured 2026-11-18 on node 5090. Everything above describes the compose service; most
Agent Zero instances an operator touches on a desktop node are something else.

| Shape | Container | Image | usr dir |
|---|---|---|---|
| Compose service | `pmoves-agent-zero-1` | built from `pmoves/services/agent-zero/Dockerfile` | `pmoves/data/agent-zero/usr` (bind mount) |
| Agent Zero Launcher instance | `a0-inst-<name>` | `agent0ai/agent-zero:latest` (upstream v2.14) on all three 5090 instances | `~/agent-zero/<instance>/usr` (one per instance) |
| Instances compose service | service `agent-zero-darkxside-inst`, container `pmoves-agent-zero-darkxside-inst` (`pmoves/docker-compose.agent-zero-instances.yml`) | `agent0ai/agent-zero:latest` | the DARKXSIDE Launcher instance's usr dir, via `A0INST_USR_DIR` |

**Config written into the repo's `pmoves/data/agent-zero/usr` reaches only the compose
service. Launcher instances never receive it.** The third row registers the DARKXSIDE
Launcher instance as a compose service on the SAME usr dir, so it reads exactly what that
instance reads; `INSTANCE=darkxside-inst` targets that dir (below).

**Which Launcher is installed.** The Electron app (`a0-launcher`) on 5090 is the upstream
`agent0ai/a0-launcher` build, v1.9; its `resources/app-update.yml` names owner `agent0ai`.
It self-updated from 1.8.0 to 1.9 on 2026-10-21 after an operator-accepted prompt
(electron-updater, `autoDownload=false`). Upstream v1.10 shipped 2026-11-17 and changes
Host-access defaults for new instances.

**The PMOVES fork is buildable but still unshipped.** `POWERFULMOVES/PMOVES-a0-launcher`
main (merge `629d289`, 2026-11-19) is upstream v1.10 plus five merged PRs: #1 enforces
login/password pairing at instance creation, #2 adds a registry-qualified backend image
repo override, #3 makes the digest endpoints registry-aware, #4 merges upstream v1.10 and
points the `package.json` publish block, release verification and forge homepage at the
fork (so a fork build updates from the fork, not back to `agent0ai`), and #5 restores
the Docker Hub `/token` auth path that #3 broke. The fork still has no tags and no
releases, so its executables workflow (fires on a `v*` tag) has never run and there is
still no fork installer to download; pushing a `v*` tag on fork main is the remaining
operator step before install.

**Fork overrides are environment variables, not Launcher settings (fork build only).** A
fork build's Electron shell reads them at process start; the installed upstream v1.9
Launcher may ignore them. `docker_manager/state.json` has no image field. Variables set
only in a shell session never reach a Start-menu launch, but user- or system-scope
variables (`setx`, or System Properties) are inherited, so `setx` is the persistent route.

| Variable (fork build only) | Effect |
|---|---|
| `A0_BACKEND_IMAGE_REPO` | Backend image repo; accepts registry-qualified, e.g. `ghcr.io/powerfulmoves/pmoves-agent-zero` |
| `A0_LAUNCHER_GITHUB_REPO` | Release / content source |
| `A0_LAUNCHER_LOCAL_REPO` + `A0_LAUNCHER_USE_LOCAL_CONTENT` | Local content |

GHCR `ghcr.io/powerfulmoves/pmoves-agent-zero` publishes `latest` / `pmoves-latest`
(2026-11-06) plus `candidate-*` tags. No 5090 Launcher instance runs it today.

**Model presets.** `make -C pmoves a0-model-sync` / `a0-model-sync-check` generate / check
`pmoves/data/agent-zero/usr/plugins/_model_config/presets.yaml` from the model registry.
`INSTANCE=` selects a registered usr dir (`INSTANCE=darkxside-inst` maps to
`A0INST_USR_DIR`: `models_sync.py:444`, `pmoves/docs/MODEL_PRESET_LIFECYCLE.md:63`) and
`OUT=` names an arbitrary target file.

Agent Zero also writes this file. Upstream's `_model_config` startup migration rewrites it
whenever it is not in A0's canonical form, or when `config.json` selects a preset that no
longer exists. It writes in place, so a file the runtime uid (65532) cannot write stops the
runtime with EACCES. `pmoves-agent-zero-1` exited 3 this way on 2026-12-22, after a
`git pull` replaced the tracked file as the host user. The fix (lane
`fix/a0-presets-ownership-2026-12-22`): the generator emits the canonical form, `a0-model-sync` replaces the file by atomic rename, and the wrapper re-homes
the two `_model_config` files before the runtime starts. Upstream sources and the
measurements are in `pmoves/docs/MODEL_PRESET_LIFECYCLE.md` § "Agent Zero writes this file
too".

`make -C pmoves a0-model-sync-check` on 5090:

| Date | Checkout | Exit | Result |
|---|---|---|---|
| 2026-11-18 | stale checkout: node `main`, 98 commits behind `origin/main`, predates PR #3396 | `1` | fallback-template WARNING, then `DRIFT`; JSON `presets` `["TensorZero"]` |
| 2026-11-19 | worktree at `origin/main` | `2` | `"check": "undecided"`, `"reason": "registry_unreachable"` |

The 11-18 exit 1 came from a checkout older than commit `361e26e9a0b` (PR #3396), which
added the exit-2 UNDECIDED contract: `_check_undecided` (`models_sync.py:802-808`) is
called from `:841-846` when `--check` runs with `source == "template_fallback"`. Current
code behaves as documented. The 11-19 exit 2 was measured correctly but explained wrongly:
the SQL fallback failed with `relation "pmoves_core.v_service_models" does not exist` and
this section said the registry migration was missing on 5090. It is not. The node's
database `pmoves` has 61 migrations and 24 seeds in `public.pmoves_bootstrap_history`
(applied 2026-11-06) and the view exists there. The fallback in `models_sync.py` was
hard-coded to `psql -U postgres -d postgres`, a near-empty sibling database on the same
server, so it could never see the view on any compose node; the 11-19 confirmation probe
made the same `-d postgres` mistake. Fixed 2026-11-22: the fallback now reads
`POSTGRES_USER` / `POSTGRES_DB` from the DB container (`MODEL_SYNC_DB_USER` /
`MODEL_SYNC_DB_NAME` override). The remaining operator item is only updating the node's
`main` checkout. For comparison, the committed docked file has 3 presets and the
DARKXSIDE Launcher instance holds 6 (Default, Efficiency, Power, PMOVES, Agentic, Voice).

**WARN: `OUT=` at a Launcher usr dir, or `INSTANCE=darkxside-inst`.** A sync archives the
live file to `pmoves/data/model-sync/review/` first, replaces only generator-owned presets
(Default, TensorZero, Registry, Fallback-N; this instance has only Default among them), and carries
Efficiency, Power, PMOVES, Agentic and Voice over verbatim (`models_sync.py:408-409`,
`:749-765`, `:895-910`). The real hazard is the new Default: it routes chat to the
TensorZero gateway by its compose-network service name, which a Launcher instance outside
`pmoves-net` may not resolve. Run it only after the registry path is healthy.

**Container-local fixes that are not in any fork yet** (they vanish on image replacement):
in the DARKXSIDE instance, `/etc/supervisor/conf.d/supervisord.conf` has
`[program:signal_bridge]` set to `autostart=false` (2026-11-08). The upstream image's
supervisor event listener kills PID 1 on ANY program FATAL, and the unconfigured Signal
plugin bridge went FATAL, giving a 5-minute crash loop. Plugin toggles do not edit
supervisord program blocks. The durable home is the `PMOVES-Agent-Zero` fork image, or a
plugin that registers its supervisord program with `autostart=false`.

**Startup gap.** Agent Zero loads every saved chat (blocking) before uvicorn listens. On
DARKXSIDE (94 chats, 2,867 files, 262 MB over the Windows bind mount) the UI is unreachable
for 6-8 minutes after every start, and the Launcher restart button resets that clock.
Levers: archive heavy chats from the A0 UI; do not restart during startup; keep model
weights out of the project tree (the Time Travel plugin's `git add -f -A` snapshots the
whole project, and 2.7 GB of weights under `research/models` strand its index lock; the
`-f` is why `.gitignore` cannot save the weights).

**Docker Desktop restart vs container fault.** A Docker Desktop restart shows identical
SIGTERM timestamps across unrelated containers plus fleet-wide "Up N minutes".
`RestartCount` resets to 0 whenever the Launcher issues `docker start`, so read
`docker logs -t` boundaries instead of trusting the counter.

## Drift detection

Run periodically to catch shifts between this doc and live state:

```bash
# Endpoint count drift
curl -s http://pmoves-powerfulmoves:8080/openapi.json \
  | jq '.paths | to_entries | length'
# Expected: 14 (as of 2026-05-16)

# MCP command count drift
curl -s http://pmoves-powerfulmoves:8080/mcp/commands \
  | jq '.commands | length'
# Expected: 17
```

If counts diverge from this doc, re-fetch `/openapi.json` + `/mcp/commands`, update tables here, file a register entry referencing the version bump.

## Cross-references

- **Superseded, do not use**: [`.claude/context/mcp-api.md`](../../../.claude/context/mcp-api.md) — ghost endpoints, retained for historical intent only
- **Catalog entry** (port, health, role): [`.claude/CATALOG.md`](../../../.claude/CATALOG.md) § Agent Coordination & Orchestration
- **Slash commands wrapping these endpoints**: [`.claude/commands/agents/`](../../../.claude/commands/agents/) (status, execute, subordinate, mcp-query, task-status)
- **Forms directory** (referenced by `form.get` / `form.switch`): `pmoves/configs/agents/forms/`
- **B850 CLI orchestration entry-point**: [`pmoves/docs/NODE_PROFILES/B850-CLAUDE.md`](../NODE_PROFILES/B850-CLAUDE.md)
- **DARKXSIDE-AZ-5090 form work** (PR #1514, merged 2026-05-16/17): adds the operator's named form to this AZ instance — see commit `0f84ad5a4`-class refs.
