#!/usr/bin/env python3
"""Probe an embedding endpoint for its real input ceiling.

WHY: a 200 response does not mean the vector describes the whole input. Measured
2026-12-31 on PMOVES-SPARK: Ollama's llama.cpp child runs `-c 8192 --embedding`, and a
780k-char (≈195k token) request returned HTTP 200 with a normal-looking 2560-d vector
built from only the first 8192 tokens. The same input against a stricter backend
returned 400 {"type":"exceed_context_size_error", ... "n_ctx":8192}. Two symptoms, one
defect, and the quiet one silently corrupts memory.

USAGE
  python scripts/probe-embed-context-limit.py --url http://127.0.0.1:11434/api/embed \
      --model qwen3-embedding:4b --style ollama
  python scripts/probe-embed-context-limit.py --url http://127.0.0.1:3030/openai/v1/embeddings \
      --model 'tensorzero::embedding_model_name::qwen3_embedding_4b_local' --style openai

READING THE OUTPUT
  any 400 mentioning exceed_context_size -> that backend is strict; the reported n_ctx is
      the true window, and it is the number your chunk budget must fit inside.
  every row 200 -> the backend truncates silently. Do NOT conclude there is no limit:
      confirm with `ps aux | grep llama-server` (look for `-c <ctx> --embedding`) and treat
      that -c value as the ceiling. Chunk client-side regardless.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request

FILLER = "the keel lane moved to its own branch and attested the doctrine. "


def build(n_chars: int) -> str:
    reps = max(1, n_chars // len(FILLER))
    return (FILLER * reps)[:n_chars]


def post(url: str, payload: dict, timeout: int) -> tuple[int, object]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, body
    except Exception as e:  # connection refused, DNS, timeout
        return 0, f"{type(e).__name__}: {e}"


def dims(style: str, data: object) -> str:
    try:
        if style == "ollama":
            return str(len(data["embeddings"][0]))  # type: ignore[index]
        return str(len(data["data"][0]["embedding"]))  # type: ignore[index]
    except Exception:
        return "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--style", choices=("ollama", "openai"), default="ollama")
    ap.add_argument("--sizes", default="200,8000,20000,78000,260000,780000")
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args()

    print(f"endpoint {a.url}\nmodel    {a.model}\nstyle    {a.style}\n")
    print(f"{'chars':>9} {'~tokens':>8} {'status':>7} {'dims':>6}  note")
    ceiling = None
    for size in [int(s) for s in a.sizes.split(",") if s.strip()]:
        text = build(size)
        payload = {"input": text, "model": a.model}
        status, data = post(a.url, payload, a.timeout)
        approx = size // 4
        note = ""
        if status == 200:
            note = "accepted (may be truncated — see header)"
        elif status == 400:
            flat = json.dumps(data) if isinstance(data, (dict, list)) else str(data)
            m = re.search(r'"n_ctx"\s*:\s*(\d+)', flat) or re.search(r"context size \((\d+)", flat)
            if m:
                ceiling = int(m.group(1))
            note = f"REJECTED — strict backend; n_ctx={ceiling}" if ceiling else "REJECTED — strict backend"
        else:
            note = (json.dumps(data)[:110] if isinstance(data, (dict, list)) else str(data)[:110])
        d = dims(a.style, data) if status == 200 else "-"
        print(f"{size:>9} {approx:>8} {status:>7} {d:>6}  {note}")

    print()
    if ceiling:
        print(f"CEILING (from the error itself): {ceiling} tokens.")
        print("Set the chunk budget to fit inside it, with margin for the tokenizer's variance.")
    else:
        print("No rejection observed. Treat as SILENT TRUNCATION, not as 'no limit':")
        print("  ps aux | grep llama-server      # look for: -c <ctx> --embedding")
        print("That -c value is the real window. Chunk client-side to fit it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
