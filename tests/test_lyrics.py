"""The ``lyrics`` overlay: reading ``.lrc`` files, the lines' times in the video (against where the
mix places the song), the words' times and the karaoke highlight, their place above the captions,
validation and fingerprints."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from manim import ManimColor, tempconfig

from conftest import minimal_config, write_files
from test_overlays import FPS, NARRATION, render
from vidgen import extensions, mix
from vidgen.api import SongLyrics
from vidgen.errors import VidgenError
from vidgen.lyrics import LyricLine, lyric_cues, lyrics_music, parse_lrc, song_window, word_times
from vidgen.overlays import Overlay, build_overlays, mobject_region, scene_overlays
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.render.fingerprint import fingerprint_inputs, scene_fingerprint
from vidgen.render.worker import frame_size
from vidgen.runtime import current_theme
from vidgen.videoplan import VideoPlan
from vidgen.web.music import planned_timings

SONG = {"source": "song.mp3", "loop": False}
LYRICS = {"type": "lyrics", "file": "song.lrc"}
LRC = "[00:00.50]First line\n[00:02.00]Second line\n[00:03.00]\n[00:05.00]Last line\n"


def silent(sid: str, seconds: float = 2.0, **extra: Any) -> dict[str, Any]:
    return {"id": sid, "type": "text_card", "params": {"text": "Card"}, "duration": seconds, **extra}


def narrated(sid: str, text: str = "A beat of narration.", **extra: Any) -> dict[str, Any]:
    return {"id": sid, "type": "text_card", "params": {"text": "Card"}, "beats": [{"text": text}], **extra}


SCENES = [silent("a"), silent("b"), narrated("c"), silent("d", 4.0)]


def song_project(make_project: Any, scenes: Sequence[dict[str, Any]] = SCENES, overlays: Sequence[dict[str, Any]] = (LYRICS,),
                 lrc: str | None = LRC, **config: Any) -> Project:
    root = make_project(minimal_config(**{"scenes": list(scenes), "overlays": list(overlays), "narration": NARRATION, "music": SONG, **config}))
    files = {"song.mp3": "no audio", **({} if lrc is None else {"song.lrc": lrc})}
    # an unchanged file keeps its modification time, which fingerprints read
    write_files(root, {rel: text for rel, text in files.items() if not (root / rel).is_file() or (root / rel).read_text(encoding="utf-8") != text})
    return Project.load(root)


def built(project: Project, scene_id: str) -> dict[str, tuple[Overlay, Region | None]]:
    """The overlays of a scene as a render builds them, each with its box."""
    width, height = frame_size(320, 180)
    with tempconfig({"pixel_width": 320, "pixel_height": 180, "frame_width": width, "frame_height": height, "frame_rate": FPS}):
        theme = extensions.activate(project)
        overlays = scene_overlays(project, project.scene(scene_id), theme, VideoPlan(project, FPS))
        mobjects = build_overlays(overlays)
        for overlay, mobject in zip(overlays, mobjects):
            overlay.built = mobject  # type: ignore[attr-defined]
    return {o.id: (o, None if m is None else mobject_region(m)) for o, m in zip(overlays, mobjects)}


def text_at(overlay: Overlay, t: float) -> str | None:
    """What the overlay shows at video time ``t``, as the overlay layer asks it."""
    start, end = overlay.interval()
    state = overlay.state(t) if start <= t < end else None
    if state is None:
        return None
    _, *lines = overlay.pose(overlay.built, state).submobjects  # type: ignore[attr-defined]
    return " ".join(line.original_text for line in lines)


# ----- the file --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("lrc", "lines"), [
    ("[00:01]a\n[01:02.5]b\n[00:03.25]c\n[00:04.125]d", [(1, "a"), (3.25, "c"), (4.125, "d"), (62.5, "b")]),
    ("[ar: Someone]\n[la:en]\n\n  [00:01.00]  two   words \r\n[00:02.00]\n", [(1, "two words"), (2, "")]),
    ("[ti:Song [Live]]\n[re:www.example.com/lrc]\n[00:01.00]a", [(1, "a")]),
    ("[00:09.00] [00:01.00]again\n[00:03.00]once", [(1, "again"), (3, "once"), (9, "again")]),
    ("[00:01.00][Chorus] I <3 you\n[00:02.00][2x] la", [(1, "[Chorus] I <3 you"), (2, "[2x] la")]),
    ("[00:01.00]a\n[offset:+500]\n[00:02.00]b", [(0.5, "a"), (1.5, "b")]),
    ("[offset: -250 ]\n[00:01.00]a", [(1.25, "a")]),
    ("[00:01.00]a\n[00:02.00]\n[00:02.00]b", [(1, "a"), (2, "b")]),   # a line starts where a clearing stamp is
    ("[00:01.00][00:01.00]a", [(1, "a")]),
])
def test_parse_lrc(lrc: str, lines: list[tuple[float, str]]) -> None:
    assert parse_lrc(lrc, "song.lrc") == [LyricLine(start, text) for start, text in lines]


def test_word_stamps_are_kept_beside_the_text() -> None:
    lines = parse_lrc("[00:10.00][00:20.00]<00:10.00>Hel<00:10.20>lo <00:10.50> big<00:11.00> sky <00:12.00>\n[00:15.00]Oh [00:15.50]well[00:16.00]", "s.lrc")
    assert [line.text for line in lines] == ["Hello big sky", "Oh well", "Hello big sky"]
    assert lines[0].stamps == ((0, 10.0), (3, 10.2), (6, 10.5), (10, 11.0), (13, 12.0))
    assert lines[1].stamps == ((3, 15.5), (7, 16.0))
    assert [ms for _, ms in lines[2].stamps] == pytest.approx([20.0, 20.2, 20.5, 21.0, 22.0])


@pytest.mark.parametrize(("lrc", "problem"), [
    ("[00:01.00]a\nno stamp", "song.lrc line 2: no time stamp before 'no stamp'"),
    ("\n[Chorus]\n[00:01.00]a", "song.lrc line 2: no time stamp before '[Chorus]'"),
    ("[ar: Someone][00:01.00]a [x]", "song.lrc line 1: no time stamp before '[ar: Someone]"),   # not taken for a tag
    ("[ar: Someone][offset:500]\n[00:01.00]a", "song.lrc line 1: no time stamp before '[ar: Someone]"),
    ("[00:1x]a", "song.lrc line 1: bad time stamp '00:1x'"),
    ("[00:01,50]a", "song.lrc line 1: bad time stamp '00:01,50'"),
    ("[00:75.00]a", "song.lrc line 1: bad time stamp '00:75.00': its seconds must be below 60"),
    ("[00:01.00]a <00:61.00>b", "song.lrc line 1: bad time stamp '00:61.00'"),
    ("[offset:soon]\n[00:01.00]a", "song.lrc line 1: bad offset 'soon'"),
    ("[00:01.00]<00:02.00>a <00:01.50>b", "song.lrc line 1: its word times go back"),
    ("[00:05.00]<00:01.00>a", "song.lrc line 1: its word times go back"),
    ("[00:01.00]a\n[00:02.00]b\n[00:01.00]c", "song.lrc line 3: starts at the same time as line 1"),
    ("", "song.lrc: no timed lines"),
    ("[ar: Someone]\n[00:01.00]\n", "song.lrc: no timed lines"),
])
def test_lrc_problems_name_the_file_and_the_line(lrc: str, problem: str) -> None:
    with pytest.raises(VidgenError) as error:
        parse_lrc(lrc, "song.lrc")
    assert str(error.value).startswith(problem)


# ----- times in the video ----------------------------------------------------------------------------


@pytest.mark.parametrize("fps", [30, 8])
@pytest.mark.parametrize("cue", [{}, {"from": "b", "to": "c"}, {"from": "c"}, {"to": "b"}])
@pytest.mark.parametrize("transition", ["cut", "crossfade"])
def test_the_song_window_is_where_the_mix_places_the_song(make_project: Any, monkeypatch: pytest.MonkeyPatch, transition: str, cue: dict[str, str], fps: int) -> None:
    monkeypatch.setattr(mix, "Source", lambda *args, **options: SimpleNamespace(ends_at=None))
    project = song_project(make_project, music={**SONG, **cue}, transition=transition)
    with extensions.project_session(project):
        timings = planned_timings(project, fps)
        [placed] = mix.plan_music(project, timings, round(timings["duration"] * mix.RATE))
        window = song_window(VideoPlan(project, fps), lyrics_music(project))
    assert window == pytest.approx((placed.start / mix.RATE, placed.end / mix.RATE), abs=1e-4)


def test_lines_follow_the_music_start_the_offset_and_the_window(make_project: Any) -> None:
    lines = parse_lrc(LRC, "song.lrc")

    def spans(offset: float = 0.0, **cue: Any) -> list[tuple[str, float, float]]:
        project = song_project(make_project, [silent("a"), silent("b"), silent("c")], music={**SONG, **cue})
        with extensions.project_session(project):
            found = lyric_cues(lines, VideoPlan(project, 10), lyrics_music(project), offset)
        return [(c.line.text, pytest.approx(c.start), pytest.approx(c.end)) for c in found]

    assert spans() == [("First line", 0.5, 2.0), ("Second line", 2.0, 3.0), ("Last line", 5.0, 10.0)]
    assert spans(0.25)[0] == ("First line", 0.75, 2.25)
    assert spans(**{"from": "b"}) == [("First line", 2.5, 4.0), ("Second line", 4.0, 5.0)]   # the last one is after the video
    assert spans(start=1.0) == [("First line", -0.5, 1.0), ("Second line", 1.0, 2.0), ("Last line", 4.0, 9.0)]
    assert spans(start=2.5, to="a") == [("Second line", -0.5, 0.5)]


@pytest.mark.parametrize(("last", "end"), [
    ("Shine on me", 6),
    ("<00:01>Shine <00:02>on<00:03>", 6),
    ("<00:01>Shine <00:04>on <00:09>me<00:12>", 12),
    ("<00:01>Shine <00:04>on <00:09>me", 10),   # the last word is held a second
    ("<00:01>Shine <00:04>on <00:07>me and you all", 10.2),
    ("<00:01>glo<00:06>ri<00:09>a", 10),
    ("Shine on <00:09><00:10>", 9),
])
def test_the_last_line_shows_until_its_stamped_words_are_sung(make_project: Any, last: str, end: float) -> None:
    project = song_project(make_project, [silent("a"), silent("b", 12.0)], music={**SONG, "from": "b"})
    with extensions.project_session(project):
        *_, cue = lyric_cues(parse_lrc(f"[00:00.50]First\n[00:01.00]{last}", "s.lrc"), VideoPlan(project, 10), lyrics_music(project), 0.25)
    assert (cue.start, cue.end) == (pytest.approx(3.25), pytest.approx(2.25 + end))


# ----- the words' times ------------------------------------------------------------------------------


def words_of(lrc: str, end: float, language: str | None = None) -> list[tuple[str, float, float]]:
    """The first line's words (text, start, end) when it ends at ``end``."""
    return [(w.text, pytest.approx(w.start), pytest.approx(w.end)) for w in word_times(parse_lrc(lrc, "s.lrc")[0], end, language)]


