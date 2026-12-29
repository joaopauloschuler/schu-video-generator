"""The translated subtitles and dub tracks beside a rendered film, once the film is rendered again.

``vidgen subtitles`` and ``vidgen dub-track`` record in ``build/<final|preview>/translated_files.json``
each file they wrote, with the film it is for and that film's times. After a join :func:`follow_film`
writes the subtitle files again that nobody edited; an edited one and a dub track are never
replaced, only named (:func:`outdated_file_warnings`), as ``vidgen validate`` and ``vidgen publish`` do.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal

from pydantic import TypeAdapter

from vidgen.errors import VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.next_command import dub_track_command, subtitles_command
from vidgen.output_guard import refuse_overwriting_sources
from vidgen.project import Project
from vidgen.render.fingerprint import _short_digest
from vidgen.render.join_inputs import _content, has_join_record
from vidgen.render.pipeline import _is_same_file, _recorded_path, joined_video, last_join
from vidgen.render.worker import write_json
from vidgen.subtitles import subtitle_file
from vidgen.written_texts import _key, _sha256

log = logging.getLogger("vidgen.render")

#: The records of a render folder, by the file each is about.
RECORDS_FILE = "translated_files.json"
#: What the join adds to the film that a dub track has too.
_DUB_PARTS = ("music", "ambience", "sound effects", "audio settings")
#: The start and the end of a cue in an SRT or WebVTT file.
_CUE_TIMES = re.compile(rb"([\d:.,]+)[ \t]*-->[ \t]*([\d:.,]+)")


@dataclass(frozen=True)
class TranslatedFile:
    """How one file was made: from ``video`` and ``variant``, for a film with these ``times``
    (:func:`_times`). A subtitle file has the ``sha256`` it was written with and, to tell whether its
    times were corrected by hand since the last join, its ``cue_times`` then (:func:`_cue_times`) and
    that film's times (``joined_times``). A dub track has the film's ``sounds`` (:func:`_sounds`) and its options.
    ``source`` is the variant's ``subtitles.file`` (from the project folder) with its digest then."""

    kind: Literal["subtitles", "dub track"]
    video: str
    variant: str
    times: str
    sha256: str | None = None
    cue_times: str | None = None
    joined_times: str | None = None
    sounds: str | None = None
    max_speed: float = 1.2
    audio_format: str = "m4a"
    source: str | None = None
    source_sha256: str | None = None


_RECORDS = TypeAdapter(dict[str, TranslatedFile])


def _times(timings: Mapping[str, Any]) -> str:
    """A digest of the length of the film and of where its scenes and beats are, to 1 ms."""
    def milliseconds(seconds: float) -> int:
        return round(seconds * 1000)

    scenes = [
        [scene["id"], milliseconds(scene["start"]), milliseconds(scene["start"] + scene["duration"]),
         [[beat["id"], milliseconds(beat["start"]), milliseconds(beat["end"])] for beat in scene["beats"]]]
        for scene in timings["scenes"]
    ]
    return _short_digest([milliseconds(timings["duration"]), scenes])


def _sounds(timings: Mapping[str, Any]) -> str | None:
    """A digest of the film's effects and of what a dub track has from its join; ``None`` for a film
    without sound or an older vidgen's, which do not tell."""
    if timings.get("audio") is False or not has_join_record(timings):
        return None
    parts = timings["join_inputs"]
    return _short_digest([[scene.get("sfx", []) for scene in timings["scenes"]], {part: parts.get(part) for part in _DUB_PARTS}])


def _is_edited(path: Path, record: TranslatedFile) -> bool:
    """Whether ``path`` has other bytes than vidgen wrote, or cannot be read."""
    try:
        return _sha256(path.read_bytes()) != record.sha256
    except OSError:
        return True


def _cue_times(data: bytes) -> str | None:
    """A digest of the times of all cues of a subtitle file; ``None`` when it has none that can be read."""
    cues = [[start.decode(), end.decode()] for start, end in _CUE_TIMES.findall(data)]
    return _short_digest(cues) if cues else None


def _with_own_times(path: Path, record: TranslatedFile) -> TranslatedFile:
    """``record`` with the times that ``path`` has now: an edited subtitle file whose cue times were
    changed since the last join has those of that join's film."""
    if record.kind != "subtitles" or record.joined_times is None or not _is_edited(path, record):
        return record
    try:
        cue_times = _cue_times(path.read_bytes())
    except OSError:
        return record
    if cue_times in (None, record.cue_times):
        return record
    return replace(record, times=record.joined_times, cue_times=cue_times)


