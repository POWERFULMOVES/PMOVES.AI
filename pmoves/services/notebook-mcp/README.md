# notebook-mcp

The **"build once, mount twice"** wrapper for PMOVES Open Notebook — an MCP server
exposing Open Notebook's REST API as MCP tools so **any agent** can use notebook,
not just Agent Zero.

## Why

Open Notebook was reachable only through the `pmoves_notes` **Agent Zero plugin**
(native Python tools). This server exposes the *same* operations over the MCP
protocol, so every MCP-consuming agent mounts one wrapper:

- **Agent Zero** — point its runtime MCP client (`:8081`) at this server, OR keep the
  native `pmoves_notes` plugin (both call the same Open Notebook API).
- **deepseek-harness** — one `cordis.yml` row via `@deepseek-ai/dsh-mcp-client`
  (`transport: streamable-http`, `url: http://notebook-mcp:8092/mcp`). Tools surface
  as `mcp__notebook__save_note` / `mcp__notebook__search_notes`.
- Any other MCP client (Claude Code, Codex, …).

## Tools

| tool | Open Notebook call | args |
|---|---|---|
| `save_note` | `POST /api/notes` (tags folded into body) | `content` (req), `title`, `tags[]` |
| `search_notes` | `POST /api/search` (notes, text) | `query` (req), `limit` (1-50) |

Both mirror the proven `pmoves_notes` plugin calls and publish best-effort NATS
events (`agent.notes.saved.v1` / `agent.notes.searched.v1`).

## Config (env)

| var | default | note |
|---|---|---|
| `OPEN_NOTEBOOK_API_URL` | `http://open-notebook:5055` | internal alias |
| `OPEN_NOTEBOOK_API_TOKEN` | _(empty)_ | Bearer; warns on plain-http |
| `MCP_HOST` / `MCP_PORT` | `0.0.0.0` / `8092` (container) | Host-published on loopback `${NOTEBOOK_MCP_BIND:-127.0.0.1}:${NOTEBOOK_MCP_PORT:-8207}` -> `/mcp` (**do not** publish host `:8092` — collides with PDF Ingest `:8092`) |
| `MCP_TRANSPORT` | `streamable-http` | `sse` \| `stdio` also supported |
| `NATS_URL` | `${NATS_URL}` (required in compose) | best-effort events (`agent.notes.saved.v1` / `.searched.v1`) |

## Multi-tenancy & auth

This server is a **thin, stateless REST→MCP bridge**: if a caller supplies an
`Authorization: Bearer ...` header, `server.py` forwards it verbatim; otherwise it
falls back to `OPEN_NOTEBOOK_API_TOKEN`. Keep `OPEN_NOTEBOOK_API_TOKEN` aligned
with `OPEN_NOTEBOOK_PASSWORD` via `make -C pmoves secrets-funnel` (mismatch causes
`HTTP 401 Invalid password` — see `pmoves/docs/services/open-notebook/README.md`).
Bring up / recreate cleanly via `make -C pmoves recreate-svc SVC=notebook-mcp`.

> Open Notebook `surreal_data` dual-writer hazard: this server and the standalone
> Open Notebook UI both write one SurrealDB. Prefer a single writer per data path.
