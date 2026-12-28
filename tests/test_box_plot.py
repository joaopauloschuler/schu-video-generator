"""Scene type ``box_plot``: validation, the numbers of a box, targets, the reveal, where the parts are
drawn, the layout in each frame, and one tiny render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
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
from vidgen.charts import mix_colors
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.scenes.box_plot import NARROWEST_BOX, BoxNumbers, box_numbers
from vidgen.theme import Theme
from vidgen.yamlload import load_yaml

SUMMARY = {"min": 1, "q1": 2, "median": 2, "q3": 5, "max": 9}
VAN = {"name": "Van", "values": [22, 25, 28, 30, 31, 33, 35, 36, 38, 41, 44, 48, 95, 12]}
BIKE = {"name": "Bike", "values": [14, 15, 17, 18, 19, 20, 22]}
TIMES: dict[str, Any] = {"title": "Delivery times", "x_label": "minutes", "groups": [VAN, BIKE]}


def group(name: str, count: int) -> dict[str, Any]:
    return {"name": name, "values": list(range(count))}


def summary(name: str, **changes: float) -> dict[str, Any]:
    return {"name": name, "summary": {**SUMMARY, **changes}}


def params_of(**params: Any) -> Any:
    return cls_of("box_plot").validate_params(params, Theme())


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "box_plot", "params": params, "beats": scene_beats or beats(None)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def built(project: Project, size: tuple[int, int], media: Path) -> Any:
    """The scene with every part in place, nothing played; ``scene.parts`` are its groups."""
    with frame(size, media):
        scene = registry.get("box_plot").cls(project.scene("s"), project, extensions.activate(project))
        scene.reveal = lambda *_, **__: None
        scene.finish = lambda: None
        scene.parts, draw = [], scene._group
        scene._group = lambda *args: scene.parts.append(draw(*args)) or scene.parts[-1]
        scene.construct()
    return scene


# ----- params ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"groups": []}, "at least 1 item"),
        ({"groups": [group(f"g{i}", 5) for i in range(9)]}, "at most 8 items"),
        ({"groups": [group("A", 3)]}, "group 'A' has 3 values; a box needs at least 5 (or give a summary)"),
        ({"groups": [group("A", 1)]}, "group 'A' has 1 value; a box"),
        ({"groups": [group("A", 1001)]}, "at most 1000 items"),
        ({"groups": [{"name": "A"}]}, "group 'A' needs values (a list of numbers) or a summary"),
        ({"groups": [{**VAN, **summary("Van")}]}, "group 'Van' has both; give it values"),
        ({"groups": [group(" ", 5)]}, "at least 1 character"),
        ({"groups": [VAN, VAN]}, "groups: name 'Van' is used twice"),
        ({"groups": [VAN, summary("B")]}, "'Van' has values and 'B' a summary, so their whiskers would mean different things"),
        ({"groups": [summary("B", median=6)]}, "group 'B': summary median (6) is larger than q3 (5)"),
        ({"groups": [summary("B", max=4.5)]}, "group 'B': summary q3 (5) is larger than max (4.5)"),
        ({"groups": [summary("B")], "show_points": True}, "show_points needs groups with values"),
        ({"groups": [summary("B")], "quartiles": "inclusive"}, "quartiles needs groups with values"),
        ({"groups": [group("A", 201)], "show_points": True}, "show_points draws at most 200 values per group; group 'A' has 201"),
        ({"highlight": "Boat"}, "highlight: 'Boat' is not one of the labels"),
        ({"value_format": "{:q}"}, "invalid number format"),
        (load_yaml("groups: [{name: A, values: [1, 2, 3, 4, 1:45]}]\n"), "1:45"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**{**TIMES, **params})
    assert message in str(caught.value)


def test_quartiles_of_both_methods() -> None:
    eight = [8, 3, 1, 2, 5, 4, 7, 6]
    assert box_numbers(eight) == BoxNumbers(1, 2.75, 4.5, 6.25, 8)
    assert box_numbers(eight, "exclusive") == BoxNumbers(1, 2.25, 4.5, 6.75, 8)
    assert params_of(groups=[{"name": "A", "values": eight}], quartiles="exclusive").boxes()[0].q3 == 6.75


@pytest.mark.parametrize(("method", "numpy_method"), [("inclusive", "linear"), ("exclusive", "weibull")])
def test_quartiles_and_outliers_agree_with_numpy(method: Any, numpy_method: Any) -> None:
    rng = np.random.default_rng(7)
    for scale in (1e-300, 1e-9, 1.0, 1e12, 1e300):
        for count in range(5, 40):
            values = np.round(rng.standard_cauchy(count), 2)   # negative values, far outliers
            box = box_numbers([float(value) for value in values * scale], method)
            q1, median, q3 = np.percentile(values, [25, 50, 75], method=numpy_method)
            assert np.array(box[1:4]) / scale == pytest.approx([q1, median, q3])
            beyond = np.maximum(q1 - values, values - q3) - 1.5 * (q3 - q1)
            if np.abs(beyond).min() < 1e-9:   # on the limit, where floats do not decide
                continue
            near = values[beyond < 0]
            assert (box.low / scale, box.high / scale) == pytest.approx((min(q1, near.min()), max(q3, near.max())))
            assert np.array(box.outliers) / scale == pytest.approx(np.sort(values[beyond > 0]))


def test_whiskers_and_outliers() -> None:
    assert box_numbers([1, 2, 3, 4, 5, 6, 100, 101]) == BoxNumbers(1, 2.75, 4.5, 29.5, 29.5, (100, 101))   # 6 lies inside the box
    assert box_numbers([-101, -100, -6, -5, -4, -3, -2, -1]) == BoxNumbers(-29.5, -29.5, -4.5, -2.75, -1, (-101, -100))
    assert box_numbers([0.1, 0.1, 0.2, 0.3, 0.6]).outliers == ()   # 0.6 is exactly 1.5 box lengths away, in floats a little more
    assert box_numbers([5] * 6) == BoxNumbers(5, 5, 5, 5, 5)
    assert box_numbers([5] * 6 + [9, 2]) == BoxNumbers(5, 5, 5, 5, 5, (2, 9))


def test_a_summary_is_drawn_as_given() -> None:
    assert params_of(groups=[summary("A", max=900)]).boxes() == [BoxNumbers(1, 2, 2, 5, 900)]


def test_targets_and_reveal_steps() -> None:
    cls = cls_of("box_plot")
    params = params_of(**TIMES, highlight="Bike")
    assert cls.target_names(params) == [
        "title", "box1", "box:Van", "median1", "median:Van", "outliers1", "outliers:Van", "box2", "box:Bike", "median2", "median:Bike"]
    assert cls.reveal_steps(params) == [RevealStep("box1"), RevealStep("box2"), RevealStep("box2", closing=True)]
    assert cls.reveal_steps(params_of(**TIMES, reveal="all")) == [RevealStep("box2")]


# ----- the reveal ------------------------------------------------------------------------------------------


def test_each_beat_brings_a_group_and_an_action_its_outliers(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, beats(None, [{"reveal": "outliers1"}], None), **TIMES, explain=True)
    assert list(played(project, tmp_path).values()) == [
        ["title", "median1", "box1"], ["title", "median1", "box1", "median2", "box2"], ["title", "median1", "outliers1", "box1", "median2", "box2"]]


# ----- layout ----------------------------------------------------------------------------------------------


SUBJECTS = ["Mathematics", "Physics", "Chemistry", "Biology", "History", "Geography", "Music", "Sport"]
SCENES = {
    "times": {**TIMES, "explain": True},
    "eight": {"title": "Eight", "explain": True, "show_points": True, "groups": [{"name": name, "values": [i, *range(40 + i, 80 + 3 * i)]} for i, name in enumerate(SUBJECTS)]},
    "crowded": {"explain": True, "unit": " US$", "groups": [{"name": "Companies in the retail trade", "values": [n * 10**8 for n in (1, 2, 3, 4, 5, 6, 39)]}]},
    "summary": {"explain": True, "groups": [summary("Nurses in public hospitals and clinics"), summary("Software developers", min=-9)]},
}
FRAMES = {"wide": WIDE, "tall": TALL}
FAST = [("times", "wide"), ("crowded", "tall")]
SLOW = [(name, shape) for name in SCENES for shape in FRAMES if (name, shape) not in FAST]


@pytest.mark.parametrize(("name", "shape"), [*FAST, *(pytest.param(*case, marks=pytest.mark.slow) for case in SLOW)])
def test_layout(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, name: str, shape: str) -> None:
    size = FRAMES[shape]
    scene = built(load(make_project, **SCENES[name]), size, tmp_path)
    assert all(safe_area_of(size).contains(target.mobject, tolerance=0.03) for target in scene.targets)
    explained = scene.parts[0]
    notes = [*explained.notes, *explained.median.mobject[1:2], *(explained.outliers.mobject[1:2] if explained.outliers else [])]
    assert len(notes) == (4 if explained.outliers else 3)
    texts = [parts.name for parts in scene.parts] + [note[0] for note in notes] + [target.mobject for target in scene.targets if target.name == "title"]
    drawn = [mob for parts in scene.parts for mob in (parts.box, *parts.whiskers, *([parts.outliers.outline] if parts.outliers else []))]
    assert all(apart(text, other) for i, text in enumerate(texts) for other in [*texts[:i], *drawn])
    assert all(apart(a.box, b.box) for a, b in zip(scene.parts, scene.parts[1:]))
    with frame(size, tmp_path):
        least = scene.text("H", size=readable_size()).height
    assert min(parts.name[1][0][0].height for parts in scene.parts) >= 0.97 * least and not caplog.records   # each name begins with a capital


@pytest.mark.parametrize("size", [WIDE, TALL])
def test_the_parts_lie_at_their_values(make_project: Any, tmp_path: Path, size: tuple[int, int]) -> None:
    groups = [{"name": "A", "values": [-20, 1, 2, 3, 4, 5, 6, 7, 8]}, {"name": "B", "values": [5] * 6}]
    spread, equal = built(load(make_project, groups=groups, show_points=True), size, tmp_path).parts
    dot, box = spread.outliers.outline, spread.box
    unit = (spread.median.outline.get_x() - dot.get_x()) / 24   # the median is 4
    zero = dot.get_x() + 20 * unit
    assert (box.get_left()[0], box.get_right()[0]) == pytest.approx((zero + 2 * unit, zero + 6 * unit))
    assert [line.get_x() for line in spread.whiskers[1::2]] == pytest.approx([zero + unit, zero + 8 * unit])
    assert len(spread.points.get_subpaths()) == 8   # the outlier is not drawn twice
    assert box.get_bottom()[1] < spread.points.get_bottom()[1] and spread.points.get_top()[1] < box.get_top()[1]
    assert equal.box.width == pytest.approx(NARROWEST_BOX) and equal.box.get_x() == pytest.approx(zero + 5 * unit) and len(equal.whiskers) == 0


def test_no_label_names_a_whisker_that_the_narrow_box_hides(make_project: Any, tmp_path: Path) -> None:
    groups = [{"name": "A", "values": [5, 5.1, 5.2, 5.3, 5.4]}, {"name": "B", "values": [1, 20, 50, 80, 100]}]
    narrow = built(load(make_project, groups=groups, explain=True), WIDE, tmp_path).parts[0]
    assert len(narrow.whiskers) == 0 and len(narrow.notes) == 1   # the quartiles


@pytest.mark.slow
def test_names_that_cannot_be_readable_are_warned_about(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    groups = [summary(f"{i} " + "a name that goes on and on " * 5) for i in range(8)]
    scene = built(load(make_project, title="T", groups=groups), WIDE, tmp_path)
    assert all(safe_area_of(WIDE).contains(target.mobject, tolerance=0.03) for target in scene.targets)
    assert "scene 's': the names of the 8 groups do not fit this frame at the readable size" in caplog.text


def test_a_highlight_keeps_the_median_and_the_texts_readable(make_project: Any, tmp_path: Path) -> None:
    scene = built(load(make_project, **TIMES, explain=True), WIDE, tmp_path)
    van, edge = scene.parts[0], scene.parts[0].name[0]
    colors = van.row.recolor(lambda _: "#FFFFFF")
    fill, stroke = colors[id(van.box)]
    assert fill.max() < 0.6 and stroke.min() == 1
    assert all(id(glyph) in colors for note in (van.median, van.outliers) for glyph in note.mobject[1][0])
    assert colors[id(edge[0])][1] == pytest.approx(edge[0].get_fill_color().to_rgb())


# ----- rendering -------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_the_highlight_dims_the_others_and_paints_the_box(make_project: Any, tmp_path: Path) -> None:
    scene = render(load(make_project, beats(None, None), **TIMES, highlight="Van", show_points=True), "s", tmp_path / "media", (160, 90))
    van, bike = (scene.find_targets(name)[0] for name in ("box1", "box2"))
    dots = scene.find_targets("outliers1")[0].outline
    assert van.outline.get_stroke_color().to_hex() == dots.get_fill_color().to_hex() == scene.theme.color("highlight").upper()
    assert van.mobject[0][1][0][0].get_fill_opacity() == 1 and bike.mobject[0][1][0][0].get_fill_opacity() == pytest.approx(scene.dimmed_opacity)
    assert bike.outline.get_stroke_color().to_hex() == mix_colors("primary", scene.theme.background, scene.dimmed_opacity, theme=scene.theme).upper()
