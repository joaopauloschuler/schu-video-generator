"""Scene type ``photos``: the grid per frame, sizes that never stretch a picture, one label size,
validation, targets and steps, the room beside a ``side_picture``, and two tiny renders."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest
from PIL import Image

from conftest import minimal_config
from test_actions import FPS, apply_beat_actions, beats, laid_out, plays, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_fingerprint_assets import stale
from test_pictures import save_photo
from test_quiz import SQUARE, TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.cartoon.host_directing import RevealStep
from vidgen.cli import project_problems
from vidgen.pictures import open_upright, upright_size
from vidgen.project import Project
from vidgen.regions import Region
from vidgen.theme import Theme

RED, GREEN, BLUE = (220, 30, 30), (30, 200, 60), (40, 60, 230)
#: Picture name -> its size; every one is a red, a green and a blue band side by side.
FILES = {"wide": (240, 90), "tall": (90, 200), "photo": (150, 100), "square": (120, 120)}
NAMES = ["Harbour", "Hill", "Bridge", "Hut", "Beach", "Field"]


def item(name: str, label: str = "", **extra: Any) -> dict[str, Any]:
    return {"path": f"assets/{name}.png", **({"label": label} if label else {}), **extra}


def items(count: int, labels: bool = True, **extra: Any) -> list[dict[str, Any]]:
    files = list(FILES) * 2
    return [item(files[i], NAMES[i] if labels else "", **extra) for i in range(count)]


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, config: dict[str, Any] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "photos", "params": params, "beats": scene_beats or beats(None)}
    root = make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0}, **(config or {})))
    (root / "assets").mkdir(exist_ok=True)
    for name, (width, height) in FILES.items():
        pixels = np.zeros((height, width, 3), dtype=np.uint8)
        for color, part in zip((RED, GREEN, BLUE), np.array_split(np.arange(width), 3)):
            pixels[:, part] = color
        Image.fromarray(pixels).save(root / "assets" / f"{name}.png")
    return Project.load(root)


def params_of(**params: Any) -> Any:
    return cls_of("photos").validate_params(params, Theme())


def cells_of(project: Project) -> list[Any]:
    """The scene's ``Group(picture, label?)`` per item, placed in the safe area (inside a ``frame``)."""
    scene = registry.get("photos").cls(project.scene("s"), project, extensions.activate(project))
    return scene._layout(scene.safe_area)


def rows_of(cells: list[Any]) -> list[int]:
    """How many pictures each row has, from the top."""
    bottoms = [round(float(cell[0].get_bottom()[1]), 1) for cell in cells]
    return [bottoms.count(y) for y in sorted(set(bottoms), reverse=True)]


def apart(a: Any, b: Any) -> bool:
    return bool(a.get_right()[0] <= b.get_left()[0] or b.get_right()[0] <= a.get_left()[0]
                or a.get_bottom()[1] >= b.get_top()[1] or b.get_bottom()[1] >= a.get_top()[1])


# ----- layout (nothing rendered) ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("size", "rows"),
    [(WIDE, {2: [2], 3: [3], 4: [2, 2], 5: [3, 2], 6: [3, 3]}),
     (TALL, {2: [1, 1], 3: [1, 1, 1], 4: [2, 2], 5: [2, 2, 1], 6: [2, 2, 2]}),
     (SQUARE, {2: [1, 1], 3: [2, 1], 4: [2, 2], 5: [3, 2], 6: [3, 3]})],
    ids=["16:9", "9:16", "1:1"],
)
@pytest.mark.parametrize("count", [2, 3, 4, 5, 6])
def test_grid(make_project: Any, tmp_path: Path, size: tuple[int, int], rows: dict[int, list[int]], count: int) -> None:
    project = load(make_project, items=items(count))
    with frame(size, tmp_path):
        cells = cells_of(project)
        assert rows_of(cells) == rows[count]
        assert all(safe_area_of(size).contains(part, tolerance=0.02) for cell in cells for part in cell)
        parts = [part for cell in cells for part in cell]
        assert all(apart(a, b) for i, a in enumerate(parts) for b in parts[:i])
        pictures = [cell[0] for cell in cells]
        assert len({(round(p.width, 3), round(p.height, 3)) for p in pictures}) == 1
        assert 0.74 <= pictures[0].width / pictures[0].height <= 1.79
        last = [cell[0].get_x() for cell in cells][-rows[count][-1]:]
        assert sum(last) == pytest.approx(0, abs=0.05)   # the last row is centred


