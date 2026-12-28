"""Markdown outlines and plain-text scripts as a list of blocks, for ``vidgen plan``.

A deliberately small Markdown reader (no dependency): ATX and setext headings, paragraphs,
bullet and numbered lists (nested items become an item's ``children``; fenced code in an item
follows the list as its own block), pipe tables, fenced code blocks, ``$$...$$`` display maths,
images on a line of their own, blockquotes (a last line
``— Author, Source`` is the attribution), horizontal rules (ignored), HTML comments and YAML
front matter (skipped). Footnotes and the checkboxes of a task list are left out; reference links
become inline ones. Inline Markdown (emphasis, code spans, links, inline images, HTML tags and
entities) is removed by :func:`plain`, which also collects link targets. A plain-text script (``plain=True``)
is read the same way, with short lines standing alone (no final punctuation) taken as headings.
No manim import.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.entities import html5
from typing import Any

#: Headings that stand alone in a plain-text script have at most this many words.
PLAIN_HEADING_WORDS = 8


@dataclass(frozen=True)
class Heading:
    """A heading of ``level`` 1-6."""

    level: int
    text: str


@dataclass(frozen=True)
class Paragraph:
    """Consecutive lines of prose, stripped, joined by newlines (inline Markdown kept; see
    :func:`plain`, which also joins the lines). ``spoken``: the speaker notes of a slide, narrated
    and never shown as a subtitle, label or diagram."""

    text: str
    spoken: bool = False


@dataclass(frozen=True)
class ListItem:
    """One list item: its text and the texts of its nested items."""

    text: str
    children: tuple[str, ...] = ()


@dataclass(frozen=True)
class ListBlock:
    """A bullet list or (``ordered``) a numbered list."""

    items: tuple[ListItem, ...]
    ordered: bool = False


@dataclass(frozen=True)
class Table:
    """A pipe table: the ``header`` cells and the body ``rows`` (cells as written)."""

    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Code:
    """A fenced code block and its info-string language (``""`` when none)."""

    code: str
    language: str = ""


@dataclass(frozen=True)
class Math:
    """Display maths: one or more formulas (LaTeX without ``$``), in order."""

    formulas: tuple[str, ...]


@dataclass(frozen=True)
class Image:
    """An image on a line of its own: ``![alt](path "title")``."""

    alt: str
    path: str
    title: str = ""


@dataclass(frozen=True)
class Quote:
    """A blockquote: the quoted text and its attribution, if any."""

    text: str
    author: str = ""
    source: str = ""


@dataclass(frozen=True)
class Chart:
    """A chart of a slide deck: the scene type ``kind`` that shows it (``bar_chart``, ``line_chart``
    or ``pie``) and its ``params``, whose texts are plain (no Markdown)."""

    kind: str
    params: dict[str, Any]


Block = Heading | Paragraph | ListBlock | Table | Code | Math | Image | Quote | Chart


@dataclass
class Inline:
    """Plain text of an inline Markdown string and the link targets found in it."""

    text: str
    links: list[str] = field(default_factory=list)


_ATX = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_SETEXT = re.compile(r"^ {0,3}(=+|-+)\s*$")
_RULE = re.compile(r"^ {0,3}([-*_])(\s*\1){2,}\s*$")
_FENCE = re.compile(r"^(\s*)(`{3,}(?!.*`)|~{3,})\s*([^`\s]*)")
_LIST = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_IMAGE = re.compile(r'^\s*!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"([^"]*)")?\s*\)\s*$')
_QUOTE = re.compile(r"^ {0,3}>\s?(.*)$")
_ATTRIBUTION = re.compile(r"^(?:—|–|--|-|~)\s*(.+)$")
_COMMENT_START = "<!--"
_CHECKBOX = re.compile(r"^\[[ xX]\](?:\s+|$)")
_FOOTNOTE = re.compile(r"^ {0,3}\[\^([^\[\]\s]+)\]:")
#: What a link definition may point to; ``[Host]: Hello.`` and ``[Score]: 4/5`` are text.
_ADDRESS = (
    r"(?:[A-Za-z][\w+.-]*://|mailto:|tel:|www\.|\.{0,2}/|\#)[^\s<>]*"
    r"|[^\s<>]+/(?:[^\s<>]*(?:\.[A-Za-z]\w*|[?\#][^\s<>]*))?"
    r"|[\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]+(?:[/?\#:][^\s<>]*)?"
)
_DEFINITION = re.compile(
    rf"""^ {{0,3}}\[(?!\^)([^\[\]]+)\]:\s*<?({_ADDRESS})>?(?:\s+(?:"([^"]*)"|'([^']*)'|\(([^()]*)\)))?\s*$"""
)
#: A code span or the start of a line (both kept), a footnote mark, or a reference link or image
#: (its text may hold an image). A comma between two marks belongs to the second one.
_REFERENCE = re.compile(
    r"(?P<kept>(?P<ticks>`+).+?(?P=ticks)|^[ \t]*(?:[-*+]|\d{1,3}[.)])[ \t]+|^[ \t]+)"
    r"|(?P<gap>(?:(?<=\]),)?(?:(?<![ \t])[ \t]+)?)(?<!\\)(?:\[\^(?P<note>[^\[\]\s]+)\]"
    r"|(?P<image>!?)\[(?P<text>(?:[^\[\]\n]|\n(?![ \t]*\n)|!\[[^\[\]]*\](?:\([^()]*\)|\[[^\[\]]*\])?)+)\](?!\()"
    r"(?P<label>\[[^\[\]]*\])?)",
    re.MULTILINE,
)
#: Stands for a removed mark until the brackets around it, or the dash of ``[1]-[3]``, are removed too.
_REMOVED = "\0"
_REMOVED_MARKS = re.compile(r"[ \t]?\(\0(?:[-–;, ]*\0)*\)|\0(?:[-–]\0)*")


