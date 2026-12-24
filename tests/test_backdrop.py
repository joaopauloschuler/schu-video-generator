"""``backdrop:``, a picture behind any scene: its pixels, how a scene's keys change the video's, the
scene types that show none, validation, fingerprints, and a tiny render with a zoom and a crossfade."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import ExifTags, Image

from conftest import minimal_config
from test_host import built_scene
from vidgen import extensions
from vidgen.backdrop import backdrop_pixels, scene_backdrop
from vidgen.cli import project_problems
from vidgen.clips import cover_crop
from vidgen.config import BackdropConfig, ThemeConfig, parse_config
from vidgen.errors import VidgenError
from vidgen.lint.color import blend, contrast_ratio, hex_rgb
from vidgen.output_guard import config_files
from vidgen.pictures import crop_to_fill
from vidgen.presets import BUILTIN_PRESETS
from vidgen.project import Project, confinement_problems
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.theme import Theme

RED, GREEN, BLUE = (220, 30, 30), (30, 200, 60), (40, 60, 230)
GROUND = "#101418"
CARD = {"type": "text_card", "params": {"text": "Hi"}, "duration": 1}


def stripes(path: Path, turn: int | None = None) -> Path:
    """A 90 x 30 picture: a red, a green and a blue square; ``turn``: stored on its side with that EXIF orientation."""
    pixels = np.zeros((30, 90, 3), dtype=np.uint8)
    pixels[:, :30], pixels[:, 30:60], pixels[:, 60:] = RED, GREEN, BLUE
    picture, exif = Image.fromarray(pixels), Image.Exif()
    if turn is not None:
        picture = picture.transpose(Image.Transpose.ROTATE_90)
        exif[ExifTags.Base.Orientation] = turn
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.save(path, exif=exif)
    return path


def film(make_project: Any, *scenes: dict[str, Any], **config: Any) -> Project:
    """A project of text cards ``a``, ``b``... changed by ``scenes``, with the pictures ``assets/{one,two}.png``."""
    root = make_project(minimal_config(scenes=[{"id": "abc"[k], **CARD, **scene} for k, scene in enumerate(scenes)], **config))
    for name in ("one", "two"):
        stripes(root / "assets" / f"{name}.png")
    return Project.load(root)


# ----- the picture -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("focus", "x", "y"), [((0.5, 0.5), 0.25, 0.25), ((0.0, 0.0), 0.0, 0.0), ((1.0, 1.0), 0.5, 0.5), ((0.4, 0.7), 0.15, 0.45)])
def test_the_crop_keeps_the_focus_near_its_middle_inside_the_picture(focus: tuple[float, float], x: float, y: float) -> None:
    assert cover_crop(2.0, 1.0, focus) == pytest.approx((x, 0.0, 0.5, 1.0))
    assert cover_crop(1.0, 2.0, focus) == pytest.approx((0.0, y, 1.0, 0.5))


def test_crop_to_fill_cuts_instead_of_stretching(tmp_path: Path) -> None:
    picture = Image.open(stripes(tmp_path / "p.png"))
    for focus, color in (((0.0, 0.5), RED), ((0.5, 0.5), GREEN), ((1.0, 0.5), BLUE)):
        filled = crop_to_fill(picture, 20, 20, focus)
        assert filled.size == (20, 20) and np.abs(np.array(filled).astype(int)[:, 2:-2] - color).max() <= 3


def test_shade_blends_the_picture_with_the_background(tmp_path: Path) -> None:
    path = stripes(tmp_path / "p.png")

    def middle(shade: float) -> list[int]:
        pixels = backdrop_pixels(BackdropConfig(path="p.png", shade=shade), path, GROUND, 32, 18)
        assert pixels.shape == (18, 32, 4) and pixels.dtype == np.uint8 and (pixels[..., 3] == 255).all()
        return pixels[9, 16, :3].tolist()

    ground = [0x10, 0x14, 0x18]
    assert middle(0) == list(GREEN) and middle(1) == ground
    assert middle(0.75) == pytest.approx([0.75 * g + 0.25 * p for g, p in zip(ground, GREEN)], abs=1)


def test_a_transparent_picture_lies_over_the_background(tmp_path: Path) -> None:
    Image.new("RGBA", (8, 8), (255, 0, 0, 0)).save(tmp_path / "clear.png")
    pixels = backdrop_pixels(BackdropConfig(path="clear.png", shade=0, blur=50), tmp_path / "clear.png", "#10141880", 16, 9)
    assert (pixels == [0x10, 0x14, 0x18, 255]).all()


def test_the_blur_is_as_wide_at_every_size(tmp_path: Path) -> None:
    path = stripes(tmp_path / "p.png")
    row = {size: backdrop_pixels(BackdropConfig(path="p.png", shade=0, blur=60), path, GROUND, 16 * size, 9 * size)[0, :, 0].astype(int) for size in (20, 40)}
    assert np.abs(row[40].reshape(-1, 2).mean(axis=1) - row[20]).max() <= 6
    assert GREEN[0] + 20 < row[20][3 * 20 + 5] < RED[0] - 20   # between the red and the green square


def test_a_phone_photo_is_upright_in_both_orientations(tmp_path: Path) -> None:
    path = stripes(tmp_path / "p.jpg", turn=6)
    for size in ((64, 36), (36, 64)):
        for focus, color in (((0.0, 0.5), RED), ((1.0, 0.5), BLUE)):
            pixels = backdrop_pixels(BackdropConfig(path="p.jpg", shade=0, focus=focus), path, GROUND, *size)
            edge = pixels[:, 0 if focus[0] == 0 else -1, :3].astype(int)
            assert np.abs(edge - color).max() < 40


@pytest.mark.parametrize("preset", sorted(BUILTIN_PRESETS))
def test_text_reads_on_the_default_shade_of_any_picture(preset: str) -> None:
    theme = Theme(ThemeConfig(preset=preset))
    shade = BackdropConfig(path="p.png").shade
    for picture in ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)):
        assert contrast_ratio(hex_rgb(theme.color("text")), blend(hex_rgb(theme.background), picture, shade)) >= 7


# ----- the video's and a scene's ---------------------------------------------------------------------


VIDEO = {"path": "one.png", "shade": 0.7, "blur": 5, "focus": [0.1, 0.2]}


@pytest.mark.parametrize(("video", "scene", "wanted"), [
    (None, None, None),
    (False, None, None),
    ("one.png", None, {"path": "one.png"}),
    ("one.png", True, {"path": "one.png"}),
    (VIDEO, False, None),
    (VIDEO, {"shade": 0.9}, {**VIDEO, "shade": 0.9}),
    (VIDEO, {"focus": [1, 1]}, {**VIDEO, "focus": [1, 1]}),
    (VIDEO, "two.png", {"path": "two.png", "shade": 0.7, "blur": 5}),   # the focus is the other picture's
    (VIDEO, {"path": "one.png", "blur": 0}, {**VIDEO, "blur": 0}),
    (None, "two.png", {"path": "two.png"}),
    (False, {"path": "two.png", "blur": 9}, {"path": "two.png", "blur": 9}),
])
def test_a_scene_changes_the_videos_backdrop_key_by_key(video: Any, scene: Any, wanted: dict[str, Any] | None) -> None:
    config = parse_config(minimal_config(scenes=[{"id": "a", **CARD, "backdrop": scene}], backdrop=video))
    assert scene_backdrop(config, config.scenes[0]) == (None if wanted is None else BackdropConfig.model_validate(wanted))


@pytest.mark.parametrize(("video", "scene", "problem"), [
    (None, {"shade": 0.9}, "scenes[0].backdrop: the video has no backdrop:, so this scene's needs a path"),
    (False, True, "scenes[0].backdrop: true, but the video has no backdrop:"),
    ({"shade": 0.9}, None, "backdrop.path: Field required"),
    ({"path": "one.png", "shade": 2}, None, "backdrop.shade: Input should be less than or equal to 1"),
    ("one.png", {"focus": [0.5, -1]}, "scenes[0].backdrop.focus[1]: Input should be greater than or equal to 0"),
    ("one.png", {"darken": 1}, "scenes[0].backdrop.darken: unknown key"),
])
def test_config_errors(video: Any, scene: Any, problem: str) -> None:
    with pytest.raises(VidgenError) as err:
        parse_config(minimal_config(scenes=[{"id": "a", **CARD, "backdrop": scene}], backdrop=video))
    assert len(err.value.problems) == 1 and str(err.value.problems[0]).startswith(problem)


# ----- files and scene types -------------------------------------------------------------------------


def backdrop_lines(project: Project) -> list[str]:
    return [str(p) for p in project_problems(project) if "backdrop" in p.location]


@pytest.mark.parametrize(("kind", "params", "shown"), [
    ("stage", {}, False),
    ("card", {"text": "Hi"}, False),
    ("3d", {}, False),
    ("space", {"bodies": [{"name": "Saturn"}], "camera": {"move": "arc", "subject": "Saturn"}}, False),
    ("image", {"path": "assets/one.png", "fit": "cover"}, False),
    ("image", {"path": "assets/one.png"}, True),
    ("video_clip", {"path": "assets/clip.mp4", "region": "bleed", "fit": "cover"}, False),
    ("video_clip", {"path": "assets/clip.mp4", "region": "bleed"}, True),   # bars in another shape of frame
    ("video_clip", {"path": "assets/clip.mp4", "fit": "cover"}, True),
    ("web", {"script": "page.js"}, True),   # shows through what the page leaves transparent
])
def test_scene_types_that_fill_the_frame_show_none(make_project: Any, kind: str, params: dict[str, Any], shown: bool) -> None:
    scene = {"type": kind, "params": params}
    assert backdrop_lines(film(make_project, scene, backdrop="assets/one.png")) == []   # the video's skips the scene
    found = backdrop_lines(film(make_project, {**scene, "backdrop": "assets/two.png"}))
    assert found == ([] if shown else [f"scenes[0].backdrop: type '{kind}' fills the frame itself, so a backdrop would not show; "
                                       "remove it (the video's backdrop: skips this scene)"])


def test_a_missing_picture_is_placed_where_it_is_written(make_project: Any) -> None:
    def lines(video: Any, *scenes: Any) -> list[str]:
        return [line.split(" (looked")[0] for line in backdrop_lines(film(make_project, *({"backdrop": s} for s in scenes), backdrop=video))]

    assert lines("no.png", None, {"shade": 0.5}) == ["backdrop: file not found: no.png"]
    assert lines({"path": "no.png"}, None, "assets/two.png") == ["backdrop.path: file not found: no.png"]
    assert lines("assets/one.png", None, "no.png", {"path": "no2.png"}) == [
        "scenes[1].backdrop: file not found: no.png", "scenes[2].backdrop.path: file not found: no2.png"]
    assert lines("no.png", False) == []
    assert lines("a.svg", None) == ["backdrop: a.svg is an .svg, and a backdrop draws pixels; save it as a PNG"]


def test_an_unreadable_picture_is_a_clear_problem(make_project: Any) -> None:
    project = film(make_project, {}, backdrop={"path": "assets/two.png"})
    picture = project.root / "assets" / "two.png"
    whole = picture.read_bytes()
    picture.write_bytes(b"not a picture")
    assert [line.split(": cannot identify")[0] for line in backdrop_lines(project)] == ["backdrop.path: cannot read the picture assets/two.png"]
    picture.write_bytes(whole[:-30])   # its header is whole, its pixels are not
    with pytest.raises(VidgenError, match="backdrop: cannot read the picture assets/two.png: "):
        backdrop_pixels(BackdropConfig(path="assets/two.png"), picture, GROUND, 16, 9)


def test_a_missing_picture_stops_a_render_before_it_draws(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen.render import pipeline

    monkeypatch.setattr(pipeline, "_render_scenes", lambda *a, **k: pytest.fail("a scene was rendered"))
    with pytest.raises(VidgenError, match="backdrop: file not found: no.png"):
        pipeline.render_project(film(make_project, {}, backdrop="no.png"))


def test_the_picture_is_a_file_of_the_project(make_project: Any, tmp_path: Path) -> None:
    """The output guard, the redaction warnings and the confinement know it in both forms."""
    project = film(make_project, {"backdrop": {"path": "assets/two.png"}}, backdrop="assets/one.png")
    assert {(path.name, where) for path, where in config_files(project)} == {("one.png", "backdrop"), ("two.png", "scenes[0].backdrop.path")}
    data = {"backdrop": "../../secret.png", "scenes": [{"backdrop": {"path": "../../secret.png"}}]}
    problems = confinement_problems(data, tmp_path / "videos" / "p", tmp_path / "videos")
    assert [p.split(": ")[0] for p in problems] == ["backdrop", "scenes[0].backdrop.path"]


def test_a_changed_picture_makes_only_the_scenes_that_may_show_it_stale(make_project: Any) -> None:
    project = film(make_project, {}, {"backdrop": "assets/two.png"}, {}, backdrop="assets/one.png")

    def changed(name: str) -> str:
        with extensions.project_session(project):
            before = {sid: scene_fingerprint(project, sid) for sid in "abc"}
            path = project.root / "assets" / name
            path.write_bytes(path.read_bytes() + b"\0")
            return "".join(sid for sid in "abc" if scene_fingerprint(project, sid) != before[sid])

    assert changed("two.png") == "b"
    assert changed("one.png") == "abc"


# ----- in a scene ------------------------------------------------------------------------------------


def test_the_camera_starts_every_frame_from_it(make_project: Any) -> None:
    covering = {"type": "image", "params": {"path": "assets/two.png", "fit": "cover"}}
    project = film(make_project, {}, {"backdrop": False}, covering, backdrop={"path": "assets/one.png", "shade": 0})
    for scene_id, color in (("a", GREEN), ("b", (0, 0, 0)), ("c", (0, 0, 0))):   # Manim's own, as this test sets no colour
        scene, _ = built_scene(project.root, (64, 36), scene_id)
        background = scene.renderer.camera.background
        assert background.shape == (36, 64, 4) and np.abs(background[18, 32, :3].astype(int) - color).max() <= 1


@pytest.mark.render
@pytest.mark.slow
def test_it_stands_still_through_a_zoom_and_blends_in_a_crossfade(make_project: Any) -> None:
    from test_transitions import _frames

    from vidgen.render.pipeline import render_project

    bars = {"type": "bar_chart", "params": {"labels": ["A", "B"], "values": [1, 2]}, "duration": None,
            "beats": [{"text": "Two bars, seen from near.", "actions": [{"zoom": "bar2", "scale": 2}]}]}
    small = {"width": 160, "height": 90, "fps": 5}
    project = film(make_project, bars, {"backdrop": False, "transition": {"type": "crossfade", "duration": 0.6}},
                   backdrop={"path": "assets/one.png", "shade": 0.5}, format=small, preview=small)
    corner = _frames(render_project(project, preview=True).output)[:, 2, 80]   # above the bars
    ground = np.array(hex_rgb(Theme(project.config.theme).background)) * 255
    tinted = (ground + GREEN) / 2
    share = np.linalg.norm(corner - ground, axis=1) / np.linalg.norm(tinted - ground)
    blending = [k for k, s in enumerate(share) if 0.1 < s < 0.9]
    assert len(blending) in (2, 3) and blending == list(range(blending[0], blending[-1] + 1))
    assert (share[:blending[0]] > 0.9).all() and (share[blending[-1] + 1:] < 0.1).all() and blending[0] > 5
