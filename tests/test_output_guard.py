"""No command replaces a file the config names (vidgen.output_guard); nothing is rendered."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import write_files
from PIL import Image

from vidgen import delivery
from vidgen.animatic import make_animatic
from vidgen.audio_only import render_audio
from vidgen.cli import main, project_problems, validate_all
from vidgen.config import ThumbnailConfig
from vidgen.errors import VidgenError
from vidgen.output_guard import (
    audio_outputs,
    named_files,
    overwrite_problems,
    possible_outputs,
    refuse_overwriting_sources,
    refuse_replacing_used_file,
    video_outputs,
)
from vidgen.project import Project
from vidgen.render import pipeline
from vidgen.render.pipeline import render_project
from vidgen.thumbnail import make_thumbnail

SOURCE = b"the only copy"
USED = "is a file this project uses; rendering would overwrite it"
MakeProject = Callable[..., Path]


def clip(path: str) -> dict[str, Any]:
    return {"id": "clip", "type": "video_clip", "params": {"path": path}, "duration": 1}


def config(*scenes: dict[str, Any], **settings: Any) -> dict[str, Any]:
    return {"title": "T", "output": "interview", "output_dir": ".", "scenes": [*scenes, {"id": "end", "type": "text_card", "params": {"text": "x"}, "duration": 1}], **settings}


def project_with(make_project: MakeProject, data: dict[str, Any], *files: str, variant: str | None = None, **load: Any) -> Project:
    """The project of ``data`` with ``files`` (paths) holding :data:`SOURCE`."""
    root = make_project(data)
    for rel in files:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(SOURCE)
    return Project.load(root, variant, **load)


def found(project: Project) -> list[str]:
    """The locations of the named files a render of ``project`` could overwrite."""
    return [problem.location for problem in overwrite_problems(project, possible_outputs(project))]


# ----- the commands refuse, before any work ------------------------------------------------------


@pytest.mark.parametrize("options", [{}, {"force": True}, {"scenes": ["end"]}])
def test_render_refuses_to_replace_a_named_recording(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch, options: dict[str, Any]) -> None:
    project = project_with(make_project, config(clip("interview.mp4")), "interview.mp4")
    monkeypatch.setattr(pipeline, "_render_scenes", lambda *a, **k: pytest.fail("a scene was rendered"))
    with pytest.raises(VidgenError) as error:
        render_project(project, **options)
    assert str(error.value) == f"scenes[0].params.path: interview.mp4 {USED}: change output: or output_dir:"
    assert (project.root / "interview.mp4").read_bytes() == SOURCE
    assert not project.render_dir(False).exists()


def test_output_dir_option_and_draft_are_checked_too(make_project: MakeProject, capsys: pytest.CaptureFixture[str]) -> None:
    project = project_with(make_project, config(clip("clips/interview_draft.mp4"), output_dir="output"), "clips/interview_draft.mp4")
    clips = project.root / "clips"
    assert main(["render", str(project.root), "--draft", "--output-dir", str(clips)]) == 1
    assert f"clips/interview_draft.mp4 {USED}: change output: or --output-dir" in capsys.readouterr().err
    assert (clips / "interview_draft.mp4").read_bytes() == SOURCE


def test_audio_only_render_refuses_the_music_it_plays(make_project: MakeProject) -> None:
    settings = {"music": {"source": "interview.wav"}, "audio_only": True}
    project = project_with(make_project, config(**settings), "interview.wav")
    with pytest.raises(VidgenError, match=f"interview.wav {USED}"):
        render_audio(project)
    assert (project.root / "interview.wav").read_bytes() == SOURCE
    assert found(project) == ["music.source"]
    # a video render writes no .wav, so the same music is fine there
    assert found(project_with(make_project, config(music=settings["music"]), "interview.wav")) == []


def test_the_cover_of_an_audio_file_is_a_named_file(make_project: MakeProject) -> None:
    settings = {"audio_only": True, "audio_output": {"format": "mp3", "cover": "interview.mp3"}}
    project = project_with(make_project, config(**settings), "interview.mp3")
    with pytest.raises(VidgenError, match=f"audio_output.cover: interview.mp3 {USED}"):
        render_audio(project)
    assert (project.root / "interview.mp3").read_bytes() == SOURCE


def test_the_data_file_of_a_chart_is_a_named_file(make_project: MakeProject) -> None:
    pie = {"id": "shares", "type": "pie", "params": {"data": {"file": "assets/shares.csv", "labels": "a", "values": "b"}}, "duration": 1}
    root = make_project(config(pie))
    write_files(root, {"assets/shares.csv": "a,b\nx,1\n"})
    project = Project.load(root)
    csv = project.root / "assets" / "shares.csv"
    assert named_files(project) == {csv: "scenes[0].params.data.file"}
    with pytest.raises(VidgenError, match=r"scenes\[0\]\.params\.data\.file: assets/shares\.csv is a file this project uses"):
        refuse_replacing_used_file(project, csv)


def test_animatic_and_thumbnail_refuse(make_project: MakeProject) -> None:
    scenes = clip("interview_animatic.mp4"), {"id": "still", "type": "image", "params": {"path": "interview_thumbnail.jpg"}, "duration": 1}
    project = project_with(make_project, config(*scenes), "interview_animatic.mp4", "interview_thumbnail.jpg")
    with pytest.raises(VidgenError, match=f"interview_animatic.mp4 {USED}"):
        make_animatic(project)
    with pytest.raises(VidgenError, match=f"interview_thumbnail.jpg {USED}"):   # it would be removed: no jpeg: true
        make_thumbnail(project)
    assert {(project.root / name).read_bytes() for name in ("interview_animatic.mp4", "interview_thumbnail.jpg")} == {SOURCE}
    # a render writes neither: the project has no thumbnail:
    refuse_overwriting_sources(project, video_outputs(project, False))


# ----- the file an --output option names -----------------------------------------------------------


@pytest.fixture
def full_project(make_project: MakeProject) -> Project:
    """A project with an included file that includes another, a translation, a recording, a take, a clip in use and an old export."""
    variants = {"pt": {"translations": "translations/pt.yaml"}}
    root = make_project(config(clip("assets/demo.mp4"), include="shared/cast.yaml", variants=variants))
    files = {"shared/cast.yaml": "include: more.yaml\n", "shared/more.yaml": "voices: {}\n", "translations/pt.yaml": "language: pt-BR\n"}
    media = ("audio/pt/b1.mp3", "takes/s/1.mp4", "assets/generated_video/ab.mp4", "assets/generated/ab.png", "assets/demo.mp4", "exports/old.mp4",
             "assets/sheets/ana_front_ab.png", "assets/sheets/ana_front_ab.json", "assets/frames/ab.png", "assets/frames/ab.json", "assets/frames/mine.png")
    write_files(root, {**files, **dict.fromkeys(media, SOURCE.decode())})
    return Project.load(root)


@pytest.mark.parametrize(("name", "reason"), [
    ("video.yaml", "video.yaml is the project's config file"),
    ("shared/cast.yaml", "shared/cast.yaml is a file the config includes"),
    ("shared/more.yaml", "shared/more.yaml is a file the config includes"),
    ("translations/pt.yaml", "variants.pt.translations: translations/pt.yaml is a file this project uses"),
    ("audio/pt/b1.mp3", "audio/pt/b1.mp3 is in audio/, where the project keeps its narration"),
    ("takes/s/1.mp4", "takes/s/1.mp4 is in takes/, where the project keeps its generated clips"),
    ("assets/generated_video/ab.mp4", "assets/generated_video/ab.mp4 is in assets/generated_video/, where the project keeps its generated clips"),
    ("assets/generated/ab.png", "assets/generated/ab.png is in assets/generated/, where the project keeps its generated pictures"),
    ("assets/sheets/ana_front_ab.png", "assets/sheets/ana_front_ab.png is in assets/sheets/, where the project keeps its generated pictures"),
    ("assets/frames/ab.png", "assets/frames/ab.png is in assets/frames/, where the project keeps its generated pictures"),
    ("assets/demo.mp4", "scenes[0].params.path: assets/demo.mp4 is a file this project uses"),
])
def test_an_output_option_replaces_no_project_file(full_project: Project, name: str, reason: str) -> None:
    output = full_project.root / name
    before = output.read_bytes()
    with pytest.raises(VidgenError) as error:
        refuse_replacing_used_file(full_project, full_project.root / "free.png", output, option="--out")
    assert str(error.value) == f"{reason}; give --out another name"
    assert output.read_bytes() == before


@pytest.mark.parametrize("name", ["new.mp4", "audio/new.mp3", "exports/old.mp4", "assets/frames/mine.png"])
def test_an_output_option_may_name_a_new_file_or_an_old_export(full_project: Project, name: str) -> None:
    refuse_replacing_used_file(full_project, full_project.root / name)


def test_an_output_option_reaches_a_recording_through_a_link(full_project: Project) -> None:
    link = full_project.root / "voice"
    try:
        link.symlink_to(full_project.root / "audio", target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no links")
    with pytest.raises(VidgenError, match="where the project keeps its narration; give --output another name"):
        refuse_replacing_used_file(full_project, link / "pt" / "b1.mp3")


@pytest.mark.parametrize("variant", [None, "short"])
@pytest.mark.parametrize(("name", "command"), [
    ("output/interview.mp4", "render"), ("output/interview_preview.srt", "render"), ("output/interview_draft.mp4", "render"),
    ("output/interview_short.mp4", "render"), ("output/interview_animatic.mp4", "animatic"), ("output/interview_short_publish.txt", "publish"),
])
def test_an_output_option_replaces_no_output_of_the_config_or_a_variant(make_project: MakeProject, variant: str | None, name: str, command: str) -> None:
    variants = {"broken": {"scenes": "none"}, "short": {"title": "Short"}}
    project = project_with(make_project, config(output_dir="output", variants=variants), name, variant=variant)
    for folder in (None, project.root / "elsewhere"):   # --output-dir
        project.output_dir_override = folder
        with pytest.raises(VidgenError) as error:
            refuse_replacing_used_file(project, project.root / name)
        assert str(error.value) == f"{name} is a file vidgen {command} writes for this project; give --output another name"
    assert (project.root / name).read_bytes() == SOURCE


def test_an_output_option_loads_no_variant_for_a_new_file(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    project = project_with(make_project, config(variants={"short": {}}))
    monkeypatch.setattr(Project, "load", lambda *_args, **_options: pytest.fail("a variant was loaded"))
    refuse_replacing_used_file(project, project.root / "interview_short.mp4")


@pytest.mark.parametrize("command", [
    ["export", "clip", "--preview", "--output", "output/interview.mp4"], ["slides", "--output", "output/interview.html"],
    ["script", "--output", "output/interview_chapters.txt"], ["article", "--output", "output/interview.md"],
])
def test_the_commands_refuse_an_output_of_a_render(
    make_project: MakeProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: list[str],
) -> None:
    name = command[-1]
    project = project_with(make_project, config(output_dir="output"), name)
    monkeypatch.chdir(project.root)
    monkeypatch.setattr("vidgen.output_guard.possible_outputs", lambda config: [config.root / name])   # no render writes an .html
    assert main(command) == 1
    assert f"{name} is a file vidgen render writes for this project; give --output another name" in capsys.readouterr().err
    assert (project.root / name).read_bytes() == SOURCE


# ----- which files are outputs -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["interview.mp4", "interview_preview.mp4", "interview_draft.mp4", "interview_animatic.mp4"])
def test_validate_reports_every_quality(make_project: MakeProject, name: str) -> None:
    project = project_with(make_project, config(clip(name)), name)
    messages = [str(problem) for problem in project_problems(project)]
    assert f"scenes[0].params.path: {name} {USED}: change output: or output_dir:" in messages


def test_lyrics_with_the_name_of_the_subtitles(make_project: MakeProject) -> None:
    project = project_with(make_project, config(overlays=[{"type": "lyrics", "file": "interview.srt"}]), "interview.srt")
    assert found(project) == ["overlays[0].file"]


def test_thumbnail_counts_only_when_a_render_writes_it(make_project: MakeProject) -> None:
    picture = {"id": "still", "type": "image", "params": {"path": "interview_thumbnail.png"}, "duration": 1}
    for thumbnail, expected in ((None, []), ({"title": "T", "auto": False}, []), ({"title": "T"}, ["scenes[0].params.path"])):
        project = project_with(make_project, config(picture, thumbnail=thumbnail), "interview_thumbnail.png")
        assert found(project) == expected, thumbnail


def test_the_thumbnail_vidgen_made_may_be_shown_and_written_again(make_project: MakeProject) -> None:
    picture = {"id": "still", "type": "image", "params": {"path": "interview_thumbnail.png"}, "duration": 1}
    project = project_with(make_project, config(picture, thumbnail={"title": "T"}))
    path = make_thumbnail(project).path
    assert found(project) == []
    assert make_thumbnail(project, spec=ThumbnailConfig(title="Other")).path == path
    assert found(project) == []
    Image.new("RGB", (1280, 720), "red").save(path)   # the user's own picture took its place
    assert found(project) == ["scenes[0].params.path"]


def test_the_sound_of_a_video_has_transcripts_of_its_own(make_project: MakeProject) -> None:
    project = project_with(make_project, config(overlays=[{"type": "lyrics", "file": "interview_audio.srt"}]), "interview_audio.srt")
    assert [path.name for path in audio_outputs(project, False)] == [
        "interview.wav", "interview_transcript.txt", "interview_audio.srt", "interview_audio.vtt", "interview_audio_chapters.txt",
    ]
    with pytest.raises(VidgenError, match=f"interview_audio.srt {USED}"):
        render_audio(project)
    assert (project.root / "interview_audio.srt").read_bytes() == SOURCE


def test_split_audio_outputs_are_the_written_parts(make_project: MakeProject) -> None:
    scenes = [{"id": f"s{k}", "type": "text_card", "params": {"text": "x"}, "duration": 1, "chapter": title} for k, title in enumerate(["The Shore", "River!"])]
    settings = {"audio_only": True, "audio_output": {"split": "chapters", "transcripts": ["txt", "srt", "chapters"]}}
    project = project_with(make_project, {**config(**settings), "scenes": scenes})
    names = [path.name for path in audio_outputs(project, False)]
    assert names == ["interview_01_the_shore.wav", "interview_02_river.wav", "interview_01_the_shore_transcript.txt", "interview_01_the_shore.srt",
                     "interview_02_river_transcript.txt", "interview_02_river.srt", "interview.m3u"]
    timings = {"duration": 2.0, "scenes": [{"id": s["id"], "start": float(k), "beats": []} for k, s in enumerate(scenes)]}
    planned = delivery.plan_parts(project, timings, 0.0)
    assert [delivery.part_path(project, False, p.index, p.title, len(planned)).name for p in planned] == names[:2]


# ----- which strings name files ------------------------------------------------------------------


def test_links_to_a_named_file(make_project: MakeProject) -> None:
    project = project_with(make_project, config(clip("raw.mp4")), "raw.mp4")
    output = project.root / "interview.mp4"
    for link in (os.link, os.symlink):
        try:
            link(project.root / "raw.mp4", output)
        except OSError:
            pytest.skip("this system makes no links")
        assert found(project) == ["scenes[0].params.path"], link
        output.unlink()
    assert found(project) == []


def test_params_of_extension_and_web_scenes_name_files_under_any_key(make_project: MakeProject) -> None:
    scenes = (
        {"id": "own", "type": "wall", "params": {"videos": ["interview.mp4"]}, "duration": 1},
        {"id": "page", "type": "web", "params": {"page": "page.html", "data": {"film": "interview_preview.mp4"}}, "duration": 1},
    )
    overlays = [{"type": "ticker", "id": "news", "feed": "interview.srt"}]
    project = project_with(make_project, config(*scenes, overlays=overlays), "interview.mp4", "interview_preview.mp4", "interview.srt")
    assert sorted(found(project)) == ["overlays[0].feed", "scenes[0].params.videos[0]", "scenes[1].params.data.film"]


def test_a_picture_of_a_screenshot_step_is_a_named_file(make_project: MakeProject) -> None:
    steps = [{"path": "interview_thumbnail.png", "type": "interview.mp4", "at": [0, 0, 0.5, 0.1]}]
    scene = {"id": "app", "type": "screenshot", "params": {"path": "app.png", "steps": steps}, "duration": 1}
    project = project_with(make_project, config(scene, thumbnail={"title": "T"}), "interview_thumbnail.png", "interview.mp4", "app.png")
    assert found(project) == ["scenes[0].params.steps[0].path"]


def test_a_picture_of_an_included_set_is_named_where_it_is_written(make_project: MakeProject) -> None:
    scene = {"id": "room", "type": "stage", "params": {"set": "study"}, "duration": 1}
    root = make_project(config(scene, include="shared.yaml", thumbnail={"title": "T"}))
    write_files(root, {"shared.yaml": "sets: {study: {layers: [{image: interview_thumbnail.png}]}}\n"})
    (root / "interview_thumbnail.png").write_bytes(SOURCE)
    project = Project.load(root)
    with pytest.raises(VidgenError, match=r"^sets.study.layers\[0\].image \(in shared.yaml\): interview_thumbnail.png is a file"):
        refuse_overwriting_sources(project, video_outputs(project, False))


# ----- normal projects are not blocked -----------------------------------------------------------


def test_text_on_screen_may_say_the_output_path(make_project: MakeProject) -> None:
    lines = [{"command": "vidgen render", "output": "output/interview.mp4"}, "output/interview.mp4"]
    scenes = (
        {"id": "card", "type": "text_card", "params": {"text": "output/interview.mp4"}, "duration": 1},
        {"id": "shell", "type": "terminal", "params": {"lines": lines}, "duration": 1},
        {"id": "said", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": "output/interview.mp4"}]},
    )
    overlays = [{"type": "lower_third", "id": "mark", "title": "output/interview.mp4"}]
    scenes[0]["overlays"] = {"mark": {"title": "output/interview.mp4"}}
    project = project_with(make_project, config(*scenes, overlays=overlays, output_dir="output", metadata={"comment": "output/interview.mp4"}), "output/interview.mp4")
    assert named_files(project) == {}


def test_other_files_in_the_output_folder_may_be_named(make_project: MakeProject) -> None:
    names = ["output/intro.mp4", "output/interview_1.mp4", "output/interview.mov", "output/interview.wav", "clips/interview.mp4"]
    scenes = [{**clip(name), "id": f"clip{k}"} for k, name in enumerate(names)]
    project = project_with(make_project, config(*scenes, output_dir="output"), *names, "output/interview.mp4")
    assert len(named_files(project)) == len(names)
    assert found(project) == []


def test_a_variant_and_a_second_config_may_show_the_film(make_project: MakeProject) -> None:
    data = config(output_dir="output", variants={"short": {"scenes": [clip("output/interview.mp4")]}})
    base = project_with(make_project, data, "output/interview.mp4", "output/interview_short.mp4")
    problems, variants = validate_all(base)
    assert not [p for p in problems if USED in p.message] and list(variants) == ["short"]
    make_project({**config(clip("output/interview.mp4"), clip("output/interview_short.mp4") | {"id": "b"}, output_dir="output"), "output": "teaser"}, "teaser.yaml")
    assert found(Project.load(base.root / "teaser.yaml")) == []


def test_a_variant_is_checked_against_its_own_outputs(make_project: MakeProject) -> None:
    data = config(clip("interview_short.mp4"), variants={"short": {}})
    base = project_with(make_project, data, "interview_short.mp4")
    assert found(base) == []
    problems = [p for p in validate_all(base)[0] if USED in p.message]
    assert [(p.variant, p.location) for p in problems] == [("short", "scenes[0].params.path")]


def test_a_first_render_has_nothing_to_replace(make_project: MakeProject) -> None:
    assert found(project_with(make_project, config(clip("interview.mp4")))) == []
