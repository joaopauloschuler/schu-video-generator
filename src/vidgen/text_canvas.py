"""Room for a text in Manim's drawing of it."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from manim import config


@contextmanager
def text_canvas(lines: Sequence[str], size: float) -> Iterator[None]:
    """Manim draws text with Pango on a canvas of the output's pixel size and leaves out what does
    not fit: letters of a long line, lines of a long listing. This enlarges the canvas while a text
    of ``lines`` at ``size`` points is built (one font for all, lines no further apart than
    ``line_spacing=0.7``)."""
    width, height = config.pixel_width, config.pixel_height
    longest = max((len(line) for line in lines), default=1)
    # A character takes at most 0.35 px per point: 1.25 em, wider than a bold W
    config.pixel_width = max(width, int(60 + 0.35 * size * longest))
    config.pixel_height = max(height, int(60 + 0.5 * size * (len(lines) + 2)))
    try:
        yield
    finally:
        config.pixel_width, config.pixel_height = width, height