# ----- the records -------------------------------------------------------------------------------


def _read_records(project: Project, preview: bool) -> dict[str, TranslatedFile]:
    """The records of the render folder; none when they are missing or damaged."""
    try:
        return _RECORDS.validate_json((project.render_dir(preview) / RECORDS_FILE).read_bytes())
    except (OSError, ValueError):
        return {}


def _update_records(project: Project, preview: bool, changed: Mapping[str, TranslatedFile | None]) -> None:
    """Record ``changed``, by the path from the project folder; ``None`` removes a record."""
    records = {**_read_records(project, preview), **changed}
    write_json(project.render_dir(preview) / RECORDS_FILE, {key: asdict(record) for key, record in records.items() if record is not None})


def _record(project: Project, preview: bool, path: Path, record: TranslatedFile) -> None:
    """Record the file ``path``. Records of the variant's files for the same film in another language are
    dropped: the variant had that language before, and its commands write those files no more."""
    dropped = {
        key: None for key, old in _read_records(project, preview).items()
        if (old.kind, old.video, old.variant) == (record.kind, record.video, record.variant) and Path(key).stem != path.stem
    }
    _update_records(project, preview, {**dropped, _key(project, path): record})


def record_subtitles(project: Project, preview: bool, film: tuple[Path, Mapping[str, Any]], variant: Project, path: Path, text: str) -> None:
    """Record that vidgen wrote ``text`` as the subtitle file ``path`` of ``variant`` for ``film``
    (the video and its combined timings)."""
    video, timings = film
    data, times, source = text.encode("utf-8"), _times(timings), subtitle_file(variant)
    _record(project, preview, path, TranslatedFile(
        "subtitles", _recorded_path(project, video), str(variant.variant), times, sha256=_sha256(data), cue_times=_cue_times(data), joined_times=times,
        source=None if source is None else _key(project, source), source_sha256=None if source is None else _content(source),
    ))


def record_dub_track(
    project: Project, preview: bool, film: tuple[Path, Mapping[str, Any]], variant: str, path: Path, max_speed: float, audio_format: str
) -> None:
    """Record that vidgen wrote the dub track ``path`` of ``variant`` for ``film`` with these options."""
    video, timings = film
    _record(project, preview, path, TranslatedFile("dub track", _recorded_path(project, video), variant, _times(timings), sounds=_sounds(timings),
                                                   max_speed=max_speed, audio_format=audio_format))


def _records_of(project: Project, preview: bool, video: Path) -> dict[str, TranslatedFile]:
    """The records of the files for ``video``; none for a variant's film."""
    if project.variant is not None or not video.is_file():
        return {}
    return {key: record for key, record in _read_records(project, preview).items() if _is_same_file(project, record.video, video)}


# ----- the messages ------------------------------------------------------------------------------


def _outdated_message(project: Project, preview: bool, path: Path, record: TranslatedFile, timings: Mapping[str, Any]) -> str | None:
    """What to do about ``path`` when it does not fit the film with ``timings``; ``None`` when it does."""
    record, sounds = _with_own_times(path, record), _sounds(timings)
    has_other_sounds = None not in (record.sounds, sounds) and record.sounds != sounds
    # one edited by hand does not follow the variant's subtitle file any more
    has_other_source = record.source is not None and _content(project.root / record.source) != record.source_sha256 and not _is_edited(path, record)
    is_for_film = record.times == _times(timings) and not has_other_sounds
    if is_for_film and not has_other_source:
        return None
    if record.variant not in project.config.variants:
        return f"{path.name} does not fit the film any more, and {project.config_file.name} has no variant '{record.variant}' to write it again"
    if record.kind == "dub track":
        command = dub_track_command(
            project.config_file, variant=record.variant, preview=preview, output_dir=project.output_dir_override,
            max_speed=record.max_speed, audio_format=record.audio_format,
        )
        first = "render the film with sound, then " if timings.get("audio") is False else ""
        return f"{path.name} does not fit the film any more; {first}run {command}"
    command = subtitles_command(project.config_file, variant=record.variant, preview=preview, output_dir=project.output_dir_override)
    if _is_edited(path, record):
        return f"{path.name} was edited and has the times of an earlier film; correct its times by hand, or run {command} (it replaces your edits)"
    return f"{path.name} {f'was written before {record.source} changed' if is_for_film else 'has the times of an earlier film'}; run {command}"


