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
    # Unified with services/common/nats_client.redact_url: userinfo is
    # stripped, not masked, so no "@" (and no username) survives.
    assert redacted == "nats://nats:4222"
    assert "@" not in redacted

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


class _FakeWger:
    """A wger list endpoint: DRF limit/offset pagination with `ordering`.

    Serves `rows` (already in primary-key order) the way the real API does --
    `count`, `results`, and a `next` URL carrying the query string -- and records
    every request. `fail_on` makes the Nth request (0-based) answer 502.
    """

    def __init__(self, rows_by_path, fail_on=None):
        self.rows_by_path = rows_by_path
        self.fail_on = fail_on
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        from urllib.parse import parse_qsl, urlencode, urlsplit

        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        query.update(params or {})
        self.calls.append({"url": url, "params": params, "headers": headers, "query": query})
        if self.fail_on is not None and len(self.calls) - 1 == self.fail_on:
            return _FakeResponse(502, {})
        path = parts.path.rstrip("/").rsplit("/", 1)[-1]
        rows = list(self.rows_by_path.get(path, []))
        if query.get("ordering") == "-id":
            rows.reverse()
        limit = int(query.get("limit", 20))
        offset = int(query.get("offset", 0))
        page = rows[offset:offset + limit]
        nxt = None
        if offset + limit < len(rows):
            nxt_query = dict(query, offset=str(offset + limit))
            nxt = f"{parts.scheme}://{parts.netloc}{parts.path}?{urlencode(nxt_query)}"
        return _FakeResponse(200, {"count": len(rows), "next": nxt, "results": page})


def _ids(kind, n):
    """n primary keys in database order: ints, or UUIDs (wger's UUIDv7 pks)."""
    import uuid

    if kind == "int":
        return list(range(1, n + 1))
    return [str(uuid.UUID(int=(0x0190 << 112) + i)) for i in range(n)]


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


def _poll_bridge(main_mod, monkeypatch, tmp_path):
    bridge = _bridge(main_mod, monkeypatch)
    bridge.watermark_file = str(tmp_path / "watermark.json")
    published = []

    async def _record(subject, payload):
        published.append((subject, payload))

    bridge._publish = _record
    return bridge, published


@pytest.mark.parametrize("kind", ["int", "uuid"])
def test_more_unseen_than_one_poll_reads_loses_nothing(main_mod, monkeypatch, tmp_path, kind):
    """Codex P2 on #3634: 1,100 unseen records against a 10 x 100 per-poll cap.

    Reading newest-first returned records 101..1100 and moved the watermark to
    1100, so records 1..100 were never published. The bridge must publish all
    1,100 across two polls, in order, each exactly once.
    """
    bridge, published = _poll_bridge(main_mod, monkeypatch, tmp_path)
    ids = _ids(kind, 1101)
    bridge.watermark["workout"] = ids[0]  # one already seen; 1,100 unseen
    server = _FakeWger({"workoutlog": [{"id": i, "date": "2026-12-21"} for i in ids]})

    asyncio.run(bridge._poll_and_publish(server))
    first_poll = len(published)
    asyncio.run(bridge._poll_and_publish(server))
    asyncio.run(bridge._poll_and_publish(server))  # nothing left: publishes nothing

    got = [payload["data"]["workout_id"] for _, payload in published]
    # the per-poll cap truncated the first poll (its first page starts one page
    # early, so slightly under 10 x 100 are new); the second poll finished
    assert 0 < first_poll < 1100
    assert got == ids[1:]
    assert bridge.watermark["workout"] == ids[-1]


def test_steady_state_costs_one_request(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch)
    ids = _ids("uuid", 50)
    server = _FakeWger({"workoutlog": [{"id": i} for i in ids]})
    got = asyncio.run(bridge._poll_endpoint(server, "workoutlog", after=ids[-1]))
    assert got == []
    assert len(server.calls) == 1
    assert server.calls[0]["query"]["ordering"] == "-id"
    assert server.calls[0]["url"].endswith("/api/v2/workoutlog/")
    assert server.calls[0]["headers"] == {"Authorization": "Token tok-123"}


def test_poll_returns_entries_above_watermark_oldest_first(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch)
    ids = _ids("uuid", 250)
    server = _FakeWger({"workoutlog": [{"id": i} for i in ids]})
    got = asyncio.run(bridge._poll_endpoint(server, "workoutlog", after=ids[199]))
    assert [r["id"] for r in got] == ids[200:]


def test_first_run_backfills_from_the_oldest(main_mod, monkeypatch):
    bridge = _bridge(main_mod, monkeypatch)
    ids = _ids("uuid", 30)
    server = _FakeWger({"workoutlog": [{"id": i} for i in ids]})
    got = asyncio.run(bridge._poll_endpoint(server, "workoutlog", after=None))
    assert [r["id"] for r in got] == ids


def test_legacy_int_watermark_does_not_hide_uuid_rows(main_mod, monkeypatch):
    """A watermark persisted by an earlier build is an int; current wger pks are
    UUIDs. Comparing the two used to raise TypeError inside the poll (swallowed),
    so nothing was ever published."""
    bridge = _bridge(main_mod, monkeypatch)
    ids = _ids("uuid", 5)
    server = _FakeWger({"workoutlog": [{"id": i} for i in ids]})
    got = asyncio.run(bridge._poll_endpoint(server, "workoutlog", after=1234))
    assert [r["id"] for r in got] == ids


@pytest.mark.parametrize("fail_on", [0, 1, 3, 6])
def test_any_failed_request_returns_nothing(main_mod, monkeypatch, fail_on):
    """A partial read must not reach the caller: it would advance the watermark
    past rows a failed request never delivered. Covers the newest probe, the
    binary search, and a page of the read."""
    bridge = _bridge(main_mod, monkeypatch)
    ids = _ids("uuid", 600)
    server = _FakeWger({"workoutlog": [{"id": i} for i in ids]}, fail_on=fail_on)
    assert asyncio.run(bridge._poll_endpoint(server, "workoutlog", after=ids[10])) == []


def test_failed_poll_keeps_the_watermark(main_mod, monkeypatch, tmp_path):
    bridge, published = _poll_bridge(main_mod, monkeypatch, tmp_path)
    ids = _ids("uuid", 20)
    bridge.watermark["workout"] = ids[4]
    server = _FakeWger({"workoutlog": [{"id": i} for i in ids]}, fail_on=0)
    asyncio.run(bridge._poll_and_publish(server))
    assert published == []
    assert bridge.watermark["workout"] == ids[4]
