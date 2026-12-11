#!/usr/bin/env python3
"""Mint a per-agent cipher token and bind it into pmoves/.env.local, unseen.

The last mile #3143 left "out of band". The launchers (pm-cipher-token-bind.sh,
.ps1) read ``CIPHER_TOKEN_<AGENT>`` from ``pmoves/.env.local``; the minter
(mint_cipher_token.py, card-gated) prints the bearer by default. Between the two,
the only route was a human copying a secret through a terminal, the exact
transcript leak the minter's own ``--emit`` help warns about.

This joins them without the value ever leaving the process:

    mint_cipher_token.main()  --emit fd-->  os.pipe  -->  upsert .env.local

* Nothing about the token reaches stdout, stderr or argv. stdout carries only
  names: the key written, the file and the agent. The one transient file it
  touches is the atomic-replace temp, named ``<env name>.<random>.provision.tmp``
  beside the target and created 0600. For ``.env.local`` that is
  ``.env.local.*``, inside the damage-control zero-access globs, so no agent can
  read it in the moment it exists.
* The agent must hold an ACTIVE signing card, read by the same loader the minter
  gates on (tools/cipher_identity.py). That accepts every card spelling
  (``coder_claw`` included) and still refuses a registry key such as
  ``claude_4090`` before anything is minted.
* If the bind fails after the mint succeeded, the token just minted is revoked
  (revoke_cipher_token.py narrowed to its token_uuid). Otherwise a live
  credential would be left with no local binding, and a retry would mint a
  second one.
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
import tempfile
import uuid
from pathlib import Path

PMOVES_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = PMOVES_DIR / ".env.local"
MINTER = PMOVES_DIR / "scripts" / "mint_cipher_token.py"
REVOKER = PMOVES_DIR / "scripts" / "revoke_cipher_token.py"
CARD_READER = PMOVES_DIR / "tools" / "cipher_identity.py"
TOKEN_RE = re.compile(r"^cipher_[0-9a-f]{32}$")
# HOST form. The minter's own default reads SUPABASE_REST_URL, and with-env.sh
# sets that to http://supabase-kong:8000/rest/v1 -- a compose-network name that
# no host resolver answers. This tool runs on the host, so it never inherits
# that value: --rest-url (make: REST_URL=) is the only way to point elsewhere,
# e.g. a split node whose Supabase lives on another machine.
DEFAULT_REST_URL = "http://localhost:8000/rest/v1"
REST_URL_ENV = "CIPHER_PROVISION_REST_URL"
AGENT_ENV = "CIPHER_PROVISION_AGENT"
SCOPES_ENV = "CIPHER_PROVISION_SCOPES"


def _load(path: Path, name: str):
    """Import a sibling script BY PATH (never via sys.path; see the minter)."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - packaging guard
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def active_cards() -> tuple[set[str], str | None]:
    """The active card agent_ids, from the reader the minter's own gate uses."""
    ci = _load(CARD_READER, "_pmoves_cipher_identity")
    cards, err = ci.load_active_card_agents(ci.CARDS)
    return set(cards or ()), err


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
    # Prefix is the target's own name, so the temp for .env.local is
    # .env.local.<random>.provision.tmp: inside the zero-access glob `.env.*`,
    # unpredictable, and created 0600 by mkstemp. A leading extra dot here once
    # put the bearer at a path no guard pattern matched.
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".provision.tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write("".join(lines))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return action


def _load_minter():
    return _load(MINTER, "_pmoves_mint_cipher_token")


def revoke_minted(agent: str, token: str, revoker=None, rest_url: str = DEFAULT_REST_URL) -> int:
    """Retire exactly the token just minted. auth.ts maps cipher_<hex> to this uuid."""
    token_uuid = str(uuid.UUID(hex=token[len("cipher_"):]))
    revoker = revoker or _load(REVOKER, "_pmoves_revoke_cipher_token")
    argv = sys.argv
    try:
        # The revoker never echoes token_uuid; it prints AGENT/REVOKED counts only.
        sys.argv = [str(REVOKER), "--agent", agent, "--token-uuid", token_uuid,
                    "--rest-url", rest_url]
        return revoker.main()
    finally:
        sys.argv = argv


