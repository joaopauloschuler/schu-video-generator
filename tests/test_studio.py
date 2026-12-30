"""Score files and their rendering (Steps 184-185): theory, step patterns, checks
with clear messages, deterministic seamless loops and one-shots, ``vidgen music render``, the
instrument library, effects and ``vidgen music patches``."""

from __future__ import annotations

import json
import math
import re
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from vidgen import cli, loudness, music
from vidgen.composer import INSTRUMENTS as COMPOSED
from vidgen.errors import VidgenError
from vidgen.sfx import RATE, decode_audio, is_own_render, read_wav, wav_bytes, write_wav
from vidgen.studio import INSTRUMENTS, load_music_score, parse_music_score, render_music_score, score_outline
from vidgen.studio.patterns import ACCENT_GAIN, SOFT_GAIN, accent_steps, parse_accent, parse_steps
from vidgen.studio.instruments import NICKNAMES, find_instrument
from vidgen.studio.kit import HIT_NAMES
from vidgen.studio.theory import close_voicing, degree_interval, led_voicing, note_name, note_number, parse_chord, parse_key

DEMO = Path(__file__).parent / "data" / "studio" / "tidewater.yaml"


def _score(**changes: Any) -> dict[str, Any]:
    """A small valid score (8 bars at 120 BPM: 16 s), changed by ``changes``."""
    data: dict[str, Any] = {
        "key": "A minor",
        "tempo": 120,
        "progression": "i VI III VII",
        "sections": [{"name": "a", "bars": 4}, {"name": "b", "bars": 4}],
        "tracks": {
            "pad": {"instrument": "pad", "play": "chords"},
            "kick": {"instrument": "kick", "steps": "x... x... x... x...", "rest": ["a"]},
            "bass": {"instrument": "synth_bass", "steps": ".1.1 .1.1 .1.1 .1.1"},
        },
    }
    data.update(changes)
    return data


def _problems(data: Any) -> str:
    with pytest.raises(VidgenError) as info:
        parse_music_score(data, "t.yaml")
    return str(info.value)


# ----- theory ----------------------------------------------------------------------------------------


def test_notes_and_keys() -> None:
    assert note_number("C4") == 60 and note_number("A4") == 69 and note_number("Bb3") == 58 and note_number("C#5") == 73
    assert note_name(69) == "A4" and note_name(70, flats=True) == "Bb4"
    with pytest.raises(VidgenError, match="capital letter"):
        note_number("a4")
    for text, name in (("A minor", "A minor"), ("Am", "A minor"), ("F#", "F# major"), ("Bb major", "Bb major"), ("D dorian", "D dorian")):
        assert parse_key(text).name == name
    assert parse_key("E minor").scale == (4, 6, 7, 9, 11, 0, 2)
    with pytest.raises(VidgenError, match="did you mean 'A minor'"):
        parse_key("A minr")
    assert parse_key("E", "minor").name == "E minor" and parse_key("D dorian").minor and not parse_key("D").minor
    assert parse_key("D minor").flats and parse_key("F major").flats and not parse_key("E minor").flats


def test_roman_numerals_and_chord_names() -> None:
    a_minor = parse_key("A minor")
    chords = {s: parse_chord(s, a_minor) for s in ("i", "VI", "III", "VII", "iv7", "V7", "bVII", "ii°", "Vsus4", "VI/3")}
    assert chords["i"].name == "Am" and chords["i"].pitch_classes == (9, 0, 4)
    assert chords["VI"].name == "F" and chords["VII"].name == "G" and chords["III"].name == "C"
    assert chords["iv7"].name == "Dm7" and chords["iv7"].intervals == (0, 3, 7, 10)
    assert chords["V7"].pitch_classes == (4, 8, 11, 2)  # E7: the raised leading tone
    assert chords["ii°"].intervals == (0, 3, 6) and chords["Vsus4"].intervals == (0, 5, 7)
    assert chords["VI/3"].bass == 9  # F/A
    assert (chords["iv7"].degree, chords["iv7"].quality) == (3, "m7") and parse_chord("Fmaj7", a_minor).degree is None
    names = {s: parse_chord(s, a_minor) for s in ("Dm(add9)", "G7sus4", "C/E", "Bdim", "Bm7b5", "C6/9", "Fmaj7", "Gmaj9", "Cmaj7(#11)", "A5")}
    assert names["Dm(add9)"].intervals == (0, 2, 3, 7)
    assert names["G7sus4"].intervals == (0, 5, 7, 10)
    assert names["C/E"].bass == 4 and names["C/E"].root == 0
    assert names["Bdim"].intervals == (0, 3, 6) and names["Bm7b5"].intervals == (0, 3, 6, 10)
    assert names["C6/9"].intervals == (0, 2, 4, 7, 9) and names["Fmaj7"].intervals == (0, 4, 7, 11)
    assert names["Gmaj9"].intervals == (0, 2, 4, 7, 11) and names["Cmaj7(#11)"].intervals == (0, 4, 6, 7, 11)
    assert names["A5"].intervals == (0, 7)
    with pytest.raises(VidgenError, match="lower case"):
        parse_chord("VIm", a_minor)
    with pytest.raises(VidgenError, match="cannot read 'x'"):
        parse_chord("Amx", a_minor)
    with pytest.raises(VidgenError, match="not a chord"):
        parse_chord("H7", a_minor)


