"""The ``press`` beat action: a keyboard shortcut drawn as keycaps on any scene, each chord (keys
held together) dipping in turn with a click. Written against ``vidgen.api`` only, like project
actions."""

import difflib
import itertools
import logging
import re
import unicodedata
from typing import Any, Literal

import numpy as np

from vidgen.api import *

from .callout_action import _overlaps, label_avoid, label_bounds, view_region

log = logging.getLogger("vidgen.actions")

#: The named keys as their caps show them, with their other names (any letter case).
KEY_NAMES: dict[str, tuple[str, ...]] = {
    "Ctrl": ("Control",), "Cmd": ("Command",), "Option": (), "Alt": (), "Shift": (), "Win": (), "Super": (), "Fn": (),
    "Esc": ("Escape",), "Enter": ("Return",), "Tab": (), "Space": (), "Backspace": (), "Delete": (), "Insert": (), "Home": (), "End": (),
    "Page Up": (), "Page Down": (), "Caps Lock": (), "Print Screen": (), "+": ("Plus",),
    "←": ("Left", "LeftArrow", "ArrowLeft"), "↑": ("Up", "UpArrow", "ArrowUp"),
    "→": ("Right", "RightArrow", "ArrowRight"), "↓": ("Down", "DownArrow", "ArrowDown"),
    **{f"F{n}": () for n in range(1, 25)},
}
#: The names to write (``PageUp`` for ``Page Up``) and what their caps show, by lower-case name.
_WRITTEN = {
    name.lower(): (name, shown) for shown, others in KEY_NAMES.items() for name in (shown.replace(" ", ""), *others) if name.isalnum()
}
MAX_CHORDS, MAX_KEYS = 4, 5
EXAMPLE = "write `- press: Ctrl+Shift+P`, or `- press: Ctrl+K Ctrl+S` for one after the other"

#: Sizes in heights of a capital letter: the face of a cap, the room beside its text, the lip under
#: it, its corners, the space on each side of a plus, and between chords (across and down).
FACE, SIDE, LIP, CORNER, PLUS_GAP, CHORD_GAP, ROW_GAP = 2.4, 0.8, 0.3, 0.42, 0.35, 1.5, 0.7
#: Room (units) the panel leaves around the caps, and between them and the label.
PANEL_PAD, LABEL_GAP = 0.22, 0.2
#: Seconds: the caps rise in, the first chord dips, the time per chord, a chord's dip, and what the
#: chords leave of the run time.
RISE, FIRST_DIP, PER_CHORD, DIP, REST = 0.35, 0.42, 0.4, 0.36, 0.6
#: How far the caps rise (units), and how many places towards the middle of the frame are tried.
RISE_BY, STEPS = 0.3, 24


# ----- reading a shortcut ---------------------------------------------------------------------------


def parse_shortcut(text: str) -> tuple[tuple[str, ...], ...]:
    """The chords of ``text``, each the texts of its caps: ``"ctrl+k Ctrl+Plus"`` gives
    ``(("Ctrl", "K"), ("Ctrl", "+"))``. Raises :class:`VidgenError` for a key it does not know."""
    chords = re.sub(r"\s+\+\s+", "+", unicodedata.normalize("NFC", text).strip()).split()
    if not chords:
        raise VidgenError(f"which keys? {EXAMPLE}")
    parsed = [_chord(chord, chords[i + 1 : i + 2]) for i, chord in enumerate(chords)]
    if len(parsed) > MAX_CHORDS:
        raise VidgenError(f"{len(parsed)} chords, at most {MAX_CHORDS} (a space starts a new one; keys held together are joined with +)")
    return tuple(parsed)


def _chord(chord: str, following: list[str]) -> tuple[str, ...]:
    """The caps of one chord; ``following`` is the chord after it (for "Page Up")."""
    names = [*_split(chord[:-2]), "+"] if chord.endswith("++") and len(chord) > 2 else _split(chord)
    if "" in names:
        raise VidgenError(f"'{chord}': a key is missing beside a + (the plus key: Ctrl++ or Ctrl+Plus)")
    keys = [_cap_text(name) for name in names]
    if None in keys:
        name = names[keys.index(None)]
        raise VidgenError(_unknown(chord, name, _split(following[0])[0] if following and name == names[-1] else ""))
    if len(keys) > MAX_KEYS:
        raise VidgenError(f"'{chord}': {len(keys)} keys at once, at most {MAX_KEYS}")
    if len(set(keys)) < len(keys):
        raise VidgenError(f"'{chord}' has the same key twice; put a space between keys pressed one after the other")
    return tuple(key for key in keys if key is not None)


