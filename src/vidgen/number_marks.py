"""The decimal and thousands marks of the numbers vidgen writes on screen.

:func:`written_marks` knows the marks of a language (``1.234,5`` in German, ``1 234,5`` in
French). While a scene is built, the marks of its video are the :func:`active_number_marks`; the
shared formatters (``format_value``, ``tick_texts``, plot axes...) format a number the English way
and turn it into those marks with :func:`localized_number` or :func:`marked_number`. Outside a
scene the marks are English. A name that is looked up (an action target such as ``point:a@0.5``) is always written
with :data:`ENGLISH_MARKS`. How *narration* numbers are read is
:func:`vidgen.textnorm.number_marks`. No manim import.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, NamedTuple

from vidgen.languages import primary_language
from vidgen.textnorm import number_marks as spoken_marks

if TYPE_CHECKING:
    from vidgen.config import NumberMarksConfig, VideoConfig


class NumberMarks(NamedTuple):
    """The mark before the decimals and the one between groups of three digits (``""``: none)."""

    decimal: str
    thousands: str


#: ``1,234.5``
ENGLISH_MARKS = NumberMarks(".", ",")
_COMMA_DOT = NumberMarks(",", ".")
#: A narrow no-break space (U+202F) between groups: no line breaks at it.
_COMMA_SPACE = NumberMarks(",", "\u202f")
_SWISS = NumberMarks(".", "’")

# The marks follow the Unicode locale data (CLDR 48), with U+202F where it has the wider U+00A0.
_SPACED_LANGUAGES = frozenset(
    "af be bg br cs cv eo et ff fi fr hu hy ka kk ky lt lv nb nn no oc os pl rm ru se sk sq sv tg tk tt uk uz".split()
)
_ENGLISH_STYLE_LANGUAGES = frozenset(
    "ak am ar as bm bn bo ce cy dz ee en fa fil ga gd gu gv ha he hi ig ii ja ki km kn ko kw lg mg mi ml mn mr ms mt my "
    "nd ne om or pa qu sa sd si sn so st sw ta te th ti tl to ug ur yi yo zh zu".split()
)
_REGIONS: dict[str, NumberMarks] = {
    "de-AT": _COMMA_SPACE,
    **dict.fromkeys(("de-CH", "de-LI", "it-CH"), _SWISS),
    "fr-CH": NumberMarks(",", "’"),
    **dict.fromkeys(("fr-LU", "fr-MA"), _COMMA_DOT),
    **{f"es-{region}": ENGLISH_MARKS for region in "419 BZ CU DO GT HN MX NI PA PE PR SV US".split()},
    "es-CR": _COMMA_SPACE,
    **{f"pt-{region}": _COMMA_SPACE for region in "AO CH CV GQ GW LU MO MZ PT ST TL".split()},
    **{f"ar-{region}": _COMMA_DOT for region in "DZ LB LY MA MR TN".split()},
}


def written_marks(language: str | None) -> NumberMarks:
    """The marks of numbers written in ``language`` (a BCP-47 tag; ``None``: English): its
    region's when they differ (``de-CH``), else its language's. English has the same everywhere."""
    if language is None:
        return ENGLISH_MARKS
    code = primary_language(language)
    region = next((part.upper() for part in language.split("-")[1:] if re.fullmatch(r"[A-Za-z]{2}|\d{3}", part)), "")
    if f"{code}-{region}" in _REGIONS:
        return _REGIONS[f"{code}-{region}"]
    if code in _SPACED_LANGUAGES:
        return _COMMA_SPACE
    if code in _ENGLISH_STYLE_LANGUAGES:
        return ENGLISH_MARKS
    return NumberMarks(*spoken_marks(language))


def video_marks(config: VideoConfig) -> NumberMarks:
    """The marks of a video (:func:`marks_for`)."""
    return marks_for(config.number_marks, config.language)


def marks_for(chosen: str | NumberMarksConfig, language: str | None) -> NumberMarks:
    """The marks of a ``number_marks:`` setting, with ``auto`` those of the ``language``. A plain
    space between groups becomes U+202F, so that no line breaks inside a number."""
    if chosen == "auto":
        return written_marks(language)
    return ENGLISH_MARKS if chosen == "english" else NumberMarks(chosen.decimal, chosen.thousands.replace(" ", "\u202f"))


_active: NumberMarks = ENGLISH_MARKS


def active_number_marks() -> NumberMarks:
    """The marks in effect for numbers written now (English outside a scene)."""
    return _active


def set_active_number_marks(marks: NumberMarks) -> None:
    """Make ``marks`` the ones in effect (a scene does this when it is created)."""
    global _active
    _active = marks


def localized_number(text: str, marks: NumberMarks | None = None) -> str:
    """``text``, one number written the English way (``1,234.5``, ``1.5k``, ``2.5 × 10⁻³``), with
    ``marks`` (default: the active ones). Pass only the number: any other ``.`` or ``,`` changes
    too."""
    marks = _active if marks is None else marks
    if marks == ENGLISH_MARKS:
        return text
    return text.translate(str.maketrans({".": marks.decimal, ",": marks.thousands}))


def localized_formula(text: str) -> str:
    """``text``, a formula made from an expression (``y = 0.5·max(x, 2)``), with the active
    decimal mark in its numbers; beside a decimal comma, ``;`` separates the arguments."""
    if _active.decimal == ",":
        text = re.sub(r"\s*,\s*", "; ", text)
    return re.sub(r"\.(?=\d)", _active.decimal, text)


class _MarkedNumber:
    """A number that ``str.format`` writes with other marks; the text around it stays as typed."""

    def __init__(self, value: Any, marks: NumberMarks) -> None:
        self._value, self._marks = value, marks

    def __format__(self, spec: str) -> str:
        return localized_number(format(self._value, spec), self._marks)

    def __str__(self) -> str:
        return localized_number(str(self._value), self._marks)

    __repr__ = __str__


def marked_number(value: Any, marks: NumberMarks | None = None) -> Any:
    """The number ``value`` to pass to ``str.format``, which then writes it with ``marks``
    (default: the active ones): ``"{:,.1f} (est.)".format(marked_number(1234.5))`` -> ``1.234,5 (est.)``."""
    marks = _active if marks is None else marks
    return value if marks == ENGLISH_MARKS else _MarkedNumber(value, marks)
