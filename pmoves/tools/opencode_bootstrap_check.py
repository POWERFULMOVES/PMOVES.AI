#!/usr/bin/env python3
"""Read-only bootstrap check for a PMOVES OpenCode V2 session: can THIS session,
as its PMOVES identity, use what ``.opencode/opencode.jsonc`` declares?

WHY THIS EXISTS, and why no existing target covers it
-----------------------------------------------------
Every item below already has an owner in this repo; none of the owners answers
the session's question, which is about OpenCode V2 specifically:

    session-check          can THIS process authenticate the Claude roster?
                           (``.claude/mcp.json``, ``${VAR}``; never contacts a
                           service, by its own contract)
    session-env-check.sh   a Claude Code SessionStart hook (no OpenCode hook)
    cipher_preflight.py    is cipher reachable -- one server, done carefully
    cli-check              is a host CLI installed -- not "is it V2"
    model-readiness        Ollama + TensorZero for Agent Zero, with a
                           ``docker exec`` fallback this check must not run
    skills-parity          which harness dir sees which skills -- one level
    flight-check/preflight run ``ensure-env-shared`` and topology gates

So this tool COMPOSES those owners instead of forking them: identity from
``node_identity.identity_record``, roster classification from
``session_check.classify``, MCP reachability from ``cipher_preflight.probe``,
version parsing from ``install_tools``, the pinned skills dir from
``skills_parity``, and the TensorZero/Ollama host forms from
``crush_configurator``. Only the OpenCode-specific glue is new: the V2 config
file, the ``{env:NAME}`` reference form, the ``mcp.servers`` entry shapes, and
the suit-to-Ollama-tag comparison.

WHAT IT NEVER DOES
------------------
It prints booleans and NAMES -- variable names, server names, identity names,
model tags -- never a value. It never runs docker, make, git-fetch or a shell
command other than ``opencode --version``. Every network call is a GET to a
local HTTP endpoint: the shared probe reads the status line and stops, and no
``initialize`` POST is sent. It opens exactly one env file, by KEY NAME only --
the per-agent token store ``pmoves/.env.local`` that ``pm-cipher-token-bind.sh``
reads -- and the value it finds there never leaves ``cipher_token_presence``.

EXIT CODES (the repo doctrine: 0 clean / 1 findings / 3 could-not-measure)
-------------------------------------------------------------------------
    0  every required item is green
    1  a required item is red
    3  a required item could not be measured (``--no-probe``)

Usage:
    make -C pmoves opencode-bootstrap-check
    python pmoves/tools/opencode_bootstrap_check.py [--json] [--no-probe]
        [--config PATH] [--harness opencode] [--timeout 3]
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import shutil
import socket
import sys
import urllib.error
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
_TOOLS = Path(__file__).resolve().parent
for _path in (str(_TOOLS), str(REPO_ROOT / "pmoves" / "scripts")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

# Every import below is a reuse, not a dependency added for convenience. Each
# module's own docstring says why it is the one owner of that answer.
import node_identity  # noqa: E402
import skills_parity  # noqa: E402
from crush_configurator import OLLAMA_SPEC, TENSORZERO_SPEC  # noqa: E402
from install_tools import _cli_version, _major  # noqa: E402
from session_check import classify as _classify  # noqa: E402

import cipher_preflight  # noqa: E402

HARNESS = "opencode"
#: V2 reads ``.opencode/opencode.jsonc`` (https://opencode.ai/docs/config).
V2_CONFIG = REPO_ROOT / ".opencode" / "opencode.jsonc"
#: The V1 location. V2 does not read it; its presence is worth saying.
V1_CONFIG = REPO_ROOT / ".opencode" / "config.json"
V2_MIN_MAJOR = 2

#: The dependencies a PMOVES OpenCode session declares (the brief's five).
#: Archon is deliberately absent: it is REST-only (fleet decision #2303; 0.6.0
#: has no MCP transport, PR #2943; ``a0-archon-bridge``: "Do not wire MCP
#: clients to Archon"), so it is probed as a REST dependency below, and a GET
#: to any ``/mcp`` path there answers 200 from the SPA catch-all.
REQUIRED_SERVERS = ("pmoves-cipher-local", "pmoves-nats-fleet", "agent-zero", "pmoves-hirag-mcp")
ARCHON_REST_PATH = "/api/health"
ARCHON_PORT_ENV = "ARCHON_API_PORT"  # the compose variable, per a0-archon-bridge
ARCHON_DEFAULT_PORT = 8091

#: OpenCode V2 discovery roots (https://opencode.ai/docs/skills), low to high.
GLOBAL_SKILL_DIRS = (
    "~/.config/opencode/skills",
    "~/.claude/skills",
    "~/.agents/skills",
)
PROJECT_SKILL_DIRS = (".opencode/skills", ".claude/skills", ".agents/skills")
_SKILL_SEARCH_DEPTH = 6  # "Search stops six directories below the source root."

_ENV_REF = re.compile(r"\{env:([A-Za-z_][A-Za-z0-9_]*)\}")
#: Verdicts of the shared probe in which SOMETHING answered HTTP. "401 is a
#: measurement" (cipher_preflight): the endpoint is up; access is another item.
_ANSWERED = frozenset({"ok", "unauthorized", "http_error", "redirect"})


# ---------------------------------------------------------------------------
# Output shape
# ---------------------------------------------------------------------------


@dataclass
class Line:
    """One reported item. ``detail`` carries names only, never a value.

    ``status`` is ``ok``, ``FAIL`` or ``skip`` (could not measure). ``required``
    decides the exit code: an advisory line can be red and the check still
    exits 0, so the dependency list stays exactly the brief's.
    """

    item: str
    status: str
    detail: str
    required: bool = True

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON form used by ``--json``."""
        return {"item": self.item, "status": self.status, "detail": self.detail, "required": self.required}


