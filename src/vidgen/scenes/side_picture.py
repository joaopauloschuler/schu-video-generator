"""Built-in overlay: ``side_picture`` — a still picture beside (in 9:16 above) any scene."""

from collections.abc import Sequence
from typing import Any, Literal

from vidgen.api import *

from .image import check_pixel_picture
from .pixel_pictures import rounded_picture, shift_to_whole_pixels
from .side_column import full_frame_problems, side_column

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
    layer = -2   # under cutaways, the captions, lower thirds and other overlays

    class Options(OverlayOptions):
        image: str = Field(min_length=1)
        """Picture file relative to the project (e.g. assets/ada.jpg): a .png, .jpg, .webp..., not an .svg."""
        side: Literal["right", "left"] = "right"
        """right or left of the scene (9:16: no effect, it is above the scene)."""
        width: float = Field(0.38, ge=0.2, le=0.5)
        """Width of its column as a share of the safe area's width (9:16: height of its band, as a share of the safe area's height)."""
        fit: Literal["cover", "contain"] = "cover"
        """cover: fills the column, what does not fit is cut from both sides; contain: the whole picture."""
        caption: TranslatableWords = ""
        """A short text under the picture (a name, a year, a credit)."""

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """The picture must be a file with pixels, and its scenes leave room for it."""
        return check_pixel_picture(project, options.image, "image", "this overlay") + full_frame_problems(project, scenes, "side_picture", "a side picture")

    def default_reserve(self) -> bool:
        """Scenes keep clear of it."""
        return True

    def build(self) -> Mobject:
        o = self.options
        column = side_column(self, o.side, o.width)
        caption = None
        if o.caption:
            caption = readable_text(o.caption, Region(0, 0, column.width, CAPTION_SHARE * column.height), size="caption")
        margin = CAPTION_MARGIN if orientation() == "portrait" and caption is not None else 0.0
        room = column.height - margin - (caption.height + CAPTION_GAP if caption is not None else 0.0)
        shown = Group(self._picture(column.width, room))
        if caption is not None:
            shown.add(caption.next_to(shown, DOWN, buff=CAPTION_GAP))
        shown.move_to(column).shift(UP * margin / 2)
        shift_to_whole_pixels(shown[0])   # so that the picture is not resampled
        return Group(column, shown)

    def _picture(self, width: float, height: float) -> ImageMobject:
        """The picture with round corners, filling ``width`` x ``height`` or (``contain``) fitted
        into it."""
        from vidgen.pictures import upright_size

        path = self.context.project.asset(self.options.image)
        if self.options.fit == "contain":
            columns, rows = upright_size(path)
            width, height = min(width, height * columns / rows), min(height, width * rows / columns)
        return rounded_picture(path, width, height, CORNER_RADIUS)
