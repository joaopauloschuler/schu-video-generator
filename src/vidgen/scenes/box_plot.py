"""``box_plot``: how the values of each group spread, a horizontal box with whiskers per beat."""

import logging
import math
from collections.abc import Callable, Iterable
from decimal import Decimal
from functools import cached_property
from statistics import quantiles
from typing import Any, Literal, NamedTuple

import numpy as np

from vidgen.api import *

from .actions import dim_to
from .baselines import text_baseline
from .chart_changes import waits_for_reveal
from .chart_numbers import UnchangedFloat
from .icon_grid import labelled_index
from .ranges import (
    BAR_SHARE,
    BAR_SHARE_BELOW,
    FEWEST_TICKS,
    FILLED,
    FILLED_STACKED,
    LABEL_GAP,
    LABEL_SHARE,
    LEAST_BARS,
    MOST_TICKS,
    SIDE_GAP,
    TALLEST_ROW,
    THINNEST_BAR,
    WIDEST_LABELS,
    WIDTH_SLACK,
    over_lines,
    shrinking_sizes,
)
from .timeline import _spread

log = logging.getLogger("vidgen.scenes")

#: Fewest values a box is drawn from, and most values of a group that ``show_points`` draws.
FEWEST_VALUES, MOST_POINTS = 5, 200
#: A whisker reaches at most this many box lengths (interquartile ranges) beyond the box.
WHISKER_REACH = Decimal("1.5")
#: How much of its color a box is filled with, over the background: the median and the dots stay visible.
BOX_FILL = 0.35
#: No box is narrower than this (units), so that its color shows beside the median.
NARROWEST_BOX = 0.16
#: Height of a whisker's end line as a share of the box's height.
CAP_SHARE = 0.5
#: Radius of an outlier's dot as a share of the box's height, and its least and most (units).
DOT_SHARE, SMALLEST_DOT, LARGEST_DOT = 0.14, 0.05, 0.09
#: The dots of ``show_points``: their radius and height above or below the middle, as shares of the
#: outliers' radius and of the box's height, and their opacity.
POINT_SHARE, POINT_SPREAD, POINT_OPACITY = 0.7, 0.36, 0.45
#: Steps of the golden ratio spread neighbouring dots over the height of the box.
GOLDEN_RATIO = (5**0.5 - 1) / 2
#: Space (units) between the box and the ``explain`` labels above and below it, crossed by their lines;
#: how far those above run straight up from the box before they turn to a label moved aside; and the
#: space between two labels, between a label and its line, and between the labels and a name above them.
LEADER, LEADER_BELOW, STRAIGHT, NOTE_GAP, LINE_GAP, NAME_GAP = 0.42, 0.3, 0.14, 0.3, 0.08, 0.12


class BoxSummary(SceneParams):
    """The five numbers of a box: ``{min, q1, median, q3, max}``."""

    min: UnchangedFloat
    """The smallest value, where the left whisker ends."""
    q1: UnchangedFloat
    """The first quartile, the left edge of the box."""
    median: UnchangedFloat
    """The median, the line in the box."""
    q3: UnchangedFloat
    """The third quartile, the right edge of the box."""
    max: UnchangedFloat
    """The largest value, where the right whisker ends."""


class BoxGroup(SceneParams):
    """One group: ``{name, values, color?}`` or ``{name, summary, color?}``."""

    name: TranslatableWords = Field(min_length=1)
    """The group's name; each group needs one of its own."""
    values: list[UnchangedFloat] | None = Field(default=None, max_length=1000)
    """Its values (5-1000), in any order."""
    summary: BoxSummary | None = None
    """Instead of values: the numbers of the box, {min, q1, median, q3, max}."""
    color: ThemeColor | None = None
    """Color of this box; default: the scene's color."""

    @model_validator(mode="after")
    def _values_or_summary(self) -> SceneParams:
        who = f"group {self.name!r}"
        if (self.values is None) == (self.summary is None):
            raise ValueError(f"{who} {'needs' if self.values is None else 'has both; give it'} values (a list of numbers) or a summary {{min, q1, median, q3, max}}")
        if self.values is not None and (count := len(self.values)) < FEWEST_VALUES:
            raise ValueError(f"{who} has {count} value{'' if count == 1 else 's'}; a box needs at least {FEWEST_VALUES} (or give a summary)")
        if self.summary is not None:
            numbers = list(self.summary)
            for (low_name, low), (high_name, high) in zip(numbers, numbers[1:]):
                if low > high:
                    raise ValueError(f"{who}: summary {low_name} ({low:.15g}) is larger than {high_name} ({high:.15g})")
        return self


