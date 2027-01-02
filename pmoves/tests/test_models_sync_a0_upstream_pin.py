"""The generator's hand-port of A0's canonical preset form must not drift.

models_sync.py copies upstream's IMPLICIT_PRESET_SLOT_DEFAULTS
(plugins/_model_config/helpers/model_config.py) so generated presets.yaml is
already in A0's canonical form and A0's startup migration never rewrites it.
If upstream changes that table and we don't follow, the startup rewrite comes
back on every sync. This test reads the real A0 source when it is available:

* ``PMOVES_A0_SOURCE`` -- path to an A0 tree (e.g. extracted from an image), or
* the ``PMOVES-Agent-Zero`` submodule when it is populated.

It skips with the reason when neither is present (worktrees and CI checkouts
usually do not populate submodules). The image-level check is
``tools/models/a0_presets_canonical_probe.py``.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REL = Path("plugins") / "_model_config" / "helpers" / "model_config.py"
SPEC = importlib.util.spec_from_file_location(
    "models_sync_a0_upstream_pin", REPO_ROOT / "pmoves" / "tools" / "models" / "models_sync.py")
assert SPEC is not None and SPEC.loader is not None
ms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ms)


def _source() -> Path:
    override = os.environ.get("PMOVES_A0_SOURCE")
    root = Path(override) if override else REPO_ROOT / "PMOVES-Agent-Zero"
    path = root / REL
    if not path.is_file():
        how = (f"PMOVES_A0_SOURCE={override}" if override
               else "the PMOVES-Agent-Zero submodule is not populated")
        pytest.skip(f"no A0 source to compare against ({how}; {REL} missing). "
                    "Populate it with `git submodule update --init PMOVES-Agent-Zero` "
                    "or point PMOVES_A0_SOURCE at an A0 tree.")
    return path


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def upstream_implicit_defaults(source: str) -> dict:
    """Evaluate IMPLICIT_PRESET_SLOT_DEFAULTS statically (no A0 import)."""
    tree = ast.parse(source)
    constants: dict[str, object] = {}
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            continue
        name = node.targets[0].id
        if name == "IMPLICIT_PRESET_SLOT_DEFAULTS":
            resolved = ast.parse(ast.unparse(node.value), mode="eval")

            class Inline(ast.NodeTransformer):
                def visit_Name(self, n):  # noqa: N802 - ast API
                    if n.id not in constants:
                        raise AssertionError(f"unresolved name {n.id} in the table")
                    return ast.copy_location(ast.Constant(constants[n.id]), n)

            return ast.literal_eval(Inline().visit(resolved).body)
        try:
            constants[name] = ast.literal_eval(node.value)
        except ValueError:
            continue
    raise AssertionError("IMPLICIT_PRESET_SLOT_DEFAULTS not found")


def test_a0_source_is_the_pinned_blob():
    data = _source().read_bytes()
    assert git_blob_sha(data) == ms.A0_MODEL_CONFIG_UPSTREAM_BLOB, (
        "A0's model_config.py moved off the blob models_sync.py was ported from; "
        "re-check IMPLICIT_PRESET_SLOT_DEFAULTS, update _A0_IMPLICIT_SLOT_DEFAULTS "
        "and A0_MODEL_CONFIG_UPSTREAM_BLOB together")


def test_hand_port_matches_upstream_table():
    upstream = upstream_implicit_defaults(_source().read_text(encoding="utf-8"))
    assert ms._A0_IMPLICIT_SLOT_DEFAULTS == upstream


def test_static_reader_catches_a_drifted_table():
    """Positive control for the reader itself: a changed default is seen."""
    drifted = (
        "DEFAULT_VISION_TIMEOUT_SECONDS = 300\nDEFAULT_VISION_MAX_TOKENS = 2000\n"
        "IMPLICIT_PRESET_SLOT_DEFAULTS = {'vision': {'timeout': DEFAULT_VISION_TIMEOUT_SECONDS},"
        " 'utility': {'ctx_input': 0.8}}\n"
    )
    table = upstream_implicit_defaults(drifted)
    assert table == {"vision": {"timeout": 300}, "utility": {"ctx_input": 0.8}}
    assert table != ms._A0_IMPLICIT_SLOT_DEFAULTS
