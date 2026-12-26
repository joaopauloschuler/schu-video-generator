"""The inputs vidgen cuts for generated shots, into ``build/videogen/<shot>/``:

- ``audio.mp3``: the beat's own voice (its narration MP3, no music or effects), from the part's
  start for exactly its length, padded with silence (the pad after the line is in the beat's
  window): what a talking model lip-syncs to, timed like the film;
- ``audio.mp3`` with ``audio: mix``: the film's own sound over the part instead (voice, music and
  effects), cut from the rendered film (``vidgen render`` first) at the beat's start in the film;
- ``guide.mp4``: the part of the beat from a draft render of its scene (the draft format: low
  resolution, the video's shape, few frames a second), without sound;
- ``guide.final.mp4`` (``guide: final``): the part of the beat from the
  scene's finished render, at the video's own size and frame rate, without overlays or placed
  takes (the film's own scene render when nothing is drawn over the scene, else
  :meth:`~vidgen.project.Project.without_takes` into ``build/final_source``; either is rendered
  when not current), without sound; its first frame is ``first_frame.png`` with ``first_frame: render``;
- ``guide.canny.mp4`` (``guide: canny``): white edges on black of the same
  part of the finished render (:mod:`vidgen.videogen.canny`, the shot's ``canny:`` settings),
  at :func:`guide_size` and the render's frame rate; its ``first_frame.png`` from the colour part;
- ``first_frame.restyled.png`` (``first_frame: restyled``): ``first_frame.png`` made photoreal
  by Qwen-Image-Edit-2511 on the ComfyUI server (:func:`~vidgen.videogen.comfyui.restyle_picture`;
  GPU time, kept in ``inputs.json``), made again only when its source changed;
- ``guide.<pass>.mp4`` (``guide: depth | outline | mask`` on a ``3d`` scene): the same part of
  that guide pass of the draft render (the lossless ``.mkv`` beside the 3D clip, drawn when
  missing), as H.264 / yuv420p at the draft's size and frame rate;
- ``guide.depth.mp4`` on a web scene (``space``, ``web``): the same part of the
  depth pass drawn with the finished render (``<render_dir>/web/<scene>.depth.mkv``, packed
  distances), grey with one range for the shot (:func:`vidgen.web.depth.cut_depth`), at the
  video's size and frame rate; its ``first_frame.png`` from the finished render;
- ``first_frame.png``: the first frame of the draft render of the part (the first one not dark,
  when the scene fades in from black); always the normal render, also with a guide pass;
- ``guide[.<pass>].opening.mp4`` (``first_frame_in: guide``): that guide with the shot's starting
  picture as its first frame, dissolving into it over ``videogen.first_frame_dissolve`` seconds,
  same length, size and frame rate. This one is sent, not the plain guide;
- ``last_of.<source>.<take>.png`` (``first_frame: last_of:``): the last decoded frame of the take
  the source shot shows; for a later part of a split beat, the previous part's frame the film shows
  last (its take is trimmed to the part) (no ``--guide`` needed); with ``continue_frames: N``,
  ``last_of.<source>.<take>.lastN.mp4`` instead: the take's last N frames, lossless H.264;
- ``overlay.png``: the shot's starting picture blended over the first frame of its plain guide,
  to check the fit of the 3D figures before paying. Never sent;
- ``overlay.last.png``: the same picture over the plain guide's last frame: an object that appears
  only later in the shot is where the guide puts it, and everything that moved or appeared between
  the guide's first and last frames is drawn at full strength with a magenta outline. Never sent;
- no render for a ComfyUI workflow shot with no guide (a first frame and a sheet): a picture file
  and a ``sheet:`` of yours are fitted to the clip's size when the job is sent; its ``last_of:``
  picture and ``subjects:`` sheet are made as for any shot;
- ``layout.png`` (``vidgen generate frames``, not this module's run): the first frame of the beat's
  draft render, the picture a painted starting picture keeps the composition of (:func:`layout_picture`).

Free and local (ffmpeg and vidgen's own renderer; the restyled frame alone uses the GPU); the cuts are made again on every run, the
draft render is reused while current. ``inputs.json`` beside them records what each file was cut
from (:mod:`vidgen.videogen.freshness`), so the plan can tell when it no longer matches.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.config import RESTYLED_FIRST_FRAME
from vidgen.videogen.shots import INPUTS_DIR, RESTYLED_NAME, Shot, guide_name

if TYPE_CHECKING:
    from vidgen.videogen.subjects import PanelSources

#: The cut voice: MP3 (small enough to send inline), mono, 44.1 kHz.
AUDIO_ARGS = ["-ac", "1", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "128k"]
#: H.264 quality of a converted guide pass (CRF; lower is closer to the lossless pass). Flat
#: greys, thin white lines and flat mask colours show compression more than a render does.
PASS_CRF = 12
#: RGB -> YUV as BT.709 limited range, tagged so players and models convert it back the same way.
PASS_COLOR_ARGS = [
    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
]


def cut_audio(ffmpeg: str, source: Path, dest: Path, offset: float, length: float) -> None:
    """``dest``: ``source`` from ``offset`` for exactly ``length`` seconds, padded with silence."""
    from vidgen.render.ffmpeg import run_ffmpeg

    end = offset + length
    graph = f"apad=whole_dur={end:.6f},atrim=start={offset:.6f}:end={end:.6f},asetpts=PTS-STARTPTS"
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(ffmpeg, ["-i", str(source), "-vn", "-af", graph, *AUDIO_ARGS, str(dest)], f"cutting the voice for {dest.parent.name}")


def cut_video(ffmpeg: str, source: Path, dest: Path, start: float, length: float) -> None:
    """``dest``: ``source`` from ``start`` for ``length`` seconds, silent (H.264)."""
    from vidgen.render.ffmpeg import copy_color_tags, run_ffmpeg

    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        ffmpeg, ["-ss", f"{start:.6f}", "-i", str(source), "-t", f"{length:.6f}", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", *copy_color_tags(source), str(dest)],
        f"cutting the guide render for {dest.parent.name}",
    )


def cut_pass(ffmpeg: str, source: Path, dest: Path, start: float, length: float) -> None:
    """``dest``: the lossless guide pass ``source`` from ``start`` for ``length`` seconds as the
    MP4 a provider takes (H.264, yuv420p, BT.709, :data:`PASS_CRF`), silent."""
    from vidgen.render.ffmpeg import run_ffmpeg

    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        ffmpeg,
        ["-ss", f"{start:.6f}", "-i", str(source), "-t", f"{length:.6f}", "-an", *PASS_COLOR_ARGS,
         "-c:v", "libx264", "-crf", str(PASS_CRF), "-pix_fmt", "yuv420p", str(dest)],
        f"converting the guide pass for {dest.parent.name}",
    )


#: H.264 quality of a guide with its starting picture (CRF; the picture must survive the cut).
OPENING_CRF = 16


def make_opening_guide(ffmpeg: str, picture: Path, guide: Path, dest: Path, dissolve_seconds: float) -> None:
    """``dest``: the guide video ``guide`` with ``picture`` (cropped to fill) as its first frame,
    dissolving into the guide over ``dissolve_seconds`` (at most the guide's length); same length,
    size, frame rate and colour matrix as ``guide``, never longer, silent."""
    from vidgen.render.encode_colors import BT601_MATRIX, BT709_MATRIX
    from vidgen.render.ffmpeg import color_matrix, color_tags, probe, run_ffmpeg

    info = probe(guide)
    matrix = color_matrix(guide) or BT601_MATRIX
    fade = min(dissolve_seconds, info.duration)
    size = f"{info.width}:{info.height}"
    graph = (
        f"[0:v]scale={size}:force_original_aspect_ratio=increase:out_color_matrix={'bt709' if matrix == BT709_MATRIX else 'bt601'},"
        f"format=yuv420p,crop={size},setsar=1,fps={info.fps},settb=AVTB[p];"
        f"[1:v]setsar=1,format=yuv420p,fps={info.fps},settb=AVTB[g];"
        f"[p][g]xfade=transition=fade:duration={fade:.6f}:offset=0,format=yuv420p[v]"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        ffmpeg,
        ["-loop", "1", "-framerate", str(info.fps), "-t", f"{fade:.6f}", "-i", str(picture), "-i", str(guide), "-filter_complex", graph, "-map", "[v]",
         "-t", f"{info.duration:.6f}", "-an", "-c:v", "libx264", "-crf", str(OPENING_CRF), "-pix_fmt", "yuv420p", *color_tags(matrix), "-movflags", "+faststart", str(dest)],
        f"putting the starting picture into the guide for {dest.parent.name}",
    )


#: The files that show the starting picture over the plain guide's first and last frame, in the shot's folder.
OVERLAY_NAME = "overlay.png"
OVERLAY_LAST_NAME = "overlay.last.png"
#: Seconds before a take's end decoded to find its last frame (a shorter seek can write no file).
LAST_FRAME_SEEK = 0.5


def last_frame(ffmpeg: str, source: Path, dest: Path) -> None:
    """``dest``: the last decoded frame of the video ``source`` (PNG)."""
    from vidgen.render.ffmpeg import run_ffmpeg

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.unlink(missing_ok=True)
    run_ffmpeg(ffmpeg, ["-sseof", f"-{LAST_FRAME_SEEK:g}", "-i", str(source), "-update", "1", "-vsync", "0", str(dest)], f"taking the last frame of {source.name}")
    if not dest.is_file():
        raise VidgenError(f"could not take the last frame of {source}: ffmpeg wrote no picture")


def frame_count(source: Path) -> int:
    """The number of video frames of ``source`` (decoded and counted when the file does not say)."""
    import av

    try:
        with av.open(str(source)) as container:
            stream = container.streams.video[0]
            return stream.frames or sum(1 for _ in container.decode(stream))
    except (av.error.FFmpegError, IndexError, OSError) as exc:
        raise VidgenError(f"cannot count the frames of {source}: {exc}") from None


def last_frames(ffmpeg: str, source: Path, dest: Path, frames: int) -> None:
    """``dest``: the last ``frames`` frames of the video ``source``, silent, lossless H.264 (``-qp 0``,
    the same yuv420p pixels), so the server decodes the same frames as from the take itself."""
    from vidgen.render.ffmpeg import run_ffmpeg

    total = frame_count(source)
    if total < frames:
        raise VidgenError(f"{source.name} has {total} frames, fewer than the {frames} to continue from")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.unlink(missing_ok=True)
    run_ffmpeg(ffmpeg, ["-i", str(source), "-vf", f"trim=start_frame={total - frames},setpts=PTS-STARTPTS", "-frames:v", str(frames), "-an",
                        "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(dest)], f"taking the last {frames} frames of {source.name}")
    if not dest.is_file() or frame_count(dest) != frames:
        raise VidgenError(f"could not take the last {frames} frames of {source}: ffmpeg wrote no clip of {frames} frames")


def frame_at(ffmpeg: str, source: Path, dest: Path, seconds: float) -> None:
    """``dest``: the frame of the video ``source`` showing at ``seconds`` (PNG; past its end: its last frame)."""
    from vidgen.render.ffmpeg import run_ffmpeg

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.unlink(missing_ok=True)
    run_ffmpeg(ffmpeg, ["-i", str(source), "-vf", f"trim=end={seconds + 1e-3:.6f}", "-update", "1", "-vsync", "0", str(dest)], f"taking the frame at {seconds:.2f} s of {source.name}")
    if not dest.is_file():
        raise VidgenError(f"could not take the frame at {seconds:.2f} s of {source}: ffmpeg wrote no picture")


#: The longer side of the overlays, in pixels (the guide is only a draft: small objects need room).
OVERLAY_LONG_SIDE = 1600
#: Grey levels a guide pixel must change by between the first and last frame to count as moved.
CHANGE_LEVELS = 6
#: Above this share of the picture changed, the whole frame moved (a camera move or a fade): nothing is outlined.
MAX_CHANGED_SHARE = 0.6
#: The outline of what moved or appeared on ``overlay.last.png``, and its reach around it in guide pixels (odd).
OUTLINE_COLOR = (255, 0, 255)
OUTLINE_REACH = 7


def changed_mask(first: Any, last: Any) -> Any:
    """The ``L`` mask (255: changed) of what moved or appeared between the frames ``first`` and
    ``last`` of a guide (same size), specks left by compression removed; ``None`` when nothing
    changed or when the whole frame did (:data:`MAX_CHANGED_SHARE`)."""
    import numpy as np
    from PIL import Image, ImageFilter

    a, b = (np.asarray(frame.convert("L"), dtype=np.int16) for frame in (first, last))
    changed = (np.abs(a - b) >= CHANGE_LEVELS).astype(np.uint8) * 255
    mask = Image.fromarray(changed).filter(ImageFilter.MedianFilter(3))
    share = float(np.asarray(mask).mean()) / 255
    return mask if 0 < share <= MAX_CHANGED_SHARE else None


def make_overlay(ffmpeg: str, picture: Path, guide: Path, dest: Path, *, past_fade: bool, at_end: bool = False) -> None:
    """``dest``: ``picture`` (cropped to fill) blended half and half over the first frame of the
    plain ``guide`` (``past_fade``: the first frame past a fade in from black), or over its last
    frame (``at_end``, with what moved or appeared since the first frame at full strength and
    ringed: :func:`changed_mask`), scaled so its longer side is :data:`OVERLAY_LONG_SIDE`."""
    import numpy as np
    from PIL import Image, ImageFilter, ImageOps

    from vidgen.pictures import open_upright
    from vidgen.render.ffmpeg import run_ffmpeg

    with tempfile.TemporaryDirectory(prefix="vidgen-overlay-") as scratch:
        start_path = Path(scratch) / "first.png"
        run_ffmpeg(ffmpeg, ["-i", str(guide), "-frames:v", "1", str(start_path)], f"taking the guide's first frame for {dest.parent.name}")
        with Image.open(start_path) as opened:
            start = opened.convert("RGB")
        if at_end:
            frame = Path(scratch) / "last.png"
            last_frame(ffmpeg, guide, frame)
        elif past_fade:
            frame = Path(scratch) / "faded.png"
            first_frame(ffmpeg, guide, frame)
        else:
            frame = start_path
        with Image.open(frame) as opened:
            base = opened.convert("RGB")
    size = _overlay_size(base.size)
    enlarged = base.resize(size, Image.BICUBIC)
    top = ImageOps.fit(open_upright(picture).convert("RGB"), size, Image.LANCZOS)
    blended = Image.blend(enlarged, top, 0.5)
    mask = changed_mask(start, base) if at_end else None
    if mask is not None:
        blended.paste(enlarged, mask=mask.resize(size, Image.NEAREST))   # the late object in the guide, full strength
        grown = mask.filter(ImageFilter.MaxFilter(OUTLINE_REACH))        # the ring is drawn at the guide's scale
        ring = Image.fromarray(np.where(np.asarray(mask) > 0, 0, np.asarray(grown)).astype(np.uint8)).resize(size, Image.NEAREST)
        blended.paste(OUTLINE_COLOR, mask=ring)
    dest.parent.mkdir(parents=True, exist_ok=True)
    blended.save(dest)


def _overlay_size(guide_size: tuple[int, int]) -> tuple[int, int]:
    """The guide's shape with its longer side :data:`OVERLAY_LONG_SIDE` (never below the guide's size)."""
    width, height = guide_size
    scale = max(1.0, OVERLAY_LONG_SIDE / max(width, height))
    return round(width * scale), round(height * scale)


#: A frame below this share of the brightest frame's mean grey (in the first
#: :data:`FADE_SEARCH` seconds) is taken for part of a fade in.
FADED = 0.7
#: How far into the clip a fade in is looked for (seconds).
FADE_SEARCH = 1.5


def first_frame(ffmpeg: str, source: Path, dest: Path) -> float:
    """``dest``: the first frame of the video ``source`` (PNG) past a fade in from black (the
    first at least :data:`FADED` as bright as the brightest of its first :data:`FADE_SEARCH`
    seconds; a clip without a fade: its first frame). Returns its time in seconds."""
    from vidgen.render.ffmpeg import decode_gray_frames, run_ffmpeg

    fps = 10.0
    means = [float(frame.mean()) for frame in decode_gray_frames(source, 32, fps, FADE_SEARCH)]
    lit = next((k for k, mean in enumerate(means) if mean >= FADED * max(means)), 0) if means else 0
    at = lit / fps
    run_ffmpeg(ffmpeg, ["-ss", f"{at:.3f}", "-i", str(source), "-frames:v", "1", str(dest)], f"taking the first frame for {dest.parent.name}")
    return at


@dataclass(frozen=True)
class SceneRender:
    """A draft render of one scene: its ``video``, its beats' real ``starts`` (seconds on the
    scene's clock), the lossless clips of the guide ``passes`` drawn with it (pass -> file) and
    the render's recorded scene ``fingerprint`` (``None``: unknown, computed when it is cut)."""

    video: Path
    starts: dict[str, float]
    passes: dict[str, Path] = field(default_factory=dict)
    fingerprint: str | None = None


