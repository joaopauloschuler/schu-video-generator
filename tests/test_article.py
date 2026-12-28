"""``vidgen article``: the film as a page to read. Hand-built slides with tiny pictures stand for the
renders, except in one test through the CLI."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from markdown_it import MarkdownIt
from PIL import Image
from test_json_output import documented, run_json
from test_render import write_project

from vidgen import article
from vidgen.article import ArticleResult, Picture, article_html, article_markdown, make_article, read_article
from vidgen.cli import main
from vidgen.deck import Deck, DeckBeat, DeckSlide, _chapters, scene_title
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.publish import Film, PublishCheck

MakeProject = Callable[..., Path]
YOUTUBE = "https://youtu.be/abc_1"


def bullets(scene_id: str, title: str | None, *texts: str, **keys: Any) -> dict[str, Any]:
    params = {"items": ["A"]} if title is None else {"title": title, "items": ["A"]}
    return {"id": scene_id, "type": "bullets", "params": params, **({"beats": [{"text": text} for text in texts]} if texts else {"duration": 1}), **keys}


def card(scene_id: str, kind: str, title: str, *texts: str, **keys: Any) -> dict[str, Any]:
    return {**bullets(scene_id, title, *texts, **keys), "type": kind, "params": {"title": title}}


def load(make_project: MakeProject, *scenes: dict[str, Any], **keys: Any) -> Project:
    return Project.load(make_project({"title": "Tides", "output": "out", "transition": "cut", "scenes": list(scenes), **keys}))


def deck_of(project: Project, **_options: Any) -> Deck:
    """The scene deck of ``project``, every picture 8x4 pixels."""
    still = project.root / "still.png"
    Image.new("RGB", (8, 4), "navy").save(still)
    chapters = _chapters(project)
    slides = [
        DeckSlide(number, spec.id, spec.type, number, scene_title(spec), chapters[spec.id], still,
                  tuple(DeckBeat(beat.id, beat.text, 0, 1, None) for beat in spec.beats), 1, 1, None, 1, 0, 1)
        for number, spec in enumerate(project.config.scenes, start=1)
    ]
    return Deck(project, project.render_format(True), True, "scene", 1, False, True, slides=slides)


def markdown(project: Project, **options: Any) -> str:
    pictures = {spec.id: Picture(f"{spec.id}.jpg", 8, 4) for spec in project.config.scenes}
    return article_markdown(read_article(deck_of(project), **options), pictures)


@pytest.fixture
def fake_deck(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """``make_article`` gets :func:`deck_of`; the options it asked with."""
    calls: list[dict[str, Any]] = []

    def frames(project: Project, **options: Any) -> Deck:
        calls.append(options)
        return deck_of(project)

    monkeypatch.setattr(article, "deck_frames", frames)
    return calls


# ----- what the page says ------------------------------------------------------------------------


def test_chapters_and_scenes(make_project: MakeProject) -> None:
    project = load(
        make_project,
        card("open", "title", "Hello", "Welcome."),
        bullets("early", "Before the chapters", "One.", "Two\nlines."),
        card("part1", "chapter", "The Moon", "It pulls."),
        bullets("pull", "How it pulls"),
        {"id": "text", "type": "text_card", "params": {"text": "A whole sentence on a card."}, "beats": [{"text": "Read it."}]},
        bullets("sun", "The Sun", "It pulls too.", chapter="The Sun"),
        card("end", "end_card", "Bye", "Thanks."),
    )
    assert markdown(project) == """\
# Tides

![title scene “Hello”](open.jpg)

Welcome.

## Before the chapters

![bullets scene “Before the chapters”](early.jpg)

One. Two lines.

## The Moon

It pulls.

### How it pulls

![bullets scene “How it pulls”](pull.jpg)

![text card scene “A whole sentence on a card.”](text.jpg)

Read it.

## The Sun

![bullets scene “The Sun”](sun.jpg)

It pulls too.

