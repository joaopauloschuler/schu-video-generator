"""Caption cues: a beat's narration cut into short, readable pieces.

Both the SRT file (:mod:`vidgen.subtitles`) and burned-in captions (the ``captions`` overlay)
use :func:`segment_cues`, so they show the same pieces: words are grouped into cues of at most
``max_lines`` lines (and ``max_words`` words), breaking where a reader expects a pause — after a
sentence, then after a comma / semicolon / dash, then before a conjunction or a preposition, and
never right after an article or a preposition. Among the ways to cut that fit, the one with
the cheapest breaks wins, with fuller cues and balanced lines preferred. Widths are in any unit
(characters for the SRT, Manim units for captions). The word lists depend on the video's
language (:mod:`vidgen.languages`; English when it has none, punctuation only for a language
without lists).

:func:`caption_cues` times the cues from the beat's word times (:mod:`vidgen.speech`): a cue
starts when its first word is spoken and stays until the next cue starts. Of a line that is cut
off, only the cues that start before the cut are kept.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from vidgen.languages import ends_in_period, language_rules, period_role
from vidgen.overlap import beat_speech_end
from vidgen.speech import WordTime, estimate_word_times
from vidgen.text_units import CJK_CHAR, text_columns, word_spans

_SENTENCE_END = re.compile(r"[.!?…。！？．][\"'”’»)\]」』）】〉》]*$")
_CLAUSE_END = re.compile(r"[,;:،、，；：][\"'”’»)\]」』）】〉》]*$|[-–—―]$")
_DASH = re.compile(r"^[-–—―]+$")
_CLEAN = re.compile(r"^[\"'“‘«„¿¡(\[]+|[\"'”’»)\].,;:!?…]+$")

_ENGLISH = language_rules(None)
#: English words a phrase starts with: a break before them is fine (other languages:
#: :func:`vidgen.languages.language_rules`).
CONJUNCTIONS = _ENGLISH.conjunctions
PREPOSITIONS = _ENGLISH.prepositions
#: English words that lean on the next one: a break right after them is bad.
CLINGING = _ENGLISH.clinging

#: Costs of a break (cue or line) by where it falls.
COST_SENTENCE = 0.0
COST_CLAUSE = 1.0
COST_CONJUNCTION = 2.0
COST_PREPOSITION = 3.0
COST_PLAIN = 4.5
COST_CLINGING = 9.0
#: A break between a lone dash and the word it belongs to (finite: the line may have no room).
COST_LONE_DASH = 100.0
#: Cost of each cue (fewer, fuller cues are better) and weight of an under-filled cue.
CUE_COST = 1.0
FILL_WEIGHT = 3.0
#: Weight of unequal line widths within a cue.
BALANCE_WEIGHT = 4.0
#: Cost of a sentence ending inside a line (the next one should start a line or a cue).
INNER_SENTENCE = 3.0
#: Slack when a cut is skipped for its cost: larger than any rounding error of the sums.
ROUNDING = 1e-6
#: Of a line that is cut off, a cue after the first is left out when it would start less than
#: this many seconds before the cut. The least such a cue is shown where the captions of a whole
#: line end before its words do (:func:`caption_ends`).
MIN_CUT_CUE = 0.1


def phrase_break_cost(before: str, after: str, language: str | None = None) -> float:
    """How bad a break between the words ``before`` and ``after`` is (0 after a sentence), in
    ``language`` (BCP-47; ``None``: English). Punctuation counts in every language; the word
    lists (conjunctions, prepositions, clinging articles) only where schu-video-generator has them: another language breaks plainly between any other words.
    The period of a title or an abbreviation is no sentence end (:func:`vidgen.languages.period_role`)."""
    if _SENTENCE_END.search(before):
        role = period_role(before, after, language) if ends_in_period(before) else "end"
        if role == "end":
            return COST_SENTENCE
        if role == "title":
            return COST_CLINGING
    if _CLAUSE_END.search(before) or _DASH.match(after) or after.startswith(("¿", "¡", "«")):
        return COST_CLAUSE
    rules = language_rules(language)
    word_before = _CLEAN.sub("", before).lower()
    word_after = _CLEAN.sub("", after).lower()
    if word_before in rules.clinging:
        return COST_CLINGING
    if word_after in rules.conjunctions:
        return COST_CONJUNCTION
    if word_after in rules.prepositions:
        return COST_PREPOSITION
    return COST_PLAIN


def _break_costs(words: Sequence[str], language: str | None) -> list[float]:
    """:func:`phrase_break_cost` after each word but the last, with lone dashes kept beside their
    word: the one before, or at the start and after a sentence (``foolish. — Steve Jobs``) the
    one after."""
    n = len(words)
    costs = [phrase_break_cost(words[k], words[k + 1], language) for k in range(n - 1)]
    k = 0
    while k < n:
        first = k
        while k < n and _DASH.match(words[k]):
            k += 1
        if k > first:   # words[first:k] are dashes
            leans_on_next = k < n and (first == 0 or costs[first - 1] == COST_SENTENCE)
            for at in range(first, k) if leans_on_next else range(max(first - 1, 0), k - 1):
                costs[at] = COST_LONE_DASH
        k += 1
    return costs


Lines = list[tuple[int, int]]


def segment_cues(
    words: Sequence[str],
    widths: Sequence[float],
    space: float,
    max_width: float,
    max_lines: int = 2,
    max_words: int | None = None,
    language: str | None = None,
    spaced: Sequence[bool] | None = None,
) -> list[Lines]:
    """``words`` (with their ``widths`` and the width of a ``space``) cut into cues of at most
    ``max_lines`` lines of ``max_width`` (and ``max_words`` words), breaking by the rules of
    ``language`` (:func:`phrase_break_cost`). Returns the cues, each a list of lines given as
    word index ranges ``(i, j)`` (``words[i:j]``). A word wider than ``max_width`` gets a line
    of its own (the caller shrinks it). For the units of a Chinese or Japanese text
    (:func:`~vidgen.text_units.timing_units`) ``spaced`` says which have a space before them
    (default: all), and a unit with such a character counts as half a word for ``max_words``. A lone
    dash counts as none and stays beside its word where that fits."""
    n = len(words)
    if n == 0:
        return []
    if max_lines < 1:
        raise ValueError("max_lines must be at least 1")
    cost_after = _break_costs(words, language)
    # Sums over the words before each index: widths, spaces, words, sentence ends.
    prefix = [0.0, *itertools.accumulate(map(float, widths))]
    spaces = [0, *itertools.accumulate(spaced if spaced is not None else [1] * n)]
    counts = [0.0, *itertools.accumulate(0.0 if _DASH.match(w) else 0.5 if CJK_CHAR.search(w) else 1.0 for w in words)]
    ends = [0, *itertools.accumulate(cost == COST_SENTENCE for cost in cost_after)]

    def width(i: int, j: int) -> float:
        return prefix[j] - prefix[i] + space * (spaces[j] - spaces[i + 1])

    def fits(i: int, j: int) -> bool:
        return j - i == 1 or width(i, j) <= max_width + 1e-9

    def inner(a: int, b: int) -> float:
        """Sentence ends inside the line ``words[a:b]`` (a new sentence should start a line)."""
        return INNER_SENTENCE * (ends[b - 1] - ends[a])

    def cuts_of(i: int, j: int, count: int, below: float) -> Iterator[list[int]]:
        """The ways to cut ``words[i:j]`` at ``count`` places into lines that fit, the earliest
        cuts first, without cuts that cost ``below`` or more by themselves."""
        if count == 0:
            if fits(i, j):
                yield []
            return
        for c in range(i + 1, j - count + 1):
            if not fits(i, c):
                break  # a longer line only gets wider
            left = below - cost_after[c - 1] - inner(i, c)
            if left > 0:
                for rest in cuts_of(c, j, count - 1, left):
                    yield [c, *rest]

    def lines_of(i: int, j: int, below: float) -> tuple[float, Lines] | None:
        """The best way to set ``words[i:j]`` as one cue (``None``: it does not fit, or costs
        ``below`` or more)."""
        if fits(i, j):
            return inner(i, j), [(i, j)]
        best: tuple[float, Lines] | None = None
        for count in range(1, min(max_lines, j - i)):
            for cuts in cuts_of(i, j, count, below if best is None else min(below, best[0] + ROUNDING)):
                edges = [i, *cuts, j]
                spans = list(zip(edges, edges[1:]))
                spread = [width(a, b) for a, b in spans]
                cost = sum(cost_after[c - 1] for c in cuts) + sum(inner(a, b) for a, b in spans)
                cost += BALANCE_WEIGHT * (max(spread) - min(spread)) / max_width
                if best is None or cost < best[0]:
                    best = (cost, spans)
        return best

    capacity = max_width * max_lines
    best: list[tuple[float, list[Lines]] | None] = [None] * (n + 1)
    best[0] = (0.0, [])
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            if j - i > 1 and (width(i, j) > capacity + 1e-9 or (max_words is not None and counts[j] - counts[i] > max_words)):
                break  # longer cues ending at j only get wider
            if best[i] is None:
                continue
            fill = min(width(i, j) / capacity, 1.0)
            if max_words is not None:
                fill = max(fill, (counts[j] - counts[i]) / max_words)
            under = FILL_WEIGHT * (1.0 - fill) ** 2
            after = cost_after[j - 1] if j < n else 0.0
            # What the lines may cost for this cue to be better than the best one ending at j.
            below = math.inf if best[j] is None else best[j][0] - (best[i][0] + CUE_COST + under + after) + ROUNDING
            found = lines_of(i, j, below) if below > 0 else None
            if found is None:
                continue
            cost = best[i][0] + found[0] + CUE_COST + under + after
            if best[j] is None or cost < best[j][0]:
                best[j] = (cost, [*best[i][1], found[1]])
    result = best[n]
    assert result is not None  # a word per cue always fits
    return result[1]


def _spaced(spans: Sequence[tuple[int, int]]) -> list[bool]:
    """Which of the units at ``spans`` of a text have a space before them (the first one too)."""
    return [k == 0 or start > spans[k - 1][1] for k, (start, _) in enumerate(spans)]


def _line_text(text: str, spans: Sequence[tuple[int, int]]) -> str:
    """The units at ``spans`` of ``text`` as one line, one space where the text has any."""
    return " ".join(text[spans[0][0] : spans[-1][1]].split())


def split_cues(
    text: str, width: int, max_lines: int = 2, max_words: int | None = None, language: str | None = None
) -> list[list[str]]:
    """``text`` cut by :func:`segment_cues` with widths in characters (a Chinese or Japanese
    one counts as two): the cues, each a list of lines."""
    spans = word_spans(text, units=True)
    units = [text[a:b] for a, b in spans]
    cues = segment_cues(units, [text_columns(u) for u in units], 1.0, float(width), max_lines, max_words, language, _spaced(spans))
    return [[_line_text(text, spans[i:j]) for i, j in lines] for lines in cues]


@dataclass(frozen=True)
class CaptionCue:
    """One caption: its ``lines`` and timed ``words`` (:class:`~vidgen.speech.WordTime`), shown
    from ``start`` to ``end`` (seconds, on the caller's clock)."""

    start: float
    end: float
    lines: tuple[str, ...]
    words: tuple[WordTime, ...]
    #: A speaker tag at the start of the first line (``"Ana:"``; not one of ``words``), or "".
    prefix: str = ""

    @property
    def text(self) -> str:
        """The lines joined by newlines."""
        return "\n".join(self.lines)


def caption_cues(
    text: str,
    start: float,
    end: float,
    *,
    words: Sequence[WordTime] | None = None,
    widths: Sequence[float] | None = None,
    space: float = 1.0,
    max_width: float = 42.0,
    max_lines: int = 2,
    max_words: int | None = None,
    until: float | None = None,
    prefix: str = "",
    prefix_width: float | None = None,
    language: str | None = None,
    cut: bool = False,
) -> list[CaptionCue]:
    """The cues of one beat whose narration runs ``start``..``end``: :func:`segment_cues` of its
    units (:func:`~vidgen.text_units.timing_units`: words, and Chinese or Japanese characters),
    with their ``widths`` (default: characters, a Chinese or Japanese one counting as two; a
    ``ValueError`` when there is not one per unit), timed by ``words`` (default, or when there is
    not one per unit: estimated over the beat, :func:`~vidgen.speech.estimate_word_times`).
    The first cue starts at ``start``, each other one when its first word is spoken; each lasts
    until the next starts and the last until ``until`` (default ``end``). ``prefix`` (a speaker tag such as ``"Ana:"``, of width
    ``prefix_width``, default its characters) starts the first line, glued to the first word
    so a cut never leaves it alone; it is not a timed word (``CaptionCue.prefix``). ``language``
    (BCP-47, ``None``: English) chooses the break rules and the syllable estimate. ``cut``: the line is cut off at ``end``
    (``words`` go on past it), so the cues that would start there or later are left out
    (:data:`MIN_CUT_CUE`). Of a line whose ``words`` go on past its last cue's end without a cut, the
    cues that would start too late to be seen start a little earlier."""
    spans = word_spans(text, units=True)
    tokens = [text[a:b] for a, b in spans]
    if not tokens:
        return []
    timed = list(words) if words is not None else estimate_word_times(tokens, start, end, language)
    if len(timed) != len(tokens):
        timed = estimate_word_times(tokens, start, end, language)
    sizes = list(widths) if widths is not None else [float(text_columns(w)) for w in tokens]
    if len(sizes) != len(tokens):
        raise ValueError(f"caption_cues: {len(sizes)} widths for {len(tokens)} units (one per timing_units(text))")
    prefix = " ".join(prefix.split())
    if prefix:
        sizes[0] += (float(text_columns(prefix)) if prefix_width is None else prefix_width) + space
    cues = segment_cues(tokens, sizes, space, max_width, max_lines, max_words, language, _spaced(spans))
    firsts = [lines[0][0] for lines in cues]
    starts = [start, *(max(timed[k].start, start) for k in firsts[1:])]
    if cut:
        shown = next((n for n in range(1, len(cues)) if starts[n] > end - MIN_CUT_CUE), len(cues))
        cues, starts = cues[:shown], starts[:shown]
    stop = end if until is None else until
    if not cut and timed[-1].end > stop + ROUNDING:
        late = next((n for n in range(1, len(cues)) if starts[n] > stop - MIN_CUT_CUE), len(cues))
        count = len(cues) - late
        first = max(stop - count * MIN_CUT_CUE, (starts[late - 1] + stop) / 2)
        starts[late:] = [first + (stop - first) * n / count for n in range(count)]
    out = []
    for n, lines in enumerate(cues):
        a, b = lines[0][0], lines[-1][1]
        cue_end = starts[n + 1] if n + 1 < len(cues) else max(stop, starts[n])
        texts = [_line_text(text, spans[i:j]) for i, j in lines]
        tag = prefix if n == 0 else ""
        if tag:
            texts[0] = f"{tag} {texts[0]}"
        out.append(CaptionCue(starts[n], cue_end, tuple(texts), tuple(timed[a:b]), tag))
    return out


# ----- overlapping lines -------------------------------------------------------

#: Most cues shown at once when lines overlap (the newest ones).
MAX_STACK = 2
#: Lines that share at most this many seconds are captioned one after the other.
MAX_IGNORED_OVERLAP = 0.1
#: Slack of that comparison: the times in ``timings.json`` are rounded to 1e-6 s.
TIME_SLACK = 1e-5


def caption_ends(beats: Sequence[tuple[str, float, float]], audio_dir: Path | None) -> list[float]:
    """Where the captions of each of a scene's ``beats`` (``(id, start, end)`` of their narration,
    in order) end: at ``end``, but for a beat that a later one starts before that, where its speech
    ends (its MP3 in ``audio_dir`` without the trailing silence; ``end`` when it cannot be read), or
    where the later beat starts when at most :data:`MAX_IGNORED_OVERLAP` of the speech is left then;
    the earliest of these when several start before ``end``."""
    ends = []
    for k, (beat_id, start, end) in enumerate(beats):
        later = [other for _, other, _ in beats[k + 1 :] if start < other < end]
        if later:
            speech_end = start + beat_speech_end(audio_dir, beat_id, end - start)
            end = min(other if speech_end - other <= MAX_IGNORED_OVERLAP + TIME_SLACK else speech_end for other in later)
        ends.append(end)
    return ends


def overlapping_beats(spans: Sequence[tuple[float, float]]) -> set[int]:
    """The indices of the beats (``(start, end)`` of their narration, in order) whose narration
    overlaps another's: their captions are cut into one-line cues, so two stacked stay as tall
    as one two-line cue."""
    found: set[int] = set()
    for i, (a, b) in enumerate(spans):
        for j in range(i + 1, len(spans)):
            c, d = spans[j]
            if c < b - 1e-9 and a < d - 1e-9:
                found |= {i, j}
    return found


@dataclass(frozen=True)
class CueStack:
    """What captions show from ``start`` to ``end``: the cues sounding then as ``(beat index,
    cue)``, the earlier beat's first (shown on top); one cue where lines do not overlap."""

    start: float
    end: float
    parts: tuple[tuple[int, CaptionCue], ...]


def stack_cues(cues: Sequence[tuple[int, CaptionCue]]) -> list[CueStack]:
    """The captions over time when beats' cues (``(beat index, cue)``) may overlap: cut at every
    cue's start and end, each piece showing the cues shown then (at most :data:`MAX_STACK`, the
    newest), earlier beats first; empty pieces left out. Cues that do not overlap give one
    stack each, with their own start and end."""
    times = sorted({t for _, cue in cues for t in (cue.start, cue.end)})
    out: list[CueStack] = []
    for a, b in zip(times, times[1:]):
        if b - a <= 1e-9:
            continue
        shown = sorted(((k, cue) for k, cue in cues if cue.start <= a + 1e-9 and cue.end >= b - 1e-9), key=lambda kc: kc[0])
        if not shown:
            continue
        parts = tuple(shown[-MAX_STACK:])
        if out and out[-1].parts == parts and abs(out[-1].end - a) <= 1e-9:
            out[-1] = CueStack(out[-1].start, b, parts)
        else:
            out.append(CueStack(a, b, parts))
    return out
