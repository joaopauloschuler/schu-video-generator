"""The colours of the videos vidgen writes: the matrix in the H.264 stream of every frame
(``color_tags``) is the one its pixels were made with, also when a film joins scenes of both."""

from __future__ import annotations

import shutil
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from conftest import minimal_config
from vidgen import export
from vidgen.overlay_layer import RgbaClip
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.render.encode_colors import BT601_MATRIX, BT709_MATRIX
from vidgen.sfx import write_wav
from vidgen.thumbnail import read_frame
from vidgen.videogen.inputs import cut_video, make_opening_guide

FPS, W, H, FRAMES = 10, 64, 36, 6
UNTAGGED = {(2, 2, 2)}
TAGGED = {(1, 1, 6)}   # primaries, transfer, matrix
NEW = {(1, 1, 1)}
RED_LUMA = {BT601_MATRIX: 81, BT709_MATRIX: 63}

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


def _red(path: Path, matrix: int) -> Path:
    """A red scene: untagged BT.601 as an old render, or tagged BT.709 as a new one."""
    name, tags = ("bt709", ff.color_tags(matrix)) if matrix == BT709_MATRIX else ("bt601", ())
    ff.run_ffmpeg(
        ff.find_ffmpeg(),
        ["-f", "lavfi", "-i", f"color=red:s={W}x{H}:r={FPS},format=rgba,scale=out_color_matrix={name},format=yuv420p", "-frames:v", str(FRAMES),
         "-c:v", "libx264", *tags, str(path)],
        "writing a red scene",
    )
    return path


def _assert_luma(path: Path, expected: int, frames: int) -> None:
    luma = _planes(path)[:, :H].astype(int)
    assert len(luma) == frames and np.abs(luma - expected).max() <= 2


def _assert_red(path: Path, frame: int = 0) -> None:
    """The frame as a player that follows the tag shows it."""
    assert np.abs(np.asarray(read_frame(path, frame), dtype=int) - (255, 0, 0)).max() <= 4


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


