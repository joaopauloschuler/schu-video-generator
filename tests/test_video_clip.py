"""Step 35: video clips (``vidgen.api``: ``probe_clip``, ``ClipTiming``, ``ClipMobject``,
``clip_audio``, ``fit_speed``) and the ``video_clip`` scene type (layout, timing contract: trim,
speed, loop / hold, fit_duration; clip sound under the narration; callouts; targets; lint)."""

from __future__ import annotations

import copy
import re
import shutil
import subprocess
import wave
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import av
import numpy as np
import pytest
from manim import Group, tempconfig
from PIL import Image as PILImage
from pydantic import ValidationError

from conftest import clip_frame_index, minimal_config, write_clip
from test_actions import beat_total, beats, render
from test_builtin_scenes import cls_of
from test_schema import errors
from vidgen import api, clips, extensions, registry, schema
from vidgen.callouts import pixel_size
from vidgen.cli import check_project
from vidgen.clips import ClipMobject, ClipReader, ClipTiming, atempo_chain, clip_audio, fit_speed, probe_clip
from vidgen.errors import VidgenError
from vidgen.lint import lint_project
from vidgen.project import Project
from vidgen.render.worker import frame_size
from vidgen.theme import Theme

FPS = 5
NARRATION = {"pad": 0.2, "words_per_second": 4.0}
WORDS12 = " ".join(["word"] * 12)  # 3 s at 4 words/s, + 0.2 s pad: 16 frames at 5 fps


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 4 s, 5 fps clip (20 frames, frame n a grey telling n) with a tone."""
    return write_clip(tmp_path_factory.mktemp("clip") / "grey.mp4")


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


def grey(pixels: np.ndarray, x: int | None = None, y: int | None = None) -> int:
    """The clip frame number a pixel (default: the centre) shows."""
    h, w = pixels.shape[:2]
    return clip_frame_index(float(pixels[h // 2 if y is None else y, w // 2 if x is None else x, 0]))


def load(make_project, clip: Path, scenes: list[dict[str, Any]], **overrides: Any) -> Project:
    root = make_project(minimal_config(scenes=scenes, narration=NARRATION, **overrides))
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "clip.mp4").write_bytes(clip.read_bytes())
    return Project.load(root)


def clip_scene(n_beats: int = 1, words: str = WORDS12, scene_id: str = "v", **params: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": "video_clip", "params": {"path": "assets/clip.mp4", **params}, "beats": beats(*([None] * n_beats), words=words)}


def movie_frames(scene: Any) -> list[np.ndarray]:
    """Every frame of the scene's rendered movie (RGB)."""
    with av.open(str(scene.renderer.file_writer.movie_file_path)) as container:
        return [f.to_ndarray(format="rgb24") for f in container.decode(container.streams.video[0])]


def params(**changes: Any) -> Any:
    return cls_of("video_clip").validate_params({"path": "assets/clip.mp4", **changes}, Theme())


# ----- clip helpers --------------------------------------------------------------------------------


@pytest.mark.slow
def test_probe_clip(clip: Path, tmp_path: Path) -> None:
    info = probe_clip(clip)
    assert (info.width, info.height, info.fps, info.audio) == (64, 36, 5.0, True)
    assert info.duration == pytest.approx(4.0, abs=0.05) and info.aspect == pytest.approx(64 / 36)
    assert probe_clip(write_clip(tmp_path / "mute.mp4", seconds=1, audio=False)).audio is False
    (tmp_path / "bad.mp4").write_bytes(b"not a video at all")
    with pytest.raises(VidgenError, match="cannot read video bad.mp4"):
        probe_clip(tmp_path / "bad.mp4")
    with pytest.raises(VidgenError, match="cannot read video"):
        probe_clip(tmp_path / "missing.mp4")


@pytest.mark.parametrize(
    ("timing", "played", "shown"),
    [
        (ClipTiming(0, 4), 1.0, 1.0),
        (ClipTiming(0, 4), 9.0, 4.0 - 5e-3),                 # held: the last frame before the end
        (ClipTiming(0, 4, speed=2), 1.5, 3.0),
        (ClipTiming(1, 3, loop=True), 2.5, 1.5),             # 2 s span: 2.5 s in is 0.5 s into pass 2
        (ClipTiming(1, 3, speed=0.5, loop=True), 5.0, 1.5),  # a pass takes 4 s
        (ClipTiming(1, 3), -1.0, 1.0),                       # before it starts: its first frame
    ],
)
def test_clip_timing(timing: ClipTiming, played: float, shown: float) -> None:
    assert timing.source_time(played) == pytest.approx(shown)


def test_clip_timing_lengths_and_fit_speed() -> None:
    timing = ClipTiming(1, 3, speed=0.5)
    assert (timing.span, timing.length) == (2, 4)
    assert fit_speed(4, 8) == 0.5 and fit_speed(4, 2) == 2.0 and fit_speed(4, 5) == pytest.approx(0.8)
    assert fit_speed(4, 1) == 2.0 and fit_speed(4, 100) == 0.5      # clamped to [0.5, 2]
    assert fit_speed(4, 1, 0.25, 4.0) == 4.0


@pytest.mark.parametrize("speed", [0.25, 0.4, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0])
def test_atempo_chain_multiplies_to_the_speed(speed: float) -> None:
    factors = [float(f.split("=")[1]) for f in atempo_chain(speed)]
    assert all(0.5 - 1e-9 <= f <= 2.0 + 1e-9 for f in factors)
    assert float(np.prod(factors)) == pytest.approx(speed)


