"""A scene of an extension follows the project files its code opens (``vidgen.render.opened_files``)."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import sys
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_files
from vidgen import extensions
from vidgen.project import Project
from vidgen.render import opened_files, pipeline
from vidgen.render.fingerprint import drawn_inputs, fingerprint_digest, fingerprint_inputs, input_digests, scene_fingerprint
from vidgen.render.opened_files import OpenedFiles, contents_sha, recording
from vidgen.render.pipeline import current_render, plan_render
from vidgen.render.worker import render_scene, scene_timings_path

READS_SALES = '''
    from pathlib import Path
    from vidgen.api import NarratedScene, Text, scene

    @scene("sales")
    class Sales(NarratedScene):
        def construct(self):
            root = self.project.root
            text = (root / "data/sales.json").read_text(encoding="utf-8")
            cache = root / "data/cache.txt"
            seen = cache.read_text(encoding="utf-8") if cache.is_file() else ""
            cache.write_text(seen + "x", encoding="utf-8")
            self.add(Text(text))
            self.wait(0.4)
'''
FILES = {"extensions/sales.py": READS_SALES, "data/sales.json": "12"}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def project(make_project: Callable[..., Path]) -> Project:
    """The scenes ``sales`` (of the extension) and ``card``, 160x90."""
    size = {"width": 160, "height": 90, "fps": 5}
    root = make_project(minimal_config(format=size, preview={**size, "width": 96, "height": 54}, scenes=[
        {"id": "sales", "type": "sales", "duration": 0.4}, {"id": "card", "type": "text_card", "duration": 1, "params": {"text": "x"}}]))
    write_files(root, FILES)
    return Project.load(root)


def opened_by(project: Project, action: Callable[[Path], Any]) -> dict[str, str | None]:
    files = OpenedFiles(project)
    with recording(files):
        action(project.root)
    return files.found()


# ----- what is recorded ---------------------------------------------------------------------------


def test_a_file_is_recorded_as_it_was_first_opened(project: Project) -> None:
    def action(root: Path) -> None:
        (root / "data/sales.json").read_bytes()
        with recording(None):   # an edit from elsewhere
            write_files(root, {"data/sales.json": "13"})
        (root / "data/sales.json").read_bytes()
        with pytest.raises(FileNotFoundError):
            open(root / "data/missing.csv", encoding="utf-8")

    assert opened_by(project, action) == {"data/sales.json": sha("12"), "data/missing.csv": None}


def test_a_file_the_code_writes_is_its_own(project: Project) -> None:
    def action(root: Path) -> None:
        (root / "data/sales.json").read_bytes()
        write_files(root, {"data/sales.json": "13", "data/new.txt": "n"})
        (root / "data/new.txt").read_bytes()

    assert opened_by(project, action) == {}


def test_a_relative_path_and_bytes_count_a_descriptor_does_not(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    write_files(project.root, {"data/b.txt": "b", "data/c.txt": "c"})
    monkeypatch.chdir(project.root / "data")

    def action(root: Path) -> None:
        open("sales.json", encoding="utf-8").close()
        open(os.fsencode(root / "data/b.txt"), encoding="utf-8").close()
        descriptor = os.open("c.txt", os.O_RDONLY)
        open(descriptor, encoding="utf-8").close()

    assert set(opened_by(project, action)) == {"data/sales.json", "data/b.txt"}


def test_a_file_the_code_replaces_is_its_own(project: Project) -> None:
    def action(root: Path) -> None:
        (root / "data/sales.json").read_bytes()
        (root / "data/new.tmp").write_text("13", encoding="utf-8")
        os.replace(root / "data/new.tmp", root / "data/sales.json")
        (root / "data/sales.json").read_bytes()

    assert opened_by(project, action) == {}


def test_a_temporary_file_of_another_program_is_left_out(project: Project) -> None:
    def action(root: Path) -> None:
        with recording(None):   # as ffmpeg writes a picture
            write_files(root, {"data/frame.txt": "f"})
        (root / "data/frame.txt").read_bytes()
        (root / "data/frame.txt").unlink()

    assert opened_by(project, action) == {}


def test_a_thread_may_open_a_file_while_the_recording_ends(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    class EndsTheRecording:
        def __getattr__(self, name: str) -> bool:   # asked between the hook's two uses of the active recorder
            opened_files._active = None
            return False

    def action(root: Path) -> None:
        monkeypatch.setattr(opened_files, "_in_hook", EndsTheRecording())
        (root / "data/sales.json").read_bytes()

    assert opened_by(project, action) == {"data/sales.json": sha("12")}


def test_nothing_is_recorded_between_two_recordings(project: Project) -> None:
    write_files(project.root, {"data/a.txt": "a", "data/b.txt": "b"})
    files = OpenedFiles(project)
    with recording(files):
        (project.root / "data/a.txt").read_bytes()
    (project.root / "data/b.txt").read_bytes()
    with recording(files):
        (project.root / "data/sales.json").read_bytes()
    assert set(files.found()) == {"data/a.txt", "data/sales.json"}


@pytest.mark.parametrize("compiled", [False, True])
def test_a_module_outside_the_extension_folders(project: Project, monkeypatch: pytest.MonkeyPatch, compiled: bool) -> None:
    write_files(project.root, {"lib/sales_helper_681.py": "VALUE = 1\n"})
    monkeypatch.syspath_prepend(project.root / "lib")
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    if compiled:
        importlib.import_module("sales_helper_681")
        assert list((project.root / "lib/__pycache__").glob("*.pyc"))
    monkeypatch.delitem(sys.modules, "sales_helper_681", raising=False)
    found = opened_by(project, lambda root: importlib.import_module("sales_helper_681"))
    sys.modules.pop("sales_helper_681", None)
    assert found == {"lib/sales_helper_681.py": sha("VALUE = 1\n")}


def test_what_the_fingerprint_has_or_rendering_writes_is_left_out(make_project: Callable[..., Path]) -> None:
    variants = {"pt": {"translations": "words/pt.yaml", "pronunciation_file": ["words/pt_said.yaml"]}}
    root = make_project(minimal_config(output_dir="videos", extensions=["extensions", "../shared"], pronunciation_file="words/said.yaml",
                                       include="cast.yaml", variants=variants))
    left_out = ["build/final/x.json", "videos/x.srt", "exports/x.txt", "audio/a.mp3", "assets/a.csv", "fonts/a.txt", "extensions/own.py",
                "../shared/own.py", ".env", "data/.cache/a.txt", "data/__pycache__/a.txt", "venv/lib/site-packages/a.txt", "../elsewhere.txt"]
    configs = {"cast.yaml": "characters: []\n", "other.yaml": json.dumps(minimal_config()), "words/said.yaml": "Ana: ah na\n",
               "words/pt.yaml": "a: b", "words/pt_said.yaml": "a: b"}
    kept = ["extensions/a.json", "../shared/a.csv", "table.yaml", "data/a.txt", "output/a.txt", "assets2/a.txt"]
    write_files(root, {**dict.fromkeys([*left_out, *kept], "a: b"), **configs})
    project = Project.load(root)
    found = opened_by(project, lambda root: [(root / rel).read_bytes() for rel in [*left_out, *configs, "video.yaml", *kept]])
    assert set(found) == set(kept)


def test_an_output_folder_that_holds_the_project_leaves_nothing_out(make_project: Callable[..., Path]) -> None:
    root = make_project(minimal_config(output_dir=".."))
    write_files(root, {"data/a.txt": "a"})
    assert set(opened_by(Project.load(root), lambda root: (root / "data/a.txt").read_bytes())) == {"data/a.txt"}


def test_a_file_is_hashed_again_only_after_a_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hashed: list[Path] = []
    monkeypatch.setattr(opened_files, "file_sha256", lambda path: hashed.append(path) or "x")
    file = tmp_path / "a.csv"
    file.write_text("1", encoding="utf-8")
    assert contents_sha(file) == contents_sha(file) == "x" and len(hashed) == 1
    file.write_text("12", encoding="utf-8")
    assert contents_sha(file) == "x" and len(hashed) == 2
    file.unlink()
    assert contents_sha(file) is None and contents_sha(tmp_path) is None


def test_a_huge_file_is_not_read_into_memory(tmp_path: Path) -> None:
    with (tmp_path / "a.bin").open("wb") as file:
        file.truncate(32 << 20)
    tracemalloc.start()
    contents_sha(tmp_path / "a.bin")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 8 << 20


# ----- which scenes are out of date ---------------------------------------------------------------


def record(project: Project, scene_id: str, opened: dict[str, str | None], preview: bool = False) -> None:
    """The files of a render of ``scene_id`` whose code opened ``opened``."""
    fmt = project.render_format(preview)
    with extensions.project_session(project):
        inputs = fingerprint_inputs(project, scene_id)
        scene_timings_path(project, preview, scene_id).unlink(missing_ok=True)   # as the worker does before it draws
        inputs = drawn_inputs(inputs, project, preview, scene_id, opened)
    meta = {"width": fmt.width, "height": fmt.height, "fps": fmt.fps, "audio": True, "config": "video.yaml",
            "fingerprint": fingerprint_digest(inputs), "inputs": input_digests(inputs), **({"opened": opened} if opened else {})}
    pipeline.write_json(scene_timings_path(project, preview, scene_id), {"duration": 0.4, "beats": [], "render": meta})
    write_files(project.root, {pipeline.scene_video_path(project, preview, scene_id).relative_to(project.root).as_posix(): "video"})


def reasons(project: Project) -> dict[str, list[str]]:
    return {scene.id: scene.reasons for scene in plan_render(project)}


@pytest.mark.parametrize(("rel", "text"), [("data/sales.json", "13"), ("data/sales.json", None), ("data/extra.json", "1")])
def test_a_changed_removed_or_new_file_renders_only_its_scene(project: Project, rel: str, text: str | None) -> None:
    record(project, "sales", {"data/sales.json": sha("12"), "data/extra.json": None})
    record(project, "card", {})
    assert reasons(project) == {"sales": [], "card": []}
    (project.root / rel).unlink() if text is None else write_files(project.root, {rel: text})
    assert reasons(project) == {"sales": [f"files changed: {rel}"], "card": []}


def test_an_edit_during_the_render_makes_it_stale(project: Project) -> None:
    write_files(project.root, {"data/sales.json": "13"})   # after the code read 12
    record(project, "sales", {"data/sales.json": sha("12")})
    assert reasons(project)["sales"] == ["files changed: data/sales.json"]


def test_a_file_only_the_preview_opens_makes_the_final_render_stale_once(project: Project) -> None:
    record(project, "sales", {})
    record(project, "sales", {"data/sales.json": sha("12")}, preview=True)
    assert reasons(project)["sales"] == ["files changed: data/sales.json"]
    record(project, "sales", {})
    assert reasons(project)["sales"] == []


def test_a_file_the_code_no_longer_opens_is_forgotten(project: Project) -> None:
    record(project, "sales", {"data/sales.json": sha("12")})
    record(project, "sales", {})
    write_files(project.root, {"data/sales.json": "13"})
    assert reasons(project)["sales"] == []


def test_a_file_the_config_names_is_told_once(make_project: Callable[..., Path]) -> None:
    root = make_project(minimal_config(scenes=[{"id": "sales", "type": "sales", "duration": 1, "params": {"file": "data/sales.json"}}]))
    write_files(root, FILES)
    project = Project.load(root)
    record(project, "sales", {"data/sales.json": sha("12")})
    inputs = fingerprint_inputs(project, "sales")
    assert "opened" not in inputs and list(inputs["named_files"]) == ["data/sales.json"]


def test_a_file_a_page_loaded_is_told_once(make_project: Callable[..., Path]) -> None:
    root = make_project(minimal_config(web_root="..", scenes=[{"id": "page", "type": "web", "duration": 1, "params": {"script": "x.js"}}]))
    write_files(root, {**FILES, "x.js": "1", "data.csv": "1"})
    write_files(root, {"build/final/web/page.json": json.dumps({"loaded": {"proj/x.js": sha("1"), "proj/data.csv": sha("1")}})})
    project = Project.load(root)
    record(project, "page", {"x.js": sha("1"), "data.csv": sha("1"), "data/sales.json": sha("12")})
    assert fingerprint_inputs(project, "page")["opened"] == {"data/sales.json": sha("12")}
    assert reasons(project)["page"] == []


def test_without_extension_code_nothing_is_added(project: Project) -> None:
    record(project, "card", {"data/sales.json": sha("12")})
    assert "opened" in fingerprint_inputs(project, "card")
    shutil.rmtree(project.root / "extensions")
    assert "opened" not in fingerprint_inputs(project, "card")


def test_a_clip_matched_to_the_one_before_does_not_wait_for_what_that_opened(make_project: Callable[..., Path]) -> None:
    clips = [{"id": "a", "type": "video_clip", "duration": 1, "params": {"path": "a.mp4"}},
             {"id": "b", "type": "video_clip", "duration": 1, "params": {"path": "b.mp4", "match_previous": True}}]
    root = make_project(minimal_config(scenes=clips))
    write_files(root, FILES)
    project = Project.load(root)
    before = scene_fingerprint(project, "b")   # taken while "a" is rendered in another worker
    record(project, "a", {"data/sales.json": sha("12")})
    assert "opened" in fingerprint_inputs(project, "a") and scene_fingerprint(project, "b") == before


@pytest.mark.slow
@pytest.mark.render
def test_a_rendered_scene_follows_its_data_file_but_not_its_own_cache(project: Project) -> None:
    render_scene(project.root, "sales", False)
    timings = json.loads(scene_timings_path(project, False, "sales").read_text(encoding="utf-8"))
    assert timings["render"]["opened"] == {"data/sales.json": sha("12")}
    assert (project.root / "data/cache.txt").is_file()

    def is_current() -> bool:
        with extensions.project_session(project):
            return current_render(project, False, "sales", no_audio=False)

    assert is_current()
    write_files(project.root, {"data/sales.json": "13"})
    assert not is_current()
