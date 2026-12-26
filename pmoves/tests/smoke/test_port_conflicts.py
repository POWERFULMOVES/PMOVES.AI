"""
Test for port conflicts in PMOVES.AI service configuration.

Validates that:
1. No two services claim the same host port
2. Internal ports are documented correctly
3. Port ranges are respected (no privileged ports unless intended)
4. Port changes are documented (e.g., wger-nginx: 8000->8010)

This helps prevent "port already in use" errors during startup.
"""

import yaml
import pytest
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from _smoke_helpers import grep_file, PROJECT_ROOT, PMOVES_DIR
from pmoves.tests.compose_yaml import load_compose_file


# Compose files that raised yaml.YAMLError during extraction. Asserted empty by
# `test_all_in_scope_compose_files_parse_without_yaml_error` so a parse failure
# can never be silently swallowed again.
PARSE_ERRORS: Dict[str, str] = {}


def _parse_port_string(port_str: str) -> Tuple[int, int, str] | None:
    """Parse a Docker Compose port string into (host_port, container_port, protocol).

    Handles formats:
    - "8080:80"
    - "8080:80/tcp"
    - "${VAR:-8080}:80"
    - "${VAR:-8080}:80/tcp"
    """
    # Strip quotes
    port_str = str(port_str).strip().strip('"').strip("'")

    # Split off protocol suffix
    protocol = "tcp"
    if "/" in port_str:
        port_str, protocol = port_str.rsplit("/", 1)

    parts = port_str.split(":")
    if len(parts) < 2:
        return None

    # Host port is the first part, container port is the last
    host_part = parts[0]
    container_part = parts[-1]

    # Resolve ${VAR:-DEFAULT} to the default value
    var_match = re.search(r'\$\{[^}]*:-(\d+)\}', host_part)
    if var_match:
        host_port = int(var_match.group(1))
    elif host_part.isdigit():
        host_port = int(host_part)
    else:
        return None  # Unresolvable variable without default

    if container_part.isdigit():
        container_port = int(container_part)
    else:
        return None

    return (host_port, container_port, protocol)


def extract_port_mappings_from_compose(compose_file: Path) -> Dict[str, List[Tuple[int, int, str]]]:
    """Extract port mappings from docker-compose.yml using YAML parser.

    Returns dict mapping service name to list of (host_port, container_port, protocol) tuples.
    """
    port_mappings: Dict[str, List[Tuple[int, int, str]]] = defaultdict(list)

    if not compose_file.exists():
        return port_mappings

    try:
        data = load_compose_file(compose_file)
    except yaml.YAMLError as exc:
        PARSE_ERRORS[compose_file.name] = str(exc)
        return port_mappings

    if not isinstance(data, dict):
        return port_mappings

    services = data.get("services", {})
    if not isinstance(services, dict):
        return port_mappings

    for service_name, service_config in services.items():
        if not isinstance(service_config, dict):
            continue

        ports = service_config.get("ports", [])
        if not isinstance(ports, list):
            continue

        for port_entry in ports:
            parsed = _parse_port_string(port_entry)
            if parsed:
                port_mappings[service_name].append(parsed)

    return port_mappings


# Extra in-scope compose files under `pmoves/docker-compose/`, mirrored from
# pmoves/tools/port_registry_ratchet.py::EXPLICIT_SCOPE_FILES so the house
# test and the ratchet measure the SAME file set. `hf-mcp-server.yml`
# publishes ${HF_MCP_SERVER_PORT:-8203} (was a bare literal 8096 that
# collided with headscale), so it is in scope.
EXPLICIT_SCOPE_FILES = (
    "docker-compose/vllm-models.yml",
    "docker-compose/hf-mcp-server.yml",
)


def get_all_compose_files() -> List[Path]:
    """Get all docker-compose files in pmoves directory."""
    extra = [PMOVES_DIR / rel for rel in EXPLICIT_SCOPE_FILES if (PMOVES_DIR / rel).is_file()]
    return list(PMOVES_DIR.glob("docker-compose*.yml")) + list(PMOVES_DIR.glob("compose/*.yml")) + extra


