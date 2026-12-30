"""``vidgen render``: render scenes in worker processes, pad, join, write SRT and timings.

Steps of :func:`render_project`:

1. activate the project's extensions (hooks, scene types) and check every scene's type/params;
2. find ffmpeg; warn about missing/stale narration audio (``vidgen tts`` fixes it);
3. decide which scenes to render (all, or ``--scene`` ones plus any without a usable render),
   dispatch ``pre_render``, check those scenes' theme tokens, icons and files;
4. render each scene with ``python -m vidgen.render.worker`` (``jobs`` at a time), dispatching
   ``post_scene`` in this process after each successful scene;
5. pad every scene's audio to its exact video length, concatenate in config order, write the
   final MP4, ``timings.json``, the SRT and the chapter list (:mod:`vidgen.written_texts` keeps
   edited ones) and, with ``frames``, ``frames/index.json``, write the video's unedited translated
   subtitles again (:mod:`vidgen.translated_files`), dispatch ``post_render``.
"""

from __future__ import annotations

import codecs
import copy
import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import AbstractContextManager, nullcontext, suppress
from dataclasses import dataclass, field
from functools import partial
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from vidgen import __version__, carry, chapter_export, hooks, mix, musicfit, sfx, sound_cues, transitions
from vidgen.errors import VidgenError
from vidgen.includes import project_relative
from vidgen.narration_lines import narration_dir
from vidgen.next_command import go_on_text, render_command, tts_command
from vidgen.output_guard import refuse_overwriting_sources, video_outputs
from vidgen.project import Project, require_confined
from vidgen.scene_checks import check_drawn_scenes
from vidgen.sound_design import designs_ambience
from vidgen.references import description_text
from vidgen.render import ffmpeg as ff
from vidgen.render.disk import BuildUsage, build_usage, expected_bytes, free_bytes, remove_frames_clips, room_warning
from vidgen.fileio import remove_file, replace_file, write_text_atomic
from vidgen.filelock import LOCKS_DIR, folder_lock
from vidgen.render.worker import (
    PROGRESS_PREFIX,
    WORKER_END_SECONDS,
    scene_activity_path,
    scene_audio_path,
    scene_frames_dir,
    scene_layout_path,
    scene_overlay_path,
    scene_timings_path,
    scene_video_path,
    write_json,
)
from vidgen.languages import language_rules
from vidgen.render.join_inputs import changed_join_inputs, has_join_record, join_record, played_sounds
from vidgen.render.reasons import estimated_seconds, input_changes, is_seconds, reasons_text
from vidgen.render.size_limit import film_changed, limits_film, refuse_impossible_limit, write_film
from vidgen.sound_cues import heard_sounds, with_sounds
from vidgen.subtitles import Cue, cues_from_timings, file_cues, file_problems, format_srt, with_file_cues
from vidgen.translation import _few
from vidgen.tts.elevenlabs import API_KEY_ENV
from vidgen.tts.run import mark_new_recordings
from vidgen.written_texts import hook_changes_recorded, recorded_digest, write_text_keeping_edits

if TYPE_CHECKING:
    from vidgen.config import RenderConfig
    from vidgen.thumbnail import ThumbnailResult

log = logging.getLogger("vidgen.render")

#: Lines of a failed worker's output shown in the error.
TAIL_LINES = 60
#: File in the build folder naming the config each joined video was made from.
OUTPUTS_FILE = "outputs.json"
#: Folder in a render folder with the ``timings.json`` of configs whose join another config's followed.
JOINED_DIR = "joined"


@dataclass
class RenderResult:
    """What :func:`render_project` produced.

    ``stale``: the ``reused`` scenes whose render is out of date (:func:`stale_scenes`).
    ``changed_during_render``: the scenes edited, added or removed while this run drew scenes
    (:func:`changes_during_render`).
    ``timings`` is the content of ``timings_file``; ``render_seconds`` the wall time of each
    scene rendered in this run; ``warnings`` the ``(scene_id, message)`` warnings of the renders of
    all scenes, drawn in this run or reused, in config order. ``frames_index`` is ``build/.../frames/index.json``
    when stills were requested, else ``None``; ``chapters`` the YouTube chapter list
    ``<output>_chapters.txt`` when one was written (the video has chapters and
    ``chapters.youtube``), else ``None``; ``thumbnail`` the thumbnail written after the join
    (with a ``thumbnail:`` config and ``auto``), else ``None``.
    ``guide_passes``: the guide pass files of each scene whose render has them (a ``3d`` scene's,
    a web scene's depth), by scene id. ``disk``: the build folder's size, of it in frames clips, and the
    free disk after the join; ``removed``: the bytes of frames clips deleted in this run
    (``render.keep_intermediates: false``).
    """

    output: Path
    srt: Path
    timings_file: Path
    duration: float
    rendered: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    changed_during_render: list[str] = field(default_factory=list)
    timings: dict[str, Any] = field(default_factory=dict)
    render_seconds: dict[str, float] = field(default_factory=dict)
    warnings: list[tuple[str, str]] = field(default_factory=list)
    frames_index: Path | None = None
    chapters: Path | None = None
    thumbnail: ThumbnailResult | None = None
    guide_passes: dict[str, list[Path]] = field(default_factory=dict)
    disk: BuildUsage | None = None
    removed: int = 0


@dataclass
class SceneRuns:
    """What :func:`render_scenes` did, in config order: scenes rendered, failures
    (``{scene, exit_code, output_tail}``), wall seconds per scene, ``(scene_id, message)``
    worker warnings (:func:`add_reused_warnings` adds those of reused renders) and the bytes of frames clips deleted after their scenes rendered
    (``render.keep_intermediates: false``)."""

    rendered: list[str] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)
    seconds: dict[str, float] = field(default_factory=dict)
    warnings: list[tuple[str, str]] = field(default_factory=list)
    removed: int = 0


@dataclass
class _WorkerRun:
    scene_id: str
    returncode: int
    output: str
    seconds: float


def _check_scenes(project: Project) -> None:
    """The theme's preset is known, every scene's type is registered, its params validate, its beat
    count fits, its beat actions are valid and so are the overlays; the narration,
    music and sound files can be read (before any rendering). Theme tokens, icons and files are
    checked later, of the scenes to draw only."""
    from vidgen import registry, runtime
    from vidgen.actions import plan_actions
    from vidgen.overlap import start_problems
    from vidgen.overlays import check_overlays
    from vidgen.tts.cache import narration_problems

    runtime.current_theme().preset_chain()
    check_drawn_scenes(project, [spec.id for spec in project.config.scenes], theme=None)
    for spec in project.config.scenes:
        cls = registry.get(spec.type).cls
        params = cls.parse_params(spec.params, scene_id=spec.id)
        problem = cls.check_beat_count(len(spec.beats))
        if problem is not None:
            raise VidgenError(f"scene '{spec.id}' (type {spec.type}): {problem}")
        plan_actions(spec.type, cls, spec, params, runtime.current_theme())
    check_overlays(project, runtime.current_theme())
    carried = carry.carry_problems(project.config)
    if carried:
        raise VidgenError("\n".join(["invalid carry", *(f"  {p.location}: {p.message}" for p in carried)]))
    problems = sfx.config_problems(project.config, project.root)
    if problems:
        raise VidgenError("\n".join(["invalid sound effects", *(f"  {loc}: {message}" for loc, message in problems)]))
    problems = [*sound_cues.config_problems(project.config, project.root), *file_problems(project)]
    if problems:
        raise VidgenError("\n".join(["invalid subtitles", *(f"  {loc}: {message}" for loc, message in problems)]))
    from vidgen.music import config_problems as music_problems

    problems = music_problems(project.config, project.root)
    if problems:
        raise VidgenError("\n".join(["invalid music", *(f"  {loc}: {message}" for loc, message in problems)]))
    unreadable = narration_problems(project) or start_problems(project)[0]
    if unreadable:
        raise VidgenError("\n".join(["invalid narration", *(f"  {p.location}: {p.message}" for p in unreadable)]), problems=unreadable)
    from vidgen.thumbnail import thumbnail_problems

    thumb = thumbnail_problems(project, runtime.current_theme())
    if thumb:
        raise VidgenError("\n".join(["invalid thumbnail", *(f"  {p.location}: {p.message}" for p in thumb)]))


def _check_as_drawn(at_start: Project, scene_ids: Collection[str], is_same_code: bool) -> None:
    """:func:`~vidgen.scene_checks.check_drawn_scenes` on ``at_start``, the project the workers load.
    ``is_same_code``: the active session has its extensions, else they are imported again."""
    from vidgen import extensions, runtime

    own_theme = runtime.current_theme().derive(at_start.config.theme, at_start.config.format)
    with runtime.use_context(at_start, own_theme) if is_same_code else extensions.project_session(at_start) as theme:
        check_drawn_scenes(at_start, scene_ids, theme)


def warn_audio(project: Project) -> None:
    """Log one warning for each reason why beats do not have their own current narration: the beats
    and the ``vidgen tts`` command that voices them, or the free one that imports the author's
    recordings. These are as good as vidgen's while their text is the beat's."""
    from vidgen import tts

    statuses = tts.audio_status(project)
    waiting = tts.import_sources(project, statuses)
    owner, other_lines = tts.audio_owner(project) or ("", [])
    outdated = [
        s.beat_id for s in statuses if s.state == "stale" and s.moved_from is None and s.beat_id not in other_lines and s.beat_id not in waiting
    ]
    missing = [s.beat_id for s in statuses if s.state == "missing" and s.beat_id not in waiting]
    to_voice = {s.beat_id for s in statuses if s.moved_from is None} - waiting.keys()
    other_lines = [beat_id for beat_id in other_lines if beat_id in to_voice]
    folder = project_relative(project.audio_dir, project.root)
    recordings = _few([f"{folder}/{beat_id}.mp3" for beat_id in other_lines])
    speaks = f"{recordings} speaks {owner}'s line" if len(other_lines) == 1 else f"{recordings} speak {owner}'s lines"
    for text, beat_ids in (
        (f"{speaks}, not this film's", other_lines),
        (f"audio made for another text or voice: {_few(outdated)}", outdated),
        (f"audio missing for {_few(missing)}; timed from the text", missing),
    ):
        if beat_ids:
            log.warning("%s - run `%s`", text, tts_command(project.config_file, force=False, variant=project.variant))
    for message in tts.recording_warnings(project, statuses):
        log.warning(message)


def warn_takes(project: Project) -> None:
    """Log a warning for each generated take the render shows that was made for another shot."""
    from vidgen.videogen.take_moves import take_warnings

    for message in take_warnings(project):
        log.warning(message)


def warn_images(project: Project) -> None:
    """Log a warning naming scenes whose generated picture is not made yet (a placeholder is
    rendered). Needs the project session's registry."""
    from vidgen.imagegen import find_images

    missing = [i.scene_id for i in find_images(project) if not i.request.exists]
    if missing:
        shown = ", ".join(dict.fromkeys(missing))
        log.warning("generated image not made yet for %s; a placeholder is shown - run `vidgen imagegen` first", shown)


def warn_fonts(project: Project) -> None:
    """Log a warning per font family of the theme that is not installed (once per command, however
    many renders it makes)."""
    from vidgen.fonts import missing_font_message
    from vidgen.render.fingerprint import missing_theme_fonts

    for family in missing_theme_fonts(project):
        log.warning(missing_font_message(family, project.root), extra={"once": True})


