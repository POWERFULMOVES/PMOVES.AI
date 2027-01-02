"""Tests for gh_app_token — the sanctioned local GitHub App token mint.

Covers the pieces that can be tested without network or secrets: the
scoping truth table (the GITHUB_APP.md rules), JWT construction shape, the
JWT issuer, permission parsing, and the secret-handoff file mode.

THE ISSUER (measured 2026-12-25). `POST /app/installations` answered
`HTTP 401 "'Issuer' claim ('iss') must be an Integer"` for a JWT whose `iss`
was the App's client id (`Iv1....`): the tool preferred GH_APP_CLIENT_ID and
signed with it. The issuer is the NUMERIC App id. The tests below pin that
without the network, and the old shape is what they now refuse.
"""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]  # .../PMOVES.AI-ghapp
TOOL = REPO_ROOT / "pmoves" / "tools" / "gh_app_token.py"

# CI's python-tests env does not carry the crypto stack; the tool itself
# guards its import with a remediation message. Skip rather than fail where
# the dependency is deliberately absent (GITHUB_APP.md documents the venv
# install for nodes that mint). importorskip returns the module, so `jwt`
# is bound here instead of a bare top-level import that would die at
# collection time before the guard runs.
jwt = pytest.importorskip("jwt", reason="gh_app_token tests need PyJWT")
pytest.importorskip("cryptography", reason="gh_app_token test keys need cryptography")

spec = importlib.util.spec_from_file_location("gh_app_token", TOOL)
mod = importlib.util.module_from_spec(spec)
sys.modules["gh_app_token"] = mod
spec.loader.exec_module(mod)

# A PEM that is shaped like a key but does not parse. Enough for the paths that
# never sign (the scope refusals); NOT enough for the dry run, which builds the
# JWT offline so that its "key parses" line is true.
UNPARSEABLE_PEM = "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----\n"


