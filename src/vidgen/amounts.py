"""Amounts in prose and in table cells (``-12%``, ``$1.2 million``, ``900 ms``), for ``vidgen plan``.

:func:`headline_amount` finds the one number a sentence is about, or a change "from X to Y"; the
ends of a range ("between 20 and 80 percent"), working hours, years and negated numbers ("not 40%")
are not such numbers; a limit ("more than $3 million") stays with its number. It returns nothing
rather than a doubtful number. :func:`common_measure` writes the cells of a column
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
#: Magnitudes that are not read (other languages, over a trillion): the number before one is not the amount.
_UNREAD_SCALE = re.compile(
    r"[\s-]?(?:mill[oó]n(?:es)?|millionen|milliarden?|milliards?|bill(?:ionen|ones)|trillones|mrd|mio|"
    r"quadrillions?|quintillions?|lakhs?|crores?)\b",
    re.IGNORECASE,
)
_CLOCK = re.compile(r"\s?[ap]\.?m\b", re.IGNORECASE)

_HEDGES = r"(?:(?:about|around|roughly|nearly|almost|just|over|under|only|cerca\s+de|quase|apenas|fast|etwa)\s+)*"
_OPENER = re.compile(rf"(?<!\w)(from|de|von|between|entre|zwischen)\s+{_HEDGES}$", re.IGNORECASE)
_JOINER = re.compile(rf"\s*(?:(?:up|down)\s+)?(to|para|a|à|auf|bis|até|and|or|e|ou|und|oder|[-–—−]|)(?:(?<=bis)\s+zu\b)?\s*{_HEDGES}", re.IGNORECASE)
_CHANGES = {"from": ("to",), "de": ("para", "a", "à"), "von": ("auf",)}
#: Words after which a number is a starting point, never the headline.
_STARTS = ("from", "between", "entre", "zwischen")
_AND = ("and", "e", "und")
_DASHES = ("-", "–", "—", "−", "")  # "": the dash was read as the second number's sign

#: After these "up to 40%" is a limit ("costs fell up to 40%"), after the other change verbs an arrival.
_FALL_VERBS = frozenset(
    "fell fallen falls falling dropped drop drops dropping decreased decrease decreases cut cuts cutting reduced reduces lowered "
    "shrank declined plunged slid sank down halved slowed slipped dipped eased "
    "caiu caíram diminuiu diminuíram reduziu reduziram baixou baixaram".split()
)
_CHANGE_VERBS = _FALL_VERBS | frozenset(
    "grew grown grow grows growing rose risen rise rises rising went gone increased increase increases climbed climbs jumped jumps "
    "raised improved expanded soared surged doubled tripled quadrupled moved brought "
    "cresceu cresceram subiu subiram passou passaram foi foram aumentou aumentaram saltou saltaram".split()
)
#: Verbs that tell a change only right before "from" ("went to work from 9 to 5" is no change).
_WEAK_VERBS = frozenset("went gone foi foram passou passaram".split())
_RANGE_WORDS = frozenset("range ranges ranged ranging vary varies varied varying anywhere take takes cost costing priced varia variam custa custam".split())
#: A bare number is read in the other one's magnitude ("2 to 9 million") up to this ratio.
_SHARED_RATIO = 20

#: Per language: a limit's sign, the words before the number that say it and those after it. The
#: longer phrases come first ("no more than" before "more than").
_LIMIT_WORDS = {
    "en": (
        ("≤", r"up\s+to|at\s+most|(?:no|not)\s+more\s+than", r"or\s+(?:less|fewer|lower|below)(?!\s+than)"),
        ("≥", r"at\s+least|(?:no|not)\s+(?:less|fewer)\s+than", r"or\s+(?:more|higher|above)(?!\s+than)"),
        ("<", r"(?:less|fewer)\s+than|under|below", None),
        (">", r"more\s+than|over|above", None),
    ),
    "pt": (
        ("≤", r"até|no\s+máximo|não\s+mais\s+(?:de|que|do\s+que)", r"ou\s+menos(?!\s+(?:de|que|do\s+que))"),
        ("≥", r"pelo\s+menos|ao\s+menos|no\s+mínimo|não\s+menos\s+(?:de|que|do\s+que)", r"ou\s+mais(?!\s+(?:de|que|do\s+que))"),
        ("<", r"menos\s+(?:de|que|do\s+que)|abaixo\s+de", None),
        (">", r"mais\s+(?:de|que|do\s+que)|acima\s+de", None),
    ),
    "de": (
        ("≤", r"bis\s+zu|höchstens|maximal|nicht\s+mehr\s+als", r"oder\s+weniger(?!\s+als)"),
        ("≥", r"mindestens|wenigstens|nicht\s+weniger\s+als", r"oder\s+mehr(?!\s+als)"),
        ("<", r"weniger\s+als|unter", None),
        (">", r"mehr\s+als|über", None),
    ),
}
_LIMITS_BEFORE = {
    language: [(sign, re.compile(rf"(?<!\w)({before})\s+(?:an?\s+)?$", re.IGNORECASE)) for sign, before, _ in rows]  # "less than a 40% chance"
    for language, rows in _LIMIT_WORDS.items()
}
_LIMITS_AFTER = {
    language: [(sign, re.compile(rf"\s+(?:{after})\b", re.IGNORECASE)) for sign, _, after in rows if after] for language, rows in _LIMIT_WORDS.items()
}
_PLUS = re.compile(r"\+(?=[\s.,;:!?)]|$)")  # "40%+"
#: "up to" says where a change arrives, not a limit, after a change verb ("went up to 40%") or one of these.
_ARRIVALS = re.compile(r"up\s+to|até|bis\s+zu", re.IGNORECASE)
_ARRIVAL_VERBS = frozenset("add adds added adding shot ramped scaled chegou chegaram".split())
#: Words that already say where or by how much ("from 5% to up to 9%", "by up to 40%").
_BEFORE_LIMITS = ("to", "by", "para", "em", "auf", "um")
#: A comparison word whose first half is missing or unknown ("faster than 40%"): the number is doubtful.
_THAN = {"en": re.compile(r"(?<!\w)than\s+(?:an?\s+)?$", re.IGNORECASE), "pt": re.compile(r"(?<!\w)do\s+que\s+$", re.IGNORECASE), "de": re.compile(r"(?<!\w)als\s+$", re.IGNORECASE)}

#: Where a clause ends; a mark inside a number ("1.5", "1,200") does not end one.
_CLAUSE_END = re.compile(r"[.,:](?!\d)|[;!?()—]|\s[-–]\s|\b(?:but|mas|aber|sondern)\b", re.IGNORECASE)
#: "without" and its like negate only what follows closely ("without paying $20", but not "without
#: insulation a house loses 40%").
_NEAR = r"\b(?=\s+(?:\S+\s+){0,3}$)"
_NEGATIONS = {
    "en": re.compile(rf"(?:\b(?:not|never|no|nobody|none|cannot|without{_NEAR})|n['’]t)\b(?!\s+(?:only|just|doubt|surprisingly|(?:more|less|fewer)\s+than)\b)", re.IGNORECASE),
    "pt": re.compile(rf"\b(?:não|nunca|ninguém|nenhuma?|nem|sem{_NEAR})\b(?!\s+(?:(?:é\s+|são\s+)?(?:só|apenas|somente)|(?:mais|menos)\s+(?:de|que|do\s+que))\b)", re.IGNORECASE),
    "de": re.compile(rf"\b(?:nicht|nie|niemand|ohne{_NEAR}|kein(?:e[mnrs]?)?)\b(?!\s+(?:nur|(?:mehr|weniger)\s+als)\b)", re.IGNORECASE),
}


@dataclass(frozen=True)
class Amount:
    """A number as written: its ``currency`` (``R$``), signed ``value``, ``scale`` (``k``, ``M``,
    ``B``, ``T``), ``unit`` (``%`` or ``x``), its ``limit`` (``<``, ``>``, ``≤``, ``≥``), the
    ``decimals`` written, and its place in the text (``start``, ``end``: the limit's words too)."""

    value: float
    currency: str = ""
    scale: str = ""
    unit: str = ""
    start: int = 0
    end: int = 0
    year: bool = False
    #: The magnitude is a letter without a currency ("4K"): often a name, not a quantity.
    letter: bool = False
    limit: str = ""
    decimals: int = 0

    @property
    def bare(self) -> bool:
        """Whether it is a number and nothing else."""
        return not (self.currency or self.scale or self.unit)

    def in_scale(self, scale: str) -> Amount:
        """The same amount written in another magnitude (900 k -> 0.9 M)."""
        if scale == self.scale:
            return self
        return replace(self, value=tidy(self.value * _FACTORS[self.scale] / _FACTORS[scale]), scale=scale, decimals=0)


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


def tidy(value: float) -> int | float:
    """``value`` to 10 significant digits (no float noise), as an ``int`` when it is whole."""
    value = float(f"{value:.10g}")
    return int(value) if value.is_integer() else value


# ----- prose ---------------------------------------------------------------------------------------


def find_amounts(text: str, language: str | None = None) -> list[Amount]:
    """The amounts written in ``text``, in order (a number with an unknown unit is a bare one)."""
    found: list[Amount] = []
    for match in _AMOUNT.finditer(text):
        plain = plain_number(match["number"], language)
        if plain is None or _UNREAD_SCALE.match(text, match.end()):
            continue
        value, decimals = float(plain), len(plain.partition(".")[2])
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
        amount = Amount(tidy(value), currency, scale, unit, match.start(), end, year, letter, decimals=decimals)
        limited = _with_limit(text, amount, found[-1] if found else None, primary_language(language))
        if limited is not None:
            found.append(limited)
    return found


def _with_limit(text: str, amount: Amount, previous: Amount | None, language: str) -> Amount | None:
    """``amount`` with the limit the words around it say ("more than", "or less"); ``None`` when
    those words are doubtful ("up to 40% or more", "faster than 40%")."""
    lead = text[: amount.start]
    before, start = "", amount.start
    for sign, words_before in _LIMITS_BEFORE.get(language, ()):
        words = words_before.search(lead)
        if words is not None:
            if not _is_arrival(text, words, previous):
                before, start = sign, words.start()
            break
    else:
        if language in _THAN and _THAN[language].search(lead):
            return None
    after, end = "", amount.end
    plus = _PLUS.match(text, amount.end)
    for sign, tail in [("≥", plus), *((sign, words_after.match(text, amount.end)) for sign, words_after in _LIMITS_AFTER.get(language, ()))]:
        if tail is not None:
            after, end = sign, tail.end()
            break
    if before and after and before != after:
        return None
    return replace(amount, limit=before or after, start=start, end=end)


def _is_arrival(text: str, words: re.Match[str], previous: Amount | None) -> bool:
    """Whether the limit ``words`` are an "up to" that ends a change or a range: after a change
    verb ("went up to 40%") or a first amount ("from 5% in May up to 12%")."""
    if _ARRIVALS.fullmatch(words[1]) is None:
        return False
    lead = text[: words.start()]
    last = re.search(r"([^\W\d_]+)\s+$", lead)
    word = last[1].lower() if last is not None else ""
    if word in _CHANGE_VERBS - _FALL_VERBS | _ARRIVAL_VERBS:
        return True
    if word in _BEFORE_LIMITS or previous is None or previous.year or previous.start < _clause_start(lead):
        return False
    return not lead[previous.end :].strip() or _OPENER.search(text[: previous.start]) is not None


def _clause_start(lead: str) -> int:
    """Where the clause that ``lead`` ends in starts."""
    return max((mark.end() for mark in _CLAUSE_END.finditer(lead)), default=0)


def _is_negated(text: str, start: int, language: str) -> bool:
    """Whether a negation stands before ``start`` in its clause ("does not save 40%")."""
    lead = text[:start]
    return language in _NEGATIONS and _NEGATIONS[language].search(lead, _clause_start(lead)) is not None


def headline_amount(text: str, language: str | None = None) -> Headline | None:
    """The number ``text`` is about: a change "from X to Y", else a percentage, a multiple, money
    or millions, in this order; ``None`` when there is none or it is doubtful."""
    amounts = find_amounts(text, language)
    negated = {i for i, a in enumerate(amounts) if _is_negated(text, a.start, primary_language(language))}
    openers = [_OPENER.search(text[: a.start]) for a in amounts]
    joiners = [_JOINER.fullmatch(text, a.end, b.start) for a, b in zip(amounts, amounts[1:])]
    skipped = {i for i, opener in enumerate(openers) if opener is not None and opener[1].lower() in _STARTS}
    skipped |= negated | {i for i, a in enumerate(amounts) if _after_dash(text, a.start)}
    ranged = [
        joiner is not None and (opener is not None and not _is_change(opener, joiner) or _is_range(a, b, joiner[1].lower()))
        for a, b, opener, joiner in zip(amounts, amounts[1:], openers, joiners)
    ]
    for i, (opener, joiner) in enumerate(zip(openers, joiners)):
        if opener is not None and joiner is not None and _is_change(opener, joiner):
            old, new = amounts[i], amounts[i + 1]
            open_end = i + 1 < len(ranged) and ranged[i + 1]  # "from 5 to 10-12%"
            doubtful = open_end or old.limit or new.limit or negated & {i, i + 1}
            if not doubtful and not _CLOCK.match(text, new.end) and _tells_change(text[: opener.start()], joiner[1].lower(), old, new):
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
    """A numeric table cell: ``currency``, ``value``, ``unit`` (``ms``, ``%``, ``M``) and the
    ``decimals`` written."""

    currency: str
    value: int | float
    unit: str
    decimals: int = 0

    @property
    def scaled(self) -> bool:
        """Whether the unit is a magnitude (``M``)."""
        return self.unit != "" and self.unit in _MAGNITUDES

    @property
    def zero(self) -> bool:
        """Whether it is a bare 0, which fits any unit."""
        return self.value == 0 and not self.unit


def read_measure(text: str, language: str | None = None) -> Measure | None:
    """The numeric cell ``text`` (``$1,200``, ``45 ms``, ``81%``), ``None`` for any other."""
    match = _MEASURE.fullmatch(text.strip())
    plain = plain_number(match[2], language) if match is not None else None
    if match is None or plain is None:
        return None
    currency, unit = match[1] or "", match[3] or ""
    unit = _CELL_SCALES.get(unit.lower(), unit)
    if currency:
        unit = _MONEY_LETTERS.get(unit, unit)
    return Measure(currency, tidy(float(plain)), unit, len(plain.partition(".")[2]))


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
