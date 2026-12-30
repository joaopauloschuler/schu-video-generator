"""The drum kit of score files and scripts: every hit by name (``kick``, ``snare``, ``hat``, ``crash``...)
or by its General MIDI key, in four kinds.

A hit is data (:class:`Hit`): bands of noise that each die at their own speed, the tones of its head, wood or
metal, and for the large cymbals the plate of :func:`~vidgen.studio.percussion.clanged`. No samples.
"""

from __future__ import annotations

import difflib
import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from numbers import Integral
from typing import Any

import numpy as np

from vidgen.errors import VidgenError
from vidgen.sfx import RATE, loudness, pan_gains
from vidgen.studio.additive import raised_cosine, seeded, turns
from vidgen.studio.percussion import _dying, clanged, noise_bands


@dataclass(frozen=True)
class Hit:
    """One hit of the kit. ``keys``: its General MIDI drum keys; ``level``: its loudness in dB against the kick;
    ``pan``: its place, -1 left to 1 right, heard from in front of the kit. Its sound: ``noise``, the
    bands of :func:`~vidgen.studio.percussion.noise_bands`; ``tones``: ``(Hz, dB, seconds to fall by 60 dB)``, their
    levels as RMS like the noise's; ``drop``: semitones the tones start sharp and the seconds they take to settle;
    ``rise``: seconds of its start; ``again``: further strokes, ``(seconds later, dB)`` (the hands of a clap);
    ``plate``: a cymbal's plate, ``(size, mallet, decay)`` of :func:`~vidgen.studio.percussion.clanged`, at 0 dB.
    ``modes``: metal, its noise is this many frequencies (the same number: the same piece of metal).
    ``stopped_by``: the hits that end its ring."""

    words: str
    keys: tuple[int, ...]
    level: float
    pan: float = 0.0
    noise: tuple[tuple[float, float, float], ...] = ()
    tones: tuple[tuple[float, float, float], ...] = ()
    drop: tuple[float, float] = (0.0, 0.01)
    rise: float = 0.0005
    again: tuple[tuple[float, float], ...] = ()
    plate: tuple[float, float, float] | None = None
    modes: int = 0
    stopped_by: tuple[str, ...] = ()


def _stroke(hit: Hit, rng: np.random.Generator, tilt: float, decay: float) -> np.ndarray:
    """One stroke of ``hit``, mono."""
    parts = [np.zeros(1)]
    if hit.noise:
        modes = seeded("metal", hit.modes).uniform(150, 18000, hit.modes) if hit.modes else None
        parts.append(noise_bands(rng, [(hz, level + rng.uniform(-0.6, 0.6), seconds * decay) for hz, level, seconds in hit.noise], tilt, modes))
    if hit.tones:
        n = int(max(seconds for *_, seconds in hit.tones) * decay * RATE)
        semitones, settles = hit.drop
        turns = np.cumsum(2 ** (semitones / 12 * np.exp(-np.arange(n) / (settles * RATE)))) / RATE
        tones = np.zeros(n)
        for hz, level, seconds in hit.tones:
            size = int(seconds * decay * RATE)
            gain = math.sqrt(2) * 10 ** ((level + rng.uniform(-0.6, 0.6) + tilt * math.log2(hz / 1000)) / 20)
            tones[:size] += gain * np.sin(2 * np.pi * hz * (1 + rng.uniform(-0.003, 0.003)) * turns[:size]) * _dying(size, seconds * decay)
        parts.append(tones)
    out = np.zeros(max(map(len, parts)))
    for part in parts:
        out[: len(part)] += part
    return out * raised_cosine(len(out), int(hit.rise * RATE))


def _tom(words: str, key: int, hz: float, level: float, pan: float) -> Hit:
    """A tom tuned to ``hz``: the six are one drum in six sizes."""
    return Hit(words, (key,), level, pan, drop=(2.5, 0.05), tones=((hz, 0, 1.3), (1.6 * hz, -9, 0.5), (2.2 * hz, -14, 0.35)),
        noise=((125, -13, 0.8), (250, -11, 0.4), (500, -13, 0.3), (1000, -11, 0.22), (2000, -11, 0.16), (4000, -9, 0.1), (8000, -14, 0.08)))


