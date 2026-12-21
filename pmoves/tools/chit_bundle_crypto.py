#!/usr/bin/env python3
"""Seal / open the CHIT secrets bundle with real authenticated encryption.

WHY THIS EXISTS
---------------
``sync-secrets-local.yml`` uploaded ``env.cgp.json`` as a workflow artifact
(``chit-bundle-<target>-<run_id>``, 1-day retention) from 2026-05-26
(b99058d38) until this module. The repository is PUBLIC, so any signed-in
GitHub account has read access to its artifacts. The bundle values were only
``base64.b16encode``-d (``pmoves.chit._hex_encode``; that module's own header
says "NOT ENCRYPTION ... trivially reversible"), and the bundle carried
CHIT_PASSPHRASE -- the fallback for both ``chit_security._get_signing_key`` and
``_get_encryption_key``. A workflow comment ("upload encrypted CGP bundle") and
SECRETS_DISTRIBUTION_PATTERNS.md ("bundles are CHIT-encrypted") said otherwise.

``chit_security.encrypt_anchors`` cannot be reused: it encrypts constellation
anchor floats, never secret values. This module encrypts the WHOLE bundle file.

THE ENVELOPE (v1)
-----------------
::

    {
      "format":   "pmoves.chit.bundle.sealed",
      "v":        1,
      "alg":      "AES-256-GCM",
      "kdf":      "PBKDF2-HMAC-SHA256",
      "kdf_iter": 600000,
      "kid":      "chit-bundle-v1",
      "salt":     "<b64, 16 random bytes>",
      "nonce":    "<b64, 12 random bytes>",
      "aad":      {"repo": ..., "run_id": ..., "target": ..., "workflow": ...},
      "ct":       "<b64, ciphertext || 16-byte GCM tag>"
    }

* KDF parameters match ``chit_security._derive_key`` (PBKDF2-HMAC-SHA256,
  600 000 iterations, 32-byte key, 16-byte salt). A test pins the two together.
* The GCM associated data is the canonical JSON of every header field except
  ``nonce`` and ``ct`` -- so ``aad`` (run_id, target, ...) is bound, and so are
  ``kid``, ``alg`` and ``kdf_iter``. Editing any of them fails authentication.
* ``open_bundle`` refuses a ``kdf_iter`` below 600 000 (downgrade) or above
  10 000 000 (CPU exhaustion) BEFORE deriving anything.

KEY RULES
---------
* The key comes from ``CHIT_BUNDLE_KEY`` (or a file named by
  ``CHIT_BUNDLE_KEY_FILE``). It is read from the environment or a file, never
  from argv, which is visible in the process table.
* The key must never be inside the bundle it seals. ``seal_bundle`` refuses
  when the key's raw, hex (either case) or base64 form appears in the
  plaintext -- which catches reusing ANY bundled secret (CHIT_PASSPHRASE,
  CHIT_ENCRYPTION_KEY, a provider key) as the bundle key, not just a row
  literally named CHIT_BUNDLE_KEY.
* Fewer than 32 characters is refused: this is a machine secret, not a
  passphrase (``openssl rand -base64 32``).

This module never prints a key or a plaintext value. Its only dependency
beyond the stdlib is ``cryptography`` (already required by chit_security), and
it does not import the ``pmoves`` package, so a consumer node can run it by
path: ``python pmoves/tools/chit_bundle_crypto.py open ...``.

Exit codes (CLI): 0 ok, 1 refused / authentication failed / bad input,
3 no key configured (the caller decides: the producer skips the upload,
the consumer refuses to install).
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

FORMAT = "pmoves.chit.bundle.sealed"
VERSION = 1
ALG = "AES-256-GCM"
KDF = "PBKDF2-HMAC-SHA256"
# Same parameters as pmoves/tools/chit_security.py::_derive_key.
KDF_ITERATIONS = 600_000
MAX_KDF_ITERATIONS = 10_000_000
KEY_BYTES = 32
SALT_BYTES = 16
NONCE_BYTES = 12
TAG_BYTES = 16
MIN_KEY_CHARS = 32

KEY_ENV = "CHIT_BUNDLE_KEY"
KEY_FILE_ENV = "CHIT_BUNDLE_KEY_FILE"
KID_ENV = "CHIT_BUNDLE_KEY_ID"
DEFAULT_KID = "chit-bundle-v1"

AAD_FIELDS = ("repo", "run_id", "target", "workflow")
DEFAULT_WORKFLOW = "sync-secrets-local.yml"
SEALED_NAME = "env.cgp.json.enc"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_NO_KEY = 3


class BundleCryptoError(Exception):
    """Base class. Messages never contain key or plaintext material."""


class NoKeyError(BundleCryptoError):
    """No bundle key is configured."""


class KeyInBundleError(BundleCryptoError):
    """The sealing key appears inside the plaintext it would seal."""


class EnvelopeError(BundleCryptoError):
    """The envelope is malformed, of an unknown version, or out of policy."""


class AuthenticationError(BundleCryptoError):
    """GCM authentication failed: wrong key, or ciphertext / header altered."""


class AadMismatchError(BundleCryptoError):
    """The envelope authenticated but names a different run / target / repo."""


def _crypto():
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from cryptography.exceptions import InvalidTag
    except ImportError as exc:  # fail closed: never fall back to anything weaker
        raise BundleCryptoError(
            "the 'cryptography' package is required to seal/open the CHIT bundle "
            "(uv pip install cryptography); refusing to continue without it"
        ) from exc
    return hashes, AESGCM, PBKDF2HMAC, InvalidTag


def _derive(key: str, salt: bytes, iterations: int) -> bytes:
    hashes, _, PBKDF2HMAC, _ = _crypto()
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=KEY_BYTES, salt=salt,
                     iterations=iterations)
    return kdf.derive(key.encode("utf-8"))


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _associated_data(env: Mapping[str, Any]) -> bytes:
    """Everything in the header except nonce and ct, canonically encoded."""
    return _canon({k: env[k] for k in
                   ("format", "v", "alg", "kdf", "kdf_iter", "kid", "salt", "aad")})


def _normalise_aad(aad: Mapping[str, Any]) -> Dict[str, str]:
    missing = [f for f in AAD_FIELDS if not str(aad.get(f, "")).strip()]
    if missing:
        raise EnvelopeError(f"AAD field(s) missing or empty: {missing}")
    extra = sorted(set(aad) - set(AAD_FIELDS))
    if extra:
        raise EnvelopeError(f"unknown AAD field(s): {extra}")
    return {f: str(aad[f]) for f in AAD_FIELDS}


def load_key(environ: Optional[Mapping[str, str]] = None,
             key_file: Optional[os.PathLike] = None) -> str:
    """Resolve the bundle key: CHIT_BUNDLE_KEY, then a key file.

    ``key_file`` (explicit) wins over ``CHIT_BUNDLE_KEY_FILE``. Surrounding
    whitespace is stripped (a trailing newline in a key file is not key
    material). Raises ``NoKeyError`` when nothing is configured.
    """
    env = os.environ if environ is None else environ
    val = (env.get(KEY_ENV) or "").strip()
    if not val:
        path = key_file or env.get(KEY_FILE_ENV)
        if path:
            p = Path(path)
            if p.is_file():
                val = p.read_text(encoding="utf-8").strip()
    if not val:
        raise NoKeyError(
            f"no bundle key: set {KEY_ENV} (or {KEY_FILE_ENV} to a 0600 file holding it)"
        )
    return val


def _check_key_strength(key: str) -> None:
    if len(key) < MIN_KEY_CHARS:
        raise BundleCryptoError(
            f"bundle key is {len(key)} characters; at least {MIN_KEY_CHARS} required "
            "(generate one with: openssl rand -base64 32)"
        )


def key_appears_in(plaintext: bytes, key: str) -> bool:
    """Does the key occur in the plaintext raw, hex-encoded or base64-encoded?

    The CGP bundle stores values as base16 (``pmoves.chit._hex_encode``), so a
    key equal to any bundled secret shows up as its hex form.
    """
    raw = key.encode("utf-8")
    hexed = binascii.hexlify(raw)
    forms = {raw, hexed, hexed.upper(), base64.b64encode(raw)}
    return any(f and f in plaintext for f in forms)


def seal_bundle(plaintext: bytes, key: str, *, aad: Mapping[str, Any],
                kid: str = DEFAULT_KID) -> Dict[str, Any]:
    """Encrypt ``plaintext`` into a v1 envelope bound to ``aad``."""
    _check_key_strength(key)
    if key_appears_in(plaintext, key):
        raise KeyInBundleError(
            "the bundle key occurs inside the bundle it would seal (raw, hex or "
            "base64). The sealing key must be a dedicated secret that is NOT in the "
            "allowlist -- reusing CHIT_PASSPHRASE / CHIT_ENCRYPTION_KEY / any bundled "
            "value would ship the key with the ciphertext. Refusing."
        )
    kid = (kid or DEFAULT_KID).strip() or DEFAULT_KID
    _, AESGCM, _, _ = _crypto()
    salt = os.urandom(SALT_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    env: Dict[str, Any] = {
        "format": FORMAT,
        "v": VERSION,
        "alg": ALG,
        "kdf": KDF,
        "kdf_iter": KDF_ITERATIONS,
        "kid": kid,
        "salt": base64.b64encode(salt).decode("ascii"),
        "aad": _normalise_aad(aad),
    }
    ct = AESGCM(_derive(key, salt, KDF_ITERATIONS)).encrypt(
        nonce, plaintext, _associated_data(env))
    env["nonce"] = base64.b64encode(nonce).decode("ascii")
    env["ct"] = base64.b64encode(ct).decode("ascii")
    return env


def _b64(env: Mapping[str, Any], field: str, *, exact: Optional[int] = None,
         minimum: int = 0) -> bytes:
    try:
        out = base64.b64decode(str(env[field]), validate=True)
    except (KeyError, binascii.Error, ValueError) as exc:
        raise EnvelopeError(f"field {field!r} missing or not base64") from exc
    if exact is not None and len(out) != exact:
        raise EnvelopeError(f"field {field!r} is {len(out)} bytes, expected {exact}")
    if len(out) < minimum:
        raise EnvelopeError(f"field {field!r} is {len(out)} bytes, expected >= {minimum}")
    return out


def validate_envelope(env: Any) -> None:
    """Structural + policy checks, done BEFORE any key derivation."""
    if not isinstance(env, dict):
        raise EnvelopeError("envelope is not a JSON object")
    if env.get("format") != FORMAT:
        raise EnvelopeError(
            f"not a sealed CHIT bundle (format={env.get('format')!r}). A plaintext / "
            "hex-only env.cgp.json is refused: artifacts must be sealed."
        )
    if env.get("v") != VERSION:
        raise EnvelopeError(f"unsupported envelope version {env.get('v')!r} (this reader: {VERSION})")
    if env.get("alg") != ALG or env.get("kdf") != KDF:
        raise EnvelopeError(f"unsupported alg/kdf {env.get('alg')!r}/{env.get('kdf')!r}")
    it = env.get("kdf_iter")
    if not isinstance(it, int) or isinstance(it, bool) or not (KDF_ITERATIONS <= it <= MAX_KDF_ITERATIONS):
        raise EnvelopeError(
            f"kdf_iter {it!r} outside policy [{KDF_ITERATIONS}, {MAX_KDF_ITERATIONS}]")
    if not isinstance(env.get("kid"), str) or not env["kid"]:
        raise EnvelopeError("kid missing")
    if not isinstance(env.get("aad"), dict):
        raise EnvelopeError("aad missing or not an object")
    _normalise_aad(env["aad"])
    _b64(env, "salt", exact=SALT_BYTES)
    _b64(env, "nonce", exact=NONCE_BYTES)
    _b64(env, "ct", minimum=TAG_BYTES)


def open_bundle(env: Mapping[str, Any], key: str, *,
                expect: Optional[Mapping[str, Any]] = None) -> bytes:
    """Authenticate and decrypt; then check the bound AAD against ``expect``."""
    validate_envelope(env)
    _, AESGCM, _, InvalidTag = _crypto()
    salt = _b64(env, "salt", exact=SALT_BYTES)
    nonce = _b64(env, "nonce", exact=NONCE_BYTES)
    ct = _b64(env, "ct", minimum=TAG_BYTES)
    try:
        pt = AESGCM(_derive(key, salt, int(env["kdf_iter"]))).decrypt(
            nonce, ct, _associated_data(env))
    except InvalidTag as exc:
        raise AuthenticationError(
            "authentication failed: wrong bundle key, or the ciphertext or header "
            "(aad / kid / kdf_iter) was altered"
        ) from exc
    for field, want in (expect or {}).items():
        if want is None or str(want) == "":
            continue
        got = env["aad"].get(field)
        if str(got) != str(want):
            raise AadMismatchError(
                f"envelope is bound to {field}={got!r}, expected {want!r} -- refusing "
                "a bundle sealed for a different run/target/repo"
            )
    return pt


def _write_private(path: Path, data: bytes) -> None:
    """Create/replace ``path`` with mode 0600 from the first byte."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass  # Windows
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _cmd_seal(args: argparse.Namespace) -> int:
    key = load_key(key_file=args.key_file)
    plaintext = Path(args.input).read_bytes()
    aad = {"repo": args.repo, "run_id": args.run_id, "target": args.target,
           "workflow": args.workflow}
    kid = args.kid or os.environ.get(KID_ENV) or DEFAULT_KID
    env = seal_bundle(plaintext, key, aad=aad, kid=kid)
    # Self-check before anything leaves the runner: the envelope must open
    # with the same key to the same bytes, under the same binding.
    if open_bundle(env, key, expect=aad) != plaintext:
        raise BundleCryptoError("self-check failed: sealed envelope did not round-trip")
    _write_private(Path(args.output), json.dumps(env, indent=2).encode("utf-8"))
    print(f"sealed {len(plaintext)} bytes -> {args.output} "
          f"(alg={ALG}, kid={env['kid']}, run_id={aad['run_id']}, target={aad['target']})")
    return EXIT_OK


