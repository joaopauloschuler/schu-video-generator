"""Value edits of a score's text that keep everything else as written: a control
changes one value in place, found with :func:`yaml.compose`'s node marks, so the comments, the
layout and every other line stay as they were.

An edit is ``{"op": ..., "path": ...}`` with ``path`` as a score problem's ``where``
(``tempo``, ``tracks.bass.volume``, ``sections[2].bars``):

- ``set`` ``value``: replace the value (written in flow style; a quoted string keeps its quotes),
  or add the key (and any missing parents) next to its siblings;
- ``delete``: remove a mapping's key or a list's item (with the comment lines just above it);
- ``insert`` ``index`` ``value``: put an item into a list at ``index`` (its length: at the end);
- ``rename`` ``to``: rename a mapping's key;
- ``unset`` ``keep``?: remove a mapping's key (nothing when it is not there) and the mappings
  it leaves empty, up to the first ``keep`` parts of the path (default 2: ``tracks.bass`` stays);
  a mapping at that depth left empty is written ``{}`` (a reset to the default, Step 195).

A value shared with ``&name`` / ``*name`` changes only where it is edited: :func:`_detach` first
gives the other places their own ``&name``. :func:`apply_edits` compares the data before and after
each edit and refuses one that would change anything else.
"""

from __future__ import annotations

import copy
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

import yaml

from vidgen.errors import VidgenError
from vidgen.yamlload import load_yaml

_PART = re.compile(r"([^.\[\]]+)|\[(\d+)\]")
_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_#()+]*( [A-Za-z][a-z]*)?")
_FLOW_UNSAFE =re.compile(r"[,\[\]{}#&*!|>'\"%@`]|: |^[-?:]\s|^\s|\s$|^$")


def parse_path(path: str) -> list[str | int]:
    """``tracks.bass.steps`` → ``["tracks", "bass", "steps"]``; ``sections[2].bars`` →
    ``["sections", 2, "bars"]``."""
    parts: list[str | int] = []
    pos = 0
    for m in _PART.finditer(path):
        if m.start() != pos and path[pos:m.start()] != ".":
            raise VidgenError(f"edit: cannot read the path {path!r}")
        parts.append(m[1] if m[1] is not None else int(m[2]))
        pos = m.end()
    if not parts or pos != len(path):
        raise VidgenError(f"edit: cannot read the path {path!r}")
    return parts


def flow(value: Any) -> str:
    """``value`` as YAML in flow style (one line)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise VidgenError(f"edit: {value!r} is not a number a score can hold")
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        digits = repr(value)
        return digits if "." in digits else digits.replace("e", ".0e")  # YAML reads 1e-05 as text
    if isinstance(value, str):
        return _plain_or_quoted(value)
    if isinstance(value, Mapping):
        return "{" + ", ".join(f"{flow(str(k))}: {flow(v)}" for k, v in value.items()) + "}"
    if isinstance(value, Sequence):
        return "[" + ", ".join(flow(v) for v in value) + "]"
    raise VidgenError(f"edit: cannot write a {type(value).__name__} in a score")


def _plain_or_quoted(text: str) -> str:
    """A name (``kick``, ``fm_pluck``, ``Gm7``) or a key (``G minor``) plain, anything else
    (steps, progressions) in double quotes, as the templates write them."""
    if _PLAIN.fullmatch(text) and not _FLOW_UNSAFE.search(text):
        try:
            if yaml.safe_load(f"[{text}]") == [text]:
                return text
        except yaml.YAMLError:
            pass
    return json.dumps(text, ensure_ascii=False)


def _scalar_text(value: Any, node: yaml.Node) -> str:
    """``value`` to replace the scalar ``node``: a string keeps the node's quotes."""
    if isinstance(value, str) and isinstance(node, yaml.ScalarNode) and node.style in ('"', "'"):
        if node.style == "'":
            return "'" + value.replace("'", "''") + "'"
        return json.dumps(value, ensure_ascii=False)
    return flow(value)


