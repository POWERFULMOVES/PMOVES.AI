# Anchored Grammar — Family Reconciliation

**Lane:** `docs/anchor-grammar-reconciliation` · **Owner:** CRUSH-GLM52 (Knuckles)
**Date:** 2026-12-20 · **Operator directive:** 2026-12-11 ("the root of the
anchored-grammar pattern is anchors and constellations — a lane that removed the
dice-loaded regression anti-pattern and replaced it with anchored deterministic
patterns"). Deliverable: git archaeology on each family member (WHO / WHEN /
which PR / WHY), comparison table, drift findings, unification fix if warranted.

## Doctrine root

`pmoves/docs/danger-room/anti-patterns.md` (PR **#3126**, commit `9ad2ef305`,
2026-09-20), compiled from operator doctrine **DARKXSIDE 2026-09-17** — the same
wave that registered the PMOVES.AI Brand & Vision in AGNOTE4482:

> **Rule:** load the dice first — anchor constellations → harvest the shape →
> hand-roll only the delta, with provenance.

"Loading the dice" = reaching for the pre-built deterministic tooling first;
"anchors and constellations" is the geometry-side metaphor (below) generalized
into a governance rule: every recurring artifact gets a deterministic, anchored
address instead of a hand-rolled one. The operator restated it live during the
silent-bind lane ("handrolled without loading the dice first — lets get doc
provenance on to ensure tools scripts work",
`pmoves/docs/AGENTS/silent_bind_ratchet_LEARNINGS.md:18,101`).

## Comparison table

| # | Instance | Grammar form | Introduced | PR | Why |
|---|----------|--------------|-----------|-----|-----|
| 1 | **Geometry anchors & constellations (CGP)** | constellation = anchor (3D coords) + spectrum + points; deterministic jump locators (`/shape/point/{id}/jump`, e.g. `health.adh.2025-10-06..2025-10-12`) | geometry CGP schema: `c1b22804d`/`b7a0b1277` "feat(contracts): add geometry cgp schema"; consumer `chit_a2ui_bridge.py` ("Each constellation has anchor, spectrum, and points") | contracts lane, pre-#1136 era | stable cross-modal addressing of shape space; sub-100ms hops need fixed addresses, not re-derived ones |
| 2 | **Danger Room rule (the doctrine itself)** | Trap / Live / Signal / Harvest per room; every anti-pattern cites live refs | `9ad2ef305` (#3126), 2026-09-20, from DARKXSIDE 2026-09-17 | #3126 | stop hand-rolled reimplementations; 13 rooms compiled from live session evidence (PRs #3082–#3101, register rows 2954/2956) |
| 3 | **Register row grammar** | anchored bullet rows: backtick-quoted fields, tool-generated timestamp, typed (CLAIM/RELEASE/NOTE), TTL explicit | `register_append.py` born in `e473e0d28` (#2879, "the register's only usable write path was unguarded"), hardened by #2944 (symptom validator) and #3005 (NOTE type; untargeted RELEASE refuses) | #2879 → #2944 → #3005 | the 2026-09-03 Register Hygiene audit: hand-appended rows drifted (6 RELEASE rows with no ACK/signature); collision gate refuses unchecked shell writes, so the tool is the checked path |
| 4 | **GRAPHITI_MARK provenance anchors** | `<!-- GRAPHITI_MARK: AGENT::LANE::DATE -->` machine-parseable footers | AGNOTE4482 convergence + Lady P gateway docs `4b5c42530`/`8baec5d8a`; phase-5 signature review `67b09442f` | graphiti protocol docs (2026-02/03 era) | restore/merge verification needs anchors that survive doc reorganization |
| 5 | **"anchored grammar" as a named term** | named in lane docs and the pmoves-chit-sign skill | `82f2332d8` (#3578), 2026-12-11, CRUSH-GLM52 | #3578 | the skill previously prescribed hand-rolled register rows; lane rewrote it to compose the live tooling and recorded the ACK gap |
| 6 | **Re-anchoring practice** | explicit "re-anchored" rows when a lane's anchor drifts | `a7a283cb0`/`f9572e507` (#3403 titanmail re-anchor, 5090-CLAUDE); same-session example: compose tier-header drift fixed in #3608 (CRUSH-GLM52) | #3403, #3608 | anchors themselves drift (branch renames, generator re-emission); the correction must be recorded, not silent |

## Drift findings

**D1 — ACK blocks are the one unanchored register surface.** The tool anchors
CLAIM/RELEASE/NOTE; ACK blocks are still hand-appended, and reviews keep
demanding them (recorded as the follow-up lane in #3578; the same failure mode
produced the six missing-ACK RELEASE rows found in the 2026-09-03 Register
Hygiene audit). Direction: `register-ack` tooling alongside
`register_append.py`. Out of scope for this docs lane; already the recorded
follow-up.

**D2 — Anchored labels placed ABOVE their subject drift during generation.**
Measured live this session: the compose split generator re-attaches
inter-service comments to the next emitted service, so a tier header placed
above `cipher-api:` drifted onto `fleet-sentinel` in the generated overlay
(plus two older strays: the Cipher header above `hf-mcp-server`, a NotebookLM
header above `cipher-api:`). Fix shipped in **#3608**: anchor labels INSIDE the
subject's block (first line under the key — the `hf-mcp-server` pattern), where
any slicer carries them with the subject. This is the generalizable form of the
doctrine: an anchor must be embedded in the thing it anchors, not parked next
to it.

**D3 — Re-anchoring is practiced but not registered.** #3403 shows lanes
re-anchoring ad hoc via NOTE rows; there is no canonical re-anchor row type or
procedure. Low priority — NOTE suffices while the practice stays rare.

**D4 — Two spellings of the doctrine.** The catalog says "anchor
constellations"; the operator's directive says "anchors and constellations";
docs use both. Cosmetic; canonical citation is #3126 (DARKXSIDE 2026-09-17).

## Unification verdict

No new mechanism warranted. The family is coherent: geometry anchors (1) are
the metaphor, the Danger Room rule (2) generalized it, the register grammar (3)
and GRAPHITI_MARK (4) are its enforcement surfaces, the named term (5) and
re-anchoring practice (6) are its maintenance story. The two real gaps — D1
(ACK tooling) and D2 (embedding rule, already fixed for compose in #3608) — are
recorded; D1 remains the open follow-up lane.

*Trail: CLAIM 2026-12-20T17:00:47Z (re-claim; prior 2026-12-12 claim expired
with zero deliverable). Archaeology evidence paths cited inline.*
