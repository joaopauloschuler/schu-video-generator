"""The ``mark_as`` beat action: a target struck through, crossed or ticked on a word, with an
optional stamp ("MYTH") beside it. Written against ``vidgen.api`` and the helpers of ``highlight``
(a decoration that follows its target) and ``callout`` (room for a label).

The mark stays with its target (it moves, fades and leaves the screen with it) until ``until``.
It is built for the whole frame, since it outlasts a zoom.
"""

from typing import Literal

import numpy as np

from vidgen.api import *

from .actions import _alpha, _follow
from .callout_action import (
    LABEL_CLEARANCE, TEXT_TYPES, _overlaps, _region, label_avoid, label_bounds, view_region,
)

MarkKind = Literal["struck", "wrong", "right"]
#: Each mark's default colour (those of ``comparison``'s crosses and checks).
COLORS: dict[str, str] = {"struck": "accent", "wrong": "accent", "right": "tertiary"}
#: The icon of a ``wrong`` and a ``right``.
ICONS = {"wrong": "x", "right": "check"}
#: Its size: a share of the height of the target's first text row, within these limits (units); the
#: cross fills half of its box.
ICON_SHARE, ICON_LIMITS = 1.5, (0.5, 1.0)
#: Distances (units) tried between a target and its mark or stamp, shortest first, and the smallest
#: at the end of a row that nearly fills the frame.
GAPS, SMALLEST_GAP = (0.25, 0.45, 0.8), 0.06
#: Height (units) of a cross or check mark on the corner of a word with no free room near it.
BADGE_HEIGHT = 0.3
#: Opacity of a stamp's words over that of its plate (at most 1), when it fades with its target.
TEXT_FADE = 1.6
#: How far a line runs past its text at each end, and the widest gap between two texts it joins
#: (a bullet and its words), in heights of the row.
OVERHANG, JOIN = 0.2, 1.0
#: A line's stroke width per unit of its row's height, within limits, and that of a diagonal.
STROKE_SHARE, STROKE_LIMITS, DIAGONAL_STROKE = 11.0, (3.0, 8.0), 6.0


class Strike(VGroup):
    """The lines through one target (the layout dump lists them as one object of kind ``strike``)."""

    is_strike = True


def outermost_texts(mobjects: list[Mobject]) -> list[Mobject]:
    """The texts, formulas and numbers in ``mobjects``, none of them part of another, without the
    line numbers of code listings."""
    line_numbers = {id(getattr(m, "line_numbers", None)) for mob in mobjects for m in mob.get_family() if isinstance(m, Code)}
    found: dict[int, Mobject] = {}

    def walk(m: Mobject) -> None:
        if isinstance(m, (*TEXT_TYPES, DecimalNumber)):
            if id(m) not in line_numbers:
                found.setdefault(id(m), m)
            return
        for sub in m.submobjects:
            walk(sub)

    for mob in mobjects:
        walk(mob)
    return list(found.values())


def text_rows(texts: list[Mobject], wanted: set[int]) -> list[list[Mobject]]:
    """The glyphs with ids in ``wanted`` that show, row by row (a wrapped text has several, a
    formula is one)."""
    rows = [row for text in texts for row in (text.chars if isinstance(text, Paragraph) else [text])]
    drawn = [[m for m in row.family_members_with_points() if id(m) in wanted and _alpha(m) > 0] for row in rows]
    return [glyphs for glyphs in drawn if glyphs]


def join_rows(rows: list[list[Mobject]]) -> list[list[Mobject]]:
    """``rows`` with those side by side on one level (a bullet and its words) as one."""
    joined: list[list[Mobject]] = []
    for row in sorted(rows, key=lambda glyphs: _region(glyphs).x0):
        box = _region(row)
        for other in joined:
            left = _region(other)
            low, high = sorted((left, box), key=lambda region: region.height)
            if high.y0 <= low.center[1] <= high.y1 and box.x0 - left.x1 <= JOIN * high.height:
                other.extend(row)
                break
        else:
            joined.append(row)
    return joined


def strike_lines(rows: list[list[Mobject]], slanted: list[Region], view: Region, color: str) -> Strike:
    """A line through the middle of each of ``rows``, top row first, and a diagonal across each of
    ``slanted``."""
    lines = []
    for row in sorted(join_rows(rows), key=lambda glyphs: -_region(glyphs).y1):
        box = _region(row)
        past = OVERHANG * box.height
        y = float(np.median([glyph.get_y() for glyph in row]))
        width = float(np.clip(STROKE_SHARE * box.height, *STROKE_LIMITS))
        lines.append(Line([min(box.x0, max(box.x0 - past, view.x0)), y, 0], [max(box.x1, min(box.x1 + past, view.x1)), y, 0], color=color, stroke_width=width))
    lines += [Line([box.x0, box.y0, 0], [box.x1, box.y1, 0], color=color, stroke_width=DIAGONAL_STROKE) for box in slanted]
    return Strike(*lines)


