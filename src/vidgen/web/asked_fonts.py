"""Warnings for a ``web`` scene's page that asks for a font or a weight it does not get.

``data/web/fonts-asked.js`` records what the page asks for (:class:`~vidgen.web.page.WebPage` reads it
after some screenshots); this module compares it with the page's font faces. Without a warning,
Chromium draws another weight or another font and says nothing.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from vidgen import fonts
from vidgen.errors import VidgenError
from vidgen.web.inputs import declared_families

HELPER_FILE = Path(__file__).resolve().parent.parent / "data" / "web" / "fonts-asked.js"
#: Family names that stand for a font of the computer (casefolded), besides ``ui-...``.
GENERIC_NAMES: frozenset[str] = fonts.GENERIC_FAMILIES | {"cursive", "fantasy", "fangsong", "math", "emoji", "-apple-system", "blinkmacsystemfont"}
#: The families Chromium gives an element that names none, read on a blank page: the argument of the helper's ``read``.
DEFAULT_FAMILIES_SCRIPT = """() => {
  const button = document.documentElement.appendChild(document.createElement('button'));
  const families = {text: getComputedStyle(document.documentElement).fontFamily, control: getComputedStyle(button).fontFamily};
  button.remove();
  return families;
}"""
PAUSE_SCRIPT = "on => window.__vidgenFontsAsked && window.__vidgenFontsAsked.pause(on)"
READ_SCRIPT = "defaults => window.__vidgenFontsAsked ? window.__vidgenFontsAsked.read(defaults) : null"

_NAMED_WEIGHTS = {"normal": 400, "bold": 700}


@dataclass(frozen=True)
class AskedFont:
    """A font the page asks for: the first family of its list, as written."""

    family: str
    weight: int
    italic: bool


@dataclass(frozen=True)
class PageFace:
    """A font face of the page; ``lightest`` and ``heaviest`` are equal for a static font."""

    family: str
    lightest: int
    heaviest: int
    italic: bool


def helper_source() -> str:
    """The script Chromium runs before any script of the page (top frame only)."""
    return f"(() => {{\nif (window.top !== window) return;\n{HELPER_FILE.read_text(encoding='utf-8')}\n}})();\n"


def family_key(family: str) -> str:
    """``family`` without spaces and letter case: ``Space Grotesk`` and Google's ``spacegrotesk`` are one family."""
    return re.sub(r"[\s+_-]", "", family).lower()


def _is_italic(style: str) -> bool:
    return style.startswith(("italic", "oblique"))


def first_family(families: str) -> str | None:
    """The first name of a CSS family list as Chromium writes it, or ``None`` for a generic one (``serif``)."""
    match = re.match(r'\s*(?:"((?:[^"\\]|\\.)*)"|([^,]+))', families)
    if match is None:
        return None
    if match[1] is not None:
        return re.sub(r"\\(.)", r"\1", match[1]).strip() or None
    name = match[2].strip()
    return None if name.casefold() in GENERIC_NAMES or name.casefold().startswith("ui-") else name or None


def canvas_font(font: str) -> AskedFont | None:
    """What a canvas font asks for (``italic 900 * "Titan One", serif``, ``*`` for the size)."""
    before, _, families = font.partition("*")
    family = first_family(families)
    if family is None:
        return None
    words = before.split()
    weight = next((_NAMED_WEIGHTS.get(word) or int(word) for word in words if word == "bold" or word.isdigit()), 400)
    return AskedFont(family, weight, any(_is_italic(word) for word in words))


def element_font(families: str, weight: str, style: str) -> AskedFont | None:
    """What an element's computed ``font-family``, ``font-weight`` and ``font-style`` ask for."""
    family = first_family(families)
    return None if family is None else AskedFont(family, round(float(weight)), _is_italic(style))


def page_face(family: str, weight: str, style: str) -> PageFace:
    """A ``FontFace`` of ``document.fonts`` from its ``family``, ``weight`` (``normal``, ``700``, ``100 900``) and ``style``.
    A weight in other words (``auto``) counts as every weight."""
    try:
        weights = [_NAMED_WEIGHTS.get(word) or round(float(word)) for word in weight.split()] or [400]
    except ValueError:
        weights = [1, 1000]
    return PageFace(family.strip("\"'"), min(weights), max(weights), _is_italic(style))


def chosen_face(asked: AskedFont, faces: Collection[PageFace]) -> PageFace | None:
    """The face CSS picks for ``asked``, a weight of 600 or more, among the family's faces: of the same
    style when there is one, then the nearest heavier one, else the heaviest."""
    own = [face for face in faces if face.family.casefold() == asked.family.casefold()]
    own = [face for face in own if face.italic == asked.italic] or own
    heavier = [face for face in own if face.heaviest >= asked.weight]
    if heavier:
        return min(heavier, key=lambda face: max(face.lightest, asked.weight))
    return max(own, key=lambda face: face.heaviest, default=None)