def _split(chord: str) -> list[str]:
    return ["+"] if chord == "+" else chord.split("+")


def _cap_text(name: str) -> str | None:
    """What the cap of key ``name`` shows (``None``: no such key)."""
    if len(name) == 1:
        capital = name.upper()
        return None if drawable_text(name)[1] else capital if len(capital) == 1 else name
    return _WRITTEN.get(name.lower(), ("", None))[1]


def _unknown(chord: str, name: str, following: str) -> str:
    """The message for the unknown key ``name`` of ``chord``."""
    joined = _WRITTEN.get((name + following).lower())
    if joined and following:
        return f"{joined[0]} is one word (not '{name} {following}'; a space starts another chord)"
    if "-" in name and all(part and _cap_text(part) for part in chord.replace("-", "+").split("+")):
        return f"unknown key '{name}'; did you mean {chord.replace('-', '+')}?"
    if len(parts := re.split("[,;]", name)) > 1 and all(_cap_text(part) for part in parts if part):
        return f"unknown key '{name}'; put only a space between chords (Ctrl+K Ctrl+S)"
    close = difflib.get_close_matches(name.lower(), list(_WRITTEN), n=1)
    hint = f"; did you mean {_WRITTEN[close[0]][0]}?" if close else ""
    return f"unknown key '{name}'{hint} (a key is one character, as in Ctrl+, or a name such as Ctrl, Cmd, Shift, Enter, Esc, PageUp, Left or F5)"


# ----- drawing ----------------------------------------------------------------------------------------


class Keycap(VGroup):
    """One key: its ``text`` on a ``face`` that stands on a darker ``lip`` (only what shows below
    the face: the rest would show through it while the cap fades)."""

    def __init__(self, key: str, size: float, capital: float, theme: Any) -> None:
        self.text = T(key, size, text_color_on("surface", theme=theme), BOLD, terms=False)
        width = max(FACE * capital, self.text.width + 2 * SIDE * capital)
        shape = {"width": width, "height": FACE * capital, "corner_radius": CORNER * capital, "stroke_color": theme.color("dim"), "stroke_width": 2.0}
        self.face = RoundedRectangle(**shape, fill_color=theme.color("surface"), fill_opacity=1.0)
        self.lip = Difference(self.face.copy().shift(DOWN * LIP * capital), self.face)
        self.lip.set_fill(mix_colors("dim", "surface", 0.45, theme=theme), opacity=1.0).set_stroke(theme.color("dim"), width=2.0)
        self.text.move_to(self.face)
        if not reads_right_to_left(key):   # every cap's text stands on one line, a comma or a "Q" too
            probe = T("H" + key, size, "text", BOLD, terms=False)
            self.text.shift(UP * (VGroup(*probe.submobjects[1:]).get_y() - probe.submobjects[0].get_y()))
        super().__init__(self.lip, self.face, self.text)
        self.travel, self.dipped = LIP * capital, 0.0

    def dip(self, amount: float) -> None:
        """Press the face down onto the lip (0: up, 1: all the way)."""
        VGroup(self.face, self.text).shift(DOWN * (amount - self.dipped) * self.travel)
        self.dipped = amount


