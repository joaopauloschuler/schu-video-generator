"""``bar_chart``: labelled bars that grow while their value labels count up (no LaTeX); with
``changes`` they grow / shrink to new values between beats and, with ``sort``, re-sort; with
``series`` each category has a group of bars (:mod:`.grouped_bars`) or, with ``stack``, one bar of
segments (:mod:`.stacked_bars`)."""

from collections.abc import Callable
from typing import Any, Literal

import numpy as np

from vidgen.api import *

from .bar_difference import BarDifference, check_difference, difference_bracket, difference_label
from .chart_changes import ChangingChart, keep_opacity, lerp, waits_for_reveal
from .chart_data import DataParam
from .chart_numbers import UnchangedFloat
from .grouped_bars import GROUP_FILL, MAX_BAR_HEIGHT, MAX_BAR_WIDTH, BarSeries, GroupedBars, bar_pitch, check_series, series_names, series_steps
from .math_axes import Moved
from .reference_lines import ReferenceLine, check_labels, label_names, reference_label, stacked
from .stacked_bars import StackedBars, check_stack


#: How much a bar's labels fade (at most, half way) while it moves to another slot.
SWAP_FADE = 0.75

#: Share of the width beside the category labels that horizontal bars keep at least.
MIN_BAR_SHARE = 0.25

#: Room kept beside a value label right / left of the horizontal bars.
RIGHT_GAP, LEFT_GAP = 0.15, 0.3

#: Widest reference line label beside vertical bars, as a share of the body's width.
LINE_LABEL_SHARE = 0.25

#: Space between a reference line's end and its label.
LINE_LABEL_GAP = 0.15

#: Space between two of these labels, above horizontal bars and beside vertical ones: there they
#: wrap in 9:16, and two labels must stand further apart than the text lines of one.
LINE_ROW_GAP, LINE_COLUMN_GAP = 0.2, 0.4


def widest_label(width: float, negative: bool) -> float:
    """The widest value label that leaves horizontal bars ``MIN_BAR_SHARE`` of ``width``, with
    room for one label right of the bars and, with ``negative`` bars, one left of them."""
    room = width * (1 - MIN_BAR_SHARE) - RIGHT_GAP
    return (room - LEFT_GAP) / 2 if negative else room


def side_widths(widths: list[float], values: list[float], baseline: float) -> tuple[float, float]:
    """The widest value label left and right of horizontal bars (0 for a side without labels)."""
    left = max((w for w, v in zip(widths, values, strict=True) if v < baseline), default=0.0)
    right = max((w for w, v in zip(widths, values, strict=True) if v >= baseline), default=0.0)
    return left, right


