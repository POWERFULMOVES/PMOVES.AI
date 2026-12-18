"""Tests for the MCode (minimax-code) passport identity wiring.

Covers the generated launcher identity block, the SessionStart hook wrapper
(pmoves/tools/mcode_identity_context.py) and the project hook file
(.minimax/hooks.json).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WRAPPER = REPO_ROOT / "pmoves" / "tools" / "mcode_identity_context.py"
HOOKS = REPO_ROOT / ".minimax" / "hooks.json"

sys.path.insert(0, str(REPO_ROOT / "pmoves" / "tools"))
import pmoves_launcher_generator as gen  # noqa: E402


def _run_wrapper(env_extra: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop("PMOVES_NODE_ID", None)
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(WRAPPER)],
        capture_output=True,
        text=True,
        env=env,
        cwd=REPO_ROOT,
    )


def test_session_start_wrapper_prints_the_5090_passport():
    proc = _run_wrapper({"PMOVES_NODE_ID": "5090"})
    assert proc.returncode == 0, proc.stderr
    assert "node: 5090" in proc.stdout
    assert "identity: mavis" in proc.stdout
    assert "register_form: MAVIS" in proc.stdout
    assert "cipher_agent_id: mavis" in proc.stdout


def test_session_start_wrapper_fails_open_with_a_reason():
    proc = _run_wrapper({"PMOVES_NODE_ID": "no-such-node-xyz"})
    assert proc.returncode == 0, proc.stderr
    assert "unresolved" in proc.stdout
    assert "why:" in proc.stdout
    assert "cipher_agent_id: none" in proc.stdout


def test_project_hook_runs_the_wrapper_with_a_windows_command():
    data = json.loads(HOOKS.read_text(encoding="utf-8"))
    handlers = [
        handler
        for group in data["hooks"]["SessionStart"]
        for handler in group["hooks"]
    ]
    matching = [
        h for h in handlers
        if "mcode_identity_context.py" in (h.get("commandWindows") or "")
    ]
    assert matching, handlers
    handler = matching[0]
    assert handler["type"] == "command"
    assert "mcode_identity_context.py" in handler["command"]
    assert 1 <= int(handler["timeout"]) <= 10
    # The hook must remain fail-open: the wrapper itself always exits 0.
    assert "||" not in handler["commandWindows"]


def test_generated_minimax_launchers_carry_identity_block_only_for_minimax():
    plan = gen.build_plan(REPO_ROOT)
    by_rel = {f.relpath: f.body for f in plan.files}
    sh = by_rel["deploy/provision/minimax-pmoves.sh"]
    ps1 = by_rel["deploy/provision/minimax-pmoves.ps1"]

    assert 'pm_node_identity "$ROOT" minimax-code "minimax-pmoves"' in sh
    assert "pm_cipher_token_bind" in sh
    assert "PM_IDENT_CIPHER_ID" in sh
    assert "node_identity.py" in ps1
    assert "--harness minimax-code" in ps1
    assert "Invoke-PmCipherTokenBind" in ps1

    for rel, body in by_rel.items():
        if rel in (
            "deploy/provision/minimax-pmoves.sh",
            "deploy/provision/minimax-pmoves.ps1",
        ):
            continue
        if rel.endswith((".sh", ".ps1")):
            assert "pm_node_identity" not in body, rel
            assert "--harness minimax-code" not in body, rel
