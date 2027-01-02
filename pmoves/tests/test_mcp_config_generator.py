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
    # The opencode render is V2 (mcp.servers, {env:NAME}); the shape changed,
    # the endpoint resolution these assert did not.
    rendered = gen.generate_for_client(
        "opencode", inventory=inventory, endpoint="fleet", allow_os_environ=False
    )
    servers = rendered["mcp"]["servers"]
    assert servers["pmoves-cipher"]["url"] == "http://{env:TS_Z890}:8105/api/mcp/sse"
    assert servers["agent-zero"]["url"] == "http://{env:TS_Z890}:8080/mcp"


def test_endpoint_local_resolves_local_urls(sample_inventory: Path) -> None:
    inventory = gen.load_inventory(sample_inventory)
    rendered = gen.generate_for_client("opencode", inventory=inventory, endpoint="local")
    servers = rendered["mcp"]["servers"]
    assert servers["pmoves-cipher"]["url"] == "http://localhost:8105/api/mcp/sse"
    assert servers["agent-zero"]["url"] == "http://localhost:8080/mcp"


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
# OpenCode: V2 shape by default, the V1 shape behind --opencode-v1
# (https://opencode.ai/docs/mcp-servers: "V2 does not place server names
# directly under `mcp`"; `{env:NAME}` is its substitution form)
# ---------------------------------------------------------------------------


def _write_inventory(tmp_path: Path, servers: list[dict], **defaults: str) -> Path:
    """A one-group inventory on disk."""
    path = tmp_path / "mcp_inventory.json"
    path.write_text(
        json.dumps({"version": 1, "defaults": defaults, "groups": {"g": {"servers": servers}}}),
        encoding="utf-8",
    )
    return path


def test_opencode_default_renders_the_v2_shape(sample_inventory: Path) -> None:
    """`mcp.servers.<name>`, never `mcpServers`; http -> remote + oauth false; stdio -> local."""
    out = gen.generate_for_client("opencode", inventory=gen.load_inventory(sample_inventory), context={}, allow_os_environ=False)
    assert list(out) == ["mcp"] and "mcpServers" not in out
    servers = out["mcp"]["servers"]
    cipher = servers["pmoves-cipher"]
    assert cipher == {
        "type": "remote",
        "url": "http://{env:TS_Z890}:8105/api/mcp/sse",
        "oauth": False,
        "headers": {"Authorization": "Bearer {env:CIPHER_API_TOKEN}"},
        "disabled": True,  # sse with no Streamable-HTTP form declared: kept, not connected
    }
    nats = servers["pmoves-nats-fleet"]
    assert nats == {
        "type": "local",
        "command": ["uv", "run", "nats_mcp.server"],
        "environment": {"NATS_URL": "{env:NATS_URL}"},
    }
    assert "hermes-only" not in servers and "description" not in nats
    assert gen.DEFAULT_OUTPUTS["opencode"] == gen.PROJECT_ROOT / ".opencode" / "opencode.jsonc"


def test_opencode_v2_placeholders_become_env_refs_and_track_no_secret(tmp_path: Path) -> None:
    """With the OS environment available to the expander, the tracked render still writes no value."""
    inv = _write_inventory(
        tmp_path,
        [
            {
                "key": "s",
                "transport": "http",
                "url": "http://${HOST:-h.example}/mcp",
                "headers": {"Authorization": "Bearer ${TOKEN}"},
            }
        ],
    )
    # Tracked mode passes no explicit context and consults no OS variable, so
    # nothing is resolvable and every placeholder survives (as {env:NAME}).
    tracked = gen.generate_for_client("opencode", inventory=gen.load_inventory(inv), context={}, allow_os_environ=False)
    entry = tracked["mcp"]["servers"]["s"]
    assert entry["url"] == "http://{env:HOST}/mcp"
    assert entry["headers"] == {"Authorization": "Bearer {env:TOKEN}"}
    assert "sk-SECRET" not in json.dumps(tracked) and "internal.example" not in json.dumps(tracked)
    # a LIVE per-node render (an explicit context, as --set supplies) expands, as every other client does
    context = {"TOKEN": "sk-SECRET-secret", "HOST": "internal.example"}
    live = gen.generate_for_client("opencode", inventory=gen.load_inventory(inv), context=context, allow_os_environ=True)
    assert live["mcp"]["servers"]["s"]["headers"] == {"Authorization": "Bearer sk-SECRET-secret"}


