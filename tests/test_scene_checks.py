"""A render, a dry run and a storyboard check the theme tokens, icons and files of the scenes they
are about to draw. No scene is rendered: a fake ``_render_scenes`` records the scenes it gets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml

from conftest import write_files
from test_json_output import run_json
from test_render_reasons import record
from vidgen.cli import check_project, main
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render import pipeline
from vidgen.render.pipeline import plan_render, render_project
from vidgen.storyboard import make_storyboard

MISSING = "scenes[1].params.path: file not found: assets/late.svg"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><rect width="4" height="4"/></svg>'
CARD = {"id": "card", "type": "text_card", "params": {"text": "Hi"}, "duration": 1.0}
PICTURE = {"id": "picture", "type": "image", "params": {"path": "assets/late.svg"}, "duration": 1.0}
BAD_ICON = {"id": "icons", "type": "icon_grid", "params": {"items": [{"icon": "no-such-icon", "label": "A"}]}, "duration": 1.0}
HOOK = f"""
from vidgen.api import *

@hook("pre_render")
def draws_the_picture(ctx):
    path = ctx.project.root / "assets" / "late.svg"
    path.parent.mkdir(exist_ok=True)
    path.write_text({SVG!r}, encoding="utf-8")
"""


def write_film(root: Path, *scenes: dict[str, Any], **more: Any) -> Project:
    config = {"title": "Checks", "output": "out", "format": {"width": 160, "height": 90, "fps": 5},
              "preview": {"width": 96, "height": 54, "fps": 5}, "scenes": list(scenes), **more}
    write_files(root, {"video.yaml": yaml.safe_dump(config, sort_keys=False)})
    return Project.load(root)


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The scenes of each run that got as far as its workers; the run then stops."""
    runs: list[list[str]] = []

    def stop(_project: Project, _preview: bool, scene_ids: list[str], *_args: Any, **_options: Any) -> None:
        runs.append(list(scene_ids))
        raise VidgenError("the workers started")

    monkeypatch.setattr(pipeline, "_render_scenes", stop)
    monkeypatch.setattr(pipeline.ff, "find_ffmpeg", lambda: "ffmpeg")
    return runs


@pytest.mark.parametrize("run", [
    render_project, lambda project: render_project(project, max_scenes=1, keep_going=True), plan_render, make_storyboard,
], ids=["render", "max-scenes", "dry-run", "storyboard"])
def test_problems_of_the_last_scenes_start_no_worker(tmp_path: Path, drawn: list[list[str]], run: Callable[[Project], Any]) -> None:
    project = write_film(tmp_path / "film", CARD, PICTURE, BAD_ICON)
    stills = [project.render_dir(preview) / "frames" / "index.json" for preview in (False, True)]
    for index in stills:
        write_files(index.parent, {index.name: "{}"})
    with pytest.raises(VidgenError) as err:
        run(project)
    first, *found = str(err.value).splitlines()
    assert first == "invalid scenes" and found == [f"  {problem}" for problem in err.value.problems]
    assert [str(replace(problem, line=None, scene=None)) for problem in err.value.problems] == check_project(project)
    assert MISSING in found[0] and "(scene picture)" in found[0] and found[1].startswith("  video.yaml:26 (scene icons)  scenes[2].params.items[0].icon: unknown icon 'no-such-icon'")
    assert [problem.location for problem in err.value.problems] == ["scenes[1].params.path", "scenes[2].params.items[0].icon"]
    assert drawn == [] and all(index.is_file() for index in stills)


@pytest.mark.parametrize("run", [render_project, plan_render, make_storyboard], ids=["render", "dry-run", "storyboard"])
def test_wrong_params_of_every_scene_are_listed_together(tmp_path: Path, drawn: list[list[str]], run: Callable[[Project], Any]) -> None:
    project = write_film(tmp_path / "film", {**CARD, "params": {"txt": "Hi"}}, {**PICTURE, "type": "imagee"}, {**CARD, "id": "last", "params": {}})
    with pytest.raises(VidgenError) as err:
        run(project)
    first, *found = str(err.value).splitlines()
    assert first == "invalid scenes" and found == [f"  {problem}" for problem in err.value.problems]
    assert [str(replace(problem, line=None, scene=None)) for problem in err.value.problems] == check_project(project) and drawn == []
    assert {problem.location.partition("]")[0] for problem in err.value.problems} == {"scenes[0", "scenes[1", "scenes[2"}


