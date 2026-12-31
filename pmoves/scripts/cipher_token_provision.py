#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyyaml"]
# ///
"""Mint THIS node's cipher token and bind it into pmoves/.env.local, unseen.

The last mile #3143 left "out of band". The launchers (pm-cipher-token-bind.sh,
.ps1) read ``CIPHER_TOKEN_<AGENT>`` from ``pmoves/.env.local``; the minter
(mint_cipher_token.py, card-gated) prints the bearer by default. Between the two,
the only route was a human copying a secret through a terminal, the exact
transcript leak the minter's own ``--emit`` help warns about.

This joins them without the value ever leaving the process:

    mint_cipher_token.main()  --emit fd-->  os.pipe  -->  env_local_key set (stdin)

ORDER, all of it under one lock (``<env file>.provision.lock``):

 1. AGENT shape, ACTIVE signing card, and membership in THIS node's declared
    ``cipher_agent_id`` set (node-vocabulary.yaml via tools/node_identity.py).
    A card alone is attribution, not authorisation to mint here: the #3540 help
    text said ``AGENT=4090-claude``, which on knuckles minted a live row for a
    foreign identity that nothing on this node reads.
 2. Control probe: POST ``initialize`` to the cipher URL the launcher uses, with
    a fabricated, never-minted bearer. 401/403 means the server enforces and
    the real probe in step 6 can discriminate. 200 (fail-open) or no answer
    means the probe cannot measure anything, so the run stops here, exit 3,
    before a row exists.
 3. Read the existing binding in-process. Refuse if it exists without
    ``--replace``. With ``--replace`` the old bearer's token_uuid is computed
    here (auth.ts maps ``cipher_<hex>`` to ``uuid(hex)``) and never printed.
 4. Mint (in process, --emit fd into a pipe, host-form --rest-url).
 5. Bind through tools/env_local_key.py ``set``, the Known Road for this file:
    audit row, timestamped backup, symlink written THROUGH, mode and owner kept.
 6. Probe again with the NEW bearer. Only the status code is printed.
 7. Pass: with ``--replace``, revoke the OLD uuid only (``--token-uuid``; the
    agent-wide filter is never reachable from here). Fail: revoke the NEW uuid
    and restore the previous binding through the same road.

* Nothing about any token reaches stdout, stderr or argv. Output is names,
  counts and status codes.
* The minter, revoker and env_local_key run IN PROCESS, loaded by path, so
  their gates are the ones that run, not copies of them.

EXIT: 0 provisioned and verified; 1 refused or rolled back (a finding);
2 usage / card refusal; 3 could not measure, NOTHING changed; 4 bound and
verified but env_local_key could not write its audit row.

Run it through the Make target, which hands python the service key and
nothing else from with-env.sh:

    make -C pmoves cipher-token-provision AGENT=b850-claude [REPLACE=1]
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

PMOVES_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PMOVES_DIR.parent
DEFAULT_ENV_FILE = PMOVES_DIR / ".env.local"
MINTER = PMOVES_DIR / "scripts" / "mint_cipher_token.py"
REVOKER = PMOVES_DIR / "scripts" / "revoke_cipher_token.py"
CARD_READER = PMOVES_DIR / "tools" / "cipher_identity.py"
NODE_IDENTITY = PMOVES_DIR / "tools" / "node_identity.py"
ENV_LOCAL_KEY = PMOVES_DIR / "tools" / "env_local_key.py"
MCP_JSON = REPO_ROOT / ".claude" / "mcp.json"
TOKEN_RE = re.compile(r"^cipher_[0-9a-f]{32}$")
# Every active card spelling (b850-claude, knuckles-kimi, coder_claw). Checked
# before anything else runs, so no later step ever handles a hostile string.
AGENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# HOST form. The minter's own default reads SUPABASE_REST_URL, and with-env.sh
# sets that to http://supabase-kong:8000/rest/v1 -- a compose-network name that
# no host resolver answers. This tool runs on the host, so it never inherits
# that value: --rest-url (make: REST_URL=) is the only way to point elsewhere,
# e.g. a split node whose Supabase lives on another machine.
DEFAULT_REST_URL = "http://localhost:8000/rest/v1"
REST_URL_ENV = "CIPHER_PROVISION_REST_URL"
AGENT_ENV = "CIPHER_PROVISION_AGENT"
SCOPES_ENV = "CIPHER_PROVISION_SCOPES"
PROBE_URL_ENV = "CIPHER_PROVISION_PROBE_URL"
# The roster entry claude-pmoves actually connects with on this node; the fleet
# entry (pmoves-cipher -> ${TS_Z890}) resolves tokens in ANOTHER node's store.
LAUNCHER_SERVER = "pmoves-cipher-local"
FALLBACK_PROBE_URL = "http://localhost:8105/mcp"
PROBE_TIMEOUT_S = 10

# Which launchers read CIPHER_TOKEN_<AGENT> (pm-cipher-token-bind.sh/.ps1).
# claude-code and kimi resolve their cipher_agent_id from node-vocabulary.yaml;
# CORRECTED 2026-12-30: this comment previously claimed "crush and hermes launchers
# never call the reader". Both do -- scripts/crush-pmoves:49 and
# scripts/hermes-pmoves:46 each source pm-cipher-token-bind.sh and call
# pm_cipher_token_bind. The variable was never the launcher: every *-pmoves launcher
# calls the reader, and pm_node_identity yields an id only when node-vocabulary.yaml
# declares one for that harness on this node. So a DECLARED agent is read and an
# undeclared one is not. READS_DECLARED / READS_WITH_OVERRIDE remain for the harnesses
# whose id comes from the vocabulary's default_identity rather than cipher_agent_id.
# Agent Zero alone has no consumer at all.
READS_DECLARED = frozenset({"claude-code", "kimi", "opencode"})
READS_WITH_OVERRIDE = frozenset({"codex", "kilo"})

EXIT_OK, EXIT_REFUSED, EXIT_USAGE, EXIT_UNMEASURABLE, EXIT_UNAUDITED = 0, 1, 2, 3, 4


class Locked(Exception):
    """Another provision run holds the lock for this env file."""


def _load(path: Path, name: str):
    """Import a sibling script BY PATH (never via sys.path; see the minter)."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - packaging guard
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    # Registered under its private name: @dataclass (node_identity.Node) looks
    # its module up in sys.modules while the class body executes.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _elk():
    return _load(ENV_LOCAL_KEY, "_pmoves_env_local_key")


