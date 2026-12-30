"""Struck bars (:mod:`vidgen.studio.mallets`) and the table they are made from (:mod:`vidgen.studio.partials`)."""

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
from vidgen.studio.additive import seeded, turns
from vidgen.studio.instruments import INSTRUMENTS, find_instrument
from vidgen.studio.mallets import MALLET_KINDS
from vidgen.studio.partials import NoteTable, table_note
from vidgen.studio.patches import patch_text
from vidgen.studio.render import PlacedNote, render_placed_notes
from vidgen.studio.theory import note_number


def play(name: str, pitch: int, seconds: float = 0.5, db: float = 0.0, **settings: float) -> np.ndarray:
    return render_placed_notes(INSTRUMENTS[name], [PlacedNote(0, int(seconds * RATE), pitch, db)], settings)[1][:, 0]


def share(sound: np.ndarray, low: float, high: float = 24000.0) -> float:
    """The share of the power of ``sound`` between two frequencies."""
    power = np.abs(np.fft.rfft(sound)) ** 2
    freqs = np.fft.rfftfreq(len(sound), 1 / RATE)
    return float(power[(freqs >= low) & (freqs < high)].sum() / power.sum())


def test_a_table_is_interpolated_between_its_keys_and_held_beyond_them() -> None:
    table = NoteTable((60, 72), ((1, ((0, 4.0), (-6, 1.0))), (4, ((-10, 1.0), (-20, 0.25)))), ((500, ((-20, 0.1), (-30, 0.1))),), (0.001, 0.003), (0.04, 0.02))
    partials, noise, rise, bloom = table.at(66)
    assert partials == [(1, -3, pytest.approx(2.0)), (4, -15, pytest.approx(0.5))]
    assert noise == [(500, -25, pytest.approx(0.1))] and (rise, bloom) == (pytest.approx(0.002), pytest.approx(0.03))
    assert table.at(30) == table.at(60) and table.at(100) == table.at(72)
    with pytest.raises(ValueError, match="row 4 has 1 values for 2 keys"):
        NoteTable((60, 72), ((4, ((0, 1.0),)),))


def test_a_partial_falls_by_60_db_in_its_time_and_none_folds_back_from_above_the_top() -> None:
    x = table_note(1000.0, [(1, 0.0, 1.0)], [], 0.0005, 0.0, seeded("t"))
    rms = [math.sqrt(float(np.mean(x[int(at * RATE) :][:2400] ** 2))) for at in (0.1, 0.6)]
    assert len(x) == RATE and 20 * math.log10(rms[0] / rms[1]) == pytest.approx(30, abs=0.1)
    alone = table_note(4000.0, [(1, 0.0, 0.2)], [], 0.0005, 0.0, seeded("t"))
    assert np.array_equal(alone, table_note(4000.0, [(1, 0.0, 0.2), (5, 0.0, 0.2)], [], 0.0005, 0.0, seeded("t")))