def _is_table_row(line: str) -> bool:
    return "|" in line and line.strip() != "|"


def _cells(line: str) -> tuple[str, ...]:
    """The cells of a pipe-table row (an escaped ``\\|`` stays in its cell)."""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    parts = re.split(r"(?<!\\)\|", body)
    return tuple(p.strip().replace("\\|", "|") for p in parts)


def _starts_block(lines: list[str], i: int) -> bool:
    """Whether ``lines[i]`` starts a block other than a paragraph (ends a paragraph)."""
    line = lines[i]
    if _ATX.match(line) or _FENCE.match(line) or _LIST.match(line) or _QUOTE.match(line) or _IMAGE.match(line):
        return True
    if line.strip().startswith("$$") or line.strip().startswith(_COMMENT_START) or _RULE.match(line):
        return True
    return _is_table_row(line) and i + 1 < len(lines) and bool(_TABLE_SEP.match(lines[i + 1]))


def _math_formulas(body: str) -> tuple[str, ...]:
    """Formulas of a display-maths block: an ``aligned`` / ``align`` environment or ``\\\\`` line
    breaks give one formula per line (alignment marks ``&`` removed)."""
    body = re.sub(r"\\(?:begin|end)\{(?:aligned|align\*?|gathered|split|eqnarray\*?)\}", "", body)
    parts = [p.replace("&", "").strip() for p in re.split(r"\\\\", body)]
    return tuple(" ".join(p.split()) for p in parts if p.strip())


def _indent(line: str) -> int:
    """Columns before the first character of ``line``."""
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def _read_fence(lines: list[str], i: int, base: int | None = None) -> tuple[Code, int]:
    """The fenced code opened at ``lines[i]``; returns it and the index after it. In a list whose
    markers are at column ``base``, a fence left open ends before the first line back at it."""
    fence = _FENCE.match(lines[i])
    assert fence is not None
    body: list[str] = []
    i += 1
    while i < len(lines) and not lines[i].strip().startswith(fence[2]):
        if base is not None and lines[i].strip() and _indent(lines[i]) <= base:
            i -= 1  # no closing line to step over
            break
        body.append(lines[i])
        i += 1
    indent = len(fence[1])
    code = "\n".join(b[indent:] if b[:indent].isspace() else b for b in body).strip("\n")
    return Code(code, fence[3].lower()), i + 1


def _read_maths(lines: list[str], i: int) -> tuple[str, int]:
    """The text of the ``$$`` block opened at ``lines[i]``; returns it and the index after it."""
    body = lines[i].strip()[2:]
    i += 1
    if body.endswith("$$"):
        return body[:-2], i
    parts = [body]
    while i < len(lines) and not lines[i].rstrip().endswith("$$"):
        parts.append(lines[i])
        i += 1
    if i < len(lines):
        parts.append(lines[i].rstrip()[:-2])
        i += 1
    return "\n".join(parts), i


