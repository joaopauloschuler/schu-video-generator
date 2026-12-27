"""``levels``: a pyramid or a funnel of two to seven stacked levels, one per beat."""

import logging
import math
from collections.abc import Callable, Iterator
from decimal import ROUND_HALF_UP, Decimal, localcontext
from functools import cached_property
from typing import Any, Literal, NamedTuple

import numpy as np
from pydantic import StrictInt

from vidgen.api import *

from .actions import dim_to
from .baselines import text_baseline
from .chart_numbers import UnchangedNonNegativeFloat
from .icon_grid import labelled_index

log = logging.getLogger("vidgen.scenes")

#: With ``widths: values`` no level is narrower than this share of the widest one.
MIN_WIDTH = 0.12
#: An equal-steps funnel narrows to this share of its width.
FUNNEL_END = 0.3
#: Space between two levels, as a share of the shape's height.
LEVEL_GAP = 0.012
#: Width / height of the shape: at most, and at least alone and with texts beside it.
WIDEST = {"pyramid": 1.4, "funnel": 1.6}
NARROWEST = 0.75
NARROWEST_BESIDE = {"pyramid": 0.6, "funnel": 0.45}
#: Largest height (units) of one level.
TALLEST_LEVEL = 2.2
#: Space (units) between a text and the slanted sides, and the level's upper and lower edge.
SIDE_PAD, EDGE_PAD = 0.2, 0.13
#: How far a text on a slice may stand from the slice's centre of area, as a share of its height.
OFF_CENTRE = 0.1
#: The widest column of texts beside the shape, as a share of the body, and the narrower ones tried.
COLUMN_SHARES = (0.5, 0.42, 0.34, 0.27)
#: Where the texts are readable only beside a slimmer shape: its least width / height, and a wider column.
SLIMMEST, WIDEST_COLUMN = 0.28, 0.6
#: The widest of those columns is taken that leaves this share of the largest possible shape.
NEAR_WIDEST = 0.85
#: The shape stands in the middle of the frame while its texts and rates reach at most this share of its
#: width further on one side than on the other; else the shape and they are centred together.
UNEVEN = 0.35
#: Space (units) between the shape and that column: the leader line crosses it.
COLUMN_GAP = 0.55
#: Least space between two texts of that column, as a share of the upper one's height.
ROW_GAP = 0.12
#: Space (units) at both ends of a leader line.
LEADER_GAP = 0.1
#: Space (units) from a level's side to its rate: the arrow stands in it.
RATE_GAP = 0.5
#: In capital letters of the label: the space from a line's baseline to the next text, between label and
#: value on one line, an icon's height and the space beside it.
LINE_GAP, VALUE_GAP, ICON_HEIGHT, ICON_GAP = 0.65, 1.1, 1.6, 0.6
#: Contrast the texts keep on every shade of the shape (above WCAG's 4.5, which ``vidgen lint`` checks).
INK_RATIO = 4.6

#: A line of text is drawn up to this many times as wide as ``measure_text`` estimates.
WIDTH_SLACK = 1.04


class Level(SceneParams):
    """One level: ``{label, value?, text?, icon?, color?}``."""

    label: TranslatableStr
    """The level's name; each level needs one of its own."""
    value: UnchangedNonNegativeFloat | None = None
    """Optional number, written with value_format and unit."""
    text: TranslatableWords = ""
    """Optional small line under the label."""
    icon: IconName | None = None
    """Optional icon beside the label."""
    color: ThemeColor | None = None
    """Color of this level; default: a shade of the scene's color."""

    @field_validator("label")
    @classmethod
    def _label_not_blank(cls, label: str) -> str:
        if not label.strip():
            raise ValueError("label is empty")
        return label


class _Sizes(NamedTuple):
    """The font sizes every level shares."""

    label: float
    text: float


class _Block(NamedTuple):
    """The texts of one level: its label and text with their line breaks, and the measured size."""

    label: str
    text: str
    width: float
    height: float