def mint(agent: str, scopes: str, minter=None, rest_url: str = DEFAULT_REST_URL) -> tuple[int, str]:
    """Run the real minter with --emit fd into a pipe; return (rc, token)."""
    minter = minter or _load_minter()
    r, w = os.pipe()
    argv = sys.argv
    try:
        # --rest-url is ALWAYS passed: the minter's own default would read the
        # docker-internal SUPABASE_REST_URL. The service key is not in argv; the
        # minter reads it from the environment (the Make target puts exactly
        # that one variable there).
        sys.argv = [str(MINTER), "--agent", agent, "--scopes", scopes,
                    "--rest-url", rest_url, "--emit", "fd", "--emit-fd", str(w)]
        rc = minter.main()
    finally:
        sys.argv = argv
        os.close(w)  # the minter dup()s and closes its copy; this ends the stream
    with os.fdopen(r, "r", encoding="utf-8") as fh:
        token = fh.read().strip()
    return rc, token


def main(argv: list[str] | None = None, minter=None, cards=None, revoker=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Defaults come from the environment because that is how the Make target
    # passes them: never as recipe text a shell would parse (see the Makefile).
    ap.add_argument("--agent", default=os.environ.get(AGENT_ENV, ""),
                    help=f"this node's cipher_agent_id, e.g. b850-claude (env {AGENT_ENV})")
    ap.add_argument("--scopes", default=os.environ.get(SCOPES_ENV) or "memory:read,memory:write")
    ap.add_argument("--env-file", default=str(DEFAULT_ENV_FILE))
    ap.add_argument("--rest-url", default=os.environ.get(REST_URL_ENV) or DEFAULT_REST_URL,
                    help=f"Supabase REST base reachable FROM THIS HOST (default {DEFAULT_REST_URL}; "
                         f"env {REST_URL_ENV}; make REST_URL=). Never SUPABASE_REST_URL, "
                         "which with-env.sh sets to a compose-network name")
    ap.add_argument("--replace", action="store_true",
                    help="overwrite an existing key (the old row stays valid until revoked)")
    args = ap.parse_args(argv)
    if not args.agent:
        ap.error(f"--agent (or {AGENT_ENV}) is required")

    if cards is None:
        cards, card_err = active_cards()
        if card_err:
            print(f"error: cannot read the signing cards: {card_err}", file=sys.stderr)
            return 2
    if args.agent not in cards:
        print(f"error: {args.agent!r} has no ACTIVE signing card: pass the card agent_id "
              "(e.g. 4090-claude, not the registry key claude_4090)", file=sys.stderr)
        return 2
    key = env_key(args.agent)
    clash = sorted(c for c in cards if c != args.agent and env_key(c) == key)
    if clash:
        print(f"error: {key} would also be the key of {clash}; the launcher could not "
              "tell the two tokens apart", file=sys.stderr)
        return 2
    env_file = Path(args.env_file)

    existed = has_key(env_file, key)
    if existed and not args.replace:
        print(f"refused: {key} is already set in {env_file}. Minting again would leave "
              "two live tokens for one agent. Bind the existing one (relaunch), or pass "
              "REPLACE=1 and then revoke the old row: "
              f"make -C pmoves cipher-revoke-token AGENT={args.agent}", file=sys.stderr)
        return 2

    rc, token = mint(args.agent, args.scopes, minter=minter, rest_url=args.rest_url)
    if rc != 0:
        print(f"error: mint failed (rc={rc}); {env_file} was not touched", file=sys.stderr)
        return rc
    if not TOKEN_RE.match(token):
        # Never echo it: a malformed value may still be a credential.
        print(f"error: the minter returned no well-formed cipher_ token "
              f"({len(token)} chars); {env_file} was not touched", file=sys.stderr)
        return 1

    try:
        action = upsert(env_file, key, token)
    except OSError as e:
        rrc = revoke_minted(args.agent, token, revoker=revoker, rest_url=args.rest_url)
        del token
        outcome = ("the token just minted was revoked" if rrc == 0 else
                   f"the token just minted could NOT be revoked (rc={rrc}); retire it: "
                   f"make -C pmoves cipher-revoke-token AGENT={args.agent}")
        print(f"error: could not bind {key} into {env_file} "
              f"({type(e).__name__}: {e.strerror or 'write failed'}); {outcome}", file=sys.stderr)
        return 1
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
