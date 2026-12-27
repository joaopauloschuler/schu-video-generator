"""PowerPoint decks as a list of outline blocks, for ``vidgen plan``.

:func:`read_deck` reads a ``.pptx`` with the standard library only (a zip of XML files): the
visible slides in their order become the blocks of :mod:`vidgen.outline`, the speaker notes spoken
paragraphs, the pictures files in a folder of the caller, the charts the values the deck keeps for
them (:mod:`vidgen.pptx_charts`). What it cannot turn into a block (SmartArt, an equation, a video,
a chart no scene can show, ...) becomes a TODO that names the slide. A deck comes from anywhere, so
everything read is limited and nothing inside it is used as a path or fetched.
No manim import until a picture or a chart is read.
"""

from __future__ import annotations

import posixpath
import re
import struct
import textwrap
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from vidgen.errors import VidgenError
from vidgen.outline import Block, Chart, Heading, Image, ListBlock, ListItem, Paragraph, Table

#: Files :func:`read_deck` is for; the binary ones only get an error that says what to do.
OLD_SUFFIXES = (".ppt", ".pps", ".pot")
DECK_SUFFIXES = (".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm", *OLD_SUFFIXES)

#: Limits of what is read, in bytes after decompression.
MAX_ENTRIES = 20_000
MAX_XML_BYTES = 20_000_000
MAX_PICTURE_BYTES = 100_000_000
MAX_TOTAL_BYTES = 500_000_000
#: Groups (and compatibility alternatives) inside each other.
MAX_NESTING = 32
#: Slides, and characters of text on one slide (notes included) and in all: planning more takes minutes.
MAX_SLIDES = 2_000
MAX_SLIDE_TEXT = 100_000
MAX_TEXT = 5_000_000
#: A picture on at least this many slides, and on more than half of them, is a logo or a decoration.
LOGO_SLIDES = 4
#: Longest slide title quoted in a TODO, in characters.
QUOTED_TITLE = 60
#: The heading of a column of text (a label of the planner) has at most this many words.
LABEL_WORDS = 4

_OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")  # an old .ppt, or an encrypted .pptx
_ZIP_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError, OverflowError, struct.error, OSError)
_MARKDOWN = str.maketrans({c: f"&#{ord(c)};" for c in "&<>`*_~[]!#|\\$()"})
#: Control characters, also as PowerPoint writes them in text (``_x000B_`` is a line break).
_CONTROL = re.compile(r"_x00[01][0-9A-Fa-f]_|[\x00-\x1f\x7f-\x9f]")
_LEVELS = frozenset("012345678")
_NOT_CONTENT = frozenset({"sldNum", "dt", "ftr", "hdr", "sldImg"})
_SOUND = frozenset({"audioFile", "audioCd", "wavAudioFile"})
_MEDIA = _SOUND | {"videoFile", "quickTimeFile", "media"}
_AS_PICTURE = "save it as a PNG in PowerPoint (right-click, Save as Picture) and show it in an `image` scene"
_AS_LOGO = "to show it, save it as a PNG in PowerPoint and use it in a `watermark` overlay or an `image` scene"
#: Last part of a graphic frame's type -> what it is and what to do instead.
_GRAPHICS = {
    "chart": ("chart", "add a `bar_chart`, `line_chart` or `pie` scene with its numbers"),
    "chartex": ("chart", "add a `bar_chart`, `line_chart` or `pie` scene with its numbers"),
    "diagram": ("SmartArt graphic", "draw it again as a `process`, `diagram` or `timeline` scene"),
    "ole": ("embedded object", _AS_PICTURE),
}


@dataclass
class Deck:
    """What :func:`read_deck` found: the ``blocks`` of the visible slides and ``notes`` (TODOs
    about what was not imported)."""

    blocks: list[Block] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Relationship:
    """A link of a part: the last word of its type and the zip entry it names (``None``: a file or
    address outside the deck)."""

    kind: str
    part: str | None


@dataclass(frozen=True)
class _Line:
    """One paragraph of a shape as plain text, with its list level (from 0)."""

    text: str
    level: int = 0
    numbered: bool = False


@dataclass
class _Text:
    """The paragraphs of one shape, or of several shapes with one paragraph each."""

    lines: list[_Line]
    placeholder: str = ""


