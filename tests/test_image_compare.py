"""Scene type ``image_compare``: where the divider goes per beat, the picture's shape and columns,
labels that leave when their side gets narrow, dimming while the divider moves, cuts, and a tiny render."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from conftest import minimal_config
from test_actions import FPS, apply_beat_actions, beat_total, beats, plays, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_cut_reveal import cut_config
from test_fingerprint_assets import stale
from test_photos import apart
from test_quiz import TALL, WIDE, frame
from test_video_clip import movie_frames
from vidgen import extensions, registry
from vidgen.cli import project_problems
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.scenes.actions import dim_to
from vidgen.theme import Theme

RED, GREEN, BLUE = (220, 30, 30), (30, 200, 60), (40, 60, 230)
BEFORE = {"path": "assets/red.png", "label": "2000"}
AFTER = {"path": "assets/blue.png", "label": "2024"}


def compared(**params: Any) -> dict[str, Any]:
    return {"before": BEFORE, "after": AFTER, **params}


def write_pictures(root: Path) -> Path:
    """``red`` and ``blue`` (150 x 100, one colour each) and ``bands`` (300 x 100: green, blue, green)."""
    (root / "assets").mkdir(exist_ok=True)
    for name, colors in {"red": [RED], "blue": [BLUE], "bands": [GREEN, BLUE, GREEN]}.items():
        pixels = np.concatenate([np.full((100, 150 if len(colors) == 1 else 100, 3), color, dtype=np.uint8) for color in colors], axis=1)
        Image.fromarray(pixels).save(root / "assets" / f"{name}.png")
    return root


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None, **params: Any) -> Project:
    scene = {"id": "s", "type": "image_compare", "params": compared(**params), **({"beats": scene_beats} if scene_beats else {"duration": 3})}
    return Project.load(write_pictures(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}))))


def params_of(**params: Any) -> Any:
    return cls_of("image_compare").validate_params(compared(**params), Theme())


def played(project: Project) -> tuple[Any, list[Any]]:
    """The scene (inside a ``frame``) with its steps, not played yet."""
    scene = registry.get("image_compare").cls(project.scene("s"), project, extensions.activate(project))
    steps: list[Any] = []
    scene.reveal = lambda given, cap: steps.extend(given)
    scene.finish = lambda: None
    scene.construct()
    return scene, steps


def shown_labels(scene: Any) -> list[str]:
    return [side for side, label in scene.labels.items() if scene.is_shown(label)]


def colors(scene: Any, vertical: bool = False) -> list[tuple[int, ...]]:
    """The picture's colours along the way of the divider, through its middle."""
    pixels = scene.divided.image.pixel_array[..., :3]
    line = pixels[:, pixels.shape[1] // 2] if vertical else pixels[pixels.shape[0] // 2]
    return [tuple(int(c) for c in pixel) for pixel in line]


# ----- params, files, steps against beats ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("steps", "count", "positions"),
    [(None, 0, [1, 0.5]), (None, 1, [1, 0.5]), (None, 2, [1, 0.5]), (None, 3, [1, 0, 0.5]), (None, 5, [1, 0, 0.5]),
     (["after", 0.25, 1, "before"], 4, [0, 0.25, 1, 1])],
)
def test_positions(steps: list[Any] | None, count: int, positions: list[float]) -> None:
    assert params_of(steps=steps).positions(count) == positions


@pytest.mark.parametrize("step", [True, 1.5, -0.1, "Before", "0.5", None, float("nan"), [0.5]])
def test_a_wrong_step_gets_one_clear_message(step: Any) -> None:
    with pytest.raises(ValueError) as caught:
        params_of(steps=["before", step])
    assert caught.value.error_count() == 1   # type: ignore[attr-defined]
    assert "steps[1] must be before, after or a number from 0 to 1" in str(caught.value)