@pytest.mark.parametrize("name", MALLET_KINDS)
def test_every_kind_is_even_over_its_range_and_starts_and_ends_without_a_click(name: str) -> None:
    instrument = INSTRUMENTS[name]
    low, high = (note_number(n) for n in instrument.range)
    levels = []
    for pitch in np.linspace(low, high, 5).astype(int):
        x = play(name, int(pitch))
        peak = float(np.abs(x).max())
        assert abs(x[0]) < 0.01 * peak and np.abs(x[-24:]).max() < 0.001 * peak
        assert share(x, 17000) < 1e-5 and share(x[: RATE // 2], 440 * 2 ** ((pitch - 76) / 12)) > 0.95  # nothing above the top, no rumble
        levels.append(loudness(np.stack([x, x], axis=1)))
    assert max(levels) - min(levels) < 1.5


def test_the_second_tone_of_a_bar_is_where_its_carving_puts_it() -> None:
    hz = 440 * 2 ** ((60 - 69) / 12)
    marimba = play("marimba", 60)[: RATE // 10]
    assert share(marimba, 3.7 * hz, 4.3 * hz) > 10 * share(marimba, 5.3 * hz, 6.1 * hz)
    xylophone = play("xylophone", 65)[: RATE // 10]
    hz = 440 * 2 ** ((65 - 69) / 12)
    assert share(xylophone, 5.3 * hz, 6.1 * hz) > 10 * share(xylophone, 3.7 * hz, 4.3 * hz)


@pytest.mark.parametrize("name", MALLET_KINDS)
def test_a_loud_note_and_a_hard_mallet_are_brighter(name: str) -> None:
    pitch = note_number(INSTRUMENTS[name].range[0]) + 7
    middle = 1.5 * 440 * 2 ** ((pitch - 69) / 12)

    def brightness(**how: float) -> float:
        """The power above the note's lowest partial against that of the partial."""
        high = share(play(name, pitch, **how), middle)
        return high / (1 - high)

    assert brightness(db=7) > 1.5 * brightness(db=-10)
    assert brightness(mallet=0.8) > 2.5 * brightness(mallet=0.2)


def test_ring_decay_and_the_motor() -> None:
    assert len(play("marimba", 60, 0.2, ring=0.05)) <= 0.25 * RATE < len(play("marimba", 60, 0.2))
    assert len(play("celesta", 72, 0.1, ring=8, decay=0.5)) < 0.6 * len(play("celesta", 72, 0.1, ring=8))
    still, moving = (play("vibraphone", 65, 2.0, tremolo=depth, tremolo_speed=4)[: 2 * RATE] for depth in (0, 0.6))
    ratio = np.array([np.abs(moving[k : k + 1200]).max() / np.abs(still[k : k + 1200]).max() for k in range(0, 2 * RATE - 1200, 1200)])
    assert ratio.min() < 0.5 * ratio.max()
    assert abs(int(np.argmax(np.abs(np.fft.rfft(ratio - ratio.mean())))) - 8) <= 1  # 4 a second for 2 s


def test_a_repeated_note_is_never_twice_the_same_but_equally_loud() -> None:
    gap = RATE // 2
    _, x = render_placed_notes(INSTRUMENTS["marimba"], [PlacedNote(k * gap, gap // 4, 60, db) for k, db in enumerate((0, 0, -3, 0, 0, 0, 0))], {"ring": 0.1})
    notes = [x[k * gap : k * gap + gap // 2, 0] for k in (0, 1, 3, 4, 5)]
    assert not any(np.allclose(a, b, atol=1e-4) for a, b in zip(notes, notes[1:]))
    levels = [loudness(np.stack([n, n], axis=1)) for n in notes]
    assert max(levels) - min(levels) < 1.6
    order = turns(200, 4, "a")
    assert set(order) == {0, 1, 2, 3} and all(a != b for a, b in zip(order, order[1:]))


def test_the_same_bytes_in_every_process() -> None:
    code = ("import hashlib; from vidgen.studio.instruments import INSTRUMENTS as I; from vidgen.studio.render import *; "
            "print(hashlib.sha256(render_placed_notes(I['celesta'], [PlacedNote(0, 9000, 72), PlacedNote(9000, 9000, 72)])[1].tobytes()).hexdigest())")
    first, second = (subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout for _ in range(2))
    assert first == second != ""


def test_score_files_scripts_and_names() -> None:
    def audio(name: str, **settings: object) -> np.ndarray:
        return render_music_score(parse_music_score(
            {"key": "C", "tempo": 120, "bars": 1, "progression": "I", "tracks": {"t": {"instrument": name, "steps": "C4+E4 . C5! .", "settings": settings}}}))

    assert np.array_equal(audio("glockenspiel"), audio("mallets", kind="glockenspiel"))
    track = SoundTrack(2)
    track.play("kalimba", [(0.1, 0.3, "C4", "p"), (0.6, 0.3, 67, 100)], db=-22)
    assert np.abs(track.samples).max() > 0.01
    for number, name in ((8, "celesta"), (9, "glockenspiel"), (11, "vibraphone"), (12, "marimba"), (13, "xylophone"), (108, "kalimba"), (114, "steel_drums")):
        with pytest.raises(VidgenError, match=f"{number} is '{name}'"):
            find_instrument(number)
    with pytest.raises(VidgenError, match="did you mean 'vibraphone'"):
        find_instrument("vibraphon")
    text = patch_text("vibraphone")
    assert "a preset: takes the settings of mallets, by default kind vibraphone" in text and "steel_drums: Caribbean pans" in text
