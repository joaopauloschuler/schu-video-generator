"""``redact:`` on ``screenshot``, ``image`` and ``video_clip`` (``vidgen.redact``): hidden pixels in
arrays, in a clip's frames, at the cut to the next clip and in rendered scenes; what is refused."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from conftest import minimal_config
from test_actions import beats, render
from test_builtin_scenes import cls_of
from test_schema import errors
from test_video_clip import movie_frames
from vidgen import registry, schema
from vidgen.callouts import callout_magnifier
from vidgen.cli import check_project
from vidgen.clip_join import opening_treatment, shown_clip
from vidgen.clips import ClipMobject, ClipReader, ClipTiming, cover_crop
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.redact import RedactedArea, redact_pixels, redact_warnings
from vidgen.render.ffmpeg import find_ffmpeg
from vidgen.scenes.image import load_image
from vidgen.theme import Theme
from vidgen.videoplan import VideoPlan

BLACK = [0, 0, 0, 255]
#: The secret: a red box on grey, in pixels of a 160 x 90 picture and in fractions of it.
SECRET_PX = [40, 30, 48, 18]
SECRET = [0.25, 1 / 3, 0.3, 0.2]


def secret_picture(size: tuple[int, int] = (160, 90)) -> np.ndarray:
    w, h = size
    pixels = np.full((h, w, 4), (90, 90, 90, 255), dtype=np.uint8)
    pixels[round(h / 3) : round(h / 3) + round(h * 0.2), w // 4 : w // 4 + round(w * 0.3), :3] = (255, 0, 0)
    return pixels


def reddest(pixels: np.ndarray) -> int:
    """How much redder than green the reddest pixel is (grey and black: 0)."""
    rgb = pixels[..., :3].astype(int)
    return int((rgb[..., 0] - rgb[..., 1]).max())


def write_secret_clip(path: Path, times: list[float], length: float, fps: int = 5, options: list[str] | None = None) -> Path:
    """A 160 x 90 clip of the secret whose frames start at ``times`` and that lasts ``length`` seconds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    picture = path.with_suffix(".png")
    Image.fromarray(secret_picture()).save(picture)
    ends = [*times[1:], length]
    lines = [line for start, end in zip(times, ends) for line in (f"file '{picture.name}'", f"duration {end - start:.3f}")]
    listing = path.with_suffix(".txt")
    listing.write_text("\n".join(["ffconcat version 1.0", *lines]), encoding="utf-8")
    subprocess.run(
        [find_ffmpeg(), "-y", "-v", "error", "-f", "concat", "-i", str(listing), "-fps_mode", "vfr", "-video_track_timescale", "1000",
         "-c:v", "libx264", "-qp", "0", "-bf", "0", "-pix_fmt", "yuv420p", *(options or []), str(path)],
        check=True, capture_output=True,
    )
    return path


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """20 frames at 5 fps, the secret in every frame (the last one is shorter)."""
    return write_secret_clip(tmp_path_factory.mktemp("clip") / "secret.mp4", [k / 5 for k in range(20)], 4.0)


# ----- arrays --------------------------------------------------------------------------------------


def test_solid_is_opaque_black_and_leaves_the_rest() -> None:
    pixels = secret_picture()
    pixels[..., 3] = 120   # a partly transparent picture
    out = redact_pixels(pixels, [RedactedArea(*SECRET)])
    x, y, w, h = SECRET_PX
    assert (out[y : y + h, x : x + w] == BLACK).all() and reddest(out) == 0
    rest = np.ones(out.shape[:2], dtype=bool)
    rest[y : y + h, x : x + w] = False
    assert (out[rest] == pixels[rest]).all() and reddest(pixels) == 255   # the input is left as it was


def test_an_area_covers_every_pixel_it_touches() -> None:
    out = redact_pixels(np.full((10, 10, 4), 255, np.uint8), [RedactedArea(0.21, 0.0, 0.08, 0.001)])
    assert np.argwhere(out[..., 0] == 0).tolist() == [[0, 2]]


