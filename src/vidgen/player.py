"""``vidgen player``: the rendered video as an interactive page for its viewers.

:func:`make_player_page` writes one HTML page (styles and script in ``vidgen/data/player/``) that works
offline: the video, its chapters, the narration as a transcript to search, and a stop at each ``quiz``
scene whose question the viewer answers with buttons below the video.
"""

from __future__ import annotations

import html
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from vidgen import DIST_NAME, __version__
from vidgen.chapter_export import chapter_from_json, clean_title, youtube_time
from vidgen.config import SceneConfig
from vidgen.deck import scene_title
from vidgen.errors import VidgenError
from vidgen.export import source_video
from vidgen.fileio import write_bytes_atomic
from vidgen.inline_marks import plain_text
from vidgen.project import Project
from vidgen.review import page_to_write, script_html, video_link
from vidgen.slides import LARGE_PAGE_BYTES, data_uri

log = logging.getLogger("vidgen")

#: The params a scene's heading in the transcript comes from.
_HEADING_PARAMS = ("title", "heading", "question")
_ASSETS = Path(__file__).resolve().parent / "data" / "player"


@dataclass(frozen=True)
class PlayerQuiz:
    """A question the page asks: its texts on one line each, without marks (a formula as readable characters), ``answer`` the
    0-based index of the right option, ``stop`` where the video waits for the viewer (seconds) and ``resume`` where it gives the answer."""

    question: str
    options: tuple[str, ...]
    answer: int
    explanation: str
    stop: float
    resume: float


@dataclass(frozen=True)
class PlayerPage:
    """What :func:`make_player_page` wrote: the page, the video it plays (``embedded`` in it or linked), and
    how many scenes, beats, chapters and quizzes it has."""

    path: Path
    bytes: int
    video: Path
    embedded: bool
    duration: float
    scenes: int
    beats: int
    chapters: int
    quizzes: int


def player_path(project: Project, preview: bool) -> Path:
    """The default page: ``exports/<output>[_<variant>][_preview]_player.html``."""
    return project.exports_dir / f"{project.export_stem(preview)}_player.html"


# ----- the quizzes -------------------------------------------------------------------------------


def _answer_beat(spec: SceneConfig) -> str | None:
    """The id of the beat of a ``quiz`` scene that gives the answer: the last one of the full video;
    ``None`` when a cut leaves it out."""
    kept = range(len(spec.beats)) if spec.cut_places is None else spec.cut_places.kept
    return next((beat.id for beat, place in zip(spec.beats, kept) if place == spec.full_beats - 1), None)


def player_quizzes(project: Project, timings: dict[str, Any]) -> list[PlayerQuiz]:
    """The questions of the video ``timings`` describe: of each ``quiz`` scene with its answer beat and a beat
    before that. The video stops where the line before the answer ends, a frame before the answer beat at the latest."""
    specs = {spec.id: spec for spec in project.config.scenes if spec.type == "quiz"}
    if not specs:
        return []
    from vidgen.scenes.quiz import Quiz   # loads Manim

    frame = 1 / float(timings["format"]["fps"])
    quizzes = []
    for scene in timings["scenes"]:
        spec = specs.get(scene["id"])
        if spec is None:
            continue
        answer_beat, beats = _answer_beat(spec), scene["beats"]
        place = next((i for i, beat in enumerate(beats) if beat["id"] == answer_beat), 0)
        if place == 0:   # not in the video, or without a question before it
            continue
        params: Any = Quiz.parse_params(spec.params, spec.id)
        question, explanation, *options = (clean_title(plain_text(text)) for text in (params.question, params.explanation, *params.options))
        resume = float(beats[place]["start"])
        quizzes.append(PlayerQuiz(
            question, tuple(options), params.answer_index(), explanation, round(min(float(beats[place - 1]["end"]), resume - frame), 6), resume,
        ))
    return quizzes


# ----- the page ----------------------------------------------------------------------------------


def _chapters(timings: dict[str, Any]) -> list[tuple[float, str]]:
    """When each chapter of the video starts, and its number and title."""
    chapters = [chapter_from_json(chapter) for chapter in timings.get("chapters", [])]
    return [
        (chapter.start, clean_title(chapter.title if chapter.number is None else f"{chapter.number} · {chapter.title}"))
        for chapter in chapters
    ]


