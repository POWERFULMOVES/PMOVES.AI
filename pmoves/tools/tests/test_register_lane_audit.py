"""Tests for register_lane_audit -- open PRs versus the claim register.

Pinned here:
  1. "Is this a CLAIM row" is the gate's answer: a NOTE row that names a
     branch does not make that branch claimed (the #3511 case).
  2. Expired claims are register_status's answer, not a recount.
  3. A branch cited only in prose the gate cannot key is reported apart from
     both "unclaimed" and "claimed".
  4. Scope flags are path-prefix matches against the claim row's own paths,
     and the register file itself is always in scope.
  5. Bad input is could-not-measure (3), never clean.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "register_lane_audit.py"
NOW = "2026-11-30T00:00:00Z"
CLEAN, FINDINGS, UNMEASURED = 0, 1, 3

REGISTER = "".join([
    "# claim register\n\n",
    # claimed, live, scope names a directory
    "- `2026-11-29T09:00:00Z` CLAIM `AGENT-A` branch: `fix/in-scope` "
    "· **TTL 72h (expires `2026-12-02T09:00:00Z`)** · scope: edit "
    "`pmoves/tools/` only.\n",
    # claimed, live, scope names one file; PR will touch another
    "- `2026-11-29T09:00:00Z` CLAIM `AGENT-B` branch: `fix/drifted` "
    "· **TTL 72h (expires `2026-12-02T09:00:00Z`)** · scope: "
    "`pmoves/Makefile` target.\n",
    # claimed, expired, never released
    "- `2026-11-01T09:00:00Z` CLAIM `AGENT-C` branch: `feat/stale` "
    "· **TTL 24h (expires `2026-11-02T09:00:00Z`)** · scope: went quiet.\n",
    # a NOTE naming a branch: inert, does NOT claim it
    "- `2026-11-29T10:00:00Z` NOTE `AGENT-D` branch: `fix/noted-only` "
    "· scope: overlap disclosure.\n",
    # a non-conventional prefix cited only in prose: gate cannot key it
    "- `2026-11-29T11:00:00Z` CLAIM `AGENT-E` scope: working "
    "`ops/prose-lane` today.\n",
])


def _pr(number, branch, files, login="POWERFULMOVES"):
    return {"number": number, "headRefName": branch,
            "headRefOid": "a" * 40, "title": f"pr {number}",
            "author": {"login": login}, "isDraft": False,
            "createdAt": "2026-11-29T00:00:00Z",
            "files": [{"path": f} for f in files]}


PRS = [
    _pr(1, "fix/in-scope", ["pmoves/tools/x.py",
                            "pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md"]),
    _pr(2, "fix/drifted", ["pmoves/Makefile", "README.md"]),
    _pr(3, "feat/stale", ["a.txt"]),
    _pr(4, "fix/noted-only", ["b.txt"]),
    _pr(5, "ops/prose-lane", ["c.txt"]),
    _pr(6, "fix/nobody", ["d.txt"]),
    _pr(7, "dependabot/uv/x", ["uv.lock"], login="app/dependabot"),
]


def _run(tmp_path, register=REGISTER, prs=PRS, extra=()):
    reg = tmp_path / "AGNOTE4482PHI.t1.md"
    reg.write_text(register, encoding="utf-8")
    prs_file = tmp_path / "prs.json"
    prs_file.write_text(prs if isinstance(prs, str) else json.dumps(prs),
                        encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(TOOL), "--register", str(reg), "--prs",
         str(prs_file), "--now", NOW, *extra],
        check=False, capture_output=True, text=True,
    )
    return proc


@pytest.fixture()
def result(tmp_path):
    pytest.importorskip("yaml")
    proc = _run(tmp_path)
    assert proc.returncode == FINDINGS, proc.stderr
    return json.loads(proc.stdout)


def test_note_row_does_not_claim_a_branch(result):
    unclaimed = {u["branch"] for u in result["unclaimed"]}
    assert "fix/noted-only" in unclaimed
    assert "fix/nobody" in unclaimed


def test_claimed_branches_are_not_unclaimed(result):
    unclaimed = {u["branch"] for u in result["unclaimed"]}
    assert not {"fix/in-scope", "fix/drifted", "feat/stale"} & unclaimed


def test_bot_prs_are_counted_apart(result):
    assert result["counts"]["unclaimed_bot"] == 1
    assert result["counts"]["unclaimed_human"] == 2


def test_literal_only_citation_is_its_own_category(result):
    assert [u["branch"] for u in result["claimed_literal_only"]] == [
        "ops/prose-lane"]


def test_expired_comes_from_register_status(result):
    lanes = [e["lanes"] for e in result["expired_claims"]]
    assert lanes == [["feat/stale"]]
    assert result["expired_claims"][0]["open_prs"] == [3]


def test_scope_flags_only_the_out_of_scope_file(result):
    flagged = {s["branch"]: s["outside"] for s in result["scope_drift"]}
    assert flagged == {"fix/drifted": ["README.md"]}


def test_markdown_renders_every_category(tmp_path):
    pytest.importorskip("yaml")
    proc = _run(tmp_path, extra=("--markdown",))
    assert proc.returncode == FINDINGS, proc.stderr
    for heading in ("(a) Unclaimed", "(b) Expired", "(c) Scope"):
        assert heading in proc.stdout


def test_clean_when_every_pr_is_claimed_in_scope(tmp_path):
    pytest.importorskip("yaml")
    proc = _run(tmp_path, prs=[PRS[0]])
    assert proc.returncode == FINDINGS  # feat/stale is still expired
    reg = REGISTER.replace("feat/stale", "fix/in-scope-too").replace(
        "2026-11-02T09:00:00Z", "2026-12-09T09:00:00Z")
    proc = _run(tmp_path, register=reg, prs=[PRS[0]])
    assert proc.returncode == CLEAN, proc.stdout + proc.stderr


def test_unreadable_prs_is_could_not_measure(tmp_path):
    pytest.importorskip("yaml")
    assert _run(tmp_path, prs="{not json").returncode == UNMEASURED
    assert _run(tmp_path, prs='{"a": 1}').returncode == UNMEASURED