def _tags(args: list[str]) -> list[int]:
    """The matrices the colour tags among ffmpeg's ``args`` name."""
    return [int(args[i + 1].rpartition("=")[2]) for i, arg in enumerate(args) if arg == "-bsf:v"]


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
    assert {name: _tags(args) for name, args in seen.items()} == {
        "copy.partial.mp4": [6], "fade.partial.mp4": [6], "blend_0.mp4": [6], "blend_1.mp4": [6], "stills.partial.mp4": [1],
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
@pytest.mark.parametrize("crossfades", [None, [2, 0]], ids=["copy", "encode"])
def test_old_and_new_scenes_join_into_one_bt709_film(tmp_path: Path, crossfades: list[int] | None) -> None:
    videos = [_red(tmp_path / f"{k}.mp4", matrix) for k, matrix in enumerate((BT601_MATRIX, BT709_MATRIX, BT601_MATRIX))]
    work, out = tmp_path / "work", tmp_path / "out.mp4"
    work.mkdir()
    audios = [_silence(tmp_path / f"{k}.wav", FRAMES) for k in range(3)]
    ff.join(ff.find_ffmpeg(), videos, audios, out, work, crossfades=crossfades, frames=[FRAMES] * 3, fps=FPS)
    assert _colors(out) == NEW
    _assert_luma(out, RED_LUMA[BT709_MATRIX], 3 * FRAMES - sum(crossfades or []))
    _assert_red(out, 0)
    assert not list(work.glob("*.mp4"))
    with av.open(str(out)) as container:
        times = [float(frame.time) for frame in container.decode(video=0)]
    assert times == pytest.approx([k / FPS for k in range(len(times))], abs=1e-3)


@needs_ffmpeg
def test_a_converted_scene_has_the_stream_parameters_of_a_new_one(tmp_path: Path) -> None:
    """A stream-copied film keeps those of its first scene, with which some players decode them all."""
    old, new, converted = _red(tmp_path / "old.mp4", BT601_MATRIX), _red(tmp_path / "new.mp4", BT709_MATRIX), tmp_path / "converted.mp4"
    ff._convert_scene(ff.find_ffmpeg(), old, converted)
    headers = []
    for path in (converted, new):
        with av.open(str(path)) as container:
            headers.append(bytes(container.streams.video[0].codec_context.extradata or b""))
    assert headers[0] and headers[0] == headers[1]


@needs_ffmpeg
@pytest.mark.parametrize("matrix", [BT601_MATRIX, BT709_MATRIX])
def test_an_overlay_keeps_its_colour_in_a_film_of_either_matrix(tmp_path: Path, matrix: int) -> None:
    clip = RgbaClip(tmp_path / "red.mov", W, H, FPS)
    red = np.zeros((H, W, 4), dtype=np.uint8)
    red[..., 0] = red[..., 3] = 255
    clip.write(red, FRAMES)
    clip.close()
    black = _clip(tmp_path / "black.mp4", "color")
    scene, out = tmp_path / "scene.mp4", tmp_path / "out.mp4"
    ff.tag_scene(ff.find_ffmpeg(), black, scene, matrix)
    ff.join(ff.find_ffmpeg(), [scene], [_silence(tmp_path / "a.wav", FRAMES)], out, tmp_path, frames=[FRAMES], fps=FPS, overlays=[(clip.path, 0)])
    assert _colors(out) == {(1, 1, matrix)}
    _assert_luma(out, RED_LUMA[matrix], FRAMES)
    _assert_red(out, 2)


@needs_ffmpeg
@pytest.mark.parametrize("matrix", [BT601_MATRIX, BT709_MATRIX])
def test_a_scene_is_tagged_without_changing_a_pixel(tmp_path: Path, matrix: int) -> None:
    movie = _clip(tmp_path / "movie.mp4", "testsrc")
    pixels, before = _planes(movie), ff.probe(movie)
    ff.tag_scene(ff.find_ffmpeg(), movie, tmp_path / "scene.mp4", matrix)
    assert not movie.exists() and _colors(tmp_path / "scene.mp4") == {(1, 1, matrix)}
    assert np.array_equal(_planes(tmp_path / "scene.mp4"), pixels) and ff.probe(tmp_path / "scene.mp4") == before


@needs_ffmpeg
def test_a_scene_in_another_codec_is_moved_as_it_is(tmp_path: Path) -> None:
    movie = _clip(tmp_path / "movie.mp4", "testsrc", codec="mpeg4")
    data = movie.read_bytes()
    ff.tag_scene(ff.find_ffmpeg(), movie, tmp_path / "scene.mp4", BT601_MATRIX)
    assert (tmp_path / "scene.mp4").read_bytes() == data and not movie.exists()


@needs_ffmpeg
@pytest.mark.parametrize("matrix", [BT601_MATRIX, BT709_MATRIX])
def test_a_shot_s_guide_and_its_starting_picture_have_one_matrix(tmp_path: Path, matrix: int) -> None:
    guide, picture, dest = tmp_path / "guide.mp4", tmp_path / "red.png", tmp_path / "opening.mp4"
    cut_video(ff.find_ffmpeg(), _red(tmp_path / "scene.mp4", matrix), guide, 0.0, FRAMES / FPS)
    assert _colors(guide) == {(1, 1, matrix)}
    Image.new("RGB", (W, H), (255, 0, 0)).save(picture)
    make_opening_guide(ff.find_ffmpeg(), picture, guide, dest, 0.3)
    assert _colors(dest) == {(1, 1, matrix)}
    _assert_luma(dest, RED_LUMA[matrix], FRAMES)


@needs_ffmpeg
def test_joined_stills_are_tagged_with_the_matrix_they_are_encoded_with(tmp_path: Path) -> None:
    still = tmp_path / "red.png"
    Image.new("RGB", (W, H), (255, 0, 0)).save(still)
    out = tmp_path / "out.mp4"
    ff.join_stills(ff.find_ffmpeg(), [still], [FRAMES / FPS], FRAMES, FPS, [_silence(tmp_path / "a.wav", FRAMES)], out, tmp_path)
    assert _colors(out) == NEW
    _assert_luma(out, RED_LUMA[BT709_MATRIX], FRAMES)


@needs_ffmpeg
@pytest.mark.parametrize("matrix", [BT601_MATRIX, BT709_MATRIX], ids=["old film", "new film"])
@pytest.mark.parametrize(("width", "method"), [(None, "copy"), (32, "encode")])
def test_a_clip_has_the_colours_of_its_film(
    make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int | None, method: str, matrix: int,
) -> None:
    video = _red(tmp_path / "film.mp4", matrix)
    timings = {"duration": FRAMES / FPS, "scenes": [], "format": {"width": W, "height": H, "fps": FPS}}
    monkeypatch.setattr(export, "source_video", lambda _project, _preview: (video, timings))
    clip = export.export_clip(Project.load(make_project(minimal_config())), width=width)
    assert clip.method == method
    assert _colors(clip.path) == {(1, 1, matrix)}
    _assert_red(clip.path)
    assert len(_planes(clip.path)) == FRAMES
