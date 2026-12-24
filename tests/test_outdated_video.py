"""The warning for a joined video whose scenes changed since the join (Step 541): hand-written
``timings.json`` files stand for the renders, nothing is rendered."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from test_json_output import run_json
from test_web_extension_cache import film_project

from vidgen import export, extensions
from vidgen import motion_check as mc
from vidgen.errors import VidgenError
from vidgen.project import CONFINE_ENV, Project
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.pipeline import _video_record, joined_video, outdated_video_note
from vidgen.render.worker import scene_timings_path, scene_video_path
from vidgen.videogen.inputs import film_sound


def config(texts: dict[str, str], **overrides: Any) -> dict[str, Any]:
    scenes = [{"id": sid, "type": "text_card", "params": {"text": text}, "duration": 1} for sid, text in texts.items()]
    return {"title": "T", "output": "out", "transition": "cut", "variants": {"pt": {"language": "pt"}}, "scenes": scenes, **overrides}


def joined_timings(project: Project, preview: bool = False) -> dict[str, Any]:
    """The combined timings of a join of ``project``'s scenes, each 1 s long and up to date."""
    with extensions.project_session(project):
        scenes = [{"id": s.id, "start": float(i), "duration": 1.0, "beats": [], "fingerprint": scene_fingerprint(project, s.id)}
                  for i, s in enumerate(project.config.scenes)]
    return {"preview": preview, "duration": float(len(scenes)), "intermediate": project.config.render.intermediate, "scenes": scenes}


def write_recorded_join(project: Project, film: str, preview: bool = False) -> Path:
    """:func:`write_join` with the text ``film`` as the video, recorded in the timings; returns the video."""
    write_join(project, preview)
    video = project.output_path(preview)
    video.write_text(film, encoding="utf-8")
    timings = {**joined_timings(project, preview), "video": _video_record(project, video)}
    (project.render_dir(preview) / "timings.json").write_text(json.dumps(timings), encoding="utf-8")
    return video


def write_join(project: Project, preview: bool = False) -> None:
    """The files a finished ``vidgen render`` leaves, as far as reading the joined video needs."""
    for path, text in ((project.output_path(preview), "video"), (project.render_dir(preview) / "timings.json", json.dumps(joined_timings(project, preview)))):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def edit(root: Path, data: dict[str, Any]) -> Project:
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    return Project.load(root)


ABC = {"a": "A", "b": "B", "c": "C"}
FADER = """from vidgen.api import NarratedScene, scene


@scene("fader")
class Fader(NarratedScene):
    @classmethod
    def outro_seconds(cls, params):
        return float(params["fade"])
"""


