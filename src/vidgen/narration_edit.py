"""An edited page of ``vidgen script`` read back (``vidgen script --compare``): which beats' texts a
person changed on it, and what voicing them again takes. Nothing is written.

:func:`read_page` is the inverse of the page writers of :mod:`vidgen.narration_script` and takes what
an editor does to a page (lines wrapped or joined, other quotes, more escapes, blank lines);
:func:`compare_page` sets it against the project, :func:`comparison_report` prints the result.
"""

from __future__ import annotations

import html
import itertools
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from vidgen.config import BeatConfig
from vidgen.errors import VidgenError
from vidgen.fileio import read_user_text
from vidgen.narration_script import AUDIO_STATE_TEXTS, narration_script, one_line_text
from vidgen.project import Project
from vidgen.review import one_line
from vidgen.text_units import CJK
from vidgen.translation import source_hash
from vidgen.voicesounds import VoiceSound, take_out_sounds

#: A beat of the page against the project (``docs/CONFIG.md`` describes each).
EditState = Literal["unchanged", "changed", "edited_in_project", "conflict", "unmarked", "copy", "empty", "unknown", "missing"]

#: The states of a beat with a new text that may be put into the project.
NEW_TEXT_STATES: frozenset[EditState] = frozenset({"changed", "conflict", "unmarked"})


@dataclass(frozen=True)
class PageBeat:
    """A beat on the page: its ``text`` on one line, ``mark`` the :func:`source_hash` of the text the
    page was written with (``None``: the page has lost it), ``line`` where it starts."""

    id: str
    text: str
    mark: str | None
    line: int


@dataclass(frozen=True)
class IgnoredText:
    """Text of the page that belongs to no beat."""

    line: int
    text: str


@dataclass(frozen=True)
class EditedPage:
    """A page read back. ``names_variant``: its summary is there, so ``variant`` ``None`` means the base video."""

    variant: str | None
    names_variant: bool
    beats: tuple[PageBeat, ...]
    ignored: tuple[IgnoredText, ...]


@dataclass(frozen=True)
class BeatEdit:
    """A beat compared: ``old`` its text in the project, ``new`` on the page, both on one line;
    ``characters`` what its voice gets for ``new``, 0 when nothing is to be voiced for it;
    ``own_recording`` whether the author has to record it again; ``copy_of`` the beat a cold open
    repeats; ``has_marks`` whether its text in the project has marks (``[laugh]``, ``*word*``)
    that the page leaves out."""

    beat: str
    state: EditState
    speaker: str | None
    old: str | None
    new: str | None
    characters: int = 0
    own_recording: bool = False
    copy_of: str | None = None
    has_marks: bool = False


@dataclass(frozen=True)
class PageComparison:
    """Every beat of the project in video order, then those only on the page."""

    beats: tuple[BeatEdit, ...]
    ignored: tuple[IgnoredText, ...]

    @property
    def characters(self) -> int:
        """The most characters to voice again for the new texts."""
        return sum(edit.characters for edit in self.beats)


# ----- reading the page --------------------------------------------------------------------------

_SEP = r"\s+·\s+"
_STATE_TEXT = "|".join(re.escape(text).replace(r"\ ", r"\s+") for text in sorted(AUDIO_STATE_TEXTS, key=len, reverse=True))
#: The line of facts above a beat's text (wrapped or not), from the start of a line. The id and the
#: word count find it; the rest may be edited or gone.
_FACTS = re.compile(
    rf"[ \t]*\[?(?!>|#|==|\(?The voice gets:)[^\n]+?{_SEP}`?(?P<id>[A-Za-z0-9_\\]+)`?{_SEP}\d+\s+words?\b"
    rf"(?:{_SEP}[\d.,]+\s+s\s+(?:estimated,\s+)?(?:{_STATE_TEXT})(?:,\s+says\s+an\s+older\s+text)?)?"
    rf"(?:{_SEP}copy\s+of\s+`?[A-Za-z0-9_\\]+`?)?"
    rf"(?:{_SEP}\\?#(?P<mark>[0-9a-f]{{10}})\b)?(?P<end>\s*\])?"
)
#: Only a plain-text page has these in square brackets.
_TEXT_FACTS = re.compile(rf"^[ \t]*\[[^\n]+?{_SEP}\w+{_SEP}\d+\s+words?\b", re.MULTILINE)
_EDITED_FACTS_END = re.compile(r"[^\n]*?\\?#(?P<mark>[0-9a-f]{10})\b(?:\s*\])?|[^\n]*")

