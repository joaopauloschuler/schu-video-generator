"""``stats``: two to six key numbers shown together, each counting up at its beat."""

import logging
import math
from collections.abc import Callable
from functools import cached_property
from typing import Any, NamedTuple

from pydantic import StrictInt

from vidgen.api import *

from .actions import dim_to
from .baselines import text_baseline
from .chart_numbers import UnchangedFloat
from .icon_grid import labelled_index
from .key_number import CHIP_GAP, CHIP_GAP_STACKED, KeyNumber, StatComparison

log = logging.getLogger("vidgen.scenes")

#: Space (units) between columns, between rows (usual, and at least),
#: and above a comparison row.
COLUMN_GAP, ROW_GAP, TIGHT_ROW_GAP, COMPARISON_GAP = 0.45, 0.75, 0.4, 0.28
#: The rows are spread over spare height up to this much space (units) between them.
WIDEST_ROW_GAP = 1.75
#: Space from the baseline of the numbers to the labels: units, and units per point of the number size.
LABEL_GAP, LABEL_GAP_PER_POINT = 0.12, 0.0028
#: Height of a label's icon and the space beside it, in capital letters of the label.
ICON_HEIGHT, ICON_GAP = 1.6, 0.6


class StatItem(SceneParams):
    """One number: ``{value, label, prefix?, suffix?, unit?, decimals?, icon?, color?, comparison?}``."""

    value: UnchangedFloat
    """The number shown."""
    label: TranslatableStr
    """What the number is, under it; each item needs a label of its own."""
    prefix: TranslatableStr = ""
    """Before the number, same size (e.g. '$')."""
    suffix: TranslatableStr = ""
    """After the number, same size (e.g. '%', 'x', 'M')."""
    unit: TranslatableStr = ""
    """After the number, smaller, on its baseline (e.g. 'ms', 'h')."""
    decimals: int | None = Field(default=None, ge=0, le=6)
    """Decimals shown (also while counting); default: what value and comparison need, as in `stat`."""
    icon: IconName | None = None
    """Optional icon beside the label."""
    color: ThemeColor | None = None
    """Color of this number; default: the scene's color."""
    comparison: StatComparison | None = None
    """Optional value to compare with: a number or {value, label, kind, word, delta, points_unit, better}."""

    @field_validator("label")
    @classmethod
    def _label_not_blank(cls, label: str) -> str:
        if not label.strip():
            raise ValueError("label is empty")
        return label


class _ItemNumber(KeyNumber):
    """The number of one item, with the colours of its scene."""

    def __init__(self, scene: "Stats", item: StatItem) -> None:
        self.params, self.theme, self.text = item, scene.theme, scene.text
        self._scene_params = scene.params

    @property
    def look(self) -> Any:
        return self._scene_params

    @property
    def number_color(self) -> str:
        return self.params.color or self._scene_params.color

    def unit_size(self, size: float) -> float:
        """As beside a large number, but not below the readable size (nor above the number's)."""
        return max(super().unit_size(size), min(size, readable_size()))

    @cached_property
    def _widths(self) -> list[tuple[float, float]]:
        """Units per point of the number with the space before its unit, and of the unit, for the
        first and the final value."""
        probe = 100.0
        lines = [self.value_line(value, probe) for value in {self.first_value(), self.params.value}]
        return [
            (line[0].width / probe + self.unit_gap, line[1].width / self.unit_size(probe)) if len(line) == 2 else (line[0].width / probe, 0.0)
            for line in lines
        ]

    def fitting_size(self, width: float) -> float:
        """The largest number size at which the first and the final value fit ``width``."""
        sizes = []
        for main, unit in self._widths:
            size = width / (main + unit * self.unit_ratio)
            if unit and self.unit_size(size) > super().unit_size(size):
                size = max(width - unit * readable_size(), 0.0) / main
            sizes.append(size)
        return min(sizes)


class _Plan(NamedTuple):
    """One candidate grid: its columns, their width and the font sizes every item shares."""

    cols: int
    cell_w: float
    number: float
    label: float
    comparison: float
    stacked: bool
    readable: bool


class _ComparisonMeasure(NamedTuple):
    """The widest comparison row and chip and the tallest row, side by side, in units per point."""

    width: float
    chip: float
    height: float


