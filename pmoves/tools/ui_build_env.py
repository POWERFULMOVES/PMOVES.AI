#!/usr/bin/env python3
"""Source pmoves-ui's two NEXT_PUBLIC build args from env.shared — and refuse a stale anon key.

WHY
---
``NEXT_PUBLIC_SUPABASE_URL`` / ``NEXT_PUBLIC_SUPABASE_ANON_KEY`` are inlined into
the Next.js bundle at BUILD time, so the image bakes whatever the build was
handed (measured: ``pmoves/tools/lane3-evidence/01_pmoves_ui_health.json`` —
"/api/health" degraded with "No suitable key or wrong key type" after the env
was fixed but the image was not rebuilt). PR #2261 added the build args to
``docker-compose.ui.yml`` only; PR #2275 regenerated that overlay and deleted
them; #3638 / #3650 restore them in both compose files.

The restored hunk read its value from compose interpolation:

    NEXT_PUBLIC_SUPABASE_ANON_KEY: ${SUPABASE_ANON_KEY:-${ANON_KEY:-${SUPABASE_PUBLISHABLE_KEY:-}}}

i.e. from the ``--env-file`` chain, which is LAST FILE WINS with ``env.tier-ui``
last (#3604). On a node whose ``env.tier-ui`` still holds a pre-rotation key,
that bakes the STALE key into the image. The durable source is env.shared
("the CGP bundle + env.shared is converged; the tiers are not", #3604).

WHAT THIS DOES
--------------
``--check`` (the default) reads ONLY the durable source — ``env.shared``, or
``env.shared.example`` when it is absent, the same fallback the Makefile's
``PRIMARY_ENV_FILE`` uses — and never a tier file. It resolves

    UI url    NEXT_PUBLIC_SUPABASE_URL, else SUPABASE_URL, else http://localhost:8000
              (the UI's own fallback order: ``NEXT_PUBLIC_X || X``)
    anon key  SUPABASE_ANON_KEY, else ANON_KEY, else SUPABASE_PUBLISHABLE_KEY
              (the order the old compose expression used), following whole-value
              ``${VAR}`` pointers within the same file

and judges the anon key under env.shared's OWN verifier
(``secrets_self_generated.verifier_secret`` — ``${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}``,
the precedence PostgREST / GoTrue / Realtime use):

    LIVE      HS256, role=anon, unexpired, and the signature verifies under that secret
    OPAQUE    cannot be judged locally and is NOT evidence of staleness: a new-model
              ``sb_publishable_*`` key, an asymmetrically-signed JWT (a hosted project's),
              or no JWT secret in env.shared to verify against. Accepted because it comes
              from the durable source; every build says so.
    REFUSED   empty, a placeholder, an unexpanded ``${VAR}``; a malformed JWT; expired;
              wrong role; an unsigned or unknown-alg JWT; an ``sb_secret_*`` key (it would
              be inlined into a public bundle); or an HS256 signature that does NOT verify
              under env.shared's secret — a key minted under an older secret, which is
              exactly the stale key.

``-- <command...>`` runs the command only after a passing check, with the three
variables below in its ENVIRONMENT (never its argv, so nothing lands in ``ps``):

    UI_BUILD_SUPABASE_URL
    UI_BUILD_SUPABASE_ANON_KEY
    UI_BUILD_SUPABASE_ANON_KEY_SHA256   sha256 of the verified key

Compose's build args read ONLY those names (shell env outranks every
``--env-file``), so the last-wins chain is not consulted at all, and the
Dockerfile's ``scripts/check-supabase-build-env.mjs`` refuses any non-empty key
whose digest is not the one verified here. A raw ``docker compose build``
outside this gate therefore gets no key and bakes the build-phase placeholders
— visibly broken, never silently stale.

Never prints a value. Exit 0 = ok, 1 = refused, 2 = usage.
Run via ``make -C pmoves ui-build-check`` / ``ui-build`` / ``up-ui``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Mapping, Tuple

PMOVES = Path(__file__).resolve().parents[1]
REPO_ROOT = PMOVES.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pmoves.tools._secrets_common import (  # noqa: E402
    force_utf8_stdio,
    is_placeholder,
    is_unexpanded_ref,
    parse_env_file,
)
# Private helpers of the canonical verifier, imported on purpose: "verifies under
# env.shared's own verifier" must mean the SAME predicate the secrets funnel uses
# to decide whether a key is this node's (secrets_self_generated.fill_self_generated).
from pmoves.tools import secrets_self_generated as ssg  # noqa: E402

ENV_SHARED = PMOVES / "env.shared"
ENV_SHARED_EXAMPLE = PMOVES / "env.shared.example"
DEFAULT_URL = "http://localhost:8000"
ANON_ROLE = "anon"

URL_LABELS = ("NEXT_PUBLIC_SUPABASE_URL", "SUPABASE_URL")
ANON_LABELS = ("SUPABASE_ANON_KEY", "ANON_KEY", "SUPABASE_PUBLISHABLE_KEY")

EXPORT_URL = "UI_BUILD_SUPABASE_URL"
EXPORT_KEY = "UI_BUILD_SUPABASE_ANON_KEY"
EXPORT_DIGEST = "UI_BUILD_SUPABASE_ANON_KEY_SHA256"

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2

LIVE = "LIVE"
OPAQUE = "OPAQUE"
REFUSED = "REFUSED"

_PREFIX = "ui-build-env:"
_REF_NAME = re.compile(r"^\$\{?\s*([A-Za-z_][A-Za-z0-9_]*)")
_MAX_REF_HOPS = 4
# Asymmetric algorithms a hosted Supabase project may sign with. This node holds
# only a symmetric secret, so those cannot be checked here — but they are real
# signatures. Anything else (``none``, an unknown alg) is not a key anyone verifies.
_ASYMMETRIC_ALGS = frozenset(
    {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"}
)


def durable_env_file(explicit: Path | None = None) -> Path:
    """Return the file to read: the one given, else env.shared, else its .example."""
    if explicit is not None:
        return explicit
    return ENV_SHARED if ENV_SHARED.is_file() else ENV_SHARED_EXAMPLE


def _follow_refs(value: str, values: Mapping[str, str], hops: int = 0) -> str:
    """Follow a whole-value ``${VAR}`` / ``$VAR`` pointer within the SAME file.

    env.shared legitimately carries forward references (``SUPABASE_ANON_KEY=${ANON_KEY}``
    defined before ``ANON_KEY``). A pointer is resolved from the file it was read
    from, never from the process environment or a tier file. A pointer that leads
    nowhere — its target is unset, or the chain is longer than ``_MAX_REF_HOPS``
    (a cycle) — is returned AS THE POINTER, so the caller sees "this is an
    unresolved reference", not "this is unset".
    """
    if not is_unexpanded_ref(value):
        return value
    if hops >= _MAX_REF_HOPS:
        return value
    match = _REF_NAME.match(value.strip())
    if match is None:
        return value
    target = values.get(match.group(1), "")
    return value if not target else _follow_refs(target, values, hops + 1)


def _pick(
    values: Mapping[str, str], labels: Tuple[str, ...], default: str, *, keep_pointer: bool = False
) -> Tuple[str, str]:
    """Return ``(value, label)``: the first label the file sets, else ``(default, "<default>")``.

    With ``keep_pointer`` an unresolved ``${VAR}`` counts as a value (the caller
    wants to refuse it BY NAME); without it the pointer reads as unset and the
    next label — or the default — is used, so a literal ``${VAR}`` can never be
    handed to the build in place of a value.
    """
    for label in labels:
        value = _follow_refs(values.get(label, ""), values)
        if value and (keep_pointer or not is_unexpanded_ref(value)):
            return value, label
    return default, "<default>" if default else "<none>"


def resolve(env_path: Path) -> Dict[str, str]:
    """Read the durable file and return ``url`` / ``anon_key`` plus where each came from.

    Only ``env_path`` is opened. A missing file is the caller's error to raise.
    """
    values = parse_env_file(env_path)
    url, url_source = _pick(values, URL_LABELS, DEFAULT_URL)
    anon_key, key_source = _pick(values, ANON_LABELS, "", keep_pointer=True)
    return {
        "env_file": env_path,
        "url": url,
        "url_source": url_source,
        "anon_key": anon_key,
        "key_source": key_source,
        "values": values,
    }


def judge_anon_key(value: str, values: Mapping[str, str], now: float | None = None) -> Tuple[str, str]:
    """Return ``(LIVE | OPAQUE | REFUSED, reason)`` for an anon key under env.shared's verifier.

    ``reason`` is safe to print: it names claims and verdicts, never the key.
    """
    now = time.time() if now is None else now
    if not value:
        return REFUSED, "env.shared sets none of " + ", ".join(ANON_LABELS)
    if is_unexpanded_ref(value):
        return REFUSED, "an unexpanded ${VAR} reference even after following it inside env.shared"
    if is_placeholder(value):
        return REFUSED, "a placeholder value"
    if value.startswith("sb_secret_"):
        # The anon key is inlined into a PUBLIC bundle. A secret key in that slot
        # would publish it to every browser.
        return REFUSED, "an sb_secret_* key can never be the anon key: it would be inlined into the public bundle"
    if value.startswith("sb_"):
        return OPAQUE, "new-model sb_publishable_* key: opaque, so its signature cannot be checked locally"
    claims = ssg._claims(value)
    if claims is None:
        if value.count(".") == 2:
            return REFUSED, "JWT-shaped but neither header nor claims decode"
        return OPAQUE, "not a JWT: opaque, so its signature cannot be checked locally"
    header, payload = claims
    role = payload.get("role")
    if role != ANON_ROLE:
        shown = role if isinstance(role, str) and len(role) <= 32 else type(role).__name__
        return REFUSED, f"role claim is {shown!r}, not {ANON_ROLE!r}"
    if ssg._exp_state(value) == "malformed":
        return REFUSED, "malformed exp claim"
    exp = ssg._jwt_exp_claim(value)
    if exp is not None and exp <= now:
        return REFUSED, f"expired {int(now - exp)}s ago"
    alg = header.get("alg")
    if alg in _ASYMMETRIC_ALGS:
        return OPAQUE, f"{alg} JWT: not verifiable with this node's symmetric JWT secret"
    if alg != "HS256":
        shown = alg if isinstance(alg, str) and len(alg) <= 16 else type(alg).__name__
        return REFUSED, f"signed with alg {shown!r}, which no Supabase verifier accepts"
    secret = ssg.verifier_secret(values)
    if not secret:
        return OPAQUE, "env.shared holds no JWT secret to verify the signature against"
    if ssg._hs256_verifies(value, secret) is True:
        return LIVE, "HS256, role=anon, unexpired, signature verifies under env.shared's JWT secret"
    return REFUSED, "HS256 signature does NOT verify under env.shared's JWT secret (minted under an older or foreign secret)"


def digest_of(value: str) -> str:
    """Return the sha256 hex digest the Dockerfile compares the baked key against."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_environment(resolved: Mapping[str, str], base: Mapping[str, str] | None = None) -> Dict[str, str]:
    """Return ``base`` (default ``os.environ``) plus the three UI_BUILD_* variables."""
    env = dict(os.environ if base is None else base)
    key = resolved["anon_key"]
    env[EXPORT_URL] = resolved["url"]
    env[EXPORT_KEY] = key
    env[EXPORT_DIGEST] = digest_of(key)
    return env


