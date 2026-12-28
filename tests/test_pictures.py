"""Step 569: pictures are opened upright (EXIF orientation) by every user of a picture file, and
a transparent thumbnail picture keeps the card's background; colour profiles are applied."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import ExifTags, Image, ImageCms, ImageOps

from conftest import minimal_config
from test_builtin_scenes import cls_of
from vidgen import thumbnail as th
from vidgen.callouts import _source_pixels
from vidgen.pictures import open_upright
from vidgen.project import Project
from vidgen.scenes.image import load_image
from vidgen.theme import Theme

RED, BLUE = (255, 0, 0), (0, 0, 255)
#: Orientation -> how a viewer's picture is turned to get the stored pixels.
STORED = {1: None, 3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_90, 8: Image.Transpose.ROTATE_270}


def upright_picture() -> Image.Image:
    """80 x 48, blue with a red top left quarter."""
    picture = Image.new("RGB", (80, 48), BLUE)
    picture.paste(RED, (0, 0, 40, 24))
    return picture


def orientation_exif(orientation: int) -> Image.Exif:
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = orientation
    return exif


def save_photo(path: Path, orientation: int) -> Path:
    """:func:`upright_picture` stored as a phone held that way stores it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    turn = STORED[orientation]
    picture = upright_picture() if turn is None else upright_picture().transpose(turn)
    picture.save(path, exif=orientation_exif(orientation), **({"quality": 95} if path.suffix == ".jpg" else {}))
    return path


def close(pixel: object, color: tuple[int, int, int]) -> bool:
    return bool(np.abs(np.asarray(pixel, dtype=int)[:3] - color).max() <= 12)


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".webp", ".tif"])
@pytest.mark.parametrize("orientation", sorted(STORED))
def test_pictures_open_upright(tmp_path: Path, orientation: int, suffix: str) -> None:
    path = save_photo(tmp_path / f"photo{suffix}", orientation)
    picture = open_upright(path)
    assert picture.size == (80, 48) and picture.mode == "RGB"
    assert close(picture.getpixel((4, 4)), RED)
    assert all(close(picture.getpixel(corner), BLUE) for corner in ((75, 4), (4, 43), (75, 43)))
    for pixels in (load_image(path).pixel_array, _source_pixels(path)):
        assert pixels is not None and pixels.shape == (48, 80, 4)
        assert close(pixels[4, 4], RED) and close(pixels[43, 4], BLUE)


@pytest.mark.parametrize("orientation", range(1, 9))
def test_every_orientation_matches_pillow(tmp_path: Path, orientation: int) -> None:
    path = tmp_path / "photo.png"
    upright_picture().save(path, exif=orientation_exif(orientation))
    with Image.open(path) as stored:
        assert open_upright(path).tobytes() == ImageOps.exif_transpose(stored).tobytes()


def test_png_orientation_after_the_pixels(tmp_path: Path) -> None:
    """Some tools write a PNG's EXIF chunk last."""
    path = tmp_path / "late.png"
    upright_picture().transpose(STORED[6]).save(path)
    pixels, end = path.read_bytes()[:-12], path.read_bytes()[-12:]
    chunk = b"eXIf" + orientation_exif(6).tobytes().removeprefix(b"Exif\0\0")
    path.write_bytes(pixels + struct.pack(">I", len(chunk) - 4) + chunk + struct.pack(">I", zlib.crc32(chunk)) + end)
    assert open_upright(path).size == (80, 48)


