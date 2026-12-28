"""How far the lines of a ``line_chart`` with ``stops`` are drawn at an x."""

from collections.abc import Sequence

import numpy as np

from .chart_marks import split_path


def path_until(points: np.ndarray, runs: Sequence[slice], x: float, dots: bool) -> list[np.ndarray]:
    """What shows of the line through ``points`` when it is drawn up to ``x``: the points along each
    of its unbroken ``runs``, the last one cut at that very ``x``. A run that only begins at ``x``
    shows its first point when it has a marker there (with ``dots``, or as the whole run)."""
    stretches = [(split_path(points[run], x)[0], run.stop - run.start) for run in runs]
    return [stretch for stretch, length in stretches if len(stretch) > 1 or (len(stretch) and (dots or length == 1))]


def last_reached(points: np.ndarray, path: Sequence[np.ndarray]) -> int:
    """The index of the last of ``points`` on ``path`` (of :func:`path_until`, not empty)."""
    return int(np.flatnonzero(points[:, 0] <= path[-1][-1][0])[-1])
