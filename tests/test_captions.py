"""Burned-in captions, Step 40: word times (estimate, speech bounds, TTS
alignments), cue cutting shared with the SRT, the ``captions`` overlay (subtitles and karaoke,
reserve, contrast, placement), ElevenLabs with-timestamps (mocked) and lint."""

from __future__ import annotations

import base64
import json
import os
import unicodedata
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import ManimColor, tempconfig

from conftest import minimal_config
from test_overlays import FPS, NARRATION, bullets, objects_of, render
from test_tts import KEY, FakeAPI, provider
from vidgen import api, extensions
from vidgen.cues import caption_cues, phrase_break_cost, segment_cues, split_cues
from vidgen.errors import VidgenError
from vidgen.languages import period_role
from vidgen.lint import timing_rules
from vidgen.overlays import Overlay, scene_overlays
from vidgen.project import Project
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.worker import frame_size
from vidgen.runtime import current_theme
from vidgen.speech import (
    WordTime,
    aligned_word_times,
    alignment_path,
    beat_word_times,
    estimate_word_times,
    pause_after,
    read_alignment,
    speech_bounds,
    spoken_words,
    syllables,
    write_alignment,
)
from vidgen.tts.run import run_tts
from vidgen.videoplan import VideoPlan

SENTENCE = "First, you write the narration as a list of short beats."


def tone(path: Path, lead: float, speech: float, trail: float, rate: int = 16000) -> Path:
    """Silence, a tone, silence: a WAV (PyAV reads it whatever the file is called)."""
    t = np.arange(int(speech * rate)) / rate
    samples = np.concatenate([np.zeros(int(lead * rate)), 0.5 * np.sin(2 * np.pi * 440 * t), np.zeros(int(trail * rate))])
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((samples * 32767).astype(np.int16).tobytes())
    return path


def alignment_of(text: str, start: float = 0.0, step: float = 0.1) -> dict[str, Any]:
    """A provider alignment: one character every ``step`` seconds from ``start``."""
    return {
        "characters": list(text),
        "character_start_times_seconds": [start + k * step for k in range(len(text))],
        "character_end_times_seconds": [start + (k + 1) * step for k in range(len(text))],
    }


# ----- word times ------------------------------------------------------------------------------------


def test_syllables_and_pauses() -> None:
    assert [syllables(w) for w in ("cat", "narration", "beats.", "make", "table", "GPU", "77%", "one-by-one")] == [1, 3, 1, 1, 2, 3, 6, 3]
    assert pause_after("beats.") > pause_after("First,") > pause_after("the") == 0
    assert pause_after("so—") == pause_after("First,")
    # moved from the lint package, still importable there
    assert timing_rules.spoken_words is spoken_words and timing_rules.speech_bounds is speech_bounds


def test_syllables_of_many_scripts() -> None:
    counts = {
        "Привет": 2, "молоко": 3, "мой": 1, "καλημέρα": 4, "ρολόι": 3, "Μαΐου": 3, "안녕하세요": 5, "GPU는": 4,
        "dziękuję": 3, "ılık": 2, "½": 1, "%": 1, "—": 0, "«…»": 0, "1,000": 4,
    }
    assert {word: syllables(word) for word in counts} == counts
    assert syllables(unicodedata.normalize("NFD", "안녕하세요")) == 5 and syllables(unicodedata.normalize("NFD", "café")) == 2
    assert syllables("مرحبا") == pytest.approx(5 / 2.25) and syllables("نم") == 1
    assert syllables("1.500", "de") == 8 and syllables("1.500") == 10


@pytest.mark.parametrize(
    ("language", "counts"),
    [
        ("en", {"beautiful": 3, "make": 1, "table": 2, "don't": 1, "rhythm": 1}),
        ("pt-BR", {"coração": 3, "você": 2, "músculos": 3, "cidade": 3}),
        ("es", {"corazón": 3, "niño": 2, "pingüino": 3}),
        ("fr", {"élève": 2, "naïve": 1, "cœur": 1, "bouche": 1}),
        ("de", {"Straße": 2, "Übung": 2, "schöne": 2}),
        ("it", {"perché": 2, "città": 2, "più": 1}),
    ],
)
def test_syllables_of_latin_words(language: str, counts: dict[str, int]) -> None:
    assert {word: syllables(word, language) for word in counts} == counts


def test_estimated_word_times_follow_syllables_and_punctuation() -> None:
    words = SENTENCE.split()
    times = estimate_word_times(words, 1.0, 5.0)
    assert [w.text for w in times] == words
    assert times[0].start == 1.0 and times[-1].end == pytest.approx(5.0)
    assert all(a.end <= b.start + 1e-9 for a, b in zip(times, times[1:]))
    durations = {w.text: w.end - w.start for w in times}
    assert durations["narration"] > durations["the"]
    # the pause after "First," shows as a gap before "you"
    assert times[1].start - times[0].end > 0.1 and times[3].start - times[2].end == pytest.approx(0.0)
    assert estimate_word_times([], 0, 1) == []