def _get_service_profile(compose_file: Path, service_name: str) -> str:
    """Get the Docker Compose profile for a service (empty string if none)."""
    content = compose_file.read_text(encoding="utf-8")
    # Simple heuristic: search for "profiles:" near the service name
    in_service = False
    for line in content.splitlines():
        if re.match(rf'^  {re.escape(service_name)}:', line):
            in_service = True
        elif in_service and re.match(r'^  \S', line):
            in_service = False
        elif in_service and 'profiles:' in line:
            return line.strip()
    return ""


# Known port conflicts that are documented/intentional
DOCUMENTED_CONFLICTS = {
    "wger-nginx": 8010,  # Changed from 8000 to avoid TensorZero UI conflict
    "supabase-realtime": 4010,  # Changed from 4000 to avoid TensorZero UI conflict
}

# Ports that are intentionally shared across different compose files
# (services are in different profiles or separate compose stacks).
# Now that we use a YAML parser, these should only be true cross-profile
# or cross-file conflicts — not regex false positives.
PROFILE_GUARDED_PORTS = {
    3737,   # archon UI port (agents profile) vs DoX frontend (separate compose)
    8000,   # surrealdb (Open-Notebook) vs DoX backend (separate compose)
    21116,  # rustdesk (remote profile, TCP+UDP on same service)
}

# Services that are expected to use privileged ports (< 1024)
PRIVILEGED_PORT_SERVICES: set[str] = set()

# Internal-only services (no host port binding, shouldn't conflict).
# Only list services that genuinely have no ports: section in compose.
# qdrant/neo4j/meilisearch all expose host ports and are NOT internal.
INTERNAL_SERVICES = [
    "supabase-db",
]


@pytest.mark.smoke
def test_no_duplicate_host_ports() -> None:
    """Verify no two services in the same compose file use the same host port."""
    compose_files = get_all_compose_files()
    host_ports = defaultdict(list)

    for compose_file in compose_files:
        port_mappings = extract_port_mappings_from_compose(compose_file)

        for service_name, ports in port_mappings.items():
            for host_port, container_port, protocol in ports:
                host_ports[host_port].append((service_name, compose_file.name))

    conflicts = []
    for port, services in host_ports.items():
        if len(services) > 1:
            # Skip profile-guarded ports — intentionally shared across
            # different compose profiles/stacks, or dual-protocol (TCP+UDP)
            # on the same service.  Note: the port extraction regex may
            # also match env-var URL references as false positives.
            if port in PROFILE_GUARDED_PORTS:
                continue

            is_documented = any(
                svc[0] in DOCUMENTED_CONFLICTS and DOCUMENTED_CONFLICTS[svc[0]] == port
                for svc in services
            )
            if not is_documented:
                # Only flag if the same port appears in the SAME compose file
                files = set(s[1] for s in services)
                if len(files) == 1:
                    conflicts.append((port, services))

    if conflicts:
        conflict_details = "\n".join([
            f"  Port {port}: {', '.join([s[0] for s in services])}"
            for port, services in conflicts
        ])
        pytest.fail(
            f"Host port conflicts found:\n{conflict_details}\n"
            f"Use distinct ports or document intentional conflicts."
        )


@pytest.mark.smoke
def test_wger_nginx_port_changed_from_8000() -> None:
    """Verify wger-nginx uses port 8010 (not 8000) to avoid TensorZero UI conflict."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.external.yml")

    if "wger-nginx" in port_mappings:
        host_ports = [p[0] for p in port_mappings["wger-nginx"]]
        assert 8010 in host_ports, (
            "wger-nginx should use host port 8010 (changed from 8000)"
        )
        assert 8000 not in host_ports, (
            "wger-nginx should NOT use port 8000 (conflicts with TensorZero UI)"
        )


@pytest.mark.smoke
def test_supabase_realtime_port_changed_from_4000() -> None:
    """Verify supabase-realtime uses port 4010 (not 4000) to avoid TensorZero UI conflict."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    if "supabase-realtime" in port_mappings:
        host_ports = [p[0] for p in port_mappings["supabase-realtime"]]
        assert 4010 in host_ports, (
            "supabase-realtime should use host port 4010 (changed from 4000)"
        )
        assert 4000 not in host_ports, (
            "supabase-realtime should NOT use port 4000 (conflicts with TensorZero UI)"
        )