#: The acoustic kit: the hits by name, in catalogue order. Their numbers were measured against recorded kits.
_ACOUSTIC: dict[str, Hit] = {
    "kick": Hit("the bass drum", (35, 36), 0, 0,
        noise=((125, -11.3, 0.33), (250, -21.4, 0.34), (500, -20.3, 0.09), (1000, -29.3, 0.19), (2000, -16.2, 0.096), (4000, -16.5, 0.074)),
        tones=((48, 0, 0.23),), drop=(14, 0.013)),
    "snare": Hit("the snare drum", (38, 40), 2, 0,
        noise=((125, -11, 0.05), (250, -12.3, 0.18), (500, -12.3, 0.23), (1000, -18.3, 0.24), (2000, -21.2, 0.29), (4000, -20.5, 0.57), (8000, -26.4, 0.58)),
        tones=((205, 0, 0.23), (325, -11.1, 0.011)), drop=(2, 0.01), rise=0.002),
    "side_stick": Hit("the stick laid on the snare drum and knocked on its rim", (37,), -2.5, 0,
        noise=((250, -0.8, 0.028), (500, -15.2, 0.26), (1000, 0, 0.16), (2000, -3.6, 0.2), (4000, -1.1, 0.19), (8000, -8.7, 0.22), (14000, -24, 0.18)),
        tones=((1290, -14.3, 0.5), (2110, -5.9, 0.071), (3050, -5.9, 0.074)), rise=0.002),
    "hat": Hit("the hi-hat, closed", (42,), -9, 0.25,
        noise=((250, -12.1, 0.14), (500, -16.6, 0.31), (1000, -14.8, 0.24), (2000, -16, 0.28), (3000, -9.1, 0.22), (4500, -5.3, 0.29), (6500, -5.5, 0.27), (9500, -3.5, 0.27), (14000, 0, 0.26)),
        modes=700),
    "pedal_hat": Hit("the hi-hat closed with the foot", (44,), -11, 0.25,
        noise=((250, -1, 0.14), (500, -12.5, 0.29), (1000, -12.4, 0.23), (2000, -10.1, 0.24), (3000, -12.2, 0.22), (4500, -7.2, 0.26), (6500, -5.6, 0.25), (9500, -3.9, 0.25), (14000, 0, 0.23)),
        rise=0.002, modes=700),
    "open_hat": Hit("the hi-hat, open; a closed one stops it", (46,), -4, 0.25,
        noise=((125, -15.6, 0.52), (250, -15.2, 0.33), (500, -5.7, 2.0), (1000, -11.9, 2.7), (2000, -7.2, 3.2), (3000, -11.1, 3.0), (4500, -2.6, 3.1), (6500, -1.6, 1.4), (9500, -1.6, 3.0), (14000, 0, 1.7)),
        modes=700, stopped_by=("hat", "pedal_hat")),
    "low_floor_tom": _tom("the lowest tom", 41, 68, 3, -0.4),
    "floor_tom": _tom("a floor tom", 43, 80, 3.5, -0.3),
    "low_tom": _tom("a low tom", 45, 93, 2, -0.12),
    "mid_tom": _tom("a middle tom", 47, 110, 3, 0.05),
    "high_mid_tom": _tom("a higher tom", 48, 132, 3.5, 0.2),
    "high_tom": _tom("the highest tom", 50, 165, 1.5, 0.32),
    "crash": Hit("a crash cymbal", (49, 52, 57), 3.5, 0.3, plate=(1.0, 0.7, 0.75)),
    "splash": Hit("a small, short crash", (55,), 0, -0.12,
        noise=((250, -26.9, 1.7), (500, -34.3, 0.04), (1000, -10.9, 1.9), (2000, -6.2, 0.56), (3500, -7.5, 1.5), (5500, -3.9, 1.8), (8500, 0, 1.3), (14000, -13.2, 1.2)),
        modes=600),
    "ride": Hit("the ride cymbal, with the tip of the stick", (51, 59), -7, -0.3,
        noise=((250, -31.7, 3.2), (500, -17.4, 3.8), (1000, -17.1, 2.9), (2000, -17.1, 3.7), (3000, -9.2, 2.5), (4500, -13.8, 3.2), (6500, -10.4, 1.5), (9500, 0, 0.54), (14000, -3.3, 0.2)),
        tones=((2139, -20.7, 1.1), (3560, -18.7, 0.7), (4717, -19.7, 1.2), (6334, -22.7, 1.2)), modes=400),
    "ride_bell": Hit("the bell of the ride cymbal", (53,), -3, -0.3,
        noise=((500, -21.8, 2.2), (1000, -21.8, 2.9), (2000, -12, 2.3), (4000, -6.4, 2.0), (8000, 0, 0.49), (14000, -7.8, 0.1)),
        tones=((1658, -9.2, 3.4), (2741, -4.9, 1.4), (2862, -5.5, 3.2), (3132, -9.4, 2.9), (4196, -9.2, 2.2), (7204, -11.5, 1.2)), modes=400),
    "clap": Hit("a hand clap", (39,), 1, -0.08,
        noise=((250, -13.4, 0.094), (500, -8.8, 0.41), (1000, -2.6, 0.33), (1500, -1.9, 0.34), (2200, 0, 0.23), (3500, -5.8, 0.33), (6000, -7.2, 0.36), (11000, -15, 0.3)),
        rise=0.002, again=((0.01, -2), (0.021, 1))),
    "tambourine": Hit("a tambourine", (54,), 1.5, 0.15,
        noise=((1000, -27.6, 1.2), (2000, -27.5, 1.0), (3000, -26.9, 0.61), (4500, -13.8, 0.27), (6500, -3.5, 0.52), (9500, -5, 0.54), (14000, -12.9, 0.3)),
        tones=((5400, -6.1, 0.7), (11600, 0, 0.39)), again=((0.022, -3),), modes=600),
    "cowbell": Hit("a cowbell", (56,), -3, 0.2,
        noise=((500, -9.4, 0.082), (1000, -18.8, 0.49), (2000, -10.2, 0.37), (4000, -8.3, 0.2), (8000, -10.5, 0.16)),
        tones=((501, 0, 0.33), (1389, -8.8, 0.21), (1545, -8.2, 0.34), (2234, -6.9, 0.041), (3178, -9.6, 0.19), (4192, -16.1, 0.36))),
    "shaker": Hit("a shaker", (82,), -1.5, 0.35,
        noise=((2000, -30.2, 0.18), (3000, -24.1, 0.13), (4500, -19.6, 0.15), (6500, -6.8, 0.13), (9500, -2.7, 0.15), (14000, 0, 0.099)),
        rise=0.04),
    "maracas": Hit("a pair of maracas", (70,), -5, -0.35,
        noise=((1000, -24.1, 0.12), (4500, -16, 0.096), (6500, -5.3, 0.13), (9500, 0, 0.12), (14000, -0.9, 0.12)), rise=0.03),
    "cabasa": Hit("a cabasa: beads on a cylinder", (69,), -2.5, -0.35,
        noise=((2000, -28.7, 0.18), (3000, -20.4, 0.12), (4500, -6.6, 0.12), (6500, -4.4, 0.14), (9500, 0, 0.11), (14000, -4, 0.12)), rise=0.04),
    "claves": Hit("two hardwood sticks", (75,), 0, 0.3, noise=((2000, -19.8, 0.023), (4000, -26.8, 0.081), (8000, -25, 0.077)),
        tones=((2140, 0, 0.077), (5200, -14.7, 0.017)), rise=0.001),
    "high_woodblock": Hit("a small woodblock", (76,), -5, 0.35,
        noise=((1000, -31, 0.084), (2000, -24, 0.012), (4000, -8.4, 0.05), (8000, -18.5, 0.05)),
        tones=((821, 0, 0.091), (1791, -13, 0.058), (2256, -8.7, 0.075))),
    "low_woodblock": Hit("a larger woodblock", (77,), -4, 0.35,
        noise=((500, -9.2, 0.034), (2000, -11.2, 0.064), (4000, -4.7, 0.04), (8000, -18.4, 0.024)),
        tones=((616, 0, 0.12), (1342, -11.7, 0.072), (1689, -7.1, 0.068))),
    "high_agogo": Hit("the higher of two agogo bells", (67,), -4.5, -0.3,
        noise=((2000, -19.4, 0.2), (4000, -14.8, 0.17), (8000, -3.8, 0.047), (14000, -26.1, 0.22)),
        tones=((1396, 0, 0.24), (3320, -8.1, 0.18), (4544, -13.1, 0.29), (5877, -2, 0.25), (9097, -1.7, 0.17), (9671, -6.2, 0.23))),
    "low_agogo": Hit("the lower of two agogo bells", (68,), -3.5, -0.3,
        noise=((1000, -18.2, 0.026), (2000, -17.6, 0.21), (4000, -10.7, 0.34), (8000, -9.4, 0.033)),
        tones=((1046, -0.7, 0.27), (2487, -9.1, 0.18), (3404, -14, 0.2), (4403, -5.2, 0.3), (6815, -4.8, 0.26), (7245, 0, 0.26))),
    "muted_cuica": Hit("a cuica, a squeaking friction drum, muted", (78,), 1, -0.25,
        noise=((700, -9.5, 0.15), (1400, -8.8, 0.078), (2800, -31.6, 0.94)), tones=((722, 0, 0.36), (1290, -14, 0.39)), rise=0.03),
    "open_cuica": Hit("the same, open and lower", (79,), 2, -0.25,
        noise=((250, -6.7, 0.54), (500, -14.9, 0.6), (1000, -23.5, 1.4), (2000, -25.2, 1.0)),
        tones=((498, 0, 0.58), (775, -13.3, 0.66), (1408, -9, 0.058)), rise=0.03),
    "muted_surdo": Hit("a surdo, the big samba drum, muted", (86,), -1, -0.15,
        noise=((125, -5, 0.31), (250, 0, 0.23), (500, -12.9, 0.38), (1000, -8.6, 0.2), (2000, -12.6, 0.19), (4000, -19.1, 0.23)),
        tones=((90, -1.9, 0.84), (287, -1.5, 0.3)), rise=0.001),
    "surdo": Hit("a surdo, ringing", (87,), 5, -0.15,
        noise=((62, -29, 0.059), (125, -2.6, 0.22), (250, -7.7, 0.095), (500, -17.1, 0.64), (1000, -13.6, 0.11), (2000, -17.3, 0.19), (4000, -18.7, 0.14)),
        tones=((87, 0, 1.4), (140, -14.3, 0.89), (288, -16.9, 0.81)), stopped_by=("muted_surdo",)),
    "short_whistle": Hit("a samba whistle, short", (71,), 1, 0.3, noise=((2300, -10, 0.05), (4000, -26, 0.3), (7000, -20, 0.25), (12000, -26, 0.3)),
        tones=((2143, -7, 0.2), (2256, 0, 0.2), (2366, -2, 0.2), (2483, -4, 0.2), (7330, -18, 0.2)), rise=0.009),
    "long_whistle": Hit("a samba whistle, long", (72,), 3.5, 0.3,
        noise=((1000, -30, 0.6), (2100, -22, 0.9), (4000, -24, 0.9), (7000, -22, 0.8), (12000, -24, 0.7)),
        tones=((1907, -7, 0.9), (2008, 0, 0.9), (2108, -2, 0.9), (2208, -4, 0.9), (6523, -17, 0.7)), rise=0.009),
}
#: A round kick that rings: the jazz and the brush kit's.
_ROUND_KICK = replace(
    _ACOUSTIC["kick"], level=2.5,
    noise=((62, 0, 0.082), (125, -11.1, 0.48), (250, -24.6, 0.67), (500, -16.1, 0.23), (1000, -28.1, 0.069), (2000, -24.7, 0.18)),
    tones=((56, -3.6, 0.45),), drop=(5, 0.02),
)

