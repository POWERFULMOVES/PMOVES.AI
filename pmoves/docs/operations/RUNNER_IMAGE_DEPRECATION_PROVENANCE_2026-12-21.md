# Runner Image Deprecation — Provenance & Trace Index

**Node:** knuckles (PMOVES-B850-AI-TOP) · **Date:** 2026-12-21 · **Owner:** CRUSH-GLM52 (Knuckles)
**Class:** self-hosted runner crash-loop via GitHub-deprecated runner versions.

## The rule this document exists to keep

**A runner that never takes a job is missing part of the equation.** "Up" and
"healthy" prove nothing: a deprecated runner registers, deregisters, and
crash-loops forever without ever receiving a message. Acceptance for this
surface is **a job picked up and executed** — verified end-to-end, not assumed.

## Incident chain (two events, one root cause)

| Event | Version | Cache age | Signature | Trace refs |
|---|---|---|---|---|
| 2026-09 (documented) | v2.335.1 | cached since 2026-07-10 | "Runner version v2.335.1 is deprecated and cannot receive messages"; ~5,600 crash cycles per container; consumer nodes (4090/5090) starved of CHIT bundles because `sync-secrets-local.yml` never ran | `pmoves/mk/infra.mk` `gha-runner-up` comment block (the always-pull guard); `pmoves/docker/runner/docker-compose.runner.yml` |
| 2026-12-21 (this recurrence) | **v2.337.0** | image `70f5f469`, ~3 months | `Runner removed successfully` → deregister → restart loop; `RUNNER_SKIP_PULL=1` verified the deprecation live: `Listening for Jobs` immediately followed by `Runner version v2.337.0 is deprecated` → `Caught EXIT - Deregistering runner` | knuckles `pmoves-b850-runner-1/2` logs; `make gha-runner-up RUNNER_NODE=b850` fail-closed pull-first guard output |

## Why the 2026-09 guard worked, and what it cannot do

`gha-runner-up` refuses to start on a cached image when the registry pull
fails ("Refusing to start on the cached image") — on 2026-12-21 it fail-closed
correctly (`read tcp …:443: connection timed out`, Docker Hub edge unreachable
through the operator's VS Code tunnels). What it cannot do is pull through an
unstable network, and `RUNNER_SKIP_PULL=1` is an explicitly risky escape hatch:
with a September-cached image it restarts the exact loop the guard exists to
prevent (verified above — that verification is why the deprecation is
PROVEN rather than assumed).

## Disposition on knuckles (2026-12-21)

- Runners **taken down cleanly** via `make gha-runner-down RUNNER_NODE=b850`
  (no crash spam while the fix is pending).
- Image re-pull runs in retry rounds; when it lands:
  `make gha-runner-up RUNNER_NODE=b850` and then **acceptance = a real job**.
- Network note: the operator's VS Code sessions carry Tailscale and Hostinger
  extension tunnels; GitHub/Docker-Hub edges time out through them
  intermittently. Pulls succeed on retry rounds.

## Index of changes & refs (trace in one hop)

| Ref | What |
|---|---|
| `pmoves/mk/infra.mk` — `gha-runner-up` / `RUNNER_COMPOSE` / `RUNNER_NODE` | the pull-first guard + node target (`RUNNER_NODE=b850`) |
| `pmoves/mk/infra.mk` — `gha-runner-down` | clean deregister (used 2026-12-21) |
| `pmoves/docker/runner/docker-compose.runner.yml` | image pin `myoung34/github-runner:ubuntu-jammy`; env: RUNNER_TOKEN / ACCESS_TOKEN / EPHEMERAL / LABELS |
| `pmoves/tools/local_cert_runners.py` | per-lane token plumbing (`RUNNER_TOKEN_<LANE>`), registration machinery |
| `pmoves/tests/…` | none — Docker-lifecycle surface; verification is live-log evidence, recorded above |
| knuckles container logs `pmoves-b850-runner-1/2` (2026-12-21 ~13:2xZ) | the v2.337.0 deprecation transcript |
| LIVING_DOCS_INDEX.md | this document's row (freshness class P3 / quarterly) |
