# Runtime artifact verification — the thing that runs is not the thing you edited

Measured on PMOVES-SPARK, 2026-12-31, while diagnosing `spark-crush`'s repeated
`400 {"type":"exceed_context_size_error","n_prompt_tokens":147995,"n_ctx":8192}` on Cipher Store.

The lesson is not "rebuild after editing". It is: **three different artifacts can each be stale,
and the one that serves the failing request is usually not the one you reached for.**

---

## 1. The three layers

| layer | artifact | how it goes stale | probe |
|---|---|---|---|
| container image | `/app/dist/...` inside the running container | `docker compose build` not run, or run before the commit | `docker inspect --format '{{.Created}}' <c>` vs the commit date; `docker exec <c> ls -la /app/dist/<file>` |
| in-process server | the MCP/SSE server's own `dist/` (e.g. `Pmoves-cipher/dist/src/app/index.cjs`) | `npm run build` not run — it is a *separate* build from the image | `ls -la dist/src/app/index.cjs`; `grep -c <fix-symbol> dist/<file>` |
| the route you tested | an HTTP endpoint that the failing request never touches | you assumed the REST surface is the only surface | grep the route table **and** the in-process callers |

On this incident: the container was 9 days older than the fix. The third layer was a red herring —
see §2.

## 1a. First, ask which layer the CLIENT actually speaks to

Layer 3 ("the route you tested") has a sibling trap: assuming the client uses the layer you found.
One call settles it:

```bash
python3 -c "
import json,os; d=json.load(open(os.path.expanduser('~/.config/crush/crush.json')))
print(json.dumps({k:v for k,v in d.get('mcp',{}).items() if 'cipher' in k.lower()}, indent=2))"
# -> {"pmoves-cipher": {"type":"http","url":"http://localhost:8105/mcp", ...}}
```

`type: "http"` means the **container** serves the call and no repo-side `dist/` is in the path — so
the `Jun 5` `dist/src/app/index.cjs` (seven months stale, `grep -c splitForEmbedding` = 0) was
irrelevant here. A stdio `dist/` only matters for a `command`-based MCP entry. Rebuilding the
container *was* the complete fix for that transport; rebuilding the local `dist/` was harmless
housekeeping that I initially reported as the fix.

## 2. Trace the request before you rebuild anything

The failing call was a *store*. The route existed at `POST /api/memory`, but its handler was not
the path taken:

```bash
# what routes exist at all
grep -oE '"/api/[a-z/:]+"' <repo>/dist/pmoves/memory-routes.js | sort -u

# who else calls the same internals, WITHOUT going through HTTP
grep -rn "sidecar.embed\|memoryManager.create" src/ | grep -v test
```

`src/pmoves/mcp-sse.ts:821-824`:

```ts
const created = await memoryManager.create({content: enrichedContent, ...})
const embedding = await sidecar.embed(enrichedContent)
if (embedding) await sidecar.storeVector(created.id, embedding, ...)
```

An in-process call means no HTTP middleware and no route-level body validation. **That is still not
enough to explain this incident, and the correction matters more than the original finding.**

The write path has its own hard cap, below the HTTP layer:

```
src/agent/infra/memory/memory-manager.ts:21
  const MAX_CONTENT_LENGTH = 10_000          // 10k characters max per memory
  enforced at lines 56, 76, 93 (.max(...))   // every create path

git log -S MAX_CONTENT_LENGTH -- src/agent/infra/memory/memory-manager.ts
  -> 92110661  2026-01-25
```

The cap predates the 2026-12-22 image, so **no build** could have passed a 147,995-token write
through `pmoves_cipher_store` *or* `pmoves_cipher_session_save`. Proven empirically: both tools
reject an oversized payload with `{"code":"too_big","maximum":10000,"path":["content"]}`. ~2,500
tokens cannot reach an 8192-token ceiling.

The uncapped embeds are the **queries**:

```
memory-routes.ts:96          sidecar.embed(q)
mcp-sse.ts:740, 787          sidecar.embed(query)
mcp-sse.ts:833               sidecar.embed(`${query} ${agentId}`)
mcp-sse.ts:866               sidecar.embed(query)
```

None validates length. An oversized search/recall query is the only remaining explanation for
147,995 tokens, and capping those five sites is the live fix. **Generalise: when a size error
appears, enumerate every call site of the embedder and check each one's validator — the failing
one is usually not the write.**

## 3. The wrong-surface trap (this one produces confident wrong answers)

Testing `POST /api/memory` directly with a 160,000-char payload returned:

```json
{"code":"too_big","maximum":10000,"type":"string","inclusive":true}
```

10,000 **characters** ≈ 2,500 tokens. That route *cannot carry* the payload that failed, so a test
against it can neither reproduce the bug nor prove the fix. Before testing, ask: **is the surface
I am about to call capable of the failing input at all?** A validator limit, a proxy cap, or a
schema `maxLength` is a cheap tell that you are in the wrong place.

