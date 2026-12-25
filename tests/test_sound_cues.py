"""``subtitles.sounds``: descriptions of the sounds and the music in the subtitle files (no render)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import minimal_config

from vidgen.ambience import AMBIENCE_BEDS
from vidgen.cli import check_project
from vidgen.composer import MOODS
from vidgen.config import VideoConfig
from vidgen.delivery import Part, mix_parts, write_parts
from vidgen.errors import VidgenError
from vidgen.music import BUILTIN_BEDS
from vidgen.project import Project
from vidgen.render.fingerprint import NOT_RENDER_INPUTS, scene_fingerprint
from vidgen.render.pipeline import subtitle_cues, video_cues
from vidgen.scoring import resolve
from vidgen.sfx import BUILTIN_SOUNDS
from vidgen.sound_cues import SOUND_TEXTS, HeardSound, config_problems, heard_sounds, sounds_between, with_sounds, without_repeats
from vidgen.subtitles import Cue, format_srt
from vidgen.voicesounds import VOICE_SOUNDS


def sfx(sound: str, time: float, beat: str | None = None, **more: Any) -> dict[str, Any]:
    return {"sound": sound, "time": time, "beat": beat, **more}


def story(subtitles: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """Two spoken lines (the second with a laugh), then a silent scene."""
    beats = [{"id": "b1", "text": "Who is there? [gasp]"}, {"id": "b2", "text": "Nobody answered. [laugh] Only the wind."}]
    scenes = [{"id": "door", "type": "text_card", "params": {"text": "Night"}, "beats": beats},
              {"id": "quiet", "type": "text_card", "params": {"text": "Storm"}, "duration": 6}]
    return minimal_config(scenes=scenes, subtitles=subtitles, **overrides)


def timings(*effects: dict[str, Any], music: list[dict[str, Any]] | None = None, ambience: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The combined timings of :func:`story`'s render, 12 s long."""
    return {
        "audio": True, "duration": 12.0,
        "scenes": [
            {"id": "door", "type": "text_card", "start": 0.0, "duration": 6.0, "sfx": list(effects),
             "beats": [{"id": "b1", "start": 0.0, "end": 2.0, "text": "Who is there?"},
                       {"id": "b2", "start": 2.4, "end": 5.6, "text": "Nobody answered. Only the wind."}]},
            {"id": "quiet", "type": "text_card", "start": 6.0, "duration": 6.0, "beats": []},
        ],
        "mix": {"music": music or [], "ambience": ambience or []},
    }


CALM = {"source": "calm", "kind": "bed", "start": 0.0, "end": 12.0}


@pytest.fixture
def load(make_project: Callable[..., Path]) -> Callable[..., Project]:
    return lambda subtitles, **overrides: Project.load(make_project(story(subtitles, **overrides)))


def texts(project: Project, of: dict[str, Any]) -> list[tuple[float, str]]:
    return [(round(h.start, 2), h.text) for h in without_repeats(heard_sounds(project, of))]


# ----- where the descriptions go ---------------------------------------------------------------------

SPOKEN = [Cue(1.5, 4.0, "One."), Cue(4.3, 6.0, "Two."), Cue(6.0, 8.0, "Three.")]


def effect(start: float, text: str, **more: Any) -> HeardSound:
    return HeardSound(start, start + 0.5, text, **more)


def music(start: float, end: float, text: str = "calm music") -> HeardSound:
    return HeardSound(start, end, text, is_background=True)


