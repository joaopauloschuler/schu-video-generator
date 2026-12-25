"""Step 30: the shared chart helpers (``vidgen.charts``: ticks, number labels, axes, legends,
markers, least squares, title and caption), ``bar_chart`` / ``line_chart`` on them (title in the
header band, theme-sized labels in 9:16), and the ``scatter`` and ``histogram`` scene types."""

from __future__ import annotations

import datetime
import math
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from manim import DashedLine, Rectangle, Text, Triangle, tempconfig
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import beat_total, beats, laid_out, render
from test_builtin_scenes import cls_of, expected_duration, render_scene
from test_comparison_table import safe_area_of
from vidgen import runtime
from vidgen.charts import (
    ChartAxis,
    LinearFit,
    auto_legend,
    axis_ticks,
    chart_axes,
    chart_caption,
    chart_label_size,
    chart_legend,
    chart_marker,
    chart_title,
    legend_spot,
    linear_fit,
    sample_path,
    short_number,
    tick_texts,
    value_axis,
)
from vidgen.cli import main, project_problems
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.regions import Region, readable_size, region, safe_area
from vidgen.render.worker import frame_size
from vidgen.scenes.bar_chart import LEFT_GAP, MIN_BAR_SHARE, RIGHT_GAP, side_widths, widest_label
from vidgen.scenes.histogram import _count_axis, aligned_edges, nice_width
from vidgen.theme import Theme
from vidgen.validation import validation_problems

ROOT = Path(__file__).resolve().parents[1]
FPS = 5
BAD = object()   # stands for NaN or an infinity in the params of a test
NARRATION = {"pad": 0.2, "words_per_second": 4.0}
SIZES = {"landscape": (160, 90), "portrait": (90, 160)}
POINTS = {"base": [[1.3, 61], [2.7, 64], [6.7, 70, "7B"], [13, 73], [65, 80, "65B"]], "ours": [[1.0, 66], [3.8, 72, "small"], [7.0, 75]]}
VALUES = [12, 15, 17, 18, 21, 22, 22, 23, 25, 26, 27, 28, 29, 30, 31, 31, 32, 33, 34, 35, 38, 40, 43, 48, 55, 67, 88, 120]


def load(make_project, scenes: list[dict[str, Any]], **overrides: Any) -> Project:
    return Project.load(make_project(minimal_config(scenes=scenes, narration=NARRATION, **overrides)))


#: A vertical project: its theme uses the portrait type scale (``large``).
VERTICAL = {"format": {"width": 1080, "height": 1920}}


def overlaps(a: Any, b: Any) -> bool:
    return not (a.get_right()[0] <= b.get_left()[0] or b.get_right()[0] <= a.get_left()[0]
                or a.get_top()[1] <= b.get_bottom()[1] or b.get_top()[1] <= a.get_bottom()[1])


def n_beats(n: int) -> list[dict[str, str]]:
    return [{"text": "one two three four five six seven eight"} for _ in range(n)]


def scatter(**changes: Any) -> Any:
    return cls_of("scatter").validate_params({"series": POINTS, **changes}, Theme())


def histogram(**changes: Any) -> Any:
    raw = {"values": VALUES, **changes}
    return cls_of("histogram").validate_params({k: v for k, v in raw.items() if v is not None}, Theme())


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


@pytest.fixture(params=["landscape", "portrait"])
def frame(request: pytest.FixtureRequest, make_project) -> Iterator[str]:
    """A project context and Manim's config set to a 16:9 or 9:16 frame."""
    runtime.set_context(Project.load(make_project()))
    w, h = SIZES[request.param]
    fw, fh = frame_size(w, h)
    with tempconfig({"pixel_width": w, "pixel_height": h, "frame_width": fw, "frame_height": fh, "verbosity": "ERROR"}):
        yield request.param
    runtime.clear_context()


# ----- numbers ---------------------------------------------------------------------------------------


def test_axis_ticks_linear_and_log() -> None:
    assert axis_ticks(1.2, 2.25) == [1.0, 1.25, 1.5, 1.75, 2.0, 2.25]
    assert axis_ticks(3, 70, 6, log=True) == [2.0, 5.0, 10.0, 20.0, 50.0, 100.0]       # two decades: 1-2-5
    ticks = axis_ticks(0.03, 5000, 6, log=True)
    assert ticks[0] <= 0.03 and ticks[-1] >= 5000 and len(ticks) <= 6
    assert all(math.log10(t) == round(math.log10(t)) for t in ticks)                    # powers of ten
    assert axis_ticks(1, 1e9, 4, log=True) == [1.0, 1e3, 1e6, 1e9]                        # every third decade
    with pytest.raises(VidgenError, match="positive"):
        axis_ticks(0, 10, log=True)


@pytest.mark.parametrize(
    ("value", "decimals", "text"),
    [(1500, None, "1.5k"), (2_000_000, None, "2M"), (3.2e9, None, "3.2B"), (999, None, "999"), (0.05, None, "0.05"), (12, None, "12"),
     (-45_000, None, "-45k"), (1500, 2, "1.50k"), (7, 1, "7.0")],
)
def test_short_number(value: float, decimals: int | None, text: str) -> None:
    assert short_number(value, decimals) == text


def test_tick_texts() -> None:
    assert tick_texts([1.4, 1.6, 1.8]) == ["1.4", "1.6", "1.8"]
    assert tick_texts([0, 1000, 2000]) == ["0", "1,000", "2,000"]
    assert tick_texts([0, 20000, 40000]) == ["0", "20k", "40k"]
    assert tick_texts([0, 2.5e6, 5e6], unit=" €") == ["0 €", "2.5M €", "5.0M €"]
    assert tick_texts([0.5, 1.0], "{:.0%}") == ["50%", "100%"]
    assert tick_texts([0.01, 1, 100, 10000], log=True) == ["0.01", "1", "100", "10k"]


@pytest.mark.parametrize(
    ("value", "decimals", "text"),
    [(999_950, None, "1M"), (-999_950, None, "-1M"), (999_996, 2, "1.00M"), (999.9996, None, "1k"), (999_949, None, "999.9k"), (1e15, None, "1000T"),
     (-1e-4, None, "-0.0001"), (-0.001, 2, "0.00"), (0.0005, None, "0.0005"), (0.0015, None, "0.002"), (0.00012345, None, "0.000123"), (0, None, "0"), (-0.0, None, "0")],
)
def test_short_number_rounding_and_small_values(value: float, decimals: int | None, text: str) -> None:
    assert short_number(value, decimals) == text


@pytest.mark.parametrize(
    ("ticks", "texts"),
    [
        ([0.0001, 0.0002, 0.0003, 0.0004, 0.0005], ["0.0001", "0.0002", "0.0003", "0.0004", "0.0005"]),
        ([0, 0.005, 0.01, 0.015, 0.02], ["0.000", "0.005", "0.010", "0.015", "0.020"]),
        ([1, 1.0025, 1.005], ["1.0000", "1.0025", "1.0050"]),
        ([1e6, 1_000_050, 1_000_100, 1_000_150, 1_000_200], ["1,000,000", "1,000,050", "1,000,100", "1,000,150", "1,000,200"]),
        ([20_000, 20_001, 20_002], ["20,000", "20,001", "20,002"]),
        ([5.0, 5.0], ["5", "5"]),
        ([0, 2e-9, 4e-9], ["0.000000000", "0.000000002", "0.000000004"]),
        ([0, 1e-11, 2e-11], ["0", "10⁻¹¹", "2 × 10⁻¹¹"]),       # closer than 10 decimals can tell
        ([-1e-11, 0, 1e-11], ["-10⁻¹¹", "0", "10⁻¹¹"]),
        ([1e-10, 1.2e-10, 1.4e-10], ["10⁻¹⁰", "1.2 × 10⁻¹⁰", "1.4 × 10⁻¹⁰"]),
        ([0, 1.5e-10, 3e-10], ["0", "1.5 × 10⁻¹⁰", "3 × 10⁻¹⁰"]),
        ([-1, 5.5e-17, 1], ["-1", "0", "1"]),                   # float noise
    ],
)
def test_tick_texts_close_ticks_differ(ticks: list[float], texts: list[str]) -> None:
    assert tick_texts(ticks) == texts
    assert tick_texts(ticks, unit=" m") == [t + " m" for t in texts]


@pytest.mark.parametrize(
    ("ticks", "texts"),
    [
        ([1.0e6, 1.025e6, 1.05e6], ["1.000M", "1.025M", "1.050M"]),
        ([0, 1, 20_000], ["0", "0.001k", "20.000k"]),
        ([0, 1 / 3, 2 / 3, 1], ["0.00", "0.33", "0.67", "1.00"]),   # near enough for the gap
        ([0, 0.375, 0.75, 1.125], ["0.000", "0.375", "0.750", "1.125"]),
        ([12_500.123], ["12.5k"]),                                 # one tick: no gap to compare with
        ([], []),
    ],
)
def test_tick_texts_are_close_to_their_ticks(ticks: list[float], texts: list[str]) -> None:
    assert tick_texts(ticks) == texts


