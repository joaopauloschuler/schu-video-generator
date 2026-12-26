"""The line of the config file a problem is written on, and the id of its scene.

A problem's location counts in the config as merged (variant, ``cut``, ``cold_open``, sets, pauses), not as
written, so a path such as ``scenes[2].beats[3]`` is not followed blindly: :class:`ConfigLines` finds the scene by
its id and the beat by its text, and follows the rest of the path in the file and in the merged data together.
Where they part, the value is written elsewhere, and the line is the beat's, the scene's or none:
a wrong line is worse than no line. The files are read only when there is a problem to locate.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from vidgen.delivery import COLD_OPEN_ID
from vidgen.errors import Problem, VidgenError
from vidgen.includes import project_relative
from vidgen.sections import section_location
from vidgen.variables import Variables, filled_nodes
from vidgen.yamlload import MERGE_TAG, UniqueKeyLoader, compose_yaml

_SCENE = re.compile(r"scenes\[(\d+)\]")
_BEAT = re.compile(r"\.beats\[(\d+)\]")
_ITEM = re.compile(r"\[(\d+)\]")
#: Lists whose items are found by id or text: the merged list may differ from the written one.
_MATCHED_LISTS = ("scenes", "beats")


@dataclass(frozen=True)
class _Place:
    """A value in a config file: its ``node``, and where in the file's ``text`` its key (a list
    item: the item) starts, ``None`` for the whole file; ``file`` as in :class:`Problem`."""

    file: str | None
    text: str
    node: yaml.Node
    start: int | None = None

    def at(self, node: yaml.Node, start: yaml.Node) -> _Place:
        return _Place(self.file, self.text, node, start.start_mark.index)

    @property
    def line(self) -> int | None:
        # Not `start_mark.line`: PyYAML also counts U+0085 and U+2028, which editors do not.
        return None if self.start is None else self.text.count("\n", 0, self.start) + 1


def _entries(node: yaml.Node) -> dict[str, tuple[yaml.Node, yaml.Node]]:
    """The key and value nodes of a mapping by key, those merged in with ``<<`` included; empty for another node."""
    own: dict[str, tuple[yaml.Node, yaml.Node]] = {}
    merged: dict[str, tuple[yaml.Node, yaml.Node]] = {}
    for key, value in node.value if isinstance(node, yaml.MappingNode) else ():
        if key.tag == MERGE_TAG:
            for part in value.value if isinstance(value, yaml.SequenceNode) else [value]:
                merged = {**_entries(part), **merged}
        elif isinstance(key, yaml.ScalarNode):
            own[key.value] = (key, value)
    return {**merged, **own}


def _child(places: Sequence[_Place], key: str) -> list[_Place]:
    """The value of ``key`` in mappings merged like :func:`vidgen.project.deep_merge` does, the first winning:
    the places its own keys may be written in."""
    found: list[_Place] = []
    for place in places:
        if key not in (entries := _entries(place.node)):
            continue
        key_node, node = entries[key]
        if not found or isinstance(node, yaml.MappingNode):
            found.append(place.at(node, key_node))
        if not isinstance(node, yaml.MappingNode):
            break
    return found


def _loaded(node: yaml.Node) -> Any:
    """The value of a node."""
    return node.value if node.tag == "tag:yaml.org,2002:str" else UniqueKeyLoader("").construct_object(node, deep=True)


def _is_written(node: yaml.Node, value: Any) -> bool:
    """Whether the merged ``value`` has everything written in ``node`` (a merge may have added keys)."""
    if isinstance(node, yaml.MappingNode):
        entries = _entries(node)
        names = {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}
        return isinstance(value, Mapping) and bool(entries) == bool(names) and all(
            key in names and _is_written(item, names[key]) for key, (_, item) in entries.items())
    if isinstance(node, yaml.SequenceNode):
        return isinstance(value, list) and len(node.value) == len(value) and all(map(_is_written, node.value, value))
    loaded = _loaded(node)
    return isinstance(loaded, bool) == isinstance(value, bool) and loaded == value


def _leading_keys(names: Iterable[str], path: str) -> list[str]:
    """The ``names`` that ``path`` may start with; two when a key holds a dot (``e`` and ``e.g``)."""
    return sorted(name for name in names if path == name or path.startswith((f"{name}.", f"{name}[")))


#: For :func:`_deepest`: the path is where the value is written (an :class:`~vidgen.includes.Origin`), nothing to compare.
_KNOWN = object()


def _deepest(places: Sequence[_Place], path: str, certain: _Place | None = None, value: Any = _KNOWN, merged: str = "") -> _Place | None:
    """The value at ``path`` below ``places``, or the last mapping or list on the way when the next
    key is not written. ``merged`` is the same path in the merged ``value`` (list indices may differ);
    ``certain`` is returned when what is written there is not that value."""
    key = ""
    while path:
        here = places[0]
        path, merged = path.removeprefix("."), merged.removeprefix(".")
        if isinstance(here.node, yaml.MappingNode):
            written = _leading_keys({name for place in places for name in _entries(place.node)}, path)
            known = written
            if value is not _KNOWN:
                if not isinstance(value, Mapping):
                    return certain
                known = _leading_keys(map(str, value), merged)
            if known and not written:
                return certain
            if len(written) != 1 or known != written:
                return here
            key = written[0]
            places, path, merged = _child(places, key), path[len(key):], merged[len(key):]
            if value is not _KNOWN:
                value = next(item for name, item in value.items() if str(name) == key)
        elif isinstance(here.node, yaml.SequenceNode) and (item := _ITEM.match(path)):
            items, index = here.node.value, int(item[1])
            if value is not _KNOWN:
                merged_item = _ITEM.match(merged)
                if int(merged_item[1]) >= len(value):   # a missing item, e.g. the second of `[1]`
                    return here if _is_written(here.node, value) else certain
                value = value[int(merged_item[1])]
                merged = merged[merged_item.end():]
                if index >= len(items) or not _is_written(items[index], value):
                    return certain
            elif index >= len(items):
                return here
            places, path = [here.at(items[index], items[index])], path[item.end():]
        else:   # the path goes on inside a plain value
            break
    here = places[0]
    if value is _KNOWN:
        return here
    if isinstance(here.node, yaml.MappingNode):
        return here if isinstance(value, Mapping) else certain
    if isinstance(here.node, yaml.SequenceNode) and key in _MATCHED_LISTS:
        return here if isinstance(value, list) else certain
    return here if _is_written(here.node, value) else certain


def _name(item: Any, key: str) -> Any:
    """The ``key`` (a scene's ``id``, a beat's ``text``) of a list item, a node or a loaded value; a plain item is its own."""
    if isinstance(item, yaml.Node):
        node = _entries(item)[key][1] if key in _entries(item) else item
        return None if node is item and not isinstance(item, yaml.ScalarNode) else _loaded(node)
    return item.get(key) if isinstance(item, Mapping) else item


@dataclass
class ConfigLines:
    """Finds where the problems of one load of ``config_file`` are written. ``included``: its
    ``include:`` files in the order merged; ``data``: the merged raw config the locations count in;
    ``variables``: those filled in ``data``, so that the files compare with it."""

    config_file: Path
    included: tuple[Path, ...]
    variant: str | None
    data: Any
    variables: Variables = field(default_factory=Variables)

    def locate(self, problem: Problem) -> Problem:
        """``problem`` with its ``line`` and ``scene``, as far as they are certain. Never raises."""
        merged = problem.merged_location or problem.location
        path = problem.location
        if merged.startswith("scenes[") and path.startswith(("sections[", "cold_open", "credits")):
            path = merged   # the scene it was before it was named by its section
        in_scene = problem.file is None and _SCENE.match(path) is not None
        scene_id, place = None, None
        try:
            if in_scene:
                scene = self.data["scenes"][int(_SCENE.match(merged)[1])]
                scene_id = scene.get("id") if isinstance(scene, Mapping) else None
                place = self._scene_place(path, merged)
            elif path:
                same = problem.file is None and path == merged
                roots = self._roots() if problem.file is None else [self._root(self.config_file.parent / problem.file)]
                place = _deepest(roots, path, None, *((self.data, merged) if same else ()))
        except Exception:   # a file changed meanwhile, odd data: the problem is reported without a line
            pass
        scene_id = scene_id if isinstance(scene_id, str) else None
        if place is None or place.line is None:
            return replace(problem, scene=scene_id)
        file = place.file or problem.file
        return replace(problem, scene=scene_id, line=place.line, file=file, line_file=file or self.config_file.name)

    def beat_text(self, scene: int, beat: int) -> _Place | None:
        """Where the text of the merged config's beat ``scenes[scene].beats[beat]`` is written, translations
        aside. Its ``node`` is the text only when it is a scalar; else just the scene, the beat or the key that
        adds it is certain, or (``None``) nothing."""
        cut = self.data.get("cut")
        change = cut.get("beats") if isinstance(cut, Mapping) else None
        beat_id = _name(self.data["scenes"][scene]["beats"][beat], "id")
        if isinstance(change, Mapping) and "text" in (change.get(beat_id) or {}):
            places: Sequence[_Place] = self._roots()
            for key in ("cut", "beats", beat_id, "text"):
                places = _child(places, key)
            return next(iter(places), None)
        path = f"scenes[{scene}].beats[{beat}].text"
        return self._scene_place(path, path)

    def translated_text(self, file: str, key: str) -> _Place | None:
        """Where the translation file ``file`` (as the config names it) has the translation of ``key``: its
        text, or the entry of one without a text."""
        entry = _child(_child([self._root(self.config_file.parent / file)], "entries"), key)
        return next(iter(_child(entry, "text") or entry), None)

    def _root(self, path: Path) -> _Place:
        if path.suffix.lower() == ".json":
            raise ValueError("no lines in a JSON config")
        text = path.read_text(encoding="utf-8-sig")
        file = None if path == self.config_file else project_relative(path, self.config_file.parent)
        return _Place(file, text, filled_nodes(compose_yaml(text), self.variables))

    def _roots(self) -> list[_Place]:
        """The mappings the config is merged from, the winning one first: the variant's, then the project's file.
        (What an included file gives outside variants has an origin there.)"""
        own = self._root(self.config_file)
        if self.variant is None:
            return [own]
        variants = [_deepest([root], f"variants.{self.variant}") for root in [own, *map(self._root, reversed(self.included))]
                    if self.variant in _entries(_entries(root.node).get("variants", (None, None))[1])]
        return [*(replace(place, start=None) for place in variants), own]

    def _scene_place(self, path: str, merged: str) -> _Place | None:
        """The place of ``path``, which starts with ``scenes[i]``."""
        roots, scenes = self._roots(), self.data["scenes"]
        index = int(_SCENE.match(merged)[1])
        listed = _child(roots, "scenes")
        from_sections = not listed
        items = (listed or _child(roots, "sections"))[0]
        ids = [_name(item, "id") if "id" in _entries(item) or not from_sections else f"s{n + 1}" for n, item in enumerate(items.node.value)]
        scene_id = _name(scenes[index], "id")
        cut = self.data.get("cut")
        entries = [] if cut is None else [{"scene": entry} if isinstance(entry, str) else entry for entry in cut["scenes"]]
        kept = ids if cut is None else [entry["scene"] for entry in entries if "id" not in entry]
        found = self._match(ids, [_name(scene, "id") for scene in scenes], index) if scene_id in kept else None
        if found is None:
            return self._adding_key(roots, scene_id)
        here, scene = items.at(items.node.value[found], items.node.value[found]), scenes[index]
        path, merged = path[_SCENE.match(path).end():], merged[_SCENE.match(merged).end():]
        beat = _BEAT.match(path)
        if beat is None:
            if from_sections:   # each key has one name in both; `title` and `pause` became other keys
                path = merged = section_location(f"scenes[0]{path}").removeprefix("sections[0]")
                scene = {**scene, "title": scene.get("chapter"), "pause": scene.get("duration")}
            return _deepest([here], path, here, scene, merged)
        listed = _child([here], "beats")
        if not listed or not isinstance(listed[0].node, yaml.SequenceNode):
            return here
        beats, written, index = scene["beats"], listed[0].node.value, int(beat[1])
        if cut is not None and "text" in (cut.get("beats") or {}).get(beats[index]["id"], {}):   # not the text to find it by
            return here
        if len(written) != len(beats):   # the pause items are part of the beats before them
            written = [item for item in written if _entries(item).keys() != {"pause"}]
        found = self._match([_name(item, "text") for item in written], [_name(item, "text") for item in beats], index)
        if found is None:
            return here
        here = listed[0].at(written[found], written[found])
        return _deepest([here], path[beat.end():], here, beats[index], path[beat.end():])

    def _match(self, written: Sequence[Any], merged: Sequence[Any], index: int) -> int | None:
        """The index in ``written`` of ``merged[index]``: the only equal one, else the same one in turn."""
        same = [n for n, name in enumerate(written) if name == merged[index]]
        times = merged.count(merged[index])
        if len(same) == times == 1:
            return same[0]
        if self.data.get("cut") is not None or len(same) != times:   # a cut reorders and leaves out
            return None
        return same[merged[:index].count(merged[index])]

    def _adding_key(self, roots: Sequence[_Place], scene_id: Any) -> _Place | None:
        """The key that added a scene no file lists: ``cold_open``, ``credits`` or ``cut``."""
        credits = self.data.get("credits")
        if scene_id == COLD_OPEN_ID:
            key = "cold_open"
        elif isinstance(credits, Mapping) and scene_id == credits.get("id", "credits"):
            key = "credits"
        else:
            key = "cut"
        return next(iter(_child(roots, key)), None)


@contextmanager
def located_errors(lines: ConfigLines) -> Iterator[None]:
    """Give the problems of a :class:`VidgenError` raised inside their lines and scenes, in its message too."""
    try:
        yield
    except VidgenError as exc:
        located = [lines.locate(problem) for problem in exc.problems]
        text = str(exc)
        for before, after in zip(exc.problems, located):
            text = text.replace(f"\n  {before}", f"\n  {after}", 1)
        exc.args, exc.problems = (text,), located
        raise
