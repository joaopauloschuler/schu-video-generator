"""Load YAML and JSON that people write, refusing a key written twice in one mapping.

PyYAML and :mod:`json` keep the last value of a repeated key and drop the others silently. PyYAML
also lets plain Python errors out for some bad values; here they are ``yaml.YAMLError`` too.
"""

from __future__ import annotations

import json
from collections.abc import Hashable
from typing import Any

import yaml

_MERGE_TAG = "tag:yaml.org,2002:merge"
_VALUE_TAG = "tag:yaml.org,2002:value"
#: How many other keys of the JSON object an error names (JSON objects have no line numbers).
_NAMED_KEYS = 3
#: How much of a bad value an error quotes.
_QUOTED_CHARS = 40


class DuplicateKeyError(yaml.composer.ComposerError):
    """A key written twice in one YAML mapping; ``problem_mark`` is where the second one is."""

    def __str__(self) -> str:
        return str(self.problem)


class DuplicateJsonKeyError(ValueError):
    """A key written twice in one JSON object."""


class UniqueKeyLoader(yaml.SafeLoader):
    """``yaml.SafeLoader`` that raises :class:`DuplicateKeyError` for a repeated key. A key that
    overrides one merged in with ``<<`` is no repeat; a second ``<<`` is (PyYAML drops the first).
    A value or escape that cannot be read (``2025-02-30``) raises a ``yaml.YAMLError`` with its place."""

    def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
        try:
            return super().construct_object(node, deep=deep)
        except (ValueError, OverflowError, KeyError, AttributeError, IndexError):
            if not isinstance(node, yaml.ScalarNode):
                raise
            value = node.value if len(node.value) <= _QUOTED_CHARS else node.value[:_QUOTED_CHARS] + "..."
            problem = f"{value!r} is not a valid {node.tag.rsplit(':', 1)[-1]}; put it in quotes to keep it as text"
            raise yaml.constructor.ConstructorError(None, None, problem, node.start_mark) from None

    def scan_flow_scalar_non_spaces(self, double: bool, start_mark: yaml.Mark) -> list[str]:
        try:
            return super().scan_flow_scalar_non_spaces(double, start_mark)
        except (ValueError, OverflowError):  # \U above 10FFFF
            raise yaml.scanner.ScannerError(
                "while scanning a double-quoted scalar", start_mark, "found an escape that is not a character", self.get_mark()
            ) from None

    def compose_mapping_node(self, anchor: str | None) -> yaml.MappingNode:
        # Checked here, not in construct_mapping: by then the merged keys are mixed in.
        node = super().compose_mapping_node(anchor)
        first_nodes: dict[Any, yaml.ScalarNode] = {}
        for key_node, _ in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                continue
            if key_node.tag == _MERGE_TAG:
                key = _MERGE_TAG  # not "<<", which a quoted key may be
            elif key_node.tag == _VALUE_TAG:  # SafeLoader reads a plain `=` key as text but cannot construct its node
                key = key_node.value
            else:
                key = self.construct_object(key_node)
            if not isinstance(key, Hashable):  # SafeLoader refuses it when it builds the mapping
                continue
            if key in first_nodes:
                raise _duplicate(first_nodes[key], key_node)
            first_nodes[key] = key_node
        return node


def _duplicate(first: yaml.ScalarNode, second: yaml.ScalarNode) -> DuplicateKeyError:
    lines = [first.start_mark.line + 1, second.start_mark.line + 1]
    where = f"line {lines[0]}" if lines[0] == lines[1] else f"lines {lines[0]} and {lines[1]}"
    if first.value == second.value:
        what = f"key {first.value!r} is written twice"
    else:
        what = f"keys {first.value!r} and {second.value!r} are the same key, written twice"
    fix = "merge both with one <<: [*a, *b]" if second.tag == _MERGE_TAG else "keep one"
    return DuplicateKeyError(None, None, f"{what} in the same mapping ({where}); {fix}", second.start_mark)


def load_yaml(text: str) -> Any:
    """``yaml.safe_load`` that raises :class:`DuplicateKeyError` for a repeated key and another
    ``yaml.YAMLError`` for everything else it cannot read."""
    loader = UniqueKeyLoader(text)
    try:
        return loader.get_single_data()
    except RecursionError:
        raise yaml.constructor.ConstructorError(None, None, "nested too deeply", loader.get_mark()) from None
    finally:
        loader.dispose()


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            others = [repr(k) for k in dict(pairs) if k != key][:_NAMED_KEYS]
            beside = f" (the one with {', '.join(others)})" if others else ""
            raise DuplicateJsonKeyError(f"key {key!r} is written twice in the same object{beside}; keep one")
        out[key] = value
    return out


def load_json(text: str) -> Any:
    """``json.loads`` that raises :class:`DuplicateJsonKeyError` for a repeated key."""
    return json.loads(text, object_pairs_hook=_unique_object)
