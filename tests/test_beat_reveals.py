"""A beat's ``reveals: N``: the steps each beat gets, what follows them (cuts, host directing, music,
the fingerprint), the scene types that refuse it, and the heading that opens a first beat without a step."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_files
from test_actions import BULLETS
from test_cut_reveal import cut_config
from test_quiz import WIDE, frame
from vidgen import extensions, musicfit, registry
from vidgen.cartoon.host_directing import RevealStep, steps_per_beat
from vidgen.cli import project_problems
from vidgen.config import CutPlaces, parse_config
from vidgen.errors import VidgenError
from vidgen.gallery import guide_samples
from vidgen.layout import distribute, reveals_mismatch
from vidgen.project import Project
from vidgen.render.fingerprint import fingerprint_inputs, input_digests
from vidgen.render.pipeline import _check_scenes
from vidgen.render.reasons import input_changes

LINES = {"title": "Lines", "series": [{"name": n, "x": [0, 1, 2], "y": [0, k, 2 * k]} for n, k in (("a", 1), ("b", 2))]}
#: Types whose beats do not take ``reveals``, ``space`` as a subclass of ``web``.
REFUSED = {"3d", "web", "space", "orbit", "quiz", "calculation", "text_card", "stage", "video_clip", "terminal", "terminal_compare", "karyotype", "linkage_map", "image_compare"}


def with_reveals(config: dict[str, Any], *reveals: int | None) -> dict[str, Any]:
    """``config`` with these ``reveals`` on the beats of its first scene."""
    for beat, count in zip(config["scenes"][0]["beats"], reveals, strict=True):
        if count is not None:
            beat["reveals"] = count
    return config


def played(project: Project, media: Path, on_play: Callable[[Sequence[Any]], None] = lambda animations: None) -> dict[str, list[str]]:
    """The targets on screen after each beat of the scene ``s``, whose animations (given to ``on_play``)
    jump to their end: no frame is drawn."""
    shown: dict[str, list[str]] = {}
    with frame(WIDE, media):
        theme = extensions.activate(project)
        spec = project.scene("s")
        scene = registry.get(spec.type).cls(spec, project, theme)

        def after_beat(*_: Any) -> None:
            shown[scene.current_beat.id] = [t.names[0] for t in scene.targets if scene.is_shown(t)]

        def play(*animations: Any, **options: Any) -> None:
            on_play(animations)
            scene._apply_now(scene.compile_animations(*animations, **options))

        scene.play = play
        scene.wait_seconds, scene.finish = after_beat, lambda: None
        scene.construct()
        scene.wait_seconds = lambda seconds: None
        scene.tear_down()
    return shown


# ----- the plan --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("n_steps", "closing", "reveals", "plan"),
    [
        (3, 0, [0, None, None, None], [[], [0], [1], [2]]),
        (3, 0, [0, None, None], [[], [0, 1], [2]]),                  # the others share as without reveals
        (3, 0, [None, 0, None, None], [[0], [], [1], [2]]),
        (5, 0, [2, None, 1, None], [[0, 1], [2], [3], [4]]),
        (4, 0, [0, 3, None], [[], [0, 1, 2], [3]]),
        (3, 0, [2, 2, 2], [[0, 1], [2], []]),                         # too many: later beats get fewer
        (2, 0, [None, 2], [[], [0, 1]]),
        (4, 0, [0, 1, 1], [[], [0], [1, 2, 3]]),                      # no beat to share them: the last one
        (0, 0, [0, None], [[], []]),
        (4, 1, [0, None, None, None], [[], [0], [1], [2, 3]]),        # a closing step pushes no item off its beat
        (4, 1, [0, None, None, None, None], [[], [0], [1], [2], [3]]),
        (4, 1, [0, None, None, 1], [[], [0, 1], [2], [3]]),
        (4, 2, [None, 1, None], [[0], [1], [2, 3]]),
    ],
)
def test_steps_of_beats_with_reveals(n_steps: int, closing: int, reveals: list[int | None], plan: list[list[int]]) -> None:
    assert distribute(n_steps, len(reveals), closing, reveals) == plan


def test_without_a_number_the_plan_is_the_usual_one() -> None:
    for n_steps, n_beats, closing in ((0, 2, 0), (3, 5, 0), (7, 3, 0), (4, 4, 1), (4, 3, 1), (5, 0, 0)):
        usual = distribute(n_steps, n_beats, closing)
        assert distribute(n_steps, n_beats, closing, None) == distribute(n_steps, n_beats, closing, [None] * n_beats) == usual
    with pytest.raises(ValueError, match="2 entries for 3 beats"):
        distribute(3, 3, 0, [0, None])


def test_mismatched_numbers_are_told() -> None:
    assert reveals_mismatch(3, [0, None, 2]) is reveals_mismatch(3, [1, 2]) is None
    assert "add up to 4, but it has 3 reveal step(s); later beats show fewer" in str(reveals_mismatch(3, [4, None]))
    assert "the last beat also shows the 2 left" in str(reveals_mismatch(3, [0, 1]))


@pytest.mark.parametrize("value", [-1, 51, True, "2", 1.0])
def test_reveals_is_a_count(value: Any) -> None:
    with pytest.raises(VidgenError, match="reveals"):
        parse_config(with_reveals(cut_config("bullets", BULLETS, 1, {}), value))


# ----- cuts, host and music -----------------------------------------------------------------------------------


def test_a_cut_keeps_the_reveals_of_the_full_video(make_project) -> None:
    def spec(*reveals: int | None, **beats: Any) -> Any:
        config = with_reveals(cut_config("bullets", BULLETS, 4, {"beats": {"from": "s_b3"}}), *reveals)
        config["variants"]["short"]["cut"]["beats"] = beats
        return Project.load(make_project(config), "short").config.scenes[0]

    assert spec(None, None, None, None).cut_places == CutPlaces((2, 3), 4) and spec(None, None, None, None).full_reveals is None
    assert spec(0, None, None, 2).cut_places == CutPlaces((2, 3), 4, (0, None, None, 2))
    assert spec(0, None, None, 2).full_reveals == (0, None, None, 2)
    assert spec(0, None, None, 2, s_b3={"reveals": 0}, s_b4={"reveals": None}).full_reveals == (0, None, 0, None)
    assert spec(None, None, None, None, s_b4={"reveals": 2}).full_reveals == (None, None, None, 2)


def test_scene_host_and_music_agree(make_project, tmp_path: Path) -> None:
    config = with_reveals(cut_config("bullets", BULLETS, 5, {"beats": {"from": "s_b2", "to": "s_b3"}}), 0, None, None, 0, None)
    root = make_project(config)
    items = [RevealStep(f"item{n}") for n in range(1, 5)]
    for variant, plan, shown in (
        (None, [[], [0, 1], [2], [], [3]], {"s_b1": 0, "s_b2": 2, "s_b3": 3, "s_b4": 3, "s_b5": 4}),
        ("short", [[0, 1], [2]], {"s_b2": 2, "s_b3": 3}),
    ):
        project = Project.load(root, variant)
        spec = project.config.scenes[0]
        assert steps_per_beat(items, len(spec.beats), spec.cut_places, spec.full_reveals) == plan
        assert musicfit._type_reveal_beats(spec) == {beat for beat, steps in enumerate(plan) if steps}
        assert {beat: len(names) - 1 for beat, names in played(project, tmp_path).items()} == shown   # and the heading


# ----- which types take it ------------------------------------------------------------------------------------


def test_types_that_plan_their_beats_themselves_refuse_it(make_project) -> None:
    extensions.load_builtins()
    assert {entry.name for entry in registry.all() if entry.builtin and not entry.cls.takes_reveals} == REFUSED
    root = make_project(with_reveals(cut_config("terminal", {"steps": [{"command": "ls"}]}, 2, {}), None, 0))
    project = Project.load(root)
    assert [p.location for p in project_problems(project)] == ["scenes[0].beats[1].reveals"]
    with extensions.project_session(project), pytest.raises(VidgenError, match=r"scenes\[0\]\.beats\[1\]\.reveals: type 'terminal' does not take reveals"):
        _check_scenes(project)
    assert project_problems(Project.load(make_project(with_reveals(cut_config("bullets", BULLETS, 2, {}), 0, None)))) == []


def test_an_extension_type_that_asks_for_no_plan_is_warned_about(make_project, tmp_path: Path, caplog) -> None:
    root = make_project(with_reveals(cut_config("own", {}, 2, {}), 0, None))
    write_files(root, {"extensions/own.py": '''
        from vidgen.api import *


        @scene("own")
        class Own(NarratedScene):
            def construct(self):
                for beat, d in self.narrate_all():
                    self.wait_seconds(d)
    '''})
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        played(Project.load(root), tmp_path)
    assert "scene 's': its type 'own' does not follow the beats' reveals" in caplog.text


# ----- the fingerprint ----------------------------------------------------------------------------------------


def test_the_fingerprint_holds_reveals_only_when_a_beat_has_one(make_project) -> None:
    def inputs(*reveals: int | None, variant: str | None = None) -> dict[str, Any]:
        config = with_reveals(cut_config("bullets", BULLETS, 3, {"beats": ["s_b2"]}), *reveals)
        project = Project.load(make_project(config), variant)
        with extensions.project_session(project):
            return fingerprint_inputs(project, "s")

    without, with_one = inputs(None, None, None), inputs(0, None, None)
    assert "reveals" not in without and all("reveals" not in beat for beat in without["scene"]["beats"])
    assert {key for key in with_one if with_one[key] != without.get(key)} == {"reveals"}
    assert input_changes(input_digests(without), input_digests(with_one)) == ["how many reveal steps its beats show changed"]
    assert inputs(0, None, None, variant="short")["reveals"] == [0, None, None]   # that of a left-out beat


# ----- a first beat without a step --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("scene_type", "params", "first", "second"),
    [
        ("bullets", {**BULLETS, "items": BULLETS["items"][:2]}, ["heading"], ["heading", "item1"]),
        ("icon_grid", {"heading": "Gains", "items": [{"icon": "gauge", "label": "Speed"}, {"icon": "coins", "label": "Cost"}]}, ["heading"], ["heading", "item1"]),
        ("plot", LINES, ["axes", "title"], ["axes", "title", "legend", "series1"]),
    ],
)
def test_the_heading_opens_a_first_beat_without_a_step(
    scene_type: str, params: dict[str, Any], first: list[str], second: list[str], make_project, tmp_path: Path, caplog
) -> None:
    project = Project.load(make_project(with_reveals(cut_config(scene_type, params, 3, {}), 0, None, None)))
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        shown = played(project, tmp_path)
    assert (shown["s_b1"], shown["s_b2"]) == (first, second) and len(shown["s_b3"]) == len(second) + 1
    assert not caplog.records


def test_an_empty_first_beat_and_mismatched_reveals_are_warned_about_once(make_project, tmp_path: Path, caplog) -> None:
    config = with_reveals(cut_config("bullets", {"items": BULLETS["items"]}, 3, {"beats": {"from": "s_b2"}}), 0, 1, 1)
    root = make_project(config)
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        played(Project.load(root), tmp_path)
        messages = [record.getMessage() for record in caplog.records]
        caplog.clear()
        played(Project.load(root, "short"), tmp_path)
    assert len(messages) == 2 and "add up to 2, but it has 4" in messages[0] and "beat 's_b1' shows nothing of the scene" in messages[1]
    assert not caplog.records
    config["scenes"][0]["beats"][0]["actions"] = [{"reveal": "item1"}]
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        played(Project.load(make_project(config)), tmp_path)
    assert "shows nothing" not in caplog.text


@pytest.mark.slow
@pytest.mark.parametrize("scene_type", ["gwas", "metabolism", "mutation"])
def test_a_title_that_the_first_step_brings_in_too_comes_once(scene_type: str, make_project, tmp_path: Path) -> None:
    params = {"title": "A title", **guide_samples()[scene_type].config["params"]}
    project = Project.load(make_project(with_reveals(cut_config(scene_type, params, 2, {}), 0, None)))
    faded: list[Any] = []
    played(project, tmp_path, on_play=faded.extend)
    title = faded[0].mobject
    assert len(faded) > 1 and [a for a in faded if a.mobject is title] == faded[:1]
