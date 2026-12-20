# Release Notes — SPARK-CRUSH Cipher Identity (2026-12-05)

**PR:** #3352 · **Suit concern:** `pmoves/config/*` identity + `deploy/provision/*`

## What changed

Crush on SPARK now signs as its own identity instead of riding the
node's bootstrap cipher token — and the card **names the model that rides
the harness**, because the model is a measured, worn fact of the identity,
not decoration:

- `spark-crush` signature + signing card (00000000-0000-4000-8000-000000000056, interim), identity-vocabulary row,
  registry/team rows (`crush_spark`), and node-vocabulary default identity
  for the crush harness on spark.
- The fleet-wide `PMOVES-<NODE>-<HARNESS>` stamp rule is recorded, and
  spark-claude adopts `PMOVES-SPARK-CLAUDE` accordingly.
- New SPARK Crush launchers (`deploy/provision/crush-pmoves-spark.{sh,ps1,cmd}`)
  + regenerated `launchers.manifest.json` (via `make launchers-regen`).

## The model that rides (the whole point)

The identity is the seat; the model is who sits in it — and the
identity-vocabulary row records both, chosen vs. defaulted:

| Window | Model riding PMOVES-SPARK-CRUSH | Evidence |
|---|---|---|
| 2026-07-13 → 10-11 | `zai/glm-5.2` — ~11.5k of ~11.8k messages across four Crush stores | a **preference that outlived the 5.3/flash releases**, not the default (config default was `ollama/qwen3-coder:30b` / `qwen3:8b`) |
| 2026-11-19 → now | `kimi-k2` (Kimi coding plan) | this session's stores; the earlier `CRUSH-SPARK (KIMI)` alias rows (2026-09-08..09-28) borrowed the spark-kimi name before spark-crush existed — zero kimi messages in Crush stores then, so those resolve to spark-kimi, and the split is deliberate |

That chosen-vs-defaulted split exists so model-fit-to-persona evals can tell
a real preference from a fallback — the same discipline the
per-agent-token provenance uses.

## Why it matters

Every memory write, trail signature, and ACK from the SPARK Crush session was
filed under the bootstrap agent's scope — the wire rejects any other declared
agentId (`-32003 Forbidden`, measured 2026-11-19), and cross-session recall
cannot tell sessions, or the models riding them, apart. A per-harness identity
with recorded model lineage is the prerequisite for per-agent token minting
(TAC_CIPHER Phase B) and for honest attribution in the AGNOTE register.

## Operators affected

SPARK node operators: after merge, run `make -C pmoves secrets-funnel` then
`make -C pmoves cipher-mint-token AGENT=spark-crush` to mint the per-agent
token; relaunch Crush via the new `crush-pmoves-spark` launcher. The launcher
carries the current model mapping (kimi-k2) so the seat and its rider stay
legible in every signature.