def active_cards() -> tuple[set[str], str | None]:
    """The active card agent_ids, from the reader the minter's own gate uses."""
    ci = _load(CARD_READER, "_pmoves_cipher_identity")
    cards, err = ci.load_active_card_agents(ci.CARDS)
    return set(cards or ()), err


def node_cipher_agents() -> tuple[dict[str, str] | None, str]:
    """THIS node's declared cipher agentIds as {agent_id: harness}, and how the
    node was identified. None (with the reason) when the node itself cannot be
    identified -- distinct from an identified node that declares no ids.
    Never derived: node_identity reads node-vocabulary.yaml, nothing else."""
    try:
        ni = _load(NODE_IDENTITY, "_pmoves_node_identity")
        vocab = ni.load_vocabulary()
    except Exception as exc:  # noqa: BLE001 - reported as could-not-measure
        return None, f"cannot load the node vocabulary ({type(exc).__name__}: {exc})"
    node, how = ni.this_node(vocab)
    if node is None:
        return None, how
    entry = vocab[ni._norm(node)]
    agents = {str(a).strip(): h for h, a in entry.cipher_agent_id.items() if str(a).strip()}
    return agents, f"node {node!r} ({how})"


# The launcher binary for a harness. claude-code's launcher is claude-pmoves, not
# claude-code-pmoves; every other harness follows <harness>-pmoves.
_LAUNCHER_BY_HARNESS = {"claude-code": "claude-pmoves"}


def _launcher_name(harness: str | None) -> str:
    if not harness:
        return "the PMOVES launcher"
    return _LAUNCHER_BY_HARNESS.get(harness, f"{harness}-pmoves")


def reader_warning(agent: str, harness: str | None, env=None) -> str | None:
    """A minted token nothing reads is a live credential with no holder. Say so."""
    env = os.environ if env is None else env
    if agent.startswith("agent-zero") or harness == "agent-zero":
        return (f"WARNING: {agent!r} is an Agent Zero identity, and Agent Zero has no "
                "reader for CIPHER_TOKEN_* -- this token will be live and unused")
    if harness in READS_DECLARED:
        return None
    if harness in READS_WITH_OVERRIDE:
        if (env.get("PMOVES_CIPHER_AGENT_ID") or "").strip() == agent:
            return None
        return (f"WARNING: the {harness} launcher reads CIPHER_TOKEN_* only when "
                f"PMOVES_CIPHER_AGENT_ID={agent} is set at launch; node-vocabulary.yaml "
                f"declares no cipher_agent_id for {harness}; without it this token is unread")
    if harness is not None:
        # A non-None harness came from node_cipher_agents(), i.e. node-vocabulary.yaml
        # DOES declare this agent for this harness on this node. pm_node_identity will
        # resolve it and every *-pmoves launcher binds it, so the token will be read.
        return None
    return ("WARNING: node-vocabulary.yaml declares no cipher_agent_id for this agent "
            "on this node, so no launcher can resolve it; this token will be live "
            "and unused until one does")


