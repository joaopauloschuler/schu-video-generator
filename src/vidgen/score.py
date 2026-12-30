"""Composed music as notes: a :class:`Score` of parts, each an instrument of the Synthesizer
(:mod:`vidgen.studio.instruments`), timed in beats. Pure data and arithmetic; :mod:`vidgen.synth` plays it, and
:func:`write_midi` exports it as a Standard MIDI File.

A *beat* is a quarter note throughout (MIDI's convention, whatever the time signature):
``tempo`` is in quarter notes per minute and a bar of 6/8 lasts 3 beats.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fileio import write_bytes_atomic
from vidgen.studio.instruments import find_instrument, midi_program
from vidgen.studio.theory import pitch_class

#: Ticks per beat of the exported MIDI file.
TICKS_PER_BEAT = 480
#: Bumped when the meaning of a score's fields changes, so cached renders are not reused.
FORMAT_VERSION = 2
#: Tonic names of the key signatures, by sharps (negative: flats) from -7 to 7.
_MAJOR_KEYS = ("Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#")
_MINOR_KEYS = ("Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#", "G#", "D#", "A#")
_KEY = re.compile(r"^([A-G][#b]?) (major|minor)$")


def _check(ok: bool, message: str) -> None:
    if not ok:
        raise VidgenError(f"score: {message}")


def _check_time_signature(time_signature: tuple[int, ...]) -> None:
    numerator, denominator = time_signature
    _check(1 <= numerator <= 32 and denominator in (1, 2, 4, 8, 16, 32), f"time signature {numerator}/{denominator} is not valid")


@dataclass(frozen=True)
class Note:
    """One note: ``start`` and ``length`` in beats, ``pitch`` a MIDI key (a drum part: the GM
    percussion key, e.g. 36 kick, 38 snare, 42 closed hi-hat), ``velocity`` 1-127."""

    start: float
    length: float
    pitch: int
    velocity: int = 90

    def __post_init__(self) -> None:
        _check(self.start >= 0 and math.isfinite(self.start), f"note start {self.start} must be 0 or more beats")
        _check(self.length > 0 and math.isfinite(self.length), f"note length {self.length} must be above 0 beats")
        _check(0 <= self.pitch <= 127, f"note pitch {self.pitch} must be 0-127")
        _check(1 <= self.velocity <= 127, f"note velocity {self.velocity} must be 1-127")

    @property
    def end(self) -> float:
        """The beat where the note stops."""
        return self.start + self.length


@dataclass(frozen=True)
class Part:
    """One instrument's notes. ``instrument``: its name in the Synthesizer, with ``settings`` as ``(name, value)``
    pairs. ``volume``: its loudness in dB against the other parts, whatever the instrument and its notes; ``pan`` -1 (left)
    to 1 (right); ``reverb`` the level of its reverb, 0-1."""

    name: str
    notes: tuple[Note, ...]
    instrument: str = "grand_piano"
    settings: tuple[tuple[str, float | str], ...] = ()
    volume: float = 0.0
    pan: float = 0.0
    reverb: float = 0.2

    def __post_init__(self) -> None:
        object.__setattr__(self, "notes", tuple(self.notes))
        _check(bool(self.name), "a part needs a name")
        _check(-60 <= self.volume <= 12, f"part {self.name!r}: volume {self.volume} dB must be -60 to 12")
        _check(-1 <= self.pan <= 1, f"part {self.name!r}: pan {self.pan} must be -1 to 1")
        _check(0 <= self.reverb <= 1, f"part {self.name!r}: reverb {self.reverb} must be 0 to 1")

    @property
    def drums(self) -> bool:
        """Whether it is a drum kit: its notes' pitches are General MIDI drum keys."""
        return bool(find_instrument(self.instrument).hits)

    @property
    def end(self) -> float:
        """The beat where the part's last note stops (0 without notes)."""
        return max((n.end for n in self.notes), default=0.0)


@dataclass(frozen=True)
class Section:
    """A named stretch of the score from beat ``start`` (to the next section or the end);
    ``tempo`` (quarter notes per minute), ``key`` and ``time_signature`` change the score's from
    there on (the key and time signature only in the exported MIDI file: the notes carry the
    music)."""

    name: str
    start: float
    tempo: float | None = None
    key: str | None = None
    time_signature: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        _check(self.start >= 0, f"section {self.name!r}: start {self.start} must be 0 or more beats")
        _check(self.tempo is None or 20 <= self.tempo <= 300, f"section {self.name!r}: tempo {self.tempo} must be 20-300")
        if self.key is not None:
            key_signature(self.key)
        if self.time_signature is not None:
            object.__setattr__(self, "time_signature", tuple(self.time_signature))
            _check_time_signature(self.time_signature)


