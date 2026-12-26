"""Built-in overlay: ``cutaways`` — a photo or muted clip over the whole frame for a moment, while
the scene under it runs on."""

import logging
import math
from collections.abc import Hashable, Sequence
from functools import cached_property
from typing import Annotated, Any, Literal, NamedTuple

import numpy as np
from PIL import Image as PILImage

from vidgen.api import *
from vidgen.videoplan import VideoPlan

from .image import check_pixel_picture
from .overlays import moment_in_scene, scene_at, scene_at_problem, title_area
from .pixel_pictures import stretch_over
from .video_clip import check_clip

log = logging.getLogger("vidgen.scenes.cutaways")

#: Seconds an ``enter: fade`` takes to come in, and to go.
FADE = 0.3
#: How much larger a ``motion: push`` picture is at its end than at its start.
PUSH = 1.08
#: A clip may end this many seconds before its cutaway: its last frame holds.
HOLD = 0.25
#: Two times this close (seconds) are the same moment.
SAME = 1e-6
#: The caption's width at most, as a share of the safe area's (9:16: its whole width), and the
#: room (units) between its text and its plate's edge.
CAPTION_WIDTH = 0.6
CAPTION_PAD = (0.25, 0.15)


class Cutaway(SceneParams):
    """A cutaway: which picture or clip, from when to when."""

    path: str = Field(min_length=1)
    """Picture (.jpg, .png, .webp..., not an .svg) or video file relative to the project; a clip's sound is not played."""
    at: float | str
    """When it covers the scene: seconds after the scene's start, a beat id of the scene (its start), or a word its narration says ("@drought", "prices_b2@port#2", "@port-0.2s")."""
    seconds: float | None = Field(None, gt=0)
    """How long it stays (or give until)."""
    until: float | str | None = None
    """When the scene comes back, written like at; instead of seconds."""
    start: float = Field(0.0, ge=0)
    """Clips only: where in the file it starts playing, in seconds."""
    focus: tuple[Annotated[float, Field(ge=0, le=1)], Annotated[float, Field(ge=0, le=1)]] = (0.5, 0.5)
    """[x, y] in 0-1 (0,0 = top left): the point kept in view where the frame cuts the picture, and the one a push moves in on."""
    caption: TranslatableStr = ""
    """A short text at the bottom left (a place and a year, a credit)."""
    motion: Literal["push", "none"] = "push"
    """Pictures only: push (a slow zoom in to 1.08 times) or none (still)."""
    enter: Literal["cut", "fade"] = "cut"
    """cut, or fade: 0.3 s in, and 0.3 s out."""

    @property
    def is_clip(self) -> bool:
        """Whether it plays a video file."""
        return self.path.lower().endswith(CLIP_SUFFIXES)

    @field_validator("at")
    @classmethod
    def _at(cls, value: float | str) -> float | str:
        return scene_at(value)

    @field_validator("until")
    @classmethod
    def _until(cls, value: float | str | None) -> float | str | None:
        return None if value is None else scene_at(value, "until")

    @model_validator(mode="after")
    def _one_end(self) -> "Cutaway":
        if (self.seconds is None) == (self.until is None):
            raise ValueError("give seconds (how long it stays) or until (when the scene comes back)" + (", not both" if self.seconds is not None else ""))
        if self.start > 0 and not self.is_clip:
            raise ValueError("start: where a clip starts playing; a picture has none")
        if self.is_clip and self.motion == "push" and "motion" in self.model_fields_set:
            raise ValueError("motion: push zooms in on a picture; a clip moves by itself")
        return self


class Shown(NamedTuple):
    """Item ``index`` of the list, on screen from ``start`` to ``end`` (seconds from the scene's
    start, not after its end)."""

    index: int
    start: float
    end: float


class Source(NamedTuple):
    """What an item is drawn from: its open clip, or its picture filling the frame (ready to be
    pushed in on) and the point of it the push moves in on, as fractions."""

    index: int
    picture: PILImage.Image | ClipReader
    focus: tuple[float, float]


def push_box(focus: tuple[float, float], scale: float) -> tuple[float, float, float, float]:
    """The part ``(left, top, right, bottom)`` (fractions) of a picture that fills the frame when it
    is ``scale`` times as large and its point ``focus`` stays where it was."""
    left, top = focus[0] * (1 - 1 / scale), focus[1] * (1 - 1 / scale)
    return left, top, left + 1 / scale, top + 1 / scale