def test_opencode_v2_names_a_dropped_inline_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """V2 has no `${VAR:-default}`; the default is dropped and its NAME is announced on stderr."""
    dropped: list[str] = []
    out = gen._v2_placeholders(["x", "${A}", "${B:-http://localhost:8000}", "${C:-${D}}", "$HOME"], dropped)
    assert out == ["x", "{env:A}", "{env:B}", "{env:C}", "$HOME"]
    assert sorted(dropped) == ["B", "C"]  # the nested `${D}` was C's default, not a default of its own
    assert gen._v2_placeholders({"k": "${E}"}, []) == {"k": "{env:E}"}

    inv = _write_inventory(
        tmp_path,
        [{"key": "s", "transport": "stdio", "command": "npx", "args": ["--apiUrl", "${SUPABASE_REST_URL:-http://localhost:8000}"]}],
    )
    rendered = gen.generate_for_client("opencode", inventory=gen.load_inventory(inv), context={}, allow_os_environ=False)
    assert rendered["mcp"]["servers"]["s"]["command"][-1] == "{env:SUPABASE_REST_URL}"
    assert "'s' carried ${VAR:-default} for SUPABASE_REST_URL" in capsys.readouterr().err


def test_client_transport_and_client_url_apply_to_that_client_only(tmp_path: Path) -> None:
    """One harness declares the transport it can speak; every other client sees the entry unchanged."""
    inv = _write_inventory(
        tmp_path,
        [
            {
                "key": "a0",
                "transport": "sse",
                "endpoint": "local",
                "endpoint_prefix": "a0",
                "client_transport": {"opencode": "http"},
                "client_url": {
                    "opencode": {
                        "local": "http://localhost:8081/mcp/t-${T}/http",
                        "fleet": "http://${TS}:8081/mcp/t-${T}/http",
                    }
                },
            }
        ],
        a0_local_url="http://localhost:8081/mcp/t-${T}/sse",
        a0_fleet_url="http://${TS}:8081/mcp/t-${T}/sse",
    )
    inventory = gen.load_inventory(inv)
    v2 = gen.generate_for_client("opencode", inventory=inventory, context={}, allow_os_environ=False)["mcp"]["servers"]["a0"]
    assert v2 == {"type": "remote", "url": "http://{env:TS}:8081/mcp/t-{env:T}/http", "oauth": False}
    local = gen.generate_for_client("opencode", inventory=inventory, endpoint="local", context={}, allow_os_environ=False)
    assert local["mcp"]["servers"]["a0"]["url"] == "http://localhost:8081/mcp/t-{env:T}/http"
    claude = gen.generate_for_client("claude", inventory=inventory, context={}, allow_os_environ=False)["mcpServers"]["a0"]
    assert claude["type"] == "sse" and claude["url"].endswith("/sse")
    # a string form of client_url applies at both endpoints
    inv2 = _write_inventory(tmp_path, [{"key": "x", "transport": "http", "url": "http://h/sse", "client_url": {"opencode": "http://h/mcp"}}])
    assert gen.generate_for_client("opencode", inventory=gen.load_inventory(inv2), context={}, allow_os_environ=False)["mcp"]["servers"]["x"]["url"] == "http://h/mcp"


def test_opencode_v2_refuses_a_transport_it_cannot_render(tmp_path: Path) -> None:
    """Fail closed: an unrenderable entry is an error, never a silently missing server."""
    inv = _write_inventory(tmp_path, [{"key": "weird", "transport": "websocket", "url": "ws://h"}])
    with pytest.raises(gen.MCPConfigError, match="weird.*websocket"):
        gen.generate_for_client("opencode", inventory=gen.load_inventory(inv), context={}, allow_os_environ=False)


def test_opencode_v1_flag_keeps_the_mcp_servers_shape_and_skips_the_overrides(sample_inventory: Path) -> None:
    """`opencode_v1=True` is the OLD output: `mcpServers`, `${VAR}`, SSE entries live, no overrides."""
    inventory = gen.load_inventory(sample_inventory)
    out = gen.generate_for_client("opencode", inventory=inventory, context={}, allow_os_environ=False, opencode_v1=True)
    assert list(out) == ["mcpServers"]
    cipher = out["mcpServers"]["pmoves-cipher"]
    assert cipher["type"] == "sse" and cipher["url"] == "http://${TS_Z890}:8105/api/mcp/sse"
    assert "disabled" not in cipher and "oauth" not in cipher
    nats = out["mcpServers"]["pmoves-nats-fleet"]
    assert nats["command"] == "uv" and nats["args"] == ["run", "nats_mcp.server"] and nats["env"] == {"NATS_URL": "${NATS_URL}"}
    assert gen.OPENCODE_V1_OUTPUT == gen.PROJECT_ROOT / ".opencode" / "config.json"
    with pytest.raises(gen.MCPConfigError, match="opencode-v1 applies to the opencode client"):
        gen.generate_for_client("claude", inventory=inventory, context={}, opencode_v1=True)


