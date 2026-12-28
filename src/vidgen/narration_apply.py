"""``vidgen script --apply`` and ``vidgen review --notes FILE --apply``: the texts changed on an edited script
page, or in the notes on an animatic, written into the project's YAML.

:func:`write_beat_texts` replaces the characters of those ``text:`` values and no other byte. A text whose
place or YAML style is not certain is refused (:class:`UnwrittenText`). Afterwards the project and each of
its variants is loaded again: when anything but those texts differs, every file is put back.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

from vidgen.config import EMPHASIS
from vidgen.config_lines import ConfigLines
from vidgen.delivery import cold_open_sources
from vidgen.errors import VidgenError
from vidgen.fileio import write_bytes_atomic
from vidgen.includes import project_relative
from vidgen.languages import primary_language
from vidgen.narration_edit import NEW_TEXT_STATES, BeatEdit, EditedPage, PageComparison, compare_page, comparison_lines, counted
from vidgen.narration_script import compared_text, one_line_text
from vidgen.next_command import translate_template_command, tts_command
from vidgen.project import Project
from vidgen.review import CheckedNote, has_unprintable, one_line
from vidgen.translation import BEAT_TEXT_KEY
from vidgen.tts.run import plan_tts
from vidgen.variables import REFERENCE, Variables, as_written
from vidgen.voicesounds import SOUND_MARKER, take_out_sounds
from vidgen.yamlload import compose_yaml, load_yaml, unshared_copy

_BOM = b"\xef\xbb\xbf"
_STR_TAG = "tag:yaml.org,2002:str"
#: Markdown that vidgen would show and say with its signs.
_FORMATTING = re.compile(r"\*\*|~~|(?<!\w)(_{1,2})[^\s_](?:.*?\S)?\1(?!\w)")
#: A space that is not the plain one: no-break (French ``Quoi !``, ``10 km``), thin, ideographic.
_SPECIAL_SPACE = re.compile("[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]")
#: The longest new text taken from a note, about ten minutes of speech: a longer one is not a beat's words.
_MAX_NOTE_CHARS = 10_000
#: A block scalar up to its text: the header line, blank lines (part of the text), the indentation.
_BLOCK_START = re.compile(r"(?P<header>[^\r\n]*(?:\r\n|\r|\n))(?:[ \t]*(?:\r\n|\r|\n))*(?P<indent> +)")


@dataclass(frozen=True)
class WrittenText:
    """A beat's text written to ``file`` at ``line``; ``changes_base``: a variant's text that the base video has too."""

    beat: str
    file: Path
    line: int
    changes_base: bool


@dataclass(frozen=True)
class UnwrittenText:
    """A beat's text not written; ``file`` and ``line`` say where to change it (``None``: not certain)."""

    beat: str
    reason: str
    file: Path
    line: int | None


@dataclass(frozen=True)
class StaleTranslations:
    """The ``beats`` whose translation in ``file`` was made from a text that the base video no longer has."""

    variant: str | None
    file: Path
    beats: tuple[str, ...]


@dataclass(frozen=True)
class AppliedTexts:
    """What :func:`write_beat_texts` did: ``characters`` ``vidgen tts`` sends for the written beats,
    ``record_again`` those the author recorded, ``stale`` the translations that no longer fit."""

    written: tuple[WrittenText, ...] = ()
    not_written: tuple[UnwrittenText, ...] = ()
    characters: int = 0
    record_again: tuple[str, ...] = ()
    stale: tuple[StaleTranslations, ...] = ()

    @property
    def files(self) -> list[Path]:
        """The files changed."""
        return list(dict.fromkeys(text.file for text in self.written))


class _Refused(Exception):
    """A text is not to be written; the message is the reason."""


# ----- where a text is written ----------------------------------------------------------------------


def _children(node: yaml.Node) -> list[yaml.Node]:
    if isinstance(node, yaml.MappingNode):
        return [part for pair in node.value for part in pair]
    return node.value if isinstance(node, yaml.SequenceNode) else []


