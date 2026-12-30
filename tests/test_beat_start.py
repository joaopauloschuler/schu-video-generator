"""A beat's ``start:`` (seconds from the scene's start): the windows it makes, that everything that times
beats agrees on them, its errors and warnings, and what cuts, cold opens and audio-only renders do with it."""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from conftest import minimal_config
from manim import tempconfig
from pydantic import ValidationError
from test_pad_from import BEATS, FPS, PAD, built, talk

from vidgen import extensions
from vidgen.activity import _window_keys
from vidgen.audio_only import plan_audio, scene_slots
from vidgen.browser.timing import clip_plan, planned_still_frames
from vidgen.cartoon.directing import _joined_windows
from vidgen.cli import validate_warnings
from vidgen.config import LintConfig, VideoConfig
from vidgen.cuts import apply_cut
from vidgen.delivery import apply_delivery
from vidgen.dub_track import fit_lines
from vidgen.errors import VidgenError
from vidgen.film_timings import film_timings, planned_timings
from vidgen.lint import timing_rules
from vidgen.lint.rules import SceneContext
from vidgen.overlap import BeatWindow, SpokenLine, VoiceShape, beat_windows, line_seconds, start_problems
from vidgen.project import Project
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.pipeline import render_project
from vidgen.scene import NarratedScene
from vidgen.scenes.image import Image
from vidgen.sfx import RATE, decode_audio
from vidgen.shorts_suggest import timed_beats
from vidgen.sound_design import _clip_beat_starts, clip_sound
from vidgen.subtitles import cues_from_timings
from vidgen.videogen.shots import _windows
from vidgen.videoplan import VideoPlan
from vidgen.word_anchors import _audio_window

#: A time before the first line; a start in a pause; one that overlaps the line before; one that cuts it;
#: one in the silence that ends the MP3 before; and beats without a start between them.
STARTED: list[tuple[dict[str, Any], tuple[float, float, float] | None]] = [
    ({"start": 1.04}, (0.0, 1.0, 0.8)),
    ({"start": 4.0, "voice": "a_voice"}, (0.1, 1.2, 0.0)),
    ({"start": 4.93, "voice": "b_voice"}, (0.2, 0.5, 0.5)),
    ({}, (0.05, 1.0, 0.3)),
    ({"start": 6.9, "interrupt": True}, (0.1, 0.9, 0.6)),
    ({"start": 8.4}, None),
    ({}, (0.7, 0.6, 0.0)),
]


def test_windows_until_a_start() -> None:
    def window(start: float, follower: dict[str, Any] | None = None, **line: Any) -> BeatWindow:
        return beat_windows([SpokenLine(2.0, 1.8, **line), SpokenLine(1.0, 1.0, start=start, **(follower or {}))], 0.4)[0]

    assert window(5.0) == BeatWindow(2.0, 3.0, 2.0)
    assert window(5.0, speech_start=0.1) == BeatWindow(1.8, pytest.approx(3.2), 1.8)
    assert window(1.9) == BeatWindow(1.9, 0.0, 1.9)                    # in the MP3's silent end: nothing overlaps
    assert window(1.5) == BeatWindow(1.5, 0.0, 2.0, VoiceShape(dip_from=1.5), pytest.approx(0.3))
    assert window(1.5, {"interrupt": True}) == BeatWindow(1.5, 0.0, 1.5, VoiceShape(cut=1.5), pytest.approx(0.3))
    assert window(5.0, {"interrupt": True}) == BeatWindow(2.0, 3.0, 2.0)   # nothing left to cut
    assert beat_windows([SpokenLine(2.0, 1.8, start=4.0), SpokenLine(1.0, 1.0, start=5.0)], 0.4)[0].window == pytest.approx(1.0)   # both count from the scene's start
    # each start in whole frames of the scene, not of the beat before
    lines = [SpokenLine(0.3, 0.3, start=0.26), *(SpokenLine(0.3, 0.3, start=0.26 + 0.55 * k) for k in range(1, 9))]
    at = [round(0.26 * FPS)]
    for w in beat_windows(lines, 0.4, FPS):
        at.append(at[-1] + round(w.window * FPS))
    assert at[:-1] == [round(line.start * FPS) for line in lines]


