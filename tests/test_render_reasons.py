"""``vidgen render --dry-run``: which scenes a render draws, why, and roughly how long. No scene is
rendered: the timings of earlier renders are written by hand."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from test_json_output import documented, run_json
from test_render_steps import Workers, workers  # noqa: F401 - a fixture
from vidgen import carry, extensions
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render import pipeline
from vidgen.render.fingerprint import MAX_RECORDED_PARTS, fingerprint_digest, fingerprint_inputs, input_digests
from vidgen.render.pipeline import ScenePlan, plan_render, render_project
from vidgen.render.reasons import estimated_seconds, input_changes, reasons_text

PNG = b"\x89PNG picture"


def write_film(root: Path, change: Callable[[dict[str, Any]], Any] = lambda config: None) -> Project:
    config: dict[str, Any] = {
        "title": "Reasons", "output": "out", "format": {"width": 160, "height": 90, "fps": 5}, "preview": {"width": 96, "height": 54, "fps": 5},
        "scenes": [
            {"id": "intro", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"id": "i1", "text": "One two."}, {"id": "i2", "text": "Three."}]},
            {"id": "demo", "type": "text_card", "params": {"text": "Card"}, "beats": [{"id": "d1", "text": "One two."}, {"id": "d2", "text": "Three."}]},
            {"id": "end", "type": "text_card", "params": {"text": "Bye"}, "duration": 1.0},
        ],
    }
    change(config)
    root.mkdir(exist_ok=True)
    (root / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return Project.load(root)


def record(project: Project, scene_id: str, **render: Any) -> None:
    """The files of a render of ``scene_id`` made from its present inputs."""
    fmt = project.render_format(False)
    with extensions.project_session(project):
        inputs = fingerprint_inputs(project, scene_id)
    meta = {"width": fmt.width, "height": fmt.height, "fps": fmt.fps, "audio": True, "config": "video.yaml",
            "fingerprint": fingerprint_digest(inputs), "inputs": input_digests(inputs), **render}
    pipeline.write_json(pipeline.scene_timings_path(project, False, scene_id), {"duration": 2.0, "beats": [], "render": meta})
    video = pipeline.scene_video_path(project, False, scene_id)
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"video")


@pytest.fixture
def film(tmp_path: Path) -> Path:
    root = tmp_path / "film"
    project = write_film(root)
    (root / "audio").mkdir()
    (root / "assets").mkdir()
    (root / "assets" / "photo.png").write_bytes(PNG)
    for scene in project.config.scenes:
        record(project, scene.id)
    return root


def plan_of(project: Project, **options: Any) -> dict[str, ScenePlan]:
    return {scene.id: scene for scene in plan_render(project, **options)}


def beats(config: dict[str, Any]) -> list[dict[str, Any]]:
    return config["scenes"][1]["beats"]


@pytest.mark.parametrize(("change", "reasons"), [
    (lambda c: c["scenes"][1]["params"].update(text="New", size=30), ["params changed: text, size"]),
    (lambda c: beats(c)[1].update(text="Four."), ["beats changed: d2"]),
    (lambda c: beats(c)[1].update(text="*Three.*"), ["beats changed: d2"]),   # the marks only steer gestures
    (lambda c: beats(c).append({"id": "d3", "text": "More."}), ["beats changed: d3"]),
    (lambda c: beats(c).reverse(), ["beats reordered"]),
    (lambda c: c["scenes"][1].update(sfx=["pop"]), ["scene settings changed: sfx"]),
    (lambda c: c.update(theme={"background": "#112233"}), ["config changed: theme"]),
    (lambda c: c["scenes"][2].update(transition="crossfade"), ["the next scene or the transition into it changed"]),
    (lambda c: c["scenes"][1].update(carry=["text"]), ["scene settings changed: carry"]),
    (lambda c: c.update(overlays=[{"id": "o", "type": "progress_bar"}]), ["config changed: overlays", "what its overlays show changed"]),
    (lambda c: c.update(lint={"rules": {"min_font": {"min_size": 0.9}}}), ["lint settings that rendering uses changed"]),
])
def test_an_edit_is_named(film: Path, change: Callable[[dict[str, Any]], Any], reasons: list[str]) -> None:
    demo = plan_of(write_film(film, change))["demo"]
    assert (demo.status, demo.reasons) == ("render", reasons)


def test_an_edit_elsewhere_that_a_scene_shows_is_named(tmp_path: Path) -> None:
    def calculations(config: dict[str, Any], x: Any = 3) -> None:
        result = {"calculations": [{"name": "v", "expr": "2*x"}]}
        config["transition"] = "fade_color"
        config["scenes"][1:] = [
            {"id": "speed", "type": "calculation", "duration": 2, "params": {**result, "symbols": [{"name": "x", "value": x}]}},
            {"id": "energy", "type": "calculation", "duration": 2, "params": {**result, "symbols": [{"name": "x", "from_scene": "speed.v"}]}},
        ]

    def reasons(change: Callable[[dict[str, Any]], Any]) -> dict[str, list[str]]:
        return {sid: scene.reasons for sid, scene in plan_of(write_film(tmp_path / "film", change)).items() if scene.status == "render"}

    project = write_film(tmp_path / "film", calculations)
    for scene in project.config.scenes:
        record(project, scene.id)
    assert reasons(lambda c: calculations(c, x=4)) == {
        "speed": ["params changed: symbols"], "energy": ["the scenes it takes values from changed: speed"]}
    assert reasons(lambda c: (calculations(c), c["scenes"].pop(0))) == {"speed": ["it became, or is no longer, the first scene"]}
    without = reasons(lambda c: (calculations(c), c.pop("transition")))   # the setting is told, not the place of the scenes
    assert "config changed: transition" in without["speed"] and not any("first scene" in r for r in without["speed"])


@pytest.mark.parametrize(("name", "data", "reason"), [
    ("audio/d1.mp3", None, "narration audio changed: d1"),
    ("assets/photo.png", PNG + b"!", "files changed: assets/photo.png"),
    ("extensions/x.py", b"VALUE = 1\n", "extensions changed"),
])
def test_a_changed_file_is_named(film: Path, name: str, data: bytes | None, reason: str) -> None:
    project = write_film(film, lambda c: c["scenes"][1].update(type="image", params={"path": "assets/photo.png"}))
    mp3 = film / "audio" / "d1.mp3"
    mp3.write_bytes(b"\0" * 64)
    record(project, "demo")
    path = film / name
    path.parent.mkdir(exist_ok=True)
    if data is None:
        os.utime(path, (1, 1))
    else:
        path.write_bytes(data)
    with extensions.project_session(project):
        assert pipeline.render_reasons(project, False, ["demo"], [])["demo"] == [reason]


def test_new_word_times_name_only_their_beat(film: Path) -> None:
    def on_words(config: dict[str, Any]) -> None:
        for beat, word in zip(beats(config), ("@two", "@three")):
            beat["actions"] = [{"highlight": "text", "at": word}]

    project = write_film(film, on_words)
    record(project, "demo")
    for text in ("{}", "{ }"):   # the first word times of a beat, then others
        (film / "audio" / "d2.align.json").write_text(text, encoding="utf-8")
        assert plan_of(project)["demo"].reasons == ["narration audio changed: d2"]
        record(project, "demo")
    assert plan_of(project)["demo"].status == "current"


def test_another_room_of_the_sound_effects_is_named(film: Path) -> None:
    def audio(**settings: Any) -> Callable[[dict[str, Any]], Any]:
        return lambda config: config.update(audio=settings)

    project = write_film(film, audio(sfx_room=True, room="car"))
    record(project, "end")   # says nothing: no voice sounds in the room
    assert plan_of(write_film(film, audio(sfx_room=True, room="hall")))["end"].reasons == ["the room its sound effects play in changed"]


@pytest.mark.parametrize(("recorded", "options", "reason"), [
    ({"width": 320}, {}, "last rendered at another size or frame rate"),
    ({"audio": False}, {}, "last rendered without sound"),
    ({}, {"frames": 2}, "no stills at 2 per beat"),
    ({"config": "teaser.yaml", "fingerprint": "x"}, {}, "last rendered from teaser.yaml"),
    ({"fingerprint": "x", "inputs": None}, {}, "inputs changed (details not recorded)"),
    ({"fingerprint": "x"}, {}, "inputs changed"),
    ({}, {"force": True}, "--force"),
    ({}, {"scenes": ["demo"]}, "asked for with --scene"),
])
def test_the_state_of_the_last_render_is_told(film: Path, recorded: dict[str, Any], options: dict[str, Any], reason: str) -> None:
    project = Project.load(film)
    (film / "teaser.yaml").write_text("title: Teaser\n", encoding="utf-8")
    record(project, "demo", **recorded)
    demo = plan_of(project, **options)["demo"]
    assert (demo.status, demo.reasons) == ("render", [reason])


@pytest.mark.parametrize("damaged", ["", "[]", "{", '{"render": null}', '{"render": []}', None])
def test_a_missing_or_damaged_record_counts_as_no_render(film: Path, damaged: str | None) -> None:
    project = Project.load(film)
    path = pipeline.scene_timings_path(project, False, "demo")
    path.unlink() if damaged is None else path.write_text(damaged, encoding="utf-8")
    plan = plan_of(project)
    assert plan["demo"].reasons == ["no render yet"] and plan["intro"].status == plan["end"].status == "current"


def test_a_vidgen_update_and_unknown_sections_have_general_words() -> None:
    now = {"vidgen": "a", "vidgen_source": "b", "unheard": "c", "beats": {}, "params": {"x": "1"}}
    assert input_changes({**now, "vidgen": "0", "vidgen_source": "0"}, now) == ["vidgen itself updated"]
    assert input_changes({**now, "unheard": "0", "params": "0"}, now) == ["params changed", "other inputs changed: unheard"]
    assert reasons_text(["a", "b", "c"]) == "a; b; c" and reasons_text(list("abcde")) == "a; b; c; +2 more"


def test_the_record_holds_short_digests_and_no_values(film: Path) -> None:
    project = write_film(film, lambda c: c["scenes"][1]["params"].update(text="a private sentence", **{f"p{i}": i for i in range(MAX_RECORDED_PARTS)}))
    with extensions.project_session(project):
        inputs = fingerprint_inputs(project, "demo")
    before = fingerprint_digest(inputs)
    digests = input_digests(inputs)
    assert fingerprint_digest(inputs) == before   # the inputs, and so the fingerprint, stay as they are
    assert isinstance(digests["params"], str)   # too many parts: one digest
    assert "private" not in json.dumps(digests) and "One two" not in json.dumps(digests)
    assert all(len(d) == 8 for value in digests.values() for d in (value.values() if isinstance(value, dict) else [value]))


def test_a_file_a_page_loaded_is_told_by_its_date_too(film: Path) -> None:
    project = write_film(film)
    with extensions.project_session(project):
        inputs = {**fingerprint_inputs(project, "demo"), "web": {"path": "p.html", "sha256": "a", "loaded": {"assets/photo.png": "b"}}}
    touched = input_digests({**inputs, "assets": {**inputs["assets"], "photo.png": [1, 2]}})
    assert input_changes(input_digests(inputs), touched) == ["files changed: assets/photo.png"]


def test_seconds_are_the_last_time_else_the_types_median_else_all() -> None:
    types = {"a": "card", "b": "card", "c": "card", "d": "chart", "e": "web"}
    runs = {"a": (10.0, 5.0), "b": (40.0, 10.0), "d": (100.0, 10.0), "c": (True, 1.0), "e": (None, None)}
    planned = {"a": 99.0, "c": 2.0, "e": 3.0}
    assert estimated_seconds(types, runs, planned) == {"a": 10.0, "c": 6.0, "e": 12.0}
    assert estimated_seconds(types, {}, planned) == {"a": None, "c": None, "e": None}


@pytest.mark.parametrize("options", [
    {}, {"force": True}, {"scenes": ["demo"]}, {"scenes": ["intro"], "force": True}, {"max_scenes": 1}, {"max_scenes": 1, "force": True}, {"no_audio": True},
])
def test_the_dry_run_names_the_scenes_the_render_draws(
        film: Path, workers: Workers, options: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    def change(config: dict[str, Any]) -> None:   # "demo" is edited and "end" carries its text, so it follows "demo"
        config["scenes"][1]["params"]["text"] = "Edited"
        config["scenes"][2]["carry"] = ["text"]

    project = write_film(film, change)
    with extensions.project_session(project):
        assert carry.carried_from(project.config) == {"end": "demo"}
    record(project, "end")   # current, but it started from an older end of "demo"
    plan = plan_of(project, **options)
    planned = [sid for sid, scene in plan.items() if scene.status == "render"]
    assert all(plan[sid].reasons for sid in planned)
    try:
        render_project(project, **{"no_audio": False, **options})
    except VidgenError as exc:
        assert [sid for sid, scene in plan.items() if scene.status == "later"] == exc.details["remaining"]
    assert workers.drawn == planned
    printed = capsys.readouterr().out
    assert all(f"{sid}: rendering ({reasons_text(plan[sid].reasons)})" in printed for sid in planned)
    if options == {}:
        assert planned == ["demo", "end"] and plan["end"].reasons == ["it carries objects from 'demo', which is rendered"]


def tree(root: Path) -> dict[str, bytes | None]:
    return {str(path.relative_to(root)): path.read_bytes() if path.is_file() else None for path in root.rglob("*") if "__pycache__" not in path.parts}


def test_dry_run_prints_the_plan_and_writes_nothing(film: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (film / "extensions").mkdir()
    (film / "extensions" / "hooks.py").write_text(
        "from vidgen.api import *\n\n@hook('pre_render')\ndef leaves_out(ctx):\n    (ctx.project.root / 'ran').touch()\n", encoding="utf-8")
    project = write_film(film)
    for sid in ("intro", "demo", "end"):
        record(project, sid, seconds=65.4)
    write_film(film, lambda c: c["scenes"][1]["params"].update(text="New"))
    before = tree(film)
    assert main(["render", str(film), "--dry-run"]) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == ["intro  current", "demo   render  params changed: text  ~1 min 05 s", "end    current",
                                "1 of 3 scene(s) to render, ~1 min 05 s with one job, without the join"]
    assert "pre_render hook(s)" in err and "leaves_out did not run and may change which scenes are rendered" in err
    code, doc, _ = run_json(["render", str(film), "--dry-run", "--scene", "intro", "--json"], capsys)
    assert code == 0 and doc["command"] == "render" and doc["dry_run"] is True and doc["total_seconds"] == 65.4
    assert [scene["status"] for scene in doc["scenes"]] == ["render", "stale", "current"]
    assert doc["scenes"][1] == {"id": "demo", "type": "text_card", "status": "stale", "reasons": ["params changed: text"], "seconds": None}
    assert main(["render", str(film), "--dry-run", "--force", "--max-scenes", "1"]) == 0
    assert "2 more in later runs (--max-scenes)" in capsys.readouterr().out
    assert main(["render", str(film), "--dry-run", "--audio-only"]) == 1 and "--dry-run: not with an audio-only render" in capsys.readouterr().err
    assert main(["render", str(film), "--dry-run", "--scene", "nope"]) == 1
    assert tree(film) == before
    documented("dry_run", "total_seconds", "reasons", "later")


def test_formulas_drawn_without_latex_are_drawn_again_with_it(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    scenes = [{"id": name, "type": "text_card", "params": {"text": text}, "duration": 2} for name, text in (("a", "The $x$"), ("b", "The x"))]
    project = Project.load(make_project({"title": "T", "scenes": scenes}))

    def inputs(latex: str | None) -> list[dict[str, Any]]:
        monkeypatch.setattr("vidgen.render.fingerprint.shutil.which", lambda name: latex)
        return [fingerprint_inputs(project, name) for name in ("a", "b")]

    (marked, plain), (marked_with, plain_with) = inputs(None), inputs("/bin/latex")
    assert plain == plain_with
    assert input_changes(input_digests(marked), input_digests(marked_with)) == ["LaTeX was installed or removed"]
