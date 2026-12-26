"""``image``: a picture from the project's assets (or a generated one) with an optional caption,
Ken Burns move and names for its parts."""

from collections.abc import Iterable, Sequence
from typing import Annotated, Any, Literal

import numpy as np

from vidgen.api import *

from .image_labels import ImageLabel, label_picture

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".svg"}
#: Seconds a ``draw: true`` reveal takes at most (a fade takes 1).
DRAW_CAP = 2.5


class KenBurns(SceneParams):
    """Slow zoom/pan over the whole scene. Focus points are ``[x, y]`` in image coordinates
    (0..1, origin top-left): the point the view is centered on."""

    start_scale: float = Field(1.0, ge=1.0, le=4.0)
    """Zoom at the start of the scene (1-4)."""
    end_scale: float = Field(1.15, ge=1.0, le=4.0)
    """Zoom at the end of the scene (1-4)."""
    start_focus: tuple[float, float] = (0.5, 0.5)
    """[x, y] in 0-1 (0,0 = top left) centered at the start."""
    end_focus: tuple[float, float] = (0.5, 0.5)
    """[x, y] in 0-1 (0,0 = top left) centered at the end."""

    @field_validator("start_focus", "end_focus")
    @classmethod
    def _unit(cls, v: tuple[float, float]) -> tuple[float, float]:
        if not all(0.0 <= c <= 1.0 for c in v):
            raise ValueError("focus coordinates must be between 0 and 1")
        return v


def check_image(project: Any, rel: str, field: str) -> list[str]:
    """Problems with an image path param (missing file, unsupported type), for validate_project."""
    path = project.root / rel
    if not path.is_file():
        return [f"{field}: file not found: {rel} (looked for {path})"]
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        return [f"{field}: unsupported image type {path.suffix!r} (use {', '.join(sorted(IMAGE_SUFFIXES))})"]
    if is_vector(path):
        from vidgen.svgclean import sanitize_svg

        try:
            sanitize_svg(path.read_bytes(), where=rel)
        except (VidgenError, OSError) as exc:
            return [f"{field}: {exc}"]
    return []


def check_pixel_picture(project: Any, rel: str, field: str, drawer: str) -> list[str]:
    """:func:`check_image` for ``drawer`` (``"this overlay"``), which draws pixels: an SVG is a problem,
    and so is a file whose header Pillow cannot read (the pixels are not decoded)."""
    from PIL import Image as PILImage

    if is_vector(rel):
        return [f"{field}: {rel} is an .svg, and {drawer} draws pixels; save it as a PNG"]
    problems = check_image(project, rel, field)
    if not problems:
        try:
            PILImage.open(project.root / rel).close()
        except (OSError, PILImage.DecompressionBombError) as exc:
            problems = [f"{field}: cannot read the picture {rel}: {exc}"]
    return problems


def is_vector(path: Any) -> bool:
    """Whether ``path`` is an SVG file (drawn as shapes, not pixels)."""
    return str(path).lower().endswith(".svg")


def read_sizes(project: Any, files: Iterable[tuple[str, str]]) -> tuple[dict[str, tuple[int, int]], list[str]]:
    """The upright size in pixels of each picture of ``files`` (its field, its path) by field, and the
    problems of those that cannot be read to their end."""
    from PIL import Image as PILImage

    from vidgen.pictures import upright_size

    sizes, problems = {}, []
    for field, rel in files:
        try:
            sizes[field] = upright_size(project.root / rel, decode=True)
        except (OSError, SyntaxError, PILImage.DecompressionBombError) as exc:   # a file that ends too early, for one
            problems.append(f"{field}: cannot read the picture {rel}: {exc}")
    return sizes, problems


