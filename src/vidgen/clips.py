"""Video clips inside a scene (exported by ``vidgen.api``): the frames of an mp4 / mov / webm file
shown by a Manim mobject while the scene renders, and the clip's sound for the scene's mix.

- :func:`probe_clip` reads a clip's size, frame rate, length and whether it has sound
  (:class:`ClipInfo`), decoding only its first frame.
- :class:`ClipTiming` maps playback time (seconds since the clip started playing) to a time in
  the file: ``trim`` start/end, ``speed`` and ``loop`` (else the last frame holds).
- :class:`ClipMobject` is an ``ImageMobject`` whose picture is the clip's frame at the scene's
  current time. Frames are decoded one by one with PyAV as the render reaches them, scaled once
  by FFmpeg to the size shown on screen (cropped for ``cover``), and never all held in memory.
  It fades, dims, tints, moves and zooms like any image: the pixels Manim's animations change
  are a 1 x 2 *modulation* (a black and a white pixel), applied to each frame as an affine map,
  so ``FadeIn``, the ``dim`` / ``highlight`` actions and Manim's ``set_opacity`` keep working
  on a moving picture.
- :func:`clip_audio` writes the clip's sound as it plays in the scene (trimmed, at its speed,
  looped, at a volume, faded out at the end) to a WAV that ``NarratedScene.add_sound`` mixes
  under the narration.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import av
import numpy as np
from manim import ImageMobject, config
from PIL import Image as PILImage

from vidgen.browser.frames_clip import ALPHA_TITLE
from vidgen.errors import VidgenError
from vidgen.hdr import BT2020_MATRIX, HDR_TRANSFERS, UNSTATED, standard_colours
from vidgen.media_check import disguise
from vidgen.redact import MIN_BLOCK, RedactedArea, redact_pixels
from vidgen.render.encode_colors import rgb_options
from vidgen.render.ffmpeg import AUDIO_RATE, find_ffmpeg, run_ffmpeg

#: File types accepted as clips (anything PyAV decodes works; these are checked by validate).
CLIP_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
#: Slowest and fastest playback speeds (FFmpeg's ``atempo`` chains cover this range).
MIN_SPEED, MAX_SPEED = 0.25, 4.0
#: How far before a part's ``end`` its last shown moment is (seconds; less than a frame at
#: 200 fps, more than the reader's frame-time tolerance), so the frame at ``end`` never shows.
END_GAP = 5e-3
#: How far a redacted area grows each way: pixels of the frame shown, and pixels of the file
#: (scaling and the file's coarser colour samples blend that many neighbours).
REDACT_MARGIN, REDACT_FILE_MARGIN = 2.0, 4.0
#: The modulation of a clip shown as it is: black stays black, white stays white, opaque.
_IDENTITY = np.array([[[0, 0, 0, 255], [255, 255, 255, 255]]], dtype=np.uint8)


@dataclass(frozen=True)
class ClipInfo:
    """What a clip file holds: picture size in pixels as a player shows it (turned by the file's
    rotation, its width scaled to square pixels), frames per second, length in seconds (from
    the file's first moment, picture or sound, to the end of its video), whether it has a sound
    stream and its channel count (0: no sound or not stated), and the kind of HDR of its picture
    (``HLG``, ``PQ``; ``None``: standard colours)."""

    width: int
    height: int
    fps: float
    duration: float
    audio: bool
    channels: int = 0
    hdr: str | None = None

    @property
    def aspect(self) -> float:
        """Width / height of the picture."""
        return self.width / self.height


def _display_matrix(frame: Any) -> tuple[int, int, int, int]:
    """The 2 x 2 part ``(a, b, c, d)`` of the frame's display matrix (how a player turns and
    mirrors the picture); the identity when the file states none."""
    # not frame.rotation: it gives a wrong angle for mirrored pictures
    data = frame.side_data.get("DISPLAYMATRIX")
    if data is None:
        return (1, 0, 0, 1)
    values = np.frombuffer(bytes(data), dtype="<i4")
    return (int(values[0]), int(values[1]), int(values[3]), int(values[4]))


def _swaps_axes(matrix: tuple[int, int, int, int]) -> bool:
    """Whether a display matrix turns the picture by 90 or 270 degrees (mirrored or not)."""
    a, b, _, d = matrix
    return a == 0 and d == 0 and b != 0


def _orient(pixels: np.ndarray, matrix: tuple[int, int, int, int]) -> np.ndarray:
    """``pixels`` (rows, columns, ...) as a player shows them; a view. Angles that are not a
    multiple of 90 degrees are left as they are."""
    a, b, c, d = matrix
    if _swaps_axes(matrix):
        pixels = pixels.swapaxes(0, 1)
        mirror, flip = c < 0, b < 0
    elif b == 0 and c == 0:
        mirror, flip = a < 0, d < 0
    else:
        return pixels
    return pixels[:: -1 if flip else 1, :: -1 if mirror else 1]


def _color_code(frame: Any, stream: Any, name: str) -> int | None:
    """The H.273 code ``name`` (``color_trc``, ``color_primaries``) of a decoded frame; an older PyAV
    gives it only for the stream."""
    return getattr(frame, name, getattr(stream.codec_context, name, None))


def _hdr_transfer(frame: Any, stream: Any) -> str | None:
    """``HLG`` or ``PQ`` when the frame's picture is HDR, else ``None``."""
    return HDR_TRANSFERS.get(_color_code(frame, stream, "color_trc"))


