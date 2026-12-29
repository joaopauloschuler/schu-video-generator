"""``split: true`` on a ``web`` scene: several browsers draw one clip. Cheap: how the frames are
shared out, the threads, the join check, the joined clip against the one written in one go, the
record, and which scenes ``vidgen render`` gives all its jobs. In Chromium (``slow``): two browsers
give the pixels of one, and a page that counts its frames is refused."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from vidgen.browser.frames_clip import join_frames_clips, write_frames_clip
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render import pipeline
from vidgen.scenes.space import Space
from vidgen.scenes.web import Web
from vidgen.web import clip as web_clip
from vidgen.web.split import PartsState, is_other_picture, part_ranges, run_parts

from conftest import minimal_config
from test_scene_web import _chromium_or_skip

SIZE = (16, 16)
SPLIT = {"page": "p.html", "split": True}


def test_the_param_is_true_or_false() -> None:
    assert Web.Params(page="a.html").split is False and Web.Params(**SPLIT).split is True
    for value in (2, "yes"):
        with pytest.raises(ValidationError, match="split"):
            Web.Params(page="a.html", split=value)
    with pytest.raises(ValidationError, match="split"):
        Space.Params.model_validate({"split": True})


def test_the_frames_are_shared_out() -> None:
    assert part_ranges(79, 4) == [range(79)] and part_ranges(500, 1) == [range(500)] and part_ranges(1, 4) == [range(1)]
    assert part_ranges(161, 4) == [range(0, 40), range(40, 80), range(80, 120), range(120, 161)]
    assert len(part_ranges(130, 8)) == 3


def test_two_pictures_differ_by_what_can_be_seen() -> None:
    picture = np.full((20, 20, 4), 200, np.uint8)
    noisy, moved, darker, clear = (picture.copy() for _ in range(4))
    noisy[3, 3:6, 3] -= 6
    moved[3, 3, :3] -= 12
    darker[..., :3] -= 2
    assert not is_other_picture(picture, picture.copy()) and not is_other_picture(picture, noisy)
    assert is_other_picture(picture, moved) and is_other_picture(picture, darker)
    picture[..., 3] = clear[..., 3] = 0
    clear[..., :3] = 0
    assert not is_other_picture(picture, clear)


def test_a_failing_part_stops_the_others() -> None:
    begun = threading.Barrier(3, timeout=10)

    def draw(k: int, state: PartsState) -> None:
        if k == 0:
            state.warmed_up()
        begun.wait()
        if k == 1:
            raise VidgenError("part 1 failed")
        while True:
            state.check()

    before = threading.active_count()
    with pytest.raises(VidgenError, match="part 1 failed"):
        run_parts(draw, 3)
    assert threading.active_count() == before

    def cold(k: int, state: PartsState) -> None:
        assert k == 0, "a part started before the first one was warm"
        raise VidgenError("the page failed")

    with pytest.raises(VidgenError, match="the page failed"):
        run_parts(cold, 3)


def _packets(path: Path) -> tuple[list[tuple[int, Any]], list[np.ndarray], Any]:
    """The clip's frames in time order as (stream, time), their pixels and its length."""
    import av

    with av.open(str(path)) as container:
        frames = [(f.time, i, f) for i, s in enumerate(container.streams.video) for f in _decoded(container, s)]
        titles = [s.metadata.get("title") for s in container.streams.video]
        rates = [s.average_rate for s in container.streams.video]
        duration = container.duration
    return [(i, t) for t, i, _ in frames], [f.to_ndarray(format="rgba" if len(titles) == 1 else "rgb24" if i == 0 else "gray") for _, i, f in frames], (titles, rates, duration)


def _decoded(container: Any, stream: Any) -> list[Any]:
    container.seek(0)
    return list(container.decode(stream))


@pytest.mark.parametrize("intermediate", ["lossless", "compact"])
@pytest.mark.parametrize("fps", [5, 24])
def test_joined_parts_are_the_clip_written_in_one_go(tmp_path: Path, intermediate: str, fps: int) -> None:
    ramp = np.linspace(0, 200, 32 * 18 * 4).reshape(18, 32, 4)
    frames = [(ramp + n).astype(np.uint8) for n in range(43)]
    whole, joined = tmp_path / "whole.mkv", tmp_path / "joined.mkv"
    write_frames_clip(whole, fps, (32, 18), frames, alpha=True, intermediate=intermediate)
    parts = [tmp_path / f"{k}.mkv" for k in range(3)]
    for part, (a, b) in zip(parts, [(0, 14), (14, 15), (15, 43)]):
        write_frames_clip(part, fps, (32, 18), frames[a:b], alpha=True, intermediate=intermediate)
    join_frames_clips(joined, fps, parts)
    assert [p.name for p in sorted(tmp_path.iterdir())] == ["joined.mkv", "whole.mkv"]
    times, pixels, about = _packets(whole)
    joined_times, joined_pixels, joined_about = _packets(joined)
    assert joined_times == times and joined_about == about
    for i, a, b in zip([i for i, _ in times], pixels, joined_pixels, strict=True):
        if intermediate == "lossless" or i == 1:   # the alpha of a compact clip is lossless too
            assert np.array_equal(a, b)
        else:   # H.264 decides anew where a part starts
            assert np.abs(a.astype(int) - b).mean() < 2


