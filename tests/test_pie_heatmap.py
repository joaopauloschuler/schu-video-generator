"""Step 31: the colour-scale chart helpers (``color_scale``, ``ColorScale``, ``color_bar``,
``mix_colors``, ``text_color_on``) and the ``pie`` (``donut``) and ``heatmap`` scene types."""

from __future__ import annotations

import logging
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from manim import Text, tempconfig

from conftest import minimal_config
from test_actions import beat_total, beats, plays, render
from test_builtin_scenes import cls_of, expected_duration, render_scene
from test_charts import VERTICAL, load, n_beats, overlaps
from test_comparison_table import safe_area_of
from vidgen import runtime
from vidgen.charts import ColorScale, _oklab, color_bar, color_scale, mix_colors, text_color_on
from vidgen.cli import project_problems
from vidgen.config import ThemeConfig
from vidgen.errors import VidgenError
from vidgen.lint.color import contrast_ratio, hex_rgb
from vidgen.presets import BUILTIN_PRESETS
from vidgen.layout import format_value
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.render.worker import frame_size
from vidgen.theme import Theme

FPS = 5
SHARES = {"labels": ["Frames", "Text", "Audio", "Join", "Other work"], "values": [62, 18, 9, 7, 4]}
GRID = {"rows": ["Mon", "Tue", "Wed"], "columns": ["9h", "12h", "15h", "18h"], "values": [[3, 8, 4, 9], [5, 10, 6, 11], [4, 9, None, 13]]}


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


def pie(**changes: Any) -> Any:
    return cls_of("pie").validate_params({**SHARES, **changes}, Theme())


def heatmap(**changes: Any) -> Any:
    raw = {**GRID, **changes}
    return cls_of("heatmap").validate_params({k: v for k, v in raw.items() if v is not None}, Theme())


def themes() -> list[Theme]:
    return [Theme(ThemeConfig(preset=name)) for name in BUILTIN_PRESETS]


# ----- colour helpers --------------------------------------------------------------------------


def test_sequential_scale_runs_from_a_tint_to_the_colour_with_even_lightness() -> None:
    theme = Theme()
    scale = color_scale([0, 10], theme=theme)
    assert isinstance(scale, ColorScale) and (scale.lo, scale.hi) == (0, 10)
    assert scale(10) == theme.color("primary").upper()
    assert scale(0) == mix_colors("primary", theme.background, 0.14, theme=theme)
    assert scale(-5) == scale(0) and scale(99) == scale(10)               # clamped
    lightness = [_oklab(scale(v))[0] for v in np.linspace(0, 10, 11)]
    steps = np.diff(lightness)
    assert all(steps > 0) and steps.max() / steps.min() < 1.6              # monotone, about even


