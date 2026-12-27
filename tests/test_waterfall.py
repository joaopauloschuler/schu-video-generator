"""Scene type ``waterfall``: validation, the exact sums, how numbers are written, targets, the reveal,
where the bars lie, the layout in each frame, and one tiny render."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import beats, render
from test_beat_reveals import played
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_photos import apart
from test_quiz import TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.cartoon.host_directing import RevealStep
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.scenes.waterfall import SHORTEST_BAR, running_totals
from vidgen.theme import Theme
from vidgen.yamlload import load_yaml


def change(label: str, value: float) -> dict[str, Any]:
    return {"label": label, "change": value}


def subtotal(label: str) -> dict[str, Any]:
    return {"label": label, "subtotal": True}


TAXES = [change("Income tax", -620), change("Social security", -810), change("Child benefit", 250)]
PAY: dict[str, Any] = {"heading": "From gross to net", "unit": " €", "start": {"label": "Gross", "value": 4000}, "steps": TAXES, "total": {"label": "Net", "value": 2820}}
CLUB: dict[str, Any] = {   # below zero and across it
    "unit": " €", "start": {"label": "January balance", "value": 300}, "total": {"label": "December"},
    "steps": [change("New roof", -900), change("Donations", 450), subtotal("After the summer"), change("Party", -250), change("Grant", 700)],
}


def params_of(**params: Any) -> Any:
    return cls_of("waterfall").validate_params(params, Theme())


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "waterfall", "params": params, "beats": scene_beats or beats(None)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def built(project: Project, size: tuple[int, int], media: Path) -> Any:
    """The scene with every part in place, nothing played."""
    with frame(size, media):
        scene = registry.get("waterfall").cls(project.scene("s"), project, extensions.activate(project))
        scene.reveal = lambda *_, **__: None
        scene.finish = lambda: None
        scene.construct()
    return scene


# ----- params ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"total": {"label": "Net", "value": 2900}}, "total: value 2900 does not match 2820, the sum of start and steps"),
        ({"total": {"label": "Net", "value": 2820.01}}, "total: value 2820.01 does not match 2820,"),
        ({"steps": []}, "at least 1 item"),
        ({"steps": [change(f"s{i}", 1) for i in range(9)]}, "at most 8 items"),
        ({"steps": [{"label": "Tax"}]}, "'Tax' needs a change (a number) or subtotal: true"),
        ({"steps": [{**change("Tax", 1), "subtotal": True}]}, "'Tax' has change and subtotal: true"),
        ({"steps": [change("Tax", 0)]}, "'Tax': change is 0"),
        ({"start": {"label": "Gross", "value": 0}}, "start: value is 0"),
        ({"steps": [change(" ", 1)]}, "at least 1 character"),
        ({"steps": [change("Gross", 1)]}, "label 'Gross' is used twice"),
        ({"steps": [change("Net", 1)]}, "label 'Net' is used twice"),
        ({"highlight": "Tax"}, "highlight: 'Tax' is not one of the labels"),
        ({"value_format": "{:q}"}, "invalid number format"),
        (load_yaml("start: {label: Gross, value: 1:45}\n"), "1:45"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**{**PAY, **params})
    assert message in str(caught.value)


def test_sums_are_exact() -> None:
    assert running_totals(0.1, [0.2, None, -0.3]) == [Decimal("0.1"), Decimal("0.3"), Decimal("0.3"), 0]
    params_of(start={"label": "a", "value": 0.1}, steps=[change("b", 0.2)], total={"label": "c", "value": 0.3})


def test_bars() -> None:
    def spans(params: dict[str, Any]) -> list[tuple[float, float]]:
        return [(bar.start, bar.end) for bar in params_of(**params).bars()]

    assert spans(PAY) == [(0, 4000), (4000, 3380), (3380, 2570), (2570, 2820), (0, 2820)]
    assert spans(CLUB) == [(0, 300), (300, -600), (-600, -150), (0, -150), (-150, -400), (-400, 300), (0, 300)]


def test_value_texts() -> None:
    assert params_of(**PAY).value_texts() == ["4,000 €", "−620 €", "−810 €", "+250 €", "2,820 €"]
    debt = {"start": {"label": "a", "value": -500}, "steps": [change("b", 12.5)], "total": {"label": "c"}}
    assert params_of(**debt, unit=" a-b").value_texts() == ["−500.0 a-b", "+12.5 a-b", "−487.5 a-b"]
    assert params_of(**debt, value_format="${:,.0f}").value_texts()[0] == "−$500"


def test_changes_between_percentages_are_in_points() -> None:
    rate = {"start": {"label": "a", "value": 40}, "steps": [change("b", -5)], "total": {"label": "c"}}
    assert params_of(**rate, unit="%").value_texts() == ["40%", "−5 pp", "35%"]
    assert params_of(**rate, unit=" % of GDP", points_unit="p.p.").value_texts()[1] == "−5 p.p. of GDP"
    assert params_of(**rate, unit="%", points_unit="%").value_texts()[1] == "−5%"
    shares = {"start": {"label": "a", "value": 0.4}, "steps": [change("b", -0.05)], "total": {"label": "c"}}
    assert params_of(**shares, value_format="{:.0%}").value_texts() == ["40%", "−5 pp", "35%"]


def test_written_numbers_add_up_or_are_warned_about(caplog: pytest.LogCaptureFixture) -> None:
    def validated(**params: Any) -> list[str]:
        shown = params_of(start={"label": "a", "value": 10.126}, steps=[change("b", 1.126), subtotal("so far")], total={"label": "c"}, **params)
        cls_of("waterfall").validate_project(shown, None)
        return shown.value_texts()

    assert validated() == ["10.126", "+1.126", "11.252", "11.252"]   # with 2 decimals 10.13 + 1.13 = 11.25
    assert validated(value_format="{:.1f}") == ["10.1", "+1.1", "11.3", "11.3"] and "do not add up to 'so far'" in caplog.text


def test_targets_and_reveal_steps() -> None:
    cls = cls_of("waterfall")
    params = params_of(**{**PAY, "steps": [*TAXES, subtotal("Paid out")], "highlight": "Child benefit"})
    assert cls.target_names(params) == [
        "heading", "start", "step1", "step:Income tax", "step2", "step:Social security", "step3", "step:Child benefit", "step4", "step:Paid out", "total"]
    assert cls.reveal_steps(params) == [
        RevealStep("start"), RevealStep("step1", "fall"), RevealStep("step2", "fall"), RevealStep("step3", "rise"), RevealStep("step4"), RevealStep("total"),
        RevealStep("step3", closing=True)]
    assert cls.reveal_steps(params_of(**PAY, reveal="all")) == [RevealStep("total", "fall")]


# ----- the reveal ------------------------------------------------------------------------------------------


def test_each_beat_brings_one_bar_and_none_twice(make_project: Any, tmp_path: Path) -> None:
    plays: list[Any] = []
    params = {**PAY, "steps": TAXES[:2], "total": {"label": "Net"}}
    project = load(make_project, beats([{"reveal": "step2"}], None, None, None), **params)   # step 2 already in beat 1
    shown = list(played(project, tmp_path, plays.append).values())
    assert shown == [["heading", "start"], ["heading", "start", "step1", "step2"], ["heading", "start", "step1", "step2"], ["heading", "start", "step1", "step2", "total"]]
    assert len(plays) == 3   # beat 3 plays nothing


# ----- layout ----------------------------------------------------------------------------------------------


COSTS = ["Lohnsteuer", "Solidaritätszuschlag", "Kirchensteuer", "Krankenversicherung", "Rentenversicherung", "Pflegeversicherung", "Arbeitslosenversicherung"]
SCENES = {
    "pay": PAY, "club": CLUB,
    "ten": {**PAY, "heading": "Vom Brutto zum Netto", "total": {"label": "Nettogehalt"}, "steps": [*(change(label, -10.5 * i) for i, label in enumerate(COSTS, 1)), change("Kindergeld", 255)]},
}
FRAMES = {"wide": WIDE, "tall": TALL}
SLOW = [("ten", "wide"), ("ten", "tall"), ("club", "tall")]


@pytest.mark.parametrize(("name", "shape"), [("pay", "wide"), ("club", "wide"), *(pytest.param(*case, marks=pytest.mark.slow) for case in SLOW)])
def test_layout(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, shape: str) -> None:
    size = FRAMES[shape]
    scene = built(load(make_project, **SCENES[name]), size, tmp_path)
    assert all(safe_area_of(size).contains(target.mobject, tolerance=0.03) for target in scene.targets)
    drawn = [target.mobject for target in scene.targets if target.name != "heading"]
    bars, lines = [parts[1] for parts in drawn], [line for parts in drawn for line in parts[3:]]
    texts = [text for parts in drawn for text in (parts[0], parts[2])] + [target.mobject for target in scene.targets if target.name == "heading"]
    assert all(apart(text, other) for i, text in enumerate(texts) for other in [*texts[:i], *bars, *lines])
    assert len(lines) >= len(bars) - 1
    with frame(size, tmp_path):
        least = scene.text("H", size=readable_size()).height
    assert min(parts[0][0][0].height for parts in drawn) >= 0.97 * least and not caplog.records   # each label begins with a capital


@pytest.mark.parametrize(("size", "axis"), [(WIDE, 1), (TALL, 0)])
def test_each_bar_begins_where_the_one_before_ends(make_project: Any, tmp_path: Path, size: tuple[int, int], axis: int) -> None:
    params = {"start": {"label": "a", "value": 1000}, "steps": [change("b", -1400), change("c", 0.5), change("d", 900)], "total": {"label": "e"}}
    start, fall, tiny, rise, total = (target.mobject for target in built(load(make_project, **params), size, tmp_path).targets)

    def ends(parts: Any) -> tuple[float, float]:
        return parts[1].get_critical_point([-1, -1, 0])[axis], parts[1].get_critical_point([1, 1, 0])[axis]

    zero, top = ends(start)
    unit = (top - zero) / 1000
    assert ends(fall) == pytest.approx((zero - 400 * unit, top))
    assert ends(tiny)[1] - ends(tiny)[0] == pytest.approx(SHORTEST_BAR)
    assert ends(rise) == pytest.approx((zero - 399.5 * unit, zero + 500.5 * unit))
    assert ends(total) == pytest.approx((zero, zero + 500.5 * unit))
    for parts, level in ((fall, top), (tiny, zero - 400 * unit), (rise, zero - 399.5 * unit), (total, zero + 500.5 * unit)):
        assert all(line.get_center()[axis] == pytest.approx(level) for line in parts[3:])


@pytest.mark.slow
def test_labels_that_cannot_be_readable_are_warned_about(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    steps = [change(f"{i} " + "a label that goes on and on " * 4, 1) for i in range(8)]
    scene = built(load(make_project, **{**PAY, "steps": steps, "total": {"label": "Net"}}), WIDE, tmp_path)
    assert all(safe_area_of(WIDE).contains(target.mobject, tolerance=0.03) for target in scene.targets)
    assert "scene 's': the texts of the 10 bars do not fit this frame at the readable size" in caplog.text


# ----- rendering -------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_the_highlight_dims_the_others_and_paints_the_bar(make_project: Any, tmp_path: Path) -> None:
    scene = render(load(make_project, beats(None, None), **PAY, highlight="Income tax"), "s", tmp_path / "media", (160, 90))
    first, chosen = (scene.find_targets(name)[0].mobject for name in ("start", "step1"))
    assert chosen[1].get_fill_color().to_hex() == scene.theme.color("highlight").upper() and chosen[1].get_fill_opacity() == 1
    assert first[1].get_fill_opacity() == pytest.approx(scene.dimmed_opacity)
    assert first[1].get_fill_color().to_hex() == scene.theme.color("primary").upper()
