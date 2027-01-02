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


# --- control review of 7132eea49 (2026-12-22) --------------------------------
#
# It refuted one claim: nemotron-3-super IS NVIDIA-validated on DGX Spark with
# vLLM (the playbook tab lists it under Station; NVIDIA's recipe repository
# carries the Spark recipe). It added fit-method constraints. Both are pinned.

RECIPE_URL = (
    "https://raw.githubusercontent.com/NVIDIA/local-ai-inference-recipes/main/"
    "models/nvidia/nemotron-3-super-120b-a12b/dgx-spark/linux/vllm/recipe.yaml"
)


def _path(suit: str, path_id: str) -> dict:
    """One serving path of a suit."""
    return next(p for p in _yaml(SUITS / f"{suit}.yaml")["serving"]["paths"] if p["id"] == path_id)


def test_nemotron_has_an_nvidia_validated_dgx_spark_vllm_recipe() -> None:
    """The refuted claim, corrected: the vLLM path cites NVIDIA's recipe and its pins, and is a candidate."""
    vllm = _path(OFFLINE, "vllm")
    assert vllm["state"] == "candidate"
    assert RECIPE_URL in vllm["server"] and "vllm/vllm-openai:v0.31.0" in vllm["server"]
    measured = " ".join(vllm["measured"])
    for fact in ("status optimized", "2026-10-14", "vLLM 0.31.0", "NVFP4", "concurrency 8", "min_vidmem_gb 128"):
        assert fact in measured, fact
    unmeasured = " ".join(vllm["unmeasured"])
    assert "fits beside the running stack in this form" in unmeasured and "not run" in unmeasured
    # NVIDIA's throughput is an upstream number: recorded as declared, never as measured here
    assert "26.93 tok/s" in " ".join(vllm["declared"]) and "26.93" not in measured
    form = _yaml(SUITS / f"{OFFLINE}.yaml")["serving"]["vllm_nvfp4_recipe"]
    assert form == {"min_vidmem_gb": 128, "gpu_memory_utilization": 0.8, "co_resident": "unmeasured"}
    # the pins name this model's recipe image, not the Qwen3.8 recipe's
    pins = _yaml(SUITS / f"{OFFLINE}.yaml")["fit_verdict"]["pins"]
    assert pins["vllm"] == "0.31.0"
    assert pins["vllm_image"].startswith("vllm/vllm-openai:v0.31.0@sha256:c1c9f6fd5c109ba7f0546a59f5b2f15fb87f64c77782e90a27b648b42a8e67c3")
    assert "nvcr.io" not in pins["vllm_image"] and pins["vllm_image_qwen38_recipe"].startswith("nvcr.io/nvidia/vllm:26.10.pre1-py3@sha256:cb38bbef")
    assert "ff433f5493e25d631c9f12b5d55c674229923d02" in pins["checkpoint"]


def test_offline_stands_for_the_ollama_path_and_the_stale_claim_is_gone() -> None:
    """Ollama GGUF stays offline on the measured numbers; the suit no longer asserts 'not validated' except as a correction."""
    text = (SUITS / f"{OFFLINE}.yaml").read_text(encoding="utf-8")
    assert "NOT NVIDIA-validated" not in text
    correction = text.index("CORRECTION 2026-12-22")
    assert text.index("not NVIDIA-validated on Spark") > correction
    suit = _yaml(SUITS / f"{OFFLINE}.yaml")
    assert suit["serving"]["placement"] == "offline" and suit["serving"]["size"]["co_resident"] is False
    assert suit["serving"]["size"]["form"] == "ollama Q4_K_M GGUF"
    assert _path(OFFLINE, "ollama-direct")["state"] == "offline"


def test_qwen3_coder_still_has_no_recipe_anywhere() -> None:
    """The claim the review confirmed: no vLLM recipe for this model in the mirror or in NVIDIA's repository."""
    vllm = _path(INTERACTIVE, "vllm")
    assert vllm["state"] == "candidate" and "No recipe for this model" in vllm["server"]
    assert "NVIDIA/local-ai-inference-recipes models/qwen lists" in vllm["server"]
    assert RECIPE_URL not in vllm["server"]


def test_the_fit_verdict_records_the_control_review_constraints() -> None:
    """Four constraints, in both suits, and the protocol carries them."""
    for name in (INTERACTIVE, OFFLINE):
        verdict = _yaml(SUITS / f"{name}.yaml")["fit_verdict"]
        constraints = verdict["constraints"]
        assert sorted(constraints) == ["canary", "fault_class", "half_a_scope", "served_context"], name
        assert "not the OpenCode agent loop" in constraints["half_a_scope"]
        assert "never measured end to end" in constraints["half_a_scope"]
        assert "DECLARED, not served" in constraints["served_context"] and "262144" in constraints["served_context"]
        assert "concurrency 8" in constraints["served_context"] and "infeasible" in constraints["served_context"]
        assert "infra fault or model fault before it is called unmeasured" in constraints["fault_class"]
        assert "GENERATIVE" in constraints["canary"] and "cannot run loglikelihood or multiple-choice" in constraints["canary"]
        protocol = verdict["protocol"]
        for phrase in ("local-chat-completions", "SERVED context", "GENERATIVE canary", "infra fault", "model fault", "never fail"):
            assert phrase in protocol, (name, phrase)
        assert verdict["status"] == "unmeasured" and verdict["run"] == "none"  # the constraints changed the method, not the result
    assert "DECLARED, not served" in (SUITS / f"{INTERACTIVE}.yaml").read_text(encoding="utf-8").splitlines()[next(
        i for i, line in enumerate((SUITS / f"{INTERACTIVE}.yaml").read_text(encoding="utf-8").splitlines()) if "context_window:" in line
    )]
