"""`vidgen review`: the page (no render: the joined video and its timings are faked), the notes file
and what each note is about now, the CLI and the MCP tool."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterator
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from test_json_output import documented, run_json
from vidgen import review
from vidgen.animatic import AnimaticResult, animatic_dir
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.project import Project

ROOT = Path(__file__).resolve().parents[1]
HOSTILE = "</script><img src=x onerror=alert(1)> & \"quotes\""


def config(**overrides: Any) -> dict[str, Any]:
    return {
        "title": "My film",
        "output": "film",
        "scenes": [
            {"id": "intro", "type": "title", "params": {"title": "Hello"}, "beats": [{"text": "Welcome here."}, {"text": "Second line."}]},
            {"id": "pause", "type": "text_card", "params": {"text": "Breathe"}, "duration": 2},
        ],
        "variants": {"pt": {"language": "pt"}},
        **overrides,
    }


def joined(project: Project, preview: bool = False, folder: Path | None = None) -> dict[str, Any]:
    """The combined timings of a join of ``project`` with beats of 2 s, half a second into their scene, written to build/ (``folder``)."""
    scenes, start = [], 0.0
    for spec in project.config.scenes:
        beats = [{"id": b.id, "start": start + 0.5 + 2 * j, "end": start + 2.5 + 2 * j, "text": b.text} for j, b in enumerate(spec.beats)]
        duration = 0.5 + 2 * len(beats) if beats else 2.0
        scenes.append({"id": spec.id, "type": spec.type, "start": start, "duration": duration, "beats": beats})
        start += duration
    timings = {"format": {"width": 160, "height": 90, "fps": 5}, "duration": start, "scenes": scenes}
    file = (folder or project.render_dir(preview)) / "timings.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({**timings, "config": project.config_file.name}), encoding="utf-8")
    return timings


@pytest.fixture
def film(make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Write a project whose video "was rendered": ``output/<name>.mp4`` holds a few bytes, and so does its animatic."""

    def make(data: dict[str, Any] | None = None, folder: str = "proj") -> Path:
        return make_project(data or config(), folder=folder)

    def fake_source_video(project: Project, preview: bool) -> tuple[Path, dict[str, Any]]:
        video = project.output_path(preview)
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"video bytes")
        return video, joined(project, preview)

    def fake_animatic(project: Project, jobs: int) -> AnimaticResult:
        video = project.animatic_path()
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"stills")
        return AnimaticResult(
            video, 6.5, project.render_format(True), True, True, warnings=[("intro", f"jobs {jobs}")], timings=joined(project, folder=animatic_dir(project)),
        )

    monkeypatch.setattr(review, "source_video", fake_source_video)
    monkeypatch.setattr(review, "make_animatic", fake_animatic)
    return make


