"""notebook-mcp must not quietly serve every tenant from one Open Notebook account.

The wrapper is mounted by many harnesses at once (A0 runtime MCP client,
deepseek-harness, any MCP client). A per-request Authorization header from the
mounting harness wins over the process-wide OPEN_NOTEBOOK_API_TOKEN. With
NOTEBOOK_MCP_REQUIRE_TENANT_TOKEN set, a request that carries no header of its
own is refused before any call to Open Notebook, instead of borrowing the shared
account. Carried from closed PR #2877 and adapted to main's ctx-based server.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_SERVICE = (
    Path(__file__).resolve().parents[2] / "services" / "notebook-mcp" / "server.py"
)


def _load():
    if not _SERVICE.exists():
        pytest.skip("notebook-mcp/server.py not found")
    spec = importlib.util.spec_from_file_location("notebook_mcp_server", _SERVICE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["notebook_mcp_server"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def srv():
    try:
        return _load()
    except ImportError as exc:  # mcp SDK absent from this environment
        pytest.skip(f"cannot import notebook-mcp deps: {exc}")


def _ctx(headers: dict | None):
    """A fake tool context carrying (or lacking) an HTTP request."""
    if headers is None:  # stdio: no HTTP request on the context
        return SimpleNamespace(request_context=SimpleNamespace())
    return SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(headers=headers)))


def _fn(tool):
    """`@mcp.tool()` returns the bare function on some 1.x releases, a wrapper on others."""
    return getattr(tool, "fn", tool)


# -- per-request credential wins ----------------------------------------------


def test_request_header_wins_over_the_shared_token(srv, monkeypatch):
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", False)
    h = srv._headers(_ctx({"authorization": "Bearer tenant-a-token"}))
    assert h["Authorization"] == "Bearer tenant-a-token"


def test_two_tenants_do_not_share_a_credential(srv, monkeypatch):
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", False)
    a = srv._headers(_ctx({"authorization": "Bearer tenant-a-token"}))["Authorization"]
    b = srv._headers(_ctx({"authorization": "Bearer tenant-b-token"}))["Authorization"]
    assert a != b, "both tenants collapsed onto one Open Notebook credential"


# -- single-tenant fallback ---------------------------------------------------


def test_shared_token_is_the_fallback_when_not_required(srv, monkeypatch):
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", False)
    assert srv._headers(_ctx({}))["Authorization"] == "Bearer shared-env-token"


def test_missing_request_does_not_raise_when_not_required(srv, monkeypatch):
    """stdio has no HTTP request; with the fallback allowed that is not an error."""
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", False)
    assert srv._headers(_ctx(None))["Authorization"] == "Bearer shared-env-token"
    assert srv._headers(None)["Authorization"] == "Bearer shared-env-token"


# -- fail closed --------------------------------------------------------------


@pytest.mark.parametrize("ctx_headers", [{}, None], ids=["no-header", "no-request"])
def test_require_tenant_token_refuses_the_shared_account(srv, monkeypatch, ctx_headers):
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", True)
    with pytest.raises(srv.TenantCredentialError):
        srv._headers(_ctx(ctx_headers))


def test_require_tenant_token_still_accepts_a_tenant_header(srv, monkeypatch):
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", True)
    h = srv._headers(_ctx({"authorization": "Bearer tenant-a-token"}))
    assert h["Authorization"] == "Bearer tenant-a-token"


@pytest.mark.parametrize(
    "call",
    [
        lambda srv, ctx: _fn(srv.save_note)(content="secret note", ctx=ctx),
        lambda srv, ctx: _fn(srv.search_notes)(query="anything", ctx=ctx),
    ],
    ids=["save_note", "search_notes"],
)
def test_tools_refuse_before_reaching_open_notebook(srv, monkeypatch, call):
    """Fail-closed must surface as a tool result, never as a call on the shared account."""
    monkeypatch.setattr(srv, "TOKEN", "shared-env-token")
    monkeypatch.setattr(srv, "REQUIRE_TENANT_TOKEN", True)

    def _no_http(*a, **kw):
        raise AssertionError("reached Open Notebook without a tenant credential")

    monkeypatch.setattr(srv.httpx, "AsyncClient", _no_http)
    out = asyncio.run(call(srv, _ctx({})))
    assert "refused" in out and "no per-request credential" in out
