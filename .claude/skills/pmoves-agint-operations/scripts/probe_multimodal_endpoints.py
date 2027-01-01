#!/usr/bin/env python3
"""Probe multimodal embed endpoints with REAL payloads and assert the returned dimension.

Why: `/healthz` returning 200 proves the process is running, not that the model loads or that the
vector has the right shape. On 2026-12-31 two containers reported "Up 2 days (healthy)" while every
/embed/image and /embed/audio call returned HTTP 500. This script is the check the healthcheck
cannot do.

It builds its own fixtures with ffmpeg (a solid-colour PNG and a 3 s 48 kHz sine WAV), so it needs
no sample media checked into the repo.

Endpoints and shapes (not guessable, hence spelled out):
    POST :8109/embed/image   multipart file=@x.png   -> {"embedding": [768 floats]}
    POST :8109/embed/text    {"texts": ["…"]}        -> {"embeddings": [[768 floats]]}
    POST :8108/embed/audio   multipart file=@x.wav   -> {"embedding": [512 floats]}
    POST :8108/embed/text    {"texts": ["…"]}        -> {"embeddings": [[512 floats]]}
    POST :3030/openai/v1/embeddings {"model": "tensorzero::embedding_model_name::…", "input": "…"}

Exit codes:
    0 — every probe returned 200 and the expected dimension
    1 — a probe answered but produced a wrong status or dimension (service is up, capability is not)
    2 — nothing answered (nothing listening / wrong port / not on this network)
    3 — setup problem (ffmpeg missing, fixture generation failed)

Usage:
    python3 probe_multimodal_endpoints.py
    python3 probe_multimodal_endpoints.py --clip-url http://127.0.0.1:8109 --clap-url http://127.0.0.1:8108
    python3 probe_multimodal_endpoints.py --skip-text          # don't probe the text embedder
    python3 probe_multimodal_endpoints.py --clip-dim 512        # when the model was swapped

Run it from the host if the ports are published, or feed it into a container that can reach them:
    docker exec -i <container> python3 - < probe_multimodal_endpoints.py
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid


def log(msg):
    print(msg, flush=True)


def build_fixtures(workdir):
    """Return (png_path, wav_path). Raises RuntimeError if ffmpeg is unavailable."""
    png = os.path.join(workdir, "probe.png")
    wav = os.path.join(workdir, "probe.wav")
    cmds = [
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:s=224x224",
         "-frames:v", "1", png],
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
         "-ar", "48000", wav],
    ]
    for cmd in cmds:
        try:
            subprocess.run(cmd, check=True, capture_output=True)
        except FileNotFoundError as exc:
            raise RuntimeError("ffmpeg not found — needed to generate the probe fixtures") from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("ffmpeg failed: %s" % exc.stderr.decode("utf-8", "replace")[:200]) from exc
    for path in (png, wav):
        if not os.path.getsize(path):
            raise RuntimeError("fixture is empty: %s" % path)
    return png, wav


def post_json(url, payload, timeout=180.0):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8") or "{}")


def post_file(url, path, timeout=180.0, field="file"):
    boundary = "----probe" + uuid.uuid4().hex
    with open(path, "rb") as fh:
        blob = fh.read()
    name = os.path.basename(path)
    body = b"".join([
        ("--%s\r\n" % boundary).encode(),
        ('Content-Disposition: form-data; name="%s"; filename="%s"\r\n' % (field, name)).encode(),
        b"Content-Type: application/octet-stream\r\n\r\n",
        blob,
        ("\r\n--%s--\r\n" % boundary).encode(),
    ])
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8") or "{}")


def dense_from(body, single_key="embedding", many_key="embeddings"):
    vec = body.get(single_key)
    if isinstance(vec, list) and vec and isinstance(vec[0], (int, float)):
        return len(vec)
    rows = body.get(many_key)
    if isinstance(rows, list) and rows and isinstance(rows[0], list):
        return len(rows[0])
    return None


def probe(label, fn, expected):
    """fn() -> (status, dim). Returns ('ok'|'bad'|'down', detail)."""
    try:
        status, dim = fn()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:160]
        return "bad", "HTTP %s %s" % (exc.code, detail)
    except (urllib.error.URLError, OSError) as exc:
        return "down", "unreachable: %s" % getattr(exc, "reason", exc)
    except json.JSONDecodeError:
        return "bad", "HTTP %s but body was not JSON" % status
    if status != 200:
        return "bad", "HTTP %s" % status
    if dim is None:
        return "bad", "200 but no vector in the response"
    if expected and dim != expected:
        return "bad", "200 but dim=%s, expected %s" % (dim, expected)
    return "ok", "dim=%s" % dim


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clip-url", default=os.environ.get("CLIP_URL", "http://127.0.0.1:8109"))
    ap.add_argument("--clap-url", default=os.environ.get("CLAP_URL", "http://127.0.0.1:8108"))
    ap.add_argument("--text-url", default=os.environ.get("TEXT_EMBED_URL", "http://127.0.0.1:3030"))
    ap.add_argument("--text-model", default=os.environ.get(
        "TEXT_EMBED_MODEL", "tensorzero::embedding_model_name::qwen3_embedding_4b_local"))
    ap.add_argument("--clip-dim", type=int, default=768)
    ap.add_argument("--clap-dim", type=int, default=512)
    ap.add_argument("--text-dim", type=int, default=2560)
    ap.add_argument("--skip-text", action="store_true")
    ap.add_argument("--skip-media", action="store_true")
    args = ap.parse_args(argv)

    results = []
    with tempfile.TemporaryDirectory() as workdir:
        png = wav = None
        if not args.skip_media:
            try:
                png, wav = build_fixtures(workdir)
            except RuntimeError as exc:
                log("SETUP: %s" % exc)
                return 3

        if png:
            results.append(("CLIP  /embed/image",) + probe(
                "clip-image",
                lambda: (lambda s, b: (s, dense_from(b)))(*post_file(args.clip_url + "/embed/image", png)),
                args.clip_dim))
            results.append(("CLIP  /embed/text",) + probe(
                "clip-text",
                lambda: (lambda s, b: (s, dense_from(b)))(*post_json(args.clip_url + "/embed/text",
                                                                     {"texts": ["a blue square"]})),
                args.clip_dim))
        if wav:
            results.append(("CLAP  /embed/audio",) + probe(
                "clap-audio",
                lambda: (lambda s, b: (s, dense_from(b)))(*post_file(args.clap_url + "/embed/audio", wav)),
                args.clap_dim))
            results.append(("CLAP  /embed/text",) + probe(
                "clap-text",
                lambda: (lambda s, b: (s, dense_from(b)))(*post_json(args.clap_url + "/embed/text",
                                                                     {"texts": ["a steady tone"]})),
                args.clap_dim))
        if not args.skip_text:
            def _text():
                status, body = post_json(args.text_url + "/openai/v1/embeddings",
                                         {"model": args.text_model, "input": "keel probe"})
                rows = body.get("data") or []
                return status, (len(rows[0]["embedding"]) if rows and "embedding" in rows[0] else None)
            results.append(("text  /openai/v1/embeddings",) + probe("text", _text, args.text_dim))

    width = max(len(r[0]) for r in results) if results else 0
    for label, state, detail in results:
        log("  %-*s  %-4s  %s" % (width, label, state.upper(), detail))

    if any(r[1] == "down" for r in results) and all(r[1] != "ok" for r in results):
        log("RESULT: nothing answered — wrong port, service down, or not on this network")
        return 2
    if any(r[1] != "ok" for r in results):
        log("RESULT: at least one endpoint is up but not capable (see above)")
        return 1
    log("RESULT: all endpoints returned the expected dimension")
    return 0


if __name__ == "__main__":
    sys.exit(main())