#: The kinds of kit: the hits that differ from the acoustic kit's.
_KINDS: dict[str, dict[str, Hit]] = {
    "acoustic": {},
    "jazz": {
        "kick": _ROUND_KICK,
        "snare": replace(_ACOUSTIC["snare"], level=0),
    },
    "brushes": {
        "kick": _ROUND_KICK,
        "snare": replace(_ACOUSTIC["snare"], level=-7.5,
        noise=((125, -20, 0.24), (250, 0, 0.19), (500, -3.9, 0.24), (1000, -8.1, 0.24), (2000, -6.1, 0.23), (4000, -0.3, 0.22), (8000, -8, 0.19), (14000, -21.4, 0.12)),
        tones=((305, -7.4, 0.34),), rise=0.001),
    },
    "orchestral": {
        "kick": replace(_ACOUSTIC["kick"], level=4.5,
        noise=((62, -4.4, 0.94), (125, 0, 0.96), (250, -15.6, 1.7), (500, -11.1, 0.87), (1000, -16.8, 0.72), (2000, -21.4, 0.66)),
        tones=((43, -1.1, 2.6),), drop=(1, 0.03)),
        "snare": replace(_ACOUSTIC["snare"], level=-0.5,
        noise=((125, -26.3, 0.31), (250, 0, 0.2), (500, -17.7, 0.56), (1000, -19.9, 0.41), (2000, -14.8, 0.36), (4000, -13.1, 0.43), (8000, -16.2, 0.44), (14000, -27.1, 0.26)),
        tones=((230, -10.8, 0.52), (530, -20.8, 0.53)), rise=0.001),
        "crash": replace(_ACOUSTIC["crash"], plate=(0.9, 0.7, 1.0)),
    },
}

