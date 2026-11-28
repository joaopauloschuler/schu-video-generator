"""``continue_frames:`` (Step 454): a no-guide LTX shot that starts from the last N frames of the take
it continues, and the speed numbers ``vidgen generate takes`` shows. The graph (kept in
tests/data/ltx_graph/continue_9.json), the checks, the plan, the cut of the frames, the job and the
speed record. The cut and the speed use FFmpeg / PyAV on a tiny clip."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from vidgen.config import GeneratedShot
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.videogen import MediaInput, VideoRequest, comfyui, request_hash
from vidgen.videogen.models import Catalog
from vidgen.videogen.shots import plan_shots, project_shots

LTX = "ltx-2.3-union-control"
DATA = Path(__file__).parent / "data" / "ltx_graph"
PANELS = "top left, the woman; top right, the street"
PROMPT = "The camera pushes in slowly."


def _graph(**kw: Any) -> dict[str, Any]:
    args: dict[str, Any] = dict(control=None, first_frame=None, placeholder="", prompt=f"Reference sheet: {PANELS}. Generated video: {PROMPT}",
                                width=768, height=448, frames=105, seed=7, prefix="vidgen_k", with_audio=False, sheet="vidgen_k_sheet.png",
                                start_frames="vidgen_k_start.mp4", start_frame_count=9)
    return comfyui.WORKFLOWS[LTX].graph(**{**args, **kw})


def test_the_continued_graph_is_the_measured_one_and_the_one_picture_graph_is_unchanged() -> None:
    """continue_9.json: the speed test's working wiring (VHS frames -> LTXVImgToVideoConditionOnly, length N + 96)."""
    graph = _graph()
    assert graph == json.loads((DATA / "continue_9.json").read_text(encoding="utf-8"))
    one = json.loads((DATA / "no_guide.json").read_text(encoding="utf-8"))
    assert {k: v for k, v in graph.items() if k not in ("9", "50", "13", "12", "15", "41", "4")} == {k: v for k, v in one.items() if k not in ("9", "13", "12", "15", "41", "4")}
    assert graph["13"]["inputs"]["image"] == ["50", 0] and graph["50"]["inputs"]["frame_load_cap"] == 9
    assert graph["12"]["inputs"]["length"] == graph["15"]["inputs"]["frames_number"] == graph["41"]["inputs"]["amount"] == 105
    with pytest.raises(ValueError, match="8k\\+1"):
        _graph(start_frame_count=10)


def _shot(**kw: Any) -> dict[str, Any]:
    return {"kind": "establishing", "model": LTX, "size": "768x448", "duration": 4, "line": False, "place": False,
            "sheet": "sheet/s.png", "sheet_prompt": PANELS, "prompt": PROMPT, "first_frame": "last_of:walk", "continue_frames": 9, **kw}


