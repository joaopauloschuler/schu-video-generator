"""Render one scene in its own process::

    python -m vidgen.render.worker <project_dir> <scene_id> --quality final|preview|draft
        [--variant NAME] [--no-audio] [--progress] [--frames N] [--bare] [--source] [--guide-passes LIST]
        [--intermediate lossless|compact] [--browsers N]

Writes ``<render_dir>/scenes/<scene_id>.mp4`` and ``<render_dir>/timings/<scene_id>.json``
(``render_dir`` = ``build/<final|preview|draft>[_<variant>]``); with ``--frames N``, also N PNG stills
per beat and an index in ``<render_dir>/frames/<scene_id>/`` (see :mod:`vidgen.capture`), the
layout of those frames in ``<render_dir>/layout/<scene_id>.json`` (:mod:`vidgen.introspect`) and
the scene's timing activity in ``<render_dir>/activity/<scene_id>.json`` (:mod:`vidgen.activity`).
The timings keep the warnings logged while the scene was drawn (``warnings``), for runs that reuse the render.
Exit code 0 on success, 1 for a
:class:`VidgenError` (message on stderr as ``error: ...``), 2 for any other exception (full
traceback on stderr, so extension authors see where their scene code failed).

Manim's global config is not re-entrant, which is why every scene gets a fresh process.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import signal
import sys
import tempfile
import threading
import traceback
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import TYPE_CHECKING, Any

from vidgen import __version__
from vidgen.errors import EmptyTextError, VidgenError
from vidgen.fileio import locked_message, remove_file, write_text_atomic
from vidgen.project import Project
from vidgen.validation import format_location

if TYPE_CHECKING:
    from vidgen.config import SceneConfig
    from vidgen.render.opened_files import OpenedFiles
    from vidgen.theme import Theme

#: Manim's units on the shorter side of the frame (Manim's default frame height).
FRAME_SHORT_SIDE = 8.0

#: How a worker's progress lines start (``vidgen render`` shows them under the scene's name).
PROGRESS_PREFIX = "progress: "

#: The exit code of a worker whose parent ended (:func:`watch_parent`).
PARENT_ENDED_EXIT_CODE = 3
#: How long a worker has to end after Ctrl+C or after its parent closes the pipe.
WORKER_END_SECONDS = 5.0

#: Characters that break Manim's own file handling (str.format templates, unescaped concat lists).
_UNSAFE_FOR_MANIM = ("'", "{", "}")


def scene_video_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/scenes/<scene_id>.mp4``: the rendered scene, before audio padding."""
    return project.render_dir(preview) / "scenes" / f"{scene_id}.mp4"


def scene_timings_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/timings/<scene_id>.json``: the scene's beat timings and render settings."""
    return project.render_dir(preview) / "timings" / f"{scene_id}.json"


def scene_audio_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/scenes/<scene_id>.wav``: Manim's uncompressed mix of the scene's sounds
    (only exists if the scene added any sound)."""
    return project.render_dir(preview) / "scenes" / f"{scene_id}.wav"


def scene_overlay_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/scenes/<scene_id>.overlay.mov``: the overlays of the scene's first frames
    as an RGBA clip, when a push or wipe moves those frames."""
    return project.render_dir(preview) / "scenes" / f"{scene_id}.overlay.mov"


def scene_carry_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/carry/<scene_id>.json``: the objects the next scene carries out of this
    one, as they ended."""
    from vidgen.carry import carry_path

    return carry_path(project.render_dir(preview), scene_id)


def scene_frames_dir(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/frames/<scene_id>/``: the scene's stills and their ``index.json``."""
    return project.render_dir(preview) / "frames" / scene_id