#: The kit's hits by name, in catalogue order.
HIT_NAMES = tuple(_ACOUSTIC)
KIT_KINDS = tuple(_KINDS)
_BY_KEY = {key: name for name, hit in _ACOUSTIC.items() for key in hit.keys}
#: The settings that move some hits up or down in the kit (dB), and those hits.
_LEVELS = {"kick": ("kick",), "cymbals": ("hat", "pedal_hat", "open_hat", "crash", "splash", "ride", "ride_bell")}
#: How many ways a hit is played: no two in a row are the same samples.
_TAKES = 6
#: Seconds in which a closing hat stops an open one.
_STOP = 0.03
#: dB per octave between `brightness` 0 and 1.
_TILT = 12.0
#: The loudness (LUFS) of a kick at 0 dB.
_KICK_LOUDNESS = -12.0
#: Nothing sounds below this (Hz): a slow push no speaker plays, which only takes headroom.
_LOWEST = 28.0


def hit_name(hit: Any) -> str:
    """The kit's hit called ``hit``, or the one of a General MIDI drum key (42: ``hat``); a :class:`VidgenError`
    with the nearest name for another."""
    if isinstance(hit, Integral) and not isinstance(hit, bool):
        if int(hit) in _BY_KEY:
            return _BY_KEY[int(hit)]
        known = ", ".join(f"{key} {name}" for key, name in sorted(_BY_KEY.items()))
        raise VidgenError(f"the kit has no hit for the General MIDI drum key {hit} (keys: {known})")
    word = str(hit).lower().replace(" ", "_").replace("-", "_")
    if word in _ACOUSTIC:
        return word
    near = near_hits(word)
    hint = f"; did you mean {' or '.join(repr(name) for name in near)}?" if near else ""
    raise VidgenError(f"unknown hit {hit!r}{hint} (hits: {', '.join(HIT_NAMES)})")


