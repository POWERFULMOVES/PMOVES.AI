# PMOVES-skills review

**Submodule:** [skills/PMOVES-skills/](https://github.com/POWERFULMOVES/PMOVES-skills) (PMOVES fork of [vercel-labs/skills](https://github.com/vercel-labs/skills))
**Pin:** tracks `PMOVES.AI-Edition-Hardened` (the `sources/` overlay); `main` stays byte-identical to upstream.

> **CORRECTION (2026-08-20).** This document was written on the premise that `MiniMax-AI/skills` *moved* to `vercel-labs/skills` and that `POWERFULMOVES/Pmoves-Minimax-skills` was therefore a deprecated pre-recenter URL.
> **No move happened.** Both repositories are alive, share no history, and are different kinds of thing — `MiniMax-AI/skills` is a *collection* of 17 MIT skills (13,403 stars, last push 2026-04-18); `vercel-labs/skills` is a *tool*, "npx skills" (29,327 stars, last push 2026-08-18). `MiniMax-AI/skills`' HEAD does not exist anywhere in `vercel-labs/skills`, which a genuine repository move would have preserved.
> Acting on that premise left a live MIT library forked and referenced by nothing. It is now tracked at `PMOVES-skills/sources/Pmoves-Minimax-skills`. Everything below about the *package* remains accurate; only the recentering framing was wrong.

The fold-in PR1 (PR #2586, 2026-08-17) added this submodule to the PMOVES.AI skills constellation as the package for the open agent skills ecosystem. This review audits what it brings, what's worth pulling into our catalog, and what's worth leaving alone.

## What's in the submodule

The submodule is the upstream `vercel-labs/skills` repo, which is the package manager for the open agent skills ecosystem. It contains:

1. **The `skills` CLI** (TypeScript/Bun, ships as `bin/skills`): a package manager for skills. Three commands:
   - `npx skills find [query] [--owner <owner>]` — search for skills by keyword
   - `npx skills add <package>` — install a skill from a GitHub URL, owner/repo shorthand, or local path
   - `npx skills update` — update all installed skills
2. **One bundled skill:** `skills/find-skills/SKILL.md` (the meta-skill that helps an agent decide "is there a skill for X?" and run the find command).
3. **The leaderboard** at [skills.sh](https://skills.sh/) — a community ranking of skills by total installs.

The CLI is engine-agnostic. It supports OpenCode, Claude Code, Codex, Cursor, and 72 more agents. The relevant fact for PMOVES is that it works with our existing agent surfaces without any PMOVES-side adapter.

## What find-skills gives us

The find-skills skill is a meta-skill — it doesn't do work itself, it helps an agent decide whether a more specialized skill exists. The pattern:

1. **User asks "how do I do X?"** — the agent loads find-skills, checks the leaderboard, runs `npx skills find X` if needed, and either installs a relevant skill or proceeds without.
2. **User asks "find a skill for X"** — same flow, but with explicit intent to install.
3. **User wants to extend capabilities** — the agent uses find-skills to surface candidates.

For PMOVES operators, the load-bearing use case is #1. An agent in a Mavis session that gets a request like "build me a podcast from these audio files" should be able to surface any audio-pipeline skills that exist in the open ecosystem, rather than hand-rolling from scratch. The `npx skills find` query against a `--owner` filter (`--owner POWERFULMOVES`) scopes the search to our forks first.

## What's worth pulling into the PMOVES catalog

Three things, in priority order:

### 1. The find-skills skill itself — yes, add to skill-pairings

`pmoves/configs/skill-pairings.yaml` has a `skill_sources` block (per the CLI tools registry PR #2599) that lets BoTZ pipelines surface tools to agents. Adding `find-skills` there means a BoTZ-driven agent on the sidecar lane can offer the user "I see there's a skill for X, want me to install it?" instead of doing the work from scratch.

The wiring is a one-liner:

```yaml
skill_sources:
  # ... existing entries ...
  find-skills:
    type: meta-skill
    path: skills/PMOVES-skills/skills/find-skills/SKILL.md
    note: "Meta-skill for discovering open-ecosystem skills. Engine-agnostic."
```

This is a low-risk, additive change. Recommendation: do it as part of the next BoTZ skill-pairings update, not in this PR.

### 2. The `skills` CLI as a host CLI — yes, add to cli_tools.yaml

`pmoves/configs/cli_tools.yaml` (the canonical CLI inventory, added by PR #2599) has a `host_clis` block that the doctor (`make -C pmoves cli-check`) validates. The `npx skills` invocation is the right host-CLI surface for the find-skills skill. Adding it:

```yaml
host_clis:
  # ... existing entries ...
  skills:
    purpose: "Open skills ecosystem package manager (vercel-labs/skills CLI, via npx)"
    required: false
    install:
      macos: "npm install -g skills"
      linux: "npm install -g skills"
      windows: "npm install -g skills"
    check: "npx skills --version"
```

This is the second half of the wire-up: the skill needs a CLI to actually execute. Same recommendation as #1: do it in the next BoTZ/CLI registry update, not this PR.

### 3. The PMOVES-specific skills under `--owner POWERFULMOVES` — flag in the agent prompt

The find-skills skill, when used by a PMOVES agent, should default to `--owner POWERFULMOVES` first (so we surface our own forks before the open ecosystem). This is a one-line change to the find-skills SKILL.md invocation example, but it's a behavioral default that should be encoded in the PMOVES-side wrapper, not in the upstream SKILL.md. Recommendation: leave the upstream SKILL.md alone (we don't own it), and document the default in `pmoves/docs/skills/PMOVES_SKILLS_REVIEW.md` (this doc).

## What to leave alone

- **The `skills/find-skills/SKILL.md` content** — it's upstream, it works, and editing it would create a fork drift. We document our override defaults here instead.
- **The `skills` CLI source** — no PMOVES-side patches. If we ever need a fork-specific behavior, add it as a wrapper in `pmoves/tools/`, not as a submodule edit.
- **`POWERFULMOVES/Pmoves-Minimax-skills`** — NOT deprecated (see the correction above). It is the fork of `MiniMax-AI/skills`, a live MIT library of 17 skills plus a pptx-plugin, and it is a *source* the package installs from. Tracked as a submodule under `PMOVES-skills/sources/`.

## Skill-pairing manifest delta (APPLIED — reconciled 2026-12-31)

This section was written as a proposal and said *"if the operator wants to land it in a follow-up"*. The follow-up happened: both deltas are in the tree, and the proposal wording is retained below as the record of what was asked for.

**Verified 2026-12-31:**

```
  pmoves/configs/skill-pairings.yaml:472   cli-host-skills: "skills (host binary - open skills ecosystem CLI, backs find-skills)"
  pmoves/configs/skill-pairings.yaml:473   find-skills: "skills/PMOVES-skills/skills/find-skills/SKILL.md"
  pmoves/configs/cli_tools.yaml:163-167    skills:  purpose "Open skills ecosystem package manager (vercel-labs/skills CLI, via npx) — backs the find-skills ..."
```

Re-check with:

```bash
grep -c find-skills pmoves/configs/skill-pairings.yaml      # expect 2
grep -A4 '^  skills:' pmoves/configs/cli_tools.yaml          # expect the purpose + install lines
```

The delta as originally proposed:

```yaml
# Existing entries preserved verbatim; this is the addition only.
skill_sources:
  find-skills:
    type: meta-skill
    path: skills/PMOVES-skills/skills/find-skills/SKILL.md
    note: "Meta-skill for discovering open-ecosystem skills. Default scope: --owner POWERFULMOVES first, then unfiltered."
```

And the `host_clis` addition in `pmoves/configs/cli_tools.yaml`:

```yaml
host_clis:
  skills:
    purpose: "Open skills ecosystem package manager (vercel-labs/skills CLI, via npx)"
    required: false
    install:
      macos: "npm install -g skills"
      linux: "npm install -g skills"
      windows: "npm install -g skills"
    check: "npx skills --version"
```

These are both additive and don't conflict with anything in the current manifests. They're documented here for the operator to land in a follow-up if the BoTZ skill-pairings lane is in scope.

## Reference

- Submodule: `skills/PMOVES-skills/` (PMOVES fork of vercel-labs/skills)
- Submodule pin: `c6f69c631292444cc541ac6d91e2226b0ff247da`
- Recentering context: `skills/README.md` (Recentering note, 2026-08-17)
- Submodules doc: `.claude/context/submodules.md` line 112
- Skill source: `POWERFULMOVES/Pmoves-Minimax-skills` (fork of `MiniMax-AI/skills`, MIT)
- Fold-in PR: PR #2586 (Mavis, 2026-08-17)
- Upstream repo: https://github.com/vercel-labs/skills
- Skills leaderboard: https://skills.sh/

---

## Projection status — measured 2026-12-31

`make -C pmoves skills-parity` is the authoritative answer to "are skills properly migrated",
and it says no:

```
canonical: .claude/skills (39 skills)
  claude-code    .claude/skills     present  39  missing  0  harness-only  0
  codex          .agents/skills     present   0  missing 39  (dir absent)
  opencode       .agents/skills     present   0  missing 39  (dir absent)
  kimi-code-cli  .agents/skills     present   0  missing 39  (dir absent)
  kilo           .kilocode/skills   present   0  missing 39  harness-only 24
  crush          .crush/skills      present   0  missing 39  (dir absent)
  hermes-agent   .hermes/skills     present   0  missing 39  (dir absent)

PARITY GAP: 234 missing placements across 6 harnesses
warn: skills/PMOVES-skills/src/agents.ts not present; using the pinned table
```

Only `claude-code` sees the canonical set. The projection mechanism is
`make -C pmoves skills-project` (*"Project the PMOVES-skills catalog and `.claude/skills` into
every harness's skills dir (copies, gitignored; `FORCE=1` ignores the freshness stamp). Launchers
call this fragment themselves."*), so a harness that was never launched on this node has never
been projected — and `kilo` simultaneously carries **24 harness-only** skills, i.e. drift in both
directions.

**One coverage gap this exposes, which the parity tool cannot see.** The projection target for
Hermes is `.hermes/skills` (repo-relative). This session runs under a *profile* —
`~/.hermes/profiles/pmoves-hermes-keel/skills/` — which is outside the tool's scan. A profiled
agent therefore reports `present 0, missing 39` no matter how well the projection ran, and the
skills it actually loads are not counted at all. Any claim that "Hermes has the PMOVES skills"
has to say *which* Hermes: the profile, or the repo projection.

### Where the lane's own skills live

Two skills authored in this lane exist **only** in that profile — `pmoves-lane-security-and-pr-review`
(42,860 bytes, 10 references, 4 scripts) and `pmoves-agint-operations` (25,589 bytes, 9 references,
4 scripts). Nothing in `pmoves/docs/skills/` or `pmoves/configs/skill-pairings.yaml` references
either, so no other node inherits them and the parity tool cannot see them.

Migration path, in order:

1. land them in the fork's canonical dir (`.claude/skills/`) so they become part of the 39
2. add `skill-pairings.yaml` entries so they are addressable by pairing name
3. `make -C pmoves skills-project` to fan them out to every harness dir
4. re-run `skills-parity` and require the gap to shrink rather than trusting step 3

Also worth fixing while in here: the four `scripts/` in the lane skill are mode 644, so
`probe-cipher-mcp.sh` and `probe-embedding-modalities.sh` — the two that would have saved most of
the 2026-12-31 session — cannot be executed without a `bash` prefix.

### After the migration — same day, measured

The four-step path above was executed for this lane's two skills, and the gap collapsed:

```
  before:  39 skills canonical · PARITY GAP: 234 missing placements across 6 harnesses
  after:   41 skills canonical · PARITY GAP:  41 missing placements across 1 harness

  claude-code    present 41  missing 0
  codex          present 41  missing 0
  opencode       present 41  missing 0
  kimi-code-cli  present 41  missing 0
  crush          present 41  missing 0
  hermes-agent   present 41  missing 0
  kilo           present  0  missing 41  harness-only 24     <-- the whole remaining gap
```

What was done, in the order that mattered:

```
  1  landed both skills in the canonical dir
       .claude/skills/pmoves-lane-security-and-pr-review   16 files
       .claude/skills/pmoves-agint-operations               14 files
     and made their scripts executable — they shipped mode 644, so the two probes that would
     have saved the 2026-12-31 session could not run without a `bash` prefix
  2  skill-pairings.yaml: added `lane-security-and-pr-review` and `agint-operations` under
     skill_sources (2-space indent, matching the file — a 4-space anchor matches nothing)
  3  make -C pmoves skills-project   -> "41 skills from .claude/skills -> codex, opencode,
     kimi-code-cli, kilo, crush, hermes-agent"
  4  make -C pmoves skills-parity    -> the numbers above
```

**One discrepancy this exposes, unresolved and recorded rather than papered over.** Step 3 reports
it projected to `kilo`, but `.kilocode/skills` gains nothing: the directory holds **24 files tracked
in git** (`kilocode-*`, `minimax-*` — Kilo's own native skills) and nothing there was modified by
the run. The projector deliberately protects tracked skills from its stale-name sweep (#3594,
CodeRabbit 2026-12-18), which is correct — but "protected from deletion" appears to have become
"never written", and the summary line still claims kilo succeeded. So either canonical skills
should be projected into `.kilocode/skills` as gitignored copies alongside the native ones, or
kilo is intentionally a native-only surface and the parity tool should say so instead of counting
41 missing placements. That is a decision about kilo's contract, not a copy to force.

Until it is settled, `make -C pmoves skills-parity --strict` will exit non-zero, which is the
correct behaviour: the gate should not pass while a harness that the projector claims to serve
sees none of the canonical set.

### Governance review, 2026-12-31 — the fork's AGENTS.md, the submodule age, and two in-flight PRs

The kilo question above was framed as a local a/b choice. It is not: the repo has already opened
PRs that govern it, and the submodule's AGENTS.md has never conformed. Measured, in order of how
much it changes the plan.

**1. `skills/PMOVES-skills/AGENTS.md` does not follow the PMOVES spec — and neither does upstream.**

```
  spec, from pmoves/AGENTS.md:1-8
    agents.md open format + three canonical sections —
      ## Dev environment tips · ## Testing instructions · ## PR instructions
    PMOVES extensions marked inline as  <!-- PMOVES-EXT: <name> -->

  skills/PMOVES-skills/AGENTS.md:1-3
    "# AGENTS.md / This file provides guidance to AI coding agents working on the `skills` CLI codebase."
    canonical sections present:  0 / 3

  origin/HEAD (ef72eec, 2026-12-16):  canonical sections present:  0 / 3
```

So this is **not a local regression** — the fork inherited vercel-labs' own AGENTS.md and never
adopted the PMOVES format. The fix belongs in `PMOVES-skills`, as a PR against that repo, and it is
the thing that makes the submodule's doc legible to a cold-start agent at all.

**2. The submodule is 51 commits behind, and carries 3 local commits upstream does not have.**

```
  checkout   988999b  2026-09-17
  origin/HEAD ef72eec 2026-12-16      behind 51 · ahead 3

  the 3 local commits are the Comfy fork work:
    65dfaba feat(skills): fork the Comfy agent skills for PMOVES customization
    0fd0db0 docs(readme): vendored-upstream boundary for comfy fork
    988999b Merge pull request #1 from POWERFULMOVES/feat/fork-comfy-skills
```

Which means a `git submodule update --remote` is **wrong** here — it is a merge, not a fast-forward,
or the Comfy fork work is lost. And upstream has since gained the skill the operator asked about:
`skills/devops/floo-pr-review/SKILL.md`. Periodic upstream review is therefore not housekeeping; it
is how `floo-pr-review` reaches this node at all.

**3. Two open PRs govern the kilo decision.**

```
  #3686  chore(submodules): move the five skill submodules from skills/ to repo root   MERGEABLE
         rewrites: .gitmodules · pmoves/configs/skill-pairings.yaml · submodule_skill_registry.json
         -> the path I used, `skills/PMOVES-skills/skills/find-skills/SKILL.md`, becomes
            `PMOVES-skills/skills/find-skills/SKILL.md`. Every skill-pairings entry touching a
            skill submodule must be rebased onto that scheme in the same pass.

  #3698  feat(identity): register Antigravity IDE/CLI harnesses, ACP bridge, and skills parity   MERGEABLE  (2026-12-31)
         rewrites: pmoves/tools/skills_parity.py · pmoves/tests/test_skills_parity.py
                   agent_registry.yaml · identity_vocabulary.yaml · acp_registry_map.json
                   agent-teams.yaml · TAC_HARNESS_OVERLAY_MAP.md
         -> registers three more harnesses (antigravity, antigravity-cli, gemini-cli), so the
            parity denominator grows and the 41 above is measured against a base this PR moves.
            It also owns skills_parity.py, so ANY kilo change there conflicts with it today.
```

**Resolved answer to the a/b question:** pick **a — project canonical skills into `.kilocode/skills`
as gitignored copies** — and land it in `pmoves/scripts/pm-skills-project.sh`, **not** in
`skills_parity.py`. Two reasons, one architectural and one procedural:

- Architectural, and it is the operator's own rule: a thin client should not have to know which
  harness owns which skill. Native-only kilo means every ESP32-class caller has to reason about
  harness ownership before it can address a skill, which is exactly the harness-gating the MOF
  framing rejects.
- Procedural: the projector is not in #3698's file list, so this change is conflict-free today;
  `skills_parity.py` is, so option b must wait for that PR to land or be folded into it.

**Sequence this implies:**

```
  1  land the projection fix in pm-skills-project.sh (conflict-free now), re-run parity
  2  fold the kilo contract note into #3698's review thread rather than editing skills_parity.py
  3  open the AGENTS.md conformance PR against POWERFULMOVES/PMOVES-skills (3 canonical sections
     + PMOVES-EXT markers), because upstream has not adopted the format
  4  merge-bump the submodule 51 commits forward, preserving the 3 Comfy-fork commits — a merge,
     not `--remote` — which is also how floo-pr-review arrives
  5  when #3686 lands, rebase every skill-pairings path onto the root-level submodule scheme
```

### Skill-repo inventory — 15 repos, three buckets, and a double-wiring (measured 2026-12-31)

`note.md` is not the inventory of skill repos, and neither is `.gitmodules`. Measured against the
authoritative GitHub list (697 POWERFULMOVES repos scanned):

**15 repos carry `skill` in the name.** Only five are direct submodules of this repo, and those
same five are *also* nested as `skills/PMOVES-skills/sources/*` — so the same skill source is wired
twice, at two depths, with two independent pins:

```
  direct submodule (.gitmodules)        nested (skills/PMOVES-skills/sources/)      both?
  ------------------------------------  -----------------------------------------   -----
  skills/PMOVES-skills                  (is the parent)
  skills/PMOVES-agent-sandbox-skill     sources/PMOVES-agent-sandbox-skill          YES
  skills/PMOVES-awesome-agent-skills    sources/PMOVES-awesome-agent-skills         YES
  skills/Pmoves-claude-d3js-skill       sources/Pmoves-claude-d3js-skill            YES
  skills/pmoves-fork-repository-skill   sources/pmoves-fork-repository-skill        YES
                                        sources/Pmoves-Claude-skills                nested only
                                        sources/Pmoves-Minimax-skills                nested only
```

Three buckets, and every one of them is a problem of a different kind:

```
  in note.md, NOT wired anywhere  ->  Pmoves-Claude-skills        (nested only)
                                      Pmoves-litellm-skills       (nowhere)
                                      Pmoves-vllm-skills          (nowhere)

  wired, NOT in note.md           ->  PMOVES-skills · PMOVES-awesome-agent-skills
                                      pmoves-fork-repository-skill · PMOVES-agent-sandbox-skill

  in NEITHER, but referenced      ->  Pmoves-Minimax-skills        487 files
                                      Pmoves-composio-comm-skills    8 files
                                      PMOVES-Cipher-skills           3 files
                                      PMOVES-GLM-skills              3 files
                                      Pmoves-mike-skills             3 files
                                      autogenstudio-skills           3 files
                                      Pmoves-k12-teacher-skills      0 files  (dead?)
```

**What this means for the parity work.** `skills-parity` compares `.claude/skills` against seven
harness dirs. It does not know that fourteen other skill repos exist, four of them referenced by
configuration that expects their content to be present. So "parity" is measured over one curated
set while the estate references a larger, partly untracked one — and `Pmoves-Minimax-skills`, the
single most-referenced of them at 487 files, reaches this repo only as a *nested* submodule two
levels down.

**Recommendations, in dependency order:**

1. **De-duplicate the wiring before bumping anything.** PR #3686 moves the five direct submodules
   to repo root; that makes the nested `sources/` copies redundant. Decide one depth per skill repo
   — root-level submodule for sources this repo consumes directly, `sources/` only for content the
   `skills` CLI installs from — or the next `submodule update` gets to pick a winner silently.
2. **A registry, not a markdown list.** `pmoves/configs/skill-pairings.yaml` already carries
   `skill_sources`; that is the natural home for a `skill_repos:` block naming all fifteen with
   their role (canonical · source · archived). `note.md` is a research scratchpad and will always
   lag.
3. **Then re-run `skills-parity`**, because a registry that names fifteen repos will change what
   "present" means for six of them.

Until step 1 lands, treating any of these numbers as a target is measuring a set whose membership
is itself in flux (#3686, #3698 both open).

