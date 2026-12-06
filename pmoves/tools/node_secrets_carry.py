#!/usr/bin/env python3
"""Carry this node's sovereign Supabase secrets from an older checkout, unseen.

Why this exists. Since #3498 the Supabase JWT secret and the database password
are node-sovereign: the CHIT bundle does not ship them, every node keeps its
own. That is right for the fleet and leaves one gap. When a node moves its
stack to a NEW checkout (the 4090 moving off OneDrive to C:\\dev, 2026-11-30),
the new checkout's ``ensure-env-shared`` invents fresh values, and the
existing database volume still holds the old ones. Postgres role passwords
are fixed at volume init, so recreating Supabase from the new checkout locks
every service out of its own data, and every key minted under the old JWT
secret stops verifying.

This copies exactly two groups, and only after proving which value is live:

* JWT secret -> ``JWT_SECRET`` and ``SUPABASE_JWT_SECRET`` (both, same value:
  that also closes the split that ``cipher-auth-check`` warns about). The
  value carried is the one the RUNNING PostgREST verifies with.
* DB password -> ``SUPABASE_DB_PASSWORD`` and ``POSTGRES_PASSWORD`` (canonical
  pair, brand_defaults.py aligns them). The value carried is the one the
  RUNNING db container was started with.

Nothing about a value reaches stdout, stderr or argv: output names keys, files
and verdicts only. The target is rewritten one line per key, every other line
kept byte-for-byte, atomically. The anon/service_role keys are NOT copied:
the next funnel run re-mints them under the carried secret
(secrets_sync.fill_self_generated), which also replaces expired ones.

Run it through Make (the operator runs it; it reads zero-access env files):

    make -C pmoves secrets-node-carry FROM=<old checkout>/pmoves DRY_RUN=1
    make -C pmoves secrets-node-carry FROM=<old checkout>/pmoves
    make -C pmoves secrets-funnel-sync-from-bundle
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

PMOVES_DIR = Path(__file__).resolve().parents[1]
if str(PMOVES_DIR.parent) not in sys.path:
    sys.path.insert(0, str(PMOVES_DIR.parent))

from pmoves.tools._secrets_common import (
    is_placeholder,
    normalize_env_value,
)

SOURCE_FILES = ("env.shared", ".env.local", ".env")

# (label, source keys in preference order, keys to write, live container, live var)
GROUPS: tuple[tuple[str, tuple[str, ...], tuple[str, ...], str, str], ...] = (
    ("JWT secret", ("SUPABASE_JWT_SECRET", "JWT_SECRET"),
     ("JWT_SECRET", "SUPABASE_JWT_SECRET"),
     "pmoves-supabase-postgrest-1", "PGRST_JWT_SECRET"),
    ("DB password", ("SUPABASE_DB_PASSWORD", "POSTGRES_PASSWORD"),
     ("SUPABASE_DB_PASSWORD", "POSTGRES_PASSWORD"),
     "pmoves-supabase-db-1", "POSTGRES_PASSWORD"),
)

LiveReader = Callable[[str, str], str | None]


def _read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def _parse(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in _read(path).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        line = line.removeprefix("export ")
        key, value = line.split("=", 1)
        out[key.strip()] = normalize_env_value(value)
    return out


def candidates(from_dir: Path, keys: Sequence[str]) -> list[tuple[str, str, str]]:
    """(file, key, value) for every real value of ``keys`` under ``from_dir``."""
    found: list[tuple[str, str, str]] = []
    for name in SOURCE_FILES:
        values = _parse(from_dir / name)
        for key in keys:
            value = values.get(key)
            if value and not is_placeholder(value) and "${" not in value:
                found.append((name, key, value))
    return found


def docker_live(container: str, var: str) -> str | None:
    try:
        proc = subprocess.run(["docker", "exec", container, "printenv", var],
                              check=False, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = proc.stdout.strip()
    return value if proc.returncode == 0 and value else None


def choose(cands: list[tuple[str, str, str]], live: str | None,
           require_live: bool) -> tuple[tuple[str, str, str] | None, str]:
    """Pick the source value to carry; return (choice, verdict)."""
    if not cands:
        return None, "no real value in the source checkout"
    if live is not None:
        for c in cands:
            if c[2] == live:
                return c, "matches the running stack"
        return None, ("no source value matches the running stack: the old checkout "
                      "is not what this stack was started from")
    if require_live:
        return None, "running stack not readable (is it up?); pass --no-live-check to trust the source"
    if len({c[2] for c in cands}) != 1:
        return None, "source values disagree and there is no running stack to arbitrate"
    return cands[0], "UNVERIFIED (no live check): source values agree"


def upsert_many(path: Path, updates: dict[str, str]) -> list[str]:
    """Set each key, touching only its line; return the keys whose value changed."""
    text = _read(path) if path.exists() else ""
    lines = text.splitlines(keepends=True)
    eol = "\r\n" if "\r\n" in text else "\n"
    changed: list[str] = []
    for key, value in updates.items():
        idx = None
        for i, line in enumerate(lines):
            s = line.lstrip()
            s = s.removeprefix("export ")
            if s.split("=", 1)[0].strip() == key and "=" in s and not s.startswith("#"):
                idx = i
                break
        entry = f"{key}={value}"
        if idx is None:
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += eol
            lines.append(entry + eol)
            changed.append(key)
            continue
        old = lines[idx]
        ending = old[len(old.rstrip("\r\n")):] or eol
        current = normalize_env_value(old.rstrip("\r\n").split("=", 1)[1])
        if current != value:
            lines[idx] = entry + ending
            changed.append(key)
    if changed:
        tmp = path.with_name(f".{path.name}.carry.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write("".join(lines))
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()
    return changed


def main(argv: list[str] | None = None, live: LiveReader = docker_live) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="src", required=True,
                    help="the OLD checkout's pmoves/ directory")
    ap.add_argument("--to", default=str(PMOVES_DIR / "env.shared"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-live-check", action="store_true",
                    help="stack is down: carry only if the source values agree")
    args = ap.parse_args(argv)

    src = Path(args.src).expanduser().resolve()
    target = Path(args.to).expanduser().resolve()
    if not src.is_dir():
        print(f"error: --from {src} is not a directory", file=sys.stderr)
        return 2
    if src == target.parent:
        print("error: --from is this checkout; nothing to carry", file=sys.stderr)
        return 2

    updates: dict[str, str] = {}
    failed = False
    for label, src_keys, write_keys, container, var in GROUPS:
        cands = candidates(src, src_keys)
        live_value = None if args.no_live_check else live(container, var)
        choice, verdict = choose(cands, live_value, require_live=not args.no_live_check)
        where = ", ".join(f"{f}:{k}" for f, k, _ in cands) or "none"
        if choice is None:
            print(f"REFUSED {label}: {verdict} (source keys seen: {where}; "
                  f"live {container}:{var})", file=sys.stderr)
            failed = True
            continue
        print(f"{label}: carry {choice[0]}:{choice[1]} -> {', '.join(write_keys)} ({verdict})")
        for key in write_keys:
            updates[key] = choice[2]
    if failed:
        print(f"nothing written to {target}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"DRY RUN: {target} not touched")
        return 0
    changed = upsert_many(target, updates)
    updates.clear()
    print(f"CARRIED into {target}: changed {', '.join(changed) or 'nothing (already equal)'}")
    print("next: make -C pmoves secrets-funnel-sync-from-bundle  "
          "(re-mints anon/service_role under the carried secret)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