def test_heatmap_column_labels_stand_on_one_baseline(make_project, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import extensions, registry
    from vidgen.scene import NarratedScene

    monkeypatch.setattr(NarratedScene, "reveal", lambda self, steps, **_: None)
    monkeypatch.setattr(NarratedScene, "finish", lambda self: None)
    monkeypatch.setattr(registry.get("heatmap").cls, "_steps", lambda self, title, cap, bar, rows, columns, *_: setattr(self, "columns", columns))
    params = {"columns": ["Noon", "Morning"], "values": [[1, 2]]}
    project = Project.load(make_project({"title": "Heat", "scenes": [{"id": "a", "type": "heatmap", "params": params, "duration": 1}]}))
    with tempconfig({"media_dir": str(media), "verbosity": "ERROR"}):
        scene = registry.get("heatmap").cls(project.config.scenes[0], project, extensions.activate(project))
        scene.construct()
    (noon,), (morning,) = scene.columns
    assert noon[0].get_bottom()[1] == pytest.approx(morning[0].get_bottom()[1], abs=5e-3)   # N, M
    assert morning.get_bottom()[1] == pytest.approx(scene._grid.y1 + 0.15)


def test_diverging_scale_is_symmetric_around_its_center() -> None:
    theme = Theme()
    scale = color_scale([-3, 5], kind="diverging", theme=theme)
    assert (scale.lo, scale.hi, scale.center) == (-5, 5, 0)
    assert scale(-5) == theme.color("primary").upper() and scale(5) == theme.color("accent").upper()
    assert scale(0) == mix_colors("text", theme.background, 0.1, theme=theme)
    assert scale.fraction(-2.5) == pytest.approx(0.25) and scale.fraction(2.5) == pytest.approx(0.75)
    fixed = color_scale([1, 2], kind="diverging", lo=0, hi=10, center=2, theme=theme)
    assert fixed.fraction(1) == pytest.approx(0.25) and fixed.fraction(6) == pytest.approx(0.75)
    with pytest.raises(VidgenError, match="center"):
        color_scale([1, 2], kind="diverging", lo=3, hi=10, center=2, theme=theme)
    with pytest.raises(VidgenError, match="needs values"):
        color_scale([], theme=theme)


def test_text_on_any_scale_colour_reaches_the_lint_ratio_in_every_preset() -> None:
    for theme in themes():
        for kind in ("sequential", "diverging"):
            scale = color_scale([-1, 1], kind=kind, theme=theme)  # type: ignore[arg-type]
            for f in np.linspace(0, 1, 41):
                fill = scale.at(f)
                assert contrast_ratio(hex_rgb(text_color_on(fill, theme=theme)), hex_rgb(fill)) >= 4.5, (theme.preset, kind, fill)
        for color in theme.palette:
            assert contrast_ratio(hex_rgb(text_color_on(color, theme=theme)), hex_rgb(color)) >= 4.5
    theme = Theme()
    assert text_color_on(theme.background, theme=theme) == theme.color("text")
    assert mix_colors("#FFFFFF", "#000000", 0.5, theme=theme) == "#808080"


def test_color_bar_ticks_inside_the_scale(make_project) -> None:
    project = Project.load(make_project(minimal_config()))
    runtime.set_context(project)
    try:
        scale = color_scale([0, 18])
        bar = color_bar(scale, 4.0, title="renders")
        gradient, ticks, labels, title = bar
        assert len(gradient) == 49 and len(ticks) == len(labels) >= 3
        assert [t.original_text for t in labels] == ["0", "5", "10", "15"]
        assert all(t.font_size >= readable_size() * 0.99 for t in labels)
        assert title.get_bottom()[1] > gradient.get_top()[1]
        flat = color_bar(scale, 4.0, vertical=False)
        assert flat[0].width == pytest.approx(4.0, abs=0.1) and flat[2][0].get_y() < flat[0].get_y()
    finally:
        runtime.clear_context()


@pytest.mark.parametrize(
    ("values", "options", "ends", "clamps"),
    [
        ([0, 20], {"hi": 20}, (0, 20), (False, False)),                        # at the end is not beyond it
        ([0, 1000], {"hi": 20}, (0, 20), (False, True)),
        ([2, 10], {"lo": 5}, (5, 10), (True, False)),
        ([30, 40], {"hi": 20}, (0, 20), (False, True)),                        # every value beyond a fixed end
        ([20, 1000], {"hi": 20}, (0, 20), (False, True)),
        ([20, 20], {"hi": 20}, (20, 21), (False, False)),
        ([-3, -1], {"hi": -5}, (-10, -5), (False, True)),
        ([1, 2], {"lo": 5}, (5, 10), (True, False)),
        ([-2, -1], {"lo": 0}, (0, 1), (True, False)),
        ([-50, 30], {"kind": "diverging", "hi": 20}, (-50, 20), (False, True)),
        ([-0.3, 0.1], {"kind": "diverging", "center": 0.1, "hi": 1}, (-0.8, 1), (False, False)),
    ],
)
def test_color_scale_says_which_ends_clamp_values(values: list[float], options: dict[str, Any], ends: tuple[float, float], clamps: tuple[bool, bool]) -> None:
    scale = color_scale(values, theme=Theme(), **options)
    assert (scale.lo, scale.hi) == pytest.approx(ends) and (scale.clamps_low, scale.clamps_high) == clamps


@pytest.mark.parametrize(
    ("values", "ends", "look", "texts"),
    [
        ([0, 1000], (None, 20), {}, ["0", "5", "10", "15", "≥ 20"]),
        ([0, 1000], (None, 18), {}, ["0", "5", "10", "15", "≥ 18"]),
        ([0, 1000], (None, 17.6), {}, ["0", "5", "10", "15", "≥ 17.6"]),       # no decimals for the others
        ([0, 1000], (None, 15.3), {}, ["0", "5", "10", "≥ 15.3"]),             # touches 15
        ([1.234, 2], (None, 1.2349), {}, ["1.23400", "1.23425", "1.23450", "1.23475", "≥ 1.23490"]),   # not 1.23
        ([2, 20], (5, None), {}, ["≤ 5", "10", "15", "20"]),
        ([-9, 1000], (0, 20), {"unit": "%"}, ["≤ 0%", "5%", "10%", "15%", "≥ 20%"]),
        ([-9, 1000], (0, 20), {"length": 0.8}, ["≤ 0", "10", "≥ 20"]),
        ([0, 1000], (None, 20), {"length": 3.0, "vertical": False, "unit": " people per km²"}, ["≥ 20 people per km²"]),
        ([-9, 1000], (0, 20), {"length": 3.0, "vertical": False, "unit": " people per km²"}, ["≤ 0 people per km²", "≥ 20 people per km²"]),
    ],
)
def test_color_bar_marks_the_ends_that_clamp(make_project, values: list[float], ends: tuple[Any, Any], look: dict[str, Any], texts: list[str]) -> None:
    runtime.set_context(Project.load(make_project(minimal_config())))
    try:
        bar, ticks, labels = color_bar(color_scale(values, lo=ends[0], hi=ends[1]), **{"length": 4.0, **look})
        assert [t.text for t in labels] == [t.replace(" ", "") for t in texts] and len(ticks) == len(texts)
        assert not any(overlaps(a, b) for a, b in zip(labels, labels[1:]))
        if "people" in look.get("unit", ""):   # one label per line: under the bar, not beside it
            assert labels.width < 1.1 * bar.width
    finally:
        runtime.clear_context()


def test_api_exports_the_colour_helpers() -> None:
    import vidgen.api as api

    for name in ("ColorScale", "color_scale", "color_bar", "mix_colors", "text_color_on"):
        assert name in api.__all__ and getattr(api, name).__doc__, name


# ----- pie params ------------------------------------------------------------------------------


def test_pie_slices_sorting_grouping_and_shares() -> None:
    p = pie()
    assert [s.label for s in p.slices()] == SHARES["labels"] and p.percents() == ["62%", "18%", "9%", "7%", "4%"]
    grouped = pie(other_below=8)
    assert [s.label for s in grouped.slices()] == ["Frames", "Text", "Audio", "Other"]
    assert grouped.slices()[-1].value == 11 and grouped.slices()[-1].other and grouped.slices()[-1].color == "dim"
    assert [s.label for s in pie(max_slices=3).slices()] == ["Frames", "Text", "Other"]
    assert [s.label for s in pie(other_below=5).slices()] == SHARES["labels"]           # one small slice stays itself
    assert [s.label for s in pie(sort=True, labels=["a", "b", "c"], values=[1, 3, 2]).slices()] == ["b", "c", "a"]
    assert pie(labels=["a", "b"], values=[999, 1]).percents() == ["99.9%", "0.1%"]
    assert pie(percent_decimals=2).percents()[0] == "62.00%"


def test_pie_numbers_never_mislead() -> None:
    def two(*values: float, **params: Any) -> Any:
        return pie(labels=["a", "b", "c"][: len(values)], values=list(values), **params)

    assert two(99.97, 0.03).percents() == ["99.97%", "0.03%"]
    assert two(1e6, 1).percents() == [">99.999%", "<0.001%"]
    assert two(1e6, 1, percent_decimals=1).percents() == ["100.0%", "0.0%"]
    assert two(0.7, 0, 0).percents() == ["100%", "0%", "0%"]        # a real whole and real zeros
    assert two(99.999, 0.5).number(99.999) == "99.999"
    assert two(99.999, 0.5, value_format="{:.1f}").number(99.999) == "100.0"
    assert two(0.3333, 0.3333, 0.3333, donut=True).center_text() == "0.9999"
    grouped = pie(labels=["a", "b", "c", "d"], values=[60, 40, 0.001, 0.999], max_slices=3)
    assert grouped.number(60) == "60"                               # grouped values have no label


@pytest.mark.parametrize(
    ("values", "shares"),
    [
        ([50.4, 49.6], ["50.4%", "49.6%"]),
        ([12.5, 37.5, 50], ["12.5%", "37.5%", "50.0%"]),            # percentages keep their decimals
        ([42.5, 42.4, 15.1], ["42.5%", "42.4%", "15.1%"]),
        ([69.904, 19.998, 10.098], ["70%", "20%", "10%"]),          # but not 3 of them
        ([50.001, 49.999], ["50.001%", "49.999%"]),                 # unless only they tell slices apart
        ([0.504, 0.496], ["50.4%", "49.6%"]),
        ([1201, 1199, 2400], ["25.02%", "24.98%", "50.00%"]),
        ([1, 1, 1], ["33%"] * 3),
        ([33.3333, 33.3333, 33.3334], ["33%"] * 3),
        ([1000001, 1000000], ["50%", "50%"]),                       # 3 decimals cannot tell them apart
    ],
)
def test_pie_shares_keep_different_slices_different(values: list[float], shares: list[str]) -> None:
    labels = list("abc")[: len(values)]
    assert pie(labels=labels, values=values).percents() == shares
    assert pie(labels=labels, values=values, percent_decimals=0).percents() == [f"{100 * v / sum(values):.0f}%" for v in values]


def test_pie_shares_ignore_the_float_noise_of_grouping() -> None:
    grouped = pie(labels=list("abcd"), values=[0.9, 1.4, 0.2, 0.7], max_slices=3)   # 0.2 + 0.7 != 0.9 in floats
    assert grouped.percents() == ["28%", "44%", "28%"]


@pytest.mark.parametrize(
    ("values", "changes", "texts", "warning"),
    [
        ([57, 28, 14], {}, ["57%", "28%", "14%"], None),                       # 99: a rounded source
        ([35, 15], {}, ["35%", "15%"], 'add up to 50%, but the slices fill the whole circle; add rest: "Everything else" or use bar_chart'),
        ([70, 50, 30], {}, ["70%", "50%", "30%"], "add up to 150%, but the slices fill the whole circle; answers that overlap need a bar_chart"),
        ([33.3, 33.3, 33.3], {}, ["33.3%"] * 3, None),
        ([57.1, 28.2, 14.1], {}, ["57.1%", "28.2%", "14.1%"], "add up to 99.4%"),   # one decimal explains 0.15 only
        ([57.14, 28.57, 14.29], {"percent_decimals": 0}, ["57%", "29%", "14%"], None),
        ([57, 28, 14], {"unit": " %", "value_format": "{:.1f}"}, ["57.0 %", "28.0 %", "14.0 %"], None),
        ([0.35, 0.65], {}, ["35%", "65%"], None),                              # fractions of 1
        ([0.57, 0.28, 0.14], {"unit": "٪"}, ["57٪", "28٪", "14٪"], None),
        ([0.3, 0.3, 0.3], {}, ["30%"] * 3, None),                              # one decimal explains 0.15
        ([1, 0], {}, ["100%", "0%"], None),
        ([1, 1], {}, ["1%", "1%"], "add up to 2%"),                            # whole numbers are no rounded fractions
        ([0.35, 0.15], {}, ["0.35%", "0.15%"], "add up to 0.5%, but the slices fill the whole circle; if they are fractions of 1, write 35 for 0.35"),
        ([0.35, 0.65], {"unit": ""}, ["35%", "65%"], None),
        ([57, 28, 14], {"unit": ""}, ["58%", "28%", "14%"], None),              # not percentages: shares of 99
        ([35, 15], {"unit": " GB"}, ["70%", "30%"], None),
    ],
)
def test_pie_writes_percentages_as_given(values: list[float], changes: dict[str, Any], texts: list[str], warning: str | None, caplog: pytest.LogCaptureFixture) -> None:
    p = pie(**{"labels": list("abc")[: len(values)], "values": values, "unit": "%", "title": "Budget", **changes})
    assert p.percents() == texts
    with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
        assert cls_of("pie").validate_project(p, None) == []
    assert len(caplog.records) == (warning is not None)
    assert warning is None or (warning in caplog.text and f"pie: the values {values[0]}, {values[1]}" in caplog.text)


def test_pie_fractions_are_percentages_everywhere() -> None:
    p = pie(labels=list("abcd"), values=[0.57, 0.4, 0.02, 0.01], unit="%", donut=True, other_below=5)
    assert [(s.label, s.value) for s in p.slices()] == [("a", 57), ("b", 40), ("Other", 3)]
    assert p.center_text() == "100%" and p.number(p.slices()[0].value) == "57%"
    assert pie(labels=["a"], values=[1], unit="%", rest="Else").percents() == ["1%", "99%"]   # 1 is no fraction


def test_pie_rest_is_the_last_slice_up_to_100() -> None:
    p = pie(labels=["Rent", "Food"], values=[15.1, 35.2], unit="%", rest="Else", sort=True, donut=True, highlight="Else")
    assert [tuple(s) for s in p.slices()] == [("Food", 35.2, None, False), ("Rent", 15.1, None, False), ("Else", 49.7, "dim", False)]
    assert p.percents() == ["35.2%", "15.1%", "49.7%"] and p.center_text() == "100.0%" and p.sum_warning() is None
    assert p.highlight_index() == 2 and "slice:Else" in cls_of("pie").target_names(p)
    grouped = pie(labels=list("abcd"), values=[30, 4, 3, 13], unit="%", rest="Else", other_below=5)   # 4 of 50 is 8 %, 4 of 100 is not
    assert [(s.label, s.value) for s in grouped.slices()] == [("a", 30), ("d", 13), ("Other", 7), ("Else", 50)]
    assert [s.label for s in pie(labels=list("abc"), values=[5, 4, 3], unit="%", rest="Else", max_slices=2).slices()] == ["a", "Other", "Else"]
    assert pie(labels=list("abcdef"), values=[1] * 6, unit="%", rest="Else").uses_legend()


def test_pie_labels_write_a_percentage_once_and_rest_differs_from_other() -> None:
    cls = cls_of("pie")
    scene = object.__new__(cls)
    scene.params, scene.theme = pie(labels=list("abc"), values=[30, 4, 3], unit="%", rest="Else", other_below=5, show_values="both"), Theme()
    slices = scene.params.slices()
    assert scene._label_texts(slices) == [("a", "30%"), ("Other", "7%"), ("Else", "63%")]
    assert len(set(scene._colors(slices))) == 3
    scene.params = pie(show_values="both", unit=" GB")
    assert scene._label_texts(scene.params.slices())[0] == ("Frames", "62% · 62 GB")


def test_pie_center_legend_and_highlight() -> None:
    assert pie(donut=True, unit=" s").center_text() == "100 s" and pie(donut=True, center="").center_text() == ""
    assert not pie().uses_legend() and pie(legend=True).uses_legend()
    assert pie(labels=list("abcdefg"), values=[1] * 7).uses_legend()                     # more than 6 slices
    assert pie(highlight="Text").highlight_index() == 1 and pie(highlight=0).highlight_index() == 0


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"values": [1, 2]}, "labels has 5 entries but values has 2"),
        ({"labels": ["a", "a"], "values": [1, 2]}, "unique"),
        ({"values": [1, -2, 3, 4, 5]}, "must not be negative"),
        ({"values": [0, 0, 0, 0, 0]}, "add up to 0"),
        ({"colors": ["primary"]}, "colors has 1 entries"),
        ({"center": "x"}, "set donut: true"),
        ({"highlight": "Nope"}, "is not a slice"),
        ({"highlight": "Join", "other_below": 8}, "grouped into 'Other'"),
        ({"highlight": 7}, "out of range"),
        ({"labels": [f"s{i}" for i in range(30)], "values": [1] * 30}, "at most 24"),
        ({"labels": ["Other", "b", "c"], "values": [5, 1, 1], "max_slices": 2}, "other_label 'Other' is also a label"),
        ({"hole": 0.95, "donut": True}, "less than or equal to 0.85"),
        ({"rest": "Else"}, 'rest is what percentages leave to 100; set unit: "%"'),
        ({"rest": "Else", "unit": "%"}, "rest: the values already add up to 100%"),
        ({"rest": "Else", "unit": "%", "labels": ["a", "b"], "values": [0.35, 0.15]}, "write 35 for 0.35"),
        ({"rest": "Else", "unit": "%", "labels": ["a", "b"], "values": [0.36, 0.65]}, "write 35 for 0.35"),
        ({"rest": "a", "unit": "%", "labels": ["a", "b"], "values": [1, 2]}, "rest 'a' is also the name of another slice"),
        ({"rest": "Other", "unit": "%", "labels": ["a", "b", "c"], "values": [50, 1, 2], "other_below": 5}, "rest 'Other' is also the name"),
    ],
)
def test_pie_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        pie(**changes)
    assert message in str(caught.value)


