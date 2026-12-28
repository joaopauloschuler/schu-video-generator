"""``render: {crf, max_mb}``: the quality or the size of the final MP4."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import av
import pytest

from conftest import minimal_config
from test_color_tags import NEW, _colors
from test_join_sync import FPS, _pictures, _scenes
from test_render import make_tone
from vidgen.config import RenderConfig
from vidgen.errors import VidgenError
from vidgen.export import keyframe_times
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.render import pipeline, size_limit
from vidgen.render.encode_colors import BT709_MATRIX
from vidgen.render.pipeline import JoinParts, _update_video_record, join_scenes, plan_render, render_project
from vidgen.render.size_limit import MEGABYTE, encode_text, least_bytes, write_film
from vidgen.video_length import planned_length

MakeProject = Callable[..., Path]
SOUND = 40_000   # bytes of the sound and tables of the fake films
FRAMES = 40

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not found on PATH")


@pytest.mark.parametrize("values", [{"crf": 22}, {"crf": 36}, {"max_mb": 0}, {"max_mb": float("inf")}])
def test_values_out_of_range_are_refused(values: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        RenderConfig(**values)


# ----- the refusal before a render ---------------------------------------------------------------


def narrated(make_project: MakeProject, max_mb: float | None = None) -> Project:
    """A project whose first beat has a voice of 4 seconds."""
    root = make_project(minimal_config(**({} if max_mb is None else {"render": {"max_mb": max_mb}})))
    make_tone(root / "audio" / f"{next(Project.load(root).beats())[1].id}.mp3", 4.0)
    return Project.load(root)


def test_the_least_size_counts_the_narration_there_is(make_project: MakeProject) -> None:
    silent = Project.load(make_project(minimal_config()))
    fmt, seconds = silent.config.format, planned_length(silent).seconds
    assert seconds is not None
    assert least_bytes(silent) == pytest.approx(0.0002 * fmt.width * fmt.height * fmt.fps * seconds / 8)
    project = narrated(make_project)
    assert least_bytes(project) - least_bytes(project, no_audio=True) == pytest.approx(0.5 * 192_000 / 8 * 4.0, rel=0.03)
    at_192k = least_bytes(project)
    project.config.audio.bitrate = "320k"   # a quiet telephone voice takes 127 kbit/s of it
    assert least_bytes(project) == at_192k


def test_an_impossible_limit_is_refused_before_a_scene_is_drawn(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ff, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(pipeline, "_render_scenes", lambda *_args: pytest.fail("a scene was drawn"))
    project = narrated(make_project, max_mb=0.02)
    for render in (plan_render, render_project):
        with pytest.raises(VidgenError, match=r"render\.max_mb: 0\.02 MB is too small: this film needs at least 0\.0[5-9] MB; raise it"):
            render(project)
    plan_render(project, preview=True)
    plan_render(narrated(make_project, max_mb=0.2))


# ----- the encode, with a fake encoder -----------------------------------------------------------


class Encoder:
    """Stands in for ffmpeg: second passes write pictures of ``sizes`` bytes, one after the other."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, joins: dict[int | None, int], sizes: tuple[int, ...] = ()) -> None:
        self.work, self.output = tmp_path / "work", tmp_path / "film.mp4"
        self.work.mkdir()
        self.output.write_bytes(b"old film")
        self.joins, self.sizes = joins, list(sizes)
        self.joined: list[int | None] = []
        self.passes: list[list[str]] = []
        monkeypatch.setattr(ff, "run_ffmpeg", self.run)
        monkeypatch.setattr(ff, "find_ffmpeg", lambda: "ffmpeg")
        monkeypatch.setattr(ff, "color_matrix", lambda _video: BT709_MATRIX)
        monkeypatch.setattr(size_limit, "_video_bytes", lambda film: film.stat().st_size - SOUND)

    def join(self, path: Path, crf: int | None) -> None:
        self.joined.append(crf)
        path.write_bytes(bytes(SOUND + self.joins[crf]))

    def run(self, _exe: str, args: list[str], _what: str) -> None:
        """A size of 0 stands for x264's refusal of the rate."""
        assert self.output.read_bytes() == b"old film"
        self.passes.append(args)
        if args[args.index("-pass") + 1] == "1":
            (self.work / "two_pass-0.log").write_text("statistics", encoding="utf-8")
        elif size := self.sizes.pop(0):
            Path(args[-1]).write_bytes(bytes(SOUND + size))
        else:
            raise VidgenError("[libx264] requested bitrate is too low. estimated minimum is 700 kbps")

    def rates(self) -> list[int]:
        return [int(args[args.index("-b:v") + 1].removesuffix("k")) for args in self.passes]

    def write(self, **settings: Any) -> dict[str, Any]:
        return write_film(self.join, self.output, self.work, RenderConfig(**settings), FRAMES, 10, [15])

    def files(self) -> list[str]:
        return sorted(p.name for p in self.output.parent.rglob("*") if p.is_file())