_BULLET = r"(?:[-*+•][ \t]+)?"
_SUMMARY = re.compile(rf"^[ \t]*{_BULLET}(?:Language: |Variant: |Words: \d).*?\bBeats:\s+\d+\s+\([^)]*\)", re.MULTILINE | re.DOTALL)
_SUMMARY_VARIANT = re.compile(rf"\bVariant:\s+(\S+)\s+{_BULLET}Words:\s+\d")
_TITLE_RULE = re.compile(r"[ \t]*(?:=+|-{2,})[ \t]*")
_SCENE_LINE = r"Scene\s+`?[\w\\]+`?\s+\(`?[\w\\.-]+`?\)"
_MARKDOWN_HEADING = re.compile(rf"[ \t]*(?:#{{1,6}}(?:\s.*)?|{_SCENE_LINE}|(?:[-*_][ \t]*){{3,}})[ \t]*")
_TEXT_HEADING = re.compile(rf"[ \t]*(?:==\s.*\s==|{_SCENE_LINE}|.*\s=+)[ \t]*")   # the last: a title joined with its rule
_MARKDOWN_VOICE_GETS = re.compile(r"[ \t]*The voice gets:")
_TEXT_VOICE_GETS = re.compile(r"\(The\s+voice\s+gets:(?:.*?\)[ \t]*$|.*)", re.MULTILINE | re.DOTALL)

_MARKDOWN_ESCAPE = re.compile(r"\\\n|\\([!-/:-@\[-`{-~])|&(?:amp|lt|gt|nbsp|quot|apos|#\d+|#[xX][0-9a-fA-F]+);")
_CJK_LINE_BREAK = re.compile(rf"(?<=[{CJK}])[ \t]*\n[ \t]*(?=[{CJK}])")

#: Lines of the page with their numbers.
_Lines = list[tuple[int, str]]


def _markdown_plain(text: str) -> str:
    """``text`` without Markdown's backslash escapes, hard line breaks and entities."""
    return _MARKDOWN_ESCAPE.sub(lambda m: m[1] or ("\n" if m[0] == "\\\n" else html.unescape(m[0])), text)


def _joined(lines: Sequence[str], markdown: bool) -> str:
    """The text of wrapped ``lines`` on one line; Chinese and Japanese lines join without a space."""
    text = "\n".join(lines)
    return one_line_text(_CJK_LINE_BREAK.sub("", _markdown_plain(text) if markdown else text))


def _paragraph(lines: Iterable[str]) -> list[str]:
    """``lines`` up to the first blank one."""
    return list(itertools.takewhile(str.strip, lines))


@dataclass(frozen=True)
class _Section:
    """A beat's line of facts and every line up to the next one."""

    id: str
    mark: str | None
    line: int
    lines: _Lines


def _sections(lines: Sequence[str], markdown: bool) -> tuple[_Lines, list[_Section]]:
    """The lines before the first beat, and the beats."""
    before: _Lines = []
    sections: list[_Section] = []
    i = 0
    while i < len(lines):
        paragraph = "\n".join(_paragraph(itertools.islice(lines, i, None)))
        facts = _FACTS.match(paragraph)
        if facts is None:
            (sections[-1].lines if sections else before).append((i + 1, lines[i]))
            i += 1
            continue
        mark, end = facts["mark"], facts.end()
        if mark is None and facts["end"] is None:
            edited = _EDITED_FACTS_END.match(paragraph, end)
            assert edited is not None   # it matches any text
            mark, end = edited["mark"], edited.end()
        section = _Section(facts["id"].replace("\\", ""), mark, i + 1, [])
        i += paragraph.count("\n", 0, end)
        section.lines.append((i + 1, paragraph[end:].split("\n")[0]))
        i += 1
        if not markdown and i < len(lines) and source_hash(lines[i]) == mark:   # as written, whatever it looks like
            section.lines.append((i + 1, lines[i]))
            i += 1
        sections.append(section)
    return before, sections


