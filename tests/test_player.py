"""`vidgen player`: the page (no render: the joined video and its timings are faked), which quizzes it asks and
where the video stops for them, the CLI; in Chromium (`slow`): a stop, the answers and the score."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from test_json_output import documented, run_json
from test_review import HOSTILE, Page, browser, joined  # noqa: F401 - browser is a fixture
from vidgen import player
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render import ffmpeg as ff

ROOT = Path(__file__).resolve().parents[1]


def quiz(scene_id: str, beats: int = 2, **params: Any) -> dict[str, Any]:
    asked = {"question": f"Which one ({scene_id})?", "options": ["Mercury", "Venus"], "answer": "Venus", "explanation": "Its air.", **params}
    return {"id": scene_id, "type": "quiz", "params": asked, "beats": [{"text": f"{scene_id} line {n}."} for n in range(1, beats + 1)]}


def config(*scenes: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    return {"title": "My lesson", "output": "lesson", "scenes": list(scenes), **overrides}


TITLE = {"id": "intro", "type": "title", "params": {"title": "Hello"}, "beats": [{"text": "Welcome here."}]}


@pytest.fixture
def film(make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Write a project whose video "was rendered": it is a file of a few bytes, or the one that is there."""

    def fake_source_video(project: Project, preview: bool, purpose: str) -> tuple[Path, dict[str, Any]]:
        video = project.output_path(preview)
        video.parent.mkdir(parents=True, exist_ok=True)
        if not video.is_file():
            video.write_bytes(b"video bytes")
        chapters = [{"title": "A  <b>", "number": "2", "scene": "intro", "start": 0.0, "end": 9.0, "index": 1, "count": 1, "card": False}]
        return video, {**joined(project, preview), "chapters": chapters if project.config.scenes[0].chapter else []}

    monkeypatch.setattr(player, "source_video", fake_source_video)
    return make_project


# ----- the quizzes ---------------------------------------------------------------------------------


def timings_of(project: Project, *beats: tuple[str, float, float]) -> dict[str, Any]:
    return {"format": {"fps": 10}, "scenes": [{"id": project.config.scenes[0].id, "beats": [{"id": b, "start": s, "end": e} for b, s, e in beats]}]}


@pytest.mark.parametrize(("beats", "stop"), [
    ([("q_b1", 1.0, 3.0), ("q_b2", 7.0, 8.0)], 3.0),      # where the line ends: before the countdown
    ([("q_b1", 1.0, 3.0), ("q_b2", 3.0, 4.0)], 2.9),      # a frame before the answer
    ([("q_b1", 1.0, 3.0), ("q_b2", 2.5, 4.0)], 2.4),      # the answer overlaps the line
    ([("q_b2", 7.0, 8.0)], None),
    ([("other", 1.0, 3.0), ("q_b1", 4.0, 5.0)], None),    # a video from before the beats got these ids
])
def test_where_the_video_stops(make_project: Callable[..., Path], beats: list[tuple[str, float, float]], stop: float | None) -> None:
    project = Project.load(make_project(config(quiz("q"))))
    quizzes = player.player_quizzes(project, timings_of(project, *beats))
    assert [(q.stop, q.resume) for q in quizzes] == ([] if stop is None else [(stop, beats[-1][1])])


def test_quizzes_of_a_cut(film: Callable[..., Path]) -> None:
    """Only the last beat of the full video gives the answer, and only after another beat it is one."""
    scenes = [quiz("whole", 3), quiz("no_middle", 3), quiz("no_answer", 3), quiz("only_answer", 3)]
    kept: list[Any] = ["whole", {"scene": "no_middle", "beats": ["no_middle_b1", "no_middle_b3"]},
                       {"scene": "no_answer", "beats": ["no_answer_b1", "no_answer_b2"]}, {"scene": "only_answer", "beats": ["only_answer_b3"]}]
    project = Project.load(film(config(*scenes, variants={"short": {"cut": {"scenes": kept}}})), "short")
    timings = joined(project)
    assert [q.question for q in player.player_quizzes(project, timings)] == ["Which one (whole)?", "Which one (no_middle)?"]
    starts = [scene["beats"][-1]["start"] for scene in timings["scenes"][:2]]
    assert [q.resume for q in player.player_quizzes(project, timings)] == starts


# ----- the page ------------------------------------------------------------------------------------


