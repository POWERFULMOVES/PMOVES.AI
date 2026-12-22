#!/usr/bin/env python3
"""Keep every env.tier-* file's Supabase JWT alias keys equal to env.shared's.

WHY (measured on SPARK 2026-12-17..20, register lane
ops/spark-jwt-secret-reconcile-2026-12-17):

``make secrets-funnel-sync`` materialises the tier files from the CHIT
manifest, in merge mode, and only for the files the manifest targets. That
leaves two ways a tier can hold a JWT alias key that is not env.shared's:

* a tier the manifest does not target is never rewritten (env.tier-ui on
  SPARK: zero manifest targets, last written 2026-11-07);
* a targeted tier is rewritten from a stale input mapping (env.tier-supabase
  carried a different JWT secret pair).

Compose resolves --env-file arguments LAST FILE WINS and env.tier-ui is last
in TIER_ENV_FILES, so a stale tier value overrides the converged env.shared
value for EVERY service, not only that tier's. Measured consequence: the
recreated supabase-kong came up on one service key, cipher-api presented an
older one, and the live lookup was refused with HTTP 401 for three days while
cipher-health stayed green.

This is the stale-override class secrets-nats-promote closes for NATS_URL
(mk/codex.mk: "it writes most tiers but not all (env.tier-ui), and a tier's
stale NATS_URL overrides env.shared's"), so it has the same shape and sits in
the same slot: after the sync, mirror env.shared's value into every tier that
DECLARES the key. It never adds a key, never prints a value, and rewrites only
the mismatched lines, through the surgical single-line writer that
``make secrets-rotate`` uses.

What it will NOT do -- each a recorded decision, not an oversight:

* SUPABASE_KEY: deliberately excluded. The label is oversubscribed. Its 14
  readers in PMOVES-transcribe-and-fetch document it as anon in 7 places and
  as a service key elsewhere, most of them write with it, and none decodes
  the token or asserts a role (measured 2026-12-20). Overwriting it would
  pick a side in an undecided question; the role map owes it an explicit
  adjudication.
* JWT_SECRET / SUPABASE_JWT_SECRET: the mint secrets are not keys. Aligning
  them is an operator decision (register 2026-12-17T14:03:03Z) and
  ``make auth-alignment`` is their checker.
* copy a value env.shared does not hold as a usable literal (blank, a ${VAR}
  ref, a placeholder). The tier keeps what it has and the row is UNSOURCED.
* copy a JWT that is not live for its role under env.shared's own verifier
  secret (expired, foreign-signed, wrong role claim). A dead key in the
  last-wins file is the lockout, not the fix: the row is NOT_LIVE and is left
  alone. Opaque (non-JWT) keys are compared for equality only. With no
  verifier secret resolvable, liveness is UNMEASURED and equality decides,
  announced once.

``merge_shared_to_tiers.py`` is the blunt unwired sibling (every key, whole
file, no guards); ``supa-env-fix-tier-ui`` copies tier-supabase INTO tier-ui,
so it propagates whatever that generated file holds.

Run ``make -C pmoves secrets-jwt-promote``. ``make -C pmoves secrets-jwt-check``
is the read-only comparison (exit 1 on MISMATCH or NOT_LIVE).
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
import time
from pathlib import Path
from typing import NamedTuple

PMOVES = Path(__file__).resolve().parents[1]
REPO_ROOT = PMOVES.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pmoves.tools._secrets_common import (  # noqa: E402
    is_placeholder,
    is_unexpanded_ref,
    normalize_env_value,
    parse_env_file,
)
from pmoves.tools.secrets_self_generated import (  # noqa: E402
    _SUPABASE_JWT_KEYS,
    _claims,
    _exp_state,
    _hs256_verifies,
    _is_live_role_key,
    _jwt_exp_claim,
    verifier_secret,
)

ENV_SHARED = PMOVES / "env.shared"

# One vocabulary with the funnel's own role map, minus the oversubscribed
# label (module docstring). The mint secrets are not keys and never appear.
EXCLUDED_KEYS = frozenset({"SUPABASE_KEY"})
JWT_KEYS = tuple(k for k in _SUPABASE_JWT_KEYS if k not in EXCLUDED_KEYS)

# Live tier files only: env.tier-<name>, no .example / .urlencoded / backups.
_TIER_NAME = re.compile(r"^env\.tier-[A-Za-z0-9_-]+$")
_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:[:?][^}]*)?\}|\$([A-Za-z_][A-Za-z0-9_]*)")

MATCH, MISMATCH, UNSOURCED, REF, NOT_LIVE = (
    "match", "MISMATCH", "UNSOURCED", "REF", "NOT_LIVE",
)
_NOTES = {
    UNSOURCED: " (env.shared holds no usable literal; set it there, then promote)",
    REF: " (tier line is an indirection to another label; left alone)",
    NOT_LIVE: " (env.shared's key is expired, foreign-signed or wrong role for this "
              "node's verifier; fix the source, do not promote it)",
}


class Row(NamedTuple):
    """One (key, tier file, status) comparison. Never carries a value."""

    key: str
    tier: Path
    status: str
    # For NOT_LIVE rows: the NAME of the liveness property that failed
    # (expired / malformed_exp / role_mismatch / foreign_signed / not_hs256).
    # A property name, never a value.
    reason: str = ""


def tier_files(root: Path) -> list[Path]:
    """Live env.tier-* files under *root*, sorted; examples and backups excluded."""
    return sorted(p for p in root.glob("env.tier-*") if _TIER_NAME.match(p.name) and p.is_file())


def _usable(value: str | None) -> str:
    """env.shared's value as a literal, or '' when it is not one."""
    if value is None:
        return ""
    literal = normalize_env_value(value)
    if not literal.strip() or is_unexpanded_ref(literal) or is_placeholder(literal):
        return ""
    return literal


