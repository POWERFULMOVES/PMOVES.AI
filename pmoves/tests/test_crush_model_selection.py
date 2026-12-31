"""Crush model selection must be deliberate, not roster-ordered.

Context (measured 2026-12-31): `crush-pmoves` runs `make crush-bootstrap` on every launch,
which reaches `crush_configurator._select_models`. On node "spark" that function returns an
Ollama model and falls back to `models[0].id` — the FIRST entry from `ollama /api/tags`, an
unordered list. The operator's `crush.json` had `qwen3-coder:30b` and became `glm-5.4:cloud`
purely because cloud GLMs were pulled and the roster order shifted; ten of the seventeen
chat models on this node satisfy the `>= 30B` / `glm-5` "large" heuristic. Re-running the
launcher could not restore the previous choice because the previous choice was never
recorded, only inferred.

These tests pin the two properties that fix it:

  1. An explicit decision wins — env `PMOVES_CRUSH_LARGE` / `PMOVES_CRUSH_SMALL` in
     "provider:model" form overrides every heuristic, on every node.
  2. The heuristic is order-independent — the same model set produces the same pick
     regardless of the order the registry happened to return.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIGURATOR = REPO_ROOT / "pmoves" / "tools" / "crush_configurator.py"


def _load():
    spec = importlib.util.spec_from_file_location("crush_configurator_under_test", CONFIGURATOR)
    module = importlib.util.module_from_spec(spec)
    # dataclasses look their module up in sys.modules while building the class
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cc = _load()


def _specs():
    """Two providers, ollama last so a naive first-wins loop picks zai."""
    ollama = cc.ProviderSpec(
        id="ollama", name="Ollama", base_url="http://localhost:11434/v1",
        models=[
            cc.ModelSpec(id="glm4:9b", name="glm4:9b", role="small"),
            cc.ModelSpec(id="glm-5.4:cloud", name="glm-5.4:cloud", role="large"),
            cc.ModelSpec(id="qwen3-coder:30b", name="qwen3-coder:30b", role="large"),
        ],
    )
    zai = cc.ProviderSpec(
        id="zai", name="Z.AI Coding Plan", base_url="https://api.z.ai/api/coding/paas/v4",
        models=[
            cc.ModelSpec(id="glm-5.2", name="GLM-5.2", role="large", can_reason=True),
            cc.ModelSpec(id="glm-5-turbo", name="GLM-5-Turbo", role="small"),
        ],
        default_large="glm-5.2", default_small="glm-5-turbo",
    )
    available = {"ollama": ollama, "zai": zai}
    provider_models = {pid: spec.models for pid, spec in available.items()}
    return available, provider_models


def test_explicit_zai_choice_wins_over_ollama_on_spark(monkeypatch):
    available, provider_models = _specs()
    monkeypatch.setenv("PMOVES_CRUSH_LARGE", "zai:glm-5.2")
    monkeypatch.setenv("PMOVES_CRUSH_SMALL", "zai:glm-5-turbo")
    chosen = cc._select_models(available, provider_models, "spark")
    assert chosen["large"] == {"provider": "zai", "model": "glm-5.2"}, (
        "an explicit PMOVES_CRUSH_LARGE must beat the spark->ollama heuristic"
    )
    assert chosen["small"] == {"provider": "zai", "model": "glm-5-turbo"}


def test_explicit_choice_wins_even_when_tensorzero_is_available(monkeypatch):
    available, provider_models = _specs()
    available["tensorzero"] = cc.ProviderSpec(
        id="tensorzero", name="TensorZero Gateway", base_url="http://localhost:3030/v1",
        default_large="claude-sonnet-4-5", default_small="qwen3_8b_local",
    )
    provider_models["tensorzero"] = []
    monkeypatch.setenv("PMOVES_CRUSH_LARGE", "ollama:qwen3-coder:30b")
    chosen = cc._select_models(available, provider_models, "spark")
    assert chosen["large"] == {"provider": "ollama", "model": "qwen3-coder:30b"}


def test_ollama_fallback_is_order_independent(monkeypatch):
    monkeypatch.delenv("PMOVES_CRUSH_LARGE", raising=False)
    monkeypatch.delenv("PMOVES_CRUSH_SMALL", raising=False)
    forward, _ = _specs()
    backward, _ = _specs()
    backward["ollama"].models.reverse()  # same set, registry order flipped

    a = cc._select_models(forward, {"ollama": forward["ollama"].models, "zai": forward["zai"].models}, "spark")
    b = cc._select_models(backward, {"ollama": backward["ollama"].models, "zai": backward["zai"].models}, "spark")
    assert a == b, "the same model set must select the same model regardless of roster order"


def test_ollama_fallback_prefers_a_large_role_model(monkeypatch):
    monkeypatch.delenv("PMOVES_CRUSH_LARGE", raising=False)
    monkeypatch.delenv("PMOVES_CRUSH_SMALL", raising=False)
    available, provider_models = _specs()
    chosen = cc._select_models(available, provider_models, "spark")
    large_ids = {m.id for m in available["ollama"].models if m.role == "large"}
    assert chosen["large"]["model"] in large_ids, (
        "a small model must not be chosen for the large slot when a large one exists"
    )


def test_malformed_explicit_choice_is_ignored_not_fatal(monkeypatch):
    available, provider_models = _specs()
    monkeypatch.setenv("PMOVES_CRUSH_LARGE", "garbage-without-a-colon")
    chosen = cc._select_models(available, provider_models, "spark")
    assert "large" in chosen and chosen["large"]["model"], (
        "a malformed override must fall through to the heuristic, not raise or blank the slot"
    )


def test_unknown_provider_in_override_is_ignored(monkeypatch):
    available, provider_models = _specs()
    monkeypatch.setenv("PMOVES_CRUSH_LARGE", "no-such-provider:whatever")
    chosen = cc._select_models(available, provider_models, "spark")
    assert chosen["large"]["provider"] in available, (
        "an override naming a provider this node does not have must not be written through"
    )


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
