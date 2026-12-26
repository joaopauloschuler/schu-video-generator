"""Step 672: HDR clips (HLG, PQ) are shown in standard colours, and ``vidgen validate`` names them."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from conftest import minimal_config
from vidgen.cli import hdr_summary_lines
from vidgen.clips import ClipReader, probe_clip
from vidgen.hdr import STRIP_ROWS, standard_colours
from vidgen.project import Project

#: The signal of diffuse white (203 nits) in each kind of HDR.
WHITE_SIGNAL = {"HLG": 0.75, "PQ": 0.5807}


def shown(signals: Any, transfer: str, primaries: int = 9) -> np.ndarray:
    """:func:`standard_colours` of one row of RGB ``signals`` (0-1)."""
    codes = np.rint(np.asarray(signals, dtype=float).reshape(1, -1, 3) * 65535).astype(np.uint16)
    return standard_colours(codes, transfer, primaries)[0]


@pytest.mark.parametrize("transfer", ["HLG", "PQ"])
def test_greys(transfer: str) -> None:
    """White is white, black black, greys stay grey and never get darker as the signal rises."""
    signals = np.linspace(0, 1, 201)
    pixels = shown(np.repeat(signals[:, None], 3, axis=1), transfer).astype(int)
    assert (pixels[:, 3] == 255).all() and np.ptp(pixels[:, :3], axis=1).max() <= 1
    assert pixels[0, 0] == 0 and pixels[-1, 0] == 255 and np.diff(pixels[:, 0]).min() >= 0
    assert shown([[WHITE_SIGNAL[transfer]] * 3], transfer)[0, :3].min() >= 250


@pytest.mark.parametrize(("transfer", "red"), [("HLG", (211, 64, 45)), ("PQ", (233, 38, 29))])
def test_a_colour_matches_zimg(transfer: str, red: tuple[int, int, int]) -> None:
    """FFmpeg's ``zscale=t=linear:npl=203:p=bt709:agamma=0``, encoded with 1/2.4, gives ``red``."""
    signal = {"HLG": (0.6286, 0.2866, 0.1709), "PQ": (0.5093, 0.3210, 0.2291)}[transfer]
    assert np.abs(shown([signal], transfer)[0, :3].astype(int) - red).max() <= 3


def test_bt709_primaries_keep_a_pure_colour() -> None:
    assert shown([(0.5, 0, 0)], "PQ", primaries=1)[0, 1:3].tolist() == [0, 0]
    assert shown([(0.5, 0, 0)], "PQ")[0, 0] > shown([(0.5, 0, 0)], "PQ", primaries=1)[0, 0]


def test_every_row_is_converted() -> None:
    codes = np.full((STRIP_ROWS * 2 + 7, 3, 3), 65535, dtype=np.uint16)
    assert (standard_colours(codes, "HLG") == 255).all()


def write_ten_bit(path: Path, *tags: str) -> Path:
    """One 64 x 36 frame, HLG white on the left and half that signal on the right, and the same
    picture as the alpha stream."""
    picture = "color=c=black:s=64x36:r=5:d=0.2,format=yuv420p10le,geq=lum='if(lt(X,32),721,502)':cb=512:cr=512"
    subprocess.run(
        [shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-f", "lavfi", "-i", picture, "-map", "0:v", "-map", "0:v", "-metadata:s:v:1", "title=alpha",
         "-c:v", "ffv1", *tags, str(path)], check=True, capture_output=True)
    return path


@pytest.fixture(scope="module")
def hlg(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_ten_bit(tmp_path_factory.mktemp("hdr") / "phone.mkv", "-color_trc", "arib-std-b67", "-color_primaries", "bt2020", "-colorspace", "bt2020nc")


def test_an_hdr_clip_is_read_in_standard_colours(hlg: Path) -> None:
    assert probe_clip(hlg).hdr == "HLG"
    pixels = ClipReader(hlg, (62, 36)).frame(0.0)   # 62: the plane's lines are longer than the picture
    assert pixels.shape == (36, 62, 4) and pixels.dtype == np.uint8
    assert pixels[18, 5, :3].min() >= 250 and np.abs(pixels[18, 55, :3].astype(int) - 143).max() <= 1
    assert pixels[18, 5, 3] == pytest.approx(191, abs=5)   # the alpha stream holds no light
    right = ClipReader(hlg, (16, 36), (0.6, 0.0, 0.25, 1.0)).frame(0.0)
    assert right.shape == (36, 16, 4) and np.abs(right[..., :3].astype(int) - 143).max() <= 1


def test_a_matrix_the_file_does_not_state_is_that_of_bt2020(tmp_path: Path) -> None:
    source = "color=c=black:s=16x16:r=5:d=0.2,format=yuv420p10le,geq=lum=376:cb=443:cr=644"
    pixels = []
    for name, tags in (("stated", ["-colorspace", "bt2020nc"]), ("unstated", [])):
        path = tmp_path / f"{name}.mkv"
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-c:v", "ffv1", "-color_trc", "arib-std-b67", *tags, str(path)],
                       check=True, capture_output=True)
        pixels.append(ClipReader(path, (16, 16)).frame(0.0))
    assert np.ptp(pixels[0][0, 0, :3].astype(int)) > 100 and np.array_equal(*pixels)


def test_a_ten_bit_clip_in_standard_colours_is_unchanged(tmp_path: Path) -> None:
    path = write_ten_bit(tmp_path / "plain.mkv", "-color_trc", "bt709")
    assert probe_clip(path).hdr is None
    with av.open(str(path)) as container:
        decoded = next(container.decode(container.streams.video[0])).to_ndarray(width=62, height=36, format="rgba")
    assert np.array_equal(ClipReader(path, (62, 36)).frame(0.0)[..., :3], decoded[..., :3])


def test_validate_names_hdr_clips(make_project: Any, hlg: Path) -> None:
    scenes = [
        {"id": "a", "type": "video_clip", "params": {"path": "phone.mkv"}, "duration": 1},
        {"id": "b", "type": "text_card", "params": {"text": "Card"}, "duration": 1},
    ]
    root = make_project(minimal_config(scenes=scenes, overlays=[{"type": "picture_in_picture", "clips": {"b": "face.mkv"}}]))
    (root / "phone.mkv").write_bytes(hlg.read_bytes())
    project = Project.load(root)
    assert hdr_summary_lines([project, project]) == ["clips:     phone.mkv is HDR (HLG); vidgen shows it in standard colours"]
    (root / "face.mkv").write_bytes(hlg.read_bytes())
    assert hdr_summary_lines([project]) == ["clips:     phone.mkv, face.mkv are HDR (HLG); vidgen shows them in standard colours"]