def env_key(agent: str) -> str:
    """The launcher's key spelling: CIPHER_TOKEN_ + agent upper, '-' -> '_'."""
    return "CIPHER_TOKEN_" + agent.upper().replace("-", "_")


def token_uuid_of(token: str) -> str:
    """auth.ts maps cipher_<32 hex> to the dashed uuid stored as token_uuid."""
    return str(uuid.UUID(hex=token[len("cipher_"):]))


def launcher_probe_url() -> tuple[str | None, str]:
    """The URL the launcher's cipher entry dials, read from the roster."""
    try:
        doc = json.loads(MCP_JSON.read_text(encoding="utf-8"))
        url = doc["mcpServers"][LAUNCHER_SERVER]["url"]
    except (OSError, ValueError, KeyError, TypeError):
        return FALLBACK_PROBE_URL, f"{LAUNCHER_SERVER} not readable in {MCP_JSON.name}; default"
    url = os.path.expandvars(str(url))
    if "${" in url or "$" in url:
        return None, (f"{LAUNCHER_SERVER} url in {MCP_JSON.name} has an unset variable; "
                      "pass --probe-url (make PROBE_URL=)")
    return url, f"{LAUNCHER_SERVER} in {MCP_JSON.name}"


def probe_mcp(url: str, token: str, timeout: float = PROBE_TIMEOUT_S) -> int | None:
    """POST an MCP ``initialize`` with ``token`` as the bearer. Status code, or
    None when nothing answered. The body is never read, let alone printed."""
    body = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "cipher-token-provision", "version": "1"}},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as e:
        return int(e.code)
    except (urllib.error.URLError, OSError, ValueError):
        return None


@contextlib.contextmanager
def provision_lock(target: Path):
    """Exclusive, non-blocking lock covering read-binding -> mint -> bind ->
    probe -> revoke. A second run fails fast instead of minting a second row."""
    lock_path = target.with_name(target.name + ".provision.lock")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            if os.name == "nt":  # pragma: no cover - exercised on Windows only
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Locked(str(lock_path)) from exc
        yield lock_path
    finally:
        os.close(fd)  # closing the descriptor releases flock / msvcrt locks


def _load_minter():
    return _load(MINTER, "_pmoves_mint_cipher_token")


def revoke_minted(agent: str, token: str, revoker=None, rest_url: str = DEFAULT_REST_URL) -> int:
    """Retire exactly ONE token. Always narrowed by --token-uuid: the revoker's
    agent-wide filter would also take the token this run just bound."""
    tid = token_uuid_of(token)
    if not tid:  # pragma: no cover - uuid.UUID never yields empty; belt and braces
        raise ValueError("refusing an unnarrowed revoke")
    revoker = revoker or _load(REVOKER, "_pmoves_revoke_cipher_token")
    argv = sys.argv
    try:
        # The revoker never echoes token_uuid; it prints AGENT/REVOKED counts only.
        sys.argv = [str(REVOKER), "--agent", agent, "--token-uuid", tid,
                    "--rest-url", rest_url]
        return revoker.main()
    finally:
        sys.argv = argv


def _revoke_guarded(agent: str, token: str, revoker, rest_url: str) -> int | str:
    """revoke_minted, but an exception is a RESULT, not an abort: the callers
    are rollback paths that must finish. Returns the rc, or the exception class
    name (never its text, which a revoker could fill with a uuid)."""
    try:
        return revoke_minted(agent, token, revoker=revoker, rest_url=rest_url)
    except Exception as exc:  # noqa: BLE001 - reported by name by every caller
        return type(exc).__name__


def _rc_text(rc) -> str:
    return f"rc={rc}" if isinstance(rc, int) else f"raised {rc}"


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


def _elk_argv(env_file: Path, audit_log: str | None) -> list[str]:
    argv = ["--file", str(env_file)]
    if audit_log:
        argv += ["--audit-log", audit_log]
    return argv