@pytest.mark.parametrize("suffix", [".jpg", ".png", ".webp"])
def test_malformed_exif_leaves_the_picture_as_stored(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"bad{suffix}"
    upright_picture().save(path, exif=b"Exif\0\0not a TIFF header")
    assert open_upright(path).size == (80, 48)


def test_photo_with_another_malformed_tag_is_turned(tmp_path: Path) -> None:
    """Pillow cannot write this EXIF data back (a resolution stored as text)."""
    exif = orientation_exif(6)
    exif[ExifTags.Base.XResolution] = 72.0
    data = exif.tobytes().replace(struct.pack(">HH", ExifTags.Base.XResolution, 5), struct.pack(">HH", ExifTags.Base.XResolution, 2))
    path = tmp_path / "photo.jpg"
    upright_picture().transpose(STORED[6]).save(path, exif=data)
    with Image.open(path) as stored, pytest.raises(TypeError):
        ImageOps.exif_transpose(stored)
    assert open_upright(path).size == (80, 48)


def test_pictures_without_exif_keep_mode_and_pixels(tmp_path: Path) -> None:
    path = tmp_path / "palette.png"
    palette = Image.new("P", (6, 4), 1)
    palette.putpalette([0, 0, 0, 200, 30, 30])
    palette.putpixel((0, 0), 0)
    palette.save(path, transparency=0)
    picture = open_upright(path)
    assert picture.mode == "P" and picture.tobytes() == palette.tobytes()
    pixels = load_image(path).pixel_array
    assert pixels[0, 0, 3] == 0 and tuple(pixels[1, 1]) == (200, 30, 30, 255)


GREYS, GREYS_8_BIT = [0, 257, 30000, 65535], [0, 1, 117, 255]


def save_grey(path: Path, **options: object) -> Path:
    """:data:`GREYS` in a row, 16 bits each."""
    Image.fromarray(np.array([GREYS], dtype=np.uint16)).save(path, **options)
    return path


@pytest.mark.parametrize("name", ["grey.png", "grey.tif"])
def test_16_bit_greys_are_scaled(tmp_path: Path, name: str) -> None:
    path = save_grey(tmp_path / name)
    picture = open_upright(path)
    assert picture.mode == "L" and np.asarray(picture).tolist() == [GREYS_8_BIT]
    assert load_image(path).pixel_array[0].tolist() == [[grey] * 3 + [255] for grey in GREYS_8_BIT]


def test_turned_16_bit_greys(tmp_path: Path) -> None:
    turned = open_upright(save_grey(tmp_path / "grey.png", exif=orientation_exif(6)))
    assert np.asarray(turned).tolist() == [[grey] for grey in GREYS_8_BIT]


def test_transparent_16_bit_grey(tmp_path: Path) -> None:
    path = tmp_path / "clear.png"
    Image.fromarray(np.array([[30000, 30001]], dtype=np.uint16)).save(path, transparency=30000)   # both 117 in 8 bits
    assert open_upright(path).mode == "LA"
    assert load_image(path).pixel_array[0].tolist() == [[117, 117, 117, 0], [117, 117, 117, 255]]


def test_32_bit_greys_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "deep.tif"
    Image.fromarray(np.array([[0, 200, 70000]], dtype=np.int32)).save(path)
    picture = open_upright(path)
    assert picture.mode == "I" and np.asarray(picture).tolist() == [[0, 200, 70000]]


def display_p3() -> bytes:
    """A minimal ICC profile of Display P3: its primaries (adapted to D50) and the sRGB curve."""
    def fixed(*values: float) -> bytes:
        return struct.pack(f">{len(values)}i", *(round(v * 65536) for v in values))

    curve = b"para" + bytes(4) + struct.pack(">HH", 3, 0) + fixed(2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045)
    tags = {
        b"wtpt": b"XYZ " + bytes(4) + fixed(0.9642, 1.0, 0.8249),
        b"rXYZ": b"XYZ " + bytes(4) + fixed(0.51512, 0.24120, -0.00105),
        b"gXYZ": b"XYZ " + bytes(4) + fixed(0.29198, 0.69225, 0.04189),
        b"bXYZ": b"XYZ " + bytes(4) + fixed(0.15710, 0.06657, 0.78407),
        **{name: curve for name in (b"rTRC", b"gTRC", b"bTRC")},
    }
    table, data, start = struct.pack(">I", len(tags)), b"", 128 + 4 + 12 * len(tags)
    for name, content in tags.items():
        table += name + struct.pack(">II", start + len(data), len(content))
        data += content
    size = struct.pack(">I", start + len(data))
    header = size + bytes(4) + struct.pack(">I", 0x04000000) + b"mntrRGB XYZ " + bytes(12) + b"acsp" + bytes(28) + fixed(0.9642, 1.0, 0.8249)
    return header.ljust(128, b"\0") + table + data


#: sRGB's red in Display P3.
P3_RED = (234, 51, 35)


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "P"])
def test_a_colour_profile_is_applied_once(tmp_path: Path, mode: str) -> None:
    stored = Image.new("RGBA", (6, 4), (*P3_RED, 255))
    stored.paste((*P3_RED, 0), (0, 0, 3, 4))
    path, again = tmp_path / "p3.png", tmp_path / "again.png"
    stored.convert(mode).save(path, icc_profile=display_p3())
    picture = open_upright(path)
    assert picture.mode == ("RGB" if mode == "RGB" else "RGBA") and "icc_profile" not in picture.info
    assert np.abs(np.asarray(picture)[..., :3].astype(int) - RED).max() <= 2
    if mode == "RGBA":
        assert picture.getchannel("A").tobytes() == stored.getchannel("A").tobytes()
    picture.save(again)
    assert open_upright(again).tobytes() == picture.tobytes()


