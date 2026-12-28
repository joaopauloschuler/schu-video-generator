"""The way of an arrow that joins two areas of the frame (the ``connect`` action): which route it
takes around what stands between them, its points, and where its label goes. No mobjects.

:func:`plan_link` picks a :class:`Route` and the label's place once; :func:`route_points` draws the
route between the areas as they are, so a link keeps it while its ends move.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product
from typing import Literal

import numpy as np

from vidgen.api import *

RouteKind = Literal["straight", "curved", "side"]
#: What an author asks for.
RouteWish = Literal["auto", "straight", "curved", "side"]

#: Room (units) between an area and the end of the arrow.
END_GAP = 0.1
#: The four sides an arrow can leave and enter by, as directions.
RIGHT, UP, LEFT, DOWN = (1, 0), (0, 1), (-1, 0), (0, -1)
SIDES = (RIGHT, UP, LEFT, DOWN)
#: How far a curve goes straight out of a side before it turns: shares of the distance between its
#: ends, and at least so many units.
REACHES, SHORTEST_REACH = (0.35, 0.5, 0.75, 1.1), (0.25, 0.45, 0.65, 0.9, 1.6)
#: A shorter arrow (units) is hard to see: ``auto`` looks for a longer way.
READABLE_LENGTH = 0.9
#: A curve whose middle is off the straight line by less than this share of its length looks straight.
VISIBLE_BEND = 0.1
#: A curve starts and ends with a straight piece this long (units), as long as a head: it points straight at its side.
LEAD = 0.28
#: Steps of a path, and room (units) it keeps from other boxes where it can.
STEPS, CLEARANCE = 48, 0.12
#: A side route: the least room (units) between the outermost end and the line beside it (hardly more than a head),
#: that room where it is free, the radius of its corners, and the length of a step (its corners need closer points
#: than a curve).
LEAST_REACH, SIDE_REACH, RADIUS, SIDE_STEP = 0.4, 0.56, 0.18, 0.04
#: Room (units) between that line and a box it passes.
SIDE_CLEARANCE = 0.22
#: How far (units) a side route may go into the margin of the bounds (text may not), and what each unit costs;
#: what each unit costs that is missing to ``SIDE_REACH``.
SPILL, SPILLED, NARROW = 0.3, 2.0, 8.0
#: Two areas share a column when the narrower one has this share of its width in common with the other,
#: and at most this share of its height.
COLUMN_WIDTH, COLUMN_HEIGHT = 0.5, 0.2
#: What another route than beside the column costs ``auto`` there: less than a box run through.
NOT_BESIDE = 4.0
#: Where along the line of a side route its label may stand, and the room (units) between the two (more than ``CLEARANCE``).
SIDE_SPOTS, SIDE_LABEL_GAP = (0.5, 0.44, 0.56, 0.38, 0.62, 0.32, 0.68, 0.26, 0.74, 0.2, 0.8, 0.14, 0.86), 0.13
#: The cost of a label beyond a corner of that line.
AT_CORNER = 4.5
#: Costs: a box run through (or covered by the label) and each unit inside it, one passed too closely,
#: each unit it goes out of the bounds, the units missing to a readable length (squared), a unit of length, a
#: radian of turning and the tightest bend (per unit of 1 / radius).
CROSSED, INSIDE, CLOSE, OUTSIDE, SHORT, LENGTH, TURN, TIGHT = 8.0, 2.0, 0.6, 12.0, 10.0, 0.15, 0.12, 0.3
#: The cost of a label that does not sit on its arrow, and of each unit between it and the middle.
BESIDE, APART = 1.0, 0.8
#: Where along the arrow its label may sit on it, and the length (units) that shows on each side then, up to
#: ``CLEARANCE`` from the label.
ON_PATH, SHOWS = (0.5, 0.42, 0.58, 0.34, 0.66), 0.33
#: How many of the best routes are tried with the label.
TRIED = 16
#: Distances (units) tried between the arrow's middle and a label beside it.
LABEL_GAPS = (0.15, 0.35, 0.7, 1.2)


@dataclass(frozen=True)
class Route:
    """How an arrow runs: ``sides`` it leaves the first area and enters the second by (``None``: on
    the line between their centres) and how far a curve goes out from them first (``reach``;
    ``is_level``: both ends go out to one line, that far beyond the one that stands further out).
    ``side``: out to a line ``reach`` beyond the outermost end, along it and back, with round corners;
    ``levels``: where on their side it leaves and enters (shares of the side, from its low end)."""

    kind: RouteKind
    sides: tuple[tuple[int, int], tuple[int, int]] | None = None
    reach: float = 0.0
    is_level: bool = False
    levels: tuple[float, float] = (0.5, 0.5)


def _box(cx: float, cy: float, w: float, h: float) -> Region:
    return Region(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def _clamp(r: Region, bounds: Region) -> Region:
    """``r`` moved (not resized) to lie inside ``bounds`` as far as its size allows."""
    dx = max(0.0, bounds.x0 - r.x0) - max(0.0, r.x1 - bounds.x1) if r.width <= bounds.width else bounds.center[0] - r.center[0]
    dy = max(0.0, bounds.y0 - r.y0) - max(0.0, r.y1 - bounds.y1) if r.height <= bounds.height else bounds.center[1] - r.center[1]
    return Region(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy)


def _covers(spot: Region, avoid: Sequence[Region], clearance: float) -> bool:
    """Whether ``spot`` covers a box of ``avoid`` or comes nearer to it than ``clearance``."""
    return any(min(spot.x1, a.x1) - max(spot.x0, a.x0) > -clearance and min(spot.y1, a.y1) - max(spot.y0, a.y0) > -clearance for a in avoid)


def _exit(r: Region, toward: np.ndarray, gap: float) -> np.ndarray:
    """The point ``gap`` beyond where the ray from ``r``'s centre towards ``toward`` leaves ``r``."""
    ahead = np.array([toward[0] - r.center[0], toward[1] - r.center[1], 0.0])
    length = float(np.linalg.norm(ahead))
    if length < 1e-9:
        return r.center
    ahead /= length
    ways = [size / 2 / abs(step) for size, step in zip((r.width, r.height), ahead) if abs(step) > 1e-9]
    return r.center + ahead * (min(ways) + gap)