@dataclass(frozen=True)
class Score:
    """A piece of music: ``tempo`` (quarter notes per minute), ``time_signature`` (numerator,
    denominator), ``key`` (``"<tonic> major|minor"``, e.g. ``"F# minor"``, ``"Bb major"``), its
    parts and sections, and its ``length`` in beats (default: the last note's end rounded up
    to a whole bar)."""

    tempo: float
    parts: tuple[Part, ...]
    time_signature: tuple[int, int] = (4, 4)
    key: str = "C major"
    sections: tuple[Section, ...] = field(default=())
    length: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "parts", tuple(self.parts))
        object.__setattr__(self, "sections", tuple(sorted(self.sections, key=lambda s: s.start)))
        object.__setattr__(self, "time_signature", tuple(self.time_signature))
        _check(20 <= self.tempo <= 300, f"tempo {self.tempo} must be 20-300 quarter notes per minute")
        _check_time_signature(self.time_signature)
        self.key_signature()  # checks the key
        names = [p.name for p in self.parts]
        _check(len(set(names)) == len(names), f"part names must differ: {names}")
        _check(self.length is None or self.length > 0, f"length {self.length} must be above 0 beats")

    @property
    def bar_beats(self) -> float:
        """Beats (quarter notes) per bar."""
        numerator, denominator = self.time_signature
        return numerator * 4 / denominator

    @property
    def length_beats(self) -> float:
        """The score's length in beats: ``length``, else the last note's end rounded up to a
        whole bar (at least one bar)."""
        if self.length is not None:
            return self.length
        last = max((p.end for p in self.parts), default=0.0)
        return max(1, math.ceil(last / self.bar_beats - 1e-9)) * self.bar_beats

    @property
    def length_seconds(self) -> float:
        """The score's length in seconds."""
        return self.seconds_at(self.length_beats)

    def tempo_changes(self) -> list[tuple[float, float]]:
        """``(beat, tempo)`` from beat 0 on, one entry per tempo change, in order."""
        changes = [(0.0, float(self.tempo))]
        for section in self.sections:
            if section.tempo is None:
                continue
            if section.start <= changes[-1][0]:
                changes[-1] = (changes[-1][0], float(section.tempo))
            else:
                changes.append((section.start, float(section.tempo)))
        return changes

    def seconds_at(self, beat: float) -> float:
        """The time in seconds of ``beat`` (following the tempo changes)."""
        seconds = 0.0
        changes = self.tempo_changes()
        for k, (start, tempo) in enumerate(changes):
            stop = changes[k + 1][0] if k + 1 < len(changes) else math.inf
            if beat <= start:
                break
            seconds += (min(beat, stop) - start) * 60.0 / tempo
        return seconds

    def key_signature(self) -> tuple[int, bool]:
        """``(sharps, minor)``: the number of sharps of ``key`` (negative: flats) and whether it
        is minor. :class:`VidgenError` for a key that has no standard signature (e.g. D# major)."""
        return key_signature(self.key)

    @property
    def tonic(self) -> int:
        """The key's tonic as a pitch class (0 = C ... 11 = B)."""
        return pitch_class(self.key.split()[0])

    def to_dict(self) -> dict[str, Any]:
        """The score as plain JSON data (what :meth:`fingerprint` hashes)."""
        return asdict(self)

    def fingerprint(self) -> str:
        """SHA-256 (hex) of the score's content and :data:`FORMAT_VERSION`."""
        text = json.dumps({"format": FORMAT_VERSION, "score": self.to_dict()}, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def key_signature(key: str) -> tuple[int, bool]:
    """``(sharps, minor)`` of a key written ``"<tonic> major|minor"``; :class:`VidgenError` for
    another form or a key without a standard signature (e.g. D# major)."""
    match = _KEY.match(key)
    _check(match is not None, f"key {key!r} must be '<tonic> major' or '<tonic> minor' (e.g. 'F# minor', 'Bb major')")
    assert match is not None
    tonic, mode = match.groups()
    names = _MINOR_KEYS if mode == "minor" else _MAJOR_KEYS
    _check(tonic in names, f"key {key!r} has no standard key signature")
    return names.index(tonic) - 7, mode == "minor"


def _ticks(beat: float) -> int:
    return round(beat * TICKS_PER_BEAT)


def midi_volume(volume_db: float) -> int:
    """A part's ``volume`` (dB) as MIDI controller 7 (General MIDI: 40 log10(value / 127) dB;
    gains above 0 dB are written as 127)."""
    return max(0, min(127, round(127 * 10 ** (volume_db / 40))))


def midi_pan(pan: float) -> int:
    """A part's ``pan`` (-1 to 1) as MIDI controller 10 (0 left, 64 centre, 127 right)."""
    return max(0, min(127, round(64 + 63.5 * pan)))


def _varlen(number: int) -> bytes:
    """``number`` as MIDI writes a time or a length: 7 bits per byte, the highest first, all but the last with bit 7 set."""
    out = [number & 0x7F]
    while number := number >> 7:
        out.append(0x80 | number & 0x7F)
    return bytes(reversed(out))


def _meta(kind: int, data: bytes) -> bytes:
    return bytes((0xFF, kind)) + _varlen(len(data)) + data


def _track(events: list[tuple[int, bytes]]) -> bytes:
    """A track chunk of ``(tick, message)``; those of one tick keep their order."""
    data, now = bytearray(), 0
    for tick, message in sorted(events, key=lambda event: event[0]):
        data += _varlen(tick - now) + message
        now = tick
    data += _varlen(0) + _meta(0x2F, b"")
    return b"MTrk" + len(data).to_bytes(4, "big") + data


def _conductor(score: Score) -> bytes:
    """The first track: the tempo changes, the time and key signatures (the score's, then each section's changes) and a
    marker per section."""
    meters, keys = [(0, score.time_signature)], [(0, score.key)]
    events = [(_ticks(beat), _meta(0x51, round(60e6 / tempo).to_bytes(3, "big"))) for beat, tempo in score.tempo_changes()]
    for section in score.sections:
        tick = _ticks(section.start)
        events.append((tick, _meta(0x06, section.name.encode("utf-8"))))
        for changes, value in ((meters, section.time_signature), (keys, section.key)):
            if value is not None and value != changes[-1][1]:
                changes[:] = [c for c in changes if c[0] != tick] + [(tick, value)]
    events += [(tick, _meta(0x58, bytes((numerator, denominator.bit_length() - 1, 24, 8)))) for tick, (numerator, denominator) in meters]
    for tick, key in keys:
        sharps, minor = key_signature(key)
        events.append((tick, _meta(0x59, bytes((sharps % 256, minor)))))
    return _track(events)


def _part_track(part: Part, channel: int, port: int) -> bytes:
    """A part's track: its name, program, volume, pan and reverb (controllers 7, 10 and 91), then its notes."""
    events = [(0, _meta(0x03, part.name.encode("utf-8")))]
    if port:
        events.append((0, _meta(0x21, bytes((port,)))))
    events.append((0, bytes((0xC0 | channel, midi_program(part.instrument)))))
    for number, value in ((7, midi_volume(part.volume)), (10, midi_pan(part.pan)), (91, round(127 * part.reverb))):
        events.append((0, bytes((0xB0 | channel, number, value))))
    keys: dict[int, list[tuple[int, int, int]]] = {}   # per pitch: when it starts and ends, and its velocity
    for note in sorted(part.notes, key=lambda n: (n.start, n.end)):
        start, played = _ticks(note.start), keys.setdefault(note.pitch, [])
        if played and played[-1][1] > start:   # one key cannot sound twice: the earlier note ends here (struck together: the longer stays)
            before = played.pop()
            played += [(before[0], start, before[2])] if before[0] < start else []
        played.append((start, max(start + 1, _ticks(note.end)), note.velocity))
    notes = [(pitch, *times) for pitch, played in keys.items() for times in played]
    offs = [(end, bytes((0x80 | channel, pitch, 0))) for pitch, _, end, _ in notes]
    ons = [(start, bytes((0x90 | channel, pitch, velocity))) for pitch, start, _, velocity in notes]
    return _track(events + offs + ons)   # a note ends before the next one on its key starts


def midi_bytes(score: Score) -> bytes:
    """``score`` as a Standard MIDI File (type 1): a track of tempos, signatures and section markers, then one per part.
    Drum kits play on channel 10, the other parts on a channel each; past the 15 there are, on those of the next port."""
    tracks, counts = [_conductor(score)], {True: 0, False: 0}
    for part in score.parts:
        port, channel = (counts[True], 9) if part.drums else divmod(counts[False], 15)
        counts[part.drums] += 1
        tracks.append(_part_track(part, channel + (channel >= 9 and not part.drums), port))
    header = b"".join(number.to_bytes(2, "big") for number in (1, len(tracks), TICKS_PER_BEAT))
    return b"MThd" + len(header).to_bytes(4, "big") + header + b"".join(tracks)


def write_midi(score: Score, path: Path) -> Path:
    """Write ``score`` as a Standard MIDI File (:func:`midi_bytes`) to ``path``; returns ``path``."""
    write_bytes_atomic(path, midi_bytes(score))
    return path
