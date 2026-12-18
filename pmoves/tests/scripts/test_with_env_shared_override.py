"""with-env.sh honours PMOVES_ENV_SHARED, the override the launchers already take.

WHY THIS TEST EXISTS
--------------------
The gitignored ``env.shared`` lives in one checkout per node (the main one),
while a lane's worktree holds the branch under test. ``cipher-token-provision``
needs both at once -- env.shared for the service key, and the checkout's active
signing card -- so on 2026-12-17 no checkout on SPARK could run it for a card
that existed only on a lane branch (feat/register-spark-opencode-identity).
The generated launchers already accept ``PMOVES_ENV_SHARED``; the loader did
not. These tests hold both halves: the override is honoured, and unset it
changes nothing.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from pmoves.tools.bash_resolver import find_bash  # never System32's WSL stub

REPO_ROOT = Path(__file__).resolve().parents[3]
LOADER = REPO_ROOT / "pmoves" / "scripts" / "with-env.sh"
MARKER = "PMOVES_WITH_ENV_OVERRIDE_PROBE"
VALUE = "from-the-override"


def _bash() -> str:
    found = find_bash()
    if not found:
        pytest.skip("bash is required to exercise with-env.sh")
    return found


def _load(env_shared: Path | None) -> str:
    env = {k: v for k, v in os.environ.items() if k != MARKER}
    env.pop("PMOVES_ENV_SHARED", None)
    if env_shared is not None:
        env["PMOVES_ENV_SHARED"] = str(env_shared)
    out = subprocess.run(
        [_bash(), str(LOADER), _bash(), "-c", 'printf %s "${' + MARKER + ':-}"'],
        env=env, capture_output=True, text=True, timeout=120, check=False,
    )
    return out.stdout


def test_the_override_is_honoured(tmp_path: Path) -> None:
    shared = tmp_path / "env.shared"
    shared.write_text(f"{MARKER}={VALUE}\n", encoding="utf-8")
    assert _load(shared) == VALUE


def test_the_generated_sibling_follows_the_override(tmp_path: Path) -> None:
    (tmp_path / "env.shared.generated").write_text(
        f"{MARKER}={VALUE}-generated\n", encoding="utf-8")
    (tmp_path / "env.shared").write_text("", encoding="utf-8")
    assert _load(tmp_path / "env.shared") == f"{VALUE}-generated"


def test_without_the_override_nothing_changes(tmp_path: Path) -> None:
    # The probe variable exists only in the override file, so a loader that
    # ignored its own checkout correctly must not produce it here.
    (tmp_path / "env.shared").write_text(f"{MARKER}={VALUE}\n", encoding="utf-8")
    assert _load(None) != VALUE
