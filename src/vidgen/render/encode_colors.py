"""The colour matrix (RGB to YUV) of frames that go through PyAV. Manim's encoder turns every frame
into YUV with FFmpeg's default, the BT.601 matrix, while players take an HD film for BT.709:
:func:`bt709_frames` makes Manim encode with BT.709. :func:`rgb_options` reads such a film back.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib import import_module
from types import ModuleType
from typing import Any

import av
import numpy as np
from av.video.reformatter import ColorRange, Colorspace

#: The H.273 codes of the two matrices.
BT601_MATRIX = 6
BT709_MATRIX = 1

#: The luma of pure red with the BT.709 matrix (with BT.601: 81).
_RED_LUMA = 63


def _to_bt709(frame: Any) -> Any:
    """The RGB ``frame`` as yuv420p with the BT.709 matrix, which the encoder takes as it is."""
    return frame.reformat(format="yuv420p", dst_colorspace=Colorspace.ITU709)


def _converts() -> bool:
    """Whether this PyAV converts with the matrix it is asked for (measured on a red picture)."""
    red = np.zeros((16, 16, 4), dtype=np.uint8)
    red[..., 0] = red[..., 3] = 255
    try:
        frame = _to_bt709(av.VideoFrame.from_ndarray(red, format="rgba"))
        return frame.format.name == "yuv420p" and abs(int(np.frombuffer(frame.planes[0], dtype=np.uint8)[0]) - _RED_LUMA) <= 2
    except Exception:   # an unknown PyAV: the frames stay as Manim makes them
        return False


def _encoder_module(file_writer: Any) -> ModuleType | None:
    """The Manim module whose ``av`` name makes the frames of ``file_writer``; ``None`` when it is
    not known or writes something else than H.264 / yuv420p (a codec chosen in ``manim.cfg``)."""
    try:
        module = import_module("manim.scene.video_segment_encoder")   # Manim 0.22
    except ImportError:
        from manim import config

        module = import_module("manim.scene.scene_file_writer")
        standard = config.movie_file_extension == ".mp4" and not config.transparent
    else:
        spec = getattr(file_writer, "video_encoder", None)
        profile = tuple(getattr(spec, name, None) for name in ("container_format", "codec", "pixel_format"))
        standard = profile == ("mp4", "libx264", "yuv420p")
    return module if standard and getattr(module, "av", None) is av else None


class _Bt709VideoFrame:
    """Stands for ``av.VideoFrame``: arrays become BT.709 frames, and ``used`` tells that one did."""

    def __init__(self) -> None:
        self.used = False   # set by Manim's encoding threads

    def from_ndarray(self, *args: Any, **kwargs: Any) -> Any:
        frame = _to_bt709(av.VideoFrame.from_ndarray(*args, **kwargs))
        self.used = True
        return frame

    def __getattr__(self, name: str) -> Any:
        return getattr(av.VideoFrame, name)


class _Bt709Av:
    """Stands for the ``av`` module with :class:`_Bt709VideoFrame`; the rest is PyAV's own."""

    def __init__(self) -> None:
        self.VideoFrame = _Bt709VideoFrame()

    def __getattr__(self, name: str) -> Any:
        return getattr(av, name)


@contextmanager
def bt709_frames(file_writer: Any) -> Iterator[Callable[[], int]]:
    """While open, Manim's ``file_writer`` encodes its frames with the BT.709 matrix. Yields a
    function telling, once the scene is rendered, the matrix of its video (:data:`BT709_MATRIX` or
    :data:`BT601_MATRIX`): the file does not say, so the caller must write it into the file, for
    which it needs ``ffmpeg``. Without ``ffmpeg``, or with a Manim or a codec this does not know,
    nothing is converted."""
    module = _encoder_module(file_writer) if shutil.which("ffmpeg") and _converts() else None
    if module is None:
        yield lambda: BT601_MATRIX
        return
    proxy = _Bt709Av()
    module.av = proxy   # type: ignore[attr-defined]
    try:
        yield lambda: BT709_MATRIX if proxy.VideoFrame.used else BT601_MATRIX
    finally:
        module.av = av   # type: ignore[attr-defined]


def rgb_options(frame: Any) -> dict[str, Any]:
    """The options with which ``reformat``, ``to_ndarray`` and ``to_image`` turn a decoded ``frame``
    into RGB with its own matrix: PyAV before 17 reads BT.709 as BT.601 unless both sides are given
    (RGB has no matrix, so any other target serves), and then takes full-range colours for limited
    ones unless told."""
    if frame.colorspace != BT709_MATRIX:
        return {}
    options: dict[str, Any] = {"src_colorspace": Colorspace.ITU709, "dst_colorspace": Colorspace.ITU601}
    if frame.color_range == ColorRange.JPEG:
        options["src_color_range"] = ColorRange.JPEG
    return options