def test_value_axis_labels_every_tick_as_it_is() -> None:
    assert value_axis([0, 0.12]).labels == ("0.000", "0.025", "0.050", "0.075", "0.100", "0.125")
    assert value_axis([0, 0.12], fmt="{:.2f}").labels[1:3] == ("0.03", "0.05")   # a given format is kept
    assert tick_texts([0.025, 0.05], log=True) == ["0.025", "0.05"]


@pytest.mark.parametrize(
    ("ticks", "options", "texts"),
    [
        ([2010, 2015, 2020], {}, ["2010", "2015", "2020"]),
        ([2015, 2017.5, 2020], {}, ["2015.0", "2017.5", "2020.0"]),
        ([2015, 2015.125, 2015.25], {}, ["2015.000", "2015.125", "2015.250"]),
        ([0, 1000, 2000], {}, ["0", "1,000", "2,000"]),
        ([2000, 2100, 2200], {}, ["2,000", "2,100", "2,200"]),
        ([2010, 2020], {"unit": " m"}, ["2,010 m", "2,020 m"]),
        ([2010, 2020], {"fmt": "{:,.0f}"}, ["2,010", "2,020"]),
        ([], {}, []),
    ],
)
def test_tick_texts_of_years(ticks: list[float], options: dict[str, str], texts: list[str]) -> None:
    assert tick_texts(ticks, years=True, **options) == texts


def test_an_axis_reads_as_years_only_when_asked() -> None:
    assert tick_texts([2010, 2020]) == ["2,010", "2,020"]
    assert value_axis([2010, 2020], max_ticks=3).labels[0] == "2,010"
    assert value_axis([2010, 2020], max_ticks=3, years=True).labels[0] == "2010"


def test_tick_texts_small_log_ticks() -> None:
    assert tick_texts([1e-5, 1e-4, 1e-3, 1e-2], log=True) == ["0.00001", "0.0001", "0.001", "0.01"]
    assert tick_texts([1e-10, 1e-8, 1e-6], log=True) == ["10⁻¹⁰", "10⁻⁸", "0.000001"]


def test_linear_fit() -> None:
    fit = linear_fit([1, 2, 3, 4], [3, 5, 7, 9])
    assert fit.slope == pytest.approx(2) and fit.intercept == pytest.approx(1) and fit.r2 == pytest.approx(1)
    assert fit(10) == pytest.approx(21)
    assert fit.equation() == "y = 2x + 1"
    assert linear_fit([0, 1, 2], [1, 0, -1.5]).equation().startswith("y = −1.25x + ")
    noisy = linear_fit([1, 2, 3, 4, 5], [2, 1, 4, 3, 5])
    assert 0 < noisy.r2 < 1
    assert linear_fit([1, 2], [5, 5]).r2 == linear_fit([1, 2, 3], [0.1, 0.1, 0.1]).r2 == 1.0
    with pytest.raises(VidgenError, match="two points with different x"):
        linear_fit([1, 1], [2, 3])


@pytest.mark.parametrize(
    ("xs", "ys", "text"),
    [
        ([1, 2, 3], [2, 4, 6], "y = 2x"),
        ([2020, 2021, 2023], [202.0, 202.1, 202.3], "y = 0.1x"),            # far from x = 0
        ([1, 2, 3], [-0.1, -0.1, -0.1], "y = −0.1"),
        ([1, 2, 3], [0, 0, 0], "y = 0"),
        ([1, 2, 3], [1e-9, 2e-9, 3.1e-9], "y = 1.05×10⁻⁹x − 6.67×10⁻¹¹"),   # small data, not noise
        ([1, 2, 3], [1e6 + 1e-4, 1e6 + 2e-4, 1e6 + 3e-4], "y = 0.0001x + 1,000,000"),
        ([0, 1000], [1e-6, 1000 + 1e-6], "y = 1x + 10⁻⁶"),
    ],
)
def test_equation_leaves_out_only_float_noise(xs: list[float], ys: list[float], text: str) -> None:
    assert linear_fit(xs, ys).equation() == text


@pytest.mark.parametrize(
    ("slope", "intercept", "text"),
    [
        (0.524, -1.3, "y = 0.524x − 1.3"),
        (1234.5, 56789, "y = 1,234x + 56,789"),
        (999.6, 0, "y = 1,000x"),
        (-1.2e-5, 1.234e-5, "y = −1.2×10⁻⁵x + 1.23×10⁻⁵"),
        (2.5e9, 1e-6, "y = 2.5×10⁹x + 10⁻⁶"),
    ],
)
def test_equation_writes_no_programmer_exponent(slope: float, intercept: float, text: str) -> None:
    assert LinearFit(slope, intercept, 1.0).equation() == text


@pytest.mark.parametrize(
    ("r2", "text"),
    [(0.87, "0.87"), (0.5, "0.50"), (1.0, "1.00"), (1 - 1e-16, "1.00"), (0.998, "0.998"), (0.9996, "0.9996"), (0.004, "0.004"), (-1e-17, "0.00")],
)
def test_r2_text_is_no_false_zero_or_one(r2: float, text: str) -> None:
    assert LinearFit(1.0, 0.0, r2).r2_text() == "R² = " + text


def test_line_chart_end_labels_decide_the_decimals() -> None:
    def label_format(**params: Any) -> str:
        return cls_of("line_chart").Params(x=[1, 2, 3, 4], **params).label_format()

    assert label_format(series={"a": [1.0001, 1.0002, 1.0003, 2]}) == "{:,.0f}"      # interior points have no label
    assert label_format(series={"a": [1, 2, 3, 0.998], "b": [1, 2, 0.999, None]}) == "{:,.3f}"
    assert label_format(series={"a": [1, 2, 3, 4]}, changes=[[1, 2, 3, 3.999]]) == "{:,.3f}"
    assert label_format(series={"a": [1, 2, 3, 0.998]}, value_format="{:.1f}") == "{:.1f}"


def test_value_axis() -> None:
    axis = value_axis([1.48, 2.25], max_ticks=5)
    assert (axis.lo, axis.hi) == (1.25, 2.25) and axis.labels[0] == "1.25"
    fixed = value_axis([3, 7], lo=2, hi=8)
    assert (fixed.lo, fixed.hi) == (2, 8) and all(2 <= t <= 8 for t in fixed.ticks)
    assert value_axis([3, 9], include_zero=True).lo == 0
    log = value_axis([12, 20000], log=True, unit=" rps", title="load")
    assert log.log and log.ticks[0] == 10 and log.labels[-1] == "100k rps" and log.title == "load"
    assert log.fraction(log.lo) == pytest.approx(0) and log.fraction(log.hi) == pytest.approx(1)
    assert log.fraction(1000) == pytest.approx(0.5)    # 10 .. 100k: 1k is halfway in decades
    with pytest.raises(VidgenError, match="positive"):
        value_axis([0, 5], log=True)
    with pytest.raises(VidgenError, match="one label per tick"):
        ChartAxis(0, 1, (0.0, 1.0), ("0",))


# ----- layout helpers (16:9 and 9:16) ------------------------------------------------------------------


@pytest.mark.slow
def test_chart_axes_fit_the_area_with_readable_labels(frame: str) -> None:
    area = safe_area()
    x = ChartAxis(1, 20, tuple(float(i) for i in range(1, 21)), tuple(str(i) for i in range(1, 21)), title="epoch")
    y = value_axis([0.2, 9.7], title="loss")
    axes = chart_axes(area, x, y, grid="both", lines="xy")
    group = axes.group
    assert area.contains(group, tolerance=1e-6)
    floor = readable_size()
    for label in axes.x_labels + axes.y_labels:
        assert label.font_size >= floor - 1e-6
    assert axes.label_size == chart_label_size() >= floor
    # 20 x labels do not fit side by side in 9:16: thinned to every k-th, never colliding
    lefts = [t.get_left()[0] for t in axes.x_labels]
    rights = [t.get_right()[0] for t in axes.x_labels]
    assert all(r < l2 for r, l2 in zip(rights, lefts[1:]))
    if frame == "portrait":
        assert len(axes.x_labels) < 20
    assert axes.x_title is not None and axes.y_title is not None
    assert axes.y_title.get_bottom()[1] > axes.plot.y1      # the y title stands above the plot
    assert axes.x_title.get_top()[1] < axes.plot.y0
    assert np.allclose(axes.point(1, y.lo)[:2], [axes.plot.x0, axes.plot.y0])
    assert np.allclose(axes.point(20, y.hi)[:2], [axes.plot.x1, axes.plot.y1])
    assert len(axes.lines) == 2 and len(axes.grid) > 0


@pytest.mark.slow
def test_chart_axes_keep_room_and_label_sizes_follow_the_theme(frame: str) -> None:
    area = safe_area()
    x, y = value_axis([0, 10]), value_axis([0, 5])
    plain = chart_axes(area, x, y)
    roomy = chart_axes(area, x, y, right=1.5, top=1.0)
    assert roomy.plot.x1 == pytest.approx(area.x1 - 1.5) and roomy.plot.y1 == pytest.approx(plain.plot.y1 - 1.0)
    assert plain.plot.x1 < area.x1                     # the last x label, centred on the end, stays inside
    big = chart_axes(area, x, y, size="body")
    assert big.label_size == runtime.current_theme().size("body") > plain.label_size
    assert chart_label_size(8) == pytest.approx(readable_size())   # never below the floor


