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

from vidgen.callouts import _covers, _exit, label_spot
from vidgen.regions import Region

RouteKind = Literal["straight", "curved"]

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
#: Costs: a box run through (or covered by the label) and each unit inside it, one passed too closely,
#: each unit it goes out of the bounds, the units missing to a readable length (squared), a unit of length, a
#: radian of turning and the tightest bend (per unit of 1 / radius).
CROSSED, INSIDE, CLOSE, OUTSIDE, SHORT, LENGTH, TURN, TIGHT = 8.0, 2.0, 0.6, 12.0, 10.0, 0.15, 0.12, 0.3
#: The cost of a label that does not sit on its arrow, and of each unit between it and the middle.
BESIDE, APART = 1.0, 0.8
#: Where along the arrow its label may sit on it, and the length (units) that shows on each side then.
ON_PATH, SHOWS = (0.5, 0.42, 0.58, 0.34, 0.66), 0.45
#: How many of the best routes are tried with the label.
TRIED = 16
#: Distances (units) tried between the arrow's middle and a label beside it.
LABEL_GAPS = (0.15, 0.35, 0.7, 1.2)


@dataclass(frozen=True)
class Route:
    """How an arrow runs: ``sides`` it leaves the first area and enters the second by (``None``: on
    the line between their centres) and how far a curve goes out from them first (``reach``;
    ``is_level``: both ends go out to one line, that far beyond the one that stands further out)."""

    kind: RouteKind
    sides: tuple[tuple[int, int], tuple[int, int]] | None = None
    reach: float = 0.0
    is_level: bool = False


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
    if route.kind == "straight":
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


def _cost(points: np.ndarray, a: Region, b: Region, avoid: Sequence[Region], bounds: Region) -> float:
    """What speaks against the path ``points`` (see the costs above)."""
    length = path_length(points)
    step = length / STEPS
    cost = LENGTH * length + SHORT * max(0.0, READABLE_LENGTH - length) ** 2
    for box in (*avoid, a, b):
        inside = int(_within(points, box).sum())
        is_close = box is not a and box is not b and bool(_within(points, box, CLEARANCE).any())
        cost += CROSSED + INSIDE * inside * step if inside else CLOSE * is_close
    low, high = points.min(axis=0), points.max(axis=0)
    cost += OUTSIDE * max(0.0, bounds.x0 - low[0], bounds.y0 - low[1], high[0] - bounds.x1, high[1] - bounds.y1)
    steps = np.diff(points, axis=0)
    turns = np.abs(np.diff(np.unwrap(np.arctan2(steps[:, 1], steps[:, 0]))))
    lengths = np.linalg.norm(steps, axis=1)
    return cost + TURN * float(turns.sum()) + TIGHT * float((2 * turns / (lengths[1:] + lengths[:-1])).max())


def _curves(a: Region, b: Region) -> list[Route]:
    """The curves to choose from: out of any side of ``a``, into any side of ``b``."""
    found = []
    for first, second in product(SIDES, SIDES):
        distance = float(np.linalg.norm(_edge(b, second) - _edge(a, first)))
        for reach in sorted({*(share * distance for share in REACHES if share * distance > SHORTEST_REACH[0]), *SHORTEST_REACH}):
            found += [Route("curved", (first, second), reach, is_level) for is_level in ((False, True) if first == second else (False,))]
    return found


def _bends(points: np.ndarray) -> bool:
    """Whether the path is seen to be curved."""
    chord = points[-1] - points[0]
    length = float(np.linalg.norm(chord))
    off = np.abs(chord[0] * (points[:, 1] - points[0][1]) - chord[1] * (points[:, 0] - points[0][0])) / max(length, 1e-6)
    return length < 1e-6 or float(off.max()) > VISIBLE_BEND * length


