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
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any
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


def test_spark_suit_binding_is_pinned_between_compose_and_presets():
    """Framework section 5: a suit's a0_set_prefix names the env var carrying it."""
    env = _env(_overlay()["a0-spark"])
    default = _preset("a0-spark")[0]
    ms = _load_models_sync()
    for suit_name, prefix_env, slot in (("gemma4-dense", "A0_SET_chat_model", "chat"),
                                        ("qwen3.6", "A0_SET_utility_model", "utility")):
        suit = _load(PMOVES / "configs" / "model-suits" / f"{suit_name}.yaml")
        model = suit["model_config"]["model_name"]
        assert suit["agent_zero"]["a0_set_prefix"] == prefix_env
        url = urlparse(env[prefix_env])
        assert f"http://{url.hostname}:{url.port}" == ms.A0_OLLAMA_API_BASE
        assert url.path == f"/v1/{model}", "compose A0_SET_ value does not carry the suit's model"
        assert default[slot]["name"] == model, "Default lane and the bound suit drifted apart"
    declared = _overlay()["a0-spark"]["labels"]["com.pmoves.model-suits"].split(",")
    assert declared == ["gemma4-dense", "qwen3.6"]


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


def test_identities_and_forms_are_declared_not_invented():
    vocabulary = _load(PMOVES / "config" / "identity_vocabulary.yaml")
    declared = {i["canonical"] for i in vocabulary["identities"]}
    harnesses = {h["canonical"] for h in vocabulary["harnesses"]}
    nodes = {n["canonical"] for n in _load(PMOVES / "configs" / "node-vocabulary.yaml")["nodes"]}
    agents = set(_load(PMOVES / "config" / "agent_registry.yaml")["agents"])
    forms = {p.stem for p in (PMOVES / "configs" / "agents" / "forms").glob("*.yaml")}
    expected_identity = {"a0-darkxside": ("darkxside", declared), "a0-spark": ("spark", nodes)}
    for name, service in _overlay().items():
        labels = service["labels"]
        identity, universe = expected_identity[name]
        assert identity in universe, f"{name}: identity {identity!r} is not declared"
        assert labels["com.pmoves.identity"] == identity
        assert labels["com.pmoves.harness"] in harnesses
        assert labels["com.pmoves.agent"] in agents
        assert labels["com.pmoves.a0.instance"] == name
        profile = labels.get("com.pmoves.agent-profile")
        assert profile is None or (PMOVES / "configs" / "agent-profiles" / f"{profile}.yaml").is_file()
        # load_form() raises on a missing file, so the form name must resolve.
        form = _env(service)["AGENT_FORM"]
        assert form in forms, f"{name}: AGENT_FORM={form} has no form file"
    assert "spark-a0" not in declared, "spark-a0 must not be minted here (operator decision)"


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


def test_make_module_is_included_and_declares_the_known_road():
    targets = _all_make_targets()
    required = {"a0-instances-render", "a0-instances-presets-status",
                "up-a0-darkxside", "down-a0-darkxside", "a0-darkxside-status", "a0-darkxside-logs",
                "up-a0-spark", "down-a0-spark", "a0-spark-status", "a0-spark-logs"}
    assert required <= targets, sorted(required - targets)
    includes = [line.strip() for line in (PMOVES / "Makefile").read_text(encoding="utf-8").splitlines()
                if line.startswith("include ")]
    # mk/a0-elder.mk is on main but never included: its documented road is dead.
    assert "include mk/a0-instances.mk" in includes


def test_no_mutating_recipe_line_carries_make_so_dry_runs_stay_dry():
    """GNU make executes a `$(MAKE)` line even under -n; keep them apart."""
    mutating = re.compile(r"\bup\s+-d\b|\bstop\b|\brm\s+-f\b|\bdown\b|\bpull\b")
    text = MK.read_text(encoding="utf-8")
    recipes = [line for line in text.splitlines() if line.startswith("\t")]
    for line in recipes:
        if "$(MAKE)" in line:
            assert not mutating.search(line), line
    # Every compose call in a recipe goes through the project-pinned prefix;
    # no recipe spells out `docker compose` itself.
    assert text.count("A0_INSTANCES_DC = docker compose -p $(PROJECT)") == 1
    assert not any("docker compose" in line for line in recipes), "raw compose call in a recipe"
    # `down` would remove the networks the whole `pmoves` project shares.
    assert not any(re.search(r"\bdown\b", line) for line in recipes if "echo" not in line)


