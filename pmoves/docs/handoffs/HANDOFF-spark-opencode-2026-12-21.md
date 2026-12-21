# Handoff: PMOVES-SPARK-OPENCODE, 2026-12-21

For a fresh session of this identity. Read this file, then the tail of the
register on branch `fix/secrets-jwt-promote-tier-overrides` (every NOTE by
this identity rides PR #3604). Measured facts only; unverified items say so.

## Identity and signing

- Identity `spark-opencode`, register form `PMOVES-SPARK-OPENCODE`, signing
  card `00000000-0000-4000-8000-000000000058`. Registration PR **#3588** is
  open (the gate for everything below).
- Real signature: `bash pmoves/scripts/with-env.sh make -C <worktree>/pmoves
  sign-trail AGENT=spark-opencode PHASE=<phase> SUMMARY='...'` yields
  `kid: chit-signing-v01`. Without the loader it is unsigned-local.
- NATS publish of `chit.signed.v1` fails from the host (broker name resolves
  only in-container): use the docker-based `nats-pub` road or an
  MCP-connected session.
- **Cipher: this identity has no per-agent token**, so nothing has been
  checkpointed under it. Operator act (token issue is operator-only):
  `make -C pmoves cipher-token-provision AGENT=spark-opencode`. Then save this
  file as session memory under `agentId: spark-opencode` (cipher MCP
  `session_save`, per-call agentId, or `POST /api/memory`, memory-routes.ts:32).

## Worktrees and PRs

| Where | Branch | PR | State |
|---|---|---|---|
| `/home/powerfulmoves/agent-zero/PMOVES.AI-jwt-promote` | `fix/secrets-jwt-promote-tier-overrides` | #3604 | **DIRTY**: register-tail conflict with main; stacked on #3588 |
| `/home/powerfulmoves/agent-zero/pmoves-funnel-jwt-durable` | `fix/funnel-jwt-durable-convergence` (shared with SPARK-CLAUDE) | #3605 | BEHIND; 131 tests pass |
| `PMOVES.AI-cm-healthz-redact` | `fix/channel-monitor-healthz-redact-credentials` | #3637 | driven by the Claude session; `aaf5c6d81` = six packages in the gate env |
| `PMOVES.AI-svc-test-cassettes` | `test/service-test-dep-cassettes` | #3639 | stacked on #3637 |

Merge order: #3588, then #3604; #3605 independent; #3637 then #3639.

## Security: operator acts, none done

1. **User OAuth refresh tokens** were served unauthenticated by channel-monitor
   `/api/monitor/channels`. Revoke and re-auth `notebooklm-agent`. Exposure
   duration unknown; port is loopback-only.
2. **Root DB password** was served by channel-monitor `/healthz`. Fix is in
   #3637 and needs rebuild + recreate to close. Rotation recipe, verified
   (register NOTE `2026-12-21T15:41:15Z`): `SUPABASE_DB_PASSWORD` and
   `POSTGRES_PASSWORD` must move together and pass `auth-alignment` before any
   ALTER; then `supa-bootstrap-db` (trusted local connection), one Supabase
   bounce shared with the JWT wave's stage 1, `channel-monitor-up` afterwards,
   then GitHub secret `SERVICE_PASSWORD_POSTGRES` in both scopes and the
   docker secret. Stack is consistent with `env.shared` today.
3. `hf-mcp-server` image predates #3139 (NATS default credentials hardening);
   no CI builds these images. Rebuild from main is operator-gated.

## JWT recreate wave: not run

After #3604 merges: the funnel's `secrets-jwt-promote` rewrites 7 rows across
`env.tier-ui`, `env.tier-supabase`, `env.tier-api`; then `up-supabase`,
`up-cipher`, `up-agents`, `up-ui`, plus gateway-agent, model-registry,
p7-room-orchestrator, render-webhook, transcribe-backend, yt-cookie-refresher,
yt-cookie-writer. Never run `supa-env-fix-tier-ui` or
`converge_jwt_keys.py --run`. The stale `JWT_SECRET` in `env.tier-supabase` is
an operator decision. Agent Zero cannot reach Ollama (`172.17.0.1:11434`):
separate network problem.

## Time-bound

- `_JWT_EXP = 2027-01-09T23:00Z` (`secrets_self_generated.py:68`,
  `generate-keys.sh:36`): the fill path mints dead keys after that. Fix lane
  undecided.
- `SECURITY_RUNBOOK.md:63-66` lists `SERVICE_ROLE_KEY` as safe to commit.

## In flight: background delegates

Their full findings go to `/tmp/opencode/opencode-agint/`: `roster-check.md`,
`g1-opencode-harness.md`, `g2-vllm-inference.md`, `g3-services-platform.md`.
Session IDs, in order: `ses_d65843f26ffeDS1x7QikPkI3sQ`,
`ses_d6581ed20ffe4hwvfRXpm1rDpv`, `ses_d6581ed1fffeYFwN6Y86kp94m7`,
`ses_d6581ed1dffeBEYhfx3HNjMq6v`. A fifth is validating Antigravity lanes 3/4
"slice A" and opens a PR only if every check passes. **Not yet dispatched:**
the synthesizer that reads the four files and writes the fold/promote plan.

## Antigravity board

Lanes 1A, 1B, 2, 3, 4 are all **uncommitted** in `.claude/worktrees/wt-*`.
Lane 2 is control-ACKed and hard-conflicts with #3588 at the
`identity_vocabulary.yaml` tail. Duplicate `opencode` harness entry: keep the
copy naming the generated launcher (`deploy/provision/opencode-pmoves.sh`),
delete the copy naming `pmoves/scripts/opencode-pmoves.sh` (removed in
`d1ba7f083`). `harnesses:` is a list: say "stale provenance comment", not
"YAML keeps the last". To move Antigravity to local models: Enterprise Gateway
mode to Ollama `:11434`, tiers `qwen3-coder:30b` and `qwen3:8b`; needs a
launcher PR and a smoke test on a throwaway process. Not applied.

## Standing warnings

- The pytest ratchet mutates tracked files when run locally: never in the
  main checkout.
- The stash list is shared across sessions: never `stash pop` unconditionally.
- Do not call the deployed channel-monitor `/healthz` or
  `/api/monitor/channels`.

## Fresh session, first acts

1. Orient: `hostname; git branch --show-current; git worktree list`.
2. Save this file to cipher under `spark-opencode` once the token exists.
3. Collect the four delegate files; dispatch the synthesizer.
4. Resolve #3604's register-tail conflict; land #3588.
5. Pick up the security section only on operator go.