def render_kind(project: Project, scene_id: str, guide: str | None) -> str:
    """The render an input of ``scene_id`` for a shot with ``guide`` (``None``: the first frame alone) is
    cut from: ``final`` for ``guide: final`` and for a web scene's guide pass (its depth is drawn with
    the finished render, at the video's size and frame rate), else ``render`` (the draft)."""
    from vidgen.config import GUIDES_OF_WEB_SCENES, is_web_scene_type

    if guide in ("final", "canny") or (guide in GUIDES_OF_WEB_SCENES and is_web_scene_type(project.scene(scene_id).type)):
        return "final"
    return "render"


def render_project(project: Project, kind: str, scene_id: str) -> Project:
    """The project whose render of ``scene_id`` a guide of ``kind`` is cut from: the draft
    (``render`` and the passes) or, for ``final``, the finished render without overlays or takes:
    the film's own when nothing is drawn over the scene (no overlays, no take placed in it: the
    same picture, no second render), else :meth:`~vidgen.project.Project.without_takes`."""
    from vidgen.references import draws_overlays
    from vidgen.videogen.compose import scene_placements

    if kind != "final":
        return Project.load(project.config_file, variant=project.variant, draft=True)
    film = Project.load(project.config_file, variant=project.variant)
    return film.without_takes() if draws_overlays(film.config) or scene_placements(film, scene_id) else film