def _report(resolved: Mapping[str, str], verdict: str, reason: str) -> None:
    """Print the outcome. Names and verdicts only — never a value."""
    env_name = Path(resolved["env_file"]).name
    # Flushed: the child writes to the same stdout unbuffered, and a pipe would
    # otherwise put this verdict AFTER compose's own output in the log.
    print(f"{_PREFIX} source={env_name} (the durable file; no env.tier-* is consulted)", flush=True)
    print(f"{_PREFIX} NEXT_PUBLIC_SUPABASE_URL <- {resolved['url_source']}", flush=True)
    print(f"{_PREFIX} NEXT_PUBLIC_SUPABASE_ANON_KEY <- {resolved['key_source']} verdict={verdict}: {reason}", flush=True)


def run_checked(env_path: Path, command: List[str], now: float | None = None) -> int:
    """Judge the durable file; if it passes, run ``command`` with the UI_BUILD_* environment."""
    if not env_path.is_file():
        print(f"{_PREFIX} no durable env file at {env_path} — nothing to source the build args from", file=sys.stderr)
        return EXIT_USAGE
    resolved = resolve(env_path)
    verdict, reason = judge_anon_key(resolved["anon_key"], resolved["values"], now=now)
    _report(resolved, verdict, reason)
    if verdict == REFUSED:
        print(
            f"{_PREFIX} REFUSED - the anon key {reason}.\n"
            f"{_PREFIX}   NEXT_PUBLIC_* is inlined at build time, so baking this key would ship a broken\n"
            f"{_PREFIX}   Supabase client to every browser. Fix the durable source (env.shared) and rebuild;\n"
            f"{_PREFIX}   `make -C pmoves secrets-funnel` re-derives the anon key from the JWT secret.\n"
            f"{_PREFIX}   Nothing was built.",
            file=sys.stderr,
            flush=True,
        )
        return EXIT_REFUSED
    if not command:
        return EXIT_OK
    return subprocess.run(command, env=build_environment(resolved), check=False).returncode


def main(argv: List[str] | None = None) -> int:
    """CLI entry point: ``ui_build_env.py [--env-file PATH] [--] <command...>``."""
    force_utf8_stdio()
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(
        description="Source pmoves-ui's NEXT_PUBLIC build args from env.shared; refuse a stale anon key.",
    )
    ap.add_argument("--env-file", type=Path, default=None, help="durable env file (default: env.shared, else env.shared.example)")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="command to run after '--' once the check passes")
    args = ap.parse_args(argv)
    # REMAINDER keeps the `--` separator when it is present; both spellings are accepted.
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    return run_checked(durable_env_file(args.env_file), command)


if __name__ == "__main__":
    raise SystemExit(main())
