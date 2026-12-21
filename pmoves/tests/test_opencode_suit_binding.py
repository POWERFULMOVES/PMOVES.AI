"""The SPARK OpenCode model-suit binding is a SERVING PATH, not a tag.

PMOVES_MODEL_INTEGRATION_FRAMEWORK.md binds a harness with an agent profile
(which suit an identity wears), the suit itself (the tag, the fallback, the
serving paths) and the harness's own config (the pin). None of the three may
drift from the others without this file going red.

Two rules the first revision of this binding broke, now pinned:

- a default is chosen by CO-RESIDENCY with the running stack, not by whether a
  tag is pulled: the 86.8 GB suit is offline, the 18.6 GB suit is interactive;
- no fit is recorded until the two-part verdict (lm-eval through the harness's
  own endpoint + GuideLLM) has run: an unmeasured pairing has NO `fit`
  observation (fittings.py) and says so under `fit_verdict`.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import yaml

from pmoves.tools import opencode_bootstrap_check as obc

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / ".opencode" / "opencode.jsonc"
PROFILE = REPO_ROOT / "pmoves" / "configs" / "agent-profiles" / "opencode_spark.yaml"
SUITS = REPO_ROOT / "pmoves" / "configs" / "model-suits"
INTERACTIVE = "qwen3-coder-30b"
OFFLINE = "nemotron-3-super"
REGISTRY = REPO_ROOT / "pmoves" / "config" / "agent_registry.yaml"
TENSORZERO = REPO_ROOT / "pmoves" / "tensorzero" / "config" / "tensorzero.toml"


def _yaml(path: Path) -> dict:
    """Load one YAML mapping."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _config() -> dict:
    """The V2 config as the generator reads it."""
    return obc.jsonc_loads(CONFIG.read_text(encoding="utf-8"))


def test_config_pin_is_the_interactive_suit_and_the_profile_names_that_suit() -> None:
    """`model` in the V2 config, the profile's `opencode.model_ref` and the suit's tag are one string."""
    config, profile, suit = _config(), _yaml(PROFILE), _yaml(SUITS / f"{INTERACTIVE}.yaml")
    tag = suit["model_config"]["model_name"]
    assert config["model"] == f"ollama/{tag}" == profile["opencode"]["model_ref"]
    assert profile["model"]["model"] == tag and profile["model"]["model_suit"] == suit["name"] == INTERACTIVE
    assert profile["model"]["fallback_model_suit"] == suit["local_fallback"]["fallback_model_suit"]
    assert obc.bound_suit(tag, obc.load_suits(SUITS)) == (INTERACTIVE, tag)


def test_the_heavyweight_suit_is_offline_and_not_the_default() -> None:
    """nemotron-3-super stays available for offline work and is pinned nowhere as a session default."""
    suit = _yaml(SUITS / f"{OFFLINE}.yaml")
    profile = _yaml(PROFILE)
    assert suit["serving"]["placement"] == "offline" and suit["serving"]["size"]["co_resident"] is False
    assert profile["offline"]["model_suit"] == OFFLINE and profile["offline"]["co_resident"] is False
    assert _config()["model"] != suit["serving"]["opencode_model_ref"]
    # it remains reachable, by name, for the offline lanes
    key = "ollama_spark_nemotron3_super_120b_nvfp4"
    assert _config()["providers"]["tensorzero"]["models"][key]["name"].lower().count("offline") == 1


def test_the_size_rule_is_recorded_from_two_measured_numbers() -> None:
    """Each suit states its tag size and the node's MemAvailable; the co-residency verdict follows the arithmetic."""
    for name, co_resident in ((INTERACTIVE, True), (OFFLINE, False)):
        size = _yaml(SUITS / f"{name}.yaml")["serving"]["size"]
        gib = 1 << 30
        assert (size["tag_bytes"] < size["node_mem_available_gib"] * gib) is co_resident, name
        assert isinstance(size["tag_bytes"], int) and size["tag_bytes"] > 0


def test_no_fit_is_recorded_until_the_two_part_verdict_runs() -> None:
    """Unmeasured means NO `fit.opencode` observation and an explicit `fit_verdict` naming method and pins."""
    for name in (INTERACTIVE, OFFLINE):
        suit = _yaml(SUITS / f"{name}.yaml")
        assert "opencode" not in (suit.get("fit") or {}), name
        verdict = suit["fit_verdict"]
        assert verdict["status"] == verdict["harness_fit"] == verdict["model_fit"] == "unmeasured"
        assert verdict["run"] == "none"
        assert verdict["method"] == "lm-eval@0.4.13+guidellm@0.9.0"
        assert verdict["pins"]["lm_eval"] == "0.4.13" and verdict["pins"]["guidellm"] == "0.9.0"
        assert "local-chat-completions" in verdict["protocol"] and "never fail" in verdict["protocol"]
        assert [p["id"] for p in suit["serving"]["paths"]] == ["ollama-direct", "tensorzero", "vllm", "opencode-provider-plugin"]
        for path in suit["serving"]["paths"]:
            assert isinstance(path["measured"], list) and isinstance(path["unmeasured"], list), path["id"]
            assert path["provider_surface"] and path["server"] and path["model"], path["id"]


def test_every_serving_path_states_what_is_measured_and_what_is_not() -> None:
    """A path with nothing measured says so in `measured`; nothing claims a benchmark."""
    for name in (INTERACTIVE, OFFLINE):
        for path in _yaml(SUITS / f"{name}.yaml")["serving"]["paths"]:
            text = " ".join(path["measured"]).lower()
            assert "tok/s" not in text.replace("tokens/s", ""), (name, path["id"])
        assert _yaml(SUITS / f"{name}.yaml")["metadata"].get("benchmark_data", []) in ([], [
            {"source": "youtube_nemoclaw_dgx_spark", "notes": "Super efficient for single-use-case agents on Spark"},
        ]) or name == OFFLINE  # the heavyweight's pre-existing declared notes stay; nothing new was added


def test_the_gateway_models_name_declared_tensorzero_keys() -> None:
    """Each gateway entry's modelID is a key tensorzero.toml declares, for the tag the suit names."""
    declared = tomllib.loads(TENSORZERO.read_text(encoding="utf-8"))["models"]
    config = _config()
    for suit, key in ((INTERACTIVE, "qwen3_coder_30b_local"), (OFFLINE, "ollama_spark_nemotron3_super_120b_nvfp4")):
        tag = _yaml(SUITS / f"{suit}.yaml")["model_config"]["model_name"]
        providers = declared[key]["providers"]
        assert any(p.get("model_name") == tag for p in providers.values()), key
        assert config["providers"]["tensorzero"]["models"][key]["modelID"] == f"tensorzero::model_name::{key}"


def test_profile_affinity_is_the_registry_rows_affinity() -> None:
    """The profile claims the node the registry row for `opencode_spark` claims -- no more."""
    row = (_yaml(REGISTRY).get("agents") or {}).get("opencode_spark") or {}
    assert row.get("signature") == "spark-opencode"
    affinity = [str(v).casefold() for v in (row.get("topology") or {}).get("node_affinity") or []]
    assert [str(v).casefold() for v in _yaml(PROFILE)["node_affinity"]] == affinity == ["spark"]
