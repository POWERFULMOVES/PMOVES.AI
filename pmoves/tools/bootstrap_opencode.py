"""Update the per-node OpenCode REFERENCE configs with canonical PMOVES MCP servers.

Preserves non-PMOVES MCP servers (e.g., zai-vision, docker) and replaces or adds
the canonical PMOVES entries from pmoves/config/mcp_inventory.json.

WHY THESE FILES STAY V1. ``pmoves/configs/claws/opencode-*.json`` carry the V1
``mcpServers`` shape. OpenCode V2 (v2.6.x) does not read that key and no
launcher passes these files to anything (TAC_HARNESS_OVERLAY_MAP.md, the
Kilo/OpenCode row: "a flag neither program has") -- they are per-node
REFERENCE rosters, so they keep the shape they were written in. The config a V2
session actually reads is ``.opencode/opencode.jsonc`` with ``mcp.servers``,
which the generator's default ``--client opencode`` now writes
(``make -C pmoves mcp-config-bootstrap``). Rendering here goes through the
explicit ``opencode_v1=True`` so the two artifacts cannot be confused.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CLAWS_DIR = REPO_ROOT / "pmoves" / "configs" / "claws"
INVENTORY_PATH = REPO_ROOT / "pmoves" / "config" / "mcp_inventory.json"

# Keys that the PMOVES inventory owns. These are replaced; others are preserved.
PMOVES_MCP_KEYS = {
    "pmoves-cipher",
    "pmoves-cipher-local",
    "agent-zero",
    "pmoves-nats-fleet",
    "pmoves-supabase",
    "supabase-db",
    "huggingface",
    "tailscale",
    "pmoves-docker-gateway",
    "pmoves-docker-gateway-sse",
}


def load_inventory() -> dict:
    return json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))


def canonical_opencode_mcp_servers() -> dict:
    """Return the canonical V1 PMOVES mcpServers block for the reference files."""
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "tools"))
    from mcp_config_generator import generate_for_client

    # Tracked-config generation: resolve inventory defaults but never the OS
    # environment, so ${VAR} placeholders survive into the committed files.
    # opencode_v1 is explicit: these reference files are the one place the V1
    # shape is still wanted (see the module docstring).
    rendered = generate_for_client(
        "opencode", inventory=load_inventory(), context={}, allow_os_environ=False, opencode_v1=True
    )
    return rendered["mcpServers"]


def update_config(path: Path, canonical: dict) -> bool:
    data = json.loads(path.read_text(encoding="utf-8"))
    existing = data.get("mcpServers", {})

    # Preserve non-PMOVES servers, replace/add PMOVES ones.
    preserved = {k: v for k, v in existing.items() if k not in PMOVES_MCP_KEYS}
    merged = {**preserved, **canonical}

    if existing == merged:
        return False

    backup = Path(str(path) + ".pre-mcp-bootstrap.bak")
    if not backup.exists():
        shutil.copy2(path, backup)

    data["mcpServers"] = merged
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return True


def main() -> int:
    canonical = canonical_opencode_mcp_servers()
    updated = 0
    skipped = 0

    for path in sorted(CLAWS_DIR.glob("opencode-*.json")):
        changed = update_config(path, canonical)
        if changed:
            print(f"UPDATED {path.relative_to(REPO_ROOT)}")
            updated += 1
        else:
            print(f"SKIPPED {path.relative_to(REPO_ROOT)} (already canonical)")
            skipped += 1
    print(f"Done: {updated} updated, {skipped} skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