def test_a_transparent_colour_stays_transparent_when_converted(tmp_path: Path) -> None:
    path = tmp_path / "key.png"
    stored = Image.new("RGB", (2, 1), P3_RED)
    stored.putpixel((0, 0), (0, 255, 0))
    stored.save(path, transparency=(0, 255, 0), icc_profile=display_p3())
    assert load_image(path).pixel_array[0, :, 3].tolist() == [0, 255]


def test_profiles_that_change_nothing(tmp_path: Path) -> None:
    """An sRGB profile, a damaged one, one of another kind of picture, and any on a grey picture."""
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("LAB")).tobytes()
    noise = Image.fromarray(np.random.default_rng(1).integers(0, 256, (8, 8, 3), dtype=np.uint8))
    for k, (picture, profile) in enumerate([(noise, srgb), (noise, b"not a profile"), (noise, display_p3()[:200]), (noise, lab), (noise.convert("L"), display_p3())]):
        path = tmp_path / f"{k}.png"
        picture.save(path, icc_profile=profile)
        opened = open_upright(path)
        assert opened.mode == picture.mode and opened.tobytes() == picture.tobytes(), k


@pytest.mark.parametrize(("kind", "params"), [
    ("image", {"redact": [{"area": [0, 0, 5, 5]}], "units": "px"}),
    ("screenshot", {"steps": [{"callouts": [{"kind": "box", "area": [0, 0, 5, 5]}]}], "units": "px"}),
])
def test_validate_finds_a_picture_that_ends_too_early(make_project, kind: str, params: dict) -> None:
    root = make_project(minimal_config())
    save_photo(root / "assets" / "cut.jpg", 1)
    whole = (root / "assets" / "cut.jpg").read_bytes()
    cls = cls_of(kind)
    checked = cls.Params.model_validate({"path": "assets/cut.jpg", **params})
    assert cls.validate_project(checked, Project.load(root)) == []
    (root / "assets" / "cut.jpg").write_bytes(whole[: len(whole) * 3 // 4])
    [problem] = cls.validate_project(checked, Project.load(root))
    assert problem.startswith("path: cannot read the picture assets/cut.jpg: ")


def test_screenshot_pixel_areas_are_of_the_upright_picture(make_project) -> None:
    root = make_project(minimal_config())
    save_photo(root / "assets" / "photo.jpg", 6)
    project, scene = Project.load(root), cls_of("screenshot")

    def problems(area: list[int]) -> list[str]:
        params = {"path": "assets/photo.jpg", "units": "px", "steps": [{"box": area}]}
        return scene.validate_project(scene.validate_params(params, Theme()), project)

    assert problems([50, 10, 30, 30]) == []
    assert "not inside the image (80 x 48 px)" in problems([10, 50, 30, 30])[0]


def designed(make_project, name: str, picture: Path | Image.Image) -> Image.Image:
    root = make_project(minimal_config(thumbnail={"title": "Photo", "image": "assets/pic.png", "background": "#204060"}), folder=name)
    target = root / "assets" / "pic.png"
    target.parent.mkdir(exist_ok=True)
    if isinstance(picture, Path):
        target.write_bytes(picture.read_bytes())
    else:
        picture.save(target)
    project = Project.load(root)
    return th.design_thumbnail(project, Theme(), project.config.thumbnail, (320, 180))[0]


def test_thumbnail_picture_shows_the_background_through(make_project) -> None:
    picture = Image.new("RGBA", (134, 180), (0, 0, 0, 0))
    picture.paste((200, 30, 30, 255), (0, 90, 134, 180))
    image = designed(make_project, "clear", picture)
    assert image.mode == "RGB"
    assert image.getpixel((300, 20)) == (0x20, 0x40, 0x60) and image.getpixel((300, 160)) == (200, 30, 30)


def test_thumbnail_picture_is_upright(make_project, tmp_path: Path) -> None:
    image = designed(make_project, "turned", save_photo(tmp_path / "photo.jpg", 6))
    assert close(image.getpixel((200, 20)), RED)
    assert all(close(image.getpixel(corner), BLUE) for corner in ((310, 20), (200, 170), (310, 170)))
