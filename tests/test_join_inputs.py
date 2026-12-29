"""What the join adds to the scenes (music, loudness, chapters, tags, subtitle settings) changed since the
film was joined: ``timings.json`` records it, and the commands that read the film name it."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import write_files
from test_json_output import documented, run_json
from test_outdated_video import config, edit, joined_timings
from test_publish import message, statuses, write_join_with_chapters
from test_render_reasons import film, write_film  # noqa: F401 - a fixture
from test_render_steps import Workers, workers, write_config  # noqa: F401 - a fixture
from vidgen.cli import main
from vidgen.config import MusicCue
from vidgen.project import Project
from vidgen.publish import write_publish
from vidgen.render import pipeline
from vidgen.render.join_inputs import changed_join_inputs, join_digests, join_record
from vidgen.render.pipeline import last_join, outdated_video_note, render_project

MakeProject = Callable[..., Path]
Change = Callable[[dict[str, Any]], Any]
SCORE = {"themes": {"love": "calm", "unused": "pulse"}}


def film_data(change: Change = lambda data: None, **settings: Any) -> dict[str, Any]:
    """The config of three scenes, the second a chapter with two voices, after ``change``."""
    data = config({"a": "A", "b": "B", "c": "C"}, **settings)
    del data["scenes"][1]["duration"]
    data["scenes"][1].update(chapter="Middle", beats=[{"id": "b1", "text": "One two."}, {"id": "b2", "text": "Three.", "voice": "ana"}])
    data["voices"] = {"ana": {"voice_id": "x"}}
    change(data)
    return data


def recorded(project: Project, sounds: tuple[str, ...] = (), audio: bool = True) -> dict[str, Any]:
    """:func:`joined_timings` with the record of what the join used."""
    timings = {**joined_timings(project), "audio": audio, "join_inputs": join_digests(project, sounds, audio)}
    timings["scenes"][0]["sfx"] = [{"time": 0.0, "sound": name} for name in sounds]
    return timings


def scene(index: int, **keys: Any) -> Change:
    return lambda data: data["scenes"][index].update(keys)


def beat(**keys: Any) -> Change:
    return lambda data: data["scenes"][1]["beats"][0].update(keys)


def top(**keys: Any) -> Change:
    return lambda data: data.update(keys)


@pytest.mark.parametrize(("settings", "change", "parts"), [
    ({}, top(music="calm"), ["music", "audio settings"]),   # `normalize: auto` normalises a film with music
    ({"music": "calm"}, top(music={"source": "calm", "volume": -3}), ["music"]),
    ({"music": "calm"}, scene(2, music=False), ["music"]),
    ({"music": "a.mp3"}, top(music={"source": "a.mp3", "level": "bed"}), []),
    ({"music": "a.mp3"}, top(music={"source": "a.mp3", "level": "file"}), ["music"]),
    ({"music": "calm"}, beat(music_pause=True), ["music"]),
    ({"music": "calm"}, top(audio={"music_width": 0.5}), ["music"]),
    ({"music": "calm"}, top(audio={"target_lufs": -14}), ["audio settings"]),
    ({}, top(audio={"target_lufs": -14, "level_voice": False}), []),   # not normalised
    ({}, top(audio={"level_voice": True}), ["audio settings"]),
    ({"music": "calm", "score": SCORE}, beat(motif="love"), ["music"]),
    ({"music": "calm", "score": SCORE}, top(score={**SCORE, "crossfade": 1}), []),   # no scene plays a theme
    ({"music": "calm"}, top(soundfont="other.sf2"), []),   # only composed music is played with it
    ({}, scene(0, ambience="rain"), ["ambience"]),
    ({}, beat(ambience={"start": "rain"}), ["ambience"]),
    ({}, top(audio={"ambience_crossfade": 1}), []),
    ({}, top(metadata={"artist": "Ana"}), ["MP4 tags"]),
    ({}, top(title="Other"), ["MP4 tags"]),
    ({"metadata": {"title": "Tides"}}, top(title="Other"), []),
    ({}, scene(1, chapter="Centre"), ["chapters"]),
    ({}, top(chapters={"intro": "Start"}), ["chapters"]),
    ({}, top(chapters={"youtube": False}), []),
    ({}, top(subtitles={"speakers": "name"}), ["subtitles"]),
    ({"subtitles": {"speakers": "name"}}, top(voices={"ana": {"voice_id": "x", "label": "Dr. Ana"}}), ["subtitles"]),
    ({}, top(voices={"ana": {"voice_id": "x", "label": "Dr. Ana"}}), []),
    ({}, top(subtitles={"sounds": True}), ["subtitles"]),
    ({}, top(subtitles={"sound_names": {"rain": "it pours"}}), []),
    ({}, top(subtitles={"file": "a.srt"}), ["subtitles"]),
    ({}, top(subtitles={"one_at_a_time": True}), ["subtitles"]),
    ({}, top(subtitles={"file": None, "one_at_a_time": False}), []),
    ({}, top(publish={"tags": ["moon"]}), []),
    ({}, top(render={"crf": 25}), ["quality or size"]),
    ({"render": {"crf": 25}}, top(render={"crf": 25, "max_mb": 16}), ["quality or size"]),
    ({"render": {"max_mb": 16}}, top(render={"max_mb": 16, "keep_intermediates": False}), []),
    ({"music": "calm", "subtitles": {"speakers": "name"}}, lambda data: data["scenes"].insert(0, {**data["scenes"][0], "id": "new"}), []),
])
def test_an_edit_is_named_by_its_part(make_project: MakeProject, settings: dict[str, Any], change: Change, parts: list[str]) -> None:
    root = make_project(film_data(**settings))
    timings = recorded(Project.load(root))
    assert changed_join_inputs(Project.load(root), timings) == []
    assert changed_join_inputs(edit(root, film_data(change, **settings)), timings) == parts


def test_only_another_level_is_recorded() -> None:
    assert "level" not in MusicCue(source="a.mp3").recorded_settings()   # as a film joined before the key existed
    assert MusicCue(source="a.mp3", level="file").recorded_settings()["level"] == "file"


def test_a_preview_ignores_the_quality_and_size(make_project: MakeProject) -> None:
    root = make_project(film_data())
    timings = {**recorded(Project.load(root)), "preview": True}
    assert changed_join_inputs(edit(root, film_data(top(render={"crf": 25, "max_mb": 16}))), timings) == []


def test_a_theme_is_told_when_it_is_played(make_project: MakeProject) -> None:
    def changed(**theme: Any) -> list[str]:
        themes = {**SCORE["themes"], **theme}
        return changed_join_inputs(edit(root, film_data(scene(0, music="love"), score={"themes": themes})), timings)

    root = make_project(film_data(scene(0, music="love"), score=SCORE))
    timings = recorded(Project.load(root))
    assert changed(unused="bright", more="lab") == [] and changed(love="lullaby") == changed(love={"source": "calm", "volume": 2}) == ["music"]


def test_a_motif_is_told_by_its_level_and_its_theme(make_project: MakeProject) -> None:
    def data(gain: int = 0, source: str = "calm") -> dict[str, Any]:
        return film_data(beat(motif={"theme": "love", "gain": gain}), score={"themes": {"love": source}})

    root = make_project(data())
    timings = recorded(Project.load(root))
    assert [changed_join_inputs(edit(root, edited), timings) for edited in (data(), data(gain=-3), data(source="lab"))] == [[], ["music"], ["music"]]


def test_files_count_by_their_bytes(make_project: MakeProject) -> None:
    root = make_project(film_data(music=[{"source": "assets/music/theme.mp3", "to": "a"}, {"source": "tune", "from": "b"}]))
    files = {name: root / "assets" / name for name in ("music/theme.mp3", "music/tune.yaml", "sfx/pop.wav", "sfx/other.wav")}
    for path in files.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"sound")
    project = Project.load(root)
    timings = recorded(project, sounds=("pop", "whoosh"))
    for name, parts in (("music/theme.mp3", ["music"]), ("music/tune.yaml", ["music"]), ("sfx/pop.wav", ["sound effects"]), ("sfx/other.wav", [])):
        os.utime(files[name], (1, 1))
        assert changed_join_inputs(project, timings) == []
        files[name].write_bytes(b"other")
        assert changed_join_inputs(project, timings) == parts
        files[name].unlink()
        assert changed_join_inputs(project, timings) == parts
        files[name].write_bytes(b"sound")


def test_a_silent_film_and_an_older_record(make_project: MakeProject) -> None:
    root = make_project(film_data())
    silent = recorded(Project.load(root), audio=False)
    edited = edit(root, film_data(scene(1, chapter="Centre"), music="calm", audio={"normalize": True}, subtitles={"sounds": True}))
    assert changed_join_inputs(edited, silent) == ["chapters"]
    for record in (None, "damaged", []):
        assert outdated_video_note(edited, {**silent, "join_inputs": record}) is None
    assert changed_join_inputs(edited, {**silent, "scenes": [None]}) == []


def test_the_note_names_the_parts_after_the_scenes(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(film_data(music="calm"))
    monkeypatch.chdir(root)
    timings = recorded(Project.load(root))
    assert outdated_video_note(Project.load(root), timings) is None
    edited = edit(root, film_data(scene(1, chapter="Centre"), music="lab"))
    note = "out.mp4 is out of date: music, chapters changed since it was joined; run vidgen render"
    assert outdated_video_note(edited, timings) == note
    both = edit(root, film_data(scene(0, params={"text": "New"}), music="lab"))
    assert outdated_video_note(both, timings) == ("out.mp4 is out of date: scene(s) a changed, music changed since it was joined "
                                                  "(their inputs or vidgen itself); run vidgen render")
    write_files(root, {"extensions/broken.py": "import no_such_module\n"})   # the scenes cannot be compared
    assert outdated_video_note(edited, timings) == note


def test_publish_warns_of_the_film_and_its_texts(make_project: MakeProject) -> None:
    root = make_project(film_data())
    project = Project.load(root)
    write_join_with_chapters(project, "Start", "Middle", "End")
    timings_file = project.render_dir(False) / "timings.json"
    timings = json.loads(timings_file.read_text(encoding="utf-8"))
    timings_file.write_text(json.dumps({**timings, "join_inputs": join_digests(project, (), True)}), encoding="utf-8")
    project.srt_path().write_text("1\n00:00:00,000 --> 00:00:01,000\nA\n", encoding="utf-8")
    names = ("video", "chapters", "subtitles")
    result = write_publish(project)
    assert [statuses(result, name) for name in names] == [["ok"]] * 3

    result = write_publish(edit(root, film_data(scene(1, chapter="Centre"), subtitles={"speakers": "name"})))
    assert [statuses(result, name) for name in names] == [["warning"]] * 3
    assert "out.mp4 is out of date: chapters, subtitles changed since it was joined" in message(result, "video")
    assert message(result, "chapters") == "3 chapters, with the titles they had when out.mp4 was joined; render again"
    assert message(result, "subtitles") == "out.srt was written with other subtitle settings; render again"
    assert "1:00 Middle" in result.texts.description   # the film's chapters


def test_dry_run_names_what_the_join_changes(film: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    def last_line(*options: str) -> str:
        assert main(["render", str(film), "--dry-run", *options]) == 0
        return capsys.readouterr().out.splitlines()[-1]

    def json_changes() -> list[str] | None:
        return run_json(["render", str(film), "--dry-run", "--json"], capsys)[1]["join_changes"]

    project = Project.load(film)
    assert last_line() == "0 of 3 scene(s) to render" and json_changes() is None   # nothing joined yet
    timings_file = project.render_dir(False) / "timings.json"
    pipeline.write_json(timings_file, {**recorded(project), "config": "video.yaml"})
    assert last_line() == "0 of 3 scene(s) to render" and json_changes() == []

    def add_music(data: dict[str, Any]) -> None:
        data.update(music="calm")
        data["scenes"][2]["chapter"] = "End"

    write_film(film, add_music)
    assert last_line() == "0 of 3 scene(s) to render; the video is joined again: music, audio settings, chapters changed"
    assert json_changes() == ["music", "audio settings", "chapters"]
    assert "joined again" not in last_line("--force", "--max-scenes", "1")
    (film / "other.yaml").write_bytes((film / "video.yaml").read_bytes())   # only another config's join is on record
    pipeline.write_json(timings_file, {**recorded(project), "config": "other.yaml"})
    assert json_changes() is None and last_line() == "0 of 3 scene(s) to render"
    documented("join_changes")


HOOK = """
from vidgen.api import *