class _Style(NamedTuple):
    """How a layout uses the room."""

    stacked: bool
    """Whether each value stands under its label, not beside it."""
    narrowest: float
    """The least width / height of the shape with texts beside it."""
    columns: tuple[float, ...]
    """The widths tried for the column of those texts, as shares of the body."""


class _Plan(NamedTuple):
    """One candidate layout of the shape and its texts."""

    sizes: _Sizes
    style: _Style
    width: float
    height: float
    x: float
    """Of the shape's middle."""
    blocks: list[_Block | None]
    """One per level; ``None``: it does not fit where it should stand."""
    middles: list[float]
    """Of each text, below the top of the shape."""
    outside: frozenset[int]
    """The levels whose texts stand beside the shape."""
    column_x: float


@scene("levels")
class Levels(NarratedScene):
    """Level *i* (its slice of the shape, label, value and text) appears at beat *i*, from the top of
    a funnel or the bottom of a pyramid (``reveal_from``), the heading with the first; with more
    levels than beats they are spread evenly. A rate comes with the later of its two levels. A
    ``highlight`` adds a last step that dims the other levels and outlines the chosen one.

    Action targets: ``heading``, ``level<N>`` (1-based, from the top), ``level:<label>`` and
    ``rate<N>`` (from level N to the one below it).
    """

    outro = 0.5
    target_patterns = ("heading", "level<N>", "level:<label>", "rate<N>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), ``level<N>`` and ``level:<label>`` per level, then the rates."""
        levels = [name for i, level in enumerate(params.levels, start=1) for name in (f"level{i}", f"level:{level.label}")]
        rates = [f"rate{i}" for i in range(1, len(params.levels))] if params.rates else []
        return (["heading"] if params.heading else []) + levels + rates

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per level in the order they appear, then the highlight."""
        steps = [RevealStep(f"level{i + 1}") for i in params.order()]
        chosen = params.highlighted()
        return steps if chosen is None else [*steps, RevealStep(f"level{chosen + 1}", closing=True)]

    class Params(SceneParams):
        shape: Literal["pyramid", "funnel"]
        """pyramid: pointed at the top; funnel: wide at the top."""
        levels: list[Level] = Field(min_length=2, max_length=7)
        """The levels (2-7) from top to bottom, {label, value, text, icon, color}, one per step."""
        heading: TranslatableWords = ""
        """Optional heading, shown with the first level."""
        rates: bool = False
        """funnel: the share of each level's value that reaches the next one, computed, beside the shape."""
        widths: Literal["equal", "values"] = "equal"
        """equal: the shape narrows evenly; values (funnel): each level's upper edge is as wide as its value, at least 12% of the widest."""
        reveal_from: Literal["top", "bottom"] | None = None
        """Which end appears first; default: top for a funnel, bottom for a pyramid."""
        highlight: StrictInt | TextRef | None = None
        """Level (0-based index from the top, or label) the others are dimmed for in a last step."""
        value_format: str | None = None
        """Python format for the values, e.g. '{:,.0f}'; default: the decimals they need."""
        unit: TranslatableStr = ""
        """Appended to every value, e.g. ' kg'."""
        color: ThemeColor = "primary"
        """Color of the shape; each level below the top is a paler shade of it."""
        highlight_color: ThemeColor = "highlight"
        """Color of the highlighted level's outline."""
        label_color: ThemeColor = "text"
        """Color of labels and values beside the shape (on the shape: what reads there)."""
        text_color: ThemeColor = "dim"
        """Color of the small lines beside the shape."""
        icon_color: ThemeColor = "primary"
        """Color of icons beside the shape."""
        rate_color: ThemeColor = "text"
        """Color of the rates."""
        heading_color: ThemeColor = "text"
        """Heading color."""
        label_size: ThemeSize = "body"
        """Size of labels and values (all are reduced together, not below the readable minimum, when space is short)."""
        text_size: ThemeSize = "caption"
        """Size of the small lines and the rates (reduced as the labels)."""
        heading_size: ThemeSize = "heading"
        """Heading text size."""

        @field_validator("value_format")
        @classmethod
        def _format(cls, value: str | None) -> str | None:
            return None if value is None else check_format(value)

        @model_validator(mode="after")
        def _consistent(self) -> SceneParams:
            labels = [level.label for level in self.levels]
            for i, label in enumerate(labels):
                if label in labels[:i]:
                    raise ValueError(f"levels: label {label!r} is used twice")
            self.highlighted()
            if self.shape == "pyramid" and self.rates:
                raise ValueError("rates needs shape: funnel (a pyramid's levels are not steps of one flow)")
            if self.shape == "pyramid" and self.widths == "values":
                raise ValueError("widths: values needs shape: funnel (a pyramid narrows evenly to its top)")
            if self.rates:
                for level in self.levels:
                    if not level.value:
                        raise ValueError(f"rates: level {level.label!r} has {'no value' if level.value is None else 'the value 0'}; every level needs one above 0")
            if self.widths == "values":
                self._check_widths()
            return self

        def _check_widths(self) -> None:
            """Refuse values that ``widths: values`` cannot draw as a funnel."""
            for level in self.levels:
                if level.value is None:
                    raise ValueError(f"widths: values: level {level.label!r} has no value")
            if not self.levels[0].value:
                raise ValueError(f"widths: values: the first level, {self.levels[0].label!r}, needs a value above 0")
            for above, below in zip(self.levels, self.levels[1:]):
                if below.value > above.value:
                    raise ValueError(
                        f"widths: values: level {below.label!r} ({below.value:g}) is larger than {above.label!r} above it ({above.value:g}); "
                        "a funnel never widens: use widths: equal"
                    )

        def highlighted(self) -> int | None:
            """Index of the ``highlight`` level."""
            return None if self.highlight is None else labelled_index(self.highlight, [level.label for level in self.levels], "highlight")

        def order(self) -> list[int]:
            """The levels' indices in the order they appear."""
            first = self.reveal_from or ("top" if self.shape == "funnel" else "bottom")
            indices = list(range(len(self.levels)))
            return indices if first == "top" else indices[::-1]

        def value_texts(self) -> list[str]:
            """Each level's value as written (``""``: none)."""
            pattern = self.value_format or honest_format([level.value for level in self.levels if level.value is not None])
            return ["" if level.value is None else format_value(level.value, pattern, self.unit) for level in self.levels]

        def rate_texts(self) -> list[str]:
            """The rates as written, one per pair of neighbouring levels."""
            return [rate_text(above.value, below.value) for above, below in zip(self.levels, self.levels[1:])] if self.rates else []

    #: Opacity of the other levels when one is highlighted (as ``icon_grid``'s).
    dimmed_opacity = 0.55
    #: In a vertical frame the texts grow by this factor (as ``icon_grid``'s).
    portrait_growth = 1.3
    #: Texts move beside the shape rather than get smaller than this share of the theme's size.
    comfortable = 0.75
    #: The palest shade of the scene's color, and the most one level is paler than the one above. The
    #: shades stay strong enough for texts of one color on all of them.
    palest, shade_step = 0.5, 0.16
    #: Width of the outline of the highlighted level.
    outline_width = 7.0

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        first: list[Target] = []
        if p.heading:
            heading = chart_title(p.heading, size=p.heading_size, color=p.heading_color, area=body)
            body = body.below(heading, gap=0.6 if self.is_portrait else 0.45)
            first.append(self.target("heading", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)]))
        plan = self._plan(body)
        slices = self._slices(plan, body)
        blocks = [self._block(i, plan, body, piece) for i, piece in enumerate(slices)]
        levels: list[Target] = []
        for i, (level, piece, block) in enumerate(zip(p.levels, slices, blocks)):
            beside = i in plan.outside
            parts = VGroup(piece, self._leader(i, plan, piece, block), block) if beside else VGroup(piece, block)
            levels.append(self.target(
                [f"level{i + 1}", f"level:{level.label}"], parts, entrance=lambda parts=parts: self._arrive(parts),
                outline=piece, on_fill=[] if beside else [(block, piece)],
            ))
        rates = [
            self.target(f"rate{i + 1}", rate, entrance=lambda rate=rate: [Create(rate[0]), FadeIn(rate[1], shift=DOWN * 0.15)])
            for i, rate in enumerate(self._rates(plan, body))
        ]
        order = p.order()

        def show(k: int) -> list[Animation]:
            """Step ``k``: a level with the rates between it and the levels shown before it."""
            arrived = set(order[:k + 1])
            joined = [rate for i, rate in enumerate(rates) if order[k] in (i, i + 1) and {i, i + 1} <= arrived]
            groups = [self.entrance(target) for target in (levels[order[k]], *joined)]
            anims = [a for target in (first if k == 0 else []) for a in self.entrance(target)]
            return anims + ([LaggedStart(*[AnimationGroup(*group) for group in groups if group], lag_ratio=0.3)] if any(groups) else [])

        steps: list[Callable[[], list[Animation]]] = [lambda k=k: show(k) for k in range(len(order))]
        chosen = p.highlighted()
        if chosen is not None:
            steps.append(lambda: self._focus(levels, rates, chosen))
        self.reveal(steps, fraction=0.7, cap=1.4, closing=0 if chosen is None else 1)
        self.finish()

    # ----- animation -----------------------------------------------------------------------------

    def _arrive(self, parts: VGroup) -> list[Animation]:
        """The slice drops onto its place, then its texts."""
        self.add(parts)   # whole: an animation of a part would add the part alone
        piece, *texts = parts
        return [LaggedStart(FadeIn(piece, shift=DOWN * 0.3), AnimationGroup(*[FadeIn(text) for text in texts]), lag_ratio=0.4)]

    def _focus(self, levels: list[Target], rates: list[Target], chosen: int) -> list[Animation]:
        """The highlight step: the other levels and the rates dim, the chosen slice gets an outline."""
        others = [target for i, target in enumerate(levels) if i != chosen] + rates
        dimmed = [dim_to(target, part, self.dimmed_opacity) for target in others for part in self.on_screen_parts(target)]
        color = self.theme.color(self.params.highlight_color)
        return dimmed + [piece.animate.set_stroke(color, width=self.outline_width, opacity=1) for piece in self.on_screen_parts(levels[chosen].mobject[0])]

    # ----- parts ---------------------------------------------------------------------------------

    def _slices(self, plan: _Plan, body: Region) -> list[Polygon]:
        """The levels' slices of the shape, coloured."""
        p, top = self.params, body.center[1] + plan.height / 2
        shades = self._shades(len(p.levels))
        pieces = []
        for i, level in enumerate(p.levels):
            y0, y1 = self._span(i)
            half0, half1 = (self._half(y) * plan.width for y in (y0, y1))
            corners = [(-half0, y0), (half0, y0), (half1, y1), (-half1, y1)]
            points = [np.array([plan.x + x, top - y * plan.height, 0.0]) for x, y in corners]
            color = self.theme.color(level.color) if level.color else shades[i]
            piece = Polygon(*(points if half0 > 1e-6 else points[1:]), stroke_width=0)   # a pyramid's top is a triangle
            pieces.append(piece.set_fill(color, opacity=1))
        return pieces

    def _shades(self, count: int) -> list[str]:
        """``count`` shades of ``color``, from full to paler."""
        color, background = self.theme.color(self.params.color), self.theme.background
        ink = text_color_on(color)
        palest = next((t for t in np.arange(self.palest, 1.0, 0.02) if plate_contrast(ink, mix_colors(color, background, t)) >= INK_RATIO), 1.0)
        step = min(self.shade_step, (1 - palest) / (count - 1))
        return [mix_colors(color, background, 1 - i * step) for i in range(count)]

    def _block(self, i: int, plan: _Plan, body: Region, piece: Mobject) -> VGroup:
        """The icon, label, value and text of level ``i``, in place on its slice ``piece`` or beside it."""
        p, level, block = self.params, self.params.levels[i], plan.blocks[i]
        beside = i in plan.outside
        cap = self._cap * plan.sizes.label
        colors = (p.label_color, p.text_color, p.icon_color)
        if not beside:
            colors = (text_color_on(piece.get_fill_color().to_hex()),) * 3
        shared: dict[str, Any] = {"align": "left" if beside else "center", "terms": beside}
        icon_room = self._icon_room(i, plan.outside, cap)
        label = fit_text(block.label, math.inf, size=plan.sizes.label, color=colors[0], weight=BOLD, **shared)
        line = VGroup(label)
        value = self._values[i]
        if value and not plan.style.stacked:
            beside_label = fit_text(value, math.inf, size=plan.sizes.label, color=colors[0], terms=False)
            beside_label.next_to(label, RIGHT, buff=VALUE_GAP * cap).shift(UP * (text_baseline(label[-1]) - text_baseline(beside_label[0])))
            line.add(beside_label)
        if level.icon:
            drawing = icon(level.icon, color=colors[2], height=ICON_HEIGHT * cap, theme=self.theme)
            drawing.next_to(line, LEFT, buff=ICON_GAP * cap)
            line.add(drawing.set_y((text_baseline(label[0]) + cap + text_baseline(label[-1])) / 2))
        group = VGroup(line)
        baseline = text_baseline(label[-1])
        under = [(value, plan.sizes.label, colors[0])] if value and plan.style.stacked else []
        under += [(block.text, plan.sizes.text, colors[1])] if block.text else []
        for words, size, color in under:
            part = fit_text(words, math.inf, size=size, color=color, **shared)
            part.shift(UP * (baseline - LINE_GAP * cap - self._cap * size - text_baseline(part[0])))
            part.align_to(label, LEFT) if beside else part.set_x(line.get_x())
            baseline = text_baseline(part[-1])
            group.add(part)
        middle = (text_baseline(label[0]) + cap + baseline) / 2
        group.shift(UP * (body.center[1] + plan.height / 2 - plan.middles[i] - middle))
        return group.shift(RIGHT * ((plan.column_x + icon_room - label.get_left()[0]) if beside else (plan.x - group.get_x())))

    def _leader(self, i: int, plan: _Plan, piece: Mobject, block: Mobject) -> Line:
        """A line from the side of level ``i`` to its texts."""
        side = plan.x + self._half(sum(self._span(i)) / 2) * plan.width
        y = piece.get_y()
        return Line([side + LEADER_GAP, y, 0], [block.get_left()[0] - LEADER_GAP, y, 0], stroke_width=2.5, color=self.theme.color("dim"))

    def _rates(self, plan: _Plan, body: Region) -> list[VGroup]:
        """Per rate an arrow from one level's left side to the next one's, and the text beside it."""
        p, top = self.params, body.center[1] + plan.height / 2
        rates = []
        for i, words in enumerate(p.rate_texts()):
            start, end = (np.array([plan.x - self._half(y) * plan.width - 0.08, top - y * plan.height, 0.0]) for y in self._rate_ends(i))
            arrow = CurvedArrow(start, end, angle=TAU / 4, tip_length=0.15, stroke_width=3, color=self.theme.color("dim"))
            text = fit_text(words, math.inf, size=plan.sizes.text, color=p.rate_color, weight=BOLD, terms=False)
            middle = text_baseline(text[0]) + self._cap * plan.sizes.text / 2
            text.shift(RIGHT * (start[0] + 0.08 - RATE_GAP - text.get_right()[0]) + UP * ((start[1] + end[1]) / 2 - middle))
            rates.append(VGroup(arrow, text))
        return rates

    # ----- the shape (as shares of its width and height, y down from its top) --------------------

    @cached_property
    def _level_height(self) -> float:
        n = len(self.params.levels)
        return (1 - (n - 1) * LEVEL_GAP) / n

    def _span(self, i: int) -> tuple[float, float]:
        """Where level ``i`` begins and ends."""
        start = i * (self._level_height + LEVEL_GAP)
        return start, start + self._level_height

    @cached_property
    def _outline(self) -> tuple[list[float], list[float]]:
        """The corners of the shape's side: their y and the width there."""
        p = self.params
        if p.shape == "pyramid":
            return [0.0, 1.0], [0.0, 1.0]
        if p.widths == "equal":
            return [0.0, 1.0], [1.0, FUNNEL_END]
        shares = [max(level.value / p.levels[0].value, MIN_WIDTH) for level in p.levels]
        return [*(self._span(i)[0] for i in range(len(shares))), 1.0], [*shares, shares[-1]]

    def _half(self, y: float) -> float:
        """Half the width of the shape at ``y``."""
        return float(np.interp(y, *self._outline)) / 2

    def _rate_ends(self, i: int) -> tuple[float, float]:
        """Where the arrow of rate ``i`` starts and ends."""
        boundary, reach = self._span(i)[1] + LEVEL_GAP / 2, 0.3 * self._level_height
        return boundary - reach, boundary + reach

    # ----- layout --------------------------------------------------------------------------------

    def _plan(self, body: Region) -> _Plan:
        """The layout with texts of a comfortable (else a readable) size and the fewest of them beside
        the shape; of equal ones that with the largest texts, then the values under their labels."""
        p = self.params
        ways = [True]
        if any(self._values) and not any("\n" in level.label.strip() for level in p.levels):
            ways.append(False)
        share = self.comfortable / self._growth
        comfortable = _Sizes(*(max(share * size, least) for size, least in zip(self._wanted, self._floor)))
        for room in ((NARROWEST_BESIDE[p.shape], COLUMN_SHARES), (SLIMMEST, (WIDEST_COLUMN, *COLUMN_SHARES))):
            plans = [self._settled(body, _Style(stacked, *room), least) for stacked in ways for least in dict.fromkeys((comfortable, self._floor))]
            best = min(plans, key=lambda plan: (
                not self._is_readable(plan.sizes), plan.sizes.label < comfortable.label, len(plan.outside), -plan.sizes.label, not plan.style.stacked,
            ))
            if self._is_readable(best.sizes):
                return best
        log.warning(
            "scene '%s': the texts of the %d levels do not fit this frame at the readable size; shorten them or split the levels into two scenes",
            self.spec.id, len(p.levels),
        )
        return best

    def _settled(self, body: Region, style: _Style, smallest: _Sizes) -> _Plan:
        """The largest texts with which ``_try`` finds room, after those that do not fit on the shape at
        the ``smallest`` sizes have moved beside it. That narrows the shape, so others may follow; the
        texts of all narrower levels move too, so that they stand in one list."""
        outside: frozenset[int] = frozenset()
        n = len(self.params.levels)
        while misfits := {i for i, block in enumerate(self._try(body, outside, smallest, style).blocks) if block is None} - outside:
            outside |= frozenset(range(max(misfits) + 1) if self.params.shape == "pyramid" else range(min(misfits), n))
        plans = (self._try(body, outside, sizes, style) for sizes in self._sizes())
        return next(plan for plan in plans if None not in plan.blocks or plan.sizes.label < 2)

    def _try(self, body: Region, outside: frozenset[int], sizes: _Sizes, style: _Style) -> _Plan:
        """The widest shape beside which the ``outside`` texts and the rates have room at ``sizes``,
        with every text that fits."""
        n = len(self.params.levels)
        columns: list[tuple[float, float, dict[int, _Block | None]]] = []
        for share in style.columns if outside else (0.0,):
            blocks = {i: self._measure(i, share * body.width, sizes, style.stacked, outside) for i in outside}
            column = max((block.width for block in blocks.values() if block is not None), default=0.0)
            width = self._shape_width(body, outside, column, sizes)
            tallest = self._level_height * self._shape_height(body, width, style.narrowest if outside else NARROWEST)
            blocks = {i: block if block is not None and block.height * (1 + ROW_GAP) <= tallest else None for i, block in blocks.items()}
            columns.append((width, column, blocks))
        fewest = min(list(blocks.values()).count(None) for *_, blocks in columns)
        columns = [entry for entry in columns if list(entry[2].values()).count(None) == fewest]
        widest = max(width for width, *_ in columns)
        width, column, beside = next(entry for entry in columns if entry[0] >= NEAR_WIDEST * widest)
        height = self._shape_height(body, width, style.narrowest if outside else NARROWEST)
        blocks: list[_Block | None] = []
        middles: list[float] = []
        for i in range(n):
            block, middle = (beside[i], sum(self._span(i)) / 2 * height) if i in outside else self._inside(i, width, height, sizes, style.stacked)
            blocks.append(block)
            middles.append(middle)
        left = max([width / 2, *(half * width + room for half, room in self._rate_rooms(sizes))])
        right = max(width / 2, self._outside_half(outside) * width + COLUMN_GAP + column if outside else 0.0)
        is_even = abs(left - right) <= UNEVEN * width and max(left, right) <= body.width / 2
        x = body.center[0] + (0.0 if is_even else (left - right) / 2)
        return _Plan(sizes, style, width, height, x, blocks, middles, outside, x + self._outside_half(outside) * width + COLUMN_GAP)

    def _tallest(self, body: Region) -> float:
        """The largest height of the shape."""
        return min(body.height, len(self.params.levels) * TALLEST_LEVEL * self._growth)

    def _shape_height(self, body: Region, width: float, narrowest: float) -> float:
        """The height of a shape ``width`` wide, which is at least ``narrowest`` x that height."""
        return min(self._tallest(body), width / narrowest)

    def _shape_width(self, body: Region, outside: frozenset[int], column: float, sizes: _Sizes) -> float:
        """The widest the shape can be with the ``column`` of texts and the rates in ``body``."""
        lefts = [(0.5, 0.0), *self._rate_rooms(sizes)]
        rights = [(0.5, 0.0)] + ([(self._outside_half(outside), COLUMN_GAP + column)] if outside else [])
        widest = min((body.width - a - b) / (half_a + half_b) for half_a, a in lefts for half_b, b in rights)
        return max(min(widest, WIDEST[self.params.shape] * self._tallest(body)), 0.1)

    def _outside_half(self, outside: frozenset[int]) -> float:
        """Half the width of the widest level whose texts stand beside the shape."""
        return max((self._half(y) for i in outside for y in self._span(i)), default=0.0)

    def _rate_rooms(self, sizes: _Sizes) -> list[tuple[float, float]]:
        """Per rate half the shape's width where it stands, and the space it takes left of there."""
        texts = self.params.rate_texts()
        return [
            (self._half(self._rate_ends(i)[0]), RATE_GAP + measure_text(text, math.inf, size=sizes.text, weight=BOLD).width)
            for i, text in enumerate(texts)
        ]

    def _inside(self, i: int, width: float, height: float, sizes: _Sizes, stacked: bool) -> tuple[_Block | None, float]:
        """The texts of level ``i`` on its slice and the middle they stand at, as near the slice's
        centre of area as they fit; ``None`` when they do not fit."""
        (y0, y1), tall = self._span(i), self._level_height * height
        half0, half1 = self._half(y0) * width, self._half(y1) * width
        centre = tall * (half0 + 2 * half1) / (3 * (half0 + half1))
        widest = 2 * (max(half0, half1) - SIDE_PAD)
        for share in (1.0, 0.8, 0.65, 0.5, 0.38):
            block = self._measure(i, share * widest, sizes, stacked) if widest > 0 else None
            if block is None:
                break
            room = block.height / 2 + EDGE_PAD
            low, high = max(room, centre - OFF_CENTRE * tall), min(tall - room, centre + OFF_CENTRE * tall)
            needed = block.width / 2 + SIDE_PAD
            slope = (half1 - half0) / tall
            if abs(slope) > 1e-9:   # its narrow side's edge stays where the slice is wide enough
                reach = (needed - half0) / slope
                low, high = (max(low, reach + block.height / 2), high) if slope > 0 else (low, min(high, reach - block.height / 2))
            if low <= high and max(half0, half1) >= needed:
                return block, y0 * height + min(max(centre, low), high)
        return None, sum(self._span(i)) / 2 * height

    def _measure(self, i: int, wrap: float, sizes: _Sizes, stacked: bool, outside: frozenset[int] = frozenset()) -> _Block | None:
        """The texts of level ``i`` wrapped to ``wrap``, on the shape or in the column of the ``outside``
        ones; ``None`` when a word is wider or the value does not fit beside its label."""
        level, value = self.params.levels[i], self._values[i]
        cap = self._cap * sizes.label
        icon_room = self._icon_room(i, outside, cap)
        if wrap <= icon_room:
            return None
        indent = icon_room if i in outside else 0.0   # beside the shape the texts are left-aligned with the label
        label = measure_text(level.label, (wrap - icon_room) / WIDTH_SLACK, size=sizes.label, weight=BOLD, balance=True)
        line_width, height, fits = icon_room + label.width * WIDTH_SLACK, label.height, label.fits
        widths: list[float] = []
        lines: list[str] = []
        if value:
            number = measure_text(value, math.inf, size=sizes.label)
            if stacked:
                widths.append(indent + number.width)
                height += LINE_GAP * cap - self._descent * sizes.label + number.height
            else:
                line_width += VALUE_GAP * cap + number.width
                fits = fits and len(label.lines) == 1
        if level.text:
            text = measure_text(level.text, (wrap - indent) / WIDTH_SLACK, size=sizes.text, balance=True)
            widths.append(indent + text.width * WIDTH_SLACK)
            height += LINE_GAP * cap - self._descent * sizes.label + text.height
            fits, lines = fits and text.fits, text.lines
        width = max([line_width, *widths])
        return _Block("\n".join(label.lines), "\n".join(lines), width, height) if fits and width <= wrap * 1.001 else None

    def _icon_room(self, i: int, outside: frozenset[int], cap: float) -> float:
        """The width left of level ``i``'s label for an icon and the space beside it: its own, beside the
        shape that of any level there (the labels line up); ``cap``: height of a capital letter."""
        levels = self.params.levels
        return (ICON_HEIGHT + ICON_GAP) * cap if any(levels[k].icon for k in (outside if i in outside else [i])) else 0.0

    # ----- sizes ---------------------------------------------------------------------------------

    @cached_property
    def _values(self) -> list[str]:
        return self.params.value_texts()

    @cached_property
    def _cap(self) -> float:
        """Height of a capital letter, units per point."""
        return self.text("H", size=100).height / 100

    @cached_property
    def _descent(self) -> float:
        """How far letters reach below the baseline, units per point."""
        return measure_text("Ag", math.inf, size=100).height / 100 - self._cap

    @property
    def _growth(self) -> float:
        return self.portrait_growth if self.is_portrait else 1.0

    @cached_property
    def _wanted(self) -> _Sizes:
        """The font sizes when there is room."""
        return _Sizes(*(float(self.theme.size(size)) * self._growth for size in (self.params.label_size, self.params.text_size)))

    @cached_property
    def _floor(self) -> _Sizes:
        """The smallest readable ones (smaller only when asked for)."""
        return _Sizes(*(min(size, readable_size()) for size in self._wanted))

    def _is_readable(self, sizes: _Sizes) -> bool:
        return sizes.label >= self._floor.label and sizes.text >= self._floor.text

    def _sizes(self) -> Iterator[_Sizes]:
        """The font sizes to try: from the wanted ones down to the readable ones, then below those."""
        factor = 1.0
        while (sizes := _Sizes(*(max(size * factor, least) for size, least in zip(self._wanted, self._floor)))) != self._floor:
            yield sizes
            factor *= 0.94
        factor = 1.0
        while True:
            yield _Sizes(*(size * factor for size in self._floor))
            factor *= 0.94


def rate_text(above: float, below: float) -> str:
    """The share ``below / above`` as a percentage with at most one decimal (``13.3%``), or as many more
    as show how far it is from 0% or 100% where that is less than one percent (``0.46%``)."""
    percent = 100 * Decimal(repr(below)) / Decimal(repr(above))   # as typed: no float noise
    distance = min(percent, abs(percent - 100))
    decimals = 1 - distance.adjusted() if 0 < distance < 1 else 1
    with localcontext() as context:
        context.rounding = ROUND_HALF_UP
        return localized_number(f"{percent:,.{decimals}f}".rstrip("0").rstrip(".")) + "%"
