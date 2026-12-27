"""Open a picture file the way image viewers show it: turned as its EXIF orientation says, its
colours as its colour profile says, its 16-bit greys scaled to 8 bits.

Phones store a photo as the sensor saw it and note in the file how to turn it; Pillow opens it
unturned. Every scene (and the thumbnail) that draws or measures a user's picture opens it here,
so pixel areas (``units: px``) and the drawn picture agree.
"""

from __future__ import annotations

import io
import math
import struct
from pathlib import Path

import numpy as np
from PIL import ExifTags, Image, ImageCms

#: EXIF orientation -> the turn that shows the picture upright (1: as stored).
_TURNS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}

#: The turns after which the width is the height.
_SWAPS_SIDES = frozenset({Image.Transpose.TRANSPOSE, Image.Transpose.ROTATE_270, Image.Transpose.TRANSVERSE, Image.Transpose.ROTATE_90})


def _turn(image: Image.Image) -> Image.Transpose | None:
    """The turn that shows ``image`` upright (``None``: as stored)."""
    try:
        return _TURNS.get(image.getexif().get(ExifTags.Base.Orientation))
    except (SyntaxError, ValueError, struct.error):  # unreadable EXIF data: use the picture as stored
        return None


def _eight_bit_grey(image: Image.Image) -> Image.Image:
    """A 16-bit greyscale ``image`` as ``L`` (``LA`` when it names a transparent grey), any other
    unchanged: Pillow's ``convert`` clips 16-bit greys to white instead of scaling them."""
    # Older Pillow versions open a 16-bit PNG as "I"; other files in that mode hold 32 bits.
    if not (image.mode.startswith("I;16") or (image.mode == "I" and image.format == "PNG")):
        return image
    values = np.array(image, dtype=np.uint32)
    transparent = image.info.get("transparency")
    alpha = None if transparent is None else Image.fromarray(np.where(values == transparent, np.uint8(0), np.uint8(255)))
    values += 128   # in place: a photo's worth of 32-bit values is large
    values //= 257
    grey = Image.fromarray(values.astype(np.uint8))
    if alpha is not None:
        grey.putalpha(alpha)
    return grey


def _swatch() -> Image.Image:
    """A few hundred colours from black to white (RGB)."""
    levels = np.array([0, 16, 48, 96, 160, 208, 255], dtype=np.uint8)
    colours = np.stack(np.meshgrid(levels, levels, levels), axis=-1).reshape(1, -1, 3)
    return Image.fromarray(colours)


def _in_standard_colours(image: Image.Image) -> Image.Image:
    """``image`` with the colours its embedded profile describes, in sRGB and without the profile
    (a picture saved with it would be converted again). It is returned as it is when it has no
    profile, one that cannot be used or one that changes nothing to see, and when it is grey.
    Palette pictures and those with a transparent colour become RGBA, CMYK becomes RGB."""
    data = image.info.get("icc_profile")
    if not data or image.mode not in ("RGB", "RGBA", "P", "CMYK"):
        return image
    clear = image.mode == "P" or "transparency" in image.info  # the transparent colour changes too
    mode = "RGBA" if clear and image.mode != "CMYK" else image.mode
    try:
        profile, standard = ImageCms.ImageCmsProfile(io.BytesIO(data)), ImageCms.createProfile("sRGB")
        if mode != "CMYK":
            swatch = _swatch()
            moved = np.asarray(ImageCms.profileToProfile(swatch, profile, standard), dtype=np.int16) - np.asarray(swatch)
            if np.abs(moved).max() <= 1:
                return image
        converted = ImageCms.profileToProfile(image if image.mode == mode else image.convert(mode), profile, standard, outputMode="RGB" if mode == "CMYK" else mode)
    except (ImageCms.PyCMSError, ImportError, OSError, TypeError, ValueError):  # damaged, of another kind of picture, or no LittleCMS
        return image
    converted.info.pop("icc_profile", None)
    return converted


def open_upright(path: str | Path) -> Image.Image:
    """The picture at ``path``, loaded, turned upright and in sRGB; the file is closed. It keeps its
    mode, except 16-bit greyscale, which becomes 8-bit (``L`` or ``LA``), and some pictures whose
    colours a profile changes (:func:`_in_standard_colours`).

    Not ``ImageOps.exif_transpose``: that also rewrites the EXIF data, and fails when any other
    tag in it is malformed."""
    with Image.open(path) as image:
        image.load()
        turn = _turn(image)
        picture = _in_standard_colours(_eight_bit_grey(image))
        return picture.copy() if turn is None else picture.transpose(turn)


def is_upright(path: str | Path) -> bool:
    """Whether the picture at ``path`` is stored upright: a program that ignores EXIF shows it right."""
    with Image.open(path) as image:
        return _turn(image) is None


def upright_size(path: str | Path) -> tuple[int, int]:
    """Width and height of :func:`open_upright`'s picture, read without decoding its pixels."""
    with Image.open(path) as image:
        turn = _turn(image)
        return (image.height, image.width) if turn in _SWAPS_SIDES else image.size


def crop_to_fill(image: Image.Image, columns: int, rows: int, focus: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    """``image`` resized to ``columns`` x ``rows`` pixels without stretching it: what does not fit
    is cut, around the point ``focus`` (:func:`vidgen.clips.cover_crop`)."""
    from vidgen.clips import cover_crop

    x, y, w, h = cover_crop(image.width / image.height, columns / rows, focus)
    part = (x * image.width, y * image.height, (x + w) * image.width, (y + h) * image.height)
    return image.resize((columns, rows), Image.Resampling.LANCZOS, box=part)


def push_box(focus: tuple[float, float], scale: float) -> tuple[float, float, float, float]:
    """The part ``(left, top, right, bottom)`` (fractions) of a picture that fills the frame when it
    is ``scale`` times as large and its point ``focus`` stays where it was."""
    left, top = focus[0] * (1 - 1 / scale), focus[1] * (1 - 1 / scale)
    return left, top, left + 1 / scale, top + 1 / scale


def fill_for_push(image: Image.Image, columns: int, rows: int, focus: tuple[float, float], largest: float) -> tuple[Image.Image, tuple[float, float]]:
    """``image`` cropped to fill a frame of ``columns`` x ``rows`` pixels, ``largest`` times as large
    so that the end of a push that far is not enlarged, and where in it the point ``focus`` is."""
    from vidgen.clips import cover_crop

    x, y, w, h = cover_crop(image.width / image.height, columns / rows, focus)
    filling = crop_to_fill(image, math.ceil(columns * largest), math.ceil(rows * largest), focus)
    return filling, ((focus[0] - x) / w, (focus[1] - y) / h)


def pushed_in(filling: Image.Image, focus: tuple[float, float], scale: float, columns: int, rows: int) -> Image.Image:
    """The frame of ``columns`` x ``rows`` pixels when ``filling`` (:func:`fill_for_push`) is pushed in on
    ``focus`` to ``scale``."""
    left, top, right, bottom = push_box(focus, scale)
    box = left * filling.width, top * filling.height, right * filling.width, bottom * filling.height
    return filling.resize((columns, rows), Image.Resampling.BICUBIC, box=box)
