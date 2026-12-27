"""The ``connect`` beat action: an arrow with an optional label that draws itself from one target of
a scene to another. Written against ``vidgen.api`` and the helpers of ``callout`` and ``mark_as``;
the way it takes is ``vidgen.connect_path``'s.

The arrow follows both targets (it moves, fades and leaves the screen with either) and keeps its
route. It is built for the whole frame, since it may outlast a zoom.
"""

import logging
from collections.abc import Sequence
from typing import Any, Literal

import numpy as np

from vidgen.actions import match_names
from vidgen.api import *
from vidgen.connect_path import (
    RouteWish, is_out_of_room, part_of_path, path_boxes, path_length, plan_link, point_at, route_points, runs_through,
)

from .actions import _alpha
from .callout_action import SMALL_TARGET, _moment, _region, label_avoid, label_bounds, target_area, view_region
from .chart_marks import add_dashes
from .mark_action import _inside, _union, shade_words

log = logging.getLogger("vidgen.actions")

#: Stroke width, and the length (units) of an arrowhead: at most this share of a short arrow.
STROKE, TIP_LENGTH, TIP_SHARE = 4.8, 0.28, 0.45
#: Width of an arrowhead per unit of its length, and how far the line runs into it.
TIP_WIDTH, OVERLAP = 0.95, 0.15
#: Dashes and the gaps between them (units).
DASH, GAP = 0.16, 0.11
#: A box at most this many times as high as a target it runs through is the row of text it is in.
ROW = 2.0
#: The largest height (units) of the dots in a window's title bar; three data points stand further apart.
WINDOW_DOT = 0.3
#: Shares of the run time after which the arrow is drawn, and from which its label fades in.
DRAWN, LABEL_FROM = 0.75, 0.5


class Connector(VGroup):
    """The line and the heads of one arrow (the layout dump lists them as one object of kind
    ``connector``)."""

    is_connector = True

    def __init__(self, color: str, *, dashed: bool, both_ways: bool) -> None:
        self.line = VMobject(stroke_color=color, stroke_width=STROKE)
        self.tips = VGroup(*[VMobject(fill_color=color, fill_opacity=1.0, stroke_width=0) for _ in range(1 + both_ways)])
        self.dashed = dashed
        super().__init__(self.line, self.tips)

    def draw_along(self, points: np.ndarray, progress: float, hole: Region | None) -> None:
        """Draw the first ``progress`` (0-1) of the path ``points``, without the part in ``hole``."""
        length = path_length(points)
        drawn = progress * length
        tip = min(TIP_LENGTH, TIP_SHARE * drawn)
        self.line.clear_points()
        for mob in self.tips:
            mob.clear_points()
        if drawn < 1e-3:
            return
        for mob, at, inner in zip(self.tips, (drawn, 0.0), (drawn - tip, tip)):
            point, base = (point_at(points, s / length) for s in (at, inner))
            along = (point - base) / max(float(np.linalg.norm(point - base)), 1e-9)
            side = np.array([-along[1], along[0], 0.0]) * tip * TIP_WIDTH / 2
            mob.set_points_as_corners([point, point - along * tip + side, point - along * tip - side, point])
        first = tip * (1 - OVERLAP) if len(self.tips) > 1 else 0.0
        last = drawn - tip * (1 - OVERLAP)
        for start, end in _outside(points, hole, length):
            self._add_line(points, start, end, max(start, first), min(end, last))

    def _add_line(self, points: np.ndarray, start: float, end: float, first: float, last: float) -> None:
        """The line from length ``first`` to ``last``; dashes are those of the whole piece ``start``
        to ``end``, so that they stand still while it is drawn."""
        if last - first < 1e-3:
            return
        if not self.dashed:
            self.line.append_points(VMobject().set_points_as_corners(part_of_path(points, first, last)).points)
            return
        dashes = VMobject()
        add_dashes(dashes, part_of_path(points, start, end), DASH, GAP)
        pieces = dashes.get_subpaths()
        step = (DASH + GAP) * (end - start) / (len(pieces) * (DASH + GAP) - GAP)   # as add_dashes scales them
        for k, piece in enumerate(pieces):
            if first - 1e-6 <= start + k * step < last:
                self.line.append_points(piece)


