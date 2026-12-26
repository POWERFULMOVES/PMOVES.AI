#!/usr/bin/env python3
"""Agent Zero named instances: the read side of bring-up, in four commands.

WHY
---
``docker-compose.a0-instances.yml`` carries three Agent Zero instances
(``a0-darkxside``, ``a0-spark``, ``a0-cartographer``) whose correctness is a property of the
RENDERED compose project and of the files the instance will really read, not
of the YAML text: which networks a service joins, whether any of them is not
``internal: true``, where ``/a0/usr`` lands after ``${VAR:-default}``
interpolation, which lane presets file the runtime will open, and which
compose services that lane names. A bring-up that assumes any of those instead
of reading them is how an instance ends up pointed at a host it has no route
to -- the stock ``pmoves-agent-zero-1`` failure this lane exists for.

Every command reads a rendered ``docker compose ... config --format json``
document (the base layer plus the instances overlay) on stdin and names one
instance service. None of them reads an env file. Only ``grant --apply``
writes anything, and only ``prove`` talks to the Docker daemon (one read-only
``docker exec`` of a curl per model lane).

  fields <service>            bring-up facts as ``KEY=value`` lines
  lane   <service>            the model lane bring-up will ACTUALLY use, and
                              whether an A0_SET_ override contradicts it
  grant  <service> [--apply]  plan, or plan + apply, the runtime user's write
                              access to the ``/a0`` bind dirs (by ACL)
  prove  <service>            acceptance: the connector contract, then a
                              one-token completion on each model lane

Printed keys of ``fields`` (scalars are shell-quoted; list keys print as bash
arrays so a recipe can ``eval`` the output and iterate without word-splitting):

``service``            the compose service name
``container``          container_name
``image``              the image reference (no build stanza: it must exist locally)
``networks``           (list) networks the service joins, sorted
``external_networks``  (list) those declared ``external: true`` -- must pre-exist
``usr_dir``            host path bind-mounted at ``/a0/usr`` (presets live there)
``model_hosts``        (list) compose-service hosts named by ``A0_SET_*model`` URLs.
                       DECLARED, not effective: see ``lane``
``ports``              (list) ``<host_port>:<container_port>`` pairs
``a0_mounts``          (list) host paths bind-mounted under ``/a0`` -- the tree the
                       runtime user (uid 65532) must be able to write

``lane`` -- which lane will be used, and why that is the one to check
---------------------------------------------------------------------
A0 2.5 resolves models at call time from ``usr/plugins/_model_config/
presets.yaml``; the flat ``A0_SET_<role>_model_*`` settings are dead upstream.
Bring-up seeds that file from the checked-in variant ONCE and never overwrites
it, so the lane bring-up will actually use is: the LIVE presets file when one
exists, else the checked-in variant that is about to be seeded. ``lane`` reads
exactly that (selection from ``config.yaml`` when present), classifies every
host it names as a compose service of this stack or an external host, and
refuses (exit 3) when an operator's ``A0_SET_*model`` override contradicts it:
A0 would silently ignore such an override, and preflight would have validated
an endpoint chat never calls.

``grant`` -- the runtime user must be able to write its own tree
-----------------------------------------------------------------
The stock image runs as uid 65532; a tree created by the operator is not
writable by that user, and "unwritable plugin dir" is failure 1 of the Known
Road this lane follows. ``grant`` grants ``rwX`` by ACL -- the same entries the
stock instance's data dirs carry on SPARK -- with three properties a plain
``setfacl -R`` lacks. It PLANS first and refuses before changing anything when
a bind dir is owned by neither the operator nor the runtime user. It touches
only OPERATOR-owned entries: entries the container wrote as uid 65532 are
already theirs, and an ACL change on them would be EPERM for the operator. And
it reports other-owned entries instead of failing on them. No root, no chown.

``prove`` -- acceptance that fails when the lane is dead
-------------------------------------------------------------------------
``GET /healthz`` on the supervisor is NOT an acceptance check. It answers 200
while the inner runtime is merely running, and the supervisor's own probe
turns a 404 on the connector path into ``{"status": "ok", "note": "health
endpoint not found (404)"}`` -- green while the connector is absent, and it
never touches the model. So ``prove`` checks the two things that matter:

  1. the connector contract, directly on the inner runtime's published port:
     ``POST /api/plugins/_a0_connector/v1/capabilities`` must answer 200 with
     ``protocol: a0-connector.v1`` and list ``model_presets`` among its
     features (a public handler: no token needed);
  2. each model lane of the effective preset: a one-token completion against
     the lane's own model and endpoint, run INSIDE the instance container
     (``docker exec`` of the curl the image already carries for its
     healthcheck). That proves name resolution, the route, the endpoint and
     the model from the instance's own network position -- which a host-side
     curl to Ollama's published port cannot.

Nothing a model returns is printed or kept: the completion is discarded in
the container (``-o /dev/null``) and only its HTTP status travels back. A
provider key is read from the container's own environment inside the exec and
never crosses to the host. Exit 0 = every gate passed, 1 = something is dead,
2 = UNDECIDED (the lane's endpoint is not knowable from here).

Usage:
    docker compose -f docker-compose.base.yml -f docker-compose.a0-instances.yml \\
        config --format json | python3 tools/a0_instances.py <command> a0-spark

Environment: ``PMOVES_DIR`` (default: the pmoves/ this file lives in),
``A0_RUNTIME_UID`` (65532), ``A0_PROVE_TIMEOUT`` seconds per lane (180),
``A0_PROBE_DOCKER`` docker binary for the exec (``docker``; a test seam).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

USR_MOUNT_TARGET = "/a0/usr"
RUNTIME_MOUNT_PREFIX = "/a0/"
MODEL_URL_ENV_SUFFIX = "_model"
MODEL_URL_ENV_PREFIX = "A0_SET_"
MODEL_CONFIG_SUBPATH = Path("plugins") / "_model_config"
# Keys whose value is a list; printed as bash arrays.
LIST_KEYS = ("networks", "external_networks", "model_hosts", "ports", "a0_mounts")
LANE_SLOTS = ("chat", "utility", "embedding")
LANE_PROBED_SLOTS = ("chat", "utility")
DEFAULT_SELECTION = "Default"
DEFAULT_RUNTIME_UID = 65532
DEFAULT_PROVE_TIMEOUT = 180
CONNECTOR_POLL_SECONDS = float(os.environ.get("A0_PROVE_POLL") or 5.0)
CONNECTOR_PROTOCOL = "a0-connector.v1"
CONNECTOR_PATH = "/api/plugins/_a0_connector/v1/capabilities"
# A lane must be able to resolve its models: this feature is listed only when
# the fork's _model_config plugin is importable.
CONNECTOR_MODEL_FEATURE = "model_presets"

# Built-in endpoints of the fork's providers, used only when a lane carries an
# empty api_base (the runtime then falls back to these). Source:
# PMOVES-Agent-Zero/conf/model_providers.yaml. A provider missing here makes
# the probe UNDECIDED rather than silently passing.
PROVIDER_BUILTIN_BASE = {
    "zai_coding": "https://api.z.ai/api/coding/paas/v4",
    "zai": "https://api.z.ai/api/paas/v4",
    "openrouter": "https://openrouter.ai/api/v1",
}
# Hosts that are only reachable through a route to the HOST. A container
# attached only to `internal: true` networks has none.
HOST_ONLY_LANE_HINTS = ("host.docker.internal", "172.17.", "localhost", "127.0.0.1")

_INTERP = re.compile(r"\$\{[A-Z0-9_]+:-(.*?)\}", re.S)
_TOP_LEVEL_KEY = re.compile(r"^([A-Za-z0-9_.-]+):")
# A service key: exactly two spaces of indent under a top-level `services:`.
_COMPOSE_SERVICE_LINE = re.compile(r"^  ([A-Za-z0-9_.-]+):\s*(?:#.*)?$")

EXIT_OK, EXIT_DEAD, EXIT_UNDECIDED, EXIT_USAGE, EXIT_CONFLICT = 0, 1, 2, 2, 3


class ToolError(Exception):
    """A refusal the operator can act on.

    ``code`` is the process exit status: 2 usage / missing contract,
    3 a contradicted model override.
    """

    def __init__(self, message: str, code: int = EXIT_USAGE) -> None:
        super().__init__(message)
        self.code = code


# --- reading the rendered project -------------------------------------------


def _services(render: dict[str, Any]) -> dict[str, Any]:
    """Return the rendered ``services`` mapping, or an empty mapping."""
    services = render.get("services") if isinstance(render, dict) else None
    return services if isinstance(services, dict) else {}


def _service(render: dict[str, Any], service: str) -> dict[str, Any]:
    """Return one rendered service, or refuse: an unknown name is a typo."""
    found = _services(render).get(service)
    if not isinstance(found, dict):
        raise ToolError(f"service {service!r} is not in the rendered project")
    return found


def _networks(service: dict[str, Any]) -> list[str]:
    """Network names the service joins, sorted and de-duplicated.

    ``config --format json`` emits a mapping keyed by network name; the list
    form is accepted too so the function also reads hand-built fixtures.
    """
    nets = service.get("networks")
    if isinstance(nets, list):
        names = [str(n) for n in nets]
    elif isinstance(nets, dict):
        names = [str(n) for n in nets]
    else:
        names = []
    return sorted(set(names))


def _external_networks(render: dict[str, Any]) -> set[str]:
    """Networks the project only ADOPTS (``external: true``) and so never creates.

    Compose accepts ``external`` as a boolean or as a mapping (``external:
    {name: ...}``); both spellings mean the network must already exist.
    """
    declared = render.get("networks")
    if not isinstance(declared, dict):
        return set()
    out: set[str] = set()
    for name, spec in declared.items():
        ext = spec.get("external") if isinstance(spec, dict) else None
        if ext is True or isinstance(ext, dict) and bool(ext):
            out.add(str(name))
    return out


def _binds(service: dict[str, Any]) -> list[tuple[str, str]]:
    """``(host source, container target)`` for BIND mounts, in mount order.

    Named volumes are skipped: Docker gives those the image's ownership. A
    bind is the operator's directory, and that is the one the runtime user
    cannot write until an ACL (or a chown) says so.
    """
    out: list[tuple[str, str]] = []
    for mount in service.get("volumes") or []:
        if not isinstance(mount, dict) or mount.get("type", "bind") != "bind":
            continue
        source, target = str(mount.get("source") or ""), str(mount.get("target") or "")
        if source and target:
            out.append((source, target))
    return out


def _usr_dir(service: dict[str, Any]) -> str:
    """Host path of the ``/a0/usr`` bind, or ``""`` when there is none."""
    for source, target in _binds(service):
        if target == USR_MOUNT_TARGET:
            return source
    return ""


def _a0_mounts(service: dict[str, Any]) -> list[str]:
    """Host paths bind-mounted under ``/a0``, in mount order."""
    return [source for source, target in _binds(service) if target.startswith(RUNTIME_MOUNT_PREFIX)]


def _env_model_slots(env: Any) -> dict[str, tuple[str, str]]:
    """``slot -> (host, model)`` for every ``A0_SET_<slot>_model`` URL in ``env``.

    Only the framework's A0_SET_ prefix surface is read (PMOVES_MODEL_
    INTEGRATION_FRAMEWORK.md section 5: ``A0_SET_chat_model``,
    ``A0_SET_utility_model``). ``A0_SET_mcp_servers`` and the like do not end
    in ``_model`` and are ignored, so an MCP endpoint is never mistaken for a
    model lane. The model is the URL path after an optional ``/v1``.
    """
    slots: dict[str, tuple[str, str]] = {}
    if not isinstance(env, dict):
        return slots
    for key, value in env.items():
        key = str(key)
        if not key.startswith(MODEL_URL_ENV_PREFIX) or not key.endswith(MODEL_URL_ENV_SUFFIX):
            continue
        parsed = urlparse(str(value or ""))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            continue
        model = parsed.path.lstrip("/")
        if model.startswith("v1/"):
            model = model[len("v1/"):]
        slots[key[len(MODEL_URL_ENV_PREFIX):-len(MODEL_URL_ENV_SUFFIX)]] = (parsed.hostname, model)
    return slots


def _model_hosts(service: dict[str, Any]) -> list[str]:
    """Hosts named by ``A0_SET_*model`` URLs -- declared, not effective."""
    return sorted({host for host, _model in _env_model_slots(service.get("environment")).values()})


def _ports(service: dict[str, Any]) -> list[str]:
    """Published ports as ``<host_port>:<container_port>`` strings."""
    out: list[str] = []
    for port in service.get("ports") or []:
        if isinstance(port, dict) and port.get("published") is not None:
            out.append(f"{port.get('published')}:{port.get('target')}")
    return out


def instance_fields(render: dict[str, Any], service: str) -> dict[str, Any]:
    """Return the bring-up facts for ``service``.

    Scalars are strings; every key in ``LIST_KEYS`` is a real list of strings.
    The lists are never flattened into a space-joined string on the way: a
    bind path may contain a space, and splitting it back would corrupt it.

    Raises ``ToolError`` when the service is absent or carries no ``/a0/usr``
    mount: an instance without a usr bind has nowhere to read presets from,
    and saying so beats starting it on the stock a0-presets download.
    """
    found = _service(render, service)
    nets = _networks(found)
    usr = _usr_dir(found)
    if not usr:
        raise ToolError(f"service {service!r} mounts nothing at {USR_MOUNT_TARGET}")
    return {
        "service": service,
        "container": str(found.get("container_name") or ""),
        "image": str(found.get("image") or ""),
        "networks": nets,
        "external_networks": sorted(set(nets) & _external_networks(render)),
        "usr_dir": usr,
        "model_hosts": _model_hosts(found),
        "ports": _ports(found),
        "a0_mounts": _a0_mounts(found),
    }


def _print_fields(fields: dict[str, Any]) -> None:
    """Print ``fields`` as ``eval``-able ``KEY=value`` lines."""
    for key, value in fields.items():
        if key in LIST_KEYS:
            items = " ".join(shlex.quote(str(item)) for item in value)
            print(f"{key}=({items})")
        else:
            print(f"{key}={shlex.quote(str(value))}")


# --- which lane bring-up will actually use -----------------------------------


def _yaml() -> Any:
    """Import PyYAML lazily, or refuse with the road that installs it."""
    try:
        import yaml  # noqa: PLC0415 - deliberate lazy import
    except ImportError as exc:  # pragma: no cover - depends on the interpreter
        raise ToolError(
            "PyYAML is required to read the presets lane: run through make with the "
            "canonical venv (make venv-bringup) or pass PYTHON=<interpreter with yaml>"
        ) from exc
    return yaml


def _interp_defaults(text: str) -> str:
    """Reduce ``${VAR:-default}`` interpolation to its defaults."""
    return _INTERP.sub(lambda m: m.group(1), str(text))


def _overlay_service(pmoves_dir: Path, service: str) -> dict[str, Any]:
    """The service's RAW stanza from the instances overlay (interpolation unexpanded)."""
    path = pmoves_dir / "docker-compose.a0-instances.yml"
    try:
        raw = _yaml().safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError) as exc:
        raise ToolError(f"cannot read {path}: {exc}") from exc
    found = (raw.get("services") or {}).get(service)
    if not isinstance(found, dict):
        raise ToolError(f"service {service!r} is not declared in {path}")
    return found


