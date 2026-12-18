"""pm-skills-project.sh — every harness sees every skill, and a failure is loud.

The contract these tests hold:

* the function ALWAYS returns 0 (fail-open: a failed projection costs the other
  harnesses their skills for the session, not the launch);
* the CLI is called once per source, the PMOVES-skills catalog
  (the CLI gets the catalog root `skills/PMOVES-skills`; the fingerprint
  reads its `skills/` tree) first and the local `.claude/skills` second,
  each with one `-a` per harness from the pinned list, `--copy`, telemetry
  disabled; a checkout without the catalog projects `.claude/skills` alone;
* the stamp is a content fingerprint of both sources: an unchanged tree
  skips the call; an edited, added or DELETED skill, or FORCE=1, runs it again,
  and a deleted skill loses the copies this script projected (kilo review on
  #3351: an mtime stamp never sees a deletion); a failing CLI leaves no stamp
  and produces a WARN line;
* the harness list matches `pmoves/tools/skills_parity.py` when that tool is
  present, so the projector and the parity check cannot drift apart.

Hermetic: PM_SKILLS_CLI points at a stub that records its argv and can be told
to fail; PATH carries only the directory bash lives in (coreutils for the
fragment, bash for the stub's shebang) and never node or npx. Measured
2026-10-11: an empty PATH passes on Git Bash, which prepends /usr/bin on its
own, and fails on the Linux runner, where `#!/usr/bin/env bash` and `find`
then resolve nothing.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from pmoves.tools.bash_resolver import find_bash

REPO_ROOT = Path(__file__).resolve().parents[2]
FRAGMENT = REPO_ROOT / "pmoves" / "scripts" / "pm-skills-project.sh"
PARITY = REPO_ROOT / "pmoves" / "tools" / "skills_parity.py"

PROBE = (
    '. "$1"; pm_skills_project "$2" "${3:-0}"; rc=$?; '
    'printf "rc=%s\\nOK=%s\\nLINE=%s\\n" "$rc" "$PM_SKILLS_OK" "$PM_SKILLS_LINE"'
)


def _stub(tmp_path: Path, fail: bool = False) -> Path:
    stub = tmp_path / "stub-cli"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$@" "--CALL--" >> "$STUB_ARGV"\n'
        'printf "%s\\n" "$PWD" > "$STUB_CWD"\n'
        'printf "%s|%s\\n" "${DISABLE_TELEMETRY:-}" "${DO_NOT_TRACK:-}" > "$STUB_ENV"\n'
        + ("exit 1\n" if fail else "exit 0\n"),
        encoding="utf-8",
    )
    stub.chmod(0o755)
    return stub


def _calls(tmp_path: Path) -> list[list[str]]:
    """Each CLI invocation's argv, in call order."""
    calls: list[list[str]] = [[]]
    for line in (tmp_path / "argv").read_text(encoding="utf-8").splitlines():
        if line == "--CALL--":
            calls.append([])
        else:
            calls[-1].append(line)
    return [c for c in calls if c]


