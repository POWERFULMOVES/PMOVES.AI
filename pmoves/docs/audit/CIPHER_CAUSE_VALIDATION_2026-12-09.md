# Cipher Cause Validation & Plan Reconciliation — 2026-12-09

**Scope:** the operator asked (2026-12-09) that each measured cause of the
crush-vs-claude cipher asymmetry be brought up, validated against the cipher
docs, and reconciled with what the cipher plan docs and lanes actually
implemented. Lane: `fix/cipher-cause-reconciliation` (CRUSH-GLM52, Knuckles).

**Sources of truth:** `pmoves/docs/operations/CIPHER_AUTH_RUNBOOK.md` (auth
doctrine), `pmoves/docs/TAC/TAC_CIPHER_VILLAGE.md` (phase plan),
`pmoves/docs/audit/CIPHER_TOKEN_LANE_AUDIT_2026-09-17.md`,
`pmoves/docs/operations/CIPHER_TOKEN_STORE_RECOVERY_2026-10-22.md`, the
committed roster `origin/main:.claude/mcp.json`, and live probes on knuckles
2026-12-09.

---

## 1. The four causes, validated against the docs

| # | Measured cause (2026-11-29, knuckles) | Doc verdict | Validation |
|---|---|---|---|
| 1 | `CIPHER_API_TOKEN` absent from every generated env file (tier-*, `.env.generated`, `env.shared.generated` all len 0) | Runbook §6a: the manifest entry handles **propagation, not minting** — "a node whose bundle has no value still needs step 1" | **VALIDATED, refined**: not a funnel bug — a **minting omission** on knuckles. The value exists ad-hoc in three undocumented places (the container's create-time env, the operator's launch shell, the inline bearer in the local `.mcp.json` artifact) instead of the §2 road (env.shared → chit-export → funnel → tier files → `up-cipher` recreate). Every claude sibling that starts through the launcher therefore exports nothing, and the committed roster's bare `${CIPHER_API_TOKEN}` goes on the wire literally → 401. |
| 2 | Repo-root `.mcp.json` (gitignored, written by mcp-toolkit-connect) carries an inline frozen bearer + `type: sse` | Runbook §6/§6a: the launcher serves `git show origin/main:.claude/mcp.json` — **not** this file | **VALIDATED, refined**: the committed roster is exactly the doctrine (`type: http` at `.../8105/mcp`, bare `${CIPHER_API_TOKEN}` — verified on origin/main). The repo-root `.mcp.json` is a separate local artifact the claude launcher never reads; its inline token is drift-prone (no funnel refresh; first rotation orphans it) and currently masks cause 1 for whichever client does read it. Measured: inline token 200 on localhost both transports, 401 against the fleet URL. |
| 3 | Fleet entry `pmoves-cipher` → remote node 401 | Runbook §1: prefix-less tokens compare against **each node's own** `$CIPHER_API_TOKEN`; per-node values differ unless fleet-parity minted | **VALIDATED as by-design** (env-token mismatch across nodes, not the Supabase path — that path is for `cipher_`-prefixed per-agent tokens). The entry is permanently red on any node without cross-node value parity; cosmetic noise, not breakage. |
| 4 | Claude sessions hold launch-time stale errors; need manual `/mcp` → Reconnect | Runbook §6: "Claude Code surfaces no error for an MCP server it cannot reach; it simply offers no tools" + "Sessions must start through the launcher" | **VALIDATED** (B850's 2026-11-20 measurement). Crush reconnects at launch against the healthy server, so the same server state presents as working for crush and silently empty for a claude session that started during the bad window. |

**Chain for the claude siblings, end to end:** env.shared never minted (1) →
launcher exports nothing → committed roster's correct bare `${VAR}` sends the
literal → 401 → claude offers no cipher tools silently (4). The fleet entry
(3) adds a permanently-red distraction, and the local inline-token artifact
(2) makes the node look provisioned to probes that read the wrong file.

## 2. Plan-vs-implemented reconciliation (cipher village + token lanes)

| Planned (TAC_CIPHER_VILLAGE / kilo commands / audits) | Status | Evidence |
|---|---|---|
| Phase A — cipher stood up on SPARK | **DONE** 2026-07-28 | TAC status row |
| Phase B PR 1 — `agentId` parameter on all tools | **DONE, landed** | Live server requires `agentId` on every MCP call (all session probes carry it); runbook §4 documents the REST shape |
| Phase B PR 2 — per-agent tokens (table, mint, auth middleware, revoke) | **DONE + last mile in PR #3540** | `auth.ts` two-mode prefix branch is live (runbook §1); `mint_cipher_token.py`, `revoke_cipher_token.py`, `cipher_identity.py` exist; #3540 joins mint→bind without terminal transit (15/15 tests, verified locally at head 57fff4fa) |
| Phase B PR 2 revoke surface (lane audit "designed three times, implemented zero") | **DONE since the audit** | `revoke_cipher_token.py` + `make cipher-revoke-token` exist; #3540 narrows revocation to the just-minted uuid on failed bind |
| Phase B PR 3 — MCP catalog bridge (`pmoves_cipher_mcp_list/get`) | **NOT implemented** | Not among the live 10 MCP tools; kilo command `cipher-village-pr-3-mcp-catalog-bridge.md` remains a plan |
| Phase B PR 4 — session state / semantic cache tools | **NOT implemented** (infra exists: `pmoves/services/semantic-cache/`) | TAC §"Infrastructure already exists" still accurate; no cipher session-state tools live |
| PR 5 — Neo4j graph bridge | **plan only** (`.kilo/command/cipher-village-pr-5-neo4j-graph.md`) | |
| PR 6 — Hi-RAG bridge | **plan only** (`.kilo/command/cipher-village-pr-6-hirag-bridge.md`) | |
| Per-node provisioning road (runbook §2) | **DOCS DONE; knuckles never ran it** | This doc §1 cause 1 |
| SessionStart hook auth-posture probe | **was the runbook's own open follow-up; fixed in this lane** | `session-env-check.sh` now uses the §3 discriminating no-header probe (401=enforcing / 200=fail-open / 000=down) instead of the always-200 `/health` |

**Open cipher-adjacent PRs at reconciliation time:** #3540 (token provision,
verified locally here, merged by this lane), #3552 (sentinel node-health,
4090-scoped, 2 open threads — its author's), #3352 (spark-crush identity),
#3078 (fleet memory restore bundle).

