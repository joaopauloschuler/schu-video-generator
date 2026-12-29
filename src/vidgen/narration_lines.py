"""``narration: {trim: ..., level_lines: ...}``: copies of the beats' MP3s without the silence around the speech, equally loud.

The recordings in the audio folder are never written. With either key everything that plays a line, measures it
or times its words reads the copies in ``build/narration/<config file>[/<variant>]/`` instead
(:attr:`vidgen.project.Project.narration_dir`): each beat's MP3 with its stored word times and viseme track moved
along. Asking for a line brings its copy up to date: a copy records the contents it was made from, the seconds kept
around the speech and the line's loudness. A silent or unreadable recording is copied as it is.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from vidgen.errors import VidgenError
from vidgen.fileio import file_stamp, remove_file, write_bytes_atomic, write_text_atomic
from vidgen.speech import (
    alignment_path,
    audio_digest,
    audio_duration,
    read_alignment,
    speech_bounds,
    stored_alignment_text,
    write_alignment,
)

if TYPE_CHECKING:
    from vidgen.config import BeatConfig
    from vidgen.project import Project

#: Raise it when the same recording and settings give another copy.
COPY_VERSION = 2
#: Seconds of the fades at a cut (never longer than the silence kept there), so that background noise does not click.
FADE = 0.01
#: A shorter speech is repeated to this many seconds to measure it: integrated loudness needs 0.4 s, and a word or two give it few blocks.
MEASURED_SECONDS = 3.0
#: dB that LAME takes off at the bit rate of the copies (it scales its input by 0.95), added before it encodes so that a copy keeps its level.
ENCODER_LOSS = -20 * math.log10(0.95)

#: Copy -> what it was made from and the stamps of its files when this process last found it up to date, and its cut.
_CURRENT: dict[Path, tuple[Any, float]] = {}


def narration_dir(project: Project) -> Path:
    """The folder of the lines as they are played, every beat's up to date: the audio folder without ``trim`` and ``level_lines``."""
    if not _plays_copies(project):
        return project.audio_dir
    source = project.audio_dir
    for _, beat in project.beats():
        _bring_up_to_date(project, beat.id, source, beat)
    return _copies_dir(project)


def narration_mp3(project: Project, beat_id: str) -> Path:
    """A beat's MP3 as it is played (it may not exist), its word times and visemes beside it."""
    if not _plays_copies(project):
        return project.audio_dir / f"{beat_id}.mp3"
    _bring_up_to_date(project, beat_id, project.audio_dir, _beat(project, beat_id))
    return _copies_dir(project) / f"{beat_id}.mp3"


def cut_before(project: Project, beat_id: str) -> float:
    """Seconds of a beat's recording that are not played before its line."""
    if not project.config.narration.trim:
        return 0.0
    return _bring_up_to_date(project, beat_id, project.audio_dir, _beat(project, beat_id))


def kept_silence(project: Project, beat: BeatConfig | None) -> tuple[float, float]:
    """Seconds kept before and after the speech of ``beat``: ``trim``'s, or more where a voice sound that vidgen
    makes plays in the silence there (:func:`vidgen.voicesounds.sound_spans`)."""
    from vidgen.voicesounds import generated_room

    trim = project.config.narration.trim
    assert not isinstance(trim, bool)
    before, after = generated_room(beat, project.beat_voice(beat.id)) if beat is not None and beat.voice_sounds else (0.0, 0.0)
    return max(trim.lead, before), max(trim.tail, after)


def emotion_gain(project: Project, beat: BeatConfig) -> float:
    """dB that ``beat`` plays above ``level_lines``: its emotion's gain, so that a whisper stays quiet, whatever provider speaks it."""
    emotion = project.beat_emotion(beat.id)
    return emotion.gain if emotion is not None else 0.0


def _line_lufs(project: Project, beat: BeatConfig | None) -> float | None:
    """The loudness ``beat`` is played at (LUFS); ``None`` for its recording's own, also when it says nothing: a silence
    recorded in a room would come out as loud noise."""
    level = project.config.narration.level_lines
    if not level or (beat is not None and project.says_nothing(beat)):
        return None
    return float(level) + (emotion_gain(project, beat) if beat is not None else 0.0)


