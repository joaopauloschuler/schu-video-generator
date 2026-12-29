"""SRT subtitles from beat timings.

Each beat becomes one or more cues, cut at natural phrase boundaries into at most ``max_lines``
lines of ``width`` characters (a Chinese or Japanese one counts as two) by :func:`vidgen.cues.segment_cues` — the same cutting the burned-in
``captions`` overlay uses, so both show the same pieces. A cue starts when its first word is
spoken (the beat's first cue at the beat's start) and lasts until the next one; word times come
from :func:`vidgen.speech.beat_word_times` (the TTS alignment, else an estimate within the
MP3's speech, else over the beat). Cue ends are beat ends (the narration), not including the
silence pad after a beat; where the next beat starts before that, they end with the speech or at
that start (:func:`vidgen.cues.caption_ends`). Where a beat overlaps the one before both beats'
cues have one line each and overlap in time: players show them together, one above the other.
Where a beat interrupts the one before, that line's cues end at the cut.

``subtitles.file`` adds the cues of an SRT file, at seconds of the film (:func:`file_cues`,
:func:`with_file_cues`); :func:`write_subtitles` writes such a file from a script's rows.
"""

from __future__ import annotations

import itertools
import logging
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from vidgen.cues import caption_cues, caption_ends, overlapping_beats, split_cues
from vidgen.errors import VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.pronunciation import Pronunciation, Spoken
from vidgen.speech import WordTime, beat_word_times
from vidgen.text_units import text_columns
from vidgen.voices import speaker_prefix

if TYPE_CHECKING:
    from vidgen.project import Project

log = logging.getLogger("vidgen.subtitles")

LINE_WIDTH = 42
MAX_LINES = 2
#: A ``<`` that a later ``>`` closes: players may take what is between for a tag and drop it.
_TAG_START = re.compile(r"<(?=[^>]*>)")
#: What makes it text: an invisible word joiner (U+2060) after the ``<``.
_TAG_START_AS_TEXT = "<\u2060"
#: The time line of a block: hours may be left out, and what follows the times (a position) is not read.
_BLOCK_TIMES = re.compile(r"\s*(?:(\d+):)?(\d{1,2}):(\d{1,2})[,.](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{1,2})[,.](\d{1,3})(?:\s.*)?")
#: Formatting in the text of a block (``<i>``, ``{\an8}``), which a cue does not keep.
_FORMATTING = re.compile(r"</?(?:i|b|u|s|font)\b[^>\n]*>|\{\\[^}\n]*\}", re.IGNORECASE)
#: How long a row without an ``end`` is shown: at this many characters a second, at least the seconds below.
READING_CHARACTERS_PER_SECOND = 15.0
MIN_READING_SECONDS = 1.0
#: The keys of a row of :func:`write_subtitles`.
_ROW_KEYS = ("at", "text", "end", "who")


class Cue(NamedTuple):
    """One subtitle: absolute start/end in seconds and its text (lines joined by ``\\n``)."""

    start: float
    end: float
    text: str


def split_text(text: str, width: int = LINE_WIDTH, max_lines: int = MAX_LINES, language: str | None = None) -> list[str]:
    """Split ``text`` into cue texts of at most ``max_lines`` lines of ``width`` characters
    (breaking by the rules of ``language``)."""
    return ["\n".join(lines) for lines in split_cues(text, width, max_lines, language=language)]


def beat_cues(
    start: float,
    end: float,
    text: str,
    width: int = LINE_WIDTH,
    max_lines: int = MAX_LINES,
    words: list[WordTime] | None = None,
    speaker: str | None = None,
    language: str | None = None,
    cut: bool = False,
) -> list[Cue]:
    """Cues for one beat spanning ``start``..``end``, timed by its ``words`` (default: estimated
    over the beat); with ``speaker`` the first cue starts with ``"<speaker>:"``; ``language``
    (BCP-47, ``None``: English) chooses where cues break; ``cut``: the line is cut off
    at ``end`` (:func:`vidgen.cues.caption_cues`)."""
    prefix = speaker_prefix(speaker) if speaker else ""
    cues = caption_cues(
        text, start, end, words=words, max_width=float(width), max_lines=max_lines, prefix=prefix, language=language, cut=cut
    )
    return [Cue(c.start, c.end, c.text) for c in cues]