def _rgb48(frame: Any, width: int, height: int) -> np.ndarray:
    """The HDR frame scaled to ``width`` x ``height``, 16 bits per colour (rows, columns, RGB). Read
    from its plane: ``to_ndarray`` of an older PyAV does not know this format."""
    if frame.colorspace == UNSTATED:   # FFmpeg would take the matrix of standard-definition video
        frame.colorspace = BT2020_MATRIX
    scaled = frame.reformat(width=width, height=height, format="rgb48le")
    plane = scaled.planes[0]
    lines = np.frombuffer(plane, dtype=np.uint8).reshape(height, plane.line_size)
    return lines[:, : width * 6].copy().view("<u2").reshape(height, width, 3)


def _stream_start(stream: Any) -> float:
    """The file time (seconds) at which ``stream`` starts, 0 when the file does not state it."""
    if stream.start_time is None or stream.time_base is None:
        return 0.0
    return float(stream.start_time * stream.time_base)


def _is_matroska(container: Any) -> bool:
    """Whether the file is MKV or WebM."""
    return "matroska" in container.format.name


def _picture_start(container: Any) -> float:
    """The file time (seconds) of the first picture. In MKV / WebM it reads the first packet, so
    seek before decoding."""
    stream = container.streams.video[0]
    if _is_matroska(container):  # with large pictures FFmpeg states no start, or the sound's
        for packet in container.demux(stream):
            if packet.pts is not None and packet.time_base is not None:
                return float(packet.pts * packet.time_base)
    return _stream_start(stream)


def _container_start(container: Any) -> float:
    """The file time (seconds) of the clip's first moment, from which its picture and sound count:
    not 0 in a cut made with ``ffmpeg -copyts``. Seek before decoding (:func:`_picture_start`)."""
    if container.start_time is None:
        return _picture_start(container)
    start = container.start_time / av.time_base
    if start < 0:  # an encoder's silence before the sound does not delay the picture
        return min(0.0, _picture_start(container))
    return start


