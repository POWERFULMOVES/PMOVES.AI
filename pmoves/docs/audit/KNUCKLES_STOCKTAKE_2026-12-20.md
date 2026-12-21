# Knuckles Stock-Take — 2026-12-20

**Node:** knuckles (B850) · **Identity:** `B850-CLAUDE (Knuckles)` (card 036 `b850-claude`, registry `claude_b850`)
**Lane:** `docs/b850-stocktake-2026-12-20`, claimed in `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md` (PR #3614)
**Source survey:** Cipher record `302QN-62--sg` (agentId `b850-claude`), written by the `stocktake-survey` researcher and spot-checked by B850-CLAUDE
**Re-measured:** 2026-12-20 evening local (around 2026-12-21T02:40Z), read-only, against `origin/main` at `1a7de84e4`
**Status:** point-in-time snapshot. This is not a living doc and is not registered in `pmoves/configs/living_docs_registry.yaml`.

---

## 0. Method and disclosure

Every finding below was re-measured before it was written, or it is marked **not re-measured**. Each one cites the command run (with a short result) or a `file:line` on `origin/main` at `1a7de84e4`.

Rules followed during measurement:

- Read-only only. No restarts, no `compose up`/`restart`, no writes to databases or NATS. Postgres reads ran with `default_transaction_read_only=on`.
- No secret reads. No reads of `env.shared`, `*.env`, tier env files or key manifests, and no `docker inspect .Config.Env`. URL-bearing fields were parsed in-process and reduced to `scheme` plus `userinfo present: yes/no`. No credential, URL or address appears in this doc.
- "Empty" is reported as what was measured: which surface, which query, which count. A zero on one surface is not a claim that nothing is stored anywhere (§9).

Tags used: **re-confirmed** (matches the survey), **changed** (measurement differs from the survey; the difference is stated), **not re-measured**.

---

## 1. NATS JetStream: 13 streams, one holds a message

**Re-confirmed, with one refinement.**

Command: `curl -s "$(bash .claude/scripts/nats-endpoint.sh)/jsz?streams=true&config=true&consumers=true"`. The first measurement ran inside `pmoves-nats-1` (via `docker exec`, against the container-side monitor port). A re-run through the host endpoint that `nats-endpoint.sh` derives gave the same counts (13 streams, 1 message, 18 connections). Do not dial the container-side port from the host: on a default node the host port is different (see `pmoves/docs/NATS_CONFIGURATION.md`, "NATS monitor port").

| Stream | Subjects | Storage | msgs | last_seq | Consumers |
|---|---|---|---|---|---|
| AGENT_INBOX | `pmoves.agent.inbox.*.v1` | file | 1 | 3 | `inbox-b850-claude`, `inbox-crush` |
| AGENTZERO | `agentzero.task.v1`, `agentzero.memory.update` | file, workqueue | 0 | 0 | 2 |
| GEOMETRY_CGP | `geometry.>` | file | 0 | 0 | `tokenism-cgp-consumer` |
| ARCHON | `archon.>` | file | 0 | 0 | 0 |
| BOTZ_COORDINATION | `botz.>` | file | 0 | 0 | 0 |
| COMFY_COLLAB | `comfy.collab.>` | file | 0 | 0 | 0 |
| COMPUTE | `mesh.node.announce.>`, `compute.nodes.>` | file | 0 | 0 | 0 (created 2026-12-20) |
| CONTENT_PROVENANCE | `content.>` | file | 0 | 0 | 0 |
| HELPDESK | `helpdesk.>` | file | 0 | 0 | 0 |
| MESH_GPU | `mesh.gpu.>` | file | 0 | 0 | 0 |
| ROOMS | `room.>` | file | 0 | 0 | 0 |
| TOKENISM_ATTRIBUTION | `tokenism.>` | file | 0 | 0 | 0 |
| voice_relay | `voice.agent.response.v1` | file | 0 | 0 | 0 |

- All 13 streams use file storage. A purge keeps the sequence counter, so `last_seq 0` means the stream has never stored a message since it was (re)created; purge keeps the counter, but delete+create resets it. That holds for 12 of the 13.
- AGENT_INBOX has stored 3 messages (`last_seq 3`) and retains 1. It is the prototype from draft PR #3505. It is not a landed road.
- **Refinement:** the bus is not silent. `/varz` reports `in_msgs 835672` since the server started at 2026-12-17T21:52Z. That traffic lands in no stream except AGENT_INBOX. Which subjects carry it was **not measured**.
- No stream covers `chit.>`, `claw.>`, `branch.>`, `p7.>` or `a2ui.>`.

### 1a. Subscribers

**Re-confirmed.** Command: `curl -s "$(bash .claude/scripts/nats-endpoint.sh)/connz?subs=1&limit=1024"` returned 18 connections (first run inside the container, as above).

- Of all subscriptions, none starts with `claw.`, `chit.`, `branch.`, `p7.`, `botz.` or `a2ui`.
- Subjects with live core subscribers include `agentzero.task.result.v1`, `ingest.*`, `tokenism.*`, `content.published.v1`, `mesh.gpu.model.{loaded,unloaded}.v1`, `geometry.cgp.v1`, `persona.publish.request.v1`, `room.presence.v1`, `room.directory.v1`, `comfy.collab.*` and `helpdesk.*`. Consumers exist. The publishers are idle.
- Caveat: `connz` only lists core subscriptions. JetStream pull consumers (AGENTZERO ×2, GEOMETRY_CGP ×1, AGENT_INBOX ×2) do not appear there, which is why the `jsz` consumer column above is the second source.

---

## 2. Supabase `pmoves_core`: agent, event, memory and session tables are empty

**Changed.** The empty-table finding holds, but the survey did not say which database it measured. Two databases carry a `pmoves_core` schema, and they differ.

Command (read-only): `docker exec -e PGOPTIONS='-c default_transaction_read_only=on' pmoves-supabase-db-1 psql -U postgres -d <db> -c "select count(*) …"`

| Table | db `pmoves` (the one PostgREST serves) | db `postgres` |
|---|---|---|
| `pmoves_core.agent` | 0 | 0 |
| `pmoves_core.agent_threads` | 0 | 0 |
| `pmoves_core.event_log` | 0 | 0 |
| `pmoves_core.memory` | 0 | 0 |
| `pmoves_core.message` | 0 | 0 |
| `pmoves_core.session` | 0 | 0 |
| `pmoves_core.models` | **56** | 0 |
| `pmoves_core.model_deployments` | 0 | 0 |
| `pmoves_core.service_model_mappings` | **41** | 0 |
| `public.agent_memory` | not measured | 0 |

- The `pmoves` database is the live one. Model-registry reads `supabase-kong:8000/rest/v1/v_active_models` (from `docker logs pmoves-model-registry-1`), and `v_active_models` exists in `pmoves` (`information_schema.views`).
- The `pmoves_core` schema in the `postgres` database is a second copy in which every table measured above is empty. Anyone counting rows there gets "0 models", which is wrong for the live registry.

---

## 3. n8n, HiRAG, gpu-orchestrator, HF agents, model-registry deployments

| Item | Tag | Evidence |
|---|---|---|
| n8n has 0 workflows | re-confirmed | read-only psql in `pmoves-n8n-db`: `workflow_entity` 0, `execution_entity` 0, `credentials_entity` 0 |
| HiRAG has no container | re-confirmed | `docker ps -a` matches nothing for `hi-?rag`; `curl :8086/healthz` gives connection refused |
| gpu-orchestrator has no container | re-confirmed | `docker ps -a` matches nothing for `gpu\|orchestr`; `curl :8200/healthz` gives connection refused |
| HF agents have no container | re-confirmed | `docker ps -a` matches nothing for `hf-\|huggingface\|smolagent` |
| model-registry has 0 deployments | re-confirmed | `curl :8110/api/deployments` returns `{"items":[],"count":0}`; `pmoves.pmoves_core.model_deployments` = 0. The catalogue is not empty: `/api/models` count = 56 |

---

## 4. a2ui-nats-bridge: reports connected, but holds no `a2ui.>` subscription and the A2UI stream does not exist

**Changed. The finding is worse than the survey recorded.**

- `curl :9224/healthz` returns `status healthy`, `nats_connected True`, `active_websockets 0`.
- The bridge subscribes to `a2ui.>` only per WebSocket client (`pmoves/services/a2ui-nats-bridge/bridge.py:660`). With 0 clients, no subscription exists, which matches §1a.
- **New:** the bridge's own JetStream stream `A2UI` was never created. Startup calls `js.add_stream(name="A2UI", subjects=[A2UI_RENDER_SUBJECT, A2UI_REQUEST_SUBJECT, "a2ui.>"])` (`bridge.py:296-304`). The first two subjects fall inside `a2ui.>`, and NATS rejects overlapping subjects within one stream. `docker logs pmoves-a2ui-nats-bridge` shows `err_code=10052 … subject "a2ui.render.v1" overlaps with "a2ui.>"` on all 5 attempts on 2026-11-27, then `Failed to connect to NATS after max retries`. The 2026-12-11 entries show `Failed to publish A2UI event: nats: no response from stream`. `jsz` (§1) lists no `A2UI` stream.
- The health check reads only `bool(nc and nc.is_connected)` (`bridge.py:424`). The last retry leaves a connected client behind, so the check reports healthy even though setup failed.
- This blocks the approval-from-the-room path (operator direction, Cipher `OJEIML91a4XH`): the renderer side cannot receive `a2ui.*` events unless a WebSocket client is attached, and the bridge cannot publish into a stream that does not exist.
- Container log coverage after the 2026-12-17 restart was not measured beyond health-check lines.

---

## 5. botz-mcp-bridge calls the gateway's host port from inside the network

**Re-confirmed, with a precise citation.**

- `docker port pmoves-tensorzero-gateway-1` gives `3000/tcp -> <host>:3030`. The gateway listens on 3000 inside the network.
- `docker logs --tail 300 pmoves-botz-mcp-bridge`: 300 of 300 lines read `TensorZero health check failed: Cannot connect to host tensorzero-gateway:3030`. The container status is `(unhealthy)`.
- A probe from inside the bridge container: `http://tensorzero-gateway:3000/health` returns 200, while `:3030` gives a URLError.
- Config line: the container comes from `PMOVES-BoTZ/docker-compose.yml`, service `mcp-bridge` (compose labels). At gitlink pin `a8a0d11` the default is `TENSORZERO_URL: ${TENSORZERO_URL:-http://host.docker.internal:3030}` (`PMOVES-BoTZ/docker-compose.yml:74`). The running value `tensorzero-gateway:3030` therefore comes from an env override layer. Which file sets it was **not measured**, because reading it would require the env files this audit does not open.
- Tracked docs teach the wrong port: `docs/TIER_BASED_CREDENTIAL_ARCHITECTURE.md:209` and `:233` give `TENSORZERO_URL=http://tensorzero-gateway:3030`. The tier examples give 3000 (`pmoves/env.tier-agent.example:44`).
- `pmoves/services/botz-gateway/main.py:45` also defaults to `http://tensorzero:3030`. That is a different service, and its runtime effect was not measured.

---

## 6. `sign_trail.py`: the CHIT trail is local and overwritten

**Changed. The survey named the wrong publish subject and line ranges.**

- Publish subject: `_SIGN_PUBLISH_SUBJECT = "agent.graphiti.signed.v1"` (`pmoves/tools/sign_trail.py:69`), **not** `chit.signed.v1`. The comment at `:62-68` explains why the raw payload must stay off `chit.signed.v1`. The docstring at `:354` still says `chit.signed.v1`, which is a doc defect in the file.
- Gate: the publish is a no-op unless `CHIT_SIGN_PUBLISH == "1"` (`:366`) and `NATS_URL` is set (`:368-370`).
- Swallow: any failure is caught and printed as `[warn] … publish skipped` (`:401-403`). No stream captures `agent.graphiti.>` (§1), so even a successful publish is not retained on knuckles.
- Single-file overwrite: `_write_log` opens `_LOG_PATH` with `"w"` (`:346-350`), and `_LOG_PATH` is `pmoves/docs/logs/graphiti_signed_latest.json` (`:60`). The file is gitignored (`pmoves/.gitignore:37`). Every sign replaces the previous trail. In the main checkout the file was last written on Dec 11.
- Prior record: the reconciliation-wave trail was unsigned-local because `CHIT_PASSPHRASE` was unset (AGNOTE4482, B850-CLAUDE reconciliation wave entry).

---

## 7. Security: NATS userinfo on unauthenticated `/healthz`

No URL, password or credential is reproduced here. "userinfo present" means the URL string contains a `user:pass@` part. It was computed in-process and never printed.

| Service | Key | userinfo present (live) | Source fix | Running image |
|---|---|---|---|---|
| model-registry `:8110/healthz` | `services.nats` | **yes** | PR #3618 **merged** 2026-12-21T02:42Z as `1a7de84e4`; `redact_url(NATS_URL)` at `pmoves/services/model-registry/main.py:791`, plus the log lines `:96-97` and `:403` | image built 2026-07-03, so stale; the leak stays live until the container is rebuilt and recreated |
| Agent Zero `:8080/healthz` | `nats.url` | **yes** | `e7afe266e` (#3388, 2026-12-01) is on `origin/main` | container recreated 2026-12-20T16:01Z from an image built 2026-10-01, so the recreate reused a pre-fix image |

- **Changed:** the survey said #3618 was open or merging. It merged during this stock-take.
- `MODEL_REGISTRY_API_KEY` is read at `pmoves/services/model-registry/main.py:80` and never used: `grep -rn MODEL_REGISTRY_API_KEY pmoves/services/model-registry/` returns exactly 1 line. No auth check was found in main.py (MODEL_REGISTRY_API_KEY is read at :80 and never used); POST routes were not probed.
- Rotating the NATS password is an operator decision. Related open PRs: #3269 (dual-credential rotation bridge), #3299 (loopback bind default), #3244 (redact userinfo in Agent Zero; check whether `e7afe266e` superseded it).

---

## 8. Corrections and PR state

- **Correction (re-confirmed):** `pmoves/configs/node-vocabulary.yaml` exists. `pmoves/config/node-vocabulary.yaml` does not (`ls`).

PR state from `gh pr view N --json state,isDraft,title`:

| PR | State | Title (short) |
|---|---|---|
| #3505 | OPEN draft | agent inbox Known Road (JetStream) |
| #3535 | OPEN draft | agent inbox row in accounts/leaf spec |
| #3317 | OPEN draft | AGInT passport design |
| #3372 | OPEN draft | per-node @claude mention routing |
| #3573 | OPEN draft | register LEDGE (`b850-ledger`) identity |
| #3431 | OPEN draft | Invidious keys required |
| #3432 | **MERGED** 2026-11-23 | pydantic secret-shape rules (**changed:** the survey listed it as an open draft) |
| #3168 | OPEN draft | MCP hosting to node capacity |
| #3255 | OPEN draft | neo4j graph-linker deploy prep + CHIT provenance |
| #3241 | OPEN draft | JuiceFS Garage Phase A |
| #3299 | OPEN | NATS legacy bind loopback default |
| #3244 | OPEN | redact URL userinfo in Agent Zero |
| #3269 | OPEN | NATS dual-credential rotation bridge |
| #3346 | OPEN | 5090 JWT rotation runbook |
| #3345 | OPEN | TAC AGInTZ topology walk |
| #3230 | OPEN | read-only tailnet ACL gate |
| #3618 | **MERGED** 2026-12-21 | model-registry healthz redaction (§7) |

---

## 9. Persistence fabric: what was measured

The operator's rule is to check this whole fabric before saying anything is "not stored".

| Surface | Measured? | Result |
|---|---|---|
| NATS JetStream | yes | §1: 13 streams; AGENT_INBOX `last_seq 3`; all others 0 |
| Supabase | yes | §2: agent/event/memory/session 0 in both dbs; models 56 in `pmoves` |
| n8n | yes | §3: 0 workflows, 0 executions, 0 credentials |
| Neo4j | partly | `pmoves-neo4j` healthy, started 2026-12-17 (`docker logs`). Node and relationship counts **not measured**: no host port is published and no credentials were used |
| Cipher | partly | reachable through `pmoves-cipher-local` as `b850-claude`; search returned `302QN-62--sg`, `OJEIML91a4XH`, `xka8u3bJiUYl`. Store size **not measured** |
| HiRAG | yes | §3: no container |
| JuiceFS | partly | `juicefs-mount` up; one juicefs mount inside the container. Contents and usage **not measured** |
| Open Notebook | partly | `:5055/health` 200; SurrealDB container up. Notebook and source counts **not measured** |
| Agent trails | yes | §6: one overwritten gitignored file; publish disabled unless env-gated |
| Known Roads ACK emits | partly | `.claude/hooks/damage-control/known-roads.jsonl` is tracked, 287 lines at `1a7de84e4`. The main checkout holds uncommitted additions that were not counted |

---

## 10. Top 10 wiring gaps

| # | Gap | Evidence | Owner |
|---|---|---|---|
| 1 | CHIT trail unwired: local overwrite, env-gated publish to `agent.graphiti.signed.v1`, no stream to retain it, `CHIT_PASSPHRASE` unset on knuckles | §6 | B850-CLAUDE (code); operator (passphrase is voice-activated) |
| 2 | Agent inbox prototype (AGENT_INBOX, #3505/#3535) is live with 2 consumers but not a landed road: keep and land it, or stop it | §1 | operator |
| 3 | Two `/healthz` NATS userinfo leaks (fixed in source, live images stale), plus NATS password rotation and container recreation | §7 | operator |
| 4 | Publishers idle: 12 of 13 streams have never stored; no stream for `chit.>`, `claw.>`, `branch.>`, `p7.>`, `a2ui.>` | §1 | B850-CLAUDE |
| 5 | Supabase agent/event/memory/session tables empty; a duplicate empty `pmoves_core` in db `postgres` invites false zeros | §2 | B850-CLAUDE |
| 6 | a2ui bridge: the A2UI stream fails to create (overlapping subjects), health reports healthy anyway, no standing `a2ui.>` subscription. Blocks approval from the room | §4 | B850-CLAUDE |
| 7 | botz-mcp-bridge uses gateway host port 3030 inside the network (should be 3000); a tracked doc teaches 3030 | §5 | CRUSH-GLM52 (Knuckles) (BoTZ); operator (env override layer) |
| 8 | No dynamic model loading by node capability or affinity: 0 deployments, no gpu-orchestrator container, MESH_GPU stream never stored | §1, §3 | B850-CLAUDE + operator |
| 9 | n8n has no workflows | §3 | operator |
| 10 | Passport (#3317) and LEDGER lanes stalled; Firefly / PMOVES-Wealth not running on knuckles (`docker ps -a` matches nothing for `firefly\|wealth`) | §8 | B850-CLAUDE + operator |

---

## 11. Out of scope and not done

- No fixes. Each gap above needs its own lane and claim.
- No live mutation of any kind, so no sandbox was needed.
- Neo4j, JuiceFS, Open Notebook and Cipher content counts were not measured (§9).
- n8n workflow count not independently re-verified by the reviewer; Agent Zero image/recreate dates single-sourced.
