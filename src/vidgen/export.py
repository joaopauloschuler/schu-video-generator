"""``vidgen export gif|clip``: a part of the rendered video as an animated GIF or
an MP4 clip, written to ``<project>/exports/``.

The source is the joined video ``<output>[_<variant>][_preview].mp4`` (wherever the last render
wrote it: :func:`vidgen.render.pipeline.joined_video`) and its
``build/.../timings.json`` (where each scene starts): with a scene, ``--from`` / ``--to`` count
from the scene's start and default to its whole length; without one they are times in the video.

- **GIF**: one FFmpeg pass with a palette made for the clip (``palettegen``, every frame counted)
  and Sierra dithering (``paletteuse``; only the changed rectangle of each frame is dithered
  again, so still parts do not shimmer). With a size budget (``max_mb``) the frame rate and then
  the width are lowered until the file fits (:func:`next_try`), down to :data:`MIN_GIF_FPS` /
  :data:`MIN_GIF_WIDTH`.
- **Clip**: stream-copied (no quality loss, instant) when it starts on a keyframe of the video,
  ends on one or at the video's end (scene starts are keyframes in a joined video without
  transitions) and keeps the size and frame rate; else re-encoded (H.264 CRF 18,
  frame-accurate). Silent unless ``audio``.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fileio import remove_file, replace_file
from vidgen.output_guard import refuse_replacing_used_file
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.render.encode_colors import BT601_MATRIX

log = logging.getLogger("vidgen.export")

#: Default GIF width (16:9 and square videos) and height-limited width for 9:16 ones, frame rate.
GIF_WIDTH = 480
GIF_PORTRAIT_WIDTH = 270
GIF_FPS = 12
#: The smallest frame rate and width a size budget lowers a GIF to.
MIN_GIF_FPS = 5
MIN_GIF_WIDTH = 160
#: GIF encodes tried at most to meet a budget.
MAX_ATTEMPTS = 6


@dataclass
class ExportResult:
    """What :func:`export_gif` / :func:`export_clip` wrote: the file, the part of the video
    (``start`` / ``end`` in the video, ``scene`` or ``None``), its size and rate, ``method``
    (``palette`` for a GIF, ``copy`` or ``encode`` for a clip) and, for a GIF with a budget, every
    attempt ``{width, fps, bytes}``."""

    kind: str
    path: Path
    source: Path
    scene: str | None
    start: float
    end: float
    width: int
    height: int
    fps: float
    bytes: int
    method: str
    audio: bool = False
    max_mb: float | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)

    @property
    def within_budget(self) -> bool | None:
        """Whether the file is within ``max_mb`` (``None`` without a budget)."""
        return None if self.max_mb is None else self.bytes <= self.max_mb * 1e6


def source_video(
    project: Project, preview: bool, purpose: str = "export from", outdated_hint: str | None = None
) -> tuple[Path, dict[str, Any]]:
    """The joined video and its combined timings; a :class:`VidgenError` when there is none ("no rendered video
    to ``purpose``"), only another config's, or another film is in its place, a logged warning when it is elsewhere,
    changed or out of date (then also ``outdated_hint``)."""
    from vidgen.render.pipeline import _render_command, joined_video, last_join, outdated_video_note

    video, note = project.output_path(preview), None
    join = last_join(project, preview)
    if join is not None:
        video, note = joined_video(project, preview, join[1])
    if not video.is_file() or join is None:
        hint = f" (or add --preview to {purpose} the preview render)" if not preview and project.output_path(True).is_file() else ""
        raise VidgenError(f"no rendered video {video.name} to {purpose}; run `{_render_command(project, preview)}` first{hint}")
    timings_file, timings = join
    duration = ff.probe(video).duration
    if abs(duration - float(timings["duration"])) > 0.1:
        raise VidgenError(f"{timings_file} does not describe {video.name} (another render?); run `{_render_command(project, preview)}` again")
    outdated = outdated_video_note(project, timings, video)
    for message in (note, outdated, outdated_hint if outdated is not None else None):
        if message is not None:
            log.warning("%s", message)
    return video, timings


def resolve_range(timings: dict[str, Any], scene: str | None, start: float | None, end: float | None) -> tuple[float, float]:
    """``(start, end)`` in the video: ``start`` / ``end`` from the scene's start (default its
    whole length; ``end`` is kept within the scene), or video times without a scene."""
    total = float(timings["duration"])
    base, limit = 0.0, total
    if scene is not None:
        entries = {s["id"]: s for s in timings["scenes"]}
        if scene not in entries:
            raise VidgenError(f"unknown scene '{scene}'; scenes: {', '.join(entries)}")
        base = float(entries[scene]["start"])
        limit = min(total, base + float(entries[scene]["duration"]))
    first = base + (start or 0.0)
    last = min(limit, base + end) if end is not None else limit
    where = f"scene '{scene}' ({limit - base:.2f} s)" if scene is not None else f"the video ({total:.2f} s)"
    if start is not None and start < 0:
        raise VidgenError("--from must not be negative")
    if first >= last:
        raise VidgenError(f"nothing to export: --from {start or 0:g} to --to {end if end is not None else limit - base:g} is empty in {where}")
    return round(first, 6), round(last, 6)


def default_path(project: Project, preview: bool, kind: str, scene: str | None, start: float | None, end: float | None) -> Path:
    """``exports/<output>[_<variant>][_preview]_<scene or video>[_<from>-<to>s].<gif|mp4>``."""
    name = f"{project.export_stem(preview)}_{scene or 'video'}"
    if start is not None or end is not None:
        name += f"_{start or 0:g}-{'end' if end is None else f'{end:g}'}s"
    return project.exports_dir / f"{name}.{'gif' if kind == 'gif' else 'mp4'}"


def _check_output(project: Project, kind: str, output: Path | None) -> None:
    """A :class:`VidgenError` when ``output``, the file ``--output`` names, lacks the suffix of ``kind`` or is a file of the project."""
    if output is None:
        return
    suffix = ".gif" if kind == "gif" else ".mp4"
    if output.suffix.lower() != suffix:
        raise VidgenError(f"--output must be {'a' if kind == 'gif' else 'an'} {suffix} file for vidgen export {kind}, not {output.name}")
    refuse_replacing_used_file(project, output)


def _refuse_source(path: Path, tmp: Path, video: Path) -> None:
    """A :class:`VidgenError` when writing ``path`` (through ``tmp``) would overwrite ``video``."""
    for target in (path, tmp):
        # samefile: hard links, and another letter case on Windows
        if target.resolve() == video.resolve() or (target.exists() and target.samefile(video)):
            raise VidgenError(f"exporting to {path} would overwrite {video}, the video it is made from; choose another --output")


def next_try(width: int, fps: float, size: int, budget: float) -> tuple[int, float]:
    """Width and frame rate for the next GIF encode when ``size`` bytes exceed ``budget``: a
    GIF's size grows about with ``width² x fps``, so the needed factor (with 10 % room) is
    split between them — first the frame rate (down to :data:`MIN_GIF_FPS`), the width takes
    the rest (down to :data:`MIN_GIF_WIDTH`)."""
    needed = budget / size * 0.9
    new_fps = min(fps, max(float(MIN_GIF_FPS), round(fps * needed ** (1 / 3), 2)))
    new_width = math.floor(width * math.sqrt(needed * fps / new_fps))
    return min(width, max(MIN_GIF_WIDTH, new_width)), new_fps


def _gif_graph(width: int, fps: float, colors: int = 256, dither: str = "sierra2_4a", hold: float = 0.0, hold_first: bool = False) -> str:
    frames = f"[0:v]fps={fps:g},scale={width}:-1:flags=lanczos"
    if hold > 0 and hold_first:
        # the last frame, held, then the clip: the loop plays the same, the first frame is the end
        frames += (
            ",split[clip][last];[last]reverse,trim=end_frame=1,setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop_duration={hold:g}[held];[held][clip]concat=n=2:v=1:a=0"
        )
    elif hold > 0:
        frames += f",tpad=stop_mode=clone:stop_duration={hold:g}"
    return (
        f"{frames},split[a][b];"
        f"[a]palettegen=max_colors={colors}:stats_mode=full[p];[b][p]paletteuse=dither={dither}:diff_mode=rectangle"
    )


def write_gif(
    ffmpeg: str,
    video: Path,
    path: Path,
    width: int,
    fps: float,
    start: float = 0.0,
    end: float | None = None,
    *,
    colors: int = 256,
    dither: str = "sierra2_4a",
    hold: float = 0.0,
    hold_first: bool = False,
) -> int:
    """Encode ``video`` (from ``start`` to ``end`` seconds, default its end) as a looping palette
    GIF ``width`` px wide at ``fps`` into ``path``, with a palette of ``colors`` (2-256),
    FFmpeg's ``dither`` method (``none`` for the smallest files of flat pictures) and the last
    frame held ``hold`` seconds (``hold_first``: the held frame opens the GIF instead, so a page
    shows the finished picture before it plays; looping, it still comes between the end and the
    start); returns the file's size in bytes."""
    span = [] if end is None else ["-t", f"{end - start:.6f}"]
    graph = _gif_graph(width, fps, colors, dither, hold, hold_first)
    ff.run_ffmpeg(
        ffmpeg,
        ["-ss", f"{start:.6f}", *span, "-i", str(video), "-filter_complex", graph, "-loop", "0", str(path)],
        f"writing {path.name}",
    )
    return path.stat().st_size


