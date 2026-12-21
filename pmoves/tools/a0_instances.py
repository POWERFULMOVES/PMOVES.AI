#!/usr/bin/env python3
"""Field extractor for the Agent Zero named instances.

WHY
---
``docker-compose.a0-instances.yml`` carries two Agent Zero instances
(``a0-darkxside``, ``a0-spark``) whose correctness is a property of the
RENDERED compose project, not of the YAML text: which networks a service
joins, whether any of them is not ``internal: true``, where ``/a0/usr``
really lands after ``${VAR:-default}`` interpolation, and which compose
services its model URLs name. A bring-up that assumes any of those instead of
reading them is how an instance ends up pointed at a host it has no route to.

This tool reads a rendered ``docker compose ... config --format json`` document
(the base layer plus the instances overlay) on stdin and prints the facts for
one instance service as ``KEY=value`` lines a make recipe can ``eval``. It
never talks to Docker itself, never reads an env file and never writes
anything, so it is fully unit-testable against a fixture.

Printed keys (scalars are shell-quoted; list keys print as bash arrays so a
recipe can ``eval`` the output and iterate without word-splitting):

``service``            the compose service name
``container``          container_name
``image``              the image reference (no build stanza: it must exist locally)
``networks``           (list) networks the service joins, sorted
``external_networks``  (list) those declared ``external: true`` -- must pre-exist
``usr_dir``            host path bind-mounted at ``/a0/usr`` (presets live there)
``model_hosts``        (list) compose-service hosts named by ``A0_SET_*model`` URLs
``ports``              (list) ``<host_port>:<container_port>`` pairs
``a0_mounts``          (list) host paths bind-mounted under ``/a0`` -- the tree the
                       runtime user (uid 65532) must be able to write

``model_hosts`` is the reach contract made checkable: a0-spark names
``pmoves-ollama`` there, so ``up-a0-spark`` verifies that a running container
of that compose service shares a network with the instance BEFORE starting
it. a0-darkxside names none and gets no check.

``a0_mounts`` is the permission contract made checkable: the stock image runs
as uid 65532, a tree created by the operator is not writable by that user,
and "unwritable plugin dir" is failure 1 of the Known Road this lane follows.

Usage:
    docker compose -f docker-compose.base.yml -f docker-compose.a0-instances.yml \\
        config --format json | python3 tools/a0_instances.py a0-spark

Exit codes: 0 ok, 2 usage / unknown service / missing contract.
"""
from __future__ import annotations

import json
import shlex
import sys
from typing import Any
from urllib.parse import urlparse

USR_MOUNT_TARGET = "/a0/usr"
RUNTIME_MOUNT_PREFIX = "/a0/"
MODEL_URL_ENV_SUFFIX = "_model"
# Keys whose value is a space-joined list; printed as bash arrays.
LIST_KEYS = ("networks", "external_networks", "model_hosts", "ports", "a0_mounts")


def _services(render: dict[str, Any]) -> dict[str, Any]:
    """Return the rendered ``services`` mapping, or an empty mapping."""
    services = render.get("services") if isinstance(render, dict) else None
    return services if isinstance(services, dict) else {}


def _networks(service: dict[str, Any], render: dict[str, Any]) -> list[str]:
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


def _usr_dir(service: dict[str, Any]) -> str:
    """Host path of the ``/a0/usr`` bind, or ``""`` when there is none."""
    for mount in service.get("volumes") or []:
        if isinstance(mount, dict) and mount.get("target") == USR_MOUNT_TARGET:
            return str(mount.get("source") or "")
    return ""


def _model_hosts(service: dict[str, Any]) -> list[str]:
    """Hosts of ``A0_SET_*model`` values that are URLs.

    Only the framework's A0_SET_ prefix surface is read (PMOVES_MODEL_
    INTEGRATION_FRAMEWORK.md section 5: ``A0_SET_chat_model``,
    ``A0_SET_utility_model``). ``A0_SET_mcp_servers`` and the like do not end
    in ``_model`` and are ignored, so an MCP endpoint is never mistaken for a
    model lane.
    """
    env = service.get("environment")
    if not isinstance(env, dict):
        return []
    hosts: list[str] = []
    for key, value in env.items():
        if not str(key).startswith("A0_SET_") or not str(key).endswith(MODEL_URL_ENV_SUFFIX):
            continue
        parsed = urlparse(str(value or ""))
        if parsed.scheme in {"http", "https"} and parsed.hostname:
            hosts.append(parsed.hostname)
    return sorted(set(hosts))


def _ports(service: dict[str, Any]) -> list[str]:
    """Published ports as ``<host_port>:<container_port>`` strings."""
    out: list[str] = []
    for port in service.get("ports") or []:
        if isinstance(port, dict) and port.get("published") is not None:
            out.append(f"{port.get('published')}:{port.get('target')}")
    return out


def _a0_mounts(service: dict[str, Any]) -> list[str]:
    """Host paths BIND-mounted under ``/a0``, in mount order.

    Named volumes are skipped: Docker gives those the image's ownership. A
    bind is the operator's directory, and that is the one the runtime user
    cannot write until an ACL (or a chown) says so.
    """
    out: list[str] = []
    for mount in service.get("volumes") or []:
        if not isinstance(mount, dict) or mount.get("type", "bind") != "bind":
            continue
        target = str(mount.get("target") or "")
        source = str(mount.get("source") or "")
        if target.startswith(RUNTIME_MOUNT_PREFIX) and source:
            out.append(source)
    return out


def instance_fields(render: dict[str, Any], service: str) -> dict[str, Any]:
    """Return the bring-up facts for ``service``.

    Scalars are strings; every key in ``LIST_KEYS`` is a real list of strings.
    The lists are never flattened into a space-joined string on the way: a
    bind path may contain a space, and splitting it back would corrupt it.

    Raises ``KeyError`` when the service is absent or carries no ``/a0/usr``
    mount: an instance without a usr bind has nowhere to read presets from,
    and saying so beats starting it on the stock a0-presets download.
    """
    found = _services(render).get(service)
    if not isinstance(found, dict):
        raise KeyError(f"service {service!r} is not in the rendered project")
    nets = _networks(found, render)
    usr = _usr_dir(found)
    if not usr:
        raise KeyError(f"service {service!r} mounts nothing at {USR_MOUNT_TARGET}")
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


def main(argv: list[str] | None = None) -> int:
    """Read the rendered project on stdin and print one service's fields.

    Returns 0 on success and 2 on a usage error, an unreadable document or a
    service that breaks the instance contract (unknown, or no ``/a0/usr``).
    """
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] in {"-h", "--help"}:
        print(__doc__.split("Printed keys", 1)[0].strip(), file=sys.stderr)
        return 2
    try:
        render = json.load(sys.stdin)
    except (OSError, ValueError) as exc:
        print(f"ERROR: rendered compose document unreadable ({exc})", file=sys.stderr)
        return 2
    try:
        fields = instance_fields(render, args[0])
    except KeyError as exc:
        print(f"ERROR: {exc.args[0]}", file=sys.stderr)
        return 2
    for key, value in fields.items():
        if key in LIST_KEYS:
            items = " ".join(shlex.quote(str(item)) for item in value)
            print(f"{key}=({items})")
        else:
            print(f"{key}={shlex.quote(value)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