# ----- finding nodes ----------------------------------------------------------------------------


class _MarkLoader(yaml.SafeLoader):
    """Composes an alias (``*name``) as a copy of its node with the alias's own marks, ``anchor``
    (the name) and ``definition`` (the node), and ends a block scalar at its last line's text."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text
        self.aliases: list[Any] = []

    def compose_node(self, parent: yaml.Node | None, index: Any) -> yaml.Node:
        event = self.peek_event()
        node = super().compose_node(parent, index)
        if isinstance(event, yaml.AliasEvent):
            if node.end_mark is None:  # still being read
                raise VidgenError(f"edit: *{event.anchor} is inside its own &{event.anchor}; edit the score's text instead")
            alias: Any = copy.copy(node)
            if isinstance(node, yaml.CollectionNode):
                alias.value = list(node.value)  # constructing a mapping with << changes its list
            alias.start_mark, alias.end_mark = event.start_mark, event.end_mark
            alias.anchor, alias.definition = event.anchor, node
            self.aliases.append(alias)
            return alias
        if isinstance(node, yaml.ScalarNode) and node.style in ("|", ">"):
            start, end = node.start_mark.index, node.end_mark.index
            written = self.text[start:end]
            kept_blank_lines = node.value.endswith("\n\n")
            node.end_mark = copy.copy(node.end_mark)
            node.end_mark.index = start + len(written.removesuffix("\n") if kept_blank_lines else written.rstrip())
        return node


def _compose_with_aliases(text: str) -> tuple[yaml.MappingNode, list[Any]]:
    try:
        loader = _MarkLoader(text)
        node = loader.get_single_node()  # nodes only, never objects
    except yaml.YAMLError as exc:
        raise VidgenError(f"edit: the score is not valid YAML ({exc})") from None
    if not isinstance(node, yaml.MappingNode):
        raise VidgenError("edit: the score is not a mapping of settings")
    return node, loader.aliases


def _compose(text: str) -> yaml.MappingNode:
    return _compose_with_aliases(text)[0]


def _is_alias(node: yaml.Node) -> bool:
    return hasattr(node, "definition")


def _entry(node: yaml.MappingNode, key: str) -> tuple[yaml.Node, yaml.Node] | None:
    return next(((k, v) for k, v in node.value if isinstance(k, yaml.ScalarNode) and k.value == key), None)


def _child(node: yaml.Node, part: str | int, path: str) -> yaml.Node | None:
    if isinstance(part, str):
        if not isinstance(node, yaml.MappingNode):
            raise VidgenError(f"edit: {path}: {part!r} is not in a mapping")
        found = _entry(node, part)
        return found[1] if found else None
    if not isinstance(node, yaml.SequenceNode):
        raise VidgenError(f"edit: {path}: [{part}] is not in a list")
    return node.value[part] if part < len(node.value) else None


def _walk(root: yaml.Node, parts: list[str | int], path: str) -> list[yaml.Node]:
    """The nodes along ``parts`` from ``root`` (shorter than ``parts`` + 1 when one is missing)."""
    nodes = [root]
    for part in parts:
        child = _child(nodes[-1], part, path)
        if child is None:
            break
        nodes.append(child)
    return nodes


def _content_end(node: yaml.Node) -> int:
    """Where the node's own text ends (a block collection's end mark is after the comments and
    blank lines that follow it; this is the end of its last value)."""
    return _item_end(node, len(node.value) - 1) if _is_block(node) and node.value else node.end_mark.index


def _item_end(parent: yaml.CollectionNode, index: int) -> int:
    """Where the text of ``parent``'s item ``index`` ends (0 for index -1: no item)."""
    if index < 0:
        return 0
    item = parent.value[index]
    return _content_end(item[1] if isinstance(item, tuple) else item)


def _is_block(node: yaml.Node) -> bool:
    return isinstance(node, yaml.CollectionNode) and node.flow_style is not True and not _is_alias(node)