def test_alignment_files_are_tied_to_text_and_audio(tmp_path: Path) -> None:
    audio = tmp_path / "audio"
    mp3 = tone(audio / "b1.mp3", 0.2, 1.0, 0.2)
    text = "Hello big world."
    assert write_alignment(audio, "b1", text, mp3.read_bytes(), alignment_of(text)) == alignment_path(audio, "b1")
    doc = read_alignment(audio, "b1", text)
    assert doc is not None and doc["characters"] == list(text)
    assert read_alignment(audio, "b1", "Other text.") is None
    words = aligned_word_times(text, doc, offset=10.0)
    assert words == [WordTime("Hello", 10.0, pytest.approx(10.5)), WordTime("big", pytest.approx(10.6), pytest.approx(10.9)),
                     WordTime("world.", pytest.approx(11.0), pytest.approx(11.6))]
    # a new MP3 makes the stored alignment stale
    tone(audio / "b1.mp3", 0.3, 1.0, 0.2)
    assert read_alignment(audio, "b1", text) is None
    write_alignment(audio, "b1", text, b"", None)
    assert not alignment_path(audio, "b1").exists()


def rewrite_keeping_mtime(path: Path, write: Any) -> None:
    """Call ``write()`` to rewrite ``path``, then give it back its old mtime (what a rewrite
    within one tick of a coarse file-system clock, as on Windows, leaves)."""
    before = path.stat()
    write()
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_mtime_ns == before.st_mtime_ns


def test_alignment_and_speech_caches_see_a_rewrite_with_the_same_mtime(tmp_path: Path) -> None:
    audio = tmp_path / "audio"
    mp3 = tone(audio / "b1.mp3", 0.2, 1.0, 0.2)
    text = "Hello big world."
    write_alignment(audio, "b1", text, mp3.read_bytes(), alignment_of(text))
    assert read_alignment(audio, "b1", text) is not None
    assert speech_bounds(mp3)[0] == pytest.approx(0.2, abs=0.02)
    rewrite_keeping_mtime(mp3, lambda: tone(mp3, 0.3, 1.0, 0.2))
    assert read_alignment(audio, "b1", text) is None
    assert speech_bounds(mp3)[0] == pytest.approx(0.3, abs=0.02)
    # an alignment rewritten for the new MP3, same mtime as the old alignment file
    rewrite_keeping_mtime(alignment_path(audio, "b1"), lambda: write_alignment(audio, "b1", text, mp3.read_bytes(), alignment_of(text)))
    assert read_alignment(audio, "b1", text) is not None


def test_beat_word_times_prefer_alignment_then_speech_then_estimate(tmp_path: Path) -> None:
    audio = tmp_path / "audio"
    text = "one two three"
    # no audio: spread over the beat
    plain = beat_word_times(audio, "b1", text, 2.0, 4.0)
    assert plain[0].start == 2.0 and plain[-1].end == pytest.approx(4.0)
    # an MP3 with 0.5 s of silence before and 0.5 s after: words within the speech
    mp3 = tone(audio / "b1.mp3", 0.5, 1.0, 0.5)
    speech = beat_word_times(audio, "b1", text, 2.0, 4.0)
    assert speech[0].start == pytest.approx(2.5, abs=0.02) and speech[-1].end == pytest.approx(3.5, abs=0.02)
    # a stored alignment wins
    write_alignment(audio, "b1", text, mp3.read_bytes(), alignment_of(text, start=0.7, step=0.05))
    aligned = beat_word_times(audio, "b1", text, 2.0, 4.0)
    assert aligned[0].start == pytest.approx(2.7) and aligned[1].start == pytest.approx(2.7 + 4 * 0.05)
    assert beat_word_times(None, "b1", text, 0.0, 1.0)[-1].end == pytest.approx(1.0)


# ----- cues ------------------------------------------------------------------------------------------


def test_phrase_break_costs() -> None:
    assert phrase_break_cost("beats.", "Then") < phrase_break_cost("First,", "you") < phrase_break_cost("beats", "and")
    assert phrase_break_cost("beats", "and") < phrase_break_cost("list", "of") < phrase_break_cost("write", "beats")
    assert phrase_break_cost("the", "narration") > phrase_break_cost("write", "beats")
    assert phrase_break_cost("one", "—") == phrase_break_cost("one,", "two")