def _git_env() -> dict[str, str]:
    """os.environ without the variables that aim git at another repository."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    return env


def _catalog(root: Path, *names: str) -> None:
    for name in names:
        d = root / "skills" / "PMOVES-skills" / "skills" / "github" / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("x", encoding="utf-8")


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".claude" / "skills" / "alpha").mkdir(parents=True)
    (root / ".claude" / "skills" / "alpha" / "SKILL.md").write_text("x", encoding="utf-8")
    (root / ".claude" / "skills" / "beta").mkdir()
    (root / ".claude" / "skills" / "beta" / "SKILL.md").write_text("x", encoding="utf-8")
    return root


def _run(
    tmp_path: Path,
    root: Path,
    stub: Path | None,
    force: str = "0",
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    bash = find_bash()
    if not bash:
        pytest.skip("no bash on this host")
    env = {
        "PATH": os.pathsep.join([str(tmp_path / "empty-path"), str(Path(bash).parent)]),
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "STUB_ARGV": str(tmp_path / "argv"),
        "STUB_CWD": str(tmp_path / "cwd"),
        "STUB_ENV": str(tmp_path / "envrec"),
    }
    if stub is not None:
        env["PM_SKILLS_CLI"] = str(stub)
    env.update(extra_env or {})
    (tmp_path / "empty-path").mkdir(exist_ok=True)
    proc = subprocess.run(
        [bash, "-c", PROBE, "probe", str(FRAGMENT), str(root), force],
        env=env, capture_output=True, text=True, check=False,
    )
    assert proc.stderr == "", f"fragment wrote to stderr itself: {proc.stderr!r}"
    out: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        key, _, value = line.partition("=")
        out[key] = value
    return out


def test_projects_with_one_agent_flag_per_harness_and_no_telemetry(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    out = _run(tmp_path, root, _stub(tmp_path))
    assert out["rc"] == "0"
    assert out["OK"] == "1", out["LINE"]
    assert out["LINE"].startswith("skills=projected (2 skills from .claude/skills"), out["LINE"]
    calls = _calls(tmp_path)
    assert len(calls) == 1, "no catalog in this checkout: one call, for .claude/skills"
    argv = calls[0]
    assert argv[:2] == ["add", "./.claude/skills"]
    assert "--copy" in argv and "-y" in argv
    agents = [argv[i + 1] for i, a in enumerate(argv) if a == "-a"]
    assert agents == ["codex", "opencode", "kimi-code-cli", "kilo", "crush", "hermes-agent"]
    assert (tmp_path / "cwd").read_text(encoding="utf-8").strip().replace("\\", "/").endswith("/repo")
    assert (tmp_path / "envrec").read_text(encoding="utf-8").strip() == "1|1"
    assert (root / ".agents" / ".pmoves-skills-stamp").is_file()


def test_unchanged_tree_skips_and_edit_or_force_reruns(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    stamp = root / ".agents" / ".pmoves-skills-stamp"
    assert stamp.read_text(encoding="utf-8").splitlines()[1:] == ["alpha", "beta"], "stamp lists the projected names"
    (tmp_path / "argv").unlink()
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "2", out["LINE"]
    assert not (tmp_path / "argv").exists(), "an unchanged tree must not call the CLI"
    # FORCE runs regardless of the stamp
    assert _run(tmp_path, root, stub, force="1")["OK"] == "1"
    # an edited source file runs again, even with its mtime pushed into the past
    (tmp_path / "argv").unlink()
    skill = root / ".claude" / "skills" / "beta" / "SKILL.md"
    skill.write_text("changed", encoding="utf-8")
    past = time.time() - 3600
    os.utime(skill, (past, past))
    assert _run(tmp_path, root, stub)["OK"] == "1"
    assert (tmp_path / "argv").exists()
    # a new skill runs again too
    (tmp_path / "argv").unlink()
    (root / ".claude" / "skills" / "gamma").mkdir()
    (root / ".claude" / "skills" / "gamma" / "SKILL.md").write_text("x", encoding="utf-8")
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1" and out["LINE"].startswith("skills=projected (3 skills"), out["LINE"]


def test_catalog_is_projected_first_and_names_are_merged(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _catalog(root, "github-auth", "beta")  # beta also lives in .claude/skills
    stub = _stub(tmp_path)
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert out["LINE"].startswith(
        "skills=projected (3 skills from skills/PMOVES-skills/skills + .claude/skills"
    ), out["LINE"]
    calls = _calls(tmp_path)
    assert [c[:2] for c in calls] == [
        ["add", "./skills/PMOVES-skills"],
        ["add", "./.claude/skills"],
    ], "catalog first, so a repo copy of the same name wins"
    for argv in calls:
        assert [argv[i + 1] for i, a in enumerate(argv) if a == "-a"] == [
            "codex", "opencode", "kimi-code-cli", "kilo", "crush", "hermes-agent",
        ]
    stamp = root / ".agents" / ".pmoves-skills-stamp"
    assert stamp.read_text(encoding="utf-8").splitlines()[1:] == ["alpha", "beta", "github-auth"]
    # a change in the catalog alone re-runs the projection
    (tmp_path / "argv").unlink()
    assert _run(tmp_path, root, stub)["OK"] == "2"
    _catalog(root, "github-issues")
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1" and "4 skills" in out["LINE"], out["LINE"]


def test_catalog_alone_is_enough(tmp_path: Path) -> None:
    root = tmp_path / "catalog-only"
    _catalog(root, "github-auth")
    out = _run(tmp_path, root, _stub(tmp_path))
    assert out["OK"] == "1", out["LINE"]
    assert [c[:2] for c in _calls(tmp_path)] == [["add", "./skills/PMOVES-skills"]]


def test_npx_fallback_is_pinned() -> None:
    text = FRAGMENT.read_text(encoding="utf-8")
    assert "npx -y skills)" not in text, "an unpinned npx runs whatever npm serves that day"
    assert re.search(r'npx -y "\$\{PM_SKILLS_NPX:-skills@\d+\.\d+\.\d+\}"', text)


def test_deleted_skill_reruns_and_removes_only_its_own_projected_copies(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    # simulate what the real CLI leaves behind: a copy per harness dir, plus
    # content this script never projected and must not touch
    for rel in (".agents/skills", ".kilocode/skills", ".crush/skills", ".hermes/skills"):
        for name in ("alpha", "beta"):
            (root / rel / name).mkdir(parents=True)
            (root / rel / name / "SKILL.md").write_text("copy", encoding="utf-8")
    (root / ".kilocode" / "skills" / "kilocode-native").mkdir()
    (root / ".kilocode" / "skills" / "kilocode-native" / "SKILL.md").write_text("kilo's own", encoding="utf-8")
    (root / ".agents" / "skills" / "beta-unrelated").mkdir()

    shutil.rmtree(root / ".claude" / "skills" / "beta")
    (tmp_path / "argv").unlink()
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert (tmp_path / "argv").exists(), "a deletion must re-run the CLI"
    assert out["LINE"] == (
        "skills=projected (1 skills from .claude/skills -> codex, opencode, kimi-code-cli, kilo, crush, hermes-agent; 4 stale copies removed)"
    ), out["LINE"]
    for rel in (".agents/skills", ".kilocode/skills", ".crush/skills", ".hermes/skills"):
        assert not (root / rel / "beta").exists(), rel
        assert (root / rel / "alpha").is_dir(), rel
    assert (root / ".kilocode" / "skills" / "kilocode-native" / "SKILL.md").is_file()
    assert (root / ".agents" / "skills" / "beta-unrelated").is_dir()
    stamp = root / ".agents" / ".pmoves-skills-stamp"
    assert stamp.read_text(encoding="utf-8").splitlines()[1:] == ["alpha"]
    # and the tree is fresh again afterwards
    (tmp_path / "argv").unlink()
    assert _run(tmp_path, root, stub)["OK"] == "2"


def test_catalog_only_skills_reach_claude_without_overwriting_its_own(tmp_path: Path) -> None:
    """CodeRabbit on #3594: Claude Code is not a projection target, so a skill
    that lives only in the catalog never reached it."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor", "beta")
    stub = _stub(tmp_path)
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert "; 1 catalog-only to claude-code" in out["LINE"], out["LINE"]
    claude = root / ".claude" / "skills"
    assert (claude / "pr-monitor" / "SKILL.md").read_text(encoding="utf-8") == "x"
    assert (claude / "beta" / "SKILL.md").read_text(encoding="utf-8") == "x", "the repo's own beta stays"
    owned = root / ".agents" / ".pmoves-skills-claude-owned"
    assert owned.read_text(encoding="utf-8").splitlines() == ["pr-monitor"]
    # the copy is catalog content: it does not change the .claude/skills fingerprint
    (tmp_path / "argv").unlink()
    assert _run(tmp_path, root, stub)["OK"] == "2"
    # a catalog edit refreshes the copy
    cat_skill = root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor" / "SKILL.md"
    cat_skill.write_text("v2", encoding="utf-8")
    assert _run(tmp_path, root, stub)["OK"] == "1"
    assert (claude / "pr-monitor" / "SKILL.md").read_text(encoding="utf-8") == "v2"
    # and a skill the catalog drops leaves .claude/skills too
    shutil.rmtree(cat_skill.parent)
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert not (claude / "pr-monitor").exists()
    assert (claude / "alpha").is_dir() and (claude / "beta").is_dir()
    assert not owned.exists()


