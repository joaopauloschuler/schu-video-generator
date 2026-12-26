"""``vidgen render``: a project edited while its scenes are drawn, and renders in steps
(``--max-scenes`` with ``--force`` or ``--scene``). No scene is rendered: :class:`Workers` stands in
for the worker processes and the join."""

from __future__ import annotations

import json
import logging
import shlex
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from conftest import write_files
from vidgen import extensions
from vidgen.cli import main
from vidgen.project import Project
from vidgen.render import pipeline
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.pipeline import RenderResult, render_project
from vidgen.sfx import RATE, write_wav

EDITED = "the project changed during this render"
CARDS = ("a", "b", "c", "d")


class Workers:
    """Fake workers: each loads the project from disk like the real one and records its scene's
    fingerprint; then ``after[scene_id]()`` runs, e.g. an edit. Scenes in ``failing`` fail."""

    def __init__(self) -> None:
        self.after: dict[str, Callable[[], Any]] = {}
        self.failing: set[str] = set()
        self.drawn: list[str] = []

    def run(self, project: Project, preview: bool, scene_id: str, no_audio: bool, *_args: Any) -> pipeline._WorkerRun:
        if scene_id in self.failing:
            return pipeline._WorkerRun(scene_id, 2, "boom\n", 0.1)
        loaded, _ = pipeline._loaded_as_drawn(project)
        with extensions.project_session(loaded):
            fingerprint = scene_fingerprint(loaded, scene_id)
        fmt = loaded.render_format(preview)
        meta = {"width": fmt.width, "height": fmt.height, "fps": fmt.fps, "audio": not no_audio, "fingerprint": fingerprint}
        pipeline.write_json(pipeline.scene_timings_path(project, preview, scene_id), {"duration": 1.0, "beats": [], "render": meta})
        video = pipeline.scene_video_path(project, preview, scene_id)
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"video")
        self.drawn.append(scene_id)
        self.after.get(scene_id, lambda: None)()
        return pipeline._WorkerRun(scene_id, 0, "", 0.1)

    @staticmethod
    def join(project: Project, preview: bool, no_audio: bool, _ffmpeg: str) -> tuple[Path, dict[str, Any]]:
        output = project.output_path(preview)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"film")
        scenes = [{"id": s.id, "type": s.type, "start": float(i), "duration": 1.0, "beats": []} for i, s in enumerate(project.config.scenes)]
        return output, {"audio": not no_audio, "format": {}, "duration": float(len(scenes)), "scenes": scenes}


@pytest.fixture
def workers(monkeypatch: pytest.MonkeyPatch) -> Workers:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not found on PATH")
    workers = Workers()
    monkeypatch.setattr(pipeline, "_run_worker", workers.run)
    monkeypatch.setattr(pipeline, "join_scenes", workers.join)
    return workers


