"""A no-guide shot on ``ltx-2.3-union-control`` (Step 449): a first frame and a sheet, no control
video. The graph (the one the hand tool built, kept in tests/data/ltx_graph/no_guide.json), the
checks, the plan, the inputs (no render) and ``generate run --seed``. No rendering, no FFmpeg."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image
from test_videogen_comfyui import no_ffmpeg  # noqa: F401  (a fixture)

from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.videogen import MediaInput, VideoRequest, comfyui, ltx_graph
from vidgen.videogen.models import Catalog
from vidgen.videogen.shots import plan_shots, project_shots, shot_problems

LTX = "ltx-2.3-union-control"
DATA = Path(__file__).parent / "data" / "ltx_graph"
PANELS = "top left, the woman; top right, the street"
PROMPT = "The camera tracks backwards in front of her."


def test_the_graph_is_the_one_the_hand_tool_built() -> None:
    """no_guide.json: tools/colab/build_noguide_workflow.py's graph (Step 448) for these inputs, written before the tool was removed."""
    saved = json.loads((DATA / "no_guide.json").read_text(encoding="utf-8"))
    graph = comfyui.WORKFLOWS[LTX].graph(
        control=None, first_frame="vidgen_k_first.png", placeholder="vidgen_k_first.png", prompt=f"Reference sheet: {PANELS}. Generated video: {PROMPT}",
        width=768, height=448, frames=97, seed=7, prefix="vidgen_k", with_audio=False, sheet="vidgen_k_sheet.png",
    )
    assert graph == saved and json.dumps(graph, sort_keys=True) == json.dumps(saved, sort_keys=True)
    assert {"10", "11", "14", "25"}.isdisjoint(graph) and graph["2"]["inputs"]["lora_name"] == ltx_graph.INGREDIENTS_LORA
    refs = {v[0] for node in graph.values() for v in node["inputs"].values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)}
    assert refs <= set(graph)


@pytest.mark.parametrize("kw", [dict(sheet_file=None), dict(use_first_frame=False), dict(second_control_file="d.mp4")])
def test_a_graph_without_control_needs_a_first_frame_and_a_sheet(kw: dict[str, Any]) -> None:
    args: dict[str, Any] = {"control_file": None, "prefix": "p", "use_first_frame": True, "sheet_file": "s.png", **kw}
    with pytest.raises(ValueError, match="control video"):
        ltx_graph.graph(**args)


def test_prepare_job_sends_the_first_frame_and_the_sheet_only(tmp_path: Path, no_ffmpeg: list[tuple[str, Path]]) -> None:  # noqa: F811
    for name in ("first.png", "sheet.png"):
        (tmp_path / name).write_bytes(b"png")
    first = (MediaInput("image", path=tmp_path / "first.png", frame_type="first_frame"),)
    request = VideoRequest(model=LTX, prompt="p", duration=4, size="768x448", seed=7, frame_images=first, sheet=MediaInput("image", path=tmp_path / "sheet.png"))
    job = comfyui.prepare_job(request, tmp_path, "k")
    assert set(job.uploads) == {"vidgen_k_first.png", "vidgen_k_sheet.png"} and "10" not in job.graph
    assert job.graph["13"]["inputs"]["bypass"] is False and job.graph["41"]["inputs"]["amount"] == 97
    assert [kind for kind, _ in no_ffmpeg] == ["picture", "picture"]
    for missing, match in ((dict(sheet=None), "a sheet"), (dict(frame_images=()), "a first frame")):
        with pytest.raises(VidgenError, match=f"with no guide, {match}"):
            comfyui.prepare_job(replace(request, **missing), tmp_path, "k")


def _project(make_project: Any, folder: str = "proj", **walk: Any) -> Path:
    """A film with no 3D scene: a text_card hosts beat ``walk`` (no guide) and beat ``on`` (from walk's last frame)."""
    from conftest import minimal_config

    def shot(**kw: Any) -> dict[str, Any]:
        return {"kind": "establishing", "model": LTX, "size": "768x448", "duration": 4, "line": False, "place": False,
                "sheet": "sheet/s.png", "sheet_prompt": PANELS, "prompt": PROMPT, **kw}

    data = minimal_config(
        videogen={"provider": "comfyui", "comfyui": {"url": "http://127.0.0.1:8188"}},
        scenes=[{"id": "host", "type": "text_card", "params": {"text": "x"},
                 "beats": [{"id": "walk", "text": "Walk.", "pause": 3.6, "generated_shot": shot(**{"first_frame": "starts/s.png", **walk})},
                           {"id": "on", "text": "On.", "pause": 3.6, "generated_shot": shot(first_frame="last_of:walk")}]}],
    )
    root = make_project(data, folder=folder)
    for name in ("starts/s.png", "sheet/s.png"):
        (root / name).parent.mkdir(exist_ok=True)
        Image.new("RGB", (768, 448), (40, 60, 90)).save(root / name)
    return root


def _shots(root: Path) -> dict[str, Any]:
    return {s.id: s for s in project_shots(Project.load(root), Catalog((), 0.0, "cache"))}


