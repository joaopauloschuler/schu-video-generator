"""Marks along the x axis of a ``line_chart``: events (a dashed line at one x), periods (a shaded
span) and the forecast part of the lines. Their params, the rows of labels above the plot and the
dashed path of a forecast."""

from collections.abc import Sequence
from typing import Annotated, Any, NamedTuple

import numpy as np
from pydantic import BeforeValidator

from vidgen.api import *

from .baselines import text_baseline
from .dates import date_as_text

#: Widest label above the plot, as shares of the room between its ends: see :func:`label_rows`.
LABEL_SHARES = (0.45, 0.3, 0.2, 0.14)

#: Space between two labels of a row, between the two rows, and between the plot and the labels.
LABEL_GAP, ROW_GAP, PLOT_GAP = 0.24, 0.22, 0.26

#: What the height of the rows counts for against the sideways moves of the labels.
HEIGHT_COST = 10.0


def _date_as_text(value: Any) -> Any:
    refuse_changed_number(value)
    return date_as_text(value)


#: An x value that marks a place on the axis: a number, a date or one of the category names.
XValue = Annotated[float | TextRef, BeforeValidator(_date_as_text)]


class Event(SceneParams):
    """A dashed vertical line at one x, labelled above the plot."""

    at: XValue
    """Where: a number or a date within the x axis, also between two x values; with category names, one of them."""
    label: TranslatableWords = Field(min_length=1)
    """What happened, in a few words."""
    color: ThemeColor = "text"
    """Color of the line and its label."""


class Period(SceneParams):
    """A shaded span of the x axis, labelled above the plot."""

    from_: XValue = Field(alias="from")
    """Where it starts (as an event's at)."""
    to: XValue
    """Where it ends, after from."""
    label: TranslatableWords = Field(min_length=1)
    """What the span is, in a few words."""
    color: ThemeColor = "accent"
    """Color of the shading and the label."""


class SpanLabel(NamedTuple):
    """A label above the plot for the frame x ``start`` to ``end``; ``has_line``: an event's, whose
    line reaches up to it (``start`` and ``end`` are equal)."""

    text: str
    start: float
    end: float
    color: str
    has_line: bool = False

    @property
    def middle(self) -> float:
        """The frame x the label is centred on when it has room."""
        return (self.start + self.end) / 2


def label_rows(labels: Sequence[SpanLabel], left: float, right: float, size: float, max_height: float) -> tuple[list[Mobject], float] | None:
    """The ``labels`` as texts of ``size`` in one or two rows on y = 0 between ``left`` and ``right``,
    and the height of the rows; ``None`` when they do not fit in ``max_height``. A label stands
    centred on its span or, beside another one, moved as far as it still touches it, and no
    label crosses an event's line that goes up to the second row. Of the
    ways that fit, the best has low rows, labels near their middle and few in the upper row."""
    best: tuple[float, float, list[Mobject], list[tuple[float, float]]] | None = None
    # a label is never narrower than its widest word, which would be scaled down (3 %: what the measure may be off)
    widest = [measure_text(label.text, 0.01, size=size).width * 1.03 for label in labels]
    for share in LABEL_SHARES:
        texts = [fit_text(label.text, max((right - left) * share, word), size=size, min_size=size, color=label.color) for label, word in zip(labels, widest)]
        bases = [text_baseline(text[-1]) for text in texts]   # of its last line
        above = [text.get_top()[1] - base for text, base in zip(texts, bases)]
        below = [base - text.get_bottom()[1] for text, base in zip(texts, bases)]
        for mask in range(2 ** len(labels) - 1):   # which labels stand in the upper row (never all)
            upper = [bool(mask >> i & 1) for i in range(len(labels))]
            centres = label_centres(labels, [text.width for text in texts], upper, left, right)
            if centres is None:
                continue
            (low, low_base), (high, high_base) = (_row_height(above, below, [up == row for up in upper]) for row in (False, True))
            height = low + (ROW_GAP + high if mask else 0.0)
            cost = HEIGHT_COST * height + sum(abs(x - label.middle) for x, label in zip(centres, labels)) + sum(upper)
            if height <= max_height and (best is None or cost < best[0]):
                best = (cost, height, texts, [(x, low + ROW_GAP + high_base if up else low_base) for x, up in zip(centres, upper)])
    if best is None:
        return None
    _, height, texts, places = best
    for text, (x, baseline) in zip(texts, places):
        text.shift([x - text.get_x(), baseline - text_baseline(text[-1]), 0])
    return texts, height