def _raw_env_defaults(service: dict[str, Any]) -> dict[str, str]:
    """``KEY -> value with ${VAR:-default}`` reduced to its default."""
    out: dict[str, str] = {}
    for item in service.get("environment") or []:
        key, _, value = str(item).partition("=")
        out[key] = _interp_defaults(value)
    return out


def effective_lane(usr_dir: Path, service: str, presets_dir: Path) -> dict[str, Any]:
    """Return the model lane the runtime will ACTUALLY use for ``service``.

    Bring-up seeds ``<usr>/plugins/_model_config/presets.yaml`` once and never
    overwrites it, so a live file wins; without one the lane is the checked-in
    variant that is about to be seeded. The selection is read from the live
    ``config.yaml`` (``model_preset``) when present, else ``Default`` -- the
    fork's own default.

    Raises ``ToolError`` when neither file exists, the file does not parse, or
    the selection names no preset: each leaves the runtime on something nobody
    checked.
    """
    yaml = _yaml()
    model_dir = usr_dir / MODEL_CONFIG_SUBPATH
    live = model_dir / "presets.yaml"
    variant = presets_dir / f"model-presets-{service}.yaml"
    if live.is_file():
        source, path = "live", live
    elif variant.is_file():
        source, path = "variant", variant
    else:
        raise ToolError(
            f"no model lane to check: neither {live} nor {variant} exists"
        )
    try:
        presets = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ToolError(f"cannot read the presets lane {path}: {exc}") from exc
    if not isinstance(presets, list) or not presets:
        raise ToolError(f"{path}: no presets")

    selection = DEFAULT_SELECTION
    config = model_dir / "config.yaml"
    if source == "live" and config.is_file():
        try:
            data = yaml.safe_load(config.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError) as exc:
            raise ToolError(f"cannot read the preset selection {config}: {exc}") from exc
        if isinstance(data, dict) and data.get("model_preset"):
            selection = str(data["model_preset"])

    preset = next(
        (p for p in presets if isinstance(p, dict) and str(p.get("name")) == selection), None
    )
    if preset is None:
        raise ToolError(f"selection {selection!r} names no preset in {path}")
    slots: dict[str, dict[str, str]] = {}
    for slot in LANE_SLOTS:
        block = preset.get(slot) if isinstance(preset.get(slot), dict) else {}
        slots[slot] = {
            "provider": str(block.get("provider") or ""),
            "name": str(block.get("name") or ""),
            "api_base": str(block.get("api_base") or ""),
        }
    return {
        "source": source,
        "selection": selection,
        "presets_path": str(path),
        "variant_path": str(variant),
        "slots": slots,
    }