@hook("pre_render")
def tags(ctx):
    ctx.project.config.metadata.artist = "Ana"
"""


def test_a_render_records_what_it_joined(tmp_path: Path, workers: Workers) -> None:  # noqa: F811
    def note_after(**settings: Any) -> str | None:
        write_config(root, {"a": "A", "b": "B"}, **settings)
        project = Project.load(root)
        return outdated_video_note(project, with_fingerprints(project))

    def with_fingerprints(project: Project) -> dict[str, Any]:   # the fake join writes none
        joined = last_join(project, False)
        assert joined is not None
        return {**joined[1], "scenes": joined_timings(project)["scenes"]}

    root = tmp_path / "film"
    write_config(root, {"a": "A", "b": "B"}, music="calm")
    render_project(Project.load(root))
    assert set(with_fingerprints(Project.load(root))["join_inputs"]) == {"music", "audio settings", "MP4 tags", "subtitles"}
    assert note_after(music="calm") is None and "music changed" in str(note_after(music="lab"))

    write_files(root, {"extensions/hooks.py": HOOK})
    write_config(root, {"a": "A", "b": "B"}, music="calm")
    render_project(Project.load(root))
    record = with_fingerprints(Project.load(root))["join_inputs"]
    assert record["MP4 tags"] is None and record["music"] is not None   # what the hook set is in no later load
    assert note_after(music="calm") is None and "music changed" in str(note_after(music="lab"))


def test_a_part_a_hook_adds_or_removes_is_not_compared(make_project: MakeProject) -> None:
    root = make_project(film_data())
    plain, hooked = Project.load(root), edit(root, film_data(music="calm"))
    for project, before in ((hooked, plain.config), (plain, hooked.config)):
        record = join_record(project, (), True, before)
        assert record["music"] is record["audio settings"] is None and record["chapters"] is not None
        assert all(changed_join_inputs(p, {**joined_timings(p), "join_inputs": record}) == [] for p in (plain, hooked))


@pytest.mark.render
@pytest.mark.slow
def test_a_real_render_is_quiet_until_its_music_changes(tmp_path: Path) -> None:
    root = tmp_path / "film"
    write_config(root, {"a": "A"}, music="calm")
    timings = render_project(Project.load(root)).timings
    assert outdated_video_note(Project.load(root), timings) is None
    write_config(root, {"a": "A"}, music="lab")
    assert "out.mp4 is out of date: music changed since it was joined" in str(outdated_video_note(Project.load(root), timings))
