"""The ``labels:`` of an ``image`` scene: names in columns beside the picture, or in rows above and
below it in a vertical frame, each joined to its part of the picture by a line. The layout
functions work on boxes and points, without mobjects."""

import logging
from collections.abc import Callable, Sequence
from itertools import combinations
from typing import Annotated, Any, Literal, NamedTuple

import numpy as np

from vidgen.api import *
from vidgen.layout import text_baseline

from .cell import _spread, _untangle

log = logging.getLogger("vidgen.scenes")

Fraction = Annotated[float, Field(ge=0, le=1)]
Point = tuple[float, float]

#: Widest a column of labels is, as a share of the room's width.
COLUMN_SHARE = 0.26
#: Widths a label above or below the picture wraps to, as shares of the room's width: the first that fits.
ROW_SHARES = (0.46, 0.3)
#: Most rows above, and below, the picture.
MAX_ROWS = 2
#: Least height left to the picture between the rows, as a share of the room's.
PICTURE_SHARE = 0.4
#: Space (units) between the picture and its labels, between labels above one another, and side by side.
PICTURE_GAP, STACK_GAP, SIDE_GAP = 0.45, 0.22, 0.45
#: Space (units) between a label and the start of its line.
TEXT_GAP = 0.1
DOT_RADIUS = 0.08
#: Stroke widths of a line and, behind it and the dot, of their edge in the background colour.
LINE_WIDTH, EDGE_WIDTH = 2.5, 8.0


class ImageLabel(SceneParams):
    """The name of one part of the picture: ``{text, at, side?}``."""

    text: TranslatableStr
    """The name (a few words; long ones wrap)."""
    at: tuple[Fraction, Fraction]
    """[x, y] of the part in 0-1 of the picture as shown (0,0 = top left)."""
    side: Literal["left", "right"] | None = None
    """Column it stands in; default: the nearer one, both kept about equally long. Not used in a vertical frame, where labels stand above and below."""

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("a label's text must not be blank")
        return text


class LabelLayout(NamedTuple):
    """Where the picture and its labels go."""

    picture: Region
    boxes: list[Region]
    """The place of each label's text."""
    lines: list[tuple[Point, Point]]
    """Each label's line, from its text to its point of the picture."""
    tangled: bool
    """Whether a line still crosses another one or a text."""


class LabelledPicture(NamedTuple):
    """The labels drawn around the place of the picture; ``bottom``: the lowest edge of them all."""

    picture: Region
    labels: list[VGroup]
    bottom: float


# ----- layout: boxes and points ------------------------------------------------------------------------


def column_sides(labels: Sequence[ImageLabel]) -> list[int]:
    """The column of each label, -1 (left) or 1 (right): its ``side``, else the nearer one; those
    nearest the middle change over until the columns differ by at most one label."""
    sides = [{"left": -1, "right": 1}[label.side] if label.side else (-1 if label.at[0] < 0.5 else 1) for label in labels]
    while abs(sum(sides)) > 1:
        fuller = 1 if sum(sides) > 0 else -1
        free = [i for i, label in enumerate(labels) if label.side is None and sides[i] == fuller]
        if not free:
            break
        sides[min(free, key=lambda i: abs(labels[i].at[0] - 0.5))] = -fuller
    return sides


def column_layout(room: Region, aspect: float, at: Sequence[Point], sides: Sequence[int], sizes: Sequence[Point]) -> LabelLayout | None:
    """The picture (of ``aspect``, width / height) with a column of labels at each side that has
    some; ``at``: the parts they name (fractions of the picture), ``sizes``: their texts' widths and
    heights. ``None`` when a column is too tall."""
    columns = {side: [i for i, s in enumerate(sides) if s == side] for side in (-1, 1)}
    if any(sum(sizes[i][1] + STACK_GAP for i in column) - STACK_GAP > room.height for column in columns.values()):
        return None
    left, right = (max((sizes[i][0] + PICTURE_GAP for i in columns[side]), default=0.0) for side in (-1, 1))
    width = min(room.width - left - right, room.height * aspect)
    x0 = room.center[0] - (left + width + right) / 2 + left
    picture = _around(x0 + width / 2, room.center[1], width, width / aspect)
    points = _points(picture, at)
    boxes: dict[int, Region] = {}
    for side, column in columns.items():
        edge = picture.x0 - PICTURE_GAP if side < 0 else picture.x1 + PICTURE_GAP

        def place(order: list[int]) -> dict[int, Region]:
            ys = _along([points[i][1] for i in order], [sizes[i][1] for i in order], STACK_GAP, room.y0, room.y1)
            return {i: _around(edge + side * sizes[i][0] / 2, y, *sizes[i]) for i, y in zip(order, ys)}

        boxes |= _untangled(sorted(column, key=lambda i: points[i][1]), place, points, _from_side)
    return _layout(picture, boxes, points, _from_side)