@pytest.mark.slow
def test_x_tick_labels_stand_on_one_baseline(frame: str) -> None:
    area = Region(-3, -1.5, 3, 1.5)
    labels = ("Jan", "July", "Aug")
    axes = chart_axes(area, ChartAxis(0, 2, (0, 1, 2), labels), value_axis([0, 2]))
    jan, july, aug = axes.x_labels
    assert jan[1].get_bottom()[1] == pytest.approx(july[1].get_bottom()[1], abs=0.01) == aug[1].get_bottom()[1]   # a, u, u
    assert min(label.get_bottom()[1] for label in axes.x_labels) == pytest.approx(area.y0)


def test_legend_names_stand_on_one_baseline_beside_their_swatches(frame: str) -> None:
    legend = chart_legend([("Hens", "primary", "box"), ("Groups", "accent", "line"), ("nets", "text", "circle")], 50)
    [row] = legend
    (_, hens), (_, groups), (_, nets) = row
    bottoms = [hens[2].get_bottom()[1], groups[1].get_bottom()[1], nets[0].get_bottom()[1]]   # n, r, n
    assert bottoms == pytest.approx([bottoms[0]] * 3, abs=5e-3)
    assert all(mark.get_y() == pytest.approx(hens[0].get_y(), abs=5e-3) for mark, _ in row)   # the middle of the H


def test_legend_spot_and_auto_legend(frame: str) -> None:
    plot = Region(-3, -3, 3, 3)
    assert np.allclose(legend_spot((1.0, 0.5), plot, []), [3 - 0.15 - 0.5, 3 - 0.15 - 0.25, 0])   # top right first
    top_right = [[2.5, 2.7, 0]]
    spot = legend_spot((1.0, 0.5), plot, top_right)
    assert spot[0] < 0 and spot[1] > 0                                                            # then top left
    corners = [[2.5, 2.7, 0], [-2.5, 2.7, 0], [2.5, -2.7, 0], [-2.5, -2.7, 0]]
    assert legend_spot((1.0, 0.5), plot, corners) is None
    assert legend_spot((7.0, 0.5), plot, []) is None                                              # too wide
    entries = [("baseline", "primary", "line"), ("sparse", "secondary", "circle"), ("third", "tertiary", "box")]
    legend, centre = auto_legend(entries, plot, [], 6.0)
    assert centre is not None and len(legend) == 2 and plot.contains(legend)                     # framed: box + rows
    assert legend.z_index == 1
    path = sample_path([np.array([-3, 3, 0]), np.array([3, -3, 0])])
    legend, centre = auto_legend(entries, Region(-3, -3, 3, 3), np.vstack([path, sample_path([np.array([-3, -3, 0]), np.array([3, 3, 0])])]), 6.0)
    assert centre is None and len(legend) >= 1                                                   # both diagonals: no free corner
    stacked = chart_legend(entries, 10.0, stack=True)
    assert len(stacked) == 3 and len(chart_legend(entries, 10.0)) == 1


@pytest.mark.slow
def test_markers_title_and_caption(frame: str) -> None:
    for kind in ("circle", "square", "triangle", "diamond"):
        mark = chart_marker(kind, 0.1, "primary")
        assert 0.15 < max(mark.width, mark.height) < 0.3
    with pytest.raises(VidgenError, match="unknown marker"):
        chart_marker("star", 0.1, "primary")
    title = chart_title("A fairly long chart title that has to wrap in a narrow frame")
    header = region("header")
    assert header.contains(title, tolerance=1e-6)
    assert abs(title.get_center()[0] - header.center[0]) < 1e-6
    body = safe_area().below(title, gap=0.45)
    cap = chart_caption("Source: somewhere", body)
    assert abs(cap.get_bottom()[1] - body.y0) < 1e-6


# ----- scatter: params ---------------------------------------------------------------------------------


def test_scatter_params_forms_and_refs() -> None:
    p = scatter()
    series = p.series_list()
    assert [s.name for s in series] == ["base", "ours"] and series[0].points[2].label == "7B"
    assert (p.reveal, p.trend, p.show_labels, p.show_legend()) == ("series", "none", "all", True)
    listed = scatter(series=[{"name": "a", "points": [{"x": 1, "y": 2, "group": "g"}, [2, 3]], "marker": "diamond", "color": "accent"}])
    assert listed.series_list()[0].points[0].group == "g" and not listed.show_legend()
    assert p.point_ref("ours@2") == (1, 1) and p.point_ref("ours@small") == (1, 1) and p.point_ref("7B") == (0, 2)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"series": {"a": [[1]]}}, "[x, y] or [x, y, label]"),
        ({"series": [{"name": "a", "points": [[1, 2]]}, {"name": "a", "points": [[2, 3]]}]}, "series name 'a' is used twice"),
        ({"series": {"a": [[1, 2, "p"], [2, 3, "p"]]}}, "point label 'p' is used twice"),
        ({"x_log": True, "series": {"a": [[0, 1], [2, 3]]}}, "x_log needs positive values"),
        ({"x_max": 10}, "lies outside x_min..x_max"),
        ({"y_min": 5, "y_max": 1}, "y_max must be greater"),
        ({"trend": "all", "y_log": True}, "trend lines need linear axes"),
        ({"trend": "each", "series": {"a": [[1, 2], [1, 3]]}}, "at least two different x"),
        ({"trend_label": "r2"}, "trend_label needs a trend"),
        ({"reveal": "groups"}, "needs points with a group"),
        ({"highlight": ["base@9"]}, "series 'base' has no point '9'"),
        ({"highlight": ["nobody@1"]}, "no series 'nobody'"),
        ({"highlight": ["huge"]}, "is not '<series>@<N>'"),
        ({"series": {"a": [[1, 2, "x"]], "b": [[2, 3, "x"]]}, "highlight": ["x"]}, "several series"),
        ({"point_radius": 0}, "greater than 0"),
        ({"x_format": "{:q}"}, "invalid number format"),
    ],
)
def test_scatter_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        scatter(**changes)
    assert message in str(caught.value)


def test_scatter_target_names() -> None:
    cls = cls_of("scatter")
    names = cls.target_names(scatter(title="T", trend="each"))
    assert names[:3] == ["title", "axes", "legend"]
    assert names[3:5] == ["series1", "series:base"] and "point:base@1" in names and "point:base@7B" in names
    assert names[-3:] == ["trend", "trend:base", "trend:ours"]
    one = cls.target_names(scatter(series={"a": [[1, 2, "2"], [2, 3, "top"]]}))
    assert one == ["axes", "series1", "series:a", "point:a@1", "point:a@2", "point:a@top"]   # a label that is a number names nothing


# ----- every chart: finite numbers; line_chart: x labels ------------------------------------------------


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize(
    ("kind", "good", "data", "limit"),
    [
        ("bar_chart", {"labels": ["a", "b"], "values": [1, 2]}, {"values": [1, BAD]}, "baseline"),
        ("line_chart", {"x": [1, 2], "series": {"a": [1, 2]}}, {"series": {"a": [1, BAD]}}, "y_min"),
        ("scatter", {"series": {"a": [[1, 2], [2, 3]]}}, {"series": {"a": [[1, 2], [2, BAD]]}}, "x_max"),
        ("histogram", {"values": [1, 2, 3]}, {"values": [1, 2, BAD]}, "bin_width"),
        ("pie", {"labels": ["a", "b"], "values": [1, 2]}, {"values": [1, BAD]}, None),
        ("heatmap", {"values": [[1, 2], [3, 4]]}, {"values": [[1, 2], [3, BAD]]}, "scale_max"),
        ("map", {"values": {"FRA": 1, "DEU": 2}}, {"values": {"FRA": 1, "DEU": BAD}}, "scale_min"),
    ],
)
def test_charts_refuse_nan_and_infinity(kind: str, good: dict[str, Any], data: dict[str, Any], limit: str | None, value: float) -> None:
    def put(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: put(x) for k, x in v.items()}
        return [put(x) for x in v] if isinstance(v, list) else value if v is BAD else v

    model = cls_of(kind).Params
    model.model_validate(good)
    for bad in [data] + ([{limit: BAD}] if limit else []):
        with pytest.raises(ValidationError) as caught:
            model.model_validate(good | put(bad))
        problems = [p for p in validation_problems(caught.value, ("params",), model) if "finite number" in p.message]
        assert problems and problems[0].message.endswith(f"finite number; got {value}")
        assert problems[0].location.startswith(f"params.{next(iter(bad))}")


@pytest.mark.parametrize(
    ("xs", "fmt", "texts"),
    [
        ([1990.5, 2020], None, ["1990.5", "2020"]),
        ([-5, 0, 5], None, ["-5", "0", "5"]),
        ([1e6, 2e6], None, ["1M", "2M"]),
        ([-2e6, -1e6, 0], None, ["-2M", "-1M", "0"]),
        ([1250000, 1250001], None, ["1,250,000", "1,250,001"]),
        ([1.5, 1e6], None, ["1.5", "1M"]),
        ([1e-5, 0.5], None, ["0.00001", "0.5"]),
        ([-1e-5, 1e6, 1e6 + 0.25], None, ["-0.00001", "1,000,000", "1,000,000.25"]),
        ([1e6, 2e6], "{:g}", ["1e+06", "2e+06"]),
        (["low", "high"], None, ["low", "high"]),
    ],
)
def test_line_chart_x_labels_differ_and_are_readable(xs: list[Any], fmt: str | None, texts: list[str]) -> None:
    cls = cls_of("line_chart")
    p = cls.Params(x=xs, series={"a": [1.0] * len(xs)}, x_format=fmt)
    assert cls.x_texts(p) == texts
    assert [n for n in cls.target_names(p) if n.startswith("point:")] == [f"point:a@{t}" for t in texts]