def _outside(points: np.ndarray, hole: Region | None, length: float) -> list[tuple[float, float]]:
    """The pieces (from, to: lengths) of the path outside ``hole``."""
    if hole is None:
        return [(0.0, length)]
    spots = [(s, point_at(points, s / length)) for s in np.linspace(0.0, length, 121)]
    inside = [s for s, (x, y, _) in spots if hole.x0 < x < hole.x1 and hole.y0 < y < hole.y1]
    return [(0.0, inside[0]), (inside[-1], length)] if inside else [(0.0, length)]


def opacity_shown(scene: NarratedScene, target: Target) -> float:
    """The largest opacity among what is drawn of ``target`` (0: nothing is on screen)."""
    return max((_alpha(m) for part in scene.on_screen_parts(target) for m in part.family_members_with_points()), default=0.0)


def text_rows(scene: NarratedScene, target: Target) -> list[Region]:
    """The boxes of what is drawn of ``target``, joined where they stand side by side: the rows of a wrapped
    text from the top (a single one for a shape with its text)."""
    drawn = [callout_area(m) for part in scene.on_screen_parts(target) for m in part.family_members_with_points()]
    rows: list[Region] = []
    for box in sorted(drawn, key=lambda box: -box.y1):
        if rows and box.y1 > rows[-1].y0:
            rows[-1] = _union([rows[-1], box])
        else:
            rows.append(box)
    return rows


class Link(Callout):
    """The arrow (``mark``) and its label (``tag``) between two targets: a :class:`Callout`, so later
    labels keep clear of it."""

    def __init__(self, scene: NarratedScene, ends: tuple[Target, Target], arrow: Connector, label: VGroup | None, color: str) -> None:
        self.ends = ends
        self.areas = tuple(target_area(scene, end) for end in ends)
        super().__init__("link", _union(list(self.areas)), arrow, label)
        self.scene, self.color = scene, color
        self.full = tuple(opacity_shown(scene, end) for end in ends)
        #: Opacity of all of it: how visible the fainter end is, as a share of how it was at first.
        self.share = 1.0
        #: How much of the arrow is drawn, and how far its label has faded in (0-1).
        self.progress = self.label_shown = 1.0

    def lay_out(self, wanted: RouteWish, avoid: list[Region], coming: list[Region], bounds: Region) -> None:
        """Choose the route and the label's place, clear of ``avoid`` (on screen) and of ``coming`` (parts
        that will be), and follow the two targets from now on."""
        size = (self.tag.width, self.tag.height) if self.tag is not None else None
        rows = tuple(text_rows(self.scene, end) for end in self.ends)
        self.route, self.place = plan_link(*self.areas, wanted, [*avoid, *coming], bounds, size, rows)
        self.label_blocked = self.place is not None and self.place.is_blocked
        self.points = route_points(*self.areas, self.route)
        #: Whether the arrow runs over another part of the scene (not just another arrow) or over its own ends.
        lines = {box for link in (*self.scene.mobjects, *_moment(self.scene).drawn) if isinstance(link, Link) for box in link.boxes()}
        self.is_crossing = runs_through(self.points, [*(box for box in avoid if box not in lines), *self.areas])
        #: Whether it stands beside its ends where there is no room for it.
        self.is_cramped = self.route.kind == "side" and is_out_of_room(self.points, bounds)
        self.redraw()
        self.add_updater(Link.follow)

    def boxes(self, pad: float = 0.05) -> list[Region]:
        """Short pieces of the arrow, and its label."""
        return [*path_boxes(self.points, pad), *([callout_area(self.tag).inset(-pad)] if self.tag is not None else [])]

    def follow(self) -> None:
        """Keep up with the two targets (the updater)."""
        share = min(min(1.0, opacity_shown(self.scene, end) / max(full, 0.01)) for end, full in zip(self.ends, self.full))
        areas = tuple(target_area(self.scene, end) for end in self.ends) if share > 0 else self.areas
        if areas != self.areas or share != self.share:
            if areas != self.areas:
                self.areas, self.points = areas, route_points(*areas, self.route)
            self.share = share
            self.redraw()

    def redraw(self) -> None:
        """Draw the arrow and place the label for the present path, progress and opacity."""
        hole = None
        if self.tag is not None:
            self.tag.move_to(point_at(self.points, self.place.share) + np.array([*self.place.offset, 0.0]))
            shown = self.share * self.label_shown
            self.tag.plate.set_fill(opacity=shown)
            shade_words(self.tag, self.color, self.scene.theme.background)
            if self.label_shown >= 1 and self.place.offset == (0.0, 0.0):
                hole = callout_area(self.tag).inset(0.03)   # else the line shows through a faded plate
        self.mark.draw_along(self.points, self.progress, hole)
        self.mark.line.set_stroke(opacity=self.share)
        self.mark.tips.set_fill(opacity=self.share)

    def fade_out_animation(self, **kwargs: Any) -> Animation:
        """Fade it without copies (they would hold the scene)."""
        return Fade(self, out=True, **kwargs)