def test_reader_decodes_in_order_seeks_back_and_crops(clip: Path) -> None:
    reader = ClipReader(clip, (32, 18))
    assert [grey(reader.frame(t)) for t in (0.0, 0.19, 0.2, 1.0, 3.9, 9.0)] == [0, 0, 1, 5, 19, 19]
    assert grey(reader.frame(0.4)) == 2                       # back: seeks (a loop)
    assert grey(reader.frame(3.0)) == 15                      # far ahead: seeks
    first = reader.frame(3.0)
    assert reader.frame(3.1) is first                         # the same frame: converted once
    assert first.shape == (18, 32, 4) and first.dtype == np.uint8
    reader.close()
    cropped = ClipReader(clip, (20, 18), crop=(0.25, 0.0, 0.5, 1.0))
    assert cropped.frame(0.0).shape == (18, 20, 4)
    cropped.close()


def write_shifted(path: Path, start: float, *, sound_start: float | None = None, alpha: bool = False,
                  movflags: str = "") -> Path:
    """A 3.6 s, 5 fps clip (18 frames, frame ``n`` the grey of :func:`write_clip`, a key frame every
    5) whose picture starts at file time ``start``; with silence from ``sound_start`` to the
    picture's end; with an alpha stream whose frame ``n`` is ``10 n``."""
    options = {"avoid_negative_ts": "disabled", **({"movflags": movflags} if movflags else {})}
    with av.open(str(path), "w", options=options) as container:
        picture = container.add_stream("libx264", rate=FPS, options={"qp": "0", "preset": "ultrafast", "g": "5"})
        picture.width, picture.height, picture.pix_fmt = 64, 36, "yuv420p"
        streams = [(picture, lambda n: 11.64 * (n + 1), "rgb24", (36, 64, 3))]
        if alpha:
            mask = container.add_stream("ffv1", rate=FPS)
            mask.width, mask.height, mask.pix_fmt = 64, 36, "gray"
            mask.metadata["title"] = "alpha"
            streams.append((mask, lambda n: 10 * n, "gray", (36, 64)))
        sound = container.add_stream("pcm_s16le", rate=8000, layout="mono") if sound_start is not None else None
        for n in range(18):
            for stream, value, pixel_format, shape in streams:
                frame = av.VideoFrame.from_ndarray(np.full(shape, round(value(n)), np.uint8), format=pixel_format)
                frame.pts = round(start * FPS) + n
                container.mux(stream.encode(frame))
        for stream, *_ in streams:
            container.mux(stream.encode())
        if sound is not None and sound_start is not None:
            for pts in range(round(sound_start * 8000), round((start + 3.6) * 8000), 800):
                silence = av.AudioFrame.from_ndarray(np.zeros((1, 800), np.int16), format="s16", layout="mono")
                silence.sample_rate, silence.pts = 8000, pts
                container.mux(sound.encode(silence))
            container.mux(sound.encode())
    return path


def shown_at(path: Path, times: tuple[float, ...]) -> list[int]:
    """The frame number one reader of ``path`` shows at each of ``times``."""
    reader = ClipReader(path, (32, 18))
    try:
        return [grey(reader.frame(t)) for t in times]
    finally:
        reader.close()


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
def test_a_clip_whose_timestamps_start_at_5_s_plays_like_one_from_0(suffix: str, tmp_path: Path) -> None:
    path = write_shifted(tmp_path / f"cut{suffix}", 5.0)
    with av.open(str(path)) as container:
        assert container.start_time == 5_000_000
    duration = probe_clip(path).duration
    assert duration == pytest.approx(3.6, abs=0.002)
    last = ClipTiming(0, duration).source_time(9.0)
    # in order, back (seeks), to the start (seeks), further than SEEK_AHEAD (seeks), the last frame
    assert shown_at(path, (0.0, 0.2, 1.0, 0.4, 0.0, 3.0, last)) == [0, 1, 5, 2, 0, 15, 17]


@pytest.mark.parametrize("suffix", [".mov", ".mkv"])
@pytest.mark.parametrize("sound_start", [0.0, 5.0])
def test_a_picture_that_starts_after_the_sound_stays_late_and_plays_to_its_end(suffix: str, sound_start: float, tmp_path: Path) -> None:
    path = write_shifted(tmp_path / f"late{suffix}", sound_start + 0.6, sound_start=sound_start)
    duration = probe_clip(path).duration
    assert duration == pytest.approx(4.2, abs=0.002) and clips._sound_start(path) == pytest.approx(0, abs=1e-3)
    assert shown_at(path, (0.3, 0.6, 0.8, 1.6, ClipTiming(0, duration).source_time(9.0))) == [0, 0, 1, 5, 17]


def test_sound_that_starts_late_in_a_shifted_clip_stays_late(tmp_path: Path) -> None:
    path = write_shifted(tmp_path / "late-sound.mkv", 5.0, sound_start=5.5)
    assert clips._sound_start(path) == pytest.approx(0.5, abs=1e-3)


def test_sound_before_0_alone_does_not_shift_the_picture(tmp_path: Path) -> None:
    path = write_shifted(tmp_path / "priming.mkv", 0.0, sound_start=-0.3)
    with av.open(str(path)) as container:
        assert container.start_time < 0
    assert probe_clip(path).duration == pytest.approx(3.6, abs=0.002)
    assert shown_at(path, (0.0, 0.2, 1.0, 0.0, 3.4)) == [0, 1, 5, 0, 17]