def check_picture(project: Any, params: Any) -> list[str]:
    """:func:`check_image` of a scene's ``path`` and what is wrong with its ``redact``."""
    problems = check_image(project, params.path, "path")
    if problems or not params.redact:
        return problems
    if is_vector(params.path):
        return ["redact: hides pixels, and an .svg has none; save the picture as a PNG"]
    sizes, problems = read_sizes(project, [("path", params.path)])
    return problems or redact_problems(params.redact, params.units, sizes["path"])


def load_image(path: Any, redact: Sequence[Redaction] = (), units: str = "fraction") -> ImageMobject:
    """An ``ImageMobject`` from a file, turned upright (EXIF) and converted to RGBA first (palette
    PNGs would otherwise be resampled without smoothing), with the areas ``redact`` hidden."""
    from vidgen.pictures import open_upright

    pixels = np.array(open_upright(path).convert("RGBA"))
    if redact:
        pixels = redact_picture(pixels, redact, units)
    return ImageMobject(pixels)


def load_picture(path: Any, where: str) -> Mobject:
    """The picture file ``path`` in its own colours: an SVG as shapes (:func:`load_vector`), any
    other as pixels (:func:`load_image`). ``where`` names it in the SVG's warnings and errors."""
    return load_vector(path, where=where) if is_vector(path) else load_image(path)


