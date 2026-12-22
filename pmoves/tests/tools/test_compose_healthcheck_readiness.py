"""The compose healthcheck of ``shape-attestation-bridge`` must test READINESS.

WHY THIS FILE EXISTS
--------------------
The first wiring of the service (PR #3650, slice A) carried

    test: ["CMD", "python3", "-c", "import os; exit(0 if os.path.exists('/proc/1/cmdline') else 1)"]

which is true for as long as PID 1 exists -- that is, for as long as there is a
container to probe at all. It reported ``healthy`` with the broker gone, the
subscription never established, or the process wedged: the
``green-healthz-dead-deps`` trap (``pmoves/docs/danger-room/anti-patterns.md``),
whose harvest is "probes that can fail -- client round-trip ..., per-dependency
status in the body".

The bridge is a NATS subscriber with no HTTP surface of its own, so the fix
follows the sibling workers (``persona-thirdref``, ``session-context-worker``):
the service exposes a loopback ``/healthz`` that answers 200 only while NATS is
connected AND subscribed, and compose probes it with ``urllib``. This file pins
the compose half of that contract, in BOTH compose patterns the service is
brought up through -- the monolith (``make up-workers``) and the generated
workers overlay (``make overlay-up-workers``) -- because the first wiring
declared it in the monolith only, which put the split overlays out of sync
(``compose-split-drift-check``: core drifted 53 lines, the ungrouped service
being added to core by default).

Hermetic: no network, no docker, no NATS. It reads the compose files and the
service source in this repo.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from pmoves.tools.compose_hardening_ratchet import load_services

REPO_ROOT = Path(__file__).resolve().parents[3]
PMOVES = REPO_ROOT / "pmoves"
MONOLITH = PMOVES / "docker-compose.yml"
WORKERS_OVERLAY = PMOVES / "docker-compose.workers.yml"
SPLIT_SCRIPT = PMOVES / "scripts" / "split_compose.py"
SERVICE_SOURCE = PMOVES / "services" / "shape-attestation-bridge" / "main.py"

SERVICE = "shape-attestation-bridge"

# Probes that ask only whether something EXISTS. Each is true whenever there is
# a container left to probe, so none of them can report a dead dependency.
EXISTENCE_PROBE_MARKERS = ("/proc/", "os.kill(", "kill -0")

# The generator strips security_opt from the split overlays (Compose v2 appends
# list items on merge, so a duplicate would be rejected). Everything else in a
# service block must be identical between the source and its overlay.
GENERATOR_STRIPS = {"security_opt"}


def _service_port_default() -> int:
    """Read ``HEALTH_PORT``'s default out of the service source.

    Compose hardcodes the probe URL, so the two have to agree; reading the
    constant rather than repeating ``8127`` keeps this test honest if the port
    is ever moved.
    """
    match = re.search(
        r'HEALTH_PORT\s*=\s*int\(os\.environ\.get\(\s*"HEALTH_PORT",\s*"(\d+)"', SERVICE_SOURCE.read_text(encoding="utf-8")
    )
    assert match, "HEALTH_PORT default not found in the bridge source"
    return int(match.group(1))


def _healthcheck_test(body: dict) -> str:
    """Return the healthcheck's ``test`` as one string, whatever list shape it uses."""
    healthcheck = body.get("healthcheck") or {}
    test = healthcheck.get("test")
    if isinstance(test, str):
        return test
    return " ".join(str(part) for part in (test or []))


def _split_groups() -> dict:
    """Load ``scripts/split_compose.py`` and return its ``SERVICE_GROUPS`` mapping."""
    spec = importlib.util.spec_from_file_location("split_compose_under_test", SPLIT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.SERVICE_GROUPS


@pytest.mark.parametrize("compose_file", [MONOLITH, WORKERS_OVERLAY], ids=lambda p: p.name)
def test_bridge_is_declared_in_both_compose_patterns(compose_file: Path) -> None:
    """Monolith AND workers overlay declare the bridge: neither bring-up road may lack it."""
    assert SERVICE in load_services(compose_file)


@pytest.mark.parametrize("compose_file", [MONOLITH, WORKERS_OVERLAY], ids=lambda p: p.name)
def test_bridge_healthcheck_probes_healthz_on_the_service_port(compose_file: Path) -> None:
    """The probe is a GET of ``/healthz`` on the port the service actually listens on."""
    test = _healthcheck_test(load_services(compose_file)[SERVICE])
    assert f"http://localhost:{_service_port_default()}/healthz" in test
    # urlopen raises on any non-2xx, so the service's 503 (NATS down) fails the probe.
    assert "urlopen" in test


@pytest.mark.parametrize("compose_file", [MONOLITH, WORKERS_OVERLAY], ids=lambda p: p.name)
def test_bridge_healthcheck_is_not_an_existence_probe(compose_file: Path) -> None:
    """No PID-1 / kill -0 shape: a probe that cannot fail cannot report readiness."""
    test = _healthcheck_test(load_services(compose_file)[SERVICE])
    for marker in EXISTENCE_PROBE_MARKERS:
        assert marker not in test, f"existence-only probe in {compose_file.name}: {test!r}"


def test_bridge_block_matches_between_monolith_and_workers_overlay() -> None:
    """The overlay carries the same block the monolith does (parity the split depends on)."""
    monolith = {k: v for k, v in load_services(MONOLITH)[SERVICE].items() if k not in GENERATOR_STRIPS}
    overlay = {k: v for k, v in load_services(WORKERS_OVERLAY)[SERVICE].items() if k not in GENERATOR_STRIPS}
    assert overlay == monolith


def test_bridge_block_is_a_hardened_worker_on_the_bus_networks() -> None:
    """Same tier and networks as its upstream spark-shape-worker: the overlay anchor applies."""
    body = load_services(WORKERS_OVERLAY)[SERVICE]
    assert "pmoves_bus" in (body.get("networks") or [])
    assert "pmoves_app" in (body.get("networks") or [])
    assert "workers" in (body.get("profiles") or [])
    assert body.get("depends_on", {}).get("nats", {}).get("condition") == "service_healthy"
    # The anchor the workers overlay defines (env_file + cap_drop) is what the
    # block merges; load_services resolves `<<`, so its keys are visible here.
    assert "ALL" in (body.get("cap_drop") or [])


def test_split_compose_groups_the_bridge_with_the_workers() -> None:
    """The generator must emit the bridge into the workers overlay, not into core.

    An ungrouped service is added to ``core`` by default, which is what put the
    split overlays out of sync on the first wiring.
    """
    groups = _split_groups()
    assert groups["workers"].count(SERVICE) == 1
    for group, members in groups.items():
        if group != "workers":
            assert SERVICE not in members, f"{SERVICE} is also grouped under {group}"
