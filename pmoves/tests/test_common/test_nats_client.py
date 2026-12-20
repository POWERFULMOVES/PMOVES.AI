import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

repo_root = Path(__file__).resolve().parents[3]
if str(repo_root) not in sys.path:
    sys.path.append(str(repo_root))

from pmoves.services.common.nats_client import (
    DEFAULT_NATS_URL,
    NatsConnectionConfig,
    create_nats_connection,
    publish_cgp,
)


def test_default_nats_url_from_env(monkeypatch):
    """DEFAULT_NATS_URL reads from NATS_URL env var."""
    monkeypatch.setenv("NATS_URL", "nats://custom:4222")
    # Re-import to pick up env change
    import importlib
    from pmoves.services.common import nats_client as nc_mod
    importlib.reload(nc_mod)
    assert nc_mod.DEFAULT_NATS_URL == "nats://custom:4222"
    # Restore
    monkeypatch.delenv("NATS_URL")
    importlib.reload(nc_mod)


def test_nats_connection_config_defaults():
    """NatsConnectionConfig has sensible defaults."""
    config = NatsConnectionConfig()
    assert config.max_reconnect_attempts == 60
    assert config.reconnect_time_wait == 2.0
    assert config.connect_timeout == 10.0
    assert config.ping_interval == 120.0
    assert config.max_outstanding_pings == 2
    assert config.name is None
    assert config.error_cb is None


def test_nats_connection_config_env_overrides(monkeypatch):
    """NATS timeout/retry behavior can be shortened in best-effort CI paths."""
    monkeypatch.setenv("NATS_MAX_RECONNECT_ATTEMPTS", "1")
    monkeypatch.setenv("NATS_RECONNECT_TIME_WAIT", "0.25")
    monkeypatch.setenv("NATS_CONNECT_TIMEOUT", "2")

    config = NatsConnectionConfig()

    assert config.max_reconnect_attempts == 1
    assert config.reconnect_time_wait == 0.25
    assert config.connect_timeout == 2.0


def test_nats_connection_config_invalid_env_falls_back(monkeypatch):
    """Bad env values should not break service startup."""
    monkeypatch.setenv("NATS_MAX_RECONNECT_ATTEMPTS", "many")
    monkeypatch.setenv("NATS_RECONNECT_TIME_WAIT", "slow")
    monkeypatch.setenv("NATS_CONNECT_TIMEOUT", "eventually")

    config = NatsConnectionConfig()

    assert config.max_reconnect_attempts == 60
    assert config.reconnect_time_wait == 2.0
    assert config.connect_timeout == 10.0


def test_nats_connection_config_custom():
    """NatsConnectionConfig accepts custom values."""
    cb = MagicMock()
    config = NatsConnectionConfig(
        url="nats://host:1234",
        name="test-svc",
        max_reconnect_attempts=5,
        connect_timeout=3.0,
        error_cb=cb,
    )
    assert config.url == "nats://host:1234"
    assert config.name == "test-svc"
    assert config.max_reconnect_attempts == 5
    assert config.connect_timeout == 3.0
    assert config.error_cb is cb
    kwargs = config.to_connect_kwargs()
    assert kwargs["name"] == "test-svc"
    assert kwargs["error_cb"] is cb


