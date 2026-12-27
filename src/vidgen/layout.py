"""Layout and timing helpers shared by built-in scenes and project extensions.

Exported by ``vidgen.api``. The pure functions (:func:`wrap_lines`, :func:`distribute`,
:func:`nice_ticks`, :func:`format_value`, :func:`auto_format`, :func:`honest_format`) do not
touch Manim and are easy to unit-test; :func:`fit_text` and :func:`shrink_to_fit` build/scale mobjects.
"""

from __future__ import annotations

import math
import re
import shutil
import textwrap
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import lru_cache
from itertools import accumulate, chain, groupby
from typing import TYPE_CHECKING, Any, NamedTuple

from manim import NORMAL, Group, Mobject, Paragraph, Rectangle, RoundedRectangle, Text, VGroup, VMobject, config

from vidgen.drawable import prose_text
from vidgen.errors import EmptyTextError, VidgenError
from vidgen.helpers import resolve_color
from vidgen.icon_mobject import scale_icon_strokes
from vidgen.inline_marks import MarkedText, marked_text, plain_text
from vidgen.number_marks import NumberMarks, localized_number, marked_number
from vidgen.plotcore.numbers import MINUS, minus_first, sci_number
from vidgen.rtl_text import RtlParagraph, RtlText
from vidgen.runtime import current_theme
from vidgen.terms import active_terms, term_t2c
from vidgen.text_canvas import text_canvas
from vidgen.text_units import CJK, CJK_CHAR, COMBINING, has_rtl, normalize_text, reads_right_to_left, split_word
from vidgen.theme import Theme

if TYPE_CHECKING:
    from vidgen.inline_text import InlineText

# ----- text wrapping -------------------------------------------------------------------------


def wrap_lines(text: str, max_chars: int) -> list[str]:
    """Greedy word wrap of ``text`` into lines of at most ``max_chars`` characters.

    Explicit ``\\n`` breaks are honoured; whitespace is normalized (:func:`normalize_text`).
    Words longer than ``max_chars`` are never split (they get a line of their own), so
    ``"\\n".join(result)`` has the same length as the normalized text.
    """
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    out: list[str] = []
    for paragraph in normalize_text(text).split("\n"):
        if paragraph:
            out.extend(
                textwrap.wrap(paragraph, width=max_chars, break_long_words=False, break_on_hyphens=False)
            )
    return out


def _highlight_ranges(normalized: str, highlights: Mapping[str, Any]) -> dict[str, Any]:
    """``t2c`` entries ``"[a:b]" -> color`` for every occurrence of each highlight substring."""
    t2c: dict[str, Any] = {}
    flat = normalized.replace("\n", " ")
    for needle, color in highlights.items():
        needle = normalize_text(prose_text(needle)).replace("\n", " ")
        if not needle:
            continue
        start = flat.find(needle)
        while start != -1:
            t2c[f"[{start}:{start + len(needle)}]"] = color
            start = flat.find(needle, start + len(needle))
    return t2c


# Characters measured by the advance of a CJK character, in a unit that has CJK characters.
_CJK_ADVANCE = re.compile(f"[{CJK}“”‘’…]")


class _Unit(NamedTuple):
    """A piece of text that is never broken across lines."""

    text: str
    spaced: bool
    """Whether a space comes before it (unless it starts a line)."""


def _split_units(line: str) -> list[_Unit]:
    """The units of one line of normalized text, in order."""
    return [
        _Unit(piece, spaced=i > 0 and k == 0)
        for i, word in enumerate(line.split(" "))
        for k, piece in enumerate(split_word(word))
    ]


def _inserted_breaks(normalized: str, lines: Sequence[str]) -> list[int]:
    """Indices into ``normalized`` where wrapping it into ``lines`` added a ``\\n`` instead of
    turning a space into one."""
    added: list[int] = []
    position = 0
    for line in lines[:-1]:
        position += len(line)
        if normalized[position] in " \n":
            position += 1
        else:
            added.append(position)
    return added


def _moved_slices(t2c: Mapping[str, Any], added: Sequence[int]) -> dict[str, Any]:
    """``t2c`` with its ``"[a:b]"`` slices moved past the ``\\n`` characters ``added`` before the
    given indices; a slice across one covers it."""
    moved: dict[str, Any] = {}
    for key, color in t2c.items():
        start, end = (int(index) for index in key[1:-1].split(":"))
        start += sum(1 for index in added if index <= start)
        end += sum(1 for index in added if index < end)
        moved[f"[{start}:{end}]"] = color
    return moved


def shrink_to_fit(m: Mobject, max_width: float | None = None, max_height: float | None = None) -> Mobject:
    """Scale ``m`` down (never up) so it fits within ``max_width`` x ``max_height``; returns ``m``.

    Icons inside ``m`` keep their proportions (their strokes are scaled too)."""
    factor = 1.0
    if max_width is not None and m.width > max_width > 0:
        factor = min(factor, max_width / m.width)
    if max_height is not None and m.height > max_height > 0:
        factor = min(factor, max_height / m.height)
    if factor < 1.0:
        m.scale(factor)
        scale_icon_strokes(m, factor)
    return m


def text_plate(text: Mobject, fill: str, opacity: float = 0.88) -> Group:
    """``text`` on a rounded plate of colour ``fill`` (readable over a picture), drawn above
    most of a scene (z-index 3)."""
    plate = RoundedRectangle(width=text.width + 0.5, height=text.height + 0.3, corner_radius=0.12)
    plate.set_fill(fill, opacity=opacity).set_stroke(width=0).move_to(text)
    return Group(plate, text).set_z_index(3)