def near_hits(word: str) -> list[str]:
    """The hits that ``word``, which is none, may mean (``tom``: three of them; ``crash_cymbal``: ``crash``)."""
    if len(word) < 3:
        return []
    return ([name for name in HIT_NAMES if word in name][:3] or [name for name in HIT_NAMES if name in word][-1:]
            or difflib.get_close_matches(word, HIT_NAMES, n=1))


def stopped_by(name: str) -> tuple[str, ...]:
    """The hits that end the ring of ``name``."""
    return _ACOUSTIC[name].stopped_by


def hit_catalog() -> dict[str, tuple[tuple[int, ...], str]]:
    """Every hit's General MIDI keys and what it is, in words."""
    return {name: (hit.keys, hit.words) for name, hit in _ACOUSTIC.items()}


def take_order(name: str, count: int) -> list[int]:
    """Which take each of ``count`` hits of ``name`` plays (:func:`~vidgen.studio.additive.turns`)."""
    return turns(count, _TAKES, "kit takes", name)


def _without_push(x: np.ndarray) -> np.ndarray:
    """``x`` (``(n, channels)``) without what is under :data:`_LOWEST`, 0.1 s longer; its start stays its start."""
    n = len(x) + RATE // 10
    f = 1j * np.fft.rfftfreq(n, 1 / RATE)[:, None] / _LOWEST
    return np.fft.irfft(np.fft.rfft(x, n, axis=0) * (f * f / (f * f + math.sqrt(2) * f + 1)), n, axis=0)


