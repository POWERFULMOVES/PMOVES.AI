# Repairing a multimodal embedder that is "healthy" but 500s

Measured 2026-12-31 on PMOVES-SPARK, taking `pmoves-clip-embed-1` (`:8109`) and
`pmoves-clap-embed-1` (`:8108`) from `Up 2 days (healthy)` + every call 500 → **768-d and 512-d
returning HTTP 200**. Six distinct defects, each with a different-looking symptom. The value here
is the **symptom → layer table**: the error message tells you which of these you are looking at, so
you stop guessing between "weights", "mount", "TLS", "code" and "env".

## Symptom → layer

| symptom | layer | first check |
|---|---|---|
| `Can't load the model for 'X' … pytorch_model.bin` | weights absent | is the repo in the HF cache at all? |
| `Can't load the model` **and** the cache has it | wrong volume mounted, or TLS | see *volume prefix trap* and *TLS* below |
| `Can't load image processor … preprocessor_config.json` while `ls` shows that file | the container is reading a **different, empty** cache path | `docker exec <c> ls $HF_HOME/hub` |
| `SSL: CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate` | image has no CA bundle | `docker exec <c> python -c "import urllib.request as u; u.urlopen('https://huggingface.co',timeout=8)"` |
| `'BaseModelOutputWithPooling' object has no attribute 'detach'` | dependency version drift (transformers ≥5) | see *transformers 5.x drift* |
| `You have to specify input_ids` on an image call | calling `model(**inputs)` with one modality | same |
| container `Up (health: starting)` forever, `curl` gives 000 | startup blocked on a dependency, port never bound | `docker logs` tail for `ConnectionRefused` |
| `healthz` 200 but embeddings 500 | `/healthz` does not touch the model | probe with a real payload |

## transformers 5.x drift (the code-level bugs)

Against `transformers 5.27.1`, both embedders were written for 4.x. Three separate breakages:

1. **`get_image_features()` / `get_text_features()` return a `BaseModelOutputWithPooling`, not a
   tensor.** So `feats.detach()` raises `AttributeError`. Unwrap first:
   ```python
   feats = self.model.get_image_features(**inputs)
   if hasattr(feats, "pooler_output") and feats.pooler_output is not None:
       feats = feats.pooler_output
   ```
2. **`self.model(**inputs)` with only one modality is not safe.** `CLIPModel.forward` reaches
   `get_text_features` and raises `ValueError: You have to specify input_ids`. Use the
   modality-specific helper — do not "simplify" to `model(**inputs)`.
3. **`pooler_output` is ALREADY the projected CLIP embedding.** Verified: `projection_dim=768`
   while `hidden=1024`, and `pooler_output` comes back `(1, 768)`. Re-projecting it through
   `visual_projection` raises `RuntimeError: mm: mat1 and mat2 shapes cannot be multiplied
   (1x768 and 1024x768)` — **that error is the tell that the space is already correct**, so
   remove the projection rather than debugging the shapes.

CLAP had a fourth: **the processor kwarg was renamed `audios=` → `audio=`**, and in 5.x it raises
`ValueError: You passed keyword argument 'audios' which is deprecated` instead of warning. Be
version-tolerant rather than pinning:

```python
try:
    inputs = self.processor(audio=payload, sampling_rate=self.sr, return_tensors="pt")
except (TypeError, ValueError):
    inputs = self.processor(audios=payload, sampling_rate=self.sr, return_tensors="pt")
```

Confirm what a specific image actually does before writing the fix — one exec answers it:

```bash
docker exec -i <container> python - <<'PY'
import transformers, torch, numpy as np
from PIL import Image
from transformers import CLIPProcessor, CLIPModel
print(transformers.__version__)
p=CLIPProcessor.from_pretrained("openai/clip-vit-large-patch14"); m=CLIPModel.from_pretrained("openai/clip-vit-large-patch14").eval()
img=Image.fromarray(np.zeros((224,224,3),dtype="uint8"),"RGB")
with torch.no_grad():
    f=m.get_image_features(**p(images=[img],return_tensors="pt"))
print(type(f).__name__, tuple(f.pooler_output.shape))
PY
```

## The compose volume prefix trap (silent, costs an hour)

`docker compose -p pmoves` **prefixes named volumes with the project**: a declaration of
`multimodal-hf-cache` becomes `pmoves_multimodal-hf-cache` (**underscore**). If you created the
volume by hand as `pmoves-multimodal-hf-cache` (**hyphen**) and seeded it, compose happily creates
its own empty one and mounts that:

```
docker volume ls | grep multimodal
  pmoves-multimodal-hf-cache     ← seeded, 7.1 GB
  pmoves_multimodal-hf-cache     ← empty, and this is the one mounted
```

Symptom: `HF_HOME` is correct, `ls $HF_HOME/hub` inside the container is **empty**, and
transformers reports "Can't load … preprocessor_config.json" while the weights demonstrably exist.
Diagnose with `docker inspect <c> --format '{{range .Mounts}}{{.Name}} -> {{.Destination}}{{"\n"}}{{end}}'`.

Fix by pinning the name so it is deterministic across projects *and* nodes:

```yaml
volumes:
  multimodal-hf-cache:
    name: pmoves-multimodal-hf-cache
```

## Discovering the sanctioned compose invocation

Bare `docker compose ... config` in `pmoves/` dies on the first missing tier variable
(`MINIO_USER`, then `SUPABASE_DB_PASSWORD`, …). Do not hand-assemble `--env-file` flags. Ask make
for the resolved values and reproduce exactly what the stack uses:

```bash
make -p -n 2>/dev/null | grep -E "^(PROJECT|STACK_FILES|COMPOSE_ENV_FILES) ?[:+?]?="
```

That yields `PROJECT`, an ordered `--env-file` list (`env.shared`, each `env.tier-*`, the
`.urlencoded` one) and the `-f` stack list. Then:

```bash
docker compose -p "$PROJECT" --project-directory "$PWD" \
  <--env-file list> <-f stack files> --profile orchestration \
  up -d --force-recreate --no-deps <service>
```

Note `--profile`: `clip-embed`/`clap-embed` live under `orchestration`, and they are **not** in
`WORKER_SERVICES`, so `make up-workers` will never bring them up.

## A host-side env value leaking into a container

`clap-embed` had `NATS_URL=nats://…@localhost:4222` — a value meant for host-side tools, inherited
from the applied tier env. Inside the container `localhost` is the container, so the NATS responder
blocked on `ConnectionRefusedError` at startup and `:8108` **never bound**, while Docker reported
`health: starting` indefinitely.

Comparison is the fastest diagnosis — read the same variable from a service of the same tier that
works:

```bash
for c in pmoves-clap-embed-1 pmoves-extract-worker-1; do
  printf "%-28s " "$c"; docker exec "$c" sh -c 'echo "${NATS_URL:-<empty>}"' | sed 's/\(:\)[^@]*@/\1***@/'
done
# clap: nats://***@localhost:4222     extract-worker: nats://***@nats:4222
```

Fix: do not inherit a shared var that has a host-side meaning. Give the container its own knob and
let empty disable the optional dependency (`config.py` documents "empty disables NATS"), so the
service can serve embeddings standalone:

```yaml
- NATS_URL=${CLAP_NATS_URL:-}
```

## Rebuild loop (the code is baked into the image)

Editing `services/<svc>/embedder.py` does nothing until the image is rebuilt; the container runs a
copy at `/app/embedder.py`. Verify the fix is actually in the running container before debugging it
again:

```bash
docker exec <c> grep -n "<your new symbol>" /app/embedder.py
```

Then `build` → `up -d --force-recreate --no-deps <svc>` (a plain `restart` keeps the old image).

## Final verification (what "done" looks like)

```bash
# text (TensorZero)
curl -s http://127.0.0.1:3030/openai/v1/embeddings -H 'Content-Type: application/json' \
  -d '{"model":"tensorzero::embedding_model_name::qwen3_embedding_4b_local","input":"probe"}'
# image (CLIP) / audio (CLAP) — generate the payloads first
ffmpeg -y -loglevel error -f lavfi -i color=c=blue:s=224x224 -frames:v 1 /tmp/p.png
ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=440:duration=3" -ar 48000 /tmp/p.wav
curl -s -F "file=@/tmp/p.png" http://127.0.0.1:8109/embed/image
curl -s -F "file=@/tmp/p.wav" http://127.0.0.1:8108/embed/audio
```

Expected: **2560 / 768 / 512**, all HTTP 200. `scripts/probe-embedding-modalities.sh` runs the
media half of this in one shot.

## Still owed after this repair

- `ca-certificates` in both Dockerfiles, so the images can reach HF themselves instead of relying
  on `HF_HUB_OFFLINE=1` + a host-side pre-pull.
- `pmoves_images_clip` (768) and `pmoves_audio_clap` (512) collections — working embedders with
  nowhere to write are still not a roster. See `references/embedding-modalities-and-roster.md`.