def read_deck(path: Path, folder: Path) -> Deck:
    """The visible slides of the PowerPoint deck ``path`` as blocks; its pictures are written into
    ``folder``, and an ``Image`` holds the name of its file there."""
    try:
        if path.suffix.lower() in OLD_SUFFIXES:
            raise VidgenError(f"{path.suffix} is the old PowerPoint format: save it as .pptx in PowerPoint")
        try:
            with path.open("rb") as file:
                signature = file.read(len(_OLE_SIGNATURE))
        except OSError as exc:
            raise VidgenError(f"cannot read it: {exc}") from None
        if signature == _OLE_SIGNATURE:
            raise VidgenError("password-protected or an old .ppt: save an unprotected .pptx")
        try:
            archive = zipfile.ZipFile(path)
        except _ZIP_ERRORS:
            raise VidgenError("not a PowerPoint file, or a damaged one: open it in PowerPoint and save it again as .pptx") from None
        with archive:
            return _read_slides(_Package(archive), folder)
    except VidgenError as exc:
        raise VidgenError(f"{path}: {exc}") from None


def _read_slides(package: _Package, folder: Path) -> Deck:
    main = next((r.part for r in package.relationships("").values() if r.kind == "officeDocument"), None)
    if main is None:
        raise VidgenError("not a PowerPoint deck (it names no presentation)")
    presentation = package.xml(main)
    if _tag(presentation) != "presentation":
        raise VidgenError("not a PowerPoint deck (another kind of Office file?)")
    targets = package.relationships(main)
    extracted: dict[str, str] = {}
    slides: list[_Slide] = []
    text_length = 0
    for number, entry in enumerate(_children(_child(presentation, "sldIdLst")), start=1):
        target = targets.get(_relation_id(entry, "id"))
        if target is None or target.part is None:
            raise VidgenError(f"slide {number} is missing in the file: open it in PowerPoint and save it again")
        root = package.xml(target.part)
        if root.get("show") in ("0", "false"):
            continue
        slide = _Slide(package, target.part, number, folder, extracted)
        slide.read(root)
        slides.append(slide)
        text_length += slide.text_length
        if len(slides) > MAX_SLIDES or text_length > MAX_TEXT:
            raise VidgenError(f"it has over {MAX_SLIDES} slides or {MAX_TEXT} characters of text: split the deck")
    if not slides:
        raise VidgenError("the deck has no visible slides")
    deck = Deck()
    shown_on = Counter(name for slide in slides for name in slide.pictures())
    for name, count in shown_on.items():
        if count >= LOGO_SLIDES and count > len(slides) / 2:
            first = next(slide.number for slide in slides if name in slide.pictures())
            deck.notes.append(f"the picture on slide {first} and {count - 1} others looks like a logo and got no scene; {_AS_LOGO}")
            for slide in slides:
                slide.leave_out(name)
    for slide in slides:
        deck.blocks.extend(slide.blocks(opens=slide is slides[0]))
        deck.notes.extend(slide.todos(opens=slide is slides[0]))
    return deck


