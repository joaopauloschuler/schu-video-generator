"""The ``connect`` beat action: its checks, both ends brought on screen, the way the arrow takes
around other parts, its label, how it follows both targets, what lint reads of it, and one small render."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import RIGHT, UP

from conftest import minimal_config
from test_actions import apply_beat_actions, laid_out, render
from test_lint import check, shape, still_png, text
from test_mark_action import load, tiny_frame, writer
from vidgen.callouts import callout_area
from vidgen.cli import project_problems
from vidgen.scenes.connect_path import END_GAP, SPILL, label_place, path_boxes, path_length, plan_link, point_at, route_points, runs_through
from vidgen.errors import VidgenError
from vidgen.introspect import LayoutRecorder
from vidgen.lint.narration_rule import narration_picture
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.scenes.callout_action import label_avoid, target_area
from vidgen.scenes.connect_action import TIP_LENGTH, Link, text_rows

ITEMS = {"items": ["Naps help", "Everyone needs eight hours of sleep", "Coffee is fine"], "reveal": "all"}
BARS = {"title": "Revenue", "labels": ["Q1", "Q2", "Q3", "Q4"], "values": [32, 41, 38, 57]}
FRAME = Region(-6, -3.5, 6, 3.5)


def box(x: float, y: float, w: float = 1.0, h: float = 1.0) -> Region:
    return Region(x - w / 2, y - h / 2, x + w / 2, y + h / 2)


def path(a: Region, b: Region, wanted: Any = "auto", avoid: tuple[Region, ...] = (), label: tuple[float, float] | None = None) -> np.ndarray:
    return route_points(a, b, plan_link(a, b, wanted, avoid, FRAME, label)[0])


def on_screen(project: Project, *names: str) -> Any:
    """The laid-out scene ``s`` with the targets ``names`` (default: all) on screen."""
    scene = laid_out(project, "s")
    for target in scene.targets:
        if not names or any(name in target.names for name in names):
            scene.add(target.mobject)
    return scene


def link_of(scene: Any, beat: str = "s_b1", use: int = 0) -> Link:
    """What the first (``use``) action of ``beat`` draws, applied at once."""
    return apply_beat_actions(scene, beat)[use].action.made


# ----- config ---------------------------------------------------------------------------------------


def test_validate_checks_both_ends_and_the_options(make_project: Any) -> None:
    acts = [
        {"connect": "item1", "to": "item3", "label": "so", "keep": True, "style": "dashed", "both_ways": True, "route": "curved"},   # fine
        {"connect": "item1", "to": "*2", "until": "s_b2"},   # fine: one match
        {"connect": "item1"}, {"action": "connect", "to": "item1"}, {"connect": "item9", "to": "item1"}, {"connect": "item1", "to": "item9"},
        {"connect": "item*", "to": "item1"}, {"connect": "item1", "to": "item?"}, {"connect": ["item1", "item2"], "to": "item3"},
        {"connect": "item1", "to": "item1"}, {"connect": "item1", "to": "item2", "keep": True, "until": "s_b2"}, {"connect": "item1", "to": "item2", "route": "round"},
    ]
    found = [(p.location.removeprefix("scenes[0].beats[0].actions"), p.message) for p in project_problems(load(make_project, "bullets", ITEMS, acts, None))]
    assert [where for where, _ in found] == ["[2].to", "[3].target", "[4].target", "[5].to", "[6].target", "[7].to", "[8].target", "[9].to", "[10].keep", "[11].route"]
    messages = dict(found)
    assert "'item*' matches several targets (item1, " in messages["[6].target"]
    assert "both ends are 'item1'" in messages["[9].to"]


# ----- the way ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("b", "start", "end"), [
    (box(4, 0.2), (0.5 + END_GAP, 0.1), (3.5 - END_GAP, 0.1)),   # level, in what the two share
    (box(0.2, -3), (0.1, -0.5 - END_GAP), (0.1, -2.5 + END_GAP)),
    (box(3, 3), (0.5 + END_GAP / 2**0.5,) * 2, (2.5 - END_GAP / 2**0.5,) * 2),
])
def test_a_free_way_is_straight(b: Region, start: tuple[float, float], end: tuple[float, float]) -> None:
    points = path(box(0, 0), b)
    assert points[0][:2] == pytest.approx(start) and points[-1][:2] == pytest.approx(end)
    assert path_length(points) == pytest.approx(np.linalg.norm(points[-1] - points[0]))


def test_auto_goes_around_what_stands_between_and_straight_does_not() -> None:
    a, b, between = box(-3, 0), box(3, 0), box(0, 1.2, 1, 3.4)
    around = path(a, b, avoid=(between,))
    assert not runs_through(around, [between, a, b]) and path_length(around) > 5
    assert around[:, 1].min() < -0.5   # below: the box reaches higher up
    assert runs_through(path(a, b, "straight", (between,)), [between])
    assert np.ptp(path(a, b, "curved")[:, 1]) > 0.3   # to be seen
    assert ((around[:, 0] > FRAME.x0) & (around[:, 0] < FRAME.x1) & (around[:, 1] > FRAME.y0)).all()


def test_a_straight_arrow_turns_round_when_its_ends_change_places() -> None:
    left, right = box(-2, 0), box(2, 0)
    route = plan_link(left, right, "auto", (), FRAME, None)[0]
    assert np.allclose(route_points(right, left, route), route_points(left, right, route)[::-1])


@pytest.mark.parametrize("wanted", ["auto", "straight"])
@pytest.mark.parametrize("b", [box(0, -1), box(0.5, 0.5)])   # touching, overlapping
def test_ends_without_a_gap_are_joined_by_a_curve(b: Region, wanted: str) -> None:
    assert path_length(path(box(0, 0), b, wanted)) > 0.9


def test_a_head_points_straight_at_its_side() -> None:
    points = path(box(-3, 0), box(3, 0), avoid=(box(0, 0),))
    x, y = (points[-1] - points[-2])[:2]
    assert abs(x) < 1e-9 and abs(y) > 0.1


def test_a_label_sits_on_a_long_arrow_and_beside_a_crowded_one() -> None:
    line = path(box(-4, 0), box(4, 0))
    assert label_place((1.0, 0.4), line, [], FRAME).offset == (0.0, 0.0)
    crowded = [box(x, 0.35, 0.5, 0.4) for x in np.arange(-3, 3.1, 0.5)]
    place = label_place((1.0, 0.4), line, crowded, FRAME)
    assert place.offset[1] < -0.2 and not place.is_blocked
    assert label_place((1.0, 0.4), line, [FRAME], FRAME).is_blocked


def test_a_label_makes_a_short_arrow_take_the_longer_way() -> None:
    a, b = box(-1, 0, 1.2, 3), box(1, 0.5, 1.2, 4)
    assert path_length(path(a, b)) < 1
    route, place = plan_link(a, b, "auto", (), FRAME, (0.9, 0.4))
    assert route.kind == "curved" and place is not None and place.offset == (0.0, 0.0)


# ----- beside a column --------------------------------------------------------------------------------


def line_x(points: np.ndarray) -> float:
    """The x of the upright part of a side route."""
    return float(points[len(points) // 2][0])


def test_auto_goes_beside_a_column_unless_nothing_stands_between() -> None:
    top, middle, low = box(0, 2, 3, 0.5), box(0, 0, 5, 0.5), box(0, -2, 3, 0.5)
    assert plan_link(top, low, "auto", (), FRAME, None)[0].kind == "straight"
    route = plan_link(top, low, "auto", (middle,), FRAME, None)[0]
    points = route_points(top, low, route)
    assert route.kind == "side" and not runs_through(points, [middle, top, low]) and line_x(points) > 2.5
    assert points[0][1] == pytest.approx(2) and points[-1][1] == pytest.approx(-2)   # level, out of and into the same side
    assert points[0][0] == pytest.approx(1.5 + END_GAP) == pytest.approx(points[-1][0]) and points[-2][0] > points[-1][0]
    assert plan_link(top, low, "auto", (box(-1, 0, 0.5, 0.5),), FRAME, None)[0].kind == "side"   # a gap beside it is no clear way
    assert plan_link(top, low, "curved", (middle,), FRAME, None)[0].kind == "curved"
    assert plan_link(box(-3, 0), box(3, 0), "auto", (box(0, 0),), FRAME, None)[0].kind == "curved"   # in a row


def test_a_side_route_takes_the_side_with_room_and_the_shorter_way() -> None:
    top, low = box(0, 1, 3, 0.4), box(0, -1, 3, 0.4)
    assert line_x(path(top, low, "side", (box(2, 0, 0.2, 3),))) < -1.5   # something right of it
    assert line_x(path(top, low, "side", (box(0.5, 0, 4, 0.4),))) < -1.5   # a line between reaches further right
    wide = [box(0, y, 11.8, 0.4) for y in (1, -1)]
    points = path(*wide, "side", (box(0, 0, 11.8, 0.4),))   # as wide as the frame's safe area
    assert 5.9 < abs(line_x(points)) <= FRAME.x1 + SPILL + 0.27 and not runs_through(points, wide)


def test_a_second_side_arrow_has_its_own_line_further_out() -> None:
    rows = [box(-4, 2 - y, 3, 0.4) for y in range(5)]
    taken = [box(-6, 0, 0.6, 5)]   # no room on the left
    inner = path(rows[1], rows[2], "side", (*taken, rows[0], *rows[3:]))
    outer = path(rows[0], rows[4], "side", (*taken, *rows[1:4], *path_boxes(inner, 0.05)))
    assert line_x(outer) > line_x(inner) + 0.15 and not runs_through(outer, path_boxes(inner, 0.05))


def test_a_side_route_of_a_row_runs_above_or_below_it() -> None:
    bars = [box(x, h / 2 - 2, 1, h) for x, h in ((-3, 1), (0, 3), (3, 2))]
    points = path(bars[0], bars[2], "side", (bars[1], box(0, -2.4, 7, 0.4)))   # names below them
    assert not runs_through(points, bars) and points[:, 1].max() > 1 and points[-1][1] == pytest.approx(0 + END_GAP)
    apart = path(box(-3, -2), box(3, 2), "side")   # neither: around both
    assert not runs_through(apart, [box(-3, -2), box(3, 2)])


def test_a_side_label_stands_outside_the_line_else_where_it_is_free() -> None:
    top, low = box(0, 1, 3, 0.4), box(0, -1, 3, 0.4)
    route, place = plan_link(top, low, "side", (), FRAME, (1.0, 0.4))
    assert place is not None and place.offset[1] == 0 and place.offset[0] * route.sides[0][0] == pytest.approx(0.63)
    narrow = Region(-2.2, -3.5, 2.2, 3.5)
    route, place = plan_link(top, low, "side", (), narrow, (1.0, 0.4))
    assert place is not None and place.offset[0] * route.sides[0][0] <= 0 and not place.is_blocked   # on the line or inside
    between = tuple(box(0, y, 3, 0.3) for y in (0.5, 0, -0.5))
    route, place = plan_link(top, low, "side", between, narrow, (1.2, 0.3))
    assert place is not None and abs(place.offset[1]) > 0.3 and not place.is_blocked   # beyond a corner


def test_a_side_label_keeps_off_the_arms_of_the_bracket() -> None:
    top, middle, low = Region(-3, 0.745, 1.56, 1.03), Region(-3, -0.12, 1.75, 0.24), Region(-3, -0.935, 2.05, -0.646)   # rows of a table in 9:16
    size = (1.65, 0.51)
    route, place = plan_link(top, low, "side", (middle,), Region(-3.4, -6, 3.4, 6), size)
    points = route_points(top, low, route)
    assert place is not None and not place.is_blocked
    x, y = point_at(points, place.share)[:2] + place.offset
    arms = points[(np.abs(points[:, 1] - points[0][1]) < 1e-6) | (np.abs(points[:, 1] - points[-1][1]) < 1e-6)]
    assert len(arms) > 10 and not runs_through(arms, [box(x, y, size[0] + 0.2, size[1] + 0.2)])


# ----- on scenes ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("scene_type", "params", "first", "second"), [
    ("bar_chart", BARS, "bar1", "bar4"),
    ("table", {"header": ["Plan", "Price"], "rows": [["Free", "0"], ["Team", "12"], ["Business", "30"]]}, "row1", "row3"),
    ("timeline", {"events": [{"date": "1957", "title": "Sputnik"}, {"date": "1961", "title": "Gagarin"}, {"date": "1969", "title": "Apollo"}]}, "event1", "event3"),
    ("code", {"code": "a = 1\nprint(a)\nb = 2\nprint(b)"}, "line1", "line4"),
    ("bullets", ITEMS, "item1", "item3"),
])
def test_the_arrow_joins_both_areas_clear_of_every_text(make_project: Any, scene_type: str, params: dict[str, Any], first: str, second: str) -> None:
    scene = on_screen(load(make_project, scene_type, params, [{"connect": first, "to": second, "label": "so"}]))
    link = link_of(scene)
    a, b = (target_area(scene, scene.find_targets(name)[0]) for name in (first, second))
    assert (link.route.kind == "side") is (scene_type in ("table", "code", "bullets"))   # one column
    assert link.areas == (a, b) and not link.is_crossing and not link.label_blocked
    for point, area in ((link.points[0], a), (link.points[-1], b)):
        off = max(area.x0 - point[0], point[0] - area.x1, area.y0 - point[1], point[1] - area.y1)
        assert 0 < off <= END_GAP + 1e-6
    tip = callout_area(link.mark.tips[0])
    assert max(tip.width, tip.height) == pytest.approx(TIP_LENGTH, abs=0.03)
    scene.remove(link)
    plate = callout_area(link.tag).inset(0.01)
    for other in label_avoid(scene, FRAME, 1.0, [], None, piecewise=True):
        assert plate.x1 <= other.x0 or other.x1 <= plate.x0 or plate.y1 <= other.y0 or other.y1 <= plate.y0


LONG_BETWEEN = "token = read_key()\nx = 1\nresult = client.send(url, payload, timeout=30)\nuse(token)\nprint(result)"


@pytest.mark.parametrize(("scene_type", "params", "first", "second"), [
    ("code", {"code": LONG_BETWEEN}, "line1", "line4"),
    pytest.param("code", {"code": LONG_BETWEEN}, "line1", "line2", marks=pytest.mark.slow),
    ("table", {"header": ["Plan", "Price"], "rows": [["Free", "0"], ["Team", "12"], ["Business", "30"]]}, "row1", "row3"),
])
def test_auto_joins_two_rows_of_a_vertical_frame_beside_them(
    make_project: Any, scene_type: str, params: dict[str, Any], first: str, second: str,
) -> None:
    with tiny_frame((90, 160)):
        scene = on_screen(load(make_project, scene_type, params, [{"connect": first, "to": second, "label": "so", "both_ways": True, "style": "dashed"}]))
        link = link_of(scene)
        assert link.route.kind == "side" and not (link.is_crossing or link.is_cramped or link.label_blocked)
        assert len(link.mark.tips) == 2 and len(link.mark.line.get_subpaths()) > 3


def test_a_side_route_joins_a_wrapped_text_at_a_row_that_reaches_its_side(make_project: Any) -> None:
    with tiny_frame((90, 160)):
        scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item2", "to": "item3", "route": "side"}]))
        link = link_of(scene)
        rows = text_rows(scene, scene.find_targets("item2")[0])
        assert len(rows) > 1
        side = link.route.sides[0][0]
        reaching = [row for row in rows if abs((row.x1 if side > 0 else row.x0) + side * END_GAP - link.points[0][0]) < 0.1]
        assert reaching and link.points[0][1] == pytest.approx(reaching[0].center[1], abs=0.01)


def test_without_room_beside_the_targets_a_warning_names_the_curve(make_project: Any, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item3", "route": "side"}]))
    a = target_area(scene, scene.find_targets("item2")[0])
    monkeypatch.setattr("vidgen.scenes.connect_action.label_bounds", lambda *_: Region(a.x0, -3, a.x1 - 1, 3))
    with caplog.at_level(logging.WARNING, logger="vidgen.actions"):
        link = link_of(scene)
    assert link.is_cramped and "no room for the arrow beside its targets; try route: curved" in caplog.text


def test_a_side_arrow_follows_a_scrolling_listing_and_hides_with_a_line_that_leaves(make_project: Any) -> None:
    params = {"code": "\n".join(f"x{n} = {n}" for n in range(1, 13)), "visible": 5, "steps": ["1-5", "3-7", "8-12"]}
    acts = [{"connect": "line3", "to": "line5", "route": "side", "label": "so", "keep": True}]
    with tiny_frame():
        scene = laid_out(load(make_project, "code_walkthrough", params, acts), "s")
        scene._apply_now(scene._go(scene._views[0]))
        link = link_of(scene)
        points = link.points.copy()
        for view, shown in ((1, True), (2, False)):
            scene._apply_now(scene._go(scene._views[view]))
            link.update(0.1)
            assert (link.share > 0.5) is shown
            if shown:
                up = link.points[0] - points[0]
                assert up[1] > 0.5 and np.allclose(link.points, points + up)


def test_a_hidden_end_comes_in_first(make_project: Any) -> None:
    scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item3"}]), "item1")
    link = link_of(scene)
    assert scene.is_shown("item3") and not scene.is_shown("item2") and link in scene.mobjects


def test_the_way_is_clear_of_parts_that_come_later(make_project: Any) -> None:
    params = {"nodes": [{"id": n, "label": n} for n in "abcd"], "edges": [{"from": x, "to": y} for x, y in ("ab", "bc", "cd")]}
    scene = on_screen(load(make_project, "flowchart", params, [{"connect": "node:a", "to": "node:d", "label": "so"}]), "node:a", "node:d")
    link = link_of(scene)
    later = [callout_area(scene.find_targets(f"node:{n}")[0].mobject) for n in "bc"]
    assert not scene.is_shown("node:b") and not runs_through(link.points, later) and not link.is_crossing


def test_two_lines_that_no_window_shows_together_get_a_warning(make_project: Any, caplog: pytest.LogCaptureFixture) -> None:
    params = {"code": "\n".join(f"x{n} = {n}" for n in range(1, 21)), "visible": 5, "steps": ["1", "20"]}
    scene = on_screen(load(make_project, "code_walkthrough", params, [{"connect": "line1", "to": "line20"}]), "title")
    scene.add(scene.find_targets("line1")[0].mobject)
    use = scene._actions.uses[0]
    with caplog.at_level(logging.WARNING, logger="vidgen.actions"):
        assert use.action.apply(scene, [scene.find_targets(name)[0] for name in ("line1", "line20")]) == []
    assert "it and 'line20' are not on screen together" in caplog.text


def test_two_names_of_one_target_are_refused(make_project: Any) -> None:
    scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item:Naps help"}]))
    with pytest.raises(VidgenError, match="'item:Naps help' is the same target"):
        apply_beat_actions(scene, "s_b1")


def test_an_end_that_has_left_draws_nothing(make_project: Any, caplog: pytest.LogCaptureFixture) -> None:
    for gone in ("item1", "item3"):
        caplog.clear()
        scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item3"}]))
        scene._actions.record_shown()
        scene.remove(*scene.find_targets(gone)[0].mobject.get_family())
        with caplog.at_level(logging.WARNING, logger="vidgen.actions"):
            (use,) = apply_beat_actions(scene, "s_b1")
        assert not hasattr(use.action, "made") and not scene.is_shown(gone)
        assert f"{gone} left the screen earlier" in caplog.text
        apply_beat_actions(scene, "s_b1", undo=True)   # nothing to undo


def test_the_arrow_follows_both_ends_and_fades_with_either(make_project: Any) -> None:
    scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item3", "label": "so"}]))
    link = link_of(scene)
    first, second = (scene.find_targets(name)[0].mobject for name in ("item1", "item3"))
    route, points, label = link.route, link.points.copy(), link.tag.get_center()
    link.update(0.1)
    assert np.array_equal(link.points, points)
    first.shift(UP)
    second.shift(UP)
    link.update(0.1)
    assert np.allclose(link.points, points + UP) and np.allclose(link.tag.get_center(), label + UP)
    second.shift(0.5 * RIGHT)
    link.update(0.1)
    assert link.route is route and np.allclose(link.points[0], points[0] + UP) and np.allclose(link.points[-1], points[-1] + UP + 0.5 * RIGHT)
    first.set_opacity(0.4)
    link.update(0.1)
    looks = link.mark.line.get_stroke_opacity(), link.mark.tips[0].get_fill_opacity(), link.tag.plate.get_fill_opacity()
    assert looks == pytest.approx((0.4, 0.4, 0.4))
    scene.remove(second)
    link.update(0.1)
    assert link.mark.line.get_stroke_opacity() == link.tag.plate.get_fill_opacity() == 0


@pytest.mark.parametrize("style", ["solid", "dashed"])
def test_the_arrow_draws_itself_and_its_dashes_stand_still(make_project: Any, style: str) -> None:
    link = link_of(on_screen(load(make_project, "bar_chart", BARS, [{"connect": "bar1", "to": "bar4", "style": style, "both_ways": True}])))
    assert len(link.mark.tips) == 2
    full = link.mark.line.points.copy()
    link.progress = 0.5
    link.redraw()
    half = link.mark.line.points
    assert 0 < len(half) < len(full)
    if style == "dashed":
        assert len(link.mark.line.get_subpaths()) > 5 and np.allclose(half, full[: len(half)])
    link.progress = 0.0
    link.redraw()
    assert not link.mark.line.has_points() and not link.mark.tips[0].has_points()


@pytest.mark.parametrize(("options", "until"), [({}, "s_b2"), ({"until": "s_b3"}, "s_b3"), ({"keep": True}, None)])
def test_it_goes_at_the_next_beat_unless_told_otherwise(make_project: Any, options: dict[str, Any], until: str | None) -> None:
    scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item3", **options}], None, None))
    link = link_of(scene)
    assert scene._actions.uses[0].until == until and link in scene.mobjects
    apply_beat_actions(scene, "s_b1", undo=True)
    assert link not in scene.mobjects


def test_two_arrows_of_one_moment_keep_apart(make_project: Any) -> None:
    acts = [{"connect": "bar1", "to": "bar4", "label": "+78%"}, {"connect": "bar1", "to": "bar4", "label": "again"}]
    scene = on_screen(load(make_project, "bar_chart", BARS, acts))
    one, two = (use.action.made for use in apply_beat_actions(scene, "s_b1"))
    a, b = callout_area(one.tag), callout_area(two.tag)
    assert a.x1 < b.x0 or b.x1 < a.x0 or a.y1 < b.y0 or b.y1 < a.y0


# ----- lint -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("options", "hidden_until"), [({"label": "MYTH"}, 1.0), ({}, None)])
def test_only_a_label_counts_as_shown_by_the_action(make_project: Any, options: dict[str, Any], hidden_until: float | None) -> None:
    config = minimal_config()
    config["scenes"][0]["beats"] = [{"text": "That is a myth.", "actions": [{"connect": "title", "to": "subtitle", "at": 0.4, **options}]}]
    activity = {"fps": 10, "beats": [{"id": "intro_b1", "start": 0.0, "end": 2.5}]}
    frames = [{"beat": "intro_b1", "time": 2.8, "objects": [text("m", [0, 0, 9, 9], "Myth")]}]
    picture = narration_picture(Project.load(make_project(config)), {"frames": frames}, activity, max_words=4)
    assert picture.labels[0].hidden_until == hidden_until


def test_the_arrow_is_one_connector_that_covers_no_text(make_project: Any, tmp_path: Path) -> None:
    scene = on_screen(load(make_project, "bullets", ITEMS, [{"connect": "item1", "to": "item3", "label": "so"}]))
    link_of(scene)
    objects = LayoutRecorder().objects(scene, np.zeros((90, 160, 4), dtype=np.uint8))
    assert [o["class"] for o in objects if o["kind"] == "connector"] == ["Connector"]
    assert [o["text"] for o in objects if o.get("text") == "so"] == ["so"]
    size = (400, 200)
    label = text("t", [100, 80, 300, 120], "Label", order=3)
    still = still_png(tmp_path / "a.png", size, [([100, 80, 300, 120], "#E8EAED"), ([90, 97, 310, 103], "#FF0000")])
    assert not check("covered_text", [label, shape("s", [90, 97, 310, 103], kind="connector", order=9)], size=size, still=still)


# ----- render ---------------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_an_arrow_renders_and_goes_at_the_next_beat(tmp_path: Path) -> None:
    acts = [
        [{"connect": "bar1", "to": "bar3", "label": "+19%", "at": 0.5}, {"connect": "bar2", "to": "bar4", "keep": True, "style": "dashed", "at": 0.5}],
        [{"dim": "bar4"}],
    ]
    scene = render(load(writer(tmp_path), "bar_chart", BARS, *acts), "s", tmp_path / "media")
    gone, kept = (use.action.made for use in scene._actions.uses[:2])
    assert not scene.on_screen_parts(gone) and kept in scene.mobjects
    assert kept.progress == 1 and kept.share == pytest.approx(0.45, abs=0.02)   # dimmed with its second end
