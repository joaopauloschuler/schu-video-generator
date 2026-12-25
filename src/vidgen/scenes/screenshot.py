"""``screenshot``: a picture of an app or a web page, optionally in a browser / window / phone
frame, with callouts (boxes, circles, arrows with labels, magnified insets, a spotlight) revealed
step by step, and an optional camera move onto a step's callouts. A step can also use the app: a
mouse cursor clicks a point, the next picture appears, text is typed into a field.

Callout areas are ``[x, y, w, h]`` (or ``[x, y]`` for a point) from the image's top-left corner,
as fractions 0–1 of the image (``units: fraction``) or in the image's pixels (``units: px``).
The callouts are drawn by the public helpers of ``vidgen.api`` (``callout_box``, ...).
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar, Literal

import numpy as np

from vidgen.api import *

from .actions import MoveCamera
from .image import check_picture, check_pixel_picture, is_vector, load_image
from .pie import window as during
from .pointer import RIPPLE_RADIUS, Cursor, GlideCursor, Ripple, Share, TypedField, TypeText, typing_seconds

log = logging.getLogger("vidgen.scenes")

CalloutKind = Literal["box", "circle", "arrow", "magnifier", "spotlight"]
KINDS: tuple[str, ...] = ("box", "circle", "arrow", "magnifier", "spotlight")
#: Kinds that need a rectangle ([x, y, w, h]); box, circle and arrow also take a point.
NEED_SIZE = ("magnifier", "spotlight")
#: Opacity of the marks of earlier steps with ``previous: dim``.
DIMMED = 0.35
#: Seconds of the parts of a step that uses the app (typing: ``typing_seconds``), and of the
#: earlier callouts' fading out, beside the first part.
PART_SECONDS = {"camera": 0.8, "glide": 0.6, "click": 0.4, "picture": 0.5, "callouts": 1.0}
LEAVE_SECONDS = 0.4
#: Longest run time of the other steps, and the share of its slot of the beat a step may take: in
#: a scene of callouts, and in one with steps that use the app.
CALLOUTS_CAP, CALLOUTS_FRACTION, APP_FRACTION = 1.5, 0.6, 0.9
#: How much the pictures of a scene may differ in aspect ratio.
ASPECT_TOLERANCE = 0.01
#: Gap between the title and the picture.
TITLE_GAP = 0.45
#: Gap between the picture and its caption.
CAPTION_GAP = 0.3


class CalloutSpec(SceneParams):
    """A callout: ``{kind, area, label, ...}``, or the shorthand ``{box: [x, y, w, h], label: ...}``
    (the kind as the key of the area)."""

    kind: CalloutKind
    """box (frame around the area), circle (ellipse around it), arrow (a label pointing at it), magnifier (an enlarged inset of it), spotlight (everything else dimmed)."""
    area: list[float]
    """[x, y, w, h] from the image's top-left corner (fractions 0-1 of the image, or pixels with units: px), or [x, y] for a point (box, circle and arrow)."""
    label: TranslatableStr = ""
    """Short text on a plate in the callout's colour (beside the mark, or at the arrow's tail)."""
    color: ThemeColor | None = None
    """Colour of the mark and the label plate; default: the scene's color."""
    side: Literal["auto", "top", "bottom", "left", "right"] = "auto"
    """Where the label (or the magnifier's inset) goes relative to the area; auto: where there is room."""
    curved: bool = False
    """arrow: a curved arrow instead of a straight one."""
    zoom: float = Field(default=2.0, gt=1.0, le=8.0)
    """magnifier: how much larger the inset shows the area (less when it would not fit)."""

    @model_validator(mode="before")
    @classmethod
    def _shorthand(cls, data: Any) -> Any:
        if isinstance(data, dict) and "kind" not in data:
            keys = [k for k in data if k in KINDS]
            if len(keys) == 1:
                rest = {k: v for k, v in data.items() if k != keys[0]}
                return {"kind": keys[0], "area": data[keys[0]], **rest}
        return data

    @model_validator(mode="after")
    def _check(self) -> "CalloutSpec":
        if len(self.area) not in (2, 4):
            raise ValueError(f"area is [x, y, w, h] or [x, y], got {len(self.area)} numbers")
        if any(v < 0 for v in self.area):
            raise ValueError("area: coordinates cannot be negative")
        if len(self.area) == 4 and (self.area[2] <= 0 or self.area[3] <= 0):
            raise ValueError("area: the width and height must be more than 0")
        if self.kind in NEED_SIZE and len(self.area) != 4:
            raise ValueError(f"a {self.kind} needs an area with a size: [x, y, w, h]")
        if self.curved and self.kind != "arrow":
            raise ValueError("curved: only arrows can be curved")
        if "zoom" in self.model_fields_set and self.kind != "magnifier":
            raise ValueError("zoom: only for a magnifier")
        return self

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """The shorthand ``{KIND: area, ...}`` is also a callout (JSON Schema ``anyOf``)."""
        full = handler(core_schema)
        obj = handler.resolve_ref_schema(full)
        props = {k: v for k, v in obj["properties"].items() if k not in ("kind", "area")}
        shorts = [
            {"type": "object", "properties": {kind: obj["properties"]["area"], **props}, "required": [kind], "additionalProperties": False}
            for kind in KINDS
        ]
        return {"anyOf": [full, *shorts]}