REPORTED_DATES = ["2024-01-01", "2024-02-01", "2024-12-01"]


def dated(x: list[Any], **params: Any) -> Any:
    """The params of a line chart over ``x``."""
    return cls_of("line_chart").Params(x=x, series={"a": [float(i) for i in range(len(x))]}, **params)


@pytest.mark.parametrize(
    ("x", "texts", "positions"),
    [
        (REPORTED_DATES, REPORTED_DATES, [2024, 2024 + 31 / 366, 2024 + 335 / 366]),
        ([datetime.date(2024, 1, 1), "2024-2", "2024-12-1"], ["2024-01-01", "2024-2", "2024-12-1"], [2024, 2024 + 31 / 366, 2024 + 335 / 366]),
        (["2021", "2023", "2024"], ["2021", "2023", "2024"], [2021, 2023, 2024]),
        ([2023, "2023-07", datetime.date(2024, 1, 1)], ["2023", "2023-07", "2024-01-01"], [2023, 2023 + 181 / 365, 2024]),
        ([2021, 2023, 2024], ["2021", "2023", "2024"], [2021, 2023, 2024]),   # numbers, as before
        (["Q1", "Q2", "Q3"], ["Q1", "Q2", "Q3"], [0, 1, 2]),
        (["2024-01", "2024-05", "later"], ["2024-01", "2024-05", "later"], [0, 1, 2]),   # not all are dates
    ],
)
def test_line_chart_puts_dates_at_their_true_positions(x: list[Any], texts: list[str], positions: list[float]) -> None:
    p = dated(x)
    assert cls_of("line_chart").x_texts(p) == texts
    assert p.x_positions() == pytest.approx(positions)


@pytest.mark.parametrize(
    ("x", "message"),
    [
        (["2024-01-01", "2024-02-01", "2024-01-15"], "x[2] ('2024-01-15') does not come after x[1] ('2024-02-01'); dates must increase (or set x_spacing: even)"),
        (["2024", "2024-01-01"], "x[1] ('2024-01-01') does not come after x[0] ('2024')"),
        (["2160", "1080"], "set x_spacing: even"),
        (["2024-12", "2024-13"], "x[1] ('2024-13') is not a date that exists; correct it (or set x_spacing: even)"),
        (["2024-02-28", "2024-02-30"], "x[1] ('2024-02-30') is not a date that exists"),
        ([datetime.datetime(2024, 1, 1, 10), "2024-02"], "x[0]: times of day are not supported; use dates"),
    ],
)
def test_line_chart_refuses_dates_it_cannot_place(x: list[Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        dated(x)


@pytest.mark.parametrize("x", [REPORTED_DATES, ["2024-02-01", "2024-01-15", "2024-13"], [datetime.date(2024, 2, 1), "2024-01-15"]])
def test_x_spacing_even_keeps_dates_at_equal_distances_in_any_order(x: list[Any]) -> None:
    assert dated(x, x_spacing="even").x_positions() == list(range(len(x)))


def test_line_chart_labels_of_dates(frame: str, make_project) -> None:
    """Each label stands under its point inside the safe area; dates that cluster keep the first
    and last label and every one with room, and a date without a label keeps its target."""
    x = ["2023-01-01", "2024-01-02", "2024-01-05", "2024-01-09", "2025-01-01"]
    scene_spec = {"id": "c", "type": "line_chart", "params": {"x": x, "series": {"a": [1, 2, 3, 4, 5]}}, "beats": [{"text": "one two"}]}
    scene = laid_out(load(make_project, [scene_spec]), "c")
    axes = scene._axes_now
    labels = axes.x_labels
    assert [t.original_text for t in labels] == ["2023-01-01", "2024-01-02", "2025-01-01"]
    assert all(a.get_right()[0] < b.get_left()[0] for a, b in zip(labels, labels[1:]))
    assert labels[0].get_center()[0] == pytest.approx(axes.plot.x0) and labels[-1].get_center()[0] == pytest.approx(axes.plot.x1)
    assert labels[0].get_left()[0] >= scene.safe_area.x0 - 1e-6
    assert scene.find_targets("point:a@2024-01-05")


def test_a_cursor_counts_dates_from_one(frame: str, make_project) -> None:
    scene_spec = {"id": "c", "type": "line_chart", "params": {"x": REPORTED_DATES, "series": {"a": [10, 20, 30]}}, "beats": [{"text": "one two"}]}
    scene = laid_out(load(make_project, [scene_spec]), "c")
    cursor = scene.traced_item(scene.find_targets("series1")[0])
    assert [cursor.goal(to, None) for to in (1, 2, 3)] == scene._xs
    assert cursor.goal(2.5, None) == pytest.approx((scene._xs[1] + scene._xs[2]) / 2)
    cursor.place(cursor.goal(2, None))
    assert cursor.dot.get_center()[0] == pytest.approx(scene._axes_now.plot.x0 + 31 / 335 * scene._axes_now.plot.width)


def test_dates_keep_their_true_positions_in_a_translated_chart_that_changes(frame: str, make_project) -> None:
    params = {"x": [datetime.date.fromisoformat(x) for x in REPORTED_DATES], "series": {"users": [10, 20, 30]}, "changes": [[10, 30, 20]]}
    scene_spec = {"id": "c", "type": "line_chart", "params": params, "beats": [{"text": "one two"}, {"text": "three"}]}
    root = make_project(minimal_config(scenes=[scene_spec], variants={"de": {"language": "de", "translations": "de.yaml"}}))
    entries = {'scenes.c.params.series{"users"}': {"source": "users", "text": "Nutzer"}}
    (root / "de.yaml").write_text(yaml.safe_dump({"version": 1, "language": "de", "entries": entries}), encoding="utf-8")
    scene = laid_out(Project.load(root, variant="de"), "c")
    plot, dot = scene._axes_now.plot, scene.find_targets("point:Nutzer@2024-02-01")[0].mobject
    true_x = pytest.approx(plot.x0 + 31 / 335 * plot.width)
    assert dot.get_center()[0] == true_x and dot.get_center()[1] == pytest.approx(plot.center[1])
    scene.play_change(0, 1)
    assert dot.get_center()[0] == true_x and dot.get_center()[1] == pytest.approx(plot.y1)


@pytest.mark.slow
@pytest.mark.render
def test_line_chart_of_dates_renders_in_portrait(make_project, media: Path) -> None:
    scene_spec = {"id": "c", "type": "line_chart", "params": {"x": REPORTED_DATES, "series": {"a": [10, 20, 30]}},
                  "beats": [{"text": "one two three", "actions": [{"trace": "series1", "to": 2}]}]}
    size = (90, 160)
    scene = render(load(make_project, [scene_spec], format={"width": 1080, "height": 1920}), "c", media, size=size)
    assert scene._cursors[0].x == pytest.approx(scene._xs[1])
    assert all(safe_area_of(size).contains(mob, tolerance=0.02) for mob in scene.mobjects)


def test_only_open_ends_may_be_infinite() -> None:
    """Ranges that are cut to what is drawn may have an open end; NaN is no end."""
    from vidgen.scenes.function_plot import PlotFunction
    from vidgen.scenes.plot_parts import PlotFit
    from vidgen.scenes.video_clip import TitleOver

    assert PlotFunction(expr="x", domain=[0, math.inf]).domain == (0, math.inf)
    assert PlotFit(series="a", range=[-math.inf, 5]).range == (-math.inf, 5)
    assert TitleOver(end=math.inf).opacity(1e6) == 1.0
    for model, bad in ((PlotFunction, {"expr": "x", "domain": [0, math.nan]}), (PlotFit, {"series": "a", "range": [math.nan, 5]}), (TitleOver, {"end": math.nan})):
        with pytest.raises(ValidationError):
            model.model_validate(bad)


# ----- line_chart: params ------------------------------------------------------------------------------


def test_line_chart_refuses_a_value_outside_the_given_axis() -> None:
    def chart(values: list[float | None], **bounds: float) -> Any:
        return cls_of("line_chart").validate_params({"x": [1, 2, 3], "series": {"A": values}, **bounds}, Theme())

    assert chart([0, None, 100], y_min=0, y_max=100)      # on the bounds, and a missing value
    assert chart([-1e-17, 0.2, 0.1 + 0.2], y_min=0, y_max=0.3)      # float noise
    with pytest.raises(ValidationError, match=r"series 'A' value 3 \(120\) is above y_max \(100\); raise y_max or leave it out"):
        chart([1, None, 120], y_max=100)
    with pytest.raises(ValidationError, match=r"series 'A' value 1 \(-2\) is below y_min \(0\); lower y_min or leave it out"):
        chart([-2, 1, 3], y_min=0)
    with pytest.raises(ValidationError, match=r"\(1000001\) is above y_max \(1000000\)"):
        chart([1, 2, 1000001], y_max=1000000)


# ----- histogram: params -------------------------------------------------------------------------------


def test_nice_widths_and_aligned_edges() -> None:
    assert [nice_width(w) for w in (0.7, 1.4, 3.3, 7.4, 23)] == [0.5, 1, 2.5, 10, 25]
    assert aligned_edges(12, 120, 10) == [10.0 + 10 * k for k in range(12)]
    assert aligned_edges(0.03, 0.31, 0.1) == [0.0, 0.1, 0.2, 0.3, 0.4]
    assert aligned_edges(5, 20, 10, start=5) == [5.0, 15.0, 25.0]


def test_histogram_small_edges_have_distinct_labels() -> None:
    p = histogram(values=None, counts=[1, 3, 2, 1], edges=[0.0001, 0.0002, 0.0003, 0.0004, 0.0005])
    assert p.bin_labels() == ["0.0001-0.0002", "0.0002-0.0003", "0.0003-0.0004", "0.0004-0.0005"]
    assert p.bin_index("0.0001-0.0002") == 0


def test_histogram_bins() -> None:
    auto = histogram()
    edges = auto.bin_edges()
    assert edges[0] <= min(VALUES) and edges[-1] >= max(VALUES)
    w = edges[1] - edges[0]
    assert nice_width(w) == pytest.approx(w) and all(e / w == pytest.approx(round(e / w)) for e in edges)
    assert sum(auto.bin_counts()) == len(VALUES)
    assert histogram(bins=4).bin_edges() == pytest.approx(list(np.linspace(12, 120, 5)))
    assert histogram(bin_width=25).bin_edges() == [0.0, 25.0, 50.0, 75.0, 100.0, 125.0]
    ranged = histogram(bin_width=10, bin_range=[20, 60])
    assert ranged.bin_edges() == [20.0, 30.0, 40.0, 50.0, 60.0] and sum(ranged.bin_counts()) == len([v for v in VALUES if 20 <= v <= 60])
    assert histogram(bin_width=10).bin_labels()[:2] == ["10-20", "20-30"]
    for rule in ("sturges", "sqrt", "fd"):
        e = histogram(bins=rule).bin_edges()
        assert nice_width(e[1] - e[0]) == pytest.approx(e[1] - e[0]) and e[0] <= 12 and e[-1] >= 120
    given = histogram(values=[], counts=[1, 3, 2], edges=[0, 10, 20, 30])
    assert given.bin_counts() == [1, 3, 2] and given.bin_labels() == ["0-10", "10-20", "20-30"]
    mean, median = given.stats()
    assert mean == pytest.approx((5 + 45 + 50) / 6) and median == pytest.approx(10 + 10 * (3 - 1) / 3)
    assert histogram().stats() == (pytest.approx(np.mean(VALUES)), pytest.approx(np.median(VALUES)))
    assert histogram(bin_width=10, highlight=[0, "30-40"]).bin_index("30-40") == 2
    big = histogram(values=[1000, 25000, 48000, 52000], bin_width=10000)
    assert big.bin_labels()[0] == "0-10k"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"values": None}, "either values"),
        ({"counts": [1, 2], "edges": [0, 1, 2]}, "either values"),
        ({"values": None, "counts": [1, 2], "edges": [0, 1]}, "one more entry than counts"),
        ({"values": None, "counts": [1, 2], "edges": [0, 2, 1]}, "increasing"),
        ({"values": None, "counts": [1, -2], "edges": [0, 1, 2]}, "must not be negative"),
        ({"values": None, "counts": [1, 2], "edges": [0, 1, 2], "bin_width": 1}, "counts come with their edges"),
        ({"edges": [0, 1]}, "edges go with counts"),
        ({"bins": 0}, "bins must be 1.."),
        ({"bin_width": 0.1}, "use a larger bin_width"),
        ({"bin_range": [5, 1]}, "high > low"),
        ({"bin_range": [500, 600]}, "the histogram is empty"),
        ({"compare": {"name": "b"}}, "either values or counts"),
        ({"bin_width": 10, "compare": {"counts": [1, 2]}}, "one count per bin"),
        ({"bin_width": 10, "highlight": [40]}, "out of range"),
        ({"bin_width": 10, "highlight": ["15-25"]}, "is not a bin"),
    ],
)
def test_histogram_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        histogram(**changes)
    assert message in str(caught.value)


