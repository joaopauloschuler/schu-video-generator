"""``line_chart``: one or more series drawn over shared x values, with end-value labels; with
``changes`` the lines morph to new values between beats (the y axis rescaling when needed), and
the ``trace`` action sweeps a cursor dot along a line; with ``stops`` the lines grow together from x to x.
``events``, ``periods`` and a forecast mark places on the x axis (``chart_marks``).

Axes, ticks and labels are plain ``Text`` (Manim's ``Axes`` number labels need LaTeX).
"""

import logging
import math
import re
from collections.abc import Sequence
from itertools import groupby, zip_longest
from typing import Any, Literal

import numpy as np

from vidgen.api import *

from .chart_changes import ChangingChart, keep_opacity, lerp, state_axes, swap_parts, waits_for_reveal
from .chart_data import DataParam
from .chart_marks import PLOT_GAP, Event, Period, SpanLabel, XValue, add_dashes, label_rows, split_path
from .chart_numbers import UnchangedFloat
from .chart_stops import last_reached, path_until
from .dates import date_as_text, date_position, increasing_date_positions, is_date_text
from .math_axes import LiveLabel, Moved
from .pie import window
from .reference_lines import ReferenceLine, check_labels, label_names, reference_label, stacked

log = logging.getLogger("vidgen.scenes")

#: Widest reference line label, as a share of the body's width.
LINE_LABEL_SHARE = 0.25

#: Space between two labels stacked right of the plot, and the same with reference lines: their
#: labels may wrap, and two labels must stand further apart than the text lines of one.
NOTE_GAP, LINE_NOTE_GAP = 0.16, 0.4

#: Share of a step with ``stops`` after which a line's new end label fades in; the lines stand by then.
LABEL_FADE = 0.75

#: Most of the body's height that the labels above the plot (events, periods, forecast) may take.
MARK_LABELS_SHARE = 0.36


class Series(SceneParams):
    """One line: ``name``, ``values`` (one per x) and an optional ``color``."""

    name: TranslatableStr
    """Series name (end label / legend)."""
    values: list[UnchangedFloat | None]
    """One value per x; null for a missing one (the line has a gap there)."""
    color: ThemeColor | None = None
    """Line color; default: the colour of the video's term the name is (terms:), else the theme.palette color at the series' position."""


def _auto_x_texts(xs: list[float]) -> list[str]:
    """The labels of numeric x values without ``x_format``: the first way of writing them that
    tells them all apart (they also name the points), with English marks. Plain ``{:g}`` unless it needs an
    exponent (years stay ``2020``), then like the ticks of the other charts (``1M``), then
    each on its own (``0.00001``, ``0.5``), then with up to 10 decimals."""

    def distinct(texts: list[str]) -> bool:
        return len(set(texts)) == len(texts)

    plain = [format_value(x, "{:g}", marks=ENGLISH_MARKS) for x in xs]
    if distinct(plain) and not any("e" in t for t in plain):
        return plain
    shared = tick_texts(xs, marks=ENGLISH_MARKS)
    if distinct(shared) and all(x == 0 or re.search("[1-9]", t) for x, t in zip(xs, shared)):
        return shared
    short = [short_number(x, marks=ENGLISH_MARKS) for x in xs]
    if distinct(short):
        return short
    return [format_value(x, "{:,.10f}", marks=ENGLISH_MARKS).rstrip("0").rstrip(".") for x in xs]


def _number_text(value: float) -> str:
    """An x number as the author writes it."""
    return str(int(value)) if float(value).is_integer() else str(value)


def _known(values: Sequence[float | None]) -> list[float]:
    """The values without the missing ones."""
    return [v for v in values if v is not None]


def _runs(values: Sequence[float | None]) -> list[slice]:
    """Where the line has no gap: one slice per unbroken stretch of values, in order."""
    stretches = [[j for j, _ in group] for known, group in groupby(enumerate(values), lambda item: item[1] is not None) if known]
    return [slice(js[0], js[-1] + 1) for js in stretches]


