"""The pieces a project's own script builds sounds from: ``band_pass``, the envelopes, ``sine_tone`` and ``add_room``."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

from vidgen import api
from vidgen.errors import VidgenError
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.sfx import RATE, read_wav
from vidgen.sound_pieces import add_room, band_pass, sine_tone, strike_envelope, swell_envelope

COOKBOOK = Path(__file__).resolve().parent.parent / "docs" / "COOKBOOK-AUDIO.md"


def _noise(count: int = 9600, seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(count)


@pytest.mark.parametrize("low, high", [(200, 5000), (900, 1100), (40, 60), (300, None), (None, 700), (None, 16000)])
def test_band_pass_is_scipys_butterworth_filter(low: float | None, high: float | None) -> None:
    signal = pytest.importorskip("scipy.signal")
    kind, edges = ("band", [low, high]) if low and high else ("high", low) if low else ("low", high)
    sound = _noise()
    sound[-1] = 100.0   # a loud end, which must not come round to the start
    expected = signal.sosfilt(signal.butter(2, edges, kind, fs=RATE, output="sos"), sound)
    assert np.allclose(band_pass(sound, low, high), expected, rtol=0, atol=1e-9)


def test_band_pass_keeps_the_shape_and_filters_each_side_alone() -> None:
    left, right = _noise(), _noise(seed=2)
    both = band_pass(np.stack([left, right], axis=1), 200, 2000)
    assert both.shape == (9600, 2)
    assert np.allclose(both[:, 0], band_pass(left, 200, 2000)) and np.allclose(both[:, 1], band_pass(right, 200, 2000))
    assert band_pass(np.zeros(0), 200).shape == (0,)


@pytest.mark.parametrize("low, high", [(None, None), (500, 500), (900, 200), (0, 500), (None, -3), (100, RATE / 2), (float("nan"), None)])
def test_band_pass_refuses_edges_that_are_no_band(low: float | None, high: float | None) -> None:
    with pytest.raises(VidgenError, match="band_pass: give low, high or both in Hz"):
        band_pass(np.zeros(10), low, high)


def test_a_strike_rises_falls_at_its_rate_and_ends_at_nothing() -> None:
    envelope = strike_envelope(0.5, 10)
    assert len(envelope) == RATE // 2 and envelope[0] == envelope[-1] == 0
    t = np.arange(96, RATE // 2 - 480) / RATE   # after the 2 ms attack, before the last 10 ms
    assert np.allclose(envelope[96 : RATE // 2 - 480], np.exp(-10 * t))
    assert envelope[48] == pytest.approx(0.5 * np.exp(-10 * 0.001))
    assert strike_envelope(0.5, 10, attack=0)[0] == 1


def test_a_swell_is_1_at_its_peak_and_0_at_its_ends() -> None:
    envelope = swell_envelope(1.0, 0.25)
    assert len(envelope) == RATE and envelope[0] == envelope[-1] == 0
    assert np.argmax(envelope) == pytest.approx(RATE / 4, abs=1) and envelope.max() == pytest.approx(1, abs=1e-3)
    assert envelope[RATE // 8] == pytest.approx(0.25, abs=1e-3) and envelope[RATE * 5 // 8] == pytest.approx(0.25, abs=1e-3)


def test_sounds_and_envelopes_of_one_length_fit_together() -> None:
    for seconds in (0.29, 0.57, 1.1):   # 0.29 * 48000 is 13919.999...
        assert len(sine_tone(100, seconds)) == len(strike_envelope(seconds, 5)) == len(swell_envelope(seconds)) == len(api.band_noise(seconds, 100, 900))


def test_sine_tone_has_its_frequency_and_follows_a_curve() -> None:
    assert np.argmax(np.abs(np.fft.rfft(sine_tone(440, 1.0)))) == 440
    slide = sine_tone([400, 100], 1.0)
    assert np.count_nonzero(np.diff(np.sign(slide[: RATE // 2])) > 0) == pytest.approx(162, abs=1)   # 325 Hz on average
    assert np.allclose(slide, sine_tone(np.linspace(400, 100, RATE), 1.0))


def test_add_room_rings_after_the_sound_and_dies_away() -> None:
    click = np.zeros(480)
    click[0] = 1.0
    rung = add_room(click, 0.5, 0.2)
    assert rung.shape == (480 + RATE // 2,)
    tail = rung - np.pad(click, (0, RATE // 2))
    assert 10 * np.log10(np.sum(tail**2)) == pytest.approx(20 * np.log10(0.2), abs=0.5)   # wet is the room's level beside the sound's own
    level = [10 * np.log10(np.mean(tail[int(a * RATE) : int(a * RATE) + 2400] ** 2)) for a in (0.05, 0.35)]
    assert level[1] - level[0] == pytest.approx(-36, abs=3)   # 60 dB in half a second
    assert np.array_equal(rung, add_room(click, 0.5, 0.2)) and np.array_equal(add_room(click, 0.5, 0)[:480], click)


def test_add_room_rings_differently_on_the_two_sides() -> None:
    mono = _noise(2000)
    rung = add_room(np.stack([mono, mono], axis=1), 0.2, 0.5)
    assert rung.shape == (2000 + 9600, 2) and np.allclose(rung[:, 0], add_room(mono, 0.2, 0.5))
    assert abs(np.corrcoef(rung[2000:].T)[0, 1]) < 0.3


@pytest.mark.parametrize("call, message", [
    (lambda: band_pass(np.zeros((5, 3)), 100), r"band_pass: samples must have the shape \(n,\) or \(n, 2\), not \(5, 3\)"),
    (lambda: add_room(np.zeros((2, 5)), 1, 1), r"add_room: samples must have the shape"),
    (lambda: add_room(np.zeros(5), 0, 1), "add_room: the length must be more than 0 seconds, not 0"),
    (lambda: add_room(np.zeros(5), 1, -0.1), "add_room: wet must be 0 or more, not -0.1"),
    (lambda: strike_envelope(0, 5), "strike_envelope: the length must be more than 0 seconds"),
    (lambda: strike_envelope(1, -5), "strike_envelope: rate and attack must be 0 or more, not -5 and 0.002"),
    (lambda: swell_envelope(float("nan")), "swell_envelope: the length must be more than 0 seconds"),
    (lambda: swell_envelope(1, 1), "swell_envelope: peak is a share of the length between 0 and 1, not 1"),
    (lambda: sine_tone(30000, 1), "sine_tone: frequency is a number or a list of numbers in Hz, up to 24000"),
    (lambda: sine_tone([], 1), "sine_tone: frequency is a number or a list"),
])
def test_errors_name_the_function_and_the_value(call, message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        call()


def test_the_cookbooks_script_makes_its_soundtrack(tmp_path: Path) -> None:
    script = next(block for block in re.findall(r"```python\n(.*?)```", COOKBOOK.read_text(encoding="utf-8"), re.S) if "strike_envelope" in block)
    tune = "key: C major\ntempo: 120\nprogression: I\nbars: 1\nloop: false\ntracks:\n  t: {instrument: piano, steps: 'x x x x'}\n"
    (tmp_path / "tune.yaml").write_text(tune, encoding="utf-8")
    exec(compile(script, "make_sounds.py", "exec"), {"__file__": str(tmp_path / "make_sounds.py")})
    track = read_wav(tmp_path / "soundtrack.wav")
    heard = [float(np.abs(track[round(a * RATE) : round(b * RATE)]).max()) for a, b in ((0, 2), (2, 2.3), (2.4, 2.7), (5, 5.9), (6, 8))]
    assert heard[0] == 0 and min(heard[1:]) > 0.01 and max(heard) < 0.9


def test_the_pieces_are_no_render_input() -> None:
    assert "sound_pieces.py" in NOT_RENDER_INPUTS