@pytest.mark.parametrize(("lrc", "end", "words"), [
    # every word stamped; the time at the end is when the last one ends
    ("[00:10]<00:10.50>Oh <00:11>my <00:12>love<00:13>", 20, [("Oh", 10.5, 11), ("my", 11, 12), ("love", 12, 13)]),
    # no time at the end: the last word takes at most a second
    ("[00:10]<00:10>Oh <00:11>my", 20, [("Oh", 10, 11), ("my", 11, 12)]),
    ("[00:10]<00:10>Oh <00:11>my", 11.5, [("Oh", 10, 11), ("my", 11, 11.5)]),
    # words without a stamp share the time from the stamp before them (or the line's start) to the next
    ("[00:10]la la <00:12>da da<00:13>", 20, [("la", 10, 11), ("la", 11, 12), ("da", 12, 12.5), ("da", 12.5, 13)]),
    # stamps inside a word do not split it
    ("[00:10]<00:10>Hel<00:10.20>lo <00:11>won<00:11.50>der<00:12>", 20, [("Hello", 10, 11), ("wonder", 11, 12)]),
    ("[00:10]Hel<00:10.20>lo <00:11>you<00:12>", 20, [("Hello", 10, 11), ("you", 11, 12)]),
    ('[00:10]"<00:10.20>Oh" <00:11>you<00:12>', 20, [('"Oh"', 10.2, 11), ("you", 11, 12)]),
    ("[00:10]<00:10>glo<00:12>ri<00:14>a", 20, [("gloria", 10, 15)]),   # still lit at its last syllable
    # a time before closing punctuation is the last word's end too
    ("[00:10]<00:10>my <00:11>star<00:15.40>.", 20, [("my", 10, 11), ("star.", 11, 15.4)]),
    # two times between two words: the end of the one, the start of the other
    ("[00:10]<00:10>la la<00:11> <00:14>da<00:15>", 20, [("la", 10, 10.5), ("la", 10.5, 14), ("da", 14, 15)]),
    # Chinese is timed by character
    ("[00:10]<00:10>我<00:11>爱你<00:12>", 20, [("我", 10, 11), ("爱", 11, 11.5), ("你", 11.5, 12)]),
    # words stamped after the line's end
    ("[00:10]<00:10>Oh <00:12>my <00:13>love<00:14>", 11, [("Oh", 10, 11), ("my", 11, 11), ("love", 11, 11)]),
])
def test_word_times_from_the_file(lrc: str, end: float, words: list[tuple[str, float, float]]) -> None:
    assert words_of(lrc, end) == words