def _shared(a0: float, a1: float, b0: float, b1: float) -> float | None:
    """The middle of what two spans share, when that is a good part of the shorter one."""
    low, high = max(a0, b0), min(a1, b1)
    return (low + high) / 2 if high - low >= 0.3 * min(a1 - a0, b1 - b0) and high > low else None


def straight_route(a: Region, b: Region) -> Route:
    """The straight route from ``a`` to ``b``: level or upright where the two face each other, else
    between their centres."""
    if _shared(a.y0, a.y1, b.y0, b.y1) is not None and (b.x0 >= a.x1 or b.x1 <= a.x0):
        return Route("straight", (RIGHT, LEFT) if b.x0 >= a.x1 else (LEFT, RIGHT))
    if _shared(a.x0, a.x1, b.x0, b.x1) is not None and (b.y0 >= a.y1 or b.y1 <= a.y0):
        return Route("straight", (UP, DOWN) if b.y0 >= a.y1 else (DOWN, UP))
    return Route("straight")


def _edge(area: Region, side: tuple[int, int], along: float | None = None) -> np.ndarray:
    """The point ``END_GAP`` outside the middle of ``side`` of ``area`` (or as near to the height or
    x ``along`` as the side goes)."""
    x, y = area.center[:2]
    if side[0]:
        return np.array([x + side[0] * (area.width / 2 + END_GAP), y if along is None else min(max(along, area.y0), area.y1), 0.0])
    return np.array([x if along is None else min(max(along, area.x0), area.x1), y + side[1] * (area.height / 2 + END_GAP), 0.0])


