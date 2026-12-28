"""SRT generation from timings (no rendering)."""

from __future__ import annotations

import html
import subprocess
from pathlib import Path

import pytest

from vidgen.render.ffmpeg import find_ffmpeg
from vidgen.speech import WordTime
from vidgen.subtitles import Cue, beat_cues, cues_from_timings, format_srt, format_time, split_text, write_srt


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
