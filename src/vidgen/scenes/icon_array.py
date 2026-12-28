"""``icon_array``: "9 in 100 people" as countable icons, one group coloured per beat, with an
optional side-by-side comparison."""

import logging
import math
from collections.abc import Callable
from typing import Any, NamedTuple

import numpy as np
from pydantic import StrictInt

from vidgen.api import *

from .baselines import text_baseline


log = logging.getLogger("vidgen.scenes")

#: Above this many, every item is a dot: an icon would be too small to read.
MAX_ICONS = 200
#: Up to this many items may stand in rows of five; larger arrays have rows of tens.
MAX_IN_FIVES = 25
#: Widest cell, Manim units, so a few icons do not fill the frame.
MAX_CELL = 1.6
#: Extra space after every ten columns and ten rows, as a share of a cell.
TENS_GAP = 0.35
#: Size of an icon, and diameter of a dot, as a share of its cell.
ICON_SHARE = 0.78
DOT_SHARE = 0.72


def array_shape(total: int, aspect: float) -> tuple[int, int]:
    """``(rows, cols)`` of an array of ``total`` items in an area of ``aspect`` (width / height):
    rows of ten, twenty..., of five up to :data:`MAX_IN_FIVES` items, or one row of up to ten;
    of these the shape with the largest cells, then the one with fewer columns."""
    choices = set(range(10, total + 10, 10)) if total > 10 else {total}
    if 5 < total <= MAX_IN_FIVES:
        choices.add(5)
    shapes = [(-(-total // cols), cols) for cols in sorted(choices)]
    return max(shapes, key=lambda shape: min(aspect / shape[1], 1 / shape[0]))   # max keeps the first of equals


def _cells(n: int) -> float:
    """Length of ``n`` cells in a row or column, in cells, with the gaps after every ten."""
    return n + (n - 1) // 10 * TENS_GAP


class IconGroup(SceneParams):
    """A group of the array: ``{count, label, color?}``."""

    count: StrictInt = Field(ge=0, le=1000)
    """How many of the icons belong to the group (a whole number, 0 allowed)."""
    label: TranslatableWords = Field(min_length=1)
    """What they are, beside the number ("have migraines")."""
    color: ThemeColor | None = None
    """Color of the group's icons and number; default: the palette in order."""

    @field_validator("count", mode="before")
    @classmethod
    def _whole_number(cls, value: Any) -> Any:
        refuse_changed_number(value, field="whole")
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(f"{value:g} is not a whole number of icons; use a larger total (2.5 in 100: write 5 with total: 200)")
        return value


class IconPanel(SceneParams):
    """One side of a comparison: ``{label, groups}``."""

    label: TranslatableWords = Field(min_length=1)
    """Heading of the panel ("Without vaccine")."""
    groups: list[IconGroup] = Field(min_length=1, max_length=4)
    """The panel's groups, {count, label, color?}, in order."""


class _Plan(NamedTuple):
    """The legend beside or under the arrays (see ``IconArray._plan``): ``legends`` holds each
    panel's legend rows, ``legend_size`` is the width and height they take, ``shape`` the rows and
    columns of the arrays and ``cell`` the side of their cells; ``factor`` scales the texts."""

    beside: bool
    legends: list[list[VGroup]]
    legend_size: tuple[float, float]
    shape: tuple[int, int]
    cell: float
    factor: float
    fits: bool


class _Array:
    """The icons of one panel: :attr:`rest` draws those not lit, ``lit[g]`` those of group ``g``
    (each a ``VGroup`` with one mobject per part of the icon, holding that part of every icon)."""

    def __init__(self, glyph: list[VMobject], centers: np.ndarray, counts: list[int], rest_color: str, colors: list[str]) -> None:
        self.starts = np.cumsum([0, *counts])
        self.counts = counts
        #: How many icons of each group are lit.
        self.shown = [0] * len(counts)
        #: Per part of the icon, its points in every icon: ``(items, points, 3)``.
        self.points = [part.points[None] + centers[:, None] for part in glyph]
        self.rest = VGroup(*(part.copy().set_color(rest_color) for part in glyph))
        self.lit = [VGroup(*(part.copy().set_color(color) for part in glyph)) for color in colors]
        self._draw(self.rest, np.ones(len(centers), dtype=bool))
        for g, layer in enumerate(self.lit):
            self._draw(layer, slice(self.starts[g], self.starts[g + 1]))

    def light(self, group: int, shown: int) -> None:
        """Light the first ``shown`` icons of ``group``; the others of it are drawn as the rest."""
        self.shown[group] = shown
        self._draw(self.lit[group], slice(self.starts[group], self.starts[group] + shown))
        unlit = np.ones(len(self.points[0]), dtype=bool)
        for start, n in zip(self.starts, self.shown):
            unlit[start : start + n] = False
        self._draw(self.rest, unlit)

    def _draw(self, layer: VGroup, items: slice | np.ndarray) -> None:
        for part, points in zip(layer, self.points):
            part.set_points(points[items].reshape(-1, 3))


class _CountUp(Animation):
    """Light the icons of a group one after another while its number counts up to the count.
    ``number(n)`` is the number's text for ``n`` icons, in place."""

    def __init__(self, array: _Array, group: int, text: Mobject, number: Callable[[int], Mobject], **kwargs: Any) -> None:
        super().__init__(array.rest, **kwargs)
        self.array = array
        self.group = group
        self.number = number
        self.glyphs = text.family_members_with_points()
        self.final = [glyph.points.copy() for glyph in self.glyphs]
        self.drawn: int | None = None

    def create_starting_mobject(self) -> Mobject:
        """No copy (the base class copies the mobject; nothing here reads it)."""
        return Mobject()

    def interpolate_mobject(self, alpha: float) -> None:
        """The icons lit so far, and their number; at the end the text as it was built."""
        total = self.array.counts[self.group]
        n = round(self.rate_func(alpha) * total)
        if n == self.drawn:
            return
        self.drawn = n
        self.array.light(self.group, n)
        outlines = self.final if n == total else [glyph.points for glyph in self.number(n).family_members_with_points()]
        for k, glyph in enumerate(self.glyphs):
            glyph.set_points(outlines[k] if k < len(outlines) else np.zeros((0, 3)))


@scene("icon_array")
class IconArray(NarratedScene):
    """"9 in 100 people" as countable icons in rows of ten. The first step shows the title and
    every icon unlit; each step colours the next group, one icon after another, while its number
    counts up. ``compare`` shows two or three arrays of the same total, side by side in 16:9 and
    stacked in 9:16, whose groups come panel by panel. Above 200 items the icons are dots.

    Action targets: ``title``, ``group<N>`` (1-based, counted across the panels),
    ``group:<label>`` (a label used once), ``panel<N>`` (with ``compare``) and ``rest`` (the
    icons not coloured).
    """

    outro = 0.5
    target_patterns = ("title", "group<N>", "group:<label>", "panel<N>", "rest")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any); ``group<N>`` (and ``group:<label>``) per group; ``panel<N>`` per
        panel of a comparison; ``rest`` if some icon is in no group."""
        names = ["title"] if params.title else []
        for n, group in enumerate(params.all_groups(), start=1):
            names += params.group_names(n, group)
        names += [f"panel{n}" for n in range(1, len(params.compare or []) + 1)]
        return names + (["rest"] if params.has_rest() else [])

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per group."""
        return [RevealStep(f"group{n}") for n in range(1, len(params.all_groups()) + 1)]

    class Params(SceneParams):
        title: TranslatableWords = ""
        """Optional title, on top."""
        total: StrictInt = Field(ge=1, le=1000)
        """How many icons there are ("9 in 100": 100), 1 to 1000."""
        icon: IconName = "user"
        """The icon (name or alias, see `vidgen list-icons`); above 200 items, dots are drawn instead."""
        groups: list[IconGroup] | None = Field(default=None, min_length=1, max_length=4)
        """The coloured groups, {count, label, color?}, one per beat. They do not overlap: an icon is in one group at most."""
        compare: list[IconPanel] | None = Field(default=None, min_length=2, max_length=3)
        """Instead of groups: two or three arrays to compare, {label, groups}, each with `total` icons."""
        rest_label: TranslatableWords = ""
        """What the icons outside every group are; shown with their number when the last group comes."""
        count_format: TranslatableStr = "{count} in {total}"
        """How a number is written, with {count} and {total}: '{count} out of {total}', '{count}', '{count} of {total:,}'."""
        color: ThemeColor = "text"
        """Color of the labels."""
        rest_color: ThemeColor = "dim"
        """Color of the icons not (yet) in a group and of their number; the icons are drawn weaker."""
        title_color: ThemeColor = "text"
        """Title color."""
        size: ThemeSize = "body"
        """Size of the labels (all texts are reduced together, not below the readable minimum, when space is short)."""
        number_size: ThemeSize = "heading"
        """Size of the numbers."""
        title_size: ThemeSize = "heading"
        """Title size (1.3x in a portrait frame)."""

        @field_validator("total", mode="before")
        @classmethod
        def _total_as_written(cls, value: Any) -> Any:
            refuse_changed_number(value, field="whole")
            return value

        @field_validator("count_format")
        @classmethod
        def _usable_format(cls, value: str) -> str:
            try:
                usable = value.format(count=123, total=456) != value.format(count=124, total=456)
            except (KeyError, IndexError, ValueError, TypeError, AttributeError) as error:
                raise ValueError(f"{value!r} is not a format with {{count}} and {{total}}: {error}") from None
            if not usable:
                raise ValueError(f"{value!r} does not show {{count}}")
            return value

        @model_validator(mode="after")
        def _counts(self) -> SceneParams:
            if (self.groups is None) == (self.compare is None):
                raise ValueError("give either groups (one array) or compare (two or three arrays)")
            for k, groups in enumerate(self.panel_groups()):
                where = "" if self.compare is None else f"compare[{k}]."
                labels = [group.label for group in groups]
                repeated = next((label for label in labels if labels.count(label) > 1), None)
                if repeated is not None:
                    raise ValueError(f"{where}groups: two groups are labelled {repeated!r}")
                used = sum(group.count for group in groups)
                if used > self.total:
                    raise ValueError(f"{where}groups: the counts add up to {used}, more than total: {self.total}; groups do not overlap, so take a group inside another out of it")
            return self

        def panel_groups(self) -> list[list[IconGroup]]:
            """The groups of each array."""
            return [self.groups or []] if self.compare is None else [panel.groups for panel in self.compare]

        def all_groups(self) -> list[IconGroup]:
            """Every group, panel by panel."""
            return [group for groups in self.panel_groups() for group in groups]

        def group_names(self, n: int, group: IconGroup) -> list[str]:
            """The target names of ``group``, the ``n``-th of all."""
            once = [other.label for other in self.all_groups()].count(group.label) == 1
            return [f"group{n}"] + ([f"group:{group.label}"] if once else [])

        def has_rest(self) -> bool:
            """Whether some icon of an array is in no group."""
            return any(sum(group.count for group in groups) < self.total for groups in self.panel_groups())

    #: Space between an array and its legend, between a panel and its heading and between panels, Manim units.
    legend_gap = 0.55
    heading_gap = 0.35
    panel_gap = 0.8
    #: Most of a panel's width a legend beside the array takes, and of its height one under it.
    beside_share = 0.46
    under_share = 0.5
    #: In a vertical frame the texts are larger by this factor while they fit (as in ``bullets``).
    portrait_growth = 1.3
    #: How strong the unlit icons are, against the background.
    rest_strength = 0.55

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        title = None
        if p.title:
            title = chart_title(p.title, size=p.title_size, color=p.title_color, area=self.safe_area)
            body = body.below(title, gap=0.45)
        arrays, headings, rows = self._layout(body)
        legends = [panel_rows[: len(array.lit)] for array, panel_rows in zip(arrays, rows)]
        rest_rows = [panel_rows[len(array.lit) :] for array, panel_rows in zip(arrays, rows)]   # one with rest_label, else none

        arrive = squish_rate_func(smooth, 0, 0.45)   # the title and unlit icons come first, then the group counts up

        def unlit(k: int) -> list[Animation]:
            """The entrance of what panel ``k`` shows before its groups: its heading and icons."""
            return [Fade(part, rate_func=arrive) for part in (*headings[k], arrays[k].rest) if not self.on_screen_parts(part)]

        def light(k: int, g: int) -> list[Animation]:
            """The entrance of group ``g`` of panel ``k``, after the panel's own if it is not shown yet."""
            before, row = unlit(k), legends[k][g]
            start = 0.35 if before else 0.0
            appear = squish_rate_func(smooth, start, start + 0.3)
            count_up = _CountUp(arrays[k], g, row[0], self._number_at(row[0]), rate_func=squish_rate_func(smooth, start, 1))
            # the icons are not faded in: each replaces an unlit one, which would show as a gap
            return [*before, Add(arrays[k].lit[g]), Fade(row, rate_func=appear), count_up]

        top = self.target("title", title, entrance=lambda: [FadeIn(title, shift=DOWN * 0.15, rate_func=arrive)]) if title is not None else None
        order = [(k, g) for k, array in enumerate(arrays) for g in range(len(array.lit))]
        groups = [
            self.target(p.group_names(n, group), VGroup(arrays[k].lit[g], legends[k][g]), entrance=lambda k=k, g=g: light(k, g), outline=legends[k][g])
            for n, (group, (k, g)) in enumerate(zip(p.all_groups(), order), start=1)
        ]
        for k in range(len(p.compare or [])):
            parts = VGroup(*headings[k], arrays[k].rest, *arrays[k].lit, *rows[k])
            self.target(f"panel{k + 1}", parts, entrance=lambda k=k: unlit(k))
        if p.has_rest():
            everything = VGroup(*(array.rest for array in arrays), *(row for panel_rows in rest_rows for row in panel_rows))
            self.target("rest", everything, entrance=lambda: [a for k in range(len(arrays)) for a in unlit(k)])

        def step(n: int) -> Callable[[], list[Animation]]:
            k, g = order[n]

            def build() -> list[Animation]:
                anims = self.entrance(groups[n])
                if not any(isinstance(a, _CountUp) for a in anims):   # a carried copy moves in: no counting
                    arrays[k].light(g, arrays[k].counts[g])
                if n == 0:
                    arriving = {id(a.mobject) for a in anims if isinstance(a, Fade)}
                    others = [a for i in range(len(arrays)) for a in unlit(i) if id(a.mobject) not in arriving]
                    anims = (self.entrance(top) if top is not None else []) + others + anims
                if g == len(arrays[k].lit) - 1:
                    anims += [Fade(row) for row in rest_rows[k] if not self.on_screen_parts(row)]
                return anims

            return build

        self.reveal([step(n) for n in range(len(order))], cap=1.6)
        self.finish()

    def _number_at(self, text: Mobject) -> Callable[[int], Mobject]:
        """The number ``text`` as it reads for ``n`` icons, where ``text`` stands: what follows
        the count stays in place while the count grows by a digit."""
        final = [glyph.copy() for glyph in text.family_members_with_points()]
        size = text.font_size

        def number(n: int) -> Mobject:
            drawn = self._number(n, size)
            glyphs = drawn.family_members_with_points()
            if self.params.count_format.startswith("{count"):
                return drawn.shift(final[-1].get_corner(DR) - glyphs[-1].get_corner(DR))
            return drawn.shift(final[0].get_corner(DL) - glyphs[0].get_corner(DL))

        return number

    # ----- layout --------------------------------------------------------------------------------

    def _color(self, index: int, group: IconGroup) -> str:
        """The colour of ``group``, the panel's group ``index`` (0-based): its own, or the palette's."""
        return self.theme.color(group.color) if group.color else self.theme.palette_color(index)

    def _number(self, n: int, size: float, color: Any = "text") -> Mobject:
        """A count as ``count_format`` writes it."""
        return self.text(self.params.count_format.format(count=marked_number(n), total=marked_number(self.params.total)), size=size, color=color, weight=BOLD)

    def _layout(self, body: Region) -> tuple[list[_Array], list[list[Mobject]], list[list[VGroup]]]:
        """Per panel, placed in ``body``: its icons, its heading (none for a single array) and its
        legend rows, one per group and one for the rest with ``rest_label``."""
        p = self.params
        panels = p.panel_groups()
        n = len(panels)
        columns, lines = (1, n) if self.is_portrait else (n, 1)
        width = (body.width - (columns - 1) * self.panel_gap) / columns
        height = (body.height - (lines - 1) * self.panel_gap) / lines
        for growth in (self.portrait_growth, 1.0) if self.is_portrait else (1.0,):
            headings: list[list[Mobject]] = [
                [fit_text(panel.label, width, size=self._points(p.size, growth), color=p.color, weight=BOLD, balance=True)] for panel in p.compare or []
            ] or [[]]
            head = max((heading.height + self.heading_gap for panel in headings for heading in panel), default=0.0)
            plan = max((self._plan(width, height - head, beside, growth) for beside in (True, False)), key=lambda pl: (pl.fits, pl.cell * pl.factor))
            if plan.fits:
                break
        blocks: list[VGroup] = []
        for k in range(n):
            field = Rectangle(width=_cells(plan.shape[1]) * plan.cell, height=_cells(plan.shape[0]) * plan.cell)
            legend = VGroup(*plan.legends[k], Rectangle(width=plan.legend_size[0], height=plan.legend_size[1]).move_to(ORIGIN, aligned_edge=UL))
            legend.next_to(field, RIGHT if plan.beside else DOWN, buff=self.legend_gap)
            block = VGroup(field, legend)
            for heading in headings[k]:
                block.add(heading.next_to(block, UP, buff=self.heading_gap))
            blocks.append(block)
        step = DOWN * (max(block.height for block in blocks) + self.panel_gap) if self.is_portrait else RIGHT * (width + self.panel_gap)
        for k, block in enumerate(blocks):
            block.shift(step * k)
        whole = VGroup(*blocks)
        if not plan.fits:
            log.warning("scene '%s': the array's labels do not fit this frame at the readable size; shorten them or use fewer groups", self.spec.id)
            shrink_to_fit(whole, body.width, body.height)
        whole.move_to(body.center)
        return [self._array(block[0], plan.shape[1], groups) for block, groups in zip(blocks, panels)], headings, plan.legends

    def _points(self, size: str | float, factor: float) -> float:
        """Font size ``factor`` x ``size``, not below the readable minimum (or ``size``, if that is smaller)."""
        wanted = float(self.theme.size(size))
        return max(wanted * factor, min(wanted, readable_size()))

    def _plan(self, width: float, height: float, beside: bool, growth: float) -> _Plan:
        """The arrays and their legends in panels of ``width x height``, with the legend beside or
        under the array: the texts ``growth`` x their sizes, or as much smaller as they must be to
        leave the array its share of the panel (:attr:`beside_share`, :attr:`under_share`)."""
        p = self.params
        room = (width * self.beside_share, height) if beside else (width, height * self.under_share)
        factor = growth
        while True:
            legends = self._legends(room[0], beside, factor)
            used = VGroup(*(row for legend in legends for row in legend))
            fits = used.width <= room[0] + 1e-6 and used.height <= room[1] + 1e-6
            smallest = all(self._points(s, factor) == self._points(s, 0.0) for s in (p.size, p.number_size))
            if fits or smallest:
                break
            factor *= 0.94
        area = (width - used.width - self.legend_gap, height) if beside else (width, height - used.height - self.legend_gap)
        rows, cols = array_shape(p.total, area[0] / area[1])
        cell = min(area[0] / _cells(cols), area[1] / _cells(rows), MAX_CELL)
        return _Plan(beside, legends, (used.width, used.height), (rows, cols), cell, factor, fits)

    def _legends(self, width: float, beside: bool, factor: float) -> list[list[VGroup]]:
        """Per panel its legend rows ``VGroup(number, label)``, the legend's upper left corner at
        the origin: the label on the number's line where every label fits there in one line
        (never ``beside`` the array), else under it. Rows of one position line up across the panels."""
        p = self.params
        label_size, number_size = self._points(p.size, factor), self._points(p.number_size, factor)
        contents: list[list[tuple[int, str, str]]] = []   # count, label, number colour
        for groups in p.panel_groups():
            contents.append([(group.count, group.label, self._color(g, group)) for g, group in enumerate(groups)])
            if p.rest_label:
                contents[-1].append((p.total - sum(group.count for group in groups), p.rest_label, p.rest_color))
        numbers = [[self._number(n, number_size, color) for n, _, color in panel] for panel in contents]
        column = max(number.width for panel in numbers for number in panel) + 0.35
        longest = max(measure_text(text, math.inf, size=label_size).width for panel in contents for _, text, _ in panel)
        inline = not beside and column + longest * 1.04 <= width   # measured widths are a few percent off
        cap = self.text("H", size=label_size).height
        rows: list[list[VGroup]] = []
        for panel, panel_numbers in zip(contents, numbers):
            rows.append([])
            for (_, text, _), number in zip(panel, panel_numbers):
                label = fit_text(text, width, size=label_size, color=p.color, align="left" if inline or beside else "center", balance=True)
                number.shift(DOWN * text_baseline(number))
                label.shift(DOWN * (text_baseline(label[0]) + (0.0 if inline else 1.9 * cap)))
                if inline:
                    number.shift(RIGHT * (column - 0.35 - number.get_right()[0]))
                    label.shift(RIGHT * (column - label.get_left()[0]))
                else:
                    for text_block in (number, label):
                        text_block.set_x(0.0, LEFT if beside else ORIGIN)
                rows[-1].append(VGroup(number, label))
        y = 0.0
        for i in range(max(len(panel) for panel in rows)):
            line = [panel[i] for panel in rows if i < len(panel)]
            top = max(row.get_top()[1] for row in line)
            last = min(text_baseline(row[1][-1]) for row in line)
            for row in line:
                row.shift(UP * (y - top))
            y -= top - last + 2.2 * cap
        legend = VGroup(*(row for panel in rows for row in panel))
        legend.shift(LEFT * legend.get_left()[0])
        return rows

    def _array(self, field: Mobject, cols: int, groups: list[IconGroup]) -> _Array:
        """The icons of an array of ``cols`` columns drawn in ``field``, row by row from the upper left."""
        p = self.params
        cell = field.width / _cells(cols)
        row, col = np.divmod(np.arange(p.total), cols)
        x = field.get_left()[0] + (col + 0.5 + col // 10 * TENS_GAP) * cell
        y = field.get_top()[1] - (row + 0.5 + row // 10 * TENS_GAP) * cell
        colors = [self._color(g, group) for g, group in enumerate(groups)]
        rest = mix_colors(p.rest_color, self.theme.background, self.rest_strength)
        return _Array(self._glyph(cell), np.stack([x, y, np.zeros(p.total)], axis=1), [group.count for group in groups], rest, colors)

    def _glyph(self, cell: float) -> list[VMobject]:
        """The parts of one icon (above :data:`MAX_ICONS` items: a dot) for a cell, its drawing centred on the origin."""
        if self.params.total > MAX_ICONS:
            return [Dot(radius=cell * DOT_SHARE / 2)]
        drawing = icon(self.params.icon, height=1.0, stroke_width=2.5, theme=self.theme)
        parts = VGroup(*(m for part in drawing.parts for m in part.get_family() if m.has_points()))
        line = max(part.get_stroke_width() for part in parts) * 0.01   # in Manim units, as Cairo draws it
        drawing.scale(cell * ICON_SHARE / (max(parts.width, parts.height) + line))
        return list(parts.shift(-parts.get_center()))