@pytest.mark.parametrize(("word", "following", "role"), [
    # titles
    ("Dr.", "Smith", "title"), ("(Mr.", "Jones", "title"), ("Dr.", "No", "title"), ("St.", "Peter", "title"),
    ("St.", "The", "end"), ("Sr.", "Silva", "abbreviation"), ("Jr.", "He", "end"),
    # initials
    ("J.", "Smith", "title"), ("J.", "A.", "title"), ("J.", "O'Brien", "title"), ("B.", "Then", "end"), ("B.", "It's", "end"),
    # "no", "ms"
    ("No.", "5", "abbreviation"), ("no.", "Then", "end"), ("ms.", "Smith", "end"),
    # et cetera
    ("etc.", "Bob", "end"), ("etc.)", "“Bob", "end"), ("etc.", "and", "abbreviation"),
    # other abbreviations
    ("U.S.", "Army", "abbreviation"), ("U.S.", "IT", "abbreviation"), ("U.S.", "The", "end"), ("a.m.", "We'll", "end"),
    ("Inc.", "said", "abbreviation"), ("vs.", "The", "abbreviation"), ("Fig.", "A", "abbreviation"), ("approx.", "five", "abbreviation"),
    # anything else, end of text
    ("beats.", "Then", "end"), ("beats.", "then", "end"), ("Dr.", "", "end"),
])
def test_period_roles(word: str, following: str, role: str) -> None:
    assert period_role(word, following) == role


def test_abbreviations_do_not_break_cues_or_pause() -> None:
    lines = [line for cue in split_cues("We met Dr. Smith and Mr. Jones at the lab.", 24) for line in cue]
    assert not any(line.endswith(("Dr.", "Mr.")) for line in lines), lines
    assert phrase_break_cost("Dr.", "Smith") == phrase_break_cost("the", "lab")
    assert phrase_break_cost("approx.", "five") == phrase_break_cost("U.S.", "Army") == phrase_break_cost("write", "beats")
    assert phrase_break_cost("vs.", "the") > 0
    assert phrase_break_cost("Dr...", "Smith") == phrase_break_cost("Dr!", "Smith") == phrase_break_cost("Dr.", "") == 0
    assert pause_after("Dr.") == pause_after("beats.", "Then") > pause_after("Dr.", "Smith") == pause_after("e.g.", "tests") == 0
    times = estimate_word_times("Ask Dr. Smith about beats. Then go.".split(), 0.0, 4.0)
    assert times[2].start == pytest.approx(times[1].end) and times[5].start - times[4].end > 0.1


def test_segment_cues_limits_and_long_words() -> None:
    words = SENTENCE.split()
    cues = segment_cues(words, [len(w) for w in words], 1, 20, max_lines=1, max_words=3)
    assert all(len(lines) == 1 and lines[0][1] - lines[0][0] <= 3 for lines in cues)
    assert [w for lines in cues for a, b in lines for w in words[a:b]] == words
    # never "the | narration" when it can be avoided
    texts = [" ".join(words[a:b]) for lines in cues for a, b in lines]
    assert not any(t.split()[-1].lower() in ("the", "a", "of", "as") for t in texts[:-1]), texts
    # a word wider than the line gets a line of its own
    assert segment_cues(["tiny", "supercalifragilistic", "end"], [4, 20, 3], 1, 10, max_lines=1) == [[(0, 1)], [(1, 2)], [(2, 3)]]
    assert segment_cues([], [], 1, 10) == []
    with pytest.raises(ValueError):
        segment_cues(["a"], [1], 1, 10, max_lines=0)
    assert split_cues("Short one.", 42) == [["Short one."]]


def test_caption_cues_are_timed_by_their_first_words() -> None:
    words = SENTENCE.split()
    timed = [WordTime(w, 1.0 + 0.3 * k, 1.25 + 0.3 * k) for k, w in enumerate(words)]
    cues = caption_cues(SENTENCE, 0.5, 4.0, words=timed, max_width=20, max_lines=1, max_words=3, until=4.6)
    assert cues[0].start == 0.5 and cues[-1].end == 4.6
    for a, b in zip(cues, cues[1:]):
        assert a.end == b.start == b.words[0].start
    assert [w.text for c in cues for w in c.words] == words
    assert caption_cues("   ", 0, 1) == []


# ----- the overlay -----------------------------------------------------------------------------------


def load(make_project, scenes: list[dict[str, Any]], overlays: list[dict[str, Any]], **extra: Any) -> Project:
    return Project.load(make_project(minimal_config(scenes=scenes, overlays=overlays, narration=NARRATION, **extra)))


def built(project: Project, scene_id: str, size: tuple[int, int] = (320, 180)) -> list[Overlay]:
    """The overlays of a scene, built in a tiny frame (``o.built``, the scene's planned start ``o.at``)."""
    w, h = size
    fw, fh = frame_size(w, h)
    with tempconfig({"pixel_width": w, "pixel_height": h, "frame_width": fw, "frame_height": fh, "frame_rate": FPS}):
        theme = extensions.activate(project)
        plan = VideoPlan(project, FPS)
        overlays = scene_overlays(project, project.scene(scene_id), theme, plan)
        for o in overlays:
            o.built = o.build()  # type: ignore[attr-defined]
            o.at = plan.scene_start(scene_id)  # type: ignore[attr-defined]
    return overlays


