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
| Identity | `darkxside` (`pmoves/config/identity_vocabulary.yaml`, canonical); register spelling `DARKXSIDE (pmoves-docked-a0)` | `spark-a0` — **declared 2026-12-22** (`identity_vocabulary.yaml`, canonical, node `spark`); register spelling `SPARK-A0 (pmoves-docked-a0)` |
| Harness / agent | `pmoves-docked-a0` / `agent_zero` (both declared) | same, agent profile `spark_claw` |
| Form (`AGENT_FORM`) | `DARKXSIDE` | `POWERFULMOVES` (the default form) |
| Model lane | cloud: `zai_coding` glm-5.3 | **local-first**: Ollama through the `pmoves-ollama` compose service |
| Bound today | no local weights (a pull-free local lane is selectable by name) | `qwen3-coder-next:latest` (chat), `qwen3:30b-a3b-q4_K_M` (utility) — the tags the lane **already holds** |
| Ports (host loopback) | `8380` supervisor / `8381` UI | `8480` supervisor / `8481` UI |
| Data root | `data/a0-instances/darkxside/` | `data/a0-instances/spark/` |
| Presets | `config/agent-zero/model-presets-a0-darkxside.yaml` | `config/agent-zero/model-presets-a0-spark.yaml` |
| Environment | `env_file` `env.shared` + `env.tier-agent`, same as stock | **same** — not narrowed (and load-bearing; see *Decisions resolved*) |
| Docker socket, rw `env.shared` file mount | yes (operator posture, stock parity) | **no** (and not needed; see *Decisions resolved*) |