def test_under_a_heading_four_pictures_stand_in_one_row(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, items=items(4))
    with frame(WIDE, tmp_path):
        scene = registry.get("photos").cls(project.scene("s"), project, extensions.activate(project))
        assert rows_of(scene._layout(scene.region("body"))) == [4]


def test_contain_shows_whole_pictures_standing_on_one_line(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, items=items(3, fit="contain"))
    with frame(WIDE, tmp_path):
        pictures = [cell[0] for cell in cells_of(project)]
    for picture, (width, height) in zip(pictures, FILES.values()):
        assert picture.width / picture.height == pytest.approx(width / height, rel=0.01)
    assert len({round(p.get_bottom()[1], 1) for p in pictures}) == 1


def test_a_long_label_shrinks_every_label(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    def capitals(label: str, width: float, height: float) -> set[float]:
        """The heights of the labels' first letters, an H each, in a room of that size."""
        project = load(make_project, items=[item("wide", "Hill"), item("tall", label)])
        with frame(WIDE, tmp_path):
            scene = registry.get("photos").cls(project.scene("s"), project, extensions.activate(project))
            return {round(cell[1][0][0].height, 3) for cell in scene._layout(Region(0, 0, width, height))}

    long = "Hut of the shepherds in the valley"
    (usual,), (small,) = capitals("Hut", 6, 4), capitals(long, 6, 4)
    assert small < usual and not caplog.records
    (tiny,) = capitals(long, 2, 1)
    assert tiny < small and "the labels do not fit under the pictures at the readable size" in caplog.text


def test_a_slideshow_has_one_place(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, layout="slideshow", items=items(4))
    with frame(WIDE, tmp_path):
        cells = cells_of(project)
    assert len({tuple(np.round(cell[0].get_center(), 2)) for cell in cells}) == 1
    assert cells[0][0].height > 5 and cells[0][0].width / cells[0][0].height == pytest.approx(16 / 9, rel=0.01)


def test_focus_chooses_the_part_that_is_kept(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, items=[item("wide", focus=[0, 0.5]), item("wide"), item("wide", focus=[1, 0.5])])
    with frame((160, 90), tmp_path):
        middles = [cell[0].pixel_array[cell[0].pixel_array.shape[0] // 2] for cell in cells_of(project)]
    for row, color, column in zip(middles, (RED, GREEN, BLUE), (1, len(middles[0]) // 2, -2)):
        assert np.abs(row[column, :3].astype(int) - color).max() <= 3


def test_a_side_picture_leaves_room(make_project: Any, tmp_path: Path) -> None:
    overlay = {"type": "side_picture", "id": "ada", "image": "assets/tall.png"}
    project = load(make_project, heading="Views", items=items(3), config={"overlays": [overlay]})
    for size in (WIDE, TALL):
        with frame(size, tmp_path):
            scene = laid_out(project, "s")
        (box,) = [Region(o.get_left()[0], o.get_bottom()[1], o.get_right()[0], o.get_top()[1]) for o in scene.overlay_layer.mobjects]
        drawn = [t.mobject for t in scene.targets]
        assert len(drawn) == 4
        assert max(m.get_right()[0] for m in drawn) < box.x0 if size == WIDE else max(m.get_top()[1] for m in drawn) < box.y0


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_upright_size(tmp_path: Path, orientation: int) -> None:
    path = save_photo(tmp_path / "photo.jpg", orientation)
    assert upright_size(path) == open_upright(path).size == (80, 48)


@pytest.mark.parametrize("change", [{"action": "dim"}, {"action": "highlight", "style": ["color", "box"]}], ids=["dim", "highlight"])
def test_undoing_an_action_on_an_earlier_slide_does_not_bring_it_back(make_project: Any, tmp_path: Path, change: dict[str, Any]) -> None:
    acts = beats([{**change, "target": "item1", "until": "s_b3"}], None, None)
    project = load(make_project, acts, layout="slideshow", items=items(3))
    with frame((160, 90), tmp_path):
        scene = laid_out(project, "s")
        first, second, _ = scene.targets
        (use,) = scene._actions.uses
        pixels = first.mobject[0].pixel_array.copy()
        for animations in (lambda: scene.entrance(first), lambda: use.action.apply(scene, [first]), lambda: scene.entrance(second)):
            scene._apply_now(animations())
        assert not np.array_equal(first.mobject[0].pixel_array, pixels)
        scene._apply_now(use.action.revert(scene, [first]))
        assert [scene.is_shown(t) for t in (first, second)] == [False, True]
        assert np.abs(first.mobject[0].pixel_array.astype(int) - pixels).max() <= 1   # as before, should it be shown again


def test_a_highlight_does_not_go_back_to_an_earlier_slide(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, beats(None, [{"highlight": "item1"}], [{"highlight": "item3"}]), layout="slideshow", items=items(3))
    with frame((160, 90), tmp_path):
        scene = laid_out(project, "s")
        for target in scene.targets[:2]:
            scene.settle_steps([scene.entrance(target)])
        shown = []
        for beat in ("s_b2", "s_b3"):
            apply_beat_actions(scene, beat)
            shown.append([scene.is_shown(target) for target in scene.targets])
        assert shown == [[False, True, False], [False, False, True]]   # item3 has not been shown yet


# ----- params, targets, files ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"items": items(1)}, "at least 2 items"),
        ({"items": items(4) + items(3)}, "at most 6 items"),
        ({"items": items(2), "highlight": 2}, "highlight: index 2 out of range (0..1)"),
        ({"items": items(2), "highlight": "Hut"}, "highlight: 'Hut' is not one of the labels"),
        ({"items": items(2), "highlight": 0, "layout": "slideshow"}, "highlight: works in layout: grid only"),
        ({"items": [item("wide", focus=[1.2, 0]), item("tall")]}, "less than or equal to 1"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**params)
    assert message in str(caught.value)


def test_a_blank_label_is_no_label() -> None:
    assert params_of(items=[item("wide", " "), item("tall", "Hut")]).item_names() == [["item1"], ["item2", "item:Hut"]]


def test_reveal_steps_for_a_host() -> None:
    cls = cls_of("photos")
    assert cls.reveal_steps(params_of(items=items(2))) == [RevealStep("item1"), RevealStep("item2")]
    assert cls.reveal_steps(params_of(items=items(2), highlight="Harbour"))[-1] == RevealStep("item1", closing=True)


def test_file_problems_name_the_item(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, items=[item("wide"), item("gone"), {"path": "assets/logo.svg"}, item("broken")])
    (project.root / "assets" / "broken.png").write_bytes(b"no picture")
    found = {p.location: p.message for p in project_problems(project)}
    assert list(found) == [f"scenes[0].params.items[{i}].path" for i in (1, 2, 3)]
    assert [part in message for part, message in zip(("not found", ".svg", "cannot read"), found.values())] == [True] * 3


def test_a_picture_cut_short_is_a_problem(make_project: Any) -> None:
    project = load(make_project, items=items(2))
    path = project.root / "assets" / "tall.png"
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (200, 90, 3), dtype=np.uint8)).save(path)
    path.write_bytes(path.read_bytes()[:20_000])
    [problem] = project_problems(project)
    assert problem.location == "scenes[0].params.items[1].path" and problem.message.startswith("cannot read the picture assets/tall.png: ")


def test_a_changed_picture_makes_the_render_stale(make_project: Any) -> None:
    assert stale(load(make_project, items=items(2)), "assets/tall.png") == {"s"}


# ----- rendering -------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_a_grid_shows_one_more_per_beat_and_dims_for_the_highlight(make_project: Any, tmp_path: Path) -> None:
    project = load(make_project, beats(None, None, None), heading="Views", items=items(2), highlight="Hill")
    scene = render(project, "s", tmp_path / "media")
    assert [len(plays(scene, f"s_b{i}")) for i in (1, 2, 3)] == [1, 1, 1]
    heading, first, second = scene.targets
    assert all(scene.is_shown(t) for t in (heading, first, second))
    tops = [int(t.mobject[0].pixel_array[..., 3].max()) for t in (first, second)]
    assert tops == [round(255 * scene.dimmed_opacity), 255]


@pytest.mark.render
@pytest.mark.slow
def test_a_slideshow_changes_without_a_dip_to_the_background(make_project: Any, tmp_path: Path) -> None:
    """Both ``cover`` pictures are green in the middle, so it stays green while they change (here early, by an action)."""
    acts = beats([{"reveal": "item2", "at": 0.5}], None, None)
    project = load(make_project, acts, layout="slideshow", items=[item("square", "Hill"), item("photo", "Hut"), item("tall", "Hall", fit="contain")])
    scene = render(project, "s", tmp_path / "media")
    assert [scene.is_shown(t) for t in scene.targets] == [False, False, True]
    assert plays(scene, "s_b2") == [] and len(plays(scene, "s_b1")) == 2
    with av.open(str(scene.renderer.file_writer.movie_file_path)) as video:
        middles = [frame.to_ndarray(format="rgb24")[45, 80].astype(int) for frame in video.decode(video=0)]
    until = round(scene.beat_starts()[2] * FPS)
    assert until > 10 and all(np.abs(color - GREEN).max() <= 12 for color in middles[3:until])
