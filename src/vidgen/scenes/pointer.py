"""The mouse cursor of a ``screenshot`` scene: the cursor and its glide to a point, the ripple of
a click, and text typed into a field of the picture, each an animation that plays in its share of
a step's run time and adds its own sound."""

from typing import Any

import numpy as np

from vidgen.api import *
from vidgen.helpers import styled

from .captions import _drawn, _line_text
from .icon_grid import _baseline

#: Outline of the cursor: its tip at the origin, 1 unit tall.
CURSOR_SHAPE = np.array([(0, 0), (0, -0.86), (0.2, -0.68), (0.33, -1), (0.47, -0.94), (0.34, -0.63), (0.61, -0.63), (0, 0)])
#: Height of the cursor and largest radius of the ripple (units of the unzoomed frame).
CURSOR_HEIGHT, RIPPLE_RADIUS = 0.44, 0.42
#: Typing speed (characters per second) and the shortest and longest typing (seconds).
TYPING_SPEED, TYPING_MIN, TYPING_MAX = 14.0, 0.4, 4.0
#: Height of the typed capitals and margin of the cover, as shares of the field's height.
CAPITALS, COVER_INSET = 0.4, 0.06
#: Smallest space left and right of the typed text, as a share of the field's width.
SIDE_ROOM = 0.1
#: Volume of the typing in dB (it lasts under the narration; a click is one short sound).
TYPING_GAIN = -6.0

#: The share of an animation's run time in which something happens: its start and its end.
Share = tuple[float, float]


def typing_seconds(text: str) -> float:
    """How long typing ``text`` takes."""
    return min(max(len(text) / TYPING_SPEED, TYPING_MIN), TYPING_MAX)


def _progress(alpha: float, share: Share) -> float:
    """How much of ``share`` has passed at ``alpha`` (0 before it, 1 after)."""
    return min(max((alpha - share[0]) / max(share[1] - share[0], 1e-9), 0.0), 1.0)


def _view_scale(scene: NarratedScene) -> float:
    """Size of the camera's view as a share of the frame (less than 1 when it is zoomed in)."""
    return float(scene.camera.frame.width) / scene.frame_width


class Cursor(VMobject):
    """An arrow cursor, white with a black outline; ``tip`` is the point it is on."""

    def __init__(self, tip: np.ndarray) -> None:
        super().__init__(fill_color="#FFFFFF", fill_opacity=1.0, stroke_color="#000000", joint_type=LineJointType.ROUND)
        self.place(tip)

    def place(self, tip: np.ndarray, scale: float = 1.0) -> "Cursor":
        """Put the tip on ``tip``, drawn at ``scale`` of its size."""
        self.tip = np.array([tip[0], tip[1], 0.0])
        corners = np.pad(CURSOR_SHAPE * CURSOR_HEIGHT * scale, ((0, 0), (0, 1)))
        self.set_points_as_corners(corners + self.tip)
        return self.set_stroke(width=3.0 * scale)


class GlideCursor(Animation):
    """Moves ``cursor`` to ``end`` during ``glide`` and dips it, as a pressed button, during
    ``press``; a cursor that is not on screen yet fades in on its way."""

    def __init__(self, scene: NarratedScene, cursor: Cursor, end: np.ndarray, glide: Share, press: Share) -> None:
        super().__init__(cursor, introducer=True, rate_func=linear)
        self.scene, self.end, self.glide, self.press = scene, end, glide, press
        self.start, self.fades_in = cursor.tip, not scene.on_screen_parts(cursor)

    def create_starting_mobject(self) -> Mobject:
        """No copy (nothing here reads it)."""
        return Mobject()

    def interpolate_mobject(self, alpha: float) -> None:
        """The cursor at ``alpha`` of the run time, as large on screen whatever the zoom."""
        moved, pressed = _progress(alpha, self.glide), _progress(alpha, self.press)
        tip = self.start + (self.end - self.start) * smooth(moved)
        self.mobject.place(tip, _view_scale(self.scene) * (1 - 0.2 * np.sin(np.pi * pressed)))
        if self.fades_in:
            self.mobject.set_opacity(min(1.0, moved * 4))


class Ripple(Animation):
    """A ring that grows from ``point`` and fades during ``share``, with a click sound."""

    def __init__(self, scene: NarratedScene, ring: VMobject, point: np.ndarray, share: Share, sound: bool) -> None:
        super().__init__(ring, introducer=True, remover=True, rate_func=linear)
        self.scene, self.point, self.share, self.sound = scene, point, share, sound
        self._circle = Circle(radius=1.0).points.copy()

    def create_starting_mobject(self) -> Mobject:
        """No copy (nothing here reads it)."""
        return Mobject()

    def begin(self) -> None:
        """Place the click sound where the ring appears, now that the run time is known."""
        super().begin()
        if self.sound:
            self.scene.sfx("click", at=float(self.scene.renderer.time) + self.share[0] * self.run_time)

    def interpolate_mobject(self, alpha: float) -> None:
        """The ring (nothing outside its share of the run time)."""
        t = _progress(alpha, self.share)
        seen = 1 - t if t > 0 else 0.0
        scale = _view_scale(self.scene)
        self.mobject.points = self.point + self._circle * RIPPLE_RADIUS * scale * (0.25 + 0.75 * rush_from(t))
        self.mobject.set_stroke(width=5.0 * scale, opacity=seen).set_fill(opacity=0.35 * seen)