def _render_scene(project: Project, scene_id: str, passes: tuple[str, ...], kind: str = "render") -> SceneRender:
    """A render of ``scene_id`` for a guide of ``kind`` (:func:`render_project`) with guide
    ``passes`` (reused while current; a render without the passes is made again, reusing the 3D
    frames)."""
    return scene_render(render_project(project, kind, scene_id), scene_id, passes)


def scene_render(draft: Project, scene_id: str, passes: tuple[str, ...] = ()) -> SceneRender:
    """The render of ``scene_id`` by the project ``draft`` (as loaded for it) with guide ``passes``,
    reused while current, else rendered."""
    from vidgen import extensions
    from vidgen.render.pipeline import current_render, render_scenes, scene_pass_clips
    from vidgen.render.worker import scene_timings_path, scene_video_path

    with extensions.project_session(draft):
        current = current_render(draft, False, scene_id, False, guide_passes=passes)
    if not current:
        render_scenes(draft, False, [scene_id], guide_passes=passes)
    timings = json.loads(scene_timings_path(draft, False, scene_id).read_text(encoding="utf-8"))
    return SceneRender(
        scene_video_path(draft, False, scene_id), {b["id"]: float(b["start"]) for b in timings["beats"]},
        scene_pass_clips(draft, False, scene_id, passes), timings.get("render", {}).get("fingerprint"),
    )