DICE = [1, 2, 3, 4, 5, 6] * 10


@pytest.mark.parametrize(
    ("changes", "labels", "counts"),
    [
        ({"values": DICE}, ["1", "2", "3", "4", "5", "6"], [10] * 6),
        ({"values": DICE, "bin_width": 1}, ["1", "2", "3", "4", "5", "6"], [10] * 6),
        ({"values": [0, 1, 1, 2, 2, 2, 3, 3, 4]}, ["0", "1", "2", "3", "4"], [1, 2, 3, 2, 1]),
        ({"values": [3, 3, 3]}, ["3"], [3]),
        ({"values": [-2, -1, -1, 1]}, ["-2", "-1", "0", "1"], [1, 2, 0, 1]),
        ({"values": [2010, 2011, 2011, 2013]}, ["2010", "2011", "2012", "2013"], [1, 2, 0, 1]),
        ({"values": list(range(20)) * 200}, [str(n) for n in range(20)], [200] * 20),   # more than 12 numbers, automatic width 1
    ],
)
def test_histogram_gives_each_whole_number_its_bin(changes: dict[str, Any], labels: list[str], counts: list[float]) -> None:
    p = histogram(**changes)
    numbers = [float(label) for label in labels]
    assert p.whole_number_range() == (numbers[0], numbers[-1])
    assert p.bin_edges() == [n - 0.5 for n in numbers] + [numbers[-1] + 0.5]
    assert (p.bin_labels(), p.bin_counts()) == (labels, counts)
    cls = cls_of("histogram")
    chart = cls.__new__(cls)
    chart.params = p
    axis = chart._x_axis(p.bin_edges())
    assert (list(axis.ticks), list(axis.labels)) == (numbers, labels)


@pytest.mark.parametrize(
    ("changes", "edges"),
    [
        ({"values": [0, 40, 45, 50, 100]}, None),
        ({"values": DICE, "bins": 6}, list(np.linspace(1, 6, 7))),
        ({"values": DICE, "bins": "sturges"}, None),
        ({"values": DICE, "bin_width": 1, "bin_range": [1, 6]}, [1, 2, 3, 4, 5, 6]),
        ({"values": [0.5, 1, 2], "bin_width": 1}, [0, 1, 2]),
        ({"values": [0, 55, 100], "bin_width": 10}, [10 * k for k in range(11)]),
        ({"values": None, "counts": [1, 2], "edges": [0, 1, 2]}, [0, 1, 2]),
    ],
)
def test_histogram_keeps_other_bins(changes: dict[str, Any], edges: list[float] | None) -> None:
    p = histogram(**changes)
    assert p.whole_number_range() is None and "-" in p.bin_labels()[0]
    if edges is None:   # a rule: edges on multiples of a round width
        width = p.bin_edges()[1] - p.bin_edges()[0]
        edges = aligned_edges(min(p.values), max(p.values), nice_width(width))
    assert p.bin_edges() == pytest.approx(edges)


def test_histogram_names_whole_number_bins() -> None:
    p = histogram(values=DICE, highlight=["3", 3])
    assert [p.bin_index(ref) for ref in p.highlight] == [2, 3]   # a value in quotes, an index
    assert cls_of("histogram").target_names(p)[1:5] == ["bin1", "bin:1", "bin2", "bin:2"]
    with pytest.raises(Exception, match="'1-2' is not a bin; bins: 1, 2, 3, 4, 5, 6"):
        histogram(values=DICE, highlight=["1-2"])


@pytest.mark.parametrize("max_ticks", [6, 7])
@pytest.mark.parametrize("most", [1, 2, 3, 12])
def test_histogram_count_ticks_are_whole(most: float, max_ticks: int) -> None:
    ticks = _count_axis([1, most], max_ticks, True).ticks
    assert all(float(t).is_integer() for t in ticks) and 2 <= len(ticks) <= max_ticks and ticks[-1] >= most
    assert _count_axis([1, most], max_ticks, False) == value_axis([1, most], max_ticks=max_ticks, include_zero=True)


def test_histogram_over_years() -> None:
    data = {"values": None, "counts": [1, 3, 2], "edges": [2010, 2020, 2030, 2040]}
    p = histogram(**data, highlight=["2010-2020", "2,020-2,030"])   # both spellings name a bin
    assert p.bin_labels() == ["2010-2020", "2020-2030", "2030-2040"]
    assert [p.bin_index(ref) for ref in p.highlight] == [0, 1]
    assert "bin:2010-2020" in cls_of("histogram").target_names(p)
    for other in ({"x_unit": " m"}, {"x_format": "{:,.0f}"}, {"edges": [990, 1000, 1010, 1020]}):
        assert not histogram(**{**data, **other}).in_years()
        assert "," in histogram(**{**data, **other}).bin_labels()[1]
    number = cls_of("histogram")._number
    assert (number(2024.6, 30, years=True), number(2024.6, 30)) == ("2025", "2,025")


