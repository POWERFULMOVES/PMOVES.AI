"""Tests for wger-nats-bridge CHIT signing and event building."""
import pathlib
import importlib.util
import pytest

_HERE = pathlib.Path(__file__).resolve().parent
_SVC_DIR = _HERE / "../../../services/wger-nats-bridge"


@pytest.fixture(scope="module")
def main_mod():
    """Load the service main.py as a unique module, deferred to test time."""
    mod_path = _SVC_DIR / "main.py"
    spec = importlib.util.spec_from_file_location("wger_main", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_chit_sign_adds_sig_block(main_mod):
    payload = {"id": "test-1", "data": "value"}
    signed = main_mod._chit_sign(payload.copy(), "test_passphrase")
    assert "sig" in signed
    assert signed["sig"]["alg"] == "HMAC-SHA256"
    assert signed["sig"]["kid"] == "wger-nats-bridge"
    assert len(signed["sig"]["hmac"]) == 64

def test_chit_sign_deterministic(main_mod):
    payload = {"id": "test-1", "data": "value"}
    s1 = main_mod._chit_sign(payload.copy(), "pass")
    s2 = main_mod._chit_sign(payload.copy(), "pass")
    assert s1["sig"]["hmac"] == s2["sig"]["hmac"]

def test_chit_sign_different_passphrase_different_sig(main_mod):
    payload = {"id": "test-1"}
    s1 = main_mod._chit_sign(payload.copy(), "pass1")
    s2 = main_mod._chit_sign(payload.copy(), "pass2")
    assert s1["sig"]["hmac"] != s2["sig"]["hmac"]

def test_load_secret_from_env(main_mod, monkeypatch):
    monkeypatch.setenv("TEST_KEY", "env_value")
    assert main_mod._load_secret("TEST_KEY") == "env_value"

def test_load_secret_default(main_mod, monkeypatch):
    monkeypatch.delenv("TEST_KEY", raising=False)
    monkeypatch.delenv("TEST_KEY_FILE", raising=False)
    assert main_mod._load_secret("TEST_KEY", "default") == "default"

def test_redact_url_with_password(main_mod):
    url = "nats://nats:secret@nats:4222"
    redacted = main_mod._redact_url(url)
    assert "secret" not in redacted
    assert "***" in redacted

def test_redact_url_no_password(main_mod):
    url = "nats://nats:4222"
    assert main_mod._redact_url(url) == url


# --- wger API client contract -------------------------------------------------
#
# wger's REST API has no Basic-auth backend (REST_FRAMEWORK authenticates with
# Session, Token, JWT and OIDC only), and its list endpoints are paginated and
# ordered OLDEST first. The bridge used to send Basic credentials and read only
# the first default page, so every poll ran anonymous and could never see an
# entry newer than the 20 oldest rows.

import asyncio


class _FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self._payload = payload

    async def json(self):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeSession:
    """Serves queued (status, payload) pages and records every request."""

    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers})
        status, payload = self.pages.pop(0)
        return _FakeResponse(status, payload)


def _bridge(main_mod, monkeypatch, token="tok-123"):
    for key in ("WGER_API_TOKEN", "WGER_API_TOKEN_FILE"):
        monkeypatch.delenv(key, raising=False)
    if token is not None:
        monkeypatch.setenv("WGER_API_TOKEN", token)
    monkeypatch.setenv("WGER_WATERMARK_FILE", "/nonexistent/wger_watermark.json")
    return main_mod.WgerNatsBridge()


def test_api_headers_use_drf_token_scheme(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch, token="tok-123")
    assert bridge._api_headers() == {"Authorization": "Token tok-123"}


def test_api_headers_never_send_basic(main_mod, monkeypatch):
    monkeypatch.setenv("WGER_API_USER", "admin")
    monkeypatch.setenv("WGER_API_PASSWORD", "pw")
    bridge = _bridge(main_mod, monkeypatch, token=None)
    assert bridge._api_headers() == {}


def test_placeholder_token_is_not_sent(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch, token="GENERATE_FROM_WGER_UI")
    assert bridge._api_headers() == {}


def test_poll_asks_newest_first_and_stops_at_watermark(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch)
    session = _FakeSession([
        (200, {"results": [{"id": 9}, {"id": 8}, {"id": 5}], "next": "http://wger/p2"}),
    ])
    got = asyncio.run(bridge._poll_endpoint(session, "workoutlog", after_id=7))
    assert [r["id"] for r in got] == [9, 8]
    assert len(session.calls) == 1  # the page reached the watermark: no `next`
    assert session.calls[0]["url"].endswith("/api/v2/workoutlog/")
    assert session.calls[0]["params"]["ordering"] == "-id"
    assert session.calls[0]["headers"] == {"Authorization": "Token tok-123"}


def test_poll_follows_next_until_watermark(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch)
    session = _FakeSession([
        (200, {"results": [{"id": 30}, {"id": 29}], "next": "http://wger/api/v2/x/?offset=2"}),
        (200, {"results": [{"id": 28}, {"id": 3}], "next": "http://wger/api/v2/x/?offset=4"}),
    ])
    got = asyncio.run(bridge._poll_endpoint(session, "x", after_id=10))
    assert [r["id"] for r in got] == [30, 29, 28]
    assert session.calls[1]["url"] == "http://wger/api/v2/x/?offset=2"
    assert session.calls[1]["params"] is None


def test_poll_failure_midway_returns_nothing(main_mod, monkeypatch):
    """A partial read must not reach the caller: it would advance the watermark
    past the older rows the failed page never delivered."""
    bridge = _bridge(main_mod, monkeypatch)
    session = _FakeSession([
        (200, {"results": [{"id": 30}, {"id": 29}], "next": "http://wger/p2"}),
        (502, {}),
    ])
    assert asyncio.run(bridge._poll_endpoint(session, "x", after_id=0)) == []
