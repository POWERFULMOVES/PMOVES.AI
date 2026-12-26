"""The tag-tolerant compose loader stays opt-in: no stock PyYAML loader is patched.

An earlier revision of ``tests/conftest.py`` registered ``!reset``/``!override``
constructors on ``yaml.SafeLoader`` and ``yaml.FullLoader`` at import time, so
every ``yaml.safe_load`` under pytest silently accepted Compose tags. That
masked a broken multi-constructor signature in ``test_port_conflicts.py`` which
only failed when the test was exercised outside pytest.

Semantics follow Docker's merge spec
(https://docs.docker.com/reference/compose-file/merge/): ``!reset`` clears the
attribute (the written value is ignored; ``!reset null`` / ``!reset []`` are
the recommended spellings) and ``!override`` replaces the attribute outright.
The loader parses ONE file; the authored value keeps ordinary YAML typing.

These guards fail if the global mutation comes back, if a tool re-introduces
it, or if the shared ``ComposeLoader`` stops reading the three tagged overlays.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

from pmoves.tests.compose_yaml import COMPOSE_TAGS, ComposeLoader, load_compose, load_compose_file

TESTS_DIR = Path(__file__).resolve().parent
PMOVES_DIR = TESTS_DIR.parent
TOOLS_DIR = PMOVES_DIR / "tools"
TAGGED_OVERLAYS = (
    "docker-compose.amd.yml",
    "docker-compose.amd-voice.yml",
    "docker-compose.hardened.yml",
)


def test_stock_safe_loader_does_not_know_compose_tags():
    for tag in COMPOSE_TAGS:
        assert tag not in yaml.SafeLoader.yaml_constructors, (
            f"{tag} is registered on yaml.SafeLoader -- something globally patched the stock loader"
        )
        assert tag not in yaml.FullLoader.yaml_constructors, (
            f"{tag} is registered on yaml.FullLoader -- something globally patched the stock loader"
        )


def test_stock_safe_load_still_refuses_compose_tags():
    with pytest.raises(yaml.YAMLError):
        yaml.safe_load("services:\n  x:\n    cap_drop: !override [\"ALL\"]\n")


def test_shared_loader_parses_every_tagged_overlay():
    for name in TAGGED_OVERLAYS:
        path = PMOVES_DIR / name
        assert path.is_file(), f"{name} missing from the compose scope"
        data = load_compose_file(path)
        assert isinstance(data, dict) and data.get("services"), name


def test_tagged_values_keep_the_authored_yaml_typing():
    """`!reset null` is null per the Docker docs, not the string "null"."""
    data = load_compose(
        "services:\n"
        "  x:\n"
        "    cap_drop: !override [\"ALL\"]\n"
        "    devices: !reset []\n"
        "    limits: !override {cpus: 1}\n"
        "    runtime: !reset null\n"
        "    retries: !reset 3\n"
        "    label: !override 'null'\n"
    )
    svc = data["services"]["x"]
    assert svc["cap_drop"] == ["ALL"]
    assert svc["devices"] == []
    assert svc["limits"] == {"cpus": 1}
    assert svc["runtime"] is None
    assert svc["retries"] == 3
    assert svc["label"] == "null"  # quoted stays a string


def test_compose_loader_stays_a_safe_loader():
    """No python-object constructors leak in: this is a SafeLoader subclass."""
    assert issubclass(ComposeLoader, yaml.SafeLoader)
    assert not [k for k in ComposeLoader.yaml_constructors if "python" in str(k)]


def test_compose_loader_registers_on_the_subclass_only():
    for tag in COMPOSE_TAGS:
        assert tag in ComposeLoader.yaml_constructors
        assert tag not in yaml.SafeLoader.yaml_constructors


_STOCK_LOADER_NAMES = ("SafeLoader", "FullLoader", "Loader", "UnsafeLoader")


def _stock_loader_patches(root: Path) -> list[str]:
    """AST scan for `yaml.<StockLoader>.add_(multi_)?constructor(...)` calls."""
    offenders = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path == Path(__file__).resolve():
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):  # pragma: no cover - broken file fails elsewhere
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in ("add_constructor", "add_multi_constructor"):
                continue
            target = ast.unparse(node.func.value)
            if any(target.endswith(f".{name}") for name in _STOCK_LOADER_NAMES):
                offenders.append(f"{path.relative_to(root.parent)}:{node.lineno}: {ast.unparse(node)}")
    return offenders


def test_no_test_module_registers_constructors_on_stock_loaders():
    """Static half of the guard: an AST scan of every test module."""
    offenders = _stock_loader_patches(TESTS_DIR)
    assert not offenders, "stock PyYAML loader patched in a test module:\n  " + "\n  ".join(offenders)


def test_no_tool_registers_constructors_on_stock_loaders():
    """The three validate_* tools must use a subclass (tools/compose_yaml_tags.py),
    not a process-global add_constructor on yaml.SafeLoader."""
    offenders = _stock_loader_patches(TOOLS_DIR)
    assert not offenders, (
        "stock PyYAML loader patched in pmoves/tools -- use tools/compose_yaml_tags.py:\n  "
        + "\n  ".join(offenders)
    )
