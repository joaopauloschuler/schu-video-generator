"""``SoundTrack`` and ``band_noise``: the sound helpers a project's own script uses."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pytest

from vidgen import ambience
from vidgen.errors import VidgenError
from vidgen.loudness import peak_envelope
from vidgen.sfx import RATE, read_wav, stereo, write_wav
from vidgen.sound_track import SoundTrack, ambience_bed, band_noise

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


def test_db_is_added_to_the_gain() -> None:
    track = SoundTrack(0.1)
    track.put(0, np.ones(5), gain=0.5, db=-20)
    assert np.allclose(track.samples[:5], 0.05)


@pytest.mark.parametrize("shape", [(500,), (500, 2)])
@pytest.mark.parametrize("pan", [-1.0, -0.37, 0.0, 0.8, 1.7])
def test_a_pan_that_moves_nowhere_is_the_fixed_pan(shape: tuple[int, ...], pan: float) -> None:
    sound = np.random.default_rng(1).standard_normal(shape)
    fixed, moving = SoundTrack(0.1), SoundTrack(0.1)
    fixed.put(0, sound, pan=pan)
    moving.put(0, sound, pan=(pan, pan))
    assert np.array_equal(fixed.samples, moving.samples)


def test_a_moving_pan_runs_over_the_whole_sound_also_where_it_wraps_or_is_cut() -> None:
    whole, loop, cut = SoundTrack(1.0), SoundTrack(1.0, loop=True), SoundTrack(1.0)
    whole.put(0, np.ones(101), pan=(-1, 1))
    for track in (loop, cut):
        track.put(1.0 - 60 / RATE, np.ones(101), pan=(-1, 1))
    for i, pan in ((0, -1.0), (25, -0.5), (50, 0.0), (100, 1.0)):
        assert np.allclose(whole.samples[i], stereo(np.ones(1), pan=pan)[0], atol=1e-6)
    assert np.array_equal(np.concatenate([loop.samples[-60:], loop.samples[:41]]), whole.samples[:101])
    assert np.array_equal(cut.samples[-60:], whole.samples[:60])


def test_a_pan_of_three_places_is_refused() -> None:
    with pytest.raises(VidgenError, match=r"pan is a number or \(from, to\)"):
        SoundTrack(0.1).put(0, np.ones(5), pan=(0, 1, 0))  # type: ignore[arg-type]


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


def test_a_negative_time_counts_from_the_end_of_a_looping_track() -> None:
    track = SoundTrack(1.0, loop=True)
    track.put(-30 / RATE, np.ones(50))
    assert np.array_equal(np.flatnonzero(track.samples[:, 0]), np.r_[np.arange(20), np.arange(RATE - 30, RATE)])


def test_a_negative_time_and_an_empty_track_are_refused() -> None:
    with pytest.raises(VidgenError, match="before the track, at -0.1 s"):
        SoundTrack(1.0).put(-0.1, np.ones(10))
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


def true_peak_db(samples: np.ndarray) -> float:
    return 20 * np.log10(peak_envelope(samples).max())


@pytest.mark.parametrize("ceiling", [0.0, -1.0, -6.0])
def test_a_ceiling_limits_the_true_peak_and_leaves_quiet_moments_and_the_track(ceiling: float, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    track = SoundTrack(1.0)
    track.put(0, 0.1 * np.sin(np.arange(RATE) * 0.05))
    track.put(0.5, np.hanning(4800) * np.sin(np.arange(4800) * np.pi / 2 + np.pi / 4), gain=3.0)   # peaks between samples
    before = track.samples.copy()
    track.save(tmp_path / "limited.wav", ceiling=ceiling)
    saved = read_wav(tmp_path / "limited.wav")
    assert true_peak_db(saved) == pytest.approx(ceiling, abs=0.02)
    assert np.allclose(saved[: RATE // 4], before[: RATE // 4], atol=1e-4)
    assert np.array_equal(track.samples, before) and not caplog.records


def test_a_ceiling_that_nothing_reaches_changes_nothing(tmp_path: Path) -> None:
    track = SoundTrack(0.5, loop=True)
    track.put(0, 0.3 * band_noise(0.5, 100, 900), gain=0.3)
    track.save(tmp_path / "plain.wav")
    track.save(tmp_path / "limited.wav", ceiling=-1)
    assert (tmp_path / "plain.wav").read_bytes() == (tmp_path / "limited.wav").read_bytes()


@pytest.mark.parametrize("length", [100, RATE // 2])
def test_a_looping_track_is_limited_across_its_join(length: int, tmp_path: Path) -> None:
    turned, middle = SoundTrack(length / RATE, loop=True), SoundTrack(length / RATE, loop=True)
    sound = 0.5 * np.cos(2 * np.pi * np.arange(length) / 50)
    for track, at in ((turned, 0), (middle, length // 2)):   # the same loop, its loud moment at the join or in the middle
        track.put(0, np.roll(sound, at))
        track.put((at - 20) / RATE, 3 * np.hanning(40))
        track.save(tmp_path / f"{at}.wav", ceiling=-1)
    at_join, inside = read_wav(tmp_path / "0.wav"), read_wav(tmp_path / f"{length // 2}.wav")
    assert np.allclose(np.roll(at_join, length // 2, axis=0), inside, atol=1e-4)


@pytest.mark.parametrize("ceiling", [0.5, float("nan"), float("-inf")])
def test_a_ceiling_above_full_scale_is_refused(ceiling: float, tmp_path: Path) -> None:
    with pytest.raises(VidgenError, match="0 dBTP or lower"):
        SoundTrack(0.1).save(tmp_path / "x.wav", ceiling=ceiling)
    assert not (tmp_path / "x.wav").exists()


@pytest.mark.parametrize("shape", [(4800,), (4800, 2)])
def test_a_decoded_file_has_the_shape_of_a_sound_and_can_be_put_on_a_track(shape: tuple[int, ...], tmp_path: Path) -> None:
    from vidgen.api import decode_audio

    write_wav(tmp_path / "sound.wav", np.full(shape, 0.25))
    sound = decode_audio(tmp_path / "sound.wav")
    assert sound.shape == shape and sound.dtype == np.float32
    track = SoundTrack(0.1)
    track.put(0, sound)
    assert np.allclose(track.samples, 0.25, atol=1e-4)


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


def test_an_ambience_bed_is_its_loop_repeated_at_its_own_level() -> None:
    loop = ambience.BEDS["room_tone"].loop()
    bed = ambience_bed("room_tone", ambience.ROOM_TONE_LOOP_SECONDS + 1.5)
    assert bed.dtype == np.float32 and bed.shape == (len(loop) + round(1.5 * RATE), 2)
    assert np.array_equal(bed[: len(loop)], loop) and np.array_equal(bed[len(loop) :], loop[: round(1.5 * RATE)])
    bed *= 0.5   # a script's own copy
    assert not np.array_equal(bed[: len(loop)], loop)


def test_an_ambience_bed_refuses_an_unknown_name_and_no_length() -> None:
    with pytest.raises(VidgenError, match="unknown bed 'crowds'; did you mean 'crowd'"):
        ambience_bed("crowds", 1)
    with pytest.raises(VidgenError, match="ambience_bed: the length"):
        ambience_bed("rain", 0)
