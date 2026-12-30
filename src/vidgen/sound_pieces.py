"""The pieces a project's own script builds sounds from (numpy arrays at 48 kHz, for :class:`~vidgen.sound_track.SoundTrack`):
a filter, two envelopes, a tone and a room."""

from __future__ import annotations

import math

import numpy as np

from vidgen.errors import VidgenError
from vidgen.sfx import RATE, _filtered, _tone
from vidgen.sound_track import _checked_sound, _sample_count
from vidgen.studio.effects import Reverb, reverb

#: Seconds over which a strike's end goes to 0, so that it stops without a click.
_STRIKE_FADE = 0.01
#: The low-pass (Hz) of a room's reverberation, and the gain that makes up for what it takes from white noise.
_ROOM_TONE, _ROOM_GAIN = 5000.0, 2.2


def band_pass(samples: np.ndarray, low: float | None = None, high: float | None = None) -> np.ndarray:
    """``samples`` (``(n,)`` or ``(n, 2)``) without what lies below ``low`` and above ``high`` Hz (12 dB per octave); leave
    one out to cut on one side only. A Butterworth filter of order 2 that starts from silence: scipy's
    ``sosfilt(butter(2, ...))``, so nothing sounds before its cause."""
    sound = _checked_sound("band_pass", samples)
    edges = [edge for edge in (low, high) if edge is not None]
    if not edges or edges != sorted(set(edges)) or not all(0 < edge < RATE / 2 for edge in edges):
        raise VidgenError(f"band_pass: give low, high or both in Hz, above 0 and below {RATE // 2}, low below high; not low={low}, high={high}")
    bottom, top = (None if edge is None else math.tan(math.pi * edge / RATE) for edge in (low, high))

    def response(freqs: np.ndarray) -> np.ndarray:
        s = 1j * np.tan(np.pi * freqs / RATE)
        if bottom is None:
            passed, stopped = np.full_like(s, top), s
        elif top is None:
            passed, stopped = s, np.full_like(s, bottom)
        else:
            passed, stopped = (top - bottom) * s, s**2 + bottom * top
        return passed**2 / (stopped**2 + math.sqrt(2) * stopped * passed + passed**2)

    # silence for the filter's ringing to die in: the FFT would bring it back in at the start
    width = edges[0] if len(edges) == 1 else min(edges[0], edges[1] - edges[0])
    padding = np.zeros(round(min(10 / width, 30.0) * RATE))
    filtered = [_filtered(np.concatenate([column, padding]), response)[: len(sound)] for column in np.atleast_2d(sound.T)]
    return np.stack(filtered, axis=1).reshape(sound.shape)


def strike_envelope(seconds: float, rate: float, attack: float = 0.002) -> np.ndarray:
    """The loudness of something struck, ``(n,)``: up to 1 within ``attack`` seconds, then falling as ``exp(-rate * t)``
    (``rate=7``: by 60 dB in a second, ``rate=70``: in a tenth), the last 10 ms down to 0."""
    count = _sample_count("strike_envelope", seconds)
    if not (rate >= 0 and attack >= 0):
        raise VidgenError(f"strike_envelope: rate and attack must be 0 or more, not {rate:g} and {attack:g}")
    t = np.arange(count) / RATE
    rise = np.minimum(1, t / attack) if attack else 1.0
    return rise * np.exp(-rate * t) * np.minimum(1, t[::-1] / _STRIKE_FADE)


def swell_envelope(seconds: float, peak: float = 0.5) -> np.ndarray:
    """The loudness of something that comes and goes, ``(n,)``: from 0 to 1 at ``peak`` (a share of the length) and back
    to 0, both sides curved (squared). ``swell_envelope(...) ** 0.5`` has straight sides, a power above 1 is narrower."""
    count = _sample_count("swell_envelope", seconds)
    if not 0 < peak < 1:
        raise VidgenError(f"swell_envelope: peak is a share of the length between 0 and 1, not {peak:g}")
    return np.interp(np.linspace(0, 1, count), [0, peak, 1], [0, 1, 0]) ** 2


def sine_tone(frequency: float | np.ndarray, seconds: float) -> np.ndarray:
    """A sine ``(n,)`` with peaks of 1. ``frequency`` in Hz is a number or a curve: a list or an array of any length, spread
    evenly over the sound (``[400, 90]`` slides down)."""
    count = _sample_count("sine_tone", seconds)
    curve = np.asarray(frequency, dtype=float)
    if curve.ndim > 1 or not curve.size or not np.all(np.abs(curve) <= RATE / 2):
        raise VidgenError(f"sine_tone: frequency is a number or a list of numbers in Hz, up to {RATE // 2}, not {frequency!r}")
    if curve.size not in (1, count):
        curve = np.interp(np.linspace(0, 1, count), np.linspace(0, 1, curve.size), curve)
    return np.sin(_tone(curve, count))


def add_room(samples: np.ndarray, seconds: float, wet: float) -> np.ndarray:
    """``samples`` (``(n,)`` or ``(n, 2)``) in a room that rings for ``seconds`` (0.3 a small one, 1.2 a hall), and so that
    much longer. ``wet`` is how loud the room is beside the sound itself (0.1 a little air, 0.5 far away), measured with a
    click or white noise: a sound between 300 and 4000 Hz rings about twice as loud, a deep or very high one less. The
    same call gives the same samples; the two sides of a stereo sound ring differently."""
    sound = _checked_sound("add_room", samples)
    count = _sample_count("add_room", seconds)
    if not (math.isfinite(wet) and wet >= 0):
        raise VidgenError(f"add_room: wet must be 0 or more, not {wet:g}")
    columns = np.atleast_2d(sound.T).T
    dry = np.concatenate([columns, np.zeros((count, columns.shape[1]))])
    # at least 1 ms: the reverb of one sample is silence, which has no level to set
    room = Reverb(size=max(seconds, 0.001), mix=_ROOM_GAIN * wet, tone=_ROOM_TONE, predelay=0.0)
    return reverb(dry, room, wrap=False, seed="add_room", fast=True).reshape(-1, *sound.shape[1:])


__all__ = ["add_room", "band_pass", "sine_tone", "strike_envelope", "swell_envelope"]
