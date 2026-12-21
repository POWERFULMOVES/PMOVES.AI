"""The SPARK OpenCode model-suit binding: three declarations, one model.

PMOVES_MODEL_INTEGRATION_FRAMEWORK.md binds a harness with an agent profile
(which suit an identity wears), the suit itself (the tag, the fallback, the
harness-fit observation) and the harness's own config (the pin). None of the
three may drift from the others without this file going red.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from pmoves.tools import opencode_bootstrap_check as obc

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / ".opencode" / "opencode.jsonc"
PROFILE = REPO_ROOT / "pmoves" / "configs" / "agent-profiles" / "opencode_spark.yaml"
SUIT = REPO_ROOT / "pmoves" / "configs" / "model-suits" / "nemotron-3-super.yaml"
REGISTRY = REPO_ROOT / "pmoves" / "config" / "agent_registry.yaml"


def _yaml(path: Path) -> dict:
    """Load one YAML mapping."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_config_pin_is_the_suit_tag_and_the_profile_names_that_suit() -> None:
    """`model` in the V2 config, the profile's `model.model` and the suit's tag are one string."""
    config = obc.jsonc_loads(CONFIG.read_text(encoding="utf-8"))
    profile = _yaml(PROFILE)
    suit = _yaml(SUIT)
    tag = suit["model_config"]["model_name"]
    assert config["model"] == f"ollama/{tag}" == profile["opencode"]["model_ref"]
    assert profile["model"]["model"] == tag
    assert profile["model"]["model_suit"] == suit["name"]
    assert profile["model"]["fallback_model_suit"] == suit["local_fallback"]["fallback_model_suit"]
    # and the check tool finds the same suit from the pin alone
    assert obc.bound_suit(tag, obc.load_suits(SUIT.parent)) == (suit["name"], tag)


def test_profile_affinity_is_the_registry_rows_affinity() -> None:
    """The profile claims the node the registry row for `opencode_spark` claims -- no more."""
    row = (_yaml(REGISTRY).get("agents") or {}).get("opencode_spark") or {}
    assert row.get("signature") == "spark-opencode"
    affinity = [str(v).casefold() for v in (row.get("topology") or {}).get("node_affinity") or []]
    assert [str(v).casefold() for v in _yaml(PROFILE)["node_affinity"]] == affinity == ["spark"]


def test_the_fit_observation_carries_its_provenance_and_is_not_overclaimed() -> None:
    """`fit.opencode` exists, names who / how / when, and does not claim `full` or `measured`."""
    observation = _yaml(SUIT)["fit"]["opencode"]["*"]
    assert len(observation) == 1
    entry = observation[0]
    assert entry["by"] == "spark-opencode" and entry["method"] == "hand"
    assert str(entry["on"]) == "2026-12-21"
    assert entry["verdict"] == "limited"  # the pairing was never exercised: see the note
    assert "no session has run on it" in entry["note"]


def test_the_gateway_model_names_a_declared_tensorzero_key() -> None:
    """The gateway entry for the bound suit uses the key the provider catalog declares for that tag."""
    config = obc.jsonc_loads(CONFIG.read_text(encoding="utf-8"))
    catalog = _yaml(REPO_ROOT / "pmoves" / "config" / "provider_catalog.yaml")
    models = catalog["providers"]["ollama_spark"]["models"]
    key, declared = next(
        (slug, body) for slug, body in models.items() if body.get("model_name") == _yaml(SUIT)["model_config"]["model_name"]
    )
    entry = config["providers"]["tensorzero"]["models"][key]
    assert entry["modelID"] == f"tensorzero::model_name::{declared['tz_model_key']}"
    assert entry["limit"] == {
        "context": _yaml(SUIT)["model_config"]["context_window"],
        "output": _yaml(SUIT)["model_config"]["max_output_tokens"],
    }
