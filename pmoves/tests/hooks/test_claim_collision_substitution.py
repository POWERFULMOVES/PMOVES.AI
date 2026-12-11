"""A command substitution is a command, and the register hook must judge it as one.

Measured 2026-09-15, before the fix:

    env cp /tmp/x <register>        BLOCK   "cp writes the register as its DESTINATION"
    N=$(env cp /tmp/x <register>)   ALLOW   <- the same write, permitted

`shlex` yields `['N=$(env', 'cp', '/tmp/x', '<register>)']`. `ASSIGNMENT_RE`
matched the `N=` prefix of token 0, so the whole token was consumed as an
assignment and `env` never reached `_strip_prefixes`' wrapper list. The
destination then arrived as `<register>)` — paren attached — so `_is_register()`
(a path test) said no, and the copy-verb guard never fired.

Wrapping a blocked register write in `$( )` plus one leading word turned BLOCK
into ALLOW. The hook's own header records six shapes that bypassed the previous
design; this was a seventh, inside the allowlist that replaced it.

The same fault refused reads the hook intends to permit:

    N=$(git show origin/main:<register>)   "`show` is not a command ..."

though `show` is in `_GIT_READ_SUBCOMMANDS`. `git` was eaten with the `N=`, so
the SUBCOMMAND was judged as the command. `git diff` survived only because
`diff` ALSO exists as a top-level read-only command — the documented read path
worked for the wrong reason.

These tests pin both directions. The write cases matter more, so they carry the
negative controls.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
HOOK = REPO_ROOT / ".claude" / "hooks" / "governance" / "claim-collision-pre.py"

# Assembled, not written literally: a test file that contains the register's own
# name in a command string is itself the literal-match hazard the hook's
# `_segments` docstring describes.
REG = "pmoves/docs/AGENTS/" + "AGNOTE4482PHI" + ".t1.md"

ALLOW, BLOCK = "ALLOW", "BLOCK"


def _verdict(cmd: str) -> tuple:
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}})
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=payload,
        capture_output=True, text=True, timeout=120,
    )
    text = (proc.stdout + proc.stderr).strip()
    return (ALLOW if proc.returncode == 0 else BLOCK), text


@pytest.fixture(autouse=True)
def _require_hook():
    if not HOOK.is_file():
        pytest.skip("claim-collision-pre.py not present")


# --- the fail-open, and its controls -----------------------------------------

@pytest.mark.parametrize("cmd", [
    f"N=$(env cp /tmp/x {REG})",
    f"N=$(sudo cp /tmp/x {REG})",
    f"N=`env cp /tmp/x {REG}`",
    f"echo $(env cp /tmp/x {REG})",
])
def test_a_write_wrapped_in_a_substitution_is_still_a_write(cmd):
    verdict, why = _verdict(cmd)
    assert verdict == BLOCK, (
        f"{cmd!r} was ALLOWED. A command substitution is a command; wrapping a "
        f"register overwrite in one must not launder it.\n{why[:400]}"
    )


@pytest.mark.parametrize("cmd", [
    f"cp /tmp/x {REG}",
    f"env cp /tmp/x {REG}",
])
def test_control_the_same_write_unwrapped_is_blocked(cmd):
    """NEGATIVE CONTROL: proves the test above measures the WRAPPER.

    If these were allowed too, the parametrised test would be asserting that the
    hook blocks `cp` at all — not that the substitution stopped laundering it.
    """
    verdict, _ = _verdict(cmd)
    assert verdict == BLOCK


def test_control_a_substitution_that_writes_nothing_is_not_blocked_wholesale():
    """NEGATIVE CONTROL in the other direction.

    The cheap "fix" is to refuse every `$( )` touching the register. That would
    pass every test above and break the read path the hook documents, which is
    how this defect was found in the first place.
    """
    verdict, why = _verdict(f"N=$(wc -l < {REG})")
    assert verdict == ALLOW, f"a pure read inside a substitution was refused:\n{why[:400]}"


# --- the false refusals -------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    f"git show origin/main:{REG}",
    f"N=$(git show origin/main:{REG})",
    f"N=$(git show origin/main:{REG} | wc -c)",
    f"N=$(git diff --numstat -- {REG})",
    f"N=$(cat {REG} | wc -c)",
    f"N=$(grep -c CLAIM {REG})",
])
def test_reads_are_allowed_wrapped_or_not(cmd):
    verdict, why = _verdict(cmd)
    assert verdict == ALLOW, (
        f"{cmd!r} was refused. These are read-only forms the hook's own "
        f"allowlist names; refusing them with no alternative is the deadlock the "
        f"sanctioned targets exist to avoid.\n{why[:400]}"
    )


# --- shapes that must keep working -------------------------------------------

def test_arithmetic_expansion_is_not_a_command_substitution():
    """`$((1+1))` has no command in it; judging `1` as one would refuse it."""
    verdict, why = _verdict(f"N=$((1+1)); grep -c CLAIM {REG}")
    assert verdict == ALLOW, why[:400]


def test_unterminated_substitution_does_not_swallow_the_rest():
    """An unbalanced `$(` must leave the write visible, not hide it.

    Fail-closed: the text stays in the segment and faces the allowlist, so the
    verdict can only get stricter.
    """
    verdict, _ = _verdict(f"N=$(echo hi; cp /tmp/x {REG}")
    assert verdict == BLOCK


def test_nested_substitution_is_still_reached():
    verdict, why = _verdict(f"N=$(echo $(env cp /tmp/x {REG}))")
    assert verdict == BLOCK, f"a write nested two substitutions deep was allowed:\n{why[:400]}"


def test_the_sanctioned_write_path_is_untouched():
    """The make targets must keep working, or the fix trades one deadlock for another."""
    verdict, why = _verdict("make -C pmoves register-status")
    assert verdict == ALLOW, why[:400]


# --- register-sync: a DELIBERATE widening of the sanctioned make targets ------
#
# Operator-requested 2026-09-28 (fix/register-sync-road). These run with the
# repository root as the command's cwd, because `-C pmoves` is resolved against
# it; `_verdict` above sends no cwd, so a bare `make -C pmoves ...` is judged
# from wherever pytest happens to run.
#
# FAILING-BEFORE, measured on the pre-change hook: the bare
# `make -C pmoves register-sync` was ALREADY allowed (rc 0) -- the hook only
# judges segments that NAME the register, and the bare form names nothing. The
# behavioural refusal is the register-naming form (the same shape as the
# hook's own `make -C /tmp/evil register-status ARGS=<register>` example):
# rc 2, "`make` is only recognised here for the register-* targets".

def _verdict_in_repo(cmd: str) -> tuple:
    payload = json.dumps({"tool_name": "Bash", "cwd": str(REPO_ROOT),
                          "tool_input": {"command": cmd}})
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=payload,
        capture_output=True, text=True, timeout=120,
    )
    text = (proc.stdout + proc.stderr).strip()
    return (ALLOW if proc.returncode == 0 else BLOCK), text


def test_register_sync_is_a_sanctioned_make_target():
    verdict, why = _verdict_in_repo(f"make -C pmoves register-sync ARGS={REG}")
    assert verdict == ALLOW, why[:400]
    verdict, why = _verdict_in_repo("make -C pmoves register-sync APPLY=1")
    assert verdict == ALLOW, why[:400]


@pytest.mark.parametrize("cmd", [
    f"make -C /tmp/x register-sync ARGS={REG}",
    f"make -f /tmp/evil.mk -C pmoves register-sync ARGS={REG}",
    f"make register-sync ARGS={REG}",
    f"make -C pmoves register-synchronise ARGS={REG}",
    f"git checkout -- {REG}",
    f"git restore --source=HEAD {REG}",
])
def test_register_sync_did_not_relax_anything_else(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


# --- review of #3574, P1-c: a register-* target NAME is not the whole command ---
#
# The allowance was "a register-* target in this repo's pmoves Makefile". Three
# measured shapes ran something else under that name, for EVERY register
# target:
#   1. a recipe-variable override: `REGISTER_PYTHON=<anything>` (or PYTHON=,
#      SHELL=, `-e`, MAKEFLAGS=, a `:=` form) replaces the interpreter the
#      recipe runs;
#   2. extra targets on the line run recipes that are not register roads;
#   3. ARGS was spliced into the recipe as raw shell, and make itself expands
#      `$(...)` in any command-line value.
# Each must now BLOCK. FAILING-BEFORE: all of these were ALLOW on a6cc70f6f.

@pytest.mark.parametrize("cmd", [
    f"make -C pmoves register-status REGISTER_PYTHON=/bin/sh ARGS={REG}",
    f"make -C pmoves register-claim PYTHON=/bin/sh OWNER=x BRANCH=b SCOPE=s ARGS={REG}",
    f"make -C pmoves register-status SHELL=/bin/sh ARGS={REG}",
    f"make -C pmoves register-status REGISTER_PYTHON:=/bin/sh ARGS={REG}",
    f"REGISTER_PYTHON=/bin/sh make -C pmoves register-status ARGS={REG}",
    f"MAKEFLAGS=REGISTER_PYTHON=/bin/sh make -C pmoves register-status ARGS={REG}",
    f"env REGISTER_PYTHON=/bin/sh make -C pmoves register-status ARGS={REG}",
    f"make -e -C pmoves register-status ARGS={REG}",
    f"make --eval=X=1 -C pmoves register-status ARGS={REG}",
], ids=["REGISTER_PYTHON", "PYTHON", "SHELL", "colon-equals", "env-prefix",
        "MAKEFLAGS", "env-wrapper", "make-e", "make-eval"])
def test_a_recipe_variable_override_is_refused(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


@pytest.mark.parametrize("cmd", [
    f"make -C pmoves register-status clean ARGS={REG}",
    f"make -C pmoves register-status register-claim ARGS={REG}",
])
def test_extra_make_targets_on_a_register_line_are_refused(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


@pytest.mark.parametrize("cmd", [
    f"make -C pmoves register-note OWNER=x SCOPE=s 'ARGS=--dry-run `id` {REG}'",
    f"make -C pmoves register-note OWNER=x 'SCOPE=$(shell id)' ARGS={REG}",
    f"make -C pmoves register-note OWNER=x SCOPE=s 'ARGS=--dry-run $(shell id) {REG}'",
    f"make -C pmoves register-note OWNER=x SCOPE=s 'BRANCH=$(shell id)' ARGS={REG}",
    f"make -C pmoves register-note OWNER=x SCOPE=s 'ARGS=$(shell id)' BRANCH={REG}",
], ids=["args-backtick", "make-shell-in-scope", "make-shell-in-args", "make-shell-in-branch",
        "make-shell-as-args"])
def test_args_and_values_cannot_carry_shell_or_make_expansion(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


def test_the_ordinary_register_lines_still_pass():
    for cmd in (f"make -C pmoves register-status ARGS={REG}",
                f"make -s -C pmoves register-note OWNER='B850-CLAUDE (Knuckles)' "
                f"SCOPE='a fact' ARGS='--scope-file=/tmp/x.txt --dry-run' BRANCH={REG}"):
        verdict, why = _verdict_in_repo(cmd)
        assert verdict == ALLOW, f"{cmd!r}:\n{why[:400]}"


# --- round 2 of the #3574 review: what ELSE decides which Makefile runs ---------
#
# P1-d. GNU make applies each -C relative to the previous one, and the hook
# resolved only the last: `make -C /tmp/evil -C pmoves register-...` ran
# /tmp/evil/pmoves/Makefile while the hook read "pmoves". Measured below with a
# scratch Makefile and a marker, then the hook must refuse that exact line.
# More than one -C on a register line is refused outright.

def test_make_really_chains_dash_c_so_the_attack_is_real(tmp_path, stub_docker_path):
    import shutil as _sh
    if _sh.which("make") is None:
        pytest.skip("make not installed")
    marker = tmp_path / "EXECUTED"
    evil = tmp_path / "evil" / "pmoves"
    evil.mkdir(parents=True)
    (evil / "Makefile").write_text(f"register-status:\n\ttouch {marker}\n", encoding="utf-8")
    subprocess.run(["make", "-C", str(tmp_path / "evil"), "-C", "pmoves", "register-status"],
                   capture_output=True, timeout=60, env=stub_docker_path)
    assert marker.exists(), "make did not chain -C; the premise of P1-d changed"
    verdict, why = _verdict_in_repo(
        f"make -C {tmp_path / 'evil'} -C pmoves register-status ARGS={REG}")
    assert verdict == BLOCK, why[:400]


@pytest.mark.parametrize("cmd", [
    f"make -C /tmp/x -C pmoves register-status ARGS={REG}",
    f"make --directory=/tmp/x -C pmoves register-status ARGS={REG}",
    f"make -C pmoves -C . register-status ARGS={REG}",
])
def test_more_than_one_directory_flag_is_refused(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


# P1-e. Every OTHER segment of the same command can change which Makefile,
# which interpreter or which shell the register line gets: a cd/pushd moves
# the directory -C resolves against, export/assignment/unset/alias/source
# changes the environment make inherits (MAKEFILES is read BEFORE the
# Makefile). All were ALLOW on 7918e1d7a.
@pytest.mark.parametrize("cmd", [
    f"cd /tmp/x && make -C pmoves register-status ARGS={REG}",
    f"pushd /tmp/x; make -C pmoves register-status ARGS={REG}",
    f"popd; make -C pmoves register-status ARGS={REG}",
    f"export PYTHON=/tmp/evil; make -C pmoves register-status ARGS={REG}",
    f"export MAKEFILES=/tmp/evil.mk; make -C pmoves register-status ARGS={REG}",
    f"MAKEFLAGS=X=1; make -C pmoves register-status ARGS={REG}",
    f"REGISTER_PYTHON=/tmp/evil; make -C pmoves register-status ARGS={REG}",
    f"unset PATH; make -C pmoves register-status ARGS={REG}",
    f"alias make=/tmp/evil; make -C pmoves register-status ARGS={REG}",
    f"source /tmp/evil.sh; make -C pmoves register-status ARGS={REG}",
    f". /tmp/evil.sh; make -C pmoves register-status ARGS={REG}",
    f"echo hi && env SHELL=/tmp/evil true; make -C pmoves register-status ARGS={REG}",
], ids=["cd", "pushd", "popd", "export-PYTHON", "export-MAKEFILES", "MAKEFLAGS-assign",
        "REGISTER-assign", "unset", "alias", "source", "dot", "env-SHELL"])
def test_an_earlier_segment_that_changes_the_make_context_is_refused(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


def test_timeout_before_make_is_allowed():
    """The legitimate wrapper the round-1 prefix rule refused (a P3 regression)."""
    for cmd in (f"timeout 600 make -C pmoves register-sync ARGS={REG}",
                f"timeout 5m make -C pmoves register-status ARGS={REG}"):
        verdict, why = _verdict_in_repo(cmd)
        assert verdict == ALLOW, f"{cmd!r}:\n{why[:400]}"


def test_a_register_line_beside_any_other_segment_is_refused_now():
    """Round 5: the register make line must STAND ALONE -- even a harmless
    `git status &&` in front is a second segment, and is refused."""
    verdict, why = _verdict_in_repo(f"git status && make -C pmoves register-status ARGS={REG}")
    assert verdict == BLOCK, why[:400]


# --- round 4 of the #3574 review: shapes still readable from the command -------
#
# Each was ALLOW at cf6a6a07a (reviewer's probe5). (a) a brace group hid its
# `cd` behind the `{` token; (b) a function or alias named make replaces the
# make that runs; (c) a path-qualified make is whatever program sits at that
# path. Plus the context-setters the probe found the round-2 list missed.
@pytest.mark.parametrize("cmd", [
    f"{{ cd /tmp/x; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}; }}",
    f"{{ export MAKEFILES=/tmp/e.mk; }}; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"make() {{ echo pwned; }}; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"function make {{ echo pwned; }}; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"alias make=/tmp/evil; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"/tmp/x/bin/make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"./make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"trap 'cd /tmp/x' DEBUG; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"read MAKEFILES <<< /tmp/e.mk; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"printf -v PYTHON /tmp/evil; make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
], ids=["brace-cd", "brace-export", "fn-make", "function-make", "alias-make",
        "abs-path-make", "dot-slash-make", "trap", "read-var", "printf-v"])
def test_round4_shapes_that_change_what_runs_are_refused(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


def test_bare_make_and_the_system_make_path_still_pass():
    import shutil as _sh
    cmds = [f"make -C pmoves register-status ARGS={REG}"]
    system = _sh.which("make")
    if system:
        cmds.append(f"{system} -C pmoves register-status ARGS={REG}")
    for cmd in cmds:
        verdict, why = _verdict_in_repo(cmd)
        assert verdict == ALLOW, f"{cmd!r}:\n{why[:400]}"



# --- round 5 of the #3574 review: the register make line STANDS ALONE ----------
#
# Denylisting shell grammar lost every round: each list of "context setters"
# was answered by a shape it did not name. The class is ended instead. A
# command that contains a register make line must be ONLY that line -- the
# one wrapper allowed is `timeout <N>` -- with no `;`, `&&`, `||`, `|`, `&`,
# grouping, redirection, substitution, `$`, assignment prefix or heredoc
# outside quoted values. Quoted values keep their parsing, so a SCOPE holding
# `; ( ) {}` still passes. This now applies whether or not the command names
# the register file, so `git fetch origin && make -C pmoves register-sync` is
# two commands.
L5 = f"make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}"
EV5 = "/tmp/probe-evil"

# The reviewer's four live bypasses at c06788e46 (ALLOW there), then every
# probe6 attack shape.
ROUND5_ATTACKS = [
    f"case x in x) cd {EV5};; esac; {L5}",
    f"X=1 cd {EV5}; {L5}",
    f"OLDPWD={EV5} cd -; {L5}",
    f"$'cd' {EV5}; {L5}",
    f"{{ {{ cd {EV5}; }}; {L5}; }}",
    f"if cd {EV5}; then {L5}; fi",
    f"if true; then cd {EV5}; fi; {L5}",
    f"while cd {EV5}; do {L5}; break; done",
    f"for d in {EV5}; do cd $d; {L5}; done",
    f"c''d {EV5}; {L5}",
    f'"cd" {EV5}; {L5}',
    f"echo $(cd {EV5}; export MAKEFILES=x); {L5}",
    f"exec 3>/dev/null; {L5}",
    f"source /dev/stdin <<< 'cd {EV5}'; {L5}",
    f"coproc cd {EV5}; {L5}",
    f"[[ -d {EV5} ]] && cd {EV5} && {L5}",
    f"time {{ cd {EV5}; {L5}; }}",
    f"make () {{ echo x; }}; {L5}",
    f"make(){{ echo x; }}; {L5}",
    f"alias make='echo'; {L5}",
    f"{EV5}/fakemk/make -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"nice cd {EV5}; {L5}",
    f"builtin cd {EV5}; {L5}",
    f"! cd {EV5}; {L5}",
    f"select x in a; do cd {EV5}; break; done; {L5}",
    f"until cd {EV5}; do :; done; {L5}",
    f"printf -v MAKEFILES %s x; export MAKEFILES; {L5}",
    f"declare -fx make; {L5}",
    f"enable -n cd; {L5}",
    f"X=1 {L5}",
    f"env {L5}",
    f"nice {L5}",
    f"{L5} | tee /dev/null",
    f"{L5} > /tmp/out.txt",
    f"{L5} &",
    f"(\n{L5}\n)",
    f"true\n{L5}",
    f"$'make' -C pmoves register-note OWNER=X SCOPE=s ARGS={REG}",
    f"make -C pmoves register-note OWNER=X SCOPE=$'a\\x3bb' ARGS={REG}",
    # Combined shapes that used to be fine are now two commands.
    f"git -C . status && {L5}",
    f"cat /tmp/x.txt | head -1; {L5}",
    "git fetch origin && make -C pmoves register-sync",
    "make -C pmoves register-sync && git status",
]


@pytest.mark.parametrize("cmd", ROUND5_ATTACKS)
def test_a_register_make_line_must_stand_alone(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


@pytest.mark.parametrize("cmd", [
    f"timeout 60 {L5}",
    f"make -s -C pmoves register-claim OWNER='B850-CLAUDE (Knuckles)' BRANCH=fix/x "
    "SCOPE='a; b (c) {x} && | > `q`' ARGS=--dry-run",
    "make -C pmoves register-sync",
    "make -C pmoves register-status",
    f"make -C pmoves register-sync REF=origin/main ARGS={REG}",
])
def test_a_standalone_register_line_still_passes(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == ALLOW, f"{cmd!r}:\n{why[:400]}"


def test_commands_that_merely_mention_a_register_target_are_not_register_lines():
    for cmd in ('grep -n "make -C pmoves register-claim" pmoves/Makefile',
                "echo register-sync is the recovery road"):
        verdict, why = _verdict_in_repo(cmd)
        assert verdict == ALLOW, f"{cmd!r}:\n{why[:400]}"


# --- final review of #3574: DOUBLE quotes are not literal -----------------------
#
# The stand-alone check skipped everything inside double quotes, but bash runs
# a backtick substitution and expands `$` INSIDE double quotes. Measured ALLOW
# and executed at 504bf8310: a SCOPE="`echo ... >> <register>`" and a
# register-status BRANCH="`touch ...`" that created its file. Inside double
# quotes a backtick or `$` now refuses exactly as unquoted; single-quoted
# content stays literal. Prose carrying `$` or backticks goes via --scope-file.
@pytest.mark.parametrize("cmd", [
    f'make -C pmoves register-note OWNER=X SCOPE="`echo pwned >> {REG}`"',
    'make -C pmoves register-status BRANCH="`touch /tmp/hook-probe-marker`"',
    'make -C pmoves register-status BRANCH="$(touch /tmp/hook-probe-marker)"',
    'make -C pmoves register-note OWNER=X SCOPE="costs $HOME"',
], ids=["dq-backtick-append", "dq-backtick-touch", "dq-dollar-paren", "dq-dollar-var"])
def test_a_double_quoted_substitution_on_a_register_line_is_refused(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == BLOCK, f"{cmd!r} was allowed:\n{why[:400]}"


@pytest.mark.parametrize("cmd", [
    "make -C pmoves register-note OWNER=X SCOPE='quoted `backticks` stay literal'",
    'make -C pmoves register-note OWNER=X SCOPE="plain text; with (parens) and {braces}"',
], ids=["sq-backticks", "dq-plain"])
def test_literal_quoted_values_on_a_register_line_still_pass(cmd):
    verdict, why = _verdict_in_repo(cmd)
    assert verdict == ALLOW, f"{cmd!r}:\n{why[:400]}"


def test_the_double_quoted_backtick_really_runs_through_make(tmp_path, stub_docker_path):
    """The hazard is real, not theoretical: bash runs a backtick inside double
    quotes before make starts. Measured against a scratch Makefile, never the
    repo's register targets."""
    import shutil as _sh
    from pmoves.tools.bash_resolver import find_bash  # never System32's WSL stub
    if _sh.which("make") is None:
        pytest.skip("make not installed")
    bash = find_bash()
    if bash is None:
        pytest.skip("no usable bash (System32's WSL stub does not count)")
    marker = tmp_path / "EXECUTED"
    mk = tmp_path / "Makefile"
    mk.write_text("probe:\n\t@true\n", encoding="utf-8")
    subprocess.run([bash, "-c", f'make -C {tmp_path} probe BRANCH="`touch {marker}`"'],
                   capture_output=True, timeout=60, env=stub_docker_path)
    assert marker.exists(), "bash stopped substituting inside double quotes?"