def test_degrees_follow_the_chord_then_the_key() -> None:
    key = parse_key("A minor")
    am, f, g7sus = parse_chord("Am", key), parse_chord("F", key), parse_chord("G7sus4", key)
    assert [degree_interval(am, key, d) for d in (1, 3, 5, 8)] == [0, 3, 7, 12]
    assert degree_interval(am, key, 7) == 10 and degree_interval(f, key, 7) == 11  # the key's G and E
    assert degree_interval(g7sus, key, 3) == 5 and degree_interval(g7sus, key, 7) == 10  # a sus chord's 3 is its 4th
    assert degree_interval(am, key, 9) == 14 and degree_interval(am, key, 2) == 2


def test_voicings() -> None:
    key = parse_key("C major")
    c, f, g = (parse_chord(s, key) for s in ("C", "F", "G"))
    assert close_voicing(c, 3) == (48, 52, 55)
    first = led_voicing(c, 3, None)
    assert first == (48, 52, 55)
    near = led_voicing(f, 3, first)
    assert abs(sum(near) / 3 - sum(first) / 3) < 4 and {n % 12 for n in near} == {5, 9, 0}
    assert {n % 12 for n in led_voicing(g, 3, near)} == {7, 11, 2}


# ----- step patterns ---------------------------------------------------------------------------------


def test_step_patterns() -> None:
    drums = parse_steps("x... X... o... x?x!", "p")
    assert len(drums) == 1 and len(drums[0]) == 14
    assert [s.gain for s in drums[0] if s.sounds] == [1.0, ACCENT_GAIN, SOFT_GAIN, SOFT_GAIN, ACCENT_GAIN]
    tune = parse_steps(["E5 - - . G5 - . .", "C#6 - 1 3' 5, * . ."], "p")
    assert [len(b) for b in tune] == [8, 8]
    assert tune[0][0].kind == "note" and tune[0][0].value == 76 and tune[0][1].kind == "hold"
    assert tune[1][0].value == 85 and tune[1][3].octaves == 1 and tune[1][4].octaves == -1 and tune[1][5].kind == "chord"
    assert [len(b) for b in parse_steps("x | - | - | -", "p")] == [1, 1, 1, 1]
    for bad, message in (("- x", "starts with '-'"), ("x.-.", "rest cannot be held"), ("x a", "capital letter"), ("x||x", "empty bar"), (".!", "only a hit")):
        with pytest.raises(VidgenError, match=message):
            parse_steps(bad, "p")
    assert parse_accent("3+3+2", "a") == (3, 3, 2)
    assert accent_steps((3, 3, 2), 16) == {0, 3, 6, 8, 11, 14} and accent_steps((3, 3, 2), 12) is None


# ----- checks ----------------------------------------------------------------------------------------


def test_demo_score_reads() -> None:
    score = load_music_score(DEMO)
    outline = score_outline(score)
    assert outline["title"] == "Tidewater" and outline["bars"] == 24 and outline["loop"]
    assert [(s["name"], s["bars"]) for s in outline["sections"]] == [("intro", 4), ("build", 8), ("lift", 8), ("outro", 4)]
    assert outline["sections"][1]["chords"] == ["Em", "C", "G", "D"] and outline["sections"][2]["chords"] == ["C", "D", "Em", "Em"]
    tracks = {t["name"]: t for t in outline["tracks"]}
    assert tracks["kick"]["sections"] == ["build", "lift", "outro"] and tracks["melody"]["sections"] == ["lift"]
    assert score.beat == 26664 and score.bar == 4 * 26664 and score.samples == 24 * score.bar


def test_every_problem_is_reported_with_a_suggestion() -> None:
    data = _score(tempp=3, key="A minr", progression="i VIm Q7")
    data["tracks"] = {
        "kick": {"instrument": "kik", "steps": "x..."},
        "bass": {"instrument": "synth_bass", "steps": "1..1 a...", "rest": ["bb"]},
        "arp": {"instrument": "pluck", "steps": "1358 5315 1358 531", "accent": "3+3+2"},
        "hat": {"instrument": "hat", "steps": "x.3.", "octave": 4},
        "pad": {"instrument": "pad", "play": "chords", "sections": {"b": "rest"}},
        "lead": {"instrument": "bell", "play": "chords"},
    }
    text = _problems(data)
    for part in (
        "tempp: unknown key; did you mean 'tempo'?",
        "did you mean 'A minor'?",
        "'VIm': a Roman numeral shows minor by lower case",
        "'Q7' is not a chord",
        "unknown instrument 'kik'; did you mean 'kick'?",
        "no section 'bb'; did you mean 'b'?",
        "notes start with a capital letter",
        "do not fill bar 1 of the steps (15 steps)",
        "hat has no pitch",
        "list the section in rest: (rest: [b])",
        "bell cannot hold chords",
    ):
        assert part in text, part
    assert text.count("'Q7' is not a chord") == 1  # reported once, not per section