def _passes_by_render(project: Project, shots: Sequence[Shot]) -> dict[tuple[str, str], tuple[str, ...]]:
    """The guide passes each render (scene, :func:`render_kind`) must draw for ``shots`` (in drawing order)."""
    from vidgen.three_d.spec import GUIDE_PASSES

    from vidgen.config import GUIDES_OF_ANY_SCENE

    wanted: dict[tuple[str, str], set[str]] = {}
    for shot in shots:
        source = shot.spec.guide_source
        if source not in GUIDES_OF_ANY_SCENE:
            wanted.setdefault((shot.scene_id, render_kind(project, shot.scene_id, source)), set()).add(source)
    return {key: tuple(p for p in GUIDE_PASSES if p in modes) for key, modes in wanted.items()}


#: The short side of a canny guide for a model that is no ComfyUI workflow (the tested thresholds are for 512 px).
CANNY_SHORT_SIDE = 512


def guide_size(shot: Shot) -> tuple[int, int]:
    """The size a ``guide: canny`` video and a restyled first frame are made at: the workflow's own
    (the shot's ``size:``, else 960x512 for 16:9) for a ComfyUI workflow, else
    :data:`CANNY_SHORT_SIDE` on the short side."""
    from vidgen.videogen.comfyui import find_workflow

    workflow = find_workflow(shot.spec.model)
    if workflow is not None:
        return workflow.size(shot.aspect_ratio, shot.spec.size)
    a, _, b = (shot.aspect_ratio or "16:9").partition(":")
    ratio = float(a) / float(b)
    long = 2 * round(CANNY_SHORT_SIDE * max(ratio, 1 / ratio) / 2)
    return (long, CANNY_SHORT_SIDE) if ratio >= 1 else (CANNY_SHORT_SIDE, long)


