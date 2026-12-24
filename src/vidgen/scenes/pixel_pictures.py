"""Pictures the overlays draw pixel for pixel: round corners, on whole pixels of the frame."""

import numpy as np
from PIL import Image as PILImage
from PIL import ImageDraw

from vidgen.api import *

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
