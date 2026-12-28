"""``vidgen plan deck.pptx``: the PowerPoint reader (decks built here with ``zipfile``), what it
reports as TODOs, its limits and errors, and the draft made from a deck."""

from __future__ import annotations

import json
import struct
import zipfile
import zlib
from pathlib import Path

import pytest
import yaml

from vidgen import pptx_outline
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.outline import Chart, Heading, Image, ListBlock, ListItem, Paragraph, Table
from vidgen.plan import Plan, PlannedScene, PlanOptions, make_plan
from vidgen.pptx_outline import Deck, read_deck
from vidgen.registry import get
from vidgen.render.fingerprint import NOT_RENDER_INPUTS

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NAMESPACES = (
    f'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="{OFFICE}" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
)
STRICT = {"schemas.openxmlformats.org/officeDocument/2006": "purl.oclc.org/ooxml/officeDocument",
          "schemas.openxmlformats.org/drawingml/2006": "purl.oclc.org/ooxml/drawingml",
          "schemas.openxmlformats.org/presentationml/2006": "purl.oclc.org/ooxml/presentationml"}
Link = tuple[str, str]  # (kind, target); a target with "://" is outside the deck


def png(colour: int = 0) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = (b"\0" + bytes([colour]) * 8) * 8
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def para(text: str, level: int = 0, numbered: bool = False) -> str:
    bullet = '<a:buAutoNum type="arabicPeriod"/>' if numbered else ""
    return f'<a:p><a:pPr lvl="{level}">{bullet}</a:pPr><a:r><a:t>{text}</a:t></a:r></a:p>'


def shape(*paragraphs: str, ph: str | None = None, hidden: bool = False) -> str:
    """A text shape; ``ph``: the placeholder type (``""``: a content placeholder without one)."""
    kind = "" if ph is None else f'<p:ph type="{ph}"/>' if ph else '<p:ph idx="1"/>'
    body = "".join(p if p.startswith("<") else para(p) for p in paragraphs)
    hide = ' hidden="1"' if hidden else ""
    return f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="x"{hide}/><p:nvPr>{kind}</p:nvPr></p:nvSpPr><p:txBody>{body}</p:txBody></p:sp>'


def title(text: str) -> str:
    return shape(text, ph="title")


def picture(rid: str, alt: str = "", how: str = "embed", media: str = "") -> str:
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="3" name="x" descr="{alt}"/><p:nvPr>{media}</p:nvPr></p:nvPicPr>'
            f'<p:blipFill><a:blip r:{how}="{rid}"/></p:blipFill></p:pic>')


def frame(kind: str, content: str = "") -> str:
    return f'<p:graphicFrame><a:graphic><a:graphicData uri="http://schemas.example.org/{kind}">{content}</a:graphicData></a:graphic></p:graphicFrame>'


def table(*rows: tuple[str, ...], first_row: bool = True) -> str:
    cells = "".join(f"<a:tr>{''.join(f'<a:tc><a:txBody>{para(c)}</a:txBody></a:tc>' for c in row)}</a:tr>" for row in rows)
    return frame("table", f'<a:tbl><a:tblPr firstRow="{int(first_row)}"/>{cells}</a:tbl>')


def rels(links: dict[str, Link]) -> str:
    entries = "".join(
        f'<Relationship Id="{rid}" Type="{OFFICE}/{kind}" Target="{target}" TargetMode="{"External" if "://" in target else "Internal"}"/>'
        for rid, (kind, target) in links.items()
    )
    return f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{entries}</Relationships>'


class DeckFile:
    """A tiny deck: ``add`` slides in their order, ``parts`` can be changed before ``save``."""

    def __init__(self) -> None:
        self.parts: dict[str, str | bytes] = {"_rels/.rels": rels({"r1": ("officeDocument", "ppt/presentation.xml")})}
        self.slides: dict[str, Link] = {}

    def add(self, *shapes: str, notes: str = "", links: dict[str, Link] | None = None, name: str = "", show: str = "1") -> DeckFile:
        number = len(self.slides) + 1
        name = name or f"slide{number}"
        links = dict(links or {})
        if notes:
            links["notes"] = ("notesSlide", f"../notesSlides/{name}.xml")
            self.parts[f"ppt/notesSlides/{name}.xml"] = f"<p:notes {NAMESPACES}><p:cSld><p:spTree>{notes}</p:spTree></p:cSld></p:notes>"
        self.parts[f"ppt/slides/{name}.xml"] = f'<p:sld {NAMESPACES} show="{show}"><p:cSld><p:spTree>{"".join(shapes)}</p:spTree></p:cSld></p:sld>'
        self.parts[f"ppt/slides/_rels/{name}.xml.rels"] = rels(links)
        self.slides[f"s{number}"] = ("slide", f"slides/{name}.xml")
        return self

    def save(self, path: Path, strict: bool = False) -> Path:
        entries = "".join(f'<p:sldId id="{256 + i}" r:id="{rid}"/>' for i, rid in enumerate(self.slides))
        parts = {"ppt/presentation.xml": f"<p:presentation {NAMESPACES}><p:sldIdLst>{entries}</p:sldIdLst></p:presentation>",
                 "ppt/_rels/presentation.xml.rels": rels(self.slides), **self.parts}
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in parts.items():
                for old, new in STRICT.items() if strict and isinstance(content, str) else ():
                    content = content.replace(old, new)
                archive.writestr(name, content)
        return path