class _YamlFile:
    """A YAML file as it is on disk: its bytes, its text (line breaks kept) and its nodes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = path.read_bytes()
        self.text = self.data.decode("utf-8-sig")
        root = compose_yaml(self.text)
        assert root is not None
        self.root = root

    @cached_property
    def parents(self) -> dict[int, list[yaml.Node]]:
        """A node's ``id()`` -> the nodes it stands in: several when an alias repeats it."""
        parents: dict[int, list[yaml.Node]] = {}
        waiting = [self.root]
        while waiting:
            node = waiting.pop()
            for child in _children(node):
                if id(child) not in parents:
                    waiting.append(child)
                parents.setdefault(id(child), []).append(node)
        return parents

    @cached_property
    def scalars(self) -> dict[tuple[int, int], yaml.ScalarNode]:
        """The values that are not empty by the line and column they start at (the same with other line breaks)."""
        containers = {id(node): node for nodes in self.parents.values() for node in nodes}
        found = [child for node in containers.values() for child in _children(node) if isinstance(child, yaml.ScalarNode) and child.value]
        return {(node.start_mark.line, node.start_mark.column): node for node in found}

    def around(self, node: yaml.Node) -> list[yaml.Node]:
        """The nodes that ``node`` stands in, the innermost first; refused when an alias repeats one of them."""
        around: list[yaml.Node] = []
        while node is not self.root:
            if len(self.parents[id(node)]) > 1:
                raise _Refused("an alias (*name or <<) repeats its text elsewhere; change it by hand")
            node = self.parents[id(node)][0]
            around.append(node)
        return around


@dataclass(frozen=True)
class _Target:
    """The scalar ``node`` of ``file``, at ``line``, that is to become ``text``."""

    beat: str
    file: _YamlFile
    line: int
    node: yaml.ScalarNode
    text: str
    in_flow: bool
    changes_base: bool


