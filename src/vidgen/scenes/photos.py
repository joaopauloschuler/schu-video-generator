"""``photos``: two to six labelled pictures, side by side or one after another."""

import logging
import math
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple

from vidgen.api import *
from vidgen.layout import text_baseline

from .actions import dim_to
from .icon_grid import labelled_index
from .image import check_pixel_picture
from .pixel_pictures import rounded_picture, shift_to_whole_pixels

log = logging.getLogger("vidgen.scenes")

#: Corner radius of the pictures (units).
CORNER_RADIUS = 0.15
#: Space (units) between columns, between rows, and between a picture and its label.
COLUMN_GAP, ROW_GAP, LABEL_GAP = 0.35, 0.45, 0.2
#: The labels' height at most, as a share of their cell's.
LABEL_SHARE = 0.35
#: Narrowest and widest shape (width / height) a ``cover`` picture is cut to.
COVER_SHAPES = (3 / 4, 16 / 9)
#: Seconds a slideshow takes at most to change to the next picture.
SLIDE_SECONDS = 0.4


class PhotoItem(SceneParams):
    """One picture: ``{path, label?, fit?, focus?}``."""

    path: str = Field(min_length=1)
    """Picture file relative to the project (assets/porto.jpg): a .png, .jpg, .webp..., not an .svg."""
    label: TranslatableStr = ""
    """Short text under the picture."""
    fit: Literal["cover", "contain"] = "cover"
    """cover: fills its place, what does not fit is cut; contain: the whole picture."""
    focus: tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]] = (0.5, 0.5)
    """[x, y] in 0-1 (0,0 = top left): the point kept nearest the middle when cover cuts the picture."""

    @field_validator("label")
    @classmethod
    def _blank_is_no_label(cls, label: str) -> str:
        return label if label.strip() else ""

    def size_in(self, width: float, height: float, aspect: float) -> tuple[float, float]:
        """The largest size at which the picture (of ``aspect``, width / height) is drawn in ``width`` x ``height``."""
        low, high = COVER_SHAPES if self.fit == "cover" else (aspect, aspect)
        shape = min(max(width / height, low), high)
        return min(width, height * shape), min(height, width / shape)


class _Plan(NamedTuple):
    """One candidate arrangement (see :meth:`Photos._plan`), with estimated label heights."""

    rows: int
    cols: int
    cell_w: float
    cell_h: float
    label_size: float
    readable: bool
    area: float


