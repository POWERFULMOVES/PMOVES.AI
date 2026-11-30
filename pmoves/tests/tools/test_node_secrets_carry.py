"""node_secrets_carry: move node-sovereign Supabase secrets between checkouts, unseen.

The live reader is injected, so no test touches docker or a real secret.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "pmoves" / "tools" / "node_secrets_carry.py"

OLD_JWT = "old-jwt-secret-0123456789abcdef0123456789abcdef"
STALE_JWT = "stale-jwt-secret-fedcba9876543210fedcba987654"
NEW_JWT = "fresh-generated-jwt-secret-aaaaaaaaaaaaaaaaaaaa"
OLD_PG = "old-db-password-0123456789"
NEW_PG = "fresh-db-password-9876543210"


def _load():
    spec = importlib.util.spec_from_file_location("node_secrets_carry", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


C = _load()


def _live(jwt=OLD_JWT, pg=OLD_PG):
    table = {("pmoves-supabase-postgrest-1", "PGRST_JWT_SECRET"): jwt,
             ("pmoves-supabase-db-1", "POSTGRES_PASSWORD"): pg}
    return lambda c, v: table.get((c, v))


def _setup(tmp_path, old_env: str, new_env: str):
    old = tmp_path / "old" / "pmoves"
    new = tmp_path / "new" / "pmoves"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "env.shared").write_text(old_env, encoding="utf-8")
    (new / "env.shared").write_bytes(new_env.encode())
    return old, new / "env.shared"


def _all_output(capsys):
    out = capsys.readouterr()
    return out.out + out.err


def test_carries_the_live_values_and_closes_the_jwt_split(tmp_path, capsys):
    # The old checkout has the split: JWT_SECRET is stale, SUPABASE_JWT_SECRET is live.
    old, target = _setup(
        tmp_path,
        f"JWT_SECRET={STALE_JWT}\nSUPABASE_JWT_SECRET={OLD_JWT}\nSUPABASE_DB_PASSWORD={OLD_PG}\n",
        f"# new\r\nJWT_SECRET={NEW_JWT}\r\nSUPABASE_JWT_SECRET={NEW_JWT}\r\n"
        f"POSTGRES_PASSWORD={NEW_PG}\r\nSUPABASE_DB_PASSWORD={NEW_PG}\r\nOTHER=keep\r\n")
    assert C.main(["--from", str(old), "--to", str(target)], live=_live()) == 0
    assert target.read_bytes().decode() == (
        f"# new\r\nJWT_SECRET={OLD_JWT}\r\nSUPABASE_JWT_SECRET={OLD_JWT}\r\n"
        f"POSTGRES_PASSWORD={OLD_PG}\r\nSUPABASE_DB_PASSWORD={OLD_PG}\r\nOTHER=keep\r\n")
    text = _all_output(capsys)
    for secret in (OLD_JWT, STALE_JWT, NEW_JWT, OLD_PG, NEW_PG):
        assert secret not in text


def test_refuses_when_no_source_value_matches_the_running_stack(tmp_path, capsys):
    old, target = _setup(tmp_path, f"JWT_SECRET={STALE_JWT}\nPOSTGRES_PASSWORD={OLD_PG}\n",
                         f"JWT_SECRET={NEW_JWT}\n")
    before = target.read_bytes()
    assert C.main(["--from", str(old), "--to", str(target)], live=_live()) == 1
    assert target.read_bytes() == before  # all-or-nothing: the DB group alone is not written
    assert "REFUSED JWT secret" in _all_output(capsys)


def test_stack_down_requires_explicit_flag_and_agreeing_sources(tmp_path):
    old, target = _setup(tmp_path, f"JWT_SECRET={OLD_JWT}\nPOSTGRES_PASSWORD={OLD_PG}\n", "")
    down = lambda c, v: None
    assert C.main(["--from", str(old), "--to", str(target)], live=down) == 1
    assert C.main(["--from", str(old), "--to", str(target), "--no-live-check"], live=down) == 0
    assert f"SUPABASE_JWT_SECRET={OLD_JWT}" in target.read_text(encoding="utf-8")

    old2, target2 = _setup(tmp_path / "b", f"JWT_SECRET={STALE_JWT}\nSUPABASE_JWT_SECRET={OLD_JWT}\n"
                           f"POSTGRES_PASSWORD={OLD_PG}\n", "")
    assert C.main(["--from", str(old2), "--to", str(target2), "--no-live-check"], live=down) == 1


def test_dry_run_and_placeholders(tmp_path):
    old, target = _setup(tmp_path, f"JWT_SECRET=changeme\nSUPABASE_JWT_SECRET={OLD_JWT}\n"
                         f"POSTGRES_PASSWORD=${{SUPABASE_DB_PASSWORD}}\nSUPABASE_DB_PASSWORD={OLD_PG}\n",
                         "A=1\n")
    assert C.main(["--from", str(old), "--to", str(target), "--dry-run"], live=_live()) == 0
    assert target.read_text(encoding="utf-8") == "A=1\n"


def test_refuses_to_carry_into_itself(tmp_path):
    old, _ = _setup(tmp_path, f"JWT_SECRET={OLD_JWT}\n", "")
    assert C.main(["--from", str(old), "--to", str(old / "env.shared")], live=_live()) == 2


def test_make_target_wires_the_tool():
    mk = (REPO_ROOT / "pmoves" / "mk" / "codex.mk").read_text(encoding="utf-8")
    start = mk.index("secrets-node-carry:")
    recipe = mk[start:start + 900]
    assert "tools/node_secrets_carry.py" in recipe and "--from" in recipe
