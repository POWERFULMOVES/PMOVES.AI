"""knuckles node-branding fixture composes and stays registered.

The CF-a-CLiZE lane adds node-branded pages on the SAME composer + template
as community tenants. This pins: the fixture is present, registered in
KNOWN_TENANTS, validates through compose_tenant_page, and the composed
artifact exists (so `make compose-tenant TENANT=knuckles` is reproducible
and `deploy-tenant TENANT=knuckles` has its data file in the repo).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
COMPOSER = REPO_ROOT / "pmoves" / "tools" / "compose" / "compose_fordham_demo.py"
FIXTURES = REPO_ROOT / "pmoves" / "tools" / "compose" / "tests" / "fixtures"


def _module():
    spec = importlib.util.spec_from_file_location("compose_fordham_demo_knuckles", COMPOSER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["compose_fordham_demo_knuckles"] = module
    spec.loader.exec_module(module)
    return module


def test_knuckles_fixture_present_and_registered():
    assert (FIXTURES / "knuckles-node.json").is_file()
    demo = _module()
    assert demo.KNOWN_TENANTS.get("knuckles") == "knuckles-node.json"


def _compose_module():
    spec = importlib.util.spec_from_file_location(
        "compose_module_knuckles", COMPOSER.parent / "compose.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["compose_module_knuckles"] = module
    spec.loader.exec_module(module)
    return module


def test_knuckles_fixture_composes():
    compose_tenant_page = _compose_module().compose_tenant_page

    cfg = json.loads((FIXTURES / "knuckles-node.json").read_text(encoding="utf-8"))
    page = compose_tenant_page(cfg)
    components = [m["component"] for m in page["messages"] if m["type"] == "createComponent"]
    # The node page carries the node's AGInTZ as agent cards.
    assert components.count("pm-space-agent-card") >= 2
    assert page["tenant"]["id"] == "knuckles"


def test_knuckles_composed_artifact_committed():
    data = REPO_ROOT / "website" / "tenant-template" / "data" / "knuckles.json"
    assert data.is_file()
    payload = json.loads(data.read_text(encoding="utf-8"))
    assert payload["tenant"]["id"] == "knuckles"
    names = {
        m["props"]["agentName"]
        for m in payload["messages"]
        if m["type"] == "createComponent" and m["component"] == "pm-space-agent-card"
    }
    assert "CRUSH-GLM52" in names and "B850-CLAUDE" in names
