"""``video_clip`` steps with ``at`` (``vidgen.clip_pace``): which moment of the file shows when, the
sound of each part, the same part changes in a scene and in an audio-only render, redacted areas in
held, frozen and fitted parts, and what is refused. Test clips: 4 s at 5 fps, 20 frames."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from manim import tempconfig
from pydantic import ValidationError

from conftest import write_clip
from test_actions import render
from test_builtin_scenes import cls_of
from test_redact import SECRET, reddest, write_secret_clip
from test_schema import errors
from test_video_clip import FPS, clip_scene, grey, load, movie_frames, params
from vidgen import clips, extensions, registry, schema
from vidgen.audio_only import plan_audio, scene_slots
from vidgen.cli import check_project
from vidgen.clip_pace import PacedTiming, paced_audio, paced_timing, warn_cuts
from vidgen.clips import ClipInfo, ClipMobject, ClipTiming
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.redact import redacted_areas
from vidgen.render.ffmpeg import find_ffmpeg
from vidgen.sfx import RATE, decode_audio
from vidgen.sound_design import _clip_beat_starts, clip_sound
from vidgen.theme import Theme

INFO = ClipInfo(64, 36, 5.0, 60.0, True, 1)
LAST = 5e-3   # a part's last shown moment is this far before its end


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_clip(tmp_path_factory.mktemp("clip") / "grey.mp4")


def paced(starts: list[float], steps: list[dict[str, Any]], info: ClipInfo = INFO, **changes: Any) -> PacedTiming:
    return paced_timing(params(steps=steps, **changes), info, starts)


# ----- which moment shows when -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("steps", "changes", "shown"),
    [
        # beats start at 0, 2 and 5 s and the last one ends at 6 s
        ([{"at": 1}, {"at": 2.5}, {"at": 30}], {}, {0: 1, 1: 2, 1.5: 2.5 - LAST, 1.99: 2.5 - LAST, 2: 2.5, 4.9: 5.4, 5: 30, 6.4: 31.4}),
        ([{}, {"at": 10}], {}, {0: 0, 1.9: 1.9, 2: 10, 5.5: 13.5}),                                             # cut at 1.9 s; beat 3 plays on
        ([{}, {}, {"at": 9}], {"trim": [3, 20]}, {0: 3, 4.9: 7.9, 5: 9}),
        ([{"at": 1}, {"at": 8, "freeze": True}, {"at": 8}], {}, {1.9: 2.9, 2: 8, 4.9: 8, 5: 8, 6: 9}),
        ([{"at": 1, "freeze": True}, {}, {"at": 8}], {}, {0: 1, 4.9: 1, 5: 8}),                                 # a step without at goes on
        ([{"at": 1}, {"at": 9}], {"speed": 2}, {1: 3, 2: 9, 3: 11}),
        ([{"at": 1}, {"at": 4}, {"at": 5.5}], {"pace": "fit", "trim": [0, 6.5]}, {1: 2.5, 1.8: 3.7, 2: 4, 4: 5, 5: 5.5, 5.8: 6.3, 6.4: 6.5 - LAST}),
        ([{"at": 1}, {"at": 21}], {"pace": "fit"}, {1: 3, 1.9: 4.8, 2: 21}),                                    # at most twice as fast, then cut
        ([{"at": 1}, {"at": 1.5}], {"pace": "fit"}, {0.8: 1.4, 1.5: 1.5 - LAST, 2: 1.5}),                       # at least half as fast, then held
    ],
    ids=["hold", "from-the-start", "trim", "freeze-then-play", "frozen-on", "speed", "fit", "fit-cut", "fit-hold"],
)
def test_source_time(steps: list[dict[str, Any]], changes: dict[str, Any], shown: dict[float, float]) -> None:
    timing = paced([0.0, 2.0, 5.0, 6.0], steps, **changes)
    assert {t: timing.source_time(t) for t in shown} == {t: pytest.approx(s) for t, s in shown.items()}


@pytest.mark.parametrize("fps", [24, 25, 30, 60, 30000 / 1001])
def test_the_first_frame_of_a_beat_is_at_its_moment_on_any_clock(fps: float) -> None:
    starts = [k * 7 / fps for k in range(301)]
    timing = paced(starts, [{"at": k / 10} for k in range(300)])
    clock, wrong = 0.0, []
    for frame in range(2100):   # the renderer's clock adds up frame lengths
        if frame % 7 == 0 and timing.source_time(clock) != pytest.approx(frame // 7 / 10):
            wrong.append(frame)
        clock += 1 / fps
    assert wrong == []


def test_a_cut_is_reported_with_the_seconds_lost(caplog: pytest.LogCaptureFixture) -> None:
    def warned(steps: list[dict[str, Any]], **changes: Any) -> str:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vidgen.scenes"):
            warn_cuts("v", params(steps=steps, **changes), paced([0.0, 2.0, 5.0], steps, **changes))
        return caplog.text

    assert "scene 'v': the last 6.5 s of the clip's 0.0-8.5 s are not shown: the next step starts after 2.0 s at speed 1" in warned([{}, {"at": 8.5}])
    assert "the last 4.5 s of the clip's 0.0-8.5 s" in warned([{}, {"at": 8.5}], pace="fit", trim=[0, 10])
    assert "the scene ends after 3.0 s at speed 2" in warned([{}, {"at": 2}], pace="fit")
    assert warned([{}, {"at": 2}]) == "" and warned([{"at": 1, "freeze": True}, {"at": 30}]) == ""


# ----- the scene's and the audio's beats ----------------------------------------------------------------


def built(project: Project, scene_id: str, fps: int = FPS) -> Any:
    """The scene object, nothing drawn."""
    spec = project.scene(scene_id)
    return registry.get(spec.type).cls(spec, project, extensions.activate(project))


def joined_beats(**changes: Any) -> dict[str, Any]:
    """Four 3 s beats: a ``pause:``, an ``overlap`` and an ``interrupt``."""
    scene = clip_scene(4, **changes)
    scene["beats"][0]["pause"] = 1.03
    scene["beats"][2]["overlap"] = 0.7
    scene["beats"][3]["interrupt"] = True
    return scene


def test_parts_change_at_the_same_moments_in_the_scene_and_in_the_audio(make_project, clip: Path) -> None:
    project = load(make_project, clip, [clip_scene(scene_id="first"), joined_beats()], pacing={"timing": "video"},
                   format={"width": 160, "height": 90, "fps": FPS})
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        starts = built(project, "v").beat_starts()
        slot = scene_slots(project, plan_audio(project).scenes)[1]
    assert starts == pytest.approx([0.0, 4.0, 6.4, 9.2, 12.4])
    assert slot.start > 0 and _clip_beat_starts(slot, project.config.narration.pad) == pytest.approx(starts, abs=0.5 / FPS)
    assert [b.start - slot.start for b in slot.beats] == pytest.approx(starts[:-1])


def test_fit_duration_fits_the_time_the_beats_really_take(make_project, clip: Path) -> None:
    project = load(make_project, clip, [joined_beats(fit_duration=True), clip_scene(2, scene_id="plain", fit_duration=True)])
    with tempconfig({"frame_rate": FPS}):
        assert built(project, "v")._window() == pytest.approx(12.4)
        assert built(project, "plain")._window() == pytest.approx(6.4)


def test_an_audio_only_render_fits_and_fades_a_clip_as_the_scene_does(make_project, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Path, ClipTiming, dict[str, float]]] = []
    monkeypatch.setattr(clips, "clip_audio", lambda path, out, timing, **settings: calls.append((path, timing, settings)))
    quiet = {**clip_scene(scene_id="silent", trim=[0, 3], fit_duration=True), "beats": [], "duration": 2.5}
    project = load(make_project, clip, [joined_beats(fit_duration=True, fit_range=[0.25, 4]), quiet, clip_scene(scene_id="cut", fit_duration=True, fade=False, fade_out=1.2)],
                   pacing={"timing": "video"}, format={"width": 160, "height": 90, "fps": FPS})
    with extensions.project_session(project), tempconfig({"frame_rate": FPS}):
        for slot in scene_slots(project, plan_audio(project).scenes):
            clip_sound(project, slot, tmp_path)
            path, timing, settings = calls.pop()
            made = built(project, slot.spec.id)
            assert timing.speed == pytest.approx(made._timing(clips.probe_clip(path), made._window()).speed, rel=0.01)
            assert settings["length"] == pytest.approx(made._window() + made.outro, abs=1 / FPS) and settings["fade"] == (made.params.fade_out or made.outro)


# ----- sound --------------------------------------------------------------------------------------------


def tones(path: Path, channels: int = 1, late: float = 0.0) -> Path:
    """A 4 s clip whose sound has the pitch 500, 1000, 1500, 2000 Hz in its four seconds and
    starts ``late`` seconds after the picture."""
    source = "aevalsrc='" + "|".join(["0.4*sin(2*PI*500*(1+floor(t))*t)"] * channels) + "':s=48000:d=4"
    subprocess.run(
        [find_ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x36:r=5:d=4", "-itsoffset", str(late), "-f", "lavfi", "-i", source,
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(path)],
        check=True, capture_output=True,
    )
    return path


def pitches(samples: np.ndarray, times: list[float]) -> list[int]:
    """The pitch (Hz) of 0.1 s from each of ``times``, 0 where it is silent."""
    out = []
    for at in times:
        part = samples[round(at * RATE) : round((at + 0.1) * RATE), 0]
        loud = float(np.sqrt(np.mean(part**2))) > 1e-3
        out.append(round(float(np.abs(np.fft.rfft(part * np.hanning(len(part)), RATE)).argmax())) if loud else 0)
    return out


@pytest.mark.parametrize("channels", [1, 2])
def test_each_part_sounds_while_it_plays_and_is_silent_while_it_holds(channels: int, tmp_path: Path) -> None:
    path = tones(tmp_path / "tones.mkv", channels)
    info = ClipInfo(64, 36, 5.0, 4.0, True, channels)
    timing = paced([0.5, 2.0, 2.5, 3.0, 3.01, 3.5], [{"at": 1.5}, {"at": 2, "freeze": True}, {"at": 2.0}, {"at": 2.9}, {"at": 3.1}], info)
    assert paced_audio(path, tmp_path / "out.wav", timing, length=4.0, volume=0.5, fade=0.5)
    sound = decode_audio(tmp_path / "out.wav")
    assert sound.shape == (4 * RATE, 2) and np.array_equal(sound[:, 0], sound[:, 1])
    # silent before beat 1; 0.5 s of second 2 (1000 Hz), then held; frozen; second 3; one frame of 10 ms; second 4
    assert pitches(sound, [0.2, 0.52, 0.88, 1.05, 1.8, 2.2, 2.52, 2.88, 3.02, 3.6]) == [0, 1000, 1000, 0, 0, 0, 1500, 1500, 2000, 2000]
    loud = np.abs(sound[round(0.6 * RATE) : round(0.8 * RATE)]).max()
    assert loud == pytest.approx(0.2, rel=0.03) and np.abs(sound[-RATE // 20 :]).max() < 0.1 * loud + 0.005   # volume, fade-out
    steps = np.abs(np.diff(sound[:, 0]))
    assert steps[round(2.49 * RATE) : round(2.51 * RATE)].max() < 0.045   # no click where a part starts


def test_a_fitted_part_keeps_its_pitch_and_late_sound_stays_late(tmp_path: Path) -> None:
    path = tones(tmp_path / "late.mkv", late=0.5)
    timing = paced([0.0, 0.5, 2.5], [{}, {"at": 1}], ClipInfo(64, 36, 5.0, 4.0, True, 1), pace="fit")
    paced_audio(path, tmp_path / "out.wav", timing, length=2.5, fade=0.0)
    # the first second in 0.5 s (its sound from 0.25 s on), then 3 s in 2 s: the pitch rises at 1.5 and 2.5 s of the file
    found = pitches(decode_audio(tmp_path / "out.wav"), [0.1, 0.35, 0.6, 1.4, 2.1])
    assert found == [0, *(pytest.approx(hz, abs=20) for hz in (500, 500, 1000, 1500))]


def test_a_clip_without_sound_writes_nothing(tmp_path: Path) -> None:
    path = write_clip(tmp_path / "mute.mp4", seconds=1, audio=False)
    assert not paced_audio(path, tmp_path / "out.wav", paced([0, 1], [{"at": 0}]), length=1.0) and not (tmp_path / "out.wav").exists()


def test_an_audio_only_render_plays_the_same_parts(make_project, clip: Path, tmp_path: Path) -> None:
    steps = [{"at": 0.5}, {"at": 1.0, "freeze": True}, {"at": 3.0}]
    project = load(make_project, clip, [clip_scene(3, volume=1, steps=steps)], pacing={"timing": "video"}, audio={"scene_sounds": True})
    tones(project.root / "assets" / "clip.mkv")
    project.config.scenes[0].params["path"] = "assets/clip.mkv"
    with extensions.project_session(project):
        slot = scene_slots(project, plan_audio(project).scenes)[0]
        wav = clip_sound(project, slot, tmp_path)
    assert wav is not None
    second, third = (beat.start for beat in slot.beats[1:])
    assert pitches(decode_audio(wav), [0.1, 0.6, second + 0.1, third + 0.02, third + 0.8, third + 1.2]) == [500, 0, 0, 2000, 2000, 0]


# ----- redacted areas -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("steps", "changes", "starts", "hidden"),
    [
        # frames 2 3 4 and 4 held; frame 10 frozen; frames 11 12 13
        ([{"at": 0.4}, {"at": 1.0, "freeze": True}, {"at": 2.2}], {}, [0, 1, 1.6, 2.2], "..xxx" "xxx" "..."),
        ([{"at": 0.4}, {"at": 2.0, "freeze": True}, {"at": 2.2}], {}, [0, 0.4, 1, 1.6], ".." "xxx" "..."),        # cut before the area's time
        ([{"at": 0.4}, {"at": 2.4}], {"pace": "fit"}, [0, 1, 1.4], ".xxxx" ".."),                                 # frames 2 4 6 8 10, 12 13
        ([{"at": 0.4}, {"at": 0.8}, {"at": 2.4}], {"pace": "fit"}, [0, 0.8, 1, 1.4], "...." "x" ".."),            # half speed: 2 2 3 3
    ],
    ids=["hold-freeze", "cut", "fast", "slow"],
)
def test_an_area_is_hidden_in_its_frames_however_they_play(
    steps: list[dict[str, Any]], changes: dict[str, Any], starts: list[float], hidden: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The secret is in every frame and hidden from 1 to 2 s, which is frames 4 to 10."""
    path = tmp_path_factory.getbasetemp() / "secret.mp4"
    if not path.is_file():
        write_secret_clip(path, [k / 5 for k in range(20)], 4.0)
    item = params(steps=steps, redact=[{"area": SECRET, "from": 1.0, "to": 2.0}], **changes)
    info = ClipInfo(160, 90, 5.0, 4.0, False)
    clip_mob = ClipMobject(path, paced_timing(item, info, starts), redact=redacted_areas(item.redact, item.units, (160, 90)))
    now = SimpleNamespace(renderer=SimpleNamespace(time=0.0))
    clip_mob.play(now)
    found = ""
    for _ in hidden:
        found += "." if reddest(clip_mob.get_pixel_array()) > 100 else "x"
        now.renderer.time += 1 / FPS
    clip_mob.close()
    assert found == hidden


