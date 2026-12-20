# MiniMax Harness Integration Review

**Status:** living doc (seeded 2026-10-30, Z890-CODE) · **Scope:** MiniMax Code as a
PMOVES harness — parity with Claude Code, no gaps · **Canonical surfaces:**
[`TAC_HARNESS_OVERLAY_MAP.md`](./TAC_HARNESS_OVERLAY_MAP.md) ·
[`agent_registry.yaml`](../../config/agent_registry.yaml) ·
[`mcp_inventory.json`](../../config/mcp_inventory.json) ·
[`mcp_config_generator.py`](../../tools/mcp_config_generator.py) ·
[`launch.py`](../../scripts/mcp-minimax/launch.py)

**Measured on:** `PMOVES-Z890` (Windows, `pmoves-z890.tailcad9b4.ts.net`), 2026-10-30.
**Node context:** Z890 is the infra coordinator. 5090 is the primary workhorse,
SPARK is pending, Knuckles is coming online, and 3 Jetsons serve inference.

---

## Verdict

MiniMax Code is now a **first-class PMOVES harness**, not an unmanaged side-channel.
It is the only pinned harness with a **zero skills seam** — it reads `.claude/skills/`
natively, so the canonical 36-skill set needs no projection.

Three gaps are **PMOVES-side defects, not MiniMax configuration issues**, and are
listed in §4 with the exact evidence. They are the only things standing between
"harness parity achieved" and "harness parity achieved everywhere".

---

## 1. What the plan docs said, and what is actually true now

The user is right that the plan docs are stale. Measured drift:

| Doc | Claim | Reality (2026-10-30) | Action |
|---|---|---|---|
| [`mavis-harness-v0_LEARNINGS.md`](../../tools/LEARNINGS/mavis-harness-v0_LEARNINGS.md) (2026-08-08, PR `TBD`) | "Real pmoves-nats-mcp integration — v0 uses `MockPublisher`; a real `NatsPublisher` … lands in a follow-up" | The NATS MCP server **is live** and registered for MiniMax. 2 tools (`nats_publish`, `nats_subscribe`), handshake clean. | Superseded. Close the PR reference and point here. |
| Same | "PR: https://github.com/POWERFULMOVES/PMOVES.AI/pull/TBD" | Still `TBD`. | Fill in the real PR. |
| [`TAC_HARNESS_OVERLAY_MAP.md`](./TAC_HARNESS_OVERLAY_MAP.md) | Harness table had 7 rows; MiniMax absent | MiniMax row added this cycle, with the credential-in-config teachable moment on record. | Done. |
| Same, "Skills seam" table | 6 harnesses, **216 missing placements** | Unchanged at 216 — MiniMax adds **0** (36 present, 0 missing). | The gap did not grow. |
| `agent_registry.yaml` → `mavis` row | "Sessions to date ran on 4090; SPARK affinity added 2026-08-22" | This session ran on **Z890**. The row's node-affinity comment predates the Z890 move. | Stale comment; the `minimax_code` harness row now carries no node affinity on purpose. |
| `.claude/mcp.json` → `agent-zero` | `http://${TS_Z890}:8081/mcp/t-${AGENT_ZERO_MCP_TOKEN}/sse` | **403** — and the *shape is right*: `/mcp/t-<token>/sse` is the shape upstream documents and mounts. The failure is the **stale container**: `A0_SET_mcp_server_enabled` is absent, so A0 refuses with 403, and its token is auto-generated because `AGENT_ZERO_MCP_TOKEN` never reached it. | §4 Gap 1. |
| `.claude/commands/agents/status.md` → Agent Zero MCP URL | `http://localhost:8081/t-$AGENT_ZERO_MCP_TOKEN/sse` | **404** — missing the `/mcp` mount prefix, so it never routes. The routed shape is `/mcp/t-<token>/sse`. Two PMOVES docs disagree on the A0 MCP path; the official A0 docs side with the inventory. | §4 Gap 1. |
| [`LIVING_DOCS_INDEX.md`](../../../LIVING_DOCS_INDEX.md) → Active fleet state | "Knuckles — node coming online", "Spark — pending" | Still accurate for the fleet block; the MiniMax surface was **not** discoverable from this index at all. | Fixed this cycle (§5). |
| `agent_signatures.yaml` → `minimax` | "MiniMax M3 — native model backend for PMOVES.KiloCode operations" | True, but MiniMax Code **as a harness** had no identity. | New `minimax-code` signature + signing card (§3.3). |

