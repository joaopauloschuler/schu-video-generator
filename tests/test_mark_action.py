"""The ``mark_as`` beat action: its checks, the lines through each kind of target, where the marks
and stamps go, how they follow their target, what lint reads of them, and one small render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from manim import RIGHT, UP, ImageMobject, Square, tempconfig

from conftest import minimal_config
from test_actions import beats, laid_out, render
from test_lint import check, shape, still_png, text
from test_translation import _lookups
from vidgen import extensions
from vidgen.callouts import callout_area
from vidgen.cli import project_problems
from vidgen.config import ActionConfig
from vidgen.icon_mobject import Icon
from vidgen.introspect import LayoutRecorder
from vidgen.lint.narration_rule import narration_picture
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.render.worker import frame_size
from vidgen.scenes.actions import _follow
from vidgen.scenes.mark_action import BADGE_HEIGHT, MarkAs, Strike, reads_as_anothers
from vidgen.translation import extract_texts

LONG = "Everyone needs eight hours of sleep every night, whatever their age or habits, and naps never count towards it"
ITEMS = {"items": [LONG, "Naps help", "Coffee is fine"], "reveal": "all"}


@pytest.fixture(scope="module")
def listing(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """The laid-out list of the tests that change nothing in it."""
    return laid_out(load(writer(tmp_path_factory.mktemp("list")), "bullets", ITEMS), "s")


def writer(root: Path) -> Any:
    """``make_project`` for a folder of one's own."""

    def make(data: dict[str, Any]) -> Path:
        (root / "video.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return root

    return make


def load(make_project: Any, scene_type: str, params: dict[str, Any], *actions: Any) -> Project:
    scene = {"id": "s", "type": scene_type, "params": params, "beats": beats(*(actions or [None]))}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def tiny_frame(size: tuple[int, int] = (160, 90)) -> Any:
    """Manim's settings for a scene that plays its own entrance: tiny, and no file written."""
    width, height = frame_size(*size)
    return tempconfig({"pixel_width": size[0], "pixel_height": size[1], "frame_width": width, "frame_height": height, "frame_rate": 5, "dry_run": True})


def marked(scene: Any, target: str, to: str, **options: Any) -> list[Any]:
    """What the action draws on ``target`` of a laid-out scene with every target on screen."""
    for t in scene.targets:
        scene.add(t.mobject)
    act = MarkAs(MarkAs.Options(to=to, **options), ActionConfig(action="mark_as", target=target))
    act.apply(scene, scene.find_targets(target))
    return act.made


def slopes(strike: Strike) -> list[bool]:
    """Whether each line of ``strike`` is level."""
    return [abs(line.get_end()[1] - line.get_start()[1]) < 1e-6 for line in strike]


# ----- config ---------------------------------------------------------------------------------------


def test_validate_checks_the_options(make_project: Any) -> None:
    acts = [
        {"mark_as": "item1", "to": "struck", "stamp": "MYTH", "until": "s_b2"}, {"mark_as": ["item2", "item3"], "to": "right", "stamp": " ", "color": "primary"},   # fine
        {"mark_as": "item1"}, {"mark_as": "item1", "to": "crossed"}, {"action": "mark_as", "to": "wrong"},
        {"mark_as": "item9", "to": "wrong"}, {"mark_as": "item1", "to": "wrong", "color": "nope"}, {"mark_as": "item1", "to": "wrong", "keep": True},
    ]
    found = [p.location.removeprefix("scenes[0].beats[0].actions") for p in project_problems(load(make_project, "bullets", ITEMS, acts, None))]
    assert found == ["[2].to", "[3].to", "[4].target", "[5].target", "[6].color", "[7].keep"]


def test_only_the_stamp_is_a_text_to_translate() -> None:
    extensions.load_builtins()
    data = minimal_config()
    data["scenes"][0]["beats"][0]["actions"] = [{"mark_as": "title", "to": "struck", "stamp": "MYTH"}]
    items, _ = extract_texts(data, *_lookups())
    assert {i.key: i.source for i in items if "actions" in i.key} == {"scenes.intro.beats.intro_b1.actions[0].stamp": "MYTH"}


# ----- the lines ------------------------------------------------------------------------------------


def test_each_row_of_a_text_gets_a_line_through_its_middle(listing: Any) -> None:
    scene = listing
    marker, words = scene.find_targets("item1")[0].mobject
    (strike,) = marked(scene, "item1", "struck")
    assert len(strike) == len(words.chars) > 1 and all(slopes(strike))
    for line, row in zip(strike, words.chars):
        box = callout_area(row)
        assert box.y0 + 0.3 * box.height < line.get_y() < box.y1 - 0.3 * box.height
        assert line.get_left()[0] < box.x0 and line.get_right()[0] > box.x1
    assert strike[0].get_left()[0] < marker.get_left()[0]   # one line through the bullet and its words
    (one,) = marked(scene, "item2", "struck")
    assert len(one) == 1


@pytest.mark.parametrize(("scene_type", "params", "target", "level"), [
    ("code", {"code": "a = 1\n    print(a)\nb = 2", "line_numbers": False}, "line2", True),   # bare glyphs of a listing
    ("text_card", {"text": "The moon makes light", "highlight": ["moon"]}, "mark1", True),
    ("equation", {"latex": ["a - b = c"], "terms": ["b"]}, "step1", False),   # a level line would hide its signs
    ("end_card", {"title": "Thanks", "icon": "rocket"}, "icon", False),
])
def test_glyphs_formulas_and_pictures_are_struck_too(make_project: Any, scene_type: str, params: dict[str, Any], target: str, level: bool) -> None:
    with tiny_frame():
        scene = laid_out(load(make_project, scene_type, params), "s")
        (strike,) = marked(scene, target, "struck")
    assert set(slopes(strike)) == {level}
    mine, whole = callout_area(strike), callout_area(scene.find_targets(target)[0].mobject)
    assert whole.y0 - 1e-6 <= mine.y0 and mine.y1 <= whole.y1 + 1e-6 and abs(mine.width - whole.width) < 0.5


def test_a_line_number_is_not_struck(make_project: Any) -> None:
    scene = laid_out(load(make_project, "code", {"code": "a = 1\n    print(a)\nb = 2"}), "s")
    (strike,) = marked(scene, "line2", "struck")
    code, number = scene.find_targets("line2")[0].mobject
    assert len(strike) == 1 and number.get_right()[0] < strike.get_left()[0] < code.get_left()[0]


# ----- marks and stamps -----------------------------------------------------------------------------


def test_a_mark_without_room_stays_on_its_word() -> None:
    def at(x: float, y: float) -> Region:
        return Region(x - 0.2, y - 0.2, x + 0.2, y + 0.2)

    word, row, below = Region(-1, 0, 0, 0.5), Region(-3, 0, 3, 0.5), Region(-2, -1, 2, -0.5)
    assert not reads_as_anothers(at(-0.5, 0.9), word, [row, below])   # above it
    assert reads_as_anothers(at(3.4, 0.25), word, [row, below])   # at the end of its row, past other words
    assert reads_as_anothers(at(-2.4, -0.75), word, [row, below])   # beside the next row
    assert not reads_as_anothers(at(3.4, 0.25), row, [row, below])   # the whole row's


def test_a_word_in_a_full_row_is_marked_on_its_corner(make_project: Any) -> None:
    params = {"text": "Everyone always needs eight hours of sleep each night but naps never count towards it", "highlight": ["needs"]}
    with tiny_frame((90, 160)):
        scene = laid_out(load(make_project, "text_card", params), "s")
        (sign,) = marked(scene, "mark1", "wrong")
    word = callout_area(scene.find_targets("mark1")[0].mobject)
    assert np.allclose(sign.get_center()[:2], [word.x1, word.y1], atol=0.01) and sign.height == pytest.approx(BADGE_HEIGHT)


@pytest.mark.parametrize("target", ["item1", "item2", "item3"])
def test_the_mark_and_the_stamp_stand_clear_of_every_text(listing: Any, target: str) -> None:
    scene = listing
    sign, stamp = marked(scene, target, "wrong", stamp="MYTH")
    assert isinstance(sign.mark, Icon) and sign.mark.icon_name == "x"
    texts = [callout_area(row) for t in scene.targets for row in t.mobject[-1].chars]
    a, b = callout_area(sign), callout_area(stamp)
    for box, others in ((a, [*texts, b]), (b, [*texts, a])):
        assert not any(box.x0 < o.x1 and o.x0 < box.x1 and box.y0 < o.y1 and o.y0 < box.y1 for o in others)
        safe = scene.safe_area.inset(-1e-6)
        assert safe.x0 <= box.x0 and box.x1 <= safe.x1 and safe.y0 <= box.y0 and box.y1 <= safe.y1


def test_a_blank_stamp_is_none_and_each_target_has_its_own(listing: Any) -> None:
    assert len(marked(listing, "item2", "right", stamp="  ")) == 1
    made = marked(listing, "item*", "right", stamp="FACT")
    assert len(made) == 6 and len({tuple(np.round(m.get_center(), 3)) for m in made}) == 6


def test_a_mark_moves_fades_and_hides_with_its_target(make_project: Any) -> None:
    scene = laid_out(load(make_project, "bullets", ITEMS), "s")
    sign, stamp = marked(scene, "item2", "right", stamp="FACT")
    row = scene.find_targets("item2")[0].mobject
    check_mark, plate = sign.mark.parts[0], stamp.mark.plate
    assert (check_mark.get_stroke_opacity(), check_mark.get_fill_opacity(), plate.get_fill_opacity()) == (1.0, 0.0, 1.0)   # each part its own
    before = [m.get_center() for m in (sign, stamp)]
    row.shift(UP)
    row.set_opacity(0.4)
    for m in (sign, stamp):
        m.update(0.1)
    assert all(np.allclose(m.get_center(), at + UP) for m, at in zip((sign, stamp), before))
    assert (check_mark.get_stroke_opacity(), check_mark.get_fill_opacity()) == pytest.approx((0.4, 0.0))
    assert plate.get_fill_opacity() == pytest.approx(0.4)
    assert 0.4 < stamp.mark.text.family_members_with_points()[0].get_fill_opacity() < 1   # still readable on it
    scene.remove(row)
    sign.update(0.1)
    assert check_mark.get_stroke_opacity() == 0


def test_a_single_shape_follows_as_before(listing: Any) -> None:
    anchor, box = Square(), Square(stroke_opacity=0.8, fill_opacity=0.0)
    listing.add(anchor)
    _follow(listing, box, anchor, fill=0.5)
    anchor.shift(RIGHT).set_stroke(opacity=0.5)
    box.update(0.1)
    listing.remove(anchor)
    assert np.allclose(box.get_center(), RIGHT)
    assert (box.get_stroke_opacity(), box.get_fill_opacity()) == pytest.approx((0.4, 0.25))


def test_a_mark_dims_with_a_picture_and_leaves_with_it(listing: Any) -> None:
    picture, box = ImageMobject(np.full((20, 20, 3), 90, dtype=np.uint8)), Square()
    listing.add(picture)
    _follow(listing, box, picture)
    picture.pixel_array[..., 3] = 102   # as dim does
    box.update(0.1)
    assert box.get_stroke_opacity() == pytest.approx(0.4)
    listing.remove(picture)
    box.update(0.1)
    assert box.get_stroke_opacity() == 0


# ----- lint -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("options", "hidden_until"), [({"stamp": "MYTH"}, 1.0), ({"stamp": " "}, None), ({}, None)])
def test_only_a_stamp_counts_as_shown_by_the_action(make_project: Any, options: dict[str, Any], hidden_until: float | None) -> None:
    config = minimal_config()
    config["scenes"][0]["beats"] = [{"text": "That is a myth.", "actions": [{"mark_as": "title", "to": "struck", "at": 0.4, **options}]}]
    activity = {"fps": 10, "beats": [{"id": "intro_b1", "start": 0.0, "end": 2.5}]}
    frames = [{"beat": "intro_b1", "time": 2.8, "objects": [text("m", [0, 0, 9, 9], "Myth")]}]
    picture = narration_picture(Project.load(make_project(config)), {"frames": frames}, activity, max_words=4)
    assert picture.labels[0].hidden_until == hidden_until


def test_the_words_an_action_shows_itself() -> None:
    texts = [{"callout": "a", "label": "Here"}, {"mark_as": "a", "to": "struck", "stamp": "MYTH"}, {"mark_as": "a", "to": "struck"}, {"wave": "a", "stamp": "x"}]
    assert [ActionConfig.model_validate(t).own_text for t in texts] == ["Here", "MYTH", None, None]


def test_covered_text_leaves_a_strike_alone(tmp_path: Path) -> None:
    size = (400, 200)
    label = text("t", [100, 80, 300, 120], "Label", order=3)
    still = still_png(tmp_path / "a.png", size, [([100, 80, 300, 120], "#E8EAED"), ([90, 97, 310, 103], "#FF0000")])
    assert check("covered_text", [label, shape("s", [90, 97, 310, 103], order=9)], size=size, still=still)
    assert not check("covered_text", [label, shape("s", [90, 97, 310, 103], kind="strike", order=9)], size=size, still=still)


# ----- render ---------------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_marks_render_and_last_until_their_beat(tmp_path: Path) -> None:
    acts = [
        [{"mark_as": "item1", "to": "struck", "stamp": "MYTH", "until": "s_b2"}, {"mark_as": "item2", "to": "wrong", "at": 0.5}],
        [{"mark_as": "item3", "to": "right"}],
    ]
    scene = render(load(writer(tmp_path), "bullets", ITEMS, *acts), "s", tmp_path / "media")
    struck, wrong, right = (u.action.made for u in scene._actions.uses)
    assert len(struck) == 2 and not any(scene.on_screen_parts(m) for m in struck)
    assert all(scene.on_screen_parts(m) for m in (*wrong, *right))
    scene.add(struck[0])
    objects = LayoutRecorder().objects(scene, np.zeros((90, 160, 4), dtype=np.uint8))
    assert [(o["class"], o["kind"]) for o in objects if o["kind"] == "strike"] == [("Strike", "strike")]