@scene("image")
class Image(NarratedScene):
    """Beat 1 fades the image in, beat 2 the caption (both in beat 1 if there is only one).

    ``fit: contain`` shows the whole image (caption below it); ``cover`` fills the frame
    (cropping) with the caption on a band at the bottom. ``ken_burns`` zooms/pans slowly over
    the whole scene (in ``contain`` mode the image never outgrows its box). ``generate`` shows a
    generated picture (``vidgen imagegen``) instead of a file, a placeholder card until it exists.

    Vector pictures (an ``.svg`` path or ``generate: {format: svg}``) are drawn as shapes,
    sanitised first: ``draw: true`` traces their outlines then fills them, ``recolor: theme``
    paints them in the theme's colours, ``simplify`` drops small details.

    ``labels`` name parts of the picture: beat 1 shows the picture with its caption, then each step
    one label. They stand in columns beside a whole, still picture, in a vertical frame above and
    below it.

    Action targets: ``image``, ``caption`` (if any), ``label<N>`` (1-based) and ``label:<text>``
    (a label with its line and dot).
    """

    outro = 0.5
    target_patterns = ("image", "caption", "label<N>", "label:<text>")

    @classmethod
    def takes_backdrop(cls, params: Any) -> bool:
        """Not behind a picture that fills the frame."""
        return params.fit != "cover"

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``image``, with a caption ``caption``, then ``label<N>`` and ``label:<text>`` per label."""
        return ["image"] + (["caption"] if params.caption else []) + [name for names in params.label_names() for name in names]

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """With labels: the picture, then one step per label."""
        return [RevealStep("image"), *(RevealStep(names[0]) for names in params.label_names())] if params.labels else []

    class Params(SceneParams):
        path: str | None = None
        """Image file relative to the project folder, e.g. assets/photo.jpg (or generate)."""
        generate: GenerateImage | None = None
        """A generated picture instead of a file: {prompt, negative, style, aspect, seed} or the prompt; made by `vidgen imagegen`, a placeholder until then."""
        caption: TranslatableStr = ""
        """Caption text."""
        fit: Literal["contain", "cover"] = "contain"
        """contain: whole image, caption below; cover: fills the frame (cropped), caption on a band."""
        ken_burns: KenBurns | bool = False
        """Slow zoom/pan over the whole scene; true = zoom 1.0 -> 1.15 on the center."""
        redact: list[Redaction] = []
        """Areas to hide in the picture's pixels, whatever is drawn from it: [x, y, w, h], or {area, style: solid | pixelate} (not with generate or an .svg)."""
        units: Literal["fraction", "px"] = "fraction"
        """Redact areas in fractions of the image (0-1) or in its pixels."""
        caption_color: ThemeColor = "text"
        """Caption color."""
        caption_size: ThemeSize = "caption"
        """Caption text size."""
        labels: list[ImageLabel] = Field(default=[], max_length=10)
        """Names of parts of the picture (up to 10), {text, at: [x, y], side?}, one per step after the picture; with fit: contain and no ken_burns."""
        label_size: ThemeSize = "caption"
        """Label text size (all labels are reduced together when space is short)."""
        draw: bool = False
        """Vector pictures (.svg path or generate format: svg): trace the outlines, then fill them (instead of a fade)."""
        recolor: Literal["none", "theme"] = "none"
        """Vector pictures: none keeps their colours; theme maps each to the nearest theme colour (greys by lightness, others by hue)."""
        simplify: bool | Annotated[float, Field(ge=0, le=5)] = False
        """Vector pictures: drop shapes smaller than this percentage of the picture's area (true = 0.05) so busy SVGs draw faster."""

        @model_validator(mode="after")
        def _one_source(self) -> SceneParams:
            if (self.path is None) == (self.generate is None):
                raise ValueError("give either path (an image file) or generate (a picture to generate), not both" if self.path else "path or generate is required: an image file, or a picture to generate")
            if self.redact and self.generate is not None:
                raise ValueError("redact: hides areas of an image file (path); a generated picture has nothing to hide")
            used = [n for n in ("draw", "recolor", "simplify") if getattr(self, n) not in (False, "none", 0)]
            if used and not self.vector():
                raise ValueError(f"{', '.join(used)} work on vector pictures only: an .svg path or generate: {{format: svg}}")
            if self.labels and (self.fit == "cover" or self.motion() is not None):
                raise ValueError(f"labels: name parts of a whole, still picture; remove {'fit: cover' if self.fit == 'cover' else 'ken_burns'}")
            return self

        def vector(self) -> bool:
            """Whether the picture is drawn as shapes (an SVG)."""
            return (self.path is not None and is_vector(self.path)) or (self.generate is not None and self.generate.format == "svg")

        def motion(self) -> KenBurns | None:
            """The Ken Burns settings, or ``None`` when disabled."""
            if self.ken_burns is True:
                return KenBurns()
            return self.ken_burns or None

        def label_names(self) -> list[list[str]]:
            """The target names of each label."""
            return [[f"label{i}", f"label:{label.text}"] for i, label in enumerate(self.labels, start=1)]

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        problems = super().validate_project(params, project)
        return problems if params.path is None else problems + check_picture(project, params)

    def construct(self) -> None:
        p = self.params
        if p.generate is not None:  # the stored picture, or a placeholder card until it is made
            source = self.generated_picture(p.generate)
        else:
            problems = check_picture(self.project, p)
            if problems:
                raise VidgenError(f"scene '{self.spec.id}': {problems[0]}")
            source = self.project.asset(p.path)
        vector = is_vector(source)
        if vector:
            name = f"scene '{self.spec.id}' ({source.name})"
            img = load_vector(source, recolor=p.recolor, theme=self.theme, simplify=p.simplify, where=name)
        else:
            img = load_image(source, p.redact, p.units)
        aspect = img.width / img.height
        fw, fh = self.frame_width, self.frame_height
        motion = p.motion()

        caption = text = None
        labels: list[VGroup] = []
        if p.caption:
            caption = text = fit_text(p.caption, self.safe_width, self.safe_height * 0.18, size=p.caption_size, color=p.caption_color)

        if p.fit == "cover":
            box_w, box_h, box_c = fw, fh, np.zeros(3)
            base_w = max(fw, fh * aspect)
            if caption is not None:
                # the caption sits on the bottom of the safe area (never in the margin); the band
                # behind it runs from the frame's bottom edge to a little above the caption
                place(caption, self.region("caption"), fit="none", align="bottom")
                band_h = caption.get_top()[1] + 0.3 + fh / 2
                band = Rectangle(width=fw, height=band_h, stroke_width=0)
                band.set_fill(self.theme.background, opacity=0.72).move_to([0, -fh / 2 + band_h / 2, 0])
                caption = Group(band, caption)
        else:
            # the image box is the image at its largest scale; box + caption are centered in the
            # room that overlays and the host leave
            area = self.safe_area
            middle = area.center
            caption_gap = 0.7 if p.labels and self.is_portrait else 0.35   # wider under a row of labels
            cap_h = caption.height + caption_gap if caption is not None else 0.0
            if p.labels:
                named = label_picture(self, p.labels, p.label_size, Region(area.x0, area.y0 + cap_h, area.x1, area.y1), aspect)
                labels = named.labels
                box_w, box_h, box_c, bottom = named.picture.width, named.picture.height, named.picture.center, named.bottom
            else:
                box_w = min(self.safe_width, (self.safe_height - cap_h) * aspect)
                box_h = box_w / aspect
                box_c = middle + UP * cap_h / 2
                bottom = box_c[1] - box_h / 2
            base_w = box_w / (max(motion.start_scale, motion.end_scale) if motion else 1.0)
            if caption is not None:   # under the picture, which a column of labels at one side moves off the middle
                room = (area.width - caption.width) / 2
                x = min(max(box_c[0], middle[0] - room), middle[0] + room)
                caption.move_to([x, bottom - caption_gap - caption.height / 2, 0])

        def frame_at(progress: float) -> None:
            s0, s1 = (motion.start_scale, motion.end_scale) if motion else (1.0, 1.0)
            f0, f1 = (motion.start_focus, motion.end_focus) if motion else ((0.5, 0.5), (0.5, 0.5))
            t = smooth(progress)
            w = base_w * (s0 + (s1 - s0) * t)
            h = w / aspect
            fx = f0[0] + (f1[0] - f0[0]) * t - 0.5
            fy = f0[1] + (f1[1] - f0[1]) * t - 0.5
            # move the focus point towards the box center, but keep the image covering the frame
            # (cover) or inside its box (contain)
            slack = np.array([abs(w - box_w) / 2, abs(h - box_h) / 2, 0.0])
            offset = np.clip(np.array([-fx * w, fy * h, 0.0]), -slack, slack)
            img.scale_to_fit_width(w).move_to(box_c + offset)

        frame_at(0.0)
        if motion is not None:
            total = self._moving_time()
            start = float(self.renderer.time)

            def drift(m: Mobject, dt: float) -> None:
                frame_at(min(1.0, (self.renderer.time - start) / total))

            img.add_updater(drift)

        draw = vector and p.draw
        picture = self.target("image", img, entrance=lambda: [DrawBorderThenFill(img) if draw else FadeIn(img)])
        steps: list = [lambda: self.entrance(picture)]  # entrance(): not twice after a reveal action
        if caption is not None:  # the target is the text (a cover caption's band is not recoloured)
            label = self.target("caption", text, entrance=lambda: [FadeIn(caption, shift=UP * 0.1)])
            if labels:   # with the picture: the beats after it name its parts
                steps = [lambda: [*self.entrance(picture), *self.entrance(label)]]
            else:
                steps.append(lambda: self.entrance(label))
        for names, mark in zip(p.label_names(), labels):
            named_part = self.target(names, mark, entrance=lambda mark=mark: [FadeIn(mark[0]), Create(mark[1]), FadeIn(mark[2])])
            steps.append(lambda part=named_part: self.entrance(part))
        self.reveal(steps, fraction=0.75 if draw else 0.6, cap=DRAW_CAP if draw else 1.0)
        img.clear_updaters()
        self.finish()

    def _moving_time(self) -> float:
        """Seconds from the first beat to the end of the last (the Ken Burns move's length)."""
        if not self.beats:
            return max((self.spec.duration or 0.0) - self.outro, 0.1)
        return sum(self.beat_duration(i) + self.pad for i in range(len(self.beats)))