---

## 2. Confirmed implementation — measured, not asserted

### 2.1 MCP roster

MiniMax Code had **0** MCP servers before this cycle. It now has **4 verified live**
plus a generated roster of **14** from the canonical inventory.

| Server | Transport | Tools | Verified |
|---|---|---|---|
| `pmoves-cipher-local` | stdio → SSE bridge | 10 | `initialize` + `tools/list` clean, server `pmoves-cipher` |
| `pmoves-nats-fleet` | stdio | 2 | clean, server `pmoves-nats` |
| `pmoves-supabase` | stdio | 2 | clean, server `supabase/postgrest` |
| `hostinger-mcp` | stdio | 320 | clean, server `hostinger-api-mcp` |

### 2.2 The credential seam — the thing that matters

MiniMax's native MCP entry shape stores its `Authorization` header **in the config
file**. The fleet keeps credentials out of every agent-readable config. Emitting the
Claude roster verbatim would have produced **two different exposure stories for one
credential** — the paper-over the TAC map forbids.

So the MiniMax renderer does not reuse `render_claude_kimi`. It emits:

```json
{
  "command": "uv",
  "args": ["run", "--quiet", ".../launch.py", "bridge", "sse-only",
            "http://localhost:8105/mcp/sse", "CIPHER_API_TOKEN",
            "Authorization", "Bearer "]
}
```

The config carries a **variable name**. The credential exists only in the child
process environment, resolved by `launch.py` from the node env the same way the fleet
launcher does it.

Three auth shapes are derived from the inventory, not assumed:

| Server | Shape | Renderer output |
|---|---|---|
| `pmoves-cipher` | `Authorization: Bearer ${CIPHER_API_TOKEN}` | header + `Bearer ` prefix |
| `flute-voice` | `X-API-Key: ${FLUTE_API_KEY}` | header, **no** prefix |
| `agent-zero` | token in the **URL path** | URL template left literal, no header (`-`) |

### 2.3 Hooks

PMOVES' 20 governance hooks in `.claude/settings.json` were **inactive** in MiniMax
Code — MiniMax runs hooks only from a plugin or a `hooks.json`. They are now wired
through `<project root>/.minimax/hooks.json`: **13 handlers** across `PreToolUse`,
`PostToolUse`, `UserPromptSubmit`, `SessionStart`, `Stop`.

A thin adapter reuses PMOVES' existing gate scripts **verbatim**. Only three
differences needed translating: tool-name casing (`bash` → `Bash`), the write
target field (`path` → `file_path`), and the project-dir variable
(`MINIMAX_PROJECT_DIR` → `CLAUDE_PROJECT_DIR`). The stdin shape and the PreToolUse
JSON output shape were already identical.

Verified relay:

| Input | Result |
|---|---|
| `git status` | allow, exit 0 |
| `git reset --hard HEAD` | **exit 2**, `SECURITY: Blocked: git reset --hard (use --soft or stash)` |
| `sudo rm -rf /var/lib/x` | **exit 2**, Known-Road removal guidance |
| `rm -rf .` | **exit 2**, same |
| `docker compose up -d` | exit 0 + `permissionDecision: "ask"`, pipeline-bypass message |

### 2.4 Skills — the parity headline

`make -C pmoves skills-parity` after adding MiniMax to `PINNED_DIRS`:

```
  claude-code    .claude/skills     present  36 missing   0 harness-only   0
  minimax-code   .claude/skills     present  36 missing   0 harness-only   0
  ...
PARITY GAP: 216 missing placements across 6 harnesses
```

MiniMax Code reads `.claude/skills/` **natively**. It contributes **0** to the
216-placement gap. It also adds `.minimax/skills/` (5 MiniMax-native content skills:
`minimax-docx`, `minimax-pdf`, `minimax-pptx`, `minimax-xlsx`, `pocket-init`) and
`~/.minimax/skills` (23 global) on top of the canonical set.

**Answering the "all skills converted to PMOVES-skills" ask:** the canonical tree
stays `.claude/skills/`, and the PMOVES-skills projector (`skills_parity.py`) is the
sanctioned way to reach the six harnesses that need a projection. MiniMax needs
**no conversion** — it is the reference implementation of "one tree, many harnesses".

### 2.5 Agents

Five PMOVES personas were ported to MiniMax Code agents. Each points at its
canonical `.claude/agents/<name>.md` as source of truth rather than forking ~30 KB of
spec into runtime config that would then drift.

`chit-compliance-reviewer` · `claim-collision-agent` · `fleet-node-deployer` ·
`node-steward` · `pr-trimmer`

---

## 3. Registry, identity, themes

### 3.1 Harness row

`pmoves/config/agent_registry.yaml` gains `minimax_code` (`kind: harness`), with the
four-layer overlay seam and a `overlay:` block (`acp`, `settings`, `instructions`,
`skills_dir`, `launcher`). Placed in the `implementation` team in
`agent-teams.yaml`. `validate_agent_registry.py` → **OK, no new drift**.

### 3.2 Generator

`pmoves/tools/mcp_config_generator.py` gains a **`minimax`** renderer, so the MiniMax
roster is generated from `mcp_inventory.json` like every other client instead of being
node-local. Default output: `~/.minimax/mcp.json` — the runtime's **user roster** file.

> MiniMax Code keeps two files under the runtime data dir. `~/.minimax/mcp.json` is
> the user roster (write here). `~/.minimax/mcp/mcp.json` holds the runtime's
> **built-in** servers — `matrix`, `playwright`, `cu`, `trash` — and is owned by the
> runtime. Writing the roster there would clobber them; this cycle measured that
> mistake before it shipped.

### 3.3 Identity — cards and signatures

- New signature `minimax-code` in `pmoves/config/agent_signatures.yaml`
  (glyph ⬢, colour `#9333EA`, voice `dimensional`).
- New signing card `00000000-0000-4000-8000-000000000056` in
  `pmoves/config/signing_identity_cards.yaml`, `h.agent_id: minimax-code`.

**The `minimax` signature is deliberately NOT reused.** It is the *model backend*
identity (MiniMax M3 and the Mavis orchestrator claw). Doctrine in the overlay map is
that a signature names a **harness**, not model lineage — the same split that keeps
`claude-code` apart from `claude-opus` and `codex` apart from the Codex model.

The card's `ml` half is null, like 31 of 31 existing cards. The audit reports it as
`h-only / pending-ml`. That is the fleet-wide state, not a MiniMax-specific gap.

### 3.4 Themes

`pmoves/configs/agent-themes.yaml` packs exist for card art but the new
`minimax-code` identity is **not yet in a theme pack**. The `minimax` signature
carries a `transformers-meets-bumblebee` description and the `minimax-ghost` /
`minimax-edition` alters. Wiring `minimax-code` into a theme pack is open work
(§4, Enhancement 6).

---

## 4. Open gaps — PMOVES-side defects, with evidence

These are **not** MiniMax configuration problems. They are the real blockers.

### Gap 1 — Agent Zero's MCP protocol server is disabled on Z890 (stale container)

> **Corrected 2026-11-19.** The first version of this gap blamed an unpublished
> port and recommended "correcting the inventory entry". Both were wrong. The
> inventory shape was right all along; the container was stale. Re-measured below.