class _Package:
    """The parts (zip entries) of a deck, read within the limits. A part is only ever looked up in
    the zip's own list."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES:
            raise VidgenError(f"it holds {len(entries)} files; schu-video-generator reads decks of up to {MAX_ENTRIES}")
        self._archive = archive
        self._entries = {entry.filename.casefold(): entry for entry in entries}
        self._bytes_read = 0
        self._charts: dict[str, Chart | None] = {}

    def has(self, part: str) -> bool:
        """Whether the deck holds ``part``."""
        return part.casefold() in self._entries

    def read(self, part: str, limit: int) -> bytes:
        """The content of ``part``, refused when it is longer than ``limit``: the bytes are
        counted, because the size a zip declares can be false."""
        entry = self._entries.get(part.casefold())
        if entry is None:
            raise VidgenError(f"{part} is missing in the file: open it in PowerPoint and save it again")
        if entry.flag_bits & 1:
            raise VidgenError("password-protected: save an unprotected .pptx")
        left = MAX_TOTAL_BYTES - self._bytes_read
        try:
            if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise NotImplementedError("unknown compression")
            with self._archive.open(entry) as stream:
                data = stream.read(min(limit, left) + 1)
        except _ZIP_ERRORS:
            raise VidgenError(f"{part} is damaged: open the deck in PowerPoint and save it again") from None
        if len(data) > limit:
            raise VidgenError(f"{part} is larger than {limit // 1_000_000} MB")
        if len(data) > left:
            raise VidgenError(f"its content is larger than {MAX_TOTAL_BYTES // 1_000_000} MB")
        self._bytes_read += len(data)
        return data

    def xml(self, part: str) -> ET.Element:
        """The root element of the XML ``part``."""
        data = self.read(part, MAX_XML_BYTES)
        try:
            text = data.decode(_encoding(data))
            if "<!DOCTYPE" in text or "<!ENTITY" in text:
                raise VidgenError(f"{part} declares XML entities, which schu-video-generator does not load")
            return ET.fromstring(text)
        except (UnicodeDecodeError, ET.ParseError):
            raise VidgenError(f"{part} is not valid XML: open the deck in PowerPoint and save it again") from None

    def chart(self, part: str) -> Chart | None:
        """The chart of ``part``, read once; ``None`` when the part is missing or damaged, or no
        scene can show it."""
        from vidgen.pptx_charts import read_chart  # imports manim

        if part not in self._charts:
            self._charts[part] = None
            try:
                self._charts[part] = read_chart(self.xml(part))
            except VidgenError:
                pass  # the caller's TODO names the chart
        return self._charts[part]

    def relationships(self, part: str) -> dict[str, _Relationship]:
        """The links of ``part`` by id (``""``: those of the whole deck)."""
        folder, name = posixpath.split(part)
        listing = posixpath.join(folder, "_rels", f"{name}.rels")
        if not self.has(listing):
            return {}
        found = {}
        for link in self.xml(listing):
            target: str | None = None
            if link.get("TargetMode") != "External":
                target = posixpath.normpath(posixpath.join("/", folder, link.get("Target", ""))).lstrip("/")
            found[link.get("Id", "")] = _Relationship(link.get("Type", "").rpartition("/")[2], target)
        return found


class _Slide:
    """One slide while it is read: its title, texts, tables, charts and pictures in order, its speaker
    notes, and a count of what was skipped, by ``(what, advice)``."""

    def __init__(self, package: _Package, part: str, number: int, folder: Path, extracted: dict[str, str]) -> None:
        self._package = package
        self._links = package.relationships(part)
        self.number = number
        self._folder = folder
        #: Characters of text, notes included.
        self.text_length = 0
        #: Media part -> file in ``folder``, shared by all slides.
        self._extracted = extracted
        self._pictures = 0
        self._title = ""
        self._content: list[_Text | Table | Image | Chart] = []
        self._spoken: list[str] = []
        self._skipped: Counter[tuple[str, str]] = Counter()

    def read(self, root: ET.Element) -> None:
        """Read the slide's shapes and its notes page."""
        for shape in _shapes(root):
            kind = _tag(shape)
            if kind == "sp":
                fill = _child(shape, "spPr", "blipFill", "blip")
                if fill is not None:
                    self._read_picture(shape, fill)
                self._read_text(shape)
            elif kind == "pic":
                self._read_picture(shape, _child(shape, "blipFill", "blip"))
            elif kind == "graphicFrame":
                self._read_graphic(shape)
            elif kind == "contentPart":
                self._skipped["ink drawing", _AS_PICTURE] += 1
        for link in self._links.values():
            if link.kind == "notesSlide" and link.part is not None:
                for shape in _shapes(self._package.xml(link.part)):
                    if _tag(shape) == "sp" and _placeholder(shape) not in _NOT_CONTENT:
                        self._spoken.extend(line.text for line in self._lines(shape))

    def pictures(self) -> dict[str, None]:
        """The files of the slide's pictures, each once and in order."""
        return dict.fromkeys(item.path for item in self._content if isinstance(item, Image))

    def leave_out(self, picture: str) -> None:
        """Drop the picture with this file."""
        self._content = [item for item in self._content if not (isinstance(item, Image) and item.path == picture)]

    def blocks(self, opens: bool) -> list[Block]:
        """The slide as a heading and its blocks, the notes first; nothing for a slide that has
        only a title, unless it ``opens`` the video."""
        blocks: list[Block] = [Paragraph(_escaped(text), spoken=True) for text in self._spoken]
        content = self._content
        if opens:
            subtitles = [c for c in content if isinstance(c, _Text) and c.placeholder == "subTitle"]
            content = [c for c in content if c not in subtitles]
            blocks.extend(Paragraph(_escaped(_joined(s.lines))) for s in subtitles)
        content = _merged(content)
        lone = not self._spoken and sum(len(c.lines) for c in content if isinstance(c, _Text)) == 1
        column_headings = [item for item, following in zip(content, content[1:]) if _is_column_heading(item, following)]
        for item in content:
            if not isinstance(item, _Text):
                blocks.append(item)
            elif len(column_headings) > 1 and item in column_headings:  # one alone is a line under the title
                blocks.append(Paragraph(f"{_escaped(item.lines[0].text.rstrip(' :'))}:"))
            elif lone and not item.lines[0].text.endswith(":"):  # a text with ":" would label what follows
                blocks.append(Paragraph(_escaped(item.lines[0].text)))
            else:
                blocks.append(_list(item.lines))
        if opens and self._title:
            return [Heading(1, _escaped(self._title)), *blocks]
        return [Heading(2, _escaped(self._title)), *blocks] if blocks else []

    def todos(self, opens: bool) -> list[str]:
        """What a person must add by hand, one text per kind of thing."""
        quoted = f" '{textwrap.shorten(self._title, QUOTED_TITLE, placeholder='...')}'" if self._title else ""
        without_scene = not self.blocks(opens)
        if without_scene and self._title and not self._skipped:
            return [f"slide {self.number}{quoted}: it has only a title and got no scene; add what to show and say, or leave it out"]
        todos = []
        for (what, advice), count in self._skipped.items():
            missing = f"the {what} was" if count == 1 else f"{count} {what}s were"
            todos.append(f"slide {self.number}{quoted}: {missing} not imported{', and the slide has no scene' if without_scene else ''}; {advice}")
        return todos

    def _read_text(self, shape: ET.Element) -> None:
        placeholder = _placeholder(shape)
        if placeholder in _NOT_CONTENT:
            return
        lines = self._lines(shape)
        if placeholder in ("title", "ctrTitle"):
            self._title = " ".join([self._title, *(line.text for line in lines)]).strip()
        elif lines:
            self._content.append(_Text(lines, placeholder))

    def _lines(self, shape: ET.Element) -> list[_Line]:
        """The paragraphs with text of a shape or table cell."""
        lines = []
        for paragraph in _children(_child(shape, "txBody")):
            if _tag(paragraph) != "p":
                continue
            text = _CONTROL.sub(" ", self._text(paragraph))
            if text.strip():
                style = _child(paragraph, "pPr")
                level = style.get("lvl", "") if style is not None else ""
                lines.append(_Line(" ".join(text.split()), int(level) if level in _LEVELS else 0, _child(style, "buAutoNum") is not None))
            self.text_length += len(text)
        if self.text_length > MAX_SLIDE_TEXT:
            raise VidgenError(f"slide {self.number} has over {MAX_SLIDE_TEXT} characters of text: split it")
        return lines

    def _text(self, paragraph: ET.Element) -> str:
        parts = []
        for piece in _children(paragraph):
            kind = _tag(piece)
            if kind == "r" or kind == "fld" and piece.get("type") != "slidenum":
                parts.extend(t.text or "" for t in piece if _tag(t) == "t")
            elif kind == "br":
                parts.append(" ")
            elif kind == "m":
                self._skipped["equation", "write it in LaTeX in an `equation` scene"] += 1
        return "".join(parts)

    def _read_graphic(self, frame: ET.Element) -> None:
        kind = _graphic_kind(frame)
        chart = self._chart(frame) if kind == "chart" else None
        if chart is not None:
            self._content.append(chart)
            return
        if kind != "table":
            self._skipped[_GRAPHICS.get(kind, ("object", _AS_PICTURE))] += 1
            return
        table = _child(frame, "graphic", "graphicData", "tbl")
        rows = [
            tuple(_escaped(" ".join(line.text for line in self._lines(cell))) for cell in _children(row) if _tag(cell) == "tc")
            for row in _children(table) if _tag(row) == "tr"
        ]
        rows = [row for row in rows if any(row)]
        if not rows:
            return
        style = _child(table, "tblPr")
        if len(rows) > 1 and style is not None and style.get("firstRow") in ("1", "true"):
            self._content.append(Table(rows[0], tuple(rows[1:])))
        else:
            self._content.append(Table(("",) * max(map(len, rows)), tuple(rows)))

    def _chart(self, frame: ET.Element) -> Chart | None:
        """The chart ``frame`` shows; ``None`` when it cannot be read (or holds too much text)."""
        link = self._links.get(_relation_id(_child(frame, "graphic", "graphicData", "chart"), "id"))
        chart = self._package.chart(link.part) if link is not None and link.part is not None else None
        return chart if chart is not None and len(str(chart.params)) <= MAX_SLIDE_TEXT else None

    def _read_picture(self, picture: ET.Element, blip: ET.Element | None) -> None:
        """Read a picture, or a shape filled with one; ``blip`` names its file."""
        from vidgen.scenes.image import IMAGE_SUFFIXES  # imports manim

        own = _own_properties(picture)
        media = {_tag(e) for e in own.iter()} & _MEDIA if own is not None else set()
        if media:
            sound = media & _SOUND
            advice = "use it as `music:` or a sound effect of a beat" if sound else "put its file in assets/ and show it in a `video_clip` scene"
            self._skipped["sound" if sound else "video", advice] += 1
            return
        embedded = self._links.get(_relation_id(blip, "embed"))
        if embedded is None and _relation_id(blip, "link") or embedded is not None and embedded.part is None:
            self._skipped["linked picture", "it is not stored in the deck: put its file in assets/ and show it in an `image` scene"] += 1
            return
        part = embedded.part if embedded is not None else None
        if part is None or not self._package.has(part):
            self._skipped["picture", "its file is missing in the deck: put it in assets/ and show it in an `image` scene"] += 1
            return
        suffix = PurePosixPath(part).suffix.lower()
        if suffix not in IMAGE_SUFFIXES:
            kind = suffix[1:].upper() if suffix[1:].isalnum() else ""  # a name in the zip can hold anything
            self._skipped[f"{kind} picture".strip(), _AS_PICTURE] += 1
            return
        if part not in self._extracted:
            self._pictures += 1
            name = f"slide_{self.number}_picture_{self._pictures}{suffix}"
            (self._folder / name).write_bytes(self._package.read(part, MAX_PICTURE_BYTES))
            self._extracted[part] = name
        self._content.append(Image(_escaped(_alt_text(picture, IMAGE_SUFFIXES)), self._extracted[part]))