def _row(name: str) -> str:
    """One fixed-width row label for the ``prove`` report: ``name`` padded to 9, then `` : ``."""
    return f"{name:<9} : "


def _describe(slot: dict[str, str]) -> str:
    """One lane as ``provider model @ endpoint`` (endpoint ``<provider default>`` when empty)."""
    return f"{slot['provider']} {slot['name']} @ {slot['api_base'] or '<provider default>'}"


def declared_compose_services(pmoves_dir: Path) -> set[str]:
    """Service names declared under ``services:`` in any ``docker-compose*.yml``.

    A text scan, scoped to the ``services:`` block of each file so network,
    volume and secret names are not mistaken for services.
    """
    services: set[str] = set()
    for path in sorted(pmoves_dir.glob("docker-compose*.yml")):
        in_services = False
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            top = _TOP_LEVEL_KEY.match(line)
            if top:
                in_services = top.group(1) == "services"
                continue
            if not in_services:
                continue
            match = _COMPOSE_SERVICE_LINE.match(line)
            if match:
                services.add(match.group(1))
    return services


def lane_hosts(lane: dict[str, Any], pmoves_dir: Path) -> list[dict[str, Any]]:
    """Every host the effective lane names, as compose service or external host.

    Only ``http(s)`` ``api_base`` values carry a host. An empty one means the
    runtime uses the provider's built-in endpoint, which is not on the compose
    network and so is nothing a bring-up can pre-check.
    """
    known = declared_compose_services(pmoves_dir)
    by_host: dict[str, dict[str, Any]] = {}
    for slot in LANE_SLOTS:
        api_base = lane["slots"][slot]["api_base"]
        if not api_base.startswith(("http://", "https://")):
            continue
        host = urlparse(api_base).hostname or ""
        if not host:
            continue
        entry = by_host.setdefault(
            host, {"host": host, "kind": "compose" if host in known else "external", "slots": []}
        )
        entry["slots"].append(slot)
    for entry in by_host.values():
        entry["warning"] = next(
            (hint for hint in HOST_ONLY_LANE_HINTS if hint in entry["host"]), ""
        )
    return [by_host[host] for host in sorted(by_host)]


