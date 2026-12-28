"""The ``side_picture`` overlay: its place per format, beside captions and a host, how the picture
fills it, validation, fingerprints and translation, and a tiny render. Also ``image`` scenes with
``fit: contain`` in the room a host or an overlay leaves."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from conftest import minimal_config
from test_host import built_scene
from test_overlays import BULLETS, NARRATION, objects_of, render
from test_picture_in_picture import TALL, WIDE, Drawn, silent
from vidgen import extensions
from vidgen.cli import project_problems
from vidgen.errors import VidgenError
from vidgen.output_guard import config_files
from vidgen.overlays import RESERVE_GAP, avoid, mobject_region
from vidgen.project import Project, confinement_problems
from vidgen.regions import Region
from vidgen.render.fingerprint import scene_fingerprint

SQUARE = (180, 180)
PIXEL = 8 / 180   # units, in every one of the three frames
RED, GREEN, BLUE = (220, 30, 30), (30, 200, 60), (40, 60, 230)


def own_photo(**options: Any) -> dict[str, Any]:
    """The overlay as a scene adds it for itself (it is named by its key there)."""
    return {"type": "side_picture", "image": "photos/ada.png", **options}


def photo(**options: Any) -> dict[str, Any]:
    return own_photo(id="photo", **options)


def spoken(sid: str = "b", **extra: Any) -> dict[str, Any]:
    return {"id": sid, "type": "bullets", "params": BULLETS, "beats": [{"text": "A beat of narration for the captions."}], **extra}


def photo_project(make_project: Any, overlays: Sequence[dict[str, Any]], scenes: Sequence[dict[str, Any]] = (silent("b"),), size: tuple[int, int] = WIDE,
                  **config: Any) -> Project:
    """A project whose picture is 90 x 30: a red, a green and a blue square side by side."""
    root = make_project(minimal_config(scenes=list(scenes), overlays=list(overlays), narration=NARRATION,
                                       format={"width": size[0] * 4, "height": size[1] * 4}, **config))
    (root / "photos").mkdir(exist_ok=True)
    pixels = np.zeros((30, 90, 3), dtype=np.uint8)
    pixels[:, :30], pixels[:, 30:60], pixels[:, 60:] = RED, GREEN, BLUE
    Image.fromarray(pixels).save(root / "photos" / "ada.png")
    return Project.load(root)


def parts(drawn: Drawn) -> tuple[Region, ...]:
    """The boxes of the reserved column, the picture and, if any, the caption."""
    column, shown = drawn.layer.mobjects[drawn.layer.overlays.index(drawn.overlays["photo"])].submobjects
    return tuple(mobject_region(m) for m in (column, *shown.submobjects))  # type: ignore[misc]


def close(region: Region, *sides: float) -> bool:
    return (region.x0, region.y0, region.x1, region.y1) == pytest.approx(sides, abs=PIXEL)


# ----- its place -------------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [WIDE, SQUARE])
@pytest.mark.parametrize("side", ["right", "left"])
def test_a_column_beside_the_scene(make_project: Any, size: tuple[int, int], side: str) -> None:
    drawn = Drawn(photo_project(make_project, [photo(side=side)], size=size), "b", size)
    area, box = drawn.safe, drawn.boxes["photo"]
    width = 0.38 * area.width
    x0 = area.x1 - width if side == "right" else area.x0
    assert box is not None and close(box, x0, area.y0, x0 + width, area.y1)
    free = avoid(area, box)
    assert (free.y0, free.y1) == (area.y0, area.y1)
    assert free.width == pytest.approx(area.width - width - RESERVE_GAP, abs=PIXEL)


@pytest.mark.parametrize("extra", [{}, {"shorts": True}])
def test_a_band_above_the_scene_in_portrait(make_project: Any, extra: dict[str, Any]) -> None:
    drawn = Drawn(photo_project(make_project, [photo(side="left", width=0.3)], size=TALL, **extra), "b", TALL)
    area, box = drawn.shorts, drawn.boxes["photo"]
    assert ("shorts" in extra) == (area != drawn.safe)
    assert box is not None and close(box, area.x0, area.y1 - 0.3 * area.height, area.x1, area.y1)
    free = avoid(area, box)
    assert (free.x0, free.x1, free.y0) == (area.x0, area.x1, area.y0)


@pytest.mark.parametrize("size", [WIDE, TALL, SQUARE])
@pytest.mark.parametrize("position", ["bottom", "top"])
def test_it_keeps_clear_of_captions(make_project: Any, size: tuple[int, int], position: str) -> None:
    drawn = Drawn(photo_project(make_project, [photo(), {"type": "captions", "position": position}], [spoken()], size), "b", size)
    box, captions, area = drawn.boxes["photo"], drawn.boxes["captions"], drawn.safe
    assert box is not None and captions is not None
    if position == "bottom":
        assert box.y0 >= captions.y1 + RESERVE_GAP - PIXEL and box.y1 == pytest.approx(area.y1, abs=PIXEL)
    else:
        assert box.y1 <= captions.y0 - RESERVE_GAP + PIXEL and (size == TALL or box.y0 == pytest.approx(area.y0, abs=PIXEL))
    free = area
    for reserved in (box, captions):   # as the scene does: the captions' room and the picture's, nothing more
        free = avoid(free, reserved)
    assert free.width * free.height > 0.3 * area.width * area.height


@pytest.mark.parametrize("size", [WIDE, TALL])
def test_a_host_stands_in_the_room_left(make_project: Any, size: tuple[int, int]) -> None:
    project = photo_project(make_project, [photo(), {"type": "captions"}], [spoken()], size, characters=[{"name": "dot"}], host="dot")
    scene, area = built_scene(project.root, size, "b")
    picture, captions, host = (mobject_region(m) for m in (*scene.overlay_layer.mobjects, scene.host))
    assert picture is not None and captions is not None and host is not None
    assert host.y0 >= captions.y1
    if size == WIDE:
        assert area.x1 < host.x0 and host.x1 < picture.x0
    else:
        assert area.y0 > host.y0 and area.y1 < picture.y0 and host.y1 < picture.y0


# ----- the picture -----------------------------------------------------------------------------------


def colors(drawn: Drawn) -> tuple[np.ndarray, np.ndarray]:
    """The overlay's pixels in the picture's box, and in the whole column."""
    out = []
    pixels = drawn.rgba(0.0)
    for box in reversed(parts(drawn)[:2]):
        left, right = (round(drawn.size[0] / 2 + x / PIXEL) for x in (box.x0, box.x1))
        top, bottom = (round(drawn.size[1] / 2 - y / PIXEL) for y in (box.y1, box.y0))
        out.append(pixels[top:bottom, left:right])
    return out[0], out[1]


def test_cover_fills_the_column_and_cuts_both_sides(make_project: Any) -> None:
    drawn = Drawn(photo_project(make_project, [photo()]), "b")
    column, picture = parts(drawn)
    assert close(picture, column.x0, column.y0, column.x1, column.y1)
    shown, _ = colors(drawn)
    height, width = shown.shape[:2]
    assert np.abs(shown[height // 2, 1:-1, :3].astype(int) - GREEN).max() <= 3   # the picture's middle third only
    assert max(shown[0, 0, 3], shown[-1, -1, 3]) < 10   # round corners
    assert shown[0, width // 2, 3] == shown[-1, width // 2, 3] == shown[height // 2, 0, 3] == shown[height // 2, -1, 3] == 255


def test_contain_shows_the_whole_picture_and_reserves_the_column(make_project: Any) -> None:
    drawn = Drawn(photo_project(make_project, [photo(fit="contain")]), "b")
    column, picture = parts(drawn)
    assert picture.width == pytest.approx(column.width, abs=PIXEL) and picture.height == pytest.approx(column.width / 3, abs=PIXEL)
    assert picture.center == pytest.approx(column.center, abs=PIXEL)
    assert close(drawn.boxes["photo"], column.x0, column.y0, column.x1, column.y1)  # type: ignore[arg-type]
    shown, whole = colors(drawn)
    middle = shown[shown.shape[0] // 2, :, :3].astype(int)
    for at, color in ((3, RED), (len(middle) // 2, GREEN), (-4, BLUE)):
        assert np.abs(middle[at] - color).max() <= 6
    assert whole[0, :, 3].max() == 0   # the rest of the column is only reserved


@pytest.mark.parametrize("size", [WIDE, TALL])
@pytest.mark.parametrize("fit", ["cover", "contain"])
def test_the_caption_is_under_the_picture_in_the_column(make_project: Any, size: tuple[int, int], fit: str) -> None:
    drawn = Drawn(photo_project(make_project, [photo(fit=fit, caption="Ada Lovelace, painted in 1840")], size=size), "b", size)
    column, picture, caption = parts(drawn)
    assert caption.y1 == pytest.approx(picture.y0 - 0.2, abs=PIXEL)
    assert column.x0 <= caption.x0 and caption.x1 <= column.x1 and caption.y0 >= column.y0 - 1e-6 and picture.y1 <= column.y1 + PIXEL
    assert caption.center[0] == pytest.approx(picture.center[0], abs=PIXEL)


# ----- validation ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("overlay", "problem"), [
    (photo(), None),
    ({"type": "side_picture"}, "overlays[0].image: Field required"),
    (photo(image="photos/no.png"), "overlays[0].image: file not found: photos/no.png"),
    (photo(image="photos/ada.svg"), "overlays[0].image: photos/ada.svg is an .svg, and this overlay draws pixels; save it as a PNG"),
    (photo(image="video.yaml"), "overlays[0].image: unsupported image type '.yaml'"),
    (photo(width=0.6), "overlays[0].width: Input should be less than or equal to 0.5"),
    (photo(side="top"), "overlays[0].side: "),
])
def test_validation(make_project: Any, overlay: dict[str, Any], problem: str | None) -> None:
    found = [str(p) for p in project_problems(photo_project(make_project, [overlay])) if p.location.startswith("overlays")]
    assert found == [] if problem is None else len(found) == 1 and found[0].startswith(problem), found


def test_a_full_frame_scene_type_has_no_room_for_it(make_project: Any) -> None:
    scenes = [silent("b"), {"id": "end", "type": "card", "params": {"design": "minimal", "title": "The end"}, "duration": 2}]

    def problems(overlay: dict[str, Any], **last: Any) -> list[str]:
        project = photo_project(make_project, [overlay], [scenes[0], {**scenes[1], **last}])
        return [str(p) for p in project_problems(project) if p.location.startswith("overlays")]

    (found,) = problems(photo())
    assert found.startswith("overlays[0]: scene 'end' (type card) fills the whole frame") and "put end in the overlay's exclude" in found and "`overlays: {side_picture: false}`" in found
    assert problems(photo(exclude=["end"])) == problems(photo(), overlays={"photo": False}) == []


def test_a_missing_picture_stops_a_render_before_it_draws(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen.render import pipeline

    monkeypatch.setattr(pipeline, "_render_scenes", lambda *a, **k: pytest.fail("a scene was rendered"))
    project = photo_project(make_project, [], [silent("b", overlays={"photo": own_photo(image="photos/no.png")})])
    for start in (pipeline.render_project, lambda p: pipeline.render_scenes(p, True, ["b"])):
        with pytest.raises(VidgenError, match="scenes\\[0\\].overlays.photo.image: file not found: photos/no.png"):
            start(project)


def test_the_picture_is_a_file_of_the_project(make_project: Any, tmp_path: Path) -> None:
    """Of the video's and of one scene's overlay: the output guard and the confinement know it."""
    project = photo_project(make_project, [photo()], [silent("b", overlays={"mine": own_photo()})])
    assert {(path.name, location) for path, location in config_files(project)} == {("ada.png", "overlays[0].image"), ("ada.png", "scenes[0].overlays.mine.image")}
    data = {"overlays": [photo(image="../../secret.png")], "scenes": [silent("b", overlays={"mine": own_photo(image="../../secret.png")})]}
    problems = confinement_problems(data, tmp_path / "videos" / "p", tmp_path / "videos")
    assert [p.split(": ")[0] for p in problems] == ["overlays[0].image", "scenes[0].overlays.mine.image"]


# ----- fingerprints, translation ---------------------------------------------------------------------


@pytest.mark.parametrize("own", [False, True])
def test_a_changed_picture_makes_the_render_stale(make_project: Any, own: bool) -> None:
    """Also of the scene before: a crossfade draws the next scene's picture."""
    project = photo_project(make_project, [] if own else [photo()], [silent("a"), silent("b", **({"overlays": {"mine": own_photo()}} if own else {}))],
                            transition="crossfade")

    def fingerprints() -> list[str]:
        with extensions.project_session(project):
            return [scene_fingerprint(project, sid) for sid in ("a", "b")]

    before = fingerprints()
    assert fingerprints() == before
    path = project.root / "photos" / "ada.png"
    path.write_bytes(path.read_bytes() + b"\0")
    assert all(new != old for new, old in zip(fingerprints(), before))


