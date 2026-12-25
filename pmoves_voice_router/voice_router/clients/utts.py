"""Ultimate TTS Studio client: live transport (Gradio 5.x) + request-builder.

Proven live contract (2026-10-30, 5090 tailnet :7862):
  POST /gradio_api/call/generate_unified_tts {data: [text, engine, fmt, ...]}
    -> {event_id}
  GET  /gradio_api/call/generate_unified_tts/{event_id}  (SSE)
    -> event: process_completed, output.data[...].url -> audio bytes
Engine param accepts: kokoro, chatterbox, fish, indextts2, f5, higgs,
kitten, voxcpm (UTTS Pro 5.35, 37 named endpoints).
"""

from __future__ import annotations

import json
import urllib.request

DEFAULT_PATH = "/v1/utter"
CALL_PATH = "/gradio_api/call/generate_unified_tts"


def build_utts_request(
    text: str,
    *,
    speaker: str = "default",
    base_url: str | None = None,
) -> dict:
    """Build a legacy-shape UTTS request (pure builder, kept for compat)."""
    if not text:
        raise ValueError("text is required")
    url = (base_url or "http://utts.invalid") + DEFAULT_PATH
    return {
        "method": "POST",
        "url": url,
        "headers": {"Content-Type": "application/json"},
        "payload": {"text": text, "speaker": speaker},
    }


def _find_url(x):
    if isinstance(x, dict):
        if x.get("url"):
            return x["url"]
        for v in x.values():
            r = _find_url(v)
            if r:
                return r
    elif isinstance(x, list):
        for i in x:
            r = _find_url(i)
            if r:
                return r
    return None


def speak(
    text: str,
    *,
    base_url: str,
    engine: str = "kokoro",
    voice: str = "alloy",
    audio_format: str = "wav",
    timeout: float = 300.0,
) -> bytes:
    """Render speech via the UTTS Gradio endpoint. Returns audio bytes."""
    if not text:
        raise ValueError("text is required")
    base = base_url.rstrip("/")
    # minimal data array; UTTS fills engine defaults for the long tail
    data = [text, engine, audio_format] + [None] * 100 + [voice, 1.0]
    req = urllib.request.Request(
        base + CALL_PATH,
        data=json.dumps({"data": data}).encode(),
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    resp = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    event = resp.get("event_id")
    if not event:
        raise RuntimeError("UTTS submit returned no event_id")

    stream = urllib.request.urlopen(base + CALL_PATH + "/" + event, timeout=timeout)
    audio_url = None
    for raw in stream:
        line = raw.decode().strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "null":
            continue
        try:
            j = json.loads(payload)
        except Exception:
            continue
        if not isinstance(j, dict):
            continue
        if j.get("msg") == "process_completed":
            audio_url = _find_url((j.get("output") or {}).get("data") or [])
            break
    if not audio_url:
        raise RuntimeError("UTTS stream completed without audio URL")
    full = audio_url if audio_url.startswith("http") else base + audio_url
    return urllib.request.urlopen(full, timeout=60).read()