def _recorded_render(project: Project, preview: bool, scene_id: str) -> dict[str, Any]:
    """What the last render of the scene recorded about itself (``render`` in its timings);
    empty when there is none or its file is damaged."""
    recorded = _recorded_timings(project, preview, scene_id).get("render")
    return recorded if isinstance(recorded, dict) else {}


def _recorded_timings(project: Project, preview: bool, scene_id: str) -> dict[str, Any]:
    """The timings of the scene's last render; empty when there are none or the file is damaged."""
    try:
        timings = json.loads(scene_timings_path(project, preview, scene_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return timings if isinstance(timings, dict) else {}


def stored_warnings(timings: Mapping[str, Any]) -> list[str]:
    """The warnings kept in the ``timings`` of a scene's render, or in its entry of a video's; none when they are damaged."""
    stored = timings.get("warnings")
    return stored if isinstance(stored, list) and all(isinstance(message, str) for message in stored) else []


def add_reused_warnings(project: Project, preview: bool, runs: SceneRuns, shown: Collection[str]) -> None:
    """Print the warnings kept with the renders of the scenes ``shown`` that ``runs`` did not draw, as when they
    were drawn, and add them to ``runs.warnings`` (config order)."""
    order = {spec.id: i for i, spec in enumerate(project.config.scenes)}
    for scene_id in sorted(set(shown) - set(runs.rendered), key=order.__getitem__):
        for message in stored_warnings(_recorded_timings(project, preview, scene_id)):
            print(f"warning: {message}", file=sys.stderr, flush=True)
            runs.warnings.append((scene_id, message))
    runs.warnings.sort(key=lambda w: order[w[0]])   # stable: a scene's warnings keep their order


def _usable_render(
    project: Project, preview: bool, scene_id: str, no_audio: bool, frames: int = 0, guide_passes: tuple[str, ...] = ()
) -> bool:
    """True if a previous render of the scene can be joined (:func:`_unusable_reason`), current or not."""
    return _unusable_reason(project, preview, scene_id, no_audio, frames, guide_passes) is None


def _is_this_size(project: Project, preview: bool, meta: dict[str, Any]) -> bool:
    fmt = project.render_format(preview)
    return (meta.get("width"), meta.get("height"), meta.get("fps")) == (fmt.width, fmt.height, fmt.fps)


def _unusable_reason(
    project: Project, preview: bool, scene_id: str, no_audio: bool, frames: int = 0, guide_passes: tuple[str, ...] = ()
) -> str | None:
    """Why the scene has no render that can be joined; ``None`` when a previous one exists and matches the current format/audio mode
    (and, when ``frames`` stills per beat are requested, was made with them; when
    ``guide_passes`` are requested and the scene is a ``3d`` one, it drew them and they are there;
    a scene drawn in Chromium was drawn with the WebGL backend asked for now, :func:`_same_webgl`;
    another config's render has this config's inputs, :func:`_fits_config`)."""
    video = scene_video_path(project, preview, scene_id)
    meta = _recorded_render(project, preview, scene_id)
    if not video.is_file() or not meta:
        return "no render yet"
    if not _is_this_size(project, preview, meta):
        return "last rendered at another size or frame rate"
    if not no_audio and meta.get("audio") is not True:
        return "last rendered without sound"
    if frames and not (meta.get("frames") == frames and _has_stills(project, preview, scene_id)):
        return f"no stills at {frames} per beat"
    if not _has_guide_passes(project, preview, scene_id, meta, guide_passes):
        return "guide passes missing"
    if not _same_webgl(project, scene_id, meta):
        return "last rendered with another WebGL backend"
    if not _fits_config(project, scene_id, meta):
        return f"last rendered from {meta['config']}"
    return None


def _is_other_config(project: Project, name: Any) -> bool:
    """Whether the recorded config file ``name`` is another config of the project folder than this
    one; not when none is recorded or it is gone (the config was renamed)."""
    if not isinstance(name, str) or name == project.config_file.name:
        return False
    recorded = project.root / name
    return recorded.is_file() and not recorded.samefile(project.config_file)


def _fits_config(project: Project, scene_id: str, meta: dict[str, Any]) -> bool:
    """Whether a render (its ``meta``) was made from this config, or from another one in the folder
    (:func:`_is_other_config`) whose scene has the same inputs."""
    from vidgen.render.fingerprint import scene_fingerprint

    return not _is_other_config(project, meta.get("config")) or meta.get("fingerprint") == scene_fingerprint(project, scene_id)


def scenes_of_other_configs(project: Project, preview: bool) -> list[str]:
    """The scenes last rendered from another config of the folder with other inputs than this config's."""
    from vidgen import extensions

    recorded = {spec.id: _recorded_render(project, preview, spec.id) for spec in project.config.scenes}
    others = {sid: meta for sid, meta in recorded.items() if _is_other_config(project, meta.get("config"))}
    if not others:
        return []
    with extensions.project_session(project):   # a fingerprint needs the project's scene types
        return [sid for sid, meta in others.items() if not _fits_config(project, sid, meta)]


def scene_webgl(project: Project, scene_id: str) -> str | None:
    """The WebGL backend (``gpu`` or ``swiftshader``, :func:`~vidgen.browser.chromium.webgl_backend`)
    ``scene_id`` is drawn with now when it is drawn in Chromium (a ``3d`` scene, a web scene:
    ``web``, ``space``, a type built on ``web``); ``None`` for every other scene."""
    from vidgen.browser.chromium import webgl_backend
    from vidgen.config import is_web_scene_type

    kind = project.scene(scene_id).type
    return webgl_backend() if kind == "3d" or is_web_scene_type(kind) else None


def _same_webgl(project: Project, scene_id: str, meta: dict[str, Any]) -> bool:
    """Whether a render (its ``meta``) of a scene drawn in Chromium was drawn with the WebGL backend
    asked for now (:func:`scene_webgl`; a render that records none was made before vidgen recorded
    it and counts as SwiftShader, the default); other scenes: always true."""
    wanted = scene_webgl(project, scene_id)
    return wanted is None or meta.get("webgl", "swiftshader") == wanted


def _record_run(project: Project, preview: bool, scene_id: str, seconds: float, earlier: Any = None) -> dict[str, Any]:
    """The timings the worker just wrote for ``scene_id``, with ``render.seconds``, its wall time,
    added (and written) and, for a scene drawn in Chromium, ``render.webgl``: the backend the
    worker ran under (its environment is this one's). ``earlier``: the seconds recorded before, given when
    this run drew no page frames; a scene drawn in Chromium then reused its clip and keeps the longer time."""
    path = scene_timings_path(project, preview, scene_id)
    timings = json.loads(path.read_text(encoding="utf-8"))
    webgl = scene_webgl(project, scene_id)
    if webgl is not None and is_seconds(earlier):
        seconds = max(seconds, earlier)
    if isinstance(timings.get("render"), dict):
        timings["render"] |= {"seconds": round(seconds, 3), **({"webgl": webgl} if webgl is not None else {})}
        write_json(path, timings)
    return timings


def scene_pass_clips(project: Project, preview: bool, scene_id: str, passes: tuple[str, ...] | list[str]) -> dict[str, Path]:
    """The lossless clips of those guide ``passes`` a render of ``scene_id`` draws (pass -> file): all three
    of a ``3d`` scene (``<render_dir>/three_d/<scene>.<pass>.mkv``), ``depth`` of a web
    scene (``<render_dir>/web/<scene>.depth.mkv``); none of other scene types."""
    from vidgen.three_d.passes import pass_clip
    from vidgen.web.depth import WEB_GUIDE_PASSES
    from vidgen.web.entry import is_web_type

    kind = project.scene(scene_id).type
    if kind == "3d":
        return {mode: pass_clip(project.render_dir(preview) / "three_d", scene_id, mode) for mode in passes}
    if is_web_type(kind):
        return {mode: pass_clip(project.render_dir(preview) / "web", scene_id, mode) for mode in passes if mode in WEB_GUIDE_PASSES}
    return {}


def _scene_pass_files(project: Project, preview: bool, scene_id: str, passes: tuple[str, ...] | list[str]) -> list[Path]:
    """The files those guide ``passes`` of ``scene_id`` leave: their clips (:func:`scene_pass_clips`) and,
    for a ``3d`` scene's mask, its colour table."""
    from vidgen.three_d.passes import mask_table_path

    files = list(scene_pass_clips(project, preview, scene_id, passes).values())
    if "mask" in passes and project.scene(scene_id).type == "3d":
        files.append(mask_table_path(project.render_dir(preview) / "three_d", scene_id))
    return files


def _has_guide_passes(project: Project, preview: bool, scene_id: str, meta: dict[str, Any], guide_passes: tuple[str, ...]) -> bool:
    """Whether the render (its ``meta``) of a scene drew those of ``guide_passes`` it draws
    (:func:`scene_pass_clips`) and their files are there (a scene that draws none: always true)."""
    drawn = list(scene_pass_clips(project, preview, scene_id, guide_passes))
    made = meta.get("guide_passes") or []
    return all(p in made for p in drawn) and all(f.is_file() for f in _scene_pass_files(project, preview, scene_id, drawn))


def guide_pass_outputs(project: Project, preview: bool) -> dict[str, list[Path]]:
    """The guide pass files of each scene whose current render drew some (its timings record them:
    a ``3d`` scene's passes, a web scene's depth), by scene id."""
    out: dict[str, list[Path]] = {}
    for spec in project.config.scenes:
        made = _recorded_render(project, preview, spec.id).get("guide_passes") or []
        files = [f for f in _scene_pass_files(project, preview, spec.id, made) if f.is_file()] if made else []
        if files:
            out[spec.id] = files
    return out


def current_render(
    project: Project, preview: bool, scene_id: str, no_audio: bool, frames: int = 0, guide_passes: tuple[str, ...] = (), overlays: Any = None,
) -> bool:
    """True if the scene's render is usable (:func:`_usable_render`) and was made from the inputs
    it has now (its recorded render fingerprint matches; ``overlays``: see :func:`scene_fingerprint`)."""
    from vidgen.render.fingerprint import scene_fingerprint

    if not _usable_render(project, preview, scene_id, no_audio, frames, guide_passes):
        return False
    return _recorded_render(project, preview, scene_id).get("fingerprint") == scene_fingerprint(project, scene_id, overlays)


def _has_stills(project: Project, preview: bool, scene_id: str) -> bool:
    return all(
        path.is_file()
        for path in (
            scene_frames_dir(project, preview, scene_id) / "index.json",
            scene_layout_path(project, preview, scene_id),
            scene_activity_path(project, preview, scene_id),
        )
    )


def _tail(text: str, lines: int = TAIL_LINES) -> str:
    """The last ``lines`` lines of worker output, progress-bar carriage returns resolved, without
    its progress lines."""
    cleaned = [line.rsplit("\r", 1)[-1] for line in text.replace("\r\n", "\n").split("\n")]
    cleaned = [line for line in cleaned if line.strip() and not line.startswith(PROGRESS_PREFIX)]
    return "\n".join(cleaned[-lines:])


def progress_lines(pending: str, chunk: str) -> tuple[list[str], str]:
    """The worker's progress lines (:data:`PROGRESS_PREFIX` removed) completed by ``chunk`` of its
    output, and the unfinished rest to pass with the next chunk."""
    *lines, rest = (pending + chunk).replace("\r\n", "\n").split("\n")
    return [line.removeprefix(PROGRESS_PREFIX).strip() for line in lines if line.startswith(PROGRESS_PREFIX)], rest


def _run_worker(
    project: Project, preview: bool, scene_id: str, no_audio: bool, live: bool, frames: int = 0, guide_passes: tuple[str, ...] = (),
    on_progress: Callable[[str], None] | None = None, browsers: int = 1,
) -> _WorkerRun:
    """Run the worker for one scene; its output is captured (and echoed to stderr if ``live``);
    each progress line it prints (frames drawn) is passed to ``on_progress``. The worker ends when
    this process does, or when this function raises (:func:`vidgen.render.worker.watch_parent`)."""
    cmd = [
        sys.executable, "-m", "vidgen.render.worker", str(project.config_file), scene_id,
        "--quality", "draft" if project.draft else "preview" if preview else "final",
        "--watch-parent",
    ]
    if project.variant:
        cmd += ["--variant", project.variant]
    if no_audio:
        cmd.append("--no-audio")
    if live:
        cmd.append("--progress")
    if frames:
        cmd += ["--frames", str(frames)]
    if guide_passes:
        cmd += ["--guide-passes", ",".join(guide_passes)]
    cmd += ["--intermediate", project.config.render.intermediate]   # also when the command line chose it
    if browsers > 1:
        cmd += ["--browsers", str(browsers)]
    if project.bare:
        cmd.append("--bare")
    if not project.takes_shown:
        cmd.append("--source")
    # Scenes never need the ElevenLabs key: keep it out of the processes that run scene code.
    env = {k: v for k, v in os.environ.items() if k != API_KEY_ENV}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    # A fixed hash seed makes renders reproducible: with Python's per-process random seed, the
    # frames of a camera move differed by a few pixel values between renders (set iteration
    # order); the scene gallery's committed GIFs must not change on every run.
    env.setdefault("PYTHONHASHSEED", "0")
    started = time.monotonic()
    # The same process group: Ctrl+C and the MCP server's timeout stop the whole group.
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=project.root)
    assert proc.stdin is not None and proc.stdout is not None
    chunks: list[bytes] = []
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    pending = ""
    try:
        while chunk := proc.stdout.read1(4096):
            chunks.append(chunk)
            if live:
                sys.stderr.buffer.write(chunk)
                sys.stderr.flush()
            if on_progress is not None:
                lines, pending = progress_lines(pending, decoder.decode(chunk))
                for line in lines:
                    on_progress(line)
        returncode = proc.wait()
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):   # the worker got the Ctrl+C too: it removes its unfinished files
            with suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=WORKER_END_SECONDS)
        proc.stdin.close()
        with suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=WORKER_END_SECONDS)
        raise
    proc.stdin.close()
    output = b"".join(chunks).decode("utf-8", errors="replace")
    return _WorkerRun(scene_id, returncode, output, time.monotonic() - started)