- The A0 MCP server **shares the UI's port**. Container `pmoves-agent-zero-1`
  publishes `127.0.0.1:8081->80`; inside, `helpers/ui_server.py` mounts the MCP
  proxy as `Mount("/mcp", app=mcp_app)` beside `Mount("/a2a", …)` and
  `Mount("/", wsgi_app)`. Upstream agent0ai **v2.13, v2.15 and v2.16** all mount
  it the same way, and the official docs say so: *"The server runs on the same
  URL and port as the Web UI"*, with the example
  `YOUR_AGENT_ZERO_URL/mcp/t-YOUR_API_TOKEN/sse`.
- Host probes with the container's live token: `/mcp/t-<token>/sse` → **403**
  (routed, then rejected); `/t-<token>/sse` → **404** (never routed). The
  `/mcp` mount prefix is therefore **required**, and
  `pmoves/config/mcp_inventory.json`, `.claude/mcp.json`, `kilo.json` and
  `crush_configurator.py` are all **correct**. `/t-{token}/sse` is the inner
  FastMCP path, before the mount.
- The **403 is the middleware, not the routing.** `A0_SET_mcp_server_enabled`
  is **absent** from the container, so A0's `mcp_server_enabled` defaults to
  `False` and `mcp_middleware` raises *"MCP server is disabled in settings."*
- The **token is auto-generated**: `A0_SET_mcp_server_token` is present but
  **empty**, so `normalize_settings()` seeds `mcp_server_token` with
  `create_auth_token()` — a deterministic 16-char hash. The host's 43-char
  `AGENT_ZERO_MCP_TOKEN` never reaches the container because (a) the container
  was created 2026-07-31, before that token existed in `env.shared` /
  `env.tier-agent`, and (b) compose interpolation (`${AGENT_ZERO_MCP_TOKEN:-…}`)
  reads only the shell / `--env-file`, never the service's own `env_file:`.

**Not registered for MiniMax** — an entry that fails every session is worse than
no entry. **Fix:** no compose change is needed — HEAD already carries
`A0_SET_mcp_server_enabled=true` (`docker-compose.yml:3691`) and
`A0_SET_mcp_server_token=${AGENT_ZERO_MCP_TOKEN:-${MCP_SERVER_TOKEN:-}}`
(`:3702`), and the canonical road (`make -C pmoves up-a0-archon-scoped
SERVICES=agent-zero`) passes `--env-file env.shared --env-file env.tier-agent …`
so interpolation resolves. **Recreating the container** is the fix; the
operator owns that action.

### Gap 2 — `pmoves-hirag-mcp` crashes on the installed `mcp` SDK

The submodule was uninitialized; after `git submodule update --init pmoves-hirag-mcp`
it still fails: `AttributeError: 'Server' object has no attribute 'list_tools'` in
`hirag_mcp/server.py`. An upstream SDK mismatch **inside the submodule** — a
version pin there, not a config change here.

### Gap 3 — the Hugging Face MCP package does not start on Node 20

`@llmindset/hf-mcp-server@0.3.30` → `SyntaxError: The requested module
'@llmindset/hf-mcp' does not provide an export named 'DATASET_SEARCH_TOOL_ID'`.
The official `@modelcontextprotocol/server-huggingface` is **not on npm** (404).
Not PMOVES-critical; needs either a working package or a drop.

### Gap 4 — the Docker MCP server cannot bind the host socket on Windows

`docker context ls` → `desktop-linux` over `npipe:////./pipe/dockerDesktopLinuxEngine`.
The inventory's `mcp/docker` entry bind-mounts `/var/run/docker.sock`, which does not
exist in that context. Needs a Windows-specific mount path.

---

## 5. Enhancements, in priority order

1. **Provision A0's MCP server** (Gap 1) — unlocks the `agent-zero` MCP entry and
   the orchestrator seam. Highest value: it is the one core PMOVES service that
   MiniMax still cannot reach.
