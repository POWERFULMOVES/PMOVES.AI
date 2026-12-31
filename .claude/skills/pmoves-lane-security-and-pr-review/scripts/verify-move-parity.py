#!/usr/bin/env python3
"""Verify a copy before you delete the source.

Why this exists: relocating a large cache (model weights, HF caches, artifacts) is
copy -> verify -> repoint -> delete. The delete is the only irreversible step, and the
usual failure is that `rsync` exits 23 part-way (a root-owned file, a vanished temp
name) while the bulk transfer succeeded, so a byte-count glance says "fine".

This compares the two trees by RELATIVE PATH and SIZE, which catches:
  - files rsync silently skipped (permission, race, path length)
  - files the copy has that the source does not (stale destination content)
  - truncated files (same path, wrong size)

Symlinks are compared as links, not followed.

Usage:
    python3 verify-move-parity.py <src-dir> <dst-dir> [--delete-source]

Exit codes: 0 = exact parity, 1 = differences (report printed), 2 = usage error.
With --delete-source it only deletes when parity is exact, and it prints the freed
bytes before doing so. Prefer running it WITHOUT that flag first.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys


def scan(root: str) -> dict[str, int]:
    """Relative path -> size. Symlinks map to -1, unreadable entries to -2."""
    out: dict[str, int] = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            if os.path.islink(full):
                out[rel] = -1
                continue
            try:
                out[rel] = os.path.getsize(full)
            except OSError:
                out[rel] = -2
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument(
        "--delete-source",
        action="store_true",
        help="delete src ONLY if parity is exact (irreversible)",
    )
    args = ap.parse_args()

    for path in (args.src, args.dst):
        if not os.path.isdir(path):
            print(f"error: not a directory: {path}", file=sys.stderr)
            return 2
    if os.path.islink(args.src) or os.path.islink(args.dst):
        print("error: source/destination must not be symlinks", file=sys.stderr)
        return 2

    a, b = scan(args.src), scan(args.dst)
    missing = sorted(k for k in a if k not in b)
    extra = sorted(k for k in b if k not in a)
    mismatch = sorted(k for k in a if k in b and a[k] != b[k])

    total = sum(v for v in a.values() if v > 0)
    print(f"  src files={len(a):,}  dst files={len(b):,}  bytes(src)={total:,}")
    print(
        f"  missing={len(missing)}  extra={len(extra)}  size-mismatch={len(mismatch)}"
    )
    for label, rows in (("MISSING", missing), ("EXTRA", extra), ("MISMATCH", mismatch)):
        for rel in rows[:20]:
            detail = f" (src={a.get(rel)} dst={b.get(rel)})" if label == "MISMATCH" else ""
            print(f"    {label}: {rel}{detail}")
        if len(rows) > 20:
            print(f"    {label}: ... {len(rows) - 20} more")

    if missing or extra or mismatch:
        print("\n  NOT at parity — do not delete the source.")
        return 1

    print("\n  exact parity")
    if args.delete_source:
        freed = sum(v for v in a.values() if v > 0)
        print(f"  deleting {args.src} (frees ~{freed / 2**30:.1f} GiB)")
        shutil.rmtree(args.src)
        print("  deleted")
    else:
        print(f"  source kept: {args.src}")
        print("  repoint consumers (env/compose), then delete separately:")
        print(f"    rm -rf {args.src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
