# Crush 400s, the model swap, and the PR-flOO$ Known Roads

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** two diagnoses + one review. One fix deliberately NOT applied.

---

## 1. Why `spark-crush` gets 400 on Cipher Store

The operator's log:

```
Pmoves Cipher → Pmoves Cipher Store {"agentId":"spark-crush","category":"agent_checkpoint"...}
... waiting ...  ERROR Bad Request
{"error":{"code":400,"message":"request (147995 tokens) exceeds the available context size
 (8192 tokens), try increasing it","type":"exceed_context_size_error",
 "n_prompt_tokens":147995,"n_ctx":8192}}
```

That is the exact defect fixed this session in `Pmoves-cipher/src/pmoves/embedding.ts` — `embed()` used to send the whole string to the backend with no size handling. But the **running container is older than the fix**:

```
  docker inspect pmoves-cipher-api-1   image=pmoves-cipher-api   created=2026-12-22T12:45:10Z
  docker exec ... ls /app/dist/pmoves/   embedding.js  dated Dec 22 12:44
  docker exec ... ls /app/src/pmoves/embedding-chunking.ts   -> No such file or directory
```

So `spark-crush` is calling the pre-fix code path. The fix exists in the submodule at `6ea2cb7c` (17 tests green, lint and typecheck clean) and is **not deployed**.

**The one action needed** — rebuild and restart, from the live tree whose submodule already carries `6ea2cb7c`:

```
  docker compose -p pmoves --project-directory pmoves \
    --env-file pmoves/env.shared --env-file pmoves/env.tier-data --env-file pmoves/env.tier-supabase \
    --env-file pmoves/env.tier-api --env-file pmoves/env.tier-llm --env-file pmoves/env.tier-worker \
    --env-file pmoves/env.tier-media --env-file pmoves/env.tier-agent --env-file pmoves/env.tier-ui \
    --env-file pmoves/env.tier-supabase.urlencoded \
    -f pmoves/docker-compose.yml build cipher-api
  # then
  docker compose ... up -d --force-recreate --no-deps cipher-api
```

I stopped here because the build was denied. Nothing else in this session touches cipher-api.

Worth noting what the 147,995 tokens were: a **session checkpoint**. Cipher's own checkpoint path is what overflows first, which means the failure mode is "the agent cannot save its own memory" — the worst place for a silent ceiling.

## 2. Why the Crush models changed under the launcher

The operator's read — *"model settings swapped which overrides pmoves launcher"* — is right about the effect and one step off about the cause. The launcher is what does it.

`crush-pmoves` (a delegate to the tracked `pmoves/scripts/crush-pmoves`) runs **`make -C pmoves crush-bootstrap` on every launch** (line 141), and the bootstrap path reaches `pmoves/tools/crush_configurator.py`, which derives the model roster from the live Ollama:

```
  _fetch_ollama_models():
      GET http://localhost:11434/api/tags
      role = "large" if parameter_size >= 30B or unit == "T"
      else name heuristic — includes "glm-5" in the large list
```

Measured against this node's live roster:

```
  17 chat-capable models, 10 qualify as LARGE:
    small  glm4:9b            large  glm-5.4:cloud        large  glm-5.3-flash:cloud
    small  qwen3:8b-gpu       large  deepseek-v4.1-flash:cloud
    small  qwen3:8b           large  qwen3:30b-a3b-gpu     large  qwen3-coder:30b
    small  gemma4:26b         large  qwen2.5-coder:32b    large  qwen3.5:35b-a3b-q8_0
    small  hermes3:8b         large  qwen3:30b-a3b-q4_K_M large  kimi-k2.6:cloud
    small  llama3.2:3b        large  nemotron-3-super:120b
  first LARGE -> glm-5.4:cloud
```

And the file agrees with that inference:

| | `crush.json.bak-20260904-214834` | `~/.config/crush/crush.json` (mtime 2026-12-31 17:52) |
|---|---|---|
| large | `ollama / qwen3-coder:30b` | `ollama / glm-5.4:cloud` |
| small | `ollama / qwen3:8b` | `ollama / glm4:9b` |