def fit_text(
    text: str,
    max_width: float,
    max_height: float | None = None,
    *,
    size: str | float = "body",
    color: Any = "text",
    weight: str = NORMAL,
    slant: str = NORMAL,
    align: str = "center",
    min_size: str | float | None = None,
    highlights: Mapping[str, Any] | None = None,
    line_spacing: float = 0.7,
    squeeze: float = 1.0,
    theme: Theme | None = None,
    font: str | None = None,
    role: str | None = None,
    balance: bool = False,
    terms: bool = True,
    rich: bool = False,
) -> Paragraph:
    """Text in the theme font, word-wrapped to ``max_width`` and fitted into ``max_height``.

    Starts at ``size`` (theme token or points). Lines are wrapped by measured width, at spaces and
    beside Chinese or Japanese characters (not before closing punctuation or after an opening
    bracket); if the block is taller than ``max_height`` the font size is reduced (re-wrapping each
    time) down to ``min_size`` (default: 60% of ``size``), after which the block is scaled down to fit.
    A word wider than ``max_width`` is not split: the whole text gets the font size at which it fits,
    even below ``min_size``.
    ``align`` is ``"center"``, ``"left"`` or ``"right"``. ``highlights`` maps substrings to
    colors (theme tokens or hex); every occurrence is colored, also across line breaks. Emoji are
    drawn as :func:`vidgen.drawable.prose_text` says.
    ``line_spacing`` is Manim's ``Paragraph`` setting (it scales with the font size; Manim's
    own default -1 sets lines almost touching). With ``squeeze > 1``, text that fits on one line
    at up to ``squeeze * max_width`` is scaled down instead of wrapped (good for links).
    ``font`` is a family name; without it, ``role`` picks the theme's family for a font role
    (``heading``, ``quote``... as ``theme.font_for(role)``), else the theme font is used.
    With ``balance``, wrapped lines are evened out: the text is wrapped at the narrowest width
    that keeps its number of lines (no lone last word). The video's terms (``terms:``, one colour
    per concept) are drawn in their colours where ``highlights`` does not colour them, unless
    ``terms=False`` (text on a coloured plate). With ``rich``, ``$formulas$``, `` `code` `` and
    ``**bold**`` in ``text`` are drawn as such (:mod:`vidgen.inline_marks`), and ``highlights`` and
    terms are found in its :func:`~vidgen.inline_marks.plain_text`. Returns a Manim ``Paragraph``
    (one submobject per line).
    """
    block, _ = fit_text_sized(
        text, max_width, max_height, size=size, color=color, weight=weight, slant=slant, align=align,
        min_size=min_size, highlights=highlights, line_spacing=line_spacing, squeeze=squeeze, theme=theme,
        font=font, role=role, balance=balance, terms=terms, rich=rich,
    )
    return block


def fit_text_sized(
    text: str,
    max_width: float,
    max_height: float | None = None,
    *,
    size: str | float = "body",
    color: Any = "text",
    weight: str = NORMAL,
    slant: str = NORMAL,
    align: str = "center",
    min_size: str | float | None = None,
    highlights: Mapping[str, Any] | None = None,
    line_spacing: float = 0.7,
    squeeze: float = 1.0,
    theme: Theme | None = None,
    font: str | None = None,
    role: str | None = None,
    balance: bool = False,
    terms: bool = True,
    slices: Mapping[str, str] | None = None,
    rich: bool = False,
) -> tuple[Paragraph, float]:
    """:func:`fit_text` that also returns the font size the text ends up at (points, after
    any final scaling), e.g. to tell whether it was shrunk below ``min_size``. ``slices``:
    ``"[a:b]"`` places of the normalized text and their colours, which win over the terms."""
    theme = theme or current_theme()
    font_size = float(theme.size(size))
    floor = float(theme.size(min_size)) if min_size is not None else font_size * 0.6
    marked = marked_text(text) if rich else None
    normalized = marked.text if marked else normalize_text(prose_text(text))
    if not normalized:
        raise EmptyTextError("fit_text: text is empty")
    kwargs: dict[str, Any] = {
        "font": font or (theme.font_for(role) if role else theme.font),
        "color": resolve_color(color, theme),
        "weight": weight,
        "slant": slant,
        "alignment": align,
        "line_spacing": line_spacing,
    }
    if highlights:
        kwargs["t2c"] = _highlight_ranges(
            normalized, {plain_text(k) if rich else k: resolve_color(v, theme) for k, v in highlights.items()}
        )
        if marked:
            kwargs["t2c"] = {marked.whole_slice(place): color for place, color in kwargs["t2c"].items()}
    if slices:
        kwargs["t2c"] = {**kwargs.get("t2c", {}), **slices}
    concepts = active_terms() if terms else ()
    if concepts:
        colored = term_t2c(normalized.replace("\n", " "), concepts, kwargs.get("t2c"))
        if marked:   # a term is not a letter of a formula
            colored = {place: color for place, color in colored.items() if marked.whole_slice(place) == place}
        if colored:
            kwargs["t2c"] = {**colored, **(kwargs.get("t2c") or {})}

    inline = _inline_text(marked, kwargs, theme, terms)

    def build(lines: list[str], font_size: float) -> Paragraph:
        return inline.paragraph(lines, font_size, kwargs.get("t2c")) if inline else _wrapped(normalized, lines, font_size, kwargs)

    if squeeze > 1.0 and "\n" not in normalized:
        line = build([normalized], font_size)
        if line.width <= max_width * squeeze:
            return _shrunk(line, font_size, max_width, max_height)
    # Search the font size arithmetically (word widths and line pitch scale linearly with the
    # size), then build the Paragraph once; re-wrap narrower if the estimate was off.
    metrics = inline.metrics() if inline else _Metrics(normalized, kwargs["font"], weight, slant, line_spacing)
    font_size = metrics.size_for_widest_unit(font_size, max_width)
    floor = min(floor, font_size)
    for _ in range(40):
        lines = metrics.wrap(font_size, max_width)
        if max_height is None or font_size <= floor or metrics.height(len(lines), font_size) <= max_height:
            break
        font_size = max(floor, font_size * 0.95)
    target = max_width
    if balance and len(lines) > 1:
        target = metrics.balanced(font_size, max_width, len(lines))
        lines = metrics.wrap(font_size, target)
    block = build(lines, font_size)
    for _ in range(3):
        if block.width <= max_width * 1.001 or len(lines) == metrics.unit_count:
            break
        target *= max_width / block.width * 0.98
        lines = metrics.wrap(font_size, target)
        block = build(lines, font_size)
    return _shrunk(block, font_size, max_width, max_height)


