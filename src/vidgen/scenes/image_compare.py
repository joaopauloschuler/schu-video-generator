"""``image_compare``: a before and an after picture in one place, with a divider that moves between them."""

import logging
import math
from collections.abc import Callable
from typing import Annotated, Any, Literal

import numpy as np
from PIL import Image as PILImage

from vidgen.api import *

from .baselines import text_baseline
from .image import check_pixel_picture
from .pixel_pictures import rounded_mask, shift_to_whole_pixels, stretch_over

log = logging.getLogger("vidgen.scenes")

#: The share of the picture that shows ``before``, for the names in ``steps``.
NAMED_STEPS = {"before": 1.0, "after": 0.0}
#: Difference in shape (width / height) from which the cut of ``after`` is logged.
SHAPE_TOLERANCE = 0.02
CORNER_RADIUS = 0.15
#: Sizes (units) of the divider: its line, the edge round it in the background colour, its handle.
LINE_WIDTH, EDGE_WIDTH, HANDLE_RADIUS = 0.05, 0.025, 0.28
#: A label with its distance from the corner takes at most this share of the picture's width, and of its height.
LABEL_SHARE = 0.45
#: Space (units) between a label's plate and the picture's edges, and round the text on the plate.
LABEL_INSET, PLATE_PAD_X, PLATE_PAD_Y = 0.2, 0.2, 0.15
PLATE_OPACITY = 0.85
ENTRANCE_SECONDS, SWEEP_SECONDS = 1.0, 1.2
#: The part of a sweep a label takes to fade.
FADE_SHARE = 0.25


class ComparedPicture(SceneParams):
    """The picture before: ``{path, label?}``."""

    path: str = Field(min_length=1)
    """Picture file relative to the project (assets/lake_2000.jpg): a .png, .jpg, .webp..., not an .svg."""
    label: TranslatableStr = ""
    """Short text on a plate in the picture's outer corner."""

    @field_validator("label")
    @classmethod
    def _blank_is_no_label(cls, label: str) -> str:
        return label if label.strip() else ""


class AfterPicture(ComparedPicture):
    """The picture after: ``{path, label?, focus?}``."""

    focus: tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]] = (0.5, 0.5)
    """[x, y] in 0-1 (0,0 = top left): the point kept nearest the middle when it is cut to the shape of before."""


class _PictureGroup(Group):
    """A group whose updaters go on while an animation of it plays (Manim suspends them)."""

    def suspend_updating(self, recursive: bool = True) -> "_PictureGroup":
        """Nothing: the picture's columns must follow the divider also during a dim."""
        return self


