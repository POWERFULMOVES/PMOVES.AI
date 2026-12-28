#!/usr/bin/env python3
"""pmoves.review.v1 server for the spark-local PR review tier.

WHY
---
``.github/scripts/review_chain.py`` (kilocode-review.yml, tier 1) calls a
Spark-hosted reviewer FIRST when it is configured and its health probe answers
ready. Its contract is fixed there and is repeated here only as the server's
obligations:

  GET  {base}/healthz -> 200 {"status": "ready", "contract": "pmoves.review.v1",
                                 "model": "<id>"}
  POST {base}/v1/review, Authorization: Bearer <token>, JSON body with
       head_sha, prompt, diff -> 200 {"model": "<id>", "review": "<markdown>"}

This module is that server. It holds no model of its own: it forwards the
review to the Agent Zero instance it runs inside, through the runtime's own
connector (``POST /api/plugins/_a0_connector/v1/message_send`` on the UI port),
so the reviewer is whatever model that instance's preset selects and its
answer carries the instance's A2A / MCP / CHIT wiring.

FAIL-CLOSED, BY DESIGN
  - No bearer token configured -> /healthz reports ``status: "not-ready"`` and
    every /v1/review answers 503. The tier then records ``offline`` and falls
    through to the next reviewer; it never gets a false "ready".
  - Wrong token -> 401. Non-JSON or oversized body -> 400.
  - The model answered but produced an empty review -> 502, never a 200 with
    an empty string (the chain would post nothing and call the tier done).

STDLIB ONLY: it runs inside the stock pmoves-agent-zero image with no pip
installs, as uid 65532, beside the supervisor the image's entrypoint starts.
"""
from __future__ import annotations

import hmac
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONTRACT = "pmoves.review.v1"
DEFAULTS = {
    "REVIEW_BIND": "0.0.0.0",
    "REVIEW_PORT": "8588",
    "REVIEW_TOKEN": "",
    "REVIEW_MODEL": "",
    "REVIEW_CONNECTOR_URL": "http://127.0.0.1:80/api/plugins/_a0_connector/v1/message_send",
    "REVIEW_CONNECTOR_KEY": "",
    "REVIEW_TIMEOUT": "420",
    "REVIEW_MAX_BODY": "4000000",
}


def env(name: str) -> str:
    return os.environ.get(name, DEFAULTS[name]).strip()


def _int(name: str) -> int:
    try:
        return int(env(name))
    except ValueError:
        return int(DEFAULTS[name])


def model_id() -> str:
    """The model this reviewer is, as the tier's log will name it."""
    return env("REVIEW_MODEL")


# ------------------------------------------------------------------ a0 call --


def ask_agent(prompt: str, diff: str, head_sha: str) -> str:
    """Send one review request to the Agent Zero runtime; return its text.

    Raises RuntimeError with a short reason when the runtime does not answer
    with text, so the caller can turn that into a 502.
    """
    url = env("REVIEW_CONNECTOR_URL")
    key = env("REVIEW_CONNECTOR_KEY")
    body = {
        # message_send's own input field (plugins/_a0_connector/api/v1/
        # message_send.py: `input.get("message")`; it rejects anything else
        # with 400 "message is required").
        "message": (
            "You are the spark-local PR reviewer for PMOVES.AI. Review the "
            "unified diff below and answer in Markdown.\n\n"
            + prompt
            + "\n\nRepository: "
            + os.environ.get("GITHUB_REPOSITORY", "")
            + "\nPR head: "
            + head_sha
            + "\n\n<diff>\n"
            + diff
            + "\n</diff>"
        ),
        "context_id": "pmoves-review-" + head_sha,
        "messages": [],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})},
        method="POST",
    )
    timeout = _int("REVIEW_TIMEOUT")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        data = {"text": raw}
    # The handler returns {context_id, status, response}: the review text is
    # in `response`.
    text = data.get("response") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("the runtime answered without review text")
    return text


# ----------------------------------------------------------------- handlers --

class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], token: str):
        super().__init__(addr, Handler)
        self.token = token


class Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = "pmoves-review/1"

    def log_message(self, fmt: str, *args: object) -> None:
        sys.stderr.write("review: %s %s\n" % (self.address_string(), fmt % args))

    def _send(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        if self.path.rstrip("/") != "/healthz":
            return self._send(404, {"error": "not found"})
        ready = bool(self.server.token) and bool(model_id())
        return self._send(
            200,
            {
                "status": "ready" if ready else "not-ready",
                "contract": CONTRACT,
                "model": model_id(),
                "reason": None if ready else "REVIEW_TOKEN or REVIEW_MODEL is unset",
            },
        )

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") != "/v1/review":
            return self._send(404, {"error": "not found"})
        if not self.server.token:
            return self._send(503, {"error": "reviewer not configured (no token)"})
        auth = self.headers.get("Authorization", "")
        if not hmac.compare_digest(auth, "Bearer " + self.server.token):
            return self._send(401, {"error": "bad token"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > _int("REVIEW_MAX_BODY"):
            return self._send(400, {"error": "body missing or too large"})
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._send(400, {"error": "body is not JSON"})
        if not isinstance(data, dict):
            return self._send(400, {"error": "body is not an object"})
        if data.get("contract") != CONTRACT:
            return self._send(400, {"error": "contract must be " + CONTRACT})
        prompt = data.get("prompt")
        diff = data.get("diff")
        if not isinstance(prompt, str) or not isinstance(diff, str) or not diff.strip():
            return self._send(400, {"error": "prompt and diff must be strings; diff must not be empty"})
        head = data.get("head_sha")
        head = head if isinstance(head, str) else ""
        try:
            review = ask_agent(prompt, diff, head)
        except Exception as exc:  # the runtime is down, slow, or answered empty
            return self._send(502, {"error": "reviewer failed: %s" % type(exc).__name__})
        return self._send(200, {"contract": CONTRACT, "model": model_id(), "review": review})


def main() -> int:
    token = env("REVIEW_TOKEN")
    if not token:
        # Refuse to look alive without a token: the tier would record
        # `offline` from the probe anyway, but a listener that cannot serve
        # should say so at startup, in the log, once.
        sys.stderr.write("review: REVIEW_TOKEN is unset; serving not-ready (503 on /v1/review)\n")
    addr = (env("REVIEW_BIND"), _int("REVIEW_PORT"))
    httpd = _Server(addr, token)
    sys.stderr.write("review: pmoves.review.v1 on %s:%d model=%s\n" % (addr[0], addr[1], model_id() or "-"))
    sys.stderr.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
