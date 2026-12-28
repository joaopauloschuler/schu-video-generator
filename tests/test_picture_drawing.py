"""Pictures that reach beyond the frame are drawn only where they show, as Manim draws them."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from manim import DEGREES, ImageMobject, MovingCamera, tempconfig

from vidgen.cartoon.lighting import LightGrade
from vidgen.cartoon.shading import LIT, StageLight
from vidgen.picture_drawing import install_cropped_drawing


@pytest.fixture(autouse=True)
def small_frame() -> Iterator[None]:
    with tempconfig({"pixel_width": 160, "pixel_height": 90, "frame_width": 8 * 16 / 9, "frame_height": 8.0}):
        yield


def picture(transparent: bool = False, angle: float = 0.0) -> ImageMobject:
    pixels = np.random.default_rng(1).integers(0, 256, (60, 100, 4), dtype=np.uint8)
    if not transparent:
        pixels[..., 3] = 255
    return ImageMobject(pixels).scale_to_fit_height(7).rotate(angle * DEGREES)


def camera_at(zoom: float, x: float = 0.0, y: float = 0.0) -> tuple[Any, list[Any]]:
    """A camera zoomed in on a point, and the pictures Manim's own drawing gets."""
    camera, drawn_by_manim = MovingCamera(), []
    camera.frame.scale(1 / zoom).move_to([x, y, 0])
    camera.reset()
    camera.pixel_array[..., :3] = (30, 90, 160)
    manims = camera.display_image_mobject

    def display(image: Any, pixel_array: np.ndarray) -> None:
        drawn_by_manim.append(image)
        manims(image, pixel_array)

    camera.display_image_mobject = display
    return camera, drawn_by_manim


@pytest.mark.parametrize("look", [{}, {"transparent": True}, {"angle": 17}, {"angle": -128, "transparent": True}])
def test_a_picture_beyond_the_frame_looks_as_manim_draws_it(look: dict[str, Any]) -> None:
    image = picture(**look)
    for view in ((1, 3.0, 1.0), (3, 0.0, 0.0), (3, -5.03, 2.91), (8, 1.234, -0.777)):
        (theirs, _), (mine, by_manim) = camera_at(*view), camera_at(*view)
        install_cropped_drawing(mine)
        for camera in (theirs, mine):
            camera.display_image_mobject(image, camera.pixel_array)
        assert not by_manim
        assert np.abs(theirs.pixel_array.astype(int) - mine.pixel_array.astype(int)).max() <= 2
        assert np.ptp(mine.pixel_array[..., 0]) > 100   # the picture is there


def test_inside_the_frame_manim_draws_and_outside_nothing_is_drawn() -> None:
    camera, by_manim = camera_at(1)
    install_cropped_drawing(camera)
    camera.display_image_mobject(image := picture(), camera.pixel_array)
    assert by_manim == [image]
    camera, by_manim = camera_at(8, 100, 0)
    install_cropped_drawing(camera)
    before = camera.pixel_array.copy()
    camera.display_image_mobject(image, camera.pixel_array)
    assert not by_manim and np.array_equal(camera.pixel_array, before)


def test_the_stage_light_still_grades_a_cropped_picture() -> None:
    image = picture()
    setattr(image, LIT, True)
    (plain, _), (lit, by_manim) = camera_at(4), camera_at(4)
    for camera in (plain, lit):
        install_cropped_drawing(camera)
    StageLight(lit, LightGrade(multiply=(0.4, 0.5, 0.8)))
    for camera in (plain, lit):
        camera.display_image_mobject(image, camera.pixel_array)
    assert not by_manim and lit.pixel_array[..., 0].mean() < plain.pixel_array[..., 0].mean() - 10


def test_a_manim_that_draws_pictures_another_way_is_left_alone() -> None:
    class OlderCamera:
        def display_image_mobject(self, image: Any, pixel_array: np.ndarray) -> None:
            """Manim 0.19: resizes and rotates."""

    camera = OlderCamera()
    install_cropped_drawing(camera)
    assert not vars(camera)
