"""Playing a score file: every track's notes synthesised with its
instrument, the track's effects applied to its own sound, all summed, through the master filter
and set to :data:`vidgen.music.MUSIC_LEVEL`.

A loop is rendered circularly (a note, echo or reverb tail that runs past the end continues at
the start; filters are FFTs over the whole loop), so it repeats without a seam; a one-shot
(``loop: false``) keeps its tails after the last bar. Deterministic: the same score and seed
give the same samples.
"""

from __future__ import annotations

import bisect
import math
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import cycle
from typing import Any

import numpy as np

from vidgen.music import _add_panned, _circular_add, _finish, _hz, _level_gain, _pad_wave, _tone_filter, _xfade_window
from vidgen.sfx import RATE, _highpass, _lowpass
from vidgen.studio import effects as fx
from vidgen.studio.additive import Phrase, turns
from vidgen.studio.instruments import AIRY_HARMONICS, AIRY_WIDTH_CENTS, INSTRUMENTS, Instrument
from vidgen.studio.kit import stopped_by, take_order
from vidgen.studio.patterns import ACCENT_GAIN, Pattern, Step, accent_steps
from vidgen.studio.score_file import ChordSlot, MusicScore, Section, Track, TrackPart, placed_track
from vidgen.studio.theory import degree_interval, led_voicing, note_name, note_number

#: Seconds a one-shot keeps after its last bar for the notes' tails (cut where it falls silent).
TAIL_SECONDS = 8.0
#: Room before a one-shot's start for the first chord's cross-fade, seconds (longer fades are cut).
BEFORE_SECONDS = 1.6
#: Length of a pad's periodic wave (5.5 s): long enough not to be heard repeating.
PAD_TABLE = 2**18
#: The notes played: others are left out with a warning.
LOWEST_HZ, HIGHEST_HZ = 20.0, 12000.0
#: Expression. A note shorter than this takes the dynamic at its start; a
#: longer one follows a level that moves by at least :data:`SHAPED_DB` inside it.
SHAPED_SECONDS, SHAPED_DB = 0.25, 1.0
#: ``fp`` / ``sfz``: seconds the loud start is held and seconds it takes to fall to the level.
BURST_HOLD, BURST_FALL = 0.07, 0.18
#: The power of the way from the softest to the loudest tone of a note whose level moves: above
#: 1, so the upper harmonics come late in a crescendo, as they do when an instrument gets louder.
_TONE_CURVE = 1.5


@dataclass
class _Event:
    """A note or hit of one track: from ``start`` for ``length`` samples (its held steps);
    ``index``: its step in the bar; ``unit``: the length of its last step. ``levels``: per step
    it lasts, the step's start (samples from ``start``) and the dynamic in dB at its start and
    end; ``slurred``: the further notes of its slur, each with its start (samples from
    ``start``)."""

    start: int
    length: int
    step: Step
    gain: float
    index: int
    unit: int
    levels: list[tuple[int, float, float]] = field(default_factory=list)
    slurred: list[tuple[int, Step]] = field(default_factory=list)

    @property
    def plain(self) -> bool:
        """Whether no expressive mark touches it (it is played exactly as before Step 346)."""
        return not (self.slurred or self.step.changes or self.step.burst or any(a or b for _, a, b in self.levels))


class _Canvas:
    """A stereo buffer a piece (or one track) is summed into: circular for a loop, else linear
    with room before 0 (cut) and after the end (the tail)."""

    def __init__(self, score: MusicScore) -> None:
        self.wrap = score.loop
        self.before = 0 if self.wrap else int(BEFORE_SECONDS * RATE)
        size = score.samples if self.wrap else self.before + score.samples + int(TAIL_SECONDS * RATE)
        self.data = np.zeros((size, 2))

    def add(self, start: int, sound: np.ndarray, pan: float) -> None:
        """A mono or stereo ``sound`` at ``start`` (piece samples), ``pan`` -1 left to 1 right."""
        if sound.ndim == 2:
            self.add_stereo(start, sound * _pan_gains(pan))
        elif self.wrap:
            _add_panned(self.data, start, sound, pan)
        else:
            self.add_stereo(start, sound[:, None] * _pan_gains(pan))

    def add_stereo(self, start: int, sound: np.ndarray) -> None:
        if self.wrap:
            for c in range(2):
                _circular_add(self.data[:, c], start, sound[:, c])
            return
        at = start + self.before
        lo, hi = max(at, 0), min(at + len(sound), len(self.data))
        if hi > lo:
            self.data[lo:hi] += sound[lo - at : hi - at]

    def release(self) -> None:
        """Let go of the samples (summed elsewhere); the layout stays for :meth:`stretch`."""
        self.data = np.broadcast_to(np.zeros((1, 2)), self.data.shape)

    def stretch(self, piece: np.ndarray) -> np.ndarray:
        """A per-sample curve over the piece (``score.samples``) over this canvas's length: its
        first value before the start, its last after the end."""
        if self.wrap:
            return piece
        return np.concatenate([np.full(self.before, piece[0]), piece, np.full(len(self.data) - self.before - len(piece), piece[-1])])


def _db(volume_db: float) -> float:
    return 10 ** (volume_db / 20)


def _pan_gains(pan: float) -> np.ndarray:
    return np.array([1 - pan, 1 + pan])


def _events(score: MusicScore, section: Section, steps: Pattern, accent: tuple[int, ...] | None) -> list[_Event]:
    """The section's notes and hits from ``steps`` (repeated from the section's start)."""
    return _events_and_last(score, section, steps, accent, None)[0]


def _events_and_last(
    score: MusicScore, section: Section, steps: Pattern, accent: tuple[int, ...] | None, carry: _Event | None
) -> tuple[list[_Event], _Event | None]:
    """:func:`_events` and the note still sounding at the section's end (``None`` after a rest).
    ``carry``: the note sounding when the section starts (the section before's last); holds
    (``-``) before the section's first note or rest extend it."""
    events: list[_Event] = []
    current: _Event | None = carry
    for b in range(section.bars):
        bar_steps = steps[b % len(steps)]
        accents = accent_steps(accent, len(bar_steps)) if accent else None
        first = (section.first_bar + b) * score.bar
        for k, step in enumerate(bar_steps):
            t0, t1 = first + round(k * score.bar / len(bar_steps)), first + round((k + 1) * score.bar / len(bar_steps))
            if step.kind == "hold" or (step.slur and current is not None):
                if current is not None:
                    if step.slur:
                        current.slurred.append((current.length, step))
                    current.levels.append((current.length, step.level, step.level_end))
                    current.length += t1 - t0
                    current.unit = t1 - t0
                continue
            if step.kind == "rest":
                current = None
                continue
            gain = ACCENT_GAIN if accents is not None and k in accents and not step.marked else step.gain
            current = _Event(t0, t1 - t0, step, gain, k, t1 - t0, [(0, step.level, step.level_end)])
            events.append(current)
    return events, current


