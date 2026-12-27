"""``vidgen render --only ID``: some scenes with their sound, without rendering the film.

:func:`render_only` draws those of the scenes whose render is not current, exactly as the film shows
them (from the full project, into the render folder the film uses), and joins them in config order into
a file of their own. The film, its SRT and the records of its join stay as they are.

:func:`excerpt_project` is what the join sees: the project with those scenes only. A scene whose
predecessor in the film is left out starts with a cut, and ends where the scene after it would come in
when that one is left out. Music cues and themes are fitted as in a ``cut:`` (:mod:`vidgen.cuts`).
"""

from __future__ import annotations

import copy
import logging
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vidgen import cuts, scoring, transitions
from vidgen.config import MusicCue, SceneConfig, SceneMusic
from vidgen.errors import VidgenError
from vidgen.fileio import remove_file
from vidgen.music import cue_scene_range, fallback_bed
from vidgen.musicfit import is_fitted
from vidgen.output_guard import refuse_replacing_used_file
from vidgen.project import Project
from vidgen.render import pipeline
from vidgen.videoplan import VideoPlan

if TYPE_CHECKING:
    from vidgen.config import AudioConfig

log = logging.getLogger("vidgen.render")

#: Most scene ids an excerpt's file name lists.
MAX_NAMED_SCENES = 4


@dataclass
class OnlyResult:
    """What :func:`render_only` made: the file ``output`` of ``duration`` seconds, its ``timings`` (the combined
    timings of the scenes shown, in seconds of the excerpt), the scenes ``rendered`` in this run with their wall
    ``render_seconds``, those shown although out of date (``stale``) or changed meanwhile
    (``changed_during_render``), and the ``warnings`` ``(scene_id, message)`` of the renders,
    drawn in this run or reused."""

    output: Path
    duration: float
    timings: dict[str, Any]
    rendered: list[str] = field(default_factory=list)
    render_seconds: dict[str, float] = field(default_factory=dict)
    stale: list[str] = field(default_factory=list)
    changed_during_render: list[str] = field(default_factory=list)
    warnings: list[tuple[str, str]] = field(default_factory=list)


def only_path(project: Project, preview: bool, scene_ids: Sequence[str]) -> Path:
    """``exports/<output>[_<variant>][_preview|_draft]_only_<id>-<id>.mp4`` (in the ``--output-dir`` folder when
    one is given); more than :data:`MAX_NAMED_SCENES` scenes are ``<first>-and-<N>-more``."""
    named = "-".join(scene_ids) if len(scene_ids) <= MAX_NAMED_SCENES else f"{scene_ids[0]}-and-{len(scene_ids) - 1}-more"
    folder = project.exports_dir if project.output_dir_override is None else project.output_dir
    return folder / f"{project.export_stem(preview)}_only_{named}.mp4"


def _shown_cues(project: Project, sources: Sequence[int]) -> list[MusicCue]:
    """The film's music cues over the scenes at ``sources`` (positions in the config): each plays from its own
    beginning. Music composed to fit scenes that are not all shown is left out, with a warning."""
    ids = [spec.id for spec in project.config.scenes]
    shown = [ids[i] for i in sources]
    cues: list[MusicCue] = []
    is_left_out = False
    for cue in project.config.music_cues:
        first, last = cue_scene_range(cue, ids)
        if is_fitted(cue) and fallback_bed(cue) is None and not set(range(first, last + 1)) <= set(sources):
            is_left_out = is_left_out or any(first <= i <= last for i in sources)
            continue
        spans = cuts._cut_cues([{"from": cue.from_, "to": cue.to}], ids, sources, shown, end_card=False)
        cues += [cue.model_copy(update={"from_": span.get("from"), "to": span.get("to")}) for span in spans]
    if is_left_out:
        log.warning("music: composed for the whole film, left out of this excerpt")
    return cues


def _shown_scene_music(project: Project, sources: Sequence[int]) -> list[bool | SceneMusic]:
    """The ``music:`` of the scenes at ``sources``, each with the theme that plays in it in the film."""
    raw: list[dict[str, Any]] = []
    for spec in project.config.scenes:
        music = spec.music
        raw.append({"music": music.model_dump(exclude_unset=True) if isinstance(music, SceneMusic) else music})
    themes = cuts._themes(raw)
    playing: dict[str, Any] | None = None
    out: list[bool | SceneMusic] = []
    for i in sources:
        cuts._keep_theme(raw[i], themes[i], playing)
        music = raw[i]["music"]
        playing = cuts._theme_after(music, playing)
        out.append(SceneMusic.model_validate(music) if isinstance(music, dict) else music)
    return out


def _film_loudness(project: Project, shown: Sequence[SceneConfig]) -> AudioConfig:
    """The film's ``audio:`` with its choice about the loudness made: ``normalize: auto`` asks whether the film
    has music, and scenes without a voice are not made as loud as the film's voices."""
    config = project.config
    has_music = bool(config.music_cues) or scoring.uses_score(config)
    is_normalized = config.audio.normalize is True or (config.audio.normalize == "auto" and has_music)
    is_voiced = any(spec.beats for spec in shown) or not any(spec.beats for spec in config.scenes)
    return config.audio.model_copy(update={"normalize": is_normalized and is_voiced})