def row_layout(room: Region, aspect: float, at: Sequence[Point], sizes: Sequence[Point]) -> LabelLayout | None:
    """:func:`column_layout` with the labels in at most :data:`MAX_ROWS` rows above and below the
    picture instead: near the part they name, on the other side where that saves a row. ``None``
    when they need more rows or leave the picture too little height."""

    def width_of(row: list[int]) -> float:
        return sum(sizes[i][0] + SIDE_GAP for i in row) - SIDE_GAP

    def rows_needed(group: list[int]) -> int:
        ordered = sorted(group, key=lambda i: at[i][0])
        rows = min(len(group), 1)
        while rows < len(group) and any(width_of(ordered[k::rows]) > room.width for k in range(rows)):
            rows += 1
        return rows

    groups = {side: [i for i, (_, y) in enumerate(at) if (y <= 0.5) == (side > 0)] for side in (-1, 1)}
    for side in (-1, 1):
        while (rows := rows_needed(groups[side])) > 1:
            mover = min(groups[side], key=lambda i: abs(at[i][1] - 0.5))
            if rows_needed([*groups[-side], mover]) >= rows:
                break
            groups[side].remove(mover)
            groups[-side].append(mover)
    counts = {side: rows_needed(group) for side, group in groups.items()}
    if max(counts.values()) > MAX_ROWS:
        return None
    tall = {side: max((sizes[i][1] for i in group), default=0.0) for side, group in groups.items()}
    below, above = (counts[side] * (tall[side] + STACK_GAP) - STACK_GAP + PICTURE_GAP if groups[side] else 0.0 for side in (-1, 1))
    height = min(room.height - below - above, room.width / aspect)
    if height < min(room.width / aspect, room.height * PICTURE_SHARE):
        return None
    y0 = room.center[1] - (below + height + above) / 2 + below
    picture = _around(room.center[0], y0 + height / 2, height * aspect, height)
    points = _points(picture, at)
    boxes: dict[int, Region] = {}
    for side, group in groups.items():
        edge = picture.y0 - PICTURE_GAP if side < 0 else picture.y1 + PICTURE_GAP

        def place(order: list[int]) -> dict[int, Region] | None:
            rows = [order[k::counts[side]] for k in reversed(range(counts[side]))]   # nearest the picture first
            if any(width_of(row) > room.width for row in rows):
                return None
            spots: dict[int, np.ndarray] = {}
            for n, row in enumerate(rows):
                y = edge + side * (tall[side] / 2 + n * (tall[side] + STACK_GAP))
                xs = _along([points[i][0] for i in row], [sizes[i][0] for i in row], SIDE_GAP, room.x0, room.x1)
                spots |= {i: np.array([x, y, 0.0]) for i, x in zip(row, xs)}
            pad = (SIDE_GAP - 0.1) / 2   # `_untangle` leaves 0.1 between the boxes it moves
            padded = [[(i, np.array([*points[i], 0.0]), sizes[i][0] + 2 * pad, sizes[i][1]) for i in row] for row in rows]
            _untangle(padded, spots, room.x0 - pad, room.x1 + pad)
            return {i: _around(float(x), float(y), *sizes[i]) for i, (x, y, _) in spots.items()}

        boxes |= _untangled(sorted(group, key=lambda i: points[i][0]), place, points, _from_edge)
    return _layout(picture, boxes, points, _from_edge)


def _around(x: float, y: float, width: float, height: float) -> Region:
    return Region(x - width / 2, y - height / 2, x + width / 2, y + height / 2)


def _points(picture: Region, at: Sequence[Point]) -> list[Point]:
    return [(area.x0, area.y0) for area in (callout_area(xy, picture) for xy in at)]


