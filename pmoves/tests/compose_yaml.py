"""Shared, non-mutating YAML loader for Docker Compose files in tests.

Docker Compose defines two local YAML tags for merge behaviour
(https://docs.docker.com/reference/compose-file/merge/): `!reset <value>`
clears the target attribute (the written value is ignored; ``!reset null`` and
``!reset []`` are Docker's recommended spellings) and `!override <value>`
replaces the attribute outright, bypassing the normal merge rules. Neither tag
is YAML 1.1, so ``yaml.safe_load`` raises ConstructorError on a file that uses
them -- in this repo ``docker-compose.amd.yml`` / ``docker-compose.amd-voice.yml``
(``!reset``) and ``docker-compose.hardened.yml`` (``!override``).

The implementation lives in ``pmoves/tools/compose_yaml_tags.py`` so tools and
tests parse compose files with exactly the same rules. The tag constructors are
registered on a ``yaml.SafeLoader`` SUBCLASS only: ``yaml.SafeLoader`` and
``yaml.FullLoader`` stay as PyYAML ships them. An earlier revision of
``tests/conftest.py`` patched the stock loaders at import time, so every
``yaml.safe_load`` under pytest silently accepted Compose tags -- and that hid a
loader bug in ``test_port_conflicts.py`` which only failed outside pytest.

Use it explicitly for compose documents::

    from pmoves.tests.compose_yaml import load_compose, load_compose_file

    data = load_compose_file(PMOVES_DIR / "docker-compose.hardened.yml")
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pmoves.tools.compose_yaml_tags import COMPOSE_TAGS, ComposeLoader
from pmoves.tools.compose_yaml_tags import load as _load
from pmoves.tools.compose_yaml_tags import load_file as _load_file

__all__ = [
    "COMPOSE_TAGS",
    "ComposeLoader",
    "load_compose",
    "load_compose_file",
]


def load_compose(text: str) -> Any:
    """Parse compose YAML text with the tag-tolerant safe loader."""
    return _load(text)


def load_compose_file(path: Path | str) -> Any:
    """Parse a compose file from disk (UTF-8) with the tag-tolerant loader."""
    return _load_file(path)
