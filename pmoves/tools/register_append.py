#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyyaml", "pydantic>=2"]
# ///
#
# DECLARED HERE TOO, not only in the hook. This tool imports
# `claim-collision-pre.py` to run the gate's own check, and that hook needs
# PyYAML to read `identity_vocabulary.yaml`. A PEP 723 block is honoured by the
# script `uv run --script` is pointed AT, so the hook's own block does nothing
# for an interpreter chosen by this file's caller. Without it the gate degrades
# to comparing owner strings exactly, one identity that spells itself several
# ways stops recognising its own open claims, and nothing fails.
"""Append a CLAIM, RELEASE or NOTE row to the AGNOTE4482 claim register, safely.

THE SANCTIONED WRITE PATH. It exists because the collision gate now REFUSES
shell writes it cannot check, and a refusal with no alternative is a deadlock,
not a gate.

That is not a hypothetical. Four delivery agents in one session had no Write
and no Edit tool -- "Write is disabled for this session, in subagents as well
as here" -- so a shell append was the only way any of them could file a row.
Denying that path without providing this one would have stopped the fleet from
claiming work at all, which is strictly worse than the unguarded path it
replaces. The deny and this tool are one change; neither is correct alone.

What this does that a heredoc cannot:

  * READS THE CLOCK. The timestamp is generated here, so it cannot be
    postdated. A sweep of the register found 41 of 404 rows (10.1%) asserting a
    time LATER than the commit that introduced them, the worst by 5h05m, and
    361 of 404 rows (89.4%) carry `:00` seconds -- hand-rounded, not read.
    Rounding explains 22 of the 41; it cannot explain the 11 over an hour. The
    register feeds TTL-lateness arithmetic, so a postdated row makes lateness
    wrong in the direction that flatters the filer.
  * CHECKS THE LANE, using the collision gate's own functions rather than a
    second implementation that would drift from it.
  * APPENDS IN O_APPEND, so the write cannot truncate or rewrite history even
    if two nodes file at once -- and takes an EXCLUSIVE LOCK across the whole
    read-check-append, because O_APPEND orders bytes and does not order
    decisions. Without the lock two filers both read a free lane and both
    append to it, and the tool built to enforce one owner per lane produces
    two (see `register_lock`).
  * EMITS THE ROW GRAMMAR CORRECTLY -- backticked timestamp, backticked owner,
    ``branch: `x` `` where the gate can actually see it. 78 of the register's
    historical claims name no branch at all and are unenforceable as a result.

Exit codes follow this repo's doctrine (see docker_host_policy_check.py):
  0  appended
  1  refused -- the lane is held by another owner, or the content was refused
     (absorbed-expansion symptoms in the prose; nothing was written, and the
     message names the override for deliberately-quoted literal assignments)
  3  could not measure -- refused, and NOT a pass
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import importlib.util
import json
import re
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Literal

try:  # POSIX. Absent on this fleet's Windows nodes, which get the fallback below.
    import fcntl
except ImportError:  # pragma: no cover -- exercised on Windows, not here
    fcntl = None

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTER = REPO_ROOT / "pmoves" / "docs" / "AGENTS" / "AGNOTE4482PHI.t1.md"
HOOK = REPO_ROOT / ".claude" / "hooks" / "governance" / "claim-collision-pre.py"

EXIT_OK, EXIT_REFUSED, EXIT_UNMEASURED = 0, 1, 3


def _load_gate():
    """Import the collision hook so this tool checks what the gate checks.

    Deliberately the hook itself and not a copy. A sanctioned path that
    implements its own idea of a collision is a second gate that will disagree
    with the first one, and the disagreement will be discovered by whoever gets
    blocked at an inconvenient moment.
    """
    spec = importlib.util.spec_from_file_location("claim_collision_pre", HOOK)
    module = importlib.util.module_from_spec(spec)
    sys.modules["claim_collision_pre"] = module
    spec.loader.exec_module(module)
    # SAY IT ONCE, PLAINLY, AND NAME THE CONSEQUENCE. The hook's own message
    # for this is "identity vocabulary unavailable ... comparing owner strings
    # exactly, as before", which reads like a note about internals. What it
    # actually means on THIS road is that the caller's identity may not match
    # the spelling on their own open row, so a RELEASE can fail to close the
    # CLAIM it is closing and a re-CLAIM can be refused as another owner's.
    # Forced here rather than left lazy so the warning arrives before the
    # verdict it qualifies, not after.
    if module._load_lineage() is None:
        print("register-append: DEGRADED - the identity vocabulary could not be "
              "loaded (PyYAML missing from this interpreter?), so owner IDs are "
              "compared as exact strings. A RELEASE filed under a different "
              "spelling of your own ID will NOT close your CLAIM, and a re-CLAIM "
              "may be refused as another owner's lane. Run this through "
              "`make -C pmoves register-claim`, which picks an interpreter that "
              "has it.", file=sys.stderr)
    return module


def resolved_caller_identity() -> str | None:
    """THE SEAM for binding OWNER to the session's resolved identity. None today.

    On every road OWNER is SELF-ASSERTED: whatever the caller types is what
    the row says, and a row proves only the identity it was filed under (the
    gate's own header says so). The fix is to resolve the caller's identity
    from the session -- node_identity.py / PMOVES_REGISTER_IDENTITY -- and
    refuse an OWNER that does not fold to it. That arrives in a separate
    identity lane; this function is the single place it plugs in. Returning
    None means "not resolved", and every caller treats None as no check.
    """
    return None


def _owner_is_not_the_caller(gate, owner: str) -> str:
    """Why `owner` is not the resolved caller, or "" (also when unresolved)."""
    caller = resolved_caller_identity()
    if caller is None:
        return ""
    if gate.canonical_owner(owner) != gate.canonical_owner(caller):
        return (f"OWNER `{owner}` is not this session's resolved identity "
                f"`{caller}`")
    return ""


def baton_refusal(gate, owner: str, baton_from: str) -> str:
    """Why a baton by `owner` naming `baton_from` is refused, or "".

    Folded through the gate's OWN resolver, so the write road and every reader
    agree on whether two spellings are one identity.
    """
    if gate.canonical_owner(owner) == gate.canonical_owner(baton_from):
        return (f"`{owner}` and `{baton_from}` are the same identity. Closing your "
                "own lane is an ordinary release -- drop BATON_FROM.")
    return ""


def _ttl_delta(ttl: str) -> timedelta | None:
    ttl = (ttl or "").strip().lower()
    if not ttl or ttl in ("n/a", "none"):
        return None
    if ttl.endswith("h") and ttl[:-1].isdigit():
        return timedelta(hours=int(ttl[:-1]))
    if ttl.endswith("d") and ttl[:-1].isdigit():
        return timedelta(days=int(ttl[:-1]))
    raise ValueError(f"unparseable TTL {ttl!r} (use e.g. 72h, 7d, or n/a)")


# --- absorbed-expansion symptoms -------------------------------------------
#
# SYMPTOMS, NOT CAUSES. A guard inside this tool cannot catch the CAUSE of a
# shell or Make expansion, because the expansion happens BEFORE this tool is
# invoked: bash expands "${X}" inside a double-quoted SCOPE=, and make consumes
# a dollar of its own (a literal one needs doubling), so python only ever
# receives post-expansion text and never sees a dollar-brace to guard. Two
# register rows have already absorbed an expansion this way -- a make variable
# expanded into a full compose invocation with its whole env-file chain, and a
# shell parameter expansion swallowed to empty -- and the register is
# APPEND-ONLY, so both are uncorrectable. What a validator CAN do is detect
# the SYMPTOM in the text it is handed, and refuse before it is written.
#
# Thresholds calibrated against the live register (469 ledger rows at
# measurement time), not invented:
#   * longest legitimate single token in any row: 153 chars (a signature
#     string) -> LONG_TOKEN_LIMIT = 300 carries 2x margin;
#   * the empty-assignment pattern matches 3 occurrences in live rows, and all
#     three are rows deliberately QUOTING env/command text as evidence -- so
#     the refusal names --literal-assignments rather than dead-ending the one
#     legitimate use of the pattern;
#   * a compose invocation carrying >= 2 --env-file flags matches 0 live rows.
_EMPTY_ASSIGNMENT_RE = re.compile(
    r"(?<![A-Za-z0-9_`/])[A-Z][A-Z0-9_]*=(?=[\s$]|$|[,;)])")
_COMPOSE_INVOCATION_RE = re.compile(r"docker[\s+-]compose\b")
LONG_TOKEN_LIMIT = 300

# --- row shape ---------------------------------------------------------------
#
# STDLIB, AND UNCONDITIONAL. These were pydantic validators only, which meant
# the guarantee vanished wherever pydantic is absent -- and it IS absent in
# `validate-register-postdate.yml`, which installs `pytest pytest-asyncio
# pyyaml` and nothing else, as well as on any offline fleet node. A row could
# therefore be forged by exactly the environment least able to notice.
#
# So the rules live here and `build_row` always calls them. `RegisterRow` adds
# the typed surface on top and calls the same functions, so the two cannot
# disagree about what a row may contain.
ROW_KINDS = ("CLAIM", "RELEASE", "UPDATE")


def assert_no_control_characters(field: str, value: str) -> None:
    """A ledger row is ONE LINE of text.

    A newline in a field forges a second row -- every reader of this file
    parses by line, and a forged row is indistinguishable from a filed one.
    A NUL makes the whole file read as binary to grep and to GitHub, which is
    the corruption repaired in 8b040956e. TAB is allowed; it is whitespace.
    """
    bad = sorted({c for c in value if ord(c) < 0x20 and c != "\t"})
    if bad:
        raise ValueError(
            f"{field} contains control character(s) "
            + ", ".join(hex(ord(c)) for c in bad)
            + " -- a ledger row is one line of text. This is the signature of "
            "terminal output or a multi-line command captured into a field; "
            "re-file it as clean prose, or via --scope-file so it never joins "
            "a command string.")


def assert_row_shape(kind: str, owner: str, branch: str, ttl: str,
                     scope: str) -> None:
    """Everything about a row that no waiver may override.

    Prose symptoms are separate and DO have an override (see
    `assert_prose_clean`); shape does not. A control character or an
    unparseable TTL is damage under every flag.
    """
    # NOTE is INERT, not unparsed: the collision gate carries INERT_ROW_KINDS
    # = {"NOTE"} (claim-collision-pre.py:203), and register_status reads NOTE
    # rows without treating them as lanes. It is accepted here under the same
    # name so the sanctioned note path (append_note) cannot be refused by the
    # shape validator for being a kind the ledger deliberately supports.
    if kind not in ROW_KINDS and kind != "NOTE":
        raise ValueError(
            f"kind {kind!r} is not one of {', '.join(ROW_KINDS + ('NOTE',))}. Only those "
            "verbs are parsed by register_status, identity_lineage and the "
            "collision gate (NOTE as an inert, lane-free kind), so a row filed "
            "under any other one appends cleanly and is then invisible to every "
            "reader of the ledger.")
    for field, value in (("owner", owner), ("branch", branch),
                         ("ttl", ttl), ("scope", scope)):
        assert_no_control_characters(field, value)
    if not owner.strip():
        raise ValueError("owner is empty -- a row with no owner is unenforceable")
    for field, value in (("owner", owner), ("branch", branch)):
        if len(value) > LONG_TOKEN_LIMIT:
            raise ValueError(
                f"{field} is {len(value)} characters (limit {LONG_TOKEN_LIMIT};"
                " the longest legitimate token in the live register is 153)")
    _ttl_delta(ttl)  # raises on an unparseable TTL, before anything is rendered


def assert_baton_shape(kind: str, branch: str, baton_from: str) -> None:
    """The shape of a `baton-from:` row: a RELEASE naming the lane it passes.

        RELEASE `<signer>` branch: `<lane>` · baton-from: `<holder>` · scope: ...

    The row is the REGISTER part of the recorded handoff
    (KRISS_KROSS_ACCORD.md:12-16, which also asks for a Graphiti trail entry
    and a PR comment): it says who filed it, under which identity, and on
    whose behalf. Shape only -- whether
    the holder holds that lane is checked against the gate's own reading.
    """
    assert_no_control_characters("baton-from", baton_from)
    if "`" in baton_from:
        raise ValueError("baton-from may not contain a backtick -- it is "
                         "rendered inside one, and a stray backtick ends the "
                         "field early")
    if len(baton_from) > LONG_TOKEN_LIMIT:
        raise ValueError(f"baton-from is {len(baton_from)} characters (limit "
                         f"{LONG_TOKEN_LIMIT})")
    if not baton_from.strip():
        return
    if kind != "RELEASE":
        raise ValueError(f"--baton-from on a {kind} passes no lane: it is a "
                         "RELEASE field. To pick a lane UP, file the baton "
                         "RELEASE first and then your own CLAIM.")
    if not branch.strip():
        raise ValueError(
            "a baton RELEASE must name --branch. A baton passes NAMED lanes "
            "only; there is no bare baton that closes everything a peer "
            "holds.")


def expansion_symptoms(text: str) -> list[str]:
    """Every absorbed-expansion symptom found in `text`, as human strings.

    Pure and stdlib-only so enforcement never depends on an import that an
    offline interpreter may lack. `text` is scope prose or a docs block --
    free text a filer handed this tool AFTER whatever shell or make layer
    surrounded the invocation has already had its way with it.
    """
    symptoms: list[str] = []
    # ``double-backticked`` spans are a row quoting its OWN grammar; the
    # corpus strips them before branch matching for the same reason.
    scanned = _QUOTED_EXAMPLE_RE.sub(" ", text)
    for m in _EMPTY_ASSIGNMENT_RE.finditer(scanned):
        symptoms.append(
            f"empty assignment {m.group(0)!r} (uppercase name, `=`, then "
            "whitespace or end of field) -- the signature of a shell "
            "parameter expansion swallowed to empty")
    if (_COMPOSE_INVOCATION_RE.search(scanned)
            and scanned.count("--env-file") >= 2):
        symptoms.append(
            "a docker compose invocation carrying its whole --env-file chain "
            "-- the signature of a make variable expanded into a full command")
    for tok in scanned.split():
        if len(tok) > LONG_TOKEN_LIMIT:
            symptoms.append(
                f"a {len(tok)}-character single token (limit {LONG_TOKEN_LIMIT};"
                " the longest legitimate token in the live register is 153)")
    return symptoms


def assert_prose_clean(text: str, literal_assignments: bool = False) -> None:
    """Raise ValueError naming every symptom, unless explicitly overridden.

    `literal_assignments` is the escape hatch for the one legitimate use of
    the empty-assignment pattern: a row that QUOTES env or command text as
    evidence ("env.tier-ui had empty SUPABASE_ANON_KEY= entries" is a real
    row, and a bare refusal would be a dead end rather than a gate). The
    override is per-invocation and named in the refusal message, so a filer
    reaches it without reading source. It does NOT waive the compose-chain or
    long-token symptoms -- those have no legitimate quoted-literal use.
    """
    if RegisterProse is not None:
        try:
            RegisterProse(text=text, literal_assignments=literal_assignments)
        except Exception as exc:  # pydantic ValidationError subclasses ValueError
            raise ValueError(_first_refusal(exc)) from None
        return

    # Offline fallback. LOUD, because a second copy of the rules enforcing
    # silently is how two validators drift into disagreeing about what is
    # legal -- the failure this module already warns about for PyYAML.
    # THE REMEDY MUST NOT BE THE THING YOU JUST RAN. This used to say "run
    # this through `make -C pmoves register-claim`, which picks an interpreter
    # that has it" -- and register-claim expands the SAME $(REGISTER_PYTHON) as
    # register-release, whose probe tested `import yaml` and nothing else. So
    # the notice named itself as its own fix, every time, on both targets. A
    # degradation warning whose remedy is a no-op teaches people to skip
    # warnings, which costs more than the degradation it reports.
    print(f"register-append: DEGRADED - pydantic is not importable in "
          f"{sys.executable}, so prose is validated by the stdlib fallback "
          "rather than by the RegisterProse model. The two are pinned against "
          "the same fixtures, but only the model is the declared contract. "
          "Fix: install pydantic>=2 into that interpreter, or install `uv` -- "
          "the make targets prefer an interpreter carrying BOTH pyyaml and "
          "pydantic, and fall back to `uv run --script`, which reads the "
          "PEP 723 block at the top of this file and now declares both.",
          file=sys.stderr)
    symptoms = expansion_symptoms(text)
    if literal_assignments:
        symptoms = [s for s in symptoms if "empty assignment" not in s]
    if symptoms:
        raise ValueError(_expansion_refusal(symptoms))


def _expansion_refusal(symptoms: list[str]) -> str:
    """The refusal wording, in one place so both paths cannot drift apart.

    Shared WORDING, not shared verdicts: the model decides, this renders.
    """
    return (
        "the prose shows symptoms of an absorbed shell/Make expansion: "
        + "; ".join(symptoms)
        + ". The register is append-only, so a row that absorbs an expansion"
        " is UNCORRECTABLE -- refused now so it is re-filed properly. Expansion"
        " happens BEFORE this tool runs: single-quote SCOPE= at the make"
        " invocation (double quotes let the shell expand it first), or pass the"
        " prose via --scope-file / REGISTER_TEXT_FILE so it never becomes part"
        " of a command string. If these assignments are quoted LITERALLY as"
        " evidence, re-run with --literal-assignments.")


def _first_refusal(exc: Exception) -> str:
    """Unwrap pydantic's envelope back to the message a filer needs to read.

    A ValidationError renders as a multi-line report with a docs URL. That is
    right for a schema violation and wrong for this one, where the whole value
    of the refusal is the sentence telling the filer how to re-file.
    """
    errors = getattr(exc, "errors", None)
    if callable(errors):
        for err in errors():
            msg = str(err.get("msg", ""))
            # pydantic prefixes ValueError messages raised in validators.
            return msg.split("Value error, ", 1)[-1]
    return str(exc)


# THE TYPED SURFACE IS THE ENFORCEMENT, and it did not used to be.
#
# The first cut of this block wrapped `expansion_symptoms()` in a
# `@field_validator` and called the result "a pydantic layer". It validated
# nothing of its own: the model delegated to the stdlib function, so the test
# that pinned them together -- comparing `expansion_symptoms(text)` against
# `RegisterProse(text=text)` raising -- evaluated the SAME function on both
# sides and could never fail. A test that copies the logic cannot catch the
# logic breaking.
#
# The stated reason for stdlib-only enforcement does not hold either. It reads
# "the sanctioned path must run on the interpreter the Makefile picks for
# PyYAML alone, which offline may not carry pydantic" -- but
# `.github/requirements-tests.txt` installs BOTH `pydantic` and `pyyaml`, and
# that is the file the merge gate runs on. In the environment that decides
# whether this lands, pydantic is present.
#
# So the model owns the invariant and the CLI calls it. The stdlib path remains
# for a genuinely offline node, and degrades LOUDLY there rather than silently
# enforcing a second copy of the rules -- the same treatment `_load_lineage()`
# already gives a missing PyYAML a few lines up.
#
# What pydantic does NOT buy here, stated rather than papered over: no
# declarative constraint expresses "no whitespace-delimited token longer than
# N" or "no uppercase assignment followed by whitespace". Those stay validator
# bodies in any design. What the model does own is the field typing, the
# override as a real field rather than a positional flag, and one place where
# the invariant is declared.
try:
    from pydantic import (  # type: ignore[import-untyped]
        BaseModel, ConfigDict, StringConstraints, model_validator,
    )

    class RegisterProse(BaseModel):
        """Scope/docs prose carrying no absorbed-expansion symptom.

        `literal_assignments` is a field, not an argument, so the waiver
        travels with the value it applies to and shows up in the model dump
        that a caller logs. It waives ONLY the empty-assignment symptom -- the
        compose chain and the long token have no legitimate quoted use.
        """

        model_config = ConfigDict(extra="forbid")

        text: str
        literal_assignments: bool = False

        @model_validator(mode="after")
        def _no_absorbed_expansion(self) -> "RegisterProse":
            symptoms = expansion_symptoms(self.text)
            if self.literal_assignments:
                symptoms = [s for s in symptoms if "empty assignment" not in s]
            if symptoms:
                raise ValueError(_expansion_refusal(symptoms))
            return self

    class RegisterRow(BaseModel):
        """One ledger row, as typed fields rather than as a format string.

        `expansion_symptoms()` detects damage AFTER a value has been built.
        This makes a class of damage UNREPRESENTABLE instead:

        * `kind` is a `Literal`, so a row cannot be filed under a verb the
          readers do not parse. `build_row` accepted any string, and
          `register_status`/`identity_lineage` only match CLAIM/RELEASE/UPDATE
          -- so a typo produced a line that appended cleanly and was invisible
          to every reader of the ledger.
        * no field may contain a newline or a control character. The two rows
          that provoked this whole lane absorbed a shell/Make expansion; a
          multi-line compose invocation with its env-file chain cannot be a
          `branch` or an `owner` here, because the type refuses it before the
          row is rendered.
        * `ttl` must parse. It was rendered into `**TTL ... (expires ...)**`
          via `_ttl_delta`, which raises -- but only after the row string had
          already been assembled around it.

        The bounds are the measured ones: the longest legitimate single token
        in the live register is 153 characters (LONG_TOKEN_LIMIT carries 2x
        margin at 300), so 300 is the field cap too rather than a new number.
        """

        model_config = ConfigDict(extra="forbid")

        kind: Literal["CLAIM", "RELEASE", "UPDATE", "NOTE"]
        owner: Annotated[str, StringConstraints(
            strip_whitespace=True, min_length=1, max_length=LONG_TOKEN_LIMIT)]
        scope: str
        branch: Annotated[str, StringConstraints(
            strip_whitespace=True, max_length=LONG_TOKEN_LIMIT)] = ""
        ttl: Annotated[str, StringConstraints(strip_whitespace=True)] = ""
        co_owners: list[str] = []

        @model_validator(mode="after")
        def _shape_is_legal(self) -> "RegisterRow":
            # The SAME functions `build_row` calls unconditionally, so the
            # typed surface and the stdlib path cannot disagree about what a
            # row may contain. pydantic contributes the Literal, the length
            # constraints and the field typing; the control-character scan has
            # no declarative equivalent and lives in one place rather than two.
            assert_row_shape(self.kind, self.owner, self.branch, self.ttl,
                             self.scope)
            return self

        # DELIBERATELY NOT re-running expansion_symptoms() on `scope` here.
        # The CLI already validates prose through `RegisterProse`, which owns
        # the `--literal-assignments` waiver. A second check on this model
        # cannot see that waiver, so it refused the one legitimate case the
        # override exists for -- a row quoting `SUPABASE_ANON_KEY=` as
        # evidence. Two validators, one blind to the escape hatch, is how an
        # override stops working; pinned by
        # test_literal_assignments_override_files_quoted_evidence.
        #
        # What this model owns is what a waiver must never reach: the row's
        # SHAPE. A control character or an unparseable TTL is damage under
        # every override.

except ImportError:  # pragma: no cover -- exercised only off-venv
    RegisterProse = None  # type: ignore[assignment,misc]
    RegisterRow = None  # type: ignore[assignment,misc]


def build_row(
    kind: str,
    owner: str,
    branch: str,
    scope: str,
    ttl: str = "",
    co_owners: list[str] | None = None,
    now: datetime | None = None,
    baton_from: str = "",
) -> str:
    """Render one register row. Pure, so the tests can pin the grammar.

    Validation happens BEFORE rendering, through `RegisterRow`, so a field that
    cannot legally appear in a row never becomes part of a row string. The
    previous order assembled the line first and validated fragments of it
    afterwards -- `_ttl_delta` raised only once the row was already built
    around the bad TTL, and `kind` was never checked at all.
    """
    # UNCONDITIONAL. Not inside the `RegisterRow is not None` branch, because
    # pydantic is absent in validate-register-postdate.yml and on offline
    # nodes, and a row's shape must hold there too.
    assert_row_shape(kind, owner, branch, ttl, scope)
    assert_baton_shape(kind, branch, baton_from)

    if RegisterRow is not None:
        try:
            validated = RegisterRow(
                kind=kind, owner=owner, branch=branch, scope=scope, ttl=ttl,
                co_owners=list(co_owners or []),
            )
        except Exception as exc:  # pydantic ValidationError subclasses ValueError
            raise ValueError(_first_refusal(exc)) from None
        kind = validated.kind
        owner = validated.owner
        branch = validated.branch
        scope = validated.scope
        ttl = validated.ttl
        co_owners = validated.co_owners

    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now = now.replace(microsecond=0)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    fields = [f"branch: `{branch}`"] if branch else []
    delta = _ttl_delta(ttl)
    if delta is not None:
        expires = (now + delta).strftime("%Y-%m-%dT%H:%M:%SZ")
        fields.append(f"**TTL {ttl} (expires `{expires}`)**")
    if co_owners:
        rendered = []
        for spec in co_owners:
            # `ID` or `ID:contribution note`
            ident, _, note = spec.partition(":")
            ident = ident.strip()
            note = note.strip()
            rendered.append(f"`{ident}` ({note})" if note else f"`{ident}`")
        fields.append("co-owners: " + ", ".join(rendered))
    # BOTH identities on the row: the signer in the head (who carried this
    # leg) and the holder here (whose leg it was), plus the authority.
    if baton_from.strip():
        fields.append(f"baton-from: `{baton_from.strip()}`")

    head = f"- `{ts}` {kind} `{owner}`"
    middle = (" " + " · ".join(fields)) if fields else ""
    return f"{head}{middle} · scope: {scope}\n"


def _o_binary() -> int:
    """O_BINARY where the platform has one (Windows), else 0 -- read at CALL time.

    Without it `os.open` hands back a TEXT-mode descriptor on Windows, and the
    CRT rewrites every b"\n" this tool writes as b"\r\n". A row filed on a
    Windows node was then CRLF in the working tree, never byte-equal to main's
    LF copy of the same row, so `register-sync` classified it KEEP forever and
    the checkout could neither pull nor sync. The register is LF on every OS
    (`.gitattributes`: `*.md text eol=lf`). OR this into every `os.open` that
    writes register or sidecar bytes; on POSIX it is a no-op.
    """
    return getattr(os, "O_BINARY", 0)


def append_row(row: str, register: Path | None = None) -> None:
    """Append one row. O_APPEND, so it cannot truncate and cannot interleave.

    `register=None` and resolved at CALL time, deliberately. It was a default
    argument bound to the module global, which python evaluates once at import.
    A caller that redirected `REGISTER` -- the test suite, and anything else
    pointing this tool at a different register -- still wrote to the ORIGINAL
    path, so the first run of these tests appended three junk rows to the live
    fleet register. A late-binding bug in the one function whose entire job is
    "write to the right file".

    `os.open` with O_APPEND rather than a plain `open(..., "a")` because the
    flag is the point: every write is positioned at end-of-file by the kernel
    at write time, so a concurrent filer on another node cannot land inside an
    existing row. The register is append-only; this makes that a property of
    the syscall rather than of everyone's good intentions.

    THAT IS A BYTE GUARANTEE AND NOT A TRANSACTION GUARANTEE, which an earlier
    version of this docstring blurred. Deciding whether a row MAY be appended
    happens in the caller, against a read that O_APPEND knows nothing about.
    Callers hold `register_lock` across read, check and append; this function
    stays a primitive and takes no lock of its own, so it can be called from
    inside one without deadlocking against itself.
    """
    if not row.endswith("\n"):
        row += "\n"
    target = REGISTER if register is None else register
    # BINARY too: see `_o_binary` -- O_APPEND orders the bytes, O_BINARY keeps
    # them the bytes we wrote.
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | _o_binary()
    fd = os.open(target, flags, 0o644)
    try:
        os.write(fd, row.encode("utf-8"))
    finally:
        os.close(fd)


LOCK_TIMEOUT_SECONDS = 30.0


class LockUnavailable(RuntimeError):
    """The register transaction lock could not be taken inside the timeout."""


@contextlib.contextmanager
def register_lock(target, timeout: float | None = None):
    """Serialize one whole read-check-write transaction against the register.

    O_APPEND IS NOT ENOUGH, and the docstring on `append_row` overstated what
    it buys. O_APPEND makes each individual write land at end-of-file, so two
    filers cannot interleave BYTES. It does nothing for the transaction this
    tool actually performs, which is read-the-register, decide, then write:

        A reads (lane free) -> B reads (lane free) -> A appends -> B appends

    Both rows are accepted and one lane has two owners -- under exactly the
    concurrent-filing scenario the sanctioned path exists to support. Not
    hypothetical: this session ran six delivery agents in one repository, of
    which several filed rows.

    Two other roads are worse than that, and Codex named only the first:
    `insert_docs` and `amend_co_owners` are read-modify-WRITE over the whole
    file, so a row appended between their read and their `write_text` is not
    duplicated, it is DESTROYED -- silent row loss on an append-only ledger.
    All three transactions take this lock.

    fcntl.flock, on a descriptor of the register itself. Advisory, which is the
    honest scope: it serializes the filers who take it, and no lock available to
    a userland tool could stop an unrelated shell redirect. That is what the
    collision gate is for; this closes the window between two SANCTIONED filers.
    The lock is per open-file-description, so two descriptors contend even
    inside one process -- which is what makes the race testable without spawning
    anything.

    NON-BLOCKING WITH A DEADLINE, never a bare blocking flock: a wedged holder
    would otherwise hang the fleet's only write path forever with no message. On
    timeout this raises, and the caller reports could-not-measure (3) -- never 1,
    which in this tool means "the lane is held by another owner".
    """
    target = Path(target)
    # LATE-BOUND, for the reason `append_row` records about its own default:
    # a module global captured in a default argument is read once at import, so
    # a caller that lowers the timeout -- the tests, and any operator with a
    # slow shared filesystem -- would still get the value from import time.
    timeout = LOCK_TIMEOUT_SECONDS if timeout is None else timeout
    deadline = time.monotonic() + timeout

    if fcntl is not None:
        fd = os.open(target, os.O_RDONLY | os.O_CREAT, 0o644)
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN):
                        raise
                    if time.monotonic() >= deadline:
                        raise LockUnavailable(
                            f"another filer has held the register lock on "
                            f"{target} for more than {timeout:.0f}s, so this "
                            "row was NOT checked and NOT written"
                        )
                    time.sleep(0.02)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
        return

    # NO fcntl (Windows). O_EXCL creation is atomic on every filesystem this
    # fleet uses, so the lockfile IS the lock. A crashed holder leaves it
    # behind; that surfaces as could-not-measure naming the file to remove,
    # which is a bad five minutes rather than a silently unlocked write.
    lockfile = target.with_name(target.name + ".lock")
    while True:
        try:
            fd = os.open(lockfile, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise LockUnavailable(
                    f"{lockfile} still exists after {timeout:.0f}s. Another "
                    "filer holds the register lock, or one died holding it -- "
                    "if no filer is running, remove that file. Nothing was "
                    "checked and nothing was written"
                )
            time.sleep(0.02)
    try:
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        yield
    finally:
        try:
            os.unlink(lockfile)
        except OSError:
            pass


def _ledger_rows(text: str) -> list[str]:
    """Every CLAIM/RELEASE-shaped row, in order. The thing that must not move."""
    return [
        line for line in text.split("\n")
        if re.match(r"^\s*[-*]\s+`[0-9]{4}-[0-9]{2}-[0-9]{2}", line)
    ]


def insert_docs(anchor: str, block: str, register: Path | None = None) -> int:
    """Insert prose immediately BEFORE `anchor`, provably without touching rows.

    WHY THIS EXISTS. The collision gate now refuses shell writes to the register
    it cannot check -- which is correct for rows and has a cost: it also refuses
    a shell edit to the file's own DOCUMENTATION, because a PreToolUse hook
    cannot see what a mid-file rewrite will produce. An agent with no Write tool
    could therefore file rows and not maintain the prose describing how.

    The answer is the same one the append path uses: do it in validated code.
    The new content is built as a pure INSERTION into the original string, so
    deletion is structurally impossible rather than merely checked for, and the
    ledger rows are then compared before and after as a belt-and-braces
    assertion that the operation did what its shape says it did.
    """
    target = REGISTER if register is None else register
    with register_lock(target):
        original = target.read_text(encoding="utf-8")
        if anchor not in original:
            print(f"register-append: NOT MEASURED - anchor {anchor!r} not found in "
                  "the register, so nothing was inserted.", file=sys.stderr)
            return EXIT_UNMEASURED
        if original.count(anchor) > 1:
            print(f"register-append: NOT MEASURED - anchor {anchor!r} occurs "
                  f"{original.count(anchor)} times; it must be unique to place the "
                  "insertion unambiguously.", file=sys.stderr)
            return EXIT_UNMEASURED

        idx = original.index(anchor)
        updated = original[:idx] + block + original[idx:]

        # Structural: the write IS the original with one insertion, nothing else.
        if updated.replace(block, "", 1) != original:
            print("register-append: NOT MEASURED - the rendered file is not the "
                  "original plus one insertion. Refusing.", file=sys.stderr)
            return EXIT_UNMEASURED
        before, after = _ledger_rows(original), _ledger_rows(updated)
        if before != after:
            print(f"register-append: refusing - the ledger changed "
                  f"({len(before)} rows before, {len(after)} after). The register "
                  "is append-only; prose edits must not touch rows.",
                  file=sys.stderr)
            return EXIT_REFUSED

        # BYTES, not `write_text`: text mode writes os.linesep, so on Windows
        # this rewrote EVERY line of the register as CRLF (see `_o_binary`).
        target.write_bytes(updated.encode("utf-8"))
        print(f"register-append: inserted {len(block.splitlines())} line(s) before "
              f"{anchor!r}; {len(after)} ledger rows unchanged.", file=sys.stderr)
        return EXIT_OK


def _render_co_owners(specs):
    """`ID` or `ID:contribution note` -> the register's own rendering."""
    out = []
    for spec in specs:
        ident, _, note = spec.partition(":")
        ident, note = ident.strip(), note.strip()
        out.append(f"`{ident}` ({note})" if note else f"`{ident}`")
    return ", ".join(out)


# A ``double-backticked`` span is how these rows quote the register's OWN
# grammar -- e.g. ``branch: `chore/x` \xb7 **TTL n/a**`` cited as an example.
_QUOTED_EXAMPLE_RE = re.compile(r"``.*?``")


def _without_quoted_examples(row: str) -> str:
    """The row with its ``quoted examples`` removed.

    Amend is a WRITE and must not be aimed by a branch marker the row merely
    CITES. Measured against the live register: `amend --branch
    chore/cli-prereq-preflight` matched a row whose own lane is
    `feat/register-co-owner-attribution` and which quotes that branch as an
    example inside a ``...`` span -- the row that really held the lane was
    already released, so the citing row was the only "open claim" left.

    Scoped by code span rather than by position, because the row grammar is not
    uniform: hand-filed rows put `scope:` BEFORE `branch:`, so "everything up to
    `scope:`" would refuse the very rows an incumbent most needs to amend.

    Collision detection deliberately still reads the WHOLE row. A cited branch
    there causes an over-block, which is safe; narrowing it would trade a false
    refusal for a missed collision.
    """
    return _QUOTED_EXAMPLE_RE.sub(" ", row)


def _row_header(row: str) -> str:
    """The part of a row BEFORE `scope:` -- the fields, not the free prose.

    Used only to decide whether the row ALREADY carries a `co-owners:` field.
    These rows discuss the field in prose constantly, and matching the prose
    occurrence inserted the new IDs into the middle of a sentence, left the real
    field unset, and reported success -- the purity check cannot catch it,
    because inserting in the wrong place is still an insertion.
    """
    idx = row.find("scope:")
    return row if idx == -1 else row[:idx]


def amend_co_owners(owner, branch, co_owners, register=None, gate=None):
    """Add `co-owners:` to the caller's OWN open CLAIM row, in validated code.

    THE NEXT DEADLOCK INSTANCE, closed. The collision gate refuses shell writes
    to the register it cannot check. That is correct for rows, and it left the
    three-way co-owner workflow with no door: reciprocation requires the
    INCUMBENT to add `co-owners:` to a row they already filed, which is an
    in-place edit of one line. `sed -i` and `perl -pi` are refused (rightly --
    a PreToolUse hook cannot see what a mid-file rewrite produces),
    `register-claim` only appends, and `register-docs` refuses anything that
    changes a ledger row. So the field that SUPPRESSES a collision could only be
    set by the one tool nobody in this fleet has had for five sessions.

    Same answer as the append path: do it in validated code, and make the
    dangerous outcome structurally impossible rather than merely checked for.

      * YOUR OWN ROW ONLY. The row is located through the gate's own
        `open_claims_in`, keyed on the CANONICAL identity, and a row whose owner
        does not fold to the caller is not amendable. Attribution and authority
        are different powers -- you may declare who worked WITH you, never edit
        someone else's declaration of who worked with them.
      * ONE OPEN ROW, or nothing. Two open claims by the same identity on the
        same lane is ambiguous, and guessing which to amend is how a gate starts
        editing rows nobody asked it to.
      * PURE INSERTION. The new row is the old row with one substring added, and
        that is asserted by removing the substring again and comparing. Every
        other ledger row must be byte-identical, and the row COUNT must not move.
    """
    target = REGISTER if register is None else register
    with register_lock(target):
        original = target.read_text(encoding="utf-8")
        gate = gate or _load_gate()

        key = gate.canonical_owner(owner)
        lines_all = original.split("\n")

        def _declares(c):
            """The row's OWN branch marker, not one its prose merely cites."""
            row = lines_all[c[0] - 1] if 0 < c[0] <= len(lines_all) else ""
            return branch in gate.lanes_in(_without_quoted_examples(row))

        mine = [c for c in gate.open_claims_in(original).get(key, [])
                if _declares(c)]
        if not mine:
            print(f"register-append: refusing - no OPEN CLAIM by `{owner}` naming "
                  f"branch `{branch}`. You may only amend a row you filed and have "
                  "not released. To declare co-owners on a NEW lane, use "
                  "`make -C pmoves register-claim CO_OWNER=...`.", file=sys.stderr)
            return EXIT_REFUSED
        if len(mine) > 1:
            print(f"register-append: NOT MEASURED - `{owner}` has {len(mine)} open "
                  f"CLAIM rows naming branch `{branch}` (lines "
                  f"{', '.join(str(c[0]) for c in mine)}). Which one to amend is "
                  "ambiguous, so nothing was changed.", file=sys.stderr)
            return EXIT_UNMEASURED

        lineno = mine[0][0]
        lines = original.split("\n")
        row = lines[lineno - 1]
        rendered = _render_co_owners(co_owners)
        if not rendered:
            print("register-append: amend needs at least one --co-owner.",
                  file=sys.stderr)
            return EXIT_UNMEASURED

        if "co-owners:" in _row_header(row):
            inserted = rendered + ", "
            new_row = re.sub(r"(co-owners:\s*)", lambda m: m.group(1) + inserted,
                             row, count=1)
        else:
            # THE ROW GRAMMAR IS NOT UNIFORM AND THE TOOL MUST NOT ASSUME IT IS.
            # `build_row` emits ` \xb7 scope:`, and the first cut of this function
            # keyed on that -- which works for 18 of the register's 264 CLAIM rows
            # and refuses the other 246, every one of them filed by hand before this
            # tool existed. Those are precisely the rows an incumbent would need to
            # amend. Found by running the amend against a copy of the LIVE register
            # rather than a fixture built to the grammar the tool writes.
            mid = " " + chr(183) + " "
            canonical = mid + "scope:"
            if canonical in row:
                inserted = mid + "co-owners: " + rendered
                new_row = row.replace(canonical, inserted + canonical, 1)
            elif "scope:" in row:
                idx = row.index("scope:")   # the first one: the field, not a mention
                inserted = chr(183) + " co-owners: " + rendered + " " + chr(183) + " "
                new_row = row[:idx] + inserted + row[idx:]
            else:
                # A row with no scope field at all (1 of 264). Appending keeps the
                # insertion pure, which is the property the checks below assert.
                inserted = mid + "co-owners: " + rendered
                new_row = row.rstrip() + inserted

        if new_row.replace(inserted, "", 1) != row:
            print("register-append: NOT MEASURED - the amended row is not the "
                  "original plus one insertion. Refusing.", file=sys.stderr)
            return EXIT_UNMEASURED

        lines[lineno - 1] = new_row
        updated = "\n".join(lines)
        before, after = _ledger_rows(original), _ledger_rows(updated)
        if len(before) != len(after):
            print(f"register-append: refusing - the ledger changed length "
                  f"({len(before)} rows before, {len(after)} after).",
                  file=sys.stderr)
            return EXIT_REFUSED
        if row not in before:
            # `open_claims_in` accepts a row whose timestamp is not an ISO date;
            # `_ledger_rows` requires one. A row in that gap used to reach
            # `before.index(row)` and raise. Exit 3 either way, but a sanctioned road
            # should say what happened instead of printing a traceback at it.
            print("register-append: NOT MEASURED - the located row is not a "
                  "CLAIM/RELEASE-shaped ledger row (its timestamp is not an ISO "
                  "date), so the no-other-row-moved check cannot be made. Nothing "
                  "was written.", file=sys.stderr)
            return EXIT_UNMEASURED
        changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        if changed != [before.index(row)] or len(changed) != 1:
            print(f"register-append: refusing - {len(changed)} ledger rows changed; "
                  "an amend must touch exactly one.", file=sys.stderr)
            return EXIT_REFUSED

        # BYTES, not `write_text`: text mode writes os.linesep, so on Windows
        # this rewrote EVERY line of the register as CRLF (see `_o_binary`).
        target.write_bytes(updated.encode("utf-8"))
        print(new_row)
        print(f"register-append: amended line {lineno}; {len(after)} ledger rows, "
              "one row changed by insertion only.", file=sys.stderr)
        return EXIT_OK


def append_note(row: str, gate, register: Path | None = None) -> int:
    """Append a row that records a FACT and transitions no lane state.

    THE MISSING RECORD TYPE, and the reason the trap existed. This tool used to
    accept `claim`, `release`, `docs` and `amend` -- no way to say "here is a
    fact about the register". The register itself has always had one: 5 rows
    read `NOTE`, all hand-inserted before this tool existed, alongside REVIEW,
    UPDATE, HANDOFF and CORRECTION.

    With no `note`, recording a correction meant filing a `release`, because it
    was the only non-CLAIM kind available. And a RELEASE that names no lane
    closes EVERY lane its owner holds -- 142 rows in the live register use it
    that way, so the convention is real and load-bearing. Put together: an agent
    appending a footnote under an owner with open lanes would have closed all of
    them while believing it was adding a comment. Observed live; harmless only
    because that owner's lanes happened to be closed already.

    INERTNESS IS PROVED, NOT ASSERTED. The kind is parsed as inert by the gate
    (`INERT_ROW_KINDS`), and this function additionally computes the open-lane
    map before and after the proposed append and REFUSES if it moved. Two
    independent guarantees, because the prose in these rows quotes `CLAIM` and
    `RELEASE` for a living and a parser change alone is a promise about one
    file's contents.
    """
    target = REGISTER if register is None else register
    with register_lock(target):
        existing = target.read_text(encoding="utf-8", errors="replace")
        # A register whose last byte is not a newline would GLUE the appended
        # row onto the previous one -- for the check and for the write alike.
        # Normalised here so the simulated file is the file that would result.
        joined = existing if (not existing or existing.endswith("\n")) else existing + "\n"
        try:
            before = gate.open_claims_in(joined)
            after = gate.open_claims_in(joined + row)
        except Exception as exc:  # noqa: BLE001 -- report, never guess
            print("register-append: NOT MEASURED - the collision gate raised "
                  f"{type(exc).__name__}: {exc} while checking that this NOTE "
                  "changes no lane. Nothing was written.", file=sys.stderr)
            return EXIT_UNMEASURED

        if after != before:
            print("register-append: refusing - this NOTE would CHANGE the open "
                  "lanes, which a note must never do. Its prose almost certainly "
                  "quotes a `CLAIM `owner`` or `RELEASE `owner`` sequence that the "
                  "gate reads as a real row. Rewrite the prose (name the row by "
                  "line number, or drop the backticks around the owner) and file "
                  "it again.", file=sys.stderr)
            _print_lane_delta(before, after)
            return EXIT_REFUSED

        append_row(row, target)
        print(row.rstrip("\n"))
        try:
            where = target.relative_to(REPO_ROOT)
        except ValueError:
            where = target
        print(f"register-append: appended a NOTE to {where}; "
              f"{sum(len(v) for v in before.values())} open lane(s), unchanged.",
              file=sys.stderr)
        return EXIT_OK


# --- sync: recover a checkout whose register carries uncommitted rows --------
#
# THE RECOVERY ROAD. A checkout on `main` that appended rows and never committed
# them cannot fast-forward: git refuses to overwrite the dirty register, and the
# collision gate -- correctly -- refuses `git checkout`, interpreters and
# compound commands on the register. Every other sanctioned road only APPENDS,
# so no agent could drop a row, and the checkout was stuck (measured 2026-09-28:
# 21 behind main, 8 uncommitted rows, 5 of them already re-filed on main by
# #3205). The gate's own header: "THE DENY IS ONLY DEFENSIBLE BECAUSE A
# SANCTIONED PATH EXISTS." This is that path.
#
# What it may drop, and nothing else:
#
#   ON-MAIN   a byte-identical LEDGER ROW already exists on the target ref
#             (prose lines on the ref do not count -- a row quoted in the docs
#             is not a live row)
#   RE-FILED  a ledger row on the ref with the SAME kind, SAME owner (exact
#             string) and SAME header branch whose text says `first filed at
#             <this row's timestamp>` -- the marker the re-filing convention
#             writes. The header branch is read only when the row carries the
#             ` · scope:` separator; without it the row is KEEP.
#   KEEP      everything else, including every non-ledger line. Never dropped,
#             never guessed about. A timestamp one second off is KEEP.
#
# BYTES, NOT TEXT. The register is classified and written as bytes, split on
# b"\n" only. Text is decoded (surrogateescape, lossless) solely to MATCH, and
# nothing decoded is ever written back: a KEEP line carrying a stray \xff byte,
# or a U+2028 inside a scope, round-trips byte-exact and stays one row.
#
# The sequence when KEEP is non-empty and main changed the register:
#
#   make -C pmoves register-sync HOLD=1 APPLY=1           # register -> HEAD, KEEP to sidecar
#   git pull --ff-only --no-recurse-submodules
#   make -C pmoves register-sync REAPPLY=<sidecar> APPLY=1  # KEEP back onto the tail
#
# REAPPLY FACES THE SAME ROW CHECKS AS register-claim. What the manifest proves
# is INTEGRITY, NOT AUTHORSHIP: the `.keep.md` must sit under the sidecar
# directory and match the sha256 in its manifest, and the pre-image must match
# too -- but anyone who can write that directory can write a consistent set.
# So every row is ALSO checked on its own: it must be a CLAIM, RELEASE or NOTE
# that round-trips byte-identically through `build_row` (the renderer the append
# roads use) and passes the expansion-residue check; its timestamp must lie in
# [held_at - 30d, held_at]; it must be a line of the pre-image; a bare RELEASE
# is refused; rows now ON-MAIN or RE-FILED are skipped; and CLAIMs face the
# gate's collision verdict SEQUENTIALLY (a RELEASE earlier in the payload frees
# its lane for a later CLAIM), with --i-have-coordinated as on register-claim.
# All-or-nothing. `register-postdate-check` remains the timestamp backstop.
#
# Every mode is a DRY RUN unless APPLY=1 / --apply. It never fetches: the target
# ref is whatever the local ref says, and its sha is printed. Exit: 0 done (or
# dry run); 1 reapply refused because a lane is held by another owner (this
# tool's meaning of 1 everywhere); 3 refused / could not measure.

REGISTER_REL = "pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md"
SYNC_SIDECAR_REL = "pmoves/data/register-sync"
ON_MAIN, RE_FILED, KEEP = "ON-MAIN", "RE-FILED", "KEEP"

_SYNC_ROW_RE = re.compile(
    r"^\s*[-*]\s+`(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z)`\s+"
    r"(?P<kind>[A-Z]+)\s+`(?P<owner>[^`]+)`")
_SYNC_BRANCH_RE = re.compile(r"branch:\s*`([^`]+)`")
_SCOPE_SEP = " · scope:"


class SyncRefused(RuntimeError):
    """The sync could not establish what it would change. Exit 3, never 1."""


class SyncLaneHeld(SyncRefused):
    """A reapplied CLAIM names a lane another owner holds. Exit 1, as register-claim."""


def _git(repo: Path, *args: str) -> bytes:
    try:
        proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    except OSError as exc:
        raise SyncRefused(f"git could not be run ({exc})") from exc
    if proc.returncode != 0:
        raise SyncRefused(
            f"`git {' '.join(args)}` failed (rc {proc.returncode}): "
            f"{proc.stderr.decode('utf-8', 'replace').strip()}")
    return proc.stdout


def _split_lines(data: bytes) -> list[bytes]:
    """Lines split on b"\\n" ONLY, each keeping its terminator. Never str.splitlines,
    which also splits on U+2028, \\x0c, \\x1c.. and would tear one row in two."""
    if not data:
        return []
    parts = data.split(b"\n")
    lines = [p + b"\n" for p in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _strip_eol(line: bytes) -> bytes:
    """A line without its line ending: the LF, then ONE trailing CR.

    A row a Windows node appended before `_o_binary` existed is CRLF in the
    working tree and LF on main, and is the same row. Exactly one CR --
    b"\r\r\n" is not a line ending, it is a different row. This is the one
    rule for every reader that compares or re-renders a row (`_as_text`,
    `_assert_round_trips`); only those views see it, KEEP bytes go back verbatim.
    """
    text = line.rstrip(b"\n")
    if text.endswith(b"\r"):
        text = text[:-1]
    return text


def _as_text(line: bytes) -> str:
    """For MATCHING only. surrogateescape is lossless; nothing decoded is written."""
    return _strip_eol(line).decode("utf-8", "surrogateescape")


_DOUBLED_BULLET = "- - `"


def _match_form(text: str) -> str:
    """The row as it is MATCHED: one extra leading `- ` stripped, nothing else.

    Three CRUSH rows on main begin with a doubled bullet (`- - ``ts`` ...`),
    a hand-filing slip. `_SYNC_ROW_RE` needs the backtick straight after the
    first bullet, so those rows were not ledger rows to this module: a
    checkout holding the single-bullet copy of the same row classified it
    KEEP and would have re-filed it. The gate's `open_claims_in` reads them
    fine (its CLAIM/RELEASE regexes are unanchored), so only this module
    disagreed. MATCHING ONLY -- the rows on main are not rewritten, and every
    byte this module writes is still the input line verbatim.
    """
    return text[2:] if text.startswith(_DOUBLED_BULLET) else text


def _row_key(text: str):
    """(ts, kind, owner, header-branch) of a ledger row, or None.

    The branch is read from the HEADER only -- the fields before ` · scope:` --
    because a scope routinely names other branches. A row with no separator has
    no readable header, so its branch is None and it cannot be RE-FILED.
    """
    m = _SYNC_ROW_RE.match(text)
    if not m:
        return None
    branch = None
    if _SCOPE_SEP in text:
        b = _SYNC_BRANCH_RE.search(text.split(_SCOPE_SEP, 1)[0])
        branch = b.group(1) if b else None
    return m.group("ts"), m.group("kind"), m.group("owner"), branch


def classify_uncommitted(lines: list[bytes], *ref_blobs: bytes) -> list[tuple[str, bytes]]:
    """Class of each uncommitted line against the LEDGER ROWS of the given blobs."""
    # Both sides in MATCH form (see `_match_form`): a doubled-bullet row on
    # the ref and its single-bullet copy here are one row, in either direction.
    ref_rows = [t for blob in ref_blobs
                for t in (_match_form(_as_text(ln)) for ln in _split_lines(blob))
                if _SYNC_ROW_RE.match(t)]
    ref_set = set(ref_rows)
    ref_keys = [(_row_key(r), r) for r in ref_rows]
    out = []
    for line in lines:
        text = _match_form(_as_text(line))
        key = _row_key(text)
        if key is None:
            out.append((KEEP, line))          # not a ledger row: never guessed about
            continue
        if text in ref_set:
            out.append((ON_MAIN, line))
            continue
        ts, kind, owner, branch = key
        markers = (f"first filed at {ts}", f"first filed at `{ts}`")
        refiled = branch is not None and any(
            rk[1] == kind and rk[2] == owner and rk[3] == branch
            and any(mk in r for mk in markers)
            for rk, r in ref_keys)
        out.append((RE_FILED if refiled else KEEP, line))
    return out


def _snapshot(repo: Path, ref: str) -> dict:
    """HEAD sha, ref sha, and both blobs -- read together so they can be compared."""
    head_sha = _git(repo, "rev-parse", "HEAD").decode().strip()
    ref_sha = _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
    return {
        "head_sha": head_sha, "ref_sha": ref_sha,
        "head": _git(repo, "cat-file", "blob", f"{head_sha}:{REGISTER_REL}"),
        "ref_blob": _git(repo, "cat-file", "blob", f"{ref_sha}:{REGISTER_REL}"),
    }


def _sync_measure(repo: Path, ref: str) -> dict:
    """Read HEAD, the index, the working tree and the ref; refuse anything not a
    pure append over HEAD."""
    register = repo / REGISTER_REL
    if not register.is_file():
        raise SyncRefused(f"no register at {register}")
    snap = _snapshot(repo, ref)
    # THE INDEX TOO. A staged change to the register blocks the pull exactly as
    # a working-tree one does, and restoring the working file would not clear it.
    staged = subprocess.run(
        ["git", "-C", str(repo), "diff", "--cached", "--quiet", "HEAD", "--", REGISTER_REL],
        capture_output=True)
    if staged.returncode != 0:
        raise SyncRefused(
            "the register's INDEX differs from HEAD (a staged change). This tool "
            "only repairs the working tree; nothing was classified or written")
    head, work = snap["head"], register.read_bytes()
    # A PURE APPEND: HEAD's bytes are a prefix, and HEAD's last line was already
    # complete (otherwise the first "appended" byte modifies an existing line).
    if not work.startswith(head) or (head and not head.endswith(b"\n")
                                     and len(work) > len(head)):
        raise SyncRefused(
            "the working register is not HEAD plus appended lines -- the diff "
            "removes or modifies at least one line. This tool only recovers a "
            "pure append; nothing was classified and nothing was written")
    lines = _split_lines(work[len(head):])
    return dict(snap, register=register, work=work, ref=ref,
                work_hash=hashlib.sha256(work).hexdigest(),
                head_lines=head.count(b"\n"), ref_lines=snap["ref_blob"].count(b"\n"),
                lines=lines, classes=classify_uncommitted(lines, snap["ref_blob"]))


def _show(line: bytes) -> str:
    return line.rstrip(b"\n").decode("utf-8", "replace")[:120]


def _sync_report(m: dict) -> dict:
    """Print BOTH input sizes beside the result, and each row's class."""
    print(f"register-sync: register  {m['register']}")
    print(f"register-sync: HEAD      {m['head_sha']}  ({m['head_lines']} lines committed)")
    print(f"register-sync: ref       {m['ref']} = {m['ref_sha']}  "
          f"({m['ref_lines']} lines; NOT fetched by this tool)")
    print(f"register-sync: INPUT     {len(m['lines'])} uncommitted line(s) "
          "appended after HEAD")
    counts = {c: sum(1 for k, _ in m["classes"] if k == c)
              for c in (ON_MAIN, RE_FILED, KEEP)}
    if not m["lines"]:
        print("register-sync: nothing to sync -- the INPUT is empty (the working "
              "register equals HEAD); that is not an empty result.")
        return counts
    for cls, line in m["classes"]:
        print(f"  {cls:<8} {_show(line)}")
    print(f"register-sync: RESULT    {counts[ON_MAIN]} ON-MAIN, "
          f"{counts[RE_FILED]} RE-FILED, {counts[KEEP]} KEEP "
          f"(of {len(m['lines'])} input)")
    return counts


def _sidecar_dir(repo: Path) -> Path:
    """The sidecar directory, only once git confirms it can never be committed."""
    probe = f"{SYNC_SIDECAR_REL}/probe.keep.md"
    proc = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", probe],
                          capture_output=True)
    if proc.returncode != 0:
        raise SyncRefused(
            f"{SYNC_SIDECAR_REL}/ is not gitignored in {repo}, so a sidecar "
            "written there could be committed. Nothing was written")
    d = repo / SYNC_SIDECAR_REL
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_exclusive(path: Path, data: bytes) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _o_binary(), 0o644)
    except FileExistsError as exc:
        raise SyncRefused(f"sidecar {path} already exists; nothing on the "
                          "register was written. Re-run the sync") from exc
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def _append_bytes(register: Path, data: bytes) -> None:
    """The O_APPEND primitive, on BYTES, so nothing is re-encoded on the way out.

    O_BINARY as well, or "on bytes" is false on Windows: a text-mode descriptor
    turns each b"\n" into b"\r\n" and the HEAD + KEEP post-check then fails as
    a PARTIAL APPLY. See `_o_binary`.
    """
    fd = os.open(register, os.O_WRONLY | os.O_APPEND | _o_binary())
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def _append_checked(target: Path, data: bytes) -> None:
    """ONE O_APPEND write of `data`, verified; a short write is undone.

    Review of #3574 (P3): `os.write` may write fewer bytes than asked, and the
    pickup and land roads did not look. A torn pair -- a baton RELEASE with
    half its CLAIM -- is the exact state `pickup` exists to make impossible.
    Callers hold `register_lock`, so truncating back to the prior length can
    only remove bytes this call wrote. Raises SyncRefused (exit 3).
    """
    before = os.path.getsize(target)
    fd = os.open(target, os.O_WRONLY | os.O_APPEND | _o_binary())
    try:
        written = os.write(fd, data)
        if written != len(data):
            os.ftruncate(fd, before)
            raise SyncRefused(
                f"SHORT WRITE - {written} of {len(data)} bytes reached the register; "
                f"it was restored to its prior {before} bytes and nothing was "
                "recorded. Re-run")
    finally:
        os.close(fd)


