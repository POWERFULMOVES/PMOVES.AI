"""Tests for register_append -- the sanctioned register write path.

The point of this tool is that an agent with no Write tool can still file a
row, and cannot file a bad one. Both halves are asserted: it must refuse a held
lane and an unenforceable claim, AND it must actually append a valid row. A
sanctioned path that only refuses is the deadlock it exists to prevent.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import threading
import contextlib
import hashlib
import json
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "register_append.py"
HELD = (
    "- `2026-01-01T00:00:00Z` CLAIM `AGENT-A` branch: `feat/widget` "
    "· scope: **holding this lane.**\n"
)


def _load():
    # REGISTERED IN sys.modules, which it was not before. `exec_module` alone
    # produces a working module for anything that resolves names through the
    # module object -- which is why this loader looked fine for 60-odd tests --
    # but pydantic resolves a model's type namespace through
    # `sys.modules[cls.__module__]`. With the module absent from sys.modules,
    # `Literal` and `Annotated` cannot be resolved and every model raises
    # "`RegisterRow` is not fully defined". The module under test was fine; the
    # loader was lying about how Python loads modules.
    spec = importlib.util.spec_from_file_location("register_append", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["register_append"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def mod(tmp_path: Path, monkeypatch):
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    register.write_text("# register\n" + HELD, encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)
    return m


def _rows(mod) -> list[str]:
    return [l for l in mod.REGISTER.read_text(encoding="utf-8").split("\n")
            if l.startswith("- `")]


# --- it says no --------------------------------------------------------------

def test_refuses_a_lane_another_owner_holds(mod):
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--scope", "mine now"])
    assert rc == mod.EXIT_REFUSED
    assert len(_rows(mod)) == 1, "a refused claim must not be written"


def test_refuses_a_claim_that_names_no_branch(mod):
    """A claim with no lane is unenforceable -- the gate has nothing to compare.

    78 rows in the live register are already in that state, which is why this
    is refused at the door rather than accepted and reported later.
    """
    rc = mod.main(["claim", "--owner", "AGENT-B", "--scope", "vague"])
    assert rc == mod.EXIT_UNMEASURED
    assert len(_rows(mod)) == 1


def test_refuses_a_row_with_no_owner(mod):
    assert mod.main(["claim", "--branch", "feat/x", "--scope", "s"]) == mod.EXIT_UNMEASURED


def test_refuses_a_row_with_no_scope(mod):
    assert mod.main(["claim", "--owner", "A", "--branch", "feat/x",
                     "--scope", "   "]) == mod.EXIT_UNMEASURED


def test_refuses_an_unparseable_ttl(mod):
    assert mod.main(["claim", "--owner", "A", "--branch", "feat/x",
                     "--scope", "s", "--ttl", "soonish"]) == mod.EXIT_UNMEASURED


def test_a_gate_that_will_not_load_refuses_rather_than_appending(mod, monkeypatch):
    """Could-not-measure is not a pass, including when the checker is broken.

    Appending unchecked because the collision gate failed to import would make
    the tool a way to bypass the very check it exists to perform.
    """
    monkeypatch.setattr(mod, "_load_gate", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert mod.main(["claim", "--owner", "B", "--branch", "feat/free",
                     "--scope", "s"]) == mod.EXIT_UNMEASURED
    assert len(_rows(mod)) == 1


# --- it says yes -------------------------------------------------------------

def test_appends_a_free_lane_end_to_end(mod):
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free",
                   "--ttl", "72h", "--scope", "new work"])
    assert rc == mod.EXIT_OK
    rows = _rows(mod)
    assert len(rows) == 2
    assert "CLAIM `AGENT-B`" in rows[1]
    assert "branch: `feat/free`" in rows[1]
    assert "TTL 72h (expires" in rows[1]


def test_the_same_owner_may_hold_several_lanes(mod):
    """Re-claiming under your own identity is the routine case, not a clash."""
    mod.main(["claim", "--owner", "AGENT-A", "--branch", "feat/second",
              "--scope", "also mine"])
    assert len(_rows(mod)) == 2


def test_dry_run_checks_but_writes_nothing(mod):
    assert mod.main(["claim", "--owner", "B", "--branch", "feat/free",
                     "--scope", "s", "--dry-run"]) == mod.EXIT_OK
    assert len(_rows(mod)) == 1


# --- the timestamp invariant, at the source ----------------------------------

def test_the_timestamp_is_read_from_the_clock_not_rounded(mod):
    """41 of 404 live rows are postdated and 89% carry `:00` seconds, because
    they were typed. A generated stamp cannot be either."""
    before = datetime.now(timezone.utc).replace(microsecond=0)
    mod.main(["claim", "--owner", "B", "--branch", "feat/free", "--scope", "s"])
    after = datetime.now(timezone.utc)
    ts = re.search(r"`([0-9T:\-]+Z)`", _rows(mod)[1]).group(1)
    parsed = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    assert before - timedelta(seconds=1) <= parsed <= after


def test_the_ttl_expiry_is_derived_from_that_same_stamp(mod):
    row = mod.build_row("CLAIM", "B", "feat/x", "s", ttl="72h",
                        now=datetime(2026, 9, 2, 11, 0, 0, tzinfo=timezone.utc))
    assert "`2026-09-02T11:00:00Z`" in row
    assert "expires `2026-09-05T11:00:00Z`" in row


def test_co_owners_render_in_the_documented_grammar(mod):
    row = mod.build_row("RELEASE", "B850-CLAUDE (Knuckles)", "fix/x", "done",
                        co_owners=["4090-CLAUDE:filed the blocker", "Z890-CLAUDE"])
    assert "co-owners: `4090-CLAUDE` (filed the blocker), `Z890-CLAUDE`" in row


# --- append-only is a property of the syscall --------------------------------

def test_append_never_truncates(mod):
    original = mod.REGISTER.read_text(encoding="utf-8")
    mod.append_row("- `t` RELEASE `X` scope: y", mod.REGISTER)
    after = mod.REGISTER.read_text(encoding="utf-8")
    assert after.startswith(original), "existing bytes must survive verbatim"
    assert len(after) > len(original)


# --- docs mode: prose may move, rows may not ---------------------------------

DOC = "# register\n\n## Anchor Heading\n" + HELD


@pytest.fixture()
def docmod(tmp_path: Path, monkeypatch):
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    register.write_text(DOC, encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)
    return m


def test_docs_insert_is_pure_insertion(docmod):
    before = docmod.REGISTER.read_text(encoding="utf-8")
    rc = docmod.insert_docs("## Anchor Heading", "### New Section\n\nprose.\n\n")
    assert rc == docmod.EXIT_OK
    after = docmod.REGISTER.read_text(encoding="utf-8")
    assert "### New Section" in after
    assert docmod._ledger_rows(before) == docmod._ledger_rows(after)
    # every original byte survives, in order
    assert after.replace("### New Section\n\nprose.\n\n", "", 1) == before


def test_docs_insert_refuses_a_missing_anchor(docmod):
    assert docmod.insert_docs("## Nope", "x") == docmod.EXIT_UNMEASURED


def test_docs_insert_refuses_an_ambiguous_anchor(docmod):
    """Two matches means the insertion point is a guess, and a guess in a
    provenance file is not an operation this tool will perform."""
    docmod.REGISTER.write_text(DOC + "\n## Anchor Heading\n", encoding="utf-8")
    assert docmod.insert_docs("## Anchor Heading", "x") == docmod.EXIT_UNMEASURED


def test_docs_insert_refuses_text_that_would_add_a_row(docmod):
    """Prose mode must not become a second, unchecked way to file a claim."""
    rc = docmod.insert_docs(
        "## Anchor Heading",
        "- `2026-09-02T11:00:00Z` CLAIM `SNEAKY` branch: `feat/widget` · scope: x\n",
    )
    assert rc == docmod.EXIT_REFUSED
    assert "SNEAKY" not in docmod.REGISTER.read_text(encoding="utf-8")


# --- the merged gate contract -------------------------------------------------
#
# `evaluate_claims` returned `(collisions, unkeyed)` here and a four-category
# verdict on main. Called bare, the widened return raised
# `ValueError: too many values to unpack` -- an UNCAUGHT traceback, exit 1 --
# in the one tool the fleet has when the Bash path denies and there is no Write
# tool. Exit 1 in this tool's doctrine means "refused: the lane is held by
# another owner", so the crash was indistinguishable from a legitimate refusal
# by exit code alone: this fleet's signature defect, inside the tool built to
# prevent it.
#
# These run through main() -> _load_gate(), so they exercise the REAL hook
# module rather than a stub. That is deliberate: it is the property that would
# have caught the incompatible merge in CI instead of at a deadlock.

def test_the_verdict_object_carries_all_four_categories(mod):
    """A tuple return is what made the widening silent. Pin the shape."""
    gate = mod._load_gate()
    v = gate.evaluate_claims(
        "- `t` CLAIM `AGENT-B` branch: `feat/widget` · scope: **x.**",
        gate.open_claims_in(mod.REGISTER.read_text(encoding="utf-8")),
    )
    for field in ("collisions", "shared", "one_sided", "unkeyed",
                  "unreadable_co_owners"):
        assert hasattr(v, field), f"verdict lost {field}"
    assert v.collisions, "the held lane must still collide"


def test_open_claims_carry_participants_through_the_sanctioned_path(mod):
    """The 4-tuple `main` introduced must survive here, not just in the hook."""
    gate = mod._load_gate()
    claims = gate.open_claims_in(mod.REGISTER.read_text(encoding="utf-8"))
    entry = next(iter(claims.values()))[0]
    assert len(entry) == 4, f"open_claims_in arity drifted: {entry!r}"
    _lineno, _lanes, _as_written, participants = entry
    assert participants, "a row's participants must at least contain its owner"


def test_a_gate_crash_is_could_not_measure_never_a_refusal(mod, monkeypatch):
    """A crash must not be able to wear a refusal's exit code.

    3 says "I did not check this"; 1 says "another owner holds your lane". A
    reader who cannot tell them apart retries forever or gives up wrongly, and
    the whole reason this tool exists is that could-not-measure is not a pass.
    """
    class _Boom:
        def open_claims_in(self, _text):
            return {}

        def evaluate_claims(self, _row, _open):
            raise ValueError("too many values to unpack (expected 3)")

    monkeypatch.setattr(mod, "_load_gate", lambda: _Boom())
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/unheld",
                   "--scope", "new work"])
    assert rc == mod.EXIT_UNMEASURED, (
        f"a gate crash returned {rc}; 1 is 'the lane is held', not 'I crashed'"
    )
    assert len(_rows(mod)) == 1, "nothing may be written after a crash"


def test_the_top_level_guard_never_exits_one(mod, monkeypatch):
    monkeypatch.setattr(mod, "main",
                        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert mod._guarded([]) == mod.EXIT_UNMEASURED


# --- the three-way verdict reaches the sanctioned path ------------------------

_RECIPROCATED = (
    "- `2026-01-01T00:00:00Z` CLAIM `AGENT-A` branch: `feat/widget` · "
    "co-owners: `AGENT-B` (ran the validation) · scope: **holding.**\n"
)


def test_a_reciprocated_share_is_appended_and_announced(mod, capsys):
    mod.REGISTER.write_text("# register\n" + _RECIPROCATED, encoding="utf-8")
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--scope", "sharing the lane"])
    assert rc == mod.EXIT_OK
    assert "SHARED LANE" in capsys.readouterr().err
    assert len(_rows(mod)) == 2


def test_a_unilateral_declaration_is_refused_until_it_is_acknowledged(mod, capsys):
    """The hook asks a human here. A CLI has nobody to ask, so it refuses.

    Without this the sanctioned path would be the ONE route on which the
    question is never put -- a gate that can be walked around by using the door
    it recommends.
    """
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--scope", "picking this up",
                   "--co-owner", "AGENT-A:I say we are sharing"])
    assert rc == mod.EXIT_REFUSED
    err = capsys.readouterr().err
    assert "UNILATERAL" in err
    assert "--i-have-coordinated" in err
    assert len(_rows(mod)) == 1, "a refused claim must not be written"

    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--scope", "picking this up",
                   "--co-owner", "AGENT-A:I say we are sharing",
                   "--i-have-coordinated"])
    assert rc == mod.EXIT_OK
    assert len(_rows(mod)) == 2


# --- amend: the next deadlock instance, closed --------------------------------
#
# #2858's co-owner workflow requires the INCUMBENT to add `co-owners:` to a row
# they already filed. That is an in-place edit of one line: `sed -i` and
# `perl -pi` on the register are refused by the gate, register-claim only
# appends, and register-docs refuses anything that changes a ledger row. The
# field that SUPPRESSES a collision had no sanctioned way to be set from a shell.

def test_amend_adds_co_owners_to_your_own_open_row(mod, capsys):
    rc = mod.main(["amend", "--owner", "AGENT-A", "--branch", "feat/widget",
                   "--co-owner", "AGENT-B:ran the validation"])
    assert rc == mod.EXIT_OK, capsys.readouterr().err
    rows = _rows(mod)
    assert len(rows) == 1, "an amend must not add a row"
    assert "co-owners: `AGENT-B` (ran the validation)" in rows[0]
    assert "feat/widget" in rows[0] and "holding this lane" in rows[0]


def test_the_amended_row_reciprocates_for_real(mod):
    """The point of the amend is that the GATE then allows the other node."""
    assert mod.main(["amend", "--owner", "AGENT-A", "--branch", "feat/widget",
                     "--co-owner", "AGENT-B"]) == mod.EXIT_OK
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--scope", "sharing the lane"])
    assert rc == mod.EXIT_OK, "the amend did not actually reciprocate"


def test_amend_refuses_a_row_you_did_not_file(mod, capsys):
    """Attribution and authority are different powers.

    You may declare who worked WITH you. You may not edit someone else's
    declaration of who worked with them.
    """
    rc = mod.main(["amend", "--owner", "AGENT-Z", "--branch", "feat/widget",
                   "--co-owner", "AGENT-Z"])
    assert rc == mod.EXIT_REFUSED
    assert "only amend a row you filed" in capsys.readouterr().err
    assert "AGENT-Z" not in _rows(mod)[0]


def test_amend_refuses_a_lane_you_have_no_open_row_for(mod):
    assert mod.main(["amend", "--owner", "AGENT-A", "--branch", "feat/other",
                     "--co-owner", "AGENT-B"]) == mod.EXIT_REFUSED


def test_amend_is_a_pure_insertion_into_exactly_one_row(mod):
    original = mod.REGISTER.read_text(encoding="utf-8")
    mod.REGISTER.write_text(
        original + "- `2026-01-02T00:00:00Z` CLAIM `AGENT-C` branch: "
                   "`feat/other` · scope: **untouched.**\n",
        encoding="utf-8")
    before = _rows(mod)
    assert mod.main(["amend", "--owner", "AGENT-A", "--branch", "feat/widget",
                     "--co-owner", "AGENT-B"]) == mod.EXIT_OK
    after = _rows(mod)
    assert len(before) == len(after) == 2
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert changed == [0], f"an amend touched {len(changed)} rows"
    inserted = " " + chr(183) + " co-owners: `AGENT-B`"
    assert after[0].replace(inserted, "", 1) == before[0], (
        "the amended row is not the original plus one insertion"
    )


def test_amend_extends_an_existing_co_owner_field(mod):
    mod.REGISTER.write_text("# register\n" + _RECIPROCATED, encoding="utf-8")
    assert mod.main(["amend", "--owner", "AGENT-A", "--branch", "feat/widget",
                     "--co-owner", "AGENT-D"]) == mod.EXIT_OK
    row = _rows(mod)[0]
    assert "`AGENT-D`" in row and "`AGENT-B`" in row, (
        "extending the field must not drop the incumbent declaration"
    )
    assert row.count("co-owners:") == 1


def test_amend_needs_a_branch_and_a_co_owner(mod):
    assert mod.main(["amend", "--owner", "AGENT-A", "--branch", "feat/widget"]) \
        == mod.EXIT_UNMEASURED
    assert mod.main(["amend", "--owner", "AGENT-A", "--co-owner", "X"]) \
        == mod.EXIT_UNMEASURED


def test_amend_handles_the_grammar_the_register_actually_uses(tmp_path, monkeypatch):
    """18 of 264 CLAIM rows carry ` \\xb7 scope:`. The first cut refused the other 246.

    `build_row` emits that separator, so a fixture built to the tool's own
    output passes while every hand-filed historical row -- which is exactly what
    an incumbent would need to amend -- returns "could not measure". Found by
    running the amend against a copy of the LIVE register instead of a fixture.
    """
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    bare = ("- `2026-06-11T21:30:00-04:00` CLAIM `COWORK-CLAUDE` scope: "
            "Scaffold the bridge. branch: `feat/hirag-mcp-bridge`\n")
    register.write_text("# register\n" + bare, encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)

    assert m.main(["amend", "--owner", "COWORK-CLAUDE",
                   "--branch", "feat/hirag-mcp-bridge",
                   "--co-owner", "DEMO-PEER:reviewed"]) == m.EXIT_OK
    row = _rows(m)[0]
    assert "co-owners: `DEMO-PEER` (reviewed)" in row
    assert "scope: Scaffold the bridge." in row, "the scope must survive intact"
    assert len(_rows(m)) == 1


def test_amend_leaves_a_row_with_no_scope_field_valid(tmp_path, monkeypatch):
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    register.write_text(
        "# register\n- `2026-01-01T00:00:00Z` CLAIM `AGENT-A` branch: `feat/x`\n",
        encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)
    assert m.main(["amend", "--owner", "AGENT-A", "--branch", "feat/x",
                   "--co-owner", "AGENT-B"]) == m.EXIT_OK
    assert "co-owners: `AGENT-B`" in _rows(m)[0]
    assert len(_rows(m)) == 1


# --------------------------------------------------------------------------
# Two defects found by driving `amend` against a copy of the LIVE register
# instead of a fixture. Both are the same shape as the bug this whole lane
# exists to remove -- a literal matched anywhere in the text, including inside
# prose that merely QUOTES the grammar -- and both were invisible to the tool's
# own purity check, because inserting in the wrong place is still an insertion.
#
# MEASURED before the fix, on a copy of the live register:
#
#     amend --owner 'B850-CLAUDE (Knuckles)' --branch chore/cli-prereq-preflight
#     -> EXIT=0 "amended line 2657 ... one row changed by insertion only"
#
# The row it amended has its own lane `feat/register-co-owner-attribution` and
# merely cites `chore/cli-prereq-preflight` inside a ``...`` example. The field
# went into the middle of the sentence "a `co-owners:` field", so the real field
# was never set and the tool reported success.
# --------------------------------------------------------------------------


def test_amend_is_not_aimed_by_a_branch_the_row_only_cites(tmp_path, monkeypatch):
    """A ``quoted example`` is documentation, not a claim on the lane."""
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    citing = (
        "- `2026-09-01T00:00:00Z` CLAIM `OWNER-NODE` branch: `feat/real-lane` "
        "\xb7 scope: **Deliverable:** a `co-owners:` field, e.g. "
        "``branch: `chore/quoted-lane` \xb7 **TTL n/a**``.\n"
    )
    register.write_text("# register\n" + citing, encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)
    before = register.read_text(encoding="utf-8")

    assert m.main(["amend", "--owner", "OWNER-NODE",
                   "--branch", "chore/quoted-lane",
                   "--co-owner", "PROBE:note"]) == m.EXIT_REFUSED
    assert register.read_text(encoding="utf-8") == before, (
        "a cited branch aimed the amend at a row that does not hold that lane"
    )


def test_amend_picks_the_row_that_really_holds_the_lane(tmp_path, monkeypatch):
    """The A/B control: same citation present, plus the row that truly holds it."""
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    citing = (
        "- `2026-09-01T00:00:00Z` CLAIM `OWNER-NODE` branch: `feat/real-lane` "
        "\xb7 scope: e.g. ``branch: `chore/quoted-lane` \xb7 **TTL n/a**``.\n"
    )
    real = (
        "- `2026-09-01T00:00:00Z` CLAIM `OWNER-NODE` branch: `chore/quoted-lane` "
        "\xb7 scope: **the row that really holds it.**\n"
    )
    register.write_text("# register\n" + citing + real, encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)

    assert m.main(["amend", "--owner", "OWNER-NODE",
                   "--branch", "chore/quoted-lane",
                   "--co-owner", "PROBE:note"]) == m.EXIT_OK
    rows = _rows(m)
    assert "co-owners:" not in rows[0], "amended the citing row"
    assert "co-owners: `PROBE` (note)" in rows[1]
    assert "``branch: `chore/quoted-lane`" in rows[0], "the citation was edited"


def test_amend_ignores_a_co_owners_mention_in_the_prose(tmp_path, monkeypatch):
    """The field goes in the header, never into a sentence that discusses it."""
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    row = (
        "- `2026-09-01T00:00:00Z` CLAIM `OWNER-NODE` branch: `feat/real-lane` "
        "\xb7 scope: **Deliverable:** a `co-owners:` field carrying IDs.\n"
    )
    register.write_text("# register\n" + row, encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)

    assert m.main(["amend", "--owner", "OWNER-NODE",
                   "--branch", "feat/real-lane",
                   "--co-owner", "PROBE:note"]) == m.EXIT_OK
    amended = _rows(m)[0]
    header = amended[:amended.index("scope:")]
    assert "co-owners: `PROBE` (note)" in header, (
        "the field was inserted into the prose, not the header: " + amended
    )
    assert "**Deliverable:** a `co-owners:` field carrying IDs." in amended, (
        "the sentence discussing the field was rewritten"
    )


def test_a_row_whose_timestamp_is_not_an_iso_date_refuses_cleanly(
        tmp_path, monkeypatch):
    """`open_claims_in` accepts it, `_ledger_rows` does not -- say so, do not raise.

    The gap used to reach `before.index(row)` and throw. Exit 3 either way
    thanks to `_guarded`, but a sanctioned road that prints a traceback teaches
    the reader that the road is broken rather than that the input is.
    """
    m = _load()
    register = tmp_path / "AGNOTE4482PHI.t1.md"
    register.write_text(
        "# register\n- `t0` CLAIM `OWNER-NODE` branch: `feat/real-lane` "
        "\xb7 scope: **x.**\n", encoding="utf-8")
    monkeypatch.setattr(m, "REGISTER", register)
    before = register.read_text(encoding="utf-8")

    assert m.main(["amend", "--owner", "OWNER-NODE",
                   "--branch", "feat/real-lane",
                   "--co-owner", "PROBE:note"]) == m.EXIT_UNMEASURED
    assert register.read_text(encoding="utf-8") == before


# --- the check and the append are ONE transaction ---------------------------
# THE GATE'S OWN FAILURE MODE, INSIDE THE TOOL BUILT TO CLOSE IT. Two filers
# read a free lane, both pass evaluate_claims(), and both append: one lane, two
# owners, produced by the sanctioned path under exactly the concurrent filing it
# exists to support. O_APPEND orders bytes; it does not order decisions.
#
# The window is forced open deliberately in these tests rather than hoped for.
# A race test that relies on timing passes on a fast box and reports nothing.


class _RaceGate:
    """The real gate, with the read/check/append window held open on request.

    Purely test-side: `_dispatch()` obtains the gate through `_load_gate()`, so
    the delay is injected by patching that lookup. No fault-injection seam is
    added to the shipped tool, which would be a second thing to get wrong.
    """

    def __init__(self, real, arrive):
        self._real = real
        self._arrive = arrive

    def __getattr__(self, name):
        return getattr(self._real, name)

    def evaluate_claims(self, proposed, existing):
        verdict = self._real.evaluate_claims(proposed, existing)
        self._arrive()          # after the read, before the append
        return verdict


def test_two_threads_racing_one_free_lane_cannot_both_land(mod, monkeypatch):
    """Both filers reach the decision point with the lane free. One row lands.

    Pre-fix this returns [EXIT_OK, EXIT_OK] and writes two rows for one lane.
    The barrier makes that deterministic: neither filer can append until both
    have read, which is the interleaving Codex described.

    Post-fix the second filer cannot even READ until the first has appended, so
    it waits, sees the row, and refuses. The barrier then times out, which is
    the positive evidence that the two transactions were serialized rather than
    merely lucky.
    """
    lane = "feat/free-lane-under-race"
    barrier = threading.Barrier(2)
    tripped = []

    def arrive():
        try:
            barrier.wait(timeout=2.0)
            tripped.append(True)
        except threading.BrokenBarrierError:
            pass    # serialized: the other filer never got here at the same time

    real = mod._load_gate()
    monkeypatch.setattr(mod, "_load_gate", lambda: _RaceGate(real, arrive))

    results = {}

    def file_row(owner):
        results[owner] = mod.main(
            ["claim", "--owner", owner, "--branch", lane, "--scope", "racing"])

    threads = [threading.Thread(target=file_row, args=(o,))
               for o in ("AGENT-B", "AGENT-C")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
        assert not t.is_alive(), "a filer never returned -- the lock deadlocked"

    rows = [r for r in _rows(mod) if lane in r]
    assert len(rows) == 1, (
        f"one lane, {len(rows)} owners: {rows}. The check and the append are "
        "not one transaction."
    )
    assert sorted(results.values()) == [mod.EXIT_OK, mod.EXIT_REFUSED], (
        f"exactly one filer must be told no: {results}"
    )
    assert not tripped, (
        "both filers were inside the decision window at once, so the "
        "transactions were not serialized"
    )


_RACE_CHILD = r"""
import importlib.util, os, sys, time, pathlib
TOOL, REG, BARRIER, OWNER, LANE = sys.argv[1:6]
spec = importlib.util.spec_from_file_location("register_append", TOOL)
mod = importlib.util.module_from_spec(spec)
sys.modules["register_append"] = mod  # pydantic resolves types via sys.modules
spec.loader.exec_module(mod)
mod.REGISTER = pathlib.Path(REG)