def test_words_without_times_are_estimated_and_a_gap_after_the_line_does_not_stretch_them() -> None:
    line = "[00:10]la la la la la"
    assert words_of(line, 12) == [("la", 10 + 0.4 * k, 10.4 + 0.4 * k) for k in range(5)]
    assert words_of(line, 30) == [("la", 10 + 0.8 * k, 10.8 + 0.8 * k) for k in range(5)]   # 0.8 s a word
    assert words_of("[00:10]la", 30) == [("la", 10, 11)]
    assert word_times(parse_lrc("[00:10]la tralalala", "s.lrc")[0], 12)[1].start < 10.6   # by syllables


def test_a_repeated_line_repeats_its_word_times() -> None:
    first, second = parse_lrc("[00:10][00:20]<00:10.50>Oh <00:11>my<00:12>", "s.lrc")
    assert [[w.start for w in word_times(line, line.start + 5)] for line in (first, second)] == [[10.5, 11], [20.5, 21]]


# ----- the overlay -----------------------------------------------------------------------------------


def test_a_line_shows_on_both_sides_of_a_cut_and_nothing_between_lines(make_project: Any) -> None:
    project = song_project(make_project, [silent("a", 1.0), silent("b"), silent("gap", 1.5), silent("end")])
    first, second = built(project, "a")["lyrics"][0], built(project, "b")["lyrics"][0]
    assert text_at(first, 0.4) is None and text_at(first, 0.6) == text_at(second, 1.5) == "First line"
    assert (text_at(second, 2.0), text_at(second, 2.9), text_at(second, 3.1)) == ("Second line", "Second line", None)
    assert second.reserves and not second.karaoke  # type: ignore[attr-defined]
    assert built(project, "gap") == {}   # 3 s to 4.5 s: nothing sung, no room reserved
    assert text_at(built(project, "end")["lyrics"][0], 6.4) == "Last line"


