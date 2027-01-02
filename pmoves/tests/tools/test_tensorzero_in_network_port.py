"""In-network TensorZero defaults must use the CONTAINER port (3000).

WHY THIS EXISTS
---------------
`tensorzero-gateway` listens on 3000 inside the container. Compose publishes it
as `${TENSORZERO_BIND:-127.0.0.1}:${TENSORZERO_PORT:-3030}:3000`, so 3030 exists
only on the HOST. A URL that combines a container DNS name with the host port --
`http://tensorzero-gateway:3030`, `http://tensorzero:3030` -- can never work from
any caller: on the docker network nothing listens on 3030, and on the host the
container name does not resolve.

Measured on B850 (2026-12-21): `pmoves-botz-mcp-bridge` was unhealthy with 300 of
its last 300 log lines failing against `tensorzero-gateway:3030`, while an
in-container probe of `tensorzero-gateway:3000` returned 200.

Host-side callers legitimately use `localhost:3030` / `host.docker.internal:3030`
and are NOT flagged: the defect is specifically "container name + host port".

The scan matches URL *literals* (preceded by a quote, `=`, or a shell `:-`
default) so that prose describing a discovery fallback is not mistaken for a
default value. It also covers:

* n8n workflow JSON (`pmoves/n8n-workflows/`): n8n runs on the docker network,
  so its HTTP-node URLs are in-network callers.
* service-registry fallbacks: `get_service_url_sync("tensorzero",
  default_port=N)` falls through to `http://{slug}:{default_port}` (Docker DNS),
  so `default_port` is an in-network port and must be the container port.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from urllib.parse import urlparse

PMOVES_DIR = Path(__file__).resolve().parents[2]

# Container DNS name + host port, as a value (not prose). The URL may follow a
# quote, `=`, `:` / `:-` (YAML key, shell default), whitespace (unquoted YAML
# value), or start the line. An opening paren is deliberately NOT a value
# boundary, so prose like "fallback (http://tensorzero:3030)" stays unflagged.
BAD_URL = re.compile(r"""(?:^|[\s"'=:]|:-)https?://tensorzero(?:-gateway)?:3030\b""")

# Registry DNS fallback built with the host port.
BAD_FALLBACK = re.compile(
    r"""get_service_url\w*\(\s*["']tensorzero["']\s*,\s*default_port\s*=\s*3030\b"""
)

# supabase/migrations is deliberately excluded: an applied migration must not be
# edited; a stale catalog row is corrected by a NEW migration.
SCAN_ROOTS = ("services", "tools", "n8n-workflows", "configs")
SCAN_SUFFIXES = {".py", ".yaml", ".yml", ".sh", ".toml", ".json"}
SKIP_PARTS = {"node_modules", "__pycache__", ".venv", "venv"}


def _scan_files():
    for root in SCAN_ROOTS:
        for path in sorted((PMOVES_DIR / root).rglob("*")):
            if not path.is_file() or path.suffix not in SCAN_SUFFIXES:
                continue
            if SKIP_PARTS.intersection(path.parts):
                continue
            yield path


def _offenders():
    found = []
    for path in _scan_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if BAD_URL.search(line) or BAD_FALLBACK.search(line):
                found.append(f"{path.relative_to(PMOVES_DIR)}:{lineno}: {line.strip()}")
    return found


def test_scan_actually_covers_files():
    """Guard the guard: an empty scan would pass vacuously."""
    files = list(_scan_files())
    assert len(files) > 100, f"scan found only {len(files)} files -- roots moved?"
    rels = {str(p.relative_to(PMOVES_DIR)) for p in files}
    assert "tools/credential_setup.py" in rels
    assert "services/botz-gateway/main.py" in rels
    assert "n8n-workflows/voice-shared-functions.json" in rels
    assert "services/flute-gateway/flute_pipecat/config.py" in rels
    assert "configs/skill-pairings.yaml" in rels
    assert not any(r.startswith("supabase/") for r in rels)


def test_pattern_discriminates_host_from_container_port():
    assert BAD_URL.search('os.getenv("TENSORZERO_URL", "http://tensorzero:3030")')
    assert BAD_URL.search("TENSORZERO_URL=http://tensorzero-gateway:3030")
    assert BAD_URL.search("${TENSORZERO_BASE_URL:-http://tensorzero-gateway:3030}/healthz")
    # Container port: correct.
    assert not BAD_URL.search('"http://tensorzero-gateway:3000"')
    # Host-side callers on the published port: correct.
    assert not BAD_URL.search('"http://localhost:3030"')
    assert not BAD_URL.search("TENSORZERO_URL=http://host.docker.internal:3030")
    # Prose describing a discovery fallback is not a default value.
    assert not BAD_URL.search("3. Docker DNS fallback (http://tensorzero:3030)")
    # Unquoted YAML values / keys.
    assert BAD_URL.search("    url: http://tensorzero-gateway:3030")
    assert BAD_URL.search("TENSORZERO_URL: http://tensorzero:3030/v1")
    assert BAD_URL.search("http://tensorzero-gateway:3030/healthz")
    assert not BAD_URL.search("    url: http://tensorzero-gateway:3000")
    assert not BAD_URL.search("    url: http://localhost:3030")
    # n8n HTTP-node URL (in-network caller).
    assert BAD_URL.search('"url": "http://tensorzero-gateway:3030/v1/chat/completions",')
    # Registry fallback: default_port feeds http://{slug}:{port} (Docker DNS).
    assert BAD_FALLBACK.search('get_service_url_sync("tensorzero", default_port=3030)')
    assert not BAD_FALLBACK.search('get_service_url_sync("tensorzero", default_port=3000)')
    assert not BAD_FALLBACK.search('get_service_url_sync("tensorzero-ui", default_port=3030)')


def test_no_in_network_tensorzero_url_uses_host_port():
    offenders = _offenders()
    assert not offenders, (
        "In-network TensorZero URL uses host port 3030 (container listens on 3000):\n  "
        + "\n  ".join(offenders)
    )


def test_credential_setup_branded_default_uses_container_port():
    """Behavioural: the wizard's generated tier file carries a working URL."""
    spec = importlib.util.spec_from_file_location(
        "credential_setup_under_test", PMOVES_DIR / "tools" / "credential_setup.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    parsed = urlparse(mod.BRANDED_DEFAULTS["TENSORZERO_URL"])
    assert parsed.hostname == "tensorzero-gateway"
    assert parsed.port == 3000


def test_vllm_compose_override_maps_to_container_port():
    """Behavioural: the generated override publishes host:3000, never host:3030.

    `generate_docker_compose_override` writes a compose `ports:` entry
    `"<host>:<container>"`. The container side must be the gateway's listen
    port (3000); `:3030` there maps the host port onto nothing.
    """
    spec = importlib.util.spec_from_file_location(
        "vllm_tz_under_test",
        PMOVES_DIR / "services" / "vllm_orchestrator" / "tensorzero.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for host_port in (3030, 4040):
        out = mod.generate_docker_compose_override([], tensorzero_port=host_port)
        ports = re.findall(r'^\s*-\s*"(\d+):(\d+)"', out, re.MULTILINE)
        assert ports, out
        assert ports[0] == (str(host_port), "3000"), out