def _markdown_text(lines: _Lines) -> tuple[str, _Lines]:
    """A beat's text (the quote, else the first paragraph) and the lines that are not in it."""
    quote: list[str] = []
    rest: _Lines = []
    in_quote = False
    for number, line in lines:
        quoted = re.match(r"[ \t]*>[ \t]?", line)
        in_quote = quoted is not None or (in_quote and bool(line.strip()) and not _is_page_line(line, True))
        if in_quote:
            quote.append(line[quoted.end() if quoted else 0 :])
        else:
            rest.append((number, line))
    text = _joined(quote, True)
    return (text, rest) if text else _first_paragraph(rest, True)


def _first_paragraph(lines: _Lines, markdown: bool) -> tuple[str, _Lines]:
    start = next((i for i, (_, line) in enumerate(lines) if line.strip()), len(lines))
    paragraph: list[str] = []
    for _, line in lines[start:]:
        if not line.strip() or _is_page_line(line, markdown):
            break
        paragraph.append(line)
    return _joined(paragraph, markdown), lines[start + len(paragraph) :]


def _plain_page_text(section: _Section) -> tuple[str, _Lines]:
    """:func:`_markdown_text` for a plain-text page."""
    lines = section.lines
    if len(lines) > 1 and source_hash(lines[1][1]) == section.mark:
        text, rest = lines[1][1], lines[2:]
        return text, _without(_TEXT_VOICE_GETS, rest)
    return _first_paragraph(_without(_TEXT_VOICE_GETS, lines), False)


def _without(pattern: re.Pattern[str], lines: _Lines) -> _Lines:
    """``lines`` with each paragraph's match of ``pattern`` blanked."""
    out: _Lines = []
    i = 0
    while i < len(lines):
        count = max(1, len(_paragraph(line for _, line in itertools.islice(lines, i, None))))
        text = pattern.sub(lambda m: "\n" * m[0].count("\n"), "\n".join(line for _, line in lines[i : i + count]))
        out += [(number, line) for (number, _), line in zip(lines[i : i + count], text.split("\n"))]
        i += count
    return out


def _is_heading(line: str, markdown: bool) -> bool:
    return (_MARKDOWN_HEADING if markdown else _TEXT_HEADING).fullmatch(line) is not None


def _is_page_line(line: str, markdown: bool) -> bool:
    """Whether ``line`` is one the page has besides the beats: a heading, or what the voice gets."""
    return _is_heading(line, markdown) or (markdown and _MARKDOWN_VOICE_GETS.match(line) is not None)


def _ignored(lines: _Lines, markdown: bool) -> Iterator[IgnoredText]:
    """The paragraphs of ``lines`` that the page did not have when it was written."""
    i = 0
    while i < len(lines):
        paragraph = lines[i : i + max(1, len(_paragraph(line for _, line in itertools.islice(lines, i, None))))]
        i += len(paragraph)
        while paragraph:
            if markdown and _MARKDOWN_VOICE_GETS.match(paragraph[0][1]):
                break   # wrapped or not, it is the whole paragraph
            if len(paragraph) > 1 and _TITLE_RULE.fullmatch(paragraph[1][1]):
                paragraph = paragraph[2:]
            elif _is_heading(paragraph[0][1], markdown):
                paragraph = paragraph[1:]
            else:
                count = next((k for k, (_, line) in enumerate(paragraph) if k and _is_page_line(line, markdown)), len(paragraph))
                text = _joined([line for _, line in paragraph[:count]], markdown)
                if text:
                    yield IgnoredText(paragraph[0][0], text)
                paragraph = paragraph[count:]