@pytest.mark.parametrize(
    "heard, added, on_lines",
    [
        ([effect(0.2, "a")], [Cue(0.2, 1.5, "[a]")], {}),                                   # a pause: its own cue, until the next line
        ([effect(1.4, "a")], [Cue(0.5, 1.5, "[a]")], {}),                                   # never shorter than a second
        ([effect(9.0, "a")], [Cue(9.0, 12.0, "[a]")], {}),                                  # at most three seconds
        ([effect(9.0, "a"), effect(10.5, "b")], [Cue(9.0, 10.5, "[a]"), Cue(10.5, 13.5, "[b]")], {}),
        ([effect(9.0, "a"), effect(9.4, "b")], [Cue(9.0, 12.0, "[a, b]")], {}),             # together
        ([effect(9.0, "a" * 30), effect(9.4, "b" * 30)], [Cue(9.0, 10.0, f"[{'a' * 30}]"), Cue(10.0, 13.0, f"[{'b' * 30}]")], {}),
        ([effect(2.0, "a"), effect(3.0, "b")], [], {0: "[a, b]"}),                          # under speech: the first line of that cue
        ([effect(2.0, "a" * 30), effect(3.0, "b" * 30)], [], {0: f"[{'a' * 30}]", 1: f"[{'b' * 30}]"}),
        ([effect(4.1, "a")], [], {1: "[a]"}),                                               # a short gap: the next cue
        ([effect(4.05, "a", line=(1.5, 4.0))], [], {0: "[a]"}),                             # a breath after its line
        ([music(4.5, 20)], [Cue(8.0, 11.0, "[calm music]")], {}),                           # music waits for a pause
        ([music(4.5, 7.5)], [], {1: "[calm music]"}),                                       # over before the pause
        ([music(0.0, 20), effect(0.1, "a")], [Cue(0.1, 1.5, "[a, calm music]")], {}),
    ],
)
def test_placement(heard: list[HeardSound], added: list[Cue], on_lines: dict[int, str]) -> None:
    got = with_sounds(list(SPOKEN), heard, 20.0)
    spoken = [cue._replace(text=f"{on_lines[k]}\n{cue.text}") if k in on_lines else cue for k, cue in enumerate(SPOKEN)]
    assert got == sorted([*spoken, *(Cue(round(c.start, 6), c.end, c.text) for c in added)])


def test_after_the_last_line_without_room_the_last_cue_says_it() -> None:
    assert [c.text for c in with_sounds(list(SPOKEN), [effect(8.2, "a")], 8.6)] == ["One.", "Two.", "[a]\nThree."]
    assert with_sounds([], [effect(0.1, "a")], 0.5) == []


def test_a_full_line_loses_no_description(caplog: pytest.LogCaptureFixture) -> None:
    long, wide = "a" * 30, "b" * 30
    dense = [Cue(0.0, 6.0, "One."), Cue(6.0, 12.0, "Two.")]
    assert [c.text for c in with_sounds(dense, [effect(0.5, long), music(0.0, 12.0, wide)], 12.0)] == [f"[{long}]\nOne.", f"[{wide}]\nTwo."]
    assert [c.text for c in with_sounds(dense, [effect(7.0, long), effect(8.0, wide)], 12.0)] == [f"[{wide}]\nOne.", f"[{long}]\nTwo."]
    assert not caplog.messages
    with_sounds(dense[:1], [effect(0.5, long), effect(1.0, wide)], 6.0)
    assert "no room to describe" in caplog.text


def test_long_descriptions_at_an_unround_time_follow_each_other() -> None:
    start = 7.770255
    assert (start + 1.0) - start < 1.0   # the rounding this test is about
    got = with_sounds([], [effect(start, "a" * 30), effect(start, "b" * 30)], 20.0)
    assert [round(c.start - start, 6) for c in got] == [0.0, 1.0]


def test_new_cues_overlap_nothing_and_spoken_times_stay() -> None:
    heard = [effect(k * 0.37, f"sound {k}") for k in range(50)] + [music(0, 9), music(9, 20, "tense music")]
    got = with_sounds(list(SPOKEN), heard, 20.0)
    assert all(a.end <= b.start and b.end - b.start >= 1 - 1e-9 for a, b in zip(got, got[1:]))
    assert [(c.start, c.end) for c in got if "." in c.text] == [(c.start, c.end) for c in SPOKEN]


# ----- what is heard ---------------------------------------------------------------------------------


def test_every_sound_bed_mood_and_voice_sound_is_decided() -> None:
    names = {*BUILTIN_SOUNDS, *AMBIENCE_BEDS, *BUILTIN_BEDS, *MOODS, *VOICE_SOUNDS}
    assert names <= set(SOUND_TEXTS), names - set(SOUND_TEXTS)
    VideoConfig.model_validate(story({"sound_names": SOUND_TEXTS}))   # each fits a line


