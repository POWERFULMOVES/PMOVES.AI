# PR review topology — four surfaces, not a reviewer list

The estate already wrote this down. Read `pmoves/docs/operations/PAIR_REVIEW_RECIPROCITY.md`
before naming reviewers, and `PR_CLOSEOUT.md` + `MERGE_MECHANICS.md` before diagnosing a stuck PR.

**Why this file exists:** on 2026-12-31 an earlier version of this skill said the reviewers were
"crush, opencode, codex", and later proposed a six-repo shortlist of `Pmoves-claude-code-*`
GitHub Actions as the way to get review. The operator redirected: *"repo docs should have some
answers cipher known roads"*. Both were wrong in the same way — reciting reviewers from memory
instead of reading the documented topology.

## The four orthogonal surfaces

From `PAIR_REVIEW_RECIPROCITY.md` (originated 2026-05-20/21 across PRs #1555/#1559/#1560/#1567,
~21 distinct improvements over 7 PRs; generalised from CLAUDE-only on 2026-09-04):

| surface | reviewer | catches | misses |
|---|---|---|---|
| **peer agent session** | mirror session, any harness — Claude Code, Crush, Codex CLI, **Hermes**, KiloCode, DeepSeek | reasoning gaps, semantic-naming drift, harness-assumption drift (env vars and paths one launcher sources and another does not) | contract-correctness against schemas; its own style drift |
| **automated** | `chatgpt-codex-connector`, **CodeRabbit** | schema/field/type mismatches, doc-vs-code contradictions, security flags | semantic intent, naming-convention drift, architectural choices |
| **self** | post-fix re-read | "what I rushed", copy-paste residue, own-style drift | recency blindness |
| **operator (Control)** | DARKXSIDE / POWERFULMOVES | that the task itself was wrong | nothing systematic — a gate, not a scale surface |

The surfaces are not redundant. Skipping one leaves a systematic blind spot, and the operator
surface is the only one that catches "the task itself was wrong" — which is why it is a gate and
not a bottleneck to route around.

## Local / private passes (cheap, on-node, differently biased)

The doc lists three mechanisms, composable. Two are running on SPARK as of 2026-12-31:

```
pmoves-archon-1          Up (healthy)   Archon 0.6.0 — a full agent runtime, not just a service:
                                        /api/conversations* and /api/workflows* can drive a
                                        structured, tool-using review pass against a diff.
                                        Probe GET /api/health and READ THE BODY — the SPA
                                        catch-all answers 200-HTML to any path.
pmoves-hf-agent          Up (healthy)   :8201 model patrol. A DISCOVERY FEED (what models just
                                        became available), explicitly NOT a recommender.
                                        Model selection stays with the reviewing session.
Ollama via TensorZero    per node       private by construction — never leaves the node. The
                                        right pass for topology-, secrets- or security-adjacent
                                        diffs, especially after the 2026-09-04 tailnet-address
                                        leak on a public PR.
coding plans             per harness    MiniMax / GLM-Z.AI / Kimi / Ollama Pro / Alibaba / Claude
                                        Code Max / ChatGPT Business. Keys land per-harness, not
                                        in one tier — resolve from chit/secrets_manifest.yaml.
                                        These leave the node (established commercial channel).
```

**Guardrail, quoted because it is the part people skip:** *"on-node observations are leads, not
verdicts — every finding must be re-verified by a session before it enters the review body. Never
the Control angle; the operator gate stays human."*

## Node state matters when routing a review

`docker ps` on SPARK, 2026-12-31 — 12 healthy agent containers:

```
agent-zero · archon · botz-gateway · botz-mcp-bridge · mesh-agent · gateway-agent
hf-agent · hf-research-agent · flute-gateway · consciousness-service · mai-ui-agent
pmoves-a0-elder-melchor      <- an ELDER-MELCHOR A0 instance is running ON SPARK
```

That last one is a real caveat: it is a peer session available on this node, but it wears another
node's identity and its memory vocabulary is elder's. Treat it as an instance someone else owns
unless the operator says otherwise — same rule as node sovereignty.

## What about the `Pmoves-claude-code-*` repos?

They are a **fifth, optional, CI-integrated surface** — an action that posts review comments from
inside GitHub Actions — not the review *process*. Fold one only after reading its `action.yml` to
learn what it triggers on, what token it needs, and whether it duplicates `chatgpt-codex-connector`.
See `references/embedding-modalities-and-roster.md` § 7 for the 37-repo shortlist logic; the
shortlist is a reading order, never the plan.

## Merge mechanics

```
MERGE_MECHANICS.md:106   "BLOCKED is almost always waiting on review threads, not CI."
                         Check threads first.
PR_CLOSEOUT.md:20        five closeout steps; "Every review thread is resolved in GitHub."
PR_CLOSEOUT.md:45        "Inspect and address review threads"
MAKE_TARGETS.md:262      gate = unresolved review threads, missing or non-green required checks
```

Automated-reviewer threads typically do **not** need explicit resolution — they are inline
comments, not formal review threads (`PAIR_REVIEW_RECIPROCITY.md:154`). Peer-review threads do.
Check which kind you are looking at before spending a pass "resolving" something the API never
counted.
