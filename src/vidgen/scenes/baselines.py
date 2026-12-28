"""Which characters the glyphs of a line of text draw, and where its baseline is: shared by the
scenes and overlays that line texts up, and by ``vidgen.charts``."""

import unicodedata
from collections.abc import Iterable
from functools import lru_cache
from statistics import median

from vidgen.api import *

#: Letters and digits that stand on the baseline (no descender): Latin, Cyrillic, Greek.
BASELINE_CHARS = frozenset(
    "abcdefhiklmnorstuvwxzABCDEFGHIKLMNOPRSTUVWXYZ0123456789"
    "абвгеёжзийклмнопстхчшъыьэюяіїєґАБВГЕЁЖЗИЙКЛМНОПРСТУФХЧШЪЫЬЭЮЯІЇЄҐ"
    "αδεθικλνοπστυωάέίόύώΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
)
#: Pixels per character and unit of font size that a ``Text`` takes at most in Manim's drawing of it
#: (1.25 em, wider than a bold W).
MAX_CHAR_PX = 1.25 * (4 / 3) / 4.8
#: Font size at which a line is measured beside an H (less for a long line).
PROBE_SIZE = 48.0


def drawing_scale(text: str, size: float) -> float:
    """The share of ``size`` (at most 1) at which Manim draws the whole line ``text``: its drawing
    is as wide as the picture and leaves out glyphs past its edge."""
    room = max(config.pixel_width - 2 * START_X, 1)
    return min(1.0, room / (max(len(text), 1) * size * MAX_CHAR_PX))


def drawn_text(line: str) -> str:
    """``line`` as the picture shows it: :func:`prose_text`, a letter and its accent as one character."""
    return unicodedata.normalize("NFC", prose_text(line))


def _is_split_vowel(char: str) -> bool:
    """Whether ``char`` is a vowel sign that fonts draw as two glyphs, often around the letter (Thai, Lao, Khmer, Bengali, Tamil...)."""
    return char in "\u0e33\u0eb3\u17be\u17bf\u17c0\u17c4\u17c5" or (
        unicodedata.category(char).startswith("M") and len(unicodedata.normalize("NFD", char)) > 1
    )


def glyph_chars(mob: Mobject, line: str) -> str | None:
    """The characters of ``line``, as :func:`drawn_text`, that ``mob``'s submobjects draw, one each.
    Manim keeps a submobject per visible character, and without ligatures also one per space in newer
    versions; any other number (joined letters) gives ``None``. So does a line with right-to-left
    letters, whose glyphs are not in the order of its characters, or with a split vowel, which can make
    up for a joined letter elsewhere in the count."""
    line = drawn_text(line)
    if getattr(mob, "glyphs_in_visual_order", False) or any(map(_is_split_vowel, line)):
        return None
    visible = "".join(line.split())
    choices = (line, visible) if getattr(mob, "disable_ligatures", True) else (visible,)
    return next((chars for chars in choices if len(chars) == len(mob.submobjects)), None)


def text_baseline(line: Mobject) -> float:
    """The y of the baseline of ``line``: a ``Text`` (``T``) or a line of a :func:`fit_text` block.

    A line with formulas, code or bold words keeps it as ``baseline_mark``. Else it is read from the
    letters that stand on it. A line without such letters ("gyp", a dash,
    Chinese), or whose glyphs do not pair up with its characters (Arabic, Hindi), is measured once
    beside a capital H. Of any other group of glyphs it is their median bottom."""
    mark = getattr(line, "baseline_mark", None)
    if mark is not None:
        return float(mark.get_y())
    glyphs = [glyph for glyph in line.submobjects if _has_ink(glyph)] or [line]
    if isinstance(line, Text):
        kind = type(line) if getattr(line, "glyphs_in_visual_order", False) else Text
        style = (kind, line.original_text, line.font, line.weight, line.slant, line.disable_ligatures)
    else:
        style = getattr(line, "line_style", None)   # of a line of fit_text
    if style is not None and "\n" not in style[1]:
        chars = glyph_chars(line, style[1]) or ""
        standing = [glyph.get_bottom()[1] for glyph, char in zip(line.submobjects, chars) if char in BASELINE_CHARS and _has_ink(glyph)]
        if standing:
            return float(median(standing))
        share = _baseline_share(*style)
        if share is not None:
            bottom = min(glyph.get_bottom()[1] for glyph in glyphs)
            return float(bottom + share * (max(glyph.get_top()[1] for glyph in glyphs) - bottom))
    return float(median(glyph.get_bottom()[1] for glyph in glyphs))


def baseline_reach(texts: Iterable[Mobject]) -> tuple[float, float]:
    """The most that any of ``texts`` (each a ``Text`` or a line) reaches above and below its baseline."""
    above = below = 0.0
    for text in texts:
        baseline = text_baseline(text)
        above, below = max(above, text.get_top()[1] - baseline), max(below, baseline - text.get_bottom()[1])
    return above, below


def _has_ink(glyph: Mobject) -> bool:
    """Whether ``glyph`` is drawn (a space may be a dot of size 0)."""
    return bool(glyph.has_points()) and glyph.width > 1e-6


@lru_cache(maxsize=4096)
def _baseline_share(kind: type[Text], text: str, font: str, weight: str, slant: str, disable_ligatures: bool) -> float | None:
    """How high the baseline stands over the bottom of the line's ink, as a share of the ink's
    height (``None``: no ink): measured beside an H, the first glyph drawn. ``kind`` is ``Text`` or
    its class for right-to-left letters."""
    beside = f"H {text}"
    left_to_right = {} if kind is Text else {"reads_rtl": False}
    probe = kind(
        beside, font=font, weight=weight, slant=slant, font_size=PROBE_SIZE * drawing_scale(beside, PROBE_SIZE),
        disable_ligatures=disable_ligatures, **left_to_right,
    )
    capital, *rest = (glyph for glyph in probe.submobjects if _has_ink(glyph))
    if not rest:
        return None
    bottom, top = min(glyph.get_bottom()[1] for glyph in rest), max(glyph.get_top()[1] for glyph in rest)
    return float((capital.get_bottom()[1] - bottom) / (top - bottom)) if top > bottom else None