@pytest.mark.parametrize("pad_from", ["file", "speech"])
def test_everything_that_times_beats_agrees(make_project, pad_from: str) -> None:
    project = talk(make_project, pad_from, STARTED)
    spec = project.scene("talk")
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        scene = built(project)
        starts = scene.beat_starts()
        windows = [scene.beat_window(beat) for beat in scene.beats]
        spans, clip_frames = clip_plan(scene, 0)
        stills = planned_still_frames(scene)
        plan = VideoPlan(project, FPS)
        audio = plan_audio(project).scenes[0]
        slot = scene_slots(project, [audio])[0]
        keys = [_window_keys(scene, beat.id) for beat in scene.beats]
        assert Image._moving_time(scene) == pytest.approx(starts[-1], abs=0.5 / FPS + 1e-9)
        joined = set(_joined_windows(project, spec))
    frames = [round(start * FPS) for start in starts]
    assert [frames[k] for k in (0, 1, 2, 4, 5)] == [10, 40, 49, 69, 84]   # where the config says, in whole frames
    planned = plan.scenes[0].beats
    assert [round(b.start * FPS) for b in planned] == frames[:-1] == [round(s.start * FPS) for s in spans]
    heard = [round(w.heard, 6) for w in windows]
    assert [round(b.end - b.start, 6) for b in planned] == heard == [round(s.end - s.start, 6) for s in spans]
    assert plan.scenes[1].start == pytest.approx(starts[-1] + scene.outro) and clip_frames == round(plan.scenes[1].start * FPS)
    assert min(stills) >= frames[0] and {f - 1 for f in frames[1:]} <= set(stills)
    assert [round(b.start * FPS) for b in audio.beats] == frames[:-1] and [b.shape for b in audio.beats] == [w.shape for w in windows]
    assert _windows(project, spec, FPS) == pytest.approx(np.diff(starts))
    assert _clip_beat_starts(project, slot) == pytest.approx(starts, abs=0.5 / FPS + 1e-9)
    assert [w.joined for w in windows] == [False, True, False, True, False, False, False]
    assert joined == {"talk_b2", "talk_b4"}
    for k, window in enumerate(windows):
        assert _audio_window(project, spec, k, scene.beat_duration(k)).body == pytest.approx(window.body, abs=1 / FPS)
        assert _audio_window(project, spec, k, scene.beat_duration(k)).joined == window.joined
    assert keys[0]["rest"] == pytest.approx(3.0 - heard[0]) and set(keys[1]) == {"window"}
    assert (keys[2]["overlap"], keys[2]["from_start"]) == (pytest.approx(0.4, abs=0.02), True) and "interrupt" not in keys[2]
    assert keys[4]["interrupt"] and keys[4]["overlap"] > 0 and keys[4]["from_start"] and "overlap" not in keys[5]
    # the join's timings, vidgen timings and the subtitles
    listed = [b for s in planned_timings(project, FPS)["scenes"] for b in s["beats"]]
    assert [b["start"] for b in listed] == pytest.approx(starts[:-1])
    assert [b["start"] for b in film_timings(project)["scenes"][0]["beats"]] == pytest.approx(starts[:-1])
    cues = cues_from_timings({"scenes": [{"id": "talk", "beats": listed}]}, project.audio_dir)
    assert cues[0].start >= 1.0 and [round(c.start * FPS) for c in cues][:2] == frames[:2]


def test_without_start_nothing_changes(make_project) -> None:
    project = talk(make_project, None, BEATS)
    before = scene_fingerprint(project, "talk")
    project.config.scenes[0].beats[1].start = 9.0
    assert scene_fingerprint(project, "talk") != before
    project.config.scenes[0].beats[1].start = None
    assert scene_fingerprint(project, "talk") == before


def test_a_fraction_counts_over_the_line_a_start_does_not_join(make_project) -> None:
    project = talk(make_project, "speech", STARTED)
    assert line_seconds(project, "talk_b1", 1.8) == pytest.approx(1.0, abs=0.011)   # its speech
    assert line_seconds(project, "talk_b2", 1.3) == 1.3                              # joined: as with overlap