def _inline_text(marked: MarkedText | None, style: Mapping[str, Any], theme: Theme, terms: bool) -> InlineText | None:
    """What measures and builds ``marked`` with its formulas, code and bold words in the ``style`` of
    :func:`_paragraph`; ``None``: it has none that can be drawn."""
    if marked is None or not marked.runs:
        return None
    from vidgen.inline_text import InlineText

    inline = InlineText(marked, style, theme, terms)
    return inline if inline.runs else None


def fit_marked_text(
    text: str,
    spans: Sequence[tuple[int, int]],
    max_width: float,
    max_height: float | None = None,
    *,
    color: Any = "text",
    weight: str = NORMAL,
    slant: str = NORMAL,
    line_spacing: float = 0.7,
    theme: Theme | None = None,
    font: str | None = None,
    role: str | None = None,
    glyphs: bool = False,
    rich: bool = False,
    **kwargs: Any,
) -> tuple[Paragraph, float, list[VGroup]]:
    """:func:`fit_text` (same arguments) with the places of the ``spans`` of ``text``: the block,
    the font size it ends up at, and per span the invisible rectangles round its letters, one per
    line in reading order (more where text in the other direction parts them). ``spans`` are
    ``(start, end)`` in ``normalize_text(prose_text(text))`` and must not overlap. All rectangles
    have one height, the tallest letters'. They are not part of the block: move them with it.

    With ``glyphs`` the groups hold the glyphs of the spans instead, which may then overlap. They are
    the block's own: recolour or fade them, but do not add them to a scene apart from it.

    With ``rich``, ``spans`` are in ``normalize_text(prose_text(plain_text(text)))``; one with an edge
    in a formula takes all of it."""
    theme = theme or current_theme()
    family = font or (theme.font_for(role) if role else theme.font)
    if rich and (marked := marked_text(text)):
        spans = [marked.whole(*span) for span in spans]
    kwargs |= {"color": color, "weight": weight, "slant": slant, "line_spacing": line_spacing, "theme": theme, "font": family, "rich": rich}
    if glyphs:
        return _fit_span_glyphs(text, spans, max_width, max_height, **kwargs)
    block, size, owners = _probed_text(text, spans, max_width, max_height, **kwargs)
    pitch = _line_metrics(family, weight, slant, line_spacing)[1] * size / _REF_SIZE
    lines = [VGroup(*line) for line in _visible_glyphs(block)]
    drawn = [(-i * pitch, line) for i, line in enumerate(lines) if len(line)]
    top = max(line.get_top()[1] - baseline for baseline, line in drawn)
    bottom = min(line.get_bottom()[1] - baseline for baseline, line in drawn)
    boxes = [VGroup() for _ in spans]
    for baseline, line in drawn:
        for owner, run in groupby(line, key=lambda glyph: owners.get(id(glyph))):
            if owner is not None:
                marked = VGroup(*run)
                box = Rectangle(width=marked.width, height=top - bottom, stroke_width=0)
                boxes[owner].add(box.move_to([marked.get_x(), baseline + (top + bottom) / 2, 0]))
    if reads_right_to_left(plain_text(text) if rich else text):
        for i, box in enumerate(boxes):
            boxes[i] = VGroup(*sorted(box, key=lambda b: (-round(b.get_y(), 3), -b.get_x())))
    return block, size, boxes


def _fit_span_glyphs(
    text: str, spans: Sequence[tuple[int, int]], max_width: float, max_height: float | None, **kwargs: Any
) -> tuple[Paragraph, float, list[VGroup]]:
    """:func:`fit_marked_text` with ``glyphs``: the block as :func:`fit_text` draws it, unless a span
    cuts a ligature or a joined letter (then built with the spans apart)."""
    block, size = fit_text_sized(text, max_width, max_height, **kwargs)
    edges = sorted({edge for span in spans for edge in span})
    pieces = [piece for piece in zip(edges, edges[1:]) if any(start <= piece[0] and piece[1] <= end for start, end in spans)]
    probed, probed_size, owners = _probed_text(text, pieces, max_width, max_height, **kwargs)
    lines, probed_lines = _visible_glyphs(block), _visible_glyphs(probed)
    if [len(line) for line in lines] != [len(line) for line in probed_lines]:   # a ligature or a joined letter across an edge
        block, size, lines = probed, probed_size, probed_lines
    groups = [VGroup() for _ in spans]
    for glyph, probe in zip(chain(*lines), chain(*probed_lines)):
        owner = owners.get(id(probe))
        if owner is not None:
            for group, (start, end) in zip(groups, spans):
                if start <= pieces[owner][0] and pieces[owner][1] <= end:
                    group.add(glyph)
    return block, size, groups