def _cmd_open(args: argparse.Namespace) -> int:
    try:
        env = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EnvelopeError(f"cannot read envelope: {type(exc).__name__}") from exc
    validate_envelope(env)  # policy errors before we even look for a key
    key = load_key(key_file=args.key_file)
    expect = {"repo": args.expect_repo, "run_id": args.expect_run_id,
              "target": args.expect_target, "workflow": args.expect_workflow}
    pt = open_bundle(env, key, expect=expect)
    _write_private(Path(args.output), pt)
    print(f"opened {len(pt)} bytes -> {args.output} (kid={env['kid']}, "
          f"run_id={env['aad']['run_id']}, target={env['aad']['target']})")
    return EXIT_OK


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="Seal / open the CHIT secrets bundle (AES-256-GCM).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("seal", help="encrypt a plaintext bundle into a v1 envelope")
    s.add_argument("--in", dest="input", required=True)
    s.add_argument("--out", dest="output", required=True)
    s.add_argument("--repo", required=True)
    s.add_argument("--run-id", required=True)
    s.add_argument("--target", required=True)
    s.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    s.add_argument("--kid", default=None)
    s.add_argument("--key-file", default=None, help=f"overrides {KEY_FILE_ENV}; {KEY_ENV} still wins")
    s.set_defaults(fn=_cmd_seal)

    o = sub.add_parser("open", help="authenticate + decrypt a v1 envelope")
    o.add_argument("--in", dest="input", required=True)
    o.add_argument("--out", dest="output", required=True)
    o.add_argument("--expect-run-id", default=None)
    o.add_argument("--expect-target", default=None)
    o.add_argument("--expect-repo", default=None)
    o.add_argument("--expect-workflow", default=DEFAULT_WORKFLOW)
    o.add_argument("--key-file", default=None, help=f"overrides {KEY_FILE_ENV}; {KEY_ENV} still wins")
    o.set_defaults(fn=_cmd_open)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except NoKeyError as exc:
        print(f"NO-KEY: {exc}", file=sys.stderr)
        return EXIT_NO_KEY
    except (BundleCryptoError, OSError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
