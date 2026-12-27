"""``ranges``: bars from a low to a high number or from a start to an end date, one row per beat."""

import logging
import math
from collections.abc import Callable, Iterator
from functools import cached_property
from typing import Annotated, Any, Literal, NamedTuple

import numpy as np
from pydantic import BeforeValidator, StrictInt

from vidgen.api import *

from .actions import dim_to
from .baselines import text_baseline
from .chart_changes import waits_for_reveal
from .dates import date_as_text, date_days, date_ticks, is_date_text
from .icon_grid import labelled_index

log = logging.getLogger("vidgen.scenes")

#: Most and fewest ticks tried on the axis.
MOST_TICKS, FEWEST_TICKS = 6, 3
#: Least space (units) between two tick labels.
TICK_GAP = 0.3
#: Tallest row (units).
TALLEST_ROW = 1.7
#: Height of a bar as a share of its row, beside its label and at most below it, and the least (units)
#: below it.
BAR_SHARE, BAR_SHARE_BELOW, THINNEST_BAR = 0.52, 0.27, 0.14
#: The share of a row the label takes beside its bar, and with the bar below it; the rest separates it
#: from the next one.
FILLED, FILLED_STACKED = 0.88, 0.75
#: Space (units) between a label and the bar below it, and between a bar and the texts beside it.
LABEL_GAP, SIDE_GAP = 0.07, 0.2
#: Widest column of labels beside the bars, a wider one for where nothing else fits, and the least width
#: of the bars, as shares of the body.
LABEL_SHARE, WIDEST_LABELS, LEAST_BARS = 0.36, 0.55, 0.4
#: No bar is narrower than this (units): one day of many years stays visible.
NARROWEST_BAR = 0.1
#: How far a mark reaches above and below its bar, as a share of the bar's height (below a label: half
#: the gap).
MARK_REACH = 0.16
#: Narrowest bar (units) with an edge of the background's color beside its mark, which would hide a
#: narrower one.
LEAST_EDGED = 0.4
#: In capital letters of the label: an icon's height and the space beside it.
ICON_HEIGHT, ICON_GAP = 1.5, 0.6
#: A line of text is drawn up to this many times as wide as ``measure_text`` estimates.
WIDTH_SLACK = 1.04


def _number_or_date(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"{value} is not a number or a date")
    refuse_changed_number(value, field="number")
    return date_as_text(value)


#: A number, or a date as text (``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD``).
NumberOrDate = Annotated[float | str, BeforeValidator(_number_or_date)]


class RangeRow(SceneParams):
    """One row: ``{label, from, to, mark?, icon?, color?}``."""

    label: TranslatableWords = Field(min_length=1)
    """The row's name; each row needs one of its own."""
    from_: NumberOrDate = Field(alias="from")
    """Where the bar begins: a number, or a date (YYYY-MM-DD, YYYY-MM or a year in quotes)."""
    to: NumberOrDate
    """Where it ends: a larger number, or a date whose last day the bar includes."""
    mark: NumberOrDate | None = None
    """Optional value between them, a tick on the bar."""
    icon: IconName | None = None
    """Optional icon before the label."""
    color: ThemeColor | None = None
    """Color of this bar; default: the scene's color."""


class Span(NamedTuple):
    """Where a row's bar begins and ends on the axis, and its mark."""

    start: float
    end: float
    mark: float | None