def _plays_copies(project: Project) -> bool:
    return bool(project.config.narration.trim or project.config.narration.level_lines)


def _beat(project: Project, beat_id: str) -> BeatConfig | None:
    return next((beat for _, beat in project.beats() if beat.id == beat_id), None)


def _copies_dir(project: Project) -> Path:
    """One folder per film, not per audio folder: films that share recordings may trim and level them differently."""
    folder = project.build_dir / "narration" / project.config_file.name
    return folder / project.variant if project.variant else folder


def _line_files(folder: Path, beat_id: str) -> tuple[Path, Path, Path]:
    from vidgen.cartoon.visemes import visemes_path

    return folder / f"{beat_id}.mp3", alignment_path(folder, beat_id), visemes_path(folder, beat_id)


def _stamps(paths: Iterable[Path]) -> list[tuple[int, int, int] | None]:
    stamps: list[tuple[int, int, int] | None] = []
    for path in paths:
        try:
            stamps.append(file_stamp(path))
        except OSError:
            stamps.append(None)
    return stamps


def _bring_up_to_date(project: Project, beat_id: str, source_dir: Path, beat: BeatConfig | None) -> float:
    """Make the copy of a beat's recording unless it is current (none without a recording); the seconds cut before it."""
    folder = _copies_dir(project)
    sources, copies = _line_files(source_dir, beat_id), _line_files(folder, beat_id)
    record = folder / f"{beat_id}.copy.json"
    if not sources[0].is_file():
        for path in (*copies, record):
            remove_file(path)
        return 0.0
    kept = kept_silence(project, beat) if project.config.narration.trim else None
    lufs = _line_lufs(project, beat)
    state = (sources[0], kept, lufs, _stamps(sources))
    known = _CURRENT.get(copies[0])
    if known is not None and known[0] == (state, _stamps(copies)):
        return known[1]
    contents = [path.read_bytes() if path.is_file() else b"" for path in sources]
    made_from = {"version": COPY_VERSION, "kept": kept and list(kept), "lufs": lufs, "source": [hashlib.sha1(data).hexdigest() for data in contents]}
    cut = _recorded_cut(record, made_from, copies[0])
    if cut is None:
        cut, digest = _make_copy(source_dir, folder, beat_id, contents, kept, lufs)
        write_text_atomic(record, json.dumps({**made_from, "cut": cut, "audio_sha1": digest}))
    _CURRENT[copies[0]] = ((state, _stamps(copies)), cut)
    return cut