def _probed_text(
    text: str, spans: Sequence[tuple[int, int]], max_width: float, max_height: float | None, *, color: Any = "text", theme: Theme | None = None, **kwargs: Any
) -> tuple[Paragraph, float, dict[int, int]]:
    """:func:`fit_text_sized` and, by the ``id`` of each visible glyph in one of the ``spans``, that
    span's index. Glyphs do not pair up with characters (ligatures, joined letters), so each span is
    built in a colour of its own, its glyphs are found by it and then painted in ``color``."""
    theme = theme or current_theme()
    ink = resolve_color(color, theme)
    probes = {f"#{0x010200 + i:06X}": i for i in range(len(spans))}
    slices = {f"[{start}:{end}]": probe for (start, end), probe in zip(spans, probes)}
    block, size = fit_text_sized(text, max_width, max_height, color=ink, theme=theme, slices=slices, **kwargs)
    owners: dict[int, int] = {}
    for glyph in chain(*_visible_glyphs(block)):
        owner = probes.get(glyph.get_fill_color().to_hex())
        if owner is not None:
            owners[id(glyph)] = owner
            glyph.set_color(ink)
    return block, size, owners


def _visible_glyphs(block: Paragraph) -> list[list[VMobject]]:
    """The glyphs of each line of ``block`` that draw something (a space may be an empty dot)."""
    return [[glyph for glyph in line if glyph.width > 1e-6] for line in block.chars]


def _wrapped(normalized: str, lines: list[str], font_size: float, kwargs: dict[str, Any]) -> Paragraph:
    """:func:`_paragraph` of ``normalized`` wrapped into ``lines``; the ``t2c`` slices in
    ``kwargs`` index ``normalized``."""
    added = _inserted_breaks(normalized, lines)
    if added and kwargs.get("t2c"):
        kwargs = {**kwargs, "t2c": _moved_slices(kwargs["t2c"], added)}
    return _paragraph(lines, font_size, kwargs)


def _paragraph(lines: list[str], font_size: float, kwargs: dict[str, Any]) -> Paragraph:
    """``Paragraph(*lines)``, built again without ligatures when the font draws some (e.g. "fi"
    in a serif heading font): Manim splits the glyphs into lines by counting characters, so one
    glyph for two letters would move a letter onto the next line ("fibrosis i / n a family"). One
    line, and lines without ligatures, are built exactly as before. Lines with right-to-left letters,
    and lines that have fewer glyphs than letters even so (Inter's "->", Hindi, combining accents,
    soft hyphens), are an :class:`RtlParagraph`, which builds each line by itself. Each line keeps
    its text and how it is drawn, which ``vidgen.scenes.baselines`` reads."""

    def styled_lines(block: Paragraph) -> Paragraph:
        by_line = isinstance(block, RtlParagraph)
        for row, line in zip(block, lines):
            row.line_style = (RtlText if has_rtl(line) else Text, line, kwargs["font"], kwargs["weight"], kwargs["slant"], not by_line and block.lines_text.disable_ligatures)
            row.glyphs_in_visual_order = by_line
        return block

    def line_by_line() -> Paragraph:
        _, pitch = _line_metrics(kwargs["font"], kwargs["weight"], kwargs["slant"], kwargs["line_spacing"])
        return styled_lines(RtlParagraph(*lines, pitch=pitch * font_size / _REF_SIZE, font_size=font_size, **kwargs))

    if any(has_rtl(line) for line in lines):
        return line_by_line()
    letters = sum(1 for line in lines for ch in line if not ch.isspace())
    with text_canvas(lines, font_size):
        block = Paragraph(*lines, font_size=font_size, **kwargs)
        if len(lines) > 1 and len(block.lines_text.chars) != letters:
            try:
                block = Paragraph(*lines, font_size=font_size, disable_ligatures=True, **kwargs)
            except ValueError:          # Manim refuses: still fewer glyphs than letters
                return line_by_line()
    return styled_lines(block)


def _shrunk(block: Paragraph, font_size: float, max_width: float, max_height: float | None) -> tuple[Paragraph, float]:
    """``block`` shrunk to fit, and its font size after shrinking."""
    before = block.width
    shrink_to_fit(block, max_width, max_height)
    return block, font_size * (block.width / before if before > 0 else 1.0)


_REF_SIZE = 48.0


@lru_cache(maxsize=4096)
def _ink_width(word: str, font: str, weight: str, slant: str) -> float:
    """Width of ``word`` at the reference size (cached across scenes)."""
    cls = RtlText if has_rtl(word) else Text
    with text_canvas([word], _REF_SIZE):
        return float(cls(word, font=font, font_size=_REF_SIZE, weight=weight, slant=slant).width)


def _unit_width(text: str, font: str, weight: str, slant: str) -> float:
    """Width of one unit at the reference size. CJK characters count with their advance: their
    ink is narrower, and a line of them would come out too wide."""
    if not CJK_CHAR.search(text):
        return _ink_width(text, font, weight, slant)
    text = re.sub(f"[{COMBINING}]", "", text)
    advance = _ink_width("一一", font, weight, slant) - _ink_width("一", font, weight, slant)
    others = [run for run in _CJK_ADVANCE.split(text) if run]
    return advance * len(_CJK_ADVANCE.findall(text)) + sum(_ink_width(run, font, weight, slant) for run in others)