@pytest.mark.parametrize(
    ("params", "message"),
    [({"steps": []}, "at least 1 item"), ({"before": "red.png"}, "before"), ({"after": {**AFTER, "focus": [2, 0]}}, "less than or equal to 1"),
     ({"before": {**BEFORE, "focus": [0, 0]}}, "focus"), ({"direction": "diagonal"}, "horizontal")],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        params_of(**params)


def test_file_problems_name_the_side(make_project: Any) -> None:
    project = load(make_project, beats(None), before={"path": "assets/gone.png"}, after={"path": "assets/logo.svg"})
    found = {p.location: p.message for p in project_problems(project)}
    assert list(found) == ["scenes[0].params.before.path", "scenes[0].params.after.path"]
    assert "not found" in found["scenes[0].params.before.path"] and ".svg" in found["scenes[0].params.after.path"]


def test_a_picture_cut_short_is_an_error_that_names_it(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, beats(None))
    path = project.root / "assets" / "blue.png"
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (100, 150, 3), dtype=np.uint8)).save(path)
    path.write_bytes(path.read_bytes()[:20_000])
    with frame((160, 90), tmp_path), pytest.raises(VidgenError, match="scene 's': after.path: cannot read the picture assets/blue.png"):
        played(project)


@pytest.mark.parametrize(("count", "fits"), [(2, False), (3, True), (4, True), (0, True)])
def test_every_step_needs_a_beat(make_project: Any, count: int, fits: bool) -> None:
    problems = project_problems(load(make_project, beats(*[None] * count), steps=[1, 0, 0.5]))
    assert [(p.location, p.message) for p in problems] == ([] if fits else [("scenes[0].params.steps", "3 steps on 2 beats: every step needs a beat of its own")])


def test_a_render_refuses_more_steps_than_beats(make_project: Any, tmp_path: Path) -> None:
    with frame((160, 90), tmp_path), pytest.raises(VidgenError, match=r"scene 's': invalid params\n  params.steps: 2 steps on 1 beat:"):
        played(load(make_project, beats(None), steps=[1, 0]))


def test_a_cut_counts_the_beats_of_the_full_video(make_project: Any) -> None:
    root = write_pictures(make_project(cut_config("image_compare", compared(steps=[1, 0, 0.5]), 3, {"beats": ["s_b3"]})))
    assert project_problems(Project.load(root, "short")) == []


def test_a_changed_picture_makes_the_render_stale(make_project: Any) -> None:
    assert stale(load(make_project, beats(None)), "assets/blue.png") == {"s"}


# ----- layout (nothing rendered) ------------------------------------------------------------------------


@pytest.mark.parametrize("size", [WIDE, TALL], ids=["16:9", "9:16"])
@pytest.mark.parametrize("direction", ["horizontal", "vertical"])
def test_the_picture_keeps_the_shape_of_before_and_holds_everything(make_project: Any, tmp_path: Path, size: tuple[int, int], direction: str) -> None:
    project = load(make_project, beats(None), direction=direction, heading="The lake", steps=[0.5])
    with frame(size, tmp_path):
        scene, _ = played(project)
        picture = scene.divided.image
        assert picture.width / picture.height == pytest.approx(1.5, rel=0.01)
        assert safe_area_of(size).contains(picture, tolerance=0.02)
        before, after = (label.mobject for label in scene.labels.values())
        assert apart(before, after) and before.height == pytest.approx(after.height)
        assert (before.get_x() < after.get_x()) == (direction == "horizontal") and (before.get_y() > after.get_y() + 1) == (direction == "vertical")
        for share in (0, 0.01, 0.3, 0.98, 1):   # also near an edge nothing stands outside the picture
            scene.divided.show(share)
            for part in (scene.divided.mobject[1], before, after):
                assert np.all(part.get_corner([-1, -1, 0]) >= picture.get_corner([-1, -1, 0]) - 0.02)
                assert np.all(part.get_corner([1, 1, 0]) <= picture.get_corner([1, 1, 0]) + 0.02)


@pytest.mark.parametrize("direction", ["horizontal", "vertical"])
def test_each_side_of_the_divider_shows_its_picture(make_project: Any, tmp_path: Path, direction: str) -> None:
    project = load(make_project, beats(None), direction=direction)
    vertical = direction == "vertical"
    with frame((160, 90), tmp_path):
        scene, _ = played(project)
        for share in (1, 0.25, 0):
            scene.divided.show(share)
            line = colors(scene, vertical)
            edge = round(share * len(line))
            assert set(line[:edge]) <= {RED} and set(line[edge:]) <= {BLUE}
        scene.divided.show(0.25)
        middle, corner = scene.divided.mobject[1].get_center(), scene.divided.image.get_corner([-1, 1, 0])
        moved = (corner - middle)[1] / scene.divided.image.height if vertical else (middle - corner)[0] / scene.divided.image.width
        assert moved == pytest.approx(0.25, abs=0.01)