def _failure_details(run: _WorkerRun) -> dict[str, Any]:
    """A failed worker as JSON data: ``{scene, exit_code, output_tail}``."""
    return {"scene": run.scene_id, "exit_code": run.returncode, "output_tail": _tail(run.output)}


def _failure_message(run: _WorkerRun, live: bool) -> str:
    head = f"scene '{run.scene_id}' failed (worker exit code {run.returncode})"
    if live:
        return f"{head}; see the output above"
    return f"{head}:\n{_tail(run.output) or '(no output)'}"


def _runs(
    task: Callable[[int, str], _WorkerRun], scene_ids: list[str], jobs: int, after: Mapping[str, str] | None = None
) -> Iterator[_WorkerRun]:
    """Run ``task(index, scene_id)`` for every scene and yield results as they complete.

    ``jobs == 1`` runs them one after the other in this thread. Otherwise a thread pool runs
    ``jobs`` workers at once; if the consumer stops early, queued scenes are cancelled and the
    running ones are waited for. ``after``: ``{scene: scene it must start after}`` (a carry); the earlier scene must come first in ``scene_ids``, so it has started (the
    pool starts tasks in order) before the later one waits for it.
    """
    if jobs == 1:
        for i, sid in enumerate(scene_ids, start=1):
            yield task(i, sid)
        return
    done = {sid: threading.Event() for sid in scene_ids}
    waits = {sid: done[before] for sid, before in (after or {}).items() if sid in done and before in done}

    def ordered(i: int, sid: str) -> _WorkerRun:
        try:
            if sid in waits:
                waits[sid].wait()
            return task(i, sid)
        finally:
            done[sid].set()

    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        futures = [pool.submit(ordered, i, sid) for i, sid in enumerate(scene_ids, start=1)]
        for future in as_completed(futures):
            yield future.result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _carry_from_current(project: Project, preview: bool, scene_id: str, before: str) -> bool:
    """Whether ``scene_id``'s render carried objects from the render ``before`` has now (same
    fingerprint)."""
    from vidgen.render.fingerprint import scene_fingerprint

    return _recorded_render(project, preview, scene_id).get("carry_from") == scene_fingerprint(project, before)


def with_carried(project: Project, preview: bool, scene_ids: list[str], followers: Collection[str] | None = None) -> list[str]:
    """``scene_ids`` (in config order) plus what continuity needs rendered with them: the scene before a scene that carries objects, when its record of them is missing or
    was made from other inputs; and a scene carrying objects from a scene in the list, when its
    render did not start from that scene's current end (with ``followers``: only one of these)."""
    deps = carry.carried_from(project.config)
    ids = set(scene_ids)
    changed = bool(deps)
    while changed:
        changed = False
        for after, before in deps.items():
            if after in ids and before not in ids and not carry.record_current(project, preview, before):
                ids.add(before)
                changed = True
            is_wanted = followers is None or after in followers
            if before in ids and after not in ids and is_wanted and not _carry_from_current(project, preview, after, before):
                ids.add(after)
                changed = True
    return [s.id for s in project.config.scenes if s.id in ids]


def _split_scenes(project: Project, scene_ids: list[str]) -> list[str]:
    """The ``web`` scenes among ``scene_ids`` that several browsers may draw (``split: true``),
    without those that carry objects from or to another scene, whose renders have an order."""
    from vidgen.web.entry import is_web_type, web_flag

    deps = carry.carried_from(project.config)
    specs = [project.scene(sid) for sid in scene_ids if sid not in {*deps, *deps.values()}]
    return [spec.id for spec in specs if is_web_type(spec.type) and web_flag(spec, "split")]


def _render_scenes(
    project: Project, preview: bool, scene_ids: list[str], no_audio: bool, keep_going: bool, jobs: int, frames: int = 0,
    guide_passes: tuple[str, ...] = (), reasons: Mapping[str, list[str]] | None = None,
) -> SceneRuns:
    """Render ``scene_ids`` (with what their carries need: :func:`with_carried`) with up to ``jobs``
    workers; a scene that carries objects starts after the scene before it. The scenes of
    :func:`_split_scenes` come last, one at a time, each with ``jobs`` browsers. ``reasons``: why each is
    rendered, for its first line.

    Without ``keep_going`` the first failure raises (with ``jobs > 1``, scenes already running
    finish first). ``post_scene`` is dispatched here, in the parent, after each success; then,
    with ``render.keep_intermediates: false``, the scene's frames clip is deleted.
    """
    live = jobs == 1 and sys.stderr.isatty()
    total = len(scene_ids)
    order = {sid: i for i, sid in enumerate(scene_ids)}
    earlier = {sid: _recorded_render(project, preview, sid).get("seconds") for sid in scene_ids}
    runs = SceneRuns()
    print_lock = threading.Lock()

    def say(message: str, err: bool = False) -> None:
        with print_lock:
            print(message, file=sys.stderr if err else sys.stdout, flush=True)

    def task(scene_id: str, browsers: int = 1) -> _WorkerRun:
        index = order[scene_id] + 1
        why = reasons_text((reasons or {}).get(scene_id, []))
        say(f"[{index}/{total}] {scene_id}: rendering" + (f" ({why})" if why else ""))
        shown = None if live else (lambda line: say(f"[{index}/{total}] {scene_id}: {line}"))   # live: the worker's own lines show
        return _run_worker(project, preview, scene_id, no_audio, live, frames, guide_passes, shown, browsers)

    split = _split_scenes(project, scene_ids) if jobs > 1 else []
    together = [sid for sid in scene_ids if sid not in split]
    for run in chain(
        _runs(lambda _, sid: task(sid), together, jobs, carry.carried_from(project.config)),
        (task(sid, jobs) for sid in split),
    ):
        if run.returncode != 0:
            runs.failed.append(_failure_details(run))
            message = _failure_message(run, live)
            if not keep_going:
                rendered = sorted(runs.rendered, key=order.__getitem__)
                raise VidgenError(message, details={"failed": runs.failed, "rendered": rendered})
            say(f"error: {message}", err=True)
            continue
        for line in run.output.splitlines():
            if line.startswith("warning: "):
                runs.warnings.append((run.scene_id, line.removeprefix("warning: ")))
                if not live:  # re-print the worker's warnings (live output has shown them already)
                    say(line, err=True)
        drew_frames = any(line.startswith(PROGRESS_PREFIX) for line in run.output.splitlines())
        timings = _record_run(project, preview, run.scene_id, run.seconds, None if drew_frames else earlier[run.scene_id])
        say(
            f"[{order[run.scene_id] + 1}/{total}] {run.scene_id}: done, "
            f"{timings['duration']:.2f} s of video in {run.seconds:.1f} s"
        )
        hooks.dispatch(
            "post_scene",
            project,
            scene_id=run.scene_id,
            video=scene_video_path(project, preview, run.scene_id),
            timings=timings,
            frames=scene_frames_dir(project, preview, run.scene_id) if frames else None,
            preview=preview,
            variant=project.variant,
        )
        runs.rendered.append(run.scene_id)
        runs.seconds[run.scene_id] = round(run.seconds, 3)
        if not project.config.render.keep_intermediates:
            runs.removed += remove_frames_clips(project, preview, [run.scene_id])
    runs.rendered.sort(key=order.__getitem__)
    runs.failed.sort(key=lambda f: order[f["scene"]])
    runs.warnings.sort(key=lambda w: order[w[0]])  # stable: a scene's warnings keep their order
    return runs


def _render_lock(project: Project, preview: bool) -> AbstractContextManager[None]:
    """The lock of the render folder: another process that renders into it is refused."""
    folder = project.render_dir(preview)
    return folder_lock(project.build_dir / LOCKS_DIR / f"{folder.name}.lock", f"the renders in {folder.relative_to(project.root).as_posix()}/")


def render_scenes(
    project: Project, preview: bool, scene_ids: list[str], jobs: int = 1, frames: int = 0, guide_passes: tuple[str, ...] = (),
) -> SceneRuns:
    """Render only ``scene_ids`` (with narration sounds, ``frames`` stills per beat, and the
    ``guide_passes`` of ``3d`` scenes), without joining the video; used by ``vidgen storyboard``
    and ``vidgen generate inputs --guide``.

    Checks the scenes and (if any is rendered) warns about missing/stale audio like
    :func:`render_project`, then runs
    the workers (``jobs`` at a time; the first failure raises :class:`VidgenError`) and
    dispatches ``post_scene`` after each. A render of the same folder in another process is
    refused. ``pre_render``/``post_render`` are not dispatched (no
    video is made). The combined ``frames/index.json`` is removed when a scene is rendered, as
    it no longer matches the scenes' stills.
    """
    from vidgen import extensions

    if frames < 0:
        raise VidgenError("frames per beat must not be negative")
    with extensions.project_session(project) as theme:
        _check_scenes(project)
        warn_fonts(project)
        if not scene_ids:
            return SceneRuns()
        with _render_lock(project, preview):
            warn_audio(project)
            warn_takes(project)
            mark_new_recordings(project)
            narration_dir(project)   # trimmed lines are made once, not by each worker
            warn_images(project)
            to_render = with_carried(project, preview, scene_ids)
            check_drawn_scenes(project, to_render, theme)
            remove_file(project.render_dir(preview) / "frames" / "index.json")
            return _render_scenes(project, preview, to_render, no_audio=False, keep_going=False, jobs=jobs, frames=frames, guide_passes=guide_passes)