# ----- what is refused ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"steps": [{"at": 1, "box": [0, 0, 0.1, 0.1]}]}, "box: a step with at: or freeze: takes its callouts under callouts:"),
        ({"steps": [{"click": [0.5, 0.5]}]}, "click"),
        ({"steps": [{"at": 1, "type": "x"}]}, "type"),
        ({"steps": [{"freeze": True}]}, "freeze: needs at:"),
        ({"steps": [{"at": 1, "freeze": "yes"}]}, "valid boolean"),
        ({"steps": [{"at": -1}]}, "greater than or equal to 0"),
        ({"steps": [{"at": 3}, {"at": 3}]}, r"steps\[1\].at: 3 s is not after 3 s"),
        ({"steps": [{"at": 3, "freeze": True}, {}, {"at": 2}]}, r"steps\[2\].at: 2 s is not after 3 s"),
        ({"steps": [{}, {"at": 0}]}, r"steps\[1\].at: 0 s is not after 0 s"),
        ({"steps": [{}, {"at": 2}], "trim": [2, 9]}, r"steps\[1\].at: 2 s is not after 2 s"),
        ({"steps": [{"at": 1}], "loop": True}, "loop: does not go with steps that have at:"),
        ({"steps": [{"at": 1}], "fit_duration": True}, "fit_duration: does not go with"),
        ({"steps": [{"at": 1}], "continues": True}, "continues: does not go with"),
        ({"steps": [{"at": 1}], "match_previous": {"dissolve": 2}}, "match_previous: does not go with"),
        ({"steps": [{"at": 1}], "pace": "fit", "speed": 1}, "speed: pace: fit chooses the speed"),
        ({"steps": [{}], "pace": "hold"}, "pace: is for steps with at:"),
    ],
)
def test_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(**changes)