def restyle_prompt(shot: Shot) -> str:
    """The edit instruction of ``shot``'s restyled first frame: ``first_frame_prompt:``, else
    vidgen's neutral default followed by the shot's own ``prompt:`` as what the picture shows."""
    from vidgen.videogen.qwen_graph import RESTYLE_PROMPT

    if shot.spec.first_frame_prompt:
        return shot.spec.first_frame_prompt
    shows = " ".join(shot.spec.prompt.split()).rstrip(".")
    return f"{RESTYLE_PROMPT} The picture shows: {shows}." if shows else RESTYLE_PROMPT


def restyle_seed(shot: Shot) -> int:
    """The seed of ``shot``'s restyled first frame (the shot's ``seed:``, else 42)."""
    return 42 if shot.spec.seed is None else shot.spec.seed


def _write_restyled(project: Project, shot: Shot, frame: Path, render_source: dict[str, Any], written: list[Path], out: Callable[[str], None]) -> None:
    """Make (or keep, when its source is unchanged) ``shot``'s restyled first frame from ``frame``."""
    from vidgen.videogen.comfyui import restyle_picture
    from vidgen.videogen.freshness import record_input, recorded_matches, restyled_source

    dest = frame.with_name(RESTYLED_NAME)
    source = restyled_source(shot, render_source, frame)
    shown = dest.relative_to(project.root).as_posix()
    if recorded_matches(dest, source):
        out(f"{shot.id}: restyled first frame {shown} is current (kept, no GPU time)")
        return
    settings = project.config.videogen.comfyui
    if settings is None:
        raise VidgenError(f"shot {shot.id}: first_frame: restyled is made on the ComfyUI server: set videogen.provider: comfyui and videogen.comfyui")
    width, height = guide_size(shot)
    server = f"Colab session {settings.colab}" if settings.colab else settings.url
    out(f"{shot.id}: restyling the first frame on {server} ({width}x{height}, Qwen-Image-Edit-2511)")
    usage = restyle_picture(settings, frame, dest, width=width, height=height, prompt=restyle_prompt(shot), seed=restyle_seed(shot),
                            poll_timeout=project.config.videogen.poll_timeout, say=out)
    record_input(dest, source, usage=dict(usage))
    written.append(dest)
    seconds, units = usage.get("gpu_seconds"), usage.get("compute_units")
    spent = f"{seconds:g} s GPU, {units:g} units" if seconds is not None and units is not None else "GPU time not reported"
    out(f"{shot.id}: restyled first frame {shown} ({spent}); look at it before paying for the clip")


def guide_cut(shot: Shot, start: float) -> tuple[float, float]:
    """``(start, length)`` of the render cut for ``shot``'s guide, ``start`` being where its part
    begins in the render: a chained part's begins its lead frames early (:func:`vidgen.videogen.chain.guide_span`)."""
    from vidgen.videogen.chain import guide_span

    at = shot.start - shot.scene_start   # the part's start in its scene, as the takes are placed
    begin, length = guide_span(at, shot.length, shot.lead, shot.fps)
    return start + begin - at, length


def _write_canny(ffmpeg: str, project: Project, shot: Shot, scene: SceneRender, start: float, length: float, clip: Path, frame: Path) -> int:
    """Cut ``length`` s of the colour part of ``scene`` from ``start``, write its first frame to ``frame`` and its edges to ``clip``."""
    from vidgen.videogen.canny import make_canny

    c = shot.spec.canny_settings
    width, height = guide_size(shot)
    frame.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vidgen-canny-") as scratch:
        part = Path(scratch) / "render.mp4"
        cut_video(ffmpeg, scene.video, part, start, length)
        first_frame(ffmpeg, part, frame)
        return make_canny(ffmpeg, part, clip, width=width, height=height, low=c.low, high=c.high, glint=None if c.glint is False else c.glint)


def _write_opening_guide(ffmpeg: str, project: Project, shot: Shot, plain: Path, source: dict[str, Any], written: list[Path], out: Callable[[str], None]) -> None:
    """Make and record the guide ``plain`` with ``shot``'s starting picture (``source``: what
    ``plain`` was cut from). Nothing for a shot with no starting picture to put in."""
    from vidgen.videogen.freshness import opening_source, record_input

    picture, kind = shot.opening_picture, shot.spec.guide_source
    if picture is None or kind is None:   # a shot with no guide has a problem of its own in the plan
        return
    if not picture.is_file():
        raise VidgenError(f"shot {shot.id}: the starting picture {picture.name} does not exist yet (first_frame_in: guide needs it: make the sheet, or check first_frame:)")
    dest = plain.with_name(guide_name(kind, opening=True))
    make_opening_guide(ffmpeg, picture, plain, dest, shot.opening_dissolve_seconds)
    record_input(dest, {**source, **opening_source(shot)})
    written.append(dest)
    out(f"{shot.id}: guide with its starting picture {dest.relative_to(project.root).as_posix()} ({shot.opening_dissolve_seconds:g} s dissolve)")


