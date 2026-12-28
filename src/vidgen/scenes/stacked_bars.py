"""Stacked bars (``stack`` on ``bar_chart``, with ``series``): one bar per category, made of a segment
per series. Their checks and :class:`StackedBars`, which builds them with the layouts of ``bar_chart``."""

import math
from collections.abc import Callable
from functools import partial
from typing import Any

from vidgen.api import *

from .actions import dim_to
from .grouped_bars import BAR_OPACITY, BAR_SHARE, MAX_BAR_HEIGHT, MAX_BAR_WIDTH, BarPart, GroupedBars

#: Most bars: more leave the segments too narrow for their labels.
MAX_STACKS = 12

#: Share of its slot a bar takes: more than a bar without segments, whose label stands outside.
STACK_SHARE = 0.8

#: How much of its segment a value label may take; one that needs more is left out.
SEGMENT_WIDTH, SEGMENT_HEIGHT = 0.9, 0.8

#: Sizes tried for the value labels, as shares of the wanted one, before the readable size.
LABEL_STEPS = (1.0, 0.9, 0.8, 0.7, 0.6)

#: Stroke in the background's colour that parts a segment from the next, and the most of the segment's
#: length it takes, so that a thin one stays visible.
SEAM_WIDTH, SEAM_SHARE = 3, 1 / 3

#: How opaque a dimmed segment is, of its full opacity.
DIMMED = 0.4


def check_stack(params: Any) -> None:
    """Refuse ``series`` (that ``check_series`` accepts) which cannot be stacked, and params that do
    not go with ``stack``."""
    if len(params.labels) > MAX_STACKS:
        raise ValueError(f"stack: {len(params.labels)} labels, at most {MAX_STACKS} (use a line_chart or a table)")
    for s in params.series:
        for label, v in zip(params.labels, s.values, strict=True):
            if v < 0:
                raise ValueError(f"stack: series {s.name!r} has the negative value {v:g} at {label!r}; drop stack: to draw the series side by side")
    if params.baseline != 0:
        raise ValueError("baseline: not with stack; the segments of a bar add up from 0")
    if params.stack != "percent":
        return
    if params.unit:
        raise ValueError(f"unit: not with stack: percent, whose labels are shares in %; drop unit: {params.unit!r}, or use stack: true")
    if params.value_format and "%" in params.value_format:
        raise ValueError(f"value_format: {params.value_format!r} has a %, which stack: percent adds itself; use e.g. '{{:.1f}}'")
    for label, total in zip(params.labels, _totals(params)):
        if total == 0:
            raise ValueError(f"stack: percent: every series is 0 at {label!r}, so it has no shares; leave that label out, or use stack: true")


def _totals(params: Any) -> list[float]:
    """The total of each category, without float noise (0.1 + 0.2 is 0.3)."""
    return [float(f"{math.fsum(column):.15g}") for column in zip(*[s.values for s in params.series], strict=True)]


def _centre_digits(label: Mobject, rect: Rectangle) -> Mobject:
    """Put ``label`` in the middle of ``rect`` by its first digit's height, so that the comma of ``1,200``
    does not lift it over the labels beside it."""
    label.move_to(rect)
    return label.shift(UP * (rect.get_center()[1] - label[0].get_center()[1]))