@lru_cache(maxsize=160)
def _hit_sound(kind: str, name: str, take: int, brightness: float, decay: float) -> np.ndarray:
    """A hit ringing out at its level in the kit, ``(n, 1)`` or stereo; read-only."""
    hit = _KINDS[kind].get(name) or _ACOUSTIC[name]
    rng = seeded("kit", kind, name, take)
    tilt = _TILT * (brightness - 0.5)
    strokes = [(0, 0.0, _stroke(hit, rng, tilt, decay))]
    strokes += [(int(later * RATE * rng.uniform(0.9, 1.1)), level, _stroke(hit, rng, tilt, decay)) for later, level in hit.again]
    out = np.zeros((max(first + len(sound) for first, _, sound in strokes), 1))
    for first, level, sound in strokes:
        out[first : first + len(sound)] += 10 ** (level / 20) * sound[:, None]
    if hit.plate is not None:
        size, mallet, ring = hit.plate
        plate = clanged("cymbal", round(size * (1 + 0.002 * (take - 2)), 4), round(min(max(mallet + brightness - 0.5, 0.0), 1.0), 1), ring * decay, 0.0)
        ringing = np.zeros((max(len(plate), len(out)), 2))
        ringing[: len(plate)] = plate
        ringing[: len(out)] += out
        out = ringing
    out = _without_push(out)
    # equally loud whatever its brightness: the level is the note's; the takes differ by up to 0.7 dB
    heard = loudness(np.broadcast_to(out[:RATE], (min(len(out), RATE), 2)))
    out *= 10 ** ((_KICK_LOUDNESS + hit.level + rng.uniform(-0.7, 0.7) - heard) / 20)
    out.setflags(write=False)
    return out


def kit_sound(s: Mapping[str, float], name: str, take: int = 0, stop: int | None = None) -> np.ndarray:
    """The hit ``name`` of the kit with settings ``s``, stereo; ``take``: which of its :data:`_TAKES` ways;
    ``stop``: the samples after which another hit ends its ring."""
    kind = KIT_KINDS[int(s["kind"])]
    sound = _hit_sound(kind, name, take, round(20 * s["brightness"]) / 20, s["decay"])
    if stop is not None and stop < len(sound):
        size = min(stop + int(_STOP * RATE), len(sound))
        sound = sound[:size] * (1 - raised_cosine(size, size - stop, stop))[:, None]
    db = sum(s[setting] for setting, hits in _LEVELS.items() if name in hits)
    return sound * (np.array(pan_gains(_ACOUSTIC[name].pan * s["width"])) * 10 ** (db / 20))
