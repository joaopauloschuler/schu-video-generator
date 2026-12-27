"""The whole narration on one page (``vidgen script``): to approve the words before ``vidgen tts``
is paid for, or to read them aloud before ``vidgen narration import``.

:func:`narration_script` collects the data, :func:`markdown_page` and :func:`text_page` write it
out; :mod:`vidgen.narration_edit` reads an edited page back.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from vidgen.chapter_export import clean_title
from vidgen.chapters import chapter_marks
from vidgen.delivery import cold_open_sources
from vidgen.errors import VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.output_guard import refuse_replacing_used_file
from vidgen.project import Project
from vidgen.text_units import CJK, estimated_words
from vidgen.transcripts import NARRATOR
from vidgen.translation import source_hash
from vidgen.tts.cache import AudioState, audio_status, import_sources
from vidgen.videoplan import beat_seconds
from vidgen.voices import DEFAULT_VOICE, beat_voice_names, speaker_label

#: How the page names each audio state.
_STATES: dict[AudioState, str] = {
    "ok": "recorded",
    "own": "recorded by you",
    "stale": "recorded with an older text or voice",
    "missing": "not recorded yet",
}
_UNIMPORTED = "recorded by you but not imported yet"

#: What a beat's line of facts can say about its audio.
AUDIO_STATE_TEXTS = (*_STATES.values(), _UNIMPORTED)


@dataclass(frozen=True)
class ScriptBeat:
    """A beat on the page: ``voice`` its voice's name (``default``: the base voice), ``spoken``
    what the voice gets when that is not ``text``, ``seconds`` its recording's length or, when
    ``state`` is ``missing``, the estimate from its words, ``unimported`` whether a recording of the
    author's waits for ``vidgen narration import``, ``copy_of`` the beat a cold open repeats."""

    id: str
    voice: str
    speaker: str
    text: str
    spoken: str | None
    words: int
    seconds: float
    state: AudioState
    text_changed: bool
    unimported: bool
    copy_of: str | None


@dataclass(frozen=True)
class ScriptScene:
    """A scene on the page: ``chapter`` the chapter it belongs to, ``chapter_heading`` that
    chapter with its number when it starts here. A silent scene is listed only for its heading."""

    id: str
    type: str
    chapter: str | None
    chapter_heading: str | None
    beats: tuple[ScriptBeat, ...]


@dataclass(frozen=True)
class NarrationScript:
    """The narration of a project (with its variant). ``seconds`` is speech only, without pauses."""

    title: str
    variant: str | None
    language: str | None
    words: int
    seconds: float
    scenes: tuple[ScriptScene, ...]

    @property
    def beats(self) -> list[ScriptBeat]:
        """Every beat, in video order."""
        return [beat for scene in self.scenes for beat in scene.beats]

    @property
    def counts(self) -> dict[AudioState, int]:
        """How many beats are in each audio state."""
        counts = Counter(beat.state for beat in self.beats)
        return {state: counts[state] for state in _STATES}


def narration_script(project: Project) -> NarrationScript:
    """The narration of ``project``, in video order; calls no voice service and needs no key."""
    config = project.config
    voices, copies = beat_voice_names(config), cold_open_sources(project)
    statuses = {status.beat_id: status for status in audio_status(project)}
    waiting = import_sources(project, statuses.values())
    marks = {mark.scene: mark for mark in chapter_marks(config.scenes)}
    chapter: str | None = None
    scenes = []
    for scene in config.scenes:
        heading = None
        if scene.id in marks:
            mark = marks[scene.id]
            chapter = clean_title(mark.title)
            heading = chapter if mark.number is None else f"{mark.number} · {chapter}"
        beats = []
        for beat in scene.beats:
            spoken, status, voice = project.spoken(beat), statuses[beat.id], voices[beat.id]
            beats.append(ScriptBeat(
                id=beat.id, voice=voice or DEFAULT_VOICE, speaker=speaker_label(config, voice) or NARRATOR,
                text=beat.text, spoken=spoken.spoken if spoken.changed else None,
                words=max(1, round(estimated_words(beat.text))),   # a short Japanese word counts as less than half of one
                seconds=beat_seconds(project, beat.id, beat.text),
                state=status.state, text_changed=status.text_changed, unimported=beat.id in waiting, copy_of=copies.get(beat.id),
            ))
        if beats or heading is not None:
            scenes.append(ScriptScene(scene.id, scene.type, chapter, heading, tuple(beats)))
    return NarrationScript(
        title=config.title, variant=project.variant, language=config.language,
        words=round(sum(estimated_words(beat.text) for _, beat in project.beats())),
        seconds=sum(beat.seconds for scene in scenes for beat in scene.beats), scenes=tuple(scenes),
    )


# ----- the page ----------------------------------------------------------------------------------


def one_line_text(text: str) -> str:
    """``text`` as the page shows it: on one line, runs of whitespace one space."""
    return " ".join(text.split())


_QUOTES = str.maketrans({**dict.fromkeys("“”„‟", '"'), **dict.fromkeys("‘’‚‛‹›", "'"), "…": "..."})
_GUILLEMETS = re.compile(r"«\s*|\s*»")
_SPACE_BY_CJK = re.compile(rf"(?<=[{CJK}])\s+|\s+(?=[{CJK}])")


def compared_text(text: str) -> str:
    """``text`` without what an editor changes by itself: spaces, the style of its quotes and ``…`` for ``...``."""
    return _SPACE_BY_CJK.sub("", _GUILLEMETS.sub('"', one_line_text(text)).translate(_QUOTES))


