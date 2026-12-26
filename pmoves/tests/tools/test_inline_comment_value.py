"""Compose-style inline comments must not become part of a secret value.

Measured on pmoves-kvm4-2 (2026-12-26): env.shared line 32 was the legacy
env.shared.example line

    NATS_PASSWORD=pmoves  # REQUIRED — change in production

(41 chars). Docker Compose strips a whitespace-preceded `#` comment from an
env_file value, so nats-server and NATS_URL ran on `pmoves`, while Python
readers in the secrets funnel kept the 41-char remainder and carried it into
the tier files. PR #2278 stripped the comment from the template, but a node
seeded from the old template was never healed.

All values below are fabricated test strings.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from pmoves.tools import _secrets_common as sc

LEGACY_LINE = "NATS_PASSWORD=pmoves  # REQUIRED — change in production"
CLEAN = "pmoves"


def _load_script(name: str, rel: str):
    path = Path(__file__).resolve().parents[2] / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("pmoves  # REQUIRED — change in production", "pmoves"),
        ("value # note", "value"),
        ("value", "value"),
        ("  # comment only", ""),
        ('"ab #cd"', '"ab #cd"'),
        ('"ab #cd"  # trailing', '"ab #cd"'),
        ("a#b", "a#b"),  # no whitespace before # -> not a comment
    ],
)
def test_strip_inline_comment(raw, expected):
    assert sc.strip_inline_comment(raw) == expected


def test_normalize_env_value_strips_comment_and_quotes():
    assert sc.normalize_env_value("pmoves  # REQUIRED — change in production") == CLEAN
    assert sc.normalize_env_value('"ab #cd"') == "ab #cd"


def test_parse_env_file_returns_clean_nats_password(tmp_path):
    p = tmp_path / "env.shared"
    p.write_text(LEGACY_LINE + "\nOTHER=ok\n", encoding="utf-8")
    values = sc.parse_env_file(p)
    assert values["NATS_PASSWORD"] == CLEAN
    assert values["OTHER"] == "ok"


def test_heal_inline_comments_rewrites_and_is_idempotent(tmp_path):
    mod = _load_script("pmoves_fix_env_shared_multiline", "tools/fix_env_shared_multiline.py")
    p = tmp_path / "env.shared"
    comment_only = "PMOVES_BRIDGE_API_KEY=   # REQUIRED - generate: openssl rand -hex 32"
    p.write_text(
        f"# header\n{LEGACY_LINE}\n{comment_only}\nOTHER=plain\n",
        encoding="utf-8",
    )
    healed = mod.heal_inline_comments(p)
    assert healed == ["NATS_PASSWORD"]
    lines = p.read_text(encoding="utf-8").splitlines()
    assert f"NATS_PASSWORD={CLEAN}" in lines
    # Comment-only placeholder line is left alone (handled by the mint path).
    assert comment_only in lines
    assert "OTHER=plain" in lines
    # Backup written next to the file.
    assert list(tmp_path.glob("env.shared.bak.*"))
    # Idempotent second run.
    assert mod.heal_inline_comments(p) == []


def test_heal_backup_is_not_world_readable(tmp_path):
    """The .bak is a full copy of env.shared, so it must be private (0600).

    Measured 2026-12-26 before this test: healing a 0600 env.shared under the
    usual 0022 umask produced a 0644 env.shared.bak.<epoch> -- every secret on
    the node, world-readable.
    """
    import os
    import stat

    mod = _load_script("pmoves_fix_env_shared_multiline_perm", "tools/fix_env_shared_multiline.py")
    p = tmp_path / "env.shared"
    p.write_text(LEGACY_LINE + "\nOTHER=ok\n", encoding="utf-8")
    os.chmod(p, 0o600)
    assert mod.heal_inline_comments(p) == ["NATS_PASSWORD"]
    bak = next(tmp_path.glob("env.shared.bak.*"))
    assert stat.S_IMODE(bak.stat().st_mode) == 0o600


def test_bootstrap_env_read_env_value_strips_comment(tmp_path):
    mod = _load_script("pmoves_bootstrap_env", "scripts/bootstrap_env.py")
    p = tmp_path / "env.shared"
    p.write_text(LEGACY_LINE + "\n", encoding="utf-8")
    assert mod.read_env_value("NATS_PASSWORD", env_path=p) == CLEAN


def test_chit_encode_load_env_file_strips_comment(tmp_path):
    mod = _load_script("pmoves_chit_encode_secrets", "tools/chit_encode_secrets.py")
    p = tmp_path / "env.shared"
    p.write_text(LEGACY_LINE + "\nOTHER=ok\n", encoding="utf-8")
    loaded = mod.load_env_file(p)
    assert loaded["NATS_PASSWORD"] == CLEAN
    assert loaded["OTHER"] == "ok"
