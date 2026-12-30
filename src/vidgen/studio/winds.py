"""The player of a blown instrument, for every wind of score files: the brass
(:mod:`vidgen.studio.brass`) and the woodwinds (:mod:`vidgen.studio.woodwind`) are data for it (:class:`Tube`).

- **The spectrum follows the level.** A note cross-fades between a few spectra along ``b(t) =
  brightness * level(t) ** 1.6``, so the upper harmonics arrive after the fundamental in the attack,
  a slow attack is a swell that opens, and the release darkens as it dies.
- **The pitch**: it starts a little flat and slides up in about 35 ms; a solo voice's
  vibrato begins only after the note has settled; the pitch drifts by a cent or two.
- **A section** is several players: each a few cents off, entering a few milliseconds apart,
  spread from left to right.
- **Breath**: bands of noise, held and in the attack (:class:`Air`).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from vidgen.sfx import RATE
from vidgen.studio.additive import (
    Phrase,
    band_noise,
    levelled,
    phase_cycles,
    phrase_pitch,
    phrase_tone,
    raised_cosine,
    read_tables,
    seeded,
    wavetables,
)

#: Tables a note cross-fades between, from brightness 0 to its highest.
_LEVELS = 8
#: The exponent of ``level`` in the brightness: above 1, so harmonics lag behind the fundamental.
_BLARE = 1.6
#: Seconds the pitch scoop takes to come within a third of its start.
_SCOOP_SECONDS = 0.035
#: Vibrato: the default speed (Hz) and seconds before it begins (the settings ``vibrato_speed`` and
#: ``vibrato_delay``), and the seconds over which it grows.
VIBRATO_HZ, VIBRATO_DELAY, VIBRATO_GROWS = 5.3, 0.28, 0.45
#: The most dB a vibrato moves the level (:attr:`Tube.pulse`), so a deep one stays a pulse of the breath.
_PULSE_MOST = 3.0
#: A tube that doubles a note an octave lower does so down to this (Hz); under it, in unison.
_LOWEST_DOUBLE = 27.0
#: An attack at or under this many seconds is tongued hard: a short accent at its start.
_TONGUED = 0.12


@dataclass(frozen=True)
class Air:
    """A band of breath noise around ``center`` Hz (``tuned``: times the note's pitch), ``width`` octaves (sigma) wide,
    nothing much above ``lowpass`` Hz. Its RMS (the tone's is about 1) is ``level`` times ``held``, and in the attack
    ``start`` more, dying by a factor e in ``dies`` seconds."""

    center: float
    width: float
    lowpass: float
    level: float
    held: float
    start: float
    dies: float
    tuned: bool = False


class Tube:
    """What :func:`wind_note` needs to know of an instrument: its data and its :meth:`spectrum`."""

    #: The first part of the seed of its notes.
    seed: ClassVar[str] = "wind"
    #: Cents the attack starts flat.
    scoop: float
    #: How much of itself a hard tongued attack overshoots.
    accent: float = 0.25
    #: dB the level swings with each cent of vibrato (a flute's vibrato is made by the breath), and dB it wanders slowly.
    pulse: float = 0.0
    wander: float = 0.0

    def spectrum(self, freq: float, brightness: float, s: Mapping[str, float]) -> np.ndarray:
        """The amplitudes of the harmonics of ``freq`` Hz at ``brightness`` (0 soft to 1 loud, or more)."""
        raise NotImplementedError

    def size(self, amplitudes: np.ndarray, freq: float, s: Mapping[str, float]) -> float:
        """How loud a spectrum is: notes are set to the same value of it. Here its RMS."""
        return math.sqrt(0.5 * float(np.sum(amplitudes**2)))

    def air(self, freq: float) -> tuple[Air, ...]:
        """The breath in a note of ``freq`` Hz."""
        raise NotImplementedError


def _level(n: int, held: int, attack: float, offset: int, accent: float) -> np.ndarray:
    """A player's loudness over the note, 0 to about 1: silent for ``offset`` samples, a
    raised-cosine rise over ``attack`` seconds (a hard tongued attack overshoots by up to
    ``accent`` for a tenth of a second), held, then a raised-cosine fall from sample ``held`` to
    the end."""
    rise = raised_cosine(n, int(attack * RATE), offset)
    hardness = float(np.clip(1 - attack / _TONGUED, 0.0, 1.0))
    if hardness > 0:
        rise *= 1 + accent * hardness * np.exp(-np.maximum(np.arange(n) - offset, 0) / (0.09 * RATE))
    return rise * (1 - raised_cosine(n, n - held, held))


def _cents(n: int, tube: Tube, s: Mapping[str, float], detune: float, rng: np.random.Generator, offset: int) -> tuple[np.ndarray, np.ndarray]:
    """A player's pitch over the note in cents around the written note: the player's ``detune``,
    the scoop into the note, a slow drift of about 2 cents, and the vibrato after its delay; and what that vibrato and a
    slow wandering add to the level, in dB."""
    t = (np.arange(n) - offset) / RATE
    cents = detune - tube.scoop * np.where(t >= 0, np.exp(-np.maximum(t, 0.0) / _SCOOP_SECONDS), 0.0)
    for depth in (1.4, 0.9):
        cents += depth * np.sin(2 * np.pi * (rng.uniform(0.4, 2.4) * t + rng.uniform()))
    db = np.zeros(n)
    if s["vibrato"] > 0:
        grown = np.clip((t - s.get("vibrato_delay", VIBRATO_DELAY)) / VIBRATO_GROWS, 0.0, 1.0)
        wave = s["vibrato"] * grown * np.sin(2 * np.pi * (s.get("vibrato_speed", VIBRATO_HZ) * t + rng.uniform()))
        cents += wave
        db += _PULSE_MOST * np.tanh(tube.pulse * wave / _PULSE_MOST)
    if tube.wander > 0:
        for speed in (rng.uniform(0.3, 0.8), rng.uniform(1.1, 2.3)):
            db += 0.5 * tube.wander * np.sin(2 * np.pi * (speed * t + rng.uniform()))
    return cents, db


def _player(tube: Tube, freq: float, n: int, held: int, s: Mapping[str, float], detune: float, offset: int, start: float, rng: np.random.Generator,
            phrase: Phrase = ()) -> np.ndarray:
    """One player's note from the point ``start`` of its wave (in cycles): mono, the sustained
    part at :meth:`Tube.size` 1 whatever the pitch and brightness. ``phrase``: the further notes it is slurred
    to (``freq`` is the first): the pitch glides to each, the level, the vibrato and the wave go
    on; every note has the spectrum of its own pitch."""
    cents, db = _cents(n, tube, s, detune, rng, offset)
    level = _level(n, held, s["attack"], offset, tube.accent) * 10 ** (db / 20)
    brightness = s["brightness"] * level**_BLARE
    highest = max(float(brightness.max()), 1e-3)
    levels = np.linspace(0.0, highest, _LEVELS)
    row = brightness * ((_LEVELS - 1) / highest)
    # the held note's spectrum as the tables give it (between two of them), for its RMS
    k = min(int(s["brightness"] / highest * (_LEVELS - 1)), _LEVELS - 2)
    share = s["brightness"] / highest * (_LEVELS - 1) - k
    if not phrase:
        spectra = np.stack([tube.spectrum(freq, b, s) for b in levels])
        tone = read_tables(wavetables(spectra), phase_cycles(freq * 2 ** (cents / 1200), n, start), row)
        steady = (1 - share) * spectra[k] + share * spectra[k + 1]
        return tone * level / tube.size(steady, freq, s)
    phase = phase_cycles(freq * 2 ** (cents / 1200 + phrase_pitch(n, phrase, offset) / 12), n, start)

    def voiced(semitones: float, first: int, last: int) -> np.ndarray:
        hz = freq * 2 ** (semitones / 12)
        spectra = np.stack([tube.spectrum(hz, b, s) for b in levels])
        steady = (1 - share) * spectra[k] + share * spectra[k + 1]
        return read_tables(wavetables(spectra), phase[first:last], row[first:last]) / tube.size(steady, hz, s)

    return phrase_tone(n, phrase, offset, voiced) * level


def _breath(tube: Tube, freq: float, n: int, held: int, s: Mapping[str, float], rng: np.random.Generator) -> np.ndarray:
    """The air of a note: its bands of noise, loudest at the start."""
    t = np.arange(n) / RATE
    level = _level(n, held, min(s["attack"], 0.05), 0, tube.accent)
    out = np.zeros(n)
    for air in tube.air(freq):
        noise = band_noise(rng, n, air.center * freq if air.tuned else air.center, air.width, air.lowpass)
        out += air.level * s["breath"] * noise * level * (air.held + air.start * np.exp(-t / air.dies))
    return out


def wind_note(tube: Tube, freq: float, n: int, s: Mapping[str, float], seed: str, below: Tube | None = None, phrase: Phrase = ()) -> np.ndarray:
    """A note of a blown instrument of ``n`` samples (its last ``ring`` seconds are the release): mono for one
    player, stereo ``(n, 2)`` for a section (``players`` > 1) or when ``below`` doubles it an
    octave lower (the ``tuba`` setting's level). A section's level is evened out
    (:func:`~vidgen.studio.additive.levelled`). ``phrase``: the notes slurred to it
    (:data:`~vidgen.studio.additive.Phrase`). The same ``seed``, pitch, length, settings and
    phrase give the same samples."""
    held = max(n - max(int(s["ring"] * RATE), 1), 0)
    players = int(round(s.get("players", 1.0)))
    rng = seeded(tube.seed, seed, round(freq, 3))
    spread = np.linspace(-1.0, 1.0, players) if players > 1 else np.zeros(1)
    detunes = rng.permutation(spread) * s.get("detune", 0.0) + rng.uniform(-1.5, 1.5, players)
    late = rng.uniform(0.0, 0.028, players) * RATE if players > 1 else np.zeros(1)
    late -= late.min()
    doubled = below is not None and s.get("tuba", 0.0) > 0
    if players == 1 and not doubled:
        return _player(tube, freq, n, held, s, float(detunes[0]), 0, 0.0, rng, phrase) + _breath(tube, freq, n, held, s, rng)
    out = np.zeros((n, 2))
    players_power = np.zeros(n)
    for k in range(players):
        angle = (0.7 * spread[k] + 1) * math.pi / 4
        mono = _player(tube, freq, n, held, s, float(detunes[k]), int(late[k]), rng.uniform(), rng, phrase) / math.sqrt(players)
        out += mono[:, None] * (math.sqrt(2) * np.array([math.cos(angle), math.sin(angle)]))
        players_power += mono**2
    lowest = freq
    if doubled:
        assert below is not None
        lowest = freq / 2 if freq / 2 >= _LOWEST_DOUBLE else freq
        mono = s["tuba"] * _player(below, lowest, n, held, s, float(rng.uniform(-2, 2)), int(0.01 * RATE), rng.uniform(), rng, phrase)
        out += mono[:, None]
        players_power += mono**2
    out = levelled(out, players_power, lowest)
    return out + _breath(tube, freq, n, held, s, rng)[:, None]