class BoxNumbers(NamedTuple):
    """What is drawn of a group: the ends of the whiskers, the box with its median, the outliers."""

    low: float
    q1: float
    median: float
    q3: float
    high: float
    outliers: tuple[float, ...] = ()


def box_numbers(values: Iterable[float], method: Literal["inclusive", "exclusive"] = "inclusive") -> BoxNumbers:
    """The box of ``values``, exact in the digits they are written with. A whisker ends at the furthest
    value within 1.5 interquartile ranges of the box, but never inside the box (an interpolated quartile
    can lie beyond that value); the values beyond the whiskers are outliers, in ascending order."""
    exact = [Decimal(repr(value)) for value in sorted(values)]
    q1, middle, q3 = quantiles(exact, n=4, method=method)
    reach = WHISKER_REACH * (q3 - q1)
    within = [value for value in exact if q1 - reach <= value <= q3 + reach]
    low, high = min(q1, *within), max(q3, *within)
    return BoxNumbers(*map(float, (low, q1, middle, q3, high)), tuple(float(value) for value in exact if not low <= value <= high))


class _Plan(NamedTuple):
    """One candidate layout."""

    axes: ChartAxes
    name_size: float
    lines: list[str]
    """The names with their line breaks."""
    name_height: float
    """Of the tallest name."""
    is_stacked: bool
    """Whether each name stands above its box, not left of it."""
    above: float
    """Room for the ``explain`` labels above the first box."""
    row_height: float

    @property
    def box_height(self) -> float:
        if not self.is_stacked:
            return self.row_height * BAR_SHARE
        return max(min(self.row_height * BAR_SHARE_BELOW, self.row_height * FILLED_STACKED - self.name_height - LABEL_GAP), 0.05)

    def box_y(self, group: int) -> float:
        """The height of the middle of a box; with a name above it, both stand in the middle of the row."""
        if group == 0:
            middle = self.axes.plot.y1 - self.above - self.row_height / 2
        else:   # from below: the room under the first box is above all others
            middle = self.axes.plot.y0 + (len(self.lines) - group - 0.5) * self.row_height
        return middle - (self.name_height + LABEL_GAP) / 2 if self.is_stacked else middle


class _Parts(NamedTuple):
    """The drawing of one group, all of it in its ``row``."""

    row: Target
    name: VGroup
    box: Rectangle
    whiskers: VGroup
    points: VMobject
    """The dots of ``show_points`` (without points: none)."""
    notes: VGroup
    """The ``explain`` labels of the whisker and the quartiles."""
    median: Target
    outliers: Target | None

    def drawing(self) -> list[Mobject]:
        """What shows the data in the group's color."""
        return [self.box, self.whiskers, *([self.outliers.outline] if self.outliers else [])]


