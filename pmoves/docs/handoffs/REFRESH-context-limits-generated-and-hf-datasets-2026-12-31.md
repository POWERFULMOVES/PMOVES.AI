# REFRESH — the context limit must be GENERATED, not hardcoded; and HF is where CONCH results persist

**Written:** 2026-12-31 · **By:** KEEL (PMOVES-SPARK node resident, `spark-keel`) · **Status:** design + measured findings; two implementation lanes proposed, neither started
**Operator, verbatim:** *"1 review against latest cipher docs and plan docs for refresh i updated repo foldin list note.md 2 should live where it needs to cipher repo hirag ollama supabase we need to have way of generating so not hard coded we are integrating with huggingface and this should be explored this way we can save our datasets conch pipeline results for grounded personas and 3rd ref which still needs to be done on node"*

---

## 1. The defect that opened this

A `pmoves_cipher_store` call on a crush session failed with:

```json
{"error":{"code":400,"message":"request (147995 tokens) exceeds the available
 context size (8192 tokens), try increasing it","type":"exceed_context_size_error",
 "n_prompt_tokens":147995,"n_ctx":8192}}
```

Measured on this node, 2026-12-31, rather than inferred:

| probe | result |
|---|---|
| `ps aux` → Ollama's child process | `llama-server ... -c 8192 -np 1 --embedding -b 2048` — the 8192 in the error is **this**, i.e. the embedding model's llama.cpp context |
| host Ollama `:11434/api/embed`, 780k chars (~195k tokens) | **HTTP 200**, 2560-d vector — silently built from the first 8192 tokens only |
| container Ollama `:11435/api/embed` | 404, model not pulled — not the caller |
| TensorZero `:3030/openai/v1/embeddings`, 78k chars | 200 |
| cipher-api env | `EMBEDDING_BACKEND=tensorzero`, `OLLAMA_URL=http://host.docker.internal:11434`, `TENSORZERO_URL=http://tensorzero-gateway:3000` |

`src/pmoves/embedding.ts` passes the caller's string straight through:

```ts
async embed(text: string): Promise<EmbeddingResult | null> {
  const tzResult = await this.embedTensorZero(text)   // whole text, one request
  if (tzResult) return tzResult
  return this.embedOllama(text)                        // whole text, one request
}
```

So the same input produces two different symptoms depending on the backend's truncation policy, and which one you get is an accident of configuration:

- **strict backend** (z890 / llama.cpp refusing oversize): HTTP 400, the store fails loudly — what the crush session saw
- **this node** (Ollama truncating): HTTP 200 with a valid vector describing ~4% of the content — the memory stores, looks healthy, and is unreachable by anything in its tail

The quiet one is the dangerous one. A loud 400 costs a retry; a truncated vector costs the memory and nobody notices.

## 2. Finding — the limit is documented nowhere, and every consumer invents its own

Measured, 2026-12-31:

```
grep -rniE "context (limit|window|length)|max_chars|chunk|truncat|num_ctx|8192" \
     Pmoves-cipher/docs/*.md Pmoves-cipher/AGENTS.md       -> 0 hits   (1 doc total: curate-protocol.md)
grep -rniE "context (limit|window)|num_ctx|chunk|truncat" \
     pmoves/docs/AGENTS/*CIPHER*.md                        -> 0 hits
```

Meanwhile separate consumers already carry separate, hand-chosen numbers:

| consumer | where the ceiling lives today | value |
|---|---|---|
| cipher embeddings | nowhere — unbounded, backend decides | 8192 (implicit, llama.cpp `-c`) |
| langextract rule provider | `LANGEXTRACT_MAX_CHUNK_CHARS` in `providers/rule.py` | 2000 chars, chosen to match ingest_docs |
| `tools/ingest_docs.py` | `chunk_markdown` / `chunk_yaml` / `chunk_file` | 2000 chars |
| model metadata | `pmoves/configs/model-suits/*.yaml` → `context_window` | present in **14 of 24** suits |

Four ceilings, four authors, no single authority, and the one consumer that has no ceiling is the one that just returned a 400.

## 3. Where the number already belongs — Model Suits

`pmoves/docs/PMOVES_MODEL_INTEGRATION_FRAMEWORK.md` already defines the home: every model gets a **Model Suit**, and the schema already carries the two fields this needs:

```
:53   context_window:       # Maximum context tokens
:54   max_output_tokens:    # Maximum generation tokens
```

The framework doc also states its own gap, honestly:

> `:25` *"Runtime loading via `model_nexus.py` currently reads only the central `pmoves/config/model_nexus.yaml` registry. A future integration step will add suit discovery/merge logic."*

And measured today: `pmoves/config/model_nexus.yaml` exists (8,969 bytes), but **`tools/model_nexus.py` and `tools/models_sync.py` do not exist in this worktree**, although `tensorzero.toml` already tells readers to *"reconcile via `models_sync.py` registry-snapshot"*. That is a doc→code dangling reference: the instruction points at a tool nobody can run.

So the answer to *"should live where it needs to ... not hard coded"* is not a new registry. It is: **fill the suit field from the artifact, and give the three consumers one loader.**

## 4. Design — one generated source, one loader, no literals in consumers

### 4.1 The generator derives; it never guesses

```
                    ┌─────────────────────────── sources of truth ───────────────────────────┐
  Ollama /api/show  │  model_info["<arch>.context_length"]     ← what the loaded runner honours  │
  HF config.json    │  max_position_embeddings                 ← what the model was trained for   │
  TZ config         │  provider routing + declared overrides   ← what our gateway actually sends  │
                    └────────────────────────────────────────────────────────────────────────────┘
                                    ↓  pmoves/tools/model_context_sync.py   (new)
        pmoves/configs/model-suits/<model>.yaml      pmoves/config/model_nexus.yaml
              context_window: 8192                        (generated block only)
              embedding:
                max_input_tokens: 8192
                recommended_chunk_chars: 16000
                overlap_chars: 400
                                    ↓  one loader  pmoves/tools/model_limits.py   (new, thin)
        cipher embedding · Hi-RAG ingest · langextract · ingest_docs
                                    ↓  mirror for querying
                         Supabase model_registry (migration 20260115 already exists)
```

**Precedence, stated so it can be argued with rather than discovered:**

1. `model_info.<arch>.context_length` from the **actually loaded runner** wins for anything we execute — it is the only number that reflects the box as configured.
2. `max_position_embeddings` from the **HF config** is the fallback and the sanity bound: if the runner claims more than the architecture supports, the smaller one wins and the generator warns.
3. A declared `override:` in the suit wins over both, but the generator **must** print what it overrode and why. An override that cannot state its reason is a bug.
4. No consumer may hold a literal. If a consumer needs a fallback, it asks the loader and the loader says `unknown`, which is a loud state rather than a quiet 2000.

**Generated vs authored:** the generator owns only a marked block inside each suit (`# BEGIN GENERATED: context` … `# END GENERATED: context`). Prose, resonance, prompt style and every human-authored field is never rewritten — the same reason `AGENTS.md` rule-sections use `<!-- BEGIN/END BYTEROVER RULES -->` markers in this estate already.

**Why `recommended_chunk_chars` and not tokens:** tokens are model-specific and no consumer can count them without the model's own tokenizer. `chars` is computable everywhere and only has to be *derived* from the token budget conservatively. The generator emits both, and states the ratio it used.

### 4.2 Consumers

| consumer | change |
|---|---|
| cipher `src/pmoves/embedding.ts` | split per `max_input_tokens`, embed each piece, mean-pool, L2-normalise, record chunk count + backend in the Qdrant payload |
| Hi-RAG ingest | same budget, same helper — one number, not two |
| `langextract/providers/rule.py` | `LANGEXTRACT_MAX_CHUNK_CHARS` default becomes the loader value; env var becomes an override, not the source |
| `tools/ingest_docs.py` | reads the loader; its 2000 stays as the fallback only if the model is unknown |
| Supabase `model_registry` | receives the snapshot so ops can query "which models are at 8192" without reading YAML |

The cipher side is already test-first: `Pmoves-cipher/test/unit/pmoves/embedding-chunking.test.ts` exists (6 tests on `splitForEmbedding`, 2 on `embedLimits`, importing a module that does not exist yet). Those tests assert exactly the properties the design needs: no chunk over budget, overlap so a boundary sentence survives, whitespace-preferred breaks, a chunk cap that reports truncation rather than looping, and a floor that rejects nonsense env values. `embedLimits()` is deliberately env-reading per call so the loader can feed it without a rebuild — that is the seam the generated config plugs into.