@scene("bar_chart")
class BarChart(ChangingChart, NarratedScene):
    """``horizontal`` defaults to vertical bars, or horizontal ones in a portrait frame with more
    than 5 bars. ``reveal: all`` (default) grows every bar in beat 1; ``per_beat`` grows bar *i* at beat
    *i* (spread evenly when there are more bars than beats). Each of ``changes`` is a step of
    its own: the bars grow or shrink to its values (and re-sort with ``sort``), or on a word
    with ``{reveal: change<N>, at: "@word"}``. With ``highlight`` set, one more step dims the
    other bars (it gets its own beat when there is one left). ``difference`` adds a step before it: a
    bracket over two bars with their computed change. ``series`` instead of ``values``
    draws 2 to 4 bars side by side per category, with a legend: ``per_beat`` then grows series
    *i* at beat *i*, and ``highlight`` names a series. ``stack: true`` (or ``percent``) stacks the
    series in one bar per category instead.

    Action targets: ``title``, ``bar<N>`` (1-based) and ``bar:<label>`` (a bar with its value and
    category labels), ``line<N>`` and ``line:<label>`` (a reference line with its label),
    ``change<N>`` (the bars; revealing it plays change N), ``difference`` (the bracket with its text). With ``series``: ``title``,
    ``series<N>`` and ``series:<name>`` (a series' bars with their value labels) and
    ``bar:<name>@<label>`` (one bar with its value label).
    """

    outro = 0.5
    target_patterns = ("title", "bar<N>", "bar:<label>", "line<N>", "line:<label>", "change<N>", "difference", "series<N>", "series:<name>", "bar:<name>@<label>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any), then ``bar<N>`` and ``bar:<label>`` per bar, ``line<N>`` and
        ``line:<label>`` per reference line, ``change<N>`` per change, ``difference``; with ``series``
        :func:`~.grouped_bars.series_names` after the title."""
        names = ["title"] if params.title else []
        if params.series:
            return names + series_names(params)
        for i, label in enumerate(params.labels, start=1):
            names += [f"bar{i}", *labelled("bar", label)]
        names += label_names("line", params.reference_lines)
        names += [f"change{k}" for k in range(1, len(params.changes) + 1)]
        return names + (["difference"] if params.difference else [])

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """``reveal: all``: one step, the last bar, rising or falling as the values do from first
        to last; ``per_beat``: one per bar, rising or falling from the bar before; then the
        closing steps of the difference and the highlighted bar (``series``: :func:`~.grouped_bars.series_steps`)."""
        if params.series:
            return series_steps(params)
        values = params.values
        if params.reveal == "all":
            steps = [RevealStep(f"bar{len(values)}", value_trend(values))]
        else:
            steps = [RevealStep(f"bar{i + 1}", value_trend(values[i - 1 : i + 1]) if i else None) for i in range(len(values))]
        states = params.states()
        steps += [RevealStep(f"change{k}", value_trend([sum(states[k - 1]), sum(states[k])])) for k in range(1, len(states))]
        if params.difference:
            steps.append(RevealStep("difference", value_trend([values[i] for i in params.difference.bars(params.labels)]), closing=True))
        hi = params.highlight_index()
        return steps + ([RevealStep(f"bar{hi + 1}", closing=True)] if hi is not None else [])

    class Params(SceneParams):
        title: TranslatableWords = ""
        """Chart title (in the header band at the top)."""
        labels: list[TranslatableWords] = Field(min_length=1)
        """Bar labels (with series: the categories). "" leaves the space under a bar empty (not with series)."""
        values: list[UnchangedFloat] = Field(default_factory=list, min_length=1)
        """One value per label; negatives allowed. Required without series."""
        series: list[BarSeries] = Field(default_factory=list)
        """2 to 4 series compared side by side in each category, instead of values: {name, values, color}, one value per label, at most 24 bars; a legend names them (stack: one on top of the other). Not with changes, sort, reference_lines, difference or colors."""
        data: DataParam = None
        """Read labels and values (or series) from a CSV file instead: {file, labels, values} or {file, labels, series: [...]} name its columns; where, first and last choose rows."""
        stack: bool | Literal["percent"] = False
        """With series: one bar per category, made of a segment per series. true: each bar is as long as its total, written at its end; percent: every bar is 100 % and the labels are shares in %. At most 12 labels, no negative values, no baseline."""
        changes: list[list[UnchangedFloat]] = Field(default_factory=list)
        """Values the bars change to, one list per change (one value per label): change N plays in its own step after the bars grow (before the highlight), or on a word with {reveal: changeN, at: '@word'}. One scale for every change, so heights compare."""
        sort: bool = False
        """Order the bars by value, largest first (at the top when horizontal); they re-sort at each change."""
        reference_lines: list[ReferenceLine] = Field(default_factory=list, max_length=3)
        """Up to 3 dashed lines at fixed values (a target, a limit), e.g. {value: 50, label: target}: each is labelled with its name and value, and counts in the scale of the bars."""
        difference: BarDifference | None = None
        """The change from one bar to another, computed and written over a bracket whose arrow points to the second: {from: '2021', to: '2024', show: percent}; drawn in its own step after the bars. Only over vertical bars, which it makes the default; not with changes or series."""
        unit: TranslatableStr = ""
        """Appended to every value label, e.g. '%' or ' ms'."""
        value_format: str | None = None
        """Python format for value labels, e.g. '{:.1f}'; default: the decimals the values need, up to 4 (longer values: 2, or more so that none reads as a false 0 or like a different value)."""
        colors: Literal["palette"] | ThemeColor | list[ThemeColor] = "primary"
        """One color, one color per bar, or 'palette' (theme.palette)."""
        highlight: int | TextRef | None = None
        """Bar to highlight: 0-based index or label; with series: the name of a series."""
        highlight_color: ThemeColor = "highlight"
        """Color of the value label of the highlighted bar (or of each bar of the highlighted series; not with stack, whose labels stay readable on their segment)."""
        horizontal: bool | None = None
        """Horizontal bars; default: vertical, horizontal in a portrait frame with more than 5 bars (not with difference); with series also where the value labels are too wide for vertical ones."""
        reveal: Literal["all", "per_beat"] = "all"
        """all: every bar grows in beat 1; per_beat: bar i (with series: every bar of series i) grows at beat i."""
        baseline: float = 0.0
        """Value the bars start from (e.g. 1.0 for losses)."""
        caption: TranslatableWords = ""
        """Note under the chart (e.g. the data source)."""
        caption_size: ThemeSize = "caption"
        """Caption text size."""
        caption_color: ThemeColor = "dim"
        """Caption color."""
        title_size: ThemeSize = "heading"
        """Title size (1.3x in a portrait frame)."""
        title_color: ThemeColor = "text"
        """Title color."""
        label_size: ThemeSize = "caption"
        """Category label size (never below the readable minimum)."""
        value_size: ThemeSize | None = None
        """Value label size; default body (caption with more than 6 bars). Labels too wide for their bar shrink towards the readable minimum, a word unit (' min') may move under the number, and in a portrait frame the bars turn horizontal when even that does not fit."""

        @field_validator("value_format")
        @classmethod
        def _format(cls, v: str | None) -> str | None:
            return None if v is None else check_format(v)

        @model_validator(mode="after")
        def _consistent(self) -> SceneParams:
            if self.stack and not self.series:
                raise ValueError("stack: needs series (series: [{name, values}]), one segment of each bar per series")
            if self.series:
                check_series(self)
                if self.stack:
                    check_stack(self)
                return self
            if not self.values:
                raise ValueError("values: give one value per label (or series: for grouped bars)")
            n = len(self.values)
            if len(self.labels) != n:
                raise ValueError(f"labels has {len(self.labels)} entries but values has {n}")
            for k, change in enumerate(self.changes):
                if len(change) != n:
                    raise ValueError(f"changes[{k}] has {len(change)} values but there are {n} bars (one value per label, in the order of labels)")
            if isinstance(self.colors, list) and len(self.colors) != n:
                raise ValueError(f"colors has {len(self.colors)} entries but values has {n}")
            if isinstance(self.highlight, int) and not 0 <= self.highlight < n:
                raise ValueError(f"highlight index {self.highlight} out of range (0..{n - 1})")
            if isinstance(self.highlight, str) and self.highlight not in self.labels:
                raise ValueError(f"highlight {self.highlight!r} is not one of the labels")
            check_labels("reference_lines", self.reference_lines)
            if self.difference:
                check_difference(self)
            return self

        def states(self) -> list[list[float]]:
            """The values of every state: ``values``, then each change's."""
            return [list(self.values), *(list(c) for c in self.changes)]

        def all_values(self) -> list[float]:
            """Every value a bar shows: of every state, or of every series, one after another."""
            return [v for row in ([s.values for s in self.series] or self.states()) for v in row]

        def label_format(self) -> str:
            """The format of every value label (``value_format``, else from all the values)."""
            return self.value_format or honest_format(self.all_values())

        def highlight_index(self) -> int | None:
            """Index of the highlighted bar (or series), or ``None``."""
            if self.series:
                return None if self.highlight is None else [s.name for s in self.series].index(str(self.highlight))
            if isinstance(self.highlight, str):
                return self.labels.index(self.highlight)
            return self.highlight

    def bar_colors(self) -> list[str]:
        """One resolved color per bar."""
        p = self.params
        n = len(p.values)
        if p.colors == "palette":
            return [self.theme.palette_color(i) for i in range(n)]
        if isinstance(p.colors, list):
            return [self.theme.color(c) for c in p.colors]
        return [self.theme.color(p.colors)] * n

    def _header(self) -> tuple[Target | None, Mobject | None, Region]:
        """The title (a target) and the caption, where given, and the space between them."""
        p = self.params
        body, title_target, cap = self.safe_area, None, None
        if p.title:
            title = chart_title(p.title, size=p.title_size, color=p.title_color, area=self.safe_area)
            title_target = self.target("title", title)
            body = body.below(title, gap=0.45)
        if p.caption:
            cap = chart_caption(p.caption, body, size=p.caption_size, color=p.caption_color)
            body = body.above(cap, gap=0.3)
        return title_target, cap, body

    def construct(self) -> None:
        p = self.params
        if p.series:
            (StackedBars if p.stack else GroupedBars)(self).construct()
            return
        n = len(p.values)
        states = p.states()
        every = p.all_values()
        hi_index = p.highlight_index()
        fmt = p.label_format()
        colors = self.bar_colors()
        title_target, cap, body = self._header()
        full, line_labels = body, []
        negative = any(v < p.baseline for v in every)
        floor = readable_size()
        wanted = max(float(self.theme.size(p.value_size or ("body" if n <= 6 else "caption"))), floor)
        horizontal = False if p.difference else p.horizontal
        label_size = chart_label_size(p.label_size)
        style: tuple[float, bool] | None = None

        def strong(k: int) -> bool:   # the k-th of ``every``
            return k % n == hi_index

        if horizontal is not True:
            if p.reference_lines:  # their labels stand right of the bars
                line_labels = self._line_labels(label_size, full.width * LINE_LABEL_SHARE, "left")
                body = Region(full.x0, full.y0, full.x1 - max(m.width for m in line_labels) - LINE_LABEL_GAP - 0.1, full.y1)
            label_width = body.width * self._plot_share() / n * 0.92
            style = self._value_style(fmt, label_width, wanted, floor, every, strong)
            if horizontal is None:
                horizontal = self.is_portrait and (n > 5 or style is None)
        if horizontal:
            if p.reference_lines:  # their labels stand above the bars, in up to one row per line
                line_labels = self._line_labels(label_size, full.width, "center")
                body = full.below(full.y1 - LINE_LABEL_GAP - len(line_labels) * _row_height(line_labels))
            label_width, slot_h = self._row_room(body, label_size, negative)
            style = self._value_style(fmt, label_width, wanted, floor, every, strong, slot_h - 0.15)
        value_size, split = style or (floor, False)
        label_scale = 1.0
        plot = body
        if p.difference:
            difference_words, plot = difference_label(p, body, wanted)

        def value_label(v: float, i: int) -> Mobject:
            label = self._value_label(v, fmt, value_size, split, i == hi_index).scale(label_scale)
            if p.reference_lines:  # readable where a line crosses it
                label.set_stroke(self.theme.background, width=8, background=True).set_z_index(2)
            return label

        def every_label() -> list[Mobject]:   # each bar's label at each state's value: the room they need
            return [value_label(v, i) for state in states for i, v in enumerate(state)]

        finals = every_label()
        if style is None:  # nothing fits even at the readable size: scale down
            label_scale = self._label_scale(finals, every, label_width, horizontal, negative)
            finals = every_label()
        layout = self._horizontal if horizontal else self._vertical
        geo = layout(plot, finals, negative, label_size, every)
        cats, base_line, box, place, put_cat = geo["labels"], geo["axis"], geo["box"], geo["place"], geo["cat"]
        self._values, self._slots = list(p.values), self._order(p.values)
        bar_rects = []
        for i, color in enumerate(colors):
            center, width, height = box(self._slots[i], p.values[i])
            bar_rects.append(Rectangle(width=width, height=height).move_to(center).set_fill(color, opacity=0.92).set_stroke(width=0))
            put_cat(cats[i], self._slots[i])
        start_labels = [place(value_label(p.baseline, i), self._slots[i], p.baseline) for i in range(n)]
        outlines = [Rectangle(stroke_width=0) for _ in range(n)]

        def set_label(i: int, value: float, slot: float) -> None:
            self._relabel(start_labels[i], place(value_label(value, i), slot, value))

        def set_bar(i: int, value: float, slot: float, label_value: float | None = None) -> None:
            """Bar ``i`` at ``value`` in ``slot`` (a fraction while it moves), its value label
            at ``label_value`` (default: ``value``) and the box a highlight draws round them."""
            center, width, height = box(slot, value)
            bar_rects[i].stretch_to_fit_width(width).stretch_to_fit_height(height).move_to(center)
            put_cat(cats[i], slot)
            set_label(i, value if label_value is None else label_value, slot)
            final = start_labels[i] if label_value is None else place(value_label(value, i), slot, value)
            outlines[i].become(self._outline(bar_rects[i], final, value >= p.baseline, horizontal))

        for i in range(n):
            set_bar(i, p.values[i], self._slots[i], p.baseline)

        def grow(i: int) -> list[Animation]:
            v, slot = self._values[i], self._slots[i]
            return [*self._grow_bar(bar_rects[i], start_labels[i], v, horizontal, lambda value: set_label(i, value, slot)), *([FadeIn(cats[i])] if p.labels[i] else [])]

        bars = [
            self.target(
                [f"bar{i + 1}", *labelled("bar", lab)],
                VGroup(bar_rects[i], start_labels[i], cats[i]),
                entrance=lambda i=i: grow(i),
                outline=outlines[i],
            )
            for i, lab in enumerate(p.labels)
        ]
        self._bars, self._rects, self._labels, self._cats, self._set_bar = bars, bar_rects, start_labels, cats, set_bar
        lines = self._reference_lines(line_labels, geo["across"], horizontal, full) if p.reference_lines else []
        if p.difference:

            def over_bar(i: int) -> tuple[float, float]:   # over the value label, or over the axis when the bar goes down
                v, slot = p.values[i], self._slots[i]
                top = place(value_label(v, i), slot, v) if v >= p.baseline else base_line
                return float(box(slot, v)[0][0]), float(top.get_top()[1])

            ends = [over_bar(i) for i in p.difference.bars(p.labels)]
            bracket = difference_bracket(difference_words, *ends, body, self.theme.color(p.difference.color))
            line, head, text = bracket
            difference = self.target("difference", bracket, outline=text,
                                     entrance=lambda: [LaggedStart(Create(line), AnimationGroup(FadeIn(head), FadeIn(text)), lag_ratio=0.8)])
        self.setup_changes(len(p.changes), VGroup(*[b.mobject for b in bars]))

        def frame() -> list[Animation]:  # entrance() skips what an action revealed already
            anims = self.entrance(title_target) if title_target is not None else []
            for line in lines:
                if not waits_for_reveal(self, line.names):
                    anims += self.entrance(line)
            return anims + ([FadeIn(cap)] if cap is not None else []) + [Create(base_line)]

        def grow_all() -> list[Animation]:
            entrances = [AnimationGroup(*self.entrance(b)) for b in bars if not self.is_shown(b)]
            return [LaggedStart(*entrances, lag_ratio=0.12)] if entrances else []

        steps: list = []
        if p.reveal == "all":
            steps.append(lambda: frame() + grow_all())
        else:
            steps.append(lambda: frame() + self.entrance(bars[0]))
            steps.extend((lambda i=i: self.entrance(bars[i])) for i in range(1, n))
        steps += self.change_steps()
        if p.difference:
            steps.append(lambda: [] if waits_for_reveal(self, ["difference"]) else self.entrance(difference))
        if hi_index is not None:

            def focus() -> list[Animation]:
                others = [m for i in range(n) if i != hi_index and self.is_shown(bars[i]) for m in (bar_rects[i], start_labels[i])]
                return [m.animate.set_opacity(0.4) for m in others] + [
                    Indicate(start_labels[hi_index], color=self.theme.color(p.highlight_color), scale_factor=1.15)
                ]

            steps.append(focus)
        self.reveal(steps, fraction=0.75, cap=1.6, closing=(p.difference is not None) + (hi_index is not None))
        self.finish()

    def _value_label(self, v: float, fmt: str, size: float, split: bool, strong: bool) -> Mobject:
        """The label of a value, its unit under the number when ``split``; bold in
        ``highlight_color`` when ``strong``."""
        p = self.params
        color, weight = (p.highlight_color, BOLD) if strong else ("text", NORMAL)
        number = self.text(format_value(v, fmt, "" if split else p.unit), size=size, color=color, weight=weight)
        if not split:
            return number
        unit = self.text(p.unit.strip(), size=size * self.unit_ratio, color=color, weight=weight)
        return VGroup(number, unit).arrange(DOWN, buff=self.unit_gap)

    def _label_scale(self, labels: list[Mobject], values: list[float], width: float, horizontal: bool, negative: bool) -> float:
        """How much to scale the value ``labels`` of ``values`` down when even the readable size
        is wider than ``width``."""
        widths = [m.width for m in labels]
        if not horizontal:
            return width / max(widths)
        # the two sides share the room, so a short side leaves more to the other
        return min(1.0, width * (2 if negative else 1) / sum(side_widths(widths, values, self.params.baseline)))

    @staticmethod
    def _relabel(label: Mobject, new: Mobject) -> None:
        """Turn a value ``label`` into ``new`` at the opacity it shows."""
        label.become(keep_opacity(new, label))
        for old, text in zip(_texts(label), _texts(new)):
            old.original_text = text.original_text  # become() keeps the old string (layout dump)

    def _grow_bar(self, rect: Mobject, label: Mobject, v: float, horizontal: bool, set_label: Callable[[float], None]) -> list[Animation]:
        """A bar of value ``v`` grows from the baseline while its label counts up (``set_label``
        shows a value on it)."""
        base = self.params.baseline
        edge = (LEFT if v >= base else RIGHT) if horizontal else (DOWN if v >= base else UP)
        seed = rect.copy().stretch(1e-3, 0 if horizontal else 1, about_edge=edge)
        return [ReplacementTransform(seed, rect), UpdateFromAlphaFunc(label, lambda m, a: set_label(base + a * (v - base)))]

    def _line_labels(self, size: float, max_width: float, align: str) -> list[Mobject]:
        """The label of each reference line."""
        p = self.params
        return [reference_label(line, p.value_format, p.unit, size, max_width, align) for line in p.reference_lines]

    def _reference_lines(self, labels: list[Mobject], across: Callable[[float], tuple], horizontal: bool, area: Region) -> list[Target]:
        """Place ``labels`` inside ``area``, right of the lines or (``horizontal`` bars) above
        them, without overlaps, and register each line with its label as a target.
        ``across``: the ends of a line over the plot at a value."""
        p = self.params
        ends = [across(line.value) for line in p.reference_lines]
        if horizontal:
            rows: list[list[Mobject]] = []
            for label, (top, _) in zip(labels, ends):
                half = label.width / 2
                x = min(max(top[0], area.x0 + half), area.x1 - half)
                row = next((k for k, row in enumerate(rows) if all(abs(x - m.get_center()[0]) >= half + m.width / 2 + 0.2 for m in row)), len(rows))
                rows += [[]] if row == len(rows) else []
                rows[row].append(label.move_to([x, top[1] + LINE_LABEL_GAP + (row + 0.5) * _row_height(labels), 0]))
        else:
            order = sorted(range(len(labels)), key=lambda i: p.reference_lines[i].value)
            half = max(m.height for m in labels) / 2
            for i, y in zip(order, stacked([ends[i][1][1] for i in order], 2 * half + LINE_COLUMN_GAP, area.y0 + half, area.y1 - half)):
                labels[i].move_to([ends[i][1][0] + LINE_LABEL_GAP + labels[i].width / 2, y, 0])
        names = label_names("line", p.reference_lines)
        targets = []
        for i, (line, label) in enumerate(zip(p.reference_lines, labels)):
            dashes = DashedLine(*ends[i], dash_length=0.12, stroke_width=3, color=self.theme.color(line.color)).set_z_index(1)
            targets.append(self.target(names[2 * i : 2 * i + 2], VGroup(dashes, label), entrance=lambda d=dashes, m=label: [Create(d), FadeIn(m)]))
        return targets

    def _order(self, values: list[float]) -> list[int]:
        """Each bar's slot: its position, or with ``sort`` its rank, largest first (ties keep
        the order of the labels)."""
        if not self.params.sort:
            return list(range(len(values)))
        ranked = sorted(range(len(values)), key=lambda i: (-values[i], i))
        slots = [0] * len(values)
        for slot, i in enumerate(ranked):
            slots[i] = slot
        return slots

    def play_change(self, old: int, new: int) -> list[Animation]:
        """Every bar grows or shrinks to state ``new``'s value while its label counts and, with
        ``sort``, slides to its new slot; bars not on screen yet take their new place at once."""
        values = self.params.states()[new]
        slots = self._order(values)
        start_values, start_slots = self._values, self._slots
        self._values, self._slots = list(values), slots
        anims: list[Animation] = []
        for i, (v0, v1, s0, s1) in enumerate(zip(start_values, values, start_slots, slots)):
            if not self.is_shown(self._bars[i]):
                self._set_bar(i, v1, s1, self.params.baseline)
                continue

            texts = [(m, _seen(m)) for m in (self._cats[i], self._labels[i])]

            def move(m: Mobject, a: float, i: int = i, v0: float = v0, v1: float = v1, s0: float = s0, s1: float = s1, texts: list = texts) -> None:
                self._set_bar(i, lerp(v0, v1, a), lerp(s0, s1, a))
                if s0 != s1:   # labels passing others fade on the way, so two never read as one
                    for text, seen in texts:
                        text.set_fill(opacity=seen * (1 - SWAP_FADE * np.sin(np.pi * a)))

            anims += [UpdateFromAlphaFunc(self._rects[i], move), Moved(self._labels[i]), Moved(self._cats[i])]
        return anims

    #: A unit under its number (``value_size`` too wide for a slot) is this share of the size.
    unit_ratio = 0.8
    #: Space between the number and the unit under it.
    unit_gap = 0.06

    def _plot_share(self) -> float:
        """Share of the body width vertical bars use."""
        return 1.0 if self.is_portrait else 0.9

    def _value_style(
        self, fmt: str, width: float, size: float, floor: float, values: list[float], strong: Callable[[int], bool], height: float = float("inf")
    ) -> tuple[float, bool] | None:
        """``(size, unit below the number)`` for value labels of ``values`` no wider than ``width``:
        the requested size (or 10 % less) on one line, else with the unit (a word, as ``' min'``)
        under the number if two lines fit ``height``, then the same at smaller sizes down to
        ``floor``; ``None`` if nothing fits. ``strong``: whether the label of the k-th value is bold."""
        p = self.params
        texts = [format_value(v, fmt, p.unit) for v in values]
        numbers = [format_value(v, fmt) for v in values]
        splittable = p.unit.startswith(" ") and bool(p.unit.strip())

        def wide(strings: list[str], s: float) -> float:
            return max(self.text(t, size=s, weight=BOLD if strong(k) else NORMAL).width for k, t in enumerate(strings))

        def fits(s: float, split: bool) -> bool:
            if not split:
                return wide(texts, s) <= width
            unit = self.text(p.unit.strip(), size=s * self.unit_ratio, weight=BOLD)
            two_lines = self.text(numbers[0], size=s, weight=BOLD).height + self.unit_gap + unit.height
            return max(wide(numbers, s), unit.width) <= width and two_lines <= height

        steps = [[size * f for f in group if size * f >= floor] for group in ((1.0, 0.9), (0.8,), (0.7, 0.6))]
        steps.append([floor])
        for group in steps:
            for split in ((False, True) if splittable else (False,)):
                for s in group:
                    if fits(s, split):
                        return s, split
        return None

    #: Space between the axis and a highlight box around a bar (box buff 0.12 + a little).
    outline_gap = 0.15

    def _outline(self, bar: Mobject, label: Mobject, up: bool, horizontal: bool) -> Rectangle:
        """What a highlight box surrounds: the bar and its final value label, stopping short of the
        axis, so the box sits on the axis instead of crossing it (category labels stay outside)."""
        group = VGroup(bar, label)
        x0, y0 = group.get_corner(DL)[:2]
        x1, y1 = group.get_corner(UR)[:2]
        gap = self.outline_gap
        if horizontal:
            x0, x1 = (bar.get_left()[0] + gap, x1) if up else (x0, bar.get_right()[0] - gap)
        else:
            y0, y1 = (bar.get_bottom()[1] + gap, y1) if up else (y0, bar.get_top()[1] - gap)
        width, height = max(x1 - x0, 0.05), max(y1 - y0, 0.05)
        return Rectangle(width=width, height=height, stroke_width=0).move_to([(x0 + x1) / 2, (y0 + y1) / 2, 0])

    # ----- layouts ---------------------------------------------------------------------------

    @staticmethod
    def _category(label: str, width: float, size: float, height: float | None = None, align: str = "center") -> Mobject:
        """A category label no wider than ``width``; an empty group for an empty one."""
        return fit_text(label, width, height, size=size, min_size=readable_size(), color="text", align=align) if label else VGroup()

    def _vertical(self, body: Region, finals: list[Mobject], negative: bool, label_size: float, values: list[float], per_slot: int = 1) -> dict:
        """The layout of vertical bars for ``values`` (every state's): category labels, the
        axis, and functions of a slot (a fraction while a bar moves) and a value: ``box`` (the
        centre, width and height of a bar from ``start``, default the baseline), ``place`` (a
        value label), ``cat`` (a category label), ``across`` (the ends of a line over the plot
        at a value). ``per_slot`` bars side by side share a slot; ``step`` is how far apart they
        stand, in slots."""
        p = self.params
        n = len(p.labels)
        plot_w = body.width * self._plot_share()
        slot_w = plot_w / n
        pitch = bar_pitch(slot_w, per_slot, MAX_BAR_WIDTH)
        bar_w = pitch * (1 if per_slot == 1 else GROUP_FILL)
        cats = [self._category(lab, slot_w * 0.94, label_size, height=body.height * 0.14) for lab in p.labels]
        cat_h = max(c.height for c in cats)
        val_h = max(f.height for f in finals)
        bottom, top = body.y0, body.y1
        y_lo = bottom + cat_h + 0.25 + (val_h + 0.12 if negative else 0)
        y_hi = top - val_h - 0.15
        in_scale = [p.baseline, *values, *(line.value for line in p.reference_lines)]
        lo, hi = min(in_scale), max(in_scale)
        scale = (y_hi - y_lo) / ((hi - lo) or 1.0)

        def y(v: float) -> float:
            return y_lo + (v - lo) * scale

        left = body.center[0] - plot_w / 2

        def x(slot: float) -> float:
            return left + slot_w * (slot + 0.5)

        def box(slot: float, v: float, start: float = p.baseline) -> tuple[np.ndarray, float, float]:
            return np.array([x(slot), (y(v) + y(start)) / 2, 0]), bar_w, max(abs(v - start) * scale, 1e-3)

        def cat(label: Mobject, slot: float) -> None:
            label.move_to([x(slot), bottom + cat_h - label.height / 2, 0])

        def across(v: float) -> tuple[list[float], list[float]]:
            return [left, y(v), 0], [left + plot_w, y(v), 0]

        axis = Line(*across(p.baseline), color=self.theme.color("dim"), stroke_width=2)

        def place(label: Mobject, slot: float, v: float) -> Mobject:
            end = y(v)
            if v >= p.baseline:
                return label.move_to([x(slot), end + 0.12 + label.height / 2, 0])
            return label.move_to([x(slot), end - 0.12 - label.height / 2, 0])

        return {"labels": cats, "axis": axis, "box": box, "place": place, "cat": cat, "across": across, "step": pitch / slot_w}

    def _rows(self, body: Region, label_size: float, per_slot: int = 1) -> tuple[list[Mobject], float, float]:
        """The rows of horizontal bars (``per_slot`` bars each): category labels, the x where the
        value labels and bars may start, and a row's height."""
        labels = self.params.labels
        cats = [self._category(lab, body.width * 0.3, label_size, align="right") for lab in labels]
        tallest = max(c.height for c in cats)
        slot_h = min(body.height / len(labels), max(self.slot_height[self.is_portrait] * (1 + per_slot) / 2, tallest + 0.3))
        return cats, body.x0 + max(c.width for c in cats) + 0.35, slot_h

    def _row_room(self, body: Region, label_size: float, negative: bool, per_slot: int = 1) -> tuple[float, float]:
        """The widest value label horizontal bars leave room for, and a row's height."""
        _, x_labels, slot_h = self._rows(body, label_size, per_slot)
        return widest_label(body.x1 - x_labels, negative), slot_h

    def _horizontal(self, body: Region, finals: list[Mobject], negative: bool, label_size: float, values: list[float], per_slot: int = 1) -> dict:
        """As :meth:`_vertical`, for horizontal bars (slot 0 at the top)."""
        p = self.params
        n = len(p.labels)
        cats, x_labels, slot_h = self._rows(body, label_size, per_slot)
        cat_right = body.x0 + max(c.width for c in cats)
        widths = [f.width for f in finals]
        left = right = max(widths)
        if right > widest_label(body.x1 - x_labels, negative) + 1e-6:
            left, right = side_widths(widths, values, p.baseline)
        x_lo = x_labels + (left + LEFT_GAP if negative else 0)
        x_hi = body.x1 - right - RIGHT_GAP
        in_scale = [p.baseline, *values, *(line.value for line in p.reference_lines)]
        lo, hi = min(in_scale), max(in_scale)
        scale = (x_hi - x_lo) / ((hi - lo) or 1.0)
        plot_h = slot_h * n
        y0 = body.center[1] + plot_h / 2

        def x(v: float) -> float:
            return x_lo + (v - lo) * scale

        def y(slot: float) -> float:
            return y0 - slot_h * (slot + 0.5)

        pitch = bar_pitch(slot_h, per_slot, MAX_BAR_HEIGHT)
        thick = pitch * (1 if per_slot == 1 else GROUP_FILL)

        def box(slot: float, v: float, start: float = p.baseline) -> tuple[np.ndarray, float, float]:
            return np.array([(x(v) + x(start)) / 2, y(slot), 0]), max(abs(v - start) * scale, 1e-3), thick

        def cat(label: Mobject, slot: float) -> None:
            label.move_to(np.array([cat_right - label.width / 2, y(slot), 0]))

        def across(v: float) -> tuple[list[float], list[float]]:
            return [x(v), y0, 0], [x(v), y0 - plot_h, 0]

        axis = Line(*across(p.baseline), color=self.theme.color("dim"), stroke_width=2)

        def place(label: Mobject, slot: float, v: float) -> Mobject:
            end = x(v)
            if v >= p.baseline:
                return label.move_to([end + 0.15 + label.width / 2, y(slot), 0])
            return label.move_to([end - 0.15 - label.width / 2, y(slot), 0])

        return {"labels": cats, "axis": axis, "box": box, "place": place, "cat": cat, "across": across, "step": pitch / slot_h}

    #: Height of a horizontal bar's slot (landscape, portrait), unless its label needs more.
    slot_height = (1.1, 1.5)


def _row_height(labels: list[Mobject]) -> float:
    """The height a row of reference line labels above the bars takes, with the space to the next."""
    return max(m.height for m in labels) + LINE_ROW_GAP


def _texts(mob: Mobject) -> list[Mobject]:
    """The ``Text`` parts of a value label (itself, or the number and unit lines)."""
    return [mob] if isinstance(mob, Text) else [m for m in mob.submobjects if isinstance(m, Text)]


def _seen(mob: Mobject) -> float:
    """The fill opacity ``mob`` shows (its most opaque part)."""
    return max((float(m.get_fill_opacity()) for m in mob.family_members_with_points()), default=1.0)
