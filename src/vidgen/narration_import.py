"""``vidgen narration import``: put the author's own recordings in the audio folder, one per beat,
where ``vidgen tts`` leaves them alone.

A file is matched to its beat by name (``intro_b1.wav`` -> beat ``intro_b1``). One file with
another name is a reading of several beats: it is transcribed (once: the transcript is cached like
``vidgen readback``'s) and cut where each beat's words are heard (:mod:`vidgen.narration_cut`).
Every file is read and converted before the first one is written, and a replaced recording is kept
like ``vidgen tts`` keeps it.
"""

from __future__ import annotations

import difflib
import logging
import os
import tempfile
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import av

from vidgen import narration_cut as cut
from vidgen.delivery import cold_open_sources
from vidgen.errors import VidgenError
from vidgen.project import Project, project_relative
from vidgen.readback import audio_digest, cache_path, read_cached, write_cached
from vidgen.speech import audio_duration, write_alignment
from vidgen.stt import Transcript, TranscriptWord, stt_settings
from vidgen.tts.cache import (
    AUDIO_SUFFIXES,
    BeatAudioStatus,
    audio_status,
    beat_lines,
    is_script_take,
    keep_take,
    keep_unknown_recording,
    mp3_path,
    own_text_warnings,
    read_own_marker,
    recorded_for_other_lines,
    unimported_recordings,
    write_own_marker,
    write_own_recording,
)
from vidgen.tts.openrouter import convert_to_mp3
from vidgen.tts.run import locked_audio_folder
from vidgen.voicesounds import heard_sound_words

log = logging.getLogger(__name__)

#: The sample rate a reading is cut at.
CUT_RATE = 44100


@dataclass
class ImportedRecording:
    """A beat that gets the author's recording ``source`` (a cold-open copy: its source beat's)."""

    beat_id: str
    source: Path
    audio: bytes
    seconds: float
    is_copy: bool = False
    #: A script made it (:func:`vidgen.narration_save.save_line`).
    by_script: bool = False
    #: The copy in ``audio/.replaced/`` of an earlier recording of the author's.
    keeps: Path | None = None
    #: The spoken text and its character times (:func:`vidgen.speech.write_alignment`), where they are known.
    alignment: tuple[str, Mapping[str, Any]] | None = None


@dataclass
class BeatCut:
    """Where a beat was found in a reading. ``takes``: its complete takes; ``start`` / ``end``
    (seconds) and ``error_rate`` of the take used, ``None`` when the beat was not found;
    ``differences``: what was heard otherwise; ``notes``: why it is doubtful, or what to do."""

    beat_id: str
    state: Literal["ok", "doubtful", "not found"]
    takes: int
    start: float | None = None
    end: float | None = None
    error_rate: float | None = None
    differences: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class NarrationImport:
    """What ``vidgen narration import`` did, or would do."""

    audio_dir: Path
    recordings: list[ImportedRecording]
    #: Beats whose audio already is the file and that stay as they are: voiced by vidgen and
    #: current, or the author's recording of an older text (in a folder nothing says it is new).
    unchanged: list[str]
    #: Files named like no beat -> the beat id that is close.
    unknown: dict[Path, str | None]
    #: The beats looked for in a reading, in the order of the video; empty for files named by beat.
    cuts: list[BeatCut] = field(default_factory=list)

    @property
    def not_found(self) -> list[str]:
        return [found.beat_id for found in self.cuts if found.state == "not found"]


def _refuse(problems: Sequence[str]) -> VidgenError:
    return VidgenError("\n  ".join(["nothing was imported:", *problems]))


def _close_id(name: str, beat_ids: Collection[str]) -> str | None:
    by_folded = {beat_id.casefold(): beat_id for beat_id in beat_ids}
    close = difflib.get_close_matches(name.casefold(), list(by_folded), n=1)
    return by_folded[close[0]] if close else None


def _unknown_text(path: Path, suggestion: str | None) -> str:
    return f"{path.name}: no beat '{path.stem}'" + (f"; did you mean '{suggestion}'?" if suggestion else "")