def range_spans(rows: list[RangeRow]) -> list[Span]:
    """Where the bars lie: numbers at their values, dates in days (``date.toordinal()``). A bar of dates
    ends after the last day of ``to``; a mark stands in the middle of its day, month or year. A
    ``ValueError`` names the row that cannot be drawn."""
    has_dates = any(isinstance(value, str) and is_date_text(value) for row in rows for value in (row.from_, row.to))
    spans = []
    for i, row in enumerate(rows):
        where = f"rows[{i}] ({row.label!r})"
        ends = [axis_place(value, f"{where}: {name}", has_dates) for name, value in (("from", row.from_), ("to", row.to))]
        start, end = ends[0][0], ends[1][1]
        if end <= start:
            raise ValueError(f"{where}: to ({_typed(row.to)}) must {'not come before' if has_dates else 'be larger than'} from ({_typed(row.from_)})")
        mark = None
        if row.mark is not None:
            mark_start, mark_end = axis_place(row.mark, f"{where}: mark", has_dates)
            mark = (mark_start + mark_end) / 2
            if not start <= mark <= end:
                advice = "; it stands in the middle of its month or year: write a day" if mark_end - mark_start > 1 else ""
                raise ValueError(f"{where}: mark ({_typed(row.mark)}) does not lie between from ({_typed(row.from_)}) and to ({_typed(row.to)}){advice}")
        spans.append(Span(start, end, mark))
    return spans


def axis_place(value: float | str, where: str, has_dates: bool) -> tuple[float, float]:
    """Where ``value`` begins and ends on the axis: a number at one place, a date over its days. A
    ``ValueError`` names ``where`` when it is not what ``has_dates`` asks for."""
    if not isinstance(value, str):
        if has_dates:
            raise ValueError(f"{where} is the number {_typed(value)}, but other values are dates; write a year in quotes ('2026')")
        return value, value
    if not is_date_text(value):
        raise ValueError(f"{where}: {value!r} is not a date (YYYY-MM-DD, YYYY-MM or YYYY){'' if has_dates else ' or a number (written without quotes)'}")
    if not has_dates:
        raise ValueError(f"{where}: {value!r} is a date, but from and to are numbers")
    days = date_days(value)
    if days is None:
        raise ValueError(f"{where}: {value!r} is not a date that exists")
    return days.start, days.stop


def _typed(value: float | str) -> str:
    return value if isinstance(value, str) else f"{value:.15g}"


def shrinking_sizes(wanted: float, least: float) -> Iterator[float]:
    """The label sizes to try: from the ``wanted`` one down to the ``least`` readable one, then below that."""
    size = wanted
    while size > 2:
        yield size
        size = max(size * 0.94, least) if size > least else size * 0.94


def over_lines(text: Mobject, background: str) -> VGroup:
    """``text`` over an edge of the ``background`` color that parts it from the lines behind it (a grid).
    The edge is no stroke of the text: that would cover the letter before."""
    edge = VGroup(*[glyph.copy().set_fill(background).set_stroke(background, width=6) for glyph in text.family_members_with_points()])
    return VGroup(edge, text).set_z_index(2)


def bar_height(row_height: float, label_height: float, is_stacked: bool) -> float:
    """The height of a bar in its row, beside its label or (``is_stacked``) below one of ``label_height``."""
    if not is_stacked:
        return row_height * BAR_SHARE
    return max(min(row_height * BAR_SHARE_BELOW, row_height * FILLED_STACKED - label_height - LABEL_GAP), 0.05)