def test_chords_with_beats_of_their_own() -> None:
    from vidgen.studio_app.song import analyse_progression

    data = _score(progression="i VI:2 VII/3:2 V", chord_bars=2)
    score = parse_music_score(data)
    beats = [round(c.length / score.beat, 6) for s in score.sections for c in s.chords]
    written = [8, 2, 2, 8]
    expected: list[float] = []
    for section in score.sections:
        left, k = 4 * section.bars, 0
        while left:
            expected.append(min(written[k % 4], left))
            left, k = left - expected[-1], k + 1
    assert beats == expected
    facts = analyse_progression(["i", "VI:2"], score.key)   # the studio page: the beats stay when the chords are edited
    assert facts is not None and facts["text"] == "i VI:2" and [c["numeral"] for c in facts["chords"]] == ["i", "VI"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"tempo": 400}, "tempo: 400 is out of range"),
        ({"time": "4-4"}, "time: write the time signature"),
        ({"bars": 8}, "give either bars or sections"),
        ({"sections": [{"name": "a", "bars": 4}, {"name": "a", "bars": 4}]}, "section 'a' is already used"),
        ({"progression": None}, "progression: missing: tracks pad, bass play notes"),
        ({"chord_bars": 0.3}, "not a whole number of beats"),
        ({"progression": "i V7:0"}, "progression[1]: 'V7:0': write a chord's length as a whole number of beats"),
        ({"progression": "i:1.5 V7"}, "progression[0]: 'i:1.5': write a chord's length as a whole number of beats"),
        ({"tracks": {}}, "at least one track"),
        ({"tracks": {"k": {"instrument": "kick"}}}, "no steps for section 'a'"),
        ({"tracks": {"k": {"instrument": "kick", "steps": "x", "settings": {"decy": 0.1}}}}, "did you mean 'decay'"),
        ({"tracks": {"k": {"instrument": "kick", "steps": "x", "settings": {"decay": 9}}}}, "decay: 9 is out of range"),
        ({"tracks": {"k": {"instrument": "kick", "steps": "x", "rest": ["a"], "only": ["b"]}}}, "not both"),
        ({"loop": "yes"}, "loop: expected true"),
        ({"version": 2}, "score files of version 1"),
    ],
)
def test_score_problems(change: dict[str, Any], message: str) -> None:
    data = _score(**change)
    if data.get("progression") is None:
        data.pop("progression")
    assert message in _problems(data)


def test_drums_need_no_progression_and_bars_make_one_section() -> None:
    score = parse_music_score({"key": "C", "tempo": 100, "bars": 2, "tracks": {"k": {"instrument": "kick", "steps": "x.x."}}})
    assert [s.name for s in score.sections] == ["main"] and score.bars == 2


def test_explicit_voicing_and_section_key() -> None:
    data = _score(progression=[{"chord": "Dm(add9)", "notes": ["D3", "A3", "E4", "F4"], "bass": "D2"}, "Bb"])
    data["sections"][1]["key"] = "C minor"
    data["sections"][1]["progression"] = "i iv"
    score = parse_music_score(data)
    first = score.sections[0].chords[0]
    assert first.notes == (50, 57, 64, 65) and first.bass_note == 38 and first.chord.name == "Dm(add9)"
    assert [c.chord.name for c in score.sections[1].chords] == ["Cm", "Fm", "Cm", "Fm"] and score.sections[1].key.name == "C minor"


# ----- rendering ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def small_loop() -> tuple[Any, np.ndarray]:
    score = parse_music_score(_score())
    return score, render_music_score(score)


@pytest.mark.slow
def test_loop_is_exact_level_deterministic_and_seamless(small_loop: tuple[Any, np.ndarray]) -> None:
    score, audio = small_loop
    assert audio.dtype == np.float32 and audio.shape == (score.samples, 2) and not audio.flags.writeable
    assert score.samples == 8 * 4 * 24000
    assert loudness.integrated_loudness(audio) == pytest.approx(music.MUSIC_LEVEL, abs=0.05)
    assert np.array_equal(audio, render_music_score(parse_music_score(_score())))
    x = audio.astype(np.float64)
    steps = np.abs(np.diff(x, axis=0))
    assert (np.abs(x[0] - x[-1]) <= np.quantile(steps, 0.999, axis=0)).all()
    assert 20 * math.log10(float(np.abs(x).max())) < -9


@pytest.mark.slow
def test_sections_rest_and_seed_changes_the_pad(small_loop: tuple[Any, np.ndarray]) -> None:
    score, audio = small_loop
    half = score.samples // 2
    low = lambda x: float(np.sqrt(np.mean(np.fft.irfft(np.fft.rfft(x.mean(axis=1)) * (np.fft.rfftfreq(len(x), 1 / RATE) < 70), len(x)) ** 2)))
    assert low(audio[half:].astype(np.float64)) > 1.5 * low(audio[:half].astype(np.float64))  # the kick plays only in b
    other = render_music_score(parse_music_score(_score(seed=2)))
    assert not np.array_equal(audio, other)


@pytest.mark.slow
def test_one_shot_keeps_its_tail_and_ends_silent() -> None:
    data = _score(loop=False)
    data["tracks"]["bell"] = {"instrument": "bell", "steps": "x . . . | . . . . | . . . . | . . . 8"}
    score = parse_music_score(data)
    audio = render_music_score(score)
    assert score.samples < len(audio) <= score.samples + 8 * RATE + RATE
    assert np.abs(audio[-10:]).max() < 1e-4 and np.abs(audio[:5]).max() < 0.01
    assert loudness.integrated_loudness(audio) == pytest.approx(music.MUSIC_LEVEL, abs=0.05)


@pytest.mark.slow
def test_demo_renders_with_its_lift() -> None:
    score = load_music_score(DEMO)
    audio = render_music_score(score).astype(np.float64)
    assert len(audio) == score.samples and loudness.integrated_loudness(audio) == pytest.approx(-28.0, abs=0.05)
    levels = {s.name: loudness.integrated_loudness(audio[score.section_start(s) : score.section_start(s) + s.bars * score.bar]) for s in score.sections}
    assert levels["intro"] < levels["build"] < levels["lift"]
    steps = np.abs(np.diff(audio, axis=0))
    assert (np.abs(audio[0] - audio[-1]) <= np.quantile(steps, 0.999, axis=0)).all()


