"""Built-in per-beat actions: ``reveal``, ``dim``, ``highlight``, ``zoom``, ``pan``, ``follow``
and ``transform``.

Written against ``vidgen.api`` only, like project actions. ``dim`` and ``highlight`` change only
opacity resp. colour, so they combine and undo (``until:``) independently; both also work on
images (their pixels). ``zoom`` moves the scene's camera and brings it back by the end of the
beat; ``pan`` moves it sideways to a character or a place and ``follow`` keeps it on a character
(both stay inside :meth:`NarratedScene.camera_bounds` and end a ``shot``); ``transform`` morphs targets into another target that is not on screen yet.
"""

import logging
from collections.abc import Callable, Sequence
from typing import Annotated, Any, Literal

import numpy as np

from vidgen.api import *

from .callout_action import area_problem, picture_pixels, shown_picture

log = logging.getLogger("vidgen.actions")

Paint = Callable[[Any, np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]
PaintImage = Callable[[Any, np.ndarray], np.ndarray]


def _is_image(m: Mobject) -> bool:
    return isinstance(m, ImageMobject)


class Repaint(Animation):
    """Animate the fill/stroke RGBA of every vectorized mobject in ``mobject``'s family to
    ``paint(member, fill, stroke) -> (fill, stroke)``, and the pixels of every image to
    ``paint_image(member, rgba) -> rgba`` (float arrays, 0-255), computed from the arrays when it
    begins. Points are untouched, so it combines with anything that moves the mobject later."""

    def __init__(self, mobject: Mobject, paint: Paint, paint_image: PaintImage | None = None, **kwargs: Any) -> None:
        super().__init__(mobject, **kwargs)
        self.paint = paint
        self.paint_image = paint_image
        self._members: list[VMobject] = []
        self._start: list[tuple[np.ndarray, np.ndarray]] = []
        self._end: list[tuple[np.ndarray, np.ndarray]] = []
        self._images: list[tuple[Mobject, np.ndarray, np.ndarray]] = []

    def create_starting_mobject(self) -> Mobject:
        """No copy (the base class copies the mobject; colours are read in :meth:`begin`)."""
        return Mobject()

    def begin(self) -> None:
        """Read the start colours and compute the end colours."""
        family = self.mobject.get_family()
        self._members = [m for m in family if isinstance(m, VMobject)]
        self._start = [(m.fill_rgbas.copy(), m.stroke_rgbas.copy()) for m in self._members]
        self._end = [self.paint(m, f.copy(), s.copy()) for m, (f, s) in zip(self._members, self._start)]
        if self.paint_image is not None:
            for m in family:
                if _is_image(m):
                    start = m.pixel_array.astype(float)
                    self._images.append((m, start, self.paint_image(m, start.copy())))
        super().begin()

    def interpolate_mobject(self, alpha: float) -> None:
        """Blend every member's colours."""
        a = self.rate_func(alpha)
        for m, (f0, s0), (f1, s1) in zip(self._members, self._start, self._end):
            m.fill_rgbas = f0 + (f1 - f0) * a
            m.stroke_rgbas = s0 + (s1 - s0) * a
        for m, p0, p1 in self._images:
            m.pixel_array = np.clip(np.rint(p0 + (p1 - p0) * a), 0, 255).astype(np.uint8)


def _fit(saved: np.ndarray, current: np.ndarray) -> np.ndarray:
    """``saved`` with the shape of ``current`` (a member rebuilt meanwhile: repeat its first row)."""
    return saved if saved.shape == current.shape else np.resize(saved[:1], current.shape)


def _scale_alpha(alpha: np.ndarray, limit: float, raise_to: bool = False) -> None:
    """Scale ``alpha`` (in place) so its largest value is at most ``limit`` (``raise_to``: exactly
    ``limit``, also upwards). Ratios between the values (gradients, transparent pixels) stay."""
    top = float(alpha.max()) if alpha.size else 0.0
    if top > 1e-9 and (top > limit or raise_to):
        alpha *= limit / top


class _Memory:
    """The colours of every member of some parts (vector RGBA arrays, image pixels), to restore
    part of them later."""

    def __init__(self, parts: list[Mobject]) -> None:
        self.parts = parts
        family = [m for p in parts for m in p.get_family()]
        self.saved = {id(m): (m.fill_rgbas.copy(), m.stroke_rgbas.copy()) for m in family if isinstance(m, VMobject)}
        self.pixels = {id(m): m.pixel_array.astype(float) for m in family if _is_image(m)}

    def restore(
        self, rgb: bool | set[int], alpha: Literal["saved", "lower", "keep"], cap: Callable[[Mobject], tuple[float, float] | None] | None = None
    ) -> list[Animation]:
        """Animations putting back the saved colours (``rgb``: all, or the members with these
        ids) and opacity: ``saved`` as it was, ``lower`` the lower of saved and current (undo a
        raise, keep later dimming), ``keep`` as it is now. ``cap(member)`` may give a highest
        ``(fill, stroke)`` opacity to keep (a scene's own dimming since)."""

        def mix(m: Mobject, old: np.ndarray, new: np.ndarray, which: int) -> np.ndarray:
            old = _fit(old, new)
            if rgb is True or (rgb and id(m) in rgb):
                new[..., :3] = old[..., :3]
            if alpha == "saved":
                new[..., 3] = old[..., 3]
            elif alpha == "lower":
                new[..., 3] = np.minimum(new[..., 3], old[..., 3])
            limit = cap(m) if cap is not None else None
            if limit is not None:
                new[..., 3] = np.minimum(new[..., 3], limit[which] * (255 if new.ndim == 3 else 1))
            return new

        def paint(m: VMobject, fill: np.ndarray, stroke: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            if id(m) in self.saved:
                old_fill, old_stroke = self.saved[id(m)]
                return mix(m, old_fill, fill, 0), mix(m, old_stroke, stroke, 1)
            return fill, stroke

        def paint_image(m: Mobject, pixels: np.ndarray) -> np.ndarray:
            return mix(m, self.pixels[id(m)], pixels, 0) if id(m) in self.pixels else pixels

        return [Repaint(part, paint, paint_image) for part in self.parts]

    def include(self, change: Repaint, channels: slice) -> None:
        """Put ``change`` into the saved look: these ``channels`` (of RGBA) of its vectorized members."""
        for m in change.mobject.get_family():
            if id(m) in self.saved:
                saved = self.saved[id(m)]
                for old, new in zip(saved, change.paint(m, *(rgbas.copy() for rgbas in saved))):
                    old[:, channels] = new[:, channels]


COLORS, OPACITY = slice(0, 3), slice(3, 4)


def keep_when_undone(scene: NarratedScene, change: Repaint, channels: slice) -> None:
    """Make ``change`` (its :data:`COLORS` or its :data:`OPACITY`) last: a ``dim`` or ``highlight``
    applied before it and undone after it (``until``) would bring back the look from before both."""
    for act in (*scene.action_uses("dim"), *scene.action_uses("highlight")):
        memory = getattr(act, "memory", None)
        if isinstance(memory, _Memory):
            memory.include(change, channels)


def _parts(scene: NarratedScene, targets: list[Target]) -> list[tuple[Target, Mobject]]:
    """Every on-screen part of the targets, with its target."""
    return [(t, part) for t in targets for part in scene.on_screen_parts(t)]


def _where_shown(scene: NarratedScene, repaints: list[Animation]) -> list[Animation]:
    """The ``repaints`` of parts on screen. Parts that left meanwhile (an earlier slide of ``photos``)
    get their colours at once: playing the animation would put them back on screen."""
    shown = []
    for repaint in repaints:
        if scene.on_screen_parts(repaint.mobject):
            shown.append(repaint)
        else:
            repaint.begin()
            repaint.finish()
    return shown


def _targets_box(scene: NarratedScene, targets: list[Target]) -> tuple[float, float, float, float]:
    """``(left, bottom, right, top)`` round the targets: each one's own box where the scene knows
    it (``target_box``: an iso place's object, whose picture spans more than the object), else its on-screen parts' (else its mobject's)."""
    own = getattr(scene, "target_box", None)
    boxes: list[tuple[float, float, float, float]] = []
    for target in targets:
        box = own(target) if own is not None else None
        if box is None:
            parts = [part for _, part in _parts(scene, [target])] or [target.mobject]
            group = Group(*parts)
            box = (float(group.get_left()[0]), float(group.get_bottom()[1]), float(group.get_right()[0]), float(group.get_top()[1]))
        boxes.append(box)
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


@action("reveal")
class Reveal(Action):
    """Bring a target on screen with the scene's own entrance animation, e.g. an item before its
    turn. A target already on screen is left alone, and the scene does not reveal it again."""

    run_time = 0.8
    needs_visible = False

    def run_time_for(self, scene: NarratedScene, targets: list[Target]) -> float | None:
        """The longest :meth:`NarratedScene.entrance_time` of the targets not on screen yet."""
        times = [t for t in (scene.entrance_time(x) for x in targets if not scene.is_shown(x)) if t is not None]
        return max(times) if times else None

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """The entrances of the targets not on screen yet."""
        return [anim for target in targets for anim in scene.entrance(target)]


#: Opacity (of its full opacity) of text on a dimmed filled shape: it is recoloured for the
#: dimmed shape, so it may stay stronger than the shape and still look dimmed.
TEXT_ON_FILL_DIM = 0.7


def _fill_of(shape: Mobject) -> tuple[str, float] | None:
    """The fill colour (hex) and opacity of ``shape``, or ``None`` when it has no fill."""
    if not isinstance(shape, VMobject) or not len(shape.fill_rgbas):
        return None
    opacity = float(np.max(shape.fill_rgbas[:, 3]))
    return (rgb_to_hex(shape.fill_rgbas[0, :3]), opacity) if opacity > 0.05 else None


def _inks(
    target: Target, part: Mobject, look: Callable[[Mobject, str, float], str], found: Sequence[tuple[Mobject, Mobject]] = ()
) -> dict[int, np.ndarray]:
    """For the text of ``target``'s ``on_fill`` pairs (and of the ``found`` ones) inside ``part``:
    the colour that reads on its shape's new look (``look(shape, fill_hex, fill_opacity)`` -> the
    colour the shape will show), by member id."""
    family = {id(m) for m in part.get_family()}
    inks: dict[int, np.ndarray] = {}
    for text, shape in (*found, *target.on_fill):
        fill = _fill_of(shape)
        if fill is None or not any(id(m) in family for m in text.get_family()):
            continue
        rgb = np.array(ManimColor(text_color_on(look(shape, *fill))).to_rgb())
        inks.update({id(m): rgb for m in text.get_family()})
    return inks


def dim_to(target: Target, part: Mobject, factor: float, *, own: bool = True, **kwargs: Any) -> Animation:
    """Fade ``part`` (of ``target``) to at most ``factor`` x the target's full opacity; parts
    already that dim stay as they are (dimming never compounds). Text on a filled shape of the
    target (``Target.on_fill``) is recoloured for the dimmed shape instead and kept at
    :data:`TEXT_ON_FILL_DIM`. Used by the ``dim`` action (``own=False``) and by scenes that dim
    on their own (``bullets`` ``dim_previous``), whose dimming is recorded on the target
    (``Target.scene_dim``) so that undoing a ``dim`` action keeps it."""
    if own:
        target.scene_dim = factor if target.scene_dim is None else min(target.scene_dim, factor)
        parts = target.scene_dimmed_parts
        parts.update({id(m): min(factor, parts.get(id(m), factor)) for m in part.get_family()})
    background = current_theme().background

    def dimmed(shape: Mobject, fill: str, opacity: float) -> str:
        return mix_colors(fill, background, min(opacity, factor * target.rest_opacity(shape)[0]))

    inks = _inks(target, part, dimmed)
    # a solid drawing (iso blocks): its colours towards the background, opaque as it is
    solid = target.recolor(lambda color: mix_colors(color, background, factor)) if target.recolor is not None else {}

    def paint(m: VMobject, fill: np.ndarray, stroke: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if id(m) in solid:
            fill[:, :3], stroke[:, :3] = solid[id(m)]
            return fill, stroke
        full_fill, full_stroke = target.rest_opacity(m)
        limit = factor
        if id(m) in inks:
            fill[:, :3] = inks[id(m)]
            stroke[:, :3] = inks[id(m)]
            limit = max(factor, TEXT_ON_FILL_DIM)
        _scale_alpha(fill[:, 3], full_fill * limit)
        _scale_alpha(stroke[:, 3], full_stroke * limit)
        return fill, stroke

    def paint_image(m: Mobject, pixels: np.ndarray) -> np.ndarray:
        _scale_alpha(pixels[..., 3], 255 * target.rest_opacity(m)[0] * factor)
        return pixels

    return Repaint(part, paint, paint_image, **kwargs)


@action("dim")
class Dim(Action):
    """Fade targets to ``opacity`` of their full opacity, e.g. finished points (a target that is
    already dimmer, e.g. by bullets' dim_previous, stays as it is); ``until: <beat>`` brings them
    back. Images fade too."""

    class Options(ActionOptions):
        opacity: float = Field(default=0.45, ge=0, le=1)
        """Opacity relative to the target's full opacity (0.45 keeps dimmed text readable for lint)."""

    reversible = True
    skips_gone_targets = True

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Lower the alpha of every part on screen to at most ``opacity`` x its full alpha (text
        on a filled shape is recoloured for the dimmed shape instead)."""
        pairs = _parts(scene, targets)
        self.memory = _Memory([part for _, part in pairs])
        self.inked = {id(m) for t in targets for text, _ in t.on_fill for m in text.get_family()}
        self.inked |= {key for t in targets if t.recolor is not None for key in t.recolor(lambda color: color)}   # solid: recoloured
        return [dim_to(target, part, self.options.opacity, own=False) for target, part in pairs]

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Restore the opacities from before (and the colours of recoloured text; other colours
        keep what happened since). Dimming the scene did meanwhile (``bullets``
        ``dim_previous``, a highlight step) stays, also where it dimmed them as parts of another
        target (a table's column, for a row)."""
        owners = {id(m): t for t in targets for m in t.mobject.get_family()}
        dimmed = [t for t in scene.targets if t.scene_dimmed_parts]

        def cap(m: Mobject) -> tuple[float, float] | None:
            t = owners.get(id(m))
            factors = [other.scene_dimmed_parts[id(m)] for other in dimmed if id(m) in other.scene_dimmed_parts]
            factors += [t.scene_dim] if t is not None and t.scene_dim is not None else []
            if t is None or not factors:
                return None
            fill, stroke = t.rest_opacity(m)
            return fill * min(factors), stroke * min(factors)

        return _where_shown(scene, self.memory.restore(rgb=self.inked, alpha="saved", cap=cap))


_TEXT_KINDS = (Text, MarkupText, Paragraph, SingleStringMathTex)
_INK_KINDS = (*_TEXT_KINDS, DecimalNumber, Icon)
#: Fill opacity from which a shape under text counts as its plate (a fainter one only tints).
PLATE_OPACITY = 0.5
#: Contrast from which text in the highlight colour reads on a plate (WCAG AA, as ``vidgen lint``).
PLATE_RATIO = 4.5


def _around(point: np.ndarray, shape: VMobject) -> bool:
    """Whether ``point`` is inside ``shape``'s outline (even-odd rule on the chords of its curves
    and on the chords closing its paths)."""
    n = shape.n_points_per_curve
    starts, ends = shape.points[::n, :2], shape.points[n - 1 :: n, :2]
    starts = starts[: len(ends)]
    breaks = np.flatnonzero(np.any(starts[1:] != ends[:-1], axis=1))   # curves after which a new path starts
    x0, y0 = np.concatenate([starts, ends[np.append(breaks, -1)]]).T
    x1, y1 = np.concatenate([ends, starts[np.append(0, breaks + 1)]]).T
    x, y = point[:2]
    rises = np.where(y1 == y0, 1.0, y1 - y0)   # a level edge never crosses
    crossed = ((y0 > y) != (y1 > y)) & (x < x0 + (y - y0) * (x1 - x0) / rises)
    return bool(np.count_nonzero(crossed) % 2)


def _plates(target: Target) -> list[tuple[Mobject | None, VMobject]]:
    """``(ink, plate)`` pairs of ``target`` its ``on_fill`` does not list: each text, number or
    icon with the smallest opaque shape its centre lies in; a ``Code``'s text with its window,
    which counts as a plate without text too (``None``: ``terminal`` draws the text apart)."""
    declared = {id(m) for text, _ in target.on_fill for m in text.get_family()}
    solid = target.recolor(lambda color: color) if target.recolor is not None else {}
    inks: list[tuple[Mobject, VMobject | None]] = []
    shapes: list[VMobject] = []
    windows: list[VMobject] = []

    def opaque(m: Mobject | None) -> bool:
        return isinstance(m, VMobject) and m.get_num_curves() > 0 and id(m) not in solid and target.rest_opacity(m)[0] >= PLATE_OPACITY

    def visit(m: Mobject, window: VMobject | None) -> None:
        if isinstance(m, _INK_KINDS):
            if id(m) not in declared:
                inks.append((m, window))
            return
        if isinstance(m, Code):
            window = next((sub for sub in m.submobjects if sub is m.background and opaque(sub)), None)
            windows.extend([window] if window is not None else [])
        if opaque(m):
            shapes.append(m)
        for sub in m.submobjects:
            visit(sub, window)

    visit(target.mobject, None)
    if not shapes:
        return []
    low = np.array([m.points[:, :2].min(axis=0) for m in shapes])
    high = np.array([m.points[:, :2].max(axis=0) for m in shapes])
    by_size = np.argsort(np.prod(high - low, axis=1), kind="stable")
    pairs: list[tuple[Mobject | None, VMobject]] = []
    for ink, window in inks:
        if window is None:
            center = ink.get_center()
            boxed = np.all((low <= center[:2]) & (center[:2] <= high), axis=1)
            window = next((shapes[i] for i in by_size if boxed[i] and _around(center, shapes[i])), None)
        if window is not None:
            pairs.append((ink, window))
    used = {id(plate) for _, plate in pairs}
    return pairs + [(None, window) for window in windows if id(window) not in used]


HighlightStyle = Literal["color", "box", "underline", "fill", "flash"]


@action("highlight")
class Highlight(Action):
    """Make targets stand out in ``color``: recolour them (``style: color``, default; a dimmed
    target is brought back to full opacity while highlighted; an image is tinted; the plate under
    a text keeps its fill where the text reads on it in ``color``), draw a
    rounded ``box`` around or a line ``underline`` under them, lay a translucent ``fill`` of the
    colour behind them, or ``flash`` the colour once (there and back, leaving no trace). Styles
    combine as a list; ``until: <beat>`` undoes ``color``/``box``/``underline``/``fill``."""

    class Options(ActionOptions):
        color: ThemeColor = "highlight"
        """Highlight colour (theme token or hex)."""
        style: HighlightStyle | list[HighlightStyle] = Field(default="color", min_length=1)
        """color, box, underline, fill or flash, or a list of them."""

        @field_validator("style")
        @classmethod
        def _combinable(cls, value: Any) -> Any:
            if isinstance(value, list) and "flash" in value and "color" in value:
                raise ValueError("flash and color both change the colour; combine either with box or underline")
            return value

    reversible = True
    skips_gone_targets = True
    #: Gap between a target and its box / underline (Manim units) and their stroke width.
    box_buff = 0.12
    underline_buff = 0.08
    stroke_width = 4.0
    #: How far an image's pixels are tinted towards the colour (0-1).
    image_tint = 0.3
    #: Opacity of the ``fill`` plate (below lint's 0.3 for shapes that hide text).
    fill_opacity = 0.22

    def _styles(self) -> list[str]:
        return [self.options.style] if isinstance(self.options.style, str) else list(dict.fromkeys(self.options.style))

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Recolour / draw the decorations / flash, per the chosen styles."""
        styles = self._styles()
        color = scene.theme.color(self.options.color)
        pairs = _parts(scene, targets)
        self.memory = _Memory([part for _, part in pairs])
        self.inked: set[int] = set()
        self.decorations: list[Mobject] = []
        anims: list[Animation] = []
        if "color" in styles or "flash" in styles:
            rate = there_and_back if "flash" in styles else smooth
            undim = "color" in styles
            plates = {id(target): self._split_plates(scene, target, color, undim) for target in targets}
            # text on a filled shape takes the colour that reads on the recoloured shape
            for target, part in pairs:
                kept, painted = plates[id(target)]

                def look(shape: Mobject, _fill: str, opacity: float) -> str:
                    return mix_colors(color, scene.theme.background, target.rest_opacity(shape)[0] if undim else opacity)

                repaint = self._repaint(target, part, color, undim=undim, rate=rate, inks=_inks(target, part, look, painted), kept=kept)
                anims.append(repaint)
                if "color" in styles and self.config.until is None:
                    keep_when_undone(scene, repaint, COLORS)
        elif "fill" in styles:
            # the plate tints the shapes under text: recolour that text for the tinted shape
            for target, part in pairs:
                inks = _inks(target, part, lambda shape, fill, opacity: mix_colors(color, fill, self.fill_opacity))
                if inks:
                    self.inked |= set(inks)
                    anims.append(Repaint(part, _ink_paint(inks)))
        for target in targets:
            around = target.outline if target.outline is not None else target.mobject
            if "box" in styles:
                box = SurroundingRectangle(around, color=color, buff=self.box_buff, corner_radius=0.1, stroke_width=self.stroke_width)
                self.decorations.append(_follow(scene, box, around))
                anims.append(Create(box))
            if "underline" in styles:
                line = Underline(target.mobject, color=color, buff=self.underline_buff, stroke_width=self.stroke_width)
                self.decorations.append(_follow(scene, line, target.mobject))
                anims.append(Create(line))
            if "fill" in styles:
                anims.append(self._plate(scene, target, [part for t, part in pairs if t is target], color))
        return anims

    def _split_plates(self, scene: NarratedScene, target: Target, color: str, undim: bool) -> tuple[set[int], list[tuple[Mobject, Mobject]]]:
        """The ids of ``target``'s plates that keep their fill, since text in ``color`` reads on
        them, and the ``(ink, plate)`` pairs of the others, painted like ``on_fill`` ones (not where
        most of the text lies beside a small shape)."""
        declared = {id(shape) for _, shape in target.on_fill}
        kept: set[int] = set()
        painted: list[tuple[Mobject, Mobject]] = []
        for ink, plate in _plates(target):
            fill = _fill_of(plate)
            if fill is None:
                continue
            shown = mix_colors(fill[0], scene.theme.background, target.rest_opacity(plate)[0] if undim else fill[1])
            if id(plate) not in declared and (ink is None or plate_contrast(color, shown) >= PLATE_RATIO):
                kept.add(id(plate))
            elif ink is not None and plate.width >= ink.width / 2 and plate.height >= ink.height / 2:   # not a dot under a label
                painted.append((ink, plate))
        return kept, painted

    def _plate(self, scene: NarratedScene, target: Target, parts: list[Mobject], color: str) -> Animation:
        """A translucent rounded plate around the target's outline, drawn just below its parts
        (fading in), so a backdrop such as a table stripe stays below it."""
        around = target.outline if target.outline is not None else target.mobject
        plate = SurroundingRectangle(around, buff=self.box_buff, corner_radius=0.1, stroke_width=0)
        plate.set_fill(color, opacity=0)
        plate.set_z_index(min((p.z_index for p in parts), default=0))
        tops = [next((i for i, m in enumerate(scene.mobjects) if part in m.get_family()), len(scene.mobjects)) for part in parts]
        whole = bool(parts) and all(scene.mobjects[i] is part for i, part in zip(tops, parts) if i < len(scene.mobjects))
        # below the parts when they were added on their own; over the group holding them otherwise
        # (its backdrop would hide the plate; the plate is faint, so text under it stays readable)
        scene.mobjects.insert(min(tops, default=len(scene.mobjects)) if whole else max(tops, default=len(scene.mobjects) - 1) + 1, plate)
        self.decorations.append(plate)
        grown = plate.copy().set_fill(color, opacity=self.fill_opacity)
        _follow(scene, plate, around, fill=self.fill_opacity)
        return Transform(plate, grown)

    def _repaint(
        self, target: Target, part: Mobject, color: str, undim: bool, rate: Callable[[float], float], inks: dict[int, np.ndarray], kept: set[int]
    ) -> Repaint:
        rgb = np.array(ManimColor(color).to_rgb())
        tint = self.image_tint
        solid = target.recolor(lambda _old: color) if target.recolor is not None else {}   # iso blocks keep their shading

        def paint(m: VMobject, fill: np.ndarray, stroke: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            if id(m) in solid:
                fill[:, :3], stroke[:, :3] = solid[id(m)]
            else:
                ink = inks.get(id(m), rgb)
                if id(m) not in kept:
                    fill[:, :3] = ink
                stroke[:, :3] = ink
            if undim:
                full_fill, full_stroke = target.rest_opacity(m)
                _scale_alpha(fill[:, 3], full_fill, raise_to=True)
                _scale_alpha(stroke[:, 3], 1.0 if id(m) in kept else full_stroke, raise_to=True)   # a kept plate shows it by its outline
            return fill, stroke

        def paint_image(m: Mobject, pixels: np.ndarray) -> np.ndarray:
            pixels[..., :3] = pixels[..., :3] * (1 - tint) + rgb * 255 * tint
            if undim:
                _scale_alpha(pixels[..., 3], 255 * target.rest_opacity(m)[0], raise_to=True)
            return pixels

        return Repaint(part, paint, paint_image, rate_func=rate)

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Restore the colours and the opacity a ``color`` highlight raised (dimming applied
        since stays), and remove the decorations."""
        styles = self._styles()
        anims = self.memory.restore(rgb=True, alpha="lower") if "color" in styles else []
        if self.inked and "color" not in styles:
            anims += self.memory.restore(rgb=self.inked, alpha="keep")
        for d in self.decorations:
            d.clear_updaters()
        return _where_shown(scene, anims) + [FadeOut(d) for d in self.decorations if d in scene.mobjects]


def _ink_paint(inks: dict[int, np.ndarray]) -> Paint:
    """A ``Repaint`` function giving the members in ``inks`` their colour (opacity unchanged)."""

    def paint(m: VMobject, fill: np.ndarray, stroke: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if id(m) in inks:
            fill[:, :3] = inks[id(m)]
            stroke[:, :3] = inks[id(m)]
        return fill, stroke

    return paint


def _alpha(m: Mobject) -> float:
    """Largest fill / stroke opacity in ``m``'s family, an image's by a sample of its pixels (0 when
    nothing shows)."""
    best = 0.0
    for member in m.get_family():
        if _is_image(member):
            best = max(best, float(member.pixel_array[::8, ::8, 3].max(initial=0)) / 255)
        if isinstance(member, VMobject):
            for rgbas in (member.fill_rgbas, member.stroke_rgbas):
                if len(rgbas):
                    best = max(best, float(np.max(rgbas[:, 3])))
    return best


def _follow(scene: NarratedScene, decoration: Mobject, anchor: Mobject, fill: float | None = None) -> Mobject:
    """Keep ``decoration`` (a highlight box, underline or plate; a ``mark_as`` group) with ``anchor`` when the scene
    moves it later (a code listing scrolling, a pie slice pulled out), fading it while the
    anchor fades and hiding it while the anchor is off screen (rows scrolled out of a window).
    Each part keeps its own opacity; ``fill`` is the fill's once drawn (default: as now). Waits stay frozen frames."""
    offset = decoration.get_center() - anchor.get_center()
    full = _alpha(anchor)
    looks = [(m, m.get_stroke_opacity(), m.get_fill_opacity() if fill is None else fill) for m in decoration.family_members_with_points()]
    # a guide shape the scene never draws (a table cell's outline): follow it, never fade
    guide = full <= 0.01 or not scene.on_screen_parts(anchor)

    def update(m: Mobject) -> None:
        m.move_to(anchor.get_center() + offset)
        share = 1.0 if guide else (min(1.0, _alpha(anchor) / full) if scene.on_screen_parts(anchor) else 0.0)
        for part, stroke_opacity, fill_opacity in looks:
            part.set_stroke(opacity=stroke_opacity * share, family=False)
            part.set_fill(opacity=fill_opacity * share, family=False)

    decoration.add_updater(update)
    return decoration


@action("zoom")
class Zoom(Action):
    """Move the camera in on targets and back: by the end of the beat, or with ``until: <beat>``
    by the time that beat starts. Without ``scale`` the view is as close as fits the targets
    with ``padding`` around them (at most 3x; a target that fills the frame is not zoomed); the
    view never leaves the frame. ``area`` goes closer, to a part of the target (of its picture):
    at most 8x, and back to the full view for an area that covers the whole target. In a
    ``plot`` scene, ``x`` / ``y`` instead zoom the plot's axes to a region of the data
    (``zoom: axes, x: [2, 4]``) and back."""

    class Options(ActionOptions):
        scale: float | None = Field(default=None, gt=1, le=8)
        """Magnification (2 = twice as large); default: as close as the targets fit with padding."""
        padding: float = Field(default=0.15, ge=0, lt=0.5)
        """Share of the zoomed view kept free on each side of the targets."""
        area: list[float] | None = None
        """[x, y, w, h] from the top-left corner: the part of the target (of its picture when it shows one) to look at, in fractions 0-1; a point [x, y] needs scale; an area that covers all of it goes back to the full view."""
        units: Literal["fraction", "px"] = "fraction"
        """area in fractions, or in pixels of the target's picture."""
        x: tuple[float, float] | None = None
        """plot scenes: zoom the plot's axes to x from..to (in data units) instead of moving the camera."""
        y: tuple[float, float] | None = None
        """plot scenes: zoom the plot's axes to y from..to (in data units) instead of moving the camera."""
        hold: bool = False
        """Stay zoomed in after the beat (a scene ending on a close view: a cliffhanger) until a later camera move; an until then changes nothing."""
        cut: bool = False
        """Cut to the zoomed view (no camera move); at 0 in a scene's first beat the scene opens on it (no wide view first)."""

        @model_validator(mode="after")
        def _region(self) -> "Zoom.Options":
            for name in ("x", "y"):
                rng = getattr(self, name)
                if rng is not None and not rng[1] > rng[0]:
                    raise ValueError(f"{name} must be [from, to] with to > from, got [{rng[0]:g}, {rng[1]:g}]")
            if (self.x is not None or self.y is not None) and self.scale is not None:
                raise ValueError("give scale (a camera zoom) or x / y (a zoom of a plot's axes), not both")
            if self.area is None:
                if "units" in self.model_fields_set:
                    raise ValueError("units: only with an area")
                return self
            if self.x is not None or self.y is not None:
                raise ValueError("give area (a camera zoom) or x / y (a zoom of a plot's axes), not both")
            if problem := area_problem(self.area, self.units):
                raise ValueError(problem)
            if len(self.area) == 2 and self.scale is None:
                raise ValueError("area: a point [x, y] needs scale; or give a size: [x, y, w, h]")
            return self

    run_time = 1.0
    reversible = True
    skips_gone_targets = True
    temporary = True
    moves_camera = True
    #: Largest magnification chosen automatically (``scale`` may ask for more).
    max_scale = 3.0
    #: The same with ``area``.
    max_area_scale = 8.0
    #: The camera's view before the zoom (``None``: the zoom left the camera where it was, or
    #: nothing takes it back), and the scene's shot when the zoom started.
    before: tuple[float, np.ndarray] | None = None
    shot: dict[str, Any] | None = None
    #: Whether the zoom did nothing: the view was there already.
    camera_stayed = False

    def _region(self) -> bool:
        return self.options.x is not None or self.options.y is not None

    def scene_problems(self, scene_cls: type[NarratedScene], params: Any) -> list[tuple[str, str]]:
        """x / y zoom a plot's axes: plot scenes only, on its axes, panels or series. An area
        needs a picture that stands still."""
        if self.options.area is not None and getattr(params, "ken_burns", False):
            return [("area", "the picture moves (ken_burns), so an area of it would leave the view; remove ken_burns")]
        if self._region() and not hasattr(scene_cls, "zoom_region"):
            return [("action", "zoom with x or y zooms the axes of a plot (type: plot); for other scenes zoom the camera (scale, padding)")]
        return []

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Move and narrow the camera frame onto the targets' parts on screen (with ``x`` /
        ``y`` on a plot: ease its axes to that region)."""
        if self._region():
            return scene.zoom_region(targets, self.options.x, self.options.y)  # type: ignore[attr-defined]
        names = ", ".join(t.name for t in targets)
        left, bottom, right, top = _targets_box(scene, targets)
        picture, whole = None, False
        if self.options.area is not None:
            picture = shown_picture(targets)
            target = Region(left, bottom, right, top) if picture is None else callout_area(picture)
            spot = self._spot(scene, target, picture)
            left, bottom, right, top = spot.x0, spot.y0, spot.x1, spot.y1
            whole = self.options.scale is None and spot.width >= 0.99 * target.width and spot.height >= 0.99 * target.height
        fw, fh = scene.frame_width, scene.frame_height
        base = scene.zoom_base() if hasattr(scene, "zoom_base") else 1.0   # an iso place's fixed wide view
        if self.options.scale is not None:
            factor = base * self.options.scale
        else:
            room = 1 - 2 * self.options.padding
            limit = self.max_scale if self.options.area is None else self.max_area_scale
            factor = min(base * limit, room * fw / max(right - left, 1e-6), room * fh / max(top - bottom, 1e-6))
        full_view = whole or (self.options.area is not None and factor <= base * 1.01)
        if full_view:
            factor = base
        elif factor <= base * 1.01:
            log.warning("scene '%s': zoom on %s: the targets already fill the frame; the camera stays (use scale)", scene.spec.id, names)
            self.camera_stayed = True
            return []
        width, height = fw / factor, fh / factor
        center = view_center_within(scene.camera_bounds(), ((left + right) / 2, (bottom + top) / 2), width, height)
        if full_view and not move_camera_back(scene, (width, np.array([*center, 0.0]))):
            log.warning("scene '%s': zoom on %s: the camera already shows the full view (the area covers it)", scene.spec.id, names)
            self.camera_stayed = True
            return []
        if full_view:   # it stays there: nothing takes the camera back, nor on to a view of an earlier zoom
            for zoom in scene.action_uses("zoom"):
                zoom.before = None
        else:
            if self.options.area is not None and (abs((left + right) / 2 - center[0]) > width / 2 or abs((bottom + top) / 2 - center[1]) > height / 2):
                log.warning("scene '%s': zoom on %s: the area lies outside the frame (the picture is cropped), so the view does not show it", scene.spec.id, names)
            if picture is not None:
                self._warn_soft(scene, picture, width, names)
            self.before = camera_view(scene)
        self.shot = getattr(scene, "camera_shot", None)
        if self.options.cut:   # a cut: the view is there at once
            scene.camera.frame.set_width(width).move_to(np.array([*center, 0.0]))
            return []
        return [MoveCamera(scene, width, np.array([*center, 0.0]))]

    def _spot(self, scene: NarratedScene, target: Region, picture: Mobject | None) -> Region:
        """The ``area`` in scene units."""
        area = self.options.area
        assert area is not None
        where = f"scene '{scene.spec.id}' {self.config.describe()}"
        if self.options.units == "px":
            if picture is None:
                raise VidgenError(f"{where}: units: px needs a target with a picture made of pixels; give area in fractions")
            columns, rows = picture_pixels(picture)
            if area[0] + sum(area[2:3]) > columns + 0.5 or area[1] + sum(area[3:]) > rows + 0.5:
                raise VidgenError(f"{where}: area {area} is not inside the picture ({columns} x {rows} pixels)")
        return callout_area(area, target if picture is None else picture, units=self.options.units)

    def _warn_soft(self, scene: NarratedScene, picture: Mobject, view_width: float, names: str) -> None:
        """Warn when a view ``view_width`` wide stretches each pixel of ``picture`` over more than two of the video."""
        columns = picture_pixels(picture)[0]
        made_as_drawn = abs(columns - picture.width / scene.frame_width * config.pixel_width) <= 2   # photos, a web page: more pixels in a larger render
        output_width = config.pixel_width if made_as_drawn else scene.project.config.format.width
        stretch = picture.width / view_width * output_width / columns
        if stretch > 2:
            log.warning(
                "scene '%s': zoom on %s: the picture has too few pixels for this area (each is drawn %.1f pixels wide), so it looks soft; "
                "use a larger area%s", scene.spec.id, names, stretch, "" if made_as_drawn else " or a picture with more pixels",
            )

    def is_temporary(self) -> bool:
        """With ``hold`` the camera stays (a zoom of a plot's axes always goes back); a zoom that
        did nothing has nothing to undo."""
        return self._region() or not (self.options.hold or self.camera_stayed)

    def opens_scene(self) -> bool:
        """A ``cut`` zoom at a scene's very start frames the scene from its first frame."""
        return self.options.cut and not self._region()

    def take_over(self, earlier: Action) -> bool:
        """Zooms that overlap go back once, to the view before the first. Not when a ``shot`` took
        the camera between them, nor for zooms of a plot's axes."""
        if not isinstance(earlier, Zoom) or self._region() or earlier._region():
            return False
        if earlier.before is None:   # it has nothing to undo
            return True
        if self.before is None or earlier.shot is not self.shot:
            return False
        self.before = earlier.before
        return True

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Back to the view before the zoom (nothing to do when the camera is there).

        A ``shot`` that took the camera after the zoom (a beat inside its ``until`` with a shot
        of its own) wins: the camera stays on the shot, and the view the shot goes back to
        becomes the one before the zoom (the zoomed view resumes after a shot's beat while the
        zoom lasts)."""
        if self._region():
            return scene.zoom_back()  # type: ignore[attr-defined]
        shot = getattr(scene, "camera_shot", None)
        if self.before is not None and shot is not None and shot is not self.shot:
            if self.shot is None and scene.shot_home is not None:
                scene.shot_home = (self.before, scene.shot_home[1])
            return []
        return move_camera_back(scene, self.before)


class MoveCamera(Transform):
    """Move the scene's camera frame to show ``width`` units around ``center`` (the height
    follows the frame's aspect ratio)."""

    def __init__(self, scene: NarratedScene, width: float, center: np.ndarray, **kwargs: Any) -> None:
        frame = scene.camera.frame
        super().__init__(frame, frame.copy().set_width(width).move_to(center), **kwargs)


def camera_view(scene: NarratedScene) -> tuple[float, np.ndarray]:
    """The camera's view now: ``(width, centre)``."""
    frame = scene.camera.frame
    return float(frame.width), np.array(frame.get_center())


def move_camera_back(scene: NarratedScene, view: tuple[float, np.ndarray] | None) -> list[Animation]:
    """A :class:`MoveCamera` back to ``view`` (from :func:`camera_view`); none when there is no
    view or the camera is there."""
    if view is None:
        return []
    width, center = view
    frame = scene.camera.frame
    if abs(frame.width - width) < 1e-6 and np.allclose(frame.get_center(), center, atol=1e-6):
        return []
    return [MoveCamera(scene, width, center)]


def end_shot(scene: NarratedScene) -> None:
    """A ``pan`` or ``follow`` takes the camera from a ``shot``: the shot is
    over, and the next beat does not go back to the view before it."""
    scene.camera_shot = None
    scene.shot_home = None


def _sideways(scene: NarratedScene, x: float) -> np.ndarray | None:
    """The centre, at the view's size and height, nearest ``x`` that
    :meth:`NarratedScene.camera_bounds` allow; ``None`` when the camera is there already."""
    frame = scene.camera.frame
    center = view_center_within(scene.camera_bounds(), (x, frame.get_center()[1]), frame.width, frame.height)
    if np.allclose(center, frame.get_center()[:2], atol=1e-6):
        return None
    return np.array([*center, 0.0])


def _x_of(mob: Mobject) -> Callable[[], float]:
    """Where the camera points at ``mob``: a character's feet (its arms do not move the camera),
    else the centre of its box. The function's ``followed`` is ``mob`` (an ``exit`` lets the
    camera stop following the character that leaves)."""
    if isinstance(mob, Character):
        def x_of() -> float:
            return float(mob.feet()[0])
    else:
        def x_of() -> float:
            return float(mob.get_center()[0])
    x_of.followed = mob  # type: ignore[attr-defined]
    return x_of


@action("pan")
class Pan(Action):
    """Move the camera sideways to targets (a character) or to a place (``to``: a mark of a
    ``stage``, or an x from 0 = left to 1 = right of the stage; on an iso place a spot, and the
    camera moves up and down the picture too, moving in to at least twice the whole place's
    size), keeping its zoom. It stays there;
    ``until: <beat>`` moves it back. Ends a ``follow``. The view never leaves the stage (the
    frame, in other scene types: there the camera pans only while zoomed in)."""

    class Options(ActionOptions):
        to: str | Annotated[float, Field(ge=0.0, le=1.0)] | None = None
        """A place instead of a target: a stage's mark (left, centre, right, ...) or an x from 0 (left edge) to 1 (right edge) of the stage."""
        cut: bool = False
        """Cut to the place (no move): actions due with it are built for the new view."""

    run_time = 1.5
    reversible = True
    needs_target = False
    moves_camera = True
    alters_targets = False

    def problems(self) -> list[tuple[str, str]]:
        has_target = bool(self.config.targets())
        if has_target and self.options.to is not None:
            return [("to", "give a target (a character) or to (a mark or an x from 0 to 1), not both")]
        if not has_target and self.options.to is None:
            return [("to", "give a target (a character) or to (a mark or an x from 0 to 1)")]
        return []

    def scene_problems(self, scene_cls: type[NarratedScene], params: Any) -> list[tuple[str, str]]:
        if self.options.to is None:
            return []
        try:
            scene_cls.camera_place(params, self.options.to)
        except ValueError as exc:
            return [("to", str(exc))]
        return []

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Stop following (and end a ``shot``), then move the view's centre to the targets' (or the
        place's) x."""
        scene.follow_with_camera(None)
        end_shot(scene)
        point = getattr(scene, "pan_point", None)   # an iso place: across and up the picture
        found = point([t.mobject for t in targets], self.options.to) if point is not None else None
        if found is not None:
            self.before = camera_view(scene)
            frame = scene.camera.frame
            width = scene.pan_width()   # from the wide view it moves in
            height = width * frame.height / frame.width
            center = np.array([*view_center_within(scene.camera_bounds(), found, width, height), 0.0])
            if abs(width - frame.width) < 1e-6 and np.allclose(center[:2], frame.get_center()[:2], atol=1e-6):
                return []
            if self.options.cut:
                frame.scale(width / frame.width).move_to(center)
                return []
            return [MoveCamera(scene, width, center)]
        if targets:
            x = float(np.mean([_x_of(t.mobject)() for t in targets]))
        else:
            left, right = scene.camera_bounds()[:2]
            x = left + scene.camera_place(scene.params, self.options.to) * (right - left)
        self.before = camera_view(scene)
        center = _sideways(scene, x)
        if center is not None and self.options.cut:
            scene.camera.frame.move_to(center)
            return []
        return [] if center is None else [MoveCamera(scene, scene.camera.frame.width, center)]

    def run_time_for(self, scene: NarratedScene, targets: list[Target]) -> float | None:
        return 0.0 if self.options.cut else None

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Back to the view before the pan."""
        return move_camera_back(scene, getattr(self, "before", None))


class _MoveThenFollow(MoveCamera):
    """A :class:`MoveCamera` to ``x_of()`` after which the camera follows ``x_of``. Its end view
    is taken again on every frame, so it catches up with a target that moves meanwhile (a
    character walking) and hands over to following without a jump; with ``y_of`` (an iso place)
    up and down too, until the camera's own follow takes over when the animations it plays with
    are over."""

    def __init__(self, scene: NarratedScene, width: float, center: np.ndarray, x_of: Callable[[], float],
                 y_of: Callable[[], float] | None = None, **kwargs: Any) -> None:
        super().__init__(scene, width, center, **kwargs)
        self.x_of = x_of
        self.y_of = y_of
        self.bounds = scene.camera_bounds
        self.target_y = float(center[1])

    def interpolate_mobject(self, alpha: float) -> None:
        end = self.target_copy
        y = self.y_of() if self.y_of is not None else self.target_y   # an iso place: up and down the picture too
        x, y = view_center_within(self.bounds(), (self.x_of(), y), end.width, end.height)
        settle = getattr(self.x_of, "settle", None)
        if settle is not None:   # an iso place's fixed wide view: on the ground, the target near the middle
            sx, sy = settle(float(end.width), (x, y))
            reach_x, reach_y = FOLLOW_MAX_OFFSET * end.width, FOLLOW_MAX_OFFSET * end.height
            x, y = min(max(sx, x - reach_x), x + reach_x), min(max(sy, y - reach_y), y + reach_y)
        end.move_to([x, y, 0.0])
        super().interpolate_mobject(alpha)

    def clean_up_from_scene(self, scene: Any) -> None:
        super().clean_up_from_scene(scene)
        scene.follow_with_camera(self.x_of)


@action("follow")
class Follow(Action):
    """Keep the camera on a character (its feet) as it moves, at the camera's zoom, inside the
    stage: from this beat to the end of the scene, or until ``until: <beat>`` starts (the camera
    then stays where it is). The camera first pans to it (``run_time``). A ``pan`` or another
    ``follow`` ends it. On a platform level it follows gently, up and down too;
    on an iso place too, zooming in first until the character is as large as on a plain stage.
    """

    run_time = 1.0
    reversible = True
    moves_camera = True
    alters_targets = False

    def problems(self) -> list[tuple[str, str]]:
        if len(self.config.targets()) > 1:
            return [("target", "follow takes one target (a character)")]
        return []

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Pan to the first target, then follow it (ending a ``shot``)."""
        scene.follow_with_camera(None)
        end_shot(scene)
        follower = getattr(scene, "camera_follower", None)   # a stage's own way of following (a level's)
        self.x_of = (follower(targets[0].mobject) if follower is not None else None) or _x_of(targets[0].mobject)
        start = getattr(scene, "follow_start", None)   # an iso place: zoom in on it first
        view = start(targets[0].mobject) if start is not None else None
        if view is not None:
            width, center, y_of = view
            return [_MoveThenFollow(scene, width, center, self.x_of, y_of)]
        center = _sideways(scene, self.x_of())
        if center is None:
            scene.follow_with_camera(self.x_of)
            return []
        return [_MoveThenFollow(scene, scene.camera.frame.width, center, self.x_of)]

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Stop following (unless a later ``follow`` took over); the camera stays."""
        if scene.camera_following is getattr(self, "x_of", None):
            scene.follow_with_camera(None)
        return []


TransformStyle = Literal["auto", "replace", "shapes", "tex", "fade"]


def _texty(mob: Mobject) -> bool:
    """Whether ``mob`` is (made of) text or formulas only."""
    return isinstance(mob, _TEXT_KINDS) or (bool(mob.submobjects) and all(_texty(m) for m in mob.submobjects))


@action("transform")
class TransformAction(Action):
    """Morph targets into the target ``into`` (one not on screen yet, e.g. a later equation
    step), which then stays on screen in its own place. ``style``: ``auto`` (matching shapes
    for text and formulas, else ``replace``), ``replace`` (point-by-point morph), ``shapes``
    (moves matching glyphs), ``tex`` (matching TeX parts; formulas only), ``fade`` (cross-fade)."""

    class Options(ActionOptions):
        into: str = Field(min_length=1)
        """The target they become (a target name of the scene, not on screen yet)."""
        style: TransformStyle = "auto"
        """auto, replace, shapes, tex or fade."""

    run_time = 1.0
    target_options = ("into",)

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Swap the targets' on-screen parts for a copy and morph that into ``into``."""
        found = scene.find_targets(self.options.into)
        if not found:
            raise VidgenError(f"scene '{scene.spec.id}': transform into unknown target '{self.options.into}'")
        hidden = [t for t in found if not scene.is_shown(t)]
        parts = [part for _, part in _parts(scene, targets)]
        if not parts:
            return []
        dest_mobs = [t.mobject for t in hidden]
        destination = dest_mobs[0] if len(dest_mobs) == 1 else Group(*dest_mobs)
        if not hidden:  # already on screen: nothing to morph into, fade the sources there
            log.warning("scene '%s': transform into '%s', which is already on screen; fading out instead", scene.spec.id, self.options.into)
            point = found[0].mobject.get_center()
            return [FadeOut(part, target_position=point) for part in parts]
        copies = [part.copy() for part in parts]
        vector = all(isinstance(m, VMobject) for m in copies) and isinstance(destination, VMobject)
        source = copies[0] if len(copies) == 1 else (VGroup(*copies) if vector else Group(*copies))
        scene.remove(*parts)
        scene.add(source)
        return [self._morph(scene, source, destination, vector)]

    def _morph(self, scene: NarratedScene, source: Mobject, destination: Mobject, vector: bool) -> Animation:
        style = self.options.style
        if style == "tex" and not (isinstance(source, MathTex) and isinstance(destination, MathTex)):
            log.warning("scene '%s': transform style 'tex' needs formulas on both sides; using 'shapes'", scene.spec.id)
            style = "shapes"
        if style in ("shapes", "auto") and not vector:
            style = "fade"
        if style == "auto":
            style = "shapes" if _texty(source) and _texty(destination) else "replace"
        if style == "tex":
            return TransformMatchingTex(source, destination)
        if style == "shapes":
            return TransformMatchingShapes(source, destination)
        if style == "fade":
            return FadeTransform(source, destination)
        return ReplacementTransform(source, destination)
