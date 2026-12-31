# `note.md` — analysed as a delta, not from scratch

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** measurement + delta; the base analysis already exists and is cited rather than repeated

---

## 0. What this document is not

`note.md` has been analysed. Three times, extensively, by someone who read every repo:

| document | lines | what it establishes |
|---|---|---|
| `pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md` | 594 | the fold-in plan; §12.1–12.4 research waves |
| `pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_NOTE_V3_REVIEW_2026-12-24.md` | 292 | **the `note.md` review**: 162 unique repos, 13 verified corrections to the plan, crush 42 / hermes 23 verdicts, ahead-behind for every fork, reproduction commands |
| `pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_COMPOSITION_MAP_2026-12-24.md` | 345 | PBNJ service stacks × AGInT level 11; the S1–S7 stacks the note's groups compose into |

Re-deriving those tables would be the fourth time this task has been attempted instead of
finished. What follows is the part that does not exist: **the delta since 2026-12-24**, and the
reason the delta is invisible.

**A correction to my own prior work, recorded here:** twice in earlier sessions I claimed the
research plan "does not exist", because I searched one worktree. It exists on `origin/main`
(44,221 bytes) and in three other worktrees. Both false claims are retracted in the register.

---

## 1. What the file actually is

```
  274 lines · 14,184 bytes · no headings, no structure — a flat reading list
  240 URLs total:  213 GitHub (212 POWERFULMOVES + 1 NousResearch)  ·  27 documentation links
  207 unique POWERFULMOVES repos
  31 non-URL lines, of which the interesting ones are upstream docs:
     docs.z.ai 8 · docs.litellm.ai 4 · opencode.ai 3 · build.nvidia.com 3 (spark/vllm ×2,
     spark/comfyui) · agent-zero.ai 3 · ai-sdk.dev 2 · youtube playlists 2 · hub.docker.com 1
```

Two properties matter more than the counts:

**It is untracked.** `git ls-files note.md` is empty; `git status` shows `?? note.md`. There is
exactly one copy on this node and no history. The 2026-12-24 review read a version that cannot be
recovered, so **the 162-repo analysis cannot be diffed against today's 207**. That is why "analysis
of note.md needs to be performed" keeps resurfacing: the artefact under analysis has no provenance,
so every reader believes they are looking at the same thing and none of them are.

**It is a scratchpad, not an inventory.** The 27 non-repo links are the tell: this is a person
collecting things to read (`docs.z.ai/devpack/extension/coding-tool-helper`,
`docs.litellm.ai/docs/decisions`, `build.nvidia.com/spark/vllm`). Treating it as a specification is
a category error; it is a source, and the spec is the fold-in plan.

---

## 2. The delta — 207 today against 162 analysed

```
  unique POWERFULMOVES repos in note.md today        207
  unique repos the V3 review counted (2026-12-24)    162
  growth                                              +45

  repos named in neither the V3 review nor the composition map   102
  of those, covered by the original research plan                  40
  covered by NEITHER document                                      62
  of those 62, actually wired as a submodule                       3
      PMOVES-registry · PMOVES.YT · Pmoves-claude-d3js-skill
  genuinely unanalysed AND untracked                              59
```

The three wired ones matter methodologically: "absent from the plan" and "not in the tree" are
different claims, and conflating them is what produced the false-absence retractions earlier. Only
59 repos are both unanalysed and unwired.

### The 59, bucketed by what they would actually touch