def probe_clip(path: Path) -> ClipInfo:
    """Read a clip's :class:`ClipInfo` with PyAV (container metadata and the first frame, which
    holds the rotation). Raises :class:`VidgenError` when it is not a video."""
    try:
        with av.open(str(path)) as container:
            if not container.streams.video:
                raise VidgenError(f"{path.name} has no video stream")
            stream = container.streams.video[0]
            rate = stream.average_rate or stream.guessed_rate or 0
            fps = float(rate) if rate else 0.0
            start = _container_start(container)
            duration = 0.0
            if stream.duration is not None and stream.time_base is not None and not _is_matroska(container):
                # a cut's stated length can miss its last frames, or count from file time 0
                if stream.duration > 0 and start == 0:
                    # a picture that starts after the sound also ends that much later
                    duration = float(stream.duration * stream.time_base) + max(_stream_start(stream), 0.0)
            elif container.duration is not None:  # Matroska / WebM state the file time of the end
                duration = container.duration / av.time_base - start
            if duration <= 0 or start != 0:
                last = start
                container.seek(min(0, round(start * av.time_base)))
                for packet in container.demux(stream):
                    if packet.pts is not None and packet.time_base is not None:
                        last = max(last, float((packet.pts + (packet.duration or 0)) * packet.time_base))
                duration = max(duration, last - start)
            width, height = stream.codec_context.width, stream.codec_context.height
            if stream.sample_aspect_ratio:
                width = round(width * stream.sample_aspect_ratio)
            container.seek(0)  # reading the length may have used up the packets
            first = next(container.decode(stream), None)
            if first is not None and _swaps_axes(_display_matrix(first)):
                width, height = height, width
            hdr = None if first is None else _hdr_transfer(first, stream)
            audio = bool(container.streams.audio)
            channels = int(container.streams.audio[0].channels or 0) if audio else 0
    except av.error.FFmpegError as exc:
        raise VidgenError(f"cannot read video {path.name}: {disguise(path) or exc}") from None
    except OSError as exc:
        raise VidgenError(f"cannot read video {path}: {exc}") from None
    if width <= 0 or height <= 0 or duration <= 0:
        raise VidgenError(f"cannot read video {path.name}: no picture size or length")
    return ClipInfo(int(width), int(height), fps or 25.0, duration, audio, channels, hdr)


@dataclass(frozen=True)
class ClipTiming:
    """Which part of a clip plays and how: from ``start`` to ``end`` (seconds in the file) at
    ``speed``; when that is over it starts again (``loop``) or its last frame holds."""

    start: float
    end: float
    speed: float = 1.0
    loop: bool = False

    @property
    def span(self) -> float:
        """Seconds of the file that play (``end - start``)."""
        return self.end - self.start

    @property
    def length(self) -> float:
        """Seconds one pass takes on screen (``span / speed``)."""
        return self.span / self.speed

    def source_time(self, played: float) -> float:
        """The time in the file shown ``played`` seconds after the clip started playing (never
        the ``end`` itself: the last frame before it)."""
        t = round(max(played, 0.0) * self.speed, 6)  # frame times are sums of 1/fps: 2.0 not 1.9999999
        if self.loop and self.span > 0:
            t = math.fmod(t, round(self.span, 6))
        return self.start + min(t, max(self.span - END_GAP, 0.0))


class SourceTiming(Protocol):
    """What a clip shows when: a :class:`ClipTiming`, or parts one after another (``vidgen.clip_pace``)."""

    def source_time(self, played: float) -> float:
        """The time in the file shown ``played`` seconds after the clip started playing."""


def cover_crop(aspect: float, box_aspect: float, focus: tuple[float, float] = (0.5, 0.5)) -> tuple[float, float, float, float]:
    """The part ``(x, y, w, h)`` (fractions from the top-left corner) of a picture of ``aspect``
    (width / height) that fills a box of ``box_aspect``, its excess cut so that the point ``focus``
    is as near the part's middle as the picture's edges allow (default: equally from both sides)."""
    if box_aspect > aspect:  # wider box: cut top and bottom
        h = aspect / box_aspect
        return (0.0, min(max(focus[1] - h / 2, 0.0), 1 - h), 1.0, h)
    w = box_aspect / aspect
    return (min(max(focus[0] - w / 2, 0.0), 1 - w), 0.0, w, 1.0)