class Page(HTMLParser):
    """The tags of a page with their attributes, and the text of its elements by tag."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.texts: dict[str, list[str]] = {}
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data: str) -> None:
        if self.tags:
            self.texts.setdefault(self.tags[-1][0], []).append(data)

    def all(self, tag: str) -> list[dict[str, str | None]]:
        return [attrs for name, attrs in self.tags if name == tag]

    @property
    def data(self) -> dict[str, Any]:
        return json.loads(self.texts["script"][0])


# ----- the page ------------------------------------------------------------------------------------


def test_page_links_the_video_and_lists_the_beats(film: Callable[..., Path]) -> None:
    root = film(config(output="my film #1 50%"))
    result = review.make_review_page(Project.load(root))
    assert result.path == root / "exports" / "my film #1 50%_review.html" and result.path.stat().st_size == result.bytes
    assert (result.scenes, result.beats, result.duration, result.embedded) == (2, 2, 6.5, False)
    page = Page(result.path)
    assert page.all("video")[0]["src"] == "../output/my%20film%20%231%2050%25.mp4"
    rows = [(b["data-scene"], b["data-beat"]) for b in page.all("button") if b.get("class") == "beat"]
    assert rows == [("0", "0"), ("0", "1"), ("1", "-1")]   # the scene without beats is one row
    assert page.data["scenes"][0]["name"] == "Hello" and page.data["file"] == "my film #1 50%_notes.json"
    assert page.data["scenes"][0]["beats"][1] == {"id": "intro_b2", "start": 2.5, "text": "Second line."}


def test_page_of_an_animatic(film: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    root = film()
    code, doc, _ = run_json(["review", str(root), "--variant", "pt", "--animatic", "--jobs", "2", "--json"], capsys)
    path = root / "exports" / "film_pt_animatic_review.html"
    assert code == 0 and doc["path"] == str(path.resolve()) and doc["source"].endswith("film_pt_animatic.mp4")
    assert (doc["animatic"], doc["preview"], doc["warnings"]) == (True, False, [{"scene": "intro", "message": "jobs 2"}])
    page = Page(path)
    assert (page.data["animatic"], page.data["preview"], page.data["file"]) == (True, False, "film_pt_animatic_notes.json")
    assert [area["id"] for area in page.all("textarea")] == ["editor-text", "editor-words", "copy-text"]
    documented(*doc)
    of_video = Page(review.make_review_page(Project.load(root)).path)
    assert not of_video.data["animatic"] and "editor-words" not in [area["id"] for area in of_video.all("textarea")]


def test_link_to_another_windows_drive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_relative_path(*_: Any) -> str:
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr(review.os.path, "relpath", no_relative_path)
    link = review.video_link(tmp_path / "a #b.mp4", tmp_path / "page.html")
    assert link.startswith("file:///") and link.endswith("/a%20%23b.mp4")


def test_hostile_text_stays_text(film: Callable[..., Path]) -> None:
    scenes = [{"id": "a", "type": "title", "params": {"title": HOSTILE}, "beats": [{"text": HOSTILE}]}]
    path = review.make_review_page(Project.load(film(config(title=HOSTILE, scenes=scenes)))).path
    page = Page(path)
    assert not page.all("img") and len(page.all("script")) == 2 and path.read_text(encoding="utf-8").count("</script>") == 2
    assert page.data["title"] == HOSTILE and page.data["scenes"][0]["beats"][0]["text"] == HOSTILE
    script = (review._ASSETS / "review.js").read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", script)


def test_embed_puts_the_video_into_the_page(film: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(review, "LARGE_PAGE_BYTES", 1000)
    result = review.make_review_page(Project.load(film()), preview=True, embed=True)
    assert result.embedded and result.path.name == "film_preview_review.html"
    assert Page(result.path).all("video")[0]["src"] == "data:video/mp4;base64,dmlkZW8gYnl0ZXM="
    assert "film_preview_review.html is" in caplog.text


def test_refuses_to_replace_a_file_the_project_uses(film: Callable[..., Path], tmp_path: Path) -> None:
    names = ["exports/film_review.html", "page.html"]
    root = film(config(scenes=[{"id": f"s{k}", "type": "code", "params": {"file": name}, "duration": 2} for k, name in enumerate(names)]))
    used = [root / "exports" / "film_review.html", root / "page.html"]
    used[0].parent.mkdir()
    for path in used:
        path.write_text("mine", encoding="utf-8")
    project = Project.load(root)
    with pytest.raises(VidgenError, match="page.html is a file this project uses"):
        review.make_review_page(project, output=used[1])
    with pytest.raises(VidgenError, match="must be an .html file"):
        review.make_review_page(project, output=tmp_path / "page.txt")
    with pytest.raises(VidgenError, match="film_review.html is a file this project uses"):
        review.make_review_page(project)
    assert [path.read_text(encoding="utf-8") for path in used] == ["mine", "mine"]
    assert review.make_review_page(project, output=tmp_path / "new" / "page.htm").path.is_file()


@pytest.fixture
def browser() -> Iterator[Any]:
    sync_api = pytest.importorskip("playwright.sync_api")
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers")
    with sync_api.sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except Exception as exc:  # noqa: BLE001 - no browser installed
            pytest.skip(f"no Chromium for Playwright: {exc}")
        yield chromium
        chromium.close()


@pytest.mark.slow
def test_a_page_open_twice_loses_no_note(film: Callable[..., Path], browser: Any) -> None:
    url = review.make_review_page(Project.load(film())).path.as_uri()
    context = browser.new_context()
    first, second = context.new_page(), context.new_page()
    for page in (first, second):
        page.goto(url)

    def write(page: Any, text: str) -> None:
        page.locator("#editor-text").fill(text)
        page.locator("#editor button[type=submit]").click()

    first.locator("#add").click()
    write(first, "one")
    second.locator(".note").wait_for()
    second.get_by_text("Edit", exact=True).click()   # open while the other page writes
    first.locator("#add").click()
    write(first, "two")
    second.locator(".note").wait_for()
    write(second, "one, edited")
    first.get_by_text("one, edited").wait_for()
    first.reload()
    assert sorted(first.locator(".note-text").all_inner_texts()) == ["one, edited", "two"]


@pytest.mark.slow
def test_new_words_from_the_page_to_the_yaml(film: Callable[..., Path], browser: Any, tmp_path: Path) -> None:
    root = film()
    page = browser.new_page()
    page.goto(review.make_review_page(Project.load(root), animatic=True).path.as_uri())
    words, save = page.locator("#editor-words"), page.locator("#editor button[type=submit]")

    def add_note(row: int) -> None:
        page.locator(".beat").nth(row).evaluate("(row) => row.click()")
        page.locator("#add").click()

    page.evaluate("Object.defineProperty(document.getElementById('video'), 'currentTime', {writable: true, value: 0})")   # the faked video cannot seek
    add_note(2)
    assert words.is_hidden()   # no narration
    page.locator("#cancel").click()
    add_note(0)
    assert words.input_value() == "Welcome here."
    save.click()
    assert words.is_visible()   # neither a note nor new words: not saved
    words.fill("Come\n in!")
    save.click()
    add_note(0)
    assert words.is_disabled() and words.input_value() == "Come in!"   # one note changes them
    page.locator("#editor-text").fill("Slower")
    save.click()
    page.reload()
    assert page.locator(".note-words").all_inner_texts() == ["New words: \u201cCome in!\u201d"]
    with page.expect_download() as download:
        page.locator("#download").click()
    file = tmp_path / "notes.json"
    download.value.save_as(file)
    notes = review.read_notes(file)
    assert notes.animatic and [(n.beat, n.text, n.new_text, n.beat_text) for n in notes.notes] == [
        ("intro_b1", "", "Come in!", "Welcome here."), ("intro_b1", "Slower", None, "Welcome here."),
    ]
    assert main(["review", str(root), "--notes", str(file), "--apply"]) == 0
    assert [beat.text for _, beat in Project.load(root).beats()] == ["Come in!", "Second line."]

    # the next review: the words written are no reason to lock the beat, and words taken back are not handed over
    review.make_review_page(Project.load(root), animatic=True)
    page.reload()
    page.evaluate("Object.defineProperty(document.getElementById('video'), 'currentTime', {writable: true, value: 0})")
    add_note(0)
    assert words.is_enabled() and words.input_value() == "Come in!"
    words.fill("Hello!")
    save.click()
    page.locator(".note", has_text="Hello!").get_by_text("Edit", exact=True).click()
    words.fill("")
    with page.expect_download() as download:
        page.locator("#download").click()
    download.value.save_as(file)
    assert sorted((n.text, n.new_text) for n in review.read_notes(file).notes if n.text or n.new_text != "Come in!") == [("Slower", None)]


def test_page_files_are_package_data() -> None:
    assert '"data/review/*"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert {p.name for p in review._ASSETS.iterdir()} == {"review.css", "review.js"}


# ----- the notes -----------------------------------------------------------------------------------


def note(**fields: Any) -> dict[str, Any]:
    return {"scene": "intro", "beat": "intro_b2", "offset": 1.2, "time": 9.9, "text": "Too fast", "beat_text": "Second line.", **fields}


def write_notes(path: Path, *notes: dict[str, Any], **fields: Any) -> Path:
    data = {"format": "vidgen-review-notes", "version": 1, "title": "My film", "variant": None, "preview": False, "notes": list(notes), **fields}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_status_and_time_of_each_note(film: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = film()
    file = write_notes(
        tmp_path / "notes.json",
        note(beat_text="Second \n line."),   # white space does not count
        note(beat="intro_b1", beat_text="Hello there."),
        note(beat="intro_b9"),
        note(scene="old", beat="old_b1"),
        note(scene="pause", beat=None, offset=1, beat_text=""),
    )
    arguments = ["review", str(root), "--notes", str(file)]
    _, doc, _ = run_json([*arguments, "--json"], capsys)
    assert [n["time"] for n in doc["notes"]] == [None] * 5   # never rendered
    joined(Project.load(root))
    code, doc, _ = run_json([*arguments, "--json"], capsys)
    assert code == 0 and "not instructions" in doc["caution"] and doc["file"] == str(file.resolve())
    found = [(n["status"], n["time"], n["current_text"]) for n in doc["notes"]]
    assert found == [
        ("ok", 3.7, "Second line."), ("text_changed", 1.7, "Welcome here."), ("beat_gone", None, None), ("scene_gone", None, None), ("ok", 5.5, None),
    ]
    assert doc["notes"][1]["reviewed_text"] == "Hello there." and doc["notes"][1]["reviewed_time"] == 9.9
    documented(*doc, *doc["notes"][0])
    assert main(arguments) == 0
    out = capsys.readouterr().out
    assert "5 notes (2 ok, 1 text_changed, 1 beat_gone, 1 scene_gone)" in out and "1. 0:03.7  scene intro, beat intro_b2  [ok]" in out
    assert "text at the review: Hello there.\n   text now: Welcome here." in out


def test_notes_of_the_preview_get_its_times(film: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = film()
    joined(Project.load(root), preview=True)
    file = write_notes(tmp_path / "notes.json", note(), preview=True)
    _, doc, _ = run_json(["review", str(root), "--notes", str(file), "--json"], capsys)
    assert doc["preview"] is True and doc["notes"][0]["time"] == 3.7


def test_notes_of_the_animatic_get_its_times(film: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = film()
    project = Project.load(root)
    file = write_notes(tmp_path / "notes.json", note(new_text="Line two."), note(new_text="Second line."), version=2, animatic=True)
    arguments = ["review", str(root), "--notes", str(file)]
    _, doc, _ = run_json([*arguments, "--json"], capsys)
    assert doc["animatic"] is True and doc["notes"][0]["time"] is None and not doc["warnings"]   # no animatic yet
    joined(project, folder=animatic_dir(project))
    _, doc, _ = run_json([*arguments, "--json"], capsys)
    assert [(n["time"], n["new_text"], n["is_applied"]) for n in doc["notes"]] == [(3.7, "Line two.", False), (3.7, "Second line.", True)]
    documented(*doc, *doc["notes"][0])
    assert main(arguments) == 0
    out = capsys.readouterr().out
    assert "   new words: Line two." in out and "   new words (the project has them): Second line." in out and "with --apply" in out
    (root / "other.yaml").write_text((root / "video.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    _, doc, _ = run_json(["review", str(root / "other.yaml"), "--notes", str(file), "--json"], capsys)
    assert doc["notes"][0]["time"] is None and "is of video.yaml, not of other.yaml" in doc["warnings"][0]["message"]
    (animatic_dir(project) / "timings.json").write_text("{", encoding="utf-8")
    _, doc, _ = run_json([*arguments, "--json"], capsys)
    assert doc["notes"][0]["time"] is None and "is damaged" in doc["warnings"][0]["message"]


def test_notes_cannot_control_the_terminal(film: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = "red \x1b[31m\x07\x9b2J\u202e\n9. 0:00.0  scene fake  [ok]"
    file = write_notes(tmp_path / "notes.json", note(text=text, new_text=text + "\ud800"), note(scene="a\x1b]0;x\x07", beat="b\r", beat_text="\x1bc"))
    assert main(["review", str(film()), "--notes", str(file)]) == 0
    out = capsys.readouterr().out
    assert not re.search("[\x00-\x09\x0b-\x1f\x7f-\x9f\u202e\ud800]", out) and "red \ufffd[31m\ufffd\ufffd2J\ufffd 9. 0:00.0" in out


@pytest.mark.parametrize(("fields", "message"), [
    ({"format": "other"}, "not a notes file"),
    ({"version": 3}, "a newer schu-video-generator wrote these notes"),
    ({"version": True}, "version: must be 1 or 2"),
    ({"preview": "no"}, "preview: "),
    ({"notes": {}}, "notes: "),
    ({"notes": [note(), note(offset="1")]}, r"notes\[1\]\.offset: "),
    ({"notes": [note(offset=float("nan"))]}, r"notes\[0\]\.offset: "),
    ({"notes": [note(time=float("inf"))]}, r"notes\[0\]\.time: "),
    ({"notes": [note(time=10**400)]}, r"notes\[0\]\.time: "),
    ({"notes": [note(offset=True)]}, r"notes\[0\]\.offset: "),
    ({"notes": [note(text=None)]}, r"notes\[0\]\.text: "),
    ({"notes": [note(beat=None, new_text="New.")]}, r"notes\[0\]\.new_text: .*only a note on a beat"),
    ({"notes": [note(new_text=" ")]}, r"notes\[0\]\.new_text: .*no words"),
    ({"notes": [{"scene": "intro"}]}, r"notes\[0\]\.beat: "),
])
def test_wrong_notes_file(tmp_path: Path, fields: dict[str, Any], message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        review.read_notes(write_notes(tmp_path / "notes.json", **fields))


def test_unreadable_notes_file(tmp_path: Path) -> None:
    with pytest.raises(VidgenError, match="cannot read the file"):
        review.read_notes(tmp_path / "gone.json")
    broken = tmp_path / "broken.json"
    for text in ("{", "[" * 100_000):
        broken.write_text(text, encoding="utf-8")
        with pytest.raises(VidgenError, match="not a JSON file"):
            review.read_notes(broken)
    broken.write_text("[]", encoding="utf-8")
    with pytest.raises(VidgenError, match="not a notes file"):
        review.read_notes(broken)


def test_notes_of_another_variant_and_page_options(film: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = str(film())
    of_variant, of_base = write_notes(tmp_path / "pt.json", note(), variant="pt"), write_notes(tmp_path / "base.json", note())
    assert main(["review", root, "--notes", str(of_variant)]) == 1 and "add --variant pt" in capsys.readouterr().err
    assert main(["review", root, "--notes", str(of_base), "--variant", "pt"]) == 1 and "leave out --variant" in capsys.readouterr().err
    assert main(["review", root, "--notes", str(of_variant), "--variant", "pt"]) == 0
    assert main(["review", root, "--notes", str(of_base), "--embed", "--output", "x.html"]) == 1
    assert "--embed, --output: only for writing the page" in capsys.readouterr().err
    of_animatic = str(write_notes(tmp_path / "animatic.json", note(), animatic=True))
    assert main(["review", root, "--notes", of_animatic, "--preview"]) == 1 and "about the animatic" in capsys.readouterr().err
    assert main(["review", root, "--notes", of_animatic, "--animatic"]) == 1 and "--animatic: only for writing" in capsys.readouterr().err
    assert main(["review", root, "--apply"]) == 1 and "--apply: only with --notes" in capsys.readouterr().err
    assert main(["review", root, "--jobs", "2"]) == 1 and "--jobs: only with --animatic" in capsys.readouterr().err
    assert main(["review", root, "--animatic", "--preview"]) == 2


# ----- the command and the tool --------------------------------------------------------------------


def test_review_json(film: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = film()
    page = tmp_path / "page.html"
    code, doc, _ = run_json(["review", str(root), "--variant", "pt", "--output", str(page), "--json"], capsys)
    assert code == 0 and doc["path"] == str(page.resolve()) and doc["bytes"] == page.stat().st_size
    assert doc["source"] == str((root / "output" / "film_pt.mp4").resolve()) and Page(page).data["variant"] == "pt"
    assert (doc["variant"], doc["preview"], doc["embedded"], doc["scenes"], doc["beats"]) == ("pt", False, False, 2, 2)
    documented(*doc)


def test_mcp_tool_stays_inside_the_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        return mcp_server.CommandRun(0, {"ok": True}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        await server.call_tool("review", {"embed": True, "output": "a.html"})
        await server.call_tool("review", {"notes": "n.json", "apply": True})
        await server.call_tool("review", {"animatic": True, "jobs": "auto"})
        for outside in ({"output": "../a.html"}, {"notes": "../n.json"}):
            with pytest.raises(Exception, match="outside the folder"):
                await server.call_tool("review", outside)

    anyio.run(body)
    root = tmp_path.resolve()
    assert ran == [
        ["review", str(root), "--embed", f"--output={root / 'a.html'}", "--json"],
        ["review", str(root), f"--notes={root / 'n.json'}", "--apply", "--json"],
        ["review", str(root), "--animatic", "--jobs=auto", "--json"],
    ]
