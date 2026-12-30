"""One struck or plucked note from a table: its partials (pitch ratio, level, decay) and the noise of its
stroke, given at some keys of the instrument and interpolated between them.

The table is data (:class:`NoteTable`); :func:`table_note` plays it. The struck bars
(:mod:`vidgen.studio.mallets`), the plucked strings (:mod:`vidgen.studio.plucked`) and the pianos (:mod:`vidgen.studio.piano`) are such tables; any sound that is
struck or plucked and then left to ring can be one, played by :func:`rung_note`.
Two rows of the same ratio, a short and a long one, make a partial that dies in two stages (a piano's)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from vidgen.sfx import RATE, loudness
from vidgen.studio.additive import HIGHEST_PARTIAL, harmonic_count, raised_cosine, seeded
from vidgen.studio.percussion import _DAMP, _cut, noise_bands

#: Partials fade out over this many Hz under :data:`~vidgen.studio.additive.HIGHEST_PARTIAL`, so a line that climbs loses them one by one, not with a step.
_FADE_HZ = 3000.0
#: The share of the lowest partial's level that is there before its resonator fills.
_UNFILLED = 0.3
#: A string's harmonics this many dB under its strongest are left out.
_UNHEARD = 75.0
#: dB the parts of the sound, and dB the whole, differ from stroke to stroke at most.
_SPREAD, _UNEVEN = 1.3, 0.5
#: Every note's loudness (LUFS), whatever its pitch and tone.
_LOUDNESS = -12.0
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
    :data:`_UNFILLED` of its level; empty: it is there at once.

    ``stiffness``: at each key how stiff the string is (harmonic ``h`` is sharp by ``sqrt(1 + stiffness * h * h)``). With it the
    table is a string's: every whole harmonic sounds, and the rows of ``partials`` are points of the curves (over the harmonics)
    of their levels and times. ``after``: at each key what is left of a string once its first, fast decay is over: ``(dB under
    the start, how many times longer it rings)``; every harmonic then dies in two stages."""

    keys: tuple[float, ...]
    partials: tuple[Row, ...]
    noise: tuple[Row, ...] = ()
    rise: tuple[float, ...] = (0.0005,)
    bloom: tuple[float, ...] = ()
    stiffness: tuple[float, ...] = ()
    after: tuple[tuple[float, float], ...] = ()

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
        partials = [row(*r) for r in self.partials]
        if self.stiffness:
            partials = _harmonics(partials, 440 * 2 ** ((pitch - 69) / 12), between(self.stiffness))
        if self.after:
            _, less, longer = row(0.0, self.after)
            quietest = max(level for _, level, _ in partials) - _UNHEARD
            partials += [(ratio, level + less, seconds * longer) for ratio, level, seconds in partials if level + less > quietest]
        return partials, [row(*r) for r in self.noise], between(rise), between(self.bloom) if self.bloom else 0.0


def _harmonics(points: Sequence[Part], freq: float, stiffness: float) -> list[Part]:
    """The harmonics of a string tuned to ``freq`` Hz, their levels and times read off the curves through ``points``."""
    number = np.arange(1, harmonic_count(freq) + 1)
    octaves, at = np.log2(number), [math.log2(place) for place, _, _ in points]
    levels = np.interp(octaves, at, [level for _, level, _ in points])
    seconds = 2 ** np.interp(octaves, at, [math.log2(seconds) for _, _, seconds in points])
    ratios = number * np.sqrt((1 + stiffness * number**2) / (1 + stiffness))
    return [(float(r), float(level), float(s)) for r, level, s in zip(ratios, levels, seconds) if level > levels.max() - _UNHEARD]