def test_up_script_is_valid_bash_and_refuses_before_it_starts_anything():
    if shutil.which("bash") is None:
        pytest.skip("bash not available")
    assert subprocess.run(["bash", "-n", str(UP_SCRIPT)], capture_output=True, text=True).returncode == 0
    text = UP_SCRIPT.read_text(encoding="utf-8")
    body = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    # The only mutating compose call is the LAST statement, after the DRY_RUN exit.
    starts = [i for i, line in enumerate(body) if re.search(r"^\s*compose up -d", line)]
    assert starts == [len(body) - 1], "compose up must be the final statement"
    dry = [i for i, line in enumerate(body) if 'DRY_RUN" = "1"' in line]
    assert dry and dry[0] < starts[0]
    # Order that matters: the runtime user's write access is granted BEFORE the
    # presets file is copied into the tree (the default ACL makes it writable),
    # and both come after the plan-mode exit.
    acl = [i for i, line in enumerate(body) if re.search(r"^\s*setfacl ", line)]
    seed = [i for i, line in enumerate(body) if re.search(r'\bcp\s+"', line)]
    assert acl and len(seed) == 1 and dry[0] < acl[0] < seed[0] < starts[0]
    # A live presets file is never overwritten: the copy is guarded by -f.
    guard = [i for i, line in enumerate(body) if '[ ! -f "$dst" ]' in line]
    assert guard and guard[-1] < seed[0]
    assert not any(" down" in line and "compose" in line for line in body)
    # No privilege escalation and no image traffic: neither is ever needed.
    assert not any(re.match(r"\s*(sudo|chown|docker\s+pull)\b", line) for line in body)


def test_docs_page_says_what_each_instance_is_for_and_how_to_bring_it_up():
    text = DOCS_PAGE.read_text(encoding="utf-8")
    for token in ("a0-darkxside", "a0-spark", "DARKXSIDE", "SPARK", "pmoves-ollama:11434",
                  "Network unreachable", "8380", "8480"):
        assert token in text, f"A0_INSTANCES.md does not mention {token}"
    targets = _all_make_targets()
    documented = set(re.findall(r"make -C pmoves ([A-Za-z0-9_-]+)", text))
    assert {"up-a0-darkxside", "up-a0-spark", "a0-instances-render", "down-a0-spark"} <= documented
    missing = sorted(documented - targets)
    assert not missing, f"A0_INSTANCES.md documents targets that do not exist: {missing}"


# --- tools/a0_instances.py (pure: a rendered document in, fields out) -------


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
                "A0_SET_chat_model": "http://pmoves-ollama:11434/v1/gemma4:31b",
                "A0_SET_utility_model": "http://pmoves-ollama:11434/v1/qwen3.6:27b-q4_K_M",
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


def test_tool_refuses_an_unknown_service_and_one_without_a_usr_bind(capsys):
    tool = _load_tool("a0_instances_tool_refuse")
    with pytest.raises(KeyError):
        tool.instance_fields(RENDER, "a0-nope")
    no_usr = dict(RENDER["services"]["a0-spark"], volumes=[])
    with pytest.raises(KeyError):
        tool.instance_fields(dict(RENDER, services={"a0-spark": no_usr}), "a0-spark")


def test_tool_main_prints_shell_evaluable_lines_and_exit_codes(capsys, monkeypatch):
    tool = _load_tool("a0_instances_tool_main")
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(RENDER)))
    assert tool.main(["a0-spark"]) == 0
    lines = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert lines["usr_dir"] == "'/srv/spark memory/usr'", "a path with a space must stay one word"
    assert lines["ports"] == "(8480:8080 8481:80)"
    assert lines["networks"] == "(pmoves_api pmoves_bus pmoves_external)"
    assert lines["external_networks"] == "(pmoves_external)"
    assert lines["model_hosts"] == "(pmoves-ollama)"
    assert lines["a0_mounts"] == "('/srv/spark memory/usr')"
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(RENDER)))  # fresh stream: the last is at EOF
    assert tool.main(["a0-nope"]) == 2 and "not in the rendered project" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert tool.main(["a0-spark"]) == 2
    assert tool.main([]) == 2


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
        assert tool.main(["a0-spark"]) == 0
        script = probe.replace("__FIELDS__", capsys.readouterr().out)
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)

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
    # And the single-file trap holds: the overlay alone is not a project.
    alone = render(OVERLAY)
    assert alone.returncode != 0 and "undefined network" in alone.stderr
