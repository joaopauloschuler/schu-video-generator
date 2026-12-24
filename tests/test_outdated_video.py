"""The warning for a joined video whose scenes changed since the join (Step 541): hand-written
``timings.json`` files stand for the renders, nothing is rendered."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from test_json_output import run_json
from test_web_extension_cache import film_project

from vidgen import cli, export, extensions
from vidgen import motion_check as mc
from vidgen.errors import VidgenError
from vidgen.project import CONFINE_ENV, Project
from vidgen.render import pipeline
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.pipeline import OUTPUTS_FILE, _record_join, _update_video_record, _video_record, joined_video, last_join, outdated_video_note
from vidgen.render.worker import scene_timings_path, scene_video_path
from vidgen.publish import write_publish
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


# ----- several configs in one folder -------------------------------------------------------------

SHOT = SimpleNamespace(id="s", beat=SimpleNamespace(id="b1"), offset=0.5)


@pytest.fixture
def two_configs(make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with ``film.yaml`` (3 scenes) and ``teaser.yaml`` (its scene ``a``, with another text); the current folder."""
    root = make_project(config(ABC, output="film"), name="film.yaml")
    make_project(config({"a": "Soon"}, output="teaser"), name="teaser.yaml")
    monkeypatch.chdir(root)
    monkeypatch.setattr(export.ff, "probe", lambda path: SimpleNamespace(duration=1.0 if "teaser" in Path(path).name else 3.0))
    monkeypatch.setattr(mc, "probe", lambda _path: (160, 90, 10.0))
    return root


def join(project: Project, content: str) -> Path:
    """What a join of ``project`` leaves, with the text ``content`` as the video; beat ``b1`` starts at 1 s."""
    video = project.output_path()
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_text(content, encoding="utf-8")
    timings = joined_timings(project)
    timings["scenes"][0]["beats"] = [{"id": "b1", "start": 1.0, "end": 2.0, "source": "audio", "text": "x"}]
    _record_join(project, False, video, timings)
    return video


def refusals(project: Project) -> list[str]:
    """What each reader of the joined video says when it refuses."""
    texts = []
    for read in (lambda: export.source_video(project, False), lambda: mc.project_source(project, False, "video"), lambda: film_sound(project, SHOT)):
        with pytest.raises(VidgenError) as refused:
            read()
        texts.append(str(refused.value))
    [check] = [check for check in write_publish(project).checks if check.name == "video"]
    assert check.status == "error"
    return [*texts, check.message]


def test_every_reader_takes_its_own_configs_video(two_configs: Path, caplog: pytest.LogCaptureFixture) -> None:
    film, teaser = Project.load("film.yaml"), Project.load("teaser.yaml")
    films = {film.config_file.name: join(film, "the film"), teaser.config_file.name: join(teaser, "a teaser")}
    for project in (film, teaser):
        video, scene_ids = films[project.config_file.name], [scene.id for scene in project.config.scenes]
        source, timings = export.source_video(project, False)
        assert source == video and [scene["id"] for scene in timings["scenes"]] == scene_ids
        watched = mc.project_source(project, False)
        assert watched.label == str(video) and [scene.id for scene in watched.scenes] == scene_ids and watched.notes == []
        assert film_sound(project, SHOT) == (video, 1.5, None)
        [check] = [check for check in write_publish(project).checks if check.name == "video"]
        assert check.status == "ok" and check.message.startswith(video.name)
    assert caplog.records == []

    join(film, "the film, longer")   # joined again: one record each, the latest
    assert export.source_video(film, False)[0] == films["film.yaml"] and export.source_video(teaser, False)[0] == films["teaser.yaml"]
    assert [path.name for path in (two_configs / "build/final/joined").iterdir()] == ["teaser.yaml.json"]