def read_page(text: str) -> EditedPage:
    """The beats of a page of ``vidgen script``, Markdown or plain text, edited or not. A page
    without beats, or with a beat twice, raises :class:`VidgenError`."""
    lines = text.splitlines()
    markdown = _TEXT_FACTS.search(text) is None
    before, sections = _sections(lines, markdown)
    if not sections:
        raise VidgenError("no beat found; give a page that `vidgen script --output` wrote, with the line above each text that names its beat")
    beats: dict[str, PageBeat] = {}
    ignored: list[IgnoredText] = []
    summary = _SUMMARY.search("\n".join(line for _, line in before))
    ignored += _ignored(_summary_blanked(before), markdown)
    for section in sections:
        if section.id in beats:
            raise VidgenError(f"beat '{section.id}' is on the page twice (lines {beats[section.id].line} and {section.line}); leave one")
        beat_text, rest = _markdown_text(section.lines) if markdown else _plain_page_text(section)
        beats[section.id] = PageBeat(section.id, beat_text, section.mark, section.line)
        ignored += _ignored(rest, markdown)
    variant = _SUMMARY_VARIANT.search(summary[0]) if summary is not None else None
    return EditedPage(variant[1].replace("\\", "") if variant else None, summary is not None, tuple(beats.values()), tuple(ignored))


def _summary_blanked(before: _Lines) -> _Lines:
    text = _SUMMARY.sub(lambda m: "\n" * m[0].count("\n"), "\n".join(line for _, line in before), count=1)
    return [(number, line) for (number, _), line in zip(before, text.split("\n"))]


#: What a word processor saves; its text is not in the file as text.
_DOCUMENT_SUFFIXES = (".doc", ".docx", ".odt", ".pages", ".pdf", ".rtf")


def load_page(path: Path) -> EditedPage:
    """:func:`read_page` of the file at ``path``."""
    if path.suffix.lower() in _DOCUMENT_SUFFIXES:
        raise VidgenError(f"{path}: vidgen does not read {path.suffix.lower()} files; save it as .md or .txt")
    text = read_user_text(path)
    try:
        return read_page(text)
    except VidgenError as exc:
        raise VidgenError(f"{path}: {exc}") from None


# ----- comparing it with the project ---------------------------------------------------------------

_QUOTES = str.maketrans({**dict.fromkeys("“”„‟", '"'), **dict.fromkeys("‘’‚‛‹›", "'"), "…": "..."})
_GUILLEMETS = re.compile(r"«\s*|\s*»")
_SPACE_BY_CJK = re.compile(rf"(?<=[{CJK}])\s+|\s+(?=[{CJK}])")


def _plain(text: str) -> str:
    """``text`` as compared: spaces, the style of its quotes and ``…`` make no difference."""
    return _SPACE_BY_CJK.sub("", _GUILLEMETS.sub('"', one_line_text(text)).translate(_QUOTES))


def _edit_state(old: str, beat: PageBeat) -> EditState:
    if _plain(beat.text) == _plain(old):
        return "unchanged"
    if not take_out_sounds(beat.text)[0].strip():
        return "empty"
    if beat.mark is None:
        return "unmarked"
    if beat.mark == source_hash(old):
        return "changed"
    return "edited_in_project" if beat.mark in (source_hash(beat.text), source_hash(_plain(beat.text))) else "conflict"


def _with_sounds(text: str, sounds: Sequence[VoiceSound]) -> str:
    """``text`` with the markers of ``sounds`` after as many words as before, at most at its end."""
    words = text.split()
    for sound in reversed(sounds):
        words.insert(min(sound.word, len(words)), f"[{sound.kind}]")
    return " ".join(words)


def _spoken(project: Project, beat: BeatConfig, text: str) -> str:
    """What the voice gets for ``beat`` with ``text``; its voice sounds, which the page does not
    show, stay unless ``text`` has its own."""
    kept = () if take_out_sounds(text)[1] else beat.voice_sounds
    return project.spoken(BeatConfig(id=beat.id, text=_with_sounds(text, kept))).spoken