@dataclass
class JoinParts:
    """What :func:`prepare_join` made for joining the scenes: the combined ``timings``, the scene
    ``videos`` and their ``frames`` counts, the padded scene WAVs ``audios`` (one summed track
    with crossfades), the effects track ``sfx`` and the finished ``mix`` (``None`` when not
    written), the frames each scene ``overlaps`` the one before, the ``xfade`` ``kinds`` into
    scenes 2.., the overlay ``clips`` a push / wipe moves and the FFMETADATA file ``metadata``."""

    timings: dict[str, Any]
    videos: list[Path]
    frames: list[int]
    audios: list[Path]
    sfx: Path | None
    mix: Path | None
    overlaps: list[int]
    kinds: list[str]
    clips: list[tuple[Path, int]]
    metadata: Path


@dataclass(frozen=True)
class Excerpt:
    """A join of some of the film's scenes (:mod:`vidgen.render.only`): the file ``output``, the folder
    ``work_dir`` for its tracks, and by scene id the frames cut from the end of a scene, over which the
    film would already show the next scene, which the excerpt leaves out (``tails``)."""

    output: Path
    work_dir: Path
    tails: Mapping[str, int] = field(default_factory=dict)


def join_scenes(project: Project, preview: bool, no_audio: bool, ffmpeg: str, excerpt: Excerpt | None = None) -> tuple[Path, dict[str, Any]]:
    """Join every scene's render (config order) into the final video, or into an ``excerpt`` when the config
    of ``project`` has only some of the film's scenes; returns it and the
    combined timings mapping (the tracks and timings come from :func:`prepare_join`, written
    into ``<render_dir>/padded``). A final render follows ``render.crf`` and ``render.max_mb``
    (:func:`~vidgen.render.size_limit.write_film`); the timings then have ``encode``."""
    padded_dir = project.render_dir(preview) / "padded" if excerpt is None else excerpt.work_dir
    parts = prepare_join(project, preview, no_audio, ffmpeg, padded_dir, excerpt)
    fmt = project.render_format(preview)
    output = project.output_path(preview) if excerpt is None else excerpt.output
    output.parent.mkdir(parents=True, exist_ok=True)  # the SRT and chapter list go there too
    scene_starts = [round(scene["start"] * fmt.fps) for scene in parts.timings["scenes"][1:]]

    def join(path: Path, crf: int | None = None) -> None:
        ff.join(
            ffmpeg, parts.videos, parts.audios, path, padded_dir,
            sfx=parts.sfx,
            mix=parts.mix,
            crossfades=parts.overlaps[1:] if any(parts.overlaps) else None,
            frames=parts.frames,
            fps=fmt.fps,
            kinds=parts.kinds[1:],
            overlays=parts.clips or None,
            metadata=parts.metadata,
            language=audio_language(project),
            audio_bitrate=project.config.audio.bitrate,
            crf=crf,
            keyframes=scene_starts,
        )

    settings = project.config.render
    if limits_film(settings, preview):
        frames = sum(parts.frames) - sum(parts.overlaps)
        parts.timings["encode"] = write_film(join, output, padded_dir, settings, frames, fmt.fps, scene_starts)
    else:
        has_cut_scenes = excerpt is not None and bool(excerpt.tails)   # those are lossless: no stream to deliver
        join(output, int(ff.VIDEO_CRF) if has_cut_scenes else None)
    return output, parts.timings


def audio_language(project: Project) -> str | None:
    """The ISO 639-2 code written as the audio stream's language, or ``None``."""
    return language_rules(project.config.language).iso639_2 if project.config.language else None


def prepare_join(
    project: Project, preview: bool, no_audio: bool, ffmpeg: str, padded_dir: Path, excerpt: Excerpt | None = None
) -> JoinParts:
    """Everything the join of the scenes' renders (config order) needs but the pictures: the
    combined timings and the audio tracks, written into ``padded_dir``.

    Each scene's audio (Manim's WAV, or silence for silent scenes and ``no_audio``) is padded to
    the exact length of its video (``padded/scenes/<id>.wav``). Lengths are measured from the rendered videos; the sample
    count of each scene is taken from the cumulative time, so rounding never accumulates.

    The scenes' sound effects (their timings' ``sfx``, scene times) are placed at video times on
    one track for the whole video, ``padded/sfx.wav`` (none without effects or with
    ``no_audio``), which the final mux adds to the narration track. Unless
    ``no_audio``, :func:`vidgen.mix.mix_audio` then adds the music, ducks and normalises it into
    ``padded/mix.wav`` (with music or ``audio.normalize``; else it only measures the loudness)
    and the combined timings gain ``mix``, its report.

    Crossfades start a scene before the one before it ends: every later time (beats, SRT,
    effects, music, chapters) follows the overlapped starts, the scenes' sound is summed into
    ``padded/voice.wav`` (the earlier scene's silent tail fading out) and the pictures are
    blended by :func:`vidgen.render.ffmpeg.join` (the video is then encoded once instead of
    stream-copied). Scenes with a transition get ``transition: {type, duration, overlap}`` in the
    combined timings.

    The published chapters (starting at the joined scenes' starts, from 0:00) go into the
    combined timings' ``chapters`` and, with ``chapters.metadata``, into the MP4 with its tags
    (``padded/metadata.txt``, FFMETADATA).

    Each scene's ``fingerprint`` (as its render recorded it) and ``intermediate`` (the setting it
    depends on, also from the command line) go into the combined timings for
    :func:`outdated_video_note`; its render's ``warnings`` for ``vidgen publish``.

    With an ``excerpt``, a scene whose overlays wait beside its first frames for a push or wipe gets
    them back also where that transition is left out.
    """
    fmt = project.render_format(preview)
    videos: list[Path] = []
    audios: list[Path] = []
    scenes: list[dict[str, Any]] = []
    shifted: list[str] = []
    events: list[sfx.SfxEvent] = []
    renders = _scene_renders(project, preview)
    if excerpt is not None:
        renders = _without_tails(project, renders, excerpt, fmt.fps, ffmpeg)
    overlaps = _overlaps(project, fmt.fps, renders)
    sample_overlaps: list[int] = []
    offset = 0.0
    end_sample = 0
    portrait = fmt.height > fmt.width
    kinds: list[str] = []  # xfade transition into each scene
    clips: list[tuple[Path, int]] = []  # overlays of frames a push / wipe moves, at output frames
    start_frame = 0
    for i, (spec, (video, timings, duration)) in enumerate(zip(project.config.scenes, renders)):
        offset -= overlaps[i] / fmt.fps
        sample_overlaps.append(end_sample - round(offset * ff.AUDIO_RATE) if i else 0)
        drawn = timings.get("render", {}).get("overlays") or {}
        if drawn.get("timed") and drawn.get("start") is not None and abs(drawn["start"] - offset) > 1.5 / fmt.fps:
            shifted.append(f"'{spec.id}' starts at {offset:.2f} s, planned {drawn['start']:.2f} s")
        samples = round((offset + duration) * ff.AUDIO_RATE) - round(offset * ff.AUDIO_RATE)
        wav = scene_audio_path(project, preview, spec.id)
        audio = padded_dir / "scenes" / f"{spec.id}.wav"  # apart from voice.wav, sfx.wav and mix.wav
        ff.pad_audio(ffmpeg, wav if wav.is_file() and not no_audio else None, audio, samples)
        scene_sfx = [sfx.SfxEvent.from_json(e).shifted(offset) for e in timings.get("sfx", [])]
        events += scene_sfx
        entry: dict[str, Any] = {
            "id": spec.id,
            "type": spec.type,
            "start": round(offset, 6),
            "duration": round(duration, 6),
            "beats": [
                {**beat, "start": round(offset + beat["start"], 6), "end": round(offset + beat["end"], 6)}
                for beat in timings["beats"]
            ],
        }
        fingerprint = timings.get("render", {}).get("fingerprint")
        if fingerprint is not None:  # as recorded, not computed now: --scene joins out-of-date renders too
            entry["fingerprint"] = fingerprint
        warnings = stored_warnings(timings)
        if warnings:
            entry["warnings"] = warnings
        if scene_sfx:
            entry["sfx"] = [e.to_json() for e in scene_sfx]
        if timings.get("ambience"):  # a stage's rain bed, at video times
            entry["ambience"] = [
                {**bed, "start": round(offset + bed["start"], 6), "end": round(offset + bed["end"], 6)} for bed in timings["ambience"]
            ]
        transition = transitions.effective(project.config, i)
        if transition.type != "cut":
            entry["transition"] = {"type": transition.type, "duration": transition.seconds, "overlap": round(overlaps[i] / fmt.fps, 6)}
            way = transitions.direction(transition, portrait)
            if way is not None:
                entry["transition"]["direction"] = way
        kinds.append(transitions.xfade_name(transition, portrait))
        clip = scene_overlay_path(project, preview, spec.id)
        if (excerpt is not None or transitions.moves_pictures(transition)) and clip.is_file():  # its moving frames' overlays
            clips.append((clip, start_frame))
        start_frame += round(duration * fmt.fps) - (overlaps[i + 1] if i + 1 < len(overlaps) else 0)
        scenes.append(entry)
        videos.append(video)
        audios.append(audio)
        offset += duration
        end_sample = round(offset * ff.AUDIO_RATE)
    if shifted and excerpt is None:   # an excerpt's scenes keep the film's times on purpose
        log.warning(
            "overlays timed in the video are off where a scene does not start where it was planned "
            "(an earlier scene ran longer or shorter than its narration): %s", "; ".join(shifted)
        )
    voice = padded_dir / "voice.wav"
    remove_file(voice)
    if any(overlaps):  # crossfades: the scenes' sound overlaps too, summed into one track
        transitions.write_voice_track(audios, sample_overlaps, voice, ff.AUDIO_RATE)
        audios = [voice]
    track = padded_dir / "sfx.wav"
    remove_file(track)
    if events and not no_audio:
        samples = round(offset * ff.AUDIO_RATE)
        # music stings duck under the narration like the music
        ducking = mix.sting_ducking(project, {"scenes": scenes}, samples) if any(e.duck for e in events) else None
        library = sfx.SoundLibrary(project.root)
        stings = musicfit.composed_stings(project, {"scenes": scenes}, events, library)  # played by composed music's instruments
        sfx.write_track(track, events, samples, library, project.config.sfx.gain, ducking, stings)
    if designs_ambience(project.config.scenes):   # the scenes' and beats' ambience beds, at video times
        _add_designed_ambience(project, scenes, offset)
    combined: dict[str, Any] = {
        "title": project.config.title,
        "variant": project.variant,
        "language": project.config.language,
        "preview": preview,
        **({"draft": True} if project.draft else {}),
        "format": {"width": fmt.width, "height": fmt.height, "fps": fmt.fps},
        "audio": not no_audio,
        "duration": round(offset, 6),
        "vidgen": __version__,
        "intermediate": project.config.render.intermediate,
        "scenes": scenes,
    }
    chapters = chapter_export.joined_chapters(project.config, scenes, offset)
    combined["chapters"] = [chapter_export.chapter_json(c) for c in chapters]
    metadata = padded_dir / "metadata.txt"
    write_text_atomic(  # never CRLF: ffmpeg would cut a tag of several lines at its first one
        metadata, chapter_export.ffmetadata(chapter_export.video_tags(project.config), chapters if project.config.chapters.metadata else ())
    )
    mixed = padded_dir / "mix.wav"
    remove_file(mixed)
    if not no_audio:
        report = mix.mix_audio(project, combined, audios, track if track.is_file() else None, mixed)
        combined["mix"] = report.to_json()
    return JoinParts(
        timings=combined,
        videos=videos,
        frames=[round(d * fmt.fps) for _, _, d in renders],
        audios=audios,
        sfx=track if track.is_file() else None,
        mix=mixed if mixed.is_file() else None,
        overlaps=overlaps,
        kinds=kinds,
        clips=clips,
        metadata=metadata,
    )


