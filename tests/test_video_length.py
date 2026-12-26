"""``length:`` (its forms, a variant's and a cut's) and the planned length ``vidgen validate``
prints, warns about and puts in its JSON document. No rendering; a beat's "MP3" is a WAV tone
(PyAV reads it by its content)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import write_files
from vidgen.audio_only import plan_audio, planned_durations
from vidgen.cli import duration_summary, main, validate_warnings
from vidgen.config import VideoConfig
from vidgen.cuts import shorts_warnings
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.sfx import RATE, write_wav
from vidgen.tts.cache import audio_status, record_written
from vidgen.video_length import length_warnings, planned_length

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def silent(*seconds: float, **top: Any) -> dict[str, Any]:
    """A film of silent cards of these lengths (their fade-out is part of them): s1, s2..."""
    scenes = [{"id": f"s{n}", "type": "text_card", "params": {"text": "x"}, "duration": d} for n, d in enumerate(seconds, start=1)]
    return {"title": "Film", "scenes": scenes, **top}


def narrated(**top: Any) -> dict[str, Any]:
    """Two narrated cards of 26 words each (10 s a beat at 2.6 words per second) and a silent one."""
    scenes = [{"id": sid, "type": "text_card", "params": {"text": "x"}, "beats": [{"text": " ".join(["word"] * 26)}]} for sid in ("intro", "demo")]
    return {"title": "Film", "narration": {"pad": 0}, "scenes": [*scenes, {"id": "end", "type": "text_card", "params": {"text": "x"}, "duration": 2}], **top}


def record(root: Path, beat_id: str, seconds: float) -> None:
    (root / "audio").mkdir(exist_ok=True)
    write_wav(root / "audio" / f"{beat_id}.mp3", (0.1 * np.sin(np.arange(round(seconds * RATE)) / 20)).astype(np.float32))


def voiced_before_the_text_changed(root: Path, beat_id: str) -> None:
    """Make the beat's MP3 one that `vidgen tts` wrote for another text."""
    (root / "audio" / f"{beat_id}.hash").write_text("older", encoding="utf-8")
    record_written(root / "audio", "older", (root / "audio" / f"{beat_id}.mp3").read_bytes())


def warnings_of(root: Path, variant: str | None = None) -> list[str]:
    return length_warnings(Project.load(root, variant=variant))


# ----- the key -------------------------------------------------------------------------------------


@pytest.mark.parametrize("length, limits", [
    (90, (90, 81, 99)), ({"target": 90}, (90, 81, 99)), ({"target": 90, "tolerance": 5}, (90, 85, 95)), ({"max": 60}, (None, None, 60)), (None, None),
])
def test_forms(length: Any, limits: Any) -> None:
    found = VideoConfig.model_validate(silent(3, length=length)).length_limits
    assert found == limits if limits is None or limits[0] is None else found == pytest.approx(limits)


@pytest.mark.parametrize("length, message", [
    (0, "length: Input should be greater than 0"),
    (float("inf"), "length: Input should be a finite number"),
    (True, "length: Input should be a number or a mapping"),
    ("90", "length: Input should be a number or a mapping"),
    ({}, "length: give either target or max"),
    ({"target": 90, "max": 100}, "length: give either target or max"),
    ({"max": 60, "tolerance": 5}, "length: tolerance needs a target"),
    ({"target": 5, "tolerance": 5}, "length: tolerance (5 s) must be smaller than target (5 s)"),
])
def test_bad_values(make_project: Any, length: Any, message: str) -> None:
    with pytest.raises(VidgenError) as caught:
        Project.load(make_project(silent(3, length=length)))
    assert message in str(caught.value)


def test_a_variants_length_replaces_the_whole_value_and_a_cut_inherits_none(make_project: Any) -> None:
    cut = {"scenes": ["s1"]}
    root = make_project(silent(5, 5, length={"target": 90, "tolerance": 5}, variants={
        "same": {"output": "x"}, "most": {"length": {"max": 60}}, "number": {"length": 30}, "none": {"length": None},
        "short": {"cut": cut}, "short_max": {"cut": cut, "length": {"max": 45}},
    }))
    limits = {name: Project.load(root, variant=name).config.length_limits for name in ("same", "most", "number", "none", "short", "short_max")}
    assert limits["same"] == (90, 85, 95) and limits["most"] == (None, None, 60) and limits["number"] == (30, 27, 33)
    assert limits["none"] is None and limits["short"] is None and limits["short_max"] == (None, None, 45)


def test_a_films_own_cut_keeps_its_length(make_project: Any) -> None:
    root = make_project(silent(5, 5, length=90, cut={"scenes": ["s1"]}, variants={"vertical": {"output": "x"}}))
    assert Project.load(root).config.length == Project.load(root, variant="vertical").config.length == 90


def test_length_renders_nothing_again(make_project: Any) -> None:
    root = make_project(silent(3))
    before = scene_fingerprint(Project.load(root), "s1")
    make_project(silent(3, length={"max": 60}))
    assert scene_fingerprint(Project.load(root), "s1") == before