def _comment_end(lines: list[str], i: int) -> int:
    """The index after the HTML comment opened at ``lines[i]``."""
    while i < len(lines) and "-->" not in lines[i]:
        i += 1
    return i + 1


def _read_list(lines: list[str], i: int, plain: bool = False) -> tuple[list[Block], int]:
    """The list starting at ``lines[i]``, then the fenced code inside its items (not in a
    ``plain`` script); returns these blocks and the index after them."""
    first = _LIST.match(lines[i])
    assert first is not None
    base = len(first[1].expandtabs(4))
    ordered = first[2][0].isdigit()
    items: list[tuple[list[str], list[str]]] = []
    listings: list[Code] = []

    def item_text(written: str) -> str:
        return written.strip() if plain else _CHECKBOX.sub("", written.strip())

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j >= len(lines):
                break
            nxt = _LIST.match(lines[j])
            if _indent(lines[j]) <= base and (nxt is None or nxt[2][0].isdigit() != ordered):
                break  # the list ends: a paragraph, or a list of the other kind
            i = j
            continue
        if items and not plain and _FENCE.match(line) and _indent(line) > base:
            code, i = _read_fence(lines, i, base)
            listings.append(code)
            continue
        match = _LIST.match(line)
        indent = len(line) - len(line.lstrip()) if match is None else len(match[1].expandtabs(4))
        if match is not None and indent <= base:
            if match[2][0].isdigit() != ordered:
                break
            items.append(([item_text(match[3])], []))
        elif match is not None and items:
            items[-1][1].append(item_text(match[3]))
        elif items and indent > base:
            target = items[-1][1] if items[-1][1] else items[-1][0]
            target[-1] = f"{target[-1]} {line.strip()}"
        elif items and not _starts_block(lines, i):
            items[-1][0][-1] = f"{items[-1][0][-1]} {line.strip()}"  # lazy continuation line
        else:
            break
        if match is not None and not plain and _FENCE.match(match[3]):  # "- ```bash": the item opens with code
            texts = items[-1][1] or items[-1][0]
            texts[-1] = ""
            opened = [" " * (len(line) - len(match[3])) + match[3], *lines[i + 1 :]]
            code, used = _read_fence(opened, 0, base)
            listings.append(code)
            i += used
            continue
        i += 1
    read = [ListItem(" ".join(text).strip(), tuple(c.strip() for c in children if c)) for text, children in items]
    read = [item for item in read if item.text or item.children]
    return [*([ListBlock(tuple(read), ordered)] if read else []), *(c for c in listings if c.code)], i


def _read_quote(lines: list[str], i: int) -> tuple[Quote, int]:
    """The blockquote starting at ``lines[i]``; returns it and the index after it."""
    parts: list[str] = []
    while i < len(lines):
        match = _QUOTE.match(lines[i])
        if match is None:
            break
        parts.append(match[1].strip())
        i += 1
    author = source = ""
    while parts and not parts[-1]:
        parts.pop()
    if parts:
        attribution = _ATTRIBUTION.match(parts[-1])
        if attribution is not None and len(parts) > 1:
            parts.pop()
            who = attribution[1].strip()
            author, _, source = (s.strip() for s in who.partition(","))
    text = " ".join(p for p in parts if p)
    return Quote(text, author, source), i


def _verbatim_end(lines: list[str], i: int) -> int:
    """The index after the fenced code, comment or display maths opened at ``lines[i]``; ``i`` when
    there is none."""
    item = _LIST.match(lines[i])
    if _FENCE.match(lines[i]):
        return _read_fence(lines, i)[1]
    if item is not None and _FENCE.match(item[3]):  # "- ```bash"
        return i + _read_fence([item[3], *lines[i + 1 :]], 0, _indent(lines[i]))[1]
    if lines[i].strip().startswith(_COMMENT_START):
        return _comment_end(lines, i)
    return _read_maths(lines, i)[1] if lines[i].strip().startswith("$$") else i


def _in_footnote(lines: list[str], i: int) -> bool:
    """Whether ``lines[i]``, after a footnote's lines, belongs to it too."""
    if _indent(lines[i]) >= 4 or not lines[i].strip():
        return True
    return bool(lines[i - 1].strip()) and not (
        _starts_block(lines, i) or _FOOTNOTE.match(lines[i]) or _DEFINITION.match(lines[i])
    )