class FrameTreatment(Protocol):
    """A change to a clip's frames that depends on how long the clip has played (e.g. the
    colour match of ``vidgen.clip_join``); set as ``ClipMobject.playback.treatment``."""

    def state(self, played: float) -> Hashable | None:
        """What the treatment does ``played`` seconds after the clip started (``None``: nothing,
        the frame shows as decoded). Equal states give equal pictures from equal frames."""

    def apply(self, frame: np.ndarray, state: Hashable) -> np.ndarray:
        """``frame`` (RGBA, uint8) treated as ``state`` says, as a new array."""


def fit_speed(span: float, window: float, low: float = 0.5, high: float = 2.0) -> float:
    """The speed that makes ``span`` seconds of clip last ``window`` seconds, kept within
    ``[low, high]`` (so a clip is never sped up or slowed down beyond recognition)."""
    if window <= 0:
        return high
    return float(min(high, max(low, span / window)))


def clip_timing(params: Any, info: ClipInfo, window: float) -> ClipTiming:
    """The part of the clip a scene with ``params`` plays and how: the trim, the speed (fitted
    to ``window`` seconds with ``fit_duration``) and the loop."""
    start, end = params.trim if params.trim is not None else (0.0, info.duration)
    end = min(end, info.duration)
    speed = fit_speed(end - start, window, *params.fit_range) if params.fit_duration else params.speed
    return ClipTiming(start, end, speed, params.loop)


def atempo_chain(speed: float) -> list[str]:
    """FFmpeg ``atempo`` filters whose product is ``speed`` (each factor within 0.5–2)."""
    filters: list[str] = []
    rest = speed
    while rest > 2.0 + 1e-9:
        filters.append("atempo=2.0")
        rest /= 2.0
    while rest < 0.5 - 1e-9:
        filters.append("atempo=0.5")
        rest /= 0.5
    if abs(rest - 1.0) > 1e-9 or not filters:
        filters.append(f"atempo={rest:.6f}")
    return filters


def _sound_start(path: Path) -> float:
    """Seconds from the clip's first moment to the start of its sound stream."""
    with av.open(str(path)) as container:
        return _stream_start(container.streams.audio[0]) - _container_start(container)


def clip_audio(path: Path, out: Path, timing: ClipTiming, *, length: float, volume: float = 1.0, fade: float = 0.5) -> bool:
    """Write the clip's sound as it plays for ``length`` seconds in a scene to the WAV ``out``
    (48 kHz stereo): ``timing``'s part of the file at its speed (pitch kept), looped when it
    loops (else silence after one pass), at ``volume`` (linear, 1 = as recorded), fading out
    over the last ``fade`` seconds of ``length``. Sound that starts after the picture stays that
    late; a part without sound is silent. Mono sound plays at full level on both channels
    (like the narration; FFmpeg's own upmix would put it 3 dB down). Returns ``False`` (writing
    nothing) when the file has no sound."""
    info = probe_clip(path)
    if not info.audio:
        return False
    one_pass = max(1, round(timing.length * AUDIO_RATE))
    lead = min(max(0, round((_sound_start(path) - timing.start) / timing.speed * AUDIO_RATE)), one_pass)
    graph = [
        f"atrim=start={timing.start:.6f}:end={timing.end:.6f}",
        "asetpts=PTS-STARTPTS",
        f"aresample={AUDIO_RATE}",
        *(["pan=stereo|c0=c0|c1=c0"] if info.channels == 1 else []),
        "aformat=sample_fmts=fltp:channel_layouts=stereo",
        *atempo_chain(timing.speed),
        *([f"adelay={lead}S:all=1"] if lead else []),  # after atempo, which would play it early
        f"apad=whole_len={one_pass}",  # exactly one pass long, so loops stay in step with the picture
        f"atrim=end_sample={one_pass}",
        "asetpts=round(N/SR/TB)",  # padding of an empty part has no timestamps, and atrim=end= would never stop
        f"volume={volume:.4f}",
    ]
    if timing.loop:
        graph.append(f"aloop=loop=-1:size={one_pass}")
    graph += ["apad", f"atrim=end={length:.6f}"]  # silence after a single pass, up to length
    if fade > 0:
        graph.append(f"afade=t=out:st={max(length - fade, 0.0):.6f}:d={fade:.6f}")
    out.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(find_ffmpeg(), ["-i", str(path), "-vn", "-af", ",".join(graph), "-c:a", "pcm_s16le", str(out)], f"reading the sound of {path.name}")
    return True


