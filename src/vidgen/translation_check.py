"""Differences that a translation should not have: other numbers than its source, and a glossary
term translated in another way.

A false alarm costs more than a missed error, so both checks stay silent when a correct
translation could look the same. No manim import.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal

from vidgen.terms import Term, term_spans
from vidgen.text_units import CJK_LETTER, HANGUL_CHAR, WORD_MARKS, WORD_START
from vidgen.textnorm import fold

#: A whole number up to this one is not compared: languages write small numbers as words, and other
#: ones for the same thing (``2 weeks``, ``14 Tage``).
_SMALL = 20
_MARKS = ".,'’٫٬"
_SPACES = " \u00a0\u202f"
_NUMBER = re.compile(rf"\d+(?:[{_MARKS}]\d+|[{_SPACES}]\d{{3}}(?!\d))*")

#: Texts whose digits say too little: a number written with a word (``25 thousand``, ``2万``), other
#: units or another calendar, or a number above twenty in words.
_UNSURE = re.compile(
    r"""
    \d\s?(?-i:[kKMB]|bn|mn|Mio|Mrd|Mds?|Tsd|bin|rb|tys)\b
    | \d[\s-]?(?:mil(?!l?i[^oa])|bil[lhij]|tril|thousand|tausend|tusen|tusind|duizend|tuhat|ribu|juta
        |тыс|тис|млн|млрд|трлн|мил|triệu|nghìn|ngàn|tỷ|tỉ|ألف|آلاف|مليون|مليار|אלף|מיליו|พัน|หมื่น|แสน|ล้าน
        |हज|लाख|करो|अरब|[十百千万萬億亿兆折割십백천만억조할])
    | \b(?:miles?|mph|feet|foot|ft|inch(?:es)?|yards?|pounds?|lbs?|ounces?|oz|gallons?|acres?|degrees?|fahrenheit)\b | °\s?F | ℉ | \d['’′]\s?\d\d?(?!\d)
    | (?:昭和|平成|令和|民國|民国|พ\.?ศ\.?)\s?\d
    | \b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|[mb]illion
        |vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|mil|\w+centos
        |veinte|veinti\w+|treinta|cuarenta|cincuenta|sesenta|ochenta|cien|\w*cientos
        |vingt|trente|quarante|cinquante|soixante|mille|(?<!per\s)(?<!pour\s)cent)\b
    | (?:zwan|vier|fünf|sech|sieb|acht|neun)zig | dreißig | (?<!jahr)(?:hundert|tausend)
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _readings(number: str) -> list[list[Decimal]]:
    """The values ``number`` can stand for: ``1.234`` is 1234 or 1.234, ``24.12`` also the date 24, 12."""
    parts, marks = re.split(r"\D", number), re.findall(r"\D", number)
    whole = "".join(parts)
    readings = []
    if len(parts[0]) <= 3 and all(len(part) in (2, 3) for part in parts[1:-1]) and len(parts[-1]) == 3:
        readings.append([Decimal(whole)])
    if marks and marks[-1] in _MARKS and marks[-1] not in marks[:-1]:
        readings.append([Decimal(f"{whole[:-len(parts[-1])]}.{parts[-1]}")])
    if not readings or ("000" not in parts and any(int(part) > _SMALL for part in parts)):
        readings.append([Decimal(part) for part in parts])
    return readings


def _may_agree(a: Decimal, b: Decimal) -> bool:
    """Whether a translation may write ``a`` as ``b``: the same value, 3 pm and 15 h, 1990 and '90,
    22.5 and "22 and a half", 90 minutes and 1 h 30, 1.75 m and 175 cm."""
    low, high = sorted((a, b))
    return (
        low == high
        or (high - low == 12 and high <= 24)
        or (1000 <= high < 2200 and high % 100 == low)
        or (high - low == Decimal("0.5") and low % 1 == 0)
        or (low >= 1 and low in (high / 60, high // 60))
        or (-2 <= low.as_tuple().exponent < 0 and high in (low * 100, low * 1000))
    )


def _unmatched(numbers: Mapping[str, list[list[Decimal]]], others: Mapping[str, list[list[Decimal]]]) -> list[str]:
    values = {value for readings in others.values() for reading in readings for value in reading}
    return [
        number
        for number, readings in numbers.items()
        if not (number.isdigit() and int(number) <= _SMALL)
        and not any(all(any(_may_agree(value, other) for other in values) for value in reading) for reading in readings)
    ]


def number_difference(source: str, text: str) -> tuple[list[str], list[str]] | None:
    """The numbers of ``source`` that its translation ``text`` does not have, and those of ``text``
    that ``source`` does not have; ``None`` unless there are both. A number that only one text has
    may be in words in the other."""
    if _UNSURE.search(source) or _UNSURE.search(text):
        return None
    found, translated = ({number: _readings(number) for number in _NUMBER.findall(part)} for part in (source, text))
    missing, added = _unmatched(found, translated), _unmatched(translated, found)
    return (missing, added) if missing and added else None


def _has_form(text: str, form: str) -> bool:
    """Whether ``text`` has the words of ``form``, in any order and with other endings (``taxas de
    aprendizado``, ``Sprachmodelle``); words of up to three letters count only when there are no longer ones."""
    folded = fold(text)
    words = re.findall(rf"[\w{WORD_MARKS}]+", form)
    for word in [word for word in words if len(word) > 3] or words:
        whole = fold(word)
        if CJK_LETTER.search(word) or HANGUL_CHAR.search(word):
            if whole not in "".join(folded.split()):
                return False
            continue
        # without its ending: função / funções, taxa / taxas, нейронная / нейронной
        stem = re.sub(r"ao$|.[яйе]$|.$", "", whole) if len(word) > 3 else whole
        if not re.search(WORD_START + re.escape(stem), folded) and (len(word) <= 3 or whole not in folded):
            return False
    return True


def missing_terms(source: str, text: str, glossary: Mapping[str, str | Sequence[str]]) -> list[tuple[str, list[str]]]:
    """``(term, its translations)`` for each term of ``glossary`` that ``source`` says and whose
    translations are all missing in ``text``."""
    said = dict.fromkeys(term.name for _, _, term in term_spans(source, [Term(name, "") for name in glossary]))
    forms = {name: [value] if isinstance(value := glossary[name], str) else list(value) for name in said}
    return [(name, accepted) for name, accepted in forms.items() if not any(_has_form(text, form) for form in accepted)]
