"""On-screen text without emoji, which Manim draws as nothing: a status emoji becomes a similar
symbol; any other becomes :data:`EMOJI_PLACEHOLDER` in code and terminal text, one glyph per
character (:func:`drawable_text`), and is left out of other text (:func:`prose_text`). No manim import."""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Iterable
from typing import TYPE_CHECKING

from vidgen.text_units import CJK_CHAR

if TYPE_CHECKING:
    from vidgen.project import Project

log = logging.getLogger("vidgen.scenes")

#: Drawn in place of an emoji that has no similar symbol.
EMOJI_PLACEHOLDER = "□"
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
        drawn = _symbol(match)
        if drawn is None:
            placeholders.append((text.count("\n", 0, match.start()) + 1, match[0]))
        return drawn or EMOJI_PLACEHOLDER

    drawn_text = _EMOJI.sub(symbol, text)
    kept = (c for c in drawn_text if c not in "\ufe0e\ufe0f" and (keep_format or unicodedata.category(c) != "Cf"))
    return "".join(kept), placeholders


_SELECTOR = re.compile("[\ufe0e\ufe0f]")
#: Stands for an emoji left out, until the spaces around it are tidied.
_LEFT_OUT = "\0"
_GAP = re.compile(f"\\s*(?:{_LEFT_OUT}\\s*)+")
_TAG = re.compile("<[^>]*>")


def _symbol(emoji: re.Match[str]) -> str | None:
    """The character drawn for an :data:`_EMOJI` match (a keycap's key, a similar symbol), if any."""
    return emoji[1] or SYMBOLS.get(emoji[0].rstrip("\ufe0e\ufe0f"))


def _closed_gap(gap: re.Match[str]) -> str:
    """The space that stays where :data:`_GAP` matched in a line."""
    before, after = gap.string[: gap.start()][-1:], gap.string[gap.end() :][:1]
    if not before or not after:
        return ""
    space_before, space_after = gap[0][0].isspace(), gap[0][-1].isspace()
    if not space_before and not space_after:   # an emoji was all that kept two words apart
        return " " if before.isalnum() and after.isalnum() and not CJK_CHAR.search(before + after) else ""
    if (not space_after and after in ".,;:!?…%)]}»”’") or (not space_before and before in "([{«“‘"):
        return ""
    return " "


def prose_text(text: str, *, markup: bool = False) -> str:
    """``text`` as titles, labels and sentences draw it: a status emoji as a similar symbol, any
    other emoji left out with its spaces (a line of nothing else too). A text of such emoji only is
    :data:`EMOJI_PLACEHOLDER`. Text without emoji is returned as it is. ``markup``: Pango markup, whose
    tags are not text and whose lines all stay."""
    if text.isascii() or not (_EMOJI.search(text) or _SELECTOR.search(text)):
        return text
    text = _SELECTOR.sub("", _EMOJI.sub(lambda emoji: _symbol(emoji) or _LEFT_OUT, text))
    if _LEFT_OUT not in text:
        return text
    shown = _TAG.sub("", text) if markup else text
    if all(c == _LEFT_OUT or c.isspace() or unicodedata.category(c) == "Cf" for c in shown):
        text = text.replace(_LEFT_OUT, EMOJI_PLACEHOLDER, 1)
    lines = []
    for line in text.split("\n"):
        tidied = _GAP.sub(_closed_gap, line)
        if tidied or tidied == line or markup:
            lines.append(tidied)
    return "\n".join(lines)


#: Translatable texts that are spoken or go into files, not on screen.
_NOT_DRAWN = re.compile(r"title|metadata\..*|chapters\..*|scenes\.\w+\.(?:chapter(?:\.title)?|beats\.\w+\.text)")
#: A scene's params but its ``title``, which vidgen draws above the page.
_BROWSER_TEXT = re.compile(r"scenes\.(\w+)\.params(?!\.title$)")


def emoji_warnings(project: Project) -> list[str]:
    """``vidgen validate`` warnings: the on-screen texts whose emoji :func:`prose_text` leaves out,
    by config path. Not the texts drawn by a web page, whose browser has the emoji."""
    from vidgen import extensions, registry
    from vidgen.errors import VidgenError
    from vidgen.translation import project_texts

    translated = project.translation.applied if project.translation is not None else {}
    written = str([project.source_data, translated])   # str() escapes a joiner
    if project.config.audio_only or not (_EMOJI.search(written) or "\\u200d" in written):
        return []
    try:
        with extensions.project_session(project):
            items, _ = project_texts(project)
            in_browser = {
                scene.id for scene in project.config.scenes
                if (entry := registry.find(scene.type)) is not None and getattr(entry.cls, "drawn_in_browser", False)
            }
    except VidgenError:
        return []  # a project that does not load its extensions: `vidgen validate` reports it
    out = []
    for item in items:
        page = _BROWSER_TEXT.match(item.key)
        if _NOT_DRAWN.fullmatch(item.key) or (page is not None and page[1] in in_browser):
            continue
        text = translated.get(item.key, ("", item.source))[1]
        emoji = list(dict.fromkeys(match[0] for match in _EMOJI.finditer(text) if _symbol(match) is None))
        if emoji:
            drawn = f"shown as {EMOJI_PLACEHOLDER}" if prose_text(text) == EMOJI_PLACEHOLDER else "left out"
            out.append(f"{item.key}: {' '.join(emoji)} cannot be drawn ({drawn}); use `icon:` where the scene has one, or remove it")
    return out


def warn_placeholders(scene_id: str, fields: Iterable[tuple[str, list[tuple[int, str]]]]) -> None:
    """Log one warning naming each placeholder's emoji and where it is; ``fields``: the config
    field and the placeholders :func:`drawable_text` found in it."""
    places: dict[str, list[str]] = {}
    for field, placeholders in fields:
        for line, emoji in dict.fromkeys(placeholders):
            places.setdefault(emoji, []).append(f"{field} line {line}")
    if places:
        found = "; ".join(f"{emoji} ({', '.join(where)})" for emoji, where in places.items())
        log.warning("scene '%s': drawn as %s, as a listing cannot show it: %s", scene_id, EMOJI_PLACEHOLDER, found)