class DrawLink(Animation):
    """The arrow runs from its first target to the second, then its label fades in."""

    def __init__(self, link: Link, **kwargs: Any) -> None:
        super().__init__(link, introducer=True, suspend_mobject_updating=False, **kwargs)

    def create_starting_mobject(self) -> Mobject:
        """No copy (the base class copies the mobject; nothing here reads it)."""
        return Mobject()

    def interpolate_mobject(self, alpha: float) -> None:
        """The arrow and the label at ``alpha`` of the run time."""
        link = self.mobject
        drawn = DRAWN if link.tag is not None else 1.0
        link.progress = smooth(min(1.0, alpha / drawn))
        link.label_shown = smooth(max(0.0, (alpha - LABEL_FROM) / (1 - LABEL_FROM)))
        link.redraw()


def row_pieces(box: Region, area: Region) -> list[Region]:
    """What an arrow at ``area`` keeps clear of in ``box``: nothing of its own text or of a group it
    is part of, the words before and after it in a row of text, else the whole box."""
    if _inside(box, area.inset(-0.1)):
        return []
    if not _inside(area, box.inset(-0.1)):
        return [box]
    if box.height > ROW * area.height:
        return []
    sides = ((box.x0, area.x0), (area.x1, box.x1))
    return [Region(x0, box.y0, x1, box.y1) for x0, x1 in sides if x1 - x0 > 0.1]


def window_dots(scene: NarratedScene) -> list[Region]:
    """The boxes of the three dots in the title bar of each window on screen (no text and no target, so
    ``label_avoid`` leaves them out)."""
    groups = [m for m in scene.get_mobject_family_members() if len(m.submobjects) == 3 and all(isinstance(dot, Dot) for dot in m)]
    return [box for box in map(callout_area, groups) if box.height < WINDOW_DOT and box.width < 4 * WINDOW_DOT]


def coming_boxes(scene: NarratedScene, view: Region) -> list[Region]:
    """The boxes of the small targets that have not been on screen yet: they may appear while the
    arrow stands. Not those of a scene that moves its view to them (the lines below a window)."""
    targets = [t for t in scene.targets if scene._actions.is_to_come(t) and not scene.returns_to(t)]
    boxes = [_region([t.mobject]) for t in targets if t.mobject.family_members_with_points()]
    return [box for box in boxes if box.width * box.height < SMALL_TARGET * view.width * view.height]


