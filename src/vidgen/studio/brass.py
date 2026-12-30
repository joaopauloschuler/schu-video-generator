"""Brass for score files: a solo trumpet, a horn and a low brass section, as data for the player of
blown instruments (:mod:`vidgen.studio.winds`).

- **The spectrum follows the level.** A brass tube radiates little below its bell's cutoff and,
  above it, the harder it is blown the more harmonics it has: :func:`spectrum` is that curve for
  a brightness ``b``, which follows the level of the note (the "blare").
- **Fixed body resonances** (formants) that do not move with the pitch.
- **Breath**: a little band noise around twice the cutoff, most of it in the first 50 ms.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from vidgen.studio.additive import Phrase, harmonic_count, remembered
from vidgen.studio.winds import Air, Tube, wind_note

#: Played softly, harmonic ``h`` is weaker by ``h ** -(_SOFT_TILT * (1 - brightness))``.
_SOFT_TILT = 1.2


@dataclass(frozen=True)
class Body(Tube):
    """One brass instrument's tube: ``cutoff`` (Hz, where the bell stops reflecting: the top of
    the spectrum's hump), ``formants`` (``(Hz, dB, width in octaves)`` resonances), the roll-off
    above the cutoff in powers of the frequency when played softly (``soft``) and at full
    brightness (``loud``), ``scoop`` (cents the attack starts flat)."""

    cutoff: float
    formants: tuple[tuple[float, float, float], ...]
    soft: float
    loud: float
    scoop: float
    seed: ClassVar[str] = "brass"

    def spectrum(self, freq: float, brightness: float, s: Mapping[str, float]) -> np.ndarray:
        return spectrum(self, freq, brightness, s.get("mute", 0.0))

    def air(self, freq: float) -> tuple[Air, ...]:
        return (Air(2 * self.cutoff, 0.9, 9000.0, 0.012, 0.5, 2.0, 0.05),)


#: A B-flat trumpet, a horn in F, a tenor trombone and a tuba.
TRUMPET = Body(1250.0, ((1300.0, 4.0, 0.35), (2600.0, 3.0, 0.3)), 4.2, 1.5, 28.0)
HORN = Body(480.0, ((360.0, 3.0, 0.45), (780.0, 2.0, 0.4), (2100.0, -3.0, 0.5)), 4.6, 1.7, 36.0)
TROMBONE = Body(620.0, ((540.0, 3.0, 0.4), (1400.0, 2.5, 0.4)), 4.2, 1.4, 22.0)
TUBA = Body(300.0, ((230.0, 3.0, 0.5), (480.0, 1.5, 0.4)), 4.6, 2.0, 18.0)


def spectrum(body: Body, freq: float, brightness: float, mute: float = 0.0) -> np.ndarray:
    """The amplitudes of the harmonics of a note of ``freq`` Hz (all under 16 kHz) for
    ``brightness`` 0 (pianissimo: the lips move like a sine, so each harmonic is weaker than the
    one before, and little passes the cutoff) to 1 (fortissimo: every harmonic up to the cutoff
    as strong as the tube lets it be, and a slow roll-off above; over 1 brassier still).
    ``mute`` 0 to 1: a straight mute (the lows thinned, a nasal peak near 2 kHz)."""
    b = float(brightness)
    number = np.arange(1, harmonic_count(freq * 1.03) + 1, dtype=float)
    freqs = freq * number
    power = max(body.soft * (body.loud / body.soft) ** b, 1.0)
    top = body.cutoff * 2 ** (0.5 * (b - 0.5))
    gain = number ** (-_SOFT_TILT * max(1 - b, 0.0)) / np.sqrt(1 + (body.cutoff / freqs) ** 2) / np.sqrt(1 + (freqs / top) ** (2 * power))
    db = np.zeros_like(freqs)
    for center, level, width in body.formants:
        db += level * np.exp(-0.5 * (np.log2(freqs / center) / width) ** 2)
    if mute > 0:
        db += mute * (-10 * np.log10(1 + (1500.0 / freqs) ** 3) + 7 * np.exp(-0.5 * (np.log2(freqs / 2200.0) / 0.35) ** 2) - 3)
    # nothing near the Nyquist frequency: the last harmonics fade out over the top 2 kHz
    fade = np.clip((16000.0 - freqs) / 2000.0, 0.0, 1.0)
    return gain * 10 ** (db / 20) * fade


@remembered
def trumpet_note(freq: float, n: int, s: Mapping[str, float], seed: str, phrase: Phrase = ()) -> np.ndarray:
    return wind_note(TRUMPET, freq, n, s, seed, phrase=phrase)


@remembered
def horn_note(freq: float, n: int, s: Mapping[str, float], seed: str, phrase: Phrase = ()) -> np.ndarray:
    return wind_note(HORN, freq, n, s, seed, phrase=phrase)


@remembered
def low_brass_note(freq: float, n: int, s: Mapping[str, float], seed: str, phrase: Phrase = ()) -> np.ndarray:
    return wind_note(TROMBONE, freq, n, s, seed, below=TUBA, phrase=phrase)
