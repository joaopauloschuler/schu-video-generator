"""Open a picture file the way image viewers show it: turned as its EXIF orientation says.

Phones store a photo as the sensor saw it and note in the file how to turn it; Pillow opens it
unturned. Every scene (and the thumbnail) that draws or measures a user's picture opens it here,
so pixel areas (``units: px``) and the drawn picture agree.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PIL import ExifTags, Image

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


def open_upright(path: str | Path) -> Image.Image:
    """The picture at ``path``, loaded and turned upright, in its own mode; the file is closed.

    Not ``ImageOps.exif_transpose``: that also rewrites the EXIF data, and fails when any other
    tag in it is malformed."""
    with Image.open(path) as image:
        image.load()
        try:
            turn = _TURNS.get(image.getexif().get(ExifTags.Base.Orientation))
        except (SyntaxError, ValueError, struct.error):  # unreadable EXIF data: use the picture as stored
            turn = None
        return image.copy() if turn is None else image.transpose(turn)


def crop_to_fill(image: Image.Image, columns: int, rows: int, focus: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    """``image`` resized to ``columns`` x ``rows`` pixels without stretching it: what does not fit
    is cut, around the point ``focus`` (:func:`vidgen.clips.cover_crop`)."""
    from vidgen.clips import cover_crop

    x, y, w, h = cover_crop(image.width / image.height, columns / rows, focus)
    part = (x * image.width, y * image.height, (x + w) * image.width, (y + h) * image.height)
    return image.resize((columns, rows), Image.Resampling.LANCZOS, box=part)