def test_the_caption_is_translated(make_project: Any) -> None:
    from vidgen.translation import project_texts

    project = photo_project(make_project, [photo(caption="Portrait, 1840")], [silent("b", overlays={"photo": {"caption": "In 1843"}})])
    with extensions.project_session(project):
        texts = {item.key: item.source for item in project_texts(project)[0]}
    assert texts["overlays.photo.caption"] == "Portrait, 1840" and texts["scenes.b.overlays.photo.caption"] == "In 1843"
    assert not any(key.endswith(".image") for key in texts)


# ----- renders ---------------------------------------------------------------------------------------


@pytest.mark.render
def test_bullets_are_laid_out_beside_it(make_project: Any, tmp_path: Path) -> None:
    project = photo_project(make_project, [photo(caption="1840")], [spoken()])
    scene = render(project, "b", tmp_path / "media", size=(160, 90), per_beat=1)
    objects = scene.layout[-1]["objects"]
    (picture,) = [o for o in objects_of(scene.layout[-1], "photo") if o["kind"] == "image"]
    texts = [o for o in objects if o["kind"] == "text" and "overlay" not in o]
    assert texts and all(o["bbox"][2] < picture["bbox"][0] for o in texts)
    x, y = (int(picture["bbox"][k] + picture["bbox"][k + 2]) // 2 for k in (0, 1))
    assert np.abs(scene.frames_seen[-1][y, x, :3].astype(int) - GREEN).max() <= 3   # not faded with the scene


@pytest.mark.render
@pytest.mark.parametrize("beside", ["host", "photo", None])
def test_a_contained_image_stays_in_the_room_left(make_project: Any, tmp_path: Path, beside: str | None) -> None:
    pic = {"id": "b", "type": "image", "params": {"path": "photos/ada.png", "caption": "Three squares"}, "beats": [{"text": "Look."}]}
    extra = {"characters": [{"name": "dot"}], "host": "dot"} if beside == "host" else {}
    project = photo_project(make_project, [photo()] if beside == "photo" else [], [pic], **extra)
    scene = render(project, "b", tmp_path / "media", size=(160, 90), per_beat=1)
    room = scene.safe_box
    boxes = [mobject_region(scene.find_targets(name)[0].mobject) for name in ("image", "caption")]
    for box in boxes:
        assert box is not None and box.x0 >= room.x0 - 0.01 and box.x1 <= room.x1 + 0.01 and box.y0 >= room.y0 - 0.01 and box.y1 <= room.y1 + 0.01
        assert box.center[0] == pytest.approx(room.center[0], abs=0.02)
    assert (boxes[0].y1 + boxes[1].y0) / 2 == pytest.approx(room.center[1], abs=0.05)  # type: ignore[union-attr]
    assert (room.center[0] == 0) == (beside is None)
