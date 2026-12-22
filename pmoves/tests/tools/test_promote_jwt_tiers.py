"""promote_jwt_tiers keeps the Supabase JWT alias keys in step with env.shared.

Compose resolves env files last-wins and env.tier-ui is last, so a stale tier
value of SUPABASE_SERVICE_ROLE_KEY / SUPABASE_ANON_KEY overrides env.shared's
for every service. On SPARK (2026-12-17) that left Kong and cipher-api on two
different service keys and the live lookup at HTTP 401. Every test here runs
on tmp_path and mints its JWTs at runtime with the funnel's own
derive_supabase_jwt, so nothing credential-shaped is committed.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

from pmoves.tools import promote_jwt_tiers as p
from pmoves.tools._secrets_common import parse_env_file
from pmoves.tools.secrets_self_generated import derive_supabase_jwt, verifier_secret

CODEX_MK = Path(__file__).resolve().parents[2] / "mk" / "codex.mk"

# Unit-test verifiers: one repeated character each, so this file carries no
# key-shaped literal for the committed-credential scanner.
SECRET = "u" * 40
OTHER = "o" * 40


def _jwt(role: str, secret: str = SECRET, exp_offset: int = 3600) -> str:
    """A JWT for *role*; distinct exp_offset values give distinct tokens."""
    now = int(time.time())
    return derive_supabase_jwt(secret, role, iat=now, exp=now + exp_offset)


def _write(root: Path, name: str, body: str) -> Path:
    path = root / name
    path.write_text(body, encoding="utf-8")
    return path


def _shared(root: Path, **keys: str) -> Path:
    body = f"SUPABASE_JWT_SECRET={SECRET}\n" + "".join(f"{k}={v}\n" for k, v in keys.items())
    return _write(root, "env.shared", body)


def _rows(shared: Path) -> list[tuple[str, str, str]]:
    return [(r.key, r.tier.name, r.status) for r in p.tier_status(shared)[0]]


def test_check_reports_each_declared_key_and_never_a_value(tmp_path, capsys):
    live, other_live = _jwt("service_role", exp_offset=7200), _jwt("service_role", exp_offset=3600)
    shared = _shared(tmp_path, SUPABASE_SERVICE_ROLE_KEY=live)
    _write(tmp_path, "env.tier-agent", f"SUPABASE_SERVICE_ROLE_KEY={live}\n")
    _write(tmp_path, "env.tier-ui", f"SUPABASE_SERVICE_ROLE_KEY={other_live}\n")

    assert p.tier_status(shared)[1] is True
    assert _rows(shared) == [
        ("SUPABASE_SERVICE_ROLE_KEY", "env.tier-agent", "match"),
        ("SUPABASE_SERVICE_ROLE_KEY", "env.tier-ui", "MISMATCH"),
    ]

    assert p.main(["--check", "--env-file", str(shared)]) == 1
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "jwt-tier-check: SUPABASE_SERVICE_ROLE_KEY env.tier-ui MISMATCH" in out
    for token in (live, other_live, SECRET):
        assert token not in out


def test_check_exit_zero_when_every_declared_key_matches(tmp_path, capsys):
    anon = _jwt("anon")
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=anon)
    _write(tmp_path, "env.tier-ui", f"SUPABASE_ANON_KEY={anon}\n")
    assert p.main(["--check", "--env-file", str(shared)]) == 0


def test_promote_rewrites_only_the_mismatched_line_and_is_idempotent(tmp_path, capsys):
    anon, live, older_live = _jwt("anon"), _jwt("service_role", exp_offset=7200), _jwt("service_role")
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=anon, SUPABASE_SERVICE_ROLE_KEY=live)
    ui = _write(
        tmp_path, "env.tier-ui",
        f"# banner kept\nOTHER=1\nSUPABASE_ANON_KEY={anon}\nSUPABASE_SERVICE_ROLE_KEY={older_live}\n",
    )
    data = _write(tmp_path, "env.tier-data", "UNRELATED=x\n")

    fixed = p.promote(shared)

    assert [(r.key, r.tier.name) for r in fixed] == [("SUPABASE_SERVICE_ROLE_KEY", "env.tier-ui")]
    assert ui.read_text(encoding="utf-8") == (
        f"# banner kept\nOTHER=1\nSUPABASE_ANON_KEY={anon}\nSUPABASE_SERVICE_ROLE_KEY={live}\n"
    )
    assert data.read_text(encoding="utf-8") == "UNRELATED=x\n"
    assert {status for _, _, status in _rows(shared)} == {"match"}

    assert p.promote(shared) == []  # second run has nothing to do
    assert parse_env_file(ui)["SUPABASE_SERVICE_ROLE_KEY"] == live

    assert p.main(["--promote", "--env-file", str(shared)]) == 0
    captured = capsys.readouterr()
    out = captured.out + captured.err
    assert "jwt-tier-promote: every tier file already matches env.shared" in out
    for token in (anon, live, older_live, SECRET):
        assert token not in out


def test_promote_never_adds_a_key(tmp_path):
    live = _jwt("service_role")
    shared = _shared(tmp_path, SUPABASE_SERVICE_ROLE_KEY=live, SERVICE_ROLE_KEY=_jwt("service_role", exp_offset=7200))
    ui = _write(tmp_path, "env.tier-ui", f"SUPABASE_SERVICE_ROLE_KEY={_jwt('service_role', exp_offset=3600)}\n")
    assert p.promote(shared) == []  # the differing SERVICE_ROLE_KEY is not declared here
    assert ui.read_text(encoding="utf-8").count("\n") == 1


def test_unsourced_and_ref_rows_are_left_alone(tmp_path):
    anon, svc = _jwt("anon"), _jwt("service_role")
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=anon, SERVICE_ROLE_KEY=svc)  # no ANON_KEY
    body = (
        f"ANON_KEY={_jwt('anon', exp_offset=7200)}\n"
        "SERVICE_ROLE_KEY=${SUPABASE_SERVICE_ROLE_KEY}\n"
    )
    ui = _write(tmp_path, "env.tier-ui", body)

    assert _rows(shared) == [
        ("ANON_KEY", "env.tier-ui", "UNSOURCED"),
        ("SERVICE_ROLE_KEY", "env.tier-ui", "REF"),
    ]
    assert p.promote(shared) == []
    assert ui.read_text(encoding="utf-8") == body


def test_env_shared_ref_or_placeholder_is_not_a_source(tmp_path):
    stale = _jwt("anon", exp_offset=7200)
    for nonvalue in ("${SUPABASE_ANON_KEY}", "your_anon_key_here"):
        shared = _write(
            tmp_path, "env.shared", f"SUPABASE_JWT_SECRET={SECRET}\nANON_KEY={nonvalue}\n")
        ui = _write(tmp_path, "env.tier-ui", f"ANON_KEY={stale}\n")
        assert _rows(shared) == [("ANON_KEY", "env.tier-ui", "UNSOURCED")], nonvalue
        assert p.promote(shared) == []
        assert ui.read_text(encoding="utf-8") == f"ANON_KEY={stale}\n"


def test_a_self_reference_in_a_tier_is_a_mismatch_not_indirection(tmp_path):
    anon = _jwt("anon")
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=anon)
    ui = _write(tmp_path, "env.tier-ui", "SUPABASE_ANON_KEY=${SUPABASE_ANON_KEY}\n")
    assert _rows(shared) == [("SUPABASE_ANON_KEY", "env.tier-ui", "MISMATCH")]
    assert len(p.promote(shared)) == 1
    assert parse_env_file(ui)["SUPABASE_ANON_KEY"] == anon


def test_a_key_that_is_not_live_is_never_promoted(tmp_path, capsys):
    working = _jwt("service_role", exp_offset=7200)
    dead_sources = {
        "expired": _jwt("service_role", exp_offset=-60),
        "foreign-signed": _jwt("service_role", secret=OTHER),
        "wrong-role": _jwt("anon"),
    }
    for why, dead in dead_sources.items():
        shared = _shared(tmp_path, SUPABASE_SERVICE_ROLE_KEY=dead)
        ui = _write(tmp_path, "env.tier-ui", f"SUPABASE_SERVICE_ROLE_KEY={working}\n")

        assert _rows(shared) == [("SUPABASE_SERVICE_ROLE_KEY", "env.tier-ui", "NOT_LIVE")], why
        assert p.promote(shared) == [], why
        assert ui.read_text(encoding="utf-8") == f"SUPABASE_SERVICE_ROLE_KEY={working}\n", why

        capsys.readouterr()
        assert p.main(["--check", "--env-file", str(shared)]) == 1, why
        out = capsys.readouterr().out
        assert "env.tier-ui NOT_LIVE" in out, why
        assert dead not in out and working not in out, why


def test_equal_but_dead_jwts_are_not_live_and_check_fails(tmp_path, capsys):
    # P2 (chatgpt-codex-connector, on #3647): the equality branch skipped the
    # liveness judgment, so env.shared and a tier carrying the SAME dead token
    # read as match and --check exited 0 for credentials no service can use.
    dead = _jwt("anon", exp_offset=-3600)
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=dead)
    body = f"SUPABASE_ANON_KEY={dead}\n"
    ui = _write(tmp_path, "env.tier-ui", body)

    assert _rows(shared) == [("SUPABASE_ANON_KEY", "env.tier-ui", "NOT_LIVE")]
    assert p.promote(shared) == []  # copying dead over dead is not a fix
    assert ui.read_text(encoding="utf-8") == body  # untouched

    assert p.main(["--check", "--env-file", str(shared)]) == 1
    out = capsys.readouterr().out
    assert "env.tier-ui NOT_LIVE" in out
    assert "liveness: expired" in out  # the failed property, by name
    assert dead not in out  # names only, never a value


def test_equal_but_wrong_role_jwts_name_the_role_mismatch(tmp_path):
    # Equal value, but an anon-role label carrying a service-role token is
    # dead for that role whoever holds it: named, not matched.
    token = _jwt("service_role", exp_offset=7200)
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=token)
    _write(tmp_path, "env.tier-ui", f"SUPABASE_ANON_KEY={token}\n")
    rows = [(r.key, r.tier.name, r.status, r.reason) for r in p.tier_status(shared)[0]]
    assert rows == [("SUPABASE_ANON_KEY", "env.tier-ui", "NOT_LIVE", "role_mismatch")]


def test_equal_but_foreign_signed_jwts_name_the_signature(tmp_path):
    # Signed under a foreign verifier: equal in both files, live under neither.
    foreign = _jwt("anon", secret=OTHER, exp_offset=7200)
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=foreign)
    _write(tmp_path, "env.tier-ui", f"SUPABASE_ANON_KEY={foreign}\n")
    rows = [(r.key, r.tier.name, r.status, r.reason) for r in p.tier_status(shared)[0]]
    assert rows == [("SUPABASE_ANON_KEY", "env.tier-ui", "NOT_LIVE", "foreign_signed")]


def test_equal_and_live_still_matches(tmp_path):
    # The fix must not over-fire: an equal, LIVE JWT is still a match.
    live = _jwt("anon", exp_offset=7200)
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=live)
    _write(tmp_path, "env.tier-ui", f"SUPABASE_ANON_KEY={live}\n")
    assert _rows(shared) == [("SUPABASE_ANON_KEY", "env.tier-ui", "match")]
    assert p.main(["--check", "--env-file", str(shared)]) == 0


def test_out_of_scope_labels_are_untouched(tmp_path):
    shared = _shared(
        tmp_path,
        SUPABASE_ANON_KEY=_jwt("anon"),
        SUPABASE_KEY=_jwt("service_role"),
        JWT_SECRET=SECRET,
    )
    body = (
        f"SUPABASE_KEY={_jwt('anon', exp_offset=7200)}\n"
        f"JWT_SECRET={OTHER}\nSUPABASE_JWT_SECRET={OTHER}\n"
    )
    ui = _write(tmp_path, "env.tier-ui", body)
    assert "SUPABASE_KEY" not in p.JWT_KEYS
    assert _rows(shared) == []
    assert p.promote(shared) == []
    assert ui.read_text(encoding="utf-8") == body


def test_opaque_keys_are_compared_by_equality(tmp_path):
    want, have = "opaque-anon-" + "a" * 24, "opaque-anon-" + "b" * 24
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=want)
    ui = _write(tmp_path, "env.tier-ui", f"SUPABASE_ANON_KEY={have}\n")
    assert _rows(shared) == [("SUPABASE_ANON_KEY", "env.tier-ui", "MISMATCH")]
    assert len(p.promote(shared)) == 1
    assert parse_env_file(ui)["SUPABASE_ANON_KEY"] == want


def test_tier_discovery_ignores_examples_backups_and_non_tiers(tmp_path):
    anon = _jwt("anon")
    shared = _shared(tmp_path, SUPABASE_ANON_KEY=anon)
    for name in ("env.tier-ui.example", "env.tier-ui.bak", "env.tier-supabase.urlencoded", "notes.tier-ui"):
        _write(tmp_path, name, f"SUPABASE_ANON_KEY={_jwt('anon', exp_offset=7200)}\n")
    assert p.tier_files(tmp_path) == []
    assert _rows(shared) == []


def test_unmeasured_liveness_is_announced_and_equality_decides(tmp_path, capsys):
    # No verifier secret in env.shared: mint under whatever verifier_secret
    # falls back to (possibly nothing) so the outcome does not depend on it.
    fallback = verifier_secret({"SUPABASE_SERVICE_ROLE_KEY": "x"})
    shared = _write(tmp_path, "env.shared", f"SUPABASE_SERVICE_ROLE_KEY={_jwt('service_role', secret=fallback or SECRET)}\n")
    ui = _write(tmp_path, "env.tier-ui", f"SUPABASE_SERVICE_ROLE_KEY={_jwt('service_role', exp_offset=7200)}\n")

    measured = p.tier_status(shared)[1]
    assert p.main(["--promote", "--env-file", str(shared)]) == 0
    out = capsys.readouterr().out
    assert ("UNMEASURED" in out) is (not measured)
    assert parse_env_file(ui)["SUPABASE_SERVICE_ROLE_KEY"] == parse_env_file(shared)["SUPABASE_SERVICE_ROLE_KEY"]


def test_dry_run_reports_would_rewrite_and_writes_nothing(tmp_path, capsys):
    live, older_live = _jwt("service_role", exp_offset=7200), _jwt("service_role")
    shared = _shared(tmp_path, SUPABASE_SERVICE_ROLE_KEY=live)
    ui = _write(tmp_path, "env.tier-ui", f"SUPABASE_SERVICE_ROLE_KEY={older_live}\n")

    assert p.main(["--promote", "--dry-run", "--env-file", str(shared)]) == 0
    out = capsys.readouterr().out
    assert "jwt-tier-promote: would rewrite SUPABASE_SERVICE_ROLE_KEY in env.tier-ui" in out
    assert "DRY RUN - no writes" in out
    assert ui.read_text(encoding="utf-8") == f"SUPABASE_SERVICE_ROLE_KEY={older_live}\n"
    assert live not in out and older_live not in out


def test_a_missing_env_file_is_an_error_never_an_empty_ok(tmp_path, capsys):
    absent = tmp_path / "env.shared"
    _write(tmp_path, "env.tier-ui", f"SUPABASE_SERVICE_ROLE_KEY={_jwt('service_role')}\n")

    assert p.main(["--check", "--env-file", str(absent)]) == 2
    assert p.main(["--promote", "--env-file", str(absent)]) == 2
    assert p.main(["--promote", "--dry-run", "--env-file", str(absent)]) == 2
    out = capsys.readouterr().out
    assert out.count("nothing was read or written") == 3
    assert "no tier file declares" not in out and "already matches" not in out
    assert not absent.exists()
    with pytest.raises(FileNotFoundError):
        p.promote(absent)


def test_funnel_runs_jwt_promote_after_the_sync():
    text = CODEX_MK.read_text(encoding="utf-8")
    recipe = text.split("\nsecrets-funnel:", 1)[1]
    recipe = recipe.split("\n\n", 1)[0]  # up to the blank line that ends the recipe
    order = [
        m.group(1)
        for m in re.finditer(r"^\t@\$\(MAKE\) --no-print-directory (secrets-[a-z-]+)$", recipe, re.M)
    ]
    assert order.index("secrets-funnel-sync") < order.index("secrets-nats-promote") < order.index("secrets-jwt-promote")
    assert text.count("secrets-jwt-promote:") == 1  # one definition, no duplicate road
    assert "\t@$(CODEX_PY) tools/promote_jwt_tiers.py --promote" in text.split("secrets-jwt-promote:", 1)[1]
