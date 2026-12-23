"""Which files under ``assets/`` make which scenes stale (``vidgen.render.asset_use``). No rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_files
from vidgen import extensions, registry
from vidgen.imagegen import GenerateImage, image_request
from vidgen.project import Project
from vidgen.render.asset_use import PAGE_TYPES
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.web.entry import is_web_type

CLAIMS = {"id": "shows", "type": "image", "params": {"path": "assets/pic.png"}, "beats": [{"text": "A picture."}]}
WATERMARK = {"type": "watermark", "image": "assets/pic.png"}


def project_with(make_project: Any, files: dict[str, str], other: dict[str, Any] | None = None, **config: Any) -> Project:
    """The scenes ``shows`` (names ``assets/pic.png``), ``other`` and a last text card."""
    card = {"type": "text_card", "duration": 2, "params": {"text": "x"}}
    scenes = [CLAIMS, {"id": "other", **card, **(other or {})}, {"id": "last", **card, **config.pop("last", {})}]
    root = make_project(minimal_config(scenes=scenes, **config))
    write_files(root, files)
    return Project.load(root)


def stale(project: Project, rel: str) -> set[str]:
    """The scenes whose fingerprint an edit to the file ``rel`` changes."""
    ids = [s.id for s in project.config.scenes]
    before = {i: scene_fingerprint(project, i) for i in ids}
    write_files(project.root, {rel: "edited"})
    return {i for i in ids if scene_fingerprint(project, i) != before[i]}


def test_a_picture_one_scene_names_makes_only_that_scene_stale(make_project: Any) -> None:
    project = project_with(make_project, {"assets/pic.png": "1"})
    assert stale(project, "assets/pic.png") == {"shows"}
    (project.root / "assets" / "pic.png").unlink()
    assert stale(project, "assets/pic.png") == {"shows"}   # a file that appears


@pytest.mark.parametrize(("rel", "other", "config"), [
    ("assets/pic.png", {"type": "image", "params": {"path": "assets/PIC.png"}}, {}),
    ("assets/pic.png", {"params": {"text": "x"}, "overlays": {"watermark": {"image": "assets/pic.png"}}}, {}),
    ("assets/pic.png", {}, {"last": {"overlays": {"watermark": {"image": "assets/pic.png"}}}}),
    ("assets/pic.png", {}, {"overlays": [WATERMARK]}),
    ("assets/kit.svg", {}, {"characters": [{"name": "kit", "look": {"svg": "assets/kit.svg"}}], "last": {"type": "image", "params": {"path": "assets/kit.svg"}}}),
    ("assets/pic.png", {"type": "web", "params": {"script": "page.js"}}, {}),
    ("assets/pic.png", {"type": "space", "params": {}}, {}),
    ("assets/pic.png", {"type": "3d", "params": {}}, {}),
    ("assets/pic.png", {"carry": ["image"]}, {}),
    ("assets/pic.png", {"type": "video_clip", "params": {"path": "x.mp4", "match_previous": True}}, {}),
    ("assets/unnamed.png", {}, {}),
    ("assets/icons/star.svg", {}, {"last": {"params": {"text": "assets/icons/star.svg"}}}),
    ("assets/data.csv", {}, {"last": {"params": {"text": "assets/data.csv"}}}),
    ("assets/sfx/bell.wav", {"params": {"text": "assets/sfx/bell.wav"}}, {}),
])
def test_a_file_that_may_reach_another_scene_makes_it_stale(make_project: Any, rel: str, other: dict[str, Any], config: dict[str, Any]) -> None:
    assert "other" in stale(project_with(make_project, {rel: "1"}, other, **config), rel)


def test_with_extension_code_every_file_counts_for_every_scene(make_project: Any) -> None:
    project = project_with(make_project, {"assets/pic.png": "1", "extensions/a.py": "X = 1\n"}, extensions=["extensions"])
    assert stale(project, "assets/pic.png") == {"shows", "other", "last"}


def test_an_extension_package_behind_a_link_counts_as_extension_code(make_project: Any, tmp_path: Path) -> None:
    write_files(tmp_path, {"shared/__init__.py": "X = 1\n"})
    project = project_with(make_project, {"assets/pic.png": "1", "extensions/note.txt": "1"}, extensions=["extensions"])
    assert stale(project, "assets/pic.png") == {"shows"}
    try:
        (project.root / "extensions" / "shared").symlink_to(tmp_path / "shared", target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    write_files(project.root, {"assets/pic.png": "2"})
    assert stale(project, "assets/pic.png") == {"shows", "other", "last"}


@pytest.mark.parametrize("scene_type", ["image", "stage"])
def test_a_generated_picture_makes_only_its_scene_stale(make_project: Any, scene_type: str) -> None:
    other = {"type": scene_type, "params": {"generate": "a lighthouse"}}
    project = project_with(make_project, {}, other, last={"type": "image", "params": {"generate": "a harbour"}}, cartoon_style="soft ink")
    request = image_request(project, GenerateImage(prompt="a lighthouse"), cartoon=scene_type == "stage")
    for path in (request.path, request.sidecar):
        assert stale(project, path.relative_to(project.root).as_posix()) == {"other"}
    assert stale(project, "assets/generated/0123456789abcdef.png") == set()   # of a prompt no longer used


def test_the_contents_of_sounds_and_folder_files_make_nothing_stale(make_project: Any) -> None:
    project = project_with(make_project, {"assets/sfx/bell.wav": "1", "assets/Thumbs.db": "1"})
    assert stale(project, "assets/sfx/bell.wav") == stale(project, "assets/Thumbs.db") == set()
    assert "other" in stale(project, "assets/sfx/thunder.wav")   # a new file replaces the built-in sound


def test_built_in_types_that_need_a_rule_of_their_own_are_known() -> None:
    extensions.load_builtins()
    types = {name: registry.get(name).cls for name in registry.names()}
    assert {name for name in types if is_web_type(name)} | {"3d"} == PAGE_TYPES
    for name, cls in types.items():
        generates = {key for key, field in cls.Params.model_fields.items() if "GenerateImage" in str(field.annotation)}
        assert generates <= {"generate"}, name