# ----- the warning -----------------------------------------------------------------------------------


def test_over_under_and_inside(make_project: Any) -> None:
    root = make_project(narrated(variants={
        "over": {"length": {"target": 15, "tolerance": 2}}, "under": {"length": 40}, "inside": {"length": 22}, "most": {"length": {"max": 20}},
    }))
    seconds = planned_length(Project.load(root)).seconds
    assert seconds == pytest.approx(23, abs=1.01)   # 2 x 10 s, 2 s, the fade-outs of the narrated cards
    assert warnings_of(root) == [] == warnings_of(root, "inside")
    (over,), (under,), (most,) = (warnings_of(root, name) for name in ("over", "under", "most"))
    cut = f"{seconds - 17:.1f}"
    assert over.startswith(f"length: the video is planned {seconds:.1f} s long, {cut} s over its 17 s (target 15 s ± 2); cut about ")
    assert over.split("longest scenes: ")[1].split(", ")[2] == "end 2.0 s"
    assert under == (
        f"length: the video is planned {seconds:.1f} s long, {36 - seconds:.1f} s under its 36 s (target 40 s ± 4); add about {int(np.ceil((36 - seconds) * 2.6))} words"
    )
    assert " over its 20 s (max); " in most


def test_a_film_without_beats_gets_no_words_and_the_limit_itself_is_inside(make_project: Any) -> None:
    root = make_project(silent(3, 5, 1, 4, length={"max": 10}, variants={"at": {"length": {"max": 13}}, "low": {"length": 50}}))
    assert warnings_of(root) == ["length: the video is planned 13.0 s long, 3.0 s over its 10 s (max); longest scenes: s2 5.0 s, s4 4.0 s, s1 3.0 s"]
    assert warnings_of(root, "at") == []
    assert warnings_of(root, "low") == ["length: the video is planned 13.0 s long, 32.0 s under its 45 s (target 50 s ± 5)"]


def test_a_frame_over_the_limit_is_on_it(make_project: Any) -> None:
    root = make_project(silent(13, length={"max": 12.96}, variants={"over": {"length": {"max": 12.9}}, "under": {"length": {"target": 14, "tolerance": 0.96}}}))
    assert warnings_of(root) == [] == warnings_of(root, "under")
    assert " 0.1 s over its 12.9 s (max); " in warnings_of(root, "over")[0]