def test_pixelate_leaves_at_most_12_blocks_and_no_small_ones() -> None:
    noise = np.random.default_rng(1).integers(0, 256, (400, 400, 4), dtype=np.uint8)
    noise[..., 3] = 255
    out = redact_pixels(noise, [RedactedArea(0.0, 0.0, 1.0, 0.5, "pixelate")])
    assert len(np.unique(out[:200].reshape(-1, 4), axis=0)) <= 12 * 6
    assert (out[200:] == noise[200:]).all()
    small = redact_pixels(noise, [RedactedArea(0.0, 0.0, 0.02, 0.02, "pixelate")])   # 8 x 8 px
    assert len(np.unique(small[:8, :8].reshape(-1, 4), axis=0)) == 1


def test_the_blocks_of_a_cropped_area_are_those_of_the_whole_area() -> None:
    noise = np.random.default_rng(1).integers(0, 256, (400, 400, 4), dtype=np.uint8)
    area = RedactedArea(0.0, 0.0, 1.0, 1.0, "pixelate")
    part = redact_pixels(noise[100:130, 200:230], [area], picture=(400, 400), origin=(200, 100))
    assert len(np.unique(part.reshape(-1, 4), axis=0)) <= 4   # 34 px blocks: at most 2 x 2 in 30 px


@pytest.mark.parametrize("order", [1, -1])
def test_solid_wins_over_an_overlapping_pixelated_area(order: int) -> None:
    areas = [RedactedArea(*SECRET), RedactedArea(0.1, 0.1, 0.8, 0.8, "pixelate")][::order]
    out = redact_pixels(secret_picture(), areas)
    x, y, w, h = SECRET_PX
    assert (out[y : y + h, x : x + w] == BLACK).all() and reddest(out) == 0


def test_transparent_pixels_do_not_colour_a_block() -> None:
    pixels = np.zeros((8, 8, 4), np.uint8)
    pixels[:, :4] = (200, 100, 0, 255)
    pixels[:, 4:] = (0, 255, 0, 0)
    assert redact_pixels(pixels, [RedactedArea(0, 0, 1, 1, "pixelate")])[0, 0].tolist() == [200, 100, 0, 128]


