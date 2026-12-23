"""Song lyrics from an ``.lrc`` file, timed to the video's music (the ``lyrics`` overlay).

An LRC file has one timed line per sung line: ``[mm:ss.xx] text``. The times count from the start
of the song; :func:`lyric_cues` turns them into video times from where the ``music:`` cue starts
in the planned timeline (:mod:`vidgen.videoplan`) and where in the song it starts.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from vidgen.errors import VidgenError
from vidgen.music import cue_scene_range, source_kind

if TYPE_CHECKING:
    from vidgen.config import MusicCue
    from vidgen.project import Project
    from vidgen.videoplan import VideoPlan

#: Seconds the song's last line stays when no empty timed line ends it.
LAST_LINE_SECONDS = 5.0

#: A time as written between brackets: minutes, seconds, and tenths, hundredths or thousandths.
_TIME = re.compile(r"(\d+):(\d{1,2})(?:\.(\d{1,3}))?")
#: What is meant as a time (and is an error when it is none).
_TIMELIKE = re.compile(r"\s*\d+:")
#: A bracketed part at the start of a line: a time stamp or a tag (``[ar: Artist]``).
_BRACKETS = re.compile(r"\[([^\]]*)\]\s*")
#: A tag's name and value.
_TAG = re.compile(r"([A-Za-z#][^:]*):(.*)")
#: A time stamp inside a line's text, before the word it times.
_WORD_STAMP = re.compile(r"<(\d+:[^<>]*)>|\[(\d+:[^\[\]]*)\]")


@dataclass(frozen=True)
class LyricLine:
    """A line of the song: ``start`` in seconds of the song and its ``text`` (empty: nothing is
    sung from then on). ``stamps``: the file's word times, each the index in ``text`` of the
    character it stands before (``len(text)``: the end of the last word) and its seconds."""

    start: float
    text: str
    stamps: tuple[tuple[int, float], ...] = ()


def _milliseconds(written: str) -> int:
    """A time stamp's milliseconds; ``ValueError`` says what is wrong with it."""
    match = _TIME.fullmatch(written.strip())
    if match is None:
        raise ValueError(f"bad time stamp {written!r}; write mm:ss.xx, such as 01:23.45")
    minutes, seconds, fraction = match.groups()
    if int(seconds) >= 60:
        raise ValueError(f"bad time stamp {written!r}: its seconds must be below 60")
    return (int(minutes) * 60 + int(seconds)) * 1000 + int((fraction or "").ljust(3, "0"))


def _offset(written: str) -> int:
    """The milliseconds of an ``[offset:]`` tag; ``ValueError`` when it is no whole number."""
    try:
        return int(written)
    except ValueError:
        raise ValueError(f"bad offset {written!r}; write milliseconds, such as [offset:+500]") from None


def _timed_text(written: str) -> tuple[str, list[tuple[int, int]]]:
    """A line's text without its word stamps, single-spaced, and the stamps as (index in the text
    of the next character that is no space, milliseconds)."""
    text = ""
    stamps = []
    at = 0
    for match in [*_WORD_STAMP.finditer(written), None]:
        piece = re.sub(r"\s+", " ", written[at : match.start() if match else None])
        text += piece.lstrip() if not text or text.endswith(" ") else piece
        if match is not None:
            stamps.append((len(text), _milliseconds(match[1] or match[2])))
            at = match.end()
    text = text.rstrip()
    return text, [(min(k + (text[k : k + 1] == " "), len(text)), ms) for k, ms in stamps]


