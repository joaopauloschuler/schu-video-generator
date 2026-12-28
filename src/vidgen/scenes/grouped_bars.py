"""Grouped bars (``series`` on ``bar_chart``): 2 to 4 series side by side in each category, with a
legend. Their params, checks, target names and steps, and :class:`GroupedBars`, which builds them
with the layouts and labels of ``bar_chart``."""

from collections.abc import Callable, Sequence
from functools import partial
from typing import Any, NamedTuple

from vidgen.api import *

from .chart_numbers import UnchangedFloat
from .line_chart import LineChart

#: Most series, and most bars in all: more are too thin to read.
MAX_SERIES, MAX_BARS = 4, 24

#: Share of its slot a bar takes, and a group of bars, and how much of its place in the group each
#: bar fills.
BAR_SHARE, GROUP_SHARE, GROUP_FILL = 0.62, 0.84, 0.93

#: Most width of a vertical bar and height of a horizontal one.
MAX_BAR_WIDTH, MAX_BAR_HEIGHT = 1.8, 0.9

#: How opaque the bars are.
BAR_OPACITY = 0.92

#: Space under the legend.
LEGEND_GAP = 0.35

#: How much of a bar's place in the group its value label may take: the width of a vertical bar's,
#: the height of a horizontal one's.
LABEL_WIDTH, LABEL_HEIGHT = 0.93, 0.85

#: How much of a category's width the value label of its only vertical bar may take.
SLOT_LABEL_WIDTH = 0.92

#: How much narrower than its bar the box of a ``highlight`` starts, so that it stays in the gap to
#: the next bar.
BOX_INSET = 0.16


class BarSeries(SceneParams):
    """One series: ``name``, ``values`` (one per label) and an optional ``color``."""

    name: TranslatableStr = Field(min_length=1)
    """Series name (in the legend)."""
    values: list[UnchangedFloat]
    """One value per label; negatives allowed."""
    color: ThemeColor | None = None
    """Bar color; default: the colour of the video's term the name is (terms:), else the theme.palette color at the series' position (the next one when another series has it)."""


def bar_pitch(slot: float, per_slot: int, most: float) -> float:
    """The room for one bar across a slot of size ``slot`` that ``per_slot`` bars share, at most ``most``."""
    return min(slot * (BAR_SHARE if per_slot == 1 else GROUP_SHARE) / per_slot, most)


def check_series(params: Any) -> None:
    """Refuse ``series`` that cannot be drawn side by side, or params that do not go with it."""
    series, labels = params.series, params.labels
    if params.values:
        raise ValueError("values: goes in each entry of series (series: [{name, values}])")
    if not 2 <= len(series) <= MAX_SERIES:
        raise ValueError(f"series: give 2 to {MAX_SERIES} (one series: use values), not {len(series)}")
    for i, s in enumerate(series):
        if len(s.values) != len(labels):
            raise ValueError(f"series[{i}] {s.name!r} has {len(s.values)} values but there are {len(labels)} labels")
        for j, other in enumerate(series[:i]):
            if other.name == s.name:
                raise ValueError(f"series[{j}] and series[{i}] are both named {s.name!r}: give each its own name")
            if s.color is not None and other.color is not None and other.color.lower() == s.color.lower():
                raise ValueError(f"series {other.name!r} and {s.name!r} have the same color {s.color!r}: give each its own")
    blank = next((i for i, lab in enumerate(labels) if not lab), None)
    if blank is not None:
        raise ValueError(f"labels[{blank}] is empty; with series every category needs a label")
    twice = next((lab for i, lab in enumerate(labels) if lab in labels[:i]), None)
    if twice is not None:
        raise ValueError(f"labels: {twice!r} is used twice; with series each category needs its own label")
    ways_out = {
        "changes": "draw values (one bar per label), or the later values as another series",
        "sort": "write the labels and each series' values in the order you want",
        "reference_lines": "draw values (one bar per label), or give the line's value in the caption",
        "difference": "draw values (one bar per label)",
        "colors": "set color: on each entry of series",
    }
    for name, way_out in ways_out.items():
        if getattr(params, name) and name in params.model_fields_set:
            raise ValueError(f"{name}: not with series; {way_out}")
    names = [s.name for s in series]
    if params.highlight is not None and str(params.highlight) not in names:
        raise ValueError(f"highlight: {params.highlight!r} is not a series; give the name of one: {', '.join(names)}")
    if not params.stack and len(series) * len(labels) > MAX_BARS:
        raise ValueError(f"series: {len(series)} series x {len(labels)} labels are {len(series) * len(labels)} bars, at most {MAX_BARS} (use a line_chart or a table)")


def series_names(params: Any) -> list[str]:
    """Per series the targets ``series<N>``, ``series:<name>`` and its ``bar:<name>@<label>``."""
    return [name for i, s in enumerate(params.series, start=1) for name in (f"series{i}", f"series:{s.name}", *(f"bar:{s.name}@{lab}" for lab in params.labels))]