class ClipReader:
    """Decodes a clip's frames in order and returns the one showing at a time in the clip, as an
    RGBA array of ``size`` = (width, height) pixels cut from ``crop`` = (x, y, w, h) fractions of
    the picture. Going back (a loop) or far ahead seeks; only the current frame is kept. A
    compact clip of drawn frames keeps its alpha in a second video stream
    titled ``alpha``: a second reader (``stream``: its index among the video streams, read as
    ``gray``) follows it and its picture becomes the alpha channel. Every frame that shows at
    some moment of an area of ``redact`` (or one frame before or after) comes with it hidden."""

    #: Jumps further ahead than this (seconds) seek instead of decoding every frame between.
    SEEK_AHEAD = 2.0
    #: Frame times in a file are rounded (WebM: to milliseconds); a frame this close after the
    #: requested time is already the one showing.
    TOLERANCE = 2e-3

    def __init__(self, path: Path, size: tuple[int, int], crop: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0),
                 stream: int = 0, redact: Sequence[RedactedArea] = ()) -> None:
        self.path = path
        self.size = (max(1, int(size[0])), max(1, int(size[1])))
        self.crop = crop
        self.redact = tuple(redact)
        self._index = stream
        self._alpha: ClipReader | None = None
        self._container: Any = None
        self._stream: Any = None
        self._start = 0.0  # the file time of the clip's first moment
        self._frames: Iterator[Any] | None = None
        self._current: Any = None  # the av.VideoFrame showing
        self._next: Any = None  # the one after it (None at the end of the file)
        self._pixels: np.ndarray | None = None
        self._pixels_of: Any = None  # the frame they are of, and the areas hidden in them
        #: Counts the pictures made, so what is made from the current one can be reused.
        self.serial = 0

    def _open(self) -> None:
        try:
            self._container = av.open(str(self.path))
        except (OSError, av.error.FFmpegError) as exc:
            raise VidgenError(f"cannot read video {self.path.name}: {exc}") from None
        self._stream = self._container.streams.video[self._index]
        self._stream.thread_type = "AUTO"
        with self._reading_near(0.0):
            self._start = _container_start(self._container)
        if self._index == 0:
            mask = next((i for i, v in enumerate(self._container.streams.video) if i and v.metadata.get("title") == ALPHA_TITLE), None)
            if mask is not None:
                self._alpha = ClipReader(self.path, self.size, self.crop, stream=mask)

    @contextmanager
    def _reading_near(self, file_time: float) -> Iterator[None]:
        """Turns FFmpeg's error while seeking or decoding into one that names the file and place."""
        try:
            yield
        except av.error.FFmpegError as exc:
            near = max(file_time - self._start, 0.0)
            raise VidgenError(f"cannot read video {self.path.name}: damaged near {near:.2f} s ({exc.strerror})") from None

    def _frame_after(self, file_time: float) -> Any:
        """The next decoded frame (``None`` at the end); ``file_time`` is where decoding has got to."""
        assert self._frames is not None
        with self._reading_near(file_time):
            return next(self._frames, None)

    def _decode_from(self, file_time: float) -> None:
        """(Re)start decoding at the key frame before ``file_time``."""
        with self._reading_near(file_time):
            if file_time > self._start and self._stream.time_base is not None:
                self._container.seek(int(file_time / self._stream.time_base), stream=self._stream, backward=True)
            else:
                self._container.seek(min(0, round(self._start * av.time_base)))
        self._frames = self._container.decode(self._stream)
        self._current = self._frame_after(file_time)
        if self._current is None:
            raise VidgenError(f"cannot read video {self.path.name}: no frames at {file_time - self._start:.2f} s")
        self._next = self._frame_after(self._current.time)

    def _frame(self, t: float) -> Any:
        if self._container is None:
            self._open()
        file_time = t + self._start
        if self._frames is None or file_time < self._current.time - 1e-6 or (self._next is not None and file_time > self._next.time + self.SEEK_AHEAD):
            self._decode_from(file_time)
        while self._next is not None and self._next.time <= file_time + self.TOLERANCE:
            self._current, self._next = self._next, self._frame_after(self._next.time)
        return self._current

    def frame(self, t: float) -> np.ndarray:
        """The picture showing ``t`` seconds after the clip's first moment (the last frame after the end)."""
        frame = self._frame(t)
        hidden = self._hidden(t) if self.redact else ()
        if self._pixels_of is None or frame is not self._pixels_of[0] or hidden != self._pixels_of[1]:
            pixels = self._convert(frame)
            if self._alpha is not None:
                pixels[..., 3] = self._alpha.frame(t)
            self._pixels = self._redacted(pixels, frame, hidden) if hidden else pixels
            self._pixels_of = (frame, hidden)
            self.serial += 1
        assert self._pixels is not None
        return self._pixels

    def _hidden(self, t: float) -> tuple[RedactedArea, ...]:
        """The areas hidden in the current frame, shown at ``t``. A screen recording holds a frame
        for seconds: what it shows during an area's time it also shows before and after it."""
        shown_from = min(t, self._current.time - self._start)
        shown_to = math.inf if self._next is None else max(t, self._next.time - self._start)
        rate = self._stream.average_rate or self._stream.guessed_rate
        one_frame = 1.0 / float(rate) if rate else 0.04
        return tuple(a for a in self.redact if shown_to >= a.start - one_frame and shown_from <= a.end + one_frame)

    def _picture_layout(self) -> tuple[int, int, int, int]:
        """The size in pixels of the whole picture whose crop is ``size``, and the crop's left and top in it."""
        w, h = self.size
        cx, cy, cw, ch = self.crop
        full_w, full_h = max(w, round(w / cw)), max(h, round(h / ch))
        return full_w, full_h, min(max(round(cx * full_w), 0), full_w - w), min(max(round(cy * full_h), 0), full_h - h)

    def _redacted(self, pixels: np.ndarray, frame: Any, hidden: tuple[RedactedArea, ...]) -> np.ndarray:
        """The converted ``frame`` with ``hidden`` painted over, wider than written (:data:`REDACT_MARGIN`)."""
        full_w, full_h, x0, y0 = self._picture_layout()
        file_w, file_h = (frame.height, frame.width) if _swaps_axes(_display_matrix(frame)) else (frame.width, frame.height)
        scale = max(full_w / file_w, full_h / file_h)
        return redact_pixels(
            pixels, hidden, picture=(full_w, full_h), origin=(x0, y0), margin=max(REDACT_MARGIN, REDACT_FILE_MARGIN * scale), block=MIN_BLOCK * max(scale, 1.0),
        )

    def _convert(self, frame: Any) -> np.ndarray:
        """Scale (FFmpeg) so the crop is ``size``, turn the picture as a player shows it, then
        cut the crop out; an HDR picture in standard colours."""
        w, h = self.size
        full_w, full_h, x0, y0 = self._picture_layout()
        matrix = _display_matrix(frame)
        stored_w, stored_h = (full_h, full_w) if _swaps_axes(matrix) else (full_w, full_h)
        hdr = _hdr_transfer(frame, self._stream) if self._index == 0 else None
        if hdr is not None:
            codes = _orient(_rgb48(frame, stored_w, stored_h), matrix)[y0 : y0 + h, x0 : x0 + w]
            return standard_colours(codes, hdr, _color_code(frame, self._stream, "color_primaries"))
        pixels = _orient(frame.to_ndarray(width=stored_w, height=stored_h, format="rgba" if self._index == 0 else "gray", **rgb_options(frame)), matrix)
        return np.ascontiguousarray(pixels[y0 : y0 + h, x0 : x0 + w])

    def close(self) -> None:
        """Release the file."""
        if self._alpha is not None:
            self._alpha.close()
            self._alpha = None
        if self._container is not None:
            self._container.close()
        self._container = self._stream = self._frames = self._current = self._next = None