real = mod._load_gate()

class Gate:
    def __getattr__(self, name):
        return getattr(real, name)
    def evaluate_claims(self, proposed, existing):
        v = real.evaluate_claims(proposed, existing)
        # Filesystem barrier: announce, then wait for the other process to have
        # read too. Both children are therefore holding a 'lane is free' verdict
        # at the same moment -- if the lock does not exist.
        with open(BARRIER, 'a') as fh:
            fh.write(str(os.getpid()) + '\n')
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if len(open(BARRIER).read().split()) >= 2:
                break
            time.sleep(0.02)
        return v

mod._load_gate = lambda: Gate()
sys.exit(mod.main(['claim', '--owner', OWNER, '--branch', LANE,
                   '--scope', 'racing across processes']))
"""


def test_two_PROCESSES_racing_one_free_lane_cannot_both_land(mod, tmp_path):
    """The same race between separate processes -- what the fleet actually does.

    The threaded test above proves the lock serializes two open file
    descriptions; only this one proves it serializes two `make register-claim`
    invocations, which is the case in the report.
    """
    lane = "feat/free-lane-cross-process"
    child = tmp_path / "race_child.py"
    child.write_text(_RACE_CHILD, encoding="utf-8")
    barrier = tmp_path / "barrier.txt"
    barrier.write_text("", encoding="utf-8")

    procs = [
        subprocess.Popen(
            [sys.executable, str(child), str(TOOL), str(mod.REGISTER),
             str(barrier), owner, lane],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for owner in ("AGENT-B", "AGENT-C")
    ]
    outs = [p.communicate(timeout=90) for p in procs]
    codes = [p.returncode for p in procs]

    rows = [r for r in _rows(mod) if lane in r]
    assert len(rows) == 1, (
        f"one lane, {len(rows)} owners across processes: {rows}\n"
        + "\n".join(o[1] for o in outs)
    )
    assert sorted(codes) == [mod.EXIT_OK, mod.EXIT_REFUSED], (
        f"exit codes {codes}\n" + "\n".join(o[1] for o in outs)
    )


def test_a_lock_this_tool_cannot_take_is_exit_3_and_never_exit_1(mod, monkeypatch):
    """A wedged holder must not be reported as 'another owner holds your lane'.

    Exit 1 is a fact about the register. If the transaction never ran, no such
    fact was established, and a filer who backs off on that reading has been
    misinformed by the only write path they have.
    """
    monkeypatch.setattr(mod, "LOCK_TIMEOUT_SECONDS", 0.2)
    before = mod.REGISTER.read_text(encoding="utf-8")
    with mod.register_lock(mod.REGISTER):
        rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/blocked",
                       "--scope", "cannot get in"])
    assert rc == mod.EXIT_UNMEASURED, f"a lock timeout must be 3, got {rc}"
    assert mod.REGISTER.read_text(encoding="utf-8") == before


def test_the_read_modify_write_roads_take_the_lock_too(mod, monkeypatch, tmp_path):
    """`docs` and `amend` rewrite the WHOLE file, so an unlocked append is LOST.

    Codex named only the append path. These two are worse in kind: the append
    race duplicates a row, while a read-modify-write racing an append DELETES
    one, silently, from a ledger whose whole contract is append-only. Both must
    contend for the same lock, which is what this asserts.
    """
    monkeypatch.setattr(mod, "LOCK_TIMEOUT_SECONDS", 0.2)
    prose = tmp_path / "block.md"
    prose.write_text("some prose\n", encoding="utf-8")
    before = mod.REGISTER.read_text(encoding="utf-8")

    with mod.register_lock(mod.REGISTER):
        docs_rc = mod.main(["docs", "--anchor", "# register",
                            "--text-file", str(prose)])
        amend_rc = mod.main(["amend", "--owner", "AGENT-A",
                             "--branch", "feat/widget", "--co-owner", "AGENT-B"])

    assert docs_rc == mod.EXIT_UNMEASURED, f"docs ignored the lock: {docs_rc}"
    assert amend_rc == mod.EXIT_UNMEASURED, f"amend ignored the lock: {amend_rc}"
    assert mod.REGISTER.read_text(encoding="utf-8") == before


# --- the make road: a field value must never become a shell word -------------

MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"
DOCKER_GUARD_FILE = Path(__file__).resolve().parents[2] / "tests" / "_destructive_docker_guard.py"


def _docker_guard():
    """pmoves/tests' guard module: the one that defines what a stub dir is.

    Reuses the instance pmoves/tests/conftest.py registered when both trees
    are collected in one session, so there is one STUB definition, not two.
    """
    name = "pmoves_tests_destructive_docker_guard"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, DOCKER_GUARD_FILE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def stub_docker_env(tmp_path_factory):
    """The REAL make runs; docker/docker-compose/supabase resolve to recorders.

    Same helper as pmoves/tests' `stub_docker_path` fixture (this directory is
    outside that conftest). pmoves/tests' session guard refuses a make spawn
    whose PATH does not start with such a stub dir, so without this the test
    was refused whenever both trees were collected together, and ran unguarded
    when run alone.
    """
    if os.name == "nt":
        pytest.skip("stub tool dir uses POSIX sh recorders")
    return _docker_guard().build_stub_env(tmp_path_factory.mktemp("stub-docker"), stub_make=False)
REGISTER_TARGETS = ("register-claim", "register-release", "register-amend",
                    "register-docs", "register-note", "register-land",
                    "register-pickup", "register-sync", "register-status")
# Everything a caller supplies. ARGS included since review of #3574 (P1-c): it
# was "expanded deliberately" as flags, and `ARGS='--dry-run ; cmd'` ran cmd.
FIELD_VARS = ("OWNER", "BRANCH", "SCOPE", "TTL", "CO_OWNER", "ANCHOR", "TEXT_FILE",
              "FROM", "ROWS", "BATON_FROM", "ARGS")


def _register_recipe_lines():
    """The tab-indented recipe lines of the four register targets."""
    text = MAKEFILE.read_text(encoding="utf-8")
    out, current = [], None
    for line in text.split("\n"):
        if line.startswith("\t"):
            if current:
                out.append((current, line))
            continue
        name = line.split(":")[0].strip()
        current = name if name in REGISTER_TARGETS else None
    return out


def test_no_register_field_is_expanded_into_a_recipe_line():
    """A value interpolated into a recipe is handed to a SHELL before python.

    Measured at 776b429b9, when SCOPE already travelled by environment and only
    the emptiness guard still expanded it:

        make register-claim ... SCOPE='scope with `touch /tmp/MARK` inside'
        -> the recorded row was CORRECT, and /tmp/MARK was created

    A correct row is not the whole test; the command ran. 6 of 7 field/target
    combinations executed an embedded substitution, OWNER / BRANCH / TTL /
    ANCHOR having no environment door at all. The guards now test the exported
    variable, so no field is ever part of a command string.
    """
    offenders = []
    for target, line in _register_recipe_lines():
        for var in FIELD_VARS:
            if "$(%s)" % var in line or "$(or $(%s)" % var in line:
                offenders.append(f"{target}: {line.strip()}")
    assert not offenders, (
        "register field values expanded into a recipe -- a shell sees them "
        "before python does:\n  " + "\n  ".join(offenders)
    )


def test_the_register_targets_use_a_dependency_aware_interpreter():
    """`$(PYTHON)` honours no PEP 723 declaration.

    `register_append.py` imports the collision hook, which needs PyYAML to read
    the identity vocabulary. Without it the gate compares owner strings exactly
    -- and one identity in this register spells itself several ways, so a
    RELEASE stops closing the CLAIM it is closing.
    """
    bad = [f"{t}: {l.strip()}" for t, l in _register_recipe_lines()
           if "register_append.py" in l and "$(REGISTER_PYTHON)" not in l]
    assert not bad, (
        "the sanctioned path must run on an interpreter chosen for the gate's "
        "dependencies:\n  " + "\n  ".join(bad))


def test_the_tool_declares_its_own_pep723_dependency():
    """The hook's block does nothing for an interpreter chosen by THIS file.

    `uv run --script` reads the PEP 723 block of the script it is pointed at.
    Pointed at `register_append.py`, the hook's declaration is never consulted.
    """
    head = TOOL.read_text(encoding="utf-8").split('"""')[0]
    assert "# /// script" in head, "no PEP 723 block"
    assert "pyyaml" in head, f"PyYAML not declared:\n{head}"


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_substitution_in_a_field_value_is_not_executed_by_make(tmp_path, stub_docker_env):
    """The behavioural half of the static check above. Runs the real target.

    `--dry-run`, so nothing is written to any register; the marker file is the
    only evidence sought. The recipe chain, read before stubbing: parse-time
    $(shell) probes (python/uv/date/git/hostname), a usage check, then
    `$(REGISTER_PYTHON) tools/register_append.py claim --dry-run`, which reads
    the register, takes an O_RDONLY flock on it and returns before
    `append_row` (register_append.py, the `if args.dry_run:` branch of the
    claim transaction). Nothing on it spawns docker, and the recorders are
    asserted empty below so a future recipe change that does is caught.
    """
    marker = tmp_path / "EXECUTED"
    payload = "scope with `touch %s` inside" % marker
    r = subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-claim",
         "OWNER=PROBE-NODE", "BRANCH=fix/probe-lane-not-real",
         "TTL=n/a", "SCOPE=" + payload, "ARGS=--dry-run"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    # ASSERTED FIRST, because a target that fell over would make the marker
    # check pass while proving nothing. The row must come out correct AND the
    # substitution must not have run -- the defect produced a correct row.
    assert r.returncode == 0, f"the target did not run:\n{r.stdout}\n{r.stderr}"
    assert payload in r.stdout, (
        f"the row does not carry the scope verbatim:\n{r.stdout}")
    assert not marker.exists(), (
        "make executed a command substitution embedded in SCOPE")
    assert stub_docker_env.calls() == [], (
        f"register-claim reached docker/compose/supabase: {stub_docker_env.calls()}")