@pytest.mark.slow
def test_every_instrument_plays() -> None:
    tracks = {}
    for name, inst in INSTRUMENTS.items():
        tracks[name] = {"instrument": name, "play": "chords"} if inst.kind == "pad" else {"instrument": name, "steps": "x.x." if inst.kind == "drum" else "1 3 5 *"}
    score = parse_music_score({"key": "D minor", "tempo": 110, "bars": 1, "progression": "i", "tracks": tracks})
    audio = render_music_score(score)
    assert np.isfinite(audio).all() and np.abs(audio).max() > 0


@pytest.mark.slow
def test_studio_imports_no_video_code() -> None:
    import subprocess
    import sys

    # every module of the package (check, templates, measure... are not imported by its __init__)
    code = (
        "import importlib, pkgutil, sys, vidgen.studio as s\n"
        "for m in pkgutil.iter_modules(s.__path__): importlib.import_module('vidgen.studio.' + m.name)\n"
        "print(' '.join(sorted(sys.modules)))"
    )
    loaded = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True).stdout.split()
    assert "manim" not in loaded and "vidgen.studio.check" in loaded and "vidgen.studio.templates" in loaded
    # an allow-list (Step 191): the building blocks it imports (music, sfx, loudness, errors) and
    # what those import (music reads cue settings from config; config its language rules and, since
    # Step 209, the DOI / ISBN / URL checks of vidgen.references, which imports only the standard library)
    allowed = {"vidgen", "vidgen.music", "vidgen.sfx", "vidgen.loudness", "vidgen.errors", "vidgen.config", "vidgen.languages",
               "vidgen.references", "vidgen.textnorm", "vidgen.voicesounds", "vidgen.word_anchors"}
    assert sorted(m for m in loaded if m.startswith("vidgen") and not m.startswith("vidgen.studio") and m not in allowed) == []


# ----- the command ---------------------------------------------------------------------------------------


