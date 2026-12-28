"""``labels:`` of the ``image`` scene: columns and rows without crossings, sides, validation, targets and
steps, the drawn scene per frame, and one tiny render."""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import beats, laid_out, plays, render
from test_builtin_scenes import cls_of, write_png
from test_comparison_table import safe_area_of
from test_quiz import SQUARE, TALL, WIDE, frame
from vidgen.cartoon.host_directing import RevealStep
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.scenes.image_labels import DOT_RADIUS, ImageLabel, LabelLayout, column_layout, column_sides, row_layout
from vidgen.theme import Theme

ROOM = Region(-6.6, -3.5, 6.6, 3.5)
TALL_ROOM = Region(-3.5, -6.5, 3.5, 6.5)
NAMES = ["Piston", "Valve", "Spark plug", "Crank", "Rod", "Wall", "Intake", "Belt", "Pump", "Sump"]


def label(at: tuple[float, float], side: str | None = None, text: str = "Part") -> ImageLabel:
    return ImageLabel(text=text, at=at, side=side)


def params_of(**params: Any) -> Any:
    return cls_of("image").validate_params({"path": "a.png", **params}, Theme())


def overlap(a: Region, b: Region) -> bool:
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 1e-6 and min(a.y1, b.y1) - max(a.y0, b.y0) > 1e-6


def crossing(one: Any, other: Any) -> bool:
    """Whether two segments cross, from the parameters of their intersection."""
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = *one, *other
    base = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx)
    if abs(base) < 1e-12:
        return False
    s = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / base
    t = ((cx - ax) * (by - ay) - (cy - ay) * (bx - ax)) / base
    return 1e-6 < s < 1 - 1e-6 and 1e-6 < t < 1 - 1e-6


def distance(point: tuple[float, float], line: Any) -> float:
    """How far ``point`` is from a segment, from points along it."""
    (ax, ay), (bx, by) = line
    return min(math.dist(point, (ax + (bx - ax) * k / 500, ay + (by - ay) * k / 500)) for k in range(501))


def assert_tidy(layout: LabelLayout | None, room: Region, aspect: float) -> None:
    assert layout is not None and not layout.tangled
    assert layout.picture.width / layout.picture.height == pytest.approx(aspect)
    for i, box in enumerate([layout.picture, *layout.boxes]):
        assert box.x0 >= room.x0 - 1e-6 and box.x1 <= room.x1 + 1e-6 and box.y0 >= room.y0 - 1e-6 and box.y1 <= room.y1 + 1e-6
        assert not any(overlap(box, other) for other in [layout.picture, *layout.boxes][:i])
    assert not any(crossing(a, b) for i, a in enumerate(layout.lines) for b in layout.lines[:i])


# ----- layout: boxes and points ------------------------------------------------------------------------


@pytest.mark.parametrize("count", range(1, 11))
def test_columns_do_not_cross_or_overlap(count: int) -> None:
    rng = random.Random(count)
    for _ in range(40):
        at = [(rng.random(), rng.random()) for _ in range(count)]
        sizes = [(rng.uniform(0.5, 3.4), rng.choice([0.25, 0.6])) for _ in at]
        sides = column_sides([label(p) for p in at])
        assert abs(sum(sides)) <= 1
        aspect = rng.choice([0.5, 1.5, 3.0])
        assert_tidy(column_layout(ROOM, aspect, at, sides, sizes), ROOM, aspect)


@pytest.mark.parametrize("count", range(1, 7))
def test_short_labels_in_rows_do_not_cross_or_overlap(count: int) -> None:
    rng = random.Random(count)
    for _ in range(40):
        at = [(rng.random(), rng.random()) for _ in range(count)]
        sizes = [(rng.uniform(0.5, 1.6), 0.27) for _ in at]
        aspect = rng.choice([0.5, 1.5, 3.0])
        assert_tidy(row_layout(TALL_ROOM, aspect, at, sizes), TALL_ROOM, aspect)


def test_labels_swap_until_their_lines_do_not_cross() -> None:
    # the lowest label pushes the others above their parts: in the parts' order the line to the far
    # part would cross the one that comes down to the near part
    at = [(0.05, 0.9), (0.05, 0.86), (0.45, 0.88)]
    layout = column_layout(ROOM, 1.5, at, [-1] * 3, [(1.0, 0.6)] * 3)
    assert_tidy(layout, ROOM, 1.5)
    assert layout is not None and layout.boxes[2].y0 > layout.boxes[1].y0 > layout.boxes[0].y0


