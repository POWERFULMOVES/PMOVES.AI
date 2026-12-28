"""The nats-echo image must not carry a NATS credential.

Companion to ``pmoves/tests/tools/test_no_hardcoded_nats_credentials.py``.
That guard walks five globs (py / yaml / yml / sh / example). A ``Dockerfile``
matches none of them, so a credential baked into an ``ENV`` layer was invisible
to it. This module closes that hole for this service only.

Failure messages carry line numbers, never the matched text.
"""

import re
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
DOCKERFILE = SERVICE / "Dockerfile"
ENTRYPOINT = SERVICE / "nats_echo.py"

# Same shape the fleet-wide guard uses: userinfo inside a nats:// URL.
URL_CREDENTIAL = re.compile(r"nats://[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+@")


def _lines(path: Path) -> list:
    return path.read_text(encoding="utf-8").splitlines()


def _credential_lines(path: Path) -> list:
    return [n for n, line in enumerate(_lines(path), 1) if URL_CREDENTIAL.search(line)]


def test_dockerfile_has_no_credential_shaped_nats_url():
    hits = _credential_lines(DOCKERFILE)
    if hits:
        raise AssertionError(
            f"credential-shaped NATS URL in the Dockerfile at line(s) {hits}"
        )


def test_dockerfile_does_not_bake_nats_url_into_the_image():
    """NATS_URL must arrive from the run-time environment, not an ENV/ARG default."""
    baked = [
        n
        for n, line in enumerate(_lines(DOCKERFILE), 1)
        if line.strip().upper().startswith(("ENV ", "ARG "))
        and re.search(r"\bNATS_URL\b", line)
    ]
    if baked:
        raise AssertionError(
            f"Dockerfile sets NATS_URL at build time on line(s) {baked}"
        )


def test_entrypoint_reads_nats_url_from_environment():
    hits = _credential_lines(ENTRYPOINT)
    if hits:
        raise AssertionError(
            f"credential-shaped NATS URL in nats_echo.py at line(s) {hits}"
        )
    if 'os.environ.get("NATS_URL"' not in ENTRYPOINT.read_text(encoding="utf-8"):
        raise AssertionError(
            "nats_echo.py must read NATS_URL from the environment at run time"
        )


def test_entrypoint_fallback_url_carries_no_credential():
    """With NATS_URL unset the script falls back to an unauthenticated URL."""
    src = ENTRYPOINT.read_text(encoding="utf-8")
    m = re.search(r'os\.environ\.get\("NATS_URL",\s*"([^"]*)"\)', src)
    if not m:
        raise AssertionError("expected a literal fallback for NATS_URL in nats_echo.py")
    if URL_CREDENTIAL.search(m.group(1)):
        raise AssertionError(
            "the NATS_URL fallback in nats_echo.py embeds a credential"
        )


def test_dockerfile_runs_the_service_as_non_root():
    m = re.search(
        r"^USER\s+(\S+)", DOCKERFILE.read_text(encoding="utf-8"), re.MULTILINE
    )
    if not m:
        raise AssertionError("Dockerfile must switch to a non-root USER")
    if m.group(1) in ("root", "0", "0:0"):
        raise AssertionError(f"Dockerfile runs as {m.group(1)}")
