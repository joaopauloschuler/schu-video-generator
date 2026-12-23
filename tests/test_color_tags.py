"""The colour tags of the videos vidgen writes (``COLOR_TAGS``): BT.601 matrix, BT.709 primaries
and transfer, in the H.264 stream of every frame, without changing a pixel."""

from __future__ import annotations

import shutil
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from conftest import minimal_config
from vidgen import export
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.sfx import write_wav

FPS, W, H, FRAMES = 10, 64, 36, 6
UNTAGGED = {(2, 2, 2)}
TAGGED = {(1, 1, 6)}   # primaries, transfer, matrix

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not found on PATH")


def _clip(path: Path, source: str, preset: str = "ultrafast", codec: str = "libx264", pixels: str = "yuv420p") -> Path:
    """An untagged (H.264) video of ``FRAMES`` frames, as Manim writes a scene."""
    ff.run_ffmpeg(
        ff.find_ffmpeg(),
        ["-f", "lavfi", "-i", f"{source}=s={W}x{H}:r={FPS}", "-frames:v", str(FRAMES), "-c:v", codec, "-preset", preset,
         "-pix_fmt", pixels, str(path)],
        "writing a test video",
    )
    return path


def _silence(path: Path, frames: int) -> Path:
    write_wav(path, np.zeros((ff.AUDIO_RATE * frames // FPS, 2)))
    return path


def _colors(path: Path) -> set[tuple[int, int, int]]:
    """The (primaries, transfer, matrix) numbers of the decoded frames of ``path``."""
    with av.open(str(path)) as container:
        return {(int(f.color_primaries), int(f.color_trc), int(f.colorspace)) for f in container.decode(video=0)}


def _planes(path: Path) -> np.ndarray:
    with av.open(str(path)) as container:
        return np.stack([f.to_ndarray(format="yuv420p") for f in container.decode(video=0)])


@pytest.fixture
def scenes(tmp_path: Path) -> tuple[list[Path], list[Path]]:
    videos = [_clip(tmp_path / "a.mp4", "testsrc"), _clip(tmp_path / "b.mp4", "testsrc2", "veryfast")]   # other stream headers
    return videos, [_silence(tmp_path / f"{v.stem}.wav", FRAMES) for v in videos]


def _tag_count(args: list[str]) -> int:
    n = len(ff.COLOR_TAGS)
    return sum(tuple(args[i:i + n]) == ff.COLOR_TAGS for i in range(len(args)))


def test_every_join_passes_the_tags_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, list[str]] = {}

    def fake_ffmpeg(_exe: str, args: list[str], _what: str) -> None:
        seen[Path(args[-1]).name] = args
        Path(args[-1]).write_bytes(b"video")

    monkeypatch.setattr(ff, "run_ffmpeg", fake_ffmpeg)
    monkeypatch.setattr(ff, "BLEND_BATCH", 2)
    names = [tmp_path / f"{k}.mp4" for k in range(3)]
    ff.join("ffmpeg", names, [], tmp_path / "copy.mp4", tmp_path)
    ff.join("ffmpeg", names, [], tmp_path / "fade.mp4", tmp_path, crossfades=[2, 2], frames=[9, 9, 9], fps=FPS)
    ff.join_stills("ffmpeg", names, [1.0] * 3, 30, FPS, [], tmp_path / "stills.mp4", tmp_path)
    assert {name: _tag_count(args) for name, args in seen.items()} == {
        "copy.partial.mp4": 1, "fade.partial.mp4": 1, "stills.partial.mp4": 1,
        "blend_0.mp4": 0, "blend_1.mp4": 0,   # lossless intermediates: the final encode tags them
    }


@needs_ffmpeg
def test_a_copied_join_is_tagged_and_keeps_every_pixel(tmp_path: Path, scenes: tuple[list[Path], list[Path]]) -> None:
    videos, audios = scenes
    assert [_colors(v) for v in videos] == [UNTAGGED, UNTAGGED]
    out = tmp_path / "out.mp4"
    ff.join(ff.find_ffmpeg(), videos, audios, out, tmp_path)
    assert _colors(out) == TAGGED
    assert np.array_equal(_planes(out), np.concatenate([_planes(v) for v in videos]))


@needs_ffmpeg
@pytest.mark.parametrize(("codec", "pixels", "matrix"), [("mpeg4", "yuv420p", 2), ("libx264rgb", "bgr24", 0)])
def test_scenes_in_a_codec_chosen_in_manim_cfg_are_joined_as_they_are(tmp_path: Path, codec: str, pixels: str, matrix: int) -> None:
    videos = [_clip(tmp_path / f"{k}.mp4", "testsrc", codec=codec, pixels=pixels) for k in "ab"]
    out = tmp_path / "out.mp4"
    ff.join(ff.find_ffmpeg(), videos, [_silence(tmp_path / f"{k}.wav", FRAMES) for k in "ab"], out, tmp_path)
    assert {color[2] for color in _colors(out)} == {matrix}


@needs_ffmpeg
def test_a_crossfaded_join_is_tagged(tmp_path: Path, scenes: tuple[list[Path], list[Path]]) -> None:
    out = tmp_path / "out.mp4"
    ff.join(ff.find_ffmpeg(), *scenes, out, tmp_path, crossfades=[2], frames=[FRAMES, FRAMES], fps=FPS)
    assert _colors(out) == TAGGED
    assert len(_planes(out)) == 2 * FRAMES - 2


@needs_ffmpeg
def test_joined_stills_are_tagged_with_the_matrix_they_are_encoded_with(tmp_path: Path) -> None:
    still = tmp_path / "red.png"
    Image.new("RGB", (W, H), (255, 0, 0)).save(still)
    out = tmp_path / "out.mp4"
    ff.join_stills(ff.find_ffmpeg(), [still], [FRAMES / FPS], FRAMES, FPS, [_silence(tmp_path / "a.wav", FRAMES)], out, tmp_path)
    assert _colors(out) == TAGGED
    luma = _planes(out)[:, :H]
    assert len(luma) == FRAMES and np.abs(luma.astype(int) - 81).max() <= 2   # red's BT.601 luma (BT.709: 63)


@needs_ffmpeg
@pytest.mark.parametrize(("width", "method"), [(None, "copy"), (32, "encode")])
def test_a_clip_of_an_untagged_video_is_tagged(
    make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int | None, method: str,
) -> None:
    video = _clip(tmp_path / "old.mp4", "testsrc")
    timings = {"duration": FRAMES / FPS, "scenes": [], "format": {"width": W, "height": H, "fps": FPS}}
    monkeypatch.setattr(export, "source_video", lambda _project, _preview: (video, timings))
    clip = export.export_clip(Project.load(make_project(minimal_config())), width=width)
    assert clip.method == method
    assert _colors(clip.path) == TAGGED
    assert len(_planes(clip.path)) == FRAMES