def _add_designed_ambience(project: Project, scenes: list[dict[str, Any]], duration: float) -> None:
    """Add each scene's and beat's ``ambience`` beds (:func:`vidgen.sound_design.ambience_entries`)
    to the joined scenes' timings (video seconds), a beat's fractions counting over its
    narration."""
    from vidgen.overlap import line_seconds
    from vidgen.sound_design import BeatSlot, SceneSlot, ambience_entries
    from vidgen.videoplan import beat_seconds

    slots = []
    for spec, scene in zip(project.config.scenes, scenes):
        by_id = {b.id: b for b in spec.beats}
        beats = [
            BeatSlot(by_id[b["id"]], b["start"], b["end"], line_seconds(project, b["id"], beat_seconds(project, b["id"], b["text"])))
            for b in scene["beats"] if b["id"] in by_id
        ]
        slots.append(SceneSlot(spec, scene["start"], scene["duration"], beats))
    for scene, entries in zip(scenes, ambience_entries(project, slots, duration)):
        if entries:
            scene["ambience"] = [*scene.get("ambience", []), *entries]


def _scene_renders(project: Project, preview: bool) -> list[tuple[Path, dict[str, Any], float]]:
    """Every scene's rendered video, timings and measured length (config order)."""
    out = []
    render_dir = project.render_dir(preview)
    for spec in project.config.scenes:
        video = scene_video_path(project, preview, spec.id)
        timings_file = scene_timings_path(project, preview, spec.id)
        if not (video.is_file() and timings_file.is_file()):
            raise VidgenError(f"scene '{spec.id}' has no render in {render_dir}; render it first")
        out.append((video, json.loads(timings_file.read_text(encoding="utf-8")), ff.probe(video).duration))
    return out


def _without_tails(
    project: Project, renders: list[tuple[Path, dict[str, Any], float]], excerpt: Excerpt, fps: int, ffmpeg: str
) -> list[tuple[Path, dict[str, Any], float]]:
    """``renders`` (config order) without the ``excerpt.tails`` at their ends, but never without narration:
    a shortened scene is a lossless copy in ``excerpt.work_dir``."""
    out = []
    for spec, (video, timings, duration) in zip(project.config.scenes, renders):
        frames = round(duration * fps)
        speech_end = max((beat["end"] for beat in timings["beats"]), default=None)
        tail = min(excerpt.tails.get(spec.id, 0), transitions.silent_tail(frames, speech_end, 1, fps))
        if tail > 0:
            shortened = excerpt.work_dir / "scenes" / f"{spec.id}.mp4"   # as the padded sound: apart from the join's own files
            ff.copy_first_frames(ffmpeg, video, shortened, frames - tail)
            video, duration = shortened, (frames - tail) / fps
        out.append((video, timings, duration))
    return out


def _overlaps(project: Project, fps: int, renders: list[tuple[Path, dict[str, Any], float]]) -> list[int]:
    """Frames each scene overlaps the one before (crossfades, pushes, wipes), from
    the renders; warns where one had to be shortened (a reused render ends with less silence
    than the plan gave it)."""
    config = project.config
    if not transitions.has_transitions(config):
        return [0] * len(renders)
    frames = [round(duration * fps) for _, _, duration in renders]
    speech = [max(b["end"] for b in timings["beats"]) if timings["beats"] else None for _, timings, _ in renders]
    overlaps = transitions.join_overlaps(config, fps, frames, speech)
    for i, spec in enumerate(config.scenes):
        t = transitions.effective(config, i)
        wanted = min(transitions.requested_frames(t, fps), frames[i]) if t.overlaps else 0
        if overlaps[i] < wanted:
            log.warning(
                "the %s into '%s' is %.2f s instead of %.2f s: '%s' ends with only that much silence "
                "(render it again so it is held for the transition)",
                t.type, spec.id, overlaps[i] / fps, wanted / fps, config.scenes[i - 1].id,
            )
    return overlaps


def video_cues(project: Project, timings: dict[str, Any]) -> list[Cue]:
    """The spoken cues of the video with the combined ``timings``: word
    times from the narration MP3s, what the TTS got for each beat, its speaker, the language, the config's interruptions."""
    spoken = {beat.id: project.spoken(beat) for _, beat in project.beats()}
    return cues_from_timings(
        timings, project.narration_dir, project.pronunciation, project.speaker_tags(), project.config.language, spoken, project.interrupted_lines()
    )


def subtitle_cues(project: Project, timings: dict[str, Any]) -> list[Cue]:
    """:func:`video_cues`, those of ``subtitles.file`` and, with ``subtitles.sounds``, the descriptions
    of the sounds and the music among them: what the subtitle files of a render hold."""
    cues = with_file_cues(project, video_cues(project, timings), file_cues(project, timings["duration"]))
    return with_sounds(cues, heard_sounds(project, timings), timings["duration"])


def description_sources(project: Project) -> list[str]:
    """What a description names after the chapters, each when there is one: the numbered references with the
    figure credits (not with ``citations.description`` false), and the line about generated takes."""
    from vidgen.videogen.compose import credit_line

    cited = description_text(project.config.scenes) if project.config.citations.description else ""
    return [part for part in (cited, credit_line(project)) if part]


def write_chapter_list(project: Project, preview: bool, timings: dict[str, Any], warn: bool = True, path: Path | None = None) -> Path | None:
    """Write the description file (``path``, default ``<output>_chapters.txt``): the YouTube chapter list from the
    combined timings' ``chapters`` (why YouTube would ignore it is logged unless
    not ``warn``: an audio-only render's list is for a podcast's show notes) and,
    after it, the numbered references and figure credits of the scenes and, when the
    film shows generated takes, "Includes AI-generated footage (models)."; returns its
    path, or ``None`` (and removes an old file) when there is none of these (no chapters or
    ``chapters.youtube`` false, no references or ``citations.description`` false, no takes)."""
    path = path or project.chapters_path(preview)
    chapters = [chapter_export.chapter_from_json(c) for c in timings.get("chapters", [])]
    if not project.config.chapters.youtube:
        chapters = []
    cited = "\n\n".join(description_sources(project))
    if not chapters and not cited:
        write_text_keeping_edits(project, preview, path, None)
        return None
    write_text_keeping_edits(project, preview, path, chapter_export.chapters_file_text(chapters, cited))
    for problem in chapter_export.youtube_problems(chapters) if warn else []:
        log.warning("%s", problem)
    return path


def write_frames_index(project: Project, preview: bool, timings: dict[str, Any], frames: int) -> Path:
    """Combine the scenes' ``frames/<id>/index.json`` into ``frames/index.json`` (config order).

    Each still gets ``time`` in the video (scene start + its time in the scene), ``scene_time``
    and ``path`` relative to the ``frames`` folder; each scene its ``layout`` and ``activity``
    files (relative to the ``frames`` folder). A scene without stills of this ``frames``
    count (a ``pre_render`` hook kept it from rendering) gets none, with a warning.
    """
    root = project.render_dir(preview) / "frames"
    scenes = []
    for scene in timings["scenes"]:
        index_file = scene_frames_dir(project, preview, scene["id"]) / "index.json"
        index = json.loads(index_file.read_text(encoding="utf-8")) if index_file.is_file() else {}
        if index.get("per_beat") != frames:  # only if a pre_render hook kept a scene from rendering
            log.warning("scene '%s' has no stills at %d per beat; render it again to get them", scene["id"], frames)
            index = {"frames": []}
        stills = [
            {
                **still,
                "time": round(scene["start"] + still["time"], 6),
                "scene_time": still["time"],
                "path": f"{scene['id']}/{still['path']}",
            }
            for still in index["frames"]
        ]
        layout = scene_layout_path(project, preview, scene["id"])
        activity = scene_activity_path(project, preview, scene["id"])
        scenes.append(
            {
                "id": scene["id"],
                "start": scene["start"],
                "duration": scene["duration"],
                "layout": f"../layout/{layout.name}" if stills and layout.is_file() else None,
                "activity": f"../activity/{activity.name}" if stills and activity.is_file() else None,
                "frames": stills,
            }
        )
    combined = {
        "title": timings["title"],
        "variant": timings["variant"],
        "preview": timings["preview"],
        "format": timings["format"],
        "per_beat": frames,
        "vidgen": __version__,
        "scenes": scenes,
    }
    target = root / "index.json"
    write_json(target, combined)
    return target


def _warn_room(project: Project, preview: bool, to_render: list[str], jobs: int) -> None:
    """Warn when the disk has less room than the frames clips of ``to_render`` are expected to
    take (all of them kept, or with ``render.keep_intermediates: false`` the ``jobs`` largest at
    a time)."""
    settings = project.config.render
    keep = settings.keep_intermediates
    needed = expected_bytes(project, preview, to_render, None if keep else jobs)
    message = room_warning(needed, free_bytes(project.render_dir(preview)), settings.intermediate == "compact", not keep)
    if message is not None:
        log.warning("%s", message)


def scenes_to_render(
    project: Project, preview: bool, selected: list[str], no_audio: bool = False, frames: int = 0, force: bool = False,
    guide_passes: tuple[str, ...] = (),
) -> list[str]:
    """The scenes :func:`render_project` renders, in config order (before the ``pre_render``
    hooks, continuity and ``max_scenes``). With ``selected`` (``--scene``): those, and every
    other scene without a usable render (:func:`_usable_render`), because the video is joined
    from every scene; ``force`` then adds none. Else every scene with ``force``, or the scenes
    whose render is not current (:func:`current_render`; a storyboard's or lint's renders are reused)."""
    known = [s.id for s in project.config.scenes]
    if selected:
        return [sid for sid in known if sid in selected or not _usable_render(project, preview, sid, no_audio, frames, guide_passes)]
    if force:
        return known
    return stale_scenes(project, preview, known, no_audio, frames, guide_passes)


def _checked_selection(project: Project, preview: bool, scenes: list[str] | None) -> list[str]:
    """The ``--scene`` ids, after the checks before a render (inside the project's session)."""
    refuse_overwriting_sources(project, video_outputs(project, preview))
    _check_scenes(project)
    known = [s.id for s in project.config.scenes]
    selected = list(dict.fromkeys(scenes or []))
    unknown = [sid for sid in selected if sid not in known]
    if unknown:
        raise VidgenError(f"unknown scene(s): {', '.join(unknown)}; scenes: {', '.join(known)}")
    return selected


