"""``narration: {pad_from: speech}``: the pause between two beats of a scene is ``pad`` whatever silence
their MP3s hold, and everything that times beats agrees on it to the frame. ``pad_from: file`` keeps
``d + pad``. The "MP3s" are WAV tones with known silences (PyAV reads them by their content)."""

from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from conftest import minimal_config
from manim import tempconfig

from vidgen import extensions, registry
from vidgen.activity import _window_keys
from vidgen.audio_only import plan_audio, scene_slots
from vidgen.config import LintConfig
from vidgen.lint import timing_rules
from vidgen.lint.rules import SceneContext
from vidgen.overlap import BeatWindow, SpokenLine, beat_windows, line_seconds
from vidgen.project import Project
from vidgen.scenes.image import Image
from vidgen.sfx import RATE, write_wav
from vidgen.sound_design import _clip_beat_starts
from vidgen.subtitles import cues_from_timings
from vidgen.videogen.shots import _windows
from vidgen.videoplan import VideoPlan
from vidgen.word_anchors import _audio_window

FPS = 10
PAD = 0.4
VOICES = {"a_voice": {"voice_id": "a"}, "b_voice": {"voice_id": "b"}}
#: Each beat's keys and its MP3 as (silence before, speech, silence after), or None for no MP3 (1 s estimated).
BEATS: list[tuple[dict[str, Any], tuple[float, float, float] | None]] = [
    ({}, (0.0, 1.0, 0.8)),
    ({}, (0.1, 1.2, 0.0)),
    ({"pause": 2.0}, (0.2, 0.5, 0.5)),
    ({"voice": "a_voice"}, (0.05, 1.0, 0.3)),
    ({"voice": "b_voice", "overlap": 0.3}, (0.1, 0.9, 0.6)),
    ({}, None),
    ({}, (0.7, 0.6, 0.0)),   # more silence before it than the pad
    ({}, (0.0, 0.4, 0.9)),   # the last one: more silence after it than the pad
]


