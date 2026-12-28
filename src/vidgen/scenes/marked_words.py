"""Words of a text on screen that a scene marks (``excerpt``) or recolours (``text_card``)."""

import re
from collections.abc import Sequence
from typing import Any

from vidgen.api import *

#: Typographic characters and the ones a keyboard gives for them, to name the text's spelling of a mark.
_TYPED = str.maketrans("‘’“”„–—‑−\u00a0\u202f", "''\"\"\"----  ")


def _flat(text: str) -> str:
    """``text`` as it is drawn, its line breaks as spaces."""
    return normalize_text(prose_text(text)).replace("\n", " ")


class MarkedWords(SceneParams):
    """Words of a text: ``{text, color?, occurrence?}`` or just the words."""

    also_accepts = (str,)
    text_shorthand = {str: "text"}

    text: TranslatableStr = Field(min_length=1)
    """The words, exactly as in the text (whole words; a line break counts as a space)."""
    color: ThemeColor | None = None
    """Color of these words (default: the scene's)."""
    occurrence: int | None = Field(default=None, ge=1)
    """Which one, from 1, where the text has the words several times (ignored where it has them once)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        return {"text": data} if isinstance(data, str) else data

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A plain string is also a mark (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "minLength": 1}, handler(core_schema)]}

    def span(self, passage: str) -> tuple[int, int]:
        """Where the words are in ``passage`` (a :func:`_flat` text)."""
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


def marked_spans(text: str, marks: Sequence[MarkedWords]) -> list[tuple[int, int]]:
    """``(start, end)`` of each mark in ``normalize_text(prose_text(text))``. ``ValueError`` naming
    ``mark<N>`` when one is not there, there several times, or overlaps another."""
    passage = _flat(text)
    spans: list[tuple[int, int]] = []
    for i, mark in enumerate(marks, start=1):
        try:
            start, end = mark.span(passage)
        except ValueError as err:
            raise ValueError(f"mark{i}: {err}") from None
        for k, (a, b) in enumerate(spans, start=1):
            if start < b and a < end:
                raise ValueError(f"mark{k} {marks[k - 1].text!r} and mark{i} {mark.text!r} overlap in the text")
        spans.append((start, end))
    return spans
