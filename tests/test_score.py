"""Composed music: the Score, its MIDI export, how the Synthesizer plays its parts, a composed score as a music source."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from vidgen import loudness, mix, music, synth
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.score import Note, Part, Score, Section, midi_pan, midi_volume, write_midi
from vidgen.sfx import RATE, write_wav
from vidgen.sound_track import SoundTrack

HAS_SYMUSIC = synth.symusic_version() == synth.SYMUSIC_VERSION
needs_symusic = pytest.mark.skipif(not HAS_SYMUSIC, reason=f"symusic {synth.SYMUSIC_VERSION} is not installed")


def _score(**extra: Any) -> Score:
    melody = Part("melody", [Note(0, 1, 72), Note(1, 1, 76, 100), Note(2, 2, 79)], instrument="flute", pan=0.3)
    drums = Part("drums", [Note(b, 0.5, 36 if b % 2 == 0 else 38) for b in range(4)], instrument="brush_kit", reverb=0.0)
    return Score(**{"tempo": 120, "parts": [melody, drums], **extra})


# ----- score maths ---------------------------------------------------------------------------------


def test_length_rounds_up_to_whole_bars() -> None:
    score = _score()
    assert score.bar_beats == 4 and score.length_beats == 4 and score.length_seconds == pytest.approx(2.0)
    longer = _score(parts=[Part("p", [Note(3.5, 1.0, 60)])])
    assert longer.length_beats == 8  # ends at 4.5 beats: two bars
    waltz = _score(time_signature=(3, 4), parts=[Part("p", [Note(0, 3, 60)])])
    assert waltz.bar_beats == 3 and waltz.length_beats == 3
    assert _score(time_signature=(6, 8)).bar_beats == 3  # beats are quarter notes
    assert _score(length=10).length_beats == 10
    assert Score(tempo=90, parts=[]).length_beats == 4  # at least one bar


def test_tempo_changes_at_sections() -> None:
    score = _score(tempo=60, sections=[Section("b", 8, tempo=120), Section("a", 0), Section("c", 4)])
    assert [s.name for s in score.sections] == ["a", "c", "b"]
    assert score.tempo_changes() == [(0.0, 60.0), (8.0, 120.0)]
    assert score.seconds_at(0) == 0 and score.seconds_at(4) == pytest.approx(4.0)
    assert score.seconds_at(8) == pytest.approx(8.0) and score.seconds_at(12) == pytest.approx(10.0)
    assert _score(tempo=60, sections=[Section("a", 0, tempo=100)]).tempo_changes() == [(0.0, 100.0)]


@pytest.mark.parametrize(
    ("key", "signature", "tonic"),
    [("C major", (0, False), 0), ("A minor", (0, True), 9), ("F# minor", (3, True), 6), ("Bb major", (-2, False), 10), ("Cb major", (-7, False), 11), ("C# major", (7, False), 1)],
)
def test_key_signatures(key: str, signature: tuple[int, bool], tonic: int) -> None:
    score = _score(key=key)
    assert score.key_signature() == signature and score.tonic == tonic


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: Note(-1, 1, 60), "note start -1"),
        (lambda: Note(0, 0, 60), "note length 0"),
        (lambda: Note(0, 1, 128), "note pitch 128"),
        (lambda: Note(0, 1, 60, 0), "note velocity 0"),
        (lambda: Part("p", [], pan=2), "pan 2"),
        (lambda: Part("p", [], reverb=1.5), "reverb 1.5"),
        (lambda: _score(tempo=10), "tempo 10"),
        (lambda: _score(time_signature=(4, 3)), "time signature 4/3"),
        (lambda: _score(key="H major"), "key 'H major' must be"),
        (lambda: _score(key="D# major"), "no standard key signature"),
        (lambda: Score(tempo=100, parts=[Part("a", []), Part("a", [])]), "part names must differ"),
    ],
)
def test_score_errors(make: Any, message: str) -> None:
    with pytest.raises(VidgenError, match="^score: ") as info:
        make()
    assert message in str(info.value)


def test_fingerprint_follows_the_content() -> None:
    assert _score().fingerprint() == _score().fingerprint()
    assert _score().fingerprint() != _score(tempo=121).fingerprint()
    assert _score().fingerprint() != _score(key="G major").fingerprint()
    piano, softer = Part("p", []), Part("p", [], settings=(("ring", 0.5),))
    assert len({_score(parts=[p]).fingerprint() for p in (piano, softer, Part("p", [], "harp"))}) == 3


def test_every_instrument_has_a_program_for_midi_files() -> None:
    from vidgen.studio.instruments import INSTRUMENTS, midi_program

    programs = {name: midi_program(name) for name in INSTRUMENTS}
    assert all(0 <= p <= 127 for p in programs.values())
    assert [programs[n] for n in ("grand_piano", "electric_piano", "clean_guitar", "slow_strings", "alto_sax", "muted_trumpet")] == [0, 4, 27, 49, 65, 59]
    assert [programs[n] for n in ("kit", "jazz_kit", "brush_kit", "orchestral_kit")] == [0, 32, 40, 48]


def test_midi_controller_values() -> None:
    assert midi_volume(0) == 127 and midi_volume(6) == 127 and midi_volume(-12) == 64 and midi_volume(-60) == 4
    assert (midi_pan(-1), midi_pan(0), midi_pan(1)) == (0, 64, 127)


@needs_symusic
def test_midi_export(tmp_path: Path) -> None:
    import symusic

    score = _score(key="E minor", time_signature=(3, 4), sections=[Section("intro", 0), Section("theme", 3, tempo=90)])
    path = write_midi(score, tmp_path / "out" / "piece.mid")
    back = symusic.Score(str(path))
    assert back.tpq == 480
    assert [(t.time, round(t.qpm)) for t in back.tempos] == [(0, 120), (1440, 90)]
    assert [(t.numerator, t.denominator) for t in back.time_signatures] == [(3, 4)]
    assert [(k.key, k.tonality) for k in back.key_signatures] == [(1, 1)]
    assert [(m.time, m.text) for m in back.markers] == [(0, "intro"), (1440, "theme")]
    melody, drums = back.tracks
    assert (melody.name, melody.program, melody.is_drum) == ("melody", 73, False)
    assert [(n.time, n.duration, n.pitch, n.velocity) for n in melody.notes] == [(0, 480, 72, 90), (480, 480, 76, 100), (960, 960, 79, 90)]
    assert (drums.program, drums.is_drum, len(drums.notes)) == (40, True, 4)
    assert {(c.number, c.value) for c in melody.controls} == {(7, 127), (10, 83), (91, 25)}


def test_missing_extra_is_a_clear_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(synth, "symusic_version", lambda: None)
    with pytest.raises(VidgenError, match="needs symusic: this installation"):
        write_midi(_score(), tmp_path / "x.mid")


# ----- the parts through the Synthesizer ---------------------------------------------------------------


def _tone(seconds: float, freq: float, level: float = 0.5) -> np.ndarray:
    t = np.arange(round(seconds * RATE)) / RATE
    return np.repeat((level * np.sin(2 * np.pi * freq * t))[:, None], 2, axis=1)


def _stems(monkeypatch: pytest.MonkeyPatch, score: Score) -> tuple[np.ndarray, list[np.ndarray]]:
    """The render of ``score`` and what each part added to it."""
    stems: list[np.ndarray] = []
    play = SoundTrack.play_placed

    def spy(self: SoundTrack, *args: Any, **kwargs: Any) -> list[str]:
        before = self.samples.copy()
        warnings = play(self, *args, **kwargs)
        stems.append(self.samples - before)
        return warnings

    monkeypatch.setattr(SoundTrack, "play_placed", spy)
    return synth.render_score(score), stems


def _short() -> Score:
    """Two seconds of a loud high part on the left, a soft low one and drums."""
    return Score(
        tempo=120,
        parts=[
            Part("melody", [Note(b, 1, p, 120) for b, p in enumerate((72, 76, 79, 84))], "music_box", pan=-0.5, reverb=0.0),
            Part("bass", [Note(b, 1, 43, 30) for b in range(4)], "electric_bass", volume=-6),
            Part("rest", [], "strings"),
            Part("drums", [Note(b, 0.5, 36 if b % 2 == 0 else 38, 110) for b in range(4)], "kit", volume=-9, reverb=0.1),
        ],
    )


@pytest.mark.slow
def test_parts_have_the_level_and_side_the_score_asks_for(monkeypatch: pytest.MonkeyPatch) -> None:
    audio, stems = _stems(monkeypatch, _short())
    assert audio.shape == (round((2.0 + synth.TAIL_SECONDS) * RATE), 2) and audio.dtype == np.float32 and not audio.flags.writeable
    assert loudness.integrated_loudness(audio) == pytest.approx(music.MUSIC_LEVEL, abs=0.1)
    levels = [loudness.integrated_loudness(stem) for stem in stems]   # whatever the instrument and the notes' velocity
    assert [level - levels[0] for level in levels] == pytest.approx([0, -6, -9], abs=0.5)
    left, right = np.abs(stems[0]).max(axis=0)
    assert left > 1.5 * right > 0   # to the left, and in both ears
    assert 20 * math.log10(float(loudness.peak_envelope(audio.astype(np.float64)).max())) < -6
    assert not audio[-1].any()   # the tail has faded away


@pytest.mark.slow
def test_renders_are_kept_and_the_same_in_every_process(tmp_path: Path) -> None:
    first = synth.render_score(_short(), tmp_path)
    (cached,) = tmp_path.iterdir()
    assert cached.name == f"score-{synth.render_key(_short())}.npy"
    assert np.array_equal(synth.render_score(_short(), tmp_path), first)
    code = """