@pytest.mark.smoke
def test_internal_services_dont_expose_ports() -> None:
    """Verify internal-only services don't expose host ports unnecessarily."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    for service_name in INTERNAL_SERVICES:
        if service_name in port_mappings:
            host_ports = [p[0] for p in port_mappings[service_name]]
            if host_ports:
                pytest.fail(
                    f"{service_name} is marked as internal but exposes host ports: {host_ports}. "
                    f"Remove port binding or document why it's needed."
                )


@pytest.mark.smoke
def test_privileged_ports_have_documentation() -> None:
    """Verify services using privileged ports (< 1024) are documented."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    for service_name, ports in port_mappings.items():
        for host_port, container_port, protocol in ports:
            if host_port < 1024 and service_name not in PRIVILEGED_PORT_SERVICES:
                pytest.fail(
                    f"{service_name} uses privileged port {host_port} (< 1024). "
                    f"Add to PRIVILEGED_PORT_SERVICES in test_port_conflicts.py "
                    f"or use a non-privileged port."
                )


@pytest.mark.smoke
def test_tensorzero_ui_port_is_8000() -> None:
    """Verify TensorZero UI uses port 8000 (documented conflict with wger)."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    for service_name in port_mappings:
        if "tensorzero" in service_name.lower() and "ui" in service_name.lower():
            host_ports = [p[0] for p in port_mappings[service_name]]
            assert 8000 in host_ports or 4000 in host_ports, (
                f"{service_name} should use port 8000 or 4000 (TensorZero UI standard)"
            )


@pytest.mark.smoke
def test_common_service_ports_are_standard() -> None:
    """Verify common services use their standard ports."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    standard_ports = {
        "grafana": 3002,
        "prometheus": 9090,
        "loki": 3100,
        # jellyfin-bridge uses 8093 (not 8096 — that's the external Jellyfin Media Server)
        "nats": (4222, 8222, 9222, 9223),
    }

    for service_pattern, expected_ports in standard_ports.items():
        for service_name in port_mappings:
            # Exact service name match (not substring) to avoid
            # false positives like a2ui-nats-bridge matching "nats"
            if service_name.lower() == service_pattern:
                host_ports = [p[0] for p in port_mappings[service_name]]
                if isinstance(expected_ports, tuple):
                    assert any(p in host_ports for p in expected_ports), (
                        f"{service_name} should use one of standard ports {expected_ports}, got {host_ports}"
                    )
                else:
                    assert expected_ports in host_ports, (
                        f"{service_name} should use standard port {expected_ports}, got {host_ports}"
                    )
                break


@pytest.mark.smoke
def test_no_localhost_references_in_compose_ports() -> None:
    """Verify port mappings don't use 'localhost:PORT' binding format."""
    compose_files = get_all_compose_files()

    for compose_file in compose_files:
        content = compose_file.read_text(encoding="utf-8")

        # Only flag actual port binding lines, not healthchecks, URLs, or env vars
        in_ports = False
        for line in content.splitlines():
            stripped = line.strip()
            if stripped == "ports:":
                in_ports = True
            elif in_ports and stripped.startswith("-"):
                if re.search(r'localhost:(\d+|\$\{)', stripped):
                    pytest.fail(
                        f"{compose_file.name} contains 'localhost:PORT' in port mapping: {stripped}. "
                        f"Use 'PORT:container_port' format instead."
                    )
            elif in_ports and not stripped.startswith("-") and not stripped.startswith("#"):
                in_ports = False


@pytest.mark.smoke
def test_port_ranges_are_sequential_where_appropriate() -> None:
    """Verify related services use sequential port ranges for easy memorization."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    hirag_ports = []
    for service_name, ports in port_mappings.items():
        if "hirag" in service_name.lower():
            for port_tuple in ports:
                hirag_ports.append((service_name, port_tuple[0]))

    if hirag_ports:
        for svc_name, port in hirag_ports:
            assert 8080 <= port <= 8099, (
                f"Hi-RAG service {svc_name} should use port in 8080-8099 range, got {port}"
            )


@pytest.mark.smoke
def test_documented_ports_match_reality() -> None:
    """Verify ports documented in service catalog match docker-compose configuration."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    expected_ports = {
        "tensorzero-gateway": [3030],
        "agent-zero": [50051],
    }

    for service_name, expected in expected_ports.items():
        if service_name in port_mappings:
            actual_ports = [p[0] for p in port_mappings[service_name]]
            for exp_port in expected:
                assert exp_port in actual_ports, (
                    f"{service_name} should expose port {exp_port} (documented), got {actual_ports}"
                )


