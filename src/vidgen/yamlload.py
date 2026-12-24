"""Load YAML and JSON that people write, refusing a key written twice in one mapping.

PyYAML and :mod:`json` keep the last value of a repeated key and drop the others silently. PyYAML
also lets plain Python errors out for some bad values; here they are ``yaml.YAMLError`` too.
YAML 1.1 reads an unquoted ``10:30`` as 630 and ``02134`` as 1116: such numbers keep their ``source`` text.
"""

from __future__ import annotations

import json
from collections.abc import Hashable
from typing import Annotated, Any

import yaml
from pydantic import BeforeValidator

_MERGE_TAG = "tag:yaml.org,2002:merge"
_VALUE_TAG = "tag:yaml.org,2002:value"
_INT_TAG = "tag:yaml.org,2002:int"
_FLOAT_TAG = "tag:yaml.org,2002:float"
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


class ChangedInt(int):
    """An integer YAML 1.1 read as another number than its ``source`` text shows (``10:30``, ``02134``)."""

    source: str

    def __new__(cls, value: int, source: str = "") -> ChangedInt:
        number = super().__new__(cls, value)
        number.source = source
        return number


class ChangedFloat(float):
    """:class:`ChangedInt` for a number with a fraction (``1:30.5`` is 90.5)."""

    source: str

    def __new__(cls, value: float, source: str = "") -> ChangedFloat:
        number = super().__new__(cls, value)
        number.source = source
        return number


def changed_number_message(value: Any) -> str | None:
    """``10:30 is read as the number 630; put it in quotes`` for a number YAML changed, else ``None``."""
    if not isinstance(value, (ChangedInt, ChangedFloat)):
        return None
    return f"{value.source} is read as the number {value}; put it in quotes"


def refuse_changed_number(value: Any, where: str = "") -> None:
    """Raise a ``ValueError`` that says to quote ``value`` when it is a number YAML changed (an
    unquoted ``10:30`` or ``02134``); ``where`` names the item of a list (``rows[0][1]``). Call it in
    a ``mode="before"`` validator of a field drawn as written: later the value is a plain number.
    A field that takes only a number uses :func:`unchanged_number`."""
    message = changed_number_message(value)
    if message is not None:
        raise ValueError(f"{where}: {message}" if where else message)


def unchanged_number(value: Any, *, whole: bool = False) -> Any:
    """``value``, given for a field that takes only a number. A number YAML changed raises a
    ``ValueError`` that says to write the number: in quotes ``1:45`` is no number either.
    ``whole``: the field takes whole numbers, so the message has no example with a fraction."""
    if not isinstance(value, (ChangedInt, ChangedFloat)):
        return value
    if ":" in value.source:
        other = "the number you mean in one unit" + ("" if whole else f" (such as {round(value / 60, 2):.15g})")
    else:
        other = "the number without the leading zero"
    raise ValueError(f"{value.source} is read as the number {value}; write {value}, or {other}")


#: A number of a chart: a ``float`` that refuses a number YAML changed (:func:`unchanged_number`).
UnchangedFloat = Annotated[float, BeforeValidator(unchanged_number)]


class UniqueKeyLoader(yaml.SafeLoader):
    """``yaml.SafeLoader`` that raises :class:`DuplicateKeyError` for a repeated key. A key that
    overrides one merged in with ``<<`` is no repeat; a second ``<<`` is (PyYAML drops the first).
    A value or escape that cannot be read (``2025-02-30``) raises a ``yaml.YAMLError`` with its place.
    A number YAML changed is a :class:`ChangedInt` or :class:`ChangedFloat`."""

    def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
        try:
            return super().construct_object(node, deep=deep)
        except (ValueError, OverflowError, KeyError, AttributeError, IndexError):
            if not isinstance(node, yaml.ScalarNode):
                raise
            value = node.value if len(node.value) <= _QUOTED_CHARS else node.value[:_QUOTED_CHARS] + "..."
            problem = f"{value!r} is not a valid {node.tag.rsplit(':', 1)[-1]}; put it in quotes to keep it as text"
            raise yaml.constructor.ConstructorError(None, None, problem, node.start_mark) from None

    def construct_yaml_int(self, node: yaml.ScalarNode) -> int:
        number = super().construct_yaml_int(node)
        digits = node.value.replace("_", "").lstrip("+-")
        changed = ":" in digits or (digits.isdigit() and int(digits) != abs(number))
        return ChangedInt(number, node.value) if changed and self._is_plain_number(node) else number

    def construct_yaml_float(self, node: yaml.ScalarNode) -> float:
        number = super().construct_yaml_float(node)
        return ChangedFloat(number, node.value) if ":" in node.value and self._is_plain_number(node) else number

    def _is_plain_number(self, node: yaml.ScalarNode) -> bool:
        """Whether the text alone, without a ``!!int`` or ``!!float`` tag, loads as this number."""
        return self.resolve(yaml.ScalarNode, node.value, (True, False)) == node.tag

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


UniqueKeyLoader.add_constructor(_INT_TAG, UniqueKeyLoader.construct_yaml_int)
UniqueKeyLoader.add_constructor(_FLOAT_TAG, UniqueKeyLoader.construct_yaml_float)
yaml.SafeDumper.add_representer(ChangedInt, lambda dumper, number: dumper.represent_scalar(_INT_TAG, number.source))
yaml.SafeDumper.add_representer(ChangedFloat, lambda dumper, number: dumper.represent_scalar(_FLOAT_TAG, number.source))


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


def unshared_copy(value: Any) -> Any:
    """A copy of ``value`` (loaded YAML) in which a mapping or list that an alias (``*name``) repeats
    is a separate copy at every place; ``copy.deepcopy`` keeps it shared. An alias inside its own
    anchor stays recursive. Other values are returned as they are."""
    copies: dict[int, Any] = {}  # of the containers around the current one, by the original's id

    def copied(node: Any) -> Any:
        if not isinstance(node, (dict, list)):
            return node
        if id(node) in copies:
            return copies[id(node)]
        out: Any = {} if isinstance(node, dict) else []
        copies[id(node)] = out
        if isinstance(node, dict):
            for key, item in node.items():
                out[key] = copied(item)
        else:
            for item in node:
                out.append(copied(item))
        del copies[id(node)]
        return out

    return copied(value)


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