class _DividedPicture:
    """Two pictures of one size in one place: ``share`` of it, from the left (or the top), shows
    the first. ``mobject`` holds the picture and the divider."""

    def __init__(self, before: np.ndarray, after: np.ndarray, center: Any, vertical: bool, ink: str, edge: str) -> None:
        rows, columns = before.shape[:2]
        pixel = config.frame_width / config.pixel_width
        self._pictures, self._axis = (before, after), 1 if vertical else 0
        self.share = 1.0
        alpha = np.rint(255 * rounded_mask(columns, rows, CORNER_RADIUS / pixel)).astype(np.uint8)
        self.image = ImageMobject(np.dstack([before, alpha]))
        stretch_over(self.image, Rectangle(width=columns * pixel, height=rows * pixel).move_to(center))
        shift_to_whole_pixels(self.image)
        # after the animations of a frame: a dim or a highlight writes back the pixels from when it began
        self.image.add_updater(lambda image: self._paint(image))   # not the method: a fade's copy would copy both pictures
        across = (rows if self._axis == 0 else columns) * pixel
        self._size = (columns * pixel, rows * pixel)
        self._radius = min(HANDLE_RADIUS, 0.15 * across)
        line = VGroup(*[Rectangle(width=LINE_WIDTH + 2 * margin, height=across) for margin in (EDGE_WIDTH, 0)])
        disc = VGroup(*[Circle(radius=self._radius - margin) for margin in (0, EDGE_WIDTH)])
        tip, back, half = 0.72 * self._radius, 0.27 * self._radius, 0.36 * self._radius
        arrows = VGroup(*[Polygon([side * tip, 0, 0], [side * back, half, 0], [side * back, -half, 0]) for side in (-1, 1)])
        for part, color in ((line[0], edge), (line[1], ink), (disc[0], edge), (disc[1], ink), (arrows, edge)):
            part.set_stroke(width=0).set_fill(color, opacity=1)
        divider = VGroup(line, disc, arrows)
        if vertical:
            divider.rotate(PI / 2, about_point=ORIGIN)
        self._line = [(part, part.points.copy()) for part in line]
        self._handle = [(part, part.points.copy()) for part in (*disc, *arrows)]
        self.mobject = _PictureGroup(self.image, divider)

    @property
    def length(self) -> float:
        """The length (units) the divider moves along."""
        return self._size[self._axis]

    def show(self, share: float) -> None:
        """Move the divider to ``share``. Near an edge it gets narrower, so that nothing of it
        stands outside the picture; at the edge nothing is left."""
        self.share = share
        self._paint(self.image)
        free = max(min(share, 1 - share), 0.0) * self.length   # between the divider's middle and the nearer edge
        corner = max(CORNER_RADIUS - free, 0.0)
        across = self._size[1 - self._axis]
        shorter = 1 - 2 * (CORNER_RADIUS - math.sqrt(CORNER_RADIUS**2 - corner**2)) / across
        middle = self.image.get_center()
        middle[self._axis] += (share - 0.5) * self.length * (1 if self._axis == 0 else -1)
        narrow = min(1.0, free / (LINE_WIDTH / 2 + EDGE_WIDTH))
        handle = min(1.0, free / self._radius)
        for parts, scale in ((self._line, (narrow, shorter)), (self._handle, (handle, handle))):
            factors = np.array([*(scale if self._axis == 0 else scale[::-1]), 1.0])
            for part, points in parts:
                part.points = points * factors + middle

    def _paint(self, image: Mobject) -> None:
        """Write both pictures' colours into ``image``; its opacities stay as they are."""
        before, after = self._pictures
        pixels = image.pixel_array
        edge = round(self.share * before.shape[1 - self._axis])
        if self._axis == 0:
            pixels[:, :edge, :3], pixels[:, edge:, :3] = before[:, :edge], after[:, edge:]
        else:
            pixels[:edge, :, :3], pixels[edge:, :, :3] = before[:edge], after[edge:]


class _Sweep(Animation):
    """Move the divider of ``divided`` to ``share``."""

    def __init__(self, divided: _DividedPicture, share: float, **kwargs: Any) -> None:
        super().__init__(divided.mobject, **kwargs)
        self.divided, self.start, self.end = divided, divided.share, share

    def create_starting_mobject(self) -> Mobject:
        """No copy (the base class copies the pictures; nothing here reads it)."""
        return Mobject()

    def interpolate_mobject(self, alpha: float) -> None:
        """Place the divider."""
        progress = self.rate_func(alpha)
        self.divided.show((1 - progress) * self.start + progress * self.end)


