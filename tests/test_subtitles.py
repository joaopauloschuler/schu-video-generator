"""SRT generation from timings (no rendering)."""

from __future__ import annotations

import html
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import minimal_config

from vidgen.cli import check_project
from vidgen.delivery import Part, mix_parts, write_parts
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.ffmpeg import find_ffmpeg
from vidgen.render.pipeline import subtitle_cues, video_cues
from vidgen.speech import WordTime
from vidgen.subtitles import (
    Cue,
    beat_cues,
    cues_between,
    cues_from_timings,
    file_problems,
    format_srt,
    format_time,
    one_at_a_time,
    parse_srt,
    read_srt,
    split_text,
    subtitle_file,
    write_srt,
    write_subtitles,
)


def test_format_time() -> None:
    assert format_time(0) == "00:00:00,000"
    assert format_time(3.0004) == "00:00:03,000"
    assert format_time(61.2346) == "00:01:01,235"
    assert format_time(3725.5) == "01:02:05,500"
    assert format_time(-0.001) == "00:00:00,000"


def test_split_text_short_and_long() -> None:
    assert split_text("  Hello   world. ") == ["Hello world."]
    long = " ".join(["word"] * 40)  # 199 chars
    parts = split_text(long)
    assert len(parts) == 3
    for part in parts:
        lines = part.split("\n")
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)
    assert " ".join(p.replace("\n", " ") for p in parts) == long


def test_beat_cues_follow_the_word_times() -> None:
    text = "a" * 40 + " " + "b" * 40 + " " + "c" * 40  # 3 lines -> cues of 2 lines and 1 line
    cues = beat_cues(10.0, 13.0, text)
    assert [c.text for c in cues] == ["a" * 40 + "\n" + "b" * 40, "c" * 40]
    assert cues[0].start == 10.0 and cues[-1].end == pytest.approx(13.0)
    assert cues[0].end == cues[1].start
    # three words of one syllable and 40 letters each: the second cue starts at the third word
    assert cues[0].end - cues[0].start == pytest.approx(2.0)
    # given word times (e.g. from the MP3's speech or a TTS alignment), a cue starts at its first word
    words = [WordTime("a" * 40, 10.2, 10.5), WordTime("b" * 40, 10.6, 11.0), WordTime("c" * 40, 12.5, 12.9)]
    timed = beat_cues(10.0, 13.0, text, words=words)
    assert [(c.start, c.end) for c in timed] == [(10.0, 12.5), (12.5, 13.0)]


def test_cues_break_at_phrase_boundaries() -> None:
    text = "First, you write the narration as a list of short beats, and then you render a preview of every scene in the video."
    parts = split_text(text)
    assert parts == [
        "First, you write the narration\nas a list of short beats,",
        "and then you render a preview\nof every scene in the video.",
    ]
    # a new sentence starts a line rather than the middle of one
    assert split_text("Icon grids reveal one item per beat. A storyboard shows every beat at a glance.") == [
        "Icon grids reveal one item per beat.\nA storyboard shows every beat at a glance."
    ]


