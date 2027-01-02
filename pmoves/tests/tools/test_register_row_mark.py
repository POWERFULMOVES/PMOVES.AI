"""The row mark: a plain-shell revert of uncommitted register rows is reported.

THE 2026-12-24 LOSS. A lane committed the working register to its own feature
branch from a /tmp worktree (7bec57ff9, the lane behind PR 3658), then ran
`git checkout -- <register>` in the main checkout. Eighteen rows filed that
day by every other lane left the working register; git exited 0, printed
nothing, and `git status` was clean.

The collision gate refuses that command when it sees it, but it is a Claude
Code PreToolUse hook: a session running git through a plain shell, or any other
harness, never passes through it. Measured in a scratch clone with no hook
wired: `checkout`, `restore`, `stash`, `checkout -- .` and `reset --hard` all
behave the same. A git-level hook cannot close it -- post-checkout fires after
the tree is rewritten, `reset --hard` fires no hook at all, and
`core.hooksPath` does not travel with a clone.

So the backstop rides the road every harness already walks, the register tools:
`register_append.py` records the working register's uncommitted ledger rows in a
gitignored mark after every sanctioned write, and both tools report a marked row
that is in neither the working register nor HEAD.

Every test builds a THROWAWAY git repository in tmp_path and points the tool at
it, exactly as `test_register_sync.py` does. Nothing here reads or writes the
real register.

Each test drives the tool's own `main()`, with the module's `REGISTER` pointed at
the throwaway repo (as `test_register_sync.py` does). NOT by running the tool
file as a subprocess with only a different cwd: `REGISTER` is resolved from the
tool file's own location, so a cwd-only harness reads and writes the REAL
 register of whatever checkout holds the tool. The first cut of this file did
exactly that and appended a fixture row to this worktree's register.

The failure mode of a guard is silence, so the assertions name what must be
PRINTED, not only the exit code.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOL = REPO_ROOT / "pmoves" / "tools" / "register_append.py"
STATUS = REPO_ROOT / "pmoves" / "tools" / "register_status.py"
# Assembled, not literal: see test_claim_collision_substitution.py.
REG_REL = "pmoves/docs/AGENTS/" + "AGNOTE4482" + "PHI.t1.md"
MARK_REL = "pmoves/data/register-sync/rows.mark"
OWNER = "B850-CLAUDE (Knuckles)"
OTHER = "4090-CLAUDE"

BASE = (
    "# Claim register\n"
    "\n"
    "## Active Claim Register\n"
    "- `2026-09-26T21:42:45Z` RELEASE `B850-CLAUDE (Knuckles)` branch: `ci/old` · scope: done.\n"
)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    # Registered BEFORE exec: the tool's pydantic models resolve their
    # (postponed) annotations through sys.modules.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True).stdout


def _write(path: Path, text: str) -> None:
    """Byte-exact. `write_text` translates LF to os.linesep."""
    path.write_bytes(text.encode("utf-8"))


def _make_repo(tmp_path: Path, ignore_sidecar: bool = True) -> Path:
    repo = tmp_path / "repo"
    (repo / "pmoves" / "docs" / "AGENTS").mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "core.autocrlf", "false")
    _write(repo / REG_REL, BASE)
    if ignore_sidecar:
        (repo / "pmoves" / ".gitignore").write_text("data/register-sync/\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    # A ref for `sync` to classify against. On a branch named `main`, `--ref
    # main` IS HEAD: the input reads empty and nothing is held or dropped.
    _git(repo, "branch", "upstream")
    return repo


def _dirty(repo: Path, appended: str) -> Path:
    reg = repo / REG_REL
    with open(reg, "a", encoding="utf-8", newline="") as fh:
        fh.write(appended)
    return reg


def _mark(repo: Path) -> Path:
    return repo / MARK_REL


def _mark_rows(repo: Path) -> list[str]:
    p = _mark(repo)
    if not p.exists():
        return []
    return [ln for ln in p.read_text(encoding="utf-8").split("\n") if ln]


def _driven(monkeypatch, tmp_path, name: str, path: Path, repo: Path):
    """A fresh copy of one tool, its REGISTER inside the throwaway repo."""
    mod = _load(f"{name}_{next(_COUNTER)}", path)
    monkeypatch.setattr(mod, "REGISTER", repo / REG_REL)
    return mod


def _counter():
    n = 0
    while True:
        n += 1
        yield n


_COUNTER = _counter()


def _run(mod, capsys, *argv: str):
    """(exit code, stdout, stderr) of one tool invocation."""
    capsys.readouterr()
    code = mod.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def _claim(monkeypatch, tmp_path, capsys, repo: Path, branch: str,
           scope: str = "a lane."):
    mod = _driven(monkeypatch, tmp_path, "register_append", TOOL, repo)
    return _run(mod, capsys, "claim", "--owner", OWNER, "--branch", branch,
                "--ttl", "72h", "--scope", scope)


def _status(monkeypatch, tmp_path, capsys, repo: Path, *argv: str):
    mod = _driven(monkeypatch, tmp_path, "register_status", STATUS, repo)
    return _run(mod, capsys, *argv)


def _sync(monkeypatch, tmp_path, capsys, repo: Path, *argv: str):
    mod = _driven(monkeypatch, tmp_path, "register_append", TOOL, repo)
    # `sync` resolves its checkout from --repo (default: the repo that holds
    # the tool file), never from REGISTER. Named here, or the test would
    # classify the checkout holding the tool and refuse on a ref it lacks.
    return _run(mod, capsys, "sync", "--repo", str(repo), "--ref", "upstream", *argv)


def _amend(monkeypatch, tmp_path, capsys, repo: Path, branch: str, co_owner: str):
    mod = _driven(monkeypatch, tmp_path, "register_append", TOOL, repo)
    return _run(mod, capsys, "amend", "--owner", OWNER, "--branch", branch,
                "--co-owner", co_owner)


def _dry_run(monkeypatch, tmp_path, capsys, repo: Path, branch: str):
    mod = _driven(monkeypatch, tmp_path, "register_append", TOOL, repo)
    return _run(mod, capsys, "claim", "--owner", OWNER, "--branch", branch,
                "--ttl", "72h", "--scope", "dry.", "--dry-run")


def test_a_sanctioned_append_records_the_uncommitted_rows_in_the_mark(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    r = _claim(monkeypatch, tmp_path, capsys, repo, "feat/one")
    assert r[0] == 0, r[2]
    rows = _mark_rows(repo)
    assert len(rows) == 1, rows
    assert "CLAIM `" + OWNER + "` branch: `feat/one`" in rows[0]
    # HEAD's own rows are not "uncommitted" and are never marked.
    assert "ci/old" not in "\n".join(rows)
    # The mark cannot be committed: git ignores its directory.
    assert subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", MARK_REL]).returncode == 0


def test_no_mark_is_written_when_the_sidecar_directory_is_not_ignored(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path, ignore_sidecar=False)
    r = _claim(monkeypatch, tmp_path, capsys, repo, "feat/one")
    assert r[0] == 0, r[2]
    assert not _mark(repo).exists()


def test_a_plain_shell_revert_is_reported_by_both_tools(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/one")[0] == 0
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/two")[0] == 0
    # THE REVERT, through a plain shell. No Claude Code tool event exists here.
    _git(repo, "checkout", "--", REG_REL)
    assert (repo / REG_REL).read_bytes() == BASE.encode()

    s = _status(monkeypatch, tmp_path, capsys, repo, "--branch", "feat/one", "--owner", OWNER)
    assert s[0] == 1, s[2]
    assert "2 register row(s)" in s[2] and "NO LONGER in the working register" in s[2]
    lost = [ln for ln in s[2].splitlines() if ln.strip().startswith("LOST ")]
    assert len(lost) == 2, s[2]
    assert all("CLAIM `" + OWNER + "`" in ln for ln in lost)
    assert {"feat/one", "feat/two"} == {b for b in ("feat/one", "feat/two")
            if any(b in ln for ln in lost)}
    # The lane verdict itself is unchanged and still printed: a FREE lane stays FREE.
    assert "FREE - no open claim names it" in s[1]

    j = _status(monkeypatch, tmp_path, capsys, repo, "--json", "--branch", "feat/one", "--owner", OWNER)
    assert j[0] == 1, j[2]
    payload = json.loads(j[1])
    assert payload["lost_rows"] == 2
    assert payload["exit_code"] == 1
    # With --json the human report goes to stderr; stdout stays parseable.
    assert "LOST " in j[2]


def test_an_append_after_the_revert_reports_the_loss_and_is_not_refused(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/lost")[0] == 0
    _git(repo, "checkout", "--", REG_REL)

    r = _claim(monkeypatch, tmp_path, capsys, repo, "feat/new")
    assert r[0] == 0, r[2]
    assert "register-append: WARNING - 1 register row(s)" in r[2]
    assert "LOST " in r[2] and "feat/lost" in r[2]
    # The NEW row was still appended, byte-for-byte after HEAD's rows.
    text = (repo / REG_REL).read_text(encoding="utf-8")
    assert "feat/new" in text and "feat/lost" not in text
    # And the lost row is carried forward in the mark, not replaced by the new one.
    assert sum("feat/lost" in ln for ln in _mark_rows(repo)) == 1
    assert sum("feat/new" in ln for ln in _mark_rows(repo)) == 1


def test_a_dry_run_writes_no_mark_and_reports_nothing(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    r = _dry_run(monkeypatch, tmp_path, capsys, repo, "feat/dry")
    assert r[0] == 0, r[2]
    assert not _mark(repo).exists()
    assert "LOST" not in r[2]


def test_a_row_that_returns_stops_being_reported(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/back")[0] == 0
    _git(repo, "checkout", "--", REG_REL)
    lost_row = _mark_rows(repo)[0]
    assert "feat/back" in lost_row
    assert _status(monkeypatch, tmp_path, capsys, repo)[0] == 1

    # A RE-FILE IS A NEW ROW, NOT A RECOVERY. The sanctioned path stamps the
    # clock, so the re-filed row has a new timestamp and the old key is still
    # missing. The report must say so: the original is still gone.
    r = _claim(monkeypatch, tmp_path, capsys, repo, "feat/back", scope="re-filed after the loss.")
    assert r[0] == 0, r[2]
    assert "1 register row(s)" in r[2] and "LOST " in r[2]

    # THE ORIGINAL BYTES COME BACK (a `git stash pop`, or a copy from the lane
    # branch). Same key, so the row is no longer lost.
    _dirty(repo, lost_row + "\n")
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 0, s[2]
    assert "LOST" not in s[2]
    # And the mark follows: a later write no longer carries it as lost.
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/later")[0] == 0
    assert sum("LOST " in ln for ln in [_claim(monkeypatch, tmp_path, capsys, repo, "feat/later2")[2]]) == 0


def test_a_row_that_lands_in_head_stops_being_reported(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/commit")[0] == 0
    _git(repo, "add", REG_REL)
    _git(repo, "commit", "-q", "-m", "rows land")
    # The row is committed, so the working register equals HEAD: nothing is lost.
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 0, s[2]
    assert "LOST" not in s[2]


def test_amend_keeps_the_row_keyed_so_it_is_not_a_loss(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/amend")[0] == 0
    r = _amend(monkeypatch, tmp_path, capsys, repo, "feat/amend", OTHER)
    assert r[0] == 0, r[2]
    assert "co-owners:" in (repo / REG_REL).read_text(encoding="utf-8")
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 0, s[2]
    assert "LOST" not in s[2]


@pytest.mark.parametrize("revert", [
    ["checkout", "--", REG_REL],
    ["restore", REG_REL],
    ["checkout", "HEAD", "--", REG_REL],
])
def test_every_checkout_shaped_revert_is_reported(tmp_path, monkeypatch, capsys, revert):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/x")[0] == 0
    _git(repo, *revert)
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 1 and "LOST " in s[2], (revert, s[2])


def test_sync_hold_is_not_reported_as_a_loss(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/held")[0] == 0
    r = _sync(monkeypatch, tmp_path, capsys, repo, "--hold", "--apply")
    assert r[0] == 0, r[2]
    assert "KEEP held in the sidecar" in r[1]
    # The row is parked on purpose, in a sidecar, until REAPPLY.
    assert "feat/held" not in (repo / REG_REL).read_text(encoding="utf-8")
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 0, s[2]
    assert "LOST" not in s[2]


def test_a_row_lost_before_the_sync_stays_reported(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/gone")[0] == 0
    _git(repo, "checkout", "--", REG_REL)
    # A later sanctioned write carries the loss forward instead of forgetting it.
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/after")[0] == 0
    r = _sync(monkeypatch, tmp_path, capsys, repo, "--hold", "--apply")
    assert r[0] == 0, r[2]
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 1, s[2]
    assert "LOST " in s[2] and "feat/gone" in s[2]
    assert "feat/after" not in s[2].split("The rows:")[1].split("Recover:")[0]


def test_reapply_bringing_the_rows_back_clears_the_mark(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/reapply")[0] == 0
    r = _sync(monkeypatch, tmp_path, capsys, repo, "--hold", "--apply")
    assert r[0] == 0, r[2]
    keep = next((repo / "pmoves" / "data" / "register-sync").glob("*.keep.md"))
    assert _mark_rows(repo) == []
    r = _sync(monkeypatch, tmp_path, capsys, repo, "--reapply", str(keep), "--apply")
    assert r[0] == 0, (r[1], r[2])
    assert "feat/reapply" in (repo / REG_REL).read_text(encoding="utf-8")
    assert len(_mark_rows(repo)) == 1
    s = _status(monkeypatch, tmp_path, capsys, repo)
    assert s[0] == 0, s[2]
    assert "LOST" not in s[2]


def test_the_tools_never_raise_when_the_mark_cannot_be_written(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/x")[0] == 0
    # The mark is derived data: an unwritable mark must cost the report, never the row.
    (repo / "pmoves" / "data").chmod(0o500)
    try:
        r = _claim(monkeypatch, tmp_path, capsys, repo, "feat/y")
        assert r[0] == 0, r[2]
        assert "feat/y" in (repo / REG_REL).read_text(encoding="utf-8")
    finally:
        (repo / "pmoves" / "data").chmod(0o700)


def test_an_amend_after_the_revert_names_the_lost_rows_first(tmp_path, monkeypatch, capsys):
    repo = _make_repo(tmp_path)
    assert _claim(monkeypatch, tmp_path, capsys, repo, "feat/amended")[0] == 0
    _git(repo, "checkout", "--", REG_REL)
    r = _amend(monkeypatch, tmp_path, capsys, repo, "feat/amended", OTHER)
    # The amend is refused (its row is gone), and the loss is named BEFORE the
    # refusal: every sanctioned write road reports a lost row first.
    assert r[0] == 1, r[2]
    assert "LOST " in r[2] and "feat/amended" in r[2]
    assert r[2].index("LOST ") < r[2].index("register-append: refusing")
    # Refused, so nothing was written.
    assert (repo / REG_REL).read_bytes() == BASE.encode()