def test_a_no_guide_shot_plans_with_its_inputs_and_gpu_time(make_project: Any) -> None:
    root = _project(make_project)
    shots = _shots(root)
    walk, on = shots["walk"], shots["on"]
    assert not walk.problems and not walk.blocked and not on.problems
    request = walk.request()
    assert request.references == () and [f.path for f in request.frame_images] == [root / "starts" / "s.png"] and request.sheet.path == root / "sheet" / "s.png"
    assert walk.prompt == f"Reference sheet: {PANELS}. Generated video: {PROMPT}"   # the prompt as written, nothing added
    assert any("has no take yet" in b for b in on.blocked)   # last_of: waits for walk's take
    plan = plan_shots(Project.load(root), catalog=Catalog((), 0.0, "cache"))
    item = next(s for s in plan.shots if s.shot.id == "walk")
    lines = item.lines(root)
    assert not item.check.problems and any(line.startswith("  first_frame (frame image): starts/s.png") for line in lines)
    assert any("no guide: the clip follows the first frame, the sheet and the prompt" in line for line in lines)
    assert item.estimate.cost == 0.0 and "224-252 s" in item.estimate.basis
    waiting = next(s for s in plan.shots if s.shot.id == "on")
    assert waiting.shot.blocked and not waiting.check.problems   # its first frame is not cut yet: blocked, not a problem
    assert shot_problems(Project.load(root)) == []


def test_a_shot_kept_out_of_the_film_is_not_trimmed_to_its_beat_in_the_plan(make_project: Any) -> None:
    """Step 451: a ``place: false`` beat with a short label (no pause) made the plan say "trimmed to 0.6 s later"."""
    import yaml

    root = _project(make_project)
    path = root / "video.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    del data["scenes"][0]["beats"][0]["pause"]
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    item = next(s for s in plan_shots(Project.load(root), catalog=Catalog((), 0.0, "cache")).shots if s.shot.id == "walk")
    assert item.shot.length < 2 and "  length: 4 s (place: false: the take keeps its whole length)" in item.lines(root)
    header = item.lines(root)[0]   # the beat's span from its label's words is not the clip's
    assert ", a clip of 4 s, not placed on the beat's time): " in header and f"{item.shot.length:.2f} s" not in header


@pytest.mark.parametrize("missing, lacks", [({"sheet": None, "sheet_prompt": None}, "a sheet"), ({"first_frame": "none"}, "a first frame")])
def test_no_guide_without_a_first_frame_or_a_sheet_is_refused_by_validate_and_plan(make_project: Any, missing: dict[str, Any], lacks: str) -> None:
    root = _project(make_project, folder=lacks.replace(" ", "_"), **missing)
    expected = f"{LTX} with no guide needs a starting picture and a sheet; this shot lacks {lacks}"
    assert any(expected in message for _, message in shot_problems(Project.load(root)))
    assert any(expected in p for p in _shots(root)["walk"].problems)


def test_inputs_render_nothing_for_a_no_guide_shot(make_project: Any) -> None:
    from vidgen.videogen.inputs import make_inputs

    root = _project(make_project)
    lines: list[str] = []

    def no_render(*args: Any) -> Any:
        raise AssertionError("a no-guide shot needs no render")

    written = make_inputs(Project.load(root), [_shots(root)["walk"]], guide=True, out=lines.append, render=no_render)
    assert written == [] and lines == ["walk: no guide: nothing to render; its first frame and sheet are fitted to 768x448 when the job is sent"]


