"""Credential redaction in channel-monitor.

``GET /healthz`` is unauthenticated and returned ``CHANNEL_MONITOR_DATABASE_URL``
as configured -- Postgres superuser password included -- until a read-only
probe printed it into an agent transcript on 2026-12-20. These tests pin that
fix, the other places the same values reach a response body, a log line or a
stored error, and the helper they share.

Every credential is generated at run time and no credential is read from the
environment, so a failing test can never print a real secret. The absence
checks go through :func:`_assert_absent`, which reports only *where* a value
turned up instead of echoing it.

The request-level tests go through the real ASGI app when FastAPI is installed
(CI, or any venv holding the service requirements). Without it -- the shared
``pmoves/.venv-pmoves`` -- ``conftest.py`` stands in for FastAPI and
``_Service.get`` calls the route's handler directly, so the same handler code
is under test either way.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import logging
import secrets
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Dict, Iterator, List, Optional, Tuple
from unittest.mock import AsyncMock
from urllib.parse import quote
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[4]
for _path in (ROOT, ROOT / "pmoves" / "services" / "channel-monitor"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from channel_monitor.redaction import (  # noqa: E402
    PASSWORD_MASK,
    UNREDACTABLE,
    redact_credentials,
    redact_url_credentials,
    strip_oauth_refresh_token,
)

try:  # the real ASGI app when FastAPI (and httpx) are installed
    from fastapi.testclient import TestClient  # type: ignore[attr-defined]
except Exception:  # pragma: no cover - depends on the environment
    TestClient = None  # type: ignore[assignment]

LOGGER_NAME = "channel_monitor"

#: Every GET route ``main.py`` registers without ``require_secret``.
UNAUTHENTICATED_GETS = (
    "/healthz",
    "/api/monitor/stats",
    "/api/monitor/channels",
    "/api/monitor/status",
    "/api/monitor/user-sources",
    "/metrics",
)

REDACTED_DATABASE_URL = f"postgresql://postgres:{PASSWORD_MASK}@db.invalid:5432/postgres"
REDACTED_QUEUE_URL = f"http://yt:{PASSWORD_MASK}@queue.invalid:8077/yt/ingest"
REDACTED_NATS_URL = f"nats://nats:{PASSWORD_MASK}@nats.invalid:4222"


def _secret() -> str:
    """Return a fresh throwaway secret; nothing here is ever a real credential."""
    return secrets.token_urlsafe(24)


def _database_url(password: str) -> str:
    """Return a throwaway ``CHANNEL_MONITOR_DATABASE_URL`` carrying *password*.

    ``.invalid`` is reserved by RFC 2606 and never resolves, so nothing a test
    builds can point at a real host.
    """
    return f"postgresql://postgres:{password}@db.invalid:5432/postgres"


def _queue_url(password: str) -> str:
    """Return a throwaway ``CHANNEL_MONITOR_QUEUE_URL`` carrying *password*."""
    return f"http://yt:{password}@queue.invalid:8077/yt/ingest"


def _nats_url(password: str) -> str:
    """Return a throwaway ``NATS_URL`` carrying *password*."""
    return f"nats://nats:{password}@nats.invalid:4222"


def _assert_absent(secret: str, text: str, where: str) -> None:
    """Fail if *secret* appears in *text*; the message names only *where*."""
    if secret and secret in text:
        raise AssertionError(f"the {where} contains a configured credential")


def _httpx_status_error_text(url: str) -> str:
    """Return the message httpx 0.28 puts in ``HTTPStatusError`` for a 503 on *url*.

    httpx formats ``str(response.url)`` into the message, userinfo password
    included (verified against httpx 0.28.1), which is how a configured URL
    reaches ``str(exc)`` around an outbound call.
    """
    return (
        f"Server error '503 Service Unavailable' for url '{url}'\n"
        "For more information check: "
        "https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/503"
    )


class _Service:
    """The imported service, configured with throwaway credentials."""

    __slots__ = ("main", "monitor_module", "passwords", "_client")

    main: ModuleType
    monitor_module: ModuleType
    passwords: Dict[str, str]
    _client: Any

    def __repr__(self) -> str:
        """Never render the passwords, whatever pytest does with the fixture."""
        return "<channel-monitor test service>"

    def get(self, path: str) -> Tuple[int, str]:
        """GET *path* with no auth header and return ``(status, body text)``.

        With FastAPI the request goes through the real app. ``TestClient`` is
        not entered as a context manager, so the lifespan -- the database
        pool, the NATS publisher, the channel loops -- never starts. Without
        FastAPI the route's handler is called directly; ``Depends(get_monitor)``
        is the only dependency those routes declare, so it is the only one
        resolved here.
        """
        if TestClient is not None:
            response = self._client.get(path)
            return response.status_code, response.text
        handler = self._handler(path)
        kwargs: Dict[str, Any] = {}
        if "monitor" in inspect.signature(handler).parameters:
            kwargs["monitor"] = self.main.monitor
        try:
            result = asyncio.run(handler(**kwargs))
        except Exception as exc:  # the stand-in HTTPException, if one was raised
            status = getattr(exc, "status_code", None)
            if status is None:
                raise
            return status, json.dumps({"detail": getattr(exc, "detail", None)})
        body = getattr(result, "body", None)
        if isinstance(body, bytes):
            return 200, body.decode()
        if isinstance(body, str):
            return 200, body
        # FastAPI serializes through jsonable_encoder; ``default=str`` covers
        # the UUID and datetime values database rows carry.
        return 200, json.dumps(result, default=str)

    def _handler(self, path: str) -> Any:
        """Return the handler the stand-in app registered for ``GET path``."""
        for method, route, handler in self.main.app.routes:
            if method == "GET" and route == path:
                return handler
        raise LookupError(f"no GET route for {path}")


@pytest.fixture(scope="session")
def service(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Service]:
    """Import ``channel_monitor.main`` once, configured with throwaway credentials.

    The module reads its configuration at import time and refuses to import
    without ``CHANNEL_MONITOR_DATABASE_URL`` and ``NATS_URL``, so the
    environment is set here, before the import, and restored afterwards. The
    config path points into a temp directory so ``ensure_config`` writes
    nothing into the repository.
    """
    passwords = {name: _secret() for name in ("database", "queue", "nats")}
    config_path = tmp_path_factory.mktemp("channel-monitor") / "channel_monitor.json"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CHANNEL_MONITOR_CONFIG_PATH", str(config_path))
        patch.setenv("CHANNEL_MONITOR_DATABASE_URL", _database_url(passwords["database"]))
        patch.setenv("CHANNEL_MONITOR_QUEUE_URL", _queue_url(passwords["queue"]))
        patch.setenv("NATS_URL", _nats_url(passwords["nats"]))
        # A configured secret makes "unauthenticated" exact: the swept routes
        # must answer 200 without the X-Channel-Monitor-Token header.
        patch.setenv("CHANNEL_MONITOR_SECRET", _secret())
        patch.setenv("CHANNEL_MONITOR_CONTENT_RAW_PUBLISH", "false")
        for name in ("CHANNEL_MONITOR_GOOGLE_CLIENT_ID", "CHANNEL_MONITOR_GOOGLE_CLIENT_SECRET"):
            patch.delenv(name, raising=False)
        main = importlib.import_module("channel_monitor.main")
        monitor_module = importlib.import_module("channel_monitor.monitor")
        # Normally done by the lifespan, which these tests deliberately skip.
        main.app.state.monitor = main.monitor
        svc = _Service()
        svc.main = main
        svc.monitor_module = monitor_module
        svc.passwords = passwords
        svc._client = TestClient(main.app) if TestClient is not None else None
        yield svc


# --- fake database: the monitor's read queries answered with canned rows ----


class _FakeAcquire:
    """``pool.acquire()`` as an async context manager yielding one connection."""

    def __init__(self, connection: "_FakeConnection") -> None:
        """Hold the *connection* every acquire hands out."""
        self._connection = connection

    async def __aenter__(self) -> "_FakeConnection":
        """Return the canned connection."""
        return self._connection

    async def __aexit__(self, *_exc: Any) -> bool:
        """Do not suppress exceptions."""
        return False


class _FakePool:
    """``asyncpg.Pool`` stand-in: a healthy pool with no server behind it."""

    def __init__(self, connection: "_FakeConnection") -> None:
        """Hold the *connection* every acquire hands out."""
        self._connection = connection

    def acquire(self) -> _FakeAcquire:
        """Return a context manager over the canned connection."""
        return _FakeAcquire(self._connection)


class _FakeConnection:
    """Answers the monitor's read queries with canned, credential-free rows."""

    def __init__(self) -> None:
        """Seed one summary row, one recent video, one channel and one user source."""
        self.summary: Dict[str, Any] = {
            "total": 3, "queued": 1, "pending": 1, "processing": 0,
            "completed": 1, "failed": 0, "first_discovery": None, "last_discovery": None,
        }
        self.recent: List[Dict[str, Any]] = [{
            "channel_id": "UC1", "channel_name": "News", "video_title": "A video",
            "video_url": "https://www.youtube.com/watch?v=vid-1", "discovered_at": None,
            "processing_status": "queued", "channel_url": "https://www.youtube.com/@news",
            "channel_thumbnail": None,
        }]
        self.breakdown: List[Dict[str, Any]] = [{
            "channel_id": "UC1", "channel_name": "News", "namespace": "pmoves",
            "tags_collection": ["news"], "total": 3, "pending": 1, "queued": 1,
            "processing": 0, "completed": 1, "failed": 0, "last_discovered_at": None,
            "last_published_at": None, "channel_url": "https://www.youtube.com/@news",
            "channel_thumbnail": None, "channel_description": None, "last_status": None,
            "last_status_at": None, "subscriber_count_raw": None,
        }]
        self.sources: List[Dict[str, Any]] = [{
            "id": uuid4(), "user_id": uuid4(), "provider": "youtube", "source_type": "playlist",
            "source_identifier": "PL1", "source_url": "https://www.youtube.com/playlist?list=PL1",
            "namespace": "pmoves", "status": "active", "token_id": uuid4(),
        }]

    async def fetchrow(self, query: str, *_args: Any) -> Dict[str, Any]:
        """Answer the stats summary query."""
        assert "channel_monitoring" in query
        return self.summary

    async def fetch(self, query: str, *_args: Any) -> List[Dict[str, Any]]:
        """Answer the recent, per-channel and user-source list queries."""
        if "user_sources" in query:
            return self.sources
        assert "channel_monitoring" in query
        return self.breakdown if "GROUP BY" in query else self.recent

    async def fetchval(self, query: str, *_args: Any) -> int:
        """Answer ``SELECT 1`` so the pool counts as healthy."""
        assert query == "SELECT 1"
        return 1