@pytest.mark.parametrize(("settings", "joined", "size", "text"), [
    ({"crf": 25}, [25], 300_000, "CRF 25, 0.34 MB"),
    ({"max_mb": 0.6}, [None], 500_000, "0.54 MB, within the limit of 0.6 MB"),
    ({"crf": 25, "max_mb": 0.4}, [25], 300_000, "CRF 25, 0.34 MB (limit 0.4 MB)"),
    ({"crf": 30, "max_mb": 0.6}, [30, None], 500_000, "0.54 MB, within the limit of 0.6 MB"),
])
def test_a_film_that_fits_is_joined_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: dict[str, Any], joined: list[int | None], size: int, text: str,
) -> None:
    encoder = Encoder(tmp_path, monkeypatch, {None: 500_000, 25: 300_000, 30: 700_000})
    record = encoder.write(**settings)
    assert encoder.joined == joined and encoder.passes == [] and encoder.files() == ["film.mp4"]
    assert encoder.output.stat().st_size == record["bytes"] == SOUND + size
    assert encode_text(record) == text


def test_two_passes_start_from_the_plain_join_and_go_down_to_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    encoder = Encoder(tmp_path, monkeypatch, {None: 900_000, 25: 700_000}, sizes=(240_000, 201_000, 199_000))
    record = encoder.write(crf=25, max_mb=0.24)   # 200 kB for the pictures of 4 seconds: 400 kbit/s
    assert encoder.joined == [25, None]
    assert encoder.rates() == [388, 388, 316, 308]   # 0.97 of it in both passes, then 0.98 of what the last file shows
    assert record == {"method": "two_pass", "crf": None, "video_kbps": 308, "bytes": 239_000, "max_mb": 0.24}
    assert encode_text(record) == "two passes at 308 kbit/s, 0.24 MB (limit 0.24 MB)"
    assert encoder.output.stat().st_size == 239_000 and encoder.files() == ["film.mp4"]
    first, second = encoder.passes[:2]
    shared = first.index("-b:v")
    assert first[:shared] == second[:shared] and first[first.index("-force_key_frames") + 1] == "1.450000"


@pytest.mark.parametrize(("max_mb", "sizes", "message"), [
    (0.24, (240_000, 230_000, 215_000, 220_000), r"the smallest file possible has about 0\.26 MB; set max_mb: 0\.3 or more, or make the film smaller"),
    (0.24, (0,), r"the smallest file possible has about 0\.41 MB; set max_mb: 0\.5 or more"),   # 700 kbit/s for 4 seconds, 5 % more
    (0.24, (240_000, 0), r"the smallest file possible has about 0\.28 MB; set max_mb: 0\.3 or more"),
    (0.03, (), r"the sound and tables of this film alone take 0\.04 MB; raise it"),
])
def test_a_film_that_never_fits_leaves_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, max_mb: float, sizes: tuple[int, ...], message: str,
) -> None:
    encoder = Encoder(tmp_path, monkeypatch, {None: 900_000}, sizes)
    with pytest.raises(VidgenError, match=message):
        encoder.write(max_mb=max_mb)
    assert encoder.sizes == [] and encoder.output.read_bytes() == b"old film" and encoder.files() == ["film.mp4"]


