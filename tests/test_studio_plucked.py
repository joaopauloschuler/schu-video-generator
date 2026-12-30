"""Plucked strings (:mod:`vidgen.studio.plucked`), a string's table (:mod:`vidgen.studio.partials`) and strummed chords."""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from vidgen.errors import VidgenError
from vidgen.sfx import RATE, loudness
from vidgen.sound_track import SoundTrack
from vidgen.studio import parse_music_score, render_music_score
from vidgen.studio.additive import seeded
from vidgen.studio.instruments import INSTRUMENTS, find_instrument
from vidgen.studio.partials import NoteTable, table_note
from vidgen.studio.plucked import PLUCKED_KINDS
from vidgen.studio.render import PlacedNote, render_placed_notes
from vidgen.studio.theory import note_number


def play(name: str, pitch: int, seconds: float = 0.5, db: float = 0.0, **settings: float) -> np.ndarray:
    return render_placed_notes(INSTRUMENTS[name], [PlacedNote(0, int(seconds * RATE), pitch, db)], settings)[1][:, 0]


def hertz(pitch: float) -> float:
    return 440 * 2 ** ((pitch - 69) / 12)


def share(sound: np.ndarray, low: float) -> float:
    """The share of the power of ``sound`` above a frequency."""
    power = np.abs(np.fft.rfft(sound)) ** 2
    return float(power[np.fft.rfftfreq(len(sound), 1 / RATE) >= low].sum() / power.sum())


def fall(sound: np.ndarray, db: float = 20.0) -> float:
    """Seconds from the loudest 20 ms until the level stays ``db`` lower."""
    power = np.array([np.mean(sound[k : k + 960] ** 2) for k in range(0, len(sound) - 960, 240)])
    loud = np.flatnonzero(power > power.max() * 10 ** (-db / 10))
    return float(loud[-1] - np.argmax(power)) * 240 / RATE


def test_a_string_has_every_harmonic_sharp_by_its_stiffness_and_dies_in_two_stages() -> None:
    table = NoteTable((60,), ((1, ((0, 4.0),)), (4, ((-12, 1.0),))), stiffness=(0.001,), after=((-20, 3.0),))
    partials, *_ = table.at(60)
    count = len(partials) // 2
    assert count == int(16000 / hertz(60))
    assert partials[1] == (pytest.approx(2 * math.sqrt(1.004 / 1.001)), pytest.approx(-6), pytest.approx(2.0))  # half-way in octaves
    assert partials[9][1:] == (pytest.approx(-12), pytest.approx(1.0))  # held beyond the last row
    assert partials[count] == (partials[0][0], pytest.approx(-20), pytest.approx(12.0))
    cut = table_note(hertz(60), partials, [], 0.001, 0.0, seeded("t"), longest=1.0)
    assert len(cut) == RATE and np.array_equal(cut, table_note(hertz(60), partials, [], 0.001, 0.0, seeded("t"))[:RATE])


@pytest.mark.parametrize("name", PLUCKED_KINDS)
def test_every_kind_is_in_tune_even_over_its_range_and_starts_and_stops_without_a_click(name: str) -> None:
    low, high = (note_number(n) for n in INSTRUMENTS[name].range)
    levels = []
    for pitch in np.linspace(low, high, 5).astype(int):
        x = play(name, int(pitch), 0.5, ring=0.5)  # one second: damped where the string is cut
        stopped = play(name, int(pitch), 0.2, ring=0.05)
        for sound in (x, stopped):
            peak = float(np.abs(sound).max())
            assert abs(sound[0]) < 0.01 * peak and np.abs(sound[-24:]).max() < 0.001 * peak < peak < 1.0
        assert len(stopped) <= 0.25 * RATE and share(x, 17000) < 1e-5
        spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 19))
        a, b = (int(hertz(pitch + d) * (1 << 19) / RATE) for d in (-0.5, 0.5))
        assert abs(1200 * math.log2((a + int(np.argmax(spectrum[a : b + 1]))) * RATE / (1 << 19) / hertz(pitch))) < 4
        levels.append(loudness(np.stack([x, x], axis=1)))
    assert max(levels) - min(levels) < 1.5


def test_loud_notes_are_brighter_but_not_on_the_harpsichord() -> None:
    for name in PLUCKED_KINDS:
        soft, loud = (share(play(name, 57, db=db), 3 * hertz(57)) for db in (-10, 7))
        brighter = loud / (1 - loud) / (soft / (1 - soft))
        assert brighter == pytest.approx(1) if name == "harpsichord" else brighter > 1.3
        assert share(play(name, 57, brightness=0.9), 1000) > 2 * share(play(name, 57, brightness=0.1), 1000)


