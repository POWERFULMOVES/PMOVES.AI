"""a0lite-pmoves: the wiring the overlay-map row promises, pinned.

A0 Lite (agent0ai/a0lite) is wired as a PMOVES harness in
TAC_HARNESS_OVERLAY_MAP.md. These tests pin what that row says, so the map and
the launcher cannot drift apart: the overlay goes through A0 Lite's own
surfaces only, identity through the shared fragments, the model road is the
node's own Ollama with no cloud key, and no MCP roster (A0 Lite exposes none).
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = REPO_ROOT / "pmoves" / "scripts" / "a0lite-pmoves.sh"
SHIM = REPO_ROOT / "pmoves" / "scripts" / "windows" / "a0lite-pmoves.bat"


def _launcher() -> str:
    return LAUNCHER.read_text(encoding="utf-8")


def test_the_launcher_overlays_through_the_documented_launch_option():
    """A0 Lite's contract: --config='{...}' merges settings for this process only."""
    text = _launcher()
    assert 'exec "$A0LITE_BIN" --config="$OVERRIDE" "$@"' in text
    # It must never write A0 Lite's own settings, or drive its config dialogs.
    for forbidden in ("> ~/.a0lite", ">> ~/.a0lite", "tee ~/.a0lite", "/provider ", "/model "):
        assert forbidden not in text, forbidden


def test_identity_goes_through_the_shared_fragments():
    text = _launcher()
    assert 'pm_node_identity "$PROJECT_ROOT" a0lite a0lite-pmoves' in text
    for fragment in ("pm-node-identity.sh", "pm-cipher-token-bind.sh", "pm-cipher-identity.sh"):
        assert '. "$PROJECT_ROOT/pmoves/scripts/%s"' % fragment in text, fragment


def test_the_model_road_is_the_nodes_own_ollama_without_a_cloud_key():
    text = _launcher()
    assert 'PROVIDER="${A0LITE_PROVIDER:-ollama}"' in text
    assert 'http://127.0.0.1:11434/api/tags' in text
    for forbidden in ("OLLAMA_CLOUD", "ollama.com", "API_KEY="):
        assert forbidden not in text, forbidden


def test_cloud_tagged_models_are_not_chosen_by_default():
    """A `:cloud` tag is a proxy to Ollama cloud, not a weight on the node."""
    assert 'endswith(":cloud")' in _launcher()


def test_no_mcp_roster_is_wired():
    """A0 Lite's ACP docs list MCP servers as not there; a roster would be a paper-over."""
    code = [line for line in _launcher().splitlines() if not line.lstrip().startswith("#")]
    assert not any("mcp" in line.lower() for line in code), "an MCP line reached the launcher"
    assert "--mcp" not in "\n".join(code)


def test_registry_row_matches_the_overlay_layers():
    registry = yaml.safe_load(
        (REPO_ROOT / "pmoves" / "config" / "agent_registry.yaml").read_text(encoding="utf-8")
    )
    row = registry["agents"]["a0lite"]
    assert row["kind"] == "harness"
    assert row["signature"] == "a0lite"
    overlay = row["overlay"]
    assert set(overlay) == {"settings", "instructions", "skills_dir", "launcher"}, sorted(overlay)
    assert overlay["launcher"] == "pmoves/scripts/a0lite-pmoves.sh"
    assert "acp" not in overlay, "no registry entry exists to bridge"


def test_the_harness_is_declared_before_use():
    vocab = yaml.safe_load(
        (REPO_ROOT / "pmoves" / "config" / "identity_vocabulary.yaml").read_text(encoding="utf-8")
    )
    names = {entry["canonical"] for entry in vocab["harnesses"]}
    assert "a0lite" in names


def test_catalogue_and_installer_agree():
    tools = yaml.safe_load(
        (REPO_ROOT / "pmoves" / "configs" / "cli_tools.yaml").read_text(encoding="utf-8")
    )
    entry = tools["pmoves_wrappers"]["a0lite-pmoves"]
    assert entry["script"] == "pmoves/scripts/a0lite-pmoves.sh"
    assert entry["windows_shim"] == "pmoves/scripts/windows/a0lite-pmoves.bat"
    installer = (REPO_ROOT / "pmoves" / "tools" / "install_tools.py").read_text(encoding="utf-8")
    assert '("a0lite-pmoves.sh", "a0lite-pmoves", "a0lite-pmoves.bat")' in installer


def test_the_windows_shim_is_a_delegate_with_two_plain_sets():
    shim = SHIM.read_text(encoding="utf-8")
    assert '__PMOVES_REPO_ROOT__' in shim
    assert shim.count('set "REPO_ROOT=') == 2  # the baked root, plus the override line
    assert 'set "REPO_ROOT=__PMOVES_REPO_ROOT__"' in shim
    assert shim.count('if defined PMOVES_LAUNCHER_ROOT set "REPO_ROOT=') == 1
    assert shim.count('if defined PMOVES_LAUNCHER_ROOT set') == 1
    assert 'pmoves/scripts/a0lite-pmoves.sh %*' in shim


def test_the_overlay_map_has_its_row():
    doc = (REPO_ROOT / "pmoves" / "docs" / "TAC" / "TAC_HARNESS_OVERLAY_MAP.md").read_text(
        encoding="utf-8"
    )
    assert re.search(r"(?m)^\| \*\*A0 Lite\*\* \(`a0lite`\) ", doc)
