"""Unit tests for pmoves/tools/chit_bundle_crypto.py (new module; FAKE keys only).

The behavioural guarantees -- the workflow never uploads an unsealed bundle,
the consumer never installs one -- are in test_secrets_bundle_sealed_upload.py.
These pin the envelope's own properties.
"""

from __future__ import annotations

import base64
import json

import pytest

from pmoves.tools import chit_bundle_crypto as cbc

KEY = "fake-bundle-key-for-tests-ONLY-not-real-0123456789"
AAD = {"repo": "o/r", "run_id": "1", "target": "b850", "workflow": "sync-secrets-local.yml"}
PT = b'{"points": [{"label": "X", "value": "414243"}]}'


@pytest.fixture(scope="module")
def env():
    return cbc.seal_bundle(PT, KEY, aad=AAD)


def test_round_trip(env):
    assert cbc.open_bundle(env, KEY, expect=AAD) == PT


def test_wrong_key(env):
    with pytest.raises(cbc.AuthenticationError):
        cbc.open_bundle(env, "x" * 40)


@pytest.mark.parametrize("field,value", [
    ("kid", "other-kid"),
    ("aad", {**AAD, "target": "spark"}),
    ("salt", base64.b64encode(b"\x00" * 16).decode()),
])
def test_every_bound_header_field_is_authenticated(env, field, value):
    bad = json.loads(json.dumps(env))
    bad[field] = value
    with pytest.raises(cbc.AuthenticationError):
        cbc.open_bundle(bad, KEY)


def test_kdf_downgrade_is_refused_before_derivation(env):
    bad = dict(env, kdf_iter=1000)
    with pytest.raises(cbc.EnvelopeError):
        cbc.open_bundle(bad, KEY)


def test_kdf_cpu_exhaustion_is_refused(env):
    with pytest.raises(cbc.EnvelopeError):
        cbc.validate_envelope(dict(env, kdf_iter=10**9))


def test_expected_binding_is_enforced(env):
    with pytest.raises(cbc.AadMismatchError):
        cbc.open_bundle(env, KEY, expect={"run_id": "2"})


def test_nonce_and_salt_are_fresh_per_seal():
    a = cbc.seal_bundle(PT, KEY, aad=AAD)
    b = cbc.seal_bundle(PT, KEY, aad=AAD)
    assert a["nonce"] != b["nonce"] and a["salt"] != b["salt"] and a["ct"] != b["ct"]


@pytest.mark.parametrize("encode", [
    lambda k: k.encode(),
    lambda k: k.encode().hex().encode(),
    lambda k: k.encode().hex().upper().encode(),
    lambda k: base64.b64encode(k.encode()),
])
def test_a_key_found_inside_the_plaintext_is_refused(encode):
    with pytest.raises(cbc.KeyInBundleError):
        cbc.seal_bundle(b'{"v": "' + encode(KEY) + b'"}', KEY, aad=AAD)


def test_a_short_key_is_refused():
    with pytest.raises(cbc.BundleCryptoError):
        cbc.seal_bundle(PT, "short", aad=AAD)


def test_kdf_matches_chit_security_conventions():
    from pmoves.tools import chit_security

    salt = b"\x01" * cbc.SALT_BYTES
    assert cbc._derive(KEY, salt, cbc.KDF_ITERATIONS) == chit_security._derive_key(KEY, salt, 32)


def test_load_key_never_reads_argv_and_fails_without_a_key(tmp_path):
    with pytest.raises(cbc.NoKeyError):
        cbc.load_key({})
    f = tmp_path / "k"
    f.write_text(KEY + "\n", encoding="utf-8")
    assert cbc.load_key({cbc.KEY_FILE_ENV: str(f)}) == KEY
    assert cbc.load_key({cbc.KEY_ENV: "env-wins-" + "x" * 30, cbc.KEY_FILE_ENV: str(f)}).startswith("env-wins-")


def test_cli_exit_codes(tmp_path, monkeypatch, capsys):
    src = tmp_path / "p.json"
    src.write_bytes(PT)
    out = tmp_path / "e.enc"
    monkeypatch.delenv(cbc.KEY_ENV, raising=False)
    monkeypatch.delenv(cbc.KEY_FILE_ENV, raising=False)
    args = ["seal", "--in", str(src), "--out", str(out), "--repo", "o/r", "--run-id", "1", "--target", "b850"]
    assert cbc.main(args) == cbc.EXIT_NO_KEY and not out.exists()
    monkeypatch.setenv(cbc.KEY_ENV, KEY)
    assert cbc.main(args) == cbc.EXIT_OK and out.exists()
    assert (out.stat().st_mode & 0o777) == 0o600
    back = tmp_path / "back.json"
    assert cbc.main(["open", "--in", str(out), "--out", str(back), "--expect-run-id", "1"]) == 0
    assert back.read_bytes() == PT
    assert cbc.main(["open", "--in", str(src), "--out", str(back)]) == cbc.EXIT_FAIL
    assert KEY not in capsys.readouterr().out
