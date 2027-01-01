# CLIP / CLAP on transformers 5.x — API drift that reads like infrastructure failure

Measured 2026-12-31 in the `clip-embed` and `clap-embed` images (transformers **5.27.1**). Every
symptom below presents as HTTP 500 from a service that is otherwise healthy, so it is easy to
misdiagnose as "weights missing" when the weights are fine.

## 1. `get_*_features()` returns a ModelOutput, not a tensor

```
AttributeError: 'BaseModelOutputWithPooling' object has no attribute 'detach'
```

`CLIPModel.get_image_features()` / `get_text_features()` return `BaseModelOutputWithPooling`.
`.detach()` on it fails. Take the tensor field:

```python
feats = self.model.get_image_features(**inputs)
if hasattr(feats, "pooler_output"):
    feats = feats.pooler_output
return feats.detach().cpu().float().numpy()
```

## 2. `pooler_output` is ALREADY the projected embedding — do not re-project

CLIP ViT-L/14 has hidden 1024 and `projection_dim` 768. `get_image_features()` returns
`pooler_output` of shape `(1, 768)` — the CLIP-space projection, not the pre-projection state.
Re-projecting raises:

```
RuntimeError: mm: mat1 and mat2 shapes cannot be multiplied (1x768 and 1024x768)
```

That mismatch is the **useful tell**: it means the tensor is already in the right space. It is
also a semantic warning — using `pooler_output` after re-projecting, or using hidden states
instead, would compare images and text in different spaces and produce meaningless similarity
with no error at all.

## 3. Calling the full model with one modality is unsafe

```python
out = self.model(**inputs)      # inputs contains only pixel_values
ValueError: You have to specify input_ids      # raised from inside get_text_features
```

`CLIPModel.forward()` in this version reaches the text tower even when only images were passed.
Never call `model(**inputs)` as a shortcut; call the modality-specific helper.

The same trap in reverse: passing only `pixel_values` and then reading `out.image_embeds` yields
`None`, and the next line dies with a completely unrelated error
(`AttributeError: 'NoneType' object has no attribute 'shape'` inside `modeling_clip.py:203`).

## 4. Processor kwarg rename: `audios` → `audio`

```
ValueError: You passed keyword argument `audios` which is deprecated. Please use `audio` instead.
```

It **raises** rather than warning. Version-tolerant call:

```python
try:
    inputs = self.processor(audio=payload, sampling_rate=self.sr, return_tensors="pt")
except (TypeError, ValueError):
    inputs = self.processor(audios=payload, sampling_rate=self.sr, return_tensors="pt")
```

Symptom shape: `/embed/audio` spends ~9 s loading the model and *then* 500s, because the failure
is in preprocessing, not in loading. A long-then-fail is evidence the model is fine.

## 5. Dimension sanity table

```
openai/clip-vit-large-patch14   image & text  768   (projection_dim 768, hidden 1024)
laion/larger_clap_general       audio & text  512
laion/larger_clap_music         audio & text  512
qwen3-embedding:4b (Ollama)     text         2560
qwen3-embedding:8b (Ollama)     text         4096
```

## Debugging method that worked

Do not guess at the service; reproduce inside it and print the type/shape:

```bash
docker exec -i <c> python3 - <<'PY'
import numpy as np, torch, transformers
from PIL import Image
from transformers import CLIPProcessor, CLIPModel
print("transformers:", transformers.__version__)
p = CLIPProcessor.from_pretrained("<model-id>"); m = CLIPModel.from_pretrained("<model-id>").eval()
img = Image.fromarray(np.zeros((224,224,3), dtype="uint8"), "RGB")
feat = p(images=[img], return_tensors="pt")
print("keys:", list(feat.keys()), "pixel_values:", tuple(feat["pixel_values"].shape))
with torch.no_grad():
    f = m.get_image_features(**feat)
print(type(f).__name__, tuple(f.pooler_output.shape))
PY
```

Three prints — `transformers.__version__`, the processor's keys, and the feature type/shape —
collapsed four rounds of guessing into one answer.
