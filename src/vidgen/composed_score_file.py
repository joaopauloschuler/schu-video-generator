"""A composed piece as an editable score file (``vidgen music preview --mood M --score FILE``): the notes of a
:class:`~vidgen.composer.Piece` written in the language of :mod:`vidgen.studio.score_file`, a section per phrase and a
track per part, to start a piece of one's own from.

Pitches, instruments, settings and levels are the piece's; starts are its own grid. Lengths are rounded to the steps, and
the small chance changes of each note's loudness become accents (``!``, ``?``, ``accent:``).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from vidgen.composer import BASS_PATTERNS, CHORD_PATTERNS, DRUM_PATTERNS, Chord, Piece, _spell
from vidgen.errors import VidgenError
from vidgen.score import Note, Part
from vidgen.studio import theory
from vidgen.studio.instruments import find_instrument
from vidgen.studio.kit import hit_name
from vidgen.studio.patterns import ACCENT_GAIN, DYNAMICS, SOFT_GAIN, note_dynamic
from vidgen.studio.theory import note_number, pitch_class

#: The drum keys that keep time (hi-hats, cabasa) and the name of the track they get: a step has one loudness, and they are
#: much softer than the kick they often meet.
_TIMEKEEPERS = {42: "hats", 44: "hats", 69: "shaker"}
#: How much louder (dB) than a plain step an accented and a soft one are, by their mark in the steps.
_TOUCHES = {"": 0.0, "!": 20 * math.log10(ACCENT_GAIN), "?": 20 * math.log10(SOFT_GAIN)}
#: What a mark costs against a rounded loudness (dB squared): where both do, a plain step is easier to read.
_MARK_PRICE = 1.0
#: The finest step, in beats.
_FINEST = 0.25


@dataclass(frozen=True)
class _Hit:
    """What sounds from one step on: ``start`` and ``length`` in beats from the section's start, the pitches from the
    lowest up, how loud it usually is there, in dB against an unmarked note, and the mark for that (:data:`_TOUCHES`)."""

    start: float
    length: float
    pitches: tuple[int, ...]
    db: float
    touch: str = ""


@dataclass
class _Track:
    """A track being written: its hits per section, and the lines of its YAML."""

    name: str
    part: Part
    words: str
    sections: list[list[_Hit]]
    mark: str         # the dynamic of its plain steps, and the dB they are louder: part of the track's volume
    residual: float
    lines: list[str]


def score_file_text(piece: Piece) -> str:
    """``piece`` as the YAML text of a score file. It plays every track once, to write the volumes that give each part the
    loudness it has in the piece."""
    from vidgen.loudness import integrated_loudness
    from vidgen.studio.render import render_track_stem
    from vidgen.studio.score_file import parse_music_score
    from vidgen.yamlload import load_yaml

    tracks = [track for part in piece.score.parts if part.notes for track in _tracks(piece, part)]
    if not tracks:
        raise VidgenError("music preview --score: the piece has no notes")
    score = parse_music_score(load_yaml(_text(piece, tracks, {t.name: t.residual for t in tracks})), "the composed piece")
    volumes: dict[str, float] = {}
    first: float | None = None
    for part in piece.score.parts:
        own = [t for t in tracks if t.part is part]
        if own:
            sound = np.sum([render_track_stem(score, t.name, fast_fft=True).data for t in own], axis=0)
            gain = part.volume - integrated_loudness(sound)
            first = gain + own[0].residual if first is None else first   # the first track stays at 0 dB; the piece is set to a level as a whole
            volumes.update({t.name: round(2 * (gain - first + t.residual)) / 2 for t in own})
    return _text(piece, tracks, volumes)


# ----- the file ---------------------------------------------------------------------------------


def _text(piece: Piece, tracks: Sequence[_Track], volumes: Mapping[str, float]) -> str:
    mood, meter = piece.mood, piece.mood.meter
    split = any(length != meter for _, length, _ in piece.harmony)
    lines = [
        f"# A {mood.name} piece composed by schu-video-generator (mood {mood.name}, seed {piece.seed}), written as a score file to make your own.",
        "# Every section is a phrase of the tune: a question ends on V, its answer on I; sections with the same letter share",
        "# chords and a motif. The last bar turns back to the start, so the piece loops.",
        "#",
        "# To read `steps:`: | parts the bars, and the symbols of a bar share it equally: keep their number when you change some.",
        "#   F5     a note of the tune, by name            1 3 5 7  root, third, fifth, seventh of the chord that sounds",
        "#   -      the note before goes on                x        the chord's bass note (in a tuned track)",
        "#   .      silence                                1' 5,    an octave up, an octave down (from the track's octave:)",
        "#   1+3+5  together                               5! 5?    accented, soft; [mp] how loud the track is played",
        '#   accent: "8" accents the first of every 8 steps.',
        "#",
        "# To change:",
        "#   the tune        the steps of `melody`, section by section",
        "#   the chords      a section's `progression`; the other tracks follow (the key too), the tune does not",
        "#   an instrument   `instrument:` (vidgen music patches lists them) and its `settings:`, which other instruments may not have",
        "#   the drums       hits by name (vidgen music patches kit); a track goes when you delete it",
        "#   the length      `tempo`, or one more section in `sections:` with a name of its own, and steps under that name in every",
        "#                   track that has no `steps:` for all sections",
        "# Change one thing at a time and compare with a copy: vidgen music check FILE --compare COPY",
        "version: 1",
        f"title: {mood.name.capitalize()} piece in {piece.key.name}",
        f'description: "{mood.character[0].upper()}{mood.character[1:]}: {mood.use}."',
        f"key: {piece.key.name}",
        f"tempo: {piece.tempo:g}",
        f"time: {meter}/4",
        f"seed: {piece.seed}",
        "master: {lowpass: 16000, highpass: 20}   # open, as composed; a lowpass of 4500 to 6000 is softer under a voice",
        "sections:" + (f"   # a chord lasts a bar, or the beats after its colon ({_split_example(piece)})" if split else "   # a chord a bar"),
    ]
    for name, start, bars in _sections(piece):
        chords = [(length, chord) for at, length, chord in piece.harmony if start <= at < start + bars * meter]
        text = " ".join(chord.symbol + ("" if length == meter else f":{length:g}") for length, chord in chords)
        lines.append(f'  - {{name: {name}, bars: {bars}, progression: "{text}"}}')
    lines.append("tracks:")
    for track in tracks:
        lines += [f"  # {track.words}", f"  {track.name}:", f"    instrument: {track.part.instrument}"]
        lines += [f"    volume: {volumes[track.name]:g}"] if volumes[track.name] else []
        lines += [f"    {line}" for line in track.lines]
    return "\n".join(lines) + "\n"


def _split_example(piece: Piece) -> str:
    length, chord = next((length, chord) for _, length, chord in piece.harmony if length != piece.mood.meter)
    return f"{chord.symbol}:{length:g}"


def _sections(piece: Piece) -> list[tuple[str, float, int]]:
    """``(name, first beat, bars)`` of each phrase."""
    starts = [s.start for s in piece.score.sections] + [piece.score.length_beats]
    return [(s.name.lower().replace(" ", "_"), s.start, round((end - s.start) / piece.mood.meter)) for s, end in zip(piece.score.sections, starts[1:])]


# ----- a part as tracks ----------------------------------------------------------------------------


def _tracks(piece: Piece, part: Part) -> list[_Track]:
    """The part's track; a drum kit's two when it also keeps time (:data:`_TIMEKEEPERS`)."""
    mood = piece.mood
    if not part.drums:
        words = {
            "melody": f"The tune: {mood.melody_words}.",
            "chords": f"The chords: {CHORD_PATTERNS[mood.chords]}{', and wherever a chord begins' if mood.chords in ('block', 'oompah', 'strum') else ''}.",
            "pad": f"A quiet bed of {CHORD_PATTERNS['pad']}, each inversion near the one before.",
            "bass": f"The bass: {BASS_PATTERNS[mood.bass]}.",
        }[part.name]
        return [_track(piece, part, part.name, words, part.notes)]
    words = f"The drums: {DRUM_PATTERNS[mood.drums].words}; the last bar of a phrase has a fill."
    ticks = [n for n in part.notes if n.pitch in _TIMEKEEPERS]
    beats = [n for n in part.notes if n.pitch not in _TIMEKEEPERS]
    out = [_track(piece, part, part.name, words, beats)] if beats else []
    if ticks:
        out.append(_track(piece, part, _TIMEKEEPERS[ticks[0].pitch], "The part of the same drums that keeps time, softly.", ticks))
    return out


def _track(piece: Piece, part: Part, name: str, words: str, notes: Sequence[Note]) -> _Track:
    sections, plain = _touched(_hits(piece, part, notes))
    mark = min(DYNAMICS, key=lambda m: abs(DYNAMICS[m] - plain))
    track = _Track(name, part, words, sections, mark, plain - DYNAMICS[mark], [])
    meter = piece.mood.meter
    settings = _settings(piece, part, notes)
    if settings:
        track.lines.append(f"settings: {_flow(settings)}")
    if part.pan:
        track.lines.append(f"pan: {part.pan:g}")
    if part.reverb:
        from vidgen.synth import _ROOM

        track.lines.append(f"reverb: {_flow({'mix': part.reverb, **_ROOM})}")
    if part.drums:
        grids = {max(meter, _steps_per_bar(meter, bar, lengths=False)) for hits in sections for bar in _by_bar(hits, meter)}
        accent = _accent(meter, grids.pop(), sections) if len(grids) == 1 else None
    else:
        per_bar = _steps_per_bar(meter, [hit for hits in sections for hit in hits])
        accent = _accent(meter, per_bar, sections)
    if accent:
        track.lines.append(f'accent: "{accent}"')
        track.sections = sections = [[replace(h, touch="") for h in hits] for hits in sections]
    if part.drums:
        steps = [_drum_bars(hits, bars, meter) for hits, (_, _, bars) in zip(sections, _sections(piece))]
    else:
        octave = _best_octave(piece, track)
        if octave != (find_instrument(part.instrument).octave or 3):
            track.lines.append(f"octave: {octave}")
        steps = [_note_bars(piece, track, k, per_bar, octave) for k in range(len(sections))]
    track.lines += _steps_lines(piece, "" if track.mark == "mf" else f"[{track.mark}] ", steps)
    return track


def _flow(values: Mapping[str, Any]) -> str:
    return "{" + ", ".join(f"{k}: {v:g}" if isinstance(v, (int, float)) else f"{k}: {v}" for k, v in values.items()) + "}"


def _settings(piece: Piece, part: Part, notes: Sequence[Note]) -> dict[str, Any]:
    """The part's settings, with what its notes ask of the instrument besides: notes that sound on over the next ones
    (``ring``) and chords struck string by string (``strum``), where the instrument has these settings."""
    known, settings = find_instrument(part.instrument).settings, dict(part.settings)
    beat = 60 / piece.tempo
    if part.drums:
        return settings
    ordered = sorted(notes, key=lambda n: n.start)
    overlap = float(np.median([a.end - b.start for a, b in zip(ordered, ordered[1:]) if b.start - a.start > _FINEST / 2] or [0.0]))
    if overlap > 0.01 and "ring" in known:
        settings["ring"] = round(min(float(settings.get("ring", known["ring"].default)) + overlap * beat, known["ring"].high), 2)
    stagger = min((b.start - a.start for a, b in zip(ordered, ordered[1:]) if 0 < b.start - a.start < _FINEST / 2), default=0.0)
    if stagger and "strum" in known:
        settings["strum"] = round(stagger * beat, 3)
    return settings


def _hits(piece: Piece, part: Part, notes: Sequence[Note]) -> list[list[_Hit]]:
    """Per section, the notes that start on one step as one :class:`_Hit`. A hit's
    loudness is the mean of those at its place in the bar (drums: with the same hits), which leaves the chance out."""
    meter = piece.mood.meter
    groups: dict[float, list[Note]] = {}
    for note in notes:
        groups.setdefault(round(note.start / _FINEST) * _FINEST, []).append(note)
    starts = sorted(groups)
    spans = _sections(piece)

    def place(start: float) -> tuple[Any, ...]:
        if not part.drums:
            return (start % meter,)
        ends = {first + bars * meter for _, first, bars in spans}
        return (start % meter, tuple(sorted(n.pitch for n in groups[start])), start - start % meter + meter in ends)

    loudness: dict[tuple[Any, ...], list[float]] = {}
    for start in starts:
        loudness.setdefault(place(start), []).extend(note_dynamic(n.velocity) for n in groups[start])
    following = dict(zip(starts, starts[1:]))
    out: list[list[_Hit]] = []
    for _, first, bars in spans:
        inside = [s for s in starts if first <= s < first + bars * meter]
        out.append([
            _Hit(s - first, min(max(n.end for n in groups[s]), following.get(s, piece.score.length_beats)) - s,
                 tuple(sorted(n.pitch for n in groups[s])), float(np.mean(loudness[place(s)])))
            for s in inside
        ])
    return out


def _touched(sections: Sequence[Sequence[_Hit]]) -> tuple[list[list[_Hit]], float]:
    """The hits with the touch each needs, and the loudness of a plain step (dB): the one that leaves the least to round,
    with few marks."""
    found = np.array([hit.db for hits in sections for hit in hits])
    offsets = np.array(list(_TOUCHES.values()))
    price = np.array([_MARK_PRICE if touch else 0.0 for touch in _TOUCHES])

    def error(plain: float) -> float:
        return float(((found[:, None] - plain - offsets) ** 2 + price).min(axis=1).sum())

    plain = float(min(np.arange(found.min() - 4, found.max() + 7, 0.25), key=error))

    def touch(db: float) -> str:
        return list(_TOUCHES)[int(np.argmin((db - plain - offsets) ** 2 + price))]

    return [[replace(h, touch=touch(h.db)) for h in hits] for hits in sections], plain


# ----- steps ------------------------------------------------------------------------------------


def _held(length: float, step: float) -> int:
    return max(1, round(length / step - 1e-6))


def _steps_per_bar(meter: int, hits: Sequence[_Hit], lengths: bool = True) -> int:
    """The fewest steps a bar needs so that every hit starts on one and, with ``lengths``, ends near one."""
    options = [1, 2, 4, 8, 16] if meter == 4 else [1, meter, 2 * meter, 4 * meter]
    for count in options:
        step = meter / count
        on = all(abs(h.start / step - round(h.start / step)) < 1e-6 for h in hits)
        if on and all(not lengths or abs(_held(h.length, step) * step - h.length) <= max(0.15, 0.12 * h.length) + 1e-6 for h in hits):
            return count
    return options[-1]


def _accent(meter: int, per_bar: int, sections: Sequence[Sequence[_Hit]]) -> str | None:
    """The ``accent:`` groups, when the accented hits are all those on certain steps, the first of the bar among them."""
    at: dict[int, set[bool]] = {}
    for hit in (h for hits in sections for h in hits):
        if hit.touch == "?":
            return None
        at.setdefault(round(hit.start % meter / meter * per_bar), set()).add(hit.touch == "!")
    loud = sorted(step for step, found in at.items() if found == {True})
    if not loud or loud[0] != 0 or any(len(found) > 1 for found in at.values()):
        return None
    groups = [b - a for a, b in zip(loud, [*loud[1:], per_bar])]
    return str(groups[0]) if len(set(groups)) == 1 else "+".join(map(str, groups))


def _by_bar(hits: Sequence[_Hit], meter: int, bars: int = 0) -> list[list[_Hit]]:
    """``hits`` bar by bar (``bars`` at least), their starts counted from the bar's."""
    out: list[list[_Hit]] = [[] for _ in range(max([bars, *(int(h.start // meter) + 1 for h in hits)]))]
    for hit in hits:
        out[int(hit.start // meter)].append(replace(hit, start=hit.start % meter))
    return out


def _bars(hits: Sequence[_Hit], bars: int, meter: int, per_bar: int, write: Any) -> list[str]:
    """``hits`` as the text of each bar, every step a symbol; ``write``: a hit's."""
    step = meter / per_bar
    cells = ["."] * (bars * per_bar)
    for hit in hits:
        at = round(hit.start / step)
        cells[at] = write(hit)
        for k in range(at + 1, min(at + _held(hit.length, step), len(cells))):
            cells[k] = "-"
    beat = per_bar // meter
    within = "" if beat == 4 and all(len(cell) < 5 for cell in cells) else " "   # single notes in sixteenths: a group per beat
    out = []
    for b in range(bars):
        row = cells[b * per_bar : (b + 1) * per_bar]
        out.append((" " if beat < 4 or not within else "  ").join(within.join(row[k : k + max(beat, 1)]) for k in range(0, per_bar, max(beat, 1))))
    return out


def _drum_bars(hits: Sequence[_Hit], bars: int, meter: int) -> list[str]:
    """A drum kit's bars, each on the coarsest steps it fits: hits are not held."""
    out = []
    for bar in _by_bar(hits, meter, bars):
        per_bar = max(meter, _steps_per_bar(meter, bar, lengths=False))
        out += _bars([replace(h, length=meter / per_bar) for h in bar], 1, meter, per_bar, lambda h: "+".join(map(hit_name, h.pitches)) + h.touch)
    return out


def _note_bars(piece: Piece, track: _Track, section: int, per_bar: int, octave: int) -> list[str]:
    _, first, bars = _sections(piece)[section]

    def write(hit: _Hit) -> str:
        chord = piece.chord_at(first + hit.start)
        return "+".join(_pitch_text(piece, track.part.name, p, chord, octave) for p in hit.pitches) + hit.touch

    return _bars(track.sections[section], bars, piece.mood.meter, per_bar, write)


def _steps_lines(piece: Piece, mark: str, sections: Sequence[Sequence[str]]) -> list[str]:
    """The ``steps:`` of a track: the pattern most sections play, then those of the others."""
    patterns = []
    for bars in sections:
        period = next(p for p in range(1, len(bars) + 1) if len(bars) % p == 0 and all(bar == bars[k % p] for k, bar in enumerate(bars)))
        patterns.append((mark + bars[0], *bars[1:period]))
    common, count = Counter(patterns).most_common(1)[0]
    shared = count > 1 or len(patterns) == 1
    lines = _steps(common, "") if shared else []
    others = [line for (name, _, _), pattern in zip(_sections(piece), patterns) if not shared or pattern != common
              for line in ([f"  {name}:"] + _steps(pattern, "    "))]
    return lines + (["sections:", *others] if others else [])


def _steps(bars: Sequence[str], indent: str) -> list[str]:
    """``steps:`` in one line, or a line per bar when that is too long to read."""
    text = " | ".join(bars)
    if len(text) <= 110:
        return [f'{indent}steps: "{text}"']
    start = f"{indent}steps: ["
    lines = [(" " * len(start) if k else start) + f'"{bar}"' for k, bar in enumerate(bars)]
    return [f"{line}," for line in lines[:-1]] + [lines[-1] + "]"]


# ----- pitches -----------------------------------------------------------------------------------


def _octaves(count: int) -> str:
    return "'" * count if count > 0 else "," * -count


def _pitch_text(piece: Piece, role: str, pitch: int, chord: Chord, octave: int) -> str:
    """``pitch`` as a step: the tune's by name; the others' as a tone of ``chord``, the bass's lowest as ``x``."""
    if role != "melody":
        found = theory.parse_chord(chord.symbol, piece.key)
        if role == "bass" and (pitch - found.bass) % 12 == 0:
            return "x" + _octaves((pitch - found.bass) // 12 - octave - 1)
        for degree in (1, 3, 5, 7, 9):
            if degree != 7 and degree != 9 or len(found.intervals) > 3:
                above = pitch - found.root - theory.degree_interval(found, piece.key, degree)
                if above % 12 == 0:
                    return str(degree) + _octaves(above // 12 - octave - 1)
    return _note_text(piece, pitch, chord)


def _note_text(piece: Piece, pitch: int, chord: Chord) -> str:
    """``pitch`` by name, spelled as the chord and the key have it (F# in D major, C# over A7 in D minor)."""
    for degree, tone in (*chord.tones, *enumerate(piece.key.scale)):
        if tone == pitch % 12:
            name = _spell(piece.key, degree, tone)
            if len(name) <= 2:
                letter = pitch - (pitch_class(name[0]) + name.count("#") - name.count("b"))
                return f"{name}{letter // 12 - 1}"
    return theory.note_name(pitch, piece.key.flats)


def _best_octave(piece: Piece, track: _Track) -> int:
    """The ``octave:`` that leaves the fewest octave marks in the steps (the instrument's own for a tune by name)."""
    own = find_instrument(track.part.instrument).octave or 3
    if track.part.name == "melody":
        return own
    firsts = [first for _, first, _ in _sections(piece)]

    def marks(octave: int) -> int:
        return sum(text.count("'") + text.count(",") for first, section in zip(firsts, track.sections) for hit in section for p in hit.pitches
                   for text in [_pitch_text(piece, track.part.name, p, piece.chord_at(first + hit.start), octave)])

    return min(range(0, 9), key=lambda octave: (marks(octave), abs(octave - own)))