def _test_key() -> tuple[str, str]:
    """A throwaway RSA key: (private PEM, public PEM). Never a real credential."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)  # test-only key
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return pem, public_pem


def test_scope_body_lists_repos_and_permissions():
    body = mod.build_scope_body(["PMOVES.AI"], {"contents": "read"})
    assert body == {"repositories": ["PMOVES.AI"], "permissions": {"contents": "read"}}


def test_scope_body_empty_is_installation_default():
    assert mod.build_scope_body([], {}) == {}


def test_parse_permissions_read_write_only():
    assert mod.parse_permissions("contents:read, pull_requests:write") == {
        "contents": "read",
        "pull_requests": "write",
    }
    with pytest.raises(SystemExit):
        mod.parse_permissions("contents:admin")
    with pytest.raises(SystemExit):
        mod.parse_permissions("contents")


def test_jwt_is_rs256_with_ten_minute_cap():
    pem, public_pem = _test_key()
    now = time.time()
    encoded = mod.build_app_jwt("123456", pem, now=now)
    claims = jwt.decode(encoded, public_pem, algorithms=["RS256"])
    assert claims["exp"] - claims["iat"] <= 600


# --- the issuer ----------------------------------------------------------------


def test_the_jwt_issuer_is_the_numeric_app_id():
    """`iss` is the numeric App id, in the one shape GitHub and PyJWT both take.

    GitHub refuses an issuer that is not an integer; PyJWT (2.15, measured)
    refuses to ENCODE a non-string issuer. A string of digits satisfies both.
    This is the claim the client id broke.
    """
    pem, public_pem = _test_key()
    claims = jwt.decode(mod.build_app_jwt(123456, pem, now=time.time()),
                        public_pem, algorithms=["RS256"])
    assert isinstance(claims["iss"], str), claims["iss"]
    assert claims["iss"].isdigit(), claims["iss"]
    assert int(claims["iss"]) == 123456
    # A numeric string is accepted and emits the very same claim.
    again = jwt.decode(mod.build_app_jwt("123456", pem, now=time.time()),
                       public_pem, algorithms=["RS256"])
    assert again["iss"] == claims["iss"]


def test_the_client_id_is_never_the_issuer():
    """The exact broken state: a node that funneled only the client id.

    Before the fix the tool preferred GH_APP_CLIENT_ID and signed with it, and
    GitHub answered 401 at the mint. It must not sign that at all.
    """
    pem, public_pem = _test_key()
    with pytest.raises(SystemExit) as exc:
        mod.build_app_jwt("Iv1.clientidstring", pem, now=time.time())
    assert exc.value.code == 2


@pytest.mark.parametrize("bad", ["Iv1.clientidstring", "12ab", "", " 123456x"])
def test_a_non_numeric_issuer_is_refused_never_signed(bad, capsys):
    pem, _public_pem = _test_key()
    with pytest.raises(SystemExit) as exc:
        mod.build_app_jwt(bad, pem, now=time.time())
    assert exc.value.code == 2
    err = capsys.readouterr().err
    # The message names the variable, the confusion, and where the number is.
    assert "GH_APP_ID must be the App's NUMERIC id" in err
    assert "GH_APP_CLIENT_ID" in err and "cannot be used here" in err
    assert "Developer settings" in err


# --- the dry run ----------------------------------------------------------------

def test_dry_run_makes_no_network(monkeypatch, capsys):
    # The dry run builds the JWT offline, so it needs a key that parses.
    pem, _public_pem = _test_key()
    monkeypatch.setenv("GH_APP_ID", "123")
    monkeypatch.setenv("GH_APP_CLIENT_ID", "Iv1.test")
    monkeypatch.setenv("GH_APP_INSTALLATION_ID", "456")
    monkeypatch.setenv("GH_APP_SEC", pem)

    def _no_network(*_args, **_kwargs):
        raise AssertionError("the dry run tried to reach the network")

    monkeypatch.setattr(mod.urllib.request, "urlopen", _no_network)
    rc = mod.main(["--repositories", "PMOVES.AI", "--permissions", "contents:read", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "no network call made" in out
    assert "PMOVES.AI" in out
    # The issuer is stated as a fact, never as a bare <set> hiding a bad value.
    assert "app_id=123 (numeric; the JWT issuer)" in out


def test_a_missing_numeric_app_id_is_a_clear_exit_2(monkeypatch, capsys):
    """A node that funneled ONLY the client id is the broken state on record.

    The dry run used to print `app_id=<set>` and exit 0 for it, so the fault
    surfaced later as a 401 from GitHub. It now says what is missing.
    """
    monkeypatch.delenv("GH_APP_ID", raising=False)
    monkeypatch.setenv("GH_APP_CLIENT_ID", "Iv1.test")
    monkeypatch.setenv("GH_APP_INSTALLATION_ID", "456")
    monkeypatch.setenv("GH_APP_SEC", UNPARSEABLE_PEM)
    with pytest.raises(SystemExit) as exc:
        mod.main(["--repositories", "PMOVES.AI", "--permissions", "contents:read", "--dry-run"])
    assert exc.value.code == 2
    assert "GH_APP_ID is not set" in capsys.readouterr().err

    # And a client id typed into GH_APP_ID itself is refused by name, not signed.
    monkeypatch.setenv("GH_APP_ID", "Iv1.test")
    with pytest.raises(SystemExit) as exc:
        mod.main(["--repositories", "PMOVES.AI", "--permissions", "contents:read", "--dry-run"])
    assert exc.value.code == 2
    assert "NUMERIC" in capsys.readouterr().err


def test_a_dry_run_with_an_unparseable_key_does_not_claim_it_parses(monkeypatch, capsys):
    """The dry run says the key parses; it may only say so once it has built a JWT."""
    monkeypatch.setenv("GH_APP_ID", "123")
    monkeypatch.setenv("GH_APP_INSTALLATION_ID", "456")
    monkeypatch.setenv("GH_APP_SEC", UNPARSEABLE_PEM)
    with pytest.raises(Exception) as exc:
        mod.main(["--repositories", "PMOVES.AI", "--permissions", "contents:read", "--dry-run"])
    assert "key parses" not in capsys.readouterr().out
    assert type(exc.value).__name__ in {"InvalidKeyError", "SSLError", "ValueError"}


# --- scope refusals and the hand-off file ---------------------------------------

def _scope_env(monkeypatch):
    monkeypatch.setenv("GH_APP_ID", "123")
    monkeypatch.setenv("GH_APP_INSTALLATION_ID", "456")
    monkeypatch.setenv("GH_APP_SEC", UNPARSEABLE_PEM)


def test_missing_repositories_refused(monkeypatch):
    _scope_env(monkeypatch)
    with pytest.raises(SystemExit) as exc:
        mod.main([])
    assert exc.value.code == 3


def test_all_requires_yes(monkeypatch):
    _scope_env(monkeypatch)
    with pytest.raises(SystemExit) as exc:
        mod.main(["--all"])
    assert exc.value.code == 3


def test_write_token_file_is_owner_only(tmp_path):
    target = tmp_path / "nested" / "token"
    mod.write_token_file(target, "ghs_example")
    assert target.read_text(encoding="utf-8").strip() == "ghs_example"
    mode = stat.S_IMODE(target.stat().st_mode)
    assert mode == 0o600
