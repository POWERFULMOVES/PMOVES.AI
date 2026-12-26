#!/usr/bin/env python3
"""Tag-tolerant YAML loader for Docker Compose files.

Docker Compose defines two local YAML tags for merge behaviour
(https://docs.docker.com/reference/compose-file/merge/):

* ``!reset <value>`` -- the provided value is ignored; the target attribute is
  cleared (set to its type's default value or null). ``!reset null`` and
  ``!reset []`` are the recommended spellings so the intent reads clearly.
* ``!override <value>`` -- the attribute is fully replaced, bypassing the
  usual merge rules (lists would otherwise append, mappings recurse).

Neither tag is YAML 1.1, so ``yaml.safe_load`` raises ConstructorError on a
file that uses them (in the house compose scope that is
``docker-compose.amd.yml`` and ``docker-compose.amd-voice.yml`` with ``!reset``
and ``docker-compose.hardened.yml`` with ``!override``).

This loader parses ONE file; it does not compute the merge. What a consumer
sees for a tagged node is the value authored in the file, typed exactly as
the same value would be typed without the tag: ``!reset null`` is ``None``,
``!override ["ALL"]`` is a list, ``!reset 3`` is ``int(3)``. The tag records
merge intent (clear vs replace); the value is still ordinary YAML.

Registration is on this ``yaml.SafeLoader`` SUBCLASS only. Never mutate
``yaml.SafeLoader`` / ``yaml.FullLoader``: a global ``add_constructor`` changes
what every unrelated ``yaml.safe_load`` in the process accepts. That is not
hypothetical — an earlier revision of the test conftest patched the stock
loaders at import time and masked a broken loader inside the suite.

Security: this derives from SafeLoader, so the ``!!python/*`` constructors are
absent and those tags are still refused (there are no Python-object
constructors in ``ComposeLoader.yaml_constructors``; only the two Compose
local tags are added below).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

#: The local tags Docker Compose uses for merge overrides.
COMPOSE_TAGS = ("!reset", "!override")


class ComposeLoader(yaml.SafeLoader):
    """SafeLoader that understands Compose's ``!reset`` / ``!override`` tags.

    The tag constructors are registered on this subclass only, so the stock
    ``yaml.SafeLoader`` / ``yaml.FullLoader`` keep refusing the tags.
    """


def _resolve_scalar(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> Any:
    """Type a tagged scalar the way YAML would type the same plain scalar.

    ``!reset null`` is a null value (Docker's recommended spelling for a
    cleared attribute), not the string ``"null"``. Quoted/block scalars stay
    strings, matching PyYAML's own implicit-resolution rules.
    """
    if node.style in ('"', "'", "|", ">"):
        tag = "tag:yaml.org,2002:str"
    else:
        tag = loader.resolve(yaml.ScalarNode, node.value, (True, False))
    typed = yaml.ScalarNode(tag, node.value, node.start_mark, node.end_mark, style=node.style)
    return loader.construct_object(typed, deep=True)


def _construct_compose_tag(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
    """Exact-tag constructor: rebuild the authored value, keeping its shape.

    ``add_constructor`` passes ``(loader, node)`` -- not the
    ``(loader, tag_suffix, node)`` shape ``add_multi_constructor`` uses.
    """
    if isinstance(node, yaml.ScalarNode):
        return _resolve_scalar(loader, node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


for _tag in COMPOSE_TAGS:
    ComposeLoader.add_constructor(_tag, _construct_compose_tag)


def load(stream: Any) -> Any:
    """Parse one YAML document (text or stream) with the tag-tolerant loader."""
    return yaml.load(stream, Loader=ComposeLoader)  # noqa: S506 - ComposeLoader derives from SafeLoader


def load_file(path: Path | str) -> Any:
    """Parse a Compose file from disk (UTF-8)."""
    return load(Path(path).read_text(encoding="utf-8"))