Measured on PMOVES-SPARK, 2026-12-21/22. Every other Agent Zero this node
runs or declares is inventoried in
[*Every Agent Zero instance*](#every-agent-zero-instance-this-node-runs-or-declares).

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

## Every Agent Zero instance this node runs or declares

Every Agent Zero the repo declares as a compose service, measured read-only on
PMOVES-SPARK on 2026-12-22 (`docker ps -a`, `docker inspect`, `docker image
inspect`, `docker network inspect`, `GET /api/tags`, and the live
`presets.yaml` of each running instance — provider, model and endpoint only).
No container was created, started, stopped or exec'd into. "Reachable" is
decided by network membership: a container on `internal: true` networks only has
no default route, and a compose name resolves only among containers that share
a network.

Status is one of: **validated** — running here, its lane measured; **declared,
not running** — declared in the repo, no container here; **missing** — named by
a source, declared nowhere.

| Service (container) | How it is defined | What it runs | Identity | Model lane → reachable? | Data root | Ports | Status on SPARK |
|---|---|---|---|---|---|---|---|
| `agent-zero` (`pmoves-agent-zero-1`) | `docker-compose.agents.yml` (the monolith `docker-compose.yml` is identical), `build:` from `services/agent-zero/Dockerfile`, project `pmoves` | PMOVES stock `pmoves-agent-zero:latest` (`9d130261185c`, built 2026-10-21) = fork @ `3290759a1` (v2.13); container created 2026-11-19 | **DARKXSIDE** — the operator's login; the `agent0-sidecar (A0 digital-twin)` / `A0-SIDECAR` register spellings fold into `darkxside`. No identity labels | Default `ollama qwen3:30b-a3b-gpu` + `qwen3:8b-gpu @ http://172.17.0.1:11434` → **no** (docker0; three internal networks). `Registry` / `Fallback-1` name `pmoves-ollama` (shared `pmoves_api`) but tags it does not hold (`qwen3:8b`, `qwen2.5:32b`) | `pmoves/data/agent-zero/` (memory, knowledge, instruments, logs, runtime, usr) | `8080` / `8081` declared, loopback — **none published** | **validated** — running, healthy; every model lane dead |
| `a0-elder-melchor` (`pmoves-a0-elder-melchor`) | `docker-compose.a0-elder-melchor.yml`, its own edition (`services/a0-elder-melchor/Dockerfile`), project `pmoves` | `pmoves-a0-elder-melchor:local` (built 2026-11-19T17:58Z); mounts the repo `/workspace` ro and `~/.codex`, `~/.config/crush`, opencode state rw | none on the service; the node's declared identity is `pmoves-hermes-elder` | Default chat `glm-5.3 @ https://api.z.ai/api/coding/paas/v4` → **no** (the running container is on `pmoves_app` + `pmoves_bus` only, both internal, though the compose declares `pmoves_external`); utility `qwen3:8b @ 172.17.0.1` → no; `Cloud: GLM-5.3 (TensorZero)` → **yes** (`tensorzero-gateway` shares `pmoves_bus`); `Local: SPARK (host Ollama)`, `Registry` → no | named volumes `pmoves_a0-elder-{memory,knowledge,instruments,workdir}`; usr bind `pmoves/data/a0-elder-usr` | `8180` declared, loopback — none published | **validated** — running, healthy; one lane reachable |
| `agent-zero-darkxside-inst` (`pmoves-agent-zero-darkxside-inst`) | `docker-compose.agent-zero-instances.yml`, image-only, launcher-managed (`a0.launcher.instanceName: PMOVES-AGInTZeR0-darkxside`), `standalone`, network `pmoves-net` | upstream `agent0ai/agent-zero:latest` (v2.14 on 5090 — `AGENT_ZERO_API.md`) | **DARKXSIDE** (the DARKXSIDE Launcher instance; registered on the same usr dir) | its own `/a0/usr` → **not measurable from SPARK** | `~/agent-zero/PMOVES-AGInTZeR0-darkxside/usr` (default `C:/Users/russe/…`) | `60937` → 80, loopback | **declared, not running** — image absent; documented on 5090 |
| `agent-zero-miSSinglinc-inst` (`pmoves-agent-zero-miSSinglinc-inst`) | same file (PR #3519, 2026-11-23), image-only, launcher-managed `PMOVES-miSSingLinc`, `standalone`, `pmoves-net` | `ghcr.io/powerfulmoves/pmoves-agent-zero:latest` | **none declared** for the instance: it is named for MiSSinGLinC (registry agent `missinglinc_validator`) but carries no identity label and no vocabulary spelling | none declared (no presets, no `A0_SET_*`) → **not measurable**: it is on whatever its usr dir holds | `C:/Users/russe/agent-zero/PMOVES-miSSingLinc/usr` (default) | `60939` → 80, loopback (`A0MISS_PORT`) | **declared, not running** — "the missing link"; see below |
| `agent-zero-darkxside-vm` (`pmoves-agent-zero-darkxside-vm`) | `docker-compose.agent-zero-darkxside-vm.yml` (2026-10-09), image-only, launcher-managed `DARKSIDE-VM`, role `vm-instance`, `standalone`, `pmoves-net` | `ghcr.io/powerfulmoves/pmoves-agent-zero:pmoves-latest` | none on the service; the dockerised A0 on Z890 signs as **`z890-a0`** (`pmoves-docked-a0`) | none declared → **not measurable** | `./data/agent-zero-darkxside-vm/usr` | `60938` → 80, loopback | **declared, not running** — image absent |
| `agent-zero-darkxside` (`pmoves-agent-zero-darkxside`) | `docker-compose.darkxside-sidecar.yml`, project `darkxside-sidecar`, image-only, `env_file ./env.darkxside-sidecar`, `standalone`, `host.docker.internal` | `pmoves-agent-zero:latest` | **DARKXSIDE** (`AGENT_FORM=DARKXSIDE`) | variant `model-presets-darkxside.yaml`: `zai_coding glm-5.3` (`pmoves_external` attached) + embedding `qwen3-embedding:4b @ host.docker.internal:11434` (the host daemon holds it) → **not measured**: not running here | `./usr` in the sidecar project | `8092` → 8080, loopback | **declared, not running** — written for the 5090 host |
| `agent-zero-spark` (`pmoves-agent-zero-spark`) | `docker-compose.spark-sidecar.yml`, project `spark-sidecar`, image-only, `env_file ./env.spark-sidecar`, own network `spark_net` with its **own** `pmoves-ollama` service (`pmoves-ollama-spark`) | `pmoves-agent-zero:latest` | `AGENT_FORM=SPARK` — **no such form exists** (`configs/agents/forms/`: 5090-CLAUDE, DARKXSIDE, DEPLOYER, hyperagint, mavis, POWERFULMOVES) and `load_form()` raises on a missing file | `http://pmoves-ollama:11434/v1` → **not measured**: the sidecar project's own Ollama; not running here | `./usr` in the sidecar project | `8093` → 8080, loopback | **declared, not running** — `spark_net` does not exist; it would fail at startup as declared |
| `a0-darkxside` (`pmoves-a0-darkxside`) | `docker-compose.a0-instances.yml` (this page), image-only, docked, project `pmoves` | `pmoves-agent-zero:latest` | **DARKXSIDE** wearing `pmoves-docked-a0` | `zai_coding glm-5.3` (cloud; `pmoves_external` gives the route) + TensorZero by name (`pmoves_bus`) + local by name (`pmoves_api`) → **yes, by construction**; not started | `data/a0-instances/darkxside/` | `8380` / `8381`, loopback | **declared, not running** — not started |
| `a0-spark` (`pmoves-a0-spark`) | same file, image-only, docked, local-first | `pmoves-agent-zero:latest` | **`spark-a0`** wearing `pmoves-docked-a0` | `pmoves-ollama:11434` over `pmoves_api`, with the two tags that daemon holds → **yes, by construction**, tags measured present; not started | `data/a0-instances/spark/` | `8480` / `8481`, loopback | **declared, not running** — not started |
| `a0-cartographer` (`pmoves-a0-cartographer`) | same file, image-only, docked, research | `pmoves-agent-zero:latest` | **DeepSeek cascade, local-first** (operator 2026-12-25): Default `ollama_cloud deepseek-v4.1-flash:1214` (the first answering rung) → `Local: DeepSeek (compose Ollama)` `deepseek-v4.1-flash:cloud @ http://pmoves-ollama:11434` (tag pulled; 401 today — cloud-routed, daemon not signed in) → DeepSeek Harness (a harness, no lane) → `Local: DeepSeek (vLLM)` `@ http://vllm:8000/v1` (declared, not running) → parity lanes TensorZero + Local SPARK qwen3 → **yes by construction for the cloud rungs; local rungs measured dead today**; not started | `zai_coding glm-5.3` (cloud; `pmoves_external` gives the route) + TensorZero + Ollama Cloud + local by name → **yes, by construction**; not started | `data/a0-instances/cartographer/` | `8580` / `8581`, loopback | **declared, not running** — not started |
| `agent-zero-cartographer-inst` (`pmoves-agent-zero-cartographer-inst`) | `docker-compose.agent-zero-instances.yml`, image-only, launcher-managed `PMOVES-CARTOGRAPHER`, `standalone`, `pmoves-net` | `ghcr.io/powerfulmoves/pmoves-agent-zero:latest` | **`a0-cartographer`** (`AGENT_FORM=CARTOGRAPHER`) | none declared (`presets.yaml` lives in its usr dir) → **not measured**: not running here | `~/agent-zero-launcher/PMOVES-CARTOGRAPHER/usr` | `60940` → 80, loopback | **declared, not running** — the launcher starts it from its storage dir |
| the stock `agent-zero` on **Z890** | the same `docker-compose.agents.yml` service on node Z890 (`docker-compose.z890.yml` adds nothing to it) — not a separate service | the PMOVES stock image, built there | **`z890-a0`** — "The dockerised Agent Zero on Z890, its own agent" (`identity_vocabulary.yaml`); 3 register rows as `Z890-A0 (pmoves-docked-a0)` | not on this node → **not measurable from SPARK** | `pmoves/data/agent-zero/` on Z890 | `8080` / `8081` | **declared, not running here** — another node's instance |

No instance is **missing**: every Agent Zero a source names resolves to a
declared compose service. `tests/test_a0_instances.py` holds the table to the
composes — a service declared without a row, or a row for a service that no
longer exists, fails the suite.

### "The missing link" — `agent-zero-miSSinglinc-inst`

Three things share the name and are not each other:

1. **MiSSinGLinC**, the external peer-review validator — registry agent
   `missinglinc_validator` ("DangerRuss frame … Wave-0 staged; runtime-minted
   by Archon"; spec `AGENTS/MISSINGLINC_MINT_SPEC.md`, persona
   `persona.makeda.missinglinc`). It audits; it does not draft.
2. **`missing-link-hermes`**, the Hermes agent on the PMOVES-MISSLING-LINK node
   (`identity_vocabulary.yaml`; card `missling-link`).
3. **the Agent Zero instance** `agent-zero-miSSinglinc-inst` — "miSSingLinc
   first-class compose service (port 60939)", PR #3519. The port-ratchet
   learnings call it "the miSSingLinc instance".

So "the missing link" to validate is **declared, expected — and absent here**.
Validated the same way as the rest:

| Check | Result |
|---|---|
| Network `pmoves-net` (external) | exists — bridge, non-internal, 4 members |
| Port slot | registered: `A0MISS_PORT` 60939, loopback (`configs/ports.yaml`) |
| Image `ghcr.io/powerfulmoves/pmoves-agent-zero:latest` | **absent on SPARK** |
| Data root | default is `C:/Users/russe/…` — declared for the operator's Windows host, this node would need `A0MISS_USR_DIR` |
| Identity | **none declared for the instance**: nothing maps it to `missinglinc_validator` or to any vocabulary spelling, so on any host it has nothing to sign as |
| Model lane | **none declared**: no presets, no `A0_SET_*` — it is on whatever its usr dir holds |
| Healthcheck | `curl -fsS http://localhost:80/health` — needs curl in the image |

It is the same shape as the `agent-zero-darkxside-inst` it was modelled on
(standalone, launcher-managed, one usr bind, `pmoves-net`), and it shares that
service's two gaps: no declared identity, no declared lane.

### Findings this pass surfaced

Each belongs to a lane other than this page's; none is changed here.

1. **The stock's Default lane and three of the elder's four lanes are dead on
   this node** (rows 1–2). Both containers report `healthy`: `/healthz` is a
   child-process check.
2. **The running stock is drifted from the compose on main** — three networks
   against four, `TOPOLOGY_MODE=standalone` against `docked`, and
   `AGENTZERO_JETSTREAM=false` against the compose default `true`. The elder
   runs with `false` too, so **no Agent Zero on SPARK consumes
   `agentzero.task.v1` today**.
3. **`agent-zero-spark` (the sidecar) sets `AGENT_FORM=SPARK`**, a form that
   does not exist. `a0-spark` pins `POWERFULMOVES` for exactly this reason.
4. **`mk/a0-elder.mk` is never included** by `pmoves/Makefile`
   (`a0-elder-help` → "No rule to make target").
5. **The :60938 instance on Z890 has two names.** The register (2026-10-30,
   `Z890-A0 (pmoves-docked-a0)`, `fix/spark-a0-auth-reset`) calls the
   launcher-managed instance there `a0-inst-PMOVES-SPARK-A0`; the compose
   registered for that port names it `DARKSIDE-VM`. Same port, same node
   class (a `C:\agent-zero\…` usr mount). Which name the launcher shows now is
   not knowable from this node.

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

- `a0-spark` — **Default is local**: chat `qwen3-coder-next:latest`, utility
  `qwen3:30b-a3b-q4_K_M`, both `provider: ollama` at `http://pmoves-ollama:11434`
  (bare model names, bare host — litellm appends the rest); embedding is
  `huggingface` `sentence-transformers/all-MiniLM-L6-v2`, loaded in-container.
  A `'Cloud: GLM-5.3 (TensorZero)'` lane stays selectable by name.
- `a0-darkxside` — Default is the operator's cloud lane (`zai_coding`
  `glm-5.3`, the same lane as the DARKXSIDE sidecar), with the TensorZero lane
  by name, the same in-container embedding, and — also by name —
  `'Local: SPARK (compose Ollama)'`, the same two tags as `a0-spark`'s Default.

**Bound to what the lane already holds.** This node has **two** Ollamas, and
they hold different tags (measured 2026-12-22 with read-only `GET /api/tags`):

| Daemon | Where | Holds |
|---|---|---|
| compose `pmoves-ollama` — **the lane** | `pmoves-pmoves-ollama-1` (`ollama/ollama:0.31.2`), in-network `pmoves-ollama:11434`, host-published `127.0.0.1:11435` | `qwen3-coder-next:latest` (79.7B, Q4_K_M, 51.7 GB), `qwen3:30b-a3b-q4_K_M` (30.5B, Q4_K_M, 18.6 GB) |
| host systemd `ollama` | `*:11434` (v0.30.0) | 19 tags incl. `qwen3-coder:30b`, `qwen3:8b`, `gemma4:26b`, `nemotron-3-super:120b` |

"Already pulled" is therefore measured on the **lane**, and `qwen3-coder:30b`
/ `qwen3:8b` are *not* on it: they live on the host daemon, which is reached
at a host address — the lane this overlay exists to leave. Binding them would
reproduce the stock failure. Model facts (POWERFULMOVES/Pmoves-models.dev,
`models.json` on `dev`): `qwen/qwen3-coder-next` context 262,144, `tools` +
`tool_choice` supported, sparse MoE 80B total / 3B active; the Qwen3 30B-A3B
instruct line, context 262,144, tools supported. It is the fleet's declared
local coding family (`launcher/profiles/pmoves-hermes-{5090,z890}.json`:
`"default": "qwen3-coder:30b"`; `identity_vocabulary.yaml` `spark-crush`:
"config default `ollama/qwen3-coder:30b` (large) / `ollama/qwen3:8b`
(small)") — the same large/small role split, on the tags this lane holds. The
register recorded the same home on 2026-08-26: coder-next "recovered … in the
IN-NETWORK compose ollama (`pmoves-ollama` alias)".

**Later options, not bound.** The larger suits `gemma4-dense` (`gemma4:31b`)
and `qwen3.6` (`qwen3.6:27b-q4_K_M`) were the first binding. Neither tag is
pulled on the lane; each remains a declared suit, and is a later option once
pulled (`make -C pmoves model-pull MODEL=<tag>`), to be named in a preset.
`tests/test_a0_instances.py` pins that they are neither bound nor lost.

Memory at first bring-up, measured: the two lanes are 70.3 GB of weights on
the node's 128 GB unified memory; at measurement the host had 121 GiB RAM,
90 used, 30 available, and nothing large was loaded on either daemon. The
compose Ollama's cgroup is 8 GiB RAM / 16 GiB swap; it served coder-next from
this deployment before (register, 2026-08-26).

The binding follows [`PMOVES_MODEL_INTEGRATION_FRAMEWORK.md`](../PMOVES_MODEL_INTEGRATION_FRAMEWORK.md)
§5: the `A0_SET_` prefix names the env var that carries the endpoint.
`a0-spark` sets `A0_SET_chat_model` and `A0_SET_utility_model` to the two
bound tags; `tests/test_a0_instances.py` pins those values, the label
`com.pmoves.model-tags` and the Default lane together so they cannot drift.

### Which lane bring-up checks

Because the live file is never overwritten, the lane an instance will use is
**the live `presets.yaml` when one exists, else the checked-in variant that is
about to be seeded**. Preflight reads exactly that (selection from the live
`config.yaml`, else `Default`), prints it, and reach-checks the compose
services *that lane* names — not the `A0_SET_*` environment. If an
`A0_SET_*model` override (`A0_SPARK_CHAT_MODEL`, `A0_SPARK_UTILITY_MODEL`,
`PMOVES_OLLAMA_BASE_URL`) contradicts it, bring-up refuses and names both: A0
2.5 would silently ignore the override.

### Known gap — context (still open)

The weights gap is closed by the binding above: both bound tags are on the
lane, so the Default lane answers without a pull. What remains is the
Ollama-side context. `ctx_length` in a preset is A0's own budget; the
Ollama-side `num_ctx` is whatever the daemon defaults to (`OLLAMA_CONTEXT_LENGTH`
is not set on `pmoves-ollama`) until the suit enforcer lands (PR #3379, open),
which would apply a suit's `ollama_config` (`num_gpu 999`, `num_ctx 32768`).
Until then, a short context truncates A0's ~14.5k-token prompt (Known Road,
failure 5). Both bound models natively take 262,144 (models.dev), so the
ceiling is the daemon's setting, not the weights.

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

# 3. NOTHING TO PULL. Both bound tags are already on the compose Ollama.
#    Pulling gemma4:31b / qwen3.6:27b-q4_K_M is a LATER option, not a step.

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
  chat      : ollama qwen3-coder-next:latest @ http://pmoves-ollama:11434 -> 200  (one-token completion from inside pmoves-a0-spark)
  utility   : ollama qwen3:30b-a3b-q4_K_M @ http://pmoves-ollama:11434 -> 200
  embedding : huggingface sentence-transformers/all-MiniLM-L6-v2 @ <provider default> (in-container weights; not probed)
  verdict   : PASS
```

A lane that names a tag the lane's daemon does not hold answers `404`, and
the row says so with the pull road — for instance `ollama gemma4:31b @
http://pmoves-ollama:11434 -> 404 (model not pulled? make -C pmoves
model-pull MODEL=gemma4:31b)` if a later-option suit is selected before it is
pulled.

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

## Decisions resolved

The five decisions this page used to leave open, each with the source that
decided it (2026-12-22). Nothing was upgraded, started, stopped or exec'd
into; every measurement was read-only.

| # | Decision | Answer | Deciding source |
|---|---|---|---|
| 1 | "Agent Zero needs to be latest" | The stock image is **at the fork's tracked head — not behind the pin**. It is **217 commits / three releases behind upstream** (v2.14–v2.16) and **52 main commits behind its own Dockerfile inputs**. Road: fork ← upstream, then a **gitlink promotion** *plus the Dockerfile ref*, then rebuild. | `.gitmodules`, `services/agent-zero/Dockerfile`, `fork-sync.yml`, the `fleet-fork-sync` skill, `AGENTS.md` *Submodule Workflow*, GitHub compare |
| 2 | Weights | Bind to the tags **the lane** already holds: chat `qwen3-coder-next:latest`, utility `qwen3:30b-a3b-q4_K_M`. `qwen3-coder:30b` / `qwen3:8b` are on the *host* daemon, not the lane. Larger suits stay later options. | Operator decision; `GET /api/tags` on both daemons; Pmoves-models.dev; the launcher profiles; register 2026-08-26 |
| 3 | Narrow `a0-spark`'s env? | **No.** The full `env_file` is the documented contract, and it is load-bearing. | The image's own code (`services/agent-zero`, `services/common`); the fork at `3290759a1`; stock and elder parity |
| 4 | Mint `spark-a0`? | **Yes — exactly as deep as `z890-a0`: one `identities:` entry.** A registry entry is *not* required for the instance to act. | `identity_vocabulary.yaml` (`z890-a0`, `darkxside`); PR #3353; register 2026-09-17 and 2026-09-19; the card policy |
| 5 | Docker socket on `a0-spark`? | **Not wired — and not needed.** | Fork source at `3290759a1`; the stock compose's own comment; `services/agent-zero/mcp_server.py` |

### 1. What "latest" means for the stock image

| Fact | Value |
|---|---|
| Running image | `pmoves-agent-zero:latest`, id `9d130261185c…`, created **2026-10-21T17:33:24Z**, arm64, 5.88 GB; compose 5.2.0 / buildah 1.42.1; base `agent0ai/agent-zero-base:latest` (Kali 2026.02.01 labels) |
| Running container | `pmoves-agent-zero-1`, created 2026-11-19T18:24:07Z, config-hash `7b4ea4d2…` |
| Built from | `services/agent-zero/Dockerfile`, `ARG AGENT_ZERO_REF=PMOVES.AI-Edition-v2.13`, `git clone --depth=1 --branch` — **from the fork, not from the submodule checkout** |
| That branch | `PMOVES.AI-Edition-v2.13` = `PMOVES.AI-Edition-Hardened` = **`3290759a1`** (2026-09-24, "Merge upstream agent0ai/agent-zero v2.13") |
| The pin | `.gitmodules`: `submodule.PMOVES-Agent-Zero`, url `POWERFULMOVES/PMOVES-Agent-Zero.git`, `branch = PMOVES.AI-Edition-Hardened`. Gitlink `3290759a1` at this PR's head, at `origin/main`, and at the build-time main (`f6d44c8fc`, 2026-10-21T17:28Z — five minutes before the image). Not checked out in this worktree. |
| Fork head | `PMOVES.AI-Edition-Hardened` = `3290759a1` |

On the axis the fleet tracks — the fork's hardened branch — **image = pin =
fork head: the stock instance is not behind.** It is behind on two others:

- **Upstream.** `agent0ai/agent-zero` `main` is `a6e41ca53` (2026-11-20). The
  fork is **+61 / −217** (diverged; merge-base `e3051fb58` = v2.13). Three
  releases have landed since — v2.14 (2026-10-13), v2.15 (2026-11-01), v2.16
  (2026-11-17). The fork holds an **unmerged** sync branch
  `chore/agent-zero-upstream-v2.14` (`b022fd562`, 2026-10-30, "Merge upstream
  v2.14 — 52 commits, 182 files"); nothing exists for v2.15 or v2.16.
- **Its own image inputs.** 52 commits on `origin/main` since `f6d44c8fc`
  touch `services/`, `chit/`, `contracts/` or `configs/` — four of the trees
  the Dockerfile `COPY`s — 6 of them under `services/agent-zero`. Among them
  PR #3388 (2026-12-01): `/healthz` and the NATS connect log stop exposing
  NATS credentials. This is the class the register recorded on 2026-08-26,
  when an image older than its Dockerfile restart-looped.

**The documented upgrade road** (`.claude/skills/fleet-fork-sync`; `AGENTS.md`
*Submodule Workflow*; `.github/workflows/fork-sync.yml`). Two layers, in
order, then a rebuild:

1. **fork ← upstream.** `fork-sync.yml` lists
   `agent0ai/agent-zero|PMOVES-Agent-Zero`. With the fork 61 ahead and the
   workflow's `ahead_max` default of 20, it classifies this fork `MANUAL` —
   the skill's Step 4: merge `upstream/main` into
   `PMOVES.AI-Edition-Hardened` by hand on a `sync/upstream-<date>-merge`
   branch, PR **in the fork**, merged with a merge commit, never a squash.
2. **gitlink ← fork — yes, this is a gitlink promotion.** Only on a clean
   fast-forward (`compare` says `ahead`; `diverged` means stop):
   `git update-index --cacheinfo 160000,<new>,PMOVES-Agent-Zero`, committed as
   `chore(submodules): promote …`, PR through the guarded closeout
   (`make -C pmoves pr-closeout-merge`), with `make -C pmoves
   submodule-integrity` and the merge-gate's `agent-zero-pin-check` green.
3. **The Dockerfile ref, in the same promotion.** `AGENT_ZERO_REF` names the
   frozen version branch `PMOVES.AI-Edition-v2.13`; its comment says "matches
   the submodule branch", which holds today only because both names sit on
   `3290759a1`. After a promotion the rebuild would re-clone v2.13 behind a
   gitlink that says otherwise. **Target:** the branch that carries the merge
   (or `PMOVES.AI-Edition-Hardened`). **Pin:** the promoted commit.
4. **Rebuild, then recreate.** `make -C pmoves a0-instances-stock-image`
   builds only. The recreate is the Known Road for a single service
   (`AGENTS.md`, *Operating in This Repo*: the secrets funnel, then that
   service's own `up-*` target): there is no single-service target for the
   stock A0, and `up-agents` is the monolith that recreates the drifted
   stock — an operator decision, which is why the sequence above guards
   against it. The published alternative,
   `ghcr.io/powerfulmoves/pmoves-agent-zero:pmoves-latest`
   (`up-agents-published`), is **absent on this node**.

### 2. Weights

See [*Models*](#models). In one line: "already pulled" is a property of the
**lane** (`pmoves-ollama`, host-published `127.0.0.1:11435`), and on that
daemon the coding model is `qwen3-coder-next:latest` with `qwen3:30b-a3b-q4_K_M`
beside it. `a0-darkxside` binds no local weights, so its Default (the
operator's cloud lane) is unchanged; it gains the same two tags as a lane by
name.

### 3. Why `a0-spark`'s env is not narrowed

Three layers of the image's own code read the **process environment by name**:

- the fork: `helpers/dotenv.py::get_dotenv_value` is `os.getenv(key, default)`,
  and `models.get_api_key(service)` looks up `API_KEY_<SERVICE>`,
  `<SERVICE>_API_KEY` and `<SERVICE>_API_TOKEN` — a name derived from
  **whichever provider a user selects** (`3290759a1`);
- the supervisor: `services/agent-zero/main.py` and `mcp_server.py`;
- `services/common/*`.

A scan of the last two finds **93 variable names** read at runtime. Only
**26** of them are in `a0-spark`'s explicit `environment:` block; the other
**67 arrive only through `env_file`**. Among them, each a feature the
instance offers:
`SUPABASE_JWT_SECRET` (A2A auth — `AGENT_ZERO_API.md`: the a2a routes validate
the bearer against it), `TENSORZERO_URL` (the by-name cloud lane), `E2B_API_KEY`
(the `e2b.*` MCP commands), `NOTEBOOK_API_URL` / `NOTEBOOK_API_TOKEN` (the
notebook MCP), `CHIT_SIGNING_KEY` (signing inside the container),
`SUPABASE_URL`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `COMPOSE_PROJECT_NAME`.

Dropping `env_file` for an explicit list would switch those off **silently**:
`/healthz` stays 200 while A2A, the TensorZero lane, two MCP servers and CHIT
signing stop working — a green-while-dead shape `prove` does not probe. The
set is also open (a provider added in the UI brings its own
`<SERVICE>_API_KEY`), so a narrowed list could only ever be a snapshot.
Parity agrees: stock and the elder both carry `env.shared` + `env.tier-agent`
(the elder adds `env.tier-llm`) through `env_file`.

Decision: keep `env_file` exactly as stock.
`test_the_env_file_is_load_bearing_not_decorative` pins the reason — it
re-scans the image's code and fails if those names stop being read, or start
being set explicitly.

### 4. The identity `spark-a0`, and the four-part convention

**A registry entry is not required for the instance to act.** The gate that
decides whether an author string is accepted
(`pmoves/tests/test_identity_lineage.py`) resolves it in
`identity_vocabulary.yaml`; `agent_registry.yaml` is not consulted, and the
precedent has no key there. The operator's own framing says why (register,
2026-09-17, `DARKXSIDE`): the signing card "is NOT an unlock or an authority
gate. It is a LIVING DOC OF PROVENANCE … a provenance model lets agents act
and keeps the record current". The registry's `agent_zero` key is the
harness's agent and carries a *shared* signature (`claude-opus`, six keys),
which the vocabulary file forbids aliasing to a new identity. Acting needs
the **declaration**, and that is all that was added.

DARKXSIDE's four parts, and what each instance holds in each — by the
`z890-a0` precedent (PR #3353):

| Part | DARKXSIDE | `a0-spark` (`spark-a0`) | `a0-darkxside` |
|---|---|---|---|
| **1 — identity** | `pmoves/config/identity_vocabulary.yaml`, `canonical: darkxside` (aliases `DARKXSIDE`, `agent0-sidecar`, `A0-SIDECAR`, …; nodeless on purpose) | **added**, the `z890-a0` shape: `canonical: spark-a0`, `aliases: ["SPARK-A0"]`, `node: spark` | wears DARKXSIDE's |
| **2 — signature** | `pmoves/config/agent_signatures.yaml`, `darkxside:` | not minted — as `z890-a0` | wears DARKXSIDE's |
| **3 — signing card** | `pmoves/config/signing_identity_cards.yaml`, card `…0001`, `agent_id: darkxside` | not minted — the card policy is "cards seeded only when an agent_id starts emitting trail entries"; `z890-a0` records the same deferral | wears DARKXSIDE's |
| **4 — register form** | signs `DARKXSIDE` (no parenthetical, no `register_form` field) | signs `SPARK-A0 (pmoves-docked-a0)` — declared before first use, no row yet | signs `DARKXSIDE (pmoves-docked-a0)` |

Both instances wear the same harness, `pmoves-docked-a0`, already declared
under `harnesses:`; its note now records that SPARK wears it too.

Two files hold no row, for DARKXSIDE and for `spark-a0` alike:

- `agent_registry.yaml` — DARKXSIDE has only `darkxside_persona` (signature
  `darkxside-persona`: a persona, not the identity); `z890-a0` has no key.
- `configs/node-vocabulary.yaml` — DARKXSIDE is nodeless, and `z890-a0` is in
  no `default_identity` / `cipher_agent_id`, so `spark-a0` is in none either.
  A row there is the launcher-harness shape (`knuckles-kimi`: registry key +
  team slot + launcher harness), which `validate_agent_registry.py` then
  requires to be wired end to end — not this one.

> **This PR appends to `pmoves/config/identity_vocabulary.yaml`**, which other
> open PRs append to as well. The addition is one `identities:` entry after
> `z890-a0` and one sentence on the `pmoves-docked-a0` note, in its own
> commit so it can be re-based alone. The register was not edited.

### 5. Why `a0-spark` has no Docker socket

- **The `docker` MCP server is the only consumer in this deployment.** The
  stock compose mounts the socket "for the orchestrator's docker MCP
  (mcp/docker via A0_SET_mcp_servers). This grants Agent Zero full container
  control — an intentional posture for the primary orchestrator", and adds
  `DOCKER_GID` so the runtime user can reach it. The PMOVES Dockerfile
  installs the docker CLI for it ("Agent Zero is the primary orchestrator");
  the fork's own runtime image installs none (`docker/run/fs/ins/*` at
  `3290759a1`).
- **A0's own code execution does not use it here.** At `3290759a1`,
  `plugins/_code_execution/tools/code_execution_tool.py::_resolve_ssh_enabled`
  returns `not runtime.is_dockerized()` for the default `auto`. Under
  `--dockerized=true` (the compose default in `AGENT_ZERO_EXTRA_ARGS`) that is
  false, so the tool opens a `LocalInteractiveSession` — a shell inside the
  instance. The Docker-API client, `helpers/docker.py::DockerContainerManager`
  (`docker.from_env()`), belongs to the SSH path that non-dockerized installs
  take. Setting the option to an explicit `true` opts back into that path;
  nothing in this overlay does.
- **Sandboxes, in the fork's sense, are that ad-hoc SSH container** — see the
  previous point.
- **The Danger Room / E2B is not the socket.** `PMOVES-E2B-Danger-Room` and
  `-Desktop` are a separate E2B stack
  ([`E2B_INTEGRATION.md`](../integrations/E2B_INTEGRATION.md)) reached over
  HTTP. The `e2b.*` commands of `AGENT_ZERO_API.md` are implemented by the
  PMOVES supervisor (`services/agent-zero/mcp_server.py`) and need
  `E2B_API_KEY` — set explicitly only by `docker-compose.vps.override.yml`,
  otherwise whatever `env_file` carries — and egress.

`a0-spark` is the node's local-first instance, not the orchestrator, so it
keeps none of the three: no socket, no `DOCKER_GID` grant, no `docker` MCP
entry (nothing advertises a tool that cannot work). `a0-darkxside` keeps all
three, as stock does. Pinned by
`test_spark_has_no_docker_socket_and_advertises_no_docker_mcp`.

### Still open (operator)

- **Context length** — land the suit enforcer (#3379) or set
  `OLLAMA_CONTEXT_LENGTH` on `pmoves-ollama` (*Known gap*).
- **Memory at first bring-up** — 70.3 GB of weights against about 30 GiB
  available when measured (*Models*).
- **Whether to recreate the drifted stock and elder** to pick up main's
  compose and PR #3388 — the recreate is `up-agents`, which touches ten
  services.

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
| `pmoves/config/identity_vocabulary.yaml` | the `spark-a0` identity (one `identities:` entry; harness `pmoves-docked-a0` already declared) |
| `pmoves/tests/test_a0_instances.py` | offline tests (shape, reach, lane, presets, identity, env, socket, inventory, acceptance) |
