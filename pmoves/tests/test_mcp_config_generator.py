"""Tests for pmoves.tools.mcp_config_generator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pmoves.tools import mcp_config_generator as gen


@pytest.fixture
def sample_inventory(tmp_path: Path) -> Path:
    path = tmp_path / "mcp_inventory.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {
                    "cipher_local_url": "http://localhost:8105/api/mcp/sse",
                    "cipher_fleet_url": "http://${TS_Z890}:8105/api/mcp/sse",
                    "agent_zero_local_url": "http://localhost:8080/mcp",
                    "agent_zero_fleet_url": "http://${TS_Z890}:8080/mcp",
                },
                "groups": {
                    "core_pmoves": {
                        "servers": [
                            {
                                "key": "pmoves-cipher",
                                "description": "Cipher memory",
                                "transport": "sse",
                                "endpoint": "fleet",
                                "endpoint_prefix": "cipher",
                                "headers": {"Authorization": "Bearer ${CIPHER_API_TOKEN}"},
                            },
                            {
                                "key": "pmoves-cipher-local",
                                "description": "Local cipher memory",
                                "transport": "sse",
                                "endpoint": "local",
                                "endpoint_prefix": "cipher",
                                "url": "http://localhost:8105/api/mcp/sse",
                                "headers": {"Authorization": "Bearer ${CIPHER_API_TOKEN}"},
                                "clients": ["hermes"],
                            },
                            {
                                "key": "agent-zero",
                                "description": "Agent Zero",
                                "transport": "http",
                                "endpoint": "fleet",
                                "endpoint_prefix": "agent_zero",
                            },
                            {
                                "key": "pmoves-nats-fleet",
                                "description": "NATS",
                                "transport": "stdio",
                                "command": "uv",
                                "args": ["run", "nats_mcp.server"],
                                "env": {"NATS_URL": "${NATS_URL}"},
                            },
                            {
                                "key": "hermes-only",
                                "description": "Hermes-only server",
                                "transport": "sse",
                                "url": "http://localhost:7000/sse",
                                "clients": ["hermes"],
                            },
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def context() -> dict[str, str]:
    return {
        "TS_Z890": "z890.example.com",
        "CIPHER_API_TOKEN": "test-token",
        "NATS_URL": "nats://localhost:4222",
    }


def test_load_inventory_version_guard(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"version": 99}), encoding="utf-8")
    with pytest.raises(gen.MCPConfigError):
        gen.load_inventory(path)


def test_expand_simple_and_default() -> None:
    env = {"EXISTING": "value"}
    assert gen._expand("${EXISTING}", env) == "value"
    assert gen._expand("${MISSING:-fallback}", env) == "fallback"
    assert gen._expand("${MISSING}", env) == "${MISSING}"


def test_expand_nested_default() -> None:
    env = {"OUTER": "outer-value"}
    # inner ${OUTER} should resolve, then outer default uses it
    assert gen._expand("${MISSING:-${OUTER}}", env) == "outer-value"
    assert gen._expand("${A:-${B:-fallback}}", {}) == "fallback"


def test_render_claude_kimi(sample_inventory: Path, context: dict[str, str]) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("claude", inventory=inventory, context=context)
    servers = rendered["mcpServers"]
    assert "pmoves-cipher" in servers
    assert servers["pmoves-cipher"]["type"] == "sse"
    assert servers["pmoves-cipher"]["url"] == "http://z890.example.com:8105/api/mcp/sse"
    assert servers["pmoves-cipher"]["headers"]["Authorization"] == "Bearer test-token"
    assert "hermes-only" not in servers


def test_render_kilocode_permission_object(sample_inventory: Path, context: dict[str, str]) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("kilocode", inventory=inventory, context=context)
    assert "pmoves-cipher_*" in rendered["permission"]
    assert rendered["permission"]["pmoves-cipher_*"] == "allow"
    assert rendered["mcp"]["pmoves-nats-fleet"]["type"] == "local"


def test_render_crush_uses_sse_type(sample_inventory: Path, context: dict[str, str]) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("crush", inventory=inventory, context=context)
    assert rendered["mcp"]["pmoves-cipher"]["type"] == "sse"
    assert rendered["mcp"]["agent-zero"]["type"] == "http"


def test_render_hermes_local_cipher(sample_inventory: Path, context: dict[str, str]) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("hermes", inventory=inventory, context=context)
    servers = rendered["mcp_servers"]
    assert "pmoves-cipher" in servers
    assert "hermes-only" in servers
    assert servers["pmoves-cipher"]["enabled"] is True


def test_write_client_config_merges_json(tmp_path: Path, sample_inventory: Path, context: dict[str, str]) -> None:
    inventory = gen.load_inventory(sample_inventory)
    existing = tmp_path / "mcp.json"
    existing.write_text(json.dumps({"mcpServers": {"old": {"type": "sse", "url": "http://old"}}}), encoding="utf-8")
    gen.write_client_config("kimi", existing, merge=True, inventory=inventory, context=context)
    data = json.loads(existing.read_text(encoding="utf-8"))
    assert "old" in data["mcpServers"]
    assert "pmoves-cipher" in data["mcpServers"]
    assert (tmp_path / "mcp.json.pre-mcp-bootstrap.bak").exists()


def test_write_client_config_kilocode_permissions_merge(tmp_path: Path, sample_inventory: Path, context: dict[str, str]) -> None:
    inventory = gen.load_inventory(sample_inventory)
    existing = tmp_path / "kilo.json"
    existing.write_text(
        json.dumps(
            {
                "mcp": {"existing": {"type": "remote", "url": "http://existing"}},
                "permission": {"bash": "allow", "existing_*": "allow"},
            }
        ),
        encoding="utf-8",
    )
    gen.write_client_config("kilocode", existing, merge=True, inventory=inventory, context=context)
    data = json.loads(existing.read_text(encoding="utf-8"))
    assert "existing" in data["mcp"]
    assert "pmoves-cipher" in data["mcp"]
    assert data["permission"]["bash"] == "allow"
    assert data["permission"]["pmoves-cipher_*"] == "allow"


def test_deep_merge_lists_unique() -> None:
    merged = gen._deep_merge(["a"], ["a", "b"])
    assert merged == ["a", "b"]


def test_deep_merge_args_replaces_list() -> None:
    base = {"command": "npx", "args": ["-y", "old-package"]}
    overlay = {"args": ["-y", "new-package"]}
    merged = gen._deep_merge(base, overlay)
    assert merged["args"] == ["-y", "new-package"]


def test_endpoint_fleet_resolves_fleet_urls(sample_inventory: Path) -> None:
    inventory = gen.load_inventory(sample_inventory)
    # Tracked mode: this test asserts placeholder preservation, which only
    # holds when the OS environment is not consulted (issue #2985 family —
    # without this, any node exporting TS_Z890 renders a literal tailnet IP).
    rendered = gen.generate_for_client(
        "opencode", inventory=inventory, endpoint="fleet", allow_os_environ=False
    )
    assert rendered["mcpServers"]["pmoves-cipher"]["url"] == "http://${TS_Z890}:8105/api/mcp/sse"
    assert rendered["mcpServers"]["agent-zero"]["url"] == "http://${TS_Z890}:8080/mcp"


def test_endpoint_local_resolves_local_urls(sample_inventory: Path) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("opencode", inventory=inventory, endpoint="local")
    assert rendered["mcpServers"]["pmoves-cipher"]["url"] == "http://localhost:8105/api/mcp/sse"
    assert rendered["mcpServers"]["agent-zero"]["url"] == "http://localhost:8080/mcp"


def test_hermes_local_cipher_keeps_explicit_url(sample_inventory: Path) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("hermes", inventory=inventory, endpoint="fleet")
    servers = rendered["mcp_servers"]
    assert servers["pmoves-cipher-local"]["url"] == "http://localhost:8105/api/mcp/sse"


@pytest.fixture
def scope_inventory(tmp_path: Path) -> Path:
    """Full inventory usable by OpenClaw scope tests (full + edge tiers)."""
    path = tmp_path / "mcp_inventory.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {
                    "cipher_local_url": "http://localhost:8105/api/mcp/sse",
                    "cipher_fleet_url": "http://${TS_Z890}:8105/api/mcp/sse",
                    "agent_zero_local_url": "http://localhost:8080/mcp",
                    "agent_zero_fleet_url": "http://${TS_Z890}:8080/mcp",
                },
                "groups": {
                    "core_pmoves": {
                        "servers": [
                            {
                                "key": "pmoves-cipher",
                                "description": "Cipher memory",
                                "transport": "sse",
                                "endpoint": "fleet",
                                "endpoint_prefix": "cipher",
                                "headers": {"Authorization": "Bearer ${CIPHER_API_TOKEN}"},
                            },
                            {
                                "key": "agent-zero",
                                "description": "Agent Zero",
                                "transport": "http",
                                "endpoint": "fleet",
                                "endpoint_prefix": "agent_zero",
                            },
                            {
                                "key": "pmoves-nats-fleet",
                                "description": "NATS",
                                "transport": "stdio",
                                "command": "uv",
                                "args": ["run", "nats_mcp.server"],
                                "env": {"NATS_URL": "${NATS_URL}"},
                            },
                            {
                                "key": "pmoves-supabase",
                                "description": "Supabase",
                                "transport": "stdio",
                                "command": "npx",
                                "args": ["-y", "@supabase/mcp-server-postgrest"],
                            },
                            {
                                "key": "supabase-db",
                                "description": "Supabase DB",
                                "transport": "stdio",
                                "command": "uvx",
                                "args": ["postgres-mcp"],
                                "env": {"DATABASE_URI": "${SUPABASE_DB_URI}"},
                            },
                            {
                                "key": "huggingface",
                                "description": "HuggingFace",
                                "transport": "stdio",
                                "command": "npx",
                                "args": ["-y", "@llmindset/hf-mcp-server"],
                                "env": {"HF_TOKEN": "${HF_TOKEN}"},
                            },
                            {
                                "key": "tailscale",
                                "description": "Tailscale",
                                "transport": "stdio",
                                "command": "npx",
                                "args": ["-y", "tailscale-mcp"],
                                "env": {
                                    "TAILSCALE_API_KEY": "${TAILSCALE_API_KEY}",
                                    "TAILSCALE_TAILNET": "${TAILSCALE_TAILNET}",
                                },
                            },
                        ]
                    },
                    "docker_toolkit": {
                        "servers": [
                            {
                                "key": "pmoves-docker-gateway",
                                "description": "Docker gateway",
                                "transport": "stdio",
                                "command": "docker",
                                "args": ["mcp", "gateway", "run", "--profile", "pmoves_5090_web"],
                            }
                        ]
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    return path


def test_openclaw_scope_bootstrap_preserves_non_pmoves(
    tmp_path: Path, scope_inventory: Path
) -> None:
    from pmoves.tools import bootstrap_openclaw_scopes as scopes

    scopes_dir = tmp_path / "scopes"
    scopes_dir.mkdir()
    scope_path = scopes_dir / "4090.json"
    scope_path.write_text(
        json.dumps(
            {
                "identity": {"node": "4090"},
                "mcp_servers": {
                    "gpu-mesh": {"type": "nats", "url": "nats://example:4222"},
                    "pmoves-cipher": {"type": "sse", "url": "http://old/sse"},
                },
            }
        ),
        encoding="utf-8",
    )

    orig_dir = scopes.SCOPES_DIR
    try:
        scopes.SCOPES_DIR = scopes_dir
        scopes.INVENTORY_PATH = scope_inventory
        scopes.main([])
    finally:
        scopes.SCOPES_DIR = orig_dir

    data = json.loads(scope_path.read_text(encoding="utf-8"))
    servers = data["mcp_servers"]
    assert "gpu-mesh" in servers, "scope-specific non-PMOVES MCP should be preserved"
    assert servers["pmoves-cipher"]["url"] == "http://${TS_Z890}:8105/api/mcp/sse"
    assert "agent-zero" in servers
    assert "pmoves-docker-gateway" in servers


def test_openclaw_scope_bootstrap_edge_tier(
    tmp_path: Path, scope_inventory: Path
) -> None:
    from pmoves.tools import bootstrap_openclaw_scopes as scopes

    scopes_dir = tmp_path / "scopes"
    scopes_dir.mkdir()
    scope_path = scopes_dir / "nemoclaw.json"
    scope_path.write_text(
        json.dumps({"identity": {"node": "jetson"}, "mcp_servers": {}}),
        encoding="utf-8",
    )

    orig_dir = scopes.SCOPES_DIR
    try:
        scopes.SCOPES_DIR = scopes_dir
        scopes.INVENTORY_PATH = scope_inventory
        scopes.main([])
    finally:
        scopes.SCOPES_DIR = orig_dir

    data = json.loads(scope_path.read_text(encoding="utf-8"))
    servers = data["mcp_servers"]
    assert set(servers.keys()) == {"pmoves-cipher", "agent-zero", "tailscale"}


def test_openclaw_scope_check_passes_for_canonical(
    tmp_path: Path, scope_inventory: Path
) -> None:
    from pmoves.tools import bootstrap_openclaw_scopes as scopes

    scopes_dir = tmp_path / "scopes"
    scopes_dir.mkdir()
    scope_path = scopes_dir / "4090.json"
    scope_path.write_text(
        json.dumps({"identity": {"node": "4090"}, "mcp_servers": {}}),
        encoding="utf-8",
    )

    orig_dir = scopes.SCOPES_DIR
    try:
        scopes.SCOPES_DIR = scopes_dir
        scopes.INVENTORY_PATH = scope_inventory
        scopes.main([])
        assert scopes.main(["--check"]) == 0
    finally:
        scopes.SCOPES_DIR = orig_dir


def _one_server_inventory(tmp_path: Path, server: dict) -> dict:
    path = tmp_path / "inv.json"
    path.write_text(json.dumps({"version": 1, "groups": {"g": {"servers": [server]}}}), encoding="utf-8")
    return gen.load_inventory(path)


def test_client_args_override_applies_to_that_client_only(tmp_path: Path, context: dict[str, str]) -> None:
    inventory = _one_server_inventory(tmp_path, {
        "key": "db", "transport": "stdio", "command": "uvx",
        "args": ["postgres-mcp", "--access-mode=unrestricted"],
        "client_args": {"kilocode": ["postgres-mcp", "--access-mode=restricted"]},
    })
    kilo = gen.generate_for_client("kilocode", inventory=inventory, context=context)
    claude = gen.generate_for_client("claude", inventory=inventory, context=context)
    assert kilo["mcp"]["db"]["command"] == ["uvx", "postgres-mcp", "--access-mode=restricted"]
    assert claude["mcpServers"]["db"]["args"] == ["postgres-mcp", "--access-mode=unrestricted"]


def test_kilocode_disabled_server_uses_schema_enabled_false(tmp_path: Path, context: dict[str, str]) -> None:
    inventory = _one_server_inventory(tmp_path, {
        "key": "off", "transport": "http", "url": "http://example.invalid/mcp", "disabled": True,
    })
    entry = gen.generate_for_client("kilocode", inventory=inventory, context=context)["mcp"]["off"]
    assert entry["enabled"] is False
    assert "disabled" not in entry


def test_tracked_kilo_json_runs_supabase_db_restricted() -> None:
    kilo = json.loads((gen.PROJECT_ROOT / "kilo.json").read_text(encoding="utf-8"))
    assert kilo["mcp"]["supabase-db"]["command"][-1] == "--access-mode=restricted"


def test_disabled_clients_disables_for_that_client_only(tmp_path: Path, context: dict[str, str]) -> None:
    inventory = _one_server_inventory(tmp_path, {
        "key": "rest", "transport": "stdio", "command": "npx", "args": ["srv", "--apiKey", "${SERVICE_ROLE_KEY}"],
        "client_args": {"kilocode": ["srv", "--apiKey", "${ANON_KEY}"]},
        "disabled_clients": ["kilocode"],
    })
    kilo = gen.generate_for_client("kilocode", inventory=inventory, context=context)["mcp"]["rest"]
    claude = gen.generate_for_client("claude", inventory=inventory, context=context)["mcpServers"]["rest"]
    assert kilo["enabled"] is False
    assert "disabled" not in claude


def test_tracked_kilo_json_never_hands_kilocode_the_service_role_key() -> None:
    # Supabase: the service_role key bypasses Row Level Security
    # (https://supabase.com/docs/guides/api/api-keys); kilocode auto-allows
    # pmoves-supabase_* and can run under `kilo run --auto`.
    entry = json.loads((gen.PROJECT_ROOT / "kilo.json").read_text(encoding="utf-8"))["mcp"]["pmoves-supabase"]
    command = " ".join(entry["command"])
    assert entry["enabled"] is False
    for name in ("SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        assert name not in command
    assert "${ANON_KEY}" in command
    server = next(s for g in gen.load_inventory(gen.INVENTORY_PATH)["groups"].values()
                  for s in g["servers"] if s["key"] == "pmoves-supabase")
    assert "kilocode" in server["disabled_clients"]
    assert "${ANON_KEY}" in server["client_args"]["kilocode"]


# ---------------------------------------------------------------------------
# An empty header carries no credential (2026-12-11, the Composio lane).
#
# The measured defect: the live MiniMax roster's `composio` entry held
# `x-consumer-api-key: ""`, so Composio Connect answered 401 "No
# Authorization: Bearer header on request" while the runtime still reported
# the server as `configured: true`. The merge kept it alive, because
# `_deep_merge` unions header dicts -- so a header the inventory no longer
# declares survives every regeneration.
#
# The rule is deliberately narrow: only the EMPTY value is dropped. A
# non-empty header is never touched, including one the operator set through
# the `mcp` tool (the sanctioned way to hand a credential to a client).
# ---------------------------------------------------------------------------


def _existing_with_composio(tmp_path: Path, headers: dict[str, str]) -> Path:
    """An on-disk roster whose `composio` entry carries `headers`."""
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps({"mcpServers": {"composio": {
            "type": "http",
            "enabled": True,
            "configured": True,
            "builtin": False,
            "url": "https://connect.composio.dev/mcp",
            "headers": headers,
        }}}),
        encoding="utf-8",
    )
    return path


def test_merge_drops_an_empty_header(tmp_path: Path, sample_inventory: Path, context: dict[str, str]) -> None:
    existing = _existing_with_composio(tmp_path, {"x-consumer-api-key": ""})
    gen.write_client_config("claude", existing, merge=True,
                             inventory=gen.load_inventory(sample_inventory), context=context)
    entry = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]["composio"]
    assert "headers" not in entry
    # The rest of the entry is untouched -- the header was the only thing wrong.
    assert entry["url"] == "https://connect.composio.dev/mcp"
    assert entry["type"] == "http"


def test_merge_drops_only_the_empty_header_and_keeps_its_sibling(
    tmp_path: Path, sample_inventory: Path, context: dict[str, str]
) -> None:
    existing = _existing_with_composio(tmp_path, {"x-consumer-api-key": "", "x-api-key": "ak_real"})
    gen.write_client_config("claude", existing, merge=True,
                             inventory=gen.load_inventory(sample_inventory), context=context)
    headers = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]["composio"]["headers"]
    assert headers == {"x-api-key": "ak_real"}


def test_merge_never_drops_a_non_empty_header_the_inventory_does_not_declare(
    tmp_path: Path, sample_inventory: Path, context: dict[str, str]
) -> None:
    # The operator's real credential (set through the `mcp` tool, or by hand on
    # a live node) survives: only the EMPTY value is dropped.
    existing = _existing_with_composio(tmp_path, {"x-consumer-api-key": "ck_real"})
    gen.write_client_config("claude", existing, merge=True,
                             inventory=gen.load_inventory(sample_inventory), context=context)
    headers = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]["composio"]["headers"]
    assert headers == {"x-consumer-api-key": "ck_real"}


def test_merge_names_the_dropped_header_on_stderr(
    tmp_path: Path, sample_inventory: Path, context: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    existing = _existing_with_composio(tmp_path, {"x-consumer-api-key": ""})
    gen.write_client_config("claude", existing, merge=True,
                             inventory=gen.load_inventory(sample_inventory), context=context)
    err = capsys.readouterr().err
    assert "composio.x-consumer-api-key" in err
    assert "empty header" in err


def test_drop_empty_headers_does_not_mutate_its_input() -> None:
    entry = {"type": "http", "headers": {"x-consumer-api-key": ""}}
    roster = {"mcpServers": {"composio": entry}}
    result, dropped = gen._drop_empty_headers(roster)
    assert dropped == ["composio.x-consumer-api-key"]
    assert "headers" not in result["mcpServers"]["composio"]
    # The caller's dicts are untouched -- the helper promises a NEW roster.
    assert entry["headers"] == {"x-consumer-api-key": ""}


def test_drop_empty_headers_leaves_a_roster_without_headers_alone() -> None:
    roster = {"mcpServers": {"composio": {"type": "http"}}}
    result, dropped = gen._drop_empty_headers(roster)
    assert dropped == []
    assert result["mcpServers"]["composio"] == {"type": "http"}


# ---------------------------------------------------------------------------
# The credential guard (2026-12-11, the Composio lane).
#
# MEASURED on this node's live roster: a regeneration from a shell without the
# launcher's environment would have replaced FOUR concrete credentials (the
# agent-zero MCP token in the URL path, the cipher bearer, the NATS URL and
# the tailscale API key) with unresolved ${...} placeholders -- and reported
# "OK Wrote". The write is now REFUSED, and the refusal names every field.
# ---------------------------------------------------------------------------


def test_live_merge_refuses_to_strip_a_concrete_credential(
    tmp_path: Path, sample_inventory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CIPHER_API_TOKEN", raising=False)
    monkeypatch.delenv("TS_Z890", raising=False)
    existing = tmp_path / "mcp.json"
    existing.write_text(
        json.dumps({"mcpServers": {"pmoves-cipher": {
            "type": "sse",
            "url": "http://localhost:8105/api/mcp/sse",
            "headers": {"Authorization": "Bearer concrete-token-value"},
        }}}),
        encoding="utf-8",
    )
    before = existing.read_text(encoding="utf-8")
    with pytest.raises(gen.MCPConfigError) as exc:
        gen.write_client_config("claude", existing, merge=True,
                                inventory=gen.load_inventory(sample_inventory), context={},
                                allow_os_environ=True)
    message = str(exc.value)
    assert "pmoves-cipher.headers.Authorization" in message
    # NOTHING was written: the roster on disk is byte-identical.
    assert existing.read_text(encoding="utf-8") == before


def test_live_merge_allows_a_provisioned_environment(
    tmp_path: Path, sample_inventory: Path, context: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CIPHER_API_TOKEN", "from-the-environment")
    existing = tmp_path / "mcp.json"
    existing.write_text(
        json.dumps({"mcpServers": {"pmoves-cipher": {
            "type": "sse",
            "url": "http://localhost:8105/api/mcp/sse",
            "headers": {"Authorization": "Bearer concrete-token-value"},
        }}}),
        encoding="utf-8",
    )
    gen.write_client_config("claude", existing, merge=True,
                            inventory=gen.load_inventory(sample_inventory), context=context,
                            allow_os_environ=True)
    headers = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]["pmoves-cipher"]["headers"]
    # A concrete -> concrete replacement is a ROTATION, not a strip: allowed.
    # The explicit context outranks the environment (see _expand), so the
    # rendered value here is the context's.
    assert headers["Authorization"] == "Bearer test-token"


def test_tracked_write_is_not_blocked_by_placeholders(
    tmp_path: Path, sample_inventory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A tracked config is written WITH placeholders on purpose -- replacing a
    # literal with a placeholder there de-secretizes the file. The guard is
    # for live writes only.
    monkeypatch.delenv("CIPHER_API_TOKEN", raising=False)
    monkeypatch.delenv("TS_Z890", raising=False)
    existing = tmp_path / "mcp.json"
    existing.write_text(
        json.dumps({"mcpServers": {"pmoves-cipher": {
            "type": "sse",
            "url": "http://localhost:8105/api/mcp/sse",
            "headers": {"Authorization": "Bearer concrete-token-value"},
        }}}),
        encoding="utf-8",
    )
    gen.write_client_config("claude", existing, merge=True,
                            inventory=gen.load_inventory(sample_inventory), context={},
                            allow_os_environ=False)
    headers = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]["pmoves-cipher"]["headers"]
    assert headers["Authorization"] == "Bearer ${CIPHER_API_TOKEN}"


def test_credential_strip_can_be_forced_deliberately(
    tmp_path: Path, sample_inventory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CIPHER_API_TOKEN", raising=False)
    monkeypatch.delenv("TS_Z890", raising=False)
    existing = tmp_path / "mcp.json"
    existing.write_text(
        json.dumps({"mcpServers": {"pmoves-cipher": {
            "type": "sse",
            "url": "http://localhost:8105/api/mcp/sse",
            "headers": {"Authorization": "Bearer concrete-token-value"},
        }}}),
        encoding="utf-8",
    )
    gen.write_client_config("claude", existing, merge=True,
                            inventory=gen.load_inventory(sample_inventory), context={},
                            allow_os_environ=True, allow_credential_strip=True)
    headers = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]["pmoves-cipher"]["headers"]
    assert headers["Authorization"] == "Bearer ${CIPHER_API_TOKEN}"


def test_find_credential_downgrades_names_every_field() -> None:
    before = {"mcpServers": {
        "agent-zero": {"url": "http://localhost:8081/mcp/t-a-real-token/sse"},
        "tailscale": {"env": {"TAILSCALE_API_KEY": "tskey-real", "TAILSCALE_TAILNET": "tailnet.ts.net"}},
        "pmoves-cipher": {"headers": {"Authorization": "Bearer real"}},
        "flute-voice": {"headers": {"X-API-Key": "${FLUTE_API_KEY}"}},
    }}
    after = {"mcpServers": {
        "agent-zero": {"url": "http://localhost:8081/mcp/${AGENT_ZERO_MCP_TOKEN}/sse"},
        "tailscale": {"env": {"TAILSCALE_API_KEY": "${TAILSCALE_API_KEY}", "TAILSCALE_TAILNET": "${TAILSCALE_TAILNET}"}},
        "pmoves-cipher": {"headers": {"Authorization": "Bearer ${CIPHER_API_TOKEN}"}},
        "flute-voice": {"headers": {"X-API-Key": "${FLUTE_API_KEY}"}},
    }}
    found = gen._find_credential_downgrades(before, after)
    assert "agent-zero.url" in found
    assert "tailscale.env.TAILSCALE_API_KEY" in found
    assert "tailscale.env.TAILSCALE_TAILNET" in found
    assert "pmoves-cipher.headers.Authorization" in found
    # A placeholder on both sides is not a downgrade.
    assert "flute-voice.headers.X-API-Key" not in found


# ---------------------------------------------------------------------------
# The ownership path (review finding on PR #3580, P2).
#
# The ownership merge leaves HAND-CONFIGURED entries untouched. A guard that
# compares the disk against the RENDER therefore blocked writes that would
# have stripped nothing -- a hand-configured bearer token beside an unresolved
# inventory placeholder refused the whole write even though the merge
# preserves that token. The guard now compares BEFORE against AFTER.
# ---------------------------------------------------------------------------


def _ownership_case(tmp_path: Path, on_disk_cipher: dict, owned: bool) -> tuple[Path, Path]:
    """An on-disk roster whose `pmoves-cipher` entry is hand-configured or owned."""
    existing = tmp_path / "mcp.json"
    existing.write_text(
        json.dumps({"mcpServers": {"pmoves-cipher": on_disk_cipher}}),
        encoding="utf-8",
    )
    manifest = tmp_path / "mcp.json.pmoves-generated.json"
    entries = {"pmoves-cipher": gen._entry_hash(on_disk_cipher)} if owned else {}
    manifest.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return existing, manifest


def test_ownership_merge_is_not_blocked_by_a_hand_configured_entry(
    tmp_path: Path, sample_inventory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CIPHER_API_TOKEN", raising=False)
    monkeypatch.delenv("TS_Z890", raising=False)
    hand = {"type": "sse", "url": "http://localhost:8105/api/mcp/sse",
            "headers": {"Authorization": "Bearer hand-configured-token"}}
    existing, manifest = _ownership_case(tmp_path, hand, owned=False)
    gen.write_client_config("claude", existing, merge=True,
                            inventory=gen.load_inventory(sample_inventory), context={},
                            allow_os_environ=True, owned_manifest=manifest)
    servers = json.loads(existing.read_text(encoding="utf-8"))["mcpServers"]
    # The hand-configured entry survives VERBATIM -- the merge kept it, so the
    # write stripped nothing and must not have been refused.
    assert servers["pmoves-cipher"]["headers"]["Authorization"] == "Bearer hand-configured-token"


def test_ownership_merge_still_refuses_to_strip_an_owned_entry(
    tmp_path: Path, sample_inventory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CIPHER_API_TOKEN", raising=False)
    monkeypatch.delenv("TS_Z890", raising=False)
    owned_entry = {"type": "sse", "url": "http://localhost:8105/api/mcp/sse",
                   "headers": {"Authorization": "Bearer owned-token"}}
    existing, manifest = _ownership_case(tmp_path, owned_entry, owned=True)
    before = existing.read_text(encoding="utf-8")
    with pytest.raises(gen.MCPConfigError) as exc:
        gen.write_client_config("claude", existing, merge=True,
                                inventory=gen.load_inventory(sample_inventory), context={},
                                allow_os_environ=True, owned_manifest=manifest)
    # The generator OWNS this entry, so the merge WOULD replace it with the
    # unresolved placeholder -- the guard must still refuse, and name the field.
    assert "pmoves-cipher.headers.Authorization" in str(exc.value)
    assert existing.read_text(encoding="utf-8") == before
