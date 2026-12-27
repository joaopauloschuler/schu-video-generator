"""Step 34: callout helpers (``vidgen.api``: areas, label placement, box, circle, arrow, magnifier,
spotlight, labels) and the ``screenshot`` scene type (frames, steps of callouts, previous
fade / dim / keep, focus, targets)."""

from __future__ import annotations

import re
from pathlib import Path
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from manim import Arrow, CurvedArrow, Ellipse, ImageMobject, Line, RoundedRectangle, Square, tempconfig
from PIL import Image
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import beat_total, beats, laid_out, render
from test_builtin_scenes import cls_of
from test_schema import errors
from vidgen import api, registry, runtime, schema
from vidgen.callouts import _clamp, _crop, _overlap, _runs_through, connector_lines, mobject_region, tag_spot
from vidgen.lint.color import contrast_ratio, hex_rgb
from vidgen.cli import check_project
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.regions import Region, frame_region, readable_size, safe_area
from vidgen.scenes.pointer import TypedField
from vidgen.theme import Theme

FPS = 5
NARRATION = {"pad": 0.2, "words_per_second": 4.0}
STEPS = [
    {"box": [0.1, 0.1, 0.3, 0.2], "label": "Search"},
    [{"arrow": [0.8, 0.2], "label": "New"}, {"circle": [0.6, 0.6, 0.2, 0.2]}],
    {"callouts": [{"magnifier": [0.1, 0.6, 0.2, 0.2], "label": "Zoom"}, {"spotlight": [0.1, 0.6, 0.2, 0.2]}], "previous": "keep"},
]
#: A step that types into a field in the white quarter of the picture.
TYPING = {"type": "Buy milk", "at": [0.55, 0.6, 0.4, 0.12]}


