"""Grouped bars (``series`` on ``bar_chart``): checks, target names, steps, colours, the baseline lint
rule, a translated series name, and the layout and steps in 16:9 and 9:16."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from manim import tempconfig
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import laid_out, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_reference_lines import overlap
from test_translation import translated_project
from vidgen.cli import check_project
from vidgen.config import LintRules
from vidgen.lint.plot_rule import plot_issues
from vidgen.project import Project
from vidgen.render.worker import frame_size
from vidgen.theme import Theme

A = {"name": "A", "values": [1, 2]}
B = {"name": "B", "values": [3, -4]}
SIZES = [((160, 90), {}), ((90, 160), {"format": {"width": 1080, "height": 1920}})]


def params(**raw: Any) -> Any:
    return cls_of("bar_chart").validate_params({"labels": ["x", "y"], "series": [A, B], **raw}, Theme())


def load(make_project, raw: dict[str, Any], beats: int = 3, **overrides: Any) -> Project:
    scene = {"id": "c", "type": "bar_chart", "params": {"labels": ["x", "y"], "series": [A, B], **raw}, "beats": [{"text": "one two"}] * beats}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}, **overrides)))


def built(project: Project, size: tuple[int, int] = (160, 90)) -> Any:
    width, height = frame_size(*size)
    with tempconfig({"pixel_width": size[0], "pixel_height": size[1], "frame_width": width, "frame_height": height}):
        return laid_out(project, "c")


@pytest.mark.parametrize(
    ("raw", "message"),
    [({"series": []}, r"values: give one value per label \(or series: for grouped bars\)"),
     ({"values": [1, 2]}, r"values: goes in each entry of series \(series: \[\{name, values\}\]\)"),
     ({"series": [A]}, r"series: give 2 to 4 \(one series: use values\), not 1"),
     ({"series": [{"name": n, "values": [1, 2]} for n in "ABCDE"]}, "series: give 2 to 4"),
     ({"series": [A, {"name": "B", "values": [1, 2, 3]}]}, r"series\[1\] 'B' has 3 values but there are 2 labels"),
     ({"series": [A, A]}, r"series\[0\] and series\[1\] are both named 'A'"),
     ({"series": [{**A, "color": "accent"}, {**B, "color": "accent"}]}, "series 'A' and 'B' have the same color 'accent'"),
     ({"labels": ["x", "x"]}, "labels: 'x' is used twice"),
     ({"changes": [[1, 2]]}, "changes: not with series; .* another series"),
     ({"sort": True}, "sort: not with series; write the labels"),
     ({"reference_lines": [{"value": 1, "label": "goal"}]}, "reference_lines: not with series; .* caption"),
     ({"colors": "palette"}, "colors: not with series; set color: on each entry of series"),
     ({"highlight": 1}, "highlight: 1 is not a series; give the name of one: A, B"),
     ({"highlight": "x"}, "highlight: 'x' is not a series; give the name of one: A, B"),
     ({"labels": list("abcdefg"), "series": [{"name": n, "values": [1] * 7} for n in "ABCD"]}, r"4 series x 7 labels are 28 bars, at most 24 \(use a line_chart or a table\)")],
)
def test_checks(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(**raw)


def test_a_series_named_by_a_number_is_highlighted_by_it() -> None:
    assert params(series=[{**A, "name": "2023"}, {**B, "name": "2024"}], highlight=2024).highlight_index() == 1


def test_target_names_and_the_steps() -> None:
    cls = cls_of("bar_chart")
    assert cls.target_names(params(title="T")) == ["title", "series1", "series:A", "bar:A@x", "bar:A@y", "series2", "series:B", "bar:B@x", "bar:B@y"]

    def steps(**raw: Any) -> list[tuple[Any, ...]]:
        return [(s.focus, s.result, s.closing) for s in cls.reveal_steps(params(**raw))]

    assert steps() == [("series2", None, False)]
    assert steps(reveal="per_beat", highlight="A") == [("series1", None, False), ("series2", None, False), ("series1", None, True)]


def test_value_labels_share_one_format() -> None:
    p = params(series=[A, {"name": "B", "values": [0.25, 1]}])
    assert [p.label_format().format(v) for v in p.all_values()] == ["1.00", "2.00", "0.25", "1.00"]


def test_branching_makes_its_own_bars() -> None:
    branching = cls_of("branching")
    with pytest.raises(ValidationError, match="branching takes its series from the particle"):
        branching.validate_params({"particle": "H", "series": [A, B]}, Theme())
    assert not any("series" in pattern or "@" in pattern for pattern in branching.target_patterns)
    with pytest.raises(ValidationError, match="Extra inputs"):
        cls_of("branching_pie").validate_params({"particle": "H", "series": [A, B]}, Theme())


def test_the_baseline_rule_reads_every_series(make_project) -> None:
    def codes(**raw: Any) -> list[str]:
        project = load(make_project, raw)
        return [issue.rule for issue in plot_issues(project, "c", LintRules())]

    high = [{"name": "A", "values": [92, 94]}, {"name": "B", "values": [95, 97]}]
    assert codes(series=high, baseline=90) == ["plot_truncated"]
    assert codes(series=high) == []
    assert codes(series=[high[0], {"name": "B", "values": [85, 97]}], baseline=90) == []


def test_targets_and_the_highlight_follow_a_translated_name(make_project) -> None:
    scene = {"id": "c", "type": "bar_chart", "params": {"labels": ["x", "y"], "series": [{**A, "name": "before"}, B], "highlight": "before"},
             "beats": [{"text": "one", "actions": [{"dim": "series:before"}, {"highlight": "bar:before@y"}]}]}
    _, project = translated_project(make_project, {"scenes.c.params.series[0].name": "antes"}, minimal_config(scenes=[scene]))
    spec = project.scene("c")
    assert spec.params["highlight"] == "antes"
    assert [a.targets() for a in spec.beats[0].actions] == [["series:antes"], ["bar:antes@y"]]
    assert not [m for m in check_project(project) if "target" in m]


def test_a_series_without_a_color_takes_one_no_other_has(make_project) -> None:
    palette = Theme().palette
    three = [{**A, "name": "one"}, {**A, "name": "two", "color": palette[0].swapcase()}, {**A, "name": "three"}]
    scene = built(load(make_project, {"series": three}))
    fills = [scene.find_targets(f"series{i}")[0].mobject[0][0].get_fill_color().to_hex().lower() for i in (1, 2, 3)]
    assert fills == [palette[1].lower(), palette[0].lower(), palette[2].lower()]


@pytest.mark.parametrize(
    ("raw", "horizontal"),
    [({}, (False, False)),
     pytest.param({"labels": ["x", "y", "z"], "series": [{"name": n, "values": [1, 2, -3]} for n in "AB"]}, (False, True), marks=pytest.mark.slow),
     pytest.param({"labels": list("wxyz"), "unit": "%", "series": [{"name": n, "values": [12.5, 14, 18, 21]} for n in "ABCD"]}, (True, True), marks=pytest.mark.slow),
     ({"horizontal": True}, (True, True)),
     pytest.param({"labels": ["x"], "series": [{"name": n * 40, "values": [5]} for n in ("so ", "no ")], "baseline": 5}, (False, False), marks=pytest.mark.slow)],
)
def test_bars_and_labels_stand_apart_inside_the_frame(make_project, raw: dict[str, Any], horizontal: tuple[bool, bool]) -> None:
    for (size, fmt), lying in zip(SIZES, horizontal):
        scene = built(load(make_project, {"title": "T", **raw}, **fmt), size)
        bars = [t for t in scene._targets if t.name.startswith("bar:")]
        rects = [t.mobject[0] for t in bars]
        assert not any(overlap(a, b) for i, a in enumerate(rects) for b in rects[:i])
        assert not any(overlap(t.outline, rect) for t in bars for rect in rects if rect is not t.mobject[0])
        across = 1 if lying else 0
        assert len({round(float(r.get_center()[across]), 3) for r in rects}) == len(rects)   # each in its own place
        legend = [scene.find_targets(f"series{i}")[0].outline for i in range(1, 3)]
        area = safe_area_of(size)
        assert all(area.contains(m, tolerance=0.02) for m in [*legend, *rects, *(t.outline for t in bars)])
        assert not any(overlap(entry, t.outline) for entry in legend for t in bars)


@pytest.mark.slow
@pytest.mark.render
def test_series_grow_beat_by_beat_and_the_others_dim(make_project, tmp_path: Path) -> None:
    for size, fmt in SIZES:
        scene = render(load(make_project, {"title": "T", "reveal": "per_beat", "highlight": "B"}, **fmt), "c", tmp_path, size=size)
        starts = [t.start for t in scene.beat_log]
        grown = [p.start for p in scene.play_log if any("ReplacementTransform" in a or "LaggedStart" in a for a in p.animations)]
        assert grown == pytest.approx(starts[:2], abs=0.05)   # A in beat 1, B in beat 2
        rects = {name: scene.find_targets(f"bar:{name}@x")[0].mobject[0] for name in "AB"}
        assert rects["A"].get_fill_opacity() == pytest.approx(0.4) and rects["B"].get_fill_opacity() > 0.9
        texts = {t.name: t.mobject[1].original_text for t in scene._targets if t.name.startswith("bar:")}
        assert texts == {"bar:A@x": "1", "bar:A@y": "2", "bar:B@x": "3", "bar:B@y": "-4"}


@pytest.mark.slow
@pytest.mark.render
def test_a_bar_revealed_early_does_not_hold_back_its_series(make_project, tmp_path: Path) -> None:
    beats = [{"text": "one two three four", "actions": [{"reveal": "bar:B@y", "at": "@four"}]}, {"text": "five six"}]
    path = make_project(minimal_config(scenes=[{"id": "c", "type": "bar_chart", "params": {"labels": ["x", "y"], "series": [A, B], "reveal": "per_beat"}, "beats": beats}]))
    scene = render(Project.load(path), "c", tmp_path)
    assert all(scene.is_shown(f"bar:B@{x}") for x in "xy")