Thanks.
"""


def test_a_silent_end_card_and_an_untitled_scene(make_project: MakeProject) -> None:
    project = load(make_project, bullets("a", None, "One."), card("end", "end_card", "Bye", chapter="Goodbye"))
    assert markdown(project) == "# Tides\n\n![bullets scene](a.jpg)\n\nOne.\n"


def test_a_dialogue_names_each_turn(make_project: MakeProject) -> None:
    talk = bullets("talk", None, "Hi.", "Look.", "At what?", voice="ana")
    talk["beats"][2]["voice"] = "ben_2"
    project = load(make_project, talk, bullets("told", None, "They looked."), voices={"ana": {"label": "Ana"}, "ben_2": {}})
    page = markdown(project)
    assert "**Ana:** Hi. Look.\n\n**Ben 2:** At what?\n" in page and page.endswith("**Narrator:** They looked.\n")


def test_a_cold_open_is_told_once(make_project: MakeProject) -> None:
    project = load(make_project, bullets("a", None, "One."), bullets("b", None, "The twist."), cold_open=["b_b1"])
    assert project.config.scenes[0].id == "cold_open"
    assert markdown(project).count("The twist.") == 1 and "cold_open" not in markdown(project)


SPECIAL = ["# 1 of <b>two</b> & *three*", "1. a_b_c ` 2 > 1", "- [x](y) ] ~~z~~ &amp; \\"]


def test_special_characters_read_as_written(make_project: MakeProject) -> None:
    doi = "10.1002/(SICI)1097(1998)17:15<1661::AID>3.0.CO;2-2"
    credit = {"text": "Photo: *Lab*", "url": "https://example.org/a_b_c?x=1&y=2"}
    scenes = [
        bullets(f"s{k}", text, text, chapter=f"{text} {k}", references=[{"label": text, "doi": doi}] if k == 0 else [], figure_credit=credit)
        for k, text in enumerate(SPECIAL)
    ]
    for scene in scenes:   # `*x*` marks in a beat are taken out of its text
        scene["beats"][0]["text"] = scene["beats"][0]["text"].replace("*", "")
    project = load(make_project, *scenes, title="<i> & [Tides]")
    pictures = {spec.id: Picture(f"{spec.id}.jpg", 8, 4) for spec in project.config.scenes}
    page = read_article(deck_of(project))
    tokens = MarkdownIt("commonmark").parse(article_markdown(page, pictures))
    lines = [token.children or [] for token in tokens if token.type == "inline"]
    lines += [part.children or [] for line in lines for part in line if part.type == "image"]   # the alt texts
    texts = ["".join(part.content for part in line) for line in lines]
    # "text_special": an escaped character, which markdown-it joins to the text except in alt texts
    assert {part.type for line in lines for part in line} - {"text_special"} == {"text", "image", "link_open", "link_close"}
    for k, text in enumerate(SPECIAL):
        assert {f"{text} {k}", text, text.replace("*", ""), f"bullets scene “{text}”"} <= set(texts)
    assert texts[0] == "<i> & [Tides]" and {f"{SPECIAL[0]} https://doi.org/{doi}", f"Photo: *Lab* {credit['url']}"} <= set(texts)
    web = article_html(page, pictures)
    assert "<h1>&lt;i&gt; &amp; [Tides]</h1>" in web and "<p># 1 of &lt;b&gt;two&lt;/b&gt; &amp; three</p>" in web
    assert '<a href="https://example.org/a_b_c?x=1&amp;y=2">https://example.org/a_b_c?x=1&amp;y=2</a>' in web and web.count("<li>") == 2
    assert 'alt="bullets scene “# 1 of &lt;b&gt;two' in web and 'href="https://doi.org/10.1002/%28SICI%291097%281998%2917:15%3C1661::AID%3E3.0.CO;2-2"' in web


@pytest.mark.parametrize(("language", "text", "tag"), [
    ("pt-BR", "Olá.", '<html lang="pt-BR">'), (None, "Hi.", '<html lang="en">'), ("he", "שלום לכולם", '<html lang="he" dir="rtl">'),
])
def test_the_language_of_the_web_page(make_project: MakeProject, language: str | None, text: str, tag: str) -> None:
    project = load(make_project, bullets("a", None, text), **({"language": language} if language else {}))
    assert tag in article_html(read_article(deck_of(project)), {"a": Picture("a.jpg", 8, 4)})


# ----- links to the video ------------------------------------------------------------------------


@pytest.mark.parametrize("url", [
    YOUTUBE, f"{YOUTUBE}?si=x", "https://www.youtube.com/watch?v=abc_1", "https://m.youtube.com/watch?list=p&v=abc_1&t=3", "https://youtube.com/shorts/abc_1",
])
def test_time_links(make_project: MakeProject, url: str) -> None:
    project = load(make_project, bullets("a", "A", "One."), bullets("b", "B", "Two.", chapter="Part"))
    page = markdown(project, video_url=url, starts={"a": 0.0, "b": 83.9})
    assert f"\nVideo: <{url}>\n" in page
    assert "## A · [0:00](https://youtu.be/abc_1?t=0)" in page and "## Part · [1:23](https://youtu.be/abc_1?t=83)\n\n### B · [1:23]" in page


@pytest.mark.parametrize("url", ["https://vimeo.com/1", "https://example.org/watch?v=youtu.be/abc", "https://www.youtube.com/@channel"])
def test_another_address_is_linked_once(make_project: MakeProject, fake_deck: list[Any], url: str) -> None:
    result = make_article(load(make_project, bullets("a", "A", "One.")), video_url=url)
    page = result.path.read_text(encoding="utf-8")
    assert result.no_time_links is None and page.count("https://") == 1 and f"Video: <{url}>" in page


def test_time_links_need_the_current_final_film(
    make_project: MakeProject, fake_deck: list[Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    project = load(make_project, bullets("a", "A"), bullets("b", "B"))
    command = ["article", str(project.root), "--video-url", YOUTUBE]
    page = project.exports_dir / "out_preview_article.md"
    assert main(command) == 0 and "?t=" not in page.read_text(encoding="utf-8")
    assert "article: no links to times in the video: no final render out.mp4; run `vidgen render" in capsys.readouterr().err
    timings = {"scenes": [{"id": "a", "start": 0.0}, {"id": "b", "start": 61.0}]}
    for status, is_linked in (("ok", True), ("warning", False)):
        film = Film(project.output_path(), timings, [PublishCheck("video", status, "out.mp4 is out of date")])
        monkeypatch.setattr(article, "final_film", lambda _project, film=film: film)
        assert main(command) == 0
        assert ("## B · [1:01](https://youtu.be/abc_1?t=61)" in page.read_text(encoding="utf-8")) == is_linked
        assert ("no links to times in the video: out.mp4 is out of date" in capsys.readouterr().err) != is_linked


# ----- the files ---------------------------------------------------------------------------------


def make(project: Project, name: str | None = None, **options: Any) -> ArticleResult:
    return make_article(project, output=None if name is None else project.root / name, **options)


def test_a_markdown_page_has_its_pictures_beside_it(make_project: MakeProject, fake_deck: list[dict[str, Any]]) -> None:
    project = load(make_project, card("open", "chapter", "One", "Hi."), bullets("a", "A", "Two words."), overlays=[{"type": "captions"}])
    result = make(project, "my film (1).md")
    assert result.files_dir == project.root / "my film (1)_files" and (result.pictures, result.article.words) == (1, 3)
    assert "](my%20film%20%281%29_files/02-a.jpg)" in result.path.read_text(encoding="utf-8")
    with Image.open(result.files_dir / "02-a.jpg") as picture:
        assert (picture.format, picture.size) == ("JPEG", (8, 4))
    assert fake_deck[0]["mode"] == "scene" and fake_deck[0]["overlays"] is False
    assert make(project, preview=False).path == project.exports_dir / "out_article.md"


def test_a_web_page_holds_its_pictures(make_project: MakeProject, fake_deck: list[dict[str, Any]]) -> None:
    project = load(make_project, bullets("a", "A", "One.", references=[{"label": "Book", "url": "https://example.org"}]))
    result = make(project, "page.HTML")
    page = result.path.read_text(encoding="utf-8")
    assert result.page_format == "html" and result.files_dir is None and '<img src="data:image/jpeg;base64,' in page and 'width="8" height="4"' in page
    assert fake_deck[0]["overlays"] is True   # references are no overlays: the scenes are not rendered a second time without them
    assert make(project, page_format="html").path.name == "out_preview_article.html"


@pytest.mark.parametrize("name", [None, "page.md"])
def test_an_edited_page_is_kept(make_project: MakeProject, fake_deck: list[Any], name: str | None) -> None:
    project = load(make_project, bullets("a", "A", "One."))
    page = make(project, name).path
    own = page.read_text(encoding="utf-8") + "\nMy own words.\n"
    page.write_text(own, encoding="utf-8")
    make(project, name)
    assert page.read_text(encoding="utf-8") == own
    make(project, name, video_url=YOUTUBE)
    make(project, name)   # what vidgen wrote itself is replaced without a copy
    assert page.with_name(f"{page.stem}_edited.md").read_text(encoding="utf-8") == own
    assert "My own words." not in page.read_text(encoding="utf-8") and len(list(page.parent.glob("*_edited*"))) == 1


@pytest.mark.parametrize(("name", "options", "message"), [
    ("page.txt", {}, "--output must be an .md file, not page.txt"),
    ("page.md", {"page_format": "html"}, "--output must be an .html or .htm file"),
    (None, {"video_url": "youtu.be/abc"}, "--video-url: url 'youtu.be/abc' is not a web address"),
])
def test_wrong_options(make_project: MakeProject, fake_deck: list[Any], name: str | None, options: dict[str, Any], message: str) -> None:
    with pytest.raises(VidgenError) as error:
        make(load(make_project, bullets("a", "A")), name, **options)
    assert str(error.value).startswith(message) and not fake_deck


def test_a_project_of_sound_has_no_article(make_project: MakeProject) -> None:
    with pytest.raises(VidgenError, match="this project has no pictures"):
        make(load(make_project, bullets("a", "A", "One."), audio_only=True))


# ----- one real render ---------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_article_from_a_render(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = write_project(tmp_path / "proj", {"scenes": [bullets("points", "Two points", "One point.", "And a second.")]})
    code, doc, _ = run_json(["article", str(root), "--json"], capsys)
    documented(*doc)
    assert code == 0 and (doc["rendered"], doc["pictures"], doc["words"], doc["time_links"]) == (["points"], 1, 5, False)
    assert "## Two points\n\n![bullets scene “Two points”](out_preview_article_files/01-points.jpg)\n\nOne point. And a second.\n" in Path(doc["path"]).read_text(encoding="utf-8")
    with Image.open(Path(doc["files_dir"]) / "01-points.jpg") as picture:
        assert picture.size == (96, 54) and max(picture.convert("L").getextrema()) > 100   # text on the picture
    code, doc, _ = run_json(["article", str(root), "--json", "--format", "html"], capsys)
    assert (doc["rendered"], doc["reused"], doc["files_dir"]) == ([], ["points"], None)
