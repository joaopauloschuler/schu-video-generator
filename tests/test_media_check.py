"""Files that cannot be read (:mod:`vidgen.media_check`) and where ``vidgen validate`` and a render name them."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import minimal_config
from PIL import Image

from vidgen import media_check
from vidgen.cli import project_problems
from vidgen.clips import probe_clip
from vidgen.errors import VidgenError
from vidgen.media_check import disguise, picture_problem, read_audio
from vidgen.project import Project
from vidgen.sfx import RATE, write_wav

HTML = b"\xef\xbb\xbf<?xml version='1.0'?>\n<!-- saved -->\n<!DOCTYPE html>\n<html><body>Not found</body></html>"
LFS = b"version https://git-lfs.github.com/spec/v1\noid sha256:4d7a\nsize 12345\n"
CLIP = {"id": "s", "type": "video_clip", "params": {"path": "assets/bad.mp4"}, "duration": 1}


def save_noise(path: Path, side: int = 64) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (side, side, 3), dtype=np.uint8)).save(path)


def save_tone(path: Path, seconds: float = 1.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_wav(path, (0.1 * np.sin(np.arange(round(seconds * RATE)) / 20)).astype(np.float32))


@pytest.mark.parametrize(("content", "message"), [
    (b"", "the file is empty"), (HTML, "it is a web page"), (b"\n <HTML lang=en>", "it is a web page"), (LFS, "run `git lfs pull`"),
])
def test_what_a_file_is_instead(tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "x.jpg"
    path.write_bytes(content)
    assert message in (disguise(path) or "")
    assert picture_problem(path) == disguise(path) and read_audio(path) == (0.0, disguise(path))


def test_other_files_have_no_disguise(tmp_path: Path) -> None:
    svg = tmp_path / "a.svg"
    svg.write_text("<?xml version='1.0'?><!-- <html> --><svg xmlns='http://www.w3.org/2000/svg'><title>t</title></svg>", encoding="utf-8")
    assert disguise(svg) is None and disguise(tmp_path / "gone.png") is None
    assert picture_problem(tmp_path / "gone.png") == "No such file or directory"
    svg.write_bytes(b"<!---->" * 72)   # each comment read in one way only: else this takes 2 ** 72 steps
    assert disguise(svg) is None


def test_a_picture_is_no_sound(tmp_path: Path) -> None:
    save_noise(tmp_path / "x.png")
    (tmp_path / "x.png").rename(tmp_path / "x.mp3")
    assert read_audio(tmp_path / "x.mp3") == (0.0, "it holds no sound")


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".webp", ".gif"])
def test_a_picture_is_read_to_its_end(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"x{suffix}"
    save_noise(path)
    assert picture_problem(path) is None
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])   # its header is whole
    assert picture_problem(path)


def test_a_tiny_jpeg(tmp_path: Path) -> None:
    save_noise(tmp_path / "x.jpg", side=3)
    assert picture_problem(tmp_path / "x.jpg") is None


def test_a_file_is_decoded_once_until_it_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "x.wav"
    save_tone(path)
    lengths: list[Path] = []
    decode = media_check.audio_duration
    monkeypatch.setattr(media_check, "audio_duration", lambda p: lengths.append(p) or decode(p))
    assert read_audio(path) == read_audio(path) == (pytest.approx(1.0), None) and len(lengths) == 1
    path.write_bytes(b"no sound")
    _, problem = read_audio(path)
    assert problem and "Invalid data" in problem and str(path) not in problem and len(lengths) == 2


def _with_scene(scene: dict[str, Any], **top: Any) -> dict[str, Any]:
    return minimal_config(scenes=[scene], **top)


def _picture_scene(kind: str, **params: Any) -> dict[str, Any]:
    return _with_scene({"id": "s", "type": kind, "params": params, "beats": [{"text": "One two."}]})


BAD = "assets/bad.png"
PLACES: list[tuple[str, dict[str, Any], str, str]] = [
    ("image", _picture_scene("image", path=BAD), BAD, "scenes[0].params.path"),
    ("svg", _picture_scene("image", path="assets/bad.svg"), "assets/bad.svg", "scenes[0].params.path"),
    ("photos", _picture_scene("photos", items=[{"path": "assets/good.png"}, {"path": BAD}]), BAD, "scenes[0].params.items[1].path"),
    ("screenshot", _picture_scene("screenshot", path=BAD), BAD, "scenes[0].params.path"),
    ("compare", _picture_scene("image_compare", before={"path": "assets/good.png"}, after={"path": BAD}), BAD, "scenes[0].params.after.path"),
    ("end card", _picture_scene("end_card", title="Bye", logo=BAD), BAD, "scenes[0].params.logo"),
    ("clip", _with_scene(CLIP), "assets/bad.mp4", "scenes[0].params.path"),
    ("backdrop", minimal_config(backdrop=BAD), BAD, "backdrop"),
    ("watermark", minimal_config(overlays=[{"type": "watermark", "image": BAD}]), BAD, "overlays[0].image"),
    ("side picture", minimal_config(overlays=[{"type": "side_picture", "image": BAD}]), BAD, "overlays[0].image"),
    ("thumbnail", minimal_config(thumbnail={"title": "T", "image": BAD}), BAD, "thumbnail.image"),
    ("cover", minimal_config(audio_only=True, audio_output={"format": "mp3", "cover": BAD}), BAD, "audio_output.cover"),
    ("music", minimal_config(music="assets/bad.mp3"), "assets/bad.mp3", "music.source"),
    ("theme", minimal_config(score={"themes": {"main": "assets/bad.mp3"}}), "assets/bad.mp3", "score.themes.main.source"),
    ("sound", minimal_config(), "assets/sfx/ding.wav", "assets/sfx/ding.wav"),
    ("narration", minimal_config(), "audio/custom.mp3", "scenes[1].beats[0]"),
]


@pytest.mark.parametrize(("data", "file", "location"), [place[1:] for place in PLACES], ids=[place[0] for place in PLACES])
def test_validate_names_an_unreadable_file(make_project: Callable[..., Path], data: dict[str, Any], file: str, location: str) -> None:
    root = make_project(data)
    save_noise(root / "assets" / "good.png")
    (root / file).parent.mkdir(parents=True, exist_ok=True)
    (root / file).write_bytes(LFS)
    [problem] = project_problems(Project.load(root))
    assert problem.location == location and "run `git lfs pull`" in problem.message and "--force" not in problem.message


def test_music_that_starts_after_its_end(make_project: Callable[..., Path]) -> None:
    root = make_project(minimal_config(music={"source": "assets/m.wav", "start": 5}))
    save_tone(root / "assets" / "m.wav")
    [problem] = project_problems(Project.load(root))
    assert (problem.location, problem.message) == ("music.start", "5 s is past the end of assets/m.wav (1.0 s)")


def test_a_damaged_narration_file_names_the_command_and_an_empty_one_is_missing(make_project: Callable[..., Path]) -> None:
    root = make_project()
    (root / "audio").mkdir()
    (root / "audio" / "intro_b1.mp3").write_bytes(b"no sound")
    (root / "audio" / "custom.mp3").write_bytes(b"")
    [problem] = project_problems(Project.load(root))
    assert problem.location == "scenes[0].beats[0]"
    assert "record it again, or `vidgen tts " in problem.message and "--force" in problem.message and "--beat intro_b1` voices it" in problem.message


@pytest.mark.parametrize(("file", "data", "message"), [
    ("audio/custom.mp3", {}, "invalid narration\n.*audio/custom.mp3 cannot be read"),
    ("assets/sfx/ding.wav", {}, "invalid sound effects\n.*cannot read the sound"),
    ("assets/m.mp3", {"music": "assets/m.mp3"}, "invalid music\n.*cannot read the music file"),
    (BAD, {"backdrop": BAD}, "invalid scenes\n.*cannot read the picture"),
])
def test_a_render_stops_before_it_draws(make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, file: str, data: dict[str, Any], message: str) -> None:
    from vidgen.render import pipeline

    monkeypatch.setattr(pipeline, "_render_scenes", lambda *a, **k: pytest.fail("a scene was rendered"))
    root = make_project(minimal_config(**data))
    (root / file).parent.mkdir(parents=True)
    (root / file).write_bytes(b"no media")
    with pytest.raises(VidgenError, match=message):
        pipeline.render_project(Project.load(root))


def test_a_clip_that_is_a_web_page(tmp_path: Path) -> None:
    (tmp_path / "x.mp4").write_bytes(HTML)
    with pytest.raises(VidgenError, match="^cannot read video x.mp4: it is a web page"):
        probe_clip(tmp_path / "x.mp4")