class _Texts:
    """Finds where the beats' texts of ``project`` are written, in the files as they are at first use."""

    def __init__(self, project: Project) -> None:
        self.project = project
        self.lines = ConfigLines(project.config_file, project.included_files, project.variant, project.source_data, Variables.of(project.source_data))
        self.copies = cold_open_sources(project)
        self.places = {beat.id: (i, j) for i, scene in enumerate(project.config.scenes) for j, beat in enumerate(scene.beats)}
        self._files: dict[Path, _YamlFile] = {}

    def translation_key(self, beat: str) -> str:
        """The key of the beat's text in a translation file."""
        return f"scenes.{self.project.config.scenes[self.places[beat][0]].id}.beats.{beat}.text"

    def is_translated(self, beat: str) -> bool:
        """Whether the beat's text comes from the translation file."""
        report = self.project.translation
        return report is not None and self.translation_key(beat) in report.applied

    def target(self, beat: str, text: str, held: str | None) -> _Target | UnwrittenText:
        """The place to write ``text`` to, or why it is not written (``held``: a reason known already)."""
        project, report, key = self.project, self.project.translation, self.translation_key(beat)
        in_translation = report is not None and key in {*report.applied, *report.stale, *report.untranslated}
        file = (project.root / report.file).resolve() if report is not None and in_translation else project.config_file
        place = None
        try:
            if report is not None and in_translation:
                place = self.lines.translated_text(report.file, report.moved.get(key, key))
            else:
                place = self.lines.beat_text(*self.places[beat])
        except Exception:   # a file changed meanwhile, a JSON config, odd data: a text without a place is refused
            pass
        if place is not None and place.file is not None and not in_translation:
            file = (project.root / place.file).resolve()
        line = place.line if place is not None else None
        try:
            if held is not None:
                raise _Refused(held)
            self._check_texts(beat, text)
            if file.suffix.lower() == ".json":
                raise _Refused("vidgen writes only YAML files; change it there")
            if report is not None and key in report.stale:
                raise _Refused("its translation was made from an older source text and is not used; update it there")
            if report is not None and key in report.reworded:
                raise _Refused("its translation was made from an older source text; check it and update it there")
            if report is not None and key in report.untranslated:
                raise _Refused("it is not translated yet; write the translation there")
            if place is None or line is None or not isinstance(place.node, yaml.ScalarNode):
                raise _Refused("vidgen cannot tell for certain where its text is written; change it by hand")
            if place.file is not None and not in_translation:
                raise _Refused("its text is in an included file, which other videos may use; change it there")
            return self._checked(beat, text, file, line, place.node, in_translation)
        except _Refused as refused:
            return UnwrittenText(beat, str(refused), file, line)

    def _check_texts(self, beat: str, text: str) -> None:
        """Refuse a text that vidgen would read as another one, and one that would lose marks of the project's."""
        i, j = self.places[beat]
        config = self.project.config.scenes[i].beats[j]
        if beat in self.copies:
            own = "with a translation of its own; change it there" if self.is_translated(beat) else f"of {self.copies[beat]}; change that beat"
            raise _Refused(f"it is a cold-open copy {own}")
        marks = [f"[{sound.kind}]" for sound in config.voice_sounds] + [mark[0] for mark in EMPHASIS.finditer(config.marked_text)]
        if marks:
            raise _Refused(f"its text has marks that the page leaves out and that would be lost ({', '.join(dict.fromkeys(marks))}); change it in the YAML")
        if not take_out_sounds(text)[0].strip():
            raise _Refused("the new text has no words")
        added = Counter(mark[0] for mark in _FORMATTING.finditer(text)) - Counter(mark[0] for mark in _FORMATTING.finditer(config.text))
        found = [mark[0].strip() for pattern in (SOUND_MARKER, REFERENCE, EMPHASIS) for mark in pattern.finditer(text)] + list(added)
        if found:
            raise _Refused(f"the new text has formatting or marks that vidgen would read as something else ({', '.join(dict.fromkeys(found))}); take them out or change the YAML")

    def _checked(self, beat: str, text: str, path: Path, line: int, found: yaml.Node, in_translation: bool) -> _Target:
        """The place of ``found``, a node of the file read with ``\\n`` line breaks and its variables filled, in the file as it is."""
        project = self.project
        file = self._files.get(path) or self._files.setdefault(path, _YamlFile(path))
        node = file.scalars.get((found.start_mark.line, found.start_mark.column))
        if node is None:
            raise _Refused("the file changed meanwhile; try again")
        if not os.access(path, os.W_OK):
            raise _Refused("the file is read-only")
        around = file.around(node)
        start = node.start_mark.index
        if not (file.text.startswith(node.style, start) if node.style else file.text[start] not in "&!"):
            raise _Refused("its text has an anchor or a tag (& or !); change it by hand")
        if REFERENCE.search(node.value):
            raise _Refused("its text uses a variable (${...}); change it there")
        if node.value.rstrip("\n") != self._written_text(beat, in_translation).rstrip("\n"):
            raise _Refused("the file changed meanwhile; try again")
        in_variant = any(value in around and key.value == "variants" for key, value in file.root.value)
        is_source = not in_variant and not in_translation   # the text of the base video
        if is_source and (project.translation is not None or primary_language(project.config.language) != primary_language(project.base_config.language)):
            command = f"; run `{translate_template_command(project.config_file, variant=project.variant)}` and translate it" if project.variant is not None else ""
            raise _Refused(f"it is not translated, and this is the text in the source language{command}")
        return _Target(beat, file, line, node, text, any(outer.flow_style for outer in around), is_source and project.variant is not None)

    def _written_text(self, beat: str, in_translation: bool) -> str:
        """The beat's text as the loaded project has it from the file."""
        if in_translation and self.project.translation is not None:
            return self.project.translation.applied[self.translation_key(beat)][1]
        i, j = self.places[beat]
        raw = self.project.source_data["scenes"][i]["beats"][j]
        return as_written(raw["text"] if isinstance(raw, Mapping) else raw)


# ----- the new text of a beat -----------------------------------------------------------------------


def _with_special_spaces(old: str, new: str) -> str:
    """``new`` with the special spaces that ``old`` has beside the same words and signs (``!``, ``»``); a
    script page shows them all as plain spaces."""
    old_words, spaces, words = old.split(), re.findall(r"\s+", old.strip()), new.split()
    if not any(map(_SPECIAL_SPACE.search, spaces)):
        return new
    from_old: dict[int, int] = {}
    for _, i, i_end, j, j_end in SequenceMatcher(None, old_words, words, autojunk=False).get_opcodes():
        if i_end - i == j_end - j:   # the same words, or as many others in their place
            from_old.update(zip(range(j, j_end), range(i, i_end)))
    same = {j for j, i in from_old.items() if words[j] == old_words[i]}
    signs = {j for j in same if not any(map(str.isalnum, words[j]))}
    text = words[0]
    for j in range(1, len(words)):
        before, after = from_old.get(j - 1), from_old.get(j)
        space = None
        if before is not None and before < len(spaces) and (j - 1 in signs or after == before + 1 and same & {j - 1, j}):
            space = _SPECIAL_SPACE.search(spaces[before])
        if space is None and after and j in signs:
            space = _SPECIAL_SPACE.search(spaces[after - 1])
        text += (space[0] if space is not None else " ") + words[j]
    return text


