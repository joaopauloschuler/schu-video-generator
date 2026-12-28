"""``highlight`` keeps text on an opaque shape readable without the scene declaring the pair:
the plates it finds, the colours it gives them (no rendering but one ``process`` scene)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from manim import RIGHT, UP, Annulus, Arc, Code, Dot, Line, ManimColor, Mobject, Rectangle, Sector, Square, Text, VGroup

from conftest import minimal_config
from vidgen import extensions, registry, runtime
from vidgen.actions import Target
from vidgen.charts import plate_contrast
from vidgen.config import ActionConfig
from vidgen.icon_mobject import Icon
from vidgen.project import Project
from vidgen.scenes.actions import _around, _plates, dim_to

DARK, YELLOW = "#161B24", "#FFD166"


@pytest.fixture(autouse=True)
def active(make_project) -> Project:
    """The built-in actions and a project with the default theme."""
    extensions.load_builtins()
    project = Project.load(make_project(minimal_config()))
    runtime.set_context(project)
    return project


def highlight(target: Target, **options: Any) -> tuple[Any, Any]:
    """A ``highlight`` of ``target`` on a stub scene where all of it is on screen, and that scene."""
    scene = SimpleNamespace(theme=runtime.current_theme(), mobjects=[target.mobject], on_screen_parts=lambda t: [getattr(t, "mobject", t)], action_uses=lambda name: [])
    options = {"color": YELLOW, **options}
    cls = registry.find_action("highlight").cls
    return cls(cls.Options(**options), ActionConfig.model_validate({"highlight": "x"})), scene


def play(animations: list[Any]) -> None:
    for animation in animations:
        animation.begin()
        animation.finish()


def shown(target: Target, **options: Any) -> None:
    """``target`` as it looks after the highlight."""
    action, scene = highlight(target, **options)
    play(action.apply(scene, [target]))


def fill(mob: Mobject) -> str:
    return mob.family_members_with_points()[0].get_fill_color().to_hex().upper()


def card(color: str = DARK, opacity: float = 1.0) -> tuple[Rectangle, Text]:
    plate = Rectangle(width=4, height=2, stroke_color="#58C4DD", stroke_width=2).set_fill(color, opacity)
    return plate, Text("Pack", color="#E8EAED")


def colours(mob: Mobject) -> list[np.ndarray]:
    return [rgba.copy() for m in mob.get_family() for rgba in (m.fill_rgbas, m.stroke_rgbas)]


def test_plate_the_colour_reads_on_keeps_its_fill() -> None:
    plate, text = card()
    shown(Target(("stage",), VGroup(plate, text)))
    assert (fill(plate), fill(text)) == (DARK, YELLOW)
    assert plate.get_stroke_color().to_hex().upper() == YELLOW


def test_plate_the_colour_does_not_read_on_is_painted_and_its_text_recoloured() -> None:
    plate, text = card("#F2F2F2")
    shown(Target(("stage",), VGroup(plate, text)))
    assert fill(plate) == YELLOW and plate_contrast(fill(text), YELLOW) >= 4.5


def test_translucent_plate_is_painted_with_its_text() -> None:
    plate, text = card(opacity=0.2)
    shown(Target(("node",), VGroup(plate, text)))
    assert (fill(plate), fill(text)) == (YELLOW, YELLOW) and plate.get_fill_opacity() == pytest.approx(0.2)


def test_label_in_the_box_of_a_slice_but_outside_it_is_no_pair() -> None:
    wedge = Sector(radius=2, angle=np.pi / 2, fill_color=DARK, fill_opacity=1)
    label = Text("9%", font_size=20).move_to(wedge.get_corner(UP + RIGHT) * 0.9)
    target = Target(("slice",), VGroup(wedge, label))
    assert _plates(target) == []
    shown(target)
    assert (fill(wedge), fill(label)) == (YELLOW, YELLOW)
    label.move_to([0.8, 0.8, 0])
    assert _plates(target) == [(label, wedge)]


def test_inside_an_outline_with_a_hole_or_left_open() -> None:
    ring, arc = Annulus(inner_radius=1, outer_radius=2), Arc(radius=1, angle=1.5 * np.pi)   # the arc's chord closes it
    points = [np.array([x, y, 0.0]) for x, y in ((0, 0), (1.5, 0), (-0.5, 0), (0.6, -0.6))]
    assert [_around(p, ring) for p in points] == [False, True, False, False]
    assert [_around(p, arc) for p in points] == [True, False, True, False]


def test_label_over_a_small_light_shape_keeps_the_highlight_colour() -> None:
    dot, label = Dot(radius=0.1, color="#F2F2F2"), Text("A wide label")
    shown(Target(("point",), VGroup(dot, label)))
    assert fill(label) == YELLOW


def test_kept_plate_shows_the_highlight_on_a_full_strength_outline() -> None:
    plate, text = card()
    plate.set_stroke(opacity=0.4)
    target = Target(("stage",), VGroup(plate, text))
    action, scene = highlight(target)
    play(action.apply(scene, [target]))
    assert plate.get_stroke_opacity() == pytest.approx(1.0)
    play(action.revert(scene, [target]))
    assert plate.get_stroke_opacity() == pytest.approx(0.4)


def test_text_belongs_to_the_smallest_shape_around_it() -> None:
    plate, text = card()
    chip = Square(1.2).set_fill("#F2F2F2", 1).shift(RIGHT)
    letter = Text("A", font_size=20).move_to(chip)
    text.move_to([-1, 0, 0])
    target = Target(("option",), VGroup(plate, text, chip, letter))
    assert _plates(target) == [(text, plate), (letter, chip)]
    shown(target)
    assert (fill(plate), fill(text), fill(chip)) == (DARK, YELLOW, YELLOW)
    assert plate_contrast(fill(letter), YELLOW) >= 4.5


def test_undeclared_text_on_an_on_fill_shape_is_recoloured_with_the_declared_one() -> None:
    plate, text = card()
    note = Text("n", font_size=16).move_to([1.5, 0.5, 0])
    shown(Target(("message",), VGroup(plate, text, note), on_fill=((text, plate),)))
    assert fill(plate) == YELLOW and fill(note) == fill(text) and plate_contrast(fill(note), YELLOW) >= 4.5


def test_dimmed_on_fill_cell_gets_the_text_colour_of_its_full_look() -> None:
    plate, text = card("#2A6070")
    target = Target(("cell",), VGroup(plate, text), on_fill=((text, plate),))
    play([dim_to(target, target.mobject, 0.3)])
    shown(target)
    assert fill(plate) == YELLOW and plate.get_fill_opacity() == pytest.approx(1.0)
    assert plate_contrast(fill(text), YELLOW) >= 4.5


def test_kept_plate_is_undimmed() -> None:
    plate, text = card()
    target = Target(("stage",), VGroup(plate, text))
    play([dim_to(target, target.mobject, 0.3)])
    shown(target)
    assert fill(plate) == DARK and plate.get_fill_opacity() == text[0].get_fill_opacity() == pytest.approx(1.0)


@pytest.mark.parametrize("style", ["flash", "color"])
@pytest.mark.parametrize("color", [DARK, "#F2F2F2"])
def test_flash_and_until_leave_the_colours_as_they_were(style: str, color: str) -> None:
    target = Target(("stage",), VGroup(*card(color)))
    before = colours(target.mobject)
    action, scene = highlight(target, style=style)
    animations = action.apply(scene, [target])
    for animation in animations:   # halfway a flash shows its colour in full
        animation.begin()
        animation.interpolate(0.5 if style == "flash" else 1.0)
    plate, text = target.mobject
    assert fill(plate) == (DARK if color == DARK else YELLOW) and fill(text) != "#E8EAED"
    for animation in animations:
        animation.finish()
    if style == "color":
        play(action.revert(scene, [target]))
    assert all(np.allclose(a, b) for a, b in zip(before, colours(target.mobject), strict=True))


def test_flash_reads_the_dimmed_plate() -> None:
    """A light plate dimmed to a dark one stays dimmed in a flash, so text in the colour reads on it."""
    plate, text = card("#F2F2F2")
    target = Target(("stage",), VGroup(plate, text))
    play([dim_to(target, target.mobject, 0.1)])
    action, scene = highlight(target, style="flash")
    animation = action.apply(scene, [target])[0]
    animation.begin()
    animation.interpolate(0.5)
    assert (fill(plate), fill(text)) == ("#F2F2F2", YELLOW) and plate.get_fill_opacity() == pytest.approx(0.1)


def test_code_window_is_a_plate_with_and_without_its_text() -> None:
    config = {"fill_color": DARK, "fill_opacity": 1}
    code = Code(code_string="a = 1", language="python", background="window", background_config=config)
    larger = Code(code_string="a = 1\nb = 2", language="python", background_config=config)   # drawn over the first
    shown(Target(("listing",), VGroup(code, larger)))
    assert fill(code.background) == fill(larger.background) == DARK and fill(code.code_lines) == YELLOW
    code.remove(code.code_lines, code.line_numbers)
    shown(Target(("terminal",), code))
    assert fill(code.background) == DARK and code.background.get_stroke_color().to_hex().upper() == YELLOW


def test_empty_and_line_only_targets_have_no_plates() -> None:
    assert _plates(Target(("none",), VGroup())) == []
    assert _plates(Target(("rule",), VGroup(Line(), Text("a")))) == []


@pytest.mark.slow
@pytest.mark.render
def test_highlighted_process_stage_stays_readable(make_project, tmp_path: Path) -> None:
    from test_actions import render

    stages = [{"label": "Pay"}, {"label": "Pack", "text": "in a box", "icon": "package"}]
    beats = [{"text": "one two three four"}, {"text": "one two three four", "actions": [{"highlight": "stage2"}]}]
    project = Project.load(make_project(minimal_config(scenes=[{"id": "p", "type": "process", "params": {"stages": stages}, "beats": beats}])))
    scene = render(project, "p", tmp_path)
    target = next(t for t in scene.targets if t.name == "stage2")
    plates = _plates(target)
    assert len(plates) == 3 and len({id(plate) for _, plate in plates}) == 1   # icon, label and text on the card
    highlight_color = ManimColor(scene.theme.color("highlight")).to_hex().upper()
    assert fill(plates[0][1]) == scene.theme.color("surface").upper()
    assert {fill(ink) for ink, _ in plates if not isinstance(ink, Icon)} == {highlight_color}
