"""``vidgen at``: the scene, beat, lines and word at a time of the film (hand-written timings, small made-up frames)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from PIL import Image
from test_captions import alignment_of, tone
from test_json_output import run_json
from test_outdated_video import joined_timings

from vidgen import cli, film_at, sheets
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.speech import write_alignment

CONFIG = """title: T
output: film
scenes:
  - id: sales
    type: text_card
    params: {text: Sales}
    beats:
      - text: Sales went up from three to five.
      - text: They go on.
  - id: costs
    type: text_card
    params: {text: Costs}
    beats:
      - text: Costs went down by half.
      - text: So they did.
"""
LINES = {"sales": 4, "sales_b1": 8, "sales_b2": 9, "costs": 10, "costs_b1": 14, "costs_b2": 15}


def beat(beat_id: str, start: float, end: float, text: str, source: str = "estimate") -> dict[str, Any]:
    return {"id": beat_id, "start": start, "end": end, "source": source, "text": text}


def film_timings() -> dict[str, Any]:
    """10 s at 10 fps: a crossfade from 5.5 to 6 s, and two beats at once from 8 to 8.5 s."""
    return {
        "duration": 10.0,
        "scenes": [
            {"id": "sales", "type": "text_card", "start": 0.0, "duration": 6.0, "beats": [
                beat("sales_b1", 0.0, 3.5, "Sales went up from three to five."), beat("sales_b2", 4.0, 5.7, "They go on.")]},
            {"id": "costs", "type": "text_card", "start": 5.5, "duration": 4.5, "transition": {"type": "crossfade", "overlap": 0.5}, "beats": [
                beat("costs_b1", 6.0, 8.5, "Costs went down by half."), beat("costs_b2", 8.0, 9.0, "So they did.")]},
        ],
    }


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project whose film :func:`film_timings` describes; frame ``n`` is a flat picture of grey ``n``."""
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "video.yaml").write_text(CONFIG, encoding="utf-8")
    monkeypatch.setattr(film_at, "source_video", lambda *_: (folder / "film.mp4", film_timings()))
    monkeypatch.setattr(film_at, "probe", lambda _path: (64, 36, 10.0))
    monkeypatch.setattr(film_at, "grab_frames", lambda _path, _fps, frames, width: {n: np.full((36, min(width, 64), 3), n, np.uint8) for n in frames if n < 100})
    return folder


@pytest.mark.parametrize(("text", "seconds"), [
    ("83.5", 83.5), ("0", 0.0), (".5", 0.5), ("5.", 5.0), ("-2", -2.0), ("0:02", 2.0), ("1:23.5", 83.5), ("75:12", 4512.0), ("1:02:03", 3723.0), ("1:02:03.25", 3723.25),
])
def test_parse_time(text: str, seconds: float) -> None:
    assert sheets.parse_time(text) == seconds


@pytest.mark.parametrize("text", ["", "abc", "nan", "inf", "1e3", "1:75", "1:5", "1:60:00", "1:2:03", ":30", "-1:00", "1:02:03:04", "1,5", " 1", "1 ", "9" * 400])
def test_parse_time_refuses(text: str) -> None:
    with pytest.raises(ValueError, match="not a time"):
        sheets.parse_time(text)


def test_format_time_with_decimals() -> None:
    assert [sheets.format_time(75.25), sheets.format_time(59.999, 2), sheets.format_time(3.0666667, 3)] == ["1:15.2", "1:00.00", "0:03.067"]


def test_the_project_is_told_from_the_times() -> None:
    split = cli._project_and_times
    assert split(["1", "0:02"]) == (".", [1.0, 2.0])
    assert split(["my film", "3"]) == split(["3", "my film"]) == ("my film", [3.0])
    assert split(["./12", "3"]) == ("./12", [3.0])
    for values, wrong in ((["."], "'.'"), ([".", "1:75", "2"], "'1:75'")):
        with pytest.raises(VidgenError, match=f"not a time: {wrong}"):
            split(values)


def test_times_may_follow_an_option(capsys: pytest.CaptureFixture[str]) -> None:
    parse = cli.build_parser().parse_args
    for argv in ([".", "--preview", "0:01", "2"], ["--preview", ".", "--around", "3", "0:01", "2"], [".", "0:01", "--preview", "2"]):
        args = parse(["at", *argv])
        assert (args.times, args.preview) == ([".", "0:01", "2"], True)
    assert cli.main(["at", ".", "--preview", "--bogus", "1"]) == 2 and cli.main(["export", "gif", ".", "--preview", "1"]) == 2
    assert [line for line in capsys.readouterr().err.splitlines() if "unrecognized" in line] == [
        "vidgen: error: unrecognized arguments: --bogus 1", "vidgen: error: unrecognized arguments: 1"]