def test_a_photo_is_redacted_upright_and_so_is_its_magnified_inset(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6   # shown turned by 90 degrees clockwise
    Image.fromarray(np.rot90(secret_picture())).save(tmp_path / "photo.png", exif=exif)
    assert reddest(load_image(tmp_path / "photo.png").pixel_array) == 255
    item = cls_of("screenshot").validate_params({"path": "p.png", "units": "px", "redact": [SECRET_PX]}, Theme())
    img = load_image(tmp_path / "photo.png", item.redact, item.units)
    assert img.pixel_array.shape == (90, 160, 4) and reddest(img.pixel_array) == 0
    made = callout_magnifier([0.2, 0.3, 0.4, 0.3], image=img, theme=Theme())
    insets = [m.pixel_array for m in made.get_family() if hasattr(m, "pixel_array")]
    assert len(insets) == 1 and reddest(insets[0]) == 0


# ----- clips ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(160, 90), (64, 36), (640, 360)])
def test_no_trace_of_the_secret_stays_at_any_size(clip: Path, size: tuple[int, int]) -> None:
    shown = ClipReader(clip, size).frame(1.0)
    hidden = ClipReader(clip, size, redact=[RedactedArea(*SECRET)]).frame(1.0)
    assert reddest(shown) > 200 and reddest(hidden) <= 2
    assert abs(int(hidden[2, 2, 0]) - 90) <= 2


def test_a_cover_crop_and_a_turned_clip_hide_the_same_area(clip: Path, tmp_path: Path) -> None:
    crop = cover_crop(16 / 9, 1.0)   # 35 px off each side: the secret starts 5 px in
    square = ClipReader(clip, (90, 90), crop, redact=[RedactedArea(*SECRET)]).frame(1.0)
    assert reddest(square) <= 2 and square[39, 20].tolist() == BLACK and square[39, 80, 0] > 80
    turned = tmp_path / "turned.mp4"
    subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-display_rotation", "90", "-i", str(clip), "-c", "copy", str(turned)], check=True, capture_output=True)
    plain = ClipReader(turned, (90, 160)).frame(1.0)
    red = np.argwhere(plain[..., 0].astype(int) - plain[..., 1] > 100)
    (y0, x0), (y1, x1) = red.min(axis=0), red.max(axis=0) + 1
    area = RedactedArea(x0 / 90, y0 / 160, (x1 - x0) / 90, (y1 - y0) / 160)
    assert y1 - y0 > x1 - x0 and reddest(ClipReader(turned, (90, 160), redact=[area]).frame(1.0)) <= 2


def test_from_and_to_hide_the_frames_at_their_edges_too(clip: Path) -> None:
    reader = ClipReader(clip, (160, 90), redact=[RedactedArea(*SECRET, start=1.0, end=2.0)])
    shown = [k for k in range(20) if reddest(reader.frame(k / 5 + 0.01)) > 100]
    assert [k for k in range(20) if k not in shown] == list(range(4, 11))   # 1.0 s is frame 5
    assert reddest(reader.frame(1.4)) <= 2   # back, as a loop does


def test_a_frame_held_across_from_or_to_is_hidden_all_the_time_it_shows(tmp_path: Path) -> None:
    held = write_secret_clip(tmp_path / "held.mp4", [0.0, 0.2, 0.4, 3.0, 3.2, 3.4], 6.0)   # as a screen recorder writes a still screen
    reader = ClipReader(held, (160, 90), redact=[RedactedArea(*SECRET, start=2.8, end=2.9)])
    assert reddest(reader.frame(0.1)) > 100
    assert max(reddest(reader.frame(t)) for t in (0.5, 1.5, 2.95)) <= 2   # the frame of 0.4 s shows the secret from 0.4 s
    last = ClipReader(held, (160, 90), redact=[RedactedArea(*SECRET, start=4.5, end=4.6)])
    assert reddest(last.frame(1.0)) > 100
    assert max(reddest(last.frame(t)) for t in (3.45, 5.9, 60.0)) <= 2   # and the last frame, held


def test_the_picture_changes_when_an_area_starts_on_the_frame_showing(tmp_path: Path) -> None:
    """The mobject keeps the picture it made last: a new set of areas on the same frame must replace it."""
    late = write_secret_clip(tmp_path / "late.mp4", [0.0, 0.2, 0.4], 0.6)
    mob = ClipMobject(late, ClipTiming(0.0, 0.6), redact=[RedactedArea(*SECRET, start=0.5)])
    now = SimpleNamespace(renderer=SimpleNamespace(time=0.0))
    mob.play(now)
    pictures = []
    for now.renderer.time in (0.0, 0.41, 0.0, 9.0):
        pictures.append(reddest(mob.get_pixel_array()) > 100)
    assert pictures == [True, False, True, False]
    mob.pixel_array[..., 3] = 128   # half faded
    assert reddest(mob.get_pixel_array()) <= 2


# ----- projects ------------------------------------------------------------------------------------


def load(make_project: Any, clip: Path, scenes: list[dict[str, Any]], **overrides: Any) -> Project:
    root = make_project(minimal_config(scenes=scenes, narration={"pad": 0.2, "words_per_second": 4.0}, **overrides))
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "clip.mp4").write_bytes(clip.read_bytes())
    Image.fromarray(secret_picture()).save(root / "assets" / "app.png")
    (root / "assets" / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><rect width="9" height="9"/></svg>', encoding="utf-8")
    return Project.load(root)


def take(scene_id: str, **params: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": "video_clip", "duration": 1.0, "params": {"path": "assets/clip.mp4", "fade": False, "region": "bleed", **params}}


def still(scene_id: str, kind: str, **params: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": kind, "params": {"path": "assets/app.png", **params}, "beats": beats(None)}


def test_a_dissolve_out_of_a_redacted_clip_shows_nothing_of_it(make_project: Any, clip: Path) -> None:
    project = load(make_project, clip, [take("a", redact=[SECRET]), take("b", trim=[1, 3], redact=[SECRET], match_previous={"dissolve": 3, "level": False})])
    treatment, text = opening_treatment(project, VideoPlan(project, 5), 1, 16 / 9)
    assert treatment is not None, text
    frame = shown_clip(project, VideoPlan(project, 5), 1, 16 / 9).frame(0.0, (160, 90))
    state = treatment.state(0.0)
    assert state is not None and state[1] == 0.75
    assert reddest(frame) <= 2 and reddest(treatment.apply(frame, state)) <= 2


def test_an_area_hidden_in_one_clip_only_does_not_change_the_match(make_project: Any, clip: Path) -> None:
    project = load(make_project, clip, [take("a", redact=[[0.0, 0.0, 1.0, 0.6]]), take("b", trim=[1, 3], match_previous=True)])
    treatment, text = opening_treatment(project, VideoPlan(project, 5), 1, 16 / 9)
    assert treatment is not None and treatment.state(0.0) is None and "R 1.000 G 1.000 B 1.000" in text


@pytest.mark.parametrize(
    ("kind", "changes", "message"),
    [
        ("screenshot", {"redact": [[0.1, 0.1, 0.0, 0.1]]}, "width and height must be more than 0"),
        ("image", {"redact": [[-0.1, 0.1, 0.2, 0.1]]}, "cannot be negative"),
        ("image", {"redact": [[0.1, 0.1, 0.2]]}, "at least 4 items"),
        ("image", {"redact": [0.1, 0.1, 0.2, 0.2]}, "list of areas"),
        ("image", {"redact": [[float("nan"), 0.1, 0.2, 0.2]]}, "finite number"),
        ("image", {"path": None, "generate": "a harbour", "redact": [SECRET]}, "generated picture has nothing to hide"),
        ("screenshot", {"redact": [{"area": SECRET, "from": 1}]}, "Extra inputs"),
        ("video_clip", {"redact": [{"area": SECRET, "from": 2, "to": 2}]}, "is not before"),
    ],
)
def test_params_errors(kind: str, changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        cls_of(kind).validate_params({"path": "assets/x.png", **changes}, Theme())


BAD_PROJECTS = [
    (still("s", "screenshot", redact=[[0.8, 0.1, 0.3, 0.1]]), "redact[0].area: [0.8, 0.1, 0.3, 0.1] is not inside the image (fractions"),
    (still("s", "screenshot", units="px", redact=[SECRET_PX, [150, 0, 20, 5]]), "redact[1].area: [150.0, 0.0, 20.0, 5.0] is not inside the image (160 x 90 px)"),
    (still("s", "image", redact=[[0.0, 1.0, 0.1, 0.1]]), "is not inside the image (fractions"),
    (still("s", "image", path="assets/logo.svg", redact=[SECRET]), "redact: hides pixels, and an .svg has none"),
    (still("s", "screenshot", path="assets/logo.svg", redact=[SECRET]), "path: assets/logo.svg is an .svg, and screenshot marks areas of pixels"),
    (take("s", units="px", redact=[[0, 80, 10, 20]]), "is not inside the clip (160 x 90 px)"),
    (take("s", redact=[{"area": SECRET, "from": 4.5}]), "redact[0].from: 4.5 s is after the part of the file that plays (0-3.84 s)"),
    (take("s", trim=[2, 3], redact=[{"area": SECRET, "to": 0.5}]), "redact[0].to: 0.5 s is before the part of the file that plays (2-3 s)"),
]


@pytest.mark.parametrize(("scene", "message"), BAD_PROJECTS)
def test_validate_and_the_scene_itself_refuse(scene: dict[str, Any], message: str, make_project: Any, clip: Path) -> None:
    project = load(make_project, clip, [scene])
    found = check_project(project)
    assert len(found) == 1 and message in found[0].replace("scenes[0].params.", "")
    cls = cls_of(scene["type"])
    unbuilt = cls.__new__(cls)   # construct refuses before it draws anything
    unbuilt.__dict__.update(project=project, spec=project.config.scenes[0], params=cls.validate_params(scene["params"], Theme()), beats=[])
    with pytest.raises(VidgenError) as raised:
        unbuilt.construct()
    assert str(raised.value).startswith("scene 's': ") and message in str(raised.value)


def test_validate_warns_about_the_same_file_shown_elsewhere(make_project: Any, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    scenes = [
        still("a", "screenshot", redact=[SECRET]), still("b", "image", path="./assets/app.png"), still("c", "image", redact=[SECRET]),
        take("d", redact=[SECRET]), take("e", trim=[1, 2], match_previous=True),
    ]
    overlay = {"type": "picture_in_picture", "clips": {"a": "assets/clip.mp4"}}
    project = load(make_project, clip, scenes, thumbnail={"title": "T", "image": "assets/app.png"}, overlays=[overlay])
    take_over_c = SimpleNamespace(take=project.root / "assets" / "clip.mp4", shot="c_b1", scene="c")
    monkeypatch.setattr("vidgen.videogen.compose.scene_placements", lambda project: [take_over_c])
    found = redact_warnings(project)
    assert {line.split(":")[0] for line in found} == {
        "scenes[1].params.path", "scenes[4].params.path", "overlays[0].clips.a", "thumbnail.image", "scenes[4].params", "the take of shot 'c_b1' over scene 'c'",
    }
    assert any("scene 'a' redacts, without redact" in line for line in found) and any("goes on from the clip of scene 'd'" in line for line in found)
    assert redact_warnings(load(make_project, clip, [still("a", "image"), still("b", "image")])) == []
    app = still("a", "screenshot", path="assets/first.png", redact=[SECRET], steps=[{"path": "assets/app.png"}])
    assert [line.split(":")[0] for line in redact_warnings(load(make_project, clip, [app, still("b", "image")]))] == ["scenes[1].params.path"]


def test_the_schema_takes_both_forms() -> None:
    cls_of("video_clip")
    doc = schema.params_schema(registry.get("video_clip"), [Theme()])
    assert errors(doc, {"path": "a.mp4", "redact": [SECRET, {"area": SECRET, "style": "pixelate", "from": 1, "to": 2}]}) == []
    assert errors(doc, {"path": "a.mp4", "redact": [[1, 2]]}) and errors(doc, {"path": "a.mp4", "redact": [{"area": SECRET, "style": "blur"}]})


# ----- rendered scenes -----------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.parametrize(
    "scene",
    [
        still("s", "screenshot", redact=[SECRET], steps=[{"callouts": [{"magnifier": [0.2, 0.3, 0.4, 0.3]}], "focus": True}]),
        still("s", "screenshot", redact=[SECRET], steps=[{"path": "assets/app.png", "callouts": [{"magnifier": [0.2, 0.3, 0.4, 0.3]}]}]),
        still("s", "image", units="px", redact=[SECRET_PX], fit="cover", ken_burns={"end_scale": 2.0, "end_focus": [0.4, 0.4]}),
        {**take("s", redact=[SECRET], fit="cover", steps=[{"callouts": [{"box": SECRET}], "focus": 2.0}]), "duration": None, "beats": beats(None)},
        {**take("s", redact=[{"area": SECRET, "from": 1, "to": 1.5}], trim=[0.8, 1.4]), "duration": 3.0},
    ],
    ids=["screenshot", "screenshot_step", "image", "video_clip", "held_last_frame"],
)
def test_no_rendered_frame_shows_the_secret(scene: dict[str, Any], make_project: Any, clip: Path, tmp_path: Path) -> None:
    theme = {"background": "#202020", "colors": {"highlight": "#00FFFF"}}   # nothing else on screen is red
    project = load(make_project, clip, [{k: v for k, v in scene.items() if v is not None}], theme=theme)
    frames = movie_frames(render(project, "s", tmp_path / "media"))
    assert len(frames) > 5 and max(reddest(frame) for frame in frames) < 25
