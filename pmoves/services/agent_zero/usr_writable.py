"""Keep the files Agent Zero's startup migration rewrites writable by the runtime uid.

Why this exists (measured on Knuckles, 2026-12-22):

* A0 v2.13's upstream ``_model_config`` startup migration
  (``plugins/_model_config/extensions/python/startup_migration/
  _10_migrate_model_config.py``, same blob in agent0ai/agent-zero ``main`` and
  the PMOVES fork) rewrites ``usr/plugins/_model_config/presets.yaml`` (line
  202) and ``config.json`` (line 206) whenever it has something to normalise,
  for example a ``config.json`` that selects a preset name the presets file no
  longer contains (lines 178-191). It writes in place with ``open(path, "w")``
  (``helpers/files.py:469``), which needs write permission on the *file*.
* ``usr`` is a bind mount (``docker-compose.agents.yml``), so the file keeps
  whatever owner the host gave it. ``presets.yaml`` is also git-tracked, so a
  host ``git pull`` replaces it as the host user (uid 1000, mode 0664), and so
  does ``make a0-model-sync``.
* The runtime is uid 65532 (``services/agent-zero/Dockerfile``, ``USER
  pmoves``), so the migration's write raised EACCES and the runtime exited
  before it could serve: ``pmoves-agent-zero-1`` exited with code 3.

The fix needs no capability, no root and no compose change. Replacing a file by
``rename(2)`` needs write permission on the *directory*, not on the file, and
the directory is writable by the runtime uid on the nodes this targets. So,
before the runtime starts, each file the migration writes that the runtime uid
cannot write is copied byte-for-byte to a temporary file in the same directory
and renamed over the original. The content is unchanged; the new file belongs
to the runtime uid.

Mode rule (shared with ``tools/models/models_sync.py``): never grant more than
the directory already grants. In a world-writable directory without the sticky
bit anyone can already replace the file, so 0o666 grants nothing new and keeps
the host-side writers (git, a0-model-sync) working in place too. In any other
directory the existing permission bits are kept, plus owner read/write.

Scope is deliberately the two global ``_model_config`` files only. Credentials
(``usr/.env``, ``usr/plugins/_oauth``) are never touched.
"""
from __future__ import annotations

import contextlib
import logging
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger("pmoves.agent_zero.usr_writable")

#: Files the upstream startup migration writes in place, relative to ``usr``.
MODEL_CONFIG_FILES = (
    Path("plugins") / "_model_config" / "presets.yaml",
    Path("plugins") / "_model_config" / "config.json",
)


@dataclass(frozen=True)
class Outcome:
    """What happened to one file.

    ``action`` is one of:
      * ``absent``  - no such file; nothing created.
      * ``skipped`` - not a regular file (a symlink is never followed).
      * ``ok``      - already writable by this uid; untouched.
      * ``rehomed`` - replaced by an identical copy this uid owns.
      * ``blocked`` - not writable and not replaceable; A0 will hit EACCES.
    """

    path: Path
    action: str
    detail: str = ""


def replacement_mode(parent: Path, current_mode: Optional[int]) -> int:
    """Permission bits for a file replaced inside ``parent``.

    Never grants more than the directory already grants: 0o666 only when the
    directory is world-writable without the sticky bit (anyone can already
    replace the file there). Otherwise keep the existing bits plus owner rw;
    a brand-new file gets the process umask, as ``open(path, "w")`` would.
    """
    dir_mode = parent.stat().st_mode
    if dir_mode & stat.S_IWOTH and not dir_mode & stat.S_ISVTX:
        return 0o666
    if current_mode is None:
        mask = os.umask(0)
        os.umask(mask)
        return 0o666 & ~mask
    return (stat.S_IMODE(current_mode) & 0o777) | 0o600


class _ChangedUnderfoot(Exception):
    """The path no longer names the regular file that was checked."""


def _read_same_regular_file(path: Path, checked: os.stat_result) -> bytes:
    """Read ``path`` only if it is still the regular file ``checked`` describes.

    Closes the check/use window: the file is opened with O_NOFOLLOW (a symlink
    swapped in after the lstat fails with ELOOP), then fstat'd so a different
    regular file swapped in is refused by inode/device mismatch. The bytes come
    from that verified descriptor, never from a second path lookup.
    """
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or (
            (opened.st_ino, opened.st_dev) != (checked.st_ino, checked.st_dev)
        ):
            raise _ChangedUnderfoot(f"{path} changed between check and open")
        chunks = []
        while True:
            chunk = os.read(fd, 1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def ensure_writable(path: Path) -> Outcome:
    """Make ``path`` writable by this uid if its directory allows it."""
    try:
        st = path.lstat()
    except FileNotFoundError:
        return Outcome(path, "absent")
    if not stat.S_ISREG(st.st_mode):
        return Outcome(path, "skipped", "not a regular file; not followed")
    if os.access(path, os.W_OK):
        return Outcome(path, "ok")

    uid = os.geteuid() if hasattr(os, "geteuid") else -1
    parent = path.parent
    if not os.access(parent, os.W_OK | os.X_OK):
        return Outcome(
            path,
            "blocked",
            f"uid {uid} can write neither the file (owner uid {st.st_uid}, "
            f"mode {oct(stat.S_IMODE(st.st_mode))}) nor its directory",
        )
    tmp: Optional[str] = None
    try:
        mode = replacement_mode(parent, st.st_mode)
        data = _read_same_regular_file(path, st)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=f".{path.name}.", suffix=".rehome")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except (OSError, _ChangedUnderfoot) as exc:
        if tmp is not None:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
        return Outcome(path, "blocked", f"replace refused or failed: {exc}")
    return Outcome(
        path,
        "rehomed",
        f"owner uid {st.st_uid} mode {oct(stat.S_IMODE(st.st_mode))} -> "
        f"owner uid {uid} mode {oct(mode)}",
    )


def ensure_model_config_writable(usr_dir: Path) -> List[Outcome]:
    """Run :func:`ensure_writable` on every file the startup migration writes.

    Logs each re-home at WARNING and each blocked file at ERROR (with the
    operator action), so the cause is in the container log rather than only
    the migration's traceback.
    """
    outcomes = [ensure_writable(usr_dir / rel) for rel in MODEL_CONFIG_FILES]
    for outcome in outcomes:
        if outcome.action == "rehomed":
            logger.warning(
                "A0 usr: %s was not writable by the runtime uid; replaced it with "
                "an identical copy the runtime owns (%s)",
                outcome.path,
                outcome.detail,
            )
        elif outcome.action == "blocked":
            logger.error(
                "A0 usr: %s is not writable by the runtime uid and cannot be "
                "replaced (%s). Agent Zero's model-config startup migration will "
                "fail with EACCES. On the host, give the file to the runtime uid "
                "or make its directory writable by it.",
                outcome.path,
                outcome.detail,
            )
    return outcomes
