# LLM Gateway Entry Point — Decision Record

**Date:** 2026-12-30 · **Author:** KEEL (PMOVES-SPARK node resident) · **Status:** decision recorded, two defects open
**Trigger:** operator directive — *"check settings against a0 docs to ensure robust implementation, a0 uses litellm so we should review"*
**Evidence:** every claim tagged MEASURED / READ (file:line) / UNVERIFIED. Research by scoped agent, grounded against this repo.

---

## 1. The premise was wrong, and that is the finding

The question put to the research was "how do LiteLLM and TensorZero coexist, since the node is on course for
two gateways". **The node is not on course for two gateways. It already runs both, composed correctly, and has
done for some time.** There is nothing to choose between them at the entry point.

What actually exists is one gateway and one *library*:

```
  A0  →  LiteLLM (in-process library, pinned 1.88.1)  →  tensorzero::model_name::<alias>
      →  TensorZero (Rust gateway, :3000 in-network)  →  Ollama / z.ai / hosted providers
```

LiteLLM adds an alias shim inside A0. It is not a hop, not a service, and not a port.

**Evidence (READ):**

| Claim | Location |
|---|---|
| TensorZero registered as an OpenAI-compatible provider *inside* LiteLLM | `PMOVES-Agent-Zero/conf/model_providers.yaml` — `chat.tensorzero: {litellm_provider: openai, kwargs.api_base: http://tensorzero-gateway:3000/v1}` |
| A0 names models in TensorZero form | `PMOVES-Agent-Zero/CLAUDE.md` — `A0_SET_chat_model=tensorzero::model_name::chat_default`, `A0_SET_utility_model=…util_default`, `A0_SET_embedding_model=…embed_default` |
| The prefix is a deliberate PMOVES patch | `PMOVES-Agent-Zero/models.py:806-812` — "TensorZero models need the provider prefix even when provider is `openai`, because LiteLLM needs `openai/tensorzero::…` to route correctly" |
| The aliases exist *because* A0 asks for them | `pmoves/tensorzero/config/tensorzero.toml:81-85` — `chat_default` / `util_default` added after "TZ returned 404, leaving A0's LLM calls unroutable" |
| LiteLLM is a library here, not a proxy | `PMOVES-Agent-Zero/helpers/litellm_transport.py` (transport adapter), `models.py` (config + integration); **no `litellm:` service in any `pmoves/docker-compose*.yml`** |
| Version pin | `PMOVES-Agent-Zero/requirements.txt:23` — `litellm==1.88.1  # CVE-2026-42271 fix: patched floor is 1.83.7` |

Consequence: **zero LiteLLM containers, zero LiteLLM Postgres, zero extra port, zero extra disk.** On a node at
94% disk that is not a compromise; it is the correct topology.

## 2. A correction about LiteLLM's own documentation

`docs.litellm.ai/docs/decisions` is **not** a set of architectural decision records. It documents the
**Decisions API** — models that return probabilities for typed questions instead of text (predicate / choice /
score / box), served on `POST /v1/decisions` and `POST /v1/systemone`, available since v1.104.2.
Anyone sent there looking for ADRs will find a feature page. Recorded here so the next reader does not chase it.

## 3. Two defects, both worth fixing, one already claimed once

**D3.1 — the port discrepancy (`:3000` in-network vs `:3030` published).**

```
  conf/model_providers.yaml        tensorzero-gateway:3000/v1        <- in-network, correct
  env.shared / docker-compose.pmoves.yml / pmoves_registry     :3030  <- the host-published side
```

One of those is wrong for its context. In-network callers must use `:3000`; `:3030` is only valid from the host.
This is the same defect B850-CLAUDE claimed on 2026-12-21 (`fix/botz-tensorzero-port-2026-12-21`, TTL 48h,
expired 2026-12-23) after finding `botz-mcp-bridge` failing on all 300 of 300 recent log lines. So it is a known
lane whose claim has lapsed, not a new discovery.

**D3.2 — alias coverage is hand-maintained and fails silently.**

