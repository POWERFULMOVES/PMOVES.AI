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
3. An inventory guard: any new redactor-shaped function (or inline ``re.sub``
   URL mask) under pmoves/services that is not listed here fails the suite, so a
   new copy cannot land unchecked.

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
    "clip-embed/app.py": "_redact_url",
    "flute-gateway/bpm_encoder_worker.py": "_redact_url",
    "flute-gateway/decoded_consumer.py": "_redact_url",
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
    "flute-gateway/main.py": ("services.common.nats_client", "redact_url"),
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
    "nats://svc-user:pa@ss@nats:4222",        # '@' in password (split-on-first-@ copies)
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
                    "tok@", "u:p", "U:P", "pa@ss", "p@ss")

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
    assert not _inline_url_masks(tree), f"{rel}: inline re.sub URL mask reintroduced"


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
# 3. Inventory guard
# --------------------------------------------------------------------------- #

_REDACTOR_NAME = re.compile(r"redact\w*url|url\w*redact|safe_url|mask\w*url", re.IGNORECASE)
_SKIP_DIRS = {"tests", "test", "__pycache__", ".venv", "venv", "node_modules", "site-packages"}


def _inline_url_masks(tree: ast.Module) -> list[int]:
    hits = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "sub"
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "re" and n.args
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)
                and "://" in n.args[0].value and "@" in n.args[0].value):
            hits.append(n.lineno)
    return hits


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
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and _REDACTOR_NAME.search(n.name):
                found.add((rel, n.name))
        for line in _inline_url_masks(tree):
            found.add((rel, f"<re.sub@{line}>"))
    return found


KNOWN = (
    {(rel, name) for rel, name in LOCAL_COPIES.items()}
    | {(rel, name) for rel, name in STRICTER.items()}
    | {(SHARED_PATH, "redact_url"), ("voice-relay/main.py", "_redact_url")}  # shared + fail-closed fallback
)


def test_inventory_every_redactor_is_checked():
    found = _scan()
    unknown = sorted(found - KNOWN)
    missing = sorted(KNOWN - found)
    assert not unknown, (
        "New URL redactor(s) under pmoves/services. Import services.common.nats_client.redact_url "
        "if the image ships services/common; otherwise make it a faithful copy and add it to "
        f"LOCAL_COPIES in this file: {unknown}"
    )
    assert not missing, f"Listed redactor(s) no longer found -- update this file: {missing}"