def test_export_takes_the_same_times(capsys: pytest.CaptureFixture[str]) -> None:
    args = cli.build_parser().parse_args(["export", "gif", ".", "--from", "0:02", "--to", "1:02.5"])
    assert (args.from_, args.to) == (2.0, 62.5)
    assert cli.main(["export", "gif", ".", "--from", "soon"]) == 2
    assert "argument --from: not a time: 'soon'" in capsys.readouterr().err


def moment(root: Path, time: float) -> film_at.FilmMoment:
    [found] = film_at.look_at(Project.load(root), True, [time]).moments
    return found


def test_a_moment_in_one_scene(root: Path) -> None:
    m = moment(root, 1.25)
    assert (m.time, m.frame, m.transition, m.after, m.before, m.sheet) == (1.25, 12, None, None, None, None)
    [scene], [said] = m.scenes, m.beats
    assert (scene.id, scene.type, scene.offset, scene.file, scene.line) == ("sales", "text_card", 1.25, "video.yaml", LINES["sales"])
    assert (said.id, said.offset, said.line, said.text) == ("sales_b1", 1.25, LINES["sales_b1"], "Sales went up from three to five.")
    assert said.words == film_at.WordsAt("went", "Sales [went] up from three to", "estimate")
    assert m.picture == root / "exports" / "at" / "film_preview_0001.250s.png"
    with Image.open(m.picture) as picture:
        assert picture.size == (64, 36) and picture.getpixel((0, 0)) == (12, 12, 12)


def test_two_scenes_in_a_crossfade(root: Path) -> None:
    m = moment(root, 5.5)   # the first frame of the scene coming in
    assert m.transition == "crossfade" and [(s.id, s.offset) for s in m.scenes] == [("costs", 0.0), ("sales", 5.5)]
    assert [b.id for b in m.beats] == ["sales_b2"]
    assert [s.id for s in moment(root, 5.499).scenes] == ["sales"] and [s.id for s in moment(root, 6.0).scenes] == ["costs"]


def test_a_rounded_time_gives_the_frame_that_starts_then() -> None:
    """``timings.json`` has 1/3 s as 0.333333: the scene that starts then and the picture before it do not go together."""
    for fps in (7, 15, 24, 30, 60):
        for frame in range(10 * fps):
            assert film_at.frame_at(round(frame / fps, 6), 10.0, fps) == frame
            label = film_at._frame_label(frame, fps)
            assert film_at.frame_at(sheets.parse_time(label), 10.0, fps) == frame
    assert film_at.frame_at(0.333, 10.0, 30) == 9


def test_between_two_beats_and_two_beats_at_once(root: Path) -> None:
    between, after_all = moment(root, 3.7), moment(root, 9.5)
    assert (between.beats, between.after, between.before) == ([], "sales_b1", "sales_b2")
    assert (after_all.beats, after_all.after, after_all.before) == ([], "costs_b2", None)
    assert [(b.id, b.line) for b in moment(root, 8.2).beats] == [("costs_b1", LINES["costs_b1"]), ("costs_b2", LINES["costs_b2"])]


def test_the_ends_of_the_film(root: Path) -> None:
    last = moment(root, 10.0)
    assert (last.time, last.frame, [s.id for s in last.scenes]) == (10.0, 99, ["costs"])
    for time, message in ((90.0, r"1:30\.000 is after the end: film\.mp4 lasts 0:10\.000"), (-1.0, "cannot be negative: -1")):
        with pytest.raises(VidgenError, match=message):
            moment(root, time)
    assert [p.name for p in (root / "exports" / "at").iterdir()] == ["film_preview_0010.000s.png"]


def test_a_scene_that_is_gone_and_a_beat_with_other_words(root: Path) -> None:
    data = yaml.safe_load(CONFIG)
    data["scenes"][0]["beats"][0]["text"] = "Sales fell."
    del data["scenes"][1]
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    gone = moment(root, 6.5)
    assert [(p.line, p.in_config) for p in (*gone.scenes, *gone.beats)] == [(None, False)] * 2
    text = film_at.look_text(film_at.look_at(Project.load(root), True, [5.6, 1.0]))
    assert "costs (text_card), 0.10 s into it  (no longer in the config)" in text
    assert "sales (text_card), 5.60 s into it, going out (crossfade)  video.yaml:" in text
    assert "Sales [went] up from three to  (estimated)" in text   # the film's words


