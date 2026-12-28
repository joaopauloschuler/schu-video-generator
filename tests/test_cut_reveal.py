"""A cut that keeps only some beats of a scene: each kept beat shows what the full video shows there.
The places a cut records, the steps each beat plays, what follows them (host, music, clip parts, the
fingerprint), and renders compared frame by frame with the same beats of the full video."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import minimal_config, write_clip, write_files
from test_actions import BULLETS, FPS, beats, render
from test_clip_pace import INFO
from test_quiz import PLANETS as QUIZ
from test_quiz import WIDE, built, frame
from test_video_clip import load as load_clip
from test_video_clip import movie_frames, params
from vidgen import extensions, musicfit
from vidgen.cartoon.host_directing import RevealStep, steps_per_beat
from vidgen.cartoon.directing import project_directions
from vidgen.cli import check_project
from vidgen.clip_pace import paced_timing
from vidgen.config import CUT_PLACES_KEY, CutPlaces
from vidgen.errors import VidgenError
from vidgen.layout import distribute, kept_steps
from vidgen.project import Project
from vidgen.render.fingerprint import fingerprint_inputs, input_digests
from vidgen.render.reasons import input_changes
from vidgen.shorts_suggest import suggest_shorts, write_suggestions


def cut_config(scene_type: str, scene_params: dict[str, Any], n_beats: int, *entries: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """A video of the one scene ``s`` with ``n_beats`` beats and the variant ``short``: a cut of ``entries``."""
    scene = {"id": "s", "type": scene_type, "params": scene_params, "beats": beats(*[None] * n_beats, words="one two three four")}
    cut = {"cut": {"scenes": [{"scene": "s", **entry} for entry in entries]}}
    settings = {"narration": {"pad": 0.2, "words_per_second": 4.0}, "variants": {"short": cut}, **overrides}
    return copy.deepcopy(minimal_config(scenes=[scene], **settings))


# ----- the steps of a kept beat -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("plan", "places", "steps"),
    [
        ([[0], [1], [2]], [0, 1, 2], [([], [0]), ([], [1]), ([], [2])]),
        ([[0], [1], [2], [3]], [2], [([0, 1], [2])]),
        ([[0], [1], [2], [3]], [0, 1], [([], [0]), ([], [1])]),               # a later beat's step never plays
        ([[0], [1], [2], [3]], [0, 3], [([], [0]), ([1, 2], [3])]),
        ([[0], [1], [2]], [2, 0, 1], [([0, 1], [2]), ([], []), ([], [])]),    # nothing is hidden again
        ([[0, 1], [2, 3]], [1], [([0, 1], [2, 3])]),
        ([[0], [1], [], []], [3], [([0, 1], [])]),
        (distribute(4, 3, closing=1), [1, 2], [([0], [1]), ([], [2, 3])]),
    ],
)
def test_steps_of_the_kept_beats(plan: list[list[int]], places: list[int], steps: list[tuple[list[int], list[int]]]) -> None:
    assert [tuple(beat) for beat in kept_steps(plan, places)] == steps


# ----- where the kept beats are in the full video ---------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "places"),
    [
        ({"beats": {"from": "s_b3"}}, CutPlaces((2, 3), 4)),
        ({"beats": {"to": "s_b2"}}, CutPlaces((0, 1), 4)),
        ({"beats": ["s_b4", "s_b1"]}, CutPlaces((3, 0), 4)),
        ({"beats": ["s_b2"], "params": {"title": "New", "characters": [{"name": "kit"}], "axes": {"grid": True}}}, CutPlaces((1,), 4)),
        ({}, None),
        ({"beats": {"from": "s_b1"}}, None),
        ({"beats": ["s_b1", "s_b2", "s_b3", "s_b4"]}, None),
        ({"beats": ["s_b2"], "type": "quote"}, None),
        ({"beats": ["s_b2"], "type": "bullets"}, CutPlaces((1,), 4)),
        ({"beats": ["s_b2"], "params": {"items": ["Fitted"]}}, None),
        ({"beats": ["s_b2"], "params": {"data": {"values": [1]}}}, None),
    ],
)
def test_a_cut_records_the_places_of_the_beats_it_keeps(entry: dict[str, Any], places: CutPlaces | None, make_project) -> None:
    root = make_project(cut_config("bullets", BULLETS, 4, entry))
    spec = Project.load(root, "short").config.scenes[0]
    assert spec.cut_places == places and spec.full_beats == (4 if places else len(spec.beats))
    assert spec.model_copy(update={"terms": False}).cut_places == places
    assert CUT_PLACES_KEY not in spec.model_dump() and Project.load(root).config.scenes[0].cut_places is None


def test_a_cut_that_takes_other_rows_of_a_data_file_spreads_them_over_its_beats(make_project) -> None:
    root = make_project(cut_config("bar_chart", {"data": {"file": "a.csv", "labels": "a", "values": "b"}}, 4, {"beats": ["s_b3", "s_b4"], "params": {"data": {"last": 2}}}))
    (root / "a.csv").write_text("a,b\nw,1\nx,2\ny,3\nz,4\n", encoding="utf-8")
    spec = Project.load(root, "short").config.scenes[0]
    assert spec.params["labels"] == ["y", "z"] and spec.cut_places is None


def test_a_scene_twice_in_a_cut_and_a_translated_cut_keep_their_places(make_project) -> None:
    twice = [{"beats": ["s_b2"]}, {"id": "again", "beats": {"from": "s_b3"}}]
    root = make_project(cut_config("bullets", BULLETS, 4, *twice, translations="fr.yaml"))
    (root / "fr.yaml").write_text("language: fr\nentries: {}\n", encoding="utf-8")
    assert [s.cut_places for s in Project.load(root, "short").config.scenes] == [CutPlaces((1,), 4), CutPlaces((2, 3), 4)]


def test_the_key_of_the_places_is_unknown_in_yaml(make_project) -> None:
    config = cut_config("bullets", BULLETS, 2, {})
    config["scenes"][0][CUT_PLACES_KEY] = {"kept": [1], "of": 2}
    with pytest.raises(VidgenError, match=CUT_PLACES_KEY):
        Project.load(make_project(config))


# ----- what follows the steps -----------------------------------------------------------------------------


def test_the_fingerprint_holds_the_places_of_a_cut_scene_only(make_project) -> None:
    def inputs(n_beats: int, variant: str | None = "short") -> dict[str, Any]:
        project = Project.load(make_project(cut_config("bullets", BULLETS, n_beats, {"beats": ["s_b2"]})), variant)
        with extensions.project_session(project):
            return fingerprint_inputs(project, "s")

    before, after = inputs(3), inputs(4)
    assert "cut_places" not in inputs(3, None)
    assert {key for key in after if after[key] != before[key]} == {"cut_places"}
    assert input_changes(input_digests(before), input_digests(after)) == ["the beats its cut leaves out changed"]


def test_host_and_music_follow_the_steps_a_kept_beat_plays(make_project) -> None:
    item, last = RevealStep("item"), RevealStep("item2", closing=True)
    assert steps_per_beat([item, item, item, last], 2, CutPlaces((1, 2), 3)) == [[1], [2, 3]]
    host = {"characters": [{"name": "dot"}], "host": "dot", "auto_direct": True}
    root = make_project(cut_config("bullets", {"items": BULLETS["items"][:3]}, 5, {"beats": ["s_b3", "s_b4", "s_b1"]}, **host))
    project = Project.load(root, "short")
    with extensions.project_session(project):
        directed = {d.beat: [a.describe() for a in d.actions] for d in project_directions(project)["s"]}
    assert directed == {"s_b3": ["host_point item3 (auto)"]}
    assert musicfit._type_reveal_beats(project.config.scenes[0]) == {0}


@pytest.mark.parametrize(
    ("steps", "places", "shown"),
    [
        # the kept beats start at 0, 2 and 5 s; in the full video every step has its beat
        ([{"at": 1}, {"at": 10}, {"at": 20}, {"at": 30}], (1, 2, 3), {0: 10, 1.9: 11.9, 2: 20, 5: 30}),
        ([{"at": 1}, {"at": 10}, {"at": 12}, {"at": 30}], (1, 3, 0), {0: 10, 1.9: 11.9, 2: 30, 5: 1}),
        ([{"at": 1}, {"at": 10}, {"at": 11}, {"at": 30}], (1, 3, 0), {1.9: 11}),                     # its part still ends at the next `at`
        ([{"at": 1}, {"at": 10}, {}, {}], (2, 3, 0), {0: 10, 1.9: 11.9, 2: 12, 4.9: 14.9, 5: 1}),    # no `at`: the part it is in
        ([{"at": 1}, {}, {}, {"at": 30}], (0, 2, 3), {0: 1, 2: 3, 4.9: 5.9, 5: 30}),                 # the same part plays on over a gap
        ([{}, {"at": 10}, {}, {}], (0, 2, 3), {0: 0, 1.9: 1.9, 2: 10, 5: 13}),
        ([{"at": 1}, {"at": 10, "freeze": True}, {}, {"at": 10}], (2, 3, 0), {0: 10, 1.9: 10, 2: 10, 3: 11, 5: 1}),
    ],
)
def test_each_kept_beat_plays_its_part_of_a_clip(steps: list[dict[str, Any]], places: tuple[int, ...], shown: dict[float, float]) -> None:
    timing = paced_timing(params(steps=steps), INFO, [0, 2, 5, 6], CutPlaces(places, 4))
    assert {t: timing.source_time(t) for t in shown} == pytest.approx(shown, abs=0.01)


def test_suggested_shorts_of_a_clip_with_at_validate(make_project, tmp_path: Path) -> None:
    steps = [{"at": 0.5}, {"at": 1.5}, {"at": 2.5}]
    lines = ["Now we open the menu and look at every one of its entries.", "Why this one? Because it is by far the most amazing!", "At last the file is saved here, and we are done!"]
    scene = {"id": "v", "type": "video_clip", "params": {"path": "assets/clip.mp4", "steps": steps}, "beats": [{"text": line} for line in lines]}
    project = load_clip(make_project, write_clip(tmp_path / "clip.mp4"), [scene])
    write_suggestions(project, suggest_shorts(project, min_seconds=5, max_seconds=7))
    names = list(Project.load(project.root).config.variants)
    assert len(names) == 3
    for name in names:
        short = Project.load(project.root, name)
        assert short.config.scenes[0].cut_places is not None and not check_project(short)


# ----- rendered: every frame of the kept beats as in the full video -------------------------------------------

SESSION = [{"command": "make", "output": "built"}, {"command": "ls", "output": "a.out"}, {"command": "clear", "clear": True}, {"command": "pwd", "output": "/tmp"}]
RECORDED = [{"command": "count", "stdout": f"{n} items\nout of 9", "exit_code": 0} for n in range(3)]
CALCULATIONS = {"symbols": [{"name": "d", "value": "10 m"}, {"name": "t", "value": "4 s"}],
                "calculations": [{"name": "v", "expr": "d/t"}, {"name": "x", "expr": "2*v*t"}]}
LIVE = {"series": [{"name": n, "x": [0, 1, 2, 3], "y": [0, k, k, 3 * k], "live": True, "readout": True} for n, k in (("a", 1), ("b", 2), ("c", 9))]}
MAP = {"view": "world", "pins": [{"lon": 2.3, "lat": 48.9, "label": "Paris"}],
       "steps": [["France"], {"pins": [{"lon": -74, "lat": 40.7, "label": "New York"}]}, {"pins": [{"lon": 139.7, "lat": 35.7, "label": "Tokyo"}]}]}


@pytest.mark.parametrize(
    ("kept", "answers", "thinking"),
    [([1, 2, 3], [2], 1), ([2, 3], [1], 0), ([1, 3], [1], None), ([1, 2], [], None), ([3, 2], [0], None)],
)
def test_a_quiz_cut_answers_in_the_beat_that_does_and_counts_down_right_before(kept: list[int], answers: list[int], thinking: int | None, make_project, tmp_path: Path) -> None:
    config = cut_config("quiz", QUIZ, 3, {"beats": [f"s_b{n}" for n in kept]})
    for beat in config["scenes"][0]["beats"][:2]:
        beat["pause"] = 3
    with frame(WIDE, tmp_path / "media"):
        scene = built(Project.load(make_project(config), "short"))
        assert [i for i in range(len(kept)) if scene._answers(i)] == answers and scene._thinking_beat() == thinking


@pytest.mark.render
@pytest.mark.slow
@pytest.mark.parametrize(
    ("scene_type", "scene_params", "kept", "of"),
    [
        ("bullets", BULLETS, [3], 4),
        ("bullets", BULLETS, [1, 2], 4),
        ("quiz", QUIZ, [2, 3], 4),    # it ends before the answer
        ("quiz", QUIZ, [3, 4], 4),
        ("terminal", {"steps": SESSION}, [2], 4),
        ("terminal", {"steps": SESSION}, [4], 4),
        ("terminal_compare", {"left": {"label": "Old", "steps": RECORDED}, "right": {"label": "New", "steps": RECORDED[::-1]}}, [3], 3),
        ("calculation", CALCULATIONS, [3, 4], 4),
        ("plot", LIVE, [3], 3),
        ("map", MAP, [3], 3),
    ],
)
def test_kept_beats_look_as_in_the_full_video(scene_type: str, scene_params: dict[str, Any], kept: list[int], of: int, make_project, tmp_path: Path) -> None:
    root = make_project(cut_config(scene_type, scene_params, of, {"beats": [f"s_b{n}" for n in kept]}))
    full = render(Project.load(root), "s", tmp_path / "full")
    short = render(Project.load(root, "short"), "s", tmp_path / "cut")
    lengths = [round(full.beat_window(n).window * FPS) for n in range(of)]
    start = sum(lengths[: kept[0] - 1])
    expected = movie_frames(full)[start : start + sum(lengths[n - 1] for n in kept)]
    frames = movie_frames(short)
    assert len(frames) == len(expected)
    differences = [float(np.abs(a.astype(int) - b.astype(int)).mean()) for a, b in zip(frames, expected)]
    assert max(differences) < 0.2, differences


@pytest.mark.render
@pytest.mark.slow
def test_a_step_that_plays_by_itself_settles_without_a_frame_or_a_sound(make_project, tmp_path: Path) -> None:
    root = make_project(cut_config("dots", {}, 3, {"beats": ["s_b3"]}))
    write_files(root, {"extensions/dots.py": '''
        from vidgen.api import *


        @scene("dots")
        class Dots(NarratedScene):
            def construct(self):
                self.dots = VGroup(*[Dot() for _ in range(3)]).arrange(RIGHT)
                self.reveal([lambda dot=dot: self.show(dot) for dot in self.dots])
                self.finish()

            def show(self, dot):
                self.sfx("pop")
                self.play(FadeIn(dot), run_time=0.4)
                self.wait_seconds(0.2)
                self.wait(0.2)
    '''})
    scene = render(Project.load(root, "short"), "s", tmp_path)
    assert all(scene.on_screen_parts(dot) for dot in scene.dots)
    assert float(scene.renderer.time) == pytest.approx(scene.beat_window(0).window, abs=0.5 / FPS)
    assert [event.time for event in scene.sfx_log] == [0.0] and [p.start for p in scene.play_log if not p.wait] == [0.0]