class Keycaps(VGroup):
    """The caps of ``chords`` (``caps``, one list per chord) in a row, on more rows when the row
    would be too small to read within ``width``, with ``label`` under them, on a panel in the
    background colour. ``scale`` shrinks it all for a zoomed-in camera."""

    def __init__(self, chords: tuple[tuple[str, ...], ...], label: str, width: float, scale: float, theme: Any) -> None:
        size = float(theme.size("heading"))
        capital = float(T("H", size, weight=BOLD, terms=False).height)
        self.caps: list[list[Keycap]] = []
        groups = []
        for keys in chords:
            caps = [Keycap(key, size, capital, theme) for key in keys]
            parts: list[Mobject] = [caps[0]]
            for cap in caps[1:]:
                parts += [T("+", size * 0.8, "dim", BOLD, terms=False), cap]
            groups.append(VGroup(*parts).arrange(RIGHT, buff=PLUS_GAP * capital))
            self.caps.append(caps)
        gap, smallest = CHORD_GAP * capital, min(1.0, readable_size(theme.font) / size)
        for count in range(1, len(groups) + 1):
            rows, widest = _rows(groups, count, gap)
            shrink = min(1.0, width / widest)
            if shrink >= smallest:
                break
        else:
            log.warning("press: the keys %s do not fit the frame at the readable size; drawn smaller", " ".join("+".join(keys) for keys in chords))
        lines = VGroup(*[VGroup(*row).arrange(RIGHT, buff=gap) for row in rows]).arrange(DOWN, buff=ROW_GAP * capital)
        lines.scale(shrink)
        parts = [lines]
        if label.strip():
            parts.append(readable_text(" ".join(label.split()), Region(0, 0, width, frame_region().height * 0.2), size="caption", color="text", theme=theme, terms=False))
        content = VGroup(*parts).arrange(DOWN, buff=LABEL_GAP)
        panel = RoundedRectangle(width=content.width + 2 * PANEL_PAD, height=content.height + 2 * PANEL_PAD, corner_radius=0.2, stroke_width=0)
        panel.set_fill(theme.background, opacity=0.88).move_to(content)
        super().__init__(panel, *parts)
        for cap in self._all_caps():
            cap.travel *= shrink
        self.resize(scale)

    def _all_caps(self) -> list[Keycap]:
        return [cap for caps in self.caps for cap in caps]

    def resize(self, factor: float) -> None:
        """Scale everything, the lines and how far the caps go down too."""
        self.scale(factor)
        for cap in self._all_caps():
            cap.travel *= factor
            VGroup(cap.lip, cap.face).set_stroke(width=cap.face.get_stroke_width() * factor)

    def stay_in_view(self, scene: NarratedScene) -> None:
        """Keep the place and size they have in the camera's view when it moves (an updater)."""
        view, scale = view_region(scene)

        def follow(caps: Keycaps) -> None:
            nonlocal view, scale
            now, size = view_region(scene)
            if now != view:
                spot = now.center + (caps.get_center() - view.center) * size / scale
                caps.resize(size / scale)
                caps.move_to(spot)
                view, scale = now, size

        self.add_updater(follow)


def _rows(groups: list[VGroup], count: int, gap: float) -> tuple[list[list[VGroup]], float]:
    """``groups`` in order on ``count`` rows, broken where the widest row is shortest, and its width."""
    options = []
    for breaks in itertools.combinations(range(1, len(groups)), count - 1):
        ends = [0, *breaks, len(groups)]
        rows = [groups[i:j] for i, j in zip(ends, ends[1:])]
        options.append((rows, max(sum(g.width for g in row) + gap * (len(row) - 1) for row in rows)))
    return min(options, key=lambda option: option[1])


def shortcut_spot(mob: Mobject, bounds: Region, position: str, avoid: list[Region], margin: float = 0.0) -> Region:
    """Where ``mob`` goes: at ``position`` in ``bounds`` (its outer ``margin`` may stand outside);
    when it would cover boxes of ``avoid`` there, the nearest place towards the middle that covers
    none (or the fewest), at most half the height away."""
    place(mob, bounds.inset(-margin), fit="none", align=position)
    start = callout_area(mob)
    way = -float(np.sign(bounds.point(position)[1] - bounds.center[1]))
    shifts = [way * bounds.height / 2 * step / STEPS for step in range(STEPS + 1 if way else 1)]
    spots = [Region(start.x0, start.y0 + dy, start.x1, start.y1 + dy) for dy in shifts]
    return min(spots, key=lambda spot: sum(_overlaps(spot, box) for box in avoid))


class PressKeys(Fade):
    """The caps rise in, then each chord dips in turn, with a click."""

    def __init__(self, scene: NarratedScene, keycaps: Keycaps, sound: bool, scale: float) -> None:
        self.scene, self.sound = scene, sound
        self.seconds = REST + PER_CHORD * len(keycaps.caps)
        super().__init__(keycaps, shift=UP * RISE_BY * scale, rate_func=lambda alpha: smooth(min(1.0, alpha * self.seconds / RISE)), suspend_mobject_updating=False)

    def begin(self) -> None:
        """Place the clicks, now that the run time is known."""
        super().begin()
        for k in range(len(self.mobject.caps) if self.sound else 0):
            self.scene.sfx("click", at=float(self.scene.renderer.time) + (FIRST_DIP + PER_CHORD * k) / self.seconds * self.run_time)

    def interpolate_mobject(self, alpha: float) -> None:
        """The caps at ``alpha`` of the run time: a chord goes down fast, stays, and comes up."""
        super().interpolate_mobject(alpha)
        for k, caps in enumerate(self.mobject.caps):
            t = (alpha * self.seconds - FIRST_DIP - PER_CHORD * k) / DIP
            amount = smooth(min(1.0, max(0.0, t / 0.25))) - smooth(min(1.0, max(0.0, (t - 0.65) / 0.35)))
            for cap in caps:
                cap.dip(amount)