# ----- the new text of a file -----------------------------------------------------------------------


def _reads_as(yaml_text: str, value: Any) -> bool:
    try:
        return load_yaml(yaml_text) == value
    except yaml.YAMLError:
        return False


def _is_plain_text(text: str, in_flow: bool) -> bool:
    """Whether ``text`` without quotes is that text wherever a value may stand."""
    if in_flow:
        return _reads_as(f"[{text}]", [text]) and _reads_as(f"{{text: {text}}}", {"text": text})
    return _reads_as(f"- {text}", [text]) and _reads_as(f"text: {text}", {"text": text})


def _replacement(target: _Target) -> tuple[int, int, str]:
    """The characters of the file that make up the scalar (start, end), and the new ones."""
    source, node, text = target.file.text, target.node, target.text
    start, end = node.start_mark.index, node.end_mark.index
    if node.style in ("|", ">"):
        block = _BLOCK_START.match(source, start)
        if block is None:
            raise _Refused("vidgen cannot change a text in this YAML style; change it by hand")
        end = start + len(source[start:end].rstrip(" \t\r\n"))
        while source[end : end + 1] in (" ", "\t"):   # at the end of the last line
            end += 1
        return block.end("header"), end, block["indent"] + text
    if node.style == "'":
        return start, end, "'" + text.replace("'", "''") + "'"
    if node.style is None and _is_plain_text(text, target.in_flow):
        return start, end, text
    return start, end, '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _with_texts(targets: Sequence[_Target]) -> str:
    """The text of the file of ``targets`` with their new texts."""
    text = targets[0].file.text
    for start, end, new in sorted(map(_replacement, targets), reverse=True):
        text = text[:start] + new + text[end:]
    return text


def _is_writable(targets: Sequence[_Target]) -> bool:
    """Whether the file of ``targets``, with their new texts, is the same YAML but for those texts."""
    texts = {id(target.node): target.text for target in targets}
    try:
        pairs = [(targets[0].file.root, compose_yaml(_with_texts(targets)))]
    except (_Refused, yaml.YAMLError):
        return False
    seen: set[int] = set()
    while pairs:
        old, new = pairs.pop()
        if id(old) in seen:   # an alias repeats it
            continue
        seen.add(id(old))
        if id(old) in texts:
            if new.tag != _STR_TAG or new.value.rstrip("\n") != texts[id(old)]:
                return False
        elif type(old) is not type(new) or old.tag != new.tag:
            return False
        elif isinstance(old, yaml.ScalarNode):
            if old.value != new.value:
                return False
        elif len(_children(old)) != len(_children(new)):
            return False
        else:
            pairs += zip(_children(old), _children(new))
    return True


@dataclass(frozen=True)
class _FileChange:
    path: Path
    mode: int
    before: bytes
    after: bytes


def _file_changes(targets: Sequence[_Target]) -> tuple[list[_FileChange], list[_Target]]:
    """The new bytes of each file, and the ``targets`` whose text its YAML cannot take."""
    changes: list[_FileChange] = []
    refused: list[_Target] = []
    for file in dict.fromkeys(target.file for target in targets):
        here = [target for target in targets if target.file is file]
        if not _is_writable(here):
            alone = [target for target in here if _is_writable([target])]
            here, refused = alone, [*refused, *(target for target in here if target not in alone)]
            if here and not _is_writable(here):
                here, refused = [], [*refused, *here]
        if here:
            mark = _BOM if file.data.startswith(_BOM) else b""
            changes.append(_FileChange(file.path, file.path.stat().st_mode, file.data, mark + _with_texts(here).encode("utf-8")))
    return changes, refused


# ----- writing, and checking what changed --------------------------------------------------------------