def narrated(sid: str, *texts: str, **extra: Any) -> dict[str, Any]:
    return {"id": sid, "type": "text_card", "params": {"text": "Card"}, "beats": [{"text": t} for t in texts], **extra}


LONG = "First, you write the narration as a list of short beats, and then you render a preview of every scene in the video."


@pytest.mark.slow
def test_subtitles_show_one_cue_at_a_time_and_reserve_the_bottom(make_project) -> None:
    project = load(make_project, [narrated("a", "A short beat."), narrated("b", LONG, "The end.")], [{"type": "captions"}])
    (cap,) = built(project, "b")
    at = cap.at  # type: ignore[attr-defined]
    band, *cues = cap.built.submobjects  # type: ignore[attr-defined]
    assert len(cues) == 3 and cap.reserves and cap.layer > 0
    assert band.get_fill_opacity() == 0 and band.get_bottom()[1] == pytest.approx(-4 + 0.5, abs=0.01)   # on the safe area's bottom
    states = [cap.state(at + t) for t in np.arange(0, 8, 0.1)]
    shown = [s for s in states if s is not None]
    assert shown[0] == 0 and sorted(set(shown)) == [0, 1, 2] and shown == sorted(shown)
    assert cap.pose(cap.built, 1) is cues[1]  # type: ignore[attr-defined]
    plate, *lines = cues[0].submobjects
    assert len(lines) == 2 and plate.get_fill_opacity() >= 0.8
    assert all(line.get_center()[0] == pytest.approx(0, abs=0.05) for line in lines)
    # cut like the SRT (here widths are measured, not characters): every word once, in order
    shown = [line.original_text for cue in cues[:2] for line in cue.submobjects[1:]]
    assert " ".join(shown) == LONG
    assert not any(line.split()[-1] in ("the", "a", "as") for line in shown)   # never right after an article
    # the first beat's caption is not shown in the other scene
    assert cap.state(at - 0.05) is None


@pytest.mark.slow
def test_karaoke_highlights_the_spoken_word(make_project) -> None:
    project = load(make_project, [narrated("a", SENTENCE)], [{"type": "captions", "style": "words"}])
    (cap,) = built(project, "a", size=(180, 320))
    assert cap.options.style == "karaoke" and cap.karaoke  # type: ignore[attr-defined]
    states = [cap.state(t) for t in np.arange(0, 3.0, 0.05)]
    pairs = [s for s in states if s is not None]
    assert all(isinstance(s, tuple) and len(s[1]) == 1 for s in pairs) and pairs == sorted(pairs)   # one line at a time
    assert len({k for k, _ in pairs}) >= 3   # a few words at a time
    k, w = next(s for s in pairs if s[1][0] >= 1)
    cue = cap.built.submobjects[1 + k]  # type: ignore[attr-defined]
    posed = cap.pose(cap.built, (k, w))  # type: ignore[attr-defined]
    assert posed is not cue and posed.width >= cue.width - 1e-6
    highlight = ManimColor(current_theme().color("highlight")).to_hex().upper()
    colours = {ManimColor(g.get_fill_color()).to_hex().upper() for line in posed.submobjects[1:] for g in line.submobjects if len(g.points)}
    assert highlight in colours and len(colours) == 2
    assert cap.pose(cap.built, (k, (-1,))) is cue  # type: ignore[attr-defined]
    # karaoke is bigger and bold; in 9:16 the bottom band is raised for phone controls
    band = cap.built.submobjects[0]  # type: ignore[attr-defined]
    assert band.get_bottom()[1] > -frame_size(180, 320)[1] / 2 + 0.5 + 0.1


def test_reserve_defaults_and_silent_scenes(make_project) -> None:
    scenes = [{"id": "card", "type": "text_card", "params": {"text": "Silent"}, "duration": 1.0}, narrated("a", "Hello there.")]
    assert built(load(make_project, scenes, [{"type": "captions"}]), "card") == []   # nothing to caption, nothing reserved
    assert built(load(make_project, scenes, [{"type": "captions", "position": "center"}]), "a")[0].reserves is False
    assert built(load(make_project, scenes, [{"type": "captions", "reserve": False}]), "a")[0].reserves is False
    (top,) = built(load(make_project, scenes, [{"type": "captions", "position": "top"}]), "a")
    assert top.reserves and top.built.get_top()[1] == pytest.approx(4 - 0.5, abs=0.01)  # type: ignore[attr-defined]