@lru_cache(maxsize=64)
def _line_metrics(font: str, weight: str, slant: str, line_spacing: float) -> tuple[float, float]:
    """(line height, line pitch) at the reference size."""
    probe = Paragraph("Ag", "Ag", font=font, font_size=_REF_SIZE, weight=weight, slant=slant, line_spacing=line_spacing)
    return float(probe[0].height), float(probe[0].get_y() - probe[1].get_y())


def _space_width(font: str, weight: str, slant: str) -> float:
    """Width of a space between two words at the reference size."""
    return _ink_width("x x", font, weight, slant) - _ink_width("xx", font, weight, slant)


@lru_cache(maxsize=512)
def _side_bearings(char: str, font: str, weight: str, slant: str) -> float:
    """The space on both sides of ``char`` that is not ink, at the reference size."""
    style = (font, weight, slant)
    return _ink_width(f"{char} {char}", *style) - 2 * _ink_width(char, *style) - _space_width(*style)


class _Metrics:
    """Measured unit widths of one text, for wrapping at any font size without building it."""

    def __init__(self, normalized: str, font: str, weight: str, slant: str, line_spacing: float) -> None:
        self.style = (font, weight, slant)
        self.texts = normalized.split("\n")
        self.paragraphs = [_split_units(p) for p in self.texts]
        self.unit_count = sum(len(p) for p in self.paragraphs)
        self.line_h, self.pitch = _line_metrics(font, weight, slant, line_spacing)
        self._measure()

    def _measure(self) -> None:
        """Measure the units, per paragraph (gap before it, width), at the reference size."""
        self.widths = {u.text: _unit_width(u.text, *self.style) for p in self.paragraphs for u in p}
        # The ink of paragraphs with CJK characters: advances overestimate it (much after "。"), and a
        # short label must stay whole in a box as wide as its ink, such as a table column.
        self.inks = {p: _ink_width(p, *self.style) for p in self.texts if CJK_CHAR.search(p)}
        self.space = _space_width(*self.style)
        self.sizes = [[(self.space if u.spaced else 0.0, self.widths[u.text]) for u in p] for p in self.paragraphs]

    def size_for_widest_unit(self, size: float, max_width: float) -> float:
        """``size``, or the size at which the widest unit just fits ``max_width`` when it is wider."""
        limit = max_width * _REF_SIZE / size * 1.001
        widest = self.widest_ink(limit)
        return max_width * _REF_SIZE / widest * 0.998 if widest > limit > 0 else size

    def widest_ink(self, limit: float) -> float:
        """The widest ink of the units wider than ``limit`` (0: none): it decides, as for a built
        line; the advances of a CJK unit are wider."""
        return max((_ink_width(text, *self.style) for text, width in self.widths.items() if width > limit), default=0.0)

    def units_for(self, limit: float) -> tuple[list[list[_Unit]], list[list[tuple[float, float]]]]:
        """The units of each paragraph and their sizes for lines at most ``limit`` wide at the reference size."""
        return self.paragraphs, self.sizes

    def wrap(self, size: float, max_width: float) -> list[str]:
        """Greedy wrap at ``size`` points into lines at most ``max_width`` wide."""
        limit = max_width * _REF_SIZE / size
        lines: list[str] = []
        for paragraph, units, sizes in zip(self.texts, *self.units_for(limit)):
            if self.inks.get(paragraph, math.inf) <= limit * 1.001:
                lines.append(paragraph)
                continue
            line, width = units[0].text, sizes[0][1]
            for (text, spaced), (gap, ink) in zip(units[1:], sizes[1:]):
                if width + gap + ink <= limit:
                    line += f" {text}" if spaced else text
                    width += gap + ink
                else:
                    lines.append(line)
                    line, width = text, ink
            lines.append(line)
        return lines

    def height(self, n_lines: int, size: float) -> float:
        """Estimated height of ``n_lines`` lines at ``size`` points."""
        return (self.line_h + (n_lines - 1) * self.pitch) * size / _REF_SIZE

    @property
    def widest_unit(self) -> float:
        """Width of the widest unit at the reference size."""
        return max(width for sizes in self.sizes for _, width in sizes)

    def measured(self, lines: list[str], size: float) -> tuple[list[str], float]:
        """The text of the wrapped ``lines`` and the estimated width of the widest at ``size`` points."""

        def width(line: str) -> float:
            if line in self.inks:
                return self.inks[line] * size / _REF_SIZE
            units = _split_units(line)
            return (sum(self.widths[u.text] for u in units) + self.space * line.count(" ")) * size / _REF_SIZE

        return lines, max(width(line) for line in lines)

    def narrowest(self, size: float, max_width: float) -> float:
        """The least width :meth:`balanced` tries."""
        return max_width * 0.5

    def balanced(self, size: float, max_width: float, n_lines: int) -> float:
        """The narrowest width (down to :meth:`narrowest`) at which the text still wraps
        into ``n_lines`` lines."""
        lo, hi = self.narrowest(size, max_width), max_width
        for _ in range(12):
            mid = (lo + hi) / 2
            if len(self.wrap(size, mid)) <= n_lines:
                hi = mid
            else:
                lo = mid
        return hi


class TextMeasure(NamedTuple):
    """What :func:`measure_text` estimates for a wrapped text."""

    lines: list[str]
    """The text as it wraps, one string per line."""
    width: float
    """Width of the widest line (Manim units)."""
    height: float
    """Height of the block (Manim units)."""
    fits: bool
    """False when a word (or an unbreakable piece of CJK text) is wider than the width
    (``fit_text`` would scale the block down)."""


