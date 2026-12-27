"""``vidgen render --only ID``: a video of some scenes that leaves the film alone. Only the last test renders."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import av
import numpy as np
import pytest
import yaml

from conftest import write_files
from test_render import store_warnings
from test_render_steps import Workers, workers  # noqa: F401 - a fixture
from vidgen import extensions
from vidgen.cli import main
from vidgen.config import MusicCue
from vidgen.errors import VidgenError
from vidgen.next_command import render_command
from vidgen.project import Project
from vidgen.render import only, pipeline
from vidgen.render.pipeline import Excerpt

FPS = 10
W, H = 160, 90


def _scene(scene_id: str, **more: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": "title", "params": {"title": scene_id.upper()}, "beats": [{"text": f"Words of {scene_id} here."}], **more}


def _write(root: Path, scenes: list[dict[str, Any]], **more: Any) -> Path:
    size = {"width": W, "height": H, "fps": FPS}
    root.mkdir(exist_ok=True)
    text = yaml.safe_dump({"title": "Film", "output": "film", "format": size, "preview": size, **more, "scenes": scenes}, sort_keys=False)
    (root / "video.yaml").write_text(text, encoding="utf-8")
    return root


def _project(root: Path, scenes: list[dict[str, Any]], **more: Any) -> Project:
    return Project.load(_write(root, scenes, **more))


# ----- what is asked for ----------------------------------------------------------------------------------


@pytest.mark.parametrize("option", [
    ["--scene", "a"], ["--max-scenes", "1"], ["--audio-only"], ["--frames"], ["--frames-per-beat", "2"], ["--guide-passes"], ["--keep-going"], ["--dry-run"],
])
def test_options_of_the_whole_film_are_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str], option: list[str]) -> None:
    assert main(["render", str(_write(tmp_path, [_scene("a")])), "--only", "a", *option]) == 1
    assert f"--only: not with {option[0]}" in capsys.readouterr().err


def test_an_unknown_scene_and_a_project_without_pictures_are_refused(tmp_path: Path) -> None:
    with pytest.raises(VidgenError, match="unknown scene.s.: x; scenes: a"):
        only.render_only(_project(tmp_path / "film", [_scene("a")]), True, ["x"])
    with pytest.raises(VidgenError, match="--only: this project is audio_only: true"):
        only.render_only(_project(tmp_path / "sound", [_scene("a")], audio_only=True), True, ["a"])


def test_the_file_is_named_after_its_scenes(tmp_path: Path) -> None:
    root = _write(tmp_path, [_scene("a")], variants={"tall": {}})
    assert only.only_path(Project.load(root), False, ["a"]) == root / "exports" / "film_only_a.mp4"
    assert only.only_path(Project.load(root, variant="tall"), True, ["a", "b", "c", "d"]).name == "film_tall_preview_only_a-b-c-d.mp4"
    assert only.only_path(Project.load(root, draft=True), True, list("abcde")).name == "film_draft_only_a-and-4-more.mp4"
    assert only.only_path(Project.load(root, output_dir=tmp_path / "there"), False, ["a"]) == tmp_path / "there" / "film_only_a.mp4"
    assert render_command(root / "video.yaml", preview=True, only=["a", "b"]).endswith("--preview --only a --only b")


# ----- which scenes are drawn -----------------------------------------------------------------------------

HOOKS = """
from vidgen.api import *

@hook("pre_render")
def before(ctx):
    print("hook pre_render", *ctx.data["scenes"])

@hook("post_scene")
def scene(ctx):
    print("hook post_scene", ctx.data["scene_id"])

@hook("post_render")
def after(ctx):
    print("hook post_render")