def _find_files(path: Path, known: Collection[str], beat_ids: Sequence[str]) -> tuple[dict[str, Path], dict[Path, str | None]]:
    """Beat id -> its file in the folder ``path`` (or ``path`` itself), only those of ``beat_ids``
    when given, and the files named like no beat."""
    if not path.exists():
        raise VidgenError(f"{path}: no such file or folder")
    files = sorted(p for p in path.iterdir() if p.is_file() and not p.name.startswith(".")) if path.is_dir() else [path]
    files = [file for file in files if file.suffix.lower() in AUDIO_SUFFIXES]
    if not files:
        raise VidgenError(f"{path}: no recording to import ({', '.join(AUDIO_SUFFIXES)})")
    problems = [f"--beat {beat_id}: no such beat" for beat_id in beat_ids if beat_id not in known]
    unknown = {file: _close_id(file.stem, known) for file in files if file.stem not in known}
    by_beat: dict[str, list[Path]] = {}
    for file in files:
        if file not in unknown and (not beat_ids or file.stem in beat_ids):
            by_beat.setdefault(file.stem, []).append(file)
    problems += [f"{beat_id}: more than one file: {', '.join(file.name for file in same)}" for beat_id, same in by_beat.items() if len(same) > 1]
    problems += [f"{beat_id}: no file {beat_id}{{{','.join(AUDIO_SUFFIXES)}}}" for beat_id in beat_ids if beat_id in known and beat_id not in by_beat]
    if not by_beat:   # else a run names them and imports the others
        problems += [_unknown_text(file, suggestion) for file, suggestion in unknown.items()]
    if problems:
        raise _refuse(problems)
    return {beat_id: same[0] for beat_id, same in by_beat.items()}, unknown


def _waiting_files(project: Project, path: Path, known: Collection[str], beat_ids: Sequence[str]) -> dict[str, Path]:
    """Beat id -> its recording that waits in ``path``, the video's own audio folder
    (:func:`unimported_recordings`), only those of ``beat_ids`` when given."""
    waiting = unimported_recordings(project)
    if not waiting:
        suffixes = ", ".join(suffix for suffix in AUDIO_SUFFIXES if suffix != ".mp3")
        raise VidgenError(
            f"{path} is the video's own audio folder: no {suffixes} file in it is named by a beat id and newer than the beat's MP3 "
            "(an MP3 of yours there is in use already)"
        )
    problems = [f"--beat {beat_id}: no {'recording to import' if beat_id in known else 'such beat'}" for beat_id in beat_ids if beat_id not in waiting]
    if problems:
        raise _refuse(problems)
    return {beat_id: file for beat_id, file in waiting.items() if not beat_ids or beat_id in beat_ids}


def _read_as_mp3(path: Path) -> tuple[bytes, float]:
    """The recording ``path`` as MP3 bytes (an MP3 as it is) and its seconds."""
    seconds = audio_duration(path)   # refuses a file without audio
    with av.open(str(path)) as container:
        is_mp3 = container.format.name == "mp3"
    data = path.read_bytes()
    return data if is_mp3 else convert_to_mp3(data, ["-vn"], source=path.name), seconds


def _clock(seconds: float) -> str:
    tenths = round(seconds * 10)
    return f"{tenths // 600}:{tenths % 600 // 10:02d}.{tenths % 10}"


def _is_reading(path: Path, beat_ids: Collection[str]) -> bool:
    """Whether ``path`` is one recording of several beats: an audio file not named like a beat,
    also not in other capitals."""
    named = path.stem.casefold() in {beat_id.casefold() for beat_id in beat_ids}
    return path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES and not named


def _transcribe(project: Project, path: Path, out: Callable[[str], None]) -> Transcript:
    """What is said in ``path``, from the cache of ``vidgen readback`` when it was transcribed before."""
    from vidgen.stt import get_stt_provider

    settings, digest = stt_settings(project), audio_digest(path)
    stored = cache_path(project, digest, settings)
    transcript = read_cached(stored, digest, settings)
    if transcript is not None:
        return transcript
    mp3, seconds = _read_as_mp3(path)
    provider = get_stt_provider(project)
    provider.check_available()
    price = "a paid request" if settings["provider"] == "elevenlabs" else "on this computer, free"
    out(f"transcribing {path.name} ({_clock(seconds)}) with {settings['provider']} {settings['model']}: {price}; the transcript is kept for the next run")
    with tempfile.TemporaryDirectory(prefix="vidgen-reading-") as folder:
        copy = Path(folder) / f"{path.stem}.mp3"
        copy.write_bytes(mp3)
        transcript = provider.transcribe(copy)
    write_cached(stored, digest, settings, transcript, path.name)
    return transcript