def excerpt_project(project: Project, scene_ids: Sequence[str]) -> Project:
    """``project`` with the scenes ``scene_ids`` only (config order), to join their renders."""
    config = project.config
    sources = [i for i, spec in enumerate(config.scenes) if spec.id in scene_ids]
    shown = []
    for i, music in zip(sources, _shown_scene_music(project, sources)):
        changes: dict[str, Any] = {"music": music}
        if i - 1 not in sources:
            changes["transition"] = transitions.CUT
        shown.append(config.scenes[i].model_copy(update=changes))
    excerpt = copy.copy(project)
    excerpt._own_audio = project.has_own_audio   # as the whole film decides it: the scenes left out count too
    excerpt.config = config.model_copy(update={
        "scenes": shown,
        "music": _shown_cues(project, sources),
        "audio": _film_loudness(project, shown),
        "chapters": config.chapters.model_copy(update={"metadata": False}),   # numbered over the whole film
        "render": config.render.model_copy(update={"max_mb": None}),   # the limit of the film's file
    })
    return excerpt


def _tails(project: Project, preview: bool, scene_ids: Sequence[str]) -> dict[str, int]:
    """The frames at the end of each scene of ``scene_ids`` that the film shares with a next scene not shown:
    the scene's render has that scene's captions and other overlays there, or none."""
    plan = VideoPlan(project, project.render_format(preview).fps)
    tails = {}
    for i, (spec, following) in enumerate(zip(project.config.scenes, project.config.scenes[1:])):
        overlap = plan.transition(i + 1).overlap
        if spec.id in scene_ids and following.id not in scene_ids and overlap:
            tails[spec.id] = overlap
    return tails


def render_only(
    project: Project, preview: bool, only: Sequence[str], no_audio: bool = False, jobs: int = 1, force: bool = False,
) -> OnlyResult:
    """Render the scenes ``only`` of the film where their render is not current (all of them with ``force``) and
    join them, in config order, into :func:`only_path`. The scene before one that carries objects is
    drawn too when it must be, and is not shown. ``pre_render`` and ``post_scene`` hooks run,
    ``post_render`` hooks do not: no film is made."""
    from vidgen import extensions
    from vidgen.render.fingerprint import _extension_source
    from vidgen.web.music import prepare_music_data

    if project.config.audio_only:
        raise VidgenError("--only: this project is audio_only: true, so it has no pictures to show")
    with pipeline._render_lock(project, preview), extensions.project_session(project):
        selected, ffmpeg = pipeline._start_render(project, preview, list(only))
        shown = [spec.id for spec in project.config.scenes if spec.id in selected]
        output = only_path(project, preview, shown)
        refuse_replacing_used_file(project, output, option="output:")
        wanted = shown if force else pipeline.stale_scenes(project, preview, shown, no_audio)
        extensions_before_hooks = _extension_source(project)
        planned = pipeline._planned_by_hooks(project, preview, pipeline.with_carried(project, preview, wanted, shown), no_audio)
        to_render = pipeline.with_carried(project, preview, planned, shown)
        at_start, extensions_at_start, runs = project, extensions_before_hooks, pipeline.SceneRuns()
        if to_render:
            reasons = pipeline.render_reasons(project, preview, to_render, shown if force else [], no_audio, force=force)
            at_start, _ = pipeline._loaded_as_drawn(project)
            extensions_at_start = _extension_source(at_start)
            pipeline._check_as_drawn(at_start, to_render, extensions_at_start == extensions_before_hooks)
            if force:
                pipeline._forget_web_frames(project, preview, to_render)
            prepare_music_data(project, preview, to_render)
            pipeline._warn_room(project, preview, to_render, jobs)
            remove_file(project.render_dir(preview) / "frames" / "index.json")   # the scenes' stills go with their old renders
            runs = pipeline._render_scenes(project, preview, to_render, no_audio, False, jobs, reasons=reasons)
        stale = pipeline.stale_scenes(at_start, preview, [sid for sid in shown if sid not in runs.rendered], no_audio)
        judged = [sid for sid in shown if sid not in stale]
        changed, changes = pipeline.changes_during_render(at_start, preview, judged, extensions_at_start) if to_render else ([], None)
        stale_note = pipeline.stale_join_note(stale, [])
        if stale_note is not None:
            log.warning("%s", stale_note)
        if changes is not None:
            log.warning("%s, so the video may mix two versions; run the same command again", changes)
        pipeline.add_reused_warnings(project, preview, runs, shown)
        print("joining scenes", flush=True)
        excerpt = pipeline.Excerpt(output, project.render_dir(preview) / "only", _tails(project, preview, shown))
        try:
            _, timings = pipeline.join_scenes(excerpt_project(project, shown), preview, no_audio, ffmpeg, excerpt)
        finally:
            shutil.rmtree(excerpt.work_dir, ignore_errors=True)
    return OnlyResult(output, timings["duration"], timings, runs.rendered, runs.seconds, stale, changed, runs.warnings)
