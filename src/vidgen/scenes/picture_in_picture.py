"""Built-in overlay: ``picture_in_picture`` — a muted clip per scene in a corner of the frame."""

import math
from collections.abc import Hashable, Sequence
from functools import cached_property
from typing import Any, Literal

import numpy as np
from PIL import Image as PILImage
from PIL import ImageDraw

from vidgen.api import *
from vidgen.clips import ClipReader, cover_crop

from .overlays import Corner
from .video_clip import check_clip

#: Seconds over which the picture fades as its clip ends (``after: hide``).
FADE = 0.3
#: Corner radius of the ``rounded`` shape, as a share of the picture's height.
ROUNDED_RADIUS = 0.12
#: How many times larger the shape's mask is drawn before it is scaled down (a smooth edge).
MASK_SCALE = 4


@overlay("picture_in_picture")
class PictureInPicture(Overlay):
    """A muted clip per scene in a corner over the scene: a presenter's face, a sign-language
    interpreter, a second clip.

    A scene's clip starts with the scene and is cut where the scene ends; scenes without one show
    nothing. Scene layouts keep clear of it, and it sits above bottom captions.
    """

    yields = True
    pieces = 2   # the picture, its border
    redrawn_pieces = (0,)

    class Options(OverlayOptions):
        clips: dict[str, str] = Field(min_length=1)
        """The clip of each scene: scene id -> video file relative to the project (e.g. {intro: assets/face_intro.mp4}); its sound is not played."""
        corner: Corner = "bottom_right"
        """top_left, top_right, bottom_left or bottom_right (of the safe area)."""
        shape: Literal["circle", "rounded"] = "circle"
        """circle or rounded (a rectangle with round corners)."""
        aspect: float = Field(1.0, ge=0.5, le=2)
        """Width / height of the rounded shape; what the clip has more of is cut from both sides."""
        size: float = Field(0.24, ge=0.05, le=0.6)
        """Height, as a share of the frame's shorter side."""
        border: float = Field(0.025, ge=0, le=0.1)
        """Width of the border, as a share of the picture's height (0: none)."""
        border_color: ThemeColor = "primary"
        """Border colour."""
        after: Literal["hide", "hold"] = "hide"
        """When a clip ends more than 0.3 s before its scene: hide (it fades out) or hold (its last frame stays)."""

        @model_validator(mode="after")
        def _circle_is_round(self) -> "PictureInPicture.Options":
            if self.shape == "circle" and self.aspect != 1:
                raise ValueError("aspect: a circle is as wide as it is high; use shape: rounded")
            return self

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """Every clip must be a video file, and its scene one the overlay is drawn on (a cut may
        leave out scenes that have a clip)."""
        problems = []
        ids = [s.id for s in project.config.scenes]
        for scene_id, path in options.clips.items():
            if project.config.cut is None and scene_id not in ids:
                problems.append(f"clips: unknown scene '{scene_id}' (scenes: {', '.join(ids)})")
            elif project.config.cut is None and scene_id not in scenes:
                problems.append(f"clips: the overlay is not drawn on scene '{scene_id}' (see its scenes / exclude, or the scene's overlays)")
            problems += check_clip(project, path, "clips")
        return problems

    @cached_property
    def _clip(self) -> tuple[Any, ClipInfo] | None:
        """The scene's clip file and what is known about it, ``None`` when the scene has none."""
        rel = self.options.clips.get(self.context.scene_id)
        if rel is None:
            return None
        path = self.context.project.asset(rel)
        return path, probe_clip(path)

    def window(self) -> tuple[float, float]:
        """From the scene's start to the clip's end, without an end when its last frame stays:
        ``hold``, or no time left to fade before the scene ends. Empty on a scene without a clip."""
        scene = self.context.scene
        if self._clip is None:
            return scene.start, scene.start
        end = scene.start + self._clip[1].duration
        return scene.start, math.inf if self.options.after == "hold" or end > scene.cut - FADE else end

    def default_reserve(self) -> bool:
        """Scenes keep clear of it."""
        return True

    def build(self) -> Mobject | None:
        if self._clip is None:
            return None
        o = self.options
        path, info = self._clip
        area = shorts_area(self.context.project)
        pixel = config.frame_width / config.pixel_width
        height = min(o.size * min(config.frame_width, config.frame_height), area.width / o.aspect)
        columns, rows = max(round(height * o.aspect / pixel), 1), max(round(height / pixel), 1)
        radius = (0.5 if o.shape == "circle" else ROUNDED_RADIUS) * rows
        border = RoundedRectangle(corner_radius=radius * pixel, width=columns * pixel, height=rows * pixel)
        border.set_fill(opacity=0).set_stroke(resolve_color(o.border_color), width=o.border * height * 100)
        place(border, area, fit="none", align=o.corner)
        free = self.clear_area(area, border)   # e.g. above bottom captions
        if free is not area:
            place(border, free, fit="none", align=o.corner)
        left, top = border.get_corner(UL)[:2]   # on whole pixels, so that the picture is not resampled
        column, row = (left + config.frame_width / 2) / pixel, (config.frame_height / 2 - top) / pixel
        border.shift([(round(column) - column) * pixel, (row - round(row)) * pixel, 0])
        self._reader = ClipReader(path, (columns, rows), cover_crop(info.aspect, columns / rows))
        self._mask = _rounded_mask(columns, rows, radius)
        picture = ImageMobject(np.zeros((1, 1, 4), dtype=np.uint8))
        # a hair larger: Manim rounds an image's corners down to pixels, which may cost a row or a column
        picture.stretch_to_fit_width(border.width + 0.02 * pixel).stretch_to_fit_height(border.height + 0.02 * pixel).move_to(border)
        return Group(picture, border)

    def state(self, t: float) -> Hashable | None:
        """The clip's time shown and the opacity; the border's opacity."""
        assert self._clip is not None
        start, end = self.interval()
        opacity = round(self.transition(t, start, end, 0.0, FADE if self.options.after == "hide" else 0.0), 3)
        if opacity <= 0:
            return None
        shown = ClipTiming(0.0, self._clip[1].duration).source_time(t - self.context.scene.start)
        return (round(shown, 6), opacity), (opacity,) if self.options.border else None

    def pose_piece(self, mobject: Mobject, index: int, state: Hashable) -> Mobject:
        opacity = float(state[-1])   # type: ignore[index]
        piece = mobject.submobjects[index]
        if index == 1:
            return piece if opacity >= 1 else with_opacity(piece, opacity)
        pixels = self._reader.frame(state[0]).copy()   # type: ignore[index]
        pixels[..., 3] = np.rint(pixels[..., 3] * self._mask * opacity)
        picture = piece.copy()
        picture.pixel_array = pixels
        return picture

    def settled(self, state: Hashable) -> bool:
        """Not fading."""
        return float(state[0][-1]) >= 1   # type: ignore[index]

    def close(self) -> None:
        """Release the clip file."""
        self._reader.close()


def _rounded_mask(width: int, height: int, radius: float) -> np.ndarray:
    """A ``height`` x ``width`` rectangle with round corners as opacities (0..1), its edge smooth."""
    large = PILImage.new("L", (width * MASK_SCALE, height * MASK_SCALE))
    ImageDraw.Draw(large).rounded_rectangle((0, 0, large.width - 1, large.height - 1), radius * MASK_SCALE, fill=255)
    return np.asarray(large.resize((width, height), PILImage.Resampling.BOX), dtype=float) / 255