def measure_text(
    text: str,
    max_width: float,
    *,
    size: str | float = "body",
    weight: str = NORMAL,
    slant: str = NORMAL,
    line_spacing: float = 0.7,
    balance: bool = False,
    theme: Theme | None = None,
    font: str | None = None,
    role: str | None = None,
    rich: bool = False,
) -> TextMeasure:
    """How :func:`fit_text` (same arguments, no ``max_height``) would wrap ``text`` at ``size``,
    estimated from measured widths without building the text: cheap enough to try many
    sizes or widths when planning a layout. Estimates are within a few percent of the built
    ``Paragraph``; a text with marks (``rich``) is built once
    for each way its lines break, and its width is within 0.2%."""
    theme = theme or current_theme()
    font_size = float(theme.size(size))
    metrics = _metrics_of(text, weight, slant, line_spacing, theme, font, role, rich)
    lines = metrics.wrap(font_size, max_width)
    if balance and len(lines) > 1:
        lines = metrics.wrap(font_size, metrics.balanced(font_size, max_width, len(lines)))
    texts, widest = metrics.measured(lines, font_size)
    fits = min(widest, metrics.widest_unit * font_size / _REF_SIZE) <= max_width * 1.001
    return TextMeasure(texts, widest, metrics.height(len(lines), font_size), fits)


def _metrics_of(
    text: str, weight: str, slant: str, line_spacing: float, theme: Theme, font: str | None, role: str | None, rich: bool
) -> _Metrics:
    """The measured units of ``text`` in the style :func:`fit_text` gives it."""
    marked = marked_text(text) if rich else None
    normalized = marked.text if marked else normalize_text(prose_text(text))
    if not normalized:
        raise EmptyTextError("measure_text: text is empty")
    family = font or (theme.font_for(role) if role else theme.font)
    style = {"font": family, "color": resolve_color("text", theme), "weight": weight, "slant": slant, "alignment": None, "line_spacing": line_spacing}
    inline = _inline_text(marked, style, theme, terms=False)
    return inline.metrics() if inline else _Metrics(normalized, family, weight, slant, line_spacing)


def widest_piece(
    text: str, *, size: str | float = "body", weight: str = NORMAL, theme: Theme | None = None, font: str | None = None, role: str | None = None, rich: bool = False
) -> float:
    """Width of the widest piece of ``text`` that :func:`fit_text` (same arguments) keeps on one line
    where the line is long enough: a word or, with ``rich``, a formula or all of a piece of code."""
    theme = theme or current_theme()
    _, sizes = _metrics_of(text, weight, NORMAL, 0.7, theme, font, role, rich).units_for(math.inf)
    return max(width for paragraph in sizes for _, width in paragraph) * float(theme.size(size)) / _REF_SIZE


def timing_unit_width(unit: str, *, size: str | float = "body", weight: str = NORMAL) -> float:
    """Width (Manim units) that one of a text's :func:`~vidgen.text_units.timing_units` takes in a
    line of the theme's font, for the ``widths`` of :func:`~vidgen.cues.caption_cues`: its ink,
    and with Chinese or Japanese characters its advance, as no space separates it from the next."""

    def ink(text: str) -> float:
        return measure_text(text, math.inf, size=size, weight=weight).width

    return ink(f"一{unit}一") - ink("一一") if CJK_CHAR.search(unit) else ink(unit)


# ----- beats ---------------------------------------------------------------------------------


class BeatSteps(NamedTuple):
    """The steps of a beat a cut keeps: ``settled`` ones are on screen when it starts (left-out
    beats show them in the full video), its ``own`` ones play in it."""

    settled: list[Any]
    own: list[Any]


def kept_steps(plan: Sequence[Sequence[Any]], places: Iterable[int]) -> list[BeatSteps]:
    """The steps of each beat a cut keeps, from the full video's ``plan`` (the steps of each of its
    beats, as :func:`distribute` gives) and the ``places`` of the kept beats in it, in the order
    shown. A step plays once; one that only a later beat of the full video shows never plays."""
    shown: set[Any] = set()

    def take(steps: Iterable[Any]) -> list[Any]:
        new = [step for step in steps if step not in shown]
        shown.update(new)
        return new

    return [BeatSteps(take(step for beat in plan[:place] for step in beat), take(plan[place])) for place in places]


def distribute(n_steps: int, n_beats: int, closing: int = 0, reveals: Sequence[int | None] | None = None) -> list[list[int]]:
    """Assign ``n_steps`` reveal steps to ``n_beats`` beats; returns step indices per beat.

    With no more steps than beats, step ``i`` goes to beat ``i`` and the remaining beats get no
    step (they hold). With more steps than beats, steps are split into contiguous runs whose
    sizes differ by at most one (earlier beats get the extra ones). ``n_beats < 1`` counts as 1.

    The last ``closing`` steps are closing steps (a highlight, a verdict): when the steps before
    them have a beat each, they keep it, and the closing steps go to the beats left, or all to
    the last beat when none is left.

    ``reveals``: how many steps each beat takes (its ``reveals:``), ``None`` for a beat that shares
    the steps the numbers leave as above. Steps are handed out in order: when the numbers exceed
    them, later beats get fewer; those left when every beat has a number go to the last beat.
    """
    if n_steps < 0:
        raise ValueError("n_steps must not be negative")
    if closing < 0:
        raise ValueError("closing must not be negative")
    n_beats = max(1, n_beats)
    if reveals is not None and any(count is not None for count in reveals):
        return _distribute_reveals(n_steps, n_beats, closing, reveals)
    content = n_steps - min(closing, n_steps)
    if 0 < content < n_steps and content <= n_beats:
        plan = [[i] for i in range(content)]
        if content == n_beats:
            plan[-1] += range(content, n_steps)
            return plan
        return plan + [[content + k for k in beat] for beat in distribute(n_steps - content, n_beats - content)]
    if n_steps <= n_beats:
        return [[i] for i in range(n_steps)] + [[] for _ in range(n_beats - n_steps)]
    base, extra = divmod(n_steps, n_beats)
    out, start = [], 0
    for b in range(n_beats):
        size = base + (1 if b < extra else 0)
        out.append(list(range(start, start + size)))
        start += size
    return out