class _Playback:
    """What every copy of a :class:`ClipMobject` shares: the reader, the timing, the clock.
    ``copy.deepcopy`` (Manim's ``Mobject.copy``) returns it as it is."""

    def __init__(self, path: Path, info: ClipInfo, timing: SourceTiming, redact: Sequence[RedactedArea]) -> None:
        self.path = path
        self.info = info
        self.timing = timing
        self.redact = tuple(redact)
        self.crop = (0.0, 0.0, 1.0, 1.0)
        self.size: tuple[int, int] | None = None
        self.reader: ClipReader | None = None
        self.clock: Callable[[], float] | None = None
        self.started = 0.0
        #: Applied to each decoded frame before the mobject's opacity / tint (``None``: nothing).
        self.treatment: FrameTreatment | None = None

    def __deepcopy__(self, memo: dict[int, Any]) -> _Playback:
        return self

    def played(self) -> float:
        """Seconds since the clip started playing (0 before it starts or without a clock)."""
        return 0.0 if self.clock is None else max(self.clock() - self.started, 0.0)

    def pixels(self, shown: tuple[int, int]) -> tuple[np.ndarray, int]:
        """The frame showing now and its serial number (see :attr:`ClipReader.serial`)."""
        if self.reader is None:
            self.reader = ClipReader(self.path, self.size or shown, self.crop, redact=self.redact)
        frame = self.reader.frame(self.timing.source_time(self.played()))
        return frame, self.reader.serial

    def close(self) -> None:
        if self.reader is not None:
            self.reader.close()
            self.reader = None