def test_words_are_timed_by_the_voice_when_its_timings_fit(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    timings, text = film_timings(), "Costs went down by half."
    timings["scenes"][1]["beats"][0]["source"] = "audio"
    monkeypatch.setattr(film_at, "source_video", lambda *_: (root / "film.mp4", timings))
    project = Project.load(root)
    mp3 = tone(project.audio_dir / "costs_b1.mp3", 0.2, 1.8, 0.5)
    assert moment(root, 6.4).beats[0].words.source == "estimate"
    write_alignment(project.audio_dir, "costs_b1", text, mp3.read_bytes(), alignment_of(text, start=0.5, step=0.05))
    # "went" is said from 6.8 to 7.0 s
    assert [moment(root, t).beats[0].words for t in (6.1, 6.79, 6.81)] == [
        film_at.WordsAt(None, "Costs went down by half.", "audio"), film_at.WordsAt("Costs", "[Costs] went down by half.", "audio"),
        film_at.WordsAt("went", "Costs [went] down by half.", "audio"),
    ]
    timings["scenes"][1]["beats"][0]["text"] = "Costs rose by half."   # the voice says another text now
    assert moment(root, 6.4).beats[0].words.source == "estimate"


def test_sheet_frames_stop_at_the_ends_of_the_film() -> None:
    assert film_at.sheet_frames(5.0, 1.0, 5, 10.0, 10.0) == [40, 45, 50, 55, 60]
    assert film_at.sheet_frames(0.2, 1.0, 5, 10.0, 10.0) == [0, 2, 7, 12]
    assert film_at.sheet_frames(9.8, 1.0, 5, 10.0, 10.0) == [88, 93, 98, 99]
    assert film_at.sheet_frames(5.0, 0.1, 9, 10.0, 10.0) == [49, 50, 51]


def test_the_sheet_and_the_json(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    labels: list[str] = []
    contact_sheet = film_at.contact_sheet
    monkeypatch.setattr(film_at, "contact_sheet", lambda tiles, columns: labels.extend(label for _, label in tiles) or contact_sheet(tiles, columns))
    code, doc, _ = run_json(["at", str(root), "5.4", "0:01", "--around", "0.2", "--count", "4", "--preview", "--json"], capsys)
    assert code == 0 and doc["command"] == "at" and (doc["preview"], doc["duration"], doc["fps"]) == (True, 10.0, 10.0)
    assert labels[:5] == ["0:05.20  sales", "0:05.30  sales", "> 0:05.40  sales", "0:05.50  costs", "0:05.60  costs"]
    first, second = doc["moments"]
    assert Path(first["sheet"]).name == "film_preview_0005.400s_around_0.2s.png" and Path(first["sheet"]).is_file() and Path(second["picture"]).is_file()
    assert second["scenes"] == [{"id": "sales", "type": "text_card", "offset": 1.0, "file": "video.yaml", "line": 4, "in_config": True}]
    assert second["beats"][0]["words"]["source"] == "estimate"
    for options in (["--count", "5"], ["--around", "0"], ["--around", "31"], ["--around", "1", "--count", "26"]):
        assert cli.main(["at", str(root), "1", *options]) == 1


def test_a_picture_the_config_names_is_not_replaced(root: Path) -> None:
    named = root / "exports" / "at" / "film_preview_0001.000s.png"
    named.parent.mkdir(parents=True)
    named.write_bytes(b"mine")
    data = yaml.safe_load(CONFIG)
    data["scenes"].append({"id": "pic", "type": "image", "params": {"path": "exports/at/film_preview_0001.000s.png"}, "duration": 1})
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(VidgenError, match="film_preview_0001"):
        moment(root, 1.0)
    assert named.read_bytes() == b"mine"


def test_a_real_film(make_project: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    scene = {"id": "a", "type": "text_card", "params": {"text": "A"}, "duration": 1}
    root = make_project({"title": "T", "output": "out", "transition": "cut", "scenes": [scene]})
    assert cli.main(["at", str(root), "0"]) == 1
    assert "no rendered video out.mp4 to look at" in capsys.readouterr().err
    project = Project.load(root)
    video, timings = project.output_path(False), project.render_dir(False) / "timings.json"
    video.parent.mkdir(parents=True)
    timings.parent.mkdir(parents=True)
    ff.run_ffmpeg(ff.find_ffmpeg(), ["-f", "lavfi", "-i", "testsrc=size=160x90:rate=10:duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], "writing the test video")
    joined = joined_timings(project)
    joined["scenes"][0]["type"] = "text_card"
    timings.write_text(json.dumps(joined), encoding="utf-8")
    code, doc, _ = run_json(["at", str(root), "1", "--json"], capsys)
    assert code == 0 and doc["warnings"] == [] and doc["moments"][0]["frame"] == 9
    with Image.open(doc["moments"][0]["picture"]) as picture:
        assert picture.size == (160, 90)
    scene["params"]["text"] = "B"
    make_project({"title": "T", "output": "out", "transition": "cut", "scenes": [scene]})
    code, doc, _ = run_json(["at", str(root), "0.5", "--json"], capsys)
    assert code == 0 and ["is out of date" in doc["warnings"][0]["message"], doc["warnings"][1]["message"]] == [True, "file lines are of the config as it is now"]
