"""Manim text with right-to-left letters (Hebrew, Arabic...).

Pango aligns a right-to-left paragraph to the right of its layout, so Manim's ``Text`` loses the
glyphs that fall outside its drawing, and it lays out each coloured run apart, from left to right.
Here a line is one Pango layout with its styles as markup, in direction marks that keep it at the
left and its words in reading order. The glyphs come in the order they are drawn, from left to
right, not in the order of the letters."""

from __future__ import annotations

import hashlib
import html
from collections.abc import Mapping
from typing import Any

from manim import DOWN, Paragraph, Text, VGroup, config
from manim.mobject.text.text_mobject import START_X, START_Y, TEXT2SVG_ADJUSTMENT_FACTOR, TEXT_MOB_SCALE_FACTOR
from manimpango import MarkupUtils

from vidgen.text_canvas import text_canvas
from vidgen.text_units import reads_right_to_left

_LEFT_MARK = "\u200e"  # as a line's first letter: Pango aligns the line to the left
_EMBED_RTL, _END_EMBED = "\u202b", "\u202c"


class RtlText(Text):
    """``Text`` for a string with right-to-left letters, read from the right if ``reads_rtl``
    (default: decided by its letters). Ligatures are always on: Arabic letters join."""

    #: The glyphs come from left to right as drawn, so they do not pair up with the characters.
    glyphs_in_visual_order = True

    def __init__(self, text: str, *, reads_rtl: bool | None = None, disable_ligatures: bool = False, **kwargs: Any) -> None:
        self.reads_rtl = reads_right_to_left(text) if reads_rtl is None else reads_rtl
        super().__init__(text, disable_ligatures=False, **kwargs)

    def _text2hash(self, color: Any) -> str:
        """Another name than ``Text`` gives the same string: a build folder may hold its SVG."""
        return hashlib.sha256(f"RTL{self.reads_rtl}{super()._text2hash(color)}".encode()).hexdigest()[:16]

    def _text2svg(self, color: Any) -> str:
        folder = config.get_dir("text_dir")
        folder.mkdir(parents=True, exist_ok=True)
        svg_file = folder / f"{self._text2hash(color)}.svg"
        if not svg_file.exists():
            size = self._font_size / TEXT2SVG_ADJUSTMENT_FACTOR
            with text_canvas(self.text.split("\n"), self._font_size):
                MarkupUtils.text2svg(
                    self._markup(color), self.font, self.slant, self.weight, size, 0, False, str(svg_file.resolve()),
                    START_X, START_Y, config.pixel_width, config.pixel_height,
                )
        return str(svg_file.resolve())

    def _markup(self, color: Any) -> str:
        """The text as Pango markup: a ``<span>`` per style, direction marks around each line."""
        lines: dict[int, str] = {}
        for run in self._text2settings(color):
            family = f' font_family="{html.escape(run.font)}"' if run.font else ""
            style = f'foreground="{run.color}" weight="{run.weight.lower()}" style="{run.slant.lower()}"{family}'
            letters = html.escape(self.text[run.start : run.end].replace("\n", ""))
            lines[run.line_num] = lines.get(run.line_num, "") + f"<span {style}>{letters}</span>"
        before, after = (_LEFT_MARK + _EMBED_RTL, _END_EMBED) if self.reads_rtl else (_LEFT_MARK, "")
        return "\n".join(f"{before}{lines[number]}{after}" for number in sorted(lines))


class LinewiseParagraph(Paragraph):
    """``Paragraph`` of the ``rows`` of ``text``, each built by itself and in its place."""

    def __init__(self, text: str, rows: list[VGroup], alignment: str | None = None, line_spacing: float = -1) -> None:
        VGroup.__init__(self)
        self.line_spacing, self.alignment, self.consider_spaces_as_chars = line_spacing, alignment, False
        self.lines_text = VGroup(*(glyph for row in rows for glyph in row))
        self.lines_text.original_text = text
        self.lines_text.chars = self.lines_text
        self.chars = VGroup(*rows)
        self.lines_chars = rows
        self.lines_alignments = [alignment] * len(rows)
        self.lines_initial_positions = [row.get_center() for row in rows]
        self.add(*rows)
        self.move_to([0, 0, 0])
        if alignment:
            self._set_all_lines_alignments(alignment)


class RtlParagraph(LinewiseParagraph):
    """``Paragraph`` for lines with right-to-left letters, their baselines ``pitch`` apart: each
    line is an :class:`RtlText`, so it has its own glyphs however many its letters give. The keys
    of ``t2c`` are ``"[a:b]"`` slices of the joined lines."""

    def __init__(
        self, *lines: str, pitch: float, alignment: str | None = None, line_spacing: float = -1,
        t2c: Mapping[str, Any] | None = None, **kwargs: Any,
    ) -> None:
        text = "\n".join(lines)
        reads_rtl = reads_right_to_left(text)
        rows: list[VGroup] = []
        start = 0
        for number, line in enumerate(lines):
            row = RtlText(line, reads_rtl=reads_rtl, t2c=_line_slices(t2c or {}, start, len(line)), should_center=False, **kwargs)
            # Manim flips and scales the glyphs about their own centre: move it to its place in the layout
            row.move_to(row.get_center() * [1, -1, 1] * TEXT_MOB_SCALE_FACTOR + DOWN * number * pitch)
            rows.append(VGroup(*row.submobjects))
            start += len(line) + 1
        super().__init__(text, rows, alignment, line_spacing)


def _line_slices(t2c: Mapping[str, Any], start: int, length: int) -> dict[str, Any]:
    """The ``"[a:b]"`` slices of a text cut to its line of ``length`` letters from ``start``."""
    cut: dict[str, Any] = {}
    for key, color in t2c.items():
        first, last = (int(index) - start for index in key[1:-1].split(":"))
        first, last = max(first, 0), min(last, length)
        if first < last:
            cut[f"[{first}:{last}]"] = color
    return cut