## 4. Per-layer staleness probes (copy/paste)

```bash
# 1. when was the running container built, and what is in it?
docker inspect <container> --format 'created={{.Created}}  image={{.Config.Image}}'
docker exec <container> sh -c 'ls -la /app/dist/pmoves/ | head'
docker exec <container> sh -c 'grep -c <fix-symbol> /app/dist/pmoves/<file>'   # 0 => stale

# 2. is the local build output newer than the source change?
ls -la dist/src/app/index.cjs dist/pmoves/<file>
grep -c <fix-symbol> dist/pmoves/<file>

# 3. which compose invocation is sanctioned (do not hand-assemble --env-file)
make -C pmoves -p -n 2>/dev/null | grep -E '^(PROJECT|STACK_FILES|COMPOSE_ENV_FILES) ?[:+?]?='
# then reuse that exact string; `docker compose config` fails without it
# (e.g. "required variable MINIO_USER is missing a value: Run make brand-defaults")

# 4. restart the PROCESS, not just the container
ps aux | grep -E "<server-entry>" | grep -v grep    # the MCP server is a separate process
```

A rebuild that is never restarted changes nothing for an already-running process, and Docker's
`restart: unless-stopped` will happily keep serving the old artifact.

## 5. Secrets: test the live API without leaking or self-sabotaging

Corrupting your own command is the real hazard — a secret written into a shell string can be
redacted mid-flight, deleting a quote and producing a syntax error while the value never arrives.

```bash
umask 077
docker exec <container-that-has-it> printenv <VAR> > /tmp/keyfile   # or read .env.local in python
python3 - <<'PY'
import json, urllib.request
key = open("/tmp/keyfile").read().strip()          # never echoed, never in argv
req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                             headers={"api-key": key, "Content-Type": "application/json"},
                             method="POST")
with urllib.request.urlopen(req, timeout=300) as r:
    print(r.status, json.loads(r.read()))
PY
```

- curl alternative: `-H @/tmp/headerfile` keeps the header out of argv and out of the transcript.
- Verify auth shape by trying both `Authorization: Bearer <t>` and the service's own header
  (`x-cipher-token`, `api-key`, …) — the 401 body usually names what it wants
  (`{"error":"Unauthorized — Bearer token required"}`).
- When reporting, print **presence and length** only: `key present (43 chars)`.
- A masking `sed` written against the wrong shape leaks a prefix
  (`QDRANT__SERVICE__API_KEY=***`). If you cannot mask it reliably, do not print the line at all.

## 6. "The model changed by itself" — launcher inference

Report: *"crush settings were changed and running crush-pmoves did not restore what was running
previously … model settings swapped which overrides pmoves launcher."*

Cause is upstream of any settings file:

```
pmoves/scripts/crush-pmoves:141   make -C pmoves crush-bootstrap      # EVERY launch
  -> pmoves/tools/crush_configurator.py::_fetch_ollama_models()
       GET localhost:11434/api/tags
       role = "large" if parameter_size >= 30B or unit == "T"
              else name heuristic — includes "glm-5"
       pick = first match
```

Measured roster on that node: **17 chat models, 10 qualify as large**, first pick
`glm-5.4:cloud`; `crush.json` had silently gone `qwen3-coder:30b`/`qwen3:8b` →
`glm-5.4:cloud`/`glm4:9b`. Selection is **order-dependent over an unordered source**, and the
previous choice was never recorded — only inferred — so re-running the launcher cannot restore it.

The defect was worse than the report: `models[0]` put a **small** model (`glm4:9b`) in the "large"
slot, which a unit test caught immediately.

**Landed 2026-12-31** (`pmoves/tools/crush_configurator.py`, tests in
`pmoves/tests/test_crush_model_selection.py`):

```
PMOVES_CRUSH_LARGE / PMOVES_CRUSH_SMALL = "provider:model"
    -> wins over every heuristic, including TensorZero
    -> malformed / unknown provider / unoffered model FALLS THROUGH, never raises
       (it runs in the launcher; raising means the operator gets no harness)

_pick_for_role(models, role)
    -> prefer a model whose inferred role matches the slot, then sort by id
    -> same model set always yields the same choice
```

Pin the operator's real intent with `make -C pmoves env-local-set KEY=PMOVES_CRUSH_LARGE`
(value `zai:glm-5.2`), `PMOVES_CRUSH_SMALL=zai:glm-5-turbo`. `crush.json` already carried a `zai`
provider (`https://api.z.ai/api/coding/paas/v4`, `glm-5.2` at 500k context) — the launcher simply
had no way to say "use it".

