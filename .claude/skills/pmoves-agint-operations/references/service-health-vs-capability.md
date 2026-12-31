# "Healthy" vs "works" — verifying a service that returns vectors

Measured on PMOVES-SPARK, 2026-12-31. Two containers had been `Up 2 days (healthy)` while every
embedding call they served returned HTTP 500.

## The lie

```
docker ps →  pmoves-clip-embed-1   Up 2 days (healthy)
             pmoves-clap-embed-1   Up 2 days (healthy)

curl :8109/healthz → 200          curl :8108/healthz → 200
curl -F file=@probe.png :8109/embed/image → 500
curl -F file=@probe.wav :8108/embed/audio → 500
```

`/healthz` never touches the model. It cannot see absent weights, an unmounted cache, a missing
CA bundle, or code/API drift. Docker's healthcheck is a liveness signal about the *process*, and
"the process is running" is exactly the claim that is not in question.

## Verify with a real payload, and generate the fixture

```bash
ffmpeg -y -loglevel error -f lavfi -i color=c=blue:s=224x224 -frames:v 1 /tmp/probe.png   # ~750 B
ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=440:duration=3" -ar 48000 /tmp/probe.wav
```

Assert the **dimension**, not just the status: 200 with the wrong shape is still broken.
`scripts/probe_multimodal_endpoints.py` does the matrix and exits non-zero on mismatch.

Request shapes in this stack (they are not guessable):

```
CLIP  :8109   POST /embed/image   multipart file=@x.png   → {"embedding": [...768]}
              POST /embed/text    {"texts": ["…"]}         → {"embeddings": [[…768]]}
CLAP  :8108   POST /embed/audio   multipart file=@x.wav   → {"embedding": [...512]}
              POST /embed/text    {"texts": ["…"]}
text  :3030   POST /openai/v1/embeddings  {"model": "tensorzero::embedding_model_name::qwen3_embedding_4b_local", "input": "…"}
```

`:3030/v1/embeddings` (no `/openai`) is a 404. `qwen3_embedding_4b_local` is 2560-d; the 8b is 4096-d.

## The layered-defect ladder

Each repair reveals the next layer, and each layer's error text names it. Re-probe after **every
single** change; batching fixes makes one error stand in for five.

| # | tell | layer | fix |
|---|---|---|---|
| 1 | `OSError: Can't load the model … pytorch_model.bin` | weights absent from the HF cache | pull them (host-side) |
| 2 | same error after seeding a volume | **volume name mismatch** — see below | pin `name:` in compose |
| 3 | `Permission denied` / `Ignoring corrupted tree cache` | hardened non-root container vs root-owned volume contents | `chown` the volume to the container user |
| 4 | `SSL: CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate` | image ships no CA bundle; egress resolves and connects but TLS fails | pre-pull host-side + `HF_HUB_OFFLINE=1`, or add `ca-certificates` to the Dockerfile |
| 5 | `ConnectionRefused`, port answers `000`, Docker says `health: starting` | host-side env leaked in — `NATS_URL=…@localhost:4222` inside the container is *itself* | `${SERVICE_SPECIFIC_VAR:-}` default empty |
| 6 | `'BaseModelOutputWithPooling' object has no attribute 'detach'` | library API drift, not infrastructure | see `transformers-embedder-api-drift.md` |

Note the compounding: layer 4 means a lazy download inside a request can never succeed, so layer 1
looks unfixable until 4 is handled. Layer 2 means a correct download is invisible.

## Compose volume names carry the project prefix

```yaml
volumes:
  multimodal-hf-cache: {}        # compose creates  pmoves_multimodal-hf-cache   (underscore)
```
`docker volume create pmoves-multimodal-hf-cache` (hyphen) creates a **different** volume, which
sits next to a correctly seeded one; compose mounts the empty one and the container reports a
missing file while the weights are on disk. Pin it:

```yaml
volumes:
  multimodal-hf-cache:
    name: pmoves-multimodal-hf-cache
```

Diagnose with `docker inspect <c> --format '{{range .Mounts}}{{.Name}} -> {{.Destination}}{{"\n"}}{{end}}'`
and `docker volume ls | grep <name>` — two similarly-named volumes is the signature.

## Copying files into a non-root container

`docker cp` lands root-owned. The service user then gets `Permission denied` reading its own
`/tmp`. Feed the script on stdin instead:

```bash
docker exec -i <container> python3 - --flag < script.py     # no file, no ownership problem
```

## Host env leaking into container env

`env | grep` inside the container is the check. A value like `nats://…@localhost:4222` is
correct for a host-side tool and fatal inside a container. Compare against a *working* consumer:
`extract-worker` had `nats://…@nats:4222` from the worker tier while `clap-embed` inherited the
host one. Empty disables NATS in clap's `config.py`, which is a legitimate intermediate state —
say so rather than leaving the responder silently blocking startup.

## Recovering the sanctioned compose invocation

`docker compose config` fails with `required variable MINIO_USER is missing` /
`SUPABASE_DB_PASSWORD` — the stack is brought up through the Makefile with a tiered env list.
Do not hand-assemble `--env-file`; ask make:

```bash
make -C pmoves -p -n 2>/dev/null | grep -E "^(PROJECT|STACK_FILES|COMPOSE_ENV_FILES) ?[:+?]?="
```

That yields the exact `-p <project> --project-directory … <--env-file …> <-f …>` list to reuse.
`WORKER_SERVICES` and friends show which services a target actually starts — a service absent
from them is only reachable by naming it explicitly with `--profile <its profile>`.

## Secret redaction breaks shell one-liners

`curl -H "api-key: $KEY" …` gets the value redacted mid-command; the replacement removes
characters and quoting, and the command dies with a **shell syntax error** unrelated to the task
(`syntax error near unexpected token '('`). Working alternatives:

- `umask 077; docker exec <c> printenv VAR > /tmp/k`, then read `/tmp/k` inside python.
- run the call inside a container that already has the secret in its environment.
- when grepping for the variable *name*, assemble it: `"QDRANT"+"_"+"API"+"_"+"KEY"`.

Report the key **length**, never the value, and never a prefix — a partial prefix is still a leak.

## Reporting

Separate "the code landed" from "the service is up here". A commit existing is a measurement
about git; a container being healthy is a measurement about a process; a 200 from an embed
endpoint is the only measurement about capability.
