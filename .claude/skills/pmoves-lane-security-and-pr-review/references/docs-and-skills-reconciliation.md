# Reconciling docs and skills after the work lands

The code landing is not the end of the task. Three corpora describe it and all three drift:
the per-session handoffs, the living index that is supposed to point at them, and the skill set
that is supposed to carry the procedure to the next node. Each has a cheap measurement that says
whether it is level — use the measurement, never the doc's own status line.

## 1. The living index can omit the corpus it exists to index

`pmoves/docs/DOCUMENTATION_MAP.md` is the entry point, headed:

```
**Living Document** | **CHIT Layer Taxonomy** | **Last Updated:** 2026-04-25
```

Measured 2026-12-31: stamped **eight months** stale, and `grep -ci handoff` returned **0** against
**125 files** in `pmoves/docs/handoffs/`. So the index covered the stable half of the corpus
(L1–L5 reference docs) and hid the operational half — which is where every actual failure of the
preceding months is written down.

Fix, and it is deliberately cheap:

- bump the freshness stamp (a stamp you never bump is worse than no stamp — it asserts currency)
- add a **"Handoffs — the working record"** section that indexes the **current month only**, with
  the convention stated explicitly: handoffs are `<TOPIC>-<YYYY-MM-DD>.md`, are working documents
  rather than doctrine, are indexed by month, and older months are reachable by directory listing
- add a small **Skills** table pointing at `pmoves/docs/skills/PMOVES_SKILLS_REVIEW.md`,
  `PMOVES_SERVICE_SKILLS.md`, and `handoffs/SKILLS_PROJECTION_AT_LAUNCH.md`

Do not attempt 125 rows. A by-month index with a stated convention is maintainable; a
comprehensive one is a lie waiting for the next commit.

```bash
ls -1 pmoves/docs/handoffs/*.md | wc -l                 # 125 — the size of the hidden corpus
grep -ci handoff pmoves/docs/DOCUMENTATION_MAP.md      # 0 — the size of the gap
grep -n "Last Updated" pmoves/docs/DOCUMENTATION_MAP.md
```

## 2. Reconcile a handoff with a dated UPDATE block, never an edit

A handoff is a record of what was believed at a time. When the same day's work overtakes it —
"the rebuild will fix it" after the rebuild proves insufficient — the document must stay wrong on
its face and gain:

```
## UPDATE (<date>, later the same day) — the diagnosis in §1 was half wrong
```

quoting the dead claim and the measurement that killed it. Same discipline as the register: the
retraction is the evidence that the check was run, and the next agent will otherwise re-derive the
same error. A quietly corrected handoff destroys the only proof that anyone looked.

Practical shape for the block: what the earlier section claimed, what the measurement showed
(with file:line or command), what was actually fixed and its verification, and what remains open.

## 3. "proposed, not applied" is a claim, not a state

`pmoves/docs/skills/PMOVES_SKILLS_REVIEW.md` carried the heading
`## Skill-pairing manifest delta (proposed, not applied)` and the line *"if the operator wants to
land it in a follow-up"*. The follow-up had happened:

```bash
grep -c find-skills pmoves/configs/skill-pairings.yaml    # 2
#   skill-pairings.yaml:472  cli-host-skills: "skills (host binary ...)"
#   skill-pairings.yaml:473  find-skills: "skills/PMOVES-skills/skills/find-skills/SKILL.md"
grep -A4 '^  skills:' pmoves/configs/cli_tools.yaml       # purpose + install lines present
```

So grep the named files for the proposed keys before repeating any doc's own status back to the
operator. Docs that describe their own incompleteness are the ones most likely to be wrong about
it, because nobody re-reads them after landing the change.

## 4. Skills: measure parity, and know what the tool cannot see

```bash
make -C pmoves skills-parity     # report: present / missing / harness-only per harness
make -C pmoves skills-project    # projection mechanism (copies, gitignored; FORCE=1 ignores stamp)
```

`skills-parity` is the authoritative answer to "are skills properly migrated". Measured
2026-12-31:

```
canonical: .claude/skills (39 skills)
  claude-code    .claude/skills     present 39  missing  0  harness-only  0
  codex          .agents/skills     present  0  missing 39  (dir absent)
  opencode       .agents/skills     present  0  missing 39  (dir absent)
  kimi-code-cli  .agents/skills     present  0  missing 39  (dir absent)
  kilo           .kilocode/skills   present  0  missing 39  harness-only 24
  crush          .crush/skills      present  0  missing 39  (dir absent)
  hermes-agent   .hermes/skills     present  0  missing 39  (dir absent)

PARITY GAP: 234 missing placements across 6 harnesses
```

Read it as three numbers, not one:

- `missing` — canonical skills the harness cannot see
- `harness-only` — skills living only in that harness (kilo: 24), i.e. drift in the *other*
  direction. A drop in `missing` is not progress if `harness-only` grew.
- `(dir absent)` — the harness was never launched on this node, so nothing ever projected to it

**The gap the tool cannot see.** Projection targets the repo-relative `.hermes/skills`. A session
running under a *profile* — `~/.hermes/profiles/<profile>/skills/` — is outside the scan, so a
profiled Hermes always reports `present 0, missing 39` regardless of projection, and the skills it
actually loads are never counted. Any claim of the form "Hermes has the PMOVES skills" must name
*which* Hermes: the profile, or the repo projection. Same class of error as reading a
container's `/healthz` and calling the service working.

**Skills authored only in a profile inherit to nobody.** Both of this lane's PMOVES skills lived
only in `~/.hermes/profiles/pmoves-hermes-keel/skills/` — zero references in
`pmoves/docs/skills/` or `skill-pairings.yaml`, so no other node could see them and no pairing
could address them. Migration path, in order, with a verification at the end:

```
1  land them in .claude/skills/            (they become part of the canonical 39)
2  add skill-pairings.yaml entries         (addressable by pairing name)
3  make -C pmoves skills-project           (fan out to every harness dir)
4  make -C pmoves skills-parity            (require the gap to shrink; do not trust step 3)
```

**Supporting scripts must be runnable.** The skill's own `scripts/` were mode **644**, so
`probe-cipher-mcp.sh` and `probe-embedding-modalities.sh` — the two probes that would have saved
most of the 2026-12-31 session — could not execute without an explicit `bash` prefix. Invoke them
as `bash scripts/<name>.sh`, or fix the mode at authoring time.
