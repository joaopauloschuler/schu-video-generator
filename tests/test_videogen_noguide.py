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
    assert walk.prompt.startswith(f"Reference sheet: {PANELS}. Generated video: Establishing shot: {PROMPT}")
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
