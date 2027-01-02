# `.opencode/` — what OpenCode V2 reads in this repo

OpenCode **V2** (v2.6.5 measured on PMOVES-SPARK, 2026-12-21) reads this
directory by itself: no `--config` flag, no `OPENCODE_CONFIG`. V1 does not read
any of it, and the V1 `mcpServers` key is not read by V2
(https://opencode.ai/docs/mcp-servers).

| File | What it is | Owner |
|---|---|---|
| `opencode.jsonc` | the project config: `mcp.servers` (the PMOVES roster), `providers.tensorzero`, `model` | `mcp` is **generated** — `python pmoves/tools/mcp_config_generator.py --client opencode` (or `make -C pmoves mcp-config-bootstrap`); `providers` and `model` are hand-kept and survive regeneration (merge) |
| `agents/delivery.md` | Three-Body **Delivery** — edits code inside a claimed lane | with `.claude/agents/delivery-agent.md` |
| `agents/control.md` | Three-Body **Control** — read-only review; `edit` denied | with `.claude/agents/control-agent.md` |
| `agents/memory.md` | Three-Body **Memory** — Cipher / CHIT only; `edit` denied | with `.claude/agents/memory-agent.md` |

The file is strict JSON on purpose (`.jsonc` only signals that comments are
allowed): the generator reads and rewrites it with `json.loads`, and
`pmoves/tests/test_mcp_config_generator.py::test_tracked_opencode_jsonc_matches_the_generator`
fails if the committed `mcp` block drifts from the inventory.

Prose, measurements and open questions: `pmoves/docs/operations/OPENCODE_HARNESS.md`.

## Before anything else: the bootstrap check

```bash
make -C pmoves opencode-bootstrap-check
```

Read-only. Prints booleans and **names** — never a value — for: is the binary
V2; does a node identity resolve for this session (`opencode` harness); is a
per-agent cipher token present; which MCP servers the config names and does
each answer; is Archon's REST API answering real JSON; which provider the
config points at and does the TensorZero gateway answer; is the bound suit's
Ollama tag pulled; how many skills are discoverable and from which roots.
Exit `0` only when every required item is green (`1` findings, `3` could not
measure; `make` shows non-zero as `2`, so run
`python pmoves/tools/opencode_bootstrap_check.py` for the code).

A line reading `launcher NO MARKER` means the session did not come through
`opencode-pmoves`: it carries no bound identity and no token.

## How to start a session as the identity

```bash
deploy/provision/opencode-pmoves-spark.sh          # or: opencode-pmoves-spark after
                                                  # deploy/provision/install-opencode-pmoves-command.sh
```

The launcher binds `PMOVES-SPARK-OPENCODE` (`opencode_spark`, cipher id
`spark-opencode`) and the per-agent cipher token, then `exec opencode`. Run it
from a checkout that carries `pmoves/.env.local`: a git worktree does not, so
the check reports the token absent there until it is launched from one that
has it.

## Three-Body in OpenCode

| Body | `.claude/agents/` denies | `.opencode/agents/` carries | Mode |
|---|---|---|---|
| Delivery | `EnterPlanMode` | nothing — V2 has no plan-mode tool; Delivery is the body that writes | `all` |
| Control | `Write, Edit, EnterPlanMode` | `edit: "*": deny` — V2's `edit` action covers the edit, write and patch tools; no plan-mode tool exists | `subagent` |
| Memory | `Write, Edit, EnterPlanMode` | `edit: "*": deny` — same | `subagent` |

Each agent inherits the session's model (the suit pinned in `opencode.jsonc`)
and acts FOR the identity that spawned it. Two things are **not** carried, and
are open rather than silently dropped:

- the Claude `tools:` allowlists (V2 would need a default-deny plus an allow
  per tool name; a wrong name would cripple the body unnoticed);
- the damage-control hooks (raw `docker` / `tailscale` / `gh workflow` → Known
  Road). V2's surface for that is a plugin's `shell.create.before` hook — a
  PMOVES-owned plugin package, not yet written. Until then the root `AGENTS.md`
  Known Roads table is the contract.

## Claim, sign, release — an OpenCode session

Same register, same roads, same gates as every harness. Nothing here is
OpenCode-specific except that the bodies above are launched with the
`subagent` tool (`control`, `memory`) instead of Claude's `Agent` tool.

1. **Disclose first** (AGInT-CHIT-Humility): what you have (node, branch,
   worktree, identity), what you are missing (every red line of the bootstrap
   check), what you are about to do.
2. **CLAIM** a lane through the register tooling — never hand-append a row:
   ```bash
   make -C pmoves register-claim OWNER='PMOVES-SPARK-OPENCODE' BRANCH=<branch> TTL=72h ARGS='--scope-file=<file>'
   ```
   One owner per branch. Rows are invisible fleet-wide until committed on a
   branch that merges to main.
3. **WORK** inside the claimed scope. Delivery edits; Control reviews
   (`control` subagent); Memory recalls at cold start and checkpoints
   (`memory` subagent). `make -C pmoves opencode-bootstrap-check` before and after.
4. **SIGN** the trail:
   ```bash
   make -C pmoves sign-trail AGENT=spark-opencode SUMMARY="..." PHASE="..."
   ```
   Without `CHIT_PASSPHRASE` it emits **unsigned** — expected in dev; say so.
   For anything inert, file a note the same way:
   `make -C pmoves register-note OWNER='PMOVES-SPARK-OPENCODE' SCOPE='...'`.
   If the lane touched a CHIT-aware
   service, publish `chit.signed.v1` through the `pmoves-nats-fleet` MCP
   (`nats_publish`) and checkpoint through cipher with `agentId`
   (`spark-opencode`) — `.claude/skills/pmoves-chit-sign`.
5. **RELEASE** through the tooling, citing the PR / commit / run evidence:
   ```bash
   make -C pmoves register-release OWNER='PMOVES-SPARK-OPENCODE' BRANCH=<branch> ARGS='--scope-file=<file>'
   ```
   Where the lane touched production validation, add the Three-Body ACK block
   to `pmoves/docs/AGENTS/AGNOTE4482_SIGNOFF_CHECKLIST.md`
   (`[ACK: delivery] [ACK: control] [ACK: memory]`, scoped to what is signed).
6. **LAND through the closeout flow**: `pmoves/docs/operations/PR_CLOSEOUT.md`
   and `make -C pmoves pr-closeout-merge`. Never `gh pr merge`, never
   `gh pr review --approve` on a PMOVES PR (`gh` is the PR author).

## Skills

Nothing in this directory installs a skill. OpenCode V2 discovers the repo's
`.claude/skills` as *project compatibility* (https://opencode.ai/docs/skills).
The constellation's source is `skills/PMOVES-skills`; projecting it into
`.agents/skills` or `~/.config/opencode/skills` (the PMOVES-skills CLI's
`opencode` target) is a launcher step that belongs to the skills lane, not to
this config.