def _playing(mob: ImageMobject, dt: float) -> None:
    """A time-based updater: it makes Manim redraw the clip on every frame (a mobject without
    one is drawn once into a static background, and a wait would repeat a frozen frame)."""


class ClipMobject(ImageMobject):
    """A video clip as an image whose picture follows the scene's clock (see the module doc).

    ``ClipMobject(path, timing=None, height=2.0, redact=())``: ``timing`` defaults to the whole
    clip at normal speed, holding its last frame; ``redact``: the areas hidden in its frames
    (:func:`vidgen.redact.redacted_areas`). Size and place it like any mobject (its aspect ratio
    is the clip's; :meth:`fit_box` fits or fills a box), call :meth:`set_resolution` if it will
    be zoomed (default: decoded at the size it has on screen when it is first drawn), then
    :meth:`play` with the scene before the frames it should play in; :meth:`close` after
    rendering. Copies share the playback.
    """

    def __init__(self, path: Path | str, timing: SourceTiming | None = None, *, height: float = 2.0, redact: Sequence[RedactedArea] = (), **kwargs: Any) -> None:
        path = Path(path)
        info = probe_clip(path)
        super().__init__(_IDENTITY.copy(), **kwargs)  # the modulation (get_pixel_array shows frames once live)
        self.playback = _Playback(path, info, timing or ClipTiming(0.0, info.duration), redact)
        self.stretch_to_fit_height(height)
        self.stretch_to_fit_width(height * info.aspect)
        self.add_updater(_playing)
        self._shown_key: tuple[Any, ...] | None = None
        self._shown: np.ndarray | None = None
        self._live = True

    @property
    def resampling_algorithm(self) -> Any:
        """How Manim's camera resamples the frames: nearest pixel when they are decoded at the
        size shown (an exact copy, ~15x faster than bicubic), else bilinear."""
        playback = self.__dict__.get("playback")
        if playback is None:
            return self.__dict__.get("_resampling", PILImage.Resampling.BICUBIC)
        exact = playback.size is None or playback.size == self.shown_pixels()
        return PILImage.Resampling.NEAREST if exact else PILImage.Resampling.BILINEAR

    @resampling_algorithm.setter
    def resampling_algorithm(self, value: Any) -> None:
        self.__dict__["_resampling"] = value

    @property
    def info(self) -> ClipInfo:
        """The clip's :class:`ClipInfo`."""
        return self.playback.info

    @property
    def timing(self) -> SourceTiming:
        """What of the clip plays and how (:class:`ClipTiming` unless it was made with another)."""
        return self.playback.timing

    @property
    def crop(self) -> tuple[float, float, float, float]:
        """The part of the picture shown, ``(x, y, w, h)`` fractions from its top-left corner."""
        return self.playback.crop

    def fit_box(self, width: float, height: float, fit: str = "contain") -> ClipMobject:
        """Size the clip for a ``width`` x ``height`` box: ``contain`` shows the whole picture
        as large as fits; ``cover`` fills the box, cutting the picture's excess equally from
        both sides. Call before the clip is first drawn."""
        aspect = self.info.aspect
        if fit == "cover":
            self.playback.crop = cover_crop(aspect, width / height)
            w_shown, h_shown = width, height
        elif fit == "contain":
            self.playback.crop = (0.0, 0.0, 1.0, 1.0)
            w_shown = min(width, height * aspect)
            h_shown = w_shown / aspect
        else:
            raise VidgenError(f"unknown fit {fit!r}; use contain or cover")
        self.stretch_to_fit_width(w_shown)
        self.stretch_to_fit_height(h_shown)
        return self

    def shown_pixels(self) -> tuple[int, int]:
        """The clip's size on the output frame in pixels (at the full-frame camera)."""
        per_unit = config.pixel_width / config.frame_width
        return max(1, round(self.width * per_unit)), max(1, round(self.height * per_unit))

    def set_resolution(self, scale: float = 1.0) -> ClipMobject:
        """Decode frames at up to ``scale`` x the size shown (for a camera that zooms in) when the
        clip has that many pixels inside the crop, and at least at the size shown (FFmpeg scales
        a small clip up once per frame; the camera then copies it pixel for pixel). Call before
        the clip is first drawn."""
        w, h = self.shown_pixels()
        _, _, cw, ch = self.crop
        detail = min(self.info.width * cw / w, self.info.height * ch / h)
        k = max(1.0, min(scale, detail))
        self.playback.size = (max(1, round(w * k)), max(1, round(h * k)))
        return self

    def play(self, scene: Any, at: float | None = None) -> ClipMobject:
        """Tie playback to ``scene``'s clock: the clip starts at scene time ``at`` (default: now)."""
        renderer = scene.renderer
        self.playback.clock = lambda: float(renderer.time)
        self.playback.started = float(renderer.time) if at is None else at
        return self

    def playback_time(self) -> float:
        """The time in the file shown now."""
        return self.timing.source_time(self.playback.played())

    def get_pixel_array(self) -> np.ndarray:
        """The current frame with this mobject's opacity / tint (its modulation) applied."""
        if not getattr(self, "_live", False):  # inside ImageMobject.__init__
            return self.pixel_array
        frame, serial = self.playback.pixels(self.shown_pixels())
        mod = self.pixel_array
        treatment = self.playback.treatment
        state = treatment.state(self.playback.played()) if treatment is not None else None
        key = (id(self.playback.reader), serial, mod.tobytes(), state)
        if key == self._shown_key and self._shown is not None:
            return self._shown
        if treatment is not None and state is not None:
            frame = treatment.apply(frame, state)
        if np.array_equal(mod, _IDENTITY):
            shown = frame
        else:
            black = mod[0, 0].astype(np.float32)
            white = mod[0, 1].astype(np.float32)
            shown = np.clip(black + frame.astype(np.float32) * ((white - black) / 255.0), 0, 255).astype(np.uint8)
        self._shown_key, self._shown = key, shown
        return shown

    def close(self) -> None:
        """Release the clip file (after rendering)."""
        self.playback.close()
