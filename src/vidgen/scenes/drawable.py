"""Text that code and terminal scenes can draw with one glyph per character: a status emoji
becomes a similar symbol, any other emoji :data:`PLACEHOLDER`."""

import logging
import re
import unicodedata
from collections.abc import Iterable

log = logging.getLogger("vidgen.scenes")

#: Drawn in place of an emoji that has no similar symbol.
PLACEHOLDER = "□"
#: Emoji with a similar one-character symbol.
SYMBOLS = {
    "✅": "✓", "❌": "✗", "❎": "✗", "⭐": "★", "🌟": "★", "⚡": "↯", "❗": "!", "❓": "?", "➕": "+", "➖": "-",
    **dict.fromkeys("🔴🟠🟡🟢🔵🟣🟤⚫", "●"), "⚪": "○",
    **dict.fromkeys("🟥🟧🟨🟩🟦🟪🟫⬛", "■"), "⬜": "□",
}

#: Characters below U+10000 that are emoji without a variation selector (Unicode ``Emoji_Presentation``).
_BMP_EMOJI = (
    "\u231a\u231b\u23e9-\u23ec\u23f0\u23f3\u25fd\u25fe\u2614\u2615\u2648-\u2653\u267f\u2693\u26a1\u26aa\u26ab\u26bd\u26be\u26c4\u26c5"
    "\u26ce\u26d4\u26ea\u26f2\u26f3\u26f5\u26fa\u26fd\u2705\u270a\u270b\u2728\u274c\u274e\u2753-\u2755\u2757\u2795-\u2797\u27b0\u27bf"
    "\u2b1b\u2b1c\u2b50\u2b55"
)
#: The emoji blocks from U+1F000 up (not the ornamental, alchemical and arrow blocks between them).
_HIGH_EMOJI = "\U0001f000-\U0001f02f\U0001f0a0-\U0001f64f\U0001f680-\U0001f6ff\U0001f7e0-\U0001f7ff\U0001f900-\U0001f9ff\U0001fa70-\U0001faff"
_SKIN = "[\U0001f3fb-\U0001f3ff]"
_JOINED = f"\u200d[\u2190-\u2bff{_HIGH_EMOJI}]"
#: One whole emoji: a keycap (its key captured), a flag, or a character with what modifies and joins
#: it. A symbol that is text by default (such as U+2764) counts only with a skin tone or a joiner.
_EMOJI = re.compile(
    "([0-9#*])\ufe0f?\u20e3"
    "|[\U0001f1e6-\U0001f1ff]{2}"
    f"|(?:[{_BMP_EMOJI}{_HIGH_EMOJI}]|[\u2600-\u27bf](?=\ufe0f?(?:{_SKIN}|{_JOINED})))"
    f"[\ufe0e\ufe0f]?{_SKIN}?[\U000e0020-\U000e007f]*(?:{_JOINED}\ufe0f?{_SKIN}?)*"
)


def drawable_text(text: str, *, keep_format: bool = False) -> tuple[str, list[tuple[int, str]]]:
    """``text`` with its emoji, accents and invisible characters made drawable (same line count), and
    the (1-based line, emoji) of each placeholder. ``keep_format`` keeps the zero-width characters."""
    if text.isascii():
        return text, []
    text = unicodedata.normalize("NFC", text)
    placeholders: list[tuple[int, str]] = []

    def symbol(match: re.Match[str]) -> str:
        if match[1]:
            return match[1]
        emoji = match[0]
        drawn = SYMBOLS.get(emoji.rstrip("\ufe0e\ufe0f"))
        if drawn is None:
            placeholders.append((text.count("\n", 0, match.start()) + 1, emoji))
        return drawn or PLACEHOLDER

    drawn_text = _EMOJI.sub(symbol, text)
    kept = (c for c in drawn_text if c not in "\ufe0e\ufe0f" and (keep_format or unicodedata.category(c) != "Cf"))
    return "".join(kept), placeholders


def warn_placeholders(scene_id: str, fields: Iterable[tuple[str, list[tuple[int, str]]]]) -> None:
    """Log one warning naming each placeholder's emoji and where it is; ``fields``: the config
    field and the placeholders :func:`drawable_text` found in it."""
    places: dict[str, list[str]] = {}
    for field, placeholders in fields:
        for line, emoji in dict.fromkeys(placeholders):
            places.setdefault(emoji, []).append(f"{field} line {line}")
    if places:
        found = "; ".join(f"{emoji} ({', '.join(where)})" for emoji, where in places.items())
        log.warning("scene '%s': drawn as %s, as a listing cannot show it: %s", scene_id, PLACEHOLDER, found)
