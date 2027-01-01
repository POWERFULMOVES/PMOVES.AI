"""Unit tests for pmoves/tools/ide_mesh_sync.py and mesh-portable IDE settings."""

from __future__ import annotations

import json
from pathlib import Path

from pmoves.tools.ide_mesh_sync import (
    main,
    merge_antigravity_settings,
    resolve_pinokio_home,
    sync_pinokio_plugin,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_vscode_settings_has_no_hardcoded_nats_credentials() -> None:
    """Workspace .vscode/settings.json must never embed NATS_URL credentials."""
    vscode_settings = json.loads(
        (REPO_ROOT / ".vscode" / "settings.json").read_text(encoding="utf-8")
    )
    for os_key in (
        "terminal.integrated.env.linux",
        "terminal.integrated.env.windows",
        "terminal.integrated.env.osx",
    ):
        env_block = vscode_settings.get(os_key, {})
        assert "NATS_URL" not in env_block, f"Hardcoded NATS_URL found in {os_key}"
        assert env_block.get("PMOVES_REPO_ROOT") == "${workspaceFolder}"


def test_merge_antigravity_settings_preserves_user_keys(tmp_path: Path) -> None:
    """Existing user model/permissions are preserved while trustedWorkspaces appends repo."""
    existing = {
        "model": "Gemini Neon (Medium)",
        "permissions": {"allow": ["Bash(git status)"]},
        "trustedWorkspaces": ["/existing/workspace"],
    }
    template = {
        "_doc": "comment",
        "artifactReviewPolicy": "asks-for-review",
        "trustedWorkspaces": ["${PMOVES_REPO_ROOT}"],
    }
    merged = merge_antigravity_settings(existing, template, tmp_path)
    assert "_doc" not in merged
    assert merged["model"] == "Gemini Neon (Medium)"
    assert merged["permissions"] == {"allow": ["Bash(git status)"]}
    assert merged["artifactReviewPolicy"] == "asks-for-review"
    assert str(tmp_path.resolve()) in merged["trustedWorkspaces"]
    assert "/existing/workspace" in merged["trustedWorkspaces"]


def test_resolve_pinokio_home_prefers_config_json(tmp_path: Path) -> None:
    """Reads ~/.pinokio/config.json home before falling back to PINOKIO_HOME env."""
    pinokio_dir = tmp_path / "custom-pinokio"
    cfg_dir = tmp_path / ".pinokio"
    cfg_dir.mkdir()
    (cfg_dir / "config.json").write_text(
        json.dumps({"home": str(pinokio_dir)}), encoding="utf-8"
    )
    resolved = resolve_pinokio_home(
        home_dir=tmp_path,
        env={"PINOKIO_HOME": str(tmp_path / "fallback")},
        probe_http=False,
    )
    assert resolved == pinokio_dir.resolve()


def test_sync_pinokio_plugin_copies_files(tmp_path: Path) -> None:
    """sync_pinokio_plugin deploys plugin files cleanly and skips __pycache__."""
    src = tmp_path / "src-plugin"
    src.mkdir()
    (src / "pinokio.js").write_text("module.exports = { path: 'plugin' }\n", encoding="utf-8")
    (src / "__pycache__").mkdir()
    (src / "__pycache__" / "junk.pyc").write_bytes(b"0")

    pinokio_home = tmp_path / "pinokio-home"
    dry = sync_pinokio_plugin(src, pinokio_home, apply=False)
    assert dry["ok"] is True and dry["action"] == "dry-run"
    assert not (pinokio_home / "plugin" / "antigravity-pmoves").exists()

    applied = sync_pinokio_plugin(src, pinokio_home, apply=True)
    assert applied["ok"] is True and applied["action"] == "copied"
    assert (pinokio_home / "plugin" / "antigravity-pmoves" / "pinokio.js").is_file()
    assert not (pinokio_home / "plugin" / "antigravity-pmoves" / "__pycache__").exists()


def test_cli_dry_run_and_apply(tmp_path: Path, capsys: object) -> None:
    """CLI writes merged settings only when --apply is passed."""
    target = tmp_path / "settings.json"
    rc_dry = main(["--repo-root", str(REPO_ROOT), "--settings-path", str(target)])
    assert rc_dry == 0
    assert not target.exists()

    rc_apply = main(
        ["--repo-root", str(REPO_ROOT), "--settings-path", str(target), "--apply"]
    )
    assert rc_apply == 0
    assert target.is_file()
    written = json.loads(target.read_text(encoding="utf-8"))
    assert str(REPO_ROOT.resolve()) in written["trustedWorkspaces"]
