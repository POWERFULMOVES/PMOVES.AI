"""a0-model-sync replaces the live presets file; it never writes it in place.

The live file sits in A0's bind-mounted usr tree and has two writers with
different uids: this tool (the host user) and A0's upstream _model_config
startup migration (runtime uid 65532). An in-place ``write_text`` needs write
permission on the file, which only its last writer reliably has. A mode-0444
file stands in for "owned by the other uid" (non-root process: same EACCES).
"""
from __future__ import annotations

import importlib.util
import os
import stat
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "models_sync_a0_presets_replace", REPO_ROOT / "pmoves" / "tools" / "models" / "models_sync.py")
assert SPEC is not None and SPEC.loader is not None
ms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ms)

pytestmark = pytest.mark.skipif(
    os.name != "posix" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="permission semantics need a non-root POSIX process",
)

ROWS = [{"service_name": "agent_zero", "function_name": "chat", "model_type": "chat",
         "model_id": "qwen2.5:14b", "provider_name": "ollama", "provider_type": "ollama",
         "context_length": 32768}]


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(ms, "ROOT", tmp_path / "root")  # review/backup copies stay in tmp
    d = tmp_path / "usr" / "plugins" / "_model_config"
    d.mkdir(parents=True)
    yield d
    d.chmod(0o700)
    for p in d.iterdir():
        p.chmod(0o600)


def test_sync_replaces_a_live_file_it_cannot_write_in_place(plugin):
    plugin.chmod(0o777)  # the shared usr dir on the node
    out = plugin / "presets.yaml"
    out.write_text("- name: Default\n  chat: {}\n", encoding="utf-8")
    out.chmod(0o444)  # last written by A0 (uid 65532, 0644): not ours to open("w")

    ms._write_a0_presets(ROWS, [], out, apply=True)

    assert [p["name"] for p in yaml.safe_load(out.read_text(encoding="utf-8"))][0] == "Default"
    assert "qwen2.5:14b" in out.read_text(encoding="utf-8")
    # World-writable dir: 0666 so A0's in-place rewrite works on our file too.
    assert stat.S_IMODE(out.stat().st_mode) == 0o666
    assert sorted(p.name for p in plugin.iterdir()) == ["presets.yaml"], "no temp file left"


def test_new_file_in_world_writable_dir_is_rewritable_by_the_runtime(plugin):
    plugin.chmod(0o777)
    out = plugin / "presets.yaml"

    ms._write_a0_presets(ROWS, [], out, apply=True)

    assert stat.S_IMODE(out.stat().st_mode) == 0o666


def test_mode_is_kept_when_dir_is_not_world_writable(plugin):
    plugin.chmod(0o755)
    out = plugin / "presets.yaml"
    out.write_text("- name: Default\n  chat: {}\n", encoding="utf-8")
    out.chmod(0o640)

    ms._write_a0_presets(ROWS, [], out, apply=True)

    assert stat.S_IMODE(out.stat().st_mode) == 0o640
    assert "qwen2.5:14b" in out.read_text(encoding="utf-8")


def test_check_mode_still_writes_nothing(plugin):
    plugin.chmod(0o777)
    out = plugin / "presets.yaml"
    out.write_text("- name: Default\n  chat: {}\n", encoding="utf-8")
    out.chmod(0o444)
    inode = out.stat().st_ino

    with pytest.raises(SystemExit) as exc:
        ms._write_a0_presets(ROWS, [], out, check=True)

    assert exc.value.code == 1  # drift reported, nothing replaced
    assert out.stat().st_ino == inode
    assert stat.S_IMODE(out.stat().st_mode) == 0o444


# --- canonical form: a sync must not provoke A0's startup rewrite -----------
#
# Upstream's startup migration (_10_migrate_model_config.py:120-129) rewrites
# presets.yaml whenever it differs from A0's canonical on-disk form, where a
# non-Default preset omits slot fields equal to the implicit default
# (model_config.py:27-52, :264-303; identical agent0ai v2.13..v2.16). Before
# this fix every generated Fallback-N preset carried those fields, so every
# a0-model-sync forced a startup rewrite (EACCES under uid 65532 when the host
# wrote the file; measured: exit 3).

TWO_LANES = ROWS + [
    {"service_name": "agent_zero", "function_name": "chat", "model_type": "chat",
     "model_id": "mistral:7b", "provider_name": "ollama", "provider_type": "ollama",
     "context_length": 32768, "priority": 5},
    {"service_name": "agent_zero", "function_name": "embeddings", "model_type": "embedding",
     "model_id": "qwen3-embedding:4b", "provider_name": "ollama", "provider_type": "ollama"},
]
IMPLICIT = {
    "utility": {"ctx_input", "rl_requests", "rl_input", "rl_output", "kwargs"},
    "embedding": {"rl_requests", "rl_input", "kwargs"},
}


def test_non_default_presets_omit_implicit_defaults(plugin):
    out = plugin / "presets.yaml"

    ms._write_a0_presets(TWO_LANES, [], out, apply=True)

    presets = {p["name"]: p for p in yaml.safe_load(out.read_text(encoding="utf-8"))}
    fallback = presets["Fallback-1"]
    for slot, keys in IMPLICIT.items():
        assert not keys & set(fallback[slot]), f"Fallback-1.{slot} keeps implicit defaults"
    # Non-default values are kept (ctx_length 32768 != implicit 128000), and
    # the chat slot has no implicit defaults upstream: it stays whole.
    assert fallback["utility"]["ctx_length"] == 32768
    assert {"rl_requests", "kwargs", "ctx_history"} <= set(fallback["chat"])
    # Default is never stripped (A0 does not strip it either).
    for slot, keys in IMPLICIT.items():
        assert keys <= set(presets["Default"][slot])



# --- documented behaviour changes of the atomic replace --------------------

def test_symlinked_live_file_is_replaced_as_a_link(plugin, tmp_path):
    plugin.chmod(0o755)
    target = tmp_path / "elsewhere.yaml"
    target.write_text("- name: Default\n  chat: {}\n", encoding="utf-8")
    out = plugin / "presets.yaml"
    out.symlink_to(target)

    ms._write_a0_presets(ROWS, [], out, apply=True)

    assert not out.is_symlink() and out.is_file()
    assert target.read_text(encoding="utf-8") == "- name: Default\n  chat: {}\n"


def test_writable_file_in_unwritable_dir_now_raises(plugin):
    out = plugin / "presets.yaml"
    out.write_text("- name: Default\n  chat: {}\n", encoding="utf-8")
    out.chmod(0o644)
    plugin.chmod(0o555)

    with pytest.raises(PermissionError):
        ms._write_a0_presets(ROWS, [], out, apply=True)
    assert out.read_text(encoding="utf-8") == "- name: Default\n  chat: {}\n"