def test_a_story_can_be_followed_without_sound(load: Callable[..., Project]) -> None:
    project = load({"sounds": True}, music="calm")
    rendered = timings(sfx("gasp", 2.05, "b1"), sfx("thunder", 0.2, "b1"), sfx("knock", 1.4, "b1"), sfx("whoosh", 7.0), sfx("thunder", 9.0), music=[CALM])
    cues = subtitle_cues(project, rendered)
    assert [c.text for c in cues] == [
        "[thunder rumbles, knocking on door, gasps]\nWho is there?",
        "[laughs]\nNobody answered. Only the wind.",
        "[calm music]",
        "[thunder rumbles]",
    ]


def test_off_changes_nothing(load: Callable[..., Project]) -> None:
    project, rendered = load({"sound_names": {"thunder": "boom"}}), timings(sfx("thunder", 8.0), music=[CALM])
    assert heard_sounds(project, rendered) == []
    assert format_srt(subtitle_cues(project, rendered)) == format_srt(video_cues(project, rendered))
    assert heard_sounds(load({"sounds": True}), {**rendered, "audio": False}) == []


def test_names_repeats_and_project_sounds(load: Callable[..., Project]) -> None:
    project = load({"sounds": True, "sound_names": {"thunder": "it thunders", "whoosh": "wind", "laugh": None, "knock": None}})
    rendered = timings(
        sfx("thunder", 6.0, align="end"), sfx("thunder", 8.0), sfx("whoosh", 7.0), sfx("knock", 8.0), sfx("dog_bark", 9.0),
        *(sfx(f"step_{ground}", 6.0 + k * 0.5) for k, ground in enumerate(("wood", "stone", "grass"))),
        sfx("footstep", 14.0),
    )
    assert texts(project, {**rendered, "duration": 20.0}) == [
        (3.0, "it thunders"), (6.0, "footsteps"), (7.0, "wind"), (9.0, "dog bark"), (14.0, "footsteps"),
    ]


def test_music_and_ambience(load: Callable[..., Project]) -> None:
    project = load({"sounds": True, "sound_names": {"laugh": None, "tension": "low strings"}})
    composed = {"source": "compose: playful", "kind": "composed", "start": 0.0, "end": 12.0}
    scene = project.config.scenes[1]
    assert texts(project, timings(music=[CALM], ambience=[{"bed": "rain", "start": 1.0, "end": 9.0}, {"bed": "room_tone", "start": 0.0, "end": 9.0}])) == [
        (0.0, "calm music"), (1.0, "rain")]
    assert texts(project, timings(music=[{**CALM, "source": "assets/music/thunder.mp3", "kind": "file"}])) == [(0.0, "music")]
    assert texts(project, timings(music=[composed])) == [(0.0, "playful music")]
    scene.music = type(scene).model_validate({"id": "x", "type": "t", "duration": 1, "music": {"mood": "tense"}}).music
    assert texts(project, timings(music=[composed])) == [(0.0, "playful music"), (6.0, "tense music")]
    scene.music = False
    (heard,) = heard_sounds(project, timings(music=[CALM]))
    assert (heard.start, heard.end) == (0.0, 6.0)


def test_themes_are_called_by_their_name_or_what_they_play(load: Callable[..., Project]) -> None:
    themes = {"tension": "enigma", "hope": {"source": "bright", "transpose": 2}, "love": "assets/music/love.mp3"}
    project = load({"sounds": True, "sound_names": {"laugh": None, "tension": "low strings"}}, score={"themes": themes})

    def theme(name: str) -> dict[str, Any]:
        """As the mix reports it: the source is the theme's label."""
        play = resolve(project.config, name)
        return {**CALM, "source": play.label, "kind": "theme" if play.changes_score else "bed", "theme": name}

    assert [texts(project, timings(music=[theme(name)]))[0][1] for name in ("tension", "hope", "love", "calm")] == [
        "low strings", "bright music", "music", "calm music"]


def test_what_nobody_hears_is_not_described(load: Callable[..., Project]) -> None:
    project = load({"sounds": True, "sound_names": {"laugh": None}})
    rendered = timings(sfx("thunder", 1.0, gain=-60), sfx("knock", 12.5), music=[{**CALM, "volume": -60.0}])
    assert heard_sounds(project, rendered) == []