def test_cues_from_timings_and_srt_format(tmp_path: Path) -> None:
    timings = {
        "scenes": [
            {"id": "a", "start": 0.0, "beats": [{"id": "a_b1", "start": 0.0, "end": 1.25, "text": "Olá, João!"}]},
            {"id": "quiet", "start": 1.6, "beats": []},
            {"id": "b", "start": 2.6, "beats": [{"id": "b_b1", "start": 2.6, "end": 4.0, "text": "Second."}]},
        ]
    }
    cues = cues_from_timings(timings)
    assert cues == [Cue(0.0, 1.25, "Olá, João!"), Cue(2.6, 4.0, "Second.")]
    srt = tmp_path / "x.srt"
    write_srt(srt, timings)
    assert srt.read_text(encoding="utf-8") == (
        "1\n00:00:00,000 --> 00:00:01,250\nOlá, João!\n\n2\n00:00:02,600 --> 00:00:04,000\nSecond.\n"
    )
    assert format_srt([]) == ""


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("A std::vector<int> grows.", "A std::vector<\u2060int> grows."),
        ("if x<5 and y>3", "if x<\u20605 and y>3"),
        ("a < b and\nc > d", "a <\u2060 b and\nc > d"),   # closed on the next line
        ("map<int, list<int>>", "map<\u2060int, list<\u2060int>>"),
        ("x < 5", "x < 5"),
        ("y > 3, x < 5 & {b}", "y > 3, x < 5 & {b}"),
    ],
)
def test_srt_keeps_text_in_angle_brackets(text: str, written: str) -> None:
    assert format_srt([Cue(0.0, 1.0, text), Cue(1.0, 2.0, "so 3 > 2")]) == (
        f"1\n00:00:00,000 --> 00:00:01,000\n{written}\n\n2\n00:00:01,000 --> 00:00:02,000\nso 3 > 2\n"
    )


def test_ffmpeg_shows_the_text_in_angle_brackets() -> None:
    srt = format_srt([Cue(0.0, 1.0, "A std::vector<int> grows."), Cue(1.0, 2.0, "if x<5 and y>3")])
    command = [find_ffmpeg(), "-v", "error", "-f", "srt", "-i", "-", "-f", "webvtt", "-"]
    vtt = subprocess.run(command, input=srt.encode("utf-8"), capture_output=True, check=True).stdout.decode("utf-8")
    shown = html.unescape(vtt).replace("\u2060", "")
    assert "A std::vector<int> grows." in shown and "if x<5 and y>3" in shown


# ----- subtitles from a file -------------------------------------------------------------------------

Make = Callable[..., Path]


def test_an_srt_file_is_read_as_players_read_it(tmp_path: Path) -> None:
    file = tmp_path / "film.srt"
    file.write_bytes(
        b"\xef\xbb\xbf1\r\n00:00:01,000 --> 00:00:02,500 X1:10\r\n<i>Ol\xc3\xa1</i>\r\n{\\an8}two\r\n\r\n  \r\n01:02.5 --> 1:00:03.250\r\na < b\r\n"
    )
    assert read_srt(file) == [Cue(1.0, 2.5, "Olá\ntwo"), Cue(62.5, 3603.25, "a < b")]
    assert parse_srt("\n\n") == []
    cues = [Cue(0.0, 1.0, "vector<int> and <b>")]
    assert parse_srt(format_srt(cues)) == cues   # what vidgen wrote as text stays text


