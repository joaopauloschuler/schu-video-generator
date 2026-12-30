"""``duration:`` on a scene with beats: the last beat waits until then, everything that times the scene agrees
with a silent scene of that length, a line that does not fit is an error, and what cuts do with it."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from manim import tempconfig
from test_beat_start import _config, _long_scene
from test_pad_from import FPS, built, talk

from vidgen import extensions
from vidgen.activity import _window_keys
from vidgen.audio_only import plan_audio, scene_slots
from vidgen.browser.timing import clip_plan, planned_still_frames
from vidgen.cli import validate_warnings
from vidgen.cuts import apply_cut
from vidgen.film_timings import planned_timings
from vidgen.overlap import start_problems
from vidgen.project import Project
from vidgen.render.disk import _scene_seconds
from vidgen.render.pipeline import render_project
from vidgen.shorts_suggest import timed_beats
from vidgen.sound_design import _clip_beat_starts
from vidgen.videogen.shots import _windows
from vidgen.videoplan import VideoPlan
from vidgen.word_anchors import _audio_window

LINES: list[tuple[dict[str, Any], Any]] = [({"start": 1.0}, (0.0, 1.0, 0.5)), ({}, (0.1, 1.0, 0.0)), ({"start": 5.04}, (0.0, 1.0, 0.7))]


def lasting(make_project, duration: float, lines: list[tuple[dict[str, Any], Any]] = LINES, pad_from: str | None = None, folder: str = "p", **extra: Any) -> Project:
    """:func:`~test_pad_from.talk` with its first scene lasting ``duration``."""
    project = talk(make_project, pad_from, lines, folder=folder, **extra)
    project.config.scenes[0].duration = duration
    return project


@pytest.mark.parametrize("pad_from", ["file", "speech"])
@pytest.mark.parametrize("duration", [6.85, 8.0, 9.27])
@pytest.mark.parametrize("outro", [0.0, 0.5, 0.33])
def test_everything_agrees_with_a_silent_scene_of_that_length(make_project, monkeypatch, pad_from: str, duration: float, outro: float) -> None:
    from vidgen.scenes.text_card import TextCard

    monkeypatch.setattr(TextCard, "outro", outro)
    project = lasting(make_project, duration, pad_from=pad_from)
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        scene = built(project)
        starts = scene.beat_starts()
        frames, stills = clip_plan(scene, 0)[1], planned_still_frames(scene)
        plan = VideoPlan(project, FPS)
        slot = scene_slots(project, plan_audio(project).scenes)[0]
        last = scene.beat_window(2)
        rest = _window_keys(scene, "talk_b3")["rest"]
        assert _windows(project, project.scene("talk"), FPS)[-1] == pytest.approx(starts[-1] - starts[-2])
        assert _clip_beat_starts(project, slot) == pytest.approx(starts, abs=0.5 / FPS + 1e-9)
        assert _audio_window(project, project.scene("talk"), 2, scene.beat_duration(2)).body == pytest.approx(last.body, abs=1 / FPS)
        silent = project._copy(project.config.model_copy(deep=True))
        silent.config.scenes[0].beats = []
        assert VideoPlan(silent, FPS).scenes[1].start == pytest.approx(plan.scenes[1].start)
    assert frames == round(plan.scenes[1].start * FPS) and abs(frames / FPS - duration) <= 1 / FPS + 1e-9
    assert stills[-1] == round(starts[-1] * FPS) - 1
    assert last.body == pytest.approx(min(1.7 if pad_from == "file" else 1.0, last.window), abs=0.02)
    assert last.window == pytest.approx(last.body + rest) and last.shape.plain
    assert start_problems(project) == ([], [])


def test_a_last_line_that_does_not_fit(make_project) -> None:
    project = lasting(make_project, 5.5)
    ((problem,), warnings) = start_problems(project)
    assert problem.location == "scenes[0].duration" and not warnings
    assert problem.message.startswith("its last line ('talk_b3') ends 0.54 s after duration: 5.5; shorten it")
    # one that goes on under the last beat counts too; one that the next beat cuts does not
    under: list[tuple[dict[str, Any], Any]] = [({}, (0.0, 4.0, 0.0)), ({"start": 1.0, "voice": "a_voice"}, (0.0, 1.0, 0.0))]
    ((problem,), warnings) = start_problems(lasting(make_project, 3.0, under, folder="under"))
    assert "('talk_b1') ends 1.00 s after duration: 3" in problem.message and not warnings
    under[1][0]["interrupt"] = True
    assert start_problems(lasting(make_project, 3.0, under, folder="cut"))[0] == []


def test_the_fade_out_is_within_the_duration(make_project) -> None:
    project = lasting(make_project, 6.3)
    project.config.scenes[0].type = "title"
    project.config.scenes[0].params = {"title": "Hi"}
    ((problem,), _) = start_problems(project)
    assert "ends 0.24 s after the fade-out starts (0.5 s before the end of duration: 6.3)" in problem.message


def test_estimated_lines_only_warn_and_the_scene_keeps_its_length(make_project) -> None:
    project = Project.load(make_project(_config({}, {"start": 3.0})))
    project.config.scenes[0].duration = 3.5
    assert start_problems(project)[0] == []
    (warning,) = start_problems(project)[1]
    assert warning == ("scene 'talk': its last line ('talk_b2') ends 0.50 s after duration: 3.5; shorten it, start it earlier or give the scene a longer duration "
                       "(estimated: no audio yet)")
    assert warning in validate_warnings(project)
    with extensions.project_session(project):
        assert VideoPlan(project, 30).duration == pytest.approx(3.5)
    assert project.estimated_duration() == 3.5 == _scene_seconds(project, False, "talk")


def test_an_audio_only_render_in_speech_timing_ignores_it(make_project) -> None:
    pacing = {"timing": "speech", "lead_in": 0}
    one = plan_audio(lasting(make_project, 6.1, pacing=pacing))
    assert one.scenes[0].duration == plan_audio(talk(make_project, None, LINES, folder="q", pacing=pacing)).scenes[0].duration
    assert start_problems(lasting(make_project, 5.5, folder="r", pacing=pacing, audio_only=True)) == ([], [])


@pytest.mark.parametrize(("kept", "changes", "duration"), [
    ({"from": "talk_b2"}, {}, 27.6),                            # counted from b2's start
    ({"from": "talk_b2"}, {"talk_b2": {"start": 1.5}}, 29.1),
    ({"to": "talk_b4"}, {}, None),                              # the last beat is left out
    (["talk_b1", "talk_b4", "talk_b5"], {}, 40.0),              # b4 has a start
    (["talk_b1", "talk_b5"], {}, None),                         # nothing says where b5 is
    ({"from": "talk_b5"}, {}, None),
    ({"from": "talk_b1"}, {}, 40.0),
])
def test_cuts(kept: Any, changes: dict[str, Any], duration: float | None) -> None:
    data = _long_scene(1.0, 12.4, None, 20.1, None)
    data["scenes"][0]["duration"] = 40.0
    cut = {"scenes": [{"scene": "talk", "beats": kept}], "beats": changes}
    assert apply_cut({**data, "cut": cut})[0]["scenes"][0].get("duration") == duration
    cut["scenes"][0]["duration"] = 9.0
    assert apply_cut({**data, "cut": cut})[0]["scenes"][0]["duration"] == 9.0
    assert data["scenes"][0]["duration"] == 40.0


def test_shorts_open_only_where_the_duration_can_be_counted(make_project) -> None:
    data = _long_scene(1.0, 5.0, None)
    data["scenes"][0]["duration"] = 12.0
    beats, _ = timed_beats(Project.load(make_project(data)))
    assert [b.can_open for b in beats] == [True, True, False] and beats[-1].end == pytest.approx(12.0)


@pytest.mark.slow
@pytest.mark.render
def test_a_web_film_in_one_scene_is_rendered_as_long_as_it_says(make_project) -> None:
    """One page, two lines at their seconds, the silence that ends the last recording past the scene's end."""
    project = lasting(make_project, 3.2, [({"start": 0.5}, (0.0, 1.0, 0.2)), ({"start": 2.0}, (0.0, 1.0, 0.9))])
    config = yaml.safe_load((project.root / "video.yaml").read_text(encoding="utf-8"))
    config["scenes"][0].update(type="web", duration=3.2, params={"script": "extensions/film.js", "fade": False, "split": True})
    (project.root / "video.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    project = Project.load(project.root)
    (project.root / "extensions").mkdir(exist_ok=True)
    (project.root / "extensions" / "film.js").write_text(
        "export function frame(t, ctx) { const g = ctx.canvas.getContext('2d'); g.fillStyle = 'red'; g.fillRect(0, 0, t * 40, 90); }", encoding="utf-8")
    planned = planned_timings(project, FPS)
    timings = render_project(project).timings
    assert [s["start"] for s in timings["scenes"]] == [0.0, pytest.approx(3.2)] == [s["start"] for s in planned["scenes"]]
    assert [b["start"] for b in timings["scenes"][0]["beats"]] == pytest.approx([0.5, 2.0])
    assert timings["duration"] == pytest.approx(4.2, abs=0.05)
