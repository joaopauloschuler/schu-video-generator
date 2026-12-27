"""Scene type ``ranges``: validation, targets, where the bars lie, the ticks of dates, the reveal, the
layout in each frame, and one tiny render."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import beats, render
from test_beat_reveals import played
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_photos import apart
from test_quiz import SQUARE, TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.cartoon.host_directing import RevealStep
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.scenes.dates import date_days, date_ticks
from vidgen.theme import Theme
from vidgen.yamlload import load_yaml

TASKS: list[dict[str, Any]] = [
    {"label": "Demolition", "from": "2026-03-01", "to": "2026-03-14"},
    {"label": "Plumbing", "from": "2026-03-10", "to": "2026-04-05", "icon": "droplet", "mark": "2026-03-31"},
    {"label": "Inspection", "from": "2026-04-22", "to": "2026-04-22"},
]
JOBS: list[dict[str, Any]] = [
    {"label": "Nurse", "from": 31000, "to": 47000, "mark": 38000},
    {"label": "Teacher", "from": 36000, "to": 58000},
    {"label": "Software engineer", "from": 45000, "to": 92000, "mark": 65000},
]
PLAN: dict[str, Any] = {"heading": "Kitchen renovation", "rows": TASKS, "now": "2026-03-20"}
PAY: dict[str, Any] = {"heading": "Yearly pay", "rows": JOBS, "unit": " €", "x_label": "before tax"}


def day(text: str) -> int:
    return datetime.date.fromisoformat(text).toordinal()


def params_of(**params: Any) -> Any:
    return cls_of("ranges").validate_params(params, Theme())


def spans_of(*rows: dict[str, Any]) -> list[tuple[float, float, float | None]]:
    return [tuple(span) for span in params_of(rows=[{"label": f"r{i}", **row} for i, row in enumerate(rows)]).spans()]


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "ranges", "params": params, "beats": scene_beats or beats(None)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def built(project: Project, size: tuple[int, int], media: Path) -> Any:
    """The scene with every part in place, nothing played."""
    with frame(size, media):
        scene = registry.get("ranges").cls(project.scene("s"), project, extensions.activate(project))
        scene.reveal = lambda *_, **__: None
        scene.finish = lambda: None
        scene.construct()
    return scene


# ----- params ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"rows": []}, "at least 1 item"),
        ({"rows": [{"label": f"r{i}", "from": 1, "to": 2} for i in range(13)]}, "at most 12 items"),
        ({"rows": [{"label": " ", "from": 1, "to": 2}]}, "at least 1 character"),
        ({"rows": [*JOBS, {"label": "Nurse", "from": 1, "to": 2}]}, "rows: label 'Nurse' is used twice"),
        ({"rows": [{"label": "a", "from": 2, "to": 2}]}, "rows[0] ('a'): to (2) must be larger than from (2)"),
        ({"rows": [{"label": "a", "from": "2026-03-02", "to": "2026-03-01"}]}, "rows[0] ('a'): to (2026-03-01) must not come before from (2026-03-02)"),
        ({"rows": [*TASKS, {"label": "a", "from": 2026, "to": "2027"}]}, "rows[3] ('a'): from is the number 2026, but other values are dates; write a year in quotes"),
        ({"rows": [{"label": "a", "from": 2026, "to": "2027-06"}]}, "rows[0] ('a'): from is the number 2026, but other values are dates; write a year in quotes"),
        ({"rows": [*JOBS, {"label": "a", "from": 1, "to": "2"}]}, "rows[3] ('a'): to: '2' is not a date (YYYY-MM-DD, YYYY-MM or YYYY) or a number (written without quotes)"),
        ({"rows": [{"label": "a", "from": 1, "to": 3, "mark": "2026-03"}]}, "mark: '2026-03' is a date, but from and to are numbers"),
        ({"rows": [{"label": "a", "from": "2026-02-29", "to": "2026-03-01"}]}, "rows[0] ('a'): from: '2026-02-29' is not a date that exists"),
        ({"rows": [{"label": "a", "from": "Q1", "to": "2026"}]}, "'Q1' is not a date (YYYY-MM-DD, YYYY-MM or YYYY) ["),
        ({"rows": [{"label": "a", "from": True, "to": 3}]}, "True is not a number or a date"),
        ({"rows": [{"label": "a", "from": 1000000, "to": 1000003, "mark": 1000004}]}, "rows[0] ('a'): mark (1000004) does not lie between from (1000000) and to (1000003)"),
        ({"rows": [{**TASKS[0], "mark": "2026-03-15"}]}, "mark (2026-03-15) does not lie between"),
        ({"rows": [{**TASKS[0], "mark": "2026-03"}]}, "mark (2026-03) does not lie between from (2026-03-01) and to (2026-03-14); it stands in the middle of its month or year: write a day"),
        ({**PAY, "now": "2026-03-20"}, "now needs rows of dates"),
        ({**PLAN, "now": 2026}, "now is the number 2026"),
        ({**PLAN, "now_label": " "}, "at least 1 character"),
        ({**PLAN, "highlight": 3}, "highlight: index 3 out of range (0..2)"),
        ({**PLAN, "highlight": "Tiles"}, "highlight: 'Tiles' is not one of the labels"),
        ({**PAY, "value_format": "{:q}"}, "invalid number format"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**params)
    assert message in str(caught.value)


def test_unquoted_yaml_values() -> None:
    params = params_of(**load_yaml("rows:\n  - {label: A, from: 2026-03-01, to: 2026-03}\nnow: 2026-03-05\nshow_values: true\n"))
    assert params.value_texts() == ["2026-03-01 – 2026-03"] and params.now_place() == day("2026-03-05") + 0.5
    with pytest.raises(Exception, match="1:45"):
        params_of(**load_yaml("rows:\n  - {label: A, from: 1:45, to: 200}\n"))


def test_value_texts() -> None:
    assert params_of(**PAY).value_texts() == ["31,000–47,000 €", "36,000–58,000 €", "45,000–92,000 €"]
    assert params_of(**PLAN).value_texts() == ["", "", ""]
    assert params_of(**PLAN, show_values=True).value_texts()[1:] == ["2026-03-10 – 2026-04-05", "2026-04-22"]
    assert params_of(rows=[{"label": "a", "from": -5, "to": 3}, {"label": "b", "from": 1, "to": 2}], unit=" °C").value_texts() == ["-5 – 3 °C", "1–2 °C"]
    assert params_of(rows=[{"label": "a", "from": 1990, "to": 2010}]).value_texts() == ["1990–2010"]


def test_targets_and_reveal_steps() -> None:
    cls = cls_of("ranges")
    params = params_of(**PLAN, highlight="Plumbing")
    assert cls.target_names(params) == ["heading", "row1", "row:Demolition", "row2", "row:Plumbing", "row3", "row:Inspection", "mark2", "now"]
    assert cls.reveal_steps(params) == [RevealStep("row1"), RevealStep("row2"), RevealStep("row3"), RevealStep("row2", closing=True)]
    assert cls.reveal_steps(params_of(**PAY, reveal="all")) == [RevealStep("row3")]


# ----- where the bars lie ----------------------------------------------------------------------------------


def test_a_bar_of_dates_includes_its_last_day() -> None:
    assert spans_of(
        {"from": "2026-04-22", "to": "2026-04-22", "mark": "2026-04-22"},
        {"from": "2026-12-30", "to": "2027-01-02"},
        {"from": "2028-02-28", "to": "2028-02-29"},
        {"from": "2026-01", "to": "2026-02"},
        {"from": "2026", "to": "2026", "mark": "2026-01"},
        {"from": "9999", "to": "9999"},
    ) == [
        (day("2026-04-22"), day("2026-04-23"), day("2026-04-22") + 0.5),
        (day("2026-12-30"), day("2027-01-03"), None),
        (day("2028-02-28"), day("2028-03-01"), None),
        (day("2026-01-01"), day("2026-03-01"), None),
        (day("2026-01-01"), day("2027-01-01"), day("2026-01-01") + 15.5),
        (day("9999-01-01"), day("9999-12-31") + 1, None),
    ]


def test_a_bar_of_numbers_lies_between_its_values() -> None:
    assert spans_of({"from": -2.5, "to": 4, "mark": 4}) == [(-2.5, 4, 4)]


def test_date_days() -> None:
    assert date_days("2028-02") == range(day("2028-02-01"), day("2028-03-01"))
    assert date_days("2026-02-29") is None and date_days("2026-13") is None and date_days("0000") is None


def test_the_axis_grows_to_include_now() -> None:
    later = params_of(**{**PLAN, "now": "2026-06-10"}).axis(6)
    assert later.contains(day("2026-06-10")) and not params_of(**PLAN).axis(6).contains(day("2026-06-10"))
    assert params_of(**PAY).axis(6).lo == 20000   # no forced zero


@pytest.mark.parametrize(
    ("first", "last", "labels"),
    [
        ("2026-12-30", "2027-01-02", ["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"]),
        ("2026-03-01", "2026-04-12", ["2026-03-01", "2026-03-15", "2026-03-29", "2026-04-12"]),
        ("2026-03-10", "2026-07-02", ["2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08"]),
        ("2025-11-10", "2027-01-05", ["2025-07", "2026-01", "2026-07", "2027-01", "2027-07"]),
        ("1990-01-01", "2020-01-01", ["1990", "2000", "2010", "2020"]),
        ("0001-01-01", "9999-12-31", ["0001", "2000", "4000", "6000", "8000"]),
    ],
)
def test_date_ticks(first: str, last: str, labels: list[str]) -> None:
    ticks = date_ticks(day(first), day(last), 6)
    assert list(ticks.values()) == labels
    assert min(ticks) <= day(first) and all(datetime.date.fromordinal(tick).isoformat().startswith(label) for tick, label in ticks.items())
    assert 2 <= len(date_ticks(day(first), day(last), 3)) <= 3


# ----- the reveal ------------------------------------------------------------------------------------------


def test_the_first_row_brings_heading_and_now(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, beats(None, None, None), **PLAN)
    assert list(played(project, tmp_path).values()) == [
        ["heading", "row1", "now"], ["heading", "row1", "row2", "mark2", "now"], ["heading", "row1", "row2", "mark2", "row3", "now"]]


def test_the_steps_leave_a_mark_and_now_to_their_reveal(make_project: Any, tmp_path: Path) -> None:
    acts = beats(None, None, [{"reveal": "mark2"}, {"reveal": "now"}])
    shown = list(played(load(make_project, acts, **PLAN), tmp_path).values())
    assert shown[-1] == ["heading", "row1", "row2", "row3"]


# ----- layout ----------------------------------------------------------------------------------------------


NAMES = ["Demolition", "Plumbing", "Electrical work", "Plastering", "Floors", "Painting", "Kitchen", "Bathroom", "Doors", "Garden", "Cleaning", "Moving in"]
SCENES = {
    "plan": PLAN, "pay": PAY,
    "twelve": {"heading": "Twelve rows", "now": "2026-11-20", "rows": [{"label": name, "from": f"2026-{i:02d}-05", "to": f"2026-{i:02d}-25"} for i, name in enumerate(NAMES, 1)]},
    "twelve-numbers": {"heading": "Twelve rows", "unit": " €", "rows": [{"label": name, "from": 1000 * i, "to": 9000 * i + 500} for i, name in enumerate(NAMES, 1)]},
    "long": {"show_values": True, "rows": [
        {"label": "Queen Victoria of the United Kingdom", "from": "1837", "to": "1901", "icon": "crown"},
        {"label": "Edward VII, also Emperor of India", "from": "1901-01-22", "to": "1910-05-06"}, {"label": "One day of 1950", "from": "1950-05-06", "to": "1950-05-06"}]},
}
FRAMES = {"wide": WIDE, "square": SQUARE, "tall": TALL}
FAST = [("plan", "tall"), ("pay", "wide")]
SLOW = [("twelve", "wide"), ("twelve-numbers", "square"), ("twelve-numbers", "tall"), ("long", "wide"), ("long", "tall")]


@pytest.mark.parametrize(("name", "shape"), [*FAST, *(pytest.param(*case, marks=pytest.mark.slow) for case in SLOW)])
def test_layout(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, shape: str) -> None:
    size = FRAMES[shape]
    built_scene = built(load(make_project, **SCENES[name]), size, tmp_path)
    p = built_scene.params
    assert all(safe_area_of(size).contains(target.mobject, tolerance=0.03) for target in built_scene.targets)
    rows = [target.mobject for target in built_scene.targets if target.name.startswith("row")]
    bars = [row[1] for row in rows]
    texts = [target.mobject for target in built_scene.targets if target.name == "heading"] + [row[0] for row in rows]
    values = [row[2] for row, value in zip(rows, p.value_texts()) if value]
    texts += values
    for target in built_scene.targets:
        if target.name == "now":
            texts.append(target.mobject[1])
    for i, text in enumerate(texts):
        assert all(apart(text, other) for other in [*texts[:i], *bars])
    for row, span in zip(rows, p.spans()):   # bars and labels go together: the next bar is further away
        gaps = sorted(abs(row[0].get_bottom()[1] - bar.get_top()[1]) if size == TALL else abs(row[0].get_y() - bar.get_y()) for bar in bars)
        own = abs(row[0].get_bottom()[1] - row[1].get_top()[1]) if size == TALL else abs(row[0].get_y() - row[1].get_y())
        assert own == pytest.approx(gaps[0])
        assert row[1].width >= 0.0999 and span.end > span.start
    with frame(size, tmp_path):
        least = built_scene.text("H", size=readable_size()).height
    capitals = [row[0][0][1][0][0].height for row in rows]   # each label begins with one
    assert min(capitals) >= 0.97 * least and not caplog.records


def test_bars_lie_at_their_values_and_no_mark_hides_one(make_project: Any, tmp_path: Path) -> None:
    rows = [{"label": "A", "from": 0, "to": 10}, {"label": "B", "from": 2.5, "to": 5}, {"label": "C", "from": 1, "to": 1.01, "mark": 1.005}]
    *targets, mark = built(load(make_project, rows=rows), WIDE, tmp_path).targets
    whole, part, narrow = (target.mobject[1] for target in targets)
    assert part.width == pytest.approx(whole.width / 4) and part.get_left()[0] == pytest.approx(whole.get_left()[0] + whole.width / 4)
    assert max(line.stroke_width for line in mark.mobject) / 100 < narrow.width   # 100: stroke widths per unit


@pytest.mark.slow
def test_labels_that_cannot_be_readable_are_warned_about(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    rows = [{"label": f"{i} " + "a label that goes on and on " * 3, "from": 1, "to": 2} for i in range(12)]
    scene = built(load(make_project, rows=rows), WIDE, tmp_path)
    assert all(safe_area_of(WIDE).contains(t.mobject, tolerance=0.03) for t in scene.targets)
    assert "scene 's': the labels of the 12 rows do not fit this frame at the readable size" in caplog.text


# ----- rendering -------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_the_highlight_dims_the_others_and_paints_the_bar(make_project: Any, tmp_path: Path) -> None:
    acts = beats([{"reveal": "row3", "at": 0.6}], None, None, None)   # early: beat 3 brings nothing
    scene = render(load(make_project, acts, **PLAN, highlight=2), "s", tmp_path / "media", (160, 90))
    first, chosen = (scene.find_targets(name)[0].mobject for name in ("row1", "row3"))
    assert chosen[1].get_fill_color().to_hex() == scene.theme.color("highlight").upper() and chosen[1].get_fill_opacity() == 1
    assert first[1].get_fill_opacity() == pytest.approx(scene.dimmed_opacity)
    assert first[1].get_fill_color().to_hex() == scene.theme.color("primary").upper()