def export_gif(
    project: Project,
    preview: bool = False,
    scene: str | None = None,
    start: float | None = None,
    end: float | None = None,
    width: int | None = None,
    fps: float | None = None,
    max_mb: float | None = None,
    output: Path | None = None,
) -> ExportResult:
    """Write a palette GIF of a part of the rendered video (see the module docs)."""
    from PIL import Image

    _check_output(project, "gif", output)
    if max_mb is not None and max_mb <= 0:
        raise VidgenError("--max-mb must be positive")
    video, timings = source_video(project, preview)
    first, last = resolve_range(timings, scene, start, end)
    fmt = timings["format"]
    width = width or min(fmt["width"], GIF_PORTRAIT_WIDTH if fmt["height"] > 1.2 * fmt["width"] else GIF_WIDTH)
    fps = min(float(fps or GIF_FPS), float(fmt["fps"]))
    if width < 16 or fps <= 0:
        raise VidgenError("--width must be at least 16 px and --fps positive")
    path = output or default_path(project, preview, "gif", scene, start, end)
    tmp = path.with_name(f"{path.stem}.partial.gif")
    _refuse_source(path, tmp, video)
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = ff.find_ffmpeg()
    attempts: list[dict[str, Any]] = []
    try:
        while True:
            size = write_gif(ffmpeg, video, tmp, width, fps, first, last)
            attempts.append({"width": width, "fps": fps, "bytes": size})
            if max_mb is None or size <= max_mb * 1e6 or len(attempts) >= MAX_ATTEMPTS:
                break
            lower = next_try(width, fps, size, max_mb * 1e6)
            if lower == (width, fps):  # at the smallest width and frame rate already
                break
            width, fps = lower
        replace_file(tmp, path)
    finally:
        remove_file(tmp)
    with Image.open(path) as gif:
        height = gif.size[1]
    result = ExportResult(
        "gif", path, video, scene, first, last, width, height, fps, path.stat().st_size, "palette",
        max_mb=max_mb, attempts=attempts if max_mb is not None else [],
    )
    if result.within_budget is False:
        log.warning(
            "%s is %.2f MB, over --max-mb %g even at %d px and %g fps; export a shorter part (--from / --to)",
            path.name, result.bytes / 1e6, max_mb, width, fps,
        )
    return result


