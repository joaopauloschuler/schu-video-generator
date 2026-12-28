"""Scene type ``icon_array``: the shape of an array, params and their messages, target names, the
split between lit and unlit icons, layouts per frame, and one tiny render of the whole scene."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from manim import Circle, Scene, Square, VGroup

from conftest import minimal_config
from test_actions import beats, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_quiz import TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.helpers import Fade
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.scenes.icon_array import _Array, _CountUp, array_shape
from vidgen.theme import Theme
from vidgen.yamlload import UniqueKeyLoader

NINE = {"count": 9, "label": "have migraines"}
MORE = {"count": 27, "label": "have other headaches"}
HUNDRED = {"title": "How common is migraine?", "total": 100, "groups": [NINE, MORE], "rest_label": "have neither"}
PANELS = [{"label": "Without vaccine", "groups": [{"count": 18, "label": "get infected"}]}, {"label": "With vaccine", "groups": [{"count": 2, "label": "get infected"}]}]


def params(**given: Any) -> Any:
    return cls_of("icon_array").validate_params(given, Theme())


def built(make_project, **given: Any) -> Any:
    """The scene object, nothing drawn (call it inside ``frame``)."""
    scene = {"id": "s", "type": "icon_array", "params": given, "beats": beats(None, None)}
    project = Project.load(make_project(minimal_config(scenes=[scene])))
    return registry.get("icon_array").cls(project.scene("s"), project, extensions.activate(project))


def points_in(layer: Any) -> int:
    return sum(len(part.points) for part in layer)


# ----- shape and params -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("total", "aspect", "shape"),
    [
        (100, 1, (10, 10)), (100, 1.78, (10, 10)), (100, 3, (5, 20)), (37, 1, (4, 10)), (1000, 1.78, (25, 40)), (1000, 0.5625, (50, 20)),
        (1, 1.78, (1, 1)), (8, 1.78, (2, 5)), (8, 8, (1, 8)), (10, 1, (2, 5)), (20, 0.8, (4, 5)), (20, 4, (2, 10)), (30, 0.8, (3, 10)),
    ],
)
def test_rows_are_tens_or_fives(total: int, aspect: float, shape: tuple[int, int]) -> None:
    assert array_shape(total, aspect) == shape


@pytest.mark.parametrize(
    ("given", "message"),
    [
        ({"groups": [{**NINE, "count": 2.5}]}, "2.5 is not a whole number of icons; use a larger total (2.5 in 100: write 5 with total: 200)"),
        ({"groups": [{**NINE, "count": 2.0}]}, "valid integer"),
        ({"groups": [{**NINE, "count": "9"}]}, "valid integer"),
        ({"groups": [{**NINE, "count": True}]}, "valid integer"),
        ({"groups": [{**NINE, "count": -1}]}, "greater than or equal to 0"),
        ({"groups": [NINE, {**MORE, "count": 92}]}, "groups: the counts add up to 101, more than total: 100"),
        ({"compare": [PANELS[0], {"label": "B", "groups": [{"count": 101, "label": "x"}]}]}, "compare[1].groups: the counts add up to 101"),
        ({}, "give either groups (one array) or compare (two or three arrays)"),
        ({"groups": [NINE], "compare": PANELS}, "give either groups (one array) or compare (two or three arrays)"),
        ({"groups": [NINE, NINE]}, "groups: two groups are labelled 'have migraines'"),
        ({"compare": PANELS[:1]}, "at least 2"),
        ({"groups": [NINE], "total": 1001}, "less than or equal to 1000"),
        ({"groups": [NINE], "count_format": "{n} in {total}"}, "is not a format with {count} and {total}"),
        ({"groups": [NINE], "count_format": "nine in {total}"}, "does not show {count}"),
    ],
)
def test_params_errors(given: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params(**{"total": 100, **given})
    assert message in str(caught.value)


@pytest.mark.parametrize("text", ["{total: 100, groups: [{count: 010, label: a}]}", "{total: 1:40, groups: [{count: 1, label: a}]}"])
def test_a_number_yaml_changes_is_an_error(text: str) -> None:
    with pytest.raises(Exception, match="is read as the number"):
        params(**yaml.load(text, UniqueKeyLoader))


def test_target_names_count_the_groups_across_the_panels() -> None:
    cls = cls_of("icon_array")
    assert cls.target_names(params(**HUNDRED)) == ["title", "group1", "group:have migraines", "group2", "group:have other headaches", "rest"]
    assert cls.target_names(params(total=100, compare=PANELS)) == ["group1", "group2", "panel1", "panel2", "rest"]   # one label twice
    assert cls.target_names(params(total=2, groups=[{"count": 2, "label": "a"}])) == ["group1", "group:a"]   # no icon is left over
    assert [step.focus for step in cls.reveal_steps(params(total=100, compare=PANELS))] == ["group1", "group2"]


# ----- the split between lit and unlit icons -----------------------------------------------------------------


def test_lighting_icons_moves_their_points_between_the_layers() -> None:
    centers = np.stack([np.arange(20.0), np.zeros(20), np.zeros(20)], axis=1)
    array = _Array([Circle(radius=0.2), Circle(radius=0.1)], centers, [6, 4], "#888888", ["#FF0000", "#00FF00"])
    everything = points_in(array.rest)
    for first, second in ((0, 0), (3, 0), (6, 2), (6, 4), (0, 4)):
        array.light(0, first)
        array.light(1, second)
        layers = [array.rest, *array.lit]
        assert sum(points_in(layer) for layer in layers) == everything
        assert [points_in(layer) * 20 // everything for layer in layers] == [20 - first - second, first, second]
    array.light(0, 3)
    assert array.lit[0].get_right()[0] == pytest.approx(2.2) and array.lit[1].get_left()[0] == pytest.approx(5.8)


@pytest.mark.parametrize("count_format", ["{count} in {total}", "{total}: {count}", "{count:,}"])
def test_the_number_counts_with_the_icons_and_ends_as_written(count_format: str, make_project, tmp_path: Path) -> None:
    with frame(WIDE, tmp_path):
        scene = built(make_project, total=1000, groups=[{"count": 1000, "label": "a"}], count_format=count_format)
        (array,), _, ((row,),) = scene._layout(scene.safe_area)
        written = [glyph.points.copy() for glyph in row[0].family_members_with_points()]
        right = row[0].get_right()[0]
        count_up = _CountUp(array, 0, row[0], scene._number_at(row[0]), rate_func=lambda t: t)
        count_up.begin()
        assert array.shown == [0]
        count_up.interpolate(0.5)
        assert array.shown == [500] and points_in(array.rest) == points_in(array.lit[0])
        assert len(row[0].family_members_with_points()) < len(written)
        if count_format.startswith("{count"):
            assert row[0].get_right()[0] == pytest.approx(right, abs=0.01)
        count_up.finish()
    assert array.shown == [1000] and points_in(array.rest) == 0
    assert all(np.array_equal(glyph.points, points) for glyph, points in zip(row[0].family_members_with_points(), written, strict=True))


# ----- layout (nothing rendered) ----------------------------------------------------------------------------


@pytest.mark.parametrize("size", [WIDE, TALL])
@pytest.mark.parametrize(
    "given",
    [HUNDRED, pytest.param({**HUNDRED, "total": 1000}, marks=pytest.mark.slow), {"title": "Does it help?", "total": 100, "compare": PANELS}, {"total": 8, "groups": [{"count": 1, "label": "gets it some day in a long life"}]}],
    ids=["hundred", "thousand", "compare", "eight"],
)
def test_texts_stay_off_the_icons_inside_the_safe_area(given: dict[str, Any], size: tuple[int, int], make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with frame(size, tmp_path):
        scene = built(make_project, **given)
        arrays, headings, rows = scene._layout(scene.safe_area)
        smallest = scene.text("H", size=readable_size()).height
    safe = safe_area_of(size)
    texts = [text for panel in rows for row in panel for text in row] + [text for panel in headings for text in panel]
    assert not caplog.records and all(safe.contains(m, tolerance=0.02) for m in (*texts, *(array.rest for array in arrays)))
    assert all(row[0].height >= smallest * 0.95 for panel in rows for row in panel)

    def apart(a: Any, b: Any) -> bool:
        return a.get_left()[0] >= b.get_right()[0] or b.get_left()[0] >= a.get_right()[0] or a.get_bottom()[1] >= b.get_top()[1] or b.get_bottom()[1] >= a.get_top()[1]

    assert all(apart(text, array.rest) for text in texts for array in arrays)
    assert all(apart(a, b) for i, a in enumerate(texts) for b in texts[:i])
    if given.get("compare"):
        first, second = (array.rest for array in arrays)
        assert first.width == pytest.approx(second.width)
        assert first.get_y() == pytest.approx(second.get_y()) if size == WIDE else first.get_x() == pytest.approx(second.get_x())
        assert arrays[0].lit[0][0].get_stroke_color() == arrays[1].lit[0][0].get_stroke_color()


def test_a_thousand_items_are_a_few_mobjects(make_project, tmp_path: Path) -> None:
    with frame(WIDE, tmp_path):
        scene = built(make_project, **{**HUNDRED, "total": 1000})
        ((array,), _, _) = scene._layout(scene.safe_area)
    assert sum(len(layer) for layer in (array.rest, *array.lit)) == 3   # one per layer
    assert points_in(array.rest) == 1000 * len(array.points[0][0])


def test_objects_carried_from_the_scene_before_do_not_stay_beside_the_new_ones(make_project, tmp_path: Path) -> None:
    """A copy carried into a group moves there, its icons no longer drawn unlit; one carried into ``rest`` fades out."""
    steps: list[Any] = []
    with frame(WIDE, tmp_path):
        scene = built(make_project, total=20, groups=[{"count": 2, "label": "a"}, {"count": 3, "label": "b"}])
        scene.reveal = lambda given, **_: steps.extend(given)
        scene.finish = lambda: None
        scene.construct()
        copies = {name: VGroup(Square()) for name in ("group1", "rest")}
        scene._carried = dict(copies)
        anims = steps[0]()
        leaving = scene._carried_leftovers(anims)
    assert any(copies["group1"] in anim.mobject.get_family() for anim in anims) and [fade.mobject for fade in leaving] == [copies["rest"]]
    (group, *_), (rest, *_) = (scene.find_targets(name)[0].mobject for name in ("group1", "rest"))
    assert points_in(rest) == 9 * points_in(group)
    scene.add(rest)
    assert all(rest not in anim.mobject.get_family() for anim in steps[1]() if isinstance(anim, Fade))   # shown once


# ----- rendering ------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_every_count_is_drawn_also_when_an_action_shows_a_group_early(make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two panels: the first step lights the first group, an action the second one before its beat."""
    shown: list[list[tuple[int, int]]] = []
    original = Scene.play

    def lit_and_unlit(scene: Any) -> list[tuple[int, int]]:
        """Icons of each panel drawn lit and unlit."""
        counts = []
        for _, rest, lit, *_ in (target.mobject for target in scene.targets if target.name.startswith("panel")):
            in_lit, in_rest = len(lit[0].points), len(rest[0].points)
            icon = (in_lit + in_rest) // 20
            counts.append((in_lit // icon if scene.on_screen_parts(lit) else 0, in_rest // icon))
        return counts

    def play(self: Any, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        shown.append(lit_and_unlit(self))

    monkeypatch.setattr(Scene, "play", play)
    compare = [{"label": "A", "groups": [{"count": 5, "label": "ill"}]}, {"label": "B", "groups": [{"count": 3, "label": "ill"}]}]
    scene = {"id": "s", "type": "icon_array", "params": {"title": "T", "total": 20, "compare": compare, "rest_label": "well"},
             "beats": beats([{"reveal": "group2", "at": 0}, {"dim": "rest", "at": 0.8}], None, None)}
    project = Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))
    done = render(project, "s", tmp_path / "media")
    assert shown[0][0] == (5, 15) and shown[0][1][0] == 0   # the first step
    assert shown[1] == shown[-1] == [(5, 15), (3, 17)]       # the action, still in the first beat
    assert all(done.is_shown(name) for name in ("title", "group1", "group2", "panel1", "panel2", "rest"))
