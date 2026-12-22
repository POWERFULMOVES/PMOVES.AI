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
| **For** | the **operator** | the **node** |
| Identity | `darkxside` (`pmoves/config/identity_vocabulary.yaml`, canonical) | label `spark-a0` — the `<node>-<harness>` spelling; **not** a declared identity |
| Harness / agent | `pmoves-docked-a0` / `agent_zero` (both declared) | same, agent profile `spark_claw` |
| Form (`AGENT_FORM`) | `DARKXSIDE` | `POWERFULMOVES` (the default form) |
| Model lane | cloud: `zai_coding` glm-5.3 | **local-first**: Ollama through the `pmoves-ollama` compose service |
| Suits bound | — | `gemma4-dense` (chat), `qwen3.6` (utility) |
| Ports (host loopback) | `8380` supervisor / `8381` UI | `8480` supervisor / `8481` UI |
| Data root | `data/a0-instances/darkxside/` | `data/a0-instances/spark/` |
| Presets | `config/agent-zero/model-presets-a0-darkxside.yaml` | `config/agent-zero/model-presets-a0-spark.yaml` |
| Environment | `env_file` `env.shared` + `env.tier-agent`, same as stock | **same** — not narrowed |
| Docker socket, rw `env.shared` file mount | yes (operator posture, stock parity) | **no** |

Measured on PMOVES-SPARK, 2026-12-21/22.

## The DARKXSIDE Agent Zeros

`a0-darkxside` is a **fourth** Agent Zero that carries the operator's name. It
replaces none of the others and shares no state with any of them — every one
has its own ports, data root and `/a0/usr`, so they coexist:

| Service | What it is | Where | Image |
|---|---|---|---|
| `agent-zero` | the stock docked A0 — the operator's login | `docker-compose.agents.yml`, `:8080`/`:8081` | PMOVES stock |
| `agent-zero-darkxside` | the standalone **sidecar** (own compose project, no monolith dependency) | `docker-compose.darkxside-sidecar.yml`, `:8092` | `pmoves-agent-zero:latest` |
| `agent-zero-darkxside-inst` | the **upstream-launcher** instance `PMOVES-AGInTZeR0-darkxside`, launcher-managed | `docker-compose.agent-zero-instances.yml`, `:60937` | `agent0ai/agent-zero:latest` |
| `a0-darkxside` | **this one**: docked topology inside project `pmoves`, on the stack's networks | `docker-compose.a0-instances.yml`, `:8380`/`:8381` | PMOVES stock |

Use `a0-darkxside` for an operator session that must reach the stack's
services by compose DNS and share the fleet's MCP server set; use the sidecar
when the monolith is down; the launcher instance stays what its label says —
managed by the upstream launcher, not by make.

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

### Which lane bring-up checks

Because the live file is never overwritten, the lane an instance will use is
**the live `presets.yaml` when one exists, else the checked-in variant that is
about to be seeded**. Preflight reads exactly that (selection from the live
`config.yaml`, else `Default`), prints it, and reach-checks the compose
services *that lane* names — not the `A0_SET_*` environment. If an
`A0_SET_*model` override (`A0_SPARK_CHAT_MODEL`, `A0_SPARK_UTILITY_MODEL`,
`PMOVES_OLLAMA_BASE_URL`) contradicts it, bring-up refuses and names both: A0
2.5 would silently ignore the override.

### Known gap — weights and context (operator)

