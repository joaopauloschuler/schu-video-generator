"""``vidgen timings`` and ``vidgen.api.film_timings``: scenes, beats, speech and words in seconds of the film, before a
render. The recordings are tones with known silences."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import minimal_config

from vidgen.api import film_timings
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.film_timings import planned_timings
from vidgen.project import Project
from vidgen.sfx import RATE, write_wav
from vidgen.speech import write_alignment

MakeProject = Callable[..., Path]
FPS = 10
STEP = 0.0101   # speech_bounds measures in steps of 10 ms


def record(root: Path, beat_id: str, before: float, speech: float, after: float) -> None:
    """A recording of "one two", with its word times: each word takes half of the speech."""
    tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(round(speech * RATE)) / RATE)
    mp3 = root / "audio" / f"{beat_id}.mp3"
    write_wav(mp3, np.concatenate([np.zeros(round(before * RATE)), tone, np.zeros(round(after * RATE))]).astype(np.float32))
    middle, end = before + speech / 2, before + speech
    write_alignment(mp3.parent, beat_id, "one two", mp3.read_bytes(), {
        "characters": list("one two"), "character_start_times_seconds": [before] * 4 + [middle] * 3,
        "character_end_times_seconds": [middle] * 4 + [end] * 3})


def film(make_project: MakeProject, narration: dict[str, Any] | None = None, second: dict[str, Any] | None = None, **extra: Any) -> Project:
    """Scene ``talk`` (beats ``a`` and ``b``, recorded), a silent scene and scene ``late`` (beat ``c``, not recorded)."""
    scenes = [
        {"id": "talk", "type": "text_card", "params": {"text": "Hi"},
         "beats": [{"id": "a", "text": "one two"}, {"id": "b", "text": "one two", "voice": "other", **(second or {})}]},
        {"id": "still", "type": "text_card", "params": {"text": "Hi"}, "duration": 1.0},
        {"id": "late", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"id": "c", "text": "three four"}]},
    ]
    root = make_project(minimal_config(**{
        "scenes": scenes, "voices": {"other": {"voice_id": "o"}}, "format": {"width": 160, "height": 90, "fps": FPS},
        "preview": {"width": 160, "height": 90, "fps": 5}, "narration": {"pad": 0.4, "words_per_second": 2.0, **(narration or {})}, **extra}))
    record(root, "a", 0.4, 1.0, 0.6)
    record(root, "b", 0.2, 0.6, 0.5)
    return Project.load(root)


def beats(timings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {beat["id"]: beat for scene in timings["scenes"] for beat in scene["beats"]}


def test_every_time_is_a_second_of_the_film(make_project: MakeProject) -> None:
    project = film(make_project)
    timings = film_timings(project)
    planned = planned_timings(project, FPS)
    assert timings["fps"] == FPS and timings["duration"] == pytest.approx(planned["duration"])
    assert [(s["id"], s["type"], len(s["beats"])) for s in timings["scenes"]] == [("talk", "text_card", 2), ("still", "text_card", 0), ("late", "text_card", 1)]
    assert [s["start"] for s in timings["scenes"]] == pytest.approx([s["start"] for s in planned["scenes"]])
    a, b, c = beats(timings).values()
    assert (a["start"], a["end"], b["start"]) == pytest.approx((0.0, 2.0, 2.4))
    assert a["speech"] == pytest.approx([0.4, 1.4], abs=STEP) and b["speech"] == pytest.approx([2.6, 3.2], abs=STEP)
    assert [w["text"] for w in b["words"]] == ["one", "two"]
    assert [w["start"] for w in b["words"]] == pytest.approx([2.6, 2.9]) and b["words"][1]["end"] == pytest.approx(3.2)
    assert (a["estimated"], c["estimated"]) == (False, True)
    late = timings["scenes"][2]["start"]
    assert late > 4 and c["speech"] == [c["start"], c["end"]] == pytest.approx([late, late + 1.0])
    assert c["words"][0]["start"] == pytest.approx(late) and c["words"][-1]["end"] == pytest.approx(late + 1.0)


def test_trimmed_lines_are_timed_as_they_are_played(make_project: MakeProject) -> None:
    a, b, _ = beats(film_timings(film(make_project, {"trim": {"lead": 0.1, "tail": 0.1}}))).values()
    assert a["end"] == pytest.approx(1.2, abs=2 * STEP) and b["start"] == pytest.approx(1.6)
    assert a["speech"] == pytest.approx([0.1, 1.1], abs=2 * STEP) and b["speech"] == pytest.approx([1.7, 2.3], abs=2 * STEP)
    assert [w["start"] for w in b["words"]] == pytest.approx([1.7, 2.0], abs=2 * STEP)


def test_the_pause_between_two_lines_speech(make_project: MakeProject) -> None:
    a, b, _ = beats(film_timings(film(make_project, {"pad_from": "speech"}))).values()
    assert a["end"] == pytest.approx(a["speech"][1], abs=STEP)
    assert b["speech"][0] - a["speech"][1] == pytest.approx(0.4, abs=0.5 / FPS + STEP)


def test_joined_lines(make_project: MakeProject) -> None:
    a, b, _ = beats(film_timings(film(make_project, second={"overlap": 0.5}))).values()
    assert b["start"] == pytest.approx(0.9) and a["speech"][1] == pytest.approx(1.4, abs=STEP)   # both are heard for 0.5 s
    a, b, _ = beats(film_timings(film(make_project, second={"interrupt": True, "overlap": 0.5}))).values()
    assert a["end"] == b["start"] == a["speech"][1] == pytest.approx(0.9)   # cut there
    assert a["words"][1]["end"] == pytest.approx(1.4)


def test_scenes_that_a_transition_joins(make_project: MakeProject) -> None:
    talk, still, _ = film_timings(film(make_project, transition={"type": "crossfade", "duration": 0.5}))["scenes"]
    assert still["start"] == pytest.approx(talk["start"] + talk["duration"] - 0.5)


def test_an_audio_only_project_is_refused_unless_timed_as_the_video(make_project: MakeProject) -> None:
    with pytest.raises(VidgenError, match="audio_only project"):
        film_timings(film(make_project, audio_only=True))
    assert film_timings(film(make_project, audio_only=True, pacing={"timing": "video"}))["fps"] == FPS


def test_the_command_prints_a_table_and_writes_the_file(make_project: MakeProject, capsys: pytest.CaptureFixture[str]) -> None:
    project = film(make_project)
    assert main(["timings", str(project.root)]) == 0
    printed = capsys.readouterr().out
    assert "talk (text_card)" in printed and "a  speech 0.400 to 1.400  one two\n" in printed and "three four  (estimated: no audio yet)" in printed
    output = project.root / "assets" / "film.json"
    assert main(["timings", str(project.root), "--preview", "-o", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8")) == film_timings(project, 5)
    assert str(output) in capsys.readouterr().out


def test_the_file_never_replaces_another_one_of_the_project(make_project: MakeProject, capsys: pytest.CaptureFixture[str]) -> None:
    page = {"id": "page", "type": "web", "params": {"html": "<p>Hi</p>", "data": {"film": "assets/film.json"}}, "duration": 1.0}
    root = make_project(minimal_config(scenes=[page]))
    output = root / "assets" / "film.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text('{"mine": 1}', encoding="utf-8")
    command = ["timings", str(root), "-o", str(output)]
    assert main(command) == 1 and "is a file this project uses" in capsys.readouterr().err
    output.unlink()
    assert main(command) == 0 and main(command) == 0   # its own file, also when the config names it
    for wrong, message in ((root / "video.yaml", "ending in .json"), (root / "assets", "is a folder")):
        assert main([*command[:-1], str(wrong)]) == 1 and message in capsys.readouterr().err
