"""Step 25 scene types: ``stat`` (a big number counting up, label, context, comparison) and
``chapter`` (a section divider), at 16:9 and 9:16."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from manim import Text

from conftest import minimal_config
from test_actions import beats, laid_out, project_with
from test_builtin_scenes import cls_of, expected_duration, render_scene
from test_schema import errors
from vidgen import extensions, registry, schema
from vidgen.cli import check_project
from vidgen.project import Project
from vidgen.layout import honest_decimals, needed_decimals
from vidgen.number_marks import NumberMarks
from vidgen.scenes.key_number import MINUS, format_number
from vidgen.theme import Theme

FPS = 5
NARRATION = {"pad": 0.2, "words_per_second": 4.0}
TWO = [{"text": "one two three four five six"}, {"text": "seven eight nine ten"}]


# ----- formatting ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((1234567, 0), "1,234,567"),
        ((1234567, 0, NumberMarks(".", "")), "1234567"),
        ((1234567.25, 2, NumberMarks(".", " ")), "1 234 567.25"),
        ((-12345.6, 1, NumberMarks(",", ".")), f"{MINUS}12.345,6"),
        ((-0.004, 2), "0.00"),            # no "minus zero"
        ((0.5, 0), "0"),
        ((3, 2, NumberMarks(".", "'")), "3.00"),
    ],
)
def test_format_number(args: tuple, expected: str) -> None:
    assert format_number(*args) == expected


def test_needed_decimals() -> None:
    assert needed_decimals([3, 4.0]) == 0
    assert needed_decimals([1, 2.5, 0.25]) == 2
    assert needed_decimals([0.123456]) == 2
    assert needed_decimals([0.123456], most=4) == 4


@pytest.mark.parametrize(
    ("values", "difference", "expected"),
    [
        ([99.999], None, 3),            # not a false whole number
        ([0.004], None, 3),             # not a false zero
        ([0.0004999996], None, 4),      # 3 decimals write 0.000
        ([0.125, 0.121], None, 3),      # not a false equality
        ([0.126, 0.124], None, 3),      # as written
        ([0.0625, 3], None, 4),
        ([0.12601, 0.124], None, 2),
        ([0.12601, 0.12401], 0.002, 3),   # the difference is not a false zero
        ([0.1 + 0.2], None, 1),
        ([0.1 + 0.2, 0.3], None, 1),
        ([1e-9], None, 0),
        ([0.123456], None, 2),
        ([3, 12], -9, 0),
    ],
)
def test_honest_decimals(values: list[float], difference: float | None, expected: int) -> None:
    assert honest_decimals(values, difference) == expected


def test_honest_decimals_misleads_least_when_the_limit_is_too_low() -> None:
    assert honest_decimals([0.5, 0.004, 0.00001]) == 5
    assert honest_decimals([0.5, 0.004, 0.00001], most=4) == 3
    assert honest_decimals([99.99999], most=4) == 0


def stat_of(params: dict[str, Any]) -> Any:
    """A ``stat`` scene with only its params set (enough for the formatting methods)."""
    cls = cls_of("stat")
    stat = cls.__new__(cls)
    stat.params = cls.validate_params(params, Theme())
    return stat


@pytest.mark.parametrize(
    ("params", "written", "change"),
    [
        ({"value": 0.125, "comparison": 0.121}, ("0.125", "0.121"), ("+0.004", 1)),
        ({"value": 1.125, "comparison": 0.0625}, ("1.1250", "0.0625"), ("+1.0625", 1)),
        ({"value": 3.14159, "comparison": 0.125}, ("3.14", "0.12"), ("+3.02", 1)),
        ({"value": 0.1 + 0.2, "comparison": 0.3}, ("0.3", "0.3"), ("0.0", 0)),
        ({"value": 1.0000001, "comparison": 1}, ("1", "1"), ("0", 0)),
        ({"value": 0.125, "decimals": 2, "comparison": 0.121}, ("0.12", "0.12"), ("+0.00", 1)),
        ({"value": 10003, "comparison": {"value": 10000, "delta": "percent"}}, ("10,003", "10,000"), ("+0.03%", 1)),
        ({"value": 119, "comparison": {"value": 100, "delta": "percent"}}, ("119", "100"), ("+19%", 1)),
        ({"value": 73, "suffix": "%", "comparison": 44}, ("73%", "44%"), ("+29 pp", 1)),
        ({"value": 44, "unit": "%", "comparison": {"value": 73, "points_unit": "p.p."}}, ("44 %", "73 %"), (f"{MINUS}29 p.p.", -1)),
        ({"value": 73, "suffix": "%", "comparison": 73}, ("73%", "73%"), ("0 pp", 0)),
        ({"value": 75, "suffix": "%", "comparison": {"value": 50, "delta": "percent"}}, ("75%", "50%"), ("+50%", 1)),
        ({"value": 12, "unit": "ms", "comparison": 18}, ("12 ms", "18 ms"), (f"{MINUS}6 ms", -1)),
    ],
)
def test_stat_writes_no_false_value(params: dict[str, Any], written: tuple[str, str], change: tuple[str, int]) -> None:
    stat = stat_of(params)
    assert (stat.written(stat.params.value), stat.written(stat.params.comparison.value)) == written
    text, _, direction = stat.change()
    assert (text, direction) == change


@pytest.mark.parametrize(
    ("value", "other", "expected"),
    [
        (0.2, 100, f"{MINUS}99.8%"), (199.96, 100, "+99.96%"), (200.4, 100, "+100.4%"), (200.5, 100, "+101%"),
        (200, 100, "+100%"), (0, 100, f"{MINUS}100%"), (0, -100, "+100%"), (2.2, 1.1, "+100%"),
        (3e-10, 0.5, f"{MINUS}99.9999999%"),
        (0.30000000000000004, 0.15, "+100%"), (0.30000000000000004, 0.3, "0.0%"),   # float noise
        (12.9, 5, "+158%"), (1, 1e-20, "+10" + 7 * ",000" + "%"), (100.00001, 100, "+0.00001%"),
    ],
)
def test_stat_writes_no_false_percent(value: float, other: float, expected: str) -> None:
    assert stat_of({"value": value, "comparison": {"value": other, "delta": "percent"}}).change()[0] == expected


def test_stat_percent_has_the_number_marks_of_the_video(monkeypatch: pytest.MonkeyPatch) -> None:
    stat = stat_of({"value": 0.2, "comparison": {"value": 100, "delta": "percent"}})
    monkeypatch.setattr(stat, "marks", lambda: NumberMarks(",", "."))
    assert stat.change()[0] == f"{MINUS}99,8%"


@pytest.mark.parametrize(
    ("params", "written"),
    [
        ({"prefix": "$"}, f"{MINUS}$1,200"),
        ({"prefix": "$", "suffix": "k", "unit": "a year"}, f"{MINUS}$1,200k a year"),
        ({"prefix": "T = "}, f"T = {MINUS}1,200"),
    ],
)
def test_stat_writes_the_minus_before_a_currency(params: dict[str, Any], written: str) -> None:
    stat = stat_of({"value": -1200, "comparison": -1200, **params})
    assert stat.written(stat.params.comparison.value) == written


def test_stat_draws_the_minus_before_a_currency() -> None:
    stat = stat_of({"value": -1200, "prefix": "$", "suffix": "k"})
    stat.text = lambda text, **_: Text(text)
    assert stat.value_line(-1200, 40)[0].original_text == f"{MINUS}$1,200k"


def test_stat_writes_no_false_whole_number() -> None:
    stat = stat_of({"value": 99.999, "suffix": "%"})
    assert stat.written(stat.params.value) == "99.999%"


@pytest.mark.parametrize(
    ("params", "written"),
    [
        ({"value": 1.6e-19, "unit": "C"}, "1.6 × 10⁻¹⁹ C"),
        ({"value": 1.6e-19, "decimal_mark": ",", "thousands": "."}, "1,6 × 10⁻¹⁹"),
        ({"value": -5e-7}, f"{MINUS}5 × 10⁻⁷"),
        ({"value": 9.99999999e-10}, "1 × 10⁻⁹"),
        ({"value": 5e-324}, "5 × 10⁻³²⁴"),
        ({"value": 2.5e-6}, "2.5 × 10⁻⁶"),    # 6 decimals would write 0.000003
        ({"value": 1e-6}, "0.000001"),
        ({"value": 0.00016}, "0.00016"),
        ({"value": 0.015}, "0.015"),
        ({"value": 1.6e-19, "decimals": 2}, "0.00"),
    ],
)
def test_stat_writes_very_small_values_as_powers_of_ten(params: dict[str, Any], written: str) -> None:
    stat = stat_of(params)
    assert stat.written(stat.params.value) == written


def test_stat_writes_a_plain_value_plainly_beside_a_far_smaller_one() -> None:
    stat = stat_of({"value": 0.0005, "comparison": 3e-9})
    assert (stat.written(0.0005), stat.comparison_text(), stat.change()[0]) == ("0.0005", "3 × 10⁻⁹", "+0.0005")
    near = stat_of({"value": 1e-5, "comparison": 2.5e-6})   # one power of ten for both
    assert (near.written(1e-5), near.comparison_text()) == ("1.00 × 10⁻⁵", "0.25 × 10⁻⁵")


def test_stat_counts_with_one_power_of_ten() -> None:
    stat = stat_of({"value": 1.6e-19})
    assert [stat.number(v) for v in (0.0, 0.8e-19)] == ["0.0 × 10⁻¹⁹", "0.8 × 10⁻¹⁹"]


@pytest.mark.parametrize(
    ("value", "comparison", "written", "change"),
    [
        (3e-9, 2e-9, "2 × 10⁻⁹", ("+1 × 10⁻⁹", 1)),
        (3e-9, {"value": 2e-9, "delta": "percent"}, "2 × 10⁻⁹", ("+50%", 1)),
        (3e-9, 3e-9, "3 × 10⁻⁹", ("0 × 10⁻⁹", 0)),
        (3e-9, 2e-12, "2 × 10⁻¹²", ("+2.998 × 10⁻⁹", 1)),    # too far apart for one power of ten
        (3e-9, 0.5, "0.5", (f"{MINUS}0.5", -1)),
        (3e-9, 0, "0", ("+3 × 10⁻⁹", 1)),
        (0, 3e-9, "3 × 10⁻⁹", (f"{MINUS}3 × 10⁻⁹", -1)),
        (0.5, 1e-9, "1 × 10⁻⁹", ("+0.5", 1)),
        (3e-6, 2.5e-6, "2.5 × 10⁻⁶", ("+0.5 × 10⁻⁶", 1)),
        (3e-6, 2e-6, "0.000002", ("+0.000001", 1)),
    ],
)
def test_stat_compares_very_small_values(value: float, comparison: Any, written: str, change: tuple[str, int]) -> None:
    stat = stat_of({"value": value, "comparison": comparison})
    assert stat.comparison_text() == written
    text, _, direction = stat.change()
    assert (text, direction) == change


def test_stat_does_not_count_down_to_a_very_small_value_from_far_above() -> None:
    assert not stat_of({"value": 1e-9, "count_from": 5}).counts()
    assert stat_of({"value": 1e-9, "count_from": 5e-7}).counts()
    assert stat_of({"value": 0.001, "count_from": 5}).counts()


def test_stat_unit_stands_on_the_baseline_of_the_power_of_ten() -> None:
    stat = stat_of({"value": 5e-19, "unit": "H"})
    stat.text = lambda text, size, **_: Text(text, font="Inter", font_size=size)
    number, unit = stat.value_line(5e-19, 300)
    assert number.width > 3 * number.height   # large text is not wrapped at its spaces
    assert unit.get_bottom()[1] == pytest.approx(number[2].get_bottom()[1], abs=0.03)   # the 1 of 10


# ----- params ------------------------------------------------------------------------------------


def test_stat_is_laid_out_with_its_final_value(make_project) -> None:
    """``carry:`` moves its copy into the target as laid out, without the count."""
    scene = laid_out(project_with(make_project, [{"id": "s", "type": "stat", "params": {"value": 4.2}, "beats": beats(None)}]), "s")
    assert scene.find_targets("value")[0].mobject[0].original_text == "4.2"


def test_stat_params_and_comparison_shorthand() -> None:
    p = cls_of("stat").validate_params({"value": 3, "comparison": 12}, Theme())
    assert (p.comparison.value, p.comparison.kind, p.comparison.delta, p.comparison.better) == (12, "versus", "difference", "higher")
    p = cls_of("stat").validate_params({"value": 3, "comparison": {"value": 1.5, "kind": "before", "better": "lower"}}, Theme())
    assert p.comparison.kind == "before" and p.comparison.better == "lower"


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"value": 1, "comparison": {"value": 0, "delta": "percent"}}, "delta: percent needs a non-zero value"),
        ({"value": 1, "thousands": ".", "decimal_mark": "."}, "thousands and decimal_mark are both '.'"),
        ({"value": 1, "thousands": "1"}, "cannot be digits"),
        ({"value": 1, "decimals": 7}, "less than or equal to 6"),
        ({"value": 1, "comparison": {"value": 2, "colour": "red"}}, "Extra inputs are not permitted"),
        ({"value": 1, "good_color": "grean"}, "unknown theme color 'grean'"),
        ({"value": 1, "icon": "no-such-icon"}, "unknown icon"),
        ({"label": "x"}, "value"),
    ],
)
def test_stat_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception, match=message):
        cls_of("stat").validate_params(params, Theme())


def test_chapter_number_text() -> None:
    def text(**params: Any) -> str | None:
        return cls_of("chapter").validate_params({"title": "T", **params}, Theme()).number_text()

    assert text(number=2) == "02"
    assert text(number=2, number_format="{}") == "2"
    assert text(number=3, number_format="Part {}") == "Part 3"
    assert text(number="II") == "II"
    assert text() is None and text(number="") is None


@pytest.mark.parametrize(
    ("params", "message"),
    [({"title": ""}, "at least 1 character"), ({"title": "T", "number_format": "{:d"}, "invalid number format"), ({"number": 1}, "title")],
)
def test_chapter_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception, match=message):
        cls_of("chapter").validate_params(params, Theme())


@pytest.mark.slow
def test_schema_accepts_a_number_or_a_mapping_as_comparison() -> None:
    with registry.isolated():
        extensions.load_builtins()
        doc = schema.config_schema(registry.all(), [Theme()])
    scene = {"id": "s", "type": "stat", "duration": 2}
    for comparison in (12, {"value": 12, "kind": "before", "delta": "percent"}):
        config = minimal_config(scenes=[{**scene, "params": {"value": 3, "comparison": comparison}}])
        assert errors(doc, config) == []
    bad = minimal_config(scenes=[{**scene, "params": {"value": 3, "comparison": {"value": 1, "kind": "after"}}}])
    assert errors(doc, bad)


def test_validate_reports_bad_stat_and_chapter_params(make_project) -> None:
    root = make_project(minimal_config(scenes=[
        {"id": "a", "type": "stat", "params": {"value": 1, "comparison": {"value": 0, "delta": "percent"}}, "duration": 2},
        {"id": "b", "type": "chapter", "params": {"title": "T", "number_color": "nope"}, "duration": 2},
    ]))
    problems = check_project(Project.load(root))
    assert problems[0].startswith("scenes[0].params.comparison: delta: percent needs a non-zero value")
    assert problems[1].startswith("scenes[1].params.number_color: unknown theme color 'nope'")


# ----- rendering ---------------------------------------------------------------------------------

STATS: dict[str, dict[str, Any]] = {
    "plain": {"value": 73, "suffix": "%"},
    "full": {"value": 1234567, "prefix": "$", "label": "saved per year", "context": "Finance report 2025", "icon": "banknote",
             "comparison": {"value": 2100000, "kind": "before", "delta": "percent", "better": "lower", "label": "last year"}},
    "unit": {"value": 12.5, "unit": "ms", "label": "median latency", "thousands": " ", "decimal_mark": ",", "comparison": 18},
    "long": {"value": 98765432.1, "decimals": 1, "unit": "requests", "label": "served in the first month of a deliberately long label that wraps",
             "comparison": {"value": 98765432.1, "delta": "difference", "label": "the same as before, a long comparison line"}},
    "tiny": {"value": 1.6e-19, "unit": "C", "label": "charge of an electron", "comparison": {"value": 3.2e-19, "label": "for two electrons, a long comparison"}},
    "fade": {"value": 42, "count": False, "label": "no count"},
}
CHAPTERS: dict[str, dict[str, Any]] = {
    "numbered": {"number": 2, "title": "Results", "subtitle": "What the benchmark shows", "icon": "chart-line"},
    "bare": {"title": "Why parameters matter"},
    "text_number": {"number": "Part II", "title": "Training at scale on a single small GPU and what it costs", "rule": False},
    "icon_only": {"icon": "rocket", "title": "Launch", "subtitle": "Going live"},
}


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Project:
    root = tmp_path_factory.mktemp("stat_chapter")
    scenes = [{"id": f"stat_{k}", "type": "stat", "params": v, "beats": TWO} for k, v in STATS.items()]
    scenes += [{"id": f"chapter_{k}", "type": "chapter", "params": v, "beats": TWO} for k, v in CHAPTERS.items()]
    scenes += [
        {"id": "stat_one", "type": "stat", "params": STATS["full"], "beats": TWO[:1]},
        {"id": "stat_silent", "type": "stat", "params": STATS["unit"], "duration": 2.5},
        {"id": "stat_many", "type": "stat", "params": STATS["plain"], "beats": TWO + TWO},
        # chapters must not repeat: the same card, numbered on
        {"id": "chapter_silent", "type": "chapter", "params": {**CHAPTERS["numbered"], "number": 3, "title": "Results, silent"}, "duration": 2.5},
        {"id": "chapter_one", "type": "chapter", "params": {**CHAPTERS["numbered"], "number": 4, "title": "Results, one beat"}, "beats": TWO[:1]},
    ]
    data = minimal_config(scenes=scenes, narration=NARRATION)
    (root / "video.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return Project.load(root)


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


SIZES = [(160, 90), (90, 160)]


@pytest.mark.render
@pytest.mark.parametrize("size", SIZES, ids=["landscape", "portrait"])
@pytest.mark.parametrize("scene_id", [f"stat_{k}" for k in STATS] + [f"chapter_{k}" for k in CHAPTERS]
                         + ["stat_one", "stat_silent", "stat_many", "chapter_silent", "chapter_one"])
@pytest.mark.slow
def test_renders_within_the_frame_and_the_beats(project: Project, media: Path, scene_id: str, size: tuple[int, int]) -> None:
    scene, duration, portrait = render_scene(project, scene_id, media, *size)
    assert portrait == (size[1] > size[0])
    assert duration == pytest.approx(expected_duration(scene), abs=1.5 / FPS)
    assert sorted(n for t in scene.targets for n in t.names) == sorted(type(scene).target_names(scene.params))
    area = scene.safe_area
    for t in scene.targets:
        assert area.contains(t.mobject, tolerance=0.02), f"{t.name} leaves the safe area"
    busy = scene.beat_busy
    for b in scene.beats:  # nothing runs past the narration (+ pad)
        assert busy[b.id] <= scene.beat_duration(b) + scene.pad + 1e-6
    assert scene.mobjects == []  # faded out


def value_text(scene: Any) -> str:
    """The number line as written (number text + unit)."""
    line = scene.find_targets("value")[0].mobject
    return " ".join(part.original_text for part in line)


@pytest.mark.slow
@pytest.mark.render
def test_stat_counts_to_the_formatted_value(project: Project, media: Path) -> None:
    scene, *_ = render_scene(project, "stat_unit", media, 160, 90)
    assert value_text(scene) == "12,5 ms"
    assert scene.change() == (f"{MINUS}5,5 ms", "accent", -1)   # lower, but higher is better
    # the count, replayed: half-way it shows a number between start and end, with the same format
    (count,) = scene.entrance("value")
    count.begin()
    count.interpolate(0.5)
    middle = float(value_text(scene).split()[0].replace(",", "."))
    assert 0 < middle < 12.5 and value_text(scene).endswith(" ms")
    count.interpolate(1.0)
    assert value_text(scene) == "12,5 ms"


@pytest.mark.render
@pytest.mark.slow
def test_stat_before_comparison_counts_from_the_old_value(project: Project, media: Path) -> None:
    scene, *_ = render_scene(project, "stat_full", media, 160, 90)
    assert scene.start_value() == 2100000
    assert scene.change() == (f"{MINUS}41%", "tertiary", -1)    # better: lower -> good
    (count,) = scene.entrance("value")
    count.begin()
    count.interpolate(0.02)
    assert value_text(scene).startswith("$2,") and value_text(scene) != "$2,100,000"
    assert scene.written(2100000) == "$2,100,000"


@pytest.mark.render
@pytest.mark.slow
def test_stat_reveal_steps_follow_the_beats(project: Project, media: Path) -> None:
    """Beat 1: icon, value, label; beat 2: comparison and context; one beat: all in beat 1."""
    for scene_id, second in (("stat_full", "stat_full_b2"), ("stat_one", "stat_one_b1")):
        scene, *_ = render_scene(project, scene_id, media, 160, 90)
        plays = [p for p in scene.play_log if not p.wait and p.beat is not None]
        first = scene.beats[0].id
        assert plays[0].beat == first and "UpdateFromAlphaFunc" in plays[0].animations[0]
        assert plays[1].beat == second


@pytest.mark.render
@pytest.mark.slow
def test_stat_without_count_or_change_fades_in(project: Project, media: Path) -> None:
    scene, *_ = render_scene(project, "stat_fade", media, 160, 90)
    assert "UpdateFromAlphaFunc" not in " ".join(a for p in scene.play_log for a in p.animations)
    scene, *_ = render_scene(project, "stat_long", media, 160, 90)
    assert scene.change() == ("0.0 requests", "dim", 0)        # no change: neutral, no arrow
    chip = scene.find_targets("comparison")[0].mobject[0]
    assert len(chip) == 2   # pill + delta text, no arrow


@pytest.mark.render
@pytest.mark.parametrize("size", SIZES, ids=["landscape", "portrait"])
@pytest.mark.slow
def test_chapter_layouts(project: Project, media: Path, size: tuple[int, int]) -> None:
    scene, *_ = render_scene(project, "chapter_numbered", media, *size)
    number = scene.find_targets("number")[0].mobject
    title = scene.find_targets("title")[0].mobject
    icon = scene.find_targets("icon")[0].mobject
    if size[0] > size[1]:  # side by side: icon over number, title right of them
        assert title.get_left()[0] > number.get_right()[0] + 0.5
        assert icon.get_bottom()[1] > number.get_top()[1] - 0.05
    else:                 # stacked: icon, number, title top to bottom, centred
        assert icon.get_bottom()[1] > number.get_top()[1] - 0.05 > title.get_top()[1]
        assert abs(title.get_x() - number.get_x()) < 0.05
    plays = [p for p in scene.play_log if not p.wait]
    assert plays[0].beat == "chapter_numbered_b1" and plays[1].beat == "chapter_numbered_b2"   # subtitle in beat 2
    scene, *_ = render_scene(project, "chapter_one", media, *size)
    assert [p.beat for p in scene.play_log if not p.wait][:1] == ["chapter_one_b1"]
    assert len([p for p in scene.play_log if not p.wait and p.beat is not None]) == 1   # all in beat 1


@pytest.mark.slow
@pytest.mark.render
def test_chapter_without_rule_never_draws_it(project: Project, media: Path) -> None:
    scene, *_ = render_scene(project, "chapter_text_number", media, 160, 90)
    assert "Create" not in scene.play_log[0].animations[0] and "GrowFromCenter" not in scene.play_log[0].animations[0]
    scene, *_ = render_scene(project, "chapter_bare", media, 160, 90)
    assert "GrowFromCenter" in scene.play_log[0].animations[0]   # stacked: the short rule grows