class LabelledRows(NarratedScene):
    """What scenes with a label left of each bar, or above it, share: the sizes of their texts, from the
    params ``label_size`` and ``value_size``, and the choice of a layout."""

    #: Opacity of the other rows when one is highlighted (as ``icon_grid``'s).
    dimmed_opacity = 0.55
    #: In a vertical frame the labels grow by this factor (as ``icon_grid``'s).
    portrait_growth = 1.3
    #: What the texts and the rows are called in the warning that they do not fit.
    row_words = ("labels", "rows")

    def _try(self, body: Region, column: float | None) -> Any:
        """A layout (with ``axes`` and ``label_size``) of the largest labels that fit beside the bars, in a
        ``column`` of at most this share of ``body``, or (``None``) above them."""
        raise NotImplementedError

    def _plan(self, body: Region, count: int) -> Any:
        """The layout of ``count`` rows: the labels left of the bars, or in a vertical frame above them; the
        other way where that leaves the bars or the labels too little room."""
        columns = (None, LABEL_SHARE) if self.is_portrait else (LABEL_SHARE, None, WIDEST_LABELS)
        plans = []
        for column in columns:
            plans.append(plan := self._try(body, column))
            if plan.label_size >= self._floor and plan.axes.plot.width >= LEAST_BARS * body.width:
                return plan
        best = max(plans, key=lambda plan: (plan.axes.plot.width >= LEAST_BARS / 2 * body.width, min(plan.label_size, self._floor), plan.axes.plot.width))
        if best.label_size < self._floor:
            texts, rows = self.row_words
            log.warning(
                "scene '%s': the %s of the %d %s do not fit this frame at the readable size; shorten them or split the %s into two scenes",
                self.spec.id, texts, count, rows, rows,
            )
        return best

    @cached_property
    def _value_size(self) -> float:
        return chart_label_size(self.params.value_size)

    @cached_property
    def _wanted(self) -> float:
        """The label size when there is room."""
        return float(self.theme.size(self.params.label_size)) * (self.portrait_growth if self.is_portrait else 1.0)

    @cached_property
    def _floor(self) -> float:
        """The smallest readable label size (smaller only when asked for)."""
        return min(self._wanted, readable_size())

    @cached_property
    def _cap(self) -> float:
        """Height of a capital letter, units per point."""
        return self.text("H", size=100).height / 100

    @cached_property
    def _descent(self) -> float:
        """How far letters reach below the baseline, units per point."""
        return measure_text("Ag", math.inf, size=100).height / 100 - self._cap


class _Plan(NamedTuple):
    """One candidate layout."""

    axes: ChartAxes
    label_size: float
    lines: list[str]
    """The labels with their line breaks."""
    label_height: float
    """Of the tallest label."""
    is_stacked: bool
    """Whether each label stands above its bar, with the values, not left of it."""

    @property
    def row_height(self) -> float:
        return self.axes.plot.height / len(self.lines)

    @property
    def bar_height(self) -> float:
        return bar_height(self.row_height, self.label_height, self.is_stacked)

    def bar_y(self, row: int) -> float:
        """The height of the middle of a bar; with a label above it, both stand in the middle of the row."""
        middle = self.axes.y_pos(len(self.lines) - row - 0.5)
        return middle - (self.label_height + LABEL_GAP) / 2 if self.is_stacked else middle


