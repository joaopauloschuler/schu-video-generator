"""A stereo track that a project's own script fills with sounds at chosen seconds and saves as a WAV file
(``music: {source: assets/soundtrack.wav, level: file}`` plays it): :class:`SoundTrack`,
:func:`decode_audio`, :func:`band_noise` and :func:`ambience_bed`."""

from __future__ import annotations

import logging
import math
from pathlib import Path

import numpy as np

from vidgen import sfx
from vidgen.ambience import AMBIENCE_BEDS, BEDS, LoopSource
from vidgen.errors import VidgenError
from vidgen.sfx import RATE, _highpass, _lowpass, stereo, write_wav

log = logging.getLogger("vidgen.sound_track")


def _sample_count(function: str, seconds: float, least: int = 1) -> int:
    """The samples in ``seconds``; an error in ``function``'s name for fewer than ``least``."""
    if not (math.isfinite(seconds) and round(seconds * RATE) >= least):
        raise VidgenError(f"{function}: the length must be more than 0 seconds, not {seconds:g}")
    return round(seconds * RATE)


def _checked_sound(function: str, samples: np.ndarray) -> np.ndarray:
    """``samples`` as an array, mono or stereo; an error in ``function``'s name for another shape."""
    samples = np.asarray(samples)
    if samples.ndim not in (1, 2) or (samples.ndim == 2 and samples.shape[1] not in (1, 2)):
        raise VidgenError(f"{function}: samples must have the shape (n,) or (n, 2), not {samples.shape}")
    return samples


class SoundTrack:
    """A silent stereo track of ``seconds`` at 48 kHz; ``samples`` is its ``(n, 2)`` float array (full scale 1.0).
    What runs over the end is cut, or comes in again at the start with ``loop=True`` (a film that repeats)."""

    def __init__(self, seconds: float, loop: bool = False) -> None:
        self.samples = np.zeros((_sample_count("SoundTrack", seconds), 2), dtype=np.float32)
        self.loop = loop

    def put(self, at: float, samples: np.ndarray, gain: float = 1.0, pan: float | tuple[float, float] = 0.0, db: float = 0.0) -> None:
        """Add 48 kHz ``samples`` (mono ``(n,)`` or stereo ``(n, 2)``) from second ``at`` (with ``loop=True`` a negative
        one counts from the end), times ``gain`` (linear) and ``db`` louder, panned from -1 (left) to 1 (right);
        ``pan=(from, to)`` moves evenly over the whole sound."""
        if at < 0 and not self.loop:
            raise VidgenError(f"SoundTrack.put: a sound cannot start before the track, at {at:g} s (SoundTrack(..., loop=True) counts from the end)")
        samples = _checked_sound("SoundTrack.put", samples)
        if not len(samples):
            return
        if np.shape(pan) not in ((), (2,)):
            raise VidgenError(f"SoundTrack.put: pan is a number or (from, to), not {pan!r}")
        sides = np.clip(pan, -1.0, 1.0)
        sound = stereo(samples, pan=np.linspace(*sides, len(samples)) if sides.ndim else float(sides)) * (gain * 10 ** (db / 20))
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

    def save(self, path: str | Path, ceiling: float | None = None) -> None:
        """Write the track as a 16-bit WAV file. A peak above full scale is clipped, with a warning that says so;
        with ``ceiling`` (a true peak in dBTP, such as -1) the loud moments are turned down smoothly to stay under it."""
        if ceiling is not None:
            write_wav(Path(path), self._limited(ceiling))
            return
        peak = float(np.abs(self.samples).max())
        if peak > 1.0:
            log.warning("%s: the track peaks at %.2f and is clipped at 1.0; lower the gains by a factor of %.2f", path, peak, peak)
        write_wav(Path(path), self.samples)

    def _limited(self, ceiling: float) -> np.ndarray:
        """The samples with their true peaks under ``ceiling`` dBTP; a looping track's end and start are one passage."""
        from vidgen.mix import LIMITER_WINDOW, limit

        if not (math.isfinite(ceiling) and ceiling <= 0):
            raise VidgenError(f"SoundTrack.save: ceiling is a true peak of 0 dBTP or lower, such as -1, not {ceiling:g}")
        length = len(self.samples)
        margin = 2 * LIMITER_WINDOW if self.loop else 0   # farther than a peak reaches
        around = self.samples[np.arange(-margin, length + margin) % length] if margin else self.samples
        return limit(around, 10 ** (ceiling / 20))[0][margin : margin + length]


def decode_audio(path: str | Path) -> np.ndarray:
    """An audio file as float32 samples at 48 kHz: ``(n,)`` for a mono file, like the package's other mono sounds (so an
    envelope of ``n`` values multiplies it), ``(n, 2)`` otherwise."""
    samples = sfx.decode_audio(Path(path))
    return samples[:, 0] if samples.shape[1] == 1 else samples


def band_noise(seconds: float, low: float, high: float, seed: int = 1) -> np.ndarray:
    """Mono noise between ``low`` and ``high`` Hz (12 dB per octave beyond them) with an RMS of 1, to be shaped by an
    envelope. The same ``seed`` gives the same samples. Its end runs on into its start, so it repeats without a click."""
    if not 0 <= low < high:
        raise VidgenError(f"band_noise: low must be 0 or more and below high, not {low:g} to {high:g} Hz")
    length = _sample_count("band_noise", seconds, least=2)
    freqs = np.fft.rfftfreq(length, 1 / RATE)
    white = np.fft.rfft(np.random.default_rng(seed).standard_normal(length))
    noise = np.fft.irfft(white * _highpass(freqs, low) * _lowpass(freqs, high), length)
    return noise / np.sqrt(np.mean(noise**2))


def ambience_bed(name: str, seconds: float) -> np.ndarray:
    """``seconds`` of an ambience bed (:data:`~vidgen.ambience.AMBIENCE_BEDS`: ``"rain"``, ``"crowd"``, ...) from the start
    of its seamless loop, repeated as often as needed: ``(n, 2)`` float32 at 48 kHz, at the bed's own (quiet) level,
    without fades."""
    if name not in BEDS:
        from vidgen.plotcore.data import did_you_mean

        raise VidgenError(f"ambience_bed: unknown bed {name!r}{did_you_mean(str(name), AMBIENCE_BEDS)} (beds: {', '.join(AMBIENCE_BEDS)})")
    return LoopSource(BEDS[name].loop()).read(0, _sample_count("ambience_bed", seconds))


__all__ = ["SoundTrack", "ambience_bed", "band_noise", "decode_audio"]
