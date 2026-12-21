# Agent Zero named instances — `a0-darkxside` (operator) and `a0-spark` (node)

> **What this is.** Two ADDITIONAL Agent Zero runtime instances for PMOVES.AI,
> defined in [`docker-compose.a0-instances.yml`](../../docker-compose.a0-instances.yml)
> and brought up through [`mk/a0-instances.mk`](../../mk/a0-instances.mk).
> They extend the repo's existing multi-instance pattern
> ([`docker-compose.a0-elder-melchor.yml`](../../docker-compose.a0-elder-melchor.yml)
> is the second A0 in project `pmoves`). The stock `agent-zero` service is
> untouched and stays the node's docked A0 and its bus consumer.

| | `a0-darkxside` | `a0-spark` |
|---|---|---|
| **For** | the OPERATOR | the NODE |
| Identity | `darkxside` (`pmoves/config/identity_vocabulary.yaml`, canonical) | `spark` (`pmoves/configs/node-vocabulary.yaml`, canonical node) |
| Harness / agent | `pmoves-docked-a0` / `agent_zero` (both declared) | same, agent profile `spark_claw` |
| Form (`AGENT_FORM`) | `DARKXSIDE` | `POWERFULMOVES` (the default form) |
| Model lane | cloud: `zai_coding` glm-5.3 | **local-first**: Ollama through the `pmoves-ollama` compose service |
| Suits bound | — | `gemma4-dense` (chat), `qwen3.6` (utility) |
| Ports (host loopback) | `8380` supervisor / `8381` UI | `8480` supervisor / `8481` UI |
| Data root | `data/a0-instances/darkxside/` | `data/a0-instances/spark/` |
| Presets | `config/agent-zero/model-presets-a0-darkxside.yaml` | `config/agent-zero/model-presets-a0-spark.yaml` |
| Docker socket / `env.shared` mount | yes (operator posture, stock parity) | **no** |

Measured on PMOVES-SPARK, 2026-12-21.

## Why `a0-spark` is built this way

The stock `pmoves-agent-zero-1` could not reach its model. Every send failed:

```
Cannot connect to host 172.17.0.1:11434 (Network unreachable)
```

Measured facts behind it:

1. Its live `Default` lane is `ollama qwen3:30b-a3b-gpu @ http://172.17.0.1:11434`
   (the checked-in `model-presets-spark.yaml` carries the same address).
   `172.17.0.1` is docker0 — the HOST Ollama as seen from the default bridge.
2. The container sits only on `pmoves_api`, `pmoves_app` and `pmoves_bus`,
   all `internal: true`. Docker installs no default route on an internal-only
   container, so any address outside those subnets is unreachable — the host
   gateway and the internet alike.
3. The compose Ollama (`pmoves-pmoves-ollama-1`, the `pmoves-ollama` service
   from `docker-compose.media.yml`) is up and on `pmoves_api` +
   `pmoves_external`, DNS alias `pmoves-ollama`, port `11434`.

`a0-spark` therefore joins `pmoves_api` and its Default lane names
`http://pmoves-ollama:11434`. The name resolves by compose DNS and the
connection is east-west: **no egress, no host route, no bridge plan**. This is
step 3 ("reach") of the Known Road in [`.claude/PATTERNS.md`](../../../.claude/PATTERNS.md),
*"a local model lane for an Agent Zero node"*, satisfied inside the compose
network instead of through `make -C pmoves ollama-host-bridge`.

`pmoves_external` is attached for two documented reasons only: published ports
ACTIVATE only on a non-internal network (moby/moby#36174,
[`DOCKER_NETWORK_HARDENING.md`](DOCKER_NETWORK_HARDENING.md) Rule 5 — the
stock and elder containers publish nothing on this node for exactly that
reason), and A0 needs outbound for pip installs and first-use HuggingFace
embedding weights.

## Ports

The only offset scheme documented in the repo is the elder overlay's: stock
`8080`/`8081`, plus 100 per edition (`8180`/`8181`). The `+200` slot is not
free (`8281` is `invidious-companion-proxy`), so the next free pairs are used:

| Instance | API (container 8080) | UI (container 80) | Variables |
|---|---|---|---|
| `a0-darkxside` | `8380` | `8381` | `A0_DARKXSIDE_PORT`, `A0_DARKXSIDE_UI_PORT`, `A0_DARKXSIDE_BIND` |
| `a0-spark` | `8480` | `8481` | `A0_SPARK_PORT`, `A0_SPARK_UI_PORT`, `A0_SPARK_BIND` |

Every slot is registered in [`configs/ports.yaml`](../../configs/ports.yaml)
(`tools/port_registry_ratchet.py` fails on drift).

## Models

A0 2.5 resolves models at call time from `usr/plugins/_model_config/presets.yaml`;
the flat `A0_SET_<role>_model_*` settings are dead upstream. Each instance has a
checked-in variant, seeded by bring-up **only when no live file exists**:

- `a0-spark` — **Default is local**: chat `gemma4:31b`, utility
  `qwen3.6:27b-q4_K_M`, both `provider: ollama` at `http://pmoves-ollama:11434`
  (bare model names, bare host — litellm appends the rest); embedding is
  `huggingface` `sentence-transformers/all-MiniLM-L6-v2`, loaded in-container.
  A `'Cloud: GLM-5.3 (TensorZero)'` lane stays selectable by name.
- `a0-darkxside` — Default is the operator's cloud lane (`zai_coding`
  `glm-5.3`, the same lane as the DARKXSIDE sidecar), with the TensorZero lane
  by name and the same in-container embedding.

The suit binding follows [`PMOVES_MODEL_INTEGRATION_FRAMEWORK.md`](../PMOVES_MODEL_INTEGRATION_FRAMEWORK.md)
§5: each suit's `agent_zero.a0_set_prefix` names the env var that carries its
endpoint. `a0-spark` sets `A0_SET_chat_model` and `A0_SET_utility_model` from
`gemma4-dense` and `qwen3.6`; `tests/test_a0_instances.py` pins those values,
the suit tags and the Default lane together so they cannot drift.

### Known gap — weights and context (operator)