def _distribute_reveals(n_steps: int, n_beats: int, closing: int, reveals: Sequence[int | None]) -> list[list[int]]:
    if len(reveals) != n_beats:
        raise ValueError(f"reveals has {len(reveals)} entries for {n_beats} beats")
    left = n_steps
    sizes: list[int] = []
    for count in reveals:
        sizes.append(min(count or 0, left))
        left -= sizes[-1]
    sharing = [b for b, count in enumerate(reveals) if count is None]
    if sharing:
        closing_shared = max(0, closing - sum(sizes[sharing[-1] + 1 :]))   # the beats after them take the last steps
        for b, steps in zip(sharing, distribute(left, len(sharing), closing_shared)):
            sizes[b] = len(steps)
    else:
        sizes[-1] += left
    ends = list(accumulate(sizes))
    return [list(range(end - size, end)) for size, end in zip(sizes, ends)]


def reveals_mismatch(n_steps: int, reveals: Sequence[int | None]) -> str | None:
    """How the ``reveals`` of a scene's beats do not fit its ``n_steps`` steps: they ask for more,
    or give every beat a number and leave some over. ``None`` when they fit."""
    asked = sum(count or 0 for count in reveals)
    counts = f"its beats' reveals add up to {asked}, but it has {n_steps} reveal step(s)"
    if asked > n_steps:
        return f"{counts}; later beats show fewer"
    if asked < n_steps and None not in reveals:
        return f"{counts}; the last beat also shows the {n_steps - asked} left"
    return None


# ----- numbers -------------------------------------------------------------------------------