@dataclass
class Report:
    """The whole run: every line plus the resolved identity names."""

    lines: list[Line] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    def add(self, item: str, status: str, detail: str, required: bool = True) -> Line:
        """Append one line and return it."""
        line = Line(item, status, detail, required)
        self.lines.append(line)
        return line

    def exit_code(self) -> int:
        """0 clean / 1 a required item is red / 3 a required item was not measured."""
        if any(line.required and line.status == "skip" for line in self.lines):
            return 3
        if any(line.required and line.status == "FAIL" for line in self.lines):
            return 1
        return 0


# ---------------------------------------------------------------------------
# V2 config: JSONC and the {env:NAME} reference form
# ---------------------------------------------------------------------------


def _strip_comments(text: str) -> str:
    """Remove ``//`` and ``/* */`` comments outside strings."""
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        char = text[i]
        if in_string:
            out.append(char)
            if char == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if char == '"':
                in_string = False
            i += 1
            continue
        if char == '"':
            in_string = True
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    """Remove a comma whose next structural character closes an object or array."""
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        char = text[i]
        if in_string:
            out.append(char)
            if char == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if char == '"':
                in_string = False
            i += 1
            continue
        if char == '"':
            in_string = True
        elif char == ",":
            look = i + 1
            while look < n and text[look] in " \t\r\n":
                look += 1
            if look < n and text[look] in "}]":
                i += 1
                continue
        out.append(char)
        i += 1
    return "".join(out)


def jsonc_loads(text: str) -> Any:
    """Parse JSONC (comments, trailing commas). Plain JSON parses unchanged."""
    return json.loads(_strip_trailing_commas(_strip_comments(text)))


def load_v2_config(path: Path) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Return ``(config, why_unreadable)``. Never both, never neither."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"unreadable: {type(exc).__name__}"
    try:
        data = jsonc_loads(text)
    except json.JSONDecodeError as exc:
        return None, f"unparseable: {exc.msg} (line {exc.lineno})"
    if not isinstance(data, dict):
        return None, "top level is not an object"
    return data, None


def to_dollar(value: Any) -> Any:
    """Rewrite V2 ``{env:NAME}`` refs into the roster's ``${NAME}`` form.

    ``session_check.classify`` and ``cipher_preflight.probe`` both speak
    ``${NAME}``. Converting the reference -- not re-implementing the
    classification -- is what keeps one expander answering for both harnesses.
    """
    if isinstance(value, str):
        return _ENV_REF.sub(r"${\1}", value)
    if isinstance(value, list):
        return [to_dollar(item) for item in value]
    if isinstance(value, dict):
        return {key: to_dollar(item) for key, item in value.items()}
    return value


def v2_servers(config: Mapping[str, Any]) -> dict[str, Any]:
    """The ``mcp.servers`` object, or ``{}``. V2 puts nothing else under ``mcp``."""
    mcp = config.get("mcp")
    servers = mcp.get("servers") if isinstance(mcp, dict) else None
    return servers if isinstance(servers, dict) else {}


def classify_v2(entry: Mapping[str, Any], environ: Mapping[str, str]) -> tuple[list[str], list[str]]:
    """Return ``(unset, empty)`` variable NAMES one V2 server entry references.

    ``unset`` -- the variable is absent, so V2 substitutes ``""`` and the entry
    goes on the wire without it. ``empty`` -- it is set to an empty string.
    """
    view = {
        "url": to_dollar(entry.get("url") or ""),
        "headers": to_dollar(entry.get("headers") or {}),
        "env": to_dollar(entry.get("environment") or {}),
        "command": "",
        "args": to_dollar(list(entry.get("command") or [])),
    }
    return _classify(view, environ)


# ---------------------------------------------------------------------------
# Network: one seam, GET only
# ---------------------------------------------------------------------------


def http_get(url: str, timeout: float) -> tuple[Optional[int], Optional[bytes]]:
    """GET and return ``(status, body)``; ``(None, None)`` when nothing answered.

    Goes through ``cipher_preflight._urlopen`` -- the shared, redirect-refusing
    seam -- so a test that patches it takes the whole tool off the network.
    """
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        return None, None
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    except ValueError:
        return None, None
    try:
        with cipher_preflight._urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200))
            try:
                body = response.read(65536)
            except (OSError, socket.timeout, TimeoutError, http.client.HTTPException):
                # The status line arrived; a body that never ends (an SSE
                # stream) or died mid-read is not a reachability failure.
                body = None
            return status, body
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):
        return None, None


def reach_remote(entry: Mapping[str, Any], environ: Mapping[str, str], timeout: float) -> dict[str, Any]:
    """Probe one ``type: remote`` entry with the shared status-line-only probe.

    ``transport="sse"`` selects the probe's GET shape on purpose: this check is
    read-only, so it sends no MCP ``initialize`` POST. The row keeps the
    UNexpanded url -- the expanded one can carry a token in its path.
    """
    row = cipher_preflight.probe(
        to_dollar(entry.get("url") or ""),
        to_dollar(entry.get("headers") or {}),
        timeout=timeout,
        environ=environ,
        transport="sse",
    )
    return {
        "reachable": row.get("verdict") in _ANSWERED,
        "status": row.get("status"),
        "verdict": row.get("verdict"),
        "missing_env": sorted(row.get("missing_env") or []),
        "auth": row.get("auth"),
    }


def launchable_local(entry: Mapping[str, Any], root: Path) -> dict[str, Any]:
    """Can a ``type: local`` entry be STARTED? Nothing is started here.

    The executable must resolve on PATH, a declared ``cwd`` and every
    repo-relative ``./`` argument must exist, and the entry must not be
    ``disabled``. That is the honest ceiling for a read-only check: whether
    the server answers over stdio is only knowable by starting it.
    """
    command = [part for part in (entry.get("command") or []) if isinstance(part, str)]
    name = command[0] if command else ""
    binary = shutil.which(name) if name else None
    cwd = entry.get("cwd")
    cwd_ok = True if not isinstance(cwd, str) or not cwd else (root / cwd).exists()
    missing = [
        arg
        for arg in command[1:]
        if arg.startswith(("./", "../")) and not (root / arg).exists()
    ]
    return {
        "launchable": bool(binary) and cwd_ok and not missing and not entry.get("disabled"),
        "command": name,
        "resolved": binary is not None,
        "cwd_ok": cwd_ok,
        "missing_paths": missing,
        "disabled": bool(entry.get("disabled")),
    }


