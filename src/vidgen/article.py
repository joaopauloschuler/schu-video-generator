"""``vidgen article``: the film as a page to read, in Markdown or HTML.

:func:`read_article` puts the slides of :func:`~vidgen.deck.deck_frames` (one per scene) into
sections: chapters and scene titles as headings, a picture per scene, the narration as paragraphs
(one per turn when several voices speak). :func:`article_markdown` and :func:`article_html` write it.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path
from typing import Literal, NamedTuple
from urllib.parse import quote

from vidgen import DIST_NAME, __version__
from vidgen.chapter_export import clean_title, youtube_seconds, youtube_time
from vidgen.chapters import CHAPTER_SCENE_TYPE
from vidgen.deck import Deck, DeckSlide, deck_frames, scene_title
from vidgen.delivery import cold_open_sources
from vidgen.errors import VidgenError
from vidgen.inline_marks import plain_text
from vidgen.narration_script import markdown_text
from vidgen.output_guard import refuse_replacing_used_file
from vidgen.project import Project
from vidgen.publish import final_film
from vidgen.references import figure_credit_lines, names_overlays, normal_url, reference_line, video_references
from vidgen.slides import DEFAULT_QUALITY, data_uri, encode_still, files_dir_of, write_files
from vidgen.text_units import estimated_words, reads_right_to_left
from vidgen.transcripts import NARRATOR
from vidgen.videogen.compose import credit_line as footage_line
from vidgen.voices import beat_voice_names, speaker_label, speaker_prefix
from vidgen.written_texts import write_text_keeping_edits

ArticleFormat = Literal["md", "html"]
#: ``--format`` -> the endings of its files, the default one first.
ARTICLE_SUFFIXES: dict[ArticleFormat, tuple[str, ...]] = {"md": (".md",), "html": (".html", ".htm")}

#: The params a scene's heading comes from (a card's whole ``text`` is no heading).
_HEADING_PARAMS = ("title", "heading")
_YOUTUBE_URL = re.compile(
    r"https?://(?:(?:www\.|m\.|music\.)?youtube(?:-nocookie)?\.com/(?:watch\?(?:\S*&)?v=|shorts/|live/|embed/)|youtu\.be/)([\w-]+)", re.IGNORECASE | re.ASCII
)
_URL = re.compile(r"https?://\S+")


class Link(NamedTuple):
    """A link: its text and address."""

    text: str
    url: str


class Picture(NamedTuple):
    """A picture as a page shows it: its address (a relative path or a ``data:`` URI) and pixel size."""

    url: str
    width: int
    height: int


@dataclass(frozen=True)
class Section:
    """A part of the page: ``heading`` (``None``: none) at ``level`` 2 or 3, ``slide`` the one whose
    picture it shows (``None``: no picture) and ``paragraphs``, each a speaker (``None``: not named) and
    a text. ``scene`` is the scene it starts at."""

    scene: str
    level: int
    heading: str | None = None
    slide: DeckSlide | None = None
    paragraphs: tuple[tuple[str | None, str], ...] = ()


@dataclass(frozen=True)
class Article:
    """What the page says. ``time_links``: scene id -> the link to its start in the video."""

    title: str
    language: str | None
    video_url: str | None
    time_links: Mapping[str, Link]
    sections: tuple[Section, ...]
    references: tuple[str, ...]
    figure_credits: tuple[str, ...]
    footage: str

    @property
    def text(self) -> str:
        """The narration on the page."""
        return " ".join(text for section in self.sections for _, text in section.paragraphs)

    @property
    def words(self) -> int:
        """How many words :attr:`text` has."""
        return round(estimated_words(self.text))


@dataclass(frozen=True)
class ArticleResult:
    """What :func:`make_article` wrote: the page, the folder of its pictures (``None``: they are in the
    page, or there are none), how many pictures, the :class:`Article`, and why a YouTube video has no
    time links (``None``: it has them, or none were asked for)."""

    path: Path
    files_dir: Path | None
    page_format: ArticleFormat
    pictures: int
    article: Article
    no_time_links: str | None
    deck: Deck


def article_path(project: Project, preview: bool, page_format: ArticleFormat) -> Path:
    """The default page: ``exports/<output>[_<variant>][_preview]_article.md`` (``.html``)."""
    return project.exports_dir / f"{project.export_stem(preview)}_article{ARTICLE_SUFFIXES[page_format][0]}"


# ----- what the page says ------------------------------------------------------------------------


def _paragraphs(project: Project, slide: DeckSlide, voices: Mapping[str, str | None]) -> tuple[tuple[str | None, str], ...]:
    """The narration of ``slide``: one paragraph, or one per turn when the video has several ``voices``."""
    said = [(voices[beat.id], clean_title(beat.text)) for beat in slide.beats if beat.text.strip()]
    several = len(set(voices.values())) > 1
    return tuple(
        ((speaker_label(project.config, voice) or NARRATOR) if several else None, " ".join(text for _, text in turn))
        for voice, turn in groupby(said, key=lambda line: line[0])
    )


def _sections(deck: Deck) -> list[Section]:
    project = deck.project
    voices, copies = beat_voice_names(project.config), cold_open_sources(project)
    specs = {spec.id: spec for spec in project.config.scenes}
    sections: list[Section] = []
    chapter = None
    for slide in deck.slides:
        if slide.beats and all(beat.id in copies for beat in slide.beats):   # said again in its place
            continue
        paragraphs = _paragraphs(project, slide, voices)
        is_end = slide.scene_type == "end_card"
        if is_end and not paragraphs:
            continue
        chapter_heading = None
        if slide.chapter is not None and slide.chapter != chapter:
            chapter = slide.chapter
            chapter_heading = clean_title(plain_text(chapter.title))
            sections.append(Section(slide.scene, 2, chapter_heading))
        heading = None if is_end or slide.scene_type in ("title", CHAPTER_SCENE_TYPE) else scene_title(specs[slide.scene], _HEADING_PARAMS)
        section = Section(
            slide.scene, 2 if chapter is None else 3, None if heading == chapter_heading else heading,
            None if is_end or slide.scene_type == CHAPTER_SCENE_TYPE else slide, paragraphs,
        )
        if section.heading or section.slide or section.paragraphs:
            sections.append(section)
    return sections


def read_article(deck: Deck, video_url: str | None = None, starts: Mapping[str, float] | None = None) -> Article:
    """What the page of ``deck`` (one slide per scene) says. ``starts``: when each scene starts in the
    YouTube video at ``video_url``, for the time links."""
    project = deck.project
    video = _YOUTUBE_URL.match(video_url or "")
    links = {
        scene: Link(youtube_time(start), f"https://youtu.be/{video[1]}?t={youtube_seconds(start)}")
        for scene, start in (starts or {}).items()
    } if video else {}
    scenes = project.config.scenes
    return Article(
        title=clean_title(project.config.title),
        language=project.config.language,
        video_url=video_url,
        time_links=links,
        sections=tuple(_sections(deck)),
        references=tuple(reference_line(numbered.ref) for numbered in video_references(scenes)),
        figure_credits=tuple(figure_credit_lines(scenes)),
        footage=footage_line(project),
    )


def _alt_text(slide: DeckSlide) -> str:
    """The picture's description, without the narration, which stands below it."""
    return replace(slide, beats=()).alt_text()


