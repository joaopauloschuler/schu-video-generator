"""Geometry of ``process`` with ``layout: circle``: cards on an ellipse, joined by its arcs."""

import math
from typing import Callable, NamedTuple

import numpy as np

from vidgen.api import *


class Card(NamedTuple):
    """Size of the stage cards: rounded rectangles, all alike."""

    width: float
    height: float
    corner: float

    def distance(self, point: np.ndarray, center: np.ndarray) -> float:
        """Distance from ``point`` to the outline of the card at ``center`` (negative inside)."""
        x = abs(float(point[0] - center[0])) - self.width / 2 + self.corner
        y = abs(float(point[1] - center[1])) - self.height / 2 + self.corner
        return math.hypot(max(x, 0.0), max(y, 0.0)) + min(max(x, y), 0.0) - self.corner


class Ring(NamedTuple):
    """An ellipse with its half axes; angles run clockwise from the top."""

    center: np.ndarray
    a: float
    b: float

    def at(self, angle: float) -> np.ndarray:
        """The point at ``angle`` (radians)."""
        return self.center + np.array([self.a * math.sin(angle), self.b * math.cos(angle), 0.0])

    def places(self, n: int) -> list[np.ndarray]:
        """The centres of ``n`` cards at equal angles, the first at the top."""
        return [self.at(2 * math.pi * i / n) for i in range(n)]


def largest_ring(n: int, width: float, height: float, body: Region, margin: float, aspect: float) -> Ring | None:
    """The largest ellipse whose ``n`` cards of ``width`` x ``height`` and whose arcs (kept
    ``margin`` from the edge) stay in ``body``, one half axis at most ``aspect`` times the other;
    ``None`` when a card is too large for any."""
    angles = [2 * math.pi * i / n for i in range(n)]
    widest = max(abs(math.sin(t)) for t in angles)
    lowest = min(math.cos(t) for t in angles)
    a = body.width / 2 - margin
    if widest > 1e-9:
        a = min(a, (body.width - width) / (2 * widest))
    b = min((body.height - height / 2 - margin) / 2, (body.height - height) / (1 - lowest))
    if a <= 0 or b <= 0:
        return None
    a, b = min(a, aspect * b), min(b, aspect * a)
    top, bottom = b + height / 2, max(b + margin, -lowest * b + height / 2)
    return Ring(body.center + np.array([0.0, (bottom - top) / 2, 0.0]), a, b)


def crowding(centers: list[np.ndarray], width: float, height: float, gap: float, other_gap: float) -> float:
    """How much too large the cards are for their places (at most 1: they fit), with ``gap``
    between neighbours on the ring and ``other_gap`` between the others."""
    n = len(centers)
    worst = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            room = gap if j - i in (1, n - 1) else other_gap
            dx, dy = (max(abs(float(v)), 1e-9) for v in (centers[i] - centers[j])[:2])
            worst = max(worst, min((width + room) / dx, (height + room) / dy))
    return worst


def arc_to_next(ring: Ring, i: int, n: int, card: Card, clearance: float = 0.0, points: int = 60) -> list[np.ndarray]:
    """Points along ``ring`` from the outline of card ``i`` to that of the next one (the first
    after the last), ending ``clearance`` before it."""
    step = 2 * math.pi / n
    times = [step * (i + k / points) for k in range(points + 1)]
    start, end = ring.at(times[0]), ring.at(times[-1])

    def left(t: float) -> float:
        return card.distance(ring.at(t), start)

    def ahead(t: float) -> float:
        return card.distance(ring.at(t), end) - clearance

    last = max(k for k, t in enumerate(times) if left(t) <= 0)
    first = min((k for k, t in enumerate(times) if k > last and ahead(t) <= 0), default=0)
    middle = times[points // 2]
    t0, t1 = middle, middle
    if first:
        t0, t1 = _crossing(left, times[last], times[last + 1]), _crossing(ahead, times[first], times[first - 1])
    if t1 - t0 < step / points:  # the cards leave no room: a stub halfway
        t0, t1 = middle - step / points, middle + step / points
    return [ring.at(float(t)) for t in np.linspace(t0, t1, points)]


def _crossing(distance: Callable[[float], float], inside: float, outside: float) -> float:
    """The angle between ``inside`` and ``outside`` at which ``distance`` turns positive."""
    for _ in range(40):
        middle = (inside + outside) / 2
        if distance(middle) <= 0:
            inside = middle
        else:
            outside = middle
    return outside


def text_is_clear(ring: Ring, centers: list[np.ndarray], card: Card, width: float, height: float, card_gap: float, arc_gap: float) -> bool:
    """Whether a text of ``width`` x ``height`` in the middle of ``ring`` keeps ``card_gap`` from
    every card and ``arc_gap`` from the arcs."""
    for c in centers:
        dx, dy = (abs(float(v)) for v in (c - ring.center)[:2])
        if dx < (width + card.width) / 2 + card_gap and dy < (height + card.height) / 2 + card_gap:
            return False
    corner = ((width / 2 + arc_gap) / ring.a) ** 2 + ((height / 2 + arc_gap) / ring.b) ** 2
    return corner < 1