def route_points(a: Region, b: Region, route: Route) -> np.ndarray:
    """The points of ``route`` from ``a`` to ``b``, ``END_GAP`` outside both."""
    if route.sides is None:
        ends = [_exit(a, b.center, END_GAP), _exit(b, a.center, END_GAP)]
        return np.linspace(*ends, STEPS + 1)
    first, second = route.sides
    if route.kind == "side":
        return _side_points(a, b, route)
    if route.kind == "straight":
        if np.dot(b.center[:2] - a.center[:2], first) < 0:   # they changed places (re-sorted bars)
            first, second = second, first
        spans = (a.y0, a.y1, b.y0, b.y1) if first[0] else (a.x0, a.x1, b.x0, b.x1)
        level = (max(spans[0], spans[2]) + min(spans[1], spans[3])) / 2
        return np.linspace(_edge(a, first, level), _edge(b, second, level), STEPS + 1)
    start, end = _edge(a, first), _edge(b, second)
    out, back = (np.array([*side, 0.0]) for side in (first, second))
    leave, arrive = start + LEAD * out, end + LEAD * back
    ahead = float(np.dot(arrive - leave, out)) if route.is_level else 0.0
    reaches = route.reach + max(ahead, 0.0), route.reach + max(-ahead, 0.0)
    t = np.linspace(0, 1, STEPS - 1)[:, None]
    curve = (1 - t) ** 3 * leave + 3 * (1 - t) ** 2 * t * (leave + reaches[0] * out) + 3 * (1 - t) * t**2 * (arrive + reaches[1] * back) + t**3 * arrive
    return np.vstack([start, curve, end])


def _side_points(a: Region, b: Region, route: Route) -> np.ndarray:
    """The points of a ``side`` route, ``SIDE_STEP`` apart."""
    side = route.sides[0]
    axis = 0 if side[0] else 1
    ends = [_edge(area, side, _at_share(area, 1 - axis, share)) for area, share in zip((a, b), route.levels)]
    line = max(side[axis] * end[axis] for end in ends) - END_GAP + route.reach
    corners = [end.copy() for end in ends]
    for corner in corners:
        corner[axis] = side[axis] * line
    along = corners[1] - corners[0]
    span = float(np.linalg.norm(along))
    radius = min(RADIUS, span / 2, max(route.reach - END_GAP - LEAD, 0.06))
    turn = np.linspace(0, np.pi / 2, 10)[:, None]
    out, ahead = np.array([*side, 0.0]), along / max(span, 1e-9)
    bend = [corners[0] + radius * ((np.sin(turn) - 1) * out + (1 - np.cos(turn)) * ahead),
            corners[1] + radius * ((np.cos(turn) - 1) * out + (np.sin(turn) - 1) * ahead)]
    points = np.vstack([ends[0], *bend, ends[1]])
    return _evenly(points, max(STEPS, math.ceil(path_length(points) / SIDE_STEP)))


def _at_share(area: Region, axis: int, share: float) -> float:
    """The x (``axis`` 0) or y at ``share`` of the area's width or height."""
    low, high = ((area.x0, area.x1), (area.y0, area.y1))[axis]
    return low + share * (high - low)


def path_length(points: np.ndarray) -> float:
    """The length of the line through ``points``."""
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def _within(points: np.ndarray, box: Region, grow: float = 0.0) -> np.ndarray:
    """Which of ``points`` lie inside ``box``."""
    x, y = points[:, 0], points[:, 1]
    return (x > box.x0 - grow) & (x < box.x1 + grow) & (y > box.y0 - grow) & (y < box.y1 + grow)


def runs_through(points: np.ndarray, boxes: Sequence[Region]) -> bool:
    """Whether the path runs through one of ``boxes``."""
    return any(bool(_within(points, box).any()) for box in boxes)


def _goes_through_itself(points: np.ndarray, a: Region, b: Region) -> bool:
    """Whether a straight arrow has no way from ``a`` to ``b`` (they touch, or one holds the other)."""
    ahead = float(np.dot(points[-1] - points[0], b.center - a.center))
    return ahead <= 0 or path_length(points) < END_GAP


