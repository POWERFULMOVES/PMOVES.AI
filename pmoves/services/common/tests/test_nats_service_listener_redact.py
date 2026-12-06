"""ServiceAnnouncementListener must not log NATS userinfo.

nats-py (``_parse_server_uri``) authenticates with the userinfo embedded in the
URL -- including a scheme-less ``user:pass@host:port`` it prefixes with
``nats://`` -- so the "Connected to NATS at ..." line was a credential leak.
The connection itself must still receive the raw URL.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import sys
import types

import pytest

pytest.importorskip("nats")

_LISTENER = "services.common.nats_service_listener"
_REGISTRY = "services.common.service_registry"


@pytest.fixture
def listener_mod(monkeypatch):
    """Import the listener; CI skips `supabase` (python-tests.yml), so stub it.

    service_registry only uses ``supabase.Client`` as an annotation. Modules
    imported against the stub are dropped again so no later test sees them.
    """
    preloaded = {name: sys.modules.get(name) for name in (_LISTENER, _REGISTRY)}
    try:
        from supabase import Client  # noqa: F401
    except ImportError:
        stub = types.ModuleType("supabase")
        stub.Client = object
        monkeypatch.setitem(sys.modules, "supabase", stub)
    yield importlib.import_module(_LISTENER)
    package = sys.modules.get("services.common")
    for name, module in preloaded.items():
        if module is None:
            sys.modules.pop(name, None)
            # The import also bound the submodule on its package object.
            attr = name.rsplit(".", 1)[1]
            if package is not None and hasattr(package, attr):
                delattr(package, attr)


# Fake credentials only.
_CASES = [
    ("nats://svc-user:s3cr3t@nats:4222", "nats://nats:4222"),
    ("svc-user:s3cr3t@nats:4222", "nats:4222"),
    ("nats://s3cr3t-token@nats:4222", "nats://nats:4222"),
]


class _FakeNats:
    connected_with: list[str] = []

    def __init__(self) -> None:
        self.is_connected = False

    async def connect(self, url, *args, **kwargs):
        _FakeNats.connected_with.append(url)
        self.is_connected = True

    async def subscribe(self, subject, cb=None, queue=None):
        return object()


@pytest.mark.parametrize("raw,shown", _CASES)
def test_connect_log_redacts_userinfo_but_connects_with_raw_url(
    monkeypatch, caplog, listener_mod, raw, shown
):
    _FakeNats.connected_with = []
    monkeypatch.setattr(listener_mod, "NATS", _FakeNats)
    listener = listener_mod.ServiceAnnouncementListener(nats_url=raw)

    with caplog.at_level(logging.INFO, logger=listener_mod.logger.name):
        assert asyncio.run(listener.start()) is True

    assert _FakeNats.connected_with == [raw]  # connection keeps the credential
    text = caplog.text
    assert "s3cr3t" not in text and "svc-user" not in text
    assert f"Connected to NATS at {shown}" in text


# nats-py passes ws:// / wss:// URLs whole to aiohttp, whose
# ClientResponseError.__str__ prints `url=<request_info.real_url>` with the
# userinfo intact (and InvalidURL carries the URL too). Shapes below mirror
# that text; the yarl form re-renders the URL, so the exact-string replace
# alone would miss it.
_ERROR_CASES = [
    ("ws://svc-user:s3cr3t@nats:8080", "404, message='Invalid response status', url='{raw}'"),
    ("wss://svc-user:s3cr3t@nats:443/ws", "{raw}"),
    ("ws://svc-user:s3cr3t@nats:8080", "url=URL('ws://svc-user:s3cr3t@nats:8080/')"),
    ("ws://svc-user:p@ss@nats:8080", "404, url='{raw}'"),
    # yarl normalises scheme/host case, so the message no longer contains the
    # raw string and only the userinfo pattern can catch it.
    ("WS://svc-user:s3cr3t@NATS:8080", "url=URL('ws://svc-user:s3cr3t@nats:8080/')"),
    ("WS://svc-user:p@ss@NATS:8080", "404, url='ws://svc-user:p@ss@nats:8080/'"),
]


class _FailingNats(_FakeNats):
    message = ""

    async def connect(self, url, *args, **kwargs):
        _FakeNats.connected_with.append(url)
        raise RuntimeError(_FailingNats.message)


@pytest.mark.parametrize("raw,template", _ERROR_CASES)
def test_start_failure_log_scrubs_url_userinfo(monkeypatch, caplog, listener_mod, raw, template):
    _FakeNats.connected_with = []
    _FailingNats.message = template.format(raw=raw)
    monkeypatch.setattr(listener_mod, "NATS", _FailingNats)
    listener = listener_mod.ServiceAnnouncementListener(nats_url=raw)

    with caplog.at_level(logging.INFO, logger=listener_mod.logger.name):
        assert asyncio.run(listener.start()) is False

    assert _FakeNats.connected_with == [raw]
    assert "Failed to start service announcement listener" in caplog.text
    assert "s3cr3t" not in caplog.text and "svc-user" not in caplog.text and "ss@" not in caplog.text


@pytest.mark.parametrize("raw,template", _ERROR_CASES)
def test_announce_failure_log_scrubs_url_userinfo(monkeypatch, caplog, listener_mod, raw, template):
    _FakeNats.connected_with = []
    _FailingNats.message = template.format(raw=raw)
    monkeypatch.setattr(listener_mod, "NATS", _FailingNats)

    with caplog.at_level(logging.INFO, logger=listener_mod.logger.name):
        ok = asyncio.run(listener_mod.announce_service(nats_url=raw, slug="svc", retry=False))

    assert ok is False
    assert _FakeNats.connected_with == [raw]
    assert "Failed to publish service announcement" in caplog.text
    assert "s3cr3t" not in caplog.text and "svc-user" not in caplog.text and "ss@" not in caplog.text