**The mechanism, stated plainly:** selection is *order-dependent over an unordered roster*. `ollama list` / `/api/tags` has no meaningful order, ten models qualify as "large", and the pick is simply the first one returned. Pulling any new ≥30B or `glm-5*` model silently changes which model Crush runs — and re-running `crush-pmoves` cannot restore the old choice, because the old choice was never recorded anywhere. It was an inference, and the inference inputs changed.

That also explains the second-order symptom: `glm-5.4:cloud` is a **cloud** model, so the session went out to a provider while the memory path stayed local with an 8192-token ceiling.

**What would make it deterministic** (not done — needs a decision):

```
  a  record the choice: write the resolved large/small into crush.json AND into a
     per-node declaration (pmoves/configs/node-vocabulary.yaml already knows this node;
     pmoves/configs/claws/ already carries per-node crush configs such as crush-4090.json)
  b  honour it on bootstrap: if a node declares a large/small model and that model is
     present, use it and do not re-derive
  c  if re-derivation must happen, make it stable — sort the candidates (explicit
     preference list, then name) instead of taking roster order
```

(a) and (b) together are the smallest fix that stops silent swaps; (c) alone would make it deterministic but still silently wrong when a new model is better.

## 3. PR flow Known Roads — reviewed, and they are intact

I checked these because I expected drift; there is none. Two of my own preliminary greps said "missing" and both were wrong — the targets live in `pmoves/mk/preflight.mk`, not the main `Makefile`, and `make` resolves them.

**The gate** (`MERGE_MECHANICS.md`):

```
  required_status_checks.strict     true
  required contexts                 python-tests · hardening-validation · verify · submodule-gitlink-gate
  also reported                     merge-decision · verifier-gate
  rulesets                          carry ZERO status checks — do not rely on them
```

**The closeout contract** (`PR_CLOSEOUT.md`) — eight conditions, all fail-closed:

```
  1  open, non-draft, targets main, mergeable
  2  reviewed head SHA == live head SHA
  3  branch current with main (BEHIND / DIRTY / UNKNOWN all block)
  4  no unchecked "- [ ]" tasks in the PR body
  5  every review thread resolved in GitHub
  6  every required check green, every Actions check settled
  7  any allowed advisory failure named explicitly
  8  CHANGES_REQUESTED always blocks; --admin may bypass only the documented
     self-authored CODEOWNER deadlock
```

**Pitfalls worth carrying** (`MERGE_MECHANICS.md`):

```
  · --admin bypasses checks AND reviews — it is ONE flag, not two
  · a checks query that selects only SUCCESS contexts returns empty, so five green
    plus one MISSING reads as all-clear. Filter must include merge-decision|verifier-gate
  · BLOCKED with green checks is almost always unresolved review threads, not CI
  · recovery: gh pr update-branch N -> wait -> verify green -> merge -> next
```

**The targets** (`mk/preflight.mk`, all resolve):

```
  make pr-closeout-audit   PR=<n> EXPECTED_HEAD=<full-sha>
  make pr-closeout-merge   PR=<n> EXPECTED_HEAD=<full-sha> CONFIRM="MERGE #<n> @ <full-sha>"
  make pr-monitor-chit-packet          # CHIT-encode the learnings markdown
  make floos-status
  make floos-pr-monitor-validate
  make floos-pr-monitor-resolve
  make floos-pr-monitor-run-dry
```

Docs and targets agree 1:1 on the four `floos-*` entries. `floos-pr-closeout-audit` does **not** exist — and is not documented either, so that was my error in assuming it, not drift.

**The PR-flOO$ pairing** (`configs/skill-pairings.yaml` → `pr-monitor-graphiti-chit`):

```
  pr-monitor  ->  pr-hedge-trim  ->  pr-learnings-encode
  subject      skills.pipeline.pr-monitor-graphiti-chit.v1
  hooks        ops.pr.monitor.completed.v1 · ops.pr.trim.completed.v1
               ops.pr.learnings.encoded.v1 · ops.pr.monitor.failed.v1
  tools        pmoves/tools/pr_monitor.py (30 KB) · pmoves/tools/pr_hedge_trim.py (24 KB)
```

