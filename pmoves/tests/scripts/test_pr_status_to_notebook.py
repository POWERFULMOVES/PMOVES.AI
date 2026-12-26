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


class _FakeResponse:
    """Minimal requests.Response stand-in for the retry tests."""

    def __init__(self, status_code, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._payload


class _ScriptedSession:
    """Returns canned responses in order; records every call."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.headers: dict = {}

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(url)
        return self._responses.pop(0)


def test_github_get_retries_429_with_retry_after(monkeypatch):
    waits = []
    monkeypatch.setattr(mod.time, "sleep", lambda s: waits.append(s))
    session = _ScriptedSession([
        _FakeResponse(429, headers={"Retry-After": "0"}),
        _FakeResponse(200, payload={"number": 7, "title": "PR 7", "state": "open",
                                    "mergeable_state": "clean", "mergeable": True,
                                    "draft": False, "head": {"sha": "s"}},
                      ),
    ])
    gh = mod.GitHub("o/r", token=None, session=session)
    detail = gh.pull(7)
    assert detail["number"] == 7
    assert len(session.calls) == 2
    assert waits == [0.0]  # Retry-After honored verbatim (0 stays 0)


def test_github_get_gives_up_after_three_429s(monkeypatch):
    waits = []
    monkeypatch.setattr(mod.time, "sleep", lambda s: waits.append(s))
    session = _ScriptedSession([_FakeResponse(429) for _ in range(4)])
    gh = mod.GitHub("o/r", token=None, session=session)
    with pytest.raises(RuntimeError, match="429"):
        gh.pull(9)
    assert len(session.calls) == 3  # bounded: initial + 2 retries
    assert waits == [1.0, 2.0]  # exponential fallback when no header


def test_find_notebook_retries_503_then_succeeds(monkeypatch):
    waits = []
    monkeypatch.setattr(mod.time, "sleep", lambda s: waits.append(s))
    session = _ScriptedSession([
        _FakeResponse(503, text="boom"),
        _FakeResponse(200, payload=[{"id": "nb-1", "name": "darkxside"}]),
    ])
    assert mod.find_notebook_id("http://nb", "t", "DARKXSIDE", session=session) == "nb-1"
    assert len(session.calls) == 2


def test_post_note_retries_transient_then_raises_permanent(monkeypatch, tmp_path):
    calls = []

    class _FakeClient:
        def __init__(self, api_base, token):
            pass

        def create_source(self, source):
            calls.append(1)
            if len(calls) < 2:
                err = RuntimeError("transient")
                err.response = type("R", (), {"status_code": 503})()
                raise err
            return "src-1"

    fake_mod = type(sys)("notebook_ingest_utils")
    fake_mod.NotebookClient = _FakeClient
    fake_mod.NotebookSource = lambda **kw: kw
    monkeypatch.setitem(sys.modules, "notebook_ingest_utils", fake_mod)
    monkeypatch.setattr(mod.time, "sleep", lambda s: waits.append(s))
    waits = []
    assert mod.post_note("http://nb", "t", "nb-1", "title", "content", embed=False) == "src-1"
    assert calls == [1, 1]

    # A 400 (permanent) is never retried.
    calls.clear()

    class _Permanent:
        def __init__(self, api_base, token):
            pass

        def create_source(self, source):
            calls.append(1)
            err = RuntimeError("bad request")
            err.response = type("R", (), {"status_code": 400})()
            raise err

    fake_mod.NotebookClient = _Permanent
    with pytest.raises(RuntimeError, match="bad request"):
        mod.post_note("http://nb", "t", "nb-1", "title", "content", embed=False)
    assert calls == [1]


def test_post_note_retries_real_client_503(monkeypatch):
    """Exercise the real NotebookClient error contract, not a hand-built exception."""
    sys.path.insert(0, str(SCRIPTS))
    sys.modules.pop("notebook_ingest_utils", None)
    import notebook_ingest_utils as niu

    posts = []
    replies = [_FakeResponse(503, text="busy"), _FakeResponse(200, payload={"id": "src-9"})]

    def fake_post(url, json=None, headers=None, timeout=None):
        posts.append(url)
        return replies.pop(0)

    monkeypatch.setattr(niu.requests, "post", fake_post)
    waits = []
    monkeypatch.setattr(mod.time, "sleep", lambda s: waits.append(s))
    assert mod.post_note("http://nb/api", "t", "nb-1", "title", "content", embed=False) == "src-9"
    assert len(posts) == 2
    assert waits == [1.5]


def test_notebook_api_error_is_still_a_runtime_error():
    sys.path.insert(0, str(SCRIPTS))
    sys.modules.pop("notebook_ingest_utils", None)
    import notebook_ingest_utils as niu

    err = niu.NotebookAPIError("x", response=_FakeResponse(503))
    assert isinstance(err, RuntimeError)
    assert err.status_code == 503