def _outside_by(points: np.ndarray, bounds: Region) -> float:
    """How far the path goes out of ``bounds``."""
    low, high = points.min(axis=0), points.max(axis=0)
    return float(max(0.0, bounds.x0 - low[0], bounds.y0 - low[1], high[0] - bounds.x1, high[1] - bounds.y1))


def is_out_of_room(points: np.ndarray, bounds: Region) -> bool:
    """Whether a side route goes further into the margin of ``bounds`` than it should."""
    return _outside_by(points, bounds) > SPILL + 1e-6


def _way_cost(points: np.ndarray, a: Region, b: Region, avoid: Sequence[Region], bounds: Region) -> float:
    """What speaks against the way of the path ``points``: its length, what it runs through, where it goes
    out of ``bounds``."""
    length = path_length(points)
    step = length / (len(points) - 1)
    cost = LENGTH * length + SHORT * max(0.0, READABLE_LENGTH - length) ** 2
    for box in (*avoid, a, b):
        inside = int(_within(points, box).sum())
        is_close = box is not a and box is not b and bool(_within(points, box, CLEARANCE).any())
        cost += CROSSED + INSIDE * inside * step if inside else CLOSE * is_close
    return cost + OUTSIDE * _outside_by(points, bounds)


def _cost(points: np.ndarray, a: Region, b: Region, avoid: Sequence[Region], bounds: Region) -> float:
    """What speaks against the path ``points``: its way and its bends (see the costs above)."""
    steps = np.diff(points, axis=0)
    turns = np.abs(np.diff(np.unwrap(np.arctan2(steps[:, 1], steps[:, 0]))))
    lengths = np.linalg.norm(steps, axis=1)
    return _way_cost(points, a, b, avoid, bounds) + TURN * float(turns.sum()) + TIGHT * float((2 * turns / (lengths[1:] + lengths[:-1])).max())


def _curves(a: Region, b: Region) -> list[Route]:
    """The curves to choose from: out of any side of ``a``, into any side of ``b``."""
    found = []
    for first, second in product(SIDES, SIDES):
        distance = float(np.linalg.norm(_edge(b, second) - _edge(a, first)))
        for reach in sorted({*(share * distance for share in REACHES if share * distance > SHORTEST_REACH[0]), *SHORTEST_REACH}):
            found += [Route("curved", (first, second), reach, is_level) for is_level in ((False, True) if first == second else (False,))]
    return found


def _in_line(a: Region, b: Region, axis: int) -> bool:
    """Whether the areas stand one above the other in a column (``axis`` 0: they share their x, not their
    height) or side by side in a row (1)."""
    spans = [((r.x0, r.x1), (r.y0, r.y1)) for r in (a, b)]

    def common(k: int) -> float:
        (a0, a1), (b0, b1) = spans[0][k], spans[1][k]
        return (min(a1, b1) - max(a0, b0)) / max(min(a1 - a0, b1 - b0), 1e-6)

    return common(axis) >= COLUMN_WIDTH and common(1 - axis) <= COLUMN_HEIGHT


def _stands_between(a: Region, b: Region, box: Region) -> bool:
    """Whether ``box`` stands in the column of ``a`` and ``b``, between the two."""
    low, high = min(a.y1, b.y1), max(a.y0, b.y0)
    return box.y0 < high and box.y1 > low and box.x0 < max(a.x1, b.x1) and box.x1 > min(a.x0, b.x0)


def _level(area: Region, rows: Sequence[Region], side: tuple[int, int]) -> float:
    """Where a side route joins ``side`` of ``area`` (a share of the side): at the first of its ``rows``
    of text that reaches that far, else in the middle."""
    if not side[0] or len(rows) < 2 or area.height <= 0:
        return 0.5
    edge = max(side[0] * (row.x1 if side[0] > 0 else row.x0) for row in rows)
    row = next(row for row in rows if side[0] * (row.x1 if side[0] > 0 else row.x0) > edge - END_GAP)
    return float(min(max((row.center[1] - area.y0) / area.height, 0.0), 1.0))