# ----- heatmap params ----------------------------------------------------------------------------


def test_heatmap_params() -> None:
    p = heatmap()
    assert p.shape() == (3, 4) and p.kind() == "sequential" and len(p.known()) == 11
    assert heatmap(values=[[1, -1], [0, 2]], rows=None, columns=None).kind() == "diverging"
    assert heatmap(values=[[1, -1], [0, 2]], rows=None, columns=None, scale="sequential").kind() == "sequential"
    assert p.cells_of("cell2.3") == [(1, 2)] and p.cells_of("row:Tue") == [(1, c) for c in range(4)]
    assert p.cells_of("col4") == [(r, 3) for r in range(3)] and p.cells_of("col:9h") == p.cells_of("col1")
    assert heatmap(value_format="{:.1f}", unit="%").number(3) == "3.0%"


@pytest.mark.parametrize(
    ("values", "texts"),
    [
        ([0.996, 0.5], ["0.996", "0.500"]),          # not 1.00
        ([0.004, 1], ["0.004", "1.000"]),            # not 0.00
        ([-0.004, 7.9996], ["-0.0040", "7.9996"]),
        ([0.1234, 0.1229], ["0.1234", "0.1229"]),    # as written
        ([0.12341, 0.12291], ["0.12", "0.12"]),      # alike, but neither reads as a false number
        ([0.125, 1 / 3, 0.61803], ["0.12", "0.33", "0.62"]),   # one short value among computed ones
        ([0.125, 0.996, 1 / 3], ["0.125", "0.996", "0.333"]),
        ([0.00001, 1], ["10⁻⁵", "1"]),               # 4 decimals would not help
        ([1, 0.1 + 0.2], ["1.0", "0.3"]),
        ([0.0004, 0.0012], ["0.0004", "0.0012"]),
    ],
)
def test_heatmap_cells_show_no_false_zero_or_whole_number(values: list[float], texts: list[str]) -> None:
    p = heatmap(values=[values], rows=None, columns=None)
    assert [p.number(v) for v in values] == texts
    assert heatmap(values=[values], rows=None, columns=None, value_format="{:.1f}").number(0.996) == "1.0"