def read(deck: DeckFile, tmp_path: Path, strict: bool = False) -> Deck:
    folder = tmp_path / "pictures"
    folder.mkdir(exist_ok=True)
    return read_deck(deck.save(tmp_path / "deck.pptx", strict), folder)


def planned(deck: DeckFile, tmp_path: Path) -> Plan:
    return make_plan(read(deck, tmp_path).blocks, PlanOptions(base=tmp_path / "pictures", chapters=False))


# ----- slides -> blocks ---------------------------------------------------------------------------


@pytest.mark.parametrize("strict", [False, True])
def test_slides_in_presentation_order_without_hidden_ones(tmp_path: Path, strict: bool) -> None:
    deck = DeckFile().add(title("Secret"), show="0", name="slide7").add(title("First"), shape("A subtitle", "Jane"), name="slide9")
    deck.add(title("Second"), shape("one", "two", ph=""), name="slide1").add(shape("Untitled text"))
    assert read(deck, tmp_path, strict) == Deck([
        Heading(1, "First"), ListBlock((ListItem("A subtitle"), ListItem("Jane"))),
        Heading(2, "Second"), ListBlock((ListItem("one"), ListItem("two"))),
        Heading(2, ""), Paragraph("Untitled text"),
    ])


def test_levels_numbers_and_fields(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T")).add(
        title("Steps"), shape(para("Grind", numbered=True), para("fine", 1), para("very fine", 3), para("Brew", numbered=True), ph=""),
        shape(para("deep", 2), "", "<a:p><a:r><a:t>a_x000B_b</a:t></a:r><a:br/><a:fld type='datetime1'><a:t>2026</a:t></a:fld><a:fld type='slidenum'><a:t>7</a:t></a:fld></a:p>"),
        shape("7", ph="sldNum"), shape("today", ph="dt"), shape("footer", ph="ftr"), shape("invisible", hidden=True),
    )
    assert read(deck, tmp_path).blocks[2:] == [
        ListBlock((ListItem("Grind", ("fine", "very fine")), ListItem("Brew")), ordered=True), ListBlock((ListItem("deep"), ListItem("a b 2026"))),
    ]


def test_notes_come_first_and_make_a_lone_paragraph_a_list(tmp_path: Path) -> None:
    notes = shape(ph="sldImg") + shape("Say this.", "And that.", ph="body") + shape("3", ph="sldNum") + shape("header", ph="hdr")
    deck = DeckFile().add(shape("Yearly", "report", ph="subTitle"), title("T"), notes=notes).add(title("U"), shape("Alone"), notes=notes)
    spoken = [Paragraph("Say this.", spoken=True), Paragraph("And that.", spoken=True)]
    assert read(deck, tmp_path).blocks == [Heading(1, "T"), *spoken, Paragraph("Yearly, report"), Heading(2, "U"), *spoken, ListBlock((ListItem("Alone"),))]


def test_groups_of_labelled_boxes_become_one_list(tmp_path: Path) -> None:
    group = f"<p:grpSp><p:nvGrpSpPr/>{shape('Grow')}<p:grpSp>{shape('Roast')}</p:grpSp></p:grpSp>"
    assert read(DeckFile().add(group, shape("Brew")), tmp_path).blocks == [Heading(2, ""), ListBlock((ListItem("Grow"), ListItem("Roast"), ListItem("Brew")))]