def parse_lrc(text: str, name: str) -> list[LyricLine]:
    """The timed lines of an LRC file's ``text``, in the order of the song. A line with several
    stamps is sung at each; ``[offset:+500]`` (milliseconds) moves all times earlier; other tags
    are ignored. Problems raise :class:`VidgenError` naming the file ``name`` and the line."""
    offset = 0
    found: dict[int, tuple[str, list[tuple[int, int]], int]] = {}   # start in ms -> text, word stamps, file line
    for number, line in enumerate(text.splitlines(), start=1):
        where = f"{name} line {number}"
        rest = line.strip()
        starts: list[int] = []
        try:
            while (part := _BRACKETS.match(rest)) is not None:
                tag = _TAG.fullmatch(part[1].strip())
                if _TIMELIKE.match(part[1]):
                    starts.append(_milliseconds(part[1]))
                elif tag is not None and not starts and part.end() == len(rest):
                    if tag[1].strip().lower() == "offset":
                        offset = _offset(tag[2].strip())
                else:
                    break   # brackets that are part of the text
                rest = rest[part.end() :]
            words, stamps = _timed_text(rest)
        except ValueError as exc:
            raise VidgenError(f"{where}: {exc}") from None
        if not starts:
            if words:
                raise VidgenError(f"{where}: no time stamp before {words!r}; write [mm:ss.xx] at the start of the line")
            continue
        times = [starts[0], *(ms for _, ms in stamps)]
        if times != sorted(times):
            raise VidgenError(f"{where}: its word times go back (each must be at or after the one before it)")
        for start in dict.fromkeys(starts):
            before = found.get(start)
            if before is not None and before[0] and words:
                raise VidgenError(f"{where}: starts at the same time as line {before[2]}; put both texts in one line or change a time")
            if before is None or words:
                found[start] = (words, [(k, ms + start - starts[0]) for k, ms in stamps], number)
    if not any(words for words, _, _ in found.values()):
        raise VidgenError(f"{name}: no timed lines; a line looks like [00:12.50] Twinkle, twinkle, little star")
    return [
        LyricLine((start - offset) / 1000, words, tuple((k, (ms - offset) / 1000) for k, ms in stamps))
        for start, (words, stamps, _) in sorted(found.items())
    ]


def lyrics_music(project: Project) -> MusicCue:
    """The one music cue lyrics can follow: an audio file played once. :class:`VidgenError` says
    what to change when the video's music is something else."""
    config = project.config
    cues = config.music_cues
    if not cues:
        raise VidgenError("lyrics follow the music: add music: {source: SONG.mp3, loop: false}")
    if len(cues) > 1:
        raise VidgenError(f"lyrics need exactly one music cue (this video has {len(cues)})")
    kind = source_kind(cues[0], project.root)
    if kind != "file":
        plays = {"bed": "a built-in bed", "composed": "composed music", "score": "a score"}[kind]
        raise VidgenError(f"lyrics need an audio file as music, not {plays} ({cues[0].label})")
    if cues[0].loop:
        raise VidgenError("lyrics need music.loop: false")
    return cues[0]


def song_window(plan: VideoPlan, cue: MusicCue) -> tuple[float, float]:
    """The video seconds (start, end) of the scenes ``cue`` plays over, as the mix places it."""
    ids = [scene.id for scene in plan.project.config.scenes]
    first, last = cue_scene_range(cue, ids)
    return plan.scene_start(ids[first]), plan.duration if last == len(ids) - 1 else plan.scene(ids[last]).end


@dataclass(frozen=True)
class LyricCue:
    """A line of the song in the video: sung from ``start`` to ``end`` (video seconds; both may
    lie outside the :func:`song_window` when the music starts or stops inside the line)."""

    line: LyricLine
    start: float
    end: float


def lyric_cues(lines: Sequence[LyricLine], plan: VideoPlan, cue: MusicCue, offset: float = 0.0) -> list[LyricCue]:
    """The lines sung while ``cue`` plays, each until the next line starts (the song's last one
    for :data:`LAST_LINE_SECONDS`); ``offset`` seconds later than the file says."""
    window_start, window_end = song_window(plan, cue)
    shift = window_start - cue.start + offset   # song seconds -> video seconds
    out = []
    for k, line in enumerate(lines):
        start = line.start + shift
        end = lines[k + 1].start + shift if k + 1 < len(lines) else start + LAST_LINE_SECONDS
        if line.text and start < window_end and end > window_start:
            out.append(LyricCue(line, start, end))
    return out