```
  JuiceFS forks — storage layer                                    15
    Pmoves-juicefs-{csi-driver, operator, charts, gateway, minio, xorm, extsort,
                     streamcopy, mpb, kubectl-jfs-plugin, deeplearning-tutorials}
    Pmoves-docker-volume-juicefs · Pmoves--juicefs-go-fuse · Pmoves-juicesync · PMOVES-JuiCe-Cli
    -> this is not a set of tools, it is one platform (CSI driver + operator + charts =
       Kubernetes storage) plus an ecosystem. The earlier HANDOFF "juicesync superseded by
       juicefs sync" already retired one member. Decide WHICH deployment shape we run before
       folding any of them; they are alternatives, not additions.

  Claude-family forks — skills and plugin sources                  14
    Pmoves-claude-{constitution, crypto-notes, devcontainer-features, financial-services,
                   healthcare, knowledge-work-plugins, launch-your-agent,
                   multi-agent-political-economy, oncall-kit, plugins-community,
                   plugins-official, terraform-provider-anthropic,
                   defending-code-reference-harness}
    PMOVESxDISLER--claude-code-hooks-mastery
    -> almost none are harnesses. They are CONTENT: domain plugin packs and reference
       harnesses. In the skills parity work these are `sources/`, i.e. inputs to the skills
       catalog — not harnesses to project to.

  DeepSeek forks — model and research                             13
    Pmoves-deepseek-{DeepSeek-LLM, DeepSeek-Math-V2, DeepSeek-MoE, DeepSpec, EPLB, Engram,
                     DreamCraft3D, smallpond, recipe, profile-data, open-infra-index,
                     awesome-deepseek-coder, dsh-node-addon-require-builtin}
    -> serve / fine-tune layer. Relevant to the model fabric, irrelevant to harness or
       parity work. `EPLB` (expert-parallel load balancer) and `DeepSpec` (speculative
       decoding) are the two that touch serving performance rather than research.

  route / SDK proxying                                             5
    PMOVES-anthropic-cli · PMOVES-litellm · Pmoves-anthropic-sdk-python
    Pmoves-anthropic-sdk-typescript · Pmoves-litellm-skills
    -> the route layer. `PMOVES-litellm` matters immediately: LiteLLM is the live source of
       one of the four disagreeing context-window catalogs (max_input_tokens).

  PR-review / CI actions                                           4
    Pmoves-claude-code-action · Pmoves-claude-code-base-action
    Pmoves-claude-code-security-review · Pmoves-claude-oss-scanner
    -> exactly the shortlist proposed earlier as an optional CI-integrated review surface.
       Note the V3 review already retired a fifth family member on merit: Soft Serve is
       sunset upstream, so `soft-serve-action` is not a candidate at all.

  other                                                            7
    PMOVES-CaRE-BaeRz · PMOVES-hf-mcp-server · PMOVES-opencode-android. ·
    Pmoves-{kubernetes-csi-docs, ollama-vscode, sandbox-runtime} · pmoves-yt-dlp-mcp

  first-party                                                      1
    PMOVES.AI   (the root repo itself — not a fold-in candidate)
```

---

## 3. What this changes, and what it does not

**It does not change the plan's shape.** The V3 review's verdicts still stand; 40 of the 102
delta repos were already covered by the research plan, and the largest delta buckets (JuiceFS,
DeepSeek) are alternative-platform or model-layer repos whose fold decision is about *deployment
shape*, not about whether to add another submodule.

**It does change two things.**

1. **The skills work has a larger `sources/` surface than it knew.** 14 of the 59 are Claude-family
   content packs. When the skills catalog claims to be the estate's canonical set, those packs are
   candidate sources — and the composition map's S4/S5 stacks ("Harness on-ramp", "Cross-harness
   bridge") are where they land. Folding them as submodules would be wrong; ingesting them as
   catalog sources is the correct shape.
2. **`note.md` needs a versioned derivative before any further analysis is attempted.** The
   cheapest durable fix is a generated inventory — repo · upstream · ahead/behind · layer ·
   verdict — committed as JSON, with `note.md` itself either committed or left explicitly as a
   scratchpad. Every future "analyse note.md" request then becomes a diff against a known base
   instead of a re-read of a file whose last analysed version no longer exists.

## 4. Reproduce

```bash
# inventory from the scratchpad
grep -oE '^https://github.com/[^/]+/[^/]+' note.md | sed 's#.*/##' | sort -u    # 212 lines -> 207 unique

# coverage against the three analyses
python3 - <<'PY'
import re
note = set(open('/tmp/note_repos.txt').read().split())
D='pmoves/docs/PMOVES.AI PLANS/'
docs = {n: open(D+n, encoding='utf-8', errors='replace').read() for n in
        ('REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md',
         'REPO_FOLDIN_NOTE_V3_REVIEW_2026-12-24.md',
         'REPO_FOLDIN_COMPOSITION_MAP_2026-12-24.md')}
norm = lambda s: re.sub(r'^(Pmoves|PMOVES|pmoves)[-_]', '', s, flags=re.I).lower().replace('_','-').rstrip('.')
for n, t in docs.items():
    named = {norm(m) for m in re.findall(r'\b((?:Pmoves|PMOVES|pmoves)-[A-Za-z0-9._-]+)', t)}
    print(f'{n:48} covers {len([r for r in note if norm(r) in named]):3}/{len(note)}')
PY
```