def test_the_note_names_what_changed_since_the_join(make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(config(ABC))
    monkeypatch.chdir(root)
    timings = joined_timings(Project.load(root))
    assert outdated_video_note(Project.load(root), timings) is None
    assert outdated_video_note(edit(root, config(ABC, music="calm", title="Other")), timings) is None   # only the join uses them

    edited = edit(root, config({**ABC, "b": "New"}))
    assert outdated_video_note(edited, timings) == (
        "out.mp4 is out of date: scene(s) b changed since it was joined (their inputs or vidgen itself); run vidgen render")
    variant = Project.load(root, variant="pt")
    assert str(outdated_video_note(variant, {**timings, "preview": True})).endswith("run vidgen render --preview --variant pt")
    elsewhere = Project.load(root, output_dir=root / "my films")
    assert str(outdated_video_note(elsewhere, timings)).endswith(f"run vidgen render --output-dir '{root / 'my films'}'")
    monkeypatch.chdir(root.parent)   # the command names the project from there
    assert str(outdated_video_note(edited, timings)).endswith(f"run vidgen render {root.name}")
    monkeypatch.chdir(root)
    draft = Project.load(root, draft=True)
    assert str(outdated_video_note(draft, {**timings, "preview": True})).endswith("run vidgen render --draft")

    moved = edit(root, config({"b": "B", "a": "A", "c": "C"}))
    assert outdated_video_note(moved, timings) == "out.mp4 is out of date: the scenes' order changed since it was joined; run vidgen render"
    replaced = edit(root, config({"a": "A", "d": "D", "c": "C"}))
    assert outdated_video_note(replaced, timings) == (
        "out.mp4 is out of date: scene(s) d added, scene(s) b removed since it was joined; run vidgen render")
    many = edit(root, config({**ABC, **{f"n{i}": "x" for i in range(9)}}))
    assert "scene(s) n0, n1, n2, n3, n4, n5, n6, n7 and 1 more added" in str(outdated_video_note(many, timings))

    del timings["scenes"][1]["fingerprint"]   # joined by a vidgen that recorded none
    monkeypatch.setattr(extensions, "project_session", lambda *_: pytest.fail("a session was opened"))
    assert outdated_video_note(edited, timings) is None


def test_no_note_after_a_join_with_other_frames_clips(make_project: Callable[..., Path]) -> None:
    root = make_project(config(ABC))
    compact = Project.load(root)
    compact.config.render.intermediate = "compact"   # vidgen render --intermediate compact
    timings = joined_timings(compact)
    project = Project.load(root)
    assert outdated_video_note(project, timings) is None
    assert project.config.render.intermediate == "lossless"   # the caller's config is left alone
    assert outdated_video_note(project, {**timings, "intermediate": "lossless"}) is not None


def test_no_note_for_an_extension_type_built_on_web(make_project: Callable[..., Path]) -> None:
    project = film_project(make_project)
    timings = joined_timings(project)
    assert scene_fingerprint(project, "a_cut") != timings["scenes"][0]["fingerprint"]   # its type is unknown outside a session
    assert outdated_video_note(project, timings) is None


def test_no_note_when_the_scenes_cannot_be_compared(make_project: Callable[..., Path]) -> None:
    root = make_project(config(ABC))
    timings = joined_timings(Project.load(root))
    (root / "extensions").mkdir()
    (root / "extensions" / "broken.py").write_text("import no_such_module\n", encoding="utf-8")
    assert outdated_video_note(Project.load(root), timings) is None

    (root / "extensions" / "broken.py").write_text(FADER, encoding="utf-8")
    faders = [{"id": sid, "type": "fader", "params": {}, "duration": 1} for sid in ABC]   # no `fade`: its code raises KeyError
    assert outdated_video_note(edit(root, config(ABC, scenes=faders, transition="crossfade")), timings) is None


def test_the_commands_warn_and_go_on(
    make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_project(config(ABC))
    write_join(Project.load(root))
    monkeypatch.setattr(export.ff, "probe", lambda _path: SimpleNamespace(duration=3.0))
    monkeypatch.setattr(mc, "probe", lambda _path: (160, 90, 10.0))

    def export_gif(project: Project, preview: bool, **_: Any) -> export.ExportResult:
        video, _timings = export.source_video(project, preview)
        return export.ExportResult("gif", root / "x.gif", video, None, 0.0, 3.0, 160, 90, 10.0, 1, "palette")

    monkeypatch.setattr(export, "export_gif", export_gif)
    code, doc, _ = run_json(["export", "gif", str(root), "--json"], capsys)
    assert code == 0 and doc["warnings"] == []
    assert mc.project_source(Project.load(root), False).notes == []

    edited = edit(root, config({**ABC, "b": "New"}))
    # a storyboard rendered the edited scene again; the joined video still shows the old one
    newer = edited.render_dir(False) / "timings" / "b.json"
    newer.parent.mkdir(parents=True)
    with extensions.project_session(edited):
        newer.write_text(json.dumps({"render": {"fingerprint": scene_fingerprint(edited, "b")}}), encoding="utf-8")
    code, doc, _ = run_json(["export", "gif", str(root), "--json"], capsys)
    assert code == 0 and ["out.mp4 is out of date: scene(s) b changed" in w["message"] for w in doc["warnings"]] == [True]
    assert ["out.mp4 is out of date: scene(s) b changed" in n for n in mc.project_source(edited, False).notes] == [True]


def read_timings(project: Project, preview: bool = False) -> dict[str, Any]:
    return json.loads((project.render_dir(preview) / "timings.json").read_text(encoding="utf-8"))


def test_the_last_joined_video_is_used_wherever_it_is(make_project: Callable[..., Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(config(ABC))
    monkeypatch.chdir(root)
    project = Project.load(root)
    old = write_recorded_join(project, "old film")
    assert read_timings(project)["video"] == {"path": "output/out.mp4", "bytes": 8}
    assert joined_video(project, False, read_timings(project)) == (old, None)
    old.write_text("remuxed by hand", encoding="utf-8")   # the same path: used, with a warning
    video, note = joined_video(project, False, read_timings(project))
    assert video == old and note == f"{old} changed since vidgen joined it: the scene times may not fit it"

    delivered = Project.load(root, output_dir=tmp_path / "deliver")
    new = write_recorded_join(delivered, "the new film")
    timings = read_timings(project)
    assert Path(timings["video"]["path"]).is_absolute()
    assert joined_video(delivered, False, timings) == (new, None)
    assert joined_video(project, False, timings) == (new.resolve(), f"using {new.resolve()}, the video that was joined last, not {old}")
    renamed = edit(root, config(ABC, output="renamed"))   # not at this path either
    assert joined_video(renamed, False, timings)[0] == new.resolve()
    edit(root, config(ABC))
    with monkeypatch.context() as m:
        m.setenv(CONFINE_ENV, str(root))
        with pytest.raises(VidgenError, match="outside the allowed folder"):
            joined_video(project, False, timings)

    other = Project.load(root, output_dir=root / "output")   # the old film, asked for by its folder
    with pytest.raises(VidgenError) as refused:
        joined_video(other, False, timings)
    assert str(refused.value) == (f"{other.output_path(False)} is not the video that was joined last, {new.resolve()}; "
                                  f"run vidgen render --output-dir {root / 'output'}")
    empty = Project.load(root, output_dir=tmp_path / "empty")
    with pytest.raises(VidgenError) as missing:
        joined_video(empty, False, timings)
    assert str(missing.value).startswith(f"{empty.output_path(False)} does not exist; the video that was joined last is {new.resolve()}; run ")
    for damaged in (None, "out.mp4", {}, {"path": str(new)}, {"path": None, "bytes": 12}):   # as without a record
        assert joined_video(project, False, {**timings, "video": damaged}) == (old, None)
    new.write_text("cut", encoding="utf-8")
    with pytest.raises(VidgenError, match=r"\(changed since\); run vidgen render$"):
        joined_video(project, False, timings)
    new.unlink()
    with pytest.raises(VidgenError, match=r"\(no longer there\); run vidgen render$"):
        joined_video(project, False, timings)
    old.write_text("the new film", encoding="utf-8")   # moved here
    assert joined_video(project, False, timings) == (old, None) == joined_video(other, False, timings)


def test_each_quality_and_variant_has_its_own_record(make_project: Callable[..., Path], tmp_path: Path) -> None:
    root = make_project(config(ABC))
    deliver = tmp_path / "deliver"
    final = write_recorded_join(Project.load(root), "final")
    for options, preview in (({}, True), ({"draft": True}, True), ({"variant": "pt"}, False)):
        film = write_recorded_join(Project.load(root, output_dir=deliver, **options), "another film", preview)
        project = Project.load(root, **options)
        assert joined_video(project, preview, read_timings(project, preview))[0] == film.resolve()
    assert joined_video(Project.load(root), False, read_timings(Project.load(root))) == (final, None)


def test_every_reader_takes_the_last_joined_video(
    make_project: Callable[..., Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    root = make_project(config(ABC))
    project = Project.load(root)
    write_recorded_join(project, "old film")
    new = write_recorded_join(Project.load(root, output_dir=tmp_path / "deliver"), "the new film").resolve()
    monkeypatch.setattr(export.ff, "probe", lambda _path: SimpleNamespace(duration=3.0))
    monkeypatch.setattr(mc, "probe", lambda _path: (160, 90, 10.0))
    assert export.source_video(project, False)[0] == new
    assert [r.getMessage() for r in caplog.records] == [f"using {new}, the video that was joined last, not {project.output_path(False)}"]
    watched = mc.project_source(project, False)
    assert watched.label == str(new) and [s.id for s in watched.scenes] == ["a", "b", "c"] and watched.notes == [caplog.records[0].getMessage()]
    shot = SimpleNamespace(id="s", beat=SimpleNamespace(id="b1"), offset=0.5)
    timings_file = project.render_dir(False) / "timings.json"
    timings = json.loads(timings_file.read_text(encoding="utf-8"))
    timings["scenes"][0]["beats"] = [{"id": "b1", "start": 1.0}]
    timings_file.write_text(json.dumps(timings), encoding="utf-8")
    assert film_sound(project, shot) == (new, 1.5, caplog.records[0].getMessage())

    new.unlink()
    for read in (export.source_video, mc.project_source, lambda p, q: mc.project_source(p, q, "video"), lambda p, _q: film_sound(p, shot)):
        with pytest.raises(VidgenError, match="is not the video that was joined last"):
            read(project, False)
    clip = scene_video_path(project, False, "a")
    clip.parent.mkdir(parents=True, exist_ok=True)
    clip.write_text("clip", encoding="utf-8")
    clip_timings = scene_timings_path(project, False, "a")
    clip_timings.parent.mkdir(parents=True, exist_ok=True)
    clip_timings.write_text(json.dumps({"duration": 1.0}), encoding="utf-8")
    clips = mc.project_source(project, False)   # auto: the scene clips instead, with the reason
    assert clips.clips and "is not the video that was joined last" in clips.notes[0]