def cues_from_timings(
    timings: dict,
    audio_dir: Path | None = None,
    pronunciation: Pronunciation | None = None,
    speakers: Mapping[str, str] | None = None,
    language: str | None = None,
    spoken: Mapping[str, Spoken] | None = None,
    interrupted: Mapping[str, float] | None = None,
    speech_dir: Path | None = None,
) -> list[Cue]:
    """All cues of a combined ``timings.json`` mapping (beat times are absolute); with
    ``audio_dir``, word times come from the beats' MP3s and alignments there. The cues show the
    written text; with ``pronunciation`` (the project's) the words are timed by their spoken
    form, which is what the MP3s say; ``spoken`` (beat id -> what the TTS got,
    :meth:`vidgen.project.Project.spoken`, voice sounds included) wins over it for its beats. ``speakers`` (beat id -> label, see
    :meth:`vidgen.project.Project.speaker_tags`) names the speaker before those beats.
    ``language`` (default: the timings' ``language``, else English) chooses the break rules.
    ``interrupted`` (beat id -> the full length of its line,
    :meth:`vidgen.project.Project.interrupted_lines`): these beats end at a cut; their words are
    timed over the full line and the cues after the cut are left out. ``speech_dir`` (default:
    ``audio_dir``): the MP3s that say where a line ends under the next one; give it alone for
    translated texts, whose words these MP3s do not say."""
    cues: list[Cue] = []
    speakers = speakers or {}
    interrupted = interrupted or {}
    if language is None:
        language = timings.get("language")
    for scene in timings["scenes"]:
        ends = caption_ends([(beat["id"], beat["start"], beat["end"]) for beat in scene["beats"]], speech_dir or audio_dir)
        crowded = overlapping_beats([(beat["start"], end) for beat, end in zip(scene["beats"], ends)])
        for k, beat in enumerate(scene["beats"]):
            words = None
            line_end = max(beat["end"], beat["start"] + interrupted.get(beat["id"], 0.0))
            cut = line_end > beat["end"] + 1e-6
            if audio_dir is not None or cut:
                said = spoken.get(beat["id"]) if spoken is not None else None
                if said is None and pronunciation is not None:
                    said = pronunciation.apply(beat["text"])
                words = beat_word_times(audio_dir, beat["id"], beat["text"], beat["start"], line_end, said, language, units=True)
            lines = 1 if k in crowded else MAX_LINES   # two overlapping lines show one line each
            cues.extend(
                beat_cues(
                    beat["start"], ends[k], beat["text"], max_lines=lines, words=words, speaker=speakers.get(beat["id"]),
                    language=language, cut=cut,
                )
            )
    return sorted(cues, key=lambda cue: cue.start)


def _milliseconds(seconds: float) -> int:
    """``seconds`` as a subtitle file holds them; times that are equal in it are the same moment."""
    return round(seconds * 1000)


def format_time(seconds: float) -> str:
    """SRT timestamp ``HH:MM:SS,mmm``."""
    ms = max(0, _milliseconds(seconds))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def format_srt(cues: Iterable[Cue]) -> str:
    """SRT document text: numbered from 1, blank line between cues; text in angle brackets
    (``vector<int>``) is kept from being read as a tag by a word joiner after the ``<``."""
    blocks = [
        f"{i}\n{format_time(cue.start)} --> {format_time(cue.end)}\n{_TAG_START.sub(_TAG_START_AS_TEXT, cue.text)}\n"
        for i, cue in enumerate(cues, start=1)
    ]
    return "\n".join(blocks)


def write_srt(
    path: Path,
    timings: dict,
    audio_dir: Path | None = None,
    pronunciation: Pronunciation | None = None,
    speakers: Mapping[str, str] | None = None,
    language: str | None = None,
    spoken: Mapping[str, Spoken] | None = None,
    interrupted: Mapping[str, float] | None = None,
) -> list[Cue]:
    """Write the SRT for a combined timings mapping as UTF-8 (word times from ``audio_dir``,
    ``pronunciation`` and ``spoken``, speaker names ``speakers``, cue breaks for ``language``, ``interrupted`` lines, see
    :func:`cues_from_timings`); returns the cues."""
    cues = cues_from_timings(timings, audio_dir, pronunciation, speakers, language, spoken, interrupted)
    write_text_atomic(path, format_srt(cues))
    return cues


