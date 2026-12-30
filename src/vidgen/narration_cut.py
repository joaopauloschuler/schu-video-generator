"""Where each beat is said in one long recording (``vidgen narration import reading.m4a``): pure
functions on the words a speech-to-text provider heard and on the sound's levels.

1. :func:`find_takes`: for every beat, the stretches of heard words closest to its spoken text (an
   alignment free to start and end anywhere), compared as ``vidgen readback`` compares. A take is
   *complete* when its first and last word were heard and its error rate is at most
   :data:`MAX_ERROR_RATE`. A take whose words fit another beat better is not used: a short beat's
   words inside a longer line, or a line that differs from another beat's in one word.
2. :func:`choose_takes`: at most one complete take per beat, in the order of the video, that cover
   the most words, each the latest possible. So the last of several takes wins, also after "start
   again from beat 9", and a beat is never placed out of order.
3. :func:`cut_span`: the cut is at the quietest moment between the take and the words heard before
   and after it, then the silence at its ends is shortened.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any, NamedTuple

import numpy as np

from vidgen.pronunciation import Spoken
from vidgen.readback import BeatReadback, Edit, align, compare_beat
from vidgen.speech import estimate_word_times, syllables
from vidgen.stt import Transcript, TranscriptWord
from vidgen.text_units import timing_units, word_spans
from vidgen.textnorm import normalize_words

#: The word error rate up to which a take is complete, and above which it is doubtful.
MAX_ERROR_RATE = 0.2
DOUBTFUL_ERROR_RATE = 0.1
#: The share of a beat's words that may differ where a take is looked for.
MAX_WINDOW_ERRORS = 0.4
#: A first or last word heard as another one counts as heard from this likeness on (0-1).
ALIKE = 0.6

#: Seconds each value of :func:`sound_levels` covers.
LEVEL_SECONDS = 0.01
#: Seconds of silence kept at each end of a take.
MARGIN = 0.15
#: Seconds from a take's words within which the cut is made.
CUT_REACH = 1.0
#: Speech to text often stretches a word over the pause beside it: of a longer word only this many
#: seconds (or seconds per syllable, for a number such as 1,234,567), away from that pause, count.
LONGEST_WORD = 1.0
LONGEST_SYLLABLE = 0.3
#: Seconds of clear sound without a heard word that make a take doubtful.
MAX_UNHEARD = 0.5


class Line(NamedTuple):
    """A beat to find: its text as pronounced and the words heard for its voice sounds."""

    beat_id: str
    spoken: Spoken
    sounds: Collection[str] = ()


@dataclass(frozen=True)
class Take:
    """Heard words ``first`` to ``last`` (indices) as a take of a beat. ``ends_differ``: its first
    or last word was heard as a similar word; ``better_fit``: another beat that matches more of its words."""

    beat_id: str
    first: int
    last: int
    comparison: BeatReadback
    complete: bool
    ends_differ: bool
    better_fit: str | None = None

    @property
    def usable(self) -> bool:
        return self.complete and self.better_fit is None

    @property
    def matched(self) -> int:
        """How many words of the beat were heard, less the extra ones."""
        return self.comparison.words - self.comparison.errors

    def overlaps(self, other: Take) -> bool:
        return self.first <= other.last and other.first <= self.last


# ----- finding the takes ------------------------------------------------------------------------


def heard_words(transcript: Transcript) -> list[TranscriptWord]:
    """The transcript's words with times, one word each."""
    return [TranscriptWord(text, *times) for text, times in zip(transcript.word_texts(), transcript.word_times()) if times is not None]