def lane_conflicts(
    lane: dict[str, Any], service_env: Any, overlay_env_defaults: dict[str, str]
) -> list[str]:
    """Overrides of ``A0_SET_*model`` that A0 2.5 would silently ignore.

    An override is an env value that differs from the overlay's checked-in
    default. It is harmless only when it agrees with the effective lane (same
    host and model); otherwise the operator expects a model the runtime will
    never call. Returns one sentence per contradicting override.
    """
    actual = _env_model_slots(service_env)
    defaults = _env_model_slots(overlay_env_defaults)
    conflicts: list[str] = []
    for slot, (host, model) in sorted(actual.items()):
        if defaults.get(slot) == (host, model):
            continue  # the checked-in default, not an override
        lane_slot = lane["slots"].get(slot) or {}
        lane_host = urlparse(lane_slot.get("api_base", "")).hostname or ""
        if (host, model) == (lane_host, lane_slot.get("name", "")):
            continue  # the override and the lane agree
        conflicts.append(
            f"{MODEL_URL_ENV_PREFIX}{slot}{MODEL_URL_ENV_SUFFIX} is overridden to "
            f"{host}/{model}, but A0 2.5 ignores it: the model comes from presets.yaml "
            f"({lane['source']}: {lane['presets_path']}), whose {lane['selection']!r} {slot} "
            f"lane is {_describe(lane_slot)}. Unset the override, or change the lane there."
        )
    return conflicts