def talk(make_project, pad_from: str | None, beats: list[tuple[dict[str, Any], Any]] = BEATS, folder: str = "p", trim: bool = False, **extra: Any) -> Project:
    """A project of one scene ``talk`` with ``beats`` and their recordings, then a scene ``end``."""
    scenes = [{"id": "talk", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": "one two", **keys} for keys, _ in beats]},
              {"id": "end", "type": "text_card", "params": {"text": "Bye"}, "duration": 1.0}]
    narration = {"pad": PAD, "words_per_second": 2.0, "trim": trim, **({"pad_from": pad_from} if pad_from else {})}
    project = Project.load(make_project(minimal_config(scenes=scenes, voices=VOICES, narration=narration, format={"width": 160, "height": 90, "fps": FPS},
                                                       **{"pacing": {"timing": "video"}, **extra}), folder=folder))
    for beat, (_, sound) in zip(project.config.scenes[0].beats, beats):
        if sound is not None:
            before, speech, after = (round(s * RATE) for s in sound)
            tone = 0.2 * np.sin(2 * np.pi * 440 * np.arange(speech) / RATE)
            write_wav(project.audio_dir / f"{beat.id}.mp3", np.concatenate([np.zeros(before), tone, np.zeros(after)]).astype(np.float32))
    return project


def built(project: Project) -> Any:
    """The scene object, nothing drawn."""
    return registry.get("text_card").cls(project.scene("talk"), project, extensions.activate(project))


def test_windows_count_from_speech_to_speech() -> None:
    lines = [SpokenLine(2.0, 1.4, speech_start=0.0), SpokenLine(1.0, 0.9, pause=1.5, speech_start=0.1), SpokenLine(1.0, 0.8, speech_start=0.6),
             SpokenLine(1.0, 1.0, overlap=0.3, speech_start=0.2), SpokenLine(1.5, 0.5, speech_start=0.0)]
    first, second, third, fourth, last = beat_windows(lines, 0.4)
    assert first == BeatWindow(1.4, pytest.approx(0.3), 1.4)
    assert second == BeatWindow(0.9, pytest.approx(0.9), 0.9)      # its pause:, less the 0.6 s before the next speech
    assert third == beat_windows([SpokenLine(1.0, 0.8), SpokenLine(1.0, 1.0, overlap=0.3)], 0.4)[0]   # joined: as from the file
    assert fourth == BeatWindow(1.0, 0.4, 1.0)
    assert last == BeatWindow(0.5, 1.0, 0.5)                       # the last beat keeps its whole MP3
    long_silence = beat_windows([SpokenLine(1.0, 0.7, speech_start=0.0), SpokenLine(2.0, 2.0, speech_start=0.9)], 0.4)[0]
    assert long_silence == BeatWindow(0.7, 0.0, 0.7)               # never before the speech has ended


@pytest.mark.parametrize(("pad_from", "trim"), [("file", False), ("speech", False), ("file", True), ("speech", True)])
def test_everything_that_times_beats_agrees(make_project, pad_from: str, trim: bool) -> None:
    project = talk(make_project, pad_from, trim=trim)
    spec = project.scene("talk")
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        scene = built(project)
        starts = scene.beat_starts()
        windows = [scene.beat_window(beat) for beat in scene.beats]
        plan = VideoPlan(project, FPS)
        video = plan_audio(project).scenes[0]
        speech = plan_audio(talk(make_project, pad_from, folder="q", trim=trim, pacing={"timing": "speech", "line": PAD, "speaker": PAD, "lead_in": 0})).scenes[0]
        slot = scene_slots(project, [video])[0]
        moved = Image._moving_time(scene)
    frames = [round(start * FPS) for start in starts]
    planned = plan.scenes[0].beats
    assert [round(b.start * FPS) for b in planned] == frames[:-1]
    assert [round(b.end - b.start, 6) for b in planned] == [round(w.heard, 6) for w in windows]
    assert plan.scenes[1].start == pytest.approx(starts[-1] + scene.outro)
    assert [round(b.start * FPS) for b in video.beats] == frames[:-1] and [b.body for b in video.beats] == [w.body for w in windows]
    assert [round(f * FPS) for f in np.cumsum(_windows(project, spec, FPS))] == frames[1:]
    # as long as the word anchors think, and (exact, not in whole frames) as the lines of an audio-only render
    for k, (window, line, after) in enumerate(zip(windows, speech.beats, speech.beats[1:])):
        anchored = _audio_window(project, spec, k, scene.beat_duration(k))
        assert round(anchored.window * FPS) == round(window.window * FPS) and anchored.body == pytest.approx(window.body, abs=0.5 / FPS + 1e-9)
        assert after.start - line.start == pytest.approx(window.window, abs=0.5 / FPS + 1e-9)
    assert _clip_beat_starts(project, slot) == pytest.approx(starts, abs=0.5 / FPS + 1e-9)
    assert moved == pytest.approx(sum(w.window for w in windows))


def test_the_pause_heard_is_the_pad(make_project) -> None:
    def pauses(pad_from: str | None) -> list[float]:
        project = talk(make_project, pad_from, folder=str(pad_from))
        beats = VideoPlan(project, FPS).scenes[0].beats
        spoken = [(b.start + (sound[0] if sound else 0.0), b.start + (sound[0] + sound[1] if sound else 1.0)) for b, (_, sound) in zip(beats, BEATS)]
        return [after[0] - before[1] for before, after in zip(spoken, spoken[1:])]

    even = pauses("speech")
    assert even == pytest.approx([PAD, PAD, 2.0, -0.3 + 0.1, PAD, 0.7, PAD], abs=0.5 / FPS + 1e-6)   # the join; the long silence before the 7th
    assert pauses("file") == pauses(None) and pauses("file")[0] == pytest.approx(0.8 + PAD + 0.1, abs=0.5 / FPS + 1e-6)


def test_file_is_the_default_and_keeps_d_plus_pad(make_project) -> None:
    project = talk(make_project, None)
    assert project.config.narration.pad_from == "file"
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        scene = built(project)
        lengths = [scene.beat_duration(k) for k in range(len(BEATS))]
        for k in (0, 1, 2, 4, 5, 6, 7):
            assert scene.beat_window(k) == BeatWindow(lengths[k], 2.0 if k == 2 else PAD, lengths[k])
    assert line_seconds(project, "talk_b1", lengths[0]) == lengths[0]


def test_without_mp3s_both_settings_are_the_same(make_project) -> None:
    beats: list[tuple[dict[str, Any], None]] = [({}, None), ({"pause": 1.0}, None), ({}, None)]
    file, speech = (VideoPlan(talk(make_project, how, beats, folder=how), FPS).scenes for how in ("file", "speech"))
    assert file == speech


def test_captions_do_not_stack(make_project) -> None:
    beats = [b for b in BEATS if "overlap" not in b[0]]
    project = talk(make_project, "speech", beats)
    slots = VideoPlan(project, FPS).scenes[0].beats
    timings = {"scenes": [{"id": "talk", "beats": [{"id": b.id, "start": b.start, "end": b.end, "text": b.text, "source": "audio"} for b in slots]}]}
    cues = cues_from_timings(timings, project.audio_dir)
    assert len(cues) == len(beats) and all(a.end <= b.start + 1e-6 for a, b in zip(cues, cues[1:]))


def test_overrun_counts_the_pause_after_the_line(make_project, tmp_path: Path) -> None:
    project = talk(make_project, "file")
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        scene = built(project)
        keys = [_window_keys(scene, beat.id) for beat in scene.beats]
    assert keys[0] == {} and keys[2] == {"rest": 2.0} and set(keys[3]) == {"window"}
    beat = {"id": "a", "start": 0.0, "end": 3.0, "busy": 4.9, "source": "estimate", "text": "x", "rest": 2.0}

    def issues(entry: dict[str, Any]) -> list[Any]:
        activity = {"fps": FPS, "pad": PAD, "beats": [entry], "plays": []}
        return list(timing_rules.animation_overrun(SceneContext("talk", activity, tmp_path), LintConfig().rules.animation_overrun))

    assert issues(beat) == []
    (issue,) = issues({**beat, "busy": 5.5})
    assert issue.value == 0.5 and "(+2 s pause): 0.5 s of silence" in issue.message


@pytest.mark.parametrize(("pad_from", "seconds"), [("file", 1.8), ("speech", 1.0)])
def test_keyframe_shares_count_over_the_line(make_project, pad_from: str, seconds: float) -> None:
    from vidgen.scenes.keyframes_action import Keyframes

    project = talk(make_project, pad_from)
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        scene = built(project)
        action = SimpleNamespace(options=SimpleNamespace(keys=[SimpleNamespace(t="50%"), SimpleNamespace(t="100%")]))
        scene._current_beat = scene.beats[0].id
        assert Keyframes._seconds(action, scene) == pytest.approx([seconds / 2, seconds])


def test_a_sting_keeps_to_the_line_and_the_gap(make_project) -> None:
    beats = [({"sting": {"kind": "comic", "at": 0.5}}, (0.0, 1.0, 0.8)), ({"sting": "reveal"}, (0.5, 1.0, 0.0)),
             ({"sting": {"kind": "comic", "at": 0.5}}, (0.0, 1.0, 0.6)), ({"overlap": 0.2}, (0.0, 1.0, 0.0))]

    def stings(pad_from: str) -> tuple[list[float], list[float]]:
        pacing = {"timing": "speech", "line": PAD, "lead_in": 0, "sting_before": 0.6}
        scene = plan_audio(talk(make_project, pad_from, beats, folder=pad_from, pacing=pacing)).scenes[0]
        return [event.time for event in scene.events], [beat.start for beat in scene.beats]

    half, before, joined = (events := stings("speech"))[0]
    assert half == pytest.approx(0.5)                   # half of the speech
    assert before == pytest.approx(1.0, abs=0.011)      # 0.6 s before the speech at 1.6: as the line before ends, not over it
    assert joined - events[1][2] == pytest.approx(0.8)  # half of the MP3, as from the file
    (half, before, joined), starts = stings("file")
    assert half == pytest.approx(0.9) and before == pytest.approx(starts[1] - 0.6) and joined - starts[2] == pytest.approx(0.8)


@pytest.mark.slow
@pytest.mark.render
def test_the_rendered_sound_has_even_pauses(make_project, tmp_path: Path) -> None:
    project = talk(make_project, "speech", BEATS[:3])
    with tempconfig({"pixel_width": 160, "pixel_height": 90, "frame_rate": FPS, "media_dir": str(tmp_path / "media"),
                     "disable_caching": True, "progress_bar": "none", "verbosity": "ERROR"}), extensions.project_session(project):
        scene = registry.get("text_card").cls(project.scene("talk"), project)
        scene.render()
        sound = Path(scene.renderer.file_writer.movie_file_path).with_suffix(".wav")
    with wave.open(str(sound), "rb") as wav:
        rate = wav.getframerate()
        level = np.abs(np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).reshape(-1, wav.getnchannels())).max(axis=1)
    step = rate // 100
    loud = np.nonzero(level[: len(level) // step * step].reshape(-1, step).max(axis=1) > 300)[0]
    gaps = [(b - a - 1) / 100 for a, b in zip(loud, loud[1:]) if b - a > 5]
    assert gaps == pytest.approx([PAD, PAD], abs=0.5 / FPS + 0.02)
