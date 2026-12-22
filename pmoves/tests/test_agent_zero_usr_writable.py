"""A host-owned presets.yaml must not stop the Agent Zero runtime from starting.

Measured on Knuckles 2026-12-22: ``pmoves-agent-zero-1`` exited with code 3.
A ``git pull`` had replaced the tracked, bind-mounted
``usr/plugins/_model_config/presets.yaml`` as the host user (uid 1000, 0664),
dropping the preset ``config.json`` still selected. A0's upstream startup
migration then tried to rewrite presets.yaml in place as uid 65532 and got
EACCES, and the runtime exited before serving.

A file the test process cannot write (mode 0444) stands in for "owned by
another uid": for a non-root process both make ``open(path, "w")`` fail with
EACCES, and both leave ``rename(2)`` in a writable directory allowed.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import stat
import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PMOVES = REPO_ROOT / "pmoves"
if str(PMOVES) not in sys.path:
    sys.path.insert(0, str(PMOVES))

from services.agent_zero import usr_writable as uw  # noqa: E402

pytestmark = pytest.mark.skipif(
    os.name != "posix" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="permission semantics need a non-root POSIX process",
)

PRESETS = b"- name: Default\n  chat:\n    provider: ollama\n    name: qwen3:8b\n"


def _model_config_dir(usr: Path, dir_mode: int) -> Path:
    plugin = usr / "plugins" / "_model_config"
    plugin.mkdir(parents=True)
    plugin.chmod(dir_mode)
    return plugin


@pytest.fixture
def usr(tmp_path):
    root = tmp_path / "usr"
    yield root
    # Restore write bits so tmp_path cleanup can remove everything.
    for path in sorted(root.rglob("*"), reverse=True):
        if not path.is_symlink():
            path.chmod(0o700 if path.is_dir() else 0o600)


def test_unwritable_file_in_writable_dir_is_rehomed_byte_for_byte(usr):
    plugin = _model_config_dir(usr, 0o777)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o444)
    with pytest.raises(PermissionError):  # what A0's files.write_file hit
        open(presets, "w", encoding="utf-8").close()

    outcomes = {o.path.name: o for o in uw.ensure_model_config_writable(usr)}

    assert outcomes["presets.yaml"].action == "rehomed"
    assert outcomes["config.json"].action == "absent"
    assert presets.read_bytes() == PRESETS
    # World-writable dir without sticky bit: 0666 grants nothing new.
    assert stat.S_IMODE(presets.stat().st_mode) == 0o666
    with open(presets, "w", encoding="utf-8") as fh:  # the migration's in-place write now works
        fh.write("- name: Default\n")
    assert not (plugin / "config.json").exists(), "absent files are never created"
    assert [p.name for p in plugin.iterdir()] == ["presets.yaml"], "no temp file left"


def test_mode_is_kept_when_dir_is_not_world_writable(usr):
    plugin = _model_config_dir(usr, 0o755)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o440)

    outcome = uw.ensure_writable(presets)

    assert outcome.action == "rehomed"
    assert stat.S_IMODE(presets.stat().st_mode) == 0o640  # 0440 | owner rw


def test_blocked_when_neither_file_nor_dir_is_writable(usr, caplog):
    plugin = _model_config_dir(usr, 0o755)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o444)
    plugin.chmod(0o555)

    outcomes = uw.ensure_model_config_writable(usr)

    assert outcomes[0].action == "blocked"
    assert presets.read_bytes() == PRESETS
    assert stat.S_IMODE(presets.stat().st_mode) == 0o444
    assert any("will fail with EACCES" in r.getMessage() for r in caplog.records)


def test_writable_file_is_left_alone(usr):
    plugin = _model_config_dir(usr, 0o777)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o644)
    inode = presets.stat().st_ino

    assert uw.ensure_writable(presets).action == "ok"
    assert presets.stat().st_ino == inode
    assert stat.S_IMODE(presets.stat().st_mode) == 0o644


def test_symlink_is_never_followed(usr, tmp_path):
    plugin = _model_config_dir(usr, 0o777)
    target = tmp_path / "elsewhere.yaml"
    target.write_bytes(PRESETS)
    target.chmod(0o444)
    (plugin / "presets.yaml").symlink_to(target)

    assert uw.ensure_writable(plugin / "presets.yaml").action == "skipped"
    assert (plugin / "presets.yaml").is_symlink()
    assert stat.S_IMODE(target.stat().st_mode) == 0o444
    target.chmod(0o600)



def _swap_after_check(monkeypatch, swap):
    """Run ``swap`` after ensure_writable's lstat/access checks, before the read.

    replacement_mode is the first call after the checks, so wrapping it lands
    exactly in the check/use window the TOCTOU fix closes.
    """
    original = uw.replacement_mode

    def wrapped(parent, current_mode):
        swap()
        return original(parent, current_mode)

    monkeypatch.setattr(uw, "replacement_mode", wrapped)


def test_symlink_swapped_in_after_the_check_is_refused(usr, tmp_path, monkeypatch):
    plugin = _model_config_dir(usr, 0o777)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o444)
    secret = tmp_path / "outside.txt"
    secret.write_bytes(b"not for the plugin dir\n")

    def swap():
        presets.chmod(0o600)
        presets.unlink()
        presets.symlink_to(secret)

    _swap_after_check(monkeypatch, swap)
    outcome = uw.ensure_writable(presets)

    assert outcome.action == "blocked"
    assert presets.is_symlink(), "the link was not replaced by a copy of its target"
    assert sorted(p.name for p in plugin.iterdir()) == ["presets.yaml"], "no temp file left"


def test_other_regular_file_swapped_in_after_the_check_is_refused(usr, monkeypatch):
    plugin = _model_config_dir(usr, 0o777)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o444)

    def swap():
        replacement = plugin / "swap.tmp"
        replacement.write_bytes(b"- name: Impostor\n")
        os.replace(replacement, presets)

    _swap_after_check(monkeypatch, swap)
    outcome = uw.ensure_writable(presets)

    assert outcome.action == "blocked"
    assert "changed between check and open" in outcome.detail
    assert presets.read_bytes() == b"- name: Impostor\n"


def test_mkstemp_failure_blocks_one_file_and_the_loop_continues(usr, monkeypatch):
    plugin = _model_config_dir(usr, 0o777)
    for name in ("presets.yaml", "config.json"):
        (plugin / name).write_bytes(PRESETS)
        (plugin / name).chmod(0o444)
    real_mkstemp = uw.tempfile.mkstemp

    def mkstemp(*args, prefix="", **kwargs):
        if prefix.startswith(".presets.yaml."):
            raise OSError(28, "No space left on device")
        return real_mkstemp(*args, prefix=prefix, **kwargs)

    monkeypatch.setattr(uw.tempfile, "mkstemp", mkstemp)
    outcomes = {o.path.name: o for o in uw.ensure_model_config_writable(usr)}

    assert outcomes["presets.yaml"].action == "blocked"
    assert "No space left" in outcomes["presets.yaml"].detail
    assert outcomes["config.json"].action == "rehomed"


# --- the wrapper: the same failure the live container had --------------------

FAKE_RUNTIME = textwrap.dedent(
    """
    # Stands in for A0's run_ui.py: the first thing it does is the startup
    # migration's in-place rewrite (helpers/files.py write_file: open(.., "w")).
    import pathlib, sys, time
    root = pathlib.Path(__file__).parent
    target = root / "usr" / "plugins" / "_model_config" / "presets.yaml"
    try:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("- name: Default\\n")
    except PermissionError as exc:
        print(f"PermissionError: {exc}", file=sys.stderr)
        sys.exit(1)
    (root / "ready").write_text("ok")
    time.sleep(120)
    """
)


def _load_wrapper():
    pytest.importorskip("httpx")
    pytest.importorskip("fastapi")
    spec = importlib.util.spec_from_file_location(
        "a0_wrapper_main_under_test", PMOVES / "services" / "agent-zero" / "main.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_wrapper_starts_runtime_when_presets_file_is_host_owned(tmp_path):
    main = _load_wrapper()
    root = tmp_path / "a0"
    root.mkdir()
    (root / "run_ui.py").write_text(FAKE_RUNTIME, encoding="utf-8")
    plugin = _model_config_dir(root / "usr", 0o777)
    presets = plugin / "presets.yaml"
    presets.write_bytes(PRESETS)
    presets.chmod(0o444)

    class ReadyFileClient:
        async def health(self):
            if not (root / "ready").exists():
                raise main.AgentZeroRequestError(503, "not ready")
            return {"status": "ok"}

    config = main.AgentZeroRuntimeConfig(
        root=root,
        entrypoint="run_ui.py",
        python_executable=sys.executable,
        extra_args=[],
        startup_timeout=30.0,
        capture_subprocess_output=False,
    )
    manager = main.AgentZeroProcessManager(config, ReadyFileClient())

    async def scenario():
        try:
            await manager.start()
            return manager.is_running
        finally:
            await manager.stop()

    # Before the fix this raised "Agent Zero process exited prematurely with
    # code 1" -- the live container's failure.
    assert asyncio.run(scenario()) is True
    assert presets.read_text(encoding="utf-8") == "- name: Default\n"