def _side_routes(
    a: Region, b: Region, rows: tuple[Sequence[Region], Sequence[Region]], avoid: Sequence[Region], label: tuple[float, float] | None
) -> list[Route]:
    """The routes beside two areas of a column (left and right of it), of a row (above and below it) or
    of neither (all four): as near as they go, and just beyond each box of ``avoid`` they pass (or so far
    that a label on the line is clear of it)."""
    in_column, in_row = _in_line(a, b, 0), _in_line(a, b, 1)
    sides = (RIGHT, LEFT) if in_column and not in_row else (UP, DOWN) if in_row and not in_column else SIDES
    found = []
    for side in sides:
        axis = 0 if side[0] else 1

        def outer(box: Region) -> float:
            return ((box.x1, box.y1) if side[axis] > 0 else (-box.x0, -box.y0))[axis]

        levels = (_level(a, rows[0], side), _level(b, rows[1], side))
        low, high = sorted(_at_share(area, 1 - axis, share) for area, share in zip((a, b), levels))
        passed = [box for box in avoid if (box.y0, box.x0)[axis] < high + CLEARANCE and (box.y1, box.x1)[axis] > low - CLEARANCE]
        base = max(outer(a), outer(b))
        past = {base, *(outer(box) for box in passed if outer(box) > base)}
        clear = [SIDE_CLEARANCE, *([CLEARANCE + 0.01 + label[axis] / 2] if label is not None else [])]
        reaches = {LEAST_REACH, SIDE_REACH, *(max(edge - base + room, SIDE_REACH) for edge in past for room in clear)}
        found += [Route("side", (side, side), reach, levels=levels) for reach in sorted({round(float(reach), 2) for reach in reaches})]
    return found


def _bends(points: np.ndarray) -> bool:
    """Whether the path is seen to be curved."""
    chord = points[-1] - points[0]
    length = float(np.linalg.norm(chord))
    off = np.abs(chord[0] * (points[:, 1] - points[0][1]) - chord[1] * (points[:, 0] - points[0][0])) / max(length, 1e-6)
    return length < 1e-6 or float(off.max()) > VISIBLE_BEND * length


def ranked_routes(
    a: Region, b: Region, wanted: RouteWish, avoid: Sequence[Region], bounds: Region,
    label: tuple[float, float] | None = None, rows: tuple[Sequence[Region], Sequence[Region]] = ((), ()),
) -> list[tuple[float, Route, np.ndarray]]:
    """The routes from ``a`` to ``b`` with their costs and points, best first. ``auto``: straight where that is
    clear of ``avoid`` and long enough to see, then the ways (mostly curves) that run through the fewest
    boxes, inside ``bounds``; for two areas in one column straight where nothing stands between them, else
    beside it where there is room. ``straight`` is curved only where the two areas touch. ``side`` makes room
    for a label of size ``label`` and joins areas of several ``rows`` of text (one list each) at one of them."""
    in_column = wanted == "auto" and _in_line(a, b, 0)
    beside = []
    if wanted == "side" or in_column:
        for route in _side_routes(a, b, rows, avoid, label):
            path = route_points(a, b, route)
            cost = _way_cost(path, a, b, avoid, bounds.inset(-SPILL)) + SPILLED * min(_outside_by(path, bounds), SPILL)
            cost += NARROW * max(0.0, SIDE_REACH - route.reach)
            beside.append((cost, route, path))
    if wanted == "side":
        return sorted(beside, key=lambda way: way[0])
    straight = straight_route(a, b)
    points = route_points(a, b, straight)
    possible = not _goes_through_itself(points, a, b)
    if wanted == "straight" and possible:
        return [(0.0, straight, points)]
    curves = [(route, route_points(a, b, route)) for route in _curves(a, b)]
    ways = [(_cost(path, a, b, avoid, bounds), route, path) for route, path in curves if wanted == "auto" or _bends(path)]
    if wanted == "auto" and possible:
        is_clear = path_length(points) >= READABLE_LENGTH and not runs_through(points, avoid)
        is_clear = is_clear and not (in_column and any(_stands_between(a, b, box) for box in avoid))
        ways.append((0.0 if is_clear else _cost(points, a, b, avoid, bounds), straight, points))
    if in_column:
        ways = [(cost + NOT_BESIDE * (cost > 0), route, path) for cost, route, path in ways] + beside
    return sorted(ways, key=lambda way: way[0])


