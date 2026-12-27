"""Speech timing: where the words of a beat are spoken.

- :func:`spoken_words` counts the words a narrator says for a text (numbers and acronyms take
  longer), :func:`speech_bounds` finds the speech in an MP3 (leading / trailing silence cut off);
  both are used by ``vidgen lint``'s ``narration_speed``.
- :func:`estimate_word_times` spreads a text's words over a stretch of time by their syllables,
  with pauses at punctuation; :func:`beat_word_times` gives a beat's word times from what is
  known best: the TTS provider's character timings (an *alignment* stored next to the MP3), else
  the estimate within the MP3's speech, else the estimate over the beat. Burned-in captions
  (``captions`` overlay) and the SRT read them.
- An alignment is stored as ``<audio_dir>/<beat_id>.align.json`` (:func:`write_alignment`) with
  the text and a hash of the MP3 it belongs to, so a stale one is never used.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

import av
import numpy as np

from vidgen.errors import VidgenError
from vidgen.fileio import file_stamp, remove_file, write_text_atomic
from vidgen.languages import ends_in_period, language_rules, period_role
from vidgen.text_units import spoken_parts, word_spans
from vidgen.textnorm import number_marks

if TYPE_CHECKING:
    from vidgen.pronunciation import Spoken

# ----- spoken words -----------------------------------------------------------------------------

_TOKEN = re.compile(r"[^\s\-–—/]+")  # hyphens, dashes and slashes separate words ("one-by-one": 3)
_EDGE = ".,;:!?\"'()[]{}…“”‘’«»。，、！？：；．・（）「」『』【】〈〉《》〔〕［］｛｝"
_ACRONYM = re.compile(r"[A-Z]{2,5}s?")
_SYMBOLS = re.compile(r"[%$€£+=×&#@]")
# Digits in groups of three with one kind of mark ("1,234,567"); no leading zero ("0.000").
_GROUPED = re.compile(r"(?<![\d.,])[1-9]\d{0,2}(?P<mark>[.,])\d{3}(?:(?P=mark)\d{3})*(?!\d|(?P=mark)\d)")


def _grouped_number_words(number: str, mark: str, group_mark: str) -> int | None:
    """The spoken words of a :data:`_GROUPED` number: up to 3 per group ("five hundred": 2) and
    the scale word ("thousand") of each group before the last; ``None`` when its one ``mark``
    reads as a decimal mark ("1.500" in English)."""
    groups = [int(group) for group in number.split(mark)]
    if len(groups) == 2 and mark != group_mark and groups[-1] != 0:
        return None
    digits = sum(2 if n % 100 == 0 else min(len(str(n)), 3) for n in groups if n)
    return digits + sum(1 for n in groups[:-1] if n)


def spoken_words(text: str, language: str | None = None) -> float:
    """How many words a narrator says for ``text`` (an estimate for counting speech rate).

    Words split at spaces, hyphens, dashes and slashes (``K-Phi-3`` is 3, ``one-by-one`` 3). In
    a token with digits every digit run counts as ``min(len, 3)`` words ("227": "two hundred
    twenty-seven"), a decimal separator before a digit as one ("point"), symbols
    ``% $ € £ + = × & # @`` as one each, and letters next to the digits as one more. A number with
    thousands separators counts as it is read (``1,000`` is 2, ``2,500`` 4); ``language`` tells
    whether ``1.500`` is one (German) or a decimal (English, also ``None``). An
    all-capitals acronym of 2-5 letters (``GPU``, ``NVIDIA`` is a word) counts half a word per
    letter, at least one. Everything else is one word.
    """
    group_mark = number_marks(language)[1]
    total = 0.0
    for token in _TOKEN.findall(text):
        core = token.strip(_EDGE)
        if not core:
            continue
        if any(ch.isdigit() for ch in core):
            rest = core
            for match in _GROUPED.finditer(core):
                words = _grouped_number_words(match[0], match["mark"], group_mark)
                if words is not None:
                    total += words
                    rest = rest.replace(match[0], "", 1)
            total += sum(min(len(run), 3) for run in re.findall(r"\d+", rest))
            total += len(re.findall(r"[.,]\d", rest))
            total += len(_SYMBOLS.findall(core))
            total += 1 if any(ch.isalpha() for ch in core) else 0
        elif _ACRONYM.fullmatch(core):
            total += max(1.0, len(core.rstrip("s")) / 2)
        elif any(ch.isalnum() for ch in core):
            total += 1
        else:
            total += len(_SYMBOLS.findall(core))
    return total


def spoken_characters(text: str) -> int:
    """The letters and digits of ``text`` (any script): the length measure of the
    ``narration_speed`` lint in characters per second, for languages without a word rate."""
    return sum(1 for ch in text if ch.isalnum())


_SPOKEN_MARKS = frozenset("%‰٪&@#§")
#: Letters by category that show and say nothing (the Hangul fillers).
_INVISIBLE_LETTERS = frozenset("\u115f\u1160\u3164\uffa0")
#: Emoji that NFKC turns into Chinese characters (the "congratulations" and "secret" buttons).
_IDEOGRAPH_EMOJI = str.maketrans("", "", "\u3297\u3299")


def _is_spoken(ch: str) -> bool:
    """Whether a voice says the character ``ch``: a letter, a digit, a currency or maths sign, or a
    sign such as ``%``, ``°`` and ``©``; not punctuation, an emoji or a picture such as ``✓`` and ``♪``."""
    category = unicodedata.category(ch)
    if category == "So":
        return not "\u2190" <= ch <= "\u2bff" and ch < "\U0001f000"
    return (category[0] in "LN" and ch not in _INVISIBLE_LETTERS) or category in ("Sc", "Sm") or ch in _SPOKEN_MARKS


def says_nothing(text: str) -> bool:
    """Whether ``text`` has no character a voice says (``...``, ``—``, ``♪``, an emoji, nothing)."""
    return not any(map(_is_spoken, unicodedata.normalize("NFKC", text.translate(_IDEOGRAPH_EMOJI))))


# ----- speech in an audio file ------------------------------------------------------------------

#: Speech starts/ends where the 10 ms envelope first/last exceeds this level below the peak.
SILENCE_DB = -40.0


@lru_cache(maxsize=4096)
def _speech_bounds(path: Path, stamp: tuple[int, int, int]) -> tuple[float, float]:
    try:
        with av.open(str(path)) as container:
            stream = container.streams.audio[0]
            rate = stream.rate or 0
            chunks: list[np.ndarray] = []
            for frame in container.decode(stream):
                samples = frame.to_ndarray()
                if not frame.format.is_planar:
                    samples = samples.reshape(-1, len(frame.layout.channels)).T
                chunks.append(np.abs(samples.astype(np.float32)).max(axis=0))
                rate = frame.sample_rate or rate
    except (OSError, ValueError, IndexError, av.error.FFmpegError) as exc:
        raise VidgenError(f"cannot read audio file {path}: {exc}") from None
    if not chunks or not rate:
        raise VidgenError(f"cannot read audio file {path}: no audio samples")
    level = np.concatenate(chunks)
    window = max(1, int(rate * 0.01))
    count = len(level) // window
    if count == 0:
        return 0.0, len(level) / rate
    envelope = level[: count * window].reshape(count, window).max(axis=1)
    loud = np.nonzero(envelope > envelope.max() * 10 ** (SILENCE_DB / 20))[0]
    if loud.size == 0:
        return 0.0, len(level) / rate
    return float(loud[0] * window / rate), float((loud[-1] + 1) * window / rate)


def speech_bounds(path: Path) -> tuple[float, float]:
    """Start and end (seconds) of the speech in an audio file: the leading and trailing
    silence (below :data:`SILENCE_DB` relative to its loudest 10 ms) cut off."""
    return _speech_bounds(path, file_stamp(path))


def audio_duration(path: Path) -> float:
    """Length of an audio file in seconds: its decoded samples / sample rate (read with PyAV).

    Decoding (rather than reading the container's duration) gives the same answer with every
    PyAV/FFmpeg version: older ones (PyAV 13, which Manim 0.19 pins on Python 3.10) include the
    MP3 encoder padding in the container duration, ~25-50 ms more per file.
    """
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:   # a picture or a silent clip under a sound's name
                raise ValueError("it holds no sound")
            stream = container.streams.audio[0]
            samples = 0
            rate = stream.rate or 0
            for frame in container.decode(stream):
                samples += frame.samples
                rate = frame.sample_rate or rate
            if not samples or not rate:
                raise ValueError("no audio samples")
            return samples / rate
    except (OSError, ValueError, IndexError, av.error.FFmpegError) as exc:
        raise VidgenError(f"cannot read audio file {path}: {exc}") from None


# ----- estimated word times ---------------------------------------------------------------------


class WordTime(NamedTuple):
    """A word of a text (as written, punctuation included) and when it is spoken: ``start`` /
    ``end`` in seconds (on the caller's clock: a scene's or the video's)."""

    text: str
    start: float
    end: float


_VOWELS = re.compile(r"[aeiouyıæøœ]+")   # Latin, accents removed
_CYRILLIC_VOWEL = re.compile("[аеёиоуыэюяіїєәөүұ]")
# In NFD: an accent on the first vowel ("άι") or a diaeresis on the second ("αϊ") keeps two apart.
_GREEK_VOWEL = re.compile("(?:ου|αι|ει|οι|υι|αυ|ευ|ηυ)(?!\u0308)|[αεηιουω]")
_HANGUL_BLOCK = re.compile("[\uac00-\ud7a3]")
#: Letters per syllable in scripts whose vowels are not counted (Arabic, Hebrew, Devanagari, Thai ...).
LETTERS_PER_SYLLABLE = 2.25
_COUNTED_SCRIPTS = ("LATIN", "GREEK", "CYRILLIC")
#: Pauses after a word, in syllables: a sentence end, a clause mark or dash.
SENTENCE_PAUSE = 2.0
CLAUSE_PAUSE = 1.0
_SENTENCE_END = re.compile(r"[.!?…。！？．][\"'”’)\]」』）】〉》]*$")
_CLAUSE_END = re.compile(r"[,;:、，；：][\"'”’)\]」』）】〉》]*$|[-–—―]$")


def _other_script_letters(text: str) -> int:
    """The letters of ``text`` in a script whose vowels :func:`syllables` does not count."""
    return sum(
        1
        for ch in text
        # the letters below U+0530 are Latin, Greek and Cyrillic, with signs such as "º" and "µ"; Lm: superscripts
        if ch >= "\u0530" and ch.isalpha() and unicodedata.category(ch) != "Lm" and not unicodedata.name(ch, "").startswith(_COUNTED_SCRIPTS)
    )


def syllables(word: str, language: str | None = None) -> float:
    """About how many syllables a narrator says for ``word``: vowel groups of a word (a silent
    final ``e`` dropped in English and French, at least one), one per letter of an all-capitals
    acronym, two per spoken word of a number (``77%``: "seventy-seven percent"), one per Chinese
    or Japanese character and Korean block. Cyrillic words count their vowels, Greek ones their
    vowels and digraphs, other scripts their letters / :data:`LETTERS_PER_SYLLABLE`. 0 for a word
    without a letter, digit or spoken symbol (a lone dash)."""
    core = unicodedata.normalize("NFC", word).strip(_EDGE)
    if not core:
        return 0.0
    han, kana, others = spoken_parts(core)
    if han or kana:
        return float(han + kana) + sum(syllables(run, language) for run in others)
    if any(ch.isdigit() for ch in core):
        return 2.0 * max(spoken_words(core, language), 1.0)
    if _ACRONYM.fullmatch(core):
        return float(len(core.rstrip("s")))
    blocks = _HANGUL_BLOCK.findall(core)
    if blocks:
        return float(len(blocks)) + sum(syllables(run, language) for run in _HANGUL_BLOCK.split(core))
    silent_e = language_rules(language).silent_final_e
    total = 0.0
    for part in re.split(r"[-–—/]+", core.lower()):
        decomposed = unicodedata.normalize("NFD", part)
        groups = len(_VOWELS.findall("".join(ch for ch in decomposed if not unicodedata.combining(ch))))
        if silent_e and groups > 1 and part.endswith("e") and not part.endswith(("le", "ee", "ye")):
            groups -= 1
        if any(ch.isalnum() for ch in part):   # with "½", no digit
            others = len(_CYRILLIC_VOWEL.findall(part)) + len(_GREEK_VOWEL.findall(decomposed))
            total += max(groups + others + _other_script_letters(part) / LETTERS_PER_SYLLABLE, 1.0)
        else:
            total += len(_SYMBOLS.findall(part))
    return total


def pause_after(word: str, following: str | None = None, language: str | None = None) -> float:
    """The pause a narrator makes after ``word``, in syllables (:data:`SENTENCE_PAUSE` after a
    sentence end, :data:`CLAUSE_PAUSE` after a comma, semicolon, colon or dash, else 0). Given the
    word ``following``, a title or abbreviation in ``language`` (``Dr.``) has no pause."""
    if _SENTENCE_END.search(word):
        if following and ends_in_period(word) and period_role(word, following, language) != "end":
            return 0.0
        return SENTENCE_PAUSE
    if _CLAUSE_END.search(word):
        return CLAUSE_PAUSE
    return 0.0


def estimate_word_times(words: Sequence[str], start: float, end: float, language: str | None = None) -> list[WordTime]:
    """``words`` spread over ``start``..``end`` (the speech): each takes time in proportion to
    its :func:`syllables` in ``language`` (plus a little per letter), with :func:`pause_after`
    its punctuation between it and the next word. The first word starts at ``start``, the last
    ends at ``end``."""
    if not words:
        return []
    weights = [syllables(w, language) + 0.05 * len(w) for w in words]
    pauses = [pause_after(w, following, language) for w, following in zip(words, words[1:])] + [0.0]
    total = sum(weights) + sum(pauses)
    scale = (end - start) / total if total > 0 else 0.0
    out = []
    t = start
    for word, weight, pause in zip(words, weights, pauses):
        out.append(WordTime(word, t, t + weight * scale))
        t += (weight + pause) * scale
    return out


# ----- alignments from the TTS provider ---------------------------------------------------------

#: Version of the alignment file format.
ALIGNMENT_VERSION = 1


def alignment_path(audio_dir: Path, beat_id: str) -> Path:
    """``<audio_dir>/<beat_id>.align.json``: the character timings of a beat's MP3."""
    return audio_dir / f"{beat_id}.align.json"


def audio_digest(data: bytes) -> str:
    """The sha1 (hex) of an MP3's bytes: what ties a stored alignment or viseme track to it."""
    return hashlib.sha1(data).hexdigest()


def write_alignment(audio_dir: Path, beat_id: str, text: str, audio: bytes, alignment: Mapping[str, Any] | None) -> Path | None:
    """Store a provider's character timings for the MP3 ``audio`` of ``text`` (ElevenLabs'
    ``{characters, character_start_times_seconds, character_end_times_seconds}``); ``None``
    removes a stored one (the audio has no timings). Returns the file written, if any."""
    path = alignment_path(audio_dir, beat_id)
    if alignment is None:
        remove_file(path)
        return None
    doc = {
        "version": ALIGNMENT_VERSION,
        "text": text,
        "audio_sha1": audio_digest(audio),
        "characters": list(alignment["characters"]),
        "starts": [float(t) for t in alignment["character_start_times_seconds"]],
        "ends": [float(t) for t in alignment["character_end_times_seconds"]],
    }
    write_text_atomic(path, json.dumps(doc, ensure_ascii=False))
    return path


@lru_cache(maxsize=512)
def _read_alignment(path: Path, stamp: tuple[int, int, int], mp3: Path, mp3_stamp: tuple[int, int, int]) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        digest = audio_digest(mp3.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("version") != ALIGNMENT_VERSION or doc.get("audio_sha1") != digest:
        return None
    chars, starts, ends = doc.get("characters"), doc.get("starts"), doc.get("ends")
    if not (isinstance(chars, list) and isinstance(starts, list) and isinstance(ends, list) and len(chars) == len(starts) == len(ends)):
        return None
    return doc


def read_alignment(audio_dir: Path, beat_id: str, text: str) -> dict[str, Any] | None:
    """The stored alignment of a beat when it belongs to its current MP3 and ``text``, else
    ``None``: ``{text, audio_sha1, characters, starts, ends}``."""
    path, mp3 = alignment_path(audio_dir, beat_id), audio_dir / f"{beat_id}.mp3"
    try:
        stamp, mp3_stamp = file_stamp(path), file_stamp(mp3)
    except OSError:
        return None
    doc = _read_alignment(path, stamp, mp3, mp3_stamp)
    return doc if doc is not None and doc.get("text") == text else None


def stored_alignment_text(audio_dir: Path, beat_id: str) -> str | None:
    """The spoken text a beat's alignment file is for, also when the MP3 is no longer the one it
    belongs to; ``None`` without a usable file."""
    try:
        doc = json.loads(alignment_path(audio_dir, beat_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    text = doc.get("text") if isinstance(doc, dict) else None
    return text if isinstance(text, str) else None


def aligned_word_times(text: str, alignment: Mapping[str, Any], offset: float = 0.0, units: bool = False) -> list[WordTime] | None:
    """The words of ``text`` (``units``: its :func:`~vidgen.text_units.timing_units`)
    timed by an alignment (``characters`` / ``starts`` / ``ends``, as :func:`read_alignment`
    gives it), shifted by ``offset``; ``None`` when its characters are not the text's."""
    chars = "".join(alignment["characters"])
    if chars != text:
        if chars != " ".join(text.split()):
            return None
        text = chars
    starts, ends = alignment["starts"], alignment["ends"]
    out = []
    for a, b in word_spans(text, units):
        out.append(WordTime(text[a:b], offset + float(starts[a]), offset + max(float(ends[b - 1]), float(starts[a]))))
    return out


def stored_word_times(audio_dir: Path, beat_id: str, text: str, offset: float = 0.0, units: bool = False) -> list[WordTime] | None:
    """The words of ``text`` (what the TTS said for a beat) timed by its MP3's stored alignment,
    shifted by ``offset``; ``None`` when there is no alignment for that MP3 and text (the times
    would be estimates). ``units`` as in :func:`beat_word_times`."""
    alignment = read_alignment(audio_dir, beat_id, text)
    if alignment is None:
        return None
    timed = aligned_word_times(text, alignment, offset, units)
    return timed if timed is not None and len(timed) == len(word_spans(text, units)) else None


def map_word_times(spoken: Spoken, times: Sequence[WordTime], units: bool = False) -> list[WordTime]:
    """The written words of ``spoken.text`` timed by ``times``, the times of the words of
    ``spoken.spoken`` (what the TTS said): a written word lasts from its first spoken word's
    start to its last one's end (``K-Phi-3`` said "kay fye three": three spoken words, one
    written word); a word said as nothing gets a zero-length time where the next word starts
    (the previous one's end at the end). ``units`` as in :func:`beat_word_times`, for ``times``
    and the result; characters replaced together (``重庆`` said "崇庆") share out their time."""
    groups = spoken.word_groups(units)
    out: list[WordTime] = []
    spans = word_spans(spoken.text, units)
    words = [spoken.text[a:b] for a, b in spans]
    for k, (word, group) in enumerate(zip(words, groups)):
        group = [i for i in group if i < len(times)]
        if group:
            out.append(WordTime(word, times[group[0]].start, max(times[group[-1]].end, times[group[0]].start)))
            continue
        later = next((g for g in groups[k + 1 :] if g and g[0] < len(times)), None)
        at = times[later[0]].start if later else (out[-1].end if out else (times[0].start if times else 0.0))
        out.append(WordTime(word, at, at))
    first = 0
    for k in range(1, len(words) + 1):   # runs of units without a space between them that share spoken words
        if k < len(words) and spans[k][0] == spans[k - 1][1] and set(groups[k]) & set(groups[k - 1]):
            continue
        if k - first > 1:
            out[first:k] = estimate_word_times(words[first:k], out[first].start, out[k - 1].end)
        first = k
    return out


def beat_word_times(
    audio_dir: Path | None,
    beat_id: str,
    text: str,
    start: float,
    end: float,
    spoken: Spoken | None = None,
    language: str | None = None,
    units: bool = False,
) -> list[WordTime]:
    """When each word of a beat is spoken, ``start``..``end`` being the beat's narration (its
    MP3's length or the estimate): from the stored alignment of its MP3 when there is one, else
    estimated (:func:`estimate_word_times`) within the MP3's speech (silence cut off,
    :func:`speech_bounds`), else over the whole beat.

    ``spoken`` (the beat's text with the project's pronunciation applied,
    :meth:`vidgen.pronunciation.Pronunciation.apply`): when it differs from ``text``, the
    spoken words are timed (the alignment and the audio are of the spoken text; an estimate
    weighs the spoken syllables) and the written words take their times
    (:func:`map_word_times`). ``language`` (BCP-47, ``None``: English) is the estimate's.
    ``units``: times for the :func:`~vidgen.text_units.timing_units` of the text (each Chinese or
    Japanese character) instead of its words between spaces, as captions and subtitles take them."""
    if spoken is not None and spoken.changed and spoken.text == text:
        times = beat_word_times(audio_dir, beat_id, spoken.spoken, start, end, language=language, units=units)
        return map_word_times(spoken, times, units)
    words = [text[a:b] for a, b in word_spans(text, units)]
    mp3 = audio_dir / f"{beat_id}.mp3" if audio_dir is not None else None
    if mp3 is None or not mp3.is_file():
        return estimate_word_times(words, start, end, language)
    timed = stored_word_times(mp3.parent, beat_id, text, start, units)
    if timed is not None:
        return timed
    try:
        s0, s1 = speech_bounds(mp3)
    except VidgenError:
        return estimate_word_times(words, start, end, language)
    lo, hi = min(start + s0, end), min(start + s1, end)
    return estimate_word_times(words, lo, hi, language) if hi > lo else estimate_word_times(words, start, end, language)