def test_a_line_already_sung_when_the_music_starts_shows_from_there(make_project: Any) -> None:
    project = song_project(make_project, [silent("a"), silent("b"), silent("c")], music={**SONG, "from": "b", "start": 1.0})
    assert built(project, "a") == {}   # before the music
    overlay = built(project, "b")["lyrics"][0]
    assert text_at(overlay, 1.9) is None and text_at(overlay, 2.0) == "First line" and text_at(overlay, 3.1) == "Second line"


def test_lyrics_sit_above_bottom_captions(make_project: Any) -> None:
    line = "[00:00.00]A line of the song\n"
    both = built(song_project(make_project, [narrated("a")], [LYRICS, {"type": "captions"}], line), "a")
    alone = built(song_project(make_project, [narrated("a")], lrc=line), "a")["lyrics"][1]
    lyrics, captions = both["lyrics"][1], both["captions"][1]
    assert lyrics is not None and captions is not None and alone is not None
    assert lyrics.y0 >= captions.y1 + 0.2 - 1e-6
    assert alone.y0 == pytest.approx(captions.y0)   # without captions: at the bottom
    top = built(song_project(make_project, [narrated("a")], [{**LYRICS, "position": "top"}, {"type": "captions"}], line), "a")
    assert top["lyrics"][1].y1 == pytest.approx(4 - 0.5, abs=0.01)  # type: ignore[union-attr]


