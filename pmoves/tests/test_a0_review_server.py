"""pmoves.review.v1 server: the contract .github/scripts/review_chain.py calls.

The tier's client is fixed (kilocode-review.yml tier 1), so these tests state
the server's obligations from the client's side:

  GET  /healthz            -> 200, contract pmoves.review.v1; "ready" ONLY when
                              a token and a model id are configured
  POST /v1/review          -> bearer auth; 200 {model, review}; never a 200 with
                              an empty review; 400 / 401 / 502 / 503 otherwise

The Agent Zero runtime is replaced by a stub connector on a loopback socket, so
the test runs with stdlib only and touches no model and no network.
"""
from __future__ import annotations

import importlib.util
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "services" / "a0_review" / "server.py"


def _load():
    spec = importlib.util.spec_from_file_location("a0_review_server", SOURCE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _Stub(BaseHTTPRequestHandler):
    calls: list[dict] = []
    reply = {"context_id": "c1", "status": "completed", "response": "## Review\nLGTM with one nit."}

    def log_message(self, *_a: object) -> None:
        pass

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        _Stub.calls.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        raw = json.dumps(_Stub.reply).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class _Runtime:
    """One server + one stub connector, on ephemeral loopback ports."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, token: str, model: str = "ollama/qwen3-coder-next") -> None:
        stub = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
        _Stub.calls = []
        self.connector = "http://127.0.0.1:%d/api/plugins/_a0_connector/v1/message_send" % stub.server_address[1]
        monkeypatch.setenv("REVIEW_TOKEN", token)
        monkeypatch.setenv("REVIEW_MODEL", model)
        monkeypatch.setenv("REVIEW_CONNECTOR_URL", self.connector)
        monkeypatch.setenv("REVIEW_CONNECTOR_KEY", "runtime-key")
        monkeypatch.setenv("REVIEW_TIMEOUT", "10")
        self.module = _load()
        self.httpd = self.module._Server(("127.0.0.1", 0), token)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        for srv in (stub, self.httpd):
            threading.Thread(target=srv.serve_forever, daemon=True).start()

    def stop(self) -> None:
        for srv in (self.httpd,):
            srv.shutdown()
            srv.server_close()

    def get(self, path: str) -> tuple[int, object]:
        try:
            with urllib.request.urlopen(self.url + path, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8") or "{}")

    def review(self, *, token: str | None = "secret-token", body: object = None, raw: bytes | None = None) -> tuple[int, object]:
        data = raw if raw is not None else json.dumps(body if body is not None else {
            "contract": "pmoves.review.v1", "repo": "o/r", "pr": 1,
            "head_sha": "abc123", "prompt": "Review this.", "diff": "+one line",
        }).encode("utf-8")
        req = urllib.request.Request(
            self.url + "/v1/review", data=data, method="POST",
            headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


@pytest.fixture
def runtime(monkeypatch: pytest.MonkeyPatch):
    r = _Runtime(monkeypatch, token="secret-token")
    yield r
    r.stop()


def test_health_is_ready_only_with_token_and_model(runtime: _Runtime) -> None:
    status, body = runtime.get("/healthz")
    assert status == 200
    assert body["contract"] == "pmoves.review.v1" and body["status"] == "ready"
    assert body["model"] == "ollama/qwen3-coder-next"


def test_health_is_not_ready_without_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    r = _Runtime(monkeypatch, token="")
    try:
        status, body = r.get("/healthz")
        assert status == 200 and body["status"] == "not-ready"
        assert body["contract"] == "pmoves.review.v1"  # the tier records `offline`, never a false ready
        assert r.review()[0] == 503
    finally:
        r.stop()


def test_review_passes_the_diff_to_the_runtime_in_its_message_field(runtime: _Runtime) -> None:
    status, body = runtime.review()
    assert status == 200, body
    assert body["model"] == "ollama/qwen3-coder-next"
    assert body["review"].startswith("## Review")
    call = _Stub.calls[-1]
    assert "+one line" in call["body"]["message"] and "Review this." in call["body"]["message"]
    assert call["body"]["context_id"] == "pmoves-review-abc123"
    assert call["auth"] == "Bearer runtime-key"


def test_wrong_token_is_401_and_never_reaches_the_runtime(runtime: _Runtime) -> None:
    assert runtime.review(token="wrong")[0] == 401
    assert _Stub.calls == []

@pytest.mark.parametrize("case", [
    ("not json", {"raw": b"{nope"}),
    ("wrong contract", {"body": {"contract": "other.v1", "prompt": "p", "diff": "+a"}}),
    ("empty diff", {"body": {"contract": "pmoves.review.v1", "prompt": "p", "diff": "  "}}),
])
def test_malformed_requests_are_400(runtime: _Runtime, case: tuple[str, dict]) -> None:
    label, kwargs = case
    assert runtime.review(**kwargs)[0] == 400, label
    assert _Stub.calls == []


def test_empty_runtime_answer_is_502_not_an_empty_200(runtime: _Runtime, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_Stub, "reply", {"context_id": "c1", "status": "completed", "response": "   "})
    status, body = runtime.review()
    assert status == 502 and "reviewer failed" in body["error"]


def test_dead_runtime_is_502(runtime: _Runtime, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REVIEW_CONNECTOR_URL", "http://127.0.0.1:9/api/plugins/_a0_connector/v1/message_send")
    status, _ = runtime.review()
    assert status == 502


def test_unknown_paths_are_404(runtime: _Runtime) -> None:
    assert runtime.get("/nope")[0] == 404