@scene("line_chart")
class LineChart(ChangingChart, NarratedScene):
    """``reveal: per_beat`` (default): series *i* is drawn at beat *i* (the axes appear with the
    first one; spread evenly when there are more series than beats). ``all``: every series is
    drawn in the first beat. Each series ends with a ``name value`` label. Each of ``changes``
    is a step of its own: the lines morph to its values and the y axis rescales when they leave
    it or would look flat (``rescale``), or on a word with ``{reveal: change<N>, at: "@word"}``.
    ``{trace: series<N>, to: x}`` sweeps a cursor dot with the line's value along it. A missing
    value (null) is a gap in its line, without a point target. With ``stops`` every step draws all
    lines on to the next of these x and the last step draws the rest. After the series, each of
    ``events`` and ``periods`` is a step, in the order of the x axis; from ``forecast_from`` the
    lines are dashed.

    Action targets: ``title``, ``axes``, ``series<N>`` (1-based), ``series:<name>`` (a line with
    its markers and end label), ``point:<name>@<x>`` (one data point, e.g. ``point:sparse@8``;
    ``x`` as its tick label reads, with ``#1``, ``#2`` after one that repeats), ``line<N>`` and
    ``line:<label>`` (a reference line with its label), ``event<N>``, ``event:<label>``,
    ``period<N>``, ``period:<label>``, ``forecast`` (the dashed part of the lines with its label;
    with a ``reveal`` it is drawn then) and ``change<N>`` (the lines; revealing it plays change N).
    """

    outro = 0.5
    #: Markers on screen that their line has not reached yet (their ids).
    _unreached: frozenset[int] = frozenset()
    target_patterns = ("title", "axes", "series<N>", "series:<name>", "point:<name>@<x>", "line<N>", "line:<label>",
                       "event<N>", "event:<label>", "period<N>", "period:<label>", "forecast", "change<N>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any), ``axes``, then per series ``series<N>``, ``series:<name>`` and its
        ``point:<name>@<x>``, ``line<N>`` and ``line:<label>`` per reference line, the same per
        event and period, ``forecast``, then ``change<N>`` per change."""
        names = (["title"] if params.title else []) + ["axes"]
        xs = cls.point_texts(params)
        for i, s in enumerate(params.series_list(), start=1):
            names += [f"series{i}", f"series:{s.name}"] + [f"point:{s.name}@{x}" for x, v in zip(xs, s.values) if v is not None]
        names += label_names("line", params.reference_lines) + label_names("event", params.events) + label_names("period", params.periods)
        names += ["forecast"] if params.forecast_from is not None else []
        return names + [f"change{k}" for k in range(1, len(params.changes) + 1)]

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per series, rising or falling as its values do from first to last
        (``reveal: all``: one step, the first series; with ``stops`` one per stop, as the first
        series does up to there), then one per event and period, then one per
        change, rising or falling as the lines' last values do."""
        series = params.series_list()
        if params.reveal == "all":
            series = series[:1]
        steps = [RevealStep(f"series{i}", value_trend(_known(s.values))) for i, s in enumerate(series, start=1)]
        if params.stops:
            xs = params.x_positions()
            known = [(x, v) for x, v in zip(xs, series[0].values) if v is not None]
            ys = np.interp([xs[0], *params.stop_positions()], *zip(*known)).tolist()
            steps = [RevealStep("series1", value_trend(pair)) for pair in zip(ys, ys[1:])]
        ends = [sum(_known(values)[-1] for values in state) for state in params.states()]
        steps += [RevealStep(name) for name in params.marks_in_order()]
        return steps + [RevealStep(f"change{k}", value_trend(ends[k - 1 : k + 1])) for k in range(1, len(ends))]

    @classmethod
    def trace_problem(cls, params: Any, name: str, options: Any) -> tuple[str, str] | None:
        """``trace`` sweeps a series' cursor to an x inside the chart."""
        if not name.startswith("series"):
            return ("target", f"{name}: trace sweeps a cursor along a line_chart series (series<N> or series:<name>)")
        if params.stops:
            return ("target", f"{name}: the lines are drawn stop by stop (stops), so no cursor can sweep along them")
        if options.scale is not None:
            return ("scale", f"{name}: scale is for a function_plot's vector; sweep the cursor with to")
        if any(None in s.values for i, s in enumerate(params.series_list(), start=1) if name in (f"series{i}", f"series:{s.name}")):
            return ("target", f"{name}: the line has missing values (null), so no cursor can sweep along it; trace a series without gaps")
        if not isinstance(options.to, float):
            return ("to", f"{name}: to is where the cursor stops on the x axis, e.g. to: 4")
        if all(isinstance(v, str) for v in params.x):
            if not 1 <= options.to <= len(params.x):
                kind = "categories" if params.date_positions() is None else "dates"
                return ("to", f"{name}: the x values are {kind}, so to is a position from 1 to {len(params.x)} (to: 2 is {params.x[1]!r}), not {options.to:g}")
            return None
        lo, hi = float(params.x[0]), float(params.x[-1])
        if not lo - 1e-9 <= options.to <= hi + 1e-9:
            return ("to", f"{name}: {options.to:g} is outside the x values [{lo:g}, {hi:g}]")
        return None

    def traced_item(self, target: Target) -> Any:
        """The cursor of the series ``target`` is (made when first traced; ``None``: not a series)."""
        i = self._series_of.get(id(target))
        if i is None:
            return None
        if i not in self._cursors:
            self._cursors[i] = _Cursor(self, i)
        return self._cursors[i]

    @staticmethod
    def x_texts(params: Any, marks: NumberMarks = ENGLISH_MARKS) -> list[str]:
        """The x values as their tick labels read; with English marks they name the points, in
        every video."""
        if all(isinstance(v, str) for v in params.x):
            return [str(v) for v in params.x]
        xs = [float(v) for v in params.x]
        if params.x_format is not None:
            return [format_value(x, params.x_format, marks=marks) for x in xs]
        return [localized_number(text, marks) for text in _auto_x_texts(xs)]

    @classmethod
    def point_texts(cls, params: Any) -> list[str]:
        """What names each x value in ``point:<name>@<x>``: its tick label, with ``#1``, ``#2``...
        after one that repeats."""
        texts = cls.x_texts(params)
        return [f"{text}#{texts[:i].count(text) + 1}" if texts.count(text) > 1 else text for i, text in enumerate(texts)]

    class Params(SceneParams):
        title: TranslatableWords = ""
        """Chart title (in the header band at the top)."""
        x: list[float] | list[TranslatableWords] = Field(min_length=2)
        """X values: increasing numbers, dates (YYYY, YYYY-MM or YYYY-MM-DD, each after the one before) or category names."""
        x_spacing: Literal["auto", "even"] = "auto"
        """auto: when every x is a date, each stands at its true position in time; even: dates stand at equal distances, as categories do, in any order. Numbers always stand at their values."""
        series: dict[TranslatableStr, list[UnchangedFloat | None]] | list[Series] = Field(min_length=1)
        """{name: [values]} or a list of {name, values, color}; one value per x, null for a missing one (the line has a gap there)."""
        data: DataParam = None
        """Read x and series from a CSV file instead: {file, x, series: [...]} name its columns; where, first and last choose rows."""
        x_label: TranslatableWords = ""
        """X axis label."""
        y_label: TranslatableWords = ""
        """Y axis label."""
        y_min: float | None = None
        """Lower end of the y axis; default: from the data."""
        y_max: float | None = None
        """Upper end of the y axis; default: from the data."""
        value_format: str | None = None
        """Python format for y ticks and end labels; default: automatic (end labels: the decimals the values need, up to 4; longer values: 2, or more so that none reads as a false 0 or like a different value)."""
        x_format: str | None = None
        """Python format for numeric x tick labels, e.g. '{:.1f}'; default: automatic (2020; 1M, 2M for large numbers)."""
        unit: TranslatableStr = ""
        """Appended to y values."""
        reveal: Literal["per_beat", "all"] = "per_beat"
        """per_beat: series i is drawn at beat i; all: every series in beat 1."""
        stops: list[XValue] = Field(default_factory=list)
        """The lines are drawn stop by stop, all of them together, on axes that fit all the data: step 1 up to the first x, the next up to the second, then the rest. Numbers, dates or names as in x, e.g. [4, 8]. Not with changes, forecast_from or reveal: all."""
        changes: list[dict[TextRef, list[UnchangedFloat]] | list[UnchangedFloat]] = Field(default_factory=list)
        """Values the lines change to, one entry per change: {series name: [values]} (series left out keep theirs) or, with one series, just [values]; change N plays in its own step after the series are drawn, or on a word with {reveal: changeN, at: '@word'}."""
        rescale: bool = True
        """At a change the y axis rescales when the new values leave it or span less than half of it (y_min / y_max stay fixed); false: one y axis covering every change."""
        reference_lines: list[ReferenceLine] = Field(default_factory=list, max_length=3)
        """Up to 3 dashed lines at fixed values (a target, a limit), e.g. {value: 50, label: target}: each is labelled with its name and value, and the y axis covers it."""
        events: list[Event] = Field(default_factory=list, max_length=4)
        """Up to 4 dashed vertical lines at one x each, e.g. {at: 2020, label: launch}, labelled above the plot: at is a number or a date within the x axis, or one of the category names."""
        periods: list[Period] = Field(default_factory=list, max_length=3)
        """Up to 3 shaded spans of the x axis, e.g. {from: 2020, to: 2022, label: pandemic}, labelled above the plot; each event and period appears in a step of its own after the series."""
        forecast_from: XValue | None = None
        """The x where the forecast begins: from there on the lines are dashed. Not with changes."""
        forecast_label: TranslatableStr = Field("Forecast", min_length=1)
        """What stands above the forecast."""
        annotate: bool = True
        """Label the end of each line with its name and value."""
        dots: bool | None = None
        """Markers at the data points; default: when there are at most 12 points."""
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
        """Size of tick labels, axis labels, end labels and the legend (never below the readable minimum)."""

        @field_validator("x", mode="before")
        @classmethod
        def _date_texts(cls, x: Any) -> Any:
            """``x`` with the dates YAML reads as text again, and the years beside a date too; a number YAML changed is refused."""
            if not isinstance(x, list):
                return x
            values = []
            for i, v in enumerate(x):
                refuse_changed_number(v, f"x[{i}]")
                try:
                    values.append(date_as_text(v))
                except ValueError as exc:
                    raise ValueError(f"x[{i}]: {exc}") from None
            if any(isinstance(v, str) and "-" in v and is_date_text(v) for v in values):
                for i, v in enumerate(values):
                    if isinstance(v, int) and 1000 <= v <= 9999:
                        values[i] = str(v)
            return values

        @field_validator("value_format", "x_format")
        @classmethod
        def _format(cls, v: str | None) -> str | None:
            return None if v is None else check_format(v)

        @model_validator(mode="after")
        def _consistent(self) -> SceneParams:
            if "" in self.x:
                raise ValueError(f"x[{self.x.index('')}] is empty; every x needs a text")
            series = self.series_list()
            for s in series:
                if len(s.values) != len(self.x):
                    raise ValueError(f"series {s.name!r} has {len(s.values)} values but x has {len(self.x)}")
                if not _known(s.values):
                    raise ValueError(f"series {s.name!r} has no values (all null)")
                if self.changes and None in s.values:
                    raise ValueError(f"changes cannot be used with missing values (null) in series {s.name!r}")
            names = [s.name for s in series]
            if "" in names:
                raise ValueError(f"series: number {names.index('') + 1} has an empty name")
            for name in names:
                if names.count(name) > 1:
                    raise ValueError(f"two series are named {name!r}; give each its own name")
            for k, change in enumerate(self.changes):
                if isinstance(change, list):
                    if len(series) > 1:
                        raise ValueError(f"changes[{k}] is a list of values, but the chart has {len(series)} series: write {{name: [values]}}, e.g. {{{names[0]}: [...]}}")
                    change = {names[0]: change}
                if not change:
                    raise ValueError(f"changes[{k}] is empty: give the new values of at least one series")
                for name, values in change.items():
                    if name not in names:
                        raise ValueError(f"changes[{k}]: {name!r} is not a series (series: {', '.join(names)})")
                    if len(values) != len(self.x):
                        raise ValueError(f"changes[{k}].{name} has {len(values)} values but x has {len(self.x)}")
            numeric = [v for v in self.x if not isinstance(v, str)]
            if numeric and any(b <= a for a, b in zip(numeric, numeric[1:])):
                raise ValueError("numeric x values must be strictly increasing")
            self.date_positions()  # refuses dates that do not exist or do not increase
            if self.y_min is not None and self.y_max is not None and self.y_max <= self.y_min:
                raise ValueError("y_max must be greater than y_min")
            for s in series:
                self._check_in_axis(f"series {s.name!r}", s.values)
            for k, change in enumerate(self.changes):
                for name, values in ({names[0]: change} if isinstance(change, list) else change).items():
                    self._check_in_axis(f"changes[{k}].{name}", values)
            check_labels("reference_lines", self.reference_lines)
            for i, line in enumerate(self.reference_lines):
                if self.y_min is not None and line.value < self.y_min:
                    raise ValueError(f"reference_lines[{i}]: {line.value:g} is below y_min ({self.y_min:g}); lower y_min or leave it out")
                if self.y_max is not None and line.value > self.y_max:
                    raise ValueError(f"reference_lines[{i}]: {line.value:g} is above y_max ({self.y_max:g}); raise y_max or leave it out")
            self._check_marks()
            self._check_stops()
            return self

        def _check_stops(self) -> None:
            """Refuse stops that do not go on along the x axis and params they do not go with."""
            if not self.stops:
                return
            if self.changes:
                raise ValueError("stops cannot be used with changes")
            if self.forecast_from is not None:
                raise ValueError("stops cannot be used with forecast_from")
            if self.reveal == "all":
                raise ValueError("stops cannot be used with reveal: all (stops draw every series together already; leave reveal out)")
            texts = [stop if isinstance(stop, str) else _number_text(stop) for stop in self.stops]
            before = self.x_positions()[0]
            for i, stop in enumerate(self.stops):
                position = self.position_of(stop, f"stops[{i}]")
                if position <= before:
                    if i == 0:
                        raise ValueError(f"stops[0]: {texts[0]} is the first x, so nothing would be drawn; start after it")
                    raise ValueError(f"stops[{i}]: {texts[i]} must come after the stop before it ({texts[i - 1]})")
                before = position

        def stop_positions(self) -> list[float]:
            """Up to where on the x axis each step draws the lines: the ``stops``, then the last x
            (once); empty without ``stops``."""
            stops = [self.position_of(stop) for stop in self.stops]
            end = self.x_positions()[-1]
            return stops if not stops or stops[-1] == end else [*stops, end]

        def _check_marks(self) -> None:
            """Refuse events, periods and a forecast that have no place on the x axis."""
            check_labels("events", self.events)
            check_labels("periods", self.periods)
            for i, event in enumerate(self.events):
                self.position_of(event.at, f"events[{i}].at")
            for i, period in enumerate(self.periods):
                if self.position_of(period.from_, f"periods[{i}].from") >= self.position_of(period.to, f"periods[{i}].to"):
                    raise ValueError(f"periods[{i}]: from must come before to")
            if self.forecast_from is None:
                return
            if not self.forecast_label.strip():
                raise ValueError("forecast_label is empty")
            if self.changes:
                raise ValueError("forecast_from cannot be used with changes")
            start = self.position_of(self.forecast_from, "forecast_from")
            places = [x for s in self.series_list() for x, v in zip(self.x_positions(), s.values) if v is not None]
            if not min(places) < start < max(places):
                raise ValueError("forecast_from must leave values of the series on both sides: before it (solid) and after it (dashed)")

        def position_of(self, value: float | str, where: str = "x value") -> float:
            """Where ``value`` lies on the x axis, as :meth:`x_positions` counts: any number on an axis
            of numbers, any date on one of dates, else exactly one of the ``x`` texts. A
            ``ValueError`` about ``where`` when it has no place there."""
            text = value if isinstance(value, str) else _number_text(value)
            xs = self.x_positions()
            position: float | None
            if not isinstance(self.x[0], str):
                try:
                    position = float(value)
                except ValueError:
                    advice = f"write every x as a date too, a year in quotes ('{_number_text(self.x[0])}')" if is_date_text(text) else "write a number"
                    raise ValueError(f"{where}: {text!r} cannot be placed on an x axis of numbers; {advice}") from None
            elif self.date_positions() is not None:
                position = date_position(text) if is_date_text(text) else None
                if position is None:
                    raise ValueError(f"{where}: {text!r} is not a date that exists (YYYY, YYYY-MM or YYYY-MM-DD)")
            else:
                if self.x.count(text) > 1:
                    raise ValueError(f"{where}: {text!r} stands {self.x.count(text)} times in x; give each x its own text")
                if text not in self.x:
                    raise ValueError(f"{where}: {text!r} is not one of the x values ({', '.join(map(str, self.x))})")
                position = float(self.x.index(text))
            if not xs[0] <= position <= xs[-1]:
                ends = [v if isinstance(v, str) else _number_text(v) for v in (self.x[0], self.x[-1])]
                raise ValueError(f"{where}: {text} is outside the x axis ({ends[0]} to {ends[1]})")
            return position

        def marks_in_order(self) -> list[str]:
            """``period<N>`` and ``event<N>`` in the order of the x axis (a period at its start)."""
            places = [(self.position_of(period.from_), f"period{i}") for i, period in enumerate(self.periods, start=1)]
            places += [(self.position_of(event.at), f"event{i}") for i, event in enumerate(self.events, start=1)]
            return [name for _, name in sorted(places, key=lambda place: place[0])]

        def _check_in_axis(self, where: str, values: Sequence[float | None]) -> None:
            """Refuse a value past ``y_min`` / ``y_max`` (by more than float noise): it would be
            drawn outside the plot."""
            noise = 1e-9 * max((abs(v) for v in values if v is not None), default=0.0)
            for n, v in enumerate(values, start=1):
                if v is None:
                    continue
                if self.y_min is not None and v < self.y_min - noise:
                    raise ValueError(f"{where} value {n} ({v:.15g}) is below y_min ({self.y_min:.15g}); lower y_min or leave it out")
                if self.y_max is not None and v > self.y_max + noise:
                    raise ValueError(f"{where} value {n} ({v:.15g}) is above y_max ({self.y_max:.15g}); raise y_max or leave it out")

        def date_positions(self) -> list[float] | None:
            """Where the x values lie in time (in years) when all are dates, else ``None``; also
            ``None`` with ``x_spacing: even``."""
            if self.x_spacing == "even" or not all(isinstance(v, str) and is_date_text(v) for v in self.x):
                return None
            return increasing_date_positions([str(v) for v in self.x], "x", "set x_spacing: even")

        def x_positions(self) -> list[float]:
            """Where the x values lie on the x axis: numbers at their values, dates in time,
            categories at 0, 1, 2..."""
            dates = self.date_positions()
            if dates is not None:
                return dates
            return [float(i if isinstance(v, str) else v) for i, v in enumerate(self.x)]

        def states(self) -> list[list[list[float | None]]]:
            """Every state's values, per series: the series', then each change's (a series a
            change leaves out keeps its values)."""
            series = self.series_list()
            states = [[list(s.values) for s in series]]
            for change in self.changes:
                given = {series[0].name: change} if isinstance(change, list) else change
                states.append([list(given.get(s.name, before)) for s, before in zip(series, states[-1])])
            return states

        def shows_dots(self) -> bool:
            """Whether the data points have markers."""
            return self.dots if self.dots is not None else len(self.x) <= 12

        def label_values(self) -> list[list[float]]:
            """What every series' end label says in each state, or at each stop: its last value (a
            series that begins after a stop: what the label will say first)."""
            if not self.stops:
                return [[_known(values)[-1] for values in state] for state in self.states()]
            columns = []
            for s in self.series_list():
                points = np.array([[x, math.nan if v is None else v, 0.0] for x, v in zip(self.x_positions(), s.values)])
                paths = [path_until(points, _runs(s.values), stop, self.shows_dots()) for stop in self.stop_positions()]
                said = [s.values[last_reached(points, path)] for path in paths if path]
                columns.append([said[0]] * (len(paths) - len(said)) + said)
            return [list(row) for row in zip(*columns)]

        def label_format(self) -> str:
            """The format of the end labels (``value_format``, else honest about every value they say)."""
            values = [v for state in self.states() for line in state for v in _known(line)]
            return self.value_format or honest_format([v for row in self.label_values() for v in row], values)

        def series_list(self) -> list[Series]:
            """The series as a list of :class:`Series` (a mapping becomes one per key)."""
            if isinstance(self.series, dict):
                return [Series(name=k, values=v) for k, v in self.series.items()]
            return list(self.series)

    @staticmethod
    def _term_color(name: str) -> str | None:
        """The colour of the video's term that is the series' whole name (one colour per
        concept), else ``None``: ``training loss`` and ``test loss`` keep their own colours."""
        text = name.strip()
        spans = term_spans(text, active_terms())
        return spans[0][2].color if len(spans) == 1 and spans[0][:2] == (0, len(text)) else None

    def construct(self) -> None:
        p = self.params
        series = p.series_list()
        stops, show_dots = p.stop_positions(), p.shows_dots()
        states = p.states() * max(1, len(stops))   # at every stop the same values, with end labels of its own
        colors = [self.theme.color(s.color) if s.color else self._term_color(s.name) or self.theme.palette_color(i) for i, s in enumerate(series)]
        fmt = p.label_format()
        body = self.safe_area
        frame = VGroup()
        title = None
        if p.title:
            title = chart_title(p.title, size=p.title_size, color=p.title_color, area=self.safe_area)
            frame.add(title)
            body = body.below(title, gap=0.45)
        if p.caption:
            cap = chart_caption(p.caption, body, size=p.caption_size, color=p.caption_color)
            frame.add(cap)
            body = body.above(cap, gap=0.3)
        size = chart_label_size(p.label_size)
        self._colors, self._fmt, self._label_size = colors, fmt, size

        # end-of-line annotations, for every state (measured first: they decide the right
        # margin). When "name value" labels would take more than a third of the width, the
        # names move to a legend and the line ends show only the values.
        said = p.label_values()
        if stops:  # last, for measuring and as the labels drawn: the longest text each will ever say on its way
            said.append([max(_known(s.values), key=lambda v: len(format_value(v, fmt).replace(" ", ""))) for s in series])
        self._named = p.annotate
        show_legend = not p.annotate and len(series) > 1
        state_notes = [self._notes_for(values) for values in said]
        if p.annotate and max(n.width for notes in state_notes for n in notes) > body.width * 0.34:
            self._named, show_legend = False, True
            state_notes = [self._notes_for(values) for values in said]
        reference_values = [line.value for line in p.reference_lines]
        labels = [reference_label(line, p.value_format, p.unit, size, body.width * LINE_LABEL_SHARE, "left") for line in p.reference_lines]
        note_w = max((n.width for notes in [*state_notes, labels] for n in notes), default=0.0)

        xs = p.x_positions()
        x_axis = ChartAxis(xs[0], xs[-1], tuple(xs), tuple(self.x_texts(p, active_number_marks())), title=p.x_label, uneven=p.date_positions() is not None)
        right = note_w + 0.25 if p.annotate or labels else 0.1

        def y_axis(values: list[float]) -> ChartAxis:
            return value_axis(values, lo=p.y_min, hi=p.y_max, max_ticks=5 if self.is_portrait else 6, fmt=p.value_format, unit=p.unit, title=p.y_label)

        y_axes = state_axes([[v for values in state for v in _known(values)] + reference_values for state in states], y_axis, p.rescale)
        distinct = list({id(a): a for a in y_axes}.values())
        # axes that replace each other share one plot: room for the widest tick labels of all
        tick_width = max(self.text(t, size=size).width for a in distinct for t in a.labels) if len(distinct) > 1 else 0.0

        runs = [_runs(s.values) for s in series]  # with changes no value is missing: the same in every state

        def frame_points(ax: ChartAxes, state: list[list[float | None]]) -> list[np.ndarray]:
            """Every series' points (a missing value: a nan row)."""
            return [np.array([ax.point(xv, math.nan if yv is None else yv) for xv, yv in zip(xs, values)]) for values in state]

        def line_paths(points: list[np.ndarray]) -> list[np.ndarray]:
            """Points along every series' line (without its gaps)."""
            return [np.vstack([sample_path(pts[run]) for run in stretches]) for pts, stretches in zip(points, runs)]

        def reference_paths(ax: ChartAxes) -> list[np.ndarray]:
            """Points along every reference line."""
            return [sample_path([np.array([x, ax.y_pos(v), 0.0]) for x in (ax.plot.x0, ax.plot.x1)]) for v in reference_values]

        def event_paths(ax: ChartAxes) -> list[np.ndarray]:
            """Points along every event's line."""
            return [sample_path([np.array([x, y, 0.0]) for y in (ax.plot.y0, ax.plot.y1)]) for x in events_x]

        def layout(labels_height: float = 0.0, legend_height: float = 0.0) -> list[ChartAxes]:
            """The axes of every state, from the top: room for a legend, the y title, room for the
            labels of the marks (no event's line crosses the other two), the plot."""
            built = {id(a): chart_axes(body, x_axis, a, size=size, right=right, top=labels_height + legend_height, tick_width=tick_width) for a in distinct}
            for ax in built.values():
                if ax.y_title is not None:
                    ax.y_title.shift(UP * labels_height)
            return [built[id(a)] for a in y_axes]

        every_axes = layout()
        events_x = [every_axes[0].x_pos(p.position_of(event.at)) for event in p.events]
        periods_x = [[every_axes[0].x_pos(p.position_of(x)) for x in (period.from_, period.to)] for period in p.periods]
        forecast_x = None if p.forecast_from is None else every_axes[0].x_pos(p.position_of(p.forecast_from))
        mark_labels, labels_height = self._mark_labels(every_axes[0].plot, events_x, periods_x, forecast_x, body)
        if mark_labels:
            every_axes = layout(labels_height)
        legend = None
        if show_legend:
            lines_at = [path for ax, state in zip(every_axes, states) for path in line_paths(frame_points(ax, state)) + reference_paths(ax) + event_paths(ax)]
            legend, spot = auto_legend([(s.name, c, "line") for s, c in zip(series, colors)], every_axes[0].plot, np.vstack(lines_at), body.width, size=size)
            if spot is None:  # every corner has data: above the plot
                every_axes = layout(labels_height, legend.height + 0.3)
                spot = np.array([body.center[0], body.y1 - legend.height / 2, 0.0])
            frame.add(legend.move_to(spot))
        axes = every_axes[0]
        grid = axes.group
        plot = axes.plot
        for label in mark_labels:
            label.shift(UP * (plot.y1 + PLOT_GAP))
        forecast_label = mark_labels[-1] if forecast_x is not None else None
        self._xs, self._plot, self._grid = xs, plot, grid
        self._state_axes, self._axes_now = every_axes, axes
        # per state: every series' frame points, and where each end label and each reference
        # line's label stands (its left, its y)
        self._points = [frame_points(ax, state) for ax, state in zip(every_axes, states)]
        self._spots, self._reference_spots = [], []
        # how far the lines are drawn at each stop, and where each then ends (None: it has not begun)
        self._runs, self._stops = runs, [axes.x_pos(x) for x in stops]
        self._tips: list[list[np.ndarray | None]] = []
        state_labels = [[label.copy() for label in labels] for _ in states]
        for k, (ax, notes, tags) in enumerate(zip(every_axes, state_notes, state_labels)):
            drawn_to = [path_until(pts, stretches, self._stops[k] if stops else math.inf, show_dots) for pts, stretches in zip(self._points[k], runs)]
            self._tips.append([path[-1][-1] if path else None for path in drawn_to])
            ended = [(note, tip) for note, tip in zip(notes, self._tips[k]) if tip is not None]
            ended += [(tag, np.array([plot.x1, ax.y_pos(v), 0.0])) for tag, v in zip(tags, reference_values)]
            paths = [np.vstack([sample_path(stretch) for stretch in path]) for path in drawn_to if path]
            self._place_notes([note for note, _ in ended], [end for _, end in ended], plot, paths + reference_paths(ax) + event_paths(ax), legend, bool(tags))
            spots = [np.array([n.get_left()[0], n.get_center()[1]]) for n in [*notes, *tags]]
            self._spots.append(spots[: len(notes)])
            self._reference_spots.append(spots[len(notes) :])

        lines, ahead, marks = [], [], []   # ahead: the dashed part of each line from the forecast on, with its markers
        for points, c, stretches in zip(self._points[0], colors, runs):
            line, dashes = VMobject(stroke_color=c, stroke_width=4), VMobject(stroke_color=c, stroke_width=4)
            for run in stretches:
                before, after = (points[run], points[:0]) if forecast_x is None else split_path(points[run], forecast_x)
                if len(before):
                    line.append_points(VMobject().set_points_as_corners(before).points)
                add_dashes(dashes, after)
            alone = {run.start for run in stretches if run.stop - run.start == 1}  # no line shows these values
            # without dots, a point target is a dot of its own that appears when acted on
            marks.append([None if np.isnan(q).any() else Dot(q, radius=0.05 if show_dots else 0.08, color=c) for q in points])
            shown = [dot for j, dot in enumerate(marks[-1]) if dot is not None and (show_dots or j in alone)]
            later = [dot for dot in shown if forecast_x is not None and dot.get_x() > forecast_x + 1e-6]
            lines.append(VGroup(line, VGroup(*[dot for dot in shown if dot not in later])))
            ahead.append(VGroup(dashes, VGroup(*later)))
        has_forecast = [bool(dashes.has_points() or len(later)) for dashes, later in ahead]
        notes = state_notes[-1] if stops else state_notes[0]
        self._marker_shapes = {id(dot): dot.points.copy() for line in lines for dot in line[1]} if stops else {}
        self._lines, self._marks, self._notes = lines, marks, notes
        self._now_points = [pts.copy() for pts in self._points[0]]
        self._now_values = [np.array(values, dtype=float) for values in states[0]]
        self._now_spots = [spot.copy() for spot in self._spots[0]] if notes else []
        self._cursors: dict[int, _Cursor] = {}

        forecast_waits = forecast_x is not None and waits_for_reveal(self, ["forecast"])

        def draw(i: int) -> Animation:
            """Series i's line, markers and end label; what lies in a forecast still to be revealed
            comes with it (:func:`draw_forecast`), the name in the end label at once."""
            if not has_forecast[i]:
                return draw_parts([lines[i]], notes[i] if notes else None)
            if forecast_waits and not self.on_screen_parts(forecast_label):
                return draw_parts([lines[i]], notes[i][0] if notes and self._named else None)
            return draw_parts([lines[i], ahead[i]], notes[i] if notes else None)

        def draw_forecast() -> list[Animation]:
            drawn_now = [i for i in range(len(series)) if has_forecast[i] and self.is_shown(drawn[i])]
            return [FadeIn(forecast_label)] + [draw_parts([ahead[i]], (notes[i][1] if self._named else notes[i]) if notes else None) for i in drawn_now]

        def draw_parts(pieces: list[VGroup], note: Mobject | None) -> Animation:
            """The lines of ``pieces`` (line, markers) one after the other, their markers, then ``note``."""
            widths = [piece[0].width for piece in pieces]
            ends = [sum(widths[:k]) / (sum(widths) or 1.0) for k in range(len(pieces))] + [1.0]
            parts: list[Animation] = [AnimationGroup(*[Create(piece[0], rate_func=window(a, b, linear)) for piece, a, b in zip(pieces, ends, ends[1:])])]
            parts += [FadeIn(piece[1], lag_ratio=0.2) for piece in pieces if len(piece[1])]
            if note is not None:
                parts.append(FadeIn(note, shift=RIGHT * 0.15))
            return AnimationGroup(*parts, lag_ratio=0.45)

        def bring(i: int) -> list[Animation]:
            """Series i drawn; with ``stops`` every line, up to the first stop at which it has begun."""
            return self.go_to_state(next(k for k, tips in enumerate(self._tips) if tips[i] is not None)) if stops else [draw(i)]

        def intro() -> list[Animation]:
            anims = ([FadeIn(frame)] if len(frame) and not self.on_screen_parts(frame) else []) + ([FadeIn(grid)] if not self.on_screen_parts(grid) else [])
            for line in self._reference_lines:
                if not waits_for_reveal(self, line.names) and not self.is_shown(line):
                    anims += draw_reference_line(line)
            if forecast_label is not None and not forecast_waits and not self.on_screen_parts(forecast_label):
                anims.append(FadeIn(forecast_label))
            return anims

        def draw_reference_line(line: Target) -> list[Animation]:
            dashes, label = line.mobject
            return [Create(dashes), FadeIn(label)]

        self._reference_lines: list[Target] = []
        chart = self.target("axes", grid, entrance=intro)
        if title is not None:
            self.target("title", title, entrance=intro)
        names = label_names("line", p.reference_lines)
        for i, (spec, label) in enumerate(zip(p.reference_lines, state_labels[0])):
            y = axes.y_pos(spec.value)
            dashes = DashedLine([plot.x0, y, 0], [plot.x1, y, 0], dash_length=0.12, stroke_width=3, color=self.theme.color(spec.color))
            self._reference_lines.append(self.target(names[2 * i : 2 * i + 2], VGroup(dashes, label), entrance=lambda i=i: self.entrance(chart) + draw_reference_line(self._reference_lines[i])))
        drawn = []
        x_names = self.point_texts(p)
        self._series_of: dict[int, int] = {}
        for i, s in enumerate(series):
            group = VGroup(lines[i], *([ahead[i]] if has_forecast[i] else []), *([notes[i]] if notes else []))
            drawn.append(self.target([f"series{i + 1}", f"series:{s.name}"], group, entrance=lambda i=i: self.entrance(chart) + bring(i)))
            self._series_of[id(drawn[-1])] = i
            for j, x in enumerate(x_names):
                dot = marks[i][j]
                if dot is None:
                    continue
                if stops:
                    appear = lambda i=i, j=j, dot=dot: self._bring_point(chart, i, j, dot)
                elif dot in ahead[i][1].submobjects:
                    appear = lambda i=i: self.entrance(drawn[i]) or self.entrance("forecast")
                else:
                    appear = (lambda i=i: self.entrance(drawn[i])) if dot in lines[i][1].submobjects else (lambda i=i, dot=dot: self.entrance(drawn[i]) + [FadeIn(dot, scale=0.5)])
                self.target(f"point:{s.name}@{x}", dot, entrance=appear)
        self._drawn = drawn
        if forecast_label is not None:
            self.target("forecast", VGroup(forecast_label, *[ahead[i] for i in range(len(series)) if has_forecast[i]]), entrance=lambda: self.entrance(chart) + draw_forecast())
        self._mark_targets(plot, events_x, periods_x, mark_labels, chart)
        self.setup_changes(len(p.changes), VGroup(grid, *[d.mobject for d in drawn]))
        if stops:
            self._state = -1   # the stop the lines are drawn up to: none yet

        def series_steps(indices: list[int]) -> list[Animation]:  # entrance(): never drawn twice
            hidden = [i for i in indices if not self.is_shown(drawn[i])]
            anims = [draw(i) for i in hidden]
            if len(anims) > 1:
                anims = [LaggedStart(*anims, lag_ratio=0.2)]
            return self.entrance(chart) + anims

        if stops:
            steps: list = [lambda k=k: self.entrance(chart) + self.go_to_state(k) for k in range(len(stops))]
        elif p.reveal == "all":
            steps = [lambda: series_steps(list(range(len(series))))]
        else:
            steps = [(lambda i=i: series_steps([i])) for i in range(len(series))]
        steps += [(lambda name=name: self._mark_step(name)) for name in p.marks_in_order()]
        self.reveal(steps + self.change_steps(), fraction=0.8, cap=2.5)
        self.finish()

    def _mark_labels(self, plot: Region, events_x: list[float], periods_x: list[list[float]], forecast_x: float | None, body: Region) -> tuple[list[Mobject], float]:
        """The labels of the events, the periods and the forecast in rows on y = 0, at the largest
        size at which they fit, and the room above the plot they take (0 without any)."""
        p = self.params
        spans = [SpanLabel(event.label, x, x, event.color, has_line=True) for event, x in zip(p.events, events_x)]
        spans += [SpanLabel(period.label, *ends, period.color) for period, ends in zip(p.periods, periods_x)]
        if forecast_x is not None:
            spans.append(SpanLabel(p.forecast_label, forecast_x, plot.x1, "dim"))
        if not spans:
            return [], 0.0
        size = self._label_size
        while (rows := label_rows(spans, body.x0, body.x1, size, body.height * MARK_LABELS_SHARE)) is None:
            size *= 0.9
            if size < 2:
                raise VidgenError(f"scene '{self.spec.id}': the labels above the chart (events, periods, forecast) do not fit; shorten them or mark fewer places")
        if size < min(self._label_size, readable_size()) * 0.999:
            log.warning("scene '%s': the labels above the chart (events, periods, forecast) do not fit at the readable size; shorten them or mark fewer places", self.spec.id)
        labels, height = rows
        return labels, height + PLOT_GAP

    def _mark_targets(self, plot: Region, events_x: list[float], periods_x: list[list[float]], labels: list[Mobject], chart: Target) -> None:
        """Draw the periods behind the grid and the events' lines behind the series, and register
        them as targets with their ``labels`` (the events', then the periods')."""
        p = self.params
        names = label_names("event", p.events) + label_names("period", p.periods)
        lines = [
            DashedLine([x, plot.y0, 0], [x, label.get_bottom()[1] - 0.06, 0], dash_length=0.1, stroke_width=2.5, color=self.theme.color(event.color)).set_z_index(-1)
            for event, x, label in zip(p.events, events_x, labels)
        ]
        bands = [
            Rectangle(width=end - start, height=plot.height, stroke_width=0, fill_color=self.theme.color(period.color), fill_opacity=0.18).move_to([(start + end) / 2, plot.center[1], 0]).set_z_index(-2)
            for period, (start, end) in zip(p.periods, periods_x)
        ]
        for i, (shape, label) in enumerate(zip([*lines, *bands], labels)):
            draw = Create if i < len(lines) else FadeIn
            self.target(names[2 * i : 2 * i + 2], VGroup(shape, label), entrance=lambda draw=draw, shape=shape, label=label: self.entrance(chart) + [draw(shape), FadeIn(label)])

    def _mark_step(self, name: str) -> list[Animation]:
        """The step of an event or a period (empty when a ``reveal`` action brings it in)."""
        target = self.find_targets(name)[0]
        return [] if waits_for_reveal(self, target.names) else self.entrance(target)

    def _notes_for(self, values: list[float]) -> list[Mobject]:
        """The end labels that say every series' entry of ``values``: ``name value``, or (names in
        a legend) the value in the series' colour; none without ``annotate``."""
        if not self.params.annotate:
            return []
        size = self._label_size
        series = self.params.series_list()
        if self._named:
            return [VGroup(self.text(s.name, size=size, color=c), self._value_text(value, "text")).arrange(RIGHT, buff=0.15) for s, c, value in zip(series, self._colors, values)]
        return [self._value_text(value, c) for c, value in zip(self._colors, values)]

    def _value_text(self, value: float, color: str) -> Text:
        """A bold value label of the end of a line."""
        return self.text(format_value(value, self._fmt, self.params.unit), size=self._label_size, color=color, weight=BOLD)

    def _value_part(self, note: Mobject) -> Text:
        """The value in an end label (beside the name, or alone)."""
        return note[1] if self._named else note

    def _set_note(self, i: int, value: float, spot: np.ndarray) -> None:
        """Series ``i``'s end label saying ``value``, its left end and middle at ``spot``."""
        note = self._notes[i]
        text = self._value_part(note)
        new = self._value_text(value, "text" if self._named else self._colors[i])
        if new.original_text != text.original_text:
            if self._stops:  # only the shapes (there are enough glyphs): the colours of a dim or a highlight stay
                for glyph, shape in zip_longest(text, new):
                    glyph.set_points(np.repeat(new[0].points[:1], 4, axis=0) if shape is None else shape.points)
            else:
                text.become(keep_opacity(new, text))
            text.original_text = new.original_text  # become() keeps the old string (layout dump)
            if self._named:
                note.arrange(RIGHT, buff=0.15)
        note.shift([spot[0] - note.get_left()[0], spot[1] - note.get_center()[1], 0])

    def _set_series(self, i: int, points: np.ndarray, values: np.ndarray, spot: np.ndarray | None) -> None:
        """Series ``i`` drawn through ``points`` (frame), its end label saying the last of
        ``values`` with its left end and middle at ``spot``; a cursor on it follows."""
        self._now_points[i], self._now_values[i] = points, values
        self._lines[i][0].set_points_as_corners(points)
        for dot, q in zip(self._marks[i], points):
            dot.move_to(q)
        if self._notes and spot is not None:
            self._now_spots[i] = spot
            self._set_note(i, float(values[-1]), spot)
        cursor = self._cursors.get(i)
        if cursor is not None:
            cursor.place(cursor.x)

    def play_change(self, old: int, new: int) -> list[Animation]:
        """Every line morphs to state ``new``'s values, its end label counting and sliding, a
        cursor on it riding along; the y axis rescales first if state ``new`` has another one.
        Series not on screen yet take their new shape at once. With ``stops`` the lines grow."""
        if self._stops:
            return self._grow(old, new)
        values = self.params.states()[new]
        anims: list[Animation] = []
        for i in range(len(self._lines)):
            p0, p1 = self._now_points[i].copy(), self._points[new][i]
            v0, v1 = self._now_values[i].copy(), np.array(values[i], dtype=float)
            s0 = self._now_spots[i].copy() if self._notes else None
            s1 = self._spots[new][i] if self._notes else None
            if not self.is_shown(self._drawn[i]):
                self._set_series(i, p1, v1, s1)
                continue

            def move(m: Mobject, a: float, i: int = i, p0: Any = p0, p1: Any = p1, v0: Any = v0, v1: Any = v1, s0: Any = s0, s1: Any = s1) -> None:
                self._set_series(i, lerp(p0, p1, a), lerp(v0, v1, a), None if s0 is None else lerp(s0, s1, a))

            anims.append(UpdateFromAlphaFunc(self._lines[i][0], move))
            riders = [*self._marks[i], *([self._notes[i]] if self._notes else [])]
            riders += [self._cursors[i].driver] if i in self._cursors else []
            anims += [Moved(m) for m in riders if self.on_screen_parts(m)]
        goal = self._state_axes[new]
        anims += self._move_reference_lines(goal, self._reference_spots[new])
        if goal is not self._axes_now:
            anims = self._rescale(self._axes_now, goal, anims)
        return anims

    def _grow(self, old: int, new: int) -> list[Animation]:
        """Every line that has begun by stop ``new`` grows on to it from stop ``old`` (-1: from the
        first x), all at the same x at every moment. An end label rides at its line's end and goes
        over to its place at the stop; the label of a line that has just begun fades in there."""
        start, goal = self._plot.x0 if old < 0 else self._stops[old], self._stops[new]
        begun = [i for i, tip in enumerate(self._tips[new]) if tip is not None]
        fresh = [i for i in begun if old < 0 or self._tips[old][i] is None]
        pace = window(0.0, LABEL_FADE if fresh and self._notes else 1.0, linear)
        fade = window(LABEL_FADE, 1.0, linear)

        def offset(k: int, i: int) -> np.ndarray:
            return self._spots[k][i] - self._tips[k][i][:2]

        def grow(_: Mobject, a: float, i: int) -> None:
            x = goal if a >= 1 else lerp(start, goal, pace(a))
            if i in fresh:
                self._draw_until(i, x, offset(new, i) if self._notes else None)
                if self._notes:
                    self._notes[i].set_fill(opacity=fade(a))
            else:
                self._draw_until(i, x, lerp(offset(old, i), offset(new, i), pace(a)) if self._notes else None)

        anims: list[Animation] = [UpdateFromAlphaFunc(self._lines[i][0], lambda m, a, i=i: grow(m, a, i), rate_func=linear) for i in begun]
        anims += [Moved(self._lines[i][1]) for i in begun if len(self._lines[i][1])]
        anims += [Moved(self._notes[i]) for i in begun if self._notes]
        return anims + self._move_reference_lines(self._axes_now, self._reference_spots[new])

    def _draw_until(self, i: int, x: float, offset: np.ndarray | None) -> None:
        """Series ``i`` drawn up to the frame ``x``: its line, its markers and its end label, which
        says the last value reached, ``offset`` away from the line's end. The markers further on
        are on screen as mere points at the line's end, so that a ``dim`` holds and undoes on them too."""
        line = self._lines[i][0]
        points = self._points[0][i]
        path = path_until(points, self._runs[i], x, self.params.shows_dots())
        line.clear_points()
        for stretch in path:
            line.append_points(VMobject().set_points_as_corners(stretch).points)
        tip = path[-1][-1] if path else points[self._runs[i][0].start]
        for dot, point in zip(self._marks[i], points):
            shape = self._marker_shapes.get(id(dot))
            if shape is None:
                continue
            if point[0] <= x:
                dot.set_points(shape)
                self._unreached -= {id(dot)}
            else:
                dot.set_points(np.tile(tip, (len(shape), 1)))
                self._unreached |= {id(dot)}
        if path and offset is not None:
            self._set_note(i, float(self._now_values[i][last_reached(points, path)]), tip[:2] + offset)

    def _bring_point(self, chart: Target, i: int, j: int, dot: Mobject) -> list[Animation]:
        """With ``stops``: the lines up to the stop that holds point ``j`` of series ``i``, and its
        ``dot`` when the line has no markers."""
        growth = self.go_to_state(next(k for k, x in enumerate(self._stops) if x >= self._points[0][i][j][0]))
        appear = [] if id(dot) in self._marker_shapes else [FadeIn(dot, scale=0.5, rate_func=window(LABEL_FADE if growth else 0.0, 1.0))]
        return self.entrance(chart) + growth + appear

    def on_screen_parts(self, target: Target | Mobject) -> list[Mobject]:
        """As for every scene, without the markers the line has not reached (``stops``)."""
        return [m for m in super().on_screen_parts(target) if id(m) not in self._unreached]

    def _move_reference_lines(self, goal: ChartAxes, spots: list[np.ndarray]) -> list[Animation]:
        """Every reference line moves to its value on the axes ``goal``, its label to its entry
        of ``spots``; a line not on screen yet does so at once."""
        anims: list[Animation] = []
        for line, spec, spot in zip(self._reference_lines, self.params.reference_lines, spots):
            dashes, label = line.mobject
            start = np.array([dashes.get_y(), label.get_y()])
            end = np.array([goal.y_pos(spec.value), spot[1]])
            if np.allclose(start, end):
                continue

            def move(m: Mobject, a: float, dashes: Mobject = dashes, label: Mobject = label, start: Any = start, end: Any = end) -> None:
                y, label_y = lerp(start, end, a)
                dashes.set_y(y)
                label.set_y(label_y)

            if self.is_shown(line):
                anims.append(UpdateFromAlphaFunc(line.mobject, move))
            else:
                move(line.mobject, 1.0)
        return anims

    def _rescale(self, before: ChartAxes, after: ChartAxes, anims: list[Animation]) -> list[Animation]:
        """``anims`` with the y axis changing from ``before`` to ``after`` (one plot): each
        gridline and tick label slides to where its value lies on the new axis while it fades
        (in the first 60 % of the change), the new ones slide in from where theirs lay on the old
        one (in the last 60 %), so the two sets of ticks do not crowd each other."""
        plot = before.plot
        drop = [before.grid, *before.y_labels]
        add = [after.grid, *after.y_labels]
        self._axes_now = after
        if not self.on_screen_parts(self._grid):
            return swap_parts(self, self._grid, drop, add, anims)

        def moved(y: float, start: ChartAxes, goal: ChartAxes) -> float:
            value = start.y.lo + (y - plot.y0) / plot.height * (start.y.hi - start.y.lo)
            return min(max(goal.y_pos(value), plot.y0 - 0.3), plot.y1 + 0.3)

        out = [m.animate(rate_func=window(0.0, 0.6)).shift(UP * (moved(m.get_y(), before, after) - m.get_y())).set_opacity(0) for m in [*before.grid, *before.y_labels]]
        out += [FadeIn(m, shift=UP * (m.get_y() - moved(m.get_y(), after, before)), rate_func=window(0.4, 1.0)) for m in [*after.grid, *after.y_labels]]
        return swap_parts(self, self._grid, drop, add, out + anims)

    @staticmethod
    def _place_notes(notes: list[Mobject], ends: list[np.ndarray], plot: Region, lines: list[np.ndarray], legend: Mobject | None, with_reference_lines: bool = False) -> None:
        """Put each note right of its line end, the notes of lines ending at the same x stacked
        apart. A note of a line that ends before the last x goes above or below the line end
        instead, or left of that, when it then covers no other note or ``legend`` and
        less of the ``lines`` (points along each line). ``with_reference_lines``: some
        notes are labels of reference lines, which may be several text lines tall."""
        stacks: dict[float, list[int]] = {}
        for i in sorted(range(len(notes)), key=lambda i: ends[i][1]):
            stacks.setdefault(round(float(ends[i][0]), 6), []).append(i)
        gap: float | list[float] = max((n.height for n in notes), default=0.0) + NOTE_GAP
        low, high = plot.y0, plot.y1
        for stack in stacks.values():
            if with_reference_lines:  # labels of different heights; a tall one keeps off the title and the x ticks
                halves = [notes[i].height / 2 for i in stack]
                gap = [a + b + LINE_NOTE_GAP for a, b in zip(halves, halves[1:])]
                low, high = plot.y0 + max(0.0, halves[0] - 0.2), plot.y1 - max(0.0, halves[-1] - 0.2)
            for i, y in zip(stack, stacked([ends[i][1] for i in stack], gap, low, high)):
                notes[i].move_to([ends[i][0] + 0.2 + notes[i].width / 2, y, 0])

        def covered(note: Mobject) -> tuple[int, int]:
            box = _box(note, 0.04)
            on_lines = sum(int(np.sum((path[:, 0] > box[0]) & (path[:, 0] < box[2]) & (path[:, 1] > box[1]) & (path[:, 1] < box[3]))) for path in lines)
            others = [m for m in [*notes, legend] if m is not None and m is not note]
            return sum(_overlaps(box, _box(m)) for m in others), on_lines

        for note, (x, y, _) in zip(notes, ends):
            if x > plot.x1 - 1e-6:
                continue
            dx, dy = note.width / 2, 0.12 + note.height / 2
            spots = [np.array([x + side * dx, y + up * dy, 0.0]) for side in (1, -1) for up in (1, -1)]
            inside = [q for q in spots if q[0] - note.width / 2 >= plot.x0 and plot.y0 <= q[1] <= plot.y1]
            note.move_to(min([note.get_center(), *inside], key=lambda q: covered(note.move_to(q))))


def _box(mob: Mobject, pad: float = 0.0) -> tuple[float, float, float, float]:
    """A mobject's bounding box ``(x0, y0, x1, y1)`` grown by ``pad``."""
    return (mob.get_left()[0] - pad, mob.get_bottom()[1] - pad, mob.get_right()[0] + pad, mob.get_top()[1] + pad)


def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _cursor_format(value: float, fmt: str, given: Sequence[float]) -> str:
    """The format of a cursor's ``value`` on a line with the ``given`` values: a value between
    them that passes near zero reads ``0.0``, not a flickering power of ten, unless every given
    value is that small."""
    plain = str(fmt)
    all_tiny = not any(re.search("[1-9]", format_value(v, plain)) for v in given)
    return fmt if value in given or all_tiny else plain


def _cursor_pattern(fmt: str, given: Sequence[float]) -> str:
    """The automatic ``fmt`` of the end labels, or one with the decimals that show every ``given``
    value of the cursor's line as written."""
    if exact_decimals(given) is None:
        return fmt
    return max(fmt, honest_format(given), key=lambda pattern: int(pattern[4:-2]))


class _Cursor:
    """A dot on series ``i`` of a line chart with the line's value above it, which the ``trace``
    action sweeps along the line (its ``state`` is its x, see ``Params.x_positions``)."""

    def __init__(self, chart: LineChart, i: int) -> None:
        self.chart, self.i = chart, i
        self.given = [v for state in chart.params.states() for v in _known(state[i])]
        self.fmt = chart.params.value_format or _cursor_pattern(chart._fmt, self.given)
        self.dot = Dot(radius=0.1, color=chart._colors[i]).set_stroke(chart.theme.background, width=3).set_z_index(4)
        self.live = LiveLabel(chart, chart._label_size, 4)
        self.driver = VGroup(self.dot, self.live.group)
        self.x = chart._xs[0]
        self.place(self.x)

    @property
    def state(self) -> float:
        """Where it is (what ``trace`` moves)."""
        return self.x

    @property
    def parts(self) -> list[Mobject]:
        """The dot with its label."""
        return [self.driver]

    def goal(self, to: float, scale: float | None) -> float:
        """The x a ``trace`` ``to`` means: on dates and categories ``to`` counts the x values from
        1 (2.5: halfway from the second to the third)."""
        xs = self.chart._xs
        return float(np.interp(to - 1, range(len(xs)), xs)) if isinstance(self.chart.params.x[0], str) else to

    def place(self, x: float) -> None:
        """Put the dot on the line at ``x`` and write the line's value there (between two
        points, the straight line's) above it, or under it at the top of the plot."""
        chart = self.chart
        self.x = float(x)
        points, values = chart._now_points[self.i], chart._now_values[self.i]
        fx = float(np.interp(self.x, chart._xs, points[:, 0]))
        fy = float(np.interp(self.x, chart._xs, points[:, 1]))
        self.dot.move_to([fx, fy, 0])
        value = float(np.interp(self.x, chart._xs, values))
        self.live.show(format_value(value, _cursor_format(value, self.fmt, self.given), chart.params.unit))
        label = self.live.group
        y = fy + 0.22 + label.height / 2
        if y + label.height / 2 > chart._plot.y1 + 0.1:
            y = fy - 0.22 - label.height / 2
        area = chart.safe_area
        label.move_to([min(max(fx, area.x0 + label.width / 2), area.x1 - label.width / 2), y, 0])
