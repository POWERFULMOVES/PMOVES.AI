# KNOWN ROAD — Sealed CHIT bundle chain (post-#3643 go-live)

**Date:** 2026-12-21 · **Provenance:** PR #3643 (P0 seal, B850-CLAUDE/b850-delivery-agent, all 32 checks green) · Operator-directed review 2026-12-21 ("this is auto process with runbook"). Lane `ops/spark-jwt-secret-reconcile-2026-12-17` + the channel-monitor redaction cascade (#3637/#3639).

This is the sanctioned execution chain for taking PR #3643's sealed Pattern B
pipeline live, and for the rotation the public-artifact exposure owes. Every
step runs existing automation; nothing here hand-edits a generated or
zero-access file.

## Preconditions (in order — do not reorder)

1. **PR #3643 merges** (guarded closeout). Until it merges the upload path is
   the old unsealed one — no rotation, no dispatch, nothing.
2. **PR #3637 merges + channel-monitor rebuild/recreate** — closes the
   container-network credential surface BEFORE any new secret exists to leak
   through it. (Measured: the pre-redaction image is reachable from any
   container on pmoves_app/api/bus/data networks, not just loopback.)

## The chain (each step = existing automation)

| # | Step | Road/automation |
|---|------|-----------------|
| 1 | Rotate `CHIT_PASSPHRASE` (both GH names, one secret) | `make -C pmoves secrets-rotate KEY=CHIT_PASSPHRASE` |
| 2 | Rotate prod provider keys + Tailscale OAuth + GitHub App key/PATs | same rotate road per key; checklist = `pmoves/docs/operations/PROVIDER_KEY_CHECKLIST.md` (8 critical keys) |
| 3 | Free a `prod` secret slot | delete the 4 Deprecated Aliases (`KIMI_API_KEY`, `ZAI_API_KEY`, `ALIBABA_API_KEY`, +1) from the prod environment — sunset was 2026-10-01, migration overdue. `prod` is at the 100/100 cap; the workflow pins `environment: prod` (`sync-secrets-local.yml:116`), so the `PMOVES` env's 99 free slots are unreachable from it |
| 4 | Create + push `CHIT_BUNDLE_KEY` | mint `openssl rand -base64 32` → `push-gh-secrets.sh --env prod`. Must differ from every bundled value (the sealer refuses reuse). Optional: repo *variable* `CHIT_BUNDLE_KEY_ID` (e.g. `chit-bundle-2026-12`), bumped per rotation |
| 5 | Per-node key placement | **the one human step**: `chit_bundle.key` mode 0600 at `~/.config/pmoves/chit/` (Linux) / `%APPDATA%\pmoves\chit\` (Windows) on every Pattern B consumer (5090, Z890). SPARK/B850 are runner-backed producers — exempt |
| 6 | Dispatch | `make -C pmoves secrets-sync-trigger TARGETS=<nodes>` |
| 7 | Verify | consumer: `make -C pmoves secrets-funnel-from-prod`, then `make -C pmoves chit-provenance-check` (strict gates on bundle sha256 + artifact digest). Confirm the run's artifact is `env.cgp.json.enc` |

## Why the upload stays (recorded verdict)

Pattern B is the only secrets channel for runner-less nodes (5090, Z890 named
in `SECRETS_DISTRIBUTION_PATTERNS.md`; `secrets-pull` shipped 2026-07-24).
Removing it strands them. The four "open questions" in the #3643 body are
ANSWERED in that body: key placement prescribed (step 4 above), skip-vs-fail
decided (skip keeps Pattern A green; `secrets-pull` fails closed), v2
per-node X25519 recipients = follow-up lane gated on #3317 key issuance, E2B
doc wording = follow-up.

## Discipline notes for bodies executing this

- Rotate BEFORE the first dispatch: the new pipeline must never carry a
  secret the old one already exposed.
- `python-tests-baseline` mutates tracked files — never run it in a shared
  checkout (measured hazard, 2026-12-21).
- Baseline/manifest edits travel by string-match, never line number
  (positional deletes hit the wrong entry after any insertion above).
- The bundle key is `MUST_NOT_MAP` by design: the funnel will never carry or
  distribute it. Step 5 is out-of-band on purpose.
- Stale `.known-road-active` grants: rewrite for the job in hand (fresh
  mtime, live PR referent), never extend an expired one.

## Follow-ups filed elsewhere

- v2 per-node recipient keys (X25519 ECIES) — after #3317 key issuance.
- E2B docs "CHIT-encrypted" wording (TAC_E2B_SANDBOX.md:68-72,137;
  E2B_INTEGRATION.md:141) — tier-env storage wording, follow-up.
- `push-gh-secrets.sh` prod-slot reconciliation belongs to the capacity
  audit road (`pmoves/tools/github_secret_capacity_audit.py`, measured
  2026-08-28: prod 100/100, repo 88/100, PMOVES 1/100).