The bound tags are SUIT tags, not pre-pulled models. On PMOVES-SPARK the
compose Ollama holds `qwen3-coder-next:latest` and `qwen3:30b-a3b-q4_K_M` only;
`gemma4:31b` and `qwen3.6:27b-q4_K_M` are absent, so the Default lane answers
404 until they are pulled (step 1 of the Known Road) — and `a0-spark-prove`
will say so. With stock tags Ollama's own context default applies; the suits'
`ollama_config` (`num_gpu 999`, `num_ctx 32768`) is applied by the suit
enforcer (PR #3379, open). Until it lands, a short context truncates A0's
~14.5k-token prompt (Known Road, failure 5).

## NATS

Bus consumption is **off by default** (`AGENTZERO_JETSTREAM=false`). The stock
`agent-zero` is the node's consumer of `agentzero.task.v1`; a second instance
would either share its durable consumer (and steal tasks) or, under its own,
run a copy of every task. Each instance carries instance-scoped
`AGENTZERO_DURABLE_PREFIX` / `AGENTZERO_QUEUE` and a distinct `SERVICE_SLUG`,
so an opt-in (`A0_SPARK_JETSTREAM=true`, `A0_DARKXSIDE_JETSTREAM=true`) never
shares a consumer with stock.

## Bring-up (operator)

Known Roads only; never raw compose. From the repo root. Steps 1 and 2 are
**conditional**: on any node that already runs the stack they are SKIPPED,
because the targets behind them are not installers.

```bash
# 0. once: the shared networks (no-op when they exist)
make -C pmoves ensure-overlay-networks

# 1. The stock image -- SKIP when it is present.
docker image inspect pmoves-agent-zero:latest >/dev/null 2>&1 \
  || make -C pmoves a0-instances-stock-image

# 2. The compose Ollama (SPARK only) -- SKIP when its container is running.
docker ps -q --filter label=com.docker.compose.project=pmoves \
             --filter label=com.docker.compose.service=pmoves-ollama | grep -q . \
  || make -C pmoves up-ollama

# 3. SPARK only: the two suit tags
make -C pmoves model-pull MODEL=gemma4:31b
make -C pmoves model-pull MODEL=qwen3.6:27b-q4_K_M

# 4. proof that starts nothing
make -C pmoves a0-instances-render

# 5. the plan: full preflight, nothing granted, seeded or started
make -C pmoves up-a0-spark DRY_RUN=1
make -C pmoves up-a0-darkxside DRY_RUN=1

# 6. start, then prove: grants permissions, seeds presets on first run,
#    waits for the connector (<= A0_UP_WAIT, 600 s) and FAILS if a lane is dead
make -C pmoves up-a0-spark
make -C pmoves up-a0-darkxside
```

**Why steps 1 and 2 are skipped on a running node.** `make up-agents` is not
a build step: it is a monolith `up -d` over the ten services of
`AGENT_SERVICES`, and compose recreates every service whose rendered config
differs from its running container. On SPARK that is the stock `agent-zero`
itself — its running config-hash is `7b4ea4d2…`, it sits on three networks
while the compose on main declares four (`pmoves_external`, #3522), and the
current compose renders `936a0e3a…` (control review, 2026-12-22). `make
up-ollama` is the same kind of `up -d`: with the Ollama container running but
drifted (running `bd3aa3b8…`, rendered `3d3dce9c…`) it would recreate it and
unload every model. Both targets are safe exactly when their target is
absent — which is what the two guards above test. To obtain the image without
touching a container, `a0-instances-stock-image` builds only
(`pmoves-agent-zero`, the name compose gives the stack's own build; it
re-points the local `:latest` tag and a running container keeps its image
until something recreates it). On a node whose stock A0 runs the published
image, set `A0_INSTANCE_IMAGE` to that ref instead.

A cold boot can take minutes (Playwright download); `start_period` is 120s.

### Acceptance: `prove`, not `/healthz`

`a0-*-status` prints the supervisor's `/healthz`. That is **liveness, not
acceptance**: the supervisor answers 200 there while its own readiness probe
masks a 404 on the connector path as `{"status": "ok", "note": "health
endpoint not found (404)"}`, and nothing in it touches the model. The
acceptance step is:

```bash
make -C pmoves a0-spark-prove            # on its own
make -C pmoves a0-darkxside-prove
```

`up-a0-*` runs the same proof itself once the container is up — it polls the
connector for up to `A0_UP_WAIT` (600) seconds, because a cold boot takes
minutes — so bring-up fails when a lane is dead. `A0_UP_ACCEPT=0` starts
without judging; `a0-*-prove` judges at any time.

It fails when the connector is absent or a model lane is dead, and prints
**status only** — no model output, no key. The `verdict` line says which it
is; make surfaces either as a failed target (`Error 1` = dead, `Error 2` =
UNDECIDED). The shape of the output (paths and counts abbreviated):

```
prove a0-spark (pmoves-a0-spark)
  connector : OK    a0-connector.v1 <version> on http://127.0.0.1:8481/api/plugins/_a0_connector/v1/capabilities (N features incl. model_presets)
  lane      : live presets …/spark/usr/plugins/_model_config/presets.yaml (selection 'Default')
  chat      : ollama gemma4:31b @ http://pmoves-ollama:11434 -> 200  (one-token completion from inside pmoves-a0-spark)
  utility   : ollama qwen3.6:27b-q4_K_M @ http://pmoves-ollama:11434 -> 404  (model not pulled? make -C pmoves model-pull MODEL=qwen3.6:27b-q4_K_M)
  embedding : huggingface sentence-transformers/all-MiniLM-L6-v2 @ <provider default> (in-container weights; not probed)
  verdict   : FAIL -- a lane or the connector is dead; the instance cannot answer
```

1. **The connector contract**, called directly on the inner runtime's
   published port (a public handler, no token): `capabilities` must answer
   200 with `protocol: a0-connector.v1` and list `model_presets`.
2. **Each model lane of the effective preset**: a one-token completion
   against the lane's own model and endpoint, run **inside the instance
   container** (`docker exec` of the curl the image already carries for its
   healthcheck). That proves name resolution, the route, the endpoint and the
   model from the instance's own network position — which a host-side curl to
   Ollama's published `:11435` cannot. The completion is discarded in the
   container; a provider key is read from the container's own environment
   inside the exec. `keep_alive` is left at Ollama's default.

UNDECIDED means nothing failed but a lane could not be probed: its
provider's built-in endpoint is not knowable from the host (not in the
tool's table), or no port is published. Verify that one in the instance's
UI. A running instance with **no live presets file** is a FAIL, not a
fallback: it is on whatever the plugin downloaded, not the checked-in lane.

### What bring-up refuses, and what it changes

`scripts/a0_instance_up.sh` reads the RENDERED project and the lane file, and
stops before changing anything when: the render fails; an external network is
missing; the image is not local; an `A0_SET_*model` override contradicts the
lane; a `/a0` bind dir is owned by neither the operator nor the runtime user;
or the lane names a compose service with no running container, or one that
shares no network with the instance. Each refusal names the road that fixes
it.

Outside Docker it does exactly two things, both under
`data/a0-instances/<name>/`:

1. **Grants the runtime user write access.** The stock image runs as uid
   `65532` (`services/agent-zero/Dockerfile`); a tree created by the operator
   is not writable by that user, and "unwritable plugin dir" is failure 1 of
   the Known Road. The script sets an ACL (`user:65532:rwX` plus the default
   entry) on **operator-owned entries only** — the same entries the stock
   instance's data dirs carry on SPARK. Entries the container wrote as uid
   65532 are already theirs and are skipped, so a re-run on a populated tree
   is a no-op for them (a plain `setfacl -R` there is EPERM for the operator,
   and used to abort `down` → `up`). A bind dir owned by a third user is
   refused before anything changes. No root, no `chown`.
2. **Seeds `plugins/_model_config/presets.yaml`** from the checked-in variant,
   only when no live file exists.

`DRY_RUN=1` does neither — and starts nothing. `true`, `yes` and `on` are
plan mode too: the same truth table as `up-a0-archon-scoped`.

### Day two

```bash
make -C pmoves a0-spark-prove                 # acceptance: connector + model lanes
make -C pmoves a0-spark-status                # liveness only
make -C pmoves a0-spark-logs
make -C pmoves a0-instances-presets-status    # live presets vs checked-in variant
make -C pmoves down-a0-spark                  # stop + remove; data and volumes kept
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
- **A `spark-a0` identity** — the label carries the conventional spelling and
  nothing reads it. Minting it as an identity (as `z890-a0` was minted) would
  append to `identity_vocabulary.yaml` / `agent_registry.yaml`.
- **Docker socket on `a0-spark`** — deliberately not mounted.
- **A narrower `a0-spark` environment** — today it receives `env.shared` +
  `env.tier-agent` through `env_file`, like the stock A0. Dropping `env_file`
  for an explicit `environment:` list is possible and untested here.

## Files

| Path | Role |
|---|---|
| `pmoves/docker-compose.a0-instances.yml` | the two services (image-only) |
| `pmoves/mk/a0-instances.mk` | Known-Road targets (`up-*`, `*-prove`, stock image) |
| `pmoves/scripts/a0_instance_up.sh` | preflight + permissions + seed + start (`DRY_RUN`) |
| `pmoves/tools/a0_instances.py` | `fields` / `lane` / `grant` / `prove` |
| `pmoves/config/agent-zero/model-presets-a0-{darkxside,spark}.yaml` | checked-in variants |
| `pmoves/configs/ports.yaml` | port slots |
| `pmoves/tools/models/models_sync.py` | `A0_INSTANCE_USR_ENV` rows for both stamps |
| `pmoves/tests/test_a0_instances.py` | offline tests (shape, reach, lane, presets, identity, acceptance) |