def _painter(log: list[str], picture: Callable[[int, int], int], fail_at: int | None = None, unsettled: int = 0) -> type:
    """A WebPage stand-in painting ``picture(frame, frames it drew before)``; the first screenshot
    after its first step is ``unsettled`` levels brighter."""

    class Page:
        def __init__(self, root: Path, *_: Any, **__: Any) -> None:
            self.loaded: dict[str, str | None] = {}
            self.warnings = ["seen by every browser"]
            self.count = 0

        def __enter__(self) -> Any:
            log.append("open")
            return self

        def __exit__(self, *_: Any) -> None:
            log.append("close")

        def advance(self, n: int) -> None:
            if n == fail_at:
                raise VidgenError(f"JavaScript error at {n}")
            self.level, self.count, self.shots = picture(n, self.count), self.count + 1, 0
            self.loaded[f"{n // 60}.png"] = None

        def screenshot(self, n: int) -> bytes:
            self.shots += 1
            return bytes([self.level + (unsettled if self.count == self.shots == 1 else 0)])

        def pixels(self, png: bytes) -> np.ndarray:
            return np.full((16, 16, 4), png[0], np.uint8)

        def frame(self, n: int) -> np.ndarray:
            self.advance(n)
            return self.pixels(self.screenshot(n))

        def layout(self, n: int) -> dict[str, Any]:
            return {"level": self.level}

    return Page


@pytest.fixture
def draw(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., tuple[Path, list[str]]]:
    """Draws the clip of a painted page of 130 frames; returns it and what its browsers did."""
    (tmp_path / "p.html").write_text("<p>", encoding="utf-8")

    def make(params: dict[str, Any], browsers: int = 1, picture: Callable[[int, int], int] = lambda n, _: n + 20, fail_at: int | None = None,
             folder: str = "web", unsettled: int = 0) -> tuple[Path, list[str]]:
        log: list[str] = []
        monkeypatch.setattr(web_clip, "WebPage", _painter(log, picture, fail_at, unsettled))
        return web_clip.make_web_clip(tmp_path, tmp_path / folder, "p", params, size=SIZE, fps=5, frames=130, layout_frames=[3, 100],
                                      browsers=browsers), log

    return make


def test_several_browsers_make_the_clip_of_one(draw: Any, caplog: pytest.LogCaptureFixture) -> None:
    one, opened = draw({"page": "p.html"}, browsers=4)   # split is off: the browsers offered are not used
    assert opened == ["open", "close"]
    with caplog.at_level(logging.INFO, logger="vidgen.progress"):
        several, opened = draw(SPLIT, browsers=4, folder="split")
    assert opened.count("open") == opened.count("close") == 3
    assert _packets(one)[0] == _packets(several)[0]
    assert all(np.array_equal(a, b) for a, b in zip(_packets(one)[1], _packets(several)[1], strict=True))
    records = [json.loads((clip.parent / "p.json").read_text(encoding="utf-8")) for clip in (one, several)]
    assert "browsers" not in records[0] and records[1].pop("browsers") == 3 and records[0] == records[1]
    assert (one.parent / "p.layout.json").read_text(encoding="utf-8") == (several.parent / "p.layout.json").read_text(encoding="utf-8")
    assert sorted(p.name for p in several.parent.iterdir()) == ["p.json", "p.layout.json", "p.mkv"]
    assert "web frames 130/130" in caplog.records[-1].getMessage() and "3 browsers" in caplog.records[-1].getMessage()


def test_which_clip_serves_which_setting(draw: Any) -> None:
    draw({"page": "p.html"})
    assert draw(SPLIT, browsers=4)[1] == []          # drawn by one browser: serves both
    web_clip.forget_web_clips(draw(SPLIT)[0].parent, ["p"])
    assert len(draw(SPLIT, browsers=4)[1]) == 6
    assert draw(SPLIT, browsers=1)[1] == []
    assert draw({"page": "p.html"})[1] == ["open", "close"]   # drawn by several, and split is off now


def test_a_page_that_keeps_state_is_refused_and_leaves_nothing(draw: Any, tmp_path: Path) -> None:
    left = tmp_path / "web" / "p.part7.mkv.partial"
    left.parent.mkdir()
    left.write_bytes(b"from a render that was ended")
    kept = tmp_path / "web" / "p.party.txt"
    kept.write_bytes(b"")
    with pytest.raises(VidgenError, match="scene 'p': split: frame 42 differs when drawn without the frames before it, so the page keeps state"):
        draw(SPLIT, browsers=3, picture=lambda n, before: before + 20 if n < 60 else n)
    assert list(left.parent.iterdir()) == [kept]