def test_catalog_edit_reaches_every_harness_through_the_claude_copy(tmp_path: Path) -> None:
    """Codex on #3594: the CLI projects .claude/skills after the catalog, so a
    Claude copy refreshed only afterwards overwrote the new catalog content in
    every harness dir. The stub here copies like the real CLI does."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor")
    stub = tmp_path / "copying-cli"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'src="$2"; [ "$src" = ./skills/PMOVES-skills ] && src=./skills/PMOVES-skills/skills/github\n'
        'mkdir -p .agents/skills\n'
        'for d in "$src"/*/; do d="${d%/}"; rm -rf ".agents/skills/${d##*/}"; cp -R "$d" ".agents/skills/${d##*/}"; done\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    projected = root / ".agents" / "skills" / "pr-monitor" / "SKILL.md"
    assert projected.read_text(encoding="utf-8") == "x"
    cat_skill = root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor" / "SKILL.md"
    cat_skill.write_text("v2", encoding="utf-8")
    assert _run(tmp_path, root, stub)["OK"] == "1"
    assert projected.read_text(encoding="utf-8") == "v2", "stale Claude copy overwrote the catalog projection"
    assert (root / ".claude" / "skills" / "pr-monitor" / "SKILL.md").read_text(encoding="utf-8") == "v2"
    assert _run(tmp_path, root, stub)["OK"] == "2"


def test_a_failed_cli_after_a_claude_refresh_does_not_leave_the_old_stamp_fresh(tmp_path: Path) -> None:
    """Codex on #3594: the Claude copies change before the CLI runs, so a CLI
    failure must not leave the previous fingerprint eligible for skills=fresh
    once the catalog goes back to the content it had."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor")
    ok = _stub(tmp_path)
    assert _run(tmp_path, root, ok)["OK"] == "1"
    claude = root / ".claude" / "skills" / "pr-monitor" / "SKILL.md"
    assert claude.read_text(encoding="utf-8") == "x"
    cat_skill = root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor" / "SKILL.md"
    cat_skill.write_text("v2", encoding="utf-8")
    failing = tmp_path / "failing-cli"
    failing.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
    failing.chmod(0o755)
    assert _run(tmp_path, root, failing)["OK"] != "1"
    assert claude.read_text(encoding="utf-8") == "v2"
    cat_skill.write_text("x", encoding="utf-8")
    out = _run(tmp_path, root, ok)
    assert out["OK"] == "1", f"old stamp reused after a failed projection: {out['LINE']}"
    assert claude.read_text(encoding="utf-8") == "x"


