"""The woodwinds (:mod:`vidgen.studio.woodwind`), played by the player of blown instruments (:mod:`vidgen.studio.winds`)."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from vidgen.errors import VidgenError
from vidgen.sfx import RATE, loudness
from vidgen.sound_track import SoundTrack
from vidgen.studio import parse_music_score, render_music_score
from vidgen.studio.instruments import GENERAL_MIDI, INSTRUMENTS, find_instrument
from vidgen.studio.patches import patch_text
from vidgen.studio.render import PlacedNote, render_placed_notes
from vidgen.studio.theory import note_number
from vidgen.studio.winds import Air
from vidgen.studio.woodwind import WOODWIND_KINDS, WOODWINDS, Wood


def hz(pitch: float) -> float:
    return 440 * 2 ** ((pitch - 69) / 12)


def play(name: str, pitch: int, seconds: float = 0.5, db: float = 0.0, **settings: float) -> np.ndarray:
    return render_placed_notes(INSTRUMENTS[name], [PlacedNote(0, int(seconds * RATE), pitch, db)], settings)[1][:, 0]


def score(name: str, steps: str, **settings: object) -> np.ndarray:
    return render_music_score(parse_music_score({"key": "C", "tempo": 120, "bars": 1, "progression": "I", "loop": False,
                                                 "tracks": {"t": {"instrument": name, "steps": steps, "settings": settings}}}))[:, 0]


def power(sound: np.ndarray, low: float, high: float = 24000.0) -> float:
    spectrum = np.abs(np.fft.rfft(sound * np.hanning(len(sound)))) ** 2
    freqs = np.fft.rfftfreq(len(sound), 1 / RATE)
    return float(spectrum[(freqs >= low) & (freqs < high)].sum())


def levels(sound: np.ndarray, size: int) -> np.ndarray:
    """RMS in dB of each ``size`` samples."""
    return np.array([10 * np.log10(np.mean(sound[k : k + size] ** 2) + 1e-14) for k in range(0, len(sound) - size + 1, size)])


@pytest.mark.parametrize("name", WOODWIND_KINDS)
def test_every_kind_is_in_tune_even_and_clean_over_its_range(name: str) -> None:
    low, high = (note_number(n) for n in INSTRUMENTS[name].range)
    loud = []
    for pitch in np.linspace(low, high, 5).astype(int):
        x = play(name, int(pitch))
        peak = float(np.abs(x).max())
        assert abs(x[0]) < 0.01 * peak and np.abs(x[-24:]).max() < 0.002 * peak  # no click
        held = x[RATE // 8 : RATE // 2]
        assert power(held, 16500) < 1e-6 * power(held, 0)  # nothing folds back at the top
        near = hz(pitch) + max(0.03 * hz(pitch), 8) * np.array([-1, 1])
        assert power(held, *near) > 0.7 * power(held, hz(pitch) * 0.6, hz(pitch) * 1.4)
        loud.append(loudness(np.stack([x, x], axis=1)))
    assert max(loud) - min(loud) < 2


@pytest.mark.parametrize("name", WOODWIND_KINDS)
def test_no_step_in_the_tone_from_one_note_to_the_next(name: str) -> None:
    wood = WOODWINDS[name]
    low, high = (note_number(n) for n in INSTRUMENTS[name].range)
    before = None
    for pitch in range(low, high + 1):
        shape = wood.spectrum(hz(pitch), 0.5, {})
        shape = np.pad(shape / wood.size(shape, hz(pitch), {}), (0, 300))[:300]
        if before is not None:
            assert np.abs(shape - before).max() < 0.35 * before.max()
        before = shape


def test_a_clarinet_is_hollow_below_its_break_and_a_flute_is_not() -> None:
    low, high, flute = (WOODWINDS[kind].spectrum(hz(pitch), 0.5, {}) for kind, pitch in (("clarinet", 52), ("clarinet", 76), ("flute", 60)))
    assert low[1] < 0.05 * low[0] and low[2] > 5 * low[1]
    assert high[1] > 0.15 * high[0] and flute[1] > 0.5 * flute[0]


@pytest.mark.parametrize("name", ["clarinet", "bassoon", "flute"])
def test_a_loud_note_is_brighter_and_brightness_leaves_the_level(name: str) -> None:
    pitch = note_number(INSTRUMENTS[name].range[0]) + 14

    def brightness(x: np.ndarray) -> float:
        return power(x, 4.5 * hz(pitch)) / power(x, 0)

    soft, loud, dark, bright = play(name, pitch, db=-14), play(name, pitch, db=7), play(name, pitch, brightness=0.1), play(name, pitch, brightness=0.9)
    assert brightness(loud) > 1.5 * brightness(soft) and brightness(bright) > 2 * brightness(dark)
    dark, bright = (loudness(np.stack([x, x], axis=1)[RATE // 4 : RATE // 2]) for x in (dark, bright))
    assert dark == pytest.approx(bright, abs=1)


def test_the_flutes_vibrato_moves_its_level_and_a_plain_note_still_lives() -> None:
    def swing(**settings: float) -> float:
        held = levels(play("flute", 72, 2.0, breath=0, **settings)[RATE : 2 * RATE], 960)
        return float(held.max() - held.min())

    assert swing(vibrato=20, vibrato_speed=5) > 2 and 0.1 < swing(vibrato=0) < 1.5
    deep, still = (play("pan_flute", 60, 2.0, breath=0, vibrato=v) for v in (40, 0))   # the deepest one is still a pulse, not a blast
    assert abs(levels(deep, RATE // 2)[1:].max() - levels(still, RATE // 2)[1:].max()) < 4


def test_breath_attack_ring_and_players() -> None:
    airy, plain = (power(play("pan_flute", 72, breath=b), 3.2 * hz(72), 3.8 * hz(72)) for b in (3, 0))
    assert airy > 3 * plain
    quick, slow = (int(np.argmax(levels(play("oboe", 70, 1.0, attack=a), 480) > levels(play("oboe", 70, 1.0, attack=a), 480).max() - 6)) for a in (0.03, 0.5))
    assert quick <= 3 and slow > 15
    assert len(play("clarinet", 60, 0.2, ring=0.05)) <= 0.25 * RATE
    together = render_placed_notes(INSTRUMENTS["flute"], [PlacedNote(0, RATE // 2, 72)], {"players": 3})[1]
    assert not np.allclose(together[:, 0], together[:, 1])


@pytest.mark.parametrize("name,steps", [("clarinet", "(G4 - A4 - B4 - F5 - C4 -) . . . . . ."), ("piccolo", "(A6 - C7 - B7 - D6 -) . . . . . . . .")])
def test_a_slur_goes_on_without_a_click_or_a_gap(name: str, steps: str) -> None:
    x = score(name, steps)
    spectrum = np.fft.rfft(x)
    spectrum[np.fft.rfftfreq(len(x), 1 / RATE) < 17000] = 0
    assert np.abs(np.fft.irfft(spectrum, len(x))).max() < 1e-3 * np.abs(x).max()
    notes = levels(x[RATE // 5 : int(0.95 * RATE)], 960)
    assert notes.max() - notes.min() < 6
    assert levels(score(name, steps.replace("(", "").replace(")", "").replace("-", "."))[RATE // 5 : int(0.95 * RATE)], 960).min() < notes.min() - 10


def test_a_repeated_note_is_never_twice_the_same() -> None:
    gap = RATE // 4
    x = render_placed_notes(INSTRUMENTS["bassoon"], [PlacedNote(k * gap, gap // 2, 45) for k in range(4)])[1][:, 0]
    notes = [x[k * gap : (k + 1) * gap] for k in range(3)]
    assert not any(np.allclose(a, b, atol=1e-4) for a, b in zip(notes, notes[1:]))


def test_the_same_bytes_in_every_process() -> None:
    code = ("import hashlib; from vidgen.studio.instruments import INSTRUMENTS as I; from vidgen.studio.render import *; "
            "print(hashlib.sha256(render_placed_notes(I['flute'], [PlacedNote(0, 9000, 72), PlacedNote(9000, 9000, 76)])[1].tobytes()).hexdigest())")
    first, second = (subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout for _ in range(2))
    assert first == second != ""


def test_score_files_scripts_and_names() -> None:
    assert np.array_equal(score("clarinet", "C4 . E4! ."), score("woodwind", "C4 . E4! .", kind="clarinet"))
    track = SoundTrack(2)
    track.play("ocarina", [(0.1, 0.3, "C5", "p"), (0.6, 0.3, 79, 100)], db=-22)
    assert np.abs(track.samples).max() > 0.01
    for name in WOODWIND_KINDS:
        number = next(n for n, known in GENERAL_MIDI.items() if known == name)
        with pytest.raises(VidgenError, match=f"{number} is '{name}'"):
            find_instrument(number)
    with pytest.raises(VidgenError, match="did you mean 'clarinet'"):
        find_instrument("clarinett")
    text = patch_text()
    assert "WOODWINDS" in text and "a preset: takes the settings of woodwind, by default kind flute" in text


def test_a_table_needs_a_row_for_every_key() -> None:
    with pytest.raises(ValueError, match="1 rows of harmonics for 2 keys"):
        Wood((60, 72), ((0, -10, -20),), (Air(2000, 1, 8000, 0.01, 1, 1, 0.05),), 10, 10, 0)
