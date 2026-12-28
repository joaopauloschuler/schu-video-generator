"""ffmpeg and media helpers for the render pipeline: discovery, audio padding, concatenation and
reading stream information with PyAV; decoding audio to samples for speech to text.

Every ffmpeg call uses a list of arguments (no shell), so paths with spaces, quotes or non-ASCII
characters are passed through unchanged.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from vidgen.errors import VidgenError
from vidgen.fileio import remove_file, replace_file
from vidgen.render.encode_colors import BT601_MATRIX, BT709_MATRIX

#: Audio of every padded scene (and so of the final video): AAC, 48 kHz, stereo.
AUDIO_RATE = 48000
AUDIO_BITRATE = "192k"
#: Quality of the video when the join has to encode it (crossfades): visually
#: lossless next to the scenes' own encoding (Manim: CRF 23).
VIDEO_CRF = "18"
#: Quality of a scene converted to BT.709 for a join (:func:`_common_matrix`), as good as CRF 12: its
#: loss does not show after the final encode. The CRF is Manim's own (23), because H.264 writes it into
#: the parameters of the stream, and a stream-copied film has those of its first scene: some players
#: decode every scene with them.
CONVERTED_QUALITY: tuple[str, ...] = ("-crf", "23", "-qmax", "18")
#: Oldest ffmpeg schu-video-generator supports: 4.3 has no ``amix=normalize``, 4.2 no ``xfade`` (tested with
#: 4.4, 5.1, 6.1, 7.0, 7.1 and 8.1; README "Install").
MIN_VERSION = (4, 4)


def find_ffmpeg() -> str:
    """Path of the ``ffmpeg`` executable on PATH; :class:`VidgenError` with install hints if absent."""
    exe = shutil.which("ffmpeg")
    if exe is None:
        if sys.platform == "win32":
            hint = "install it with `winget install ffmpeg` (then open a new terminal)"
        elif sys.platform == "darwin":
            hint = "install it with `brew install ffmpeg`"
        else:
            hint = "install it with your package manager, e.g. `sudo apt install ffmpeg`"
        raise VidgenError(f"ffmpeg not found on PATH; {hint}. See https://ffmpeg.org/download.html")
    return exe


def parse_version(text: str) -> tuple[int, int] | None:
    """``(major, minor)`` from the first line of ``ffmpeg -version`` (``ffmpeg version 7.1.5``,
    ``n7.1``, ``6.1.1-3ubuntu5``, ``7.1-full_build-www.gyan.dev``); ``None`` for a build named by
    date or git revision (``N-117000-g...``, ``2024-10-10-git-...``)."""
    match = re.match(r"ffmpeg version n?(\d+)\.(\d+)", text.strip())
    return (int(match.group(1)), int(match.group(2))) if match else None


def ffmpeg_version(ffmpeg: str) -> tuple[int, int] | None:
    """The ``(major, minor)`` version of the ``ffmpeg`` executable, or ``None`` if unknown."""
    try:
        result = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_version(result.stdout)


def version_hint(ffmpeg: str) -> str:
    """A line for an ffmpeg error when ``ffmpeg`` is older than :data:`MIN_VERSION` (else ``""``)."""
    version = ffmpeg_version(ffmpeg)
    if version is None or version >= MIN_VERSION:
        return ""
    return (
        f"\nffmpeg {version[0]}.{version[1]} is too old: schu-video-generator needs ffmpeg {MIN_VERSION[0]}.{MIN_VERSION[1]} "
        "or newer (crossfades, pushes and wipes use `xfade`, sound effects `amix=normalize`). Install "
        "a newer ffmpeg, see https://ffmpeg.org/download.html"
    )


def run_ffmpeg(ffmpeg: str, args: list[str], what: str) -> None:
    """Run ``ffmpeg -y -v error <args>``; a failure becomes a :class:`VidgenError` with stderr
    (and :func:`version_hint` when the ffmpeg is too old)."""
    result = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-nostdin", "-v", "error", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        details = result.stderr.strip()[-2000:] or f"exit code {result.returncode}"
        raise VidgenError(f"ffmpeg failed while {what}:\n{details}{version_hint(ffmpeg)}")


def decode_mono(path: Path, rate: int) -> np.ndarray:
    """``path`` decoded by the ``ffmpeg`` executable to 1-D float32 mono samples at ``rate`` Hz
    (independent of the PyAV version); :class:`VidgenError` naming the file if it cannot be read."""
    ffmpeg = find_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "pipe:1"],
        capture_output=True,
    )
    if result.returncode != 0:
        details = result.stderr.decode("utf-8", errors="replace").strip()[-500:] or f"exit code {result.returncode}"
        raise VidgenError(f"cannot read sound file {path}: {details}")
    samples = np.frombuffer(result.stdout, dtype="<f4").astype(np.float32)
    if not samples.size:
        raise VidgenError(f"cannot read sound file {path}: no audio samples")
    return samples


def decode_gray_frames(path: Path, width: int, fps: float, end: float) -> np.ndarray:
    """The video ``path`` up to ``end`` seconds as grey frames ``(n, height, width)`` (uint8),
    ``fps`` frames a second, scaled to ``width`` px (the height keeps the aspect, rounded to
    even); decoded by the ``ffmpeg`` executable."""
    info = probe(path)
    height = max(2, 2 * round(width * info.height / info.width / 2))
    result = subprocess.run(
        [find_ffmpeg(), "-hide_banner", "-nostdin", "-v", "error", "-t", f"{end:.6f}", "-i", str(path), "-an",
         "-vf", f"fps={fps:g},scale={width}:{height}", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"],
        capture_output=True,
    )
    if result.returncode != 0:
        details = result.stderr.decode("utf-8", errors="replace").strip()[-500:] or f"exit code {result.returncode}"
        raise VidgenError(f"cannot read video file {path}: {details}")
    return np.frombuffer(result.stdout, dtype=np.uint8).reshape(-1, height, width)


@dataclass(frozen=True)
class VideoInfo:
    """What the pipeline needs to know about a rendered scene file."""

    width: int
    height: int
    fps: Fraction
    duration: float  # of the video stream, in seconds


def probe(path: Path) -> VideoInfo:
    """Read the resolution, frame rate and video-stream duration of ``path``.

    The rate is the stream's nominal one (``r_frame_rate``): Manim joins a scene from partial
    movies whose timestamps make the *average* rate drift (15.0003 for 15 fps), which put the
    duration a fraction of a millisecond off ``frames / fps`` per scene."""
    try:
        with av.open(str(path)) as container:
            video = container.streams.video[0]
            fps = Fraction(video.guessed_rate or video.average_rate or 0)
            if video.frames and fps:
                duration = float(video.frames / fps)
            elif video.duration is not None and video.time_base is not None:
                duration = float(video.duration * video.time_base)
            elif container.duration is not None:
                duration = container.duration / av.time_base
            else:
                raise ValueError("no duration information")
            return VideoInfo(
                width=video.codec_context.width,
                height=video.codec_context.height,
                fps=fps,
                duration=duration,
            )
    except (OSError, ValueError, IndexError, av.error.FFmpegError) as exc:
        raise VidgenError(f"cannot read video file {path}: {exc}") from None


def color_tags(matrix: int) -> tuple[str, ...]:
    """Output options writing the colours of the pictures into the H.264 stream (also of a stream
    copy; no pixel changes): BT.709 primaries and transfer, and the ``matrix`` that turned RGB into
    YUV (:data:`~vidgen.render.encode_colors.BT709_MATRIX` or ``BT601_MATRIX``). Players take an
    untagged HD video for BT.709. A bitstream filter, because newer FFmpegs ignore ``-colorspace``
    when a filter graph is encoded."""
    return ("-bsf:v", f"h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients={matrix}")


def color_matrix(video: Path) -> int | None:
    """The matrix of the H.264 file ``video``: BT.709 when its stream says so, else BT.601 (what an
    untagged one was encoded with). ``None``: its own tags are left alone, as a ``manim.cfg`` can
    choose another codec, which :func:`color_tags` cannot tag, or RGB H.264. An unreadable file
    counts as BT.601: ffmpeg reports it."""
    try:
        with av.open(str(video)) as container:
            codec = container.streams.video[0].codec_context
            name, matrix = codec.name, int(codec.colorspace)
    except (OSError, ValueError, IndexError, av.error.FFmpegError):
        return BT601_MATRIX
    if name != "h264" or matrix not in (BT709_MATRIX, 2, 5, BT601_MATRIX):   # 2: unspecified, 5: BT.601 for PAL
        return None
    return BT709_MATRIX if matrix == BT709_MATRIX else BT601_MATRIX


def copy_color_tags(video: Path) -> tuple[str, ...]:
    """:func:`color_tags` for a stream copy, or an encode without a change of colour, of ``video``
    (nothing for a file whose tags are left alone)."""
    matrix = color_matrix(video)
    return color_tags(matrix) if matrix is not None else ()


def tag_scene(ffmpeg: str, movie: Path, dst: Path, matrix: int) -> None:
    """Move ``movie``, a scene as Manim wrote it, with pictures of the colour ``matrix``, to ``dst``
    with that matrix written into it (:func:`color_tags`; another codec keeps its own tags)."""
    if color_matrix(movie) is None:
        shutil.move(str(movie), str(dst))
        return
    _write_video(ffmpeg, ["-i", str(movie), "-map", "0", "-c", "copy", *color_tags(matrix)], dst, f"writing {dst.name}")
    remove_file(movie)


def _common_matrix(ffmpeg: str, videos: list[Path], work_dir: Path) -> tuple[list[Path], int | None]:
    """The ``videos`` of a join, all with one colour matrix, and that matrix (``None``: files whose
    tags are left alone). Scenes rendered before others were encoded with BT.709 are converted to it
    into ``work_dir``, with the same frames: one film cannot say two matrices."""
    matrices = [color_matrix(video) for video in videos]
    if BT709_MATRIX not in matrices:
        return videos, None if None in matrices else BT601_MATRIX
    same = []
    for k, (video, matrix) in enumerate(zip(videos, matrices)):
        if matrix != BT709_MATRIX:
            part = work_dir / f"bt709_{k}.mp4"
            _convert_scene(ffmpeg, video, part)
            video = part
        same.append(video)
    return same, BT709_MATRIX


def _convert_scene(ffmpeg: str, video: Path, dst: Path) -> None:
    """Encode the pictures of the BT.601 ``video`` with the BT.709 matrix: the same frames, frame
    rate and time base (the concat demuxer needs one time base)."""
    with av.open(str(video)) as container:
        time_base = container.streams.video[0].time_base
    fps = probe(video).fps
    run_ffmpeg(
        ffmpeg,
        ["-i", str(video), "-an", "-vf",
         # the flags: without them a colour is up to two levels off, next to a scene that is not
         f"setpts=N/({fps})/TB,scale=in_color_matrix=bt601:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int+full_chroma_inp,format=yuv420p",
         "-r", str(fps), "-c:v", "libx264", *CONVERTED_QUALITY, *color_tags(BT709_MATRIX),
         "-video_track_timescale", str(time_base.denominator), str(dst)],
        f"converting the colours of {video.name}",
    )


def pad_audio(ffmpeg: str, src: Path | None, dst: Path, samples: int) -> None:
    """Write ``dst``: a 48 kHz stereo PCM WAV of exactly ``samples`` samples.

    It holds ``src`` (Manim's uncompressed mix of the scene's sounds) padded with silence or
    trimmed to that length, or pure silence when ``src`` is ``None``. PCM keeps every sample, so
    concatenating these files cannot drift (AAC segments would each add encoder priming).
    """
    fmt = f"aformat=sample_fmts=s16:sample_rates={AUDIO_RATE}:channel_layouts=stereo"
    trim = f"apad=whole_len={samples},atrim=end_sample={samples}"
    if src is not None:
        inputs = ["-i", str(src)]
        graph = f"aresample={AUDIO_RATE},{fmt},{trim}"
    else:
        inputs = ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
        graph = f"{fmt},{trim}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(ffmpeg, [*inputs, "-af", graph, "-c:a", "pcm_s16le", str(dst)], f"padding the audio for {dst.name}")


def concat_quote(path: str) -> str:
    """Quote a path for an ffmpeg concat list: ``'...'`` with each ``'`` written as ``'\\''``."""
    return "'" + path.replace("'", "'\\''") + "'"


def write_concat_list(files: list[Path], list_file: Path, durations: list[float] | None = None, repeat_last: bool = True) -> None:
    """Write an ffmpeg concat list (UTF-8). Entries are quoted absolute paths, because ffmpeg
    resolves relative ones as URLs and cuts the folder at a ``#`` or ``?``; read it with ``-safe 0``.

    ``durations`` (seconds, one per file): the next file starts that long after the file before
    it. ``repeat_last`` lists the last file once more, as the concat demuxer ignores the last
    entry's duration: stills need it, videos (which end by themselves) must not have it."""
    lines = []
    for k, f in enumerate(files):
        lines.append(f"file {concat_quote(f.resolve().as_posix())}\n")
        if durations is not None:
            lines.append(f"duration {durations[k]:.6f}\n")
    if durations is not None and repeat_last and lines:
        lines.append(lines[-2])
    list_file.parent.mkdir(parents=True, exist_ok=True)
    list_file.write_text("".join(lines), encoding="utf-8")