# ----- the action -------------------------------------------------------------------------------------


@action("press")
class Press(Action):
    """Show a keyboard shortcut as keycaps: `- press: Ctrl+Shift+P`. Keys held together are joined
    with `+`, chords pressed one after the other are separated by a space (`Ctrl+K Ctrl+S`); each
    chord dips in turn with a click. Works on every scene type. The caps go when the next beat
    starts (`until: <beat>`: when that beat starts; `keep: true`: they stay to the end of the scene)."""

    class Options(ActionOptions):
        label: TranslatableStr = ""
        """Short text under the keys (what they do)."""
        position: Literal["bottom", "top", "center", "left", "right", "bottom_left", "bottom_right", "top_left", "top_right"] = "bottom"
        """Where in the safe area; at the top or bottom the keys move towards the middle when they would cover text there."""
        sound: bool = True
        """false: no click."""
        keep: bool = False
        """Stay until the scene ends instead of going when the next beat starts."""

    run_time = 1.0
    reversible = True
    needs_target = False
    scene_targets = False
    number_target = True
    until_next_beat = True
    after_camera = True

    def problems(self) -> list[tuple[str, str]]:
        """One shortcut, of known keys; ``keep`` and ``until`` contradict each other."""
        found: list[tuple[str, str]] = []
        shortcuts = self.config.targets()
        if len(shortcuts) != 1:
            found.append(("target", f"{'one shortcut per press action' if shortcuts else 'which keys?'}: {EXAMPLE}"))
        else:
            try:
                parse_shortcut(shortcuts[0])
            except VidgenError as exc:
                found.append(("target", str(exc)))
        if self.options.keep and self.config.until is not None:
            found.append(("keep", "keep: stays to the scene's end, until: goes at a beat; give one of them"))
        return found

    def default_until(self, later: Any) -> str | None:
        """The next beat, unless ``keep``."""
        return None if self.options.keep else super().default_until(later)

    def alters(self, scene: NarratedScene) -> list[Mobject]:
        """The camera's frame, which it is placed in: of two shortcuts due together the second waits
        for the first and takes its place."""
        frame = getattr(scene.camera, "frame", None)
        return [frame] if frame is not None else []

    def run_time_for(self, scene: NarratedScene, targets: list[Target]) -> float | None:
        """The time of its chords."""
        return REST + PER_CHORD * len(self._chords())

    def _chords(self) -> tuple[tuple[str, ...], ...]:
        return parse_shortcut(self.config.targets()[0])

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Build the caps for the current camera view and press them; earlier caps in their place go."""
        view, scale = view_region(scene)
        bounds = label_bounds(scene, view, scale)
        self.made = Keycaps(self._chords(), self.options.label, bounds.width / scale, scale, scene.theme)
        earlier = [(m, callout_area(m)) for m in scene.mobjects if isinstance(m, Keycaps)]
        avoid = [box for box in label_avoid(scene, view, scale, [], None) if not any(_overlaps(box, area) for _, area in earlier)]
        spot = shortcut_spot(self.made, bounds, self.options.position, avoid, PANEL_PAD * scale)
        self.made.move_to(spot.center)
        self.made.set_z_index(max((m.z_index for m in scene.get_mobject_family_members()), default=0) + 2)
        self.made.stay_in_view(scene)
        keys = PressKeys(scene, self.made, self.options.sound, scale)
        replaced = [fade_out(caps, rate_func=lambda alpha: keys.rate_func(min(1.0, 2 * alpha))) for caps, area in earlier if _overlaps(spot, area)]
        return [*replaced, keys]

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """Fade the caps out."""
        made = getattr(self, "made", None)
        return [fade_out(part, suspend_mobject_updating=False) for part in scene.on_screen_parts(made)] if made is not None else []