def _write_subjects_sheet(project: Project, shot: Shot, panels: PanelSources, written: list[Path], out: Callable[[str], None]) -> None:
    """Compose and record ``shot``'s sheet from its subjects' panels (``panels``: their current
    sources), or say what it waits for."""
    from vidgen.videogen.subjects import SHEET_NAME, approve_command, compose_shot_sheet, is_approved, sheet_background, shot_panels

    assert shot.spec.subjects is not None
    found = shot_panels(project, shot.spec.subjects)
    waiting = [p.label for p in found if panels.state(p) is not None]
    if waiting:
        out(f"{shot.id}: no sheet yet: panels {', '.join(waiting)} are not made or out of date (`vidgen generate subjects` first)")
        return
    width, height = guide_size(shot)
    dest = project.root / INPUTS_DIR / shot.id / SHEET_NAME
    background = sheet_background(project, shot.spec.sheet_background, found)
    compose_shot_sheet(project, found, width, height, dest, background)
    written.append(dest)
    unapproved = list(dict.fromkeys(p.subject for p in found if not is_approved(p)))
    waits = f"; its panels are not approved yet, so the shot stays blocked: `{approve_command(unapproved)}`" if unapproved else ""
    out(f"{shot.id}: sheet {dest.relative_to(project.root).as_posix()} ({width}x{height}, {len(found)} panel(s) of {', '.join(shot.spec.subjects)}, "
        f"on {background}){waits}")


def _write_last_of_picture(ffmpeg: str, project: Project, shot: Shot, written: list[Path], out: Callable[[str], None]) -> None:
    """Cut and record the picture of a ``first_frame: last_of:`` shot, or say what it waits for."""
    from vidgen.videogen.freshness import chained_cut_at, last_of_source, record_input

    if shot.last_of_picture is None or shot.last_of_take is None:
        out(f"{shot.id}: no starting picture yet (the last frame of shot {shot.last_of or shot.spec.last_of_shot}; `vidgen generate plan` says why)")
        return
    at = chained_cut_at(shot)
    if (n := shot.spec.continue_frames) is not None:
        last_frames(ffmpeg, shot.last_of_take.path, shot.last_of_picture, n)
        record_input(shot.last_of_picture, last_of_source(shot))
        written.append(shot.last_of_picture)
        out(f"{shot.id}: start frames {shot.last_of_picture.relative_to(project.root).as_posix()} (the last {n} frames of shot {shot.last_of}, take {shot.last_of_take.number})")
        return
    if at is None:
        last_frame(ffmpeg, shot.last_of_take.path, shot.last_of_picture)
    else:   # the previous part's take is trimmed to its part: its last frame shown in the film
        frame_at(ffmpeg, shot.last_of_take.path, shot.last_of_picture, at)
    record_input(shot.last_of_picture, last_of_source(shot))
    written.append(shot.last_of_picture)
    out(f"{shot.id}: starting picture {shot.last_of_picture.relative_to(project.root).as_posix()} (last frame of shot {shot.last_of}, take {shot.last_of_take.number})")


def _write_overlay(ffmpeg: str, project: Project, shot: Shot, plain: Path, written: list[Path], out: Callable[[str], None]) -> None:
    """Make the picture that shows ``shot``'s starting picture over its plain guide ``plain``
    (nothing for a shot with no starting picture; a note when the picture does not exist yet)."""
    picture = shot.starting_picture
    if picture is None:
        return
    if not picture.is_file():
        out(f"{shot.id}: no overlay yet: the starting picture {picture.name} does not exist")
        return
    dest = plain.with_name(OVERLAY_NAME)
    make_overlay(ffmpeg, picture, plain, dest, past_fade=shot.spec.guide_source in ("render", "final"))
    written.append(dest)
    out(f"{shot.id}: starting picture over the plain guide's first frame {dest.relative_to(project.root).as_posix()} (check that the 3D figures fit before paying)")
    last = plain.with_name(OVERLAY_LAST_NAME)
    make_overlay(ffmpeg, picture, plain, last, past_fade=False, at_end=True)
    written.append(last)
    out(f"{shot.id}: starting picture over the plain guide's last frame {last.relative_to(project.root).as_posix()} (what moved or appeared by the end is outlined in magenta; check where it ends up)")


def layout_picture(project: Project, shot: Shot, *, render: Callable[[Project, str, tuple[str, ...]], SceneRender] | None = None) -> Path:
    """Write and return ``build/videogen/<shot>/layout.png``: the first frame of the part of the
    draft render of ``shot``'s scene (made once, reused while current; ``render`` replaces it in tests)."""
    from vidgen.render.ffmpeg import find_ffmpeg

    ffmpeg = find_ffmpeg()
    scene = (render or _render_scene)(project, shot.scene_id, ())
    if shot.beat.id not in scene.starts:
        raise VidgenError(f"shot {shot.id}: the render of scene {shot.scene_id} has no beat {shot.beat.id}")
    dest = project.root / INPUTS_DIR / shot.id / "layout.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vidgen-frame-") as scratch:
        part = Path(scratch) / "render.mp4"
        cut_video(ffmpeg, scene.video, part, scene.starts[shot.beat.id] + shot.offset, shot.length)
        first_frame(ffmpeg, part, dest)
    return dest


