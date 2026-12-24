"""Built-in overlay: ``side_picture`` — a still picture beside (in 9:16 above) any scene."""

from collections.abc import Sequence
from typing import Any, Literal

import numpy as np
from PIL import Image as PILImage

from vidgen.api import *

from .image import check_image, is_vector, load_image
from .pixel_pictures import rounded_mask, shift_to_whole_pixels, stretch_over

#: Corner radius of the picture (units).
CORNER_RADIUS = 0.15
#: Gap (units) between the picture and its caption.
CAPTION_GAP = 0.2
#: Room (units) kept free under the caption in 9:16, so that it does not look like the scene's text.
CAPTION_MARGIN = 0.25
#: The caption's height at most, as a share of the column's.
CAPTION_SHARE = 0.3


@overlay("side_picture")
class SidePicture(Overlay):
    """A still picture beside a scene: a portrait beside bullets, a product photo beside a stat.

    It stands in a column at the right or left of the safe area, in 9:16 in a band along its top,
    and the scene is laid out in the room left. Bottom captions stay below it, top ones above it.
    """

    yields = True
    layer = -1   # under the captions, lower thirds and other overlays

    class Options(OverlayOptions):
        image: str = Field(min_length=1)
        """Picture file relative to the project (e.g. assets/ada.jpg): a .png, .jpg, .webp..., not an .svg."""
        side: Literal["right", "left"] = "right"
        """right or left of the scene (9:16: no effect, it is above the scene)."""
        width: float = Field(0.38, ge=0.2, le=0.5)
        """Width of its column as a share of the safe area's width (9:16: height of its band, as a share of the safe area's height)."""
        fit: Literal["cover", "contain"] = "cover"
        """cover: fills the column, what does not fit is cut from both sides; contain: the whole picture."""
        caption: TranslatableStr = ""
        """A short text under the picture (a name, a year, a credit)."""

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """The picture must be a file with pixels, and its scenes leave room for it."""
        if is_vector(options.image):
            return [f"image: {options.image} is an .svg, and this overlay draws pixels; save it as a PNG"]
        problems = check_image(project, options.image, "image")
        for scene_id in scenes:
            kind = project.scene(scene_id).type
            entry = find_scene_type(kind)
            if entry is not None and not entry.cls.takes_host:
                problems.append(f"scene '{scene_id}' (type {kind}) fills the whole frame and leaves no room for a side picture; "
                                f"put {scene_id} in the overlay's exclude, or give the scene `overlays: {{side_picture: false}}` "
                                "(when the overlay has an id, write it instead of side_picture)")
        return problems

    def default_reserve(self) -> bool:
        """Scenes keep clear of it."""
        return True

    def build(self) -> Mobject:
        o = self.options
        area = shorts_area(self.context.project)
        above = orientation() == "portrait"
        size = o.width * (area.height if above else area.width)
        align = "top" if above else o.side

        def column_in(room: Region) -> Mobject:
            """The column, invisible: it reserves its whole room also when the picture is smaller."""
            width, height = (room.width, min(size, room.height)) if above else (min(size, room.width), room.height)
            return place(Rectangle(width=width, height=height).set_fill(opacity=0).set_stroke(width=0), room, fit="none", align=align)

        column = column_in(area)
        free = self.clear_area(area, column)   # e.g. above bottom captions
        if free is not area:
            column = column_in(free)
        caption = None
        if o.caption:
            caption = readable_text(o.caption, Region(0, 0, column.width, CAPTION_SHARE * column.height), size="caption")
        margin = CAPTION_MARGIN if above and caption is not None else 0.0
        room = column.height - margin - (caption.height + CAPTION_GAP if caption is not None else 0.0)
        shown = Group(self._picture(column.width, room))
        if caption is not None:
            shown.add(caption.next_to(shown, DOWN, buff=CAPTION_GAP))
        shown.move_to(column).shift(UP * margin / 2)
        shift_to_whole_pixels(shown[0])   # so that the picture is not resampled
        return Group(column, shown)

    def _picture(self, width: float, height: float) -> ImageMobject:
        """The picture with round corners, filling ``width`` x ``height`` or (``contain``) fitted
        into it, resized to the pixels it covers."""
        source = PILImage.fromarray(load_image(self.context.project.asset(self.options.image)).pixel_array)
        aspect = source.width / source.height
        if self.options.fit == "contain":
            width, height = min(width, height * aspect), min(height, width / aspect)
        pixel = config.frame_width / config.pixel_width
        columns, rows = (max(int(length / pixel + 1e-6), 1) for length in (width, height))
        x, y, w, h = cover_crop(aspect, columns / rows)
        part = (x * source.width, y * source.height, (x + w) * source.width, (y + h) * source.height)
        pixels = np.array(source.resize((columns, rows), PILImage.Resampling.LANCZOS, box=part))
        pixels[..., 3] = np.rint(pixels[..., 3] * rounded_mask(columns, rows, CORNER_RADIUS / pixel))
        picture = ImageMobject(pixels)
        stretch_over(picture, Rectangle(width=columns * pixel, height=rows * pixel))
        return picture
