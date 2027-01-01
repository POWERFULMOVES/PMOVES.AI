# Launcher config drift, and the running image that predates your fix

Two failures that look like "the environment is broken" and are actually "you are not running
what you think you are". Both measured on PMOVES-SPARK 2026-12-31.

---

## 1. `crush-pmoves` changes your model without asking

**Operator report:** *"crush settings were changed and running crush-pmoves did not restore what
was running previously, seems like model settings swapped which overrides pmoves launcher."*

The effect is exactly that. The cause is one level down: **the launcher is what swaps it**, and it
cannot restore the old value because the old value was never recorded.

### The chain

```
scripts/crush-pmoves:141
    make -C pmoves crush-bootstrap        # on EVERY launch
        -> pmoves/tools/crush_configurator.py
            -> _fetch_ollama_models()
                 GET http://localhost:11434/api/tags
                 role = "large"  if parameter_size >= 30B  (or unit == "T")
                 else name heuristic, which includes "glm-5"
                 ... then the caller takes the first "large"
```

```python
# crush_configurator.py, abridged — the two rules that decide your model
match = re.match(r"([\d.]+)\s*([A-Za-z]+)", str(param_size))
if match:
    value, unit = float(match.group(1)), match.group(2).upper()
    if unit == "T" or (unit == "B" and value >= 30.0):
        role = "large"
else:
    if any(x in model_id.lower() for x in ["32b", "70b", "120b", "claude", "gpt-4o",
                                           "glm-5", "glm-4.7", "nemotron", "hermes3:70b"]):
        role = "large"
```

### What the live roster actually said

```
$ python3 -c "<load crush_configurator, call _fetch_ollama_models()>"
17 chat-capable models, 10 qualify as LARGE:
  large  glm-5.4:cloud          large  glm-5.3-flash:cloud   large  deepseek-v4.1-flash:cloud
  large  qwen3:30b-a3b-gpu      large  qwen3-coder:30b       large  qwen2.5-coder:32b
  large  qwen3.5:35b-a3b-q8_0   large  qwen3:30b-a3b-q4_K_M  large  kimi-k2.6:cloud
  large  nemotron-3-super:120b
first LARGE -> glm-5.4:cloud
```

`/api/tags` has no meaningful order. Ten candidates satisfy the rule, so the winner is **whatever
the registry returned first** — and pulling one more ≥30B model (or anything matching `glm-5`)
silently changes which model your agent runs on the next launch.

### The diff that proves it

| | `crush.json.bak-20260904-214834` | `~/.config/crush/crush.json` (mtime same minute as launcher) |
|---|---|---|
| large | `ollama / qwen3-coder:30b` | `ollama / glm-5.4:cloud` |
| small | `ollama / qwen3:8b` | `ollama / glm4:9b` |

### The insight worth carrying

> The previous value was an **inference**, not a setting. Re-running the launcher therefore cannot
> restore it — there is nothing recorded to restore *from*.

That reframing is the useful part. "The launcher didn't restore my settings" invites you to hunt
for a missing config file. "The launcher re-derives from an unordered registry" tells you the
value must be *written down* before it can be honoured.

Second-order effect to name when it happens: `glm-5.4:cloud` is a **cloud** model. The reasoning
went to a provider while the memory path stayed local behind an 8192-token ceiling — so a chat-side
"upgrade" changes the failure surface of an unrelated subsystem.

### Inspect without leaking

The config also carries `providers` (API keys) and `mcp` (tokens). Read only `models`, and compare
against the dated backups rather than printing the file:

```python
import json, os, glob
cur = json.load(open(os.path.expanduser("~/.config/crush/crush.json")))
print(json.dumps(cur.get("models"), indent=2))          # models only
for p in sorted(glob.glob(os.path.expanduser("~/.config/crush/*.bak*"))):
    print(p, json.load(open(p)).get("models"))
```

### Fix shape (not a one-line patch — it is a policy choice)

```
a  record   write the resolved large/small into crush.json AND a per-node declaration
            (pmoves/configs/claws/crush-<node>.json already exists per node;
             node-vocabulary.yaml already knows this node's identity)
b  honour   on bootstrap, if a declared pair exists and that model is present, use it and
            do not re-derive
c  stable   if re-derivation is unavoidable, sort candidates deterministically
            (explicit preference list, then name) — never roster order
```

(a)+(b) is the smallest change that stops silent swaps. (c) alone is deterministic but still
silently wrong the moment a better model appears.

---

## 2. The running image is older than the fix you just committed

**Symptom:** a fix is committed, its tests are green, and the live endpoint still fails with the
exact error the fix addressed. The instinct is "the fix is wrong" or "the config didn't take".
Usually it is neither: **the container was built before the commit existed.**

Measured chain, 2026-12-31 — cipher's 3000-token chunking (`6ea2cb7c`, 17 tests green) was
committed and the operator still saw:

```
{"type":"exceed_context_size_error","n_prompt_tokens":147995,"n_ctx":8192}
```

```bash
docker inspect pmoves-cipher-api-1 --format 'created={{.Created}}'
#   created=2026-12-22T12:45:10Z        <- commit is 2026-12-31

docker exec pmoves-cipher-api-1 sh -c 'ls -la /app/dist/pmoves/embedding.js'
#   -rw-r--r-- 1 root root 12249 Dec 22 12:44

docker exec pmoves-cipher-api-1 sh -c 'ls /app/src/pmoves/embedding-chunking.ts'
#   No such file or directory          <- the fix is not in this artifact
```

### The three-line diagnostic

```bash
# 1. when was the artifact built?
docker inspect <container> --format '{{.Config.Image}} {{.Created}}'
# 2. when was the fix committed?
git -C <repo>/<submodule> log -1 --format='%h %ci %s'
# 3. does the BUILT artifact contain the symbol the fix introduced?
docker exec <container> sh -c 'grep -rl "<new-symbol>" /app --include=*.js | head -3'
```

If (2) is later than (1), stop diagnosing code and rebuild. Checking the **built** path
(`/app/dist/…`, `__pycache__`-adjacent compiled output) matters for TypeScript/Python services
where source and artifact are separate; grepping the source tree inside the image proves nothing
about what executes.

### Related trap: the image is the deployment

- `docker compose build <svc>` then `up -d --force-recreate --no-deps <svc>` — a plain
  `restart` reuses the old image layer.
- A rebuild may be **denied**. That is a hard stop: report the stale timestamp, the exact command,
  and leave it. Do not route around it via `docker cp` into a running container — that produces an
  unmanaged artifact that the next recreate silently reverts, which is worse than the stale image
  because it looks fixed.
- State the split explicitly in the report: *"code landed and is tested; the service is running an
  image from before it."*

---

## Why these two belong together

Both are the same claim error: **substituting "what is in the repo" for "what is running"**. One is
config re-derived at launch, the other is code baked at build. Before concluding a fix or a setting
did not work, answer the two questions in order:

```
  is the thing I changed actually what the process reads?   (config: who writes it, when)
  is the thing I changed actually in the artifact running?  (code: build time vs commit time)
```
