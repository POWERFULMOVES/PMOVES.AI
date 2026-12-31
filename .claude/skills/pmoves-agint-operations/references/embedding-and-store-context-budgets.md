# Embedding & memory-store context budgets

A memory that stores and looks healthy but was embedded from only the *head* of its content is
worse than one that fails loudly: nothing errors, the row exists, and retrieval simply never
returns it for anything in the tail. This reference is about telling those two outcomes apart
and where the fix belongs.

## Two symptom shapes, one defect

Measured 2026-12-31 on PMOVES-SPARK, same oversized payload, two different backends:

| backend policy | shape |
|---|---|
| strict (refuses over-long input) | `HTTP 400` `{"error":{"code":400,"message":"request (147995 tokens) exceeds the available context size (8192 tokens), try increasing it","type":"exceed_context_size_error","n_prompt_tokens":147995,"n_ctx":8192}}` |
| permissive (truncates, `-c 8192`) | `HTTP 200`, a perfect 2560-d vector — built from the first 8192 tokens only |

The `exceed_context_size_error` envelope with `n_prompt_tokens` / `n_ctx` is **llama.cpp**
(`llama-server`), not Ollama's own HTTP error surface — which is the clue that the ceiling lives
in a model server process, not in the service that called it.

```bash
ps aux | grep -i "llama-server" | grep -v grep
# ollama ... llama-server --model <blob> --port <p> --host 127.0.0.1 \
#   -c 8192 -np 1 --embedding -b 2048 -ub 2048 -ngl 999        <- the 8192
```

## Never accept 200 as "the whole content was embedded"

`HTTP 200` proves a vector came back, nothing more. `scripts/probe_embed_context.py` answers the
real question by embedding a fixed head, then the same head plus growing tails, and comparing:

- cosine ≈ 1.0 as the tail grows → the tail is being **discarded** (silent truncation)
- cosine drops as the tail grows → the tail is represented
- an HTTP error → the backend is strict; capture the reported `n_ctx`

Run it against the endpoint the service actually uses, not the one you assume. Two Ollama-shaped
instances can coexist with different context and different pulled models:

```bash
ss -ltnp | grep <port>                       # who owns the port you are about to hammer
docker port <ollama-container>              # container 11434/tcp may publish elsewhere (e.g. 0.0.0.0:11435)
docker exec <api-container> env | grep -iE "EMBED|OLLAMA|TENSORZERO"
```

## Where cipher embeds (PMOVES)

- `Pmoves-cipher/src/pmoves/embedding.ts` — `EmbeddingSidecar.embed(text)` calls
  `embedTensorZero(text)` and falls back to `embedOllama(text)`. Both send the **entire string in
  one request**; there is no splitting, no size check, no chunk metadata.
  `storeVector()` writes named vectors into Qdrant collection `pmoves_cipher_memory`
  (`dense` + `bm25`), so one row = one vector.
- `Pmoves-cipher/src/pmoves/mcp-sse.ts` — tool catalog / MCP boundary. A guard here would stop
  the 400 with a clear message but would **not** fix silent truncation, because the truncation
  happens inside the model server after the request is accepted.
- Fix belongs at the embedding layer; a boundary guard is a cheap second layer, not the fix.

Relevant runtime facts seen on SPARK (re-measure, don't assume): `EMBEDDING_BACKEND=tensorzero`,
`EMBEDDING_DIM=2560`, `OLLAMA_URL=http://host.docker.internal:11434`,
`TENSORZERO_URL=http://tensorzero-gateway:3000`, `PMOVES_EMBED_TIMEOUT_MS=30000`.

## Editing Pmoves-cipher: its own AGENTS.md governs

The submodule has a stricter contract than the parent repo:

- **Strict TDD is mandatory — failing test first.** Writing implementation and tests together, or
  implementation first, violates it. Step 2 of the loop is *running* the test and seeing it fail
  for the right reason (module missing, not syntax).
- **Outside-in**: start from the consumer (oclif command / REPL / MCP tool), define the minimal
  interface, then implement. Entities designed before a consumer exists get flagged.
- chai + mocha, `ts-node` via `.mocharc` (`node-option: loader=ts-node/esm`), tests under
  `test/unit/`, `test/integration/`, `test/learning/`. Run from repo root:

  ```bash
  npx mocha --forbid-only "test/unit/pmoves/<name>.test.ts"
  ```

- Style: `import {expect} from 'chai'` (no inner spaces), `type` for data shapes, `interface` for
  behavioural contracts, `??` not `||`, no `any`, object params beyond 3 args.

## Fix shape (already reasoned — don't redesign)

1. **split to fit** — char budget from env with a floor (`PMOVES_EMBED_MAX_CHARS`, reject absurd
   values), overlap strictly smaller than the budget.
2. **embed each piece** — same TensorZero→Ollama fallback order per chunk; a failed chunk should
   not discard the successful ones, but must be reported on stderr.
3. **mean-pool, then L2-normalise** — keeps one vector per memory, so Qdrant's single `dense`
   named vector still works and dimension stays 2560.
4. **cap chunk count** (`PMOVES_EMBED_MAX_CHUNKS`) and *say so loudly* when the cap clips, rather
   than silently embedding the first N pieces.
5. **single chunk passes through unchanged** — small memories must keep byte-identical vectors;
   pooling machinery must not perturb the common case.
6. Prefer breaking on whitespace so a chunk boundary does not split a word when a boundary is
   available.
