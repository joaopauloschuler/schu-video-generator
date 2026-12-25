"""The ``picture_in_picture`` overlay: its options and files, which frame of the clip shows when,
the shape and place of the picture, fingerprints, and a render."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import tempconfig

from conftest import clip_frame_index, minimal_config, write_clip
from test_overlays import FPS, NARRATION, render
from vidgen import extensions
from vidgen.overlay_layer import OverlayLayer
from vidgen.overlays import Overlay, mobject_region, scene_overlays, shorts_area
from vidgen.project import Project, confinement_problems
from vidgen.regions import Region, safe_area
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.worker import frame_size
from vidgen.videoplan import VideoPlan

CLIP_SECONDS = 2.0   # at 5 frames per second
WIDE, TALL = (320, 180), (180, 320)


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """A clip whose frame ``n`` is a flat grey that tells ``n`` (``clip_frame_index``)."""
    return write_clip(tmp_path_factory.mktemp("clip") / "face.mp4", seconds=CLIP_SECONDS).read_bytes()


def silent(sid: str, seconds: float = 3.0, **extra: Any) -> dict[str, Any]:
    return {"id": sid, "type": "text_card", "params": {"text": "Card"}, "duration": seconds, **extra}


def pip(clips: dict[str, str] | None = None, **options: Any) -> dict[str, Any]:
    return {"type": "picture_in_picture", "clips": {"b": "face.mp4"} if clips is None else clips, **options}


def pip_project(make_project: Any, clip: bytes, overlays: Sequence[dict[str, Any]], scenes: Sequence[dict[str, Any]] = (silent("a"), silent("b")),
                **config: Any) -> Project:
    root = make_project(minimal_config(scenes=list(scenes), overlays=list(overlays), narration=NARRATION, **config))
    if not (root / "face.mp4").is_file():
        (root / "face.mp4").write_bytes(clip)
    return Project.load(root)


class Drawn:
    """A scene's overlays built and drawn as a render does, in a tiny frame."""

    def __init__(self, project: Project, scene_id: str, size: tuple[int, int] = WIDE) -> None:
        width, height = frame_size(*size)
        self.size = size
        self.settings = {"pixel_width": size[0], "pixel_height": size[1], "frame_width": width, "frame_height": height, "frame_rate": FPS}
        with tempconfig(self.settings):
            overlays = scene_overlays(project, project.scene(scene_id), extensions.activate(project), VideoPlan(project, FPS))
            self.layer = OverlayLayer(None, overlays, start=VideoPlan(project, FPS).scene_start(scene_id))  # type: ignore[arg-type]
            self.overlays: dict[str, Overlay] = {o.id: o for o in overlays}
            self.boxes: dict[str, Region | None] = {o.id: mobject_region(m) for o, m in zip(overlays, self.layer.mobjects) if m is not None}
            self.shorts, self.safe = shorts_area(project), safe_area()

    def rgba(self, seconds: float) -> np.ndarray:
        """The overlays alone, ``seconds`` after the scene's start."""
        with tempconfig(self.settings):
            return self.layer.rgba(self.layer.states(round(seconds * FPS)), self.size[1], self.size[0])

    def picture(self, seconds: float) -> np.ndarray:
        """The part of :meth:`rgba` in the picture's box."""
        box = self.boxes["picture_in_picture"]
        assert box is not None
        x, y = self.size[0] / self.settings["frame_width"], self.size[1] / self.settings["frame_height"]
        left, right = round(self.size[0] / 2 + box.x0 * x), round(self.size[0] / 2 + box.x1 * x)
        top, bottom = round(self.size[1] / 2 - box.y1 * y), round(self.size[1] / 2 - box.y0 * y)
        return self.rgba(seconds)[top:bottom, left:right]

    def shown(self, seconds: float) -> tuple[int, float] | None:
        """The clip frame in the middle of the picture and its opacity (``None``: not shown)."""
        picture = self.picture(seconds)
        red, _, _, alpha = picture[picture.shape[0] // 2, picture.shape[1] // 2]
        return None if alpha == 0 else (clip_frame_index(float(red)), pytest.approx(alpha / 255, abs=0.01))


# ----- time ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("after", "end"), [("hide", None), ("hold", (9, 1.0))])
def test_the_clip_plays_from_its_scenes_start(make_project: Any, clip: bytes, after: str, end: Any) -> None:
    drawn = Drawn(pip_project(make_project, clip, [pip(after=after)]), "b")
    assert [drawn.shown(t) for t in (0.0, 0.1, 0.2, 1.0, 1.6)] == [(0, 1.0), (0, 1.0), (1, 1.0), (5, 1.0), (8, 1.0)]
    assert drawn.shown(2.0) == drawn.shown(2.9) == end
    overlay, state = drawn.overlays["picture_in_picture"], drawn.layer.states(19)[0]   # 0.1 s before the clip's end
    opacity = state[0][-1]  # type: ignore[index]
    assert drawn.shown(1.9) == (9, opacity) and overlay.settled(state) == (opacity == 1) == (after == "hold")


@pytest.mark.parametrize("seconds", [1.9, 2.0, 2.2])
def test_a_clip_about_as_long_as_its_scene_stays_to_the_end(make_project: Any, clip: bytes, seconds: float) -> None:
    """No fade at the cut: the next scene's clip starts at once."""
    drawn = Drawn(pip_project(make_project, clip, [pip()], [silent("a"), silent("b", seconds)]), "b")
    last = seconds - 1 / FPS
    assert drawn.shown(last) == (min(int(last * 5 + 1e-9), 9), 1.0)


def test_a_scene_without_a_clip_shows_and_reserves_nothing(make_project: Any, clip: bytes) -> None:
    project = pip_project(make_project, clip, [pip()])
    assert Drawn(project, "a").overlays == {}
    assert Drawn(project, "b").overlays["picture_in_picture"].reserves


def test_a_crossfade_shows_the_same_frame_in_both_scenes(make_project: Any, clip: bytes) -> None:
    project = pip_project(make_project, clip, [pip({"a": "face.mp4", "b": "face.mp4"})], transition={"type": "crossfade", "duration": 1.0})
    with tempconfig(Drawn(project, "a").settings):
        theme, plan = extensions.activate(project), VideoPlan(project, FPS)
        own, following = (scene_overlays(project, project.scene(sid), theme, plan) for sid in ("a", "b"))
        slot = plan.scene("a")
        first = OverlayLayer(None, own, following, start=slot.start, cut=slot.cut)  # type: ignore[arg-type]
        second = OverlayLayer(None, scene_overlays(project, project.scene("b"), theme, plan), start=slot.cut)  # type: ignore[arg-type]
        for frame in (0, 4, 9):
            states = first.states(round(slot.cut * FPS) + frame)
            assert states == (None, *second.states(frame)) and states[1] is not None
            assert np.array_equal(first.rgba(states, 180, 320), second.rgba(second.states(frame), 180, 320))


# ----- the picture -----------------------------------------------------------------------------------


def test_shapes(make_project: Any, clip: bytes) -> None:
    circle = Drawn(pip_project(make_project, clip, [pip(border=0)]), "b").picture(0.0)
    assert circle.shape[:2] == (43, 43)   # 0.24 of 180
    alpha = circle[..., 3].astype(int)
    assert alpha[21, 21] == 255 and alpha[0, 0] == alpha[-1, -1] == alpha[5, 5] == 0
    assert (alpha.max(axis=0) > 100).all() and (alpha.max(axis=1) > 100).all()   # no edge row or column lost
    assert np.abs(alpha - alpha[::-1, ::-1]).max() <= 2
    rounded = Drawn(pip_project(make_project, clip, [pip(border=0, shape="rounded", aspect=1.5, size=0.4)]), "b").picture(0.0)
    assert rounded.shape[:2] == (72, 108)
    assert rounded[0, 0, 3] == 0 and rounded[4, 4, 3] == 255
    assert rounded[0, 54, 3] == rounded[-1, 54, 3] == rounded[36, 0, 3] == rounded[36, -1, 3] == 255


@pytest.mark.parametrize(("size", "extra"), [(WIDE, {}), (TALL, {}), (TALL, {"shorts": True})])
def test_it_sits_above_bottom_captions_in_the_area_a_short_leaves(make_project: Any, clip: bytes, size: tuple[int, int], extra: dict[str, Any]) -> None:
    spoken = {"id": "b", "type": "text_card", "params": {"text": "Card"}, "beats": [{"text": "A beat of narration for the captions."}]}
    project = pip_project(make_project, clip, [pip(), {"type": "captions"}], [spoken],
                          format={"width": size[0] * 4, "height": size[1] * 4}, **extra)
    drawn = Drawn(project, "b", size)
    box, captions, area = drawn.boxes["picture_in_picture"], drawn.boxes["captions"], drawn.shorts
    assert box is not None and captions is not None
    pixel = 8 / 180
    assert box.y0 >= captions.y1 + 0.2 - pixel
    assert box.x1 == pytest.approx(area.x1, abs=pixel) and box.x0 > area.x0 and box.y1 < area.y1
    assert ("shorts" in extra) == (area != drawn.safe)


def test_the_picture_is_not_kept_and_the_file_is_released(make_project: Any, clip: bytes) -> None:
    drawn = Drawn(pip_project(make_project, clip, [pip()]), "b")
    for t in (0.0, 0.5, 1.0):
        drawn.rgba(t)
    assert len(drawn.layer._cache) == 1   # the border
    reader = drawn.overlays["picture_in_picture"]._reader  # type: ignore[attr-defined]
    assert reader._container is not None
    drawn.layer.close()
    assert reader._container is None


# ----- validation ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("overlay", "problem"), [
    (pip(), None),
    ({"type": "picture_in_picture"}, "overlays[0].clips: Field required"),
    (pip({}), "overlays[0].clips: "),
    (pip({"c": "face.mp4"}), "overlays[0].clips: unknown scene 'c' (scenes: a, b)"),
    (pip(exclude=["b"]), "overlays[0].clips: the overlay is not drawn on scene 'b'"),
    (pip({"b": "no.mp4"}), "overlays[0].clips: file not found: no.mp4"),
    (pip({"b": "video.yaml"}), "overlays[0].clips: unsupported video type '.yaml'"),
    (pip(aspect=1.5), "overlays[0]: aspect: a circle is as wide as it is high"),
    (pip(volume=1), "overlays[0].volume: unknown option"),
])
def test_validation(make_project: Any, clip: bytes, overlay: dict[str, Any], problem: str | None) -> None:
    from vidgen.cli import project_problems

    found = [str(p) for p in project_problems(pip_project(make_project, clip, [overlay])) if p.location.startswith("overlays")]
    if problem is None:
        assert found == []
    else:
        assert len(found) == 1 and found[0].startswith(problem), found