def series_steps(params: Any) -> list[RevealStep]:
    """One step per series (``reveal: all``: one, the last series), then the highlighted
    series' closing step. A series compares categories, so it neither rises nor falls."""
    count = len(params.series)
    steps = [RevealStep(f"series{i}", None) for i in ([count] if params.reveal == "all" else range(1, count + 1))]
    hi = params.highlight_index()
    return steps + ([RevealStep(f"series{hi + 1}", closing=True)] if hi is not None else [])


class BarPart(NamedTuple):
    """One bar of a series, built and placed."""

    mobject: VGroup
    """The bar, then its value label if it has one."""
    outline: Mobject
    """What the box of a ``highlight`` surrounds."""
    grow: Callable[[], list[Animation]]
    """The bar's entrance."""
    on_fill: tuple[tuple[Mobject, Mobject], ...] = ()
    """``(label, bar)`` when the label is written on the bar (see ``Target.on_fill``)."""


class GroupedBars:
    """Builds and reveals the bars of ``series`` for a ``BarChart`` scene (``chart``), with its
    layouts and labels. A bar is known by its number, counted through series after series."""

    def __init__(self, chart: Any) -> None:
        self.chart = chart
        self.params = chart.params
        self.categories = len(self.params.labels)
        self.values = self.params.all_values()
        self.bars: list[Target] = []

    def construct(self) -> None:
        """Draw the title, the legend, the axis and the categories whole, then the bars."""
        chart, p, n = self.chart, self.params, self.categories
        colors = self.colors()
        label_size = chart_label_size(p.label_size)
        title, cap, body = chart._header()
        legend = chart_legend([(self._legend_name(s.name, label_size, body.width), c, "box") for s, c in zip(p.series, colors)], body.width, size=label_size)
        legend.move_to([body.center[0], body.y1 - legend.height / 2, 0])
        geo, parts = self._build(body.below(legend, gap=LEGEND_GAP), label_size, colors)
        for i, category in enumerate(geo["labels"]):
            geo["cat"](category, i)

        entries = [entry for row in legend for entry in row]
        for s, series in enumerate(p.series):
            own = self._of(s)
            # its bars stand between those of the others, so a box goes round its legend entry
            chart.target([f"series{s + 1}", f"series:{series.name}"], VGroup(*[parts[k].mobject for k in own]),
                         entrance=partial(self._grow, own), outline=entries[s], on_fill=[pair for k in own for pair in parts[k].on_fill])
            for k in own:
                bar = parts[k]
                self.bars.append(chart.target(f"bar:{series.name}@{p.labels[k % n]}", bar.mobject, entrance=bar.grow, outline=bar.outline, on_fill=bar.on_fill))

        def frame() -> list[Animation]:   # entrance() skips a title an action revealed already
            shown = chart.entrance(title) if title is not None else []
            return [*shown, *[FadeIn(m) for m in (cap, legend, *geo["labels"]) if m is not None], Create(geo["axis"])]

        first, *rest = self._steps()
        closing = [] if p.highlight is None else [self._focus]
        chart.reveal([lambda: frame() + first(), *rest, *closing], fraction=0.75, cap=1.6, closing=len(closing))
        chart.finish()

    def _build(self, body: Region, label_size: float, colors: list[str]) -> tuple[dict, list[BarPart]]:
        """The layout inside ``body`` (as ``BarChart._vertical`` returns it) and every bar."""
        chart, p, n = self.chart, self.params, self.categories
        per_slot, hi = len(p.series), p.highlight_index()
        negative = any(v < p.baseline for v in self.values)
        horizontal, make_label = self._labels(body, label_size, negative, self.values, per_slot, p.label_format(), lambda k: k // n == hi)
        finals = [make_label(k, v) for k, v in enumerate(self.values)]
        layout = chart._horizontal if horizontal else chart._vertical
        geo = layout(body, finals, negative, label_size, self.values, per_slot)
        place = geo["place"]
        parts = []
        for k, v in enumerate(self.values):
            s, i = divmod(k, n)
            slot = i + (s - (per_slot - 1) / 2) * geo["step"]
            center, width, height = geo["box"](slot, v)
            rect = Rectangle(width=width, height=height).move_to(center).set_fill(colors[s], opacity=BAR_OPACITY).set_stroke(width=0)
            label = place(make_label(k, p.baseline), slot, p.baseline)
            outline = chart._outline(rect, place(finals[k], slot, v), v >= p.baseline, horizontal)
            outline.stretch_to_fit_height(max(height - BOX_INSET, 0.02)) if horizontal else outline.stretch_to_fit_width(max(width - BOX_INSET, 0.02))

            def show(value: float, k: int = k, label: Mobject = label, slot: float = slot) -> None:
                chart._relabel(label, place(make_label(k, value), slot, value))

            parts.append(BarPart(VGroup(rect, label), outline, partial(chart._grow_bar, rect, label, v, horizontal, show)))
        return geo, parts

    def _steps(self) -> list[Callable[[], list[Animation]]]:
        """What grows in each reveal step."""
        n, per_slot = self.categories, len(self.params.series)
        if self.params.reveal == "all":
            by_category = [k for i in range(n) for k in range(i, len(self.values), n)]
            return [partial(self._grow, by_category, together=per_slot)]
        return [partial(self._grow, self._of(s)) for s in range(per_slot)]

    def colors(self) -> list[str]:
        """One colour per series: its own, else its term's, else the palette's at its place or
        the next one no other series has."""
        theme, series = self.chart.theme, self.params.series
        colors = [theme.color(s.color) if s.color else LineChart._term_color(s.name) for s in series]
        for i, color in enumerate(colors):
            if color is None:
                free = [theme.palette_color(i + k) for k in range(len(theme.palette))]
                taken = {c.lower() for c in colors if c}
                colors[i] = next((c for c in free if c.lower() not in taken), free[0])
        return colors

    def _of(self, series: int) -> range:
        """The numbers of the bars of a series."""
        return range(series * self.categories, (series + 1) * self.categories)

    def _grow(self, bars: Sequence[int], together: int = 1, lag: float = 0.12) -> list[Animation]:
        """The bars with these numbers grow one after another, ``together`` at a time, without
        those on screen already; each starts when the one before has done the share ``lag``."""
        groups = [[a for k in bars[j : j + together] for a in self.chart.entrance(self.bars[k])] for j in range(0, len(bars), together)]
        growing = [AnimationGroup(*anims) for anims in groups if anims]
        return [LaggedStart(*growing, lag_ratio=lag)] if growing else []

    def _focus(self) -> list[Animation]:
        """Dim the bars of the other series and point out the values of the highlighted one."""
        own = self._of(self.params.highlight_index())
        color = self.chart.theme.color(self.params.highlight_color)
        others = [part for k, bar in enumerate(self.bars) if k not in own and self.chart.is_shown(bar) for part in bar.mobject]
        return [m.animate.set_opacity(0.4) for m in others] + [Indicate(self.bars[k].mobject[1], color=color, scale_factor=1.15) for k in own]

    def _legend_name(self, name: str, size: float, width: float) -> str:
        """``name`` broken into lines so that its legend entry is no wider than ``width``."""
        room = width - 2 * self.chart.text("H", size=size).height   # the swatch and the space after it
        text, chars = name, len(name)
        while chars > 8 and (wide := self.chart.text(text, size=size).width) > room:
            chars = min(chars - 1, int(chars * room / wide))
            text = "\n".join(wrap_lines(name, chars))
        return text

    def _labels(
        self, body: Region, label_size: float, negative: bool, values: list[float], per_slot: int, fmt: str, strong: Callable[[int], bool]
    ) -> tuple[bool, Callable[[int, float], Mobject]]:
        """Whether the bars of ``values``, ``per_slot`` in a category, are horizontal, and a
        function making the value label of bar number ``k`` at a value, at a size that fits its
        bar (bold when ``strong(k)``). Bars are vertical when their labels fit, else as shrinks
        the labels less; in a portrait frame more than 5 are horizontal."""
        chart, p, n = self.chart, self.params, self.categories
        floor = readable_size()
        wanted = max(float(chart.theme.size(p.value_size or ("body" if len(values) <= 6 else "caption"))), floor)

        def fitted(horizontal: bool) -> tuple[float, bool, float]:
            """The size of the labels, whether the unit stands under the number, and how much
            to scale them down where even the readable size does not fit."""
            if horizontal:
                width, row = chart._row_room(body, label_size, negative, per_slot)
                height = LABEL_HEIGHT * bar_pitch(row, per_slot, MAX_BAR_HEIGHT)
                most = max(floor, wanted * min(1.0, height / chart.text("0", size=wanted).height))
            else:
                slot = body.width * chart._plot_share() / n
                width = SLOT_LABEL_WIDTH * slot if per_slot == 1 else LABEL_WIDTH * bar_pitch(slot, per_slot, MAX_BAR_WIDTH)
                height, most = float("inf"), wanted
            style = chart._value_style(fmt, width, most, floor, values, strong, height)
            size, split = style or (floor, False)
            labels = [chart._value_label(v, fmt, size, split, strong(k)) for k, v in enumerate(values)]
            scale = min(1.0, height / max(m.height for m in labels))
            if style is None:
                scale = min(scale, chart._label_scale(labels, values, width, horizontal, negative))
            return size, split, scale

        horizontal = bool(p.horizontal) if p.horizontal is not None else chart.is_portrait and len(values) > 5
        size, split, scale = fitted(horizontal)
        if p.horizontal is None and scale < 1 and not horizontal:
            across = fitted(True)
            if across[2] > scale:
                horizontal, (size, split, scale) = True, across
        return horizontal, lambda k, v: chart._value_label(v, fmt, size, split, strong(k)).scale(scale)