@pytest.mark.parametrize("start, sound_start", [(5.0, None), (5.0, 4.9), (0.0, -0.1)])
def test_an_mkv_with_large_pictures_counts_from_its_first_moment(start: float, sound_start: float | None, tmp_path: Path) -> None:
    path = tmp_path / "large.mkv"
    noise = np.random.default_rng(1).integers(0, 256, (720, 1280, 3), np.uint8)
    with av.open(str(path), "w", options={"avoid_negative_ts": "disabled"}) as container:
        picture = container.add_stream("libx264", rate=FPS, options={"qp": "0", "preset": "ultrafast", "g": "1"})
        picture.width, picture.height, picture.pix_fmt = 1280, 720, "yuv420p"
        if sound_start is not None:
            sound = container.add_stream("pcm_s16le", rate=8000, layout="mono")
            for k in range(2):
                silence = av.AudioFrame.from_ndarray(np.zeros((1, 800), np.int16), format="s16", layout="mono")
                silence.sample_rate, silence.pts = 8000, round(sound_start * 8000) + 800 * k
                container.mux(sound.encode(silence))
        for n in range(6):
            frame = av.VideoFrame.from_ndarray(noise, format="rgb24")
            frame.pts = round(start * FPS) + n
            container.mux(picture.encode(frame))
        container.mux(picture.encode())
    with av.open(str(path)) as container:   # FFmpeg does not see where the picture starts
        assert container.start_time == (None if sound_start is None else round(sound_start * 1e6))
        assert container.streams.video[0].start_time == (None if sound_start is None else round(sound_start * 1000))
    first = start - sound_start if start and sound_start is not None else 0.0
    assert probe_clip(path).duration == pytest.approx(first + 1.2, abs=0.002)
    reader = ClipReader(path, (32, 18))
    for t in (0.0, 0.2, 1.0):
        reader.frame(first + t)
        assert reader._current.time == pytest.approx(start + t, abs=0.002)
    reader.close()


def test_joined_segments_from_the_middle_of_a_stream_have_their_own_length(tmp_path: Path) -> None:
    whole = write_shifted(tmp_path / "whole.mp4", 0.0, movflags="frag_keyframe+empty_moov+default_base_moof").read_bytes()
    kept, at, fragments = b"", 0, 0
    while at < len(whole):                 # leave out the first fragment (1 s): its moof and mdat boxes
        size, kind = int.from_bytes(whole[at : at + 4], "big"), whole[at + 4 : at + 8]
        fragments += kind == b"moof"
        if fragments != 1:
            kept += whole[at : at + size]
        at += size
    path = tmp_path / "segments.mp4"
    path.write_bytes(kept)
    duration = probe_clip(path).duration
    assert duration == pytest.approx(2.6, abs=0.002)
    assert shown_at(path, (0.0, 0.2, ClipTiming(0, duration).source_time(9.0))) == [5, 6, 17]


def test_the_alpha_stream_of_a_shifted_clip_follows_its_picture(tmp_path: Path) -> None:
    reader = ClipReader(write_shifted(tmp_path / "alpha.mkv", 5.0, alpha=True), (32, 18))
    for t, n in ((0.0, 0), (1.0, 5), (3.4, 17), (0.2, 1)):
        pixels = reader.frame(t)
        assert (grey(pixels), int(pixels[9, 16, 3])) == (n, 10 * n)
    reader.close()


def test_a_damaged_clip_is_named_with_the_time_of_the_damage(tmp_path: Path) -> None:
    def broken(*_: Any) -> Any:
        raise av.error.InvalidDataError(1094995529, "Invalid data")
        yield

    path = write_shifted(tmp_path / "cut.mkv", 5.0)
    reader = ClipReader(path, (32, 18))
    reader.frame(1.0)                      # decoded up to the frame after it, at 1.2 s
    reader._frames = broken()
    with pytest.raises(VidgenError, match=r"cannot read video cut\.mkv: damaged near 1\.20 s \(Invalid data\)"):
        reader.frame(2.0)
    reader._stream = SimpleNamespace(time_base=Fraction(1, 1000))
    reader._container.close()
    reader._container = SimpleNamespace(seek=lambda *_, **__: None, decode=broken, close=lambda: None)
    with pytest.raises(VidgenError, match=r"cannot read video cut\.mkv: damaged near 0\.40 s"):
        reader.frame(0.4)                  # the first frame after a seek
    reader.close()


@pytest.mark.slow
def test_clip_audio_hold_loop_speed_and_volume(clip: Path, tmp_path: Path) -> None:
    def levels(path: Path) -> list[float]:
        with wave.open(str(path)) as w:
            assert (w.getframerate(), w.getnchannels()) == (48000, 2)
            data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2) / 32768
        seconds = len(data) / 48000
        return [round(seconds, 2)] + [float(np.sqrt(np.mean(data[int(a * 48000) : int((a + 0.2) * 48000)] ** 2))) for a in (0.2, 1.4, 2.4)]

    out = tmp_path / "a.wav"
    assert clip_audio(clip, out, ClipTiming(0, 1), length=3.0, fade=0.5)
    length, early, after, late = levels(out)
    assert length == 3.0 and early > 0.03 and after < 1e-4 and late < 1e-4     # one pass, then silence
    clip_audio(clip, out, ClipTiming(0, 1, loop=True), length=3.0, fade=0.5)
    assert levels(out)[2] == pytest.approx(early, rel=0.1)                     # looped
    clip_audio(clip, out, ClipTiming(0, 2, speed=2), length=3.0, volume=0.5, fade=0)
    _, half, after, _ = levels(out)
    assert half == pytest.approx(0.5 * early, rel=0.1) and after < 1e-4        # half volume; a 1 s pass
    assert not clip_audio(write_clip(tmp_path / "mute.mp4", seconds=1, audio=False), out, ClipTiming(0, 1), length=1)