def _cut_reading(
    project: Project, path: Path, beat_ids: Sequence[str], out: Callable[[str], None]
) -> tuple[dict[str, ImportedRecording], list[BeatCut]]:
    """The recordings cut from the reading ``path``, and where every beat was looked for. With
    ``beat_ids``, the last complete take of each of these, wherever it is."""
    from vidgen.render.ffmpeg import decode_mono

    copies, language = cold_open_sources(project), project.config.language
    beats = {beat.id: beat for _, beat in project.beats() if beat.id not in copies or beat.id in beat_ids}
    unknown = [beat_id for beat_id in beat_ids if beat_id not in beats]
    if unknown:
        raise _refuse([f"--beat {beat_id}: no such beat" for beat_id in unknown])
    transcript = _transcribe(project, path, out)
    words = cut.heard_words(transcript)
    if not words:
        reason = "speech to text gave no word times, so it cannot be cut" if transcript.text else "no speech was heard"
        raise _refuse([f"{path.name}: {reason}"])
    lines = [cut.Line(beat.id, project.pronounced(beat), heard_sound_words(beat.voice_sounds)) for beat in beats.values()]
    takes = cut.find_takes(lines, words, language)
    if beat_ids:
        usable = {beat_id: [take for take in takes[beat_id] if take.usable] for beat_id in beats if beat_id in beat_ids}
        chosen = {beat_id: of_beat[-1] for beat_id, of_beat in usable.items() if of_beat}
    else:
        chosen = cut.choose_takes(takes)
    samples = decode_mono(path, CUT_RATE)
    levels = cut.sound_levels(samples, CUT_RATE)
    imported: dict[str, ImportedRecording] = {}
    cuts = []
    for beat_id, beat in beats.items():
        if beat_ids and beat_id not in beat_ids:
            continue
        found = BeatCut(beat_id, "not found", sum(take.usable for take in takes[beat_id]))
        cuts.append(found)
        take = chosen.get(beat_id)
        if take is None:
            found.notes = _why_not_found(beat_id, takes[beat_id], chosen, words)
            continue
        found.start, found.end = span = cut.cut_span(take, words, levels, language)
        found.error_rate = take.comparison.wer
        found.differences = [edit.describe() for edit in take.comparison.edits]
        unheard = cut.unheard_sound(take, words, levels, span, language)
        doubts = ["its first or last word was heard differently"] if take.ends_differ else []
        if cut.is_cut_in_speech(levels, span):
            doubts.append("no pause before or after it: listen to the cut")
        if unheard > cut.MAX_UNHEARD:
            doubts.append(f"{unheard:.1f} s of sound in it was not heard as words: listen to it")
        found.state = "doubtful" if doubts or found.error_rate > cut.DOUBTFUL_ERROR_RATE else "ok"
        found.notes = doubts + ([] if beat_ids else _other_take(beat_id, take.last, takes[beat_id], chosen, words))
        part = samples[round(span[0] * CUT_RATE) : round(span[1] * CUT_RATE)]
        audio = convert_to_mp3(part.tobytes(), ["-f", "f32le", "-ar", str(CUT_RATE), "-ac", "1"], source=f"{beat_id} in {path.name}")
        text = project.spoken(beat).spoken
        alignment = text, cut.character_times(text, take, words, span, language)
        imported[beat_id] = ImportedRecording(beat_id, path, audio, len(part) / CUT_RATE, alignment=alignment)
    return imported, cuts


def _other_take(beat_id: str, after: int, takes: Sequence[cut.Take], chosen: Mapping[str, cut.Take], words: Sequence[TranscriptWord]) -> list[str]:
    """A note on the last usable take of ``takes`` that starts after heard word ``after`` and is no
    beat's chosen take: it was said out of order."""
    free = [take for take in takes if take.usable and take.first > after and not any(take.overlaps(other) for other in chosen.values())]
    if not free:
        return []
    earlier = [other for other in chosen.values() if other.last < free[-1].first]
    place = f", after {max(earlier, key=lambda t: t.first).beat_id}" if earlier else ""
    return [f"also said at {_clock(words[free[-1].first].start)}{place}: out of order; to use that take: --beat {beat_id}"]