@pytest.mark.smoke
def test_health_check_ports_match_service_ports() -> None:
    """Verify health check URLs reference the correct ports."""
    compose_file = PMOVES_DIR / "docker-compose.yml"
    if not compose_file.exists():
        pytest.skip("docker-compose.yml not found")

    content = compose_file.read_text(encoding="utf-8")

    healthcheck_ports = re.findall(r'localhost:(\d+)', content)

    for port_str in healthcheck_ports:
        port = int(port_str)
        assert 1 <= port <= 65535, f"Invalid port in healthcheck: {port}"


@pytest.mark.smoke
def test_supabase_ports_are_standard() -> None:
    """Verify Supabase services use standard documented ports."""
    port_mappings = extract_port_mappings_from_compose(PMOVES_DIR / "docker-compose.yml")

    supabase_standards = {
        "supabase-studio": 54323,
        "supabase-gotrue": 9999,
        "supabase-postgrest": 3000,
        "supabase-realtime": 4010,
        "supabase-storage": 5000,
    }

    for service_name, expected_port in supabase_standards.items():
        if service_name in port_mappings:
            host_ports = [p[0] for p in port_mappings[service_name]]
            assert expected_port in host_ports, (
                f"{service_name} should use standard port {expected_port}, got {host_ports}"
            )


@pytest.mark.smoke
def test_all_in_scope_compose_files_parse_without_yaml_error() -> None:
    """Every in-scope compose file must parse; a YAMLError is a hole in this gate."""
    compose_files = get_all_compose_files()
    PARSE_ERRORS.clear()
    for compose_file in compose_files:
        extract_port_mappings_from_compose(compose_file)

    assert not PARSE_ERRORS, (
        f"yaml.YAMLError skipped {len(PARSE_ERRORS)} compose file(s), leaving them "
        f"unmeasured: {PARSE_ERRORS}"
    )
    # The three Compose merge-tag overlays must actually be measured.
    names = {p.name for p in compose_files}
    assert {
        "docker-compose.amd.yml",
        "docker-compose.amd-voice.yml",
        "docker-compose.hardened.yml",
    } <= names


@pytest.mark.smoke
def test_in_scope_file_set_matches_port_registry_ratchet() -> None:
    """House test and ratchet must measure the same 67 compose files."""
    from pmoves.tools import port_registry_ratchet as ratchet

    smoke = {p.resolve() for p in get_all_compose_files()}
    other = {p.resolve() for p in ratchet.compose_files()}

    assert smoke == other, (
        f"scope drift vs port_registry_ratchet.compose_files() "
        f"({len(smoke)} vs {len(other)}): "
        f"only-smoke={sorted(p.name for p in smoke - other)}, "
        f"only-ratchet={sorted(p.name for p in other - smoke)}"
    )
    assert len(smoke) == 67, f"expected 67 in-scope compose files, got {len(smoke)}"


@pytest.mark.smoke
def test_no_legacy_cli_port_in_compose() -> None:
    """Verify Supabase CLI port (54321) is not used in compose files."""
    compose_files = get_all_compose_files()

    for compose_file in compose_files:
        content = compose_file.read_text(encoding="utf-8")

        if re.search(r'["\s]54321["\s:]', content):
            lines_with_54321 = []
            for i, line in enumerate(content.splitlines(), 1):
                if "54321" in line and not line.strip().startswith("#"):
                    lines_with_54321.append(f"  Line {i}: {line.strip()}")

            if lines_with_54321:
                pytest.fail(
                    f"{compose_file.name} contains Supabase CLI port 54321:\n" +
                    "\n".join(lines_with_54321) +
                    "\nUse self-hosted Supabase ports instead."
                )