def _config(*beats: dict[str, Any], **extra: Any) -> dict[str, Any]:
    scene = {"id": "talk", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": "one two", **b} for b in beats]}
    return minimal_config(scenes=[scene], voices={"a_voice": {"voice_id": "a"}}, narration={"pad": PAD, "words_per_second": 2.0}, **extra)


@pytest.mark.parametrize(("beats", "message"), [
    ([{}, {"start": 3, "overlap": 0.2}], "start with overlap"),
    ([{"pause": 2}, {"start": 3}], r"beats\[1\] start: .*the pause of 'talk_b1' says nothing"),
    ([{}, {"start": 0.1}], r"beats\[1\] start: 0.1 is too early: 'talk_b1' starts at 0 s"),
    ([{"start": 5}, {}, {"start": 5.3}], r"beats\[2\] start: 5.3 is too early: 'talk_b1' starts at 5 s"),
    ([{"start": -1}], "greater than or equal to 0"),
])
def test_config_errors(beats: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        VideoConfig.model_validate(_config(*beats))


def test_a_start_before_the_line_before_is_an_error_once_it_is_recorded(make_project) -> None:
    beats: list[tuple[dict[str, Any], Any]] = [({}, None), ({}, None), ({"start": 1.45}, None)]
    guessed = talk(make_project, None, beats)
    assert start_problems(guessed)[0] == []
    (warning,) = start_problems(guessed)[1]
    assert warning.startswith("scene 'talk' beat 'talk_b3': start: 1.45 is too early: beat 'talk_b2' starts at 1.40 s (estimated: no audio yet)")
    assert warning in validate_warnings(guessed)
    beats[0] = ({}, (0.0, 1.5, 0.5))
    ((problem,), warnings) = start_problems(talk(make_project, None, beats, folder="recorded"))
    assert problem.location == "scenes[0].beats[2].start" and "starts at 2.40 s, and a beat lasts at least 0.2 s" in problem.message and not warnings


@pytest.mark.parametrize(("second", "expected"), [
    ({"start": 0.9}, "talk_b2 starts 0.10 s before talk_b1 ends, so one voice says both at once"),
    ({"start": 0.9, "interrupt": True}, "talk_b2 starts 0.10 s before talk_b1 ends, so 'talk_b1' is cut there"),
    ({"start": 0.9, "voice": "a_voice"}, None),
    ({"start": 1.2}, None),
])
def test_a_line_too_long_for_the_next_start_warns(make_project, second: dict[str, Any], expected: str | None) -> None:
    project = talk(make_project, None, [({}, (0.0, 1.0, 0.8)), (second, (0.0, 1.0, 0.0))])
    said = [w for w in validate_warnings(project) if "talk_b2" in w and ("same voice" in w or "starts" in w)]
    assert ([expected in w for w in said] == [True]) if expected else said == []


def test_a_line_that_outlasts_the_beats_after_it_warns(make_project) -> None:
    beats: list[tuple[dict[str, Any], Any]] = [({}, (0.0, 5.0, 0.5)), ({"start": 1.0, "voice": "a_voice"}, (0.0, 1.0, 0.0)), ({}, (0.0, 1.0, 0.0))]
    project = talk(make_project, None, beats)
    third, end = (w for w in validate_warnings(project) if "talk_b1" in w)   # the third follows the second, still under the first
    assert "talk_b3 starts 2.60 s before talk_b1 ends, so one voice says both at once" in third
    assert "talk_b1 still speaks 1.20 s after the scene's last beat is over, and is cut off where the scene ends" in end
    beats[2] = ({"start": 5.2}, (0.0, 1.0, 0.0))
    assert start_problems(talk(make_project, None, beats, folder="later")) == ([], [])


@pytest.mark.parametrize("pad_from", ["file", "speech"])
def test_a_line_over_before_the_beat_that_would_interrupt_it_is_not_cut(make_project, pad_from: str) -> None:
    beats: list[tuple[dict[str, Any], Any]] = [({}, (0.0, 1.0, 1.0)), ({"start": 1.5, "interrupt": True}, (0.0, 1.0, 0.0)), ({"start": 2.2, "interrupt": True}, (0.0, 1.0, 0.0))]
    assert talk(make_project, pad_from, beats).interrupted_lines() == {"talk_b2": pytest.approx(1.0)}


def test_a_mouth_moves_until_its_own_line_ends() -> None:
    """Three lines at once: the end of a short one stops no mouth whose line goes on."""
    stopped: list[str] = []
    long, short = (SimpleNamespace(lip_sync_track=name, stop_lip_sync=lambda name=name: stopped.append(name)) for name in ("long", "short"))
    scene = SimpleNamespace(_lingering=[], _voice_until=10.0, renderer=SimpleNamespace(time=2.0))
    NarratedScene.end_lip_sync(scene, long, "long")
    scene._voice_until, scene.renderer.time = 5.0, 3.0
    NarratedScene.end_lip_sync(scene, short, "short")
    NarratedScene._stop_lingering(scene, 6.0)
    assert stopped == ["short"]
    NarratedScene._stop_lingering(scene)
    assert stopped == ["short", "long"]


def test_an_audio_only_render_in_speech_timing_ignores_it(make_project) -> None:
    started = copy.deepcopy(STARTED[:4])
    started[1][0]["actions"] = [{"sfx": "pop", "at": "@two"}]
    plain = [({k: v for k, v in keys.items() if k != "start"}, sound) for keys, sound in started]
    pacing = {"timing": "speech", "lead_in": 0}
    projects = [talk(make_project, None, beats, folder=name, pacing=pacing) for name, beats in (("a", started), ("b", plain))]
    one, other = (plan_audio(Project.load(project.root)) for project in projects)   # loaded with its recordings: words timed by them
    assert [(b.start, b.end, b.shape) for b in one.beats] == [(b.start, b.end, b.shape) for b in other.beats]
    assert [e.time for e in one.events] == [e.time for e in other.events] and one.events


def test_estimates_include_the_silence(make_project) -> None:
    project = Project.load(make_project(_config({"start": 2.0}, {"start": 10.0}, {})))
    assert project.estimated_duration() == pytest.approx(10.0 + 2 * (1.0 + PAD))


def _long_scene(*starts: float | None, **more: dict[str, Any]) -> dict[str, Any]:
    return _config(*({**({} if at is None else {"start": at}), **more.get(f"b{k}", {})} for k, at in enumerate(starts, 1)))


def _cut_beats(data: dict[str, Any], kept: Any, **cut: Any) -> list[dict[str, Any]]:
    return apply_cut({**data, "cut": {"scenes": [{"scene": "talk", "beats": kept}], **cut}})[0]["scenes"][0]["beats"]


def test_a_cut_counts_starts_from_its_first_beat() -> None:
    data = _long_scene(1.0, 12.4, None, 20.1, 30.0)
    assert [b.get("start") for b in _cut_beats(data, {"from": "talk_b2"})] == [0, None, 7.7, 17.6]
    assert [b.get("start") for b in _cut_beats(data, {"to": "talk_b2"})] == [1.0, 12.4]       # from the scene's own start
    assert [b.get("start") for b in _cut_beats(data, {"from": "talk_b2"}, beats={"talk_b4": {"start": 3.0}})] == [0, None, 3.0, 17.6]
    assert [b.get("start") for b in _cut_beats(data, {"from": "talk_b2"}, beats={"talk_b2": {"start": 1.5}})] == [1.5, None, 9.2, 19.1]   # the first moves the others
    assert data["scenes"][0]["beats"][1]["start"] == 12.4
    for beats, message in [({"from": "talk_b3"}, "beat 'talk_b4' has start: 20.1.*'talk_b3' has none to count it from"), (["talk_b5", "talk_b2"], "keep their order")]:
        with pytest.raises(VidgenError, match=message):
            _cut_beats(data, beats)
    # a pause that now stands before a beat with a start
    paused = _cut_beats(_long_scene(None, None, 9.0, b1={"pause": 3}), ["talk_b1", "talk_b3"])
    assert "pause" not in paused[0] and paused[1]["start"] == 9.0


def test_a_cold_open_plays_its_copies_one_after_another() -> None:
    data, _ = apply_delivery({**_long_scene(None, 12.4), "cold_open": ["talk_b2"]}, {})
    assert "start" not in data["scenes"][0]["beats"][0] and data["scenes"][1]["beats"][1]["start"] == 12.4


def test_shorts_open_only_where_the_starts_can_be_counted(make_project) -> None:
    project = Project.load(make_project(_long_scene(2.0, None, 9.0, 9.7, None)))
    beats, _ = timed_beats(project)
    assert [b.can_open for b in beats] == [True, False, True, False, True]   # b2: b3 has a start; b4 speaks over b3
    assert (beats[0].lead, beats[0].start) == (2.0, 2.0) and beats[1].seconds == pytest.approx(9.0 - beats[1].start)


def test_a_dubbed_line_under_a_beat_with_a_start_may_go_on(make_project) -> None:
    project = Project.load(make_project(_config({}, {"start": 1.5, "voice": "a_voice"})))
    timings = {"scenes": [{"start": 0.0, "duration": 4.0, "beats": [{"id": "talk_b1", "start": 0.0, "end": 2.0}, {"id": "talk_b2", "start": 1.5, "end": 3.0}]}]}
    line, _ = fit_lines(project, timings, {"talk_b1": 2.0, "talk_b2": 1.0}, 1.2)
    assert line.speed == 1.0 and line.shape == VoiceShape(dip_from=1.5)


def test_talked_over_says_how_much_later(tmp_path: Path) -> None:
    beats = [{"id": "a", "start": 0.0, "end": 4.0, "source": "estimate", "text": "one two three four", "window": 1.5},
             {"id": "b", "start": 1.5, "end": 3.0, "source": "estimate", "text": "five", "overlap": 2.5, "from_start": True}]
    ctx = SceneContext("talk", {"fps": FPS, "pad": PAD, "beats": beats, "plays": []}, tmp_path)
    (issue,) = timing_rules.talked_over(ctx, LintConfig().rules.talked_over)
    assert "start it " in issue.message and "s later or use interrupt: true" in issue.message and "shorten the overlap" not in issue.message


def test_a_paced_clip_plays_from_the_scenes_start(make_project, tmp_path: Path) -> None:
    from test_clip_pace import tones

    config = _config({"start": 1.5}, {"start": 3.0}, pacing={"timing": "video"})
    config["scenes"][0].update(type="video_clip", params={"path": "tones.mkv", "steps": [{"at": 0.0}, {"at": 1.0}]})
    project = Project.load(make_project(config))
    tones(project.root / "tones.mkv")
    with extensions.project_session(project):
        slot = scene_slots(project, plan_audio(project).scenes)[0]
        sound = decode_audio(clip_sound(project, slot, tmp_path), mono=True).reshape(-1)
    loud = [np.abs(sound[round(t * RATE) : round((t + 0.1) * RATE)]).max() > 0.01 for t in (0.2, 1.2, 3.2)]
    assert loud == [True, False, True]   # 1 s of the file up to the second part, then its frame holds


@pytest.mark.slow
@pytest.mark.render
def test_the_plan_is_what_the_render_does(make_project) -> None:
    """A lead, a pause and an overlap: the plan, the render's timings and the speech in the mix agree."""
    beats: list[tuple[dict[str, Any], Any]] = [({"start": 1.0}, (0.0, 1.0, 0.5)), ({"start": 3.5, "voice": "a_voice"}, (0.0, 1.0, 0.0)), ({"start": 4.2}, (0.0, 1.0, 0.0))]
    project = talk(make_project, None, beats)
    planned = planned_timings(project, FPS)
    times = [b[key] for b in planned["scenes"][0]["beats"] for key in ("start", "end")]
    assert times == pytest.approx([1.0, 2.5, 3.5, 4.5, 4.2, 5.2])
    result = render_project(project)
    assert [b[key] for b in result.timings["scenes"][0]["beats"] for key in ("start", "end")] == pytest.approx(times)
    assert [s["start"] for s in result.timings["scenes"]] == pytest.approx([s["start"] for s in planned["scenes"]])
    assert result.timings["duration"] == pytest.approx(planned["duration"], abs=0.05)
    level = np.abs(decode_audio(result.output, mono=True)).reshape(-1)
    loud = np.nonzero(level > 0.02)[0] / RATE
    edges = [loud[0], *(t for a, b in zip(loud, loud[1:]) if b - a > 0.05 for t in (a, b)), loud[-1]]
    assert edges == pytest.approx([1.0, 2.0, 3.5, 5.2], abs=0.03)