def _put_back(changes: Sequence[_FileChange]) -> None:
    """Give every file with the new texts its old bytes and permissions (another program may have saved it since); Ctrl+C
    waits until all have them."""
    left = []
    for change in changes:
        while True:
            try:
                if change.path.read_bytes() == change.after:
                    write_bytes_atomic(change.path, change.before)
                if change.path.read_bytes() == change.before:
                    change.path.chmod(change.mode)
            except KeyboardInterrupt:
                continue
            except (OSError, VidgenError) as exc:
                left.append(f"{change.path} ({exc})")
            break
    if left:
        raise VidgenError(f"these files still have the new texts, because they could not be put back: {'; '.join(left)}")


@contextmanager
def _written_or_put_back(changes: Sequence[_FileChange]) -> Iterator[None]:
    """Write the files; when that or the body fails or is stopped, every file is as before."""
    for change in changes:
        if change.path.read_bytes() != change.before:
            raise VidgenError(f"nothing was written: {change.path} changed meanwhile; try again")
    try:
        for change in changes:
            write_bytes_atomic(change.path, change.after)
            change.path.chmod(change.mode)
        yield
    except BaseException as exc:
        _put_back(changes)
        if isinstance(exc, VidgenError):
            raise VidgenError(f"nothing was written: {exc}", problems=exc.problems, details=exc.details) from None
        if isinstance(exc, OSError):
            raise VidgenError(f"nothing was written: {exc}") from None
        raise


def _loaded_variants(project: Project) -> dict[str | None, Project]:
    """``project`` as its files are, its base config and every other variant that loads."""
    loaded = {}
    for variant in dict.fromkeys([project.variant, None, *project.base_config.variants]):
        try:
            loaded[variant] = Project.load(project.config_file, variant)
        except VidgenError:   # `vidgen validate` reports it
            if variant == project.variant:
                raise
    return loaded


def _without_texts(project: Project, beats: set[str]) -> Any:
    """The project's merged config without the texts of ``beats``."""
    data = unshared_copy({key: value for key, value in project.source_data.items() if key != "variants"})
    for raw_scene, scene in zip(data["scenes"], project.source_config.scenes):
        for j, beat in enumerate(scene.beats):
            if beat.id in beats:
                raw = raw_scene["beats"][j]
                raw_scene["beats"][j] = {**raw, "text": None} if isinstance(raw, dict) else None
    changes = (data.get("cut") or {}).get("beats") or {}
    for beat_id in beats & changes.keys():
        changes[beat_id] = {**changes[beat_id], "text": None}
    return data


def _beat_entries(project: Project, beats: set[str]) -> set[str]:
    """The keys of the texts of ``beats``, and those their entries have in the translation file."""
    keys = {f"scenes.{scene.id}.beats.{beat.id}.text" for scene, beat in project.beats() if beat.id in beats}
    moved = project.translation.moved if project.translation is not None else {}
    return keys | {moved[key] for key in keys if key in moved}


def _translations(project: Project, keys: set[str]) -> Any:
    """What the project's translation file does, except for the entries and texts ``keys``."""
    report = project.translation
    if report is None:
        return None
    applied = {key: texts for key, texts in report.applied.items() if key not in keys}
    return applied, set(report.stale) - keys, set(report.unknown) - keys, report.broken, report.clashing


def _check_changes(before: Project, after: Project, texts: Mapping[str, str]) -> None:
    """Raise when more than the text of the beats ``texts`` and their cold-open copies changed."""
    changed = {*texts, *(copy for copy, source in cold_open_sources(after).items() if source in texts)}
    where = f" of variant '{after.variant}'" if after.variant is not None else ""
    old, new = ({beat.id: (beat.marked_text, beat.voice_sounds) for _, beat in project.beats()} for project in (before, after))
    others = [beat for beat in new if beat not in changed and new[beat] != old.get(beat)]
    if others or old.keys() != new.keys():
        raise VidgenError(f"other beats{where} would change too: {', '.join(others)}")
    entries = _beat_entries(before, changed) | _beat_entries(after, changed)
    if _without_texts(before, changed) != _without_texts(after, changed) or _translations(before, entries) != _translations(after, entries):
        raise VidgenError(f"more than the beats' texts{where} would change")