KARAOKE = {**LYRICS, "style": "karaoke"}


@pytest.mark.parametrize("position", ["bottom", "top"])
def test_lyrics_keep_one_baseline_and_plate_height_from_line_to_line(make_project: Any, position: str) -> None:
    lrc = "[00:00.00]two hundred\n[00:01.00]play one chord\n[00:02.00]a gypsy, quay\n"
    overlay = built(song_project(make_project, [silent("a", 4.0)], [{**KARAOKE, "position": position}], lrc), "a")["lyrics"][0]
    _, *cues = overlay.built.submobjects  # type: ignore[attr-defined]
    bottoms = [cue[1][k].get_bottom()[1] for cue, k in zip(cues, (3, 9, 0), strict=True)]   # h, h, a
    assert bottoms == pytest.approx([bottoms[0]] * 3, abs=0.01)
    plates = [(cue[0].get_bottom()[1], cue[0].get_top()[1]) for cue in cues]
    assert plates[1] == pytest.approx(plates[0]) and plates[2] == pytest.approx(plates[0])


def lit_at(overlay: Overlay, t: float) -> str:
    """The letters in the highlight colour at video time ``t``."""
    state = overlay.state(t)
    assert state is not None
    highlight = ManimColor(current_theme().color("highlight"))
    _, *lines = overlay.pose(overlay.built, state).submobjects  # type: ignore[attr-defined]
    found = ""
    for line in lines:
        shown = line.original_text if len(line.original_text) == len(line.submobjects) else line.original_text.replace(" ", "")
        found += "".join(char for char, glyph in zip(shown, line.submobjects) if len(glyph.points) and ManimColor(glyph.get_fill_color()) == highlight)
    return found


def test_karaoke_lights_the_word_being_sung_on_both_sides_of_a_cut(make_project: Any) -> None:
    lrc = "[00:00.50]<00:00.80>Shine <00:01.20>on <00:02.50>me<00:03.00>\n[00:04.00]la la la la\n"
    project = song_project(make_project, [silent("a"), silent("b", 6.0)], [KARAOKE], lrc)
    first, second = built(project, "a")["lyrics"][0], built(project, "b")["lyrics"][0]
    assert text_at(first, 0.6) == text_at(second, 2.1) == "Shine on me"   # the whole line, all the time
    assert [lit_at(first, t) for t in (0.6, 0.79, 0.81, 1.19, 1.21, 1.9)] == ["", "", "Shine", "Shine", "on", "on"]
    assert [lit_at(second, t) for t in (2.0, 2.49, 2.51, 2.99, 3.01, 3.9)] == ["on", "on", "me", "me", "", ""]
    assert first.state(0.4) is None
    assert [second.state(t)[1] for t in (4.0, 4.79, 4.81, 7.19, 7.21)] == [(0,), (0,), (1,), (3,), (4,)]  # type: ignore[index]   # estimated


@pytest.mark.parametrize("style", ["lines", "karaoke"])
def test_the_last_line_stays_while_its_last_word_is_sung(make_project: Any, style: str) -> None:
    project = song_project(make_project, [silent("a", 10.0)], [{**LYRICS, "style": style}], "[00:01.00]<00:01.00>Shine <00:07.00>on<00:08.50>")
    overlay = built(project, "a")["lyrics"][0]
    assert (text_at(overlay, 8.4), text_at(overlay, 8.6)) == ("Shine on", None)
    if style == "karaoke":
        assert lit_at(overlay, 8.4) == "on"


