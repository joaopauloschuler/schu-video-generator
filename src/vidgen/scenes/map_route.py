"""Geometry of the ``map`` scene's ``route``: one smooth line through several places on the globe,
in legs, cut at the edge of the map and clipped to its view."""

from collections.abc import Sequence

import numpy as np

from vidgen.api import *

#: Fewest samples between two places, and the longest gap between samples in degrees.
MIN_SAMPLES = 24
SAMPLE_DEGREES = 1.0


def unwrapped(places: Sequence[tuple[float, float]]) -> np.ndarray:
    """``places`` (lon, lat) as an ``N x 2`` array, each longitude moved by whole turns to within
    180 degrees of the one before: a voyage round the world goes on past 180."""
    out = np.array(places, dtype=float)
    for i in range(1, len(out)):
        out[i, 0] += 360.0 * round((out[i - 1, 0] - out[i, 0]) / 360.0)
    return out


def route_legs(places: Sequence[tuple[float, float]], stops: Sequence[int]) -> list[np.ndarray]:
    """The smooth line through ``places`` (lon, lat; no two in a row the same) as one array of
    lon/lat samples per leg; a leg runs between two consecutive ``stops`` (indices into
    ``places``). Longitudes are :func:`unwrapped`. A centripetal Catmull-Rom spline: it passes
    through every place and makes no loops where the spacing is uneven."""
    p = unwrapped(places)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    spans = [_span(*p[i : i + 4]) for i in range(len(places) - 1)]
    legs = []
    for a, b in zip(stops, stops[1:]):
        legs.append(np.vstack([spans[a][:1], *(s[1:] for s in spans[a:b])]))
        legs[-1][:, 1] = np.clip(legs[-1][:, 1], -90.0, 90.0)
    return legs


def _span(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> np.ndarray:
    """The spline from ``p1`` to ``p2``, both included (Barry and Goldman's construction)."""
    t0 = 0.0
    t1, t2, t3 = np.cumsum([np.linalg.norm(b - a) ** 0.5 for a, b in ((p0, p1), (p1, p2), (p2, p3))])
    n = max(MIN_SAMPLES, int(np.ceil(np.linalg.norm(p2 - p1) / SAMPLE_DEGREES)))
    t = np.linspace(t1, t2, n + 1)[:, None]

    def mix(a: np.ndarray, b: np.ndarray, ta: float, tb: float) -> np.ndarray:
        return ((tb - t) * a + (t - ta) * b) / (tb - ta)

    a1, a2, a3 = mix(p0, p1, t0, t1), mix(p1, p2, t1, t2), mix(p2, p3, t2, t3)
    curve = mix(mix(a1, a2, t0, t2), mix(a2, a3, t1, t3), t1, t2)
    curve[0], curve[-1] = p1, p2
    return curve


def cut_at_edges(line: np.ndarray, lon0: float) -> list[np.ndarray]:
    """``line`` (lon/lat samples) as pieces that lie on one map centred on ``lon0``: longitudes
    from ``lon0 - 180`` to ``lon0 + 180``. Where the line leaves the map on one side, the piece
    ends on that edge and the next one starts on the other."""
    west = lon0 - 180.0
    turns = np.floor((line[:, 0] - west) / 360.0)
    pieces, start = [], 0
    head = np.zeros((0, 2))
    for i in np.flatnonzero(np.diff(turns)):
        a, b = line[i], line[i + 1]
        edge = west + 360.0 * max(turns[i], turns[i + 1])
        cross = np.array([edge, a[1] + (b[1] - a[1]) * (edge - a[0]) / (b[0] - a[0])])
        pieces.append(np.vstack([head, line[start : i + 1], cross]) - [360.0 * turns[i], 0.0])
        head, start = cross[None], i + 1
    pieces.append(np.vstack([head, line[start:]]) - [360.0 * turns[-1], 0.0])
    return [piece for piece in pieces if line_length(piece) > 1e-9]


def clip_to(line: np.ndarray, region: Region) -> list[np.ndarray]:
    """The pieces of ``line`` (scene points) inside ``region``."""
    pieces: list[list[np.ndarray]] = []
    is_open = False
    for a, b in zip(line, line[1:]):
        d = b - a
        t0, t1 = 0.0, 1.0
        for axis, low, high in ((0, region.x0 - 1e-9, region.x1 + 1e-9), (1, region.y0 - 1e-9, region.y1 + 1e-9)):
            if abs(d[axis]) < 1e-12:
                if not low <= a[axis] <= high:
                    t1 = -1.0
                continue
            enter, leave = sorted(((low - a[axis]) / d[axis], (high - a[axis]) / d[axis]))
            t0, t1 = max(t0, enter), min(t1, leave)
        if t0 >= t1:
            is_open = False
            continue
        if not is_open or t0 > 0.0:
            pieces.append([a + t0 * d])
        pieces[-1].append(a + t1 * d)
        is_open = t1 == 1.0
    return [np.array(piece) for piece in pieces]


def line_length(line: np.ndarray) -> float:
    """The length of a line of points."""
    return float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())


def evenly_spaced(line: np.ndarray, gap: float) -> np.ndarray:
    """``line`` with points at equal distances of about ``gap`` along it (so drawing it by the
    number of its segments moves at an even speed)."""
    at = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    wanted = np.linspace(0.0, at[-1], max(2, int(np.ceil(at[-1] / gap))) + 1)
    return np.column_stack([np.interp(wanted, at, line[:, axis]) for axis in range(line.shape[1])])


def point_along(pieces: Sequence[np.ndarray], distance: float) -> np.ndarray:
    """The point ``distance`` along ``pieces`` (evenly spaced lines), one after the other."""
    for piece in pieces:
        length = line_length(piece)
        if distance <= length or piece is pieces[-1]:
            break
        distance -= length
    at = np.linspace(0.0, length, len(piece))
    return np.array([np.interp(distance, at, piece[:, axis]) for axis in range(piece.shape[1])])