def _why_not_found(beat_id: str, takes: Sequence[cut.Take], chosen: Mapping[str, cut.Take], words: Sequence[TranscriptWord]) -> list[str]:
    notes = _other_take(beat_id, -1, takes, chosen, words)
    if notes or not takes:
        return notes
    nearest = min(takes, key=lambda take: (not take.complete, take.comparison.errors))
    place = f"{_clock(words[nearest.first].start)}-{_clock(words[nearest.last].end)}"
    if nearest.usable:
        return [f"its words at {place} are used for another beat"]
    if nearest.complete:
        return [f"its words at {place} fit {nearest.better_fit} better"]
    return [f"the closest words, at {place}: {'; '.join(edit.describe() for edit in nearest.comparison.edits)}"]


def _report_cuts(cuts: Sequence[BeatCut], out: Callable[[str], None]) -> None:
    width = max(len(found.beat_id) for found in cuts)
    out(f"{'beat':<{width}}  {'where':<15}  takes  errors  state")
    for found in cuts:
        where = "-" if found.start is None or found.end is None else f"{_clock(found.start)}-{_clock(found.end)}"
        errors = "-" if found.error_rate is None else f"{found.error_rate:.0%}"
        out(f"{found.beat_id:<{width}}  {where:<15}  {found.takes:>5}  {errors:>6}  {found.state}")
        for detail in (*found.differences, *found.notes):
            out(f"    {detail}")


def _is_in_place(status: BeatAudioStatus, recording: ImportedRecording) -> bool:
    return status.state != "missing" and status.mp3.read_bytes() == recording.audio


def _cold_open_copies(
    project: Project, statuses: dict[str, BeatAudioStatus], imported: dict[str, ImportedRecording]
) -> list[ImportedRecording]:
    """The recordings of ``imported`` for the cold-open copies of their beats, except a copy that
    the author recorded separately."""
    lines = beat_lines(project)
    copies = []
    for copy_id, source_id in cold_open_sources(project).items():
        if source_id not in imported or copy_id in imported or lines[copy_id] != lines[source_id]:
            continue
        if statuses[copy_id].state == "own":
            marker = read_own_marker(project.audio_dir, copy_id, statuses[copy_id].mp3.read_bytes())
            if marker is None or not marker.is_copy:
                continue
        source = imported[source_id]
        copies.append(replace(source, beat_id=copy_id, is_copy=True))
    return copies


def store_recordings(
    project: Project, statuses: dict[str, BeatAudioStatus], imported: dict[str, ImportedRecording], *, dry_run: bool = False
) -> list[ImportedRecording]:
    """Put ``imported`` (by beat id) and the cold-open copies of their beats in the audio folder, which the caller has locked,
    keeping what they replace, except a script's take of a line that the script makes again; returns all of them.
    ``dry_run``: writes nothing."""
    folder, texts = project.audio_dir, {beat.id: beat.text for _, beat in project.beats()}
    recordings = [*imported.values(), *_cold_open_copies(project, statuses, imported)]
    replaced = [recording for recording in recordings if not _is_in_place(statuses[recording.beat_id], recording)]
    for recording in replaced:   # every old recording is kept before the first one is replaced
        if recording.by_script and is_script_take(folder, recording.beat_id, texts[recording.beat_id]):
            continue
        if not dry_run:
            keep_take(folder, recording.beat_id)
        recording.keeps = keep_unknown_recording(folder, recording.beat_id, dry_run=dry_run)
    if not dry_run:
        for recording in recordings:
            _write(folder, statuses[recording.beat_id], recording, texts[recording.beat_id])
    return recordings