def _is_jwt_shaped(value: str) -> bool:
    """True for a three-part compact JWT; opaque keys (sb_..., random) are not."""
    parts = value.split(".")
    return len(parts) == 3 and all(parts)


def _liveness_failure(value: str, role: str, verifier: str, now: int) -> str:
    """The NAME of the first liveness property *value* fails for *role*.

    Only called for JWT-shaped values `_is_live_role_key` already judged
    not-live: the verdict is always the funnel's own helper, this only names
    the failed property, using the same underlying helpers and the same
    decision order as fill_self_generated's inline judgment. Names only --
    never a value.
    """
    exp = _jwt_exp_claim(value)
    decoded = _claims(value)
    hs256 = decoded is not None and decoded[0].get("alg") == "HS256"
    if exp is not None and exp <= now:
        return "expired"
    if _exp_state(value) == "malformed":
        return "malformed_exp"
    if hs256 and (decoded or ({}, {}))[1].get("role") != role:
        return "role_mismatch"
    if _hs256_verifies(value, verifier) is False:
        return "foreign_signed"
    return "not_hs256"


def _note(row: Row) -> str:
    """A row's status note, with the named liveness failure when there is one."""
    note = _NOTES.get(row.status, "")
    return f"{note} (liveness: {row.reason})" if row.reason else note


def _is_self_reference(key: str, text: str) -> bool:
    """True when every ${...} in *text* names *key* itself.

    ``KEY=${KEY}`` in an overriding env file is not indirection, it is a
    blank waiting for compose to resolve it; it is treated as a mismatch.
    """
    names = [a or b for a, b in _REF.findall(text)]
    return bool(names) and all(name == key for name in names)


def tier_status(env_path: Path = ENV_SHARED) -> tuple[list[Row], bool]:
    """(rows, liveness_measured) for each JWT alias key each tier declares.

    Statuses: match, MISMATCH, UNSOURCED, REF, NOT_LIVE (module docstring).
    The second element is False when no verifier secret is resolvable from
    env.shared, in which case JWT liveness could not be judged.

    A missing env file raises FileNotFoundError. It must never read as "no
    rows": a wrong --env-file path would then report a clean, converged node.
    """
    if not env_path.is_file():
        raise FileNotFoundError(f"env file not found: {env_path}")
    shared = parse_env_file(env_path)
    verifier = verifier_secret(shared)
    measured = bool(verifier)
    now = int(time.time())
    rows: list[Row] = []
    for tier in tier_files(env_path.parent):
        declared = parse_env_file(tier)
        for key in JWT_KEYS:
            if key not in declared:
                continue
            want = _usable(shared.get(key))
            have = normalize_env_value(declared[key])
            role = _SUPABASE_JWT_KEYS[key]
            judgeable = _is_jwt_shaped(want) and measured
            if not want:
                status, reason = (UNSOURCED if have else MATCH), ""
            elif have == want and (
                not judgeable or _is_live_role_key(want, role, verifier, now)
            ):
                status, reason = MATCH, ""
            elif have != want and is_unexpanded_ref(have) and not _is_self_reference(key, have):
                status, reason = REF, ""
            elif judgeable and not _is_live_role_key(want, role, verifier, now):
                # Dead is dead in EITHER direction. Differing values were
                # already NOT_LIVE here; the equality branch used to skip the
                # judgment, so env.shared and a tier carrying the SAME dead
                # token read as match and --check exited 0 for credentials no
                # service can use (P2, chatgpt-codex-connector, #3647). A LIVE
                # source with a differing tier value is still a MISMATCH
                # (promote can fix it).
                status = NOT_LIVE
                reason = _liveness_failure(want, role, verifier, now)
            else:
                status, reason = MISMATCH, ""
            rows.append(Row(key, tier, status, reason))
    return rows, measured