def outdated_file_warnings(project: Project, preview: bool, video: Path, timings: Mapping[str, Any]) -> list[str]:
    """A warning, with the command to run, for each recorded file that does not fit ``video`` with its
    combined ``timings``; writes nothing."""
    files = ((project.root / key, record) for key, record in _records_of(project, preview, video).items())
    messages = (_outdated_message(project, preview, path, record, timings) for path, record in files if path.is_file())
    return [message for message in messages if message is not None]


def last_film_warnings(project: Project) -> list[str]:
    """:func:`outdated_file_warnings` of the final and the preview film joined last; none for a film
    that is missing or whose record cannot be used."""
    messages: list[str] = []
    for preview in (False, True):
        if not _read_records(project, preview):
            continue
        try:
            join = last_join(project, preview)
            if join is not None:
                messages += outdated_file_warnings(project, preview, joined_video(project, preview, join[1])[0], join[1])
        except VidgenError:
            log.debug("the translated files cannot be compared with the film", exc_info=True)
    return messages


# ----- after a join ------------------------------------------------------------------------------


def _write_unedited_again(project: Project, preview: bool, film: tuple[Path, dict[str, Any]], variant: str, records: Mapping[str, TranslatedFile]) -> None:
    """Write the subtitle files ``records`` of ``variant`` again for ``film``, where their text changed;
    :class:`VidgenError` when the variant does not fit it."""
    from vidgen.translated_subtitles import translated_cues, translated_video   # they import this module

    loaded = Project.load(project.config_file, variant)
    checked = translated_video(project, loaded, preview, film, takes_file=True)
    texts = translated_cues(project, loaded, checked).texts
    paths = {key: project.root / key for key in records}
    if any(path.name not in texts for path in paths.values()):
        raise VidgenError(f"the variant is in another language now ({checked.language}); delete the old files and run "
                          f"{subtitles_command(project.config_file, variant=variant, preview=preview, output_dir=project.output_dir_override)}")
    for reader in (project, loaded):
        refuse_overwriting_sources(reader, paths.values())
    is_written = False
    for key, path in paths.items():
        text = texts[path.name]
        if _is_edited(path, records[key]):   # looked at last, so that an edit made during the render stays
            continue
        if _sha256(text.encode("utf-8")) != records[key].sha256:
            write_text_atomic(path, text)
            print(f"wrote {path.name} again for {film[0].name}", flush=True)
            is_written = True
        record_subtitles(project, preview, film, loaded, path, text)
    if is_written:
        checked.warn("show", f"variant '{variant}': ")


def follow_film(project: Project, preview: bool, video: Path, timings: dict[str, Any]) -> None:
    """After ``video`` was joined with the combined ``timings``: write its unedited translated subtitles
    again and log a warning for each other file that does not fit it any more. What goes wrong is a
    warning too: the film is made, so its render never fails for these files."""
    try:
        _follow_film(project, preview, video, timings)
    except Exception as exc:  # noqa: BLE001 - see above
        log.debug("the translated files cannot be followed", exc_info=True)
        log.warning("the translated subtitles and dub tracks of %s were not checked: %s", video.name, exc)


def _follow_film(project: Project, preview: bool, video: Path, timings: dict[str, Any]) -> None:
    """:func:`follow_film`, which may raise when the records cannot be written."""
    records = _records_of(project, preview, video)
    deleted = {key: None for key in records if not (project.root / key).is_file()}
    if deleted:
        _update_records(project, preview, deleted)
    unedited: dict[str, dict[str, TranslatedFile]] = {}
    for key, record in records.items():
        if key not in deleted and record.kind == "subtitles" and record.variant in project.config.variants and not _is_edited(project.root / key, record):
            unedited.setdefault(record.variant, {})[key] = record
    for variant, files in unedited.items():
        try:
            _write_unedited_again(project, preview, (video, timings), variant, files)
        except Exception as exc:  # noqa: BLE001 - the other variants' files are still written
            log.debug("variant '%s' cannot be used", variant, exc_info=True)
            log.warning("the translated subtitles of variant '%s' were not written again for %s: %s", variant, video.name, exc)
    times = _times(timings)
    seen = {   # which film a later correction of their times is for
        key: replace(_with_own_times(project.root / key, record), joined_times=times)
        for key, record in _records_of(project, preview, video).items() if record.kind == "subtitles"
    }
    if seen:
        _update_records(project, preview, seen)
    for message in outdated_file_warnings(project, preview, video, timings):
        log.warning("%s", message)