def constant_rate(frames: int, fps: int) -> str:
    """Filters making a video input exactly ``frames`` frames at ``fps``, starting at 0, in the
    ``AVTB`` time base, with its frame rate set on the link, the same on every FFmpeg (Step 64). ``xfade`` refuses an input without a frame rate, and FFmpeg 7.0 / 7.1's
    ``setpts`` clears it ("1/0 is invalid"), so ``fps`` sets it after the ``setpts``. FFmpeg 4.4 /
    5.1's ``fps`` drops the last frame (their end of stream is at its timestamp), so ``tpad``
    first adds a copy of it and ``trim`` cuts the count back."""
    return f"tpad=stop=1:stop_mode=clone,setpts=PTS-STARTPTS,fps={fps},trim=end_frame={frames},settb=AVTB"


def crossfade_graph(runs: list[int], crossfades: list[int], fps: int, kinds: list[str] | None = None) -> tuple[list[str], str]:
    """The filter graph blending video inputs ``0 .. len(runs) - 1`` (``runs[k]`` frames each)
    with a transition of ``crossfades[k - 1]`` frames between input ``k - 1`` and ``k``: its
    filters and the output label. ``kinds[k - 1]`` is the ``xfade`` transition (default ``fade``;
    ``slideleft``, ``wipeup``... for a push or wipe). Each transition starts half
    a frame before its first shared frame, so the progress at shared frame ``j`` is ``(j + 0.5) /
    n`` (symmetric; the middle frame of an odd crossfade is 50/50) and the output has exactly
    ``sum(runs) - sum(crossfades)`` frames.

    Each input becomes exactly ``runs[k]`` frames at a constant ``fps`` (:func:`constant_rate`)."""
    graph = [f"[{k}:v]{constant_rate(n, fps)}[r{k}]" for k, n in enumerate(runs)]
    label, length = "r0", runs[0]
    for k in range(1, len(runs)):
        n = crossfades[k - 1]
        kind = kinds[k - 1] if kinds else "fade"
        graph.append(f"[{label}][r{k}]xfade=transition={kind}:duration={n / fps:.6f}:offset={(length - n - 0.5) / fps:.6f}[x{k}]")
        label, length = f"x{k}", length + runs[k] - n
    return graph, label


