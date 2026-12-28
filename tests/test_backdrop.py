"""``backdrop:``, a picture or a clip behind any scene: its pixels, how a scene's keys change the video's, the
scene types that show none, validation, fingerprints, one that moves (its loop, the frames laid over it), and
tiny renders."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import ExifTags, Image

from conftest import clip_frame_index, minimal_config, write_clip
from test_host import built_scene
from vidgen import extensions
from vidgen.backdrop import backdrop_pixels, scene_backdrop
from vidgen.backdrop_layer import DRIFT, DriftingPicture, LoopingClip, loop_moment
from vidgen.cli import project_problems
from vidgen.clips import cover_crop
from vidgen.config import BackdropConfig, ThemeConfig, parse_config
from vidgen.errors import VidgenError
from vidgen.lint.color import blend, contrast_ratio, hex_rgb
from vidgen.output_guard import config_files
from vidgen.picture_drawing import install_cropped_drawing, lay_over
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
CLIP = {"path": "one.mp4", "start": 3}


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
    (CLIP, {"shade": 0.9}, {**CLIP, "shade": 0.9}),
    (CLIP, "two.png", {"path": "two.png"}),   # the start is the clip's
    ({"path": "one.png", "motion": "drift"}, "two.mp4", {"path": "two.mp4"}),
    ({"path": "one.png", "motion": "drift"}, {"motion": "none"}, {"path": "one.png"}),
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
    ({"path": "one.png", "start": 1}, None, "backdrop: start: where a clip starts playing; a picture has none"),
    ({"path": "one.mp4", "motion": "drift"}, None, "backdrop: motion: drift zooms in on a picture; a clip moves by itself"),
    ("one.png", {"start": 1}, "scenes[0].backdrop: start: where a clip starts playing"),
    (CLIP, {"motion": "drift"}, "scenes[0].backdrop: motion: drift zooms in on a picture"),
    ("one.mp4", {"start": -1}, "scenes[0].backdrop.start: Input should be greater than or equal to 0"),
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


def test_a_clip_must_be_a_video_that_reaches_its_start(make_project: Any) -> None:
    def lines(video: Any, *scenes: Any) -> list[str]:
        project = film(make_project, *({"backdrop": s} for s in scenes), backdrop=video)
        write_clip(project.root / "assets" / "grey.mp4", seconds=1, audio=False)
        (project.root / "assets" / "bad.mp4").write_bytes(b"not a video")
        return [line.split(" (looked")[0] for line in backdrop_lines(project)]

    assert lines("assets/grey.mp4", None, {"start": 0.5}) == []
    assert lines({"path": "assets/grey.mp4", "start": 1}, None, {"start": 2}) == [
        "backdrop.start: assets/grey.mp4 is only 1.0 s long", "scenes[1].backdrop.start: assets/grey.mp4 is only 1.0 s long"]
    assert lines("no.mp4", {"start": 9}) == ["backdrop: file not found: no.mp4"]
    assert lines("assets/bad.mp4", None)[0].startswith("backdrop: cannot read video bad.mp4")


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


def test_a_changed_clip_makes_only_the_scenes_that_show_it_stale(make_project: Any) -> None:
    project = film(make_project, {}, {"backdrop": {"path": "assets/sea.mp4", "start": 1}})
    clip = project.root / "assets" / "sea.mp4"
    clip.write_bytes(b"one")
    with extensions.project_session(project):
        before = {sid: scene_fingerprint(project, sid) for sid in "ab"}
        clip.write_bytes(b"another")
        assert [sid for sid in "ab" if scene_fingerprint(project, sid) != before[sid]] == ["b"]


# ----- one that moves --------------------------------------------------------------------------------


@pytest.mark.parametrize(("played", "span", "restarts", "seconds", "before"), [
    (0.0, 3.0, 0, 0.0, 0.0),
    (0.25, 3.0, 0, 0.25, 0.0),    # the first pass comes in as it is
    (2.4, 3.0, 0, 2.4, 0.0),
    (2.5, 3.0, 1, 0.0, 1.0),      # the last half second blends into the first one
    (2.75, 3.0, 1, 0.25, 0.5),
    (3.0, 3.0, 1, 0.5, 0.0),
    (5.1, 3.0, 2, 0.1, 0.8),
    (0.9, 0.8, 1, 0.1, 0.0),      # too short to blend
])
def test_the_clips_end_blends_into_its_start(played: float, span: float, restarts: int, seconds: float, before: float) -> None:
    moment = loop_moment(played, span)
    assert (moment.restarts, moment.seconds, moment.before) == (restarts, pytest.approx(seconds, abs=1e-6), pytest.approx(before, abs=1e-6))
    assert moment.period == pytest.approx(span - 0.5 if span >= 1 else span)


def test_the_clip_runs_on_from_its_start_and_again(tmp_path: Path) -> None:
    """Frames 5 to 14 of a clip of 5 a second: 5 ... 12, then 13 and 14 blend into 5 and 6, and 7 follows."""
    clip = LoopingClip(write_clip(tmp_path / "grey.mp4", seconds=3, audio=False), BackdropConfig(path="grey.mp4", start=1, shade=0), GROUND, (32, 18))
    try:
        frames = [clip.at(k / 10) for k in range(21)]
        assert all(frame.shape == (18, 32, 4) and frame[..., 3].min() == 255 for frame in frames)
        greys = [float(frame[9, 16, 0]) for frame in frames]
        shown = [clip_frame_index(grey) for grey in greys]
        assert shown[:15] == [5 + k // 2 for k in range(15)]
        assert greys[14] > greys[16] > greys[17] > greys[18] > greys[20] and shown[20] == 7
        assert clip.at(2.05) is clip.at(2.0)   # the same frame of the clip: the same array
    finally:
        clip.close()


def test_a_blurred_clip_is_decoded_small_and_drawn_large(tmp_path: Path) -> None:
    path = write_clip(tmp_path / "grey.mp4", seconds=1, audio=False)
    for blur, decoded in ((0, (320, 180)), (12, (160, 90)), (60, (80, 45))):
        clip = LoopingClip(path, BackdropConfig(path="grey.mp4", blur=blur), GROUND, (320, 180))
        assert clip.readers[0].size == decoded and clip.at(0.0).shape == (180, 320, 4)
        clip.close()


def test_a_drift_grows_slowly_around_the_focus(tmp_path: Path) -> None:
    path = stripes(tmp_path / "p.png")
    backdrop = BackdropConfig(path="p.png", shade=0, motion="drift", focus=(0.5, 0.5))
    drift = DriftingPicture(path, backdrop, GROUND, (192, 64), length=4.0)
    widths = [int((np.abs(drift.at(t)[32, :, :3].astype(int) - GREEN).max(axis=1) < 60).sum()) for t in (0.0, 2.0, 4.0, 9.0)]
    assert widths == pytest.approx([64, 64 * (1 + DRIFT) / 2, 64 * DRIFT, 64 * DRIFT], abs=1.5)
    assert np.abs(drift.at(0.0).astype(int) - backdrop_pixels(backdrop, path, GROUND, 192, 64)).max(axis=(0, 2))[8:56].max() <= 3


def test_what_is_drawn_on_a_transparent_ground_looks_the_same_over_the_backdrop() -> None:
    """Half-transparent shapes and pictures, inside the frame and beyond it, against the same drawn on the picture."""
    from manim import Circle, ImageMobject, MovingCamera, Square, tempconfig

    rng = np.random.default_rng(3)
    under = np.full((90, 160, 4), 255, dtype=np.uint8)
    under[..., :3] = rng.integers(0, 256, (90, 160, 3))
    pixels = rng.integers(0, 256, (40, 60, 4), dtype=np.uint8)
    with tempconfig({"pixel_width": 160, "pixel_height": 90, "frame_width": 8 * 16 / 9, "frame_height": 8.0}):
        drawn = [
            Square(5, fill_color="#FF8800", fill_opacity=0.5, stroke_opacity=0.7), ImageMobject(pixels).scale_to_fit_height(5).rotate(0.3),
            Circle(1.5, fill_color="#FFFFFF", fill_opacity=0.4), ImageMobject(pixels).scale_to_fit_height(4).shift([6, 3, 0]),
        ]
        frames = []
        for ground in (under, np.zeros_like(under)):
            camera = MovingCamera()
            camera.set_background(ground)
            install_cropped_drawing(camera, see_through=ground is not under)
            camera.reset()
            camera.capture_mobjects(drawn)
            frames.append(camera.pixel_array.copy())
    whole, transparent = frames
    assert transparent[..., 3].min() == 0 and np.abs(whole.astype(int) - under).max() > 100
    assert np.abs(lay_over(transparent, under).astype(int) - whole).max() <= 2


def test_every_frame_of_a_wait_gets_its_own_picture_before_the_fade(make_project: Any) -> None:
    """The frames written: whole pictures, black at the end of a fade to black; content that hides the
    backdrop stays one write."""
    project = film(make_project, {}, {"transition": {"type": "fade_color", "color": "#000000", "duration": 1}},
                   backdrop={"path": "assets/one.png", "shade": 0, "motion": "drift"})
    scene, _ = built_scene(project.root, (64, 36), "a")
    camera, written = scene.renderer.camera, []
    assert camera.background.max() == 0 and camera.background.shape == (36, 64, 4)
    scene.renderer.file_writer = type("Writer", (), {"write_frame": lambda self, frame, repeat=1: written.append((frame, repeat))})()
    content = np.zeros((36, 64, 4), dtype=np.uint8)
    content[..., 3] = 255
    scene.renderer.add_frame(content, 2)
    assert written.pop()[1] == 2 and not written
    content[:, :8], content[:, 8:] = (200, 200, 200, 255), 0
    total = scene.transition_out.fade_out + round(5 * scene.spec.duration)
    scene.renderer.add_frame(content, total)
    assert [repeat for _, repeat in written] == [1] * total and all(frame[..., 3].min() == 255 for frame, _ in written)
    assert (written[0][0][:, :8, :3] == 200).all() and np.abs(written[0][0][18, 32, :3].astype(int) - GREEN).max() <= 1
    assert len({frame.tobytes() for frame, _ in written[:3]}) == 3
    assert written[-1][0][..., :3].max() == 0


def test_a_draft_shows_the_first_picture(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    project = film(make_project, {}, {"backdrop": {"path": "assets/grey.mp4", "start": 1, "shade": 0}}, backdrop={"path": "assets/one.png", "shade": 0, "motion": "drift"})
    write_clip(project.root / "assets" / "grey.mp4", audio=False)
    monkeypatch.setattr(Project, "load", partial(Project.load, draft=True))
    for scene_id, color in (("a", GREEN), ("b", (70, 70, 70))):   # frame 5 of the clip
        scene, _ = built_scene(project.root, (64, 36), scene_id)
        background = scene.renderer.camera.background
        assert scene.backdrop_layer is None and background[..., 3].min() == 255
        assert np.abs(background[18, 32, :3].astype(int) - color).max() <= 2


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


@pytest.mark.render
@pytest.mark.slow
def test_a_clip_plays_behind_the_content_and_ends_black_in_a_fade(make_project: Any) -> None:
    from test_transitions import _frames

    from vidgen.render.pipeline import render_project

    small = {"width": 160, "height": 90, "fps": 5}
    picture = {"type": "image", "params": {"path": "assets/one.png"}, "duration": 2, "transition": {"type": "crossfade", "duration": 0.6}}
    ending = {"duration": 1, "backdrop": False, "transition": {"type": "fade_color", "color": "#000000", "duration": 0.8}}
    project = film(make_project, {"duration": 3}, picture, ending, backdrop={"path": "assets/grey.mp4", "shade": 0}, format=small, preview=small)
    write_clip(project.root / "assets" / "grey.mp4", seconds=2, audio=False)
    frames = _frames(render_project(project, preview=True).output)
    corner = frames[:, 4, 4, 0]
    assert [clip_frame_index(grey) for grey in corner[:8]] == list(range(8))
    assert corner[9] < corner[7] and [clip_frame_index(grey) for grey in corner[10:12]] == [2, 3]   # the clip again: 7.5 frames a pass
    assert min(frame.max() for frame in frames[15:]) <= 3   # black between the last two scenes
    middle = frames[18, 45, 80]
    assert np.abs(middle - GREEN).max() <= 12   # the picture, over the clip