def nice_ticks(lo: float, hi: float, max_ticks: int = 6) -> list[float]:
    """Round tick values (steps of 1, 2, 2.5 or 5 x 10^k) covering ``lo..hi``.

    The first tick is ``<= lo`` and the last ``>= hi``; at most ``max_ticks`` ticks (at least 2).
    """
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        pad = abs(lo) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    max_ticks = max(2, max_ticks)
    raw = (hi - lo) / (max_ticks - 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    for mult in (1, 2, 2.5, 5, 10):
        step = mult * magnitude
        first = math.floor(lo / step + 1e-9) * step
        last = math.ceil(hi / step - 1e-9) * step
        count = round((last - first) / step) + 1
        if count <= max_ticks:
            break
    ticks = [first + i * step for i in range(count)]
    digits = max(0, -math.floor(math.log10(step)) + 2)
    return [round(t, digits) + 0.0 for t in ticks]


def needed_decimals(values: Sequence[float], most: int = 2) -> int:
    """How many decimals (up to ``most``) the values need to be shown exactly."""
    decimals = 0
    for v in values:
        text = f"{abs(float(v)):.{most}f}".rstrip("0")
        decimals = max(decimals, len(text.split(".")[1]) if "." in text else 0)
    return decimals


def exact_decimals(values: Sequence[float], most: int = 4) -> int | None:
    """How many decimals show every value exactly, float noise aside (``0.1 + 0.2`` -> 1);
    ``None`` when a value needs more than ``most`` (``1 / 3``)."""
    def ends_at(v: float, decimals: int) -> bool:
        return abs(v - round(v, decimals)) <= max(1e-9, 1e-15 * abs(v))

    numbers = [float(v) for v in values]
    return next((d for d in range(most + 1) if all(ends_at(v, d) for v in numbers)), None)


def honest_decimals(values: Sequence[float], difference: float | None = None, most: int = 6, *, exact: bool = True) -> int:
    """The decimals (up to 4) that show every value as written (not with ``exact=False``), else
    ``needed_decimals(values)``, or 3 to ``most`` when 2 decimals would write a false zero, a
    false whole number or two different values alike (also: a non-zero ``difference`` as zero).
    When even ``most`` decimals mislead, the count that misleads about the fewest values."""
    as_written = exact_decimals(values, min(most, 4)) if exact else None
    if as_written is not None:
        return as_written
    clean = [round(float(v), 6) for v in values]  # to 6 decimals: no float noise

    def misleading(decimals: int) -> int:
        written = [round(float(v), decimals) for v in values]
        false = sum((v != 0 and w == 0) or (w.is_integer() and not v.is_integer()) for v, w in zip(clean, written))
        alike = max(len(set(clean)) - len(set(written)), 0)
        no_difference = difference is not None and round(difference, 6) != 0 and round(difference, decimals) == 0
        return false + alike + no_difference

    return min((needed_decimals(values), *range(3, most + 1)), key=misleading)


def auto_format(values: Sequence[float], max_decimals: int | None = None) -> str:
    """A ``str.format`` pattern showing as many decimals as the values need (up to
    ``max_decimals``), with thousands separators: ``[1, 2]`` -> ``"{:,.0f}"``,
    ``[1.5, 2.25]`` -> ``"{:,.2f}"``. The default limit is 2; when every value is below 0.1
    and 2 decimals would write one as zero, it is three significant digits of the largest
    (at most 10 decimals): ``[0.0004, 0.0012]`` -> ``"{:,.4f}"``."""
    if max_decimals is None:
        max_decimals = 2
        top = max((abs(float(v)) for v in values), default=0.0)
        if top < 0.1 and any(v and round(float(v), 2) == 0 for v in values):
            max_decimals = min(2 - math.floor(math.log10(top)), 10)
    return f"{{:,.{needed_decimals(values, max_decimals)}f}}"


class _HonestFormat(str):
    """An automatic pattern of :func:`honest_format`: :func:`format_value` writes a value that it
    would print as zero as a power of ten, unless it :meth:`is_noise`."""

    #: The largest magnitude among the chart's values.
    largest: float = 0.0

    def is_noise(self, value: float) -> bool:
        """Whether ``value`` is a rounding error of sums like ``0.1 + 0.2 - 0.3``: about 1e-16 of
        the largest value and with more digits than anyone writes (a p-value ``2e-16`` is real)."""
        return 1e-20 * self.largest < abs(value) <= 1e-15 * self.largest and value != float(f"{value:.6g}")


def honest_format(values: Sequence[float], unlabelled: Sequence[float] = (), *, years: bool = False, exact: bool = True) -> str:
    """:func:`auto_format` for value labels: up to 4 decimals where these show every value as
    written (``[0.125, 5]`` -> ``"{:,.3f}"``; not with ``exact=False``) or where fewer would
    write a false zero, a false whole number or two different values alike. ``unlabelled``:
    other values of the chart, which count for :func:`auto_format` only, since no label can
    mislead about them.
    With this pattern :func:`format_value` writes a value too small for its decimals as a power
    of ten (``3 × 10⁻⁵``); ``str(pattern)`` is the plain pattern, which writes it as zero.
    ``years``: values that read as years (:func:`reads_as_years`) have no thousands separator."""
    if years and reads_as_years(values):
        return "{:.0f}"
    honest = f"{{:,.{honest_decimals(values, most=4, exact=exact)}f}}"
    pattern = _HonestFormat(max(auto_format([*values, *unlabelled]), honest, key=lambda fmt: int(fmt[4:-2])))
    pattern.largest = max((abs(float(v)) for v in [*values, *unlabelled]), default=0.0)
    return pattern


def format_value(value: float, fmt: str | None = None, unit: str = "", *, marks: NumberMarks | None = None) -> str:
    """Format a number for a label: ``fmt`` (``str.format`` pattern, default ``"{:,.0f}"``)
    then ``unit`` appended verbatim (``format_value(0.5, "{:.0%}")`` -> ``"50%"``,
    ``format_value(12.5, "{:.1f}", " ms")`` -> ``"12.5 ms"``). The number gets the decimal and
    thousands ``marks`` (default: the video's; text typed in ``fmt`` and ``unit`` stays as it is).
    A minus goes before a currency sign in ``fmt`` (:func:`minus_first`); a negative value that rounds
    to zero is written without its minus sign, or with a pattern of :func:`honest_format` as a
    power of ten."""
    pattern = fmt or "{:,.0f}"
    try:
        text = minus_first(pattern.format(marked_number(value, marks)))
    except (ValueError, IndexError, KeyError) as exc:
        raise VidgenError(f"invalid number format {pattern!r}: {exc}") from None
    rounds_to_zero = "0" in text and not re.search("[1-9]", text)  # "-inf" has no digit at all
    if rounds_to_zero and value != 0 and isinstance(fmt, _HonestFormat) and not fmt.is_noise(value):
        return localized_number(sci_number(float(f"{value:.3g}")).replace(MINUS, "-"), marks) + unit
    if text.startswith("-") and rounds_to_zero and math.copysign(1, value) < 0:  # -0.0 too
        text = text[1:]
    return text + unit


def reads_as_years(values: Sequence[float], whole: bool = True) -> bool:
    """Whether ``values`` are written like years, without a thousands separator: there are some,
    all in 1000..2100 and, unless ``whole`` is ``False`` (ticks: ``2017.5``), whole numbers."""
    return len(values) > 0 and all(1000 <= v <= 2100 and (not whole or float(v).is_integer()) for v in values)


def check_format(fmt: str) -> str:
    """Validate a number format pattern (for ``Params`` validators); returns it unchanged."""
    try:
        fmt.format(1234.5)
    except (ValueError, IndexError, KeyError) as exc:
        raise ValueError(f"invalid number format {fmt!r}: {exc}") from None
    return fmt


# ----- LaTeX ---------------------------------------------------------------------------------


def missing_latex_tools() -> list[str]:
    """Programs Manim needs for ``Tex``/``MathTex`` that are not on PATH (empty if all found)."""
    compiler = getattr(config.tex_template, "tex_compiler", "latex") or "latex"
    output = getattr(config.tex_template, "output_format", ".dvi")
    tools = [compiler] + (["dvisvgm"] if output in (".dvi", ".xdv") else [])
    return [tool for tool in tools if shutil.which(tool) is None]


def latex_available() -> bool:
    """True when ``Tex``/``MathTex`` can be rendered (LaTeX and dvisvgm found on PATH)."""
    return not missing_latex_tools()


LATEX_HINT = (
    "Install a TeX distribution: on Windows MiKTeX (https://miktex.org; it includes dvisvgm — "
    "open a new terminal afterwards), on macOS MacTeX, on Linux TeX Live plus dvisvgm "
    "(e.g. `apt install texlive texlive-latex-extra dvisvgm`)."
)


def require_latex(feature: str) -> None:
    """Raise a clear :class:`VidgenError` if LaTeX tools are missing (``feature`` names what
    needs them, e.g. ``"scene 'eq' (type equation)"``)."""
    missing = missing_latex_tools()
    if missing:
        raise VidgenError(f"{feature} needs LaTeX, but {' and '.join(missing)} not found on PATH. {LATEX_HINT}")
