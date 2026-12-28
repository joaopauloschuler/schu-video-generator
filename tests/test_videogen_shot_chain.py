"""One shot after another: ``first_frame: last_of:``, the opening match in QA
and the overlay of ``vidgen generate inputs``. Nothing is sent or paid."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from conftest import write_clip
from PIL import Image
from test_pictures import save_photo
from test_videogen_first_frame_in import picture_file, the_shot
from test_videogen_input_freshness import changed, config, cut, edit, plan_of, shot_of, stub_render
from test_videogen_shots import CATALOG

from vidgen.project import Project
from vidgen.render.ffmpeg import find_ffmpeg, run_ffmpeg
from vidgen.videogen.inputs import frame_at, last_frame, make_inputs, make_overlay
from vidgen.videogen.qa import OPENING_WARNING, check_clip, opening_similarity, picture_similarity
from vidgen.videogen.shots import project_shots
from vidgen.videogen.takes import add_take, pick_take

MODEL = "bytedance/seedance-2.0-fast"


def keep_take(root: Path, shot: str, key: str, seconds: float = 1.0, provider: str = "mock", **kwargs: Any) -> None:
    """Keep a small clip as a new take of ``shot`` (the last-frame shade depends on ``seconds``)."""
    clip = write_clip(root / "fake" / f"{key}.mp4", seconds=seconds, size="32x18", fps=5, audio=False)
    add_take(root, shot, clip, key=key, model=MODEL, provider=provider, job_id=None, cost=None, length=seconds, width=32, height=18, **kwargs)


def chain_project(make_project, **spec: Any) -> Path:
    return make_project(config(shot_of("a"), shot_of("b", first_frame="last_of:a", **spec)), folder="chain")


def shots_of(root: Path) -> dict[str, Any]:
    return {s.id: s for s in project_shots(Project.load(root), CATALOG)}


# ----- last_of: finding the source -----------------------------------------------------------------


@pytest.mark.slow
def test_an_unknown_shot_is_a_problem_with_a_hint(make_project) -> None:
    root = make_project(config(shot_of("alpha"), shot_of("b", first_frame="last_of:alhpa")), folder="u")
    assert any("no shot 'alhpa'" in p and "alpha" in p for p in shots_of(root)["b"].problems)


def test_a_shot_cannot_start_from_itself(make_project) -> None:
    root = make_project(config(shot_of("a", first_frame="last_of:a")), folder="self")
    assert any("own last frame" in p for p in shots_of(root)["a"].problems)


def test_shots_waiting_for_each_other_are_problems(make_project) -> None:
    root = make_project(config(shot_of("a", first_frame="last_of:b"), shot_of("b", first_frame="last_of:a")), folder="cycle")
    found = shots_of(root)
    assert all(any("wait for each other" in p and "a -> b -> a" in p or "b -> a -> b" in p for p in found[s].problems) for s in "ab")


def test_a_source_with_no_take_blocks_and_is_not_a_problem(make_project) -> None:
    root = chain_project(make_project)
    shot = shots_of(root)["b"]
    assert not shot.problems and shot.last_of == "a" and shot.last_of_picture is None
    assert any("has no take yet" in b and "--shot a" in b for b in shot.blocked)


def test_the_picture_is_derived_from_the_shown_take(make_project) -> None:
    root = chain_project(make_project)
    keep_take(root, "a", "k1")
    keep_take(root, "a", "k2")
    unpicked = shots_of(root)["b"]
    assert unpicked.last_of_picture is None and any(
        "has 2 takes and none is picked" in b and "`vidgen generate pick --shot a --take N`" in b for b in unpicked.blocked)
    pick_take(root, "a", "2", ["a"])
    shot = shots_of(root)["b"]
    assert shot.last_of_picture == root / "build" / "videogen" / "b" / "last_of.a.2.png"
    first = next(i for i in shot.inputs if i.frame)
    assert first.path == shot.last_of_picture and first.role == "first_frame" and "take 2" in first.what
    pick_take(root, "a", "1", ["a"])
    assert shots_of(root)["b"].last_of_picture.name == "last_of.a.1.png"


def test_guide_mode_opens_on_the_picture(make_project) -> None:
    root = chain_project(make_project, guide=True, first_frame_in="guide")
    keep_take(root, "a", "k1")
    shot = shots_of(root)["b"]
    assert shot.opening_picture == shot.last_of_picture and not any(i.frame for i in shot.inputs)


def paid_chain(make_project, folder: str) -> Path:
    return make_project(config(shot_of("a"), shot_of("b", first_frame="last_of:a"), provider="openrouter"), folder=folder)


def test_a_paid_run_does_not_start_from_a_source_with_only_mock_takes(make_project) -> None:
    root = paid_chain(make_project, "mock_only")
    keep_take(root, "a", "k1")
    keep_take(root, "a", "k2")
    shot = shots_of(root)["b"]
    (blocked,) = [b for b in shot.blocked if "last_of:a" in b]
    assert "shot a shows take 2, a test clip of the mock provider" in blocked and "`vidgen generate run --pay --shot a`" in blocked
    assert shot.last_of_take is None and shot.last_of_picture is None and not any(i.frame for i in shot.inputs)
    edit(root, lambda d: d["videogen"].update(provider="mock"))
    pick_take(root, "a", "1", ["a"])
    assert shots_of(root)["b"].last_of_take.number == 1   # a mock run may


def test_a_paid_run_does_not_start_from_a_picked_mock_take(make_project) -> None:
    root = paid_chain(make_project, "mock_picked")
    keep_take(root, "a", "k1")
    keep_take(root, "a", "k2", provider="openrouter")
    assert shots_of(root)["b"].last_of_take.number == 2
    pick_take(root, "a", "1", ["a"])
    shot = shots_of(root)["b"]
    assert shot.last_of_take is None
    assert any("take 1, a test clip" in b and "`vidgen generate pick --shot a --take N`" in b and "--pay" not in b for b in shot.blocked)


# ----- last_of: the cut, freshness ---------------------------------------------------------------


def test_last_frame_is_the_clips_last_decoded_frame(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "c.mp4", seconds=2.0, size="32x18", fps=5, audio=False)
    dest = tmp_path / "out" / "last.png"
    last_frame(find_ffmpeg(), clip, dest)
    assert np.asarray(Image.open(dest).convert("L")).mean() == pytest.approx(26 + 10 * 9, abs=6)   # frame n: 26 + 10 n, n = 9


@pytest.mark.slow
def test_frame_at_is_the_frame_showing_then(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "c.mp4", seconds=2.0, size="32x18", fps=5, audio=False)
    dest = tmp_path / "at.png"
    frame_at(find_ffmpeg(), clip, dest, 1.06)
    assert np.asarray(Image.open(dest).convert("L")).mean() == pytest.approx(11.64 * 6, abs=3)   # frame 5 shows from 1.0 s
    frame_at(find_ffmpeg(), clip, dest, 9.0)
    assert np.asarray(Image.open(dest).convert("L")).mean() == pytest.approx(11.64 * 10, abs=3)   # past the end: the last


def test_a_short_clip_still_gives_a_frame(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "s.mp4", seconds=0.4, size="32x18", fps=5, audio=False)
    dest = tmp_path / "last.png"
    last_frame(find_ffmpeg(), clip, dest)
    assert dest.is_file()


def test_generate_inputs_cuts_the_picture_without_a_render(make_project) -> None:
    root = chain_project(make_project)
    keep_take(root, "a", "k1", seconds=2.0)
    project = Project.load(root)
    written = make_inputs(project, project_shots(project, CATALOG), out=lambda line: None)
    assert [p.name for p in written] == ["last_of.a.1.png"] and written[0].is_file()
    assert not plan_of(root, "b").shot.blocked


@pytest.mark.slow
def test_another_pick_makes_the_next_shot_stale(make_project) -> None:
    root = chain_project(make_project)
    keep_take(root, "a", "k1", seconds=1.0)
    keep_take(root, "a", "k2", seconds=2.0)
    pick_take(root, "a", "1", ["a"])
    cut(root)
    assert not changed(plan_of(root, "b"))
    pick_take(root, "a", "2", ["a"])
    item = plan_of(root, "b")
    assert item.changed_inputs and "last_of.a.1.png" in item.changed_inputs and "now take 2" in item.changed_inputs and "`vidgen generate inputs`" in item.changed_inputs
    cut(root)
    assert not changed(plan_of(root, "b"))
    pick_take(root, "a", "1", ["a"])   # back to a picture already cut: it still is that take's last frame
    assert not changed(plan_of(root, "b"))


def test_a_source_with_no_take_does_not_stop_the_other_cuts(make_project) -> None:
    root = chain_project(make_project)
    project = Project.load(root)
    lines: list[str] = []
    assert make_inputs(project, project_shots(project, CATALOG), out=lines.append) == []
    assert any("no starting picture yet" in line for line in lines)


def split_project(make_project, first_frame: str, **videogen: Any) -> Path:
    """One beat of about 11.9 s for veo-3.1-lite (6 s at most): two parts."""
    beat = {"id": "w", "text": " ".join(["word"] * 30), "generated_shot": {"kind": "action", "model": "google/veo-3.1-lite", "first_frame": first_frame}}
    return make_project(config(beat, **videogen), folder=f"split_{first_frame}")


def test_a_later_part_starts_from_the_part_before_it(make_project) -> None:
    root = split_project(make_project, "render")
    first, second = shots_of(root).values()
    assert first.last_of is None and second.last_of == "w_p1"
    assert any("w_p1 has no take yet" in b for b in second.blocked) and any("part 2 of 2" in n for n in second.notes)
    assert (first.lead, second.lead) == (0, 1)   # part 2's take starts a frame early: still covered
    assert second.duration is not None and second.duration >= second.length + 1 / second.fps


@pytest.mark.slow
def test_a_later_part_gets_the_last_frame_of_the_part_before_it(make_project) -> None:
    root = split_project(make_project, "render")
    keep_take(root, "w_p1", "k1", seconds=2.0)
    project = Project.load(root)
    written = make_inputs(project, project_shots(project, CATALOG), out=lambda line: None)
    assert [p.name for p in written] == ["last_of.w_p1.1.png"]
    second = shots_of(root)["w_p2"]
    assert [i.path.name for i in second.inputs if i.kind == "image"] == ["last_of.w_p1.1.png"]


def test_a_paid_later_part_does_not_start_from_a_mock_part(make_project) -> None:
    root = split_project(make_project, "render", provider="openrouter")
    keep_take(root, "w_p1", "k1")
    second = shots_of(root)["w_p2"]
    assert second.last_of == "w_p1" and second.last_of_take is None
    assert any("a test clip of the mock provider" in b and "--shot w_p1" in b for b in second.blocked)


def test_parts_without_a_starting_picture_are_not_chained(make_project) -> None:
    root = split_project(make_project, "none")
    assert all(s.last_of is None for s in shots_of(root).values())


@pytest.mark.slow
def test_the_later_part_is_placed_with_a_colour_match_at_the_join(make_project) -> None:
    from vidgen.videogen.compose import scene_placements

    root = split_project(make_project, "render")
    for part in ("w_p1", "w_p2"):
        keep_take(root, part, f"k_{part}", seconds=2.0)
    data = yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))
    data["scenes"][0]["beats"][0]["generated_shot"]["place"] = True
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    first, second = scene_placements(Project.load(root))
    assert (first.match_join, second.match_join) == (False, True) and second.fingerprint(root)[-1] == "match_join"


def test_a_join_gain_matches_the_previous_parts_last_frame_and_eases_out(tmp_path: Path) -> None:
    from vidgen.generated_layer import _Take
    from vidgen.videogen.compose import Placement

    path = write_clip(tmp_path / "t.mp4", seconds=3.0, size="32x18", fps=5, audio=False)
    placement = Placement("s", "w_p2", path, 1, MODEL, 0.0, 2.0, "cover", 0.0, 0.0, 0.0, True)
    take = _Take(placement, 5)
    opening = take._sample(0.0)
    take.previous = _Take(placement, 5)
    take.previous.last_shown = lambda: opening * np.array([1.1, 1.0, 0.9], dtype=np.float32)   # type: ignore[method-assign]
    take.open(32, 18)
    assert take.join is not None and np.allclose(take.join.gains, (1.1, 1.0, 0.9), atol=0.01)
    base = np.zeros((18, 32, 4), dtype=np.uint8)
    plain = take.picture(base, 5, 5)[..., :3].astype(float).mean(axis=(0, 1))   # 1 s after the cut: no gain left
    assert plain[0] == pytest.approx(plain[1], abs=1.5)
    cut = take.picture(base, 0, 5)[..., :3].astype(float).mean(axis=(0, 1))
    assert cut[0] > cut[1] > cut[2]


# ----- the opening match -----------------------------------------------------------------------


def test_picture_similarity_runs_from_1_downwards() -> None:
    rng = np.random.default_rng(1)
    picture = rng.integers(0, 256, (90, 160)).astype(np.uint8)
    assert picture_similarity(picture, picture) == pytest.approx(1.0)
    assert picture_similarity(picture, rng.integers(0, 256, (90, 160)).astype(np.uint8)) < 0.3


def test_a_clip_opening_on_something_else_warns(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "c.mp4", seconds=1.0, size="64x36", fps=5, audio=False)
    picture = tmp_path / "p.png"
    # a picture that is not flat: a flat grey clip frame is very unlike it
    Image.fromarray(np.random.default_rng(2).integers(0, 256, (36, 64)).astype(np.uint8)).save(picture)
    report = check_clip(clip, length=1.0, width=64, height=36, opening_picture=picture)
    assert report.metrics["opening_similarity"] < OPENING_WARNING
    assert [c for c in report.warnings if c.name == "opening"]
    assert "opening match" in report.lines()[0]


@pytest.mark.slow
def test_a_clip_opening_on_its_picture_does_not_warn(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "c.mp4", seconds=1.0, size="64x36", fps=5, audio=False)
    picture = tmp_path / "first.png"
    last_frame(find_ffmpeg(), write_clip(tmp_path / "x.mp4", seconds=0.2, size="64x36", fps=5, audio=False), picture)   # frame 0 of the same grey ramp
    report = check_clip(clip, length=1.0, width=64, height=36, opening_picture=picture)
    assert report.metrics["opening_similarity"] > OPENING_WARNING and not [c for c in report.warnings if c.name == "opening"]


def test_without_a_picture_nothing_is_measured(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "c.mp4", seconds=1.0, size="64x36", fps=5, audio=False)
    assert "opening_similarity" not in check_clip(clip, length=1.0, width=64, height=36).metrics


def test_a_picture_that_cannot_be_read_is_only_noted(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "c.mp4", seconds=1.0, size="64x36", fps=5, audio=False)
    report = check_clip(clip, length=1.0, width=64, height=36, opening_picture=tmp_path / "gone.png")
    assert [c.severity for c in report.checks if c.name == "opening"] == ["info"]


def test_add_take_records_the_score(make_project) -> None:
    root = make_project(config(shot_of("a")), folder="rec")
    picture = root / picture_file(root)
    keep_take(root, "a", "k1", opening_picture=picture)
    from vidgen.videogen.takes import takes_of

    (take,) = takes_of(root, "a")
    assert "opening_similarity" in take.qa["metrics"] and take.info["opening_picture"] == "assets/start.png"


# ----- the overlay ---------------------------------------------------------------------------------


@pytest.mark.slow
def test_the_overlay_is_half_the_picture_half_the_guide(tmp_path: Path) -> None:
    guide = write_clip(tmp_path / "g.mp4", seconds=0.6, size="32x18", fps=5, audio=False)   # frame 0: grey 26
    picture = tmp_path / "white.png"
    Image.new("RGB", (32, 18), (255, 255, 255)).save(picture)
    dest = tmp_path / "out" / "overlay.png"
    make_overlay(find_ffmpeg(), picture, guide, dest, past_fade=False)
    mean = np.asarray(Image.open(dest).convert("L")).mean()
    assert 125 < mean < 150   # (26 + 255) / 2


@pytest.mark.slow
def test_the_overlay_and_the_opening_match_use_the_upright_picture(tmp_path: Path) -> None:
    photo = save_photo(tmp_path / "photo.png", 6)
    guide = write_clip(tmp_path / "g.mp4", seconds=0.6, size="80x48", fps=5, audio=False)
    dest = tmp_path / "out" / "overlay.png"
    make_overlay(find_ffmpeg(), photo, guide, dest, past_fade=False)
    overlay = np.asarray(Image.open(dest).convert("RGB")).astype(int)
    height, width = overlay.shape[:2]
    red = overlay[..., 0] > overlay[..., 2]
    assert red[: height // 2 - 20, : width // 2 - 20].all() and not red[:, width // 2 + 20:].any() and not red[height // 2 + 20:].any()
    clip = tmp_path / "clip.mp4"
    run_ffmpeg(find_ffmpeg(), ["-loop", "1", "-i", str(save_photo(tmp_path / "shown.png", 1)), "-t", "1", "-r", "5", "-pix_fmt", "yuv420p", str(clip)], "a clip")
    assert opening_similarity(clip, photo, 5.0) > 0.9


@pytest.mark.slow
def test_inputs_write_the_overlay_from_the_plain_guide(make_project) -> None:
    root = make_project(config(shot_of("act", guide=True, first_frame="assets/start.png", first_frame_in="guide")), folder="ov")
    picture_file(root)
    project = Project.load(root)
    lines: list[str] = []
    written = make_inputs(project, project_shots(project, CATALOG), guide=True, out=lines.append, render=stub_render(root))
    assert [p.name for p in written].count("overlay.png") == 1
    assert (root / "build" / "videogen" / "act" / "overlay.png").is_file() and any("overlay.png" in line for line in lines)


@pytest.mark.slow
def test_the_last_frame_overlay_uses_the_guides_last_frame(tmp_path: Path) -> None:
    from PIL import Image

    guide = tmp_path / "guide.mp4"
    write_clip(guide, seconds=1.0)
    picture = tmp_path / "pic.png"
    Image.new("RGB", (160, 90), (255, 0, 0)).save(picture)
    dest = tmp_path / "out" / "overlay.last.png"
    make_overlay(find_ffmpeg(), picture, guide, dest, past_fade=False, at_end=True)
    assert dest.is_file()


def test_a_shot_with_no_starting_picture_gets_no_overlay(make_project) -> None:
    root = make_project(config(shot_of("act", guide=True)), folder="noov")
    project = Project.load(root)
    written = make_inputs(project, project_shots(project, CATALOG), guide=True, out=lambda line: None, render=stub_render(root))
    assert "overlay.png" not in [p.name for p in written]
