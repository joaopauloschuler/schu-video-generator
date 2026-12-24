"""``difference`` on ``bar_chart``: the computed text, what is refused, the target and the step, and tiny
renders in 16:9 and 9:16 whose bracket clears every other text."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_reference_lines import SIZES, box, overlap
from vidgen.number_marks import ENGLISH_MARKS, set_active_number_marks, written_marks
from vidgen.project import Project
from vidgen.scenes.bar_difference import difference_text
from vidgen.theme import Theme

YEARS = {"labels": ["2021", "2022", "2023", "2024"], "values": [20, 55, -8, 29]}
PERCENT = {"from": "2021", "to": "2024", "show": "percent"}


def params(difference: Any = None, kind: str = "bar_chart", **raw: Any) -> Any:
    return cls_of(kind).validate_params({**YEARS, "difference": {**PERCENT, **(difference or {})}, **raw}, Theme())


def text(start: float, end: float, show: str = "percent", **raw: Any) -> str:
    difference = {"from": "a", "to": "b", "show": show, **raw.pop("difference", {})}
    p = cls_of("bar_chart").validate_params({"labels": ["a", "b"], "values": [start, end], "difference": difference, **raw}, Theme())
    return difference_text(p).replace("\u00a0", " ")


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [(20, 29, "+45%"), (29, 20, "-31%"), (12.5, 3.2, "-74.4%"), (1, 1.1, "+10%"), (5, 5, "0%"), (1, 0, "-100%"), (1.1, 2.2, "+100%"),
     (10_000, 19_996, "+99.96%"), (10_000, 4, "-99.96%"), (10_000, 10_004, "+0.04%"), (2, 40, "+1,900%"), (10, -15, "-250%"),
     (16, 17, "+6.3%"), (1, 0.0000001, "-99.99999%"), (1, 2.0004, "+100.04%"), (1e-20, 1, "+10" + 7 * ",000" + "%")],
)
def test_percent(start: float, end: float, expected: str) -> None:
    assert text(start, end) == expected


def test_value_label_and_unit() -> None:
    assert text(3.2, 4.4, "value", unit=" ms") == "+1.2 ms"
    assert text(3.2, 4.4, "both", unit=" ms") == "+1.2 ms (+37.5%)"
    assert text(0.3, 0.1, "value") == "-0.2"
    assert text(-5, 5, "value", value_format="${:,.0f}") == "+$10"
    assert text(5, -5, "value", value_format="{:+.0f}") == "-10"
    assert text(-5, 5, "value", value_format="{:+.0f}") == "+10"
    assert text(40, 45, "both", unit="%", difference={"unit": " pp", "label": "Growth"}) == "Growth +5 pp (+12.5%)"
    assert text(40, 45, unit="%") == "+12.5%"


@pytest.mark.parametrize(
    ("start", "end", "value_format", "expected"),
    [(5.4, 5.6, "{:.0f}", "+0.2 (+3.7%)"),   # labels 5 and 6
     (4.6, 5.4, "${:,.0f}", "+$0.8 (+17.4%)"),   # 5 and 5
     (5, 5.04, "{:.0f}", "+0.04 (+0.8%)"), (10.4, 20.6, "{:.0f}", "+10.2 (+98.1%)"), (1.234, 2.345, None, "+1.111 (+90%)"),
     (12_345.6, 13_579.9, "{:,.0f}", "+1,234 (+10%)"), (5, 5, "{:.0f}", "0 (0%)"),
     (1, 1_234_567_890_123, None, "+1,234,567,890,122 (+123,456,789,012,200%)")],
)
def test_the_change_never_contradicts_the_value_labels(start: float, end: float, value_format: str | None, expected: str) -> None:
    assert text(start, end, "both", value_format=value_format) == expected


def test_the_number_and_its_unit_stay_on_one_line() -> None:
    p = params({"show": "both"}, unit=" M€ a year")
    assert difference_text(p) == "+9\u00a0M€ a year (+45%)"


def test_numbers_have_the_marks_of_the_language() -> None:
    set_active_number_marks(written_marks("de"))
    try:
        assert text(1000.5, 3500.1, "both", unit=" €") == "+2.499,6 € (+249,8%)"
    finally:
        set_active_number_marks(ENGLISH_MARKS)


@pytest.mark.parametrize(
    ("difference", "raw", "message"),
    [({"from": "2020"}, {}, "difference: from: '2020' is not one of the labels"),
     ({"to": 4}, {}, r"difference: to: index 4 out of range \(0..3\)"),
     ({"to": 2024}, {}, 'difference: to: 2024 without quotes is an index from 0; for the bar labelled 2024 write "2024"'),
     ({"from": 1, "to": 2}, {"labels": ["1", "2", "3", "4"]}, 'difference: from: 1 without quotes is an index from 0'),
     ({"from": False}, {}, "valid integer"),
     ({"from": 3}, {}, "from and to are both the bar '2024'"),
     ({"from": "2023"}, {}, r"no percentage from -8 \('2023'\)"),
     ({"from": "2021", "show": "both"}, {"values": [0, 1, 2, 3]}, r"no percentage from 0 \('2021'\)"),
     ({"unit": " ms"}, {}, "unit: not with show: percent"),
     ({"show": "value"}, {"unit": " %"}, "in percentage points, not in %"),
     ({"show": "value"}, {"unit": "% of users"}, "in percentage points, not in %"),
     ({"show": "value", "unit": " percent"}, {}, "in percentage points, not in %"),
     ({"show": "value"}, {"value_format": "{:.0%}"}, "cannot use value_format '{:.0%}'"),
     ({}, {"changes": [[1, 2, 3, 4]]}, "difference: not with changes"),
     ({}, {"horizontal": True}, "drop horizontal: true")],
)
def test_refusals(difference: dict[str, Any], raw: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(difference, **raw)


def test_grouped_bars_refuse_it() -> None:
    series = [{"name": n, "values": [1, 2, 3, 4]} for n in "ab"]
    with pytest.raises(ValidationError, match="difference: not with series"):
        cls_of("bar_chart").validate_params({"labels": YEARS["labels"], "series": series, "difference": PERCENT}, Theme())


def test_show_must_be_given() -> None:
    with pytest.raises(ValidationError, match=r"difference\.show\s+Field required"):
        cls_of("bar_chart").validate_params({**YEARS, "difference": {"from": "2021", "to": "2024"}}, Theme())


def test_branching_refuses_it() -> None:
    with pytest.raises(ValidationError, match="difference: not with branching"):
        cls_of("branching").validate_params({"particle": "H", "difference": {"from": 0, "to": 1, "show": "value"}}, Theme())


def test_target_and_step() -> None:
    bars = cls_of("bar_chart")
    assert "difference" not in bars.target_names(bars.validate_params(YEARS, Theme()))
    p = params(highlight="2022")
    assert bars.target_names(p)[-1] == "difference"
    first, change, highlight = bars.reveal_steps(p)
    assert (change.focus, change.result, change.closing) == ("difference", "rise", True)
    assert not first.closing and highlight.closing
    assert bars.reveal_steps(params({"from": "2024", "to": "2021"}))[-1].result == "fall"


def load(make_project, raw: dict[str, Any], beats: list[dict[str, Any]], **overrides: Any) -> Project:
    scene = {"id": "c", "type": "bar_chart", "params": {"title": "Users", **YEARS, "difference": PERCENT, **raw}, "beats": beats}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}, **overrides)))


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize(
    "raw",
    [{},   # a taller bar between the two
     {"sort": True, "unit": " ms", "difference": {**PERCENT, "show": "both"}},
     {"difference": {**PERCENT, "to": "2023", "label": "Since the best year of the company"}},
     {"labels": [*YEARS["labels"], "2025", "2026"], "values": [40, 45, 43, 52, 60, 61], "difference": {**PERCENT, "from": "2025", "to": "2026"},
      "reference_lines": [{"value": 64, "label": "target for the year"}]}],
    ids=["taller", "sorted", "negative", "last_two"],
)
def test_the_bracket_clears_every_text(raw: dict[str, Any], make_project, media: Path) -> None:
    for size, fmt in SIZES:
        scene = render(load(make_project, raw, [{"text": "these are the bars"}, {"text": "and this is the change"}], **fmt), "c", media, size=size)
        assert scene.is_shown("difference")
        line, head, words = scene.find_targets("difference")[0].mobject
        title = scene.find_targets("title")[0].mobject
        lines = [t.mobject[1] for t in scene.find_targets("line*")]
        assert not any(overlap(part, other) for part in (words, head) for other in [title, line if part is words else title, *lines, *scene._labels])
        starts = [line.get_start(), line.get_end()]
        left, _, right, _ = box(line)
        for corner, name in zip(starts, (scene.params.difference.from_, scene.params.difference.to)):
            rect, label, _ = scene.find_targets(f"bar:{name}")[0].mobject
            assert corner[0] == pytest.approx(rect.get_x(), abs=1e-3) and corner[1] > max(rect.get_top()[1], label.get_top()[1])
        level = line.get_top()[1]   # clears the bars it crosses
        assert all(m.get_top()[1] < level for m in scene._labels if left < m.get_x() < right)
        assert safe_area_of(size).contains(scene.find_targets("difference")[0].mobject, tolerance=0.02)


@pytest.mark.slow
@pytest.mark.render
def test_a_difference_revealed_on_a_word_enters_once(make_project, media: Path) -> None:
    beats = [{"text": "these are the bars of the chart"},
             {"text": "we look at them and only now the change appears", "actions": [{"reveal": "difference", "at": "@change"}]}]
    scene = render(load(make_project, {}, beats), "c", media)
    second = next(t for t in scene.beat_log if t.beat_id == "c_b2")
    (entered,) = [p for p in scene.play_log if p.beat == "c_b2" and not p.wait]
    assert entered.start > second.start + 0.5 * (second.end - second.start)
    assert scene.is_shown("difference")