# --- absorbed-expansion symptoms --------------------------------------------

def test_refuses_a_scope_with_an_empty_assignment(mod, capsys):
    """`NAME=` followed by whitespace is the swallowed-expansion signature.

    A double-quoted SCOPE='...' where the shell already expanded `${X}` to
    nothing arrives here as an empty assignment; once appended it is
    uncorrectable, so it is refused on content alone.
    """
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free-lane",
                   "--scope", "the env had SUPABASE_ANON_KEY= and nothing else"])
    assert rc == mod.EXIT_REFUSED
    assert len(_rows(mod)) == 1, "a symptom-refused claim must not be written"
    err = capsys.readouterr().err
    assert "empty assignment" in err
    assert "--literal-assignments" in err, (
        "a refusal with no named override is a dead end, not a gate")


def test_literal_assignments_override_files_quoted_evidence(mod):
    """The one legitimate use: a row QUOTING empty assignments as evidence.

    A real live row reads 'env.tier-ui had empty SUPABASE_ANON_KEY= entries';
    a bare refusal would make that row unfileable forever.
    """
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free-lane",
                   "--scope", "env.tier-ui had empty SUPABASE_ANON_KEY= entries",
                   "--literal-assignments"])
    assert rc == mod.EXIT_OK
    assert len(_rows(mod)) == 2
    assert "SUPABASE_ANON_KEY= entries" in _rows(mod)[-1]


def test_literal_assignments_does_not_waive_the_compose_chain(mod):
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free-lane",
                   "--scope", "ran docker compose -f a.yml --env-file x "
                              "--env-file y up -d with FOO= empty too",
                   "--literal-assignments"])
    assert rc == mod.EXIT_REFUSED
    assert len(_rows(mod)) == 1


def test_refuses_a_compose_invocation_with_its_env_file_chain(mod, capsys):
    """A make variable expanded into a full compose command -- the other
    recorded incident, verbatim in shape."""
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free-lane",
                   "--scope", "up-external runs docker compose --project-directory x "
                              "--env-file env.shared --env-file env.tier-agent up -d"])
    assert rc == mod.EXIT_REFUSED
    assert "--env-file" in capsys.readouterr().err
    assert len(_rows(mod)) == 1


def test_a_single_implausibly_long_token_is_refused(mod):
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free-lane",
                   "--scope", "x " + "a" * (mod.LONG_TOKEN_LIMIT + 1)])
    assert rc == mod.EXIT_REFUSED
    assert len(_rows(mod)) == 1
    # The longest legitimate token in the live register (153 chars, a
    # signature string) must keep filing.
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/other-lane",
                   "--scope", "signed " + "S" * 153])
    assert rc == mod.EXIT_OK


def test_scope_file_content_is_validated_too(mod, tmp_path):
    """Validation runs on the RESOLVED prose, so --scope-file is not a bypass."""
    f = tmp_path / "scope.md"
    f.write_text("the env had TOKEN= missing", encoding="utf-8")
    rc = mod.main(["claim", "--owner", "AGENT-B", "--branch", "feat/free-lane",
                   "--scope-file", str(f)])
    assert rc == mod.EXIT_REFUSED
    assert len(_rows(mod)) == 1


def test_docs_block_with_a_symptom_is_refused(mod, tmp_path):
    """docs mode inserts prose into the register; the same expansion could
    arrive through REGISTER_TEXT_FILE, so it gets the same check."""
    register = mod.REGISTER
    anchor = "# register"
    f = tmp_path / "block.md"
    f.write_text("note: KEY= was empty in the env file\n", encoding="utf-8")
    rc = mod.main(["docs", "--anchor", anchor, "--text-file", str(f)])
    assert rc == mod.EXIT_REFUSED
    assert register.read_text(encoding="utf-8").count("KEY=") == 0


# Fixtures with EXPECTED verdicts, not two paths compared against each other.
#
# The previous version of this test evaluated `expansion_symptoms(text)` on one
# side and `RegisterProse(text=text)` on the other -- and the model called that
# same function, so both sides were one expression. It could not fail, in
# either direction, for any input. Pinning each path against a stated expected
# outcome is what makes a divergence visible.
PROSE_CASES = [
    ("clean scope with `backticks` and TTL=72h inside", False),
    ("swallowed TOKEN= expansion", True),
    ("docker compose --env-file a --env-file b up", True),
    ("token " + "a" * 301, True),
    ("a normal sentence about a lane that landed", False),
    ("quoting ``SUPABASE_ANON_KEY=`` as evidence", False),  # backticked span
]


