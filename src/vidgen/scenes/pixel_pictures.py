"""Pictures drawn pixel for pixel: round corners, on whole pixels of the frame."""

from pathlib import Path

import numpy as np
from PIL import Image as PILImage
from PIL import ImageDraw

from vidgen.api import *

from .image import load_image

#: How many times larger a mask is drawn before it is scaled down (a smooth edge).
MASK_SCALE = 4


def rounded_mask(width: int, height: int, radius: float) -> np.ndarray:
    """A ``height`` x ``width`` rectangle with round corners as opacities (0..1), its edge smooth."""
    large = PILImage.new("L", (width * MASK_SCALE, height * MASK_SCALE))
    ImageDraw.Draw(large).rounded_rectangle((0, 0, large.width - 1, large.height - 1), radius * MASK_SCALE, fill=255)
    return np.asarray(large.resize((width, height), PILImage.Resampling.BOX), dtype=float) / 255


def shift_to_whole_pixels(mobject: Mobject) -> None:
    """Move ``mobject`` by at most half a pixel, so that its top left corner is a pixel's corner."""
    pixel = config.frame_width / config.pixel_width
    left, top = mobject.get_corner(UL)[:2]
    column, row = (left + config.frame_width / 2) / pixel, (config.frame_height / 2 - top) / pixel
    mobject.shift([(round(column) - column) * pixel, (row - round(row)) * pixel, 0])


def stretch_over(picture: ImageMobject, box: Mobject) -> None:
    """Stretch ``picture`` over ``box``, a hair larger: Manim rounds an image's corners down to
    pixels, which may cost a row or a column."""
    hair = 0.02 * config.frame_width / config.pixel_width
    picture.stretch_to_fit_width(box.width + hair).stretch_to_fit_height(box.height + hair).move_to(box)


def rounded_picture(path: Path, width: float, height: float, radius: float, focus: tuple[float, float] = (0.5, 0.5)) -> ImageMobject:
    """The picture file ``path`` filling ``width`` x ``height`` (units) with round corners, cut
    around ``focus`` and resized to the pixels it covers. Once placed, :func:`shift_to_whole_pixels`
    keeps it sharp."""
    from vidgen.pictures import crop_to_fill

    source = PILImage.fromarray(load_image(path).pixel_array)
    pixel = config.frame_width / config.pixel_width
    columns, rows = (max(int(length / pixel + 1e-6), 1) for length in (width, height))
    pixels = np.array(crop_to_fill(source, columns, rows, focus))
    pixels[..., 3] = np.rint(pixels[..., 3] * rounded_mask(columns, rows, radius / pixel))
    picture = ImageMobject(pixels)
    stretch_over(picture, Rectangle(width=columns * pixel, height=rows * pixel))
    return picture