def _references(lines: list[str]) -> list[str]:
    """``lines`` without footnotes and link definitions, reference links and images written inline;
    code, comments and maths stay as they are."""
    notes: set[str] = set()
    targets: dict[str, str] = {}
    parts: list[tuple[bool, list[str]]] = []  # (verbatim, lines)
    i = 0
    while i < len(lines):
        end = _verbatim_end(lines, i)
        if end > i:
            parts.append((True, lines[i:end]))
            i = end
            continue
        line = lines[i]
        i += 1
        if (note := _FOOTNOTE.match(line)) is not None:
            notes.add(note[1])
            while i < len(lines) and _in_footnote(lines, i):
                i += 1
            line = ""
        elif (link := _DEFINITION.match(line)) is not None:
            address = link[2].replace("(", "%28").replace(")", "%29")
            title = (link[3] or link[4] or link[5] or "").translate(str.maketrans("()\"", "[]'"))
            targets.setdefault(_link_label(link[1]), f'{address} "{title}"' if title else address)
            line = ""
        if not parts or parts[-1][0]:
            parts.append((False, []))
        parts[-1][1].append(line)

    def inline(match: re.Match[str]) -> str:
        if match["kept"]:
            return match[0]
        if match["note"]:
            return _REMOVED if match["note"] in notes or match["note"].isdecimal() else match[0]
        label = (match["label"] or "")[1:-1]
        target = targets.get(_link_label(label or match["text"]))
        if match["text"].isdecimal() and not match["image"] and match["text"] in targets:
            return _REMOVED  # a citation: "[1]", "[1][2]"
        text = _REFERENCE.sub(inline, match["text"]) if "![" in match["text"] else match["text"]
        closing = match["label"] or "" if target is None else f"({target})"
        return f"{match['gap']}{match['image']}[{text}]{closing}"

    read: list[str] = []
    for verbatim, part in parts:
        if not verbatim:
            part = _REMOVED_MARKS.sub("", _REFERENCE.sub(inline, "\n".join(part))).split("\n")
        read.extend(part)
    return read


def _link_label(written: str) -> str:
    """The label of a link as definitions and references are compared."""
    return " ".join(written.casefold().split())


