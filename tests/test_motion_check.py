"""``vidgen motion check``: the checks on synthetic frames (no ffmpeg), the
thresholds, the score's events, and the command on tiny encoded clips."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from vidgen import cli
from vidgen import motion_check as mc
from vidgen.errors import VidgenError
from vidgen.project import Project

W, H, FPS = 80, 40, 30
TH = mc.Thresholds()


def scene(t: int) -> np.ndarray:
    """A frame that moves a little every frame: a slow colour wave and a dot drifting right."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    f = np.empty((H, W, 3), np.float32)
    f[..., 0] = 0.3 + 0.2 * np.sin(x / 12 + t * 0.05)
    f[..., 1] = 0.35 + 0.1 * np.cos(y / 9)
    f[..., 2] = 0.45
    f[(x - (10 + t % 60)) ** 2 + (y - 30) ** 2 < 16] = 0.9
    return f


def u8(frames: list[np.ndarray]) -> Iterator[np.ndarray]:
    return (np.clip(f * 255, 0, 255).astype(np.uint8) for f in frames)


def check(frames: list[np.ndarray], cuts: tuple[int, ...] = (), hits: list[float] | None = None,
          th: mc.Thresholds = TH, fps: float = FPS, loop: bool = False) -> list[mc.Finding]:
    """The findings of ``frames`` (0..1 floats) as one video, scenes cut at ``cuts``."""
    feats = mc.measure([u8(frames)])
    edges = [0, *cuts, len(frames)]
    scenes = [mc.SceneSpan(f"s{k}", a, b) for k, (a, b) in enumerate(zip(edges, edges[1:]))]
    source = mc.Source("test", [mc.Segment(Path("x.mp4"))], fps, scenes, np.array(hits or [], float))
    return mc.find_faults(feats, source, th, loop=loop)[0]


def kinds(found: list[mc.Finding]) -> list[tuple[str, str, int]]:
    return [(f.kind, f.severity, f.frame) for f in found]


def clean(n: int = 90) -> list[np.ndarray]:
    return [scene(t) for t in range(n)]


# ----- the checks -----------------------------------------------------------------------------------


def test_clean_motion_has_no_findings() -> None:
    assert check(clean()) == []


def test_black_frames_inside_a_scene_are_an_error_at_a_cut_info_and_at_the_ends_nothing() -> None:
    frames = clean()
    for t in range(40, 60):  # the Parallel Space v7 bug: 20 black frames from a NaN in a shader
        frames[t] = np.zeros_like(frames[t])
    (found,) = check(frames, cuts=(30,))
    assert (found.kind, found.severity, found.frame, found.end, found.scene) == ("blank", "error", 40, 59, "s1")
    assert found.message.startswith("20 black frames inside the scene") and found.time == pytest.approx(40 / FPS)
    assert kinds(check(frames, cuts=(40,))) == [("blank", "info", 40)]  # a cut to black
    white = clean()
    white[50] = np.ones_like(white[50])
    assert kinds(check(white)) == [("blank", "error", 50)] and "1 white frame" in check(white)[0].message
    ends = clean()
    for t in [*range(0, 10), *range(80, 90)]:  # starts and ends on black
        ends[t] = np.zeros_like(ends[t])
    assert check(ends) == []


def test_a_fade_to_black_is_info_only_when_long() -> None:
    frames = clean(150)
    for t in range(40, 150):
        frames[t] = frames[t] * max(0.0, 1 - (t - 40) / 15) if t < 55 or t >= 110 else np.zeros_like(frames[t])
    for t in range(110, 125):
        frames[t] = scene(t) * (t - 110) / 15
    (found,) = check(frames)
    assert (found.kind, found.severity) == ("blank", "info") and "reached by a fade" in found.message
    assert check(frames, th=mc.Thresholds(dark_seconds=5.0)) == []


def test_one_frame_flash_and_drop_out_are_warnings_and_on_a_hit_info() -> None:
    frames = clean()
    frames[30] = frames[30] * 1.5
    frames[60] = frames[60] * 0.5
    found = check(frames)
    assert kinds(found) == [("flash", "warning", 30), ("flash", "warning", 60)]
    assert "1-frame flash" in found[0].message and "1-frame drop-out" in found[1].message
    on_hit = check(frames, hits=[29.6, 59.0])
    assert kinds(on_hit) == [("flash", "info", 30), ("flash", "info", 60)] and "on a hit or note" in on_hit[0].message
    assert kinds(check(frames, hits=[25.0, 62.0])) == [("flash", "warning", 30), ("flash", "warning", 60)]  # too far from them
    two = clean()
    two[30], two[31] = two[30] * 1.5, two[31] * 1.5
    assert kinds(check(two)) == [("flash", "warning", 30)] and "2-frame flash" in check(two)[0].message


def test_flicker_is_a_warning_and_the_same_on_the_beat_is_info() -> None:
    frames = [scene(t) * (0.8 if 20 <= t < 70 and t % 2 else 1.0) for t in range(90)]
    (found,) = check(frames)
    assert (found.kind, found.severity) == ("flicker", "warning") and "the whole frame" in found.message
    assert 18 <= found.frame <= 22 and 67 <= found.end <= 71
    hits = [float(t) for t in range(20, 70) if t % 2 == 0]  # a peak on every hit: beat-locked pulses
    (locked,) = check(frames, hits=hits)
    assert (locked.kind, locked.severity) == ("flicker", "info") and locked.message.startswith("beat-locked pulses")


