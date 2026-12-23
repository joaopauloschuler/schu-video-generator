"""Amounts in prose and in table cells (``-12%``, ``$1.2 million``, ``900 ms``), for ``vidgen plan``.

:func:`headline_amount` finds the one number a sentence is about, or a change "from X to Y"; the
ends of a range ("between 20 and 80 percent"), working hours and years are not such numbers. It
returns nothing rather than a doubtful number. :func:`common_measure` writes the cells of a column
in one unit. No manim import.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from vidgen.languages import primary_language

_CURRENCY = r"[A-Z]{1,2}\$|[$€£]"
_NUMBER = r"\d{1,3}(?:[,.]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"

#: How a magnitude is written -> its letter.
_SCALE_WORDS = {
    "thousand": "k", "mil": "k", "million": "M", "milhão": "M", "milhões": "M", "billion": "B", "bilhão": "B", "bilhões": "B",
    "trillion": "T", "trilhão": "T", "trilhões": "T",
}
_SCALE_LETTERS = {"k": "k", "K": "k", "M": "M", "B": "B", "bn": "B", "T": "T"}
#: Letters that are a magnitude only after a currency ("5 m" is metres, "$5m" is millions).
_MONEY_LETTERS = {"m": "M", "b": "B", "t": "T"}
_FACTORS = {"": 1, "k": 10**3, "M": 10**6, "B": 10**9, "T": 10**12}

_AMOUNT = re.compile(
    rf"""
    (?<![\w.,/$€£])
    (?:(?<![^\s(\["'“‘])(?P<sign>[-−+]))?       # a hyphen after a word or a number is no minus
    (?:(?P<currency>{_CURRENCY})\s?(?P<inner>[-−])?)?
    (?P<number>{_NUMBER})
    (?:
        \s?(?P<percent>%|percent|per\ cent|por\ cento|prozent)
      | \s?(?P<times>[x×](?!\s?\d)|times|vezes)
      | [\s-]?(?P<scale>{"|".join(_SCALE_WORDS)}|bn|[kmbt])
    )?
    (?!\w|[.,]\d)
    """,
    re.IGNORECASE | re.VERBOSE,
)
#: Magnitudes of other languages: the number before one is not the amount.
_UNREAD_SCALE = re.compile(r"\s?(?:mill[oó]n(?:es)?|millionen|milliarden?|milliards?|bill(?:ionen|ones)|trillones|mrd|mio)\b", re.IGNORECASE)
_CLOCK = re.compile(r"\s?[ap]\.?m\b", re.IGNORECASE)

_HEDGES = r"(?:(?:about|around|roughly|nearly|almost|just|over|under|only|cerca\s+de|quase|apenas|fast|etwa)\s+)*"
_OPENER = re.compile(rf"(?<!\w)(from|de|von|between|entre|zwischen)\s+{_HEDGES}$", re.IGNORECASE)
_JOINER = re.compile(rf"\s*(?:(?:up|down)\s+)?(to|para|a|à|auf|bis|até|and|or|e|ou|und|oder|[-–—−]|)\s*{_HEDGES}", re.IGNORECASE)
_CHANGES = {"from": ("to",), "de": ("para", "a", "à"), "von": ("auf",)}
#: Words after which a number is a starting point, never the headline.
_STARTS = ("from", "between", "entre", "zwischen")
_AND = ("and", "e", "und")
_DASHES = ("-", "–", "—", "−", "")  # "": the dash was read as the second number's sign

_CHANGE_VERBS = frozenset(
    "grew grown grow grows growing rose risen rise rises rising fell fallen falls falling dropped drop drops dropping went gone "
    "increased increase increases decreased decrease decreases climbed climbs jumped jumps cut cuts cutting reduced reduces raised "
    "lowered shrank declined improved expanded soared surged plunged slid sank down doubled tripled quadrupled halved slowed slipped "
    "dipped eased moved brought "
    "cresceu cresceram subiu subiram caiu caíram passou passaram foi foram aumentou aumentaram diminuiu diminuíram reduziu "
    "reduziram baixou baixaram saltou saltaram".split()
)
#: Verbs that tell a change only right before "from" ("went to work from 9 to 5" is no change).
_WEAK_VERBS = frozenset("went gone foi foram passou passaram".split())
_RANGE_WORDS = frozenset("range ranges ranged ranging vary varies varied varying anywhere take takes cost costing priced varia variam custa custam".split())
#: A bare number is read in the other one's magnitude ("2 to 9 million") up to this ratio.
_SHARED_RATIO = 20


@dataclass(frozen=True)
class Amount:
    """A number as written: its ``currency`` (``R$``), signed ``value``, ``scale`` (``k``, ``M``,
    ``B``, ``T``), ``unit`` (``%`` or ``x``), and its place in the text (``start``, ``end``)."""

    value: float
    currency: str = ""
    scale: str = ""
    unit: str = ""
    start: int = 0
    end: int = 0
    year: bool = False
    #: The magnitude is a letter without a currency ("4K"): often a name, not a quantity.
    letter: bool = False

    @property
    def bare(self) -> bool:
        """Whether it is a number and nothing else."""
        return not (self.currency or self.scale or self.unit)

    def in_scale(self, scale: str) -> Amount:
        """The same amount written in another magnitude (900 k -> 0.9 M)."""
        return replace(self, value=tidy(self.value * _FACTORS[self.scale] / _FACTORS[scale]), scale=scale)


@dataclass(frozen=True)
class Headline:
    """The number a sentence is about; ``before`` is the old value of a change. ``start`` and
    ``end`` bound the words that say it (from "from" for a change)."""

    amount: Amount
    before: Amount | None
    start: int
    end: int


def plain_number(text: str, language: str | None) -> str | None:
    """The number ``text`` in plain digits, without thousands separators and with a decimal point
    (``1.234,50`` in Portuguese -> ``1234.50``); ``None`` for other text (``1e3``, ``NaN``)."""
    text = text.strip()
    if primary_language(language) in ("pt", "es", "fr", "de", "it"):
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?|\d+(,\d+)?", text):
            text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?|\d+(\.\d+)?", text):
        text = text.replace(",", "")
    return text if re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)", text) else None


def read_number(text: str, language: str | None) -> float | None:
    """``text`` as a number, with the language's decimal mark (``3,5`` in Portuguese)."""
    plain = plain_number(text, language)
    return None if plain is None else float(plain)


def tidy(value: float) -> int | float:
    """``value`` to 10 significant digits (no float noise), as an ``int`` when it is whole."""
    value = float(f"{value:.10g}")
    return int(value) if value.is_integer() else value


# ----- prose ---------------------------------------------------------------------------------------


def find_amounts(text: str, language: str | None = None) -> list[Amount]:
    """The amounts written in ``text``, in order (a number with an unknown unit is a bare one)."""
    found = []
    for match in _AMOUNT.finditer(text):
        value = read_number(match["number"], language)
        if value is None or _UNREAD_SCALE.match(text, match.end()):
            continue
        if (match["sign"] or match["inner"]) in ("-", "−"):
            value = -value
        currency, written, end = match["currency"] or "", match["scale"] or "", match.end()
        scale = _SCALE_WORDS.get(written.lower(), "") or _SCALE_LETTERS.get(written, "")
        letter = False
        if written and written.lower() not in _SCALE_WORDS and not currency:
            if match.end("number") != match.start("scale") or not scale:  # "5 m", "5m", "vitamin 5 B"
                scale, end = "", match.end("number")
            letter = bool(scale)
        elif written and not scale:
            scale = _MONEY_LETTERS.get(written.lower(), "")
        year = match.end() - match.start() == 4 and match["number"].isdigit() and 1900 <= value <= 2100
        unit = "%" if match["percent"] else "x" if match["times"] else ""
        found.append(Amount(tidy(value), currency, scale, unit, match.start(), end, year, letter))
    return found


def headline_amount(text: str, language: str | None = None) -> Headline | None:
    """The number ``text`` is about: a change "from X to Y", else a percentage, a multiple, money
    or millions, in this order; ``None`` when there is none or it is doubtful."""
    amounts = find_amounts(text, language)
    openers = [_OPENER.search(text[: a.start]) for a in amounts]
    joiners = [_JOINER.fullmatch(text, a.end, b.start) for a, b in zip(amounts, amounts[1:])]
    skipped = {i for i, opener in enumerate(openers) if opener is not None and opener[1].lower() in _STARTS}
    skipped |= {i for i, a in enumerate(amounts) if _after_dash(text, a.start)}
    ranged = [
        joiner is not None and (opener is not None and not _is_change(opener, joiner) or _is_range(a, b, joiner[1].lower()))
        for a, b, opener, joiner in zip(amounts, amounts[1:], openers, joiners)
    ]
    for i, (opener, joiner) in enumerate(zip(openers, joiners)):
        if opener is not None and joiner is not None and _is_change(opener, joiner):
            old, new = amounts[i], amounts[i + 1]
            open_end = i + 1 < len(ranged) and ranged[i + 1]  # "from 5 to 10-12%"
            if not open_end and not _CLOCK.match(text, new.end) and _tells_change(text[: opener.start()], joiner[1].lower(), old, new):
                pair = _same_scale(old, new)
                if pair is not None:
                    return Headline(pair[1], pair[0], opener.start(), new.end)
            ranged[i] = True
    for i, joined in enumerate(ranged):
        if joined:
            skipped |= {i, i + 1}
    single = [a for i, a in enumerate(amounts) if i not in skipped]
    for kind in (lambda a: a.unit == "%", lambda a: a.unit == "x", lambda a: a.currency, lambda a: a.scale and not a.letter):
        for amount in single:
            if kind(amount):
                return Headline(amount, None, amount.start, amount.end)
    return None


def _after_dash(text: str, start: int) -> bool:
    """Whether a dash that is no minus sign touches the number (the end of a range, "GPT-4")."""
    return start > 0 and text[start - 1] in "-–−"


def _is_change(opener: re.Match[str], joiner: re.Match[str]) -> bool:
    return joiner[1].lower() in _CHANGES.get(opener[1].lower(), ())


def _is_range(a: Amount, b: Amount, joiner: str) -> bool:
    """Whether "``a`` ``joiner`` ``b``" reads as a range ("$5 to $10", "20 and 80 percent")."""
    if joiner in _DASHES:
        return joiner != "" or b.value < 0
    if a.bare:
        return not a.year
    if joiner in _AND:
        return False  # "20% and 30%": two numbers
    if b.bare:  # "$5 to 10", but not "$500 to 40 families" or "$5 million to 40 schools"
        return bool(a.currency) and not a.scale and a.value < b.value
    return a.unit == b.unit and b.currency in ("", a.currency)


def _tells_change(lead: str, joiner: str, old: Amount, new: Amount) -> bool:
    """Whether the words before "from" and the two amounts make a change, not hours or a range."""
    if old.year and (new.year or not new.bare) or old.currency != new.currency or old.unit not in ("", new.unit):
        return False
    if new.currency and min(old.value, new.value) < 0:
        return False  # plan writes the minus in the stat's prefix, which both values share
    clause = re.split(r"[,;:.()]|\b(?:and|e|und)\b", lead.rstrip(" ,"))[-1]
    near = [w.lower() for w in re.findall(r"[^\W\d_]+", clause)[-4:]]
    verb = any(
        word in _CHANGE_VERBS and (word not in _WEAK_VERBS or all(w.endswith(("ly", "mente")) or w in ("up", "down") for w in near[k + 1 :]))
        for k, word in enumerate(near)
    )
    if verb or joiner in ("para", "auf"):  # "de X para Y" and "von X auf Y" are always changes
        return True
    if joiner != "to" or new.currency or old.bare and new.bare:
        return False  # "de 5% a 12%", "plans from $5 to $50", "from 9 to 5"
    return not _RANGE_WORDS.intersection(near)


def _same_scale(old: Amount, new: Amount) -> tuple[Amount, Amount] | None:
    """Both amounts in the new one's magnitude, ``None`` when one lacks it and may mean it. A
    number of four digits or more means itself ("from 500,000 to 2 million")."""
    if old.scale != new.scale:
        if not old.scale and 0 < abs(old.value) < 1000:
            ratio = abs(old.value / new.value) if new.value else 0
            if not 1 / _SHARED_RATIO <= ratio <= _SHARED_RATIO:
                return None
            old = replace(old, scale=new.scale)
        elif not new.scale and 0 < abs(new.value) < 1000:
            return None
    return old.in_scale(new.scale), new


# ----- table cells ---------------------------------------------------------------------------------

_MEASURE = re.compile(rf"({_CURRENCY})?\s*({_NUMBER})\s*(%|{'|'.join(_SCALE_WORDS)}|[A-Za-zµμ/]{{1,6}})?", re.IGNORECASE)
_CELL_SCALES = {word: letter.upper() for word, letter in _SCALE_WORDS.items()} | {"bn": "B"}
_MAGNITUDES = _FACTORS | {"K": _FACTORS["k"]}
#: Units that convert into each other, with their size in the smallest one.
_FAMILIES: tuple[dict[str, int], ...] = (
    _MAGNITUDES,
    {"ns": 1, "µs": 10**3, "μs": 10**3, "us": 10**3, "ms": 10**6, "s": 10**9, "min": 60 * 10**9, "h": 3600 * 10**9},
    {"KB": 1, "kB": 1, "MB": 10**3, "GB": 10**6, "TB": 10**9},
    {"mm": 1, "cm": 10, "m": 10**3, "km": 10**6},
    {"mg": 1, "g": 10**3, "kg": 10**6},
)


@dataclass(frozen=True)
class Measure:
    """A numeric table cell: ``currency``, ``value`` and ``unit`` (``ms``, ``%``, ``M``)."""

    currency: str
    value: int | float
    unit: str

    @property
    def zero(self) -> bool:
        """Whether it is a bare 0, which fits any unit."""
        return self.value == 0 and not self.unit


def read_measure(text: str, language: str | None = None) -> Measure | None:
    """The numeric cell ``text`` (``$1,200``, ``45 ms``, ``81%``), ``None`` for any other."""
    match = _MEASURE.fullmatch(text.strip())
    value = read_number(match[2], language) if match is not None else None
    if match is None or value is None:
        return None
    currency, unit = match[1] or "", match[3] or ""
    unit = _CELL_SCALES.get(unit.lower(), unit)
    if currency:
        unit = _MONEY_LETTERS.get(unit, unit)
    return Measure(currency, tidy(value), unit)


def common_measure(cells: Sequence[Measure]) -> tuple[str, list[int | float], str] | None:
    """``(currency, values, unit)`` of ``cells`` in the unit of the largest one; ``None`` when
    their units do not convert, their currencies differ or a value would vanish."""
    written = [c for c in cells if not c.zero]
    if len({c.currency for c in written}) > 1:
        return None
    currency = written[0].currency if written else cells[0].currency
    units = {c.unit for c in written}
    if len(units) <= 1:
        return currency, [c.value for c in cells], units.pop() if units else ""
    family = next((f for f in _FAMILIES if units <= f.keys()), None)
    if family is None:
        return None
    unit = max(written, key=lambda c: c.value * family[c.unit]).unit
    values = [tidy(c.value * family[c.unit] / family[unit]) if c.value else 0 for c in cells]
    if any(v and round(v, 6) == 0 for v in values):
        return None  # shown as a false zero (charts write at most 6 decimals)
    return currency, values, unit


def unit_suffix(unit: str) -> str:
    """``unit`` as written after a number: " ms", but "%" and "M"."""
    return unit if unit in _MAGNITUDES or unit == "%" else f" {unit}"
