"""OmniVoice client: live transport + request-builder.

Proven contract (2026-10-30, host :8002 /synthesize):
  POST /synthesize {text, instruct, speed} -> audio/wav bytes
  instruct grammar: comma+space separated tokens from the server's fixed
  vocabulary (male/female, accents, pitch, age). Server 500s list the valid
  tokens — that error is the fastest API doc.
"""

from __future__ import annotations

import urllib.request

DEFAULT_PATH = "/synthesize"
DEFAULT_INSTRUCT = "male, american accent, moderate pitch"


def build_omnivoice_request(
    text: str,
    *,
    instruct: str = DEFAULT_INSTRUCT,
    speed: float = 1.0,
    base_url: str | None = None,
) -> dict:
    """Build an OmniVoice synth request matching the proven live contract."""
    if not text:
        raise ValueError("text is required")
    base = (base_url or "http://omnivoice.invalid").rstrip("/")
    return {
        "method": "POST",
        "url": base + DEFAULT_PATH,
        "headers": {"Content-Type": "application/json"},
        "payload": {"text": text, "instruct": instruct, "speed": speed},
    }


def speak(text: str, *, base_url: str, instruct: str = DEFAULT_INSTRUCT, speed: float = 1.0, timeout: float = 180.0) -> bytes:
    """Render speech via OmniVoice and return WAV bytes. Live transport."""
    req_dict = build_omnivoice_request(text, instruct=instruct, speed=speed, base_url=base_url)
    req = urllib.request.Request(
        req_dict["url"], data=json.dumps(req_dict["payload"]).encode(), method="POST"
    )
    req.add_header("Content-Type", "application/json")
    return urllib.request.urlopen(req, timeout=timeout).read()


import json  # noqa: E402  (kept at bottom to preserve builder-only imports above)