@pytest.mark.parametrize(("letters", "text"), [(8, "3 × 10⁻⁵"), (4, "0.0"), (2, None)])
def test_heatmap_drops_powers_of_ten_before_it_hides_values(
    letters: int, text: str | None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    scene, size = _measuring_scene(heatmap(values=[[0.00003, 0.5]], rows=None, columns=None), monkeypatch)
    with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
        cell_format, fitting = scene._values_look((letters + 0.5) * size + 0.12, 2 * size, size)
    assert (None if fitting is None else format_value(0.00003, cell_format)) == text
    assert ("some values are rounded" in caplog.text) == (text == "0.0")


@pytest.mark.parametrize(
    ("params", "warnings"),
    [
        ({"scale_max": 20}, ["heatmap: cell2.2 (1,000) lies beyond scale_max 20 and has its colour"]),
        ({"scale_min": 5, "scale_max": 1000, "legend": False}, ["heatmap: cell1.1 (0) lies beyond scale_min 5 and has its colour"]),
        ({"scale_max": 9.5, "title": "Load", "rows": ["Mon", "Tue"], "columns": ["9h", "12h"]},
         ["heatmap 'Load': cell1.2 Mon/12h (10), cell2.1 Tue/9h (15), cell2.2 Tue/12h (1,000) lie beyond scale_max 9.5 and have its colour"]),
        ({"values": [[1, 2, 3, None, 4, 5, 6, 7]], "scale_max": 0},
         ["heatmap: cell1.1 (1), cell1.2 (2), cell1.3 (3), cell1.5 (4), cell1.6 (5) and 2 more lie beyond scale_max 0 and have its colour"]),
        ({"scale_max": 1000}, []),
        ({}, []),
    ],
)
def test_validate_names_heatmap_values_beyond_the_scale(make_project, params: dict[str, Any], warnings: list[str], caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, [{"id": "a", "type": "heatmap", "params": {"values": [[0, 10], [15, 1000]], **params}, "beats": n_beats(1)}])
    with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
        assert project_problems(project) == []
    assert [r.getMessage() for r in caplog.records if r.name == "vidgen.scenes"] == warnings


def _measuring_scene(p: Any, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, float]:
    """A heatmap scene only for measuring (a letter is as wide as its size) and its value size."""
    cls = cls_of("heatmap")
    scene = object.__new__(cls)
    scene.params, scene.theme, scene.spec = p, Theme(), SimpleNamespace(id="h")
    monkeypatch.setattr(cls, "text", lambda self, text, size: SimpleNamespace(width=len(text) * size, height=size))
    return scene, float(scene.theme.size(p.value_size))


@pytest.mark.parametrize(
    ("changes", "letters", "text", "message"),
    [
        ({}, 5, "0.996", None),
        ({}, 4, "1.0", "some values are rounded"),                # shown with fewer decimals, not hidden
        ({"show_values": True}, 3, "1.0", "some values are rounded"),
        ({}, 2, None, None),                                      # not even 1.0 fits
        ({"show_values": True}, 2, None, "they are hidden"),
        ({"show_values": False}, 5, None, None),
        ({"value_format": "{:.1f}"}, 3, "1.0", None),             # a given format is kept, without a warning
        ({"value_format": "{:.3f}"}, 4, None, None),
        ({"value_format": "{:.3f}", "show_values": True}, 4, None, "they are hidden"),
    ],
)
def test_heatmap_drops_decimals_before_it_hides_values(
    changes: dict[str, Any], letters: int, text: str | None, message: str | None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    scene, size = _measuring_scene(heatmap(values=[[0.996, 0.5]], rows=None, columns=None, **changes), monkeypatch)
    with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
        cell_format, fitting = scene._values_look((letters + 0.5) * size + 0.12, 2 * size, size)
    assert (None if fitting is None else cell_format.format(0.996)) == text
    assert len(caplog.records) == (message is not None)
    assert message is None or message in caplog.text


@pytest.mark.parametrize(("letters", "text"), [(6, "0.9963"), (5, "0.996"), (4, "1.00")])
def test_heatmap_drops_exact_decimals_first(letters: int, text: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    scene, size = _measuring_scene(heatmap(values=[[0.9963, 0.25]], rows=None, columns=None), monkeypatch)
    with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
        cell_format, _ = scene._values_look((letters + 0.5) * size + 0.12, 2 * size, size)
    assert cell_format.format(0.9963) == text
    assert ("some values are rounded" in caplog.text) == (letters < 6)
    assert ("zero or whole number" in caplog.text) == (text == "1.00")   # said only when it is so


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"values": [[1, 2], [3]]}, "same number of values"),
        ({"values": [[]]}, "at least one value"),
        ({"rows": ["a"]}, "rows has 1 labels but the matrix has 3 rows"),
        ({"columns": ["a", "a", "b", "c"]}, "columns labels must be unique"),
        ({"values": [[None, None, None, None]] * 3}, "no values"),
        ({"values": [[0] * 41], "rows": None, "columns": None}, "at most 40"),
        ({"scale_min": 5, "scale_max": 1}, "greater than scale_min"),
        ({"scale": "diverging", "scale_min": 1, "scale_max": 9}, "center 0 must lie between"),
        ({"highlight": ["cell4.1"]}, "3 rows and 4 columns"),
        ({"highlight": ["row:Sun"]}, "no such row"),
        ({"highlight": ["col9"]}, "no such column"),
        ({"highlight": ["diag"]}, "use cell<R>.<C>"),
        ({"value_format": "{:q}"}, "invalid number format"),
    ],
)
def test_heatmap_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        heatmap(**changes)
    assert message in str(caught.value)


