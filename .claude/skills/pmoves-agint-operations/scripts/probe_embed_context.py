#!/usr/bin/env python3
"""Probe an embedding endpoint for its real context behaviour.

Answers a question `HTTP 200` cannot: *was the whole input embedded, or only the head?*

Method — fixed head, growing tail, cosine between (head) and (head + tail):
  - similarity stays ~1.0 as the tail grows  -> the tail is being discarded (silent truncation)
  - similarity drops as the tail grows      -> the tail is represented
  - HTTP error                              -> the backend is strict; the body carries its n_ctx

Usage:
  python3 probe_embed_context.py
  python3 probe_embed_context.py --url http://127.0.0.1:11435/api/embed --model qwen3-embedding:4b
  python3 probe_embed_context.py --backend openai \
      --url http://127.0.0.1:3030/openai/v1/embeddings \
      --model 'tensorzero::embedding_model_name::qwen3_embedding_4b_local'
  python3 probe_embed_context.py --sizes 2000,8000,32000,128000

Exit codes: 0 = tail represented at every size tried; 1 = truncation detected; 2 = endpoint error.
No third-party deps.
"""
from __future__ import annotations

import argparse
import json
import math
import urllib.error
import urllib.request

HEAD = ("the keel lane moved to its own branch and attested the doctrine with a real signature "
        "after verifying that the live checkout lagged origin main by twenty one commits. ") * 6

# Words that do not appear in HEAD, so a represented tail must move the vector away from HEAD.
TAIL_WORDS = ("zephyr quokka marzipan tungsten lantern obelisk paprika glacier thimble vortex "
              "cobalt juniper marmot trellis quasar lichen periwinkle bassoon tundra waffle zenith")


def tail(n_chars: int) -> str:
    return (TAIL_WORDS + " ") * (n_chars // len(TAIL_WORDS) + 1)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def embed(url: str, model: str, text: str, backend: str, timeout: float) -> tuple[str, object]:
    """Returns ("ok", vector) or ("http", "<code> <body>") or ("err", "<exception>")."""
    payload = {"model": model, "input": text}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return "http", f"{exc.code} {exc.read().decode(errors='replace')[:300]}"
    except Exception as exc:  # noqa: BLE001 - probe reports, never raises
        return "err", f"{type(exc).__name__}: {exc}"

    if backend == "openai":
        vec = (body.get("data") or [{}])[0].get("embedding")
    else:
        vec = (body.get("embeddings") or [None])[0]
    if not vec:
        return "err", f"no vector in response: {json.dumps(body)[:200]}"
    return "ok", vec


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe embedding context behaviour for truncation.")
    ap.add_argument("--url", default="http://127.0.0.1:11434/api/embed")
    ap.add_argument("--model", default="qwen3-embedding:4b")
    ap.add_argument("--backend", choices=("ollama", "openai"), default="ollama")
    ap.add_argument("--sizes", default="2000,8000,32000,128000",
                    help="tail sizes in characters to append to the fixed head")
    ap.add_argument("--timeout", type=float, default=180.0)
    args = ap.parse_args()

    print(f"endpoint  {args.url}")
    print(f"model     {args.model}  ({args.backend} envelope)")
    print(f"head      {len(HEAD)} chars\n")

    status, base = embed(args.url, args.model, HEAD, args.backend, args.timeout)
    if status != "ok":
        print(f"  head embed failed -> {status}: {base}")
        print("\nRESULT: endpoint unusable (not a truncation verdict).")
        return 2
    base_vec = base
    print(f"  head vector: {len(base_vec)}-d\n")

    verdict = 0
    print(f"  {'tail chars':>10}  {'status':>8}  {'cos(head, head+tail)':>21}  reading")
    for size in [int(s) for s in args.sizes.split(",") if s.strip()]:
        text = HEAD + tail(size)
        status, vec = embed(args.url, args.model, text, args.backend, args.timeout)
        if status != "ok":
            print(f"  {size:>10}  {status:>8}  {'-':>21}  {vec}")
            verdict = max(verdict, 2)
            continue
        sim = cosine(base_vec, vec)
        if sim > 0.999:
            reading = "TRUNCATED - tail ignored"
            verdict = max(verdict, 1)
        elif sim > 0.995:
            reading = "marginal - tail barely represented"
            verdict = max(verdict, 1)
        else:
            reading = "tail represented"
        print(f"  {size:>10}  {'ok':>8}  {sim:>21.6f}  {reading}")

    print()
    if verdict == 0:
        print("RESULT: no truncation detected at sizes tried.")
    elif verdict == 1:
        print("RESULT: TRUNCATION. A 200 here means the stored vector represents only the head.")
        print("        Fix at the embedding layer (split -> embed -> pool -> normalise), not at")
        print("        the caller. See references/embedding-and-store-context-budgets.md.")
    else:
        print("RESULT: endpoint errored on some sizes - strict backend. Capture its n_ctx and")
        print("        chunk below it; the same content would be silently truncated elsewhere.")
    return verdict


if __name__ == "__main__":
    raise SystemExit(main())