@scene("photos")
class Photos(NarratedScene):
    """Two to six pictures with a label under each: ``layout: grid`` shows them together, one more
    per step; ``slideshow`` shows them one after another in the same place. The heading comes with
    the first; with more pictures than beats they are spread evenly. A ``highlight`` (grid) adds a
    last step that dims the other pictures.

    Action targets: ``heading``, ``item<N>`` (1-based) and ``item:<label>`` (picture and label).
    """

    outro = 0.5
    target_patterns = ("heading", "item<N>", "item:<label>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), then ``item<N>`` and, with a label, ``item:<label>`` per picture."""
        return (["heading"] if params.heading else []) + [name for names in params.item_names() for name in names]

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per picture, then the highlight."""
        steps = [RevealStep(f"item{i}") for i in range(1, len(params.items) + 1)]
        chosen = params.highlighted()
        return steps if chosen is None else [*steps, RevealStep(f"item{chosen + 1}", closing=True)]

    class Params(SceneParams):
        items: list[PhotoItem] = Field(min_length=2, max_length=6)
        """The pictures (2-6), {path, label?, fit?, focus?}, one per step."""
        layout: Literal["grid", "slideshow"] = "grid"
        """grid: together, each stays; slideshow: one at a time, large, each fading into the next."""
        heading: TranslatableStr = ""
        """Optional heading, shown with the first picture."""
        highlight: int | TextRef | None = None
        """Picture (0-based index or label) the others are dimmed for in a last step; grid only."""
        color: ThemeColor = "text"
        """Label color."""
        heading_color: ThemeColor = "text"
        """Heading color."""
        size: ThemeSize = "body"
        """Label text size (all labels are reduced together when space is short)."""
        heading_size: ThemeSize = "heading"
        """Heading text size."""

        @model_validator(mode="after")
        def _highlight_in_a_grid(self) -> SceneParams:
            if self.highlighted() is not None and self.layout == "slideshow":
                raise ValueError("highlight: works in layout: grid only; a slideshow shows one picture at a time")
            return self

        def highlighted(self) -> int | None:
            """Index of the ``highlight`` picture."""
            return None if self.highlight is None else labelled_index(self.highlight, [item.label for item in self.items], "highlight")

        def item_names(self) -> list[list[str]]:
            """The target names of each picture."""
            return [[f"item{i}"] + ([f"item:{item.label}"] if item.label else []) for i, item in enumerate(self.items, start=1)]

    #: Opacity of the other pictures when one is highlighted (as ``icon_grid``'s).
    dimmed_opacity = 0.55
    #: In a vertical frame the labels grow by this factor (as ``icon_grid``'s).
    portrait_growth = 1.3

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        """Every picture must be a file with pixels."""
        problems = super().validate_project(params, project)
        for i, item in enumerate(params.items):
            problems += check_pixel_picture(project, item.path, f"items[{i}].path", "this scene")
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
        cells = self._layout(body)
        slides = p.layout == "slideshow"
        items: list[Target] = []
        for i, (names, cell) in enumerate(zip(p.item_names(), cells)):
            items.append(self.target(names, cell, entrance=lambda i=i: self._change_slide(items, i) if slides else [FadeIn(cells[i])]))

        def show(i: int) -> list[Animation]:
            if slides and any(self.is_shown(t) for t in items[i + 1:]):   # an action showed a later one: not back
                return []
            return [a for t in ([*first, items[i]] if i == 0 else [items[i]]) for a in self.entrance(t)]

        steps: list[Callable[[], list[Animation]]] = [lambda i=i: show(i) for i in range(len(items))]
        chosen = p.highlighted()
        if chosen is not None:
            others = [t for i, t in enumerate(items) if i != chosen]
            steps.append(lambda: [dim_to(t, part, self.dimmed_opacity) for t in others for part in self.on_screen_parts(t)])
        self.reveal(steps, cap=SLIDE_SECONDS if slides else 1.0, closing=0 if chosen is None else 1)
        self.finish()

    def entrance_time(self, target: Target) -> float | None:
        """A ``reveal`` action changes the slide as fast as the scene does."""
        return SLIDE_SECONDS if self.params.layout == "slideshow" else None

    # ----- layout --------------------------------------------------------------------------------

    def _layout(self, body: Region) -> list[Group]:
        """``Group(picture, label?)`` per item, placed in ``body``: a grid of the shape that shows the
        pictures largest (its last row centred), or all in the same place (slideshow)."""
        p = self.params
        paths = [self.project.asset(item.path) for item in p.items]
        aspects = [self._read(_aspect, path) for path in paths]
        n = len(p.items)
        grid = p.layout == "grid"
        shapes = [(math.ceil(n / cols), cols) for cols in range(1, n + 1)] if grid else [(1, 1)]
        plan = self._best([self._plan(body, rows, cols, aspects) for rows, cols in shapes])
        if not plan.readable:
            log.warning("scene '%s': the labels do not fit under the pictures at the readable size; shorten them or show fewer pictures", self.spec.id)
        labels = [fit_text(item.label, plan.cell_w, size=plan.label_size, color=p.color) if item.label else None for item in p.items]
        shown = [label for label in labels if label is not None]
        cap = self.text("H", size=plan.label_size).height
        label_h = LABEL_GAP + cap + max(text_baseline(label[0]) - label.get_bottom()[1] for label in shown) if shown else 0.0
        sizes = [item.size_in(plan.cell_w, plan.cell_h - label_h, aspect) for item, aspect in zip(p.items, aspects)]
        picture_h = max(height for _, height in sizes)
        # narrow pictures move together, as far as the labels leave them
        pitch = min(plan.cell_w, max([width for width, _ in sizes] + [label.width for label in shown])) + COLUMN_GAP
        row_pitch = picture_h + label_h + ROW_GAP
        top = body.center[1] + (plan.rows * row_pitch - ROW_GAP) / 2
        cells = []
        for i, (item, path, (width, height), label) in enumerate(zip(p.items, paths, sizes, labels)):
            row, col = divmod(i, plan.cols) if grid else (0, 0)
            in_row = min(plan.cols, n - row * plan.cols)
            # a row's pictures stand on one line above their labels; without labels, and in a slideshow, their centres line up
            x = body.center[0] + (col - (in_row - 1) / 2) * pitch
            bottom = top - row * row_pitch - picture_h + (0.0 if grid and shown else (picture_h - height) / 2)
            picture = self._read(rounded_picture, path, width, height, CORNER_RADIUS, item.focus).move_to([x, bottom + height / 2, 0])
            shift_to_whole_pixels(picture)
            cell = Group(picture)
            if label is not None:   # by baselines, so that the labels of a row line up whatever letters they have
                cell.add(label.shift([x - label.get_x(), bottom - LABEL_GAP - cap - text_baseline(label[0]), 0]))
            cells.append(cell)
        return cells

    def _plan(self, body: Region, rows: int, cols: int, aspects: list[float]) -> _Plan:
        """The cells of a ``rows`` x ``cols`` grid in ``body``, the label size, whether that is readable
        (or as asked), and the area the pictures cover."""
        p = self.params
        cell_w = max(body.width - (cols - 1) * COLUMN_GAP, 0.1) / cols
        cell_h = max(body.height - (rows - 1) * ROW_GAP, 0.1) / rows
        size, label_h = self._label_size(cell_w, cell_h * LABEL_SHARE)
        sizes = [item.size_in(cell_w, cell_h - label_h, aspect) for item, aspect in zip(p.items, aspects)]
        readable = size >= min(float(self.theme.size(p.size)), readable_size()) * 0.999
        return _Plan(rows, cols, cell_w, cell_h, size, readable, sum(w * h for w, h in sizes))

    @staticmethod
    def _best(plans: list[_Plan]) -> _Plan:
        """The plan with the largest pictures among those with readable labels; of nearly equal ones
        (within a tenth) the one with the fewest columns, which leaves the labels the most room."""
        plans = [plan for plan in plans if plan.readable] or plans
        largest = max(plan.area for plan in plans)
        return min((plan for plan in plans if plan.area >= 0.9 * largest), key=lambda plan: plan.cols)

    def _label_size(self, width: float, room: float) -> tuple[float, float]:
        """The one font size at which every label wraps to ``width`` and takes at most ``room`` with
        the gap above it, and the height the tallest then takes."""
        p = self.params
        size = float(self.theme.size(p.size)) * (self.portrait_growth if self.is_portrait else 1.0)
        floor = readable_size()
        texts = [item.label for item in p.items if item.label]
        while texts:
            measured = [measure_text(text, width * 0.97, size=size) for text in texts]
            tallest = LABEL_GAP + max(m.height for m in measured)
            if (tallest <= room and all(m.fits for m in measured)) or size < 2:
                return size, min(tallest, room)
            size = max(size * 0.93, floor) if size > floor else size * 0.93
        return size, 0.0

    def _read(self, reader: Callable[..., Any], path: Path, *args: Any) -> Any:
        """``reader(path, *args)``; a file cut short, which only decoding finds, is a :class:`VidgenError`."""
        try:
            return reader(path, *args)
        except OSError as exc:
            raise VidgenError(f"scene '{self.spec.id}': cannot read the picture {path.name}: {exc}") from None

    # ----- animation -----------------------------------------------------------------------------

    def _change_slide(self, items: list[Target], i: int) -> list[Animation]:
        """Picture ``i`` fades in over the one on screen, which stays until it is hidden (or fades
        too, where it would show beside or through the new one); its label gives way first."""
        picture, *label = items[i].mobject
        before = [t.mobject for k, t in enumerate(items) if k != i and self.is_shown(t)]
        self.add(items[i].mobject)   # whole: an animation of a part alone would dissolve it
        early, late = squish_rate_func(smooth, 0, 0.5), squish_rate_func(smooth, 0.5, 1)
        anims: list[Animation] = [FadeIn(picture), *(FadeIn(text, rate_func=late if before else smooth) for text in label)]
        for old_picture, *old_label in before:
            stays = _hides(picture, old_picture)
            anims.append(FadeOut(old_picture, rate_func=(lambda t: 0.0) if stays else smooth))
            anims += [FadeOut(text, rate_func=early) for text in old_label]
        return anims


def _aspect(path: Path) -> float:
    """Width / height of the picture as it is shown."""
    from vidgen.pictures import upright_size

    width, height = upright_size(path)
    return width / height


def _hides(picture: ImageMobject, other: ImageMobject) -> bool:
    """Whether ``picture``, centred on ``other``, is as large and has no transparent part inside."""
    if picture.width < other.width - 1e-3 or picture.height < other.height - 1e-3:
        return False
    alpha = picture.pixel_array[..., 3]
    corner = math.ceil(CORNER_RADIUS * config.pixel_width / config.frame_width)
    return all(int(part.min(initial=255)) == 255 for part in (alpha[corner:-corner], alpha[:, corner:-corner]))
