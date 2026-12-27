"""``quote``: a pull quote with a large typographic quote mark and an attribution."""

from itertools import accumulate
from typing import Any

from vidgen.api import *

#: The marks that close a quotation opened by the key.
CLOSING_MARKS = {"“": "”", "„": "“”", "”": "”", "«": "»", "»": "«", "‘": "’", '"': '"', "'": "'"}
SINGLE_MARKS, DOUBLE_MARKS = "‘’'", "“”„«»\""


def without_outer_marks(text: str) -> str:
    """``text`` without the quotation marks around all of it (also nested pairs, two double marks that
    do not match, and one at only one end); ``text`` itself when nothing else is in it."""
    shown = text.strip()
    while shown:
        if _is_one_quotation(shown):
            shown = shown[1:-1].strip()
            continue
        opened, closed = shown[0] in DOUBLE_MARKS, shown[-1] in DOUBLE_MARKS
        inside = shown[opened : len(shown) - closed]
        is_inch = shown[-1] == '"' and not opened and inside[-1].isnumeric()   # 6'2"
        if inside == shown or is_inch or not set(DOUBLE_MARKS).isdisjoint(inside):
            return shown
        shown = inside.strip()
    return text


def _is_one_quotation(text: str) -> bool:
    """Whether the first and the last character are the two marks of one quotation."""
    first, last = text[0], text[-1]
    if len(text) < 2 or last not in CLOSING_MARKS.get(first, ""):
        return False
    steps = []   # of the marks inside: 1 opens a quotation, -1 closes one
    for before, mark, after in zip(text, text[1:-1], text[2:]):
        if mark not in first + CLOSING_MARKS[first] or (mark in "'’" and before.isalpha() and after.isalpha()):
            continue
        if first == last:   # one mark for both: told apart by its neighbours
            opens = before.isspace() and not after.isspace() or after.isalnum() and not before.isalnum()
        else:
            opens = mark == first
        steps.append(1 if opens else -1)
    first_closed = min(accumulate(steps), default=0) < 0
    last_opened = max(accumulate(reversed(steps)), default=0) > 0
    if first in SINGLE_MARKS:   # one alone may be an apostrophe: ‘The dogs’ bowl’
        return not (first_closed and last_opened)
    return not (first_closed or last_opened)


@scene("quote")
class Quote(NarratedScene):
    """Beat 1 reveals the quote, beat 2 the attribution (both in beat 1 if there is only one).

    A pair of quotation marks around all of ``text`` is removed (the scene draws its own mark);
    marks inside it stay.

    Action targets: ``mark`` (the quote mark), ``quote``, ``author``, ``source`` (those present).
    """

    outro = 0.5
    target_patterns = ("mark", "quote", "author", "source")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``mark``, ``quote``, then ``author`` and ``source`` when given."""
        return ["mark", "quote"] + (["author"] if params.author else []) + (["source"] if params.source else [])
    #: In a vertical frame the quote, its mark and the author grow by this factor.
    portrait_growth = 1.25

    class Params(SceneParams):
        text: TranslatableWords = Field(min_length=1)
        """The quote."""
        author: TranslatableStr = ""
        """Shown as '- author'."""
        source: TranslatableWords = ""
        """Shown smaller under the author."""
        size: ThemeSize = "subtitle"
        """Quote text size (shrunk if long)."""
        color: ThemeColor = "text"
        """Quote text color."""
        mark_color: ThemeColor = "primary"
        """Color of the large quote mark."""
        mark_font: str | None = None
        """Font of the quote mark; default: the theme's font for the `quote_mark` role (font_serif, Source Serif 4)."""
        author_color: ThemeColor = "text"
        """Author color."""
        source_color: ThemeColor = "dim"
        """Source color."""

    def construct(self) -> None:
        p = self.params
        area = self.safe_area
        grow = self.portrait_growth if self.is_portrait else 1.0
        width = area.width * (1.0 if self.is_portrait else 0.78)
        size = float(self.theme.size(p.size)) * grow
        body_text = without_outer_marks(p.text)
        mark = self.text("“", size=size * 4, color=p.mark_color, weight=BOLD, font=p.mark_font or self.theme.font_for("quote_mark"))
        body = fit_text(body_text, width, area.height * 0.55, size=size, color=p.color, role="quote")
        attribution = VGroup()
        author = source = None
        if p.author:
            author = fit_text(f"— {p.author}", width, size=float(self.theme.size("body")) * grow, color=p.author_color, weight=BOLD)
            attribution.add(author)
        if p.source:
            source = fit_text(p.source, width, size="caption", color=p.source_color)
            attribution.add(source)
        attribution.arrange(DOWN, buff=0.14)

        card = VGroup(mark, body)
        mark.next_to(body, UP, buff=0.3)
        if len(attribution):
            attribution.next_to(body, DOWN, buff=0.6)
            card.add(attribution)
        place(card, area, max_scale=1.0)

        first = [
            self.target("mark", mark, entrance=lambda: [FadeIn(mark, scale=0.85)]),
            self.target("quote", body, entrance=lambda: [FadeIn(body, shift=UP * 0.15)]),
        ]
        second = [
            self.target(name, m, entrance=lambda m=m: [FadeIn(m, shift=UP * 0.12)])
            for name, m in (("author", author), ("source", source))
            if m is not None
        ]
        steps: list = [lambda: [a for t in first for a in self.entrance(t)]]  # entrance(): never twice
        if second:
            steps.append(lambda: [a for t in second for a in self.entrance(t)])
        self.reveal(steps, fraction=0.6, cap=1.2)
        self.finish()