def cmd_lane(render: dict[str, Any], service: str, pmoves_dir: Path) -> int:
    """``lane``: print which lane will be used and which hosts to reach-check."""
    fields = instance_fields(render, service)
    lane = effective_lane(Path(fields["usr_dir"]), service, pmoves_dir / "config" / "agent-zero")
    conflicts = lane_conflicts(lane, _service(render, service).get("environment"),
                               _raw_env_defaults(_overlay_service(pmoves_dir, service)))
    hosts = lane_hosts(lane, pmoves_dir)
    values = {
        "lane_source": lane["source"],
        "lane_selection": lane["selection"],
        "lane_presets": lane["presets_path"],
        "lane_chat": _describe(lane["slots"]["chat"]),
        "lane_utility": _describe(lane["slots"]["utility"]),
        "lane_embedding": _describe(lane["slots"]["embedding"]),
        "lane_compose_hosts": [h["host"] for h in hosts if h["kind"] == "compose"],
        "lane_external_hosts": [h["host"] for h in hosts if h["kind"] == "external"],
    }
    for key, value in values.items():
        if isinstance(value, list):
            print(f"{key}=({' '.join(shlex.quote(item) for item in value)})")
        else:
            print(f"{key}={shlex.quote(value)}")
    if conflicts:
        for line in conflicts:
            print(f"ERROR: {line}", file=sys.stderr)
        return EXIT_CONFLICT
    return EXIT_OK


# --- the runtime user's write access -----------------------------------------


def grant_plan(
    mounts: list[str],
    operator_uid: int,
    runtime_uid: int,
    lstat: Callable[[str], Any] = os.lstat,
    walk: Callable[..., Any] = os.walk,
) -> dict[str, Any]:
    """Plan the ACL grant for the ``/a0`` bind dirs without changing anything.

    Per bind dir, by owner of the directory itself:

    * absent -- will be created (the operator's, so grantable);
    * the runtime user -- nothing to grant, it is already theirs;
    * the operator -- grant on the directory and on every OPERATOR-owned
      entry below it. Entries the runtime user wrote are skipped (an ACL
      change on them is EPERM for the operator), other-owned entries are
      reported, not touched;
    * anyone else -- FATAL: neither the operator nor the runtime user can be
      granted access without root, and the caller must stop before changing
      anything.

    ``lstat`` and ``walk`` are injectable so ownership can be simulated in a
    test without root.
    """
    plan: dict[str, Any] = {
        "create": [], "dirs": [], "grant": [], "fatal": [], "foreign": [],
        "skipped_runtime": 0, "missing_binary": False,
    }
    for mount in mounts:
        try:
            owner = lstat(mount).st_uid
        except FileNotFoundError:
            plan["create"].append(mount)
            plan["dirs"].append({"path": mount, "action": "create"})
            continue
        if owner == runtime_uid:
            plan["dirs"].append({"path": mount, "action": "skip", "owner": owner})
            continue
        if owner != operator_uid:
            plan["fatal"].append(
                f"{mount} is owned by uid {owner}: neither the operator (uid {operator_uid}) "
                f"nor the runtime user (uid {runtime_uid}) can be granted access without root -- "
                f"once by hand: sudo setfacl -R -m u:{runtime_uid}:rwX -m d:u:{runtime_uid}:rwX {mount}"
            )
            continue
        granted = skipped = 0
        plan["grant"].append((mount, True))
        granted += 1
        for root, dirnames, filenames in walk(mount):
            for name in dirnames + filenames:
                path = os.path.join(root, name)
                try:
                    st = lstat(path)
                except OSError:
                    continue
                if stat.S_ISLNK(st.st_mode):
                    continue
                if st.st_uid == runtime_uid:
                    skipped += 1
                elif st.st_uid == operator_uid:
                    plan["grant"].append((path, name in dirnames))
                    granted += 1
                else:
                    plan["foreign"].append(f"{path} (uid {st.st_uid})")
        plan["dirs"].append({"path": mount, "action": "grant", "owner": owner,
                             "granted": granted, "skipped": skipped})
    if os.name == "posix" and not any(
        os.access(os.path.join(dirpath, "setfacl"), os.X_OK)
        for dirpath in os.environ.get("PATH", "").split(os.pathsep)
    ):
        plan["missing_binary"] = True
    return plan


def _setfacl(paths: list[str], specs: list[str]) -> subprocess.CompletedProcess:
    """Run ``setfacl`` over ``paths``; stderr is kept, never discarded."""
    return subprocess.run(
        ["setfacl", *[part for spec in specs for part in ("-m", spec)], "--", *paths],
        capture_output=True, text=True, timeout=600, check=False,
    )


def apply_grant(
    plan: dict[str, Any],
    runtime_uid: int,
    makedirs: Callable[[str], None] = os.makedirs,
    setfacl: Callable[[list[str], list[str]], subprocess.CompletedProcess] = _setfacl,
) -> list[str]:
    """Apply a non-fatal plan: create missing bind dirs, then grant by ACL.

    Directories get the access entry AND the default entry (so what the
    runtime creates later inherits it); files get the access entry only. One
    ``setfacl`` call per kind keeps the process count flat on a large tree.
    Raises ``ToolError`` with setfacl's own stderr when a grant fails.
    """
    if plan["fatal"]:
        raise ToolError("; ".join(plan["fatal"]), EXIT_DEAD)
    for mount in plan["create"]:
        makedirs(mount, exist_ok=True)
        plan["grant"].append((mount, True))
    user = f"u:{runtime_uid}:rwX"
    for is_dir in (True, False):
        paths = [path for path, directory in plan["grant"] if directory is is_dir]
        if not paths:
            continue
        specs = [user, f"d:{user}"] if is_dir else [user]
        result = setfacl(paths, specs)
        if result.returncode != 0:
            detail = (result.stderr or "").strip().splitlines()[-3:]
            raise ToolError(
                "could not grant the runtime user access (setfacl failed): "
                + " | ".join(detail)
                + f" -- or once by hand: sudo setfacl -R -m {user} -m d:{user} <the /a0 bind dirs>",
                EXIT_DEAD,
            )
    return [path for path, _directory in plan["grant"]]