def write_config(root: Path, texts: dict[str, str], **more: Any) -> None:
    config = {
        "title": "Steps", "output": "out", "format": {"width": 160, "height": 90, "fps": 5}, "preview": {"width": 96, "height": 54, "fps": 5},
        "scenes": [{"id": sid, "type": "text_card", "params": {"text": text}, "duration": 0.4} for sid, text in texts.items()],
        "variants": {"wide": {"format": {"width": 192, "height": 90}}}, **more,
    }
    root.mkdir(exist_ok=True)
    (root / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


@pytest.fixture
def film(tmp_path: Path) -> Path:
    root = tmp_path / "my film"
    write_config(root, dict.fromkeys(CARDS, "old"))
    return root


def render(root: Path, caplog: pytest.LogCaptureFixture, variant: str | None = None, draft: bool = False, **options: Any) -> tuple[RenderResult, str]:
    """The result of a render and what it logged."""
    caplog.clear()
    result = render_project(Project.load(root, variant=variant, draft=draft), preview=draft, no_audio=True, **options)
    return result, caplog.text


HOOKS = """
from vidgen.api import *

print("extension imported")

@hook("pre_render")
def edits_the_loaded_config(ctx):
    ctx.project.config.theme.background = "#ff0000"
    ctx.project.config.scenes[0].params["text"] = "in memory"

@hook("pre_render")
def writes_an_asset(ctx):
    (ctx.project.root / "assets").mkdir(exist_ok=True)
    (ctx.project.root / "assets" / "made.txt").write_text(str(ctx.data["scenes"]), encoding="utf-8")

@hook("post_render")
def imports_late(ctx):
    from .helper import NAME
    (ctx.project.root / "assets" / NAME).write_text("x", encoding="utf-8")
"""


def test_renders_of_an_unedited_project_stay_quiet(film: Path, workers: Workers, caplog: pytest.LogCaptureFixture,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    for options in ({}, {"force": True, "jobs": 2}, {"variant": "wide"}, {"draft": True}, {"scenes": ["b"]}, {}):
        result, logged = render(film, caplog, **options)
        assert result.changed_during_render == [] and EDITED not in logged and "out-of-date" not in logged, options
    assert result.rendered == []
    compact = Project.load(film)
    compact.config.render.intermediate = "compact"   # as `vidgen render --intermediate compact` does
    assert render_project(compact, no_audio=True).changed_during_render == []
    write_files(film, {"extensions/hooks.py": HOOKS, "extensions/helper.py": "NAME = 'late.txt'\n"})
    for options in ({}, {"scenes": ["b"]}, {"force": True}):
        workers.drawn.clear()
        capsys.readouterr()
        result, logged = render(film, caplog, **options)
        assert result.changed_during_render == [] and EDITED not in logged, options
        # by this run once and by each (fake) worker
        assert capsys.readouterr().out.count("extension imported") == 1 + len(workers.drawn), options
    write_files(film, {"extensions/hooks.py": HOOKS.partition('@hook("post_render")')[0]})
    render(film, caplog)
    result, logged = render(film, caplog)   # current until the hook writes its asset
    assert (result.rendered, result.stale) == ([], list(CARDS))
    assert "out-of-date renders of scene(s) a, b, c, d: a pre_render hook left them out or changed a file they use" in logged


def test_an_extension_edited_during_a_render_is_noticed(film: Path, workers: Workers, caplog: pytest.LogCaptureFixture) -> None:
    write_files(film, {"extensions/helper.py": "NAME = 'x'\n"})
    workers.after = {"b": lambda: write_files(film, {"extensions/helper.py": "NAME = 'new'\n"})}
    result, logged = render(film, caplog)
    assert result.changed_during_render == ["a", "b"] and "scene(s) a, b changed" in logged and "no longer loads" not in logged
    workers.after = {"b": lambda: write_files(film, {"extensions/helper.py": "NAME = \n"})}
    result, logged = render(film, caplog)
    assert result.rendered == ["a", "b"] and result.changed_during_render == list(CARDS)
    assert "it no longer loads (error while importing extension extensions/helper.py" in logged


def test_an_edit_during_a_render_is_named(film: Path, workers: Workers, caplog: pytest.LogCaptureFixture,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(film)

    def edit_after_b(**texts: str) -> tuple[RenderResult, str]:
        workers.after = {"b": lambda: write_config(film, texts)}
        return render(film, caplog, force=True)

    old = dict.fromkeys(CARDS, "old")
    # a was drawn before the edit, c after it; d is as it was
    result, logged = edit_after_b(**{**old, "a": "new", "c": "new"})
    assert result.changed_during_render == ["a", "c"] and result.stale == [] and result.output.is_file()
    assert f"{EDITED}: scene(s) a, c changed, so the video may mix two versions; run vidgen render --no-audio (it renders" in logged
    workers.after = {}
    result, logged = render(film, caplog)
    assert result.rendered == ["a"] and EDITED not in logged

    result, logged = edit_after_b(e="old", a="new", c="new", d="old")
    assert result.changed_during_render == ["b", "e"] and f"{EDITED}: scene(s) e added, scene(s) b removed" in logged
    workers.after = {"a": lambda: (film / "video.yaml").write_text("scenes: [", encoding="utf-8")}
    result, logged = render(film, caplog, scenes=["a"])
    assert result.changed_during_render == [] and f"{EDITED}: it no longer loads (video.yaml: invalid YAML" in logged


def test_reused_scenes_edited_during_a_render_are_reported_once(film: Path, workers: Workers, caplog: pytest.LogCaptureFixture) -> None:
    scenes = {sid: {"id": sid, "type": "text_card", "params": {"text": sid}, "beats": [{"text": "Hello."}]} for sid in CARDS}

    def write(**params: str) -> None:
        write_config(film, {}, scenes=[{**scene, "params": {"text": params.get(sid, sid)}} for sid, scene in scenes.items()])

    def voice(scene_id: str) -> None:   # `vidgen tts` finishes meanwhile
        (film / "audio").mkdir(exist_ok=True)
        write_wav(film / "audio" / f"{scene_id}_b1.mp3", np.full(RATE // 2, 0.1, dtype=np.float32))

    write()
    render(film, caplog)
    write(b="new")
    workers.after = {"b": lambda: voice("d")}
    result, logged = render(film, caplog)
    assert (result.rendered, result.changed_during_render, result.stale) == (["b"], ["d"], ["d"])
    assert "out-of-date" not in logged and "scene(s) d changed" in logged
    write(b="new", c="new")
    workers.after = {"a": lambda: write(b="newer", c="newer", d="newer")}
    result, logged = render(film, caplog, scenes=["a"])
    # c and d were out of date before: only the other warning names them
    assert (result.changed_during_render, result.stale) == (["b"], ["c", "d"])
    assert "out-of-date renders of scene(s) c, d (their inputs changed since)" in logged and f"{EDITED}: scene(s) b changed" in logged
    workers.after = {}
    render(film, caplog)
    workers.after = {"a": lambda: voice("c")}   # c was current until then
    result, logged = render(film, caplog, scenes=["a"])
    assert (result.changed_during_render, result.stale) == (["c"], ["c"])
    assert "out-of-date" not in logged and f"{EDITED}: scene(s) c changed" in logged


def next_command(error: str) -> list[str]:
    return shlex.split(error.partition("go on with: vidgen ")[2].splitlines()[0])


def test_force_and_scene_renders_in_steps_end(film: Path, workers: Workers, capsys: pytest.CaptureFixture[str]) -> None:
    command = ["render", str(film), "--force", "--no-audio", "--max-scenes", "2", "--jobs", "2", "--frames-per-beat", "3"]
    assert main(command) == 1
    command = next_command(capsys.readouterr().err)
    assert command == ["render", str(film), "--no-audio", "--force", "--jobs", "2", "--frames-per-beat", "3",
                       "--scene", "c", "--scene", "d", "--max-scenes", "2"]
    workers.drawn.clear()
    assert main(["render", str(film), "--no-audio", "--force", "--scene", "c", "--scene", "d", "--max-scenes", "2"]) == 0
    assert sorted(workers.drawn) == ["c", "d"] and "out-of-date" not in capsys.readouterr().err

    workers.drawn.clear()
    command, steps = ["render", str(film), "--no-audio", *(w for sid in CARDS[:3] for w in ("--scene", sid)), "--max-scenes", "1"], 1
    while main(command) == 1:
        command, steps = next_command(capsys.readouterr().err), steps + 1
    assert steps == 3 and workers.drawn == ["a", "b", "c"]

    # a plain run keeps its text; an edit meanwhile is in the details and the warnings
    write_config(film, dict.fromkeys(CARDS, "new"))
    workers.after = {"b": lambda: write_config(film, {**dict.fromkeys(CARDS, "new"), "a": "newer"})}
    capsys.readouterr()
    assert main(["render", str(film), "--no-audio", "--max-scenes", "2", "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    details = doc["error"]["details"]
    assert doc["error"]["message"].endswith("the video was not joined - run the same command again to go on")
    assert details["remaining"] == ["c", "d"] and details["changed_during_render"] == ["a"]
    assert [shlex.split(c)[1:] for c in details["commands"]] == [["render", str(film), "--no-audio", "--max-scenes", "2"]]
    assert [w["message"] for w in doc["warnings"] if EDITED in w["message"]] == [f"{EDITED}: scene(s) a changed"]


def test_a_failed_scene_under_force_names_the_scenes_left(film: Path, workers: Workers, capsys: pytest.CaptureFixture[str]) -> None:
    workers.failing = {"b"}
    for more, left in (([], ["b", "c", "d"]), (["--keep-going"], ["b"])):
        assert main(["render", str(film), "--no-audio", "--force", *more]) == 1
        err = capsys.readouterr().err
        assert "scene 'b' failed" in err and f"not rendered in this run: {', '.join(left)}; once the failure is fixed" in err
        assert next_command(err) == ["render", str(film), "--no-audio", *more, "--force", *(w for sid in left for w in ("--scene", sid))]
    workers.failing = {"a"}   # nothing was rendered: the same command is the one to run
    assert main(["render", str(film), "--no-audio", "--force"]) == 1
    assert "go on with" not in capsys.readouterr().err


@pytest.mark.parametrize("given, first", [
    (["--all-languages"], []), (["--all-variants"], []), (["--variant", "es", "--variant", "pt"], ["--variant", "es"]),
])
def test_steps_through_all_languages_end(tmp_path: Path, workers: Workers, capsys: pytest.CaptureFixture[str], given: list[str], first: list[str]) -> None:
    root = tmp_path / "p"
    names = ["es", "pt"] if first else ["pt"]
    write_config(root, {"a": "A", "b": "B"}, language="en", variants={name: {"language": name} for name in names})
    assert main(["render", str(root), "--no-audio", "--force", *given, "--max-scenes", "1", "--json"]) == 1
    error = json.loads(capsys.readouterr().out)["error"]
    commands = error["details"]["commands"]
    assert "variants not rendered yet: 1; then go on with: " in error["message"]
    assert [shlex.split(c)[3:] for c in commands] == [
        ["--no-audio", "--force", *first, "--scene", "b", "--max-scenes", "1"], ["--no-audio", "--force", "--variant", "pt", "--max-scenes", "1"]]
    assert main(shlex.split(commands[0])[1:]) == 0
    assert main(shlex.split(commands[1])[1:]) == 1
    assert main(next_command(capsys.readouterr().err)) == 0 and workers.drawn == ["a", "b", "a", "b"]


def test_steps_through_named_variants_without_force(tmp_path: Path, workers: Workers, capsys: pytest.CaptureFixture[str]) -> None:
    """The same command goes on (it reuses what is rendered); the JSON's commands, one per variant, get as far."""
    root = tmp_path / "p"
    write_config(root, {"a": "A", "b": "B"}, variants={name: {"language": name} for name in ("es", "pt")})
    command, codes = ["render", str(root), "--no-audio", "--variant", "es", "--variant", "pt", "--max-scenes", "1"], []
    while not codes or codes[-1]:
        codes.append(main(command))
        assert "variants not rendered yet" not in capsys.readouterr().err
    assert codes == [1, 1, 0] and workers.drawn == ["a", "b", "a", "b"]

    write_config(root, {"a": "new", "b": "new"}, variants={name: {"language": name} for name in ("es", "pt")})
    assert main([*command, "--json"]) == 1
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["message"].endswith("run the same command again to go on")
    assert [shlex.split(c)[1:] for c in error["details"]["commands"]] == [
        ["render", str(root), "--no-audio", "--variant", name, "--max-scenes", "1"] for name in ("es", "pt")]


def test_a_session_inside_another_keeps_its_extension_modules(film: Path) -> None:
    write_files(film, {"extensions/helper.py": "NAME = 'x'\n"})
    project = Project.load(film)
    with extensions.project_session(project):
        module = extensions.sys.modules[f"{extensions.package_name(project)}.helper"]
        with extensions.project_session(project):
            assert extensions.sys.modules[module.__name__] is not module
        assert extensions.sys.modules[module.__name__] is module
    assert module.__name__ not in extensions.sys.modules
