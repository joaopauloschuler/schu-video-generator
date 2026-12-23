"""Reference lines on ``bar_chart`` and ``line_chart`` (``reference_lines``): params and checks, target names, label
stacking, and tiny renders in 16:9 and 9:16, with changes and on a word."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from vidgen.cli import check_project
from vidgen.project import Project
from vidgen.scenes.reference_lines import stacked
from vidgen.theme import Theme

TARGET = {"value": 50, "label": "target"}
AVERAGE = {"value": 49, "label": "average"}
BARS = {"labels": ["a", "b"], "values": [47, 46], "unit": "%"}
LINES = {"x": [1, 2, 3], "series": {"unit": [20, 30, 50], "all": [10, 14, 30]}, "unit": "%"}
SIZES = [((160, 90), {}), ((90, 160), {"format": {"width": 1080, "height": 1920}})]


def params(**raw: Any) -> Any:
    return cls_of("bar_chart").validate_params({**BARS, **raw}, Theme())


def line_params(**raw: Any) -> Any:
    return cls_of("line_chart").validate_params({**LINES, **raw}, Theme())


def load(make_project, raw: dict[str, Any], beats: list[dict[str, Any]], kind: str = "bar_chart", **overrides: Any) -> Project:
    scene = {"id": "c", "type": kind, "params": {**(BARS if kind == "bar_chart" else LINES), **raw}, "beats": beats}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}, **overrides)))


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


@pytest.mark.parametrize(
    ("lines", "message"),
    [([{"value": i, "label": str(i)} for i in range(4)], "at most 3 items"),
     ([TARGET, {"value": 3, "label": "target"}], "the label 'target' is used twice"),
     ([{"value": 3, "label": ""}], "at least 1 character")],
)
def test_reference_line_checks(lines: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(reference_lines=lines)


def test_target_names_come_before_the_changes() -> None:
    names = cls_of("bar_chart").target_names
    bars = ["bar1", "bar:a", "bar2", "bar:b"]
    assert names(params(changes=[[1, 2]])) == [*bars, "change1"]
    lines = ["line1", "line:target", "line2", "line:average"]
    assert names(params(changes=[[1, 2]], reference_lines=[TARGET, AVERAGE])) == [*bars, *lines, "change1"]


def test_a_line_chart_names_its_lines_before_the_changes() -> None:
    names = cls_of("line_chart").target_names
    plain = names(line_params(changes=[{"unit": [1, 2, 3]}]))
    assert not any(n.startswith("line") for n in plain)
    assert names(line_params(changes=[{"unit": [1, 2, 3]}], reference_lines=[TARGET])) == [*plain[:-1], "line1", "line:target", "change1"]


def test_a_line_outside_a_fixed_y_axis_is_refused() -> None:
    assert line_params(reference_lines=[TARGET, {"value": 5, "label": "floor"}], y_min=5, y_max=50)
    with pytest.raises(ValidationError, match=r"reference_lines\[0\]: 50 is above y_max \(40\); raise y_max or leave it out"):
        line_params(series={"unit": [20, 30, 40]}, reference_lines=[TARGET], y_max=40)
    with pytest.raises(ValidationError, match=r"reference_lines\[0\]: 50 is below y_min \(60\); lower y_min or leave it out"):
        line_params(series={"unit": [60, 70, 80]}, reference_lines=[TARGET], y_min=60)


def test_branching_takes_reference_lines() -> None:
    p = cls_of("branching").validate_params({"particle": "H", "reference_lines": [{"value": 1, "label": "1 in 100"}]}, Theme())
    assert "line:1 in 100" in cls_of("branching").target_names(p)


def test_a_mistyped_line_target_is_refused_with_a_suggestion(make_project) -> None:
    def problems(target: str) -> list[str]:
        beats = [{"text": "one two", "actions": [{"reveal": target}]}]
        return [m for m in check_project(load(make_project, {"reference_lines": [TARGET]}, beats)) if target in m]

    assert problems("line:target") == []
    assert any("did you mean 'line:target'" in m for m in problems("line:targt"))


def test_stacked_moves_only_what_is_too_close() -> None:
    assert stacked([1.0, 1.2, 3.0], 0.5, 0, 4) == pytest.approx([1.0, 1.5, 3.0])
    assert stacked([3.9, 4.0], 0.5, 0, 4) == pytest.approx([3.5, 4.0])   # pushed down from the top
    assert stacked([1, 1, 1], 5, 0, 4) == pytest.approx([0, 2, 4])       # too many: a smaller gap
    assert stacked([1, 1, 1], [0.5, 1], 0, 4) == pytest.approx([1, 1.5, 2.5])   # one gap per pair


def box(mob: Any) -> tuple[float, float, float, float]:
    return (*mob.get_corner([-1, -1, 0])[:2], *mob.get_corner([1, 1, 0])[:2])


def overlap(a: Any, b: Any) -> bool:
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = box(a), box(b)
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize("horizontal", [False, True])
@pytest.mark.parametrize("change", [[40, 30], [70, 49.8]])   # the line above every bar; between them
def test_lines_stand_at_their_value_through_a_change(change: list[float], horizontal: bool, make_project, media: Path) -> None:
    axis = 0 if horizontal else 1
    raw = {"changes": [change], "horizontal": horizontal, "reference_lines": [TARGET, AVERAGE]}
    for size, fmt in SIZES:
        project = load(make_project, raw, [{"text": "the old numbers"}, {"text": "the new numbers"}], **fmt)
        scene = render(project, "c", media, size=size)
        rect = scene._rects[0]
        start, end = box(rect)[axis], box(rect)[axis + 2]
        labels = []
        for name, value in (("line:target", 50), ("line:average", 49)):
            dashes, label = scene.find_targets(name)[0].mobject
            assert dashes.get_center()[axis] == pytest.approx(start + (end - start) * value / change[0], abs=1e-3)
            assert scene.is_shown(name)
            labels.append(label)
        assert not overlap(*labels)
        assert not any(overlap(label, value) for label in labels for value in scene._labels)
        for mob in scene.mobjects:
            assert safe_area_of(size).contains(mob, tolerance=0.02), type(mob).__name__


@pytest.mark.slow
@pytest.mark.render
def test_a_line_revealed_on_a_word_enters_once(make_project, media: Path) -> None:
    beats = [{"text": "these are the bars of the chart"},
             {"text": "we look at them and only now the target appears", "actions": [{"reveal": "line:target", "at": "@target"}]}]
    scene = render(load(make_project, {"reference_lines": [TARGET]}, beats), "c", media)
    second = next(t for t in scene.beat_log if t.beat_id == "c_b2")
    axis, *entered = [p for p in scene.play_log for a in p.animations if "Create" in a]
    assert axis.beat == "c_b1"
    assert len(entered) == 1 and entered[0].start > second.start + 0.5 * (second.end - second.start)
    assert scene.is_shown("line:target")


@pytest.mark.slow
@pytest.mark.render
def test_line_chart_lines_follow_a_rescale(make_project, media: Path) -> None:
    lines = [TARGET, {"value": 56, "label": "best result last year"}]
    raw = {"changes": [{"unit": [2, 3, 5], "end to end tests": [1, 2, 4]}], "reveal": "all", "title": "Coverage", "reference_lines": lines, "y_min": 0}
    raw["series"] = {"unit": [120, 130, 150], "end to end tests": [10, 14, 50]}   # one ends at the target
    for size, fmt in SIZES:
        project = load(make_project, raw, [{"text": "the old numbers"}, {"text": "the new numbers"}], kind="line_chart", **fmt)
        scene = render(project, "c", media, size=size)
        before, after = scene._state_axes
        assert after is not before and after.y.hi >= 56   # though the series end at 5
        labels = list(scene._notes)
        for name, value in (("line:target", 50), ("line:best result last year", 56)):
            dashes, label = scene.find_targets(name)[0].mobject
            assert dashes.get_y() == pytest.approx(after.y_pos(value), abs=1e-3)
            assert scene.is_shown(name)
            labels.append(label)
        title = scene.find_targets("title")[0].mobject
        header = next(m for m in scene.mobjects if title in m.submobjects)   # the title, and in 9:16 the legend
        assert len(header) == (1 if size[0] > size[1] else 2)
        assert not any(overlap(label, part) for label in labels for part in header)
        for spots in (scene._spots[0] + scene._reference_spots[0], scene._spots[1] + scene._reference_spots[1]):
            ordered = sorted(zip((s[1] for s in spots), (m.height for m in labels)))
            assert all(y1 - y0 > (h0 + h1) / 2 for (y0, h0), (y1, h1) in zip(ordered, ordered[1:]))
        for mob in scene.mobjects:
            assert safe_area_of(size).contains(mob, tolerance=0.02), type(mob).__name__


@pytest.mark.slow
@pytest.mark.render
def test_a_line_revealed_after_a_change_enters_on_the_new_axis(make_project, media: Path) -> None:
    beats = [{"text": "these are the lines and now they fall", "actions": [{"reveal": "change1", "at": "@fall"}]},
             {"text": "we look at them and only now the target appears", "actions": [{"reveal": "line:target", "at": "@target"}]}]
    raw = {"series": {"unit": [120, 130, 150]}, "changes": [[2, 3, 5]], "reference_lines": [TARGET]}
    scene = render(load(make_project, raw, beats, kind="line_chart"), "c", media)
    second = next(t for t in scene.beat_log if t.beat_id == "c_b2")
    dashes, _ = scene.find_targets("line:target")[0].mobject
    before, after = scene._state_axes
    assert after is not before and dashes.get_y() == pytest.approx(after.y_pos(50), abs=1e-3)
    entered = [p for p in scene.play_log if "Create" in p.animations]   # the series is drawn in a group
    assert len(entered) == 1 and entered[0].start > second.start + 0.5 * (second.end - second.start)