"""


def test_only_the_scenes_asked_for_and_what_they_carry_are_drawn(
    tmp_path: Path, workers: Workers, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:
    root = _write(tmp_path, [_scene("a"), _scene("b", carry=["title"]), _scene("c", carry=["title"]), _scene("d")])
    write_files(root, {"extensions/hooks.py": HOOKS})
    joined: list[list[str]] = []

    def join(project: Project, preview: bool, no_audio: bool, ffmpeg: str, excerpt: Excerpt) -> tuple[Path, dict[str, Any]]:
        joined.append([spec.id for spec in project.config.scenes])
        excerpt.work_dir.mkdir()
        return Workers.join(project, preview, no_audio, ffmpeg)

    monkeypatch.setattr(pipeline, "join_scenes", join)

    def drawn(*args: str) -> list[str]:
        workers.drawn.clear()
        assert main(["render", str(root), "--preview", *args]) == 0
        return workers.drawn

    assert drawn("--only", "b") == ["a", "b"]   # b starts with objects of a; c, which starts with b's, is not asked for
    out = capsys.readouterr().out
    assert "hook pre_render a b\n" in out and "hook post_scene b\n" in out and "post_render" not in out
    assert drawn("--only", "d", "--only", "d") == ["d"]
    assert drawn("--only", "d") == []
    assert drawn("--only", "d", "--force") == ["d"]
    for scene_id in ("a", "b"):
        store_warnings(Project.load(root), True, scene_id, ["kept with its render"])
    capsys.readouterr()
    assert drawn("--only", "d", "--only", "a", "--json") == []
    document = json.loads(capsys.readouterr().out)
    assert [entry for entry in document["warnings"] if entry["scene"]] == [{"scene": "a", "message": "kept with its render"}]
    assert document["command"] == "render" and document["only"] == ["a", "d"]
    assert document["outputs"] == {"video": (root / "exports" / "film_preview_only_a-d.mp4").as_posix()}
    assert [(scene["id"], scene["status"]) for scene in document["scenes"]] == [("a", "reused"), ("d", "reused")]
    assert joined == [["b"], ["d"], ["d"], ["d"], ["a", "d"]]
    build = root / "build" / "preview"
    assert not any((build / name).exists() for name in ("only", "timings.json", "padded")) and not (root / "build" / "outputs.json").exists()


def test_a_file_the_project_shows_is_not_replaced(tmp_path: Path, workers: Workers) -> None:  # noqa: F811
    clip = "exports/film_preview_only_a.mp4"
    project = _project(tmp_path, [_scene("a"), _scene("b", params={"title": "B", "subtitle": clip})], metadata={"comment": clip})
    write_files(tmp_path, {clip: "shown"})
    with pytest.raises(VidgenError, match="is a file this project uses; give output: another name"):
        only.render_only(project, True, ["a"])
    assert workers.drawn == []


# ----- the project the join sees --------------------------------------------------------------------------


def test_transitions_from_scenes_left_out_become_cuts(tmp_path: Path) -> None:
    scenes = [_scene("a"), _scene("b", transition="push"), _scene("c"), _scene("d"), _scene("e")]
    project = _project(tmp_path, scenes, transition="crossfade", render={"crf": 25, "max_mb": 5}, chapters={"metadata": True})
    config = only.excerpt_project(project, ["b", "c", "e"]).config
    assert [pipeline.transitions.effective(config, i).type for i in range(3)] == ["cut", "crossfade", "cut"]
    assert (config.render.crf, config.render.max_mb, config.chapters.metadata) == (25, None, False)
    assert project.config.scenes[1].transition.type == "push" and project.config.render.max_mb == 5


def test_a_variant_keeps_its_audio_folder(tmp_path: Path) -> None:
    root = _write(tmp_path, [_scene("a", beats=[{"id": "a1", "text": "One."}]), _scene("b", beats=[{"id": "b1", "text": "Two."}])],
                  variants={"other": {"scenes": [_scene("a", beats=[{"id": "a1", "text": "Another."}]), _scene("b", beats=[{"id": "b1", "text": "Two."}])]}})
    project = Project.load(root, variant="other")
    assert only.excerpt_project(project, ["b"]).audio_dir == project.audio_dir == root / "audio" / "other"


def test_cues_play_over_the_scenes_shown(tmp_path: Path) -> None:
    cues = [{"source": "calm", "to": "b"}, {"source": "pulse", "from": "c", "to": "c"}, {"source": "lab", "from": "d", "volume": -3}]
    project = _project(tmp_path, [_scene(sid) for sid in "abcde"], music=cues)
    shown = only.excerpt_project(project, ["b", "d", "e"]).config.music_cues
    assert [(cue.source, cue.from_, cue.to, cue.volume) for cue in shown] == [("calm", None, "b", 0.0), ("lab", "d", None, -3.0)]


def test_music_composed_for_the_film_is_left_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(only, "fallback_bed", lambda cue: None)   # as with the music extra
    project = _project(tmp_path, [_scene(sid) for sid in "abc"], music=[{"compose": "calm", "to": "b"}, {"compose": {"mood": "calm", "bars": 8}, "from": "c"}])
    with caplog.at_level(logging.WARNING):
        excerpt = only.excerpt_project(project, ["b", "c"])
    assert [cue.compose.bars for cue in excerpt.config.music_cues] == [8] and excerpt.config.audio.normalize is True
    assert caplog.messages == ["music: composed for the whole film, left out of this excerpt"]
    caplog.clear()
    assert len(only.excerpt_project(project, ["a", "b"]).config.music_cues) == 1 and not caplog.messages   # all of its scenes are shown
    monkeypatch.setattr(only, "fallback_bed", lambda cue: "calm")
    assert isinstance(only.excerpt_project(project, ["b"]).config.music_cues[0], MusicCue)


def test_each_scene_has_the_theme_it_has_in_the_film(tmp_path: Path) -> None:
    scenes = [_scene("a", music="calm"), _scene("b", music={"theme": "pulse", "variation": {"start": 4}}), _scene("c", music={"volume": -6}), _scene("d"),
              _scene("e", music={"theme": False}), _scene("f")]
    project = _project(tmp_path, scenes)

    def themes(ids: str) -> list[Any]:
        return [music if isinstance(music, bool) else music.model_dump(exclude_unset=True) for music in
                (spec.music for spec in only.excerpt_project(project, list(ids)).config.scenes)]

    pulse = {"theme": "pulse", "variation": {"start": 4}}
    assert themes("ac") == [{"theme": "calm"}, {**pulse, "volume": -6}]
    assert themes("cd") == [{**pulse, "volume": -6}, True]   # it plays on
    assert themes("df") == [pulse, {"theme": False}]


@pytest.mark.parametrize(("audio", "music", "ids", "normalized"), [
    ({}, "calm", ["voiced"], True), ({}, None, ["voiced"], False), ({"normalize": True}, None, ["voiced"], True),
    ({"normalize": False}, "calm", ["voiced"], False), ({}, "calm", ["silent"], False),
])
def test_the_film_decides_about_the_loudness(tmp_path: Path, audio: dict[str, Any], music: str | None, ids: list[str], normalized: bool) -> None:
    scenes = [_scene("voiced"), {"id": "silent", "type": "title", "params": {"title": "x"}, "duration": 1}]
    project = _project(tmp_path, scenes, audio=audio, **({"music": music} if music else {}))
    assert only.excerpt_project(project, ids).config.audio.normalize is normalized


# ----- the join -------------------------------------------------------------------------------------------


def test_the_join_gets_the_overlays_beside_a_push_and_no_frames_of_the_next_scene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    scenes = [_scene("a"), _scene("b", transition="push"), _scene("c"), _scene("d", transition={"type": "crossfade", "duration": 0.5})]
    project = _project(tmp_path, scenes, overlays=[{"type": "progress_bar"}])
    drawn = {"ids": ["progress_bar"], "timed": True, "start": 7.0}
    for sid in "abcd":
        timings = {"duration": 3.0, "beats": [{"id": f"{sid}1", "start": 0.0, "end": 2.0, "text": "x"}], "render": {"overlays": drawn}}
        pipeline.write_json(pipeline.scene_timings_path(project, True, sid), timings)
        video = pipeline.scene_video_path(project, True, sid)
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"video")
    clip = pipeline.scene_overlay_path(project, True, "b")
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_bytes(b"clip")
    joined: dict[str, Any] = {}
    copied: list[tuple[str, int]] = []
    monkeypatch.setattr(pipeline.ff, "probe", lambda path: SimpleNamespace(duration=3.0))
    monkeypatch.setattr(pipeline.ff, "pad_audio", lambda *_args: None)
    monkeypatch.setattr(pipeline.ff, "copy_first_frames", lambda ffmpeg, src, dst, frames: copied.append((dst.name, frames)))
    monkeypatch.setattr(pipeline.ff, "join", lambda ffmpeg, videos, audios, output, work, **options: joined.update(options, output=output, work=work))
    with extensions.project_session(project):
        excerpt = Excerpt(tmp_path / "exports" / "x.mp4", tmp_path / "work", only._tails(project, True, ["b", "c"]))
        assert excerpt.tails == {"c": 5}   # b goes on into c
        _, timings = pipeline.join_scenes(only.excerpt_project(project, ["b", "c"]), True, True, "ffmpeg", excerpt)
    assert joined["overlays"] == [(clip, 0)] and joined["crossfades"] is None
    assert copied == [("c.mp4", 25)] and joined["frames"] == [30, 25] and joined["crf"] == int(pipeline.ff.VIDEO_CRF)
    assert (joined["output"], joined["work"]) == (excerpt.output, excerpt.work_dir)
    assert [(scene["start"], scene["duration"]) for scene in timings["scenes"]] == [(0.0, 3.0), (3.0, 2.5)]
    assert not caplog.messages   # the overlays keep the film's times on purpose


# ----- a rendered film ------------------------------------------------------------------------------------


def _pictures(path: Path) -> np.ndarray:
    with av.open(str(path)) as container:
        assert len(container.streams.audio) == 1
        return np.stack([frame.to_ndarray(format="gray") for frame in container.decode(video=0)])


@pytest.mark.render
@pytest.mark.slow
def test_a_film_stays_as_it_is_and_reuses_what_was_drawn(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    scenes = [_scene("a"), _scene("b", transition="push"), _scene("c", transition={"type": "crossfade", "duration": 0.5})]
    more = {"music": "calm", "overlays": [{"type": "captions"}]}
    root = _write(tmp_path / "proj", scenes, **more)

    def render(*args: str) -> dict[str, Any]:
        capsys.readouterr()
        assert main(["render", str(root), "--preview", "--json", *args]) == 0
        return json.loads(capsys.readouterr().out)

    def rendered(document: dict[str, Any]) -> list[str]:
        return [scene["id"] for scene in document["scenes"] if scene["status"] == "rendered"]

    render("--jobs", "3")
    build = root / "build" / "preview"
    kept = [root / "output" / "film_preview.mp4", root / "output" / "film_preview.srt", build / "timings.json", root / "build" / "outputs.json"]
    before = [path.read_bytes() for path in kept]
    scenes[1]["params"]["title"] = scenes[2]["params"]["title"] = "New"
    _write(root, scenes, **more)
    alone = render("--only", "b")
    assert rendered(alone) == ["b"] and rendered(render("--only", "b")) == []
    pictures = _pictures(Path(alone["outputs"]["video"]))
    assert len(pictures) == round(alone["duration"] * FPS)
    captions = pictures[:, H * 3 // 4:].reshape(len(pictures), -1).max(axis=1)
    assert captions.min() > 150   # from the first frame, which the push has without them, to the last
    assert [path.read_bytes() for path in kept] == before
    assert rendered(render()) == ["c"]
    both = render("--only", "b", "--only", "c")
    assert rendered(both) == [] and both["scenes"][1]["start"] == pytest.approx(both["scenes"][0]["duration"] - 0.5)
    assert len(_pictures(Path(both["outputs"]["video"]))) == round(both["duration"] * FPS)