def test_tables_with_and_without_a_header(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T"), table(("Drink", "Price"), ("Tea", "2")), table(("a", "b"), ("", ""), ("c", "d"), first_row=False), table(("", "")))
    assert read(deck, tmp_path).blocks[1:] == [Table(("Drink", "Price"), (("Tea", "2"),)), Table(("", ""), (("a", "b"), ("c", "d")))]


def test_a_picture_shown_twice_is_written_once(tmp_path: Path) -> None:
    deck = DeckFile()
    deck.parts |= {"ppt/media/image1.PNG": png(), "ppt/media/image2.png": png(9)}
    logo = {"p1": ("image", "../media/image1.PNG"), "p2": ("image", "/ppt/media/image2.png")}
    deck.add(title("T"), picture("p1", "A cup&#10;&#10;AI-generated"), links=logo).add(picture("p2", "photo.jpg"), picture("p1"), links=logo)
    assert read(deck, tmp_path) == Deck([
        Heading(1, "T"), Image("A cup", "slide_1_picture_1.png"), Heading(2, ""), Image("", "slide_2_picture_1.png"), Image("", "slide_1_picture_1.png"),
    ])
    assert {p.name: p.read_bytes() for p in (tmp_path / "pictures").iterdir()} == {"slide_1_picture_1.png": png(), "slide_2_picture_1.png": png(9)}


def filled(rid: str) -> str:
    return f'<p:sp><p:nvSpPr><p:cNvPr id="4" name="x"/><p:nvPr/></p:nvSpPr><p:spPr><a:blipFill><a:blip r:embed="{rid}"/></a:blipFill></p:spPr></p:sp>'


def test_a_shape_filled_with_a_picture_is_a_picture(tmp_path: Path) -> None:
    deck = DeckFile()
    deck.parts["ppt/media/a.png"] = png()
    assert read(deck.add(title("T"), filled("p"), links={"p": ("image", "../media/a.png")}), tmp_path).blocks[1:] == [Image("", "slide_1_picture_1.png")]


@pytest.mark.parametrize(("with_logo", "slides", "left_out"), [(4, 7, True), (4, 8, False), (3, 3, False)])
def test_a_picture_on_most_slides_is_one_todo(tmp_path: Path, with_logo: int, slides: int, left_out: bool) -> None:
    deck = DeckFile()
    deck.parts |= {"ppt/media/logo.png": png(), "ppt/media/a.png": png(9)}
    links = {"logo": ("image", "../media/logo.png"), "p": ("image", "../media/a.png")}
    for number in range(slides):
        logo = picture("logo") * 2 if number >= slides - with_logo else ""
        deck.add(title("T"), logo, shape("a", "b"), picture("p") if number == 0 else "", links=links)
    found = read(deck, tmp_path)
    assert sum(isinstance(b, Image) for b in found.blocks) == (1 if left_out else 1 + 2 * with_logo)
    assert [n.partition(" looks")[0] for n in found.notes] == ([f"the picture on slide {slides - with_logo + 1} and 3 others"] if left_out else [])


def alternatives(choice: str, fallback: str) -> str:
    return f'<mc:AlternateContent><mc:Choice Requires="x">{choice}</mc:Choice><mc:Fallback>{fallback}</mc:Fallback></mc:AlternateContent>'


def test_one_branch_of_alternate_content(tmp_path: Path) -> None:
    deck = DeckFile()
    deck.parts["ppt/media/a.png"] = png()
    maths = shape("<a:p><a:r><a:t>Energy is </a:t></a:r><a14:m><m:oMath/></a14:m></a:p>")
    shown = picture("p1", "still")
    deck.add(title("T"), alternatives(maths, shape("fallback")), alternatives(frame("chartex"), shape("no chart")),
             alternatives(frame("model3d"), shown), alternatives("<p:contentPart/>", shown), links={"p1": ("image", "../media/a.png")})
    found = read(deck, tmp_path)
    assert found.blocks[1:] == [Paragraph("Energy is"), Image("still", "slide_1_picture_1.png"), Image("still", "slide_1_picture_1.png")]
    assert [note.partition(";")[0] for note in found.notes] == [
        "slide 1 'T': the equation was not imported", "slide 1 'T': the chart was not imported",
    ]


# ----- TODOs --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("content", "what", "advice"), [
    (frame("chart"), "the chart was", "`bar_chart`"),
    (frame("chart") * 2, "2 charts were", "`bar_chart`"),
    (frame("diagram"), "the SmartArt graphic was", "`process`"),
    (frame("ole"), "the embedded object was", "PNG"),
    (frame("webextension"), "the object was", "PNG"),
    ("<p:contentPart/>", "the ink drawing was", "PNG"),
    (shape("<a:p><a14:m><m:oMath/></a14:m></a:p>"), "the equation was", "LaTeX"),
    (picture("png", media='<a:videoFile r:link="web"/>'), "the video was", "`video_clip`"),
    (picture("png", media='<a:audioFile r:link="web"/><p:extLst><p14:media xmlns:p14="x"/></p:extLst>'), "the sound was", "`music:`"),
    (picture("web", how="link"), "the linked picture was", "not stored in the deck"),
    (picture("web"), "the linked picture was", "not stored in the deck"),
    (picture("emf"), "the EMF picture was", "PNG"),
    (picture("odd"), "the picture was", "PNG"),
    (picture("outside"), "the picture was", "missing in the deck"),
    (picture("unknown"), "the picture was", "missing in the deck"),
])
def test_what_is_not_imported_is_a_todo(tmp_path: Path, content: str, what: str, advice: str) -> None:
    deck = DeckFile()
    deck.parts |= {"ppt/media/a.png": png(), "ppt/media/a.emf": b"emf", "ppt/media/a.x\u2028scenes: 1": b"?"}
    links = {"png": ("image", "../media/a.png"), "emf": ("image", "../media/a.emf"), "web": ("image", "https://example.org/a.png"),
             "outside": ("image", "../../../../etc/passwd"), "odd": ("image", "../media/a.x\u2028scenes: 1")}
    deck.add(title("T")).add(title("Revenue"), shape("a", "b"), content, links=links).add(title("Revenue"), content, links=links)
    found = read(deck, tmp_path)
    assert [b for b in found.blocks if isinstance(b, (Heading, Image))] == [Heading(1, "T"), Heading(2, "Revenue")]
    kept, dropped = found.notes
    assert kept.startswith(f"slide 2 'Revenue': {what} not imported; ") and advice in kept
    assert dropped.startswith(f"slide 3 'Revenue': {what} not imported, and the slide has no scene; ")
    assert not list((tmp_path / "pictures").iterdir())