def _link_url(url: str) -> str:
    """``url`` for a link: what would end it in Markdown or HTML percent-encoded."""
    return quote(url, safe="%/:?#[]@!$&*+,;=~")


# ----- Markdown ----------------------------------------------------------------------------------


def _markdown_source(line: str) -> str:
    """The reference or credit ``line`` with its web addresses as links."""
    return " ".join(f"<{_link_url(word)}>" if _URL.match(word) else markdown_text(word) for word in line.split())


def article_markdown(article: Article, pictures: Mapping[str, Picture]) -> str:
    """The page as Markdown; ``pictures``: scene id -> the picture its section shows."""
    blocks = [f"# {markdown_text(article.title)}"]
    if article.video_url is not None:
        blocks.append(f"Video: <{_link_url(article.video_url)}>")
    for section in article.sections:
        if section.heading is not None:
            link = article.time_links.get(section.scene)
            time_link = f" · [{link.text}]({link.url})" if link else ""
            blocks.append("#" * section.level + f" {markdown_text(section.heading)}{time_link}")
        if section.slide is not None:
            alt = markdown_text(_alt_text(section.slide)).replace("]", "\\]")
            blocks.append(f"![{alt}]({pictures[section.scene].url})")
        blocks += [f"**{markdown_text(speaker_prefix(speaker))}** {markdown_text(text)}" if speaker else markdown_text(text)
                   for speaker, text in section.paragraphs]
    if article.references:
        blocks += ["## References", "\n".join(f"{n}. {_markdown_source(line)}" for n, line in enumerate(article.references, start=1))]
    if article.figure_credits:
        blocks += ["## Figure credits", "\n".join(f"- {_markdown_source(line)}" for line in article.figure_credits)]
    if article.footage:
        blocks.append(markdown_text(article.footage))
    return "\n\n".join(blocks) + "\n"