def test_kick_pulses_that_decay_are_not_flicker() -> None:
    gains = [1.3, 1.2, 1.12, 1.06, 1.02]
    frames = [scene(t) * (gains[(t - 5) % 13] if t >= 5 and (t - 5) % 13 < 5 else 1.0) for t in range(120)]
    assert check(frames) == []


def test_local_flicker_names_the_blocks() -> None:
    frames = clean()
    for t in range(20, 70, 2):  # a lamp of 2 x 2 blocks
        frames[t] = frames[t].copy()
        frames[t][0:20, 50:70] *= 0.8
    (found,) = check(frames)
    assert (found.kind, found.severity) == ("flicker", "warning") and "flicker in 4 blocks" in found.message


def test_a_region_appearing_for_one_or_two_frames_pops_and_moving_things_do_not() -> None:
    for width in (1, 2):
        frames = clean()
        for t in range(40, 40 + width):
            frames[t] = frames[t].copy()
            frames[t][0:10, 10:30] = 1.0
        (found,) = check(frames)
        assert (found.kind, found.severity, found.frame, found.end) == ("pop", "warning", 40, 39 + width)
        assert f"appear for {width} frame(s)" in found.message and found.box == (0.125, 0.0, 0.375, 0.25)
    small = clean()
    small[40] = small[40].copy()
    small[40][0:10, 10:20] = 1.0
    assert kinds(check(small)) == [("pop", "info", 40)] and "small" in check(small)[0].message
    moving = clean()
    for t in range(30, 60):  # a bright square crossing the frame one block a frame
        moving[t] = moving[t].copy()
        x = 10 * (t - 30) % W
        moving[t][0:10, x : x + 10] = 1.0
    assert [f for f in check(moving) if f.kind == "pop"] == []


def test_a_wheel_turning_half_a_spoke_a_frame_strobes() -> None:
    frames = clean()
    y, x = np.mgrid[0:40, 0:40]
    for t in range(20, 70):
        angle = np.arctan2(y - 20, x - 20) + t * np.pi / 6
        frames[t] = frames[t].copy()
        frames[t][0:40, 0:40] = (np.sin(6 * angle) > 0)[..., None] * 0.9
    (found,) = check(frames)
    assert (found.kind, found.severity) == ("strobe", "warning") and found.box is not None
    assert 18 <= found.frame <= 23 and 66 <= found.end <= 70


def flashing(frames: list[np.ndarray], fps: float = FPS, **kwargs: Any) -> list[mc.Finding]:
    return [f for f in check(frames, fps=fps, **kwargs) if f.kind == "flashing"]


def lit_for(t: int, rate: float, fps: float = FPS) -> bool:
    """Whether a light flashing ``rate`` times a second is on at frame ``t`` (half of each period)."""
    return (t * rate / fps) % 1 < 0.5


def flash_over(share: np.ndarray | float, rate: float, fps: float = FPS, seconds: float = 2) -> list[np.ndarray]:
    """Grey frames whose light goes from 0.1 to 0.7 (gamma values) ``rate`` times a second where ``share`` is 1."""
    lamp = np.broadcast_to(np.asarray(share, np.float32), (H, W))[..., None]
    return [np.repeat(0.1 + 0.6 * lamp * lit_for(t, rate, fps), 3, axis=2) for t in range(round(seconds * fps))]


def block_area(count: int) -> np.ndarray:
    """The first ``count`` of the frame's 32 blocks, row by row."""
    return np.kron((np.arange(32) < count).reshape(4, 8), np.ones((10, 10)))


@pytest.mark.parametrize("fps", [30, 10])
def test_five_flashes_a_second_are_an_error_and_three_are_not(fps: int) -> None:
    (found,) = flashing(flash_over(1, 5, fps), fps)
    assert (found.kind, found.severity, found.value, found.box) == ("flashing", "error", 5, (0, 0, 1, 1))
    assert found.message.startswith("5 flashes in a second over 100% of the frame: can trigger seizures")
    assert found.frame == round(fps / 10) and found.end >= 1.7 * fps  # from the first change of light
    assert flashing(flash_over(1, 3, fps), fps) == []


def test_flashing_is_found_on_the_beat_across_cuts_and_beside_other_findings() -> None:
    frames = [scene(t) * (2.0 if lit_for(t, 5) else 0.6) for t in range(90)]  # over a moving picture
    alone = flashing(frames)
    assert [f.severity for f in alone] == ["error"]
    assert flashing(frames, hits=[float(t) for t in range(0, 90, 6)]) == alone
    assert [(f.frame, f.end) for f in flashing(frames, cuts=(20, 40, 60))] == [(alone[0].frame, alone[0].end)]
    from_its_cut = flashing([*flash_over(0, 5), *flash_over(1, 5)], cuts=(60,))
    assert [(f.frame, f.scene) for f in from_its_cut] == [(60, "s1")]
    every_other = [scene(t) * (2.0 if t % 2 else 0.6) for t in range(60)]
    assert {"flicker", "flashing"} <= {f.kind for f in check(every_other)} and flashing(every_other)[0].value == 15