def test_run_seed_replaces_the_shots_seed_for_chosen_shots(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen.videogen import run
    from vidgen.videogen.workflow import run_shots

    root = _project(make_project)
    sent: list[VideoRequest] = []

    def fake_clip(root: Path, settings: Any, request: VideoRequest, **kw: Any) -> Any:
        sent.append(request)
        return SimpleNamespace(path=None)

    monkeypatch.setattr(run, "get_provider", lambda settings: object())
    monkeypatch.setattr(run, "generate_clip", fake_clip)
    project = Project.load(root)
    run_shots(project, pay=True, shot_ids=["walk"], seeds=[11, 7, 11], catalog=Catalog((), 0.0, "cache"), out=lambda line: None)
    assert [r.seed for r in sent] == [11, 7]   # one request per seed, a repeated one once
    with pytest.raises(VidgenError, match="--seed is for chosen shots"):
        run_shots(project, pay=True, seeds=[11], catalog=Catalog((), 0.0, "cache"), out=lambda line: None)


def test_a_take_records_and_shows_its_seed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen.videogen import qa
    from vidgen.videogen.takes import add_take

    monkeypatch.setattr(qa, "check_clip", lambda *a, **k: SimpleNamespace(to_json=lambda: {"summary": "QA ok"}))
    monkeypatch.setattr(qa, "contact_sheet", lambda *a, **k: None)
    (tmp_path / "clip.mp4").write_bytes(b"mp4")
    take, _ = add_take(tmp_path, "walk", tmp_path / "clip.mp4", key="k", model=LTX, provider="comfyui", job_id="j", cost=0.0,
                       length=4.0, width=768, height=448, seed=7)
    assert take.info["seed"] == 7 and ", seed 7, QA ok" in take.line(tmp_path)


def test_a_no_guide_shot_needs_a_prompt(make_project: Any) -> None:
    root = _project(make_project, prompt="")
    assert any("a no-guide shot sends its prompt: as written" in message for _, message in shot_problems(Project.load(root)))


# ----- a starting picture drawn from words (first_frame: drawn) ------------------------------------------

DRAWN = "Wide shot from behind of a woman at a glass railing over a city at blue hour. Photoreal."


class DrawingServer:
    """A ComfyUI that draws every picture at once; ``events`` records unloads and jobs in order."""

    where = "fake ComfyUI"

    def __init__(self) -> None:
        self.events: list[str] = []
        self.jobs: list[Any] = []

    def check(self) -> None:
        pass

    def submit(self, job: Any) -> str:
        self.jobs.append(job)
        self.events += ["free"] * job.free_before + [f"job{len(self.jobs)}"] + ["free"] * job.free_after
        return str(len(self.jobs))

    def outcome(self, job_id: str) -> dict[str, Any]:
        return {"status": "completed", "seconds": 14.0, "error": None, "output": {"filename": "x.png"}}

    def download(self, job_id: str, dest: Path) -> int:
        Image.new("RGB", (768, 448), (int(job_id) * 20, 40, 80)).save(dest)
        return dest.stat().st_size


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """A job's state is asked for once, without the 5 s poll interval."""
    monkeypatch.setattr(comfyui.ComfyUIVideoProvider, "wait", lambda self, job, **kw: self.status(job.id))


def _draw(root: Path, server: DrawingServer, seeds: tuple[int, ...] = ()) -> list[Path]:
    from vidgen.videogen.inputs import make_inputs

    return make_inputs(Project.load(root), [_shots(root)["walk"]], out=lambda line: None, draw_seeds=seeds, transport=server)


def test_a_drawn_starting_picture_blocks_the_shot_until_drawn_then_starts_it(make_project: Any, no_ffmpeg: Any, no_wait: None) -> None:  # noqa: F811
    root = _project(make_project, first_frame="drawn", first_frame_prompt=DRAWN, first_frame_seed=89)
    walk = _shots(root)["walk"]
    assert not walk.problems and any("first_frame: drawn: starts/walk/89.png is not drawn yet: `vidgen generate inputs --shot walk`" in b for b in walk.blocked)
    server = DrawingServer()
    assert _draw(root, server) == [root / "starts" / "walk" / "89.png"]
    graph = server.jobs[0].graph
    assert graph["8"]["inputs"]["text"] == DRAWN and graph["15"]["inputs"]["seed"] == 89
    assert (graph["11"]["inputs"]["width"], graph["11"]["inputs"]["height"]) == (1536, 896)   # drawn at twice the clip's size
    assert (graph["21"]["inputs"]["width"], graph["21"]["inputs"]["height"], graph["21"]["inputs"]["upscale_method"]) == (768, 448, "lanczos")
    assert server.events == ["free", "job1", "free"]
    walk = _shots(root)["walk"]
    assert not walk.blocked and [f.path for f in walk.request().frame_images] == [root / "starts" / "walk" / "89.png"]
    assert _draw(root, DrawingServer()) == []   # current: kept, nothing sent


def test_drawn_candidates_with_other_seeds_and_new_words(make_project: Any, no_ffmpeg: Any, no_wait: None) -> None:  # noqa: F811
    root = _project(make_project, first_frame="drawn", first_frame_prompt=DRAWN)
    server = DrawingServer()
    assert [p.name for p in _draw(root, server, (61, 73, 61))] == ["61.png", "73.png"]
    assert server.events == ["free", "job1", "job2", "free"]   # one batch: unloaded before the first and after the last
    assert any("starts/walk/42.png is not drawn yet" in b for b in _shots(root)["walk"].blocked)   # the shot's own seed is 42
    _draw(root, DrawingServer())
    assert not _shots(root)["walk"].blocked
    data = Project.load(root).config.model_dump(by_alias=True, exclude_none=True)
    data["scenes"][0]["beats"][0]["generated_shot"]["first_frame_prompt"] = DRAWN + " Mist."
    (root / "video.yaml").write_text(json.dumps(data), encoding="utf-8")
    assert any("starts/walk/42.png was drawn from other words or another size" in b for b in _shots(root)["walk"].blocked)


@pytest.mark.parametrize("shot, message", [({"first_frame": "drawn"}, "needs first_frame_prompt"),
                                           ({"first_frame_seed": 3}, "first_frame_seed: is the seed of first_frame: drawn")])
def test_drawn_settings_are_checked(shot: dict[str, Any], message: str) -> None:
    from pydantic import ValidationError

    from vidgen.config import GeneratedShot

    with pytest.raises(ValidationError, match=message):
        GeneratedShot(kind="establishing", model=LTX, sheet="s.png", sheet_prompt=PANELS, **shot)