@pytest.mark.parametrize("change, message", [
    ({"continue_frames": 8}, "continue_frames: 9 or 17"),
    ({"first_frame": "starts/s.png"}, "continues the take of the shot named by first_frame: last_of:"),
    ({"guide": "canny"}, "for a no-guide shot"),
    ({"fps": 12}, "at 24 fps"),
    ({"place": True}, "set place: false"),
    ({"duration": 5, "continue_frames": 17}, "make 137 frames, over ltx-2.3-union-control's 121"),
])
def test_continue_frames_is_checked(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        GeneratedShot(**_shot(**change))
    assert GeneratedShot(**_shot(continue_frames=17)).continue_frames == 17


def test_start_frames_change_the_cache_key_only_when_given(tmp_path: Path) -> None:
    (tmp_path / "f.mp4").write_bytes(b"frames")
    plain = VideoRequest(model=LTX, prompt="p", duration=4)
    continued = VideoRequest(model=LTX, prompt="p", duration=4, start_frames=MediaInput("video", path=tmp_path / "f.mp4"), continue_frames=9)
    assert request_hash(plain) == request_hash(VideoRequest(model=LTX, prompt="p", duration=4)) != request_hash(continued)
    with pytest.raises(VidgenError, match="go together"):
        VideoRequest(model=LTX, start_frames=MediaInput("video", path=tmp_path / "f.mp4"))


def _clip(path: Path, frames: int = 97, size: str = "128x64") -> Path:
    """A moving test clip (FFmpeg's testsrc) of ``frames`` frames at 24 fps."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=24", "-frames:v", str(frames),
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "16", str(path)], check=True, capture_output=True)
    return path


def _project(make_project: Any) -> Path:
    from conftest import minimal_config

    first = {**_shot(first_frame="starts/s.png"), "continue_frames": None}
    del first["continue_frames"]
    data = minimal_config(
        videogen={"provider": "comfyui", "comfyui": {"url": "http://127.0.0.1:8188"}},
        scenes=[{"id": "host", "type": "text_card", "params": {"text": "x"},
                 "beats": [{"id": "walk", "text": "Walk.", "pause": 3.6, "generated_shot": first},
                           {"id": "on", "text": "On.", "pause": 3.6, "generated_shot": _shot()}]}],
    )
    root = make_project(data)
    for name in ("starts/s.png", "sheet/s.png"):
        (root / name).parent.mkdir(exist_ok=True)
        Image.new("RGB", (768, 448), (40, 60, 90)).save(root / name)
    return root


@pytest.mark.slow   # FFmpeg makes and cuts small clips (about 1-5 s)
def test_a_continued_shot_cuts_plans_and_sends_its_last_frames(make_project: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen.videogen.inputs import frame_count, make_inputs
    from vidgen.videogen.takes import add_take

    root = _project(make_project)
    catalog = Catalog((), 0.0, "cache")
    assert any("has no take yet" in b for b in {s.id: s for s in project_shots(Project.load(root), catalog)}["on"].blocked)
    add_take(root, "walk", _clip(tmp_path / "walk.mp4"), key="k1", model=LTX, provider="comfyui", job_id="j", cost=0.0, length=4.0, width=768, height=448)
    shots = {s.id: s for s in project_shots(Project.load(root), catalog)}
    lines: list[str] = []
    written = make_inputs(Project.load(root), [shots["on"]], out=lines.append)
    frames = root / "build" / "videogen" / "on" / "last_of.walk.1.last9.mp4"
    assert written == [frames] and frame_count(frames) == 9
    assert lines[0] == "on: start frames build/videogen/on/last_of.walk.1.last9.mp4 (the last 9 frames of shot walk, take 1)"
    item = next(s for s in plan_shots(Project.load(root), catalog=catalog).shots if s.shot.id == "on")
    text = item.lines(root)
    assert not item.shot.blocked and not item.shot.problems and not item.check.problems
    assert "  frames: 105 at 24 fps: the last 9 frames of shot walk's take, then 96 new ones (4 s; the take keeps all 105; at most 121)" in text
    assert any(line.startswith("  start_frames: build/videogen/on/last_of.walk.1.last9.mp4 (the last 9 frames of shot walk, take 1)") for line in text)
    assert "about +6 % GPU time" in item.estimate.basis
    request = item.request
    assert request.frame_images == () and request.references == () and request.start_frames.path == frames and request.continue_frames == 9

    fitted: list[dict[str, Any]] = []

    def fake_fit(source: Path, dest: Path, **kw: Any) -> Path:
        fitted.append(kw)
        dest.write_bytes(b"fitted")
        return dest

    monkeypatch.setattr(comfyui, "fit_control", fake_fit)
    job = comfyui.prepare_job(request, tmp_path, "k")
    assert set(job.uploads) == {"vidgen_k_start.mp4", "vidgen_k_sheet.png"} and fitted == [{"width": 768, "height": 448, "frames": 9, "fps": 24}]   # 128x64 -> fitted
    assert job.graph["50"]["inputs"]["video"] == "vidgen_k_start.mp4" and job.graph["12"]["inputs"]["length"] == 105 and "9" not in job.graph

    shown = item.shot.last_of_take.path   # a new take of the first shot makes the cut frames stale
    add_take(root, "walk", _clip(tmp_path / "walk2.mp4", size="128x72"), key="k2", model=LTX, provider="comfyui", job_id="j2", cost=0.0, length=4.0, width=768, height=448)
    again = next(s for s in plan_shots(Project.load(root), catalog=catalog).shots if s.shot.id == "on")
    assert shown.name == "1.mp4" and any("has 2 takes and none is picked" in b for b in again.shot.blocked)   # which one to continue?


def test_a_clip_exactly_the_size_is_sent_as_cut(tmp_path: Path) -> None:
    source = _clip(tmp_path / "f.mp4", frames=9, size="768x448")
    assert comfyui.fit_start_frames(source, tmp_path / "out.mp4", width=768, height=448, frames=9, fps=24).read_bytes() == source.read_bytes()


def test_speed_numbers_start_at_the_first_new_frame() -> None:
    from vidgen.videogen.speed import join_text, speed_text, summarize

    diffs = [9.0] * 8 + [6.0] + [3.0] * 95   # a 105-frame clip from 9 frames: the pop into frame 9, then steady
    cameras = [0.5] * 8 + [0.7] * 96
    speed = summarize(diffs, cameras, 24.0, overlap=9)
    assert speed["first"] == {"diff": round((6 + 23 * 3) / 24, 3), "camera": 0.7} and speed["last"] == {"diff": 3.0, "camera": 0.7}
    assert speed["opening_step"] == 6.0 and speed["median_step"] == 3.0
    assert speed_text(speed).endswith("step into frame 9: 6.0 (median 3.0)")
    before = summarize([2.0] * 96, [0.35] * 96, 24.0)
    assert join_text(speed, before, "shot walk take 1") == (
        "against shot walk take 1 (last second diff 2.00, camera 0.35): diff 1.12 apart (1.56x), camera 0.35 apart (2.00x)")


def test_camera_motion_reads_a_known_shift() -> None:
    from vidgen.videogen.speed import _smooth, camera_step

    smooth = np.random.default_rng(3).uniform(0, 255, (240, 420)).astype(np.float32)
    for _ in range(4):   # a soft texture, like a frame scaled down
        smooth = _smooth(smooth)
    before, after = smooth[8:232, 8:392], smooth[8:232, 7:391]   # the picture moves 1 px to the right
    assert camera_step(before, before, 2.0) == pytest.approx(0.0, abs=0.01)
    assert camera_step(before, after, 2.0) == pytest.approx(2.0, rel=0.25)


@pytest.mark.slow   # FFmpeg makes and cuts small clips (about 1-5 s)
def test_generate_takes_shows_the_speeds_and_the_join(make_project: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from vidgen.cli import main
    from vidgen.videogen.takes import add_take

    root = _project(make_project)
    add_take(root, "walk", _clip(tmp_path / "walk.mp4"), key="k1", model=LTX, provider="comfyui", job_id="j", cost=0.0, length=4.0, width=768, height=448)
    take, _ = add_take(root, "on", _clip(tmp_path / "on.mp4", frames=105), key="k2", model=LTX, provider="comfyui", job_id="j2", cost=0.0, length=4.0,
                       width=768, height=448, continues={"shot": "walk", "take": 1, "frames": 9})
    assert take.info["speed"]["overlap"] == 9 and json.loads(take.path.with_suffix(".json").read_text(encoding="utf-8"))["speed"] == take.info["speed"]
    assert main(["generate", "takes", str(root), "--shot", "on"]) == 0
    out = capsys.readouterr().out
    assert "    speed: first second diff " in out and "step into frame 9:" in out
    assert "    join: against shot walk take 1 (last second diff " in out


def test_qa_places_an_abrupt_change_against_the_join() -> None:
    from vidgen.videogen.qa import cuts_text

    assert cuts_text([0.375, 1.0], 24.0) == "abrupt change at 0.38 s, 1.00 s (a cut inside the clip?)"
    text = cuts_text([0.375, 0.5], 24.0, given_frames=9)
    assert text.startswith("abrupt change at frame 9 (0.38 s): at the join, the first new frame after the 9 given frames")
    assert "; frame 12 (0.50 s): after the join, 3 frame(s) into the new ones" in text
