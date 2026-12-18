---
name: pmoves-chit-sign
description: Sign a CHIT trail payload, file the register rows through the register TOOLING (never hand-append), publish chit.signed.v1 via the live pmoves-nats-fleet MCP, and checkpoint to cipher. Use when committing CHIT-aware service changes or closing a claim.
disable-model-invocation: false
user-invocable: false
---

# pmoves-chit-sign

Composable procedural skill tying four LIVE surfaces together. Every leg has
measured, working tooling (validated 2026-12-11 from the crush harness on
knuckles — register targets, sign-trail HMAC, `chit_signed: true` NATS
publish, cipher MCP checkpoints). **Do not hand-append register rows**: the
register's anchored grammar (`- \`timestamp\` TYPE ...) is enforced by
`register_postdate_check.py`, the collision gate, and the sync readers; a
hand-written row in any other shape is silently skipped by all of them.

1. `make -C pmoves sign-trail` (or `/chit:sign-trail`) — CHIT signature emission
2. `make -C pmoves register-claim / register-release / register-note` — CLAIM / RELEASE / UPDATE / NOTE bookkeeping
3. `pmoves-nats-fleet` MCP `nats_publish` — `chit.signed.v1` (CHIT-aware subjects are signed by the canonical signer)
4. cipher MCP `session_save` — the session checkpoint (declare `agentId` per call)

## When to invoke

- Committing a change to a CHIT-aware service (see
  `pmoves/docs/audit/CHIT_INTEGRATION_STATUS.md`: Tokenism Simulator, Hi-RAG
  v2, Gateway, Consciousness, Evo Controller, A2UI NATS Bridge, AgentGym RL
  Coordinator)
- Closing out a claim that involved CHIT payload handling
- Anytime a PR description references `chit.signed.v1`

## Procedural steps

1. **Gather the payload.** PR number, commit SHA, branch, paths, one-line
   summary. No plaintext secrets — only references (paths, IDs).
2. **Sign.** Preferred: `make -C pmoves sign-trail AGENT=<agent_id>
   SUMMARY="..." PHASE="..."` (resolves `CHIT_PASSPHRASE` from the tier envs;
   degrades to unsigned-local when unset — expected in dev). Capture the
   artifact `pmoves/docs/logs/graphiti_signed_latest.json`: `sig.kid`,
   `sig.hmac`, `timestamp`.
3. **File register rows through the tooling.** Never hand-edit
   `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`:
   - claim a lane: `make -C pmoves register-claim OWNER='...' BRANCH=... TTL=72h ARGS='--scope-file=<file>'` (long prose via scope file: the command line re-parses)
   - release it: `make -C pmoves register-release OWNER='...' BRANCH=... ARGS='--scope-file=<file>'` (cite the PR/commit/run evidence)
   - inert notes: `make -C pmoves register-note OWNER='...' SCOPE='...'`
   - run each write on its own — the claim-collision-pre hook refuses any
     write it cannot certify. Rows are invisible fleet-wide until committed
     on a branch that merges to main (the tooling's own warning) — the lane
     owner commits the batch; a sibling verifies the union (zero deletions).
4. **ACK blocks.** A RELEASE closing production-validation work needs a
   signed ACK block (Delivery / Control / Memory + `GRAPHITI_MARK` comment)
   — the review lane enforces it (P1 precedent on #3506, #3537, #3544).
   These are still hand-appended (tooling gap, follow-up lane): keep them on
   a committed branch, cite the trail `sig.hmac`, and scope them to exactly
   what is signed for.
5. **Publish `chit.signed.v1`.** The fleet MCP is live (no longer gated on
   the old `pmoves-nats-mcp` plan). From an MCP-connected session (crush,
   claude with the roster), publish the structured body:
   ```json
   {
     "schema": "chit.signed.v1",
     "trail_id": "<agent>-<phase-slug>",
     "signature": {"alg": "HMAC-SHA256", "kid": "chit-signing-v01", "hmac": "<from graphiti_signed_latest.json>"},
     "signed_at": "<iso8601>",
     "artifact": {"pr": <n|null>, "commit": "<sha>", "branch": "<branch>", "paths": ["..."]},
     "agent": "<agent_id>",
     "tier": "<from CHIT_INTEGRATION_STATUS.md>",
     "summary": "..."
   }
   ```
   CHIT-aware subjects are signed by the canonical signer before publish
   (measured `chit_signed: true`; unsigned-local is marked in the response).
6. **Cross-reference the CHIT tier.** `pmoves/docs/audit/CHIT_INTEGRATION_STATUS.md`
   — include the tier in the NATS body; warn in the PR if a CHIT-aware
   service regressed to None.
7. **Checkpoint to cipher.** cipher MCP `session_save` with the declared
   `agentId` (per-call: the bearer does not carry it), summarizing the lane,
   decisions, and open follow-ups — the next session's `session_recall`
   cold-start.
8. **Living docs.** If the signed change touches a living-doc-tracked
   artifact, run `pmoves-living-docs-refresh` so the signature's freshness
   claim is real.

## Inputs expected at invocation time

- `agent_id` — your registry identity (e.g. `crush_glm52`); declare the
  cipher `agentId` separately per call
- `branch` — the working branch
- `pr_number` (optional) — when invoked mid-PR
- `paths[]` — files touched in this signing scope

## Outputs

- A signed CHIT trail entry (`graphiti_signed_latest.json`)
- Register rows filed through the tooling (anchored grammar, collision-gated)
- A published `chit.signed.v1` event (`chit_signed: true`)
- A cipher session checkpoint under your declared agentId

## Citations

- `.claude/commands/chit/sign-trail.md` — the slash command
- `pmoves/tools/register_append.py` — the register tooling (row kinds
  CLAIM / RELEASE / UPDATE; NOTE inert)
- `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md` — the Active Claim Register
- `pmoves/docs/audit/CHIT_INTEGRATION_STATUS.md` — service tier matrix
- `.claude/context/nats-subjects.md` — `chit.signed.v1` schema
- Sibling skills: `pmoves-mesh-preflight`, `pmoves-living-docs-refresh`,
  `pmoves-nats-subject-audit`, `pmoves-pair-review`
