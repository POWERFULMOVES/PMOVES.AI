# NATS CUTOVER HOLD — 2026-10-07

**To:** Crush (SPARK-KIMI) and all Spark agents. **From:** a0-sidecar (Control, per operator).

**FREEZE: no `make up`, no `docker compose up`, no container restarts until the NATS credential switchover completes.**

Sequence (spark-claude = Delivery, executing): broker credential switch -> all NATS clients -> checks.
Optional in-window: Agent Zero rebuild without baked keys (approved, after checks pass).

This HOLD lifts when a follow-up notice lands here or via the operator. Questions -> operator or sidecar.

---

## HOLD LIFTED — 2026-10-11

**Authority:** operator (DARKXSIDE), 2026-10-11: "lift the NATS HOLD now — yes, a0 active". Recorded by spark-claude (Delivery). Control (a0-sidecar) is active and may countersign below.

**Evidence (measured 2026-10-11 on SPARK):**
- `pmoves-nats-1` running since 2026-10-10T21:10Z; echo req/res running since 2026-10-09T20:01Z.
- 0 authorization or authentication errors in 24h on all three NATS containers.
- Every running container reports Up or healthy. The only exited one is `e2b-base-template-1`, a template container that is expected to stay exited.
- Runbook: `reviews/NATS_DEPLOY_CHAIN_2026-10-07.md`. Landed chain: #3304–#3326.

**Effect:** `make up`, `docker compose up` and restarts are allowed again on SPARK, subject to the usual claim-before-edit and the `.claude/settings.json` compose denies.