def _anchor_problems(project: Any, scene_id: str, item: Cutaway) -> list[str]:
    """What is wrong with the beats and words the item's ``at`` and ``until`` name."""
    found = [scene_at_problem(project, scene_id, item.at), scene_at_problem(project, scene_id, item.until, "until") if item.until is not None else None]
    return [problem for problem in found if problem is not None]


def _shown(plan: VideoPlan, scene_id: str, index: int, item: Cutaway) -> Shown:
    """When the item is planned to be on screen, its end not cut to the scene's."""
    start = moment_in_scene(plan, scene_id, item.at)
    return Shown(index, start, start + item.seconds if item.seconds is not None else moment_in_scene(plan, scene_id, item.until or 0.0))


def _time_problems(project: Any, scene_id: str, items: Sequence[tuple[int, Cutaway]]) -> list[str]:
    """What is wrong with the planned times of ``items`` (each with its place in the list): outside
    the scene, longer than the clip, two at once."""
    try:
        plan = VideoPlan(project, project.render_format(False).fps)
        slot = plan.scene(scene_id)
    except VidgenError:   # an unreadable MP3 (say) is a problem of its own
        return []
    length = slot.cut - slot.start
    voiced = all((project.audio_dir / f"{beat.id}.mp3").is_file() for beat in slot.beats)
    note = "" if voiced else " (estimated: no narration yet)"
    problems, timed = [], []
    for index, item in items:
        shown = _shown(plan, scene_id, index, item)
        where = f"items[{index}]"
        if shown.start >= length - SAME:
            problems.append(f"{where}.at: {item.at} is {shown.start:.1f} s into scene '{scene_id}', which lasts {length:.1f} s{note}")
            continue
        if shown.end <= shown.start + SAME:
            problems.append(f"{where}.until: {item.until} ({shown.end:.1f} s) is not after at: {item.at} ({shown.start:.1f} s){note}")
            continue
        shown = shown._replace(end=min(shown.end, length))
        timed.append(shown)
        if item.is_clip:
            problems += [f"{where}.{problem}{note}" for problem in _clip_problems(project, item, shown.end - shown.start)]
    timed.sort(key=lambda shown: shown.start)
    for before, after in zip(timed, timed[1:]):
        if after.start < before.end - SAME:
            one, other = (f"items[{s.index}] ({s.start:.1f}-{s.end:.1f} s)" for s in (before, after))
            problems.append(f"items[{after.index}]: two cutaways at once: {other} starts before {one} ends{note}")
    return problems


def _clip_problems(project: Any, item: Cutaway, seconds: float) -> list[str]:
    """What is wrong with the clip's length for a cutaway of ``seconds``."""
    try:
        length = probe_clip(project.root / item.path).duration
    except VidgenError:   # reported as a problem of the path
        return []
    if item.start >= length:
        return [f"start: {item.path} is only {length:.1f} s long"]
    if seconds > length - item.start + HOLD:
        return [f"path: {item.path} has {length - item.start:.1f} s left from start: {item.start:g}, but the cutaway lasts {seconds:.1f} s; "
                "make it shorter, start the clip earlier or use a longer one"]
    return []