def _line_start(text: str, at: int) -> int:
    return text.rfind("\n", 0, at) + 1


def _line_end(text: str, at: int) -> int:
    """The index just past the newline of the line holding ``at`` (or the text's end)."""
    found = text.find("\n", at)
    return len(text) if found < 0 else found + 1


def _dash(text: str, start: int) -> int:
    """The index of the ``-`` of the block list item whose value starts at ``start`` (the value
    may be on a later line than its dash)."""
    line = _line_start(text, start)
    found = text.rfind("-", line, start)
    while found < 0 and line > 0:
        end, line = line - 1, _line_start(text, line - 1)
        above = text[line:end]
        dash = None if above.lstrip().startswith("#") else re.search(r"-(?=\s*(#.*)?$)", above)
        found = line + dash.start() if dash else -1
    return found


def _with_comments_above(text: str, start: int, after: int) -> int:
    """``start`` (a line's start) moved up over the comment-only lines just above it, down to the
    line that holds ``after`` (the end of the item before)."""
    while start > (_line_end(text, after) if after else 0):
        before = _line_start(text, start - 1)
        if not text[before:start].strip().startswith("#"):
            break
        start = before
    return start


def _ensure_newline(text: str) -> str:
    return text if text.endswith("\n") or not text else text + "\n"


# ----- the edits ----------------------------------------------------------------------------------


def apply_edits(text: str, ops: Sequence[Mapping[str, Any]]) -> str:
    """``text`` with ``ops`` applied one after the other (:class:`VidgenError` for a bad op, or one
    that would change more than the value it names)."""
    data: Any = None
    for op in ops:
        if not isinstance(op, Mapping):
            raise VidgenError("edit: each edit is a mapping like {op: set, path: tempo, value: 126}")
        kind, path = op.get("op"), op.get("path")
        if not isinstance(path, str):
            raise VidgenError(f"edit: {kind}: give the path of the value (e.g. tracks.bass.volume)")
        if kind not in ("set", "delete", "insert", "rename", "unset"):
            raise VidgenError(f"edit: unknown op {kind!r} (set, delete, insert, rename, unset)")
        if kind == "unset":
            unset = _unset_op(text, path, op.get("keep", 2))
            if unset is None:
                continue
            op, kind, path = unset, unset["op"], unset["path"]
        if data is None:
            data = _load(text)
        text = _detach(text, kind, path)
        if kind == "set":
            text = set_value(text, path, op.get("value"))
        elif kind == "delete":
            text = delete_value(text, path)
        elif kind == "insert":
            text = insert_item(text, path, op.get("index"), op.get("value"))
        else:
            text = rename_key(text, path, op.get("to"))
        try:
            expected, data = _edited_data(data, parse_path(path), op), _load(text)
            as_named = _same(expected, data)
        except (VidgenError, LookupError, TypeError):
            as_named = False
        if not as_named:
            raise VidgenError(f"edit: {kind} {path}: this would change other values too; edit the score's text instead")
    return text


def _load(text: str) -> Any:
    try:
        return load_yaml(text)
    except yaml.YAMLError as exc:
        raise VidgenError(f"edit: the score is not valid YAML ({exc})") from None


def _edited_data(data: Any, parts: Sequence[str | int], op: Mapping[str, Any]) -> Any:
    """What ``op`` at ``parts`` makes of ``data``, which stays as it is."""
    if not parts:
        value = json.loads(json.dumps(op.get("value")))  # text keys and lists, as flow() writes them
        return [*data[: op["index"]], value, *data[op["index"] :]] if op["op"] == "insert" else value
    key, rest = parts[0], parts[1:]
    if isinstance(key, str) and key not in data:
        try:
            read = load_yaml(key)  # the path's "1" is the YAML key 1
            key = read if read in data else key
        except (yaml.YAMLError, TypeError):
            pass
    if op["op"] == "rename" and not rest:
        return {op["to"] if k == key else k: v for k, v in data.items()}
    edited = copy.copy(data)
    if op["op"] == "delete" and not rest:
        del edited[key]
    else:
        below = data.get(key, {}) if isinstance(data, dict) else data[key]
        edited[key] = _edited_data(below, rest, op)
    return edited


