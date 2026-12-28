"""A file vidgen writes again (SRT, chapter list, transcripts, upload texts, thumbnail) never loses an edit
made by hand (:mod:`vidgen.written_texts`). Nothing is rendered: ``Workers`` stands in for it."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from test_render_steps import Workers, render, workers  # noqa: F401 - a fixture
from test_render_steps import write_config as write_film

from conftest import minimal_config, write_files
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.publish import write_publish
from vidgen.render import pipeline
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.subtitles import Cue
from vidgen.transcripts import transcript_paths, write_transcripts
from vidgen.written_texts import RECORDS_FILE, hook_changes_recorded, write_text_keeping_edits

LEFT, COPIED, UNKNOWN, REMOVED = "was not written again", "was edited by hand; it was kept as", "has no record in build/", "removed"


class Texts:
    """One text file of a project, written with :func:`write_text_keeping_edits`."""

    def __init__(self, project: Project, caplog: pytest.LogCaptureFixture) -> None:
        self.project, self.caplog = project, caplog
        self.path = project.output_dir / "out.srt"

    def write(self, text: str | None, preview: bool = False) -> str:
        """Write ``text``; what was logged."""
        self.caplog.clear()
        write_text_keeping_edits(self.project, preview, self.path, text)
        return self.caplog.text

    def edit(self, text: str) -> None:
        self.path.write_bytes(text.encode("utf-8"))

    def files(self) -> dict[str, str]:
        """The output folder: file name -> text."""
        return {path.name: path.read_bytes().decode("utf-8") for path in sorted(self.path.parent.iterdir())}

    @property
    def records(self) -> Path:
        return self.project.render_dir(False) / RECORDS_FILE


@pytest.fixture
def texts(make_project: Any, caplog: pytest.LogCaptureFixture) -> Texts:
    caplog.set_level(logging.WARNING)
    return Texts(Project.load(make_project(minimal_config())), caplog)


def test_a_file_nobody_edited_is_written_again(texts: Texts) -> None:
    for text in ("one\né\n", "one\né\n", "two\n"):
        assert texts.write(text) == "" and texts.files() == {"out.srt": text}
    texts.path.unlink()
    assert texts.write("two\n") == "" and texts.files() == {"out.srt": "two\n"}
    assert texts.write(None) == "" and texts.files() == {} and json.loads(texts.records.read_text(encoding="utf-8")) == {}
    assert texts.write(None) == ""   # nothing there


def test_an_edited_file_stays_while_vidgens_text_is_the_same(texts: Texts) -> None:
    texts.write("one\n")
    texts.edit("mine\n")
    for _ in range(2):
        logged = texts.write("one\n")
        assert LEFT in logged and "delete the file to have it written again" in logged and texts.files() == {"out.srt": "mine\n"}
    texts.edit("one\n")   # the edit undone
    assert texts.write("one\n") == ""


def test_each_edit_is_kept_as_a_copy_when_the_text_changes(texts: Texts) -> None:
    texts.write("one\n")
    texts.edit("mine\n")
    assert COPIED in texts.write("two\n") and texts.files() == {"out.srt": "two\n", "out_edited.srt": "mine\n"}
    assert texts.write("two\n") == ""
    texts.edit("mine\n")   # the same edit again: no second copy
    assert "kept as out_edited.srt" in texts.write("three\n") and texts.files() == {"out.srt": "three\n", "out_edited.srt": "mine\n"}
    texts.edit("other\n")
    assert "kept as out_edited_2.srt" in texts.write("four\n")
    assert texts.files() == {"out.srt": "four\n", "out_edited.srt": "mine\n", "out_edited_2.srt": "other\n"}
    texts.edit("four\n")
    assert texts.write("four\n") == ""


def test_an_edited_file_is_copied_before_it_is_removed(texts: Texts) -> None:
    texts.write("one\n")
    texts.edit("mine\n")
    assert REMOVED in texts.write(None) and texts.files() == {"out_edited.srt": "mine\n"}


def test_a_crash_after_the_copy_loses_nothing(texts: Texts, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import written_texts

    texts.write("one\n")
    texts.edit("mine\n")
    write = written_texts.write_bytes_atomic

    def locked(path: Path, data: bytes) -> None:
        if path == texts.path:
            raise VidgenError("locked")
        write(path, data)

    monkeypatch.setattr(written_texts, "write_bytes_atomic", locked)
    with pytest.raises(VidgenError, match="locked"):
        texts.write("two\n")
    assert texts.files() == {"out.srt": "mine\n", "out_edited.srt": "mine\n"}
    monkeypatch.undo()
    texts.write("two\n")
    assert texts.files() == {"out.srt": "two\n", "out_edited.srt": "mine\n"}


@pytest.mark.parametrize("damage", [None, b"{", b'{"output/out.srt": {"text_sha256": 1}}', b"\xff"])
def test_a_file_without_a_record_may_be_edited(texts: Texts, damage: bytes | None) -> None:
    texts.write("one\n")
    if damage is None:
        texts.records.unlink()
    else:
        texts.records.write_bytes(damage)
    assert texts.write("one\n") == ""   # what vidgen writes anyway: recorded again
    assert texts.write("two\n") == "" and texts.files() == {"out.srt": "two\n"}
    texts.records.unlink()
    assert UNKNOWN in texts.write("three\n") and texts.files() == {"out.srt": "three\n", "out_edited.srt": "two\n"}


def test_each_output_folder_and_quality_has_its_own_record(texts: Texts, tmp_path: Path) -> None:
    texts.write("one\n")
    elsewhere = Texts(Project.load(texts.project.root, output_dir=tmp_path / "elsewhere"), texts.caplog)
    assert elsewhere.write("other\n") == ""
    elsewhere.edit("mine\n")
    assert texts.write("two\n") == "" and LEFT in elsewhere.write("other\n")
    assert set(json.loads(texts.records.read_text(encoding="utf-8"))) == {"output/out.srt", (tmp_path / "elsewhere" / "out.srt").resolve().as_posix()}
    assert UNKNOWN in texts.write("three\n", preview=True)   # the preview's records do not know the final's file


def test_what_a_hook_changes_is_no_edit(texts: Texts) -> None:
    def written_with_hook(text: str | None, hooks_text: str) -> str:
        logged = texts.write(text)
        with hook_changes_recorded(texts.project, False, [texts.path]):
            texts.edit(hooks_text)
        return logged

    for text in ("one\n", "one\n", "two\n", None, None, "three\n"):   # None: the hook makes the file itself
        assert written_with_hook(text, f"{text} and more\n") == "" and list(texts.files()) == ["out.srt"], text
    texts.edit("mine\n")
    assert LEFT in written_with_hook("three\n", "the hook's\n") and texts.files() == {"out.srt": "mine\n"}
    with hook_changes_recorded(texts.project, False, [texts.path]):
        texts.path.unlink()
    assert COPIED in texts.write("four\n") and texts.files() == {"out.srt": "four\n", "out_edited.srt": "mine\n"}
    with pytest.raises(RuntimeError), hook_changes_recorded(texts.project, False, [texts.path]):
        texts.edit("half")
        raise RuntimeError
    assert texts.write("four\n") == ""   # the failed hook's change is no edit either


def test_an_edit_a_hook_replaced_comes_back_when_recording_fails(texts: Texts) -> None:
    texts.write("one\n")
    texts.edit("mine\n")
    chapters = texts.path.with_name("chapters.txt")
    with pytest.raises(VidgenError, match="cannot write"), hook_changes_recorded(texts.project, False, [texts.path, chapters]):
        texts.edit("the hook's\n")
        chapters.mkdir()   # cannot be read as a file
    assert texts.path.read_text(encoding="utf-8") == "mine\n"


def test_the_module_is_no_input_of_a_scenes_render() -> None:
    assert "written_texts.py" in NOT_RENDER_INPUTS


# ----- the commands ------------------------------------------------------------------------------


HOOK = """
from vidgen.api import *