def sync_register(repo: Path, ref: str, apply: bool, hold: bool) -> int:
    m = _sync_measure(repo, ref)
    _sync_report(m)
    if not m["lines"]:
        return EXIT_OK
    keep = b"".join(line for cls, line in m["classes"] if cls == KEEP)
    dropped = b"".join(line for cls, line in m["classes"] if cls != KEEP)
    n_keep, n_drop = len(_split_lines(keep)), len(_split_lines(dropped))
    if not apply:
        print(f"register-sync: DRY RUN - would restore the register to HEAD, drop "
              f"{n_drop} line(s), and {'HOLD' if hold else 're-append'} {n_keep} "
              "KEEP line(s). Nothing written. Re-run with APPLY=1 (or --apply).")
        return EXIT_OK

    side = _sidecar_dir(repo)
    register = m["register"]
    with register_lock(register):
        # A CONCURRENT WRITER -- to the register, HEAD or the ref -- between
        # classification and now voids the classification. Re-read all three
        # under the lock and refuse rather than drop a row nobody classified.
        if hashlib.sha256(register.read_bytes()).hexdigest() != m["work_hash"]:
            raise SyncRefused(
                "the register changed after it was classified (a concurrent "
                "writer). Nothing was written. Re-run the sync")
        again = _snapshot(repo, ref)
        if (again["head_sha"], again["ref_sha"]) != (m["head_sha"], m["ref_sha"]):
            raise SyncRefused(
                "HEAD or the ref moved after classification. Nothing was "
                "written. Re-run the sync")

        # SIDECARS FIRST: KEEP, the dropped lines, and a FULL PRE-IMAGE of the
        # register, plus a manifest that pins the KEEP file's hash for reapply.
        # Nothing on the register moves until all four are on disk.
        stamp = (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                 + f"-{os.getpid()}")
        keep_path = side / f"{stamp}.keep.md"
        pre_path = side / f"{stamp}.preimage.md"
        _write_exclusive(pre_path, m["work"])
        _write_exclusive(side / f"{stamp}.dropped.md", dropped)
        _write_exclusive(keep_path, keep)
        _write_exclusive(side / f"{stamp}.manifest.json", json.dumps({
            "keep": keep_path.name, "keep_sha256": hashlib.sha256(keep).hexdigest(),
            "preimage_sha256": m["work_hash"], "head": m["head_sha"],
            "ref": ref, "ref_sha": m["ref_sha"], "mode": "hold" if hold else "apply",
            "held_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, indent=2).encode("utf-8"))
        print(f"register-sync: KEEP rows saved to    {keep_path}")
        print(f"register-sync: full pre-image saved  {pre_path}")

        # FTRUNCATE TO HEAD'S LENGTH, never rewrite HEAD: the prefix is already
        # verified byte-equal to HEAD, so cutting the tail cannot tear it. Same
        # inode, so a waiter on register_lock still locks the file it will write.
        expected = m["head"] + (b"" if hold else keep)
        try:
            fd = os.open(register, os.O_WRONLY)
            try:
                os.ftruncate(fd, len(m["head"]))
            finally:
                os.close(fd)
            if keep and not hold:
                _append_bytes(register, keep)
            after = register.read_bytes()      # verified UNDER the lock
        except Exception as exc:  # noqa: BLE001 -- the message must stay true
            raise SyncRefused(
                f"PARTIAL APPLY - the register WAS modified and then failed "
                f"({type(exc).__name__}: {exc}). HEAD's bytes are intact (the "
                f"register was only truncated to HEAD's length); the full "
                f"original is in {pre_path} and KEEP is in {keep_path}. Recover "
                f"with `make -C pmoves register-sync REAPPLY={keep_path} APPLY=1` "
                "once the register is back at HEAD") from exc
        if after != expected:
            raise SyncRefused(
                "PARTIAL APPLY - post-write check failed: the register is not "
                f"HEAD{'' if hold else ' + KEEP'} byte-for-byte. The full original "
                f"is in {pre_path}; KEEP is in {keep_path}")
    print(f"register-sync: APPLIED - the working diff vs HEAD now adds "
          f"{0 if hold else n_keep} line(s) and removes 0; {n_drop} dropped"
          f"{f', {n_keep} KEEP held in the sidecar' if hold else ''}.")
    if hold:
        print("register-sync: next: git pull --ff-only --no-recurse-submodules, "
              f"then make -C pmoves register-sync REAPPLY={keep_path} APPLY=1")
    return EXIT_OK


REAPPLY_KINDS = ("CLAIM", "RELEASE", "NOTE")      # what the append roads emit
REAPPLY_MAX_AGE = timedelta(days=30)
REAPPLY_CLOCK_SKEW = timedelta(minutes=5)
_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _verified_sidecar(repo: Path, sidecar: Path) -> tuple[bytes, dict, bytes]:
    """(KEEP bytes, manifest, pre-image bytes) of an INTACT sidecar set -- or a refusal.

    INTEGRITY, NOT AUTHORSHIP. This proves the `.keep.md`, its manifest and its
    pre-image are mutually consistent and live under the gitignored sidecar
    directory. It does NOT prove this tool wrote them: anyone who can write that
    directory can write a consistent set. Authorship-shaped guarantees come from
    the row checks in `reapply_sidecar` (renderer round-trip, kinds, timestamp
    window, collision gate), and `make -C pmoves register-postdate-check` remains
    the backstop for timestamps.
    """
    root = os.path.realpath(repo / SYNC_SIDECAR_REL)
    real = os.path.realpath(sidecar)
    if os.path.dirname(real) != root or not real.endswith(".keep.md"):
        raise SyncRefused(
            f"{sidecar} is not a `.keep.md` sidecar in {SYNC_SIDECAR_REL}/. "
            "REAPPLY only accepts sidecar sets under that directory")
    if not os.path.isfile(real):
        raise SyncRefused(f"no sidecar at {sidecar}")
    stem = real[: -len(".keep.md")]
    try:
        meta = json.loads(Path(stem + ".manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SyncRefused(f"no readable manifest beside {sidecar} ({exc}); "
                          "refusing an unpinned sidecar") from exc
    data = Path(real).read_bytes()
    if meta.get("keep") != os.path.basename(real) or \
            meta.get("keep_sha256") != hashlib.sha256(data).hexdigest():
        raise SyncRefused(
            f"{sidecar} does not match its manifest (edited since it was "
            "written?). Refusing to append rows nobody classified")
    try:
        pre = Path(stem + ".preimage.md").read_bytes()
    except OSError as exc:
        raise SyncRefused(f"no pre-image beside {sidecar} ({exc})") from exc
    if meta.get("preimage_sha256") != hashlib.sha256(pre).hexdigest():
        raise SyncRefused(f"the pre-image beside {sidecar} does not match its manifest")
    return data, meta, pre


def _parse_rendered(text: str):
    """Split a row back into build_row's arguments, or None. Fail-closed: any
    field this does not recognise returns None, and the caller refuses."""
    head_m = re.match(r"^- `([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z)` ([A-Z]+) `([^`]+)`",
                      text)
    if not head_m or _SCOPE_SEP not in text:
        return None
    header, scope = text.split(_SCOPE_SEP, 1)
    rest = header[head_m.end():]
    out = {"ts": head_m.group(1), "kind": head_m.group(2), "owner": head_m.group(3),
           "branch": "", "ttl": "", "co_owners": [], "scope": scope.lstrip(" "),
           "baton_from": ""}
    if not rest:
        return out
    if not rest.startswith(" "):
        return None
    for field in rest[1:].split(" · "):
        m = re.fullmatch(r"branch: `([^`]+)`", field)
        if m:
            out["branch"] = m.group(1)
            continue
        m = re.fullmatch(r"\*\*TTL (\S+) \(expires `[^`]+`\)\*\*", field)
        if m:
            out["ttl"] = m.group(1)
            continue
        if field.startswith("co-owners: "):
            for ident, note in re.findall(r"`([^`]+)`(?: \(([^()]*)\))?",
                                          field[len("co-owners: "):]):
                out["co_owners"].append(f"{ident}:{note}" if note else ident)
            continue
        m = re.fullmatch(r"(baton-from): `([^`]+)`", field)
        if m:
            out[m.group(1).replace("-", "_")] = m.group(2)
            continue
        return None
    return out


def _assert_round_trips(line: bytes, kinds: tuple = REAPPLY_KINDS) -> dict:
    """The row must be exactly what the claim/release/note roads would render.

    Parsed, re-rendered with `build_row` at the row's own timestamp, and compared
    byte-for-byte; the scope also faces `assert_prose_clean`, the expansion-
    residue check every append road applies. This is what stops a sidecar from
    carrying arbitrary kinds or hand-built text past the renderer.
    """
    try:
        text = _strip_eol(line).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SyncRefused(f"a reapplied row is not UTF-8 ({exc}); the append "
                          "roads never emit that") from exc
    parsed = _parse_rendered(text)
    if parsed is None:
        raise SyncRefused(f"not a row the append roads render: {text[:120]!r}")
    if parsed["kind"] not in kinds:
        raise SyncRefused(f"kind `{parsed['kind']}` is not reapplied (only "
                          f"{', '.join(kinds)}): {text[:120]!r}")
    try:
        assert_prose_clean(parsed["scope"])
        rendered = build_row(
            kind=parsed["kind"], owner=parsed["owner"], branch=parsed["branch"],
            scope=parsed["scope"], ttl=parsed["ttl"], co_owners=parsed["co_owners"],
            now=datetime.strptime(parsed["ts"], _TS_FMT).replace(tzinfo=timezone.utc),
            baton_from=parsed["baton_from"])
    except ValueError as exc:
        raise SyncRefused(f"row refused by the renderer ({exc}): {text[:120]!r}") from exc
    if rendered.rstrip("\n") != text:
        raise SyncRefused(f"row does not round-trip through the renderer "
                          f"(hand-built or edited?): {text[:120]!r}")
    return parsed


def reapply_sidecar(repo: Path, sidecar: Path, ref: str, apply: bool,
                    coordinated: bool = False) -> int:
    """Append a HOLD sidecar's rows to the tail -- through the same checks as a CLAIM."""
    register = repo / REGISTER_REL
    if not register.is_file():
        raise SyncRefused(f"no register at {register}")
    data, meta, pre = _verified_sidecar(repo, sidecar)
    lines = [ln for ln in _split_lines(data) if ln.strip()]
    print(f"register-sync: INPUT     {len(_split_lines(data))} line(s) in {sidecar} "
          f"({len(lines)} non-blank)")
    bad = [ln for ln in lines if _row_key(_as_text(ln)) is None]
    if bad:
        raise SyncRefused(
            f"{len(bad)} non-blank line(s) are not ledger rows (first: "
            f"{_show(bad[0])!r}). REAPPLY appends rows only")

    # THE TIMESTAMP WINDOW. A row cannot be later than the moment it was held
    # (and that moment cannot be in the future), nor older than
    # REAPPLY_MAX_AGE before it -- an uncommitted row older than that is stale
    # and belongs back on register-claim, which reads the clock itself. The
    # held time comes from the manifest, so this bounds an honest sidecar and
    # a careless forger, not a determined one; register-postdate-check is the
    # backstop. Every row must also be a line of the recorded pre-image.
    try:
        held_at = datetime.strptime(meta.get("held_at", ""), _TS_FMT).replace(
            tzinfo=timezone.utc)
    except ValueError as exc:
        raise SyncRefused("the manifest records no valid `held_at`") from exc
    if held_at > datetime.now(timezone.utc) + REAPPLY_CLOCK_SKEW:
        raise SyncRefused(f"the manifest's held_at {meta['held_at']} is in the future")
    pre_lines = set(_split_lines(pre))
    for ln in lines:
        parsed = _assert_round_trips(ln)
        ts = datetime.strptime(parsed["ts"], _TS_FMT).replace(tzinfo=timezone.utc)
        if ts > held_at or ts < held_at - REAPPLY_MAX_AGE:
            raise SyncRefused(
                f"row timestamp {parsed['ts']} is outside the window "
                f"[{(held_at - REAPPLY_MAX_AGE).strftime(_TS_FMT)}, "
                f"{meta['held_at']}] (held time minus {REAPPLY_MAX_AGE.days}d, "
                "held time)")
        if (ln if ln.endswith(b"\n") else ln + b"\n") not in pre_lines:
            raise SyncRefused(f"row is not in the recorded pre-image: {_show(ln)!r}")
        if parsed["kind"] == "RELEASE" and not parsed["branch"]:
            raise SyncRefused(
                f"a bare RELEASE names no lane and would close EVERY lane its "
                f"owner holds: {_show(ln)!r}. File it with "
                "`make -C pmoves register-release` if that is intended")

    try:
        gate = _load_gate()
    except Exception as exc:  # noqa: BLE001 -- report, never guess
        raise SyncRefused(f"the collision gate could not be loaded ({exc})") from exc
    for ln in lines:
        parsed = _parse_rendered(_as_text(ln))
        if parsed and parsed["baton_from"]:
            problem = baton_refusal(gate, parsed["owner"], parsed["baton_from"])
            if problem:
                raise SyncRefused(f"a reapplied baton RELEASE is refused: {problem}")

    with register_lock(register):
        current = register.read_bytes()
        snap = _snapshot(repo, ref)
        classes = classify_uncommitted(lines, current, snap["ref_blob"])
        todo = [ln if ln.endswith(b"\n") else ln + b"\n"
                for cls, ln in classes if cls == KEEP]
        for cls, ln in classes:
            print(f"  {('APPEND' if cls == KEEP else 'SKIP ' + cls):<16} {_show(ln)}")
        # SEQUENTIAL, exactly as the ledger reads: each CLAIM is judged against
        # the lanes open in the current register PLUS the payload rows before
        # it, so a lane-scoped RELEASE earlier in the payload frees that lane
        # (and only that lane) for a later CLAIM -- a handoff held across a
        # pull reapplies instead of stranding every KEEP row.
        ledger = current.decode("utf-8", "replace")
        if ledger and not ledger.endswith("\n"):
            ledger += "\n"
        for ln in todo:
            row = ln.decode("utf-8")
            if _row_key(row.rstrip("\n"))[1] == "CLAIM":
                try:
                    verdict = gate.evaluate_claims(row, gate.open_claims_in(ledger))
                except Exception as exc:  # noqa: BLE001
                    raise SyncRefused(f"the collision gate raised {type(exc).__name__}: "
                                      f"{exc}; nothing was appended") from exc
                if verdict.collisions:
                    held = "; ".join(f"`{lane}` held by `{other}` (line {n})"
                                     for lane, other, n in verdict.collisions)
                    raise SyncLaneHeld(f"a reapplied CLAIM names a lane another "
                                       f"owner holds: {held}. Nothing was appended")
                for lane, other, n in verdict.shared:
                    print(f"register-sync: SHARED LANE - `{lane}` is held by `{other}` "
                          f"(line {n}), whose row declares this claimant. Allowing.",
                          file=sys.stderr)
                if verdict.one_sided and not coordinated:
                    raise SyncLaneHeld(
                        "a reapplied CLAIM shares a lane only by its OWN co-owner "
                        "declaration; the incumbent has not named it back. Re-run "
                        "with ARGS=--i-have-coordinated if you have coordinated. "
                        "Nothing was appended")
                if verdict.unreadable_co_owners or verdict.unkeyed:
                    raise SyncRefused("a reapplied CLAIM has unreadable co-owners or "
                                      "names no lane. Nothing was appended")
                if getattr(verdict, "node_unmeasured", None):
                    why = "; ".join(f"`{o}`: {w}" for o, w in verdict.node_unmeasured)
                    raise SyncRefused(f"a reapplied CLAIM's owner node could not be "
                                      f"decided ({why}). Nothing was appended")
            ledger += row
        payload = b"".join(todo)
        print(f"register-sync: RESULT    {len(todo)} to append, "
              f"{len(lines) - len(todo)} skipped (now on the ref or the register)")
        if not apply:
            print("register-sync: DRY RUN - nothing written. Re-run with APPLY=1.")
            return EXIT_OK
        if payload:
            _append_bytes(register, payload)
    print(f"register-sync: APPLIED - appended {len(todo)} row(s).")
    return EXIT_OK


# --- land: a PEER harness's rows, byte-exact, authorship intact --------------
#
# THE HAND-OFF ROAD BETWEEN HARNESSES ON ONE NODE. Claude Code, Crush and the
# rest share lanes (THREE_BODY_DOCTRINE.md; AGNOTE4482.md "Three-Body
# Pattern"), so one harness routinely needs to commit rows another filed. Every
# sanctioned writer stamps the CURRENT time and the CALLER's identity, so none
# can land a peer's row unchanged; REAPPLY requires a renderer round-trip that a
# hand-written NOTE never passes, and a sidecar held in the same checkout. The
# recurrence is on record: docs/land-crush-rows-2026-10-20 hand-landed Crush
# rows once already, outside every check.
#
# What `land` does, and nothing else:
#
#   * takes ledger rows present in the SOURCE (a peer's register file, or a
#     peer checkout) and absent from BOTH this checkout's register and the
#     target ref -- compared in MATCH form (`_match_form`), so a doubled bullet
#     is not a different row; optionally narrowed to an exact-line ROWS file;
#   * appends them BYTE-EXACT (one trailing CR stripped, as `_strip_eol`
#     defines a line ending), followed by ONE companion NOTE by the LANDER:
#     `LANDED n row(s) for <owners> from <source> sha256=<landed bytes>` plus a
#     CHIT verdict per row. Authorship stays the row's; the note records who
#     carried it;
#   * holds `register_lock` across re-reading the source, re-reading the
#     target, every check and the append -- and refuses if the source moved
#     between the first read and the locked one;
#   * ALL OR NOTHING, every refusal printed. Exit 0 done (or dry run), 1 a
#     finding refused at least one row, 3 could not measure.
#
# Per row it refuses: a header other than ``- `ts` KIND `owner` `` with KIND in
# ROW_KINDS + NOTE; an owner the identity vocabulary does not register; control
# characters or expansion symptoms; a timestamp beyond REAPPLY_CLOCK_SKEW in
# the future or older than REAPPLY_MAX_AGE; a bare RELEASE; a baton
# `baton_refusal` (or the gate's own baton reading) rejects; a CLAIM the gate
# refuses; a CHIT signature that FAILS; and a row whose effect on lane state
# now differs from its effect at its own timestamp (see `_land_order_problem`).
# NOTE prose is EXEMPT from the renderer round-trip -- that exemption is the
# fix -- and is instead proved inert against the gate, as `append_note` does.
# CLAIM, RELEASE and UPDATE still round-trip: the renderer expresses them.

LAND_KINDS = ROW_KINDS + ("NOTE",)
_LAND_HEAD_RE = re.compile(
    r"^- `(?P<ts>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)` "
    r"(?P<kind>[A-Z]+) `(?P<owner>[^`]+)`")
# A signature VALUE, not the word: HMAC-SHA256 is 32 bytes, so 44 base64 chars
# ending in one `=`. EVERY SPELLING the register uses (review of #3574, P2):
# ``hmac `X` ``, `hmac: X`, `{"hmac": "X"}`, `HMAC X`, `hmac_b64 X`. Only the
# first two matched before, so a FAILING MAC written any other way read as
# "unsigned" and landed. Prose (`hmac.compare_digest`, "the hmac field") does
# not match: the label must be followed by a token.
# Round 2 (P2-b) adds the spellings the LIVE register uses -- `HMAC-SHA256
# \`X\`` after a kid -- and `signature \`X\``, `mac: X`. `agent_signature`
# does not match (no word boundary before `signature`), and a label followed
# by a short word ("mac and linux") is not signature-shaped.
# At least ONE separator after the label: measured over this register's 1282
# rows, `signature/claim/malformed` and `HMAC-SHA256 kid=chit-signing-v01` were
# the only shapes the widened label misread, and neither is a MAC.
# Round 4 (P3): HMAC_SHA256:, HMAC-SHA-256:, sig:, hmac(X) and digest too.
_HMAC_LABEL = (r"\b(?:hmac(?:[-_]?sha-?256|_b64)?|signature|sig|mac|digest)\b"
               r"[\"'\s:=`(]+")
_HMAC_VALUE_RE = re.compile(_HMAC_LABEL + r"([A-Za-z0-9+/]{43}=)(?![A-Za-z0-9+/=])",
                            re.IGNORECASE)
# Anything SHAPED like a signature value after the label. One that is not a
# well-formed MAC is a refusal, never "unsigned" -- a signature this road
# cannot read is not the absence of one.
_SIG_SHAPED_RE = re.compile(_HMAC_LABEL + r"([A-Za-z0-9+/_-]{16,}={0,2})", re.IGNORECASE)
_MAC_TOKEN_RE = re.compile(r"[A-Za-z0-9+/]{43}=")
# ANY MAC-shaped token in the row's HEADER (before `scope:`) is a candidate,
# labelled or not (round 4, P3): the header is fields, not prose, and a MAC
# there is no less a claim of signature for lacking a label.
_BARE_MAC_RE = re.compile(r"(?<![A-Za-z0-9+/=])([A-Za-z0-9+/]{43}=)(?![A-Za-z0-9+/=])")


def _mac_candidates(text: str) -> set:
    """Every MAC value the row presents: labelled anywhere, or bare in its header."""
    idx = text.find("scope:")
    header = text if idx == -1 else text[:idx]
    return set(_HMAC_VALUE_RE.findall(text)) | set(_BARE_MAC_RE.findall(header))
_CITED_JSON_RE = re.compile(r"(?<![A-Za-z0-9_./-])((?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+\.json)\b")
SIGNED_TRAIL_GLOB = "pmoves/docs/logs/graphiti_signed*.json"
# Names this road never opens, whoever cites them: env files, keys, SSH
# identities, tokens, MCP rosters (they carry bearers), gh's hosts.yml, secrets
# manifests. Checked on FROM, ROWS and every CHIT payload candidate. Widened in
# review of #3574 (P2) after a private-key-shaped ROWS file was echoed back.
_FORBIDDEN_NAME_RE = re.compile(
    r"^(\.?env\b.*|.*\.env|.*\.(pem|key|p12|pfx|kdbx|ppk)|id_.*|.*mcp\.json"
    r"|hosts\.ya?ml|\.netrc|\.pgpass|.*(secret|credential|token).*)$", re.I)
_ROWS_MAX_BYTES = 1024 * 1024
_PAYLOAD_MAX_BYTES = 5 * 1024 * 1024


def _forbidden_read(path) -> bool:
    return bool(_FORBIDDEN_NAME_RE.match(Path(path).name))


def _scratch_roots() -> list:
    """Where a ROWS file may live besides the two checkouts: the temp area
    (agent scratchpads and pytest live under it)."""
    import tempfile
    return [Path(tempfile.gettempdir())]


def _read_rows_file(rows_file, roots) -> list:
    """The exact lines of a ROWS file -- only a plain text file in an allowed area.

    Review of #3574 (P2): ROWS was opened wherever it pointed and its lines
    were echoed back as "absent", so it could print any readable file. Now:
    never a secret-shaped name; inside a checkout or the scratch area; a
    regular file under 1 MiB of UTF-8 with no NUL; and its lines are never
    printed, only counted (see `land_rows`).
    """
    path = Path(rows_file)
    if _forbidden_read(path):
        raise SyncRefused(f"ROWS names `{path.name}`, which this road never reads")
    real = os.path.realpath(path)
    areas = [os.path.realpath(r) for r in list(roots) + _scratch_roots()]
    if not any(real == a or real.startswith(a.rstrip(os.sep) + os.sep) for a in areas):
        raise SyncRefused("ROWS is outside the scratch area and both checkouts; "
                          "write the rows to a scratch file and pass that")
    if not os.path.isfile(real) or os.path.getsize(real) > _ROWS_MAX_BYTES:
        raise SyncRefused("ROWS must be a plain text file (a regular file under "
                          f"{_ROWS_MAX_BYTES} bytes)")
    data = Path(real).read_bytes()
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise SyncRefused("ROWS must be a plain text file (it is not UTF-8)") from None
    if b"\x00" in data:
        raise SyncRefused("ROWS must be a plain text file (it carries NUL bytes)")
    return [_strip_eol(ln) for ln in _split_lines(data) if ln.strip()]


def _git_toplevel(path: Path) -> Path | None:
    try:
        proc = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True)
    except OSError:
        return None
    out = proc.stdout.strip()
    return Path(out) if proc.returncode == 0 and out else None


def _land_source_register(source) -> Path:
    """The source register: a file, or `<checkout>/<REGISTER_REL>`."""
    p = Path(source).expanduser()
    reg = p / REGISTER_REL if p.is_dir() else p
    if _forbidden_read(reg):
        raise SyncRefused(f"FROM names `{reg.name}`, which this road never reads "
                          "(env files, keys and secrets manifests are refused by name)")
    if not reg.is_file():
        raise SyncRefused(f"no register at FROM={source}")
    return reg


def _source_label(reg: Path, data: bytes) -> str:
    """How the companion NOTE names the source: PROVENANCE, never a path.

    `checkout <dir> HEAD <sha> source-sha256 <hex>` when the source sits in a
    git checkout, `file <name> source-sha256 <hex>` otherwise. The sha256 is of
    the source register's bytes AS READ UNDER ITS LOCK, so anyone holding that
    file can prove which state the rows came from; HEAD alone names a commit
    the landed rows are usually NOT in (they are uncommitted). Review of #3574
    (P2): the label was "<dir> working tree @ <sha12>", a moving target. An
    absolute path is never written: it carries the host's username and layout.
    """
    digest = hashlib.sha256(data).hexdigest()
    top = _git_toplevel(reg.parent)
    if top is None:
        return f"file {reg.name} source-sha256 {digest}"
    try:
        head = subprocess.run(["git", "-C", str(top), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        head = ""
    try:
        rel = reg.resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        rel = reg.name
    where = f"checkout {top.name}" + ("" if rel == REGISTER_REL else f" ({rel})")
    return f"{where} HEAD {head or 'none'} source-sha256 {digest}"


_ANY_BULLET_RE = re.compile(r"^\s*[-*]\s+(?:[-*]\s+)?(?=`)")


def _land_key(text: str) -> str:
    """The row as LAND matches it: any bullet shape (`*`, indented, doubled)
    read as one `- ` (review of #3574, P3). Matching only; nothing written."""
    return _ANY_BULLET_RE.sub("- ", text, count=1)


def _canon_blob(blob: bytes) -> bytes:
    return b"".join(_land_key(_as_text(ln)).encode("utf-8", "surrogateescape") + b"\n"
                    for ln in _split_lines(blob))


def _land_plan(src: bytes, target: bytes, ref_blob: bytes, rows_filter):
    """(todo, skipped, absent, n_source_rows): which source rows would land.

    `todo` and `skipped` are exact row bytes WITHOUT line ending, in SOURCE
    order; `absent` is ROWS lines that are not ledger rows of the source.
    """
    src_rows, seen = [], set()
    for ln in _split_lines(src):
        body = _strip_eol(ln)
        if body in seen:
            continue
        if _SYNC_ROW_RE.match(_land_key(body.decode("utf-8", "surrogateescape"))):
            seen.add(body)
            src_rows.append(body)
    absent = []
    candidates = src_rows
    if rows_filter is not None:
        absent = [r for r in rows_filter if r not in seen]
        wanted = set(rows_filter)
        candidates = [b for b in src_rows if b in wanted]
    # PRESENT = ON-MAIN or RE-FILED by sync's own classifier, over both blobs
    # in land's key form: a row the ref re-filed with `first filed at <ts>` is
    # the same row (review P3), and so is one in another bullet shape.
    keys = [_land_key(b.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
            + b"\n" for b in candidates]
    classes = classify_uncommitted(keys, _canon_blob(target), _canon_blob(ref_blob))
    todo, skipped = [], []
    for body, (cls, _line) in zip(candidates, classes):
        (todo if cls == KEEP else skipped).append(body)
    return todo, skipped, absent, len(src_rows)


def _load_chit_security():
    """The fleet's kid-aware CHIT verifier (`chit_security.verify_cgp_detailed`)."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from pmoves.tools import chit_security  # noqa: PLC0415 -- optional, lazy
    return chit_security


def _find_signed_payload(value: str, text: str, roots):
    """A signed trail payload whose `sig.hmac` IS `value`, or None.

    Looked for in the files the row CITES (`*.json`, resolved inside a root)
    and in the signed-trail logs (`SIGNED_TRAIL_GLOB`) of each root. A row
    carries only the MAC; the MAC covers a payload, and without that payload
    there is nothing to verify -- which is could-not-measure, not a pass.
    """
    seen = set()
    for root in roots:
        root_real = os.path.realpath(root)
        cited = [root / c for c in _CITED_JSON_RE.findall(text)]
        for cand in cited + sorted(Path(root).glob(SIGNED_TRAIL_GLOB)):
            real = os.path.realpath(cand)
            if real in seen or not real.startswith(root_real + os.sep):
                continue
            seen.add(real)
            if _forbidden_read(real) or not os.path.isfile(real):
                continue
            try:
                if os.path.getsize(real) > _PAYLOAD_MAX_BYTES:
                    continue
                doc = json.loads(Path(real).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            sig = doc.get("sig") if isinstance(doc, dict) else None
            if isinstance(sig, dict) and sig.get("hmac") == value:
                return doc
    return None


# A MAC PROVES A PAYLOAD, NOT A ROW. Review of #3574 (P1-a): any genuine MAC
# found on disk -- someone else's trail, from another day, about other work --
# read as `ok_unpinned` on whatever row quoted it. The verdict now BINDS the
# payload to the row, and a binding that fails is a MISMATCH:
#   * the payload's `agent_id` folds to the same registered identity as the
#     row's owner;
#   * the payload's `timestamp` is within MAC_BIND_SKEW of the row's;
#   * the payload carries the WHOLE ROW -- verbatim, or its sha256 -- with
#     every MAC value removed first, because a MAC cannot be inside what it
#     signs. Round 2 of the review (P2-a): binding the scope alone left the
#     header unsigned, so prose before `scope:` (an "APPROVES MERGE" claim),
#     the kind, the owner and a CLAIM's branch all rode on a MAC over
#     something else -- and a scope of "." bound to any payload containing a
#     dot.
# Skew is wider than REAPPLY_CLOCK_SKEW on purpose: 89% of register rows carry
# hand-rounded `:00` seconds and a trail is signed before the row citing it is
# filed. Tighten it here, in one place, if that ever stops being true.
MAC_BIND_SKEW = timedelta(minutes=15)


def _row_scope(text: str) -> str:
    """The prose a row asserts: after its first `scope:`, else after the head."""
    idx = text.find("scope:")
    if idx != -1:
        return text[idx + len("scope:"):].strip()
    m = _LAND_HEAD_RE.match(text)
    return text[m.end():].strip() if m else text


def _payload_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _payload_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _payload_strings(v)


def _parse_iso(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


AGENT_REGISTRY = REPO_ROOT / "pmoves" / "config" / "agent_registry.yaml"
_REGISTRY_SIGNATURES = None
_REGISTRY_KEYS = None


def _registry_signature(agent_id: str):
    """`agents.<agent_id>.signature` from agent_registry.yaml, or None.

    None when the id is not a registry key, the row declares no signature, or
    the registry cannot be read -- and then the caller uses the identity
    vocabulary exactly as before. Read once per process.
    """
    global _REGISTRY_SIGNATURES, _REGISTRY_KEYS
    if _REGISTRY_SIGNATURES is None:
        _REGISTRY_SIGNATURES = {}
        _REGISTRY_KEYS = []
        try:
            import yaml  # noqa: PLC0415 -- declared in the PEP 723 block
            data = yaml.safe_load(AGENT_REGISTRY.read_text(encoding="utf-8")) or {}
            for key, entry in (data.get("agents") or {}).items():
                _REGISTRY_KEYS.append(str(key))
                sig = entry.get("signature") if isinstance(entry, dict) else None
                if isinstance(sig, str) and sig.strip():
                    _REGISTRY_SIGNATURES[str(key)] = sig.strip()
        except Exception as exc:  # noqa: BLE001 -- degrade loudly, to the vocabulary
            print(f"register-land: note - agent_registry.yaml unreadable "
                  f"({type(exc).__name__}); MAC signers fold through the "
                  "identity vocabulary only.", file=sys.stderr)
    return _REGISTRY_SIGNATURES.get(agent_id)


def _registry_keys() -> list:
    """Every agent_registry.yaml agent key, with or without a `signature:`."""
    _registry_signature("")          # loads the table on first use
    return sorted(set(_REGISTRY_KEYS or []) | set(_REGISTRY_SIGNATURES or {}))


def _registry_keys_signing(signature: str) -> list:
    """Every agent_registry.yaml key whose `signature:` is `signature`."""
    _registry_signature("")          # loads the table on first use
    return [k for k, s in (_REGISTRY_SIGNATURES or {}).items() if s == signature]


def _mac_binding_problem(doc: dict, value: str, row: dict, lineage, vocab) -> str:
    """Why this signed payload is NOT about this row, or "" when it is."""
    body = {k: v for k, v in doc.items() if k != "sig"}
    agent = body.get("agent_id")
    if not isinstance(agent, str) or not agent.strip():
        return "the signed payload names no agent_id"
    # THE VOCABULARY DECIDES FIRST (review round 4, P2-d). Round 3 let the
    # registry `signature:` override it for every key, which refused every
    # genuine Mavis signature (mavis signs as `minimax`) and bound a kiloclaw
    # payload to kilocode_glm rows (both sign as `kilocode`). The registry is
    # consulted only for an id the vocabulary does not know -- crush_glm52,
    # deliberately unaliased -- and only when that id is the ONLY unknown key
    # carrying its signature. The claude-opus signature is carried by six
    # unknown keys (agent_zero and the specialists); which of them signed is
    # not decidable, so that bind is refused as ambiguous, never accepted.
    signature = None
    if lineage is None:
        signer = None
    else:
        signer = lineage.canonical_identity(agent, vocab)
        if signer is None:
            signature = _registry_signature(agent)
            if signature is not None:
                unknown = [k for k in _registry_keys_signing(signature)
                           if lineage.canonical_identity(k, vocab) is None]
                if len(unknown) > 1:
                    return (f"the payload's agent_id `{agent}` is known only by its "
                            f"registry signature `{signature}`, which {len(unknown)} "
                            "registry keys the vocabulary does not name also carry "
                            f"({', '.join(sorted(unknown))}); which of them signed is "
                            "ambiguous, so the MAC binds no row")
                signer = lineage.canonical_identity(signature, vocab)
                # RULE 3 (round 4): the signature's identity may not be ANOTHER
                # registry key's own vocabulary identity -- that would hand an
                # unresolved key the other key's rows (a key signing as
                # `kilocode` inheriting kilocode_glm's). The one exemption is
                # when the vocabulary already names THIS key's own spelling as
                # that identity: `CRUSH-GLM52` folds to `crush`, so crush_glm52
                # and the `crush` key are one signer by the vocabulary's own word.
                if signer is not None:
                    others = [k for k in _registry_keys()
                              if k != agent and lineage.canonical_identity(k, vocab) == signer]
                    own_spelling = lineage.canonical_identity(
                        agent.replace("_", "-").upper(), vocab)
                    if others and own_spelling != signer:
                        return (f"the payload's agent_id `{agent}` is known only by its "
                                f"registry signature `{signature}`, whose identity "
                                f"`{signer}` belongs to a different registry key "
                                f"({', '.join(sorted(others))}); the MAC binds no row")
    owner = lineage.canonical_identity(row["owner"], vocab) if lineage else None
    if signer is None:
        via = (f" (registry signature `{signature}`)" if signature is not None else "")
        return (f"the payload's agent_id `{agent}`{via} resolves to no registered "
                "identity, so it cannot be bound to the row's owner")
    if signer != owner:
        return (f"the payload was signed as `{signer}`, the row owner is "
                f"`{owner}` -- a borrowed MAC")
    signed_at = _parse_iso(body.get("timestamp"))
    row_at = datetime.strptime(row["ts"], _TS_FMT).replace(tzinfo=timezone.utc)
    if signed_at is None:
        return "the signed payload carries no readable timestamp"
    if abs(signed_at - row_at) > MAC_BIND_SKEW:
        return (f"the payload was signed at {signed_at.isoformat()}, outside "
                f"{int(MAC_BIND_SKEW.total_seconds() // 60)}m of the row's {row['ts']}")
    bound = row["text"]
    for mac in _mac_candidates(bound) | {value}:
        bound = bound.replace(mac, "")
    digest = hashlib.sha256(bound.encode("utf-8")).hexdigest()
    # EQUALITY on a field, or the sha256 -- never "contains" (review round 4,
    # P2-c): a signed row with a trailing condition CONTAINS its own truncation,
    # so a containment test bound a forged row cut short before the condition.
    if not any(s == bound or digest in s for s in _payload_strings(body)):
        return ("the signed payload does not carry this WHOLE row (verbatim, or "
                "its sha256, with the MAC removed) -- it signs other content")
    return ""


def _chit_verdict(row: dict, roots, lineage=None, vocab=None) -> tuple[str, str]:
    """(verdict for the companion NOTE, status) for one row's CHIT signature.

    status: "unsigned" (no MAC; landable), "ok" (every MAC verified AND bound
    to this row), "fail" (a MAC mismatches, or verifies but is bound to
    another owner, time or content -- refused), "cnm" (could not measure: no
    payload on disk, no key here, an unresolvable kid, no verifier).

    The MAC is verified by the existing verifier, never a second one. OK and
    OK_UNPINNED are both reported as what they are: UNPINNED means the MAC was
    made with the symmetric DEPLOYMENT key, which any holder of that key can
    produce, so it authenticates the deployment and not the named agent --
    the NOTE says so. This road sets no key and reads no env file.
    """
    text = row["text"]
    unparsed = [t for t in _SIG_SHAPED_RE.findall(text) if not _MAC_TOKEN_RE.fullmatch(t)]
    if unparsed:
        return (f"FAIL a signature-shaped token ({unparsed[0][:12]}..) does not "
                "parse as an HMAC-SHA256 value", "fail")
    values = sorted(_mac_candidates(text))
    if not values:
        return "unsigned", "unsigned"
    verdicts, statuses = [], []
    for value in values:
        tag = value[:8]
        doc = _find_signed_payload(value, text, roots)
        if doc is None:
            verdicts.append(f"hmac {tag}.. could-not-measure (no signed payload "
                            "carrying it is present on this node)")
            statuses.append("cnm")
            continue
        # BINDING FIRST: it needs no key, so a borrowed MAC is refused even on
        # a node that could not have verified it.
        bound = _mac_binding_problem(doc, value, row, lineage, vocab)
        if bound:
            verdicts.append(f"hmac {tag}.. FAIL mismatch ({bound})")
            statuses.append("fail")
            continue
        try:
            cs = _load_chit_security()
        except Exception as exc:  # noqa: BLE001 -- report, never guess
            verdicts.append(f"hmac {tag}.. could-not-measure (verifier unavailable: "
                            f"{type(exc).__name__})")
            statuses.append("cnm")
            continue
        try:
            res = cs.verify_cgp_detailed(doc)
        except RuntimeError:
            # `_get_signing_key` raises when no key is configured. Its message
            # holds env var NAMES only, but none of it is needed here.
            verdicts.append(f"hmac {tag}.. could-not-measure (no CHIT signing key "
                            "in this environment)")
            statuses.append("cnm")
            continue
        except Exception as exc:  # noqa: BLE001 -- a malformed sig block
            verdicts.append(f"hmac {tag}.. FAIL malformed signature block "
                            f"({type(exc).__name__})")
            statuses.append("fail")
            continue
        status = res.status
        if status is cs.SignatureStatus.OK:
            verdicts.append(f"hmac {tag}.. ok (kid {res.kid}; key pinned to that kid)")
            statuses.append("ok")
        elif status is cs.SignatureStatus.OK_UNPINNED:
            verdicts.append(f"hmac {tag}.. ok_unpinned (kid {res.kid}; any holder "
                            "of the deployment key can sign)")
            statuses.append("ok")
        elif status is cs.SignatureStatus.UNRESOLVED_KID:
            verdicts.append(f"hmac {tag}.. could-not-measure (kid {res.kid} not "
                            "resolvable here)")
            statuses.append("cnm")
        else:
            verdicts.append(f"hmac {tag}.. FAIL {status.value}")
            statuses.append("fail")
    worst = "fail" if "fail" in statuses else ("cnm" if "cnm" in statuses else "ok")
    return "; ".join(verdicts), worst


def _land_row_problems(body: bytes, gate, lineage, vocab, now,
                       literal_assignments: bool):
    """(problems, info) for one row on its own. A problem is (exit code, why)."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return [(EXIT_REFUSED, "not UTF-8; no append road emits that")], {}
    m = _LAND_HEAD_RE.match(text)
    if not m:
        return [(EXIT_REFUSED, "the header is not ``- `ts` KIND `owner` `` "
                 "(a doubled bullet, an unbulleted or a hand-rounded head is "
                 "re-filed, not landed)")], {}
    ts, kind, owner = m.group("ts"), m.group("kind"), m.group("owner")
    info = {"ts": ts, "kind": kind, "owner": owner, "text": text,
            "branch": "", "baton_from": ""}
    problems = []
    if kind not in LAND_KINDS:
        problems.append((EXIT_REFUSED, f"kind {kind} is not one of "
                         f"{', '.join(LAND_KINDS)}"))
    if lineage is None:
        problems.append((EXIT_UNMEASURED, "the identity vocabulary did not load, "
                         "so the owner's registration could not be checked"))
    elif not lineage.canonical_identity(owner, vocab):
        problems.append((EXIT_REFUSED, f"owner `{owner}` is not a registered "
                         "identity (identity_vocabulary.yaml)"))
    else:
        caveat = gate.owner_caveat(owner)
        if caveat:
            problems.append((EXIT_UNMEASURED, f"owner `{owner}`: {caveat}"))
    try:
        assert_no_control_characters("row", text)
    except ValueError as exc:
        problems.append((EXIT_REFUSED, str(exc)))
    try:
        assert_prose_clean(text[m.end():], literal_assignments=literal_assignments)
    except ValueError as exc:
        problems.append((EXIT_REFUSED, str(exc)))
    when = datetime.strptime(ts, _TS_FMT).replace(tzinfo=timezone.utc)
    if when > now + REAPPLY_CLOCK_SKEW:
        problems.append((EXIT_REFUSED, f"timestamp {ts} is in the future (beyond "
                         f"{int(REAPPLY_CLOCK_SKEW.total_seconds() // 60)}m of skew)"))
    if when < now - REAPPLY_MAX_AGE:
        problems.append((EXIT_REFUSED, f"timestamp {ts} is older than "
                         f"{REAPPLY_MAX_AGE.days}d; a row that old is re-filed "
                         "with register-claim/-note, which reads the clock"))
    if kind in ROW_KINDS:
        try:
            parsed = _assert_round_trips(body, kinds=ROW_KINDS)
        except SyncRefused as exc:
            problems.append((EXIT_REFUSED, str(exc)))
        else:
            info.update(branch=parsed["branch"], baton_from=parsed["baton_from"])
            if kind == "RELEASE" and not parsed["branch"]:
                problems.append((EXIT_REFUSED, "a bare RELEASE names no lane and "
                                 "closes EVERY lane its owner holds; it is never "
                                 "landed on someone else's behalf"))
            if parsed["baton_from"]:
                why = baton_refusal(gate, owner, parsed["baton_from"])
                if why:
                    problems.append((EXIT_REFUSED, why))
    return problems, info


def _lane_state(gate, text: str) -> set:
    """Open lanes as (owner key, row text, lanes) -- line numbers dropped."""
    lines = text.split("\n")
    return {(key, lines[ln - 1], frozenset(lanes))
            for key, rows in gate.open_claims_in(text).items()
            for ln, lanes, _raw, _p in rows}


def _land_order_problem(gate, ledger: str, row: str, ts: str) -> str:
    """Why appending `row` NOW means something it did not mean when filed, or "".

    The ledger is read in FILE order, and a landed row carries its OWN, older
    timestamp. Appending a RELEASE filed before a newer CLAIM on the same lane
    closes that newer CLAIM; appending a CLAIM filed before a newer RELEASE
    re-opens a lane its owner has since closed. So the row is also placed at
    its chronological position, and the two resulting lane states must agree.
    """
    lines = ledger.split("\n")
    at = len(lines)
    for i, line in enumerate(lines):
        k = _row_key(_match_form(line))
        if k is not None and k[0] > ts:
            at = i
            break
    if at == len(lines):
        return ""
    chrono = "\n".join(lines[:at] + [row.rstrip("\n")] + lines[at:])
    if _lane_state(gate, ledger + row) == _lane_state(gate, chrono):
        return ""
    return (f"out of order: line {at + 1} onward already carries rows filed after "
            f"{ts}, and appending this row now changes lane state differently "
            "than it did at its own timestamp (it would close a newer CLAIM, or "
            "re-open a lane released since). Re-file it with the current clock")


def _union_ledger(ref_blob: bytes, target: bytes) -> str:
    """Lane state as the REF UNION the target, for the order guard and the gate.

    Review of #3574 (P2): both read the target's working tree alone, so a
    checkout behind the ref could not see a CLAIM the ref already carries --
    a colliding peer CLAIM landed, and an old RELEASE closed nothing locally
    while closing a newer CLAIM once merged. The union is the ref's register
    followed by the target's ledger rows the ref lacks: the order a rebase
    onto the ref produces.
    """
    ref_text = ref_blob.decode("utf-8", "replace")
    if ref_text and not ref_text.endswith("\n"):
        ref_text += "\n"
    on_ref = {_land_key(_as_text(ln)) for ln in _split_lines(ref_blob)}
    extra = []
    for ln in _split_lines(target):
        text = _as_text(ln)
        if _SYNC_ROW_RE.match(_land_key(text)) and _land_key(text) not in on_ref:
            extra.append(text + "\n")
    return ref_text + "".join(extra)


def land_rows(repo: Path, source, lander: str, ref: str, apply: bool,
              rows_file=None, coordinated: bool = False,
              literal_assignments: bool = False, now: datetime | None = None,
              expect_sha: str | None = None, allow_unverified: bool = False) -> int:
    """Land a peer's rows byte-exact under the lander's companion NOTE.

    APPLY lands only what a dry run SHOWED: `expect_sha` must equal the sha256
    of the planned rows the dry run printed (review of #3574, P2). Anything
    that moved in between -- the source, the target, the ref -- changes it.

    `now` is the clock reading for the age window and the NOTE's timestamp;
    None reads the clock. A parameter so the tests can pin the fixture rows'
    real timestamps without the suite rotting 30 days after they were filed.
    """
    register = repo / REGISTER_REL
    if not register.is_file():
        raise SyncRefused(f"no register at {register}")
    src_reg = _land_source_register(source)
    if os.path.realpath(src_reg) == os.path.realpath(register):
        raise SyncRefused("FROM is this checkout's own register; there is nothing "
                          "to land from it")
    rows_filter = None
    if rows_file:
        areas = [r for r in (repo, _git_toplevel(src_reg.parent)) if r is not None]
        try:
            rows_filter = _read_rows_file(rows_file, areas)
        except OSError as exc:
            raise SyncRefused(f"ROWS file unreadable ({type(exc).__name__})") from None
        if not rows_filter:
            raise SyncRefused("the ROWS file holds no rows")
    try:
        gate = _load_gate()
    except Exception as exc:  # noqa: BLE001 -- report, never guess
        raise SyncRefused(f"the collision gate could not be loaded ({exc})") from exc
    lineage = gate._load_lineage()
    if lineage is None:
        raise SyncRefused("the identity vocabulary could not be loaded, so no "
                          "owner's registration can be checked")
    vocab = lineage.load_vocabulary()
    not_caller = _owner_is_not_the_caller(gate, lander)
    if not_caller:
        raise SyncLaneHeld(not_caller)
    if not lineage.canonical_identity(lander, vocab):
        raise SyncLaneHeld(f"the lander `{lander}` is not a registered identity; "
                           "the companion NOTE must name who carried the rows")
    roots = [r for r in (_git_toplevel(src_reg.parent), repo) if r is not None]
    first = src_reg.read_bytes()

    # BOTH REGISTERS' LOCKS (review P2): the target's for the transaction, the
    # SOURCE's so a peer filing into its own register cannot change it while
    # it is read. Taken in one fixed order (by real path) so two landers
    # landing toward each other time out instead of deadlocking.
    with contextlib.ExitStack() as locks:
        for path in sorted({os.path.realpath(register), os.path.realpath(src_reg)}):
            locks.enter_context(register_lock(Path(path)))
        # RE-READ EVERYTHING UNDER THE LOCK. The source is a peer's live file:
        # what is decided must be what is in it at the moment of the write.
        second = src_reg.read_bytes()
        current = register.read_bytes()
        ref_sha = _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
        ref_blob = _git(repo, "cat-file", "blob", f"{ref_sha}:{REGISTER_REL}")
        plan = _land_plan(second, current, ref_blob, rows_filter)
        if plan != _land_plan(first, current, ref_blob, rows_filter):
            raise SyncRefused("the source register changed between the first read "
                              "and the locked one, so what was planned is not what "
                              "it says now. Nothing was written. Re-run the land")
        todo, skipped, absent, n_src = plan
        label = _source_label(src_reg, second)
        print(f"register-land: source   {label}: {n_src} ledger row(s)")
        n_target = current.count(b"\n")
        print(f"register-land: target   {register.name} in {repo.name}: "
              f"{n_target} line(s); ref {ref} = {ref_sha[:12]}")
        print(f"register-land: INPUT    {len(todo) + len(skipped)} candidate row(s)"
              + (f" of {len(rows_filter)} named in ROWS" if rows_filter is not None else ""))
        if current and not current.endswith(b"\n"):
            raise SyncRefused("the target register does not end in a newline; an "
                              "append would glue onto its last row")

        # NEVER ECHOED: a ROWS line the source lacks is reported by its line
        # number in the ROWS file, not by its text (review P2).
        absent_at = [str(rows_filter.index(r) + 1) for r in absent]
        problems = ([(EXIT_REFUSED, f"{len(absent)} line(s) named in ROWS are not a "
                      "ledger row of the source: ROWS line(s) "
                      + ", ".join(absent_at))] if absent else [])
        ledger = _union_ledger(ref_blob, current)
        landed, owners, chit = [], [], []
        unverified = 0
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
        if absent:
            print(f"  ABSENT        {len(absent)} ROWS line(s) not in the source: "
                  f"ROWS line(s) {', '.join(absent_at)}")
        for body in skipped:
            print(f"  SKIP present  {_show(body)}")
        for body in todo:
            row = body.decode("utf-8", "replace") + "\n"
            row_problems, info = [], {}
            try:
                row_problems, info = _land_row_problems(
                    body, gate, lineage, vocab, now, literal_assignments)
                row = body.decode("utf-8", "replace") + "\n"
                if info:
                    verdict, chit_status = _chit_verdict(info, roots, lineage, vocab)
                    if chit_status == "fail":
                        row_problems.append((EXIT_REFUSED, f"CHIT signature fails: {verdict}"))
                    elif chit_status == "cnm":
                        # COULD-NOT-MEASURE IS NOT A PASS (review P2): the row stays
                        # out unless the lander says otherwise, on the record.
                        if allow_unverified:
                            unverified += 1
                        else:
                            row_problems.append((EXIT_UNMEASURED, "CHIT signature could "
                                                 f"not be measured here ({verdict}); "
                                                 "re-run with ALLOW_UNVERIFIED=1 to land "
                                                 "it anyway -- the companion NOTE records "
                                                 "that"))
                    chit.append(f"{info['ts']} {verdict}")
                    if info["owner"] not in owners:
                        owners.append(info["owner"])
                    if info["kind"] == "NOTE":
                        if gate.open_claims_in(ledger) != gate.open_claims_in(ledger + row):
                            row_problems.append((EXIT_REFUSED, "this NOTE would change "
                                                 "the open lanes; a note never may"))
                    else:
                        try:
                            why = _land_order_problem(gate, ledger, row, info["ts"])
                            if why:
                                row_problems.append((EXIT_REFUSED, why))
                            verdict_obj = gate.evaluate_claims(row, gate.open_claims_in(ledger))
                            # --i-have-coordinated is the LANDER's statement about
                            # the LANDER's rows. Never applied to a peer's row
                            # (review P3): its one-sided share is the peer's
                            # to coordinate, and the lander cannot vouch for it.
                            own = gate.canonical_owner(info["owner"]) == \
                                gate.canonical_owner(lander)
                            rc = _claim_verdict_refusal(verdict_obj, coordinated and own)
                            if rc is not None:
                                row_problems.append((rc, "the collision gate refused this "
                                                     "row (its reason is printed above)"))
                            if info["kind"] == "RELEASE":
                                # THE RELEASE ROAD'S OWN READING, in full (review
                                # P1-b): one baton row closes one lane, a baton that
                                # closes nothing is refused, a scope that DECLARES
                                # `baton-from:` without the field is refused.
                                reading = SimpleNamespace(
                                    owner=info["owner"], branch=info["branch"],
                                    baton_from=info["baton_from"])
                                rc = _check_release_reading(row, ledger, reading, gate)
                                if rc is not None:
                                    row_problems.append((rc, "the release road refuses "
                                                         "this RELEASE (its reason is "
                                                         "printed above)"))
                        except Exception as exc:  # noqa: BLE001 -- report, never guess
                            row_problems.append((EXIT_UNMEASURED, "the collision gate raised "
                                                 f"{type(exc).__name__}: {exc}"))
            except Exception as exc:  # noqa: BLE001 -- per row, never the whole road
                # REVIEW P3: one malformed row (a sig.kid of 7, a payload shape
                # nobody anticipated) is a refusal of THAT row, reported -- not
                # a traceback that hides what the other rows were.
                row_problems.append((EXIT_UNMEASURED, f"checking this row raised "
                                     f"{type(exc).__name__}: {exc}"))
            tag = "REFUSE" if row_problems else "LAND"
            print(f"  {tag:<13} {_show(body)}")
            if info and not row_problems:
                print(f"                chit: {chit[-1]}")
            for _code, why in row_problems:
                print(f"                - {why}")
            problems += row_problems
            ledger += row
            landed.append(row.encode("utf-8"))

        if problems:
            rc = EXIT_REFUSED if any(c == EXIT_REFUSED for c, _ in problems) else EXIT_UNMEASURED
            print(f"register-land: REFUSED - {len(problems)} problem(s); all or "
                  "nothing, so nothing was written.", file=sys.stderr)
            for _code, why in problems:
                print(f"  - {why}", file=sys.stderr)
            return rc
        if not landed:
            print("register-land: nothing to land - every candidate is already on "
                  "the target or the ref. No companion NOTE is written for zero rows.")
            return EXIT_OK

        rows_bytes = b"".join(landed)
        digest = hashlib.sha256(rows_bytes).hexdigest()
        scope = (f"LANDED {len(landed)} row(s) for "
                 + ", ".join(f"`{o}`" for o in owners)
                 + f" from {label} sha256={digest} (the bytes of the row(s) "
                 "directly above, each with its LF) - chit: " + "; ".join(chit)
                 + (f". ALLOW_UNVERIFIED=1: {unverified} row(s) landed with a "
                    "signature this node could not measure" if unverified else "")
                 + ". Authorship is the rows' own; this note records who carried "
                 "them, via make -C pmoves register-land.")
        try:
            assert_prose_clean(scope)
            note = build_row("NOTE", lander, "", scope, now=now)
        except ValueError as exc:
            raise SyncRefused(f"the companion NOTE was refused ({exc})") from exc
        if gate.open_claims_in(ledger) != gate.open_claims_in(ledger + note):
            raise SyncRefused("the companion NOTE would change the open lanes")
        print(f"  NOTE          {note.rstrip()[:160]}")
        payload = rows_bytes + note.encode("utf-8")
        if not apply:
            print(f"register-land: DRY RUN - would append {len(landed)} row(s) + 1 "
                  f"companion NOTE (sha256={digest}). Nothing written. Re-run with "
                  f"APPLY=1 EXPECT_SHA={digest}")
            return EXIT_OK
        if not expect_sha:
            raise SyncRefused("APPLY needs EXPECT_SHA=<the sha256 the dry run "
                              f"printed>; this plan is sha256={digest}. Nothing "
                              "was written")
        if expect_sha.strip().lower() != digest:
            raise SyncRefused(f"EXPECT_SHA={expect_sha.strip()[:64]} is not this "
                              f"plan's sha256={digest}: what would land is not what "
                              "the dry run showed. Nothing was written. Dry-run again")
        _append_checked(register, payload)       # rows + NOTE: ONE buffer
        after = register.read_bytes()
        if after != current + payload:
            raise SyncRefused("PARTIAL APPLY - the register is not its prior bytes "
                              "plus the landed rows and NOTE; inspect its tail")
    print(f"register-land: APPLIED - {len(landed)} row(s) for "
          + ", ".join(owners) + f" + 1 companion NOTE by `{lander}`.")
    _warn_if_invisible(register)
    return EXIT_OK


def _warn_if_invisible(register: Path) -> None:
    """A row appended on `main` (or a detached HEAD) is a row nobody else sees.

    WARN, DON'T REFUSE: the append is still the right first step. But the fleet
    reads the register from main, so a row never committed on a branch that
    merges is invisible to every other node -- and, left uncommitted on a `main`
    checkout, it later blocks that checkout's own pull (the 2026-09-28 stuck
    root checkout: 8 such rows).

    NEVER RAISES. It runs AFTER a successful append; an exception here (git
    missing) would turn a written row into exit 3, and a retry would file it
    twice.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(register.parent), "symbolic-ref", "-q", "--short", "HEAD"],
            capture_output=True, text=True)
        if proc.returncode != 0:
            in_repo = subprocess.run(
                ["git", "-C", str(register.parent), "rev-parse", "--git-dir"],
                capture_output=True).returncode == 0
            if not in_repo:
                return      # not a checkout at all: nothing to be invisible from
    except OSError as exc:
        print(f"register-append: note - the row WAS appended, but git could not be "
              f"run ({exc}) to check whether this checkout is on main.",
              file=sys.stderr)
        return
    branch = proc.stdout.strip() if proc.returncode == 0 else None
    if branch is None or branch == "main":
        where = "a DETACHED HEAD" if branch is None else "`main`"
        print("register-append: WARNING - this checkout is on " + where + ". "
              "The row is UNCOMMITTED and INVISIBLE fleet-wide until it is "
              "committed on a branch that merges to main; left here it will also "
              "block this checkout's next `git pull`. Recovery road: "
              "`make -C pmoves register-sync`.", file=sys.stderr)


def _print_lane_delta(before: dict, after: dict) -> None:
    """Name what moved. A refusal that does not say what it saw is a wall."""
    for owner in sorted(set(before) | set(after), key=str):
        was = len(before.get(owner, []))
        now = len(after.get(owner, []))
        if was != now:
            print(f"  - `{owner}`: {was} open lane(s) before, {now} after",
                  file=sys.stderr)


class ArgsRefused(ValueError):
    """REGISTER_ARGS carried a token this tool does not take from ARGS."""


# FLAGS ONLY, FROM ARGS (review of #3574, P1-c). The make targets hand ARGS to
# the tool as REGISTER_ARGS -- data, never a recipe word -- and this is the
# whole set of things it may say. A token outside it refuses rather than being
# guessed at: `;`, a positional, an unknown flag.
_ENV_ARG_FLAGS = frozenset({"--dry-run", "--i-have-coordinated",
                            "--literal-assignments", "--all-lanes", "--apply",
                            "--hold", "--allow-unverified"})
_ENV_ARG_VALUES = frozenset({"--scope-file", "--repo", "--ref", "--rows",
                             "--reapply", "--expect-sha"})


def args_from_env(name: str = "REGISTER_ARGS", flags=_ENV_ARG_FLAGS,
                  values=_ENV_ARG_VALUES) -> list[str]:
    """The allow-listed argv carried in `name`, shlex-split; ArgsRefused otherwise."""
    raw = os.environ.get(name, "")
    if not raw.strip():
        return []
    try:
        toks = shlex.split(raw)
    except ValueError as exc:
        raise ArgsRefused(f"ARGS does not parse as arguments ({exc})") from None
    out, i = [], 0
    while i < len(toks):
        tok = toks[i]
        key = tok.split("=", 1)[0]
        if key in values:
            if "=" in tok:
                out.append(tok)
            elif i + 1 < len(toks):
                out += [tok, toks[i + 1]]
                i += 1
            else:
                raise ArgsRefused(f"ARGS flag {tok} needs a value")
        elif tok in flags:
            out.append(tok)
        else:
            raise ArgsRefused(
                f"ARGS token {tok!r} is not a flag this tool takes from ARGS "
                f"(allowed: {', '.join(sorted(flags | values))}). ARGS is passed "
                "as data, never as shell, so it carries flags and nothing else")
        i += 1
    return out


def _dispatch(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("kind",
                        choices=["claim", "release", "note", "docs", "amend",
                                 "sync", "land", "pickup"],
                        help="CLAIM opens a lane, RELEASE closes it, "
                             "NOTE records a fact and transitions nothing, "
                             "docs inserts prose without touching rows, "
                             "amend adds co-owners to YOUR OWN open row, "
                             "sync drops uncommitted rows main already has "
                             "(dry run unless --apply), "
                             "land appends a PEER's rows byte-exact under your "
                             "companion NOTE (dry run unless --apply), "
                             "pickup files a baton RELEASE and your CLAIM "
                             "under one lock")
    # sync mode. Environment doors for the make target, same as every field.
    parser.add_argument("--repo", default=os.environ.get("REGISTER_SYNC_REPO", ""),
                        help="sync: checkout whose register to sync "
                             "(default: this tool's own repository)")
    parser.add_argument("--ref",
                        default=os.environ.get("REGISTER_SYNC_REF", "") or "origin/main",
                        help="sync: ref to classify against (default origin/main; "
                             "NOT fetched by this tool)")
    parser.add_argument("--apply", action="store_true",
                        default=os.environ.get("REGISTER_SYNC_APPLY", "") in ("1", "true", "yes"),
                        help="sync: write. Without it every sync mode is a dry run")
    parser.add_argument("--hold", action="store_true",
                        default=os.environ.get("REGISTER_SYNC_HOLD", "") in ("1", "true", "yes"),
                        help="sync: restore to HEAD and HOLD the KEEP rows in the "
                             "sidecar (then pull, then --reapply)")
    parser.add_argument("--reapply", default=os.environ.get("REGISTER_SYNC_REAPPLY", ""),
                        metavar="SIDECAR",
                        help="sync: append a --hold sidecar's rows to the tail")
    # land mode. FROM and ROWS are PATHS, so they travel by environment like
    # every other field (see the security note below).
    parser.add_argument("--from", dest="from_",
                        default=os.environ.get("REGISTER_LAND_FROM", ""),
                        metavar="REGISTER_OR_CHECKOUT",
                        help="land: the peer's register file, or a peer checkout "
                             "(or set REGISTER_LAND_FROM)")
    parser.add_argument("--rows", default=os.environ.get("REGISTER_LAND_ROWS", ""),
                        metavar="FILE",
                        help="land: only these exact lines of the source "
                             "(or set REGISTER_LAND_ROWS)")
    parser.add_argument("--expect-sha",
                        default=os.environ.get("REGISTER_LAND_EXPECT_SHA", ""),
                        help="land: with --apply, the sha256 the dry run printed; "
                             "refused on a mismatch (or set REGISTER_LAND_EXPECT_SHA)")
    parser.add_argument("--allow-unverified", action="store_true",
                        default=os.environ.get("REGISTER_LAND_ALLOW_UNVERIFIED", "")
                        in ("1", "true", "yes"),
                        help="land: land a row whose CHIT signature could not be "
                             "measured here; recorded in the companion NOTE")
    parser.add_argument("--anchor",
                        default=os.environ.get("REGISTER_ANCHOR", ""),
                        help="docs mode: unique line to insert BEFORE "
                             "(or set REGISTER_ANCHOR)")
    parser.add_argument("--text-file",
                        default=os.environ.get("REGISTER_TEXT_FILE", ""),
                        help="docs mode: file holding the prose to insert "
                             "(or set REGISTER_TEXT_FILE)")
    # EVERY FIELD HAS AN ENVIRONMENT DOOR, and that is a security property, not
    # a convenience. A caller that builds a shell command out of these values
    # hands their content to a shell first. Measured through `make` at
    # 776b429b9: SCOPE already travelled by environment, so the ROW came out
    # correct -- and the guard line `[ -z "$(SCOPE)" ]` still expanded it, so
    #     SCOPE='document `touch /tmp/PROOF` behavior'
    # created that file. The row was clean and the command still ran. OWNER,
    # BRANCH, TTL, ANCHOR and TEXT_FILE were interpolated outright. Passing by
    # environment is the only arrangement where the value is never part of a
    # command string at any point.
    parser.add_argument("--owner", default=os.environ.get("REGISTER_OWNER", ""),
                        help="owner ID exactly as the register spells it, "
                             "e.g. 'B850-CLAUDE (Knuckles)' "
                             "(or set REGISTER_OWNER)")
    parser.add_argument("--branch",
                        default=os.environ.get("REGISTER_BRANCH", ""),
                        help="the lane (or set REGISTER_BRANCH). A claim naming "
                             "no branch cannot be checked by the collision "
                             "gate, so this is REQUIRED for a claim.")
    parser.add_argument("--scope", default=os.environ.get("REGISTER_SCOPE", ""),
                        help="what this lane covers (or set REGISTER_SCOPE). "
                             "PREFER THE ENVIRONMENT for prose: a register row "
                             "is full of backticks, and any layer that hands "
                             "the text to a shell will command-substitute "
                             "them. Discovered by filing a real RELEASE "
                             "through `make`, which re-parses its own "
                             "variables -- the row came back with its code "
                             "spans executed and deleted.")
    parser.add_argument("--ttl", default=os.environ.get("REGISTER_TTL", ""),
                        help="e.g. 72h, 7d, or n/a (or set REGISTER_TTL)")
    parser.add_argument("--co-owner", action="append",
                        default=[c for c in
                                 os.environ.get("REGISTER_CO_OWNERS", "").split("\n")
                                 if c.strip()],
                        metavar="ID[:note]",
                        help="another body that worked this lane; repeatable")
    parser.add_argument("--scope-file",
                        default=os.environ.get("REGISTER_SCOPE_FILE", ""),
                        help="read the scope prose from a FILE. The most "
                             "robust option and the one to reach for with long "
                             "rows: prose never becomes part of a command "
                             "string, so nothing downstream can expand, "
                             "substitute or pattern-match against it. "
                             "(A register row quoting an ordinary path fragment "
                             "was refused by the damage-control hook, which "
                             "matches literal strings anywhere in a command -- "
                             "including inside prose.)")
    parser.add_argument(
        "--i-have-coordinated", action="store_true",
        help="proceed with a UNILATERAL co-owner declaration -- a lane whose "
             "incumbent has NOT named you back. The hook asks a human at this "
             "point; a CLI has nobody to ask, so it refuses unless you say so "
             "here. Without this flag the sanctioned path would be the one "
             "route that skips the question, which is how a gate becomes "
             "theatre.")
    parser.add_argument(
        "--literal-assignments", action="store_true",
        help="proceed when the prose QUOTES empty assignments as evidence "
             "(e.g. 'env.tier-ui had empty SUPABASE_ANON_KEY= entries') -- "
             "the one legitimate use of the swallowed-expansion signature. "
             "Does NOT waive the compose-chain or long-token symptoms.")
    parser.add_argument(
        "--all-lanes", action="store_true",
        help="RELEASE mode: close EVERY lane this owner holds. The register's "
             "convention for a full handoff -- 142 rows already use it -- and "
             "from now on it must be asked for. It used to be what you got by "
             "leaving --branch off.")
    parser.add_argument("--baton-from",
                        default=os.environ.get("REGISTER_BATON_FROM", ""),
                        metavar="HOLDER",
                        help="RELEASE mode: close this lane on the rows of "
                             "the peer who HOLDS it -- the register part of the "
                             "handoff when that peer is not running. Needs --branch. "
                             "(or set REGISTER_BATON_FROM)")
    parser.add_argument("--dry-run", action="store_true",
                        help="render and check the row, write nothing")
    env_args = []
    if argv is None:
        try:
            env_args = args_from_env()
        except ArgsRefused as exc:
            print(f"register-append: NOT MEASURED - {exc}. Nothing was read or "
                  "written.", file=sys.stderr)
            return EXIT_UNMEASURED
        argv = sys.argv[1:] + env_args
    args = parser.parse_args(argv)

    # `ARGS=--repo=...` THROUGH MAKE may not move a land (review of #3574 round
    # 2, P3). The command line says `make -C pmoves`; a --repo carried in ARGS
    # would write ANOTHER checkout's register without the command naming it,
    # so it must resolve to this tool's own checkout -- the one -C named. A
    # --repo typed on this tool's own command line is visible and unchanged.
    # register-sync too (round 4, P3): it rewrites the working register of the
    # checkout it is pointed at, so the same rule holds.
    if args.kind in ("land", "sync") and any(t.split("=", 1)[0] == "--repo"
                                             for t in env_args):
        if not args.repo or Path(args.repo).resolve() != REPO_ROOT.resolve():
            print(f"register-{args.kind}: NOT MEASURED - ARGS carries --repo naming "
                  "a checkout other than the one `make -C` ran in; this road "
                  "writes the register of the checkout the command names. Nothing "
                  "was read or written.", file=sys.stderr)
            return EXIT_UNMEASURED

    if args.kind == "sync":
        repo = Path(args.repo).resolve() if args.repo else REPO_ROOT
        try:
            if args.reapply:
                if args.hold:
                    raise SyncRefused("--hold and --reapply are opposite halves "
                                      "of the sequence; name one")
                return reapply_sidecar(repo, Path(args.reapply), args.ref, args.apply,
                                       coordinated=args.i_have_coordinated)
            return sync_register(repo, args.ref, args.apply, args.hold)
        except SyncLaneHeld as exc:
            print(f"register-sync: refusing - {exc}.", file=sys.stderr)
            return EXIT_REFUSED
        except SyncRefused as exc:
            print(f"register-sync: NOT MEASURED - {exc}.", file=sys.stderr)
            return EXIT_UNMEASURED

    if args.kind == "land":
        repo = Path(args.repo).resolve() if args.repo else REPO_ROOT
        if not args.owner or not args.from_:
            print("register-land: needs --owner (the LANDER, who signs the "
                  "companion NOTE) and --from (a peer register file or checkout). "
                  "Nothing was read.", file=sys.stderr)
            return EXIT_UNMEASURED
        try:
            return land_rows(repo, args.from_, args.owner, args.ref, args.apply,
                             rows_file=args.rows or None,
                             coordinated=args.i_have_coordinated,
                             literal_assignments=args.literal_assignments,
                             expect_sha=args.expect_sha or None,
                             allow_unverified=args.allow_unverified)
        except SyncLaneHeld as exc:
            print(f"register-land: refusing - {exc}.", file=sys.stderr)
            return EXIT_REFUSED
        except SyncRefused as exc:
            print(f"register-land: NOT MEASURED - {exc}.", file=sys.stderr)
            return EXIT_UNMEASURED

    if args.kind == "docs":
        if not args.anchor or not args.text_file:
            print("register-append: docs mode needs --anchor and --text-file",
                  file=sys.stderr)
            return EXIT_UNMEASURED
        block = Path(args.text_file).read_text(encoding="utf-8")
        try:
            assert_prose_clean(block,
                               literal_assignments=args.literal_assignments)
        except ValueError as exc:
            print(f"register-append: refusing - {exc}", file=sys.stderr)
            return EXIT_REFUSED
        return insert_docs(args.anchor, block)

    if args.kind == "amend":
        if not args.branch or not args.co_owner:
            print("register-append: amend needs --branch and at least one "
                  "--co-owner (or CO_OWNER= via make).", file=sys.stderr)
            return EXIT_UNMEASURED
        if not args.owner:
            print("register-append: amend needs --owner or REGISTER_OWNER: it "
                  "only ever edits a row filed by that identity.",
                  file=sys.stderr)
            return EXIT_UNMEASURED
        if not REGISTER.is_file():
            print(f"register-append: NOT MEASURED - no register at {REGISTER}",
                  file=sys.stderr)
            return EXIT_UNMEASURED
        try:
            gate = _load_gate()
        except Exception as exc:  # noqa: BLE001 -- report, never guess
            print("register-append: NOT MEASURED - the collision gate could not "
                  f"be loaded ({exc}); the row could not be located.",
                  file=sys.stderr)
            return EXIT_UNMEASURED
        return amend_co_owners(args.owner, args.branch, args.co_owner, gate=gate)

    if args.scope_file:
        args.scope = Path(args.scope_file).read_text(encoding="utf-8").strip()

    if not args.owner:
        print("register-append: no --owner and no REGISTER_OWNER. The row must "
              "say who filed it.", file=sys.stderr)
        return EXIT_UNMEASURED
    if not args.scope.strip():
        print("register-append: --scope is required. A row that records no "
              "scope records nothing.", file=sys.stderr)
        return EXIT_UNMEASURED
    if args.kind in ("claim", "pickup") and not args.branch:
        print("register-append: a CLAIM must name --branch. Without a lane the "
              "collision gate has nothing to compare, and the claim is "
              "unenforceable -- 78 rows in this register are already in that "
              "state.", file=sys.stderr)
        return EXIT_UNMEASURED
    # AN UNTARGETED DESTRUCTIVE ACTION REFUSES; IT DOES NOT BROADEN.
    #
    # `open_claims_in()` closes EVERY lane an owner holds when a RELEASE names
    # none, and that reading must stay -- 142 rows in the live register are
    # filed that way and reinterpreting them would reopen years of closed work.
    # What changes is the WRITE path: omission is no longer how you ask for it.
    #
    # This is the second half of the trap the `note` kind opens the door out of.
    # With no way to record a fact, a correction had to be filed as a release;
    # a release with no lane closes everything; so a footnote could empty a
    # node's whole workload while reading like a comment. Observed live, and
    # harmless only because that owner had nothing open at the time.
    #
    # EXIT 3, NOT 1, and the choice is deliberate. In this tool exit 1 means
    # "another owner holds your lane" -- a fact about the register. Nothing was
    # measured here: the invocation is under-specified, exactly like a CLAIM
    # naming no branch, which has always been 3.
    if args.kind == "release" and not args.branch and not args.all_lanes:
        print("register-append: refusing - a RELEASE naming no lane closes "
              "EVERY lane `" + args.owner + "` holds, and nothing in this "
              "command says that was the intention.\n"
              "  To close one lane:      --branch <lane>   (usually what you "
              "want)\n"
              "  To close ALL your lanes: --all-lanes       (a full handoff, "
              "stated on purpose)\n"
              "  To record a FACT without closing anything: file a `note` "
              "instead -- `make -C pmoves register-note`.\n"
              "Nothing was written.", file=sys.stderr)
        return EXIT_UNMEASURED
    if args.kind == "release" and args.branch and args.all_lanes:
        print("register-append: NOT MEASURED - --branch names one lane and "
              "--all-lanes closes every lane. Both cannot be the instruction, "
              "and guessing which you meant is how a release closes work "
              "nobody asked it to. Nothing was written.", file=sys.stderr)
        return EXIT_UNMEASURED
    if args.kind == "release" and args.baton_from and args.all_lanes:
        print("register-append: refusing - --all-lanes closes everything the "
              "SIGNER holds, and --baton-from passes a PEER's named lanes. A "
              "baton is never bare: name each lane with --branch. Nothing was "
              "written.", file=sys.stderr)
        return EXIT_UNMEASURED
    if args.kind == "note" and args.all_lanes:
        print("register-append: NOT MEASURED - --all-lanes is a RELEASE flag. "
              "A NOTE closes nothing by construction.", file=sys.stderr)
        return EXIT_UNMEASURED
    if args.kind == "note" and args.ttl:
        print("register-append: a NOTE takes no --ttl. A TTL is a promise to "
              "release a lane by a deadline, and a note holds no lane; an "
              "expiring footnote would be read as an overdue claim.",
              file=sys.stderr)
        return EXIT_UNMEASURED

    # CONTENT REFUSAL, before any lane comparison. A scope that absorbed a
    # shell or Make expansion is uncorrectable once appended, so it is refused
    # on its own text regardless of how it arrived (--scope, the environment,
    # or --scope-file all resolve to this one string). Exit 1: this is a
    # finding, not a measurement failure -- and never exit 3, which would let
    # a filer read "could not measure" as "nothing was found".
    try:
        assert_prose_clean(args.scope,
                           literal_assignments=args.literal_assignments)
    except ValueError as exc:
        print(f"register-append: refusing - {exc}", file=sys.stderr)
        return EXIT_REFUSED

    if args.kind == "pickup":
        if not args.baton_from.strip():
            print("register-append: pickup needs --baton-from (BATON_FROM=): the "
                  "peer whose lane you are picking up. To open a free lane, "
                  "use register-claim.", file=sys.stderr)
            return EXIT_UNMEASURED
        if args.all_lanes:
            print("register-append: refusing - a baton is never bare; pickup "
                  "takes ONE named lane. Nothing was written.", file=sys.stderr)
            return EXIT_UNMEASURED
        try:
            gate = _load_gate()
        except Exception as exc:  # noqa: BLE001 -- report, never guess
            print("register-append: NOT MEASURED - the collision gate could not be "
                  f"loaded ({exc}). Nothing was written.", file=sys.stderr)
            return EXIT_UNMEASURED
        return pickup_lane(args, gate)

    try:
        row = build_row(
            kind=args.kind.upper(),
            owner=args.owner,
            branch=args.branch,
            scope=args.scope.strip(),
            ttl=args.ttl,
            co_owners=args.co_owner,
            baton_from=args.baton_from,
        )
    except ValueError as exc:
        print(f"register-append: refusing - {exc}", file=sys.stderr)
        return EXIT_UNMEASURED

    if not REGISTER.is_file():
        print(f"register-append: NOT MEASURED - no register at {REGISTER}",
              file=sys.stderr)
        return EXIT_UNMEASURED

    try:
        gate = _load_gate()
    except Exception as exc:  # noqa: BLE001 -- report, never guess
        print("register-append: NOT MEASURED - the collision gate could not be "
              f"loaded ({exc}), so this row was NOT checked against the open "
              "lanes. Refusing rather than appending unchecked.", file=sys.stderr)
        return EXIT_UNMEASURED

    if args.kind == "note":
        if args.dry_run:
            sys.stdout.write(row)
            print("register-append: dry run - rendered, not written.",
                  file=sys.stderr)
            return EXIT_OK
        rc = append_note(row, gate, REGISTER)
        if rc == EXIT_OK:
            _warn_if_invisible(REGISTER)
        return rc

    # THE WHOLE TRANSACTION, UNDER ONE LOCK. Reading the register, deciding,
    # and appending are one operation or they are a race: two filers can both
    # read a free lane and both append to it, which is two owners on one lane
    # produced by the tool written to prevent exactly that.
    with register_lock(REGISTER):
        existing = REGISTER.read_text(encoding="utf-8", errors="replace")
        # WRAPPED, and the wrapping is the fix for a defect this tool shipped.
        # `evaluate_claims` used to be called bare. When the gate's return type
        # widened from 2 categories to a verdict object, this line raised
        # `ValueError: too many values to unpack` -- an UNCAUGHT traceback, exit 1.
        # Exit 1 in this tool's own doctrine means "refused: the lane is held by
        # another owner", so a crash was indistinguishable from a legitimate refusal
        # by exit code alone, in the one tool the fleet has when the Bash path
        # denies and there is no Write tool. A crash must never be able to wear a
        # refusal's exit code; could-not-measure (3) is what it is.
        try:
            verdict = gate.evaluate_claims(row, gate.open_claims_in(existing))
        except Exception as exc:  # noqa: BLE001 -- report, never guess
            print("register-append: NOT MEASURED - the collision gate raised "
                  f"{type(exc).__name__}: {exc}. The row was NOT checked against "
                  "the open lanes and was NOT written. This is a crash, not a "
                  "refusal -- exit 3, never 1.", file=sys.stderr)
            return EXIT_UNMEASURED

        rc = _claim_verdict_refusal(verdict, args.i_have_coordinated)
        if rc is not None:
            return rc

        if args.kind == "release":
            rc = _check_release_reading(row, existing, args, gate)
            if rc is not None:
                return rc

        if args.dry_run:
            sys.stdout.write(row)
            print("register-append: dry run - checked, not written.", file=sys.stderr)
            return EXIT_OK

        append_row(row, REGISTER)
        print(row.rstrip("\n"))
        try:
            where = REGISTER.relative_to(REPO_ROOT)
        except ValueError:
            where = REGISTER
        print(f"register-append: appended to {where}", file=sys.stderr)
        _warn_if_invisible(REGISTER)
        return EXIT_OK


def pickup_lane(args, gate, register: Path | None = None) -> int:
    """Pick up a peer's lane: the baton RELEASE and YOUR CLAIM, one transaction.

    The refusal on `--baton-from` with a CLAIM has always prescribed this pair
    ("file the baton RELEASE first and then your own CLAIM"), and as two
    commands it is two transactions: between them the lane is FREE, so a third
    filer can claim it, and if the second command is refused or the session
    dies the lane is closed and held by nobody -- work released, not handed
    over. Here both rows are rendered at one clock reading, checked in order
    (the RELEASE through the same reading `register-release BATON_FROM=` uses,
    the CLAIM against the lanes as they stand AFTER that release), and written
    in ONE O_APPEND under `register_lock`, or not at all.
    """
    target = REGISTER if register is None else register
    now = datetime.now(timezone.utc)
    scope = args.scope.strip()
    try:
        release = build_row(kind="RELEASE", owner=args.owner, branch=args.branch,
                            scope=scope, now=now, baton_from=args.baton_from)
        claim = build_row(kind="CLAIM", owner=args.owner, branch=args.branch,
                          scope=scope, ttl=args.ttl or "72h",
                          co_owners=args.co_owner, now=now)
    except ValueError as exc:
        print(f"register-append: refusing - {exc}", file=sys.stderr)
        return EXIT_UNMEASURED
    if not target.is_file():
        print(f"register-append: NOT MEASURED - no register at {target}",
              file=sys.stderr)
        return EXIT_UNMEASURED
    with register_lock(target):
        existing = target.read_text(encoding="utf-8", errors="replace")
        ledger = existing if not existing or existing.endswith("\n") else existing + "\n"
        try:
            # BOTH rows to the verdict: it carries the node-half check for
            # every name on a CLAIM or RELEASE (signer AND baton holder), and
            # judges the CLAIM against the lanes left open after the RELEASE.
            verdict = gate.evaluate_claims(release + claim,
                                           gate.open_claims_in(ledger + release))
        except Exception as exc:  # noqa: BLE001 -- report, never guess
            print("register-append: NOT MEASURED - the collision gate raised "
                  f"{type(exc).__name__}: {exc}. Nothing was written.",
                  file=sys.stderr)
            return EXIT_UNMEASURED
        rc = _check_release_reading(release, existing, args, gate)
        if rc is not None:
            return rc
        rc = _claim_verdict_refusal(verdict, args.i_have_coordinated)
        if rc is not None:
            return rc
        if args.dry_run:
            sys.stdout.write(release + claim)
            print("register-append: dry run - both rows checked, not written.",
                  file=sys.stderr)
            return EXIT_OK
        try:
            # ONE write, VERIFIED: both rows or neither (review P3). A short
            # write is truncated back and reported, never left torn.
            _append_checked(target, (release + claim).encode("utf-8"))
        except SyncRefused as exc:
            print(f"register-append: NOT MEASURED - {exc}.", file=sys.stderr)
            return EXIT_UNMEASURED
        sys.stdout.write(release + claim)
        print(f"register-append: picked up `{args.branch}` from "
              f"`{args.baton_from}` - baton RELEASE + CLAIM appended under one "
              "lock.", file=sys.stderr)
    _warn_if_invisible(target)
    return EXIT_OK


def _claim_verdict_refusal(verdict, coordinated: bool):
    """Report the gate's verdict on a proposed CLAIM; an exit code to stop with, or None.

    ONE COPY, for every road that appends a CLAIM: `claim`, `pickup` and
    `land`. The messages are the ones `claim` always printed; extracting them
    is what keeps a second road from growing a second, drifting reading of the
    same verdict object.
    """
    if verdict.collisions:
        print("register-append: refusing to add a CLAIM for a lane another "
              "owner holds.", file=sys.stderr)
        for lane, other, lineno in verdict.collisions:
            print(f"  - lane `{lane}` is already claimed by `{other}` "
                  f"(open CLAIM at line {lineno})", file=sys.stderr)
        print("Either coordinate a handoff, wait for their RELEASE, or pick a "
              "different branch (see Village Rule in AGNOTE4482PHI.t1.md).",
              file=sys.stderr)
        return EXIT_REFUSED

    # A CONSENTED SHARE IS ALLOWED AND ANNOUNCED. An allow that prints nothing
    # cannot be told apart from a gate that did not run.
    for lane, other, lineno in verdict.shared:
        print(f"register-append: SHARED LANE - `{lane}` is held by `{other}` "
              f"(open CLAIM at line {lineno}), whose own row declares this "
              "claimant as a co-owner. Allowing: the incumbent declared it.",
              file=sys.stderr)

    # UNILATERAL. The hook emits `permissionDecision: "ask"` here and a human
    # answers. This tool has nobody to ask, so it refuses and names the flag
    # that answers the question -- rather than being the one path on which the
    # question is never put.
    if verdict.one_sided and not coordinated:
        print("register-append: refusing - this row does not collide only "
              "because of something IT declares. Nobody on the other side has "
              "said so:", file=sys.stderr)
        for owner, lane, other, lineno, witnesses in verdict.one_sided:
            print(f"  - `{owner}` claims lane `{lane}`, held by `{other}` "
                  f"(open CLAIM at line {lineno}); `{other}`'s open row does "
                  f"not declare `{owner}` back, so the sharing is UNILATERAL "
                  f"(shared participants: {', '.join(witnesses)}).",
                  file=sys.stderr)
        print("If you have coordinated -- or the incumbent is offline and you "
              "are picking the lane up -- re-run with --i-have-coordinated. "
              "The incumbent's own reciprocation is "
              "`make -C pmoves register-amend`.", file=sys.stderr)
        return EXIT_REFUSED

    if verdict.unreadable_co_owners:
        print("register-append: NOT MEASURED - this row declares `co-owners:` "
              "and names none the parser can read, so the shared-lane check ran "
              "WITHOUT them. Write each ID in backticks.", file=sys.stderr)
        return EXIT_UNMEASURED

    if verdict.unkeyed:
        for owner in verdict.unkeyed:
            print(f"register-append: NOT MEASURED - CLAIM by `{owner}` names no "
                  "branch the gate can read, so no lane was compared.",
                  file=sys.stderr)
        return EXIT_UNMEASURED

    # The hook ASKS here; this tool has nobody to ask, and the fallback
    # (the identity's home key) is the key under which one machine's
    # RELEASE closed another machine's lanes. Could-not-measure, not a pass.
    if getattr(verdict, "node_unmeasured", None):
        for owner, why in verdict.node_unmeasured:
            print(f"register-append: NOT MEASURED - `{owner}`: {why}. The row "
                  "was NOT written.", file=sys.stderr)
        return EXIT_UNMEASURED
    return None


def _check_release_reading(row: str, existing: str, args, gate):
    """Make the gate's READING of a RELEASE match what the filer asked for.

    Returns an exit code to stop with, or None to proceed. Checked by parsing
    the rendered row with the same pairing every reader uses, not by trusting
    the flags -- the row is what the fleet will read, not the command line.
    """
    ledger = existing if not existing or existing.endswith("\n") else existing + "\n"
    if not args.baton_from:
        if gate.baton_declared(row):
            print("register-append: refusing - this RELEASE's scope DECLARES a "
                  "`baton-from:` field, so every reader would treat it as a "
                  "baton. Quote the grammar inside a code span, or pass "
                  "--baton-from. Nothing was written.", file=sys.stderr)
            return EXIT_UNMEASURED
        if args.branch and gate.open_claims_in(ledger) == gate.open_claims_in(ledger + row):
            # Not refused: filing a release for a lane you no longer hold has
            # always been allowed, and history is full of it. But a release by
            # a NON-participant closes nothing, and the filer should hear that
            # rather than believe a peer's lane was passed.
            print(f"register-append: WARNING - this RELEASE closes nothing: no "
                  f"open row on `{args.branch}` is yours or declares you a "
                  "co-owner. To close a peer's row on that lane, name them: "
                  "BATON_FROM=<holder>.", file=sys.stderr)
        _announce_peer_closes(gate, ledger, row)
        return None
    problem = baton_refusal(gate, args.owner, args.baton_from)
    if problem:
        print(f"register-append: refusing - {problem}. Nothing was written.",
              file=sys.stderr)
        return EXIT_UNMEASURED
    # EVERY event on the new row, not `events[-1]`: the new row is the last
    # line, and the last EVENT is only that row's if nothing else is read as a
    # baton after it. Matched by line number, which cannot be wrong that way.
    new_line = (ledger + row).count("\n")
    mine = [e for e in gate.baton_events_in(ledger + row) if e.lineno == new_line]
    bad = [e for e in mine if e.problem]
    if len(mine) != 1 or bad:
        print("register-append: NOT MEASURED - the rendered row does not read "
              "back as exactly one valid baton ("
              + ("; ".join(e.problem for e in bad) if bad
                 else f"{len(mine)} baton events on the row") + "). "
              "Nothing was written.", file=sys.stderr)
        return EXIT_UNMEASURED
    event = mine[0]
    # A baton closes every lane it DECLARES with `branch:`, and a scope may
    # carry more `branch:` markers than --branch. The write road is narrower:
    # one baton row, one lane.
    extra = event.closed - {args.branch}
    if extra:
        print("register-append: refusing - the scope names "
              + ", ".join(f"`{x}`" for x in sorted(extra))
              + f", which `{event.holder}` also holds, declared with `branch:`, "
              "so every reader would close it too. One baton row, one lane: "
              "drop it from the scope and pass each lane as its own row. "
              "Nothing was written.", file=sys.stderr)
        return EXIT_REFUSED
    if not event.closed:
        print(f"register-append: WARNING - {event.warning}", file=sys.stderr)
        print("register-append: refusing - a baton that closes nothing "
              "records nothing. `make -C pmoves register-status` lists the "
              "lanes that peer actually holds. Nothing was written.",
              file=sys.stderr)
        return EXIT_REFUSED
    _announce_peer_closes(gate, ledger, row)
    return None


def _announce_peer_closes(gate, ledger: str, row: str) -> None:
    """Say, before writing, which OTHER owners' rows this release will close.

    Per the accords a release closes the lane for every participant
    (AGNOTE4482.md:1709-1713, KRISS_KROSS_ACCORD.md:12). That is a reversible
    adsorption -- the owner re-claiming supersedes it -- but it must never be
    silent: an allow that prints nothing cannot be told from a gate that did
    not run.
    """
    last = len(ledger.split("\n"))
    for pc in gate.peer_closes_in(ledger + row):
        if pc.release_line == last:
            print(f"register-append: closes `{', '.join(sorted(pc.lanes))}` on "
                  f"behalf of `{pc.owner}` (CLAIM line {pc.claim_line}, via "
                  f"{pc.via}). Reversible: the owner re-claiming supersedes it.",
                  file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """Dispatch, translating a lock timeout into could-not-measure.

    `LockUnavailable` means the transaction never ran: nothing was read against
    the open lanes and nothing was written. That is exit 3. It must never
    become exit 1, which in this tool means "another owner holds your lane" --
    a filer who backs off on that reading has been told a fact about the
    register that was never established.
    """
    try:
        return _dispatch(argv)
    except LockUnavailable as exc:
        print(f"register-append: NOT MEASURED - {exc}.", file=sys.stderr)
        return EXIT_UNMEASURED


def _guarded(argv=None) -> int:
    """Run main(), and never let an unexpected exception exit 1.

    The exit codes are a CONTRACT here -- 0 appended / 1 the lane is held / 3
    could not measure -- and python's default for an uncaught exception is 1.
    That collapses "this tool crashed" into "another owner holds your lane",
    which is the fleet's signature defect appearing inside the tool built to
    prevent it. A traceback is could-not-measure, and it is printed in full.
    """
    try:
        return main(argv)
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 -- the whole point is to not exit 1
        import traceback
        traceback.print_exc()
        print("register-append: NOT MEASURED - this tool crashed (traceback "
              "above). Nothing was written. Exit 3, NOT 1: a crash must not be "
              "indistinguishable from 'refused, the lane is held'.",
              file=sys.stderr)
        return EXIT_UNMEASURED


def _utf8_stdio() -> None:
    """Print rows as UTF-8, whatever the console's code page.

    Rows are free text. On a Windows pipe or redirect python encodes stdout
    with the ANSI code page (cp1252), which has no arrows and no U+2028, so
    printing a row raised UnicodeEncodeError half-way through a report: the
    tool crashed on a register it had read correctly. Only stream OUTPUT
    changes here -- every register write is bytes and never passes through
    these streams. That output includes --dry-run's rendered row, which a
    pipe now receives as the same UTF-8 bytes the real write would append. A
    parent that decodes this tool's output as cp1252 sees `·` garbled instead
    of a crash. `errors="replace"` (stderr's default was backslashreplace)
    means a stream that still cannot take a char shows `?` rather than
    crashing. Called from the CLI entry only, so
    an in-process caller's (or pytest's) streams are left as they were; the
    getattr guard covers streams that are not a TextIOWrapper at all.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(Exception):
                reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    _utf8_stdio()
    sys.exit(_guarded())