# ----- subtitles from a file -------------------------------------------------------------------------


def _seconds(hours: str | None, minutes: str, seconds: str, fraction: str) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(fraction.ljust(3, "0")) / 1000


def parse_srt(text: str) -> list[Cue]:
    """The cues of an SRT document, in its order and without formatting; :class:`VidgenError` naming
    the first block (counted from 1) that is not a time line and a text."""
    cues: list[Cue] = []
    lines = enumerate(text.splitlines(), start=1)
    blocks = [list(group) for has_text, group in itertools.groupby(lines, key=lambda line: bool(line[1].strip())) if has_text]
    for number, block in enumerate(blocks, start=1):
        if len(block) > 1 and block[0][1].strip().isdigit():
            block = block[1:]
        (line_number, line), rest = block[0], block[1:]
        where = f"block {number} (line {line_number})"
        times = _BLOCK_TIMES.fullmatch(line)
        if times is None:
            raise VidgenError(f"{where}: expected times such as '00:00:01,000 --> 00:00:02,500', not {line.strip()!r}")
        parts = times.groups()
        start, end = _seconds(*parts[:4]), _seconds(*parts[4:])
        if end <= start:
            raise VidgenError(f"{where}: it ends at {format_time(end)}, not after its start at {format_time(start)}")
        shown = _clean_text(_FORMATTING.sub("", "\n".join(line for _, line in rest)).replace(_TAG_START_AS_TEXT, "<"))
        if not shown:
            raise VidgenError(f"{where}: it has no text")
        cues.append(Cue(start, end, shown))
    return cues


