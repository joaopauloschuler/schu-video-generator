"""The ``difference`` of a ``bar_chart``: a bracket over two bars with an arrow to the second one and
the computed change. The param and its checks, the text, and the drawing."""

import re
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

import numpy as np
from pydantic import StrictInt

from vidgen.api import *
from vidgen.layout import needed_decimals

from .bio_draw import arrow_head
from .icon_grid import labelled_index

#: Space between a bar's value label (or the axis) and the end of the bracket over it: more than a ``box`` needs.
LEG_GAP = 0.18

#: Length of the bracket's leg over the tallest value label, arrow head included.
SHORTEST_LEG = 0.4

#: Space between the bracket and its text, and the size of the arrow head.
TEXT_GAP, HEAD_SIZE = 0.15, 0.22

#: Most of the chart's height the text may take.
TEXT_SHARE = 0.25

#: A unit that would make a change of shares read as a relative change ("percentage points" does not).
PERCENT_UNIT = re.compile(r"[%％]|\bper ?cent\b", re.IGNORECASE)

#: Keeps the number and its unit on one line.
NO_BREAK = "\u00a0"

#: Most decimals a change gets when the format of the value labels would misstate it.
MOST_DECIMALS = 10


class BarDifference(SceneParams):
    """The change from one bar to another, computed from their values."""

    from_: StrictInt | TextRef = Field(alias="from")
    """The bar the change starts from: its label or 0-based index."""
    to: StrictInt | TextRef
    """The bar the arrow points to: its label or 0-based index."""
    show: Literal["percent", "value", "both"]
    """percent: the change as a share of the from bar's value (+45%); value: to minus from (+9 ms); both: +9 ms (+45%)."""
    label: TranslatableStr = ""
    """Text before the number, e.g. Growth."""
    unit: TranslatableStr | None = None
    """Unit of the value; default: the chart's. Needed when the chart's unit is %: the change of a share is in points (' pp')."""
    color: ThemeColor = "highlight"
    """Color of the bracket and its text."""

    def bars(self, labels: Sequence[str]) -> tuple[int, int]:
        """The indices of the two bars; a ``ValueError`` when a name is not that of one bar."""
        return _bar_index(self.from_, labels, "difference: from"), _bar_index(self.to, labels, "difference: to")


def _bar_index(ref: int | str, labels: Sequence[str], where: str) -> int:
    if isinstance(ref, int) and str(ref) in labels and not (0 <= ref < len(labels) and labels[ref] == str(ref)):
        raise ValueError(f'{where}: {ref} without quotes is an index from 0; for the bar labelled {ref} write "{ref}"')
    return labelled_index(ref, labels, where)


def check_difference(params: Any) -> None:
    """Refuse a ``difference`` of a bar chart with ``values`` that cannot be drawn or would mislead."""
    d = params.difference
    if params.changes:
        raise ValueError("difference: not with changes; use the values before and after as two bars")
    if params.horizontal:
        raise ValueError("difference: only over vertical bars; drop horizontal: true")
    start, end = d.bars(params.labels)
    if start == end:
        raise ValueError(f"difference: from and to are both the bar {params.labels[start]!r}; give two bars")
    if d.show != "value" and params.values[start] <= 0:
        raise ValueError(f"difference: no percentage from {params.values[start]:g} ({params.labels[start]!r}), only from a value above 0; use show: value")
    if d.show == "percent":
        if d.unit is not None:
            raise ValueError("difference: unit: not with show: percent, which is written in %")
        return
    if PERCENT_UNIT.search(params.unit) if d.unit is None else PERCENT_UNIT.fullmatch(d.unit.strip()):
        raise ValueError("difference: the change of values in % is in percentage points, not in %; set its unit:, e.g. ' pp', or use show: percent")
    if PERCENT_UNIT.search(params.value_format or ""):
        raise ValueError(f"difference: show: {d.show} cannot use value_format {params.value_format!r}, whose % would read as a relative change; use show: percent")