def import_narration(
    project: Project, path: Path, *, beat_ids: Sequence[str] = (), dry_run: bool = False, out: Callable[[str], None] = print
) -> NarrationImport:
    """Import the recordings at ``path``: a folder, one file, a reading of several beats, which is
    cut, or the video's own audio folder, of which only the files that wait there are imported
    (:func:`unimported_recordings`); ``beat_ids``: only these beats. A beat not found in a reading
    keeps what it has. Raises before anything is written when a file cannot be used. A recording that
    is in place for an older text counts as one of the current text only when its file or beat is named."""
    texts = {beat.id: beat.text for _, beat in project.beats()}
    files: dict[str, Path] = {}
    unknown: dict[Path, str | None] = {}
    imported: dict[str, ImportedRecording] = {}
    cuts: list[BeatCut] = []
    if path.is_dir() and path.resolve() == project.audio_dir.resolve():
        files = _waiting_files(project, path, texts, beat_ids)
    elif _is_reading(path, texts):
        imported, cuts = _cut_reading(project, path, beat_ids, out)
        _report_cuts(cuts, out)
    else:
        files, unknown = _find_files(path, texts, beat_ids)
    problems: list[str] = []
    for beat_id, file in files.items():
        try:
            imported[beat_id] = ImportedRecording(beat_id, file, *_read_as_mp3(file))
        except (VidgenError, OSError) as exc:
            problems.append(str(exc))
    if problems:
        raise _refuse(problems)
    with locked_audio_folder(project, dry_run, out):
        folder = project.audio_dir
        statuses = {status.beat_id: status for status in audio_status(project)}
        in_place = [b for b, r in imported.items() if _is_in_place(statuses[b], r)]
        older = [] if beat_ids or path.is_file() else [b for b in in_place if statuses[b].text_changed]
        unnamed = {} if beat_ids or path.is_file() else {b: (r.audio, texts[b]) for b, r in imported.items() if b not in older}
        others = recorded_for_other_lines(folder, unnamed)   # a file named before its line moved to another beat
        for beat_id in others:
            log.warning("%s is your recording of another line, so it is not imported; --beat %s imports it", imported[beat_id].source.name, beat_id)
        unchanged = [b for b in imported if b in older or b in others or (b in in_place and statuses[b].state == "ok")]
        for message in own_text_warnings(project, [statuses[b] for b in older]):
            log.warning(message)
        for beat_id in unchanged:
            del imported[beat_id]
        recordings = store_recordings(project, statuses, imported, dry_run=dry_run)
        for recording in recordings:
            out(f"{'would import' if dry_run else 'imported'} {recording.beat_id} from {recording.source.name} ({recording.seconds:.1f} s)")
            if recording.keeps is not None:
                out(f"    {'would keep' if dry_run else 'kept'} the old {recording.beat_id}.mp3 as {project_relative(recording.keeps, project.root)}")
        if not dry_run:
            for beat_id, file in files.items():
                if beat_id not in others:
                    _make_as_new(mp3_path(folder, beat_id), file)
    result = NarrationImport(folder, recordings, unchanged, unknown, cuts)
    _report(project, result, dry_run, out)
    return result


def _make_as_new(mp3: Path, source: Path) -> None:
    """Give ``mp3`` a file time not before that of the imported ``source``, which then no longer
    counts as waiting (:func:`unimported_recordings`), also when its audio was in place already."""
    modified = source.stat().st_mtime_ns
    if mp3.stat().st_mtime_ns < modified:
        os.utime(mp3, ns=(modified, modified))


def _write(folder: Path, status: BeatAudioStatus, recording: ImportedRecording, text: str) -> None:
    if status.state == "own" and not status.replaced and _is_in_place(status, recording):   # now known to say the current text
        write_own_marker(folder, recording.beat_id, recording.audio, text, is_copy=recording.is_copy, by_script=recording.by_script)
    else:
        write_own_recording(folder, recording.beat_id, recording.audio, text, is_copy=recording.is_copy, by_script=recording.by_script)
    if recording.alignment is not None:
        spoken, times = recording.alignment
        write_alignment(folder, recording.beat_id, spoken, recording.audio, times)
    elif recording.by_script:   # the same samples, now without words
        write_alignment(folder, recording.beat_id, text, recording.audio, None)


def _report(project: Project, result: NarrationImport, dry_run: bool, out: Callable[[str], None]) -> None:
    if result.unchanged:
        out(f"already there: {', '.join(result.unchanged)}")
    for file, suggestion in result.unknown.items():
        out(f"not imported: {_unknown_text(file, suggestion)}")
    where = project_relative(result.audio_dir, project.root)
    out(f"{'dry run: ' if dry_run else ''}{len(result.recordings)} recording(s) {'to import' if dry_run else 'imported'} into {where}/")
    doubtful = [found.beat_id for found in result.cuts if found.state == "doubtful"]
    if doubtful:
        out(f"doubtful, listen to them: {', '.join(doubtful)}")
    if result.not_found:
        out(f"not found, left as they were: {', '.join(result.not_found)}")
    if result.recordings and not result.cuts:
        out("note: a recording has no word times, so captions and `@word` times are estimates; `vidgen readback` checks what it says")
