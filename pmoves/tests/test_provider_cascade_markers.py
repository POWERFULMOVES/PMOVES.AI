"""`provider_cascade` must add models WITHOUT destroying the REGISTRY-MANAGED region.

CONTEXT (2026-12-31 → 2027-01-01)
--------------------------------
`_save_tz_config()` persisted with a whole-file `toml.dump(config, handle)`. TOML carries no
comments, so a re-serialisation from a parsed dict discards every comment in the target — and the
target, `pmoves/tensorzero/config/tensorzero.toml`, carries 2,048 lines of which 399 are comments,
plus the pair

    # BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)
    # END   REGISTRY-MANAGED MODELS

`pmoves/tools/tz_registry_sync.py` owns that region and states the contract — "the static file owns
everything outside the marker pair; the registry owns everything inside" — and fails loudly with
"markers missing or malformed" once they disappear. `provider_cascade.py` mentioned the convention
zero times.

The first fix was a fail-closed guard: refuse to write at all. That was correct as a stop-gap and
wrong as an endpoint, because it meant `provider-activate` could never add a model. The real fix is
the one these tests pin: **splice the new model blocks inside the marker pair as text**, so comments
and markers survive byte-for-byte, and a repeated run is a no-op.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / "tools" / "provider_cascade.py"

MARKED = """# static header comment — must survive verbatim
[models.chat_static]
routing = ["cloud"]

# BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)
[models.chat_generated]
routing = ["local"]
# END REGISTRY-MANAGED MODELS

# trailing comment — must also survive
"""

UNMARKED = """[models.chat_static]
routing = ["cloud"]
"""

NEW_MODEL = {
    "models": {
        "chat_zai_glm52": {
            "routing": ["zai_primary"],
            "providers": {
                "zai_primary": {
                    "type": "openai",
                    "model_name": "glm-5.2",
                    "api_key_location": "env::Z_AI_API_KEY",
                    "api_base": "https://api.z.ai/api/coding/paas/v4",
                }
            },
        }
    }
}


def _load():
    spec = importlib.util.spec_from_file_location("provider_cascade_under_test", MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class _RecordingToml:
    """Stand-in for the `toml` module: records whether the whole-file dump was reached."""

    def __init__(self):
        self.calls = 0

    def dump(self, config, handle):  # noqa: D401 - minimal stub
        self.calls += 1
        for name in config.get("models", {}):
            handle.write(f"[models.{name}]\n")


@pytest.fixture()
def cascade(tmp_path, monkeypatch):
    module = _load()
    target = tmp_path / "tensorzero.toml"
    stub = _RecordingToml()
    monkeypatch.setattr(module, "TZ_CONFIG", target)
    monkeypatch.setattr(module, "toml", stub)
    return module, target, stub


def test_adds_the_model_inside_the_marker_region(cascade):
    module, target, _stub = cascade
    target.write_text(MARKED, encoding="utf-8")

    module._save_tz_config(NEW_MODEL)

    text = target.read_text(encoding="utf-8")
    assert "[models.chat_zai_glm52]" in text, "the new model must be written"
    assert 'model_name = "glm-5.2"' in text
    assert 'api_key_location = "env::Z_AI_API_KEY"' in text

    begin = text.index("BEGIN REGISTRY-MANAGED MODELS")
    end = text.index("END REGISTRY-MANAGED MODELS")
    placed = text.index("[models.chat_zai_glm52]")
    assert begin < placed < end, "the model must land INSIDE the marker pair, not beside it"


def test_preserves_every_comment_and_both_markers(cascade):
    module, target, _stub = cascade
    target.write_text(MARKED, encoding="utf-8")
    before = [line for line in MARKED.splitlines() if line.startswith("#")]

    module._save_tz_config(NEW_MODEL)

    after = target.read_text(encoding="utf-8")
    for line in before:
        assert line in after, f"comment lost: {line!r}"
    assert after.count("BEGIN REGISTRY-MANAGED MODELS") == 1
    assert after.count("END REGISTRY-MANAGED MODELS") == 1
    assert after.startswith("# static header comment"), "the file head must be untouched"
    assert after.rstrip().endswith("# trailing comment — must also survive")


def test_second_run_is_a_no_op(cascade):
    module, target, _stub = cascade
    target.write_text(MARKED, encoding="utf-8")

    module._save_tz_config(NEW_MODEL)
    once = target.read_text(encoding="utf-8")
    module._save_tz_config(NEW_MODEL)
    twice = target.read_text(encoding="utf-8")

    assert once == twice, "re-activating must not duplicate the model block"
    assert twice.count("[models.chat_zai_glm52]") == 1


def test_never_calls_the_whole_file_dump_on_a_marked_config(cascade):
    module, target, stub = cascade
    target.write_text(MARKED, encoding="utf-8")

    module._save_tz_config(NEW_MODEL)

    assert stub.calls == 0, "a marker-carrying config must never be re-serialised"


def test_unmarked_config_still_uses_the_dump_path(cascade):
    module, target, stub = cascade
    target.write_text(UNMARKED, encoding="utf-8")

    module._save_tz_config({"models": {"chat_static": {"routing": ["cloud"]}}})

    assert stub.calls == 1, "with no marker pair there is nothing to protect"


def test_malformed_markers_still_refuse(cascade):
    """BEGIN without END is not spliceable — refuse rather than guess where the region ends."""
    module, target, stub = cascade
    target.write_text("# BEGIN REGISTRY-MANAGED MODELS\n[models.x]\nrouting=[]\n", encoding="utf-8")

    with pytest.raises(RuntimeError):
        module._save_tz_config(NEW_MODEL)
    assert stub.calls == 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))

# ---------------------------------------------------------------------------------------------
# P1 on #3704: "Preserve non-additive changes when saving TensorZero config". The first version of
# the splice persisted only NEW models, so stage 3's variant edits and deactivate's removals both
# reported success while changing nothing. These pin the three cases the reviewer named.
# ---------------------------------------------------------------------------------------------

IN_REGION_MODEL = """[models.chat_worker]
routing = ["p_old"]