def test_a_line_does_not_run_over_the_dot_of_another_part() -> None:
    # parts at one height (or above one another), the far one listed first or last
    for xs in ([0.6, 0.9], [0.9, 0.6]):
        columns = column_layout(ROOM, 1.5, [(x, 0.5) for x in xs], [1, 1], [(1.0, 0.3)] * 2)
        rows = row_layout(TALL_ROOM, 1.5, [(0.5, 0.5 - x / 2) for x in xs], [(1.0, 0.3)] * 2)
        for layout, room in ((columns, ROOM), (rows, TALL_ROOM)):
            assert_tidy(layout, room, 1.5)
            assert layout is not None
            far, near = (layout.lines[xs.index(x)] for x in ((0.6, 0.9) if layout is columns else (0.9, 0.6)))
            assert distance(near[1], far) > DOT_RADIUS


def test_what_does_not_fit_has_no_layout() -> None:
    at = [(0.2, 0.1 * i) for i in range(10)]
    assert column_layout(ROOM, 1.5, at, [-1] * 10, [(1.0, 0.6)] * 10) is None
    assert row_layout(TALL_ROOM, 1.5, at, [(3.2, 0.3)] * 10) is None
    assert row_layout(Region(-3.5, -1.5, 3.5, 1.5), 1.0, [(0.2, 0.0), (0.2, 1.0)], [(2.0, 0.9)] * 2) is None   # too little picture left


def test_column_sides() -> None:
    def sides(*labels: ImageLabel) -> str:
        return "".join("L" if side < 0 else "R" for side in column_sides(labels))

    assert sides(label((0.2, 0.5)), label((0.5, 0.5))) == "LR"
    assert sides(label((0.1, 0)), label((0.45, 0)), label((0.3, 0)), label((0.4, 0))) == "LRLR"   # nearest the middle change over
    assert sides(label((0.9, 0), "left"), label((0.1, 0), "right")) == "LR"
    assert sides(*[label((0.4, 0.1 * i), "left") for i in range(3)]) == "LLL"                    # written sides stay
    assert sides(label((0.45, 0), "left"), label((0.1, 0)), label((0.2, 0))) == "LLR"


def test_a_side_without_labels_takes_no_room() -> None:
    one = column_layout(ROOM, 1.8, [(0.2, 0.5)], [-1], [(3.0, 0.3)])
    both = column_layout(ROOM, 1.8, [(0.2, 0.5), (0.8, 0.5)], [-1, 1], [(3.0, 0.3)] * 2)
    assert one is not None and both is not None
    assert one.picture.width > both.picture.width + 2 and one.picture.x1 == pytest.approx(ROOM.x1)


# ----- params, targets, steps ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"fit": "cover"}, "labels: name parts of a whole, still picture; remove fit: cover"),
        ({"ken_burns": True}, "remove ken_burns"),
        ({"labels": [{"text": " ", "at": [0, 0]}]}, "must not be blank"),
        ({"labels": [{"text": "x", "at": [0, 1.2]}]}, "less than or equal to 1"),
        ({"labels": [{"text": "x", "at": [0, 0], "side": "top"}]}, "'left' or 'right'"),
        ({"labels": [{"text": "x", "at": [0, 0]}] * 11}, "at most 10 items"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**{"labels": [{"text": "x", "at": [0.5, 0.5]}], **params})
    assert message in str(caught.value)


def test_labels_go_with_the_other_params() -> None:
    labels = [{"text": "x", "at": [0.5, 0.5]}]
    assert params_of(labels=labels, caption="c", redact=[[0, 0, 0.1, 0.1]]).labels
    assert params_of(labels=labels, path="a.svg", draw=True).labels
    assert params_of(labels=labels, path=None, generate="an engine").labels


def test_targets_and_steps() -> None:
    cls = cls_of("image")
    named = params_of(caption="c", labels=[{"text": "Piston", "at": [0, 0]}, {"text": "Spark plug", "at": [1, 1]}])
    assert cls.target_names(named) == ["image", "caption", "label1", "label:Piston", "label2", "label:Spark plug"]
    assert cls.reveal_steps(named) == [RevealStep("image"), RevealStep("label1"), RevealStep("label2")]
    assert cls.reveal_steps(params_of(caption="c")) == []