def closest_windows(expected: Sequence[str], heard: Sequence[str]) -> list[tuple[int, int]]:
    """The stretches ``(start, end)`` of ``heard`` (``end`` not included) that differ from
    ``expected`` in the fewest words, at most :data:`MAX_WINDOW_ERRORS` of them; none overlap."""
    if not expected or not heard:
        return []
    numbers = {word: number for number, word in enumerate(dict.fromkeys([*expected, *heard]))}
    heard_numbers = np.array([numbers[word] for word in heard])
    # row[j]: errors * step + start of the best stretch that ends before heard word j
    step = len(heard) + 1
    ends = np.arange(step)
    row = ends.copy()
    for word in expected:
        following = row + step   # the expected word is missing
        following[1:] = np.minimum(following[1:], row[:-1] + step * (heard_numbers != numbers[word]))
        row = np.minimum.accumulate(following - step * ends) + step * ends   # extra heard words
    errors, starts = row // step, row % step
    found: list[tuple[int, int]] = []
    for end in sorted(np.flatnonzero(errors <= int(MAX_WINDOW_ERRORS * len(expected))), key=lambda end: (errors[end], -end)):
        start = int(starts[end])
        if start < end and all(end <= a or start >= b for a, b in found):
            found.append((start, int(end)))
    return found


def _end_edits(comparison: BeatReadback, language: str | None) -> list[Edit]:
    """The differences at the first or the last word of the beat."""
    sources = [token.source for token in normalize_words(timing_units(comparison.text), language)]
    if not sources:
        return []
    return [
        edit for edit in comparison.edits
        if edit.written and (edit.written_index <= sources[0] or edit.written_index + len(timing_units(edit.written)) > sources[-1])
    ]


def _take(line: Line, words: Sequence[TranscriptWord], first: int, last: int, language: str | None) -> Take:
    """The words ``first`` to ``last``, each end moved by up to two words where the comparison gets
    better (one word may be heard as two), as a take of ``line``."""

    def compared(a: int, b: int) -> Take:
        part = tuple(words[a : b + 1])
        transcript = Transcript(" ".join(word.text for word in part), part)
        comparison = compare_beat("", line.beat_id, line.spoken, transcript, language, line.sounds)
        ends = _end_edits(comparison, language)
        alike = all(edit.heard and SequenceMatcher(None, edit.expected, edit.heard, autojunk=False).ratio() >= ALIKE for edit in ends)
        return Take(line.beat_id, a, b, comparison, comparison.wer <= MAX_ERROR_RATE and alike, bool(ends))

    take = compared(first, last)
    if take.ends_differ:
        shifts = (0, 1, -1, 2, -2)   # min keeps the first of equals
        starts = [first + shift for shift in shifts if 0 <= first + shift <= last]
        take = min((compared(a, last) for a in starts), key=lambda t: t.comparison.errors)
        stops = [last + shift for shift in shifts if take.first <= last + shift < len(words)]
        take = min((compared(take.first, b) for b in stops), key=lambda t: t.comparison.errors)
    return take


def find_takes(lines: Sequence[Line], words: Sequence[TranscriptWord], language: str | None = None) -> dict[str, list[Take]]:
    """Beat id -> its takes in ``words``, also the incomplete ones, in the order they were said."""
    tokens = normalize_words([word.text for word in words], language)
    heard = [token.text for token in tokens]
    sources = [token.source for token in tokens] + [len(words)]
    found: dict[str, list[Take]] = {}
    for line in lines:
        # a transcript may show a term as it is written (K-Phi-3) or as it is said (kay fye three)
        forms = {tuple(token.text for token in normalize_words(timing_units(text), language)) for text in (line.spoken.spoken, line.spoken.text)}
        windows = {(sources[a], max(sources[b - 1], sources[b] - 1)) for form in forms for a, b in closest_windows(form, heard)}
        takes: list[Take] = []
        for take in sorted((_take(line, words, *window, language) for window in windows), key=lambda t: (t.comparison.errors, -t.last)):
            if not any(take.overlaps(other) for other in takes):
                takes.append(take)
        found[line.beat_id] = sorted(takes, key=lambda t: t.first)
    everything = [take for takes in found.values() for take in takes]
    return {beat_id: [replace(take, better_fit=_better_fit(take, everything)) for take in takes] for beat_id, takes in found.items()}


def _better_fit(take: Take, others: Iterable[Take]) -> str | None:
    """The beat of a take that has all the words of ``take`` and matches more of them, if any."""
    for other in others:
        if other.first <= take.first and take.last <= other.last and other.matched > take.matched:
            return other.beat_id
    return None


# ----- choosing one take per beat ---------------------------------------------------------------