def test_karaoke_counts_the_music_start_and_the_offset(make_project: Any) -> None:
    project = song_project(make_project, [silent("a"), silent("b", 4.0)], [{**KARAOKE, "offset": 0.25}],
                           "[00:01.00]<00:01.00>Shine <00:02.00>on<00:03.00>", music={**SONG, "from": "b", "start": 0.5})
    overlay = built(project, "b")["lyrics"][0]   # song seconds + 2 - 0.5 + 0.25
    assert [lit_at(overlay, t) for t in (2.8, 3.7, 3.8, 4.7, 4.8)] == ["Shine", "Shine", "on", "on", ""]


def test_a_long_line_changes_cue_at_its_word_only_in_karaoke(make_project: Any) -> None:
    """``lines`` spreads a wrapped line's cues over the line, whatever the word times say."""
    text = "one two three four five six seven eight nine ten eleven twelve"
    stamped = "[00:00.00]" + " ".join(f"<00:0{k / 10:.2f}>{word}" for k, word in enumerate(text.split()))

    def second_cue(style: str, lrc: str) -> tuple[float, str]:
        overlay = built(song_project(make_project, [silent("a", 5.0)], [{**LYRICS, "style": style, "max_lines": 1}], lrc), "a")["lyrics"][0]
        start = overlay._cues[1].start  # type: ignore[attr-defined]
        return start, str(text_at(overlay, start)).split()[0]

    at, word = second_cue("karaoke", stamped)
    assert at == pytest.approx(text.split().index(word) / 10)
    assert second_cue("lines", stamped) == second_cue("lines", "[00:00.00]" + text)


def test_karaoke_shows_whole_lines_in_a_short(make_project: Any) -> None:
    """The captions' one-line phrases in a Short do not apply; explicit options win."""
    text = "Twinkle twinkle little star how"
    short = {"format": {"width": 1080, "height": 1920}, "shorts": True}
    overlay = built(song_project(make_project, [silent("a", 4.0)], [KARAOKE], f"[00:00.00]{text}", **short), "a")["lyrics"][0]
    assert text_at(overlay, 0.1) == text
    assert [overlay._setting(name) for name in ("size", "bold", "max_lines", "max_width")] == ["body", True, 2, 0.9]  # type: ignore[attr-defined]


def test_a_line_with_an_arrow_shows_without_a_highlight(make_project: Any) -> None:
    project = song_project(make_project, [silent("a")], [KARAOKE], "[00:00.50]<00:00.50>A <00:01.00>-> <00:01.50>B<00:02.00>")
    overlay = built(project, "a")["lyrics"][0]
    assert text_at(overlay, 1.6) == "A -> B" and lit_at(overlay, 1.6) == ""


@pytest.mark.slow
@pytest.mark.render
def test_karaoke_renders_the_highlight(make_project: Any, tmp_path: Path) -> None:
    lrc = "[00:00.00]<00:00.00>Shine <00:01.00>on<00:02.00>"
    scene = render(song_project(make_project, [silent("a")], [KARAOKE], lrc), "a", tmp_path / "media")
    states = [scene.overlay_layer.states(k)[0] for k in range(len(scene.frames_seen))]
    assert states == [(0, (0,))] * FPS + [(0, (1,))] * FPS
    assert (scene.frames_seen[0] != scene.frames_seen[-1]).any()


def test_song_lyrics_gives_an_extension_the_lines_and_words_in_video_time(make_project: Any) -> None:
    project = song_project(make_project, [silent("a"), silent("b", 4.0)], lrc="[00:01.00]<00:01.00>Shine <00:02.00>on<00:03.00>",
                           music={**SONG, "from": "b", "start": 0.5})
    with extensions.project_session(project):
        song = SongLyrics(project, "song.lrc", VideoPlan(project, FPS), 0.25)
        [line] = song.lines
        assert SongLyrics.problems(project, "song.lrc") == [] and song.window == pytest.approx((2.0, 6.0))
        assert (line.line.text, line.start) == ("Shine on", pytest.approx(2.75))
        assert [(w.text, pytest.approx(w.start), pytest.approx(w.end)) for w in song.word_times(line)] == [("Shine", 2.75, 3.75), ("on", 3.75, 4.75)]


