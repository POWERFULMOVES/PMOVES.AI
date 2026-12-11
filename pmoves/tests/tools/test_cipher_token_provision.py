"""cipher_token_provision: the token goes minter -> pipe -> .env.local, unseen.

The minter is replaced by a fake that speaks the real one's contract
(``--emit fd --emit-fd N``: write the bearer to fd N, print names only), so
these tests never touch Supabase and never hold a real credential.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "pmoves" / "scripts" / "cipher_token_provision.py"
FAKE = "cipher_" + "ab" * 16


def _load():
    spec = importlib.util.spec_from_file_location("cipher_token_provision", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


P = _load()


class FakeMinter:
    def __init__(self, token=FAKE, rc=0):
        self.token, self.rc, self.argv = token, rc, None

    def main(self):
        self.argv = list(sys.argv)
        fd = int(sys.argv[sys.argv.index("--emit-fd") + 1])
        if self.rc == 0:
            with os.fdopen(os.dup(fd), "w", closefd=True) as fh:
                fh.write(self.token)
        print("AGENT=x\nSCOPES=y\nTOKEN_WRITTEN_TO=fd:%d" % fd)
        return self.rc


def test_env_key_matches_the_launcher_spelling():
    assert P.env_key("4090-claude") == "CIPHER_TOKEN_4090_CLAUDE"
    assert P.env_key("knuckles-kimi") == "CIPHER_TOKEN_KNUCKLES_KIMI"


def test_provision_writes_only_its_key_and_never_prints_the_token(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_bytes(b"# operator file\r\nFOO=bar\r\nCIPHER_DB_SERVICE_KEY=${X}\r\n")
    fake = FakeMinter()
    assert P.main(["--agent", "4090-claude", "--env-file", str(env)], minter=fake) == 0
    out = capsys.readouterr()
    assert FAKE not in out.out and FAKE not in out.err
    assert "--emit" in fake.argv and fake.argv[fake.argv.index("--emit") + 1] == "fd"
    assert env.read_bytes() == (
        b"# operator file\r\nFOO=bar\r\nCIPHER_DB_SERVICE_KEY=${X}\r\n"
        + f"CIPHER_TOKEN_4090_CLAUDE={FAKE}\r\n".encode())


def test_existing_key_is_refused_without_replace_and_minter_never_runs(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("CIPHER_TOKEN_4090_CLAUDE=cipher_old\n", encoding="utf-8")
    fake = FakeMinter()
    assert P.main(["--agent", "4090-claude", "--env-file", str(env)], minter=fake) == 2
    assert fake.argv is None  # no second live row was minted
    assert env.read_text(encoding="utf-8") == "CIPHER_TOKEN_4090_CLAUDE=cipher_old\n"


def test_replace_rewrites_one_line_and_warns_the_old_row_is_live(tmp_path, capsys):
    env = tmp_path / ".env.local"
    env.write_text("A=1\nCIPHER_TOKEN_4090_CLAUDE=cipher_old\nB=2\n", encoding="utf-8")
    rc = P.main(["--agent", "4090-claude", "--env-file", str(env), "--replace"],
                minter=FakeMinter())
    assert rc == 0
    assert env.read_text(encoding="utf-8") == f"A=1\nCIPHER_TOKEN_4090_CLAUDE={FAKE}\nB=2\n"
    assert "still VALID until revoked" in capsys.readouterr().out


@pytest.mark.parametrize("token,rc", [("", 1), ("not-a-token", 0), (FAKE, 1)])
def test_failed_or_malformed_mint_leaves_the_file_untouched(tmp_path, capsys, token, rc):
    env = tmp_path / ".env.local"
    env.write_text("A=1\n", encoding="utf-8")
    assert P.main(["--agent", "4090-claude", "--env-file", str(env)],
                  minter=FakeMinter(token=token, rc=rc)) != 0
    assert env.read_text(encoding="utf-8") == "A=1\n"
    out = capsys.readouterr()
    assert "not-a-token" not in out.out + out.err


def test_registry_spelling_is_refused_before_minting(tmp_path):
    fake = FakeMinter()
    assert P.main(["--agent", "claude_4090", "--env-file", str(tmp_path / "e")],
                  minter=fake) == 2
    assert fake.argv is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_new_file_is_created_0600(tmp_path):
    env = tmp_path / ".env.local"
    P.main(["--agent", "4090-claude", "--env-file", str(env)], minter=FakeMinter())
    assert (env.stat().st_mode & 0o777) == 0o600


def test_every_active_card_is_accepted_including_underscore_ids(tmp_path):
    # Codex P2 on #3540: coder_claw is an ACTIVE card the old [a-z0-9-] regex refused.
    cards, err = P.active_cards()
    assert err is None and "coder_claw" in cards
    env = tmp_path / ".env.local"
    assert P.main(["--agent", "coder_claw", "--env-file", str(env)], minter=FakeMinter()) == 0
    assert f"CIPHER_TOKEN_CODER_CLAW={FAKE}" in env.read_text(encoding="utf-8")


def test_two_cards_sharing_one_env_key_are_refused(tmp_path):
    fake = FakeMinter()
    assert P.main(["--agent", "a-b", "--env-file", str(tmp_path / "e")],
                  minter=fake, cards={"a-b", "a_b"}) == 2
    assert fake.argv is None


def test_the_temp_credential_is_inside_the_zero_access_globs(tmp_path, monkeypatch):
    # Codex P1 on #3540: the old temp `..env.local.provision.tmp` matched no pattern.
    import fnmatch

    import yaml
    patterns = yaml.safe_load((REPO_ROOT / ".claude" / "hooks" / "damage-control" / "patterns.yaml")
                              .read_text(encoding="utf-8"))["zeroAccessPaths"]
    seen = []
    real_replace = os.replace
    monkeypatch.setattr(P.os, "replace", lambda s, d: (seen.append(Path(s).name), real_replace(s, d)))
    P.upsert(tmp_path / ".env.local", "K", "v")
    (name,) = seen
    assert name.endswith(".provision.tmp") and name != ".env.local.provision.tmp"  # unpredictable
    assert any(fnmatch.fnmatch(name, p) for p in patterns if "/" not in p), name


class FakeRevoker:
    def __init__(self, rc=0):
        self.rc, self.argv = rc, None

    def main(self):
        self.argv = list(sys.argv)
        return self.rc


@pytest.mark.parametrize("revoke_rc,says", [(0, "was revoked"), (1, "could NOT be revoked")])
def test_a_failed_bind_revokes_exactly_the_token_just_minted(tmp_path, monkeypatch, capsys,
                                                             revoke_rc, says):
    # Codex P2 on #3540: a mint that cannot be bound must not stay live.
    def boom(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(P, "upsert", boom)
    rev = FakeRevoker(rc=revoke_rc)
    env = tmp_path / ".env.local"
    rc = P.main(["--agent", "4090-claude", "--env-file", str(env)], minter=FakeMinter(), revoker=rev)
    assert rc == 1 and not env.exists()
    # auth.ts: cipher_<32 hex> -> dashed uuid; that is the row the revoker must narrow to
    want = "abababab-abab-abab-abab-abababababab"
    assert rev.argv[rev.argv.index("--token-uuid") + 1] == want
    assert rev.argv[rev.argv.index("--agent") + 1] == "4090-claude"
    out = capsys.readouterr()
    assert says in out.err
    for secret in (FAKE, want, FAKE[7:]):
        assert secret not in out.out + out.err


def test_make_target_loads_env_and_calls_the_script():
    mk = (REPO_ROOT / "pmoves" / "Makefile").read_text(encoding="utf-8")
    start = mk.index("cipher-token-provision:")
    recipe = mk[start:mk.index("cipher-revoke-token:", start)]
    assert "with-env.sh" in recipe and "scripts/cipher_token_provision.py" in recipe
    assert "--emit" not in recipe  # the script owns the emit mode, not the caller