def _union(boxes: list[Region]) -> Region:
    return Region(min(b.x0 for b in boxes), min(b.y0 for b in boxes), max(b.x1 for b in boxes), max(b.y1 for b in boxes))


def _inside(inner: Region, outer: Region) -> bool:
    return outer.x0 <= inner.x0 and outer.y0 <= inner.y0 and inner.x1 <= outer.x1 and inner.y1 <= outer.y1


def right_of(part: Mobject, near: Region, level: float, bounds: Region) -> list[Region]:
    """Where ``part`` goes right of ``near``, its middle at height ``level``: none when that sticks out
    of ``bounds``."""
    x = near.x1 + min(GAPS[0], bounds.x1 - part.width - near.x1)
    return [Region(x, level - part.height / 2, x + part.width, level + part.height / 2)] if x - near.x1 >= SMALLEST_GAP else []


def _gap(a: Region, b: Region) -> float:
    """The gap between two rectangles (0 when they touch or overlap)."""
    return float(np.hypot(max(0.0, a.x0 - b.x1, b.x0 - a.x1), max(0.0, a.y0 - b.y1, b.y0 - a.y1)))


def reads_as_anothers(spot: Region, area: Region, avoid: list[Region]) -> bool:
    """Whether a mark at ``spot`` stands nearer other text of ``avoid`` than ``area`` (its own row's
    other words included). Level with ``area``, only text on that level counts."""
    y = spot.center[1]
    level = area.y0 <= y <= area.y1
    others: list[Region] = []
    for box in avoid:
        if level and not box.y0 <= y <= box.y1:
            continue
        if _overlaps(box, area):   # the words before and after a word
            sides = ((box.x0, area.x0), (area.x1, box.x1))
            others += [Region(x0, box.y0, x1, box.y1) for x0, x1 in sides if x1 - x0 > SMALLEST_GAP]
        else:
            others.append(box)
    own = _gap(spot, area)
    return any(_gap(spot, other) < own - 1e-6 for other in others)


def beside(part: Mobject, area: Region, rows: list[Region], *, bounds: Region, avoid: list[Region], texts: list[Region]) -> Callout:
    """``part`` moved beside ``area``: level with it at its right (else, inside it, right of one of its
    text ``rows``) where that is clear of ``avoid``, else around it, beside the row and then the whole of
    ``texts`` it is in, else where it covers the fewest boxes; not nearer another box than ``area``
    where that can be. (A :class:`Callout`, so later labels keep clear of it.)"""
    level = float(area.center[1])
    spots = right_of(part, area, level, bounds)
    spots += [spot for row in rows for spot in right_of(part, row, float(row.center[1]), bounds) if _inside(spot, area)]
    for near in (area, *(_union([area, *(box for box in boxes if _overlaps(box, area))]) for boxes in (avoid, texts))):
        others = [box for box in avoid if not _inside(box, near.inset(-0.1))]   # its own text may be close
        rivals = [box for box in others if not _overlaps(box, near)]
        spots += right_of(part, near, level, bounds)
        spots.append(label_spot(
            (part.width, part.height), near, bounds=bounds, avoid=others, gaps=GAPS, clearance=LABEL_CLEARANCE, rivals=rivals, straight=True,
        ))
    part.move_to(min(spots, key=lambda spot: (sum(_overlaps(spot, box) for box in avoid), reads_as_anothers(spot, area, avoid))).center)
    return Callout("label", area, part)


def keep_readable(stamp: Callout, color: str, background: str) -> None:
    """Give the words of ``stamp`` the colour that reads on its plate as the plate fades with a dimmed
    target (they fade less; an updater)."""
    label = stamp.mark

    def update(_: Mobject) -> None:
        shown = float(label.plate.get_fill_opacity())
        label.text.set_fill(text_color_on(mix_colors(color, background, shown)), opacity=min(1.0, TEXT_FADE * shown))

    stamp.add_updater(update)