def silent(scene: dict[str, Any]) -> dict[str, Any]:
    return {**scene, "beats": [], "duration": 2.0}


BAD_SCENES = [
    (clip_scene(1, steps=[{"at": 1}, {"at": 2}]), "steps: 2 steps on 1 beat: steps with at: need a beat each"),
    (silent(clip_scene(steps=[{"at": 1}])), "steps: steps with at: start on beats, and this scene has none"),
    (clip_scene(2, steps=[{"at": 1}, {"at": 4}]), "steps[1].at: 4 s is outside the part of the file that can play (0-4 s)"),
    (clip_scene(1, trim=[2, 3], steps=[{"at": 1}]), "steps[0].at: 1 s is outside the part of the file that can play (2-3 s)"),
]


@pytest.mark.parametrize(("scene", "message"), BAD_SCENES, ids=["steps", "silent", "after-the-end", "before-trim"])
def test_validate_and_the_scene_itself_refuse(scene: dict[str, Any], message: str, make_project, clip: Path) -> None:
    project = load(make_project, clip, [scene])
    assert [message in line for line in check_project(project)] == [True]
    with tempconfig({"frame_rate": FPS}), pytest.raises(VidgenError) as raised:
        built(project, "v").construct()
    assert str(raised.value).startswith("scene 'v': ") and message in str(raised.value)