2. **Land the `minimax` renderer on `origin/main`** — this cycle's roster is
   node-local. The renderer exists so the fleet inherits it; landing it is what
   makes the roster regenerable everywhere.
3. **Add a `mcp-config-bootstrap` Make target for `minimax`** so the roster is
   regenerated on every node's bootstrap, not hand-installed.
4. **Pin or upgrade the `mcp` SDK in `pmoves-hirag-mcp`** (Gap 2).
5. **Bridge MiniMax to ACP** — a registry PR, matching the `claude-acp` /
   `codex-acp` pattern. Unlocks Agent Zero's `a0_acp`-style routing.
6. **Wire `minimax-code` into an agent theme pack** (§3.4) so the new signature has
   card art like the other harnesses.
7. **Publish the `ml` half of the signing card** — `ml.*` is null on 31 of 31 cards.
   The trail is attributable but not externally verifiable until the halves land.
8. **Clone the `claude-plugins-official` marketplace** — 40 plugins are now checked
   out at `~/.minimax/plugins/marketplaces/claude-plugins-official`. The 19 plugins
   enabled in `.claude/settings.json` still need a MiniMax-compatible manifest
   (`.minimax-plugin/plugin.json` vs `.claude-plugin/plugin.json`); the OFFICIAL
   marketplace MiniMax ships already provides chrome-devtools, codex, dsh,
   email-workbench, minimax-bot and the skill-bearing set.
9. **Fleet rollout** — run the launcher on 5090, SPARK, Knuckles and the 3 Jetsons.
   Every node inherits the roster from `mcp_inventory.json` once the renderer lands.
10. **CHIT signing** — sign the trail (`make -C pmoves sign-trail`). The session ran
    unsigned-local per the standing operator convention; the harness card makes a
    signed trail attributable to `minimax-code` instead of `bootstrap`.
11. **ERP tooling** — not located in this cycle. Flagged as an open question rather
    than a claim; the review could not find an ERP surface in the registry, the
    inventory, or the TAC trees.

---

## 6. MiniMax inside the Agent Zero harness — parity review

**Question asked:** the A0 plugin catalog carries `codex_provider`, `kimi_code`,
`kilo_code_gateway`, `a0_opencode_go`, `xiaomi_provider`, `custom_providers`.
Is `minimax_code` the missing peer?

**Answer: the peer exists upstream, but copying it would be the wrong move for
PMOVES.** Read the peers' actual contract first — each is a five-line catalog
entry pointing at a community repo (`index.yaml` + a thumbnail; the plugin code
lives outside the PMOVES tree):

| Plugin | LiteLLM provider | API base | Model |
|---|---|---|---|
| `kimi_code` | `openai` | `https://api.kimi.com/coding/v1` | `kimi-for-coding` |
| `kilo_code_gateway` | `openai` | `https://api.kilo.ai/api/gateway` | `anthropic/claude-sonnet-4.5` |
| `codex_provider` | `openai` | local proxy (OAuth device flow) | — |

So the peer pattern is **"point A0's LLM slot straight at a vendor
OpenAI-compatible endpoint"** — a bypass of PMOVES' own routing layer.

**What PMOVES' A0 actually does.** Measured live on Z890, 2026-11-19:

- The instance's `/a0/usr/plugins` holds **no provider plugins at all** — only
  `_oauth`, `_office`, `_whisper_stt`.
- `docker-compose.yml:3683-3687` records that the `A0_SET_{chat,util,embed,browser}_model_*`
  env lane was **removed**: model routing now lives in a **generated** file,
  `data/agent-zero/usr/plugins/_model_config/presets.yaml`, produced by
  `make -C pmoves a0-model-sync`.
- The generator is `pmoves/tools/models/models_sync.py`. It reads the **Supabase
  model registry** (`pmoves_core.v_service_models` / `v_active_models`) and maps
  registry `provider_name` → A0 provider id through **`PROVIDER_ID_ALIASES`**
  (`models_sync.py:384`).
