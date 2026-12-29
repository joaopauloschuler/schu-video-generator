"""What the join of the scenes uses besides their renders: music, ambience, sound effects, loudness,
chapters, MP4 tags, subtitle settings and the final MP4's quality or size. A scene's fingerprint leaves these out, as they change no
picture; a render records a short digest of each part (``join_inputs`` in ``timings.json``), so that
the commands that read the film can name the parts that changed since."""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from vidgen import scoring
from vidgen.chapter_export import clean_title, video_tags
from vidgen.chapters import chapter_marks
from vidgen.config import BeatConfig, SceneConfig, VideoConfig
from vidgen.errors import VidgenError
from vidgen.music import is_bed
from vidgen.project import Project
from vidgen.render.fingerprint import _short_digest
from vidgen.render.size_limit import limits_film
from vidgen.sfx import project_sounds
from vidgen.sound_design import designs_ambience
from vidgen.soundfont import file_sha256
from vidgen.subtitles import subtitle_file
from vidgen.web.music import has_music

#: The parts, in the order they are told.
PARTS = ("music", "ambience", "sound effects", "audio settings", "chapters", "MP4 tags", "subtitles", "quality or size")


def _content(path: Path) -> str | None:
    """The digest of the file's bytes, never its time, so that a copied project keeps its record; ``None`` without the file."""
    try:
        return file_sha256(path)
    except OSError:
        return None


def _music_content(source: str, root: Path) -> str | None:
    """:func:`_content` of the score or audio file that a music ``source`` (not a bed) names."""
    try:
        path = scoring.score_path(source, root)
    except VidgenError:   # no such piece
        return None
    return _content(root / source if path is None else path)


def _set_values(item: SceneConfig | BeatConfig, keys: Collection[str], unset: tuple[Any, ...]) -> dict[str, Any]:
    """The ``keys`` of a scene or beat whose values are none of the ``unset`` ones."""
    values = item.model_dump(mode="json", include=set(keys))
    return {key: value for key, value in values.items() if not any(value is default for default in unset)}


def _scene_values(config: VideoConfig, key: str, unset: tuple[Any, ...], beat_keys: Collection[str]) -> dict[str, list[Any]]:
    """The scenes that set ``key`` or whose beats set one of ``beat_keys``, by id: a plain scene added or moved changes nothing here."""
    found = {}
    for scene in config.scenes:
        beats = {beat.id: values for beat in scene.beats if (values := _set_values(beat, beat_keys, (None,)))}
        own = _set_values(scene, (key,), unset)
        if own or beats:
            found[scene.id] = [own, beats]
    return found


def _music(project: Project) -> dict[str, Any]:
    config = project.config
    cues, plays = config.music_cues, [play for _, play in scoring._plays(config)]   # a motif's gain is in "scenes"
    sources = {source for source in [*(cue.source for cue in cues), *(play.source for play in plays)] if source is not None and not is_bed(source)}
    data: dict[str, Any] = {
        "cues": [cue.recorded_settings() for cue in cues],
        "scenes": _scene_values(config, "music", (True,), ("music_pause", "motif")),
        "width": config.audio.music_width,
        "files": {source: _music_content(source, project.root) for source in sources},
    }
    if plays:
        data["plays"] = [dataclasses.asdict(play) for play in plays]
        data["score"] = config.score.model_dump(mode="json", exclude={"themes", "check", "dense_lu"})   # the last two only measure
    if config.soundfont is not None and any(cue.compose is not None for cue in cues):
        data["soundfont"] = _content(project.root / config.soundfont)
    return data


def _audio_settings(config: VideoConfig) -> dict[str, Any]:
    audio = config.audio
    is_normalized = audio.normalize is True or (audio.normalize == "auto" and has_music(config))
    return {"target_lufs": audio.target_lufs if is_normalized else None, "true_peak": audio.true_peak, "bitrate": audio.bitrate,
            "level_voice": audio.level_voice is True, "ambience_width": audio.ambience_width}