@scene("box_plot")
class BoxPlot(NarratedScene):
    """Group *i* (its name, then its box growing from the median, the whiskers and the outliers)
    appears at beat *i*, the title and the axis with the first; with more groups than beats they are
    spread evenly. ``reveal: all`` shows every group in beat 1. A ``highlight`` adds a last step that
    dims the other groups and gives the chosen one the highlight color. A median or outliers that a
    ``reveal`` action names wait for it.

    Action targets: ``title``, ``box<N>`` (1-based) and ``box:<name>``, ``median<N>`` and
    ``median:<name>``, ``outliers<N>`` and ``outliers:<name>`` (of groups that have some).
    """

    outro = 0.5
    target_patterns = ("title", "box<N>", "box:<name>", "median<N>", "median:<name>", "outliers<N>", "outliers:<name>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any), then the names of each group's box and median, and of its outliers (if any)."""
        kinds = [["box", "median", *(["outliers"] if numbers.outliers else [])] for numbers in params.boxes()]
        return (["title"] if params.title else []) + [name for i, shown in enumerate(kinds) for kind in shown for name in _names(params, i, kind)]

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per group (``reveal: all``: one, the last group), then the highlight."""
        count = len(params.groups)
        steps = [RevealStep(f"box{i}") for i in ([count] if params.reveal == "all" else range(1, count + 1))]
        chosen = params.highlighted()
        return steps if chosen is None else [*steps, RevealStep(f"box{chosen + 1}", closing=True)]

    class Params(SceneParams):
        groups: list[BoxGroup] = Field(min_length=1, max_length=8)
        """The groups (1-8) from top to bottom, one per beat: {name, values} or {name, summary: {min, q1, median, q3, max}}, the same kind for all; color is optional."""
        title: TranslatableWords = ""
        """Optional title, shown with the first group."""
        x_label: TranslatableWords = ""
        """Title under the axis."""
        unit: TranslatableStr = ""
        """Appended to the numbers of the axis, e.g. ' min'."""
        value_format: str | None = None
        """Python format for the numbers of the axis, e.g. '{:,.1f}'; default: the decimals they need."""
        highlight: TextRef | None = None
        """Name of the group the others are dimmed for in a last step."""
        reveal: Literal["per_beat", "all"] = "per_beat"
        """per_beat: one group per beat; all: every group in beat 1."""
        quartiles: Literal["inclusive", "exclusive"] = "inclusive"
        """How quartiles are computed from values: inclusive (as Excel's QUARTILE.INC and NumPy) or exclusive (as QUARTILE.EXC). The text shown for them is quartiles_label."""
        show_points: bool = False
        """Also draw each value as a small dot on its box (values only, at most 200 per group)."""
        explain: bool = False
        """Label the parts of the first box: whisker, median, quartiles, outlier."""
        median_label: TranslatableWords = "median"
        """explain: text for the median ('' leaves it out, as for the other three)."""
        quartiles_label: TranslatableWords = "quartiles"
        """explain: text for the two edges of the box. How they are computed is quartiles."""
        whisker_label: TranslatableWords = "whisker"
        """explain: text for the longer whisker."""
        outlier_label: TranslatableWords = "outlier"
        """explain: text for the outlier furthest from the box (left out when the first group has none)."""
        color: ThemeColor = "primary"
        """Color of the boxes."""
        highlight_color: ThemeColor = "highlight"
        """Color of the highlighted box."""
        median_color: ThemeColor = "text"
        """Color of the median lines."""
        label_color: ThemeColor = "text"
        """Color of the names and the explain labels."""
        title_color: ThemeColor = "text"
        """Title color."""
        label_size: ThemeSize = "body"
        """Size of the names (reduced together, not below the readable minimum, when space is short)."""
        value_size: ThemeSize = "caption"
        """Size of the texts of the axis and the explain labels."""
        title_size: ThemeSize = "heading"
        """Title text size."""

        @field_validator("value_format")
        @classmethod
        def _format(cls, value: str | None) -> str | None:
            return None if value is None else check_format(value)

        @model_validator(mode="after")
        def _consistent(self) -> SceneParams:
            names = [group.name for group in self.groups]
            for i, name in enumerate(names):
                if name in names[:i]:
                    raise ValueError(f"groups: name {name!r} is used twice")
            self.highlighted()
            summaries = [group.name for group in self.groups if group.summary is not None]
            if summaries and len(summaries) < len(names):
                with_values = next(name for name in names if name not in summaries)
                raise ValueError(
                    f"groups: {with_values!r} has values and {summaries[0]!r} a summary, so their whiskers would mean different things; "
                    "give values for every group, or a summary for every group"
                )
            if summaries and (unused := next((name for name in ("show_points", "quartiles") if name in self.model_fields_set and getattr(self, name)), None)):
                raise ValueError(f"{unused} needs groups with values; a summary has only the numbers of the box")
            for group in self.groups:
                if self.show_points and len(group.values or []) > MOST_POINTS:
                    raise ValueError(f"show_points draws at most {MOST_POINTS} values per group; group {group.name!r} has {len(group.values)}")
            return self

        def highlighted(self) -> int | None:
            """Index of the ``highlight`` group."""
            return None if self.highlight is None else labelled_index(self.highlight, [group.name for group in self.groups], "highlight")

        def boxes(self) -> list[BoxNumbers]:
            """What is drawn of each group: of its values, or its summary as it is given."""
            return [
                box_numbers(group.values, self.quartiles) if group.summary is None else BoxNumbers(*(number for _, number in group.summary))
                for group in self.groups
            ]

    #: Opacity of the other groups when one is highlighted (as ``icon_grid``'s).
    dimmed_opacity = 0.55
    #: In a vertical frame the names grow by this factor (as ``icon_grid``'s).
    portrait_growth = 1.3

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        first: list[Target] = []
        if p.title:
            title = chart_title(p.title, size=p.title_size, color=p.title_color, area=body)
            body = body.below(title, gap=0.6 if self.is_portrait else 0.45)
            first.append(self.target("title", title, entrance=lambda: [FadeIn(title, shift=DOWN * 0.15)]))
        plan = self._plan(body)
        groups = [self._group(i, body, plan) for i in range(len(p.groups))]

        def show(indices: range) -> list[Animation]:
            """The groups of ``indices``, with the first of all the title and the axis."""
            anims = [FadeIn(plan.axes.group), *(a for target in first for a in self.entrance(target))] if 0 in indices else []
            arriving = [self.entrance(groups[i].row) or self._bring_in(groups[i]) for i in indices]
            arriving = [AnimationGroup(*entrance) for entrance in arriving if entrance]
            return anims + ([LaggedStart(*arriving, lag_ratio=0.2)] if arriving else [])

        order = [range(len(groups))] if p.reveal == "all" else [range(i, i + 1) for i in range(len(groups))]
        steps: list[Callable[[], list[Animation]]] = [lambda indices=indices: show(indices) for indices in order]
        chosen = p.highlighted()
        if chosen is not None:
            steps.append(lambda: self._focus(groups, chosen))
        self.reveal(steps, fraction=0.7, cap=1.6, closing=0 if chosen is None else 1)
        self.finish()

    # ----- animation -----------------------------------------------------------------------------

    def _bring_in(self, parts: _Parts) -> list[Animation]:
        """What an action has not shown yet of a group: the name with the box growing from its median,
        the whiskers, then the dots and the ``explain`` labels."""
        box, x = parts.box, parts.median.outline.get_x()

        def hidden(*mobjects: Mobject) -> list[Mobject]:
            return [mob for mob in mobjects if mob.family_members_with_points() and not self.on_screen_parts(mob)]

        def arriving(target: Target | None) -> list[Animation]:
            return [] if target is None or waits_for_reveal(self, target.names) else self.entrance(target)

        start = [FadeIn(name) for name in hidden(parts.name)]
        if hidden(box):
            seed = box.copy().stretch(1e-3, 0, about_point=[x, box.get_y(), 0])
            start.append(ReplacementTransform(seed, box))
        start += arriving(parts.median)
        strokes = [hidden(*parts.whiskers[first::2]) for first in (0, 1)]   # the lines, then those across their ends
        whiskers = [LaggedStart(*(AnimationGroup(*map(Create, lines)) for lines in strokes if lines), lag_ratio=0.8)] if any(strokes) else []
        end = [FadeIn(mob) for mob in hidden(parts.points, *parts.notes)] + arriving(parts.outliers)
        groups = [AnimationGroup(*anims) for anims in (start, whiskers, end) if anims]
        return [LaggedStart(*groups, lag_ratio=0.6)] if groups else []

    def _focus(self, groups: list[_Parts], chosen: int) -> list[Animation]:
        """The highlight step: the other groups dim, the chosen one takes the highlight color."""
        dimmed = [dim_to(parts.row, part, self.dimmed_opacity) for i, parts in enumerate(groups) if i != chosen for part in self.on_screen_parts(parts.row)]
        color = self.params.highlight_color
        self._colors[chosen] = color
        return dimmed + [ApplyFunction(lambda drawn: self._painted(drawn, color), mob) for part in groups[chosen].drawing() for mob in self.on_screen_parts(part)]

    # ----- parts ---------------------------------------------------------------------------------

    def _group(self, i: int, body: Region, plan: _Plan) -> _Parts:
        """The drawing of group ``i`` and its targets."""
        p, numbers, y = self.params, self._boxes[i], plan.box_y(i)
        values = p.groups[i].values if p.show_points else None
        radius = min(max(DOT_SHARE * plan.box_height, SMALLEST_DOT), LARGEST_DOT)
        x_pos = plan.axes.x_pos
        name = self._name(i, body, plan)
        box = Rectangle(width=max(x_pos(numbers.q3) - x_pos(numbers.q1), NARROWEST_BOX), height=plan.box_height, stroke_width=3)
        box.move_to([(x_pos(numbers.q1) + x_pos(numbers.q3)) / 2, y, 0])
        whiskers = self._whiskers(numbers, box, plan)
        inside = sorted(value for value in values or [] if numbers.low <= value <= numbers.high)
        heights = [y + ((k * GOLDEN_RATIO) % 1 * 2 - 1) * POINT_SPREAD * plan.box_height for k in range(len(inside))]
        points = _dots([(x_pos(value), height) for value, height in zip(inside, heights)], POINT_SHARE * radius)
        middle = Line([x_pos(numbers.median), box.get_bottom()[1], 0], [x_pos(numbers.median), box.get_top()[1], 0], stroke_width=6)
        middle.set_color(self.theme.color(p.median_color)).set_z_index(1)
        dots = _dots([(x_pos(value), y) for value in numbers.outliers], radius)
        for part in (box, whiskers, dots):
            self._painted(part, self._colors[i])
        points.set_fill(self.theme.color("text"), opacity=POINT_OPACITY).set_z_index(1)
        notes = self._notes(numbers, box, radius, body, plan) if i == 0 and p.explain else {}

        def part_target(kind: Literal["median", "outliers"], drawn: Mobject, note: str) -> Target:
            """The target of ``drawn`` with its ``explain`` label, if it has one."""
            label = notes.get(note, VGroup())
            whole = VGroup(drawn, *label)
            return self.target(_names(p, i, kind), whole, entrance=lambda: [FadeIn(whole)], outline=drawn, recolor=self._recolor(i, label[:1]))

        median = part_target("median", middle, "median")
        outliers = part_target("outliers", dots, "outlier") if numbers.outliers else None
        other_notes = VGroup(*(notes[kind] for kind in ("whisker", "quartiles") if kind in notes))
        row = VGroup(name, box, whiskers, points, other_notes, median.mobject, *([outliers.mobject] if outliers else []))
        recolor = self._recolor(i, [name, *(note[0] for note in notes.values())], box)
        target = self.target(_names(p, i, "box"), row, entrance=lambda: self._bring_in(parts), outline=box, recolor=recolor)
        parts = _Parts(target, name, box, whiskers, points, other_notes, median, outliers)
        return parts

    def _painted(self, part: Mobject, color: str) -> Mobject:
        """``part`` of a group's drawing in ``color``: a box is filled with a tint of it."""
        ink = self.theme.color(color)
        for mob in part.family_members_with_points():
            if isinstance(mob, Rectangle):
                mob.set_stroke(ink).set_fill(mix_colors(ink, self.theme.background, BOX_FILL), opacity=1)
            elif isinstance(mob, Line):
                mob.set_stroke(ink)
            else:
                mob.set_fill(ink)
        return part

    def _recolor(self, i: int, labels: Iterable[VGroup], box: Rectangle | None = None) -> Callable[[Callable[[str], str]], dict[int, tuple[np.ndarray, np.ndarray]]]:
        """``Target.recolor`` of a part of group ``i``, for the ``dim`` and ``highlight`` actions: ``box``
        stays a tint under its median, and the edges of ``labels`` (:func:`over_lines`) stay unseen."""
        labels = list(labels)
        background = self.theme.background

        def recolor(paint: Callable[[str], str]) -> dict[int, tuple[np.ndarray, np.ndarray]]:
            unseen = ManimColor(background).to_rgb()
            colors = {id(glyph): (unseen, unseen) for edge, _ in labels for glyph in edge}
            if box is not None:
                ink = paint(self.theme.color(self._colors[i]))
                colors[id(box)] = (ManimColor(mix_colors(ink, background, BOX_FILL)).to_rgb(), ManimColor(ink).to_rgb())
            return colors

        return recolor

    def _whiskers(self, numbers: BoxNumbers, box: Rectangle, plan: _Plan) -> VGroup:
        """The line from each edge of ``box`` to the end of its whisker, and the line across that end;
        nothing where the whisker ends at the box."""
        lines, y, half = VGroup(), box.get_y(), CAP_SHARE * plan.box_height / 2
        for edge, end in ((box.get_left()[0], plan.axes.x_pos(numbers.low)), (box.get_right()[0], plan.axes.x_pos(numbers.high))):
            if (end - edge) * (edge - box.get_x()) > 1e-6:
                lines.add(Line([edge, y, 0], [end, y, 0], stroke_width=3), Line([end, y - half, 0], [end, y + half, 0], stroke_width=3))
        return lines

    def _name(self, i: int, body: Region, plan: _Plan) -> VGroup:
        """The name of group ``i``, left of its box or above it."""
        cap = self._cap * plan.name_size
        words = fit_text(plan.lines[i], math.inf, size=plan.name_size, color=self.params.label_color, align="left")
        lowest, y = text_baseline(words[-1]), plan.box_y(i)
        if plan.is_stacked:
            rise = y + plan.box_height / 2 + LABEL_GAP + (plan.above if i == 0 else 0.0) + self._descent * plan.name_size - lowest
        else:
            rise = y - (text_baseline(words[0]) + cap + lowest) / 2
        return over_lines(words.shift([body.x0 - words.get_left()[0], rise, 0]), self.theme.background)

    # ----- explain -------------------------------------------------------------------------------

    def _notes(self, numbers: BoxNumbers, box: Rectangle, radius: float, body: Region, plan: _Plan) -> dict[str, VGroup]:
        """The ``explain`` labels of the first group with their lines, by the part they name: over the box
        the longer whisker, the median and the furthest outlier, under it the quartiles."""
        x_pos, top = plan.axes.x_pos, box.get_top()[1]
        points = {"median": (x_pos(numbers.median), top)}   # where the lines begin
        low, high = max((numbers.low, numbers.q1), (numbers.q3, numbers.high), key=lambda ends: ends[1] - ends[0])
        if high > low:
            points["whisker"] = ((x_pos(low) + x_pos(high)) / 2, box.get_y())
        if numbers.outliers:
            furthest = max(numbers.outliers, key=lambda value: max(numbers.q1 - value, value - numbers.q3))
            points["outlier"] = (x_pos(furthest), box.get_y() + radius)
        texts = {
            kind: self.text(words, size=self._value_size, color=self.params.label_color)
            for kind, words in self._note_words.items() if kind == "quartiles" or kind in points
        }
        kinds = sorted((kind for kind in points if kind in texts), key=lambda kind: points[kind][0])
        left, right = body.x0 if plan.is_stacked else plan.axes.plot.x0, body.x1
        widest = max(sum(texts[kind].width for kind in kinds) + NOTE_GAP * (len(kinds) - 1), texts["quartiles"].width if "quartiles" in texts else 0.0)
        size = self._value_size * min(1.0, (right - left) / max(widest, 0.1))
        if size < min(self._value_size, readable_size()):
            log.warning("scene '%s': the explain labels do not fit this frame at the readable size; shorten them", self.spec.id)
        for text in texts.values():
            text.scale(size / self._value_size)
        halves = [texts[kind].width / 2 for kind in kinds]
        needs = [a + b + NOTE_GAP for a, b in zip(halves, halves[1:])]
        places = _spread([points[kind][0] for kind in kinds], needs, left + halves[0], right - halves[-1]) if kinds else []
        notes = {}
        for kind, place in zip(kinds, places):
            text, (x, start) = texts[kind], points[kind]
            text.shift([place - text.get_x(), top + LEADER + self._descent * size - text_baseline(text), 0])
            inset = min(LINE_GAP, text.width / 2)
            landing = min(max(x, text.get_left()[0] + inset), text.get_right()[0] - inset)   # straight up where it can
            notes[kind] = self._note(text, [[(x, start), (x, top + STRAIGHT), (landing, top + LEADER - LINE_GAP)]])
        if "quartiles" in texts:
            text, bottom = texts["quartiles"], box.get_bottom()[1]
            half = text.width / 2
            text.shift([min(max(box.get_x(), left + half), right - half) - text.get_x(), bottom - LEADER_BELOW - self._cap * size - text_baseline(text), 0])
            middle, ceiling = text_baseline(text) + self._cap * size / 2, bottom - LEADER_BELOW + LINE_GAP
            lines = []
            for x in (x_pos(numbers.q1), x_pos(numbers.q3)):
                side = min(max(x, text.get_left()[0] - LINE_GAP), text.get_right()[0] + LINE_GAP)
                lines.append([(x, bottom), (x, ceiling)] if side == x else [(x, bottom), (x, middle), (side, middle)])
            notes["quartiles"] = self._note(text, lines)
        return notes

    def _note(self, text: Text, lines: list[list[tuple[float, float]]]) -> VGroup:
        """``text`` with the ``lines`` that lead to what it names."""
        drawn = [VMobject(stroke_width=2, stroke_color=self.theme.color("dim")).set_points_as_corners([[x, y, 0] for x, y in line]) for line in lines]
        return VGroup(over_lines(text, self.theme.background), *drawn).set_z_index(2)

    @cached_property
    def _note_words(self) -> dict[str, str]:
        """The ``explain`` labels to draw, by the part they name."""
        p = self.params
        words = {"median": p.median_label, "whisker": p.whisker_label, "outlier": p.outlier_label, "quartiles": p.quartiles_label}
        return {kind: text for kind, text in words.items() if p.explain and text}

    # ----- layout --------------------------------------------------------------------------------

    def _plan(self, body: Region) -> _Plan:
        """The names left of the boxes, or in a vertical frame above them; the other way where that
        leaves the boxes or the names too little room."""
        columns = (None, LABEL_SHARE) if self.is_portrait else (LABEL_SHARE, None, WIDEST_LABELS)
        plans = []
        for column in columns:
            plans.append(plan := self._try(body, column))
            if plan.name_size >= self._floor and plan.axes.plot.width >= LEAST_BARS * body.width:
                return plan
        best = max(plans, key=lambda plan: (plan.axes.plot.width >= LEAST_BARS / 2 * body.width, min(plan.name_size, self._floor), plan.axes.plot.width))
        if best.name_size < self._floor:
            log.warning(
                "scene '%s': the names of the %d groups do not fit this frame at the readable size; shorten them or split the groups into two scenes",
                self.spec.id, len(self.params.groups),
            )
        return best

    def _try(self, body: Region, column: float | None) -> _Plan:
        """The axis and the largest names that fit beside the boxes, in a ``column`` of at most this share
        of ``body``, or (``None``) above them."""
        names, is_stacked = [group.name for group in self.params.groups], column is None
        line = (self._cap + self._descent) * self._value_size
        above = LEADER + line + (NAME_GAP if is_stacked else 0.0) if self._note_words.keys() - {"quartiles"} else 0.0
        below = LEADER_BELOW + line if "quartiles" in self._note_words else 0.0
        around = body.height - self._axes(body, body.x0).plot.height + above + below
        row_height = min((body.height - around) / len(names), TALLEST_ROW * (self.portrait_growth if self.is_portrait else 1.0))
        height = around + row_height * len(names)
        area = Region(body.x0, body.center[1] - height / 2, body.x1, body.center[1] + height / 2)
        for size in shrinking_sizes(self._wanted, self._floor):
            box_room = row_height * BAR_SHARE_BELOW if size > self._floor else THINNEST_BAR
            room = row_height * FILLED_STACKED - LABEL_GAP - box_room if is_stacked else row_height * FILLED
            measured = [measure_text(name, body.width * (column or 1.0) / WIDTH_SLACK, size=size, balance=True) for name in names]
            if all(name.fits and name.height <= room for name in measured):
                break
        left = body.x0 if is_stacked else body.x0 + max(name.width for name in measured) * WIDTH_SLACK + SIDE_GAP
        lines = ["\n".join(name.lines) for name in measured]
        return _Plan(self._axes(area, left), size, lines, max(name.height for name in measured), is_stacked, above, row_height)

    def _axes(self, area: Region, left: float) -> ChartAxes:
        """The axes in ``area`` with the plot from ``left``, and as many ticks as have room for their labels."""
        p = self.params
        values = [value for numbers in self._boxes for value in (numbers.low, numbers.high, *numbers.outliers)]
        rows = ChartAxis(0, 1, (), ())
        for count in range(MOST_TICKS, FEWEST_TICKS - 1, -1):
            axis = value_axis(values, max_ticks=count, fmt=p.value_format, unit=p.unit, title=p.x_label, years=True)
            start = max(left - measure_text(axis.labels[0], math.inf, size=self._value_size).width / 2, area.x0)
            axes = chart_axes(Region(start, area.y0, area.x1, area.y1), axis, rows, size=p.value_size, grid="x")
            if len(axes.x_labels) == len(axis.ticks):
                break
        return axes

    @cached_property
    def _colors(self) -> list[str]:
        """The color of each group, as the scene draws it."""
        return [group.color or self.params.color for group in self.params.groups]

    @cached_property
    def _boxes(self) -> list[BoxNumbers]:
        return self.params.boxes()

    @cached_property
    def _value_size(self) -> float:
        return chart_label_size(self.params.value_size)

    @cached_property
    def _wanted(self) -> float:
        """The size of the names when there is room."""
        return float(self.theme.size(self.params.label_size)) * (self.portrait_growth if self.is_portrait else 1.0)

    @cached_property
    def _floor(self) -> float:
        """The smallest readable size of the names (smaller only when asked for)."""
        return min(self._wanted, readable_size())

    @cached_property
    def _cap(self) -> float:
        """Height of a capital letter, units per point."""
        return self.text("H", size=100).height / 100

    @cached_property
    def _descent(self) -> float:
        """How far letters reach below the baseline, units per point."""
        return measure_text("Ag", math.inf, size=100).height / 100 - self._cap


def _names(params: Any, i: int, kind: Literal["box", "median", "outliers"]) -> list[str]:
    """The target names of a part of group ``i``: by its number and by its name."""
    return [f"{kind}{i + 1}", *labelled(kind, params.groups[i].name)]


def _dots(centers: list[tuple[float, float]], radius: float) -> VMobject:
    """A filled dot at each of ``centers``, all in one shape: hundreds draw as fast as one."""
    dots = VMobject(stroke_width=0, fill_opacity=1)
    circle = Circle(radius=radius).points
    return dots.set_points(np.concatenate([circle + [x, y, 0] for x, y in centers])) if centers else dots