def scene_layout_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/layout/<scene_id>.json``: what is on screen at each still (see :mod:`vidgen.introspect`)."""
    return project.render_dir(preview) / "layout" / f"{scene_id}.json"


def scene_activity_path(project: Project, preview: bool, scene_id: str) -> Path:
    """``<render_dir>/activity/<scene_id>.json``: beats, plays and motion over time (see :mod:`vidgen.activity`)."""
    return project.render_dir(preview) / "activity" / f"{scene_id}.json"


def remove_tree(path: Path) -> None:
    """Delete the folder ``path`` if it exists; a locked file in it becomes a :class:`VidgenError`."""
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        return
    except PermissionError as exc:
        raise VidgenError(locked_message(Path(exc.filename or path), exc)) from None


def frame_size(width: int, height: int) -> tuple[float, float]:
    """Manim frame size (units) for a pixel size: the shorter side is 8 units, square pixels.

    Landscape 1920x1080 -> 14.22 x 8 (Manim's default); portrait 1080x1920 -> 8 x 14.22.
    """
    if width >= height:
        return FRAME_SHORT_SIDE * width / height, FRAME_SHORT_SIDE
    return FRAME_SHORT_SIDE, FRAME_SHORT_SIDE * height / width


#: Raise it when vidgen draws the same text differently: cached drawings are then not reused.
TEXT_DRAWING = 2


def _text_cache_dir(texts: Path, scene_id: str, root: Path, missing: list[str]) -> Path:
    """The folder of a scene's cached Text SVGs. Manim names a cached text by its family name, not
    by the font that drew it, so the folder's name carries a digest of the font files of the
    project at ``root``, of the ``missing`` theme families and of :data:`TEXT_DRAWING`: a changed
    file or a font installed since starts an empty cache. The scene's other folders are removed."""
    from vidgen.fonts import project_font_files

    stats = [(path.relative_to(root).as_posix(), path.stat().st_size, path.stat().st_mtime_ns) for path in project_font_files(root)]
    current = texts / f"{scene_id}.{hashlib.sha256(repr((TEXT_DRAWING, stats, missing)).encode('utf-8')).hexdigest()[:12]}"
    for other in (texts / scene_id, *texts.glob(f"{scene_id}.*")):
        if other != current:
            shutil.rmtree(other, ignore_errors=True)
    return current


def configure_manim(
    project: Project, preview: bool, background: str, media_dir: Path, scene_id: str, progress: bool
) -> None:
    """Set Manim's global config for rendering ``scene_id`` of ``project``."""
    from manim import config

    from vidgen.render.fingerprint import missing_theme_fonts

    fmt = project.render_format(preview)
    config.pixel_width = fmt.width
    config.pixel_height = fmt.height
    config.frame_rate = fmt.fps
    # Manim does not recompute the frame size when pixel sizes are set programmatically.
    config.frame_width, config.frame_height = frame_size(fmt.width, fmt.height)
    config.background_color = background
    config.disable_caching = True  # a cache hit would desynchronise beat timings from frames
    config.write_to_movie = True
    config.save_last_frame = False
    config.preview = False
    config.format = "mp4"
    config.media_dir = str(media_dir)
    config.video_dir = str(media_dir / "videos" / scene_id)
    config.partial_movie_dir = str(media_dir / "videos" / scene_id / "partial")
    # Manim caches Text/Tex SVGs by content hash; parallel workers writing the same file at once
    # can read each other's half-written SVG, so every scene gets its own cache folders.
    config.text_dir = str(_text_cache_dir(media_dir / "texts", scene_id, project.root, missing_theme_fonts(project)))
    config.tex_dir = str(media_dir / "Tex" / scene_id)
    config.output_file = scene_id
    config.progress_bar = "display" if progress else "none"
    config.verbosity = "WARNING"


def _manim_media_dir(render_dir: Path) -> tuple[Path, bool]:
    """Where Manim writes its intermediate files; ``(dir, is_temporary)``.

    Normally ``<render_dir>/media``. Manim cannot cope with ``'``, ``{`` or ``}`` in its paths,
    so for such project paths a temporary folder is used instead.
    """
    media = render_dir / "media"
    if not any(c in str(media.resolve()) for c in _UNSAFE_FOR_MANIM):
        return media, False
    tmp = Path(tempfile.mkdtemp(prefix="vidgen_"))
    if any(c in str(tmp) for c in _UNSAFE_FOR_MANIM):
        shutil.rmtree(tmp, ignore_errors=True)
        raise VidgenError(
            f"Manim cannot render in a folder whose path contains ' {{ or }}: {render_dir}; "
            "move the project or set TEMP/TMPDIR to a folder without these characters"
        )
    return tmp, True


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_round(v) for v in value]
    return value