@overlay("cutaways")
class Cutaways(Overlay):
    """Photos and muted clips over the whole frame, each for a moment of a scene (B-roll): the
    narration names a drought, the viewer sees one, and the scene is back where it has got to.

    It belongs to one scene, which runs on unseen. Captions, a hook, a HUD, lower thirds, a
    progress bar, a watermark and a picture in picture stay on top.
    """

    yields = True
    layer = -1   # over side pictures and side notes, under every other overlay
    pieces = 2   # the picture, its caption
    redrawn_pieces = (0,)
    covers_frame = True

    class Options(OverlayOptions):
        items: list[Cutaway] = Field(min_length=1, max_length=20)
        """One to twenty cutaways: {path, at, seconds or until, focus, caption, ...}, one at a time."""

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """The files can be read, and in its scene every item has its time, one at a time."""
        problems: list[str] = []
        usable = []
        for index, item in enumerate(options.items):
            field = f"items[{index}].path"
            problems += check_clip(project, item.path, field) if item.is_clip else check_pixel_picture(project, item.path, field, "this overlay")
            if len(scenes) == 1:
                missing = _anchor_problems(project, scenes[0], item)
                if not missing:
                    usable.append((index, item))
                elif project.config.cut is None:   # a cut may leave out the beat: the item goes with it
                    problems += [f"items[{index}].{problem}" for problem in missing]
        if len(scenes) > 1:
            return [*problems, f"cutaways belong to one scene, and this overlay is drawn on {len(scenes)}: write them under that scene's overlays:"]
        return problems + (_time_problems(project, scenes[0], usable) if scenes else [])

    @cached_property
    def _spans(self) -> list[Shown]:
        """When each item is on screen, in order of time; without those a cut left no moment for.
        One that reaches the next scene's start stays while a transition takes the scene away."""
        project, slot = self.context.project, self.context.scene
        length = slot.cut - slot.start
        spans = []
        for index, item in enumerate(self.options.items):
            missing = _anchor_problems(project, slot.id, item)
            if missing:
                log.warning("scene '%s': cutaway %s is left out: %s", slot.id, item.path, missing[0])
                continue
            shown = _shown(self.context.plan, slot.id, index, item)
            if shown.start < min(shown.end, length):
                spans.append(shown._replace(end=slot.duration) if shown.end >= length - SAME else shown)
        return sorted(spans, key=lambda shown: shown.start)

    def _fades(self, shown: Shown) -> tuple[float, float]:
        """Seconds the item takes to come in and to go: at most a third of its time each, and
        none at the scene's end, where the next scene follows."""
        if self.options.items[shown.index].enter == "cut":
            return 0.0, 0.0
        slot = self.context.scene
        fade = min(FADE, (shown.end - shown.start) / 3)
        return fade, 0.0 if shown.end >= slot.cut - slot.start - SAME else fade

    @property
    def reserves(self) -> bool:
        """Never: a scene cannot be laid out clear of the whole frame."""
        return False

    def window(self) -> tuple[float, float]:
        """From the first cutaway's start to the last one's end; empty without any."""
        start = self.context.scene.start
        if not self._spans:
            return start, start
        return start + self._spans[0].start, start + max(shown.end for shown in self._spans)

    def hidden_spans(self) -> list[tuple[float, float]]:
        """When the scene cannot be seen at all: every cutaway without its fades."""
        spans = []
        for shown in self._spans:
            enter, leave = self._fades(shown)
            spans.append((shown.start + enter, shown.end - leave))
        return spans

    def build(self) -> Mobject:
        self._source: Source | None = None
        picture = ImageMobject(np.zeros((1, 1, 4), dtype=np.uint8))
        stretch_over(picture, Rectangle(width=config.frame_width, height=config.frame_height))
        return Group(picture, VGroup(*(self._caption(item.caption) for item in self.options.items)))

    def _caption(self, text: str) -> VGroup:
        """``text`` on a plate at the bottom left of the safe area, above bottom captions; empty without text."""
        if not text:
            return VGroup()
        area = title_area(self.context.project)
        pad_x, pad_y = CAPTION_PAD
        width = area.width * (1.0 if orientation() == "portrait" else CAPTION_WIDTH) - 2 * pad_x
        words = readable_text(text, Region(0, 0, width, 1.6), size="caption", align="left")
        plate = Rectangle(width=words.width + 2 * pad_x, height=words.height + 2 * pad_y).move_to(words)
        plate.set_fill(resolve_color("surface"), opacity=0.92).set_stroke(width=0)
        group = VGroup(plate, words)
        place(group, area, fit="none", align="bottom_left")
        free = self.clear_area(area, group)
        if free is not area:
            place(group, free, fit="none", align="bottom_left")
        return group

    def state(self, t: float) -> Hashable | None:
        """The item on screen, how far it has got (a clip's time in its file, a picture's push from
        0 to 1) and its opacity; the item and opacity of its caption."""
        seconds = t - self.context.scene.start
        shown = next((s for s in reversed(self._spans) if s.start <= seconds + SAME and seconds < s.end - SAME), None)
        if shown is None:
            return None
        opacity = round(self.transition(seconds, shown.start, shown.end, *self._fades(shown)), 3)
        if opacity <= 0:
            return None
        item = self.options.items[shown.index]
        played = max(seconds - shown.start, 0.0)
        if item.is_clip:
            moment = ClipTiming(item.start, self._clips[shown.index].duration).source_time(played)
        else:
            moment = played / (shown.end - shown.start) if item.motion == "push" else 0.0
        return (shown.index, round(moment, 6), opacity), (shown.index, opacity) if item.caption else None

    def frame_pixels(self, piece: int, state: Hashable) -> np.ndarray | None:
        """The picture at the frame's size, drawn without Manim's cameras."""
        if piece != 0:
            return None
        index, moment, opacity = state   # type: ignore[misc]
        picture = self._pixels(index, moment)
        pixels = np.empty((*picture.shape[:2], 4), dtype=np.uint8)
        pixels[..., :3] = picture
        pixels[..., 3] = round(opacity * 255)
        return pixels

    def pose_piece(self, mobject: Mobject, index: int, state: Hashable) -> Mobject:
        if index == 0:
            picture = mobject.submobjects[0].copy()
            picture.pixel_array = self.frame_pixels(0, state)
            return picture
        item, opacity = state   # type: ignore[misc]
        caption = mobject.submobjects[1].submobjects[item]
        return caption if opacity >= 1 else with_opacity(caption, opacity)

    def settled(self, state: Hashable) -> bool:
        """Not fading."""
        return float(state[0][2]) >= 1   # type: ignore[index]

    def close(self) -> None:
        """Release the open file."""
        if self._source is not None and isinstance(self._source.picture, ClipReader):
            self._source.picture.close()
        self._source = None

    # ----- pixels ------------------------------------------------------------------------------

    @cached_property
    def _clips(self) -> dict[int, ClipInfo]:
        """What is known about the clip of each item that plays one."""
        return {k: probe_clip(self.context.project.asset(item.path)) for k, item in enumerate(self.options.items) if item.is_clip}

    def _open(self, index: int) -> Source:
        """The item's clip or picture, opened when it is first shown; only one is kept."""
        if self._source is None or self._source.index != index:
            self.close()
            self._source = self._opened(index)
        return self._source

    def _opened(self, index: int) -> Source:
        from vidgen.pictures import crop_to_fill, open_upright

        item = self.options.items[index]
        path = self.context.project.asset(item.path)
        width, height = int(config.pixel_width), int(config.pixel_height)
        if item.is_clip:
            return Source(index, ClipReader(path, (width, height), cover_crop(self._clips[index].aspect, width / height, item.focus)), item.focus)
        photo = open_upright(path).convert("RGBA")
        x, y, w, h = cover_crop(photo.width / photo.height, width / height, item.focus)
        largest = PUSH if item.motion == "push" else 1.0   # so that the end of a push is not enlarged
        filling = crop_to_fill(photo, math.ceil(width * largest), math.ceil(height * largest), item.focus)
        return Source(index, PILImage.fromarray(_on_background(np.asarray(filling))), ((item.focus[0] - x) / w, (item.focus[1] - y) / h))

    def _pixels(self, index: int, moment: float) -> np.ndarray:
        """The item's picture at ``moment`` (see :meth:`state`): the frame's pixels, RGB."""
        picture, focus = self._open(index)[1:]
        if isinstance(picture, ClipReader):
            return _on_background(picture.frame(moment))
        if self.options.items[index].motion == "none":
            return np.asarray(picture)
        left, top, right, bottom = push_box(focus, 1 + (PUSH - 1) * moment)
        box = left * picture.width, top * picture.height, right * picture.width, bottom * picture.height
        return np.asarray(picture.resize((int(config.pixel_width), int(config.pixel_height)), PILImage.Resampling.BICUBIC, box=box))


def _on_background(pixels: np.ndarray) -> np.ndarray:
    """RGBA ``pixels`` as RGB, what is transparent in them showing the theme's background."""
    if pixels[..., 3].min() == 255:
        return pixels[..., :3]
    behind = PILImage.new("RGBA", (pixels.shape[1], pixels.shape[0]), current_theme().background)
    return np.asarray(PILImage.alpha_composite(behind, PILImage.fromarray(pixels)).convert("RGB"))