def keyframe_times(video: Path) -> list[float]:
    """Times of the video stream's keyframes (packets only, nothing decoded)."""
    import av

    times = []
    with av.open(str(video)) as container:
        stream = container.streams.video[0]
        for packet in container.demux(stream):
            if packet.is_keyframe and packet.pts is not None and packet.time_base is not None:
                times.append(float(packet.pts * packet.time_base))
    return sorted(times)


def _copy_start(keyframes: list[float], first: float, last: float, duration: float, tolerance: float) -> float | None:
    """The keyframe a stream copy of ``first``-``last`` starts at; ``None`` when either end is off
    a keyframe (the video's end, ``duration``, also counts as an end)."""
    # an end inside a group of pictures would cut in decode order: with B-frames, frames go missing
    if not any(abs(k - last) <= tolerance for k in (*keyframes, duration)):
        return None
    return next((k for k in keyframes if abs(k - first) <= tolerance), None)


def export_clip(
    project: Project,
    preview: bool = False,
    scene: str | None = None,
    start: float | None = None,
    end: float | None = None,
    width: int | None = None,
    fps: float | None = None,
    audio: bool = False,
    output: Path | None = None,
) -> ExportResult:
    """Write an MP4 clip of a part of the rendered video (see the module docs)."""
    _check_output(project, "clip", output)
    video, timings = source_video(project, preview)
    first, last = resolve_range(timings, scene, start, end)
    fmt = timings["format"]
    if width is not None and width < 16:
        raise VidgenError("--width must be at least 16 px")
    if fps is not None and fps <= 0:
        raise VidgenError("--fps must be positive")
    resize = width is not None and width != fmt["width"]
    retime = fps is not None and fps != fmt["fps"]
    keyframe = None
    if not resize and not retime:
        # just under half a frame: at exactly half, the frame count below could round either way
        keyframe = _copy_start(keyframe_times(video), first, last, float(timings["duration"]), 0.49 / fmt["fps"])
    path = output or default_path(project, preview, "clip", scene, start, end)
    tmp = path.with_name(f"{path.stem}.partial.mp4")
    _refuse_source(path, tmp, video)
    path.parent.mkdir(parents=True, exist_ok=True)
    if keyframe is not None:
        method, first = "copy", round(keyframe, 6)
        # the sound is decoded from a second, sample-accurate seek (copied AAC packets would start
        # up to a packet early); `-frames:v` because `-t` alone lets a copy run a few frames long
        inputs = ["-ss", f"{first:.6f}", "-i", str(video)] + (["-ss", f"{first:.6f}", "-i", str(video)] if audio else [])
        streams = ["-map", "0:v:0"] + (["-map", "1:a:0?"] if audio else ["-an"])
        codecs = ["-c:v", "copy", "-frames:v", str(round((last - first) * fmt["fps"])), "-avoid_negative_ts", "make_zero"]
        codecs += ff.copy_color_tags(video)   # an old film may be untagged
    else:
        method = "encode"
        inputs = ["-ss", f"{first:.6f}", "-i", str(video)]
        streams = ["-map", "0:v:0"] + (["-map", "0:a:0?"] if audio else ["-an"])
        filters = ([f"scale={width}:-2:flags=lanczos"] if resize else []) + ([f"fps={fps:g}"] if retime else [])
        tags = ff.color_tags(ff.color_matrix(video) or BT601_MATRIX)   # neither filter changes the matrix
        codecs = (["-vf", ",".join(filters)] if filters else []) + ["-c:v", "libx264", "-crf", ff.VIDEO_CRF, "-pix_fmt", "yuv420p", *tags]
    codecs += ["-c:a", "aac", "-b:a", ff.AUDIO_BITRATE] if audio else []
    try:
        ff.run_ffmpeg(
            ff.find_ffmpeg(),
            [
                *inputs, "-t", f"{last - first:.6f}", *streams, *codecs,
                "-map_chapters", "-1", "-movflags", "+faststart", str(tmp),
            ],
            f"writing {path.name}",
        )
        replace_file(tmp, path)
    finally:
        remove_file(tmp)
    info = ff.probe(path)
    return ExportResult(
        "clip", path, video, scene, first, last, info.width, info.height, float(info.fps), path.stat().st_size, method, audio=audio
    )
