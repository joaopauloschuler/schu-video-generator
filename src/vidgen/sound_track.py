"""A stereo track that a project's own script fills with sounds at chosen seconds and saves as a WAV file
(``music: {source: assets/soundtrack.wav, level: file}`` plays it): :class:`SoundTrack` and :func:`band_noise`."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from vidgen.errors import VidgenError
from vidgen.sfx import RATE, _highpass, _lowpass, stereo, write_wav

log = logging.getLogger("vidgen.sound_track")


class SoundTrack:
    """A silent stereo track of ``seconds`` at 48 kHz; ``samples`` is its ``(n, 2)`` float array (full scale 1.0).
    What runs over the end is cut, or comes in again at the start with ``loop=True`` (a film that repeats)."""

    def __init__(self, seconds: float, loop: bool = False) -> None:
        length = round(seconds * RATE)
        if length < 1:
            raise VidgenError(f"SoundTrack: the length must be more than 0 seconds, not {seconds:g}")
        self.samples = np.zeros((length, 2), dtype=np.float32)
        self.loop = loop

    def put(self, at: float, samples: np.ndarray, gain: float = 1.0, pan: float = 0.0) -> None:
        """Add 48 kHz ``samples`` (mono ``(n,)`` or stereo ``(n, 2)``) from second ``at``, times ``gain`` (linear, not
        dB), panned from -1 (left) to 1 (right)."""
        if at < 0:
            raise VidgenError(f"SoundTrack.put: a sound cannot start before the track, at {at:g} s")
        samples = np.asarray(samples)
        if samples.ndim not in (1, 2) or (samples.ndim == 2 and samples.shape[1] not in (1, 2)):
            raise VidgenError(f"SoundTrack.put: samples must have the shape (n,) or (n, 2), not {samples.shape}")
        if not len(samples):
            return
        sound = stereo(samples, pan=min(1.0, max(-1.0, pan))) * gain
        length = len(self.samples)
        start = round(at * RATE)
        if self.loop:
            start %= length
        while start < length and len(sound):
            part = sound[: length - start]
            self.samples[start : start + len(part)] += part
            if not self.loop:
                break
            sound, start = sound[len(part) :], 0

    def save(self, path: str | Path) -> None:
        """Write the track as a 16-bit WAV file. A peak above full scale is clipped, with a warning that says so."""
        peak = float(np.abs(self.samples).max())
        if peak > 1.0:
            log.warning("%s: the track peaks at %.2f and is clipped at 1.0; lower the gains by a factor of %.2f", path, peak, peak)
        write_wav(Path(path), self.samples)


def band_noise(seconds: float, low: float, high: float, seed: int = 1) -> np.ndarray:
    """Mono noise between ``low`` and ``high`` Hz (12 dB per octave beyond them) with an RMS of 1, to be shaped by an
    envelope. The same ``seed`` gives the same samples. Its end runs on into its start, so it repeats without a click."""
    if not 0 <= low < high:
        raise VidgenError(f"band_noise: low must be 0 or more and below high, not {low:g} to {high:g} Hz")
    length = round(seconds * RATE)
    if length < 2:
        raise VidgenError(f"band_noise: the length must be more than 0 seconds, not {seconds:g}")
    freqs = np.fft.rfftfreq(length, 1 / RATE)
    white = np.fft.rfft(np.random.default_rng(seed).standard_normal(length))
    noise = np.fft.irfft(white * _highpass(freqs, low) * _lowpass(freqs, high), length)
    return noise / np.sqrt(np.mean(noise**2))


__all__ = ["SoundTrack", "band_noise"]