# ----- files a player turns, stretches or plays with late sound ---------------------------------------


def ffmpeg(*args: str) -> None:
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-y", "-v", "error", *args], check=True, capture_output=True, timeout=60)


@pytest.fixture(scope="module")
def quadrants(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 1 s, 64 x 36 clip: red, green / blue, white quarters."""
    path = tmp_path_factory.mktemp("turned") / "quadrants.mp4"
    boxes = "drawbox=0:0:32:18:red:fill,drawbox=32:0:32:18:lime:fill,drawbox=0:18:32:18:blue:fill"
    ffmpeg("-f", "lavfi", "-i", f"color=white:s=64x36:r=5:d=1,{boxes}", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(path))
    return path


@pytest.mark.parametrize(
    ("options", "size"),
    [
        (["-display_rotation", "90"], (36, 64)),
        (["-display_rotation", "180"], (64, 36)),
        (["-display_rotation", "270"], (36, 64)),
        (["-display_hflip"], (64, 36)),
        (["-display_rotation", "90", "-display_hflip"], (36, 64)),
    ],
    ids=["90", "180", "270", "mirrored", "mirrored-90"],
)
def test_a_turned_clip_shows_as_ffmpeg_shows_it(options: list[str], size: tuple[int, int], quadrants: Path, tmp_path: Path) -> None:
    turned, picture = tmp_path / "turned.mp4", tmp_path / "shown.png"
    try:
        ffmpeg(*options, "-i", str(quadrants), "-c", "copy", str(turned))
    except subprocess.CalledProcessError as exc:
        if b"display_" in exc.stderr:
            pytest.skip("this ffmpeg has no -display_rotation / -display_hflip")
        raise
    ffmpeg("-i", str(turned), "-frames:v", "1", str(picture))
    expected = np.asarray(PILImage.open(picture).convert("RGB")).astype(int)
    info = probe_clip(turned)
    assert (info.width, info.height) == size == (expected.shape[1], expected.shape[0])
    whole = ClipReader(turned, size)
    for t in (0.0, 0.8, 0.2):                                 # the first frame, a later one, after a seek back
        assert np.abs(whole.frame(t)[..., :3] - expected).max() <= 3
    whole.close()
    w, h = size
    x, y = w // 4, h // 2
    part = ClipReader(turned, (w // 2, h // 2), crop=(x / w, y / h, 0.5, 0.5))   # the crop is of the picture shown
    assert np.abs(part.frame(0.0)[..., :3] - expected[y : y + h // 2, x : x + w // 2]).max() <= 3
    part.close()


def test_cover_and_non_square_pixels_on_a_turned_clip(quadrants: Path, tmp_path: Path) -> None:
    wide, turned = tmp_path / "wide.mp4", tmp_path / "turned.mp4"
    ffmpeg("-i", str(quadrants), "-vf", "scale=48:36,setsar=4/3", "-c:v", "libx264", "-qp", "0", str(wide))
    assert (probe_clip(wide).width, probe_clip(wide).height, probe_clip(wide).aspect) == (64, 36, pytest.approx(16 / 9))
    try:
        ffmpeg("-display_rotation", "90", "-i", str(wide), "-c", "copy", str(turned))
    except subprocess.CalledProcessError:
        pytest.skip("this ffmpeg has no -display_rotation")
    assert (probe_clip(turned).width, probe_clip(turned).height) == (36, 64)
    mob = ClipMobject(turned).fit_box(4, 4, "cover").set_resolution()
    assert mob.crop == pytest.approx((0, (1 - 36 / 64) / 2, 1, 36 / 64))
    shown = mob.get_pixel_array()
    n = shown.shape[0]
    corners = [shown[y, x, :3] > 128 for y in (n // 8, n - n // 8) for x in (n // 8, n - n // 8)]
    assert np.array_equal(corners, [[0, 1, 0], [1, 1, 1], [1, 0, 0], [0, 0, 1]])   # a quarter turn to the left
    mob.close()


def sound_file(path: Path, start: float, seconds: float, codec: str = "aac") -> Path:
    """A 4 s grey clip whose tone starts at ``start`` and lasts ``seconds``."""
    ffmpeg("-f", "lavfi", "-i", "color=gray:s=64x36:r=5:d=4", "-itsoffset", str(start), "-f", "lavfi", "-i", f"sine=f=440:d={seconds}",
           "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", codec, "-strict", "-2", str(path))
    return path


def clip_samples(path: Path, timing: ClipTiming, length: float, monkeypatch: pytest.MonkeyPatch) -> np.ndarray:
    """The left channel ``clip_audio`` writes; ffmpeg stops at 2 MB, so a filter that never ends cannot fill the disk."""
    run = clips.run_ffmpeg
    monkeypatch.setattr(clips, "run_ffmpeg", lambda exe, args, what: run(exe, [*args[:-1], "-fs", "2000000", args[-1]], what))
    out = path.with_suffix(".wav")
    assert clip_audio(path, out, timing, length=length, fade=0)
    monkeypatch.undo()
    with wave.open(str(out)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2)[:, 0] / 32768


@pytest.mark.slow
@pytest.mark.parametrize(("suffix", "codec", "tolerance"), [(".mp4", "flac", 0.015), (".mkv", "flac", 0.015), (".mp4", "aac", 0.03)])
def test_late_sound_stays_late(suffix: str, codec: str, tolerance: float, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = sound_file(tmp_path / f"late{suffix}", start=1.0, seconds=3, codec=codec)   # AAC starts with 23 ms of encoder silence
    for timing, first in [(ClipTiming(0, 4), 1.0), (ClipTiming(0.4, 4), 0.6), (ClipTiming(0, 4, speed=2), 0.5),
                          (ClipTiming(0, 4, speed=0.5), 2.0), (ClipTiming(1.5, 4), 0.0), (ClipTiming(0.5, 1.5, loop=True), 0.5)]:
        samples = clip_samples(path, timing, 2.5, monkeypatch)
        assert len(samples) == 2.5 * 48000
        assert np.argmax(np.abs(samples) > 0.02) / 48000 == pytest.approx(first, abs=tolerance), timing
    quiet, loud = samples[round(1.05 * 48000) : round(1.45 * 48000)], samples[round(1.55 * 48000) : round(1.95 * 48000)]
    assert np.abs(quiet).max() < 0.02 < np.abs(loud).max()    # the second pass of the loop starts silent too


@pytest.mark.parametrize(("start", "timing"), [(2.0, ClipTiming(0, 1)), (0.0, ClipTiming(2, 3)), (2.0, ClipTiming(0, 1, speed=2, loop=True))],
                         ids=["starts-later", "over-before", "looped"])
def test_a_part_without_sound_is_silence_of_the_exact_length(start: float, timing: ClipTiming, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    samples = clip_samples(sound_file(tmp_path / "part.mp4", start=start, seconds=1), timing, 1.5, monkeypatch)
    assert len(samples) == 1.5 * 48000 and not samples.any()


def test_a_part_that_ends_just_after_the_sound_starts_has_the_exact_length(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    samples = clip_samples(sound_file(tmp_path / "part.mp4", start=1, seconds=1), ClipTiming(0, 1.01), 1.5, monkeypatch)
    assert len(samples) == 1.5 * 48000    # sample times are rounded, not cut (one sample too many)


def test_clip_mobject_follows_the_clock_and_shares_its_playback(clip: Path) -> None:
    fake = SimpleNamespace(renderer=SimpleNamespace(time=0.0))
    mob = ClipMobject(clip, ClipTiming(0, 4, speed=2)).fit_box(4, 4, "contain")
    assert (mob.width, mob.height) == pytest.approx((4, 4 * 36 / 64))
    mob.set_resolution().play(fake)
    assert grey(mob.get_pixel_array()) == 0
    fake.renderer.time = 1.0
    assert grey(mob.get_pixel_array()) == 10 and mob.playback_time() == pytest.approx(2.0)
    twin = mob.copy()
    assert twin.playback is mob.playback and twin is not mob and grey(twin.get_pixel_array()) == 10
    assert copy.deepcopy(Group(mob))[0].playback is mob.playback
    mob.set_opacity(0.5)                                        # opacity lives in the modulation
    assert mob.pixel_array.shape == (1, 2, 4) and mob.get_pixel_array()[0, 0, 3] == 127
    mob.close()


def test_a_zoom_action_asks_for_a_sharper_clip() -> None:
    extensions.load_builtins()
    for options, wanted in (({}, 3.0), ({"scale": 2}, 2.0), ({"area": [0, 0, 0.1, 0.1]}, 8.0)):
        beat = SimpleNamespace(actions=[SimpleNamespace(action="zoom", model_extra=options)])
        scene = SimpleNamespace(_cameras=[], beats=[beat], frame_width=16.0)
        assert cls_of("video_clip")._magnification(scene) == wanted


def test_clip_mobject_cover_crops_and_resolution(clip: Path) -> None:
    with tempconfig({"pixel_width": 160, "pixel_height": 90, "frame_width": 160 / 90 * 8, "frame_height": 8}):
        mob = ClipMobject(clip).fit_box(4, 4, "cover")
        assert (mob.width, mob.height) == pytest.approx((4, 4))
        x, y, w, h = mob.crop
        assert (y, h) == (0.0, 1.0) and w == pytest.approx(36 / 64) and x == pytest.approx((1 - 36 / 64) / 2)
        assert pixel_size(mob) == (36, 36)              # of the part shown
        mob.set_resolution(3.0)                         # 45 px shown; the crop has 36: no more detail
        assert mob.playback.size == (45, 45)
        assert mob.resampling_algorithm == PILImage.Resampling.NEAREST
        mob.set_resolution(1.0)
        assert mob.get_pixel_array().shape == (45, 45, 4)
        mob.close()


def test_api_exports() -> None:
    for name in ("CLIP_SUFFIXES", "ClipInfo", "ClipMobject", "ClipTiming", "clip_audio", "fit_speed", "probe_clip"):
        assert name in api.__all__ and name in api.VIDGEN_NAMES and getattr(api, name).__doc__ or name == "CLIP_SUFFIXES"


# ----- params and validate -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"trim": [3, 1]}, "0 <= start < end"),
        ({"trim": [-1, 1]}, "0 <= start < end"),
        ({"speed": 8}, "less than or equal to 4"),
        ({"fit_duration": True, "speed": 2}, "fit_duration chooses the speed"),
        ({"fit_range": [0.1, 2]}, "within 0.25-4"),
        ({"fit_range": [2, 1]}, "within 0.25-4"),
        ({"region": "bleed", "frame": "window"}, "a frame needs a region"),
        ({"region": "header"}, "region"),
        ({"url": "x.org"}, "only a browser frame"),
        ({"volume": 3}, "less than or equal to 2"),
        ({"fit": "stretch"}, "'contain' or 'cover'"),
        ({"steps": [{"magnifier": [0.1, 0.1, 0.2, 0.2]}]}, "a magnifier needs a still picture"),
        ({"steps": [{"box": [0.9, 0.1, 0.2, 0.2]}]}, "not inside the clip"),
    ],
)
def test_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(**changes)


def test_params_defaults_and_targets() -> None:
    p = params()
    assert (p.region, p.fit, p.trim, p.speed, p.loop, p.volume, p.mute, p.fit_range) == ("body", "auto", None, 1.0, False, None, False, (0.5, 2.0))
    assert params(fit_duration=True, fit_range=[0.25, 4]).fit_duration
    cls = cls_of("video_clip")
    full = params(title="T", caption="C", steps=[{"box": [0.1, 0.1, 0.2, 0.2], "label": "Box"}, [{"arrow": [0.5, 0.5]}, {"spotlight": [0, 0, 0.5, 0.5]}]])
    assert cls.target_names(full) == ["title", "clip", "caption", "callout1", "callout:Box", "callout2", "callout3", "step1", "step2"]
    assert cls.target_names(params()) == ["clip"]
    assert cls.target_patterns == ("title", "clip", "caption", "callout<N>", "callout:<label>", "step<N>")


def test_schema_has_the_scene_and_its_shorthands() -> None:
    cls_of("video_clip")
    doc = schema.params_schema(registry.get("video_clip"), [Theme()])
    item = {"path": "a.mp4", "trim": [1, 2], "steps": [{"box": [0.1, 0.1, 0.2, 0.2], "label": "x"}, [{"arrow": [0.5, 0.5]}]]}
    assert errors(doc, item) == []
    assert errors(doc, {"path": "a.mp4", "speed": 9})


def test_validate_project(make_project, clip: Path, tmp_path: Path) -> None:
    project = load(make_project, clip, [
        clip_scene(trim=[1, 9]),
        clip_scene(scene_id="p", units="px", steps=[{"box": [60, 10, 10, 10]}]),
        {"id": "m", "type": "video_clip", "params": {"path": "assets/nope.mp4"}, "duration": 1},
        {"id": "g", "type": "video_clip", "params": {"path": "assets/clip.gif"}, "duration": 1},
        {"id": "b", "type": "video_clip", "params": {"path": "assets/bad.mp4"}, "duration": 1},
    ])
    (project.root / "assets" / "clip.gif").write_bytes(b"GIF89a")
    (project.root / "assets" / "bad.mp4").write_bytes(b"nope")
    problems = check_project(project)
    assert any("trim: [1.0, 9.0] ends after the clip (4.00 s)" in p for p in problems)
    assert any("area: [60.0, 10.0, 10.0, 10.0] is not inside the clip (64 x 36 px)" in p for p in problems)
    assert any("path: file not found: assets/nope.mp4" in p for p in problems)
    assert any("path: unsupported video type '.gif'" in p for p in problems)
    assert any("path: cannot read video bad.mp4" in p for p in problems)


# ----- renders ---------------------------------------------------------------------------------------


def shown_indices(scene: Any, frames: range) -> list[int]:
    movie = movie_frames(scene)
    return [grey(movie[n]) for n in frames]


def expected_indices(timing: ClipTiming, frames: range) -> list[int]:
    return [min(int((timing.source_time(n / FPS) + 2e-3) * 5), 19) for n in frames]  # 20 frames


AFTER_FADE = range(9, 16)  # the clip has faded in (1.5 s) and the 3.2 s beat is still running


@pytest.mark.render
@pytest.mark.parametrize(
    ("changes", "timing"),
    [
        ({"speed": 2}, ClipTiming(0, 4, speed=2)),                          # 2 s pass, then holds
        ({"trim": [1, 2], "loop": True}, ClipTiming(1, 2, loop=True)),      # frames 5-9 again and again
        ({"fit_duration": True}, ClipTiming(0, 4, speed=4 / 3.2)),          # 4 s fitted into 3.2 s
        ({}, ClipTiming(0, 4)),
    ],
    ids=["speed-hold", "trim-loop", "fit", "plain"],
)
def test_the_clip_plays_on_the_scene_clock(changes: dict[str, Any], timing: ClipTiming, make_project, clip: Path, media: Path) -> None:
    project = load(make_project, clip, [clip_scene(region="bleed", fit="cover", mute=True, **changes)])
    scene = render(project, "v", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert scene._img.timing.speed == pytest.approx(timing.speed)
    assert shown_indices(scene, AFTER_FADE) == expected_indices(timing, AFTER_FADE)


@pytest.mark.render
def test_a_long_hold_warns(make_project, clip: Path, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, clip, [clip_scene(trim=[0, 0.4], mute=True)])
    render(project, "v", media)
    assert "its last frame holds for 2.8 s (loop: true or fit_duration: true keep it moving)" in caplog.text


@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)], ids=["landscape", "portrait"])
@pytest.mark.parametrize(
    "changes",
    [
        {"title": "A clip", "caption": "Under it", "frame": "browser", "url": "example.org", "fit": "cover", "region": "left"},
        {"title": "Bleed", "caption": "On a plate", "region": "bleed", "fit": "contain"},
        {"frame": "phone", "region": "center"},
    ],
    ids=["framed", "bleed", "phone"],
)
@pytest.mark.slow
def test_layouts_render_with_callouts(changes: dict[str, Any], size: tuple[int, int], make_project, clip: Path, media: Path) -> None:
    steps = [{"box": [0.1, 0.1, 0.3, 0.3], "label": "Box"},
             {"callouts": [{"spotlight": [0.5, 0.5, 0.4, 0.4]}, {"arrow": [0.7, 0.7], "label": "Here"}], "focus": True},
             {"circle": [0.5, 0.5], "label": "Back"}]
    project = load(make_project, clip, [clip_scene(n_beats=3, words="one two three four", steps=steps, **changes)])
    scene = render(project, "v", media, size=size, fade=True)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene) + scene.outro, abs=1.5 / FPS)
    assert sorted({n for t in scene.targets for n in t.names}) == sorted(type(scene).target_names(scene.params))
    clip_mob = scene._img
    fw, fh = frame_size(*size)
    if changes.get("region") == "bleed":   # contain: as wide or as high as the frame
        assert clip_mob.width == pytest.approx(fw) or clip_mob.height == pytest.approx(fh)
    else:
        with tempconfig({"frame_width": fw, "frame_height": fh}):
            assert scene.safe_area.contains(clip_mob)
    assert scene.mobjects == []
    assert clip_mob.playback.reader is None   # closed after rendering


@pytest.mark.render
def test_cover_moves_callout_areas_into_the_shown_crop(make_project, clip: Path, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, clip, [clip_scene(region="bleed", fit="cover", mute=True, steps=[{"box": [0.25, 0.25, 0.5, 0.5]}, {"box": [0.0, 0.0, 0.1, 0.1]}], n_beats=2)])
    scene = render(project, "v", media, size=(90, 160))   # portrait: the 16:9 clip is cut at the sides
    area, units = scene._spec_area(scene.params.steps[0].callouts[0])
    x, _, w, _ = scene._img.crop
    assert units == "fraction" and area == pytest.approx([(0.25 - x) / w, 0.25, 0.5 / w, 0.5])
    assert "callout 2 (box) is partly outside the part of the clip that fit: cover shows" in caplog.text


@pytest.mark.render
def test_fit_auto_shows_a_landscape_clip_nearly_square_in_9_16(make_project, clip: Path, media: Path) -> None:
    """Step 57: ``fit: auto`` (the default) is ``contain``, except a landscape clip without
    callouts in a vertical frame: a nearly square part from its middle instead of a thin strip.
    With callouts it keeps the whole picture and the steps focus by themselves."""
    project = load(make_project, clip, [clip_scene(mute=True)])
    portrait = render(project, "v", media, size=(90, 160))
    clip_mob = portrait._img
    assert clip_mob.width / clip_mob.height < 1.3 and clip_mob.crop[2] < 0.8          # cut at the sides
    landscape = render(project, "v", media, size=(160, 90))
    assert landscape._img.width / landscape._img.height == pytest.approx(16 / 9, rel=0.03)
    project = load(make_project, clip, [clip_scene(mute=True, steps=[{"box": [0.1, 0.1, 0.3, 0.3], "label": "Box"}])])
    framed = render(project, "v", media, size=(90, 160))
    assert framed._img.width / framed._img.height == pytest.approx(16 / 9, rel=0.03) and framed._cameras[0] is not None
    assert params().fit == "auto" and params(fit="contain").fit == "contain"


@pytest.mark.slow
@pytest.mark.render
def test_clip_sound_is_mixed_under_the_narration(make_project, clip: Path, media: Path) -> None:
    def sound(**changes: Any) -> Any:
        project = load(make_project, clip, [clip_scene(region="bleed", **changes)])
        writer = render(project, "v", media).renderer.file_writer
        return writer.audio_segment if writer.includes_sound else None

    under, full = sound(), sound(volume=1)
    assert under is not None and full is not None
    assert under.duration_seconds == pytest.approx(3.2 + 0.5, abs=0.05)          # beats + the fade-out
    assert under.rms / full.rms == pytest.approx(0.25, rel=0.1)
    assert sound(mute=True) is None and sound(volume=0) is None


@pytest.mark.slow
@pytest.mark.render
def test_a_take_with_its_own_sound_plays_at_full_volume_in_a_silent_clip_scene(make_project, clip: Path, media: Path) -> None:
    """The route for ``generated_shot.sound: model``: the take, as a file, in a
    ``video_clip`` scene with no beats, so nothing is mixed over it."""
    def segment(scene: dict[str, Any]) -> Any:
        project = load(make_project, clip, [scene])
        (project.root / "takes" / "line").mkdir(parents=True, exist_ok=True)
        (project.root / "takes" / "line" / "1.mp4").write_bytes(clip.read_bytes())
        writer = render(project, "v", media).renderer.file_writer
        return writer.audio_segment if writer.includes_sound else None

    params = {"path": "takes/line/1.mp4", "region": "bleed"}
    silent = segment({"id": "v", "type": "video_clip", "params": params, "beats": [], "duration": 2.0})
    narrated = segment(clip_scene(**params))
    assert silent is not None and narrated is not None
    assert silent.duration_seconds == pytest.approx(2.0, abs=0.1)
    assert narrated.rms / silent.rms == pytest.approx(0.25, rel=0.15)         # the default under narration


@pytest.mark.render
def test_actions_dim_and_highlight_the_moving_clip(make_project, clip: Path, media: Path) -> None:
    acts = [[{"dim": "clip", "until": "v_b3"}], [{"highlight": "clip", "color": "#FF0000"}], None]
    scene_cfg = clip_scene(region="bleed", fit="cover", mute=True)
    scene_cfg["beats"] = beats(*acts, words="one two three four five six")
    project = load(make_project, clip, [scene_cfg])
    scene = render(project, "v", media)
    movie = movie_frames(scene)
    starts = [round(t.start * FPS) for t in scene.beat_log]
    dimmed, tinted = movie[starts[1] - 1], movie[starts[2] - 1]
    assert dimmed[45, 80, 0] < 0.6 * movie[starts[0] + 6][45, 80, 0] + 30          # faded towards the background
    assert int(tinted[45, 80, 0]) - int(tinted[45, 80, 1]) > 30                   # tinted red
    assert scene._img.pixel_array.shape == (1, 2, 4)


@pytest.mark.render
@pytest.mark.slow
def test_dead_air_sees_clip_motion_and_a_held_frame(make_project, clip: Path) -> None:
    words = " ".join(["word"] * 30)   # 7.5 s
    project = load(make_project, clip, [clip_scene(scene_id="held", words=words, trim=[0, 1]),
                                        clip_scene(scene_id="looped", words=words, trim=[0, 1], loop=True)],
                   preview={"width": 160, "height": 90, "fps": 5})
    result = lint_project(project, rules=["dead_air"])
    assert [(f.scene, f.rule) for f in result.findings] == [("held", "dead_air")]


@pytest.mark.slow
@pytest.mark.render
def test_extending_clip_example_renders(make_project, clip: Path, media: Path) -> None:
    text = (Path(__file__).resolve().parents[1] / "docs" / "EXTENDING.md").read_text(encoding="utf-8")
    code = re.search(r"\*\*Video clips\.\*\*.*?```python\n(.*?)```", text, re.S).group(1)
    project = load(make_project, clip, [{"id": "a", "type": "clip_and_note", "beats": beats(None, None, words=WORDS12)}])
    (project.root / "extensions").mkdir(exist_ok=True)
    (project.root / "extensions" / "clip_note.py").write_text("from vidgen.api import *\n\n\n" + code, encoding="utf-8")
    scene = render(Project.load(project.root), "a", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    movie = movie_frames(scene)
    x = round(movie[0].shape[1] * (scene.clip.get_x() / 14.222 + 0.5))
    shown = [grey(movie[n], x=x) for n in (12, 15, 22, 25)]
    assert shown == [2, 5, 2, 5] and scene.clip.playback.reader is None   # a 2 s loop, closed


# ----- a hard cut (fade: false) ----------------------------------------------------------------------


def test_fade_false_has_no_outro_and_the_plan_agrees(make_project, clip: Path) -> None:
    from vidgen.videoplan import VideoPlan, scene_outro

    project = load(make_project, clip, [clip_scene(fade=False)])
    spec = project.config.scenes[0]
    with extensions.project_session(project):
        assert scene_outro(spec) == 0.0 and cls_of("video_clip").outro_seconds({}) == 0.5
        assert VideoPlan(project, 5).scenes[0].duration == pytest.approx(3.2)   # the beat, no fade-out


def test_fade_must_be_a_real_boolean() -> None:
    assert "fade" in cls_of("video_clip").Params.model_fields
    with pytest.raises(ValueError):
        cls_of("video_clip").Params(path="a.mp4", fade="no")


@pytest.mark.render
def test_a_hard_cut_shows_the_clip_from_the_first_frame_and_adds_nothing(make_project, clip: Path, media: Path) -> None:
    project = load(make_project, clip, [clip_scene(region="bleed", fit="cover", mute=True, fade=False)])
    scene = render(project, "v", media)
    movie = movie_frames(scene)
    assert len(movie) == 16   # 3.2 s at 5 fps: no 0.5 s fade-out
    # the first frame is the clip's frame 0 (a neutral grey of about 11.6), not the bluish theme background (#0E1116) a fade in starts from
    first = movie[0].reshape(-1, 3).mean(axis=0)
    assert grey(movie[0]) == 0 and abs(float(first.mean()) - 11.64) <= 2.5 and float(first.max() - first.min()) <= 2
    assert grey(movie[1]) == 1   # and the clip is playing
    assert movie[-1].mean() > 15   # no fade to black at the end


# ----- the end of a film (fade_out) and a title over the footage (title_over) -------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"fade_out": 1.0}, "fade: false"),
        ({"title_over": {"end": 3}}, "needs title: and region: bleed"),
        ({"title": "T", "title_over": {"end": 3}}, "needs title: and region: bleed"),
        ({"title": "T", "region": "bleed", "title_over": {"start": 1, "end": 2, "fade": 0.7}}, "no room"),
    ],
)
def test_fade_out_and_title_over_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(**changes)


def test_title_over_fades_in_and_out_at_its_times() -> None:
    when = params(title="T", region="bleed", title_over={"start": 0.6, "end": 3.4}).title_over
    assert [round(when.opacity(t), 3) for t in (0.0, 0.6, 0.95, 1.3, 2.0, 3.05, 3.4, 4.0)] == [0.0, 0.0, 0.5, 1.0, 1.0, 0.5, 0.0, 0.0]


@pytest.mark.render
def test_fade_out_ends_on_black_and_title_over_shows_between_its_times(make_project, clip: Path, media: Path) -> None:
    scene = {"id": "v", "type": "video_clip", "duration": 3.0,
             "params": {"path": "assets/clip.mp4", "region": "bleed", "fit": "cover", "mute": True, "fade": False, "fade_out": 1.0,
                        "title": "Blue Hour", "title_over": {"start": 0.4, "end": 1.6, "fade": 0.2}}}
    project = load(make_project, clip, [scene])
    movie = movie_frames(render(project, "v", media))
    assert len(movie) == 15   # 3 s at 5 fps: the fade is inside the scene's length
    assert movie[0].max() < 60 and movie[5].max() > 200   # no title at 0 s; white letters at 1 s
    assert movie[9].max() < 1.6 * float(movie[9].mean()) + 10   # gone by 1.8 s: only the clip's grey
    levels = [float(f.mean()) for f in movie]
    assert levels[-1] < 1.0 and levels[9] > levels[11] > levels[13] > levels[-1]   # the last 5 frames fade to black