- **That alias map has no `minimax` entry.** Current entries: `tensorzero`,
  `zai`, `zai coding plan`, `ollama`, `nvidia nim`, `openai`.

**So the parity gap is one registry row plus one alias line** — not a plugin
codebase. `MINIMAX_API_KEY` and `MINIMAX_TOKEN_PLAN_API_KEY` are already
provisioned in `env.shared` and `env.tier-llm`, and
`pmoves/configs/agent-profiles/minimax_edition.yaml` already declares
`provider: minimax`, `model: MiniMax-M3`, `endpoint: https://api.minimax.io/v1`
(model ids are case-sensitive; `chatcompletion_v2` and the `api.minimax.chat`
host are retired).

**The route A0 should take.** PMOVES' TensorZero gateway is the fleet's
OpenAI-compatible front door and its routing/telemetry seam. A `minimax_code`
plugin pointing at `https://api.minimax.io/v1` would bypass that seam and create
a second exposure story for one key — the same class of problem the MiniMax
MCP renderer solves for credentials (§2.2). The in-fleet equivalent is a
**preset**, not a plugin:

1. Add a `minimax` provider row to the model registry with `provider_name: minimax`.
2. Add `"minimax": "minimax"` to `PROVIDER_ID_ALIASES` in `models_sync.py`.
3. `make -C pmoves a0-model-sync` emits the preset; A0 picks it up on reload.

**Two caveats carried by 5090-CLAUDE's lane (PR #3480), not to be duplicated:**
`a0-model-sync-check` currently reports DRIFT (registry fallback emits 1
preset, the committed file has 3, the working copy 2, the DARKXSIDE instance 6)
and the exit-code contract disagrees with the implementation (prints DRIFT and
exits 1; the contract says the template-fallback case should exit 2). Land the
registry row *after* that drift is closed, or the preset will be overwritten by
the fallback.

**Also note (open, not a claim):** the official A0 docs describe a
`custom_providers` plugin that adds an OpenAI-compatible provider **from the
UI**, with the key stored in A0's dotenv as `API_KEY_<PROVIDER_ID_UPPER>` and
never in YAML. `custom_providers` is already vendored in `PMOVES-a0-plugins`.
It is the escape hatch when a node genuinely needs a vendor-direct lane — but
it is a per-node operator action, not the fleet seam.

---

## 9. Appendix — fleet state, duplicate check, and a blocked PR

Measured on **Z890** (`PMOVES-Z890`, Windows, Docker Desktop `desktop-linux`
over `npipe`), 2026-11-18/19.

### The A0 container is stale relative to `origin/main`

Container `pmoves-agent-zero-1` was created **2026-07-31** and is 3 weeks old.
Three independent proofs it predates `origin/main`:

| Signal | Running container | `origin/main` |
|---|---|---|
| `A0_SET_mcp_server_enabled` | **absent** | `docker-compose.yml:3691` = `true` |
| MCP server roster (`A0_SET_mcp_servers`) | 3 servers: `docker`, `pmoves-supabase`, `cipher` **without** an `Authorization` header | 5 servers, `cipher` carrying `Authorization: Bearer ${CIPHER_API_TOKEN}`, plus `notebook` and `wealth` |
| Model routing | `A0_SET_chat_model_provider=openai`, `A0_SET_chat_model=tensorzero::model_name::chat_default` (the removed env lane) | generated presets file `data/agent-zero/usr/plugins/_model_config/presets.yaml` |
| `AGENT_ZERO_MCP_TOKEN` | **absent** from the container env | present in `env.shared:591` and `env.tier-agent:34` |

