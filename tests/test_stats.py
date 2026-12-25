"""Scene type ``stats``: validation, targets and steps, the grid per frame, one number size, common
baselines, the count's start, and one tiny render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import beats, laid_out, plays, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_photos import apart
from test_quiz import SQUARE, TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.cartoon.host_directing import RevealStep
from vidgen.project import Project
from vidgen.regions import Region, readable_size
from vidgen.scenes.baselines import text_baseline
from vidgen.scenes.stats import _Cell, _ItemNumber
from vidgen.theme import Theme

ITEMS: list[dict[str, Any]] = [
    {"value": 4.2, "prefix": "$", "suffix": "M", "label": "Revenue", "comparison": {"value": 3.1, "label": "2024", "delta": "percent"}},
    {"value": 18400, "label": "Customers", "icon": "users"},
    {"value": 96, "suffix": "%", "label": "Retention"},
    {"value": 2.1, "unit": "h", "label": "Reply time", "comparison": {"value": 5, "kind": "before", "better": "lower"}},
    {"value": 312, "label": "Partners"},
    {"value": 4.8, "label": "Average rating"},
]


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "stats", "params": params, "beats": scene_beats or beats(None)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def params_of(**params: Any) -> Any:
    return cls_of("stats").validate_params(params, Theme())


def scene_of(project: Project) -> Any:
    return registry.get("stats").cls(project.scene("s"), project, extensions.activate(project))


def cells_of(scene: Any, area: Region | None = None) -> tuple[list[_Cell], list[_ItemNumber], float]:
    """The cells as laid out in ``area`` (default: the safe area), their numbers and the number size."""
    numbers = [_ItemNumber(scene, item) for item in scene.params.items]
    cells, size = scene._layout(area or scene.safe_area, numbers)
    return cells, numbers, size


def rows_of(cells: list[_Cell], numbers: list[_ItemNumber]) -> list[int]:
    """How many numbers stand on each baseline, top to bottom."""
    lines = [round(n.baseline(cell.value), 2) for n, cell in zip(numbers, cells)]
    return [lines.count(y) for y in sorted(set(lines), reverse=True)]


# ----- params ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"items": ITEMS[:1]}, "at least 2 items"),
        ({"items": [*ITEMS, {"value": 1, "label": "Seventh"}]}, "at most 6 items"),
        ({"items": [*ITEMS[:2], {"value": 1, "label": " "}]}, "label is empty"),
        ({"items": [*ITEMS[:2], {"value": 1}]}, "items.2.label"),
        ({"items": [*ITEMS[:2], {"value": 1, "label": "Revenue"}]}, "items: label 'Revenue' is used twice"),
        ({"items": ITEMS, "highlight": 6}, "highlight: index 6 out of range (0..5)"),
        ({"items": ITEMS, "highlight": "Income"}, "highlight: 'Income' is not one of the labels"),
        ({"items": ITEMS, "highlight": True}, "highlight"),
        ({"items": [{"value": 1, "label": "A", "comparison": {"value": 0, "delta": "percent"}}, ITEMS[1]]}, "percent needs a non-zero value"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**params)
    assert message in str(caught.value)


def test_targets_and_reveal_steps() -> None:
    cls = cls_of("stats")
    params = params_of(heading="Now", items=ITEMS[:2], highlight="Customers")
    assert cls.target_names(params) == ["heading", "item1", "item:Revenue", "value1", "item2", "item:Customers", "value2"]
    assert cls.reveal_steps(params) == [RevealStep("item1"), RevealStep("item2"), RevealStep("item2", closing=True)]


# ----- layout ----------------------------------------------------------------------------------------------


GRIDS = {
    "wide": (WIDE, [[2], [3], [2, 2], [3, 2], [3, 3]]),
    "square": (SQUARE, [[1, 1], [1, 1, 1], [2, 2], [2, 2, 1], [2, 2, 2]]),
    "tall": (TALL, [[1] * 2, [1] * 3, [1] * 4, [1] * 5, [2, 2, 2]]),
}
#: The grids checked in the default run.
FAST = {("wide", 3), ("wide", 4), ("square", 4), ("tall", 3)}


@pytest.mark.parametrize(
    ("size", "rows"),
    [
        pytest.param(size, rows, id=f"{name}-{sum(rows)}", marks=() if (name, sum(rows)) in FAST else pytest.mark.slow)
        for name, (size, grids) in GRIDS.items() for rows in grids
    ],
)
def test_grid(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, size: tuple[int, int], rows: list[int]) -> None:
    project = load(make_project, items=ITEMS[:sum(rows)])
    with frame(size, tmp_path):
        scene = scene_of(project)
        cells, numbers, number_size = cells_of(scene)
        assert rows_of(cells, numbers) == rows
        parts = [part for cell in cells for part in cell.parts()]
        assert all(safe_area_of(size).contains(part, tolerance=0.03) for part in parts)
        assert all(apart(a, b) for i, a in enumerate(parts) for b in parts[:i])
        # one size: every number is drawn as value_line draws it at that size
        assert all(cell.value.width == pytest.approx(n.value_line(n.params.value, number_size).width, rel=0.02) for n, cell in zip(numbers, cells))
        capitals = [cell.label[0][0][0].height for cell in cells]   # each label begins with one
        assert max(capitals) < 1.06 * min(capitals) and min(capitals) >= 0.99 * scene.text("H", size=readable_size()).height
        assert sum(cell.value.get_x() for cell in cells[-rows[-1]:]) == pytest.approx(0, abs=0.05)   # the last row is centred
    assert not caplog.records


def test_a_row_stands_on_common_baselines(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, items=[ITEMS[0], {**ITEMS[1], "label": "Paying customers, all plans and regions"}, ITEMS[3]])
    with frame(WIDE, tmp_path):
        cells, numbers, _ = cells_of(scene_of(project))
        assert len({round(n.baseline(cell.value), 3) for n, cell in zip(numbers, cells)}) == 1
        assert len({round(text_baseline(cell.label[0][0]), 3) for cell in cells}) == 1
        chips = [cell.comparison[0][-1] for cell in cells if cell.comparison is not None]
        assert len(chips) == 2 and text_baseline(chips[0]) == pytest.approx(text_baseline(chips[1]), abs=0.002)
        assert max(chip.get_top()[1] for chip in chips) < min(cell.label.get_bottom()[1] for cell in cells)


def test_comparisons_stack_together(make_project: Any, tmp_path: Path) -> None:
    long = {**ITEMS[0], "comparison": {"value": 3.1, "label": "in the whole year before"}}
    project = load(make_project, items=[long, ITEMS[3], ITEMS[2], ITEMS[4]])
    with frame(SQUARE, tmp_path):
        cells, *_ = cells_of(scene_of(project))
    chips = [cell.comparison for cell in cells if cell.comparison is not None]
    assert len(chips) == 2 and all(row[1].get_top()[1] < row[0].get_bottom()[1] for row in chips)


def test_texts_that_cannot_be_readable_are_warned_about(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, items=ITEMS[:4])
    with frame(WIDE, tmp_path):
        cells, *_ = cells_of(scene_of(project), Region(0, 0, 4, 3))
        assert all(Region(0, 0, 4, 3).contains(part, tolerance=0.03) for cell in cells for part in cell.parts())
    assert "scene 's': the 4 numbers do not fit this frame at the readable size" in caplog.text


def test_a_small_size_asked_for_is_kept(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, items=ITEMS[:3], size=30)
    with frame(WIDE, tmp_path):
        assert cells_of(scene_of(project))[2] == pytest.approx(30)
    assert not caplog.records


def test_where_the_counts_start(make_project: Any) -> None:
    def first(**params: Any) -> list[float]:
        scene = scene_of(load(make_project, items=ITEMS[:4], **params))
        return [_ItemNumber(scene, item).first_value() for item in scene.params.items]

    assert first() == [0, 0, 0, 5]   # kind: before counts from the other value
    assert first(count=False) == [4.2, 18400, 96, 2.1]


def test_values_are_laid_out_final_so_a_carried_number_moves_into_the_right_one(make_project: Any, tmp_path: Path) -> None:
    """``carry:`` moves its copy into the target as laid out, without the count."""
    with frame(WIDE, tmp_path):
        scene = laid_out(load(make_project, items=ITEMS[:2]), "s")
        assert [scene.find_targets(f"value{i}")[0].mobject[0].original_text for i in (1, 2)] == ["$4.2M", "18,400"]


def test_a_highlighted_item_keeps_its_change_readable(make_project: Any, tmp_path: Path) -> None:
    """A highlight gives every part of the item one colour, so the chip behind the change is only an outline."""
    with frame(WIDE, tmp_path):
        cells, *_ = cells_of(scene_of(load(make_project, items=ITEMS[:2])))
    pill = cells[0].comparison[0][0]
    assert pill.get_fill_opacity() == 0 and pill.get_stroke_opacity() > 0


# ----- rendering -------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_numbers_count_to_their_values_and_the_highlight_dims_the_others(make_project: Any, tmp_path: Path) -> None:
    """Number 2 is revealed early by an action: its beat then brings in the rest of the item only."""
    acts = beats([{"reveal": "value2", "at": 0.6}], None, None)
    scene = render(load(make_project, acts, items=ITEMS[:2], highlight="Customers"), "s", tmp_path / "media")
    value1, value2 = (scene.find_targets(f"value{i}")[0].mobject for i in (1, 2))
    assert [line[0].original_text for line in (value1, value2)] == ["$4.2M", "18,400"]
    counts = [sum(animation.count("UpdateFromAlphaFunc") for play in plays(scene, f"s_b{i}") for animation in play) for i in (1, 2, 3)]
    assert counts == [2, 0, 0] and len(plays(scene, "s_b2")) == 1
    assert value2[0].get_color().to_hex() == scene.theme.color("highlight").upper()
    assert value1[0][0].get_fill_opacity() == pytest.approx(scene.dimmed_opacity) and value2[0][0].get_fill_opacity() == 1
