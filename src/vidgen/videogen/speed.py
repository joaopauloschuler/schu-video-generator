"""Speed numbers of a take, for picking takes whose speeds meet at a join (``vidgen generate takes``).

:func:`measure_speed` decodes the clip once and, for each step between neighbouring frames, measures

- **diff**: the mean absolute RGB difference (0-255) at the clip's own size: how much the picture
  changes (her and the camera together);
- **camera**: the median motion of the picture's left and right thirds (the background) in pixels
  per frame at the clip's width: a Lucas-Kanade estimate per 16 px block of the grey picture at
  :data:`CAMERA_WIDTH` px wide, scaled up. On the speed test's 24 takes it read 1.1-1.3 times the
  OpenCV Farneback median the test used (lower only on clips that cut to another place).

From those it keeps the means over the **first second** (the 24 steps from the step into the
first new frame: frame 1 of a clip that starts from one picture, frame N of a ``continue_frames:
N`` clip) and the **last second**, and the step into the first new frame against the clip's median
step (a pop there). :func:`speed_lines` prints them and, for a chained shot, how far the take's
first second is from the last second of the take it continues. Nothing here picks a take.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from vidgen.errors import VidgenError

#: Bumped when the numbers are measured another way (a take's stored numbers are then measured again).
SPEED_VERSION = 1
#: Width (px) of the grey picture the camera motion is measured on, and the block side (px).
CAMERA_WIDTH, CAMERA_BLOCK = 384, 16
#: Steps in a second at 24 fps (a clip at another rate uses its own).
WINDOW_FALLBACK = 24


def _smooth(picture: np.ndarray) -> np.ndarray:
    """``picture`` blurred with a 3x3 binomial kernel (edges repeated)."""
    p = np.pad(picture, 1, mode="edge")
    rows = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
    return (rows[:, :-2] + 2 * rows[:, 1:-1] + rows[:, 2:]) / 4


def block_motion(before: np.ndarray, after: np.ndarray, block: int = CAMERA_BLOCK) -> np.ndarray:
    """The motion (pixels) of each ``block`` x ``block`` square between two grey pictures of one size,
    by one Lucas-Kanade step; ``nan`` where the square has too little texture to tell."""
    a, b = _smooth(before), _smooth(after)
    mean = (a + b) / 2
    ix, iy = np.zeros_like(mean), np.zeros_like(mean)
    ix[:, 1:-1] = (mean[:, 2:] - mean[:, :-2]) / 2
    iy[1:-1] = (mean[2:] - mean[:-2]) / 2
    it = b - a
    rows, cols = mean.shape[0] // block, mean.shape[1] // block

    def sums(values: np.ndarray) -> np.ndarray:
        return values[:rows * block, :cols * block].reshape(rows, block, cols, block).sum(axis=(1, 3))

    xx, xy, yy, xt, yt = sums(ix * ix), sums(ix * iy), sums(iy * iy), -sums(ix * it), -sums(iy * it)
    det = xx * yy - xy * xy
    half = (xx + yy) / 2
    smallest = half - np.sqrt(np.maximum(half * half - det, 0.0))
    textured = smallest > 0.1 * block * block
    safe = np.where(textured, det, 1.0)
    u = np.where(textured, (yy * xt - xy * yt) / safe, np.nan)
    v = np.where(textured, (xx * yt - xy * xt) / safe, np.nan)
    return np.hypot(u, v)


def camera_step(before: np.ndarray, after: np.ndarray, scale: float) -> float:
    """The background's motion between two grey pictures: the median block motion of their left and
    right thirds, times ``scale`` (the clip's width over the pictures'); 0 when nothing is textured."""
    motion = block_motion(before, after)
    third = motion.shape[1] // 3
    sides = np.concatenate([motion[:, :third].ravel(), motion[:, motion.shape[1] - third:].ravel()])
    sides = sides[~np.isnan(sides)]
    return float(np.median(sides)) * scale if len(sides) else 0.0


def frame_steps(path: Path) -> tuple[list[float], list[float], float]:
    """Per step between neighbouring frames of the clip ``path``: the diff and the camera motion
    (see the module docstring), and the clip's frame rate."""
    import av

    diffs: list[float] = []
    cameras: list[float] = []
    try:
        with av.open(str(path)) as container:
            stream = container.streams.video[0]
            rate = float(stream.average_rate or stream.guessed_rate or WINDOW_FALLBACK)
            width, height = stream.codec_context.width, stream.codec_context.height
            small = (CAMERA_WIDTH, max(2 * CAMERA_BLOCK, round(height * CAMERA_WIDTH / width / 2) * 2))
            previous: tuple[np.ndarray, np.ndarray] | None = None
            for frame in container.decode(stream):
                rgb = frame.to_ndarray(format="rgb24").astype(np.int16)
                grey = frame.reformat(width=small[0], height=small[1], format="gray").to_ndarray().astype(np.float32)
                if previous is not None:
                    diffs.append(float(np.abs(rgb - previous[0]).mean()))
                    cameras.append(camera_step(previous[1], grey, width / small[0]))
                previous = (rgb, grey)
    except (av.error.FFmpegError, IndexError, OSError) as exc:
        raise VidgenError(f"cannot measure the speed of {path.name}: {exc}") from None
    return diffs, cameras, rate


