"""Every NATS-URL redactor under pmoves/services must behave like the shared one.

``pmoves/services/common/nats_client.py::redact_url`` is the reference. Services
whose image ships ``services/common`` import it; the rest carry a FAITHFUL COPY
(their images are built from the service directory alone, so the import would
fail at runtime). Copies drift, and a drifted redactor leaks credentials into
logs -- that is how 15 of 16 redactors came to leak (#3388 follow-up).

This module pins three things:

1. Each local copy is the shared function, both by AST and by behaviour on every
   shape below. Loaded by AST extraction, so no service module (and none of its
   heavy dependencies) is imported.
2. Each shared-import site really binds the shared function, and voice-relay's
   no-common fallback fails CLOSED.
3. Connect-failure logging: every ``_scrub_exc`` copy is identical and never
   echoes userinfo, and each listed connect site passes its exception through
   ``_scrub_exc`` (or ``type(e).__name__``) before it reaches a log or a raised
   message. nats-py hands ws:// and wss:// URLs to aiohttp, whose error text
   quotes the URL with its userinfo, so ``log(redacted_url, exc)`` still leaks.
4. An inventory guard over **pmoves/services only** (other trees are not
   scanned): any redactor-shaped function -- by name (redact / sanitiz / scrub /
   strip_cred / safe_url / mask..url), by shape (splits on "@" in a function that
   also handles "://"), or a ``re.compile`` / ``re.sub`` pattern containing "@" --
   that is not listed here fails the suite, so a new copy cannot land unchecked.
   Synthetic evasion fixtures prove each detector trips.

Credentials below are fake.
"""

from __future__ import annotations

import ast
import re
import warnings
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from pmoves.services.common import nats_client as nc_mod

SERVICES = Path(__file__).resolve().parents[2] / "services"
SHARED_PATH = "common/nats_client.py"
SHARED = nc_mod.redact_url

# path (relative to pmoves/services) -> local function name. These images do
# not ship services/common (evidence in the PR body for the #3388 follow-up).
LOCAL_COPIES = {
    "agent-zero/python/events/bus.py": "_redact_url",
    "clap-embed/app.py": "_redact_url",
    "gateway-agent/nats_integration.py": "_redact_url",
    "hf-agent/main.py": "_redact_url",
    "hf-research-agent/main.py": "_redact_url",
    "semantic-cache/chit_invalidation.py": "_redact_url",
    "shape-attestation-bridge/main.py": "_redact_url",
    "spark-shape-worker/main.py": "_redact_url",
    "wger-nats-bridge/main.py": "_redact_url",
}

# path -> (module the shared function is imported from, name it is bound to).
SHARED_IMPORTS = {
    "supaserch/app.py": ("services.common.nats_client", "_redact_url"),
    "flute-gateway/main.py": ("services.common.nats_client", "_redact_url"),
    "voice-relay/main.py": ("services.common.nats_client", "_redact_url"),
    "vllm_orchestrator/main.py": ("pmoves.services.common.nats_client", "_redact_url"),
}

# Documented stricter variant: drops the query string as well and redacts
# anything scheme-less outright. Accepted as long as it never echoes userinfo.
STRICTER = {"hi-rag-gateway-v2/geometry_bus.py": "_safe_url"}

