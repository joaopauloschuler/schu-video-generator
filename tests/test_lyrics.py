"""The ``lyrics`` overlay: reading ``.lrc`` files, the lines' times in the video (against where the
mix places the song), their place above the captions, validation and fingerprints. No rendering."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from manim import tempconfig

from conftest import minimal_config, write_files
from test_overlays import FPS, NARRATION
from vidgen import extensions, mix
from vidgen.errors import VidgenError
from vidgen.lyrics import LyricLine, lyric_cues, lyrics_music, parse_lrc, song_window
from vidgen.overlays import Overlay, build_overlays, mobject_region, scene_overlays
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.render.fingerprint import fingerprint_inputs, scene_fingerprint
from vidgen.render.worker import frame_size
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
    monkeypatch.setattr(mix, "Source", lambda *args: SimpleNamespace(ends_at=None))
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
    # a scene's own lyrics count like the video's
    own = [silent("a"), silent("b", overlays={"words": LYRICS})]
    assert inputs([], own)["overlays"]["lyrics_music"] == [[0.0, None, None]]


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