def _chapters(config: VideoConfig) -> dict[str, Any] | None:
    marks = chapter_marks(config.scenes)
    if not marks:
        return None
    return {"marks": [[clean_title(mark.title), mark.scene] for mark in marks], "metadata": config.chapters.metadata,
            "intro": marks[0].scene_index > 0 and config.chapters.intro}   # else no intro chapter


def _subtitles(project: Project, audio: bool) -> dict[str, Any]:
    names, subtitles = project.voice_names(), project.config.subtitles
    labels = {str(names[beat_id]): label for beat_id, label in project.speaker_tags().items()}   # by voice: a new beat is told as its scene
    data: dict[str, Any] = {"labels": labels, "sounds": subtitles.sound_names if audio and subtitles.sounds else None}
    file = subtitle_file(project)
    if file is not None:
        data["file"] = _content(file)
    if subtitles.one_at_a_time:
        data["one_at_a_time"] = True
    return data


def join_digests(project: Project, sounds: Collection[str], audio: bool, preview: bool = False) -> dict[str, str]:
    """A short digest of each of :data:`PARTS` that a join of ``project`` has now. ``sounds``: the names
    of the sound effects its scenes play; ``audio``: whether the film has sound; ``preview``: also of a
    draft."""
    config = project.config
    parts: dict[str, Any] = {"chapters": _chapters(config), "MP4 tags": video_tags(config), "subtitles": _subtitles(project, audio)}
    if limits_film(config.render, preview):
        parts["quality or size"] = config.render.model_dump(mode="json", include={"crf", "max_mb"})
    if audio:
        own_sounds = project_sounds(project.root) if sounds else {}
        parts |= {
            "music": _music(project) if has_music(config) else None,
            "ambience": [_scene_values(config, "ambience", (None, False), ("ambience",)), config.audio.ambience_crossfade]
            if designs_ambience(config.scenes) else None,
            "sound effects": {name: _content(own_sounds[name]) for name in sounds if name in own_sounds} or None,
            "audio settings": _audio_settings(config),
        }
    return {part: _short_digest(parts[part]) for part in PARTS if parts.get(part) is not None}


def join_record(
    project: Project, sounds: Collection[str], audio: bool, before_hooks: VideoConfig | None, preview: bool = False,
) -> dict[str, str | None]:
    """:func:`join_digests` as ``timings.json`` keeps them. ``before_hooks``: the config before the project's
    hooks ran; a part they changed in memory is ``None``, as no later load of the project can be compared with it."""
    now = join_digests(project, sounds, audio, preview)
    if before_hooks is None:
        return dict(now)
    unhooked = copy.copy(project)
    unhooked.config = before_hooks
    before = join_digests(unhooked, sounds, audio, preview)
    return {part: now.get(part) if now.get(part) == before.get(part) else None for part in PARTS if part in now or part in before}


def played_sounds(scenes: Collection[Mapping[str, Any]]) -> set[str]:
    """The names of the sound effects in the timings of ``scenes``."""
    return {event["sound"] for scene in scenes for event in scene.get("sfx", [])}


def has_join_record(timings: Mapping[str, Any]) -> bool:
    """Whether the combined ``timings`` say what the join used (an older vidgen's do not)."""
    return isinstance(timings.get("join_inputs"), dict)


def changed_join_inputs(project: Project, timings: Mapping[str, Any]) -> list[str]:
    """The :data:`PARTS` that ``project`` has now other than the join that wrote the combined ``timings``;
    empty without a record or when the two cannot be compared."""
    if not has_join_record(timings):
        return []
    recorded = timings["join_inputs"]
    try:
        now = join_digests(project, played_sounds(timings["scenes"]), timings.get("audio") is not False, bool(timings.get("preview")))
    except Exception:  # noqa: BLE001 - it only warns: never fail the command for it
        return []
    return [part for part in PARTS if recorded.get(part, "") is not None and recorded.get(part) != now.get(part)]