def test_a_cut_may_leave_out_a_scene_with_a_clip(make_project: Any, clip: bytes) -> None:
    from vidgen.cli import project_problems

    project = pip_project(make_project, clip, [pip({"a": "face.mp4", "b": "face.mp4"})], variants={"short": {"cut": {"scenes": ["b"]}}})
    assert [str(p) for p in project_problems(Project.load(project.root, variant="short")) if p.location.startswith("overlays")] == []


def test_a_clip_outside_the_allowed_folder_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "videos" / "p"
    root.mkdir(parents=True)
    data = {"overlays": [pip({"a": "face.mp4", "b": "../../secret.mp4"})], "scenes": [silent("a", overlays={"own": pip({"a": "../../secret.mp4"})})]}
    problems = confinement_problems(data, root, tmp_path / "videos")
    assert [p.split(": ")[0] for p in problems] == ["overlays[0].clips.b", "scenes[0].overlays.own.clips.a"]


# ----- fingerprints ----------------------------------------------------------------------------------


@pytest.mark.parametrize("own", [False, True])
def test_a_changed_clip_makes_the_render_stale(make_project: Any, clip: bytes, own: bool) -> None:
    """Also of the scene before: a crossfade draws the next scene's clip."""
    scenes = [silent("a"), silent("b", **({"overlays": {"face": pip()}} if own else {}))]
    project = pip_project(make_project, clip, [] if own else [pip()], scenes, transition="crossfade")

    def fingerprints() -> list[str]:
        with extensions.project_session(project):
            return [scene_fingerprint(project, sid) for sid in ("a", "b")]

    before = fingerprints()
    assert fingerprints() == before
    (project.root / "face.mp4").write_bytes(clip + b"\0")
    assert all(new != old for new, old in zip(fingerprints(), before))


# ----- a render --------------------------------------------------------------------------------------


@pytest.mark.render
def test_only_the_picture_moves_in_a_render(make_project: Any, clip: bytes, tmp_path: Path) -> None:
    project = pip_project(make_project, clip, [pip()], [silent("b", 2.0)])
    scene = render(project, "b", tmp_path / "media", size=(160, 90))
    assert scene.overlay_layer.overlays[0]._reader._container is None
    frames = scene.frames_seen
    assert len(frames) == 2 * FPS
    changed = np.abs(frames[12][..., :3].astype(int) - frames[8][..., :3].astype(int)).max(axis=2) > 2   # the card stands still
    rows, columns = np.nonzero(changed)
    box = mobject_region(scene.overlay_layer.mobjects[0])
    assert box is not None and len(rows)
    left, top = 80 + box.x0 * 90 / 8, 45 - box.y1 * 90 / 8
    assert columns.min() >= left - 1 and columns.max() <= 80 + box.x1 * 90 / 8 and rows.min() >= top - 1 and rows.max() <= 45 - box.y0 * 90 / 8