**Relevance to this lane:** the lane changes a submodule gitlink (`Pmoves-cipher` → `6ea2cb7c`), which is exactly what `submodule-gitlink-gate` validates, and its head SHA must be pinned for `EXPECTED_HEAD` or the closeout audit fails closed on condition 2. Both are satisfied by construction here — the gitlink bump is its own commit (`f24f90842`) with the submodule pinned by commit, not by branch.

## Provenance

Operator log pasted 2026-12-31 (cipher 400, 147,995 tokens / 8,192 ctx; crush model change). Measured: `docker inspect pmoves-cipher-api-1` (created 2026-12-22) and `/app/dist/pmoves/embedding.js` (Dec 22); submodule HEAD `6ea2cb7c`; `crush-pmoves:141` → `make crush-bootstrap`; `crush_configurator.py::_fetch_ollama_models` role rules; live `/api/tags` roster (17 models, 10 large, first `glm-5.4:cloud`); `crush.json` vs `crush.json.bak-20260904-214834`; `mk/preflight.mk` for all eight targets; `MERGE_MECHANICS.md`, `PR_CLOSEOUT.md`, `MAKE_TARGETS.md`; `skill-pairings.yaml` `pr-monitor-graphiti-chit`. Two of my own intermediate conclusions (missing closeout targets, missing floos targets) were wrong and are corrected here rather than dropped. Attested by `spark-keel`, card `…0058`.

---

## UPDATE (2026-12-31, later the same day) — the diagnosis in §1 was half wrong

§1 concluded the 400 was a stale image and that rebuilding would fix it. The rebuild was
necessary and **was not sufficient**, and the real cause is different:

**The 147,995 tokens could not have come from a write at all.** `memory-manager.ts:21`
(`MAX_CONTENT_LENGTH = 10_000` **characters**, enforced at lines 56/76/93, added `92110661`
on **2026-01-25**) bounds every write — store and session-save alike — at ~2,500 tokens. That
cap predates the 2026-12-22 image, so no build could have accepted a bigger write. Proved by
calling both MCP tools with a large payload: `too_big`, `maximum 10000`, `path ["content"]`.

The uncapped paths were the five **query** embeds — `memory-routes.ts:96` and
`mcp-sse.ts:740/787/833/866`. Fixed in `f80a9032` (`embedQuery` + `truncateToTokens`), and
verified against the running service: a 300,030-char query (~75,007 est. tokens, 9.2× the 8,192
window) returns **HTTP 200** with results and logs
`pmoves-embed: query truncated to ~3000 tokens (was ~75008); queries are bounded, not chunked`.

Also corrected here: crush's cipher MCP is `{"type":"http","url":"http://localhost:8105/mcp"}` —
HTTP to the container, so the stale repo `dist/src/app/index.cjs` was a red herring and no stdio
MCP restart was needed.

§2's model findings stand, and the repair landed: `PMOVES_CRUSH_LARGE` / `PMOVES_CRUSH_SMALL`
(`provider:model`) now win over every heuristic, and `_pick_for_role()` replaces `models[0].id`
with role-aware, id-sorted selection (the old code could put a *small* model in the "large" slot).
6 new tests + 15 existing crush tests green.

§3's PR Known Roads stand. One addition that changes the push order — see
`pmoves/docs/operations/` and `validate_submodule_gitlinks.sh:114`: a gitlink that is **ahead** of
the tracked branch (`PMOVES.AI-Edition-Hardened`) fails as *"commits not merged to the tracked
branch (off-strategy)"*. So the `Pmoves-cipher` PR must **merge** before the lane gitlink can
pass the gate — pushing the branch is necessary but not sufficient. Related: `Pmoves-cipher` no
longer has a `main`; the default is `PMOVES.AI-Edition-Hardened`, and a stale local `origin/main`
ref made the branch look 3,153 commits ahead until `git fetch --prune` deleted it.
