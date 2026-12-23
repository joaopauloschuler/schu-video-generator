"""The join starts every scene's picture where the pictures before it end, also where a scene's own
audio is longer than its picture (AAC comes in whole frames)."""

from __future__ import annotations

import shutil
from itertools import accumulate
from pathlib import Path

import av
import pytest

from vidgen.errors import VidgenError
from vidgen.render import ffmpeg as ff

FPS, CELL, BITS = 30, 8, 6

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not found on PATH")


def _scenes(folder: Path, frames: list[int], extra: float = 0.06) -> tuple[list[Path], list[Path]]:
    """Scene files of ``frames`` pictures each, whose AAC lasts ``extra`` seconds longer, and their
    padded WAVs. Each picture shows its number (counted over all scenes) in black and white cells."""
    exe = ff.find_ffmpeg()
    videos, audios = [], []
    for k, (first, n) in enumerate(zip(accumulate(frames, initial=0), frames)):
        number = f"geq=lum='16+219*mod(floor((N+{first})/pow(2,floor(X/{CELL}))),2)':cb=128:cr=128"
        videos.append(folder / f"v{k}.mp4")
        ff.run_ffmpeg(
            exe,
            ["-f", "lavfi", "-i", f"color=black:s={CELL * BITS}x16:r={FPS}:d={n / FPS},{number}",
             "-f", "lavfi", "-t", f"{n / FPS + extra:.6f}", "-i", "anullsrc=r=48000:cl=stereo",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(videos[-1])],
            "writing a test scene",
        )
        audios.append(folder / f"a{k}.wav")
        ff.pad_audio(exe, None, audios[-1], round(n / FPS * ff.AUDIO_RATE))
    return videos, audios


def _pictures(path: Path) -> list[tuple[float, int]]:
    """The time and the number shown of every picture of ``path``."""
    with av.open(str(path)) as container:
        out = []
        for frame in container.decode(video=0):
            row = frame.to_ndarray(format="gray")[8, CELL // 2::CELL]
            out.append((float(frame.pts * frame.time_base), sum(int(v > 125) << b for b, v in enumerate(row))))
        return out


@needs_ffmpeg
def test_a_plain_cut_starts_each_scene_when_the_pictures_before_it_end(tmp_path: Path) -> None:
    frames = [7, 5]
    videos, audios = _scenes(tmp_path, frames)
    ff.join(ff.find_ffmpeg(), videos, audios, tmp_path / "out.mp4", tmp_path, frames=frames, fps=FPS)
    pictures = _pictures(tmp_path / "out.mp4")
    assert [number for _, number in pictures] == list(range(sum(frames)))
    start = pictures[0][0]
    assert [t - start for t, _ in pictures] == pytest.approx([k / FPS for k in range(sum(frames))], abs=0.001)


@needs_ffmpeg
@pytest.mark.slow
def test_a_crossfade_after_cuts_loses_no_picture(tmp_path: Path) -> None:
    frames, blend = [15, 12, 14, 13], 4   # two cuts, then a crossfade
    videos, audios = _scenes(tmp_path, frames)
    ff.join(ff.find_ffmpeg(), videos, audios, tmp_path / "out.mp4", tmp_path, crossfades=[0, 0, blend], frames=frames, fps=FPS)
    numbers = [number for _, number in _pictures(tmp_path / "out.mp4")]
    total, run = sum(frames), sum(frames[:3])
    assert len(numbers) == total - blend
    assert numbers[:run - blend] == list(range(run - blend))   # up to the last picture before the blend
    assert numbers[run:] == list(range(run + blend, total))


def test_a_join_refuses_a_wrong_number_of_frame_counts(tmp_path: Path) -> None:
    with pytest.raises(VidgenError, match="every video's frame count"):
        ff.join("ffmpeg", [tmp_path / "a.mp4", tmp_path / "b.mp4"], [], tmp_path / "out.mp4", tmp_path, frames=[5], fps=FPS)