@action("mark_as")
class MarkAs(Action):
    """Mark a target as ``struck`` (a line through each row of its text; a diagonal across a
    formula, a picture or an icon), ``wrong`` (a cross beside it) or ``right`` (a check mark), with an
    optional ``stamp`` beside it: `- {mark_as: item2, to: struck, stamp: "MYTH"}`. Works on every
    scene type. It stays to the end of the scene, or until ``until: <beat>``."""

    class Options(ActionOptions):
        to: MarkKind
        """struck (a line through it), wrong (a cross beside it) or right (a check mark beside it)."""
        stamp: TranslatableStr = ""
        """A word or two on a plate beside the target ("MYTH", "FACT")."""
        color: ThemeColor | None = None
        """Colour of the mark and the stamp's plate (theme token or hex); default: accent, right: tertiary."""

    run_time = 0.6
    reversible = True
    skips_gone_targets = True

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Draw each target's mark, then its stamp."""
        o = self.options
        color = scene.theme.color(o.color or COLORS[o.to])
        view, scale = view_region(scene)
        if abs(scale - 1) > 1e-6:
            view = frame_region()
        bounds = label_bounds(scene, view, 1.0)
        layer = max((m.z_index for m in scene.get_mobject_family_members()), default=0) + 1
        shown = {id(m) for m in scene.get_mobject_family_members()}
        # a target may be bare glyphs (a code line, a marked word) of a text that another target holds
        texts = outermost_texts([*scene.mobjects, *(t.mobject for t in (*scene.targets, *targets))])
        blocks = [callout_area(text) for text in texts if any(id(m) in shown for m in text.family_members_with_points())]
        all_rows = [_region(row) for row in text_rows(texts, shown)]
        self.made: list[Mobject] = []
        taken: list[Region] = []   # by the marks and stamps made here
        anims: list[Animation] = []

        def draw(part: Mobject, target: Target, entrance: Animation) -> None:
            part.set_z_index(layer)
            self.made.append(_follow(scene, part, target.mobject))
            taken.extend(callout_area(piece) for piece in (part if isinstance(part, Strike) else [part]))
            anims.append(entrance)

        for target in targets:
            area = _region(scene.on_screen_parts(target) or [target.mobject])
            if target.outline is not None:   # a bar without its category; a table row's cells, wider than their text
                outline = callout_area(target.outline)
                if _overlaps(outline, area):
                    area = Region(max(area.x0, outline.x0), max(area.y0, outline.y0), min(area.x1, outline.x1), min(area.y1, outline.y1))
            rows = text_rows(texts, shown & {id(m) for m in target.mobject.get_family()})
            avoid = list(dict.fromkeys(label_avoid(scene, view, 1.0, targets, area, piecewise=True)))
            if o.to == "struck":
                # a level line would hide a formula's minus signs and fraction bars
                formulas = [m for text in texts if isinstance(text, SingleStringMathTex) for m in text.get_family()]
                slanted = {id(m) for m in formulas}
                level = [row for row in rows if id(row[0]) not in slanted]
                diagonals = [_region(row) for row in rows if id(row[0]) in slanted] if rows else [area]
                mark: Mobject = strike_lines(level, diagonals, view, color)
                draw(mark, target, Create(mark))
            else:
                row = max(rows, key=lambda glyphs: _region(glyphs).y1, default=None)
                height = area.height if row is None else _region(row).height
                sign = icon(ICONS[o.to], height=float(np.clip(ICON_SHARE * height, *ICON_LIMITS)), color=color, theme=scene.theme)
                sign.box.replace(VGroup(*sign.parts), stretch=True)   # placed by what it draws
                mark = beside(sign, area, [_region(row) for row in rows], bounds=bounds, avoid=[*avoid, *taken], texts=blocks)
                spot = callout_area(mark)
                if rows and (any(_overlaps(spot, row) for row in all_rows) or reads_as_anothers(spot, area, avoid)):
                    mark.scale_to_fit_height(BADGE_HEIGHT).move_to([area.x1, area.y1, 0])
                draw(mark, target, Fade(mark))
            if o.stamp.strip():
                marked = _union([area, callout_area(mark)])
                plate = callout_label(o.stamp, color=color, theme=scene.theme)
                stamp = beside(plate, marked, [], bounds=bounds, avoid=[*avoid, *taken], texts=blocks)
                if reads_as_anothers(callout_area(stamp), marked, avoid):   # then off the whole text
                    stamp = beside(plate, marked, [], bounds=bounds, avoid=[*avoid, *taken, *blocks], texts=blocks)
                draw(stamp, target, Fade(stamp, rate_func=lambda alpha: smooth(max(0.0, 2 * alpha - 1))))
                keep_readable(stamp, color, scene.theme.background)
        return anims

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Fade the marks and stamps out."""
        made = [part for part in getattr(self, "made", []) if scene.on_screen_parts(part)]
        for part in made:
            part.clear_updaters()
        return [fade_out(part) for part in made]