def difference_text(params: Any) -> str:
    """What stands over the bracket: the label, then the change with its sign (none when it is
    written as 0)."""
    d = params.difference
    start, end = (Decimal(repr(params.values[i])) for i in d.bars(params.labels))   # as typed: no float noise
    change = float(end - start)
    parts = []
    if d.show != "percent":
        fmt = _change_format(params.label_format(), float(start), float(end), change)
        unit = params.unit if d.unit is None else d.unit
        parts.append(_signed(change, fmt).replace(" ", NO_BREAK) + re.sub("^ ", NO_BREAK, unit))
    if d.show != "value":
        parts.append(_percent(100 * (end - start) / start))
    number = parts[0] if len(parts) == 1 else f"{parts[0]} ({parts[1]})"
    return f"{d.label} {number}".strip()


def _change_format(fmt: str, start: float, end: float, change: float) -> str:
    """``fmt``, or with more decimals where it would write ``change`` as zero or not as the difference
    of the two value labels (5.4 and 5.6 written as 5 and 6)."""
    fixed = re.search(r"(?<=\.)\d+(?=f\})", fmt)
    if fixed is None or change == 0:
        return fmt

    def written(value: float, decimals: int) -> Decimal:
        return Decimal(f"{value:.{decimals}f}")

    decimals = int(fixed[0])
    if written(change, decimals) == written(end, decimals) - written(start, decimals) != 0:
        return fmt
    more = next((k for k in range(decimals + 1, MOST_DECIMALS + 1) if written(change, k)), None)
    return fmt if more is None else f"{fmt[:fixed.start()]}{more}{fmt[fixed.end():]}"


def _percent(percent: Decimal) -> str:
    """``percent`` with its sign and at most one decimal, or more where that would falsely read as 0 or 100."""
    exact = float(percent)
    if abs(exact) >= 1e15:   # more digits than a float has
        return _signed(exact, "{:,.0f}") + "%"
    for decimals in range(1, MOST_DECIMALS + 1):
        short = float(percent.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP))
        if abs(short) != 100 or short == exact:
            break
    if short == 0:
        return _signed(exact, honest_format([exact])) + "%"
    return _signed(short, f"{{:,.{needed_decimals([short], decimals)}f}}") + "%"


def _signed(value: float, fmt: str) -> str:
    text = format_value(value, fmt)
    has_plus = re.match(r"\D*\+", text) is not None   # from a format like {:+.1f}
    return f"+{text}" if value > 0 and re.search("[1-9]", text) and not has_plus else text


def difference_label(params: Any, area: Region, size: float) -> tuple[Mobject, Region]:
    """The text at the top of ``area``, and the part of ``area`` left for the bars."""
    text = fit_text(difference_text(params), area.width, area.height * TEXT_SHARE, size=size, min_size=readable_size(), color=params.difference.color, weight=BOLD)
    text.move_to([area.center[0], area.y1 - text.height / 2, 0])
    return text, area.below(text, gap=TEXT_GAP + SHORTEST_LEG + LEG_GAP)


def difference_bracket(text: Mobject, start: tuple[float, float], end: tuple[float, float], area: Region, color: str) -> VGroup:
    """The bracket (line, arrow head and ``text``) from over the point ``start`` to over ``end``;
    ``text`` keeps its height and stands over the middle, inside ``area``."""
    middle, half = (start[0] + end[0]) / 2, text.width / 2
    text.set_x(min(max(middle, area.x0 + half), area.x1 - half))
    y = text.get_bottom()[1] - TEXT_GAP
    tip = np.array([end[0], end[1] + LEG_GAP, 0])
    corners = [[start[0], start[1] + LEG_GAP, 0], [start[0], y, 0], [end[0], y, 0], tip + UP * HEAD_SIZE / 2]
    line = VMobject().set_points_as_corners([np.array(c, dtype=float) for c in corners]).set_stroke(color, width=4)
    return VGroup(line, arrow_head(tip, DOWN, HEAD_SIZE, color), text)