# The 25 shapes from test_nats_client.py::_REDACT_CASES (inputs only -- the
# expected output is whatever the shared function returns) ...
SHARED_SHAPES = [
    "", None,
    "nats://nats.example:4222", "nats:4222", "localhost",
    "nats://pmoves:secret@nats.example:4222", "nats://u:p@host:4222", "nats://tok@host",
    "tls://u:p@h:4443", "ws://u:p@h:80/path", "wss://u:p@h", "nats://u:p%40x@host:4222",
    "nats://u:p@x@host:4222", "nats://u:p@[::1]:4222", "NATS://U:P@Host:4222",
    "svc-user:s3cr3t@nats:4222", "tok@nats:4222", "u:p@[::1]:4222",
    "nats://u:pa/ss@host:4222", "nats://u:pa#ss@host:4222", "nats://u:pa?ss@host:4222",
    "nats://a:4222,nats://u:p@b:4222", "nats://u:p@host:notaport", "svc-user:s3cr3t@nats:notaport",
]
# ... plus the gaps Phase 0 found in the old copies.
EXTRA_SHAPES = [
    "nats://s3cr3t-token@nats:4222",          # token-only (kept by 3 old copies)
    "s3cr3t-token@nats:4222",                 # scheme-less token
    "svc-user:p@ss@nats:4222",                # '@' in a scheme-less password
    # '@' in password (split-on-first-@ copies). The text before the inner '@'
    # must be on SYNTHETIC_TEST_PASSWORDS in test_no_hardcoded_nats_credentials,
    # or that repo-wide scan reads this fixture as a committed credential.
    "nats://svc-user:s3cr3t@x@nats:4222",
    "svc-user:pa/ss@nats:4222",               # scheme-less, unescaped '/'
    "nats://u:p@a:4222,nats://u:p@b:4222",    # comma list, creds on both
    "nats://u:p@host:99999",                  # port out of range -> ValueError in urlsplit
    "nats://:s3cr3t@host:4222",               # password with empty username
    "@host:4222",                             # empty userinfo
    "tls://svc-user:s3cr3t@[::1]:4443/x?y=1#f",
    "nats://host:4222?token=abc",             # no userinfo: query kept by the shared fn
    "nats://u:p@host",                        # userinfo, no port
]
SHAPES = SHARED_SHAPES + EXTRA_SHAPES

SECRET_FRAGMENTS = ("secret", "s3cr3t", "svc-user", "pa/ss", "pa#ss", "pa?ss", "p%40x",
                    "tok@", "u:p", "U:P", "s3cr3t@x", "p@ss")

_HELPER_NAMES = {"_strip_userinfo"}
_CONST_NAMES = {"_REDACTED", "_ASSUMED_SCHEME"}


def _tree(rel: str) -> tuple[str, ast.Module]:
    src = (SERVICES / rel).read_text(encoding="utf-8")
    return src, ast.parse(src)


def _module_defs(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def _module_consts(tree: ast.Module) -> dict[str, object]:
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant):
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id in _CONST_NAMES:
                    out[t.id] = n.value.value
    return out


def _normalized(fn: ast.FunctionDef) -> str:
    """AST dump of *fn*'s args and body, minus name, docstring and annotations."""
    body = list(fn.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    args = fn.args
    for a in args.posonlyargs + args.args + args.kwonlyargs:
        a.annotation = None  # ``str`` vs ``str | None`` changes nothing at runtime
    return ast.dump(args) + "|" + "|".join(ast.dump(n) for n in body)


def _load(rel: str, name: str):
    """Exec just the redactor, its helper and constants -- never the service module."""
    src, tree = _tree(rel)
    chunks = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and (n.name == name or n.name in _HELPER_NAMES):
            chunks.append(ast.get_source_segment(src, n))
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in _CONST_NAMES
                                                for t in n.targets):
            chunks.append(ast.get_source_segment(src, n))
    ns = {"urlsplit": urlsplit, "urlunsplit": urlunsplit}
    exec(compile("from __future__ import annotations\n" + "\n".join(chunks), f"<{rel}>", "exec"), ns)
    return ns[name]


def _assert_no_credential(raw, out):
    if raw and "@" in raw:
        assert "@" not in out, (raw, out)
        for frag in SECRET_FRAGMENTS:
            if frag in raw:
                assert frag not in out, (raw, out, frag)


# --------------------------------------------------------------------------- #
# 1. Local copies
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("rel", sorted(LOCAL_COPIES))
def test_local_copy_is_the_shared_function(rel):
    """Same AST as the shared redact_url + _strip_userinfo, same constants, same imports."""
    name = LOCAL_COPIES[rel]
    _, shared_tree = _tree(SHARED_PATH)
    _, tree = _tree(rel)
    shared_defs, defs = _module_defs(shared_tree), _module_defs(tree)

    assert name in defs, f"{rel}: {name} is not a module-level function"
    assert _normalized(defs[name]) == _normalized(shared_defs["redact_url"]), \
        f"{rel}::{name} has drifted from common/nats_client.py::redact_url"
    assert "_strip_userinfo" in defs, f"{rel}: _strip_userinfo helper missing"
    assert _normalized(defs["_strip_userinfo"]) == _normalized(shared_defs["_strip_userinfo"]), \
        f"{rel}::_strip_userinfo has drifted"
    assert _module_consts(tree) == _module_consts(shared_tree), f"{rel}: _REDACTED/_ASSUMED_SCHEME drifted"

    imported = {a.name for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "urllib.parse"
                for a in n.names if a.asname is None}
    assert {"urlsplit", "urlunsplit"} <= imported, f"{rel}: copy needs urlsplit/urlunsplit imported"