def _current_euid() -> int:
    """The calling user's effective uid, resolved at CALL time.

    ``os.geteuid`` does not exist on Windows, so referencing it in a
    default argument is an import-time bomb there: the module would fail to
    IMPORT, not one test. Resolve it here instead, behind the house guard,
    so the reference is only reached when ``grant`` really runs.
    """
    if sys.platform == "win32" or not hasattr(os, "geteuid"):
        raise ToolError(
            "grant is POSIX-only: setfacl and a POSIX effective uid do not "
            "exist on this platform",
            EXIT_USAGE,
        )
    return os.geteuid()


def cmd_grant(
    render: dict[str, Any],
    service: str,
    apply: bool,
    runtime_uid: int,
    geteuid: Callable[[], int] = _current_euid,
    lstat: Callable[[str], Any] = os.lstat,
    walk: Callable[..., Any] = os.walk,
    makedirs: Callable[[str], None] = os.makedirs,
    setfacl: Callable[[list[str], list[str]], subprocess.CompletedProcess] = _setfacl,
) -> int:
    """``grant``: print the plan; apply it only with ``--apply``."""
    fields = instance_fields(render, service)
    operator_uid = geteuid()
    plan = grant_plan(fields["a0_mounts"], operator_uid, runtime_uid, lstat=lstat, walk=walk)
    print(f"permissions plan: runtime uid {runtime_uid}, operator uid {operator_uid}")
    for entry in plan["dirs"]:
        if entry["action"] == "create":
            print(f"  {entry['path']}: absent (will be created)")
        elif entry["action"] == "skip":
            print(f"  {entry['path']}: already the runtime user's -- nothing to grant")
        else:
            print(
                f"  {entry['path']}: grant {entry['granted']} operator-owned entr"
                f"{'y' if entry['granted'] == 1 else 'ies'}"
                + (f"; {entry['skipped']} already the runtime user's" if entry["skipped"] else "")
            )
    if plan["foreign"]:
        print(
            f"  {len(plan['foreign'])} entr{'y' if len(plan['foreign']) == 1 else 'ies'} owned by "
            "neither (not grantable without root; `prove` will show if they matter): "
            + ", ".join(plan["foreign"][:5])
        )
    if plan["fatal"]:
        for line in plan["fatal"]:
            print(f"ERROR: {line}", file=sys.stderr)
        return EXIT_DEAD
    if plan["missing_binary"]:
        print(
            "ERROR: setfacl is required (package 'acl'), or once by hand: sudo setfacl -R -m "
            f"u:{runtime_uid}:rwX -m d:{runtime_uid}:rwX on the /a0 bind dirs",
            file=sys.stderr,
        )
        return EXIT_DEAD
    if not apply:
        print("plan only: nothing changed (pass --apply to grant)")
        return EXIT_OK
    granted = apply_grant(plan, runtime_uid, makedirs=makedirs, setfacl=setfacl)
    print(f"permissions: uid {runtime_uid} rwX granted on {len(granted)} operator-owned entries (ACL)")
    return EXIT_OK


# --- acceptance ---------------------------------------------------------------


def _published(service: dict[str, Any], target: int) -> tuple[str, int] | None:
    """``(host ip, published port)`` for the container port ``target``.

    A wildcard bind (``0.0.0.0``, ``::`` or empty) is reached on loopback.
    """
    for port in service.get("ports") or []:
        if isinstance(port, dict) and port.get("target") == target and port.get("published"):
            host = str(port.get("host_ip") or "")
            if host in ("", "0.0.0.0", "::", "*"):
                host = "127.0.0.1"
            return host, int(str(port["published"]))
    return None