def text_mark(text: str) -> str:
    """The hash on the page that tells whether a beat's text is still the one the page was written with."""
    return source_hash(compared_text(text))


def _minutes(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _state_text(beat: ScriptBeat) -> str:
    return _UNIMPORTED if beat.state == "missing" and beat.unimported else _STATES[beat.state]


def _summary(script: NarrationScript) -> list[str]:
    """The lines under the title: how much there is to say and how much of it is recorded."""
    beats = script.beats
    if not beats:
        return ["This video has no narration: none of its scenes has beats."]
    counts = Counter(_state_text(beat) for beat in sorted(beats, key=lambda beat: list(_STATES).index(beat.state)))
    states = ", ".join(f"{count} {state}" for state, count in counts.items())
    estimated = "; estimated from the words where not recorded" if script.counts["missing"] else ""
    return [
        *([f"Language: {script.language}"] if script.language else []),
        *([f"Variant: {script.variant}"] if script.variant else []),
        f"Words: {script.words}",
        f"Speech: about {_minutes(script.seconds)}, without the pauses between the beats{estimated}",
        f"Beats: {len(beats)} ({states})",
    ]


def _details(beat: ScriptBeat, speaker: str, as_id: Callable[[str], str]) -> str:
    """The one line of facts above a beat's text; its last, the text's hash, tells an edit of the page from one of the project."""
    source = f"{'estimated, ' if beat.state == 'missing' else ''}{_state_text(beat)}{', says an older text' if beat.text_changed else ''}"
    parts = [speaker, as_id(beat.id), f"{beat.words} word{'' if beat.words == 1 else 's'}", f"{beat.seconds:.1f} s {source}"]
    if beat.copy_of is not None:
        parts.append(f"copy of {as_id(beat.copy_of)}")
    parts.append(f"#{text_mark(beat.text)}")
    return " · ".join(parts)


def markdown_text(text: str) -> str:
    """``text`` on one line, escaped so that Markdown shows its characters as they are."""
    escaped = re.sub(r"([\\`*_#<\[~$]|&(?=#?\w+;))", r"\\\1", one_line_text(text))
    return re.sub(r"^(\d+(?=[.)](?: |$))|(?=[-+>]))", r"\1\\", escaped)   # a list or a quote at the start


def _markdown_code(name: str) -> str:
    return f"`{name}`"


def markdown_page(script: NarrationScript) -> str:
    """The script as Markdown: each beat's text a quote under its line of facts."""
    summary = _summary(script)
    blocks = [f"# {markdown_text(script.title)}", "\n".join(f"- {line}" for line in summary) if script.beats else summary[0]]
    for scene in script.scenes if script.beats else ():
        if scene.chapter_heading is not None:
            blocks.append(f"## {markdown_text(scene.chapter_heading)}")
        if scene.beats:
            blocks.append(f"### Scene {_markdown_code(scene.id)} ({_markdown_code(scene.type)})")
        for beat in scene.beats:
            blocks += [_details(beat, f"**{markdown_text(beat.speaker)}**", _markdown_code), f"> {markdown_text(beat.text)}"]
            if beat.spoken is not None:
                blocks.append(f"The voice gets: {markdown_text(beat.spoken)}")
    return "\n\n".join(blocks) + "\n"


def text_page(script: NarrationScript) -> str:
    """The script as plain text: each beat's text under its line of facts in square brackets."""
    title = one_line_text(script.title)
    blocks = [f"{title}\n{'=' * len(title)}", "\n".join(_summary(script))]
    for scene in script.scenes if script.beats else ():
        if scene.chapter_heading is not None:
            blocks.append(f"== {scene.chapter_heading} ==")
        if scene.beats:
            blocks.append(f"Scene {scene.id} ({scene.type})")
        for beat in scene.beats:
            spoken = [] if beat.spoken is None else [f"(The voice gets: {one_line_text(beat.spoken)})"]
            blocks.append("\n".join([f"[{_details(beat, one_line_text(beat.speaker), str)}]", one_line_text(beat.text), *spoken]))
    return "\n\n".join(blocks) + "\n"


#: ``--format`` -> the page's writer.
PAGE_FORMATS: dict[str, Callable[[NarrationScript], str]] = {"md": markdown_page, "txt": text_page}

#: What the name of a written page ends in.
PAGE_SUFFIXES = (".md", ".txt")


def script_page(script: NarrationScript, page_format: str | None = None, output: Path | None = None) -> str:
    """The page in ``page_format``; without one, plain text for an ``output`` ending in ``.txt``, else Markdown."""
    by_name = "txt" if output is not None and output.suffix.lower() == ".txt" else "md"
    return PAGE_FORMATS[page_format or by_name](script)


def write_script_page(project: Project, page: str, output: Path) -> None:
    """Write ``page`` to ``output``, a ``.md`` or ``.txt`` file (so never a recording, a config or a
    translation), replacing any file there that the project does not use."""
    if output.is_dir():
        raise VidgenError(f"{output} is a folder; give --output a file name, e.g. script.md")
    if output.suffix.lower() not in PAGE_SUFFIXES:
        raise VidgenError(f"{output.name}: give --output a name ending in {' or '.join(PAGE_SUFFIXES)}, e.g. script.md")
    refuse_replacing_used_file(project, output)
    write_text_atomic(output, page)
