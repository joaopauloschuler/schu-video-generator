"""The grand and the electric piano (:mod:`vidgen.studio.piano`)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from test_studio_plucked import fall, hertz, play, share
from vidgen.errors import VidgenError
from vidgen.sfx import RATE, loudness
from vidgen.studio.instruments import INSTRUMENTS, find_instrument
from vidgen.studio.render import PlacedNote, render_placed_notes
from vidgen.studio.theory import note_number

NAMES = ("grand_piano", "electric_piano")


@pytest.mark.parametrize("name", NAMES)
def test_it_is_in_tune_and_even_over_its_range_without_clicks(name: str) -> None:
    low, high = (note_number(n) for n in INSTRUMENTS[name].range)
    levels = []
    for pitch in np.linspace(low, high, 6).astype(int):
        x = play(name, int(pitch))
        peak = float(np.abs(x).max())
        assert abs(x[0]) < 0.01 * peak and np.abs(x[-24:]).max() < 0.001 * peak < peak < 1.0
        assert share(x, 17000) < 1e-5
        start = x[: int(0.4 * RATE)]
        spectrum = np.abs(np.fft.rfft(start, 1 << 19))
        a, b = (int(hertz(pitch + d) * (1 << 19) / RATE) for d in (-0.4, 0.4))
        if pitch > 30:  # below, the harmonics are the pitch
            assert abs(1200 * math.log2((a + int(np.argmax(spectrum[a : b + 1]))) * RATE / (1 << 19) / hertz(pitch))) < 6
        thinner = 0.25 * max(pitch - 84, 0) if name == "grand_piano" else 0  # as a grand's highest strings are
        levels.append(loudness(np.stack([x, x], axis=1)) + thinner)
    assert max(levels) - min(levels) < 1.5


def test_a_damper_stops_a_note_when_its_key_is_let_go_but_not_the_highest_and_not_with_the_pedal() -> None:
    for name, damper in (("grand_piano", 0.25), ("electric_piano", 0.12)):
        assert len(play(name, 48, 0.2)) <= (0.2 + damper) * RATE + 1
        released = play(name, 48, 0.4)
        before, after = (np.sqrt(np.mean(released[int(a * RATE) : int(b * RATE)] ** 2)) for a, b in ((0.3, 0.38), (0.4 + 0.6 * damper, 0.4 + 0.9 * damper)))
        assert after < 0.25 * before
        assert len(play(name, 48, 0.2, ring=2)) > 2 * RATE
        tight = play(name, 48, 0.4, ring=0.05)  # not before the key is let go
        assert np.allclose(tight[: int(0.4 * RATE)], released[: int(0.4 * RATE)])
    short, long = (fall(play("grand_piano", 96, seconds), 40) for seconds in (0.05, 1.0))
    assert short == pytest.approx(long, abs=0.02)
    assert fall(play("electric_piano", 96, 0.05)) < 0.2


def test_low_notes_ring_longer_in_two_stages_and_loud_ones_are_a_little_brighter() -> None:
    low, high = (fall(play("grand_piano", pitch, 2.0)) for pitch in (45, 84))
    assert low > 3 * high
    x = play("grand_piano", 69, 3.0)
    level = [20 * math.log10(np.sqrt(np.mean(x[int(t * RATE) : int((t + 0.1) * RATE)] ** 2))) for t in (0.05, 0.55, 1.8, 2.3)]
    assert level[0] - level[1] > 1.5 * (level[2] - level[3])
    for name, least in (("grand_piano", 1.15), ("electric_piano", 1.5)):
        soft, loud = (share(play(name, 52, db=db), 3 * hertz(52)) for db in (-10, 7))
        assert least < loud / soft < 12


def test_a_repeated_note_differs_and_the_simple_piano_is_another_instrument() -> None:
    gap = RATE // 2
    _, x = render_placed_notes(INSTRUMENTS["grand_piano"], [PlacedNote(k * gap, gap // 2, 60) for k in range(4)])
    x = np.pad(x, ((0, max(4 * gap - len(x), 0)), (0, 0)))
    notes = [x[k * gap : k * gap + gap, 0] for k in range(4)]
    assert not any(np.allclose(a, b, atol=1e-4) for a, b in zip(notes, notes[1:]))
    assert INSTRUMENTS["electric_piano"].preset_of == "grand_piano" and "grand_piano" in INSTRUMENTS["piano"].words
    for number, name in ((0, "grand_piano"), (4, "electric_piano")):
        with pytest.raises(VidgenError, match=f"{number} is '{name}'"):
            find_instrument(number)