[models.chat_worker.providers.p_old]
type = "openai"
model_name = "old-model"
"""

MARKED_WITH_WORKER = MARKED.replace(
    "[models.chat_generated]\nrouting = [\"local\"]\n",
    "[models.chat_generated]\nrouting = [\"local\"]\n\n" + IN_REGION_MODEL,
)


def test_updates_a_model_already_inside_the_region(cascade):
    module, target, _stub = cascade
    target.write_text(MARKED_WITH_WORKER, encoding="utf-8")
    desired = {"models": {"chat_worker": NEW_MODEL["models"]["chat_zai_glm52"]["providers"] and {
        "routing": ["p_new"],
        "providers": {"p_new": {"type": "openai", "model_name": "new-model"}},
    }}}

    module._save_tz_config(desired)

    text = target.read_text(encoding="utf-8")
    assert "p_new" in text and "new-model" in text, "the update must be written"
    assert "old-model" not in text, "the superseded block must not linger"
    assert text.count("[models.chat_worker]") == 1, "no duplicate block"


def test_removes_only_when_removal_is_explicit(cascade):
    module, target, _stub = cascade
    target.write_text(MARKED_WITH_WORKER, encoding="utf-8")

    # absence alone must NOT delete
    module._save_tz_config({"models": {}})
    assert "[models.chat_worker]" in target.read_text(encoding="utf-8")

    # an explicit removal does
    module._save_tz_config({"models": {}}, removed=["chat_worker"])
    assert "[models.chat_worker]" not in target.read_text(encoding="utf-8")


def test_refuses_to_edit_a_model_declared_outside_the_region(cascade):
    """Editing a static declaration from the cascade would break the contract the other way."""
    module, target, _stub = cascade
    target.write_text(MARKED, encoding="utf-8")

    with pytest.raises(RuntimeError) as excinfo:
        module._save_tz_config({"models": {"chat_static": {"routing": ["changed"]}}})

    assert "OUTSIDE the registry region" in str(excinfo.value)
    assert target.read_text(encoding="utf-8") == MARKED


def test_refuses_a_structural_edit_it_cannot_express(cascade):
    """stage 3 writes functions.*.variants; model-block surgery cannot, so say so loudly."""
    module, target, _stub = cascade
    target.write_text(MARKED, encoding="utf-8")

    with pytest.raises(RuntimeError) as excinfo:
        module._save_tz_config({"models": {}, "functions": {"coding_glm": {"variants": {"w": 1.0}}}})

    message = str(excinfo.value)
    assert "functions" in message and "tz_registry_sync" in message
    assert target.read_text(encoding="utf-8") == MARKED