Every `tensorzero::model_name::<alias>` that an A0 instance can be configured with must exist as a `[models.*]`
key in `tensorzero.toml`. A missing alias is a 404 that makes A0's LLM calls unroutable — the failure already
recorded in `tensorzero.toml:81-85`. With `agent_zero` alone carrying ~34 variants and no single generator, this
gap will reopen. `persona_model_resolution` describes intent; it does not generate either config today.

## 4. Do not vendor either fork

Both PMOVES forks are **unmodified upstream mirrors** (checked against the GitHub API, 2026-12-30):

| Repo | Upstream | Local patches | Size |
|---|---|---|---|
| `POWERFULMOVES/PMOVES-litellm` | `BerriAI/litellm`, `main` | none visible — last commits are upstream authors | **≈3.9 GB** |
| `POWERFULMOVES/Pmoves-litellm-skills` | `BerriAI/litellm-skills`, `main` | none visible | 87 KB (22 skill dirs) |

Vendoring buys nothing, and the first is 3.9 GB on a 94%-full disk. Consume LiteLLM as a pinned dependency, which
A0 already does, and keep the skills repo as text.

## 5. What is portable into a skills repo, and what is not

The portable unit is `<name>/SKILL.md` — both ecosystems use it with different frontmatter:

```
LiteLLM skills   name · description · license · compatibility · metadata.author/version · allowed-tools
                 bodies are pure `curl` against the proxy Management API -> agent-agnostic
A0 skills        name · description · triggers: [...]          -> A0-framework-specific
A0 plugins       plugin.yaml + hooks.py + extensions/python|webui  -> A0 RUNTIME CONTRACTS, not portable
```

**Verdict:** fold in the **LiteLLM skill-pack**, never the A0 plugin bundles. Adopt one directory per skill at
repo root, `SKILL.md` with merged frontmatter, optional `references/`, an `install.sh`, and `LICENSE`.

**Honest caveat:** under the current topology (LiteLLM as a library) the LiteLLM skills are largely inert, because
they `curl` a proxy that does not exist here. The exception worth re-implementing is `upgrade-risk` — "what can
break on a live proxy before a version upgrade or a config change" is a genuinely useful audit for TensorZero.

## 6. Decision

**Keep the current topology.** TensorZero is the entry point; LiteLLM remains an in-process library inside A0.

Rejected: making LiteLLM the gateway would forfeit `[functions.*]`/variants (~34 for `agent_zero` alone), prompt
templates and output schemas — the capability layer that `persona_model_resolution` is trying to express — and
would force A0's Chat-Completions traffic onto LiteLLM's Python path (the Rust fast path serves `/v1/messages`
only). A second gateway is also port-blocked: `:4000` collides with `tensorzero-ui`, and it would add a second
LiteLLM version (A0's 1.88.1 vs a current 1.11x) plus a second secret store onto a 94%-full disk.

The conceptual mapping asked for: **TZ `function : variant` ≈ LiteLLM `model_name : deployment`, but they are not
the same axis.** A LiteLLM alias is a load-balancing group over interchangeable deployments. A TZ function is a
named capability with a prompt, a schema, per-variant weights and experiments. For a node whose agents span
Hermes, A0, Archon, ClawZ, Crush, BoTZ and DoX, a suit-agnostic *capability* name is what is needed, and that is
the function layer — which is also what a persona's `model_preference` should bind to.

## 7. Open actions, in order

1. Resolve D3.1 — decide `:3000` in-network as canonical, correct `env.shared` / `docker-compose.pmoves.yml` /
   `pmoves_registry`, and re-open a claim (B850-CLAUDE's expired 2026-12-23).
2. Close D3.2 with a generator or a check: assert every alias A0 can request exists in `tensorzero.toml`.
3. Fold `Pmoves-litellm-skills` into the skills repo as SKILL.md text only, plus a re-implemented `upgrade-risk`
   aimed at TensorZero.
4. Do **not** stand up a LiteLLM gateway.