def test_a_shared_ignore_line_stays_while_another_worktree_owns_the_copy(tmp_path: Path) -> None:
    """Codex on #3594: linked worktrees share .git/info/exclude, so dropping a
    skill in one must not expose the other's generated Claude copy."""
    bash = find_bash()
    git = shutil.which("git", path=str(Path(bash).parent)) if bash else None
    if not git:
        pytest.skip("git must share a directory with bash for the hermetic PATH")
    genv = _git_env()
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    root = _repo(tmp_path)
    subprocess.run([git, "init", "-q", str(root)], check=True, env=genv)
    (root / "README").write_text("x", encoding="utf-8")
    subprocess.run([git, "-C", str(root), "add", "README"], check=True, env=genv)
    subprocess.run([git, *ident, "-C", str(root), "commit", "-q", "-m", "init"], check=True, env=genv)
    other = tmp_path / "other"
    subprocess.run([git, "-C", str(root), "worktree", "add", "-q", str(other)], check=True, env=genv)
    stub = _stub(tmp_path)
    for tree in (root, other):
        _catalog(tree, "pr-monitor")
        assert _run(tmp_path, tree, stub)["OK"] == "1"
    exclude = root / ".git" / "info" / "exclude"
    line = "/.claude/skills/pr-monitor/"
    assert line in exclude.read_text(encoding="utf-8").splitlines()
    shutil.rmtree(root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor")
    _run(tmp_path, root, stub)
    assert not (root / ".claude" / "skills" / "pr-monitor").exists()
    assert line in exclude.read_text(encoding="utf-8").splitlines(), "the other worktree's copy lost its ignore line"
    shutil.rmtree(other / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor")
    _run(tmp_path, other, stub)
    assert line not in exclude.read_text(encoding="utf-8").splitlines(), "the last owner takes the line out"


def test_a_withdrawn_claude_copy_goes_even_without_an_installer(tmp_path: Path) -> None:
    """CodeRabbit on #3594: Claude Code reads .claude/skills directly, so a
    withdrawn catalog skill must leave it even when no CLI can be found."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor", "pr-review")
    assert _run(tmp_path, root, _stub(tmp_path))["OK"] == "1"
    copy = root / ".claude" / "skills" / "pr-monitor"
    assert copy.is_dir()
    shutil.rmtree(root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor")
    out = _run(tmp_path, root, None)
    assert "NO-CLI" in out["LINE"] and out["OK"] == "0", out["LINE"]
    assert not copy.exists(), "withdrawn instructions stayed in Claude Code"
    assert (root / ".claude" / "skills" / "pr-review").is_dir()


def test_tracked_native_skills_survive_a_catalog_rollback(tmp_path: Path) -> None:
    """CodeRabbit on #3594: rolling the pin back to a catalog without
    kilocode-agent-trails must not delete Kilo's own tracked copy."""
    bash = find_bash()
    git = shutil.which("git", path=str(Path(bash).parent)) if bash else None
    if not git:
        pytest.skip("git must share a directory with bash for the hermetic PATH")
    root = _repo(tmp_path)
    native = root / ".kilocode" / "skills" / "kilocode-agent-trails"
    native.mkdir(parents=True)
    (native / "SKILL.md").write_text("kilo's own", encoding="utf-8")
    genv = _git_env()
    subprocess.run([git, "init", "-q", str(root)], check=True, env=genv)
    subprocess.run([git, "-C", str(root), "add", ".kilocode"], check=True, env=genv)
    _catalog(root, "kilocode-agent-trails")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    exclude = root / ".git" / "info" / "exclude"
    line = "/.claude/skills/kilocode-agent-trails/"
    assert line in exclude.read_text(encoding="utf-8").splitlines(), "the Claude copy is ignored in this clone"
    # Codex on #3594: the generated line can be the file's only line, and
    # removing it must still empty the file
    exclude.write_text(line + "\n", encoding="utf-8")
    # what the real CLI leaves: an untracked projection of the same name elsewhere
    copy = root / ".agents" / "skills" / "kilocode-agent-trails"
    copy.mkdir(parents=True)
    (copy / "SKILL.md").write_text("copy", encoding="utf-8")
    # roll the pin back: the catalog no longer has the skill
    shutil.rmtree(root / "skills" / "PMOVES-skills" / "skills" / "github" / "kilocode-agent-trails")
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert (native / "SKILL.md").read_text(encoding="utf-8") == "kilo's own", "tracked native skill deleted"
    assert not copy.exists(), "the untracked projection is still swept"
    assert line not in exclude.read_text(encoding="utf-8").splitlines(), (
        "a path the projector no longer owns must not stay ignored (CodeRabbit on #3594)"
    )

    # CodeRabbit on #3594: an inherited GIT_DIR or GIT_INDEX_FILE must not
    # aim the tracked check at another repository. Put the skill back, then
    # roll back again with both pointing elsewhere.
    _catalog(root, "kilocode-agent-trails")
    assert _run(tmp_path, root, stub)["OK"] == "1"
    other = tmp_path / "other-repo"
    subprocess.run([git, "init", "-q", str(other)], check=True, env=genv)
    shutil.rmtree(root / "skills" / "PMOVES-skills" / "skills" / "github" / "kilocode-agent-trails")
    elsewhere = {"GIT_DIR": str(other / ".git"), "GIT_INDEX_FILE": str(other / ".git" / "index")}
    assert _run(tmp_path, root, stub, extra_env=elsewhere)["OK"] == "1"
    assert (native / "SKILL.md").read_text(encoding="utf-8") == "kilo's own", "GIT_DIR aimed the check elsewhere"


def test_a_claude_copy_the_repo_starts_tracking_becomes_local_source(tmp_path: Path) -> None:
    """CodeRabbit on #3594: once the repo tracks a former copy under
    .claude/skills, it is the repo's own skill, so it stays a projected name
    even after the catalog drops it."""
    bash = find_bash()
    git = shutil.which("git", path=str(Path(bash).parent)) if bash else None
    if not git:
        pytest.skip("git must share a directory with bash for the hermetic PATH")
    root = _repo(tmp_path)
    genv = _git_env()
    subprocess.run([git, "init", "-q", str(root)], check=True, env=genv)
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    subprocess.run([git, "-C", str(root), "add", "-f", ".claude/skills/pr-monitor"], check=True, env=genv)
    shutil.rmtree(root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor")
    copy = root / ".agents" / "skills" / "pr-monitor"
    copy.mkdir(parents=True)
    (copy / "SKILL.md").write_text("copy", encoding="utf-8")
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert (root / ".claude" / "skills" / "pr-monitor" / "SKILL.md").is_file()
    assert copy.is_dir(), "a now-native skill lost its harness copies"
    stamp = root / ".agents" / ".pmoves-skills-stamp"
    assert "pr-monitor" in stamp.read_text(encoding="utf-8").splitlines()[1:]
    assert not (root / ".agents" / ".pmoves-skills-claude-owned").exists()


def test_catalog_only_checkout_drops_claude_copies_when_the_catalog_empties(tmp_path: Path) -> None:
    """CodeRabbit on #3594: with nothing left to project, the early return
    used to skip the cleanup and keep the copy forever."""
    root = tmp_path / "catalog-only"
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    copy = root / ".claude" / "skills" / "pr-monitor"
    assert copy.is_dir()
    shutil.rmtree(root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor")
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "3", out["LINE"]
    assert not copy.exists()
    assert not (root / ".agents" / ".pmoves-skills-claude-owned").exists()
    # CodeRabbit on #3594: the same catalog coming back must not read as fresh
    _catalog(root, "pr-monitor")
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert copy.is_dir(), "the returning skill never reached Claude"


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_a_stale_copy_that_will_not_go_is_loud_and_retried(tmp_path: Path) -> None:
    """CodeRabbit on #3594: a failed harness removal must keep its name and
    leave the stamp unfresh, so the sweep tries again."""
    root = _repo(tmp_path)
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    crush = root / ".crush" / "skills"
    (crush / "beta").mkdir(parents=True)
    (crush / "beta" / "SKILL.md").write_text("copy", encoding="utf-8")
    shutil.rmtree(root / ".claude" / "skills" / "beta")
    crush.chmod(0o555)
    try:
        out = _run(tmp_path, root, stub)
    finally:
        crush.chmod(0o755)
    assert "WARN: stale copies not removed (beta)" in out["LINE"], out["LINE"]
    stamp = (root / ".agents" / ".pmoves-skills-stamp").read_text(encoding="utf-8").splitlines()
    assert stamp[0] == "incomplete" and "beta" in stamp[1:]
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1" and "1 stale copies removed" in out["LINE"], out["LINE"]
    assert not (crush / "beta").exists()


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_a_stamp_that_cannot_be_invalidated_leaves_the_copies_alone(tmp_path: Path) -> None:
    """CodeRabbit on #3594: if the stamp cannot go "incomplete", nothing is
    copied, so a later fresh check cannot hide a half-done refresh."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    claude = root / ".claude" / "skills" / "pr-monitor" / "SKILL.md"
    (root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor" / "SKILL.md").write_text(
        "v2", encoding="utf-8"
    )
    agents = root / ".agents"
    agents.chmod(0o555)
    try:
        out = _run(tmp_path, root, stub)
    finally:
        agents.chmod(0o755)
    assert out["OK"] != "1" and "NOT-PROJECTED" in out["LINE"], out["LINE"]
    assert claude.read_text(encoding="utf-8") == "x", "copies changed without an invalidated stamp"
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert claude.read_text(encoding="utf-8") == "v2"


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_a_queued_ignore_removal_is_dropped_when_the_skill_returns(tmp_path: Path) -> None:
    """CodeRabbit on #3594: a pending ignore-line removal must not strip the
    line from a copy the projector owns again."""
    bash = find_bash()
    git = shutil.which("git", path=str(Path(bash).parent)) if bash else None
    if not git:
        pytest.skip("git must share a directory with bash for the hermetic PATH")
    root = _repo(tmp_path)
    subprocess.run([git, "init", "-q", str(root)], check=True, env=_git_env())
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    exclude = root / ".git" / "info" / "exclude"
    line = "/.claude/skills/pr-monitor/"
    assert line in exclude.read_text(encoding="utf-8").splitlines()
    cat = root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor"
    saved = tmp_path / "saved-pr-monitor"
    shutil.move(str(cat), str(saved))
    info = exclude.parent
    info.chmod(0o555)
    try:
        _run(tmp_path, root, stub)
        pending = root / ".agents" / ".pmoves-skills-claude-unexclude"
        assert "pr-monitor" in pending.read_text(encoding="utf-8").splitlines()
        shutil.move(str(saved), str(cat))
        out = _run(tmp_path, root, stub)
        assert out["OK"] == "0", "a queued cleanup that cannot run is not a success (CodeRabbit on #3594)"
    finally:
        info.chmod(0o755)
    assert (root / ".claude" / "skills" / "pr-monitor").is_dir()
    _run(tmp_path, root, stub)
    assert line in exclude.read_text(encoding="utf-8").splitlines(), "ignore line stripped from an owned copy"
    assert not (root / ".agents" / ".pmoves-skills-claude-unexclude").exists()


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_an_old_claude_copy_that_will_not_go_never_reaches_the_harnesses(tmp_path: Path) -> None:
    """CodeRabbit on #3594: the CLI reads .claude/skills after the catalog, so
    an old copy that could not be refreshed would replace the new version in
    every harness. That launch skips the CLI and the next one retries."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    calls = len(_calls(tmp_path))
    (root / "skills" / "PMOVES-skills" / "skills" / "github" / "pr-monitor" / "SKILL.md").write_text(
        "v2", encoding="utf-8"
    )
    copy = root / ".claude" / "skills" / "pr-monitor"
    copy.chmod(0o555)
    try:
        out = _run(tmp_path, root, stub)
    finally:
        copy.chmod(0o755)
    assert out["OK"] != "1" and "NOT-PROJECTED" in out["LINE"], out["LINE"]
    assert len(_calls(tmp_path)) == calls, "the CLI ran with a stale Claude copy in place"
    stamp = (root / ".agents" / ".pmoves-skills-stamp").read_text(encoding="utf-8").splitlines()
    assert stamp[0] == "incomplete"
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert (copy / "SKILL.md").read_text(encoding="utf-8") == "v2"


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_an_ignore_line_that_cannot_be_written_is_retried(tmp_path: Path) -> None:
    """CodeRabbit on #3594: a Claude copy whose clone-local ignore line could
    not be written is not done, so the next launch must not be fresh."""
    bash = find_bash()
    git = shutil.which("git", path=str(Path(bash).parent)) if bash else None
    if not git:
        pytest.skip("git must share a directory with bash for the hermetic PATH")
    root = _repo(tmp_path)
    subprocess.run([git, "init", "-q", str(root)], check=True, env=_git_env())
    exclude = root / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text("", encoding="utf-8")
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    exclude.chmod(0o444)
    try:
        out = _run(tmp_path, root, stub)
    finally:
        exclude.chmod(0o644)
    assert "claude-code copies incomplete" in out["LINE"], out["LINE"]
    stamp = (root / ".agents" / ".pmoves-skills-stamp").read_text(encoding="utf-8").splitlines()
    assert stamp[0] == "incomplete"
    out = _run(tmp_path, root, stub)
    assert out["OK"] == "1", out["LINE"]
    assert "/.claude/skills/pr-monitor/" in exclude.read_text(encoding="utf-8").splitlines()


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_an_unreadable_ledger_leaves_the_copies_and_ledger_alone(tmp_path: Path) -> None:
    """CodeRabbit on #3594: an unreadable ledger must not turn generated
    copies into local source or delete the ledger."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    assert _run(tmp_path, root, stub)["OK"] == "1"
    ledger = root / ".agents" / ".pmoves-skills-claude-owned"
    ledger.chmod(0o000)
    try:
        out = _run(tmp_path, root, stub, force="1")
    finally:
        ledger.chmod(0o644)
    assert out["OK"] == "0" and "NOT-PROJECTED" in out["LINE"], out["LINE"]
    assert ledger.read_text(encoding="utf-8").split() == ["pr-monitor"]
    assert (root / ".claude" / "skills" / "pr-monitor" / "SKILL.md").exists()


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs directory permissions that root ignores",
)
def test_failed_claude_copy_is_loud_and_retried(tmp_path: Path) -> None:
    """CodeRabbit on #3594: a Claude copy that fails must not be stamped as done."""
    root = _repo(tmp_path)
    _catalog(root, "pr-monitor")
    stub = _stub(tmp_path)
    claude = root / ".claude" / "skills"
    claude.chmod(0o555)
    try:
        out = _run(tmp_path, root, stub)
    finally:
        claude.chmod(0o755)
    assert out["OK"] == "0", "an incomplete projection is not a success (CodeRabbit on #3594)"
    assert out["LINE"].startswith("WARN: skills=incomplete ("), out["LINE"]
    assert "WARN: claude-code copies incomplete" in out["LINE"], out["LINE"]
    stamp = (root / ".agents" / ".pmoves-skills-stamp").read_text(encoding="utf-8").splitlines()
    assert stamp[0] == "incomplete", "a failed copy must stay retryable"
    out = _run(tmp_path, root, stub)
    assert "1 catalog-only to claude-code" in out["LINE"], out["LINE"]
    assert (claude / "pr-monitor" / "SKILL.md").is_file()


def test_failed_cli_is_loud_fail_open_and_leaves_no_stamp(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    out = _run(tmp_path, root, _stub(tmp_path, fail=True))
    assert out["rc"] == "0", "a failed projection must never cost the launch"
    assert out["OK"] == "0"
    assert out["LINE"].startswith("WARN: skills=FAILED"), out["LINE"]
    assert not (root / ".agents" / ".pmoves-skills-stamp").exists()


def test_no_cli_is_loud_and_names_the_build_route(tmp_path: Path) -> None:
    bash = find_bash()
    if bash and any(shutil.which(t, path=str(Path(bash).parent)) for t in ("node", "npx")):
        pytest.skip("node/npx share a directory with bash here; the NO-CLI branch cannot be isolated")
    root = _repo(tmp_path)
    out = _run(tmp_path, root, None)  # no PM_SKILLS_CLI, empty PATH, no built fork
    assert out["rc"] == "0"
    assert out["OK"] == "0"
    assert out["LINE"].startswith("WARN: skills=NO-CLI"), out["LINE"]
    assert "pnpm -C skills/PMOVES-skills" in out["LINE"]


def test_missing_source_dir_is_a_skip(tmp_path: Path) -> None:
    root = tmp_path / "bare"
    root.mkdir()
    out = _run(tmp_path, root, _stub(tmp_path))
    assert out["rc"] == "0" and out["OK"] == "3", "nothing to project is not a failure"
    assert out["LINE"].startswith("skills=SKIP")


def test_harness_list_matches_skills_parity_when_present() -> None:
    text = FRAGMENT.read_text(encoding="utf-8")
    m = re.search(r'^PM_SKILLS_AGENTS="([^"]+)"', text, re.M)
    assert m, "PM_SKILLS_AGENTS not found"
    projected = set(m.group(1).split())
    if not PARITY.is_file():
        pytest.skip("skills_parity.py not in this checkout (lands with #3347)")
    pinned = set(re.findall(r'^\s+"([a-z0-9-]+)":\s+"\.[a-z]+/skills"', PARITY.read_text(encoding="utf-8"), re.M))
    assert pinned - {"claude-code"} == projected, (
        "pm-skills-project.sh PM_SKILLS_AGENTS drifted from skills_parity.py PINNED_DIRS"
    )