@pytest.mark.slow
def test_music_render_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "theme.yaml"
    path.write_text(yaml.safe_dump(_score(title="Theme")), encoding="utf-8")
    out = tmp_path / "theme.wav"
    assert cli.main(["music", "render", str(path), "--out", str(out), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["action"] == "render" and doc["title"] == "Theme" and doc["bars"] == 8
    assert doc["loudness"] == pytest.approx(-28.0, abs=0.1) and doc["wav_seconds"] == pytest.approx(16.0)
    assert [s["name"] for s in doc["sections"]] == ["a", "b"] and doc["sections"][1]["start"] == pytest.approx(8.0)
    assert read_wav(out).shape == (16 * RATE, 2)
    assert cli.main(["music", "render", str(path), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Theme: A minor, 120 BPM, 4/4, 8 bars = 16.00 s (a seamless loop)" in text and "loudness: -28.0 LUFS" in text
    path.write_text("key: A minor\ntempo: 120\nbars: 2\ntracks: {k: {instrument: kik, steps: x}}\n", encoding="utf-8")
    assert cli.main(["music", "render", str(path), "--out", str(out)]) == 1
    assert "did you mean 'kick'" in capsys.readouterr().err


NOISE = np.random.default_rng(1).uniform(-0.5, 0.5, (4801, 2)).astype(np.float32)


def test_a_render_is_marked_and_the_mark_changes_no_sample(tmp_path: Path) -> None:
    marked, plain, copy = tmp_path / "marked.wav", tmp_path / "plain.wav", tmp_path / "copy.wav"
    write_wav(marked, NOISE, mark=True)
    write_wav(plain, NOISE)
    shutil.copyfile(marked, copy)
    assert is_own_render(marked) and is_own_render(copy) and not is_own_render(plain)
    raw = marked.read_bytes()
    assert int.from_bytes(raw[4:8], "little") == len(raw) - 8 and raw[44 + NOISE.size * 2 :][:4] == b"LIST"
    assert plain.read_bytes() == wav_bytes(NOISE)
    assert np.array_equal(decode_audio(marked), decode_audio(plain)) and np.array_equal(read_wav(marked), read_wav(plain))
    write_wav(marked, NOISE[:, 0], mark=True)
    assert is_own_render(marked)


def _resized(raw: bytes, data_bytes: int) -> bytes:
    """``raw`` (a WAV with a 44-byte header) with its RIFF size and a ``data`` size put right."""
    return raw[:4] + (len(raw) - 8).to_bytes(4, "little") + raw[8:40] + data_bytes.to_bytes(4, "little") + raw[44:]


def test_a_changed_or_unreadable_file_is_not_vidgens_render(tmp_path: Path) -> None:
    path = tmp_path / "x.wav"
    write_wav(path, NOISE, mark=True)
    raw, size = path.read_bytes(), NOISE.size * 2
    end = 44 + size
    changed = {
        "a sample": raw[:100] + bytes([raw[100] ^ 1]) + raw[101:],
        "a byte more in data": _resized(raw[:end] + b"\0" + raw[end:], size + 1),
        "a frame more in data": _resized(raw[:end] + bytes(4) + raw[end:], size + 4),
        "a chunk of markers": _resized(raw[:end] + b"cue \4\0\0\0\0\0\0\0" + raw[end:], size),
        "cut off": raw[:-10],
        "empty": b"",
        "not a WAV": b"vidgen music render" * 20,
    }
    for what, content in changed.items():
        path.write_bytes(content)
        assert not is_own_render(path), what
    assert not is_own_render(tmp_path) and not is_own_render(tmp_path / "missing.wav")


@pytest.mark.parametrize("name", ["theme.yaml", "pulse"])
def test_music_render_replaces_only_its_own_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """A score file and a bed made by its own code; the synthesis is a stand-in."""
    calls: list[str] = []

    def synthesis(*_: Any) -> np.ndarray:
        calls.append(name)
        return np.tile(NOISE, (10, 1))

    monkeypatch.setattr("vidgen.studio.render_music_score", synthesis)
    monkeypatch.setattr("vidgen.music.bed_loop", synthesis)
    monkeypatch.chdir(tmp_path)
    Path("theme.yaml").write_text(yaml.safe_dump(_score()), encoding="utf-8")
    out = Path(Path(name).stem + ".wav")
    assert cli.main(["music", "render", name]) == 0 and cli.main(["music", "render", name]) == 0
    assert len(calls) == 2 and is_own_render(out)
    authors = wav_bytes(NOISE)
    out.write_bytes(authors)
    capsys.readouterr()
    assert cli.main(["music", "render", name]) == 1
    message = capsys.readouterr().err
    assert all(words in message for words in (str(out), "--out", "--force", "older vidgen")) and len(calls) == 2 and out.read_bytes() == authors
    assert cli.main(["music", "render", name, "--out", str(out)]) == 1 and len(calls) == 2 and out.read_bytes() == authors
    assert cli.main(["music", "render", name, "--out", str(out), "--force"]) == 0 and is_own_render(out)
    assert cli.main(["music", "render", name, "--out", str(out)]) == 0 and is_own_render(out)
    mp3 = Path("theirs.mp3")
    mp3.write_bytes(b"mine")
    capsys.readouterr()
    assert cli.main(["music", "render", name, "--out", str(mp3)]) == 1 and mp3.read_bytes() == b"mine"
    assert "theirs.mp3 exists, and an MP3 has no mark" in (message := capsys.readouterr().err) and "--force to replace it" in message
    assert cli.main(["music", "render", name, "--out", str(mp3), "--force"]) == 0 and mp3.read_bytes() != b"mine"
    out.unlink()
    out.mkdir()
    calls.clear()
    capsys.readouterr()
    for options in ([], ["--force"], ["--out", str(out)]):
        assert cli.main(["music", "render", name, *options]) == 1 and "is a folder" in capsys.readouterr().err
    assert not calls


def test_music_render_names_the_problems_of_a_score_before_an_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("theme.yaml").write_text(yaml.safe_dump(_score(tempoo=1)), encoding="utf-8")
    Path("theme.wav").write_bytes(b"the author's")
    assert cli.main(["music", "render", "theme.yaml"]) == 1 and "tempoo" in capsys.readouterr().err


# ----- Step 185: the instrument library and effects ----------------------------------------------------


def _fx(tracks: dict[str, Any], bars: int = 4, loop: bool = True) -> tuple[Any, np.ndarray]:
    """A small score (120 BPM, A minor, one chord) of ``tracks`` and its audio as float64."""
    score = parse_music_score({"key": "A minor", "tempo": 120, "bars": bars, "progression": "i", "loop": loop, "seed": 4, "tracks": tracks})
    return score, render_music_score(score).astype(np.float64)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x**2)))


def _band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return np.fft.irfft(np.fft.rfft(x, axis=0) * ((f >= lo) & (f < hi))[:, None], len(x), axis=0)


def _seamless(x: np.ndarray) -> bool:
    steps = np.abs(np.diff(x, axis=0))
    return bool((np.abs(x[0] - x[-1]) <= np.quantile(steps, 0.999, axis=0)).all())


_PAD = {"instrument": "pad", "play": "chords", "settings": {"tone": 4000}}


def test_effects_are_read_with_defaults_and_switched_off_per_section() -> None:
    from vidgen.studio.effects import Duck, Echo

    data = _score()
    data["tracks"]["pad"].update({"lowpass": [[0, 500], [4, 3000]], "duck": "kick", "volume": {"from": -6, "to": 0}, "sections": {"b": {"duck": "none", "lowpass": 2000}}})
    data["tracks"]["bass"].update({"echo": True, "reverb": 0.3, "spread": 0.2, "gate": "x.x.x.x.", "width": 1.5})
    score = parse_music_score(data)
    pad, bass = (next(t for t in score.tracks if t.name == n) for n in ("pad", "bass"))
    a, b = pad.parts["a"], pad.parts["b"]
    assert a.duck == Duck("kick", 0.45, 0.15) and b.duck is None
    assert a.lowpass is not None and a.lowpass.points == ((0, 500), (4, 3000)) and b.lowpass is not None and b.lowpass.constant == 2000
    assert a.volume_curve is not None and a.volume_curve.ramp and a.volume_db == 0
    part = bass.parts["a"]
    assert part.echo == Echo(0.75, 0.35, 2, True) and part.reverb is not None and part.reverb.mix == 0.3 and part.spread == 0.2
    assert part.gate is not None and part.gate.floor == 0.08 and part.width is not None and part.width.constant == 1.5
    tracks = {t["name"]: t for t in score_outline(score)["tracks"]}
    assert tracks["pad"]["effects"] == ["volume curve", "lowpass", "duck"] and tracks["kick"]["effects"] == []
    assert tracks["bass"]["effects"] == ["spread", "width", "gate", "echo", "reverb"]


@pytest.mark.parametrize(
    ("track", "change", "message"),
    [
        ("pad", {"duck": "kik"}, "tracks.pad.duck: no track 'kik'; did you mean 'kick'?"),
        ("kick", {"duck": "kick"}, "cannot duck under itself"),
        ("pad", {"lowpass": [[4, 500], [0, 900]]}, "must not go back"),
        ("pad", {"lowpass": 20}, "tracks.pad.lowpass: 20 is out of range"),
        ("pad", {"lowpass": "bright"}, "expected a number, {from: a, to: b}"),
        ("pad", {"volume": {"from": -6}}, "a ramp needs from and to"),
        ("bass", {"echo": {"dela": 1}}, "did you mean 'delay'"),
        ("bass", {"echo": {"pingpong": "yes"}}, "pingpong: expected true or false"),
        ("bass", {"gate": "x.3."}, "a gate pattern has no pitch"),
        ("bass", {"reverb": {"mix": 2}}, "reverb.mix: 2 is out of range"),
        ("bass", {"sections": {"b": {"rever": 0.2}}}, "did you mean 'reverb'"),
        ("bass", {"gate": {"duty": 0.5}}, "gate needs steps"),
    ],
)
def test_effect_problems(track: str, change: dict[str, Any], message: str) -> None:
    data = _score()
    data["tracks"][track].update(change)
    assert message in _problems(data)


@pytest.mark.slow
def test_ducking_pumps_on_the_kick_or_the_beat() -> None:
    beat = 24000
    for tracks in (
        {"pad": {**_PAD, "duck": {"to": "kick", "depth": 0.8}}, "kick": {"instrument": "kick", "steps": "xxxx", "volume": -60}},
        {"pad": {**_PAD, "duck": {"to": "beat", "depth": 0.8}}},
    ):
        score, x = _fx(tracks)
        y = _band(x, 300, 3000).reshape(-1, beat, 2)
        dip, mid = _rms(y[:, beat // 16 : beat // 8]), _rms(y[:, beat // 2 : 3 * beat // 4])
        assert dip < 0.5 * mid and _seamless(x)
        assert loudness.integrated_loudness(x) == pytest.approx(-28.0, abs=0.05)


@pytest.mark.slow
def test_gate_sweep_volume_and_width_move_the_sound() -> None:
    beat = 24000
    _, x = _fx({"pad": {**_PAD, "gate": {"steps": "x...x...x...x...", "duty": 0.5, "floor": 0}}})
    y = x.reshape(-1, beat, 2)
    assert _rms(y[:, beat // 2 + 2000 : beat - 500]) < 0.05 * _rms(y[:, 500 : beat // 8]) and _seamless(x)
    _, x = _fx({"pad": {**_PAD, "lowpass": [[0, 300], [4, 4000]]}})
    high = _band(x, 1200, 5000)
    assert _rms(high[3 * 4 * beat :]) > 10 * _rms(high[: 4 * beat])
    _, x = _fx({"pad": {**_PAD, "volume": {"from": -20, "to": 0}}})
    assert _rms(x[3 * 4 * beat :]) > 4 * _rms(x[: 4 * beat])
    _, x = _fx({"pad": {**_PAD, "width": 0}})
    assert np.allclose(x[:, 0], x[:, 1], atol=1e-6)


@pytest.mark.slow
def test_echo_ping_pongs_and_reverb_leaves_a_tail() -> None:
    beat = 24000
    pluck = {"instrument": "pluck", "steps": "1... | .... | .... | ....", "settings": {"decay": 0.05, "ring": 0.1}, "pan": -0.8}
    _, dry = _fx({"p": pluck})
    _, wet = _fx({"p": {**pluck, "echo": {"delay": 1, "feedback": 0.5, "repeats": 2}}})
    first, second = wet[beat : beat + 4000], wet[2 * beat : 2 * beat + 4000]
    assert _rms(first[:, 1]) > 3 * _rms(first[:, 0]) and _rms(second[:, 0]) > 3 * _rms(second[:, 1])
    assert _rms(dry[beat : beat + 4000]) < 0.01 * _rms(first)
    _, dry = _fx({"p": pluck}, loop=False)
    _, wet = _fx({"p": {**pluck, "reverb": {"size": 3.0, "mix": 0.5}}}, loop=False)
    assert _rms(wet[RATE : 2 * RATE]) > 20 * _rms(dry[RATE : 2 * RATE])
    assert abs(np.corrcoef(wet[RATE : 2 * RATE, 0], wet[RATE : 2 * RATE, 1])[0, 1]) < 0.5  # a different tail per side


@pytest.mark.slow
def test_the_beds_sounds_can_be_written() -> None:
    """Everything momentum, ascent, horizon, beacon and neon do, in one score."""
    tracks = {
        "saws": {"instrument": "supersaw", "play": "chords", "lowpass": {"from": 900, "to": 3200}, "duck": {"to": "beat", "depth": 0.55, "release": 0.13},
                 "sections": {"b": {"gate": "XooXooXoXooXooXo", "octave": 4, "lowpass": 3400}}},
        "pad": {"instrument": "saw_pad", "play": "chords", "duck": "kick", "volume": [[0, -6], [2, 0]]},
        "glass": {"instrument": "glass", "play": "chords", "volume": [[0, -12], [1, 0], [2, -12]]},
        "kick": {"instrument": "kick", "steps": "x... x... x... x...", "sections": {"b": {"steps": "x... x... x... x.xx"}}},
        "snare": {"instrument": "gated_snare", "steps": "....x.......x..."},
        "hat": {"instrument": "hat", "steps": "o.x.o.x.o.x.o.x.", "spread": 0.25},
        "bass": {"instrument": "analog_bass", "steps": "1 8 1 8 1 8 1 8"},
        "sub": {"instrument": "sub", "steps": ".x.x.x.x", "settings": {"second": 0.3, "third": 0.1}},
        "arp": {"instrument": "square_pluck", "steps": "1358 5315 1358 5318", "accent": "3+3+2", "spread": 0.3},
        "fm": {"instrument": "fm_pluck", "steps": "x..x..x.x..x..x.", "echo": {"delay": 0.75, "feedback": 0.35, "repeats": 2}},
        "pulsar": {"instrument": "pulsar", "steps": "x..x..x.x..x..x.", "spread": 0.35},
        "static": {"instrument": "static", "steps": "x | - | - | -"},
        "lead": {"instrument": "soft_lead", "steps": "A5 - - - C6 - B5 - | A5 - - - - - . .", "reverb": {"size": 2.5, "mix": 0.3}},
        "tick": {"instrument": "tick", "steps": "x.x.x.x.x.x.x.x."},
        "riser": {"instrument": "riser", "steps": ". | . | x | -"},
        "boom": {"instrument": "boom", "steps": "x | . | . | ."},
    }
    data = {"key": "A minor", "tempo": 132, "progression": "i VI", "chord_bars": 2, "sections": [{"name": "a", "bars": 4}, {"name": "b", "bars": 4}], "tracks": tracks}
    score = parse_music_score(data)
    warnings: list[str] = []
    x = render_music_score(score, warnings).astype(np.float64)
    assert not warnings and np.isfinite(x).all() and _seamless(x)
    assert loudness.integrated_loudness(x) == pytest.approx(-28.0, abs=0.05)


def test_notes_out_of_range_are_left_out_with_a_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tracks = {"bell": {"instrument": "bell", "steps": "A4 G9 G9 A4"}, "pad": {"instrument": "pad", "play": "chords", "octave": 0, "transpose": -12}}
    score = parse_music_score({"key": "A minor", "tempo": 120, "bars": 1, "progression": "i", "tracks": tracks})
    warnings: list[str] = []
    render_music_score(score, warnings)
    assert any(w.startswith("tracks.bell: 2 notes in section 'main' left out (G9, 12544 Hz;") for w in warnings), warnings
    assert any(w.startswith("tracks.pad: ") and "change the track's octave or transpose" in w for w in warnings), warnings
    path = tmp_path / "high.yaml"
    path.write_text(yaml.safe_dump({"key": "A minor", "tempo": 120, "bars": 1, "progression": "i", "tracks": {"bell": tracks["bell"]}}), encoding="utf-8")
    assert cli.main(["music", "render", str(path), "--out", str(tmp_path / "high.wav"), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert len(doc["warnings"]) == 1 and "G9" in doc["warnings"][0]["message"]


def test_patches_describe_every_instrument_and_effect(capsys: pytest.CaptureFixture[str]) -> None:
    from vidgen.studio import EFFECTS

    assert cli.main(["music", "patches"]) == 0
    text = capsys.readouterr().out
    for name in list(INSTRUMENTS) + list(EFFECTS):
        assert f"  {name} (" in text or f"  {name}: " in text, name
    assert cli.main(["music", "patches", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    names = [i["name"] for i in doc["instruments"]]
    assert doc["action"] == "patches" and sorted(names) == sorted(INSTRUMENTS)
    assert list(dict.fromkeys(i["group"] for i in doc["instruments"])) == [
        "drums", "noises", "basses", "plucks and keys", "leads", "brass", "woodwinds", "organ", "strings", "percussion", "choir", "pads"]
    assert names.index("electric_piano") == names.index("grand_piano") + 1  # a preset follows its instrument
    assert len(text) < 20000  # short enough to read whole; the settings are asked for by name
    assert cli.main(["music", "patches", "electric_piano"]) == 0
    text = capsys.readouterr().out
    assert "takes the settings of grand_piano, by default kind electric, ring 0.12" in text and "      brightness " in text and "kalimba" not in text
    assert cli.main(["music", "patches", "duck"]) == 0
    assert capsys.readouterr().out.startswith("  duck: ")
    assert cli.main(["music", "patches", "vibes"]) == 1
    assert "did you mean 'vibraphone'" in capsys.readouterr().err
    assert set(INSTRUMENTS) >= {"kick", "clap", "hat", "gated_snare", "synth_bass", "analog_bass", "sub", "supersaw", "pad", "saw_pad", "glass", "pluck",
                                "bell", "piano", "soft_lead", "pulsar", "static", "riser"}
    for i in doc["instruments"]:
        assert i["words"] and all(s["low"] <= s["default"] <= s["high"] and s["words"] for s in i["settings"].values()), i["name"]
    assert {e["name"] for e in doc["effects"]} == set(EFFECTS) and doc["effects"][6]["fields"]["depth"]["default"] == 0.45


def test_music_render_writes_mp3(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "theme.yaml"
    path.write_text(yaml.safe_dump({"key": "C", "tempo": 120, "bars": 1, "tracks": {"k": {"instrument": "kick", "steps": "x.x."}}}), encoding="utf-8")
    out = tmp_path / "theme.mp3"
    assert cli.main(["music", "render", str(path), "--out", str(out)]) == 0
    assert out.read_bytes()[:2] in (b"\xff\xfb", b"\xff\xf3") and "wrote: " in capsys.readouterr().out
    assert cli.main(["music", "render", str(path), "--out", str(tmp_path / "theme.ogg")]) == 1
    assert "must be a .wav or .mp3 file" in capsys.readouterr().err


SKYLINE = DEMO.parent / "skyline_lift.yaml"


def test_effects_demo_reads() -> None:
    outline = score_outline(load_music_score(SKYLINE))
    tracks = {t["name"]: t for t in outline["tracks"]}
    assert outline["title"] == "Skyline Lift" and outline["bars"] == 32 and outline["seconds"] == pytest.approx(60.0)
    assert tracks["saws"]["effects"] == ["lowpass", "duck", "gate", "width", "volume curve"]
    assert {"echo", "reverb"} <= set(tracks["lead"]["effects"]) and tracks["roll"]["effects"] == ["volume curve"]


@pytest.mark.slow
def test_effects_demo_lifts_and_loops() -> None:
    score = load_music_score(SKYLINE)
    x = render_music_score(score).astype(np.float64)
    levels = {s.name: loudness.integrated_loudness(x[score.section_start(s) : score.section_start(s) + s.bars * score.bar]) for s in score.sections}
    assert max(levels["intro"], levels["build"], levels["outro"]) + 2 < levels["lift"] and _seamless(x)


def test_a_preset_is_its_instrument_with_other_defaults() -> None:
    from vidgen.studio.instruments import GENERAL_MIDI, PRESETS

    assert set(PRESETS) >= {"tuba", "trombone", "brass_section", "solo_cello", "contrabass", "upright_bass", "electric_bass", "strings", "tremolo_strings", "slow_strings"}
    assert set(GENERAL_MIDI.values()) <= set(INSTRUMENTS)

    def audio(name: str, settings: dict[str, Any]) -> np.ndarray:
        return render_music_score(parse_music_score(
            {"key": "C", "tempo": 120, "bars": 1, "progression": "I", "tracks": {"t": {"instrument": name, "steps": "G2 . C3 .", "settings": settings}}}))

    assert np.array_equal(audio("tuba", {}), audio("low_brass", {"players": 1, "brightness": 0.2}))
    assert np.array_equal(audio("tuba", {"brightness": 0.6}), audio("low_brass", {"players": 1, "brightness": 0.6}))


@pytest.mark.parametrize("name", ["strings", "brass_section"])
def test_a_section_for_every_pitch_is_as_loud_over_its_whole_range(name: str) -> None:
    from vidgen.sfx import loudness
    from vidgen.studio.render import PlacedNote, render_placed_notes

    instrument = INSTRUMENTS[name]
    low, high = (note_number(n) for n in instrument.range)
    around = {"strings": (35, 36, 51, 52, 59, 60), "brass_section": (55, 57, 58, 60)}[name]   # where one section takes over from the next
    levels = [loudness(render_placed_notes(instrument, [PlacedNote(0, RATE // 2, p)])[1]) for p in (low, *around, high)]
    assert max(levels) - min(levels) < 2.5


def test_a_line_from_the_trombones_to_the_trumpets_brightens_step_by_step() -> None:
    from vidgen.studio.render import PlacedNote, render_placed_notes

    def centre(pitch: int) -> float:
        x = render_placed_notes(INSTRUMENTS["brass_section"], [PlacedNote(0, RATE // 2, pitch)])[1].mean(axis=1)
        power = np.abs(np.fft.rfft(x)) ** 2
        return float((power * np.fft.rfftfreq(len(x), 1 / RATE)).sum() / power.sum())

    centres = [centre(p) for p in range(54, 63)]
    assert centres[-1] > 1.6 * centres[0]   # another tone, but nowhere at once
    assert max(b / a for a, b in zip(centres, centres[1:])) < 1.35


def test_a_general_midi_number_is_answered_with_the_instruments_name() -> None:
    with pytest.raises(VidgenError, match="tracks.t.instrument: instruments have names, not General MIDI numbers: 58 is 'tuba'"):
        parse_music_score(_score(tracks={"t": {"instrument": 58, "steps": "C3"}}))


def test_everyday_and_older_names_are_suggestions_that_lead_somewhere() -> None:
    assert not set(NICKNAMES) & set(INSTRUMENTS)
    assert {name for meant in NICKNAMES.values() for name in meant} <= {*INSTRUMENTS, *HIT_NAMES}
    for name, meant in {"vibes": "'vibraphone'", "saxophone": "'alto_sax'", "cello": "'solo_cello' or 'cellos'", "French horn": "'horn'", "harps": "'harp'",
                        "electric_guitar": "'clean_guitar'", "drums": "'kit'", "guitars": "'nylon_guitar', 'steel_guitar' or 'clean_guitar'",
                        "saxophon": "'alto_sax'", "solo_flute": "'flute'", "violín": "'solo_violin' or 'violins'", "drumset": "'kit'", "piano2": "'piano'", "pda": "'pad'"}.items():
        with pytest.raises(VidgenError, match=re.escape(f"unknown instrument '{name}'; did you mean {meant}?")):
            find_instrument(name)
    for name in ("shake", "shakers"):
        with pytest.raises(VidgenError, match="'shaker' is a hit of the drum kit"):
            find_instrument(name)
    for name in ("melody", "test", "staccato"):
        with pytest.raises(VidgenError, match=re.escape(f"unknown instrument '{name}' (instruments: ")):
            find_instrument(name)
    for name in COMPOSED:  # every instrument of `music: {compose: ...}` is one of the Synthesizer's, by the same or another name
        assert name in INSTRUMENTS or name in NICKNAMES, name