def test_page(film: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    silent = {"id": "s_pause", "type": "text_card", "params": {"text": "Breathe"}, "duration": 2}
    root = film(config({**TITLE, "chapter": "A"}, silent, quiz("check", options=["`a`", "b\nc"], answer=1, explanation="Its air is $x^2$ **thick**."), language="pt"))
    code, doc, _ = run_json(["player", str(root), "--preview", "--json"], capsys)
    path = root / "exports" / "lesson_preview_player.html"
    assert code == 0 and doc["path"] == str(path.resolve()) and doc["bytes"] == path.stat().st_size and not doc["embedded"]
    assert (doc["scenes"], doc["beats"], doc["chapters"], doc["quizzes"]) == (3, 3, 1, 1)
    documented(*doc)
    page = Page(path)
    assert page.all("video")[0]["src"] == "../output/lesson_preview.mp4"
    assert page.data["lines"] == [0.5, 2.5, 5.0, 7.0]   # one for each line listed, the scene without narration too
    assert len([b for b in page.all("button") if b.get("class") == "beat"]) == 4
    assert page.data["quizzes"] == [{   # without the marks: a button is plain text
        "question": "Which one (check)?", "options": ["a", "b c"], "answer": 0, "explanation": "Its air is x² thick.", "stop": 6.8, "resume": 7.0,
    }]
    assert "2 · A <b>" in "".join(page.texts["span"]) and page.texts["h3"] == ["Hello", "Which one (check)?"]
    assert "s_pause" not in path.read_text(encoding="utf-8")   # a viewer does not know the scenes' ids
    assert not [url for tag, attrs in page.tags for url in (attrs.get("src"), attrs.get("href")) if url and url.startswith("http")]


def test_a_video_without_a_quiz_or_chapters(film: Callable[..., Path]) -> None:
    result = player.make_player_page(Project.load(film(config(TITLE))), embed=True)
    page = Page(result.path)
    assert (result.quizzes, result.chapters, result.embedded) == (0, 0, True) and not page.all("nav")
    assert page.all("video")[0]["src"] == "data:video/mp4;base64,dmlkZW8gYnl0ZXM="
    assert "hidden" in next(s for s in page.all("section") if s.get("id") == "quiz")


def test_hostile_text_stays_text(film: Callable[..., Path]) -> None:
    check = quiz("q", question=HOSTILE, options=[HOSTILE, "b"], answer=1, explanation=HOSTILE)
    path = player.make_player_page(Project.load(film(config(check, title=HOSTILE)))).path
    page = Page(path)
    assert not page.all("img") and len(page.all("script")) == 2 and path.read_text(encoding="utf-8").count("</script>") == 2
    assert page.data["quizzes"][0]["options"][0] == HOSTILE
    script = (player._ASSETS / "player.js").read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", script)


def test_refusals(film: Callable[..., Path], tmp_path: Path) -> None:
    root = film(config(TITLE))
    (root / "page.html").write_text("mine", encoding="utf-8")
    project = Project.load(film(config({"id": "c", "type": "code", "params": {"file": "page.html"}, "duration": 2})))
    with pytest.raises(VidgenError, match="page.html is a file this project uses"):
        player.make_player_page(project, output=root / "page.html")
    with pytest.raises(VidgenError, match="must be an .html file"):
        player.make_player_page(project, output=tmp_path / "page.txt")
    with pytest.raises(VidgenError, match="renders only sound"):
        player.make_player_page(Project.load(film(config(TITLE, audio_only=True))))


def test_page_files_are_package_data() -> None:
    assert '"data/player/*"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert {p.name for p in player._ASSETS.iterdir()} == {"player.css", "player.js"}


# ----- in a browser --------------------------------------------------------------------------------


@pytest.fixture
def lesson(film: Callable[..., Path], browser: Any) -> Any:  # noqa: F811 - the fixture
    """The page of two quizzes in a row, open: the first asks at 2.3 s and answers at 2.5 s, the second at 6.8 s and 7 s."""
    project = Project.load(film(config(quiz("one"), quiz("two"))))
    video = project.output_path()   # WebM inside: Playwright's Chromium may not play H.264
    video.parent.mkdir(parents=True)
    source = ["-f", "lavfi", "-i", "color=gray:s=160x90:r=5:d=9"]
    subprocess.run([ff.find_ffmpeg(), "-v", "error", *source, "-c:v", "libvpx", "-g", "5", "-f", "webm", str(video)], check=True, capture_output=True)
    page = browser.new_page()
    page.goto(player.make_player_page(project).path.as_uri())
    page.wait_for_function("document.getElementById('video').readyState >= 2")
    return page


def video_time(page: Any) -> float:
    return page.evaluate("document.getElementById('video').currentTime")


def play(page: Any, start: float, rate: float = 2) -> None:
    page.evaluate("([start, rate]) => { const v = document.getElementById('video'); v.currentTime = start; v.playbackRate = rate; return v.play(); }", [start, rate])


@pytest.mark.slow
def test_stop_answer_continue_and_score(lesson: Any) -> None:
    play(lesson, 1.5)
    lesson.locator("#ask").wait_for()
    assert 2.3 <= video_time(lesson) < 2.5 and lesson.evaluate("document.activeElement.id") == "question"
    assert "one line 1." in lesson.locator(".beat[aria-current]").inner_text()
    lesson.get_by_role("button", name="Venus").click()
    assert lesson.locator("#result").inner_text().split() == ["Right.", "Its", "air."] and "Your answer" in lesson.locator(".right").inner_text()
    lesson.locator("#continue").click()
    lesson.get_by_text("Question 2 of 2").wait_for()
    assert 6.8 <= video_time(lesson) < 7
    play(lesson, 6.8)   # without an answer: the video goes on
    lesson.locator("#start-over").wait_for()
    assert lesson.locator("#result").inner_text() == "1 of 2 right, 1 not answered"
    lesson.locator("#start-over").click()
    lesson.get_by_text("Question 1 of 2").wait_for()   # its answer is forgotten
    lesson.get_by_role("button", name="Mercury").click()
    assert lesson.locator("#result").inner_text().startswith("Not right. The answer is B: Venus")


@pytest.mark.slow
def test_a_seek_over_a_question_does_not_stop(lesson: Any) -> None:
    play(lesson, 1.5, rate=1)
    lesson.wait_for_function("document.getElementById('video').currentTime > 1.6")
    play(lesson, 2.6)
    lesson.wait_for_function("document.getElementById('video').currentTime > 3.2")
    assert not lesson.locator("#ask").is_visible()
    lesson.locator(".beat").first.click()   # back before the question: it is asked, and closed by going elsewhere
    lesson.locator("#ask").wait_for()
    lesson.locator(".beat").nth(2).click()
    lesson.locator("#ask").wait_for(state="hidden")
    lesson.locator("#search").fill("TWO  line")
    assert lesson.locator("#found").inner_text() == "2 lines" and lesson.locator(".beat:visible").count() == 2