def _drawn_scenes(project: Project, preview: bool, planned: list[str], max_scenes: int | None) -> list[str]:
    """Of the ``planned`` scenes, those one run draws: ``max_scenes`` at most, and what they need for continuity."""
    return with_carried(project, preview, planned[:max_scenes])


def render_reasons(
    project: Project, preview: bool, drawn: list[str], selected: list[str], no_audio: bool = False, frames: int = 0, force: bool = False,
    guide_passes: tuple[str, ...] = (),
) -> dict[str, list[str]]:
    """Why each scene of ``drawn`` is rendered, in plain words. Ask before the workers start: they
    delete the records this reads. Empty for a scene only a ``pre_render`` hook added."""
    from vidgen.render.fingerprint import _overlay_inputs, fingerprint_digest, fingerprint_inputs, input_digests

    overlays = _overlay_inputs(project)
    deps = carry.carried_from(project.config)

    def why(scene_id: str) -> list[str]:
        if force and (not selected or scene_id in selected):
            return ["--force"]
        if scene_id in selected:
            return ["asked for with --scene"]
        unusable = _unusable_reason(project, preview, scene_id, no_audio, frames, guide_passes)
        if unusable is not None:
            return [unusable]
        recorded = _recorded_render(project, preview, scene_id)
        inputs = fingerprint_inputs(project, scene_id, overlays)
        if recorded.get("fingerprint") != fingerprint_digest(inputs):
            return input_changes(recorded.get("inputs"), input_digests(inputs))
        before = deps.get(scene_id)
        if before in drawn and not _carry_from_current(project, preview, scene_id, before):
            return [f"it carries objects from '{before}', which is rendered"]
        return [f"'{after}' carries objects from it" for after, source in deps.items() if source == scene_id and after in drawn]

    return {scene_id: why(scene_id) for scene_id in drawn}


@dataclass
class ScenePlan:
    """What ``vidgen render`` would do with a scene: ``render`` it, leave it for a ``later`` run
    (``max_scenes``), or reuse its render, which is ``current`` or ``stale`` (out of date, with
    ``--scene``); why (``reasons``; none when current) and roughly how many ``seconds`` rendering it
    takes (``None``: unknown, or reused)."""

    id: str
    type: str
    status: Literal["render", "later", "current", "stale"]
    reasons: list[str] = field(default_factory=list)
    seconds: float | None = None


def plan_render(
    project: Project, preview: bool = False, scenes: list[str] | None = None, no_audio: bool = False, frames: int = 0, force: bool = False,
    max_scenes: int | None = None, guide_passes: tuple[str, ...] = (),
) -> list[ScenePlan]:
    """What :func:`render_project` with the same options would do with each scene, in config order;
    writes nothing. ``pre_render`` hooks do not run: a warning names them, as they may change it, and
    problems of the scenes to render, which they may fix, are then a warning too."""
    from vidgen import extensions
    from vidgen.videoplan import VideoPlan

    _refuse_render(project, preview, frames, max_scenes)
    with extensions.project_session(project) as theme:
        selected = _checked_selection(project, preview, scenes)
        refuse_impossible_limit(project, preview, no_audio)
        warn_audio(project)
        warn_takes(project)
        warn_images(project)
        warn_fonts(project)
        planned = scenes_to_render(project, preview, selected, no_audio, frames, force, guide_passes)
        drawn = _drawn_scenes(project, preview, planned, max_scenes)
        names = [entry.name for entry in hooks.registered("pre_render")]
        try:
            check_drawn_scenes(project, {*planned, *drawn}, theme)
        except VidgenError as exc:
            if not names:
                raise
            log.warning("%s\nthe render stops there unless a pre_render hook changes that", exc)
        later = [sid for sid in planned if sid not in drawn]
        types = {spec.id: spec.type for spec in project.config.scenes}
        rest = [sid for sid in types if sid not in drawn and sid not in later]
        stale = stale_scenes(project, preview, rest, no_audio, frames, guide_passes) if selected else []
        options = (no_audio, frames, force, guide_passes)
        reasons = render_reasons(project, preview, [*drawn, *later], selected, *options) | render_reasons(project, preview, stale, [], no_audio, frames)
        timeline = VideoPlan(project, project.render_format(preview).fps)
        last_runs = {}
        for sid in types:
            timings, meta = _recorded_timings(project, preview, sid), _recorded_render(project, preview, sid)
            if _is_this_size(project, preview, meta):
                last_runs[sid] = (meta.get("seconds"), timings.get("duration"))
        seconds = estimated_seconds(types, last_runs, {sid: timeline.scene_duration(timeline.index(sid)) for sid in [*drawn, *later]})
        if names:
            log.warning("the project's pre_render hook(s) %s did not run and may change which scenes are rendered", ", ".join(names))
    status = {**dict.fromkeys(drawn, "render"), **dict.fromkeys(later, "later"), **dict.fromkeys(stale, "stale")}
    return [ScenePlan(sid, kind, status.get(sid, "current"), reasons.get(sid, []), seconds.get(sid)) for sid, kind in types.items()]


def also_rendered_note(project: Project, preview: bool, selected: list[str], to_render: list[str]) -> str | None:
    """The line ``vidgen render --scene`` prints when it renders scenes that were not asked
    for (``to_render`` beyond ``selected``), saying which and why; ``None`` when there are none."""
    extra = [sid for sid in to_render if sid not in selected]
    if not selected or not extra:
        return None
    fmt = project.render_format(preview)
    return (
        f"--scene {', '.join(selected)}: also rendering {len(extra)} other scene(s) ({', '.join(extra)}): the video is joined from "
        f"every scene, and {project.render_dir(preview)} has no render of them to reuse (none yet, or one made at "
        f"another size or frame rate than {fmt.width}x{fmt.height} at {fmt.fps} fps, without sound, without the stills "
        "or guide passes asked for now, or from another config in this folder)"
    )


def stale_scenes(
    project: Project, preview: bool, scene_ids: list[str], no_audio: bool = False, frames: int = 0, guide_passes: tuple[str, ...] = ()
) -> list[str]:
    """The scenes of ``scene_ids`` whose render is not current (:func:`current_render`), in config order."""
    from vidgen.render.fingerprint import _overlay_inputs

    overlays = _overlay_inputs(project)
    return [
        s.id for s in project.config.scenes
        if s.id in scene_ids and not current_render(project, preview, s.id, no_audio, frames, guide_passes, overlays)
    ]


def stale_join_note(stale: list[str], selected: list[str], force: bool = False) -> str | None:
    """The warning for a video joined from out-of-date renders of ``stale``; ``None`` when there are
    none. ``selected``: the ``--scene`` ids (none: a hook left the scenes out, or wrote a file they use)."""
    if not stale:
        return None
    reused = f"reused out-of-date renders of scene(s) {', '.join(stale)}"
    if selected:
        options = "--scene and --force" if force else "--scene"
        return f"{reused} (their inputs changed since); run the same command without {options} to render them again"
    return f"{reused}: a pre_render hook left them out or changed a file they use"


def _loaded_as_drawn(project: Project) -> tuple[Project, RenderConfig]:
    """``project`` loaded again from disk the way the scene workers load it (what a hook changed in
    ``project`` itself never reaches them), and the ``render:`` settings written in its config."""
    loaded = Project.load(project.config_file, variant=project.variant, output_dir=project.output_dir_override, draft=project.draft)
    written = loaded.config.render.model_copy()
    loaded.config.render.intermediate = project.config.render.intermediate
    if project.bare:
        loaded = loaded.without_overlays()
    return loaded if project.takes_shown else loaded.without_takes(), written


def _scene_differences(before: list[str], now: list[str], changed: list[str]) -> list[str]:
    """What differs between two versions of a film, for a warning: scenes added, removed or
    moved (its scene ids ``before`` and ``now``) and those ``changed``."""
    added, removed = [sid for sid in now if sid not in before], [sid for sid in before if sid not in now]
    differences = [f"scene(s) {_few(sids)} {what}" for sids, what in ((added, "added"), (removed, "removed")) if sids]
    if [sid for sid in now if sid in before] != [sid for sid in before if sid in now]:
        differences.append("the scenes' order changed")
    if changed:
        differences.append(f"scene(s) {_few(changed)} changed")
    return differences


def _config_inputs(project: Project) -> tuple[Any, ...]:
    """What scene fingerprints take from the loaded project itself rather than from its files."""
    return project.config, project.source_data, project.pronunciation_entries


def _changed_since(project: Project, recorded: Mapping[str, str]) -> set[str]:
    """The scenes of ``project`` whose fingerprint is not the ``recorded`` one."""
    from vidgen.render.fingerprint import _overlay_inputs, scene_fingerprint

    overlays = _overlay_inputs(project)
    return {s.id for s in project.config.scenes if s.id in recorded and scene_fingerprint(project, s.id, overlays) != recorded[s.id]}


def changes_during_render(at_start: Project, preview: bool, scene_ids: list[str], extensions_at_start: str) -> tuple[list[str], str | None]:
    """The scenes edited, added or removed since ``at_start`` was loaded, just before the workers
    started, and the warning that says so (``None``: nothing changed). Of ``scene_ids``, a scene
    changed when its recorded fingerprint is not the one it had at the start (it was drawn from a
    newer version) or not the one it has now (it was edited after it was drawn).
    ``extensions_at_start``: the source of the extensions then."""
    from vidgen import extensions
    from vidgen.render.fingerprint import _extension_source

    drawn = {sid: _recorded_render(at_start, preview, sid).get("fingerprint") for sid in scene_ids}
    drawn = {sid: fingerprint for sid, fingerprint in drawn.items() if fingerprint is not None}
    before = [spec.id for spec in at_start.config.scenes]
    now, unreadable = before, []
    changed: set[str] = set()
    is_same_config = False
    try:
        project, _ = _loaded_as_drawn(at_start)
        ids = [spec.id for spec in project.config.scenes]
        is_same_code = _extension_source(project) == extensions_at_start   # then not imported again: that repeats its messages
        with nullcontext() if is_same_code else extensions.project_session(project):
            changed |= _changed_since(project, drawn)
        now = ids
        is_same_config = _config_inputs(project) == _config_inputs(at_start)
    except Exception as exc:  # noqa: BLE001 - it runs the project's extensions, and only warns: never lose a finished render
        unreadable = [f"it no longer loads ({(str(exc) or type(exc).__name__).splitlines()[0]})"]
    if not is_same_config:   # else both versions have the same fingerprints
        with suppress(OSError, VidgenError):
            changed |= _changed_since(at_start, drawn)
    edited = [sid for sid in before if sid in changed and sid in now]
    differences = _scene_differences(before, now, edited) + unreadable
    affected = [sid for sid in before if sid in edited or sid not in now] + [sid for sid in now if sid not in before]
    return affected, f"the project changed during this render: {', '.join(differences)}" if differences else None


def _render_command(project: Project, preview: bool, **options: Any) -> str:
    """The ``vidgen render`` command that writes :meth:`~vidgen.project.Project.output_path`, with
    more ``options`` of :func:`~vidgen.next_command.render_command`."""
    return render_command(
        project.config_file, variant=project.variant, preview=preview, draft=project.draft, output_dir=project.output_dir_override, **options
    )


