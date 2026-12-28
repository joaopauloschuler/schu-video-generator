"""Manim's frames encoded with the BT.709 matrix (:mod:`vidgen.render.encode_colors`)."""

from __future__ import annotations

import subprocess
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import av
import numpy as np
import pytest

from conftest import minimal_config
from vidgen.project import Project
from vidgen.render import encode_colors, ffmpeg as ff
from vidgen.render.encode_colors import BT601_MATRIX, BT709_MATRIX, bt709_frames
from vidgen.render.worker import scene_video_path
from vidgen.thumbnail import read_frame

RED = np.zeros((16, 16, 4), dtype=np.uint8)
RED[..., 0] = RED[..., 3] = 255
H264 = SimpleNamespace(video_encoder=SimpleNamespace(container_format="mp4", codec="libx264", pixel_format="yuv420p"))


@pytest.fixture(params=["0.22", "older"])
def manim_module(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    """A stand-in for the Manim module that makes the frames, in the layout of each Manim."""
    import manim

    name = "video_segment_encoder" if request.param == "0.22" else "scene_file_writer"
    module = types.ModuleType(f"manim.scene.{name}")
    module.av = av   # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "manim.scene.video_segment_encoder", module if request.param == "0.22" else None)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    config = SimpleNamespace(movie_file_extension=".mp4", transparent=False)
    monkeypatch.setattr(manim, "config", config)
    module.config = config   # type: ignore[attr-defined]
    monkeypatch.setattr(encode_colors.shutil, "which", lambda _name: "ffmpeg")
    return module


def _luma(frame: Any) -> int:
    return int(np.frombuffer(frame.reformat(format="yuv420p").planes[0], dtype=np.uint8)[0])


def test_manim_s_frames_are_bt709_while_a_scene_renders(manim_module: types.ModuleType) -> None:
    with bt709_frames(H264) as matrix:
        assert manim_module.av is not av and manim_module.av.open is av.open
        assert matrix() == BT601_MATRIX   # nothing encoded yet
        frame = manim_module.av.VideoFrame.from_ndarray(RED, format="rgba")
        assert frame.format.name == "yuv420p" and abs(_luma(frame) - 63) <= 2
    assert manim_module.av is av and matrix() == BT709_MATRIX


def test_a_manim_that_does_not_use_it_leaves_a_bt601_scene(manim_module: types.ModuleType) -> None:
    with pytest.raises(RuntimeError), bt709_frames(H264) as matrix:
        assert abs(_luma(av.VideoFrame.from_ndarray(RED, format="rgba")) - 81) <= 2
        raise RuntimeError
    assert manim_module.av is av and matrix() == BT601_MATRIX


def test_a_codec_chosen_in_manim_cfg_is_left_alone(manim_module: types.ModuleType) -> None:
    manim_module.config.transparent = True   # type: ignore[attr-defined]
    writer = SimpleNamespace(video_encoder=SimpleNamespace(container_format="mp4", codec="libx265", pixel_format="yuv420p"))
    with bt709_frames(writer) as matrix:
        assert manim_module.av is av
    assert matrix() == BT601_MATRIX


@pytest.mark.parametrize("missing", ["ffmpeg", "conversion"])
def test_without_ffmpeg_or_the_conversion_nothing_is_converted(
    manim_module: types.ModuleType, monkeypatch: pytest.MonkeyPatch, missing: str,
) -> None:
    if missing == "ffmpeg":
        monkeypatch.setattr(encode_colors.shutil, "which", lambda _name: None)
    else:
        monkeypatch.setattr(encode_colors, "_to_bt709", lambda frame: frame.reformat(format="yuv420p"))   # a PyAV that ignores the matrix
    with bt709_frames(H264):
        assert manim_module.av is av


def test_the_installed_manim_is_known() -> None:
    assert encode_colors._encoder_module(H264) is not None and encode_colors._converts()


@pytest.mark.render
@pytest.mark.slow
def test_a_rendered_scene_says_the_matrix_of_its_pixels(make_project) -> None:
    config = minimal_config()
    config["format"] = {"width": 160, "height": 90, "fps": 5}
    config["theme"] = {"background": "#FF0000"}
    config["scenes"] = config["scenes"][:1]
    root: Path = make_project(config)
    project = Project.load(root)
    scene_id = project.config.scenes[0].id
    subprocess.run([sys.executable, "-m", "vidgen.render.worker", str(root), scene_id, "--no-audio"], check=True, capture_output=True)
    video = scene_video_path(project, False, scene_id)
    assert ff.color_matrix(video) == BT709_MATRIX
    with av.open(str(video)) as container:
        assert abs(_luma(next(container.decode(video=0))) - 63) <= 2
    corner = np.asarray(read_frame(video, 0), dtype=int)[2, 2]
    assert np.abs(corner - (255, 0, 0)).max() <= 4