def choose_takes(takes: Mapping[str, Sequence[Take]]) -> dict[str, Take]:
    """The usable takes that are in the order of the beats (the keys of ``takes``) and cover the
    most words, at most one per beat; of equal choices the latest takes."""
    order = {beat_id: number for number, beat_id in enumerate(takes)}
    usable = sorted((take for of_beat in takes.values() for take in of_beat if take.usable), key=lambda t: t.first)
    best: list[tuple[int, int, int | None]] = []   # of a choice ending with this take: words, sum of starts, the take before it
    for number, take in enumerate(usable):
        before = [
            (*best[i][:2], i) for i in range(number)
            if usable[i].last < take.first and order[usable[i].beat_id] < order[take.beat_id]
        ]
        covered, starts, previous = max(before, default=(0, 0, None))
        best.append((covered + take.comparison.words, starts + take.first, previous))
    current = max(range(len(best)), key=lambda i: best[i][:2], default=None)
    chosen: dict[str, Take] = {}
    while current is not None:
        chosen[usable[current].beat_id] = usable[current]
        current = best[current][2]
    return chosen


# ----- cutting ----------------------------------------------------------------------------------


def sound_levels(samples: np.ndarray, rate: int) -> np.ndarray:
    """The RMS level of each :data:`LEVEL_SECONDS` of mono ``samples``."""
    size = round(rate * LEVEL_SECONDS)
    count = len(samples) // size
    return np.sqrt(np.square(samples[: count * size].reshape(count, size)).mean(axis=1))


def _quietest(levels: np.ndarray, start: float, end: float, *, latest: bool) -> float:
    """The middle (seconds) of the quietest 50 ms between ``start`` and ``end``; of equal ones the
    first, or the ``latest``."""
    if end - start < 0.1:   # the words run together, and their times are not that exact
        start, end = start - 0.1, end + 0.1
    size = 5
    low = min(max(0, round(start / LEVEL_SECONDS)), max(0, len(levels) - size))
    part = levels[low : max(round(end / LEVEL_SECONDS), low + size)]
    energy = np.convolve(np.square(part), np.ones(min(size, len(part))), mode="valid")
    at = len(energy) - 1 - int(np.argmin(energy[::-1])) if latest else int(np.argmin(energy))
    return (low + at + size / 2) * LEVEL_SECONDS


def _latest_start(word: TranscriptWord, language: str | None) -> float:
    """When ``word`` starts if its time is stretched over a pause before it."""
    return max(word.start, word.end - max(LONGEST_WORD, LONGEST_SYLLABLE * syllables(word.text, language)))


def _earliest_end(word: TranscriptWord, language: str | None) -> float:
    """When ``word`` ends if its time is stretched over a pause after it."""
    return min(word.end, word.start + max(LONGEST_WORD, LONGEST_SYLLABLE * syllables(word.text, language)))


def cut_span(take: Take, words: Sequence[TranscriptWord], levels: np.ndarray, language: str | None = None) -> tuple[float, float]:
    """Start and end (seconds) of the audio of ``take``, with at most :data:`MARGIN` of silence at
    each end. ``words``: all heard words, so that no other take gets into it."""
    total = len(levels) * LEVEL_SECONDS
    first, last = _latest_start(words[take.first], language), _earliest_end(words[take.last], language)
    # the times of neighbouring words may overlap
    before = min(_earliest_end(words[take.first - 1], language), first) if take.first else 0.0
    after = max(_latest_start(words[take.last + 1], language), last) if take.last + 1 < len(words) else total
    start = _quietest(levels, max(before, first - CUT_REACH), first, latest=False)
    end = _quietest(levels, last, min(after, last + CUT_REACH), latest=True)
    low = round(start / LEVEL_SECONDS)
    part = levels[low : round(end / LEVEL_SECONDS)]
    if not part.size:
        return start, end
    peak, noise = part.max(), np.percentile(levels, 5)
    loud = np.flatnonzero(part > min(max(0.02 * peak, 2 * noise), 0.1 * peak))
    if loud.size:
        end = min(end, (low + loud[-1] + 1) * LEVEL_SECONDS + MARGIN)
        start = max(start, (low + loud[0]) * LEVEL_SECONDS - MARGIN)
    return float(start), float(end)