def quadrants(size: tuple[int, int] = (80, 50)) -> np.ndarray:
    """An RGBA picture: red top left, green top right, blue bottom left, white bottom right."""
    w, h = size
    px = np.zeros((h, w, 4), dtype=np.uint8)
    px[..., 3] = 255
    px[: h // 2, : w // 2, 0] = 255
    px[: h // 2, w // 2 :, 1] = 255
    px[h // 2 :, : w // 2, 2] = 255
    px[h // 2 :, w // 2 :, :3] = 255
    return px


def picture(width: float = 8.0) -> ImageMobject:
    img = ImageMobject(quadrants())
    img.stretch_to_fit_width(width).stretch_to_fit_height(width * 5 / 8).move_to([0, 0, 0])
    return img


def load(make_project, scenes: list[dict[str, Any]]) -> Project:
    root = make_project(minimal_config(scenes=scenes, narration=NARRATION))
    (root / "assets").mkdir(exist_ok=True)
    Image.fromarray(quadrants((160, 100))).save(root / "assets" / "app.png")
    return Project.load(root)


def shot(steps: list[Any], n_beats: int | None = None, **params: Any) -> dict[str, Any]:
    return {"id": "s", "type": "screenshot", "params": {"path": "assets/app.png", "steps": steps, **params},
            "beats": beats(*([None] * (n_beats if n_beats is not None else len(steps))))}


def params(**changes: Any) -> Any:
    return cls_of("screenshot").validate_params({"path": "assets/app.png", "steps": STEPS, **changes}, Theme())


@pytest.fixture
def ctx(make_project) -> Iterator[None]:
    """A project context (theme) for building callouts outside a scene."""
    runtime.set_context(Project.load(make_project()))
    yield
    runtime.clear_context()


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


# ----- areas and placement ------------------------------------------------------------------------


def test_callout_area_fractions_pixels_points_and_mobjects() -> None:
    img = picture()                                                     # 8 x 5 units, 80 x 50 px, centred
    r = api.callout_area([0.25, 0.2, 0.5, 0.4], img)
    assert (r.x0, r.x1, r.y1, r.y0) == pytest.approx((-2, 2, 1.5, -0.5))   # y from the top
    assert api.callout_area([20, 10, 40, 20], img, units="px") == r
    point = api.callout_area([0.5, 0.5], img)
    assert point.width == point.height == 0 and point.center == pytest.approx([0, 0, 0])
    sq = Square(side_length=2).shift([1, 1, 0])
    assert api.callout_area(sq) == Region(0, 0, 2, 2)
    assert api.callout_area(Region(0, 0, 1, 1)) is not None
    whole = api.callout_area([0, 0, 1, 1])                              # default: the frame
    assert whole == frame_region()
    assert api.callout_area([10, 10], Region(0, 0, 4, 2), units="px", pixels=(40, 20)).center == pytest.approx([1, 1, 0])


@pytest.mark.parametrize(
    ("area", "kwargs", "message"),
    [([1, 2, 3], {}, r"\[x, y\] or \[x, y, w, h\]"),
     ([0, 0, 1, 1], {"units": "px"}, "need an image"),
     ([0, 0, 1, 1], {"units": "cm"}, "unknown units"),
     ([0, 0, -1, 1], {}, "positive width")],
)
def test_callout_area_errors(area: list[float], kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        api.callout_area(area, **kwargs)


def test_label_spot_stays_inside_off_the_anchor_and_clear_of_avoid(ctx: None) -> None:
    bounds = safe_area()
    anchor = Region(5.5, 3.0, 6.0, 3.3)                                 # near the top-right corner
    spot = api.label_spot((2.0, 0.5), anchor, bounds=bounds)
    assert bounds.x0 - 1e-6 <= spot.x0 and spot.x1 <= bounds.x1 + 1e-6 and bounds.y0 - 1e-6 <= spot.y0 and spot.y1 <= bounds.y1 + 1e-6
    assert not (spot.x0 < anchor.x1 and anchor.x0 < spot.x1 and spot.y0 < anchor.y1 and anchor.y0 < spot.y1)
    free = api.label_spot((1.0, 0.4), Region(0, 0, 0.2, 0.2), bounds=bounds)
    blocked = api.label_spot((1.0, 0.4), Region(0, 0, 0.2, 0.2), bounds=bounds, avoid=[free.inset(-0.05)])
    assert blocked != free
    below = api.label_spot((1.0, 0.4), Region(0, 0, 0.2, 0.2), bounds=bounds, side="bottom")
    assert below.y1 < 0
    near = api.label_spot((1.0, 0.4), Region(0, 0, 0.2, 0.2), bounds=bounds)
    gap = max(near.x0 - 0.2, -near.x1, near.y0 - 0.2, -near.y1)
    assert gap >= 0.5                                                   # an arrow has some length


def test_tag_sits_on_the_edge_of_its_mark(ctx: None) -> None:
    mark = Region(-1, -0.5, 1, 0.5)
    spot = tag_spot((0.8, 0.3), mark, bounds=safe_area())
    assert spot.y0 == pytest.approx(0.58) and spot.x0 == pytest.approx(-1)   # above, at its left end
    top = safe_area().y1
    high = tag_spot((0.8, 0.3), Region(-1, top - 1, 1, top), bounds=safe_area())
    assert high.y1 <= top - 1 + 1e-6 or high.y1 <= top                  # no room above: below or inside


def test_connector_lines_run_along_the_outside() -> None:
    lines = connector_lines(Region(0, 0, 1, 1), Region(3, 3, 5, 5))        # diagonal: TL-TL and BR-BR
    ends = sorted((tuple(np.round(a[:2], 3)), tuple(np.round(b[:2], 3))) for a, b in lines)
    assert len(lines) == 2
    assert {tuple(sorted(e)) for e in ends} == {((0.0, 1.0), (3.0, 5.0)), ((1.0, 0.0), (5.0, 3.0))}
    assert len(connector_lines(Region(0, 0, 1, 1), Region(3, 0, 4, 1))) == 2   # side by side: top and bottom
    assert connector_lines(Region(0, 0, 4, 4), Region(1, 1, 2, 2)) == []       # one inside the other


# ----- the helpers ------------------------------------------------------------------------------------


@pytest.mark.slow
def test_label_is_readable_on_its_plate(ctx: None) -> None:
    theme = Theme()
    for color in ("highlight", "accent", "primary", "#202020"):
        label = api.callout_label("A label", color=color, theme=theme)
        ink = label.text.family_members_with_points()[0].get_fill_color().to_hex()
        plate = label.plate.get_fill_color().to_hex()
        assert contrast_ratio(hex_rgb(ink), hex_rgb(plate)) >= 4.5, color
        assert label.plate.width > label.text.width and label.plate.height > label.text.height
    small = api.callout_label("A label", size=8, theme=theme)
    big = api.callout_label("A label", theme=theme)
    assert small.text.height == pytest.approx(api.callout_label("A label", size=readable_size(), theme=theme).text.height, rel=0.06)
    assert api.callout_label("A label", scale=0.5, theme=theme).height == pytest.approx(big.height / 2)


def test_box_circle_arrow_and_spotlight_shapes(ctx: None) -> None:
    img = picture()
    box = api.callout_box([0.25, 0.2, 0.5, 0.4], "Box", within=img)
    assert box.kind == "box" and isinstance(box.mark, RoundedRectangle) and box.tag is not None
    assert box.mark.width == pytest.approx(4 + 2 * 0.08)
    ring = api.callout_circle([0.5, 0.5], within=img)
    assert isinstance(ring.mark, Ellipse) and ring.tag is None and ring.mark.width == pytest.approx(0.6)
    oval = api.callout_circle([0.25, 0.2, 0.5, 0.4], within=img)
    assert oval.mark.width > 4 * 1.4 and oval.mark.height > 2 * 1.4      # through the area's corners
    arrow = api.callout_arrow([0.5, 0.5], "Here", within=img)
    assert isinstance(arrow.mark, Arrow)
    assert np.linalg.norm(arrow.mark.get_end() - np.array([0, 0, 0])) < 0.1   # the tip at the point
    curved = api.callout_arrow([0.5, 0.5], "Here", within=img, curved=True)
    assert isinstance(curved.mark, CurvedArrow)
    spot = api.callout_spotlight([0.25, 0.2, 0.5, 0.4], within=img)
    assert spot.mark.width == pytest.approx(img.width)                   # covers the picture only
    assert spot.extent().width < img.width
    assert [type(a).__name__ for a in arrow.draw()] == ["FadeIn", "GrowArrow"]   # label first
    assert [type(a).__name__ for a in box.draw()] == ["Create", "FadeIn"]
    assert api.callout("box", [0.1, 0.1, 0.2, 0.2], within=img).kind == "box"
    with pytest.raises(VidgenError, match="unknown callout kind"):
        api.callout("star", [0, 0])


def test_magnifier_crops_the_picture_sharply(ctx: None) -> None:
    img = picture()
    with tempconfig({"pixel_width": 1920, "pixel_height": 1080}):
        mag = api.callout_magnifier([0.0, 0.0, 0.25, 0.25], "Zoom", image=img, zoom=2.0, bounds=frame_region())
    inset = next(m for m in mag.mark.get_family() if isinstance(m, ImageMobject))
    assert inset.width == pytest.approx(4.0) and inset.height == pytest.approx(2.5)   # 2 x (2 x 1.25)
    px = inset.pixel_array
    assert px.shape[1] == pytest.approx(4.0 * 1920 / 14.222, abs=2)     # output resolution, not 20 source px
    assert np.abs(px[px.shape[0] // 2, px.shape[1] // 2, :3].astype(int) - [255, 0, 0]).max() <= 3   # the red quadrant
    lines = mag.mark.submobjects[1]
    assert len(lines.submobjects) == 2
    region = api.callout_area([0.0, 0.0, 0.25, 0.25], img)
    box = mag.extent(0)
    assert box.x0 >= -7.12 and box.x1 <= 7.12
    assert not (inset.get_left()[0] < region.x1 and region.x0 < inset.get_right()[0]
                and inset.get_bottom()[1] < region.y1 and region.y0 < inset.get_top()[1])   # off its area
    sharp = _crop(quadrants(), (0.0, 0.0, 0.5, 0.5), (8, 6))
    assert sharp.shape == (6, 8, 4) and np.abs(sharp[3, 4, :3].astype(int) - [255, 0, 0]).max() <= 3
    with pytest.raises(VidgenError, match="width and a height"):
        api.callout_magnifier([0.5, 0.5], image=img)


def test_scale_builds_for_a_zoomed_camera(ctx: None) -> None:
    img = picture()
    full = api.callout_box([0.25, 0.2, 0.5, 0.4], "Box", within=img)
    half = api.callout_box([0.25, 0.2, 0.5, 0.4], "Box", within=img, scale=0.5)
    assert half.tag.height == pytest.approx(full.tag.height / 2)
    assert half.mark.get_stroke_width() == pytest.approx(full.mark.get_stroke_width() / 2)


def test_api_exports_the_callout_helpers() -> None:
    for name in ("callout", "callout_area", "callout_arrow", "callout_box", "callout_circle", "callout_label",
                 "callout_magnifier", "callout_spotlight", "label_spot", "Callout", "CalloutArea", "CALLOUT_KINDS"):
        assert name in api.__all__ and name in api.VIDGEN_NAMES


# ----- labels that would cover other text ------------------------------------------------------------


MARKED = Region(-0.5, -0.3, 0.5, 0.3)
#: Rows of text above, below and beside :data:`MARKED`, as in a table; there is room further out.
TABLE_CELLS = [Region(x - 0.5, y - 0.25, x + 0.5, y + 0.25) for x in (-1.5, 0, 1.5) for y in (-1.4, -0.7, 0, 0.7, 1.4) if (x, y) != (0, 0)]


def is_clear(spot: Region, avoid: list[Region], touch: float = 0.05) -> bool:
    return not any(min(spot.x1, a.x1) - max(spot.x0, a.x0) > touch and min(spot.y1, a.y1) - max(spot.y0, a.y0) > touch for a in avoid)


def test_a_label_that_covers_nothing_stays_on_the_edge(ctx: None) -> None:
    near = Region(-0.7, 0.8, 0.7, 1.2)
    for avoid in ([], [near]):
        box = api.callout_box(MARKED, "Label", avoid=avoid)
        size, mark = (box.tag.width, box.tag.height), mobject_region(box.mark)
        assert box.tag.get_center() == pytest.approx(tag_spot(size, mark, avoid=avoid, gap=0.08, clearance=0.2).center, abs=1e-9)
        assert box.steps == [box.mark] and isinstance(box.mark, RoundedRectangle) and not box.label_blocked
    edge = mobject_region(api.callout_box(MARKED, "Label").tag)
    touched = Region(edge.x0, edge.y1 - 0.04, edge.x1, edge.y1 + 3)       # a touch does not move it
    assert len(api.callout_box(MARKED, "Label", avoid=[touched], side="top").steps) == 1


@pytest.mark.parametrize("kind", ["box", "circle", "spotlight"])
@pytest.mark.parametrize("scale", [1.0, 0.5])
def test_a_label_that_would_cover_text_goes_to_free_space_with_a_line(ctx: None, kind: str, scale: float) -> None:
    def small(r: Region) -> Region:
        return Region(r.x0 * scale, r.y0 * scale, r.x1 * scale, r.y1 * scale)

    avoid, bounds = [small(r) for r in TABLE_CELLS], small(safe_area())
    made = api.callout(kind, small(MARKED), "A longer label", avoid=avoid, bounds=bounds, scale=scale)
    tag, (shape, leader) = mobject_region(made.tag), made.steps
    assert is_clear(tag, avoid, 0.05 * scale) and tag == _clamp(tag, bounds) and not made.label_blocked
    assert isinstance(leader, Line) and leader.get_stroke_width() == pytest.approx(2 * scale)
    assert leader.get_fill_opacity() == 0 and list(made.mark) == [shape, leader]
    start, end = leader.get_start(), leader.get_end()
    assert not any(_runs_through(start, end, a.inset(0.02 * scale)) for a in avoid)              # between the columns
    assert _overlap(tag, Region(end[0] - 0.01, end[1] - 0.01, end[0] + 0.01, end[1] + 0.01)) > 0
    if kind == "circle":                                                 # from the ring, not from the box around it
        assert (2 * start[0] / shape.width) ** 2 + (2 * start[1] / shape.height) ** 2 == pytest.approx(1)
    names = [type(a).__name__ for a in made.draw()]
    assert names == ["FadeIn" if kind == "spotlight" else "Create", "Create", "FadeIn"]


def test_a_line_may_cross_a_row_between_its_cells(ctx: None) -> None:
    rows = [Region(-2, y - 0.25, 2, y + 0.25) for y in (-1.4, -0.7, 0.7, 1.4)]        # as targets of a table
    cells, with_rows = (api.callout_box(MARKED, "A longer label", avoid=[*TABLE_CELLS, *more]) for more in ([], rows))
    assert with_rows.tag.get_center() == pytest.approx(cells.tag.get_center())


def test_a_callout_keeps_other_labels_off_its_line_but_not_off_the_room_beside_it(ctx: None) -> None:
    made = api.callout_box(MARKED, "A longer label", avoid=TABLE_CELLS)
    boxes, (start, end) = made.boxes(), made.leader.get_start_and_end()
    around = Region(*(f(b[k] for b in ((r.x0, r.y0, r.x1, r.y1) for r in boxes)) for k, f in enumerate((min, min, max, max))))
    assert [getattr(around, k) for k in ("x0", "y0", "x1", "y1")] == pytest.approx([getattr(made.extent(), k) for k in ("x0", "y0", "x1", "y1")])
    assert all(any(r.x0 < x < r.x1 and r.y0 < y < r.y1 for r in boxes) for x, y, _ in np.linspace(start, end, 50))
    assert sum(r.width * r.height for r in boxes) < 0.8 * around.width * around.height
    plain = api.callout_box(MARKED, "Label")
    assert plain.leader is None and len(plain.boxes()) == 2


def test_an_earlier_callout_is_dimmed_without_the_line_to_its_label(ctx: None) -> None:
    made = api.callout_box(MARKED, "A longer label", avoid=TABLE_CELLS)
    scene = SimpleNamespace(on_screen_parts=lambda callout: [*callout.steps, callout.tag])
    leaving = cls_of("screenshot")._leave(scene, made, "dim")
    assert [(type(a).__name__, a.mobject) for a in leaving] == [("Transform", made.steps[0]), ("FadeOut", made.steps[1]), ("FadeOut", made.tag)]


def test_a_label_keeps_its_side_while_a_place_is_free_there(ctx: None) -> None:
    left = api.callout_box(MARKED, "Label", avoid=TABLE_CELLS, side="left")
    assert mobject_region(left.tag).x1 < MARKED.x0 and len(left.steps) == 2
    wall = Region(-20, -20, -0.7, 20)
    other = api.callout_box(MARKED, "Label", avoid=[*TABLE_CELLS, wall], side="left")
    assert mobject_region(other.tag).x0 > -0.76 and is_clear(mobject_region(other.tag), [*TABLE_CELLS, wall])


def test_a_label_without_a_free_place_stays_and_warns(ctx: None, make_project, caplog: pytest.LogCaptureFixture) -> None:
    everywhere = [safe_area()]
    box = api.callout_box(MARKED, "Label", avoid=everywhere)
    spot = tag_spot((box.tag.width, box.tag.height), mobject_region(box.mark), avoid=everywhere, gap=0.08, clearance=0.2)
    assert box.label_blocked and box.tag.get_center() == pytest.approx(spot.center, abs=1e-9) and len(box.steps) == 1
    steps = [{"box": [0.1, 0.1, 0.3, 0.2], "label": "Free"},
             {"callouts": [{"box": [0, 0, 1, 0.99]}, {"box": [0.4, 0.4, 0.2, 0.1], "label": "In the box around it"}]},
             {"callouts": [{"box": [0, 0, 1, 0.44]}, {"box": [0, 0.56, 1, 0.44]}, {"box": [0.45, 0.47, 0.1, 0.06], "label": "A label too wide for the room beside the picture"}]}]
    laid_out(load(make_project, [shot(steps)]), "s")
    warnings = [r.getMessage() for r in caplog.records if "no free place" in r.getMessage()]
    assert warnings == ["scene 's' callout6: no free place for its label; shorten it or use kind: spotlight"]


# ----- params -------------------------------------------------------------------------------------------


def test_params_forms_of_steps_and_callouts() -> None:
    p = params()
    assert [len(s.callouts) for s in p.steps] == [1, 2, 2]
    assert p.steps[0].callouts[0].kind == "box" and p.steps[0].callouts[0].area == [0.1, 0.1, 0.3, 0.2]
    assert p.steps[1].callouts[0].kind == "arrow" and p.steps[2].previous == "keep"
    canonical = params(steps=[{"kind": "circle", "area": [0.5, 0.5], "label": "x"}])
    assert canonical.steps[0].callouts[0].kind == "circle"


@pytest.mark.parametrize(
    ("steps", "changes", "message"),
    [([{"box": [0.1, 0.1, 0.3]}], {}, r"area is \[x, y, w, h\] or \[x, y\]"),
     ([{"magnifier": [0.1, 0.1]}], {}, "magnifier needs an area with a size"),
     ([{"box": [0.1, 0.1, 0.2, 0.2], "curved": True}], {}, "only arrows can be curved"),
     ([{"box": [0.1, 0.1, 0.2, 0.2], "zoom": 3}], {}, "only for a magnifier"),
     ([{"box": [0.9, 0.1, 0.2, 0.2]}], {}, "not inside the image"),
     ([{"box": [0.1, 0.1, 0, 0.2]}], {}, "more than 0"),
     ([{"callouts": [], "focus": 9}], {}, "focus magnification"),
     ([{"star": [0.1, 0.1]}], {}, "star"),
     ([], {"frame": "tablet"}, "frame"),
     ([{"click": [0.5, 0.5], "box": [0, 0, 0.1, 0.1]}], {}, "box: a step with path:, click:, type: or at: takes its callouts under callouts:"),
     ([{"type": "x"}], {}, "type: needs at:"),
     ([{"at": [0, 0, 0.1, 0.1]}], {}, "at: is the field of type:"),
     ([{"type": " ", "at": [0, 0, 0.1, 0.1]}], {}, "at: is the field of type:"),
     ([{"type": "x", "at": [0, 0, 0.1, 0]}], {}, "at: the width and height must be more than 0"),
     ([{"click": [0.5, -0.1]}], {}, "click: coordinates cannot be negative"),
     ([{"click": [0.5, 0.1, 0.1, 0.1]}], {}, "click"),
     ([{"click": [1.5, 0.1]}], {}, r"steps\[0\].click: \[1.5, 0.1\] is not inside the image"),
     ([[], {"type": "x", "at": [0.9, 0, 0.2, 0.1]}], {}, r"steps\[1\].at: .* is not inside the image")],
)
def test_params_errors(steps: list[Any], changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(steps=steps, **changes)


def test_pixel_areas_are_checked_against_the_image(make_project) -> None:
    project = load(make_project, [shot([{"box": [100, 10, 80, 20]}], units="px")])  # the picture is 160 x 100
    problems = check_project(project)
    assert any("is not inside the image (160 x 100 px)" in p for p in problems)
    assert check_project(load(make_project, [shot([{"box": [10, 10, 80, 20]}], units="px")])) == []


@pytest.mark.parametrize(
    ("step", "changes", "message"),
    [({"path": "assets/none.png"}, {}, "steps[0].path: file not found: assets/none.png"),
     ({"path": "assets/next.svg"}, {}, "steps[0].path: assets/next.svg is an .svg, and screenshot draws pixels"),
     ({"path": "assets/tall.png"}, {}, "steps[0].path: assets/tall.png (100 x 160 px) has another shape than the first picture (160 x 100 px)"),
     ({"path": "assets/cut_off.png"}, {}, "steps[0].path: cannot read the picture assets/cut_off.png: "),
     ({"path": "assets/large.png"}, {"units": "px"}, "with units: px they must have the same size"),
     ({"click": [170, 20]}, {"units": "px"}, "steps[0].click: [170.0, 20.0] is not inside the image (160 x 100 px)"),
     ({"type": "x", "at": [10, 90, 20, 20]}, {"units": "px"}, "steps[0].at: [10.0, 90.0, 20.0, 20.0] is not inside the image"),
     ({"path": "assets/large.png"}, {}, None),
     ({"path": "assets/app.png", "click": [150, 20]}, {"units": "px"}, None)],
)
def test_the_pictures_and_places_of_steps_are_checked(make_project, step: dict[str, Any], changes: dict[str, Any], message: str | None) -> None:
    project = load(make_project, [shot([step], **changes)])
    for name, size in (("tall", (100, 160)), ("large", (320, 200))):
        Image.fromarray(quadrants(size)).save(project.root / "assets" / f"{name}.png")
    whole = (project.root / "assets" / "app.png").read_bytes()
    (project.root / "assets" / "cut_off.png").write_bytes(whole[: len(whole) // 2])
    problems = check_project(project)
    assert problems == [] if message is None else len(problems) == 1 and message in problems[0]


@pytest.mark.parametrize("name", ["assets/app.svg", "assets/APP.SVG"])
def test_an_svg_is_refused(make_project, name: str) -> None:
    project = load(make_project, [shot([{"box": [10, 10, 80, 20]}], units="px", path=name)])
    message = f"path: {name} is an .svg, and screenshot marks areas of pixels; save it as a PNG (or show it with an image scene)"
    assert check_project(project) == [f"scenes[0].params.{message}"]


def test_target_names() -> None:
    cls = cls_of("screenshot")
    assert cls.target_names(params(title="T")) == ["title", "image", "callout1", "callout:Search", "callout2", "callout:New",
                                                    "callout3", "callout4", "callout:Zoom", "callout5", "step1", "step2", "step3"]
    assert cls.target_names(params(steps=[[], {"box": [0, 0, 0.1, 0.1]}])) == ["image", "callout1", "step2"]
    assert cls.target_names(params(steps=[{"click": [0.5, 0.5]}, {"path": "b.png"}])) == ["image", "step1", "step2", "cursor"]
    assert cls.target_names(params(steps=[TYPING])) == ["image", "step1"]


def test_json_schema_accepts_every_form() -> None:
    doc = schema.params_schema(registry.get("screenshot"), [Theme()])
    assert errors(doc, {"path": "a.png", "steps": STEPS + [{"kind": "box", "area": [0, 0, 1, 1]}, []]}) == []
    assert errors(doc, {"path": "a.png", "steps": [{"click": [0.1, 0.2], "path": "b.png", **TYPING, "callouts": []}]}) == []
    assert errors(doc, {"path": "a.png", "steps": [{"click": [0.1, 0.2, 0.3]}]}) != []
    assert errors(doc, {"path": "a.png", "steps": [{"box": [0, 0, 1, 1], "colour": "red"}]}) != []
    assert errors(doc, {"path": "a.png", "steps": [{"kind": "star", "area": [0, 0]}]}) != []


# ----- rendering ---------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)], ids=["landscape", "portrait"])
@pytest.mark.parametrize("frame", ["none", "browser", "window", "phone"])
@pytest.mark.slow
def test_renders_in_every_frame_and_orientation(make_project, media: Path, size: tuple[int, int], frame: str) -> None:
    project = load(make_project, [shot(STEPS, title="A screenshot", frame=frame, url="example.org/page")])
    scene = render(project, "s", media, size)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    registered = sorted({n for t in scene.targets for n in t.names})
    assert registered == sorted(type(scene).target_names(scene.params))
    body = scene._body                                                  # (the frame of the render; Manim's config is restored)
    for k, made in enumerate(scene._callouts):
        for m in made:
            if m.tag is not None:   # labels inside the safe area, below the title
                tag = api.callout_area(m.tag)
                assert body.x0 - 0.01 <= tag.x0 and tag.x1 <= body.x1 + 0.01 and body.y0 - 0.01 <= tag.y0 and tag.y1 <= body.y1 + 0.01
    picture_box = api.callout_area(scene._picture)
    assert body.x0 - 1e-6 <= picture_box.x0 and picture_box.x1 <= body.x1 + 1e-6


@pytest.mark.render
@pytest.mark.parametrize(("previous", "shown", "faint"), [("fade", False, False), ("dim", True, True), ("keep", True, False)])
def test_previous_callouts_fade_dim_or_stay(make_project, media: Path, previous: str, shown: bool, faint: bool) -> None:
    project = load(make_project, [shot([{"box": [0.1, 0.1, 0.3, 0.2], "label": "A"}, {"circle": [0.6, 0.6, 0.2, 0.2]}], previous=previous)])
    scene = render(project, "s", media)
    first = scene.find_targets("callout1")[0].mobject
    assert bool(scene.on_screen_parts(first.mark)) == shown
    if faint:
        assert first.mark.get_stroke_opacity() == pytest.approx(0.35)
        assert not scene.on_screen_parts(first.tag)                     # labels go
    assert scene.is_shown("callout2")


@pytest.mark.slow
@pytest.mark.render
def test_focus_moves_the_camera_in_and_back(make_project, media: Path) -> None:
    steps = [{"callouts": [{"arrow": [0.3, 0.3], "label": "Here"}], "focus": True}, {"box": [0.6, 0.6, 0.2, 0.2]}]
    project = load(make_project, [shot(steps, previous="keep")])
    scene = render(project, "s", media, (320, 180))
    moves = [p for p in scene.play_log if "MoveCamera" in p.animations]
    assert [p.beat for p in moves] == ["s_b1", "s_b2"]
    assert scene.camera.frame.width == pytest.approx(scene.frame_width)
    focused = scene.find_targets("callout1")[0].mobject
    assert focused.tag.height < api.callout_label("Here").height * 0.75     # built for the zoom
    assert not scene.is_shown("callout1")                               # built for another camera: it left


@pytest.mark.slow
@pytest.mark.render
def test_landscape_picture_focuses_by_itself_in_a_vertical_frame(make_project, media: Path) -> None:
    """Step 57: a 16:10 screenshot in 9:16 was a thin strip; its callout steps now zoom in (the
    view centred on the picture vertically, kept on it sideways); not in 16:9, not with
    ``focus: false``."""
    steps = [{"box": [0.1, 0.1, 0.3, 0.2], "label": "Search"}, {"arrow": [0.9, 0.2], "label": "New"}]
    portrait = render(load(make_project, [shot(steps)]), "s", media, (90, 160))
    assert all(cam is not None for cam in portrait._cameras)
    pic = api.callout_area(portrait._picture)
    for width, (x, y) in portrait._cameras:
        height = width * 160 / 90                       # the frame's aspect (Manim's config is restored)
        assert height > pic.height and y == pytest.approx(pic.center[1])           # even bands
        assert pic.x0 - 1e-6 <= x - width / 2 and x + width / 2 <= pic.x1 + 1e-6    # on the picture
    landscape = render(load(make_project, [shot(steps)]), "s", media, (160, 90))
    assert landscape._cameras == [None, None]
    kept = render(load(make_project, [shot([{"callouts": steps[:1], "focus": False}])]), "s", media, (90, 160))
    assert kept._cameras == [None]


@pytest.mark.slow
@pytest.mark.render
def test_early_reveal_and_actions(make_project, media: Path) -> None:
    project = load(make_project, [{**shot(STEPS), "beats": beats([{"reveal": "step2"}], [{"zoom": "callout:Search"}], [{"dim": "image"}])}])
    scene = render(project, "s", media)
    names = [p.animations for p in scene.play_log if p.beat == "s_b2" and not p.wait]
    assert all("Create" not in n and "GrowArrow" not in n for n in names)   # step 2 was on screen already
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)


@pytest.mark.slow
@pytest.mark.render
def test_silent_scene_and_no_steps(make_project, media: Path) -> None:
    project = load(make_project, [{"id": "s", "type": "screenshot", "params": {"path": "assets/app.png", "steps": STEPS}, "duration": 2.0},
                                  {"id": "p", "type": "screenshot", "params": {"path": "assets/app.png", "frame": "phone"}, "beats": beats(None, None)}])
    scene = render(project, "s", media)
    assert all(scene.is_shown(f"callout{n}") for n in (4, 5))
    plain = render(project, "p", media, (90, 160))
    assert plain.is_shown("image") and float(plain.renderer.time) == pytest.approx(beat_total(plain), abs=1.5 / FPS)


APP_STEPS = [
    {"box": [0.1, 0.1, 0.3, 0.2]},
    {"click": [0.75, 0.25]},
    {"path": "assets/next.png", **TYPING, "callouts": [{"circle": [0.2, 0.2]}]},
    {"click": [0.25, 0.75]},
]


def load_app(make_project, steps: list[Any], *actions: Any, **changes: Any) -> Project:
    """A project whose ``assets/next.png`` is ``app.png`` turned upside down."""
    scene = shot(steps, **changes)
    if actions:
        scene["beats"] = beats(*actions)
    project = load(make_project, [scene])
    Image.fromarray(quadrants((160, 100))[::-1]).save(project.root / "assets" / "next.png")
    return project


@pytest.mark.parametrize(
    ("words", "size"),
    [("Buy milk", (4.0, 0.5)), ("x " * 80, (4.0, 0.5)), ("Buy milk", (1.0, 3.0)), ("7", (0.5, 0.5)), ("cafe\u0301", (4.0, 0.5)), ("नमस्ते क्षत्रिय", (4.0, 0.5))],
    ids=["short", "long", "tall_field", "square_field", "accent", "joined_letters"],
)
def test_typed_text_is_one_upright_line_inside_its_field(ctx, words: str, size: tuple[float, float]) -> None:
    area = Region(0.0, -size[1], size[0], 0.0)
    field = TypedField(" ".join(words.split()), area, picture(), Theme())
    x0, x1 = field.text.get_left()[0], field.text.get_right()[0]
    assert area.x0 < x0 < x1 < area.x1 and field.glyphs[0].get_x() <= field.glyphs[-1].get_x()   # not mirrored
    middle = np.median([(g.get_top()[1] + g.get_bottom()[1]) / 2 for g in field.glyphs])
    assert field.text.height < 0.8 * size[1] and abs(middle - area.center[1]) < 0.15 * size[1]
    assert np.ptp([g.get_bottom()[1] for g in field.glyphs]) < max(g.height for g in field.glyphs)   # one line


def test_a_step_about_a_picture_already_replaced_is_left_out(make_project) -> None:
    scene = laid_out(load_app(make_project, APP_STEPS), "s")
    scene._arrive(2)   # as {reveal: step3} does
    assert scene._step(0) == scene._step(1) == [] and scene._step(3) != []


def test_a_transparent_picture_leaves_late_under_the_next(make_project) -> None:
    project = load_app(make_project, APP_STEPS)
    pixels = quadrants((160, 100))
    pixels[:5, :5, 3] = 0
    Image.fromarray(pixels).save(project.root / "assets" / "next.png")
    scene = laid_out(project, "s")
    shares = {"picture": (0.0, 1.0)}
    comes, leaves = scene._use_app(2, shares)[:2]
    assert leaves.mobject is scene._img and leaves.rate_func(1.0) == 1
    seen = [1 - (1 - comes.rate_func(a)) * leaves.rate_func(a) for a in np.linspace(0, 1, 21)]
    assert min(seen) > 0.9


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)], ids=["landscape", "portrait"])
def test_steps_click_change_the_picture_and_type(make_project, media: Path, size: tuple[int, int]) -> None:
    scene = render(load_app(make_project, APP_STEPS), "s", media, size)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert sorted({n for t in scene.targets for n in t.names}) == sorted(type(scene).target_names(scene.params))
    click = api.callout_area([0.25, 0.75], scene._img).center
    assert scene._cursor.tip == pytest.approx(click)
    assert scene._cursor.height == pytest.approx(0.44 * scene.camera.frame.width / (128 / 9 if size[0] > size[1] else 8), rel=0.05)
    assert scene.on_screen_parts(scene._later[2]) and not scene.on_screen_parts(scene._img)      # replaced, not covered
    assert not scene.is_shown("callout1") and not any(scene.on_screen_parts(r) for r in scene._rings.values())
    field = scene._fields[2]
    assert scene.on_screen_parts(field) and all(g.get_fill_opacity() == 1 for g in field.glyphs) and field.caret.get_fill_opacity() == 0
    assert field.cover.get_fill_color().to_hex() == "#00FF00"                                    # of the second picture
    assert (scene._cameras[1] is not None) == (size[0] < size[1])                                # a click focuses by itself in 9:16

    assert [e.sound for e in scene.sfx_log] == ["click", "typing", "click"]
    plays = {p.beat: p for p in scene.play_log if "Ripple" in p.animations or "TypeText" in p.animations}
    first = plays["s_b2"]
    share = 0.6 if size[0] > size[1] else 1.4 / 1.8                                              # the glide (after the camera in 9:16) before the click
    assert scene.sfx_log[0].time == pytest.approx(first.start + share * (first.end - first.start), abs=1 / FPS)
    assert plays["s_b3"].start < scene.sfx_log[1].time < plays["s_b3"].end


@pytest.mark.slow
@pytest.mark.render
def test_an_action_plays_a_step_early_once_and_sounds_can_be_off(make_project, media: Path) -> None:
    project = load_app(make_project, APP_STEPS, None, [{"reveal": "step3", "at": 0.6}], None, None, pointer_sounds=False)
    scene = render(project, "s", media)
    assert scene.sfx_log == []
    typed = [p for p in scene.play_log if "TypeText" in p.animations]
    assert [p.beat for p in typed] == ["s_b2"]
    assert scene.on_screen_parts(scene._later[2]) and len([p for p in scene.play_log if "Ripple" in p.animations]) == 2


@pytest.mark.render
def test_missing_image_is_a_clear_error(make_project, media: Path) -> None:
    project = load(make_project, [shot([], 1)])
    (project.root / "assets" / "app.png").unlink()
    with pytest.raises(VidgenError, match="scene 's': path: file not found"):
        render(project, "s", media)


@pytest.mark.slow
@pytest.mark.render
def test_extending_callouts_example_renders(make_project, media: Path) -> None:
    text = (Path(__file__).resolve().parents[1] / "docs" / "EXTENDING.md").read_text(encoding="utf-8")
    code = re.search(r"\*\*Callouts\.\*\*.*?```python\n(.*?)```", text, re.S).group(1)
    root = make_project(minimal_config(scenes=[{"id": "a", "type": "annotated", "beats": beats(None, None, None)}], narration=NARRATION))
    (root / "extensions").mkdir(exist_ok=True)
    (root / "extensions" / "annotated.py").write_text("from vidgen.api import *\n\n\n" + code, encoding="utf-8")
    scene = render(Project.load(root), "a", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert len([m for m in scene.mobjects if isinstance(m, Arrow)]) == 1