def test_low_strings_ring_longer_and_the_palm_stops_them() -> None:
    long, middle, short = (fall(play("harp", pitch)) for pitch in (43, 67, 91))
    assert long > 1.5 * middle > 1.5 * 1.5 * short
    muted = play("steel_guitar", 52, damp=1)
    assert fall(muted) < 0.3 < fall(play("steel_guitar", 52)) and loudness(muted[:, None].repeat(2, 1)) < loudness(play("steel_guitar", 52)[:, None].repeat(2, 1)) - 4
    assert fall(play("nylon_guitar", 64, decay=0.3)) < 0.6 * fall(play("nylon_guitar", 64))


def test_a_repeated_note_is_never_twice_the_same_but_equally_loud() -> None:
    gap = RATE // 2
    _, x = render_placed_notes(INSTRUMENTS["nylon_guitar"], [PlacedNote(k * gap, gap // 4, 60) for k in range(5)], {"ring": 0.1})
    x = np.pad(x, ((0, 5 * gap - len(x)), (0, 0)))
    notes = [x[k * gap : k * gap + gap // 2, 0] for k in range(5)]
    assert not any(np.allclose(a, b, atol=1e-4) for a, b in zip(notes, notes[1:]))
    levels = [loudness(np.stack([n, n], axis=1)) for n in notes]
    assert max(levels) - min(levels) < 1.6


def _score(steps: str, **settings: object) -> np.ndarray:
    return render_music_score(parse_music_score(
        {"key": "C", "tempo": 120, "bars": 1, "progression": "I", "tracks": {"t": {"instrument": "steel_guitar", "steps": steps, "settings": settings}}}))


def test_a_strummed_chord_is_its_notes_one_after_the_other() -> None:
    chord = (40, 47, 52)
    for strum, order in ((0.05, chord), (-0.05, chord[::-1])):
        _, strummed = render_placed_notes(INSTRUMENTS["steel_guitar"], [PlacedNote(0, RATE, p) for p in chord], {"strum": strum}, name="g")
        _, written = render_placed_notes(INSTRUMENTS["steel_guitar"], [PlacedNote(round(0.05 * k * RATE), RATE, p) for k, p in enumerate(order)], name="g")
        assert np.allclose(strummed, written)
    together, down = _score("E2+B2+E3 . . . . . . ."), _score("[strum=0.1] E2+B2+E3 . . . . . . .")
    begun = [sound[RATE // 100 : RATE // 12, 0] for sound in (together, down)]
    middle_string, all_later = (share(x, 110) - share(x, 140) for x in begun)
    assert middle_string > 3 * all_later  # only the lowest string has begun
    assert np.array_equal(_score("E2 . B2 . . . . ."), _score("E2 . B2 . . . . .", strum=0.05))


def test_the_plucked_orchestra_is_short_and_wide_with_both_sides_as_loud() -> None:
    for pitch in (40, 60, 80):
        _, x = render_placed_notes(INSTRUMENTS["pizzicato_strings"], [PlacedNote(0, RATE // 2, pitch)])
        left, right = (x**2).sum(axis=0)
        assert left == pytest.approx(right) and 0.5 < np.corrcoef(x.T)[0, 1] < 0.9
        assert fall(x.sum(axis=1)) < {40: 0.7, 60: 0.4, 80: 0.3}[pitch] and share(x.sum(axis=1), 6 * hertz(pitch)) < 0.02


def test_the_same_bytes_in_every_process() -> None:
    code = ("import hashlib; from vidgen.studio.instruments import INSTRUMENTS as I; from vidgen.studio.render import *; "
            "print(hashlib.sha256(render_placed_notes(I['harp'], [PlacedNote(0, 9000, 72), PlacedNote(9000, 9000, 72)])[1].tobytes()).hexdigest())")
    first, second = (subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout for _ in range(2))
    assert first == second != ""


def test_scripts_and_names() -> None:
    track = SoundTrack(2)
    track.play("nylon_guitar", [(0.1, 1, p) for p in ("C3", "G3", "E4")], db=-22, settings={"strum": 0.03})
    assert np.abs(track.samples).max() > 0.01
    for number, name in ((6, "harpsichord"), (24, "nylon_guitar"), (25, "steel_guitar"), (27, "clean_guitar"), (45, "pizzicato_strings"), (46, "harp")):
        with pytest.raises(VidgenError, match=f"{number} is '{name}'"):
            find_instrument(number)
    with pytest.raises(VidgenError, match="did you mean 'nylon_guitar', 'steel_guitar' or 'clean_guitar'"):
        find_instrument("guitar")