def test_the_join_check_waits_for_a_settled_picture(draw: Any) -> None:
    assert len(draw(SPLIT, browsers=3, unsettled=60)[1]) == 6


def test_an_error_of_one_browser_is_the_renders_error(draw: Any, tmp_path: Path) -> None:
    with pytest.raises(VidgenError, match="JavaScript error at 70$"):
        draw(SPLIT, browsers=3, fail_at=70)
    with pytest.raises(VidgenError, match=r"JavaScript error at 85( \(split: true drew this frame without the frames before it\))?$"):
        draw(SPLIT, browsers=3, fail_at=85)
    assert list((tmp_path / "web").iterdir()) == []


def test_ctrl_c_leaves_no_part(draw: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_join = threading.Thread.join
    raised: list[int] = []

    def join(thread: threading.Thread, timeout: float | None = None) -> None:
        if thread.name.startswith("vidgen-web-part") and not raised:
            raised.append(1)
            raise KeyboardInterrupt
        real_join(thread, timeout)

    monkeypatch.setattr(threading.Thread, "join", join)
    before = threading.active_count()
    with pytest.raises(KeyboardInterrupt):
        draw(SPLIT, browsers=3)
    assert threading.active_count() == before and list((tmp_path / "web").iterdir()) == []


def test_a_split_page_is_read_straight_at_its_frames(draw: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "p.html").write_text("<p>", encoding="utf-8")
    monkeypatch.setattr(web_clip, "WebPage", _painter([], lambda n, before: before))
    read = lambda params, name: web_clip.web_page_layouts(tmp_path, tmp_path / name, "p", params, size=SIZE, fps=5, frames=130, at=[50, 90])  # noqa: E731
    assert read({"page": "p.html"}, "a") == {50: {"level": 50}, 90: {"level": 90}}
    assert read(SPLIT, "b") == {50: {"level": 0}, 90: {"level": 1}}


def test_a_split_scene_is_rendered_after_the_others_with_all_jobs(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    scenes = [{"id": sid, "type": "web", "duration": 1, "params": {"page": "p.html", **({"split": True} if sid != "plain" else {})}}
              for sid in ("one", "plain", "two")]
    root = make_project({**minimal_config(), "scenes": scenes})
    (root / "p.html").write_text("<p>", encoding="utf-8")
    ran: list[tuple[str, int]] = []

    def worker(project: Project, preview: bool, scene_id: str, *args: Any) -> Any:
        ran.append((scene_id, args[-1]))
        return pipeline._WorkerRun(scene_id, 0, "", 1.0)

    monkeypatch.setattr(pipeline, "_run_worker", worker)
    monkeypatch.setattr(pipeline, "_record_run", lambda *_: {"duration": 1.0})
    project = Project.load(root)
    ids = [s.id for s in project.config.scenes]
    runs = pipeline._render_scenes(project, True, ids, False, False, 3)
    assert ran == [("plain", 1), ("one", 3), ("two", 3)] and runs.rendered == ids
    ran.clear()
    pipeline._render_scenes(project, True, ids, False, False, 1)
    assert ran == [("one", 1), ("plain", 1), ("two", 1)]
    monkeypatch.setattr(pipeline.carry, "carried_from", lambda config: {"two": "plain"})
    assert pipeline._split_scenes(project, ids) == ["one"]


PAGE = """<!doctype html><style>body { margin: 0 } p { position: absolute; font: 12px sans-serif; color: rgba(255, 200, 0, .8) }
i { position: absolute; bottom: 0; width: 20px; height: 9px; background: #08f; animation: go 9s linear } @keyframes go { to { left: 60px } }</style>
<p id="p"></p><i></i><script>let count = 0;
window.vidgen = { frame(t, ctx) { count += 1; const n = ctx.data.counts ? count : Math.round(t * ctx.fps);
  p.textContent = n; p.style.left = `${n * 0.37}px`; } };</script>"""


@pytest.mark.slow
@pytest.mark.render
def test_two_browsers_give_the_pixels_of_one(tmp_path: Path) -> None:
    _chromium_or_skip()
    (tmp_path / "p.html").write_text(PAGE, encoding="utf-8")

    def make(folder: str, browsers: int, **data: Any) -> Path:
        return web_clip.make_web_clip(tmp_path, tmp_path / folder, "p", {**SPLIT, "data": data}, size=(80, 45), fps=10, frames=80, browsers=browsers)

    one, two = _packets(make("one", 1)), _packets(make("two", 2))
    assert one[0] == two[0] and all(np.array_equal(a, b) for a, b in zip(one[1], two[1], strict=True))
    with pytest.raises(VidgenError, match="split: frame 39 differs"):
        make("counts", 2, counts=True)
