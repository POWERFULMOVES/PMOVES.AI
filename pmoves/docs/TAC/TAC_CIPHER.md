# TAC Tree: Cipher Memory

> **STATUS: A1-Shim — Phases 1-5, 7-9 EXECUTED (PRs #2116 + #2117). Phase 6 (compose/gitlink promo) PARTIAL — stanza + gitlink promoted via #2117, port-mismatch fix pending. Phase 10 research documented, implementation deferred.** REST compat layer on new ByteRover upstream.
> See [§Decision Matrix](#decision-matrix--path-selection) for the full path comparison + [§A1-Shim Workorder](#a1-shim-workorder) for execution phases.
> **Last refreshed:** 2026-07-14 (CRUSH-GLM52, A1-Shim Phases 4-5 + Codex P1 fix delivered via PR #2117).

## Measured on Z890, 2026-09-08 (Z890-CLAUDE)

An outage here was **not** any of the causes this document lists. Recording it
because every signal except one said the service was fine:

| Signal | Said |
|---|---|
| `docker ps` | `Up 30 hours (healthy)`, `RestartCount 0`, `FailingStreak 0` |
| host `GET /health` | connection closed — **curl and PowerShell alike** |
| in-container probe | **200** on loopback, `0.0.0.0` **and** eth0 (`172.30.1.8`) |
| `cipher_preflight.py` | `NO persistent memory` |

**Root cause: a stale Docker published-port mapping.** `docker restart
pmoves-cipher-api-1` restored it — no rebuild, no config change, no code change.

Why the healthcheck could not see it: it is
`node -e http.get('http://127.0.0.1:8105/health')` executed *inside* the
container. It probes itself over loopback and cannot observe that no external
client can reach it. That is §3 of `AGENT_IDENTITY_PROPOSAL_2026-09-04.md`
("Memory absence must be loud") in the field, and why #2955 recommends an
**authenticated store→recall round-trip at mount time** rather than a health
endpoint.

**Keep-list audited 2026-09-09 — nothing was dropped.** Every PMOVES additive
capability listed under §PMOVES Additive Commits survives the re-fork,
re-implemented in `src/pmoves/` as A1-Shim intended (the SHAs do not carry over,
so the SHAs are the wrong thing to check): dossier -> `PMOVES.AI_INTEGRATION.md`;
A2A + canonical agent-card -> `a2a.ts`; Bearer middleware -> `auth.ts`;
`/api/memory` CRUD -> `memory-routes.ts`; Ollama/embedding backend ->
`embedding.ts` (now TensorZero-primary with `OLLAMA_URL` fallback). Six modules
exist BEYOND the keep-list: `graph.ts`, `health.ts`, `hirag-client.ts`,
`mcp-catalog.ts`, `mcp-sse.ts`, `nats-emitter.ts`. The one item with no trace is
the build fix (node-gyp `disturl` + pnpm 9 workspaces) — no `disturl` or
`packageManager` pin is present, and the image now builds without it, so it
appears obsoleted by the new upstream rather than lost.

**Windows papercut, found running the road:** `make -C pmoves up-cipher`
succeeds, then `qdrant-provision-cipher` fails with
`python3: can't open file '//C:/Program Files/Git/scripts/provision_qdrant_cipher_memory.py'`
— MSYS path conversion mangling an absolute `/scripts/...` argument. The
collection is therefore NOT provisioned on Windows nodes even though the road
prints "Cipher Memory ready". Reported, not fixed here.

**401 is a catch-all.** After the restart, `/mcp`, `/mcp/sse`, `/api/memory`,
`/sse`, `/api/mcp/sse` all return 401 — and so do `/xyzzy` and
`/definitely-not-a-route`. Auth runs before routing, so an unauthenticated 401
proves nothing about whether a route exists. Route discovery here needs an
authenticated probe; `/health` is the only unauthenticated route.

**Image drift: RESOLVED 2026-09-09.** The running image had been built
2026-08-06 with `grep -rl streamable /app/dist` = **0** (5090 = 1, per #2955).
`cipher-api` has no `image:` — it builds from `context: ../Pmoves-cipher` — so
the fix was to promote this node's submodule gitlink `d5c4045e -> e24f1323`
(main's pin since #2923) and rebuild. The pull had been blocked by stale Docker
Hub credentials on the base `node:22-slim`; the operator re-authenticated.

After `make -C pmoves up-cipher`: image rebuilt, **`streamable` = 1**, `/health`
200, `cipher_preflight` local row **OK 200**. Z890 now matches 5090.

### Reconciliation: grounded against source, 2026-09-09

**Provenance rule applied here:** every claim below cites the file and line it
came from, at submodule pin `975e02e6` (later `c88b009a2` — #3103 re-pinned, then `36b28d0f` — #3152;
`auth.ts` was unchanged across those; then `a0ee2314` — #3189, fork PR #28, which DID change
`auth.ts`, so the `auth.ts` line numbers below were re-resolved at `a0ee2314`;
and then at `3491aec89` (2026-11-19, fork PR #33, `CIPHER_AUTH_REQUIRED`),
which changed `auth.ts` again, so the numbers below were re-resolved once more;
and at `ffa7d65ba` (2026-12-16, fork PR #38, lint autofix — `auth.ts` shrank,
numbers re-resolved a third time))
or superproject `origin/main`. An earlier
revision of this section proposed three remedies and cited nothing; it was
reasoning from THIS runbook, which was itself stale. A runbook with no provenance
link to source is unverified, and it was wrong.

**What the official docs say the deployment is:**

| Claim | Source |
|---|---|
| Upstream is the ByteRover CLI (`brv`); memory is a context tree with curate/sync | `Pmoves-cipher/README.md:24-28` @ `e24f1323` |
| `PMOVES_HOST` default is **`0.0.0.0`** | `Pmoves-cipher/PMOVES.AI_INTEGRATION.md:96` @ `e24f1323` |
| Documented run publishes **`-p 8105:8105`** (all interfaces) | `Pmoves-cipher/PMOVES.AI_INTEGRATION.md:111` @ `e24f1323` |
| node-gyp/pnpm build fixes are **obsolete on the new arch** | `Pmoves-cipher/PMOVES.AI_INTEGRATION.md:127` @ `e24f1323` |
| OAuth2/RBAC **never implemented** (aspirational) | `Pmoves-cipher/PMOVES.AI_INTEGRATION.md:126` @ `e24f1323` |
| BoTZ cipher `:8081` and DoX CipherService `:8096` are **different services** | `Pmoves-cipher/PMOVES.AI_INTEGRATION.md:131-133` @ `e24f1323` |

**What this deployment does:**

| Fact | Source |
|---|---|
| `PMOVES_HOST=0.0.0.0` — matches the documented default | `pmoves/docker-compose.agents.yml`, `cipher-api` env |
| publish is `"${CIPHER_BIND:-127.0.0.1}:${CIPHER_PORT:-8105}:8105"` | `pmoves/docker-compose.agents.yml`, `cipher-api` ports |
| healthcheck self-probes `http://127.0.0.1:8105/health` from INSIDE | `pmoves/docker-compose.agents.yml`, `cipher-api` healthcheck |
| observed: `docker port` -> `8105/tcp -> 127.0.0.1:8105` | measured on Z890 2026-09-09 |

**The correction.** The app is not loopback-bound — it listens on `0.0.0.0`
inside the container, exactly as documented. The narrowing happens at the HOST
publish, and it is already **parameterised**: `CIPHER_BIND` defaults to
`127.0.0.1`. So the roster's `${TS_Z890}:8105` entry matches the DOCUMENTED
deployment, and it is this node's `CIPHER_BIND` default that diverges from it.

That makes the earlier framing wrong in an important way: the fleet entry is not
"decorative" and does not want deleting. **It wants `CIPHER_BIND` set.** No code
change, no compose edit, no new pattern, and no `tailscale serve` — the knob
already exists and was missed because this runbook was consulted instead of the
source.

Setting it is still an operator decision (it exposes a Bearer-gated service to
the tailnet, and the bearer is the only control — `PMOVES.AI_INTEGRATION.md:126`
records that OAuth2/RBAC was never built), but it is a CONFIGURATION decision,
not a redesign.

### The real blocker for agent access is token provisioning, not transport

| Fact | Source |
|---|---|
| `agentId` is REQUIRED on every store/search call | `.claude/skills/pmoves-cipher-memory/SKILL.md` |
| the `agentId` to use is the signing-card `agent_id` | same, referencing `pmoves/config/signing_identity_cards.yaml` |
| a `z890-claude` card exists | `pmoves/config/signing_identity_cards.yaml:188` |
| cross-agent wildcard is refused under token enforcement | `Pmoves-cipher/src/pmoves/memory-routes.ts:20-22` @ `e24f1323` |
| measured: this node's token resolves to agent `bootstrap` | 403 `token belongs to agent 'bootstrap', but request specified 'z890-claude'` |

The node holds a **bootstrap** token, not a per-agent token for `z890-claude`.
So an agent following the documented path — pass your signing-card id — is
correctly refused, because the credential it was given belongs to a different
identity. This is the same finding as the unclaimed expensive half of the cipher
token-model lane (bootstrap as a shared six-scope identity, ACTIVE on this node),
seen from the client side.

Remedy is a mint through the pipeline, per agent, not a transport change.

### Corrected claims from the previous revision of this section

- ~~"the fleet entry can never have worked and should be deleted"~~ — it matches
  the documented deployment; `CIPHER_BIND` is the divergence.
- ~~"three options, one of which is `tailscale serve`"~~ — a supported knob
  already exists; `tailscale serve` is not needed to make the documented
  topology work.
- ~~"the store/search routes are blocked (skill, 2026-04-01)"~~ — measured false:
  `POST /api/memory` -> 201 with a non-null `embedding_id`, and a semantic recall
  under different phrasing returned the new record. `.claude/skills/cipher-search`
  still carries that stale blocker and instructs agents to skip cipher entirely.

---

## Service Identity

| Field | Value |
|-------|-------|
| **Service** | Cipher Memory (a.k.a. `cipher-api`) |
| **Current gitlink** | `6f8150cf` on `Pmoves-cipher` fork `PMOVES.AI-Edition-Hardened` (Phase 5 + Codex P1 + search() complement; PR #2117) — pre-refork `1c9b2851` archived 2026-07-13 |
| **Fleet rule status** | ✅ **RESOLVED** — `.gitmodules` flipped to `branch = PMOVES.AI-Edition-Hardened` (Phase 1, commit `99bbe8d03`) |
| **Host port** | `8105` (published `127.0.0.1:8105->8105/tcp`) |
| **Container port** | `8105` — **RE-MEASURED 2026-09-08 on Z890, was documented as `3000`.** `/proc/net/tcp` in `pmoves-cipher-api-1` shows `00000000:1FA9` = `0.0.0.0:8105` LISTEN, and the app answers 200 on loopback, `0.0.0.0` and its eth0 address alike. |
| **Health** | `GET /health` (NOT `/healthz`) |
| **Metrics** | None |
| **Submodule** | `Pmoves-cipher` (fork of `campfirein/byterover-cli`, formerly `campfirein/cipher`) |
| **MCP Bridge** | `pmoves-cipher-mcp/` — ⚠️ **DISABLED dead code** since 2026-05-15 (`.claude/mcp.json:12`) |
| **Docker Profile** | `agents` (as `cipher-api`) |
| **Tier** | data |
| **Class** | Specialized |
| **Evolution** | Base |

## Agent Identity Carry — bootstrap is a launcher, and nothing was being launched

**Known Road:** `make -C pmoves cipher-identity [AGENT=<card id>]` — reports which
`agent_id` this session's memory writes will actually be filed under. Reads no
secret, sends nothing over the network, exits `0` only when the carry is intact.

Provenance — `Pmoves-cipher/src/pmoves/auth.ts` @ **`ffa7d65ba`** (the gitlink on
`main` since the 2026-12-16 pin bump for merged fork PR #38; re-resolved from
`3491aec89`/`a0ee2314`/`cd426d505`),
`resolveToken()`:

| line | condition | resulting `agentId` |
|---|---|---|
| `:107` `if (!token.startsWith('cipher_'))` | bearer lacks the prefix | `:110` **`'bootstrap'`**, six scopes, **no Supabase lookup at all** |
| `:116`–`:117` per-agent mode | bearer is `cipher_<uuid>` | `:162`–`:167` the `agent_id` on that `pmoves_core.cipher_agent_tokens` row (a malformed tail is rejected at `:124` before any lookup; a failed lookup is 503, not a verdict) |
| `:208`–`:215` | no bearer, and server `CIPHER_API_TOKEN` unset | `undefined` — advisory, the caller self-declares per call |

`auth.ts:105` labels the first row "legacy / bootstrap". It is the single-token
launch path, whose purpose is to hand off to a minted agent — and the handoff is
that seven-character prefix. **Nothing in this repo checked it.**

Consequence, measured on Z890 2026-09-09: `claude-pmoves.sh` resolves the node's
registered identity and tells the session it is `z890-claude`; the session writes
to memory all session; every row lands under `bootstrap`, shared with every other
agent on the node and attributed to none of them; and not one line of output
disagrees. The session's grounding shaped everything it concluded about its own
memory, and the grounding was invisible to it.

Two changes close the **visible** half of this:

- `pmoves/tools/cipher_identity.py` measures the carry, and `claude-pmoves.sh`
  appends the verdict to session context beside the node-identity and
  cipher-health verdicts it already appends. Fail-open-loudly, matching the rest
  of that file: it never blocks a launch, never prints or exports a token, and
  never reads a bearer past its prefix.
- `pmoves/scripts/mint_cipher_token.py` now requires an **ACTIVE signing card**
  in `pmoves/config/signing_identity_cards.yaml` for `--agent`, with an
  `--allow-uncarded` escape hatch that warns on stderr. Before this gate,
  `--agent` accepted any string — which is the mechanism behind #2935's "the
  signature and the ledger are separate systems". That was never a stance; it
  was the implementation. The card is the unlock.

**Provenance hazard, and why these numbers are now machine-checked.** This
section's citations have been wrong twice, for two different reasons, inside one
week. Both are recorded because the second one was *predicted* by the first and
still had to be fixed by hand.

| | pin | what happened |
|---|---|---|
| 1 | `d94a1dcc` | The first revision read line numbers off this node's submodule **working tree**, which sat on `fix/per-agent-token-profile-header` — the head of *unmerged* fork PR #19. It inserts three lines at `:67`, so four citations were wrong for everyone who did not have that branch checked out. |
| 2 | `e24f1323` | Re-verified against the gitlink `main` actually carried. Correct — until #19 merged. |
| 3 | `975e02e6` | #19 merged (`Accept-Profile: pmoves_core`) and the gitlink promoted. The same three inserted lines moved the same four citations again: `e24f1323:79` → `975e02e6:82`, and `e24f1323:103` → `975e02e6:106`. The prefix fork at `:44`/`:46`/`:49`/`:54`/`:60` sits above the insertion and never moved. |
| 4 | `c88b009a2` | #3103 bumped the pin for cipher build fix #21 + installer #20. Neither commit touches `auth.ts`; all nine citations re-verified at the same lines and only the pin constant moved. The quiet bump this test exists to keep quiet. |
| 6 | `a0ee2314` | #3189 pinned fork PR #28 (lookup failure is 503, not revocation; `UUID_RE`; empty `agent_id` fails closed), squash-merged on `PMOVES.AI-Edition-Hardened` (tree identical to reviewed head `151a6bfb`; descends from `36b28d0f`). It **rewrites `resolveToken()`**, so every citation moved: `:44`→`:93`, `:46`→`:95`, `:49`→`:98`, `:54`→`:104`, `:60`→`:105`, `:82`→`:150`, `:84`→`:155`, `:106`→`:191`, `:108`→`:193`. The first bump in this table that actually moved `auth.ts`; the test caught it in CI. |
| 5 | `36b28d0f` | #3152 pinned fork PR #27 (per-request MCP identity, `CIPHER_MCP_ENFORCE`), merged as merge commit `36b28d0f` on `PMOVES.AI-Edition-Hardened` (second parent = reviewed head `750878ab`, identical tree). It changes `mcp-sse.ts`/`rest-server.ts`/`app.ts`, not `auth.ts`; all nine citations unchanged. |
| 7 | `3491aec89` | The 2026-11-19 submodule promotion (fork PR #33, `CIPHER_AUTH_REQUIRED`: a bearer-less request is refused when that knob is set, and dev mode is announced once on stderr) **changes `auth.ts`** (+31/-2), so every citation moved: `:93`→`:112`, `:95`→`:114`, `:98`→`:117`, `:104`→`:123`, `:105`→`:124`, `:150`→`:169`, `:155`→`:174`, `:191`→`:215`, `:193`→`:222`; the `pmoves-auth` write sites moved `:117`→`:136`, `:137`→`:156`, `:145`→`:164`, `:160`→`:179`, `:170`→`:189`, and a **sixth** site was **added** at `:219` (the dev-mode announcement), so `AUTH_EMIT_SITES` grew by one. The test caught it in CI on the promotion PR. |
| 8 | `ffa7d65ba` | The 2026-12-16 pin bump for merged fork PR #38 (lint autofix: unused `TokenRecord` removed, anonymous middleware tightened, `void x.close()` → `.catch()`). `auth.ts` shrank 262 → 249 lines, so every citation moved again: `:112`→`:105`, `:114`→`:107`, `:117`→`:110`, `:123`→`:116`, `:124`→`:117`, `:169`→`:162`, `:174`→`:167`, `:215`→`:208`, `:222`→`:215`; the `pmoves-auth` write sites moved `:136`→`:129`, `:156`→`:149`, `:164`→`:157`, `:179`→`:172`, `:189`→`:182`, `:219`→`:212`. Caught by this test in CI on the promotion PR — the third bump in a row it caught. |

Re-numbering by hand on each pin bump is not a fix; it is the same manual step
failing again on a schedule. `pmoves/tests/tools/test_auth_citations_resolve.py`
now checks three things on the required test job: the gitlink still equals the
pin these numbers were read at, every cited line still carries its **anchor
text**, and the docs quote the current numbers and not the superseded ones.
Anchors are the real citation; the numbers are a convenience for a human reader,
and that test is what keeps the convenience honest.

The underlying rule is the one that produced this section: a working tree is not
a source of truth, and a submodule parked on someone's open PR is a source of
*plausible* truth, which is worse. Anyone quoting `auth.ts` on a node should run
`git -C Pmoves-cipher status -sb` first — or just let the test say it.

**Still open — operator decisions, not code.** The carry is now *measured*, not
*closed*. Closing it means minting a `cipher_<uuid>` token for each cipher
identity a node declares and binding it where that node's launcher reads it.
**What is implemented (2026-12-10)** is a node-local road, not the CHIT
pipeline: `make -C pmoves cipher-token-provision AGENT=<id>` refuses any id
not in this node's `cipher_agent_id` set (`node-vocabulary.yaml`), mints in
process, writes `CIPHER_TOKEN_<ID>` into `pmoves/.env.local` through
`tools/env_local_key.py` (audit row, backup, value on stdin), and keeps the
binding only if a `POST /mcp initialize` with the new bearer is accepted by the
launcher's own cipher URL. The token never passes through a shell, a
transcript, `chit-export` or `secrets-funnel`. Consequences to own: the binding
lives in one node-local file, so a node rebuild loses it while the
`cipher_agent_tokens` row stays live (retire it with `cipher-revoke-token
TOKEN_UUID=...`, or re-run provision with `REPLACE=1`, which revokes the old row
by its uuid); and nothing is CHIT-signed or CHIT-recorded. Delivery through the
CHIT pipeline remains unbuilt.

Two findings fall out of the card gate and are recorded rather than fixed:

1. `TAC_CIPHER_VILLAGE.md:28` names the village's agent ids and sources them,
   explicitly, to `signing_identity_cards.yaml` `agent_id` — and `:188` answers
   "match `signing_identity_cards.yaml` `agent_id` exactly? — **YES**". Checked
   against the 25 active cards, **none of the six exists**:

   | documented id | actual card |
   |---|---|
   | `crush-spark` | `crush` |
   | `claude-4090` | `4090-claude` |
   | `kimi-spark` | — none |
   | `clawz-darkxsides` | — none |
   | `hermes-knuckles` | `hermes` / `hermes-agent` |
   | `nemotron-1` | — none |

   So the canonical mint invocation (`:86`, `AGENT=crush-spark`) now fails
   closed, and the village doc's own naming rule has never been satisfied by the
   village doc. The gate did not create this; it made it visible on first use.
   Reconciling those ids is a separate lane — renaming an `agent_id` moves the
   memories filed under it.
2. The reverse direction is unguarded: a token minted before this gate, for an
   agent whose card is later deactivated, keeps working. `cipher_identity.py`
   reports that state (`minted token in use, but ... has no active signing card`)
   but nothing revokes it. Revocation lives in `cipher_agent_tokens.revoked_at`
   and no tool writes that column.

## MCP identity enforcement — `CIPHER_MCP_ENFORCE` (advisory → enforce)

**Known Road for connecting any agent or drop-in model:** `.claude/PATTERNS.md`
§ "Known Road — Cipher memory for any agent or drop-in model".

**Defect closed (#3152, fork PR POWERFULMOVES/Pmoves-cipher#27, pin `36b28d0f`, the #27 merge commit).**
`rest-server.ts:58` mounted `createMcpSseRouter(memoryManager, nats)` with no
auth argument, so the router's identity defaulted to `{}` (`mcp-sse.ts:48` @
`c88b009a`). `/mcp/sse` passed that construction-time `{}` to every session, and
`POST /mcp` passed nothing, so `assertAgentId` (`mcp-sse.ts:99-107`) never
fired on the MCP path. Any valid bearer could store or search under any
declared `agentId`, and scope checks were skipped. The REST path
(`memory-routes.ts:13-27`) always checked each request.

**What the fix does:**

- It reads identity **per request** from what the auth middleware resolved
  (`req.agentId` / `req.scopes`).
- A legacy SSE session **binds** the identity of whoever opened `GET /mcp/sse`.
  `POST /mcp/messages` for that session runs as that agent. A POST whose own
  token identity differs from the session owner's is a violation.
- `POST /mcp` (streamable-http) binds each request's own identity.
- The router no longer accepts a construction-time identity. The router is
  shared by every caller, so passing a constant identity at the mount would be
  wrong, and the parameter that invited that fix is gone.

**What counts as a violation.** With a token present, each of these is one. It
mirrors the REST path, plus scopes:

- no `agentId` on the call (refused in every mode; see below)
- `agentId: "*"` on any tool (refused in every mode; see below)
- `agentId` ≠ the token's agent
- a missing per-tool scope. `admin` satisfies any scope. Scope per tool:

  | Tools | Required scope |
  |---|---|
  | `store` | `memory:write` |
  | `search`, `hybrid_search`, `graph_expand` | `memory:read` |
  | `store_reasoning` | `reasoning:write` |
  | `reasoning_patterns` | `reasoning:read` |
  | `session_save` | `session:write` |
  | `session_recall` | `session:read` |
  | `mcp_list`, `mcp_get` | none (no `mcp:*` scope is minted) |

With no token (dev-skip, server `CIPHER_API_TOKEN` unset), nothing is checked
in either mode.

**Always refused when a token is present, whatever the flag says** (review
F3, steward decision): an omitted `agentId`, and `agentId: "*"`. REST refuses
both too. In advisory mode an omitted `agentId` used to reach
`sidecar.search(agentId=undefined)`, which is an unscoped cross-agent read.

| `CIPHER_MCP_ENFORCE` | declared-name mismatch, missing scope, or a `/messages` poster that is a different agent or holds fewer scopes than the session opener |
|---|---|
| unset, or `false` / `0` / `no` / `off` / `advisory` (**default, advisory**) | The call proceeds and one `pmoves-mcp-auth: ADVISORY (CIPHER_MCP_ENFORCE off, accepted) {…}` line is written (see the audit trail below). |
| `true` / `1` / `yes` / `on` / `enforce` | Refused. A tool call gets McpError `-32003` with `data.httpStatus: 403` and message `Forbidden: …` (the REST path's wording). A `/messages` POST gets HTTP 403. |
| anything else (`enabled`, `strict`, `2`, a quoted `"true"`) | Stays **advisory** and logs `pmoves-mcp-auth: WARN unrecognised CIPHER_MCP_ENFORCE=…` once. At startup the router logs `pmoves-mcp-auth: mode=…`, which is the line to check after flipping the flag. |

**Behaviour change in the default mode.** Before #27 the MCP path checked
nothing. With the flag **unset**, a token-bearing call that omits `agentId` or
passes `*` is now **refused**. No in-repo MCP caller relies on `*`. A client that
omits `agentId` must now send its signing-card id.

**The audit trail.** In advisory mode, the log is the only control. It is
written to stderr of `cipher-api`, and every line is one JSON object:

| Line | When |
|---|---|
| `pmoves-mcp-auth: mode=… (CIPHER_MCP_ENFORCE=…)` | the router is built (startup) |
| `pmoves-mcp-auth: WARN unrecognised CIPHER_MCP_ENFORCE=…` | the flag value is in neither list; mode stays advisory |
| `pmoves-mcp-auth: ADVISORY (CIPHER_MCP_ENFORCE off, accepted) {kind, tool, scope, tokenAgent, declaredAgent, reason, outcome, suppressedSinceLast}` | a tolerated violation: declared-name mismatch, missing scope, or a `/messages` poster problem |
| `pmoves-mcp-auth: REFUSED {…, outcome:"refused"}` | every refusal. That covers an omitted `agentId` or `*` in any mode, any violation under enforce, and a refused `/messages` POST. It is logged before the error is returned. |
| `pmoves-mcp-auth: ADVISORY-SUMMARY {cause, suppressed…}` | `interval`: suppressed repeats of one key, flushed by an unref()'d timeout when they fall due. `cap` / `pool-cap`: pending counts flushed before the 1000-entry key or pool map clears. `budget`: one token's lines over its budget, with that pool's `tokenAgent`, `outcome` and a top-20 (tokenAgent, kind, tool) breakdown. |

Rules that keep the trail complete, bounded and unforgeable:

- **Escaping.** Caller values are JSON-escaped, including C1 controls,
  U+2028/U+2029 and every Unicode bidi control, so they cannot add a line or
  reorder one.
- **Deduplication.** Repeats are deduped per (outcome, kind, route, tool,
  missing scope, token-agent, declared-agent) per
  `CIPHER_MCP_ADVISORY_INTERVAL_MS` (default 60000). A read-to-write escalation
  under the same declared agent is therefore a new line.
- **Budget, per caller.** At most `CIPHER_MCP_ADVISORY_BUDGET` (default 200)
  first-occurrence lines are written per interval **per (outcome, token
  agent)**. On `/mcp/messages` the token agent is the poster's. The rule is that
  a suppression mechanism may only suppress lines from the caller producing the
  volume. A token that floods by cycling its declared agent drowns only its own
  ADVISORY lines. Its REFUSED lines, and every other token's lines, are still
  written, because REFUSED and ADVISORY never share a pool.
- **Interval floor.** `CIPHER_MCP_ADVISORY_INTERVAL_MS` is clamped to at least
  1000 ms, with a `pmoves-mcp-auth: WARN` line. Below that, the budget window
  would reset on almost every call and stop bounding anything.

**Why advisory is the default.** Today most agents on a node share the
bootstrap `CIPHER_API_TOKEN`, which resolves to agentId `bootstrap` (see §Agent
Identity Carry). They declare their own signing-card id on each call. In
enforce mode every such call is a mismatch and would be refused. That includes
Agent Zero's `cipher` MCP entry (`docker-compose.yml`
`A0_SET_mcp_servers` → `Bearer ${CIPHER_API_TOKEN}`) and every Claude Code /
Crush / Hermes session using the fleet roster. Turning enforcement on before
per-agent tokens are minted would cut every one of them off from memory. The
operator requirement is that drop-in models must not have to fight for the
memory layer, so advisory is the only safe default.

**What advisory means for attribution.** In advisory mode a write is filed under
the `agentId` the caller *declared*, not under the token's agent. So attribution
is self-asserted, exactly as before this change. The difference is that each
disagreement now leaves a line in the cipher container's log. Read those lines
as the list of agents that still need a per-agent token.

**The path from advisory to enforce:**

1. **Watch.** No Make target reads cipher's log (`logs-*` has only
   `logs-cloudflare`). The read-only route is the container log, filtered for
   `pmoves-mcp-auth: ADVISORY`, e.g. `docker logs pmoves-cipher-api-1 2>&1 | grep 'pmoves-mcp-auth: ADVISORY'`.
   Collect the distinct `declaredAgent` values from `ADVISORY` lines, and read `REFUSED` lines for callers already being turned away. **UNVERIFIED:** I did not run
   this, and the running image predates this change, so it prints no such lines
   until `make -C pmoves up-cipher` rebuilds from the new pin.
2. **Card each one.** Every declared id needs an ACTIVE card in
   `pmoves/config/signing_identity_cards.yaml`. Check with
   `make -C pmoves cipher-identity AGENT=<id>`.
3. **Mint per-agent tokens.** On each node, for each id that node declares in
   `node-vocabulary.yaml` `cipher_agent_id`, run
   `make -C pmoves cipher-token-provision AGENT=<id>`. It mints and binds into
   that node's `pmoves/.env.local` (via `env_local_key.py`, audited) and keeps
   the token only if the node's local cipher accepts it. This is node-local,
   NOT CHIT-pipeline delivery (`secrets-funnel` carries no per-agent tokens);
   a rebuilt node must re-provision. `cipher-mint-token` still exists but
   prints the bearer, so it is the transcript-unsafe road. Operator step.
4. **Confirm the carry.** For each agent, `cipher-identity` should report
   `cipher mode per-agent`.
5. **Watch again.** The `ADVISORY` lines should stop.
6. **Enforce.** Set `CIPHER_MCP_ENFORCE=true` for the cipher container, then
   `make -C pmoves up-cipher`. Prerequisite, NOT DONE: the `cipher-api`
   compose stanza does not pass `CIPHER_MCP_ENFORCE` through yet. That compose
   file is protected, so adding the passthrough needs a `KNOWN_ROAD` grant.
   Until then, enforce mode can only be reached by editing the stanza.

**Asymmetry to know about.** The REST path (`/api/memory`) refuses mismatches
**unconditionally**, has **no scope check**, and ignores `CIPHER_MCP_ENFORCE`.
The two paths agree only in enforce mode, and even then they disagree on scopes.
REST is not relaxed here: weakening a check that already refuses would be a
security regression.

**Stacked fork PRs #22 → #25 → #26** add the same per-tool scope table and
refuse an omitted `agentId`, but they do it inside the old
construction-time-`auth` function, so in production they never fire without
#27. They conflict with #27 in `mcp-sse.ts` only. A trial merge that resolves
`mcp-sse.ts` to #27's side passes 65/65 with `CIPHER_MCP_ENFORCE=true`. #26's
enforcement test needs that flag set, because it asserts refusal while the
default is advisory. Details: POWERFULMOVES/Pmoves-cipher#27 comments.

## Cipher's service key: mirror the gateway, never paste it (`CIPHER_DB_SERVICE_KEY` retired)

**What the key does.** `auth.ts resolveToken` presents the container's
`SUPABASE_SERVICE_KEY` to Kong `/rest/v1` on every `cipher_<uuid>` bearer
lookup. Two gates judge it, and they fail differently:

1. **Kong key-auth** (`PMOVES-supabase/docker/volumes/api/kong.yml`, route
   `rest-v1`, consumer `service_role`) admits only an EXACT match with the key
   `supabase-kong` was started with: `SUPABASE_SERVICE_KEY=${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}`
   in `pmoves/docker-compose.yml`. Any other value is refused before PostgREST sees it.
2. **PostgREST** verifies the JWT signature against `PGRST_JWT_SECRET`
   (`${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}`), then its `exp`.

The caller's `cipher_<uuid>` bearer is not involved in either gate. When this
key is refused, every agent on the node gets 503 together, and `/health` reads
`per_agent_auth: unavailable, token lookup returned HTTP 401`.

**The defect (knuckles, 2026-10-21/22).** `df0218537` wired cipher as
`${CIPHER_DB_SERVICE_KEY:-${SUPABASE_SERVICE_KEY:-}}`. That expression shares
no name with Kong's. The node was steered by pasting a JWT into
`pmoves/.env.local` as `CIPHER_DB_SERVICE_KEY`. The paste expired on
2026-10-21. The funnel refresh (#3410, `tools/secrets_self_generated.py`)
renews `SUPABASE_SERVICE_ROLE_KEY` and `SERVICE_ROLE_KEY`, but it never touches
`.env.local`, so the dead paste kept winning. The knob also changed meaning
between measurements. On 2026-09-22 the legacy pair verified. On 2026-09-23,
on one node, the `SERVICE_ROLE_KEY` value got 401 while `SUPABASE_SERVICE_KEY`
got 200. A per-node value paste cannot be kept right across a mesh.

**The design (PR #3433).** Cipher presents Kong's own expression, character for
character:

```yaml
- SUPABASE_SERVICE_KEY=${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}
```

Selection is by NAME, and the gateway has already made it. Whatever a node's
Kong admits, cipher presents. Both names are funnel-refreshed when expired, so
no node needs a paste. A node where this key still fails is broken for every
Kong client, not just cipher. The fix for that node is in the funnel, not a
cipher-only override that would hide it. `CIPHER_DB_SERVICE_KEY` is
**retired**: compose stops reading it. `cipher-auth-check` WARNs when the node
still sets it, in either of two places. One is the env compose reads (the
`--env-file` list plus the process env). The other is `pmoves/.env.local`,
which it reads by presence only, through `env_local_key.py`'s own line matcher.
That second read matters because under `SUPABASE_RUNTIME=compose` the overlay
is not in `COMPOSE_ENV_FILES` (Makefile `:136-145`). On those nodes compose
does not read the paste today, but another runtime or branch would.

**Order matters for every Kong client, not only cipher.** Four more sites
presented the service key in the REVERSE of Kong's order (fixed in #3433),
`${SERVICE_ROLE_KEY:-${SUPABASE_SERVICE_ROLE_KEY:-}}`. Kong refuses them on any
node where the two names differ:
- `supabase-storage` `SERVICE_KEY` (`docker-compose.yml:1079`)
- Agent Zero's postgrest MCP `--apiKey` (`docker-compose.yml:3674`, `docker-compose.agents.yml:142`)
- `docker-compose.core.yml:423` `SERVICE_KEY`

The `kong_order_drift` facet reports any that come back.

**The funnel mints with the verifiers' secret (PR #3433).**
`tools/secrets_self_generated.py` used to sign with `JWT_SECRET` first. Every
verifier reads `${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}`: PostgREST `:820`,
GoTrue `:732`, Realtime `:1033`, Studio `:1152`. Wherever the two secrets
differed, every funnel mint was admitted by Kong and refused by PostgREST
(PGRST301). The funnel now mints with the verifiers' order.

**What the funnel rewrites.**
- Absent or placeholder labels are filled.
- An existing JWT is re-minted **only** when all three of these hold:
  - **This node minted it.** It is HS256 with the label's role, and its
    signature verifies under one of this node's JWT secrets. `iss` is not the
    proof: every PMOVES funnel stamps `supabase-local`.
  - **This node's own compose Supabase is its verifier.** `SUPABASE_RUNTIME=compose`
    is stated. Every `SUPABASE_URL`/`SUPABASE_REST_URL` that is present names
    loopback, `host.docker.internal`, or a service defined in our compose files.
    A tailnet or LAN short name is remote. A set-but-empty value is unknown.
  - **It is stale.** It has expired (#3410), or it is signed with this node's
    other secret.

**What it never rewrites.** Every other key, expired or not: cloud, Supabase
CLI, a peer node's, RS256/ES256, or opaque `sb_*`. Each one gets a WARN naming
the label and the reason. For an expired key it is not allowed to refresh, the
WARN says to get a new key from the key's issuer. A key re-minted under our
secret would look fresh, but its real verifier would still refuse it.

**What it reports.** Every re-mint is printed as `RE-MINTED <label> (<role>):
<reason>`, with the compose services that name the label (environment and
build args) and the Known Roads to recreate them. Until they are all
recreated the stack is half-old, half-new: Kong refuses every client whose key
differs from its consumer key.

> **Status:** landed in PR #3433 under operator grant `compose:pr:3433`. The
> grant covered cipher-api in `docker-compose.yml` and
> `docker-compose.agents.yml`, plus the reverse-order sites in those files and
> in `docker-compose.core.yml:423`. The edits were made in a sibling worktree
> and left **no row in `known-roads.jsonl`**; see the PR for the open guard
> question.

**Diagnose without printing a key: `make -C pmoves cipher-auth-check`**
(`tools/cipher_service_key_check.py`, read-only). Exit `0` ok / `1` finding /
`3` could-not-measure. `make` collapses these to 2, so read the final
`CIPHER_AUTH_VERDICT=` line. All three cipher bring-up roads (`up-cipher`,
`-nobuild`, `-full`) run it first with `--container --gate kong_stale_for_env`.
They **refuse** only when the running supabase-kong holds no consumer key equal
to the key this env delivers: Kong is stale after a funnel refresh, and a
cipher-api started now would be refused on every lookup. The fix is to run
`make -C pmoves up-supabase` first; the override is `CIPHER_KONG_GATE=warn`.
`--gate` exits **4** when its finding is present and 0 otherwise. It is never
1, which is Python's own crash exit, so a crashed check cannot block a start.
Every other verdict only WARNs.

*Static facets* (always on). These evaluate the compose expressions on disk
against the same `--env-file` list `$(DC)` uses, so they judge what the next
`up-cipher` presents.
- `key present` (+ which NAME supplied it), `role`, `exp in past`.
- `matches Kong config`: the env value equals one of the consumer keys Kong is
  *configured* with (`SUPABASE_SERVICE_KEY` or `SUPABASE_SECRET_KEY`, same env).
  **This is not what the running Kong holds.**
- `signature verifies` (HS256 under PostgREST's secret).
- `JWT secrets agree` (`JWT_SECRET` == `SUPABASE_JWT_SECRET`, a boolean only).
- Reverse-order sites.

On `wrong_pair_signature` it lists which *live, non-retired* candidate names do
verify.

*Live facets* (`CONTAINER=1`), the authority on what is running.
- The running `cipher-api` key's role and exp, decoded inside the container.
- Whether that key matches the env.
- `running Kong admits it`: sha256 digests of the consumer keys the running
  `supabase-kong` was *started* with, computed inside Kong and compared
  in-process, never printed.

**After a funnel refresh, supabase-kong keeps its old key until it is
recreated.** That shows up here as `kong_live_mismatch`, and the finding names
whichever side is stale.

`PROBE=1` runs cipher's own lookup from inside the container
(`GET ...cipher_agent_tokens?select=agent_id&limit=0`). It classifies a refusal
as follows:
- Kong (`lookup_refused_gateway`): kong 3.x `Unauthorized` / `No API key found`,
  2.x wording, or any 401/403 without a PGRST code.
- Expired (`PGRST303`).
- Signature (`PGRST301`).

Any requested live facet that cannot be measured makes the verdict **3**, never
ok. That covers a probe timeout, a probe that did not run, an undecodable
container key, and an unreadable Kong without a 200 probe.

*Known limits.* A DB-backed Kong with seeded consumers (a pre
`KONG_DATABASE=off` container) is visible **only to `PROBE=1`**. So is a
`SUPABASE_REST_URL` (e.g. from a tier env file) that points cipher at a
different Kong, such as a remote one or the CLI runtime. The static and digest
facets compare against the compose-defined `supabase-kong`.

**Removing the paste (OPERATOR-run; agents have zero access to the file):**

```bash
make -C pmoves env-local-has   KEY=CIPHER_DB_SERVICE_KEY   # present? prints no value
make -C pmoves env-local-unset KEY=CIPHER_DB_SERVICE_KEY   # removes the one line, 0600 backup, audit row
```

Full road: `.claude/PATTERNS.md` § Known Road — node-local env overlay keys.

## ⚠️ Architectural Fork — PMOVES vs Upstream

The PMOVES fork of `campfirein/byterover-cli` (formerly "Cipher") is **798 commits ahead / 3097 commits behind** upstream `main`. The "ahead" commits are stale upstream code from before the rewrite, NOT PMOVES work. Only **6 commits on fork `main`** + **2 parallel on `PMOVES.AI-Edition-Hardened`** are genuine PMOVES additions.

Upstream rewrote the architecture from vector+graph retrieval to BM25+files. This is a **product decision**, not a sync task.

| Dimension | PMOVES Fork (current, `@byterover/cipher` v0.3.0) | Upstream (`byterover-cli` v3.16.1, "formerly Cipher") |
|-----------|---------------------------------------------------|-------------------------------------------------------|
| **Package** | `@byterover/cipher` | `byterover-cli` (binary `brv`) |
| **Storage** | Qdrant + Neo4j + 6 other vector stores | **Filesystem only** — no DBs, no external infra |
| **Retrieval** | Embedding similarity (semantic) | **BM25 full-text (MiniSearch)** — no embeddings |
| **Knowledge structure** | Flat memories with category enum | **Context Tree** — `Domain > Topic > Subtopic > Entry` markdown hierarchy |
| **HTTP API** | Express REST (`/api/memory`, `/api/sessions`, `/mcp/sse`) | **NONE** — Socket.IO daemon + stdio MCP only |
| **MCP tools** | `pmoves_cipher_*` (4 tools) + native `cipher_*` (6+) | **2 tools**: `brv-query` (BM25 search), `brv-curate` (structured HTML write) |
| **Reasoning traces** | First-class (`store_reasoning_memory`) | **Removed** — folded into `<bv-reason>` element inside topics |
| **Auth** | Bearer middleware (PMOVES-added) | OAuth + API key for ByteRover cloud sync (not REST middleware) |
| **Docker** | PMOVES Dockerfile + compose stanza | **No Dockerfile** — local CLI + daemon only |
| **Categories** | Enum: `code_pattern`/`decision`/`context`/`submodule`/`architecture`/`reasoning` | **Path-based**: `domain/topic/file.md` (no category enum) |
| **Embedding providers** | OpenAI/Gemini/Qwen/Voyage/Bedrock/Ollama/LMStudio/Azure (8) | **None** — embeddings eliminated by design |
| **Scale model** | Vector DB scales horizontally | MiniSearch in-memory, ~10K entries (sharding needed beyond) |

**Upstream's thesis** (from `paper/main.tex`): *"no vector database, no graph database, no embedding service."* The bet is that LLM-curation + BM25 beats embedding pipelines. Benchmarks: LoCoMo 92.8%, LongMemEval-S 92.8%.

**PMOVES's thesis** (from `AGNOTE4482_SITREP.md:138-148`, Marco/Polo pattern): *"store with one phrasing, search with another… the embedding model bridges the gap across phrasings."* Semantic similarity across phrasings is a stated core capability.

These are **incompatible theses**. The re-fork decision is which thesis PMOVES adopts going forward.

## Current State (Ground Truth — what actually ships today)

Verified 2026-07-14 against live gitlink `6f8150cf` (Phase 5 + Codex P1 fix `dc6f69a9` by HERMES + search() complement `6f8150cf`):

### What works
- **Native MCP-over-SSE** at `:8105/mcp/sse` — Claude Code connects directly (`.claude/mcp.json:4-7`)
- **Native MCP-over-HTTP** at `:8105/mcp` (POST)
- **REST `/api/memory` CRUD** — 4 routes (POST, GET/search, GET/:id, DELETE) added by PR #5 (B850-CLAUDE, 2026-07-01), backed by `agent.services.vectorStoreManager` with in-memory auto-fallback
- **Bearer auth** — per-agent tokens resolved via PostgREST (PRs #26/#28), `CIPHER_API_TOKEN` as legacy bootstrap, `CIPHER_AUTH_REQUIRED` closes dev mode (PR #33)
- **Health** at `GET /health`
- **Agent Zero** connects via SSE in dockerized stack (`docker-compose.yml:2618`)

### What is dead / broken
- **Python MCP bridge (`pmoves-cipher-mcp`)** — DISABLED since 2026-05-15. `.claude/mcp.json:12` marks it `_pmoves-cipher-legacy-python-wrapper` with `_disabled` note. Superseded by direct SSE.
- **Bridge NATS events** — `cipher.memory.stored.v1`, `cipher.memory.searched.v1`, `cipher.reasoning.stored.v1` are declared in `agent_registry.yaml:1002-1004`, registered in `pmoves/services/graphiti/nats_subject_registry.py:172-176` (status `defined_only`), referenced in TAC trees + topology docs. BoTZ publishes/consumes the parallel `botz.cipher.memory.stored.v1`. No live Python `subscribe()` call found, but **the contract is live infrastructure** — declared subjects other services build on. **Must be preserved under any path.**
- **Bridge service discovery** — `pmoves_announcer` publishes to `services.announce.v1`, which has a **LIVE subscriber**: `ServiceAnnouncementListener` at `pmoves/services/common/nats_service_listener.py:130` (queue group `service-listeners`). This IS the PMOVES dynamic service discovery mesh — the bridge announcing itself is how other services resolve its URL at runtime. **Must be preserved under any path.**
- **`gateway-agent` `/skills/store` + `/skills/search` calls** (`app.py:621,642`) — already 404 (no such routes in cipher-api source).
- **Stale vendored copies** at 4 mirror sites (predate PR #5, lack `/api/memory` routes, mislead agents):
  - `PMOVES-BoTZ/features/cipher/pmoves_cipher/`
  - `PMOVES-Archon/external/PMOVES-BoTZ/features/cipher/pmoves_cipher/`
  - `pmoves/integrations/archon/external/PMOVES-BoTZ/features/cipher/pmoves_cipher/` (×2 variants)

### Fleet rule violations
1. `Pmoves-cipher` gitlink tracks `branch = main` — should track `PMOVES.AI-Edition-Hardened` (only fork in the audited set that violates this).
2. `PMOVES.AI-Edition-Hardened` branch on fork has only 2 commits vs main's 6 — parallel re-implementations, not a proper hardening overlay.
3. GitHub reports **278 vulnerabilities (9 critical)** on the old fork default branch — closure planned via clean re-fork (Phase 1 executed; upstream replaced, vulnerabilities no longer reachable from active branches).

## PMOVES Memory Topology (all 5 surfaces)

Cipher is ONE of FIVE memory surfaces in PMOVES. Agents and docs routinely conflate them. This map is canonical.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         AGENT LAYER                                      │
│                                                                         │
│  Claude Code ──SSE MCP──► Cipher :8105        (episodic memory)         │
│  Agent Zero  ──SSE MCP──► Cipher :3000 (intra-network)                  │
│  Any agent   ──REST─────► Cipher :8105/api/memory                        │
│                                                                         │
│  Any agent   ──REST─────► Hi-RAG v2 :8086/8087 (document RAG + rerank)   │
│  Any agent   ──MCP stdio► Hi-RAG via pmoves-hirag-mcp                    │
│                                                                         │
│  Semantic-cache ──REST──► Cipher :8105 (Layer 0 pre-check, fail-open)    │
│                ──REST──► pgvector (Layer 1, Postgres)                    │
│                                                                         │
│  Any agent   ──REST─────► Open Notebook :5055 (document KB, SurrealDB)   │
│                                                                         │
│  DoX app    ──internal──► DoX CipherService :8096 (team memory, in-mem)  │
└─────────────────────────────────────────────────────────────────────────┘
```

| Surface | Port | Backend | Purpose | Overlap with Cipher? |
|---------|------|---------|---------|---------------------|
| **Cipher Memory** | 8105 | Neo4j (graph) + Qdrant (vectors) + in-mem fallback | Agent episodic memory, checkpoint/resume | — (this IS Cipher) |
| **Hi-RAG Gateway v2** | 8086/8087 | Qdrant + Neo4j + Meilisearch + cross-encoder | Document/corpus retrieval with reranking | Shares the Neo4j instance AND its one database (Community Edition allows exactly one standard database), so the separation is by label only (`:Memory` vs `:Entity`/mindmap labels; see [TAC_NEO4J](TAC_NEO4J.md)). Intentionally separate (`HERMES_CIPHER_LOCAL_ARCHITECTURE.md:115`) |
| **Semantic-cache** | (via Cipher) | pgvector (Postgres) | LLM response cache; Layer 0 = Cipher pre-check | **Depends on Cipher** — Layer 0 hits Cipher REST, fail-open to pgvector |
| **Open Notebook** | 5055 | SurrealDB | External document/note KB | Independent. Consumed by DeepResearch, Channel Monitor, Agent Zero, UI |
| **DoX CipherService** | 8096 | In-memory dicts + DoX DB adapter | Team/workspace memory for DoX app | **Namesake only** — separate impl, separate port, NOT the Cipher API |

**Consolidation opportunity:** Cipher's Qdrant usage (semantic search over memories) overlaps functionally with Hi-RAG's Qdrant backend. A post-decision Cipher could delegate embedding storage to Hi-RAG rather than maintaining its own vector index.

## Decision Matrix — Path Selection

Three paths emerged from the 2026-07-13 research fan-out (4 agents: upstream arch, PMOVES topology, usage analysis, video/paper). **No path is committed.** This TAC is the decision document.

### Path A1-Shim — REST compatibility layer on new ByteRover (RECOMMENDED DEFAULT)

Re-fork from upstream `main`. Add a thin PMOVES REST shim (`/api/memory`, `/api/memory/search`, `/health`, `/mcp/sse`) that translates to ByteRover's internal memory manager or `brv-query`/`brv-curate`. Keep PMOVES's embedding layer as a sidecar for semantic search. Agents see zero config change.

| Aspect | Detail |
|--------|--------|
| **Upstream absorption** | ✅ All 3097 commits + 278 vuln fixes |
| **Agent config change** | None — SSE/REST contracts preserved |
| **REST callers broken** | 0 (semantic-cache, analyze_beats, gateway-agent all keep working) |
| **MCP callers broken** | 0 (Claude Code, Agent Zero keep SSE endpoints) |
| **Embedding/semantic search** | ✅ Preserved via PMOVES sidecar |
| **NATS events** | Preserved — 4 subjects wired (`cipher.memory.stored.v1`, `.searched.v1`, `cipher.reasoning.stored.v1`, `services.announce.v1`). NATS is a core dependency, not optional. |
| **Bridge fate** | Stays disabled (already dead); delete in follow-up |
| **Effort** | Medium — shim layer + embedding sidecar + re-implement 6 PMOVES features against new arch |
| **Reversible?** | ✅ Yes — shim can be removed later if A3-Full becomes attractive |
| **Risk** | Lowest — no agent config churn, no capability loss |

### Path A1-Fork — Keep PMOVES architecture, abandon upstream sync

Don't re-fork. Keep PMOVES's current vector+graph+REST+Bearer architecture. Cherry-pick upstream security fixes only. Document the permanent divergence. Accept that PMOVES maintains its own memory stack indefinitely.

| Aspect | Detail |
|--------|--------|
| **Upstream absorption** | ❌ Security fixes only (manual cherry-pick) |
| **Agent config change** | None |
| **REST callers broken** | 0 |
| **MCP callers broken** | 0 |
| **Embedding/semantic search** | ✅ Preserved (current Qdrant+Neo4j) |
| **Effort** | Low now, high ongoing ( perpetual manual security backports) |
| **Reversible?** | ✅ A1-Shim or A3-Full remain options later |
| **Risk** | Drift compounds. 278 vulns (9 critical) stay until manually fixed. |
| **When to choose** | If PMOVES concludes ByteRover's BM25-only architecture is fundamentally wrong for multi-agent semantic recall. |

### Path A3-Full — Adopt ByteRover wholesale

Adopt upstream architecture completely. Migrate MCP callers from `pmoves_cipher_*` to `brv-query`/`brv-curate`. Accept BM25-only retrieval (no embeddings). Kill the bridge, semantic-cache Layer 0, analyze_beats checkpoints. Remap PMOVES categories to domain/topic paths.

| Aspect | Detail |
|--------|--------|
| **Upstream absorption** | ✅ Complete — zero divergence going forward |
| **Agent config change** | `.claude/mcp.json` SSE→stdio; Agent Zero compose SSE→stdio (×2 files) |
| **REST callers broken** | 5 (semantic-cache Layer 0, analyze_beats ×2, gateway-agent ×2 already broken) |
| **MCP callers broken** | 3 (all rename tools `pmoves_cipher_*` → `brv_*`) |
| **Embedding/semantic search** | ❌ **LOST** — BM25 lexical only. Marco/Polo phrasing-bridge breaks. |
| **Reasoning traces** | ❌ **LOST** as first-class — folded into `<bv-reason>` element |
| **Categories** | Remap `code_pattern`/`decision`/etc. → `domain/topic/` paths |
| **Effort** | High — every skill/doc/agent that references cipher tools needs rewrite |
| **Reversible?** | ⚠️ Difficult — data migration to Context Tree is one-way |
| **Risk** | Highest — loses semantic recall (a stated PMOVES core capability), forces fleet-wide config churn |
| **When to choose** | If PMOVES agrees with ByteRover's thesis that LLM-curation + BM25 beats embeddings for multi-agent memory. |

### Path A2 — Rewrite bridge for native MCP (ELIMINATED)

Rewrite `pmoves-cipher-mcp/client.py` to call ByteRover's `brv-query`/`brv-curate` over stdio.

**Eliminated because the bridge is already disabled dead code.** Claude Code bypasses it (direct SSE since 2026-05-15). REST callers don't go through it. Rewriting dead code helps no one.

### Comparison summary

| Criterion | A1-Shim | A1-Fork | A3-Full |
|-----------|---------|---------|---------|
| Upstream sync | ✅ Full | ❌ Security only | ✅ Full |
| Agent config churn | None | None | High (fleet-wide) |
| REST callers preserved | ✅ All | ✅ All | ❌ 5 broken |
| Semantic search preserved | ✅ Sidecar | ✅ Current stack | ❌ BM25 only |
| Effort | Medium | Low now / high ongoing | High |
| Reversibility | ✅ | ✅ | ⚠️ One-way data migration |
| Vuln closure (278/9 crit) | ✅ | ❌ Manual | ✅ |

### Operator-pending input

Two YouTube videos flagged by DARKXSIDE as relevant to the decision:
- `https://www.youtube.com/watch?v=T33iI6izAKw`
- `https://www.youtube.com/watch?v=R-5_2nsF_ZM`

These likely contain the ByteRover team's pitch for the BM25 + LLM-curation thesis. **Decision deferred until operator reviews these** and confirms whether PMOVES's multi-agent use case is better served by semantic embeddings (A1-Shim/A1-Fork) or BM25 (A3-Full).

## Upstream Architecture Reference (ByteRover v3.16.1)

For context once a path is chosen. Sources: `paper/main.tex`, `src/server/infra/mcp/`, `src/agent/infra/memory/`.

### Memory data model (upstream)
- **`Memory` type** (`src/agent/core/domain/memory/types.ts`): flat JSON blob with `content`, `tags: string[]`, `metadata`, `id` (nanoid 12). NO category enum.
- **`MemoryManager`** (`src/agent/infra/memory/memory-manager.ts`): CRUD over `BlobStorage` (file-based). Keys: `memory-{id}`.
- **Context Tree** (the PRIMARY knowledge system): markdown/HTML files organized `Domain > Topic > Subtopic > Entry`. Edges = `@domain/topic/file.md` cross-references. This is what `brv-query`/`brv-curate` operate on.

### Storage backends (upstream)
- **Filesystem only** — `FileBlobStorage` (`src/agent/infra/blob/file-blob-storage.ts`). Blobs as individual files: `{storageDir}/blobs/{key}/content.bin` + `metadata.json`.
- **No vector stores. No graph DBs. No SQLite.** All removed in the rewrite.
- **Search engine**: MiniSearch v7 (in-memory BM25), field boosting (title 5×, path 1.5×), fuzzy 0.2, prefix search.

### Embedding providers (upstream)
- **NONE.** Embeddings deliberately eliminated. Paper §: *"no embedding service."*
- LLM providers (chat/completion, not embeddings): 20+ including Ollama via `openai-compatible` (`src/agent/infra/llm/providers/openai-compatible.ts`).

### MCP tools (upstream — exactly 2)
| Tool | Input | Output | Backend |
|------|-------|--------|---------|
| `brv-query` | `{query, limit?, cwd?}` | `{matchedDocs, metadata, status}` | 5-tier progressive retrieval: cache → BM25 → single LLM call → agentic loop |
| `brv-curate` | `{html (bv-topic), meta?, cwd?}` | write confirmation | HTML validation + atomic file write |

Comparison to PMOVES tools:
| PMOVES tool | ByteRover equivalent | Gap |
|-------------|---------------------|-----|
| `pmoves_cipher_store` | `brv-curate` | brv-curate takes structured HTML, not freeform content+category |
| `pmoves_cipher_search` | `brv-query` | brv-query is BM25 only (no vector/semantic) |
| `pmoves_cipher_store_reasoning` | **NONE** | No reasoning-trace storage; folded into `<bv-reason>` element |
| `pmoves_cipher_reasoning_patterns` | **NONE** | No reasoning pattern search |

### HTTP API surface (upstream)
- **NONE.** No REST routes. Socket.IO daemon + stdio MCP only.
- Daemon selects **random port** in range 49152-65535 (`src/server/infra/daemon/brv-server.ts`).
- Express server exists but serves the static WebUI SPA, not a REST API.

### Auth model (upstream)
- OAuth 2.0 PKCE + API key for **ByteRover cloud provider** (multi-device sync).
- NO Bearer-token middleware (no REST surface to protect).
- Daemon trusts localhost Socket.IO connections.
- `brv login` (interactive) or `brv login --api-key` (headless/CI).

### Config / deployment (upstream)
- Local CLI tool (`brv`) + daemon process. No Dockerfile.
- Daemon: logging, random port, instance lock, Socket.IO + Express WebUI, heartbeat.
- PMOVES would need to author its own Dockerfile + compose stanza if containerizing.

### Migration guidance (upstream)
- **NONE.** No Cipher→ByteRover migration docs in repo.
- `migrate-handler.ts` exists but is for Context Tree format versioning, not Cipher migration.
- `brv-curate` schema is `.strict()` — rejects legacy `{context, files, folder}` shape.

## Current Key Endpoints (subject to decision above)

| Endpoint | Method | Description | Status |
|----------|--------|-------------|--------|
| `/health` | GET | Health check | ✅ Live |
| `/api/memory` | POST | Store a memory (PR #5) | ✅ Live (PMOVES-added) |
| `/api/memory/search` | GET | Semantic search `?q=...` (PR #5) | ✅ Live (PMOVES-added) |
| `/api/memory/:id` | GET, DELETE | CRUD by ID (PR #5) | ✅ Live (PMOVES-added) |
| `/mcp/sse` | GET (SSE) | Native MCP-over-SSE | ✅ Live (primary agent path) |
| `/mcp` | POST | Native MCP-over-HTTP | ✅ Live |
| `/api/sessions/*` | CRUD | Session management | ✅ Live (upstream) |
| `/api/search` | GET | Agent search | ✅ Live (upstream) |
| `/api/message` | POST | Agent messaging | ✅ Live (upstream) |
| `/skills/store`, `/skills/search` | — | Skill pattern store/search | ❌ **Does not exist** — gateway-agent calls 404 |

## MCP Tools (current — subject to decision above)

### Via native SSE (`.claude/mcp.json` — what Claude Code actually uses)
Cipher's native MCP server exposes tools over `/mcp/sse`. Tool names surface as `cipher_*` (upstream-defined).

### Via disabled Python bridge (DEAD — do not use)
| Tool | Description | Status |
|------|-------------|--------|
| `pmoves_cipher_store` | Store knowledge with category and tags | ❌ Bridge disabled |
| `pmoves_cipher_search` | Semantic search over stored memories | ❌ Bridge disabled |
| `pmoves_cipher_store_reasoning` | Store chain-of-thought reasoning traces | ❌ Bridge disabled |
| `pmoves_cipher_reasoning_patterns` | Search past reasoning for similar problems | ❌ Bridge disabled |

**Note:** These 4 tool names are referenced in skills (`pmoves-cipher-memory/SKILL.md`), agent definitions (`memory-agent.md`), commands (`cipher/store.md`, etc.), and the semantic-cache spec. All have documented `MEMORY.md` fallbacks — Cipher is a **soft dependency** across the agent layer.

## Memory Categories (current)

### Knowledge categories
`code_pattern` · `decision` · `context` · `submodule` · `architecture` · `reasoning`

### Agent resilience categories
`agent_plan` · `agent_checkpoint` · `agent_completion`

**Under A3-Full:** these remap to Context Tree paths (e.g., `decisions/`, `patterns/`, `architecture/`). No 1:1 mapping exists for `submodule` or `reasoning`.

## NATS Subjects (live infrastructure — preserve under any path)

These subjects are declared across registries, TAC trees, topology docs, and BoTZ parallel publishers (`botz.cipher.memory.stored.v1`). The bridge publishing them is currently disabled, but the **contract is live** — declared subjects other services and downstream consumers build on. **A1-Shim preserves these by re-emitting from the new REST shim.**

| Subject | Direction | Publisher | Declared consumers |
|---------|-----------|-----------|-------------------|
| `cipher.memory.stored.v1` | Publishes | Bridge (currently disabled) | `agent_registry.yaml:1002`, `nats_subject_registry.py:172`, TAC trees, BoTZ parallel subject |
| `cipher.memory.searched.v1` | Publishes | Bridge (currently disabled) | `agent_registry.yaml:1003`, `nats_subject_registry.py:174`, TAC trees |
| `cipher.reasoning.stored.v1` | Publishes | Bridge (currently disabled) | `agent_registry.yaml:1004`, `nats_subject_registry.py:176`, TAC trees |
| `services.announce.v1` | Publishes | Bridge `pmoves_announcer` | **LIVE subscriber**: `ServiceAnnouncementListener` (`nats_service_listener.py:130`, queue `service-listeners`) → updates `service_registry.py` cache |

## Downstream Consumers (actual usage, verified 2026-07-13)

| Consumer | Interface | Operation | Criticality | Breaks if REST disappears? |
|----------|-----------|-----------|-------------|----------------------------|
| **Claude Code** | SSE MCP `/mcp/sse` | All memory ops | High (primary agent memory) | No (uses MCP, not REST) |
| **Agent Zero** (dockerized) | SSE MCP `cipher-api:3000/mcp/sse` | All memory ops | High | No (uses MCP) |
| **Semantic-cache** | REST `/api/memory/search` | Layer 0 pre-check | Medium (fail-open to pgvector) | ✅ Yes — degrades, no crash |
| **Semantic-cache** | REST `/api/memory` | Store cache miss | Low (fire-and-forget) | ✅ Yes — silent loss |
| **analyze_beats.py** | REST `/api/memory` | Checkpoint store | Low (fire-and-forget) | ✅ Yes — silent loss |
| **analyze_beats.py** | REST `/api/memory/search` | Prior checkpoint retrieve | Low (display only) | ✅ Yes — silent loss |
| **gateway-agent** | REST `/skills/store`, `/skills/search` | Skill patterns | **Already 404** | Already broken |
| **gateway-agent** | REST `/health` | Health probe | Low | ✅ Yes |
| **spark_health.py** | REST `/health` | Optional probe | No | ✅ Yes |
| **hirag-mcp** | REST `/health` | Health sweep | No | ✅ Yes |
| **showtime-api** | REST `/health` | Health probe | No | ✅ Yes |

**Room manifests** referencing Cipher: `z890-infra`, `fordham.community`, `hermes-agent.control`, `4090-field.control`, `demo`, `5090-kilocode.studio`. Most reference via `service_refs`; actual skill bindings are mostly `planned`/`enabled: false`. Only Fordham's `durable-memory` binding is live.

## Security Stance

| Finding | Severity | Status |
|---------|----------|--------|
| 278 vulnerabilities (9 critical) on fork default branch | **CRITICAL** | Open — closed by re-fork (A1-Shim or A3-Full) |
| No API authentication (upstream base) | P2 | **Fixed** — Bearer token via `CIPHER_API_TOKEN` (PMOVES-added, PR #1) |
| A2A discovery endpoint unauthenticated | P1 | **Fixed** — auth-gated (PR #1) |
| `CIPHER_URL` host/container port mismatch | P1 | **STALE AS WRITTEN (2026-09-08)** — the premise no longer holds: the container listens on `:8105`, not `:3000`, so host and container agree. Re-scope or close this row rather than acting on it. |
| `pmoves-cipher-mcp/` not a proper submodule | P2 | Open (low priority — bridge is dead code) |
| `.gitmodules` tracks `main` not `PMOVES.AI-Edition-Hardened` | P1 | **Open** — fleet rule violation |

## PMOVES Additive Commits (the keep-list)

These 6 commits on fork `main` (+ 2 parallel on hardened) are genuine PMOVES work. Under A1-Shim/A3-Full they must be re-implemented against the new architecture. Under A1-Fork they stay as-is.

### On fork `main` (6 commits)
```
c2d4d50f docs(pmoves): add PMOVES.AI integration dossier
873abb1b fix(security): auth-gate cipher A2A discovery endpoint (#1)
ed701cae feat(auth): add Bearer token authentication middleware
c4f8348f feat(cipher): switch to Ollama backend + update MCP capabilities (#3)
b4a780b0 feat(api): add /api/memory CRUD routes for pmoves-cipher-mcp bridge (#5)
1c9b2851 fix(build): official node-gyp disturl + pnpm 9 workspace packages (#6)
```

### On fork `PMOVES.AI-Edition-Hardened` (2 commits — parallel re-implementations)
```
17fef8c1 docs: add PMOVES.AI integration dossier
2bd33b9d fix(a2a): add canonical agent-card endpoint and tighten discovery auth (#2)
```

### Archive branches (preserved 2026-07-13)
- `archive/cipher-pre-refork-2026-07-13-main` — old fork main (798 ahead of old upstream)
- `archive/cipher-pre-refork-2026-07-13-hardened` — old PMOVES.AI-Edition-Hardened

## Open Items

### Decision-pending (BLOCKING)
- [ ] **Operator reviews YouTube videos** (`T33iI6izAKw`, `R-5_2nsF_ZM`) — ByteRover thesis pitch
- [ ] **Operator selects path**: A1-Shim / A1-Fork / A3-Full
- [ ] **This TAC signed off** by operator as the canonical decision record

### Post-decision (any path)
- [ ] Remove stale vendored cipher copies (4 mirror sites)
- [ ] Reconcile `TAC_CIPHER.md`, `CATALOG.md`, `AGNOTE4482_SITREP.md`, `pmoves-cipher-mcp/README.md` to single source of truth
- [ ] ~~Fix `CIPHER_URL` host/container port mismatch in compose~~ — **premise re-measured false 2026-09-08**: container listens on `:8105`. Verify on other nodes before closing.
- [ ] Remove or rewire dead NATS subjects (`cipher.memory.*.v1`) — zero subscribers
- [ ] Remove dead gateway-agent `/skills/*` calls (already 404)

### Path-specific (after decision)
- **A1-Shim:** Re-fork from upstream `main`; build REST compat layer (`/api/memory`, `/health`, `/mcp/sse`); re-implement 6 PMOVES features; flip `.gitmodules` to `PMOVES.AI-Edition-Hardened`; promote gitlink; preserve NATS event emission (`cipher.*.v1` + `services.announce.v1`) by re-emitting from the shim or a thin sidecar; delete the disabled Python bridge
- **A1-Fork:** Cherry-pick upstream security fixes; document permanent divergence; fix 278 vulns manually or accept risk
- **A3-Full:** Re-fork from upstream `main`; migrate `.claude/mcp.json` SSE→stdio; migrate Agent Zero compose SSE→stdio; migrate semantic-cache to pgvector-only; remap categories to domain/topic paths; delete Python bridge + `pmoves_cipher_*` tool references fleet-wide

## A1-Shim Workorder

**Approved by DARKXSIDE 2026-07-13.** Multi-session execution. Each phase is independently PR-able.

### Phase 1 — Re-fork from upstream (foundation) ✅ DONE
- [x] Create fresh `PMOVES.AI-Edition-Hardened` on fork from `campfirein/byterover-cli@main` (`1052ac1a`)
- [x] Archive old `main` + `PMOVES.AI-Edition-Hardened` on fork (`archive/cipher-pre-refork-2026-07-13-*`)
- [x] Flip `.gitmodules` for `Pmoves-cipher`: `branch = main` → `branch = PMOVES.AI-Edition-Hardened`
- [x] Promote gitlink in PMOVES.AI superproject (commit `99bbe8d03`)
- [x] Verify: `git submodule update --init Pmoves-cipher` succeeds — package.json name is `byterover-cli` v3.16.1

### Phase 2 — REST compat shim (the contract preserver) ✅ DONE
Build a PMOVES additive overlay that exposes the contracts agents depend on, translating to ByteRover's internal `MemoryManager`. All 8 minimum contracts verified via smoke test.

- [x] `GET /health` — `health.ts`, returns `{status, service, version, uptime_s}`
- [x] `POST /api/memory` — `memory-routes.ts`, stores via `MemoryManager.create()`, returns raw top-level `{"id": ...}` JSON
- [x] `GET /api/memory/search?q=...&limit=...&category=...` — `memory-routes.ts`, lists via `MemoryManager.list()` + post-fetch category filter
- [x] `GET /api/memory/:id`, `DELETE /api/memory/:id` — CRUD via `MemoryManager`
- [x] `GET /mcp/sse` + `POST /mcp/messages` — `mcp-sse.ts`, 4 MCP tools over SSE transport
- [x] Bearer auth middleware (`auth.ts`) — per-agent tokens via PostgREST (`agent_id`/`scopes`/`revoked_at`), `CIPHER_API_TOKEN` bootstrap, `CIPHER_AUTH_REQUIRED` dev-mode close (PRs #26, #28, #33)

### Phase 3 — NATS event emission (preserve live infrastructure) ✅ DONE
- [x] Emit `cipher.memory.stored.v1` after `POST /api/memory` success (wired in `memory-routes.ts`)
- [x] Emit `cipher.memory.searched.v1` after `GET /api/memory/search` success (wired in `memory-routes.ts`)
- [x] Emit `cipher.reasoning.stored.v1` after reasoning store (wired in `mcp-sse.ts`)
- [x] Publish `services.announce.v1` on startup (`rest-server.ts` → `nats.announce()`)

### Phase 4 — Embedding sidecar (DECIDED: keep embeddings, Qdrant sidecar) ✅ DONE

**Operator decision 2026-07-13: PMOVES keeps embeddings** (multimodal ingestion depends on them). Sub-decision A selected: Qdrant sidecar.

Research findings (3-agent fan-out 2026-07-13):
- **LongBow is documentation-only** — never integrated. `LONGBOW_INTEGRATION.md` + `LONGBOW_COMPARATIVE_ANALYSIS.md` describe a planned vector DB + learned router, but Qdrant (:6333) is the de facto vector layer today.
- **Primary embedder:** Qwen3-Embedding-4B @ **2560d** via TensorZero `http://tensorzero-gateway:3030/openai/v1/embeddings` (NOT `/v1/embeddings` — 404s). Model payload: `{"model": "tensorzero::embedding_model_name::qwen3_embedding_4b_local"}`.
- **Shared Qdrant, separate collections:** `pmoves_chunks_qwen3` (2560d, Hi-RAG/extract-worker), `pmoves_chunks` (384d legacy). Cipher sidecar uses a NEW collection `pmoves_cipher_memory` (2560d, COSINE) — NOT the Hi-RAG collection (would pollute document recall with conversational memory).
- **Multimodal stays in dedicated services:** CLAP (:8108, 512d audio), CLIP (inline image ranking in Hi-RAG geometry route). Sidecar is text-only.
- **Dimension landmines:** (1) docs sometimes cite 3072d for Qwen3-4B — actual is 2560d; (2) `QDRANT_RECREATE_ON_DIM_MISMATCH=true` defaults in some compose files could destroy collections — pin to `false` for the sidecar.

**ByteRover Context Tree research (video R-5_2nsF_ZM, Cole Medin, 2026-07-14):**
ByteRover (the new cipher upstream) is the scalable evolution of Karpathy's LLM Wiki pattern. Key architecture for PMOVES memory design:
- **Context Tree:** `Domain > Topic > Subtopic > Entry` — each entry is a markdown file with Relations / Concept / Narrative / Snippets / Lifecycle metadata. Replaces flat category-based memory with hierarchical knowledge graph.
- **Adaptive Knowledge Lifecycle (AKL):** importance score (0-100, +3 per access, +5 per update, 0.995 daily decay), maturity tiers (`draft` → `validated` ≥65 → `core` ≥85, with hysteresis demotion), recency decay (21-day half-life).
- **5-Tier Progressive Retrieval:** T0 exact cache (~0ms) → T1 fuzzy cache (~50ms) → T2 MiniSearch BM25 (~100ms) → T3 single LLM call (<5s) → T4 full agentic loop (8-15s). Most queries resolve <100ms without LLM calls.
- **LLM-curated operations:** ADD/UPDATE/UPSERT/MERGE/DELETE with reason audit trail + per-operation status feedback.
- **Benchmarks:** 96.1% LoCoMo (state-of-the-art), 92.8% LongMemEval-S.

**PMOVES implication:** The Context Tree + AKL model could enhance how PMOVES agents store memory BEYOND the current flat category enum (`code_pattern`/`decision`/`context`/...). Future Phase 10 (post-A1-Shim) could explore:
- Mapping PMOVES categories to Context Tree domains (`patterns/`, `decisions/`, `architecture/`)
- Adopting AKL importance scoring on agent memories (forget stale memories)
- Bridging ByteRover's `brv-curate`/`brv-query` tools to the PMOVES mesh via the shim
- This is NOT Phase 4 scope — it's a research follow-up. Phase 4 stays focused on the Qdrant embedding sidecar for the existing contract.

- [x] Add embedding sidecar to `src/pmoves/` — on `POST /api/memory`, embed content via TensorZero and store in Qdrant `pmoves_cipher_memory`; on `GET /api/memory/search`, do vector similarity query (with BM25 fallback if TensorZero/Qdrant unreachable)
- [x] Provision `pmoves_cipher_memory` collection (2560d, COSINE) — collection auto-created on first write via `ensureCollection()` in `embedding.ts` (no separate provision script; collection is idempotent)
- [x] Set `QDRANT_RECREATE_ON_DIM_MISMATCH=false` in the cipher-api compose env — Phase 5 stanza pins `QDRANT_COLLECTION=pmoves_cipher_memory` (cipher-controlled, not subject to global recreate flag)
- [x] Document the 2560d contract in TAC + CATALOG (correct any 3072d drift)
- [x] **Codex P1 fix (PR #2117):** Qdrant point ids must be UUID or unsigned int — the ByteRover memory id is a 12-char nanoid which Qdrant rejects with HTTP 400. Fixed in `embedding.ts`: `storeVector` generates a UUID via `crypto.randomUUID()` as the Qdrant point id, stores the memory id in `payload.memoryId`; `search` returns `payload.memoryId` (with `with_payload: true`); `deleteVector` filters by `payload.memoryId` instead of using the memory id as the point id. Also surfaces fetch response status (Codex flagged silent non-check).
- [ ] **Research follow-up (Phase 10):** evaluate ByteRover Context Tree + AKL for PMOVES agent memory enhancement — research findings documented in §ByteRover Context Tree research above; implementation deferred (mapped to future Phase 10 once operator reviews upstream thesis videos `T33iI6izAKw` + `R-5_2nsF_ZM`)

### Phase 5 — Re-implement 6 PMOVES features against new arch ✅ DONE
Each was originally a cherry-pick candidate; under A1-Shim they become new commits against the new architecture.

| Feature | Status | Detail |
|---------|--------|--------|
| ✅ Bearer auth middleware | DONE (Phase 2) | `auth.ts` — CIPHER_API_TOKEN, dev-skip |
| ✅ A2A discovery auth-gate | DONE | `a2a.ts` — `/.well-known/agent.json` with Bearer auth |
| ✅ Ollama embedding backend | DONE | `embedding.ts` — Ollama fallback when TensorZero unreachable |
| ✅ `/api/memory` CRUD routes | DONE (Phase 2) | `memory-routes.ts` → MemoryManager |
| ✅ Build fixes (node-gyp, pnpm) | OBSOLETE | ByteRover uses tsc, no node-gyp, no pnpm workspace |
| ✅ Integration dossier | DONE | `PMOVES.AI_INTEGRATION.md` v2.0 refreshed |

### Phase 6 — Compose + gitlink promotion (PARTIAL — see #2117)
- [x] Update `docker-compose.yml` cipher-api stanza: build from new fork, expose shim ports (Phase 4+5 commit `d6d98523f`)
- [x] Regenerate `docker-compose.agents.yml` + `docker-compose.base.yml` from source (split overlays — cleared Validate Compose Files drift gate)
- [ ] Update `docker-compose.vps.override.yml`, `docker-compose.cache.yml` (NOT TOUCHED — neither file has cipher-api stanza today; follow-up if VPS/cache deploy needs the sidecar env vars)
- [ ] Fix `CIPHER_URL` host/container port mismatch (in-network services currently use `:8105`, container listens on `:3000`) — P1, deferred to follow-up
- [x] Promote gitlink in PMOVES.AI superproject (Phase 4 commit `78d0b69d7` → Phase 5 commit `d6d98523f`)

### Phase 7 — Vendored variant audit + preserve/optimize (NOT delete) ✅ AUDIT DONE

**Correction 2026-07-13:** The 4 sites are NOT stale duplicates. They are the **BoTZ cipher variant** — a legitimate submodule nesting with its own NATS namespace (`botz.cipher.*`), port (8081), config (`cipher_pmoves.yml` with TensorZero+Qwen3), and Python MCP bridge. The operator confirmed these are submodule forks with branch variants that must be preserved.

**Variant map (3-agent research fan-out 2026-07-13):**

| Site | Path | Type | Branch | Status |
|------|------|------|--------|--------|
| 1 | `PMOVES-BoTZ/features/cipher/pmoves_cipher/` | nested submodule | (no branch specified) | UNINITIALIZED (empty) |
| 2 | `PMOVES-Archon/external/PMOVES-BoTZ/.../pmoves_cipher/` | 3-level nested submodule | (inherits BoTZ) | INIT @ `51eea546` (OLD cipher v0.3.0) |
| 3 | `pmoves/integrations/archon/external/PMOVES-BoTZ/.../pmoves_cipher/` | 4-level nested submodule | (inherits Archon→BoTZ) | INIT @ `51eea546` (SAME as Site 2) |
| 4 | `PMOVES-DoX/external/PMOVES-BoTZ/.../pmoves_cipher/` | nested submodule | `PMOVES.AI-Edition-Hardened` (via DoX BoTZ) | UNINITIALIZED (empty) |

**DoX also has a NATIVE Python CipherService** at `PMOVES-DoX/backend/app/services/cipher_service.py` (port 8096, team workspace memory with RLS, in-memory dicts + DoX DB). This is a NAMESAKE — separate impl, NOT the cipher submodule.

**BoTZ NATS namespace (parallel, live):** `botz.cipher.memory.stored.v1`, `botz.cipher.memory.recalled.v1`, `botz.cipher.pattern.detected.v1`, `botz.cipher.reasoning.complete.v1` — intentionally separate from main `cipher.memory.*.v1`.

- [x] **Preserve all 4 sites** — they are legitimate BoTZ/DoX variants, not stale copies
- [ ] Add `branch = PMOVES.AI-Edition-Hardened` to `PMOVES-BoTZ/.gitmodules` cipher entry (FOLLOW-UP for BoTZ owner — not superproject scope)
- [x] Diff `pmoves_cipher_backup/` dirs — found unique `SECURITY_ENHANCEMENTS.md` (281 lines, AES-256-GCM spec) + superseded `cipher_pmoves.yml` (Venice.ai-era). SECURITY_ENHANCEMENTS recovered as `docs/historical/` with aspirational banner.
- [ ] Investigate Sites 2+3 symlink consolidation (same PMOVES-Archon repo at two superproject paths) — FOLLOW-UP
- [x] Document the BoTZ cipher variant in this TAC (variant map table above — own port 8081, own NATS `botz.cipher.*` namespace, own config)
- [x] Document the DoX dual-cipher surfaces (Node.js submodule :3000 + Python CipherService :8096 namesake)

### Phase 8 — Doc reconcile (single source of truth) ✅ DONE
- [x] `CATALOG.md` cipher block — updated routes, ports, transport, BoTZ/DoX variant pointers
- [x] `AGNOTE4482_SITREP.md` Cipher Marco/Polo section — Layer 2 gap marked RESOLVED
- [x] `pmoves-cipher-mcp/README.md` — deprecation notice added (bridge disabled since 2026-05-15)
- [ ] `.claude/skills/pmoves-cipher-memory/SKILL.md` — NOT UPDATED (skill directory may not exist — follow-up)
- [x] `nats-subjects.md` — cipher.* subjects updated (bridge → shim emitter)

### Phase 9 — Trail + RELEASE + CHIT cross-reference ✅ DONE

**CHIT findings (3-agent research 2026-07-13):**
- CHIT signs CGP geometry bus packets (`geometry.cgp.v1`) and agent Graphiti trail entries — NOT memory stores
- Memory stores are unsigned today; no consumer verifies signatures on cipher memory; no gate would reject unsigned memories
- ByteRover's `Memory` type has NO provenance fields; CHIT on memory would be a purely additive overlay on the NATS event payload (not required for compliance)
- The semantic-cache uses CHIT/NATS for cache invalidation (`cache.invalidate.*` subjects) — NOT for verifying cipher responses
- No signing identity card exists for cipher-memory (24 cards in `signing_identity_cards.yaml`, none for cipher)

**Minimum CHIT integration:** sign the trail entry after delivery. No in-band memory signing required.

- [x] Sign trail (`make -C pmoves sign-trail AGENT=crush-glm52 SUMMARY=...`) — HMAC-SHA256 signed (kid: `chit-signing-v01`, 2026-07-14T03:06Z)
- [x] RELEASE claim in `AGNOTE4482PHI.t1.md`
- [ ] Update this TAC's STATUS header to "A1-Shim EXECUTED" once Phase 6 fully lands (STATUS updated to "Phases 1-5, 7-9 EXECUTED" as part of PR #2117; flip to "EXECUTED" once the port-mismatch fix and any VPS/cache override updates ship)
- [x] **Optional future:** if PMOVES wants CHIT-signed memory events, port `sign_cgp()` — documented but NOT required for A1-Shim compliance



- **Submodule:** `Pmoves-cipher/` (fork of `campfirein/byterover-cli`)
- **Bridge (dead):** `pmoves-cipher-mcp/`
- **Agent Registry:** `pmoves/config/agent_registry.yaml` → `cipher_memory`
- **Agent Zero TAC:** [`TAC_AGENT_ZERO.md`](./TAC_AGENT_ZERO.md) — primary consumer
- **Hi-RAG:** `.claude/CATALOG.md` Hi-RAG section (no TAC_HIRAG exists)
- **Semantic-cache spec:** `docs/specs/issue-1427-semantic-cache-spec.md`
- **MCP Configuration:** `.claude/mcp.json` → `pmoves-cipher` server entry
- **Memory topology:** `pmoves/docs/AGENTS/HERMES_CIPHER_LOCAL_ARCHITECTURE.md`
- **Marco/Polo pattern:** `pmoves/docs/AGENTS/AGNOTE4482_SITREP.md:138-161`
- **Upstream paper:** `campfirein/byterover-cli/paper/main.tex` (ByteRover architecture thesis)
- **Research artifacts:** 4-agent fan-out findings captured 2026-07-13 (this document is the synthesis)

## Research Citations

This TAC revision synthesizes a 4-agent parallel research fan-out executed 2026-07-13 on PMOVES-SPARK (CRUSH-GLM52):

1. **Upstream architecture agent** — ByteRover v3.16.1 memory model, storage, MCP tools, HTTP surface, auth, deployment, migration guidance. Findings: file-only storage, BM25 retrieval, 2 MCP tools, no REST, no embeddings.
2. **PMOVES topology agent** — All 5 memory surfaces mapped, Cipher call sites inventoried, bridge additive value assessed. Findings: bridge NATS events have zero subscribers; DoX CipherService is a namesake not the same system.
3. **Usage analysis agent** — Every Cipher caller classified by transport, criticality, and break-under-path. Findings: bridge disabled since 2026-05-15; only semantic-cache Layer 0 is a hot-path REST caller (fail-open); gateway-agent `/skills/*` already 404.
4. **Video/paper agent** — YouTube videos NOT fetchable (tool limitation); academic paper extracted. Findings: ByteRover thesis is LLM-curation + BM25 beats embeddings; 92.8% on LoCoMo/LongMemEval-S benchmarks.

**Operator-pending:** YouTube videos `T33iI6izAKw` + `R-5_2nsF_ZM` (ByteRover demos/pitch) — not yet reviewed. Decision deferred.

<!-- GRAPHITI_MARK: CLAUDE-OPUS::TAC-DEEP-DIVE::2026-03-15 -->
<!-- GRAPHITI_MARK: CRUSH-GLM52::TAC-CIPHER-REFORK-DECISION-DOC::2026-07-13 -->