# ----- the scene ---------------------------------------------------------------------------------------


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "image", "params": {"path": "assets/pic.png", **params}, "beats": scene_beats or beats(None)}
    root = make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}))
    write_png(root / "assets" / "pic.png", (150, 100))
    return Project.load(root)


@pytest.mark.parametrize("size", [WIDE, SQUARE, TALL], ids=["16:9", "1:1", "9:16"])
def test_the_scene_is_inside_the_safe_area(make_project: Any, tmp_path: Path, size: tuple[int, int], caplog: pytest.LogCaptureFixture) -> None:
    labels = [{"text": name, "at": [0.15 + 0.17 * i, 0.9 - 0.2 * i]} for i, name in enumerate(NAMES[:5])]
    with frame(size, tmp_path):
        scene = laid_out(load(make_project, caption="An engine", labels=labels), "s")
    picture, caption, *marks = [t.mobject for t in scene.targets]
    assert len(marks) == 5 and not caplog.records
    assert all(safe_area_of(size).contains(m, tolerance=0.05) for m in (picture, caption, *marks))
    assert caption.get_top()[1] < min(m.get_bottom()[1] for m in (picture, *marks))
    for spec, (dot, _, _) in zip(labels, marks):   # the dots stand on the parts
        x, y = spec["at"]
        assert dot.get_x() == pytest.approx(picture.get_left()[0] + x * picture.width, abs=0.01)
        assert dot.get_y() == pytest.approx(picture.get_top()[1] - y * picture.height, abs=0.01)


def test_labels_shrink_together_and_warn_below_the_readable_size(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    def capitals(text: str) -> set[float]:
        labels = [{"text": "Hub", "at": [0.2, 0.2]}, {"text": text, "at": [0.8, 0.8]}]
        with frame(SQUARE, tmp_path):
            scene = laid_out(load(make_project, labels=labels), "s")
        return {round(t.mobject[2][0][0].height, 3) for t in scene.targets[1:]}

    (usual,) = capitals("Hinge")
    assert not caplog.records
    (small,) = capitals("Hyperparathyroidectomyscar")
    assert small < usual and "at the readable size; shorten them or show fewer" in caplog.text


def test_crossing_lines_are_reported(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    labels = [{"text": "A", "at": [0.9, 0.4], "side": "left"}, {"text": "B", "at": [0.9, 0.6], "side": "left"}, {"text": "C", "at": [0.88, 0.5], "side": "right"}]
    crossed = [{**labels[0], "at": [0.9, 0.0]}, {**labels[1], "at": [0.9, 0.02]}, {**labels[2], "at": [0.1, 0.01]}]
    with frame(WIDE, tmp_path):
        laid_out(load(make_project, labels=labels), "s")
        assert not caplog.records
        laid_out(load(make_project, labels=crossed), "s")
    assert "scene 's': a label's line crosses another one or a text; change or remove a label's side" in caplog.text


@pytest.mark.render
def test_render_one_label_per_beat(make_project: Any, tmp_path: Path) -> None:
    labels = [{"text": name, "at": [0.3 + 0.2 * i, 0.5]} for i, name in enumerate(NAMES[:3])]
    acts = beats(None, None, [{"highlight": "label:Piston"}, {"dim": "label2"}])
    acts[1]["reveals"] = 2
    scene = render(load(make_project, acts, caption="c", labels=labels), "s", tmp_path)
    assert plays(scene, "s_b1") == [("FadeIn", "FadeIn")]
    assert plays(scene, "s_b2") == [("FadeIn", "Create", "FadeIn")] * 2
    assert all(scene.is_shown(t) for t in scene.targets)
    piston, valve = (scene.find_targets(name)[0].mobject for name in ("label1", "label2"))
    highlight = scene.theme.color("highlight").upper()
    assert all(part.get_color().to_hex().upper() == highlight for part in (piston[0], piston[1], piston[2][0][0]))
    assert [round(float(part.get_fill_opacity()), 2) for part in (valve[0], valve[2][0][0])] == [0.45, 0.45]
    assert float(valve[1].get_stroke_opacity()) == pytest.approx(0.45)
