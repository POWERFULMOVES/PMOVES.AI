#!/usr/bin/env python3
"""Converge the Supabase JWT alias keys IN env.shared — the durable source.

THE DEFECT THIS CLOSES (register lane ops/spark-jwt-secret-reconcile-2026-12-17,
NOTE 2026-12-17T17:15:15Z, measured on SPARK):

``fill_self_generated`` (pmoves/tools/secrets_self_generated.py) converges the
Supabase JWT alias keys per role and re-mints stale ones — but its caller
(``secrets_sync``) writes only the funnel's OUTPUTS (the tier env files). The
durable source — env.shared, re-exported into the CGP bundle by chit-export —
keeps whatever it had, so every later rotate -> chit-export -> funnel round
re-imports stale material and re-mints from scratch: a never-converging
treadmill (kong_stale_for_env measured three times; copy-rotates destroyed by
the next funnel).

THE FIX: run the SAME decision function (``fill_self_generated`` itself — one
decision, two surfaces, so the durable source and the tier files can never
disagree about what is live) against the env.shared map, BEFORE the bundle is
sealed, and write every label whose durable value moves back through
``bootstrap_env.rotate_secret`` — the same surgical single-line writer
``make secrets-rotate`` uses. No hand edits, ever. Placement is the whole
point: this step runs inside ``make secrets-funnel`` AFTER
secrets-ensure-generated and BEFORE secrets-funnel-sync, whose chit-export
prerequisite encodes env.shared into the CGP bundle. Converge the source
first, and the sealed bundle carries live keys; the in-funnel
``fill_self_generated`` pass then finds a live donor per role and ADOPTS (a
no-op), the tier files materialize the same converged values, and the next
funnel round is a no-op by construction.

SECRETS_ENSURE_KEYS deliberately excludes the JWT keys because they need
DERIVATION, not random material (mk/codex.mk above the list) — this step is
that derivation road for the durable source.

SUPABASE_KEY is never written, present or absent: the label is oversubscribed
(readers document it as anon and as a service key, most write with it, none
asserts a role) while the role map calls it service_role, so a write would
pick a side in an undecided question. See EXCLUDED_KEYS; that part of the
role map still awaits adjudication.

Gates and announcements are inherited, not reinvented:

* rewrite gates — a value is rewritten only when this node minted it
  (HS256 signature verifies under one of this node's JWT secrets) AND this
  node's compose Supabase is the verifier (``SUPABASE_RUNTIME=compose``
  stated, local URLs; the compose service-name set is loaded exactly like
  ``secrets_sync.main`` loads it). Anything else — cloud, peer, Supabase CLI
  stack, RS256/ES256, opaque ``sb_*`` — is left in env.shared and announced
  by NAME, never rewritten;
* announcements — ``secrets_sync.announce_jwt_events`` prints the closed
  EVENT_* vocabulary (labels, roles, actions, reasons — never values), the
  compose consumers of the converged keys, and the recreate Known Roads. A
  re-mint that is not written on this run (dry run, failed write) is
  reported NOT WRITTEN, never as a reason to recreate.

The ``SUPABASE_JWT_SECRET`` mirror that ``fill_self_generated`` applies in
memory is deliberately NOT written back: a ``${JWT_SECRET}`` ref in
env.shared is legitimate indirection (chit_encode excludes whole-value refs
from the bundle, and every verifier resolves
``${SUPABASE_JWT_SECRET:-${JWT_SECRET}}`` itself). Only the JWTs minted OVER
the secret must be literals at the source.

Writes are N sequential single-line surgical replaces. A crash mid-way leaves
a partially converged file whose every written value is individually live —
strictly better than before, and the next run completes it.

Run via ``make -C pmoves secrets-jwt-converge-durable``. ``--dry-run`` reports
what would converge and writes nothing.
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

PMOVES = Path(__file__).resolve().parents[1]
REPO_ROOT = PMOVES.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

ENV_SHARED = PMOVES / "env.shared"

# SUPABASE_KEY is NEVER written to the durable source, present or absent.
# The label is oversubscribed. Its readers in PMOVES-transcribe-and-fetch
# document it as the anon key in 7 places and as a service key elsewhere, most
# of them WRITE with it, and none decodes the token or asserts a role
# (measured 2026-12-20 on submodule 581e0a8: 14 readers; the earlier "about 8
# modules expecting anon" survey note of 2026-12-17 is a documentation
# convention, not a property of the source). Meanwhile the funnel's role map
# (_SUPABASE_JWT_KEYS) calls it service_role, so fill_self_generated computes
# a service_role re-mint on any node holding an anon token there -- measured
# on SPARK 2026-12-20: a zero-write dry run reported "would converge ...
# SUPABASE_KEY ... role_mismatch". Writing it would pick a side in an
# undecided question. The label keeps whatever the node holds until the role
# map is adjudicated. tools/promote_jwt_tiers.py (PR 3604) excludes it for the
# same reason. The funnel's in-memory pass still fills an absent SUPABASE_KEY
# into the tier OUTPUTS; that is pre-existing behaviour and belongs to the
# same adjudication.
EXCLUDED_KEYS = frozenset({"SUPABASE_KEY"})

# The context keys the verifier gate judges, and where each came from -- the
# same keys/sources secrets_sync.runtime_context builds (shell env wins over
# the map, INCLUDING set-but-empty). Inlined here so plan() stays importable
# without yaml; the strings must stay identical to secrets_sync._SOURCES
# because announce_jwt_events prints them verbatim.
_CONTEXT_KEYS = ("SUPABASE_RUNTIME", "SUPABASE_URL", "SUPABASE_REST_URL")
_SOURCES = ("shell env", "secret map", "unset")


@dataclass
class DurablePlan:
    """What the durable step would do. ``changes`` maps label -> the converged
    value env.shared should carry; it is the entire write set."""

    status: str  # "missing" | "skipped" | "planned"
    events: list = field(default_factory=list)  # fill_self_generated events
    changes: dict = field(default_factory=dict)
    context: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)


def _load_rotate_secret():
    """bootstrap_env.rotate_secret via importlib -- the sanctioned env.shared
    writer (``make secrets-rotate`` uses it). Same pattern as derive_nats_url."""
    name = "pmoves_bootstrap_env"
    if name in sys.modules:
        return sys.modules[name].rotate_secret
    spec = importlib.util.spec_from_file_location(name, PMOVES / "scripts" / "bootstrap_env.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load pmoves/scripts/bootstrap_env.py")
    mod = importlib.util.module_from_spec(spec)
    # Register before exec: bootstrap_env's @dataclass resolves its own module
    # through sys.modules at class-creation time.
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod.rotate_secret


def _compose_context() -> tuple:
    """``(local_services, compose_docs)`` for the verifier gate -- the SAME
    compose service-name set ``secrets_sync.main`` passes to
    fill_self_generated, so the durable step's gates are exactly the funnel's.
    ``(None, None)`` when compose parsing is unavailable: fill_self_generated
    then counts only loopback as local and REFUSES rather than over-writes
    (fail-closed)."""
    try:
        from pmoves.tools.secrets_self_generated import compose_service_names
        from pmoves.tools.secrets_sync import load_compose_docs

        docs, _skipped = load_compose_docs(out=io.StringIO())
    except Exception:
        return None, None
    if not docs:
        return None, None
    return compose_service_names(docs), docs


def plan(env_path: Path = ENV_SHARED, *, environ: dict, local_services=None) -> DurablePlan:
    """Decide the durable convergence. Pure: reads the file, writes nothing.

    ``changes`` holds exactly the JWT alias labels whose value in env.shared
    moves, each mapped to the converged value. Everything else about the run
    (refusals, adoptions) is described by ``events`` in the closed vocabulary.
    """
    from pmoves.tools._secrets_common import parse_env_file
    from pmoves.tools.secrets_self_generated import (
        _SUPABASE_JWT_KEYS,
        fill_self_generated,
        verifier_secret,
    )

    if not env_path.exists():
        return DurablePlan(status="missing")
    vals = parse_env_file(env_path)
    context = {**vals, **environ}
    sources = {
        k: ("shell env" if k in environ else "secret map" if k in vals else "unset")
        for k in _CONTEXT_KEYS
    }
    if not verifier_secret(vals):
        return DurablePlan(status="skipped", context=context, sources=sources)
    events: list = []
    converged = fill_self_generated(vals, context=context, events=events, local_services=local_services)
    # Write back ONLY the JWT alias labels, and only where the durable value
    # actually moves. Absent labels move (filled), stale ones move (reminted,
    # or converged onto the role key); a refused or divergent-foreign label
    # keeps its value, so it produces no change and no write.
    changes = {
        lb: converged[lb]
        for lb in sorted(_SUPABASE_JWT_KEYS)
        if lb not in EXCLUDED_KEYS and converged.get(lb) != vals.get(lb)
    }
    return DurablePlan(status="planned", events=events, changes=changes, context=context, sources=sources)


def apply_changes(env_path: Path, changes: dict) -> tuple:
    """Write every change through bootstrap_env.rotate_secret.

    Returns ``(written_labels, failed_labels)``. Each label is an independent
    single-line surgical replace; a mid-way crash leaves the earlier writes in
    place (each individually live) and the next run completes the rest.
    Values are never logged -- rotate_secret returns the value and it is
    dropped on the floor here.
    """
    rotate = _load_rotate_secret()
    written: list = []
    failed: list = []
    for label in sorted(changes):
        try:
            rotate(label, value=changes[label], env_path=env_path)
        except (ValueError, FileNotFoundError) as exc:
            # rotate_secret's messages name the KEY and the reason, never a value.
            print(f"[jwt-durable-converge] write failed for {label}: {exc}", file=sys.stderr)
            failed.append(label)
            continue
        written.append(label)
    return set(written), failed


def announce(
    durable_plan: DurablePlan,
    *,
    written: set,
    failed: list,
    dry_run: bool,
    local_services=None,
    docs=None,
    out=None,
) -> None:
    """Announce by NAME only. The funnel's own announcement machinery
    (announce_jwt_events) prints the closed-vocabulary events, the compose
    consumers and the recreate roads; the durable step adds only what is
    durable-specific: which labels reached env.shared, and the no-op line."""
    tag = "jwt-durable-converge"
    out = out or sys.stdout  # resolved at CALL time: a default of sys.stdout
    # would bind the stream at import and prints would dodge capsys/capture.
    # written_labels filters announce_jwt_events' RE-MINTED lines to values
    # that actually reached a file on THIS run -- here that file is
    # env.shared itself. A dry run (or a failed write) leaves the label out,
    # and the machinery then reports NOT WRITTEN instead of demanding a
    # recreate for a value nothing holds yet (#3433 review r4429049880).
    try:
        from pmoves.tools.secrets_sync import announce_jwt_events
    except Exception as exc:  # pragma: no cover - broken install; say so and stop
        print(f"[{tag}] COULD-NOT-MEASURE -- announcement machinery unavailable ({exc})", file=sys.stderr)
        raise SystemExit(3) from None
    announce_jwt_events(
        durable_plan.events,
        docs=docs,
        out=out,
        context=durable_plan.context,
        sources=durable_plan.sources,
        local_services=local_services,
        written_labels=set(written),
    )
    refused = [e for e in durable_plan.events
               if e.get("label") not in EXCLUDED_KEYS and e.get("action") == "left_unchanged"]

    if dry_run:
        if durable_plan.changes:
            print(
                f"[{tag}] DRY RUN -- would converge {len(durable_plan.changes)} JWT label(s) "
                "INTO env.shared (durable source): " + ", ".join(sorted(durable_plan.changes)),
                file=out,
            )
        elif refused:
            print(f"[{tag}] DRY RUN -- nothing to converge: {len(refused)} label(s) left unchanged "
                  "and announced above (not live on this node, not writable here)", file=out)
        else:
            print(f"[{tag}] DRY RUN -- env.shared already live: nothing to converge", file=out)
        return
    if failed:
        print(
            f"[{tag}] {len(failed)} label(s) NOT WRITTEN to env.shared (see failures above): "
            + ", ".join(sorted(failed)),
            file=out,
        )
    if written:
        print(
            f"[{tag}] converged {len(written)} JWT label(s) INTO env.shared (durable source): "
            + ", ".join(sorted(written)),
            file=out,
        )
        print(
            f"[{tag}] the next funnel round finds a live donor per role and adopts -- no re-mint. "
            "Recreate the consumers once (see the Known Roads above).",
            file=out,
        )
    elif not failed and not durable_plan.changes:
        # Keyed on the durable WRITE SET, not on events: an excluded label
        # (EXCLUDED_KEYS) emits an event on every run, and keying on events
        # would silence this line for good on such nodes. A REFUSED label is
        # different again: nothing was written because nothing could be, and
        # that is not "already live" (Archon review of a632712f1, 2026-12-20).
        if refused:
            print(f"[{tag}] nothing written to env.shared: {len(refused)} label(s) left unchanged "
                  "and announced above (not live on this node, not writable here)", file=out)
        else:
            print(f"[{tag}] env.shared already live -- nothing to converge (next funnel is a no-op)", file=out)


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Converge the Supabase JWT alias keys in env.shared (the durable source) "
        "before the CGP bundle is sealed."
    )
    ap.add_argument("--env-file", type=Path, default=ENV_SHARED)
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would converge; write nothing",
    )
    args = ap.parse_args(argv)
    if not args.env_file.exists():
        print(
            f"[jwt-durable-converge] COULD-NOT-MEASURE -- {args.env_file} does not exist "
            "(ensure-env-shared seeds it; run: make -C pmoves ensure-env-shared)",
            file=sys.stderr,
        )
        return 3
    local_services, docs = _compose_context()
    durable_plan = plan(args.env_file, environ=dict(os.environ), local_services=local_services)
    if durable_plan.status == "skipped":
        print(
            "[jwt-durable-converge] no verifier secret (SUPABASE_JWT_SECRET/JWT_SECRET) in "
            "env.shared -- nothing to converge"
        )
        return 0
    if args.dry_run:
        written, failed = set(), []
    else:
        written, failed = apply_changes(args.env_file, durable_plan.changes)
    announce(
        durable_plan,
        written=written,
        failed=failed,
        dry_run=args.dry_run,
        local_services=local_services,
        docs=docs,
    )
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