def fetch_json(
    url: str, method: str = "GET", timeout: float = 10.0, urlopen: Callable[..., Any] = urllib.request.urlopen
) -> tuple[int, Any]:
    """``(http status, parsed body or None)`` for ``url``; HTTP errors are statuses, not crashes."""
    request = urllib.request.Request(url, method=method, data=b"{}" if method == "POST" else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - loopback URL we built
            status, body = getattr(response, "status", 200), response.read()
    except urllib.error.HTTPError as exc:
        status, body = exc.code, exc.read()
    try:
        return status, json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return status, None


def check_connector(url: str, urlopen: Callable[..., Any] = urllib.request.urlopen) -> tuple[list[str], bool]:
    """Gate 1: the connector contract on the inner runtime -> ``(lines, failed)``.

    Called directly, not through the supervisor: its ``/healthz`` reports a 404
    here as ``{"status": "ok", "note": "health endpoint not found (404)"}``.
    """
    try:
        status, body = fetch_json(url, method="POST", urlopen=urlopen)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return [f"{_row('connector')}FAIL  {url} unreachable ({type(exc).__name__}) -- is the instance up?"], True
    if status != 200:
        return [
            f"{_row('connector')}FAIL  {CONNECTOR_PATH} answered {status} on {url} -- the connector "
            "plugin is not loaded (a 404 here is what the supervisor's /healthz masks as ok)"
        ], True
    if not isinstance(body, dict) or body.get("protocol") != CONNECTOR_PROTOCOL:
        return [f"{_row('connector')}FAIL  {url} answered 200 but not the {CONNECTOR_PROTOCOL} contract"], True
    features = body.get("features") or []
    if CONNECTOR_MODEL_FEATURE not in features:
        return [
            f"{_row('connector')}FAIL  {CONNECTOR_PROTOCOL} answered, but its features lack "
            f"{CONNECTOR_MODEL_FEATURE}: the _model_config plugin is not loaded, so no lane can be used"
        ], True
    return [f"{_row('connector')}OK    {CONNECTOR_PROTOCOL} {body.get('version', '')} on {url} "
            f"({len(features)} features incl. {CONNECTOR_MODEL_FEATURE})"], False


def wait_for_connector(
    url: str, wait: float, urlopen: Callable[..., Any] = urllib.request.urlopen,
    sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
    poll: float = CONNECTOR_POLL_SECONDS,
) -> tuple[list[str], bool]:
    """Poll gate 1 until the connector answers or ``wait`` seconds elapse.

    Bring-up calls this right after ``compose up``: a cold boot takes minutes,
    and an immediate probe would report a healthy instance as dead. It returns
    the LAST result, so a connector that never answers is still reported as
    the failure it is -- never as a pass. ``sleep`` and ``clock`` are
    injectable so a test never waits in real time.
    """
    deadline = clock() + wait
    while True:
        lines, failed = check_connector(url, urlopen=urlopen)
        if not failed or clock() >= deadline:
            return lines, failed
        sleep(poll)


# Runs INSIDE the instance container. Positional args keep every value out of
# shell syntax; the provider key is expanded here and never leaves the container.
LANE_PROBE_SCRIPT = r'''
timeout="$1"; url="$2"; keyvar="$3"; body="$4"
auth=()
if [ "$keyvar" != "-" ] && [ -n "${!keyvar:-}" ]; then auth=(-H "Authorization: Bearer ${!keyvar}"); fi
exec curl -sS -m "$timeout" -o /dev/null -w "%{http_code}" -X POST "$url" \
  -H "Content-Type: application/json" "${auth[@]}" --data "$body"
'''


def lane_request(slot: dict[str, str]) -> dict[str, Any]:
    """The one-token request for one lane: ``url``, ``body`` and ``key_var`` (or ``None``).

    ``provider: ollama`` speaks Ollama's own ``/api/chat`` (the lane's
    ``api_base`` is the bare host); every other provider is spoken to on the
    OpenAI-compatible ``/chat/completions`` of its ``api_base``, or of the
    provider's built-in endpoint when the lane leaves it empty. A provider
    whose built-in endpoint is not known here is UNDECIDED (``None``), never a
    silent pass.
    """
    provider, name, api_base = slot["provider"], slot["name"], slot["api_base"].rstrip("/")
    if not name:
        return {}
    if provider == "ollama":
        if not api_base.startswith(("http://", "https://")):
            return {}
        return {
            "url": f"{api_base}/api/chat",
            "body": json.dumps({"model": name, "messages": [{"role": "user", "content": "ping"}],
                                "stream": False, "options": {"num_predict": 1}}),
            "key_var": None,
        }
    base = api_base
    if not base:
        base = PROVIDER_BUILTIN_BASE.get(provider, "")
    if not base.startswith(("http://", "https://")):
        return {}
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    return {
        "url": url,
        "body": json.dumps({"model": name, "messages": [{"role": "user", "content": "ping"}],
                            "max_tokens": 1}),
        # The fork's models.get_api_key() convention: <PROVIDER>_API_KEY.
        "key_var": f"{provider.upper()}_API_KEY",
    }


def _docker_exec_probe(
    docker: str, container: str, request: dict[str, Any], timeout: int,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> tuple[str, str]:
    """``(http status, reason)`` of one in-container completion; the body is discarded there."""
    argv = [docker, "exec", container, "bash", "-c", LANE_PROBE_SCRIPT, "a0-probe",
            str(timeout), request["url"], request.get("key_var") or "-", request["body"]]
    try:
        result = run(argv, capture_output=True, text=True, timeout=timeout + 30, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return "000", f"{type(exc).__name__} (is docker usable and the instance running?)"
    code = (result.stdout or "").strip()[-3:]
    # curl's last stderr line names the failure (e.g. "Could not resolve host")
    # and never carries request headers, so the provider key cannot leak. A
    # line that echoes the argv (a wrapper, a shim) could carry the request
    # body, so it is dropped outright; anything else is capped.
    reason = ((result.stderr or "").strip().splitlines() or [""])[-1]
    reason = "" if "a0-probe" in reason else reason[:140]
    if result.returncode != 0 and not code.isdigit():
        return "000", reason or f"exit {result.returncode}"
    return (code if code.isdigit() else "000"), reason


def check_lane(
    slot_name: str, slot: dict[str, str], docker: str, container: str,
    timeout: int = DEFAULT_PROVE_TIMEOUT, run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> tuple[list[str], bool, bool]:
    """Gate 2 for one lane: ``(lines, failed, undecided)``. Status only, never content."""
    label = _row(slot_name)
    request = lane_request(slot)
    if not request:
        return [f"{label}UNDECIDED  {_describe(slot)} -- the endpoint of provider "
                f"{slot['provider']!r} is not knowable from here; verify it in the instance UI"], False, True
    code, reason = _docker_exec_probe(docker, container, request, timeout, run=run)
    line = f"{label}{_describe(slot)} -> {code}"
    if code == "200":
        return [line + "  (one-token completion from inside {container})"], False, False
    hint = ""
    if code == "404" and slot["provider"] == "ollama":
        hint = f"  (model not pulled? make -C pmoves model-pull MODEL={slot['name']})"
    elif code == "000":
        hint = "  (no route / name does not resolve / not running -- the network position of the instance, not the host)"
    elif code in ("401", "403"):
        hint = "  (provider key rejected: check the key env of this instance)"
    return [line + hint + (f"  [{reason}]" if reason else "")], True, False


def cmd_prove(
    render: dict[str, Any], service: str, pmoves_dir: Path,
    docker: str = "docker", timeout: int = DEFAULT_PROVE_TIMEOUT, wait: float = 0.0,
    urlopen: Callable[..., Any] = urllib.request.urlopen,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
) -> int:
    """``prove``: the connector contract, then one-token completions on each lane.

    ``wait`` > 0 polls the connector for up to that many seconds first (the
    bring-up path); 0 probes once (the standalone ``a0-*-prove`` targets).
    """
    fields = instance_fields(render, service)
    found = _service(render, service)
    lines: list[str] = [f"prove {service} ({fields['container']})"]
    failed = undecided = False

    api = _published(found, 8080)
    inner = _published(found, 80)
    if inner is None or api is None:
        print("\n".join(lines + [f"  verdict   : UNDECIDED  {service} publishes no supervisor/API port"]))
        return EXIT_UNDECIDED

    connector_url = f"http://{inner[0]}:{inner[1]}{CONNECTOR_PATH}"
    if wait > 0:
        connector_lines, connector_failed = wait_for_connector(
            connector_url, wait, urlopen=urlopen, sleep=sleep, clock=clock
        )
    else:
        connector_lines, connector_failed = check_connector(connector_url, urlopen=urlopen)
    lines.extend("  " + line for line in connector_lines)
    failed = failed or connector_failed

    try:
        lane = effective_lane(Path(fields["usr_dir"]), service, pmoves_dir / "config" / "agent-zero")
        if lane["source"] != "live":
            raise ToolError(
                f"the running instance has no live presets file ({lane['variant_path']} was never "
                "seeded): it is on whatever the plugin downloaded, not on the checked-in lane"
            )
    except ToolError as exc:
        lines.append(f"  {_row('lane')}FAIL  {exc}")
        failed = True
        lane = None
    if lane is not None:
        lines.append(f"  {_row('lane')}{lane['source']} presets {lane['presets_path']} "
                     f"(selection {lane['selection']!r})")
        for slot_name in LANE_PROBED_SLOTS:
            slot_lines, slot_failed, slot_undecided = check_lane(
                slot_name, lane["slots"][slot_name], docker, fields["container"],
                timeout=timeout, run=run,
            )
            lines.extend("  " + line for line in slot_lines)
            failed, undecided = failed or slot_failed, undecided or slot_undecided
        embedding = lane["slots"]["embedding"]
        where = "in-container weights; not probed" if embedding["provider"] == "huggingface" else "not probed"
        lines.append(f"  {_row('embedding')}{_describe(embedding)} ({where})")

    if failed:
        verdict = "FAIL -- a lane or the connector is dead; the instance cannot answer"
    elif undecided:
        verdict = "UNDECIDED -- nothing failed, but a lane could not be probed"
    else:
        verdict = "PASS -- connector up and every probed model lane answered"
    print("\n".join(lines + [f"  {_row('verdict')}{verdict}"]))
    return EXIT_DEAD if failed else (EXIT_UNDECIDED if undecided else EXIT_OK)


# --- entry point ---------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    """The CLI: one command, one instance service."""
    ap = argparse.ArgumentParser(
        prog="a0_instances.py",
        description="Read side of bring-up for the Agent Zero named instances (see the module docstring).",
    )
    ap.add_argument("command", choices=("fields", "lane", "grant", "prove"))
    ap.add_argument("service", help="instance service, e.g. a0-spark")
    ap.add_argument("--apply", action="store_true", help="grant: apply the plan (default: plan only)")
    ap.add_argument("--timeout", type=int, default=None, help="prove: seconds per lane (A0_PROVE_TIMEOUT)")
    ap.add_argument("--wait", type=float, default=0.0,
                    help="prove: poll the connector for up to this many seconds before judging it")
    return ap


def main(argv: list[str] | None = None) -> int:
    """Read the rendered project on stdin and run one command.

    Returns the command's exit status: 0 ok, 1 dead / refused before changing
    anything, 2 usage or unreadable input or undecided, 3 a contradicted
    model override. Every refusal is one sentence on stderr.
    """
    args = _parser().parse_args(sys.argv[1:] if argv is None else argv)
    stdin, stderr = sys.stdin, sys.stderr
    pmoves_dir = Path(os.environ.get("PMOVES_DIR") or Path(__file__).resolve().parents[1])
    runtime_uid = int(os.environ.get("A0_RUNTIME_UID") or DEFAULT_RUNTIME_UID)
    try:
        render = json.load(stdin)
    except (OSError, ValueError) as exc:
        print(f"ERROR: rendered compose document unreadable ({exc})", file=stderr)
        return EXIT_USAGE
    try:
        if args.command == "fields":
            _print_fields(instance_fields(render, args.service))
            return EXIT_OK
        if args.command == "lane":
            return cmd_lane(render, args.service, pmoves_dir)
        if args.command == "grant":
            return cmd_grant(render, args.service, args.apply, runtime_uid)
        return cmd_prove(
            render, args.service, pmoves_dir,
            docker=os.environ.get("A0_PROBE_DOCKER") or "docker",
            timeout=args.timeout or int(os.environ.get("A0_PROVE_TIMEOUT") or DEFAULT_PROVE_TIMEOUT),
            wait=max(0.0, args.wait),
        )
    except ToolError as exc:
        print(f"ERROR: {exc}", file=stderr)
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