def test_after_is_cut_around_its_focus_with_a_warning(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    middles = []
    for focus in ([0.0, 0.5], [0.5, 0.5]):
        project = load(make_project, beats(None), after={"path": "assets/bands.png", "focus": focus}, steps=["after"])
        with caplog.at_level(logging.WARNING), frame((160, 90), tmp_path):
            line = colors(played(project)[0])
            middles.append((line[0], line[len(line) // 2]))
        assert "after (300 x 100) has another shape than before (150 x 100)" in caplog.text
        caplog.clear()
    assert middles[0][0] == GREEN and middles[1][1] == BLUE and middles[0] != middles[1]


def test_pictures_of_nearly_one_shape_get_no_warning(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, beats(None))
    Image.new("RGB", (302, 200), BLUE).save(project.root / "assets" / "blue.png")
    with caplog.at_level(logging.WARNING), frame((160, 90), tmp_path):
        played(project)
    assert caplog.text == ""


@pytest.mark.parametrize(("label", "warned"), [("Before the dam was built", False), ("A label with far too many words to stand in the corner of any picture, " * 3, True)])
def test_a_long_label_shrinks_both_then_warns(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, label: str, warned: bool) -> None:
    project = load(make_project, beats(None), before={**BEFORE, "label": label})
    with caplog.at_level(logging.WARNING), frame(WIDE, tmp_path):
        scene, _ = played(project)
        assert scene.labels["before"].mobject.width <= 0.45 * scene.divided.image.width
    assert ("the labels do not fit" in caplog.text) == warned


def test_before_and_after_are_readable_on_phone_screenshots(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, beats(None), before={**BEFORE, "label": "Before"}, after={**AFTER, "label": "After"})
    for name in ("red", "blue"):
        Image.new("RGB", (117, 253), RED).save(project.root / "assets" / f"{name}.png")
    with caplog.at_level(logging.WARNING), frame(WIDE, tmp_path):
        played(project)
    assert caplog.text == ""


# ----- steps ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("direction", ["horizontal", "vertical"])
def test_a_label_leaves_with_its_side_and_comes_back(make_project: Any, tmp_path: Path, direction: str) -> None:
    project = load(make_project, beats(*[None] * 5), direction=direction, steps=[1, 0.5, 0.05, 0.05, 0.6])
    with frame((160, 90), tmp_path):
        scene, steps = played(project)
        seen = []
        for step in steps:
            scene._apply_now(step())
            seen.append((scene.divided.share, shown_labels(scene)))
        assert seen == [(1, ["before"]), (0.5, ["before", "after"]), (0.05, ["after"]), (0.05, ["after"]), (0.6, ["before", "after"])]


def test_a_label_is_gone_before_the_divider_reaches_it(make_project: Any, tmp_path: Path) -> None:
    with frame((160, 90), tmp_path):
        scene, steps = played(load(make_project, beats(None, None), steps=[1, 0]))
        scene._apply_now(steps[0]())
        sweep, *fades = steps[1]()
        assert [type(fade).__name__ for fade in fades] == ["Fade", "Fade"]
        plates = [label.mobject[0] for label in scene.labels.values()]
        for fade in fades:
            fade.begin()
        for alpha in np.linspace(0, 1, 41):
            for animation in (sweep, *fades):
                animation.interpolate(alpha)
            line = scene.divided.mobject[1][0]
            assert all(apart(line, plate) for plate in plates if plate.get_fill_opacity() > 0.01)
        assert [plate.get_fill_opacity() > 0.5 for plate in plates] == [False, True]


def test_a_label_revealed_early_is_not_revealed_again(make_project: Any, tmp_path: Path) -> None:
    with frame((160, 90), tmp_path):
        scene, steps = played(load(make_project, beats(None, None)))
        scene._apply_now(scene.entrance("label:after"))
        for step, count in zip(steps, (2, 1)):
            animations = step()   # picture and label:before, then only the divider
            assert len(animations) == count
            scene._apply_now(animations)


@pytest.mark.parametrize(
    ("actions", "applied", "labels", "warnings"),
    [
        ([{"highlight": "label:before"}], [False], ["after"], 1),
        ([{"dim": "label:before"}, {"zoom": "label:before"}, {"mark_as": "label:before", "to": "wrong"}], [False] * 3, ["after"], 3),
        ([{"highlight": "label:*"}], [True], ["after"], 1),                                       # the one still there
        ([{"highlight": "label:before"}, {"reveal": "label:before"}], [True, True], ["before", "after"], 0),   # brought back now
        ([{"highlight": "label:before"}, {"transform": "label:after", "into": "label:before"}], [True, True], ["before"], 0),   # likewise
        ([{"highlight": "label:before"}, {"reveal": "label:after"}], [False, True], ["after"], 1),   # the other one does not bring it back
        ([{"callout": None, "area": [0.1, 0.1, 0.2, 0.2]}], [True], ["after"], 0),
    ],
    ids=["gone", "every_action", "pattern", "revealed", "transformed", "other_revealed", "area"],
)
def test_an_action_leaves_out_a_label_that_has_left(
    make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, actions: list[dict[str, Any]], applied: list[bool], labels: list[str], warnings: int
) -> None:
    with caplog.at_level(logging.WARNING), frame((160, 90), tmp_path):
        scene, steps = played(load(make_project, beats(None, actions), steps=["before", "after"]))
        for step in steps:
            scene.settle_steps([step])
        assert [use.applied for use in apply_beat_actions(scene, "s_b2")] == applied
        assert shown_labels(scene) == labels
    assert caplog.text.count("left the screen earlier") == warnings


def test_an_action_on_a_callout_that_was_left_out_does_nothing(make_project: Any, tmp_path: Path) -> None:
    acts = beats(None, [{"callout": "label:before", "name": "note"}], [{"dim": "note"}])
    with frame((160, 90), tmp_path):
        scene, steps = played(load(make_project, acts, steps=["before", "after", "after"]))
        for step in steps:
            scene.settle_steps([step])
        assert [use.applied for beat in ("s_b2", "s_b3") for use in apply_beat_actions(scene, beat)] == [False, False]


def test_an_action_shows_a_label_not_seen_yet_and_its_undoing_leaves_a_gone_one_away(make_project: Any, tmp_path: Path) -> None:
    acts = beats([{"highlight": "label:after"}, {"dim": "label:before", "until": "s_b2"}], None)
    with frame((160, 90), tmp_path):
        scene, steps = played(load(make_project, acts, steps=["before", "after"]))
        scene.settle_steps([steps[0]])
        apply_beat_actions(scene, "s_b1")
        assert shown_labels(scene) == ["before", "after"]
        scene.settle_steps([steps[1]])
        apply_beat_actions(scene, "s_b1", undo=True)
        assert shown_labels(scene) == ["after"]


def test_a_dim_survives_the_moving_divider(make_project: Any, tmp_path: Path) -> None:
    """The dim began before the move and ends after it: it writes the pixels it saved, the updater the right columns."""
    with frame((160, 90), tmp_path):
        scene, steps = played(load(make_project, beats(None, None), steps=[1, 0.25]))
        scene._apply_now(steps[0]())
        dim, (sweep, *_) = dim_to(scene.picture, scene.picture.mobject, 0.4), steps[1]()
        for animation in (dim, sweep):
            animation.begin()
        for alpha in (0.5, 1.0):
            sweep.interpolate(alpha)
            dim.interpolate(alpha)
            scene.update_mobjects(0.1)
        line = colors(scene)
        edge = round(0.25 * len(line))
        assert set(line[:edge]) == {RED} and set(line[edge:]) == {BLUE}
        assert int(scene.divided.image.pixel_array[..., 3].max()) == round(0.4 * 255)


# ----- rendering ------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_the_divider_moves_within_the_beats_and_a_cut_starts_where_it_stood(make_project: Any, tmp_path: Path) -> None:
    root = write_pictures(make_project(cut_config("image_compare", compared(steps=[1, 0, 0.5]), 4, {"beats": ["s_b3", "s_b4"]})))
    full, short = render(Project.load(root), "s", tmp_path / "full"), render(Project.load(root, "short"), "s", tmp_path / "cut")
    assert float(full.renderer.time) == pytest.approx(beat_total(full), abs=1.5 / FPS)
    assert [len(plays(full, f"s_b{n}")) for n in (1, 2, 3, 4)] == [1, 1, 1, 0]
    frames = movie_frames(short)
    expected = movie_frames(full)[-len(frames):]
    assert max(float(np.abs(a.astype(int) - b.astype(int)).mean()) for a, b in zip(frames, expected)) < 0.2
    row = frames[-1].shape[0] * 3 // 4   # below the handle and the labels
    assert [int(np.argmax(frames[k][row, x])) for k, x in ((0, 50), (-1, 50), (-1, 110))] == [2, 0, 2]   # blue; red, blue