def _recorded_path(project: Project, video: Path) -> str:
    """``video`` as records in ``build/`` name it: relative to the project folder when inside it, else absolute."""
    path, root = video.resolve(), project.root.resolve()
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def _video_record(project: Project, video: Path) -> dict[str, Any]:
    """The ``video`` entry of the combined timings: the joined file's ``path``
    (:func:`_recorded_path`) and size in ``bytes``."""
    return {"path": _recorded_path(project, video), "bytes": video.stat().st_size}


def _recorded_configs(project: Project) -> dict[str, str]:
    """``build/outputs.json``: the config file each joined video was made from, by
    :func:`_recorded_path`; empty when missing or damaged."""
    try:
        recorded = json.loads((project.build_dir / OUTPUTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {path: name for path, name in recorded.items() if isinstance(name, str)} if isinstance(recorded, dict) else {}


def _is_same_file(project: Project, recorded: str, video: Path) -> bool:
    """Whether ``recorded`` (:func:`_recorded_path`) is the existing file ``video``, also in another letter case on Windows and macOS."""
    path = project.root / recorded
    return path.is_file() and path.samefile(video)


def _record_config(project: Project, video: Path) -> None:
    """Record in ``build/outputs.json`` that ``video`` was made from this config."""
    others = {path: name for path, name in _recorded_configs(project).items() if not _is_same_file(project, path, video)}
    write_json(project.build_dir / OUTPUTS_FILE, {**others, _recorded_path(project, video): project.config_file.name})


def _set_aside_path(project: Project, preview: bool, config_name: str) -> Path:
    """Where the combined timings of ``config_name``'s last join are kept once another config joined its own."""
    return project.render_dir(preview) / JOINED_DIR / f"{config_name}.json"


def _read_join(project: Project, preview: bool, timings_file: Path) -> dict[str, Any] | None:
    """The combined timings in ``timings_file``; ``None`` when it is missing, :class:`VidgenError` when it is damaged."""
    if not timings_file.is_file():
        return None
    try:
        timings = json.loads(timings_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        timings = None
    if not isinstance(timings, dict):
        raise VidgenError(f"{timings_file}, the record of the joined video, is damaged; run {_render_command(project, preview)}")
    return timings


def _joined_path(timings: dict[str, Any] | None) -> str | None:
    """The :func:`_recorded_path` of the video ``timings`` describe; ``None`` when they do not tell."""
    match timings:
        case {"video": {"path": str(path)}}:
            return path
    return None


def _video_maker(project: Project, timings: dict[str, Any]) -> str | None:
    """The config whose video is now at the path ``timings`` record, by ``build/outputs.json``."""
    path = _joined_path(timings)
    return None if path is None else _recorded_configs(project).get(path)


def _timings_maker(project: Project, timings: dict[str, Any]) -> str | None:
    """The config whose join wrote ``timings``; ``None`` when nothing tells."""
    recorded = timings.get("config")
    return recorded if isinstance(recorded, str) else _video_maker(project, timings)


def _record_join(project: Project, preview: bool, video: Path, timings: dict[str, Any]) -> Path:
    """Record that ``video`` was joined from this config with the combined ``timings``, which gain
    ``config`` and ``video``; returns their file. Another config's timings there are set aside for :func:`last_join`."""
    _record_config(project, video)
    timings.update(config=project.config_file.name, video=_video_record(project, video))
    timings_file = project.render_dir(preview) / "timings.json"
    try:
        before = _read_join(project, preview, timings_file)
    except VidgenError:   # damaged: replaced
        before = None
    maker = _timings_maker(project, before) if before is not None else None
    if maker is not None and _is_other_config(project, maker):
        kept = _set_aside_path(project, preview, maker)
        kept.parent.mkdir(parents=True, exist_ok=True)
        replace_file(timings_file, kept)
    write_json(timings_file, timings)
    remove_file(_set_aside_path(project, preview, project.config_file.name))
    return timings_file


def last_join(project: Project, preview: bool) -> tuple[Path, dict[str, Any]] | None:
    """The file and content of the combined timings of this config's last join: ``timings.json``, or
    the ones :func:`_record_join` set aside when another config of the folder joined its video since;
    ``None`` when nothing was joined. :class:`VidgenError` when only another config's join is on
    record, or a record is damaged. A config that is gone counts as this one, renamed, unless this one has a join of its own."""
    own_name = project.config_file.name
    latest_file, own_file = project.render_dir(preview) / "timings.json", _set_aside_path(project, preview, own_name)
    latest, own = _read_join(project, preview, latest_file), _read_join(project, preview, own_file)
    has_joined = own is not None or any(
        name == own_name and Path(path).name == project.output_path(preview).name for path, name in _recorded_configs(project).items())
    if own is not None:
        is_replaced = latest is not None and _joined_path(latest) == _joined_path(own)
        if is_replaced or _is_other_config(project, _video_maker(project, own)):
            own = None
    maker = _timings_maker(project, latest) if latest is not None else None
    if latest is not None and (maker in (None, own_name) or not has_joined and not _is_other_config(project, maker)):
        return latest_file, latest
    if own is not None:
        return own_file, own
    if latest is None:
        return None
    raise VidgenError(f"the video that was joined last in {latest_file.parent} was made from {maker}, and build/ has no "
                      f"up-to-date record of one made from {own_name}; run {_render_command(project, preview)}")


def _refuse_other_video(project: Project, preview: bool) -> None:
    """Raise :class:`VidgenError` when the video this render would write is there and was made from
    another config of the folder that still has the same output path. ``--output-dir`` is never refused."""
    video = project.output_path(preview)
    if project.output_dir_override is not None or not video.is_file():
        return
    makers = [name for path, name in _recorded_configs(project).items() if _is_other_config(project, name) and _is_same_file(project, path, video)]
    for maker in makers:
        if maker in project.configs_sharing_output():
            raise VidgenError(
                f"{project_relative(video, project.root)} was made from {maker}, which writes the same file; "
                f"{project.own_name_advice(maker)}, or delete that video to replace it"
            )


def _update_video_record(project: Project, video: Path, timings_file: Path, timings: dict[str, Any]) -> None:
    """Record the size of ``video`` again, in ``timings`` and its file: a ``post_render`` hook may have rewritten it."""
    if not video.is_file() or not timings_file.is_file():
        return
    record = _video_record(project, video)
    if record == timings.get("video"):
        return
    changed: dict[str, Any] = {"video": record}
    if "encode" in timings:
        film_changed(timings["encode"], video)
        changed["encode"] = timings["encode"]
    timings.update(changed)
    write_json(timings_file, {**json.loads(timings_file.read_text(encoding="utf-8")), **changed})


def joined_video(project: Project, preview: bool, timings: dict[str, Any]) -> tuple[Path, str | None]:
    """The video the combined ``timings`` (:func:`last_join`) describe, and a note when it is not simply the file at
    :meth:`~vidgen.project.Project.output_path`: the last join may have written elsewhere
    (``--output-dir``, another ``output:``). :class:`VidgenError` when the file asked for is another
    film or missing. Without a readable ``video`` entry, or when the recorded file is the one asked for: that path,
    which may not exist."""
    wanted = project.output_path(preview)
    match timings.get("video"):
        case {"path": str(recorded_path), "bytes": int(recorded_bytes)}:
            recorded = (project.root / recorded_path).resolve()
        case _:   # an older vidgen's timings, or a damaged entry
            return wanted, None

    def is_recorded_size(path: Path) -> bool:
        return path.is_file() and path.stat().st_size == recorded_bytes

    if recorded == wanted.resolve():
        changed = wanted.is_file() and not is_recorded_size(wanted)
        return wanted, f"{wanted} changed since vidgen joined it: the scene times may not fit it" if changed else None
    if project.output_dir_override is None and is_recorded_size(recorded):
        require_confined(recorded)
        return recorded, f"using {recorded}, the video that was joined last, not {wanted}"
    if is_recorded_size(wanted):   # the film was moved or copied there
        return wanted, None
    state = "" if is_recorded_size(recorded) else " (changed since)" if recorded.is_file() else " (no longer there)"
    problem = "is not the video that was joined last," if wanted.is_file() else "does not exist; the video that was joined last is"
    raise VidgenError(f"{wanted} {problem} {recorded}{state}; run {_render_command(project, preview)}")


def outdated_video_note(project: Project, timings: dict[str, Any], video: Path | None = None) -> str | None:
    """The warning for a joined video (its combined ``timings``) whose scenes, or what the join added to
    them (:mod:`vidgen.render.join_inputs`), are not the ones ``project`` has now; ``None`` when they
    are, or when that is unknown (an old ``timings.json``).
    ``video``: the file, when it is not at the project's output path (:func:`joined_video`)."""
    from vidgen import extensions

    joined = {scene["id"]: scene.get("fingerprint") for scene in timings.get("scenes", [])}
    if not joined or None in joined.values():
        return None
    # `render --intermediate` is in the fingerprints but not in the config
    as_joined = copy.copy(project)
    render = project.config.render.model_copy(update={"intermediate": timings.get("intermediate", project.config.render.intermediate)})
    as_joined.config = project.config.model_copy(update={"render": render})
    ids = [spec.id for spec in project.config.scenes]
    changed: list[str] = []
    differences: list[str] = []
    try:
        with extensions.project_session(as_joined):  # its scene types: one built on Web has more inputs
            differing = _changed_since(as_joined, joined)
        changed = [sid for sid in ids if sid in differing]
        differences = _scene_differences(list(joined), ids, changed)
    except Exception:  # noqa: BLE001 - it runs the project's extensions, and only warns: never fail the command for it
        log.debug("the scenes cannot be compared with the joined ones", exc_info=True)
    parts = changed_join_inputs(project, timings)
    if parts:
        differences.append(f"{', '.join(parts)} changed")
    if not differences:
        return None
    preview = bool(timings.get("preview"))
    reason = " (their inputs or vidgen itself)" if changed else ""
    return (f"{(video or project.output_path(preview)).name} is out of date: {', '.join(differences)} since it was joined{reason}; "
            f"run {_render_command(project, preview)}")


def planned_join_changes(project: Project, preview: bool) -> list[str] | None:
    """What the next join adds to the scenes other than the last one did
    (:func:`~vidgen.render.join_inputs.changed_join_inputs`); ``None`` when no join of this config is on record."""
    try:
        join = last_join(project, preview)
    except VidgenError:
        return None
    return changed_join_inputs(project, join[1]) if join is not None and has_join_record(join[1]) else None


def _refuse_render(project: Project, preview: bool, frames: int, max_scenes: int | None) -> None:
    """Raise :class:`VidgenError` for options no render takes, or another config's video in the way."""
    if frames < 0:
        raise VidgenError("frames per beat must not be negative")
    if max_scenes is not None and max_scenes < 1:
        raise VidgenError("--max-scenes must be at least 1")
    _refuse_other_video(project, preview)


def render_project(
    project: Project,
    preview: bool = False,
    scenes: list[str] | None = None,
    no_audio: bool = False,
    keep_going: bool = False,
    jobs: int = 1,
    frames: int = 0,
    force: bool = False,
    max_scenes: int | None = None,
    guide_passes: tuple[str, ...] = (),
) -> RenderResult:
    """Render ``project`` (already loaded with its variant) and write the final MP4 + SRT.

    Scenes whose render is current (:func:`current_render`: same format and audio mode, nothing
    it depends on changed — the render fingerprint) are reused; ``force`` renders
    every scene (and draws a ``web`` scene's frames again). ``scenes``: render these ids and reuse existing renders of the others, current
    or not (scenes without a usable render, e.g. never rendered or rendered at another format,
    are rendered too); a warning names the reused renders that are not current.
    ``keep_going``: render the remaining scenes after a failure; the video is then not joined and
    a :class:`VidgenError` listing the failed scenes is raised at the end.
    ``frames``: also save that many PNG stills per beat of every scene (1: the end of each beat)
    under ``build/.../frames/``; reused scenes without such stills are rendered again. 0: none.
    ``guide_passes``: also draw these guide passes (``depth``, ``outline``, ``mask``) of every
    ``3d`` scene, beside its 3D clip; reused ``3d`` scenes without them are
    rendered again (their 3D clip is reused).
    ``max_scenes``: render at most that many of the scenes to render (config order); when more
    are left, the video is not joined and a :class:`VidgenError` names them (details
    ``rendered`` / ``remaining`` / ``commands``): running again goes on with them, as every finished
    scene's render is kept (also after an interrupted run); with ``force`` or ``scenes``, pass the
    remaining ids as ``scenes``. A long project renders in steps that way.
    A project edited while its scenes were drawn is still joined, with a warning
    (:func:`changes_during_render`).
    A video made from another config of the folder that has the same output path is not replaced
    (:class:`VidgenError`, also with ``force``); neither is a file the config names, wherever the
    render writes (:func:`vidgen.output_guard.refuse_overwriting_sources`). A render of the same
    folder in another process is refused too.
    With a ``thumbnail:`` config (and ``auto``), the thumbnail is written after the join
    (:func:`vidgen.thumbnail.make_thumbnail`; its warnings are logged). ``post_render`` hooks run
    last, with every output (``thumbnail``: its path, else ``None``).
    """
    _refuse_render(project, preview, frames, max_scenes)
    with _render_lock(project, preview):
        return _render_and_join(project, preview, scenes, no_audio, keep_going, jobs, frames, force, max_scenes, guide_passes)


def _start_render(project: Project, preview: bool, scenes: list[str] | None) -> tuple[list[str], str]:
    """The checks and warnings at the start of a render that is joined (inside the project's session): the
    ``scenes`` asked for (:func:`_checked_selection`) and the ffmpeg found."""
    selected = _checked_selection(project, preview, scenes)
    ffmpeg = ff.find_ffmpeg()
    warn_audio(project)
    warn_takes(project)
    mark_new_recordings(project)
    narration_dir(project)   # trimmed lines are made once, not by each worker
    warn_images(project)
    warn_fonts(project)
    return selected, ffmpeg


def _planned_by_hooks(project: Project, preview: bool, scene_ids: list[str], no_audio: bool) -> list[str]:
    """The scenes to render, in config order, once the ``pre_render`` hooks have changed ``scene_ids``."""
    ctx = hooks.dispatch(
        "pre_render",
        project,
        scenes=list(scene_ids),   # the hooks' own: they remove ids from it
        preview=preview,
        variant=project.variant,
        no_audio=no_audio,
        render_dir=project.render_dir(preview),
    )
    return [spec.id for spec in project.config.scenes if spec.id in ctx.data["scenes"]]


def _forget_web_frames(project: Project, preview: bool, scene_ids: list[str]) -> None:
    """Make the web scenes among ``scene_ids`` draw their frames again (``--force``): their clip is otherwise reused."""
    from vidgen.web.clip import forget_web_clips
    from vidgen.web.entry import is_web_type

    forget_web_clips(project.render_dir(preview) / "web", [sid for sid in scene_ids if is_web_type(project.scene(sid).type)])


def _render_and_join(
    project: Project, preview: bool, scenes: list[str] | None, no_audio: bool, keep_going: bool, jobs: int, frames: int, force: bool,
    max_scenes: int | None, guide_passes: tuple[str, ...],
) -> RenderResult:
    """:func:`render_project` with the options checked and the render folder locked."""
    from vidgen import extensions
    from vidgen.render.fingerprint import _extension_source

    with extensions.project_session(project):
        selected, ffmpeg = _start_render(project, preview, scenes)
        to_render = scenes_to_render(project, preview, selected, no_audio, frames, force, guide_passes)
        known = [s.id for s in project.config.scenes]
        note = also_rendered_note(project, preview, selected, to_render)
        if note is not None:
            print(note, flush=True)
        extensions_before_hooks = _extension_source(project)
        config_before_hooks = project.config.model_copy(deep=True) if hooks.registered("pre_render") else None
        planned = _planned_by_hooks(project, preview, to_render, no_audio)
        refuse_impossible_limit(project, preview, no_audio)   # after the hooks: they may set the limit or write narration
        to_render = _drawn_scenes(project, preview, planned, max_scenes)
        reasons = render_reasons(project, preview, to_render, selected, no_audio, frames, force, guide_passes)
        # what the workers draw from, loaded after the hooks: they may write project files
        at_start, written = _loaded_as_drawn(project) if to_render else (project, project.config.render)
        extensions_at_start = _extension_source(at_start)
        _check_as_drawn(at_start, {*planned, *to_render}, extensions_at_start == extensions_before_hooks)
        not_planned = [sid for sid in known if sid not in planned]
        stale_at_start = stale_scenes(at_start, preview, not_planned, no_audio, frames, guide_passes)
        settings = project.config.render
        next_command = partial(
            _render_command, project, preview, no_audio=no_audio, keep_going=keep_going, jobs=jobs, frames=frames, max_scenes=max_scenes,
            guide_passes=guide_passes, intermediate=settings.intermediate if settings.intermediate != written.intermediate else None,
            clean_intermediates=written.keep_intermediates and not settings.keep_intermediates,
        )
        starts_over = force or bool(selected)   # the same command would render its finished scenes again

        def with_scenes_left(error: VidgenError, rendered: list[str]) -> VidgenError:
            """``error`` of failed scenes; when the same command would start over, with the command for the scenes left."""
            left = [sid for sid in planned if sid not in rendered]
            if not starts_over or not rendered or not left:
                return error
            command = next_command(force=force, scene_ids=left)
            text = f"{error}\nnot rendered in this run: {', '.join(left)}; once the failure is fixed, {go_on_text([command])}"
            return VidgenError(text, details=error.details | {"remaining": left, "commands": [command]})

        frames_index = project.render_dir(preview) / "frames" / "index.json"
        remove_file(frames_index)  # rewritten below when stills are requested; never stale
        if force:
            _forget_web_frames(project, preview, planned[:max_scenes])
        from vidgen.web.music import prepare_music_data

        prepare_music_data(project, preview, to_render)   # once, before the workers
        _warn_room(project, preview, to_render, jobs)
        try:
            runs = _render_scenes(project, preview, to_render, no_audio, keep_going, jobs, frames, guide_passes, reasons)
        except VidgenError as exc:   # the first failure ended the run
            raise with_scenes_left(exc, exc.details.get("rendered", [])) from None
        if runs.failed:
            raise with_scenes_left(VidgenError(
                f"{len(runs.failed)} scene(s) failed: {', '.join(f['scene'] for f in runs.failed)}; "
                f"the video was not joined ({len(runs.rendered)} scene(s) rendered)",
                details={"failed": runs.failed, "rendered": runs.rendered},
            ), runs.rendered)
        later = [sid for sid in planned if sid not in to_render]
        reused = [sid for sid in known if sid not in runs.rendered and sid not in later]
        stale = stale_scenes(at_start, preview, reused, no_audio, frames, guide_passes)
        noted = [sid for sid in stale if sid in stale_at_start]   # the others changed during this run
        judged = [spec.id for spec in at_start.config.scenes if spec.id in known and spec.id not in later and spec.id not in noted]
        changed, changes = changes_during_render(at_start, preview, judged, extensions_at_start) if to_render else ([], None)
        if later:
            if changes is not None:
                log.warning("%s", changes)
            command = next_command(force=force, scene_ids=later if starts_over else ())
            raise VidgenError(
                f"rendered {len(runs.rendered)} scene(s) ({', '.join(runs.rendered) or 'none'}); "
                f"{len(later)} still to render ({', '.join(later)}): the video was not joined - "
                + (go_on_text([command]) if starts_over else "run the same command again to go on"),
                details={"rendered": runs.rendered, "remaining": later, "render_seconds": runs.seconds, "commands": [command],
                         "changed_during_render": changed},
            )
        stale_note = stale_join_note(noted, selected, force)
        if stale_note is not None:
            log.warning("%s", stale_note)
        if changes is not None:
            log.warning("%s, so the video may mix two versions; run %s (it renders only what is out of date)", changes, next_command())
        add_reused_warnings(project, preview, runs, known)
        print("joining scenes", flush=True)
        sounds = played_sounds([_recorded_timings(project, preview, sid) for sid in known])
        join_inputs = join_record(project, sounds, not no_audio, config_before_hooks, preview)   # before the join: an edit during it is a later one
        output, timings = join_scenes(project, preview, no_audio, ffmpeg)
        timings["join_inputs"] = join_inputs
        timings_file = _record_join(project, preview, output, timings)
        if not project.config.render.keep_intermediates:   # every scene's render is current now
            runs.removed += remove_frames_clips(project, preview, known)
        srt = project.srt_path(preview)
        write_text_keeping_edits(project, preview, srt, format_srt(subtitle_cues(project, timings)))
        from vidgen.translated_files import follow_film   # it imports this module

        follow_film(project, preview, output, timings)
        chapters_file = write_chapter_list(project, preview, timings)
        index = write_frames_index(project, preview, timings, frames) if frames else None
        post: dict[str, Any] = {
            "output": output,
            "srt": srt,
            "timings": timings,
            "timings_file": timings_file,
            "frames_index": index,
            "chapters": chapters_file,
            "thumbnail": None,
            "preview": preview,
            "variant": project.variant,
        }
        hook_files = [srt, project.chapters_path(preview)]   # a hook may also make the chapter list itself
        thumb = project.config.thumbnail
        wants_thumbnail = thumb is not None and thumb.auto
        if not wants_thumbnail:
            with hook_changes_recorded(project, preview, hook_files):
                hooks.dispatch("post_render", project, **post)
            _update_video_record(project, output, timings_file, timings)
        result = RenderResult(
            output=output,
            srt=srt,
            timings_file=timings_file,
            duration=timings["duration"],
            rendered=runs.rendered,
            reused=reused,
            stale=stale,
            changed_during_render=changed,
            timings=timings,
            render_seconds=runs.seconds,
            warnings=runs.warnings,
            frames_index=index,
            chapters=chapters_file,
            guide_passes=guide_pass_outputs(project, preview),
            disk=build_usage(project, preview),
            removed=runs.removed,
        )
    if wants_thumbnail:  # after the session: a frame thumbnail may render a scene
        from vidgen.thumbnail import make_thumbnail

        result.thumbnail = make_thumbnail(project, preview, jobs=jobs)
        for check in result.thumbnail.checks:
            if check.severity == "warning":
                log.warning("thumbnail: %s", check.message)
        hook_files.append(result.thumbnail.path)
        jpeg = project.thumbnail_path(preview, ".jpg")
        if not jpeg.exists() or recorded_digest(project, preview, jpeg) is not None:   # another one may be a hook's: its changes stay
            hook_files.append(jpeg)
        with extensions.project_session(project), hook_changes_recorded(project, preview, hook_files):  # post_render sees the finished outputs
            hooks.dispatch("post_render", project, **{**post, "thumbnail": result.thumbnail.path})
        _update_video_record(project, output, timings_file, timings)
    return result