def test_a_project_sound_is_not_the_bed_of_its_name(load: Callable[..., Project]) -> None:
    project = load({"sounds": True, "sound_names": {"laugh": None}})
    assert texts(project, timings(sfx("neon", 7.0))) == [(7.0, "neon")]


def test_another_language_gets_only_given_names(load: Callable[..., Project], caplog: pytest.LogCaptureFixture) -> None:
    project = load({"sounds": True, "sound_names": {"thunder": "Donner"}}, language="de")
    with caplog.at_level(logging.WARNING):
        found = texts(project, timings(sfx("thunder", 6.5), sfx("knock", 7.0), sfx("pop", 7.0), music=[CALM]))
    assert found == [(6.5, "Donner")]
    (warning,) = caplog.messages
    assert "knock, laugh, calm:" in warning and "pop" not in warning


def test_the_sounds_of_a_part() -> None:
    heard = [effect(1.0, "a"), music(0.0, 20.0), effect(9.5, "b", line=(9.0, 9.5)), effect(12.0, "c")]
    assert sounds_between(heard, 5.0, 10.0) == [HeardSound(0.0, 5.0, "calm music", True), HeardSound(4.5, 5.0, "b", line=(4.0, 4.5))]


def test_the_files_of_a_split_render_describe_their_own_sounds(load: Callable[..., Project], tmp_path: Path) -> None:
    project = load({"sounds": True}, output="film", audio_output={"format": "wav", "split": "chapters", "transcripts": ["srt"]})
    parts = [Part(1, "Door", 0.0, 6.0, ("door",)), Part(2, "Quiet", 6.0, 12.0, ("quiet",))]
    mixed = mix_parts(parts, tmp_path)
    for part in mixed:
        part.path.write_bytes(b"")
    effects = [sfx("thunder", 5.5), sfx("thunder", 9.0)]   # one run of thunder over both files
    written = write_parts(project, False, timings(*effects, music=[CALM]), parts, mixed)
    assert "[laughs, thunder rumbles]\nNobody answered." in written.transcripts["srt_01"].read_text(encoding="utf-8")
    assert written.transcripts["srt_02"].read_text(encoding="utf-8") == (
        "1\n00:00:00,000 --> 00:00:03,000\n[calm music]\n\n2\n00:00:03,000 --> 00:00:06,000\n[thunder rumbles]\n")


# ----- the settings ----------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["[boom]", "two\nlines", "", " ", "x" * 41, "雷" * 21, "<b>boom</b>"])
def test_a_description_is_one_short_line(text: str) -> None:
    with pytest.raises(ValueError, match="write the words on one line"):
        VideoConfig.model_validate(story({"sound_names": {"thunder": text}}))


def test_an_unknown_name_is_a_problem(load: Callable[..., Project]) -> None:
    good = {"thunder": "boom", "music": "piano", "storm": "storm music", "laugh": None, "dread": "low strings"}
    project = load({"sound_names": good}, music="assets/music/storm.mp3", score={"themes": {"dread": "enigma"}})
    assert config_problems(project.config, project.root) == []
    (problem,) = [p for p in check_project(load({"sound_names": {"thundr": "boom"}})) if "sound_names" in p]
    assert "subtitles.sound_names.thundr" in problem and "did you mean 'thunder'" in problem


def test_the_render_stops_on_an_unknown_name(load: Callable[..., Project]) -> None:
    from vidgen import extensions
    from vidgen.render.pipeline import _check_scenes

    project = load({"sound_names": {"thundr": "boom"}})
    with extensions.project_session(project), pytest.raises(VidgenError, match="invalid subtitles\n.*thundr"):
        _check_scenes(project)


def test_no_scene_renders_again(load: Callable[..., Project]) -> None:
    def fingerprint(**subtitles: Any) -> str:
        return scene_fingerprint(load(subtitles, overlays=[{"type": "captions"}]), "door")

    assert fingerprint(sounds=True, sound_names={"thunder": "boom"}) == fingerprint()
    assert fingerprint(speakers="name") != fingerprint()
    assert "sound_cues.py" in NOT_RENDER_INPUTS
