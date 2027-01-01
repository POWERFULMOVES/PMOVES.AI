#!/usr/bin/env bash
# Probe the PMOVES embedding modalities with REAL payloads.
#
# Why this exists: on 2026-12-31 both pmoves-clip-embed-1 and pmoves-clap-embed-1 reported
# "Up 2 days (healthy)" and /healthz 200 while EVERY /embed/image and /embed/audio call
# returned 500 ("OSError: Can't load the model ... pytorch_model.bin") because the weights
# were never pulled and no persistent cache was mounted. Health checks that never touch the
# model cannot see that. Generate media, post it, read the dimension.
#
# Usage:
#   ./probe-embedding-modalities.sh                 # defaults: clip :8109, clap :8108
#   CLIP_PORT=8109 CLAP_PORT=8108 TZ_PORT=3030 ./probe-embedding-modalities.sh
#   ./probe-embedding-modalities.sh --text-only     # skip the ffmpeg media probes
#
# Exit codes: 0 all probed modalities answered with a vector
#             1 at least one modality failed (the failing one is named)
#             2 ffmpeg missing and media probes requested
set -uo pipefail

CLIP_PORT="${CLIP_PORT:-8109}"
CLAP_PORT="${CLAP_PORT:-8108}"
TZ_URL="${TZ_URL:-http://127.0.0.1:${TZ_PORT:-3030}}"
EMBED_MODEL="${EMBED_MODEL:-tensorzero::embedding_model_name::qwen3_embedding_4b_local}"
TEXT_ONLY=0
[ "${1:-}" = "--text-only" ] && TEXT_ONLY=1

fail=0
png=/tmp/pmoves-probe-$$.png
wav=/tmp/pmoves-probe-$$.wav
trap 'rm -f "$png" "$wav"' EXIT

dim_of() {
  # $1 = json file, $2 = key name (embedding|embeddings)
  python3 - "$1" "$2" <<'PY'
import json,sys
try:
    d=json.load(open(sys.argv[1]))
except Exception as e:
    print(f"<unparseable: {e}>"); raise SystemExit(0)
v=d.get(sys.argv[2]) or d.get("embedding") or d.get("embeddings") or d.get("data")
if isinstance(v,list) and v and isinstance(v[0],list): v=v[0]
if isinstance(v,list) and v and isinstance(v[0],dict): v=v[0].get("embedding")
print(len(v) if isinstance(v,list) else v)
PY
}

probe() { # $1 label, $2 url, $3 out-file, rest = curl args
  local label="$1" url="$2" out="$3"; shift 3
  local code
  code=$(curl -s -m 240 -o "$out" -w "%{http_code}" "$@" "$url")
  local d; d=$(dim_of "$out" embedding)
  if [ "$code" = "200" ]; then
    printf '  %-22s HTTP %s  dim=%s\n' "$label" "$code" "$d"
  else
    printf '  %-22s HTTP %s  FAILED  %s\n' "$label" "$code" "$(head -c 120 "$out" | tr -d '\n')"
    fail=1
  fi
}

echo "== health (informational only — a 200 here proves nothing) =="
for p in "$CLIP_PORT" "$CLAP_PORT"; do
  printf '  :%s/healthz -> %s\n' "$p" "$(curl -s -m 4 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$p/healthz")"
done

echo
echo "== text embedding via TensorZero =="
printf '{"input":"the keel lane moved to its own branch","model":"%s"}' "$EMBED_MODEL" > /tmp/pmoves-probe-text-$$.json
probe "text (tensorzero)" "${TZ_URL}/openai/v1/embeddings" /tmp/pmoves-probe-tz-out-$$.json \
  -H 'Content-Type: application/json' --data-binary @/tmp/pmoves-probe-text-$$.json
rm -f /tmp/pmoves-probe-text-$$.json

if [ "$TEXT_ONLY" = "1" ]; then
  echo "  (media probes skipped)"
  exit $fail
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo
  echo "  ffmpeg missing — cannot generate probe media (this is a setup gap, not a service verdict)" >&2
  exit 2
fi

echo
echo "== media fixtures =="
ffmpeg -y -loglevel error -f lavfi -i color=c=blue:s=224x224 -frames:v 1 "$png" \
  && echo "  png: $(stat -c%s "$png") B"
ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=440:duration=3" -ar 48000 "$wav" \
  && echo "  wav: $(stat -c%s "$wav") B"

echo
echo "== CLIP (:${CLIP_PORT}) =="
printf '{"texts":["a blue square","the keel lane"]}' > /tmp/pmoves-probe-cliptext-$$.json
probe "clip /embed/text" "http://127.0.0.1:${CLIP_PORT}/embed/text" /tmp/pmoves-probe-o-$$.json \
  -H 'Content-Type: application/json' --data-binary @/tmp/pmoves-probe-cliptext-$$.json
rm -f /tmp/pmoves-probe-cliptext-$$.json
probe "clip /embed/image" "http://127.0.0.1:${CLIP_PORT}/embed/image" /tmp/pmoves-probe-o-$$.json \
  -F "file=@${png}"

echo
echo "== CLAP (:${CLAP_PORT}) =="
probe "clap /embed/audio" "http://127.0.0.1:${CLAP_PORT}/embed/audio" /tmp/pmoves-probe-o-$$.json \
  -F "file=@${wav}"

echo
echo "== expected dimensions (from the estate's own docs) =="
echo "  text qwen3_embedding_4b_local -> 2560   (8b -> 4096)"
echo "  clip vit-large-patch14        -> 768"
echo "  clap                          -> 512"
echo "  A 500 with 'pytorch_model.bin' means the weights are absent; if the service also has no"
echo "  persistent HF cache mount, a download will die at the next recreate."

rm -f /tmp/pmoves-probe-o-$$.json
[ "$fail" = "0" ] && echo && echo "all probed modalities answered with a vector"
exit $fail
