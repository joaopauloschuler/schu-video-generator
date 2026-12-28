"""Marks on the x axis of a ``line_chart``: ``events``, ``periods`` and ``forecast_from``. Where they stand, what is
refused, target names and steps, the rows of labels, the dashed part of the lines, and one tiny render with a legend."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import tempconfig
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import laid_out, render
from test_builtin_scenes import cls_of
from vidgen.api import VMobject
from vidgen.project import Project
from vidgen.scenes.chart_marks import LABEL_GAP, SpanLabel, add_dashes, label_centres, split_path
from vidgen.theme import Theme

NUMBERS = {"x": [2020, 2022, 2024], "series": {"a": [1, 2, 3]}}
DATES = {"x": ["2020", "2021-07", "2024-01-01"], "series": {"a": [1, 2, 3]}}
MONTHS = {"x": ["J", "F", "J"], "series": {"a": [1, 2, 3]}}


def params(raw: dict[str, Any], **more: Any) -> Any:
    return cls_of("line_chart").validate_params({**raw, **more}, Theme())


def load(make_project, raw: dict[str, Any], beats: list[dict[str, Any]], **overrides: Any) -> Project:
    scene = {"id": "c", "type": "line_chart", "params": raw, "beats": beats}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}, **overrides)))


@pytest.mark.parametrize(
    ("raw", "at", "position"),
    [(NUMBERS, 2021.5, 2021.5), (NUMBERS, "2021", 2021), (NUMBERS, 2024, 2024),
     (DATES, datetime.date(2023, 1, 1), 2023), (DATES, 2022, 2022), (DATES, "2021-07", 2021 + 181 / 365),
     ({**DATES, "x_spacing": "even"}, "2021-07", 1), (MONTHS, "F", 1),
     ({"x": ["2019", "2018"], "x_spacing": "even", "series": {"a": [1, 2]}}, 2018, 1)],
)
def test_where_an_event_stands(raw: dict[str, Any], at: Any, position: float) -> None:
    p = params(raw, events=[{"at": at, "label": "e"}])
    assert p.position_of(p.events[0].at) == pytest.approx(position)


@pytest.mark.parametrize(
    ("raw", "marks", "message"),
    [(NUMBERS, {"events": [{"at": 2025, "label": "e"}]}, r"events\[0\]\.at: 2025 is outside the x axis \(2020 to 2024\)"),
     (NUMBERS, {"events": [{"at": datetime.date(2021, 3, 1), "label": "e"}]}, r"'2021-03-01' cannot be placed on an x axis of numbers; write every x as a date too, a year in quotes \('2020'\)"),
     (NUMBERS, {"events": [{"at": "launch", "label": "e"}]}, "write a number"),
     (DATES, {"periods": [{"from": "2019-12", "to": 2021, "label": "p"}]}, r"periods\[0\]\.from: 2019-12 is outside the x axis \(2020 to 2024-01-01\)"),
     (DATES, {"events": [{"at": "2021-13", "label": "e"}]}, "'2021-13' is not a date that exists"),
     (DATES, {"events": [{"at": 2021.5, "label": "e"}]}, "'2021.5' is not a date"),
     (DATES, {"events": [{"at": datetime.datetime(2021, 1, 1, 5), "label": "e"}]}, "times of day are not supported"),
     (MONTHS, {"events": [{"at": "M", "label": "e"}]}, r"'M' is not one of the x values \(J, F, J\)"),
     (MONTHS, {"events": [{"at": "J", "label": "e"}]}, "'J' stands 2 times in x"),
     (NUMBERS, {"periods": [{"from": 2022, "to": 2022, "label": "p"}]}, r"periods\[0\]: from must come before to"),
     (NUMBERS, {"events": [{"at": 2021, "label": "e"}, {"at": 2022, "label": "e"}]}, r"events\[1\]: the label 'e' is used twice"),
     (NUMBERS, {"events": [{"at": 2021, "label": str(i)} for i in range(5)]}, "at most 4 items"),
     (NUMBERS, {"forecast_from": 2024}, "values of the series on both sides"),
     ({"x": [1, 2, 3], "series": {"a": [1, 2, None]}}, {"forecast_from": 2}, "values of the series on both sides"),
     (NUMBERS, {"forecast_from": 2022, "changes": [[3, 2, 1]]}, "forecast_from cannot be used with changes")],
)
def test_marks_without_a_place_are_refused(raw: dict[str, Any], marks: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(raw, **marks)


def test_two_series_with_one_name_are_refused() -> None:
    with pytest.raises(ValidationError, match="two series are named 'a'; give each its own name"):
        params({"x": [1, 2], "series": [{"name": "a", "values": [1, 2]}, {"name": "a", "values": [2, 3]}]})


def test_points_with_one_x_text_are_numbered() -> None:
    names = cls_of("line_chart").target_names
    assert [n for n in names(params(MONTHS)) if "@" in n] == ["point:a@J#1", "point:a@F", "point:a@J#2"]
    rounded = params({"x": [1.1, 1.2, 2], "x_format": "{:.0f}", "series": {"a": [1, None, 3]}})
    assert [n for n in names(rounded) if "@" in n] == ["point:a@1#1", "point:a@2"]


@pytest.mark.parametrize("reveal", ["per_beat", "all"])
def test_names_and_steps_in_the_order_of_the_axis(reveal: str) -> None:
    marks = {"events": [{"at": 2023, "label": "late"}, {"at": 2020, "label": "early"}], "periods": [{"from": 2021, "to": 2024, "label": "long"}]}
    p = params(NUMBERS, reveal=reveal, changes=[[3, 2, 1]], **marks)
    names = cls_of("line_chart").target_names(p)
    assert names[names.index("event1") :] == ["event1", "event:late", "event2", "event:early", "period1", "period:long", "change1"]
    assert [s.focus for s in cls_of("line_chart").reveal_steps(p)] == ["series1", "event2", "period1", "event1", "change1"]
    assert cls_of("line_chart").target_names(params(NUMBERS, forecast_from=2022))[-1] == "forecast"


def event(x: float) -> SpanLabel:
    return SpanLabel("e", x, x, "text", has_line=True)


def test_labels_move_aside_but_stay_at_their_marks() -> None:
    assert label_centres([event(3), event(7)], [2, 2], [False, False], 0, 10) == pytest.approx([3, 7])
    assert label_centres([event(0), event(10)], [2, 2], [False, False], 0, 10) == pytest.approx([1, 9])   # inside the area
    near = label_centres([event(5), event(6)], [2, 2], [False, False], 0, 10)
    assert near is not None and near[1] - near[0] == pytest.approx(2 + LABEL_GAP) and near[1] <= 7 + LABEL_GAP / 2 + 1e-9
    assert label_centres([event(4.9), event(5), event(5.1)], [2, 2, 2], [False] * 3, 0, 10) is None
    assert label_centres([event(5)] * 4, [2] * 4, [False, True, True, False], 0, 10) is not None   # four at one x
    # the line of the upper label passes beside the lower one
    centres = label_centres([event(5), event(5.5)], [2, 2], [True, False], 0, 10)
    assert centres is not None and centres[1] - 1 == pytest.approx(5 + LABEL_GAP / 2) and centres[0] == 5
    # a period's label may stand anywhere over its span
    assert label_centres([event(5), SpanLabel("p", 4, 9, "text")], [2, 2], [False, False], 0, 10) == pytest.approx([5, 7 + LABEL_GAP])


@pytest.mark.slow
@pytest.mark.parametrize(
    ("labels", "at", "readable"),
    [(["Product launch", "First big customer", "The pandemic begins", "Series B round"], [2016, 2018, 2020.2, 2023], True),
     (["one", "two", "three", "four"], [2020] * 4, True),
     (["Bundesverfassungsgerichtsurteil", "Internationalisierungsstrategien"], [2019, 2020], False)],
)
def test_labels_that_do_not_fit_in_portrait_become_smaller(make_project, caplog, labels: list[str], at: list[float], readable: bool) -> None:
    raw = {"x": [2015, 2024], "series": {"sales": [1, 8]}, "events": [{"at": x, "label": label} for x, label in zip(at, labels)]}
    with tempconfig({"frame_width": 8.0, "frame_height": 8.0 * 16 / 9, "pixel_width": 90, "pixel_height": 160}):
        scene = laid_out(load(make_project, raw, [{"text": "one"}], format={"width": 1080, "height": 1920}), "c")
        area = scene.safe_area
    drawn = [scene.find_targets(f"event{i}")[0].mobject[1] for i in range(1, len(labels) + 1)]
    assert all(area.x0 - 1e-6 <= m.get_left()[0] and m.get_right()[0] <= area.x1 + 1e-6 for m in drawn)
    assert ("do not fit at the readable size" in caplog.text) is not readable


def test_a_line_is_split_at_the_exact_x() -> None:
    points = np.array([[0, 0, 0], [2, 4, 0], [4, 0, 0]], dtype=float)
    before, after = split_path(points, 1.0)
    assert before.tolist() == [[0, 0, 0], [1, 2, 0]] and after.tolist() == [[1, 2, 0], [2, 4, 0], [4, 0, 0]]
    before, after = split_path(points, 2.0)
    assert before.tolist() == points[:2].tolist() and after.tolist() == points[1:].tolist()
    before, after = split_path(points, 5.0)
    assert len(before) == 3 and len(after) == 0
    line = VMobject()
    add_dashes(line, points[:2], dash=1.0, gap=0.5)
    pieces = [(s[0], s[-1]) for s in line.get_subpaths()]
    lengths = [np.linalg.norm(b - a) for a, b in pieces]
    assert lengths == pytest.approx([lengths[0]] * 3) and lengths[0] == pytest.approx(1.0, rel=0.15) and pieces[-1][1] == pytest.approx(points[1])


def test_the_forecast_is_dashed_and_respects_gaps(make_project) -> None:
    raw = {"x": [1, 2, 3, 4, 5], "series": {"holes": [1, 2, None, 3, 4], "short": [1, 1, 1, None, None], "plan": [None, None, None, 2, 3]},
           "forecast_from": 2.5, "events": [{"at": 3, "label": "launch"}]}
    scene = laid_out(load(make_project, raw, [{"text": "one"}]), "c")
    x_pos = scene._axes_now.x_pos
    solid, dashed = scene._lines[0][0], scene.find_targets("forecast")[0].mobject[1][0]
    assert solid.get_right()[0] == pytest.approx(x_pos(2)) and dashed.get_left()[0] == pytest.approx(x_pos(4))
    assert dashed.get_right()[0] == pytest.approx(x_pos(5), abs=1e-6) and len(dashed.get_subpaths()) > 3
    short = scene._lines[1][0]
    assert short.get_right()[0] == pytest.approx(x_pos(2.5))
    assert not scene._lines[2][0].has_points()   # all of it is forecast
    label = scene.find_targets("event:launch")[0].mobject[1]
    assert label.get_bottom()[1] > scene._plot.y1


@pytest.mark.slow
@pytest.mark.render
def test_marks_render_with_a_legend_above_them(make_project, tmp_path: Path) -> None:
    raw = {"x": [2020, 2021, 2022, 2023], "y_label": "sales", "reveal": "all",
           "series": {"a very long series name": [1, 9, 1, 9], "another very long name": [9, 1, 9, 1], "plan only from here": [None, None, None, 5]},
           "events": [{"at": 2020.5, "label": "launch"}, {"at": 2023, "label": "end"}], "periods": [{"from": 2021, "to": 2022, "label": "test"}], "forecast_from": 2022}
    beats = [{"text": "one two three four"}, {"text": "now the forecast and the end", "actions": [{"reveal": "forecast"}, {"reveal": "event:end"}]}, {"text": "one two"}]
    scene = render(load(make_project, raw, beats, format={"width": 1080, "height": 1920}), "c", tmp_path, size=(90, 160))
    names = ["forecast", "event1", "event2", "period1", "series1", "series2", "series3"]
    assert all(scene.is_shown(name) for name in names)
    for i in range(3):   # nothing is missing, nothing is drawn twice
        assert scene.on_screen_parts(scene._drawn[i])
        assert scene.on_screen_parts(scene.find_targets("forecast")[0].mobject[i + 1])
    family = [id(m) for m in scene.get_mobject_family_members()]
    assert len(family) == len(set(family))
    labels = [scene.find_targets(name)[0].mobject[1] for name in ("event1", "event2", "period1")]
    title = scene._axes_now.y_title
    assert all(scene._plot.y1 < m.get_bottom()[1] and m.get_top()[1] < title.get_bottom()[1] for m in labels)
    band, line = scene.find_targets("period1")[0].mobject[0], scene.find_targets("event1")[0].mobject[0]
    assert band.z_index < line.z_index < scene._lines[0][0].z_index