def _new_stale(before: Project, after: Project) -> StaleTranslations | None:
    """The beats whose translation is no longer used ``after`` the change, or only until it is checked (reworded)."""
    old, new = before.translation, after.translation
    if old is None or new is None:
        return None
    outdated = [key for key in old.applied if key not in new.applied or (key in new.reworded and key not in old.reworded)]
    beats = tuple(match[1] for key in outdated if (match := BEAT_TEXT_KEY.fullmatch(key)))
    return StaleTranslations(after.variant, after.root / new.file, beats) if beats else None


def write_beat_texts(project: Project, texts: Mapping[str, str], held: Mapping[str, str] | None = None) -> AppliedTexts:
    """Write each beat's new text (beat id -> text, put on one line, with the special spaces of the
    old one) where the project's YAML has it. A text that cannot be written safely is reported, and so is one of ``held`` (beat id -> why not). When the
    changed project does not load or differs in more than those texts, nothing is written (:class:`VidgenError`)."""
    held = held or {}
    finder = _Texts(project)
    unknown = [beat for beat in texts if beat not in finder.places]
    if unknown:
        raise VidgenError(f"unknown beat id(s): {', '.join(unknown)}; beats: {', '.join(finder.places) or 'none'}")
    old = {beat.id: beat.text for _, beat in project.beats()}
    found = [finder.target(beat, _with_special_spaces(old[beat], one_line_text(text)), held.get(beat)) for beat, text in texts.items()]
    targets = [target for target in found if isinstance(target, _Target)]
    changes, refused = _file_changes(targets)
    not_written = {place.beat: place for place in found if isinstance(place, UnwrittenText)}
    for target in refused:
        not_written[target.beat] = UnwrittenText(target.beat, "the YAML there cannot take the new text safely; change it by hand", target.file.path, target.line)
    unwritten = tuple(not_written[beat] for beat in texts if beat in not_written)
    applied = {target.beat: target for target in targets if target.beat not in not_written}
    if not applied:
        return AppliedTexts(not_written=unwritten)
    before = _loaded_variants(project)
    with _written_or_put_back(changes):
        after = {variant: Project.load(project.config_file, variant) for variant in before}
        new_texts = {beat: target.text for beat, target in applied.items()}
        for variant, changed in after.items():
            _check_changes(before[variant], changed, new_texts)
        now = {beat.id: beat.text.rstrip("\n") for _, beat in after[project.variant].beats()}
        wrong = [beat for beat, text in new_texts.items() if now[beat] != text]
        if wrong:
            raise VidgenError(f"the project would not say the new text of {', '.join(wrong)}")
        plan = plan_tts(after[project.variant])
        voiced = {*applied, *(copy for copy, source in finder.copies.items() if source in applied)}
        stale = [_new_stale(before[variant], changed) for variant, changed in after.items()]
    return AppliedTexts(
        tuple(WrittenText(beat, target.file.path, target.line, target.changes_base) for beat, target in applied.items()), unwritten,
        sum(len(plan.say(beat)) for beat in plan.synthesised() if beat.id in voiced),
        tuple(beat for beat in applied if beat in plan.own or beat in plan.unimported), tuple(found for found in stale if found is not None),
    )


# ----- applying a page ------------------------------------------------------------------------------


def _held_reason(edit: BeatEdit, is_named: bool) -> str | None:
    """Why a beat that the page changes is not written, before looking at the files; ``is_named``: ``--beat`` names it."""
    if edit.state == "conflict" and not is_named:
        return f"the project's text changed too since the page was written (by hand or by an earlier `--apply`); `--beat {edit.beat}` writes the page's"
    if edit.state == "unmarked" and not is_named:
        return f"the page has lost its #mark, so the project's text may have changed too; `--beat {edit.beat}` writes the page's"
    if edit.state == "edited_in_project":
        return "it was changed in the project, not on the page"
    if edit.state in ("empty", "missing"):
        return "the page has no text for it"
    return None