def point_at(points: np.ndarray, share: float) -> np.ndarray:
    """The point at ``share`` (0-1) of the length of the path."""
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    return np.array([np.interp(share * along[-1], along, points[:, axis]) for axis in range(3)])


def part_of_path(points: np.ndarray, start: float, end: float) -> np.ndarray:
    """The path from length ``start`` to length ``end`` (units)."""
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    stops = [start, *along[(along > start) & (along < end)], max(end, start)]
    return np.column_stack([np.interp(stops, along, points[:, axis]) for axis in range(3)])


def _evenly(points: np.ndarray, steps: int) -> np.ndarray:
    """The path as ``steps`` equally long steps."""
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    stops = np.linspace(0.0, along[-1], steps + 1)
    return np.column_stack([np.interp(stops, along, points[:, axis]) for axis in range(3)])


def path_boxes(points: np.ndarray, pad: float) -> list[Region]:
    """Short pieces of the path as boxes grown by ``pad``: the room its bend encloses is free."""
    stops = points[:: max(1, len(points) // 12)]
    stops = stops if np.array_equal(stops[-1], points[-1]) else np.vstack([stops, points[-1]])
    return [Region(*np.minimum(p, q)[:2] - pad, *np.maximum(p, q)[:2] + pad) for p, q in zip(stops, stops[1:])]


@dataclass(frozen=True)
class LabelPlace:
    """Where a label's middle is: ``offset`` from the point at ``share`` of the path; ``is_blocked``:
    it covers something there, no place was free; ``cost``: what speaks against the place."""

    share: float
    offset: tuple[float, float]
    is_blocked: bool = False
    cost: float = 0.0


def plan_link(
    a: Region, b: Region, wanted: RouteWish, avoid: Sequence[Region], bounds: Region, label: tuple[float, float] | None,
    rows: tuple[Sequence[Region], Sequence[Region]] = ((), ()),
) -> tuple[Route, LabelPlace | None]:
    """The route from ``a`` to ``b`` and the place of a label of size ``label`` (``None``: without one):
    the best of the best routes, a label that covers something counting as a box run through. ``rows``: the
    rows of text of each area, for a ``side`` route."""
    ways = ranked_routes(a, b, wanted, avoid, bounds, label, rows)
    if label is None:
        return ways[0][1], None
    tried = TRIED + sum(route.kind == "side" for _, route, _ in ways)
    placed = [(cost, route, label_place(label, points, [*avoid, a, b], bounds, route)) for cost, route, points in ways[:tried]]
    _, route, place = min(placed, key=lambda way: way[0] + way[2].cost)
    return route, place


def _is_free(spot: Region, avoid: Sequence[Region], bounds: Region, clearance: float) -> bool:
    """Whether a label fits at ``spot``."""
    return _clamp(spot, bounds) == spot and not _covers(spot, avoid, clearance)


def _place_at(points: np.ndarray, index: int, spot: Region, cost: float) -> LabelPlace:
    """The place ``spot`` of a label, measured from the ``index``-th of ``points``."""
    offset = spot.center - points[index]
    return LabelPlace(float(index / (len(points) - 1)), (float(offset[0]), float(offset[1])), cost=cost)


def _line_of(points: np.ndarray, side: tuple[int, int]) -> np.ndarray:
    """The indices of the points on the line of a ``side`` route, between its corners."""
    out = points[:, :2] @ np.array(side, dtype=float)
    return np.flatnonzero(out > out.max() - 1e-6)


def _beside_line(
    size: tuple[float, float], points: np.ndarray, side: tuple[int, int], avoid: Sequence[Region], bounds: Region, clearance: float
) -> LabelPlace | None:
    """A free place for a label at the line of a ``side`` route: outside it, else on it, else inside."""
    beside = SIDE_LABEL_GAP + size[0 if side[0] else 1] / 2
    line = _line_of(points, side)
    for (away, cost), share in product(((beside, 0.0), (0.0, 0.1), (-beside, 0.5)), SIDE_SPOTS):
        index = int(line[0] + round(share * (line[-1] - line[0])))
        spot = _box(points[index][0] + away * side[0], points[index][1] + away * side[1], *size)
        if _shown_beside(points, spot) >= SHOWS and _is_free(spot, avoid, bounds, clearance):
            return _place_at(points, index, spot, cost)
    return None


def _beyond_corner(size: tuple[float, float], points: np.ndarray, side: tuple[int, int], avoid: Sequence[Region], bounds: Region) -> LabelPlace | None:
    """A free place for a label beyond the end of the line of a ``side`` route."""
    axis = 1 if side[0] else 0
    line = _line_of(points, side)
    ahead = 1 if points[-1][axis] >= points[0][axis] else -1
    for gap, (index, way) in product(LABEL_GAPS, ((int(line[-1]), ahead), (int(line[0]), -ahead))):
        middle = points[index][:2].copy()
        middle[axis] += way * (RADIUS + gap + size[axis] / 2)
        spot = _clamp(_box(*middle, *size), bounds)
        if _is_free(spot, avoid, bounds, CLEARANCE):
            return _place_at(points, index, spot, AT_CORNER + APART * gap)
    return None


def _shown_beside(points: np.ndarray, spot: Region) -> float:
    """The length of the path on the shorter side of a label at ``spot``, up to where it comes within
    ``CLEARANCE`` of it (a piece that runs along its edge does not count)."""
    hidden = np.flatnonzero(_within(points, spot, CLEARANCE))
    steps = len(points) - 1
    return min(hidden[0], steps - hidden[-1]) * path_length(points) / steps if len(hidden) else math.inf


def label_place(size: tuple[float, float], points: np.ndarray, avoid: Sequence[Region], bounds: Region, route: Route | None = None) -> LabelPlace:
    """Where a label of ``size`` goes: on the arrow, near its middle, where it covers nothing of
    ``avoid`` and enough of the arrow shows on both sides, else beside the middle. On a ``side`` route beside
    its line first, and beyond a corner of it before the last."""
    side = route.sides[0] if route is not None and route.kind == "side" else None
    for clearance in (CLEARANCE, 0.0):
        if side and (place := _beside_line(size, points, side, avoid, bounds, clearance)):
            return place
        for share in ON_PATH:
            x, y = point_at(points, share)[:2]
            spot = _box(x, y, *size)
            if _shown_beside(points, spot) >= SHOWS and _is_free(spot, avoid, bounds, clearance):
                return LabelPlace(share, (0.0, 0.0))
    if side and (place := _beyond_corner(size, points, side, avoid, bounds)):
        return place
    middle = point_at(points, 0.5)
    around = Region(middle[0], middle[1], middle[0], middle[1])
    taken = [*avoid, *path_boxes(points, 0.05)]
    spot = label_spot(size, around, bounds=bounds, avoid=taken, gaps=LABEL_GAPS, clearance=CLEARANCE, straight=True)
    offset = spot.center - middle
    is_blocked = _covers(spot, avoid, 0.0)
    cost = CROSSED * is_blocked + BESIDE + APART * math.hypot(*offset[:2])
    return LabelPlace(0.5, (float(offset[0]), float(offset[1])), is_blocked, cost)