class StackedBars(GroupedBars):
    """Builds and reveals one bar of segments per category. A segment is numbered as the bar of a
    group is. The totals at the bars' ends (``stack: true``) come with the last series."""

    def __init__(self, chart: Any) -> None:
        super().__init__(chart)
        self.totals = _totals(self.params)
        self.is_percent = self.params.stack == "percent"
        if self.is_percent:
            self.values = [100 * v / self.totals[k % self.categories] for k, v in enumerate(self.values)]
        self.total_labels: VGroup | None = None
        floor = readable_size()
        #: The size wanted for the segments' value labels, and the smallest scale that leaves them readable.
        self._wanted = max(float(chart.theme.size(self.params.value_size or ("body" if self.categories <= 6 else "caption"))), floor)
        self._smallest = floor / self._wanted

    def _build(self, body: Region, label_size: float, colors: list[str]) -> tuple[dict, list[BarPart]]:
        """The layout inside ``body``, every segment, and the totals."""
        chart, p, n = self.chart, self.params, self.categories
        if self.is_percent:
            fmt = p.value_format or honest_format([v if v < 100 == round(v, 1) else round(v, 1) for v in self.values])   # no false 100 %
            horizontal = p.horizontal if p.horizontal is not None else chart.is_portrait and n > 5
            ends, totals = [100.0] * n, [VGroup() for _ in range(n)]   # no labels over the bars, no room for them
        else:
            fmt = p.value_format or honest_format([*self.values, *self.totals])
            ends = self.totals
            horizontal, make_label = self._labels(body, label_size, False, ends, 1, fmt, lambda k: False)
            totals = [make_label(i, v) for i, v in enumerate(ends)]
        labels = self._segment_labels(fmt, colors)

        def lay_out(horizontal: bool) -> tuple[dict, list[Rectangle], list[bool], float]:
            """The layout, the segments, which of them have room for their label, and the labels' scale."""
            geo = (chart._horizontal if horizontal else chart._vertical)(body, totals, False, label_size, ends)
            rects = self._segments(geo["box"], colors, horizontal)
            return geo, rects, *self._fitting(labels, rects)

        geo, rects, fits, scale = lay_out(horizontal)
        if p.horizontal is None and not horizontal and max(m.width for m in labels) * self._smallest > SEGMENT_WIDTH * rects[0].width:
            across = lay_out(True)   # a label is too wide for any vertical segment
            if sum(across[2]) > sum(fits):
                horizontal, (geo, rects, fits, scale) = True, across
        geo["axis"].set_z_index(1)   # over the seam round the lowest segments
        if not self.is_percent:
            self.total_labels = VGroup(*[geo["place"](m, i, v) for i, (m, v) in enumerate(zip(totals, ends))])
        return geo, [
            self._part(rect, _centre_digits(label.scale(scale), rect).set_z_index(1) if has_room else None, horizontal)
            for rect, label, has_room in zip(rects, labels, fits)
        ]

    def _segments(self, box: Callable[..., tuple], colors: list[str], horizontal: bool) -> list[Rectangle]:
        """Every segment, each starting where the one of the series before it ends. ``box``: the
        layout's, whose bars are widened to ``STACK_SHARE`` of the slot."""
        n = self.categories
        rects, starts = [], [0.0] * n
        for k, v in enumerate(self.values):
            s, i = divmod(k, n)
            center, width, height = box(i, starts[i] + v, starts[i])
            starts[i] += v
            if horizontal:
                height = min(height * STACK_SHARE / BAR_SHARE, MAX_BAR_HEIGHT)
            else:
                width = min(width * STACK_SHARE / BAR_SHARE, MAX_BAR_WIDTH)
            rect = Rectangle(width=width, height=height).move_to(center).set_fill(colors[s], opacity=BAR_OPACITY)
            seam = min(SEAM_WIDTH, 100 * SEAM_SHARE * (width if horizontal else height))   # a stroke of 1 is 0.01 units wide
            rects.append(rect.set_stroke(self.chart.theme.background, width=seam))
        return rects

    def _segment_labels(self, fmt: str, colors: list[str]) -> list[Mobject]:
        """The value label of each segment, at the wanted size."""
        chart, n = self.chart, self.categories
        unit = "%" if self.is_percent else self.params.unit
        inks = [text_color_on(mix_colors(c, chart.theme.background, BAR_OPACITY)) for c in colors]
        return [chart.text(format_value(v, fmt, unit), size=self._wanted, color=inks[k // n]) for k, v in enumerate(self.values)]

    def _fitting(self, labels: list[Mobject], rects: list[Rectangle]) -> tuple[list[bool], float]:
        """Which ``labels`` fit their segment (a value of 0 has none), and the scale of them all:
        the largest at which as many fit as at the readable size."""

        def fitting(scale: float) -> list[bool]:
            return [
                v > 0 and m.width * scale <= SEGMENT_WIDTH * rect.width and m.height * scale <= SEGMENT_HEIGHT * rect.height
                for v, m, rect in zip(self.values, labels, rects)
            ]

        most = sum(fitting(self._smallest))
        scale = next((f for f in LABEL_STEPS if f > self._smallest and sum(fitting(f)) == most), self._smallest)
        return fitting(scale), scale

    def _part(self, rect: Rectangle, label: Mobject | None, horizontal: bool) -> BarPart:
        """A segment with its label: it grows from the end of the segment before it, then the
        label fades in."""
        inset = 2 * self.chart.outline_gap   # so that a box stays on the segment
        outline = Rectangle(width=max(rect.width - inset, 0.02), height=max(rect.height - inset, 0.02), stroke_width=0).move_to(rect)

        def grow() -> list[Animation]:
            seed = rect.copy().stretch(1e-3, 0 if horizontal else 1, about_edge=LEFT if horizontal else DOWN)
            growing = ReplacementTransform(seed, rect)
            return [growing if label is None else LaggedStart(growing, FadeIn(label, run_time=0.4), lag_ratio=1.0)]

        if label is None:
            return BarPart(VGroup(rect), outline, grow)
        return BarPart(VGroup(rect, label), outline, grow, ((label, rect),))

    def _steps(self) -> list[Callable[[], list[Animation]]]:
        """What grows in each reveal step: with ``reveal: all`` series after series, so that no
        segment stands over a gap; the totals after the last series."""
        steps = super()._steps()
        if self.params.reveal == "all":
            steps = [partial(self._grow, range(len(self.values)), together=self.categories, lag=1.0)]
        if self.total_labels is None:
            return steps
        *before, last = steps
        return [*before, lambda: [LaggedStart(*last(), FadeIn(self.total_labels, run_time=0.4), lag_ratio=1.0)]]

    def _focus(self) -> list[Animation]:
        """Dim the segments of the other series and point out the values of the highlighted one."""
        own = self._of(self.params.highlight_index())
        dimmed = [dim_to(bar, part, DIMMED) for k, bar in enumerate(self.bars) if k not in own for part in self.chart.on_screen_parts(bar)]
        labels = [label for k in own for label in self.bars[k].mobject[1:]]
        return dimmed + [Indicate(label, color=label.get_color(), scale_factor=1.15) for label in labels]