def _tag(element: ET.Element) -> str:
    """The element's name without its namespace (strict files use other namespaces)."""
    return element.tag.rpartition("}")[2]


def _child(element: ET.Element | None, *names: str) -> ET.Element | None:
    """The first child called ``names[0]``, its first child called ``names[1]``, ..."""
    for name in names:
        element = next((e for e in element if _tag(e) == name), None) if element is not None else None
    return element


def _relation_id(element: ET.Element | None, name: str) -> str:
    """The attribute ``r:<name>`` (a slide entry also has an ``id`` without a namespace)."""
    return next((v for k, v in element.items() if k.endswith(f"}}{name}")), "") if element is not None else ""


def _children(element: ET.Element | None, depth: int = 0) -> Iterator[ET.Element]:
    """The children of ``element``, one branch of each ``mc:AlternateContent`` in its place."""
    _check_nesting(depth)
    for child in element if element is not None else ():
        if _tag(child) == "AlternateContent":
            yield from _children(_branch(child), depth + 1)
        else:
            yield child


def _branch(alternatives: ET.Element) -> ET.Element | None:
    """The first alternative this module can read, else the fallback (the picture of a 3D model or
    of an ink drawing)."""
    choices = [e for e in alternatives if _tag(e) == "Choice"]
    for choice in choices:
        kinds = [_graphic_kind(e) if _tag(e) == "graphicFrame" else _tag(e) for e in choice]
        if "contentPart" not in kinds and "" not in kinds:
            return choice
    fallback = _child(alternatives, "Fallback")
    return fallback if fallback is not None and len(fallback) else next(iter(choices), None)