def test_motion_check_takes_a_config_file_of_any_name(two_configs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    film = join(Project.load("film.yaml"), "the film")
    join(Project.load("teaser.yaml"), "a teaser")
    watched: list[str] = []

    def run_check(source: mc.Source, *_: Any) -> Any:
        watched.append(source.label)
        raise VidgenError("stop")

    monkeypatch.setattr(mc, "run_check", run_check)
    assert cli.main(["motion", "check", "film.yaml"]) == 1 and watched == [str(film)]


def test_only_the_other_configs_video_is_refused(two_configs: Path) -> None:
    teaser = Project.load("teaser.yaml")
    join(teaser, "a teaser")
    film = Project.load("film.yaml")
    for text in refusals(film):
        assert "was made from teaser.yaml" in text and text.endswith("run vidgen render film.yaml")
    assert refusals(film)[2].startswith("shot s: audio: mix: ")

    clip, record = scene_video_path(film, False, "a"), scene_timings_path(film, False, "a")
    for path in (clip, record):
        path.parent.mkdir(parents=True, exist_ok=True)
    clip.write_text("the teaser's scene a", encoding="utf-8")
    record.write_text(json.dumps({"duration": 1.0, "render": {"config": "teaser.yaml", "fingerprint": "of the teaser"}}), encoding="utf-8")
    with pytest.raises(VidgenError, match="was made from teaser.yaml"):
        mc.project_source(film, False)
    with extensions.project_session(film):
        shared = scene_fingerprint(film, "a")   # the same scene in both: its clip is the film's too
    record.write_text(json.dumps({"duration": 1.0, "render": {"config": "teaser.yaml", "fingerprint": shared}}), encoding="utf-8")
    clips = mc.project_source(film, False)
    assert clips.clips and [scene.id for scene in clips.scenes] == ["a"] and "was made from teaser.yaml" in clips.notes[0]


def forget_config(project: Project) -> None:
    """Take the config out of the last join's timings, as an older vidgen wrote them."""
    path = project.render_dir(False) / "timings.json"
    timings = json.loads(path.read_text(encoding="utf-8"))
    del timings["config"]
    path.write_text(json.dumps(timings), encoding="utf-8")


def test_timings_of_an_older_vidgen_are_told_apart_by_outputs_json(two_configs: Path) -> None:
    film, teaser = Project.load("film.yaml"), Project.load("teaser.yaml")

    join(teaser, "a teaser")
    forget_config(film)
    assert all("was made from teaser.yaml" in text for text in refusals(film))
    video = join(film, "the film")   # sets the teaser's older timings aside
    assert export.source_video(teaser, False)[0] == teaser.output_path()
    forget_config(film)
    join(teaser, "a teaser")
    assert export.source_video(film, False)[0] == video
    (two_configs / "build" / OUTPUTS_FILE).unlink()   # as `vidgen remote` leaves a folder: the timings name the config
    forget_config(film)
    join(film, "the film")   # nothing tells whose the last timings were: they are not kept
    assert all("was made from film.yaml" in text for text in refusals(teaser))


def test_a_replaced_video_is_refused(two_configs: Path, tmp_path: Path) -> None:
    film = Project.load("film.yaml", output_dir=tmp_path / "deliver")
    join(film, "the film")
    data = yaml.safe_load((two_configs / "teaser.yaml").read_text(encoding="utf-8"))
    (two_configs / "teaser.yaml").write_text(yaml.safe_dump({**data, "output": "film"}), encoding="utf-8")
    join(Project.load("teaser.yaml", output_dir=tmp_path / "deliver"), "a teaser")
    assert all("was made from teaser.yaml" in text for text in refusals(film))
    (two_configs / "third.yaml").write_text(yaml.safe_dump({**data, "output": "third"}), encoding="utf-8")
    join(Project.load("third.yaml"), "a third")   # the last timings are of another path now
    assert all("was made from third.yaml" in text for text in refusals(film))


def test_each_config_in_its_own_output_dir(two_configs: Path, tmp_path: Path) -> None:
    video = join(Project.load("film.yaml", output_dir=tmp_path / "films"), "the film")
    join(Project.load("teaser.yaml", output_dir=tmp_path / "teasers"), "a teaser")
    assert export.source_video(Project.load("film.yaml"), False)[0] == video.resolve()


def test_a_renamed_config_keeps_its_video(two_configs: Path) -> None:
    video = join(Project.load("film.yaml"), "the film")
    (two_configs / "film.yaml").rename(two_configs / "movie.yaml")
    assert export.source_video(Project.load("movie.yaml"), False)[0] == video


def test_a_deleted_configs_video_does_not_replace_ones_own(two_configs: Path) -> None:
    film = Project.load("film.yaml")
    video = join(film, "the film")
    join(Project.load("teaser.yaml"), "a teaser")
    (two_configs / "teaser.yaml").unlink()
    assert export.source_video(film, False)[0] == video


def test_a_deleted_configs_video_is_refused_when_ones_own_is_known(two_configs: Path, tmp_path: Path) -> None:
    film = Project.load("film.yaml")
    video = join(film, "the film")
    teaser = Project.load("teaser.yaml")
    join(teaser, "a teaser")
    (film.render_dir(False) / "joined" / "film.yaml.json").unlink()   # as an older vidgen left them
    forget_config(teaser)
    (two_configs / "teaser.yaml").rename(two_configs / "promo.yaml")
    assert video.is_file() and all("was made from teaser.yaml" in text for text in refusals(film))
    assert export.source_video(Project.load("promo.yaml"), False)[0] == teaser.output_path()

    film = Project.load("film.yaml", output_dir=tmp_path / "deliver")
    join(film, "the film")
    data = yaml.safe_load((two_configs / "promo.yaml").read_text(encoding="utf-8"))
    (two_configs / "promo.yaml").write_text(yaml.safe_dump({**data, "output": "film"}), encoding="utf-8")
    join(Project.load("promo.yaml", output_dir=tmp_path / "deliver"), "a teaser")   # replaces the film
    (two_configs / "promo.yaml").unlink()
    assert all("was made from promo.yaml" in text for text in refusals(film))


def test_a_join_stopped_while_it_records_mixes_no_configs(two_configs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    film, teaser = Project.load("film.yaml"), Project.load("teaser.yaml")
    video = join(film, "the film")
    write = pipeline.write_json

    def stop(path: Path, data: Any) -> None:
        if path.name == "timings.json":
            raise KeyboardInterrupt
        write(path, data)

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(pipeline, "write_json", stop)
        join(teaser, "a teaser")
    assert last_join(teaser, False) is None and export.source_video(film, False)[0] == video
    join(teaser, "a teaser")
    assert export.source_video(film, False)[0] == video and export.source_video(teaser, False)[0] == teaser.output_path()


def test_a_locked_record_is_tried_again(two_configs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    film = Project.load("film.yaml")
    video = join(film, "the film")
    replace, refused = os.replace, []

    def locked_once(source: Path, target: Path) -> None:
        if Path(target).name == "film.yaml.json" and not refused:   # a virus scanner on Windows
            refused.append(target)
            raise PermissionError("locked")
        replace(source, target)

    monkeypatch.setattr(os, "replace", locked_once)
    join(Project.load("teaser.yaml"), "a teaser")
    assert refused and export.source_video(film, False)[0] == video


def test_a_film_not_rendered_yet_names_its_own_command(two_configs: Path) -> None:
    for text in refusals(Project.load("film.yaml")):
        assert "vidgen render film.yaml" in text


def test_the_size_after_post_render_is_kept_when_set_aside(two_configs: Path) -> None:
    film = Project.load("film.yaml")
    video = join(film, "the film")
    video.write_text("the film with a logo", encoding="utf-8")
    timings_file = film.render_dir(False) / "timings.json"
    _update_video_record(film, video, timings_file, json.loads(timings_file.read_text(encoding="utf-8")))
    join(Project.load("teaser.yaml"), "a teaser")
    found = last_join(film, False)
    assert found is not None and joined_video(film, False, found[1]) == (video, None)


@pytest.mark.parametrize("damaged", ["{", "[]"])
def test_damaged_timings_are_refused_and_replaced_by_the_next_join(two_configs: Path, damaged: str) -> None:
    film = Project.load("film.yaml")
    assert last_join(film, False) is None
    join(film, "the film")
    timings_file = film.render_dir(False) / "timings.json"
    timings_file.write_text(damaged, encoding="utf-8")
    assert all(f"{timings_file}, the record of the joined video, is damaged; run vidgen render film.yaml" in text for text in refusals(film))
    video = join(film, "the film")
    assert export.source_video(film, False)[0] == video