# ----- validation ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("config", "problem"), [
    ({}, None),
    ({"lrc": None}, "overlays[0].file: asset not found: song.lrc"),
    ({"lrc": "[00:01.00]a\nb"}, "overlays[0].file: song.lrc line 2: no time stamp"),
    ({"music": None}, "overlays[0]: lyrics follow the music: add music: {source: SONG.mp3, loop: false}"),
    ({"music": [{**SONG, "to": "a"}, {**SONG, "from": "b"}]}, "overlays[0]: lyrics need exactly one music cue (this video has 2)"),
    ({"music": "calm"}, "overlays[0]: lyrics need an audio file as music, not a built-in bed (calm)"),
    ({"music": {"compose": "calm"}}, "overlays[0]: lyrics need an audio file as music, not composed music"),
    ({"music": "song.mp3"}, "overlays[0]: lyrics need music.loop: false"),
    ({"overlays": [{"type": "lyrics"}]}, "overlays[0].file: Field required"),
    ({"overlays": [{**LYRICS, "speakers": "name"}]}, "overlays[0].speakers: unknown option"),
])
def test_validation(make_project: Any, config: dict[str, Any], problem: str | None) -> None:
    from vidgen.cli import project_problems

    found = [str(p) for p in project_problems(song_project(make_project, **config)) if p.location.startswith("overlays")]
    if problem is None:
        assert found == []
    else:
        assert len(found) == 1 and found[0].startswith(problem), found


# ----- fingerprints ----------------------------------------------------------------------------------


def fingerprints(project: Project) -> dict[str, str]:
    with extensions.project_session(project):
        return {s.id: scene_fingerprint(project, s.id) for s in project.config.scenes}


def test_only_what_moves_the_lyrics_makes_renders_stale(make_project: Any) -> None:
    before = fingerprints(song_project(make_project))
    for moved in ({"start": 1.0}, {"from": "b"}, {"to": "c"}):
        after = fingerprints(song_project(make_project, music={**SONG, **moved}))
        assert all(after[sid] != before[sid] for sid in before), moved
    assert fingerprints(song_project(make_project, music={**SONG, "volume": -3, "fade_in": 0.1})) == before
    assert fingerprints(song_project(make_project, lrc=LRC + "[00:08.00]More")) != before


def test_projects_without_lyrics_keep_their_fingerprints(make_project: Any) -> None:
    def inputs(overlays: list[dict[str, Any]], scenes: Sequence[dict[str, Any]] = SCENES, **config: Any) -> dict[str, Any]:
        project = song_project(make_project, scenes, overlays, **config)
        with extensions.project_session(project):
            return fingerprint_inputs(project, "a")

    captions = [{"type": "captions"}]
    assert not [key for key in inputs(captions)["overlays"] if key.startswith("lyrics")]
    assert inputs(captions) == inputs(captions, music={**SONG, "start": 3.0})
    # a scene's own lyrics count like the video's, also where a crossfade draws them
    own = [silent("a"), silent("b", overlays={"words": LYRICS})]
    assert "lyrics_music" not in inputs([], own)["overlays"]
    assert inputs([], own, transition="crossfade")["overlays"]["lyrics_music"] == [[0.0, None, None]]


def test_a_scene_s_own_lyric_file_counts_for_the_scene_before(make_project: Any) -> None:
    """A crossfade draws the next scene's lyrics at the end of the scene before."""
    scenes = [silent("a"), silent("b", overlays={"words": LYRICS})]
    before = fingerprints(song_project(make_project, scenes, [], transition="crossfade"))
    after = fingerprints(song_project(make_project, scenes, [], "[00:01.00]Other words", transition="crossfade"))
    assert before["a"] != after["a"] and before["b"] != after["b"]


def test_the_contrast_rule_counts_for_scenes_with_lyrics(make_project: Any) -> None:
    lint = {"rules": {"contrast": {"min_ratio": 12}}}
    overlays = [{**LYRICS, "scenes": ["a"]}]
    before, after = (fingerprints(song_project(make_project, overlays=overlays, **extra)) for extra in ({}, {"lint": lint}))
    assert {sid for sid in before if before[sid] != after[sid]} == {"a"}
