"""Agent Zero named instances: a0-darkxside (operator) and a0-spark (node).

The two instances live in ``pmoves/docker-compose.a0-instances.yml`` and are
brought up through ``pmoves/mk/a0-instances.mk``. Everything here is offline:
the compose files, the presets, the port registry and the vocabularies are
read as text, and nothing talks to the Docker daemon. The one test that runs
the compose binary is opt-in and renders with EMPTY env files in a temp dir.

The lane exists because the stock ``pmoves-agent-zero-1`` on SPARK could not
reach its model: its live Default lane named ``http://172.17.0.1:11434`` (the
host Ollama as seen from docker0) while the container sat only on
``internal: true`` networks, so every send failed "Network unreachable". The
tests therefore pin the REACH contract, not just the shape:

  * ``a0-spark`` joins a network the ``pmoves-ollama`` compose service is on,
  * its Default lane and its A0_SET_ suit binding name that service,
  * no new presets file names the docker0 gateway or host.docker.internal,
  * every instance publishes on a non-internal network (ports only ACTIVATE
    there, moby/moby#36174).
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import urllib.error
import uuid
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlparse

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
PMOVES = REPO_ROOT / "pmoves"
BASE = PMOVES / "docker-compose.base.yml"
OVERLAY = PMOVES / "docker-compose.a0-instances.yml"
AGENTS = PMOVES / "docker-compose.agents.yml"
MEDIA = PMOVES / "docker-compose.media.yml"
MK = PMOVES / "mk" / "a0-instances.mk"
UP_SCRIPT = PMOVES / "scripts" / "a0_instance_up.sh"
PRESETS_DIR = PMOVES / "config" / "agent-zero"
DOCS_PAGE = PMOVES / "docs" / "operations" / "A0_INSTANCES.md"

INSTANCES = ("a0-darkxside", "a0-spark")
# stamp -> (compose service, usr-dir var, api port var, ui port var, bind var, api, ui)
CONTRACT = {
    "a0-darkxside": ("a0-darkxside", "A0_DARKXSIDE_USR_DIR", "A0_DARKXSIDE_PORT",
                     "A0_DARKXSIDE_UI_PORT", "A0_DARKXSIDE_BIND", 8380, 8381),
    "a0-spark": ("a0-spark", "A0_SPARK_USR_DIR", "A0_SPARK_PORT",
                 "A0_SPARK_UI_PORT", "A0_SPARK_BIND", 8480, 8481),
}
STOCK_API_PORT, STOCK_UI_PORT = 8080, 8081
OLLAMA_SERVICE = "pmoves-ollama"
# The only addresses that are NOT reachable by construction from the compose
# networks: the docker0 host gateway and the host-gateway alias.
FORBIDDEN_LANES = ("172.17.0.1", "host.docker.internal", "pmoves-dgx-spark")

_INTERP = re.compile(r"\$\{[A-Z0-9_]+:-(.*?)\}", re.S)
_PORT = re.compile(
    r"^\$\{(?P<bind>[A-Z0-9_]+):-(?P<bind_default>[^}]+)\}:"
    r"\$\{(?P<var>[A-Z0-9_]+):-(?P<port>\d+)\}:(?P<target>\d+)$"
)


def _load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _defaults(text: str) -> str:
    """Reduce ``${VAR:-default}`` interpolation to its defaults."""
    return _INTERP.sub(lambda m: m.group(1), str(text))


def _env(service: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in service.get("environment") or []:
        key, _, value = str(item).partition("=")
        out[key] = _defaults(value)
    return out


def _binds(service: dict[str, Any]) -> dict[str, str]:
    """container target -> default host source, for short-syntax binds only."""
    out: dict[str, str] = {}
    for mount in service.get("volumes") or []:
        if isinstance(mount, str):
            source, target = _defaults(mount).split(":", 1)
            out[target] = source
    return out


def _overlay() -> dict[str, Any]:
    return _load(OVERLAY)["services"]


def _ports(service: dict[str, Any]) -> list[dict[str, str]]:
    return [m.groupdict() for m in map(_PORT.match, service["ports"]) if m]


def _all_make_targets() -> set[str]:
    """Targets declared by pmoves/Makefile and every mk/*.mk module."""
    targets: set[str] = set()
    files = [PMOVES / "Makefile", *sorted((PMOVES / "mk").glob("*.mk"))]
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Za-z0-9_./-]+):", line)
            if m:
                targets.add(m.group(1))
    return targets


def _load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, PMOVES / "tools" / "a0_instances.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_bash_resolver():
    """`pmoves.tools.bash_resolver`, loaded by path like ``_load_tool`` (this
    file never imports ``pmoves.tools`` as a package). ``resolve_bash()`` never
    returns the WSL stub on Windows, where a bare ``"bash"`` as argv[0]
    resolves to System32\bash.exe."""
    spec = importlib.util.spec_from_file_location(
        "a0_instances_bash_resolver", PMOVES / "tools" / "bash_resolver.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Called at USE time, never at import: a bare "bash" as argv[0] is the WSL
# stub on Windows (System32\bash.exe is searched before PATH), and a host
# without Git for Windows must SKIP these tests, not fail to collect this
# module (resolve_bash() would raise BashNotFoundError at import).
_resolve_bash = _load_bash_resolver().resolve_bash


def _load_models_sync():
    spec = importlib.util.spec_from_file_location(
        "models_sync_a0_instances", PMOVES / "tools" / "models" / "models_sync.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- shape ------------------------------------------------------------------


def test_overlay_declares_exactly_the_two_instances_as_image_only_services():
    services = _overlay()
    assert sorted(services) == sorted(INSTANCES)
    for name, service in services.items():
        assert "build" not in service, f"{name}: the instances ride the stock image"
        assert service["image"] == "${A0_INSTANCE_IMAGE:-pmoves-agent-zero:latest}"
        assert service["container_name"] == f"pmoves-{name}"
        assert service["restart"] == "unless-stopped"
        test = " ".join(service["healthcheck"]["test"])
        assert "healthz" in test or "localhost:80/" in test
        assert service["healthcheck"]["start_period"] == "120s"


@pytest.mark.parametrize("name", INSTANCES)
def test_env_chain_is_the_stock_agent_tier(name):
    service = _overlay()[name]
    assert service["env_file"] == ["env.shared", "env.tier-agent"]
    assert service["cap_drop"] == ["ALL"]
    assert {"NET_BIND_SERVICE", "CHOWN", "SETGID", "SETUID"} == set(service["cap_add"])
    # Soft defaults only: a `${VAR:?}` guard resolves project-wide and blocks
    # every compose invocation on a node without that variable.
    raw = yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))["services"][name]["environment"]
    assert not any(":?" in str(item) for item in raw)


def test_every_volume_root_is_isolated_from_the_other_instances():
    """No named instance shares an /a0/* host path with any other A0 instance.

    The two sidecars are not compared with each other: both default their usr
    dir to ``./usr`` on purpose (they run on different nodes).
    """
    targets = ("/a0/usr", "/a0/memory", "/a0/knowledge")
    others: dict[str, set[str]] = {
        "agent-zero": {_binds(_load(AGENTS)["services"]["agent-zero"])[t] for t in targets},
    }
    for sidecar, compose in (("agent-zero-darkxside", "docker-compose.darkxside-sidecar.yml"),
                             ("agent-zero-spark", "docker-compose.spark-sidecar.yml")):
        others[sidecar] = {_binds(_load(PMOVES / compose)["services"][sidecar])[t] for t in targets}
    roots = {name: {_binds(_overlay()[name])[t] for t in targets} for name in INSTANCES}
    assert not (roots["a0-darkxside"] & roots["a0-spark"]), "the two new instances share a root"
    for name in INSTANCES:
        for other, paths in others.items():
            assert not (roots[name] & paths), f"{name} shares a data root with {other}"
        assert all(p.startswith(f"./data/a0-instances/{name.removeprefix('a0-')}/") for p in roots[name])


def test_data_root_is_gitignored():
    patterns = [line.strip() for line in (PMOVES / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "data/a0-instances/" in patterns


# --- ports ------------------------------------------------------------------


@pytest.mark.parametrize("name", INSTANCES)
def test_ports_follow_the_documented_offset_and_bind_loopback(name):
    """The elder overlay documents the scheme: stock 8080/8081 + 100 per edition."""
    _svc, _usr, api_var, ui_var, bind_var, api, ui = CONTRACT[name]
    ports = {p["var"]: p for p in _ports(_overlay()[name])}
    assert set(ports) == {api_var, ui_var}
    assert int(ports[api_var]["port"]) == api and int(ports[ui_var]["port"]) == ui
    assert int(ports[api_var]["target"]) == 8080 and int(ports[ui_var]["target"]) == 80
    # API/UI pair keeps the stock spacing, on a whole +100 step.
    assert (api - STOCK_API_PORT) % 100 == 0 and ui - api == STOCK_UI_PORT - STOCK_API_PORT
    for p in ports.values():
        assert p["bind"] == bind_var and p["bind_default"] == "127.0.0.1"


def test_the_offset_pairs_do_not_collide_and_the_200_slot_is_taken():
    """Why 8380 and not 8280: 8281 is invidious-companion-proxy's."""
    registry = _load(PMOVES / "configs" / "ports.yaml")["services"]
    claimed: dict[int, list[str]] = {}
    for svc, entry in registry.items():
        for slot, spec in (entry.get("slots") or {}).items():
            if spec.get("host_port"):
                claimed.setdefault(int(spec["host_port"]), []).append(f"{svc}.{slot}")
    for port in (8380, 8381, 8480, 8481):
        mine = [c for c in claimed[port] if c.split(".")[0] in INSTANCES]
        assert mine and all(c.split(".")[0] in INSTANCES for c in claimed[port]), (port, claimed[port])
    assert any("invidious-companion-proxy" in c for c in claimed[8281])


@pytest.mark.parametrize("name", INSTANCES)
def test_every_published_slot_is_in_the_port_registry(name):
    registry = _load(PMOVES / "configs" / "ports.yaml")["services"][name]["slots"]
    for p in _ports(_overlay()[name]):
        slot = registry[p["var"]]
        assert slot["host_port"] == int(p["port"])
        assert slot["container_port"] == int(p["target"])
        assert slot["port_var"] == p["var"] and slot["bind_var"] == p["bind"]
        assert "docker-compose.a0-instances.yml" in slot["compose_files"]


# --- network wiring ---------------------------------------------------------


def _network_internality() -> dict[str, bool | None]:
    """network -> internal? None = external or unstated (the bind ratchet's rule)."""
    out: dict[str, bool | None] = {}
    for net, spec in _load(BASE)["networks"].items():
        if spec.get("external"):
            out[net] = None
        else:
            out[net] = bool(spec.get("internal"))
    return out


@pytest.mark.parametrize("name", INSTANCES)
def test_each_instance_joins_a_non_internal_network(name):
    """A port on an internal-only container is stored and never activated."""
    internal = _network_internality()
    nets = _overlay()[name]["networks"]
    assert nets, f"{name} joins no network"
    assert all(n in internal for n in nets), f"unknown network in {nets}"
    assert any(not internal[n] for n in nets), f"{name} is internal-only: {nets}"


@pytest.mark.parametrize("name", INSTANCES)
def test_declared_networks_env_equals_the_networks_list(name):
    service = _overlay()[name]
    assert sorted(_env(service)["PMOVES_NETWORKS"].split(",")) == sorted(service["networks"])


def test_spark_shares_a_network_with_the_compose_ollama_service():
    """THE reach contract: same network = DNS name resolves, east-west."""
    ollama = _load(MEDIA)["services"][OLLAMA_SERVICE]
    spark = _overlay()["a0-spark"]["networks"]
    shared = sorted(set(ollama["networks"]) & set(spark))
    assert shared, f"a0-spark {spark} and {OLLAMA_SERVICE} {ollama['networks']} share nothing"
    # And the shared network is a declared one, reachable by service DNS.
    assert all(n in _load(BASE)["networks"] for n in shared)


def test_spark_reaches_ollama_without_a_host_route():
    """No extra_hosts and no bridge: the host is never in the path."""
    spark = _overlay()["a0-spark"]
    assert "extra_hosts" not in spark
    sources = [str(m).split(":", 1)[0] for m in spark["volumes"]]
    assert "${DOCKER_SOCK:-/var/run/docker.sock}" not in sources and "./env.shared" not in sources


def test_what_spark_is_actually_withheld_is_the_file_and_the_socket_not_the_env():
    """The claim must be exact: `env_file` injects env.shared into BOTH instances.

    What a0-spark does not get is the rw FILE mount of env.shared and the
    Docker socket. Saying "it does not mount env.shared" without that
    distinction is false, and was flagged as such in review.
    """
    services = _overlay()
    stock = _load(AGENTS)["services"]["agent-zero"]["env_file"]
    for name in INSTANCES:
        assert services[name]["env_file"] == stock == ["env.shared", "env.tier-agent"]
    darkxside_sources = [_defaults(m).split(":", 1)[0] for m in services["a0-darkxside"]["volumes"]]
    assert "./env.shared" in darkxside_sources and "/var/run/docker.sock" in darkxside_sources
    header = OVERLAY.read_text(encoding="utf-8")
    assert "still injects env.shared + env.tier-agent" in header


# Names the image's OWN code reads from the process environment and that no
# `environment:` block of this overlay sets. Each one is a feature the
# instance offers (A2A auth, the TensorZero lane, the e2b and notebook MCP
# commands, CHIT signing inside the container).
ENV_FILE_ONLY = {
    "SUPABASE_JWT_SECRET": "agent-zero/python/features/a2a/server.py",
    "TENSORZERO_URL": "agent-zero/mcp_server.py",
    "E2B_API_KEY": "agent-zero/mcp_server.py",
    "NOTEBOOK_API_URL": "agent-zero/main.py",
    "CHIT_SIGNING_KEY": "agent-zero/mcp_server.py",
}
_ENV_READ = re.compile(
    r"""(?:os\.environ(?:\.get|\[)|os\.getenv|getenv|get_secret|env_str|env_bool|env_int|get_env)"""
    r"""\(?\s*["']([A-Z][A-Z0-9_]{2,})["']""")


def _names_read_from_the_process_env() -> dict[str, set[str]]:
    """variable -> the image files that read it (services/agent-zero + services/common)."""
    services = PMOVES / "services"
    out: dict[str, set[str]] = {}
    for folder in ("agent-zero", "common"):
        for path in (services / folder).rglob("*.py"):
            if "tests" in path.relative_to(services).parts:
                continue
            for name in _ENV_READ.findall(path.read_text(encoding="utf-8")):
                out.setdefault(name, set()).add(str(path.relative_to(services)))
    return out


def test_the_env_file_is_load_bearing_not_decorative():
    """Decision (2026-12-22): a0-spark's env is NOT narrowed. This is why.

    The image's own code reads the PROCESS environment by name -- the
    supervisor (`services/agent-zero`) and `services/common` here, and the
    fork's provider-key lookup (`<SERVICE>_API_KEY` through `os.getenv`,
    helpers/dotenv.py + models.get_api_key at 3290759a1), whose name depends
    on whichever provider a user selects. Most of those names are in no
    `environment:` block of this overlay: they reach the container only
    through `env_file`. Dropping `env_file` for an explicit list would
    switch them off silently -- `/healthz` stays 200 while A2A auth, the
    TensorZero lane, the e2b and notebook MCP commands and CHIT signing stop
    working inside the instance.
    """
    read = _names_read_from_the_process_env()
    explicit = set(_env(_overlay()["a0-spark"])) | set(_env(_overlay()["a0-darkxside"]))
    for name, where in ENV_FILE_ONLY.items():
        assert where in read.get(name, ()), f"the image no longer reads {name} in {where}; re-measure"
        assert name not in explicit, f"{name} is now set explicitly; is env_file still the contract?"
    # the set is open, not a handful: most of what the image reads is not spelled out
    assert len(set(read) - explicit) > len(read) // 2
    for name in INSTANCES:
        assert _overlay()[name]["env_file"] == ["env.shared", "env.tier-agent"] == \
            _load(AGENTS)["services"]["agent-zero"]["env_file"]


def test_spark_has_no_docker_socket_and_advertises_no_docker_mcp():
    """Decision (2026-12-22): the socket stays unmounted on a0-spark.

    In this deployment the socket serves ONE consumer, the `docker` MCP
    server (`mcp/docker`, started through `docker run --mount
    type=bind,src=/var/run/docker.sock,...`) -- the stock orchestrator's
    operator posture. A0's own code execution does not use it under
    --dockerized=true: `_resolve_ssh_enabled` makes "auto" `not
    runtime.is_dockerized()`, so the tool runs a local in-container shell.
    Without the socket the MCP entry is omitted too, so nothing advertises a
    tool that cannot work.
    """
    service = _overlay()["a0-spark"]
    assert not any("docker.sock" in _defaults(m) for m in service["volumes"])
    assert "mcp/docker" not in _env(service)["A0_SET_mcp_servers"]
    assert "group_add" not in service, "no DOCKER_GID grant without a socket"
    assert "--dockerized=true" in _env(service)["AGENT_ZERO_EXTRA_ARGS"]
    # the operator instance keeps the posture, so the asymmetry is deliberate
    operator = _overlay()["a0-darkxside"]
    assert any("docker.sock" in _defaults(m) for m in operator["volumes"])
    assert "mcp/docker" in _env(operator)["A0_SET_mcp_servers"]
    # and the reason is on the record in both files
    assert "_resolve_ssh_enabled" in OVERLAY.read_text(encoding="utf-8")
    assert "_resolve_ssh_enabled" in DOCS_PAGE.read_text(encoding="utf-8")


# --- presets + suit binding -------------------------------------------------


def _preset(name: str) -> list[dict[str, Any]]:
    return _load(PRESETS_DIR / f"model-presets-{name}.yaml")


@pytest.mark.parametrize(
    "path", sorted(PRESETS_DIR.glob("model-presets-*.yaml")), ids=lambda p: p.name
)
def test_preset_files_are_valid(path):
    """The A0 _model_config contract every variant must hold, old and new."""
    presets = _load(path)
    assert isinstance(presets, list) and presets, f"{path.name}: no presets"
    names = [p.get("name") for p in presets]
    assert names[0] == "Default", f"{path.name}: first preset must be Default"
    assert len(set(names)) == len(names), f"{path.name}: duplicate preset names"
    for preset in presets:
        for slot in ("chat", "utility", "embedding"):
            block = preset.get(slot)
            assert isinstance(block, dict), f"{path.name}:{preset['name']}:{slot} missing"
            assert block.get("provider") and block.get("name"), f"{path.name}:{slot}"
            assert isinstance(block.get("kwargs", {}), dict)
            for key in ("rl_requests", "rl_input", "rl_output"):
                if key in block:
                    assert isinstance(block[key], int) and not isinstance(block[key], bool)
        embed = preset["embedding"]
        # A0 hands the embedding name straight to litellm without adding the
        # provider prefix; huggingface is the fork's LOCAL_EMBEDDING exception.
        assert embed["provider"] == "huggingface" or embed["name"].startswith((
            embed["provider"] + "/", "openai/")), f"{path.name}: embedding name needs its provider prefix"


def _string_values(node: Any) -> list[str]:
    """Every string in a parsed document (comments are not part of it)."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for value in node.values() for s in _string_values(value)]
    if isinstance(node, list):
        return [s for value in node for s in _string_values(value)]
    return []


@pytest.mark.parametrize("name", INSTANCES)
def test_no_new_preset_lane_names_an_unreachable_ollama_address(name):
    """The DATA must not carry the docker0 gateway or the host alias.

    The header comments name those addresses on purpose, to say why they are
    wrong -- so the check walks parsed values, not raw text.
    """
    values = _string_values(_preset(name))
    for forbidden in FORBIDDEN_LANES:
        hits = [v for v in values if forbidden in v]
        assert not hits, f"model-presets-{name}.yaml lane names {forbidden}: {hits}"


def test_spark_default_lane_is_the_compose_ollama_service():
    ms = _load_models_sync()
    default = _preset("a0-spark")[0]
    for slot in ("chat", "utility"):
        lane = default[slot]
        assert lane["provider"] == "ollama"
        assert lane["api_base"] == ms.A0_OLLAMA_API_BASE == f"http://{OLLAMA_SERVICE}:11434"
        # Bare model names, bare host: litellm appends the provider and /api/.
        assert "/" not in lane["name"] and not lane["api_base"].endswith("/v1")
    assert default["embedding"]["provider"] == "huggingface"  # in-container, no endpoint
    # Local-first = Default is local; cloud stays selectable by name.
    assert all(p["name"].startswith("Cloud:") for p in _preset("a0-spark")[1:])


# The binding that exists (operator decision 2026-12-22): first bring-up runs
# on the tags the lane ALREADY holds, measured with GET /api/tags on the
# compose Ollama (pmoves-pmoves-ollama-1, host-published 127.0.0.1:11435) --
# not the host systemd Ollama on :11434, which holds different tags.
BOUND_TAGS = {"chat": "qwen3-coder-next:latest", "utility": "qwen3:30b-a3b-q4_K_M"}
# The larger suits, the earlier binding: still declared, NOT bound, documented.
LATER_OPTION_SUITS = {"gemma4-dense": ("A0_SET_chat_model", "gemma4:31b"),
                      "qwen3.6": ("A0_SET_utility_model", "qwen3.6:27b-q4_K_M")}


def test_spark_binding_is_pinned_between_compose_and_presets_on_pulled_tags():
    """Framework section 5, for the binding that exists: each A0_SET_ value
    carries the Default lane's model on the compose Ollama, and the label
    names the same tags. No suit is bound on first bring-up."""
    service = _overlay()["a0-spark"]
    env = _env(service)
    default = _preset("a0-spark")[0]
    ms = _load_models_sync()
    for slot, prefix_env in (("chat", "A0_SET_chat_model"), ("utility", "A0_SET_utility_model")):
        model = BOUND_TAGS[slot]
        url = urlparse(env[prefix_env])
        assert f"http://{url.hostname}:{url.port}" == ms.A0_OLLAMA_API_BASE
        assert url.path == f"/v1/{model}", "compose A0_SET_ value does not carry the bound tag"
        assert default[slot]["name"] == model, "Default lane and the bound tag drifted apart"
        assert "/" not in model and not model.startswith("ollama/"), "bare tag, litellm adds the rest"
    assert service["labels"]["com.pmoves.model-tags"].split(",") == list(BOUND_TAGS.values())
    assert "com.pmoves.model-suits" not in service["labels"], "no suit is bound; the label must not say one is"


def test_the_larger_suits_stay_declared_and_documented_as_later_options():
    """gemma4-dense and qwen3.6 are not bound and not lost."""
    env = _env(_overlay()["a0-spark"])
    for suit_name, (prefix_env, model) in LATER_OPTION_SUITS.items():
        suit = _load(PMOVES / "configs" / "model-suits" / f"{suit_name}.yaml")
        # still a declared suit, with the prefix it would bind through
        assert suit["agent_zero"]["a0_set_prefix"] == prefix_env
        assert suit["model_config"]["model_name"] == model
        # and not bound anywhere on either instance
        assert model not in env["A0_SET_chat_model"] and model not in env["A0_SET_utility_model"]
        for name in INSTANCES:
            assert model not in _string_values(_preset(name)), f"{name} still names {model}"
    text = DOCS_PAGE.read_text(encoding="utf-8")
    for token in ("gemma4-dense", "qwen3.6:27b-q4_K_M", "later option"):
        assert token in text, f"A0_INSTANCES.md no longer names {token}"


def test_darkxside_offers_the_same_pulled_local_lane_by_name():
    """a0-darkxside binds no local weights of its own: Default stays the
    operator's cloud lane. The pull-free local lane is its third preset,
    identical to a0-spark's Default, so both instances carry it."""
    presets = _preset("a0-darkxside")
    assert [p["name"] for p in presets] == [
        "Default", "Cloud: GLM-5.3 (TensorZero)", "Local: SPARK (compose Ollama)"]
    local = presets[2]
    spark_default = _preset("a0-spark")[0]
    for slot in ("chat", "utility", "embedding"):
        assert local[slot] == spark_default[slot], slot
    # and that lane's host is one this instance shares a network with
    ms = _load_models_sync()
    assert local["chat"]["api_base"] == ms.A0_OLLAMA_API_BASE
    assert "pmoves_api" in _overlay()["a0-darkxside"]["networks"]


def test_darkxside_lane_is_the_operator_cloud_lane():
    default = _preset("a0-darkxside")[0]
    sidecar = _load(PRESETS_DIR / "model-presets-darkxside.yaml")[0]
    for slot in ("chat", "utility"):
        assert default[slot]["provider"] == sidecar[slot]["provider"] == "zai_coding"
        assert default[slot]["name"] == sidecar[slot]["name"]
    assert _env(_overlay()["a0-darkxside"])["ZAI_CODING_API_KEY"] == ""  # ${Z_AI_API_KEY:-}, never a literal


# --- instance stamps, identity, mesh ---------------------------------------


@pytest.mark.parametrize("name", INSTANCES)
def test_instance_stamp_resolves_its_own_usr_dir_and_never_the_docked_one(name, monkeypatch, tmp_path):
    ms = _load_models_sync()
    stamp = name
    _svc, usr_var, *_rest = CONTRACT[stamp]
    assert ms.A0_INSTANCE_USR_ENV[stamp] == usr_var
    usr_mount = [m for m in _overlay()[name]["volumes"] if str(m).endswith(":/a0/usr")]
    assert usr_mount == [f"${{{usr_var}:-./data/a0-instances/{name.removeprefix('a0-')}/usr}}:/a0/usr"]
    for var in ms.A0_INSTANCE_USR_ENV.values():
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(SystemExit) as refused:
        ms._a0_presets_out_path(stamp)
    assert refused.value.code == 2, "a variant run must refuse the docked live presets"
    monkeypatch.setenv(usr_var, str(tmp_path / "usr"))
    assert ms._a0_presets_out_path(stamp) == tmp_path / "usr" / "plugins" / "_model_config" / "presets.yaml"


def test_identity_labels_are_declared_identities_and_invent_nothing():
    """Every identity label is a DECLARED identity (operator, 2026-12-22).

    `darkxside` is the operator's persona. `spark-a0` is the node instance's
    own identity, minted by the z890-a0 precedent: canonical `spark-a0`, node
    `spark`, alias `SPARK-A0`, register spelling `SPARK-A0 (pmoves-docked-a0)`
    -- the `<node>-<harness>` convention (spark-claude, spark-kimi,
    spark-crush, z890-a0). The label equals the canonical; the harness, the
    agent and the form resolve; and the mint is exactly as deep as the
    precedent -- no registry key, no signature, no signing card, no node
    default. The gate accepts the spelling; nothing else is claimed.
    """
    vocabulary = _load(PMOVES / "config" / "identity_vocabulary.yaml")
    by_canonical = {i["canonical"]: i for i in vocabulary["identities"]}
    harnesses = {h["canonical"] for h in vocabulary["harnesses"]}
    nodes = {n["canonical"]: n for n in _load(PMOVES / "configs" / "node-vocabulary.yaml")["nodes"]}
    agents = set(_load(PMOVES / "config" / "agent_registry.yaml")["agents"])
    signatures = set(_load(PMOVES / "config" / "agent_signatures.yaml")["signatures"])
    cards = {c["h"]["agent_id"] for c in _load(PMOVES / "config" / "signing_identity_cards.yaml")["cards"]}
    forms = {p.stem for p in (PMOVES / "configs" / "agents" / "forms").glob("*.yaml")}
    assert {"z890-a0", "spark-claude", "darkxside"} <= set(by_canonical), "the convention moved"

    mint, precedent = by_canonical["spark-a0"], by_canonical["z890-a0"]
    assert mint["node"] == "spark" and "spark" in nodes
    assert mint["aliases"] == ["SPARK-A0"]
    assert set(mint) == set(precedent), "minted with a field the precedent does not carry"
    assert "register_form" not in mint
    for where, declared in (("agent_registry.yaml", agents), ("agent_signatures.yaml", signatures),
                            ("signing_identity_cards.yaml", cards)):
        assert "spark-a0" not in declared, f"spark-a0 was minted into {where}; deeper than z890-a0"
        assert "z890-a0" not in declared, f"the precedent changed: z890-a0 is now in {where}"
    for node in ("spark", "z890"):
        for block in ("default_identity", "cipher_agent_id"):
            assert not any("a0" in key for key in (nodes[node].get(block) or {})), \
                f"node-vocabulary wires an a0 harness on {node}; the precedent does not"

    for name, service in _overlay().items():
        labels = service["labels"]
        label = labels["com.pmoves.identity"]
        assert label in by_canonical, f"{name}: {label!r} is not a declared identity"
        assert label == {"a0-darkxside": "darkxside", "a0-spark": "spark-a0"}[name]
        assert labels["com.pmoves.harness"] in harnesses
        assert labels["com.pmoves.agent"] in agents
        assert labels["com.pmoves.a0.instance"] == name
        profile = labels.get("com.pmoves.agent-profile")
        assert profile is None or (PMOVES / "configs" / "agent-profiles" / f"{profile}.yaml").is_file()
        # load_form() raises on a missing file, so the form name must resolve.
        form = _env(service)["AGENT_FORM"]
        assert form in forms, f"{name}: AGENT_FORM={form} has no form file"

    # The register gate resolves the spelling each instance will sign with.
    spec = importlib.util.spec_from_file_location(
        "identity_lineage_a0_instances", PMOVES / "tools" / "identity_lineage.py")
    assert spec is not None and spec.loader is not None
    lineage = importlib.util.module_from_spec(spec)
    # registered before exec: its dataclasses resolve annotations through sys.modules
    sys.modules[spec.name] = lineage
    spec.loader.exec_module(lineage)
    vocab = lineage.load_vocabulary()
    for author, identity in (("SPARK-A0 (pmoves-docked-a0)", "spark-a0"),
                             ("DARKXSIDE (pmoves-docked-a0)", "darkxside")):
        assert lineage.canonical_identity(author, vocab) == identity
        worn = lineage.wearing(author, vocab)
        assert worn.identity == identity and worn.harness == "pmoves-docked-a0"


@pytest.mark.parametrize("name", INSTANCES)
def test_bus_consumer_is_off_by_default_and_instance_scoped(name):
    env = _env(_overlay()[name])
    # The stock agent-zero consumes agentzero.task.v1 under these defaults; an
    # extra instance must neither share the consumer (steals) nor copy (runs all).
    assert env["AGENTZERO_JETSTREAM"] == "false"
    assert env["AGENTZERO_DURABLE_PREFIX"] == f"agentzero-{name}" != "agentzero"
    assert env["AGENTZERO_QUEUE"] == f"agentzero-{name}" != "agentzero-workers"
    assert env["SERVICE_SLUG"] == name
    assert name.removeprefix("a0-").upper() in env["SERVICE_NAME"].upper()


def test_mesh_names_are_distinct_across_instances():
    slugs = [_env(_overlay()[n])["SERVICE_SLUG"] for n in INSTANCES]
    prefixes = [_env(_overlay()[n])["AGENTZERO_DURABLE_PREFIX"] for n in INSTANCES]
    assert len(set(slugs)) == len(set(prefixes)) == len(INSTANCES)


# --- bring-up: make module, script, docs ------------------------------------

REQUIRED_TARGETS = frozenset({
    "a0-instances-render", "a0-instances-presets-status", "a0-instances-stock-image",
    "up-a0-darkxside", "down-a0-darkxside", "a0-darkxside-status", "a0-darkxside-logs",
    "a0-darkxside-prove",
    "up-a0-spark", "down-a0-spark", "a0-spark-status", "a0-spark-logs", "a0-spark-prove",
})


def _recipes_of(target: str) -> list[str]:
    """The recipe lines (tab-indented) of ``target`` in mk/a0-instances.mk."""
    lines = MK.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{target}:"))
    out: list[str] = []
    for line in lines[start + 1:]:
        if line.startswith("\t"):
            out.append(line)
        elif line.strip():
            break
    return out


def _make_plan(env: dict[str, str], target: str, *assigns: str) -> subprocess.CompletedProcess:
    """`make -n` for ``target`` under the repo's docker stub (stub_docker_path).

    Prints the plan; the only lines it does run are the public targets'
    $(MAKE) sub-makes, which are -n as well. The stub is still required: the
    destructive-call guard refuses a `make up-*` spawn from a test unless
    docker resolves to the stub first.
    """
    return subprocess.run(
        ["make", "-n", "--no-print-directory", "-C", str(PMOVES), target, *assigns],
        env=env, capture_output=True, text=True, timeout=120,
    )


def test_make_module_is_included_and_declares_the_known_road():
    targets = _all_make_targets()
    assert REQUIRED_TARGETS <= targets, sorted(REQUIRED_TARGETS - targets)
    includes = [line.strip() for line in (PMOVES / "Makefile").read_text(encoding="utf-8").splitlines()
                if line.startswith("include ")]
    # mk/a0-elder.mk is on main but never included: its documented road is dead.
    assert "include mk/a0-instances.mk" in includes


def test_no_mutating_recipe_line_carries_make_so_dry_runs_stay_dry():
    """GNU make executes a `$(MAKE)` line even under -n; keep them apart."""
    mutating = re.compile(r"\bup\s+-d\b|\bstop\b|\brm\s+-f\b|\bdown\b|\bpull\b|\bbuild\b")
    text = MK.read_text(encoding="utf-8")
    recipes = [line for line in text.splitlines() if line.startswith("\t")]
    for line in recipes:
        if "$(MAKE)" in line:
            assert not mutating.search(line), line
    # Every compose call in a recipe goes through a project-pinned prefix; no
    # recipe spells out `docker compose` itself.
    assert text.count("A0_INSTANCES_DC = docker compose -p $(PROJECT)") == 1
    assert not any("docker compose" in line for line in recipes), "raw compose call in a recipe"
    # `down` would remove the networks the whole `pmoves` project shares.
    assert not any(re.search(r"\bdown\b", line) for line in recipes if "echo" not in line)


def test_stock_image_target_is_build_only():
    """Finding 1: `up-agents` is a monolith `up -d` and recreates a running
    stack, so obtaining the image needs a road that touches no container."""
    recipe = _recipes_of("a0-instances-stock-image")
    assert len(recipe) == 1
    line = recipe[0].strip()
    assert line.startswith("@$(OVERLAY_DC) $(OVERLAY_CORE) $(OVERLAY_AGENTS) build agent-zero")
    assert not re.search(r"\b(up|down|stop|restart|rm|pull|run)\b", line)


@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_make_normalises_dry_run_with_the_siblings_truth_table(stub_docker_path):
    """Finding 2: `DRY_RUN=true` is a plan here exactly as for up-a0-archon-scoped."""
    for value, expected in (("true", "1"), ("TRUE", "1"), ("yes", "1"), ("on", "1"), ("1", "1"),
                            (" true ", "1"), ("", "0"), ("0", "0"), ("false", "0"), ("no", "0"),
                            ("off", "0")):
        plan = _make_plan(dict(stub_docker_path), "up-a0-spark", f"DRY_RUN={value}")
        assert plan.returncode == 0, plan.stderr
        handed = [line for line in plan.stdout.splitlines() if "DRY_RUN='" in line]
        assert handed and f"DRY_RUN='{expected}'" in handed[0], (value, plan.stdout[-600:])


@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_make_validates_the_acceptance_knobs_and_hands_them_over_normalised(stub_docker_path):
    """Finding 3: `up` ends on the lane proof; the two knobs are checked by make."""
    plan = _make_plan(dict(stub_docker_path), "up-a0-spark", "A0_UP_ACCEPT=0", "A0_UP_WAIT=45")
    assert plan.returncode == 0, plan.stderr
    handed = [line for line in plan.stdout.splitlines() if "A0_UP_ACCEPT='" in line]
    assert handed and "A0_UP_ACCEPT='0'" in handed[0] and "A0_UP_WAIT='45'" in handed[0]
    plan = _make_plan(dict(stub_docker_path), "up-a0-spark")
    assert "A0_UP_ACCEPT='1'" in plan.stdout and "A0_UP_WAIT='600'" in plan.stdout
    for knob, sentence in (("A0_UP_ACCEPT=maybe", "A0_UP_ACCEPT must be 0 or 1"),
                           ("A0_UP_WAIT=soon", "A0_UP_WAIT must be a number of seconds")):
        plan = _make_plan(dict(stub_docker_path), "up-a0-spark", knob)
        assert plan.returncode != 0 and sentence in plan.stderr, plan.stderr
        assert "bash scripts/a0_instance_up.sh" not in plan.stdout


@pytest.mark.skipif(shutil.which("make") is None, reason="make not available")
def test_make_refuses_an_unknown_instance_before_any_recipe(stub_docker_path):
    plan = _make_plan(dict(stub_docker_path), "_a0-instances-up", "A0_INSTANCE=bogus")
    assert plan.returncode != 0 and "A0_INSTANCE must be one of" in plan.stderr
    assert "bash scripts/a0_instance_up.sh" not in plan.stdout


def _script_body() -> list[str]:
    return [line for line in UP_SCRIPT.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def test_up_script_checks_the_lane_before_anything_and_starts_last():
    """Findings 2 and 5, and the pipefail/stderr hazards (informational)."""
    if shutil.which("bash") is None:
        pytest.skip("bash not available")
    text = UP_SCRIPT.read_text(encoding="utf-8")
    assert subprocess.run([_resolve_bash(), "-n", str(UP_SCRIPT)], capture_output=True, text=True).returncode == 0
    body = _script_body()

    def at(pattern: str) -> list[int]:
        return [i for i, line in enumerate(body) if re.search(pattern, line)]

    up = at(r"^\s*compose up -d")
    assert len(up) == 1
    # After `compose up` nothing may change anything: only the acceptance block
    # (a bounded wait, then `prove`) and messages are allowed to follow.
    after = body[up[0] + 1:]
    assert not any(re.search(r"compose (up|down|stop|rm)|\bdocker |setfacl|\bcp ", line) for line in after), after
    assert any('prove "$service"' in line for line in after), "bring-up must end on the lane proof"
    # The lane the runtime will use is read first; reach, permissions, the
    # plan-mode exit and the seed all come after it, in that order.
    lane, reach = at(r"tool lane"), at(r"for host in \$\{lane_compose_hosts")
    apply, dry = at(r"grant_args\+=\(--apply\)"), at(r"^\s*if is_dry_run; then")
    seed = at(r'\bcp "')
    assert lane and reach and apply and dry and len(seed) == 1
    assert lane[0] < reach[0] < apply[0] < dry[0] < seed[0] < up[0]
    assert at(r'^\s*if is_dry_run; then') [0] < at(r"compose up -d")[0], "plan mode exits before the start"
    assert at(r'\[ ! -f "\$dst" \]')[-1] < seed[0], "a live presets file is never overwritten"
    # ... and the A0_SET_ environment is never mistaken for that lane.
    assert "model_hosts" not in "\n".join(body)
    # Permissions are the tool's (plan, then apply, operator-owned entries only).
    assert not at(r"^\s*setfacl") and "setfacl -R" not in "\n".join(body)
    # A failing `docker ps | head` inside `$(...)` would abort under pipefail
    # and blame the wrong step; the render's stderr is kept, not discarded.
    assert "| head" not in text
    assert '2>"$err"' in text and not re.search(r"compose config --format json 2>/dev/null", text)
    # The sibling's truth table, spelled out once and used for every decision.
    assert text.count("is_dry_run()") == 1
    assert re.search(r'case "\$value" in "" \| 0 \| false \| no \| off\) return 1', text)
    assert len(at(r"is_dry_run")) >= 3
    # No privilege escalation and no image traffic: neither is ever needed.
    assert not any(re.match(r"\s*(sudo|chown|docker\s+pull)\b", line) for line in body)
    assert not any(" down" in line and "compose" in line for line in body)


def test_docs_page_says_what_each_instance_is_for_and_how_to_bring_it_up():
    text = DOCS_PAGE.read_text(encoding="utf-8")
    for token in ("a0-darkxside", "a0-spark", "DARKXSIDE", "SPARK", "pmoves-ollama:11434",
                  "Network unreachable", "8380", "8480",
                  # finding 8: the relationship to the other DARKXSIDE A0s
                  "The DARKXSIDE Agent Zeros", "agent-zero-darkxside-inst",
                  # finding 1: the two unsafe steps are guarded, and the reason is stated
                  "docker image inspect pmoves-agent-zero:latest",
                  "com.docker.compose.service=pmoves-ollama", "Why steps 1 and 2 are skipped",
                  "a0-instances-stock-image",
                  # finding 3: acceptance is prove, not /healthz -- and `up` ends on it
                  "Acceptance: `prove`, not `/healthz`", "a0-spark-prove",
                  "`up-a0-*` runs the same proof itself", "A0_UP_ACCEPT=0",
                  # finding 6: the env claim is exact
                  "not narrowed",
                  # decisions resolved: weights, identity, latest, env, socket, inventory
                  "Decisions resolved", "qwen3-coder-next:latest", "qwen3:30b-a3b-q4_K_M",
                  "spark-a0", "SPARK-A0 (pmoves-docked-a0)", "3290759a1",
                  "agent-zero-pin-check", "AGENT_ZERO_REF", "_resolve_ssh_enabled",
                  "Every Agent Zero instance", "agent-zero-miSSinglinc-inst"):
        assert token in text, f"A0_INSTANCES.md does not mention {token}"
    # /healthz is documented as liveness only, never as the acceptance step.
    assert not re.search(r"curl -sf?S? [^\n]*:8480/healthz", text)
    assert "Liveness, not\nacceptance" in text or "liveness, not\nacceptance" in text.replace("**", "")
    targets = _all_make_targets()
    documented = set(re.findall(r"make -C pmoves ([A-Za-z0-9_-]+)", text))
    assert {"up-a0-darkxside", "up-a0-spark", "a0-instances-render", "down-a0-spark",
            "a0-spark-prove", "a0-darkxside-prove", "a0-instances-stock-image"} <= documented
    missing = sorted(documented - targets)
    assert not missing, f"A0_INSTANCES.md documents targets that do not exist: {missing}"
    # The sequence no longer tells an operator on a running node to run either.
    bring_up = text.split("## Bring-up (operator)", 1)[1].split("**Why steps 1 and 2", 1)[0]
    assert not re.search(r"^\s*make -C pmoves (up-agents|up-ollama)\s*$", bring_up, re.M), \
        "a bare `make up-agents` / `make up-ollama` line is back in the sequence"
    # ... and nothing in it pulls a model: the bound tags are already on the lane.
    assert not re.search(r"^\s*make -C pmoves model-pull\b", bring_up, re.M), \
        "bring-up pulls weights again; the binding is supposed to be pull-free"


A0_COMPOSES = (
    "docker-compose.yml", "docker-compose.agents.yml", "docker-compose.a0-elder-melchor.yml",
    "docker-compose.agent-zero-instances.yml", "docker-compose.agent-zero-darkxside-vm.yml",
    "docker-compose.darkxside-sidecar.yml", "docker-compose.spark-sidecar.yml",
    "docker-compose.a0-instances.yml",
)
INVENTORY_STATUSES = ("validated", "declared, not running", "missing")


def _declared_a0_services() -> dict[str, set[str]]:
    """A0 service -> the compose files that declare it (read as text; no env)."""
    out: dict[str, set[str]] = {}
    for name in A0_COMPOSES:
        for service in (_load(PMOVES / name) or {}).get("services") or {}:
            if service.startswith(("a0", "agent-zero", "agent_zero")):
                out.setdefault(service, set()).add(name)
    return out


def _inventory_rows() -> list[list[str]]:
    """The main inventory table as cells: header, separator, then one row per instance."""
    section = DOCS_PAGE.read_text(encoding="utf-8").split("## Every Agent Zero instance", 1)[1]
    section = section.split("\n### ", 1)[0]
    return [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in section.splitlines() if line.startswith("|")]


def test_the_inventory_covers_every_declared_a0_service():
    """The inventory table cannot rot: every A0 service any compose declares
    has a row, every row names a service a compose declares (or is the
    explicitly-marked other-node row), and every row carries one status."""
    declared = _declared_a0_services()
    assert {"agent-zero", "a0-elder-melchor", "agent-zero-miSSinglinc-inst"} <= set(declared)
    rows = _inventory_rows()
    assert len(rows) >= len(declared) + 1, "a declared service has no row"
    first_cells = [row[0] for row in rows[2:]]
    missing = sorted(s for s in declared if f"`{s}`" not in " ".join(first_cells))
    assert not missing, f"A0_INSTANCES.md inventory has no row for {missing}"
    for row in rows[2:]:
        status = row[-1]
        assert any(mark in status for mark in INVENTORY_STATUSES), f"row {row[0]!r}: no status"
        assert status.count("**") == 2, f"row {row[0]!r}: the status must be one bold mark"


def test_the_inventory_rows_state_the_seven_asked_facts():
    """How defined / what it runs / identity / lane + reachability / data root / ports / status."""
    rows = _inventory_rows()
    header = rows[0]
    for column in ("How it is defined", "What it runs", "Identity", "Model lane", "Data root", "Ports", "Status"):
        assert any(column in cell for cell in header), f"inventory lacks a {column} column"
    for row in rows[2:]:
        assert len(row) == len(header), f"row {row[0]!r} has {len(row)} cells, header {len(header)}"
        assert all(row), f"row {row[0]!r} has an empty cell"
        assert "→" in row[4], f"row {row[0]!r}: the lane cell does not state reachability"


# --- tools/a0_instances.py: fields (a rendered document in, facts out) ------

RENDER = {
    "networks": {
        "pmoves_api": {"internal": True},
        "pmoves_external": {"external": True},
        "pmoves_adopted": {"external": {"name": "x"}},
        "pmoves_bus": {"internal": True},
    },
    "services": {
        "a0-spark": {
            "container_name": "pmoves-a0-spark",
            "image": "pmoves-agent-zero:latest",
            "networks": {"pmoves_bus": None, "pmoves_api": None, "pmoves_external": None},
            "environment": {
                "A0_SET_chat_model": "http://pmoves-ollama:11434/v1/qwen3-coder-next:latest",
                "A0_SET_utility_model": "http://pmoves-ollama:11434/v1/qwen3:30b-a3b-q4_K_M",
                "A0_SET_mcp_servers": '{"cipher": {"url": "http://cipher-api:8105/mcp"}}',
                "A0_SET_chat_model_ctx_len": "32768",
            },
            "volumes": [
                {"type": "bind", "source": "/srv/spark memory/usr", "target": "/a0/usr"},
                {"type": "volume", "source": "a0-spark-playwright-tmp", "target": "/a0/tmp/playwright"},
            ],
            "ports": [
                {"mode": "host", "host_ip": "127.0.0.1", "published": "8480", "target": 8080},
                {"mode": "host", "host_ip": "127.0.0.1", "published": "8481", "target": 80},
            ],
        },
    },
}


def test_tool_extracts_the_bring_up_fields():
    tool = _load_tool("a0_instances_tool_fields")
    fields = tool.instance_fields(RENDER, "a0-spark")
    assert fields["container"] == "pmoves-a0-spark" and fields["image"] == "pmoves-agent-zero:latest"
    assert fields["networks"] == ["pmoves_api", "pmoves_bus", "pmoves_external"]
    # Only the adopted (external) networks: compose never creates those.
    assert fields["external_networks"] == ["pmoves_external"]
    assert fields["usr_dir"] == "/srv/spark memory/usr"
    # Only A0_SET_*model URLs count: the MCP endpoint is not a model lane.
    assert fields["model_hosts"] == ["pmoves-ollama"]
    assert fields["ports"] == ["8480:8080", "8481:80"]
    # Only BIND mounts under /a0 (the playwright named volume is Docker-owned),
    # and lists stay lists: a path with a space is ONE element.
    assert fields["a0_mounts"] == ["/srv/spark memory/usr"]


def test_tool_accepts_external_networks_spelled_as_a_mapping():
    tool = _load_tool("a0_instances_tool_external_mapping")
    service = dict(RENDER["services"]["a0-spark"], networks=["pmoves_adopted", "pmoves_api"])
    fields = tool.instance_fields(dict(RENDER, services={"a0-spark": service}), "a0-spark")
    assert fields["external_networks"] == ["pmoves_adopted"]


def test_tool_refuses_an_unknown_service_and_one_without_a_usr_bind():
    tool = _load_tool("a0_instances_tool_refuse")
    with pytest.raises(tool.ToolError, match="not in the rendered project"):
        tool.instance_fields(RENDER, "a0-nope")
    no_usr = dict(RENDER["services"]["a0-spark"], volumes=[])
    with pytest.raises(tool.ToolError, match="mounts nothing at /a0/usr"):
        tool.instance_fields(dict(RENDER, services={"a0-spark": no_usr}), "a0-spark")


def test_tool_main_prints_shell_evaluable_lines_and_exit_codes(capsys, monkeypatch):
    tool = _load_tool("a0_instances_tool_main")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(RENDER)))
    assert tool.main(["fields", "a0-spark"]) == 0
    lines = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert lines["usr_dir"] == "'/srv/spark memory/usr'", "a path with a space must stay one word"
    assert lines["ports"] == "(8480:8080 8481:80)"
    assert lines["networks"] == "(pmoves_api pmoves_bus pmoves_external)"
    assert lines["external_networks"] == "(pmoves_external)"
    assert lines["model_hosts"] == "(pmoves-ollama)"
    assert lines["a0_mounts"] == "('/srv/spark memory/usr')"
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(RENDER)))  # fresh stream: the last is at EOF
    assert tool.main(["fields", "a0-nope"]) == 2 and "not in the rendered project" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert tool.main(["fields", "a0-spark"]) == 2
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(RENDER)))
    with pytest.raises(SystemExit):  # a service name is not a command
        tool.main(["a0-spark"])


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")
def test_tool_output_evals_in_strict_bash_including_an_empty_list(capsys, monkeypatch):
    """What scripts/a0_instance_up.sh does with the output, under set -u."""
    tool = _load_tool("a0_instances_tool_eval")
    probe = (
        "set -euo pipefail\n__FIELDS__\n"
        "printf 'usr=%s\\n' \"$usr_dir\"\n"
        "printf 'net=%s\\n' \"${networks[@]}\"\n"
        "printf 'port=%s\\n' \"${ports[@]}\"\n"
        "printf 'ext=%s\\n' \"${external_networks[@]}\"\n"
        "for h in ${model_hosts[@]+\"${model_hosts[@]}\"}; do printf 'host=%s\\n' \"$h\"; done\n"
        "for d in \"${a0_mounts[@]}\"; do printf 'mnt=%s\\n' \"$d\"; done\n"
        "printf 'done\\n'\n"
    )

    def run(doc: dict[str, Any]) -> subprocess.CompletedProcess:
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(doc)))
        assert tool.main(["fields", "a0-spark"]) == 0
        script = probe.replace("__FIELDS__", capsys.readouterr().out)
        return subprocess.run([_resolve_bash(), "-c", script], capture_output=True, text=True, timeout=60)

    ok = run(RENDER)
    assert ok.returncode == 0, ok.stderr
    assert ok.stdout.splitlines() == [
        "usr=/srv/spark memory/usr", "net=pmoves_api", "net=pmoves_bus", "net=pmoves_external",
        "port=8480:8080", "port=8481:80", "ext=pmoves_external", "host=pmoves-ollama",
        "mnt=/srv/spark memory/usr", "done",
    ]
    # No model URL at all (the a0-darkxside shape): the loop runs zero times.
    service = dict(RENDER["services"]["a0-spark"], networks=["pmoves_bus"],
                   environment={"A0_SET_mcp_servers": '{"cipher": {"url": "http://cipher-api:8105/mcp"}}'})
    bare = run(dict(RENDER, services={"a0-spark": service}))
    assert bare.returncode == 0, bare.stderr
    assert "host=" not in bare.stdout and bare.stdout.splitlines()[-1] == "done"


# --- tools/a0_instances.py: which lane will be used (finding 5) --------------

OPERATOR_UID, RUNTIME_UID = 1000, 65532
# A test that creates a REAL tree must pass os.geteuid() as the operator, not
# OPERATOR_UID: tmp_path is owned by whoever runs pytest (uid 1000 on SPARK,
# 1001 on the GitHub runner) and grant_plan() goes FATAL when the top bind
# dir's owner is neither the operator nor the runtime user.
DEFAULT_CHAT_URL = "http://pmoves-ollama:11434/v1/qwen3-coder-next:latest"
DEFAULT_UTILITY_URL = "http://pmoves-ollama:11434/v1/qwen3:30b-a3b-q4_K_M"
STACK_COMPOSE = (
    "services:\n  pmoves-ollama:\n    image: x\n  tensorzero-gateway:\n    image: y\n"
    "networks:\n  pmoves_ollama:\n  nats:\nvolumes:\n  pmoves-ollama-models: {}\n  nats: {}\n"
)


@pytest.fixture
def tree(tmp_path):
    """A pmoves/ tree holding exactly what the lane check reads."""
    (tmp_path / "config" / "agent-zero").mkdir(parents=True)
    shutil.copy(PRESETS_DIR / "model-presets-a0-spark.yaml",
                tmp_path / "config" / "agent-zero" / "model-presets-a0-spark.yaml")
    shutil.copy(OVERLAY, tmp_path / OVERLAY.name)
    (tmp_path / "docker-compose.stack.yml").write_text(STACK_COMPOSE, encoding="utf-8")
    return tmp_path


def _render(usr_dir: Path, *, chat_url: str | None = DEFAULT_CHAT_URL,
            utility_url: str | None = DEFAULT_UTILITY_URL) -> dict[str, Any]:
    env: dict[str, str] = {"A0_SET_mcp_servers": '{"cipher": {"url": "http://cipher-api:8105/mcp"}}'}
    if chat_url:
        env["A0_SET_chat_model"] = chat_url
    if utility_url:
        env["A0_SET_utility_model"] = utility_url
    return {"networks": {"pmoves_api": {"internal": True}, "pmoves_external": {"external": True}},
            "services": {"a0-spark": {
                "container_name": "pmoves-a0-spark", "image": "pmoves-agent-zero:latest",
                "networks": ["pmoves_api", "pmoves_external"], "environment": env,
                "volumes": [{"type": "bind", "source": str(usr_dir), "target": "/a0/usr"}],
                "ports": [{"host_ip": "127.0.0.1", "published": "8480", "target": 8080},
                          {"host_ip": "127.0.0.1", "published": "8481", "target": 80}],
            }}}


def _live(usr_dir: Path, text: str | None = None, selection: str | None = None) -> Path:
    """Write a live presets file (the checked-in spark variant by default)."""
    model_dir = usr_dir / "plugins" / "_model_config"
    model_dir.mkdir(parents=True, exist_ok=True)
    path = model_dir / "presets.yaml"
    path.write_text(text if text is not None else
                    (PRESETS_DIR / "model-presets-a0-spark.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    if selection is not None:
        (model_dir / "config.yaml").write_text(f'model_preset: "{selection}"\n', encoding="utf-8")
    return path


def _lane(tree_path: Path, render: dict[str, Any], capsys) -> tuple[int, dict[str, Any], str]:
    """``(exit, values, stderr)`` of one ``lane`` run. It reads the capture, so
    a caller that wants the stderr takes it from here."""
    tool = _load_tool("a0_instances_lane")
    code = tool.cmd_lane(render, "a0-spark", tree_path)
    captured = capsys.readouterr()
    out, err = captured.out, captured.err
    values: dict[str, Any] = {}
    for line in out.splitlines():
        key, _, value = line.partition("=")
        if value.startswith("("):
            values[key] = shlex.split(value[1:-1])
        else:
            values[key] = " ".join(shlex.split(value))
    return code, values, err


def test_lane_is_the_live_presets_when_one_exists_else_the_variant(tree, tmp_path, capsys):
    """Bring-up never overwrites a live file, so that is the lane that will be used."""
    usr = tmp_path / "data" / "a0-instances" / "spark" / "usr"
    code, values, _err = _lane(tree, _render(usr), capsys)
    assert code == 0
    assert values["lane_source"] == "variant" and "presets-a0-spark.yaml" in values["lane_presets"]
    assert values["lane_chat"] == "ollama qwen3-coder-next:latest @ http://pmoves-ollama:11434"
    assert values["lane_compose_hosts"] == ["pmoves-ollama"] and values["lane_external_hosts"] == []

    switched = (PRESETS_DIR / "model-presets-a0-spark.yaml").read_text(encoding="utf-8").replace(
        "name: qwen3-coder-next:latest", "name: qwen3:8b")
    _live(usr, switched)
    code, values, _err = _lane(tree, _render(usr), capsys)
    assert code == 0
    assert values["lane_source"] == "live" and str(usr) in values["lane_presets"]
    assert values["lane_chat"] == "ollama qwen3:8b @ http://pmoves-ollama:11434"


def test_lane_follows_the_selection_the_instance_persisted(tree, tmp_path, capsys):
    usr = tmp_path / "usr"
    _live(usr, selection="Cloud: GLM-5.3 (TensorZero)")
    code, values, _err = _lane(tree, _render(usr), capsys)
    assert code == 0 and values["lane_selection"] == "Cloud: GLM-5.3 (TensorZero)"
    assert values["lane_chat"] == ("tensorzero tensorzero::model_name::chat_zai_glm53 "
                                   "@ http://tensorzero-gateway:3000/openai/v1")
    assert values["lane_compose_hosts"] == ["tensorzero-gateway"]


def test_lane_refuses_when_there_is_no_lane_file_or_the_selection_is_bogus(tree, tmp_path):
    tool = _load_tool("a0_instances_lane_refuse")
    usr = tmp_path / "usr"
    (tree / "config" / "agent-zero" / "model-presets-a0-spark.yaml").unlink()
    with pytest.raises(tool.ToolError, match="no model lane to check"):
        tool.effective_lane(usr, "a0-spark", tree / "config" / "agent-zero")
    shutil.copy(PRESETS_DIR / "model-presets-a0-spark.yaml", tree / "config" / "agent-zero")
    _live(usr, selection="Nope")
    with pytest.raises(tool.ToolError, match="names no preset"):
        tool.effective_lane(usr, "a0-spark", tree / "config" / "agent-zero")


def test_only_service_keys_count_as_compose_services(tree):
    """A host named like a network or a volume is not a service to reach-check."""
    tool = _load_tool("a0_instances_lane_services")
    # (the tree also holds the real instances overlay, hence the two a0-* names)
    assert tool.declared_compose_services(tree) == {"pmoves-ollama", "tensorzero-gateway",
                                                    "a0-darkxside", "a0-spark"}


def test_lane_separates_compose_services_from_external_and_host_only_hosts(tree, tmp_path, capsys):
    usr = tmp_path / "usr"
    tool = _load_tool("a0_instances_lane_hosts")
    lane = tool.effective_lane(usr, "a0-spark", tree / "config" / "agent-zero")
    lane["slots"]["chat"]["api_base"] = "http://host.docker.internal:11434"
    lane["slots"]["utility"]["api_base"] = "http://jetson-ollama:11434/v1"
    hosts = {h["host"]: h for h in tool.lane_hosts(lane, tree)}
    # The docker host alias has no route from an internal-only container.
    assert hosts["host.docker.internal"]["kind"] == "external"
    assert hosts["host.docker.internal"]["warning"]
    assert hosts["jetson-ollama"] == {"host": "jetson-ollama", "kind": "external", "slots": ["utility"],
                                      "warning": ""}
    assert "pmoves-ollama" not in hosts


def test_lane_conflicts_only_on_a_real_override(tree, tmp_path, capsys):
    """Finding 5 + the Codex P2: an A0_SET_ override A0 would ignore is refused, a
    default or an operator's own lane switch is not."""
    usr = tmp_path / "usr"
    # 1. The checked-in defaults: nothing overridden, nothing to say.
    assert _lane(tree, _render(usr), capsys)[0] == 0
    # 2. An env.shared that repeats the documented default is still the default.
    assert _lane(tree, _render(usr), capsys)[0] == 0

    # 3. A0_SPARK_CHAT_MODEL=qwen3:8b: the env says one model, the lane another.
    code, _values, err = _lane(tree, _render(usr, chat_url="http://pmoves-ollama:11434/v1/qwen3:8b"), capsys)
    assert code == 3
    assert "A0 2.5 ignores it" in err and "qwen3-coder-next:latest" in err and "qwen3:8b" in err

    # 4. PMOVES_OLLAMA_BASE_URL=http://elsewhere:11434: another host entirely.
    elsewhere = "http://elsewhere:11434/v1/qwen3-coder-next:latest"
    assert _lane(tree, _render(usr, chat_url=elsewhere, utility_url="http://elsewhere:11434/v1/qwen3:30b-a3b-q4_K_M"),
                 capsys)[0] == 3

    # 5. The override is also what the LIVE lane says: consistent, allowed.
    _live(usr, (PRESETS_DIR / "model-presets-a0-spark.yaml").read_text(encoding="utf-8").replace(
        "name: qwen3-coder-next:latest", "name: qwen3:8b"))
    code, values, _err = _lane(tree, _render(usr, chat_url="http://pmoves-ollama:11434/v1/qwen3:8b"), capsys)
    assert code == 0 and values["lane_chat"] == "ollama qwen3:8b @ http://pmoves-ollama:11434"

    # 6. The operator switched lanes in the UI and env is still at its default:
    #    not an override -- a re-run after `down` must not be refused for it.
    assert _lane(tree, _render(usr), capsys)[0] == 0


def test_lane_conflict_is_a_distinct_exit_status_through_main(tree, tmp_path, monkeypatch, capsys):
    tool = _load_tool("a0_instances_lane_main")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(_render(tmp_path / "usr", chat_url=None))))
    capsys.readouterr()
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(
        _render(tmp_path / "usr", chat_url="http://elsewhere:11434/v1/qwen3-coder-next:latest",
                utility_url="http://elsewhere:11434/v1/qwen3:30b-a3b-q4_K_M"))))
    monkeypatch.setenv("PMOVES_DIR", str(tree))
    assert tool.main(["lane", "a0-spark"]) == 3
    assert "ignores it" in capsys.readouterr().err


# --- tools/a0_instances.py: the runtime user's write access (finding 4) ------


class _St(NamedTuple):
    st_uid: int
    st_mode: int


def _lstat_with_owners(owners: dict[str, int], missing: set[str] | None = None):
    """An lstat whose ownership comes from a table, so no root is needed to
    present a tree the container has written into."""
    def lstat(path: str):
        if missing and path in missing:
            raise FileNotFoundError(path)
        return _St(owners.get(path, OPERATOR_UID), 0o40755)
    return lstat


def _fake_setfacl(calls: list[tuple[list[str], list[str]]], fail: str = ""):
    def setfacl(paths: list[str], specs: list[str]) -> subprocess.CompletedProcess:
        calls.append((list(paths), list(specs)))
        return subprocess.CompletedProcess(["setfacl"], 1 if fail else 0, "", fail)
    return setfacl


def _populated(tmp_path: Path) -> tuple[Path, dict[str, int]]:
    """usr/ with operator-owned entries and entries the container wrote as 65532."""
    usr = tmp_path / "data" / "a0-instances" / "spark" / "usr"
    model_dir = usr / "plugins" / "_model_config"
    model_dir.mkdir(parents=True)
    (model_dir / "presets.yaml").write_text("- name: Default\n", encoding="utf-8")
    (usr / ".env").write_text("", encoding="utf-8")            # written by the container
    (usr / "runtime-made").mkdir()                             # written by the container
    (usr / "runtime-made" / "state.json").write_text("{}", encoding="utf-8")
    owners = {str(usr / ".env"): RUNTIME_UID, str(usr / "runtime-made"): RUNTIME_UID,
              str(usr / "runtime-made" / "state.json"): RUNTIME_UID}
    return usr, owners


def test_grant_touches_only_operator_owned_entries_so_a_rerun_never_hits_eperm(tmp_path):
    """Finding 4: a plain `setfacl -R` hits what the container wrote as uid 65532
    and aborts with EPERM for the operator; the grant must skip those."""
    tool = _load_tool("a0_instances_grant_plan")
    usr, owners = _populated(tmp_path)
    memory = tmp_path / "data" / "a0-instances" / "spark" / "memory"   # not created yet
    plan = tool.grant_plan([str(usr), str(memory)], OPERATOR_UID, RUNTIME_UID,
                           lstat=_lstat_with_owners(owners, missing={str(memory)}))
    granted = {path for path, _is_dir in plan["grant"]}
    assert granted == {str(usr), str(usr / "plugins"), str(usr / "plugins" / "_model_config"),
                       str(usr / "plugins" / "_model_config" / "presets.yaml")}
    assert not granted & set(owners), "an entry the runtime user wrote must not be touched"
    assert [path for path, is_dir in plan["grant"] if not is_dir] == [
        str(usr / "plugins" / "_model_config" / "presets.yaml")]
    assert plan["create"] == [str(memory)] and not plan["fatal"] and not plan["foreign"]
    assert next(d for d in plan["dirs"] if d["path"] == str(usr))["skipped"] == 3


def test_apply_grant_is_idempotent_on_a_populated_tree(tmp_path):
    tool = _load_tool("a0_instances_grant_apply")
    usr, owners = _populated(tmp_path)
    calls: list[tuple[list[str], list[str]]] = []
    fake = _fake_setfacl(calls)
    for _round in range(2):  # `down` then `up`: the second pass sees the same tree
        plan = tool.grant_plan([str(usr)], OPERATOR_UID, RUNTIME_UID, lstat=_lstat_with_owners(owners))
        granted = tool.apply_grant(plan, RUNTIME_UID, setfacl=fake)
        assert str(usr) in granted and not set(granted) & set(owners)
    first, second = calls[:2], calls[2:]
    assert first == second, "a second grant must be the same no-op-shaped work"
    dirs, files = first
    assert dirs[1] == [f"u:{RUNTIME_UID}:rwX", f"d:u:{RUNTIME_UID}:rwX"]
    assert files[1] == [f"u:{RUNTIME_UID}:rwX"], "a file cannot carry a default ACL"


def test_grant_refuses_a_bind_dir_owned_by_a_third_user_before_changing_anything(tmp_path):
    tool = _load_tool("a0_instances_grant_foreign_mount")
    usr, owners = _populated(tmp_path)
    owners[str(usr)] = 0  # root created it (Docker does, for a missing bind source)
    calls: list[tuple[list[str], list[str]]] = []
    made: list[str] = []
    plan = tool.grant_plan([str(usr)], OPERATOR_UID, RUNTIME_UID, lstat=_lstat_with_owners(owners))
    assert len(plan["fatal"]) == 1 and "owned by uid 0" in plan["fatal"][0] and not plan["grant"]
    with pytest.raises(tool.ToolError, match="owned by uid 0"):
        tool.apply_grant(plan, RUNTIME_UID, makedirs=lambda p: made.append(p), setfacl=_fake_setfacl(calls))
    assert calls == [] and made == [], "nothing may change once the plan is fatal"
    # The same through the command, in both modes.
    render = _render(usr)
    for apply in (False, True):
        code = tool.cmd_grant(render, "a0-spark", apply, RUNTIME_UID, geteuid=lambda: OPERATOR_UID,
                              lstat=_lstat_with_owners(owners), makedirs=lambda p: made.append(p),
                              setfacl=_fake_setfacl(calls))
        assert code == 1
    assert calls == [] and made == []


def test_grant_skips_a_bind_dir_that_is_already_the_runtime_users(tmp_path):
    tool = _load_tool("a0_instances_grant_theirs")
    usr = tmp_path / "usr"
    usr.mkdir()
    plan = tool.grant_plan([str(usr)], OPERATOR_UID, RUNTIME_UID,
                           lstat=_lstat_with_owners({str(usr): RUNTIME_UID}))
    assert plan["dirs"] == [{"path": str(usr), "action": "skip", "owner": RUNTIME_UID}]
    assert not plan["grant"] and not plan["fatal"]
    calls: list[tuple[list[str], list[str]]] = []
    assert tool.apply_grant(plan, RUNTIME_UID, setfacl=_fake_setfacl(calls)) == [] and calls == []


def test_grant_reports_a_root_owned_entry_inside_an_operator_dir_without_failing(tmp_path):
    tool = _load_tool("a0_instances_grant_foreign_entry")
    usr, owners = _populated(tmp_path)
    stray = usr / "plugins" / "_model_config" / "config.yaml"
    stray.write_text("", encoding="utf-8")
    owners[str(stray)] = 0  # Docker pre-created it as root before the tree was seeded
    plan = tool.grant_plan([str(usr)], OPERATOR_UID, RUNTIME_UID, lstat=_lstat_with_owners(owners))
    assert str(stray) not in {path for path, _dir in plan["grant"]}
    assert len(plan["foreign"]) == 1 and "(uid 0)" in plan["foreign"][0] and not plan["fatal"]


def test_grant_failure_shows_setfacls_own_stderr(tmp_path):
    """The informational finding: `2>/dev/null` on setfacl hid the real reason."""
    tool = _load_tool("a0_instances_grant_stderr")
    usr, _owners = _populated(tmp_path)
    plan = tool.grant_plan([str(usr)], os.geteuid(), RUNTIME_UID)
    with pytest.raises(tool.ToolError, match="Operation not permitted") as caught:
        tool.apply_grant(plan, RUNTIME_UID, setfacl=_fake_setfacl([], fail="setfacl: x: Operation not permitted"))
    assert caught.value.code == 1


def test_cmd_grant_applies_only_with_the_flag_and_needs_setfacl(tmp_path, monkeypatch, capsys):
    tool = _load_tool("a0_instances_grant_cmd")
    usr, _owners = _populated(tmp_path)
    render = _render(usr)
    calls: list[tuple[list[str], list[str]]] = []
    common = dict(geteuid=os.geteuid, setfacl=_fake_setfacl(calls))

    assert tool.cmd_grant(render, "a0-spark", False, RUNTIME_UID, **common) == 0
    assert calls == [] and "plan only: nothing changed" in capsys.readouterr().out
    assert tool.cmd_grant(render, "a0-spark", True, RUNTIME_UID, **common) == 0
    assert calls and "rwX granted" in capsys.readouterr().out

    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert tool.cmd_grant(render, "a0-spark", True, RUNTIME_UID, **common) == 1
    assert "setfacl is required" in capsys.readouterr().err


# --- tools/a0_instances.py: acceptance (finding 3) ---------------------------


class _Response:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status, self._body = status, json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False


def _urlopen(answer: int | Exception, body: dict[str, Any] | None = None):
    """A urlopen double: an int is the HTTP status, an exception is raised."""
    def urlopen(request: Any, timeout: float | None = None) -> _Response:
        if isinstance(answer, Exception):
            raise answer
        if answer >= 400:
            raise urllib.error.HTTPError(request.full_url, answer, "err", {}, io.BytesIO(json.dumps(body or {}).
                                                                                          encode("utf-8")))
        return _Response(answer, body or {})
    return urlopen


CAPABILITIES = {"protocol": "a0-connector.v1", "version": "0.1.0",
                "features": ["message_send", "model_presets", "model_switcher"]}


def _row(name: str) -> str:
    """The fixed-width row label the prove output uses."""
    return f"{name:<9} : "


def _fake_exec(codes: list[str], seen: list[list[str]]):
    """A docker-exec double: answers the next canned HTTP status, records argv."""
    def run(argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess:
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout=(codes.pop(0) if codes else "200"), stderr="")
    return run


def test_lane_request_shapes_are_one_token_and_provider_aware():
    tool = _load_tool("a0_instances_request")
    ollama = tool.lane_request({"provider": "ollama", "name": "qwen3-coder-next:latest", "api_base": "http://pmoves-ollama:11434/"})
    assert ollama["url"] == "http://pmoves-ollama:11434/api/chat" and ollama["key_var"] is None
    assert json.loads(ollama["body"]) == {"model": "qwen3-coder-next:latest", "messages": [{"role": "user", "content": "ping"}],
                                          "stream": False, "options": {"num_predict": 1}}
    tz = tool.lane_request({"provider": "tensorzero", "name": "tensorzero::model_name::chat_zai_glm53",
                            "api_base": "http://tensorzero-gateway:3000/openai/v1"})
    assert tz["url"] == "http://tensorzero-gateway:3000/openai/v1/chat/completions"
    assert tz["key_var"] == "TENSORZERO_API_KEY" and json.loads(tz["body"])["max_tokens"] == 1
    # An empty api_base means the provider's built-in endpoint (the fork's conf/model_providers.yaml).
    zai = tool.lane_request({"provider": "zai_coding", "name": "glm-5.3", "api_base": ""})
    assert zai["url"] == "https://api.z.ai/api/coding/paas/v4/chat/completions" and zai["key_var"] == "ZAI_CODING_API_KEY"
    assert tool.lane_request({"provider": "x", "name": "m", "api_base": "https://h/v1/chat/completions"})["url"] == \
        "https://h/v1/chat/completions"
    # Not knowable from here is UNDECIDED, never a silent pass.
    assert tool.lane_request({"provider": "someprovider", "name": "m", "api_base": ""}) == {}
    assert tool.lane_request({"provider": "ollama", "name": "", "api_base": "http://pmoves-ollama:11434"}) == {}


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")
def test_the_probe_discards_the_completion_and_reads_the_key_inside_the_container():
    tool = _load_tool("a0_instances_probe_script")
    script = tool.LANE_PROBE_SCRIPT
    assert subprocess.run([_resolve_bash(), "-n"], input=script, capture_output=True, text=True).returncode == 0
    assert '-o /dev/null -w "%{http_code}"' in script
    assert "${!keyvar" in script, "the provider key is expanded in the container, never passed in"


@pytest.mark.parametrize("answer, body, failed, marker", [
    (200, CAPABILITIES, False, "connector : OK"),
    (404, {}, True, "masks as ok"),
    (200, {**CAPABILITIES, "features": ["message_send"]}, True, "lack model_presets"),
    (200, {"protocol": "something-else"}, True, "not the a0-connector.v1 contract"),
    (urllib.error.URLError("no route"), None, True, "unreachable"),
])
def test_check_connector_fails_on_every_way_the_connector_can_be_absent(answer, body, failed, marker):
    tool = _load_tool("a0_instances_connector")
    lines, got_failed = tool.check_connector("http://127.0.0.1:8481" + tool.CONNECTOR_PATH,
                                             urlopen=_urlopen(answer, body))
    assert got_failed is failed and marker in lines[0]


@pytest.mark.parametrize("status, provider, failed, undecided, marker", [
    ("200", "ollama", False, False, "-> 200"),
    ("404", "ollama", True, False, "model-pull MODEL=qwen3-coder-next:latest"),
    ("000", "ollama", True, False, "network position of the instance"),
    ("401", "zai_coding", True, False, "provider key rejected"),
])
def test_check_lane_reports_status_only_and_fails_when_dead(status, provider, failed, undecided, marker):
    tool = _load_tool("a0_instances_check_lane")
    slot = {"provider": provider, "name": "qwen3-coder-next:latest", "api_base": "" if provider != "ollama"
            else "http://pmoves-ollama:11434"}
    lines, got_failed, got_undecided = tool.check_lane(
        "chat", slot, "docker", "pmoves-a0-spark", run=_fake_exec([status], []))
    assert (got_failed, got_undecided) == (failed, undecided)
    assert marker in lines[0] and "ping" not in lines[0]
    unknown, _f, got_undecided = tool.check_lane(
        "chat", {"provider": "someprovider", "name": "m", "api_base": ""}, "docker", "pmoves-a0-spark")
    assert got_undecided and "UNDECIDED" in unknown[0]


def test_a_dead_exec_never_echoes_the_request_into_the_report():
    """Whatever the failing wrapper prints, the report carries status -- not argv.

    Measured in rehearsal: a refusing shim echoed the whole `docker exec` argv,
    request body included, into the reason field.
    """
    tool = _load_tool("a0_instances_reason")
    body = json.loads(tool.lane_request({"provider": "ollama", "name": "m", "api_base": "http://h:1"})["body"])
    loud = subprocess.CompletedProcess(
        [], 126, stdout="",
        stderr=f'SHIM REFUSED: docker exec c bash -c <script> a0-probe 180 http://h:1/api/chat - {json.dumps(body)}',
    )
    lines, failed, undecided = tool.check_lane(
        "chat", {"provider": "ollama", "name": "m", "api_base": "http://h:1"}, "docker", "c",
        run=lambda argv, **_kw: loud,
    )
    assert failed and not undecided and "-> 000" in lines[0]
    assert "ping" not in lines[0] and "{" not in lines[0] and "exit 126" in lines[0]
    # A real docker/curl error is kept, capped, so the operator sees the cause.
    terse = subprocess.CompletedProcess([], 1, stdout="", stderr="curl: (6) Could not resolve host: pmoves-ollama")
    lines, *_ = tool.check_lane("chat", {"provider": "ollama", "name": "m", "api_base": "http://h:1"},
                                "docker", "c", run=lambda argv, **_kw: terse)
    assert "[curl: (6) Could not resolve host: pmoves-ollama]" in lines[0]
    long = subprocess.CompletedProcess([], 1, stdout="", stderr="x" * 600)
    lines, *_ = tool.check_lane("chat", {"provider": "ollama", "name": "m", "api_base": "http://h:1"},
                                "docker", "c", run=lambda argv, **_kw: long)
    assert lines[0].count("x") == 140


def _prove(tree: Path, tmp_path: Path, codes: list[str], connector: int | Exception = 200,
           live: str | None = "") -> tuple[int, str, list[list[str]]]:
    tool = _load_tool("a0_instances_prove")
    usr = tmp_path / "usr"
    _live(usr, live or None)
    seen: list[list[str]] = []
    buffer = io.StringIO()
    stdout, sys.stdout = sys.stdout, buffer
    try:
        code = tool.cmd_prove(_render(usr), "a0-spark", tree, docker="fake-docker",
                              urlopen=_urlopen(connector, CAPABILITIES), run=_fake_exec(codes, seen))
    finally:
        sys.stdout = stdout
    return code, buffer.getvalue(), seen


def test_prove_passes_only_when_the_connector_and_every_lane_answer(tree, tmp_path):
    code, out, seen = _prove(tree, tmp_path, ["200", "200"])
    assert code == 0 and "verdict   : PASS" in out
    assert "connector : OK" in out and _row("chat") + "ollama qwen3-coder-next:latest" in out
    assert _row("utility") + "ollama qwen3:30b-a3b-q4_K_M" in out
    assert _row("lane") + "live presets" in out and _row("embedding") in out
    assert len(seen) == 2, "one completion per model lane (chat, utility)"
    # ... and it is the lane's own endpoint, hit from inside the instance.
    for argv in seen:
        assert argv[:5] == ["fake-docker", "exec", "pmoves-a0-spark", "bash", "-c"]
        assert argv[6] == "a0-probe" and "pmoves-ollama:11434/api/chat" in argv[8]


def test_prove_fails_when_a_lane_is_dead_even_though_healthz_would_be_200(tree, tmp_path):
    """Finding 3: an unpulled model answers 404 at Ollama and nothing else notices."""
    code, out, _seen = _prove(tree, tmp_path, ["200", "404"])
    assert code == 1 and "verdict   : FAIL" in out
    assert "connector : OK" in out
    assert _row("utility") + "ollama qwen3:30b-a3b-q4_K_M @ http://pmoves-ollama:11434 -> 404" in out
    assert "model-pull MODEL=qwen3:30b-a3b-q4_K_M" in out


def test_prove_fails_when_the_connector_path_404s(tree, tmp_path):
    code, out, _seen = _prove(tree, tmp_path, ["200", "200"], connector=404)
    assert code == 1 and "masks as ok" in out and "verdict   : FAIL" in out


def test_prove_follows_the_lane_the_instance_persisted_not_the_default(tree, tmp_path):
    switched = (PRESETS_DIR / "model-presets-a0-spark.yaml").read_text(encoding="utf-8").replace(
        "name: qwen3-coder-next:latest", "name: qwen3:8b")
    _code, out, seen = _prove(tree, tmp_path, ["200", "200"], live=switched)
    assert _row("chat") + "ollama qwen3:8b" in out and json.loads(seen[0][-1])["model"] == "qwen3:8b"


def test_prove_prints_status_only_and_hands_the_key_to_the_container_by_name(tree, tmp_path):
    tool = _load_tool("a0_instances_prove_key")
    usr = tmp_path / "usr"
    cloud = (PRESETS_DIR / "model-presets-a0-darkxside.yaml").read_text(encoding="utf-8")
    _live(usr, cloud)
    seen: list[list[str]] = []
    buffer = io.StringIO()
    stdout, sys.stdout = sys.stdout, buffer
    try:
        code = tool.cmd_prove(_render(usr), "a0-spark", tree, docker="fake-docker",
                              urlopen=_urlopen(200, CAPABILITIES), run=_fake_exec(["200", "200"], seen))
    finally:
        sys.stdout = stdout
    out = buffer.getvalue()
    assert code == 0
    for argv in seen:
        # The exec carries the NAME of the key variable; its value is read from
        # the container's own environment inside the exec -- the only "Bearer"
        # is the template's indirect expansion, never a value.
        script = argv[5]
        assert argv[6:7] == ["a0-probe"] and argv[9] == "ZAI_CODING_API_KEY"
        assert 'Authorization: Bearer ${!keyvar}' in script
        assert not any("Bearer" in part for part in argv if part is not script)
    assert "ping" not in out and "Bearer" not in out and "api_key" not in out


def test_prove_is_undecided_rather_than_passing_when_it_cannot_probe(tree, tmp_path):
    tool = _load_tool("a0_instances_prove_undecided")
    usr = tmp_path / "usr"

    def prove(render: dict[str, Any], live: str) -> tuple[int, str, int]:
        _live(usr, live)
        seen: list[list[str]] = []
        buffer = io.StringIO()
        stdout, sys.stdout = sys.stdout, buffer
        try:
            code = tool.cmd_prove(render, "a0-spark", tree, docker="fake-docker",
                                  urlopen=_urlopen(200, CAPABILITIES), run=_fake_exec([], seen))
        finally:
            sys.stdout = stdout
        return code, buffer.getvalue(), len(seen)

    # No supervisor/API port published: nothing can be called.
    no_ports = _render(usr)
    no_ports["services"]["a0-spark"]["ports"] = []
    code, out, calls = prove(no_ports, "")
    assert code == 2 and "UNDECIDED" in out and calls == 0
    # A provider whose built-in endpoint is not knowable from here: say so,
    # run nothing, and do NOT call it a pass.
    unknown = (PRESETS_DIR / "model-presets-a0-darkxside.yaml").read_text(encoding="utf-8").replace(
        "provider: zai_coding", "provider: someprovider")
    code, out, calls = prove(_render(usr), unknown)
    assert code == 2 and "UNDECIDED" in out and "PASS" not in out and calls == 0


class _FakeClock:
    """A clock that advances by ``step`` on every sleep: no real waiting."""

    def __init__(self, step: float) -> None:
        self.now, self.step, self.count = 0.0, step, 0

    def sleep(self, seconds: float) -> None:
        self.now += self.step
        self.count += 1

    def clock(self) -> float:
        return self.now

    def sleeps(self) -> int:
        return self.count


def test_prove_waits_for_a_cold_boot_but_not_forever(tree, tmp_path):
    """Bring-up calls prove right after `compose up`: poll the connector for a
    bounded time, then judge. A connector that never answers is still a FAIL."""
    tool = _load_tool("a0_instances_prove_wait")
    usr = tmp_path / "usr"
    _live(usr)
    answers = {"left": 3}

    def flaky(request: Any, timeout: float | None = None) -> _Response:
        if answers["left"] > 0:
            answers["left"] -= 1
            raise urllib.error.URLError("Connection refused")
        return _Response(200, CAPABILITIES)

    def prove(wait: float, urlopen: Any) -> tuple[int, str, int]:
        seen: list[list[str]] = []
        time_keeper = _FakeClock(step=5.0)
        buffer = io.StringIO()
        stdout, sys.stdout = sys.stdout, buffer
        try:
            code = tool.cmd_prove(_render(usr), "a0-spark", tree, docker="fake-docker", wait=wait,
                                  urlopen=urlopen, run=_fake_exec(["200", "200"], seen),
                                  sleep=time_keeper.sleep, clock=time_keeper.clock)
        finally:
            sys.stdout = stdout
        return code, buffer.getvalue(), time_keeper.sleeps()

    code, out, sleeps = prove(600.0, flaky)  # the connector comes up on the 4th poll
    assert code == 0 and "verdict   : PASS" in out and sleeps == 3
    code, out, sleeps = prove(60.0, _urlopen(urllib.error.URLError("Connection refused")))
    assert code == 1 and "connector : FAIL" in out and "unreachable" in out
    assert sleeps == 12, "60s of waiting at a 5s poll: bounded, then judged"
    assert "verdict   : FAIL" in out


def test_prove_without_a_live_presets_file_fails_instead_of_guessing(tree, tmp_path):
    """A running instance with no live presets is on the plugin's own download,
    not on the checked-in variant -- so the variant is not what gets probed."""
    tool = _load_tool("a0_instances_prove_nolane")
    seen: list[list[str]] = []
    buffer = io.StringIO()
    stdout, sys.stdout = sys.stdout, buffer
    try:
        code = tool.cmd_prove(_render(tmp_path / "nowhere"), "a0-spark", tree, docker="fake-docker",
                              urlopen=_urlopen(200, CAPABILITIES), run=_fake_exec(["200"], seen))
    finally:
        sys.stdout = stdout
    out = buffer.getvalue()
    assert code == 1 and _row("lane") + "FAIL" in out and "no live presets file" in out
    assert "connector : OK" in out and seen == []


# --- scripts/a0_instance_up.sh, end to end against doubles -------------------

# A docker double: a FIXED allowlist of read-only calls answered from canned
# data, every invocation logged, everything else refused. It never reaches docker.
DOCKER_DOUBLE = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$A0_TEST_LOG"
case " $* " in
  *" compose "*" config --format json ")
    if [ "${A0_TEST_RENDER_FAIL:-0}" = "1" ]; then echo "simulated: env file env.tier-agent not found" >&2; exit 1; fi
    cat "$A0_TEST_RENDER"; exit 0 ;;
  " network inspect "*) exit 0 ;;
  " image inspect "*) exit "${A0_TEST_IMAGE_INSPECT:-0}" ;;
  " ps -q --filter label=com.docker.compose.project=pmoves --filter label=com.docker.compose.service=pmoves-ollama ")
    printf '%s' "${A0_TEST_OLLAMA_CID:-}"; exit 0 ;;
  " inspect deadbeef0000 --format "*) printf 'pmoves_api\npmoves_external\n'; exit 0 ;;
  *" compose "*" up -d a0-spark ")
    # ONLY when a test says so does the one mutating call "succeed"; anything
    # else here is still a refusal. (An `if` with no taken branch returns 0, so
    # the refusal must be explicit -- a bare test once let a run poll for 600s.)
    if [ "${A0_TEST_ALLOW_UP:-0}" = "1" ]; then exit 0; fi
    echo "REFUSED (not read-only): docker $*" >&2; exit 97 ;;
  *) echo "REFUSED (not read-only): docker $*" >&2; exit 97 ;;
esac
"""
SETFACL_DOUBLE = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$A0_TEST_LOG_SETFACL"
exit 0
"""
DRY_SPELLINGS = ["1", "true", "TRUE", "yes", "on", "y", " true "]
REAL_SPELLINGS = ["", "0", "false", "no", "off"]


@pytest.fixture
def stage(tmp_path):
    """A pmoves/ tree, the doubles on PATH, and a runner for the real script."""
    if shutil.which("bash") is None:
        pytest.skip("bash not available")
    for name in ("tools", "config/agent-zero", "bin"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "tools" / "a0_instances.py").symlink_to(PMOVES / "tools" / "a0_instances.py")
    shutil.copy(PRESETS_DIR / "model-presets-a0-spark.yaml", tmp_path / "config" / "agent-zero")
    shutil.copy(OVERLAY, tmp_path / OVERLAY.name)
    (tmp_path / "docker-compose.stack.yml").write_text(STACK_COMPOSE, encoding="utf-8")
    for name, body in (("docker", DOCKER_DOUBLE), ("setfacl", SETFACL_DOUBLE)):
        path = tmp_path / "bin" / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)

    class Runner:
        log = tmp_path / "docker.log"
        acl_log = tmp_path / "setfacl.log"
        render = tmp_path / "render.json"
        usr = tmp_path / "data" / "a0-instances" / "spark" / "usr"
        presets = usr / "plugins" / "_model_config" / "presets.yaml"

        def stage_render(self, **env_url: str) -> None:
            self.render.write_text(json.dumps(_render(self.usr, chat_url=env_url.get("chat", DEFAULT_CHAT_URL),
                                                      utility_url=env_url.get("utility", DEFAULT_UTILITY_URL))),
                                   encoding="utf-8")

        def run(self, dry_run: str | None = None, **extra: str) -> subprocess.CompletedProcess:
            env = {**os.environ,
                   "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
                   "A0_TEST_LOG": str(self.log), "A0_TEST_LOG_SETFACL": str(self.acl_log),
                   "A0_TEST_RENDER": str(self.render), "PYTHON": sys.executable,
                   "A0_INSTANCE": "spark", "DRY_RUN": dry_run or "", "PROJECT": "pmoves",
                   "PMOVES_DIR": str(tmp_path),
                   "A0_INSTANCES_COMPOSE_ARGS": "--env-file env.shared -f docker-compose.base.yml "
                                                "-f docker-compose.a0-instances.yml",
                   "A0_TEST_OLLAMA_CID": "deadbeef0000",
                   # Never let a test wait in real time for a connector.
                   "A0_UP_WAIT": "1", "A0_PROVE_POLL": "0.05", **extra}
            self.log.write_text("", encoding="utf-8")
            self.acl_log.write_text("", encoding="utf-8")
            return subprocess.run([_resolve_bash(), str(UP_SCRIPT)], env=env, capture_output=True, text=True,
                                  timeout=180)

        def calls(self) -> str:
            return self.log.read_text(encoding="utf-8")

    runner = Runner()
    runner.stage_render()
    return runner


def _assert_started_nothing(runner, result) -> None:
    assert result.returncode == 0, result.stdout + result.stderr
    assert "up -d" not in runner.calls(), "plan mode must never reach compose up"
    assert not runner.presets.exists(), "plan mode must not seed"
    assert runner.acl_log.read_text(encoding="utf-8") == "", "plan mode must not grant"


@pytest.mark.parametrize("spelling", DRY_SPELLINGS)
def test_dry_run_in_every_truthy_spelling_starts_and_changes_nothing(stage, spelling):
    """Finding 2: `DRY_RUN=true` used to perform the real bring-up."""
    result = stage.run(dry_run=spelling)
    _assert_started_nothing(stage, result)
    assert "preflight passed; nothing granted, seeded or started" in result.stdout
    assert "would seed" in result.stdout


@pytest.mark.parametrize("spelling", REAL_SPELLINGS)
def test_only_the_falsy_spellings_reach_the_start_line(stage, spelling):
    result = stage.run(dry_run=spelling)
    # Everything up to the single mutating statement ran; the double refuses that one.
    assert result.returncode != 0 and "REFUSED" in result.stderr
    assert " up -d a0-spark" in stage.calls().splitlines()[-1]
    assert stage.presets.is_file() and "seeded" in result.stdout
    assert "u:65532:rwX" in stage.acl_log.read_text(encoding="utf-8")


def test_script_checks_the_lane_it_will_use_and_says_which(stage):
    result = stage.run(dry_run="1")
    assert "lane: variant presets" in result.stdout and "selection \"Default\"" in result.stdout
    assert "chat      ollama qwen3-coder-next:latest @ http://pmoves-ollama:11434" in result.stdout
    assert "reach: a0-spark -> pmoves-ollama on: pmoves_api pmoves_external (deadbeef0000)" in result.stdout
    # With a live file, THAT is the lane that is named and checked.
    stage.presets.parent.mkdir(parents=True)
    stage.presets.write_text((PRESETS_DIR / "model-presets-a0-spark.yaml").read_text(encoding="utf-8")
                             .replace("name: qwen3-coder-next:latest", "name: qwen3:8b"), encoding="utf-8")
    result = stage.run(dry_run="1")
    assert "lane: live presets" in result.stdout and "chat      ollama qwen3:8b" in result.stdout
    assert "live file kept" in result.stdout


def test_script_refuses_a_contradicted_override_before_changing_anything(stage):
    stage.stage_render(chat="http://pmoves-ollama:11434/v1/qwen3:8b")
    result = stage.run()
    assert result.returncode == 1 and "model lane refused" in result.stderr
    assert "A0 2.5 ignores it" in result.stderr
    assert " up -d" not in stage.calls() and not stage.presets.exists()
    assert stage.acl_log.read_text(encoding="utf-8") == ""


def test_script_refuses_when_the_lane_host_is_not_running_and_names_the_safe_road(stage):
    result = stage.run(**{"A0_TEST_OLLAMA_CID": ""})
    assert result.returncode == 1 and "no pmoves-ollama container of project pmoves is running" in result.stderr
    assert "Start it ONLY because it is absent:  make -C pmoves up-ollama" in result.stderr
    assert " up -d" not in stage.calls() and not stage.presets.exists()


def test_script_points_at_the_build_only_road_when_the_image_is_absent(stage):
    result = stage.run(**{"A0_TEST_IMAGE_INSPECT": "1"})
    assert result.returncode == 1
    assert "make -C pmoves a0-instances-stock-image" in result.stderr
    assert "Do NOT use up-agents for this on a node that runs the stack" in result.stderr
    assert " up -d" not in stage.calls() and not stage.presets.exists()


def test_script_shows_why_a_render_failed_instead_of_hiding_it(stage):
    result = stage.run(**{"A0_TEST_RENDER_FAIL": "1"})
    assert result.returncode == 1 and "simulated: env file env.tier-agent not found" in result.stderr
    assert " up -d" not in stage.calls()


def test_up_fails_when_the_started_instance_is_not_acceptable(stage):
    """Finding 3: bring-up ends on the lane proof, so a dead lane fails `up`."""
    result = stage.run(A0_TEST_ALLOW_UP="1")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "was started but is NOT acceptable" in result.stderr
    # Nothing answers on the published port in a test: the connector gate fails,
    # and no completion is attempted against a dead connector's instance.
    assert "connector : FAIL" in result.stdout and "verdict   : FAIL" in result.stdout
    assert "re-run  make -C pmoves a0-spark-prove" in result.stderr


def test_up_skips_the_proof_only_when_told_to(stage):
    result = stage.run(**{"A0_TEST_ALLOW_UP": "1", "A0_UP_ACCEPT": "0"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert "acceptance skipped (A0_UP_ACCEPT=0)" in result.stdout
    assert "connector" not in result.stdout


def test_plan_mode_states_how_the_bringup_will_end(stage):
    result = stage.run(dry_run="yes", A0_UP_WAIT="600")
    _assert_started_nothing(stage, result)
    assert "then:   wait up to 600s for the connector and prove each model lane" in result.stdout
    result = stage.run(dry_run="yes", A0_UP_ACCEPT="0")
    assert "no acceptance (A0_UP_ACCEPT=0)" in result.stdout


def test_script_rerun_on_a_populated_tree_keeps_the_live_presets(stage):
    stage.run()  # first run: seeds, then stops at the refused `up`
    seeded = stage.presets.read_text(encoding="utf-8")
    result = stage.run()
    assert "live file kept" in result.stdout and stage.presets.read_text(encoding="utf-8") == seeded
    assert " up -d a0-spark" in stage.calls().splitlines()[-1]


# --- the compose binary, opt-in ---------------------------------------------


def compose_argv(project: str, *args: str) -> list[str]:
    """A compose argv pinned to a throwaway project (never the live `pmoves`)."""
    if not re.fullmatch(r"pmoves-test-[0-9a-f]{8}", project):
        raise ValueError("tests may only address a pmoves-test-<hex> project")
    return ["docker", "compose", "-p", project, *args]


def _compose_available() -> bool:
    """Read-only probe, project-pinned like every other compose call here."""
    if shutil.which("docker") is None:
        return False
    argv = compose_argv(f"pmoves-test-{uuid.uuid4().hex[:8]}", "version")
    return subprocess.run(argv, capture_output=True, timeout=60).returncode == 0


@pytest.mark.skipif(not _compose_available(), reason="docker compose (the CLI plugin) is not available")
def test_rendered_project_matches_the_static_contract(tmp_path):
    """`config` only, with EMPTY env files in a temp project dir: hermetic."""
    # The services require env.shared / env.tier-agent to exist; empty dummies
    # satisfy the mount without any real file being read.
    (tmp_path / "env.shared").write_text("", encoding="utf-8")
    (tmp_path / "env.tier-agent").write_text("", encoding="utf-8")
    project = f"pmoves-test-{uuid.uuid4().hex[:8]}"
    tool = _load_tool("a0_instances_tool_render")

    def render(*files: Path) -> subprocess.CompletedProcess:
        argv = compose_argv(
            project, "--project-directory", str(tmp_path),
            "--env-file", str(tmp_path / "env.shared"), "--env-file", str(tmp_path / "env.tier-agent"),
            *[part for f in files for part in ("-f", str(f))],
            "config", "--format", "json",
        )
        return subprocess.run(argv, capture_output=True, text=True, timeout=180)

    ok = render(BASE, OVERLAY)
    assert ok.returncode == 0, ok.stderr[-800:]
    doc = json.loads(ok.stdout)
    spark = tool.instance_fields(doc, "a0-spark")
    assert spark["networks"] == sorted(_overlay()["a0-spark"]["networks"])
    assert spark["external_networks"] == ["pmoves_external"]
    assert spark["model_hosts"] == ["pmoves-ollama"]
    assert spark["ports"] == [f"{p['port']}:{p['target']}" for p in _ports(_overlay()["a0-spark"])]
    assert spark["usr_dir"] == str(tmp_path / "data" / "a0-instances" / "spark" / "usr")
    root = tmp_path / "data" / "a0-instances" / "spark"
    assert spark["a0_mounts"] == [str(root / part) for part in
                                  ("memory", "knowledge", "instruments", "logs", "runtime", "usr")]
    # Ports activate only on a non-internal network, and one is joined.
    joined = doc["services"]["a0-spark"]["networks"]
    assert any(not doc["networks"][n].get("internal") for n in joined)
    # The same network the compose Ollama service is declared on.
    assert set(joined) & set(_load(MEDIA)["services"][OLLAMA_SERVICE]["networks"])
    # The label conventions survive interpolation.
    assert doc["services"]["a0-spark"]["labels"]["com.pmoves.identity"] == "spark-a0"
    assert doc["services"]["a0-darkxside"]["labels"]["com.pmoves.identity"] == "darkxside"
    # And the single-file trap holds: the overlay alone is not a project.
    alone = render(OVERLAY)
    assert alone.returncode != 0 and "undefined network" in alone.stderr
