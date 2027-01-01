# `provider-activate` — reviewed before firing

**Written:** 2026-12-31 · **By:** KEEL (`spark-keel`, PMOVES-SPARK) · **Status:** reviewed, hazard guarded, road **not** fired

---

## Why this review exists

Operator: *"lets proceed with road after checking before proceeding as repo is moving … the cascade
itself will need review as there are easier ways to generate and supply keys and variables."*

The road is `make -C pmoves provider-activate PROVIDER=zai`, which runs
`python -m pmoves.tools.provider_cascade activate`. `provider-check` had already shown the five
steps; what it does *not* show is what those steps write. Reviewing before firing found one live
hazard, one blocker, and one ambiguity.

---

## The five steps, as measured by `provider-check PROVIDER=zai`

```
  [1] Secrets      write Z_AI_API_KEY to env.shared, run secrets-funnel
  [2] TZ config    add/verify 7 models: chat_zai, chat_zai_glm, …glm51, glm52, glm53, glm5_turbo, glm5v_turbo
  [3] Lane assign  update 5 functions: agent_zero, archon_code_review, archon_work_orders,
                   coding_glm, coding_kilocode  (10 suggestions / missing variants)
  [4] Stacks       glm_coding_plan ACTIVATED (fn coding_glm, fallback qwen3-coder:30b)
  [5] NATS         publish claw.provider.activated.v1
```

---

## F1 — the key is already supplied, so `KEY=` is not needed (and should be avoided)

```
  pmoves/env.shared      Z_AI_API_KEY  present (non-empty)
  pmoves/env.tier-llm    Z_AI_API_KEY  present (non-empty)
  pmoves/.env.local      absent
```

`mk/provider.mk:22-24` passes `--key` **only if set**, and `provider_cascade` has a validate path
for an already-present key. So the correct invocation is the bare one:

```bash
make -C pmoves provider-activate PROVIDER=zai        # no KEY=
```

That is also the safer form: a key on a command line lands in shell history and in any process
listing, and this session has already lost time twice to a secret being redacted mid-command.

---

## F2 — BLOCKER: the road cannot write TOML on this node

```
  pmoves/Makefile  PYTHON = python3
  python3 -c 'import toml'   ->  ModuleNotFoundError
  provider_cascade._save_tz_config()  ->  raises "python package 'toml' is required"
```

`_load_tz_config()` falls back to stdlib `tomllib`, so reads work and the dry run passes. Only the
**write** needs the third-party `toml` package, which is absent. So today the cascade would stop at
step 2 — safely, but it would not complete.

---

## F3 — SEVERE (latent, and now guarded): that write destroys the registry contract

`_save_tz_config()` wrote with a whole-file `toml.dump(config, handle)`. TOML carries no comments,
so re-serialising from a parsed dict discards every comment in the target file:

```
  pmoves/tensorzero/config/tensorzero.toml
    2,048 lines · 399 comment lines · the marker pair
      # BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)
      # END   REGISTRY-MANAGED MODELS

  provider_cascade.py mentions "REGISTRY-MANAGED": 0 times
  tz_registry_sync.py  is the tool that owns that region and states the contract:
    "the static file owns everything outside the marker pair; the registry owns everything inside"
    and it raises  "REGISTRY-MANAGED MODELS markers missing or malformed"  once they are gone
```

F2 is what makes F3 dangerous rather than theoretical: the obvious way to unblock the road is
`pip install toml`, and that arms a write which deletes 401 lines of comment-and-contract and
breaks `tz_registry_sync.py` — whose failure appears two tools downstream of the cause.

**Guarded, TDD, commit pending:**

```
  pmoves/tests/test_provider_cascade_markers.py     3 tests
    refuses to rewrite a marker-carrying config (and asserts dump() is never reached)
    still writes a config with no marker pair
    refuses when the markers are malformed (BEGIN without END)
  pmoves/tools/provider_cascade.py::_save_tz_config  fail-closed guard naming the convention,
                                                     the cost, and the tool that owns the region
```

Verified against the real file, not a fixture:

```
  target: pmoves/tensorzero/config/tensorzero.toml  2048 lines  sha 2317daeb…
  REFUSED ✓   dump() reached: 0   file unchanged: True (2048 lines, markers intact)
```

---

## F4 — AMBIGUITY: which tree does the cascade edit?

```
  pmoves-tensorzero-gateway-1 mount:
    /home/powerfulmoves/agent-zero/PMOVES.AI/pmoves/tensorzero/config -> /app/config
```

The **running** gateway reads the **live** tree. And the live tree is **21 commits behind**
`origin/main` (lane is 0 behind, 26 ahead). So:

- activating inside the lane worktree writes a config the running stack does not read — no effect;
- activating inside the live tree edits a file that is 21 commits stale, and the next
  checkout/sync of that tree silently reverts it.

"Repo is moving" is therefore literal for this road: the file it mutates is behind, and the tree
that consumes it is not the tree under review.

---

## Recommended order

```
  1  resolve F2+F3 properly — do NOT `pip install toml` into the system interpreter
     the durable fix is a marker-preserving splice, because the registry owns that region:
       provider_cascade writes: secret · registry rows · lane assignments · NATS
       tz_registry_sync owns:    tensorzero.toml, inside the marker pair
     Splitting responsibility that way removes the whole hazard class instead of guarding it.
     Until then the guard makes the road fail loudly at step 2, which is the correct behaviour.
  2  settle F4 — either
       (a) bring the live tree current, then activate there, or
       (b) activate in the lane and copy the resulting tensorzero.toml into the live tree as a
           reviewed step, with the diff attached
  3  fire the road WITHOUT KEY=:   make -C pmoves provider-activate PROVIDER=zai
  4  verify: provider-list shows zai active · tensorzero.toml still carries both markers ·
     comment-line count still ~399 · gateway reloads and serves chat_zai_glm52
  5  after the fact, re-run provider-check to confirm the cascade is idempotent rather than
     additive-by-accident
```

Step 4's marker check is not bureaucratic: it is the same assertion the new test makes, applied to
the live artifact.