@pytest.mark.parametrize(
    ("value", "span", "text"),
    [
        (0, 1, "0.00"), (1e-17, 1, "0.00"), (0.0012, 0.01, "0.0012"), (-0.004, 0.01, "-0.004"), (2e-8, 1e-7, "2 × 10⁻⁸"),
        (2, 10, "2.00"), (12.34, 100, "12.3"), (1234.5, 5000, "1,234"),
    ],
)
def test_histogram_marker_values(value: float, span: float, text: str) -> None:
    assert cls_of("histogram")._number(value, span) == text


def test_histogram_counts_the_values_its_bins_leave_out() -> None:
    assert histogram().left_out() == 0
    assert histogram(bin_width=10, bin_range=[20, 60]).left_out() == len([v for v in VALUES if not 20 <= v <= 60])
    past = histogram(values=[1, 25, 34, 36], bin_width=20, bin_range=[0, 30])   # the bins reach 40
    assert (past.bin_edges()[-1], past.left_out()) == (40, 0)
    assert histogram(values=None, counts=[1, 2], edges=[0, 1, 2]).left_out() == 0
    assert histogram(bin_width=10, bin_range=[20, 60], compare={"values": [1, 30, 60, 61]}).compare_left_out() == 2


@pytest.mark.parametrize(
    ("changes", "warnings"),
    [
        ({}, []),
        ({"values": [1, 200, 300]}, ["histogram 'T': 2 of 3 values lie outside the bins (0 to 100) and are not drawn"]),
        ({"values": [1, 2, 300], "mean": True, "percent": True},
         ["histogram 'T': 1 of 3 values lies outside the bins (0 to 100) and is not drawn; the mean counts it; percentages are of the values drawn"]),
        ({"values": [1, 200, 300], "mean": True, "median": True, "title": ""},
         ["histogram: 2 of 3 values lie outside the bins (0 to 100) and are not drawn; the mean and median count them"]),
        ({"mean": True, "compare": {"name": "B", "values": [-1, 5]}}, ["histogram 'T': 1 of 2 values of compare 'B' lies outside the bins (0 to 100) and is not drawn"]),
        ({"values": DICE, "bin_width": None, "bin_range": None, "compare": {"name": "B", "values": [6, 7]}},
         ["histogram 'T': 1 of 2 values of compare 'B' lies outside the bins (1 to 6) and is not drawn"]),
    ],
)
def test_histogram_warns_about_values_outside_the_bins(changes: dict[str, Any], warnings: list[str], make_project, caplog: pytest.LogCaptureFixture) -> None:
    params = {"title": "T", "values": [1, 2, 3], "bin_width": 50, "bin_range": [0, 100], **changes}
    project = load(make_project, [{"id": "h", "type": "histogram", "params": params, "duration": 1}])
    assert cls_of("histogram").validate_project(histogram(**params), project) == []
    assert [r.getMessage() for r in caplog.records if r.name == "vidgen.scenes.histogram"] == warnings


def test_a_scene_kept_by_variants_warns_once(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    config = minimal_config(
        scenes=[{"id": "h", "type": "histogram", "params": {"values": [1, 2, 300], "bin_width": 50, "bin_range": [0, 100]}, "duration": 1}],
        variants={"vertical": {"format": {"width": 90, "height": 160}}, "slow": {"format": {"fps": 5}}},
    )
    assert main(["validate", str(make_project(config))]) == 0
    assert capsys.readouterr().err.count("1 of 3 values lies outside the bins") == 1


@pytest.mark.parametrize(
    ("values", "side"),
    [([50, 60, 9000], 1), ([50, 60, -9000], -1), ([0, 100, 200], 0)],   # a mean on the last edge keeps its line
)
def test_histogram_mean_beyond_the_bins_points_outward(values: list[float], side: int, frame: str) -> None:
    cls = cls_of("histogram")
    chart = cls.__new__(cls)
    chart.theme = Theme()
    chart.params = histogram(values=values, bin_width=20, bin_range=[0, 100], mean=True)
    plot = Region(-3, -1, 3, 1) if frame == "landscape" else Region(-1.5, -1, 1.5, 1)
    axes = chart_axes(plot, ChartAxis(0, 100, (0, 100), ("0", "100")), value_axis([0, 2]), size=20)
    mark, label = chart._markers(axes, 20)["mean"]
    assert isinstance(mark, Triangle if side else DashedLine)
    if side:
        tip = max(mark.get_vertices(), key=lambda v: side * v[0])
        assert tip[1] == pytest.approx(mark.get_y())                      # one corner alone on the outer side
        assert side * (mark.get_x() - label.get_x()) > label.width / 2
        assert tip[0] == pytest.approx(axes.plot.x1 if side > 0 else axes.plot.x0)


def test_histogram_median_line_stays_below_the_label_of_a_mean_beyond_the_bins(frame: str) -> None:
    cls = cls_of("histogram")
    chart = cls.__new__(cls)
    chart.theme = Theme()
    chart.params = histogram(values=[1, 2, 3, -900], bin_width=20, bin_range=[0, 100], mean=True, median=True)
    axes = chart_axes(Region(-1.5, -1, 1.5, 1), ChartAxis(0, 100, (0, 100), ("0", "100")), value_axis([0, 2]), size=20)
    markers = chart._markers(axes, 20)
    assert list(markers) == ["mean", "median"]
    assert markers["mean"].get_bottom()[1] > markers["median"].get_top()[1]


def test_histogram_target_names() -> None:
    cls = cls_of("histogram")
    names = cls.target_names(histogram(bin_width=25, title="T", mean=True, compare={"values": [30, 40]}))
    assert names == ["title", "axes", "legend", "bin1", "bin:0-25", "bin2", "bin:25-50", "bin3", "bin:50-75", "bin4", "bin:75-100",
                     "bin5", "bin:100-125", "compare", "mean"]


def test_validate_checks_chart_targets(make_project) -> None:
    project = load(make_project, [
        {"id": "s", "type": "scatter", "params": {"series": POINTS}, "beats": [{"text": "a", "actions": [{"highlight": "point:ours@smal"}]}]},
        {"id": "h", "type": "histogram", "params": {"values": VALUES, "bin_width": 10}, "beats": [{"text": "a", "actions": [{"highlight": "bin:30-41"}]}]},
    ])
    messages = [p.message for p in project_problems(project)]
    assert any("unknown target 'point:ours@smal'" in m and "did you mean 'point:ours@small'" in m for m in messages)
    assert any("unknown target 'bin:30-41'" in m for m in messages)


# ----- rendering ---------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)])
@pytest.mark.parametrize(
    ("kind", "p", "timing"),
    [
        ("scatter", {"title": "Size vs accuracy", "series": POINTS, "trend": "all", "trend_label": "both", "highlight": ["small"], "x_label": "params", "y_label": "acc"}, 4),
        ("scatter", {"series": {"a": [{"x": 10, "y": 12, "group": 1}, {"x": 1000, "y": 20, "group": 2}, {"x": 20000, "y": 120, "group": 2, "label": "peak"}]},
                     "x_log": True, "reveal": "groups"}, 2),
        ("histogram", {"title": "Latency", "values": VALUES, "mean": True, "median": True, "highlight": ["40-50"], "x_label": "ms"}, 4),
        ("histogram", {"counts": [2, 5, 9, 14, 11], "edges": [40, 50, 60, 70, 80, 90], "percent": True, "compare": {"name": "2025", "counts": [1, 3, 6, 11, 15]}}, 0),
    ],
)
@pytest.mark.slow
def test_charts_render_within_their_beats_and_the_safe_area(kind: str, p: dict[str, Any], timing: int, size: tuple[int, int], make_project, media: Path) -> None:
    extra = {"beats": n_beats(timing)} if timing else {"duration": 2.5}
    project = load(make_project, [{"id": "s", "type": kind, "params": p, **extra}])
    scene, duration, _ = render_scene(project, "s", media, *size)
    assert duration == pytest.approx(expected_duration(scene), abs=1.5 / FPS)
    assert all(scene.beat_busy[b] <= scene.beat_duration(b) + scene.pad + 1e-6 for b in scene.beat_busy)
    safe = safe_area_of(size)
    for t in scene.targets:
        assert safe.contains(t.mobject, tolerance=0.05), t.name
    floor = None
    texts = [m for t in scene.targets for m in t.mobject.get_family() if isinstance(m, Text)]
    assert texts
    with tempconfig({"frame_width": frame_size(*size)[0], "frame_height": frame_size(*size)[1]}):
        runtime.set_context(project)
        floor = readable_size()
        runtime.clear_context()
    assert min(t.font_size for t in texts) >= floor * 0.99


@pytest.mark.render
@pytest.mark.slow
def test_scatter_points_labels_trend_and_highlight(make_project, media: Path) -> None:
    p = {"series": POINTS, "trend": "each", "trend_label": "r2", "highlight": ["ours@small"], "point_radius": 0.12}
    project = load(make_project, [{"id": "s", "type": "scatter", "params": p, "beats": n_beats(4)}])
    scene = render(project, "s", media)
    axes = scene._axes
    for i, (name, pts) in enumerate(POINTS.items()):
        for j, q in enumerate(pts):
            assert np.allclose(scene._markers[i][j].get_center()[:2], axes.point(q[0], q[1])[:2], atol=1e-6)
    labels = [m for row in scene._labels for m in row if m is not None]
    assert len(labels) == 3
    for a in range(len(labels)):                     # labels never overlap each other
        for b in range(a + 1, len(labels)):
            assert not overlaps(labels[a], labels[b])
    fit = linear_fit([q[0] for q in POINTS["base"]], [q[1] for q in POINTS["base"]])
    line = scene.find_targets("trend:base")[0].mobject[0]
    (x0, y0), (x1, y1) = line.get_start()[:2], line.get_end()[:2]
    slope = ((y1 - y0) / axes.plot.height * (axes.y.hi - axes.y.lo)) / ((x1 - x0) / axes.plot.width * (axes.x.hi - axes.x.lo))
    assert slope == pytest.approx(fit.slope, rel=1e-6)
    assert all(scene.is_shown(t) for t in scene.targets)
    ring = [m for m in scene.mobjects if type(m).__name__ == "Circle" and m.get_stroke_width() >= 2.9]
    assert len(ring) == 1 and np.allclose(ring[0].get_center(), scene._markers[1][1].get_center())
    assert scene._markers[0][0].get_fill_opacity() < 0.5        # the others dimmed


@pytest.mark.render
@pytest.mark.slow
def test_scatter_reveals_one_series_per_beat(make_project, media: Path) -> None:
    project = load(make_project, [{"id": "s", "type": "scatter", "params": {"series": POINTS}, "beats": beats(None, [{"reveal": "point:ours@small"}])}])
    scene = render(project, "s", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert all(scene.is_shown(t) for t in scene.targets)


@pytest.mark.render
@pytest.mark.slow
def test_histogram_bars_markers_and_highlight(make_project, media: Path) -> None:
    p = {"values": VALUES, "bin_width": 10, "mean": True, "median": True, "highlight": [2], "compare": {"values": [20, 30, 35, 45, 60]},
         "mean_label": "Arithmetischer Mittelwert", "median_label": ""}
    project = load(make_project, [{"id": "h", "type": "histogram", "params": p, "beats": n_beats(5)}])
    scene = render(project, "h", media)
    counts = scene.params.bin_counts()
    axes = scene._axes
    for bar, c, a in zip(scene._bars, counts, scene.params.bin_edges()):
        assert bar.height == pytest.approx(max(axes.y_pos(c) - axes.plot.y0, 1e-3), abs=1e-6)
        assert bar.get_bottom()[1] == pytest.approx(axes.plot.y0) and bar.get_left()[0] > axes.x_pos(a)
    mean_line = scene.find_targets("mean")[0].mobject[0]
    assert mean_line.get_x() == pytest.approx(axes.x_pos(float(np.mean(VALUES))), abs=1e-6)
    labels = [scene.find_targets(k)[0].mobject[1] for k in ("mean", "median")]
    assert not overlaps(labels[0], labels[1])
    assert [m.original_text for m in labels] == ["Arithmetischer Mittelwert 36.1", "30.5"]
    assert scene._bars[2].get_fill_color().to_hex().lower() == scene.theme.color("highlight").lower()
    assert scene._bars[0].get_fill_opacity() < 0.5
    assert [t.name for t in scene.targets if not scene.is_shown(t)] == []


@pytest.mark.slow
@pytest.mark.render
def test_histogram_percent_axis(make_project, media: Path) -> None:
    project = load(make_project, [{"id": "h", "type": "histogram", "params": {"counts": [1, 3], "edges": [0, 1, 2], "percent": True}, "duration": 1.5}])
    scene = render(project, "h", media)
    assert scene._axes.y.labels[-1].endswith("%") and scene._axes.y.hi >= 75


# ----- bar_chart and line_chart on the helpers -----------------------------------------------------------


@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)])
@pytest.mark.slow
def test_chart_titles_stand_in_the_header(size: tuple[int, int], make_project, media: Path) -> None:
    scenes = [
        {"id": "b", "type": "bar_chart", "params": {"title": "Render time per minute of video", "labels": ["480p", "720p", "1080p", "4K"],
                                                     "values": [0.4, 1.1, 2.6, 9.8], "unit": " min"}, "beats": n_beats(1)},
        {"id": "l", "type": "line_chart", "params": {"title": "Validation loss", "x": [1, 2, 3, 4], "series": {"a": [3, 2, 1.5, 1.2], "b": [3.2, 2.5, 1.4, 1.1]}}, "beats": n_beats(2)},
    ]
    project = load(make_project, scenes)
    for sid in ("b", "l"):
        scene = render(project, sid, media, size=size)
        title = scene.find_targets("title")[0].mobject
        fw, fh = frame_size(*size)
        safe = safe_area_of(size)
        band = 0.12 if fh > fw else 0.16
        assert title.get_bottom()[1] >= safe.y1 - safe.height * band - 1e-6, sid


