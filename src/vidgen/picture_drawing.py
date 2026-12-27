"""Drawing only the part of a picture inside the frame.

Manim enlarges a whole picture to its size on screen before it cuts out the frame, so a camera
zoomed in 8x costs seconds and a gigabyte per frame. :func:`install_cropped_drawing` gives a
camera the same drawing limited to the frame: the same transform and resampling, so the pixels
differ from Manim's by rounding only.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

#: Names in the code of the Manim method that :func:`_draw_visible_part` reproduces (Manim 0.20
#: and later). Another method keeps drawing by itself.
_KNOWN_METHOD = frozenset({"points_to_subpixel_coords", "get_pixel_array", "PERSPECTIVE", "resampling_algorithm"})


def install_cropped_drawing(camera: Any) -> None:
    """Let ``camera`` (Manim's Cairo camera) draw a picture that reaches beyond the frame only
    where it shows. Pictures inside the frame, and every picture with a Manim that draws them
    another way, are drawn by Manim. Install it before anything else wraps the camera's picture
    drawing."""
    code = getattr(type(camera).display_image_mobject, "__code__", None)
    if code is None or not _KNOWN_METHOD <= set(code.co_names):
        return
    original = camera.display_image_mobject

    def display(image_mobject: Any, pixel_array: np.ndarray) -> None:
        if not _draw_visible_part(camera, image_mobject, pixel_array):
            original(image_mobject, pixel_array)

    camera.display_image_mobject = display


def _draw_visible_part(camera: Any, image_mobject: Any, pixel_array: np.ndarray) -> bool:
    """Draw the part of ``image_mobject`` inside the frame; ``False`` (nothing drawn) when the
    picture lies inside the frame, is too thin to transform or is not four corners over RGBA."""
    height, width = pixel_array.shape[:2]
    corners = camera.points_to_subpixel_coords(image_mobject, image_mobject.points)
    if corners.shape != (4, 2) or pixel_array.shape[2:] != (4,) or not np.isfinite(corners).all():
        return False
    whole = corners.astype(np.int64)   # Manim's rounding of the box it draws
    left, top = whole.min(axis=0)
    right, bottom = whole.max(axis=0)
    if left >= 0 and top >= 0 and right <= width and bottom <= height:
        return False
    x0, y0, x1, y1 = max(left, 0), max(top, 0), min(right, width), min(bottom, height)
    if x0 >= x1 or y0 >= y1:
        return True   # wholly outside
    across, down = corners[1] - corners[0], corners[2] - corners[0]
    if abs(across[0] * down[1] - across[1] * down[0]) < max(np.hypot(*across), np.hypot(*down)):
        return False
    source = Image.fromarray(image_mobject.get_pixel_array())
    part = source.transform(
        size=(int(x1 - x0), int(y1 - y0)),
        method=Image.Transform.PERSPECTIVE,
        data=_moved(_homography(corners - (left, top), source.width, source.height), x0 - left, y0 - top),
        resample=image_mobject.resampling_algorithm,
    )
    under = Image.fromarray(np.ascontiguousarray(pixel_array[y0:y1, x0:x1]))
    pixel_array[y0:y1, x0:x1] = np.asarray(Image.alpha_composite(under, part))
    return True


def _homography(corners: np.ndarray, columns: int, rows: int) -> np.ndarray:
    """Pillow's eight coefficients that take the drawn ``corners`` (upper left, upper right, lower
    left, lower right) to those of a picture of ``columns`` x ``rows`` pixels."""
    equations, wanted = [], [(0, 0), (columns, 0), (0, rows), (columns, rows)]
    for (x, y), (u, v) in zip(corners, wanted):
        equations.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        equations.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    return np.linalg.solve(np.array(equations, dtype=float), np.array(wanted, dtype=float).reshape(8))


def _moved(coefficients: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """The coefficients for a drawing that starts ``dx``, ``dy`` pixels further right and down."""
    a, b, c, d, e, f, g, h = coefficients
    scale = g * dx + h * dy + 1
    return np.array([a, b, a * dx + b * dy + c, d, e, d * dx + e * dy + f, g, h]) / scale


__all__ = ["install_cropped_drawing"]
