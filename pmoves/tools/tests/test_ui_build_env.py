"""Tests for ``pmoves/tools/ui_build_env.py`` — the pmoves-ui build-arg gate.

The gate is the fix for a measured defect: pmoves-ui's ``NEXT_PUBLIC_*`` values
are inlined at build time, and the compose expression that supplied them read
the ``--env-file`` chain, which is LAST FILE WINS with ``env.tier-ui`` last — so
on a node whose tier still held a pre-rotation key, the image baked the STALE
key (#3604). The gate sources both values from env.shared only, refuses an anon
key that does not verify under env.shared's own JWT secret, and hands the
verified key to compose through the environment.

Hermetic: keys are minted here with the canonical generator, env files live in
``tmp_path``, and the "command" is a Python one-liner.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import time
from pathlib import Path

import pytest

from pmoves.tools import ui_build_env as gate
from pmoves.tools._secrets_common import parse_env_file
from pmoves.tools.secrets_self_generated import derive_supabase_jwt

SECRET = "test-jwt-secret-1234567890"
OTHER_SECRET = "a-different-jwt-secret-98765"
# 2100-01-01: the generator's default exp is a fixed date, so tests must not
# depend on it staying in the future.
FAR_FUTURE = 4102444800
LONG_AGO = 1641769200

LIVE = derive_supabase_jwt(SECRET, "anon", exp=FAR_FUTURE)
LIVE_OTHER_SECRET = derive_supabase_jwt(OTHER_SECRET, "anon", exp=FAR_FUTURE)

PY = sys.executable


def _env_file(directory: Path, name: str = "env.shared", **lines: str) -> Path:
    """Write a KEY=VALUE env file and return its path."""
    path = directory / name
    path.write_text("".join(f"{key}={value}\n" for key, value in lines.items()), encoding="utf-8")
    return path


def _shared(tmp_path: Path, anon_key: str = LIVE, **extra: str) -> Path:
    """A durable env.shared holding the JWT secret and the given anon key."""
    return _env_file(tmp_path, JWT_SECRET=SECRET, SUPABASE_ANON_KEY=anon_key, **extra)


def _show(out: str, text: str) -> bool:
    """True when ``text`` occurs in captured output (case-insensitive)."""
    return text.lower() in out.lower()


# ---------------------------------------------------------------------------
# verdicts: what verifies, what is merely opaque, what is refused
# ---------------------------------------------------------------------------


def test_live_key_passes_and_prints_no_value(tmp_path, capsys):
    """HS256, role=anon, unexpired, signed with env.shared's secret: build may proceed."""
    rc = gate.run_checked(_shared(tmp_path), [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_OK
    assert "verdict=LIVE" in out.out
    assert "env.tier-*" in out.out
    assert LIVE not in out.out + out.err
    assert SECRET not in out.out + out.err


def test_verifier_secret_prefers_supabase_jwt_secret(tmp_path, capsys):
    """``${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}`` is the verifier's own precedence."""
    path = _env_file(
        tmp_path, JWT_SECRET=OTHER_SECRET, SUPABASE_JWT_SECRET=SECRET, SUPABASE_ANON_KEY=LIVE
    )
    assert gate.run_checked(path, []) == gate.EXIT_OK
    assert "verdict=LIVE" in capsys.readouterr().out


@pytest.mark.parametrize(
    "label, key, reason",
    [
        ("expired", derive_supabase_jwt(SECRET, "anon", exp=LONG_AGO), "expired"),
        ("wrong role", derive_supabase_jwt(SECRET, "service_role", exp=FAR_FUTURE), "role claim"),
        ("foreign signature", LIVE_OTHER_SECRET, "does NOT verify"),
        ("placeholder", "changeme", "placeholder"),
        ("sb_secret_", "sb_secret_abcdefghijklmnop", "can never be the anon key"),
    ],
)
def test_stale_or_wrong_keys_are_refused(tmp_path, capsys, label, key, reason):
    """Expired, wrong-role, foreign-signed, placeholder, or a secret key: nothing is built."""
    path = _shared(tmp_path, anon_key=key)
    rc = gate.run_checked(path, [PY, "-c", "raise SystemExit(0)"])
    out = capsys.readouterr()
    assert rc == gate.EXIT_REFUSED, label
    assert _show(out.err, reason), (label, out.err)
    assert "REFUSED" in out.err
    assert key not in out.out + out.err


def test_unexpanded_reference_is_refused(tmp_path, capsys):
    """A ``${VAR}`` that resolves to nothing inside env.shared is not a key."""
    path = _env_file(tmp_path, JWT_SECRET=SECRET, SUPABASE_ANON_KEY="${NOT_DEFINED_ANYWHERE}")
    rc = gate.run_checked(path, [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_REFUSED
    assert _show(out.err, "unexpanded ${VAR} reference")


@pytest.mark.parametrize("alg", ["none", "HS1", "whatever"])
def test_unsigned_or_unknown_alg_jwt_is_refused(tmp_path, capsys, alg):
    """``alg`` outside HS256 and the real asymmetric algorithms is a token no verifier accepts."""
    header = base64.urlsafe_b64encode(json.dumps({"alg": alg, "typ": "JWT"}).encode()).rstrip(b"=").decode()
    token = f"{header}.{LIVE.split('.')[1]}.{LIVE.split('.')[2]}"
    rc = gate.run_checked(_shared(tmp_path, anon_key=token), [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_REFUSED
    assert "which no Supabase verifier accepts" in out.err
    assert token not in out.out + out.err


def test_missing_key_is_refused(tmp_path, capsys):
    """env.shared with no anon key at all: nothing to bake, and that must not be silent."""
    rc = gate.run_checked(_env_file(tmp_path, JWT_SECRET=SECRET), [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_REFUSED
    assert "verdict=REFUSED" in out.out
    assert "SUPABASE_ANON_KEY, ANON_KEY, SUPABASE_PUBLISHABLE_KEY" in out.out


def test_malformed_jwt_is_refused(tmp_path, capsys):
    """JWT-shaped but undecodable claims are stale, not opaque."""
    broken = f"{LIVE.split('.')[0]}.not-base64-json.{LIVE.split('.')[2]}"
    rc = gate.run_checked(_shared(tmp_path, anon_key=broken), [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_REFUSED
    assert _show(out.err, "neither header nor claims decode")


@pytest.mark.parametrize(
    "label, key, lines, reason",
    [
        ("sb_publishable", "sb_publishable_abcdefghijklmnop", {}, "sb_publishable_*"),
        ("no jwt secret", LIVE, {"JWT_SECRET": ""}, "no JWT secret"),
        (
            "non-HS256 JWT",
            "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9."
            + LIVE.split(".")[1]
            + ".c2ln",
            {},
            "RS256 JWT",
        ),
    ],
)
def test_keys_that_cannot_be_judged_locally_are_opaque(tmp_path, capsys, label, key, lines, reason):
    """Not verifiable here is NOT evidence of staleness: accepted from env.shared, and said."""
    values = {"JWT_SECRET": SECRET, "SUPABASE_ANON_KEY": key}
    values.update(lines)
    path = _env_file(tmp_path, **values)
    rc = gate.run_checked(path, [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_OK, label
    assert "verdict=OPAQUE" in out.out, label
    assert _show(out.out, reason), (label, out.out)
    assert key not in out.out + out.err


# ---------------------------------------------------------------------------
# sourcing: env.shared only, with the UI's own fallback order
# ---------------------------------------------------------------------------


def test_tier_files_are_never_consulted(tmp_path, capfd):
    """A different key in env.tier-ui — newer or older — changes nothing.

    Two directions: the tier's key does not replace env.shared's, and a tier
    file cannot rescue a build whose env.shared key is stale.
    """
    # env.shared live, env.tier-ui holds another (also live) key: env.shared's wins.
    shared = _shared(tmp_path)
    _env_file(tmp_path, "env.tier-ui", SUPABASE_ANON_KEY=LIVE_OTHER_SECRET)
    child = [PY, "-c", "import os; print(os.environ['UI_BUILD_SUPABASE_ANON_KEY'])"]
    rc = gate.run_checked(shared, child)
    out = capfd.readouterr()
    assert rc == gate.EXIT_OK
    assert LIVE in out.out and LIVE_OTHER_SECRET not in out.out
    capfd.readouterr()

    # env.shared stale (foreign signature), env.tier-ui holds the good key: refused anyway.
    stale_shared = _env_file(tmp_path, "stale.shared", JWT_SECRET=SECRET, SUPABASE_ANON_KEY=LIVE_OTHER_SECRET)
    rc = gate.run_checked(stale_shared, child)
    out = capfd.readouterr()
    assert rc == gate.EXIT_REFUSED
    assert LIVE not in out.out + out.err


def test_url_uses_the_ui_fallback_order(tmp_path, capfd):
    """NEXT_PUBLIC_SUPABASE_URL, else SUPABASE_URL, else http://localhost:8000."""
    child = [PY, "-c", "import os; print(os.environ['UI_BUILD_SUPABASE_URL'])"]

    gate.run_checked(_shared(tmp_path, NEXT_PUBLIC_SUPABASE_URL="http://a:1", SUPABASE_URL="http://b:2"), child)
    assert "http://a:1" in capfd.readouterr().out

    gate.run_checked(_shared(tmp_path, SUPABASE_URL="http://b:2"), child)
    assert "http://b:2" in capfd.readouterr().out

    gate.run_checked(_shared(tmp_path), child)
    assert gate.DEFAULT_URL in capfd.readouterr().out


def test_anon_key_label_precedence_matches_the_old_expression(tmp_path):
    """SUPABASE_ANON_KEY, else ANON_KEY, else SUPABASE_PUBLISHABLE_KEY — inside env.shared."""
    path = _env_file(tmp_path, SUPABASE_ANON_KEY=LIVE, ANON_KEY=LIVE_OTHER_SECRET)
    assert gate.resolve(path)["anon_key"] == LIVE

    path = _env_file(tmp_path, ANON_KEY=LIVE, SUPABASE_PUBLISHABLE_KEY=LIVE_OTHER_SECRET)
    assert gate.resolve(path)["anon_key"] == LIVE

    path = _env_file(tmp_path, SUPABASE_PUBLISHABLE_KEY="sb_publishable_zzz")
    assert gate.resolve(path)["anon_key"] == "sb_publishable_zzz"


def test_forward_reference_is_followed_inside_the_same_file(tmp_path, capsys):
    """``SUPABASE_ANON_KEY=${ANON_KEY}`` is a pointer, resolved from env.shared itself."""
    path = _env_file(tmp_path, SUPABASE_ANON_KEY="${ANON_KEY}", JWT_SECRET=SECRET, ANON_KEY=LIVE)
    rc = gate.run_checked(path, [])
    out = capsys.readouterr()
    assert rc == gate.EXIT_OK
    assert "verdict=LIVE" in out.out


def test_reference_cycle_is_bounded_and_refused(tmp_path, capsys):
    """Two labels pointing at each other do not spin; they resolve to nothing."""
    path = _env_file(tmp_path, JWT_SECRET=SECRET, SUPABASE_ANON_KEY="${ANON_KEY}", ANON_KEY="${SUPABASE_ANON_KEY}")
    rc = gate.run_checked(path, [])
    assert rc == gate.EXIT_REFUSED
    assert _show(capsys.readouterr().err, "unexpanded ${VAR} reference")


def test_reference_to_a_tier_file_variable_is_not_followed(tmp_path, capsys):
    """A pointer names a key, and that key is looked up in env.shared — never in the tiers."""
    shared = _env_file(tmp_path, JWT_SECRET=SECRET, SUPABASE_ANON_KEY="${ANON_KEY}")
    _env_file(tmp_path, "env.tier-ui", ANON_KEY=LIVE)
    assert gate.run_checked(shared, []) == gate.EXIT_REFUSED
    assert "verdict=REFUSED" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# the environment handed to compose
# ---------------------------------------------------------------------------


def _probe() -> list[str]:
    """A child that reports what it was handed, without printing the key."""
    return [
        PY,
        "-c",
        "import hashlib, json, os, sys\n"
        "key = os.environ.get('UI_BUILD_SUPABASE_ANON_KEY', '')\n"
        "digest = os.environ.get('UI_BUILD_SUPABASE_ANON_KEY_SHA256', '')\n"
        "print(json.dumps({\n"
        "  'names': sorted(k for k in os.environ if k.startswith('UI_BUILD_')),\n"
        "  'argv': sys.argv[1:],\n"
        "  'url': os.environ.get('UI_BUILD_SUPABASE_URL'),\n"
        "  'key_len': len(key),\n"
        "  'digest_ok': hashlib.sha256(key.encode()).hexdigest() == digest,\n"
        "}))\n",
    ]


def test_exec_hands_compose_the_three_variables_in_the_environment_not_argv(tmp_path, capfd):
    """The verified key reaches compose via its environment; argv carries none of it."""
    rc = gate.run_checked(_shared(tmp_path, NEXT_PUBLIC_SUPABASE_URL="http://a:1"), _probe())
    out = capfd.readouterr()
    assert rc == gate.EXIT_OK
    report = json.loads(out.out.strip().splitlines()[-1])
    assert report["names"] == [
        "UI_BUILD_SUPABASE_ANON_KEY",
        "UI_BUILD_SUPABASE_ANON_KEY_SHA256",
        "UI_BUILD_SUPABASE_URL",
    ]
    assert report["argv"] == []
    assert report["url"] == "http://a:1"
    assert report["key_len"] == len(LIVE)
    assert report["digest_ok"] is True
    assert LIVE not in out.out + out.err


def test_exec_replaces_any_inherited_ui_build_values(tmp_path):
    """A stale UI_BUILD_* exported in the calling shell cannot ride into the build."""
    env = gate.build_environment(
        gate.resolve(_shared(tmp_path)),
        base={"UI_BUILD_SUPABASE_ANON_KEY": "stale", "UI_BUILD_SUPABASE_URL": "http://stale", "PATH": "/bin"},
    )
    assert env["UI_BUILD_SUPABASE_ANON_KEY"] == LIVE
    assert env["UI_BUILD_SUPABASE_URL"] == gate.DEFAULT_URL
    assert env["PATH"] == "/bin"
    assert env["UI_BUILD_SUPABASE_ANON_KEY_SHA256"] == hashlib.sha256(LIVE.encode()).hexdigest()


def test_exec_propagates_the_child_exit_code(tmp_path):
    """The gate is a wrapper: compose's own exit status is what make sees."""
    assert gate.run_checked(_shared(tmp_path), [PY, "-c", "raise SystemExit(7)"]) == 7


def test_refused_key_never_runs_the_command(tmp_path, capsys):
    """Refusal happens before compose starts, so nothing can be built with it."""
    marker = tmp_path / "built"
    command = [PY, "-c", f"open({str(marker)!r}, 'w').close()"]
    assert gate.run_checked(_shared(tmp_path, anon_key=LIVE_OTHER_SECRET), command) == gate.EXIT_REFUSED
    assert not marker.exists()
    assert "Nothing was built" in capsys.readouterr().err


def test_check_without_a_command_exits_zero_after_a_pass(tmp_path):
    """``ui-build-check`` is the gate with no command."""
    assert gate.run_checked(_shared(tmp_path), []) == gate.EXIT_OK


def test_missing_env_file_is_a_usage_error(tmp_path, capsys):
    """No durable file at all is not a refusal of a key; it is nothing to read."""
    assert gate.run_checked(tmp_path / "env.shared", []) == gate.EXIT_USAGE
    assert "no durable env file" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# CLI plumbing
# ---------------------------------------------------------------------------


def test_cli_accepts_the_double_dash_and_the_bare_form(tmp_path, capfd):
    """Both ``-- cmd`` and a bare ``cmd`` run the command; the leading ``--`` is not passed on."""
    shared = _shared(tmp_path)
    for argv in (
        ["--env-file", str(shared), "--", PY, "-c", "import sys; print(sys.argv[1:])"],
        ["--env-file", str(shared), PY, "-c", "import sys; print(sys.argv[1:])"],
    ):
        assert gate.main(argv) == gate.EXIT_OK
        assert capfd.readouterr().out.strip().endswith("[]")


def test_cli_preserves_the_command_s_own_flags(tmp_path, capfd):
    """A command with options of its own (``docker compose --profile ui build``-like) survives."""
    shared = _shared(tmp_path)
    rc = gate.main(["--env-file", str(shared), "--", PY, "-c", "import sys; print(sys.argv[1:])", "--profile", "ui", "build"])
    assert rc == gate.EXIT_OK
    assert capfd.readouterr().out.strip().endswith("['--profile', 'ui', 'build']")


def test_cli_without_command_is_a_check(tmp_path, capsys):
    """No command: judge and exit."""
    assert gate.main(["--env-file", str(_shared(tmp_path, anon_key="changeme"))]) == gate.EXIT_REFUSED
    assert "REFUSED" in capsys.readouterr().err


def test_default_file_is_env_shared_then_its_example(tmp_path, monkeypatch):
    """The same fallback the Makefile's PRIMARY_ENV_FILE uses."""
    monkeypatch.setattr(gate, "ENV_SHARED", tmp_path / "env.shared")
    monkeypatch.setattr(gate, "ENV_SHARED_EXAMPLE", tmp_path / "env.shared.example")
    assert gate.durable_env_file() == tmp_path / "env.shared.example"
    (tmp_path / "env.shared").write_text("A=1\n", encoding="utf-8")
    assert gate.durable_env_file() == tmp_path / "env.shared"
    assert gate.durable_env_file(tmp_path / "other") == tmp_path / "other"


def test_judge_uses_the_injected_clock():
    """Expiry is judged against ``now``, so the verdict does not drift with wall time."""
    values = {"JWT_SECRET": SECRET}
    expiring_soon = derive_supabase_jwt(SECRET, "anon", exp=int(time.time()) + 3600)
    assert gate.judge_anon_key(expiring_soon, values, now=time.time())[0] == gate.LIVE
    assert gate.judge_anon_key(expiring_soon, values, now=time.time() + 7200) == (gate.REFUSED, "expired 3600s ago")


@pytest.mark.skipif(not gate.ENV_SHARED_EXAMPLE.is_file(), reason="env.shared.example not in this checkout")
def test_the_tracked_example_file_runs_and_prints_none_of_its_values(capsys):
    """A clean checkout (CI) falls back to env.shared.example; the gate must cope, silently."""
    rc = gate.run_checked(gate.ENV_SHARED_EXAMPLE, [])
    out = capsys.readouterr()
    text = out.out + out.err
    assert rc in (gate.EXIT_OK, gate.EXIT_REFUSED)
    assert "ui-build-env:" in text
    for key, value in parse_env_file(gate.ENV_SHARED_EXAMPLE).items():
        if len(value) >= 8 and not value.startswith("${"):
            assert value not in text, f"the gate printed the value of {key}"


def test_dangling_url_pointer_reads_as_unset_not_as_a_literal(tmp_path, capfd):
    """``NEXT_PUBLIC_SUPABASE_URL=${SUPABASE_URL}`` with SUPABASE_URL absent: the default is used.

    A literal ``${SUPABASE_URL}`` must never reach the build in place of a URL.
    """
    path = _env_file(tmp_path, NEXT_PUBLIC_SUPABASE_URL="${SUPABASE_URL}", SUPABASE_ANON_KEY=LIVE)
    gate.run_checked(path, [PY, "-c", "import os; print(os.environ['UI_BUILD_SUPABASE_URL'])"])
    out = capfd.readouterr()
    assert gate.DEFAULT_URL in out.out
    assert "${SUPABASE_URL}" not in out.out