@scene("image_compare")
class ImageCompare(NarratedScene):
    """A before and an after picture in the same place, with a divider between them: ``before``
    shows at its left (or above it), ``after`` at its right (or below it). Beat *i* moves the
    divider to ``steps[i]``; extra beats hold. A label fades out while its side is narrower than
    the label.

    Action targets: ``heading``, ``picture`` (with the divider), ``label:before`` and ``label:after``.
    """

    outro = 0.5
    target_patterns = ("heading", "picture", "label:before", "label:after")
    takes_reveals = False   # its steps are written per beat

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), ``picture`` and ``label:<side>`` of each labelled picture."""
        labels = [f"label:{side}" for side in NAMED_STEPS if getattr(params, side).label]
        return (["heading"] if params.heading else []) + ["picture", *labels]

    class Params(SceneParams):
        before: ComparedPicture
        """The picture before, {path, label?}; the shape of the scene's picture."""
        after: AfterPicture
        """The picture after, {path, label?, focus?}, cut to the shape of before."""
        direction: Literal["horizontal", "vertical"] = "horizontal"
        """horizontal: the divider moves left and right; vertical: up and down (before is above it)."""
        steps: list[float | Literal["before", "after"]] | None = Field(default=None, min_length=1)
        """Where the divider goes, one per beat: before or after (only that picture), or the share (0-1) that still shows before. Default: before, after, 0.5 (before, 0.5 with fewer than three beats)."""
        heading: TranslatableStr = ""
        """Optional heading, shown with the picture."""
        color: ThemeColor = "text"
        """Label color."""
        heading_color: ThemeColor = "text"
        """Heading color."""
        size: ThemeSize = "body"
        """Label text size (both labels are reduced together when space is short)."""
        heading_size: ThemeSize = "heading"
        """Heading text size."""

        @field_validator("steps", mode="before")
        @classmethod
        def _names_or_shares(cls, steps: Any) -> Any:
            for i, step in enumerate(steps if isinstance(steps, list) else []):
                is_share = isinstance(step, (int, float)) and not isinstance(step, bool) and 0 <= step <= 1
                if not is_share and step not in tuple(NAMED_STEPS):
                    raise ValueError(f"steps[{i}] must be before, after or a number from 0 to 1 (the share that still shows before), got {step!r}")
            return steps

        def positions(self, beats: int) -> list[float]:
            """The share that shows ``before`` after each step, in a scene of ``beats`` beats."""
            steps = self.steps or (["before", "after", 0.5] if beats > 2 else ["before", 0.5])
            return [NAMED_STEPS[step] if isinstance(step, str) else float(step) for step in steps]

    #: In a vertical frame the labels grow by this factor (as ``photos``').
    portrait_growth = 1.3

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        """Both pictures must be files with pixels."""
        problems = super().validate_project(params, project)
        for side in NAMED_STEPS:
            problems += check_pixel_picture(project, getattr(params, side).path, f"{side}.path", "this scene")
        return problems

    @classmethod
    def action_sequence_problems(cls, spec: Any, params: Any, uses: list[Any]) -> list[tuple[str, str]]:
        """Also here, where the beats are known: more ``steps`` than beats."""
        problems = super().action_sequence_problems(spec, params, uses)
        beats, steps = spec.full_beats, len(params.steps or [])
        if 0 < beats < steps:
            problems.append(("params.steps", f"{steps} steps on {beats} beat{'s' if beats > 1 else ''}: every step needs a beat of its own"))
        return problems

    def construct(self) -> None:
        p = self.params
        problems = type(self).validate_project(p, self.project)
        if problems:
            raise VidgenError(f"scene '{self.spec.id}': {problems[0]}")
        body = self.safe_area
        first: list[Target] = []
        if p.heading:
            heading = chart_title(p.heading, size=p.heading_size, color=p.heading_color, area=body)
            body = body.below(heading, gap=0.6 if self.is_portrait else 0.45)
            first.append(self.target("heading", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)]))
        positions = p.positions(self.full_beats)
        self.divided = self._divided_picture(body)
        self.picture = self.target("picture", self.divided.mobject, outline=self.divided.image)
        self.divided.show(positions[0])
        self.labels = {side: self.target(f"label:{side}", label) for side, label in self._labels().items()}

        def arrive() -> list[Animation]:
            labels = [label for side, label in self.labels.items() if self._has_room(side, positions[0])]
            return [a for target in (*first, self.picture, *labels) for a in self.entrance(target)]

        steps: list[Callable[[], list[Animation]]] = [arrive, *(lambda share=share: self._sweep(share) for share in positions[1:])]
        self.reveal(steps, cap=[ENTRANCE_SECONDS] + [SWEEP_SECONDS] * (len(steps) - 1))
        self.finish()

    # ----- layout --------------------------------------------------------------------------------

    def _divided_picture(self, body: Region) -> _DividedPicture:
        """Both pictures at the largest size ``before`` has in ``body``, in whole pixels."""
        from vidgen.pictures import crop_to_fill, open_upright, upright_size

        p, pixel = self.params, config.frame_width / config.pixel_width
        (width, height), (after_width, after_height) = (self._read(upright_size, picture) for picture in (p.before, p.after))
        shape = width / height
        if abs(after_width / after_height / shape - 1) > SHAPE_TOLERANCE:
            log.warning(
                "scene '%s': after (%d x %d) has another shape than before (%d x %d) and is cut to it around its focus; the two show the same place only if they have one shape and view",
                self.spec.id, after_width, after_height, width, height,
            )
        shown_width = min(body.width, body.height * shape)
        columns, rows = (max(int(length / pixel + 1e-6), 1) for length in (shown_width, shown_width / shape))

        def pixels(picture: ComparedPicture, focus: tuple[float, float] = (0.5, 0.5)) -> np.ndarray:
            filled = crop_to_fill(self._read(open_upright, picture).convert("RGBA"), columns, rows, focus)
            return np.array(PILImage.alpha_composite(PILImage.new("RGBA", filled.size, self.theme.background), filled).convert("RGB"))

        return _DividedPicture(
            pixels(p.before), pixels(p.after, p.after.focus), [*body.center[:2], 0], p.direction == "vertical", self.theme.color("text"), self.theme.background
        )

    def _read(self, reader: Callable[..., Any], picture: ComparedPicture) -> Any:
        """``reader(path)``; a file cut short, which only decoding finds, is a :class:`VidgenError`."""
        try:
            return reader(self.project.asset(picture.path))
        except (OSError, SyntaxError) as exc:
            raise VidgenError(f"scene '{self.spec.id}': cannot read the picture {picture.path}: {exc}") from None

    def _labels(self) -> dict[str, VGroup]:
        """``VGroup(plate, text)`` in the outer corner of each labelled side, both texts in one size."""
        p, image = self.params, self.divided.image
        texts = {side: getattr(p, side).label for side in NAMED_STEPS if getattr(p, side).label}
        width, height = image.width * LABEL_SHARE - LABEL_INSET - 2 * PLATE_PAD_X, image.height * LABEL_SHARE - LABEL_INSET - 2 * PLATE_PAD_Y
        width, height = max(width, 0.1), max(height, 0.1)
        size = float(self.theme.size(p.size)) * (self.portrait_growth if self.is_portrait else 1.0)
        floor = min(size, readable_size())

        def fits() -> bool:
            measured = [measure_text(text, width * 0.97, size=size) for text in texts.values()]
            return all(m.fits and len(m.lines) <= 2 and m.height <= height for m in measured)

        while not fits() and size > floor:
            size = max(size * 0.93, floor)
        if not fits():
            log.warning("scene '%s': the labels do not fit on two lines of the picture's corners at the readable size; shorten them", self.spec.id)
        labels, cap = {}, self.text("H", size=size).height
        for side, words in texts.items():
            text = fit_text(words, width, height, size=size, color=p.color, align="left")
            # by baselines, so that both plates are equally high whatever letters they hold
            top = max(text_baseline(text[0]) + cap + PLATE_PAD_Y, text.get_top()[1] + PLATE_PAD_Y / 2)
            bottom = min(text_baseline(text[-1]) - PLATE_PAD_Y, text.get_bottom()[1] - PLATE_PAD_Y / 2)
            plate = RoundedRectangle(width=text.width + 2 * PLATE_PAD_X, height=top - bottom, corner_radius=0.1, stroke_width=0)
            plate.set_fill(self.theme.background, opacity=PLATE_OPACITY).move_to([text.get_x(), (top + bottom) / 2, 0])
            corner = UL if side == "before" else DL if p.direction == "vertical" else UR
            label = VGroup(plate, text)
            label.shift(image.get_corner(corner) - corner * LABEL_INSET - label.get_corner(corner))
            labels[side] = label.set_z_index(1)   # above the picture also when an action shows it first
        return labels

    # ----- animation -----------------------------------------------------------------------------

    def _threshold(self, side: str) -> float:
        """The share at which ``side`` is just as wide (or high) as its label needs."""
        plate = self.labels[side].mobject[0]
        extent = plate.height if self.params.direction == "vertical" else plate.width
        needed = (LABEL_INSET + extent + LINE_WIDTH / 2 + EDGE_WIDTH) / self.divided.length
        return needed if side == "before" else 1 - needed

    def _has_room(self, side: str, share: float) -> bool:
        """Whether ``side`` is wide (or high) enough for its label at ``share``."""
        return share >= self._threshold(side) if side == "before" else share <= self._threshold(side)

    def _sweep(self, share: float) -> list[Animation]:
        """Move the divider to ``share``: a label fades out before the divider reaches it, and in
        after the divider has passed its place."""
        start = self.divided.share
        anims: list[Animation] = [_Sweep(self.divided, share)] if share != start else []
        for side, label in self.labels.items():
            room = self._has_room(side, share)
            if room == self.is_shown(label):
                continue
            passed = _time_at((self._threshold(side) - start) / (share - start)) if share != start else 0.0
            if room:
                begin = min(passed, 1 - FADE_SHARE)
                anims.append(Fade(label.mobject, rate_func=squish_rate_func(smooth, begin, begin + FADE_SHARE)))
            else:
                end = max(passed, FADE_SHARE / 2)
                anims.append(fade_out(label.mobject, rate_func=squish_rate_func(smooth, max(end - FADE_SHARE, 0.0), end)))
        return anims


def _time_at(progress: float) -> float:
    """The part of a smooth move's time after which it has come ``progress`` (0-1) of its way."""
    times = [k / 100 for k in range(101)]
    return float(np.interp(progress, [smooth(t) for t in times], times))