The bound tags are SUIT tags, not pre-pulled models. On PMOVES-SPARK the
compose Ollama holds `qwen3-coder-next:latest` and `qwen3:30b-a3b-q4_K_M` only;
`gemma4:31b` and `qwen3.6:27b-q4_K_M` are absent, so the Default lane answers
404 until they are pulled (step 1 of the Known Road). With stock tags Ollama's
own context default applies; the suits' `ollama_config` (`num_gpu 999`,
`num_ctx 32768`) is applied by the suit enforcer (PR #3379, open). Until it
lands, a short context truncates A0's ~14.5k-token prompt (Known Road, failure 5).

## NATS

Bus consumption is **off by default** (`AGENTZERO_JETSTREAM=false`). The stock
`agent-zero` is the node's consumer of `agentzero.task.v1`; a second instance
would either share its durable consumer (and steal tasks) or, under its own,
run a copy of every task. Each instance carries instance-scoped
`AGENTZERO_DURABLE_PREFIX` / `AGENTZERO_QUEUE` and a distinct `SERVICE_SLUG`,
so an opt-in (`A0_SPARK_JETSTREAM=true`, `A0_DARKXSIDE_JETSTREAM=true`) never
shares a consumer with stock.

## Bring-up (operator)

Known Roads only; never raw compose. In order, from the repo root:

```bash
# 0. once: the shared networks (no-op when they exist)
make -C pmoves ensure-overlay-networks

# 1. the stock image (the instances have no build stanza) -- skip if
#    `docker image inspect pmoves-agent-zero:latest` succeeds
make -C pmoves up-agents

# 2. SPARK only: the compose Ollama and the two suit tags
make -C pmoves up-ollama
make -C pmoves model-pull MODEL=gemma4:31b
make -C pmoves model-pull MODEL=qwen3.6:27b-q4_K_M

# 3. proof that starts nothing
make -C pmoves a0-instances-render

# 4. the plan: full preflight, nothing seeded, nothing started
make -C pmoves up-a0-spark DRY_RUN=1
make -C pmoves up-a0-darkxside DRY_RUN=1

# 5. start (seeds presets on first run, then prints healthz)
make -C pmoves up-a0-spark
make -C pmoves up-a0-darkxside

# 6. prove it through the consumer -- a direct Ollama call proves nothing
curl -sf http://127.0.0.1:8480/healthz
curl -sf http://127.0.0.1:8380/healthz
```

A cold boot can take minutes (Playwright download); `start_period` is 120s.

### What bring-up refuses, and what it changes on the host

`scripts/a0_instance_up.sh` reads the RENDERED project and stops before
creating anything when: the render fails; an external network is missing; the
image is not local; or — the Ollama reach contract — a model URL names a
compose service with no running container, or one that shares no network with
the instance. Each refusal names the road that fixes it.

Outside Docker it does exactly two things, both under
`data/a0-instances/<name>/`:

1. **Grants the runtime user write access.** The stock image runs as uid
   `65532` (`services/agent-zero/Dockerfile`); a tree created by the operator
   is not writable by that user, and "unwritable plugin dir" is failure 1 of
   the Known Road. The script sets an ACL (`user:65532:rwX` plus the default
   entry) on the `/a0` bind dirs — the same entries the stock instance's data
   dirs carry on SPARK. No root, no `chown`: ownership stays with the operator.
   A filesystem without ACLs fails closed and prints the one-line manual road.
2. **Seeds `plugins/_model_config/presets.yaml`** from the checked-in variant,
   only when no live file exists.

`DRY_RUN=1` does neither.

### Day two

```bash
make -C pmoves a0-spark-status            # container + healthz (:8480)
make -C pmoves a0-darkxside-status        # container + healthz (:8380)
make -C pmoves a0-spark-logs
make -C pmoves a0-instances-presets-status   # live presets vs checked-in variant
make -C pmoves down-a0-spark              # stop + remove; data and volumes kept
make -C pmoves down-a0-darkxside
```

**Do not run `make -C pmoves a0-model-sync INSTANCE=a0-spark` unless you mean
it.** A sync archives the live file, then rewrites `Default` with the
registry's best lane, replacing the local-first Default
([`MODEL_PRESET_LIFECYCLE.md`](../MODEL_PRESET_LIFECYCLE.md)).

`make -n up-a0-spark` is a true dry run: no mutating recipe in
`mk/a0-instances.mk` contains `$(MAKE)`, which GNU make would otherwise
execute even under `-n`.

## Decisions left to the operator

- **Weights for SPARK** — pull the two suit tags (above), or say which local
  model the node should run instead.
- **Context length** — land the suit enforcer (#3379) or set
  `OLLAMA_CONTEXT_LENGTH` on `pmoves-ollama`.
- **A `spark-a0` identity** — none is minted here. `z890-a0` was created by an
  explicit operator decision; the same decision would be needed for SPARK, and
  it appends to `identity_vocabulary.yaml` / `agent_registry.yaml`.
- **Docker socket on `a0-spark`** — deliberately not mounted. Say so if the
  node instance should control containers.

## Files

| Path | Role |
|---|---|
| `pmoves/docker-compose.a0-instances.yml` | the two services (image-only) |
| `pmoves/mk/a0-instances.mk` | Known-Road targets |
| `pmoves/scripts/a0_instance_up.sh` | preflight + seed + start (`DRY_RUN=1`) |
| `pmoves/tools/a0_instances.py` | reads a render, prints the bring-up facts |
| `pmoves/config/agent-zero/model-presets-a0-{darkxside,spark}.yaml` | checked-in variants |
| `pmoves/configs/ports.yaml` | port slots |
| `pmoves/tools/models/models_sync.py` | `A0_INSTANCE_USR_ENV` rows for both stamps |
| `pmoves/tests/test_a0_instances.py` | offline tests (shape, reach, presets, identity) |
