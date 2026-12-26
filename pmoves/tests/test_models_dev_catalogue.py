"""`Pmoves-models.dev` is a data source the model suits are filled from.

Provenance: the fold-in model catalogue (fork of anomalyco/models.dev, MIT)
carries per-model TOML with `limit.context`, `limit.output`, modalities and
capabilities. The DeepSeek V4.1 Flash suit was refreshed from
`models/deepseek/deepseek-v4.1-flash-1214.toml` on 2026-12-26 (dossier:
research/foldout/dossiers/Pmoves-models.dev_2026-12-26.md).

These pins exist so a later hand edit cannot quietly blank the measured shape
back to `null`, and cannot smuggle in a value the catalogue never stated.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
PMOVES = REPO_ROOT / "pmoves"
DEEPSEEK_SUIT = PMOVES / "configs" / "model-suits" / "deepseek-v4.1-flash.yaml"
TOPICS_JSON = REPO_ROOT / "research" / "foldout" / "github_topics_2026-12-24.json"
INVENTORY_CSV = REPO_ROOT / "research" / "foldout_inventory_2026-12-24.csv"


def _suit() -> dict:
    doc = yaml.safe_load(DEEPSEEK_SUIT.read_text(encoding="utf-8")) or {}
    return doc["model_suit"]


def test_deepseek_suit_shape_comes_from_the_catalogue_and_is_not_null():
    suit = _suit()
    # limit.context = 1_000_000, limit.output = 384_000 in the 1214 TOML.
    assert suit["context"]["max_window"] == 1_000_000
    assert suit["context"]["effective_window"] == 1_000_000
    assert suit["defaults"]["max_tokens"] == 384_000
    # capabilities.reasoning.supported = true
    assert suit["advanced"]["enable_thinking"] is True
    # provenance pointer names the exact catalogue file
    assert suit["catalogue_source"].endswith("deepseek-v4.1-flash-1214.toml")


def test_fields_the_catalogue_does_not_state_stay_null():
    """Never copy a sibling's sheet: the catalogue is silent on these."""
    suit = _suit()
    assert suit["architecture"]["type"] is None
    assert suit["architecture"]["active_params"] is None
    assert suit["architecture"]["attention"] is None
    assert suit["advanced"]["tool_call_parser"] is None
    assert suit["advanced"]["reasoning_effort"] is None


def test_kong_routing_identity_is_untouched_by_the_catalogue_refresh():
    """The refresh fills SHAPE only; routing fields are pinned by snapshot."""
    suit = _suit()
    assert suit["name"] == "deepseek-v4.1-flash"
    assert suit["provider"] == "ollama_cloud"
    assert suit["base_url"] == "https://ollama.com/v1"
    assert suit["api_key_env"] == "OLLAMA_API_KEY"


def test_models_dev_topics_record_the_data_source_role():
    """It is a catalogue, not a provider: the topics say model-catalog/metadata."""
    topics = json.loads(TOPICS_JSON.read_text(encoding="utf-8"))["Pmoves-models.dev"]
    assert {"model-catalog", "model-metadata", "ai-models", "pmoves-fork"} <= set(topics)
    assert "local-llm" in topics  # F6 family topic kept


# The 13 DeepSeek forks the uploaded doc grew into after the 2026-12-24 inventory
# pass (lines 200-212): family F10, all of them topicless until 2026-12-26.
DEEPSEEK_TOPICS = {
    "Pmoves-deepseek-recipe": "recipe",
    "Pmoves-deepseek-DeepSpec": "evaluation",
    "Pmoves-deepseek-Engram": "memory",
    "Pmoves-deepseek-DreamCraft3D": "3d-generation",
    "Pmoves-deepseek-open-infra-index": "infrastructure",
    "Pmoves-deepseek-dsh-node-addon-require-builtin": "deepseek-harness",
    "Pmoves-deepseek-DeepSeek-Math-V2": "math",
    "Pmoves-deepseek-EPLB": "expert-parallelism",
    "Pmoves-deepseek-awesome-deepseek-coder": "awesome-list",
    "Pmoves-deepseek-DeepSeek-LLM": "llm",
    "Pmoves-deepseek-DeepSeek-MoE": "moe",
    "Pmoves-deepseek-smallpond": "data-processing",
    "Pmoves-deepseek-profile-data": "profiling",
}


def test_deepseek_forks_are_an_inventory_family_of_their_own():
    rows = INVENTORY_CSV.read_text(encoding="utf-8").splitlines()
    f10 = [line for line in rows if line.startswith("F10 DeepSeek model stack,")]
    assert len(f10) == len(DEEPSEEK_TOPICS), (len(f10), len(DEEPSEEK_TOPICS))
    for repo in DEEPSEEK_TOPICS:
        assert any(f",{repo}," in line for line in f10), repo


def test_deepseek_forks_carry_topics_and_are_no_longer_topicless():
    topics = json.loads(TOPICS_JSON.read_text(encoding="utf-8"))
    for repo, capability in DEEPSEEK_TOPICS.items():
        got = topics[repo]
        assert capability in got, (repo, got)
        assert {"deepseek", "deepseek-ai", "pmoves-fork"} <= set(got), (repo, got)


def test_inventory_row_carries_the_role_note():
    rows = INVENTORY_CSV.read_text(encoding="utf-8").splitlines()
    hits = [line for line in rows if line.startswith("F6 Local model runtime,Pmoves-models.dev,")]
    assert len(hits) == 1, hits
    assert "model catalogue" in hits[0]
    assert "model-catalog" in hits[0]