def film_sound(project: Project, shot: Shot) -> tuple[Path, float, str | None]:
    """The rendered film whose sound ``audio: mix`` cuts, the second of ``shot``'s part in it (its
    beat's start in the film plus the part's offset) and the note of :func:`~vidgen.render.pipeline.joined_video`."""
    from vidgen.render.pipeline import _render_command, joined_video, last_join

    film, command = project.output_path(False), _render_command(project, False)
    not_rendered = f"shot {shot.id}: audio: mix cuts the film's own sound, but the film is not rendered yet ({film.name}): run `{command}` first"
    try:
        join = last_join(project, False)
        if join is not None:
            film, note = joined_video(project, False, join[1])
    except VidgenError as exc:
        raise VidgenError(f"shot {shot.id}: audio: mix: {exc}") from None
    if join is None:
        raise VidgenError(not_rendered)
    timings_file, timings = join
    try:
        starts = {b["id"]: float(b["start"]) for scene in timings["scenes"] for b in scene["beats"]}
    except (ValueError, KeyError, TypeError):
        raise VidgenError(f"shot {shot.id}: audio: mix: cannot read the film's timings {timings_file.name}: run `{command}` again") from None
    if not film.is_file():
        raise VidgenError(not_rendered)
    if shot.beat.id not in starts:
        raise VidgenError(f"shot {shot.id}: audio: mix: the rendered film has no beat {shot.beat.id} (it is older than the config): run `{command}` again")
    return film, starts[shot.beat.id] + shot.offset, note


def _write_audio(ffmpeg: str, project: Project, shot: Shot, written: list[Path], out: Callable[[str], None]) -> None:
    """Cut and record ``shot``'s audio reference: the beat's voice or, with ``audio: mix``, the
    film's sound over the part."""
    from vidgen.videogen.freshness import mix_source, record_input, voice_source

    dest = project.root / INPUTS_DIR / shot.id / "audio.mp3"
    if shot.spec.audio_source == "mix":
        film, start, note = film_sound(project, shot)
        if note is not None:
            out(f"{shot.id}: {note}")
        cut_audio(ffmpeg, film, dest, start, shot.length)
        record_input(dest, mix_source(project, shot))
        written.append(dest)
        out(f"{shot.id}: the film's sound {dest.relative_to(project.root).as_posix()} ({shot.length:.2f} s from {start:.2f} s of {film.name})")
        return
    source = project.audio_dir / f"{shot.beat.id}.mp3"
    if not source.is_file():
        raise VidgenError(f"shot {shot.id}: the beat has no voice yet ({source.name}): run `vidgen tts` first")
    cut_audio(ffmpeg, source, dest, shot.offset, shot.length)
    record_input(dest, voice_source(source, shot))
    written.append(dest)
    out(f"{shot.id}: voice {dest.relative_to(project.root).as_posix()} ({shot.length:.2f} s)")


def _say_no_guide(shot: Shot, out: Callable[[str], None]) -> None:
    """Say that a ComfyUI workflow shot with no guide needs no render (nothing for other shots)."""
    from vidgen.videogen.comfyui import find_workflow

    if find_workflow(shot.spec.model) is None:
        return
    width, height = guide_size(shot)
    start = "start frames" if shot.spec.continue_frames else "first frame"
    out(f"{shot.id}: no guide: nothing to render; its {start} and sheet are fitted to {width}x{height} when the job is sent")