def test_a_clip_does_not_continue_one_with_at(make_project, clip: Path) -> None:
    take = {"region": "bleed", "fade": False}
    project = load(make_project, clip, [clip_scene(steps=[{"at": 1}], **take), clip_scene(scene_id="b", match_previous=True, **take)])
    found = check_project(project)
    assert len(found) == 1 and "scenes[1].params.match_previous: scene 'v' has steps with at:" in found[0]


def test_continues_after_a_scene_with_at_is_refused(make_project, clip: Path) -> None:
    from test_clip_continues import project_root, shot

    before = {**clip_scene(steps=[{"at": 1}], fade=False, region="bleed"), "id": "a"}
    before["params"]["path"] = "takes/a/1.mp4"
    with pytest.raises(VidgenError, match=r"continues: the scene before \('a'\) has steps with at:"):
        Project.load(project_root(make_project, clip, [before, shot("b", "takes/b/1.mp4", 3.8, continues=True)]))


def test_the_schema_takes_at_beside_callouts_only() -> None:
    cls_of("video_clip")
    doc = schema.params_schema(registry.get("video_clip"), [Theme()])
    box = {"box": [0, 0, 0.1, 0.1]}
    assert errors(doc, {"path": "a.mp4", "pace": "fit", "steps": [{"at": 1, "callouts": [box]}, box, [box], {"at": 3, "freeze": True}]}) == []
    assert errors(doc, {"path": "a.mp4", "steps": [{"at": 1, **box}]})