import sys
sys.modules["symusic"] = None                        # importing it is an error: making sound does not need it
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from test_score import _short
from vidgen import synth
synth.render_score(_short(), Path(sys.argv[2]))
"""
    other = tmp_path / "other"
    subprocess.run([sys.executable, "-c", code, str(Path(__file__).parent), str(other)], check=True, env={**os.environ, "PYTHONHASHSEED": "7"})
    assert (other / cached.name).read_bytes() == cached.read_bytes()


def test_a_score_nobody_would_hear_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(VidgenError, match="score: it has no notes"):
        synth.render_score(Score(tempo=120, parts=[Part("a", [])]))
    monkeypatch.setattr(SoundTrack, "play_placed", lambda self, *args, **kwargs: [])
    with pytest.raises(VidgenError, match="score: the rendered music is silent"):
        synth.render_score(_score())


def test_parts_turned_down_together_play_as_loud(monkeypatch: pytest.MonkeyPatch) -> None:
    levels: list[float] = []

    def play(self: SoundTrack, instrument: Any, placed: Any, db: float, *args: Any) -> list[str]:
        levels.append(db)
        self.samples[:RATE] = 0.1 * _tone(1.0, 440.0)
        return []

    monkeypatch.setattr(SoundTrack, "play_placed", play)
    synth.render_score(Score(tempo=120, parts=[Part(name, [Note(0, 1, 60)], volume=db) for name, db in (("a", -60), ("b", -54))]))
    assert levels == [-34.0, -28.0]   # a volume is a part's place among the others: none sinks below what can be measured


def test_render_key_follows_the_score_and_the_renderer(monkeypatch: pytest.MonkeyPatch) -> None:
    key = synth.render_key(_score())
    assert key == synth.render_key(_score()) != synth.render_key(_score(tempo=100))
    monkeypatch.setattr(synth, "RENDERER_VERSION", synth.RENDERER_VERSION + 1)
    assert key != synth.render_key(_score())


# ----- the score as a music source ---------------------------------------------------------------


@pytest.mark.slow
def test_composed_music_plays_as_a_music_cue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import composer

    calls: list[tuple[Score, Path | None]] = []

    def fake_render(score: Score, cache_dir: Path | None = None) -> np.ndarray:
        calls.append((score, cache_dir))
        audio = _tone(score.length_seconds + synth.TAIL_SECONDS, 262.0, 0.1)
        return (audio * 10 ** ((music.MUSIC_LEVEL - loudness.integrated_loudness(audio)) / 20)).astype(np.float32)

    monkeypatch.setattr(synth, "render_score", fake_render)
    root = tmp_path / "p"
    scenes = [{"id": f"s{i}", "type": "title", "params": {"title": "x"}, "duration": 6.0} for i in range(2)]
    compose = {"mood": "upbeat", "bars": 4, "tempo": 120}  # 8 s + 3 s tail
    video = {"title": "t", "music": {"compose": compose, "fade_in": 0.5, "volume": -3}, "scenes": scenes}
    root.mkdir(exist_ok=True)
    (root / "video.yaml").write_text(yaml.safe_dump(video), encoding="utf-8")
    project = Project.load(root)
    cue = project.config.music_cues[0]
    assert music.source_kind(cue) == "composed" and music.config_problems(project.config, root) == []
    timings = {"scenes": [{"id": f"s{i}", "start": 6.0 * i, "duration": 6.0, "beats": []} for i in range(2)]}
    wavs = []
    for i in range(2):
        wavs.append(root / "padded" / f"s{i}.wav")
        write_wav(wavs[-1], np.zeros((6 * RATE, 2)))
    report = mix.mix_audio(project, timings, wavs, None, tmp_path / "mix.wav")
    assert calls == [(composer.compose("upbeat", bars=4, tempo=120), project.build_dir / "music")]
    assert report.music == [{"source": "compose: upbeat", "kind": "composed", "from": "s0", "to": "s1", "start": 0.0, "end": 12.0, "volume": -3.0, "duck": 12.0}]
    assert report.mixed and report.normalized
    # looped: the 8 s piece repeats with its 3 s tail added onto its start (no cross-fade)
    source = mix.plan_music(project, timings, 12 * RATE)[0].source
    rendered = fake_render(calls[0][0])
    piece = 8 * RATE
    assert source.loop and source.length == piece and np.array_equal(source.head, rendered[:piece])
    assert np.allclose(source.read(piece, piece + 10), rendered[:10] + rendered[piece : piece + 10])
    assert np.array_equal(source.read(piece + 3 * RATE, piece + 3 * RATE + 10), rendered[3 * RATE : 3 * RATE + 10])