_REDACT_CASES = [
    # (input, exact expected output)
    # Empty / None pass through untouched.
    ("", ""),
    (None, None),
    # Credential-free values are unchanged.
    ("nats://nats.example:4222", "nats://nats.example:4222"),
    ("nats:4222", "nats:4222"),
    ("localhost", "localhost"),
    # Well-formed userinfo is stripped, scheme/port/path kept.
    ("nats://pmoves:secret@nats.example:4222", "nats://nats.example:4222"),
    ("nats://u:p@host:4222", "nats://host:4222"),
    ("nats://tok@host", "nats://host"),
    ("tls://u:p@h:4443", "tls://h:4443"),
    ("ws://u:p@h:80/path", "ws://h:80/path"),
    ("wss://u:p@h", "wss://h"),
    ("nats://u:p%40x@host:4222", "nats://host:4222"),
    ("nats://u:p@x@host:4222", "nats://host:4222"),
    ("nats://u:p@[::1]:4222", "nats://[::1]:4222"),
    ("NATS://U:P@Host:4222", "nats://host:4222"),
    # Scheme-less: nats-py prepends nats:// and connects with these creds.
    ("svc-user:s3cr3t@nats:4222", "nats:4222"),
    ("tok@nats:4222", "nats:4222"),
    ("u:p@[::1]:4222", "[::1]:4222"),
    # Malformed shapes where userinfo would survive -> fail closed.
    ("nats://u:pa/ss@host:4222", "<redacted>"),
    ("nats://u:pa#ss@host:4222", "<redacted>"),
    ("nats://u:pa?ss@host:4222", "<redacted>"),
    ("nats://a:4222,nats://u:p@b:4222", "<redacted>"),
    ("nats://u:p@host:notaport", "<redacted>"),
    ("svc-user:s3cr3t@nats:notaport", "<redacted>"),
]

# Fragments that must never appear in the redacted output.
_SECRET_FRAGMENTS = ("secret", "s3cr3t", "svc-user", "pa/ss", "pa#ss", "pa?ss", "p%40x", "tok@", "u:p", "U:P")


@pytest.mark.parametrize("raw,expected", _REDACT_CASES, ids=lambda v: repr(v))
def test_redact_url_shapes(raw, expected):
    """NATS credentials are not emitted in connection logs or endpoint bodies."""
    from pmoves.services.common import nats_client as nc_mod

    out = nc_mod.redact_url(raw)
    assert out == expected
    if raw and "@" in raw:
        assert "@" not in out
        for fragment in _SECRET_FRAGMENTS:
            if fragment in raw:
                assert fragment not in out, (raw, out, fragment)


def test_redact_url_public_name_and_private_alias_are_one_function():
    """redact_url is the public name; _redact_url stays as an alias for older imports."""
    from pmoves.services.common import nats_client as nc_mod

    assert nc_mod._redact_url is nc_mod.redact_url
    assert "redact_url" in nc_mod.__all__
    assert nc_mod.redact_url("nats://u:p@nats.example:4222") == "nats://nats.example:4222"


@pytest.mark.asyncio
async def test_create_nats_connection_success():
    """create_nats_connection returns a connected client."""
    mock_nc = MagicMock()
    mock_nats_module = MagicMock()
    mock_nats_module.connect = AsyncMock(return_value=mock_nc)
    with patch.dict("sys.modules", {"nats": mock_nats_module}):
        result = await create_nats_connection()
        assert result is mock_nc
        mock_nats_module.connect.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_nats_connection_retry_on_failure():
    """create_nats_connection raises ConnectionError on failure."""
    mock_nats_module = MagicMock()
    mock_nats_module.connect = AsyncMock(side_effect=Exception("connection refused"))
    with patch.dict("sys.modules", {"nats": mock_nats_module}):
        with pytest.raises(ConnectionError, match="NATS connection failed"):
            await create_nats_connection()


@pytest.mark.asyncio
async def test_publish_cgp_uses_explicit_nats_url():
    """publish_cgp honors its nats_url override instead of falling back to env."""
    mock_nc = AsyncMock()
    packet = {"spec": "chit.cgp.v0.2", "summary": "test"}

    with patch(
        "pmoves.services.common.nats_client.nats_connection"
    ) as mock_conn_ctx, patch(
        "pmoves.services.common.nats_client.traced_publish",
        new_callable=AsyncMock,
    ) as mock_publish:
        mock_conn_ctx.return_value.__aenter__.return_value = mock_nc
        result = await publish_cgp(
            packet,
            subject="tokenism.prosodic.bpm.v1",
            nats_url="nats://override:4222",
        )

    assert result is True
    config = mock_conn_ctx.call_args.args[0]
    assert config.url == "nats://override:4222"
    assert config.name == "cgp-publisher"
    mock_publish.assert_awaited_once()
