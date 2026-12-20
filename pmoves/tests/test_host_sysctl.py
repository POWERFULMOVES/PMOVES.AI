"""deploy/provision/host-sysctl.sh check: fake /proc/sys and /etc/sysctl.d.

Regression for SPARK 2026-12-08: the inotify limits lived in
/etc/sysctl.d/40-inotify. (no "conf"), boot ignored them, and Jellyfin
crash-looped on the 128-instance default after every reboot.
"""

import os
import subprocess
from pathlib import Path

import pytest
from pmoves.tools.bash_resolver import resolve_bash  # never System32's WSL stub

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "provision" / "host-sysctl.sh"


def _run(tmp_path: Path, instances: str, watches: str, extra: dict[str, str] | None = None):
    proc = tmp_path / "proc"
    (proc / "fs" / "inotify").mkdir(parents=True)
    (proc / "fs" / "inotify" / "max_user_instances").write_text(instances + "\n", encoding="utf-8")
    (proc / "fs" / "inotify" / "max_user_watches").write_text(watches + "\n", encoding="utf-8")
    etc = tmp_path / "sysctl.d"
    etc.mkdir()
    (etc / "README.sysctl").write_text("See sysctl.d(5).\n", encoding="utf-8")
    for name, body in (extra or {}).items():
        (etc / name).write_text(body, encoding="utf-8")
    env = dict(os.environ, PMOVES_PROC_SYS=str(proc), PMOVES_SYSCTL_DIR=str(etc))
    return subprocess.run([resolve_bash(), str(SCRIPT), "check"], capture_output=True, text=True, env=env)


@pytest.mark.skipif(not SCRIPT.exists(), reason="script missing")
def test_kernel_defaults_fail(tmp_path):
    r = _run(tmp_path, "128", "65536")
    assert r.returncode == 1
    assert "LOW        fs.inotify.max_user_instances live=128 want>=512" in r.stdout


def test_values_at_or_above_minimum_pass(tmp_path):
    r = _run(tmp_path, "512", "1048576")
    assert r.returncode == 0, r.stdout
    assert "LOW" not in r.stdout


def test_misnamed_settings_file_is_flagged_even_when_values_are_live(tmp_path):
    # Values applied by hand this boot, but the file boot reads is misnamed:
    # the next reboot drops them, so check must still fail.
    r = _run(
        tmp_path,
        "512",
        "524288",
        {"40-inotify.": "fs.inotify.max_user_instances=512\n"},
    )
    assert r.returncode == 1
    assert "IGNORED" in r.stdout and "40-inotify." in r.stdout
    assert "README.sysctl" not in r.stdout  # no settings in it, so not flagged


def test_unknown_subcommand_is_usage_error():
    r = subprocess.run([resolve_bash(), str(SCRIPT), "bogus"], capture_output=True, text=True)
    assert r.returncode == 2