## 3. Remedies

1. **Knuckles provisioning (operator-gated):** run runbook §2 steps 1-3 —
   `bootstrap_env.py --rotate CIPHER_API_TOKEN`, `chit-export` + `secrets-funnel`,
   `up-cipher` — so the value lives in the sanctioned road instead of the three
   ad-hoc places. Then, **in addition to §2** (never instead of it), the
   per-agent road: `make -C pmoves cipher-token-provision AGENT=<this node's
   cipher_agent_id>` once per identity declared for the node in
   `node-vocabulary.yaml` (on knuckles: `b850-claude`, `knuckles-kimi`), which
   also fixes the identity-carry gap (writes file under the agent, not
   `bootstrap`). It cannot supersede §2: the server's enforcing
   `CIPHER_API_TOKEN` is still read from the container's create-time env only,
   so a per-agent token does nothing for a server that was never put into
   enforcing mode. *(Corrected 2026-12-10 after the #3540 post-merge review;
   this line first read "Or supersede with".)*
2. **mcp-toolkit-connect inline-token emission** (follow-up lane): emit the
   doctrine form (`type: http` `/mcp` + env-resolved bearer) instead of inline
   tokens, regenerated on funnel runs.
3. **Fleet entry noise:** disable or annotate `pmoves-cipher` on nodes without
   cross-node token parity so it stops reading as "cipher broken".
4. **The hook probe: landed here** — every session now sees
   `Cipher: UP/enforcing` vs `UP/FAIL-OPEN` instead of a meaningless `UP`.

## 4. Provenance

- Lane claim, validation probes, and the live measurements are in the register
  (rows under `fix/cipher-cause-reconciliation`).
- Live probe commands: no-header `GET /mcp/sse` (401), token-bearing
  `POST /mcp` initialize (200), roster URL probes — all bounded, no token
  values printed.
