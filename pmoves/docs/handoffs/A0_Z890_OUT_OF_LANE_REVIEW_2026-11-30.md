> **Source of truth: [`A0_Z890_OUT_OF_LANE_REVIEW_2026-11-30.cgp.json`](A0_Z890_OUT_OF_LANE_REVIEW_2026-11-30.cgp.json)** (CHIT packet, spec `chit.cgp.v0.2`, packet_id `a0-z890-out-of-lane-review-2026-11-30`). This Markdown file is a human-readable companion. Where it and the packet differ, the packet wins.

# Handoff: Z890-CLAUDE → z890 compose Agent Zero — out-of-lane review (2026-11-30)

**From:** Z890-CLAUDE (Claude Code on node z890, signing card `z890-claude`)
**To:** the compose Agent Zero on z890 (container `pmoves-agent-zero-1`, supervisor REST on `localhost:8080`), acting as a read-only reviewer
**Lane:** `ops/a0-z890-out-of-lane-review-2026-11-30` (register CLAIM 2026-11-30T02:47:45Z, filed on PR #3508)
**Channel:** `POST /tasks` on the supervisor, with the `.cgp.json` packet attached as base64 (`TaskSubmissionRequest.attachments`). The container mounts only `pmoves/data/agent-zero/*` and `/secrets/env.shared`. It cannot see the repo, so the attachment is the copy it reviews.
**Signature:** the CHIT trail is `A0_Z890_OUT_OF_LANE_REVIEW_2026-11-30.chit.json`, made with `make -C pmoves sign-trail AGENT=z890-claude`. Its summary carries the sha256 of the `.cgp.json`. The packet in turn records the sha256 of this file and of the dataset under `meta.artifacts`.

## What Z890-CLAUDE measured

All reads ran against `origin/main` at `0be36f128`, the register as merged. Claims filed only on unmerged register PRs are not visible to it. #3508 is one such PR, and it is where this lane and the #3511 overlap are recorded. Read time was `2026-11-30T02:51:28Z`.

Commands, in order, so every row below can be re-derived:

```bash
git worktree add -b ops/a0-z890-out-of-lane-review-2026-11-30 ../pmoves-a0-review origin/main
gh pr list -R POWERFULMOVES/PMOVES.AI --state open --limit 200 \
  --json number,headRefName,headRefOid,title,author,isDraft,createdAt,files > prs.json
cd pmoves
uv run --script tools/register_lane_audit.py --prs prs.json --markdown   # tables below
uv run --script tools/register_lane_audit.py --prs prs.json              # JSON, attached
uv run --script tools/register_status.py --json                          # cross-check for (b)
```

How each category is decided:

- **(a) Unclaimed:** no CLAIM row names the PR's head branch. A CLAIM row is whatever the collision hook reads as one: `CLAIM_RE` matches and `is_inert_row` is false. A row "names" a branch when `lanes_in()` returns it, or, as a fallback, when the branch appears backticked anywhere on the row. NOTE rows are inert. That is why #3511 (`fix/pytest-ratchet-blind-chunk`) counts as unclaimed: on main it appears only in a NOTE row (line 3716), and its CLAIM exists only on #3508.
- **(b) Expired:** these are `register_status.collect()` rows with `ttl_state == "expired"`, meaning claims the gate still holds open whose TTL has passed. Pairing is the gate's own: a bare RELEASE closes every lane its owner holds, and a RELEASE that names lanes closes only those lanes.
- **(c) Scope:** these are open PRs whose files fall outside every path-shaped backticked token on their claim rows. The register file itself always counts as in scope. This check is best-effort. A claim's scope is prose, and the parser can read non-paths as paths. For example, #3078's claim row yields `feat|fix|docs|…` as a "path".

Known blind spots, any of which can make a row a false positive:
1. Claims filed on unmerged register PRs (#3508, #3500, #3501, #3542 and others) are invisible here.
2. `lanes_in()` only infers conventional prefixes (`feat/ fix/ docs/ chore/ refactor/ test/ ci/ perf/ build/`). A branch such as `ops/…`, `claude/…` or `agintz/…` is seen only through the literal-backtick fallback.
3. `gh` caps `files` at 100 per PR, which affects #3302 (100 files).
4. Claims written before the sanctioned `register-claim` path existed may name the lane in prose the gate cannot key.

## Dataset

Read at `2026-11-30T02:51:28Z`: 81 open PRs, 511 CLAIM rows.

(a) unclaimed: 75 (69 human, 6 bot); claimed only in prose the gate cannot key: 0
(b) expired open claims: 57
(c) scope flags: 1 (claim names no paths: 5)

### (a) Unclaimed open PRs

| PR | head branch | head | author | draft |
|---|---|---|---|---|
| #3119 | `feat/deterministic-hardening-ratchet-rfc` | `04dcc15b74c0` | POWERFULMOVES | no |
| #3159 | `docs/voice-engine-lane-cards-2026-09-23` | `6ab1e115c9dd` | POWERFULMOVES | yes |
| #3161 | `agintz/registry-role-class-skills` | `0c85d652dc99` | POWERFULMOVES | yes |
| #3168 | `feat/mcp-node-capacity-hosting` | `3ffec0ce0b4a` | POWERFULMOVES | yes |
| #3197 | `feat/a0-agint-skills-ensure` | `193dc5859d26` | POWERFULMOVES | yes |
| #3210 | `chore/submodule-pins-postwave` | `29d7781c136b` | POWERFULMOVES | yes |
| #3213 | `docs/5090-jwt-rotation-runbook` | `fd2dcc0bf192` | POWERFULMOVES | yes |
| #3215 | `docs/mcp-gateway-port-8189` | `0af8d50757bf` | POWERFULMOVES | no |
| #3230 | `fix/tailnet-acl-drift-gate` | `5d7832a55bac` | POWERFULMOVES | no |
| #3234 | `ci/merge-group-triggers` | `c0235f8cb487` | POWERFULMOVES | no |
| #3238 | `feat/control-approval-road` | `e8d24667e119` | POWERFULMOVES | no |
| #3241 | `feat/juicefs-garage-phase-a` | `86f649a3755f` | POWERFULMOVES | yes |
| #3244 | `fix/redact-userinfo-in-logs` | `821336b9364c` | POWERFULMOVES | no |
| #3255 | `ops/knuckles-neo4j-chit-provenance` | `9f10ac65e0a0` | POWERFULMOVES | yes |
| #3258 | `fix/tts-script-skip-under-pytest` | `82a99e2d5f03` | POWERFULMOVES | no |
| #3260 | `fix/a0-usr-perms-uid` | `b022a152eae6` | POWERFULMOVES | no |
| #3269 | `fix/nats-auth-bridge` | `eaabb1760d79` | POWERFULMOVES | no |
| #3273 | `docs/stranded-spark-deliverables` | `a2bd09aaed07` | POWERFULMOVES | no |
| #3278 | `feat/pr-selfcheck-v1` | `f5d541d10c84` | POWERFULMOVES | no |
| #3285 | `fix/postgres-mcp-pin-mcp-lt2` | `cb86e7e647f1` | POWERFULMOVES | no |
| #3299 | `fix/nats-legacy-bind-loopback-default` | `f524e5f86f47` | POWERFULMOVES | no |
| #3302 | `docs/nats-reconcile-2026-10-07` | `212c1ace36df` | POWERFULMOVES | no |
| #3328 | `fix/env-local-key-windows-fchmod` | `27a87d16bb5f` | POWERFULMOVES | yes |
| #3338 | `fix/a0-agint-skills-drop-submodule-pin` | `22a08f4d530b` | POWERFULMOVES | no |
| #3345 | `docs/tac-agintz-topology-walk` | `c83cd2977c7c` | POWERFULMOVES | no |
| #3346 | `fix/5090-jwt-rotation-runbook-rollback` | `e342cccbf628` | POWERFULMOVES | no |
| #3351 | `feat/skills-projection-at-launch` | `c38b35b69901` | POWERFULMOVES | no |
| #3352 | `feat/spark-crush-identity` | `c5b9b9e3ce8e` | POWERFULMOVES | no |
| #3353 | `docs/roadmap-4lane-research-dryrun` | `ed32277225cf` | POWERFULMOVES | no |
| #3354 | `feat/hf-agents-model-index` | `82619913f160` | POWERFULMOVES | no |
| #3367 | `fix/known-roads-gh-trust-windows` | `ba485991ac06` | POWERFULMOVES | no |
| #3369 | `fix/pipeline-bypass-single-service-road` | `8e18a6e55964` | POWERFULMOVES | no |
| #3371 | `chore/agent-zero-upstream-v2.14` | `e0fa202cad63` | app/github-actions | yes |
| #3379 | `feat/suit-ollama-applier` | `ac9b8a5bbdbc` | POWERFULMOVES | no |
| #3380 | `ci/ollama-follow-releases` | `186d545e0dcb` | POWERFULMOVES | no |
| #3381 | `ci/ollama-host-channel` | `ebdd9a36d00b` | POWERFULMOVES | no |
| #3388 | `fix/a0-healthz-redact-nats-url` | `e025b1c6a62b` | POWERFULMOVES | no |
| #3400 | `feat/drop-folder-ingest` | `e6ac4d58b669` | POWERFULMOVES | no |
| #3401 | `feat/missinglinc-validator-spark` | `0491883654e8` | POWERFULMOVES | yes |
| #3403 | `feat/titanmail-mcp` | `2f5f9cbbd6bb` | POWERFULMOVES | yes |
| #3404 | `feat/claude-pmoves-local-backend` | `7d7297ec8b25` | POWERFULMOVES | yes |
| #3406 | `feat/local-model-layer-map` | `2fa622551f0c` | POWERFULMOVES | yes |
| #3407 | `fix/ingest-chunk-cap-multistrat` | `495de101f648` | POWERFULMOVES | yes |
| #3412 | `fix/clip-clap-model-download` | `77132636d957` | POWERFULMOVES | yes |
| #3424 | `feat/agent-zero-release-watch` | `ca2fadd91009` | POWERFULMOVES | no |
| #3442 | `docs/botz-canon-correction` | `11b31ff261c5` | POWERFULMOVES | no |
| #3443 | `docs/supabase-key-blast-radius` | `c937538b792e` | POWERFULMOVES | no |
| #3448 | `chore/agent-zero-upstream-v2.15` | `c3d0b58dcce2` | app/github-actions | yes |
| #3472 | `fix/website-pillar2-assets-rooms-deploy` | `a277dd0a9856` | POWERFULMOVES | no |
| #3475 | `dependabot/github_actions/github-actions-minor-patch-e53a2c7201` | `3370670352c5` | app/dependabot | no |
| #3478 | `docs/yt-dlp-upstream-2026.10.26` | `1f7da76ebbfc` | app/github-actions | no |
| #3479 | `chore/agent-zero-upstream-v2.16` | `1be8a28be254` | app/github-actions | yes |
| #3490 | `fix/network-tier-reconcile` | `6359703fbfd2` | POWERFULMOVES | no |
| #3500 | `chore/register-release-merged-lanes-2026-11-20` | `19a748b4ea87` | POWERFULMOVES | no |
| #3501 | `chore/register-release-spark-claude-2026-11-21` | `1fbe272ce4a5` | POWERFULMOVES | no |
| #3505 | `feat/agent-inbox-road` | `72f518d3244f` | POWERFULMOVES | yes |
| #3507 | `fix/secrets-rotate-jwt-guard` | `451b273ecf9e` | POWERFULMOVES | no |
| #3508 | `docs/register-z890-2026-11-21` | `9100dce297f5` | POWERFULMOVES | no |
| #3509 | `docs/rfc-register-fragmentation` | `b7aa0c8a048a` | POWERFULMOVES | no |
| #3511 | `fix/pytest-ratchet-blind-chunk` | `a3e1ad1c9a4e` | POWERFULMOVES | no |
| #3512 | `docs/four-agent-zero-shapes` | `7beab27b97f8` | POWERFULMOVES | no |
| #3516 | `fix/supabase-initdb-ladder` | `759bda1f580b` | POWERFULMOVES | no |
| #3523 | `chore/stale-pr-closeout-batch-a-2026-11-23` | `27a151a520c0` | POWERFULMOVES | no |
| #3524 | `docs/botz-canon-correction-fresh` | `b43fcb9487f8` | POWERFULMOVES | no |
| #3525 | `fix/tailscale-apikey-name-split-2026-11-23` | `7a3b654aa1bd` | POWERFULMOVES | no |
| #3526 | `docs/nats-bus-provenance-tac-2026-11-24` | `a128b710905a` | POWERFULMOVES | no |
| #3528 | `chore/nats-2.15.3-2026-11-24` | `5994cd9a4bf0` | POWERFULMOVES | no |
| #3531 | `docs/register-citation-convention` | `8d3ee79d7139` | POWERFULMOVES | no |
| #3532 | `docs/tf-masterplan-citation-fixes` | `7d8cf29ca645` | POWERFULMOVES | no |
| #3534 | `claude/project-thread-7jaarl` | `333b3efc1e69` | POWERFULMOVES | yes |
| #3538 | `fix/node-branded-bind-defaults-2026-11-27` | `14b7941a73b6` | POWERFULMOVES | yes |
| #3539 | `docs/launch-rebaseline-2026-11-27` | `5ca4190ac83d` | POWERFULMOVES | no |
| #3540 | `feat/cipher-token-provision-2026-11-28` | `d446a62975eb` | POWERFULMOVES | no |
| #3541 | `dependabot/uv/pmoves/uv-43e08719a3` | `321dab4fef11` | app/dependabot | no |
| #3542 | `docs/register-wave-zero-renewal-cron` | `9f380fc4c617` | POWERFULMOVES | no |

### (a') Claimed only by a literal citation

| PR | head branch | claim lines |
|---|---|---|

### (b) Expired open claims

| line | owner | lanes | TTL | expired | open PR |
|---|---|---|---|---|---|
| 1849 | CRUSH-GLM52 (SPARK) | `feat/cipher-agent-scope` | 7d | `2026-08-04T16:30:00Z` | - |
| 3031 | SPARK-KIMI (Crush) | `docs/pair-review-harness-agnostic` | 48h | `2026-09-07T00:19:57Z` | - |
| 3032 | SPARK-KIMI (Crush) | `feat/h3v3-combiner-archive` | 96h | `2026-09-10T08:12:37Z` | - |
| 3033 | SPARK-KIMI (Crush) | `feat/gh-app-local-mint` | 72h | `2026-09-08T16:21:53Z` | - |
| 3034 | SPARK-KIMI (Crush) | `refactor/archon-native-only` | 72h | `2026-09-07T22:10:00Z` | - |
| 3066 | HERMES-AGENT (elder-melchor) | `feat/ageless-beauty-edition` | 72h | `2026-09-13T08:12:40Z` | - |
| 3067 | HERMES-AGENT (elder-melchor) | `feat/a0-elder-final` | 24h | `2026-09-11T08:49:47Z` | - |
| 3070 | 4090-CLAUDE-OPUS-5 (field) | `fix/pipecat-registry-reason` | 24h | `2026-09-07T04:12:59Z` | - |
| 3086 | HERMES-AGENT (elder-melchor) | `docs/spynel-review-registry` | 48h | `2026-09-15T12:30:00Z` | - |
| 3134 | DARKXSIDE | `governance/identity-provenance-round-trip` | 168h | `2026-09-24T15:25:34Z` | - |
| 3153 | PMOVES-4090-ZAI.CLAW | `ci/4090zai-fork-gates` | 72h | `2026-09-25T00:03:14Z` | - |
| 3206 | EM-FLASH (hermes) | `docs/register-emflash-identity-4090-alias` | 72h | `2026-09-27T15:13:00Z` | - |
| 3207 | PMOVES-4090-CLAUDE | `feat/github-secret-per-repo-routing` | 72h | `2026-09-26T23:07:37Z` | - |
| 3346 | SPARK-CLAUDE | `fix/nats-phase0-redact-and-geometry` | 24h | `2026-10-08T15:49:04Z` | - |
| 3347 | SPARK-CLAUDE | `fix/dockerignore-chit-keys` | 24h | `2026-10-08T17:35:20Z` | - |
| 3353 | Z890-CLAUDE | `fix/windows-subprocess-bash-wsl-stub` | 43h | `2026-10-05T02:56:05Z` | - |
| 3367 | DARKXSIDE | `governance/identity-provenance-round-trip` | 168h | `2026-10-13T10:36:57Z` | - |
| 3368 | Z890-CLAUDE | `ops/z890-host-memory-wsl-recovery` | 12h | `2026-10-07T03:42:33Z` | - |
| 3371 | SPARK-CLAUDE | `fix/secrets-derive-nats-url` | 24h | `2026-10-08T20:34:21Z` | - |
| 3390 | Z890-CLAUDE | `fix/provision-launcher-exec-bit` | 24h | `2026-10-10T15:05:58Z` | - |
| 3391 | Z890-CLAUDE | `fix/secrets-harvest-utf8-docker` | 24h | `2026-10-10T15:17:35Z` | - |
| 3392 | Mavis (5090-claude) | `feat/claude-pmoves-mavis-launcher` | 24h | `2026-10-06T04:30:00Z` | - |
| 3412 | agent0-sidecar (A0 digital-twin) | `fix/secrets-sync-windows-path` | 48h | `2026-09-27T00:15:42Z` | - |
| 3450 | A0-SIDECAR (WINDOWS) | `fix/agent-zero-startup-timeout` | 24h | `2026-10-11T01:55:00Z` | - |
| 3452 | Mavis (5090-claude) | `feat/claude-pmoves-mavis-launcher`, `feat/mavis-collection-scaffold-2026-10-05` | 48h | `2026-10-07T12:19:00Z` | - |
| 3456 | agent0-sidecar (A0 digital-twin) | `feat/chit-tour-regen-20261011` | 48h | `2026-10-14T01:31:21Z` | - |
| 3491 | B850-CLAUDE (Knuckles) | `fix/ghcr-read-access-knuckles` | 168h | `2026-10-20T17:41:12Z` | - |
| 3519 | SPARK-CLAUDE | `fix/extract-worker-qdrant-auth` | 24h | `2026-10-13T18:58:01Z` | - |
| 3536 | pmoves-hermes-elder | `fix/tokenism-session-key-failclosed` | 24h | `2026-10-29T22:47:29Z` | - |
| 3537 | pmoves-hermes-elder | `fix/secret-key-funnel-alias` | 24h | `2026-10-29T22:47:34Z` | - |
| 3563 | Mavis (mvs_ce8c1e6e34434db1ba42d3b822ecbd15) | `feat/minimax-client-pmoves-parity` | 24h | `2026-10-31T21:19:00Z` | - |
| 3586 | pmoves-hermes-elder | `docs/register-wave-zero-1106` | 48h | `2026-11-08T16:10:01Z` | - |
| 3587 | Z890-CLAUDE | `fix/funnel-nonvalue-guard-revival` | 48h | `2026-11-08T17:59:15Z` | - |
| 3588 | Z890-CLAUDE | `fix/cipher-fleet-wiring-revival` | 48h | `2026-11-08T18:01:06Z` | - |
| 3589 | Z890-CLAUDE | `fix/launcher-env-allowlist-revival` | 72h | `2026-11-09T18:10:32Z` | - |
| 3592 | pmoves-hermes-elder | `docs/register-wave-zero-1106` | 48h | `2026-11-14T13:12:37Z` | - |
| 3594 | pmoves-hermes-elder | `docs/register-wave-zero-1106` | 48h | `2026-11-16T12:19:53Z` | - |
| 3595 | 4090-CLAUDE | `fix/secrets-pull-self-dispatch` | 48h | `2026-11-20T19:51:26Z` | - |
| 3597 | pmoves-hermes-elder | `docs/register-wave-zero-1106` | 48h | `2026-11-21T10:35:30Z` | - |
| 3606 | Mavis (mvs_ce8c1e6e34434db1ba42d3b822ecbd15) | `feat/hermes-cgp-bootstrap`, `feat/mavis-inter-agent-handoff`, `feat/pinokio-cgp-bootstrap` | 72h | `2026-11-22T15:12:40Z` | - |
| 3620 | B850-CLAUDE (Knuckles) | `fix/secrets-node-sovereign-supabase` | 48h | `2026-11-22T19:26:18Z` | - |
| 3621 | B850-CLAUDE (Knuckles) | `fix/tools-suite-preexisting-failures` | 48h | `2026-11-22T04:48:57Z` | - |
| 3622 | B850-CLAUDE (Knuckles) | `fix/secrets-hydrate-keys-scope` | 48h | `2026-11-22T02:17:51Z` | - |
| 3627 | B850-CLAUDE (Knuckles) | `feat/juicefs-garage-migration` | 72h | `2026-11-23T19:56:35Z` | - |
| 3629 | B850-CLAUDE (Knuckles) | `chore/a0-archon-sync-bringup` | 72h | `2026-11-23T19:56:41Z` | - |
| 3631 | B850-CLAUDE (Knuckles) | `fix/guard-grant-expiry-indirection-trail` | 72h | `2026-11-23T19:56:55Z` | - |
| 3633 | B850-CLAUDE (Knuckles) | `fix/guard-self-grant-glob-depth` | 72h | `2026-11-23T19:57:02Z` | #3178 |
| 3635 | B850-CLAUDE (Knuckles) | `ops/knuckles-neo4j-from-fork` | 72h | `2026-11-23T19:57:08Z` | - |
| 3637 | B850-CLAUDE (Knuckles) | `fix/embedding-path-restore-host-reach` | 72h | `2026-11-23T19:57:15Z` | - |
| 3639 | B850-CLAUDE (Knuckles) | `fix/nats-credential-rotation-2026-10-01` | 72h | `2026-11-23T19:57:21Z` | - |
| 3641 | B850-CLAUDE (Knuckles) | `docs/agint-passport-design` | 72h | `2026-11-23T19:57:35Z` | #3317 |
| 3643 | B850-CLAUDE (Knuckles) | `fix/invidious-required-keys` | 72h | `2026-11-23T19:57:41Z` | #3431 |
| 3645 | B850-CLAUDE (Knuckles) | `feat/secrets-shape-pydantic` | 72h | `2026-11-23T19:57:47Z` | - |
| 3647 | B850-CLAUDE (Knuckles) | `feat/claude-node-mention-routing` | 72h | `2026-11-23T19:57:54Z` | #3372 |
| 3655 | CRUSH-GLM52 (Knuckles) | `chore/stale-pr-landing-train-2026-10-01` | 72h | `2026-11-24T11:53:56Z` | - |
| 3673 | pmoves-hermes-elder | `docs/register-wave-zero-1106` | 48h | `2026-11-24T00:05:45Z` | - |
| 3696 | pmoves-hermes-elder | `docs/register-wave-zero-1106` | 48h | `2026-11-25T20:45:43Z` | - |

### (c) Scope flags (best-effort)

| PR | branch | claim lines | files | outside stated paths |
|---|---|---|---|---|
| #3078 | `chore/cli-prereq-preflight` | 2886 | 26/28 | `.claude/BOOTSTRAP.md`, `.claude/mcp.json`, `.claude/skills/chit-braille/SKILL.md`, `.claude/skills/pmoves-cipher-memory/SKILL.md`, `.vscode/settings.json`, `deploy/provision/claude-pmoves.ps1` (+20 more) |

Claims whose rows name no paths: #3178, #3317, #3372, #3431 and #3535 have CLAIM rows but no path-shaped scope, so (c) cannot evaluate them. The first four also appear in (b), which means their claims expired while the PR is still open.

## Asks for the z890 Agent Zero (read-only, in order, each with evidence)

Every flagged item gets exactly one class:

| class | meaning |
|---|---|
| `legitimate-but-unregistered` | real, current work by a known owner that has no CLAIM row on main |
| `stale-claim` | the claim, or the PR it covers, is dead (merged elsewhere, superseded, or abandoned) but never released |
| `scope-drift` | the PR's files really exceed what its claim said it would touch |
| `false-positive` | the flag comes from one of the blind spots listed above, or the PR is a bot PR |

- [ ] **A. (c) scope flags first.** Classify #3078 against its claim at register line 2886. State whether the 26 files outside the stated paths are in what the prose scope describes.
- [ ] **B. (b) expired claims that still have an open PR:** lines 3633 (#3178), 3641 (#3317), 3643 (#3431) and 3647 (#3372). For each, say whether the lane is still being worked or the claim is stale.
- [ ] **C. (a) non-draft human PRs** (51 of the 69). For each one, give the class and the one fact that decides it. Examples: "claimed on unmerged #3508", "PR body names owner X on node Y", "superseded by #N".
- [ ] **D. (a) draft human PRs** (18). You may group these. One class per group is acceptable when the evidence is shared.
- [ ] **E. (a) bot PRs** (#3371, #3448, #3475, #3478, #3479, #3541). Confirm each as `false-positive`, or say why not.
- [ ] **F. (b) remaining expired claims** (53). You may group by owner. A single proposed NOTE per owner is fine when one fact closes them all.
- [ ] **G. For every class except `false-positive`, propose a register NOTE text** of no more than 400 characters. It must name the lane in backticks, give the evidence, and give the action the owner should take (re-claim with a TTL, release, or narrow scope). Z890-CLAUDE files any rows through `make -C pmoves register-note`. Your text is a proposal.

Evidence you may use: the attached `register_lane_audit` JSON (the dataset above in machine form) and the `.cgp.json` packet. If you can reach GitHub read-only, you may also use the PR pages for POWERFULMOVES/PMOVES.AI. When a class rests on the dataset alone, mark the evidence `dataset-only`. When you cannot decide, answer `COULD-NOT-MEASURE` and name the fact you needed. That is an acceptable outcome. Do not guess.

## What the reviewer must NOT do

- Do not write to the register (`AGNOTE4482PHI.t1.md`) by any path. Register rows are filed by Z890-CLAUDE only.
- Do not push, open, comment on, label, close or merge any PR or issue.
- Do not publish on NATS. In particular, do not send command-class `claw.*` messages, because the classification is advisory.
- Do not read or echo `/secrets/env.shared` or any credential. Nothing in this review needs one.

## Reply contract

The reply is a `chit.cgp.v0.2` packet. The authoritative shape is in the packet's `sn-reply-contract` super node. In summary:

- **Transport:** the container cannot write into the repo. Return the reply packet JSON as the task's final response. Z890-CLAUDE commits it verbatim as `A0_Z890_OUT_OF_LANE_REVIEW_2026-11-30.REPLY.cgp.json` beside the packet.
- **Root:** `spec: chit.cgp.v0.2`. `meta` has `packet_id: a0-z890-out-of-lane-review-2026-11-30.reply`, `profile: pmoves.handoff/v1`, `kind: handoff-reply`, `in_reply_to: a0-z890-out-of-lane-review-2026-11-30`, `bundle_sha256`, and `reviewer`. `attribution.contributors` names the reviewer.
- **Body:** one super node per class (`sn-legitimate-but-unregistered`, `sn-stale-claim`, `sn-scope-drift`, `sn-false-positive`, `sn-could-not-measure`). Each holds one constellation, whose points take the form `{id: "#<pr>" | "line <n>", label: <class>, modality: "text", proj, conf, summary: <evidence>, proposed_note: <text or null>}`. Super nodes also carry `label`, `summary`, `x`, `y` and `r`, and the root carries `created_at`. That shape passes `pmoves/tools/chit_security_validator.py`. Add `sn-refused` and `sn-contradictions` as needed.
- **After:** Z890-CLAUDE files the NOTE rows it accepts and records each rejected proposal, with its reason, in a follow-up packet.

Three-body roles: delivery is Z890-CLAUDE, review is the z890 Agent Zero, control is DARKXSIDE (the operator), and memory is the `.cgp.json` packet, its `.chit.json` trail, and the register row.