@pytest.mark.parametrize("position", ["bottom", "top", "center"])
@pytest.mark.parametrize("style", ["subtitles", "karaoke"])
def test_captions_keep_one_baseline_and_plate_height_from_cue_to_cue(make_project, style: str, position: str) -> None:
    texts = ["two hundred", "play one chord", "a gypsy, quay", "рыба", "сосна"]
    standing = ["h", "h", "a", "а", "а"]   # a letter of each on the baseline
    options = {"type": "captions", "style": style, "position": position, "size": 56, "max_words": 3}
    project = load(make_project, [narrated("a", *texts)], [options])
    (cap,) = built(project, "a", size=(1080, 1920))
    _, *cues = cap.built.submobjects  # type: ignore[attr-defined]
    pixel = frame_size(1080, 1920)[0] / 1080
    bottoms = [cue[1][text.replace(" ", "").index(letter)].get_bottom()[1] for cue, text, letter in zip(cues, texts, standing, strict=True)]
    assert max(bottoms) - min(bottoms) < 2 * pixel
    assert [cue[0].height for cue in cues] == pytest.approx([cues[0][0].height] * len(cues))
    assert [cue[0].get_y() for cue in cues] == pytest.approx([cues[0][0].get_y()] * len(cues))


def test_a_caption_plate_grows_round_a_tall_letter_and_the_text_stays(make_project) -> None:
    (cap,) = built(load(make_project, [narrated("a", "Hello."), narrated("b", "Élan.")], [{"type": "captions"}]), "a")
    (tall,) = built(load(make_project, [narrated("a", "Hello."), narrated("b", "Élan.")], [{"type": "captions"}]), "b")
    (plate, line), (tall_plate, tall_line) = cap.built[1], tall.built[1]  # type: ignore[attr-defined]
    assert tall_line[1].get_bottom()[1] == pytest.approx(line[2].get_bottom()[1])   # both an l
    assert tall_plate.get_bottom()[1] == pytest.approx(plate.get_bottom()[1])
    assert tall_plate.get_top()[1] > plate.get_top()[1] and tall_plate.get_top()[1] > tall_line.get_top()[1] + 0.05


def test_plate_opacity_rises_until_the_text_reads(make_project) -> None:
    scenes = [narrated("a", "Hello there.")]
    (cap,) = built(load(make_project, scenes, [{"type": "captions", "background_opacity": 0.1}]), "a")
    plate = cap.built.submobjects[1].submobjects[0]  # type: ignore[attr-defined]
    text = cap.built.submobjects[1].submobjects[1].submobjects[0]  # type: ignore[attr-defined]   # a glyph
    opacity = plate.get_fill_opacity()
    assert opacity > 0.1
    text_hex, plate_hex = ManimColor(text.get_fill_color()).to_hex(), ManimColor(plate.get_fill_color()).to_hex()
    assert api.plate_contrast(text_hex, plate_hex, opacity, theme=current_theme()) >= 4.5
    # no plate: an outline in the background colour
    (bare,) = built(load(make_project, scenes, [{"type": "captions", "background": None}]), "a")
    line = bare.built.submobjects[1].submobjects[0]  # type: ignore[attr-defined]
    assert line.submobjects[0].get_stroke_width(background=True) > 0


def test_plate_contrast_is_the_worst_case() -> None:
    from vidgen.theme import Theme

    theme = Theme()
    assert api.plate_contrast("#FFFFFF", "#000000", 1.0, theme=theme) == pytest.approx(21.0)
    assert api.plate_contrast("#FFFFFF", "#000000", 0.0, theme=theme) == pytest.approx(1.0)   # no plate over white
    assert 1 < api.plate_contrast("text", "surface", 0.8, theme=theme) < api.plate_contrast("text", "surface", 1.0, theme=theme)


def test_options_are_validated(make_project) -> None:
    from vidgen.cli import project_problems

    project = load(make_project, [narrated("a", "Hi there.")], [{"type": "captions", "style": "marquee", "max_lines": 5, "pop": 3, "stay": -1}])
    found = {p.location for p in project_problems(project)}
    assert {"overlays[0].style", "overlays[0].max_lines", "overlays[0].pop", "overlays[0].stay"} <= found


def beat_cues_of(project: Project, scene_id: str = "a") -> list[tuple[int, Any]]:
    """The scene's captions, each with its beat's index, cut for a wide frame without drawing them."""
    plan = VideoPlan(project, FPS)
    (cap,) = scene_overlays(project, project.scene(scene_id), extensions.activate(project), plan)
    return [(k, cue) for k, cue, _ in cap._cue_texts(30, "NORMAL", 8.0)]  # type: ignore[attr-defined]


def test_stay_takes_a_caption_away_after_its_last_word_and_never_lengthens_it(make_project) -> None:
    scenes = [narrated("a", LONG, "The end.")]
    usual = beat_cues_of(load(make_project, scenes, [{"type": "captions"}]))
    assert len(usual) > 2 and usual[-1][1].end > usual[-1][1].words[-1].end + 0.05
    for stay in (0, 0.05, 100):
        brief = beat_cues_of(load(make_project, scenes, [{"type": "captions", "stay": stay}]))
        assert [(k, c.start, c.lines) for k, c in brief] == [(k, c.start, c.lines) for k, c in usual]
        assert [c.end for _, c in brief] == pytest.approx([min(c.end, c.words[-1].end + stay) for _, c in usual])