@pytest.mark.render
@pytest.mark.slow
def test_bar_values_stay_readable_in_portrait(make_project, media: Path) -> None:
    """9:16: value labels keep a theme size (the unit goes under the number) instead of being
    scaled down to the bar's slot (Step 22 finding)."""
    p = {"labels": ["Preview 480p", "720p", "1080p", "4K"], "values": [0.4, 1.1, 2.6, 9.8], "unit": " min"}
    project = load(make_project, [{"id": "b", "type": "bar_chart", "params": p, "beats": n_beats(1)}], **VERTICAL)
    scene = render(project, "b", media, size=(90, 160))
    value = scene.find_targets("bar4")[0].mobject[1]
    assert len(value) == 2 and [m.original_text for m in value] == ["9.8", "min"]     # number over its unit
    assert value[0].font_size >= scene.theme.size("body") * 0.99
    bar = scene.find_targets("bar4")[0].mobject[0]
    assert value.get_bottom()[1] > bar.get_top()[1]                                    # stands on its (vertical) bar
    wide = load(make_project, [{"id": "w", "type": "bar_chart", "params": {"labels": ["a", "b", "c", "d", "e"],
                                                                           "values": [12345678, 2, 3, 4, 5], "unit": "%"}, "beats": n_beats(1)}], **VERTICAL)
    scene = render(wide, "w", media, size=(90, 160))
    bars = [scene.find_targets(f"bar{i}")[0].mobject[0] for i in range(1, 6)]
    assert len({round(b.get_x(), 6) for b in bars}) < 5 or len({round(b.get_y(), 6) for b in bars}) == 5   # horizontal bars


def test_widest_label_leaves_horizontal_bars_their_share() -> None:
    for width in (3.0, 4.9, 12.0):
        assert width - (widest_label(width, False) + RIGHT_GAP) == pytest.approx(width * MIN_BAR_SHARE)
        assert width - (2 * widest_label(width, True) + RIGHT_GAP + LEFT_GAP) == pytest.approx(width * MIN_BAR_SHARE)


def test_side_widths_take_the_widest_label_of_each_side() -> None:
    assert side_widths([2.0, 1.0, 1.5], [9, -1, -5], 0) == (1.5, 2.0)
    assert side_widths([2.0, 1.0], [-9, -1], 0) == (2.0, 0.0)
    assert side_widths([2.0, 1.0], [5, 9], 5) == (0.0, 2.0)


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize("smallest", [-458000, -24298000])
def test_long_values_on_one_side_stay_readable(make_project, media: Path, smallest: int) -> None:
    sign = 1 if smallest == -458000 else -1
    values = [sign * 24298000, sign * 5703000, smallest]
    params = {"labels": ["North America", "Asia Pacific", "Africa"], "values": values, "value_format": "${:,.0f}", "horizontal": True}
    project = load(make_project, [{"id": "b", "type": "bar_chart", "params": params, "beats": n_beats(1)}], **VERTICAL)
    scene = render(project, "b", media, size=(90, 160))
    with tempconfig({"frame_width": frame_size(90, 160)[0], "frame_height": frame_size(90, 160)[1]}):
        runtime.set_context(project)
        assert min(label.font_size for label in scene._labels) >= readable_size() * 0.99


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize(
    ("params", "split"),
    [
        ({"values": [24298, 12295, 5703, 5850, 1335, -458], "unit": " users"}, True),
        ({"values": [2429800000, -2229500000, 5703, -5850, 1335, -458], "unit": "users", "highlight": 1}, False),   # one word: scaled down
        ({"values": [-24298, -12295, -5703, -5850, -1335, -458], "unit": " users", "baseline": -100}, True),
    ],
)
def test_horizontal_bars_keep_room_beside_negative_values(make_project, media: Path, params: dict[str, Any], split: bool) -> None:
    labels = ["North America", "Western Europe", "Latin America", "Asia Pacific", "Middle East", "Africa"]
    spec = {"id": "b", "type": "bar_chart", "params": {"labels": labels, **params}, "beats": n_beats(1)}
    scene = render(load(make_project, [spec], **VERTICAL), "b", media, size=(90, 160))
    baseline, safe = params.get("baseline", 0), safe_area_of((90, 160))
    names_right = max(c.get_right()[0] for c in scene._cats)
    span = max(r.get_right()[0] for r in scene._rects) - min(r.get_left()[0] for r in scene._rects)
    assert span >= (safe.x1 - names_right - 0.35) * MIN_BAR_SHARE - 1e-6
    for value, bar, label in zip(params["values"], scene._rects, scene._labels, strict=True):
        assert (len(label) == 2) is split
        if value >= baseline:
            assert label.get_left()[0] > bar.get_right()[0]
        else:
            assert label.get_right()[0] < bar.get_left()[0]
        assert names_right < label.get_left()[0] and label.get_right()[0] <= safe.x1 + 1e-6


