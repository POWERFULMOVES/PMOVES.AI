# PMOVES MCP launchers for MiniMax Code

MiniMax Code keeps its MCP server list in a local config file. PMOVES
credentials live in `pmoves/env.shared`, which the fleet deliberately keeps
out of every agent-readable config: the launcher sources it and starts the
client with the environment already populated.

A client started from a desktop GUI never gets that for free. These
launchers close the gap without moving a single secret into a config file.

## The rule

**The MCP entry stores a command, never a credential.**

Each registered entry looks like this:

```json
{
  "command": "uv",
  "args": ["run", "--quiet", ".../pmoves/scripts/mcp-minimax/launch.py",
           "sse", "http://localhost:8105/mcp/sse", "CIPHER_API_TOKEN"]
}
```

`CIPHER_API_TOKEN` is a *name*, not a value. `launch.py` reads the node
environment, resolves the name, and execs the real server with the value in
its process environment only.

## Files

| File | Purpose |
|------|---------|
| `launch.py` | The launcher. Loads the node env, expands `$VAR` in arguments, and execs the server. `stdio` and `sse` modes. |
| `install-profile.py` | Registers the PMOVES MCP servers in MiniMax Code, re-pointed at the current checkout. `--dry-run` prints instead of writing. |
| `with-pmoves-env.sh` | POSIX sibling of `launch.py` for shell callers. |
| `sse-with-token.sh` | POSIX sibling for the SSE bridge. |

`launch.py` is the one to use. It is cross-platform, needs no bash, and
reuses PMOVES' own env parser (`pmoves/tools/_secrets_common.py`) so the two
loaders cannot drift.

## Modes

### `stdio` — a stdio MCP server

```
launch.py stdio <command> [args...]
```

`$VAR` / `${VAR}` in the arguments are expanded *after* the environment is
loaded:

```
launch.py stdio npx -y @supabase/mcp-server-postgrest@0.1.1 \
    --apiUrl '$SUPABASE_REST_URL' \
    --apiKey '$SUPABASE_SERVICE_ROLE_KEY' \
    --schema public
```

### `sse` — an SSE MCP server bridged to stdio

```
launch.py sse <url> <token-var> [extra mcp-remote args...]
```

MiniMax Code can speak SSE natively, but an SSE entry carries its
Authorization header *in the config file* — exactly where a credential must
not live. `launch.py` instead hands the URL and the token to `mcp-remote`,
which presents the token as a header and serves stdio to the client.

The URL may contain the same `$VAR` references, which is how a token
mounted in the URL path is supplied.

## Environment loading order

Mirrors `pmoves/scripts/with-env.sh`:

```
env.shared.generated
env.shared
env.tier-data
env.tier-supabase
env.tier-api
env.tier-llm
env.tier-media
env.tier-agent
env.tier-worker
env.tier-ui
env.tier-supabase.urlencoded
.env.generated
.env.local
```

`env.shared` is per **node**, not per checkout, so it is read from the main
checkout (the git common dir) when the current tree does not carry one. The
server itself runs against the **current** tree, so a worktree's
`pmoves-nats-mcp/` is the code that gets exercised.

## Registered on Z890

| Server | Mode | Tools | Notes |
|--------|------|-------|-------|
| `pmoves-cipher-local` | sse | 10 | Local node entry. The fleet entry (`TS_Z890:8105`) is refused because this node publishes 8105 on 127.0.0.1 only. |
| `pmoves-nats-fleet` | stdio | 2 | `nats_publish`, `nats_subscribe`. |
| `pmoves-supabase` | stdio | 2 | `postgrestRequest`, `sqlToRest`. |
| `hostinger-mcp` | stdio | 320 | Pinned to commit `094e38c`. |

### Deliberately not registered

- **agent-zero** — the A0 MCP protocol server is **disabled** on this node, so
  the entry would fail on every session. The URL shape is correct: upstream A0
  mounts the MCP proxy at `/mcp` on the same port as the Web UI and documents
  `/mcp/t-<token>/sse`. The running container is just stale — created before
  `A0_SET_mcp_server_enabled=true` and before `AGENT_ZERO_MCP_TOKEN` existed,
  so A0 refuses with `403 "MCP server is disabled in settings"` and
  auto-generates a token no host client knows. Recreating the container
  through the canonical road (`make -C pmoves up-a0-archon-scoped
  SERVICES=agent-zero`) fixes both; no compose change is needed.
- **huggingface** — `@llmindset/hf-mcp-server@0.3.30` fails to start on
  Node 20 (ESM export mismatch with `@llmindset/hf-mcp`); the official
  `@modelcontextprotocol/server-huggingface` is not on npm.
- **pmoves-hirag-mcp** — its git submodule was uninitialized on this
  checkout. After `git submodule update --init pmoves-hirag-mcp` it still
  does not start: `hirag_mcp/server.py` raises
  `AttributeError: 'Server' object has no attribute 'list_tools'`, an
  upstream mismatch against the installed `mcp` SDK. That is a defect in
  the submodule, not in this configuration.

## Re-pointing after a checkout change

The registered entries embed an absolute path to this checkout. When the
checkout moves (merged worktree, re-clone, different node):

```
python pmoves/scripts/mcp-minimax/install-profile.py
```

It rewrites the PMOVES entries in MiniMax Code's `~/.minimax/mcp.json` and leaves
every other server untouched. The previous file is kept as `mcp.json.bak`.

> MiniMax Code keeps **two** files under the runtime data dir. `~/.minimax/mcp.json`
> is the **user roster** — the one to write. `~/.minimax/mcp/mcp.json` holds the
> runtime's **built-in** servers (`matrix`, `playwright`, `cu`, `trash`) and is
> owned by the runtime. Writing the roster there would clobber them.

## Known-good caveat

Cipher's bearer is present in the child process environment and in
`mcp-remote`'s argv. That is the same exposure the fleet already accepts
for Agent Zero's URL-mounted token. It is narrower than writing the value
into a config file, but it is not zero.