def ranked_routes(
    a: Region, b: Region, wanted: Literal["auto", "straight", "curved"], avoid: Sequence[Region], bounds: Region
) -> list[tuple[float, Route, np.ndarray]]:
    """The routes from ``a`` to ``b`` with their costs and points, best first. ``auto``: straight where that is
    clear of ``avoid`` and long enough to see, then the ways (mostly curves) that run through the fewest
    boxes, inside ``bounds``. ``straight`` is curved only where the two areas touch."""
    straight = straight_route(a, b)
    points = route_points(a, b, straight)
    possible = not _goes_through_itself(points, a, b)
    if wanted == "straight" and possible:
        return [(0.0, straight, points)]
    curves = [(route, route_points(a, b, route)) for route in _curves(a, b)]
    ways = [(_cost(path, a, b, avoid, bounds), route, path) for route, path in curves if wanted == "auto" or _bends(path)]
    if wanted == "auto" and possible:
        is_clear = path_length(points) >= READABLE_LENGTH and not runs_through(points, avoid)
        ways.append((0.0 if is_clear else _cost(points, a, b, avoid, bounds), straight, points))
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


def path_boxes(points: np.ndarray, pad: float) -> list[Region]:
    """Short pieces of the path as boxes grown by ``pad``: the room its bend encloses is free."""
    stops = points[:: max(1, STEPS // 12)]
    stops = stops if np.array_equal(stops[-1], points[-1]) else np.vstack([stops, points[-1]])
    return [Region(*np.minimum(p, q)[:2] - pad, *np.maximum(p, q)[:2] + pad) for p, q in zip(stops, stops[1:])]


@dataclass(frozen=True)
class LabelPlace:
    """Where a label's middle is: ``offset`` from the point at ``share`` of the path; ``is_blocked``:
    it covers something there, no place was free."""

    share: float
    offset: tuple[float, float]
    is_blocked: bool = False


def plan_link(
    a: Region, b: Region, wanted: Literal["auto", "straight", "curved"], avoid: Sequence[Region], bounds: Region, label: tuple[float, float] | None
) -> tuple[Route, LabelPlace | None]:
    """The route from ``a`` to ``b`` and the place of a label of size ``label`` (``None``: without one):
    the best of the best routes, a label that covers something counting as a box run through."""
    ways = ranked_routes(a, b, wanted, avoid, bounds)
    if label is None:
        return ways[0][1], None
    placed = [(cost, route, label_place(label, points, [*avoid, a, b], bounds)) for cost, route, points in ways[:TRIED]]

    def cost_with_label(way: tuple[float, Route, LabelPlace]) -> float:
        apart = math.hypot(*way[2].offset)
        return way[0] + CROSSED * way[2].is_blocked + (BESIDE + APART * apart if apart else 0.0)

    _, route, place = min(placed, key=cost_with_label)
    return route, place


def label_place(size: tuple[float, float], points: np.ndarray, avoid: Sequence[Region], bounds: Region) -> LabelPlace:
    """Where a label of ``size`` goes: on the arrow, near its middle, where it covers nothing of
    ``avoid`` and enough of the arrow shows on both sides, else beside the middle."""
    length = path_length(points)
    for clearance, share in product((CLEARANCE, 0.0), ON_PATH):
        x, y = point_at(points, share)[:2]
        spot = Region(x - size[0] / 2, y - size[1] / 2, x + size[0] / 2, y + size[1] / 2)
        hidden = np.flatnonzero(_within(points, spot))
        shows = min(hidden[0], STEPS - hidden[-1]) * length / STEPS if len(hidden) else math.inf
        if shows >= SHOWS and _is_inside(spot, bounds) and not _covers(spot, avoid, -clearance):
            return LabelPlace(share, (0.0, 0.0))
    middle = point_at(points, 0.5)
    around = Region(middle[0], middle[1], middle[0], middle[1])
    taken = [*avoid, *path_boxes(points, 0.05)]
    spot = label_spot(size, around, bounds=bounds, avoid=taken, gaps=LABEL_GAPS, clearance=CLEARANCE, straight=True)
    offset = spot.center - middle
    return LabelPlace(0.5, (float(offset[0]), float(offset[1])), _covers(spot, avoid, 0.0))


def _is_inside(inner: Region, outer: Region) -> bool:
    return outer.x0 <= inner.x0 and outer.y0 <= inner.y0 and inner.x1 <= outer.x1 and inner.y1 <= outer.y1
