# Known Roads — lanes, PRs, FlOO$

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** every road below was **resolved and run**, not read

---

## Why this page exists

I spent a session hand-rolling `git` and `gh` commands for lane, PR and provider work while the
sanctioned targets sat one directory away — in `pmoves/mk/preflight.mk`, which a grep of
`pmoves/Makefile` cannot see. The lesson from `PATTERNS.md` is that the test is **resolution, not
text**:

```bash
make -C pmoves -n <target> >/dev/null 2>&1 && echo resolves    # the only honest check
grep -rn '^<target>:' pmoves/mk/*.mk pmoves/Makefile            # where it lives
```

---

## Lanes

There is no `lane-*` make target, and that is deliberate: a lane is a **register claim**, not a
command. The roads are

| road | form |
|---|---|
| claim | a `CLAIM` row in `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`, written **before** touching shared files |
| work | `git worktree add -b <lane-branch> ../<repo>-<lane> origin/main` |
| close | a `NOTE` row after, with measured evidence, TTL, and what was deliberately not done |

Detail and the 3-way-apply rule: `.claude/skills/pmoves-lane-security-and-pr-review/SKILL.md`.

---

## PRs

| target | what it does | when |
|---|---|---|
| `pr-monitor` | merge readiness incl. actionable/nitpick/out-of-diff review learnings | after a PR exists |
| `pr-monitor-strict` | same, non-zero exit when blockers remain | in a gate |
| `pr-trim-analyze` | fetch + classify unresolved review threads | **before** arguing with a reviewer |
| `pr-trim-resolve` | resolve addressed threads via GraphQL mutation | after addressing them |
| `pr-trim-report` | trim summary | for the PR body |
| `pr-trim` | full cycle: analyze + resolve + trail sign | the whole thing |
| `pr-closeout-audit PR=N EXPECTED_HEAD=<full-sha>` | **fail-closed** closeout audit | before merge, every time |
| `pr-closeout-merge PR=N EXPECTED_HEAD=<sha> CONFIRM='MERGE #N @ <sha>'` | audit + guarded admin squash merge | the merge itself |
| `pr-monitor-chit-packet` | encode monitor learnings into a CHIT packet | learnings must survive the PR |

`EXPECTED_HEAD` is not ceremony: closeout condition 2 is *reviewed SHA == live head SHA*, and it
fails closed. `MERGE_MECHANICS.md:106` — BLOCKED with green checks is almost always unresolved
review **threads**, not CI.

---

## FlOO$

Run and verified on 2026-12-31:

```
$ make -C pmoves floos-status
  pr-monitor-graphiti-chit  [OK] [deps, hooks]  4 steps  NATS skills.pipeline.pr-monitor-graphiti-chit.v1
  research-summarize-render [OK] [deps, hooks, ultrathink]  3 steps
  voice-synthesis           [OK] [deps, hooks]  4 steps
  FlOO$ Version: 1.0.0 · Pre-validate: True

$ make -C pmoves floos-pr-monitor-validate
  FlOO$ Validation: pr-monitor-graphiti-chit [PASS]
    1. pr-monitor   2. pr-hedge-trim   3. pr-learnings-encode   4. graphiti-trail-sync

$ make -C pmoves floos-pr-monitor-run-dry
  4. graphiti-trail-sync   agent: archon   output -> context[graphiti_handoff]
  completion event: skills.pipeline.pr-monitor-graphiti-chit.v1
  [DRY RUN — no MCP calls made]
```

So the PR learnings path is a **DAG with hooks**, not a habit: monitor → trim hedges → encode
learnings → sync the trail into Archon. `floos-pr-monitor-run-dry` shows the plan with no side
effects, which is the right way to inspect it before a real PR exists.

---

## Provider activation — and a correction to my own fix

`make -C pmoves provider-list` enumerates twenty providers. **`zai` is one of them**, with
`glm_coding_plan` and seven `chat_zai*` models. The dry run:

```
$ make -C pmoves provider-check PROVIDER=zai
  [1] Secrets Ingestion : would write Z_AI_API_KEY to env.shared and run secrets-funnel
  [2] TZ Config         : would add/verify 7 models (chat_zai, …glm51, glm52, glm53,
                                                 glm5_turbo, glm5v_turbo, chat_zai_glm)
  [3] Lane Assignment   : would update 5 functions — agent_zero, archon_code_review,
                          archon_work_orders, coding_glm, coding_kilocode
  [4] Coding Stacks     : glm_coding_plan ACTIVATED (fn: coding_glm, fallback qwen3-coder:30b)
  [5] NATS Announce     : would publish claw.provider.activated.v1
```

**Correction.** In the crush model-selection repair I proposed
`PMOVES_CRUSH_LARGE=zai:glm-5.2` as *the* way to restore the operator's z.ai setup. That was
half-measure. `PMOVES_CRUSH_*` only chooses the harness's own large/small pair; it does not
declare the provider, write the secret through the funnel, register the seven models in
TensorZero, assign the routing lanes, activate the coding stack, or announce on NATS. The
sanctioned road for "restore what was running" is

```bash
make -C pmoves provider-check   PROVIDER=zai                      # dry run, no side effects
make -C pmoves provider-activate PROVIDER=zai KEY=...             # the cascade above
```

`PMOVES_CRUSH_LARGE` remains correct as the **fallback** — the thing that keeps the harness
deterministic when no provider road was run — but it is not the durable path, and presenting it as
such was wrong.

---

## Which road applies right now

The lane is 33 commits ahead of `origin/main`, clean, unpushed, with a gitlink pointing at
`Pmoves-cipher` `f80a9032` which is **ahead** of that submodule's tracked branch — so
`submodule-gitlink-gate` will fail until the cipher PR merges. Order:

```
  1  push the Pmoves-cipher branch, open its PR, merge it        (operator)
  2  push this lane, open the PMOVES.AI PR
  3  make -C pmoves pr-trim-analyze PR=<n>        # read the threads before arguing
  4  make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<lane-sha>
  5  make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=<lane-sha> CONFIRM='MERGE #<n> @ <lane-sha>'
```