def test_a_slide_with_only_a_title_is_a_todo_and_the_summary_before_it_closes(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T")).add(title("Summary"), shape("Tea is good", "Coffee too")).add(title("Any [questions]?")).add()
    assert read(deck, tmp_path).notes == ["slide 3 'Any [questions]?': it has only a title and got no scene; add what to show and say, or leave it out"]
    assert planned(deck, tmp_path).scenes[-1].type == "end_card"


# ----- the draft ----------------------------------------------------------------------------------


def test_text_reaches_the_draft_character_by_character(tmp_path: Path) -> None:
    text = "*a* _b_ `c` ~~d~~ [e](f) ![g](h)"
    written = text + " &lt;b&gt; &amp;amp; # | \\* $x$"
    shown = text + " <b> &amp; # | \\* $x$"
    deck = DeckFile().add(title(written)).add(title("Marks"), table((written, "x"), (written, "y"), ("z", written)), notes=shape(written, ph="body"))
    plan = planned(deck, tmp_path)
    assert plan.title == shown
    params = next(s for s in plan.scenes if s.type == "table").params
    assert params["header"] == [shown, "x"] and params["rows"] == [[shown, "y"], ["z", shown]]
    assert shown.split("[")[0].strip() in " ".join(b for s in plan.scenes[1:] for b in s.beats)


def test_notes_are_never_a_subtitle_a_label_or_a_diagram(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T"), shape("A short line", ph="subTitle"), notes=shape("Hello all.", "Plan → Build → Ship", ph="body"))
    deck.add(title("Work"), shape("Dig a hole", "Plant a tree"), notes=shape("First of all:", "Plan → Build", ph="body"))
    plan = planned(deck, tmp_path)
    assert plan.scenes[0].params == {"title": "T", "subtitle": "A short line"}
    assert plan.scenes[0].beats[0].startswith("Hello all.")
    said = " ".join(b for s in plan.scenes for b in s.beats)
    assert "Plan → Build → Ship" in said and "First of all" in said
    assert "diagram" not in {s.type for s in plan.scenes} and all(s.params.get("heading") in (None, "Work") for s in plan.scenes[1:])


def test_notes_belong_to_the_first_block_of_a_slide(tmp_path: Path) -> None:
    deck = DeckFile()
    deck.parts["ppt/media/a.png"] = png()
    deck.add(title("T")).add(title("Tea"), shape("Green", "Black"), picture("p"), notes=shape("Green tea is mild.", "Black tea is strong.", ph="body"),
                             links={"p": ("image", "../media/a.png")})
    _, tea, image = planned(deck, tmp_path).scenes
    assert tea.type == "bullets" and tea.beats == ["Green tea is mild.", "Black tea is strong."]
    assert image.type == "image" and "placeholder" in " ".join(image.todos)


@pytest.mark.parametrize("columns", [1, 2])
@pytest.mark.parametrize("notes", [
    ("Welcome to the numbers.",), ("Ada wrote this one.", "Bob wrote that one."),
    ("Let us look at how the year went for all of us.", "Growth first.", "Then the harder part, which took all of us by surprise."),
    ("First a word about the weather, which was bad.", "Sales are up.", "Costs are flat."),
])
def test_with_notes_the_bullets_are_only_shown(tmp_path: Path, notes: tuple[str, ...], columns: int) -> None:
    items = ("Sales grew by twelve percent in the last quarter.", "Costs: stayed as they were")
    texts = [shape(*items, ph="")] if columns == 1 else [shape(item, "more", ph="") for item in items]
    deck = DeckFile().add(title("T")).add(title("Year"), *texts, notes=shape(*notes, ph="body"))
    _, scene = planned(deck, tmp_path).scenes
    assert scene.type == "bullets" and len(scene.params["items"]) == 2 * columns
    assert " ".join(scene.beats) == " ".join(notes)
    todos = " ".join(scene.todos)
    assert f'left out of the narration: "{items[0]}", "{items[1]}"; say them' in todos and "placeholder" not in todos
    assert (f"{2 * columns} items over " in todos) == (len(scene.beats) < 2 * columns)


def test_notes_narrate_a_comparison(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T")).add(title("Tea vs coffee"), shape("Mild", "Slow"), shape("Strong", "Fast"), notes=shape("Two drinks.", ph="body"))
    scene = planned(deck, tmp_path).scenes[-1]
    assert scene.type == "comparison" and scene.beats == ["Two drinks."]


def test_a_short_line_under_the_title_does_not_replace_it(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T")).add(title("Revenue"), shape("Our shops", ph="body"), shape("Up", "Again", ph=""), notes=shape("Hi.", ph="body"))
    assert planned(deck, tmp_path).scenes[-1].params == {"heading": "Revenue", "items": ["Our shops", "Up", "Again"]}


@pytest.mark.parametrize("ph", ["body", None])
def test_two_columns_with_headings_give_a_comparison(tmp_path: Path, ph: str | None) -> None:
    deck = DeckFile().add(title("T")).add(
        title("Two drinks"), shape("Pros", ph=ph), shape("Cheap", "Warm", ph=""), shape("Cons:", ph=ph), shape("Bitter", "Slow", ph=""),
    )
    columns = planned(deck, tmp_path).scenes[-1].params["columns"]
    assert [(c["heading"], c["points"]) for c in columns] == [("Pros", ["Cheap", "Warm"]), ("Cons", ["Bitter", "Slow"])]


def test_long_decks_get_no_chapter_cards(tmp_path: Path) -> None:
    deck = DeckFile().add(title("T"))
    for k in range(6):
        deck.add(title(f"Topic {k}"), shape("One", "Two"), notes=shape(*[f"Sentence {n} of topic {k} says something about the thing we see here." for n in range(8)], ph="body"))
    blocks = read(deck, tmp_path).blocks
    assert make_plan(blocks).chapters
    plan = make_plan(blocks, PlanOptions(chapters=False))
    assert not plan.chapters and "chapter" not in {s.type for s in plan.scenes}


def test_cli_plan_from_a_deck(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    deck = DeckFile()
    deck.parts["ppt/media/a.png"] = png()
    deck.add(title("Tea &amp; coffee"), shape("A talk", ph="subTitle")).add(title("Cup"), picture("p", "A cup"), links={"p": ("image", "../media/a.png")})
    deck.add(title("Revenue"), frame("chart")).add(title("More"), shape("...", '<a:p><a:pPr lvl=""/><a:r><a:t>text</a:t></a:r></a:p>'))
    source = deck.save(tmp_path / "my_talk.pptx")
    assert main(["plan", str(source), "-o", str(tmp_path / "out"), "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["ok"] and document["title"] == "Tea & coffee" and document["assets"] == ["assets/slide_2_picture_1.png"]
    assert any(note.startswith("slide 3 'Revenue': the chart") for note in document["notes"])
    text = (tmp_path / "out" / "video.yaml").read_text(encoding="utf-8")
    assert "# TODO: slide 3 'Revenue': the chart was not imported" in text and "from my_talk.pptx" in text
    assert [s["type"] for s in yaml.safe_load(text)["scenes"]] == ["title", "image", "bullets"]
    assert (tmp_path / "out" / "assets" / "slide_2_picture_1.png").read_bytes() == png()


# ----- charts -------------------------------------------------------------------------------------


Point = str | int | float | None  # None: the cell is empty


def cached(points: tuple[Point, ...], code: str = "") -> str:
    """The cells a chart keeps: numbers in the format ``code``, else texts."""
    kind = "num" if code else "str"
    kept = "".join(f'<c:pt idx="{i}"><c:v>{p}</c:v></c:pt>' for i, p in enumerate(points) if p is not None)
    form = f"<c:formatCode>{code}</c:formatCode>" if code else ""
    return f'<c:{kind}Ref><c:f>Sheet1!A1</c:f><c:{kind}Cache>{form}<c:ptCount val="{len(points)}"/>{kept}</c:{kind}Cache></c:{kind}Ref>'


def series(name: str, values: tuple[Point, ...], cats: str = cached(("a", "b", "c")), code: str = "General") -> str:
    return f"<c:ser><c:tx>{cached((name,))}</c:tx><c:cat>{cats}</c:cat><c:val>{cached(values, code)}</c:val></c:ser>"


def plot(kind: str, *parts: str, **options: str) -> str:
    return f"<c:{kind}>{''.join(f'<c:{name} val={chr(34)}{value}{chr(34)}/>' for name, value in options.items())}{''.join(parts)}</c:{kind}>"


def chart_part(*area: str, title: str = "", date1904: str = "") -> str:
    shown = f"<c:title><c:tx><c:rich>{para(title)}</c:rich></c:tx></c:title>" if title else ""
    return (f'<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" {NAMESPACES}>{date1904}'
            f"<c:chart>{shown}<c:plotArea>{''.join(area)}</c:plotArea></c:chart></c:chartSpace>")


def with_chart(part: str | None, notes: tuple[str, ...] = ()) -> DeckFile:
    """A title slide, then the slide "Sales" with the chart ``part`` (``None``: it is missing)."""
    deck = DeckFile().add(title("T"))
    shown = frame("chart", '<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="c"/>')
    deck.add(title("Sales"), shown, notes=shape(*notes, ph="body") if notes else "", links={"c": ("chart", "../charts/chart1.xml")})
    if part is not None:
        deck.parts["ppt/charts/chart1.xml"] = part
    return deck


def chart_scene(part: str, tmp_path: Path, *notes: str) -> PlannedScene:
    """The scene drafted from the chart ``part``, its params checked."""
    deck = with_chart(part, notes)
    assert not read(deck, tmp_path).notes
    _, scene = planned(deck, tmp_path).scenes
    get(scene.type).cls.Params.model_validate(scene.params)
    return scene


VALUES = (4.3, "0.28999999999999998", 3)


@pytest.mark.parametrize(("area", "kind", "params"), [
    (plot("barChart", series("A", VALUES), barDir="col", grouping="clustered"), "bar_chart", {"labels": ["a", "b", "c"], "values": [4.3, 0.29, 3]}),
    (plot("barChart", series("A", VALUES), barDir="bar", grouping="stacked"), "bar_chart", {"labels": ["a", "b", "c"], "values": [4.3, 0.29, 3], "horizontal": True}),
    (plot("bar3DChart", series("A", (1, 2, 3)), series("B", (4, 5, 6)), barDir="col", grouping="stacked"), "bar_chart",
     {"labels": ["a", "b", "c"], "series": [{"name": "A", "values": [1, 2, 3]}, {"name": "B", "values": [4, 5, 6]}], "stack": True}),
    (plot("barChart", series("A", (0.1, 0.2, 0.3), code="0%"), series("B", (0.4, 0.5, 0.6), code="0%"), grouping="percentStacked"), "bar_chart",
     {"labels": ["a", "b", "c"], "series": [{"name": "A", "values": [10, 20, 30]}, {"name": "B", "values": [40, 50, 60]}], "stack": "percent"}),
    (plot("pieChart", series("A", (0.29, 0.57, 0.14), code="0.0%;-0.0%")), "pie", {"labels": ["a", "b", "c"], "values": [29, 57, 14], "unit": "%"}),
    (plot("doughnutChart", series("A", (1, 2, 3), code='0"%"')), "pie", {"labels": ["a", "b", "c"], "values": [1, 2, 3], "donut": True}),
    (plot("line3DChart", series("A", (1, 2, 3)), grouping="standard"), "line_chart", {"x": ["a", "b", "c"], "series": [{"name": "A", "values": [1, 2, 3]}]}),
])
@pytest.mark.parametrize("strict", [False, True])
def test_charts_keep_their_numbers(tmp_path: Path, area: str, kind: str, params: dict[str, object], strict: bool) -> None:
    deck = with_chart(chart_part(area))
    assert read(deck, tmp_path, strict) == Deck([Heading(1, "T"), Heading(2, "Sales"), Chart(kind, params)])
    scene = chart_scene(chart_part(area), tmp_path)
    assert (scene.type, scene.params) == (kind, {"title": "Sales"} | params)
    assert scene.beats == ["Sales."] and "beat 1 is a placeholder: say what the chart shows" in scene.todos
    assert f"{kind}: add a `caption` with the source of the numbers" in scene.todos
    assert (f"{kind}: check the `unit` of the numbers" in scene.todos) == (params.get("stack") != "percent")


def test_a_chart_title_is_shown_character_by_character(tmp_path: Path) -> None:
    part = chart_part(plot("pieChart", series("A", (1, 2), cached(("*x*_x000D_ &amp;amp;", "y")))), title="_Tea_ &lt;b&gt;")
    assert chart_scene(part, tmp_path).params == {"title": "_Tea_ <b>", "labels": ["*x* &amp;", "y"], "values": [1, 2]}


TWO_LINES = chart_part(plot("lineChart", series("Tea", (1, None, "#N/A")), series("Coffee", (4, 5, 6)), grouping="standard"))


def test_notes_draw_the_lines_one_by_one(tmp_path: Path) -> None:
    scene = chart_scene(TWO_LINES, tmp_path, "Tea has one number.", "Coffee grew.")
    assert scene.beats == ["Tea has one number.", "Coffee grew."]
    assert scene.params == {"title": "Sales", "x": ["a", "b", "c"], "series": [{"name": "Tea", "values": [1, None, None]}, {"name": "Coffee", "values": [4, 5, 6]}]}
    assert not any("placeholder" in todo or "reveal" in todo for todo in scene.todos)
    alone = chart_scene(TWO_LINES, tmp_path, "Both are drinks.")
    assert alone.beats == ["Both are drinks."] and alone.params["reveal"] == "all"


def test_notes_highlight_the_bar_they_end_on(tmp_path: Path) -> None:
    part = chart_part(plot("barChart", series("A", (1, 2), cached(("Tea", "Coffee")))))
    assert chart_scene(part, tmp_path, "Two drinks are sold here.", "Most people buy coffee.").params["highlight"] == "Coffee"


DATE_AXIS = "<c:dateAx/>"
SINCE_1904 = '<c:date1904 val="1"/>'


@pytest.mark.parametrize(("serials", "code", "axis", "date1904", "x"), [
    ((45292, 45323), "yyyy\\-mm\\-dd", DATE_AXIS, "", ["2024-01-01", "2024-02-01"]),
    ((43830, 43861), "d/m/yy", "", SINCE_1904, ["2024-01-01", "2024-02-01"]),
    ((43830, 43861), "d/m/yy", "", "<c:date1904/>", ["2024-01-01", "2024-02-01"]),
    ((45292, 45323), "[$-409]mmm\\-yy;@", "", '<c:date1904 val="0"/>', ["2024-01", "2024-02"]),
    ((45292, 45658), "yyyy", "", "", ["2024", "2025"]),
    ((59, 61), "d.m.yyyy", "", "", ["1900-02-28", "1900-03-01"]),
    ((45292, 45323), "General", '<c:dateAx><c:numFmt formatCode="mmm yyyy"/></c:dateAx>', "", ["2024-01", "2024-02"]),
    ((45292, 45323), "General", '<c:catAx><c:numFmt formatCode="d/m/yy" sourceLinked="0"/></c:catAx>', "", ["2024-01-01", "2024-02-01"]),
    ((1, 50), "General", '<c:catAx><c:numFmt formatCode="[$-409]mm/dd/yyyy" sourceLinked="1"/></c:catAx>', "", [1, 50]),
    ((1, 50), "General", DATE_AXIS, "", [1, 50]),
    ((2024, 2025), "General", DATE_AXIS, "", [2024, 2025]),
    ((0.5, 10), "0.0", "", "", [0.5, 10]),
])
def test_dates_and_numbers_as_categories(tmp_path: Path, serials: tuple[Point, ...], code: str, axis: str, date1904: str, x: list[object]) -> None:
    cats = cached(serials, code)
    line = chart_part(plot("lineChart", series("A", (1, 2), cats)), axis, date1904=date1904)
    assert chart_scene(line, tmp_path).params["x"] == x
    bars = chart_part(plot("barChart", series("A", (1, 2), cats)), axis, date1904=date1904)
    assert chart_scene(bars, tmp_path).params["labels"] == [str(v) for v in x]


def test_series_come_in_the_order_the_chart_shows(tmp_path: Path) -> None:
    second, first = (series(name, (n, n), cached(("a", "b"))).replace("<c:tx>", f'<c:order val="{n}"/><c:tx>') for name, n in (("Second", 1), ("First", 0)))
    assert [s["name"] for s in chart_scene(chart_part(plot("barChart", second, first)), tmp_path).params["series"]] == ["First", "Second"]


def test_a_chart_title_cut_short_is_a_todo(tmp_path: Path) -> None:
    full = "Revenue in million US dollars, excluding Switzerland"
    part = chart_part(plot("pieChart", series("A", (1, 2, 3))), title=full.replace("million ", "million</a:t></a:r><a:br/><a:r><a:t>"))
    scene = chart_scene(part, tmp_path)
    assert scene.params["title"] == "Revenue in million US dollars" and f'pie: the `title` is cut short from "{full}"' in scene.todos


A = series("A", (1, 2, 3))
NO_CACHE = "<c:strRef><c:f>Sheet1!A1</c:f></c:strRef>"
MANY = tuple(range(1, 14))


@pytest.mark.parametrize("part", [
    None,
    "<c:chartSpace",
    f'<!DOCTYPE c [<!ENTITY a "aaaa">]>{chart_part(plot("pieChart", A))}',
    "<chartSpace/>",
    chart_part(),
    chart_part(plot("pieChart")),
    chart_part(plot("barChart", A), plot("lineChart", A)),
    chart_part(plot("barChart", A), plot("barChart", A)),
    chart_part(plot("scatterChart", A)),
    chart_part(plot("areaChart", A)),
    chart_part(plot("lineChart", A, grouping="stacked")),
    chart_part(plot("doughnutChart", A, series("B", (1, 2, 3)))),
    chart_part(plot("pieChart", series("A", (1, -2, 3)))),
    chart_part(plot("pieChart", series("A", (1, None, 3)))),
    chart_part(plot("pieChart", series("A", (1, "NaN", 3)))),
    chart_part(plot("pieChart", series("A", (1, "x", 3)))),
    chart_part(plot("pieChart", series("A", (1, 2, 3), NO_CACHE))),
    chart_part(plot("pieChart", series("A", (1, 2, 3), "<c:multiLvlStrRef><c:multiLvlStrCache/></c:multiLvlStrRef>"))),
    chart_part(plot("pieChart", series("A", (1, 2, 3), cached(("a", None, "c"))))),
    chart_part(plot("pieChart", series("A", (1, 2, 3), cached(("a", "b"))))),
    chart_part(plot("pieChart", "<c:ser><c:cat/><c:val/></c:ser>")),
    chart_part(plot("pieChart", A)).replace('ptCount val="3"', 'ptCount val="4000000000"'),
    chart_part(plot("pieChart", A)).replace('idx="2"', 'idx="1"'),
    chart_part(plot("pieChart", A)).replace('ptCount val="3"', 'ptCount val="2"'),
    chart_part(plot("barChart", A, series("B", (1, 2, 3), cached(("a", "b", "d"))))),
    chart_part(plot("barChart", A.replace("c:cat>", "c:extLst>"), series("B", (1, 2, 3)))),
    chart_part(plot("lineChart", A.replace("c:strCache", "c:extLst", 2))),
    chart_part(plot("lineChart", series("A", (1, 2), cached((45292, 45323), "General"))), DATE_AXIS),
    chart_part(plot("lineChart", series("A", (1, 2), cached((1, 2), "[mm]")))),
    chart_part(plot("barChart", series("A", MANY, cached(MANY)))),
    chart_part(plot("barChart", *[series(name, MANY, cached(MANY)) for name in "AB"])),
    chart_part(plot("lineChart", *[series(f"{i}", (1, 2, 3)) for i in range(334)])),
    chart_part(plot("barChart", A, series("B", (1, 2, 3), code="0%"))),
    chart_part(plot("lineChart", series("A", (1, 2), cached((1, 2), "h:mm")))),
    chart_part(plot("lineChart", series("A", (1, 2), cached((59, 60), "d/m/yy")))),
    chart_part(plot("lineChart", series("A", (1, 2), cached((1, "1e300"), "d/m/yy")))),
    chart_part(plot("barChart", series("A", (45292, 45323, 45324), code="d/m/yy"))),
])
def test_a_chart_no_scene_can_show_is_a_todo(tmp_path: Path, part: str | None) -> None:
    found = read(with_chart(part), tmp_path)
    assert found == Deck([Heading(1, "T")], [
        "slide 2 'Sales': the chart was not imported, and the slide has no scene; add a `bar_chart`, `line_chart` or `pie` scene with its numbers",
    ])


def test_a_chart_draft_is_valid(tmp_path: Path) -> None:
    source = with_chart(TWO_LINES).save(tmp_path / "talk.pptx")
    assert main(["plan", str(source), "-o", str(tmp_path / "out")]) == 0 and main(["validate", str(tmp_path / "out")]) == 0


def test_the_deck_readers_are_no_render_inputs() -> None:
    assert {"pptx_charts.py", "pptx_outline.py"} <= NOT_RENDER_INPUTS


# ----- errors and limits --------------------------------------------------------------------------


def failure(path: Path, tmp_path: Path) -> str:
    with pytest.raises(VidgenError) as caught:
        read_deck(path, tmp_path)
    message = str(caught.value)
    assert message.startswith(f"{path}: ") and "\n" not in message
    return message


@pytest.mark.parametrize(("name", "content", "message"), [
    ("old.ppt", b"anything", "save it as .pptx in PowerPoint"),
    ("locked.pptx", bytes.fromhex("D0CF11E0A1B11AE1") + b"rest", "password-protected or an old .ppt: save an unprotected .pptx"),
    ("text.pptx", b"hello", "not a PowerPoint file, or a damaged one"),
    ("empty.pptx", b"", "not a PowerPoint file, or a damaged one"),
])
def test_files_that_are_no_deck(tmp_path: Path, name: str, content: bytes, message: str) -> None:
    path = tmp_path / name
    path.write_bytes(content)
    assert message in failure(path, tmp_path)
    assert main(["plan", str(path), "-o", str(tmp_path / "out")]) == 1 and not (tmp_path / "out").exists()


SLIDE = "ppt/slides/slide1.xml"
ENTITY = f'<!DOCTYPE p:sld [<!ENTITY a "aaaa">]><p:sld {NAMESPACES}/>'


@pytest.mark.parametrize(("parts", "message"), [
    ({"_rels/.rels": rels({})}, "names no presentation"),
    ({"_rels/.rels": rels({"r": ("officeDocument", "word/document.xml")}), "word/document.xml": "<document/>"}, "another kind of Office file"),
    ({"_rels/.rels": rels({"r": ("officeDocument", "gone.xml")})}, "gone.xml is missing"),
    ({"ppt/_rels/presentation.xml.rels": rels({"s1": ("slide", "../../../outside.xml")})}, "outside.xml is missing"),
    ({"ppt/_rels/presentation.xml.rels": rels({"s1": ("slide", "https://example.org/s.xml")})}, "slide 1 is missing"),
    ({SLIDE: "<p:sld"}, f"{SLIDE} is not valid XML"),
    ({SLIDE: b"<a>\xff</a>"}, f"{SLIDE} is not valid XML"),
    ({SLIDE: ENTITY}, "declares XML entities"),
    ({SLIDE: ENTITY.encode("utf-16")}, "declares XML entities"),
    ({SLIDE: ENTITY.encode("utf-16-le")}, "declares XML entities"),
    ({SLIDE: ENTITY.encode("utf-16-be")}, "declares XML entities"),
    ({SLIDE: f"<p:sld {NAMESPACES}><p:cSld><p:spTree>{'<p:grpSp>' * 40}{'</p:grpSp>' * 40}</p:spTree></p:cSld></p:sld>"}, "groups inside each other"),
    ({SLIDE: f'<p:sld {NAMESPACES} show="0"/>'}, "no visible slides"),
])
def test_broken_and_hostile_decks(tmp_path: Path, parts: dict[str, str | bytes], message: str) -> None:
    deck = DeckFile().add(title("T"))
    deck.parts |= parts
    assert message in failure(deck.save(tmp_path / "deck.pptx"), tmp_path)


def test_a_utf_16_slide_is_read(tmp_path: Path) -> None:
    deck = DeckFile().add(title("Tee für zwei"))
    deck.parts[SLIDE] = f'<?xml version="1.0" encoding="UTF-16"?>{deck.parts[SLIDE]}'.encode("utf-16")
    assert read(deck, tmp_path).blocks == [Heading(1, "Tee für zwei")]


@pytest.mark.parametrize(("limit", "value", "message"), [
    ("MAX_ENTRIES", 3, "files; "),
    ("MAX_XML_BYTES", 300, "is larger than"),
    ("MAX_PICTURE_BYTES", 50, "ppt/media/a.png is larger than"),
    ("MAX_TOTAL_BYTES", 1500, "its content is larger than"),
    ("MAX_SLIDES", 0, "it has over 0 slides"),
    ("MAX_SLIDE_TEXT", 0, "slide 1 has over 0 characters of text"),
    ("MAX_TEXT", 0, "0 characters of text: split the deck"),
])
def test_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str, value: int, message: str) -> None:
    deck = DeckFile().add(title("T"), picture("p"), links={"p": ("image", "../media/a.png")})
    deck.parts["ppt/media/a.png"] = png()
    path = deck.save(tmp_path / "deck.pptx")
    monkeypatch.setattr(pptx_outline, limit, value)
    assert message in failure(path, tmp_path)


def patched_zip(path: Path, name: str, offset: int, value: bytes) -> None:
    """Overwrite bytes of the central directory entry of ``name``, ``offset`` bytes into it."""
    data = bytearray(path.read_bytes())
    entry = data.rindex(name.encode()) - 46
    assert data[entry : entry + 4] == b"PK\x01\x02"
    data[entry + offset : entry + offset + len(value)] = value
    path.write_bytes(data)


@pytest.mark.parametrize(("offset", "value", "message"), [
    (8, b"\x01\x00", "password-protected"),
    (10, b"\x0e\x00", "is damaged"),  # LZMA, which Office never writes
    (16, b"\0\0\0\0", "is damaged"),  # the checksum
    (24, b"\x01\0\0\0", "is damaged"),  # a false size
])
def test_damaged_and_encrypted_entries(tmp_path: Path, offset: int, value: bytes, message: str) -> None:
    path = DeckFile().add(title("T")).save(tmp_path / "deck.pptx")
    patched_zip(path, SLIDE, offset, value)
    assert message in failure(path, tmp_path)
