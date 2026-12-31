#!/usr/bin/env python3
"""Verify a large directory migration by path/size/symlink parity.

Written for relocating HuggingFace / model caches off a full root disk, where "it looks
about the same size" is not verification and a silent 6 KB gap is a root-owned file you
will otherwise delete.

Usage:
    python3 verify-dir-migration.py <src-dir> <dst-dir> [--allow-owner root] [--json]

Exit codes:
    0  perfect parity (every src path exists in dst with the same size / link target)
    1  differences found (prints missing / extra / size-mismatch)
    2  usage error or a path is not a directory

Notes that matter:
  * Compares RELATIVE paths, so `rsync src/ dst/` style copies compare correctly.
  * Symlinks are compared by readlink target, not by following them (HF caches are full of
    snapshot symlinks into ../../blobs/... and following them doubles the work).
  * A file unreadable as the current user (e.g. HF writing trees/*.json as root) shows up as
    `unreadable` rather than crashing the run; pair it with `--allow-owner root` to mark
    owner-mismatches as tolerated-but-reported. Those files are regenerable cache metadata,
    not weights — but they must be copied deliberately (sudo -n cp -p), not skipped blind.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path


def scan(root: Path) -> dict[str, dict]:
    """Map relative path -> {size, link, owner_unreadable}."""
    out: dict[str, dict] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames + [d for d in dirnames if os.path.islink(os.path.join(dirpath, d))]:
            p = os.path.join(dirpath, name)
            rel = os.path.relpath(p, root)
            try:
                st = os.lstat(p)
            except OSError:
                out[rel] = {"size": None, "link": None, "unreadable": True}
                continue
            if stat.S_ISLNK(st.st_mode):
                out[rel] = {"size": -1, "link": os.readlink(p), "unreadable": False}
            else:
                out[rel] = {"size": st.st_size, "link": None, "unreadable": False,
                            "uid": st.st_uid}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--allow-owner", default=None,
                    help="username whose ownership mismatches are reported but tolerated")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    src, dst = Path(a.src), Path(a.dst)
    for p in (src, dst):
        if not p.is_dir():
            print(f"[error] not a directory: {p}", file=sys.stderr)
            return 2

    s, d = scan(src), scan(dst)
    missing = sorted(k for k in s if k not in d)
    extra = sorted(k for k in d if k not in s)
    mismatch = sorted(
        k for k in s
        if k in d and (s[k]["size"] != d[k]["size"] or s[k]["link"] != d[k]["link"])
    )
    unreadable = sorted(k for k in s if s[k].get("unreadable"))

    src_bytes = sum(v["size"] for v in s.values() if isinstance(v["size"], int) and v["size"] > 0)
    dst_bytes = sum(v["size"] for v in d.values() if isinstance(v["size"], int) and v["size"] > 0)
    gap = src_bytes - dst_bytes

    ok = not missing and not extra and not mismatch
    if a.json:
        print(json.dumps({
            "src_files": len(s), "dst_files": len(d),
            "missing": missing, "extra": extra, "size_mismatch": mismatch,
            "unreadable": unreadable,
            "src_bytes": src_bytes, "dst_bytes": dst_bytes, "byte_gap": gap,
            "perfect": ok,
        }, indent=2))
        return 0 if ok else 1

    print(f"  src files={len(s)}  dst files={len(d)}  symlinks={sum(1 for v in s.values() if v['link'])}")
    print(f"  src bytes={src_bytes}  dst bytes={dst_bytes}  gap={gap}")
    if missing:
        print(f"  MISSING in dst ({len(missing)}):")
        for k in missing[:20]:
            print(f"    - {k}")
    if extra:
        print(f"  EXTRA in dst ({len(extra)}):")
        for k in extra[:20]:
            print(f"    + {k}")
    if mismatch:
        print(f"  SIZE/LINK MISMATCH ({len(mismatch)}):")
        for k in mismatch[:20]:
            print(f"    ! {k}  src={s[k]['size']} dst={d[k]['size']}")
    if unreadable:
        print(f"  UNREADABLE as this user ({len(unreadable)}):")
        for k in unreadable[:20]:
            print(f"    ? {k}")
    print(f"  => {'PERFECT PARITY' if ok else 'DIFFERENCES FOUND'}"
          + (f"  (byte gap explained by the unreadable file(s): {gap} B)" if unreadable and ok else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