def test_a_hook_may_make_the_file(tmp_path: Path, drawn: list[list[str]], capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "film"
    write_files(root, {"extensions/hooks.py": HOOK})
    project = write_film(root, CARD, PICTURE)
    code, doc, _ = run_json(["render", str(root), "--dry-run", "--json"], capsys)
    assert code == 0 and [scene["status"] for scene in doc["scenes"]] == ["render", "render"]
    assert any(MISSING in warning["message"] and "pre_render hook" in warning["message"] for warning in doc["warnings"])
    with pytest.raises(VidgenError, match="the workers started"):
        render_project(project)
    assert drawn == [["card", "picture"]]


def test_the_check_reads_what_a_hook_wrote(tmp_path: Path, drawn: list[list[str]]) -> None:
    """The scenes and the extensions as the workers load them, not as they were before the hooks."""
    root = tmp_path / "film"
    rewrites = f"""
from vidgen.api import *

@hook("pre_render")
def rewrites(ctx):
    (ctx.project.root / "extensions" / "colour.py").write_text(
        "from vidgen.api import register_theme_defaults\\nregister_theme_defaults(colors={{'brand': '#112233'}})\\n", encoding="utf-8")
    config = ctx.project.root / "video.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("text: Hi", "text: Hi\\n    color: COLOUR"), encoding="utf-8")
"""
    write_files(root, {"extensions/hooks.py": rewrites.replace("COLOUR", "brand")})
    with pytest.raises(VidgenError, match="the workers started"):
        render_project(write_film(root, CARD))
    write_files(root, {"extensions/hooks.py": rewrites.replace("COLOUR", "nobrand")})
    with pytest.raises(VidgenError, match=r"scenes\[0\]\.params\.color: unknown theme color 'nobrand'"):
        render_project(write_film(root, CARD))
    assert drawn == [["card"]]


def test_scene_ignores_a_broken_scene_it_does_not_draw(tmp_path: Path, drawn: list[list[str]]) -> None:
    project = write_film(tmp_path / "film", CARD, PICTURE)
    record(project, "picture")
    assert [scene.status for scene in plan_render(project, scenes=["card"])] == ["render", "current"]
    with pytest.raises(VidgenError, match="the workers started"):
        render_project(project, scenes=["card"])
    with pytest.raises(VidgenError, match="invalid scenes"):
        render_project(project, scenes=["picture"])
    assert drawn == [["card"]]


def test_problems_name_the_variant_and_the_included_file(tmp_path: Path, drawn: list[list[str]]) -> None:
    root = tmp_path / "film"
    write_files(root, {"sets.yaml": yaml.safe_dump({"sets": {"late": {"image": "assets/late.svg"}}})})
    write_film(root, CARD, {"id": "room", "type": "stage", "set": "late", "duration": 1.0}, include=["sets.yaml"], variants={"wide": {}})
    with pytest.raises(VidgenError) as err:
        render_project(Project.load(root, variant="wide"))
    (problem,) = err.value.problems
    assert (problem.location, problem.file, problem.variant) == ("sets.late.image", "sets.yaml", "wide") and drawn == []


@pytest.mark.parametrize("command", [["render"], ["render", "--dry-run"], ["render", "--audio-only"], ["storyboard"]])
def test_an_unknown_preset_is_found_first(tmp_path: Path, drawn: list[list[str]], capsys: pytest.CaptureFixture[str], command: list[str]) -> None:
    write_film(tmp_path / "film", CARD, theme={"preset": "nope"})
    assert main([command[0], str(tmp_path / "film"), *command[1:]]) == 1
    assert "error: unknown theme preset 'nope'" in capsys.readouterr().err and drawn == []


def test_a_warning_of_a_scene_type_is_logged_once(tmp_path: Path, drawn: list[list[str]], capsys: pytest.CaptureFixture[str],
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("vidgen.scenes.equation.latex_available", lambda: False)
    write_film(tmp_path / "film", *({"id": sid, "type": "equation", "params": {"latex": "x"}, "duration": 1.0} for sid in "ab"))
    assert main(["render", str(tmp_path / "film")]) == 1
    assert capsys.readouterr().err.count("equation scenes need LaTeX") == 1 and drawn == [["a", "b"]]
