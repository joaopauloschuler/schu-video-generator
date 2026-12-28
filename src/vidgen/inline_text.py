"""Text with ``$formulas$``, `` `code` `` and ``**bold**`` drawn in its lines: what
:mod:`vidgen.layout` uses for ``rich=True`` when :mod:`vidgen.inline_marks` finds marks.

Each line is one Pango layout (:class:`~vidgen.rtl_text.RtlText`), so the fonts share a baseline. An
``H`` before the line shows where that is, and a ``0`` holds the place of each formula. Both are found
by their colours and taken out; the row keeps its baseline as an invisible point, ``baseline_mark``. A block
with formulas has ``cap_share``, its text's cap height as a share of the ``font_px`` of the layout dump."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, NamedTuple

import numpy as np
from manim import BOLD, ORIGIN, SingleStringMathTex, VGroup, VMobject

from vidgen.inline_marks import MarkedText, Run
from vidgen.introspect import FONT_PERCENTILE
from vidgen.layout import _REF_SIZE, _ink_width, _line_metrics, _Metrics, _side_bearings, _space_width, _Unit, _unit_width, latex_available
from vidgen.rtl_text import LinewiseParagraph, RtlText
from vidgen.runtime import active_scene
from vidgen.terms import active_terms
from vidgen.text_units import CJK_CHAR, has_rtl, reads_right_to_left
from vidgen.theme import Theme

log = logging.getLogger("vidgen.layout")

#: Font size of a formula for text of size 1: TeX's letters are smaller than a text font's.
FORMULA_SCALE = 1.15
#: Set before a formula: the period stands on the baseline, \mathopen keeps the minus of "-x" a sign.
_BASELINE_TEX = r".\mathopen{}"
#: The tallest a formula is and the lowest it reaches below the baseline, as shares of the line pitch.
_TALLEST, _DEEPEST = 0.92, 0.4
#: Colours of the helper glyphs: the ``H`` and, counting up from the second, the formulas' places.
_BASELINE_COLOR, _FIRST_PLACE_COLOR = "#01FF00", 0x01FF01


class Formula(NamedTuple):
    """A typeset formula at :data:`_REF_SIZE`: its left edge at x = 0, its baseline at y = 0."""

    glyphs: VGroup
    colors: dict[int, str]
    """The colours of glyphs (by place) that the video's terms give."""

    def scale_in(self, pitch: float) -> float:
        """Its scale in text of :data:`_REF_SIZE` whose lines are ``pitch`` apart."""
        depth = -self.glyphs.get_bottom()[1]
        return min(FORMULA_SCALE, _TALLEST * pitch / max(self.glyphs.height, 1e-6), _DEEPEST * pitch / max(depth, 1e-6))


@lru_cache(maxsize=512)
def _typeset(tex: str, term_colors: tuple[tuple[str, str], ...]) -> Formula | str:
    """``tex`` set in the style of a formula in a text, or why it cannot be. ``term_colors``: the TeX
    parts drawn in a colour of their own."""
    from vidgen.scenes.equation_derivation import isolated_source, term_key, tex_error_excerpt

    if not latex_available():
        return "LaTeX was not found on PATH"
    try:
        source, groups = isolated_source(tex, [part for part, _ in term_colors])
        built = SingleStringMathTex(f"${_BASELINE_TEX}{source}$", tex_environment=None, font_size=_REF_SIZE)
    except Exception as exc:  # Manim raises plain exceptions for LaTeX errors
        return tex_error_excerpt(exc).replace(_BASELINE_TEX, "")
    period, *glyphs = built.family_members_with_points()
    if not glyphs:
        return "it draws nothing"
    by_key = {term_key(part): color for part, color in term_colors}
    owners = {id(glyph): by_key[key] for key, group in groups if key in by_key for glyph in built.id_to_vgroup_dict[group].family_members_with_points()}
    formula = VGroup(*glyphs)
    formula.shift([-formula.get_left()[0], -period.get_bottom()[1], 0])
    return Formula(formula, {i: owners[id(glyph)] for i, glyph in enumerate(glyphs) if id(glyph) in owners})


