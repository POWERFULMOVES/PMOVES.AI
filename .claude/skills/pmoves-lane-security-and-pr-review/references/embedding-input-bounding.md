# Bounding embedding input — documents chunk, queries truncate

Two different inputs reach the same embedder and they must be bounded **differently**. Getting
this wrong in either direction is silent: chunking a query degrades retrieval without erroring,
and not bounding a query is the one path that can still overflow a model window.

Measured and landed 2026-12-31 in `Pmoves-cipher` (commits `6ea2cb7c`, `f80a9032`).

## The three ceilings, in the order they bind

| ceiling | value | where | binds what |
|---|---|---|---|
| `MAX_CONTENT_LENGTH` | **10,000 characters** (~2,500 est. tokens) | `src/agent/infra/memory/memory-manager.ts:21`, enforced at 56/76/93 | every *write* (REST + both MCP store tools) |
| `embedLimits().maxTokens` | **3,000 tokens**, overlap rate 0.1 | `src/pmoves/embedding-chunking.ts`, env `PMOVES_EMBED_MAX_TOKENS` | the chunker / query truncator we control |
| `n_ctx` | 8,192 tokens | Ollama's `llama-server -c 8192` child | the backend — 400 if strict, silent head-truncation if permissive |

Consequence that resolved a whole investigation: **no write path can overflow the window**
(10k chars ≈ 2.5k tokens ≪ 8192, and `git log -S MAX_CONTENT_LENGTH` dates that cap to
2026-01-25, older than every suspect image). An `exceed_context_size_error` at 147,995 tokens can
only come from a path with *no* cap — and the only uncapped paths were queries.

## Documents: split, embed each, mean-pool

```ts
// src/pmoves/embedding-chunking.ts
splitForEmbedding(text)   // contract: 3000 tokens, overlap RATE 0.1, whitespace-preferred breaks,
                          // capped chunk count (reports truncation instead of looping)
poolVectors(vectors)      // mean, then L2-normalise — the collection declares cosine, so an
                          // unnormalised mean silently changes the effective metric
```

- One chunk → the old single-request path, unchanged (no regression for short memories).
- N chunks → **sequential** awaits. Fanning out with `Promise.all` queues on the same GPU anyway
  and makes partial failure ambiguous; an ordered loop lets a failed chunk be counted and logged.
  If lint's `no-await-in-loop` fires, disable it *with that reason* on the line, not globally.
- Log the truth: `pmoves-embed: ~16250 est. tokens -> 6 chunks (tensorzero)` plus
  ` WARNING: n chunk(s) failed` when `vectors.length < chunks.length`.

## Queries: truncate the head, ONE call

```ts
// src/pmoves/embedding-chunking.ts
truncateToTokens(text, maxTokens) -> {text, truncated}
//   keep the HEAD; prefer a whitespace boundary only when it is within the last 20% of the cut
//   (otherwise a long unbroken token collapses the budget); floor the budget at 1 so a nonsense
//   value degrades to a few characters instead of throwing or returning the whole string.

// src/pmoves/embedding.ts
async embedQuery(text) {
  const {maxTokens} = embedLimits()
  const bounded = truncateToTokens(text, maxTokens)
  if (bounded.text.trim().length === 0) return null        // no junk vector for an empty query
  if (bounded.truncated) process.stderr.write(`pmoves-embed: query truncated to ~${maxTokens} tokens ...`)
  return (await this.embedTensorZero(bounded.text)) ?? this.embedOllama(bounded.text)
}
```

**Why not chunk a query.** A query is one semantic pointer; mean-pooling its chunks blurs exactly
the specificity that makes it retrieve anything, and a search would cost N sequential backend
calls. Truncation keeps one vector in one call and still cannot overflow. Head, not tail: query
intent (and document identity) is at the front.

## The five call sites that had no bound

```
memory-routes.ts:96      sidecar.embed(q)                       -> embedQuery(q)
mcp-sse.ts:740, 787      sidecar.embed(query)                   -> embedQuery(query)
mcp-sse.ts:833           sidecar.embed(`${query} ${agentId}`)   -> embedQuery(...)
mcp-sse.ts:866           sidecar.embed(query)                   -> embedQuery(query)
```

Rewire **all** of them; leaving one is the whole defect. Verify with
`grep -rn "sidecar.embed(q)\|sidecar.embed(query)" src/pmoves/*.ts` → expect no hits.

## TDD shape that worked

1. New test file `test/unit/pmoves/embedding-query-cap.test.ts`; import the *singleton*
   (`getEmbeddingSidecar()`), not `new EmbeddingSidecar()` — the class is not exported and the
   sibling suite already uses the singleton.
2. Stub `globalThis.fetch`, record `{input, url}` per call (mirror the existing chunking suite).
3. Assertions that catch the real defect class:
   - `calls.length === 1` — a query must **not** fan out into chunks;
   - `countTokens(calls[0].input) <= embedLimits().maxTokens` — the request is actually bounded;
   - head retention: input starts with the marker at the front of the original;
   - empty/whitespace → `null` **and zero** backend calls.
4. Red run should fail on *missing exports*, not on assertions — that proves the module shape.
5. Implement, green, then `npx eslint --fix` (perfectionist/sort-classes and
   padding-line-between-statements are the usual two), `npx tsc --noEmit`.

## Verify against the running service, not just the suite

Tests prove the function; they do not prove the deployment. After rebuilding the container:

```
query: 300,030 chars (~75,007 est. tokens — 9.2x the 8,192 window)
-> HTTP 200 with real results
-> log: pmoves-embed: query truncated to ~3000 tokens (was ~75008); queries are bounded, not chunked
```

The same call shape previously returned
`{"type":"exceed_context_size_error","n_prompt_tokens":147995,"n_ctx":8192}`.
Drive it through the transport the client actually uses — see `scripts/probe-cipher-mcp.sh`
(streamable HTTP JSON-RPC at `:8105/mcp`, SSE parsing, session header). The REST route is capped
at 10k chars and cannot reproduce this.

## Tool traps in this loop

- **`docker exec` without `-i` silently swallows a heredoc.** `docker exec c python - <<'PY' … PY`
  returns empty output and exit 0. Use `docker exec -i c python3 - < script.py` (or `-i` with the
  heredoc). This looks like "the container has no python" and is not.
- **Never `docker cp` a script into a non-root container** — `/tmp` lands root-owned and the
  process hits `Permission denied`. Pipe it on stdin instead.
- Confirm the fix reached the image before claiming deployment:
  `docker exec <c> sh -c 'grep -c embedQuery /app/dist/pmoves/embedding.js'` and
  `docker ps --format '{{.Names}}\t{{.Status}}'`.
- After a submodule commit, the lane's gitlink bump must be followed by **pushing the submodule
  branch first** — a lane whose gitlink names a local-only SHA cannot be pushed or opened as a PR.