def test_skipped_beats_get_no_caption_and_the_others_keep_theirs(make_project) -> None:
    scenes = [narrated("a", "One is here.", "Two is here.", "Three is here.")]
    usual = beat_cues_of(load(make_project, scenes, [{"type": "captions"}]))
    assert beat_cues_of(load(make_project, scenes, [{"type": "captions", "skip": ["a_b2"]}])) == [(k, cue) for k, cue in usual if k != 1]


def test_a_skipped_beat_does_not_make_the_line_it_overlaps_one_line_high(make_project) -> None:
    scenes = [narrated("a", LONG, "Yes.")]
    scenes[0]["beats"][1]["overlap"] = 1.0
    crowded = beat_cues_of(load(make_project, scenes, [{"type": "captions"}]))
    alone = beat_cues_of(load(make_project, scenes, [{"type": "captions", "skip": ["a_b2"]}]))
    assert max(len(cue.lines) for _, cue in crowded) == 1 and max(len(cue.lines) for _, cue in alone) == 2


def test_a_scene_with_every_beat_skipped_reserves_nothing(make_project) -> None:
    project = load(make_project, [narrated("a", "One.", "Two."), narrated("b", "Three.")], [{"type": "captions", "skip": ["a_b1", "a_b2"]}])
    assert built(project, "a") == [] and len(built(project, "b")) == 1


def test_a_skipped_beats_speaker_tag_passes_to_the_speakers_next_line(make_project) -> None:
    scenes = [narrated("a", "One.", "Two.", "Three.", "Four.")]
    for beat, voice in zip(scenes[0]["beats"], ["ana", "bob", "bob", "ana"]):
        beat["voice"] = voice
    voices = {"ana": {"voice_id": "a"}, "bob": {"voice_id": "b"}}
    project = load(make_project, scenes, [{"type": "captions", "speakers": "name", "skip": ["a_b2"]}], voices=voices)
    assert [cue.prefix for _, cue in beat_cues_of(project)] == ["Ana:", "Bob:", "Ana:"]


def test_skip_names_beats_of_the_video_also_those_a_variant_cuts(make_project) -> None:
    from vidgen.cli import project_problems

    def messages(skip: list[str], variant: str | None = None, **extra: Any) -> list[tuple[str, str]]:
        config = minimal_config(scenes=[narrated("a", "One.", "Two."), narrated("b", "Three.")], narration=NARRATION,
                                overlays=[{"type": "captions", "skip": skip}], **extra)
        return [(p.location, p.message) for p in project_problems(Project.load(make_project(config), variant)) if "skip" in p.location]

    assert messages(["a_b2", "b_b1"]) == []
    assert messages(["a_b22"]) == [("overlays[0].skip", "no beat 'a_b22'; did you mean 'a_b2' or 'a_b1'?")]
    cut = {"scenes": [{"scene": "a", "beats": ["a_b1"]}]}
    assert messages(["a_b2", "b_b1"], "short", variants={"short": {"cut": cut}}) == []
    assert len(messages(["a_b22"], "short", variants={"short": {"cut": cut}})) == 1
    assert messages(["a_b2", "b_b1"], cut=cut) == []


@pytest.mark.slow
def test_fingerprint_follows_alignments(make_project) -> None:
    project = load(make_project, [narrated("a", "Hello there.")], [{"type": "captions"}])
    before = scene_fingerprint(project, "a")
    mp3 = tone(project.audio_dir / "a_b1.mp3", 0.1, 0.5, 0.1)
    with_audio = scene_fingerprint(project, "a")
    write_alignment(project.audio_dir, "a_b1", "Hello there.", mp3.read_bytes(), alignment_of("Hello there."))
    assert len({before, with_audio, scene_fingerprint(project, "a")}) == 3


def test_api_exports() -> None:
    for name in ("CaptionCue", "caption_cues", "phrase_break_cost", "segment_cues", "WordTime", "beat_word_times",
                 "estimate_word_times", "speech_bounds", "spoken_words", "syllables", "plate_contrast"):
        assert name in api.__all__ and name in api.VIDGEN_NAMES and getattr(api, name).__doc__


def test_a_caption_line_with_an_emoji_left_out_keeps_its_gene_symbols_italic_and_its_words_apart(make_project) -> None:
    from vidgen.scenes.captions import _glyph_map

    project = load(make_project, [narrated("a", "The *TP53* gene.")], [{"type": "captions"}])
    (cap,) = built(project, "a")
    cap._genes = frozenset({"TP53"})   # type: ignore[attr-defined]
    (with_emoji, plain), _ = cap._lines(["Go 🚀 TP53", "Go TP53"], 24, "NORMAL", ["#FFFFFF"] * 2, 50.0, 1.0)   # type: ignore[attr-defined]
    assert with_emoji.width == pytest.approx(plain.width)
    assert _glyph_map(with_emoji, "Go 🚀 TP53", ["Go", "🚀", "TP53"]) == [[0, 1], [], [2, 3, 4, 5]]
    assert _glyph_map(plain, "Go TP53", ["Go", "TP53"]) == [[0, 1], [2, 3, 4, 5]]


