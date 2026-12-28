"""The ``press`` beat action: reading a shortcut, its checks, where the caps go, what lint reads of
them, and one small render (what is on screen in each beat, the clicks, a zoomed view)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from manim import UR, Rectangle, Square

from conftest import minimal_config
from test_actions import BARS, beats, render
from test_lint import text
from test_translation import _lookups
from vidgen import extensions
from vidgen.callouts import callout_area
from vidgen.cli import project_problems
from vidgen.config import SaidBeforeShownRule, UnsaidRevealRule
from vidgen.errors import VidgenError
from vidgen.lint import SceneContext
from vidgen.lint.narration_rule import key_words, narration_picture, said_before_shown, unsaid_reveal
from vidgen.project import Project
from vidgen.regions import Region, frame_region
from vidgen.scenes.press_action import Keycaps, parse_shortcut, shortcut_spot
from vidgen.translation import extract_texts


@pytest.mark.parametrize(("written", "caps"), [
    ("Ctrl+Shift+P", [["Ctrl", "Shift", "P"]]), ("cmd+shift+p", [["Cmd", "Shift", "P"]]), ("Ctrl + P", [["Ctrl", "P"]]),
    ("Ctrl+K Ctrl+S", [["Ctrl", "K"], ["Ctrl", "S"]]), ("Shift Shift", [["Shift"], ["Shift"]]),
    ("Ctrl++", [["Ctrl", "+"]]), ("Ctrl+Plus", [["Ctrl", "+"]]), ("Ctrl + +", [["Ctrl", "+"]]), ("+", [["+"]]), ("Ctrl+-", [["Ctrl", "-"]]),
    ("Ctrl+,", [["Ctrl", ","]]), ("5", [["5"]]), ("é", [["É"]]), ("ß", [["ß"]]),
    ("control+escape", [["Ctrl", "Esc"]]), ("Command+Return", [["Cmd", "Enter"]]), ("Option+Left", [["Option", "←"]]),
    ("ArrowUp pagedown f24", [["↑"], ["Page Down"], ["F24"]]),
])
def test_a_shortcut_is_read_into_the_texts_of_its_caps(written: str, caps: list[list[str]]) -> None:
    assert [list(chord) for chord in parse_shortcut(written)] == caps


@pytest.mark.parametrize(("written", "message"), [
    ("Ctrl-P", "did you mean Ctrl+P?"), ("Ctrl-Shift+P", "did you mean Ctrl+Shift+P?"), ("Ctlr+P", "unknown key 'Ctlr'; did you mean Ctrl?"),
    ("Page Up", "PageUp is one word"), ("Ctrl+Caps Lock", "CapsLock is one word"), ("Page-Up", "did you mean PageUp?"),
    ("Ctrl+K, Ctrl+S", "put only a space between chords"), ("Ctrl+K,Ctrl+S", "put only a space between chords"),
    ("F25", "unknown key 'F25'"), ("Banana", "unknown key 'Banana' (a key is one character"), ("🎉", "unknown key '🎉'"),
    ("Ctrl+", "a key is missing"), ("Ctrl +P", "a key is missing"), ("Ctrl+Ctrl", "the same key twice"), (" ", "which keys?"),
    ("a b c d e", "5 chords, at most 4"), ("Ctrl+Alt+Shift+Win+Fn+A", "6 keys at once, at most 5"),
])
def test_a_shortcut_that_cannot_be_read_says_what_to_write(written: str, message: str) -> None:
    with pytest.raises(VidgenError) as info:
        parse_shortcut(written)
    assert message in str(info.value)


def load(make_project: Any, *actions: list[dict[str, Any]] | None, **scene: Any) -> Project:
    scene = {"id": "s", "type": "bar_chart", "params": {**BARS, "reveal": "all"}, "beats": beats(*actions), **scene}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 1.0})))


def test_validate_checks_the_shortcut_and_its_options(make_project: Any) -> None:
    acts = [
        {"press": "Ctrl+K Ctrl+S", "label": "Shortcuts", "at": 0.5}, {"press": 5, "until": "s_b2"},   # fine, on any scene
        {"press": ["Ctrl+C", "Ctrl+V"]}, {"action": "press"}, {"press": "Ctrl-P"}, {"press": "F5", "keep": True, "until": "s_b2"},
        {"press": "F5", "position": "middle"}, {"press": "F5", "color": "accent"},
    ]
    found = {p.location.removeprefix("scenes[0].beats[0].actions"): p.message for p in project_problems(load(make_project, acts, None))}
    assert list(found) == ["[2].target", "[3].target", "[4].target", "[5].keep", "[6].position", "[7].color"]
    assert "one shortcut per press action: write `- press: Ctrl+Shift+P`" in found["[2].target"]
    assert "which keys?: write `- press:" in found["[3].target"] and "Ctrl+P?" in found["[4].target"] and "give one of them" in found["[5].keep"]


def test_only_the_label_is_a_text_to_translate() -> None:
    extensions.load_builtins()
    data = minimal_config()
    data["scenes"][0]["beats"][0]["actions"] = [{"press": "Ctrl+S", "label": "Save"}]
    items, _ = extract_texts(data, *_lookups())
    assert {i.key: i.source for i in items if "actions" in i.key} == {"scenes.intro.beats.intro_b1.actions[0].label": "Save"}


# ----- lint ---------------------------------------------------------------------------------------------


def narration_context(make_project: Any, lines: list[str], *press: dict[str, Any] | None) -> SceneContext:
    """The scene's lines (3 s each) with the caps Ctrl and Shift on screen from the end of the last."""
    config = minimal_config()
    config["scenes"][0]["beats"] = [{"text": line, **({"actions": [act]} if act else {})} for line, act in zip(lines, press)]
    project = Project.load(make_project(config))
    ids = [f"intro_b{i + 1}" for i in range(len(lines))]
    activity = {"fps": 10, "beats": [{"id": b, "start": 3.0 * i, "end": 3.0 * i + 2.5} for i, b in enumerate(ids)]}
    caps = [text("c", [0, 0, 9, 9], "Ctrl"), text("s", [20, 0, 29, 9], "Shift")]
    frames = [{"beat": b, "time": 3.0 * i + 2.8, "objects": caps if b == ids[-1] else []} for i, b in enumerate(ids)]
    ctx = SceneContext("intro", activity, Path("."))
    ctx.narration = narration_picture(project, {"frames": frames}, activity, max_words=4)
    return ctx


