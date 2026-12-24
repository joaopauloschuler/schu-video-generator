"""Reference lines of a chart (``reference_lines``): a labelled dashed line at a fixed value, such
as a target or a limit. The params, their checks and target names, the label, and the stacking of
labels beside the plot."""

from collections.abc import Sequence

from vidgen.api import *
from vidgen.yamlload import UnchangedFloat


class ReferenceLine(SceneParams):
    """A dashed line across the plot at a fixed value, labelled with its name and value."""

    value: UnchangedFloat
    """The value the line marks; it is part of the chart's scale."""
    label: TranslatableStr = Field(min_length=1)
    """Its name, e.g. target; the value is written after it."""
    color: ThemeColor = "text"
    """Color of the line and its label."""


def check_reference_lines(lines: Sequence[ReferenceLine]) -> None:
    """Refuse two lines with one label, since ``line:<label>`` names a target."""
    labels = [line.label for line in lines]
    for i, label in enumerate(labels):
        if label in labels[:i]:
            raise ValueError(f"reference_lines[{i}]: the label {label!r} is used twice; give each line its own")


def reference_names(lines: Sequence[ReferenceLine]) -> list[str]:
    """The target names: ``line1``, ``line:<label>``, ``line2``, ..."""
    return [name for i, line in enumerate(lines, start=1) for name in (f"line{i}", f"line:{line.label}")]


def reference_label(line: ReferenceLine, value_format: str | None, unit: str, size: float, max_width: float, align: str) -> Mobject:
    """The text ``<label> <value><unit>`` in the line's color, wrapped to ``max_width``.
    Without ``value_format`` it shows the decimals this one value needs."""
    value = format_value(line.value, value_format or honest_format([line.value]), unit)
    return fit_text(f"{line.label} {value}", max_width, size=size, min_size=readable_size(), color=line.color, align=align)


def stacked(ys: list[float], gap: float | Sequence[float], low: float, high: float) -> list[float]:
    """The increasing ``ys`` moved to at least ``gap`` apart (one gap, or one per neighbouring
    pair; less when they do not fit) within ``low`` to ``high``; values already far enough apart
    stay."""
    ys = list(ys)
    gaps = [gap] * (len(ys) - 1) if isinstance(gap, (int, float)) else list(gap)
    if sum(gaps) > high - low:
        gaps = [g * (high - low) / sum(gaps) for g in gaps]
    for k in range(1, len(ys)):
        ys[k] = max(ys[k], ys[k - 1] + gaps[k - 1])
    ys[-1] = min(ys[-1], high)
    for k in range(len(ys) - 2, -1, -1):
        ys[k] = min(ys[k], ys[k + 1] - gaps[k])
    ys[0] = max(ys[0], low)
    for k in range(1, len(ys)):
        ys[k] = max(ys[k], ys[k - 1] + gaps[k - 1])
    return ys