def _recorded_cut(record: Path, made_from: dict[str, Any], mp3: Path) -> float | None:
    """The seconds cut before the copy ``mp3`` when its ``record`` says it is the one ``made_from`` these; else ``None``."""
    try:
        doc = json.loads(record.read_text(encoding="utf-8"))
        current = doc == {**made_from, "cut": doc["cut"], "audio_sha1": audio_digest(mp3.read_bytes())}
        return float(doc["cut"]) if current else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _make_copy(
    source_dir: Path, folder: Path, beat_id: str, contents: list[bytes], kept: tuple[float, float] | None, lufs: float | None
) -> tuple[float, str]:
    """Write the copy of a beat's recording (``contents``: its MP3, alignment and visemes), cut to the ``kept`` seconds around
    its speech and set to ``lufs`` when given; the seconds cut before it and its digest."""
    from vidgen.cartoon.visemes import VisemeTrack, read_stored_visemes, write_visemes

    source, mp3 = source_dir / f"{beat_id}.mp3", folder / f"{beat_id}.mp3"
    _, align, visemes = _line_files(folder, beat_id)
    start, end, length = _span_to_keep(source, kept)
    levelled = _levelled(source, lufs) if lufs is not None else None
    if levelled is None and start <= 0 and end >= length:
        for path, data in zip((mp3, align, visemes), contents):
            if data:
                write_bytes_atomic(path, data)
            else:
                remove_file(path)
        return 0.0, audio_digest(contents[0])
    lead, tail = kept or (0.0, 0.0)
    fades = (min(FADE, lead) if start > 0 else 0.0, min(FADE, tail) if end < length else 0.0)
    audio = _cut(contents[0], start, end, fades, ENCODER_LOSS, source.name) if levelled is None else _cut(levelled, start, end, fades, 0.0, source.name)
    write_bytes_atomic(mp3, audio)
    length = audio_duration(mp3)

    def moved(seconds: float) -> float:
        return min(max(seconds - start, 0.0), length)

    text = stored_alignment_text(source_dir, beat_id)
    stored = read_alignment(source_dir, beat_id, text) if text is not None else None
    write_alignment(folder, beat_id, text or "", audio, stored and {
        "characters": stored["characters"],
        "character_start_times_seconds": [round(moved(t), 4) for t in stored["starts"]],
        "character_end_times_seconds": [round(moved(t), 4) for t in stored["ends"]],
    })
    track = read_stored_visemes(source_dir, beat_id)
    if track is None:
        remove_file(visemes)
    else:
        said, shapes = track
        cues = [cue._replace(start=moved(cue.start), end=moved(cue.end)) for cue in shapes.cues]
        write_visemes(folder, beat_id, said, audio, VisemeTrack(tuple(cue for cue in cues if cue.end > cue.start), shapes.source, shapes.timing))
    return start, audio_digest(audio)


def _levelled(source: Path, lufs: float) -> bytes | None:
    """``source`` as WAV with its speech at ``lufs``, measured as a film plays it (mono on both channels); its peaks are
    soft-limited. ``None`` when it is silent or cannot be read."""
    from vidgen.loudness import integrated_loudness
    from vidgen.sfx import RATE, decode_audio, stereo, wav_bytes
    from vidgen.tts.prosody import apply_gain

    try:
        first, last = speech_bounds(source)
        samples = decode_audio(source)
    except VidgenError:
        return None
    speech = stereo(samples[round(first * RATE): round(last * RATE)])
    if not len(speech):
        return None
    repeats = max(1, math.ceil(MEASURED_SECONDS * RATE / len(speech)))
    measured = integrated_loudness(np.tile(speech, (repeats, 1)))
    return wav_bytes(apply_gain(samples, lufs - measured + ENCODER_LOSS)) if math.isfinite(measured) else None


def _span_to_keep(source: Path, kept: tuple[float, float] | None) -> tuple[float, float, float]:
    """Start and end (seconds) of what is played of ``source`` (all of it without ``kept``), and its length; zeros when it
    cannot be read."""
    try:
        first, last = speech_bounds(source)
        length = audio_duration(source)
    except VidgenError:
        return 0.0, 0.0, 0.0
    if kept is None:
        return 0.0, length, length
    return max(first - kept[0], 0.0), min(last + kept[1], length), length


def _cut(audio: bytes, start: float, end: float, fades: tuple[float, float], gain: float, name: str) -> bytes:
    """``audio`` from ``start`` to ``end`` as MP3, ``gain`` dB louder, with ``fades`` (seconds) at its start and end. The MP3 records its
    encoder's padding, which decoders leave out, so no silence comes back."""
    from vidgen.tts.openrouter import convert_to_mp3

    filters = [f"asetpts=N/SR/TB,atrim={start:.6f}:{end:.6f},asetpts=PTS-STARTPTS"]
    if gain:
        filters.append(f"volume={gain:.4f}dB")   # in floats, so a full-scale recording does not clip before it is encoded
    fade_in, fade_out = fades
    if fade_in > 0:
        filters.append(f"afade=t=in:d={fade_in:.6f}")
    if fade_out > 0:
        filters.append(f"afade=t=out:st={end - start - fade_out:.6f}:d={fade_out:.6f}")
    return convert_to_mp3(audio, ["-vn"], source=name, filters=",".join(filters))


__all__ = ["COPY_VERSION", "cut_before", "emotion_gain", "kept_silence", "narration_dir", "narration_mp3"]