# ---------------------------------------------------------------------------
# Cipher token: presence only
# ---------------------------------------------------------------------------

_TOKEN_STORE = "pmoves/.env.local"
_WELL_FORMED = re.compile(r"^cipher_[0-9A-Za-z-]+$")


def store_key_for(agent_id: str) -> str:
    """The store key name ``pm-cipher-token-bind.sh`` derives: ``CIPHER_TOKEN_<ID>``.

    Same transform as the fragment's ``tr '[:lower:]-' '[:upper:]_'``: the id
    uppercased with every ``-`` turned into ``_``.
    """
    return "CIPHER_TOKEN_" + agent_id.replace("-", "_").upper()


def _clean_store_value(raw: str) -> str:
    """Apply the fragment's cleanups, in its order, to one store value.

    Mirrors ``pm-cipher-token-bind.sh`` line for line so the two cannot
    disagree about what a well-formed entry is: drop a trailing `` # comment``
    (whitespace-then-``#``; a ``#`` with no whitespace before it stays), trim,
    remove ONE ``"`` from each end, ONE ``'`` from each end, trim again. The
    result is classified by the caller and never returned to one that prints.
    """
    token = re.split(r"\s#", raw, maxsplit=1)[0] if re.search(r"\s#", raw) else raw
    token = token.strip()
    for quote in ('"', "'"):
        if token.startswith(quote):
            token = token[1:]
        if token.endswith(quote):
            token = token[:-1]
    return token.strip()


