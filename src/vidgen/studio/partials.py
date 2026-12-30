"""One struck or plucked note from a table: its partials (pitch ratio, level, decay) and the noise of its
stroke, given at some keys of the instrument and interpolated between them.

The table is data (:class:`NoteTable`); :func:`table_note` plays it. The struck bars
(:mod:`vidgen.studio.mallets`) are such tables; any sound that is struck or plucked and then left to ring can be one.
Two rows of the same ratio, a short and a long one, make a partial that dies in two stages (a piano's)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from vidgen.sfx import RATE
from vidgen.studio.additive import HIGHEST_PARTIAL, raised_cosine
from vidgen.studio.percussion import _dying, noise_bands

#: Partials fade out over this many Hz under :data:`~vidgen.studio.additive.HIGHEST_PARTIAL`, so a line that climbs loses them one by one, not with a step.
_FADE_HZ = 3000.0
#: The share of the lowest partial's level that is there before its resonator fills.
_UNFILLED = 0.3
#: Samples per block of :func:`_ringing`.
_BLOCK = 256

#: ``(pitch ratio or Hz, dB, seconds to fall by 60 dB)``.
Part = tuple[float, float, float]
#: The same over the keyboard: ``(pitch ratio or Hz, ((dB, seconds) at each key of the table))``.
Row = tuple[float, tuple[tuple[float, float], ...]]


@dataclass(frozen=True)
class NoteTable:
    """What an instrument's notes are made of, at ``keys`` (MIDI numbers, from low to high). ``partials``: per partial its
    pitch ratio to the note, then its level in dB and the seconds it takes to fall by 60 dB at each key. ``noise``: the
    stroke's, the same per frequency in Hz (:func:`~vidgen.studio.percussion.noise_bands`). ``rise``: seconds of the start at each key.
    ``bloom``: at each key the seconds in which the lowest partial fills its resonator (a marimba's tube, a body): it starts at
    :data:`_UNFILLED` of its level; empty: it is there at once."""

    keys: tuple[float, ...]
    partials: tuple[Row, ...]
    noise: tuple[Row, ...] = ()
    rise: tuple[float, ...] = (0.0005,)
    bloom: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        for place, values in self.partials + self.noise:
            if len(values) != len(self.keys):
                raise ValueError(f"row {place:g} has {len(values)} values for {len(self.keys)} keys")

    def at(self, pitch: float) -> tuple[list[Part], list[Part], float, float]:
        """The partials, the noise, the rise and the bloom of the note ``pitch`` (MIDI): levels interpolated in dB, times in octaves;
        beyond the outer keys theirs."""

        def between(values: Sequence[float]) -> float:
            return float(np.interp(pitch, self.keys, values))

        def row(place: float, values: tuple[tuple[float, float], ...]) -> Part:
            return place, between([level for level, _ in values]), 2 ** between([math.log2(seconds) for _, seconds in values])

        rise = self.rise if len(self.rise) > 1 else self.rise * len(self.keys)
        return [row(*r) for r in self.partials], [row(*r) for r in self.noise], between(rise), between(self.bloom) if self.bloom else 0.0


def _ringing(hz: float, seconds: float) -> np.ndarray:
    """``sin(2 pi hz t)`` falling by 60 dB in ``seconds``, that long. A block of the wave turned and shrunk once per block:
    a few multiplications a sample."""
    n = max(int(seconds * RATE), 1)
    step = complex(0.0, 2 * math.pi * hz / RATE)
    wave = np.exp(step * np.arange(_BLOCK))
    turn = np.exp(step * _BLOCK * np.arange(-(-n // _BLOCK)))[:, None]
    return (turn.real * wave.imag + turn.imag * wave.real).ravel()[:n] * _dying(n, seconds)


def table_note(freq: float, partials: Sequence[Part], noise: Sequence[Part], rise: float, bloom: float, rng: np.random.Generator, tilt: float = 0.0, decay: float = 1.0,
               spread: float = 0.0) -> np.ndarray:
    """The note ``freq`` (Hz) of a table's parts (:meth:`NoteTable.at`), ringing out: mono. ``tilt``: dB per octave above
    the note added to the partials and the noise above it (under 0: darker); ``decay`` times the partials' ring; ``spread``: how many dB
    the parts above the lowest partial differ from stroke to stroke. The levels are RMS at the start; nothing is made above
    :data:`~vidgen.studio.additive.HIGHEST_PARTIAL`."""
    sounds = [np.zeros(1)]
    for k, (ratio, level, seconds) in enumerate(partials):
        room = (HIGHEST_PARTIAL - ratio * freq) / _FADE_HZ
        if room <= 0:
            continue
        level += tilt * math.log2(ratio) + (rng.uniform(-spread, spread) if k else 0.0)
        tone = math.sqrt(2) * min(room, 1.0) * 10 ** (level / 20) * _ringing(ratio * freq, seconds * decay)
        if bloom and not k:
            tone *= 1 - (1 - _UNFILLED) * np.exp(-np.arange(len(tone)) / (bloom * RATE))
        sounds.append(tone)
    if noise:
        sounds.append(noise_bands(rng, [(hz, level + tilt * max(math.log2(hz / freq), 0.0) + rng.uniform(-spread, spread), seconds) for hz, level, seconds in noise]))
    out = np.zeros(max(map(len, sounds)))
    for sound in sounds:
        out[: len(sound)] += sound
    return out * raised_cosine(len(out), max(int(rise * RATE), 1))