@pytest.mark.parametrize("rel", sorted(LOCAL_COPIES))
def test_local_copy_matches_shared_output(rel):
    fn = _load(rel, LOCAL_COPIES[rel])
    for raw in SHAPES:
        expected = SHARED(raw)
        out = fn(raw)
        assert out == expected, (rel, raw, out, expected)
        _assert_no_credential(raw, out)


def test_shared_function_itself_never_leaks_on_extra_shapes():
    for raw in SHAPES:
        _assert_no_credential(raw, SHARED(raw))


# --------------------------------------------------------------------------- #
# 2. Shared-import sites and the stricter variant
# --------------------------------------------------------------------------- #

def _binds_shared(tree: ast.Module, module: str, bound: str) -> bool:
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module == module:
            for a in n.names:
                if a.name == "redact_url" and (a.asname or a.name) == bound:
                    return True
    return False


@pytest.mark.parametrize("rel", sorted(SHARED_IMPORTS))
def test_shared_import_site_binds_the_shared_function(rel):
    module, bound = SHARED_IMPORTS[rel]
    _, tree = _tree(rel)
    assert _binds_shared(tree, module, bound), f"{rel}: does not import redact_url from {module} as {bound}"
    # No module-level def may shadow the import.
    assert bound not in _module_defs(tree), f"{rel}: a local def {bound} shadows the shared import"
    # No inline regex mask may come back.
    assert not [f for f in _findings(tree) if f.startswith("<re.sub")], f"{rel}: inline re.sub URL mask reintroduced"


@pytest.mark.parametrize("rel", ["flute-gateway/main.py", "voice-relay/main.py"])
def test_nats_url_redacted_goes_through_the_shared_name(rel):
    _, bound = SHARED_IMPORTS[rel]
    _, tree = _tree(rel)
    assigns = [n for n in tree.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == "NATS_URL_REDACTED" for t in n.targets)]
    assert len(assigns) == 1, rel
    call = assigns[0].value
    assert isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == bound, \
        f"{rel}: NATS_URL_REDACTED must be {bound}(NATS_URL)"


def _voice_relay_fallback():
    src, tree = _tree("voice-relay/main.py")
    for n in tree.body:
        if not isinstance(n, ast.Try):
            continue
        if not _binds_shared(ast.Module(body=n.body, type_ignores=[]), "services.common.nats_client", "_redact_url"):
            continue
        for h in n.handlers:
            for d in h.body:
                if isinstance(d, ast.FunctionDef) and d.name == "_redact_url":
                    ns: dict = {}
                    code = "from __future__ import annotations\n" + ast.get_source_segment(src, d)
                    exec(compile(code, "<voice-relay fallback>", "exec"), ns)
                    return ns["_redact_url"]
    raise AssertionError("voice-relay: guarded shared import with a _redact_url fallback not found")


def test_voice_relay_fallback_fails_closed():
    fn = _voice_relay_fallback()
    for raw in SHAPES:
        out = fn(raw)
        if raw and "@" in raw:
            assert out == "<redacted>", (raw, out)
        else:
            assert out == raw


@pytest.mark.parametrize("rel", sorted(STRICTER))
def test_stricter_variant_never_echoes_userinfo(rel):
    """geometry_bus._safe_url is NOT a copy: it also drops the query and redacts every
    scheme-less value. Its outputs may differ from the shared function's (it also
    drops IPv6 brackets -- a display bug, not a leak); what is pinned is that it
    never raises and never echoes userinfo."""
    fn = _load(rel, STRICTER[rel])
    for raw in SHAPES:
        _assert_no_credential(raw, fn(raw))