@lru_cache(maxsize=512)
def _warn_once(scene: str | None, tex: str, why: str) -> None:
    log.warning("%sformula $%s$ is drawn as plain text: %s", f"scene '{scene}': " if scene else "", tex, why)


class InlineText:
    """A :class:`~vidgen.inline_marks.MarkedText` with its formulas typeset (one that cannot be is plain
    text, with a warning; so is one beside right-to-left letters) and the style of its text."""

    def __init__(self, marked: MarkedText, style: Mapping[str, Any], theme: Theme, terms: bool) -> None:
        self.text, self.style = marked.text, style
        self.code_font = theme.font_for("code")
        _, self.pitch = _line_metrics(*(style[key] for key in ("font", "weight", "slant", "line_spacing")))
        self.formulas: dict[Run, Formula] = {}
        runs = []
        for run in marked.runs:
            if run.kind == "math":
                if has_rtl(self.text):
                    continue
                made = _typeset(run.tex, _term_colors(run.tex) if terms else ())
                if isinstance(made, str):
                    _warn_once(active_scene(), run.tex, made)
                    continue
                self.formulas[run] = made
            runs.append(run)
        self.runs = tuple(runs)

    def metrics(self) -> InlineMetrics:
        """What wraps the text and picks its font size."""
        return InlineMetrics(self)

    def pieces(self, start: int, end: int) -> list[Run]:
        """``text[start:end]`` as runs, the plain characters between the marked ones too."""
        out, position = [], start
        for run in self.runs:
            first, last = max(run.start, start), min(run.end, end)
            if first < last:
                out += [Run(position, first, "plain")] if position < first else []
                out.append(run if run in self.formulas else Run(first, last, run.kind))
                position = last
        return [*out, Run(position, end, "plain")] if position < end else out

    def font_of(self, kind: str) -> tuple[str, str, str]:
        """``(font, weight, slant)`` of a run of ``kind``."""
        font, weight, slant = (self.style[key] for key in ("font", "weight", "slant"))
        return self.code_font if kind == "code" else font, BOLD if kind == "bold" else weight, slant

    def paragraph(self, lines: Sequence[str], font_size: float, t2c: Mapping[str, Any] | None = None) -> LinewiseParagraph:
        """The text at ``font_size``, broken as ``lines`` (their formulas masked) are, its
        ``"[a:b]"`` places in the colours of ``t2c`` (a later one over an earlier)."""
        pitch = self.pitch * font_size / _REF_SIZE
        colors = [(*(int(index) for index in place[1:-1].split(":")), color) for place, color in (t2c or {}).items()]
        rows, shown, position = [], [], 0
        for number, line in enumerate(lines):
            end = position + len(line)
            row = self._row(position, end, font_size, colors)
            rows.append(row.shift([-row.get_x(), -number * pitch, 0]))
            shown.append(self.text[position:end])
            position = end + (self.text[end : end + 1] in (" ", "\n"))
        block = LinewiseParagraph("\n".join(shown), rows, self.style["alignment"] or "left", self.style["line_spacing"])
        if self.formulas:   # TeX's letters are smaller than their characters in a text font: lint takes the text's size
            smallest = min(formula.scale_in(self.pitch) for formula in self.formulas.values()) / FORMULA_SCALE
            heights = [glyph.height for row in rows for glyph in row if glyph.height > 0]
            block.cap_share = rows[0].capital_height * smallest / float(np.percentile(heights, FONT_PERCENTILE))
        return block

    def _row(self, start: int, end: int, font_size: float, spans: Sequence[tuple[int, int, Any]]) -> VGroup:
        """The glyphs of ``text[start:end]``, their baseline at y = 0, and ``baseline_mark``;
        ``spans``: places of the text and their colours."""
        letters = "H "
        colors, fonts, weights = {"[0:1]": _BASELINE_COLOR}, {}, {}
        places: dict[str, tuple[Formula, Any]] = {}
        for run in self.pieces(start, end):
            formula = self.formulas.get(run)
            edges = {run.start, run.end} | ({edge for a, b, _ in spans for edge in (a, b) if run.start < edge < run.end} if formula is None else set())
            for first, last in zip(sorted(edges), sorted(edges)[1:]):
                color = next((c for a, b, c in reversed(spans) if a <= first < b), None)
                text = self.text[first:last]
                if formula is not None:
                    text, place = "0", f"#{_FIRST_PLACE_COLOR + len(places):06X}"
                    places[place] = (formula, color)
                    color = place
                key = f"[{len(letters)}:{len(letters) + len(text)}]"
                letters += text
                font, weight, _ = self.font_of(run.kind)
                colors[key], fonts[key], weights[key] = color or self.style["color"], font, weight
        styled = {key: self.style[key] for key in ("font", "weight", "slant", "color")}
        built = RtlText(
            letters, reads_rtl=reads_right_to_left(self.text), t2c=colors, t2f=fonts, t2w=weights,
            font_size=font_size, should_center=False, **styled,
        )
        inked = [(glyph, glyph.get_fill_color().to_hex()) for glyph in built.submobjects if glyph.width > 1e-6]
        capital = next(glyph for glyph, color in inked if color == _BASELINE_COLOR)
        baseline = capital.get_bottom()[1]
        row, moved = VGroup(), 0.0
        row.capital_height = capital.height
        for glyph, color in inked:
            if color == _BASELINE_COLOR:
                continue
            glyph.shift([moved, -baseline, 0])
            if color not in places:
                row.add(glyph)
                continue
            formula, own = places[color]
            made = formula.glyphs.copy().scale(formula.scale_in(self.pitch) * font_size / _REF_SIZE, about_point=ORIGIN)
            made.shift([glyph.get_left()[0], 0, 0])
            for i, part in enumerate(made):
                part.set_color(own or formula.colors.get(i, self.style["color"]))
            row.add(*made)
            moved += made.width - glyph.width   # what follows closes up to the formula
        row.baseline_mark = VMobject(color=self.style["color"], fill_opacity=0, stroke_width=0).set_points([[row.get_x(), 0, 0]])
        row.glyphs_in_visual_order = True
        return row.add(row.baseline_mark)