# ----- HTML --------------------------------------------------------------------------------------

_CSS = """\
:root { color-scheme: light dark; }
body { margin: 0; font: 1.125rem/1.6 system-ui, sans-serif; overflow-wrap: break-word; }
article { max-width: 42rem; margin: 0 auto; padding: 1.5rem 1.25rem 4rem; }
h1, h2, h3 { line-height: 1.25; text-wrap: balance; }
h1 { font-size: 2rem; }
h2 { font-size: 1.5rem; margin: 3rem 0 1rem; }
h3 { font-size: 1.2rem; margin: 2.25rem 0 0.75rem; }
h2 + h3 { margin-top: 0; }
h2 a, h3 a { font-size: 0.9rem; font-weight: normal; white-space: nowrap; }
img { display: block; width: auto; max-width: 100%; height: auto; max-height: 85vh; margin: 1.25rem auto; border-radius: 6px; }
"""


def _html_source(line: str) -> str:
    """The reference or credit ``line`` with its web addresses as links."""
    return " ".join(_html_link(Link(word, word)) if _URL.match(word) else html.escape(word) for word in line.split())


def _html_link(link: Link) -> str:
    return f'<a href="{html.escape(_link_url(link.url))}">{html.escape(link.text)}</a>'


def article_html(article: Article, pictures: Mapping[str, Picture]) -> str:
    """The page as one HTML file; ``pictures``: scene id -> the picture its section shows."""
    blocks = [f"<h1>{html.escape(article.title)}</h1>"]
    if article.video_url is not None:
        blocks.append(f"<p>Video: {_html_link(Link(article.video_url, article.video_url))}</p>")
    for section in article.sections:
        if section.heading is not None:
            link = article.time_links.get(section.scene)
            blocks.append(f"<h{section.level}>{html.escape(section.heading)}{f' {_html_link(link)}' if link else ''}</h{section.level}>")
        if section.slide is not None:
            picture = pictures[section.scene]
            blocks.append(f'<img src="{html.escape(picture.url)}" alt="{html.escape(_alt_text(section.slide))}" width="{picture.width}" height="{picture.height}">')
        blocks += [f"<p>{f'<strong>{html.escape(speaker_prefix(speaker))}</strong> ' if speaker else ''}{html.escape(text)}</p>"
                   for speaker, text in section.paragraphs]
    for heading, tag, lines in (("References", "ol", article.references), ("Figure credits", "ul", article.figure_credits)):
        if lines:
            blocks += [f"<h2>{heading}</h2>", f"<{tag}>", *(f"<li>{_html_source(line)}</li>" for line in lines), f"</{tag}>"]
    if article.footage:
        blocks.append(f"<p>{html.escape(article.footage)}</p>")
    body = "\n".join(blocks)
    direction = ' dir="rtl"' if reads_right_to_left(f"{article.title} {article.text}") else ""
    return f"""<!doctype html>
<html lang="{html.escape(article.language or 'en')}"{direction}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="{DIST_NAME} {html.escape(__version__)}">
<title>{html.escape(article.title)}</title>
<style>
{_CSS}</style>
</head>
<body>
<article>
{body}
</article>
</body>
</html>
"""