def _along(values: Sequence[float], sizes: Sequence[float], gap: float, lo: float, hi: float) -> list[float]:
    """Places for items of ``sizes``, in this order and ``gap`` apart, near the sorted ``values``.
    Each value is first moved into the part of ``lo`` .. ``hi`` that the other items leave it, so that
    ``_spread`` keeps them all inside."""
    wanted = []
    for k, value in enumerate(sorted(values)):
        lowest = lo + sum(sizes[:k]) + k * gap + sizes[k] / 2
        highest = hi - sum(sizes[k + 1:]) - (len(sizes) - 1 - k) * gap - sizes[k] / 2
        wanted.append(min(max(value, lowest), highest))
    return _spread(wanted, list(sizes), gap, lo, hi)


#: The places of one side's labels in this order; ``None`` when a row of them is too wide.
Place = Callable[[list[int]], "dict[int, Region] | None"]
#: Where a label's line starts: (its text's box, the point it goes to) -> the start.
Start = Callable[[Region, Point], Point]


def _from_side(box: Region, point: Point) -> Point:
    """From the middle of the side of ``box`` that faces ``point`` (a column)."""
    return (box.x1 + TEXT_GAP if box.x1 < point[0] else box.x0 - TEXT_GAP, float(box.center[1]))


def _from_edge(box: Region, point: Point) -> Point:
    """From the place on the edge of ``box`` that is nearest ``point`` (a row)."""
    return (min(max(point[0], box.x0), box.x1), box.y1 + TEXT_GAP if box.y1 < point[1] else box.y0 - TEXT_GAP)


def _untangled(order: list[int], place: Place, points: Sequence[Point], start: Start) -> dict[int, Region]:
    """``place(order)``, the places of one side's labels, after two labels whose lines are tangled, or
    whose line runs over the other's dot, have changed places, again and again until none do; at worst
    the places with the fewest tangles, then the fewest dots run over. The first ``order`` must have
    places."""

    def faults(boxes: dict[int, Region]) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
        return _tangled_pairs(boxes, points, start), _dots_run_over(boxes, points, start)

    best = boxes = place(order) or {}
    tangled, over = faults(boxes)
    fewest = len(tangled), len(over)
    for n in range(len(order) ** 2):
        pairs = tangled or over
        if not pairs:
            break
        one, other = pairs[n % len(pairs)]
        swapped = [{one: other, other: one}.get(i, i) for i in order]
        boxes = place(swapped)
        if boxes is None:
            continue
        order, (tangled, over) = swapped, faults(boxes)
        if (len(tangled), len(over)) < fewest:
            best, fewest = boxes, (len(tangled), len(over))
    return best


def _dots_run_over(boxes: dict[int, Region], points: Sequence[Point], start: Start) -> list[tuple[int, int]]:
    """The labels of which one's line runs over the other's dot, which then seems to be its part;
    labels of (nearly) the same part do not count."""

    def runs_over(i: int, j: int) -> bool:
        a, b, dot = (np.array(p) for p in (start(boxes[i], points[i]), points[i], points[j]))
        along = min(max(float(np.dot(dot - a, b - a) / np.dot(b - a, b - a)), 0.0), 1.0)
        return bool(np.linalg.norm(a + along * (b - a) - dot) < DOT_RADIUS and np.linalg.norm(b - dot) > 2 * DOT_RADIUS)

    return [(i, j) for i, j in combinations(boxes, 2) if runs_over(i, j) or runs_over(j, i)]


def _tangled_pairs(boxes: dict[int, Region], points: Sequence[Point], start: Start) -> list[tuple[int, int]]:
    """The labels whose lines cross each other or each other's texts."""
    lines = {i: (start(box, points[i]), points[i]) for i, box in boxes.items()}

    def hits(line: tuple[Point, Point], box: Region) -> bool:   # what passes through a box crosses a diagonal
        return _cross(line, ((box.x0, box.y0), (box.x1, box.y1))) or _cross(line, ((box.x0, box.y1), (box.x1, box.y0)))

    return [(i, j) for i, j in combinations(boxes, 2) if _cross(lines[i], lines[j]) or hits(lines[i], boxes[j]) or hits(lines[j], boxes[i])]


