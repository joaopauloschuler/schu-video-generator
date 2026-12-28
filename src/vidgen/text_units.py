"""Units of text: words (those joined by an em dash apart), and in Chinese and Japanese (written
without spaces) characters.

A line of text may break between two units (:func:`split_word`). Captions and subtitles time and
cut a narration by its :func:`timing_units`, and a beat without audio lasts as long as its
:func:`estimated_words`. A word with Hangul is cut only at an em dash: Korean puts spaces between
its words.

Pure functions, no manim import.
"""

from __future__ import annotations

import re
import unicodedata

#: Han, kana, CJK punctuation and full-width forms: a line may break beside these (not beside Hangul).
CJK = (
    "\u3000-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff01-\uff9f\uffe0-\uffe6"
    "\U00020000-\U0003ffff"
)
COMBINING = "\u3099\u309a\ufe00-\ufe0f\U000e0100-\U000e01ef"
CJK_CHAR = re.compile(f"[{CJK}]")
#: A character of a script written from right to left: Hebrew, Arabic, Syriac, Thaana, N'Ko, their
#: presentation forms, the right-to-left blocks beyond U+FFFF.
RTL_CHAR = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc\U00010800-\U00010fff\U0001e800-\U0001efff]")
_OPENING = r"（「『【〈《〔［｛“‘(\[{"
_CLOSING = (
    r"、。，．！？：；）」』】〉》〕］｝”’…,.!?:;)\]}・々ー\u3000"
    r"ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ\u31f0-\u31ff\uff9e\uff9f" + COMBINING
)
_STRAIGHT_QUOTES = "\"'"  # they open and close alike: no break beside them
# One character (group 1) with the opening marks before it and the closing marks after it.
_CLUSTER = re.compile(f"[{_OPENING}]*([^{_OPENING}{_CLOSING}])?[{_CLOSING}]*")

_HAN = "\u3005-\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"
_KANA = "\u3041-\u3096\u309d-\u309f\u30a1-\u30fa\u30fc-\u30ff\u31f0-\u31ff\uff66-\uff9d"
#: A character of Chinese or Japanese speech: Han or kana, no punctuation.
CJK_LETTER = re.compile(f"[{_HAN}{_KANA}]")
HAN_CHAR = re.compile(f"[{_HAN}]")
KANA_CHAR = re.compile(f"[{_KANA}]")
_HANGUL_RANGES = "\u1100-\u11ff\u3130-\u318f\uac00-\ud7af"
HANGUL_CHAR = re.compile(f"[{_HANGUL_RANGES}]")
# An em dash (typed "--" too) with a letter or digit somewhere after it: "falls—gradient".
_JOINING_DASH = re.compile(r"(?:[—―]|--)[—―-]*(?=.*[^\W_])")
_OTHER_RUN = re.compile(rf"(?:(?![{_HAN}{_KANA}{COMBINING}])[^\W_])+")


def _mark_ranges() -> str:
    """Every vowel sign and accent (Unicode Mn and Mc) but :data:`COMBINING` and the Burmese ones, as the
    inside of a regex set."""
    # Burmese has no spaces between words, and nearly every word ends in a mark: there it is the boundary.
    left_out = re.compile(f"[{COMBINING}\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f]")
    ranges: list[list[int]] = []
    for code in range(0x300, 0x20000):  # none before; after, only variation selectors
        char = chr(code)
        if unicodedata.category(char) in ("Mn", "Mc") and not left_out.match(char):
            if ranges and ranges[-1][1] == code - 1:
                ranges[-1][1] = code
            else:
                ranges.append([code, code])
    return "".join(f"{chr(first)}-{chr(last)}" for first, last in ranges)


#: Vowel signs and accents written after their letter: part of the word (not in Burmese), though
#: ``\w`` leaves them out.
WORD_MARKS = _mark_ranges()

# (?-i:...): these scripts have no case, and re.IGNORECASE makes such large sets slow to compile.
_HANGUL_LETTER = f"(?-i:[{_HANGUL_RANGES}])"
_CJK_OR_HANGUL = f"(?-i:[{_HAN}{_KANA}{_HANGUL_RANGES}])"
_OTHER_LETTER = rf"(?-i:[^\W{_HAN}{_KANA}{_HANGUL_RANGES}]|[{WORD_MARKS}])"
#: Regex source of the place where a whole word may start / end: no letter, vowel sign, accent, digit or
#: ``_`` before / after it, except beside a Han or kana character and between Hangul and another script.
WORD_START = f"(?!(?<={_OTHER_LETTER})(?!{_CJK_OR_HANGUL})|(?<={_HANGUL_LETTER})(?={_HANGUL_LETTER}))"
WORD_END = f"(?!(?={_OTHER_LETTER})(?<!{_CJK_OR_HANGUL})|(?<={_HANGUL_LETTER})(?={_HANGUL_LETTER}))"

#: Spoken length of a Han and of a kana character, in words of a language with spaces: at 2.6 words
#: per second about 4.7 Han or 7.4 kana characters per second.
HAN_WORDS = 0.55
KANA_WORDS = 0.35