# --------------------------------------------------------------------------- #
# 3. Connect-failure exception scrubbing
# --------------------------------------------------------------------------- #

SCRUB_COPIES = [
    "supaserch/app.py",
    "voice-relay/main.py",
    "flute-gateway/main.py",
    "agent-zero/python/events/bus.py",
    "gateway-agent/nats_integration.py",
    "semantic-cache/chit_invalidation.py",
]
_SCRUB_REF = SCRUB_COPIES[0]

# (path, function, extra exception-carrying parameter names). Inside each, every
# exception caught around a ``.connect(`` / ``announce_service(`` call, anything
# assigned from it, and any ``error_cb`` lambda argument may reach a log call or
# a raised message only through ``_scrub_exc(...)`` or ``type(...).__name__``.
CONNECT_SITES = [
    ("supaserch/app.py", "_connect_nats", ()),
    ("voice-relay/main.py", "_nats_resilience_loop", ()),
    ("flute-gateway/main.py", "lifespan", ()),
    ("agent-zero/python/events/bus.py", "connect", ()),
    ("agent-zero/python/events/bus.py", "_on_error", ("error",)),
    ("gateway-agent/nats_integration.py", "connect", ()),
    ("semantic-cache/chit_invalidation.py", "_connect_nats", ()),
]

# Error text as aiohttp / nats-py produce it, all with fake credentials.
_HOSTILE_URLS = [
    "wss://svc-user:s3cr3t@nats.example:443/",
    "ws://svc-user:pa/ss@nats.example:80",
    "nats://s3cr3t-token@nats.example:4222",
    "svc-user:s3cr3t@nats:4222",
    "nats://svc-user:s3cr3t@x@nats.example:4222",
]


def _scrub_messages(url):
    return [
        f"400, message='Bad Request', url='{url}'",          # aiohttp ClientResponseError
        url,                                                  # aiohttp InvalidURL(url)
        f"Cannot connect to host for URL({url!r})",
        f"nats: no servers available for connection [{url}]",
    ]


def _load_scrub(rel: str):
    src, tree = _tree(rel)
    chunks = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name == "_scrub_exc":
            chunks.append(ast.get_source_segment(src, n))
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "_URL_USERINFO_RX"
                                                for t in n.targets):
            chunks.append(ast.get_source_segment(src, n))
    ns = {"re": re, "_redact_url": SHARED}
    exec(compile("\n".join(chunks), f"<{rel} _scrub_exc>", "exec"), ns)
    return ns["_scrub_exc"]


def _rx_pattern(tree: ast.Module):
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "_URL_USERINFO_RX" for t in n.targets):
            return ast.dump(n.value)
    return None


@pytest.mark.parametrize("rel", SCRUB_COPIES)
def test_scrub_exc_copies_are_identical(rel):
    _, ref = _tree(_SCRUB_REF)
    _, tree = _tree(rel)
    assert "_scrub_exc" in _module_defs(tree), f"{rel}: _scrub_exc missing"
    assert _normalized(_module_defs(tree)["_scrub_exc"]) == _normalized(_module_defs(ref)["_scrub_exc"]), \
        f"{rel}::_scrub_exc drifted from {_SCRUB_REF}"
    assert _rx_pattern(tree) is not None and _rx_pattern(tree) == _rx_pattern(ref), f"{rel}: _URL_USERINFO_RX drifted"


@pytest.mark.parametrize("rel", SCRUB_COPIES)
def test_scrub_exc_never_echoes_userinfo(rel):
    scrub = _load_scrub(rel)
    for url in _HOSTILE_URLS:
        for msg in _scrub_messages(url):
            for given in (url, None):  # with and without the URL being known
                out = scrub(RuntimeError(msg), given)
                assert out.startswith("RuntimeError"), out
                for frag in SECRET_FRAGMENTS + ("s3cr3t-token", "s3cr3t@x"):
                    if frag in url:
                        assert frag not in out, (rel, msg, given, out, frag)
    # Benign text survives, so the log is still useful.
    assert scrub(OSError("Connection refused"), "nats://u:p@h:4222") == "OSError: Connection refused"
    assert scrub(ValueError(""), None) == "ValueError"


_SAFE_WRAPPERS = {"_scrub_exc", "type"}