def _use_healthy_fake_pool(service: _Service, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the monitor at a healthy fake pool."""
    monkeypatch.setattr(service.main.monitor, "_pool", _FakePool(_FakeConnection()))


def _dynamic_channel(token: str) -> Dict[str, Any]:
    """Return a user-source channel as ``_build_dynamic_channel`` shapes it.

    *token* sits where the yt-dlp call reads it from; the caller keeps the
    value so it can prove the listing hid exactly that.
    """
    return {
        "channel_id": "user:u1:PL1",
        "channel_name": "https://www.youtube.com/playlist?list=PL1",
        "platform": "youtube",
        "source_type": "playlist",
        "source_identifier": "PL1",
        "enabled": True,
        "namespace": "pmoves",
        "tags": [],
        "yt_options": {"write_info_json": True, "oauth_refresh_token": token},
        "user_source_id": "1",
        "user_id": "u1",
    }


def _failing_client(error: Exception) -> type:
    """Return an ``httpx.AsyncClient`` stand-in whose every POST raises *error*."""

    class _FailingAsyncClient:
        """Context-manager client; ``post`` raises *error*."""

        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            """Accept whatever the service passes (base_url, headers, timeout)."""

        async def __aenter__(self) -> "_FailingAsyncClient":
            """Return the client itself."""
            return self

        async def __aexit__(self, *_exc: Any) -> bool:
            """Do not suppress exceptions."""
            return False

        async def post(self, *_args: Any, **_kwargs: Any) -> Any:
            """Raise *error*, as httpx does after ``raise_for_status``."""
            raise error

    return _FailingAsyncClient


# =============================================================================
# the helper
# =============================================================================


def test_redact_url_replaces_only_the_password() -> None:
    """Scheme, user, host, port, path and query survive; the password does not."""
    url = f"postgresql://postgres:{_secret()}@db.invalid:5432/postgres?sslmode=require"
    expected = f"postgresql://postgres:{PASSWORD_MASK}@db.invalid:5432/postgres?sslmode=require"
    assert redact_url_credentials(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://db.invalid:5432/postgres",
        "http://pmoves-yt:8077/yt/ingest",
        "postgresql://[::1]:5432/postgres",
        "nats://nats:4222",
        "",
        "not a url",
        "postgres:5432",
        "channel_monitor",
        "a@b",
    ],
    ids=[
        "postgres-no-userinfo", "queue-no-userinfo", "ipv6-no-userinfo", "nats-no-userinfo",
        "empty", "prose", "host-port", "identifier", "at-without-colon",
    ],
)
def test_redact_url_leaves_a_url_without_userinfo_unchanged(url: str) -> None:
    """No userinfo (or not a URL at all): returned exactly as given."""
    assert redact_url_credentials(url) == url


@pytest.mark.parametrize(
    "url",
    ["postgresql://postgres@db.invalid:5432/postgres", "postgresql://@db.invalid/postgres"],
    ids=["user-no-password", "empty-userinfo"],
)
def test_redact_url_leaves_a_username_without_password_unchanged(url: str) -> None:
    """``user@host`` carries no password, so there is nothing to mask."""
    assert redact_url_credentials(url) == url
    with_random_user = f"http://{_secret()}@queue.invalid/yt/ingest"
    assert redact_url_credentials(with_random_user) == with_random_user


def test_redact_url_masks_a_percent_encoded_password_without_decoding_it() -> None:
    """A percent-encoded password is masked whole; nothing is decoded and re-escaped."""
    password = quote(f"p@ss:/w0rd?{_secret()}", safe="")
    assert "%" in password  # the fixture really is percent-encoded
    url = f"postgresql://postgres:{password}@db.invalid:5432/postgres"
    assert redact_url_credentials(url) == REDACTED_DATABASE_URL


def test_redact_url_masks_a_password_with_reserved_characters() -> None:
    """A raw ``@`` or ``:`` inside the password cannot end the userinfo early."""
    url = f"postgresql://postgres:p@ss:{_secret()}@db.invalid:5432/postgres"
    assert redact_url_credentials(url) == REDACTED_DATABASE_URL


@pytest.mark.parametrize(
    "build, expected",
    [
        (
            lambda secret: f"postgresql://user:{secret}@[::1]:5432/db",
            f"postgresql://user:{PASSWORD_MASK}@[::1]:5432/db",
        ),
        (
            lambda secret: f"postgresql://:{secret}@db.invalid/db",
            f"postgresql://:{PASSWORD_MASK}@db.invalid/db",
        ),
        ("postgresql://user:@db.invalid/db", f"postgresql://user:{PASSWORD_MASK}@db.invalid/db"),
        (lambda secret: f"nats:{secret}@nats:4222", f"nats:{PASSWORD_MASK}@nats:4222"),
        (
            lambda secret: f"//yt:{secret}@queue.invalid/yt/ingest",
            f"//yt:{PASSWORD_MASK}@queue.invalid/yt/ingest",
        ),
        (
            lambda secret: f"postgresql://p%40ostgres:{secret}@db.invalid/db",
            f"postgresql://p%40ostgres:{PASSWORD_MASK}@db.invalid/db",
        ),
    ],
    ids=[
        "ipv6-host", "empty-username", "empty-password", "scheme-less",
        "protocol-relative", "encoded-username",
    ],
)
def test_redact_url_keeps_everything_but_the_password(build: Any, expected: str) -> None:
    """Unusual but valid shapes keep their host, port, username and scheme prefix."""
    value = build(_secret()) if callable(build) else build
    assert redact_url_credentials(value) == expected


def test_redact_url_is_idempotent() -> None:
    """Redacting an already-redacted URL changes nothing further."""
    once = redact_url_credentials(_database_url(_secret()))
    assert redact_url_credentials(once) == once == REDACTED_DATABASE_URL


@pytest.mark.parametrize(
    "build",
    [
        lambda: f"postgresql://postgres:{_secret()}/x@db.invalid:5432/postgres",
        lambda: f"nats://a:{_secret()}@h1:4222,nats://b:{_secret()}@h2:4222",
        lambda: "http://host.invalid/users/@me",
        lambda: _database_url(_secret()) + "?owner=a@b.invalid",
    ],
    ids=["raw-slash-in-password", "server-list", "at-in-path", "at-in-query"],
)
def test_redact_url_fails_closed_when_the_userinfo_cannot_be_located(build: Any) -> None:
    """An ``@`` past the authority makes the split untrustworthy: the whole value goes."""
    assert redact_url_credentials(build()) == UNREDACTABLE


def test_redact_url_fails_closed_without_echoing_the_password() -> None:
    """The fail-closed result is the sentinel alone, never a fragment of the password."""
    secret = _secret()
    result = redact_url_credentials(f"postgresql://postgres:{secret}/x@db.invalid:5432/postgres")
    _assert_absent(secret, result, "fail-closed result")


def test_redact_credentials_masks_each_url_and_leaves_the_rest_of_the_text() -> None:
    """Free text: the URL is masked, the surrounding message is untouched."""
    secret = _secret()
    url = _queue_url(secret)
    text = _httpx_status_error_text(url)
    result = redact_credentials(text)
    assert result == text.replace(url, REDACTED_QUEUE_URL)
    _assert_absent(secret, result, "redacted message")


def test_redact_credentials_handles_trailing_punctuation_and_plain_text() -> None:
    """Punctuation after a URL is kept; text with no URL (even with ``@``) is untouched."""
    url = _nats_url(_secret())
    assert redact_credentials(f"({url}).") == f"({REDACTED_NATS_URL})."
    for text in ("", "no url here", "owner@example.invalid", "channel_monitor checks 3 channels"):
        assert redact_credentials(text) == text


def test_strip_oauth_refresh_token_removes_the_token_and_keeps_the_rest() -> None:
    """The token leaves the copy; every other option stays; the live entry is untouched."""
    token = _secret()
    live = {
        "channel_id": "user:u1:PL1",
        "tags": ["news"],
        "yt_options": {"write_info_json": True, "oauth_refresh_token": token},
    }
    shown = strip_oauth_refresh_token(live)
    assert shown == {
        "channel_id": "user:u1:PL1",
        "tags": ["news"],
        "yt_options": {"write_info_json": True},
    }
    _assert_absent(token, json.dumps(shown), "channel listing")
    assert live["yt_options"]["oauth_refresh_token"] == token


def test_strip_oauth_refresh_token_drops_the_legacy_location_and_copies_without_yt_options() -> None:
    """A top-level token is dropped too, and a channel without ``yt_options`` is still copied."""
    token = _secret()
    shown = strip_oauth_refresh_token({"channel_id": "c", "oauth_refresh_token": token})
    _assert_absent(token, json.dumps(shown), "channel listing")
    assert shown == {"channel_id": "c"}
    plain = {"channel_id": "c", "yt_options": None}
    shown = strip_oauth_refresh_token(plain)
    assert shown == plain
    assert shown is not plain


# =============================================================================
# the routes
# =============================================================================


def test_healthz_masks_the_configured_credentials(
    service: _Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The leak: ``database_url`` and ``queue_url`` come back with ``***``, nothing else moves."""
    _use_healthy_fake_pool(service, monkeypatch)
    status, text = service.get("/healthz")
    assert status == 200
    body = json.loads(text)
    assert set(body) == {"status", "queue_url", "database_url", "channels", "database_healthy"}
    assert body["status"] == "ok"
    assert body["database_healthy"] is True
    assert body["channels"] == service.main.monitor.channel_count()
    assert body["database_url"] == REDACTED_DATABASE_URL
    assert body["queue_url"] == REDACTED_QUEUE_URL
    for name, password in service.passwords.items():
        _assert_absent(password, text, f"/healthz body ({name} credential)")


def test_healthz_leaves_urls_without_userinfo_unchanged(
    service: _Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The default ``http://pmoves-yt:8077/yt/ingest`` style of URL is returned verbatim."""
    _use_healthy_fake_pool(service, monkeypatch)
    plain_database_url = "postgresql://db.invalid:5432/postgres"
    plain_queue_url = "http://queue.invalid:8077/yt/ingest"
    monkeypatch.setattr(service.main, "DATABASE_URL", plain_database_url)
    monkeypatch.setattr(service.main, "QUEUE_URL", plain_queue_url)
    status, text = service.get("/healthz")
    body = json.loads(text)
    assert status == 200
    assert body["database_url"] == plain_database_url
    assert body["queue_url"] == plain_queue_url


def test_healthz_stays_a_200_probe_when_the_database_is_down(
    service: _Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Dockerfile and compose HEALTHCHECKs only look at the status code."""
    # No pool: check_database_health then takes its real "unreachable" path.
    monkeypatch.setattr(service.main.monitor, "_pool", None)
    status, text = service.get("/healthz")
    body = json.loads(text)
    assert status == 200
    assert body["status"] == "error"
    assert body["database_healthy"] is False
    assert body["database_url"] == REDACTED_DATABASE_URL
    for name, password in service.passwords.items():
        _assert_absent(password, text, f"/healthz body, database down ({name} credential)")


@pytest.mark.parametrize("path", UNAUTHENTICATED_GETS)
def test_unauthenticated_get_routes_return_no_configured_credentials(
    service: _Service, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    """Every GET route without ``require_secret`` answers without a token and leaks nothing."""
    _use_healthy_fake_pool(service, monkeypatch)
    token = _secret()
    monkeypatch.setattr(
        service.main.monitor, "_dynamic_channels", [_dynamic_channel(token)]
    )
    status, text = service.get(path)
    assert status == 200, f"{path} answered {status}"
    for name, password in service.passwords.items():
        _assert_absent(password, text, f"{path} body ({name} credential)")
    _assert_absent(token, text, f"{path} body (OAuth refresh token)")


def test_channels_listing_omits_the_oauth_refresh_token(
    service: _Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The listing drops a user source's token; the live entry keeps it for yt-dlp."""
    token = _secret()
    dynamic = _dynamic_channel(token)
    dynamic["oauth_refresh_token"] = token  # the legacy location is hidden too
    monkeypatch.setattr(service.main.monitor, "_dynamic_channels", [dynamic])
    status, text = service.get("/api/monitor/channels")
    assert status == 200
    _assert_absent(token, text, "/api/monitor/channels body (OAuth refresh token)")
    listed = json.loads(text)
    assert [channel["channel_id"] for channel in listed] == [dynamic["channel_id"]]
    assert listed[0]["yt_options"] == {"write_info_json": True}
    assert "oauth_refresh_token" not in listed[0]
    live = service.main.monitor._active_channels()[0]
    assert service.main.monitor._extract_refresh_token(live) == token


# =============================================================================
# log lines and stored errors
# =============================================================================


@pytest.mark.asyncio
async def test_database_connect_failure_log_is_static_and_raises_the_redacted_url(
    service: _Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The CRITICAL log line is static; the ``RuntimeError`` text carries ``***``."""
    asyncpg = service.monitor_module.asyncpg

    async def refuse(*_args: Any, **_kwargs: Any) -> None:
        """Stand in for ``asyncpg.create_pool``: the database is unreachable."""
        raise asyncpg.PostgresConnectionError("connection refused")

    monkeypatch.setattr(asyncpg, "create_pool", refuse)
    monkeypatch.setattr(service.main.monitor, "_pool", None)
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        with pytest.raises(RuntimeError) as raised:
            await service.main.monitor.start()
    assert "Failed to connect to the channel-monitor database" in caplog.text
    assert str(raised.value).endswith(f"URL: {REDACTED_DATABASE_URL}")
    _assert_absent(service.passwords["database"], caplog.text, "database connect log")
    _assert_absent(service.passwords["database"], str(raised.value), "database connect error")


@pytest.mark.parametrize("connect_fails", [False, True], ids=["connected", "connection-failed"])
@pytest.mark.asyncio
async def test_nats_publisher_logs_are_static(
    service: _Service,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    connect_fails: bool,
) -> None:
    """The publisher's connect and failure log lines are static: no URL in either."""
    fake_nats = SimpleNamespace()
    if connect_fails:
        # nats-py-style failure text that happens to quote the server address
        fake_nats.connect = AsyncMock(
            side_effect=RuntimeError(f"connect failed for {service.main.NATS_URL}")
        )
    else:
        fake_nats.connect = AsyncMock(return_value=SimpleNamespace(is_closed=False, close=AsyncMock()))
    monkeypatch.setattr(service.main, "nats_pkg", fake_nats)
    monkeypatch.setattr(service.main, "NATS_AVAILABLE", True)
    monkeypatch.setattr(service.main, "CONTENT_RAW_PUBLISH_ENABLED", True)
    monkeypatch.setattr(service.main, "_nats_client", None)
    monkeypatch.setattr(service.main.monitor, "start", AsyncMock())
    monkeypatch.setattr(service.main.monitor, "shutdown", AsyncMock())
    # The lifespan only touches ``app.state``; no FastAPI object is needed.
    fake_app = SimpleNamespace(state=SimpleNamespace())
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        async with service.main.lifespan(fake_app):
            pass
    if connect_fails:
        assert "content.raw.v1 publisher connection failed (non-fatal)" in caplog.text
    else:
        assert "content.raw.v1 publisher connected" in caplog.text
    _assert_absent(service.passwords["nats"], caplog.text, "NATS publisher log")


@pytest.mark.asyncio
async def test_queue_failure_text_is_redacted_before_it_is_logged_or_stored(
    service: _Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The stored ``queue_url``, the stored error and the error log all carry ``***``."""
    monitor = service.main.monitor
    error = RuntimeError(_httpx_status_error_text(monitor.queue_url))
    monkeypatch.setattr(service.monitor_module.httpx, "AsyncClient", _failing_client(error))
    statuses: List[Tuple[str, Optional[str], Optional[Dict[str, Any]]]] = []

    async def record_status(
        video_id: str,
        status: str,
        *,
        error: Optional[str] = None,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Capture what the monitor would write to ``pmoves.channel_monitoring``."""
        statuses.append((video_id, status, error, extra_metadata))
        return True

    monkeypatch.setattr(monitor, "_update_status", record_status)
    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        await monitor._queue_videos(
            {"channel_id": "UC1", "namespace": "pmoves", "tags": ["news"]},
            [{"video_id": "vid-1", "url": "https://www.youtube.com/watch?v=vid-1", "title": "A"}],
        )
    assert statuses[0][1] == "processing"
    assert statuses[0][3] == {"queue_url": REDACTED_QUEUE_URL}
    assert statuses[1][1] == "failed"
    assert statuses[1][2] == _httpx_status_error_text(REDACTED_QUEUE_URL)
    _assert_absent(service.passwords["queue"], caplog.text, "queue failure log")
    _assert_absent(
        service.passwords["queue"], json.dumps(statuses, default=str), "stored queue error"
    )


@pytest.mark.asyncio
async def test_notebook_publish_failure_is_redacted_before_it_is_stored_or_logged(
    service: _Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The notebook ``error`` (stored on the action row, repeated in Discord) carries ``***``."""
    password = _secret()
    notebook_url = f"http://notebook:{password}@notebook.invalid:5055"
    monkeypatch.setenv("OPEN_NOTEBOOK_API_URL", notebook_url)
    monkeypatch.setenv("OPEN_NOTEBOOK_API_TOKEN", _secret())
    monkeypatch.setenv("OPEN_NOTEBOOK_NOTEBOOK_ID", str(uuid4()))
    error = RuntimeError(_httpx_status_error_text(f"{notebook_url}/api/sources/json"))
    monkeypatch.setattr(service.monitor_module.httpx, "AsyncClient", _failing_client(error))
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        result = await service.main.monitor._publish_youtube_control_notebook_artifact(
            action_id="act-1",
            action="comment_create",
            details={"text": "hello", "video_id": "vid-1", "request_summary": "Say hello"},
            request_source="test",
        )
    assert "error" in result
    assert f"notebook:{PASSWORD_MASK}@notebook.invalid" in result["error"]
    _assert_absent(password, json.dumps(result, default=str), "stored notebook publish error")
    _assert_absent(password, caplog.text, "notebook publish failure log")


@pytest.mark.asyncio
async def test_messaging_failure_log_is_static(
    service: _Service, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The messaging-gateway failure warning is static: the password never reaches it."""
    password = _secret()
    messaging_url = f"https://gateway:{password}@gateway.invalid/notify"
    monkeypatch.setenv("CHANNEL_MONITOR_MESSAGING_URL", messaging_url)
    error = RuntimeError(_httpx_status_error_text(messaging_url))
    monkeypatch.setattr(service.monitor_module.httpx, "AsyncClient", _failing_client(error))
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        delivered = await service.main.monitor._notify_youtube_control_request(
            action_id="act-1",
            action="comment_create",
            details={"text": "hello", "video_id": "vid-1", "request_summary": "Say hello"},
            request_source="test",
            platforms=["discord"],
        )
    assert delivered is False
    assert "Failed to notify messaging gateway for YouTube control request" in caplog.text
    _assert_absent(password, caplog.text, "messaging failure log")