def normalize_text(text: str) -> str:
    """Collapse runs of spaces/tabs to one space and strip each line; drop blank lines.

    Explicit line breaks (``\\n``) are kept. :func:`vidgen.layout.fit_text` wraps the normalized text, so
    character indices into it stay valid after wrapping at a space (the space becomes ``\\n``).
    A break inside Chinese or Japanese text adds a ``\\n``, so later indices move by one.
    """
    lines = (re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def whole_word_pattern(term: str) -> str:
    """Regex source that finds ``term`` as a whole word: ``GPU`` in ``使用GPU很快`` and ``GPU는``,
    not in ``GPUs``; ``이`` not in ``이것``, ``कल`` not in ``कला``. Like :data:`WORD_START` and
    :data:`WORD_END` around it, reduced to what its first and last characters leave to check
    (punctuation there: nothing)."""

    def letter_kind(char: str) -> str | None:
        return next((kind for kind in (_OTHER_LETTER, _HANGUL_LETTER) if re.match(kind, char)), None)

    before, after = letter_kind(term[:1]), letter_kind(term[-1:])
    return (f"(?<!{before})" if before else "") + re.escape(term) + (f"(?!{after})" if after else "")


def has_rtl(text: str) -> bool:
    """Whether ``text`` has a letter of a script written from right to left."""
    return RTL_CHAR.search(text) is not None


def reads_right_to_left(text: str) -> bool:
    """Whether a line of ``text`` runs from right to left: at least as many right-to-left letters
    as others (``GPT-4 הוא מודל גדול``; not an English sentence quoting a Hebrew word)."""
    letters = [char for char in text if char.isalpha()]
    return 2 * len(RTL_CHAR.findall("".join(letters))) >= len(letters) and has_rtl(text)


def split_word(word: str) -> list[str]:
    """``word`` (no spaces) cut at every place a line may break: beside a CJK character, but not
    before closing punctuation, after an opening bracket or beside a straight quote."""
    if not CJK_CHAR.search(word):
        return [word]
    pieces: list[str] = []
    after_cjk = False
    for match in _CLUSTER.finditer(word):
        cluster, base = match[0], match[1] or ""
        if not cluster:
            continue
        beside_cjk = after_cjk or CJK_CHAR.search(cluster[0] + base)
        beside_quote = cluster[0] in _STRAIGHT_QUOTES or (pieces and pieces[-1][-1] in _STRAIGHT_QUOTES)
        if not pieces or (base and beside_cjk and not beside_quote):
            pieces.append(cluster)
        else:
            pieces[-1] += cluster
        after_cjk = bool(CJK_CHAR.search(base + cluster[-1]))
    return pieces


def _split_dashes(word: str) -> list[str]:
    """``word`` cut after each ``—``, ``―`` or ``--`` that has a letter or digit on both sides:
    ``falls—gradient`` is ``falls—`` and ``gradient``. A hyphen or an en dash cuts nothing."""
    pieces: list[str] = []
    start = 0
    for match in _JOINING_DASH.finditer(word):
        if any(char.isalnum() for char in word[start : match.end()]):
            pieces.append(word[start : match.end()])
            start = match.end()
    return [*pieces, word[start:]]


def _split_units(word: str) -> list[str]:
    """The :func:`timing_units` of one ``word`` (no spaces)."""
    if not CJK_CHAR.search(word):
        return _split_dashes(word)
    return [word] if HANGUL_CHAR.search(word) else split_word(word)


def word_spans(text: str, units: bool = False) -> list[tuple[int, int]]:
    """Where the words of ``text`` (between spaces) are, or with ``units`` its
    :func:`timing_units`: ``text[start:end]`` each."""
    spans = []
    for match in re.finditer(r"\S+", text):
        start, word = match.start(), match[0]
        for piece in _split_units(word) if units else [word]:
            spans.append((start, start + len(piece)))
            start += len(piece)
    return spans


def timing_units(text: str) -> list[str]:
    """The pieces captions and subtitles time and cut ``text`` by: its words, and each Chinese or
    Japanese character with the punctuation around it (``"GPU很快。"``: ``GPU``, ``很``, ``快。``).
    Words joined by an em dash (``—``, ``―``, ``--``) are cut after it. The same as
    ``text.split()`` for a text without such characters and dashes."""
    return [text[a:b] for a, b in word_spans(text, units=True)]


def spoken_parts(word: str) -> tuple[int, int, list[str]]:
    """The Han characters and the kana of ``word`` (how many) and its other runs of letters and
    digits."""
    return len(HAN_CHAR.findall(word)), len(KANA_CHAR.findall(word)), _OTHER_RUN.findall(word)


def estimated_words(text: str) -> float:
    """The length of ``text`` in spoken words, for a duration at ``narration.words_per_second``:
    one per word between spaces; in Chinese and Japanese :data:`HAN_WORDS` / :data:`KANA_WORDS`
    per character and one per run of other letters or digits."""
    total = 0.0
    for word in text.split():
        length = 1.0
        if CJK_CHAR.search(word) and not HANGUL_CHAR.search(word):
            han, kana, others = spoken_parts(word)
            length = han * HAN_WORDS + kana * KANA_WORDS + len(others) or 1.0  # punctuation alone: a word
        total += length
    return total


def reading_words(text: str, letters_only: bool = False) -> float:
    """The words a viewer reads in ``text``: one per word between spaces; in Chinese and Japanese
    two characters count as one word, and a run of other letters or digits as one.
    ``letters_only`` leaves out words and runs without a letter (``1.5``, ``–``)."""
    total = 0.0
    for word in text.split():
        if letters_only and not has_letter(word):
            continue
        length = 1.0
        if CJK_LETTER.search(word) and not HANGUL_CHAR.search(word):
            han, kana, others = spoken_parts(word)
            length = (han + kana) / 2 + sum(1 for run in others if not letters_only or has_letter(run))
        total += length
    return total


def has_letter(text: str) -> bool:
    """Whether ``text`` has a letter of any script."""
    return any(char.isalpha() for char in text)


def text_columns(text: str) -> int:
    """The width of ``text`` in characters, a CJK (full-width) character counting as two."""
    return len(text) + len(CJK_CHAR.findall(text))
