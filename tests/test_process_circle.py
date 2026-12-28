"""``process`` with ``layout: circle``: params, targets, the ring's geometry, its arcs and its steps."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import tempconfig

from conftest import minimal_config
from test_builtin_scenes import cls_of, expected_duration, render_scene
from test_comparison_table import safe_area_of
from vidgen import extensions, registry
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.render.worker import frame_size
from vidgen.scene import NarratedScene
from vidgen.scenes.process_circle import Card, Ring, arc_to_next
from vidgen.theme import Theme

LANDSCAPE, PORTRAIT = (1280, 720), (720, 1280)
WORDS = ["Plan", "Build", "Test", "Ship", "Measure", "Learn", "Share", "Rest"]
FPS = 5


def circle(**changes: Any) -> Any:
    return cls_of("process").validate_params({"stages": WORDS[:3], "layout": "circle", **changes}, Theme())


@pytest.fixture
def build(make_project, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Callable[..., Any]:
    """Builds a process scene without playing it; its reveal steps are in ``scene.seen``."""
    monkeypatch.setattr(NarratedScene, "reveal", lambda self, steps, closing=0, **_: setattr(self, "seen", (len(steps), closing)))
    monkeypatch.setattr(NarratedScene, "finish", lambda self: None)

    def scene_of(size: tuple[int, int], **params: Any) -> Any:
        spec = {"id": "s", "type": "process", "params": params, "beats": [{"text": "One."}]}
        project = Project.load(make_project(minimal_config(scenes=[spec])))
        width, height = frame_size(*size)
        frame = {"pixel_width": size[0], "pixel_height": size[1], "frame_width": width, "frame_height": height}
        with tempconfig({**frame, "media_dir": str(tmp_path / "media"), "verbosity": "ERROR"}):
            scene = registry.get("process").cls(project.config.scenes[0], project, extensions.activate(project))
            scene.construct()
            scene.body = scene.safe_area
            return scene

    return scene_of


def routes_of(scene: Any) -> list[list[np.ndarray]]:
    n = len(scene.params.stages)
    return [*(scene._connector_route(i, scene.plan) for i in range(n - 1)), *([scene._loop_route(scene.body, scene.plan)] if scene.params.loop else [])]


def card_of(scene: Any) -> Card:
    geo = scene.plan
    return Card(geo.width, geo.height, scene._corner(geo.height, geo.sizes))


def rounded(points: list[np.ndarray]) -> list[tuple[float, float]]:
    return [(round(float(p[0]), 4) + 0.0, round(float(p[1]), 4) + 0.0) for p in points]


# ----- params -----------------------------------------------------------------------------------------


def test_a_circle_is_always_a_loop() -> None:
    cls = cls_of("process")
    p = circle()
    assert (p.layout, p.loop, p.center) == ("circle", True, "")
    assert circle(loop=True).loop
    assert cls.target_names(p) == ["stage1", "stage:Plan", "stage2", "stage:Build", "stage3", "stage:Test", "connector1", "connector2", "loop", "token"]
    assert cls.target_names(circle(heading="H", center="C", token=False))[:4] == ["heading", "center", "stage1", "stage:Plan"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"input": "x"}, "input and output do not go with layout: circle (a cycle has no start or end); use layout: row"),
        ({"output": "x"}, "input and output do not go with layout: circle"),
        ({"loop": False}, "layout: circle is a cycle: leave out loop: false"),
        ({"loop_label": "again"}, "loop_label does not go with layout: circle; write the text in center"),
        ({"token_label": "job"}, "token_label does not go with layout: circle (no room beside the cards)"),
        ({"layout": "row", "center": "x"}, "center needs layout: circle"),
        ({"layout": "auto", "loop": True, "center": "x"}, "center needs layout: circle"),
    ],
)
def test_circle_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        circle(**changes)
    assert message in str(caught.value)


# ----- geometry ---------------------------------------------------------------------------------------


def test_an_arc_runs_from_outline_to_outline() -> None:
    ring, card = Ring(np.array([1.0, 0.5, 0.0]), 4.0, 2.0), Card(2.0, 1.0, 0.2)
    centers = ring.places(4)
    assert np.allclose(centers, [[1, 2.5, 0], [5, 0.5, 0], [1, -1.5, 0], [-3, 0.5, 0]])
    arc = arc_to_next(ring, 0, 4, card)
    assert card.distance(arc[0], centers[0]) == pytest.approx(0, abs=1e-6) and card.distance(arc[-1], centers[1]) == pytest.approx(0, abs=1e-6)
    assert card.distance(arc_to_next(ring, 3, 4, card, clearance=0.3)[-1], centers[0]) == pytest.approx(0.3, abs=1e-6)
    assert card.distance(np.array([1.9, 2.9, 0]), centers[0]) == pytest.approx(math.hypot(0.1, 0.1) - 0.2)   # by the rounded corner
    stub = arc_to_next(ring, 0, 4, Card(9.0, 5.0, 0.2))   # cards over each other: still a line to draw
    assert len(stub) >= 2 and np.linalg.norm(stub[-1] - stub[0]) > 0.01


@pytest.mark.parametrize("size", [LANDSCAPE, PORTRAIT])
@pytest.mark.parametrize("n", range(2, 9))
def test_cards_and_arcs_of_a_ring(n: int, size: tuple[int, int], build: Callable[..., Any]) -> None:
    scene = build(size, layout="circle", stages=WORDS[:n], center="Every week")
    geo, body, card = scene.plan, scene.body, card_of(scene)
    assert geo.layout == "circle" and scene.seen == (n + 1, 1)
    assert geo.fits or n > 6
    centers = geo.centers
    assert centers[0][1] == max(c[1] for c in centers) and centers[0][0] == pytest.approx(body.center[0])
    ring = geo.ring
    angles = [math.atan2((c[0] - ring.center[0]) / ring.a, (c[1] - ring.center[1]) / ring.b) % (2 * math.pi) for c in centers]
    assert angles == pytest.approx([2 * math.pi * i / n for i in range(n)], abs=1e-6)   # clockwise from the top
    for i, c in enumerate(centers):
        assert body.contains(scene._drawing.cards[i][0], tolerance=1e-3)
        assert all(abs(c[0] - o[0]) >= geo.width or abs(c[1] - o[1]) >= geo.height for o in centers[i + 1:])
    routes = routes_of(scene)
    assert len(routes) == n
    for i, route in enumerate(routes):
        assert card.distance(route[0], centers[i]) == pytest.approx(0, abs=1e-3)
        assert card.distance(route[-1], centers[(i + 1) % n]) == pytest.approx(0, abs=1e-3)
        assert min(card.distance(p, c) for p in route for c in centers) > -1e-3
        assert all(body.x0 <= p[0] <= body.x1 and body.y0 <= p[1] <= body.y1 for p in route)
    d = scene._drawing
    assert np.allclose(d.rests[0], d.rests[n]) and len(d.rests) == n + 1 and len(d.paths) == n + 1
    assert all(card.distance(r, centers[i % n]) == pytest.approx(scene.radius + 0.04, abs=1e-3) for i, r in enumerate(d.rests))
    text = Region(d.center.get_left()[0], d.center.get_bottom()[1], d.center.get_right()[0], d.center.get_top()[1])
    assert all(abs(c[0] - text.center[0]) > (geo.width + text.width) / 2 or abs(c[1] - text.center[1]) > (geo.height + text.height) / 2 for c in centers)


@pytest.mark.parametrize(("n", "size"), [(2, PORTRAIT), (3, LANDSCAPE)])   # arcs along the sides, along the bottom
def test_a_token_with_an_icon_stays_in_the_frame(n: int, size: tuple[int, int], build: Callable[..., Any]) -> None:
    scene = build(size, layout="circle", stages=WORDS[:n], token_icon="clock")
    body, halo = scene.body, scene.halo * scene.radius
    points = [p for path in scene._drawing.paths for p in path]
    assert min(p[0] for p in points) - halo > body.x0 - 1e-6 and max(p[0] for p in points) + halo < body.x1 + 1e-6
    assert min(p[1] for p in points) - halo > body.y0 - 1e-6


def test_the_roundest_ring_that_fits_is_drawn(build: Callable[..., Any]) -> None:
    ring = build(PORTRAIT, layout="circle", stages=WORDS[:4]).plan.ring
    assert ring.b == pytest.approx(1.3 * ring.a)   # a tall frame does not stretch it
    crowded = build(LANDSCAPE, layout="circle", heading="H", stages=WORDS[:7]).plan
    assert crowded.fits and crowded.ring.a > 1.3 * crowded.ring.b


@pytest.mark.slow
def test_an_overfull_ring_is_scaled_down_with_its_cards_apart(build: Callable[..., Any], caplog: pytest.LogCaptureFixture) -> None:
    stages = [{"label": f"A rather long stage name {i}", "text": "a detail line that keeps going for a while"} for i in range(8)]
    with caplog.at_level(logging.WARNING):
        scene = build(PORTRAIT, layout="circle", stages=stages, center="In the middle")
    assert "8 stages do not fit this frame at the readable size; shorten the labels, texts and center" in caplog.text and not scene.plan.fits
    boxes = [card[0] for card in scene._drawing.cards]
    assert all(scene.body.contains(box, tolerance=1e-3) for box in boxes)
    for i, a in enumerate(boxes):
        assert all(abs(a.get_x() - b.get_x()) > a.width or abs(a.get_y() - b.get_y()) > a.height for b in boxes[i + 1:])


def test_a_word_wider_than_the_frame_is_scaled_no_more_than_needed(build: Callable[..., Any]) -> None:
    scene = build(PORTRAIT, layout="circle", stages=["Donaudampfschifffahrtsgesellschaftskapitaen", "Eat", "Do"])
    assert not scene.plan.fits and scene._drawing.cards[0][0].width > 0.4 * scene.body.width


@pytest.mark.parametrize(
    ("layout", "n", "size", "centers", "connector", "loop", "rests"),
    [
        ("row", 3, LANDSCAPE, [(-3.893, 0.25), (0.207, 0.25), (4.307, 0.25)], [(-2.193, 0.25), (-1.493, 0.25)],
         [(4.307, -0.6), (4.307, -1.0), (-3.893, -1.0), (-3.893, -0.6)], [(-5.753, 0.25), (-1.653, 0.25), (2.447, 0.25), (-3.893, -0.76)]),
        ("snake", 6, LANDSCAPE, [(-3.8207, 1.4632), (0.232, 1.4632), (4.2847, 1.4632), (4.2847, -0.9632), (0.232, -0.9632), (-3.8207, -0.9632)],
         [(-2.1444, 1.4632), (-1.4444, 1.4632)],
         [(-3.8207, -1.8014), (-3.8207, -2.2014), (-6.2371, -2.2014), (-6.2371, 0.25), (-3.8207, 0.25), (-3.8207, 0.625)],
         [(-5.6571, 1.4632), (-1.6044, 1.4632), (2.4484, 1.4632), (6.1211, -0.9632), (2.0684, -0.9632), (-1.9844, -0.9632), (-3.8207, 0.465)]),
        ("column", 3, PORTRAIT, [(-0.25, 3.2719), (-0.25, -0.207), (-0.25, -3.6859)], [(-0.25, 2.2825), (-0.25, 0.7825)],
         [(2.75, -3.6859), (3.1, -3.6859), (3.1, 3.2719), (2.75, 3.2719)], [(-0.25, 4.4214), (-0.25, 0.9425), (-0.25, -2.5365), (2.91, 3.2719)]),
    ],
)
def test_the_other_layouts_keep_their_places(
    layout: str, n: int, size: tuple[int, int], centers: list[Any], connector: list[Any], loop: list[Any], rests: list[Any], build: Callable[..., Any]
) -> None:
    scene = build(size, layout=layout, loop=True, stages=["Plan", "Build", "Measure", "Learn", "Share", "Rest"][:n])
    routes = routes_of(scene)
    for found, expected in ((scene.plan.centers, centers), (routes[0], connector), (routes[-1], loop), (scene._drawing.rests, rests)):
        assert np.array(rounded(found)) == pytest.approx(np.array(expected), abs=2e-3)


# ----- rendering --------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_a_circle_renders_within_its_beats_and_ends_at_the_first_stage(make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[bool] = []
    finish = NarratedScene.finish
    monkeypatch.setattr(NarratedScene, "finish", lambda self: (shown.extend(self.is_shown(name) for name in ("center", "loop", "stage3")), finish(self))[-1])
    beats = [{"text": "one two three four five six seven eight"} for _ in range(4)]
    spec = {"id": "s", "type": "process", "params": {"layout": "circle", "stages": WORDS[:3], "center": "Go"}, "beats": beats}
    project = Project.load(make_project(minimal_config(scenes=[spec], narration={"pad": 0.2, "words_per_second": 4.0})))
    scene, duration, _ = render_scene(project, "s", tmp_path / "media", 160, 90)
    assert duration == pytest.approx(expected_duration(scene), abs=1.5 / FPS)
    safe = safe_area_of((160, 90))
    assert all(safe.contains(t.mobject, tolerance=0.05) for t in scene.targets)
    d = scene._drawing
    active, normal = (scene.theme.color(c).lower() for c in ("highlight", "primary"))
    assert [card[0].get_stroke_color().to_hex().lower() for card in d.cards] == [active, normal, normal]
    assert np.allclose(d.token.get_center(), d.rests[-1], atol=1e-6)
    assert shown == [True, True, True]   # before the closing fade