The token never reached the container for two compounding reasons: it did not
exist when the container was created, and compose **interpolation** reads only
the shell / `--env-file`, never the service's own `env_file:`. The container's
other `env_file:` values (`CIPHER_API_TOKEN`, `NATS_URL`,
`SUPABASE_SERVICE_ROLE_KEY`, `HOSTINGER_API_KEY`) *are* present — so `env_file`
itself works; only the interpolated `A0_SET_*` lane is empty.

**Consequence:** every A0 measurement in this doc describes the **stale**
container, not `origin/main`. Recreating it through the canonical road
(`make -C pmoves up-a0-archon-scoped SERVICES=agent-zero`, whose `DC` passes
`--env-file env.shared --env-file env.tier-agent …`) is what makes the MCP
surface live. **No compose change is needed** — HEAD already carries both
required lines.

### Duplicate check — what is already in flight

| Item | Owner / state | Overlap with this lane |
|---|---|---|
| PR **#3480** `fix/a0-config-reaches-instances-2026-11-18` | **5090-CLAUDE**, opened 2026-11-18 18:22Z | Edits `pmoves/docs/operations/AGENT_ZERO_API.md`, `pmoves/services/agent-zero/README.md`, the register, and adds a handoff doc. Scope is **Launcher instances vs the compose service**, fork provenance, and model-preset drift — **not** the MCP route, the MCP token, or the MiniMax harness. Its `AGENT_ZERO_API.md` still says `/t-{token}/sse`, so that one path line is **left to its author**; this lane corrected the other five. |
| PR **#3479** `chore/agent-zero-upstream-v2.16` | bot | **Appears blocked.** It sets `AGENT_ZERO_UPSTREAM_VERSION=v2.16` and `AGENT_ZERO_REF=v2.16`, but `POWERFULMOVES/PMOVES-Agent-Zero` has **zero tags** and **no `v2.16` branch** (its branches are `PMOVES.AI-Edition-v2.13`, `chore/agent-zero-upstream-v2.14`, `main`). `git clone --depth=1 --branch v2.16` would fail, so the image build fails. It also only touches `Dockerfile.multiarch`; the compose service builds from `services/agent-zero/Dockerfile`, which pins `PMOVES.AI-Edition-v2.13`. |
| PR **#3339** `fix/cipher-mcp-streamable-roster` | POWERFULMOVES | Touches `pmoves/config/mcp_inventory.json`, but the `agent_zero_local_url` / `agent_zero_fleet_url` lines appear as **unchanged context** — no conflict with this lane. |
| PR **#3404**, **#3302** | POWERFULMOVES | #3404 only *removes* `AGENT_ZERO_MCP_TOKEN` from a test env. #3302's doc table says `A0_SET_mcp_server_token` is "Auto-generated" — the claim this lane corrects. |
| Z890 canonical checkout | uncommitted | Submodule gitlink drift only (`PMOVES-Agent-Zero` `3290759a→8b3b05d1`, `PMOVES-a0-plugins` `03ad00d92→738413b3`) plus `pmoves/chit/secrets_manifest.yaml` and `known-roads.jsonl`. **No MCP path, token, or MiniMax edits — no duplication.** The `PMOVES-Agent-Zero` gitlink points at a **local, unpushed** commit. |

**No open PR carries z890-claude's A0 lane** — the live A0 claim in the register
is filed by `5090-CLAUDE` (2026-11-18T18:07:16Z). Confirm with the operator
that z890-claude is not about to open a second A0 lane.

### Upstream A0 versions were checked, not assumed

`helpers/ui_server.py` was read from upstream `agent0ai/agent-zero` at
**v2.13, v2.15 and v2.16** — all three mount `Mount("/mcp", app=mcp_app)`.
The official docs (`docs/connectivity.md`) state *"The server runs on the same
URL and port as the Web UI"* and give
`YOUR_AGENT_ZERO_URL/mcp/t-YOUR_API_TOKEN/sse` (HTTP variant:
`/mcp/t-YOUR_API_TOKEN/http/`). Project-scoped connections use
`/mcp/t-<token>/p-<project>/sse`. **The upstream docs side with PMOVES'
inventory.** The route did not change between versions; the earlier reading of
this doc's Gap 1 was wrong and is corrected above.

