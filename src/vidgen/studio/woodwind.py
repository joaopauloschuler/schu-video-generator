"""Woodwinds of score files and scripts, one instrument in kinds: clarinet, oboe, bassoon, alto saxophone, flute,
piccolo, recorder, pan flute, ocarina and a human whistle; and two boxes of reeds blown by bellows, the accordion and the
reed organ (harmonium). Each kind is data (:class:`Wood`) for the player of blown
instruments (:mod:`vidgen.studio.winds`), which the brass share: how strong each harmonic is at some keys of its range,
its breath, how it speaks and what its vibrato does. The harmonics were fitted to recorded notes at the table's keys,
as near as possible to two free General MIDI sets at once (GeneralUser GS and FluidR3); no sample of them is in here.

What names a kind: a clarinet's tube is closed at one end, so its low notes have hardly any second and fourth
harmonic, and they come in above its break; the strong harmonics of oboe, bassoon and saxophone lie at the same
frequencies whatever the note; a flute, and even more an ocarina or a whistle, is nearly a sine with air around it,
and its vibrato is made by the breath, so the level swings with the pitch; a bellows reed keeps its pitch and speaks at once. Between two keys of a table every harmonic
is interpolated, so a line has no step where the registers change."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property

import numpy as np

from vidgen.studio.additive import HIGHEST_PARTIAL, Phrase, harmonic_count, loudness, remembered
from vidgen.studio.winds import Air, Tube, wind_note

#: Harmonics fade out over this many Hz under :data:`~vidgen.studio.additive.HIGHEST_PARTIAL`, so a line that climbs loses them with no step.
_FADE_HZ = 3000.0


@dataclass(frozen=True)
class Wood(Tube):
    """A woodwind: at each of ``keys`` (MIDI numbers, from low to high) the level in dB of the harmonics numbered in
    ``harmonics`` (:data:`_HARMONICS` as far as the row goes; those between two are interpolated, those above the last
    fall on as they did up to it), at ``brightness`` 0.5. ``tilt``: dB per octave above the note between ``brightness``
    0 and 1. ``airs``: its breath. The rest as in :class:`~vidgen.studio.winds.Tube`."""

    keys: tuple[float, ...]
    harmonics: tuple[tuple[float, ...], ...]
    airs: tuple[Air, ...]
    tilt: float
    scoop: float
    pulse: float
    wander: float = 0.35
    accent: float = 0.1

    def __post_init__(self) -> None:
        if len(self.harmonics) != len(self.keys):
            raise ValueError(f"{len(self.harmonics)} rows of harmonics for {len(self.keys)} keys")

    @cached_property
    def _table(self) -> np.ndarray:
        """The level in dB of harmonic 1, 2, 3, ... (columns) at each key (rows)."""
        top = harmonic_count(440 * 2 ** ((self.keys[0] - 24 - 69) / 12))
        octaves = np.log2(np.arange(1, top + 1))
        rows = []
        for row in self.harmonics:
            known = np.log2(_HARMONICS[: len(row)])
            fall = min((row[-1] - row[-3]) / (known[-1] - known[-3]), -6.0)
            rows.append(np.interp(octaves, known, row) + fall * np.maximum(octaves - known[-1], 0.0))
        return np.array(rows)

    def spectrum(self, freq: float, brightness: float, s: Mapping[str, float]) -> np.ndarray:
        number = np.arange(1, min(harmonic_count(freq * 1.03), self._table.shape[1]) + 1)
        place = float(np.interp(69 + 12 * np.log2(freq / 440), self.keys, np.arange(len(self.keys))))
        low = min(int(place), len(self.keys) - 2)
        db = self._table[low, : len(number)] * (low + 1 - place) + self._table[low + 1, : len(number)] * (place - low)
        room = np.clip((HIGHEST_PARTIAL - freq * number) / _FADE_HZ, 0.0, 1.0)
        return 10 ** ((db + self.tilt * (brightness - 0.5) * np.log2(number)) / 20) * room

    def size(self, amplitudes: np.ndarray, freq: float, s: Mapping[str, float]) -> float:
        return loudness(amplitudes, freq)

    def air(self, freq: float) -> tuple[Air, ...]:
        return self.airs


#: The harmonics a row of :class:`Wood` gives the level of.
_HARMONICS = (1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 24, 32)

#: The kinds by name, in catalogue order.
WOODWINDS: dict[str, Wood] = {
    "clarinet": Wood(
        keys=(50, 56, 62, 68, 74, 80, 86),
        harmonics=(
            (0, -35, -5.9, -40, -6.5, -37, -1.2, -17.6, -16.6, -20, -18.8, -25, -36, -49),
            (0, -37, -8.7, -36, -6.6, -31, -4.9, -21, -14.3, -18.1, -25, -33, -46, -56),
            (0, -41, -5.7, -27, -4, -22, -7.4, -16.5, -15.3, -25, -41, -46, -55, -57),
            (0, -30, -3.5, -17.5, -4.1, -14.8, -13.3, -15.6, -29, -40, -53, -54, -56, -56),
            (-0.4, -12.9, 0, -6.5, -7.1, -18.6, -25, -27, -43, -51, -53, -51, -54),
            (0, -9.2, -1.7, -13.5, -27, -31, -42, -52, -55, -56, -56),
            (0, -6.1, -2.6, -18.2, -37, -39, -47, -56, -56, -56),
        ),
        airs=(Air(2500.0, 0.8, 8000.0, 0.003, 1.0, 5.0, 0.04),),
        tilt=12.0, scoop=8.0, pulse=0.05,
    ),
    "oboe": Wood(
        keys=(58, 64, 70, 76, 82, 88),
        harmonics=(
            (-7.8, -7.5, -5.7, 0, -3.7, -14.7, -18.3, -19.8, -21, -26, -41, -48, -55, -57),
            (-9.9, -3.4, 0, -2.3, -11.6, -14.4, -20, -19.4, -24, -34, -44, -53, -54, -57),
            (-9.9, -1.3, 0, -16, -19.6, -17.4, -24, -34, -40, -48, -54, -57, -56, -57),
            (-10, 0, -14.9, -22, -27, -27, -36, -46, -51, -58, -60, -60),
            (-6.1, 0, -12.9, -19.8, -33, -40, -46, -57, -56, -59, -60),
            (-7, 0, -13.8, -21, -36, -46, -52, -60, -60),
        ),
        airs=(Air(2000.0, 0.9, 8000.0, 0.007, 1.0, 2.0, 0.04),),
        tilt=10.0, scoop=12.0, pulse=0.12,
    ),
    "bassoon": Wood(
        keys=(34, 40, 46, 52, 58, 64, 70),
        harmonics=(
            (-10, -9.5, -8.2, -2.1, -8.7, 0, -0.4, -0.2, -7.5, -13.6, -13.6, -18.6, -29, -37),
            (-11.7, -13.7, -7.6, -1.4, -3.2, 0, -6, -6, -14.2, -21, -17.8, -28, -39, -49),
            (-16.5, -13.3, -5.1, 0, -5, -12.7, -16.6, -13.9, -19.5, -26, -33, -46, -49, -54),
            (-23, -7.2, 0, -6.8, -19.9, -18.1, -21, -20, -29, -39, -48, -50, -50, -57),
            (-16.9, 0, -3.9, -14.2, -21, -21, -29, -30, -38, -47, -51, -53, -55, -57),
            (-8.6, 0, -12.2, -15.5, -23, -25, -34, -42, -46, -48, -52, -58, -59, -60),
            (-1.4, 0, -11.9, -22, -29, -31, -44, -42, -45, -51, -54, -57, -57, -59),
        ),
        airs=(Air(700.0, 1.0, 6000.0, 0.006, 1.0, 4.0, 0.03),),
        tilt=12.0, scoop=12.0, pulse=0.12,
    ),
    "alto_sax": Wood(
        keys=(49, 55, 61, 67, 73, 79),
        harmonics=(
            (-4.8, -0.5, -5.9, 0, -3, -6.9, -4.4, -7.9, -10.5, -15, -13, -16.5, -25, -30),
            (-2.5, -1.5, -0.7, 0, -7.2, -12.4, -11.2, -12.2, -13.3, -13.4, -18, -23, -31, -36),
            (0, -3.2, -8.3, -7.3, -8.5, -15.9, -13.9, -13.2, -16.4, -22, -29, -35, -45, -50),
            (0, -3.7, -9.7, -8.9, -12.5, -15.5, -16.8, -20, -29, -33, -43, -49, -56, -57),
            (0, -6.5, -6.5, -3.6, -13.7, -17.8, -27, -26, -32, -42, -52, -56, -58),
            (0, -6.3, -4.3, -5.9, -23, -20, -28, -30, -37, -49, -55, -58),
        ),
        airs=(Air(2000.0, 1.0, 9000.0, 0.018, 1.0, 1.5, 0.05),),
        tilt=11.0, scoop=20.0, pulse=0.08,
    ),
    "flute": Wood(
        keys=(60, 66, 72, 78, 84, 90, 96),
        harmonics=(
            (-1.3, 0, -8.9, -13, -14.4, -17.2, -22, -22, -35, -39, -48, -54, -57, -58),
            (0, -1, -8.6, -11.1, -13.9, -25, -31, -27, -39, -44, -52, -57, -57, -58),
            (0, -6.7, -11.7, -19.7, -26, -35, -39, -39, -47, -51, -57, -58, -59),
            (0, -11.5, -19.2, -30, -32, -41, -43, -47, -52, -55, -59, -60),
            (0, -21, -26, -39, -44, -47, -51, -52, -54, -58),
            (0, -28, -31, -43, -54, -50, -55, -56, -59),
            (0, -28, -32, -42, -52, -51, -59),
        ),
        airs=(Air(1800.0, 1.0, 8000.0, 0.02, 1.0, 1.0, 0.07), Air(2.0, 0.25, 9000.0, 0.012, 0.3, 3.0, 0.04, tuned=True),),
        tilt=12.0, scoop=18.0, pulse=0.1,
    ),
    "piccolo": Wood(
        keys=(74, 80, 86, 92, 98, 104),
        harmonics=(
            (0, -25, -15.5, -29, -28, -44, -46, -52, -53, -57, -60, -62, -62),
            (0, -25, -18.5, -30, -29, -48, -48, -53, -55, -60, -61),
            (0, -21, -24, -36, -35, -47, -49, -52, -57, -61),
            (0, -26, -27, -39, -42, -50, -52, -55),
            (0, -22, -30, -46, -44, -58),
            (0, -21, -31, -50),
        ),
        airs=(Air(3500.0, 0.9, 11000.0, 0.016, 1.0, 1.5, 0.05),),
        tilt=9.0, scoop=14.0, pulse=0.1,
    ),
    "recorder": Wood(
        keys=(60, 66, 72, 78, 84, 90, 96),
        harmonics=(
            (0, -19.1, -19.1, -32, -34, -38, -35, -35, -43, -49, -58, -62, -62, -62),
            (0, -20, -19.4, -32, -33, -38, -34, -35, -43, -49, -57, -61, -62, -62),
            (0, -24, -19.7, -34, -31, -37, -33, -38, -43, -51, -57, -59, -62),
            (0, -25, -20, -38, -31, -41, -41, -51, -52, -57, -60, -61),
            (0, -36, -30, -44, -35, -49, -50, -57, -57, -59),
            (0, -38, -34, -47, -39, -55, -54, -60, -60),
            (0, -39, -35, -49, -42, -58, -57),
        ),
        airs=(Air(2500.0, 1.0, 9000.0, 0.011, 1.0, 0.8, 0.05), Air(3.0, 0.2, 9000.0, 0.012, 0.2, 3.0, 0.025, tuned=True),),
        tilt=6.0, scoop=15.0, pulse=0.05,
    ),
    "pan_flute": Wood(
        keys=(60, 66, 72, 78, 84, 90, 96),
        harmonics=(
            (0, -32, -15.3, -34, -22, -33, -30, -37, -39, -45, -53, -58, -60, -62),
            (0, -32, -15.3, -34, -22, -33, -30, -37, -39, -46, -54, -58, -60, -62),
            (0, -33, -15.5, -34, -22, -34, -30, -39, -40, -48, -56, -58, -60),
            (0, -34, -15.9, -35, -23, -35, -31, -41, -42, -51, -57, -59),
            (0, -34, -16.2, -36, -24, -37, -33, -44, -46, -53),
            (0, -35, -16.8, -38, -26, -41, -38, -48, -49),
            (0, -35, -17.5, -41, -30, -46, -45),
        ),
        airs=(Air(4000.0, 0.9, 11000.0, 0.03, 1.0, 1.0, 0.06), Air(3.0, 0.2, 11000.0, 0.02, 0.3, 4.0, 0.04, tuned=True),),
        tilt=12.0, scoop=25.0, pulse=0.3,
    ),
    "ocarina": Wood(
        keys=(60, 66, 72, 78, 84, 90),
        harmonics=(
            (0, -49, -19.9, -48, -40, -49, -43, -54, -56, -57, -60, -62, -62, -62),
            (0, -50, -21, -48, -40, -50, -43, -55, -57, -57, -61, -62, -62, -62),
            (0, -48, -24, -52, -44, -55, -47, -59, -58, -60, -62, -62, -62),
            (0, -46, -29, -60, -43, -60, -50, -61, -59, -61, -62, -62),
            (0, -44, -30, -61, -42, -60, -51, -62, -60, -62),
            (0, -39, -27, -55, -38, -60, -54, -62, -59),
        ),
        airs=(Air(2500.0, 1.0, 8000.0, 0.01, 1.0, 1.5, 0.03),),
        tilt=6.0, scoop=20.0, pulse=0.08,
    ),
    "whistle": Wood(
        keys=(60, 96),
        harmonics=(
            (0, -62, -62, -62),
            (0, -62, -62, -62),
        ),
        airs=(Air(1.0, 0.35, 8000.0, 0.003, 1.0, 0.5, 0.1, tuned=True), Air(4000.0, 0.8, 9000.0, 0.0015, 1.0, 1.0, 0.1),),
        tilt=4.0, scoop=45.0, pulse=0.02,
    ),
    "accordion": Wood(
        keys=(41, 50, 59, 68, 77, 86, 95),
        harmonics=(
            (-4.2, -3, 0, -5.3, -8.7, -5.9, -9.6, -10.4, -13.6, -22, -16.8, -22, -29, -34),
            (-5, -4, 0, -6.4, -9, -5.7, -10.5, -10.7, -15.5, -23, -17.6, -24, -30, -35),
            (-4.6, -1.9, 0, -7.7, -7.4, -3.5, -10.1, -8.3, -17.2, -22, -18.5, -24, -30, -34),
            (0, -0.5, -0.1, -7.9, -10.4, -4.8, -11.4, -11.2, -15.8, -21, -23, -30, -33, -38),
            (0, -4.4, -4.3, -10.8, -15.2, -10.7, -18, -21, -22, -31, -31, -39),
            (0, -9.9, -4.4, -11.9, -15.8, -12.7, -25, -25, -27, -37),
            (0, -9.8, -1.6, -13.7, -20, -17.2, -26),
        ),
        airs=(Air(2000.0, 1.0, 8000.0, 0.002, 1.0, 2.0, 0.03),),
        tilt=8.0, scoop=3.0, pulse=0.0, wander=0.3, accent=0.05,
    ),
    "reed_organ": Wood(
        keys=(36, 44, 52, 60, 68, 76, 84, 92),
        harmonics=(
            (-5.7, 0, -2.3, -12.1, -8.6, -4.7, -16.8, -12, -16.1, -30, -23, -37, -34, -48),
            (-5.6, 0, -1.9, -12.6, -8.3, -4.8, -16.9, -12.5, -16.4, -32, -26, -39, -37, -49),
            (-5, 0, -2, -12.7, -7.7, -5.7, -18, -14.9, -19.1, -35, -29, -41, -37, -49),
            (-4, 0, -3.9, -12.2, -9.1, -11.3, -23, -22, -25, -38, -34, -45, -43, -51),
            (0, -1.3, -3, -14.7, -15.8, -14.7, -25, -25, -27, -37, -34, -44, -42, -48),
            (0, -3, -9.3, -21, -21, -21, -31, -29, -30, -39, -34, -44),
            (0, -3.5, -15.4, -26, -23, -24, -33, -31, -31, -36),
            (0, -3.5, -13.7, -26, -25, -25, -34, -30),
        ),
        airs=(Air(2000.0, 1.0, 8000.0, 0.002, 1.0, 2.0, 0.03),),
        tilt=8.0, scoop=3.0, pulse=0.0, wander=0.3, accent=0.05,
    ),
}
WOODWIND_KINDS = tuple(WOODWINDS)


@remembered
def woodwind_note(freq: float, n: int, s: Mapping[str, float], seed: str, phrase: Phrase = ()) -> np.ndarray:
    """A note of the kind ``s["kind"]`` (see :func:`~vidgen.studio.winds.wind_note`)."""
    return wind_note(WOODWINDS[WOODWIND_KINDS[int(s["kind"])]], freq, n, s, seed, phrase=phrase)
