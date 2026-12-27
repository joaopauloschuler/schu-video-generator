"""A backdrop that moves (``backdrop:`` with a clip, or ``motion: drift``), drawn under a scene's frames.

The scene's camera draws on a transparent ground (:func:`vidgen.picture_drawing.install_cropped_drawing`
with ``see_through``), and :class:`BackdropLayer` puts the backdrop's picture of each moment under
its frame before the colour fade, the generated takes, the overlays and the frame capture get it.
Every scene starts the backdrop anew: with one clock for the video, a change of timing would
draw all later scenes again.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

import numpy as np
from PIL import Image

from vidgen.backdrop import BLUR_FRAME_SIDE, open_picture, treated
from vidgen.config import BackdropConfig
from vidgen.picture_drawing import lay_over
from vidgen.pictures import fill_for_push, pushed_in

if TYPE_CHECKING:
    from vidgen.scene import NarratedScene

#: Seconds over which a clip's end blends into its start.
LOOP_BLEND = 0.5
#: A clip with fewer seconds than this repeats without a blend.
SHORTEST_BLENDED = 2 * LOOP_BLEND
#: How much larger a ``motion: drift`` picture is at the scene's end than at its start.
DRIFT = 1.08
#: A blurred clip is decoded at up to this many times less than the frame's size.
MOST_SHRUNK = 4


class LoopMoment(NamedTuple):
    """Where a looping clip is: how many times it has started again, the seconds since, and the
    share (0-1) that still shows of the pass before, which is ``period`` seconds further."""

    restarts: int
    seconds: float
    before: float
    period: float


def loop_moment(played: float, span: float) -> LoopMoment:
    """Where a clip of ``span`` seconds is after ``played`` seconds: its last :data:`LOOP_BLEND` seconds
    blend into its first ones, unless it is shorter than :data:`SHORTEST_BLENDED`."""
    blend = LOOP_BLEND if span >= SHORTEST_BLENDED else 0.0
    period, played = round(span - blend, 6), round(played, 6)
    restarts = int(played // period)
    seconds = played - restarts * period
    return LoopMoment(restarts, seconds, 1 - seconds / blend if restarts and seconds < blend else 0.0, period)


class MovingPicture(Protocol):
    """What moves behind a scene."""

    def at(self, seconds: float) -> np.ndarray:
        """The frame-sized, opaque RGBA picture ``seconds`` after the scene's start; the same array as
        the last one when nothing has changed."""

    def close(self) -> None:
        """Release the open files."""


class LoopingClip:
    """The clip ``path`` (``backdrop.path``) from ``backdrop.start`` on, again and again, for a frame of
    ``size`` (width, height) pixels."""

    def __init__(self, path: Path, backdrop: BackdropConfig, background: str, size: tuple[int, int]) -> None:
        from vidgen.clips import ClipReader, cover_crop, probe_clip   # clips imports the scene module

        info = probe_clip(path)
        self.backdrop, self.background, self.size = backdrop, background, size
        self.span = info.duration - backdrop.start
        shrunk = min(MOST_SHRUNK, max(1, int(backdrop.blur * min(size) / BLUR_FRAME_SIDE)))   # the blur hides it
        decoded = math.ceil(size[0] / shrunk), math.ceil(size[1] / shrunk)
        crop = cover_crop(info.aspect, size[0] / size[1], backdrop.focus)
        #: They take turns, so that a pass runs on to its end while the next one starts.
        self.readers = [ClipReader(path, decoded, crop) for _ in range(2)]
        self._shown: tuple[tuple[Any, ...], np.ndarray] | None = None

    def at(self, seconds: float) -> np.ndarray:
        """See :class:`MovingPicture`."""
        moment = loop_moment(seconds, self.span)
        turn = moment.restarts % 2
        reader, other = self.readers[turn], self.readers[1 - turn]
        start = self.backdrop.start + moment.seconds
        pixels, before = reader.frame(start), other.frame(start + moment.period) if moment.before else None
        key = (turn, reader.serial, other.serial, moment.before)
        if self._shown is None or self._shown[0] != key:
            picture = Image.fromarray(pixels)
            if before is not None:
                picture = Image.blend(picture, Image.fromarray(before), moment.before)
            picture = treated(picture, self.backdrop, self.background)
            if picture.size != self.size:
                picture = picture.resize(self.size, Image.Resampling.BICUBIC)
            self._shown = key, np.asarray(picture)
        return self._shown[1]

    def close(self) -> None:
        """Release the file."""
        for reader in self.readers:
            reader.close()


class DriftingPicture:
    """The picture ``path`` (``backdrop.path``), slowly growing to :data:`DRIFT` times over the
    ``length`` seconds of a scene, for a frame of ``size`` (width, height) pixels."""

    def __init__(self, path: Path, backdrop: BackdropConfig, background: str, size: tuple[int, int], length: float) -> None:
        filling, self.focus = fill_for_push(open_picture(backdrop, path), *size, backdrop.focus, DRIFT)
        self.filling = treated(filling, backdrop, background)
        self.size, self.length = size, length

    def at(self, seconds: float) -> np.ndarray:
        """See :class:`MovingPicture`."""
        scale = 1 + (DRIFT - 1) * min(seconds / self.length, 1.0)
        return np.asarray(pushed_in(self.filling, self.focus, scale, *self.size))

    def close(self) -> None:
        """Nothing is open."""


class BackdropLayer:
    """Lays the frames of one scene render over ``picture`` (see the module docstring). Its camera
    starts every frame from a transparent ground from then on."""

    def __init__(self, scene: NarratedScene, picture: MovingPicture, fps: float) -> None:
        self.scene = scene
        self.picture = picture
        self.fps = fps
        self.written = 0
        camera = scene.renderer.camera
        camera.set_background(np.zeros((camera.pixel_height, camera.pixel_width, 4), dtype=np.uint8))

    def attach(self) -> None:
        """Put the backdrop under the frames the renderer writes (call after every other
        ``add_frame`` wrapper: the last one gets a frame first)."""
        renderer = self.scene.renderer
        original = renderer.add_frame

        def add_frame(frame: np.ndarray, num_frames: int = 1) -> None:
            if getattr(renderer, "skip_animations", False) or num_frames <= 0:
                original(frame, num_frames)
                return
            start = self.written
            self.written = start + num_frames
            if frame[..., 3].min() == 255:   # the content hides it
                original(frame, num_frames)
                return
            under = whole = None
            for k in range(start, start + num_frames):
                picture = self.picture.at(k / self.fps)
                if whole is None or picture is not under:
                    under, whole = picture, lay_over(frame, picture)
                original(whole, 1)

        renderer.add_frame = add_frame

    def close(self) -> None:
        """Release the backdrop's files."""
        self.picture.close()


__all__ = ["BackdropLayer", "DriftingPicture", "LoopMoment", "LoopingClip", "loop_moment"]