class _Cell(NamedTuple):
    """The parts of one item: the value line, the label (with its icon) and the comparison row."""

    value: VGroup
    label: VGroup
    comparison: VGroup | None

    def parts(self) -> list[VGroup]:
        return [part for part in self if part is not None]


@scene("stats")
class Stats(NarratedScene):
    """Item *i* (number counting up, label, comparison) appears at beat *i*, the heading with the
    first; with more items than beats they are spread evenly. A ``highlight`` adds a last step
    that dims the other items and gives the number the highlight color.

    Action targets: ``heading``, ``item<N>`` (1-based), ``item:<label>`` and ``value<N>`` (the
    number alone).
    """

    outro = 0.5
    target_patterns = ("heading", "item<N>", "item:<label>", "value<N>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), then ``item<N>``, ``item:<label>`` and ``value<N>`` per item."""
        items = [name for i, item in enumerate(params.items, start=1) for name in (f"item{i}", f"item:{item.label}", f"value{i}")]
        return (["heading"] if params.heading else []) + items

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per item, then the highlight."""
        steps = [RevealStep(f"item{i}") for i in range(1, len(params.items) + 1)]
        chosen = params.highlighted()
        return steps if chosen is None else [*steps, RevealStep(f"item{chosen + 1}", closing=True)]

    class Params(SceneParams):
        items: list[StatItem] = Field(min_length=2, max_length=6)
        """The numbers (2-6), {value, label, prefix, suffix, unit, decimals, icon, color, comparison}, one per step."""
        heading: TranslatableStr = ""
        """Optional heading, shown with the first number."""
        highlight: StrictInt | TextRef | None = None
        """Item (0-based index or label) the others are dimmed for in a last step."""
        count: bool = True
        """Count up to each value (from 0, or from the comparison value with kind: before); false: they fade in."""
        color: ThemeColor = "primary"
        """Color of the numbers (prefix, suffix and unit too)."""
        highlight_color: ThemeColor = "highlight"
        """Color of the highlighted number."""
        label_color: ThemeColor = "text"
        """Label color."""
        icon_color: ThemeColor = "primary"
        """Icon color."""
        comparison_color: ThemeColor = "dim"
        """Color of the comparison texts ('vs 12% last year')."""
        good_color: ThemeColor = "tertiary"
        """Change chip color when the change goes the better way."""
        bad_color: ThemeColor = "accent"
        """Change chip color when the change goes the worse way."""
        neutral_color: ThemeColor = "dim"
        """Change chip color for no change or better: neither."""
        heading_color: ThemeColor = "text"
        """Heading color."""
        size: ThemeSize | None = None
        """Size of every number; default 3x the theme's title size (reduced together to fit)."""
        label_size: ThemeSize = "body"
        """Label text size (all labels are reduced together, not below the readable minimum, when space is short)."""
        comparison_size: ThemeSize = "caption"
        """Comparison text size (reduced as the labels)."""
        heading_size: ThemeSize = "heading"
        """Heading text size."""

        @model_validator(mode="after")
        def _labels(self) -> SceneParams:
            labels = [item.label for item in self.items]
            for i, label in enumerate(labels):
                if label in labels[:i]:
                    raise ValueError(f"items: label {label!r} is used twice")
            self.highlighted()
            return self

        def highlighted(self) -> int | None:
            """Index of the ``highlight`` item."""
            return None if self.highlight is None else labelled_index(self.highlight, [item.label for item in self.items], "highlight")

    #: Default number size relative to the theme's ``title`` size.
    value_scale = 3.0
    #: The numbers take at most this share of their column.
    column_share = 0.9
    #: The labels are reduced while a number is less than this many times their size; at the readable
    #: size they may keep the second share.
    dominance, least_dominance = 2.6, 1.5
    #: Of the grids whose numbers are at least this share of the largest possible, the one with the
    #: fewest empty places is taken.
    near_best = 0.6
    #: Opacity of the other items when one is highlighted (as ``icon_grid``'s).
    dimmed_opacity = 0.55
    #: In a vertical frame the labels and comparisons grow by this factor (as ``icon_grid``'s).
    portrait_growth = 1.3

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        first: list[Target] = []
        if p.heading:
            heading = chart_title(p.heading, size=p.heading_size, color=p.heading_color, area=body)
            body = body.below(heading, gap=0.7 if self.is_portrait else 0.6)
            first.append(self.target("heading", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)]))
        numbers = [_ItemNumber(self, item) for item in p.items]
        cells, size = self._layout(body, numbers)
        finals, starts = [cell.value.copy() for cell in cells], [number.first_value() for number in numbers]
        items: list[Target] = []
        values: list[Target] = []

        def bring_in(i: int) -> list[Animation]:
            """Item ``i``, without the parts an action has shown already."""
            value, *texts = cells[i].parts()
            anims = [AnimationGroup(*entering) for entering in [self.entrance(values[i])] if entering]
            anims += [FadeIn(part, shift=UP * 0.15) for part in texts if not self.on_screen_parts(part)]
            return [LaggedStart(*anims, lag_ratio=0.25)] if anims else []

        def count(i: int) -> list[Animation]:
            return numbers[i].value_entrance(cells[i].value, finals[i], starts[i], size)

        for i, (item, cell) in enumerate(zip(p.items, cells)):
            items.append(self.target([f"item{i + 1}", f"item:{item.label}"], VGroup(*cell.parts()), entrance=lambda i=i: bring_in(i)))
            values.append(self.target(f"value{i + 1}", cell.value, entrance=lambda i=i: count(i)))
            if starts[i] != item.value:   # registered at full look; until its entrance it shows the start value
                numbers[i].show_value(cell.value, numbers[i].value_line(starts[i], size), finals[i].get_top(), finals[i].get_x())

        def show(i: int) -> list[Animation]:
            anims = [a for t in ([*first, items[i]] if i == 0 else [items[i]]) for a in self.entrance(t)]
            return anims if not self.is_shown(items[i]) else anims + bring_in(i)

        steps: list[Callable[[], list[Animation]]] = [lambda i=i: show(i) for i in range(len(items))]
        chosen = p.highlighted()
        if chosen is not None:
            steps.append(lambda: self._focus(items, values, chosen))
        self.reveal(steps, fraction=0.75, cap=2.0, closing=0 if chosen is None else 1)
        self.finish()

    def _focus(self, items: list[Target], values: list[Target], chosen: int) -> list[Animation]:
        """The highlight step: the other items dim, the chosen number takes the highlight colour."""
        color = self.theme.color(self.params.highlight_color)
        dimmed = [dim_to(t, part, self.dimmed_opacity) for i, t in enumerate(items) if i != chosen for part in self.on_screen_parts(t)]
        return dimmed + [part.animate.set_color(color) for part in self.on_screen_parts(values[chosen])]

    # ----- layout --------------------------------------------------------------------------------

    def _layout(self, body: Region, numbers: list[_ItemNumber]) -> tuple[list[_Cell], float]:
        """The items placed in ``body`` with their final values, and the font size of the numbers.

        In each row the numbers, the labels and the comparisons stand on common baselines; a last
        row with fewer items is centred and the rows are spread over spare height."""
        plan = self._best(self._plans(body, numbers), is_wide=body.width > 1.3 * body.height)
        n = len(numbers)
        cells = [self._cell(number, plan) for number in numbers]
        rows = [range(start, min(start + plan.cols, n)) for start in range(0, n, plan.cols)]
        blocks = []
        for row in rows:
            self._align([cells[i] for i in row], numbers[row.start:row.stop], plan.number)
            for k, i in enumerate(row):
                x = (k - (len(row) - 1) / 2) * (plan.cell_w + COLUMN_GAP)
                for part in cells[i].parts():
                    part.set_x(x)
            blocks.append(VGroup(*[part for i in row for part in cells[i].parts()]))
        spare = body.height - sum(block.height for block in blocks)
        gap = min(max(spare / (len(rows) + 1), ROW_GAP), max(spare / max(len(rows) - 1, 1), TIGHT_ROW_GAP), WIDEST_ROW_GAP)
        grid = VGroup(*blocks)
        for above, below in zip(blocks, blocks[1:]):
            below.shift(UP * (above.get_bottom()[1] - gap - below.get_top()[1]))
        height, off_centre = grid.height, grid.get_x()
        place(grid, body, max_scale=1.0)
        scale = grid.height / height
        grid.shift(RIGHT * off_centre * scale)   # centred by the columns, not by the ink
        if not plan.readable or scale < 0.95:
            log.warning(
                "scene '%s': the %d numbers do not fit this frame at the readable size; shorten the labels or split them into two scenes",
                self.spec.id, n,
            )
        return cells, plan.number * scale

    def _cell(self, number: _ItemNumber, plan: _Plan) -> _Cell:
        """The parts of one item at the sizes of ``plan``, not placed."""
        p, item = self.params, number.params
        cap = self._cap_per_point * plan.label
        words = fit_text(item.label, self._label_width(item, plan.cell_w, cap), size=plan.label, color=p.label_color, balance=True)
        label = VGroup(words)
        if item.icon:
            drawing = icon(item.icon, color=p.icon_color, height=ICON_HEIGHT * cap, theme=self.theme)
            middle = (text_baseline(words[0]) + cap + text_baseline(words[-1])) / 2
            label.add(drawing.next_to(words, LEFT, buff=ICON_GAP * cap).set_y(middle))
        row = None
        if item.comparison is not None:
            row = number.comparison_row(plan.cell_w, plan.comparison, plan.stacked)
            if len(row) == 2 and not plan.stacked:
                row[1].shift(UP * (text_baseline(row[0][-1]) - text_baseline(row[1][0])))
        return _Cell(number.value_line(item.value, plan.number), label, row)

    def _align(self, cells: list[_Cell], numbers: list[_ItemNumber], size: float) -> None:
        """Put the parts of one row's cells under each other, on common baselines (the first line of
        the labels, the change chips or, without one, the comparison texts)."""
        def on_line(parts: list[VGroup], baselines: list[float], top: float) -> float:
            """Shift ``parts`` onto one baseline, the highest one's top at ``top``; their lowest bottom."""
            line = top - max(part.get_top()[1] - y for part, y in zip(parts, baselines))
            for part, y in zip(parts, baselines):
                part.shift(UP * (line - y))
            return min(part.get_bottom()[1] for part in parts)

        values = [cell.value for cell in cells]
        on_line(values, [number.baseline(line) for number, line in zip(numbers, values)], 0.0)
        bottom = numbers[0].baseline(values[0]) - LABEL_GAP_PER_POINT * size
        labels = [cell.label for cell in cells]
        bottom = on_line(labels, [text_baseline(label[0][0]) for label in labels], bottom - self._grown(LABEL_GAP))
        rows = [cell.comparison for cell in cells if cell.comparison is not None]
        if rows:   # row[0]: the chip, whose last part is its text, or (delta: none) the words
            texts = [row[0][-1] if len(row) == 2 else row[0][0] for row in rows]
            on_line(rows, [text_baseline(text) for text in texts], bottom - self._grown(COMPARISON_GAP))

    @cached_property
    def _cap_per_point(self) -> float:
        """Height of a capital letter, units per point."""
        return self.text("H", size=100).height / 100

    def _grown(self, value: float) -> float:
        """``value``, :attr:`portrait_growth` x larger in a vertical frame."""
        return value * (self.portrait_growth if self.is_portrait else 1.0)

    # ----- sizes ---------------------------------------------------------------------------------

    def _best(self, plans: list[_Plan], is_wide: bool) -> _Plan:
        """The readable plan with the largest numbers; of those within :attr:`near_best` of it the
        one with the fewest empty places, and more than one column in a wide room."""
        plans = [plan for plan in plans if plan.readable] or plans
        n, largest = len(self.params.items), max(plan.number for plan in plans)
        near = [plan for plan in plans if plan.number >= self.near_best * largest]
        return min(near, key=lambda plan: (is_wide and plan.cols == 1, -n % plan.cols, -plan.number))

    def _wanted_size(self) -> float:
        """The size of the numbers when there is room."""
        given = self.params.size
        return self.value_scale * float(self.theme.size("title")) if given is None else float(self.theme.size(given))

    def _plans(self, body: Region, numbers: list[_ItemNumber]) -> list[_Plan]:
        """A plan for every number of columns."""
        wanted = self._wanted_size()
        lines = [number.value_line(number.params.value, wanted) for number in numbers]
        above = max(line.get_top()[1] - number.baseline(line) for number, line in zip(numbers, lines)) / wanted
        size = self._grown(float(self.theme.size(self.params.comparison_size)))
        rows = [number.comparison_row(math.inf, size) for number in numbers if number.params.comparison is not None]
        measure = _ComparisonMeasure(
            width=max((row.width - CHIP_GAP for row in rows), default=0.0) / size,
            chip=max((row[0].width for row in rows if len(row) == 2), default=0.0) / size,
            height=max((row.height for row in rows), default=0.0) / size,
        )
        plans = []
        for cols in range(1, len(numbers) + 1):
            cell_w = (body.width - (cols - 1) * COLUMN_GAP) / cols
            by_width = min(wanted, *(number.fitting_size(cell_w * self.column_share) for number in numbers))
            plans.append(self._plan(body.height, numbers, cols, cell_w, by_width, above + LABEL_GAP_PER_POINT, measure))
        return plans

    def _plan(
        self, height: float, numbers: list[_ItemNumber], cols: int, cell_w: float, by_width: float, per_point: float, measure: _ComparisonMeasure
    ) -> _Plan:
        """The sizes for ``cols`` columns of ``cell_w`` in ``height``: numbers of at most ``by_width``
        points, which take ``per_point`` units of height a point, and texts reduced until they fit and
        the numbers stand out (below the readable size only when they do not fit at it)."""
        count = math.ceil(len(numbers) / cols)
        label, comparison = (self._grown(float(self.theme.size(size))) for size in (self.params.label_size, self.params.comparison_size))
        floors = min(label, readable_size()), min(comparison, readable_size())
        while True:
            stacked = measure.width * comparison + CHIP_GAP > cell_w
            heights = [self._texts_height(numbers[i:i + cols], cell_w, label, comparison, stacked, measure) for i in range(0, len(numbers), cols)]
            readable = label >= floors[0] and comparison >= floors[1]
            at_floor = label <= floors[0] and comparison <= floors[1]
            large_enough = min((self.least_dominance if at_floor else self.dominance) * label, self._wanted_size())
            roomy, tight = ((height - sum(heights) - (count - 1) * gap) / (count * per_point) for gap in (ROW_GAP, TIGHT_ROW_GAP))
            number = min(by_width, max(roomy, min(tight, large_enough)) if at_floor else roomy)
            fits = number >= large_enough
            if fits or label < 6:
                return _Plan(cols, cell_w, max(number, 2.0), label, comparison, stacked, fits and readable)
            label, comparison = (size * 0.97 if at_floor else max(size * 0.93, floor) for size, floor in zip((label, comparison), floors))

    def _texts_height(
        self, numbers: list[_ItemNumber], cell_w: float, label: float, comparison: float, stacked: bool, measure: _ComparisonMeasure
    ) -> float:
        """The height of one row's labels and comparisons at these font sizes, with the gaps above
        them; infinite when a word or a chip is wider than ``cell_w``."""
        cap = self._cap_per_point * label
        blocks = [measure_text(n.params.label, self._label_width(n.params, cell_w, cap), size=label) for n in numbers]
        height = self._grown(LABEL_GAP) + max(block.height for block in blocks)
        compared = [n for n in numbers if n.params.comparison is not None]
        if compared:
            height += self._grown(COMPARISON_GAP) + measure.height * comparison
        if compared and stacked:
            words = [measure_text(n.comparison_words(), cell_w, size=comparison) for n in compared]
            blocks += words
            height += CHIP_GAP_STACKED + max(block.height for block in words)
        return height if all(block.fits for block in blocks) and measure.chip * comparison <= cell_w else math.inf

    @staticmethod
    def _label_width(item: StatItem, cell_w: float, cap: float) -> float:
        """The width left for the label beside its icon; ``cap``: height of a capital letter."""
        return max(cell_w - ((ICON_HEIGHT * 1.2 + ICON_GAP) * cap if item.icon else 0.0), 0.1)