def parse_outline(text: str, plain: bool = False) -> list[Block]:
    """The blocks of a Markdown outline (or, with ``plain``, a plain-text script) in order."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[Block] = []
    i = 0
    if lines and lines[0].strip() == "---" and not plain:  # YAML front matter
        end = next((j for j in range(1, len(lines)) if lines[j].strip() in ("---", "...")), None)
        if end is not None:
            i = end + 1
    if not plain:
        lines, i = _references(lines[i:]), 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith(_COMMENT_START):
            i = _comment_end(lines, i)
            continue
        if _FENCE.match(line) and not plain:
            code, i = _read_fence(lines, i)
            blocks.append(code)
            continue
        if stripped.startswith("$$") and not plain:
            body_text, i = _read_maths(lines, i)
            formulas = _math_formulas(body_text)
            if formulas:
                blocks.append(Math(formulas))
            continue
        atx = _ATX.match(line)
        if atx is not None and not plain:
            blocks.append(Heading(len(atx[1]), atx[2].strip()))
            i += 1
            continue
        if _RULE.match(line):
            i += 1
            continue
        if _is_table_row(line) and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]) and not plain:
            header = _cells(line)
            rows: list[tuple[str, ...]] = []
            i += 2
            while i < len(lines) and _is_table_row(lines[i]) and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            blocks.append(Table(header, tuple(rows)))
            continue
        image = _IMAGE.match(line)
        if image is not None:
            blocks.append(Image(image[1].strip(), image[2].strip(), (image[3] or "").strip()))
            i += 1
            continue
        if _QUOTE.match(line):
            quote, i = _read_quote(lines, i)
            if quote.text:
                blocks.append(quote)
            continue
        if _LIST.match(line):
            found, i = _read_list(lines, i, plain)
            blocks.extend(found)
            continue
        parts = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not _starts_block(lines, i):
            if not plain and _SETEXT.match(lines[i]) and len(parts) == 1:
                break
            parts.append(lines[i].strip())
            i += 1
        if not plain and i < len(lines) and len(parts) == 1 and _SETEXT.match(lines[i]):
            blocks.append(Heading(1 if lines[i].strip()[0] == "=" else 2, parts[0]))
            i += 1
            continue
        paragraph = "\n".join(parts)
        if plain and _plain_heading(parts, lines, i):
            level = 1 if not blocks else 2
            blocks.append(Heading(level, paragraph))
        else:
            blocks.append(Paragraph(paragraph))
    return blocks


def _plain_heading(parts: list[str], lines: list[str], after: int) -> bool:
    """In a plain-text script: a single short line without final punctuation, followed by a blank
    line (or the end), stands for a heading."""
    if len(parts) != 1:
        return False
    words = parts[0].split()
    ends_blank = after >= len(lines) or not lines[after].strip()
    return 0 < len(words) <= PLAIN_HEADING_WORDS and not re.search(r"[.!?,;:…]$", parts[0]) and ends_blank


_INLINE_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_AUTOLINK = re.compile(r"<((?:https?://|mailto:)[^>\s]+)>")
_URL = re.compile(r"\bhttps?://[^\s)>\]]+")
#: A bare web address without a scheme ("batteryuniversity.com", "www.example.org/docs").
_DOMAIN = re.compile(
    r"(?<![\w@./-])(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|dev|ai|edu|gov|app|co)\b(?:/[^\s)>\]]*)?",
    re.IGNORECASE,
)
_CODE_SPAN = re.compile(r"(`+)(.+?)\1")
#: An HTML entity; ``&copy`` without its semicolon is text.
ENTITY = r"&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]*);"
_CODE_OR_ENTITY = re.compile(rf"(?P<ticks>`+).+?(?P=ticks)|(?P<entity>{ENTITY})")
_HTML_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_EMPHASIS = (
    re.compile(r"\*\*(.+?)\*\*"),
    re.compile(r"__(.+?)__"),
    re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])"),
    re.compile(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])"),
    re.compile(r"~~(.+?)~~"),
)


def entity_text(entity: str) -> str | None:
    """What an :data:`ENTITY` stands for; ``None`` when HTML has no entity of that name."""
    return html.unescape(entity) if entity[1] == "#" else html5.get(entity[1:])


def _decode_entities(text: str) -> str:
    """``text`` with its HTML entities, but not those in code spans, as characters."""

    def decode(match: re.Match[str]) -> str:
        decoded = entity_text(match["entity"]) if match["entity"] else None
        return match[0] if decoded is None else decoded

    return _CODE_OR_ENTITY.sub(decode, text)


def _link_targets(text: str) -> list[str]:
    """The targets of the links and autolinks in ``text``, then its bare web addresses (those
    inside code spans too)."""
    links: list[str] = []

    def collect(match: re.Match[str], target: int) -> str:
        links.append(match[target])
        return match[1]

    out = _CODE_SPAN.sub(lambda m: m[2].strip(), _decode_entities(text))
    out = _INLINE_IMAGE.sub(r"\1", out)
    out = _LINK.sub(lambda m: collect(m, 2), out)
    out = _AUTOLINK.sub(lambda m: collect(m, 1), out)
    bare = [u.rstrip(".,;:!?") for u in _URL.findall(out)]
    bare += [d.rstrip(".,;:!?") for d in _DOMAIN.findall(_URL.sub(" ", out))]
    links.extend(u for u in bare if u not in links)
    return links


def plain(text: str) -> Inline:
    """``text`` without inline Markdown: link texts kept (targets collected in ``links``), emphasis
    unwrapped, inline images replaced by their alt text, HTML tags removed, HTML entities
    decoded, whitespace collapsed.
    The content of a code span stays as written (`` `<video>` `` -> ``<video>``), so call this once:
    a second call would read that content as Markdown. Bare URLs stay in the text and are collected
    too."""
    unused = (c for c in map(chr, range(0xF0000, 0xFFFFE)) if c not in text)  # private-use characters
    code: dict[str, str] = {}

    def hide(match: re.Match[str]) -> str:
        placeholder = next(unused)
        code[placeholder] = match[2].strip()
        return placeholder

    out = _CODE_SPAN.sub(hide, text)
    for pattern in (_INLINE_IMAGE, _LINK, _AUTOLINK):
        out = pattern.sub(r"\1", out)
    out = _HTML_TAG.sub("", out)
    for pattern in _EMPHASIS:
        out = pattern.sub(r"\1", out)
    out = out.replace("\\*", "*").replace("\\_", "_").replace("\\#", "#")
    out = _decode_entities(out)
    out = out.translate(str.maketrans(code))
    return Inline(" ".join(out.split()), _link_targets(text))
