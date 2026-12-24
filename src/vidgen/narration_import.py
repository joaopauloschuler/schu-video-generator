"""``vidgen narration import``: put the author's own recordings in the audio folder, one per beat,
where ``vidgen tts`` leaves them alone.

A file is matched to its beat by name (``intro_b1.wav`` -> beat ``intro_b1``). Every file is read
and converted before the first one is written, and a replaced recording is kept like ``vidgen
tts`` keeps it.
"""

from __future__ import annotations

import difflib
import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

import av

from vidgen.delivery import cold_open_sources
from vidgen.errors import VidgenError
from vidgen.project import Project, project_relative
from vidgen.speech import audio_duration
from vidgen.tts.cache import (
    BeatAudioStatus,
    audio_status,
    beat_lines,
    is_foreign,
    keep_take,
    keep_unknown_recording,
    own_text_warnings,
    read_own_marker,
    write_own_marker,
    write_own_recording,
)
from vidgen.tts.openrouter import convert_to_mp3
from vidgen.tts.run import locked_audio_folder

log = logging.getLogger(__name__)

#: The files of a folder that are recordings.
AUDIO_SUFFIXES = (".mp3", ".wav", ".m4a", ".flac", ".ogg")


@dataclass
class ImportedRecording:
    """A beat that gets the author's recording ``source`` (a cold-open copy: its source beat's)."""

    beat_id: str
    source: Path
    audio: bytes
    seconds: float
    is_copy: bool = False
    #: The copy in ``audio/.replaced/`` of an earlier recording of the author's.
    keeps: Path | None = None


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


def _read_as_mp3(path: Path) -> tuple[bytes, float]:
    """The recording ``path`` as MP3 bytes (an MP3 as it is) and its seconds."""
    seconds = audio_duration(path)   # refuses a file without audio
    with av.open(str(path)) as container:
        is_mp3 = container.format.name == "mp3"
    data = path.read_bytes()
    return data if is_mp3 else convert_to_mp3(data, ["-vn"], source=path.name), seconds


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
        copies.append(ImportedRecording(copy_id, source.source, source.audio, source.seconds, is_copy=True))
    return copies


def import_narration(
    project: Project, path: Path, *, beat_ids: Sequence[str] = (), dry_run: bool = False, out: Callable[[str], None] = print
) -> NarrationImport:
    """Import the recordings at ``path``, a folder or one file; ``beat_ids``: only these beats.
    Raises before anything is written when a file cannot be used. A recording that is in place for
    an older text counts as one of the current text only when its file or beat is named."""
    texts = {beat.id: beat.text for _, beat in project.beats()}
    if path.is_dir() and path.resolve() == project.audio_dir.resolve():
        raise VidgenError(f"{path} is the video's own audio folder: vidgen tts already keeps your recordings there")
    files, unknown = _find_files(path, texts, beat_ids)
    imported: dict[str, ImportedRecording] = {}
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
        unchanged = [b for b in in_place if b in older or (statuses[b].state == "ok" and not is_foreign(folder, b))]
        for message in own_text_warnings(project, [statuses[b] for b in older]):
            log.warning(message)
        for beat_id in unchanged:
            del imported[beat_id]
        recordings = [*imported.values(), *_cold_open_copies(project, statuses, imported)]
        replaced = [recording for recording in recordings if not _is_in_place(statuses[recording.beat_id], recording)]
        for recording in replaced:   # every old recording is kept before the first one is replaced
            if not dry_run:
                keep_take(folder, recording.beat_id)
            recording.keeps = keep_unknown_recording(folder, recording.beat_id, dry_run=dry_run)
        for recording in recordings:
            if not dry_run:
                _write(folder, statuses[recording.beat_id], recording, texts[recording.beat_id])
            out(f"{'would import' if dry_run else 'imported'} {recording.beat_id} from {recording.source.name} ({recording.seconds:.1f} s)")
            if recording.keeps is not None:
                out(f"    {'would keep' if dry_run else 'kept'} the old {recording.beat_id}.mp3 as {project_relative(recording.keeps, project.root)}")
    result = NarrationImport(folder, recordings, unchanged, unknown)
    _report(project, result, dry_run, out)
    return result


def _write(folder: Path, status: BeatAudioStatus, recording: ImportedRecording, text: str) -> None:
    if status.state == "own" and _is_in_place(status, recording):   # now known to say the current text
        write_own_marker(folder, recording.beat_id, recording.audio, text, is_copy=recording.is_copy)
    else:
        write_own_recording(folder, recording.beat_id, recording.audio, text, is_copy=recording.is_copy)


def _report(project: Project, result: NarrationImport, dry_run: bool, out: Callable[[str], None]) -> None:
    if result.unchanged:
        out(f"already there: {', '.join(result.unchanged)}")
    for file, suggestion in result.unknown.items():
        out(f"not imported: {_unknown_text(file, suggestion)}")
    where = project_relative(result.audio_dir, project.root)
    out(f"{'dry run: ' if dry_run else ''}{len(result.recordings)} recording(s) {'to import' if dry_run else 'imported'} into {where}/")
    if result.recordings:
        out("note: a recording has no word times, so captions and `@word` times are estimates; `vidgen readback` checks what it says")
