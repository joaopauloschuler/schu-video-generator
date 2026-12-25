"""``stops`` of a ``line_chart``: every step draws the lines on to the next x. What is refused, the steps, how far the
lines, their markers and their end labels are after each stop (jumped to, no frames), and one tiny render."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from test_actions import laid_out, render
from test_builtin_scenes import cls_of
from test_line_chart_marks import DATES, MONTHS, load, params
from vidgen.scenes.chart_stops import last_reached, path_until
from vidgen.scenes.line_chart import _box, _overlaps

X = {"x": [1, 2, 3, 4, 5]}
TWO = {**X, "series": {"rise": [1, 2, 9, 3, 1], "late": [None, None, 4, None, 8.5]}, "stops": [2, 3.5]}
CLOSE = {**X, "series": {"a": [1, 5, 5, 3, 1], "b": [2, 4.9, 6, 7, 12]}, "stops": [2]}


@pytest.mark.parametrize(
    ("raw", "message"),
    [({"stops": [3], "changes": [[1, 2, 3, 4, 5]]}, "stops cannot be used with changes"),
     ({"stops": [3], "forecast_from": 4}, "stops cannot be used with forecast_from"),
     ({"stops": [3], "reveal": "all"}, "stops cannot be used with reveal: all .*leave reveal out"),
     ({"stops": [1, 3]}, r"stops\[0\]: 1 is the first x, so nothing would be drawn; start after it"),
     ({"stops": [4, 2]}, r"stops\[1\]: 2 must come after the stop before it \(4\)"),
     ({"stops": [4, 4]}, r"stops\[1\]: 4 must come after the stop before it \(4\)"),
     ({"stops": [3, 6]}, r"stops\[1\]: 6 is outside the x axis \(1 to 5\)"),
     ({"stops": ["peak"]}, r"stops\[0\]: 'peak' cannot be placed on an x axis of numbers")],
)
def test_stops_that_do_not_fit_are_refused(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params({**X, "series": {"a": [1, 2, 3, 2, 1]}}, **raw)


@pytest.mark.parametrize(
    ("raw", "stops", "positions"),
    [(X, [2, 3.5], [2, 3.5, 5]), (X, [4, 5], [4, 5]), ({"x": [1, 2]}, [1.5], [1.5, 2]), (DATES, ["2021-07"], [2021 + 181 / 365, 2024]),
     (DATES, [2023], [2023, 2024]), ({"x": ["J", "F", "M"]}, ["F"], [1, 2]), ({**DATES, "x_spacing": "even"}, ["2021-07"], [1, 2]), (X, [], [])],
)
def test_the_last_step_draws_the_rest(raw: dict[str, Any], stops: list[Any], positions: list[float]) -> None:
    p = params({**raw, "series": {"a": [1.0] * len(raw["x"])}}, stops=stops)
    assert p.stop_positions() == pytest.approx(positions)
    assert len(cls_of("line_chart").reveal_steps(p)) == max(1, len(positions))


def test_a_category_that_repeats_is_no_stop() -> None:
    with pytest.raises(ValidationError, match="'J' stands 2 times in x"):
        params(MONTHS, stops=["J"])


def test_each_step_rises_or_falls_as_the_first_series_does_there() -> None:
    steps = cls_of("line_chart").reveal_steps(params(TWO, stops=[1.5, 3], events=[{"at": 4, "label": "e"}]))
    assert [(s.focus, s.result) for s in steps] == [("series1", "rise"), ("series1", "rise"), ("series1", "fall"), ("event1", None)]


def test_no_cursor_sweeps_along_lines_with_stops() -> None:
    problem = cls_of("line_chart").trace_problem(params(TWO), "series1", None)
    assert problem == ("target", "series1: the lines are drawn stop by stop (stops), so no cursor can sweep along them")


def test_a_path_keeps_its_gaps_and_ends_at_the_very_x() -> None:
    points = np.array([[0, 0, 0], [1, 2, 0], [2, math.nan, 0], [3, 4, 0], [4, 8, 0], [5, math.nan, 0], [6, 1, 0]])
    runs = [slice(0, 2), slice(3, 5), slice(6, 7)]

    def drawn(x: float, dots: bool = True) -> list[list[list[float]]]:
        return [stretch[:, :2].tolist() for stretch in path_until(points, runs, x, dots)]

    assert drawn(0.5) == [[[0, 0], [0.5, 1]]]
    assert drawn(2.5) == [[[0, 0], [1, 2]]] and last_reached(points, path_until(points, runs, 2.5, True)) == 1
    assert drawn(3.5) == [[[0, 0], [1, 2]], [[3, 4], [3.5, 6]]] and last_reached(points, path_until(points, runs, 3.5, True)) == 3
    assert drawn(3)[1:] == [[[3, 4]]] and drawn(3, dots=False)[1:] == []   # no marker would show where that part begins
    assert drawn(6, dots=False)[2:] == [[[6, 1]]]   # a value on its own always has one


def test_the_decimals_are_honest_about_the_label_of_every_stop() -> None:
    raw = {**X, "series": {"a": [1, 0.004, 3, 4, 5]}}
    assert params(raw).label_format() == "{:,.0f}" and params(raw, stops=[2]).label_format() == "{:,.3f}"
    assert params(TWO).label_values() == [[2, 4], [9, 4], [1, 8.5]]


def said(scene: Any, i: int) -> str:
    return scene._value_part(scene._notes[i]).original_text


def go(scene: Any, k: int) -> None:
    scene._apply_now(scene.go_to_state(k))


def test_lines_markers_and_labels_after_each_stop(make_project) -> None:
    scene, plain = (laid_out(load(make_project, {**TWO, "stops": stops}, [{"text": "one"}]), "c") for stops in (TWO["stops"], []))
    assert scene._axes_now.y == plain._axes_now.y and scene._axes_now.x == plain._axes_now.x
    x_pos = scene._axes_now.x_pos
    line, dots = scene._lines[0]
    go(scene, 0)
    assert line.get_right()[0] == pytest.approx(x_pos(2)) and said(scene, 0) == "2.0"
    assert not scene.is_shown("series2") and scene.is_shown("point:rise@2") and not scene.is_shown("point:rise@3")
    assert dots.get_right()[0] == pytest.approx(x_pos(2), abs=0.06)
    note = scene._notes[0]
    assert note.get_left()[0] == pytest.approx(x_pos(2) + 0.2, abs=0.03) and note.get_y() == pytest.approx(line.get_top()[1], abs=0.05)
    go(scene, 1)
    assert line.get_right()[0] == pytest.approx(x_pos(3.5)) and said(scene, 0) == "9.0"   # the last value, not the 6 there
    assert scene.is_shown("series2") and said(scene, 1) == "4.0" and scene._notes[1].get_left()[0] < x_pos(3.5)
    go(scene, 2)
    assert np.allclose(line.points[::4], scene._points[0][0][:-1]) and [said(scene, i) for i in (0, 1)] == ["1.0", "8.5"]
    assert np.allclose([dot.get_center() for dot in dots], scene._points[0][0]) and all(dot.width == pytest.approx(0.1) for dot in dots)
    assert not scene.go_to_state(1) and not scene.go_to_state(2)


def test_labels_of_close_ends_stand_apart_at_a_stop(make_project) -> None:
    scene = laid_out(load(make_project, CLOSE, [{"text": "one"}]), "c")
    go(scene, 0)
    a, b = scene._notes
    assert not _overlaps(_box(a), _box(b))
    before = [np.array(note.get_left()) for note in (a, b)]
    animations = scene.go_to_state(1)
    scene.add_mobjects_from_animations(animations)
    for animation in animations:
        animation.begin()
    assert np.allclose([note.get_left() for note in (a, b)], before)   # they set out from where they stood
    for animation in animations:
        animation.interpolate(0.5)
    assert a.get_left()[0] == pytest.approx(scene._lines[0][0].get_right()[0] + 0.2, abs=0.03)
    assert scene._lines[0][0].get_right()[0] == scene._lines[1][0].get_right()[0]


def test_a_point_further_on_brings_the_lines_up_to_its_stop(make_project) -> None:
    scene = laid_out(load(make_project, {**TWO, "dots": False}, [{"text": "one"}]), "c")
    scene._apply_now(scene.entrance("point:rise@3"))
    assert scene._state == 1 and scene.is_shown("axes") and scene.is_shown("point:rise@3") and not scene.is_shown("point:rise@2")
    assert scene.entrance("series2") == []
    late = laid_out(load(make_project, TWO, [{"text": "one"}]), "c")
    late._apply_now(late.entrance("series2"))
    assert late._state == 1 and not late.is_shown("point:rise@4")


def test_a_dim_holds_while_the_line_grows_and_undoes_all_of_it(make_project) -> None:
    raw = {**X, "series": {"rise": [1, 2, 10, 125, 30]}, "stops": [2, 4]}
    beats = [{"text": "one"}, {"text": "two", "actions": [{"dim": "series1", "opacity": 0.4, "until": "c_b3"}]}, {"text": "three"}]
    scene = laid_out(load(make_project, raw, beats), "c")
    go(scene, 0)
    (use,) = scene._actions.uses
    target = scene.find_targets("series1")
    scene._apply_now(use.action.apply(scene, target))
    go(scene, 1)
    line, dots = scene._lines[0]
    fills = [m for m in [*dots, *scene._value_part(scene._notes[0])]]
    assert said(scene, 0) == "125" and len(fills) == 5 + 3
    assert line.get_stroke_opacity() == pytest.approx(0.4) and all(m.get_fill_opacity() == pytest.approx(0.4) for m in fills)
    scene._apply_now(use.action.revert(scene, target))
    assert line.get_stroke_opacity() == 1 and all(m.get_fill_opacity() == 1 for m in fills)


def test_a_callout_leaves_out_the_points_further_on(make_project) -> None:
    beats = [{"text": "one", "actions": [{"callout": "point:rise@2", "label": "start"}]}, {"text": "two"}]
    scene = laid_out(load(make_project, TWO, beats), "c")
    go(scene, 0)
    (use,) = scene._actions.uses
    scene._apply_now(use.action.apply(scene, scene.find_targets("point:rise@2")))
    assert scene.on_screen_parts(use.action.made)


def test_a_long_value_between_two_stops_is_said_in_full(make_project) -> None:
    scene = laid_out(load(make_project, {**X, "series": {"peak": [1, 2, 1250, 8, 9]}, "stops": [2]}, [{"text": "one"}]), "c")
    go(scene, 0)
    note, x_pos = scene._notes[0], scene._axes_now.x_pos
    short = note.width
    scene._draw_until(0, x_pos(3.5), np.array([0.2, 0.0]))
    assert said(scene, 0) == "1,250" and note.width > short
    assert note.width + 0.25 <= scene.safe_area.x1 - scene._plot.x1 + 1e-6   # room for it also at the right end
    go(scene, 1)
    assert said(scene, 0) == "9" and note.width == pytest.approx(short, abs=0.05)


@pytest.mark.slow
@pytest.mark.render
def test_stops_render_with_fewer_beats_and_a_word(make_project, tmp_path: Path) -> None:
    raw = {**TWO, "events": [{"at": 4, "label": "law"}]}
    beats = [{"text": "one two three four", "actions": [{"reveal": "point:rise@3", "at": 0.5}]}, {"text": "and then the fall of it all"}]
    scene = render(load(make_project, raw, beats, format={"width": 1080, "height": 1920}), "c", tmp_path, size=(90, 160))
    assert scene._state == 2 and scene.is_shown("event1") and scene.is_shown("point:rise@5")
    assert [said(scene, i) for i in (0, 1)] == ["1.0", "8.5"]
    assert all(m.get_fill_opacity() == 1 for note in scene._notes for m in note.family_members_with_points())
    family = [id(m) for m in scene.get_mobject_family_members()]
    assert len(family) == len(set(family))