def make_inputs(
    project: Project, shots: Sequence[Shot], *, guide: bool = False, out: Callable[[str], None] = print,
    render: Callable[..., SceneRender] | None = None, draw_seeds: Sequence[int] = (), transport: Any = None,
) -> list[Path]:
    """Cut the inputs of ``shots``: the audio of each shot that takes it (the beat's voice needs
    its MP3: `vidgen tts`; ``audio: mix`` the rendered film), and with ``guide`` the renders of
    shots with a ``guide:`` or ``first_frame: render`` (a guide pass converted from the scene's
    lossless pass; ``guide: final`` from the finished render; ``render(project, scene, passes,
    kind)`` replaces the render in tests). Each cut file is noted in the shot's ``inputs.json``.
    Shots with ``first_frame: drawn`` get their starting picture drawn when it is not current
    (:mod:`vidgen.videogen.drawn`; every seed of ``draw_seeds`` instead of the shot's own;
    ``transport`` replaces the ComfyUI server in tests). Returns the files written (the cut
    inputs and drawn pictures, not ``inputs.json``)."""
    from vidgen.videogen.drawn import draw_starting_pictures

    from vidgen.render.ffmpeg import find_ffmpeg
    from vidgen.videogen.freshness import InputSources, record_input
    from vidgen.videogen.subjects import PanelSources

    ffmpeg = find_ffmpeg()
    sources = InputSources(project)
    written: list[Path] = []
    renders: dict[tuple[str, str], SceneRender] = {}
    passes = _passes_by_render(project, shots)
    panels: PanelSources | None = None
    for shot in shots:
        folder = project.root / INPUTS_DIR / shot.id
        if shot.spec.wants_audio:
            _write_audio(ffmpeg, project, shot, written, out)
        chained = shot.last_of is not None or shot.spec.last_of_shot is not None
        if chained:
            _write_last_of_picture(ffmpeg, project, shot, written, out)
        if shot.spec.subjects:
            panels = panels or PanelSources(project)
            _write_subjects_sheet(project, shot, panels, written, out)
        kind = shot.spec.guide_source
        restyled = shot.spec.first_frame_source == RESTYLED_FIRST_FRAME and not chained
        wants_frame = shot.spec.first_frame_source in ("render", RESTYLED_FIRST_FRAME) and not chained
        if kind is None and not wants_frame:
            _say_no_guide(shot, out)
            continue
        if not guide:
            finished = "in its finished form" if kind == "final" else "as a draft"
            out(f"{shot.id}: the render of the beat is skipped (add --guide: renders the scene {finished})")
            continue
        made = render_kind(project, shot.scene_id, kind)
        if (shot.scene_id, made) not in renders:
            renders[shot.scene_id, made] = (render or _render_scene)(project, shot.scene_id, passes.get((shot.scene_id, made), ()), made)
        scene = renders[shot.scene_id, made]
        if shot.beat.id not in scene.starts:
            raise VidgenError(f"shot {shot.id}: the render of scene {shot.scene_id} has no beat {shot.beat.id}")
        start, span = guide_cut(shot, scene.starts[shot.beat.id] + shot.offset)
        frame = folder / "first_frame.png"
        if kind in (None, "render", "final"):
            clip = folder / guide_name(made)
            cut_video(ffmpeg, scene.video, clip, start, span)
            first_frame(ffmpeg, clip, frame)
            made_from = sources.render(shot, made, scene.fingerprint)
            record_input(clip, made_from)
            record_input(frame, made_from)
            written += [clip, frame]
            what = "the finished render, " if made == "final" else ""
            out(f"{shot.id}: guide {clip.relative_to(project.root).as_posix()} and its first frame ({what}{span:.2f} s, silent)")
            if restyled:
                _write_restyled(project, shot, frame, made_from, written, out)
            _write_opening_guide(ffmpeg, project, shot, clip, made_from, written, out)
            _write_overlay(ffmpeg, project, shot, clip, written, out)
            continue
        if kind == "canny":
            clip = folder / guide_name(kind)
            count = _write_canny(ffmpeg, project, shot, scene, start, span, clip, frame)
            record_input(clip, sources.render(shot, kind, scene.fingerprint))
            frame_source = sources.render(shot, made, scene.fingerprint)
            record_input(frame, frame_source)
            written += [clip, frame]
            c = shot.spec.canny_settings
            glint = "no glint mask" if c.glint is False else f"edges removed where brighter than {c.glint}"
            out(f"{shot.id}: guide {clip.relative_to(project.root).as_posix()} (canny {c.low}/{c.high} of the finished render, {glint}; {count} frames) and its first frame")
            if restyled:
                _write_restyled(project, shot, frame, frame_source, written, out)
            _write_opening_guide(ffmpeg, project, shot, clip, sources.render(shot, kind, scene.fingerprint), written, out)
            _write_overlay(ffmpeg, project, shot, clip, written, out)
            continue
        lossless = scene.passes.get(kind)
        which = "finished" if made == "final" else "draft"
        if lossless is None or not lossless.is_file():
            raise VidgenError(f"shot {shot.id}: the {which} render of scene {shot.scene_id} drew no {kind} pass")
        clip = folder / guide_name(kind)
        if made == "final":   # a web scene's depth: packed distances, made grey with one range for the shot
            from vidgen.web.depth import cut_depth

            near = cut_depth(ffmpeg, lossless, clip, start, span, [*PASS_COLOR_ARGS, "-c:v", "libx264", "-crf", str(PASS_CRF), "-pix_fmt", "yuv420p"])
            reach = f", white at {near:.3g} m and nearer" if near is not None else ", nothing drawn"
        else:
            cut_pass(ffmpeg, lossless, clip, start, span)
            reach = ""
        record_input(clip, sources.render(shot, kind, scene.fingerprint))
        written.append(clip)
        out(f"{shot.id}: guide {clip.relative_to(project.root).as_posix()} (the {kind} pass, {span:.2f} s, silent{reach})")
        if wants_frame:   # the first frame stays the normal render's, not the pass's
            with tempfile.TemporaryDirectory(prefix="vidgen-frame-") as scratch:
                part = Path(scratch) / "render.mp4"
                cut_video(ffmpeg, scene.video, part, start, span)
                first_frame(ffmpeg, part, frame)
            record_input(frame, sources.render(shot, made, scene.fingerprint))
            written.append(frame)
            out(f"{shot.id}: first frame {frame.relative_to(project.root).as_posix()} (from the {which} render)")
            if restyled:
                _write_restyled(project, shot, frame, sources.render(shot, made, scene.fingerprint), written, out)
        _write_opening_guide(ffmpeg, project, shot, clip, sources.render(shot, kind, scene.fingerprint), written, out)
        _write_overlay(ffmpeg, project, shot, clip, written, out)
    return written + draw_starting_pictures(project, shots, draw_seeds, out=out, transport=transport)


__all__ = ["CANNY_SHORT_SIDE", "CHANGE_LEVELS", "guide_size", "restyle_prompt", "restyle_seed", "OVERLAY_LAST_NAME", "OVERLAY_LONG_SIDE", "OVERLAY_NAME", "SceneRender", "changed_mask", "layout_picture", "cut_audio", "cut_pass", "cut_video", "first_frame", "last_frame", "make_inputs", "film_sound", "make_opening_guide", "make_overlay", "render_kind", "render_project", "scene_render"]
