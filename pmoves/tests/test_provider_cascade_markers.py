"""`provider_cascade` must never destroy the REGISTRY-MANAGED marker pair.

CONTEXT (measured 2026-12-31, before running `make provider-activate PROVIDER=zai`)
---------------------------------------------------------------------------------
`provider_cascade._save_tz_config()` persists TensorZero config with a whole-file
`toml.dump(config, handle)` — a re-serialisation from a parsed dict. TOML carries no comments, so
that write silently discards every comment and every marker in the target file.

The file it targets carries a lot of both:

    pmoves/tensorzero/config/tensorzero.toml
      2,048 lines   399 comment lines   2 marker lines
      # BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)
      # END   REGISTRY-MANAGED MODELS

Those markers are a contract with `pmoves/tools/tz_registry_sync.py`, which states the rule
plainly: "the static file owns everything outside the marker pair; the registry owns everything
inside". `provider_cascade.py` mentions `REGISTRY-MANAGED` exactly zero times — it does not know
the convention exists.

So activating a provider would have deleted 401 lines of comment-and-contract in one write, and
`tz_registry_sync.py` would then fail with "REGISTRY-MANAGED MODELS markers missing or malformed"
on its next run — a silent drift whose cause is two steps away from its symptom.

In practice the run cannot even reach that write today (`toml` is not importable, and
`_save_tz_config` raises first). That is luck, not safety: the obvious way to unblock the road is
`pip install toml`, and that would arm the destructive path.

These tests pin the guard instead of the luck.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / "tools" / "provider_cascade.py"


def _load():
    spec = importlib.util.spec_from_file_location("provider_cascade_under_test", MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class _RecordingToml:
    """Stand-in for the `toml` module: records whether dump() was reached."""

    def __init__(self):
        self.calls = 0

    def dump(self, config, handle):  # noqa: D401 - minimal stub
        self.calls += 1
        for name in config.get("models", {}):
            handle.write(f"[models.{name}]\n")


MARKED = """# static header comment — must survive
[models.chat_static]
routing = ["cloud"]

# BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)
[models.chat_generated]
routing = ["local"]
# END REGISTRY-MANAGED MODELS
"""

UNMARKED = """[models.chat_static]
routing = ["cloud"]
"""


@pytest.fixture()
def cascade(tmp_path, monkeypatch):
    module = _load()
    target = tmp_path / "tensorzero.toml"
    stub = _RecordingToml()
    monkeypatch.setattr(module, "TZ_CONFIG", target)
    monkeypatch.setattr(module, "toml", stub)
    return module, target, stub


@pytest.mark.parametrize("content", [MARKED])
def test_refuses_to_rewrite_a_marker_carrying_config(cascade, content):
    module, target, stub = cascade
    target.write_text(content, encoding="utf-8")

    with pytest.raises(RuntimeError) as excinfo:
        module._save_tz_config({"models": {}})

    message = str(excinfo.value)
    assert "REGISTRY-MANAGED" in message, "the error must name the convention it is protecting"
    assert "tz_registry_sync" in message, "the error must name the tool that owns that region"
    assert stub.calls == 0, "dump() must not be reached at all"
    assert target.read_text(encoding="utf-8") == content, "the file must be byte-identical afterwards"


def test_still_writes_a_config_without_markers(cascade):
    module, target, stub = cascade
    target.write_text(UNMARKED, encoding="utf-8")

    module._save_tz_config({"models": {"chat_static": {"routing": ["cloud"]}}})

    assert stub.calls == 1, "an unmarked config must still be writable"
    assert "chat_static" in target.read_text(encoding="utf-8")


def test_refuses_when_markers_are_malformed(cascade):
    """A BEGIN without an END is still a marker-carrying file — refuse, do not guess."""
    module, target, stub = cascade
    target.write_text("# BEGIN REGISTRY-MANAGED MODELS\n[models.x]\nrouting=[]\n", encoding="utf-8")

    with pytest.raises(RuntimeError):
        module._save_tz_config({"models": {}})
    assert stub.calls == 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