@pytest.mark.parametrize("text, advice", [
    ("图形处理器很快。" * 10, "cut about 16 characters"),   # 70 characters in 14.8 s
    ("GPU 图形处理器很快。" * 10, "cut about 13 characters"),
    ("The word 茶 is tea. " * 6, "cut about 9 words"),   # 3.3 s at 2.6 words per second
])
def test_chinese_is_cut_by_characters(make_project: Any, text: str, advice: str) -> None:
    data = {"title": "Film", "narration": {"pad": 0}, "scenes": [{"id": "a", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": text}]}]}
    seconds = planned_length(Project.load(make_project(data))).seconds
    assert seconds is not None
    root = make_project({**data, "length": {"max": round(seconds - 3.3, 2)}})
    assert advice in warnings_of(root)[0]


@pytest.mark.parametrize("most, reported", [(8, "length"), (10, "shorts"), (12, "shorts")])
def test_a_short_reports_the_smaller_maximum_once(make_project: Any, most: float, reported: str) -> None:
    project = Project.load(make_project(silent(13, format={"width": 1080, "height": 1920}, shorts={"max_seconds": 10}, length={"max": most})))
    (message,) = shorts_warnings(project) + length_warnings(project)
    assert message.startswith(f"{reported}: the video is planned 13.0 s long")


def test_a_short_under_its_target_is_still_warned_about(make_project: Any) -> None:
    project = Project.load(make_project(silent(13, format={"width": 1080, "height": 1920}, shorts=True, length={"target": 40})))
    assert shorts_warnings(project) == [] and " under its 36 s " in length_warnings(project)[0]


# ----- the planned length ------------------------------------------------------------------------------


def test_recordings_time_their_beats_and_the_words(make_project: Any) -> None:
    root = make_project(narrated(length={"max": 20}))
    estimate = planned_length(Project.load(root))
    assert duration_summary(Project.load(root)).endswith(" (planned from word count)")
    record(root, "intro_b1", 16)
    voiced_before_the_text_changed(root, "intro_b1")
    project = Project.load(root)
    planned = planned_length(project)
    assert planned.seconds == pytest.approx(estimate.seconds + 6, abs=0.04)
    assert planned.units_per_second == pytest.approx(52 / 26) and estimate.units_per_second == pytest.approx(2.6)
    assert duration_summary(project).endswith(" (planned; 1 of 2 beats timed by their recordings, 1 outdated)")


def test_an_authors_own_recording_counts_as_recorded(make_project: Any) -> None:
    root = make_project(narrated())
    record(root, "intro_b1", 1)
    assert [status.state for status in audio_status(Project.load(root))] == ["own", "missing"]
    assert duration_summary(Project.load(root)).endswith(" (planned; 1 of 2 beats timed by their recordings)")


@pytest.mark.parametrize("timing", ["speech", "video"])
def test_an_audio_only_project_is_as_long_as_its_sound(make_project: Any, timing: str) -> None:
    data = narrated(audio_only=True, pacing={"timing": timing, "lead_in": 1, "tail": 2, "scene": 3}, length={"max": 5})
    data["scenes"][1]["beats"] = [{"text": "One two three.", "sting": "reveal"}, {"text": "Four five six.", "overlap": 0.3}]
    project = Project.load(make_project(data))
    sound = plan_audio(project)
    durations, seconds = planned_durations(project)
    assert seconds == pytest.approx(sound.duration) and durations == pytest.approx([scene.duration for scene in sound.scenes])
    assert planned_length(project).seconds == seconds
    assert length_warnings(project)[0].startswith(f"length: the audio is planned {seconds:.1f} s long")


def test_an_extension_scenes_fade_out_counts(make_project: Any) -> None:
    root = make_project({"title": "Film", "narration": {"pad": 0}, "scenes": [{"id": "a", "type": "slow_end", "beats": [{"text": " ".join(["word"] * 26)}]}]})
    write_files(root, {"extensions/slow.py": """
        from vidgen.api import NarratedScene, scene

        @scene("slow_end")
        class SlowEnd(NarratedScene):
            outro = 4.0
        """})
    assert planned_length(Project.load(root)).seconds == pytest.approx(14)
    (root / "extensions" / "slow.py").write_text("raise RuntimeError('broken')\n", encoding="utf-8")
    assert planned_length(Project.load(root)).seconds is None
    assert length_warnings(Project.load(root)) == []   # validate reports the extension itself


def test_a_failing_outro_seconds_does_not_stop_validate(make_project: Any, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project({"title": "Film", "length": 9, "scenes": [{"id": "a", "type": "fader", "beats": [{"text": "Hello."}]}]})
    write_files(root, {"extensions/fader.py": """
        from vidgen.api import NarratedScene, SceneParams, scene

        @scene("fader")
        class Fader(NarratedScene):
            class Params(SceneParams):
                fade: float

            @classmethod
            def outro_seconds(cls, params):
                return params["fade"]
        """})
    assert main(["validate", str(root), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["planned_duration"] is None and [p["location"] for p in doc["problems"]] == ["scenes[0].params.fade"]
    assert any("scene 'a': the fade-out of scene type 'fader' cannot be computed: KeyError: 'fade'" in w["message"] for w in doc["warnings"])


# ----- validate --------------------------------------------------------------------------------------


def test_an_unreadable_mp3_is_a_problem_and_leaves_the_estimate(make_project: Any, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(narrated(length=60, shorts=True, transition="fade_color"))
    record(root, "demo_b1", 1)
    (root / "audio" / "intro_b1.mp3").write_bytes(b"no audio")
    project = Project.load(root)
    (warning,) = [w for w in validate_warnings(project) if w.startswith("duration:")]
    assert "cannot read audio file" in warning and "intro_b1.mp3" in warning
    assert duration_summary(project) == "~0:22 (estimated from word count)"
    capsys.readouterr()
    assert main(["validate", str(root), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    [problem] = doc["problems"]
    assert problem["location"] == "scenes[0].beats[0]" and problem["message"].startswith("audio/intro_b1.mp3 cannot be read: ")
    assert doc["planned_duration"] is None and doc["estimated_duration"] == 22
    assert doc["length"] == {"target": 60, "min": 54, "max": 66, "planned": None, "over": None}
    assert any("intro_b1.mp3" in w["message"] for w in doc["warnings"])


def test_validate_json_and_line(make_project: Any, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(silent(3, 10, length={"max": 10}, variants={
        "cut": {"cut": {"scenes": ["s1"]}}, "low": {"length": {"target": 20, "tolerance": 1}}, "in": {"length": 13}, "broken": {"length": -1},
    }))
    assert main(["validate", str(root), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["planned_duration"] == 13 and doc["length"] == {"target": None, "min": None, "max": 10, "planned": 13, "over": 3}
    variants = {v["name"]: (v["planned_duration"], v["length"]) for v in doc["variants"]}
    assert variants["cut"] == (3, None) and variants["broken"] == (None, None)
    assert variants["low"] == (13, {"target": 20, "min": 19, "max": 21, "planned": 13, "over": -6})
    assert variants["in"][1]["over"] == 0
    assert duration_summary(Project.load(root)) == "~0:13 (planned)"


@pytest.mark.slow
def test_kphi3_is_planned_from_its_recordings() -> None:
    project = Project.load(EXAMPLES / "kphi3")
    assert planned_length(project).seconds == pytest.approx(224.47, abs=0.05)
    assert duration_summary(project) == "~3:44 (planned; 27 of 27 beats timed by their recordings)"
