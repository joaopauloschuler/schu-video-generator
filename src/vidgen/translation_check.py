"""Differences that a translation should not have: other numbers than its source, and a glossary
term translated in another way.

A false alarm costs more than a missed error, so both checks stay silent when a correct
translation could look the same. No manim import.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal

from vidgen.languages import primary_language
from vidgen.terms import Term, term_spans
from vidgen.text_units import CJK_LETTER, HANGUL_CHAR, WORD_MARKS, WORD_START
from vidgen.textnorm import fold, normalize_text, number_words

#: A whole number up to this one is compared only when the other text cannot have it in words (:func:`number_difference`).
_SMALL = 20
_MARKS = ".,'’٫٬"
_SPACES = " \u00a0\u202f"
_NUMBER = re.compile(rf"\d+(?:[{_MARKS}]\d+|[{_SPACES}]\d{{3}}(?!\d))*")

#: Texts whose digits say too little: a number written with a word (``25 thousand``, ``2万``), one
#: measure in two numbers (``6-foot-2``), another way to count (years, floors, blood pressure), or a
#: number above twenty in words.
_UNSURE = re.compile(
    r"""
    \d\s?(?-i:[kKMB]|bn|mn|Mio|Mrd|Mds?|Tsd|bin|rb|tys)\b
    | \d[\s-]?(?:mil(?!l?i[^oa]|es\b)|bil[lhij]|tril|thousand|tausend|tusen|tusind|duizend|tuhat|ribu|juta
        |тыс|тис|млн|млрд|трлн|мил|triệu|nghìn|ngàn|tỷ|tỉ|ألف|آلاف|مليون|مليار|אלף|מיליו|พัน|หมื่น|แสน|ล้าน
        |हज|लाख|करो|अरब|[十百千万萬億亿兆折割십백천만억조할])
    | \d(?:['’′]|[\s-]?(?:foot|feet|ft|pounds?|lbs?)\b)[\s-]?\d\d?(?!\d) | \d(?:st|nd|rd|th)\sfloor\b | \bblood\spressure\b
    | (?:昭和|平成|令和|民國|民国|พ\.?ศ\.?)\s?\d
    | \b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|[mb]illion
        |vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|mil|\w+centos
        |veinte|veinti\w+|treinta|cuarenta|cincuenta|sesenta|ochenta|cien|\w*cientos
        |vingt|trente|quarante|cinquante|soixante|mille|(?<!per\s)(?<!pour\s)cent)\b
    | (?:zwan|vier|fünf|sech|sieb|acht|neun)zig | dreißig | (?<!jahr)(?:hundert|tausend)
    """,
    re.IGNORECASE | re.VERBOSE,
)

#: English units that a translation converts, and by about how much the number is multiplied then.
_CONVERSIONS = [
    (re.compile(rf"(?<![^\W\d])(?:{unit})\b", re.IGNORECASE), factors)
    for unit, factors in {
        "miles?|mph": (1.61, 2.59, 1609),
        "feet|foot|ft": (0.305, 0.093, 30.5),
        "inch(?:es)?": (2.54, 6.45, 25.4),
        "yards?": (0.914,),
        "pounds?|lbs?": (0.454, 454),
        "ounces?|oz": (28.4,),
        "gallons?": (3.79,),
        "acres?": (0.405, 4047),
        "cups?": (2.4, 120, 200, 240),
        "glass(?:es)?": (0.25, 240),
        "(?:table|tea)spoons?|tbsp|tsp": (5, 15),
        "sticks?": (113,),
        "[cd]l": (10, 100),
        "hours?": (1 / 24,),
        "days?": (24, 1 / 7, 1 / 30),
        "weeks?": (7, 7.5),
        "months?": (30, 1 / 12),
        "years?": (12, 365, 1 / 10, 1 / 100),
        "decades?": (10,),
        "century|centuries": (100,),
        "dozens?": (12,),
    }.items()
]
_FAHRENHEIT = re.compile(r"\b(?:degrees?|fahrenheit)\b|[\d°]\s?F\b|℉", re.IGNORECASE)
#: More English and Portuguese words that another language may write as a number in digits.
_OTHER_WORDS = {
    "1": "once single january uma primeiro primeira janeiro",
    "2": "twice double pair couple both half february duas segundo segunda dobro par metade fevereiro",
    "3": "triple march terceiro terceira triplo marco",
    "4": "quarter april quarto quarta abril",
    "5": "may quinto quinta maio",
    "6": "june sexto sexta meia junho",
    "7": "july week setimo setima julho semana",
    "8": "august oitavo oitava agosto",
    "9": "september nono nona setembro",
    "10": "october decimo decima outubro",
    "11": "november novembro",
    "12": "december dozen noon midnight dezembro duzia",
}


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
    """Whether a translation may write ``a`` as ``b``: the same value, 3 pm and 15 h, 1990 and '90, the
    19th century and the 1800s, 22.5 and "22 and a half", 90 minutes and 1 h 30, 1.75 m and 175 cm."""
    low, high = sorted((a, b))
    return (
        low == high
        or (high - low == 12 and high <= 24)
        or (1000 <= high < 2200 and high % 100 == low)
        or (1000 <= high < 2200 and high == (low - 1) * 100)
        or (high - low == Decimal("0.5") and low % 1 == 0)
        or (low >= 1 and low in (high / 60, high // 60))
        or (-2 <= low.as_tuple().exponent < 0 and high in (low * 100, low * 1000))
    )


def _conversions(text: str) -> Callable[[Decimal, Decimal], bool]:
    """Tells whether a number of ``text``, converted from a unit that ``text`` names, is about another number."""
    factors = [factor for unit, unit_factors in _CONVERSIONS if unit.search(text) for factor in unit_factors]
    is_fahrenheit = _FAHRENHEIT.search(text) is not None

    def is_converted(value: Decimal, other: Decimal) -> bool:
        number, result = float(value), float(other)
        if is_fahrenheit and (abs(abs(number - 32) / 1.8 - result) <= max(2, number / 80) or (number <= 20 and abs(number / 1.8 - result) <= 0.5)):
            return True   # 93 °F is 34 °C; 3.6 °F warmer is 2 °C warmer
        return any(0.8 * number * factor <= result <= 1.2 * number * factor for factor in factors)

    return is_converted


def _is_in_words(number: str, text: str, language: str | None) -> bool:
    """Whether ``text`` has the whole ``number`` in English or Portuguese words (``two``, ``second``, ``duas``, ``July``)."""
    words = set(normalize_text(_NUMBER.sub(" ", text), language))
    forms = (number_words(number, language, ordinal=is_ordinal) for is_ordinal in (False, True))
    return not words.isdisjoint(_OTHER_WORDS.get(number, "").split()) or any(words.issuperset(map(fold, form)) for form in forms)


def number_difference(source: str, text: str, source_language: str | None = None, language: str | None = None) -> tuple[list[str], list[str]] | None:
    """The numbers of ``source`` that its translation ``text`` does not have, and those of ``text``
    that ``source`` does not have; ``None`` unless there are both. A number that only one text has
    may be in words in the other. Small numbers count when both texts have equally many numbers in
    digits, and one is in a language whose number words are known."""
    found, translated = _NUMBER.findall(source), _NUMBER.findall(text)
    if set(found) == set(translated) or _UNSURE.search(source) or _UNSURE.search(text):
        return None
    compares_small = len(found) == len(translated) and not {"en", "pt"}.isdisjoint(map(primary_language, (source_language, language)))

    def unmatched(numbers: Sequence[str], in_text: str, others: Sequence[str], other_text: str, other_language: str | None) -> list[str]:
        values = {value for other in others for reading in _readings(other) for value in reading}
        converts, converts_back = _conversions(in_text), _conversions(other_text)

        def is_matched(value: Decimal) -> bool:
            return any(_may_agree(value, other) or converts(value, other) or converts_back(other, value) for other in values)

        return [
            number
            for number in dict.fromkeys(numbers)
            if not any(all(map(is_matched, reading)) for reading in _readings(number))
            and not (number.isdigit() and int(number) <= _SMALL and (not compares_small or _is_in_words(number, other_text, other_language)))
        ]

    missing = unmatched(found, source, translated, text, language)
    added = unmatched(translated, text, found, source, source_language)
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
    return [(name, accepted) for name, accepted in forms.items() if accepted and not any(_has_form(text, form) for form in accepted)]