def test_lint_knows_the_names_of_the_keys(make_project: Any) -> None:
    assert key_words("Ctrl+Shift+P Left") == {"ctrl", "control", "shift", "left"} | key_words("ArrowLeft")
    lines = ["A shift in how we work.", "Now press Control K."]   # the word "shift" before, in passing
    ctx = narration_context(make_project, lines, None, {"press": "Ctrl+Shift+K", "at": 0.4})
    ctrl, shift = ctx.narration.labels
    assert ctrl.hidden_until == shift.hidden_until == pytest.approx(3.0 + 0.4 * 2.5)   # the action's time, not the last still's
    assert list(said_before_shown(ctx, SaidBeforeShownRule())) == [] and list(unsaid_reveal(ctx, UnsaidRevealRule())) == []


# ----- drawing --------------------------------------------------------------------------------------------


def test_the_caps_step_aside_for_text(make_project: Any) -> None:
    bounds = Region(-6, -3, 6, 3)

    def at(position: str, *avoid: Region) -> float:
        return float(shortcut_spot(Square(1.0), bounds, position, list(avoid)).center[1])

    low, high = Region(-6, -3, 6, -1.6), Region(-6, 1, 6, 3)
    assert at("bottom") == at("bottom", high) == pytest.approx(-2.5) and at("top_left", low) == pytest.approx(2.5)
    assert -1.1 <= at("bottom", low) < -0.9 and 0.4 <= at("top", high) <= 0.5 and at("center", bounds) == 0
    assert at("bottom", bounds) == pytest.approx(-2.5)   # nowhere is clear: it stays


def test_the_caps_keep_their_place_and_size_in_the_view_when_the_camera_moves(make_project: Any) -> None:
    theme = extensions.activate(load(make_project, None))
    whole = frame_region()
    frame = Rectangle(width=whole.width, height=whole.height)
    scene: Any = SimpleNamespace(camera=SimpleNamespace(frame=frame), frame_width=whole.width)
    caps = Keycaps((("Ctrl", "P"),), "", 10.0, 1.0, theme)
    caps.move_to([3.0, -2.0, 0.0]).stay_in_view(scene)
    cap = caps.caps[0][0]
    height, travel, line = caps.height, cap.travel, cap.face.get_stroke_width()
    frame.scale(0.5).shift(UR)
    caps.update(0.1)
    assert caps.get_center() == pytest.approx([2.5, 0.0, 0.0])
    assert (caps.height, cap.travel, cap.face.get_stroke_width()) == pytest.approx((height / 2, travel / 2, line / 2))
    frame.scale(2.0).shift(-UR)
    caps.update(0.1)
    assert caps.get_center() == pytest.approx([3.0, -2.0, 0.0]) and caps.height == pytest.approx(height)


def test_nothing_of_the_lip_is_behind_the_face(make_project: Any) -> None:
    """It would show through while the cap fades."""
    theme = extensions.activate(load(make_project, None))
    cap = Keycaps((("P",),), "", 10.0, 1.0, theme).caps[0][0]
    points = cap.lip.points
    assert points[:, 1].min() == pytest.approx(cap.face.get_bottom()[1] - cap.travel)
    assert not ((abs(points[:, 0] - cap.face.get_x()) < cap.face.width / 4) & (points[:, 1] > cap.face.get_bottom()[1] + 1e-3)).any()


@pytest.fixture(scope="module")
def pressed(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """A rendered chart: two shortcuts in beat 1 (the second in the place of the first), a kept one
    in beat 2, one in a zoomed view in beat 3."""
    root = tmp_path_factory.mktemp("press")
    acts = [
        [{"press": "Ctrl+C", "label": "Copy"}, {"press": "Ctrl+K Ctrl+S", "at": 0.5}],
        [{"press": "F5", "keep": True, "sound": False, "position": "top_right"}],
        [{"zoom": "bar1", "scale": 2.0}, {"press": "Ctrl++", "position": "bottom_left"}],
        None,
    ]

    def make(data: dict[str, Any]) -> Path:
        (root / "video.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return root

    return render(load(make, *acts), "s", root / "media")


@pytest.mark.slow
@pytest.mark.render
def test_the_caps_last_their_beat_and_click_once_per_chord(pressed: Any) -> None:
    _, _, kept, zoomed = made = [u.action.made for u in pressed._actions.uses if u.kind.name == "press"]
    assert [bool(pressed.on_screen_parts(caps)) for caps in made] == [False, False, True, False]
    clicks = [(event.beat, event.time) for event in pressed.sfx_log if event.sound == "click"]
    assert [beat for beat, _ in clicks] == ["s_b1", "s_b1", "s_b1", "s_b3"]   # F5: no sound
    assert clicks[2][1] - clicks[1][1] == pytest.approx(0.4, abs=0.06)
    assert callout_area(kept).height == pytest.approx(callout_area(zoomed).height, rel=0.01)   # both as large as ever, the camera back
    frame = frame_region()
    assert all(area.x0 >= frame.x0 and area.x1 <= frame.x1 for area in map(callout_area, made))
