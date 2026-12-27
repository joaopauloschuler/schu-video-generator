"""``waterfall``: how one number becomes another, a bar per change, each from where the one before ends."""

import logging
import math
import re
from collections.abc import Callable, Sequence
from decimal import Decimal
from functools import cached_property
from typing import Any, Literal, NamedTuple

import numpy as np

from vidgen.api import *

from .actions import dim_to
from .baselines import text_baseline
from .chart_numbers import MOST_DECIMALS, UnchangedFloat, signed_value
from .grouped_bars import MAX_BAR_WIDTH
from .icon_grid import labelled_index
from .key_number import MINUS
from .ranges import BAR_SHARE_BELOW, FILLED_STACKED, SIDE_GAP, TALLEST_ROW, WIDTH_SLACK, shrinking_sizes

log = logging.getLogger("vidgen.scenes")

#: Width of a bar as a share of its column, and the widest column (units).
BAR_SHARE, WIDEST_COLUMN = 0.7, 3.0
#: The share of its column a label and a value may take.
TEXT_SHARE = 0.88
#: Most of the height the labels under the columns take, and the space (units) above them.
LABELS_SHARE, LABELS_GAP = 0.3, 0.25
#: Space (units) between a column and its value.
VALUE_GAP = 0.14
#: In rows, the space (units) between the texts and the bar below them, and the least height of a bar.
LABEL_GAP, THINNEST_BAR = 0.05, 0.1
#: In rows, the texts stand this far (units) inside both ends of the bars, where lines run down.
INDENT = 0.15
#: Space (units) a line leaves around a text in its way, and the shortest piece of it that is drawn.
LINE_GAP, SHORTEST_LINE = 0.05, 0.03
#: No bar is shorter than this (units): a small change beside a large total stays visible.
SHORTEST_BAR = 0.06


#: The decimals of a number format, and whether it multiplies by 100.
FIXED_DECIMALS = re.compile(r"\.(\d+)([f%])\}")


class WaterfallStart(SceneParams):
    """The first bar: ``{label, value}``."""

    label: TranslatableWords = Field(min_length=1)
    """The bar's name."""
    value: UnchangedFloat
    """The number everything starts from (not 0)."""


class WaterfallStep(SceneParams):
    """One step: ``{label, change}``, or ``{label, subtotal: true}``."""

    label: TranslatableWords = Field(min_length=1)
    """The bar's name; each bar needs one of its own."""
    change: UnchangedFloat | None = None
    """What is added (250) or taken away (-620); not 0."""
    subtotal: bool = False
    """true, instead of change: a full bar with the sum so far."""

    @model_validator(mode="after")
    def _change_or_subtotal(self) -> SceneParams:
        if self.change is None and not self.subtotal:
            raise ValueError(f"{self.label!r} needs a change (a number) or subtotal: true")
        if self.change is not None and self.subtotal:
            raise ValueError(f"{self.label!r} has change and subtotal: true; a subtotal is the sum so far: give one of the two")
        if self.change == 0:
            raise ValueError(f"{self.label!r}: change is 0, which has no bar; leave the step out")
        return self


class WaterfallTotal(SceneParams):
    """The last bar: ``{label, value?}``."""

    label: TranslatableWords = Field(min_length=1)
    """The bar's name."""
    value: UnchangedFloat | None = None
    """Optional: the result you expect; an error when start and changes do not add up to exactly this."""


class WaterfallBar(NamedTuple):
    """One bar: a full one from 0, or a change from one sum to the next."""

    label: str
    start: float
    end: float
    change: float | None
    """``None``: a full bar (start, subtotal or total)."""


def running_totals(start: float, changes: Sequence[float | None]) -> list[Decimal]:
    """The sum after the start and after each of ``changes`` (``None``, a subtotal, leaves it), exact in
    the digits the numbers are written with (0.1 + 0.2 is 0.3)."""
    totals = [Decimal(repr(start))]
    for change in changes:
        totals.append(totals[-1] + Decimal(repr(change or 0)))
    return totals