def read_srt(path: Path) -> list[Cue]:
    """:func:`parse_srt` of a UTF-8 file; :class:`VidgenError` (without the file's name) when it cannot be read."""
    if path.suffix.lower() != ".srt":
        raise VidgenError("not an .srt file")
    try:
        return parse_srt(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise VidgenError("file not found") from None
    except UnicodeDecodeError:
        raise VidgenError("not UTF-8 text; save it as UTF-8") from None
    except OSError as exc:
        raise VidgenError(f"cannot be read: {exc.strerror or exc}") from exc


def subtitle_file(project: Project) -> Path | None:
    """The file ``subtitles.file`` names; ``None`` also where a variant in another language only inherits the base's."""
    from vidgen.translation import is_in_other_language

    file = project.config.subtitles.file
    if file is None or (is_in_other_language(project) and file == project.base_config.subtitles.file):
        return None
    return project.root / file


def file_problems(project: Project) -> list[tuple[str, str]]:
    """``(location, message)`` of a ``subtitles.file`` that cannot be read or that a cut only inherits."""
    path = subtitle_file(project)
    if path is None:
        return []
    config, base = project.config, project.base_config
    if config.cut is not None and config.cut != base.cut and config.subtitles.file == base.subtitles.file:
        return [("subtitles.file", f"{config.subtitles.file} has the times of the full video, not of this cut; give the variant its own file, or none "
                 "(subtitles: {file: null})")]
    try:
        read_srt(path)
    except VidgenError as exc:
        return [("subtitles.file", f"{config.subtitles.file}: {exc}")]
    return []


def file_cues(project: Project, duration: float) -> list[Cue]:
    """The cues of :func:`subtitle_file` in a film of ``duration`` seconds; those that start after its
    end are left out with a warning. :class:`VidgenError` for a file with :func:`file_problems`."""
    path = subtitle_file(project)
    if path is None:
        return []
    for location, message in file_problems(project):
        raise VidgenError(f"{location}: {message}")
    cues = read_srt(path)
    late = [cue for cue in cues if _milliseconds(cue.start) >= _milliseconds(duration)]
    if late:
        log.warning("subtitles.file: %d subtitle(s) of %s start after the end of the film (%.2f s) and are left out, the first at %.2f s",
                    len(late), project.config.subtitles.file, duration, min(cue.start for cue in late))
    return cues_between(cues, 0.0, duration)


def cues_between(cues: Iterable[Cue], start: float, end: float) -> list[Cue]:
    """The cues that begin in the part ``start`` to ``end`` of the film, to the millisecond, at that part's times."""
    first, last = _milliseconds(start), _milliseconds(end)
    return [Cue(max(cue.start - start, 0.0), min(cue.end, end) - start, cue.text) for cue in cues if first <= _milliseconds(cue.start) < last]


def with_file_cues(project: Project, cues: Sequence[Cue], from_file: Sequence[Cue]) -> list[Cue]:
    """The beats' ``cues`` and those ``from_file`` in time order, as ``subtitles.one_at_a_time`` says."""
    together = sorted([*cues, *from_file], key=lambda cue: cue.start)
    return one_at_a_time(together) if project.config.subtitles.one_at_a_time else together


def one_at_a_time(cues: Iterable[Cue]) -> list[Cue]:
    """``cues`` in time order, each ending where the next begins at the latest; those that start in the
    same millisecond are one cue with a line for each (``- Yes!`` / ``- No!``)."""
    ordered = sorted(cues, key=lambda cue: cue.start)
    groups = [list(group) for _, group in itertools.groupby(ordered, key=lambda cue: _milliseconds(cue.start))]
    alone = [
        group[0] if len(group) == 1 else Cue(
            group[0].start, max(cue.end for cue in group), "\n".join(cue.text if cue.text.startswith("-") else f"- {cue.text}" for cue in group)
        )
        for group in groups
    ]
    return [cue._replace(end=min(cue.end, after.start)) for cue, after in zip(alone, alone[1:])] + alone[-1:]


def _clean_text(text: str) -> str:
    """``text`` without empty lines, which would end its block, and spaces around its lines."""
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _row_cue(number: int, row: Mapping[str, Any]) -> Cue:
    """The cue of the ``number``-th row of :func:`write_subtitles`."""
    where = f"write_subtitles: row {number}"
    if not isinstance(row, Mapping):
        raise VidgenError(f"{where} must be a mapping with at and text (and end, who), not {row!r}")
    unknown = [str(key) for key in row if key not in _ROW_KEYS]
    if unknown:
        raise VidgenError(f"{where} has an unknown key {unknown[0]!r} (a row has {', '.join(_ROW_KEYS)})")
    for key in ("at", "end"):
        value = row.get(key)
        if value is None and key == "end":
            continue
        if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value < 0:
            raise VidgenError(f"{where}: {key} must be seconds of the film, 0 or more, not {value!r}")
    text = _clean_text(row["text"]) if isinstance(row.get("text"), str) else ""
    if not text:
        raise VidgenError(f"{where}: text must be what the subtitle says, not {row.get('text')!r}")
    start, end = float(row["at"]), row.get("end")
    if end is None:
        end = start + max(MIN_READING_SECONDS, text_columns(text) / READING_CHARACTERS_PER_SECOND)
    elif _milliseconds(end) <= _milliseconds(start):
        raise VidgenError(f"{where}: end ({end:g}) must be after at ({start:g})")
    return Cue(start, float(end), f"{speaker_prefix(str(row['who']))} {text}" if row.get("who") else text)


def write_subtitles(path: str | Path, rows: Iterable[Mapping[str, Any]]) -> Path:
    """Write an SRT file for ``subtitles: {file: ...}`` from ``rows`` ``{at, text, end?, who?}`` (seconds of
    the film, in any order), shown one at a time (:func:`one_at_a_time`), and return its path. A row without
    ``end`` lasts for its reading time; ``who`` goes before the text (``Ana: ...``)."""
    path = Path(path)
    if path.suffix.lower() != ".srt":
        raise VidgenError(f"write_subtitles: {path} must end in .srt")
    cues = one_at_a_time(_row_cue(number, row) for number, row in enumerate(rows, start=1))
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, format_srt(cues))
    return path
