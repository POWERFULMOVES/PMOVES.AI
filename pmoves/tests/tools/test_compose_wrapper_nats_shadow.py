"""Ratchet: the `make compose` wrapper must neutralize a shadowed NATS_URL.

Failure class (measured knuckles 2026-12-21): harness sessions export
NATS_URL with a localhost host; docker compose gives process-env precedence
over env files, so every bare ``${NATS_URL}`` interpolator in the compose
tree silently received the shadowed value (model-registry then hung in a
NATS retry loop, never bound :8110, and served the 500 health page).

The guard in the ``compose`` target pins the compose-process NATS_URL to the
env.shared value whenever a differing process value is present, and warns.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

PMOVES_DIR = Path(__file__).resolve().parents[2]
MAKEFILE = PMOVES_DIR / "Makefile"
ENV_SHARED = PMOVES_DIR / "env.shared"

GUARD_MARKERS = ("nats-shadow", "ES_URL")


def _compose_recipe() -> str:
    text = MAKEFILE.read_text(encoding="utf-8")
    match = re.search(r"^compose: ensure-env-shared\b.*?(?=^\S)", text, re.S | re.M)
    assert match, "compose target recipe not found in pmoves/Makefile"
    return match.group(0)


def test_wrapper_carries_the_shadow_guard() -> None:
    """The guard stanza exists: extraction + compare + pin, with the WARN."""
    recipe = _compose_recipe()
    for marker in GUARD_MARKERS:
        assert marker in recipe, f"compose wrapper lost the shadow guard marker: {marker}"
    assert "export NATS_URL" in recipe, "guard no longer pins (exports) the corrected NATS_URL"


def test_wrapper_detects_differing_process_value() -> None:
    """The guard compares process value against env.shared, not just non-empty."""
    recipe = _compose_recipe().replace("$$", "$")
    assert '"$NATS_URL" != "$ES_URL"' in recipe, (
        "guard must compare the process NATS_URL against the env.shared value"
    )


def test_wrapper_never_pins_an_empty_env_shared_value() -> None:
    """A session URL must survive when env.shared carries no NATS_URL line.

    Control review P1 (B850-CLAUDE 2026-12-21, reproduced): with an empty
    ES_URL the original condition pinned NATS_URL to the empty string,
    wiping a correct session value. The empty-check must gate the pin.
    """
    recipe = _compose_recipe().replace("$$", "$")
    assert '[ -n "$ES_URL" ]' in recipe, (
        "guard must require a non-empty env.shared NATS_URL before pinning"
    )


def test_wrapper_strips_windows_line_endings() -> None:
    """A CRLF env.shared must not smuggle \\r into the pinned URL.

    Control review P2 (B850-CLAUDE 2026-12-21, reproduced): the extracted
    value kept its trailing carriage return, so the pinned URL ended in
    ...4222\\r and every NATS dial failed. Extraction strips \\r.
    """
    recipe = _compose_recipe()
    assert "tr -d '\\r'" in recipe, "extraction must strip carriage returns"


def test_env_shared_nats_url_host_is_in_network() -> None:
    """env.shared's NATS_URL must point at the in-network host, never loopback.

    The compose interpolators inherit whatever this file says; a localhost
    host here is the exact defect the wrapper guard exists to neutralize.
    Node-local sanity only: env.shared is gitignored, so CI (which never
    has the file) skips rather than fails (control review P1, B850-CLAUDE
    2026-12-21).
    """
    if not ENV_SHARED.exists():
        pytest.skip("env.shared is node-local and absent in CI")
    value = ""
    for line in ENV_SHARED.read_text(encoding="utf-8").splitlines():
        if line.startswith("NATS_URL="):
            value = line.split("=", 1)[1].strip()
    assert value, "env.shared carries no NATS_URL"
    host = re.sub(r"^nats://[^@/]*@", "", value).rsplit(":", 1)[0]
    assert host == "nats", (
        f"env.shared NATS_URL host must be the in-network 'nats', got {host!r} "
        "(loopback hosts here are the shadowing defect this lane closes)"
    )