def apply_page(project: Project, page: EditedPage, beats: Sequence[str] = ()) -> tuple[PageComparison, AppliedTexts]:
    """Write the texts changed on ``page`` into ``project``'s files. ``beats``: only these, also when the
    project's text changed too. Returns the comparison with the project as it was, and what was written."""
    comparison = compare_page(project, page)
    edits = {edit.beat: edit for edit in comparison.beats if edit.old is not None}
    unknown = [beat for beat in beats if beat not in edits]
    if unknown:
        raise VidgenError(f"unknown beat id(s): {', '.join(unknown)}; beats: {', '.join(edits) or 'none'}")
    finder = _Texts(project)
    texts, held = {}, {}
    for edit in edits.values():
        is_wanted = edit.beat in beats and edit.state != "unchanged" if beats else edit.state in {*NEW_TEXT_STATES, "copy"}
        if not is_wanted:
            continue
        source = edits.get(edit.copy_of) if edit.copy_of is not None else None
        if source is not None and edit.state != "copy" and source.state in NEW_TEXT_STATES and not finder.is_translated(source.beat) and (not beats or source.beat in beats):
            continue   # it follows its source, which the page changes in the same way
        texts[edit.beat] = edit.new or ""
        reason = _held_reason(edit, bool(beats))
        if reason is not None:
            held[edit.beat] = reason
    return comparison, write_beat_texts(project, texts, held)


def _note_reason(notes: Sequence[CheckedNote]) -> str | None:
    """Why the new words that ``notes`` give one beat are not written, before looking at the files."""
    texts = [entry.note.new_text or "" for entry in notes]
    if max(map(len, texts)) > _MAX_NOTE_CHARS:
        return f"the new text is longer than {_MAX_NOTE_CHARS} characters"
    if len({compared_text(text) for text in texts}) > 1:
        return "two notes have different words for it; change it by hand"
    if any(entry.status == "text_changed" for entry in notes):
        return "the project's text changed since the review; compare the texts and change it by hand"
    if any(has_unprintable(one_line_text(text)) for text in texts):
        return "the new text has control or direction characters"
    return None


def apply_notes(project: Project, checked: Iterable[CheckedNote]) -> AppliedTexts:
    """Write the new words of the ``checked`` notes into ``project``'s files. What cannot be written for
    certain is reported; words that the project has already are left out."""
    waiting: dict[str, list[CheckedNote]] = {}
    gone = []
    for entry in checked:
        note = entry.note
        if note.new_text is None or note.beat is None or entry.is_applied:
            continue
        if entry.current_text is None:
            missing = f"beat in the scene {one_line(note.scene)}" if entry.status == "beat_gone" else f"scene {one_line(note.scene)}"
            gone.append(UnwrittenText(note.beat, f"the project has no such {missing}", project.config_file, None))
        else:
            waiting.setdefault(note.beat, []).append(entry)
    reasons = {beat: _note_reason(notes) for beat, notes in waiting.items()}
    applied = write_beat_texts(
        project, {beat: notes[0].note.new_text or "" for beat, notes in waiting.items()}, {beat: reason for beat, reason in reasons.items() if reason is not None},
    )
    return replace(applied, not_written=(*applied.not_written, *gone))


def apply_report(project: Project, comparison: PageComparison, applied: AppliedTexts) -> str:
    """What ``vidgen script --apply`` did, for a terminal."""
    return "\n".join([*comparison_lines(comparison), *applied_lines(project, applied)])


def applied_lines(project: Project, applied: AppliedTexts) -> list[str]:
    """The beats written and not written, and what to do next, for a terminal."""
    def at(file: Path, line: int | None) -> str:
        return f" ({project_relative(file, project.root)}{f' line {line}' if line is not None else ''})"

    lines = [f"written: {text.beat}{at(text.file, text.line)}{'; also changes the base video' if text.changes_base else ''}" for text in applied.written]
    lines += [f"not written: {one_line(text.beat)}{at(text.file, text.line)}: {one_line(text.reason)}" for text in applied.not_written]
    if not applied.written:
        return [*lines, "nothing was written"]
    again = f"; to record again: {', '.join(applied.record_again)}" if applied.record_again else ""
    lines.append(f"to voice again: {counted(applied.characters, 'character')}{again}")
    for stale in applied.stale:
        fix = f"; update them with `{translate_template_command(project.config_file, variant=stale.variant)}`" if stale.variant is not None else ""
        lines.append(f"translations now out of date in {project_relative(stale.file, project.root)}: {', '.join(stale.beats)}{fix}")
    lines.append(f"next: {tts_command(project.config_file, force=False, variant=project.variant, dry_run=True)}")
    return lines