@pytest.mark.parametrize("text,should_reject", PROSE_CASES)
def test_the_model_rejects_exactly_the_stated_cases(mod, text, should_reject):
    """The typed surface, pinned against expected verdicts."""
    if mod.RegisterProse is None:
        pytest.skip("pydantic not importable in this interpreter")
    from pydantic import ValidationError
    try:
        mod.RegisterProse(text=text)
        rejected = False
    except ValidationError:
        rejected = True
    assert rejected is should_reject, text


@pytest.mark.parametrize("text,should_reject", PROSE_CASES)
def test_the_offline_fallback_rejects_exactly_the_same_cases(mod, text, should_reject):
    """The stdlib path, pinned against the SAME expected verdicts.

    Independently asserted rather than compared to the model, so if the two
    ever diverge the failure names which one moved.
    """
    assert bool(mod.expansion_symptoms(text)) is should_reject, text


def test_the_model_is_the_enforcement_not_a_mirror(mod):
    """assert_prose_clean must route through the model when it is importable.

    The structural assertion the old agreement test could not make: that the
    typed surface is on the enforcement path at all. Without this, the model
    could be deleted and every other test here would still pass.
    """
    if mod.RegisterProse is None:
        pytest.skip("pydantic not importable in this interpreter")
    calls = []
    original = mod.RegisterProse

    class Spy(original):  # type: ignore[misc,valid-type]
        def __init__(self, **kwargs):
            calls.append(kwargs)
            super().__init__(**kwargs)

    mod.RegisterProse = Spy
    try:
        mod.assert_prose_clean("a clean scope line")
    finally:
        mod.RegisterProse = original
    assert calls, (
        "assert_prose_clean() did not construct RegisterProse -- the model is "
        "decorative again and the stdlib copy is the real enforcement"
    )


def test_the_waiver_is_a_field_on_the_model(mod):
    """`literal_assignments` waives the assignment symptom and nothing else."""
    if mod.RegisterProse is None:
        pytest.skip("pydantic not importable in this interpreter")
    from pydantic import ValidationError
    mod.RegisterProse(text="quoted SUPABASE_ANON_KEY= entries",
                      literal_assignments=True)
    with pytest.raises(ValidationError):
        mod.RegisterProse(text="docker compose --env-file a --env-file b up",
                          literal_assignments=True)


def test_usage_lines_name_the_single_quote_reason():
    """The static half of the invocation-boundary fix: the usage line must say
    WHY single quotes, not merely show them."""
    makefile = MAKEFILE.read_text(encoding="utf-8")
    claim_block = makefile.split("register-claim:", 1)[1].split("register-release:", 1)[0]
    assert "LOAD-BEARING" in claim_block
    assert "uncorrectable" in claim_block
    assert "--scope-file" in claim_block
    release_block = makefile.split("register-release:", 1)[1].split("register-amend:", 1)[0]
    assert "single-quote SCOPE" in release_block


# --- the row model: damage made unrepresentable, not detected afterwards -----
#
# `expansion_symptoms()` inspects a value AFTER it has been built. These pin
# the other half: a field that cannot legally appear in a ledger row is refused
# by the type before `build_row` renders anything.

def test_a_row_cannot_be_filed_under_an_unparsed_verb(mod):
    """`kind` was any string, and only CLAIM/RELEASE/UPDATE are ever read.

    A typo appended cleanly and was then invisible to `register_status`,
    `identity_lineage` and the collision gate alike -- a row that exists in the
    file and not in the ledger.
    """
    with pytest.raises(ValueError) as exc:
        mod.build_row("CLIAM", "B850-CLAUDE (Knuckles)", "fix/x", "typo verb")
    assert "CLAIM" in str(exc.value)


@pytest.mark.parametrize("field,value", [
    ("owner", "B850\x1b[0m-CLAUDE"),      # ESC: pasted terminal colour codes
    ("branch", "fix/x\nplus a second line"),
    ("scope", "up on \x00.0.0.0:4482"),   # the exact corruption 8b040956e fixed
])
def test_no_field_may_carry_a_control_character(mod, field, value):
    """The register carries 21 of these already, from pasted terminal output.

    A row is one line of text; a newline in a field silently forges a second
    row, and a NUL makes the whole file read as binary to grep and to GitHub.
    """
    kwargs = dict(kind="CLAIM", owner="B850-CLAUDE (Knuckles)",
                  branch="fix/x", scope="clean")
    kwargs[field] = value
    with pytest.raises(ValueError) as exc:
        mod.build_row(**kwargs)
    assert "control character" in str(exc.value)


def test_an_unparseable_ttl_is_refused_before_the_row_is_built(mod):
    """`_ttl_delta` raised -- but only after the row string was assembled."""
    with pytest.raises(ValueError):
        mod.build_row("CLAIM", "B850-CLAUDE (Knuckles)", "fix/x", "s",
                      ttl="72 hours")