def compare_page(project: Project, page: EditedPage) -> PageComparison:
    """Each beat's text on ``page`` against ``project``'s."""
    if page.names_variant and page.variant != project.variant:
        if page.variant is None:
            raise VidgenError("this page is of the video without a variant; leave out --variant")
        raise VidgenError(f"this page is of variant '{page.variant}'; add --variant {page.variant}")
    configs = {beat.id: beat for _, beat in project.beats()}
    on_page = {beat.id: beat for beat in page.beats}
    edits = []
    for beat in narration_script(project).beats:
        config, old, edited = configs[beat.id], one_line_text(beat.text), on_page.get(beat.id)
        state = _edit_state(old, edited) if edited is not None else "missing"
        source = on_page.get(beat.copy_of) if beat.copy_of is not None else None
        if edited is not None and beat.copy_of is not None and state in NEW_TEXT_STATES and (
            source is None or _plain(source.text) != _plain(edited.text)
        ):
            state = "copy"
        characters, own_recording = 0, False
        if edited is not None and state in NEW_TEXT_STATES and beat.copy_of is None:   # a copy gets its source's audio
            spoken = _spoken(project, config, edited.text)
            if spoken != one_line_text(project.spoken(config).spoken):
                own_recording = beat.state == "own" or beat.unimported
                characters = 0 if own_recording else len(spoken)
        edits.append(BeatEdit(
            beat.id, state, beat.speaker, old, edited.text if edited is not None else None, characters, own_recording,
            beat.copy_of, bool(config.voice_sounds) or config.marked_text != config.text,
        ))
    edits += [BeatEdit(beat.id, "unknown", None, None, beat.text) for beat in page.beats if beat.id not in configs]
    return PageComparison(tuple(edits), page.ignored)


# ----- the report ----------------------------------------------------------------------------------

_STATE_NOTES: dict[EditState, str] = {
    "changed": "changed",
    "edited_in_project": "changed in the project since the page was written, not on the page",
    "conflict": "conflict: changed on the page, and in the project since the page was written",
    "unmarked": "differs; the page has lost the #mark that tells whether the project changed too",
    "empty": "no text on the page; the beat stays as it is",
    "unknown": "the project has no such beat",
    "missing": "not on the page; the beat stays as it is",
}


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _edit_lines(edit: BeatEdit) -> Iterator[str]:
    note = f"cold-open copy: edit {edit.copy_of} instead" if edit.state == "copy" else _STATE_NOTES[edit.state]
    if edit.own_recording:
        note += "; your own recording: record again"
    elif edit.characters:
        note += f"; {_count(edit.characters, 'character')}"
    elif edit.state in NEW_TEXT_STATES:
        note += f"; gets the audio of {edit.copy_of}" if edit.copy_of is not None else "; the voice says the same"
    yield f"{edit.beat}{f' ({one_line(edit.speaker)})' if edit.speaker is not None else ''}: {note}"
    if edit.state in ("empty", "missing"):
        return
    old, new = ("old", "new") if edit.state == "changed" else ("project", "page")
    if edit.old is not None:
        yield f"  {old}: {one_line(edit.old)}"
    yield f"  {new}: {one_line(edit.new or '')}"
    if edit.has_marks and edit.state in NEW_TEXT_STATES:
        yield "  its text in the project also has marks the page leaves out ([laugh], *word*): keep them"


def comparison_report(comparison: PageComparison) -> str:
    """The comparison for a terminal: every beat that is not unchanged, then what is to be voiced."""
    counts = Counter(edit.state for edit in comparison.beats)
    lines = [line for edit in comparison.beats if edit.state != "unchanged" for line in _edit_lines(edit)]
    lines += [f"line {ignored.line}: ignored: {one_line(ignored.text)}" for ignored in comparison.ignored]
    states = ", ".join(f"{counts[state]} {state.replace('_', ' ')}" for state in get_args(EditState) if counts[state])
    lines.append(f"{_count(len(comparison.beats), 'beat')}: {states}")
    voiced = sum(1 for edit in comparison.beats if edit.characters)
    own = sum(edit.own_recording for edit in comparison.beats)
    lines.append(
        f"to voice again: at most {_count(comparison.characters, 'character')} in {_count(voiced, 'beat')}"
        + (f"; to record again: {_count(own, 'beat')}" if own else "")
    )
    return "\n".join(lines)
