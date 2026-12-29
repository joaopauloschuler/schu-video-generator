"""``SoundTrack`` and ``band_noise``: the sound helpers a project's own script uses."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pytest

from vidgen.errors import VidgenError
from vidgen.sfx import RATE, read_wav, stereo
from vidgen.sound_track import SoundTrack, band_noise

SECOND = RATE


def test_put_adds_at_its_second_with_a_linear_gain() -> None:
    track = SoundTrack(1.0)
    track.put(0.5, np.ones(10), gain=0.5)
    track.put(0.5, np.ones((10, 2)), gain=0.25)
    assert np.allclose(track.samples[SECOND // 2 : SECOND // 2 + 10], 0.75)
    assert np.count_nonzero(track.samples) == 20


@pytest.mark.parametrize("pan", [-1.0, -0.3, 0.0, 1.0])
def test_pan_is_that_of_the_sfx_track(pan: float) -> None:
    track = SoundTrack(0.1)
    track.put(0, np.ones(5), pan=pan)
    assert np.array_equal(track.samples[:5], stereo(np.ones(5), pan=pan))


def test_pan_beyond_the_sides_is_the_side() -> None:
    track = SoundTrack(0.1)
    track.put(0, np.ones(5), pan=1.4)
    assert np.array_equal(track.samples[:5], stereo(np.ones(5), pan=1.0))


def test_what_runs_over_the_end_is_cut_or_wraps() -> None:
    sound = np.arange(1, 101) / 100
    cut, loop = SoundTrack(1.0), SoundTrack(1.0, loop=True)
    for track in (cut, loop):
        track.put(1.0 - 60 / RATE, sound)
    assert np.allclose(cut.samples[-60:, 0], sound[:60]) and not cut.samples[:-60].any()
    assert np.allclose(loop.samples[-60:, 0], sound[:60]) and np.allclose(loop.samples[:40, 0], sound[60:])


def test_a_sound_after_the_end_is_left_out_or_wraps() -> None:
    cut, loop = SoundTrack(1.0), SoundTrack(1.0, loop=True)
    for track in (cut, loop):
        track.put(2.25, np.ones(10))
    assert not cut.samples.any()
    assert np.allclose(loop.samples[SECOND // 4 : SECOND // 4 + 10], 1.0)


def test_a_sound_longer_than_a_looped_track_wraps_more_than_once() -> None:
    track = SoundTrack(100 / RATE, loop=True)
    track.put(50 / RATE, np.ones(250))
    assert np.allclose(track.samples[:, 0], np.r_[np.full(50, 2.0), np.full(50, 3.0)])


def test_a_negative_time_and_an_empty_track_are_refused() -> None:
    with pytest.raises(VidgenError, match="before the track, at -0.1 s"):
        SoundTrack(1.0, loop=True).put(-0.1, np.ones(10))
    with pytest.raises(VidgenError, match="more than 0 seconds"):
        SoundTrack(0)


@pytest.mark.parametrize("shape", [(2, 50), (50, 6), (5, 2, 2), ()])
def test_samples_of_another_shape_are_refused(shape: tuple[int, ...]) -> None:
    with pytest.raises(VidgenError, match=r"shape \(n,\) or \(n, 2\)"):
        SoundTrack(0.1).put(0, np.ones(shape))


@pytest.mark.parametrize("loop", [False, True])
@pytest.mark.parametrize("shape", [(0,), (0, 2)])
def test_an_empty_sound_adds_nothing(shape: tuple[int, ...], loop: bool) -> None:
    track = SoundTrack(0.1, loop=loop)
    track.put(0, np.ones(shape))
    assert not track.samples.any()


def test_the_given_samples_stay_as_they_are() -> None:
    for sound in (np.arange(6), np.ones((6, 2), dtype=np.float32)):
        before = sound.copy()
        SoundTrack(3 / RATE, loop=True).put(0, sound, gain=0.5, pan=0.5)
        assert np.array_equal(sound, before)


def test_save_warns_only_of_a_peak_above_full_scale(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    track = SoundTrack(0.1)
    track.put(0, np.ones(10), gain=0.9)
    with caplog.at_level(logging.WARNING):
        track.save(tmp_path / "assets" / "quiet.wav")
        assert not caplog.records
        track.put(0, np.ones(10), gain=0.6)
        track.save(str(tmp_path / "loud.wav"))
    assert "peaks at 1.50" in caplog.text
    quiet, loud = read_wav(tmp_path / "assets" / "quiet.wav"), read_wav(tmp_path / "loud.wav")
    assert quiet.shape == (round(0.1 * RATE), 2) and quiet[0, 0] == pytest.approx(0.9, abs=1e-3)
    assert loud.max() == pytest.approx(1.0, abs=1e-3)


def test_band_noise_is_in_its_band_with_unit_rms_and_its_seed() -> None:
    noise = band_noise(1.0, 500, 2000)
    assert noise.shape == (RATE,) and np.sqrt(np.mean(noise**2)) == pytest.approx(1.0)
    power = np.abs(np.fft.rfft(noise)) ** 2   # a bin per Hz
    assert power[250:4000].sum() > 0.93 * power.sum()   # an octave beyond each edge
    assert power[:125].sum() < 0.001 * power.sum()
    assert np.array_equal(noise, band_noise(1.0, 500, 2000, seed=1))
    assert not np.allclose(noise, band_noise(1.0, 500, 2000, seed=2))


@pytest.mark.parametrize(("seconds", "low", "high"), [(1.0, 900, 900), (1.0, 2000, 500), (1.0, -5, 500), (0, 100, 500)])
def test_band_noise_refuses_an_empty_band_or_length(seconds: float, low: float, high: float) -> None:
    with pytest.raises(VidgenError, match="band_noise"):
        band_noise(seconds, low, high)