@scene("ranges")
class Ranges(LabelledRows):
    """Row *i* (its label, then its bar growing to its value and mark) appears at beat *i*, the heading,
    the axis and the ``now`` line with the first; with more rows than beats they are spread evenly.
    ``reveal: all`` shows every row in beat 1. A ``highlight`` adds a last step that dims the other
    rows and gives the chosen bar the highlight color. A mark or the ``now`` line that a ``reveal``
    action names waits for it.

    Action targets: ``heading``, ``row<N>`` (1-based), ``row:<label>``, ``mark<N>`` (of row N) and
    ``now``.
    """

    outro = 0.5
    target_patterns = ("heading", "row<N>", "row:<label>", "mark<N>", "now")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), ``row<N>`` and ``row:<label>`` per row, the marks, then ``now`` (if any)."""
        rows = [name for i, row in enumerate(params.rows, start=1) for name in (f"row{i}", f"row:{row.label}")]
        marks = [f"mark{i}" for i, row in enumerate(params.rows, start=1) if row.mark is not None]
        return (["heading"] if params.heading else []) + rows + marks + (["now"] if params.now is not None else [])

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per row (``reveal: all``: one, the last row), then the highlight."""
        count = len(params.rows)
        steps = [RevealStep(f"row{i}") for i in ([count] if params.reveal == "all" else range(1, count + 1))]
        chosen = params.highlighted()
        return steps if chosen is None else [*steps, RevealStep(f"row{chosen + 1}", closing=True)]

    class Params(SceneParams):
        rows: list[RangeRow] = Field(min_length=1, max_length=12)
        """The rows (1-12) from top to bottom, {label, from, to, mark, icon, color}: all numbers or all dates."""
        heading: TranslatableWords = ""
        """Optional heading, shown with the first row."""
        now: NumberOrDate | None = None
        """Dates: a line across all rows at this date (YYYY-MM-DD, YYYY-MM or a year in quotes)."""
        now_label: TranslatableWords = Field(default="Now", min_length=1)
        """Text above the now line."""
        highlight: StrictInt | TextRef | None = None
        """Row (0-based index, or label) the others are dimmed for in a last step."""
        reveal: Literal["per_beat", "all"] = "per_beat"
        """per_beat: one row per beat; all: every row in beat 1."""
        show_values: bool | None = None
        """Write from and to beside each bar; default: for numbers, not for dates."""
        value_format: str | None = None
        """Python format for numbers, e.g. '{:,.1f}'; default: the decimals they need."""
        unit: TranslatableStr = ""
        """Appended to numbers, e.g. ' kg'."""
        x_label: TranslatableWords = ""
        """Title under the axis."""
        color: ThemeColor = "primary"
        """Color of the bars."""
        highlight_color: ThemeColor = "highlight"
        """Color of the highlighted bar."""
        mark_color: ThemeColor = "text"
        """Color of the marks."""
        now_color: ThemeColor = "accent"
        """Color of the now line and its text."""
        label_color: ThemeColor = "text"
        """Color of the labels."""
        value_color: ThemeColor = "text"
        """Color of the values."""
        icon_color: ThemeColor = "primary"
        """Color of the icons."""
        heading_color: ThemeColor = "text"
        """Heading color."""
        label_size: ThemeSize = "body"
        """Size of the labels (reduced together, not below the readable minimum, when space is short)."""
        value_size: ThemeSize = "caption"
        """Size of the values, the now text and the texts of the axis."""
        heading_size: ThemeSize = "heading"
        """Heading text size."""

        @field_validator("value_format")
        @classmethod
        def _format(cls, value: str | None) -> str | None:
            return None if value is None else check_format(value)

        @model_validator(mode="after")
        def _consistent(self) -> SceneParams:
            labels = [row.label for row in self.rows]
            for i, label in enumerate(labels):
                if label in labels[:i]:
                    raise ValueError(f"rows: label {label!r} is used twice")
            self.highlighted()
            self.spans()
            self.now_place()
            return self

        def highlighted(self) -> int | None:
            """Index of the ``highlight`` row."""
            return None if self.highlight is None else labelled_index(self.highlight, [row.label for row in self.rows], "highlight")

        @property
        def has_dates(self) -> bool:
            """Whether the rows run from date to date."""
            return isinstance(self.rows[0].from_, str)

        def spans(self) -> list[Span]:
            """Where each row's bar lies, see :func:`range_spans`."""
            return range_spans(self.rows)

        def now_place(self) -> float | None:
            """Where the ``now`` line stands: in the middle of its day, month or year."""
            if self.now is None:
                return None
            if not self.has_dates:
                raise ValueError("now needs rows of dates, with years in quotes ('2026'); for a number in one row use its mark")
            return sum(axis_place(self.now, "now", True)) / 2

        def value_texts(self) -> list[str]:
            """``from`` and ``to`` of each row as written (``""``: not shown)."""
            if not (self.show_values if self.show_values is not None else not self.has_dates):
                return [""] * len(self.rows)
            if self.has_dates:
                ends = [(str(row.from_).strip(), str(row.to).strip()) for row in self.rows]
            else:
                pattern = self.value_format or honest_format([v for row in self.rows for v in (row.from_, row.to)], years=not self.unit)
                ends = [(format_value(row.from_, pattern), format_value(row.to, pattern, self.unit)) for row in self.rows]
            return [low if self.has_dates and low == high else (" – " if any(c in low + high for c in "-−×") else "–").join((low, high)) for low, high in ends]

        def axis(self, max_ticks: int) -> ChartAxis:
            """The axis under the rows, which begins and ends at a tick, or beyond the last one."""
            places = [place for span in self.spans() for place in span[:2]] + ([self.now_place()] if self.now is not None else [])
            if not self.has_dates:
                return value_axis(places, max_ticks=max_ticks, fmt=self.value_format, unit=self.unit, title=self.x_label, years=True)
            first, last = math.floor(min(places)), math.ceil(max(places))
            ticks = date_ticks(first, last, max_ticks)
            return ChartAxis(min(ticks), max(*ticks, last), tuple(ticks), tuple(ticks.values()), title=self.x_label, uneven=True)

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        first: list[Target] = []
        if p.heading:
            heading = chart_title(p.heading, size=p.heading_size, color=p.heading_color, area=body)
            body = body.below(heading, gap=0.6 if self.is_portrait else 0.45)
            first.append(self.target("heading", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)]))
        plan = self._plan(body, len(p.rows))
        axes = plan.axes
        rows: list[Target] = []
        marks: list[Target | None] = []
        for i, (row, span) in enumerate(zip(p.rows, p.spans())):
            y = plan.bar_y(i)
            bar = self._bar(row, span, y, plan)
            parts = VGroup(self._label(i, y, body, plan), bar)
            if self._values[i] is not None:
                parts.add(self._value(self._values[i], bar, parts[0], body, plan))
            mark = self._mark(axes.x_pos(span.mark), bar, plan) if span.mark is not None else None
            if mark is not None:
                parts.add(mark)
            rows.append(self.target([f"row{i + 1}", f"row:{row.label}"], parts, entrance=lambda i=i: self._bring_in(rows[i], marks[i]), outline=bar))
            marks.append(None if mark is None else self.target(f"mark{i + 1}", mark, entrance=lambda mark=mark: [FadeIn(mark, scale=1.6)]))
        if p.now is not None:
            line, text = self._now(axes)
            now = self.target("now", VGroup(line, text), entrance=lambda: [Create(line), FadeIn(text)])
            if not waits_for_reveal(self, ["now"]):
                first.append(now)

        def show(indices: list[int]) -> list[Animation]:
            """The ``indices`` rows, with the first of all the heading, the axis and the ``now`` line."""
            anims = [FadeIn(axes.group), *(a for target in first for a in self.entrance(target))] if 0 in indices else []
            arriving = [self.entrance(rows[i]) or self._bring_in(rows[i], marks[i]) for i in indices]
            arriving = [AnimationGroup(*entrance) for entrance in arriving if entrance]
            return anims + ([LaggedStart(*arriving, lag_ratio=0.2)] if arriving else [])

        order = [list(range(len(rows)))] if p.reveal == "all" else [[i] for i in range(len(rows))]
        steps: list[Callable[[], list[Animation]]] = [lambda indices=indices: show(indices) for indices in order]
        chosen = p.highlighted()
        if chosen is not None:
            steps.append(lambda: self._focus(rows, chosen))
        self.reveal(steps, fraction=0.7, cap=1.4, closing=0 if chosen is None else 1)
        self.finish()

    # ----- animation -----------------------------------------------------------------------------

    def _bring_in(self, row: Target, mark: Target | None) -> list[Animation]:
        """The parts of ``row`` an action has not shown yet: the label with its growing bar, then the rest."""
        label, bar, *rest = [part for part in row.mobject if mark is None or part is not mark.mobject]
        hidden = [part for part in (label, bar, *rest) if not self.on_screen_parts(part)]
        seed = bar.copy().stretch(1e-3, 0, about_edge=LEFT)
        start = [ReplacementTransform(seed, bar) if part is bar else FadeIn(part) for part in (label, bar) if part in hidden]
        end = [FadeIn(part) for part in rest if part in hidden]
        if mark is not None and not waits_for_reveal(self, mark.names):
            end += self.entrance(mark)
        groups = [AnimationGroup(*anims) for anims in (start, end) if anims]
        return [LaggedStart(*groups, lag_ratio=0.6)] if groups else []

    def _focus(self, rows: list[Target], chosen: int) -> list[Animation]:
        """The highlight step: the other rows dim, the chosen bar takes the highlight color."""
        dimmed = [dim_to(row, part, self.dimmed_opacity) for i, row in enumerate(rows) if i != chosen for part in self.on_screen_parts(row)]
        color = self.theme.color(self.params.highlight_color)
        return dimmed + [bar.animate.set_fill(color) for bar in self.on_screen_parts(rows[chosen].mobject[1])]

    # ----- parts ---------------------------------------------------------------------------------

    def _bar(self, row: RangeRow, span: Span, y: float, plan: _Plan) -> Rectangle:
        """The bar of ``row``, its middle at height ``y``."""
        x0, x1 = plan.axes.x_pos(span.start), plan.axes.x_pos(span.end)
        bar = Rectangle(width=max(x1 - x0, NARROWEST_BAR), height=plan.bar_height, stroke_width=0)
        return bar.set_fill(self.theme.color(row.color or self.params.color), opacity=1).move_to([(x0 + x1) / 2, y, 0])

    def _label(self, i: int, y: float, body: Region, plan: _Plan) -> VGroup:
        """The label of row ``i`` with its icon, left of the bar at height ``y`` or above it."""
        row, cap = self.params.rows[i], self._cap * plan.label_size
        words = fit_text(plan.lines[i], math.inf, size=plan.label_size, color=self.params.label_color, align="left")
        lowest = text_baseline(words[-1])
        middle = (text_baseline(words[0]) + cap + lowest) / 2
        wanted = y
        if plan.is_stacked:
            wanted += plan.bar_height / 2 + LABEL_GAP + self._descent * plan.label_size + middle - lowest
        icon_room = self._icon_room(cap, [row] if plan.is_stacked else self.params.rows)
        words.shift([body.x0 + icon_room - words.get_left()[0], wanted - middle, 0])
        label = VGroup(over_lines(words, self.theme.background))
        if row.icon:
            drawing = icon(row.icon, color=self.params.icon_color, height=ICON_HEIGHT * cap, theme=self.theme)
            label.add(drawing.move_to([body.x0 + ICON_HEIGHT * cap / 2, wanted, 0]))
        return label

    def _value(self, text: Text, bar: Mobject, label: VGroup, body: Region, plan: _Plan) -> VGroup:
        """``text`` right of its ``bar``, or at the right end of the last line of its ``label``."""
        if plan.is_stacked:
            text.scale(self._value_scale(plan.label_size))
            right, baseline = body.x1, text_baseline(label[0][1][-1])
        else:
            right, baseline = bar.get_right()[0] + SIDE_GAP + text.width, bar.get_y() - self._cap * self._value_size / 2
        return over_lines(text.shift([right - text.get_right()[0], baseline - text_baseline(text), 0]), self.theme.background)

    def _mark(self, x: float, bar: Rectangle, plan: _Plan) -> VGroup:
        """A tick at ``x`` across ``bar``, with an edge that parts it from a bar wide enough."""
        reach = UP * (plan.bar_height / 2 + (LABEL_GAP / 2 if plan.is_stacked else MARK_REACH * plan.bar_height))
        middle = np.array([x, bar.get_y(), 0])
        ends = middle - reach, middle + reach
        edge = [Line(*ends, stroke_width=12, color=self.theme.background)] if bar.width >= LEAST_EDGED else []
        return VGroup(*edge, Line(*ends, stroke_width=5, color=self.theme.color(self.params.mark_color))).set_z_index(1)

    def _now(self, axes: ChartAxes) -> tuple[Line, Paragraph]:
        """The line at ``now`` over the height of the plot and its text above it."""
        color, x, plot = self.params.now_color, axes.x_pos(self.params.now_place()), axes.plot
        text = self._now_text
        area = self.safe_area
        text.move_to([min(max(x, area.x0 + text.width / 2), area.x1 - text.width / 2), plot.y1 + LABEL_GAP + text.height / 2, 0])
        return Line([x, plot.y0, 0], [x, plot.y1, 0], stroke_width=4, color=self.theme.color(color)).set_z_index(1), text

    # ----- layout --------------------------------------------------------------------------------

    def _try(self, body: Region, column: float | None) -> _Plan:
        """The axes and the largest labels that fit beside the bars, in a ``column`` of at most this share
        of ``body``, or (``None``) above them."""
        p, n, is_stacked = self.params, len(self.params.rows), column is None
        top = self._now_text.height + LABEL_GAP if p.now is not None else 0.0
        plot = self._axes(body, body.x0, top, is_stacked).plot
        around = body.height - plot.height
        height = min(plot.height, n * TALLEST_ROW * (self.portrait_growth if self.is_portrait else 1.0)) + around
        area = Region(body.x0, body.center[1] - height / 2, body.x1, body.center[1] + height / 2)
        row_height = (height - around) / n
        for size in shrinking_sizes(self._wanted, self._floor):
            cap = self._cap * size
            bar_room = row_height * BAR_SHARE_BELOW if size > self._floor else THINNEST_BAR
            room = row_height * FILLED_STACKED - LABEL_GAP - bar_room if is_stacked else row_height * FILLED
            indents = [self._icon_room(cap, [row] if is_stacked else p.rows) for row in p.rows]
            if column is None:
                scale = self._value_scale(size)
                widths = [body.width - (2 * SIDE_GAP + scale * value.width if value is not None else 0.0) for value in self._values]
            else:
                widths = [column * body.width] * n
            labels = [measure_text(row.label, max(width - indent, 0.1) / WIDTH_SLACK, size=size, balance=True) for row, width, indent in zip(p.rows, widths, indents)]
            if all(label.fits and label.height <= room for label in labels):
                break
        left = body.x0 if is_stacked else body.x0 + indents[0] + max(label.width for label in labels) * WIDTH_SLACK + SIDE_GAP
        lines = ["\n".join(label.lines) for label in labels]
        return _Plan(self._axes(area, left, top, is_stacked), size, lines, max(label.height for label in labels), is_stacked)

    def _axes(self, area: Region, left: float, top: float, is_stacked: bool) -> ChartAxes:
        """The axes in ``area`` with the plot from ``left`` to where every value beside a bar still fits,
        and as many ticks as have room for their labels."""
        p, size = self.params, self._value_size
        beside = [] if is_stacked else [(span.end, SIDE_GAP + value.width) for span, value in zip(p.spans(), self._values) if value is not None]
        for count in range(MOST_TICKS, FEWEST_TICKS - 1, -1):
            axis = p.axis(count)
            labels = [measure_text(label, math.inf, size=size).width for label in axis.labels]
            x0 = max(left, area.x0 + labels[0] / 2)
            room = area.x1 - x0
            width = min([room - labels[-1] / 2, *((room - taken) / max(axis.fraction(end), 0.01) for end, taken in beside)])
            places = [axis.fraction(tick) * width for tick in axis.ticks]
            if all(b - a >= (wa + wb) / 2 + TICK_GAP for a, b, wa, wb in zip(places, places[1:], labels, labels[1:])):
                break
        rows = ChartAxis(0, len(p.rows), (), ())
        return chart_axes(Region(x0 - labels[0] / 2, area.y0, area.x1, area.y1), axis, rows, size=p.value_size, grid="x", right=room - width, top=top)

    def _value_scale(self, label_size: float) -> float:
        """How much smaller the values are above the bars: at most as large as the labels beside them."""
        return min(1.0, label_size / self._value_size)

    @staticmethod
    def _icon_room(cap: float, rows: list[RangeRow]) -> float:
        """The width left of the labels of ``rows``, which line up, for their icons; ``cap``: height of a
        capital letter."""
        return (ICON_HEIGHT + ICON_GAP) * cap if any(row.icon for row in rows) else 0.0

    @cached_property
    def _values(self) -> list[Text | None]:
        """Each row's value as drawn, not placed."""
        return [self.text(words, size=self._value_size, color=self.params.value_color) if words else None for words in self.params.value_texts()]

    @cached_property
    def _now_text(self) -> Paragraph:
        return fit_text(self.params.now_label, self.safe_area.width, size=self._value_size, color=self.params.now_color, weight=BOLD)