def _row_height(above: Sequence[float], below: Sequence[float], here: Sequence[bool]) -> tuple[float, float]:
    """The height of the row of the texts that are ``here`` and of its baseline over its bottom,
    from what each text has ``above`` and ``below`` its own baseline."""
    base = max((b for b, shown in zip(below, here) if shown), default=0.0)
    return base + max((a for a, shown in zip(above, here) if shown), default=0.0), base


def label_centres(labels: Sequence[SpanLabel], widths: Sequence[float], upper: Sequence[bool], left: float, right: float) -> list[float] | None:
    """The centre of each of ``labels`` in its row (``upper``: the second one), see
    :func:`label_rows`; ``None`` when a row has no room for its labels."""
    centres = [0.0] * len(labels)
    for row in (False, True):
        order = sorted((i for i in range(len(labels)) if upper[i] == row), key=lambda i: labels[i].middle)
        lows, highs = [], []
        for i in order:
            label, half = labels[i], widths[i] / 2
            low, high = sorted((label.start + half, label.end - half))
            low, high = max(low - LABEL_GAP / 2, left + half), min(high + LABEL_GAP / 2, right - half)
            for j, (other, up) in enumerate(zip(labels, upper)):
                if up and not row and other.has_line:
                    if (other.start, j) > (label.middle, i):   # of events at one x, the first counts as the leftmost
                        high = min(high, other.start - LABEL_GAP / 2 - half)
                    else:
                        low = max(low, other.start + LABEL_GAP / 2 + half)
            lows.append(low)
            highs.append(high)
        gaps = [(widths[a] + widths[b]) / 2 + LABEL_GAP for a, b in zip(order, order[1:])]
        for k, gap in enumerate(gaps):
            lows[k + 1] = max(lows[k + 1], lows[k] + gap)
        for k in reversed(range(len(gaps))):
            highs[k] = min(highs[k], highs[k + 1] - gaps[k])
        if any(low > high + 1e-6 for low, high in zip(lows, highs)):
            return None
        middles = [labels[i].middle for i in order]
        rightward, leftward = list(middles), list(middles)   # each keeps the first label it places in the middle
        for k in range(len(order)):
            start = max(lows[k], rightward[k - 1] + gaps[k - 1]) if k else lows[k]
            rightward[k] = min(max(middles[k], start), highs[k])
        for k in reversed(range(len(order))):
            end = min(highs[k], leftward[k + 1] - gaps[k]) if k < len(gaps) else highs[k]
            leftward[k] = max(min(middles[k], end), lows[k])
        closest = min((rightward, leftward), key=lambda xs: sum(abs(x - middle) for x, middle in zip(xs, middles)))
        for i, x in zip(order, closest):
            centres[i] = x
    return centres


def split_path(points: np.ndarray, x: float) -> tuple[np.ndarray, np.ndarray]:
    """``points`` along a line (x increasing) up to the frame ``x`` and from there on, both with the
    interpolated point at ``x`` when the line passes through it."""
    before, after = points[points[:, 0] <= x], points[points[:, 0] > x]
    if len(before) and len(after):
        cut = np.array([[x, np.interp(x, points[:, 0], points[:, 1]), 0.0]])
        before = before if before[-1][0] == x else np.vstack([before, cut])
        after = np.vstack([cut, after])
    return before, after


def add_dashes(line: VMobject, points: np.ndarray, dash: float = 0.14, gap: float = 0.1) -> None:
    """Add the line through ``points`` to ``line`` as dashes of one length, also around its corners;
    ``dash`` and ``gap`` are scaled a little so that the last dash ends at the last point."""
    if len(points) < 2:
        return
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    count = max(1, round((along[-1] + gap) / (dash + gap)))
    scale = along[-1] / (count * (dash + gap) - gap)
    for k in range(count):
        start = k * (dash + gap) * scale
        end = start + dash * scale
        stops = [start, *along[(along > start) & (along < end)], end]
        corners = np.column_stack([np.interp(stops, along, points[:, axis]) for axis in range(3)])
        line.append_points(VMobject().set_points_as_corners(corners).points)