def _same(a: Any, b: Any) -> bool:
    """Equal data in the same order; ``true`` is not 1, and ``.nan`` equals itself."""
    if isinstance(a, dict) and isinstance(b, dict):
        return list(a) == list(b) and all(_same(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return isinstance(a, bool) == isinstance(b, bool) and (a == b or (a != a and b != b))


def _detach(text: str, kind: str, path: str) -> str:
    """``text`` with the same data in which no ``*name`` depends on what the edit changes: an alias
    around the edited place is written out, and the first alias left of a ``&name`` that is
    changed or removed becomes its definition."""
    if "*" not in text:
        return text
    parts = parse_path(path)
    root, aliases = _compose_with_aliases(text)
    changed, removed = _walk(root, parts, path), range(0)
    if len(changed) > len(parts) and kind != "insert":
        first = last = changed.pop()
        if kind != "set" and isinstance(parts[-1], str):
            first = _entry(changed[-1], parts[-1])[0]
            last = first if kind == "rename" else last
        removed = range(first.start_mark.index, last.end_mark.index)
    around = next((node for node in changed if _is_alias(node)), None)
    if around is not None:
        written = _written_out(text, around)
        return _detach(text[: around.start_mark.index] + written + text[around.end_mark.index :], kind, path)
    splices: list[tuple[int, int, str]] = []
    for name in dict.fromkeys(alias.anchor for alias in aliases):
        uses = [alias for alias in aliases if alias.anchor == name]
        definition = uses[0].definition
        left = [alias for alias in uses if alias.start_mark.index not in removed]
        if not left or not (definition in changed or definition.start_mark.index in removed):
            continue
        splices.append((*_anchor_span(text, definition, name), ""))
        for alias in uses:
            if alias is left[0]:
                splices.append((alias.start_mark.index, alias.end_mark.index, f"&{name} {_written_out(text, alias)}"))
            elif alias not in left:  # goes with the edit; until then it must not name a later &name
                splices.append((alias.start_mark.index, alias.end_mark.index, "null"))
    for start, end, new in sorted(splices, reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _anchor_span(text: str, definition: yaml.Node, name: str) -> tuple[int, int]:
    """The place of ``&name`` with the spaces after it (before it, at the end of a line)."""
    start = text.index(f"&{name}", definition.start_mark.index)
    end = start + len(name) + 1
    while text[end : end + 1] in (" ", "\t"):
        end += 1
    if text[end : end + 1] in ("\n", ""):
        start = len(text[:start].rstrip(" \t"))
    return start, end


def _written_out(text: str, alias: Any) -> str:
    """The value of ``alias`` on one line: as its definition is written, if that is a plain
    ``{...}`` or ``[...]``."""
    node = alias.definition
    if isinstance(node, yaml.CollectionNode) and node.flow_style is True:
        written = text[_anchor_span(text, node, alias.anchor)[1] : node.end_mark.index]
        if not re.search(r"[\n&*]", written):
            return written
    return flow(yaml.constructor.SafeConstructor().construct_document(node))


def _unset_op(text: str, path: str, keep: Any) -> dict[str, Any] | None:
    """``unset`` as a ``set`` or ``delete``: remove the key at ``path`` (None when it is not there)
    and every parent mapping it leaves empty, keeping the first ``keep`` parts of the path; a kept
    mapping left empty becomes ``{}``."""
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 1:
        raise VidgenError(f"edit: unset {path}: keep is a whole number of path parts (at least 1)")
    parts = parse_path(path)
    if not isinstance(parts[-1], str):
        raise VidgenError(f"edit: unset {path}: name a key, not a list item")
    nodes = _walk(_compose(text), parts, path)
    if len(nodes) != len(parts) + 1:
        return None
    k = len(parts)
    # nodes[i] is the node at parts[:i]: the parent of parts[:k] is nodes[k - 1]
    while k - 1 > keep and isinstance(nodes[k - 1], yaml.MappingNode) and len(nodes[k - 1].value) == 1 and isinstance(parts[k - 2], str):
        k -= 1
    parent = nodes[k - 1]
    if isinstance(parent, yaml.MappingNode) and len(parent.value) == 1 and k - 1 >= 1:
        return {"op": "set", "path": _path_text(parts[: k - 1]), "value": {}}
    return {"op": "delete", "path": _path_text(parts[:k])}


def _path_text(parts: Sequence[str | int]) -> str:
    out = ""
    for part in parts:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else part)
    return out


def set_value(text: str, path: str, value: Any) -> str:
    """Replace the value at ``path`` or add it (with missing parent mappings) by its siblings."""
    parts = parse_path(path)
    root = _compose(text)
    nodes = _walk(root, parts, path)
    if len(nodes) == len(parts) + 1:
        node = nodes[-1]
        parent = nodes[-2]
        if not _is_block(node):
            start, end = node.start_mark.index, node.end_mark.index
            before = ""
            if start == end:  # an empty value: `key:`, `-` or, in `{key, other: 1}`, just `key`
                found = _entry(parent, str(parts[-1])) if isinstance(parent, yaml.MappingNode) else None
                before = ": " if found and ":" not in text[found[0].end_mark.index : start] else " "
            return text[:start] + before + _scalar_text(value, node) + text[end:]
        if not isinstance(parent, yaml.MappingNode):
            raise VidgenError(f"edit: {path}: cannot replace a block list item; edit its values")
        key = _entry(parent, str(parts[-1]))
        assert key is not None
        colon = text.index(":", key[0].end_mark.index) + 1
        return text[:colon] + " " + flow(value) + text[_content_end(node) :]
    missing = parts[len(nodes) - 1 :]
    if not isinstance(missing[0], str):
        raise VidgenError(f"edit: {path}: no item {missing[0]} in the list (insert it)")
    nested: Any = value
    for part in reversed(missing[1:]):
        if not isinstance(part, str):
            raise VidgenError(f"edit: {path}: cannot make a list item in a missing list")
        nested = {part: nested}
    return _add_key(text, nodes[-1], missing[0], nested, path)


def _add_key(text: str, mapping: yaml.Node, key: str, value: Any, path: str) -> str:
    if not isinstance(mapping, yaml.MappingNode):
        raise VidgenError(f"edit: {path}: the parent of {key!r} is not a mapping")
    if not _is_block(mapping):
        close = mapping.end_mark.index - 1
        if not mapping.value:
            return text[:close] + f"{flow(key)}: {flow(value)}" + text[close:]
        at = _content_end(mapping.value[-1][1])
        return text[:at] + f", {flow(key)}: {flow(value)}" + text[at:]
    if not mapping.value:
        raise VidgenError(f"edit: {path}: cannot add to an empty block mapping")
    indent = mapping.value[0][0].start_mark.column
    at = _line_end(text, _content_end(mapping.value[-1][1]))
    if at == len(text):
        text = _ensure_newline(text)
        at = len(text)
    return text[:at] + _block_entry(key, value, indent) + text[at:]


def _block_entry(key: str, value: Any, indent: int) -> str:
    """``key: value`` as lines at ``indent``: a mapping of two or more values one key a line."""
    pad = " " * indent
    if isinstance(value, Mapping) and len(value) > 1:
        lines = [f"{pad}{flow(key)}:"] + [f"{pad}  {flow(str(k))}: {flow(v)}" for k, v in value.items()]
        return "\n".join(lines) + "\n"
    return f"{pad}{flow(key)}: {flow(value)}\n"


def delete_value(text: str, path: str) -> str:
    """Remove the key or list item at ``path``."""
    parts = parse_path(path)
    root = _compose(text)
    nodes = _walk(root, parts, path)
    if len(nodes) != len(parts) + 1:
        raise VidgenError(f"edit: {path}: nothing there to delete")
    parent, last = nodes[-2], parts[-1]
    if isinstance(parent, yaml.MappingNode):
        found = _entry(parent, str(last))
        assert found is not None
        start, end = found[0].start_mark.index, _content_end(found[1])
        items = [k for k, _ in parent.value]
        index = items.index(found[0])
    else:
        assert isinstance(parent, yaml.SequenceNode) and isinstance(last, int)
        node = parent.value[last]
        start, end, index = node.start_mark.index, _content_end(node), last
        if _is_block(parent):
            start = _dash(text, start)
    count = len(parent.value)
    if _is_block(parent):
        line = _line_start(text, start)
        if text[line:start].strip():
            raise VidgenError(f"edit: {path}: cannot delete a value that shares its line with another")
        if count == 1:
            raise VidgenError(f"edit: {path}: the last value of a block; delete or replace its parent instead")
        return text[: _with_comments_above(text, line, _item_end(parent, index - 1))] + text[_line_end(text, end) :]
    if index + 1 < count:  # up to the next item
        nxt = parent.value[index + 1]
        nxt_start = (nxt[0] if isinstance(nxt, tuple) else nxt).start_mark.index
        return text[:start] + text[nxt_start:]
    if index > 0:  # from the end of the item before
        return text[: _item_end(parent, index - 1)] + text[end:]
    return text[:start] + text[end:]


def insert_item(text: str, path: str, index: Any, value: Any) -> str:
    """Insert ``value`` into the list at ``path`` before item ``index`` (its length: append)."""
    parts = parse_path(path)
    nodes = _walk(_compose(text), parts, path)
    if len(nodes) != len(parts) + 1 or not isinstance(nodes[-1], yaml.SequenceNode):
        raise VidgenError(f"edit: {path}: not a list")
    seq = nodes[-1]
    count = len(seq.value)
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= count:
        raise VidgenError(f"edit: {path}: the index is a whole number from 0 to {count}")
    if not _is_block(seq):
        if count == 0:
            at = seq.end_mark.index - 1
            return text[:at] + flow(value) + text[at:]
        if index < count:
            at = seq.value[index].start_mark.index
            return text[:at] + flow(value) + ", " + text[at:]
        at = _content_end(seq.value[-1])
        return text[:at] + ", " + flow(value) + text[at:]
    dash = _dash(text, seq.value[0].start_mark.index)
    pad = " " * (dash - _line_start(text, dash))
    line = f"{pad}- {flow(value)}\n"
    if index < count:
        item = _line_start(text, _dash(text, seq.value[index].start_mark.index))
        at = _with_comments_above(text, item, _item_end(seq, index - 1))
    else:
        at = _line_end(text, _content_end(seq.value[-1]))
        if at == len(text):
            text = _ensure_newline(text)
            at = len(text)
    return text[:at] + line + text[at:]


def rename_key(text: str, path: str, to: Any) -> str:
    """Rename the mapping key at ``path`` to ``to`` (its value and comments stay)."""
    if not isinstance(to, str) or not to:
        raise VidgenError(f"edit: {path}: give the new name (to)")
    parts = parse_path(path)
    nodes = _walk(_compose(text), parts, path)
    if len(nodes) != len(parts) + 1 or not isinstance(nodes[-2], yaml.MappingNode) or not isinstance(parts[-1], str):
        raise VidgenError(f"edit: {path}: no such key to rename")
    if _entry(nodes[-2], to) is not None:
        raise VidgenError(f"edit: {path}: {to!r} is already there")
    key = _entry(nodes[-2], parts[-1])
    assert key is not None
    return text[: key[0].start_mark.index] + flow(to) + text[key[0].end_mark.index :]