def _term_colors(tex: str) -> tuple[tuple[str, str], ...]:
    """The TeX parts of ``tex`` that stand for a term of the video, and their colours."""
    from vidgen.scenes.equation_derivation import term_tex_colors

    return tuple(term_tex_colors(tex, active_terms()).items())


class InlineMetrics(_Metrics):
    """:class:`~vidgen.layout._Metrics` of an :class:`InlineText`, each word measured as it is drawn."""

    def __init__(self, inline: InlineText) -> None:
        self.inline = inline
        super().__init__(MarkedText(inline.text, inline.runs).masked("math"), *inline.font_of("plain"), inline.style["line_spacing"])
        tallest = max((f.glyphs.height * f.scale_in(self.pitch) for f in inline.formulas.values()), default=0.0)
        self.line_h = max(self.line_h, tallest)

    def _measure(self) -> None:
        self.space = _space_width(*self.style)
        self.sizes, self.inks, self.in_code = [], {}, []
        position = 0
        for paragraph, units in zip(self.texts, self.paragraphs):
            if CJK_CHAR.search(paragraph):
                self.inks[paragraph] = self._width(position, position + len(paragraph), _ink_width)
            sizes, in_code = [], []
            for text, spaced in units:
                kind = self.inline.pieces(position, position + 1)[0].kind   # of the space
                gap = _space_width(*self.inline.font_of(kind)) + self._bearing(position - 1) + self._bearing(position + 1) if spaced else 0.0
                in_code.append(bool(spaced) and kind == "code")
                position += spaced
                sizes.append((gap, self._width(position, position + len(text), _unit_width)))
                position += len(text)
            self.sizes.append(sizes)
            self.in_code.append(in_code)   # whether the space before each unit is code
            position += 1

    def units_for(self, limit: float) -> tuple[list[list[_Unit]], list[list[tuple[float, float]]]]:
        """As for every text, but code that fits on a line is one unit: it breaks only where it must."""
        paragraphs, all_sizes = [], []
        for units, sizes, in_code in zip(self.paragraphs, self.sizes, self.in_code):
            joined: list[_Unit] = []
            joined_sizes: list[tuple[float, float]] = []
            starts = [k for k, inside in enumerate(in_code) if not inside]
            for first, last in zip(starts, [*starts[1:], len(units)]):
                width = sum(gap + ink for gap, ink in sizes[first:last]) - sizes[first][0]
                if width <= limit:
                    joined.append(_Unit(" ".join(unit.text for unit in units[first:last]), units[first].spaced))
                    joined_sizes.append((sizes[first][0], width))
                else:
                    joined += units[first:last]
                    joined_sizes += sizes[first:last]
            paragraphs.append(joined)
            all_sizes.append(joined_sizes)
        return paragraphs, all_sizes

    def _width(self, start: int, end: int, measure: Callable[..., float]) -> float:
        """Width of ``text[start:end]`` at the reference size, each piece by ``measure`` in its font."""
        width, pieces = 0.0, self.inline.pieces(start, end)
        for run in pieces:
            formula = self.inline.formulas.get(run)
            if formula is not None:
                width += formula.glyphs.width * formula.scale_in(self.pitch)
                continue
            text, font = self.inline.text[run.start : run.end], self.inline.font_of(run.kind)
            word = text.strip(" \u00a0")   # code keeps its spaces, also as no-break spaces
            width += (len(text) - len(word)) * _space_width(*font)
            if word:
                first = run.start + text.index(word)
                last = first + len(word) - 1
                width += measure(word, *font) + sum(self._bearing(edge) for edge, beside in ((first, first > run.start), (last, last < run.end - 1)) if beside)
        return width + sum(self._bearing(run.start - 1) + self._bearing(run.start) for run in pieces[1:])

    def _bearing(self, index: int) -> float:
        """The space beside the character at ``index`` that is not ink, on one side: what the widths of the
        pieces leave out. A formula stands in the place of a ``0``."""
        run = self.inline.pieces(index, index + 1)[0]
        char, kind = ("0", "plain") if run in self.inline.formulas else (self.inline.text[index], run.kind)
        return 0.0 if char.isspace() or CJK_CHAR.match(char) else _side_bearings(char, *self.inline.font_of(kind)) / 2

    def narrowest(self, size: float, max_width: float) -> float:
        """Wide enough for the code that is whole in ``max_width``: it does not break for the balance."""
        widest = max(width for sizes in self.units_for(max_width * _REF_SIZE / size)[1] for _, width in sizes) * size / _REF_SIZE
        return min(max(super().narrowest(size, max_width), widest), max_width)

    def widest_ink(self, limit: float) -> float:
        return self.widest_unit

    def measured(self, lines: list[str], size: float) -> tuple[list[str], float]:
        inline = self.inline
        texts, widest = _lines_at_reference_size(_BrokenText(inline.text, inline.runs, tuple(inline.style.items()), inline.code_font, tuple(lines), inline))
        return list(texts), widest * size / _REF_SIZE


@dataclass(frozen=True)
class _BrokenText:
    """An :class:`InlineText` broken into ``lines``, equal to another that is drawn with the same widths."""

    text: str
    runs: tuple[Run, ...]
    style: tuple[tuple[str, Any], ...]
    code_font: str
    lines: tuple[str, ...]
    inline: InlineText = field(compare=False)


@lru_cache(maxsize=2048)
def _lines_at_reference_size(broken: _BrokenText) -> tuple[tuple[str, ...], float]:
    """The text of each line and the width of the widest at :data:`_REF_SIZE`: a layout that tries many
    sizes builds each way its text breaks once."""
    built = broken.inline.paragraph(broken.lines, _REF_SIZE)
    return tuple(built.lines_text.original_text.split("\n")), max(row.width for row in built)