def _func(tree: ast.Module, name: str):
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return n
    raise AssertionError(f"function {name} not found")


def _try_touches_connect(node: ast.Try) -> bool:
    for b in node.body:
        for c in ast.walk(b):
            if isinstance(c, ast.Call):
                f = c.func
                attr = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                if attr in ("connect", "announce_service"):
                    return True
    return False


def _tainted_names(fn, extra) -> set[str]:
    names = set(extra)
    for n in ast.walk(fn):
        if isinstance(n, ast.Try) and _try_touches_connect(n):
            names |= {h.name for h in n.handlers if h.name}
        if isinstance(n, ast.keyword) and n.arg == "error_cb" and isinstance(n.value, ast.Lambda):
            names |= {a.arg for a in n.value.args.args}
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "error_cb" and isinstance(v, ast.Lambda):
                    names |= {a.arg for a in v.args.args}
    changed = True
    while changed:  # last_exc = exc
        changed = False
        for n in ast.walk(fn):
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Name) and n.value.id in names:
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id not in names:
                        names.add(t.id)
                        changed = True
    return names


def _unsafe_uses(node, names):
    """Name nodes in *names* reachable from *node* without passing a safe wrapper."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_WRAPPERS:
        return []
    if isinstance(node, ast.Name) and node.id in names:
        return [node]
    out = []
    for child in ast.iter_child_nodes(node):
        out += _unsafe_uses(child, names)
    return out


def connect_site_violations(src: str, func: str, extra=()) -> tuple[set[str], list[int]]:
    fn = _func(ast.parse(src), func)
    names = _tainted_names(fn, extra)
    bad = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in _SAFE_WRAPPERS):
            for arg in list(n.args) + [k.value for k in n.keywords]:
                bad += [u.lineno for u in _unsafe_uses(arg, names)]
    return names, sorted(set(bad))


@pytest.mark.parametrize("rel,func,extra", CONNECT_SITES, ids=[f"{r}::{f}" for r, f, _ in CONNECT_SITES])
def test_connect_failure_logs_scrub_the_exception(rel, func, extra):
    src, _ = _tree(rel)
    names, bad = connect_site_violations(src, func, extra)
    assert names, f"{rel}::{func}: no connect-failure exception found -- site list is stale"
    assert not bad, f"{rel}::{func}: exception reaches a call unscrubbed at line(s) {bad}; wrap it in _scrub_exc(exc, url)"


def test_connect_site_check_trips_on_the_old_form():
    old = (
        "async def go(url):\n"
        "    try:\n"
        "        await nc.connect(url)\n"
        "    except Exception as exc:\n"
        "        logger.warning('Failed to connect to NATS at %s: %s', _redact_url(url), exc)\n"
    )
    assert connect_site_violations(old, "go")[1] == [5]
    fixed = old.replace(", exc)", ", _scrub_exc(exc, url))")
    assert connect_site_violations(fixed, "go")[1] == []


# --------------------------------------------------------------------------- #
# 4. Inventory guard (pmoves/services only)
# --------------------------------------------------------------------------- #

_REDACTOR_NAME = re.compile(r"redact|sanitiz|scrub|strip_cred|safe_url|mask\w*url", re.IGNORECASE)
_SKIP_DIRS = {"tests", "test", "__pycache__", ".venv", "venv", "node_modules", "site-packages"}


def _is_str(node, pred) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and pred(node.value)


def _findings(tree: ast.Module) -> set[str]:
    """Labels of redactor-shaped code in *tree* (function names, or ``<re.X:scope>``)."""
    found: set[str] = set()
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}

    def scope(node) -> str:
        cur = node
        while cur in parents:
            cur = parents[cur]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return cur.name
            if isinstance(cur, ast.Assign) and parents.get(cur) is tree:
                t = cur.targets[0]
                return t.id if isinstance(t, ast.Name) else "<module>"
        return "<module>"

    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _REDACTOR_NAME.search(n.name):
                found.add(n.name)
            mentions_scheme = any(_is_str(c, lambda v: "://" in v) for c in ast.walk(n))
            splits_at = any(
                isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                and c.func.attr in ("split", "rsplit", "partition", "rpartition")
                and c.args and _is_str(c.args[0], lambda v: v == "@")
                for c in ast.walk(n)
            )
            if mentions_scheme and splits_at:
                found.add(n.name)
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr in ("compile", "sub", "subn")
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "re"
                and n.args and _is_str(n.args[0], lambda v: "@" in v)):
            found.add(f"<re.{n.func.attr}:{scope(n)}>")
    return found


def _scan() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for path in SERVICES.rglob("*.py"):
        rel_parts = path.relative_to(SERVICES).parts
        if any(p in _SKIP_DIRS for p in rel_parts[:-1]) or path.name.startswith("test_"):
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)  # other services' escapes are not our concern
                tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        rel = "/".join(rel_parts)
        found |= {(rel, label) for label in _findings(tree)}
    return found


# Matches that are NOT URL redactors, checked by hand and listed so the guard
# stays quiet about them (and loud if they change shape or move).
NOT_URL_REDACTORS = {
    ("agent-zero/security/hooks/audit_log.py", "_scrub_secrets"),        # dict scrubber for audit records
    ("hi-rag-gateway-v2/security.py", "_redact_sensitive"),              # sha256 digest of IPs
    ("hi-rag-gateway-v2/security.py", "_sanitize_fetch_path"),           # path sanitiser
    ("pinokio_bridge/app.py", "<re.compile:create_app>"),                # _ARGV_ITEM_RE argv allowlist ("@" is an allowed char)
}

KNOWN = (
    {(rel, name) for rel, name in LOCAL_COPIES.items()}
    | {(rel, name) for rel, name in STRICTER.items()}
    | {(SHARED_PATH, "redact_url"), ("voice-relay/main.py", "_redact_url")}  # shared + fail-closed fallback
    | {(rel, "_scrub_exc") for rel in SCRUB_COPIES}
    | {(rel, "<re.compile:_URL_USERINFO_RX>") for rel in SCRUB_COPIES}
    | NOT_URL_REDACTORS
)


def test_inventory_every_redactor_is_checked():
    found = _scan()
    unknown = sorted(found - KNOWN)
    missing = sorted(KNOWN - found)
    assert not unknown, (
        "New URL redactor(s) under pmoves/services. Import services.common.nats_client.redact_url "
        "if the image ships services/common; otherwise make it a faithful copy and add it to "
        f"LOCAL_COPIES in this file (or NOT_URL_REDACTORS if it is not one): {unknown}"
    )
    assert not missing, f"Listed redactor(s) no longer found -- update this file: {missing}"


# Each of these evades the original name-only guard; every one must now trip.
_EVASIONS = {
    "sanitize_name": "def _sanitize_url(u):\n    return u\n",
    "scrub_name": "def _scrub_creds(u):\n    return u\n",
    "strip_cred_name": "def _strip_credentials(u):\n    return u\n",
    "redact_dsn_name": "def redact_dsn(d):\n    return d\n",
    "compiled_rx_sub": (
        "import re\n_RX = re.compile(r'//[^@]+@')\n"
        "def clean(u):\n    return _RX.sub('//', u)\n"
    ),
    "inline_re_sub": "import re\ndef clean(u):\n    return re.sub(r'[^/]+@', '', u)\n",
    "old_hf_agent_split": (
        "def tidy(url):\n"
        "    if '://' in url:\n"
        "        scheme, rest = url.split('://', 1)\n"
        "        if '@' in rest:\n"
        "            return f\"{scheme}://***@{rest.split('@', 1)[1]}\"\n"
        "    return url\n"
    ),
    "partition_at": "def host_of(u):\n    _, _, h = u.partition('://')[2].rpartition('@')\n    return h\n",
}


@pytest.mark.parametrize("name", sorted(_EVASIONS))
def test_guard_trips_on_evasion_fixture(name):
    assert _findings(ast.parse(_EVASIONS[name])), f"guard missed evasion form {name!r}"


def test_guard_ignores_unrelated_code():
    benign = (
        "import re\n_WORD = re.compile(r'\\w+')\n"
        "def add(a, b):\n    return a + b\n"
        "def split_csv(s):\n    return s.split(',')\n"
        "def base(u):\n    return u.split('://', 1)[0]\n"
    )
    assert _findings(ast.parse(benign)) == set()
