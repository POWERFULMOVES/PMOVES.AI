"""PR status note: grouping, close-after pairs and output shape.

No network: every GitHub and Open Notebook call is faked. These tests pin the
rules the note's reader relies on:

  * a failing check the branch rules do not require is advisory and does not
    hold a PR out of "ready", but a failing required check does;
  * a passing re-run of a check hides the older failed run of the same name;
  * a close-after pair is shown only while its old PR is still open, and says
    "can close now" once the replacement has merged;
  * the HTML copy carries no scripts or forms, so a sandboxed iframe
    (allow-scripts only, null origin) can show it;
  * with no notebook token and no --dry-run the script refuses before posting.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
SPEC = importlib.util.spec_from_file_location(
    "pr_status_to_notebook", SCRIPTS / "pr_status_to_notebook.py"
)
mod = importlib.util.module_from_spec(SPEC)
sys.modules["pr_status_to_notebook"] = mod
SPEC.loader.exec_module(mod)

REQUIRED = {"python-tests", "verify"}
NOW = dt.datetime(2026, 12, 20, 21, 0, tzinfo=dt.timezone.utc)


def _detail(number, state="clean", draft=False, mergeable=True, body=""):
    return {
        "number": number,
        "title": f"PR {number}",
        "html_url": f"https://github.com/o/r/pull/{number}",
        "mergeable_state": state,
        "mergeable": mergeable,
        "draft": draft,
        "body": body,
        "head": {"ref": f"b{number}", "sha": f"sha{number}"},
    }


def _run(name, conclusion="success", status="completed", run_id=1):
    return {"name": name, "conclusion": conclusion, "status": status, "id": run_id}


def _green():
    return [_run("python-tests", run_id=1), _run("verify", run_id=2)]


def test_advisory_failure_stays_ready():
    status = mod.classify(
        _detail(1, "blocked"),
        _green() + [_run("Kilo Code Review", "failure")],
        REQUIRED,
    )
    assert status.group == "ready"
    assert status.advisory == ["Kilo Code Review"]


def test_required_failure_is_failing():
    status = mod.classify(_detail(2), [_run("python-tests", "failure")], REQUIRED)
    assert status.group == "failing"
    assert status.failing == ["python-tests"]


def test_unknown_required_set_counts_every_check():
    status = mod.classify(_detail(3), [_run("Kilo Code Review", "failure")], None)
    assert status.group == "failing"


def test_passing_rerun_hides_old_failure():
    runs = [_run("python-tests"), _run("verify", "failure", run_id=10),
            _run("verify", "success", run_id=11)]
    assert mod.classify(_detail(4), runs, REQUIRED).group == "ready"


def test_required_check_not_reported_is_pending_not_ready():
    # Codex review on #3619: a blocked PR whose required check never ran is not ready.
    status = mod.classify(_detail(41, "blocked"), [], REQUIRED)
    assert status.group == "pending"
    assert status.pending == 2
    assert mod.classify(_detail(42, "blocked"), [_run("python-tests")], REQUIRED).group == "pending"


@pytest.mark.parametrize(
    "detail,runs,group",
    [
        (_detail(5, draft=True), [_run("verify", "failure")], "draft"),
        (_detail(6, "dirty"), [], "conflict"),
        (_detail(7, "behind"), [], "behind"),
        (_detail(8), [_run("verify", None, "queued")], "pending"),
        (_detail(9, "unknown", mergeable=None), [_run("python-tests"), _run("verify")], "unknown"),
    ],
)
def test_groups(detail, runs, group):
    assert mod.classify(detail, runs, REQUIRED).group == group


def test_close_after_pairs(tmp_path):
    cfg = tmp_path / "pairs.json"
    cfg.write_text(json.dumps({"pairs": [{"replacement": 20, "closes": [10, 11]},
                                         {"replacement": 30, "closes": [12]}]}),
                   encoding="utf-8")
    pairs = mod.load_close_after(cfg)
    pairs += mod.supersedes_pairs({40: _detail(40, body="Supersedes #13 (rebased).")})
    merged = {30: {"merged_at": "2026-12-20T00:00:00Z"}}
    # 11 is no longer open, so its pair is dropped; 30 merged, so 12 can close now.
    resolved = mod.resolve_pairs(pairs, open_numbers=[10, 12, 13, 20, 40],
                                 lookup=lambda n: merged[n])
    lines = [mod._pair_line(p) for p in resolved]
    assert lines == [
        "#10 closes once #20 merges.",
        "#12 can close now: #30 has merged.",
        "#13 closes once #40 merges.",
    ]


def test_missing_close_after_file_is_empty(tmp_path):
    assert mod.load_close_after(tmp_path / "absent.json") == []


def test_markdown_and_html_shape():
    statuses = [
        mod.classify(_detail(1, "blocked"), _green(), REQUIRED),
        mod.classify(_detail(2, "dirty"), [], REQUIRED),
    ]
    pairs = [mod.ClosePair(old=3, replacement=1, replacement_state="open")]
    md = mod.render_markdown("o/r", statuses, pairs, NOW)
    assert md.startswith("# PMOVES PR status, 2026-12-20 21:00 UTC")
    assert "## Ready to merge (1)" in md and "## Conflicts with main (1)" in md
    assert "## Drafts" not in md  # empty groups are left out of the detail
    assert "#3 closes once #1 merges." in md

    page = mod.render_html("PMOVES PR status", statuses, pairs, "o/r", NOW).lower()
    assert "<script" not in page and "<form" not in page
    assert 'href="https://github.com/o/r/pull/1"' in page


def test_refuses_to_post_without_token(monkeypatch, capsys):
    monkeypatch.setattr(mod, "github_token", lambda: None)
    monkeypatch.setattr(mod, "collect_status", lambda gh: ([], {}))
    monkeypatch.delenv("OPEN_NOTEBOOK_API_TOKEN", raising=False)
    posted = []
    monkeypatch.setattr(mod, "post_note", lambda *a, **k: posted.append(a))
    rc = mod.main(["--token", "", "--notebook-id", "notebook:x", "--close-after", "none.json"])
    assert rc == 2
    assert posted == []
    assert "OPEN_NOTEBOOK_API_TOKEN" in capsys.readouterr().err


def test_default_notebook_is_the_room_workspace():
    manifest = json.loads(mod.DEFAULT_ROOM_MANIFEST.read_text(encoding="utf-8"))
    assert mod.default_notebook_name() == manifest["notebook"]["workspace_ref"]