def wrong_sum(bars: Sequence[WaterfallBar], pattern: str) -> WaterfallBar | None:
    """The first subtotal or total that the numbers before it do not add up to as ``pattern`` rounds
    them (1.4 + 1.4 = 2.8 written as 1, 1 and 3)."""
    fixed = FIXED_DECIMALS.search(pattern)
    if fixed is None:
        return None
    decimals = int(fixed[1]) + (2 if fixed[2] == "%" else 0)
    shown = Decimal(0)
    for i, bar in enumerate(bars):
        number = Decimal(f"{bar.end if bar.change is None else bar.change:.{decimals}f}")
        if bar.change is not None:
            shown += number
        elif i > 0 and number != shown:
            return bar
        else:
            shown = number
    return None


class _Plan(NamedTuple):
    """One candidate layout."""

    is_rows: bool
    """Whether the bars lie in rows under their texts, not in columns over their labels."""
    plot: Region
    """Where the bars lie: the scale runs over its width in rows, else over its height."""
    label_size: float
    value_size: float
    lines: list[str]
    """The labels with their line breaks."""
    label_height: float
    """Of the tallest label."""
    bar_size: float
    """A row's bar height, a column's bar width."""


@scene("waterfall")
class Waterfall(NarratedScene):
    """The start (with the heading and the zero line) appears at beat 1, then a step per beat with the
    line that joins it to the bar before, then the total; with more bars than beats they are spread
    evenly. ``reveal: all`` shows every bar in beat 1. A ``highlight`` adds a last step that dims the
    other bars and gives the chosen one the highlight color.

    Action targets: ``heading``, ``start``, ``step<N>`` (1-based), ``step:<label>`` and ``total``.
    """

    outro = 0.5
    target_patterns = ("heading", "start", "step<N>", "step:<label>", "total")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), ``start``, ``step<N>`` and ``step:<label>`` per step, ``total``."""
        return (["heading"] if params.heading else []) + [name for names in _bar_names(params) for name in names]

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per bar, a change rising or falling (``reveal: all``: one, the total, as it compares
        to the start), then the highlight."""
        bars, names = params.bars(), [names[0] for names in _bar_names(params)]
        if params.reveal == "all":
            steps = [RevealStep("total", value_trend([bars[0].end, bars[-1].end]))]
        else:
            steps = [RevealStep(name, None if bar.change is None else "rise" if bar.change > 0 else "fall") for name, bar in zip(names, bars)]
        chosen = params.highlighted()
        return steps if chosen is None else [*steps, RevealStep(names[chosen], closing=True)]

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        """No problems of its own; warns when the numbers as written do not add up."""
        pattern = params.number_format()
        if (wrong := wrong_sum(params.bars(), pattern)) is not None:
            scene = f"waterfall '{params.heading}'" if params.heading else "waterfall"
            log.warning(f"{scene}: rounded by the format '{pattern}', the numbers on screen do not add up to {wrong.label!r}; set a value_format with more decimals")
        return super().validate_project(params, project)

    class Params(SceneParams):
        start: WaterfallStart
        """The first bar, {label, value}: the number everything starts from."""
        steps: list[WaterfallStep] = Field(min_length=1, max_length=8)
        """What happens to it (1-8, one per beat): {label, change} adds or takes away; {label, subtotal: true} draws a full bar with the sum so far."""
        total: WaterfallTotal
        """The last bar, {label, value}: the sum. value is optional and checked: a value that is not the exact sum is an error (leave it out when the numbers are rounded)."""
        heading: TranslatableWords = ""
        """Optional heading, shown with the start."""
        highlight: TextRef | None = None
        """Label of the bar the others are dimmed for in a last step."""
        reveal: Literal["per_beat", "all"] = "per_beat"
        """per_beat: one bar per beat; all: every bar in beat 1."""
        value_format: str | None = None
        """Python format for every number, e.g. '{:,.1f}'; default: the decimals they need to add up."""
        unit: TranslatableStr = ""
        """Appended to every number, e.g. ' €'."""
        points_unit: TranslatableStr = Field(default="pp", min_length=1)
        """Unit of the changes between percentages (percentage points), after a space, in place of the %; '%' keeps the %."""
        color: ThemeColor = "primary"
        """Color of start, subtotals and total."""
        up_color: ThemeColor = "tertiary"
        """Color of the changes that add."""
        down_color: ThemeColor = "accent"
        """Color of the changes that take away."""
        highlight_color: ThemeColor = "highlight"
        """Color of the highlighted bar."""
        label_color: ThemeColor = "text"
        """Color of the labels."""
        value_color: ThemeColor = "text"
        """Color of the numbers."""
        heading_color: ThemeColor = "text"
        """Heading color."""
        label_size: ThemeSize = "body"
        """Size of the labels (reduced together, not below the readable minimum, when space is short)."""
        value_size: ThemeSize = "body"
        """Size of the numbers (reduced as the labels)."""
        heading_size: ThemeSize = "heading"
        """Heading text size."""

        @field_validator("value_format")
        @classmethod
        def _format(cls, value: str | None) -> str | None:
            return None if value is None else check_format(value)

        @model_validator(mode="after")
        def _consistent(self) -> SceneParams:
            if self.start.value == 0:
                raise ValueError("start: value is 0, which has no bar; start with the first number that is not 0")
            labels = self.labels()
            for i, label in enumerate(labels):
                if label in labels[:i]:
                    raise ValueError(f"label {label!r} is used twice; start, each step and total need labels of their own")
            self.highlighted()
            if self.total.value is not None and Decimal(repr(self.total.value)) != (total := self.totals()[-1]):
                raise ValueError(
                    f"total: value {_written(Decimal(repr(self.total.value)))} does not match {_written(total)}, the sum of start and steps "
                    "(correct a number, or leave value out to show the sum)"
                )
            return self

        def labels(self) -> list[str]:
            """The names of the bars, start to total."""
            return [self.start.label, *(step.label for step in self.steps), self.total.label]

        def highlighted(self) -> int | None:
            """Index of the ``highlight`` bar, the start being 0."""
            return None if self.highlight is None else labelled_index(self.highlight, self.labels(), "highlight")

        def totals(self) -> list[Decimal]:
            """The sum after the start and after each step, see :func:`running_totals`."""
            return running_totals(self.start.value, [step.change for step in self.steps])

        def bars(self) -> list[WaterfallBar]:
            """The bars, start to total."""
            sums = [float(total) for total in self.totals()]
            changes = [
                WaterfallBar(step.label, 0.0 if step.change is None else before, after, step.change)
                for step, before, after in zip(self.steps, sums, sums[1:])
            ]
            return [WaterfallBar(self.start.label, 0.0, sums[0], None), *changes, WaterfallBar(self.total.label, 0.0, sums[-1], None)]

        def number_format(self) -> str:
            """``value_format``, or the format with the decimals the numbers need to be told apart and to
            add up as written."""
            if self.value_format is not None:
                return self.value_format
            bars = self.bars()
            pattern = honest_format([bar.end if bar.change is None else bar.change for bar in bars])
            longer = [f"{{:,.{decimals}f}}" for decimals in range(int(pattern[4:-2]) + 1, MOST_DECIMALS + 1)]
            return next((candidate for candidate in (pattern, *longer) if wrong_sum(bars, candidate) is None), pattern)

        def value_texts(self) -> list[str]:
            """The number of each bar as written, a change with its sign; between percentages it is in
            percentage points."""
            pattern = self.number_format()

            def written(bar: WaterfallBar) -> str:
                if bar.change is None:
                    return format_value(bar.end, pattern).replace("-", MINUS) + self.unit
                text = signed_value(bar.change, pattern).replace("-", MINUS) + self.unit
                return text if self.points_unit == "%" else re.sub(r"\s*[%％]", lambda _: f" {self.points_unit}", text, count=1)

            return [written(bar) for bar in self.bars()]

    #: Opacity of the other bars when one is highlighted (as ``icon_grid``'s).
    dimmed_opacity = 0.55
    #: In a vertical frame the labels grow by this factor (as ``icon_grid``'s).
    portrait_growth = 1.3

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        first: list[Target] = []
        if p.heading:
            heading = chart_title(p.heading, size=p.heading_size, color=p.heading_color, area=body)
            body = body.below(heading, gap=0.6 if self.is_portrait else 0.45)
            first.append(self.target("heading", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)]))
        plan = self._plan(body)
        bars: list[Target] = []
        texts: list[Mobject] = []
        for i, names in enumerate(_bar_names(p)):
            bar = self._bar(i, plan)
            label, value = self._row_texts(i, bar, plan) if plan.is_rows else self._column_texts(i, bar, plan)
            parts = VGroup(label, bar, value)
            texts += [label, value]
            outline = VGroup(*parts) if plan.is_rows else VGroup(bar, value)
            if i > 0:
                parts.add(*self._connector(i, [label, value], plan))
            bars.append(self.target(names, parts, entrance=lambda i=i, parts=parts: self._arrive(i, parts, plan), outline=outline))
        ends = (plan.plot.y0, plan.plot.y1) if plan.is_rows else (plan.plot.x0, plan.plot.x1)
        zero = VGroup(*self._line(self._place(plan, 0.0), *ends, texts, plan)).set_z_index(1)

        def show(indices: range) -> list[Animation]:
            """The bars of ``indices``, with the first of all the heading and the zero line."""
            anims = [FadeIn(zero), *(a for target in first for a in self.entrance(target))] if 0 in indices else []
            arriving = [AnimationGroup(*entrance) for i in indices if (entrance := self.entrance(bars[i]))]
            return anims + ([LaggedStart(*arriving, lag_ratio=0.3)] if arriving else [])

        order = [range(len(bars))] if p.reveal == "all" else [range(i, i + 1) for i in range(len(bars))]
        steps: list[Callable[[], list[Animation]]] = [lambda indices=indices: show(indices) for indices in order]
        chosen = p.highlighted()
        if chosen is not None:
            steps.append(lambda: self._focus(bars, chosen))
        self.reveal(steps, fraction=0.7, cap=1.4, closing=0 if chosen is None else 1)
        self.finish()

    # ----- animation -----------------------------------------------------------------------------

    def _arrive(self, i: int, parts: VGroup, plan: _Plan) -> list[Animation]:
        """The connector, then the bar growing from where it starts, with its label, then its value."""
        label, bar, value, *connector = parts
        spec = self._bars[i]
        low, high, dim = (LEFT, RIGHT, 0) if plan.is_rows else (DOWN, UP, 1)
        seed = bar.copy().stretch(1e-3, dim, about_edge=low if spec.end >= spec.start else high)
        groups = [AnimationGroup(FadeIn(label), ReplacementTransform(seed, bar)), FadeIn(value)]
        return [LaggedStart(*([AnimationGroup(*map(Create, connector))] if connector else []), *groups, lag_ratio=0.5)]

    def _focus(self, bars: list[Target], chosen: int) -> list[Animation]:
        """The highlight step: the other bars dim, the chosen one takes the highlight color."""
        dimmed = [dim_to(bar, part, self.dimmed_opacity) for i, bar in enumerate(bars) if i != chosen for part in self.on_screen_parts(bar)]
        color = self.theme.color(self.params.highlight_color)
        return dimmed + [part.animate.set_fill(color) for part in self.on_screen_parts(bars[chosen].mobject[1])]

    # ----- parts ---------------------------------------------------------------------------------

    def _bar(self, i: int, plan: _Plan) -> Rectangle:
        """Bar ``i`` over its values."""
        p, spec = self.params, self._bars[i]
        ends = [self._place(plan, value) for value in (spec.start, spec.end)]
        length, middle = max(abs(ends[1] - ends[0]), SHORTEST_BAR), sum(ends) / 2
        width, height = (length, plan.bar_size) if plan.is_rows else (plan.bar_size, length)
        color = p.color if spec.change is None else p.up_color if spec.change > 0 else p.down_color
        bar = Rectangle(width=width, height=height, stroke_width=0).set_fill(self.theme.color(color), opacity=1)
        return bar.move_to(self._point(plan, middle, self._middle(plan, i)))

    def _connector(self, i: int, texts: list[Mobject], plan: _Plan) -> list[Line]:
        """The line from the bar before to bar ``i``, at the sum they share, around the ``texts`` of bar ``i``."""
        half = plan.bar_size / 2 * (-1 if plan.is_rows else 1)   # rows go down
        ends = self._middle(plan, i - 1) + half, self._middle(plan, i) - half
        return self._line(self._place(plan, float(self._sums[i - 1])), *ends, texts, plan)

    def _line(self, level: float, start: float, end: float, texts: list[Mobject], plan: _Plan) -> list[Line]:
        """The pieces of a line at ``level`` of the scale, across the bars, that lie beside the ``texts``
        in its way (only rows have some), each drawn from ``start`` towards ``end``."""
        low, high = sorted((start, end))
        cuts = sorted(
            (text.get_bottom()[1] - LINE_GAP, text.get_top()[1] + LINE_GAP)
            for text in texts if plan.is_rows and text.get_left()[0] - LINE_GAP < level < text.get_right()[0] + LINE_GAP
        )
        edges = [low, *(y for cut in cuts for y in cut), high]
        pieces = [(max(a, low), min(b, high)) for a, b in zip(edges[::2], edges[1::2])]
        lines = [Line(self._point(plan, level, a), self._point(plan, level, b), stroke_width=2.5, color=self.theme.color("dim")) for a, b in pieces if b - a >= SHORTEST_LINE]
        return lines if start <= end else [line.reverse_points() for line in lines]

    def _column_texts(self, i: int, bar: Rectangle, plan: _Plan) -> tuple[Mobject, Mobject]:
        """The label of bar ``i`` under the plot, and its value above the bar, or below one under zero."""
        label = fit_text(plan.lines[i], math.inf, size=plan.label_size, color=self.params.label_color)
        cap = self._cap * plan.label_size
        top = plan.plot.y0 - LABELS_GAP - (self._value_room(plan.value_size) if self._has_values_below else 0.0)
        label.shift([bar.get_x() - label.get_x(), top - cap - text_baseline(label[0]), 0])
        value = self._value(i, plan)
        if self._is_below(i):
            baseline = bar.get_bottom()[1] - VALUE_GAP - self._cap * plan.value_size
        else:
            baseline = bar.get_top()[1] + VALUE_GAP
        return label, value.shift([bar.get_x() - value.get_x(), baseline - text_baseline(value), 0])

    def _row_texts(self, i: int, bar: Rectangle, plan: _Plan) -> tuple[Mobject, Mobject]:
        """The label of bar ``i`` above the bar, at the left, and its value at the right end of the last
        line."""
        label = fit_text(plan.lines[i], math.inf, size=plan.label_size, color=self.params.label_color, align="left")
        baseline = bar.get_top()[1] + LABEL_GAP + self._descent * plan.label_size
        label.shift([plan.plot.x0 + INDENT - label.get_left()[0], baseline - text_baseline(label[-1]), 0])
        value = self._value(i, plan)
        value.shift([plan.plot.x1 - INDENT - value.get_right()[0], baseline - text_baseline(value), 0])
        return label, value

    def _value(self, i: int, plan: _Plan) -> Text:
        return self._values[i].copy().scale(plan.value_size / self._value_size)

    # ----- places --------------------------------------------------------------------------------

    @staticmethod
    def _point(plan: _Plan, along: float, across: float) -> np.ndarray:
        """The point at ``along`` on the scale's axis and ``across`` on the other one."""
        return np.array([along, across, 0.0] if plan.is_rows else [across, along, 0.0])

    def _place(self, plan: _Plan, value: float) -> float:
        """Where ``value`` lies on the scale, which runs from the lowest sum to the highest, 0 included."""
        low, high = min(0.0, *map(float, self._sums)), max(0.0, *map(float, self._sums))
        start, length = (plan.plot.x0, plan.plot.width) if plan.is_rows else (plan.plot.y0, plan.plot.height)
        return start + (value - low) / (high - low) * length

    def _middle(self, plan: _Plan, i: int) -> float:
        """The middle of bar ``i`` across the scale: the x of a column, the y of the bar in its row."""
        share = (i + 0.5) / len(self._bars)
        if not plan.is_rows:
            return plan.plot.x0 + share * plan.plot.width
        return plan.plot.y1 - share * plan.plot.height - (plan.label_height + LABEL_GAP) / 2

    def _is_below(self, i: int) -> bool:
        """Whether the value of column ``i`` stands below the bar: one under zero, where the zero line
        could cross a value above it."""
        ends = self._bars[i].start, self._bars[i].end
        return max(ends) <= 0 and min(ends) < 0

    @cached_property
    def _has_values_below(self) -> bool:
        return any(map(self._is_below, range(len(self._bars))))

    # ----- layout --------------------------------------------------------------------------------

    def _plan(self, body: Region) -> _Plan:
        """The bars in columns, or in a vertical frame in rows; the other way where their texts would be
        too small to read."""
        plans = []
        for is_rows in (self.is_portrait, not self.is_portrait):
            plans.append(plan := self._rows(body) if is_rows else self._columns(body))
            if self._readable_share(plan) >= 1:
                return plan
        log.warning(
            "scene '%s': the texts of the %d bars do not fit this frame at the readable size; shorten the labels or leave steps out",
            self.spec.id, len(self._bars),
        )
        return max(plans, key=self._readable_share)

    def _readable_share(self, plan: _Plan) -> float:
        """The smaller text of ``plan`` as a share of its readable size, at most 1."""
        return min(1.0, plan.label_size / self._floor(self._label_size), plan.value_size / self._floor(self._value_size))

    def _columns(self, body: Region) -> _Plan:
        """The largest texts that fit in columns over the labels."""
        count = len(self._bars)
        column = min(body.width / count, WIDEST_COLUMN)
        room = column * TEXT_SHARE
        value_size = self._value_size * min(1.0, room / max(value.width for value in self._values))
        for size in shrinking_sizes(self._label_size, self._floor(self._label_size)):
            labels = [measure_text(bar.label, room / WIDTH_SLACK, size=size, balance=True) for bar in self._bars]
            height = max(label.height for label in labels)
            if all(label.fits for label in labels) and height <= LABELS_SHARE * body.height:
                break
        above = self._value_room(value_size)
        below = height + LABELS_GAP + (above if self._has_values_below else 0.0)
        middle = body.center[0]
        plot = Region(middle - count * column / 2, body.y0 + below, middle + count * column / 2, body.y1 - above)
        return _Plan(False, plot, size, value_size, ["\n".join(label.lines) for label in labels], height, min(column * BAR_SHARE, MAX_BAR_WIDTH))

    def _rows(self, body: Region) -> _Plan:
        """The largest texts that fit in rows, above their bars."""
        count = len(self._bars)
        height = min(body.height, count * TALLEST_ROW * (self.portrait_growth if self.is_portrait else 1.0))
        row, floor = height / count, self._floor(self._label_size)
        for size in shrinking_sizes(self._label_size, floor):
            value_size = min(self._value_size, size)
            widths = [body.width - 2 * INDENT - SIDE_GAP - value.width * value_size / self._value_size for value in self._values]
            labels = [measure_text(bar.label, max(width, 0.1) / WIDTH_SLACK, size=size, balance=True) for bar, width in zip(self._bars, widths)]
            tallest = max(label.height for label in labels)
            room = row * FILLED_STACKED - LABEL_GAP - (row * BAR_SHARE_BELOW if size > floor else THINNEST_BAR)
            if all(label.fits for label in labels) and tallest <= room:
                break
        bar_size = max(min(row * BAR_SHARE_BELOW, row * FILLED_STACKED - tallest - LABEL_GAP), SHORTEST_BAR)
        middle = body.center[1]
        plot = Region(body.x0, middle - height / 2, body.x1, middle + height / 2)
        return _Plan(True, plot, size, value_size, ["\n".join(label.lines) for label in labels], tallest, bar_size)

    def _value_room(self, size: float) -> float:
        """The height a value takes beyond the end of its column."""
        return VALUE_GAP + (self._cap + self._descent) * size

    @cached_property
    def _bars(self) -> list[WaterfallBar]:
        return self.params.bars()

    @cached_property
    def _sums(self) -> list[Decimal]:
        """The sum after each bar but the total."""
        return self.params.totals()

    @cached_property
    def _values(self) -> list[Text]:
        """Each bar's value at the wanted size, not placed."""
        return [self.text(words, size=self._value_size, color=self.params.value_color) for words in self.params.value_texts()]

    @cached_property
    def _label_size(self) -> float:
        """The label size when there is room."""
        return self._grown(self.params.label_size)

    @cached_property
    def _value_size(self) -> float:
        """The value size when there is room."""
        return self._grown(self.params.value_size)

    def _grown(self, size: str | float) -> float:
        return float(self.theme.size(size)) * (self.portrait_growth if self.is_portrait else 1.0)

    @staticmethod
    def _floor(wanted: float) -> float:
        """The smallest readable size (smaller only when asked for)."""
        return min(wanted, readable_size())

    @cached_property
    def _cap(self) -> float:
        """Height of a capital letter, units per point."""
        return self.text("H", size=100).height / 100

    @cached_property
    def _descent(self) -> float:
        """How far letters reach below the baseline, units per point."""
        return measure_text("Ag", math.inf, size=100).height / 100 - self._cap


def _bar_names(params: Any) -> list[list[str]]:
    """The target names of each bar, start to total."""
    return [["start"], *([f"step{i}", *labelled("step", step.label)] for i, step in enumerate(params.steps, start=1)), ["total"]]


def _written(value: Decimal) -> str:
    """``value`` with every digit it has, for a message."""
    return f"{value.normalize():f}"
