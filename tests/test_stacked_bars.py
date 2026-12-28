"""Stacked bars (``stack`` on ``bar_chart``): checks, target names and steps, the segments, their labels
and the totals in 16:9 and 9:16, and the reveal of a rendered scene."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_grouped_bars import SIZES, built, load
from vidgen.lint.color import contrast_ratio, hex_rgb
from vidgen.project import Project
from vidgen.theme import Theme

COAL = {"name": "Coal", "values": [40, 30]}
GAS = {"name": "Gas", "values": [20, 0.4]}
SUN = {"name": "Sun", "values": [20, 49.6]}
STACK = {"labels": ["x", "y"], "series": [COAL, GAS, SUN], "stack": True}


def params(**raw: Any) -> Any:
    return cls_of("bar_chart").validate_params({**STACK, **raw}, Theme())


def segments(scene: Any, label: str) -> list[Any]:
    """The rectangles stacked at ``label``, in the order of the series."""
    return [scene.find_targets(f"bar:{name}@{label}")[0].mobject[0] for name in ("Coal", "Gas", "Sun")]


def texts(scene: Any) -> dict[str, str]:
    """The value label of every segment that has one."""
    return {t.name: t.mobject[1].original_text for t in scene.targets if t.name.startswith("bar:") and len(t.mobject) > 1}


def totals(scene: Any) -> list[Any]:
    """The labels of the totals, which belong to no target: read from what grows a series."""
    return list(scene.find_targets("series1")[0].entrance.func.__self__.total_labels or [])


@pytest.mark.parametrize(
    ("raw", "message"),
    [({"series": [], "values": [1, 2]}, r"stack: needs series \(series: \[\{name, values\}\]\)"),
     ({"series": [], "stack": "percent"}, "stack: needs series"),
     ({"series": [COAL, {"name": "Gas", "values": [1, -2]}]}, "stack: series 'Gas' has the negative value -2 at 'y'"),
     ({"baseline": 10}, "baseline: not with stack"),
     ({"stack": "percent", "unit": " TWh"}, "unit: not with stack: percent.* drop unit: ' TWh'"),
     ({"stack": "percent", "value_format": "{:.0%}"}, "value_format: .* has a %"),
     ({"stack": "percent", "series": [{"name": n, "values": [1, 0]} for n in "AB"]}, "every series is 0 at 'y'"),
     ({"labels": list("abcdefghijklm"), "series": [{"name": n, "values": [1] * 13} for n in "AB"]}, "stack: 13 labels, at most 12"),
     ({"series": [COAL, {"name": "Gas", "values": [1]}]}, r"series\[1\] 'Gas' has 1 values but there are 2 labels"),
     ({"changes": [[1, 2]]}, "changes: not with series"),
     ({"stack": "share"}, "stack")],
)
def test_checks(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(**raw)


def test_what_stacks_allow() -> None:
    twelve = {"labels": list("abcdefghijkl"), "series": [{"name": n, "values": [1] * 12} for n in "ABCD"]}
    assert len(params(**twelve).all_values()) == 48
    assert params(series=[{"name": n, "values": [1, 0]} for n in "AB"]).stack is True   # a total of 0


def test_target_names_and_steps_are_those_of_grouped_bars() -> None:
    cls = cls_of("bar_chart")
    for stack in (True, "percent"):
        grouped, stacked = (params(stack=s, title="T", reveal="per_beat", highlight="Gas") for s in (False, stack))
        assert cls.target_names(stacked) == cls.target_names(grouped)
        assert cls.reveal_steps(stacked) == cls.reveal_steps(grouped)


def test_branching_refuses_stack() -> None:
    with pytest.raises(ValidationError, match="branching takes its stack from the particle"):
        cls_of("branching").validate_params({"particle": "H", "stack": True}, Theme())


@pytest.mark.parametrize("horizontal", [None, pytest.param(True, marks=pytest.mark.slow)])
@pytest.mark.parametrize("stack", [True, "percent"])
def test_segments_stand_on_each_other_as_long_as_their_values(make_project, stack: Any, horizontal: bool | None) -> None:
    axis, low, high = (0, "get_left", "get_right") if horizontal else (1, "get_bottom", "get_top")
    for size, fmt in SIZES:
        scene = built(load(make_project, {**STACK, "stack": stack, "horizontal": horizontal, "title": "T"}, **fmt), size)
        lengths, tops = [], []
        for i, label in enumerate("xy"):
            rects = segments(scene, label)
            ends = [(float(getattr(r, low)()[axis]), float(getattr(r, high)()[axis])) for r in rects]
            assert all(below[1] == pytest.approx(above[0], abs=2e-3) for below, above in zip(ends, ends[1:]))
            values = [s["values"][i] for s in STACK["series"]]
            whole = sum(values) if stack == "percent" else 1
            lengths += [(hi - lo) / (v / whole) for (lo, hi), v in zip(ends, values)]
            tops.append(ends[-1][1])
        assert lengths == pytest.approx([lengths[0]] * 6, rel=0.02)   # one scale
        assert tops[0] == pytest.approx(tops[1], abs=2e-3)   # both add up to 80
        area = safe_area_of(size)
        assert all(area.contains(part, tolerance=0.02) for t in scene.targets for part in (t.mobject, t.outline) if part is not None)


def test_labels_are_values_with_the_unit_or_shares(make_project) -> None:
    scene = built(load(make_project, {**STACK, "unit": " t"}))
    assert texts(scene) == {"bar:Coal@x": "40.0 t", "bar:Gas@x": "20.0 t", "bar:Sun@x": "20.0 t", "bar:Coal@y": "30.0 t", "bar:Sun@y": "49.6 t"}
    assert [m.original_text for m in totals(scene)] == ["80.0 t", "80.0 t"]
    percent = built(load(make_project, {**STACK, "stack": "percent"}))
    assert texts(percent) == {"bar:Coal@x": "50.0%", "bar:Gas@x": "25.0%", "bar:Sun@x": "25.0%", "bar:Coal@y": "37.5%", "bar:Sun@y": "62.0%"}
    assert totals(percent) == []


def test_totals_have_no_float_noise_and_stay_in_the_frame(make_project) -> None:
    tenths = {"labels": ["x", "y"], "stack": True, "series": [{"name": "A", "values": [0.1, 0]}, {"name": "B", "values": [0.2, 0]}]}
    for size, fmt in SIZES:
        labels = totals(built(load(make_project, tenths, **fmt), size))
        assert [m.original_text for m in labels] == ["0.3", "0.0"]
        assert all(safe_area_of(size).contains(m, tolerance=0.02) for m in labels)


def test_tiny_values_have_their_totals_and_shares(make_project) -> None:
    tiny = {"labels": ["x", "y"], "series": [{"name": "A", "values": [1e-12, 3e-12]}, {"name": "B", "values": [3e-12, 3e-12]}]}
    assert [m.original_text for m in totals(built(load(make_project, {**tiny, "stack": True})))] == ["4 × 10⁻¹²", "6 × 10⁻¹²"]
    assert texts(built(load(make_project, {**tiny, "stack": "percent"})))["bar:A@x"] == "25%"


def test_a_share_just_under_all_is_not_written_as_100_percent(make_project) -> None:
    nearly = [{"name": "A", "values": [9997, 1]}, {"name": "B", "values": [3, 1]}]
    assert texts(built(load(make_project, {**STACK, "series": nearly, "stack": "percent"})))["bar:A@x"] == "99.97%"


def test_a_thin_segment_is_not_hidden_by_its_seam(make_project) -> None:
    thin = [{"name": "A", "values": [1, 400]}, {"name": "B", "values": [1, 400]}]
    scene = built(load(make_project, {**STACK, "series": thin}))
    for name in ("A", "B"):
        rect = scene.find_targets(f"bar:{name}@x")[0].mobject[0]
        assert 0 < rect.get_stroke_width() / 100 < 0.5 * rect.height


def test_labels_read_on_their_segment_and_a_box_stays_on_it(make_project) -> None:
    scene = built(load(make_project, STACK))
    for target in scene.targets:
        if not target.name.startswith("bar:"):
            continue
        rect, *label = target.mobject
        for text in label:
            assert text.width <= 0.9 * rect.width + 1e-6 and text.height <= 0.8 * rect.height + 1e-6
            assert contrast_ratio(hex_rgb(text.get_color().to_hex()), hex_rgb(rect.get_fill_color().to_hex())) > 4.5
        if rect.height > 0.3:
            assert target.outline.height + 2 * 0.12 < rect.height and target.outline.width + 2 * 0.12 < rect.width


@pytest.mark.slow
def test_bars_lie_down_when_that_leaves_more_labels(make_project) -> None:
    wide = {"labels": list("abcdefgh"), "stack": True, "series": [{"name": n, "values": [123456 + i for i in range(8)]} for n in "AB"]}
    for stack in (True, "percent"):
        scene = built(load(make_project, {**wide, "stack": stack, "value_format": "{:,.4f}"}))
        rects = [t.mobject for t in scene.targets if t.name.startswith("bar:A@")]
        assert len({round(float(r[0].get_left()[0]), 3) for r in rects}) == 1 and all(len(r) == 2 for r in rects)


@pytest.mark.slow
@pytest.mark.render
def test_series_stack_beat_by_beat_then_the_totals_and_the_others_dim(make_project, tmp_path: Path) -> None:
    raw = {**STACK, "title": "T", "reveal": "per_beat", "highlight": "Gas"}   # Gas@y has no label
    scene = render(load(make_project, raw, beats=4), "c", tmp_path)
    grown = [(p.start, " ".join(p.animations)) for p in scene.play_log if any("ReplacementTransform" in a for a in p.animations)]
    assert [start for start, _ in grown] == pytest.approx([t.start for t in scene.beat_log][:3], abs=0.05)
    assert [names.startswith("LaggedStart(LaggedStart(") and names.endswith("FadeIn)") for _, names in grown] == [False, False, True]   # the totals
    opacity = {name: scene.find_targets(f"bar:{name}@x")[0].mobject[0].get_fill_opacity() for name in ("Coal", "Gas", "Sun")}
    assert opacity == pytest.approx({"Coal": 0.368, "Gas": 0.92, "Sun": 0.368}, abs=0.01)
    shown = [m for m in scene.get_mobject_family_members() if getattr(m, "original_text", None) == "80.0"]
    assert len(shown) == 2 and all(m.get_fill_opacity() == pytest.approx(1) for m in shown)


@pytest.mark.slow
@pytest.mark.render
def test_reveal_all_and_a_segment_revealed_early(make_project, tmp_path: Path) -> None:
    early = [{"text": "one two three four", "actions": [{"reveal": "bar:Sun@x", "at": "@four"}]}, {"text": "five six"}, {"text": "seven"}]
    path = make_project(minimal_config(scenes=[{"id": "c", "type": "bar_chart", "params": {**STACK, "reveal": "per_beat"}, "beats": early}]))
    scene = render(Project.load(path), "c", tmp_path)
    assert all(scene.is_shown(t) for t in scene.targets)
    scene = render(load(make_project, STACK, beats=1), "c", tmp_path)
    assert all(scene.is_shown(t) for t in scene.targets)