def _slot_at(section: Section, t: int) -> ChordSlot:
    starts = [s.start for s in section.chords]
    return section.chords[max(bisect.bisect_right(starts, t) - 1, 0)]


class _Voicer:
    """The pitches of a track's notes; chords voice-led from the previous one."""

    def __init__(self) -> None:
        self.previous: tuple[int, ...] | None = None
        self.voiced: tuple[ChordSlot, TrackPart, tuple[int, ...]] | None = None

    def chord(self, slot: ChordSlot, part: TrackPart) -> tuple[int, ...]:
        if slot.notes is not None:
            notes = slot.notes
        else:
            notes = led_voicing(slot.chord, part.octave if part.octave is not None else 3, self.previous)
        self.previous = notes
        return tuple(n + part.transpose for n in notes)

    def voicing(self, slot: ChordSlot, part: TrackPart) -> tuple[int, ...]:
        """The chord as ``*`` plays it, voiced once per chord (``v1``-``v9`` pick from it)."""
        if self.voiced is None or self.voiced[0] is not slot or self.voiced[1] is not part:
            self.voiced = (slot, part, tuple(sorted(self.chord(slot, part))))
        return self.voiced[2]

    def pitches(self, step: Step, slot: ChordSlot | None, part: TrackPart) -> tuple[int, ...]:
        octave = part.octave if part.octave is not None else 3
        if step.kind == "note":
            return (step.value + part.transpose,)
        assert slot is not None
        if step.kind == "stack":
            return tuple(p for s in step.parts for p in self.pitches(s, slot, part))
        if step.kind == "chord":
            return self.chord(slot, part)
        if step.kind == "voice":
            notes = self.voicing(slot, part)
            k = step.value - 1
            return (notes[k % len(notes)] + 12 * (k // len(notes) + step.octaves),)
        if step.kind == "hit":
            note = slot.bass_note if slot.bass_note is not None else 12 * (octave + 1) + slot.chord.bass
            return (note + 12 * step.octaves + part.transpose,)
        root = 12 * (octave + 1) + slot.chord.root
        return (root + degree_interval(slot.chord, slot.key, step.value) + 12 * step.octaves + part.transpose,)


class _Skipped:
    """Notes left out because they are outside :data:`LOWEST_HZ`-:data:`HIGHEST_HZ`, per track
    and section, for the warnings."""

    def __init__(self) -> None:
        self.notes: dict[tuple[str, str], list[int]] = {}

    def audible(self, track: str, section: str, pitches: tuple[int, ...]) -> list[int]:
        kept = [p for p in pitches if LOWEST_HZ <= _hz(p) <= HIGHEST_HZ]
        if len(kept) < len(pitches):
            self.notes.setdefault((track, section), []).extend(p for p in pitches if p not in kept)
        return kept

    def warnings(self) -> list[str]:
        out = []
        for (track, section), notes in self.notes.items():
            out.append(f"tracks.{track}: {_counted(notes)} in section '{section}' left out {self.why(notes)}: change the track's octave or transpose")
        return out

    @staticmethod
    def why(notes: Sequence[int]) -> str:
        """Which notes were left out and what is played, in parentheses."""
        low, high = min(notes), max(notes)
        which = note_name(low) if low == high else f"{note_name(low)} to {note_name(high)}"
        return (f"({which}, {_hz(low):.0f}{'' if low == high else f'-{_hz(high):.0f}'} Hz; schu-video-generator plays {LOWEST_HZ:.0f} Hz to "
                f"{HIGHEST_HZ / 1000:.0f} kHz)")


def _counted(notes: Sequence[object]) -> str:
    return f"{len(notes)} note{'s' if len(notes) != 1 else ''}"


def range_warnings(score: MusicScore) -> list[str]:
    """One line per track and instrument whose notes leave the instrument's written range
    (:attr:`~vidgen.studio.instruments.Instrument.range`): how many, the
    lowest or highest and where. The notes are played all the same; nothing is synthesised here."""
    out = []
    for track in score.tracks:
        if track.play_chords:
            continue
        voicer = _Voicer()
        outside: dict[tuple[str, bool], list[tuple[int, str]]] = {}
        for section, part, events in _track_events(score, track):
            instrument = track.instrument_of(part)
            if instrument.kind == "drum":
                continue
            low, high = (note_number(n) for n in instrument.range) if instrument.range is not None else (0, 127)
            for event in events:
                for start, step in [(0, event.step)] + event.slurred:
                    slot = _slot_at(section, event.start + start) if section.chords else None
                    for pitch in voicer.pitches(step, slot, part):
                        if instrument.range is not None and not low <= pitch <= high:  # no written range: the 20 Hz-12 kHz limit alone
                            outside.setdefault((instrument.name, pitch < low), []).append((pitch, section.name))
        for (name, below), notes in outside.items():
            _, where = min(notes) if below else max(notes)
            sections = list(dict.fromkeys(s for _, s in notes))
            out.append(
                f"tracks.{track.name}: {_outside_words(name, below, [p for p, _ in notes])} in section '{where}'"
                f"{'' if len(sections) == 1 else f' ({len(sections)} sections)'}; they are played, but the instrument is not made for them: "
                "change the notes, the octave, or the instrument"
            )
    return out


def _outside_words(name: str, below: bool, pitches: Sequence[int]) -> str:
    """``2 notes below the written range of tuba (E1 to F4): the lowest is C1``."""
    written = INSTRUMENTS[name].range
    assert written is not None  # only instruments with a written range are asked about
    return (f"{_counted(pitches)} {'below' if below else 'above'} the written range of {name} ({written[0]} to {written[1]}): "
            f"the {'lowest' if below else 'highest'} is {note_name(min(pitches) if below else max(pitches))}")


CanvasFor = Callable[[str], _Canvas]


def _track_events(score: MusicScore, track: Track) -> list[tuple[Section, TrackPart, list[_Event]]]:
    """Each section's part and notes of a ``steps`` track. A note held (``-``) at the start of
    the next section the track plays in (right after it) goes on sounding — around the loop's end
    into the first section's leading holds too; it keeps the sound of the section it started in."""
    out: list[tuple[Section, TrackPart, list[_Event]]] = []
    carry: _Event | None = None
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None:
            carry = None
            continue
        assert part.steps is not None
        events, carry = _events_and_last(score, section, part.steps, part.accent, carry)
        out.append((section, part, events))
    if score.loop and carry is not None and out[0][0] is score.sections[0]:
        first, part, _ = out[0]
        assert part.steps is not None
        _events_and_last(score, first, part.steps, part.accent, carry)  # only its leading holds matter: they extend `carry`
    return out


def _dynamic(event: _Event, n: int) -> tuple[float, np.ndarray | None]:
    """An event's dynamic over the ``n`` samples of its sound: the dB at its start and, when
    the level moves inside it (a hairpin over a note of :data:`SHAPED_SECONDS` or more, ``fp``,
    ``sfz``), the dB per sample (the last level after its held steps); else ``None``."""
    first = event.levels[0][1] + event.step.burst
    if event.length < SHAPED_SECONDS * RATE:
        return first, None
    ends = [start for start, _, _ in event.levels[1:]] + [event.length]
    at = [x for (start, _, _), end in zip(event.levels, ends) for x in (start, end - 1)]
    db = [x for _, a, b in event.levels for x in (a, b)]
    if max(db) - min(db) < SHAPED_DB and not event.step.burst:
        return first, None
    curve = np.interp(np.arange(n), at, db)
    if event.step.burst:
        fall = np.clip((np.arange(n) - BURST_HOLD * RATE) / (BURST_FALL * RATE), 0.0, 1.0)
        curve += event.step.burst * (0.5 + 0.5 * np.cos(np.pi * fall))
    return first, curve


def _toned(instrument: Instrument, settings: Mapping[str, float], db: float) -> Mapping[str, float]:
    """``settings`` as ``instrument`` plays ``db`` louder than an unmarked note (whole dB: a
    crescendo over many notes then needs few different notes); the same mapping for 0."""
    whole = float(round(db))
    return instrument.respond(settings, whole) if instrument.respond is not None and whole else settings


def _expressive(instrument: Instrument, settings: Mapping[str, float], event: _Event, n: int, make: Callable[[Mapping[str, float]], np.ndarray]) -> np.ndarray:
    """An event's sound with its dynamics: ``make(settings)`` is the note or
    hit with these settings; ``n``: the samples its level curve is laid over. The level is a
    gain; an instrument with a response to dynamics also plays brighter or harder, and a level
    that moves inside the note cross-fades between the note at its softest and at its loudest
    (the same players and phases, so only the harmonics' levels move). ``touch``: how far an
    accent or a soft hit changes the tone too."""
    first, curve = _dynamic(event, n)
    accent = settings.get("touch", 0.0) * 20 * math.log10(event.gain)
    if curve is None:
        return make(_toned(instrument, settings, first + accent)) * _db(first)
    low, high = float(curve.min()) + accent, float(curve.max()) + accent
    soft = np.asarray(make(_toned(instrument, settings, low)), dtype=float)
    size = len(soft)
    sound = soft
    if instrument.respond is not None and round(low) != round(high):
        loud = make(_toned(instrument, settings, high))
        size = max(size, len(loud))
        soft, loud = (np.concatenate([x, np.zeros((size - len(x),) + x.shape[1:])]) if len(x) < size else x for x in (soft, loud))
        share = np.clip((_stretched(curve, size) + accent - low) / (high - low), 0.0, 1.0) ** _TONE_CURVE
        sound = soft + (loud - soft) * share.reshape((size,) + (1,) * (soft.ndim - 1))
    return sound * (10 ** (_stretched(curve, size) / 20)).reshape((size,) + (1,) * (sound.ndim - 1))


def _stretched(curve: np.ndarray, size: int) -> np.ndarray:
    """``curve`` over ``size`` samples: cut, or held at its last value."""
    return curve[:size] if size <= len(curve) else np.concatenate([curve, np.full(size - len(curve), curve[-1])])


def _render_hits(canvas_for: CanvasFor, score: MusicScore, track: Track, skipped: _Skipped) -> None:
    """A drum or note track: its steps' notes, played."""
    _play_events(canvas_for, score, track, _track_events(score, track), skipped)


def _play_events(canvas_for: CanvasFor, score: MusicScore, track: Track, placed: Iterable[tuple[Section, TrackPart, list[_Event]]], skipped: _Skipped) -> None:
    """The notes and hits of ``placed`` (per section, with the track's part there): each event
    synthesised alone and added at its time. An event without marks is played as before Step 346;
    one with marks through :func:`_expressive`."""
    voicer = _Voicer()
    drums: dict[tuple[object, ...], np.ndarray] = {}
    placed = list(placed)
    turn_of = _turns(sum(len(events) for _, _, events in placed))
    kit = _kit_hits([event for _, part, events in placed if track.instrument_of(part).hits for event in events], score)
    for section, part, events in placed:
        instrument = track.instrument_of(part)
        canvas = canvas_for(section.name)
        level = instrument.level * _db(part.volume_db)
        for event in events:
            held = event.length / RATE
            pan = float(np.clip(part.pan + (part.spread if event.index % 2 else -part.spread), -1, 1))
            plain = event.plain and not (part.settings.get("touch") and event.gain != 1.0)
            settings = part.settings if not event.step.changes else {**part.settings, **dict(event.step.changes)}
            if instrument.hits:
                for name, take, stop in kit[id(event)]:
                    sound = _expressive(instrument, settings, event, event.length, partial(instrument.make, name=name, take=take, stop=stop))
                    canvas.add(event.start, sound * (level * event.gain), pan)
                continue
            if instrument.kind == "drum":
                assert instrument.make is not None

                def hit(played: Mapping[str, float]) -> np.ndarray:
                    key = (instrument.name, tuple(sorted(played.items())), event.length)
                    if key not in drums:
                        drums[key] = instrument.make(played, held)
                    return drums[key]

                sound = hit(settings) if plain else _expressive(instrument, settings, event, event.length, hit)
                canvas.add(event.start, sound * (level * event.gain), pan)
                continue
            slot = _slot_at(section, event.start) if section.chords else None
            pitches = skipped.audible(track.name, section.name, voicer.pitches(event.step, slot, part))
            if not pitches:
                continue
            if instrument.kind == "pad":
                gain = level if plain else level * _db(_dynamic(event, 0)[0])
                _add_pad_note(canvas, score, track, part, pitches, slot, event, gain)
                continue
            assert instrument.make is not None
            n = int((held + settings.get("ring", 0.0)) * RATE)
            scale = level * event.gain / math.sqrt(len(pitches))
            seed = (f"studio:{score.seed}:{track.name}",) if instrument.seeded else ()
            phrase = _phrase(section, part, event, voicer, pitches[0], settings, instrument)
            late = _strummed(pitches, settings)
            for p in pitches:
                if instrument.takes > 1:
                    seed = (f"studio:{score.seed}:{track.name}:{turn_of(instrument, p)}",)
                if plain:
                    canvas.add(event.start + late[p], instrument.make(_hz(p), n, settings, *seed) * scale, pan)
                    continue

                def note(played: Mapping[str, float]) -> np.ndarray:
                    return instrument.make(_hz(p), n, played, *seed, phrase=phrase) if phrase else instrument.make(_hz(p), n, played, *seed)

                canvas.add(event.start + late[p], _expressive(instrument, settings, event, n, note) * scale, pan)


def _strummed(pitches: Iterable[int], settings: Mapping[str, float]) -> dict[int, int]:
    """How many samples after the chord's start each of its ``pitches`` sounds: the ``strum`` setting's seconds from string to
    string, from the lowest up or, under 0, from the highest down (none for an instrument without it)."""
    strum = settings.get("strum", 0.0)
    return {p: round(abs(strum) * RATE * k) for k, p in enumerate(sorted(set(pitches), reverse=strum < 0))}


def _turns(count: int) -> Callable[[Instrument, int], int]:
    """``turn(instrument, pitch)``: which of its ways of playing the next note of that pitch gets (:attr:`Instrument.takes`),
    for a track of ``count`` events."""
    orders: dict[tuple[str, int], Iterator[int]] = {}

    def turn(instrument: Instrument, pitch: int) -> int:
        key = (instrument.preset_of or instrument.name, pitch)
        if key not in orders:
            orders[key] = cycle(turns(count, instrument.takes, "takes", *key))
        return next(orders[key])

    return turn


def _kit_hits(events: Sequence[_Event], score: MusicScore) -> dict[int, list[tuple[str, int, int | None]]]:
    """The drum kit's hits of each event (by its ``id``): the name, which of the hit's takes plays (never the same
    twice in a row) and the samples until another hit stops its ring (the hat closes; ``None``: it rings out)."""
    hits = sorted(((event.start, name) for event in events for name in event.step.drums))
    starts: dict[str, list[int]] = {}
    for start, name in hits:
        starts.setdefault(name, []).append(start)
    takes = {name: take_order(name, len(found)) for name, found in starts.items()}
    out: dict[int, list[tuple[str, int, int | None]]] = {}
    for event in events:
        out[id(event)] = found = []
        for name in event.step.drums:
            later = [starts[by][k] for by in stopped_by(name) if by in starts for k in [bisect.bisect_right(starts[by], event.start)] if k < len(starts[by])]
            if score.loop:
                later += [starts[by][0] + score.samples for by in stopped_by(name) if by in starts]
            found.append((name, takes[name][bisect.bisect_left(starts[name], event.start)], min(later) - event.start if later else None))
    return out


def _phrase(section: Section, part: TrackPart, event: _Event, voicer: _Voicer, first: int, settings: Mapping[str, float],
            instrument: Instrument) -> Phrase:
    """The slurred notes of ``event`` for its instrument (:data:`vidgen.studio.additive.Phrase`):
    each note's start, its pitch in semitones above the event's ``first`` pitch (a MIDI number)
    and its glide (the ``glide`` setting in force at the note) in samples; for a choir, a
    note's own syllable and vowel when its mark names one."""
    out = []
    for start, step in event.slurred:
        slot = _slot_at(section, event.start + start) if section.chords else None
        glide = dict(step.changes).get("glide", settings.get("glide", 0.06))
        out.append((start, float(voicer.pitches(step, slot, part)[0] - first), int(glide * RATE)) + _sung(instrument, part, step))
    return tuple(out)


def _sung(instrument: Instrument, part: TrackPart, step: Step) -> tuple[tuple[float, float], ...]:
    """``((syllable, vowel),)`` for a slurred choir note whose mark names its syllable or vowel
    (or ``[default]``), else ``()``: the note sings on."""
    names = ("syllable", "vowel")
    if not all(name in instrument.settings for name in names):
        return ()
    words = set(names) | {"default"} | {c for name in names for c in instrument.settings[name].choices}
    if not any(item.partition("=")[0] in words for item in step.marks):
        return ()
    played = {**part.settings, **dict(step.changes)}
    return ((played["syllable"], played["vowel"]),)


def _sub_note(slot: ChordSlot | None) -> int | None:
    """The pad's sub: the chord's written bass note, else its bass in octave 2."""
    if slot is None:
        return None
    return slot.bass_note if slot.bass_note is not None else 36 + slot.chord.bass


def _pad_layers(
    instrument: Instrument, settings: Mapping[str, float], notes: tuple[int, ...], sub_note: int | None, seed: str
) -> tuple[np.ndarray, np.ndarray | None]:
    """``(PAD_TABLE, 2)`` waves: the pad's periodic wave of ``notes`` (an airy layer an octave up
    and a sub on ``sub_note`` when its settings ask), independent phases per channel (wide) but
    the same sub in both (centred, as the beds') — with ``sub_width`` > 0 the right side's sub is
    cross-faded towards its own phases (1: each side its own, Step 185's sound); and, when the pad
    swells (``swell`` > 0), the airy layer on its own (``None`` otherwise)."""
    tone = settings["tone"]
    out = np.zeros((PAD_TABLE, 2))
    airy = np.zeros((PAD_TABLE, 2)) if settings["swell"] > 0 else None
    sub: np.ndarray | None = None
    for c in range(2):
        rng = np.random.default_rng(zlib.crc32(f"{seed}:{c}".encode("utf-8")))
        out[:, c] = _pad_wave(list(notes), PAD_TABLE, rng, instrument.harmonics, settings["detune"], tone)
        if settings["air"] > 0:
            upper = [n + 12 for n in (notes[1:] or notes)]
            layer = settings["air"] * _pad_wave(upper, PAD_TABLE, rng, AIRY_HARMONICS, AIRY_WIDTH_CENTS, tone)
            if airy is None:
                out[:, c] += layer
            else:
                airy[:, c] = layer
        if settings["sub"] > 0 and sub_note is not None:
            width = settings["sub_width"]
            if sub is None:
                sub = settings["sub"] * _pad_wave([sub_note], PAD_TABLE, rng, (1.0, 0.15), 4.0, tone)
                out[:, c] += sub
            elif width == 0:
                out[:, c] += sub
            else:
                own = settings["sub"] * _pad_wave([sub_note], PAD_TABLE, rng, (1.0, 0.15), 4.0, tone)
                out[:, c] += own if width == 1 else (1 - width) * sub + width * own
    return out, airy


def _pad_sound(score: MusicScore, settings: Mapping[str, float], waves: tuple[np.ndarray, np.ndarray | None], first: int, n: int) -> np.ndarray:
    """``n`` samples of a pad's waves from piece sample ``first`` on; the airy layer swelling
    from silence to full and back every ``swell`` bars (counted from the piece's start)."""
    wave, airy = waves
    at = first + np.arange(n)
    sound = wave[at % PAD_TABLE]
    if airy is not None:
        sound = sound + airy[at % PAD_TABLE] * (0.5 - 0.5 * np.cos(2 * np.pi * at / (settings["swell"] * score.bar)))[:, None]
    return sound


def _add_pad_note(canvas: _Canvas, score: MusicScore, track: Track, part: TrackPart, pitches: list[int], slot: ChordSlot | None, event: _Event, level: float) -> None:
    """A held pad note or chord: the pad's wave with an ``attack`` fade-in and a ``release``
    fade-out after its held steps."""
    s = part.settings
    attack, release = max(int(s["attack"] * RATE), 1), max(int(s["release"] * RATE), 1)
    n = event.length + release
    t = np.arange(n)
    env = np.clip((t + 0.5) / attack, 0.0, 1.0) * np.where(t < event.length, 1.0, np.cos(0.5 * np.pi * np.clip((t - event.length) / release, 0, 1)))
    seed = f"studio:{score.seed}:{track.name}:{tuple(pitches)}"
    waves = _pad_layers(track.instrument_of(part), s, tuple(pitches), _sub_note(slot), seed)
    sound = _pad_sound(score, s, waves, event.start, n) * env[:, None] * (level * event.gain) * _pan_gains(part.pan)
    canvas.add_stereo(event.start, sound)


def _render_held_chords(canvas_for: CanvasFor, score: MusicScore, track: Track, skipped: _Skipped) -> None:
    """A ``play: chords`` track: each chord held for its length, cross-faded into the next over
    the ``fade`` setting; the same chord twice in a row is held on."""
    voicer = _Voicer()
    span = 0
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None:
            voicer.previous = None
            continue
        held: list[tuple[int, int, tuple[int, ...], int | None]] = []
        for slot in section.chords:
            notes = tuple(skipped.audible(track.name, section.name, voicer.chord(slot, part)))
            if held and held[-1][2] == notes and held[-1][3] == _sub_note(slot):
                start, length, _, sub = held[-1]
                held[-1] = (start, length + slot.length, notes, sub)
            else:
                held.append((slot.start, slot.length, notes, _sub_note(slot)))
        level = track.instrument_of(part).level * _db(part.volume_db)
        canvas = canvas_for(section.name)
        for start, length, notes, sub in held:
            if not notes:
                continue
            fade = 2 * (min(int(part.settings["fade"] * RATE), length) // 2)
            env = _xfade_window(length, fade)
            first = start - fade // 2
            waves = _pad_layers(track.instrument_of(part), part.settings, notes, sub, f"studio:{score.seed}:{track.name}:span{span}")
            span += 1
            sound = _pad_sound(score, part.settings, waves, first, length + fade)
            canvas.add_stereo(first, sound * env[:, None] * level * _pan_gains(part.pan))


# ----- the track's effects ---------------------------------------------------------------------


def _uses_bus(track: Track) -> bool:
    return any(p.volume_curve is not None or any(getattr(p, n) is not None for n in fx.BUS_EFFECTS) for p in track.parts.values())


def _piece_curve(score: MusicScore, track: Track, get: Callable[[TrackPart], fx.Curve | None], default: float) -> np.ndarray | None:
    """A per-sample curve over the piece from each section's part (``default`` where the part
    has none, the neighbouring sections' values where the track rests), smoothed; ``None``
    when no part has one."""
    if all(get(p) is None for p in track.parts.values()):
        return None
    out = np.full(score.samples, np.nan)
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None:
            continue
        a, n = score.section_start(section), section.bars * score.bar
        curve = get(part)
        out[a : a + n] = curve.samples(n, score.bar) if curve is not None else default
    known = np.flatnonzero(~np.isnan(out))
    out = np.interp(np.arange(score.samples), known, out[known]) if len(known) < len(out) else out
    return fx.smooth(out, fx.SMOOTH_SECONDS, score.loop)


def _filter_curve(score: MusicScore, track: Track, kind: str) -> tuple[np.ndarray, np.ndarray] | None:
    """The track's ``lowpass`` / ``highpass`` cutoff over the piece (smoothed in octaves; where
    no section sets one, the nearest section's) and how much of the sound passes unfiltered
    (1 in the sections that play without the filter, smoothed); ``None`` when no part filters."""
    if all(getattr(p, kind) is None for p in track.parts.values()):
        return None
    cutoff = np.full(score.samples, np.nan)
    unfiltered = np.zeros(score.samples)
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None:
            continue
        a, n = score.section_start(section), section.bars * score.bar
        curve = getattr(part, kind)
        if curve is None:
            unfiltered[a : a + n] = 1.0
        else:
            cutoff[a : a + n] = curve.samples(n, score.bar, octaves=True)
    known = np.flatnonzero(~np.isnan(cutoff))
    cutoff = np.interp(np.arange(score.samples), known, cutoff[known])
    return np.exp(fx.smooth(np.log(cutoff), fx.SMOOTH_SECONDS, score.loop)), fx.smooth(unfiltered, fx.SMOOTH_SECONDS, score.loop)


def _start_gain(event: _Event) -> float:
    """The gain of an event's dynamic mark at its start (1 for an unmarked note)."""
    db = event.levels[0][1] + event.step.burst if event.levels else 0.0
    return _db(db) if db else 1.0


def _hit_times(score: MusicScore, tracks: Mapping[str, Track], name: str) -> list[tuple[int, float]]:
    """When track ``name`` sounds (its hits and notes; its chords for ``play: chords``), or
    every beat for ``beat``, with each hit's level (1 a plain hit, 1.5 an accent, 0.5 soft;
    times its dynamic mark's gain). Of a drum kit only the kick counts."""
    if name == "beat":
        return [(t, 1.0) for t in range(0, score.samples, score.beat)]
    track = tracks[name]
    times: list[tuple[int, float]] = []
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None:
            continue
        if part.steps is None:
            times.extend((s.start, 1.0) for s in section.chords)
        else:
            times.extend((e.start, e.gain * _start_gain(e)) for e in _events(score, section, part.steps, part.accent)
                         if not e.step.drums or "kick" in e.step.drums)
    return times


def _duck_gain(score: MusicScore, track: Track, tracks: Mapping[str, Track]) -> np.ndarray | None:
    """The track's side-chain gain over the piece: a dip at every hit of the track it ducks to,
    in the sections where it ducks."""
    if all(p.duck is None for p in track.parts.values()):
        return None
    dips = np.zeros(score.samples)
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None or part.duck is None:
            continue
        a, b = score.section_start(section), score.section_start(section) + section.bars * score.bar
        dip = fx.duck_dip(part.duck.depth, part.duck.release, 2 * score.beat)
        for t, level in _hit_times(score, tracks, part.duck.to):
            if a <= t < b:
                this = dip * level if part.duck.follow and level != 1.0 else dip
                if score.loop:
                    _circular_add(dips, t, this)
                else:
                    end = min(t + len(this), score.samples)
                    dips[t:end] += this[: end - t]
    return np.clip(1.0 - dips, 0.0, 1.0)


def _gate_gain(score: MusicScore, track: Track) -> np.ndarray | None:
    """The track's gate over the piece: open on the gate pattern's hits in the sections that
    gate it, ``floor`` between them; 1 elsewhere."""
    if all(p.gate is None for p in track.parts.values()):
        return None
    gain = np.ones(score.samples)
    for section in score.sections:
        part = track.parts.get(section.name)
        if part is None or part.gate is None:
            continue
        a, n = score.section_start(section), section.bars * score.bar
        opened = np.zeros(n)
        for e in _events(score, section, part.gate.steps, None):
            window = fx.gate_window(max(e.length - round((1 - part.gate.duty) * e.unit), 1), 1.0 if e.gain >= 1 else fx.GATE_SOFT)
            at, end = e.start - a, min(e.start - a + len(window), n)
            opened[at:end] = np.maximum(opened[at:end], window[: end - at])
        gain[a : a + n] = part.gate.floor + (1 - part.gate.floor) * opened
    return fx.smooth(gain, fx.GATE_ATTACK, score.loop)  # no click where a gated section starts or ends


def _bus_group(part: TrackPart) -> tuple[object, ...]:
    return (part.echo, part.reverb)


def _render_bus(score: MusicScore, track: Track, tracks: Mapping[str, Track], skipped: _Skipped, fast_fft: bool = False) -> np.ndarray:
    """A track with effects, on its own buffer: its notes summed per echo / reverb setting (so
    each section's notes get their own), the echoes and reverb added, then its filters, gate,
    ducking, volume curve and width along the piece (``fast_fft``: :class:`~vidgen.studio.effects.CircularFFT`)."""
    groups: dict[tuple[object, ...], _Canvas] = {}

    def canvas_for(name: str) -> _Canvas:
        return groups.setdefault(_bus_group(track.parts[name]), _Canvas(score))

    (_render_held_chords if track.play_chords else _render_hits)(canvas_for, score, track, skipped)
    shape = next(iter(groups.values()))  # every group's canvas has the piece's layout
    bus = np.zeros_like(shape.data)
    for k, ((echo, reverb), canvas) in enumerate(groups.items()):
        x = canvas.data
        if isinstance(echo, fx.Echo):
            x = fx.echo(x, echo, score.beat, canvas.wrap)
        if isinstance(reverb, fx.Reverb):
            x = fx.reverb(x, reverb, canvas.wrap, f"studio:{score.seed}:{track.name}:reverb{k}", fast_fft)
        bus += x
        canvas.release()
    del x
    # in place from here on (the same operations, so the same samples): a long piece holds a few
    # buffers fewer (Step 201)
    for kind in ("lowpass", "highpass"):
        found = _filter_curve(score, track, kind)
        if found is not None:
            cutoff, unfiltered = (shape.stretch(c) for c in found)
            filtered = fx.swept_filter(bus, cutoff, kind, fast_fft)
            del cutoff
            if unfiltered.any():
                filtered *= 1 - unfiltered[:, None]
                bus *= unfiltered[:, None]
                filtered += bus
            bus = filtered
            del filtered, unfiltered
    gain = np.ones(len(bus))
    for curve in (_gate_gain(score, track), _duck_gain(score, track, tracks)):
        if curve is not None:
            gain *= shape.stretch(curve)
    volume = _piece_curve(score, track, lambda p: p.volume_curve, 0.0)
    if volume is not None:
        gain *= shape.stretch(10 ** (volume / 20))
    bus *= gain[:, None]
    width = _piece_curve(score, track, lambda p: p.width, 1.0)
    return fx.widen(bus, shape.stretch(width)) if width is not None else bus


# ----- notes at free times ----------------------------------------------------------------------


@dataclass(frozen=True)
class PlacedNote:
    """A note or hit that no step pattern holds: ``start`` and ``length`` in samples, its ``pitch`` (a MIDI number; a drum
    kit's hit by name; ``None``: another drum's hit) and its dynamic in ``db`` (0: an unmarked note)."""

    start: int
    length: int
    pitch: int | str | None = None
    db: float = 0.0


def render_placed_notes(
    instrument: Instrument, notes: Sequence[PlacedNote], settings: Mapping[str, Any] | None = None, pan: float = 0.0, reverb: Any = None,
    name: str = "", warnings: list[str] | None = None,
) -> tuple[int, np.ndarray]:
    """``notes`` as a score file's track of ``instrument`` plays them (its ``settings``, ``pan`` and ``reverb``, with
    the same checks; ``name``: the track's, which seeds the players), without a master filter or level: ``(the first
    sample, (n, 2) samples)`` from the first sound to the end of the last tail. ``warnings`` gets the notes left out
    and those outside the instrument's written range."""
    first = min(n.start for n in notes)
    score, track = placed_track(name or instrument.name, instrument, max(n.start + n.length for n in notes) - first, settings or {}, pan, reverb)
    section = score.sections[0]
    part = track.parts[section.name]
    if part.settings.get("strum"):  # the notes of a chord are those with one start
        chords: dict[int, list[int]] = {}
        for note in notes:
            chords.setdefault(note.start, []).append(note.pitch)
        late = {start: _strummed(pitches, part.settings) for start, pitches in chords.items()}
        notes = [replace(note, start=note.start + late[note.start][note.pitch]) for note in notes]
    events = [
        _Event(n.start - first, n.length, Step("note", n.pitch) if isinstance(n.pitch, int) else Step("hit", drum=n.pitch or ""), 1.0, 0, n.length, [(0, n.db, n.db)])
        # equal notes one after the other, so an instrument that remembers its last notes makes each once; in time where they take turns
        for n in sorted(notes, key=lambda n: (n.pitch or 0, n.start) if instrument.takes > 1 else (n.pitch or 0, n.length, n.db, n.start))
    ]
    canvas, skipped = _Canvas(score), _Skipped()
    _play_events(lambda _: canvas, score, track, [(section, part, events)], skipped)
    sound = canvas.data
    if part.reverb is not None:
        sound = fx.reverb(sound, part.reverb, False, f"studio:{score.seed}:{track.name}:reverb0", fast=True)
    if warnings is not None:
        warnings.extend(_placed_warnings(instrument, notes, [p for left in skipped.notes.values() for p in left]))
    heard = np.flatnonzero(np.abs(sound).max(axis=1) > 1e-6 * np.abs(sound).max())
    a, b = (int(heard[0]), int(heard[-1]) + 1) if len(heard) else (canvas.before, canvas.before)
    return first - canvas.before + a, sound[a:b]


def _placed_warnings(instrument: Instrument, notes: Sequence[PlacedNote], left_out: Sequence[int]) -> list[str]:
    out = [f"{_counted(left_out)} left out {_Skipped.why(left_out)}"] if left_out else []
    if instrument.range is None:
        return out
    low, high = (note_number(n) for n in instrument.range)
    for below in (True, False):
        outside = [n for n in notes if n.pitch is not None and (n.pitch < low if below else n.pitch > high)]
        if outside:
            far = (min if below else max)(outside, key=lambda n: n.pitch or 0)
            out.append(f"{_outside_words(instrument.name, below, [n.pitch or 0 for n in outside])} at {far.start / RATE:.2f} s; they are played, but the "
                       "instrument is not made for them: change the notes or the instrument")
    return out


# ----- the piece -------------------------------------------------------------------------------


def _one_shot_end(x: np.ndarray, bar_end: int) -> np.ndarray:
    """A one-shot cut where its tail falls silent (at least to its last bar), with short fades."""
    loudest = float(np.abs(x).max()) or 1.0
    audible = np.flatnonzero(np.abs(x).max(axis=1) > loudest * 1e-4)
    end = max(bar_end, int(audible[-1]) + 1 if len(audible) else bar_end)
    end = min(len(x), end + int(0.05 * RATE))
    y = x[:end].copy()
    fade_in, fade_out = int(0.005 * RATE), int(0.05 * RATE)
    y[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
    y[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]
    return y


@dataclass(frozen=True)
class TrackStem:
    """One track played alone (Step 196): ``data`` float64 ``(n, 2)``, read-only,
    on the piece's canvas — ``score.samples`` for a loop; for a one-shot :data:`BEFORE_SECONDS`
    of room before the start (``before`` samples), the piece, and :data:`TAIL_SECONDS` of tail —
    before the master filter and the level. ``skipped``: the notes left out (outside 20 Hz-12
    kHz) per ``(track, section)``, for the warnings."""

    name: str
    data: np.ndarray
    before: int
    skipped: Mapping[tuple[str, str], tuple[int, ...]]

    @property
    def piece(self) -> np.ndarray:
        """The stem from the piece's start (a one-shot's tail included)."""
        return self.data[self.before :]


def render_track_stem(score: MusicScore, name: str, fast_fft: bool = False) -> TrackStem:
    """Track ``name`` of ``score`` played alone, as :func:`render_music_score` plays it (the
    same notes and effects; see :func:`mix_track_stems` on rounding). A track's sound depends on the score's shared data (key,
    tempo, time, seed, loop, sections, chords), its own spec and, when it ducks, the hits of the
    track it ducks under — nothing else. ``fast_fft`` (the studio's): its filters and reverb on
    quick FFT lengths when the piece's length is a slow one (:class:`~vidgen.studio.effects.CircularFFT`:
    the same within about 1e-13, many times faster)."""
    tracks = {t.name: t for t in score.tracks}
    track = tracks[name]
    skipped = _Skipped()
    alone = _Canvas(score)
    if _uses_bus(track):
        alone.data += _render_bus(score, track, tracks, skipped, fast_fft)
    elif track.play_chords:
        _render_held_chords(lambda section: alone, score, track, skipped)
    else:
        _render_hits(lambda section: alone, score, track, skipped)
    alone.data.setflags(write=False)
    return TrackStem(name, alone.data, alone.before, {k: tuple(v) for k, v in skipped.notes.items()})


@dataclass(frozen=True)
class MixFacts:
    """How a mix of stems was finished: the linear ``gain`` that set the whole piece to -28 LUFS
    and its length in samples (``samples``; a one-shot cut where its tail falls silent) — what a
    listening mix of some of its tracks reuses, so it plays at the piece's level and length."""

    gain: float
    samples: int


def _master_filter(x: np.ndarray, score: MusicScore, threads: int, fast_fft: bool = False) -> np.ndarray:
    """:func:`vidgen.music._tone_filter` with the score's master settings — with ``threads`` > 1
    each channel on its own thread (numpy's FFT lets go of the GIL), bit for bit the same;
    ``fast_fft``: on a quick length when ``len(x)`` is a slow one (:class:`~vidgen.studio.effects.CircularFFT`)."""
    fft = fx.CircularFFT(len(x), fast_fft)
    if threads <= 1 and not fft.folded:
        return _tone_filter(x, score.lowpass, score.highpass)
    from concurrent.futures import ThreadPoolExecutor

    freqs = fft.freqs()
    response = _highpass(freqs, score.highpass, 2) * _lowpass(freqs, score.lowpass, 2)
    with ThreadPoolExecutor(max(1, min(threads, x.shape[1]))) as pool:
        channels = list(pool.map(lambda c: fft.irfft(fft.rfft(x[:, c]) * response), range(x.shape[1])))
    return np.stack(channels, axis=1)


def mix_track_stems(
    score: MusicScore, stems: Iterable[TrackStem], warnings: list[str] | None = None, whole: MixFacts | None = None, threads: int = 1,
    fast_fft: bool = False,
) -> tuple[np.ndarray, MixFacts]:
    """The stems summed in the order given, through the master filter and set to -28 LUFS (its
    own loudness measured, as :func:`render_music_score` does): float32 ``(n, 2)``, read-only,
    and how it was finished. Every track's stem in the score's order gives
    :func:`render_music_score`'s samples but for the order floats were added in plain tracks
    (at most 1 float32 step in a few samples; the same 16-bit audio). ``whole``: the
    facts of the whole piece's mix — then the stems (some of the tracks: a listening mix) are
    set to its gain and cut at its length with the same fades (a one-shot keeps its tails),
    so leaving a track out never makes the rest louder. One stem at a time is held besides the
    sum (``stems`` may be a generator). ``threads``: the master filter and the loudness on that
    many threads (the same samples). ``fast_fft``: the master filter as :func:`render_track_stem`'s."""
    canvas = _Canvas(score)
    skipped = _Skipped()
    for stem in stems:
        canvas.data += stem.data
        for where, notes in stem.skipped.items():
            skipped.notes.setdefault(where, []).extend(notes)
    if warnings is not None:
        warnings.extend(skipped.warnings() + range_warnings(score))
    if canvas.wrap:
        x = _master_filter(canvas.data, score, threads, fast_fft)
    else:
        rest = canvas.data[canvas.before :]
        filtered = _master_filter(np.concatenate([rest, np.zeros((RATE, 2))]), score, threads, fast_fft)[: len(rest)]
        x = _one_shot_end(filtered, score.samples) if whole is None else _cut(filtered, whole.samples)
    if whole is not None:
        return _finish(x, whole.gain), whole
    gain = _level_gain(x, threads)
    return _finish(x, gain), MixFacts(gain, len(x))


def _cut(x: np.ndarray, end: int) -> np.ndarray:
    """A one-shot's listening mix cut at the whole piece's ``end`` with :func:`_one_shot_end`'s fades."""
    y = np.concatenate([x[:end], np.zeros((max(end - len(x), 0), 2))])
    fade_in, fade_out = int(0.005 * RATE), int(0.05 * RATE)
    y[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
    y[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]
    return y


def render_music_score(score: MusicScore, warnings: list[str] | None = None) -> np.ndarray:
    """The score's audio: float32 ``(n, 2)`` at 48 kHz, -28 LUFS integrated, read-only. A loop
    is exactly ``score.samples`` long; a one-shot adds the tails after its last bar. Notes
    outside 20 Hz-12 kHz are left out and, when ``warnings`` is given, described in it.

    A plain track's notes are added straight into the piece (a track with effects as one sum),
    so :func:`mix_track_stems` of the same tracks differs from this only in the order floats
    were added: at most 1 float32 step in a few samples of a piece. These
    samples are kept as they were (the beds' and projects' music must not change)."""
    canvas = _Canvas(score)
    tracks = {t.name: t for t in score.tracks}
    skipped = _Skipped()
    for track in score.tracks:
        if _uses_bus(track):
            canvas.data += _render_bus(score, track, tracks, skipped)
        elif track.play_chords:
            _render_held_chords(lambda name: canvas, score, track, skipped)
        else:
            _render_hits(lambda name: canvas, score, track, skipped)
    if warnings is not None:
        warnings.extend(skipped.warnings() + range_warnings(score))
    if canvas.wrap:
        return _finish(_tone_filter(canvas.data, score.lowpass, score.highpass))
    x = canvas.data[canvas.before :]
    padded = np.concatenate([x, np.zeros((RATE, 2))])
    filtered = _tone_filter(padded, score.lowpass, score.highpass)[: len(x)]
    return _finish(_one_shot_end(filtered, score.samples))


def render_music_stems(score: MusicScore, on_stem: Callable[[str, np.ndarray], None], warnings: list[str] | None = None) -> tuple[np.ndarray, float]:
    """The score played track by track (for ``vidgen music check``): every track is
    rendered alone and handed to ``on_stem(name, sound)`` (float64 ``(n, 2)``, its one pass of
    ``score.samples``, *before* the master filter and the final level), then summed. Returns
    the mix (:func:`mix_track_stems`: :func:`render_music_score`'s within rounding) and the
    linear gain that set it to -28 LUFS
    (to apply to the stems' measures, with the master filter's response). One track's buffer at
    a time, so memory stays that of a render."""

    def stems() -> Iterator[TrackStem]:
        for track in score.tracks:
            stem = render_track_stem(score, track.name)
            on_stem(track.name, stem.data[stem.before : stem.before + score.samples])
            yield stem

    out, facts = mix_track_stems(score, stems(), warnings)
    return out, facts.gain