def overlay_graph(label: str, clips: list[tuple[int, int]], fps: int, matrix: int = BT601_MATRIX) -> tuple[list[str], str]:
    """Filters drawing RGBA clips over the video labelled ``label``: ``clips`` are ``(input
    index, first output frame)``; each clip's frame ``j`` lands exactly on output frame
    ``start + j`` (shifted half a frame early, so rounding cannot move it), and the video passes
    unchanged outside the clips (the clips end with a transparent frame,
    :class:`vidgen.overlay_layer.RgbaClip`). ``matrix``: the video's colour matrix (BT.601 is what
    ``overlay`` itself converts a clip with)."""
    convert = ",scale=out_color_matrix=bt709,format=yuva444p" if matrix == BT709_MATRIX else ""
    graph = []
    for k, (index, start) in enumerate(clips):
        graph.append(f"[{index}:v]settb=AVTB,setpts=PTS-STARTPTS+{(start - 0.5) / fps:.6f}/TB{convert}[c{k}]")
        graph.append(f"[{label}][c{k}]overlay=eof_action=pass:format=yuv444[o{k}]")
        label = f"o{k}"
    return graph, label


def join(
    ffmpeg: str,
    videos: list[Path],
    audios: list[Path],
    dst: Path,
    work_dir: Path,
    sfx: Path | None = None,
    mix: Path | None = None,
    crossfades: list[int] | None = None,
    frames: list[int] | None = None,
    fps: int | None = None,
    kinds: list[str] | None = None,
    overlays: list[tuple[Path, int]] | None = None,
    metadata: Path | None = None,
    language: str | None = None,
    audio_bitrate: str = AUDIO_BITRATE,
    crf: int | None = None,
    keyframes: Sequence[int] = (),
) -> None:
    """Concatenate ``videos`` (stream copy, video only) and ``audios`` (PCM, encoded once to AAC
    at ``audio_bitrate``) into ``dst`` with the concat demuxer. ``language``: an ISO 639-2 code (``por``) written as
    the audio stream's ``language`` tag.

    ``sfx``: a WAV as long as the whole video (the sound effects track), added
    sample for sample to the concatenated audio (``amix`` without normalising: both keep their
    levels) before encoding. ``mix``: the finished mix of the whole video, used
    as the audio instead of ``audios`` and ``sfx``.

    ``frames`` (each video's frame count, as in its file) and ``fps``: each video starts when the
    pictures before it end, also where a video's own audio is longer than its pictures.

    ``crossfades``: per boundary between ``videos[i]`` and ``videos[i + 1]``,
    the frames they overlap (0: a cut), with ``frames`` and ``fps``.
    With any crossfade, the scenes joined by cuts are concatenated into runs and the runs blended
    with ffmpeg's ``xfade``, so the video is encoded once (H.264, CRF :data:`VIDEO_CRF`) instead
    of stream-copied. ``kinds``: the ``xfade`` transition per boundary (default ``fade``; a push
    / wipe slides or wipes). Videos of two colour matrices are first converted to BT.709
    (:func:`_common_matrix`). ``overlays``: RGBA clips ``(path, first output
    frame)`` drawn over the joined pictures (the overlays of frames a push / wipe moves).

    ``crf``: encode the video once at this quality, also without crossfades (with ``frames`` and
    ``fps``), with a keyframe at each of the frames ``keyframes`` (:func:`keyframe_options`).

    ``metadata``: an FFMETADATA file whose global tags and chapters become the output's
    (the MP4 muxer stores the chapters as a chapter track plus a Nero ``chpl``
    list); without it the output keeps FFmpeg's defaults.

    ``dst`` is written via a temporary file next to it and replaced at the end, so a failed join
    never leaves a truncated output. If ``dst`` cannot be replaced (on Windows: it is open in a
    video player), the joined video is kept as ``<name>.partial.mp4`` and the error says so.
    """
    audio_list = work_dir / "audio_concat.txt"
    write_concat_list(audios, audio_list)
    videos, matrix = _common_matrix(ffmpeg, videos, work_dir)
    if frames is not None and len(frames) != len(videos):
        raise VidgenError(f"joining {len(videos)} videos needs every video's frame count, got {len(frames)}")
    # each picture's own length: a scene's AAC can end after its picture, and the demuxer would wait for it
    seconds = [n / fps for n in frames] if frames is not None and fps is not None else None
    graph: list[str] = []
    if (crossfades and any(crossfades)) or overlays or crf is not None:
        crossfades = crossfades or [0] * (len(videos) - 1)
        if frames is None or fps is None or seconds is None or len(crossfades) != len(videos) - 1:
            raise VidgenError("joining with crossfades or a crf needs every video's frame count and the frame rate")
        matrix = matrix or BT601_MATRIX   # what the graph converts RGB with
        groups: list[list[int]] = [[0]]
        for i in range(1, len(videos)):
            if crossfades[i - 1]:
                groups.append([i])
            else:
                groups[-1].append(i)
        inputs: list[str] = []
        for k, group in enumerate(groups):
            run_list = work_dir / f"video_concat_{k}.txt"
            write_concat_list([videos[i] for i in group], run_list, [seconds[i] for i in group], repeat_last=False)
            inputs += ["-f", "concat", "-safe", "0", "-i", str(run_list)]
        runs = [sum(frames[i] for i in group) for group in groups]
        blends_at = [crossfades[g[0] - 1] for g in groups[1:]]
        kinds_at = [kinds[g[0] - 1] for g in groups[1:]] if kinds else None
        if len(groups) > BLEND_BATCH:   # many runs: blended a batch at a time (memory)
            inputs, runs, blends_at, kinds_at = _blend_batches(ffmpeg, inputs, runs, blends_at, kinds_at, fps, work_dir, matrix)
        blends, label = crossfade_graph(runs, blends_at, fps, kinds_at)
        video_inputs = inputs.count("-i")
        graph += blends
        for clip, _ in overlays or []:
            inputs += ["-i", str(clip)]
        drawn, label = overlay_graph(label, [(video_inputs + k, start) for k, (_, start) in enumerate(overlays or [])], fps, matrix)
        graph += drawn
        quality = ["-crf", VIDEO_CRF] if crf is None else ["-crf", str(crf), *keyframe_options(keyframes, fps)]
        video_map, video_codec = f"[{label}]", ["-c:v", "libx264", *quality, "-pix_fmt", "yuv420p", *color_tags(matrix)]
        first_audio = video_inputs + len(overlays or [])
    else:
        video_list = work_dir / "video_concat.txt"
        write_concat_list(videos, video_list, seconds, repeat_last=False)
        inputs = ["-f", "concat", "-safe", "0", "-i", str(video_list)]
        video_map, video_codec, first_audio = "0:v:0", ["-c:v", "copy", *(color_tags(matrix) if matrix else ())], 1
    audio_inputs, audio_graph, audio_map = _audio_inputs(audio_list, first_audio, sfx, mix)
    inputs += audio_inputs
    graph += audio_graph
    tagging: list[str] = []
    if metadata is not None:
        index = inputs.count("-i")
        inputs += ["-f", "ffmetadata", "-i", str(metadata)]
        tagging = ["-map_metadata", str(index), "-map_chapters", str(index)]
    if language is not None:
        tagging += ["-metadata:s:a:0", f"language={language}"]
    filters = ["-filter_complex", ";".join(graph)] if graph else []
    try:
        _write_video(
            ffmpeg,
            [
                *inputs,
                *filters,
                "-map", video_map, "-map", audio_map,
                *video_codec, "-c:a", "aac", "-b:a", audio_bitrate, "-ar", str(AUDIO_RATE),
                *tagging,
                "-movflags", "+faststart",
            ],
            dst,
            f"joining the scenes into {dst.name}",
        )
    finally:
        for part in (*work_dir.glob("blend_*.mp4"), *work_dir.glob("bt709_*.mp4")):   # of :func:`_blend_batches`, :func:`_common_matrix`
            part.unlink(missing_ok=True)