@hook("post_render")
def signs_the_texts(ctx):
    for file in (ctx.data["srt"], ctx.data["chapters"]):
        file.write_text(file.read_text(encoding="utf-8") + "signed", encoding="utf-8")
"""


@pytest.fixture
def film(tmp_path: Path, workers: Workers, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    """A film whose one subtitle is its first card's text and whose first card starts a chapter."""
    def cues(project: Project, _timings: Any) -> list[Cue]:
        return [Cue(0.0, 1.0, project.config.scenes[0].params["text"])]

    monkeypatch.setattr(pipeline, "subtitle_cues", cues)

    def join(project: Project, *args: Any) -> tuple[Path, dict[str, Any]]:
        output, timings = workers.join(project, *args)
        chapters = pipeline.chapter_export.joined_chapters(project.config, timings["scenes"], timings["duration"])
        return output, {**timings, "chapters": [pipeline.chapter_export.chapter_json(chapter) for chapter in chapters]}

    monkeypatch.setattr(pipeline, "join_scenes", join)
    write_film(tmp_path / "film", {"a": "Hello"})
    return tmp_path / "film"


def write_chaptered(root: Path, text: str, chapter: str | None, **more: Any) -> None:
    write_film(root, {"a": text}, **more)
    if chapter is not None:
        config = (root / "video.yaml").read_text(encoding="utf-8")
        (root / "video.yaml").write_text(config.replace("- id: a\n", f"- id: a\n  chapter: {chapter}\n"), encoding="utf-8")


@pytest.mark.parametrize("folder", [None, "elsewhere"])
def test_render_keeps_an_edited_srt(film: Path, caplog: pytest.LogCaptureFixture, folder: str | None) -> None:
    def rendered() -> str:
        caplog.clear()
        pipeline.render_project(Project.load(film, output_dir=film / folder if folder else None), no_audio=True)
        return caplog.text

    srt = film / (folder or "output") / "out.srt"
    rendered()
    srt.write_text("mine", encoding="utf-8")
    assert LEFT in rendered() and srt.read_text(encoding="utf-8") == "mine"
    write_chaptered(film, "Bye", None)
    assert COPIED in rendered() and "Bye" in srt.read_text(encoding="utf-8")
    assert srt.with_name("out_edited.srt").read_text(encoding="utf-8") == "mine" and "out.srt" not in rendered()