# ----- the command -------------------------------------------------------------------------------


def _format_of(page_format: ArticleFormat | None, output: Path | None) -> ArticleFormat:
    """The format asked for, else the one ``output``'s name ends in, else Markdown; :class:`VidgenError`
    when the name does not fit."""
    suffix = "" if output is None else output.suffix.lower()
    wanted: ArticleFormat = page_format or ("html" if suffix in ARTICLE_SUFFIXES["html"] else "md")
    if output is not None and suffix not in ARTICLE_SUFFIXES[wanted]:
        raise VidgenError(f"--output must be an {' or '.join(ARTICLE_SUFFIXES[wanted])} file, not {output.name}")
    return wanted


def _video_starts(project: Project) -> tuple[dict[str, float], str | None]:
    """When each scene starts in the final video, or why that is not known for sure."""
    film = final_film(project)
    problems = [check.message for check in film.checks if check.status != "ok"]
    if film.timings is None or problems:
        return {}, "; ".join(problems)
    return {scene["id"]: float(scene["start"]) for scene in film.timings["scenes"]}, None


def make_article(
    project: Project,
    *,
    page_format: ArticleFormat | None = None,
    video_url: str | None = None,
    preview: bool = True,
    output: Path | None = None,
    jobs: int = 1,
    force: bool = False,
) -> ArticleResult:
    """Render the pictures that are missing or out of date and write the article of ``project`` (loaded
    with its variant). The pictures are without ``overlays:``, whose captions repeat the text; the numbers of
    citations stay. Those of a Markdown page go to ``<name>_files/`` beside it.
    A page edited by hand is kept (:func:`~vidgen.written_texts.write_text_keeping_edits`)."""
    if project.config.audio_only:
        raise VidgenError("vidgen article: this project has no pictures (audio_only: true); `vidgen render` writes its transcript")
    page_format = _format_of(page_format, output)
    if video_url is not None:
        try:
            video_url = normal_url(video_url)
        except ValueError as exc:
            raise VidgenError(f"--video-url: {exc}") from None
    if output is not None:
        refuse_replacing_used_file(project, output)
    path = output if output is not None else article_path(project, preview, page_format)
    starts, no_time_links = _video_starts(project) if _YOUTUBE_URL.match(video_url or "") else ({}, None)
    deck = deck_frames(project, preview=preview, mode="scene", overlays=not names_overlays(project.config), jobs=jobs, force=force)
    article = read_article(deck, video_url, starts)
    files_dir = files_dir_of(path)
    pictures: dict[str, Picture] = {}
    files: dict[str, bytes] = {}
    for slide in (section.slide for section in article.sections if section.slide is not None):
        payload, width, height = encode_still(slide.still, "jpeg", DEFAULT_QUALITY)
        if page_format == "html":
            url = data_uri("image/jpeg", payload)
        else:
            name = f"{slide.scene_number:02d}-{slide.scene}.jpg"
            files[name] = payload
            url = quote(f"{files_dir.name}/{name}")
        pictures[slide.scene] = Picture(url, width, height)
    if files:
        write_files(files_dir, files, keep_unlisted=output is not None)
    write = article_html if page_format == "html" else article_markdown
    write_text_keeping_edits(project, False, path, write(article, pictures))
    return ArticleResult(path, files_dir if files else None, page_format, len(pictures), article, no_time_links, deck)