def test_flashes_with_ramps_of_three_frames_count_at_every_strength() -> None:
    strength = np.linspace(0.4, 1, W, dtype=np.float32)[None, :, None]  # a flash weaker towards the left
    frames = [np.ones((H, W, 3), np.float32) * strength * abs((t % 6) - 3) / 3 for t in range(60)]
    (found,) = flashing(frames)
    assert found.value == 5 and found.box == (0, 0, 1, 1)


def test_flashing_needs_a_quarter_of_the_frame_going_the_same_way() -> None:
    (found,) = flashing(flash_over(block_area(10), 5))
    assert "over 31% of the frame" in found.message and found.box == (0, 0, 1, 0.5)
    assert flashing(flash_over(block_area(6), 5)) == []
    left = np.arange(W) < W / 2
    sides = [np.where((left if lit_for(t, 5) else ~left)[None, :, None], 0.7, 0.1) * np.ones((H, W, 3)) for t in range(60)]
    assert [f.value for f in flashing(sides)] == [5]  # left and right in turn: the whole frame's light stays the same


def test_parts_flashing_a_frame_apart_flash_together_and_in_turn_they_do_not() -> None:
    lamps = [block_area(5), np.roll(block_area(5), 10, axis=0)]  # 16% of the frame each, one below the other
    for lag, count in ((1, 1), (3, 0)):  # a period is 6 frames
        frames = [np.repeat((0.1 + 0.6 * sum(lamp * lit_for(t + k * lag, 5) for k, lamp in enumerate(lamps)))[..., None], 3, axis=2) for t in range(60)]
        assert len(flashing(frames)) == count, lag


@pytest.mark.parametrize("fps", [24, 25, 30, 59.94])
def test_three_and_a_half_flashes_a_second_are_too_many_and_three_are_not(fps: float) -> None:
    (found,) = flashing(flash_over(1, 3.5, fps), fps)
    assert found.value >= 3.5 and "flashes in a second" in found.message
    assert flashing(flash_over(1, 3, fps, seconds=20), fps) == []


@pytest.mark.parametrize("fps", [30, 60])
def test_one_frame_flashes_over_a_moving_picture_are_found(fps: int) -> None:
    x = np.arange(W) + 25 * np.arange(H)[:, None]
    moving = [np.repeat((0.35 + 0.3 * np.sin(x / 9 + t * 6 / fps))[..., None], 3, axis=2) for t in range(2 * fps)]
    frames = [np.full_like(f, 0.95) if int(t * 4 / fps) != int((t - 1) * 4 / fps) else f for t, f in enumerate(moving)]
    assert [f.value >= 4 for f in flashing(frames, fps)] == [True]
    assert flashing(moving, fps) == []