def promote(env_path: Path = ENV_SHARED) -> list[Row]:
    """Copy env.shared's value over each MISMATCHED tier line. Never prints a value.

    UNSOURCED, REF and NOT_LIVE rows are left alone; each is a case where
    copying env.shared's value would make the tier worse or is impossible.
    """
    shared = parse_env_file(env_path)
    rotate_secret = _rotate_secret()
    fixed: list[Row] = []
    rows, _measured = tier_status(env_path)
    for row in rows:
        if row.status == MISMATCH:
            rotate_secret(row.key, value=_usable(shared.get(row.key)), env_path=row.tier)
            fixed.append(row)
    return fixed


def _rotate_secret():
    """bootstrap_env.rotate_secret, loaded the way derive_nats_url loads it."""
    name = "pmoves_bootstrap_env"
    if name in sys.modules:
        return sys.modules[name].rotate_secret
    spec = importlib.util.spec_from_file_location(name, PMOVES / "scripts" / "bootstrap_env.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load pmoves/scripts/bootstrap_env.py")
    module = importlib.util.module_from_spec(spec)
    # Register before exec: bootstrap_env's @dataclass resolves its own module
    # through sys.modules at class-creation time.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module.rotate_secret


def main(argv: list[str] | None = None) -> int:
    """--check compares (exit 1 on MISMATCH / NOT_LIVE); --promote rewrites."""
    parser = argparse.ArgumentParser(
        description="Mirror env.shared's Supabase JWT alias keys into every env.tier-* "
                    "file that declares them. Never prints a value.")
    parser.add_argument("--env-file", type=Path, default=ENV_SHARED)
    parser.add_argument("--dry-run", action="store_true",
                        help="with --promote: print the rows that would be rewritten; write nothing")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true",
                      help="compare tier files' JWT alias keys with env.shared")
    mode.add_argument("--promote", action="store_true",
                      help="mirror env.shared's JWT alias keys into tier files")
    args = parser.parse_args(argv)

    try:
        rows, measured = tier_status(args.env_file)
    except FileNotFoundError as exc:
        # Measured on SPARK 2026-12-20: a relative --env-file that did not
        # exist from the caller's cwd read as "no rows", exit 0.
        print(f"jwt-tier: FAIL {exc} (pass --env-file <pmoves>/env.shared); nothing was read or written")
        return 2

    if not measured and any(r.status in (MISMATCH, NOT_LIVE) for r in rows):
        print("jwt-tier: WARN no verifier secret resolvable in env.shared; "
              "JWT liveness UNMEASURED, equality decides")

    if args.check:
        for row in rows:
            print(f"jwt-tier-check: {row.key} {row.tier.name} {row.status}{_note(row)}")
        if not rows:
            print("jwt-tier-check: no tier file declares a JWT alias key")
        return 1 if any(r.status in (MISMATCH, NOT_LIVE) for r in rows) else 0

    if args.dry_run:
        # The same tier_status decides what --promote writes: the MISMATCH rows.
        for row in rows:
            if row.status == MISMATCH:
                print(f"jwt-tier-promote: would rewrite {row.key} in {row.tier.name} (value not shown)")
        if not any(r.status == MISMATCH for r in rows):
            print("jwt-tier-promote: nothing to rewrite; every tier file already matches env.shared")
        for row in rows:
            if row.status in (UNSOURCED, REF, NOT_LIVE):
                print(f"jwt-tier-promote: would leave alone {row.key} {row.tier.name} {row.status}"
                      f"{_note(row)}")
        print("jwt-tier-promote: DRY RUN - no writes")
        return 0

    fixed = promote(args.env_file)
    for row in fixed:
        print(f"jwt-tier-promote: {row.key} -> {row.tier.name} (value not shown)")
    if not fixed:
        print("jwt-tier-promote: every tier file already matches env.shared")
    for row in rows:
        if row.status in (UNSOURCED, REF, NOT_LIVE):
            print(f"jwt-tier-promote: left alone {row.key} {row.tier.name} {row.status}"
                  f"{_note(row)}")

    # Verify after writing: a rewrite that did not land must fail the road.
    after, _ = tier_status(args.env_file)
    unresolved = [r for r in after if r.status == MISMATCH]
    if unresolved:
        for row in unresolved:
            print(f"jwt-tier-promote: FAILED {row.key} {row.tier.name} still MISMATCH after write")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