def bind(env_file: Path, key: str, value: str, audit_log: str | None = None, elk=None) -> int:
    """env_local_key ``set``, value on stdin (never argv). Returns its exit code."""
    elk = elk or _elk()
    return elk.main(_elk_argv(env_file, audit_log) + ["set", key], stdin=io.StringIO(value + "\n"))


def unbind(env_file: Path, key: str, audit_log: str | None = None, elk=None) -> int:
    elk = elk or _elk()
    return elk.main(_elk_argv(env_file, audit_log) + ["unset", key])


def read_binding(env_file: Path, key: str, elk=None) -> tuple[str | None, str | None]:
    """(current value or None, refusal reason or None) under the LOADER's rule:
    only an unindented ``KEY=`` line is a definition (with-env.sh, env_local_key)."""
    elk = elk or _elk()
    try:
        target, _via = elk._resolve_target(env_file)
        data = elk._read(target)
    except (elk.Refused, elk.Unmeasurable) as exc:
        return None, str(exc)
    if data is None:
        return None, None
    lines = elk._split(data)
    defs, inert = elk._scan(lines, key)
    if len(defs) > 1:
        return None, f"{key} is defined {len(defs)} times in {env_file}; resolve by hand"
    if inert:
        return None, (f"{key} has an export-prefixed or indented form in {env_file} that "
                      "with-env.sh does not load; resolve by hand")
    if not defs:
        return None, None
    raw = lines[defs[0]].rstrip(b"\r\n").split(b"=", 1)[1]
    return raw.decode("utf-8", errors="replace").strip(), None