def test_cli_opencode_v1_and_its_guard(sample_inventory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The flag selects the V1 file; refused for any other client instead of no-op'ing."""
    v1 = tmp_path / "rendered.json"
    common = ["--inventory", str(sample_inventory), "--keep-placeholders", "--no-merge", "--output", str(v1)]
    code = gen.main(["--client", "opencode", "--opencode-v1", *common])
    assert code == 0 and list(json.loads(v1.read_text(encoding="utf-8"))) == ["mcpServers"]
    code = gen.main(["--client", "opencode", *common])
    assert code == 0 and list(json.loads(v1.read_text(encoding="utf-8"))) == ["mcp"]
    # the V1 default destination is the V1 file, never the V2 one
    assert gen.OPENCODE_V1_OUTPUT.name == "config.json" and gen.DEFAULT_OUTPUTS["opencode"].name == "opencode.jsonc"
    code = gen.main(["--client", "claude", "--opencode-v1", *common])
    assert code == 2


def test_write_client_config_merges_v2_servers_and_keeps_sibling_sections(tmp_path: Path, sample_inventory: Path) -> None:
    """The V2 file carries providers / model beside `mcp`; a regeneration replaces `mcp.servers` only."""
    output = tmp_path / ".opencode" / "opencode.jsonc"
    output.parent.mkdir(parents=True)
    existing = {
        "$schema": "https://opencode.ai/config.json",
        "model": "ollama/x:1",
        "providers": {"tensorzero": {"package": "@opencode/ai/providers/openai-compatible"}},
        "mcp": {
            "timeout": {"startup": 45000},
            "servers": {
                "pmoves-cipher": {"type": "remote", "url": "http://old"},
                "hand-entry": {"type": "local", "command": ["keep", "me"]},
            },
        },
    }
    output.write_text(json.dumps(existing), encoding="utf-8")
    written = gen.write_client_config(
        "opencode", output, inventory=gen.load_inventory(sample_inventory), context={}, allow_os_environ=False
    )
    data = json.loads(written.read_text(encoding="utf-8"))
    assert data["$schema"].endswith("config.json") and data["model"] == "ollama/x:1"
    assert data["providers"]["tensorzero"]["package"].endswith("openai-compatible")
    assert data["mcp"]["timeout"] == {"startup": 45000}
    assert data["mcp"]["servers"]["pmoves-cipher"]["url"] == "http://{env:TS_Z890}:8105/api/mcp/sse"
    assert data["mcp"]["servers"]["hand-entry"]["command"] == ["keep", "me"]  # merge keeps what it did not write
    assert "mcpServers" not in data


def test_deep_merge_replaces_a_v2_command_array_instead_of_splicing() -> None:
    """Two invocations must not be concatenated: `command` replaces, like `args`."""
    base = {"mcp": {"servers": {"s": {"command": ["uv", "--directory", "./a", "run"]}}}}
    overlay = {"mcp": {"servers": {"s": {"command": ["uv", "--directory", "./b", "run", "x"]}}}}
    merged = gen._deep_merge(base, overlay)
    assert merged["mcp"]["servers"]["s"]["command"] == ["uv", "--directory", "./b", "run", "x"]


def test_tracked_opencode_jsonc_matches_the_generator() -> None:
    """Drift gate: the committed `mcp` block IS the generator's V2 render of the real inventory."""
    tracked = gen.PROJECT_ROOT / ".opencode" / "opencode.jsonc"
    data = json.loads(tracked.read_text(encoding="utf-8"))  # strict JSON on purpose: the generator round-trips it
    rendered = gen.generate_for_client("opencode", context={}, allow_os_environ=False)
    assert data["mcp"] == rendered["mcp"]
    assert "${" not in tracked.read_text(encoding="utf-8")
    for required in ("pmoves-cipher-local", "pmoves-nats-fleet", "agent-zero", "pmoves-hirag-mcp"):
        assert required in data["mcp"]["servers"], required
    assert data["mcp"]["servers"]["agent-zero"]["url"].endswith("/http")


def test_opencode_v2_disables_what_would_spawn_a_process_needing_env() -> None:
    """Safe by default: no npx / uvx / node / docker is started by a bare V2 session.

    OpenCode V2 has no roster normalizer: an unresolved `{env:NAME}` becomes an
    empty string, so an ENABLED entry that needs a launcher variable would start
    an unauthenticated process in every session. Those are `disabled_clients:
    ["opencode"]` in the inventory; the four PMOVES dependencies stay enabled;
    every other client's roster is untouched.
    """
    inventory = gen.load_inventory()
    v2 = gen.generate_for_client("opencode", inventory=inventory, context={}, allow_os_environ=False)["mcp"]["servers"]
    enabled = {name for name, entry in v2.items() if not entry.get("disabled")}
    assert {"pmoves-cipher-local", "pmoves-nats-fleet", "agent-zero", "pmoves-hirag-mcp"} <= enabled
    for name, entry in v2.items():
        if entry.get("type") == "local" and entry["command"][0] in ("npx", "uvx", "node", "docker"):
            assert entry.get("disabled") is True, name
    claude = gen.generate_for_client("claude", inventory=inventory, context={}, allow_os_environ=False)["mcpServers"]
    assert not [name for name, entry in claude.items() if entry.get("disabled")]
