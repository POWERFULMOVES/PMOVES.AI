"""Model registry must never echo NATS / Supabase URL userinfo.

Defect (2026-12-20): unauthenticated ``GET :8110/healthz`` returned
``services.nats`` as the raw ``NATS_URL`` -- including ``user:password`` when
the deployment embeds credentials in the URL. The same raw value was logged at
startup and on NATS connect. These tests drive the real endpoint and the real
log lines with a synthetic credential and assert it never surfaces.

The credential below is a fixture marker, not a secret.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

import pytest

PMOVES = Path(__file__).resolve().parents[2]
SERVICE_DIR = PMOVES / "services" / "model-registry"
MAIN = SERVICE_DIR / "main.py"

FAKE_USER = "probe-user"
FAKE_PASS = "probe-pass-" + "do-not-echo"
NATS_WITH_USERINFO = f"nats://{FAKE_USER}:{FAKE_PASS}@nats:4222"
SUPABASE_WITH_USERINFO = f"http://{FAKE_USER}:{FAKE_PASS}@supabase-kong:8000"


@pytest.fixture
def mod(monkeypatch):
    """Import services/model-registry/main.py in isolation with credentialed URLs."""
    if not MAIN.exists():  # pragma: no cover
        pytest.skip("model-registry/main.py not found")
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    pytest.importorskip("jsonschema")
    monkeypatch.setenv("NATS_URL", NATS_WITH_USERINFO)
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_WITH_USERINFO)
    # main.py does ``from hf_client import ...`` (flat import, as in the image).
    monkeypatch.syspath_prepend(str(SERVICE_DIR))
    monkeypatch.syspath_prepend(str(PMOVES.parent))
    spec = importlib.util.spec_from_file_location("_model_registry_main", MAIN)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    try:
        spec.loader.exec_module(m)
        yield m
    finally:
        sys.modules.pop(spec.name, None)


def _assert_no_userinfo(text: str) -> None:
    assert FAKE_PASS not in text
    assert FAKE_USER not in text


def test_healthz_does_not_echo_nats_userinfo(mod):
    from fastapi.testclient import TestClient

    # No ``with`` block: lifespan (NATS connect) is not exercised here.
    resp = TestClient(mod.app).get("/healthz")
    assert resp.status_code == 200
    body = resp.text
    _assert_no_userinfo(body)
    services = resp.json()["services"]
    # Host/port are still reported -- redaction, not removal.
    assert services["nats"] == "nats://nats:4222"
    assert services["supabase"] == "http://supabase-kong:8000"


def test_startup_and_connect_logs_do_not_echo_userinfo(mod, monkeypatch, caplog):
    """Lifespan logs the URLs; RegistryNatsClient.connect logs the NATS target."""
    from fastapi.testclient import TestClient

    class _FakeNATS:
        async def connect(self, **_kwargs):
            return None

        async def subscribe(self, *_args, **_kwargs):
            return None

        async def close(self):
            return None

        async def drain(self):
            return None

        @property
        def is_connected(self):
            return True

    monkeypatch.setattr(mod, "NATS", _FakeNATS, raising=False)
    monkeypatch.setattr(mod, "NATS_AVAILABLE", True)

    caplog.set_level(logging.DEBUG)
    with TestClient(mod.app):
        pass

    messages = "\n".join(r.getMessage() for r in caplog.records)
    # Guard against a vacuous pass: the URL lines must actually have been logged.
    assert "NATS URL:" in messages
    assert "connected to NATS at" in messages
    _assert_no_userinfo(messages)