class CalloutStep(SceneParams):
    """A step: ``{callouts, focus, previous}``, or just its callouts (a list), or one callout."""

    also_accepts = (list, CalloutSpec)
    text_shorthand = {list: ("field", "callouts"), dict: ("model", CalloutSpec)}
    #: The keys a step type adds; a callout as its own step cannot stand beside them.
    own_keys: ClassVar[tuple[str, ...]] = ()

    callouts: list[CalloutSpec] = []
    """The callouts this step draws (in order; a spotlight is drawn under the others)."""
    focus: bool | float | None = None
    """Move the camera in on this step's callout areas (labels stay readable: they are built for the zoom); a number is the magnification (more than 1, up to 4), true: as close as fits, up to focus_scale. Default: true in a vertical frame for a landscape picture (it would be a thin strip), else false."""
    previous: Literal["fade", "dim", "keep"] | None = None
    """What happens to the callouts of earlier steps when this one starts; default: the scene's previous."""

    @model_validator(mode="before")
    @classmethod
    def _from_callouts(cls, data: Any) -> Any:
        if isinstance(data, list):
            return {"callouts": data}
        kind = next((k for k in data if k in KINDS or k == "kind"), None) if isinstance(data, dict) else None
        if kind is not None and any(k in data for k in cls.own_keys):
            keys = [f"{k}:" for k in cls.own_keys]
            raise ValueError(f"{kind}: a step with {', '.join(keys[:-1])} or {keys[-1]} takes its callouts under callouts: (callouts: [{{...}}])")
        if kind is not None and "callouts" not in data:
            return {"callouts": [data]}
        return data

    @field_validator("focus")
    @classmethod
    def _check_focus(cls, value: bool | float | None) -> bool | float | None:
        if value is not None and not isinstance(value, bool) and not 1 < value <= 4:
            raise ValueError("a focus magnification is more than 1 and at most 4 (or true: as close as fits)")
        return value

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A list of callouts, or one callout, is also a step (JSON Schema ``anyOf``)."""
        full = handler(core_schema)
        callouts = handler.resolve_ref_schema(full)["properties"]["callouts"]
        return {"anyOf": [full, {"type": "array", "items": callouts["items"]}, callouts["items"]]}

    def places(self) -> list[tuple[str, list[float]]]:
        """The areas and points of the step besides its callouts, each with its key."""
        return []

    @property
    def uses_app(self) -> bool:
        """Whether the step does something in the app before its callouts are drawn."""
        return False

    def areas(self) -> list[tuple[str, list[float]]]:
        """Every area and point of the step, each with where it is written in the step."""
        return [(f"callouts[{j}].area", c.area) for j, c in enumerate(self.callouts)] + self.places()


class ScreenshotStep(CalloutStep):
    """A step: ``{path, click, type, at, callouts, focus, previous}``, or just its callouts (a
    list), or one callout."""

    own_keys: ClassVar[tuple[str, ...]] = ("path", "click", "type", "at")

    click: list[float] | None = Field(default=None, min_length=2, max_length=2)
    """[x, y]: a mouse cursor glides to this point of the picture and clicks (a ripple and a click sound)."""
    path: str | None = None
    """Another picture of the app, shown from this step on (after the click, if there is one): the same shape as the first. The callouts and typed text of earlier steps leave."""
    type: TranslatableStr = ""
    """Text typed into the field at at: (after the click and the new picture), on one line; it stays until the next path."""
    at: list[float] | None = Field(default=None, min_length=4, max_length=4)
    """[x, y, w, h] of the field that type: is typed into: the inside of the field, without its icon."""

    @model_validator(mode="after")
    def _check_step(self) -> SceneParams:
        for key, area in self.places():
            if any(v < 0 for v in area):
                raise ValueError(f"{key}: coordinates cannot be negative")
        if self.at is not None and (self.at[2] <= 0 or self.at[3] <= 0):
            raise ValueError("at: the width and height must be more than 0")
        if self.at is not None and not self.type.strip():
            raise ValueError("at: is the field of type:, the text to type into it")
        if self.type and self.at is None:
            raise ValueError("type: needs at:, the field [x, y, w, h] the text is typed into")
        return self

    def places(self) -> list[tuple[str, list[float]]]:
        """The point clicked and the field typed into."""
        return [(key, area) for key, area in (("click", self.click), ("at", self.at)) if area is not None]

    @property
    def uses_app(self) -> bool:
        """Whether the step clicks, changes the picture or types."""
        return self.path is not None or bool(self.places())


def areas_outside(steps: Sequence[CalloutStep], size: tuple[int, int], word: str) -> list[str]:
    """What is wrong with areas in pixels of ``steps`` that pass the edge of a picture of ``size``."""
    return [
        f"steps[{k}].{where}: {a} is not inside the {word} ({size[0]} x {size[1]} px)"
        for k, step in enumerate(steps) for where, a in step.areas()
        if a[0] > size[0] or a[1] > size[1] or (len(a) == 4 and (a[0] + a[2] > size[0] or a[1] + a[3] > size[1]))
    ]


def chrome_sizes(kind: str, width: float, bar: float) -> tuple[float, float, float, float]:
    """Space a frame adds around a picture ``width`` wide: (left/right, top, bottom, corner radius)."""
    if kind == "phone":
        return 0.05 * width, 0.12 * width, 0.1 * width, 0.1 * width
    if kind in ("browser", "window"):
        return 0.0, bar, 0.0, 0.1
    return 0.0, 0.0, 0.0, 0.0


def screenshot_problems(project: Any, params: Any) -> list[str]:
    """What is wrong with a screenshot's file (an SVG has no pixels to mark) and its ``redact``, and
    with the pictures of its steps (their areas are those of the first picture)."""
    if is_vector(params.path):
        return [f"path: {params.path} is an .svg, and screenshot marks areas of pixels; save it as a PNG (or show it with an image scene)"]
    problems = check_picture(project, params)
    later = [(f"steps[{k}].path", step.path) for k, step in enumerate(params.steps) if step.path is not None]
    for field, path in [("path", params.path), *later] if later and not problems else []:
        problems += check_pixel_picture(project, path, field, "screenshot")
    if problems or not later:
        return problems
    from vidgen.pictures import open_upright

    sizes = {}
    for field, path in [("path", params.path), *later]:
        try:
            sizes[field] = open_upright(project.root / path).size
        except (OSError, SyntaxError) as exc:   # a file that ends too early, for one
            problems.append(f"{field}: cannot read the picture {path}: {exc}")
    if problems:
        return problems
    width, height = sizes["path"]
    for field, path in later:
        w, h = sizes[field]
        if params.units == "px" and (w, h) != (width, height):
            problems.append(f"{field}: {path} is {w} x {h} px and the first picture {width} x {height} px; with units: px they must have the same size")
        elif abs((w / h) / (width / height) - 1) > ASPECT_TOLERANCE:
            problems.append(f"{field}: {path} ({w} x {h} px) has another shape than the first picture ({width} x {height} px); take both at the same window size")
    return problems


@scene("screenshot")
class Screenshot(NarratedScene):
    """Beat 1 shows the picture (in its frame) and then step 1's callouts; step *i* (an entry
    of ``steps``) draws its callouts at beat *i*, after the earlier steps' callouts fade
    (``previous: fade``), dim (``dim``: marks faint, labels gone) or stay (``keep``). A step
    with ``focus`` moves the camera in on its callouts' areas (the next step without it moves
    back). More steps than beats are spread evenly; extra beats hold.

    A step can also use the app, before its callouts are drawn: a mouse cursor glides to ``click``
    and clicks, the picture changes to ``path``, and ``type`` is typed into the field ``at``. Such
    a step takes the time its parts need, less when its beat is shorter.

    Action targets: ``title``, ``image`` (the picture with its frame), ``caption``,
    ``callout<N>`` (numbered over all steps), ``callout:<label>``, ``step<N>`` (a step's callouts
    and typed text; revealing it plays the step), ``cursor`` (when a step clicks).
    """

    outro = 0.5
    target_patterns = ("title", "image", "caption", "callout<N>", "callout:<label>", "step<N>", "cursor")
    #: Target name of the picture (with its frame).
    picture_name: ClassVar[str] = "image"
    #: The caption under the picture (with its plate in ``video_clip``), set by ``construct``.
    _caption: Mobject | None = None
    #: The pictures of later steps, by the step that brings them, and the fields typed into.
    _later: Mapping[int, ImageMobject] = {}
    _fields: Mapping[int, TypedField] = {}
    #: The mouse cursor, when a step clicks.
    _cursor: Cursor | None = None
    #: The step whose picture is on screen (-1: the first picture).
    _shown_picture = -1

    class Params(SceneParams):
        path: str
        """Image file relative to the project folder, e.g. assets/app.png (not an .svg)."""
        title: TranslatableStr = ""
        """Heading above the picture."""
        caption: TranslatableStr = ""
        """Line under the picture."""
        caption_size: ThemeSize = "caption"
        """Caption text size."""
        caption_color: ThemeColor = "text"
        """Caption colour."""
        steps: list[ScreenshotStep] = []
        """Step i at beat i: a list of callouts, one callout, or {click, path, type, at, callouts, focus, previous}: click a point, change to another picture, type into a field, then draw the callouts."""
        frame: Literal["none", "browser", "window", "phone"] = "none"
        """Draw the picture in a frame: browser (title bar with an address field), window (title bar), phone (rounded body), or none."""
        url: str = ""
        """browser: the text of the address field."""
        units: Literal["fraction", "px"] = "fraction"
        """Callout and redact areas in fractions of the image (0-1) or in its pixels."""
        redact: list[Redaction] = []
        """Areas to hide in the picture's pixels, whatever is drawn from it: [x, y, w, h], or {area, style: solid | pixelate}."""
        color: ThemeColor = "highlight"
        """Default colour of the callouts and their label plates."""
        label_size: ThemeSize = "caption"
        """Size of the callout labels (never below the readable size)."""
        previous: Literal["fade", "dim", "keep"] = "fade"
        """What happens to the callouts of a step when the next one starts: fade (go), dim (marks faint, labels gone), keep (stay)."""
        focus_scale: float = Field(default=2.0, gt=1.0, le=4.0)
        """Largest magnification of focus: true."""
        pointer_sounds: bool = True
        """Play a click sound with each click and the sound of keys while text is typed."""
        #: What callout areas are fractions of (in messages).
        picture_word: ClassVar[str] = "image"

        @model_validator(mode="after")
        def _fractions(self) -> SceneParams:
            if self.units != "fraction":
                return self
            for k, step in enumerate(self.steps):
                for where, a in step.areas():
                    if any(v > 1 for v in a) or (len(a) == 4 and (a[0] + a[2] > 1.0001 or a[1] + a[3] > 1.0001)):
                        raise ValueError(f"steps[{k}].{where}: {a} is not inside the {self.picture_word} (fractions 0-1; use units: px for pixels)")
            return self

        def callouts(self) -> list[tuple[int, CalloutSpec]]:
            """Every callout with the index of its step, in order (``callout<N>`` numbering)."""
            return [(k, c) for k, step in enumerate(self.steps) for c in step.callouts]

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any), ``image``, ``caption`` (if any), ``callout<N>`` (+
        ``callout:<label>``) per callout, ``step<N>`` per step that shows something and ``cursor``
        (if a step clicks)."""
        names = (["title"] if params.title else []) + [cls.picture_name] + (["caption"] if params.caption else [])
        for n, (_, c) in enumerate(params.callouts(), start=1):
            names += [f"callout{n}"] + ([f"callout:{c.label}"] if c.label.strip() else [])
        names += [f"step{k + 1}" for k, step in enumerate(params.steps) if step.callouts or step.uses_app]
        return names + (["cursor"] if any(key == "click" for step in params.steps for key, _ in step.places()) else [])

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        problems = super().validate_project(params, project) + screenshot_problems(project, params)
        if problems or params.units != "px":
            return problems
        from vidgen.pictures import open_upright

        return areas_outside(params.steps, open_upright(project.root / params.path).size, "image")

    # ----- construct ---------------------------------------------------------------------------

    def construct(self) -> None:
        p = self.params
        problems = screenshot_problems(self.project, p)
        if problems:
            raise VidgenError(f"scene '{self.spec.id}': {problems[0]}")
        self._body = self.safe_area
        title = None
        if p.title:
            title = chart_title(p.title, size="heading", area=self.safe_area)   # header band, 1.3x in a vertical frame
            self._body = self._body.below(title, gap=TITLE_GAP)
        room = self._body
        caption = None
        if p.caption:
            caption = fit_text(p.caption, room.width, room.height * 0.2, size=p.caption_size, color=p.caption_color)
            room = room.above(room.y0 + caption.height, gap=CAPTION_GAP)
        self._img = load_image(self.project.asset(p.path), p.redact, p.units)
        self._picture = self._layout(room)
        if caption is not None:  # under the picture; callout labels keep off it
            caption.next_to(self._picture, DOWN, buff=CAPTION_GAP).set_x(self._img.get_x())
            self._keep_off = self._keep_off + [callout_area(caption).inset(-0.1)]
        self._caption = caption
        self._cameras = [self._camera(k) for k in range(len(p.steps))]
        self._prepare_app()
        self._callouts = self._build()
        self._register(title)
        if caption is not None:
            self.target("caption", caption, entrance=lambda: [FadeIn(caption, shift=UP * 0.1)])
        self._camera_at: tuple[float, tuple[float, float]] | None = None

        def intro() -> list[Animation]:
            anims = self.entrance(self.picture_name) + (self.entrance("title") if title is not None else [])
            return anims + (self.entrance("caption") if caption is not None else [])

        steps: list[Callable[[], list[Animation]]] = [(lambda k=k: self._step(k)) for k in range(len(p.steps))]
        if any(step.uses_app for step in p.steps):
            self.reveal(steps, fraction=APP_FRACTION, cap=[self._step_seconds(k) for k in range(len(steps))], intro=intro)
        else:
            self.reveal(steps, fraction=CALLOUTS_FRACTION, cap=CALLOUTS_CAP, intro=intro)
        self.finish()

    def _prepare_app(self) -> None:
        """The pictures, the typed fields and the cursor of the steps that use the app."""
        p = self.params
        img = self._img
        self._later = {
            k: load_image(self.project.asset(step.path), p.redact, p.units).stretch_to_fit_width(img.width).stretch_to_fit_height(img.height).move_to(img)
            for k, step in enumerate(p.steps) if step.path is not None
        }
        if self._later and p.frame != "none":
            for part in self._picture[2:]:   # the frame's outline and bar stay over the later pictures
                part.set_z_index(0.2)
        self._fields = {
            k: TypedField(" ".join(step.type.split()), callout_area(step.at, img, units=p.units), self._image_at(k), self.theme).set_z_index(0.5)
            for k, step in enumerate(p.steps) if step.at is not None
        }
        self._points = {k: np.array(callout_area(step.click, img, units=p.units).center) for k, step in enumerate(p.steps) if step.click is not None}
        ring = self.theme.color(p.color)
        self._rings = {k: Circle(color=ring, fill_color=ring).move_to(point).set_z_index(3) for k, point in self._points.items()}
        self._cursor = Cursor(self._cursor_start(min(self._points))).set_z_index(4) if self._points else None
        if self._cursor is not None:
            self.add_camera_listener(self._keep_cursor_size)
        self._done: set[int] = set()

    def _cursor_start(self, k: int) -> np.ndarray:
        """Where the cursor enters for step ``k``: the lower right of the picture, as far as the step's view shows it."""
        width, (x, y) = self._cameras[k] or (self.frame_width, (0.0, 0.0))
        height = width * self.frame_height / self.frame_width
        picture = callout_area(self._img)
        right, bottom = min(picture.x1, x + width / 2), max(picture.y0, y - height / 2)
        return np.array([right - 0.1 * min(picture.width, width), bottom + 0.1 * min(picture.height, height), 0.0])

    def _keep_cursor_size(self) -> None:
        """The cursor on screen is as large in a zoomed view as in the whole frame."""
        if self.on_screen_parts(self._cursor):
            self._cursor.place(self._cursor.tip, float(self.camera.frame.width) / self.frame_width)

    # ----- layout ------------------------------------------------------------------------------

    def _layout(self, body: Region, fill: bool = False) -> Mobject:
        """Fit the picture (and its frame) into ``body`` with room around it for labels; returns
        the picture's group (frame behind, image, frame outline, title bar parts). ``fill``: the
        picture takes all the room (its aspect ratio changes; the caller crops it to match)."""
        p = self.params
        img = self._img
        aspect = img.width / img.height
        if self.is_portrait:
            room = body.inset(0.0, body.height * 0.1)
        else:
            room = body.inset(0.25, 0.1)
        url = None
        bar = 0.0
        width = room.width
        for _ in range(3):  # the bar's height depends on the width, and the width on the bar
            if p.frame in ("browser", "window"):
                bar = min(0.6, max(0.4, 0.065 * width))
                if p.frame == "browser" and p.url.strip():
                    url = self.text(p.url.strip(), size=readable_size(), color="dim")
                    bar = max(bar, url.height / 0.32)
            side, top, bottom, _ = chrome_sizes(p.frame, width, bar)
            k_side, k_vert = (0.1, 0.22) if p.frame == "phone" else (0.0, 0.0)
            fixed = 0.0 if p.frame == "phone" else top + bottom
            if fill:
                widest = room.width / (1 + k_side)
                aspect = widest / max(room.height - fixed - k_vert * widest, 0.1)
            width = min(room.width / (1 + k_side), (room.height - fixed) / (1 / aspect + k_vert))
        side, top, bottom, radius = chrome_sizes(p.frame, width, bar)
        height = width / aspect
        total_h = height + top + bottom
        cx, cy = room.center[0], room.center[1]
        img.stretch_to_fit_width(width).stretch_to_fit_height(height)
        img.move_to([cx, cy + total_h / 2 - top - height / 2, 0])
        # labels keep off the frame's title bar (its address text) and the title
        self._keep_off = [Region(cx - width / 2, cy + total_h / 2 - top, cx + width / 2, cy + total_h / 2)] if top > 0 and p.frame != "phone" else []
        if p.frame == "none":
            return Group(img)
        surface, line = self.theme.color("surface"), self.theme.color("dim")
        outer = RoundedRectangle(width=width + 2 * side, height=total_h, corner_radius=radius).move_to([cx, cy, 0])
        back = outer.copy().set_fill(surface, opacity=1).set_stroke(width=0)
        edge = outer.copy().set_fill(opacity=0).set_stroke(line, width=1.5 if p.frame != "phone" else 2.5, opacity=0.8)
        extras: list[Mobject] = []
        y_top = cy + total_h / 2
        if p.frame == "phone":
            speaker = RoundedRectangle(width=0.22 * width, height=0.03 * width, corner_radius=0.015 * width)
            speaker.set_fill(line, opacity=0.7).set_stroke(width=0).move_to([cx, y_top - top / 2, 0])
            home = RoundedRectangle(width=0.3 * width, height=0.025 * width, corner_radius=0.0125 * width)
            home.set_fill(line, opacity=0.7).set_stroke(width=0).move_to([cx, cy - total_h / 2 + bottom / 2, 0])
            extras += [speaker, home]
        else:
            x0 = cx - width / 2
            dots = VGroup(*[
                Dot(radius=0.06, color=self.theme.color(token)).move_to([x0 + 0.3 + 0.22 * k, y_top - bar / 2, 0])
                for k, token in enumerate(("accent", "highlight", "tertiary"))
            ])
            extras.append(dots)
            if p.frame == "browser":
                left = x0 + 1.05
                field = RoundedRectangle(width=max(0.5, cx + width / 2 - 0.3 - left), height=bar * 0.56, corner_radius=bar * 0.2)
                field.set_fill(self.theme.background, opacity=1).set_stroke(width=0).move_to([left + field.width / 2, y_top - bar / 2, 0])
                extras.append(field)
                if url is not None:
                    if url.width > field.width - 0.4:
                        url = fit_text(p.url.strip(), field.width - 0.4, field.height, size=readable_size(), color="dim")
                    url.move_to([field.get_left()[0] + 0.2 + url.width / 2, field.get_center()[1], 0])
                    extras.append(url)
        return Group(back, img, edge, *extras)

    def _camera(self, k: int) -> tuple[float, tuple[float, float]] | None:
        """Camera (width, centre) of step ``k``'s focus, or ``None`` (the whole frame)."""
        p = self.params
        step = p.steps[k]
        focus = step.focus if step.focus is not None else self._auto_focus()
        areas = [self._area(c) for c in step.callouts] + self._app_areas(k)
        if not focus or not areas:
            return None
        x0, x1 = min(a.x0 for a in areas), max(a.x1 for a in areas)
        y0, y1 = min(a.y0 for a in areas), max(a.y1 for a in areas)
        fw, fh = self.frame_width, self.frame_height
        limit = p.focus_scale if focus is True else float(focus)
        # room for the labels: the areas take at most half of the view each way
        m = min(limit, 0.5 * fw / max(x1 - x0, 1e-6), 0.5 * fh / max(y1 - y0, 1e-6))
        if m < 1.05:
            if step.focus is not None:
                log.warning("scene '%s': step %d: the callouts already fill the frame; no focus", self.spec.id, k + 1)
            return None
        w, h = fw / m, fh / m
        x = float(np.clip((x0 + x1) / 2, (w - fw) / 2, (fw - w) / 2))
        y = float(np.clip((y0 + y1) / 2, (h - fh) / 2, (fh - h) / 2))
        # a view taller (wider) than the picture is centred on it that way: even bands, not one
        # wide band (a landscape picture in a vertical frame); a smaller one stays on it
        pic = self._picture
        (px, py), (pw, ph) = pic.get_center()[:2], (pic.width, pic.height)
        y = float(py) if h > ph else float(np.clip(y, py - (ph - h) / 2, py + (ph - h) / 2))
        x = float(px) if w > pw else float(np.clip(x, px - (pw - w) / 2, px + (pw - w) / 2))
        return w, (x, y)

    #: A picture at least this much wider than tall is a "landscape" one (auto focus in 9:16).
    landscape_aspect = 1.2

    def _auto_focus(self) -> bool:
        """The default ``focus`` of a step: in a vertical frame a landscape picture is a thin strip
        across the middle, so steps move in on their callouts; else no focus."""
        return bool(self.is_portrait and float(self._img.width) / max(float(self._img.height), 1e-9) >= self.landscape_aspect)

    def _spec_area(self, c: CalloutSpec) -> tuple[list[float], str]:
        """A callout's area as written to the callout helpers, with its units."""
        return c.area, self.params.units

    def _app_areas(self, k: int) -> list[Region]:
        """The point step ``k`` clicks and the field it types into."""
        return [callout_area(area, self._img, units=self.params.units) for _, area in self.params.steps[k].places()]

    def _picture_step(self, k: int) -> int:
        """The step whose picture step ``k`` is about (-1: the first picture)."""
        return max((j for j in self._later if j <= k), default=-1)

    def _image_at(self, k: int) -> ImageMobject:
        """The picture step ``k`` is about."""
        return self._later.get(self._picture_step(k), self._img)

    def _area(self, c: CalloutSpec) -> Region:
        area, units = self._spec_area(c)
        return callout_area(area, self._img, units=units)

    def _bounds(self, k: int) -> tuple[Region, float]:
        """Where step ``k``'s labels may go and the scale they are built at (1 / magnification)."""
        camera = self._cameras[k]
        if camera is None:
            return self._body, 1.0
        w, (x, y) = camera
        s = w / self.frame_width
        view = Region(x - w / 2 + self.margin_x * s, y - self.frame_height * s / 2 + self.margin_y * s,
                      x + w / 2 - self.margin_x * s, y + self.frame_height * s / 2 - self.margin_y * s)
        top = min(view.y1, self._body.y1)
        return Region(view.x0, view.y0, view.x1, max(top, view.y0 + 0.1)), s

    def _previous(self, k: int) -> str:
        return self.params.steps[k].previous or self.params.previous

    def _build(self) -> list[list[Callout]]:
        """Every step's callouts (spotlights first, so they lie under the others)."""
        p = self.params
        built: list[list[Callout]] = []
        kept: list[Region] = []
        for k, step in enumerate(p.steps):
            bounds, scale = self._bounds(k)
            if k in self._later or (k > 0 and (self._previous(k) == "fade" or self._cameras[k] != self._cameras[k - 1])):
                kept = []
            areas = [self._area(c).inset(-0.05 * scale) for c in step.callouts]
            areas += [a.inset(-(0.05 if a.width else RIPPLE_RADIUS) * scale) for a in self._app_areas(k)]
            areas += [callout_area(field.cover) for j, field in self._fields.items() if j < k and self._picture_step(j) == self._picture_step(k)]
            avoid = self._keep_off + kept + areas
            mine: list[Callout | None] = [None] * len(step.callouts)
            order = sorted(range(len(step.callouts)), key=lambda j: step.callouts[j].kind != "spotlight")
            for j in order:
                c = step.callouts[j]
                area, units = self._spec_area(c)
                options: dict[str, Any] = {
                    "units": units, "color": c.color or p.color, "label_size": p.label_size, "side": c.side,
                    "bounds": bounds, "avoid": avoid, "scale": scale, "theme": self.theme,
                }
                if c.kind == "magnifier":
                    made = callout_magnifier(area, c.label, image=self._image_at(k), zoom=c.zoom, **options)
                elif c.kind == "arrow":
                    made = callout_arrow(area, c.label, within=self._img, curved=c.curved, prefer_off=self._picture, **options)
                elif c.kind == "spotlight":
                    made = callout_spotlight(area, c.label, within=self._img, **options)
                else:
                    made = callout(c.kind, area, c.label, within=self._img, **options)
                made.set_z_index(1 if c.kind == "spotlight" else 2)  # over the picture; shades under any callout
                mine[j] = made
                avoid = avoid + [made.extent()]
            built.append([m for m in mine if m is not None])
            kept = kept + [m.extent() for m in built[-1] if m.kind != "spotlight"]
        return built

    # ----- targets -----------------------------------------------------------------------------

    def _register(self, title: Mobject | None) -> None:
        p = self.params
        if title is not None:
            self.target("title", title, entrance=lambda: [FadeIn(title, shift=DOWN * 0.1)])
        picture = Group(self._picture, *self._later.values(), *self._fields.values()) if self._later or self._fields else self._picture
        self.target(self.picture_name, picture, entrance=self._picture_entrance, on_fill=[(f.text, f.cover) for f in self._fields.values()])
        self._played_by: dict[str, int] = {}   # target name -> the step that uses the app and brings it
        self._numbered: list[tuple[int, Callout]] = []
        for k, step in enumerate(p.steps):
            spec_order = list(step.callouts)
            made = self._callouts[k]
            # built in drawing order (spotlights first); number them in the written order
            by_spec = self._match(spec_order, made)
            for c, m in zip(spec_order, by_spec):
                self._numbered.append((k, m))
                names = [f"callout{len(self._numbered)}"] + ([f"callout:{c.label}"] if c.label.strip() else [])
                label = m.tag if getattr(m.tag, "is_label", False) else None
                on_fill = [(label.text, label.plate)] if label is not None else []   # dim / highlight keep it readable
                self.target(names, m, entrance=lambda k=k, m=m: self._callout_entrance(k, m), on_fill=on_fill)
                if step.uses_app:
                    self._played_by[names[0]] = k
            field = self._fields.get(k)
            shown = [*([field] if field is not None else []), *made]
            if step.uses_app:
                self._played_by[f"step{k + 1}"] = k
                shown = shown or [self._later[k] if k in self._later else self._rings[k]]
            if shown:
                on_fill = [(field.text, field.cover)] if field is not None else []
                self.target(f"step{k + 1}", Group(*shown), entrance=lambda k=k: self._arrive(k), on_fill=on_fill)
        if self._cursor is not None:
            self.target("cursor", self._cursor)

    def _picture_entrance(self) -> list[Animation]:
        return [FadeIn(self._picture, scale=0.97)]

    @staticmethod
    def _match(specs: list[CalloutSpec], made: list[Callout]) -> list[Callout]:
        """``made`` (spotlights first) back in the order of ``specs``."""
        spots = [m for m in made if m.kind == "spotlight"]
        others = [m for m in made if m.kind != "spotlight"]
        return [spots.pop(0) if c.kind == "spotlight" else others.pop(0) for c in specs]

    def _callout_entrance(self, k: int, made: Callout) -> list[Animation]:
        """A callout alone; one of a focus step comes with its step (the camera, then all)."""
        if self._is_waiting(k) or (self._cameras[k] is not None and self._camera_at != self._cameras[k]):
            return self._arrive(k)
        return made.draw()

    def _is_waiting(self, k: int) -> bool:
        """Whether step ``k`` uses the app and has not played yet."""
        return self.params.steps[k].uses_app and k not in self._done

    def entrance_time(self, target: Target) -> float | None:
        """The seconds of a step that uses the app, when ``target`` brings it."""
        k = self._played_by.get(target.name)
        return _seconds(self._parts_now(k)) if k is not None and self._is_waiting(k) else None

    # ----- animation ---------------------------------------------------------------------------

    def _step(self, k: int) -> list[Animation]:
        """Step ``k`` at its beat; nothing when an action revealed it, or all its callouts, already, or
        brought a later step's picture (the step is about one that is gone)."""
        if self._picture_step(k) < self._shown_picture:
            return []
        made = self._callouts[k]
        is_shown = k in self._done if self.params.steps[k].uses_app else made and all(self.on_screen_parts(m) for m in made)
        return [] if is_shown else self._arrive(k)

    def _parts(self, k: int, view: Any, picture: int) -> dict[str, float]:
        """The parts of step ``k`` that play one after another, with their seconds, when the camera
        is at ``view`` and the picture of step ``picture`` is on screen."""
        step, clicks = self.params.steps[k], k in self._points
        plays = {
            "camera": self._cameras[k] != view, "glide": clicks, "click": clicks, "picture": self._picture_step(k) > picture,
            "type": k in self._fields, "callouts": bool(step.callouts),
        }
        return {name: typing_seconds(step.type) if name == "type" else PART_SECONDS[name] for name, is_played in plays.items() if is_played}

    def _parts_now(self, k: int) -> dict[str, float]:
        """:meth:`_parts` of step ``k`` played now."""
        return self._parts(k, self._camera_at, self._shown_picture)

    def _step_seconds(self, k: int) -> float:
        """The longest run time of step ``k`` at its beat."""
        if not self.params.steps[k].uses_app:
            return CALLOUTS_CAP
        return _seconds(self._parts(k, self._cameras[k - 1] if k else None, self._picture_step(k - 1)))

    def _arrive(self, k: int) -> list[Animation]:
        """Step ``k``: earlier callouts fade / dim / stay, the camera moves, the step's
        callouts are drawn (after the others moved, when they did). A step that uses the app
        does so in between."""
        parts = self._parts_now(k) if self.params.steps[k].uses_app or self._picture_step(k) > self._shown_picture else {}
        anims: list[Animation] = []
        for j, made in enumerate(self._callouts[:k]):
            # callouts built for another camera (a focus, or the whole frame) always leave
            mode = self._previous(k) if self._cameras[j] == self._cameras[k] and "picture" not in parts else "fade"
            for m in made:
                anims += self._leave(m, mode)
        camera = self._cameras[k]
        if camera != self._camera_at:
            width, center = camera or (self.frame_width, (0.0, 0.0))
            anims.append(MoveCamera(self, width, np.array([*center, 0.0])))
            anims += self._caption_moves(camera)
            self._camera_at = camera
        start = 0.4 if anims else 0.0
        if parts:
            total, shares, begin = _seconds(parts), {}, 0.0
            for name, seconds in parts.items():
                shares[name] = (begin / total, (begin + seconds) / total)
                begin += seconds
            for anim in anims:
                anim.rate_func = during(*shares.get("camera", (0.0, LEAVE_SECONDS / total)))
            anims += self._use_app(k, shares)
            start = shares.get("callouts", (0.0, 1.0))[0]
        for m in self._callouts[k]:
            if not self.on_screen_parts(m):
                anims += m.draw(start)
        return anims

    def _use_app(self, k: int, shares: Mapping[str, Share]) -> list[Animation]:
        """Step ``k``'s click, new picture and typing, each in its share of the run time."""
        self._done.add(k)
        sound = self.params.pointer_sounds
        anims: list[Animation] = []
        if "click" in shares:
            anims.append(GlideCursor(self, self._cursor, self._points[k], shares["glide"], shares["click"]))
            anims.append(Ripple(self, self._rings[k], self._points[k], shares["click"], sound))
        if "picture" in shares:
            old, new = self._image_at(self._shown_picture), self._image_at(k)
            fades = during(*shares["picture"])
            anims.append(FadeIn(new, rate_func=fades))
            if np.any(new.pixel_array[..., 3] < 255):   # late, so that the background hardly shows through both
                anims.append(FadeOut(old, rate_func=lambda alpha: fades(alpha) ** 4))
            else:   # covered by the new picture: only taken away in the end
                anims.append(Animation(old, remover=True))
            anims += [FadeOut(part, rate_func=fades) for j, field in self._fields.items() if j < k for part in self.on_screen_parts(field)]
            self._shown_picture = self._picture_step(k)
        if "type" in shares:
            anims.append(TypeText(self, self._fields[k], shares["type"], sound))
        return anims

    def _caption_moves(self, camera: tuple[float, tuple[float, float]] | None) -> list[Animation]:
        """The caption leaves while the camera is in on a step (it would be enlarged under the
        picture) and comes back with the whole frame."""
        caption = self._caption
        if caption is None:
            return []
        shown = self.on_screen_parts(caption)
        if camera is not None:
            return [fade_out(part) for part in shown]
        return [] if shown else [FadeIn(caption, shift=UP * 0.1)]

    def _leave(self, made: Callout, mode: str) -> list[Animation]:
        """How an earlier step's callout makes way: fades out, or (``dim``) keeps its mark faint
        (labels, insets and shades go)."""
        if mode == "keep":
            return []
        shown = self.on_screen_parts(made)
        if not shown:
            return []
        faint = [made.mark] if made.kind in ("box", "circle", "arrow") else [made.steps[0]] if made.kind == "magnifier" else []
        anims: list[Animation] = []
        for part in shown:
            if mode == "dim" and any(part is f or part in f.get_family() for f in faint):
                anims.append(Transform(part, _faint(part.copy())))
            else:
                anims.append(FadeOut(part))
        return anims


def _seconds(parts: Mapping[str, float]) -> float:
    """How long a step of ``parts`` takes."""
    return max(sum(parts.values()), LEAVE_SECONDS)


def _faint(mob: Mobject) -> Mobject:
    """``mob`` with its strokes (and filled parts, such as an arrow's tip) at most :data:`DIMMED`
    opaque; transparent fills stay transparent."""
    for m in mob.family_members_with_points():
        m.set_stroke(opacity=min(m.get_stroke_opacity(), DIMMED))
        if m.get_fill_opacity() > 0:
            m.set_fill(opacity=min(m.get_fill_opacity(), DIMMED))
    return mob