def _chapters_html(chapters: list[tuple[float, str]], lang: str) -> str:
    """The chapters as buttons; nothing when there are none."""
    if not chapters:
        return ""
    rows = "".join(
        f'<li><button class="chapter" type="button" data-start="{start}"><span class="time">{youtube_time(start)}</span>'
        f'<span class="words" dir="auto"{lang}>{html.escape(title)}</span></button></li>'
        for start, title in chapters
    )
    return f'<nav class="chapters" aria-labelledby="chapters-title">\n<h2 id="chapters-title">Chapters</h2>\n<ol>{rows}</ol>\n</nav>\n'


def player_html(project: Project, timings: dict[str, Any], quizzes: list[PlayerQuiz], video_url: str) -> str:
    """The page that plays ``video_url`` (a link or a ``data:`` URI), the video ``timings`` describe."""
    config = project.config
    title = clean_title(config.title)
    lang = f' lang="{html.escape(config.language)}"' if config.language else ""
    headings = {spec.id: scene_title(spec, _HEADING_PARAMS) or "" for spec in config.scenes}
    scenes = timings["scenes"]
    data = {
        "lang": config.language or "",
        "lines": [line["start"] for scene in scenes for line in scene["beats"] or [scene]],   # as script_html lists them
        "quizzes": [asdict(quiz) for quiz in quizzes],
    }
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    fmt = timings["format"]
    stops = f'<p class="hint" id="hint">The video stops for {len(quizzes)} question{"s" if len(quizzes) > 1 else ""}. You answer here.</p>\n' if quizzes else ""
    css = (_ASSETS / "player.css").read_text(encoding="utf-8")
    script = (_ASSETS / "player.js").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="{DIST_NAME} {html.escape(__version__)}">
<title>{html.escape(title)}</title>
<style>
{css}</style>
</head>
<body>
<header><h1 dir="auto"{lang}>{html.escape(title)}</h1></header>
<main>
<div class="stage">
<div class="player">
<video id="video" controls playsinline preload="metadata" style="aspect-ratio: {int(fmt["width"])} / {int(fmt["height"])}" src="{video_url}"></video>
<p class="problem" id="video-problem" role="alert" hidden>The video does not play. If this page was moved or sent to you, ask for a page with the video inside it (vidgen player --embed).</p>
</div>
<section class="quiz" id="quiz" aria-label="Questions"{"" if quizzes else " hidden"}>
{stops}<div id="ask" hidden>
<p class="hint" id="count"></p>
<h2 id="question" tabindex="-1" dir="auto"{lang}></h2>
<div id="options" role="group" aria-labelledby="question"></div>
</div>
<div id="result" role="status"></div>
<button class="primary" id="continue" type="button" hidden>Continue</button>
<button class="primary" id="start-over" type="button" hidden>Start over</button>
</section>
</div>
<div class="side">
{_chapters_html(_chapters(timings), lang)}<section class="transcript" aria-labelledby="transcript-title">
<h2 id="transcript-title">Transcript</h2>
<input id="search" type="search" placeholder="Search" aria-label="Search the transcript" autocomplete="off">
<p class="hint" id="found" role="status"></p>
<div class="script" id="script"{lang}>
{script_html(timings, [headings.get(scene["id"], "") for scene in scenes], youtube_time)}
</div>
</section>
</div>
</main>
<script type="application/json" id="player-data">{payload}</script>
<script>
{script}</script>
</body>
</html>
"""


def make_player_page(project: Project, preview: bool = False, embed: bool = False, output: Path | None = None) -> PlayerPage:
    """Write the player page of the rendered video to ``output`` (default :func:`player_path`); ``embed`` puts
    the video into the page instead of linking to it."""
    if project.config.audio_only:
        raise VidgenError("vidgen player: this project renders only sound (audio_only: true), so there is no video to play")
    path = page_to_write(project, player_path(project, preview), output)
    video, timings = source_video(project, preview, "play")
    quizzes = player_quizzes(project, timings)
    video_url = data_uri("video/mp4", video.read_bytes()) if embed else video_link(video, path)
    page = player_html(project, timings, quizzes, video_url).encode("utf-8")
    write_bytes_atomic(path, page)
    if len(page) > LARGE_PAGE_BYTES:
        log.warning("player: %s is %.0f MB; a browser may be slow to open it: try --preview, or leave out --embed", path.name, len(page) / 1e6)
    return PlayerPage(
        path=path,
        bytes=len(page),
        video=video,
        embedded=embed,
        duration=float(timings["duration"]),
        scenes=len(timings["scenes"]),
        beats=sum(len(scene["beats"]) for scene in timings["scenes"]),
        chapters=len(timings.get("chapters", [])),
        quizzes=len(quizzes),
    )


__all__ = ["PlayerPage", "PlayerQuiz", "make_player_page", "player_html", "player_path", "player_quizzes"]