def _ringing(hz: float, seconds: float, longest: float = math.inf) -> np.ndarray:
    """``sin(2 pi hz t)`` falling by 60 dB in ``seconds`` and fading out over their last tenth, that long (or its first
    ``longest`` seconds). A block of the wave turned and shrunk once per block: a few multiplications a sample."""
    whole = max(int(seconds * RATE), 1)
    n = int(min(whole, longest * RATE))
    step = complex(-math.log(1000.0) / (seconds * RATE), 2 * math.pi * hz / RATE)
    wave = np.exp(step * np.arange(_BLOCK))
    turn = np.exp(step * _BLOCK * np.arange(-(-n // _BLOCK)))[:, None]
    tone = (turn.real * wave.imag + turn.imag * wave.real).ravel()[:n]
    tail = max(whole // 10, 1)
    if n > whole - tail:
        tone[whole - tail :] *= np.linspace(1.0, 0.0, tail)[: n - whole + tail]
    return tone


def table_note(freq: float, partials: Sequence[Part], noise: Sequence[Part], rise: float, bloom: float, rng: np.random.Generator, tilt: float = 0.0, decay: float = 1.0,
               spread: float = 0.0, longest: float = math.inf) -> np.ndarray:
    """The note ``freq`` (Hz) of a table's parts (:meth:`NoteTable.at`), ringing out: mono. ``tilt``: dB per octave above
    the note added to the partials and the noise above it (under 0: darker); ``decay`` times the partials' ring; ``spread``: how many dB
    the parts above the lowest partial differ from stroke to stroke; ``longest``: seconds after which the partials need not be made. The levels are RMS at the start; nothing is made above
    :data:`~vidgen.studio.additive.HIGHEST_PARTIAL`."""
    sounds = [np.zeros(1)]
    for k, (ratio, level, seconds) in enumerate(partials):
        room = (HIGHEST_PARTIAL - ratio * freq) / _FADE_HZ
        if room <= 0:
            continue
        level += tilt * math.log2(ratio) + (rng.uniform(-spread, spread) if k else 0.0)
        tone = math.sqrt(2) * min(room, 1.0) * 10 ** (level / 20) * _ringing(ratio * freq, seconds * decay, longest)
        if bloom and not k:
            tone *= 1 - (1 - _UNFILLED) * np.exp(-np.arange(len(tone)) / (bloom * RATE))
        sounds.append(tone)
    if noise:
        sounds.append(noise_bands(rng, [(hz, level + tilt * max(math.log2(hz / freq), 0.0) + rng.uniform(-spread, spread), seconds) for hz, level, seconds in noise]))
    out = np.zeros(max(map(len, sounds)))
    for sound in sounds:
        out[: len(sound)] += sound
    return out * raised_cosine(len(out), max(int(rise * RATE), 1))


def rung_note(table: NoteTable, freq: float, n: int, seed: str, tilt: float = 0.0, softer: float = 1.0, decay: float = 1.0,
              damp: float = _DAMP) -> np.ndarray:
    """One stroke of an instrument made of ``table`` at ``freq`` Hz, ringing for ``n`` samples and then damped: mono, every
    pitch as loud. ``tilt``, ``decay``: as :func:`table_note`; ``softer``: how many times longer than usual the stroke takes;
    ``seed``: the instrument, the note and which stroke (each differs a little from the others); ``damp``: the last seconds of
    ``n``, over which it is damped."""
    return _cut(_rung(table, freq, 2.0 ** max(math.floor(math.log2(n / RATE)) + 1, 0), seed, tilt, softer, decay), n, damp)


@lru_cache(maxsize=96)
def _rung(table: NoteTable, freq: float, longest: float, seed: str, tilt: float, softer: float, decay: float) -> np.ndarray:
    """:func:`rung_note` for ``longest`` seconds (1 or more), undamped; read-only."""
    rng = seeded(seed)
    partials, noise, rise, bloom = table.at(69 + 12 * math.log2(freq / 440))
    sound = table_note(freq, partials, noise, rise * softer, bloom, rng, tilt, decay, _SPREAD, longest)
    sound *= 10 ** ((_LOUDNESS + rng.uniform(-_UNEVEN, _UNEVEN) - loudness(sound[:RATE])) / 20)
    sound.setflags(write=False)
    return sound