class TypedField(VGroup):
    """``words`` on one line in ``area`` of ``picture``: a ``cover`` in the field's own colour
    (it hides a placeholder), the ``text`` in a colour that reads on it, and the ``caret``."""

    def __init__(self, words: str, area: Region, picture: ImageMobject, theme: Any) -> None:
        self.reads_rtl = reads_right_to_left(words)
        inset = COVER_INSET * area.height
        color = _main_color(picture, area, theme.background)
        ink = text_color_on(color, theme=theme)
        self.cover = Rectangle(width=area.width - 2 * inset, height=area.height - 2 * inset, stroke_width=0, fill_color=color, fill_opacity=1.0)
        self.cover.move_to(area.center)
        capital = CAPITALS * area.height
        self.text = _line_text(_drawn(words), 48, ink, NORMAL, terms=False)
        self.text.scale(capital / float(styled(Text, theme, "H", 48, ink, NORMAL).height))
        # a capital's height at each side, less when the text needs the room; then smaller text
        margin = min(capital, max((area.width - self.text.width) / 2, SIDE_ROOM * area.width))
        if self.text.width > area.width - 2 * margin:
            fit = (area.width - 2 * margin) / self.text.width
            self.text.scale(fit)
            capital *= fit
        #: What is drawn, in order (a space is a dot of size 0).
        self.glyphs = [glyph for glyph in self.text.submobjects if glyph.width > 0]
        self.text.shift(UP * (area.center[1] - capital / 2 - _baseline(VGroup(*self.glyphs))))
        edge = RIGHT if self.reads_rtl else LEFT
        self.text.align_to([area.x1 - margin if self.reads_rtl else area.x0 + margin, 0, 0], edge)
        self.caret = Rectangle(width=0.12 * capital, height=1.6 * capital, stroke_width=0, fill_color=ink, fill_opacity=0.0)
        self.caret.move_to([self.text.get_edge_center(edge)[0], area.center[1], 0])
        super().__init__(self.cover, self.text, self.caret)


class TypeText(Animation):
    """Types a :class:`TypedField` during ``share``, glyph by glyph behind its caret, with the
    sound of keys. Text that runs from right to left fades in whole."""

    def __init__(self, scene: NarratedScene, field: TypedField, share: Share, sound: bool) -> None:
        super().__init__(field, introducer=True, rate_func=linear)
        self.scene, self.share, self.sound = scene, share, sound
        self._start = field.caret.get_x()

    def create_starting_mobject(self) -> Mobject:
        """No copy (nothing here reads it)."""
        return Mobject()

    def begin(self) -> None:
        """Place the sound of the keys, now that the run time is known."""
        super().begin()
        if self.sound:
            seconds = (self.share[1] - self.share[0]) * self.run_time
            self.scene.sfx("typing", at=float(self.scene.renderer.time) + self.share[0] * self.run_time, gain=TYPING_GAIN, duration=min(max(seconds, 0.2), 8.0))

    def interpolate_mobject(self, alpha: float) -> None:
        """What is typed at ``alpha`` of the run time."""
        field: TypedField = self.mobject
        t = _progress(alpha, self.share)
        begun = alpha >= self.share[0] - 1e-9
        field.cover.set_fill(opacity=1.0 if begun else 0.0)
        glyphs = field.glyphs
        typed = 0 if not begun else len(glyphs) if field.reads_rtl else int(np.ceil(t * len(glyphs) - 1e-9))
        for k, glyph in enumerate(glyphs):
            glyph.set_fill(opacity=(t if field.reads_rtl else 1.0) if k < typed else 0.0)
        if not field.reads_rtl:
            field.caret.set_x(glyphs[typed - 1].get_right()[0] + field.caret.width if typed else self._start)
        field.caret.set_fill(opacity=1.0 if begun and t < 1 else 0.0)


def _main_color(picture: ImageMobject, area: Region, behind: str) -> str:
    """The most common colour (hex) of ``area`` of ``picture``, drawn over ``behind``."""
    pixels = picture.pixel_array
    rows, columns = pixels.shape[:2]
    left, top = picture.get_left()[0], picture.get_top()[1]
    x0, x1 = (int((x - left) / picture.width * columns) for x in (area.x0, area.x1))
    y0, y1 = (int((top - y) / picture.height * rows) for y in (area.y1, area.y0))
    x0, y0 = min(max(x0, 0), columns - 1), min(max(y0, 0), rows - 1)
    part = pixels[y0 : max(y1, y0 + 1), x0 : max(x1, x0 + 1)].reshape(-1, 4).astype(float)
    alpha = part[:, 3:] / 255
    seen = part[:, :3] * alpha + 255 * np.array(ManimColor(behind).to_rgb()) * (1 - alpha)
    bins = (seen // 16).astype(int) @ [256, 16, 1]
    main = np.median(seen[bins == np.bincount(bins).argmax()], axis=0)
    return "#{:02X}{:02X}{:02X}".format(*np.rint(main).astype(int))