def main(argv: list[str] | None = None, minter=None, cards=None, revoker=None,
         node_agents=None, probe=None, elk=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Defaults come from the environment because that is how the Make target
    # passes them: never as recipe text a shell would parse (see the Makefile).
    ap.add_argument("--agent", default=os.environ.get(AGENT_ENV, ""),
                    help=f"this node's cipher_agent_id, e.g. b850-claude (env {AGENT_ENV})")
    ap.add_argument("--scopes", default=os.environ.get(SCOPES_ENV) or "memory:read,memory:write")
    ap.add_argument("--env-file", default=str(DEFAULT_ENV_FILE))
    ap.add_argument("--audit-log", default=None,
                    help="env_local_key audit log (default: its own, pmoves/data/audit/)")
    ap.add_argument("--rest-url", default=os.environ.get(REST_URL_ENV) or DEFAULT_REST_URL,
                    help=f"Supabase REST base reachable FROM THIS HOST (default {DEFAULT_REST_URL}; "
                         f"env {REST_URL_ENV}; make REST_URL=). Never SUPABASE_REST_URL, "
                         "which with-env.sh sets to a compose-network name")
    ap.add_argument("--probe-url", default=os.environ.get(PROBE_URL_ENV) or "",
                    help=f"cipher MCP endpoint to verify against (default: the {LAUNCHER_SERVER} "
                         f"url in .claude/mcp.json; env {PROBE_URL_ENV}; make PROBE_URL=)")
    ap.add_argument("--replace", action="store_true",
                    help="replace an existing binding; the OLD token is revoked by its uuid "
                         "only after the new one is bound and verified")
    args = ap.parse_args(argv)
    agent = args.agent

    # --- 1. who may be minted here -------------------------------------------
    if not agent:
        ap.error(f"--agent (or {AGENT_ENV}) is required")
    if not AGENT_RE.match(agent):
        # Never echo it: the shape check exists because the text may be hostile.
        print(f"refused: AGENT is not a card agent_id (need {AGENT_RE.pattern}; "
              f"got {len(agent)} chars); nothing ran", file=sys.stderr)
        return EXIT_USAGE
    if cards is None:
        cards, card_err = active_cards()
        if card_err:
            print(f"error: cannot read the signing cards: {card_err}", file=sys.stderr)
            return EXIT_USAGE
    if agent not in cards:
        print(f"error: {agent!r} has no ACTIVE signing card: pass the card agent_id "
              "(e.g. b850-claude, not the registry key claude_b850)", file=sys.stderr)
        return EXIT_USAGE
    if node_agents is None:
        node_agents, node_how = node_cipher_agents()
        if node_agents is None:
            print(f"could-not-measure: cannot identify this node's cipher agentIds: "
                  f"{node_how}; nothing was minted", file=sys.stderr)
            return EXIT_UNMEASURABLE
    else:
        node_how = "node (injected)"
    if agent not in node_agents:
        allowed = ", ".join(sorted(node_agents)) or "none declared"
        print(f"refused: {agent!r} is not a cipher_agent_id declared for this node "
              f"({node_how}); allowed: {allowed}. Mint a token on the node that "
              "identity runs on (node-vocabulary.yaml cipher_agent_id)", file=sys.stderr)
        return EXIT_REFUSED
    warning = reader_warning(agent, node_agents.get(agent))
    if warning:
        print(warning, file=sys.stderr)
    key = env_key(agent)
    clash = sorted(c for c in cards if c != agent and env_key(c) == key)
    if clash:
        print(f"error: {key} would also be the key of {clash}; the launcher could not "
              "tell the two tokens apart", file=sys.stderr)
        return EXIT_USAGE

    # --- 2. can the probe discriminate at all? (before any row exists) --------
    probe = probe or probe_mcp
    probe_url = args.probe_url
    if not probe_url:
        probe_url, probe_how = launcher_probe_url()
        if probe_url is None:
            print(f"could-not-measure: {probe_how}; nothing was minted", file=sys.stderr)
            return EXIT_UNMEASURABLE
    control = probe(probe_url, f"cipher_{uuid.uuid4().hex}")
    if control is None:
        print(f"could-not-measure: cipher at {probe_url} did not answer; the new token "
              "could not be verified, so nothing was minted (start cipher, or PROBE_URL=)",
              file=sys.stderr)
        return EXIT_UNMEASURABLE
    if control not in (401, 403):
        print(f"could-not-measure: cipher at {probe_url} answered {control} to a bearer "
              "that was never minted (expected 401), so a probe cannot tell a good token "
              "from a bad one; nothing was minted", file=sys.stderr)
        return EXIT_UNMEASURABLE

    elk = elk or _elk()
    env_file = Path(args.env_file)
    target = Path(os.path.realpath(env_file)) if env_file.is_symlink() else env_file
    try:
        lock_cm = provision_lock(target)
        lock_cm.__enter__()
    except Locked as exc:
        print(f"refused: another cipher-token-provision run holds {exc}; nothing was minted",
              file=sys.stderr)
        return EXIT_REFUSED
    except OSError as exc:
        print(f"could-not-measure: cannot open the provision lock beside {target} "
              f"({type(exc).__name__}); nothing was minted", file=sys.stderr)
        return EXIT_UNMEASURABLE
    try:
        return _locked(args, agent, key, env_file, probe_url, probe, minter, revoker, elk)
    finally:
        lock_cm.__exit__(None, None, None)


def _locked(args, agent, key, env_file, probe_url, probe, minter, revoker, elk) -> int:
    # --- 3. the existing binding, read in process ----------------------------
    old, why = read_binding(env_file, key, elk=elk)
    if why:
        print(f"refused: {why}; nothing was minted", file=sys.stderr)
        return EXIT_REFUSED
    existed = old is not None
    if existed and not args.replace:
        print(f"refused: {key} is already set in {env_file}. Minting again would leave "
              "two live tokens for one agent. Relaunch to bind the existing one, or pass "
              "REPLACE=1: the new token is bound and verified first, then ONLY the old "
              "token's row is revoked (by its uuid, in this run)", file=sys.stderr)
        return EXIT_USAGE
    if existed and not TOKEN_RE.match(old):
        print(f"refused: the current {key} value is not a cipher_<32 hex> bearer "
              f"({len(old)} chars), so the row to revoke cannot be identified. Remove it "
              f"first: make -C pmoves env-local-unset KEY={key}", file=sys.stderr)
        return EXIT_REFUSED

    # --- 4. mint -------------------------------------------------------------
    rc, token = mint(agent, args.scopes, minter=minter, rest_url=args.rest_url)
    if rc != 0:
        print(f"error: mint failed (rc={rc}); {env_file} was not touched", file=sys.stderr)
        return rc
    if not TOKEN_RE.match(token):
        # Never echo it: a malformed value may still be a credential.
        print(f"error: the minter returned no well-formed cipher_ token "
              f"({len(token)} chars); {env_file} was not touched", file=sys.stderr)
        return EXIT_REFUSED

    def retire_new(reason: str) -> str:
        rrc = _revoke_guarded(agent, token, revoker, args.rest_url)
        return (f"{reason}; the token just minted was revoked" if rrc == 0 else
                f"{reason}; the token just minted could NOT be revoked ({_rc_text(rrc)}) and its "
                f"row is still live with no binding -- count live rows with make -C pmoves "
                f"cipher-revoke-token AGENT={agent} DRY_RUN=1 (counts only; the listing "
                "never shows a uuid)")

    # --- 5. bind through the Known Road --------------------------------------
    brc = bind(env_file, key, token, audit_log=args.audit_log, elk=elk)
    if brc not in (EXIT_OK, EXIT_UNAUDITED):
        print(f"error: {retire_new(f'could not bind {key} into {env_file} (env_local_key rc={brc})')}",
              file=sys.stderr)
        return EXIT_REFUSED

    # --- 6. verify against the launcher's URL --------------------------------
    status = probe(probe_url, token)
    print(f"PROBE {probe_url} initialize -> {status if status is not None else 'no answer'}")
    if status != 200:
        why = f"the new token did not verify at {probe_url} " \
              f"({status if status is not None else 'no answer'})"
        # RESTORE FIRST, whatever revocation then does. The rejected bearer must
        # not stay bound because Supabase is slow or the revoker raised (Codex
        # P2 on #3576: revoke-then-restore left it bound on a read timeout).
        try:
            restore_rc = bind(env_file, key, old, audit_log=args.audit_log, elk=elk) if existed \
                else unbind(env_file, key, audit_log=args.audit_log, elk=elk)
        except Exception as exc:  # noqa: BLE001 - reported, then the revoke still runs
            restore_rc = f"{type(exc).__name__}"
        restored_ok = restore_rc in (EXIT_OK, EXIT_UNAUDITED)
        # env_local_key's backup of the file AS IT WAS before the restore: the
        # one place the new bearer now lives. Name only, never content.
        bak = getattr(elk, "_STATE", {}).get("backup") if restored_ok else None
        restored = (("the previous binding was restored" if existed else f"{key} was removed")
                    if restored_ok else
                    f"the previous binding could NOT be restored (env_local_key rc={restore_rc}); "
                    f"the REJECTED bearer is still bound -- the pre-run file is the newest "
                    f"{env_file.name}.bak-* beside it")
        rrc = _revoke_guarded(agent, token, revoker, args.rest_url)
        del token
        if rrc == 0:
            print(f"error: {why}; {restored}; the token just minted was revoked", file=sys.stderr)
            if not restored_ok:
                return EXIT_REFUSED
            return EXIT_UNMEASURABLE if status is None else EXIT_REFUSED
        where = (f"its bearer is in the backup {bak} beside {env_file}" if bak else
                 f"its bearer is in {env_file}" if not restored_ok else
                 f"its bearer is in the newest {env_file.name}.bak-* beside {env_file}")
        print(f"error: {why}; {restored}; the token just minted could NOT be revoked "
              f"({_rc_text(rrc)}) and its row is still live. The dry-run listing shows "
              f"counts only, never a uuid, so {where}: derive TOKEN_UUID from it "
              "OFF-transcript (cipher_<32 hex> -> dashed uuid) and run "
              f"make -C pmoves cipher-revoke-token AGENT={agent} TOKEN_UUID=<that uuid>",
              file=sys.stderr)
        return EXIT_UNMEASURABLE
    del token

    # --- 7. retire the replaced token, by uuid only ---------------------------
    print(f"PROVISIONED {key} in {env_file} for agent {agent} (verified)")
    rc_out = EXIT_UNAUDITED if brc == EXIT_UNAUDITED else EXIT_OK
    if existed:
        orc = _revoke_guarded(agent, old, revoker, args.rest_url)
        if orc != 0:
            print(f"error: the REPLACED token could not be revoked ({_rc_text(orc)}); it stays "
                  f"VALID. Its bearer is in the env_local_key backup of {env_file}; retire "
                  f"it with make -C pmoves cipher-revoke-token AGENT={agent} "
                  "TOKEN_UUID=<from it>", file=sys.stderr)
            rc_out = EXIT_REFUSED
        else:
            print("REPLACED: the previous token's row was revoked by its uuid "
                  "(auth.ts rejects it within its 60s cache)")
    print(f"next: relaunch {_launcher_name(node_agents.get(agent))} so "
          "pm-cipher-token-bind exports it as CIPHER_API_TOKEN, then: "
          "make -C pmoves cipher-identity AGENT=" + agent)
    return rc_out


if __name__ == "__main__":
    sys.exit(main())