def test_opposite_quarters_flashing_in_turn_are_flashing() -> None:
    quarters = np.kron(np.eye(2), np.ones((H // 2, W // 2)))
    frames = [np.repeat((0.1 + 0.6 * (quarters if lit_for(t, 5) else 1 - quarters))[..., None], 3, axis=2) for t in range(60)]
    assert [f.value for f in flashing(frames)] == [5]


def test_bright_levels_are_not_flashing() -> None:
    assert flashing([np.full((H, W, 3), 1.0 if lit_for(t, 5) else 0.92) for t in range(60)]) == []  # linear 1.0 and 0.83
    assert len(flashing([np.full((H, W, 3), 1.0 if lit_for(t, 5) else 0.85) for t in range(60)])) == 1  # 1.0 and 0.69


@pytest.mark.parametrize("rate", [4, 10])
@pytest.mark.parametrize("period", [20, 40])
def test_moving_stripes_are_not_flashing(rate: int, period: int) -> None:
    x = np.arange(W)
    frames = [np.where((x / period - t * rate / FPS) % 1 < 0.5, 0.8, 0.1)[None, :, None] * np.ones((H, W, 3)) for t in range(60)]
    assert flashing(frames) == []


@pytest.mark.parametrize("period", [15, 30])
def test_moving_stripes_that_fall_in_step_with_the_blocks_are_not_flashing(period: int) -> None:
    x = np.arange(160)  # every second or third block sees the same edge at the same moment
    for rate in (4, 6):
        frames = [np.where((x / period - t * rate / FPS) % 1 < 0.5, 0.9, 0.1)[None, :, None] * np.ones((90, 160, 3)) for t in range(45)]
        assert flashing(frames) == [], rate


@pytest.mark.parametrize("speed", [5, 20])
def test_a_pan_over_light_and_dark_patches_is_not_flashing(speed: int) -> None:
    patches = np.kron(np.random.default_rng(3).random((4, 64)), np.ones((10, 10)))[..., None]
    assert flashing([np.repeat(np.roll(patches, -speed * t, axis=1)[:, :W], 3, axis=2) for t in range(60)]) == []


def test_flashing_follows_its_thresholds_and_needs_enough_frames() -> None:
    frames = flash_over(1, 5)
    for setting in ("flashes_per_second=5", "flashing_area=1.1", "flashing_step=0.6", "flashing_dark=0"):
        assert flashing(frames, th=TH.with_overrides([setting])) == [], setting
    assert len(flashing(frames[:27])) == 1  # a video shorter than a second
    assert flashing(frames[:15]) == [] and flashing(frames[:1]) == []
    assert flashing([np.full((H, W, 3), 0.7 * (t % 2)) for t in range(14)], fps=7) == []
    assert mc.check_flashing(mc.measure([u8([f[:8] for f in frames])]), TH, FPS) == ([], None)  # lower than one block


def test_a_threshold_that_is_not_a_number_is_refused() -> None:
    for setting in ("flashing_area=nan", "flashes_per_second=3.5", "flashing_step=-1"):
        with pytest.raises(VidgenError, match="--threshold"):
            TH.with_overrides([setting])
    assert flashing(flash_over(1, 5), th=TH.with_overrides(["flashing_area=inf"])) == []


def test_two_bursts_of_flashes_are_two_findings_with_their_own_place() -> None:
    right = 1 - block_area(32) * (np.arange(W) < W / 2)
    dark = flash_over(0, 5, seconds=1)
    found = flashing([*flash_over(1, 5), *dark, *flash_over(right, 10)])
    assert [(f.value, f.box) for f in found] == [(5, (0, 0, 1, 1)), (10, (0.5, 0, 1, 1))]


def most_flashing(frames: list[np.ndarray], fps: float = FPS, loop: bool = False) -> float | None:
    return mc.check_flashing(mc.measure([u8(frames)]), TH, fps, loop)[1]


def test_the_most_flashing_is_measured_under_the_limit_too() -> None:
    assert most_flashing(flash_over(1, 5)) == 5 and most_flashing(flash_over(1, 2)) == 2
    assert most_flashing(clean()) == 0 and most_flashing(clean(1)) == 0
    assert most_flashing(flash_over(1, 2, fps=7), fps=7) is None


def test_flashes_that_only_add_up_across_a_loops_join_are_found_with_loop() -> None:
    dark = flash_over(0, 5, seconds=2)
    lamp = flash_over(1, 5, seconds=0.4)  # two flashes: on for 3 frames, off for 3
    frames = [*lamp, *dark, *lamp]
    assert flashing(frames) == [] and most_flashing(frames) == 2
    (found,) = flashing(frames, loop=True)
    # from the first flash of the end (frame 72) to the last fall of the start (frame 9, after the 84 frames)
    assert (found.value, found.frame, found.end, found.severity) == (4, 72, 84 + 9, "error") and "across the loop's join" in found.message
    assert found.time == pytest.approx(72 / FPS)
    assert most_flashing(frames, loop=True) == 4


def test_flashing_at_the_start_is_not_found_again_at_the_end_of_a_loop() -> None:
    frames = [*flash_over(0, 5, seconds=0.2), *flash_over(1, 5), *flash_over(0, 5)]
    assert flashing(frames, loop=True) == flashing(frames) and len(flashing(frames)) == 1


def test_flashing_that_runs_over_the_join_into_the_start_is_one_finding() -> None:
    dark, half = flash_over(0, 5), np.repeat([[1.0, 0.0]], W // 2, axis=1)
    frames = [*flash_over(1, 5, seconds=3), *dark, *flash_over(half, 5, seconds=0.4)]
    n = len(frames)
    (alone,) = flashing(frames)
    (found,) = flashing(frames, loop=True)
    assert (found.frame, found.end, found.value, found.box) == (150, n + alone.end, 5, (0, 0, 1, 1))
    # a burst of its own in the middle stays apart
    frames = [*flash_over(1, 5), *dark, *flash_over(1, 10), *dark, *flash_over(1, 5, seconds=0.4)]
    assert [(f.frame, f.value) for f in flashing(frames, loop=True)] == [(120, 10), (240, 5)]


def test_a_loop_shorter_than_a_second_flashes_as_often_as_it_repeats() -> None:
    frames = flash_over(1, 5, seconds=0.4)
    assert flashing(frames) == [] and most_flashing(frames, loop=True) == 5
    (found,) = flashing(frames, loop=True)
    assert 0 <= found.frame < 12 and found.end == found.frame + 11


def test_a_loop_jumps_when_its_ends_do_not_meet() -> None:
    def wave(t: int, period: int) -> np.ndarray:
        x = np.arange(W, dtype=np.float32) + W * t / period
        return np.broadcast_to((0.5 + 0.3 * np.sin(2 * np.pi * x / W))[None, :, None], (H, W, 3))

    even = [wave(t, 90) for t in range(90)]
    assert check(even, loop=True) == []
    cut_short = even[:60]
    assert check(cut_short) == []
    (found,) = check(cut_short, loop=True)
    assert (found.kind, found.severity, found.frame, found.end, found.scene) == ("loop_jump", "warning", 59, 60, "s0")
    # a cut near the join does not count as the usual change
    assert "loop_jump" in {f.kind for f in check([*cut_short, *clean(10)], cuts=(60,), loop=True)}
    assert check(cut_short, th=TH.with_overrides(["loop_jump=0.9"]), loop=True) == []
    assert check(even[:1], loop=True) == []


def test_frozen_stretches_are_info_and_a_cut_splits_them() -> None:
    frames = [scene(min(t, 30)) if t < 90 else scene(t) for t in range(120)]
    (found,) = check(frames)
    assert (found.kind, found.severity, found.frame, found.end) == ("frozen", "info", 30, 89)
    assert found.message == "60 frames without visible change (2.0 s)"
    assert check(frames, th=mc.Thresholds(frozen_seconds=2.5)) == []
    split = check(frames, cuts=(60,), th=mc.Thresholds(frozen_seconds=0.9))
    assert [(f.frame, f.end, f.scene) for f in split if f.kind == "frozen"] == [(30, 59, "s0"), (60, 89, "s1")]


def test_a_brightness_jump_at_a_cut_is_info() -> None:
    frames = [scene(t) * (0.25 if t >= 45 else 1.0) for t in range(90)]
    (found,) = check(frames, cuts=(45,))
    assert (found.kind, found.severity, found.frame, found.scene) == ("cut_jump", "info", 45, "s1")
    assert "darker" in found.message
    assert check(frames, cuts=(45,), th=mc.Thresholds(cut_luma=0.5, cut_hist=2.1)) == []


# ----- dark pictures (Step 369): the finer picture of dark frames --------------------------------------

DW, DH = 4 * W, 4 * H  # the finer picture; the 160 px one is its 4 x 4 area mean (80 x 40, as above)


def sky(t: int, drift: float = 0.3, n: int = 300, seed: int = 1, flux: np.ndarray | None = None) -> np.ndarray:
    """A finer picture (DH x DW, 0..1) of point stars, each spread over 2 x 2 pixels by its
    sub-pixel place (anti-aliased: its light stays the same as it drifts ``drift`` px a frame)."""
    r = np.random.default_rng(seed)
    x, y, b = (r.uniform(2, DW - 3, n) + drift * t) % (DW - 3), r.uniform(2, DH - 3, n), r.uniform(0.3, 0.9, n)
    b = b * flux if flux is not None else b
    img = np.zeros((DH, DW), np.float32)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    for dy, wy in ((0, 1 - fy), (1, fy)):
        for dx, wx in ((0, 1 - fx), (1, fx)):
            np.add.at(img, (y0 + dy, x0 + dx), b * wy * wx)
    return img


def disc(img: np.ndarray, cx: float, cy: float, r: float, value: float = 0.6) -> np.ndarray:
    y, x = np.mgrid[0:DH, 0:DW]
    out = img.copy()
    out[(x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 < r * r] = value
    return out


def pair(fine: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(160 px frame, finer)`` as ffmpeg pipes them: uint8 RGB, the small one the area mean."""
    grey = np.clip(fine, 0, 1)
    small = grey.reshape(H, 4, W, 4).sum(axis=3).sum(axis=1) / 16
    return tuple(np.repeat((np.clip(g * 255, 0, 255).astype(np.uint8))[..., None], 3, axis=2) for g in (small, grey))  # type: ignore[return-value]


def lit(t: int) -> np.ndarray:
    return np.repeat(np.repeat(scene(t).mean(axis=2), 4, axis=0), 4, axis=1)


def check_fine(frames: list[np.ndarray] | mc.Features, cuts: tuple[int, ...] = (), th: mc.Thresholds = TH, subject: tuple[str, ...] = (),
               plain: bool = False) -> list[mc.Finding]:
    """The findings of finer pictures (grey, 0..1; or their measured features) as one video;
    ``plain``: the 160 px frames only (before Step 369)."""
    feats = frames if isinstance(frames, mc.Features) else mc.measure([iter([pair(f)[0] if plain else pair(f) for f in frames])], th)
    edges = [0, *cuts, feats.count]
    scenes = [mc.SceneSpan(f"s{k}", a, b) for k, (a, b) in enumerate(zip(edges, edges[1:]))]
    return mc.find_faults(feats, mc.Source("test", [mc.Segment(Path("x.mp4"))], FPS, scenes), th, subject)[0]


def test_a_star_field_is_not_blank_and_black_frames_in_it_are() -> None:
    frames = [lit(t) if t < 30 or t >= 90 else np.zeros((DH, DW), np.float32) if 60 <= t < 65 else sky(t) for t in range(120)]
    before = check_fine(frames, cuts=(30, 90), plain=True)  # at 160 px the stars are a uniform black: a blank shot
    assert ("blank", "info", 30) in kinds(before) and "60 black frames at a cut" in before[0].message
    found = check_fine(frames, cuts=(30, 90))
    assert kinds(found) == [("blank", "error", 60), ("cut_jump", "info", 30), ("cut_jump", "info", 90)]
    assert found[0].message.startswith("5 black frames inside the scene (entered from a star field of") and found[0].end == 64
    feats = mc.measure([iter([pair(sky(0))])])
    assert feats.detail[0] and feats.stars[0] >= 250 and feats.subject[0] == 0 and feats.spread[0] < TH.blank_std


def test_a_slow_drift_of_stars_is_not_frozen_and_held_stars_are() -> None:
    drift = [lit(t) for t in range(5)] + [disc(sky(t, drift=0.1), 160, 80, 20) for t in range(50)] + [lit(t) for t in range(5)]
    assert [(f.kind, f.frame) for f in check_fine(drift, plain=True)] == [("frozen", 5)]  # 1/40 px a frame at 160 px: no change
    assert [f for f in check_fine(drift) if f.kind == "frozen"] == []
    held = [lit(t) for t in range(5)] + [disc(sky(0), 160, 80, 20)] * 50 + [lit(t) for t in range(5)]
    assert [(f.kind, f.frame, f.end) for f in check_fine(held) if f.kind == "frozen"] == [("frozen", 5, 54)]


def test_a_subject_that_vanishes_for_a_few_frames_is_an_error() -> None:
    frames = mc.measure([iter([pair(sky(t) if 30 <= t < 33 else disc(sky(t), 160 + t, 80, 20)) for t in range(60)])])
    (found,) = check_fine(frames)
    assert (found.kind, found.severity, found.frame, found.end) == ("blank", "error", 30, 32)
    assert found.message.startswith("3 frames of stars only inside the scene: a subject over 2.")
    assert check_fine(frames, cuts=(30, 33)) == []  # cut to a shot of the stars and back


def test_a_disc_clipped_to_white_is_over_exposed() -> None:
    frames = [disc(sky(t), 160 + t, 80, 30, 1.0) for t in range(60)]
    (found,) = check_fine(frames)
    assert (found.kind, found.severity, found.frame, found.end) == ("clipped", "warning", 0, 59) and "5.5% of a dark frame" in found.message
    assert check_fine([disc(sky(t), 160 + t, 80, 10, 1.0) for t in range(60)]) == []


def test_stars_that_jump_in_brightness_shimmer_and_twinkling_does_not() -> None:
    r = np.random.default_rng(7)
    aliased = [sky(t, flux=r.choice([0.35, 1.0], 300)) for t in range(40)]  # each star's light from frame to frame
    (found,) = check_fine(aliased)
    assert (found.kind, found.severity) == ("shimmer", "warning") and found.frame <= 2 and found.end >= 37
    phase = np.random.default_rng(3).uniform(0, 6.3, 300)
    twinkle = [sky(t, flux=0.75 + 0.25 * np.sin(2 * np.pi * 1.5 * t / FPS + phase)) for t in range(40)]
    assert check_fine(twinkle) == []
    fast = [sky(t, drift=3.0) for t in range(40)]  # 3 px a frame is still found again
    assert check_fine(fast) == []


def _zoom(t: int, n: int = 600, seed: int = 2) -> np.ndarray:
    """Stars flying out from the middle (a fly-through, a warp): each its own way, 4 % farther a frame,
    drawn as short streaks along their motion (anti-aliased, the same light every frame)."""
    r = np.random.default_rng(seed)
    ang, rad, b = r.uniform(0, 2 * np.pi, n), r.uniform(4, 0.5 * DW, n), r.uniform(0.3, 0.9, n)
    rad = 4 + (rad - 4) * 1.04 ** (t % 25) % (0.5 * DW)
    img = np.zeros((DH, DW), np.float32)
    for k in range(6):  # a streak of 6 samples, 1.5 px apart
        x, y = DW / 2 + (rad - 1.5 * k) * np.cos(ang), DH / 2 + (rad - 1.5 * k) * np.sin(ang)
        ok = (x >= 0) & (x < DW - 1) & (y >= 0) & (y < DH - 1)
        x0, y0, fx, fy = np.floor(x[ok]).astype(int), np.floor(y[ok]).astype(int), x[ok] % 1, y[ok] % 1
        for dy, wy in ((0, 1 - fy), (1, fy)):
            for dx, wx in ((0, 1 - fx), (1, fx)):
                np.add.at(img, (y0 + dy, x0 + dx), b[ok] * wy * wx / 2)
    return img


def test_a_pan_and_a_warp_are_not_shimmer_and_aliasing_in_a_pan_is() -> None:
    """Step 378: stars are followed across a pan (the shift most bright stars share is taken out), and
    streaks flying out each their own way are not point stars that shimmer (Steps 373, 375, 376: false
    warnings on a fly-by's pan, a warp and an 8 fps draft)."""
    pan = [sky(t, drift=12.0) for t in range(40)]  # 12 px a frame: three times the 4 px a star is looked for in
    assert check_fine(pan) == []
    r = np.random.default_rng(7)
    aliased = [sky(t, drift=12.0, flux=r.choice([0.35, 1.0], 300)) for t in range(40)]
    assert [f.kind for f in check_fine(aliased)] == ["shimmer"]
    assert check_fine([_zoom(t) for t in range(40)]) == []


def test_a_dark_gradient_in_flat_steps_is_banding() -> None:
    x = np.arange(DW, dtype=np.float32)
    ramp = np.where(x < DW / 2, 0.0, (4 + 26 * (x - DW / 2) / (DW / 2)) / 255)  # 26 codes over 160 px: steps of 6 px
    steps = np.round(ramp * 255) / 255
    frames = [np.tile(steps, (DH, 1)) for _ in range(40)]
    found = [f for f in check_fine(frames) if f.kind == "banding"]
    assert [(f.severity, f.frame, f.end) for f in found] == [("info", 0, 39)] and "dark gradient in flat steps" in found[0].message
    noise = np.random.default_rng(0)
    grain = [np.tile(ramp, (DH, 1)) + noise.uniform(-3, 3, (DH, DW)).astype(np.float32) / 255 for _ in range(40)]
    assert [f for f in check_fine(grain) if f.kind == "banding"] == []


def test_a_nearly_empty_frame_is_info() -> None:
    tiny = [disc(np.zeros((DH, DW), np.float32), 100 + t, 80, 4, 0.8) for t in range(60)]
    (found,) = check_fine(tiny)
    assert (found.kind, found.severity, found.frame, found.end) == ("empty", "info", 0, 59) and "nearly empty for 2.0 s" in found.message


def test_a_subject_lost_in_the_dark_where_one_is_expected() -> None:
    frames = mc.measure([iter([pair(disc(sky(t), 160 + t, 80, 20)) for t in range(30)] + [pair(sky(t)) for t in range(30, 90)])])
    assert check_fine(frames, cuts=(30,)) == []  # a shot of stars: nothing is expected in it
    (lost,) = check_fine(frames, cuts=(30,), subject=("s1",))
    assert (lost.kind, lost.severity, lost.frame, lost.end, lost.scene) == ("lost", "warning", 30, 89, "s1")
    assert lost.message.startswith("subject lost in the dark for 2.0 s: only stars (about")
    assert kinds(check_fine(frames, cuts=(30,), subject=("all",))) == [("lost", "warning", 30)]
    source = mc.Source("test", [mc.Segment(Path("x.mp4"))], FPS, [mc.SceneSpan("orbit", 0, 30), mc.SceneSpan("flyby", 30, 90)])
    with pytest.raises(VidgenError, match="--subject flyb: no such scene \\(did you mean 'flyby'\\?\\)"):
        mc.run_check(source, TH, None, ["flyb"])


def test_the_new_thresholds_are_documented_and_turn_off() -> None:
    assert TH.detail_width == 640 and TH.with_overrides(["detail_width=0"]).detail_width == 0
    frames = [lit(t) if t < 30 or t >= 90 else sky(t) for t in range(120)]
    items = [pair(f) for f in frames]
    feats = mc.measure([iter([i[0] for i in items])])
    assert not feats.detail.any() and np.isnan(feats.stars).all()  # no finer picture: as before Step 369


# ----- thresholds, events ----------------------------------------------------------------------------


def test_thresholds_are_set_by_name() -> None:
    th = TH.with_overrides(["flash=0.2", "frozen-seconds=3", "pop_blocks=4"])
    assert (th.flash, th.frozen_seconds, th.pop_blocks) == (0.2, 3.0, 4) and isinstance(th.pop_blocks, int)
    assert th.to_json()["flash"] == 0.2 and TH.flash == 0.08
    with pytest.raises(VidgenError, match="did you mean 'flash'"):
        TH.with_overrides(["flsh=1"])
    with pytest.raises(VidgenError, match="not a whole number"):
        TH.with_overrides(["pop_blocks=1.5"])
    with pytest.raises(VidgenError, match="expected NAME=VALUE"):
        TH.with_overrides(["flash"])


def test_music_events_are_the_scores_hits_and_notes_in_video_time(make_project: Callable[..., Path]) -> None:
    data = {"title": "T", "music": {"source": "tidewater", "start": 50.0},
            "scenes": [{"id": "a", "type": "text_card", "params": {"text": "x"}, "duration": 3},
                       {"id": "b", "type": "text_card", "params": {"text": "y"}, "duration": 3}]}
    project = Project.load(make_project(data))
    times, name, notes = mc.music_events(project, {"a": 0.0, "b": 3.0}, {"a": 3.0, "b": 6.0})
    assert name == "tidewater" and notes == [] and len(times) > 20
    assert times.min() >= 0 and times.max() < 6 and np.all(np.diff(times) >= 0)
    # tidewater loops (53.3 s): starting 50 s in, its first bar comes round again 3.3 s into the video
    from vidgen.studio import load_music_score
    from vidgen.studio.templates import TEMPLATE_DIR

    length = load_music_score(TEMPLATE_DIR / "tidewater.yaml").seconds
    assert np.any(np.abs(times - (length - 50.0)) < 1e-6)


# ----- the command on encoded clips ------------------------------------------------------------------


def encode(path: Path, frames: list[np.ndarray]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv444p", str(path)]
    subprocess.run(command, input=b"".join(f.tobytes() for f in u8(frames)), check=True, capture_output=True)
    return path


def black_inside(n: int = 60, at: tuple[int, int] = (30, 36)) -> list[np.ndarray]:
    frames = clean(n)
    for t in range(*at):
        frames[t] = np.zeros_like(frames[t])
    return frames


def test_the_command_reports_a_file_with_strips(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    video = encode(tmp_path / "v.mp4", black_inside())
    code = cli.main(["motion", "check", str(video), "--out", str(tmp_path / "strips"), "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert code == 1 and doc["command"] == "motion" and doc["ok"] is False and doc["action"] == "check"
    assert (doc["frames"], doc["fps"], doc["size"], doc["scenes"], doc["hits"]) == (60, 30.0, [W, H], [], 0)
    (found,) = doc["findings"]
    assert (found["kind"], found["severity"], found["frame"], found["end_frame"], found["time"]) == ("blank", "error", 30, 35, 1.0)
    strip = Path(found["strip"])
    assert strip.name == "01_blank_0001.00s.png" and strip.is_file()
    from PIL import Image

    image = np.asarray(Image.open(strip).convert("L"), dtype=float)
    # 8 tiles (2 before, the first 2, the last 2, 2 after), 80 px each: tiles 3-6 are black, 1-2 and 7-8 not
    tiles = [image[30:60, 4 + k * 84 + 10 : 4 + k * 84 + 70].mean() for k in range(8)]
    assert all(v < 5 for v in tiles[2:6]) and all(v > 40 for v in tiles[:2] + tiles[6:])
    assert cli.main(["motion", "check", str(video), "--no-strips", "--fail-on", "never"]) == 0
    out = capsys.readouterr().out
    assert "error       1.00 s  frame     30  blank: 6 black frames inside the scene" in out and "strip:" not in out


def test_a_loops_strip_shows_the_last_and_the_first_frames(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    frames = [np.full((H, W, 3), 0.2 + 0.01 * t, np.float32) for t in range(40)]
    for f in frames:
        f[:, : W // 2] *= 0.5  # not a flat picture
    video = encode(tmp_path / "v.mp4", frames)
    command = ["motion", "check", str(video), "--out", str(tmp_path / "strips")]
    assert cli.main([*command, "--loop", "--json", "--fail-on", "warning"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["loop"] is True and doc["flashing"] == {
        "most": 1, "area": 0.25, "limit": 3, "text": "1 flash in a second over 25% of the frame (limit 3)"}
    (found,) = doc["findings"]
    assert (found["kind"], found["frame"], found["end_frame"]) == ("loop_jump", 39, 40)
    from PIL import Image

    image = np.asarray(Image.open(found["strip"]).convert("L"), dtype=float)
    tiles = [image[30:55, 4 + k * 84 + 50 : 4 + k * 84 + 70].mean() / 255 for k in range(4)]  # frames 38, 39, 0, 1
    assert tiles == pytest.approx([0.58, 0.59, 0.20, 0.21], abs=0.02)
    assert cli.main(command) == 0
    assert capsys.readouterr().out.rstrip().endswith("no findings\nmost flashing: 0.5 flashes in a second over 25% of the frame (limit 3)")


@pytest.mark.slow
def test_the_finer_picture_comes_from_the_same_decode(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    video = tmp_path / "stars.mp4"
    command = [shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{DW}x{DH}",
               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", str(video)]
    frames = [disc(sky(t), 160, 80, 20) if t < 8 else sky(t) for t in range(40)]
    subprocess.run(command, input=b"".join(pair(f)[1].tobytes() for f in frames), check=True, capture_output=True)
    plain = list(mc.decode_frames(video, 160))
    both = list(mc.decode_frames(video, 160, detail=640))
    assert len(plain) == len(both) == 40 and all(np.array_equal(a, b[0]) for a, b in zip(plain, both))  # the 160 px bytes unchanged
    assert plain[0].shape == (80, 160, 3) and both[0][1].shape == (DH, DW, 3)  # finer = the video's own 320 px
    assert all(isinstance(f, np.ndarray) for f in mc.decode_frames(video, 160, detail=160))  # not finer: none
    assert cli.main(["motion", "check", str(video), "--no-strips", "--json", "--subject", "all", "--fail-on", "never"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["dark_frames"] == 40 and doc["detail_size"] == [DW, DH] and doc["subject"] == ["all"]
    assert doc["thresholds"]["detail_width"] == 640 and [(f["kind"], f["frame"]) for f in doc["findings"]] == [("lost", 8)]
    assert cli.main(["motion", "check", str(video), "--subject", "orbit"]) == 1
    said = capsys.readouterr()
    assert "--subject orbit: no such scene; this video has no scenes: use all" in said.out + said.err


@pytest.mark.slow
def test_a_projects_video_and_scene_clips_name_the_scenes(make_project: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    data = {"title": "T", "output": "t",
            "scenes": [{"id": "one", "type": "text_card", "params": {"text": "x"}, "duration": 1},
                       {"id": "two", "type": "text_card", "params": {"text": "y"}, "duration": 1}]}
    root = make_project(data)
    with pytest.raises(VidgenError, match="nothing rendered at final quality"):
        mc.project_source(Project.load(root), False)
    final = root / "build" / "final"
    encode(final / "scenes" / "one.mp4", clean(30))
    encode(final / "scenes" / "two.mp4", black_inside(30, (10, 14)))
    for sid in ("one", "two"):
        (final / "timings" / f"{sid}.json").parent.mkdir(parents=True, exist_ok=True)
        (final / "timings" / f"{sid}.json").write_text(json.dumps({"scene": sid, "duration": 1.0}), encoding="utf-8")
    assert cli.main(["motion", "check", str(root), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["source"].endswith("(scene clips)") and [s["id"] for s in doc["scenes"]] == ["one", "two"]
    assert [(f["kind"], f["frame"], f["scene"]) for f in doc["findings"]] == [("blank", 40, "two")]
    assert Path(doc["findings"][0]["strip"]).parent == final / "motion"
    encode(root / "output" / "t.mp4", clean(30) + black_inside(30, (10, 14)))
    (final / "timings.json").write_text(json.dumps({"scenes": [{"id": "one", "start": 0.0, "duration": 1.0},
                                                               {"id": "two", "start": 1.0, "duration": 1.0}]}), encoding="utf-8")
    assert cli.main(["motion", "check", str(root), "--json", "--no-strips"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["source"].endswith("t.mp4") and [(f["kind"], f["frame"], f["scene"]) for f in doc["findings"]] == [("blank", 40, "two")]
    assert cli.main(["motion", "check", str(root), "--source", "nope"]) == 2
    assert yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))["output"] == "t"