def summarize(diffs: list[float], cameras: list[float], rate: float, overlap: int = 1) -> dict[str, Any]:
    """The take's speed record from its steps: the first second from the step into frame ``overlap``
    (the first new frame), the last second, and the step into that frame against the median step."""
    window = max(1, round(rate))
    if len(diffs) < overlap + 1:
        raise VidgenError(f"a clip of {len(diffs) + 1} frames is too short to measure (it starts from {overlap} given frames)")
    begin = overlap - 1

    def mean(values: list[float], start: int, stop: int | None) -> float:
        part = values[start:stop]
        return round(float(np.mean(part)), 3)

    return {
        "version": SPEED_VERSION, "overlap": overlap, "steps": len(diffs),
        "first": {"diff": mean(diffs, begin, begin + window), "camera": mean(cameras, begin, begin + window)},
        "last": {"diff": mean(diffs, -window, None), "camera": mean(cameras, -window, None)},
        "opening_step": round(diffs[begin], 3), "median_step": round(float(np.median(diffs)), 3),
    }


def measure_speed(path: Path, overlap: int = 1) -> dict[str, Any]:
    """The speed record of the clip ``path`` (see the module docstring); ``overlap``: the frames it
    starts from (1: one picture; N: ``continue_frames: N``)."""
    diffs, cameras, rate = frame_steps(path)
    return summarize(diffs, cameras, rate, overlap)


def speed_text(speed: dict[str, Any]) -> str:
    """``first second diff 4.07, camera 0.86 px/frame; last second diff 3.89, camera 0.83; step into frame 9: 5.7 (median 4.0)``."""
    first, last = speed["first"], speed["last"]
    return (f"first second diff {first['diff']:.2f}, camera {first['camera']:.2f} px/frame; last second diff {last['diff']:.2f}, camera {last['camera']:.2f}; "
            f"step into frame {speed['overlap']}: {speed['opening_step']:.1f} (median {speed['median_step']:.1f})")


def join_text(speed: dict[str, Any], before: dict[str, Any], source: str) -> str:
    """How far this take's first second is from the last second of ``before`` (the take it continues, named ``source``)."""
    first, last = speed["first"], before["last"]

    def ratio(a: float, b: float) -> str:
        return f"{a / b:.2f}x" if b > 1e-6 else "-"

    return (f"against {source} (last second diff {last['diff']:.2f}, camera {last['camera']:.2f}): "
            f"diff {abs(first['diff'] - last['diff']):.2f} apart ({ratio(first['diff'], last['diff'])}), "
            f"camera {abs(first['camera'] - last['camera']):.2f} apart ({ratio(first['camera'], last['camera'])})")


__all__ = ["SPEED_VERSION", "block_motion", "camera_step", "frame_steps", "join_text", "measure_speed", "speed_text", "summarize"]