def is_cut_in_speech(levels: np.ndarray, span: tuple[float, float]) -> bool:
    """Whether ``span`` starts or ends while someone speaks: the reader made no pause there."""
    part = levels[round(span[0] / LEVEL_SECONDS) : round(span[1] / LEVEL_SECONDS)]
    return bool(part.size) and max(part[:5].min(), part[-5:].min()) > 0.1 * part.max()


def unheard_sound(
    take: Take, words: Sequence[TranscriptWord], levels: np.ndarray, span: tuple[float, float], language: str | None = None
) -> float:
    """Seconds of clear sound in ``span`` away from every heard word of ``take``: perhaps a false
    start that speech-to-text left out."""
    low, high = (round(seconds / LEVEL_SECONDS) for seconds in span)
    part = levels[low:high]
    if not part.size:
        return 0.0
    clear = part > 0.06 * part.max()
    for word in words[take.first : take.last + 1]:
        begin = _latest_start(word, language)
        clear[max(0, round((begin - 0.3) / LEVEL_SECONDS) - low) : max(0, round((word.end + 0.3) / LEVEL_SECONDS) - low)] = False
    return float(clear.sum() * LEVEL_SECONDS)


# ----- word times -------------------------------------------------------------------------------


def character_times(text: str, take: Take, words: Sequence[TranscriptWord], span: tuple[float, float], language: str | None = None) -> dict[str, Any]:
    """The times of the characters of ``text`` (what the voice would be sent for the beat) in the
    audio cut at ``span``, for :func:`vidgen.speech.write_alignment`: from the heard words, and
    estimated between them for words that were not heard."""
    comparison = take.comparison
    said = timing_units(comparison.spoken)
    heard: dict[int, tuple[float, float]] = {}
    for index, unit in comparison.heard_spoken.items():
        if unit is None:
            continue
        word = words[take.first + index]
        units = range(unit, comparison.heard_last[index] + 1)
        for number, timed in zip(units, estimate_word_times([said[i] for i in units], word.start, word.end, language)):
            start, end = heard.get(number, (timed.start, timed.end))
            heard[number] = min(start, timed.start), max(end, timed.end)
    spans = word_spans(text, units=True)
    units_of_text = [text[a:b] for a, b in spans]
    matched = {op.ref: heard[op.hyp] for op in align(units_of_text, said) if op.op == "equal" and op.ref is not None and op.hyp in heard}
    length = span[1] - span[0]
    times: list[tuple[float, float]] = []
    now = 0.0
    while len(times) < len(spans):
        number = len(times)
        if number in matched:
            start, end = (min(max(now, seconds - span[0]), length) for seconds in matched[number])
            times.append((start, end))
        else:
            following = min((i for i in matched if i > number), default=len(spans))
            until = max(now, min(matched[following][0] - span[0], length)) if following in matched else length
            times += [(timed.start, timed.end) for timed in estimate_word_times(units_of_text[number:following], now, until, language)]
        now = times[-1][1]
    return spread_over_characters(text, spans, times)


def spread_over_characters(text: str, spans: Sequence[tuple[int, int]], times: Sequence[tuple[float, float]]) -> dict[str, Any]:
    """The times of the characters of ``text`` for :func:`vidgen.speech.write_alignment`, from the ``times`` (start, end)
    of its pieces ``text[a:b]`` at ``spans``, in order: even within a piece, the end of the piece before between two."""
    starts, ends = np.zeros(len(text)), np.zeros(len(text))
    position, now = 0, 0.0
    for (a, b), (start, end) in zip(spans, times):
        starts[position:a] = ends[position:a] = now
        edges = np.linspace(start, end, b - a + 1)
        starts[a:b], ends[a:b] = edges[:-1], edges[1:]
        position, now = b, end
    starts[position:] = ends[position:] = now
    return {
        "characters": list(text),
        "character_start_times_seconds": [round(float(t), 3) for t in starts],
        "character_end_times_seconds": [round(float(t), 3) for t in ends],
    }
