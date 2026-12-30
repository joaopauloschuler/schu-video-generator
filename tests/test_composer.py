"""The composer (Step 147): moods, chords, determinism, the melody's rules, the loop, the
``compose:`` config, ``list-music`` and ``vidgen music preview``; the instruments and the old names of some."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from pydantic import ValidationError

from vidgen import composer, music, synth
from vidgen.cli import main
from vidgen.composer import MOODS, compose, compose_piece, parse_chord, parse_key
from vidgen.config import VideoConfig
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.score import Score
from vidgen.sfx import RATE

SEEDS = (1, 2, 3, 7, 42)
HAS_SYMUSIC = synth.symusic_version() == synth.SYMUSIC_VERSION


def _melody_bars(piece: composer.Piece) -> list[tuple[tuple[float, float, int], ...]]:
    meter = piece.mood.meter
    bars: list[list[tuple[float, float, int]]] = [[] for _ in range(piece.bars)]
    melody = next(p for p in piece.score.parts if p.name == "melody")
    for note in melody.notes:
        bar = int(note.start // meter)
        bars[bar].append((round(note.start - bar * meter, 6), round(note.length, 6), note.pitch))
    return [tuple(b) for b in bars]


# ----- keys and chords -----------------------------------------------------------------------------


def test_chords_from_roman_numerals() -> None:
    a_minor, c_major = parse_key("A minor", True), parse_key("C", False)
    v7 = parse_chord("V7", a_minor)
    assert v7.name == "E7" and v7.pitch_classes == (4, 8, 11, 2)
    assert v7.scale(a_minor)[6] == 8  # the raised leading tone (G#) over V in minor
    assert parse_chord("bVII", parse_key("F", False)).name == "Eb"
    assert parse_chord("ii°", parse_key("D minor", True)).name == "Edim"
    assert parse_chord("I/3", parse_key("G", False)).name == "G/B"
    assert parse_chord("ii7", c_major).name == "Dm7" and parse_chord("IVmaj7", c_major).name == "Fmaj7"
    assert parse_chord("Vsus4", c_major).pitch_classes == (7, 0, 2)
    assert parse_chord("bVI", parse_key("Bb", False)).name == "Gb"
    assert parse_chord("V9", c_major).tones == ((4, 7), (6, 11), (3, 5), (5, 9))  # no fifth, the 9th last
    assert parse_chord("vii°7", a_minor).tones[-1][0] == 5 and parse_chord("viiø", c_major).name == "Bm7b5"
    assert parse_chord("V/3", parse_key("F# minor", True)).name == "C#/E#"  # spelled by scale degree
    names = {symbol: parse_chord(symbol, c_major).name for symbol in ("iisus4", "i+", "ii7sus4", "Imaj7", "imaj7")}
    assert list(names.values()) == ["Dsus4", "Caug", "D7sus4", "Cmaj7", "Cmmaj7"]  # no "m" without a minor third
    for bad in ("X7", "Am", "I/x"):
        with pytest.raises(VidgenError, match="not a Roman numeral"):
            parse_chord(bad, c_major)


def test_keys() -> None:
    assert parse_key("Eb", False).name == "Eb major" and parse_key("F#", True).name == "F# minor"
    assert parse_key("F#m", False).name == parse_key("F# min", False).name == "F# minor"
    for bad in ("H major", "D# major", "c minor", "D dorian", ""):
        with pytest.raises(VidgenError, match="must be a note with major or minor"):
            parse_key(bad, False)
    assert composer.settings_problems("tense", "Em") == []
    assert composer.settings_problems("calm", "Em") == ["key 'Em': mood 'calm' is written for a major key; write 'E major' (or just 'E')"]


def test_every_progression_and_cell_of_every_mood_parses() -> None:
    for mood in MOODS.values():
        key = parse_key(mood.key, mood.minor)
        for progression in (*mood.themes, *mood.contrasts):
            assert parse_chord(progression.question[-1].split()[-1], key).root == (key.tonic + 7) % 12, (mood.name, progression)
            assert parse_chord(progression.answer[-1].split()[-1], key).root == key.tonic, (mood.name, progression)
            for bar in (*progression.question, *progression.answer):
                for symbol in bar.split():
                    parse_chord(symbol, key)
        for cell in (*mood.cells, mood.half, mood.full, mood.turn):
            composer.parse_cell(cell, mood.meter)
        assert mood.drums in composer.DRUM_PATTERNS
        assert mood.chords in composer.CHORD_PATTERNS and mood.bass in composer.BASS_PATTERNS


# ----- moods and settings --------------------------------------------------------------------------


@pytest.mark.parametrize("name", list(MOODS))
def test_mood_parameters_reach_the_score(name: str) -> None:
    mood = MOODS[name]
    piece = compose_piece(name)
    score = piece.score
    assert score.tempo == mood.tempo and score.key == mood.key and score.time_signature == (mood.meter, 4)
    assert piece.bars == mood.bars and score.length_beats == mood.bars * mood.meter
    defaults = composer.resolve_voices(mood)
    assert [p.name for p in score.parts] == [v.role for v in defaults]
    for part, voice in zip(score.parts, defaults):
        assert (part.instrument, part.drums, part.volume, part.pan, part.reverb) == (
            voice.instrument.name, part.name == "drums", voice.volume, voice.pan, voice.reverb,
        )
        assert part.notes and all(n.end <= score.length_beats + 1e-9 for n in part.notes)
    assert "drums" in [p.name for p in score.parts] or "No drums." in composer.describe(mood)
    assert 25 <= piece.seconds <= 60
    assert [s.name for s in score.sections][:2] == ["A1 question", "A1 answer"]


def test_settings_change_the_piece() -> None:
    piece = compose_piece("calm", key="E", tempo=80, bars=8, instruments={"melody": "flute", "pad": "none", "drums": "soft_drums", "bass": {"volume": -2}})
    score = piece.score
    assert score.key == "E major" and score.tempo == 80 and score.length_beats == 32
    parts = {p.name: p for p in score.parts}
    assert set(parts) == {"melody", "chords", "bass", "drums"}
    assert parts["melody"].instrument == "flute" and parts["drums"].instrument == "brush_kit" and parts["drums"].drums
    assert parts["bass"].volume == -2 and parts["bass"].instrument == "solo_cello"
    assert piece.chords[0] == ("E",) and piece.chords[-1] == ("E", "B7")


def test_invalid_settings_say_what_to_write() -> None:
    def problems(**settings: Any) -> str:
        return "; ".join(composer.settings_problems(**{"mood": "calm", **settings}))

    assert "unknown mood 'calmm'; did you mean 'calm'?" in problems(mood="calmm")
    assert "unknown instrument 'flut'; did you mean 'flute' or 'pan_flute'?" in problems(instruments={"melody": "flut"})
    assert "unknown role 'melodie'; did you mean 'melody'?" in problems(instruments={"melodie": "flute"})
    assert "drums does not fit; melody needs an instrument" in problems(instruments={"melody": "drums"})
    assert "piano does not fit; drums needs a drum kit" in problems(instruments={"drums": "piano"})
    assert "kick does not fit; drums needs a drum kit" in problems(instruments={"drums": "kick"})
    assert "has no drums by default; name an instrument" in problems(instruments={"drums": {"volume": -3}})
    assert "mood 'calm' is written for a major key; write 'E major' (or just 'E')" in problems(key="E minor")
    assert "must be a multiple of 4" in problems(bars=10)
    assert "tempo 300 must be 40 to 200" in problems(tempo=300)
    assert problems() == ""
    with pytest.raises(VidgenError, match="compose: unknown mood"):
        compose("happy")


#: Every instrument name composed music had before the Synthesizer played it.
OLD_INSTRUMENTS = """piano electric_piano harpsichord celesta glockenspiel music_box vibraphone marimba accordion guitar steel_guitar clean_guitar bass
electric_bass synth_bass violin viola cello contrabass tremolo_strings harp strings slow_strings choir trumpet trombone tuba
muted_trumpet horn brass alto_sax oboe bassoon clarinet piccolo flute recorder pan_flute ocarina warm_pad kalimba steel_drums""".split()
OLD_KITS = ["drums", "room_drums", "jazz_drums", "soft_drums", "orchestral_drums"]


def test_every_old_instrument_name_still_works() -> None:
    assert len(OLD_INSTRUMENTS) == 42 and {*OLD_INSTRUMENTS, *OLD_KITS} <= set(composer.INSTRUMENTS)
    for name in OLD_INSTRUMENTS:
        for role in ("melody", "chords", "pad", "bass"):
            assert composer.settings_problems("calm", instruments={role: name}) == []
        assert next(p for p in compose("calm", bars=4, instruments={"melody": name}).parts if p.name == "melody").notes
    kits = [composer.resolve_voices(MOODS["calm"], {"drums": name})[-1].instrument.name for name in OLD_KITS]
    assert kits == ["kit", "kit", "jazz_kit", "brush_kit", "orchestral_kit"]
    assert compose("calm", instruments={"melody": "piano", "bass": "cello"}) == compose("calm")   # an old name and today's: one piece


def test_instruments_are_the_synthesizers() -> None:
    from vidgen.studio.instruments import INSTRUMENTS

    for name, instrument in composer.INSTRUMENTS.items():
        assert INSTRUMENTS[instrument.name] is instrument and instrument.words
        low, high = composer.instrument_range(instrument)
        assert 0 <= low < high <= 127, name
    for names, when, settings in composer._PLAYING:   # a wrong name in the table would do nothing
        assert set(when.split()) <= {*composer.ROLES, *composer.CHORD_PATTERNS, *composer.BASS_PATTERNS, *composer.DRUM_PATTERNS, "staccato"}
        for name in names.split():
            assert set(settings) <= set(INSTRUMENTS[name].settings), name


@pytest.mark.slow
@pytest.mark.parametrize("name", [*OLD_INSTRUMENTS, *OLD_KITS])
def test_every_old_instrument_sounds_without_a_warning(name: str) -> None:
    from vidgen.sound_track import SoundTrack
    from vidgen.studio.instruments import find_instrument

    for role in ("drums",) if name in OLD_KITS else ("melody", "bass"):
        score = compose("playful", bars=4, instruments={role: name})
        part = next(p for p in score.parts if p.name == role)
        placed = synth._placed(score, part)[:6]
        track = SoundTrack(score.length_seconds)
        assert track.play_placed(find_instrument(part.instrument), placed, -28.0, settings=dict(part.settings)) == [] and track.samples.any()


# ----- determinism and the melody ------------------------------------------------------------------


@pytest.mark.slow
def test_the_same_settings_give_the_same_music() -> None:
    for name in MOODS:
        first, again = compose(name, seed=5), compose(name, seed=5)
        assert first == again and first.fingerprint() == again.fingerprint()
        assert compose(name, seed=6).fingerprint() != first.fingerprint()
    # another instrument changes that part's sound, not the notes of the others
    plain, other = compose("upbeat"), compose("upbeat", instruments={"melody": "flute"})
    assert [p.notes for p in plain.parts[1:]] == [p.notes for p in other.parts[1:]]


@pytest.mark.parametrize("name", list(MOODS))
def test_melody_stays_in_range_with_chord_tones_on_strong_beats(name: str) -> None:
    mood = MOODS[name]
    strong = (0.0, 2.0) if mood.meter == 4 else (0.0,)
    for seed in SEEDS:
        piece = compose_piece(name, seed=seed)
        low, high = composer.fit_range(*mood.melody_range, piece.voices[0].instrument)
        for bar, notes in enumerate(_melody_bars(piece)):
            assert notes, (name, seed, bar)
            for k, (onset, _, pitch) in enumerate(notes):
                assert low <= pitch <= high, (name, seed, bar, pitch)
                if k == 0 or onset in strong:
                    chord = piece.chord_at(bar * mood.meter + onset)
                    assert pitch % 12 in chord.pitch_classes, (name, seed, bar, onset, pitch, chord.name)
            leaps = [abs(b[2] - a[2]) for a, b in zip(notes, notes[1:])]
            assert max(leaps, default=0) <= 12, (name, seed, bar, notes)


@pytest.mark.parametrize("name", list(MOODS))
def test_no_long_repetition(name: str) -> None:
    for seed in SEEDS:
        bars = _melody_bars(compose_piece(name, seed=seed))
        assert all(a != b for a, b in zip(bars, bars[1:])), (name, seed)  # no bar played twice in a row
        phrases = [tuple(bars[k : k + 4]) for k in range(0, len(bars), 4)]
        assert all(a != b for a, b in zip(phrases, phrases[1:])), (name, seed)
        assert len(set(bars)) >= 0.6 * len(bars), (name, seed, len(set(bars)))


@pytest.mark.parametrize("name", list(MOODS))
def test_the_piece_ends_turning_back_to_its_start(name: str) -> None:
    piece = compose_piece(name, seed=2)
    tonic = piece.key.tonic
    assert piece.chord_at(0).root == tonic
    last_bar = (piece.bars - 1) * piece.mood.meter
    assert piece.chord_at(last_bar).root == tonic and piece.chord_at(last_bar + piece.mood.meter - 0.5).symbol == "V7"
    melody = _melody_bars(piece)
    assert melody[-1][0][2] % 12 == tonic and melody[7][0][2] % 12 == tonic  # answers end on the tonic
    assert piece.chord_at(3 * piece.mood.meter).root == (tonic + 7) % 12  # the first question on V
    assert piece.phrases[:4] == ("A question", "A answer", "B question", "A answer")


def test_form_of_any_length() -> None:
    assert composer.form(1) == [("A", "answer")]
    assert [letter for letter, _ in composer.form(8)] == list("AABAAACA")
    assert all(role == "answer" for _, role in (composer.form(n)[-1] for n in range(1, 12)))
    piece = compose_piece("tense", bars=4)
    assert piece.chords[-1][-1] == "A7" and piece.score.length_beats == 16


# ----- config ----------------------------------------------------------------------------------------


def _config(music_setting: Any) -> VideoConfig:
    scenes = [{"id": i, "type": "title", "params": {"title": "x"}, "duration": 2} for i in "ab"]
    return VideoConfig.model_validate({"title": "t", "music": music_setting, "scenes": scenes})


def test_compose_in_video_yaml() -> None:
    short = _config({"compose": "playful"}).music_cues[0]
    assert short.compose is not None and short.compose.mood == "playful" and short.source is None and short.label == "compose: playful"
    full = _config({"compose": {"mood": "tense", "key": "E", "seed": 4, "instruments": {"melody": {"instrument": "oboe", "pan": 0.2}, "pad": "none"}}}).music_cues[0]
    assert full.compose is not None and full.compose.instrument_settings() == {
        "melody": {"instrument": "oboe", "volume": None, "pan": 0.2, "reverb": None}, "pad": "none",
    }
    listed = _config([{"source": "calm", "to": "a"}, {"compose": {"mood": "calm"}, "from": "b"}]).music_cues
    assert [music.source_kind(c) for c in listed] == ["bed", "composed"]
    assert _config("calm").music_cues[0].source == "calm"  # beds unchanged


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ({"compose": {"mood": "calmm"}}, "did you mean 'calm'?"),
        ({"compose": {"mood": "calm", "instruments": {"melody": "zither"}}}, "unknown instrument 'zither'"),
        ({"compose": "calm", "source": "calm"}, "give either source (a bed or a file) or compose (a mood), not both"),
        ({"volume": -3}, "give source (a bed or a file) or compose (a mood)"),
        ({"compose": {"mood": "calm", "bars": 6}}, "multiple of 4"),
        ({"compose": {"mood": "calm", "temp": 90}}, "temp"),
    ],
)
def test_compose_problems(setting: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message.replace("(", r"\(").replace(")", r"\)").replace("?", r"\?")):
        _config(setting)


# ----- the music source -------------------------------------------------------------------------


def _project(tmp_path: Path, music_setting: Any) -> Project:
    root = tmp_path / "p"
    root.mkdir()
    scenes = [{"id": "a", "type": "title", "params": {"title": "x"}, "duration": 4.0}]
    (root / "video.yaml").write_text(yaml.safe_dump({"title": "t", "music": music_setting, "scenes": scenes}), encoding="utf-8")
    return Project.load(root)


@pytest.mark.slow
def test_validate_says_what_composed_music_plays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("VIDGEN_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(synth, "symusic_version", lambda: None)   # neither symusic nor a SoundFont is asked for
    summary = music.music_summary(_config([{"compose": {"mood": "sleepy"}, "to": "a"}, {"source": "calm", "from": "b"}]))
    assert summary[0] == {"source": "compose: sleepy", "kind": "composed", "plays": "composed", "fitted": True, "from": None, "to": "a", "scenes": {}}
    assert music.music_summary_line(summary[0]) == "compose: sleepy, composed for the video (start to a)"
    assert music.music_summary_line(summary[1]) == "calm (b to end)"
    looped = music.music_summary(_config({"compose": {"mood": "sleepy", "bars": 8}}))[0]
    assert music.music_summary_line(looped) == "compose: sleepy, looped"

    project = _project(tmp_path, {"compose": "playful"})
    assert main(["validate", str(project.root)]) == 0
    captured = capsys.readouterr()
    assert "music:     compose: playful, composed for the video\n" in captured.out
    assert "symusic" not in captured.err and "SoundFont" not in captured.err


def test_composed_start_wraps_and_plays_once_without_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_render(score: Score, cache_dir: Path | None = None) -> np.ndarray:
        n = round((score.length_seconds + synth.TAIL_SECONDS) * RATE)
        return np.repeat(np.linspace(0.0, 0.5, n, dtype=np.float32)[:, None], 2, axis=1)

    monkeypatch.setattr(synth, "render_score", fake_render)
    project = _project(tmp_path, {"compose": {"mood": "upbeat", "bars": 4, "tempo": 120}, "start": 10.0, "loop": False})
    cue = project.config.music_cues[0]
    source = music.Source(cue, project.root)
    rendered = fake_render(composer.compose("upbeat", bars=4, tempo=120))
    assert not source.loop and source.ends_at == len(rendered) - 2 * RATE  # 10 s into an 8 s piece: 2 s in
    assert np.array_equal(source.read(0, 5), rendered[2 * RATE : 2 * RATE + 5])


# ----- list-music and music preview ---------------------------------------------------------------


def test_list_music_describes_moods_and_instruments(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(music, "music_entries", lambda root, previews, analyse=True: [])  # the beds (tested in test_music.py) take ~10 s
    assert main(["list-music", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [m["name"] for m in doc["moods"]] == list(MOODS) and doc["symusic"]
    calm = doc["moods"][0]
    assert calm["family"] == "explainer" and calm["instruments"]["melody"] == "grand_piano"
    assert "D major" in calm["description"] and "Melody: grand_piano, A4 to D6" in calm["description"]
    assert {i["name"] for i in doc["instruments"]} == set(composer.INSTRUMENTS) - set(composer.OLD_NAMES)
    assert main(["list-music"]) == 0
    text = capsys.readouterr().out
    assert "composed music (music: {compose: {mood: NAME" in text and "triumphant  cartoon  Bb major, 112 BPM" in text
    assert "    flute (C4-C7): " in text and "    kit (drum kit): " in text and "    drums (" not in text


def test_music_preview_needs_a_mood(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["music", "preview"]) == 1
    assert "give --mood NAME (moods: calm, focused" in capsys.readouterr().err


@pytest.mark.skipif(not HAS_SYMUSIC, reason=f"writing a .mid needs symusic {synth.SYMUSIC_VERSION}")
def test_music_preview_writes_wav_and_mid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[Score] = []

    def fake_render(score: Score, cache_dir: Path | None = None) -> np.ndarray:
        calls.append(score)
        t = np.arange(round((score.length_seconds + synth.TAIL_SECONDS) * RATE)) / RATE
        return np.repeat((0.05 * np.sin(2 * np.pi * 220 * t))[:, None], 2, axis=1)

    monkeypatch.setattr(synth, "render_score", fake_render)
    project = _project(tmp_path, {"compose": {"mood": "tense", "seed": 9, "instruments": {"melody": "oboe"}}})
    out = tmp_path / "out"
    assert main(["music", "preview", str(project.root), "--bars", "8", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert calls == [compose("tense", seed=9, bars=8, instruments={"melody": "oboe"})]
    assert (out / "tense-seed9.wav").is_file() and (out / "tense-seed9.mid").stat().st_size > 100
    assert "mood: tense (cartoon), seed 9: D minor, 104 BPM, 4/4, 8 bars" in text and "melody oboe" in text
    assert "bars   1-4   A question" in text
    assert main(["music", "preview", str(project.root), "--mood", "calm", "--out", str(out)]) == 0  # another mood: its defaults
    assert calls[-1] == compose("calm") and (out / "calm-seed1.mid").is_file()
    capsys.readouterr()
    assert main(["music", "preview", "--mood", "sleepy", "--bars", "4", "--out", str(out), "--json"]) == 0  # MCP music_preview
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["command"] == "music" and doc["wav"] == str(out / "sleepy-seed1.wav") and doc["midi"].endswith(".mid")
    without = tmp_path / "without"
    monkeypatch.setattr(synth, "symusic_version", lambda: None)   # no .mid then, and the sound all the same
    assert main(["music", "preview", "--mood", "sleepy", "--bars", "4", "--out", str(without)]) == 0
    assert [p.name for p in without.iterdir()] == ["sleepy-seed1.wav"] and "no .mid file: symusic is not installed" in capsys.readouterr().out
    assert doc["meter"] == "3/4" and doc["bars"] == 4 and doc["phrases"][0]["chords"][0] == ["F"]
    assert {p["role"] for p in doc["parts"]} >= {"melody", "bass"} and doc["loudness"] is not None