def weight_warning(asked: AskedFont, faces: Collection[PageFace], is_own: bool = False) -> str | None:
    """The warning for a weight that is drawn clearly lighter (or that Chromium smears bold), for a family among ``faces``.
    ``is_own``: only the page declares the family (its ``@font-face`` or ``new FontFace``), under a name of its choice."""
    face = chosen_face(asked, faces) if asked.weight >= 600 else None
    if face is None or not (face.heaviest < 600 or (asked.weight >= 800 and face.heaviest <= 700)):
        return None
    style = "italic " if asked.italic and face.italic else ""
    if is_own:
        return (f"the page asks for {style}{asked.family} {asked.weight}, but the heaviest {style}{asked.family} the page declares is "
                f"{face.heaviest}: ask for {face.heaviest}, or declare the weight its font file has (without one it is 400)")
    option = " --italic" if asked.italic else ""
    return (f"the page asks for {style}{asked.family} {asked.weight}, but the heaviest {style}{asked.family} there is {face.heaviest}: "
            f'ask for {face.heaviest}, or, if Google Fonts has a heavier one, vidgen font fetch "{asked.family}" --weight {asked.weight}{option}')


def family_warning(family: str, project_fonts: Sequence[fonts.ProjectFont], installed: Collection[str]) -> str:
    """The warning for a ``family`` the page has no font face of."""
    name = family.casefold()
    named = next((font for font in project_fonts if font.style_family.casefold() == name), None)
    if named is not None:
        weight = " to ".join(str(w) for w in dict.fromkeys(named.weight))
        return f'the page asks for "{family}", but this project has it as "{named.family}" {weight}: use that family and font-weight'
    if any(entry.family.casefold() == name for entry in fonts.BUNDLED_FAMILIES):
        return (f'the page asks for "{family}", which vidgen gives a page only when the theme names it: '
                f'add it to the theme, for example theme: {{fonts: {{page: "{family}"}}}}')
    if name in {other.casefold() for other in installed}:
        effect = " (it is installed on this computer, so another computer draws another font)"
    else:
        effect = ", so its text is drawn in a fallback font"
    return (f'the page asks for "{family}", which is not in the project\'s {fonts.PROJECT_FONTS_FOLDER}/{effect}: '
            f'vidgen font fetch "{family}" if Google Fonts has it, else ask for a font the project has')


def _theme_font_files(theme: Mapping[str, Any], root: Path) -> list[fonts.ProjectFont]:
    """The font files ``ctx.theme.font_files`` lists, read from the served folder ``root``."""
    found = []
    for file in theme.get("font_files", ()):
        rel = unquote(file["url"]).lstrip("/")
        try:
            found.append(fonts.read_project_font(root / rel, rel))
        except VidgenError:   # changed since the render read it
            continue
    return found


class AskedFonts:
    """Gives each warning once for all the pages that share it: the browsers of a ``split: true`` scene, or a page opened again."""

    def __init__(self) -> None:
        self._told: set[tuple[str, int, bool]] = set()
        self._lock = threading.Lock()

    def _is_new(self, family: str, hundred: int = 0, italic: bool = False) -> bool:
        key = (family.casefold(), hundred, italic)
        with self._lock:
            if key in self._told:
                return False
            self._told.add(key)
            return True

    def warnings(self, reading: Mapping[str, Any], theme: Mapping[str, Any], root: Path, told_families: Collection[str] = ()) -> list[str]:
        """The new warnings for one ``reading`` of the helper. ``told_families``: names another warning is about.
        A weight that changes from frame to frame is told once per hundred."""
        faces = [page_face(*face) for face in reading["faces"]]
        declared = {face.family.casefold() for face in faces}
        given = {name.casefold() for name in declared_families(theme)}
        told = {family_key(name) for name in (*told_families, *theme.get("missing_fonts", ()))}   # `vidgen render` names the theme's itself
        asked = {canvas_font(font) for font in reading["canvas"]} | {element_font(*font) for font in reading["elements"]}
        found = []
        for font in sorted((font for font in asked if font is not None), key=lambda font: (font.family, font.weight, font.italic)):
            if font.family.casefold() in declared:
                warning = weight_warning(font, faces, is_own=font.family.casefold() not in given)
                if warning is not None and self._is_new(font.family, font.weight // 100, font.italic):
                    found.append(warning)
            elif family_key(font.family) not in told and self._is_new(font.family):
                found.append(family_warning(font.family, _theme_font_files(theme, root), fonts.installed_families()))
        return found


__all__ = ["DEFAULT_FAMILIES_SCRIPT", "HELPER_FILE", "PAUSE_SCRIPT", "READ_SCRIPT", "AskedFont", "AskedFonts", "PageFace", "canvas_font", "chosen_face",
           "element_font", "family_key", "family_warning", "first_family", "helper_source", "page_face", "weight_warning"]