#: Most runs (scenes joined by cuts) one ``xfade`` graph blends: every input is open at once and
#: the graph holds frames of each, so 48 crossfaded 1080p scenes took over 3 GB.
#: More are blended a batch at a time into lossless intermediate videos, then those.
BLEND_BATCH = 8
#: The intermediate videos' encoding: lossless H.264 (the same pictures as one graph gives).
LOSSLESS_CODEC: tuple[str, ...] = ("-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p")


def copy_first_frames(ffmpeg: str, src: Path, dst: Path, frames: int) -> None:
    """Write ``dst``: the first ``frames`` pictures of the video ``src``, lossless and without sound."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    matrix = color_matrix(src)
    tags = color_tags(matrix) if matrix is not None else ()
    run_ffmpeg(ffmpeg, ["-i", str(src), "-an", "-frames:v", str(frames), *LOSSLESS_CODEC, *tags, str(dst)], f"cutting the end of {src.name}")


def _blend_batches(
    ffmpeg: str, inputs: list[str], runs: list[int], blends: list[int], kinds: list[str] | None, fps: int, work_dir: Path, matrix: int,
) -> tuple[list[str], list[int], list[int], list[str] | None]:
    """Blend the runs (``inputs``: the same number of arguments for each, ``runs`` frames, the
    ``blends`` and ``kinds`` between them) :data:`BLEND_BATCH` at a time into lossless videos in
    ``work_dir``, tagged with their colour ``matrix``: the inputs, runs, blends and kinds of those
    videos (the blends between batches are left for the final graph, so the output has the same
    frames)."""
    per_input = len(inputs) // len(runs)
    out_inputs: list[str] = []
    out_runs: list[int] = []
    out_blends: list[int] = []
    out_kinds: list[str] = []
    for start in range(0, len(runs), BLEND_BATCH):
        end = min(start + BLEND_BATCH, len(runs))
        part = work_dir / f"blend_{start // BLEND_BATCH}.mp4"
        graph, label = crossfade_graph(runs[start:end], blends[start:end - 1], fps, kinds[start:end - 1] if kinds else None)
        run_ffmpeg(
            ffmpeg,
            [*inputs[start * per_input:end * per_input], "-filter_complex", ";".join(graph), "-map", f"[{label}]",
             *LOSSLESS_CODEC, *color_tags(matrix), str(part)],
            f"blending scenes {start + 1}-{end} of the video",
        )
        if start:
            out_blends.append(blends[start - 1])
            out_kinds.append(kinds[start - 1] if kinds else "fade")
        out_inputs += ["-i", str(part)]
        out_runs.append(sum(runs[start:end]) - sum(blends[start:end - 1]))
    return out_inputs, out_runs, out_blends, out_kinds if kinds else None


def _audio_inputs(audio_list: Path, first: int, sfx: Path | None, mix: Path | None) -> tuple[list[str], list[str], str]:
    """The audio inputs of a join (numbered from ``first``), their filters and the ``-map`` of
    the audio: ``mix`` alone, else the scene WAVs of the concat list ``audio_list`` (plus ``sfx``,
    summed sample for sample)."""
    if mix is not None:
        return ["-i", str(mix)], [], f"{first}:a:0"
    if sfx is None:
        return ["-f", "concat", "-safe", "0", "-i", str(audio_list)], [], f"{first}:a:0"
    return (
        ["-f", "concat", "-safe", "0", "-i", str(audio_list), "-i", str(sfx)],
        [f"[{first}:a][{first + 1}:a]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]"],
        "[mix]",
    )


def keyframe_options(frames: Sequence[int], fps: int) -> list[str]:
    """Output options that start a new group of pictures at each of the ``frames`` of an encoded
    video: a copy can start there (``vidgen export clip --scene``). Half a frame early, so that
    rounding cannot move one."""
    times = ",".join(f"{(frame - 0.5) / fps:.6f}" for frame in frames if frame > 0)
    return ["-force_key_frames", times] if times else []


@contextmanager
def replacing_video(dst: Path) -> Iterator[Path]:
    """The file ``<dst stem>.partial<suffix>`` to write, which replaces ``dst`` at the end of the
    block, so a failure never leaves a truncated ``dst``; if ``dst`` cannot be replaced (open in a
    player on Windows) the error names the partial file, which is kept."""
    tmp = dst.with_name(f"{dst.stem}.partial{dst.suffix}")
    remove_file(tmp)   # else the ffmpeg of a killed vidgen could still write into the new file
    try:
        yield tmp
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    try:
        replace_file(tmp, dst)
    except VidgenError as exc:
        raise VidgenError(f"{exc}\nthe new video was saved as {tmp}") from None


def _write_video(ffmpeg: str, args: list[str], dst: Path, what: str) -> None:
    """Run ffmpeg with ``args`` writing ``dst`` (:func:`replacing_video`)."""
    with replacing_video(dst) as tmp:
        run_ffmpeg(ffmpeg, [*args, str(tmp)], what)


#: Encoding of an animatic's held stills: x264 tuned for still pictures.
STILLS_CODEC: tuple[str, ...] = ("-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "20", "-pix_fmt", "yuv420p")


def join_stills(
    ffmpeg: str,
    stills: list[Path],
    durations: list[float],
    frames: int,
    fps: int,
    audios: list[Path],
    dst: Path,
    work_dir: Path,
    sfx: Path | None = None,
    mix: Path | None = None,
    language: str | None = None,
) -> None:
    """Write ``dst``: the PNG ``stills`` each shown for its ``durations`` (seconds), exactly
    ``frames`` frames at ``fps``, with the audio of :func:`join` (``audios``, ``sfx``, ``mix``
    as there). Lists go into ``work_dir``; ``dst`` is replaced only when complete."""
    still_list = work_dir / "stills_concat.txt"
    write_concat_list(stills, still_list, durations)
    audio_list = work_dir / "audio_concat.txt"
    write_concat_list(audios, audio_list)
    audio_inputs, graph, audio_map = _audio_inputs(audio_list, 1, sfx, mix)
    # tpad: the last still lasts to the end even where the demuxer cut its final frame short
    graph.insert(0, f"[0:v]fps={fps},tpad=stop_mode=clone:stop={fps},scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709,format=yuv420p[v]")
    tagging = ["-metadata:s:a:0", f"language={language}"] if language is not None else []
    _write_video(
        ffmpeg,
        [
            "-f", "concat", "-safe", "0", "-i", str(still_list),
            *audio_inputs,
            "-filter_complex", ";".join(graph),
            "-map", "[v]", "-map", audio_map,
            "-frames:v", str(frames),
            *STILLS_CODEC, *color_tags(BT709_MATRIX), "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", str(AUDIO_RATE),
            *tagging,
            "-movflags", "+faststart",
        ],
        dst,
        f"making the animatic {dst.name}",
    )