def test_karaoke_highlights_the_words_beside_an_emoji_left_out(make_project) -> None:
    project = load(make_project, [narrated("a", "Go 🚀 now 1\ufe0f\u20e3 time.")], [{"type": "captions", "style": "karaoke", "max_words": 5}])
    (cap,) = built(project, "a")
    [part] = [part for cue in cap._cues for part in cue.parts]   # type: ignore[attr-defined]
    assert all(part.glyphs)
    highlight = ManimColor(current_theme().color("highlight")).to_hex()
    for word, letters in enumerate(len(glyphs) for _, glyphs in part.glyphs):
        posed = cap.pose(cap.built, (0, (word,)))   # type: ignore[attr-defined]
        assert sum(glyph.get_fill_color().to_hex() == highlight for glyph in posed.family_members_with_points()) == letters


def test_a_hebrew_caption_line(make_project) -> None:
    """Built though Manim's ``Text`` refuses it, its words not told apart, its letters on the baseline."""
    from vidgen.scenes.captions import _glyph_map

    line = "מודל GPT-4 לומד, מהר."
    project = load(make_project, [narrated("a", line)], [{"type": "captions", "style": "karaoke", "max_words": 4}], language="he")
    (cap,) = built(project, "a")
    (hebrew, latin), _ = cap._lines([line, "Hxn"], 24, "NORMAL", ["#FFFFFF"] * 2, 50.0, 1.0)   # type: ignore[attr-defined]
    assert len(hebrew) == len(line.replace(" ", "")) and _glyph_map(hebrew, line, line.split()) is None
    assert latin[0].get_bottom()[1] == pytest.approx(-1.0, abs=0.01)
    assert sum(abs(glyph.get_bottom()[1]) < 0.02 for glyph in hebrew) > len(hebrew) / 2


# ----- text whose letters join, accents apart, long words ------------------------------------------


def line_glyphs(cap: Any, line: str, max_width: float = 50.0) -> tuple[Any, list[list[int]] | None]:
    """``line`` as the overlay draws it, and the glyphs of each of its words."""
    from vidgen.scenes.captions import _glyph_map

    (mob,), _ = cap._lines([line], 24, "NORMAL", ["#FFFFFF"], max_width, 1.0)
    return mob, _glyph_map(mob, line, line.split())


def test_caption_lines_whose_letters_join_or_have_accents_apart(make_project) -> None:
    (cap,) = built(load(make_project, [narrated("a", "Card.")], [{"type": "captions"}]), "a", size=(640, 360))
    plain, words = line_glyphs(cap, "A to B")
    assert words == [[0], [1, 2], [3]]
    arrow, words = line_glyphs(cap, "A -> B")
    assert words is None and arrow.family_members_with_points()
    assert arrow.get_bottom()[1] == pytest.approx(plain.get_bottom()[1], abs=0.02)   # both on the baseline
    composed, words = line_glyphs(cap, "Le café était")
    apart, words_apart = line_glyphs(cap, unicodedata.normalize("NFD", "Le café était"))
    assert words_apart == words is not None and apart.width == pytest.approx(composed.width)
    thai, words = line_glyphs(cap, "น้ำ ดำ")   # more glyphs than letters: none is lost
    assert words is None and len(thai) > len("น้ำดำ")
    even, words = line_glyphs(cap, "ดำ -> ขาว")   # one glyph more and one less: the count alone does not tell
    assert words is None and len(even) == len("ดำ->ขาว")


def test_a_font_with_ligatures_keeps_the_words_of_a_caption_line_apart(make_project) -> None:
    project = load(make_project, [narrated("a", "Card.")], [{"type": "captions"}], theme={"font": "DejaVu Serif"})
    (cap,) = built(project, "a")
    assert line_glyphs(cap, "office")[1] == [[0, 1, 2, 3, 4, 5]]


def test_a_word_wider_than_the_picture_is_shrunk_with_all_its_letters(make_project, tmp_path: Path) -> None:
    (cap,) = built(load(make_project, [narrated("a", "Card.")], [{"type": "captions"}]), "a", size=(180, 320))
    for letter in "xW":
        # ``built`` has left its tiny frame; Manim would reuse a drawing made in a wider one
        with tempconfig({"pixel_width": 180, "pixel_height": 320, "media_dir": tmp_path}):
            word, letters = line_glyphs(cap, letter * 70, max_width=3.0)
        assert letters == [list(range(70))] and len(word.family_members_with_points()) == 70
        assert word.width == pytest.approx(3.0)
        assert word[69].width == pytest.approx(word[0].width, rel=0.01)