---

## 7. Reviewer checklist

Per the TAC map, a PR touching this harness must:

1. Map the native surface (read MiniMax's own docs; do not guess from another
   client's config).
2. Keep the overlay seam to the **four** allowed layers: identity, env, MCP roster,
   fleet routing. A fifth layer is a doctrine change — bring it to the operator.
3. Cite the `minimax_code` row in `agent_registry.yaml` and tick the overlay
   checkbox in the PR body.
4. Not resolve a credential into a config file. If a credential must reach a
   server, route it through `launch.py` and pass the variable NAME.
5. Run `make -C pmoves skills-parity` — MiniMax must stay at 36/0.

---

## 8. Verify this doc

```bash
# harness roster + teams coupling
python pmoves/scripts/validate_agent_registry.py

# skills parity -- minimax-code must read 36 present / 0 missing
python pmoves/tools/skills_parity.py

# render the MiniMax roster without touching the live config
python pmoves/tools/mcp_config_generator.py --client minimax --endpoint local \
  --output /tmp/minimax-mcp.json

# re-point the live roster at this checkout
python pmoves/scripts/mcp-minimax/install-profile.py

# living-doc freshness gate
make -C pmoves docs-reconcile-check
```

### What was run, and what the numbers mean

| Check | Result |
|---|---|
| `validate_agent_registry.py` | **OK** — 117 registry / 117 team agents, no new drift (3 pre-existing room WARNs) |
| `skills_parity.py` | `minimax-code .claude/skills present 36 missing 0 harness-only 0`; the 216-placement gap is unchanged |
| `mcp_config_generator.py --client minimax` | Renders 14 servers; **no resolved credential value**; the only unresolved placeholder is `${AGENT_ZERO_MCP_TOKEN}`, which the launcher resolves at launch |
| `docker-compose*.yml` | Both parse after the comment edits |
| `docs_reconcile.py --check` | **26 findings on clean `origin/main`, 26 on this branch** — identical; this doc is not flagged |
| Targeted test subset (7 files) | **16 failed / 141 passed**, identical to the branch base with this cycle's edits stashed |

**On the test numbers.** Three failure classes are **pre-existing** and not caused
by this work: the 3 `test_mcp_roster_normalize.py` failures are Windows-only
(`os.getuid()` does not exist; `0o600` ownership assertions), and the 13
`test_compose_structure.py` failures are present on this branch's base commit
too — the branch is behind `origin/main`, and those tests encode main's compose
expectations. Both were confirmed by stashing this cycle's edits and re-running.

**One regression was introduced and fixed.** Adding `"minimax-code"` to
`PINNED_DIRS` made the overlaid-harness roster eight, which broke
`test_skills_parity.py::test_the_seven_overlaid_harnesses_each_have_a_skills_dir`
— that test pins the exact set. The test is the spec, so it was updated with the
roster: renamed to `…eight_overlaid_harnesses…`, with `minimax-code` added to
the expected set and an assertion that it shares the canonical `.claude/skills`
dir. `harness_dirs()` and `PINNED_DIRS` are referenced only by
`skills_parity.py` and its own test, so no other call site pinned the seven.

**Not run:** the full `pmoves/tests` suite does not collect cleanly on Windows
(8–11 collection errors: `charmap` decode, `os.getuid`, missing `pytest_asyncio`
in the system interpreter). That is an environment gap with its own open lane
(`fix/test-deps-uvicorn-structlog-neo4j`), not a signal about this work.

---

## 8. Open PRs

DARKXSIDE opened PRs related to this work. This doc is the review surface for
them: check each against §6, and confirm the roster claim against §2.1 rather than
the PR description. When a PR lands a harness row, the overlay map row and the
registry row must land with it — a row without a registry entry is the "cite the
registry, don't guess" defect #3347 already recorded once.