def test_a_hook_that_rewrites_the_texts_makes_no_copies(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_files(film, {"extensions/hooks.py": HOOK})
    for text in ("Hello", "Hello", "Bye"):
        write_chaptered(film, text, "Start")
        _, logged = render(film, caplog)
        assert "out.srt" not in logged and "out_chapters.txt" not in logged
        assert sorted(path.name for path in (film / "output").iterdir()) == ["out.mp4", "out.srt", "out_chapters.txt"]
    assert (film / "output" / "out.srt").read_text(encoding="utf-8").endswith("Bye\nsigned")


def test_the_edited_chapter_list_of_a_film_without_chapters_is_kept(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_chaptered(film, "Hello", "Start")
    render(film, caplog)
    chapters = film / "output" / "out_chapters.txt"
    assert chapters.read_bytes() == b"0:00 Start\n"
    chapters.write_text("0:00 Mine", encoding="utf-8")
    write_chaptered(film, "Hello", None)
    result, logged = render(film, caplog)
    assert result.chapters is None and "kept as out_chapters_edited.txt" in logged and not chapters.exists()
    assert (film / "output" / "out_chapters_edited.txt").read_text(encoding="utf-8") == "0:00 Mine"


def test_publish_and_transcripts_keep_edits(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    first = write_publish(Project.load(film)).path
    first.write_text("mine", encoding="utf-8")
    write_publish(Project.load(film))
    assert LEFT in caplog.text and first.read_text(encoding="utf-8") == "mine"
    write_film(film, {"a": "Hello"}, publish={"title": "Another title"})
    write_publish(Project.load(film))
    assert "Another title" in first.read_text(encoding="utf-8") and first.with_name("out_publish_edited.txt").read_text(encoding="utf-8") == "mine"

    project, timings = Project.load(film), {"duration": 1.0, "chapters": [], "scenes": []}
    kinds = ["txt", "srt", "vtt", "chapters"]
    paths = transcript_paths(project, False)
    write_transcripts(project, timings, False, kinds)
    for path in paths.values():
        path.write_text("mine", encoding="utf-8")
    write_transcripts(project, timings, False, kinds)
    assert [path.is_file() and path.read_text(encoding="utf-8") for path in paths.values()] == ["mine", "mine", "mine", False]
    assert paths["chapters"].with_name("out_audio_chapters_edited.txt").read_text(encoding="utf-8") == "mine"


STAMPS_THE_THUMBNAIL = """
from PIL import Image

from vidgen.api import *

@hook("post_render")
def stamps_the_thumbnail(ctx):
    png = ctx.data["thumbnail"] or ctx.data["output"].with_name("out_thumbnail.png")
    for file in (png, png.with_suffix(".jpg")):
        Image.new("RGB", (64, 36), "red").save(file)
"""


@pytest.mark.parametrize("jpeg", [True, False])
def test_a_hook_that_changes_the_thumbnail_makes_no_copies(film: Path, caplog: pytest.LogCaptureFixture, jpeg: bool) -> None:
    """Without ``jpeg`` the hook makes the JPEG itself."""
    write_files(film, {"extensions/hooks.py": STAMPS_THE_THUMBNAIL})
    png, jpg = (film / "output" / f"out_thumbnail{suffix}" for suffix in (".png", ".jpg"))
    for title in ("One", "One", "Two"):
        write_film(film, {"a": "Hello"}, thumbnail={"title": title, "jpeg": jpeg})
        _, logged = render(film, caplog)
        assert "out_thumbnail" not in logged
        assert sorted(path.name for path in png.parent.iterdir()) == ["out.mp4", "out.srt", "out_thumbnail.jpg", "out_thumbnail.png"]
        assert Image.open(png).size == Image.open(jpg).size == (64, 36)
    for path in (png, jpg):
        path.write_bytes(b"mine")
    result, logged = render(film, caplog)   # the hook's changes to an edited file are undone
    assert LEFT in logged and result.thumbnail.kept_edit and png.read_bytes() == jpg.read_bytes() == b"mine"


def test_a_jpeg_without_a_record_may_be_a_hooks(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_files(film, {"extensions/hooks.py": STAMPS_THE_THUMBNAIL})
    write_film(film, {"a": "Hello"}, thumbnail={"title": "One"})
    jpg = film / "output" / "out_thumbnail.jpg"
    write_files(film, {"output/out_thumbnail.jpg": "of an older render"})
    render(film, caplog)
    assert Image.open(jpg).size == (64, 36)


def test_the_thumbnail_a_hook_makes_without_a_config_is_the_hooks(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_files(film, {"extensions/hooks.py": STAMPS_THE_THUMBNAIL})
    png = film / "output" / "out_thumbnail.png"
    for _ in range(2):
        render(film, caplog)
        assert Image.open(png).size == (64, 36)
        png.write_bytes(b"old")