def read_store_key(env_file: Path, key: str) -> tuple[bool, str]:
    """Return ``(key_found, shape)`` for one KEY NAME in the token store.

    ``shape`` is ``well_formed``, ``malformed`` or ``not_prefixed`` when the
    key is found and ``absent`` when it is not. Only the first line whose name
    is EXACTLY *key* is read -- a fixed-string compare, so an id carrying ``.``
    or ``*`` is never a pattern -- the value is never expanded, evaluated or
    returned, and every other line is skipped without being kept.
    """
    try:
        with open(env_file, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                name, sep, raw = line.rstrip("\r\n").partition("=")
                if not sep or name.strip() != key:
                    continue
                token = _clean_store_value(raw)
                if _WELL_FORMED.match(token):
                    return True, "well_formed"
                return True, ("malformed" if token.startswith("cipher_") else "not_prefixed")
    except OSError:
        return False, "absent"
    return False, "absent"


def cipher_token_presence(
    agent_id: Optional[str],
    environ: Mapping[str, str],
    env_file: Path,
) -> dict[str, Any]:
    """Is a per-agent cipher bearer present for *agent_id*? Presence and form only.

    Two places, in the order the launcher resolves them. First the session
    environment: a ``cipher_``-prefixed ``CIPHER_API_TOKEN`` is the per-agent
    form ``auth.ts`` resolves by agent (``session-env-check.sh`` classifies it
    the same way); any other value is the node's shared ``bootstrap`` bearer.
    Then the store key the launcher binds from at launch.

    The returned dict holds booleans and names. The bearer itself is read
    inside ``read_store_key`` and dropped there.
    """
    result: dict[str, Any] = {
        "present": False,
        "source": None,
        "key_name": None,
        "env_form": "unset",
        "store_shape": None,
        "agent_id": agent_id,
    }
    carried = environ.get("CIPHER_API_TOKEN", "")
    if carried.startswith("cipher_"):
        result["env_form"] = "per-agent"
    elif carried:
        result["env_form"] = "bootstrap"

    if not agent_id:
        return result
    key = store_key_for(agent_id)
    result["key_name"] = key
    if result["env_form"] == "per-agent":
        result["present"] = True
        result["source"] = "session env (CIPHER_API_TOKEN)"
        return result
    found, shape = read_store_key(env_file, key)
    result["store_shape"] = shape if found else "absent"
    if found and shape == "well_formed":
        result["present"] = True
        result["source"] = f"store ({_TOKEN_STORE})"
    return result


def launcher_marker(environ: Mapping[str, str]) -> Optional[str]:
    """The launcher name a launcher-bound session exports, else None (a bare session)."""
    return environ.get("PMOVES_LAUNCHER_SESSION") or None


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------


def check_binary(root: Path, environ: Mapping[str, str], report: Report, manifest: Optional[Path] = None) -> None:
    """Is the OpenCode binary V2? Version comes from the cli_tools.yaml check command."""
    binary = shutil.which("opencode")
    if not binary:
        report.add("binary", "FAIL", "opencode not on PATH")
    else:
        check_cmd = "opencode --version"
        try:
            import yaml  # local import: one small read of the host-CLI manifest

            doc = yaml.safe_load(Path(manifest or REPO_ROOT / "pmoves" / "configs" / "cli_tools.yaml").read_text(encoding="utf-8"))
            declared = ((doc or {}).get("host_clis") or {}).get("opencode") or {}
            check_cmd = declared.get("check") or check_cmd
        except (OSError, ImportError, ValueError):
            pass
        line = _cli_version(check_cmd, binary)
        major = _major(line)
        if major is None:
            report.add("binary", "FAIL", f"opencode on PATH but `{check_cmd}` printed no version")
        elif major < V2_MIN_MAJOR:
            report.add("binary", "FAIL", f"opencode {line} (major {major} < {V2_MIN_MAJOR}: V1 cannot read the V2 config)")
        else:
            report.add("binary", "ok", f"{line} (V2: major {major} >= {V2_MIN_MAJOR})")
    if (root / ".opencode" / "config.json").exists():
        report.add("binary.v1-config", "FAIL", ".opencode/config.json exists; V2 does not read it (mcpServers is a V1 key)", required=False)


def check_identity(harness: str, report: Report) -> dict[str, Any]:
    """Does a node identity resolve for this harness? One resolver, never a restated map."""
    record = node_identity.identity_record(harness)
    names = {key: record.get(key) for key in ("node", "identity", "identity_name", "cipher_agent_id", "register_form")}
    report.facts["identity"] = names
    report.facts["identity_why"] = (record.get("why") or {}).get("identity")
    if record.get("ok"):
        report.add("identity", "ok", f"node={record.get('node')} identity={record.get('identity')} signs as {record.get('register_form')}")
    else:
        report.add("identity", "FAIL", f"unresolved: {(record.get('why') or {}).get('identity')}")
    if record.get("cipher_agent_id"):
        report.add("identity.cipher-id", "ok", f"cipher agentId {record.get('cipher_agent_id')}", required=False)
    else:
        report.add("identity.cipher-id", "FAIL", f"none: {(record.get('why') or {}).get('cipher_agent_id')}", required=False)
    return record


def check_cipher_token(record: Mapping[str, Any], environ: Mapping[str, str], root: Path, report: Report) -> None:
    """Is a per-agent cipher token present for the resolved agent? Never the value."""
    presence = cipher_token_presence(record.get("cipher_agent_id"), environ, root / _TOKEN_STORE)
    report.facts["cipher_token"] = {key: presence[key] for key in ("present", "source", "key_name", "env_form", "store_shape")}
    if presence["present"]:
        report.add("cipher_token", "ok", f"present for {record.get('cipher_agent_id')} via {presence['source']}")
        return
    if presence["env_form"] == "bootstrap":
        detail = "session carries the node's shared BOOTSTRAP bearer; memories would file under 'bootstrap'"
    elif presence["env_form"] == "unset" and presence["store_shape"] == "well_formed":
        detail = f"{presence['key_name']} is in the store but this session was not launched through opencode-pmoves"
    elif presence["store_shape"] in ("malformed", "not_prefixed"):
        detail = f"{presence['key_name']} in the store is not a well-formed cipher_ token (the launcher would refuse to bind it)"
    elif presence["key_name"]:
        detail = f"no {presence['key_name']} in {_TOKEN_STORE} and no per-agent CIPHER_API_TOKEN (operator: make -C pmoves cipher-token-provision AGENT={record.get('cipher_agent_id')})"
    else:
        detail = "no cipher agentId resolved, so there is no token to look up"
    report.add("cipher_token", "FAIL", detail)


def check_mcp(
    config: Mapping[str, Any],
    environ: Mapping[str, str],
    root: Path,
    timeout: float,
    probe_enabled: bool,
    report: Report,
) -> None:
    """Which servers the V2 config names, can this session supply their refs, is each reachable."""
    servers = v2_servers(config)
    report.facts["mcp_servers"] = sorted(servers)
    if not servers:
        report.add("mcp.config", "FAIL", "no mcp.servers in the V2 config")
    else:
        report.add("mcp.config", "ok", f"{len(servers)} named: {', '.join(sorted(servers))}")
    for name in REQUIRED_SERVERS:
        if name not in servers:
            report.add(f"mcp.{name}", "FAIL", "not named in the V2 config")
    for name in sorted(servers):
        entry = servers.get(name) or {}
        if not isinstance(entry, dict):
            report.add(f"mcp.{name}", "FAIL", "entry is not an object")
            continue
        required = name in REQUIRED_SERVERS
        unset, empty = classify_v2(entry, environ)
        refs = " ".join(
            part
            for part in (
                f"unset: {', '.join(unset)}" if unset else "",
                f"empty: {', '.join(empty)}" if empty else "",
            )
            if part
        )
        if entry.get("disabled"):
            report.add(f"mcp.{name}", "FAIL" if required else "ok", f"disabled by config{' (' + refs + ')' if refs else ''}", required=required)
            continue
        kind = entry.get("type")
        if kind == "remote":
            if not probe_enabled:
                report.add(f"mcp.{name}", "skip", "not probed (--no-probe)", required=required)
                continue
            row = reach_remote(entry, environ, timeout)
            tail = f" HTTP {row['status']}" if row["status"] is not None else ""
            note = f" ({refs})" if refs else ""
            if row["reachable"] and row["verdict"] == "unauthorized" and row.get("auth") == "presented":
                # A bearer WAS sent and the server refused it (401/403): the probe
                # proves routing, never credentials, and a required server whose
                # presented bearer was rejected cannot serve the session -- FAIL,
                # not ok (review finding, PR #3646). A 401 with NO bearer sent
                # (auth "none"/"unresolved"/"malformed") stays ok-with-note: the
                # unset/malformed credential is already diagnosed in refs.
                report.add(f"mcp.{name}", "FAIL" if required else "ok",
                           f"remote {entry.get('url')} answers{tail}:{row['verdict']} (bearer refused; probe proves routing, not credentials){note}",
                           required=required)
            elif row["reachable"]:
                report.add(f"mcp.{name}", "ok", f"remote {entry.get('url')} answers{tail}:{row['verdict']}{note}", required=required)
            else:
                why = f" missing {', '.join(row['missing_env'])}" if row["missing_env"] else f" {row['verdict']}"
                report.add(f"mcp.{name}", "FAIL", f"remote {entry.get('url')}{why}{note}", required=required)
        elif kind == "local":
            row = launchable_local(entry, root)
            why = []
            if not row["resolved"]:
                why.append(f"`{row['command']}` not on PATH")
            if not row["cwd_ok"]:
                why.append("cwd missing")
            if row["missing_paths"]:
                why.append("missing " + ", ".join(row["missing_paths"]))
            detail = f"local `{row['command']}` " + ("launchable" if row["launchable"] else "; ".join(why))
            report.add(f"mcp.{name}", "ok" if row["launchable"] else "FAIL", detail + (f" ({refs})" if refs else ""), required=required)
        else:
            report.add(f"mcp.{name}", "FAIL", f"type {kind!r} is neither 'local' nor 'remote'", required=required)


def archon_candidates(environ: Mapping[str, str]) -> list[str]:
    """Host ports Archon's REST API may be published on, most specific first.

    ``ARCHON_API_PORT`` is the compose variable (a0-archon-bridge); then the
    two ports the repo's own sources name for the same container -- 8091
    host-published by default, 3090 the container port CATALOG lists. Which
    one answers JSON is a per-node fact, so both are asked rather than either
    assumed, and the report says which answered.
    """
    ports = [(environ.get(ARCHON_PORT_ENV) or "").strip(), str(ARCHON_DEFAULT_PORT), "3090"]
    ordered: list[str] = []
    for port in ports:
        if port.isdigit() and port not in ordered:
            ordered.append(port)
    return ordered


def _archon_healthy(body: Optional[bytes]) -> Optional[str]:
    """The key a JSON health body reports ok under, or None when it does not."""
    try:
        payload = json.loads((body or b"").decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("ok") is True:
        return "ok:true"
    if payload.get("status") == "ok":
        return 'status:"ok"'
    return None


def check_archon_rest(environ: Mapping[str, str], timeout: float, probe_enabled: bool, report: Report) -> None:
    """Is Archon's REST API answering real JSON? It is a REST dependency, not an MCP server."""
    if not probe_enabled:
        report.add("archon-rest", "skip", "not probed (--no-probe)")
        return
    asked: list[str] = []
    for port in archon_candidates(environ):
        url = f"http://localhost:{port}{ARCHON_REST_PATH}"
        status, body = http_get(url, timeout)
        asked.append(f"{port}->{_code(status)}")
        if status == 200 and _archon_healthy(body):
            report.add(
                "archon-rest",
                "ok",
                f"{url} -> 200 JSON {_archon_healthy(body)} (REST-only per #2303; not an mcp.servers entry; asked {', '.join(asked)})",
            )
            return
        if status == 200:
            asked[-1] = f"{port}->200 not-JSON-ok"
    report.add(
        "archon-rest",
        "FAIL",
        f"no JSON ok from {ARCHON_REST_PATH} (asked {', '.join(asked)}). A bare 200 is the SPA catch-all, "
        "not the API (PR #3308)",
    )


def _base_origin(base: str) -> str:
    """``http://host:port`` of a base URL, without any path."""
    parts = urllib.parse.urlsplit(base)
    return f"{parts.scheme}://{parts.netloc}"


def ollama_base(config: Mapping[str, Any], environ: Mapping[str, str]) -> str:
    """Ollama's API base (no ``/v1``): flag-free precedence, every source an existing owner.

    ``OLLAMA_URL`` / ``OLLAMA_BASE_URL`` as ``model_readiness_check`` reads them,
    then the config's own ``providers.ollama.settings.baseURL`` (V2 derives
    ``/api/tags`` from it), then ``crush_configurator.OLLAMA_SPEC``.
    """
    for name in ("OLLAMA_URL", "OLLAMA_BASE_URL"):
        value = (environ.get(name) or "").strip()
        if value:
            return value.rstrip("/").removesuffix("/v1")
    configured = ((config.get("providers") or {}).get("ollama") or {}).get("settings", {}).get("baseURL")
    if isinstance(configured, str) and configured:
        return configured.rstrip("/").removesuffix("/v1")
    return OLLAMA_SPEC.base_url.rstrip("/").removesuffix("/v1")


def _provider_base(config: Mapping[str, Any], provider_id: str) -> Optional[str]:
    """A provider's literal ``settings.baseURL``, or None when absent or ``{env:}``-templated."""
    base = ((config.get("providers") or {}).get(provider_id) or {}).get("settings", {}).get("baseURL")
    if isinstance(base, str) and base and not _ENV_REF.search(base):
        return base.rstrip("/")
    return None


def _code(status: Optional[int]) -> str:
    """Render an HTTP status for a detail line without ever showing a body."""
    return str(status) if status is not None else "no answer"


def pinned_model(config: Mapping[str, Any]) -> tuple[str, str]:
    """``(provider_id, model_id)`` of the config's ``model`` pin, in either documented form."""
    model = config.get("model")
    if isinstance(model, dict):
        return str(model.get("providerID") or ""), str(model.get("model") or "")
    if isinstance(model, str) and model:
        provider_id, _, model_id = model.partition("/")
        return provider_id, model_id
    return "", ""


def provider_facts(config: Mapping[str, Any], provider_id: str) -> dict[str, dict[str, Any]]:
    """Names-only facts per declared provider: package, literal base, models, is-default."""
    providers = config.get("providers") if isinstance(config.get("providers"), dict) else {}
    return {
        key: {
            "package": (value or {}).get("package"),
            "baseURL": _provider_base(config, key),
            "default": key == provider_id,
            "models": sorted(((value or {}).get("models") or {})),
        }
        for key, value in providers.items()
        if isinstance(value, dict) or value is None
    }


def _route_exists(status: Optional[int]) -> bool:
    """A GET that is refused for its method (405) proves a route; 404 disproves it."""
    return status is not None and status != 404


def check_model_provider(
    config: Mapping[str, Any],
    environ: Mapping[str, str],
    timeout: float,
    probe_enabled: bool,
    report: Report,
) -> tuple[str, str]:
    """Which provider the config points at, and does that provider answer?"""
    provider_id, model_id = pinned_model(config)
    report.facts["model"] = {"provider": provider_id or None, "model": model_id or None}
    report.facts["providers"] = provider_facts(config, provider_id)
    if not provider_id:
        report.add("provider.model", "FAIL", "no `model` pinned in the V2 config")
        return provider_id, model_id
    declared = provider_id in report.facts["providers"]
    report.add("provider.model", "ok", f"{provider_id}/{model_id}" + (" (declared in providers)" if declared else " (built-in provider)"))
    if not probe_enabled:
        report.add("provider.default", "skip", "not probed (--no-probe)")
        return provider_id, model_id
    if provider_id == "ollama":
        base = ollama_base(config, environ)
        status, _ = http_get(f"{base}/api/tags", timeout)
        report.add("provider.default", "ok" if status == 200 else "FAIL", f"ollama {base}/api/tags -> {_code(status)}")
        return provider_id, model_id
    base = _provider_base(config, provider_id)
    if not base:
        report.add("provider.default", "FAIL", f"provider `{provider_id}` declares no literal settings.baseURL to probe")
        return provider_id, model_id
    models_status, _ = http_get(f"{base}/models", timeout)
    chat_status, _ = http_get(f"{base}/chat/completions", timeout)
    answers = models_status == 200 or _route_exists(chat_status)
    report.add(
        "provider.default",
        "ok" if answers else "FAIL",
        f"{base} -> /models {_code(models_status)}, /chat/completions on GET {_code(chat_status)}",
    )
    return provider_id, model_id


def check_tensorzero(environ: Mapping[str, str], config: Mapping[str, Any], timeout: float, probe_enabled: bool, report: Report) -> None:
    """Does the TensorZero gateway answer, on the base this config registers?

    The host form is the one the existing Crush spec uses
    (``crush_configurator.TENSORZERO_SPEC``), with ``TENSORZERO_BASE_URL``
    honoured ahead of it exactly as that configurator does. The gateway's
    ``/health`` and its OpenAI chat route are the two required facts. A model
    list and the ``/v1`` prefix are advisory: they are reported because the
    sibling configs disagree about them, not because a session needs them.
    """
    crush_base = (environ.get("TENSORZERO_BASE_URL") or "").rstrip("/") or TENSORZERO_SPEC.base_url
    origin = _base_origin(crush_base)
    registered = _provider_base(config, "tensorzero") or crush_base
    report.facts["tensorzero"] = {"origin": origin, "registered_base": registered}
    if not probe_enabled:
        for item in ("tensorzero.gateway", "tensorzero.openai_route"):
            report.add(item, "skip", "not probed (--no-probe)")
        return
    status, _ = http_get(f"{origin}/health", timeout)
    report.add("tensorzero.gateway", "ok" if status == 200 else "FAIL", f"{origin}/health -> {_code(status)}")
    status, _ = http_get(f"{registered}/chat/completions", timeout)
    report.add(
        "tensorzero.openai_route",
        "ok" if _route_exists(status) else "FAIL",
        f"{registered}/chat/completions on GET -> {_code(status)}" + (" (405: route exists, POST-only)" if status == 405 else ""),
    )
    status, _ = http_get(f"{registered}/models", timeout)
    report.add("tensorzero.model_list", "ok" if status == 200 else "FAIL", f"{registered}/models -> {_code(status)} (a 404 means `models` must be declared explicitly)", required=False)
    status, _ = http_get(f"{origin}/v1/models", timeout)
    report.add("tensorzero.v1_prefix", "ok" if status == 200 else "FAIL", f"{origin}/v1/models -> {_code(status)} (the `/v1` prefix; registered base is {registered})", required=False)


def load_suits(suits_dir: Path) -> dict[str, dict[str, Any]]:
    """Every model suit by name (filename sans ``.yaml``). Unreadable files are skipped."""
    import yaml  # local import: suits are YAML; the rest of this tool is not

    suits: dict[str, dict[str, Any]] = {}
    for path in sorted(suits_dir.glob("*.yaml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict):
            suits[path.stem] = doc
    return suits


def bound_suit(model_id: str, suits: Mapping[str, Mapping[str, Any]]) -> Optional[tuple[str, str]]:
    """The suit whose Ollama tag IS the pinned model id: ``(suit, tag)``.

    Read from the suit, never from a second declaration: ``model_config.
    model_name`` is the tag the suit names, so a config that pins that tag is
    bound to that suit by construction.
    """
    for name, doc in suits.items():
        tag = str(((doc.get("model_config") or {}).get("model_name")) or "")
        if tag and tag == model_id:
            return name, tag
    return None


def ollama_tags(base: str, timeout: float) -> Optional[dict[str, Optional[int]]]:
    """Tag name -> bytes on disk, as Ollama reports them, or None when it did not answer."""
    status, body = http_get(f"{base}/api/tags", timeout)
    if status != 200:
        return None
    try:
        payload = json.loads((body or b"").decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return None
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return None
    tags: dict[str, Optional[int]] = {}
    for model in models:
        if isinstance(model, dict) and model.get("name"):
            size = model.get("size")
            tags[str(model["name"])] = size if isinstance(size, int) else None
    return tags


def mem_available_bytes() -> Optional[int]:
    """``MemAvailable`` from ``/proc/meminfo`` in bytes, or None where there is none.

    On this unified-memory node (DGX Spark) the GPU and the CPU share one pool,
    so this is the memory a model can actually be resident in beside the
    running stack. ``MemAvailable`` already discounts what is reclaimable.
    """
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _gib(value: float) -> str:
    """Render bytes as GiB with one decimal."""
    return f"{value / (1 << 30):.1f} GiB"


def check_suit_size(tag: str, tag_bytes: Optional[int], provider_id: str, report: Report) -> None:
    """Can the pinned model be RESIDENT beside the running stack?

    The lesson this exists for: a suit was once bound because its Ollama tag
    was pulled, and the tag was 86.8 GB on a node with 33 GiB available. A
    default that cannot be loaded is not a default. Weights alone are compared
    with ``MemAvailable`` -- before any KV cache or compute buffer -- so a
    ``fits`` here is a ceiling, not a load test. When either number cannot be
    read the item is UNMEASURED and advisory, never green by ignorance.
    """
    if provider_id != "ollama":
        report.add("suit.size", "skip", "size rule applies to Ollama-served models only", required=False)
        return
    if tag_bytes is None:
        report.add("suit.size", "skip", f"Ollama reported no size for `{tag}`", required=False)
        return
    available = mem_available_bytes()
    if available is None:
        report.add("suit.size", "skip", "MemAvailable not readable on this platform", required=False)
        return
    report.facts["suit_size"] = {"tag_bytes": tag_bytes, "mem_available_bytes": available}
    if tag_bytes < available:
        report.add("suit.size", "ok", f"`{tag}` {_gib(tag_bytes)} < {_gib(available)} MemAvailable: can co-reside with the stack (before KV cache)")
    else:
        report.add(
            "suit.size",
            "FAIL",
            f"`{tag}` {_gib(tag_bytes)} > {_gib(available)} MemAvailable: CANNOT co-reside with the stack -- "
            "pin a model that fits and reserve this one for offline work",
        )


def check_suit_fit(suit: Mapping[str, Any], harness: str, report: Report) -> None:
    """Is a harness fit RECORDED for this suit, and by what method? Advisory.

    Reads the fitting gate's own block (``fit.<harness>``). No observation
    means the pairing is unmeasured -- the gate's rule, not a gap to fill --
    and the two-part verdict's declared method and pins are named from
    ``fit_verdict`` so a reader sees what has to run.
    """
    fit = (suit.get("fit") or {}).get(harness)
    observations = [obs for role in (fit or {}).values() if isinstance(role, list) for obs in role if isinstance(obs, dict)]
    if observations:
        summary = "; ".join(f"{obs.get('verdict')}/{obs.get('method')} by {obs.get('by')} on {obs.get('on')}" for obs in observations)
        report.add("suit.fit", "ok", f"recorded for `{harness}`: {summary}", required=False)
        return
    verdict = suit.get("fit_verdict") if isinstance(suit.get("fit_verdict"), dict) else {}
    report.add(
        "suit.fit",
        "skip",
        f"UNMEASURED: no fit.{harness} observation in the suit"
        + (f"; two-part verdict {verdict.get('status', 'unmeasured')} (method {verdict.get('method', 'n/a')}, run {verdict.get('run', 'n/a')})" if verdict else ""),
        required=False,
    )


def wire_model_id(config: Mapping[str, Any], provider_id: str, model_id: str) -> str:
    """The id a gateway provider SENDS upstream: its ``modelID`` when it declares one.

    A suit names the tag as the serving runtime knows it. Through a gateway
    the pin is the gateway's own key, so the suit is looked up by what the
    gateway forwards, read from the provider's ``models.<id>.modelID``.
    """
    entry = (((config.get("providers") or {}).get(provider_id) or {}).get("models") or {}).get(model_id)
    forwarded = (entry or {}).get("modelID") if isinstance(entry, dict) else None
    return str(forwarded or model_id)


def check_suit(
    config: Mapping[str, Any],
    environ: Mapping[str, str],
    suits_dir: Path,
    timeout: float,
    probe_enabled: bool,
    report: Report,
) -> None:
    """Which suit the pinned model binds, and is its Ollama tag pulled? Nothing is pulled here."""
    provider_id, model_id = pinned_model(config)
    if not model_id:
        report.add("suit.bound", "FAIL", "no `model` pinned, so no suit is bound")
        return
    forwarded = wire_model_id(config, provider_id, model_id)
    found = bound_suit(forwarded, load_suits(suits_dir))
    if not found:
        report.add("suit.bound", "FAIL", f"no suit in configs/model-suits/ names `{forwarded}` (model_config.model_name)")
        return
    name, tag = found
    suits = load_suits(suits_dir)
    placement = ((suits.get(name) or {}).get("serving") or {}).get("placement")
    report.facts["suit"] = {"name": name, "tag": tag, "via": provider_id, "placement": placement}
    report.add("suit.bound", "ok", f"{name} (model_config.model_name `{tag}`; pinned as {provider_id}/{model_id}; serving placement {placement or 'undeclared'})")
    check_suit_fit(suits.get(name) or {}, HARNESS, report)
    if not probe_enabled:
        report.add("suit.tags", "skip", "not probed (--no-probe)")
        report.add("suit.size", "skip", "not probed (--no-probe)", required=False)
        return
    tags = ollama_tags(ollama_base(config, environ), timeout)
    if tags is None:
        report.add("suit.tags", "FAIL", f"Ollama did not answer; cannot say whether `{tag}` is pulled")
        report.add("suit.size", "skip", "Ollama did not answer; no tag size", required=False)
    elif tag in tags:
        report.add("suit.tags", "ok", f"`{tag}` pulled ({len(tags)} tags on this Ollama)")
        check_suit_size(tag, tags[tag], provider_id, report)
    else:
        report.add("suit.tags", "FAIL", f"`{tag}` NOT pulled ({len(tags)} tags on this Ollama)")
        report.add("suit.size", "skip", f"`{tag}` is not pulled; no size to compare", required=False)


def count_skills(root: Path) -> int:
    """Count skills in one source root by the V2 rule.

    A directory holding ``SKILL.md`` is ONE skill and is not entered; a
    root-level ``*.md`` is one skill; hidden entries and ``node_modules`` are
    skipped; the search stops six directories below the source root
    (https://opencode.ai/docs/skills). Symlinked directories ARE followed,
    with a cycle guard: Claude-created worktrees receive ``.claude/skills`` as
    a symlink (``worktree.symlinkDirectories``), and a count that silently
    ignored them would report zero project skills in every one of them.
    """
    if not root.is_dir():
        return 0
    total = 0
    visited: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
        here = Path(dirpath)
        real = os.path.realpath(here)
        if real in visited:
            dirnames[:] = []
            continue
        visited.add(real)
        if "SKILL.md" in filenames:
            total += 1
            dirnames[:] = []
            continue
        depth = len(here.relative_to(root).parts)
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "node_modules"]
        if depth >= _SKILL_SEARCH_DEPTH:
            dirnames[:] = []
        if here == root:
            total += sum(1 for f in filenames if f.endswith(".md") and not f.startswith("."))
    return total


def skill_roots(config: Mapping[str, Any], start: Path) -> list[tuple[str, str, Path]]:
    """Every V2 discovery root that applies, low to high, as ``(scope, dir, path)``."""
    roots: list[tuple[str, str, Path]] = [("global", rel, Path(rel).expanduser()) for rel in GLOBAL_SKILL_DIRS]
    for directory in [start, *start.parents]:
        for rel in PROJECT_SKILL_DIRS:
            roots.append(("project", rel, directory / rel))
    for entry in config.get("skills") or []:
        if isinstance(entry, str) and not entry.startswith(("http://", "https://")):
            roots.append(("config `skills`", entry, (Path(entry).expanduser() if entry.startswith(("~", "/")) else start / entry)))
    return roots


def check_skills(config: Mapping[str, Any], start: Path, report: Report) -> None:
    """How many skills V2 can discover, and from which roots."""
    rows = []
    total = 0
    seen: set[Path] = set()
    for scope, rel, path in skill_roots(config, start):
        if path in seen:
            continue
        seen.add(path)
        count = count_skills(path) if path.is_dir() else None
        if count:
            total += count
        rows.append({"scope": scope, "dir": rel, "present": count is not None, "skills": count or 0})
    report.facts["skills"] = rows
    report.facts["skills_total"] = total
    pinned = skills_parity.PINNED_DIRS.get(HARNESS)
    present = [f"{r['dir']}={r['skills']}" for r in rows if r["present"]]
    report.add("skills", "ok" if total else "FAIL", f"{total} discoverable from {len(present)} root(s): {', '.join(present) or 'none present'}")
    report.add(
        "skills.pinned-dir",
        "ok" if (start / pinned).is_dir() else "FAIL",
        f"{pinned} (the dir skills_parity pins for `{HARNESS}`) {'present' if (start / pinned).is_dir() else 'absent; constellation projection is the launcher step, not a file this PR adds'}",
        required=False,
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run(
    root: Path = REPO_ROOT,
    config_path: Optional[Path] = None,
    harness: str = HARNESS,
    environ: Optional[Mapping[str, str]] = None,
    timeout: float = 3.0,
    probe_enabled: bool = True,
) -> Report:
    """Run every check against *root* and return the Report (no printing)."""
    environ = dict(os.environ) if environ is None else dict(environ)
    report = Report()
    config_path = config_path or root / ".opencode" / "opencode.jsonc"
    report.facts["config"] = str(config_path)
    report.facts["launcher_session"] = launcher_marker(environ)

    check_binary(root, environ, report)
    record = check_identity(harness, report)
    check_cipher_token(record, environ, root, report)
    check_archon_rest(environ, timeout, probe_enabled, report)

    config, why = load_v2_config(config_path)
    if config is None:
        report.add("mcp.config", "FAIL", f"{why}; generate it: python pmoves/tools/mcp_config_generator.py --client opencode")
        for name in REQUIRED_SERVERS:
            report.add(f"mcp.{name}", "FAIL", "not measurable: V2 config unreadable")
        report.add("provider.model", "FAIL", "not measurable: V2 config unreadable")
        report.add("suit.bound", "FAIL", "not measurable: V2 config unreadable")
        config = {}
    check_tensorzero(environ, config, timeout, probe_enabled, report)
    if why is None:
        check_mcp(config, environ, root, timeout, probe_enabled, report)
        check_model_provider(config, environ, timeout, probe_enabled, report)
        check_suit(config, environ, root / "pmoves" / "configs" / "model-suits", timeout, probe_enabled, report)
    check_skills(config, config_path.parent.parent, report)
    return report


def _print(report: Report) -> None:
    """Human form: one line per item, aligned, names only."""
    print("opencode-bootstrap-check: can THIS session use what .opencode/opencode.jsonc declares?")
    launcher = report.facts.get("launcher_session")
    print(f"  launcher   {launcher or 'NO MARKER - this session did not come through opencode-pmoves'}")
    print(f"  config     {report.facts.get('config')}")
    print()
    for line in report.lines:
        mark = {"ok": "ok  ", "FAIL": "FAIL", "skip": "SKIP"}.get(line.status, "FAIL")
        scope = "required" if line.required else "advisory"
        print(f"  {mark}  {line.item:28s} [{scope}] {line.detail}")
    required = [line for line in report.lines if line.required]
    red = [line for line in required if line.status == "FAIL"]
    unmeasured = [line for line in required if line.status == "skip"]
    print()
    print(f"  required: {len(required) - len(red) - len(unmeasured)} green, {len(red)} red, {len(unmeasured)} unmeasured")
    if launcher is None:
        print("  remedy: start through the launcher -- deploy/provision/opencode-pmoves-spark.sh (install: deploy/provision/install-opencode-pmoves-command.sh)")
    code = report.exit_code()
    meaning = {0: "0 = every required item green", 1: "1 = findings", 3: "3 = could not measure"}[code]
    print(f"  exit {code} ({meaning})")


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entry. Returns the report's exit code."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--json", action="store_true", help="emit the report as JSON (names only)")
    parser.add_argument("--no-probe", action="store_true", help="make no network call; probe items report SKIP and the exit is 3")
    parser.add_argument("--config", type=Path, default=None, help="V2 config path (default .opencode/opencode.jsonc under the repo root)")
    parser.add_argument("--harness", default=HARNESS, help="harness key the identity resolver is asked for (default opencode)")
    parser.add_argument("--timeout", type=float, default=3.0, help="per-request timeout in seconds (default 3)")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except Exception:  # pragma: no cover - platform guard
        pass
    report = run(config_path=args.config, harness=args.harness, timeout=args.timeout, probe_enabled=not args.no_probe)
    if args.json:
        print(json.dumps({"lines": [line.as_dict() for line in report.lines], "facts": report.facts, "exit": report.exit_code()}, indent=2, sort_keys=True))
    else:
        _print(report)
    return report.exit_code()


if __name__ == "__main__":
    sys.exit(main())