def test_a_failed_encode_leaves_the_old_film(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    encoder = Encoder(tmp_path, monkeypatch, {None: 900_000})
    with pytest.raises(IndexError):   # no size left: the second pass fails
        encoder.write(max_mb=0.24)
    assert encoder.output.read_bytes() == b"old film" and encoder.files() == ["film.mp4"]


def test_a_film_that_a_hook_makes_too_large_is_told(make_project: MakeProject, caplog: pytest.LogCaptureFixture) -> None:
    project = Project.load(make_project(minimal_config(render={"max_mb": 0.5})))
    film, timings_file = project.output_path(False), project.root / "timings.json"
    film.parent.mkdir(parents=True)
    timings: dict[str, Any] = {"encode": {"method": "join", "crf": None, "video_kbps": None, "bytes": 400_000, "max_mb": 0.5}}
    timings_file.write_text(json.dumps(timings), encoding="utf-8")
    for size, warned in ((450_000, False), (600_000, True)):
        film.write_bytes(bytes(size))
        _update_video_record(project, film, timings_file, timings)
        assert timings == json.loads(timings_file.read_text(encoding="utf-8")) and timings["encode"]["bytes"] == size
        assert (f"a post_render hook made {film.name} larger than render.max_mb: 0.60 MB, the limit is 0.5 MB" in caplog.text) == warned


# ----- the join ----------------------------------------------------------------------------------


def test_only_a_final_render_with_a_key_changes_the_join(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    def arguments(preview: bool, **settings: Any) -> tuple[list[str], dict[str, Any]]:
        project = Project.load(make_project(minimal_config(render=settings)))
        folder = project.root
        timings = {"scenes": [{"start": 0.0}, {"start": 0.3}]}
        parts = JoinParts(timings, [folder / "a.mp4", folder / "b.mp4"], [3, 4], [], None, None, [0, 0], ["fade", "fade"], [], folder / "metadata.txt")
        monkeypatch.setattr(pipeline, "prepare_join", lambda *_args: parts)
        project.render_dir(preview).joinpath("padded").mkdir(parents=True, exist_ok=True)
        join_scenes(project, preview, True, "ffmpeg")
        return calls.pop(), timings

    calls: list[list[str]] = []

    def run(_exe: str, args: list[str], _what: str) -> None:
        calls.append(args)
        Path(args[-1]).write_bytes(b"film")

    monkeypatch.setattr(ff, "run_ffmpeg", run)
    for preview in (False, True):
        plain, timings = arguments(preview)
        assert plain[plain.index("-c:v") + 1] == "copy" and "-filter_complex" not in plain and "-force_key_frames" not in plain
        assert "encode" not in timings
        if preview:
            assert arguments(True, crf=30, max_mb=0.0001) == (plain, timings)
    encoded, timings = arguments(False, crf=30)
    assert encoded[encoded.index("-crf") + 1] == "30" and "-force_key_frames" in encoded and timings["encode"]["method"] == "crf"


@needs_ffmpeg
@pytest.mark.slow
@pytest.mark.parametrize("settings", [{"crf": 25}, {"max_mb": 0.1}], ids=["crf", "two_pass"])
def test_a_real_film_keeps_everything_but_its_size(tmp_path: Path, settings: dict[str, Any]) -> None:
    def join(path: Path, crf: int | None) -> None:
        ff.join(ff.find_ffmpeg(), videos, audios, path, work, frames=frames, fps=FPS, metadata=metadata, language="por", crf=crf, keyframes=starts)

    def contents(path: Path) -> tuple[Any, ...]:
        with av.open(str(path)) as container:
            tags = {key: container.metadata.get(key) for key in ("title", "artist", "comment")}
            chapters = [(c["start"], c["end"], c["metadata"]["title"]) for c in container.chapters()]
            language = container.streams.audio[0].metadata["language"]
            return tags, chapters, language, [(packet.pts, bytes(packet)) for packet in container.demux(audio=0)]

    frames, starts = [23, 14, 25], [23, 37]
    videos, audios = _scenes(tmp_path, frames)
    for k, video in enumerate(videos):   # large pictures: noise beside the numbers
        noisy = tmp_path / f"noisy{k}.mp4"
        ff.run_ffmpeg(ff.find_ffmpeg(), [
            "-i", str(video), "-f", "lavfi", "-i", f"nullsrc=s=48x80:r={FPS},geq=random(1)*255:128:128", "-filter_complex",
            "[0:v][1:v]vstack=shortest=1,format=yuv420p[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", *ff.color_tags(BT709_MATRIX), str(noisy),
        ], "adding noise")
        videos[k] = noisy
    metadata = tmp_path / "metadata.txt"
    metadata.write_text(";FFMETADATA1\ntitle=Noise\nartist=Ana\ncomment=two\\\nlines\n"
                        "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=767\ntitle=One\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=767\nEND=2067\ntitle=Two\n",
                        encoding="utf-8", newline="\n")
    work, plain, film = tmp_path / "work", tmp_path / "plain.mp4", tmp_path / "film.mp4"
    work.mkdir()
    join(plain, None)
    record = write_film(join, film, work, RenderConfig(**settings), sum(frames), FPS, starts)
    size = film.stat().st_size
    assert record["bytes"] == size < plain.stat().st_size and size <= settings.get("max_mb", 1) * MEGABYTE
    assert contents(film) == contents(plain) and contents(film)[0]["title"] == "Noise" and len(contents(film)[1]) == 2
    assert _pictures(film) == _pictures(plain) and [number for _, number in _pictures(film)] == list(range(sum(frames)))
    assert {round(time * FPS) for time in keyframe_times(film)} >= {0, *starts}
    assert _colors(film) == NEW
    assert not list(work.glob("*.mp4")) and not list(work.glob("two_pass*")) and not list(tmp_path.glob("*partial*"))
