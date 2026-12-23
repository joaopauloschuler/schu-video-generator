"""Open a picture file the way image viewers show it: turned as its EXIF orientation says.

Phones store a photo as the sensor saw it and note in the file how to turn it; Pillow opens it
unturned. Every part of vidgen that draws or measures a user's picture opens it here, so pixel
areas (``units: px``) and the drawn picture agree.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PIL import ExifTags, Image, ImageOps

#: EXIF orientations that swap width and height.
_SIDEWAYS = (5, 6, 7, 8)
#: Marks of the PNG chunks that can hold an orientation; they may follow the pixels.
_PNG_ORIENTATION_MARKS = (b"eXIf", b"Raw profile type exif", b"XML:com.adobe.xmp")
#: What Pillow raises for malformed EXIF data; such a picture is used as stored.
_BAD_EXIF = (SyntaxError, ValueError, struct.error)


def open_upright(path: str | Path) -> Image.Image:
    """The picture at ``path``, loaded and turned upright, in its own mode; the file is closed."""
    with Image.open(path) as image:
        image.load()
        try:
            return ImageOps.exif_transpose(image)
        except _BAD_EXIF:
            return image.copy()


def upright_size(path: str | Path) -> tuple[int, int]:
    """``(width, height)`` of :func:`open_upright`'s picture, read without decoding the pixels
    (except for a PNG with metadata that Pillow reads only after them)."""
    with Image.open(path) as image:
        width, height = image.size
        if image.format == "TIFF":  # Pillow turns TIFFs itself, and gives the turned size
            return width, height
        if image.format == "PNG" and not any(mark in Path(path).read_bytes() for mark in _PNG_ORIENTATION_MARKS):
            return width, height
        try:
            sideways = image.getexif().get(ExifTags.Base.Orientation) in _SIDEWAYS
        except _BAD_EXIF:
            sideways = False
    return (height, width) if sideways else (width, height)