**Stability is not correctness.** Unpinned, the repaired selector resolves to
`deepseek-v4.1-flash:cloud` on that node purely because it sorts first among large-role models.
Deterministic, still arbitrary. The pin is what records a decision; the sort only stops the
silent drift.

Generalise: any bootstrap that derives config from a **live** registry (`/api/tags`, a model list,
a service catalog) will silently change that config when the registry changes. Look for the
derivation before blaming a config file, and fix it with an explicit decision *plus* a
deterministic fallback.

## 7. z.ai is half-wired already — check before adding a provider

`pmoves/scripts/crush-env.sh:118-132` bridges the naming gap:

```
# PMOVES calls it Z_AI_API_KEY, Crush reads ZAI_API_KEY — one underscore apart, so Crush could
# never see a key env.shared already carried — which is why a key got pasted into crush.json
if [ -z "${ZAI_API_KEY:-}" ] && [ -n "${Z_AI_API_KEY:-}" ]; then export ZAI_API_KEY=...; fi
```

`Z_AI_API_KEY` is present in `env.tier-llm` and `env.shared`. So the **credential path exists**;
what is missing is the **option**: the configurator only reads Ollama, so a z.ai coding-plan
provider (`base_url` + `ZAI_API_KEY`) is invisible to it. Adding a provider option is a
configuration-surface change, not a secrets change — check presence with
`grep -qE '^(Z_AI_API_KEY|ZAI_API_KEY)=' <file> && echo present` and never print the value.

## 8. Registering a harness in PMOVES-registry

`PMOVES-registry/` in the checkout is the **ACP** registry fork (44 entries, `POWERFULMOVES/PMOVES-registry`):

```
<id>/agent.json    id (lowercase, hyphens, must match dir) · name · version (plain semver at root)
                   description · repository · authors · license · distribution{binary|npx|uvx}
                   optional "preview" block — exactly {version, distribution}, npx/uvx only
<id>/icon.svg      16x16, monochrome, fill="currentColor"
```

`crush-acp/` is the closest template (same harness family, fork-hosted binary distribution with
per-OS archives + sha256). Build/validate with
`uv run --with jsonschema .github/workflows/build_registry.py [--dry-run]`; `SKIP_URL_VALIDATION=1`
for local work. There is **no `pmoves/` entry yet** — that is the slot for "add pmoves to and link
to PMOVES-registry".

## 9. Running a probe *inside* a container without fighting ownership

Four failures in one session, all avoidable:

| symptom | cause | fix |
|---|---|---|
| `python3: can't open file '/tmp/pm.py': [Errno 13] Permission denied` | `docker cp` preserves host ownership; the container runs non-root | don't copy — feed on **stdin** |
| `sh: 1: python3: not found` | you picked a node-based container (cipher-api is node) | run from a Python container already on the service network (an extract-worker, langeform, etc.) |
| empty output, exit 0 | `docker exec` without `-i` cannot read a heredoc | `docker exec -i` |
| auth failure reaching the datastore | wrong network | `docker run --rm --network <the service's network>` |

The working pattern, no temp files and no ownership problem:

```bash
docker exec -i <python-container-on-the-right-network> python3 - --self-test < scripts/my_probe.py
```

It reads the program from stdin, keeps `sys.argv` (`--self-test` still arrives), and needs no
writable path. Prefer it over `docker cp` for anything throwaway. When the script needs a secret,
pick a container that **already has it in its environment** (`docker exec <c> printenv <VAR>` for
presence) rather than injecting the value through the shell — see §5.

## Provenance

Operator log 2026-12-31 (cipher 400; crush model change; *"lets rebuild cipher"*). Measured:
`docker inspect pmoves-cipher-api-1` (created 2026-12-22) and `/app/dist/pmoves/embedding.js`
(Dec 22) vs. submodule commit `6ea2cb7c`; `dist/src/app/index.cjs` dated Jun 5 with
`grep -c splitForEmbedding` = 0; `POST /api/memory` → `{"code":"too_big","maximum":10000}`;
`mcp-sse.ts:821-824`; `crush-pmoves:141`; `crush_configurator._fetch_ollama_models` role rules and
the live 17-model roster; `crush.json` vs `crush.json.bak-20260904-214834`; `crush-env.sh:118-132`;
`PMOVES-registry/crush-acp/agent.json` + `AGENTS.md`.

Corrections made after the first draft, both by later measurement: `crush.json`'s `mcp.pmoves-cipher`
is `type: "http"` to `localhost:8105/mcp` (so the repo `dist/` was never in crush's path), and
`memory-manager.ts:21 MAX_CONTENT_LENGTH = 10_000` dates to `92110661` (2026-01-25), predating the
2026-12-22 image — so the write paths cannot produce the observed token count and the five query
embeds are the real target. A checkpoint saved through the rebuilt path returned
`{"embedded": true, "id": "mgrImY_45x1k"}`, which is the end-to-end proof for the transport that is
actually used.
