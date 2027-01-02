"""Mesh-portable deployer for Antigravity IDE/CLI and Pinokio plugin settings.

Merges ``deploy/antigravity/settings.mesh.template.json`` into the current
user's ``~/.gemini/antigravity-cli/settings.json`` without overwriting user
preferences (such as ``model`` or ``permissions``), and optionally installs
the mesh-portable ``antigravity-pmoves`` Pinokio plugin into
``$PINOKIO_HOME/plugin/antigravity-pmoves``.

Contains zero hardcoded secrets, zero raw Tailscale IPs, and zero machine-bound
paths so it can be run identically on SPARK (ARM64), 5090/4090/Z890/Knuckles
(x86_64), macOS, Windows WSL2, and Jetsons.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_TEMPLATE_REL = Path("deploy/antigravity/settings.mesh.template.json")


def resolve_repo_root(start: Path | None = None) -> Path:
    """Resolve the PMOVES.AI repository root from CLI/env or this script's location."""
    if start is not None:
        return start.resolve()
    env_root = os.environ.get("PMOVES_REPO_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def resolve_pinokio_home(
    *,
    home_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
    probe_http: bool = True,
) -> Path | None:
    """Resolve ``PINOKIO_HOME`` following the gepeto destination-resolution order.

    Order:
    1. ``~/.pinokio/config.json`` ``home`` key
    2. ``GET http://127.0.0.1:42000/pinokio/home`` -> ``path``
    3. ``PINOKIO_HOME`` environment variable
    """
    user_home = home_dir if home_dir is not None else Path.home()
    source_env = env if env is not None else os.environ

    cfg_path = user_home / ".pinokio" / "config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict) and isinstance(cfg.get("home"), str) and cfg["home"].strip():
                return Path(cfg["home"]).expanduser().resolve()
        except (OSError, json.JSONDecodeError):
            pass

    if probe_http:
        try:
            with urllib.request.urlopen("http://127.0.0.1:42000/pinokio/home", timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, dict) and isinstance(data.get("path"), str) and data["path"].strip():
                    return Path(data["path"]).expanduser().resolve()
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            pass

    env_home = source_env.get("PINOKIO_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return None


def merge_antigravity_settings(
    existing: Mapping[str, Any],
    template: Mapping[str, Any],
    repo_root: Path,
) -> dict[str, Any]:
    """Merge mesh baseline settings into existing user settings non-destructively."""
    merged: dict[str, Any] = dict(existing)
    repo_str = str(repo_root.resolve())

    for key, value in template.items():
        if key == "_doc":
            continue
        if key == "trustedWorkspaces":
            current = list(merged.get("trustedWorkspaces", []))
            if not isinstance(current, list):
                current = []
            for entry in value if isinstance(value, list) else []:
                resolved_entry = (
                    repo_str if entry == "${PMOVES_REPO_ROOT}" else str(entry)
                )
                if resolved_entry not in current:
                    current.append(resolved_entry)
            merged["trustedWorkspaces"] = current
        elif key not in merged:
            merged[key] = value

    return merged


def sync_pinokio_plugin(
    plugin_src: Path,
    pinokio_home: Path,
    *,
    plugin_name: str = "antigravity-pmoves",
    apply: bool = False,
) -> dict[str, Any]:
    """Copy a Pinokio plugin folder into ``PINOKIO_HOME/plugin/<plugin_name>``."""
    dest = pinokio_home / "plugin" / plugin_name
    if not plugin_src.is_dir():
        return {"ok": False, "error": f"Plugin source not found: {plugin_src}", "dest": str(dest)}
    if not apply:
        return {"ok": True, "action": "dry-run", "src": str(plugin_src), "dest": str(dest)}

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        plugin_src,
        dest,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "venv", ".venv", ".git"),
    )
    return {"ok": True, "action": "copied", "src": str(plugin_src), "dest": str(dest)}


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for ``ide_mesh_sync``."""
    parser = argparse.ArgumentParser(
        prog="ide_mesh_sync",
        description="Deploy mesh-portable Antigravity IDE/CLI and Pinokio plugin settings on this node.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Path to the PMOVES.AI workspace root (default: auto-detected).",
    )
    parser.add_argument(
        "--settings-path",
        type=Path,
        default=Path.home() / ".gemini" / "antigravity-cli" / "settings.json",
        help="Target Antigravity CLI settings.json path.",
    )
    parser.add_argument(
        "--pinokio-plugin-src",
        type=Path,
        default=None,
        help="Optional path to pinokio/antigravity-pmoves source directory to deploy into PINOKIO_HOME/plugin/.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes to disk (default is dry-run preview).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``ide_mesh_sync``."""
    args = build_parser().parse_args(argv)
    repo_root = resolve_repo_root(args.repo_root)
    template_path = repo_root / DEFAULT_TEMPLATE_REL
    if not template_path.is_file():
        print(f"Error: mesh settings template missing at {template_path}", file=sys.stderr)
        return 1

    template = json.loads(template_path.read_text(encoding="utf-8"))
    existing: dict[str, Any] = {}
    if args.settings_path.is_file():
        existing = json.loads(args.settings_path.read_text(encoding="utf-8"))

    merged = merge_antigravity_settings(existing, template, repo_root)
    report: dict[str, Any] = {
        "mode": "apply" if args.apply else "dry-run",
        "repo_root": str(repo_root),
        "settings_path": str(args.settings_path),
        "trustedWorkspaces_count": len(merged.get("trustedWorkspaces", [])),
    }

    if args.apply:
        args.settings_path.parent.mkdir(parents=True, exist_ok=True)
        args.settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(args.settings_path, 0o600)
        except OSError:
            pass

    pinokio_home = resolve_pinokio_home()
    report["pinokio_home"] = str(pinokio_home) if pinokio_home else None
    if args.pinokio_plugin_src is not None:
        if pinokio_home is None:
            print("Error: PINOKIO_HOME could not be resolved.", file=sys.stderr)
            return 1
        report["pinokio_plugin"] = sync_pinokio_plugin(
            args.pinokio_plugin_src, pinokio_home, apply=args.apply
        )

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
