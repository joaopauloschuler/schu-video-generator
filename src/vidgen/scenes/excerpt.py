"""``excerpt``: a passage of a paper, law or article whose key words are marked one after another."""

import logging
import re
from typing import Any, Literal

import numpy as np

from vidgen.api import *

from .actions import dim_to

log = logging.getLogger("vidgen.scenes")

LINE_SPACING = 0.9
#: Typographic characters and the ones a keyboard gives for them, to name the text's spelling of a mark.
_TYPED = str.maketrans("‘’“”„–—‑−\u00a0\u202f", "''\"\"\"----  ")


def _flat(text: str) -> str:
    """``text`` as it is drawn, its line breaks as spaces."""
    return normalize_text(prose_text(text)).replace("\n", " ")


class ExcerptMark(SceneParams):
    """Words to mark: ``{text, style?, color?, occurrence?}`` or just the words."""

    also_accepts = (str,)
    text_shorthand = {str: "text"}

    text: TranslatableStr = Field(min_length=1)
    """The words, exactly as in the passage (whole words; a line break counts as a space)."""
    style: Literal["highlight", "underline"] = "highlight"
    """highlight: a marker band behind the words; underline: a line under them."""
    color: ThemeColor | None = None
    """Color of this mark (default: mark_color)."""
    occurrence: int | None = Field(default=None, ge=1)
    """Which one, from 1, where the passage has the words several times (ignored where it has them once)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        return {"text": data} if isinstance(data, str) else data

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A plain string is also a mark (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "minLength": 1}, handler(core_schema)]}

    def span(self, passage: str) -> tuple[int, int]:
        """Where the mark is in ``passage`` (a :func:`_flat` text)."""
        words = _flat(self.text)
        found = [m.span() for m in re.finditer(whole_word_pattern(words), passage)] if words else []
        if not found:
            raise ValueError(f"{self.text!r} is not in the text{self._hint(words, passage)}")
        if len(found) == 1:
            return found[0]
        if self.occurrence is None:
            raise ValueError(f"{self.text!r} is in the text {len(found)} times; add occurrence: 1 to {len(found)}, or the words beside it")
        if self.occurrence > len(found):
            raise ValueError(f"occurrence: {self.occurrence}, but {self.text!r} is in the text only {len(found)} times")
        return found[self.occurrence - 1]

    @staticmethod
    def _hint(words: str, passage: str) -> str:
        close = re.search(whole_word_pattern(words.translate(_TYPED)), passage.translate(_TYPED), re.IGNORECASE) if words else None
        if close:
            return f"; the text has {passage[slice(*close.span())]!r} (capitals, quotes, dashes and spaces as there)"
        if words and words in passage:
            return " as whole words; mark whole words"
        return "; copy the words exactly (in a translation: the words of the translated text)"


class _Sweep(Animation):
    """Draws the bands of a mark one after another, as a marker does: at one speed over all lines,
    to the left where the text reads that way."""

    def __init__(self, bands: VGroup, to_left: bool, **kwargs: Any) -> None:
        self.to_left = to_left
        super().__init__(bands, introducer=True, **kwargs)

    def interpolate_mobject(self, alpha: float) -> None:
        left = self.rate_func(alpha) * sum(band.width for band in self.starting_mobject)
        for band, full in zip(self.mobject, self.starting_mobject):
            drawn = min(max(left, 0.0), full.width)
            left -= full.width
            points = full.points.copy()
            if self.to_left:
                points[:, 0] = np.maximum(points[:, 0], full.get_right()[0] - drawn)
            else:
                points[:, 0] = np.minimum(points[:, 0], full.get_left()[0] + drawn)
            band.set_points(points)


@scene("excerpt")
class Excerpt(NarratedScene):
    """A passage of a paper, a law or an article, its key words marked one after another. Step 1
    shows the title, the passage and its source; each further step draws one mark, and the marks
    before it fade.

    Action targets: ``title``, ``text``, ``mark<N>`` (1-based) and ``source`` (those present).
    """

    outro = 0.5
    target_patterns = ("title", "text", "mark<N>", "source")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any), ``text``, ``mark<N>`` per mark, ``source`` (if any)."""
        marks = [f"mark{i}" for i in range(1, len(params.marks) + 1)]
        return (["title"] if params.title else []) + ["text", *marks] + (["source"] if params.source else [])

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """The passage, then one step per mark."""
        return [RevealStep("text"), *(RevealStep(f"mark{i}") for i in range(1, len(params.marks) + 1))]

    class Params(SceneParams):
        text: TranslatableStr = Field(min_length=1, max_length=1200)
        """The passage, word for word (at most 1200 characters)."""
        marks: list[ExcerptMark] = Field(min_length=1, max_length=12)
        """The words to mark, one per step (1-12): their text, or {text, style?, color?, occurrence?}."""
        source: TranslatableStr = ""
        """Where the passage is from, under it."""
        title: TranslatableStr = ""
        """Optional title on top."""
        size: ThemeSize = "subtitle"
        """Passage text size (shrunk if long)."""
        color: ThemeColor = "text"
        """Passage text color."""
        mark_color: ThemeColor = "highlight"
        """Color of the marks."""
        source_color: ThemeColor = "dim"
        """Source color."""

        @model_validator(mode="after")
        def _marks_are_in_the_text(self) -> SceneParams:
            self.mark_spans()
            return self

        def mark_spans(self) -> list[tuple[int, int]]:
            """``(start, end)`` of each mark in the passage as drawn."""
            passage = _flat(self.text)
            spans: list[tuple[int, int]] = []
            for i, mark in enumerate(self.marks, start=1):
                try:
                    start, end = mark.span(passage)
                except ValueError as err:
                    raise ValueError(f"mark{i}: {err}") from None
                for k, (a, b) in enumerate(spans, start=1):
                    if start < b and a < end:
                        raise ValueError(f"mark{k} {self.marks[k - 1].text!r} and mark{i} {mark.text!r} overlap in the text")
                spans.append((start, end))
            return spans

    #: In a vertical frame the passage grows by this factor (as ``quote``'s).
    portrait_growth = 1.25
    #: Width of the passage in a wide frame, as a share of the safe area.
    wide_share = 0.86
    #: Opacity of a marker band, and of the marks before the newest (as a factor).
    band_opacity = 0.28
    dimmed_opacity = 0.5

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        first: list[Target] = []
        if p.title:
            title = chart_title(p.title)
            body = body.below(title, gap=0.65)
            first.append(self.target("title", title, entrance=lambda: [FadeIn(title, shift=DOWN * 0.15)]))
        passage, bands, source = self._layout(body)
        first.append(self.target("text", passage, entrance=lambda: [FadeIn(passage, shift=UP * 0.15)]))
        to_left = reads_right_to_left(p.text)
        marks: list[Target] = []

        def enter(i: int) -> list[Animation]:
            others = [t for k, t in enumerate(marks) if k != i]
            return [_Sweep(bands[i], to_left), *(dim_to(t, part, self.dimmed_opacity) for t in others for part in self.on_screen_parts(t))]

        marks += [self.target(f"mark{i + 1}", band, entrance=lambda i=i: enter(i)) for i, band in enumerate(bands)]
        if source is not None:
            first.append(self.target("source", source))
        self.reveal([lambda: [a for t in first for a in self.entrance(t)], *(lambda t=t: self.entrance(t) for t in marks)])
        self.finish()

    def _layout(self, area: Region) -> tuple[Mobject, list[VGroup], Mobject | None]:
        """The passage, the bands of each mark (one per line) and the source (if any), placed in ``area``."""
        p = self.params
        width = area.width * (1.0 if self.is_portrait else self.wide_share)
        smallest = readable_size(self.theme.font_for("quote"))
        size = float(self.theme.size(p.size)) * (self.portrait_growth if self.is_portrait else 1.0)
        band_room = 0.004 * size   # a band is a little larger than its words
        align = "right" if reads_right_to_left(p.text) else "left"
        source = fit_text(p.source, width, size="caption", color=p.source_color, align=align) if p.source else None
        gap = 0.5
        height = area.height - (source.height + gap if source is not None else 0.0)
        passage, used, boxes = fit_marked_text(
            p.text, p.mark_spans(), width - band_room, height - band_room, size=size, min_size=min(size, smallest), color=p.color, align=align, line_spacing=LINE_SPACING, role="quote",
        )
        if used < min(size, smallest) * 0.999:
            log.warning("scene '%s': the passage does not fit this frame at the readable size; shorten it or split it into two scenes", self.spec.id)
        bands = [self._bands(mark, box) for mark, box in zip(p.marks, boxes)]
        block = VGroup(passage, *bands)
        if source is not None:   # never larger than the passage
            source.scale(min(1.0, max(used, readable_size()) / float(self.theme.size("caption"))))
            block.add(source.next_to(passage, DOWN, buff=gap, aligned_edge=RIGHT if align == "right" else LEFT))
        place(block, area, fit="none")
        passage.set_z_index(1)   # over the bands
        return passage, bands, source

    def _bands(self, mark: ExcerptMark, boxes: VGroup) -> VGroup:
        """The look of ``mark``: a band per line, behind the words or under them."""
        bands = VGroup()
        for box in boxes:
            if mark.style == "highlight":
                size, at, opacity = (box.width + box.height * 0.24, box.height * 1.16), box.get_center(), self.band_opacity
            else:
                size, at, opacity = (box.width, box.height * 0.09), box.get_bottom(), 1.0
            band = RoundedRectangle(width=size[0], height=size[1], corner_radius=min(box.height * 0.14, size[1] / 2)).move_to(at)
            bands.add(band.set_stroke(width=0).set_fill(self.theme.color(mark.color or self.params.mark_color), opacity=opacity))
        return bands