@pytest.mark.slow
@pytest.mark.render
def test_line_chart_labels_and_legend(make_project, media: Path) -> None:
    p = {"x": [1, 2, 3, 4, 5, 6, 7, 8], "series": {"baseline": [2.1, 1.82, 1.66, 1.58, 1.53, 1.5, 1.49, 1.48],
                                                   "sparse": [2.25, 1.9, 1.68, 1.56, 1.49, 1.45, 1.43, 1.41]}, "x_label": "epoch", "y_label": "loss"}
    project = load(make_project, [{"id": "l", "type": "line_chart", "params": p, "beats": n_beats(2)}], **VERTICAL)
    scene = render(project, "l", media, size=(90, 160))
    texts = [m for m in scene.get_mobject_family_members() if isinstance(m, Text)]
    assert min(t.font_size for t in texts) >= scene.theme.size("caption") * 0.99       # large scale in 9:16
    names = {t.original_text for t in texts}
    assert {"baseline", "sparse"} <= names                                              # in a legend (too wide as end labels)
    frames = [m for m in scene.get_mobject_family_members() if type(m).__name__ == "RoundedRectangle"]
    assert len(frames) == 1                                                             # framed: inside the plot


# ----- line_chart: missing values --------------------------------------------------------------------------


def test_line_chart_gaps_are_no_targets_and_no_trend() -> None:
    cls = cls_of("line_chart")
    p = cls.Params(x=["Q1", "Q2", "Q3"], series=[{"name": "a", "values": [None, 1, 2]}, {"name": "b", "values": [3, 1, None]}, {"name": "c", "values": [None, 5, None]}])
    points = [n for n in cls.target_names(p) if n.startswith("point:")]
    assert points == ["point:a@Q2", "point:a@Q3", "point:b@Q1", "point:b@Q2", "point:c@Q2"]
    assert [s.result for s in cls.reveal_steps(p)] == ["rise", "fall", None]


@pytest.mark.parametrize(
    ("raw", "message"),
    [({"series": {"a": [None, None]}}, "series 'a' has no values (all null)"),
     ({"series": {"a": [1, 2], "b": [None, 2]}, "changes": [{"a": [3, 4]}]}, "changes cannot be used with missing values (null) in series 'b'"),
     ({"series": {"a": [1, 2]}, "changes": [[3, None]]}, "valid number")],
)
def test_line_chart_refuses_gaps_it_cannot_draw(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        cls_of("line_chart").Params(x=[1, 2], **raw)


def test_only_a_line_without_gaps_takes_a_cursor(make_project) -> None:
    actions = [{"trace": "series:holes", "to": 2}, {"trace": "series2", "to": 2}]
    spec = {"id": "l", "type": "line_chart", "params": {"x": [1, 2, 3], "series": {"holes": [1, None, 2], "whole": [1, 2, 3]}},
            "beats": [{"text": "one two three", "actions": actions}]}
    problems = [m.message for m in project_problems(load(make_project, [spec])) if "null" in m.message]
    assert len(problems) == 1 and "series:holes: the line has missing values (null)" in problems[0]


@pytest.mark.slow
@pytest.mark.render
def test_line_chart_draws_gaps(make_project, media: Path) -> None:
    p = {"x": list(range(1, 9)), "dots": False, "reveal": "all",
         "series": {"a": [None, 1, 2, None, None, 3, None, None], "b": [4, 5, None, 5, 4, 3, 2, 2.5], "c": [6, None, 6, None, 6, None, None, None]}}
    scene = render(load(make_project, [{"id": "l", "type": "line_chart", "params": p, "beats": n_beats(1)}]), "l", media)
    assert [len(line[0].get_subpaths()) for line in scene._lines] == [1, 2, 0]
    assert [len(line[1]) for line in scene._lines] == [1, 0, 3]          # values between gaps show as dots
    assert [[j for j, dot in enumerate(dots) if dot is None] for dots in scene._marks] == [[0, 3, 4, 6, 7], [2], [1, 3, 5, 6, 7]]
    for i, last in enumerate([5, 7, 4]):
        assert scene._notes[i].get_left()[0] == pytest.approx(scene._marks[i][last].get_center()[0] + 0.2, abs=1e-6)
    assert [note[1].original_text for note in scene._notes] == ["3.0", "2.5", "6.0"]


# ----- line_chart: where the end labels stand -------------------------------------------------------------


def end_labels(lines: list[list[tuple[float, float]]], legend: Rectangle | None = None) -> list[tuple[float, float]]:
    """The centres of 1 x 0.3 end labels of ``lines`` in a plot from (-5, -3) to (5, 4)."""
    notes = [Rectangle(width=1.0, height=0.3) for _ in lines]
    paths = [np.array([[x, y, 0.0] for x, y in line]) for line in lines]
    cls_of("line_chart")._place_notes(notes, [path[-1] for path in paths], Region(-5, -3, 5, 4), [sample_path(path) for path in paths], legend)
    return [(round(float(n.get_x()), 6), round(float(n.get_y()), 6)) for n in notes]


@pytest.mark.parametrize(
    ("ends", "placed"),
    [([4.0, 3.95, 3.9, 0.0], [4.0, 3.54, 3.08, 0.0]),         # crowded at the top: only the crowded ones move
     ([3.0, 2.9, -2.9, -3.0], [3.36, 2.9, -2.54, -3.0]),      # crowded at the bottom: still apart
     ([-2.8, -2.95, -3.0], [-2.08, -2.54, -3.0]),
     ([2.0, -1.0, 0.5], [2.0, -1.0, 0.5])],
)
def test_line_chart_end_labels_stay_at_their_lines(ends: list[float], placed: list[float]) -> None:
    centres = end_labels([[(-5, y), (5, y)] for y in ends])
    assert centres == [(5.7, pytest.approx(y)) for y in placed]


def test_line_chart_end_labels_that_do_not_fit_share_the_plot_height() -> None:
    ys = [y for _, y in end_labels([[(-5, 0.0), (5, 0.1 * i)] for i in range(22)])]
    assert np.diff(ys) == pytest.approx(7 / 21, abs=1e-5) and (ys[0], ys[-1]) == (-3, 4)


def test_line_chart_label_of_a_line_that_ends_early_avoids_the_others() -> None:
    early = [(-5.0, 0.0), (0.0, 0.0)]
    right, above, below, above_left = (0.7, 0.0), (0.5, 0.27), (0.5, -0.27), (-0.5, 0.27)
    assert end_labels([early, [(-5, 2), (5, 2)]])[0] == right                         # nothing in the way
    assert end_labels([early, [(-5, -0.9), (5, 1.1)]])[0] == below                     # a rising line passes above
    assert end_labels([early, [(-5, 0.9), (5, -1.1)]])[0] == above                     # a falling one below
    assert end_labels([early, [(0.5, -3), (0.5, 4)]])[0] == above_left                 # one crosses all of the right
    assert end_labels([early, [(0.9, -3), (0.9, 4)], [(-5, 0.27), (0, 0.27), (0, 4)], [(-5, -0.27), (0, -0.27), (0, -4)]])[0] == right  # least covered
    legend = Rectangle(width=2, height=0.4).move_to([1.2, -0.15, 0])
    assert end_labels([early], legend)[0] == above
    assert end_labels([early, [(-5, 0.1), (0, 0.1)]]) == [right, (0.7, 0.46)]          # ending together: stacked


# ----- docs example --------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_extending_charts_example_renders(make_project, media: Path) -> None:
    text = (ROOT / "docs" / "EXTENDING.md").read_text(encoding="utf-8")
    code = re.search(r"\*\*Charts\.\*\*.*?```python\n(.*?)```", text, re.S).group(1)
    root = make_project(minimal_config(scenes=[{"id": "g", "type": "growth", "beats": n_beats(2)}], narration=NARRATION))
    (root / "extensions").mkdir(exist_ok=True)
    (root / "extensions" / "growth.py").write_text("from vidgen.api import *\n\n\n" + code, encoding="utf-8")
    scene = render(Project.load(root), "g", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)


def test_api_exports_the_chart_helpers() -> None:
    import vidgen.api as api

    for name in ("ChartAxis", "ChartAxes", "LinearFit", "CHART_MARKERS", "axis_ticks", "auto_legend", "chart_axes", "chart_caption",
                 "chart_label_size", "chart_legend", "chart_marker", "chart_title", "legend_spot", "linear_fit", "sample_path",
                 "short_number", "tick_texts", "value_axis"):
        assert name in api.__all__ and getattr(api, name).__doc__, name