def test_validate_checks_pie_and_heatmap_targets(make_project) -> None:
    project = load(make_project, [
        {"id": "p", "type": "pie", "params": SHARES, "beats": [{"text": "a", "actions": [{"highlight": "slice:Txt"}]}]},
        {"id": "h", "type": "heatmap", "params": GRID, "beats": [{"text": "a", "actions": [{"highlight": "cell4.1"}]}]},
    ])
    messages = [p.message for p in project_problems(project)]
    assert any("unknown target 'slice:Txt'" in m and "did you mean 'slice:Text'" in m for m in messages)
    assert any("unknown target 'cell4.1'" in m for m in messages)


# ----- rendering ---------------------------------------------------------------------------------------


def _texts(scene: Any) -> list[Text]:
    return [m for t in scene.targets for m in t.mobject.get_family() if isinstance(m, Text)]


def _floor(project: Project, size: tuple[int, int]) -> float:
    with tempconfig({"frame_width": frame_size(*size)[0], "frame_height": frame_size(*size)[1]}):
        runtime.set_context(project)
        floor = readable_size()
        runtime.clear_context()
    return floor


@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)])
@pytest.mark.parametrize(
    ("kind", "p", "timing"),
    [
        ("pie", {**SHARES, "title": "Where the time goes", "highlight": "Text"}, 2),
        ("pie", {"labels": ["Mobile", "Desktop", "Tablet", "TV", "Car", "Watch"], "values": [5200, 3100, 640, 120, 60, 80], "donut": True,
                 "center_label": "visits", "other_below": 2, "reveal": "per_beat"}, 4),
        ("pie", {"labels": [f"s{i}" for i in range(12)], "values": list(range(12, 0, -1)), "donut": True, "show_values": "both"}, 0),
        ("heatmap", {**GRID, "title": "Renders", "legend_label": "renders", "highlight": ["col:18h"]}, 2),
        ("heatmap", {"values": [[1.0, 0.8, -0.3], [0.8, 1.0, 0.1], [-0.3, 0.1, 1.0]], "rows": ["a", "b", "c"], "columns": ["a", "b", "c"],
                     "value_format": "{:.1f}", "reveal": "rows", "highlight": ["cell3.1", "row2"]}, 4),
    ],
)
@pytest.mark.slow
def test_pie_and_heatmap_render_within_their_beats_and_the_safe_area(kind: str, p: dict[str, Any], timing: int, size: tuple[int, int], make_project, media: Path) -> None:
    extra = {"beats": n_beats(timing)} if timing else {"duration": 2.5}
    project = load(make_project, [{"id": "s", "type": kind, "params": p, **extra}])
    scene, duration, _ = render_scene(project, "s", media, *size)
    assert duration == pytest.approx(expected_duration(scene), abs=1.5 / FPS)
    assert all(scene.beat_busy[b] <= scene.beat_duration(b) + scene.pad + 1e-6 for b in scene.beat_busy)
    safe = safe_area_of(size)
    for t in scene.targets:
        assert safe.contains(t.mobject, tolerance=0.05), t.name
    texts = _texts(scene)
    assert texts and min(t.font_size for t in texts) >= _floor(project, size) * 0.99


