# vLLM local serve precondition — `deepseek-v4.1-flash`

**Status: DECLARED, NOT RUNNING.** Measured 2026-12-26: no `vllm` service
in the main compose stack and nothing listening on host port 8000 or 8090.
Nothing in this document or in `docker-compose.vllm.yml` claims the service
is running. It is running only when a live `GET /v1/models` answers.

## What exists now (declared)

| Artifact | Path |
| --- | --- |
| Compose overlay, service `vllm` | `pmoves/docker-compose.vllm.yml` |
| Host port slot `VLLM_HOST_PORT` = 8132 | `pmoves/configs/ports.yaml` (service `vllm`) |
| Start / prove / stop targets | `pmoves/mk/vllm.mk` |
| Preset that points at it | `pmoves/config/agent-zero/model-presets-a0-cartographer.yaml` (`api_base: http://vllm:8000/v1`) |

The container-internal port is 8000, so the preset's `http://vllm:8000/v1`
resolves on the stack network by service name. **Host port 8000 belongs to
Supabase Kong** (`SUPABASE_KONG_PROXY_PORT`), and 8090 is
`RETRIEVAL_EVAL_PORT`; the host slot chosen for vLLM is **8132**, which was
unclaimed in the registry and in every compose file when registered.

Flags follow the fold-in fork `Pmoves-vllm-skills`
(`vllm-project/vllm-skills`, Apache-2.0),
`plugins/vllm-skills/skills/vllm-deploy-docker/SKILL.md`:
`--gpus all` → `deploy.resources.reservations.devices`; `--ipc=host` →
`ipc: host`; HF cache mount; `HF_TOKEN` for private/rate-limited pulls.

## Precondition to actually SERVE `deepseek-v4.1-flash`

All four must hold on the node that runs the container:

1. **GPU node** — NVIDIA GPU with a driver compatible with the pinned
   `vllm/vllm-openai` image, plus `nvidia-container-toolkit` installed and
   Docker restarted so the runtime is registered (`nvidia-smi` must answer).
2. **Model weights** — `deepseek-v4.1-flash` resolvable by vLLM, either from
   the HF Hub (with `HF_TOKEN` if gated) or pre-staged in the mounted HF cache
   (`VLLM_HF_CACHE`, default `/mnt/models/hf`). The mount exists so weights are
   not re-downloaded per container start.
3. **Memory** — enough GPU VRAM for the model at the configured
   `--gpu-memory-utilization` (default 0.90); OOM means a smaller model or more
   VRAM, not a retry loop.
4. **Host port 8132 free** — if another process holds it, the overlay fails to
   bind; the port registry is the authority and this slot is registered there.

## How to start and prove

Known Roads only:

```bash
make -C pmoves up-vllm-server     # refuses on a node without nvidia-smi
make -C pmoves smoke-vllm-models  # GET http://127.0.0.1:8132/v1/models
```

`smoke-vllm-models` exits non-zero with the precondition reminder when
`/v1/models` does not answer. A passing curl is the only acceptance signal
this lane has — `vllm-server-status` is liveness only and is NOT acceptance.

## Why 8000/8090 are not usable as host slots

- `SUPABASE_KONG_PROXY_PORT` (docker-compose.core.yml, docker-compose.yml)
  publishes host 8000, container 8000.
- `RETRIEVAL_EVAL_PORT` (docker-compose.workers.yml, docker-compose.yml)
  publishes host 8090.

So vLLM publishes `${VLLM_BIND:-127.0.0.1}:${VLLM_HOST_PORT:-8132}:8000`.
The host side is loopback-bound by default; the preset reaches the container
over the stack network.
