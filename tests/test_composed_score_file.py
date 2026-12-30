"""A composed piece written as a score file reads back as the same notes, instruments and settings."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from vidgen import synth
from vidgen.cli import main
from vidgen.composed_score_file import score_file_text
from vidgen.composer import MOODS, Piece, compose_piece
from vidgen.loudness import integrated_loudness
from vidgen.score import Part
from vidgen.sfx import RATE
from vidgen.studio import render as studio_render
from vidgen.studio.events import score_events
from vidgen.studio.kit import hit_name
from vidgen.studio.render import TrackStem, render_track_stem
from vidgen.studio.score_file import MusicScore, load_music_score, parse_music_score
from vidgen.yamlload import load_yaml

#: Keys and seeds each mood is tried with besides its own: sharps, many flats, a Cb.
OTHERS = {"major": (("E", 2), ("Gb", 3), ("Ab", 7)), "minor": (("F#", 2), ("Eb", 3), ("C", 7))}


@pytest.fixture
def quick_stems(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every track as a short tone, so that no instrument is played to set the volumes."""
    tone = np.repeat(0.1 * np.sin(2 * np.pi * 440 * np.arange(RATE) / RATE)[:, None], 2, axis=1)
    monkeypatch.setattr(studio_render, "render_track_stem", lambda score, name, fast_fft=False: TrackStem(name, tone, 0, {}))


def _tracks(score: MusicScore, part: Part) -> list[str]:
    extra = {"hats", "shaker"} if part.drums else set()
    return [t.name for t in score.tracks if t.name in {part.name, *extra}]


def _assert_same_notes(piece: Piece, text: str) -> MusicScore:
    score = parse_music_score(load_yaml(text))
    assert (score.key.name, score.tempo, score.bars, score.loop) == (piece.key.name, piece.tempo, piece.bars, True)
    events, tracks = score_events(score), {t.name: t for t in score.tracks}
    quarter = score.beat / RATE / 4
    for part in piece.score.parts:
        names = _tracks(score, part)
        written = Counter((round(e.time / quarter), pitch) for name in names for e in events[name] for pitch in e.hits or e.pitches)
        assert written == Counter((round(4 * n.start), hit_name(n.pitch) if part.drums else n.pitch) for n in part.notes), part.name
        starts = sorted({round(4 * n.start) for n in part.notes})
        room = {a: b - a for a, b in zip(starts, starts[1:])}   # a chord struck again ends there
        lengths = {at: min(4 * n.length, room.get(at, 99)) for n in part.notes for at in [round(4 * n.start)]}
        for name in names:
            settings = tracks[name].parts[score.sections[0].name].settings
            assert tracks[name].instrument.name == part.instrument
            assert all(settings[k] == v or k in ("ring", "vowel") for k, v in part.settings)
            ringing = settings.get("ring", 0) > 1   # an arpeggio: its notes sound on over the next ones instead
            assert part.drums or ringing or [
                e for e in events[name] for wanted in [lengths[round(e.time / quarter)]] if abs(e.duration / quarter - wanted) > max(0.7, 0.13 * wanted)
            ] == []
    return score


@pytest.mark.parametrize("mood", MOODS)
def test_reads_back_as_the_same_notes(mood: str, quick_stems: None) -> None:
    for key, seed in ((None, 1), *OTHERS["minor" if MOODS[mood].minor else "major"]):
        piece = compose_piece(mood, key=key, seed=seed)
        text = score_file_text(piece)
        _assert_same_notes(piece, text)
        assert "##" not in text and len(text.splitlines()) < 150


def test_other_settings(quick_stems: None) -> None:
    piece = compose_piece("upbeat", tempo=97.5, bars=36, instruments={"melody": "oboe", "chords": "organ", "pad": "none", "drums": "jazz_kit"})
    score = _assert_same_notes(piece, score_file_text(piece))
    assert [t.name for t in score.tracks] == ["melody", "chords", "bass", "drums", "hats"] and len(score.sections) == 9


def test_is_written_to_be_read(quick_stems: None) -> None:
    text = score_file_text(compose_piece("sleepy"))
    assert '{name: a1_answer, bars: 4, progression: "I iii IV:2 V7:1 I"}' in text
    assert 'steps: "F5 - - G5 Bb5 - | A5 - - - - - | Bb5 - - A5 C6 - | Bb5 - - - - -"' in text   # the tune by name
    assert 'steps: "[mp] 1+3+5 - - | 5,+1+3 - - | 3,+5,+1 - - | 3+5+7+1\' - -"' in text           # the chords by degree
    assert "  # The bass: roots on beats 1 and 3 (beat 1 in 3/4).\n  bass:\n    instrument: upright_bass\n" in text
    assert "strum: 0.008" in score_file_text(compose_piece("upbeat"))


def _loudness(sound: np.ndarray) -> float:
    return integrated_loudness(np.asarray(sound, dtype=float))


@pytest.mark.slow
def test_parts_are_as_loud_as_in_the_piece() -> None:
    from vidgen.sound_track import SoundTrack
    from vidgen.studio.instruments import find_instrument

    piece = compose_piece("curious", bars=4)
    score = parse_music_score(load_yaml(score_file_text(piece)))
    differences = []
    for part in piece.score.parts:
        track = SoundTrack(piece.seconds + synth.TAIL_SECONDS)
        reverb = {"mix": part.reverb, **synth._ROOM}
        track.play_placed(find_instrument(part.instrument), synth._placed(piece.score, part), -28 + part.volume, part.pan, reverb, dict(part.settings))
        written = np.sum([render_track_stem(score, name).data for name in _tracks(score, part)], axis=0)
        differences.append(_loudness(written) - _loudness(track.samples))
    assert max(differences) - min(differences) < 1.0, differences


def test_music_preview_writes_it(quick_stems: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def silent(score: Any, cache_dir: Path | None = None) -> np.ndarray:
        return np.full((RATE, 2), 0.01, dtype=np.float32)

    monkeypatch.setattr(synth, "render_score", silent)
    monkeypatch.chdir(tmp_path)
    command = ["music", "preview", "--mood", "playful", "--key", "D", "--bars", "4", "--score", "music/mine.yaml"]
    assert main(command) == 0
    printed = capsys.readouterr().out
    assert "vidgen music check music/mine.yaml --compare music/mine_v1.yaml" in printed
    assert load_music_score(tmp_path / "music" / "mine.yaml").key.name == "D major"
    assert main(command) == 1 and "mine.yaml exists" in capsys.readouterr().err
    assert main([*command, "--force", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["score"] == str(tmp_path / "music" / "mine.yaml")
    assert main([*command[:-1], "music.yaml/mine.yaml"]) == 0   # a folder may be named like a file
    assert main([*command[:-1], "music.yaml", "--force"]) == 1 and "is a folder" in capsys.readouterr().err
    assert main([*command[:-1], "music/mine.yaml/x.yaml"]) == 1 and "is a file, not a folder" in capsys.readouterr().err
    assert main([*command[:-1], "mine.wav"]) == 1 and "must be a .yaml file" in capsys.readouterr().err
