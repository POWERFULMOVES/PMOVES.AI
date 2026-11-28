#!/usr/bin/env python3
"""Mint a per-agent cipher token and bind it into pmoves/.env.local, unseen.

The last mile #3143 left "out of band". The launchers (pm-cipher-token-bind.sh,
.ps1) read ``CIPHER_TOKEN_<AGENT>`` from ``pmoves/.env.local``; the minter
(mint_cipher_token.py, card-gated) prints the bearer by default. Between the two,
the only route was a human copying a secret through a terminal, the exact
transcript leak the minter's own ``--emit`` help warns about.

This joins them without the value ever leaving the process:

    mint_cipher_token.main()  --emit fd-->  os.pipe  -->  upsert .env.local

* Nothing about the token reaches stdout, stderr, argv or a temp path. stdout
  carries only names: the key written, the file and the agent.
* The minter runs IN PROCESS, loaded by path, so its card gate, scopes and
  Supabase insert are the ones that run, not a copy of them.
* The upsert touches exactly one line. Every other line, comment and line
  ending is kept byte-for-byte; the file is replaced atomically (temp file in
  the same directory, then os.replace) and created 0600 on POSIX.
* A key that already exists is refused unless ``--replace``. A second mint
  without that flag would leave two live rows for one agent. With it, the old
  row stays VALID in cipher_agent_tokens until ``make cipher-revoke-token``,
  and this tool says so.

Run it through the Make target, which loads the service key with with-env.sh:

    make -C pmoves cipher-token-provision AGENT=4090-claude [REPLACE=1]
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
from pathlib import Path

PMOVES_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = PMOVES_DIR / ".env.local"
MINTER = PMOVES_DIR / "scripts" / "mint_cipher_token.py"
TOKEN_RE = re.compile(r"^cipher_[0-9a-f]{32}$")
AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def env_key(agent: str) -> str:
    """The launcher's key spelling: CIPHER_TOKEN_ + agent upper, '-' -> '_'."""
    return "CIPHER_TOKEN_" + agent.upper().replace("-", "_")


def _key_line_index(lines: list[str], key: str) -> int | None:
    pat = re.compile(rf"^\s*(?:export\s+)?{re.escape(key)}\s*=")
    for i, line in enumerate(lines):
        if pat.match(line):
            return i
    return None


def _read(path: Path) -> str:
    # newline="" keeps CRLF intact: read_text() would fold every CRLF to LF
    # and the "one line touched" promise would rewrite the whole file.
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def has_key(path: Path, key: str) -> bool:
    if not path.exists():
        return False
    return _key_line_index(_read(path).splitlines(keepends=True), key) is not None


def upsert(path: Path, key: str, value: str) -> str:
    """Set ``key=value`` in a dotenv file, touching only that line.

    Returns "added" or "replaced". Keeps the file's dominant line ending.
    """
    text = _read(path) if path.exists() else ""
    lines = text.splitlines(keepends=True)
    eol = "\r\n" if "\r\n" in text else "\n"
    entry = f"{key}={value}"
    idx = _key_line_index(lines, key)
    if idx is None:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += eol
        lines.append(entry + eol)
        action = "added"
    else:
        old = lines[idx]
        ending = old[len(old.rstrip("\r\n")):] or eol
        lines[idx] = entry + ending
        action = "replaced"

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.provision.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write("".join(lines))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return action


def _load_minter():
    spec = importlib.util.spec_from_file_location("_pmoves_mint_cipher_token", MINTER)
    if spec is None or spec.loader is None:  # pragma: no cover - packaging guard
        raise ImportError(f"cannot load {MINTER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mint(agent: str, scopes: str, minter=None) -> tuple[int, str]:
    """Run the real minter with --emit fd into a pipe; return (rc, token)."""
    minter = minter or _load_minter()
    r, w = os.pipe()
    argv = sys.argv
    try:
        sys.argv = [str(MINTER), "--agent", agent, "--scopes", scopes,
                    "--emit", "fd", "--emit-fd", str(w)]
        rc = minter.main()
    finally:
        sys.argv = argv
        os.close(w)  # the minter dup()s and closes its copy; this ends the stream
    with os.fdopen(r, "r", encoding="utf-8") as fh:
        token = fh.read().strip()
    return rc, token


def main(argv: list[str] | None = None, minter=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--agent", required=True, help="signing-card agent_id, e.g. 4090-claude")
    ap.add_argument("--scopes", default="memory:read,memory:write")
    ap.add_argument("--env-file", default=str(DEFAULT_ENV_FILE))
    ap.add_argument("--replace", action="store_true",
                    help="overwrite an existing key (the old row stays valid until revoked)")
    args = ap.parse_args(argv)

    if not AGENT_RE.match(args.agent):
        print(f"error: agent id {args.agent!r} is not a card spelling "
              "(lowercase, digits, '-'): pass the signing-card agent_id", file=sys.stderr)
        return 2
    key = env_key(args.agent)
    env_file = Path(args.env_file)

    existed = has_key(env_file, key)
    if existed and not args.replace:
        print(f"refused: {key} is already set in {env_file}. Minting again would leave "
              "two live tokens for one agent. Bind the existing one (relaunch), or pass "
              "REPLACE=1 and then revoke the old row: "
              f"make -C pmoves cipher-revoke-token AGENT={args.agent}", file=sys.stderr)
        return 2

    rc, token = mint(args.agent, args.scopes, minter=minter)
    if rc != 0:
        print(f"error: mint failed (rc={rc}); {env_file} was not touched", file=sys.stderr)
        return rc
    if not TOKEN_RE.match(token):
        # Never echo it: a malformed value may still be a credential.
        print(f"error: the minter returned no well-formed cipher_ token "
              f"({len(token)} chars); {env_file} was not touched", file=sys.stderr)
        return 1

    action = upsert(env_file, key, token)
    del token
    print(f"PROVISIONED {key} ({action}) in {env_file} for agent {args.agent}")
    print("next: relaunch claude-pmoves so pm-cipher-token-bind exports it as "
          "CIPHER_API_TOKEN, then: make -C pmoves cipher-identity AGENT=" + args.agent)
    if existed:
        print("NOTE: the replaced token is still VALID until revoked: "
              f"make -C pmoves cipher-revoke-token AGENT={args.agent} TOKEN_UUID=<old> "
              "(DRY_RUN=1 lists rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