@pytest.mark.render
@pytest.mark.slow
def test_pie_labels_stack_without_overlaps_and_read_on_their_slices(make_project, media: Path) -> None:
    p = {"labels": ["Big", "s1", "s2", "s3", "s4", "s5"], "values": [80, 5, 5, 4, 3, 3], "highlight": "s2", "legend": False}
    project = load(make_project, [{"id": "p", "type": "pie", "params": p, "beats": n_beats(2)}])
    scene = render(project, "p", media)
    labels = [m for m in scene._labels if m is not None]
    assert len(labels) == 6
    for a in range(len(labels)):
        for b in range(a + 1, len(labels)):
            assert not overlaps(labels[a], labels[b])
    assert scene._inside == {0}                                   # only the big slice holds its label
    inside = scene._labels[0]                                     # dimmed with its slice: recoloured for it
    fill = mix_colors(scene._wedges[0].get_fill_color().to_hex(), scene.theme.background, scene.dimmed_opacity, theme=scene.theme)
    for m in inside.family_members_with_points():
        assert m.get_fill_color().to_hex().upper() == text_color_on(fill, theme=scene.theme).upper()
        assert contrast_ratio(hex_rgb(m.get_fill_color().to_hex()), hex_rgb(fill)) >= 4.5
    assert sum(1 for m in scene._leaders if m is not None) == 5
    a, s = scene._angles[2]                                       # s2 moved out along its middle
    fresh = scene._wedge(a, s, scene._wedges[2].get_fill_color().to_hex())
    d = scene._wedges[2].get_center() - fresh.get_center()
    assert np.allclose(d[:2], np.array([math.cos(a + s / 2), math.sin(a + s / 2)]) * 0.1 * scene._radius, atol=1e-6)
    assert scene._wedges[0].get_fill_opacity() < 0.5 and scene._wedges[2].get_fill_opacity() == pytest.approx(1.0)
    total = sum(abs(sw) for _, sw in scene._angles)
    assert total == pytest.approx(2 * math.pi)