@pytest.mark.parametrize("style", ["subtitles", "karaoke"])
def test_hindi_captions_show_without_a_highlight(make_project, style: str) -> None:
    text = "नमस्ते दुनिया, यह एक परीक्षण है।"
    project = load(make_project, [narrated("a", text)], [{"type": "captions", "style": style}], language="hi")
    (cap,) = built(project, "a")
    states = {state for t in np.arange(0, 5, 0.1) if (state := cap.state(t)) is not None}
    assert states and all(cap.pose(cap.built, state).family_members_with_points() for state in states)   # type: ignore[attr-defined]
    assert project.scene("a").beats[0].text == text


# ----- ElevenLabs with timestamps (mocked) ----------------------------------------------------------


def timestamped(text: str, audio: bytes = b"MP3DATA") -> bytes:
    return json.dumps({"audio_base64": base64.b64encode(audio).decode(), "alignment": alignment_of(text), "normalized_alignment": None}).encode()


def test_synthesize_timed_uses_the_timestamps_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeAPI()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    fake.responses = [timestamped("Hi."), b"not json", json.dumps({"audio_base64": "QUJD"}).encode()]
    p = provider(voice_id="abc")
    audio, alignment = p.synthesize_timed("Hi.", None, "Next.")
    assert audio == b"MP3DATA" and alignment is not None and alignment["characters"] == ["H", "i", "."]
    req = fake.requests[0]
    assert req.full_url == "https://api.elevenlabs.io/v1/text-to-speech/abc/with-timestamps?output_format=mp3_44100_128"
    assert req.get_header("Accept") == "application/json" and fake.body(0)["next_text"] == "Next."
    with pytest.raises(VidgenError, match="ElevenLabs returned no audio .*not json"):
        p.synthesize_timed("Hi.")
    assert p.synthesize_timed("Hi.") == (b"ABC", None)   # audio without timings


def test_tts_stores_alignments_when_asked(make_project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    fake = FakeAPI()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    scenes = [narrated("a", "Hello there.", "Second beat.")]
    root = make_project(minimal_config(scenes=scenes, voice={"timestamps": True}))
    fake.responses = [timestamped("Hello there.", b"A1"), timestamped("Second beat.", b"A2")]
    run_tts(Project.load(root), out=lambda s: None)
    audio = root / "audio"
    assert (audio / "a_b1.mp3").read_bytes() == b"A1"
    assert read_alignment(audio, "a_b1", "Hello there.") is not None and read_alignment(audio, "a_b2", "Second beat.") is not None
    assert all("/with-timestamps" in r.full_url for r in fake.requests)
    # without timestamps the plain endpoint is used and a stale alignment removed
    (root / "video.yaml").write_text(
        (root / "video.yaml").read_text(encoding="utf-8").replace("timestamps: true", "timestamps: false"), encoding="utf-8"
    )
    run_tts(Project.load(root), beat_ids=["a_b1"], force=True, out=lambda s: None)
    assert "/with-timestamps" not in fake.requests[-1].full_url
    assert not alignment_path(audio, "a_b1").exists() and alignment_path(audio, "a_b2").exists()


# ----- rendered + lint -------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_captions_render_into_the_frames_and_the_layout_dump(make_project, tmp_path: Path) -> None:
    project = load(make_project, [bullets("s", beats=2)], [{"type": "captions"}])
    scene = render(project, "s", tmp_path / "media", per_beat=1)
    texts = [o["text"] for frame in scene.layout for o in objects_of(frame, "captions") if o["kind"] == "text"]
    assert texts and all(t in "one two three four five six seven eight" for t in texts)
    # the scene's safe area ends above the captions' band
    assert scene.safe_box.y0 > scene.frame_safe.y0 + 0.3


@pytest.mark.render
@pytest.mark.slow
@pytest.mark.parametrize("position", ["bottom", "center"])
def test_lint_sees_captions_over_scene_text(position: str, make_project) -> None:
    """Bottom captions reserve their band (no finding: they pass the contrast and size rules
    too); centred ones over a centred text card are an ``overlay_overlap``."""
    from vidgen.lint import RULES, lint_project

    card = {"id": "s", "type": "text_card", "beats": [{"text": "one two three four five six seven eight nine ten"}],
             "params": {"text": "A card with a long line of text in the middle of the frame", "size": "heading"}}
    root = make_project(minimal_config(scenes=[card], overlays=[{"type": "captions", "position": position}], narration=NARRATION,
                                       preview={"width": 320, "height": 180, "fps": FPS}))
    result = lint_project(Project.load(root), rules=[name for name, entry in RULES.items() if entry.scope == "still"])
    found = sorted({f.rule for f in result.findings})
    assert found == ([] if position == "bottom" else ["overlay_overlap"]), [f.message for f in result.findings]