# ----- a rendered scene -------------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_every_beat_starts_on_the_frame_at_its_moment(make_project, clip: Path, tmp_path: Path) -> None:
    box = {"box": [0.0, 0.0, 0.2, 0.2]}
    scene = clip_scene(3, words="one two three four five", region="bleed", fit="cover", fade=False, volume=1,
                       steps=[{"at": 0.4}, {"at": 1.2, "freeze": True, "callouts": [box]}, {"at": 3.0}])
    scene["beats"][0]["pause"] = 0.55
    project = load(make_project, clip, [scene])
    project.audio_dir.mkdir(parents=True, exist_ok=True)
    for spec, seconds in zip(project.config.scenes[0].beats, (1.13, 0.87, 0.71)):   # not whole frames
        subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={seconds}", str(project.audio_dir / f"{spec.id}.mp3")],
                       check=True, capture_output=True)
    done = render(project, "v", tmp_path / "media")
    starts = [round(t.start * FPS) for t in done.beat_log]
    assert starts == [0, 8, 13]
    shown = [grey(frame) for frame in movie_frames(done)]
    second, third = starts[1:]
    assert shown[:third + 3] == ([2, 3, 4, 5] + [5] * 20)[:second] + [6] * (third - second) + [15, 16, 17]
    sound = np.array(done.renderer.file_writer.audio_segment.get_array_of_samples()).reshape(-1, 2) / 32768
    rate = done.renderer.file_writer.audio_segment.frame_rate
    level = [float(np.sqrt(np.mean(sound[round(t * rate) : round((t + 0.1) * rate)] ** 2))) for t in (0.3, second / FPS - 0.2, second / FPS + 0.3, third / FPS + 0.1)]
    assert level[0] > 0.03 and level[1] < 1e-3 and level[2] < 1e-3 and level[3] > 0.03