def _graphic_kind(frame: ET.Element) -> str:
    """``table``, a key of :data:`_GRAPHICS`, or ``""``."""
    data = _child(frame, "graphic", "graphicData")
    kind = data.get("uri", "").rpartition("/")[2] if data is not None else ""
    return kind if kind == "table" or kind in _GRAPHICS else ""


def _shapes(root: ET.Element) -> Iterator[ET.Element]:
    """The visible shapes of a slide or notes page in their order, those of groups too."""

    def walk(tree: ET.Element | None, depth: int) -> Iterator[ET.Element]:
        _check_nesting(depth)
        for shape in _children(tree):
            own = _own_properties(shape, "cNvPr")
            if own is not None and own.get("hidden") in ("1", "true"):
                continue
            if _tag(shape) == "grpSp":
                yield from walk(shape, depth + 1)
            else:
                yield shape

    yield from walk(_child(root, "cSld", "spTree"), 0)


def _check_nesting(depth: int) -> None:
    if depth > MAX_NESTING:
        raise VidgenError(f"a slide has over {MAX_NESTING} groups inside each other: ungroup them in PowerPoint")


def _own_properties(shape: ET.Element, name: str = "nvPr") -> ET.Element | None:
    """The part ``name`` of a shape's non-visual properties (``p:nvSpPr``, ``p:nvPicPr``, ...)."""
    return _child(next((e for e in shape if _tag(e).startswith("nv")), None), name)