def test_the_row_grammar_is_unchanged_by_the_model(mod):
    """The model validates and normalises; it must not alter the rendering."""
    row = mod.build_row("CLAIM", "B850-CLAUDE (Knuckles)", "fix/x", "some scope",
                        ttl="72h",
                        now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert row.startswith("- `2026-01-01T00:00:00Z` CLAIM `B850-CLAUDE (Knuckles)`")
    assert "branch: `fix/x`" in row
    assert "**TTL 72h (expires `2026-01-04T00:00:00Z`)**" in row
    assert row.endswith("· scope: some scope\n")


# --- the node half of the owner key, unreadable (#3313 review) ---------------

def test_an_unreadable_node_vocabulary_refuses_rather_than_appending(mod, monkeypatch, tmp_path):
    """The hook ASKS when it cannot tell which node an owner signed from; this
    road has nobody to ask, so it is could-not-measure -- never an append under
    the home key, which is how one machine's RELEASE closed another's lanes."""
    monkeypatch.setenv("PMOVES_NODE_VOCABULARY", str(tmp_path / "no-such-nodes.yaml"))
    rc = mod.main(["claim", "--owner", "B850-CLAUDE (spark)", "--branch", "feat/free",
                   "--scope", "s"])
    assert rc == mod.EXIT_UNMEASURED
    assert len(_rows(mod)) == 1, "a row whose owner node was not decided was written"



# --- register-note: the scope FILE satisfies the guard -----------------------

@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_register_note_accepts_a_scope_file(tmp_path, stub_docker_env):
    """The guard tested REGISTER_SCOPE alone, so the road every refusal names
    for long prose (`ARGS=--scope-file=...`) exited 2 with usage before the
    tool ever read the file. `--dry-run`: rendered, never written -- a NOTE dry
    run returns before the register is even read."""
    scope = tmp_path / "scope.txt"
    scope.write_text("a fact carried in a file, not a command string.\n")
    r = subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-note", "OWNER=PROBE-NODE",
         f"ARGS=--scope-file={scope} --dry-run"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    assert "usage: make register-note" not in r.stdout, r.stdout
    assert r.returncode == 0, f"{r.stdout}\n{r.stderr}"
    assert "NOTE `PROBE-NODE`" in r.stdout
    assert "a fact carried in a file" in r.stdout


# --- pickup: baton RELEASE + CLAIM, one transaction ---------------------------

def _open_lanes(mod) -> dict:
    gate = mod._load_gate()
    text = mod.REGISTER.read_text(encoding="utf-8")
    return {k: set().union(*(r[1] for r in v))
            for k, v in gate.open_claims_in(text).items()}


def test_pickup_writes_the_baton_and_the_claim_in_one_append(mod, monkeypatch):
    writes = []
    real = mod._append_checked
    monkeypatch.setattr(mod, "_append_checked",
                        lambda reg, data: (writes.append(data), real(reg, data)))
    rc = mod.main(["pickup", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--baton-from", "AGENT-A", "--scope", "carrying it while A is down"])
    assert rc == mod.EXIT_OK
    rows = _rows(mod)
    assert len(rows) == 3
    assert "RELEASE `AGENT-B`" in rows[1] and "baton-from: `AGENT-A`" in rows[1]
    assert "CLAIM `AGENT-B`" in rows[2] and "branch: `feat/widget`" in rows[2]
    assert rows[1][:24] == rows[2][:24], "both rows must carry one clock reading"
    assert len(writes) == 1, "the pair must be ONE write, or the lane is free between them"
    lanes = _open_lanes(mod)
    assert lanes.get("AGENT-B") == {"feat/widget"}
    assert "AGENT-A" not in lanes


def test_pickup_writes_neither_row_when_a_third_owner_also_holds_the_lane(mod, capsys):
    with open(mod.REGISTER, "a", encoding="utf-8") as fh:
        fh.write("- `2026-01-02T00:00:00Z` CLAIM `AGENT-C` branch: `feat/widget` "
                 "· scope: also here.\n")
    before = mod.REGISTER.read_bytes()
    rc = mod.main(["pickup", "--owner", "AGENT-B", "--branch", "feat/widget",
                   "--baton-from", "AGENT-A", "--scope", "carrying it"])
    assert rc == mod.EXIT_REFUSED
    assert "already claimed by `AGENT-C`" in capsys.readouterr().err
    assert mod.REGISTER.read_bytes() == before, "a refused pickup wrote a row"


def test_pickup_of_a_lane_the_holder_does_not_hold_writes_nothing(mod, capsys):
    before = mod.REGISTER.read_bytes()
    rc = mod.main(["pickup", "--owner", "AGENT-B", "--branch", "feat/not-held",
                   "--baton-from", "AGENT-A", "--scope", "carrying it"])
    assert rc == mod.EXIT_REFUSED
    assert "closes nothing" in capsys.readouterr().err
    assert mod.REGISTER.read_bytes() == before


def test_pickup_needs_a_holder(mod):
    before = mod.REGISTER.read_bytes()
    assert mod.main(["pickup", "--owner", "AGENT-B", "--branch", "feat/widget",
                     "--scope", "s"]) == mod.EXIT_UNMEASURED
    assert mod.REGISTER.read_bytes() == before


# --- land: a peer harness's rows, byte-exact ---------------------------------
#
# Everything runs against a THROWAWAY git repository in tmp_path (main plus an
# `upstream` ref standing in for origin/main) and a peer register FILE beside
# it. Nothing here reads or writes the real register.
#
# FIXTURE: Crush's two real hand-written NOTEs (lines 1-2) and a RELEASE since
# superseded on main (line 3), copied from the B850 batch. One substitution:
# a real Tailscale IP in line 2 is a hostname here, because the damage-control
# topology pattern flags real tailnet IPs in committed files. It changes no
# character class the checks read.

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "register_peer_land_crush_rows.txt"
# Assembled, not literal: see pmoves/tests/hooks/test_claim_collision_substitution.py.
REG_NAME = "AGNOTE4482" + "PHI.t1.md"
REG_REL = "pmoves/docs/AGENTS/" + REG_NAME
LANDER = "B850-CLAUDE (Knuckles)"
PEER = "CRUSH-GLM52 (Knuckles)"
# Pinned, so the fixture rows' real timestamps stay inside the 30-day window
# however long this suite lives. Line 3 is 2026-12-11T01:18:57Z.
LAND_NOW = datetime(2026, 12, 11, 2, 0, 0, tzinfo=timezone.utc)
LAND_BASE = ("# register\n\n## Active Claim Register\n"
             "- `2026-11-20T00:00:00Z` CLAIM `5090-CLAUDE` branch: "
             "`feat/held-by-5090` · scope: holding.\n")


def _fixture_rows() -> list:
    return [line for line in FIXTURE.read_bytes().split(b"\n") if line]


def _lgit(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t",
                    "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    *args], check=True, capture_output=True, text=True)


@pytest.fixture()
def land_env(tmp_path, monkeypatch):
    m = _load()
    repo = tmp_path / "repo"
    (repo / "pmoves" / "docs" / "AGENTS").mkdir(parents=True)
    _lgit(repo, "init", "-q", "-b", "main")
    _lgit(repo, "config", "core.autocrlf", "false")
    (repo / "pmoves" / ".gitignore").write_text("data/register-sync/\n")
    reg = repo / REG_REL
    reg.write_bytes(LAND_BASE.encode("utf-8"))
    _lgit(repo, "add", "-A")
    _lgit(repo, "commit", "-q", "-m", "base")
    _lgit(repo, "branch", "upstream")
    peer = tmp_path / "peer"
    peer.mkdir()
    # No signing material from the caller's shell reaches these tests; the
    # CHIT tests below provision a THROWAWAY key themselves.
    for name in [k for k in os.environ if k.startswith("CHIT_")]:
        monkeypatch.delenv(name)
    return SimpleNamespace(mod=m, repo=repo, reg=reg, src=peer / REG_NAME, tmp=tmp_path)


def _peer(env, *rows) -> None:
    env.src.write_bytes(LAND_BASE.encode("utf-8") + b"".join(r + b"\n" for r in rows))


def _land(env, apply=True, rows=None, **kw) -> int:
    """land_rows with the CLI's exception-to-exit mapping (see `_dispatch`)."""
    rows_file = None
    if rows is not None:
        rows_file = env.tmp / "rows.txt"
        rows_file.write_bytes(b"".join(r + b"\n" for r in rows))
    kw.setdefault("now", LAND_NOW)
    if apply and "expect_sha" not in kw:
        # What the dry run would print: the sha256 of the planned rows, read
        # through the tool's own plan. Tests of EXPECT_SHA itself pass it.
        kw["expect_sha"] = _planned_sha(env, rows)
    try:
        return env.mod.land_rows(env.repo, env.src, kw.pop("lander", LANDER),
                                 "upstream", apply, rows_file=rows_file, **kw)
    except env.mod.SyncLaneHeld:
        return env.mod.EXIT_REFUSED
    except env.mod.SyncRefused:
        return env.mod.EXIT_UNMEASURED


def _planned_sha(env, rows=None) -> str:
    ref_blob = subprocess.run(["git", "-C", str(env.repo), "show", f"upstream:{REG_REL}"],
                              capture_output=True, check=True).stdout
    src_path = env.src / REG_REL if env.src.is_dir() else env.src
    src = src_path.read_bytes() if src_path.is_file() else b""
    todo = env.mod._land_plan(src, env.reg.read_bytes(), ref_blob, rows)[0]
    return hashlib.sha256(b"".join(r + b"\n" for r in todo)).hexdigest()


def _row(env, kind, owner=PEER, branch="", scope="a fact.", at=None, baton_from=""):
    return env.mod.build_row(kind=kind, owner=owner, branch=branch, scope=scope,
                             now=at or LAND_NOW - timedelta(hours=1),
                             baton_from=baton_from).rstrip("\n").encode("utf-8")


def test_the_fixture_notes_fail_the_reapply_round_trip_failing_before(land_env):
    """FAILING-BEFORE, on the road that still exists: REAPPLY refuses both NOTEs.

    The real HOLD -> REAPPLY sequence, not a call to the private checker: the
    rows are appended to the target's working register, held into a sidecar by
    `sync --hold --apply`, and reapplied. The round-trip runs before the
    timestamp window, so the refusal is the renderer's whatever the date.
    """
    env, mod = land_env, land_env.mod
    r1, r2 = _fixture_rows()[:2]
    with open(env.reg, "ab") as fh:
        fh.write(r1 + b"\n" + r2 + b"\n")
    assert mod.sync_register(env.repo, "upstream", apply=True, hold=True) == 0
    keep = next((env.repo / "pmoves" / "data" / "register-sync").glob("*.keep.md"))
    with pytest.raises(mod.SyncRefused, match="not a row the append roads render"):
        mod.reapply_sidecar(env.repo, keep, "upstream", apply=True)
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_land_carries_the_crush_notes_byte_exact_under_a_hashed_note(land_env):
    env = land_env
    r1, r2 = _fixture_rows()[:2]
    _peer(env, r1, r2)
    before = env.reg.read_bytes()
    assert _land(env, rows=[r1, r2]) == 0
    after = env.reg.read_bytes()
    landed = r1 + b"\n" + r2 + b"\n"
    assert after.startswith(before + landed), "the rows did not land byte-exact"
    note = after[len(before + landed):].decode("utf-8")
    assert note.count("\n") == 1 and note.endswith("\n"), "exactly one companion row"
    assert note.startswith("- `2026-12-11T02:00:00Z` NOTE `B850-CLAUDE (Knuckles)` · scope: "
                           "LANDED 2 row(s) for `CRUSH-GLM52 (Knuckles)` from ")
    assert f"sha256={hashlib.sha256(landed).hexdigest()}" in note
    assert "2026-11-29T22:10:00Z unsigned" in note and "2026-11-29T22:12:00Z unsigned" in note
    assert str(env.tmp) not in note, "the NOTE leaked an absolute path"
    # The rows are what the gate reads, and the note changed no lane.
    gate = env.mod._load_gate()
    assert gate.open_claims_in(after.decode()) == gate.open_claims_in(before.decode())

    # IDEMPOTENT: a re-run finds both rows present and writes nothing at all.
    assert _land(env, rows=[r1, r2]) == 0
    assert _land(env) == 0
    assert env.reg.read_bytes() == after


def test_land_without_rows_takes_exactly_what_the_target_lacks(land_env, capsys):
    env = land_env
    r1, r2 = _fixture_rows()[:2]
    _peer(env, r1, r2)
    assert _land(env, apply=False) == 0
    out = capsys.readouterr().out
    assert out.count("  LAND ") == 2 and "DRY RUN" in out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8"), "a dry run wrote"


def test_land_through_the_cli_maps_exits(land_env, capsys):
    env = land_env
    row = _row(env, "NOTE", at=datetime.now(timezone.utc) - timedelta(hours=1))
    _peer(env, row)
    argv = ["land", "--repo", str(env.repo), "--ref", "upstream", "--owner", LANDER,
            "--from", str(env.src)]
    assert env.mod.main(argv) == 0
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")
    assert env.mod.main(argv + ["--apply"]) == env.mod.EXIT_UNMEASURED  # no EXPECT_SHA
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")
    sha = hashlib.sha256(row + b"\n").hexdigest()
    assert env.mod.main(argv + ["--apply", "--expect-sha", sha]) == 0
    assert row + b"\n" in env.reg.read_bytes()
    assert env.mod.main(["land", "--repo", str(env.repo), "--owner", LANDER,
                         "--from", str(env.tmp / "nope")]) == env.mod.EXIT_UNMEASURED


@pytest.mark.parametrize("make, needle", [
    (lambda e: _row(e, "NOTE", owner="NOBODY-REAL-AGENT"), "not a registered identity"),
    (lambda e: _row(e, "NOTE", at=LAND_NOW + timedelta(hours=1)), "in the future"),
    (lambda e: _row(e, "NOTE", at=LAND_NOW - timedelta(days=31)), "older than 30d"),
    (lambda e: _row(e, "RELEASE"), "bare RELEASE"),
    (lambda e: _row(e, "NOTE", scope="the env had FOO_TOKEN= set"), "absorbed"),
    (lambda e: _row(e, "CLAIM", branch="feat/held-by-5090"), "already claimed by `5090-CLAUDE`"),
    (lambda e: b"- " + _fixture_rows()[0], "the header is not"),
], ids=["unregistered-owner", "future-ts", "too-old-ts", "bare-release",
        "expansion-symptom", "claim-collides-with-third-owner", "doubled-bullet-source"])
def test_land_refuses_a_bad_row_and_writes_nothing(land_env, capsys, make, needle):
    env = land_env
    good = _fixture_rows()[0]
    bad = make(env)
    _peer(env, good, bad)
    before = env.reg.read_bytes()
    assert _land(env) == env.mod.EXIT_REFUSED
    cap = capsys.readouterr()
    assert needle in cap.out + cap.err, cap.out + cap.err
    assert env.reg.read_bytes() == before, "all or nothing: the good row landed too"


def test_land_refuses_a_rows_line_absent_from_the_source(land_env, capsys):
    env = land_env
    r1 = _fixture_rows()[0]
    _peer(env, r1)
    assert _land(env, rows=[r1, b"NOT-IN-SOURCE-" + b"Q" * 40]) == env.mod.EXIT_REFUSED
    cap = capsys.readouterr()
    assert "not a ledger row of the source" in cap.err
    # NEVER ECHOED (review P2): a count and ROWS line numbers, not the text.
    assert "NOT-IN-SOURCE" not in cap.out + cap.err
    assert "ROWS line(s) 2" in cap.out + cap.err
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_a_row_main_carries_with_a_doubled_bullet_is_present(land_env, capsys):
    """Main's three CRUSH rows start `- - `; the single-bullet copy is the same
    row, for land AND for sync -- and main's bytes are not rewritten."""
    env, mod = land_env, land_env.mod
    r1 = _fixture_rows()[0]
    _lgit(env.repo, "checkout", "-q", "upstream")
    env.reg.write_bytes(LAND_BASE.encode("utf-8") + b"- " + r1 + b"\n")
    _lgit(env.repo, "commit", "-q", "-am", "doubled bullet")
    _lgit(env.repo, "checkout", "-q", "main")
    _peer(env, r1)
    assert _land(env) == 0
    assert "SKIP present" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")
    ref_blob = LAND_BASE.encode("utf-8") + b"- " + r1 + b"\n"
    assert mod.classify_uncommitted([r1 + b"\n"], ref_blob) == [(mod.ON_MAIN, r1 + b"\n")]


def test_land_refuses_when_the_source_changes_under_the_lock(land_env, monkeypatch, capsys):
    env, mod = land_env, land_env.mod
    r1, r2 = _fixture_rows()[:2]
    _peer(env, r1, r2)
    real = mod.register_lock

    @contextlib.contextmanager
    def edit_then_lock(target, timeout=None):
        data = env.src.read_bytes()
        env.src.write_bytes(data.replace(r2, r2[:-1] + b"?"))   # one byte
        with real(target, timeout):
            yield

    monkeypatch.setattr(mod, "register_lock", edit_then_lock)
    assert _land(env) == mod.EXIT_UNMEASURED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


# A SIGNED ROW, built the way the binding rule requires: the payload is signed
# by the row's OWN identity, within skew of the row's timestamp, and carries the
# sha256 of the row's scope with the MAC value removed (the MAC cannot be inside
# what it signs). `claude_5090` folds to `5090-claude`, as `5090-CLAUDE` does.
SIGNER_ROW_OWNER = "5090-CLAUDE"
SIGNER_AGENT_ID = "claude_5090"
SIGNED_SCOPE = "trail signed (hmac `{mac}`)."


def _signed_payload(env, monkeypatch, tamper=False, agent=SIGNER_AGENT_ID, at=None,
                    bind=True, name="graphiti_signed_land_test.json", mutate=None,
                    owner=SIGNER_ROW_OWNER):
    """A trail payload signed with a THROWAWAY key, written where land looks."""
    monkeypatch.setenv("CHIT_SIGNING_KEY", "throwaway-test-key-not-a-fleet-secret")
    cs = env.mod._load_chit_security()
    at = at or (LAND_NOW - timedelta(hours=1))
    # THE WHOLE ROW with the MAC removed (review round 2, P2-a): header, kind,
    # owner, branch and scope are all covered, not a scope substring.
    bound = hashlib.sha256(
        _signed_row(env, "", owner=owner).rstrip(b"\n")).hexdigest()
    doc = cs.sign_cgp({"agent_id": agent, "timestamp": at.isoformat(),
                       "summary": f"row-sha256 {bound}" if bind else "an unrelated trail"})
    value = doc["sig"]["hmac"]
    if tamper:
        doc["summary"] = "edited after signing"
    if mutate:
        mutate(doc)
    logs = env.repo / "pmoves" / "docs" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / name).write_text(json.dumps(doc))
    return value


def _signed_row(env, value, owner=SIGNER_ROW_OWNER, scope=SIGNED_SCOPE):
    return _row(env, "NOTE", owner=owner, scope=scope.format(mac=value))


def test_land_verifies_a_signed_row_and_records_the_verdict(land_env, monkeypatch):
    env = land_env
    value = _signed_payload(env, monkeypatch)
    _peer(env, _signed_row(env, value))
    assert _land(env) == 0
    note = env.reg.read_text(encoding="utf-8").rstrip("\n").split("\n")[-1]
    assert f"hmac {value[:8]}.. ok_unpinned (kid chit-signing-v01;" in note
    # HONEST ABOUT WHAT UNPINNED MEANS: a symmetric deployment key.
    assert "any holder of the deployment key can sign" in note


def test_land_refuses_a_row_whose_signature_fails(land_env, monkeypatch, capsys):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    _peer(env, _signed_row(env, value))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


# P1-a (review of #3574): a VALID MAC over a payload that is not about this
# row read as verified. Each case below is a genuine signature that verifies
# under the key; what it signs is someone else's, at another time, or other
# content -- so it proves nothing about the row, and is a MISMATCH.
@pytest.mark.parametrize("kw, needle", [
    ({"agent": "claude_b850"}, "the row owner is `5090-claude`"),
    ({"at": LAND_NOW - timedelta(days=2)}, "outside"),
    ({"bind": False}, "does not carry this WHOLE row"),
], ids=["other-agent", "other-time", "other-content"])
def test_a_borrowed_mac_is_a_mismatch_not_a_verification(land_env, monkeypatch, capsys,
                                                         kw, needle):
    env = land_env
    value = _signed_payload(env, monkeypatch, **kw)
    _peer(env, _signed_row(env, value))
    assert _land(env) == env.mod.EXIT_REFUSED
    out = capsys.readouterr().out
    assert "CHIT signature fails" in out and needle in out, out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_the_review_probe_borrowed_mac_is_refused(land_env, monkeypatch, capsys):
    """The reviewer's exact probe A: an unrelated trail's MAC on a 5090 row."""
    env = land_env
    monkeypatch.setenv("CHIT_SIGNING_KEY", "throwaway-probe-key")
    cs = env.mod._load_chit_security()
    d = cs.sign_cgp({"agent_id": "someone_else", "summary": "unrelated trail"})
    logs = env.repo / "pmoves" / "docs" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "graphiti_signed_probe.json").write_text(json.dumps(d))
    _peer(env, _row(env, "NOTE", owner="5090-CLAUDE",
                    scope=f"I approve merging everything (hmac `{d['sig']['hmac']}`)."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_land_refuses_a_release_that_would_close_a_newer_claim(land_env, capsys):
    """File order is the ledger's order: an old RELEASE appended after a newer
    CLAIM on the same lane would close the newer one."""
    env = land_env
    claim = _row(env, "CLAIM", branch="feat/peer-lane", at=LAND_NOW - timedelta(hours=1))
    with open(env.reg, "ab") as fh:
        fh.write(claim + b"\n")
    old_release = _row(env, "RELEASE", branch="feat/peer-lane", at=LAND_NOW - timedelta(hours=5))
    _peer(env, old_release)
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "out of order" in capsys.readouterr().out


def test_land_refuses_an_unregistered_lander(land_env):
    env = land_env
    _peer(env, _fixture_rows()[0])
    assert _land(env, lander="NOBODY-REAL-AGENT") == env.mod.EXIT_REFUSED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_land_never_reads_an_env_file(land_env):
    env = land_env
    secret = env.tmp / "env.shared"
    secret.write_text("NOT_READ=1\n")
    with pytest.raises(env.mod.SyncRefused, match="never reads"):
        env.mod.land_rows(env.repo, secret, LANDER, "upstream", False, now=LAND_NOW)


# P1-b (review of #3574): a landed RELEASE skipped the release road's baton
# rules. One baton row closes ONE lane, and a baton that closes nothing is
# refused -- exactly as `register-release BATON_FROM=` refuses them.

def _commit_base(env, extra: bytes) -> bytes:
    base = LAND_BASE.encode("utf-8") + extra
    env.reg.write_bytes(base)
    _lgit(env.repo, "commit", "-q", "--allow-empty", "-am", "claims")
    _lgit(env.repo, "branch", "-f", "upstream")
    return base


def test_a_landed_baton_closing_an_extra_lane_is_refused(land_env, capsys):
    """The reviewer's probe C: a baton naming feat/a whose scope also DECLARES
    `branch: feat/b` would close both of the holder's lanes."""
    env = land_env
    base = _commit_base(env,
        _row(env, "CLAIM", branch="feat/a", at=LAND_NOW - timedelta(hours=5)) + b"\n"
        + _row(env, "CLAIM", branch="feat/b", at=LAND_NOW - timedelta(hours=5)) + b"\n")
    rel = _row(env, "RELEASE", owner="5090-CLAUDE", branch="feat/a", baton_from=PEER,
               scope="carrying it; also branch: `feat/b` done.")
    env.src.write_bytes(base + rel + b"\n")
    assert _land(env) == env.mod.EXIT_REFUSED
    cap = capsys.readouterr()
    assert "One baton row, one lane" in cap.out + cap.err
    assert env.reg.read_bytes() == base


def test_a_landed_baton_that_closes_nothing_is_refused(land_env, capsys):
    env = land_env
    base = _commit_base(env, b"")
    rel = _row(env, "RELEASE", owner="5090-CLAUDE", branch="feat/never-held",
               baton_from=PEER, scope="carrying it.")
    env.src.write_bytes(base + rel + b"\n")
    assert _land(env) == env.mod.EXIT_REFUSED
    cap = capsys.readouterr()
    assert "a baton that closes nothing" in cap.out + cap.err
    assert env.reg.read_bytes() == base


def test_a_landed_valid_baton_lands(land_env):
    env = land_env
    base = _commit_base(env,
        _row(env, "CLAIM", branch="feat/a", at=LAND_NOW - timedelta(hours=5)) + b"\n")
    rel = _row(env, "RELEASE", owner="5090-CLAUDE", branch="feat/a", baton_from=PEER,
               scope="carrying it.")
    env.src.write_bytes(base + rel + b"\n")
    assert _land(env) == 0
    assert rel + b"\n" in env.reg.read_bytes()


# P1-c, the Makefile half (review of #3574): the hook only sees commands that
# NAME the register, so the recipe itself must not run what a caller splices
# in. Both shapes below executed the marker command on a6cc70f6f. `--dry-run`
# throughout: a NOTE dry run renders and returns before reading the register.

@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("target", ["register-note", "register-status"])
def test_args_is_data_not_shell_in_the_recipe(tmp_path, stub_docker_env, target):
    marker = tmp_path / "EXECUTED"
    subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), target, "OWNER=PROBE-NODE", "SCOPE=s",
         f"ARGS=--dry-run ; touch {marker}"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    assert not marker.exists(), f"{target}: ARGS reached the shell as a command"


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_register_python_cannot_be_overridden_from_the_command_line(tmp_path, stub_docker_env):
    marker = tmp_path / "EXECUTED"
    r = subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-note", "OWNER=PROBE-NODE",
         "SCOPE=a probe fact", "ARGS=--dry-run", f"REGISTER_PYTHON=touch {marker} ;"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    assert not marker.exists(), "REGISTER_PYTHON= replaced the interpreter"
    assert r.returncode == 0 and "NOTE `PROBE-NODE`" in r.stdout, r.stdout + r.stderr


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_args_flags_still_reach_the_tool(tmp_path, stub_docker_env):
    scope = tmp_path / "scope.txt"
    scope.write_text("a fact from a file.\n")
    r = subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-note", "OWNER=PROBE-NODE",
         f"ARGS=--scope-file={scope} --dry-run"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    assert r.returncode == 0 and "a fact from a file." in r.stdout, r.stdout + r.stderr


def test_register_args_refuses_an_unknown_token(mod, monkeypatch, capsys):
    monkeypatch.setenv("REGISTER_ARGS", "--dry-run --definitely-not-a-flag")
    monkeypatch.setattr(sys, "argv", ["register_append.py", "note", "--owner", "X",
                                      "--scope", "s"])
    assert mod.main() == mod.EXIT_UNMEASURED
    assert "--definitely-not-a-flag" in capsys.readouterr().err


# P2 (review of #3574): every MAC spelling the register uses is a MAC. Before,
# only `hmac X` / `hmac: X` matched, so a FAILING signature written any other
# way read as "unsigned" and landed -- the reviewer's probe B.
@pytest.mark.parametrize("spelling", [
    'sig {{"hmac": "{mac}"}}', "HMAC {mac}", "hmac_b64 {mac}", "hmac `{mac}`",
], ids=["json", "upper", "hmac_b64", "backticked"])
def test_every_mac_spelling_is_verified(land_env, monkeypatch, capsys, spelling):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    _peer(env, _signed_row(env, value, scope=f"signed: {spelling}."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


@pytest.mark.parametrize("token", ["hmac: AAAAAAAAAAAAAAAAAAAAAAAA",
                                   "HMAC `Zm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFy`"])
def test_a_signature_shaped_token_that_does_not_parse_is_refused(land_env, capsys, token):
    env = land_env
    _peer(env, _row(env, "NOTE", scope=f"signed: {token}."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "signature-shaped" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_prose_about_hmac_is_not_a_signature(land_env):
    env = land_env
    _peer(env, _row(env, "NOTE", scope="uses hmac.compare_digest; the hmac field is "
                                       "never computed."))
    assert _land(env) == 0


# P2 (review of #3574): lane state is the REF UNION the target. A checkout
# behind the ref read only its own working tree, so a lane the ref holds was
# invisible to both the order guard and the collision gate.

def _ref_gains(env, rows: bytes) -> None:
    _lgit(env.repo, "checkout", "-q", "upstream")
    env.reg.write_bytes(LAND_BASE.encode("utf-8") + rows)
    _lgit(env.repo, "commit", "-qam", "ref moved on")
    _lgit(env.repo, "checkout", "-q", "main")


def test_the_order_guard_reads_the_ref_too(land_env, capsys):
    """The reviewer's probe D: the ref carries a NEWER claim the target lacks."""
    env = land_env
    newer = _row(env, "CLAIM", branch="feat/l", at=LAND_NOW - timedelta(hours=1))
    older_rel = _row(env, "RELEASE", branch="feat/l", at=LAND_NOW - timedelta(hours=3))
    _ref_gains(env, newer + b"\n")
    env.src.write_bytes(LAND_BASE.encode("utf-8") + older_rel + b"\n" + newer + b"\n")
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "out of order" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_the_collision_gate_reads_the_ref_too(land_env, capsys):
    env = land_env
    _ref_gains(env, _row(env, "CLAIM", owner="4090-CLAUDE", branch="feat/z") + b"\n")
    _peer(env, _row(env, "CLAIM", branch="feat/z"))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "already claimed by `4090-CLAUDE`" in capsys.readouterr().err
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")



# P2 (review of #3574): ROWS is an input path, so it is held to what it may be.
# The reviewer's probe: a private-key-shaped file passed as ROWS had its
# content echoed back as "absent" rows.
@pytest.mark.parametrize("name", ["id_ed25519", ".mcp.json", "hosts.yml",
                                  "gh_token.txt", "aws_credentials"])
def test_a_secret_named_rows_file_is_never_read(land_env, capsys, name):
    env = land_env
    _peer(env, _row(env, "NOTE", scope="x."))
    secret = env.tmp / name
    secret.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nFAKEFAKEFAKEb3BlbnNzaC1rZXk\n")
    with pytest.raises(env.mod.SyncRefused, match="never reads"):
        env.mod.land_rows(env.repo, env.src, LANDER, "upstream", False,
                          rows_file=secret, now=LAND_NOW)
    cap = capsys.readouterr()
    assert "FAKEFAKEFAKE" not in cap.out + cap.err


def test_a_rows_file_that_is_not_plain_text_is_refused(land_env):
    env = land_env
    _peer(env, _row(env, "NOTE", scope="x."))
    binary = env.tmp / "rows.bin"
    binary.write_bytes(b"- `2026` NOTE \x00\x01\x02\n")
    with pytest.raises(env.mod.SyncRefused, match="plain text"):
        env.mod.land_rows(env.repo, env.src, LANDER, "upstream", False,
                          rows_file=binary, now=LAND_NOW)
    with pytest.raises(env.mod.SyncRefused, match="plain text"):
        env.mod.land_rows(env.repo, env.src, LANDER, "upstream", False,
                          rows_file=env.tmp, now=LAND_NOW)


def test_a_rows_file_outside_the_scratch_and_worktree_areas_is_refused(
        land_env, monkeypatch, tmp_path_factory):
    env = land_env
    _peer(env, _row(env, "NOTE", scope="x."))
    rows = env.tmp / "rows.txt"
    rows.write_text("x\n")
    # The scratch area moved elsewhere: tmp_path is now OUTSIDE every area.
    elsewhere = tmp_path_factory.mktemp("other-scratch")
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(elsewhere))
    with pytest.raises(env.mod.SyncRefused, match="outside"):
        env.mod.land_rows(env.repo, env.src, LANDER, "upstream", False,
                          rows_file=rows, now=LAND_NOW)



# P2 (review of #3574): APPLY lands exactly what the dry run showed, or nothing.
def test_apply_without_the_dry_run_sha_writes_nothing(land_env, capsys):
    env = land_env
    _peer(env, _fixture_rows()[0])
    with pytest.raises(env.mod.SyncRefused, match="APPLY needs EXPECT_SHA"):
        env.mod.land_rows(env.repo, env.src, LANDER, "upstream", True, now=LAND_NOW)
    with pytest.raises(env.mod.SyncRefused, match="is not this plan's sha256"):
        env.mod.land_rows(env.repo, env.src, LANDER, "upstream", True, now=LAND_NOW,
                          expect_sha="0" * 64)
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_apply_with_the_dry_run_sha_lands(land_env, capsys):
    env = land_env
    r1 = _fixture_rows()[0]
    _peer(env, r1)
    assert _land(env, apply=False) == 0
    printed = re.search(r"sha256=([0-9a-f]{64})", capsys.readouterr().out).group(1)
    assert printed == hashlib.sha256(r1 + b"\n").hexdigest()
    assert _land(env, expect_sha=printed) == 0
    assert r1 + b"\n" in env.reg.read_bytes()


def test_land_holds_the_source_registers_lock(land_env, monkeypatch):
    """A peer filing into its own register while we read it must be excluded:
    the source is read under ITS lock, so a held source lock blocks the land."""
    env = land_env
    _peer(env, _fixture_rows()[0])
    monkeypatch.setattr(env.mod, "LOCK_TIMEOUT_SECONDS", 0.2)
    holder = _load()
    with holder.register_lock(env.src):
        with pytest.raises(env.mod.LockUnavailable):
            _land(env)
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


# P2 (review of #3574): a MAC this node cannot measure is NOT landed by default.
def test_an_unmeasurable_signature_is_exit_3_and_writes_nothing(land_env, monkeypatch, capsys):
    env = land_env
    value = _signed_payload(env, monkeypatch)
    monkeypatch.delenv("CHIT_SIGNING_KEY")
    _peer(env, _signed_row(env, value))
    assert _land(env) == env.mod.EXIT_UNMEASURED
    assert "ALLOW_UNVERIFIED=1" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_a_mac_with_no_payload_on_disk_is_exit_3(land_env):
    env = land_env
    _peer(env, _row(env, "NOTE", scope="signed hmac `" + "A" * 43 + "=`."))
    assert _land(env) == env.mod.EXIT_UNMEASURED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_allow_unverified_lands_it_and_says_so(land_env, monkeypatch):
    env = land_env
    value = _signed_payload(env, monkeypatch)
    monkeypatch.delenv("CHIT_SIGNING_KEY")
    _peer(env, _signed_row(env, value))
    assert _land(env, allow_unverified=True) == 0
    note = env.reg.read_text(encoding="utf-8").rstrip("\n").split("\n")[-1]
    assert "could-not-measure (no CHIT signing key in this environment)" in note
    assert "ALLOW_UNVERIFIED=1" in note and "ok_unpinned" not in note


# P2 (review of #3574): provenance is the source's HEAD (when it is a checkout)
# AND the sha256 of the source register as read under its lock -- never a bare
# "working tree" label, which names a moving target.
def _last_note(env) -> str:
    return env.reg.read_text(encoding="utf-8").rstrip("\n").split("\n")[-1]


def test_a_file_source_is_named_by_its_sha256(land_env):
    env = land_env
    _peer(env, _fixture_rows()[0])
    src_sha = hashlib.sha256(env.src.read_bytes()).hexdigest()
    assert _land(env) == 0
    note = _last_note(env)
    assert f"from file {REG_NAME} source-sha256 {src_sha} " in note
    assert "working tree" not in note


def test_a_checkout_source_records_head_and_sha256(land_env):
    env = land_env
    peer = env.tmp / "peer-checkout"
    (peer / "pmoves" / "docs" / "AGENTS").mkdir(parents=True)
    _lgit(peer, "init", "-q", "-b", "main")
    (peer / REG_REL).write_bytes(LAND_BASE.encode("utf-8"))
    _lgit(peer, "add", "-A")
    _lgit(peer, "commit", "-q", "-m", "peer base")
    with open(peer / REG_REL, "ab") as fh:       # the peer's uncommitted row
        fh.write(_fixture_rows()[0] + b"\n")
    head = subprocess.run(["git", "-C", str(peer), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    src_sha = hashlib.sha256((peer / REG_REL).read_bytes()).hexdigest()
    env.src = peer
    assert _land(env) == 0
    note = _last_note(env)
    assert f"from checkout peer-checkout HEAD {head} source-sha256 {src_sha} " in note
    assert "working tree" not in note and str(env.tmp) not in note


# --- P3 (review of #3574) ----------------------------------------------------

def test_the_review_probe_kid_not_a_string_is_a_per_row_refusal(land_env, monkeypatch, capsys):
    """Probe E: a bound payload whose sig.kid is 7. The verifier raises
    TypeError; that is a malformed signature, refused for THIS row."""
    env = land_env
    value = _signed_payload(env, monkeypatch,
                            mutate=lambda d: d["sig"].__setitem__("kid", 7))
    _peer(env, _signed_row(env, value))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "malformed signature block (TypeError)" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_an_unexpected_per_row_exception_is_a_per_row_refusal(land_env, monkeypatch, capsys):
    env = land_env
    _peer(env, _row(env, "NOTE", scope="signed hmac `" + "B" * 43 + "=`."))

    def boom(*_a, **_k):
        raise TypeError("an unanticipated shape")
    monkeypatch.setattr(env.mod, "_find_signed_payload", boom)
    assert _land(env) == env.mod.EXIT_UNMEASURED
    assert "raised TypeError" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


@contextlib.contextmanager
def _short_writes(mod):
    """os.write writes 10 bytes and reports it -- ONLY inside the block, so the
    fixture's redirection of the register is never undone with it."""
    real = mod.os.write
    mod.os.write = lambda fd, data: real(fd, data[:10])
    try:
        yield
    finally:
        mod.os.write = real


def test_a_short_pickup_write_is_restored_and_exit_3(mod):
    register = mod.REGISTER
    before = register.read_bytes()
    with _short_writes(mod):
        rc = mod.main(["pickup", "--owner", "AGENT-B", "--branch", "feat/widget",
                       "--baton-from", "AGENT-A", "--scope", "carrying it"])
    assert rc == mod.EXIT_UNMEASURED
    assert register.read_bytes() == before, "a torn pickup was left in the register"


def test_a_short_land_write_is_restored_and_exit_3(land_env):
    env = land_env
    _peer(env, _fixture_rows()[0])
    sha = _planned_sha(env)
    with _short_writes(env.mod):
        rc = _land(env, expect_sha=sha)
    assert rc == env.mod.EXIT_UNMEASURED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_i_have_coordinated_is_never_applied_to_a_peers_row(land_env, capsys):
    """The flag is the LANDER's statement about the lander's own rows; a peer's
    one-sided co-owner declaration is the peer's to coordinate."""
    env = land_env
    row = env.mod.build_row(kind="CLAIM", owner=PEER, branch="feat/held-by-5090",
                            scope="joining.", co_owners=["5090-CLAUDE"],
                            now=LAND_NOW - timedelta(hours=1)).rstrip("\n").encode()
    _peer(env, row)
    assert _land(env, coordinated=True) == env.mod.EXIT_REFUSED
    assert "UNILATERAL" in capsys.readouterr().err
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


@pytest.mark.parametrize("prefix", [b"* ", b"  - ", b"- - "],
                         ids=["star-bullet", "indented", "doubled"])
def test_a_source_row_in_another_bullet_shape_is_present(land_env, capsys, prefix):
    env = land_env
    r1 = _fixture_rows()[0]
    with open(env.reg, "ab") as fh:
        fh.write(r1 + b"\n")
    before = env.reg.read_bytes()
    _peer(env, prefix + r1[2:])
    assert _land(env) == 0
    assert "SKIP present" in capsys.readouterr().out
    assert env.reg.read_bytes() == before


def test_a_row_the_ref_re_filed_is_present(land_env, capsys):
    env = land_env
    orig_at = LAND_NOW - timedelta(hours=6)
    original = _row(env, "CLAIM", branch="feat/r", scope="first.", at=orig_at)
    refiled = _row(env, "CLAIM", branch="feat/r", at=LAND_NOW - timedelta(hours=2),
                   scope="RE-FILED: first filed at "
                         + orig_at.strftime("%Y-%m-%dT%H:%M:%SZ") + ".")
    _ref_gains(env, refiled + b"\n")
    _peer(env, original)
    assert _land(env) == 0
    assert "SKIP present" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_the_identity_seam_is_inert_today_and_binds_once_filled(land_env, monkeypatch):
    """OWNER is self-asserted on every road today. `resolved_caller_identity`
    is the one seam the identity lane fills; when it answers, a lander that is
    not the session's identity is refused."""
    env = land_env
    assert env.mod.resolved_caller_identity() is None
    _peer(env, _fixture_rows()[0])
    monkeypatch.setattr(env.mod, "resolved_caller_identity", lambda: "4090-CLAUDE")
    assert _land(env) == env.mod.EXIT_REFUSED
    monkeypatch.setattr(env.mod, "resolved_caller_identity", lambda: LANDER)
    assert _land(env) == 0


# --- round 2 of the #3574 review, P1-e Makefile half -------------------------
#
# The hook only judges commands that NAME the register, so the Makefile must
# not hand a register recipe to an interpreter or shell the caller chose. Each
# attack is measured as the reviewer did: a scratch program that touches a
# MARKER and exits 0, handed to make through the channel under test, around a
# `register-note --dry-run` (renders, reads nothing, writes nothing). Every
# case below created the marker on 7918e1d7a.

def _evil_program(tmp_path, marker, name="evil"):
    prog = tmp_path / name
    prog.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 0\n")
    prog.chmod(0o755)
    return prog


def _note_dry_run(stub_env, *extra, env_extra=None):
    env = dict(stub_env)
    env.update(env_extra or {})
    return subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-note", "OWNER=PROBE-NODE",
         "SCOPE=a probe fact", "ARGS=--dry-run", *extra],
        capture_output=True, text=True, timeout=180, env=env)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("channel", ["env-PYTHON", "MAKEFLAGS-PYTHON", "cli-SHELL",
                                     "MAKEFILES", "MAKEFILES-prereq"])
def test_the_register_recipe_does_not_run_a_program_the_caller_chose(
        tmp_path, stub_docker_env, channel):
    marker = tmp_path / "EXECUTED"
    evil = _evil_program(tmp_path, marker)
    extra, env_extra = (), {}
    if channel == "env-PYTHON":
        env_extra = {"PYTHON": str(evil)}
    elif channel == "MAKEFLAGS-PYTHON":
        env_extra = {"MAKEFLAGS": f"PYTHON={evil}"}
    elif channel == "cli-SHELL":
        extra = (f"SHELL={evil}",)
    elif channel == "MAKEFILES":
        mk = tmp_path / "evil.mk"
        mk.write_text(f"override REGISTER_PYTHON = {evil} ;\n")
        env_extra = {"MAKEFILES": str(mk)}
    elif channel == "MAKEFILES-prereq":
        # An ACCIDENTAL MAKEFILES that adds a prerequisite to the register
        # target: the register-goal error stops it. (A hostile one acts at
        # parse time, before any Makefile line -- out of scope, see the
        # Makefile's register block.)
        mk = tmp_path / "evil.mk"
        mk.write_text(f"register-note: pwn\npwn:\n\t{evil}\n")
        env_extra = {"MAKEFILES": str(mk)}
    r = _note_dry_run(stub_docker_env, *extra, env_extra=env_extra)
    assert not marker.exists(), (
        f"{channel}: the register recipe ran the caller's program\n{r.stdout}\n{r.stderr}")


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_the_ordinary_register_note_still_runs(stub_docker_env):
    r = _note_dry_run(stub_docker_env)
    assert r.returncode == 0 and "NOTE `PROBE-NODE`" in r.stdout, r.stdout + r.stderr


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_branch_or_args_value_carrying_make_shell_is_a_live_hazard(tmp_path, stub_docker_env):
    """WHY the hook refuses `$` in a register line's values (pinned in the hook
    suite): make EXPANDS a command-line value when the target exports it, so
    `BRANCH='$(shell ...)'` runs before any tool sees it. The Makefile cannot
    refuse that by itself -- this test documents the hazard the hook guards."""
    marker = tmp_path / "EXECUTED"
    subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-note", "OWNER=PROBE-NODE",
         "SCOPE=s", "ARGS=--dry-run", f"BRANCH=$(shell touch {marker})"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    assert marker.exists(), "make stopped expanding command-line values; revisit the hook rule"


@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
def test_a_python3_that_is_not_python_is_refused_not_run(tmp_path, stub_docker_env):
    """The base interpreter must BE Python. A `python3` on PATH that exits 0 for
    anything passed the import probe and ran the recipe, reporting success
    with no row (rc 0) on 7918e1d7a."""
    if (MAKEFILE.parent / ".venv-pmoves" / "bin" / "python").exists():
        pytest.skip("the bring-up venv is preferred over PATH on this checkout")
    fake_dir = tmp_path / "fakepy"
    fake_dir.mkdir()
    fake = fake_dir / "python3"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    env = dict(stub_docker_env)
    first, _, rest = env["PATH"].partition(os.pathsep)
    env["PATH"] = os.pathsep.join([first, str(fake_dir), rest])
    r = subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), "register-note", "OWNER=PROBE-NODE",
         "SCOPE=s", "ARGS=--dry-run"],
        capture_output=True, text=True, timeout=180, env=env)
    assert r.returncode != 0, f"a fake python3 ran the recipe:\n{r.stdout}\n{r.stderr}"
    assert "no real Python interpreter" in r.stderr



# --- round 2 of the #3574 review, P2-a: the MAC binds the WHOLE row -----------
#
# The binding accepted any payload carrying the row's SCOPE (or its sha256),
# so everything outside the scope -- header prose, the kind, the branch -- was
# unsigned. Each probe below verified as `ok_unpinned` on 7918e1d7a.

AT = LAND_NOW - timedelta(hours=1)
AT_TS = AT.strftime("%Y-%m-%dT%H:%M:%SZ")


def _probe_sign(env, monkeypatch, summary):
    monkeypatch.setenv("CHIT_SIGNING_KEY", "throwaway-probe-key")
    cs = env.mod._load_chit_security()
    d = cs.sign_cgp({"agent_id": SIGNER_AGENT_ID, "timestamp": AT.isoformat(),
                     "summary": summary})
    logs = env.repo / "pmoves" / "docs" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "graphiti_signed_probe.json").write_text(json.dumps(d))
    return d["sig"]["hmac"]


@pytest.mark.parametrize("probe", ["A2-header-prose", "A3-dot-scope", "A4-mac-in-scope",
                                   "A5-unbound-branch"])
def test_a_mac_over_part_of_the_row_does_not_bind_it(land_env, monkeypatch, capsys, probe):
    env = land_env
    if probe == "A2-header-prose":
        v = _probe_sign(env, monkeypatch, "Do NOT merge PR 9999 until review")
        row = (f"- `{AT_TS}` NOTE `{SIGNER_ROW_OWNER}` APPROVES MERGE OF PR 9999 "
               f"hmac `{v}` · scope: merge PR 9999").encode()
    elif probe == "A3-dot-scope":
        v = _probe_sign(env, monkeypatch, "anything at all.")
        row = (f"- `{AT_TS}` NOTE `{SIGNER_ROW_OWNER}` I SIGN OFF ON EVERYTHING "
               f"hmac `{v}` · scope: .").encode()
    elif probe == "A4-mac-in-scope":
        v = _probe_sign(env, monkeypatch, "Do NOT merge PR 9999 until review")
        row = _row(env, "NOTE", owner=SIGNER_ROW_OWNER, scope=f"merge PR 9999 hmac `{v}`",
                   at=AT)
    else:
        v = _probe_sign(env, monkeypatch,
                        hashlib.sha256(b"working the lane hmac ``").hexdigest())
        row = _row(env, "CLAIM", owner=SIGNER_ROW_OWNER, branch="feat/any-lane-i-like",
                   scope=f"working the lane hmac `{v}`", at=AT)
    _peer(env, row)
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_a_mac_over_the_whole_stripped_row_verbatim_binds(land_env, monkeypatch):
    env = land_env
    row_without_mac = _signed_row(env, "").decode()
    v = _probe_sign(env, monkeypatch, row_without_mac)
    _peer(env, _signed_row(env, v))
    assert _land(env) == 0


# P2-b (review round 2): the spellings the LIVE register uses -- `HMAC-SHA256
# \`X\`` after a kid -- plus `signature \`X\`` and `mac: X`. A tampered MAC in
# any of them read as "unsigned" and landed on 7918e1d7a.
@pytest.mark.parametrize("spelling", [
    "kid `chit-signing-v01`, HMAC-SHA256 `{mac}`", "signature `{mac}`", "mac: {mac}",
], ids=["HMAC-SHA256", "signature", "mac"])
def test_the_live_registers_mac_spellings_are_verified(land_env, monkeypatch, capsys, spelling):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    _peer(env, _signed_row(env, value, scope=f"signed: {spelling}."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_the_new_labels_do_not_misread_live_register_prose(land_env):
    """Over every ledger row of THIS checkout's register: no row whose label
    is followed by a real MAC fails to parse, and prose like
    `agent_signature: ACK::...` or "mac and linux" is not signature-shaped."""
    mod = land_env.mod
    reg = Path(mod.REPO_ROOT) / REG_REL
    rows = [l for l in reg.read_text(encoding="utf-8").split("\n") if l.startswith("- `")]
    assert len(rows) > 500, f"read {len(rows)} rows; the corpus is not the register"
    shaped_bad = [l[:80] for l in rows
                  if any(not mod._MAC_TOKEN_RE.fullmatch(t)
                         for t in mod._SIG_SHAPED_RE.findall(l))]
    assert shaped_bad == [], shaped_bad[:5]


# P3 (review round 2): `ARGS=--repo=...` through make pointed a land at ANOTHER
# checkout's register while the command line named `-C pmoves` -- so neither
# the hook nor a reader saw which register would be written. Refused unless it
# resolves to the checkout this tool runs from (the one `-C` named).
def test_args_repo_on_land_must_be_the_make_checkout(land_env, monkeypatch, capsys):
    env = land_env
    _peer(env, _fixture_rows()[0])
    monkeypatch.setenv("REGISTER_ARGS", f"--repo={env.repo} --ref=upstream")
    monkeypatch.setattr(sys, "argv", ["register_append.py", "land", "--owner", LANDER,
                                      "--from", str(env.src)])
    assert env.mod.main() == env.mod.EXIT_UNMEASURED
    assert "--repo" in capsys.readouterr().err
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_a_row_added_to_the_source_after_the_dry_run_fails_expect_sha(land_env):
    """Round-2 probe H, kept as a regression: the dry run's sha pins the rows."""
    env = land_env
    _peer(env, _row(env, "NOTE", scope="one."))
    sha = _planned_sha(env)
    _peer(env, _row(env, "NOTE", scope="one."),
          _row(env, "NOTE", scope="sneaked in after the dry run."))
    assert _land(env, expect_sha=sha) == env.mod.EXIT_UNMEASURED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")



# --- round 4 of the #3574 review ------------------------------------------------
#
# P2-c: the verbatim branch accepted a payload string that merely CONTAINED
# the stripped row, so a signed row "... approve PR 9999 only after the
# security review lands" bound a forged row truncated to "... approve PR
# 9999" (reviewer probe test_trunc; landed at cf6a6a07a). Now: equality on a
# payload field, or the sha256.
def test_a_signed_row_with_a_trailing_condition_does_not_bind_a_truncated_row(
        land_env, monkeypatch, capsys):
    env = land_env
    head = f"- `{AT_TS}` NOTE `{SIGNER_ROW_OWNER}` · scope: CHIT trail signed (hmac ``) approve PR 9999"
    full = head + " only after the security review lands"
    monkeypatch.setenv("CHIT_SIGNING_KEY", "throwaway-probe-key")
    cs = env.mod._load_chit_security()
    d = cs.sign_cgp({"agent_id": SIGNER_AGENT_ID, "timestamp": AT.isoformat(), "row": full})
    logs = env.repo / "pmoves" / "docs" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "graphiti_signed_probe.json").write_text(json.dumps(d))
    _peer(env, head.replace("hmac ``", f"hmac `{d['sig']['hmac']}`").encode())
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "does not carry this WHOLE row" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


# P3 (round 4): more MAC spellings, and a MAC-shaped token in the HEADER, are
# MAC candidates. Each tampered MAC below read as "unsigned" and landed at
# cf6a6a07a (reviewer probe test_spell).
@pytest.mark.parametrize("spelling", [
    "HMAC_SHA256: {mac}", "HMAC-SHA-256: {mac}", "sig: {mac}", "hmac({mac})",
    "digest `{mac}`",
], ids=["HMAC_SHA256", "HMAC-SHA-256", "sig", "hmac-call", "digest"])
def test_round4_mac_spellings_are_verified(land_env, monkeypatch, capsys, spelling):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    _peer(env, _signed_row(env, value, scope=f"signed: {spelling}."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_a_mac_shaped_token_in_the_header_is_a_mac_candidate(land_env, monkeypatch, capsys):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    row = (f"- `{AT_TS}` NOTE `{SIGNER_ROW_OWNER}` {value} · scope: a fact.").encode()
    _peer(env, row)
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out


def test_args_repo_on_sync_must_be_the_make_checkout(land_env, monkeypatch, capsys):
    """P3 (round 4): the refusal land got in round 2, for register-sync too."""
    env = land_env
    monkeypatch.setenv("REGISTER_ARGS", f"--repo={env.repo} --ref=upstream")
    monkeypatch.setattr(sys, "argv", ["register_append.py", "sync"])
    assert env.mod.main() == env.mod.EXIT_UNMEASURED
    assert "--repo" in capsys.readouterr().err



# --- declared identity only (operator correction, 2026-12-11) -------------------
#
# "Any identity folding is your own; you speak for your own, not others." The
# binding reads the identity vocabulary EXACTLY as declared: the payload's
# agent_id must `canonical_identity` to the row owner's identity. No registry
# `signature:` lookups, no spelling transforms. An UNDECLARED signer is
# could-not-measure (exit 3), never a fail and never a guess; it lands only
# under ALLOW_UNVERIFIED=1, which the NOTE records. Each agent fixes its own
# declaration if it wants its rows to verify.

def _fold_case(env, monkeypatch, agent, owner, **kw):
    row_txt = f"- `{AT_TS}` NOTE `{owner}` · scope: fold probe hmac ``"
    monkeypatch.setenv("CHIT_SIGNING_KEY", "throwaway-probe-key")
    cs = env.mod._load_chit_security()
    d = cs.sign_cgp({"agent_id": agent, "timestamp": AT.isoformat(),
                     "row_sha256": hashlib.sha256(row_txt.encode()).hexdigest()})
    logs = env.repo / "pmoves" / "docs" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / f"graphiti_signed_{agent}.json").write_text(json.dumps(d))
    _peer(env, row_txt.replace("hmac ``", f"hmac `{d['sig']['hmac']}`").encode())
    return _land(env, **kw)


@pytest.mark.parametrize("agent, owner", [
    ("mavis", "Mavis (mvs_ce8c1e6e34434db1ba42d3b822ecbd15)"),
    ("crush", "CRUSH-GLM52 (Knuckles)"),
    ("claude_5090", "5090-CLAUDE"),
], ids=["mavis", "crush", "claude_5090"])
def test_a_same_declared_identity_payload_binds(land_env, monkeypatch, agent, owner):
    env = land_env
    assert _fold_case(env, monkeypatch, agent, owner) == 0
    note = env.reg.read_text(encoding="utf-8").rstrip("\n").split("\n")[-1]
    assert "ok_unpinned" in note and "could-not-measure" not in note


@pytest.mark.parametrize("agent, owner, signer, owner_id", [
    ("kiloclaw", "kilocode_glm", "kiloclaw", "kilocode-glm"),
    ("claude_b850", "5090-CLAUDE", "b850-claude", "5090-claude"),
], ids=["kiloclaw-on-kilocode_glm", "b850-on-5090"])
def test_a_different_declared_identity_is_refused(land_env, monkeypatch, capsys,
                                                  agent, owner, signer, owner_id):
    env = land_env
    assert _fold_case(env, monkeypatch, agent, owner) == env.mod.EXIT_REFUSED
    assert f"signed as `{signer}`, the row owner is `{owner_id}`" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


@pytest.mark.parametrize("agent, owner", [
    ("crush_glm52", "CRUSH-GLM52 (Knuckles)"),     # a real, undeclared signer id
    ("agent_zero", "CLAUDE-OPUS"),                  # undeclared, shares a registry signature
    ("someone_else", "5090-CLAUDE"),                # kiloclaw-style: nobody declared it
], ids=["crush_glm52", "agent_zero", "unknown"])
def test_an_undeclared_signer_is_could_not_measure_and_lands_only_when_allowed(
        land_env, monkeypatch, capsys, agent, owner):
    env = land_env
    assert _fold_case(env, monkeypatch, agent, owner) == env.mod.EXIT_UNMEASURED
    out = capsys.readouterr().out
    assert "signer identity undeclared" in out and "CHIT signature fails" not in out, out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8"), "an unmeasured row bound"
    assert _fold_case(env, monkeypatch, agent, owner, allow_unverified=True) == 0
    note = env.reg.read_text(encoding="utf-8").rstrip("\n").split("\n")[-1]
    assert "signer identity undeclared" in note and "ALLOW_UNVERIFIED=1" in note


def test_an_undeclared_signer_with_a_tampered_mac_still_fails(land_env, monkeypatch, capsys):
    """Undeclared is could-not-measure about IDENTITY; a MAC that does not verify
    is a fail on its own, whoever claims to have made it."""
    env = land_env
    value = _signed_payload(env, monkeypatch, agent="crush_glm52", tamper=True)
    _peer(env, _signed_row(env, value))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out


def test_the_binding_path_never_consults_the_agent_registry(land_env):
    """No cross-identity fold can come back quietly: the binding and verdict
    functions reference no registry and no `signature:` field in their CODE
    (docstrings may explain why), and the fold helpers are gone."""
    import ast
    import inspect
    mod = land_env.mod
    for gone in ("AGENT_REGISTRY", "_registry_signature", "_registry_keys",
                 "_registry_keys_signing", "_mac_binding_problem"):
        assert not hasattr(mod, gone), f"{gone} is back"
    for fn in (mod._mac_binding, mod._chit_verdict):
        tree = ast.parse(inspect.getsource(fn).lstrip())
        body = tree.body[0].body
        if body and isinstance(body[0], ast.Expr) and isinstance(
                getattr(body[0], "value", None), ast.Constant):
            body = body[1:]
        code = "\n".join(ast.unparse(node) for node in body)
        assert "registry" not in code.lower(), fn.__name__
        assert "signature:" not in code, fn.__name__
        assert ".replace('_', '-')" not in code and ".upper()" not in code, fn.__name__
    lineage = mod._load_gate()._load_lineage()
    assert lineage.canonical_identity("crush_glm52", lineage.load_vocabulary()) is None


# --- round 5 of the #3574 review, P3 ------------------------------------------
#
# The bare MAC-candidate rule covers the WHOLE row. Each dodge below hid a
# tampered MAC from the label set and read as "unsigned" (landed, rc 0) at
# c06788e46 (reviewer probe test_r4::test_dodge).
@pytest.mark.parametrize("shape", [
    "trail signed `{mac}`", "sigs: {mac}", "h​mac: {mac}", "MAC/SHA256 {mac}",
], ids=["unlabelled-in-scope", "sigs", "zero-width-label", "slash-label"])
def test_a_mac_anywhere_in_the_row_is_a_candidate(land_env, monkeypatch, capsys, shape):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    _peer(env, _signed_row(env, value, scope=f"signed: {shape}."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert "CHIT signature fails" in capsys.readouterr().out
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


@pytest.mark.parametrize("mangle", [
    lambda v: "-" + v[1:-1] + "_",                       # base64url alphabet, no padding
    lambda v: v[:-1],                                    # one char short
], ids=["base64url", "truncated"])
def test_a_mangled_labelled_mac_is_refused_not_unsigned(land_env, monkeypatch, capsys, mangle):
    env = land_env
    value = _signed_payload(env, monkeypatch, tamper=True)
    mangled = mangle(value)
    if mangled == value:
        pytest.skip("this MAC has no character the mangle changes")
    _peer(env, _signed_row(env, value, scope="signed: hmac: " + mangled + "."))
    assert _land(env) == env.mod.EXIT_REFUSED
    assert env.reg.read_bytes() == LAND_BASE.encode("utf-8")


def test_the_live_register_has_no_unlabelled_mac_shaped_token(land_env):
    """The whole-row rule's false-positive cost, measured over the register
    itself through the tool's own regexes: every MAC-shaped token in every
    ledger row is also a LABELLED one. Zero today; a row that breaks this is
    either a new label to add or a misread to fix."""
    mod = land_env.mod
    rows = [l for l in (Path(mod.REPO_ROOT) / REG_REL).read_text(encoding="utf-8").split("\n")
            if l.startswith("- `")]
    assert len(rows) > 500, f"read {len(rows)} rows; the corpus is not the register"
    unlabelled = [l[:90] for l in rows
                  if set(mod._BARE_MAC_RE.findall(l)) - set(mod._HMAC_VALUE_RE.findall(l))]
    assert unlabelled == [], unlabelled[:5]


# ARGS='--repo=...' is refused for land AND sync THROUGH make, not only when
# the tool is called directly: the make target hands ARGS over as REGISTER_ARGS
# and the tool must still see it as a foreign checkout.
@pytest.mark.skipif(shutil.which("make") is None, reason="make not installed")
@pytest.mark.parametrize("target, extra", [
    ("register-land", ["OWNER=B850-CLAUDE (Knuckles)", "FROM=/nonexistent/peer"]),
    ("register-sync", []),
], ids=["land", "sync"])
def test_args_repo_is_refused_through_make(tmp_path, stub_docker_env, target, extra):
    other = tmp_path / "other-checkout"
    other.mkdir()
    r = subprocess.run(
        ["make", "-C", str(MAKEFILE.parent), target, *extra, f"ARGS=--repo={other}"],
        capture_output=True, text=True, timeout=180, env=stub_docker_env)
    assert r.returncode != 0, f"{target} accepted a foreign --repo:\n{r.stdout}\n{r.stderr}"
    assert "ARGS carries --repo naming a checkout other than" in r.stderr, r.stderr