@pytest.mark.parametrize(("text", "message"), [
    ("1\n00:00:01,000 --> 00:00:02,000\nA\n\nstray\n", r"block 2 \(line 5\): expected times such as .*, not 'stray'"),
    ("1\n00:00:01,000 -> 00:00:02,000\nA\n", r"block 1 \(line 2\): expected times .*, not '00:00:01,000 -> 00:00:02,000'"),
    ("1\n00:00:02,000 --> 00:00:01,000\nA\n", r"block 1 \(line 2\): it ends at 00:00:01,000, not after its start at 00:00:02,000"),
    ("1\n00:00:01,000 --> 00:00:02,000\n\n2\n", r"block 1 \(line 2\): it has no text"),
])
def test_a_bad_block_is_named(text: str, message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        parse_srt(text)


def test_one_at_a_time() -> None:
    cues = [Cue(3.0, 4.0, "No!"), Cue(0.0, 3.5, "A"), Cue(3.0002, 5.0, "- Yes!"), Cue(4.5, 6.0, "B"), Cue(7.0, 8.0, "C")]
    assert one_at_a_time(cues) == [Cue(0.0, 3.0, "A"), Cue(3.0, 4.5, "- No!\n- Yes!"), Cue(4.5, 6.0, "B"), Cue(7.0, 8.0, "C")]
    assert one_at_a_time([]) == []


def test_write_subtitles(tmp_path: Path) -> None:
    rows: list[dict[str, Any]] = [
        {"at": 8.15, "text": "It was wide!", "end": 12.0, "who": "Man 2"},
        {"at": 7.45, "text": "What a goal!", "who": "Man 1"},
        {"at": 8.8, "text": " Two\n\n lines "},
        {"at": 20, "text": "x" * 30, "end": None},
        {"at": 30, "text": "Yes!"}, {"at": 30, "text": "No!", "who": "Ana"},
    ]
    file = write_subtitles(tmp_path / "assets" / "film.srt", rows)
    assert read_srt(file) == [
        Cue(7.45, 8.15, "Man 1: What a goal!"), Cue(8.15, 8.8, "Man 2: It was wide!"), Cue(8.8, 9.8, "Two\nlines"), Cue(20.0, 22.0, "x" * 30),
        Cue(30.0, 31.0, "- Yes!\n- Ana: No!"),
    ]
    assert read_srt(write_subtitles(file, [])) == []


@pytest.mark.parametrize(("row", "message"), [
    ({"at": 1}, "row 2: text must be what the subtitle says"),
    ({"at": 1, "text": " \n"}, "row 2: text must be"),
    ({"text": "A"}, "row 2: at must be seconds of the film"),
    ({"at": float("nan"), "text": "A"}, "row 2: at must be"),
    ({"at": 2, "text": "A", "end": 2}, r"row 2: end \(2\) must be after at \(2\)"),
    ({"at": 2, "text": "A", "end": 2.0004}, r"row 2: end \(2.0004\) must be after at \(2\)"),
    ({"at": 2, "text": "A", "until": 3}, r"row 2 has an unknown key 'until' \(a row has at, text, end, who\)"),
    ((1, "A"), "row 2 must be a mapping"),
])
def test_a_bad_row_is_named_and_nothing_is_written(tmp_path: Path, row: Any, message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        write_subtitles(tmp_path / "film.srt", [{"at": 0, "text": "A"}, row])
    with pytest.raises(VidgenError, match="must end in .srt"):
        write_subtitles(tmp_path / "film.vtt", [])
    assert not list(tmp_path.iterdir())


TIMINGS = {"duration": 6.0, "scenes": [
    {"id": "intro", "start": 0.0, "duration": 4.0, "beats": [{"id": "intro_b1", "start": 0.0, "end": 2.0, "text": "Hello there."},
                                                             {"id": "intro_b2", "start": 2.0, "end": 4.0, "text": "Second beat."}]}]}


def with_file(make_project: Make, rows: list[dict[str, Any]], **subtitles: Any) -> Project:
    root = make_project(minimal_config(subtitles={"file": "assets/film.srt", **subtitles}))
    write_subtitles(root / "assets" / "film.srt", rows)
    return Project.load(root)


def test_the_files_cues_join_those_of_the_beats(make_project: Make, caplog: pytest.LogCaptureFixture) -> None:
    rows = [{"at": 1.0, "text": "[thump]", "end": 1.5}, {"at": 5.0, "text": "[bell]", "end": 9.0}, {"at": 6.0, "text": "late"}]
    project = with_file(make_project, rows)
    beats = [Cue(0.0, 2.0, "Hello there."), Cue(2.0, 4.0, "Second beat.")]
    assert video_cues(project, TIMINGS) == beats   # captions show beats only
    assert subtitle_cues(project, TIMINGS) == [beats[0], Cue(1.0, 1.5, "[thump]"), beats[1], Cue(5.0, 6.0, "[bell]")]
    assert caplog.messages == ["subtitles.file: 1 subtitle(s) of assets/film.srt start after the end of the film (6.00 s) and are left out, the first at 6.00 s"]
    alone = with_file(make_project, [{"at": 1.0, "text": "[thump]", "end": 3.0}], one_at_a_time=True)
    assert subtitle_cues(alone, TIMINGS) == [Cue(0.0, 1.0, "Hello there."), Cue(1.0, 2.0, "[thump]"), beats[1]]


def test_a_part_has_the_cues_that_begin_in_it() -> None:
    assert cues_between([Cue(1.0, 3.0, "A"), Cue(2.0, 5.0, "B"), Cue(4.0, 5.0, "C")], 2.0, 4.0) == [Cue(0.0, 2.0, "B")]
    # a file holds whole milliseconds: a cue written for the start of a part is in that part, not at the end of the one before
    cues = [Cue(2.333, 3.0, "D")]
    assert cues_between(cues, 0.0, 2.3334) == [] and [cue.start for cue in cues_between(cues, 2.3334, 4.0)] == [0.0]


def test_chapter_files_have_the_files_cues(make_project: Make, tmp_path: Path) -> None:
    project = with_file(
        make_project, [{"at": 1.0, "text": "[thump]", "end": 1.5}, {"at": 4.0, "text": "[bell]", "end": 5.0}], one_at_a_time=True, sounds=True,
    )
    project.config.audio_output.transcripts = ["srt", "vtt"]
    timings = {**TIMINGS, "scenes": [*({**scene, "type": "title"} for scene in TIMINGS["scenes"]),
                                     {"id": "end", "type": "title", "start": 4.0, "duration": 2.0, "beats": []}]}
    parts = [Part(1, "One", 0.0, 4.0, ("intro",)), Part(2, "Two", 4.0, 6.0, ("end",))]
    mixed = mix_parts(parts, tmp_path)
    for part in mixed:
        part.path.write_bytes(b"")
    written = write_parts(project, False, timings, parts, mixed).transcripts
    assert read_srt(written["srt_01"]) == [Cue(0.0, 1.0, "Hello there."), Cue(1.0, 1.5, "[thump]"), Cue(2.0, 4.0, "Second beat.")]
    assert read_srt(written["srt_02"]) == [Cue(0.0, 1.0, "[bell]")] and "00:00:00.000 --> 00:00:01.000\n[bell]" in written["vtt_02"].read_text(encoding="utf-8")


def test_validate_reports_the_file(make_project: Make) -> None:
    assert not [p for p in check_project(with_file(make_project, [{"at": 0, "text": "A"}])) if "subtitles" in str(p)]
    root = make_project(minimal_config(subtitles={"file": "none.srt"}))
    project = Project.load(root)
    assert [str(p) for p in check_project(project) if "subtitles" in str(p)] == ["subtitles.file: none.srt: file not found"]
    with pytest.raises(VidgenError, match="subtitles.file: none.srt: file not found"):
        subtitle_cues(project, TIMINGS)
    (root / "none.srt").write_bytes("1\n00:00:01,000 --> 00:00:02,000\né\n".encode("latin-1"))
    assert file_problems(project)[0][1] == "none.srt: not UTF-8 text; save it as UTF-8"


def test_which_variants_use_the_bases_file(make_project: Make) -> None:
    cut = {"scenes": ["intro"]}
    root = make_project(minimal_config(language="en", subtitles={"file": "film.srt"}, variants={
        "tall": {"format": {"width": 90, "height": 160}}, "pt": {"language": "pt"}, "own": {"language": "pt", "subtitles": {"file": "pt.srt"}},
        "short": {"cut": cut}, "short_none": {"cut": cut, "subtitles": {"file": None}}, "short_own": {"cut": cut, "subtitles": {"file": "short.srt"}},
    }))
    for name in ("film.srt", "pt.srt", "short.srt"):
        write_subtitles(root / name, [{"at": 0, "text": name}])
    files = {name: subtitle_file(Project.load(root, name)) for name in ("tall", "pt", "own", "short_none", "short_own")}
    assert files == {"tall": root / "film.srt", "pt": None, "own": root / "pt.srt", "short_none": None, "short_own": root / "short.srt"}
    assert not any(file_problems(Project.load(root, name)) for name in files)
    [(location, message)] = file_problems(Project.load(root, "short"))
    assert location == "subtitles.file" and "not of this cut" in message