@action("connect")
class Connect(Action):
    """Draw an arrow from a target to another one, with an optional label on it:
    `- {connect: bar1, to: bar3, label: "+40%"}`. It finds a way around what stands between them
    and follows both. Works on every scene type with targets. It goes when the next beat starts
    (``until: <beat>``: when that beat starts; ``keep: true``: stays to the end of the scene)."""

    class Options(ActionOptions):
        to: str
        """The target the arrow points at."""
        label: TranslatableStr = ""
        """Short text on a plate at the arrow's middle."""
        color: ThemeColor = "highlight"
        """Colour of the arrow and the label's plate (theme token or hex)."""
        style: Literal["solid", "dashed"] = "solid"
        """A solid or a dashed line."""
        both_ways: bool = False
        """A head at both ends."""
        route: RouteWish = "auto"
        """auto: straight where nothing stands between the two, else beside them in one column (code lines, rows), else a curve; side: out, along the block and back in, like a bracket."""
        keep: bool = False
        """Stay until the scene ends instead of going when the next beat starts."""

    run_time = 0.8
    reversible = True
    skips_gone_targets = True
    until_next_beat = True
    alters_targets = False
    target_options = ("to",)
    acts_on_target_options = True

    def problems(self) -> list[tuple[str, str]]:
        """One target; ``keep`` and ``until`` contradict each other."""
        found: list[tuple[str, str]] = []
        if len(self.config.targets()) > 1:
            found.append(("target", "connect joins one target with one other (to); write one action per arrow"))
        if self.options.keep and self.config.until is not None:
            found.append(("keep", "keep: stays to the scene's end, until: goes at a beat; give one of them"))
        return found

    def scene_problems(self, scene_cls: type[NarratedScene], params: Any) -> list[tuple[str, str]]:
        """Each end is one target, and not the same one."""
        names = list(dict.fromkeys(scene_cls.target_names(params)))
        found: list[tuple[str, str]] = []
        ends = []
        for key, pattern in (*(("target", p) for p in self.config.targets()[:1]), ("to", self.options.to)):
            matches = [pattern] if pattern in names else match_names(pattern, names)
            ends.append(matches or [pattern])
            if len(matches) > 1:
                shown = ", ".join(matches[:4]) + (", ..." if len(matches) > 4 else "")
                found.append((key, f"connect: '{pattern}' matches several targets ({shown}); name one"))
        if not found and len(ends) == 2 and ends[0] == ends[1]:
            found.append(("to", f"connect: both ends are '{ends[0][0]}'; name another target"))
        return found

    def default_until(self, later: Sequence[str]) -> str | None:
        """The next beat, unless ``keep``."""
        return None if self.options.keep else super().default_until(later)

    def _end(self, scene: NarratedScene, targets: list[Target], name: str) -> Target | None:
        """The target ``name`` means: the first on screen of those that share it."""
        named = [t for t in scene.find_targets(name) if t in targets and scene.is_shown(t)]
        return min(named, key=lambda t: name not in t.names, default=None)

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Draw the arrow (nothing when one of its ends has left the screen)."""
        o = self.options
        first, second = (self._end(scene, targets, name) for name in (self.config.targets()[0], o.to))
        if first is None or second is None:
            if all(any(t in targets for t in scene.find_targets(name)) for name in (self.config.targets()[0], o.to)):
                log.warning("scene '%s' %s: it and '%s' are not on screen together, so no arrow is drawn", scene.spec.id, self.config.describe(), o.to)
            return []
        if first is second:
            raise VidgenError(f"scene '{scene.spec.id}' {self.config.describe()}: '{o.to}' is the same target; name another one")
        view, scale = view_region(scene)
        if abs(scale - 1) > 1e-6:
            view = frame_region()
        color = scene.theme.color(o.color)
        label = callout_label(o.label, color=color, theme=scene.theme) if o.label.strip() else None
        self.made = made = Link(scene, (first, second), Connector(color, dashed=o.style == "dashed", both_ways=o.both_ways), label, color)
        moment = _moment(scene)
        avoid = label_avoid(scene, view, 1.0, [first, second], None, piecewise=True, leaving=moment.leaving)
        avoid += [*window_dots(scene), *(box for other in moment.drawn for box in other.boxes())]
        coming = coming_boxes(scene, view)
        for area in made.areas:
            avoid, coming = ([piece for box in boxes for piece in row_pieces(box, area)] for boxes in (avoid, coming))
        made.lay_out(o.route, list(dict.fromkeys(avoid)), coming, label_bounds(scene, view, 1.0))
        if made.label_blocked:
            log.warning("scene '%s' %s: no free place for its label; shorten it", scene.spec.id, self.config.describe())
        if made.route.kind == "side" and (made.is_crossing or made.is_cramped):
            log.warning("scene '%s' %s: no room for the arrow beside its targets; try route: curved", scene.spec.id, self.config.describe())
        elif made.is_crossing and o.route != "straight":
            log.warning("scene '%s' %s: no free way for the arrow, it runs over other parts; try a shorter label or other targets", scene.spec.id, self.config.describe())
        moment.drawn.append(made)
        made.set_z_index(max((m.z_index for m in scene.get_mobject_family_members()), default=0) + 1)
        return [DrawLink(made)]

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Fade the arrow and its label out."""
        made = getattr(self, "made", None)
        if made is None or not scene.on_screen_parts(made):
            return []
        _moment(scene).leaving.append(made)
        made.clear_updaters()
        return [fade_out(made)]