def _cross(one: tuple[Point, Point], other: tuple[Point, Point]) -> bool:
    """Whether two segments cross (touching with an end does not count)."""

    def turn(a: Point, b: Point, c: Point) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    (a, b), (c, d) = one, other
    return max(turn(a, b, c) * turn(a, b, d), turn(c, d, a) * turn(c, d, b)) < -1e-9


def _layout(picture: Region, boxes: dict[int, Region], points: Sequence[Point], start: Start) -> LabelLayout:
    ordered = [boxes[i] for i in range(len(points))]
    return LabelLayout(picture, ordered, [(start(box, point), point) for box, point in zip(ordered, points)], bool(_tangled_pairs(boxes, points, start)))


# ----- drawing -----------------------------------------------------------------------------------------


def label_picture(scene: NarratedScene, labels: Sequence[ImageLabel], size: str | float, room: Region, aspect: float) -> LabelledPicture:
    """The ``labels`` drawn at the largest common font size, at most ``size``, at which they fit in
    ``room`` with a picture of ``aspect``, and the place that leaves the picture."""
    at = [label.at for label in labels]
    sides = column_sides(labels)
    aligned = ["center" if scene.is_portrait else "right" if side < 0 else "left" for side in sides]
    shares = ROW_SHARES if scene.is_portrait else (COLUMN_SHARE,)
    widths = [room.width * share for share in shares]

    def arrange(sizes: list[Point]) -> LabelLayout | None:
        return row_layout(room, aspect, at, sizes) if scene.is_portrait else column_layout(room, aspect, at, sides, sizes)

    def fitted(points: float) -> tuple[list[Any], LabelLayout] | None:
        """The texts and their layout at this font size, wrapped to the first width that leaves no
        lines tangled, or else to the first that fits."""
        found = None
        for width in widths:
            measured = [measure_text(label.text, width, size=points) for label in labels]
            if not all(m.fits for m in measured) or arrange([(m.width, m.height) for m in measured]) is None:
                continue
            texts = [fit_text(label.text, width, size=points, align=align) for label, align in zip(labels, aligned)]
            layout = arrange([(text.width, text.height) for text in texts])
            if layout is not None and (found is None or not layout.tangled):
                found = texts, layout
            if found is not None and not found[1].tangled:
                break
        return found

    asked = font_size = float(scene.theme.size(size))
    floor = readable_size()
    while (found := fitted(font_size)) is None:
        font_size = max(font_size * 0.93, floor) if font_size > floor else font_size * 0.93
        if font_size < 2:
            raise VidgenError(f"scene '{scene.spec.id}': the labels do not fit beside the picture; shorten them or show fewer")
    texts, layout = found
    if font_size < min(asked, floor) * 0.999:
        log.warning("scene '%s': the labels do not fit beside the picture at the readable size; shorten them or show fewer", scene.spec.id)
    if layout.tangled:
        remedy = "shorten the labels or show fewer" if scene.is_portrait else "change or remove a label's side"
        log.warning("scene '%s': a label's line crosses another one or a text; %s", scene.spec.id, remedy)
    drawn = [_draw(scene, text, font_size, box, *line) for text, box, line in zip(texts, layout.boxes, layout.lines)]
    return LabelledPicture(layout.picture, drawn, min(layout.picture.y0, *(box.y0 for box in layout.boxes)))


def _draw(scene: NarratedScene, text: Any, text_size: float, box: Region, start: Point, point: Point) -> VGroup:
    """``VGroup(dot, line, text)``; an edge in the background colour sets the dot and the line off
    from the picture (a background stroke, which ``highlight`` does not repaint)."""
    color = scene.theme.color("text")
    dot = Dot([*point, 0], radius=DOT_RADIUS, color=color)
    line = plot_draw.leader(start, point, color, width=LINE_WIDTH, buff=DOT_RADIUS)
    for mark in (dot, line):
        mark.set_stroke(scene.theme.background, width=EDGE_WIDTH, background=True)
    # centred between the top of its first line's capitals and its last baseline: labels side by side line up
    capital = scene.text("H", size=text_size).height
    middle = (text_baseline(text[0]) + capital + text_baseline(text[-1])) / 2
    text.shift([box.center[0] - text.get_x(), box.center[1] - middle, 0])
    return VGroup(dot, line, text).set_z_index(1)