def write_json(path: Path, data: Any) -> None:
    """Write ``data`` as UTF-8 JSON atomically (temp file + replace)."""
    write_text_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


class _WarningKeeper(logging.Handler):
    """Keeps in ``messages`` each warning once, its first line only (what the parent reads), without those
    about this computer (``extra={"machine": True}``), which say nothing about the scene."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno != logging.WARNING or getattr(record, "machine", False):
            return
        try:
            message = next(iter(record.getMessage().splitlines()), "")
        except Exception:  # noqa: BLE001 - a log call with wrong arguments: the stderr handler reports it, the render goes on
            return
        if message not in self.messages:
            self.messages.append(message)


@contextmanager
def keep_warnings() -> Iterator[list[str]]:
    """Inside the block, the list fills with the warnings vidgen's loggers get (:class:`_WarningKeeper`)."""
    keeper = _WarningKeeper()
    logger = logging.getLogger("vidgen")
    logger.addHandler(keeper)
    try:
        yield keeper.messages
    finally:
        logger.removeHandler(keeper)


def _carried_in(project: Project, preview: bool, scene_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """The objects ``scene_id`` carries from the scene before (its ``carry:``)
    as that scene's render recorded them, and the fingerprint of that render; ``(None, None)``
    when it carries nothing. A missing record is a :class:`VidgenError` (``vidgen render``
    renders the scene before first; a worker run alone cannot)."""
    from vidgen.carry import carried_from, read_record

    before = carried_from(project.config).get(scene_id)
    if before is None:
        return None, None
    path = scene_carry_path(project, preview, before)
    record = read_record(path)
    if record is None:
        raise VidgenError(
            f"scene '{scene_id}' carries objects from '{before}', which has no record of them ({path}); "
            f"render '{before}' first (vidgen render and storyboard do it when needed)"
        )
    return record.get("objects", {}), record.get("fingerprint")


def render_scene(
    project_path: str | Path,
    scene_id: str,
    preview: bool,
    variant: str | None = None,
    audio: bool = True,
    progress: bool = False,
    frames: int = 0,
    bare: bool = False,
    draft: bool = False,
    guide_passes: tuple[str, ...] = (),
    intermediate: str | None = None,
    source: bool = False,
    browsers: int = 1,
) -> Path:
    """Render one scene in this process (Manim's global config is modified); returns its video.

    ``frames``: also save that many stills per beat (0: none) in :func:`scene_frames_dir`,
    their layout in :func:`scene_layout_path` and the activity in :func:`scene_activity_path`.
    ``bare``: render the project :meth:`~vidgen.project.Project.without_overlays` (into its
    ``_bare`` folders; a frame thumbnail without overlays).
    ``source``: render the project :meth:`~vidgen.project.Project.without_takes` (into its
    ``_source`` folders; the finished render of a shot's ``guide: final``).
    ``draft``: render a draft: the project loaded as a draft (its folders and
    format), the scene with :attr:`~vidgen.scene.NarratedScene.is_draft` (and ``is_preview``).
    ``guide_passes``: the guide passes a ``3d`` scene draws besides its own.
    ``intermediate``: how a ``web`` or ``3d`` scene keeps its drawn frames, instead of the
    config's ``render.intermediate`` (``vidgen render --intermediate``).
    ``browsers``: how many browsers may draw a ``web`` scene with ``split: true``.
    Call it only in a fresh process: this is the body of the worker.
    """
    from vidgen import extensions
    from vidgen.fonts import register_bundled_fonts
    from vidgen.render.opened_files import OpenedFiles, recording

    if frames < 0:
        raise VidgenError("frames per beat must not be negative")
    register_bundled_fonts()  # before extensions or scenes lay out any text

    project = Project.load(project_path, variant=variant, draft=draft)
    if intermediate is not None:
        project.config.render.intermediate = intermediate  # type: ignore[assignment] - checked by the parser
    preview = preview or draft
    if bare:
        project = project.without_overlays()
    if source:
        project = project.without_takes()
    # not while the fingerprint is taken, which reads the files earlier renders opened
    opened_files = OpenedFiles(project) if extensions.has_extension_code(project) else None
    with recording(opened_files):
        theme = extensions.activate(project)
    # not before: the parent activates the project too and prints those warnings itself
    with keep_warnings() as warnings:
        return _draw_scene(project, scene_id, preview, theme, audio, progress, frames, guide_passes, opened_files, warnings, browsers)


def _blank_places(value: Any, location: tuple[str | int, ...]) -> list[str]:
    """The config paths of the texts without a visible character in the raw ``value`` at ``location``."""
    if isinstance(value, str):
        return [] if value.strip() else [format_location(location)]
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    return [place for key, item in items for place in _blank_places(item, (*location, key))]


def _empty_text_message(spec: SceneConfig) -> str:
    """What to tell the author when the scene ``spec`` stopped at an empty text."""
    places = _blank_places(spec.params, ("params",))
    found = f"these are empty or only spaces: {', '.join(places)}" if places else "none is empty in its params: look at its actions, overlays and code"
    return f"scene '{spec.id}' (type {spec.type}): a text to draw is empty; {found}"


def _draw_scene(
    project: Project, scene_id: str, preview: bool, theme: Theme, audio: bool, progress: bool, frames: int,
    guide_passes: tuple[str, ...], opened_files: OpenedFiles | None, warnings: list[str], browsers: int = 1,
) -> Path:
    """:func:`render_scene` once ``project`` is active, with its ``theme``: draw the scene and write its files.
    ``warnings``: those logged so far, read when the timings are written."""
    from vidgen import carry, registry
    from vidgen.activity import MotionTrack, activity_document
    from vidgen.capture import FrameCapture, StillWriter
    from vidgen.introspect import LayoutRecorder
    from vidgen.render.encode_colors import bt709_frames
    from vidgen.render.ffmpeg import tag_scene
    from vidgen.render.fingerprint import drawn_inputs, fingerprint_digest, fingerprint_inputs, input_digests, overlays_follow_video
    from vidgen.render.opened_files import recording

    spec = project.scene(scene_id)
    cls = registry.get(spec.type).cls
    inputs = fingerprint_inputs(project, scene_id)  # the inputs as they are when rendering starts
    render_dir = project.render_dir(preview)
    # A failed render must not leave the previous render behind to be reused by `--scene`.
    for stale in (scene_video_path, scene_audio_path, scene_timings_path, scene_overlay_path, scene_carry_path):
        remove_file(stale(project, preview, scene_id))
    carried_in, carried_from = _carried_in(project, preview, scene_id)
    frames_dir = scene_frames_dir(project, preview, scene_id)
    remove_tree(frames_dir)  # stills (and their layout) always belong to the scene's current render
    layout_path = scene_layout_path(project, preview, scene_id)
    remove_file(layout_path)
    activity_path = scene_activity_path(project, preview, scene_id)
    remove_file(activity_path)
    writer = StillWriter(frames_dir) if frames else None
    recorder = LayoutRecorder() if frames else None
    motion = MotionTrack()
    capture = FrameCapture(frames, [writer, recorder], motion) if writer is not None and recorder is not None else None
    media_dir, temporary = _manim_media_dir(render_dir)
    shutil.rmtree(media_dir / "videos" / scene_id, ignore_errors=True)  # no stale .wav from a previous run
    try:
        with recording(opened_files):
            configure_manim(project, preview, theme.background, media_dir, scene_id, progress)
            scene = cls(spec, project, theme, audio=audio, capture=capture)
            scene.carried_in = carried_in
            scene.is_preview = preview
            scene.guide_passes = tuple(guide_passes)
            scene.browsers = browsers
            layer = scene.overlay_layer
            if layer is not None and scene.overlay_head:  # a push / wipe moves the first frames
                layer.split_head(scene.overlay_head, scene_overlay_path(project, preview, scene_id))
            try:
                with bt709_frames(scene.renderer.file_writer) as matrix:
                    scene.render()
            except EmptyTextError as exc:
                raise VidgenError(_empty_text_message(spec)) from exc
            finally:
                if layer is not None:
                    layer.close_head()
        movie = Path(scene.renderer.file_writer.movie_file_path)
        if not movie.is_file():
            raise VidgenError(f"scene '{scene_id}' produced no video (does construct() animate or wait?)")
        target = scene_video_path(project, preview, scene_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:   # only the join needs it; an untagged file counts as BT.601
            shutil.move(str(movie), str(target))
        else:
            tag_scene(ffmpeg, movie, target, matrix())
        wav = movie.with_suffix(".wav")  # written by Manim when the scene has sound
        if wav.is_file():
            shutil.move(str(wav), str(scene_audio_path(project, preview, scene_id)))
    finally:
        if temporary:
            shutil.rmtree(media_dir, ignore_errors=True)
    opened = None if opened_files is None else opened_files.found()
    inputs = drawn_inputs(inputs, project, preview, scene_id, opened)  # the files a page or the code read, as they were then
    fingerprint = fingerprint_digest(inputs)
    fmt = project.render_format(preview)
    timings = _round(scene.timings())
    timings["render"] = {
        "width": fmt.width,
        "height": fmt.height,
        "fps": fmt.fps,
        "audio": audio,
        "frames": frames,
        "guide_passes": list(scene.guide_passes_made),
        "vidgen": __version__,
        "config": project.config_file.name,
        "fingerprint": fingerprint,
        "inputs": input_digests(inputs),
        **({"opened": opened} if opened else {}),
    }
    if project.draft:
        timings["render"]["draft"] = True
    if layer is not None:  # what the overlays were drawn for (the pipeline checks the plan held)
        timed = any(o.timed for o in layer.overlays) and overlays_follow_video(project, scene_id)
        slot = layer.overlays[0].context.scene if timed else None
        timings["render"]["overlays"] = {
            "ids": [o.id for o in layer.overlays],
            "timed": timed,
            "start": None if slot is None else round(slot.start, 6),
            "duration": None if slot is None else round(slot.duration, 6),
        }
        if scene_overlay_path(project, preview, scene_id).is_file():
            timings["render"]["overlays"]["head"] = layer.head
    if carried_from is not None:
        timings["render"]["carry_from"] = carried_from
    if scene.carry_state is not None:
        carry.write_record(scene_carry_path(project, preview, scene_id), scene_id, fingerprint, scene.carry_state,
                           size=[fmt.width, fmt.height, fmt.fps])
    if writer is not None and recorder is not None:
        write_json(frames_dir / "index.json", writer.index(scene_id, frames, fmt.width, fmt.height, fmt.fps))
        write_json(layout_path, recorder.document(scene, frames))
        write_json(activity_path, activity_document(scene, motion, fmt.fps))
    if warnings:
        timings["warnings"] = warnings
    write_json(scene_timings_path(project, preview, scene_id), timings)
    return target


class _LevelFormatter(logging.Formatter):
    """``warning: <message>``, like the CLI (the parent re-prints these lines)."""

    def format(self, record: logging.LogRecord) -> str:
        return f"{record.levelname.lower()}: {record.getMessage()}"


class _EachMessageOnce(logging.Filter):
    """Drops a message this process has shown: a page is opened again for its depth pass and its text."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: set[tuple[int, str]] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = (record.levelno, record.getMessage())
        except Exception:  # noqa: BLE001 - wrong arguments: the handler reports them, as without this filter
            return True
        is_new = message not in self.shown
        self.shown.add(message)
        return is_new


def build_parser() -> argparse.ArgumentParser:
    """Arguments of ``python -m vidgen.render.worker``."""
    parser = argparse.ArgumentParser(prog="python -m vidgen.render.worker", description="Render one schu-video-generator scene.")
    parser.add_argument("project", help="project directory or config file")
    parser.add_argument("scene_id")
    parser.add_argument("--quality", choices=("final", "preview", "draft"), default="final")
    parser.add_argument("--variant", metavar="NAME")
    parser.add_argument("--no-audio", action="store_true", help="do not add narration sounds")
    parser.add_argument("--progress", action="store_true", help="show Manim's progress bars")
    parser.add_argument("--frames", type=int, default=0, metavar="N", help="save N PNG stills per beat (default: 0)")
    parser.add_argument("--bare", action="store_true", help="render without overlays into build/..._bare")
    parser.add_argument("--source", action="store_true", help="render without overlays or generated takes into build/..._source")
    parser.add_argument("--guide-passes", default="", metavar="LIST", help="a 3d scene also draws these guide passes (depth,outline,mask)")
    parser.add_argument("--intermediate", choices=("lossless", "compact"), help="how a web or 3d scene keeps its drawn frames (default: the config's)")
    parser.add_argument("--browsers", type=int, default=1, metavar="N", help="browsers that may draw a web scene with split: true (default: 1)")
    parser.add_argument("--watch-parent", action="store_true", help=argparse.SUPPRESS)   # stdin: a pipe the parent holds open
    return parser


def watch_parent() -> None:
    """End this process as soon as the pipe on its standard input closes, which the operating
    system does when the parent ends. Standard input becomes empty, so that no program started
    from here inherits the pipe."""
    pipe = os.dup(0)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.close(empty)

    def wait_for_end() -> None:
        while os.read(pipe, 1024):
            pass
        os._exit(PARENT_ENDED_EXIT_CODE)

    threading.Thread(target=wait_for_end, name="watch-parent", daemon=True).start()


def limit_interrupt() -> None:
    """After Ctrl+C this process has :data:`WORKER_END_SECONDS` to remove its unfinished files, then
    it is ended: Playwright can wait forever for a browser whose event loop was interrupted. Where
    Ctrl+C is ignored (a background job), nothing changes."""
    if signal.getsignal(signal.SIGINT) is not signal.default_int_handler:
        return

    def interrupt(signum: int, frame: FrameType | None) -> None:
        timer = threading.Timer(WORKER_END_SECONDS, os._exit, [128 + signum])
        timer.daemon = True
        timer.start()
        signal.default_int_handler(signum, frame)

    signal.signal(signal.SIGINT, interrupt)


def main(argv: Sequence[str] | None = None) -> int:
    """Worker entry point; returns the exit code."""
    args = build_parser().parse_args(argv)
    if args.watch_parent:
        watch_parent()   # before the slow import
        limit_interrupt()
    # imported here: it loads Manim, and vidgen.lint imports this module for its path functions
    from vidgen.three_d.passes import parse_passes

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_LevelFormatter())
    handler.addFilter(_EachMessageOnce())
    logger = logging.getLogger("vidgen")
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    progress = logging.StreamHandler(sys.stderr)
    progress.setFormatter(logging.Formatter(f"{PROGRESS_PREFIX}%(message)s"))
    progress_logger = logging.getLogger("vidgen.progress")   # frames drawn
    progress_logger.addHandler(progress)
    progress_logger.setLevel(logging.INFO)
    progress_logger.propagate = False
    try:
        render_scene(
            args.project, args.scene_id, args.quality == "preview", args.variant, not args.no_audio, args.progress, args.frames,
            args.bare, args.quality == "draft", parse_passes(args.guide_passes), args.intermediate, args.source, args.browsers,
        )
    except VidgenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception:
        traceback.print_exc()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