## 5. Hugging Face — where CONCH results and grounded personas actually persist

`pmoves/tools/hf_model_onboard.py` is the precedent and it already does the shape we need:

> *"Fetches model card from HF Hub, extracts metadata, generates CGP-compatible agent-card fragment, and optionally upserts to Supabase persona_framework."* — `make -C pmoves hf-onboard MODEL=org/model-name`

So HF is already a **hub in the loop**, not a new dependency. Extending it to datasets is the same motion in the other direction:

| dataset | rows | produced by | why it must persist |
|---|---|---|---|
| `conch-persona-shapes` | persona profile, shape vector, constellation membership, energy spectrum | CONCH pipeline (`pmoves/docs/geometry-bus/pipelines/chr-to-shapes.md`, `youtube-to-persona.md`) | the shape is the grounded persona; regenerating it costs the whole ingest |
| `chit-anchors` | anchor id, constellation direction (the *mode*), member points, spectrum | CHR (`PMOVESCHIT.md:94`, `:98`) | **third-referent anchors — still to be done on node, per the operator** |
| `chit-trail-attestations` | agent_id, card id, glyph, phase, HMAC, commit | `make -C pmoves sign-trail` | presence record (§8 of the doctrine); makes "I was here" durable beyond one node |

Per §1–§3 of `DOCTRINE-chit-flattening-and-resonance-2026-12-30.md`, the anchor rows are **not** hierarchy edges: no `parent_id` column, ever. A row points at a direction and a spectrum, and relations are distances to that direction. If a schema review ever proposes `parent_id` here, that review is reintroducing the error the doctrine retracts.

Every row carries provenance: `agent_id`, `signing_card_id`, cipher memory id, lane commit, and the model suit name + `context_window` used to build it. A dataset row that cannot say which model and which window produced it is not reproducible, and §6 of the doctrine makes sovereign reproducibility the fold criterion.

**What is explicitly not done:** the anchors themselves. `grep -ri` finds CONCH in the pipeline docs, not an anchor producer on this node. HF persistence is the destination; the third-referent computation is still a node task.

## 6. Fold-in list refresh (`note.md`)

Measured, 2026-12-31, on the updated `note.md`:

```
github.com URLs in note.md                     213
unique POWERFULMOVES repos                    207
repos the fold-in plan mentions               133
IN note.md BUT NOT IN the plan                118     <- the refresh
IN the plan BUT NOT in note.md                 44     (gap repos / already decided)
matched to a .gitmodules path by name           9     (upper bound, see below)
```

**RETRACTION — an earlier draft of this section claimed the plan document did not exist.** It does:

```
pmoves/docs/PMOVES.AI PLANS/REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md   540 lines
  §2 Cluster A OpenCode (25)   §3 Cluster B vLLM (17)   §4 Clusters C-E (15)
  §8 Gap analysis — 601 org repos, not 65       §12 note.md v2 (+75) / v3 (+24)
  §10 revised waves            §13 per-family verification checklist
```

It is present on `origin/main`, therefore present in this lane worktree, in `wt-foldin-v3` and in `wt-keystone-docs-refresh`. It is absent **only** from the stale live worktree — the same 21-commit lag that hides `spark-opencode`'s registration (§3 of `HANDOFF`). The absence was mine to retract: I searched the stale tree and generalised from it, which is exactly the error pattern the doctrine doc flags. Recorded rather than quietly overwritten.

**What the refresh actually is, then:** the plan tracks note.md up to **v3 (2026-12-23/24)**. The 118 repos below are the delta the operator added since, and none of them has a fold verdict yet:

| family | count | note |
|---|---:|---|
| `Pmoves-crush-*` | 29 | Go/Charm dependency tree behind the crunch: bubbletea, lipgloss, wish, ssh, sqlc, glamour, ultraviolet… These are **libraries, not services** — folding them as submodules would add 29 gitlinks for code that arrives through `go.mod` |
| `Pmoves-claude-*` | 19 | Claude plugin/skill/action forks + domain packs (healthcare, financial-services, terraform-provider, security-review) |
| unclustered | 18 | `PMOVES-registry`, `PMOVES-DoX`, `PMOVES-hf-mcp-server`, `PMOVES-psychoscript`, `PMOVES-textjs`, `PMOVES-ZCode`, `PMOVES-KeYlOkODe`, `PMOVES-JuiCe-Cli`, `PMOVES-CaRE-BaeRz`, `Pmoves-atropos`, `Pmoves-autonovel`, `Pmoves-sandbox-runtime`, `Pmoves-go-nfs-client`, `Pmoves-kubernetes-csi-docs`, `pmoves-yt-dlp-mcp`, `PMOVES-opencode-android.`, plus `PMOVES.AI`/`PMOVES.YT.git` (root + already-present, list artefacts) |
| `Pmoves-hermes-*` | 15 | foundry, memory-wiki, neural-steering, plugin-solstice/sprites, proof-finder, collective-wisdom, e2e-evidence, Bot-Mode, agent-self-evolution — **the harness family this node actually runs** |
| `Pmoves-juicefs-*` | 14 | CSI driver, operator, charts, minio, extSort, xorm, go-fuse, streamcopy, mpb, kubectl-jfs-plugin, deeplearning-tutorials, docker-volume-juicefs, juicesync, kubernetes-csi-docs |
| `Pmoves-deepseek-*` | 13 | DeepSeek-LLM/Math-V2/MoE/DeepSpec, EPLB, Engram, DreamCraft3D, dsh-node-addon, open-infra-index, profile-data, recipe, smallpond |
| `anthropic-*` / `litellm` / `ollama` / `vllm` | 9 | SDK forks + `PMOVES-ollama`, `PMOVES-vllm-daily`, `PMOVES-vllm-production-stack`, `Pmoves-litellm-skills` |

Two of those families need a decision **before** any folding: the **29 crush libraries** should not become submodules at all (they are vendored by Go, and the estate already learned this with `Pmoves-juicesync`, where folding would have duplicated a subcommand), and the **14 JuiceFS-family repos** already carry a verdict in the plan (`§12` groups 3 as superseded) that must be carried forward, not re-litigated.

Two honesty notes on the numbers themselves:

1. The `9` is a **name-substring match** against `.gitmodules`, not a fold-state audit — a repo can be folded under a different directory name, and a submodule path can exist while unpopulated. It is an upper bound on "unfolded", not a measurement.
2. A verdict table is still owed. What this section provides is the *delta and its families*, not the verdicts — those need the plan's §13 checklist applied family by family, which is a separate pass, not a table I can generate honestly from a name list.

## 7. Decisions this needs from the operator

1. **Generator home** — `pmoves/tools/model_context_sync.py` (new) vs extending the `models_sync.py` that `tensorzero.toml` already cites but which does not exist. Creating the cited name fixes a dangling reference; creating a new name adds a second one.
2. **Suit vs nexus as the write target** — suits are the documented schema, `model_nexus.yaml` is what currently loads. Writing both is safest and needs a stated precedence; writing one leaves the other stale.
3. **Which backend is the authority for embeddings on this node** — `host.docker.internal:11434` truncates silently, TensorZero is the declared backend. If TZ is authoritative, the Ollama fallback should carry the same guard or be removed.
4. **HF org/visibility for the three datasets** — public (a contribution) vs private (a dataset of your personas). This one changes the design, not just a flag.

## Provenance

Operator directive 2026-12-31. Measurements on PMOVES-SPARK: `ps aux` llama-server `-c 8192`; embed probes at 78k/260k/780k chars (200 on host, 404 on container); `grep` counts over `Pmoves-cipher/docs` and `pmoves/docs/AGENTS/*CIPHER*` = 0; `model-suits` 24 files / 14 with `context_window`; `note.md` 207 unique repos. Prior evidence: `HANDOFF-keel-cipher-relaunch-2026-12-30.md`, `DOCTRINE-chit-flattening-and-resonance-2026-12-30.md`, `DGX_SPARK_EMBED_PLACEMENT_FINDINGS_2026-12-29.md` (the 8191-token truncation finding). Attested by `spark-keel`, card `…0058`.