def _placeholder(shape: ET.Element) -> str:
    """The type of the placeholder ``shape`` is (``obj`` when none is written); ``""`` for others."""
    placeholder = _child(_own_properties(shape), "ph")
    return placeholder.get("type", "obj") if placeholder is not None else ""


def _alt_text(picture: ET.Element, suffixes: set[str]) -> str:
    """The picture's description: its first line (PowerPoint adds "generated by AI" lines below),
    nothing when that is a file name."""
    own = _own_properties(picture, "cNvPr")
    first = next(iter((own.get("descr", "") if own is not None else "").strip().splitlines()), "")
    return "" if first.lower().endswith(tuple(suffixes)) else " ".join(_CONTROL.sub(" ", first).split())


def _merged(content: Sequence[_Text | Table | Image | Chart]) -> list[_Text | Table | Image | Chart]:
    """``content`` with neighbouring shapes of one paragraph each (labelled boxes) as one text."""
    merged: list[_Text | Table | Image | Chart] = []
    boxes: _Text | None = None
    for item in content:
        if not isinstance(item, _Text) or len(item.lines) > 1:
            merged.append(item)
            boxes = None
        elif boxes is None:
            boxes = _Text(list(item.lines), item.placeholder)
            merged.append(boxes)
        else:
            boxes.lines.extend(item.lines)
    return merged


def _is_column_heading(item: _Text | Table | Image | Chart, following: _Text | Table | Image | Chart) -> bool:
    """Whether ``item`` can be the heading of a column: one short line before a list."""
    return isinstance(item, _Text) and len(item.lines) == 1 and len(item.lines[0].text.split()) <= LABEL_WORDS and isinstance(following, _Text)


def _list(lines: Sequence[_Line]) -> ListBlock:
    """``lines`` as a list: those of the highest level are the items, deeper ones their children."""
    top = min(line.level for line in lines)
    items: list[tuple[_Line, list[str]]] = []
    for line in lines:
        if line.level == top or not items:
            items.append((line, []))
        else:
            items[-1][1].append(_escaped(line.text))
    return ListBlock(tuple(ListItem(_escaped(line.text), tuple(children)) for line, children in items), all(line.numbered for line, _ in items))


def _joined(lines: Sequence[_Line]) -> str:
    """The lines of a subtitle (what, who, when) as one phrase."""
    return re.sub(r"(?<=[^\s.,;:!?–—-])\n", ", ", "\n".join(line.text for line in lines)).replace("\n", " ")


def _escaped(text: str) -> str:
    """``text`` as Markdown that shows it character by character."""
    return text.translate(_MARKDOWN)


def _encoding(data: bytes) -> str:
    """The encoding of an XML part: Office files are UTF-8 or UTF-16."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    if b"\0" in data[:2]:
        return "utf-16-be" if data[:1] == b"\0" else "utf-16-le"
    return "utf-8-sig"
