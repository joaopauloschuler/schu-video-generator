"""A stereo track that a project's own script fills with sounds at chosen seconds and saves as a WAV file
(``music: {source: assets/soundtrack.wav, level: file}`` plays it): :class:`SoundTrack`,
:func:`decode_audio`, :func:`band_noise` and :func:`ambience_bed`."""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from vidgen import sfx
from vidgen.ambience import AMBIENCE_BEDS, BEDS, LoopSource
from vidgen.errors import VidgenError
from vidgen.music import _circular_add
from vidgen.sfx import RATE, _circular_filtered, _highpass, _lowpass, stereo, write_wav

if TYPE_CHECKING:
    from vidgen.studio.instruments import Instrument
    from vidgen.studio.render import PlacedNote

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
        self._parts: Counter[str] = Counter()   # how often each instrument was played: every part has players of its own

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
        start = round(at * RATE)
        if not self.loop:
            sound = sound[: max(len(self.samples) - start, 0)]
        _circular_add(self.samples, start, sound)

    def play(self, instrument: str, notes: Iterable[tuple[Any, ...]], db: float = -20.0, pan: float = 0.0, reverb: Any = None,
             settings: Mapping[str, Any] | None = None) -> None:
        """Play ``notes`` on an instrument of score files (``vidgen music patches`` lists them) as one part. A note is
        ``(at, length, pitch)`` or ``(at, length, pitch, loudness)``: seconds, a name (``"G2"``) or MIDI number, and 1 to
        127 (80: normal) or a mark (``"p"``, ``"ff"``), which changes the tone too where a score file's would; a drum's hit is
        ``(at, length)`` or ``(at, length, None, loudness)``; on a drum kit (``"kit"``) the hit's name stands in the
        pitch's place, ``(at, length, "hat", 80)`` (or its General MIDI drum key, 42). Notes may overlap and come in any order.
        ``db`` is the whole part's loudness while it plays, in LUFS (its silences do not count). ``pan``, ``reverb``
        (``0.2``, or ``{"mix": 0.2, "size": 2.5}``) and ``settings`` are those of a score file's track."""
        from vidgen.studio.instruments import find_instrument

        try:
            found = find_instrument(instrument)
            placed = [self._note(note, k, found) for k, note in enumerate(notes)]
            if not (isinstance(db, Real) and math.isfinite(db)):
                raise VidgenError(f"db is the part's loudness in LUFS, such as -20, not {db!r}")
            size = len(self.samples)
            warnings: list[str] = []
            if self.loop:
                placed = [replace(note, start=note.start % size) for note in placed]
            else:   # nothing is made for the time after the track: seconds given in milliseconds must not fill the memory
                late = [note.start / RATE for note in placed if note.start >= size]
                if late:
                    warnings.append(f"{len(late)} of {len(placed)} notes start after the end of the track ({size / RATE:g} s) and are left out; "
                                    f"the last at {max(late):g} s")
                placed = [replace(note, length=min(note.length, size - note.start + RATE)) for note in placed if note.start < size]
            if placed:
                warnings += self.play_placed(found, placed, db, pan, reverb, settings)
        except VidgenError as error:
            raise VidgenError(f"SoundTrack.play: {error}") from None
        for warning in warnings:
            log.warning("SoundTrack.play: %s: %s", found.name, warning)

    def play_placed(self, instrument: Instrument, placed: Sequence[PlacedNote], db: float, pan: float = 0.0, reverb: Any = None,
                    settings: Mapping[str, Any] | None = None) -> list[str]:
        """:meth:`play` for notes that are checked already, one or more; returns the warnings about them."""
        from vidgen.loudness import integrated_loudness
        from vidgen.studio.render import render_placed_notes

        warnings: list[str] = []
        self._parts[instrument.name] += 1
        start, sound = render_placed_notes(instrument, placed, settings, pan, reverb, f"{instrument.name}{self._parts[instrument.name]}", warnings)
        if not self.loop:
            start, sound = max(start, 0), sound[max(-start, 0) : max(len(self.samples) - start, 0)]
        peak = float(np.abs(sound).max()) if len(sound) else 0.0
        if peak == 0:
            return warnings   # it all lies outside the track
        sound = sound / peak   # so that no part is too quiet to be measured
        # with silence around it: a loudness is measured in windows of 400 ms, and a hit is shorter
        level = integrated_loudness(np.pad(sound, ((round(0.4 * RATE),) * 2, (0, 0))))
        _circular_add(self.samples, start, sound * 10 ** ((db - level) / 20))
        return warnings

    def _note(self, note: tuple[Any, ...], k: int, instrument: Instrument) -> PlacedNote:
        """Note ``k`` of :meth:`play`, checked."""
        from vidgen.studio.kit import hit_name
        from vidgen.studio.patterns import note_dynamic
        from vidgen.studio.render import PlacedNote
        from vidgen.studio.score_file import read_note

        drum = instrument.kind == "drum" and not instrument.hits
        shape = "(at, length), or (at, length, None, loudness), for a drum" if drum else "(at, length, pitch) or (at, length, pitch, loudness)"
        if instrument.hits:
            shape = '(at, length, hit) or (at, length, hit, loudness), such as (1.5, 0.1, "hat", 80), for a drum kit'
        try:
            at, length, *rest = note
            pitch, loudness = (*rest, *(None, 80)[len(rest) :])
            if not (isinstance(at, Real) and isinstance(length, Real) and math.isfinite(at) and math.isfinite(length)) or (pitch is None) != drum:
                raise ValueError
        except (TypeError, ValueError):
            raise VidgenError(f"notes[{k}]: a note is {shape}, not {note!r}") from None
        if at < 0 and not self.loop:
            raise VidgenError(f"notes[{k}]: a note cannot start before the track, at {at:g} s (SoundTrack(..., loop=True) counts from the end)")
        if length <= 0:
            raise VidgenError(f"notes[{k}]: the length must be more than 0 seconds, not {length:g}")
        if self.loop and length > len(self.samples) / RATE + 60:
            raise VidgenError(f"notes[{k}]: a note of {length:g} s on a loop of {len(self.samples) / RATE:g} s (lengths are in seconds)")
        try:
            return PlacedNote(round(at * RATE), max(round(length * RATE), 1), hit_name(pitch) if instrument.hits else None if drum else read_note(pitch), note_dynamic(loudness))
        except VidgenError as error:
            raise VidgenError(f"notes[{k}]: {error}") from None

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
    white = np.random.default_rng(seed).standard_normal(length)
    noise = _circular_filtered(white, lambda f: _highpass(f, low) * _lowpass(f, high))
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