@pytest.mark.render
@pytest.mark.slow
def test_pie_portrait_puts_labels_that_do_not_fit_in_a_key(make_project, media: Path) -> None:
    p = {"labels": ["Manim frames", "Text layout", "Audio", "ffmpeg join", "Other work"], "values": [62, 18, 9, 7, 4]}
    project = load(make_project, [{"id": "p", "type": "pie", "params": p, "beats": n_beats(1)}], **VERTICAL)
    scene = render(project, "p", media, size=(90, 160))
    assert all(m is None for m in scene._leaders)                 # no side labels in a narrow frame
    assert scene._radius >= 0.3 * safe_area_of((90, 160)).width
    keys = [scene._labels[i] for i in range(5) if i not in scene._inside]
    assert keys and all(k.get_top()[1] < scene._center[1] - scene._radius for k in keys)   # below the pie


@pytest.mark.slow
@pytest.mark.render
def test_pie_per_beat_sweeps_one_slice_per_beat_and_early_reveal(make_project, media: Path) -> None:
    p = {"labels": ["a", "b", "c"], "values": [3, 2, 1], "reveal": "per_beat", "donut": True}
    project = load(make_project, [{"id": "p", "type": "pie", "params": p, "beats": beats(None, [{"reveal": "slice3"}], None)}])
    scene = render(project, "p", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert plays(scene, "p_b3") == []                             # slice 3 came early
    assert all(scene.is_shown(t) for t in scene.targets)
    hole = scene.find_targets("center")[0].mobject
    assert scene.params.center_text() == "6" and len(hole) == 1
    assert np.allclose(hole.get_center()[:2], scene._center[:2], atol=0.2) and hole.width < 2 * scene._inner


@pytest.mark.slow
@pytest.mark.render
def test_heatmap_cells_colours_text_and_highlight(make_project, media: Path) -> None:
    p = {**GRID, "highlight": ["row:Tue", "cell1.1"]}
    project = load(make_project, [{"id": "h", "type": "heatmap", "params": p, "beats": n_beats(2)}])
    scene = render(project, "h", media)
    scale = scene._scale
    for r, row in enumerate(GRID["values"]):
        for c, v in enumerate(row):
            cell, text = scene._cells_[r][c], scene._texts[r][c]
            if v is None:
                assert text is None and cell.get_fill_color().to_hex().upper() == scene.theme.color("surface").upper()
                continue
            assert cell.get_fill_color().to_hex().upper() == scale(v)
            assert text is not None and text.original_text == str(v)
            if r == 1 or (r, c) == (0, 0):
                assert cell.get_fill_opacity() == pytest.approx(1.0)
                assert contrast_ratio(hex_rgb(text.family_members_with_points()[0].get_fill_color().to_hex()), hex_rgb(scale(v))) >= 4.5
            else:
                assert cell.get_fill_opacity() < 0.5
    boxes = [m for m in scene.mobjects if type(m).__name__ == "Rectangle" and m.get_stroke_width() >= 3.9]
    assert len(boxes) == 2
    g = scene._grid
    assert any(b.width == pytest.approx(g.width, abs=1e-6) for b in boxes)   # the whole row
    assert [t.name for t in scene.targets if not scene.is_shown(t)] == []


@pytest.mark.slow
@pytest.mark.render
def test_heatmap_rows_reveal_and_early_row(make_project, media: Path) -> None:
    project = load(make_project, [{"id": "h", "type": "heatmap", "params": {**GRID, "reveal": "rows"}, "beats": beats(None, [{"reveal": "row3"}], None)}])
    scene = render(project, "h", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert plays(scene, "h_b3") == []
    assert all(scene.is_shown(t) for t in scene.targets)


@pytest.mark.render
@pytest.mark.slow
def test_heatmap_too_big_for_the_frame_hides_values_and_warns(make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    values = [[r * 24 + c for c in range(24)] for r in range(8)]
    project = load(make_project, [{"id": "h", "type": "heatmap", "params": {"values": values, "show_values": True}, "beats": n_beats(1)}], **VERTICAL)
    with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
        scene = render(project, "h", media, size=(90, 160))
    assert all(t is None for row in scene._texts for t in row)
    assert any("do not fit this frame at a readable size" in r.message for r in caplog.records)
    assert any("too small for readable values" in r.message for r in caplog.records)
    bar = scene.find_targets("legend")[0].mobject
    assert bar.get_top()[1] < scene._grid.y0                         # 9:16: the legend is below
