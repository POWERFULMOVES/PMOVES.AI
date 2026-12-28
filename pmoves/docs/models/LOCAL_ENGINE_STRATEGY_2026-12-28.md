# Local Engine Strategy — derived from the DARKXSIDE `ai` playlist (2026-12-28)

GRAPHITI_MARK: `PHI-4482-MODELS::LOCAL_ENGINE_STRATEGY`

## Provenance / method

- Source playlists from the operator doc: `ai` = `PLGupOT04oMfok7S8W8Js7lZZIlhM8ufc8`, missing-link = `PLWefgyfL95bs`.
- Method: `yt-dlp --flat-playlist --playlist-end N` for titles (an unbounded
  flat fetch hangs on this playlist — same finding as the `pmoves-yt` skill),
  then `yt-dlp --skip-download --write-auto-subs --sub-langs en` for transcripts.
- Transcripts actually retrieved (3 of 7 attempted):
  - `fcujVHb1hI0` — Strata vs Ollama, VRAM pack sizing
  - `L2ejF8OCFUo` — Inkling 2 Mini on 12GB VRAM: 5 engines + loop fix
  - `W8MYFyGxSas` — Inkling 2 Mini vs Qwen 3.8 27B
- NOT retrieved (timed out twice): `rbAuHPKZiuQ` (reasoning effort cost), `RP5wQAhnlME` (self-speculation), `w-jFgewumGU`, `Aa5nueWzUR4`.
  No claim below comes from those; they stay open.

Everything in the next two sections is a claim made by those videos.
Everything after is a PMOVES decision derived from them.

## Claims (as stated in the transcripts)

### Pack sizing by VRAM (Strata vs Ollama)

| VRAM | Pack | Note |
|---|---|---|
| 8 GB | NOT `balanced` | `balanced` is sized for cards ~3x larger; loading it on an 8 GB laptop ran at ~half the speed of the plain free engine |
| 12 GB | `compact` | the pack the developer lists for this size |
| 16 GB | `compact` | next pack up is already bigger than the card |
| 24 GB | `balanced` | listed for this size; RX 7900 XTX 24 GB measured ~135 tok/s on Windows with a stock driver |
| Mac (M1+, 16 GB unified) | `compact` | shared CPU/GPU pool, expect less than a discrete card |

Measured speeds quoted: Ollama 58 tok/s; 24 tok/s; 118 tok/s; a desktop RTX 3060
went 30 tok/s (Ollama) to ~135 tok/s.

### Engine ranking for looped MoE at 12 GB (Inkling 2 Mini, 32K ctx, reasoning none)

| Engine | tok/s |
|---|---|
| mainline llama.cpp | ~4 |
| Unsloth fork | ~10 |
| (unnamed mid engine) | ~26 |
| NInfer | ~30 (steady ~28 on longer prompts) |

Quality on the same runs: NInfer 99, Strata 97, Unsloth fork 96; mainline
llama.cpp 91; code scores all ~80. Fastest is ~7x slowest.

### Looped model facts (Inkling 2 Mini, Apache-2.0)

- Looped architecture: each token passes the same weights three times.
- ~3.4B active params per token; model card asks for 32 GB VRAM once the loop is accounted for, so at 4-bit nothing fits 12 GB — every engine must partially offload.
- Up to 1M token context.
- Beats Qwen 3.8 27B on 32 of 48 benchmarks; Qwen still wins some. Qwen 3.8 27B is dense (all params per token); one comparison model ~5.4B active per token.

### The loop rule (the single most actionable finding)

The reporter's loops (one sentence repeated 658 times, another 833 times) were
caused by GREEDY decoding: temperature 0 forces the most likely next token,
and once a sentence repeats the repetition becomes mathematically likely again.
Setting temperature to the model card's recommended `1` made every loop vanish
in their test. Their advice: if a looped model keeps looping, check temperature
first.

## Derived PMOVES decisions

1. **Keep greedy decoding off looped models.** Any harness mapping that pins
   `temperature: 0` for determinism must not be used with Inkling 2 Mini. Use
   the model card value (1.0) and get determinism from a seed instead.
2. **Engine choice is not cosmetic for looped models.** Do not serve a looped
   model on a mainline llama.cpp lane; the measured spread is ~7x.
3. **Size the pack to the card, not the name.** Add the tier table above to
   node bring-up so an 8 GB box never loads the `balanced` pack.
4. **VRAM accounting must include the loop.** 32 GB is the figure for full
   residency; 12 GB lanes are a partial-offload lane, so they must not be sold
   as the same class of service.

## Config surfaces touched

- `pmoves/config/gpu-models.yaml` — added the `inkling-2-mini` vLLM entry and an
  informational `inference_engines` block (the gpu-orchestrator loader reads
  only `models`, `thresholds` and `rtx5090`; unknown top-level keys are ignored).
- No model suit file was added: `test_kong_seeder_identity.py` pins every suit
  file to a committed routing snapshot, and those routes bill on real provider
  keys. A local-only model does not belong in a Kong route.
