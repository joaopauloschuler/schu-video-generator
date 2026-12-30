"""The video's thumbnail: ``<output>[_<variant>][_preview]_thumbnail.png``.

Two kinds, chosen by the ``thumbnail:`` config (:class:`vidgen.config.ThumbnailConfig`):

- a **frame** of a scene (``scene``, ``beat``, ``at``): read from the scene's render (rendered
  first when it is missing or stale by its fingerprint), with the video's overlays, or with
  ``overlays: false`` from a render of the project :meth:`~vidgen.project.Project.without_overlays`
  in ``build/..._bare``; with ``data`` one still of a ``web`` scene's page, drawn with those
  values laid over the scene's ``data:``, no render;
- a **designed** title card (``title``, ``subtitle``, ``icon`` / ``image``, ``preset`` /
  ``background``) drawn with Pillow in the theme's colours and fonts: one big bold title sized
  to fill its box, legible when YouTube shows it small; ``layout: behind`` draws it on the image.

Both are cover-fitted to :func:`thumbnail_size` (1280x720 for 16:9 video, 1080x1920 for 9:16,
1080x1080 for square). A copy downscaled to :data:`SMALL_LONG_SIDE` px (YouTube's grid size)
goes to ``build/.../thumbnail/`` for review, and lint-like :class:`ThumbnailCheck` s measure the
designed card's text at that size and its contrast (WCAG ratio from :mod:`vidgen.lint.color`).
A thumbnail the user edited or put in its place is never lost (:mod:`vidgen.written_texts`).
"""

from __future__ import annotations

import glob
import io
import json
import logging
import math
import re
import sys
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from vidgen.backdrop import backdrop_pixels
from vidgen.config import BackdropConfig, FormatConfig, ThemeConfig, ThumbnailConfig
from vidgen.drawable import symbols_left_out, text_in_font
from vidgen.errors import Problem, VidgenError
from vidgen.fileio import write_bytes_atomic
from vidgen.lint.color import contrast_ratio, hex_rgb, pixel_contrasts
from vidgen.media_check import picture_problem
from vidgen.output_guard import refuse_overwriting_sources, thumbnail_outputs
from vidgen.overlap import seconds_before_fade
from vidgen.pictures import open_upright
from vidgen.project import Project
from vidgen.scales import frame_orientation
from vidgen.text_units import has_rtl, reading_words, whole_word_pattern
from vidgen.theme import Theme
from vidgen.written_texts import is_as_recorded, recorded_digest, write_keeping_edits

log = logging.getLogger("vidgen.render")

#: Thumbnail pixel size per frame orientation (YouTube: 1280x720; Shorts / vertical: 1080x1920).
THUMBNAIL_SIZES: dict[str, tuple[int, int]] = {"landscape": (1280, 720), "portrait": (1080, 1920), "square": (1080, 1080)}
#: Long side of the small review copy: how big YouTube shows thumbnails in its grids (320x180).
SMALL_LONG_SIDE = 320
#: Smallest readable text at the small size, in px: the title, and any other text.
MIN_TITLE_SMALL_PX = 14.0
MIN_TEXT_SMALL_PX = 10.0
#: WCAG AA ratio the thumbnail's text must reach on its background.
MIN_CONTRAST = 4.5
#: ``shade`` of a card with ``layout: behind`` that gives none.
DEFAULT_SHADE = 0.75
#: On a picture, the contrast of a line of text is the ratio that all but this percentage of the pixels behind it exceed.
CONTRAST_PERCENTILE = 5
#: ``layout: behind``: the shade fades out over this share of the card's width (its height in 9:16 / square).
FADE_SHARE = 0.35
#: More words than this in the title is an ``info`` (thumbnails read best with a few words).
MAX_TITLE_WORDS = 6
#: YouTube's upload limit for thumbnails.
MAX_BYTES = 2 * 1024 * 1024
#: JPEG qualities tried, best first, until the file is under :data:`MAX_BYTES`.
JPEG_QUALITIES: tuple[int, ...] = (92, 88, 84, 80, 75, 70, 62, 55)
#: Two renders of the same frame differ by at most this much (0-255) in every channel of their small copies.
FRAME_NOISE = 24


@dataclass(frozen=True)
class ThumbnailCheck:
    """One finding about the thumbnail: ``rule`` (``min_font``, ``contrast``, ``highlight``, ``max_words``,
    ``fit``, ``glyphs``, ``file_size``), ``severity`` (``warning`` or ``info``) and a message."""

    rule: str
    severity: str
    message: str

    def to_json(self) -> dict[str, str]:
        """``{rule, severity, message}``."""
        return {"rule": self.rule, "severity": self.severity, "message": self.message}

    def __str__(self) -> str:
        return f"{self.severity} [{self.rule}]: {self.message}"


@dataclass
class ThumbnailResult:
    """What :func:`make_thumbnail` wrote: the PNG (``width`` x ``height``, ``bytes``), the small
    review copy, the JPEG when asked for, where the picture came from (``source``), the checks
    and the scenes rendered for it. ``kept_edit``: the PNG is the user's edited file, left as it is;
    ``source`` and the small copy are then those of the picture vidgen made."""

    kind: str
    path: Path
    width: int
    height: int
    bytes: int
    small: Path
    jpeg: Path | None = None
    jpeg_bytes: int | None = None
    source: dict[str, Any] = field(default_factory=dict)
    checks: list[ThumbnailCheck] = field(default_factory=list)
    rendered: list[str] = field(default_factory=list)
    kept_edit: bool = False


def thumbnail_size(fmt: FormatConfig) -> tuple[int, int]:
    """The thumbnail size for a video of format ``fmt`` (:data:`THUMBNAIL_SIZES` by orientation)."""
    return THUMBNAIL_SIZES[frame_orientation(fmt.width, fmt.height)]


def small_size(size: tuple[int, int]) -> tuple[int, int]:
    """``size`` scaled so its long side is :data:`SMALL_LONG_SIDE` (1280x720 -> 320x180)."""
    factor = SMALL_LONG_SIDE / max(size)
    return max(1, round(size[0] * factor)), max(1, round(size[1] * factor))


def small_dir(project: Project, preview: bool) -> Path:
    """``build/<final|preview>[_<variant>]/thumbnail``: the small review copy."""
    return project.render_dir(preview) / "thumbnail"


# ----- validation --------------------------------------------------------------------------------


def thumbnail_problems(project: Project, theme: Theme) -> list[Problem]:
    """A designed thumbnail's icon, image, preset and background colour exist and its ``highlight`` is in the
    title; a frame's ``data`` fits its ``web`` scene (call with the project's extensions active; scene and beat are checked by the config itself)."""
    from vidgen.icons import available_icons, resolve_icon, unknown_icon_message

    spec = project.config.thumbnail
    if spec is None:
        return []
    if spec.kind == "frame":
        return _data_problems(project, spec, theme)
    problems: list[Problem] = []
    if spec.icon is not None:
        icons = available_icons(project.root)
        if resolve_icon(spec.icon, icons) is None:
            problems.append(Problem("thumbnail.icon", unknown_icon_message(spec.icon, icons)))
    image_problem = _image_problem(project, spec)
    if image_problem is not None:
        problems.append(image_problem)
    try:
        design_theme = _design_theme(theme, spec, project.config.format)
    except VidgenError as exc:
        return [*problems, Problem("thumbnail.preset", str(exc))]
    if spec.background is not None:
        try:
            design_theme.color(spec.background)
        except VidgenError as exc:
            problems.append(Problem("thumbnail.background", str(exc)))
    return problems + _missing_highlights(project, spec, design_theme)[0]


def _data_problems(project: Project, spec: ThumbnailConfig, theme: Theme) -> list[Problem]:
    """``data`` goes with a ``web`` scene, whose type takes these values."""
    from pydantic import ValidationError

    from vidgen import registry
    from vidgen.validation import validation_problems
    from vidgen.web.entry import is_web_type
    from vidgen.web.still import with_page_data

    if spec.data is None or spec.scene is None:
        return []
    scene = project.scene(spec.scene)
    if not is_web_type(scene.type):
        return [Problem("thumbnail.data", f"scene '{scene.id}' is a {scene.type} scene; data: goes with a web scene, whose page reads it as ctx.data")]
    if not isinstance(scene.params.get("data") or {}, dict):   # reported with the scene
        return []
    cls = registry.get(scene.type).cls
    try:
        cls.validate_params(with_page_data(scene.params, spec.data), theme)
    except ValidationError as exc:   # the scene's other params are checked with the scene
        return [p for p in validation_problems(exc, ("thumbnail",), cls.params_model()) if p.location.startswith("thumbnail.data")]
    return []


def thumbnail_warnings(project: Project) -> list[str]:
    """``vidgen validate`` warnings: words to highlight that lack a translation, so the card draws its title in one colour."""
    from vidgen import extensions

    spec = project.config.thumbnail
    if spec is None or spec.highlight is None or project.translation is None:
        return []
    try:
        with extensions.project_session(project) as theme:
            return _missing_highlights(project, spec, _design_theme(theme, spec, project.config.format))[1]
    except VidgenError:
        return []  # a project that does not load its extensions or theme: `vidgen validate` reports it


def _highlights(spec: ThumbnailConfig) -> dict[str, str]:
    """Config location -> words of the title to highlight."""
    if isinstance(spec.highlight, str):
        return {"thumbnail.highlight": spec.highlight}
    return {f"thumbnail.highlight[{i}]": words for i, words in enumerate(spec.highlight or [])}


def _missing_highlights(project: Project, spec: ThumbnailConfig, theme: Theme) -> tuple[list[Problem], list[str]]:
    """The ``highlight`` words that are not in the title as drawn in ``theme``: as problems, and as
    warnings where the translation file translates only the title or only the words."""
    problems: list[Problem] = []
    warnings: list[str] = []
    title, _ = _drawn_title(project, spec, theme)
    title_key = "thumbnail.title" if spec.title is not None else "title"
    translated = project.translation.applied if project.translation is not None else {}
    advice = "give whole words of it, with the same capitals"
    if project.variant is not None:
        advice += "; a variant with its own title needs its own highlight, or highlight: null"
    for key, words in _highlights(spec).items():
        if _word_spans(title, _drawn_words(words, theme)):
            continue
        if title_key in translated and key not in translated:
            warnings.append(f"{words!r} is not in the translated title: translate {key} too, with words of the translated title")
        elif key in translated and title_key not in translated:
            warnings.append(f"{words!r} is not in the title, which is not translated: translate {title_key} too")
        else:
            problems.append(Problem(key, f"{words!r} is not in the title {title!r} ({advice})"))
    return problems, warnings


def _image_problem(project: Project, spec: ThumbnailConfig) -> Problem | None:
    """Why a designed thumbnail cannot draw its ``image`` (an SVG, a missing or unreadable file), if so."""
    from vidgen.scenes.image import is_vector

    if spec.image is None:
        return None
    if is_vector(spec.image):
        return Problem("thumbnail.image", f"{spec.image} is an .svg, and the designed thumbnail draws pixels; save it as a PNG")
    if not (project.root / spec.image).is_file():
        return Problem("thumbnail.image", f"file not found: {spec.image} (looked for {project.root / spec.image})")
    problem = picture_problem(project.root / spec.image)
    return None if problem is None else Problem("thumbnail.image", f"cannot read the picture {spec.image}: {problem}")


# ----- the thumbnail -----------------------------------------------------------------------------


def make_thumbnail(
    project: Project, preview: bool = False, spec: ThumbnailConfig | None = None, jpeg: bool | None = None, jobs: int = 1
) -> ThumbnailResult:
    """Write the thumbnail of ``project`` (with its variant) and its small review copy.

    ``spec``: what to draw (default: the config's ``thumbnail:``, else a designed card of the
    video's title). ``preview``: frames come from the preview render and the files are named
    ``..._preview_thumbnail``. ``jpeg``: also write the JPEG (default: ``spec.jpeg``); without it
    an old JPEG of vidgen's is removed. ``jobs``: workers when scenes must be rendered.
    An edited PNG or JPEG stays, or is kept as a copy (:func:`~vidgen.written_texts.write_keeping_edits`);
    the JPEG of an edited PNG that stays shows that PNG.
    """
    from vidgen import extensions

    refuse_overwriting_sources(project, thumbnail_outputs(project, preview))
    spec = spec if spec is not None else project.config.thumbnail or ThumbnailConfig()
    size = thumbnail_size(project.config.format)
    rendered: list[str] = []
    checks: list[ThumbnailCheck] = []
    if spec.kind == "frame":
        if spec.data is not None:
            image, source = _page_thumbnail(project, preview, spec)
        else:
            image, source, rendered = _frame_thumbnail(project, preview, spec, jobs)
        if image.width < size[0] and image.height < size[1]:
            checks.append(
                ThumbnailCheck(
                    "resolution", "info",
                    f"the frame is {image.width}x{image.height} ({'the preview render' if preview else 'the render'}), "
                    f"scaled up to {size[0]}x{size[1]}; a final render gives a sharper thumbnail",
                )
            )
    else:
        with extensions.project_session(project) as theme:
            image, source, checks = design_thumbnail(project, theme, spec, size)
    image = ImageOps.fit(image.convert("RGB"), size, method=Image.Resampling.LANCZOS)
    path, jpeg_path = project.thumbnail_path(preview), project.thumbnail_path(preview, ".jpg")
    small = small_dir(project, preview) / f"{path.stem}_small.png"
    small_image = image.resize(small_size(size), Image.Resampling.LANCZOS)
    # what the old files are, asked before any of them is replaced
    is_own_jpeg = is_as_recorded(project, preview, jpeg_path) or _is_jpeg_of(jpeg_path, path)
    recorded = recorded_digest(project, preview, path)
    is_own = recorded is None and is_own_thumbnail(project, path)
    same_card = recorded if spec.kind == "frame" and _shows_same_frame(small, small_image) else None
    kept_edit = write_keeping_edits(project, preview, path, _encode(image, "PNG"), made_from=same_card, is_own=is_own)
    write_bytes_atomic(small, _encode(small_image, "PNG"))
    shown = (_opaque_picture(path) if kept_edit else None) or image
    result = ThumbnailResult(
        spec.kind, path, shown.width, shown.height, path.stat().st_size, small,
        source=source, checks=[] if kept_edit else checks, rendered=rendered, kept_edit=kept_edit,
    )
    if spec.jpeg if jpeg is None else jpeg:
        card = recorded_digest(project, preview, path)
        write_keeping_edits(project, preview, jpeg_path, _jpeg_bytes(shown), made_from=card, is_own=is_own_jpeg)
        result.jpeg, result.jpeg_bytes = jpeg_path, jpeg_path.stat().st_size
    elif is_own_jpeg or not jpeg_path.exists():
        write_keeping_edits(project, preview, jpeg_path, None, is_own=is_own_jpeg)  # it would show another thumbnail
    else:
        log.warning("%s was edited by hand or not written by vidgen, so it stays, although no JPEG is asked for (thumbnail: {jpeg: true}); "
                    "`vidgen publish` takes it before %s: delete it if you do not want it", jpeg_path.name, path.name)
    result.checks += _size_checks(result)
    return result


def _shows_same_frame(small: Path, picture: Image.Image) -> bool:
    """Whether the small copy ``small`` of an earlier run shows ``picture``, but for :data:`FRAME_NOISE`."""
    try:
        with Image.open(small) as old:
            if (old.size, old.mode) != (picture.size, picture.mode):
                return False
            differences = np.asarray(old, dtype=np.int16) - np.asarray(picture, dtype=np.int16)
    except OSError:   # none, or no picture
        return False
    return int(np.abs(differences).max()) <= FRAME_NOISE


def _opaque_picture(path: Path) -> Image.Image | None:
    """The picture ``path`` in RGB, on white where it is transparent; ``None`` when it cannot be read."""
    if picture_problem(path) is not None:
        return None
    picture = open_upright(path).convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture).convert("RGB")


def _is_jpeg_of(jpeg: Path, png: Path) -> bool:
    """Whether the file ``jpeg`` is exactly the JPEG :func:`make_thumbnail` makes of ``png``."""
    picture = _opaque_picture(png) if jpeg.is_file() else None
    return picture is not None and jpeg.read_bytes() == _jpeg_bytes(picture)


def is_own_thumbnail(project: Project, path: Path) -> bool:
    """Whether the PNG ``path`` is as :func:`make_thumbnail` wrote it: a small review copy in ``build/`` shows the same picture."""
    if path.suffix != ".png" or picture_problem(path) is not None:
        return False
    for copy in project.build_dir.glob(f"*/thumbnail/{glob.escape(path.stem)}_small.png"):
        try:
            with Image.open(copy) as small, Image.open(path) as image:
                if image.mode == small.mode and image.resize(small.size, Image.Resampling.LANCZOS).tobytes() == small.tobytes():
                    return True
        except OSError:   # the copy is no picture
            continue
    return False


def _encode(image: Image.Image, fmt: str, **options: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **options)
    return buffer.getvalue()


def _jpeg_bytes(image: Image.Image) -> bytes:
    """``image`` as the best JPEG quality of :data:`JPEG_QUALITIES` under :data:`MAX_BYTES`
    (the lowest when none is)."""
    data = b""
    for quality in JPEG_QUALITIES:
        data = _encode(image, "JPEG", quality=quality, optimize=True, progressive=True)
        if len(data) <= MAX_BYTES:
            break
    return data


def _size_checks(result: ThumbnailResult) -> list[ThumbnailCheck]:
    """YouTube's 2 MB limit: the JPEG when there is one, else the PNG."""
    limit = f"YouTube accepts thumbnails up to {MAX_BYTES // (1024 * 1024)} MB"
    if result.jpeg is not None and result.jpeg_bytes is not None:
        if result.jpeg_bytes > MAX_BYTES:
            return [ThumbnailCheck("file_size", "warning", f"{result.jpeg.name} is {result.jpeg_bytes / 1e6:.1f} MB; {limit}")]
        return []
    if result.bytes > MAX_BYTES:
        return [
            ThumbnailCheck(
                "file_size", "warning", f"{result.path.name} is {result.bytes / 1e6:.1f} MB; {limit} (set thumbnail: {{jpeg: true}} or use --jpeg)"
            )
        ]
    return []


# ----- frame thumbnails --------------------------------------------------------------------------


def _frame_thumbnail(project: Project, preview: bool, spec: ThumbnailConfig, jobs: int) -> tuple[Image.Image, dict[str, Any], list[str]]:
    """The frame ``spec`` names, from the scene's render (made first when missing or stale)."""
    from vidgen import extensions
    from vidgen.render.pipeline import render_scenes
    from vidgen.render.worker import scene_timings_path, scene_video_path
    from vidgen.videoplan import scene_outro

    assert spec.scene is not None
    source = project if spec.overlays is not False else project.without_overlays()
    scene = project.scene(spec.scene)
    with extensions.project_session(source):
        outro = scene_outro(scene)
    rendered: list[str] = []
    if not render_current(source, preview, scene.id):
        rendered = render_scenes(source, preview, [scene.id], jobs=jobs).rendered
    timings = json.loads(scene_timings_path(source, preview, scene.id).read_text(encoding="utf-8"))
    frame, beat = frame_number(project, spec, timings, outro)
    video = scene_video_path(source, preview, scene.id)
    fps = timings["render"]["fps"]
    info = {
        "scene": scene.id,
        "beat": beat,
        "at": spec.at,
        "frame": frame,
        "time": round(frame / fps, 6),
        "overlays": spec.overlays is not False,
        "render": str(video.resolve()),
        "render_size": [timings["render"]["width"], timings["render"]["height"]],
    }
    return read_frame(video, frame), info, rendered


def _page_thumbnail(project: Project, preview: bool, spec: ThumbnailConfig) -> tuple[Image.Image, dict[str, Any]]:
    """One still of the page of ``spec``'s ``web`` scene with ``spec.data`` laid over its ``data:``, on the video's background."""
    from vidgen import extensions
    from vidgen.videoplan import scene_outro
    from vidgen.web.still import over_background, page_setup, still_page

    assert spec.scene is not None
    scene = project.scene(spec.scene)
    with extensions.project_session(project) as theme:
        problems = _data_problems(project, spec, theme)
        if problems:
            raise VidgenError("\n".join(["invalid thumbnail", *(f"  {p}" for p in problems)]), problems=problems)
        outro = scene_outro(scene)
    args, background, _ = page_setup(project, preview, scene.id, spec.data)
    planned = {"duration": args["end"], "beats": args["beats"], "render": {"fps": args["fps"]}}
    frame, beat = frame_number(project, spec, planned, outro)
    log.info("thumbnail: drawing frame %d of the page of %s with its own data", frame, scene.id)
    with still_page(args) as page:
        picture = Image.fromarray(over_background(page.frame(frame), background))
    return picture, {
        "scene": scene.id,
        "beat": beat,
        "at": spec.at,
        "frame": frame,
        "time": round(frame / args["fps"], 6),
        "overlays": False,
        "data": spec.data,
        "render": None,
        "render_size": list(args["size"]),
    }


def render_current(project: Project, preview: bool, scene_id: str) -> bool:
    """True if the scene has a render at the current format made from its current inputs (its
    fingerprint)."""
    from vidgen.render.fingerprint import scene_fingerprint
    from vidgen.render.worker import scene_timings_path, scene_video_path

    try:
        meta = json.loads(scene_timings_path(project, preview, scene_id).read_text(encoding="utf-8")).get("render", {})
    except (OSError, ValueError):
        return False
    fmt = project.render_format(preview)
    return (
        scene_video_path(project, preview, scene_id).is_file()
        and (meta.get("width"), meta.get("height"), meta.get("fps")) == (fmt.width, fmt.height, fmt.fps)
        and meta.get("fingerprint") == scene_fingerprint(project, scene_id)
    )


def frame_number(project: Project, spec: ThumbnailConfig, timings: dict[str, Any], outro: float) -> tuple[int, str | None]:
    """The frame of the scene's render that ``spec`` names, and its beat id (``None`` when
    ``at`` counts from the scene's start).

    A beat without ``at``: its last frame (narration + ``narration.pad``, like the beat-end
    still); ``at``: the frame shown that many seconds into the beat (or the scene).
    Neither: the end of the scene's last beat, or for a silent scene the frame before its
    fade-out (``outro``), which a scene's ``duration`` never lets a beat's end pass. A time past the scene's end is a :class:`VidgenError`.
    """
    assert spec.scene is not None
    scene = project.scene(spec.scene)
    fps = int(timings["render"]["fps"])
    total = round(float(timings["duration"]) * fps)
    beats = timings["beats"]
    pad = project.config.narration.pad
    beat_id: str | None = None
    if spec.beat is not None or (spec.at is None and beats):
        ids = [b["id"] for b in beats]
        k = len(ids) - 1 if spec.beat is None else spec.beat - 1 if isinstance(spec.beat, int) else ids.index(spec.beat)
        beat = beats[k]
        beat_id = beat["id"]
        start = round(float(beat["start"]) * fps)
        if spec.at is not None:
            frame = math.floor((float(beat["start"]) + spec.at) * fps + 1e-6)
        else:
            frame = start + round((float(beat["end"]) - float(beat["start"]) + pad) * fps) - 1
            if k + 1 < len(beats):
                frame = min(frame, round(float(beats[k + 1]["start"]) * fps) - 1)
            elif scene.duration is not None:
                frame = min(frame, round(seconds_before_fade(scene.duration, outro, fps) * fps) - 1)
            frame = min(frame, total - 1)
    elif spec.at is not None:
        frame = math.floor(spec.at * fps + 1e-6)
    else:
        frame = round(((scene.duration or 0.0) - outro) * fps) - 1
    if frame >= total:
        where = f"beat '{beat_id}' + {spec.at:g} s" if beat_id is not None else f"{spec.at:g} s"
        raise VidgenError(f"thumbnail: {where} is past the end of scene '{scene.id}' ({total / fps:.2f} s)")
    return max(0, min(frame, total - 1)), beat_id


def read_frame(video: Path, index: int) -> Image.Image:
    """Frame ``index`` (from 0) of ``video``, decoded with PyAV."""
    import av

    from vidgen.render.encode_colors import rgb_options

    try:
        with av.open(str(video)) as container:
            for i, frame in enumerate(container.decode(video=0)):
                if i == index:
                    return frame.to_image(**rgb_options(frame))
    except (OSError, av.error.FFmpegError) as exc:
        raise VidgenError(f"cannot read {video}: {exc}") from None
    raise VidgenError(f"{video} has no frame {index}")


# ----- designed thumbnails -----------------------------------------------------------------------


@dataclass(frozen=True)
class _Box:
    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass(frozen=True)
class _PlacedText:
    """A line of text or a part of one, drawn with its Pillow ``anchor`` at ``(x, y)``."""

    text: str
    font: Any
    x: float
    y: float
    anchor: str

    def draw(self, draw: ImageDraw.ImageDraw, color: str) -> None:
        """Draw it in ``color``."""
        draw.text((self.x, self.y), self.text, font=self.font, fill=color, anchor=self.anchor)

    def pixels(self, picture: np.ndarray) -> np.ndarray:
        """The part of ``picture`` (rows x columns x 3) in the box around its letters."""
        left, top, right, bottom = self.font.getbbox(self.text, anchor=self.anchor)
        first_row, first_column = max(0, math.floor(self.y + top)), max(0, math.floor(self.x + left))
        end_row, end_column = max(first_row + 1, math.ceil(self.y + bottom)), max(first_column + 1, math.ceil(self.x + right))
        return picture[first_row:end_row, first_column:end_column]

    def parts(self, spans: Sequence[tuple[int, int]]) -> list[tuple[_PlacedText, bool]]:
        """It cut at the ends of the highlighted ``spans`` (offsets in it), each part with whether it is highlighted."""
        left = self.x - (self.font.getlength(self.text) / 2 if self.anchor.startswith("m") else 0)
        inside = [any(start <= i < end for start, end in spans) for i in range(len(self.text))]
        starts = [i for i in range(len(self.text)) if i == 0 or inside[i] != inside[i - 1]]
        return [
            (_PlacedText(self.text[start:end], self.font, left + self.font.getlength(self.text[:start]), self.y, f"l{self.anchor[1]}"), inside[start])
            for start, end in zip(starts, [*starts[1:], len(self.text)])
        ]


@dataclass
class _TextBlock:
    font: Any
    px: int
    lines: list[str]
    line_height: float
    cut: bool = False

    @property
    def height(self) -> float:
        return self.line_height * len(self.lines)

    def placed(self, x: float, y: float, anchor: str) -> list[_PlacedText]:
        """Its lines, the first one's top at ``y``."""
        return [_PlacedText(line, self.font, x, y + i * self.line_height, anchor) for i, line in enumerate(self.lines)]

    def line_spans(self, spans: Sequence[tuple[int, int]]) -> list[list[tuple[int, int]]]:
        """The ``spans`` of the text (its words one space apart) as spans of each line."""
        found, start = [], 0
        for line in self.lines:
            found.append([(max(0, a - start), b - start) for a, b in spans if a - start < len(line) and b > start])
            start += len(line) + 1
        return found


def _design_theme(theme: Theme, spec: ThumbnailConfig, fmt: FormatConfig) -> Theme:
    """The project's theme, or ``spec.preset``'s alone (unknown: :class:`VidgenError`)."""
    if spec.preset is None:
        return theme
    derived = theme.derive(ThemeConfig(preset=spec.preset), fmt)
    derived.preset_chain()
    return derived


def _readable(color: str, background: str, minimum: float, fallback: str) -> str:
    """``color`` if it reaches ``minimum`` on ``background``, else ``fallback``."""
    return color if contrast_ratio(hex_rgb(color), hex_rgb(background)) >= minimum else fallback


def _strongest(background: str, *colors: str) -> str:
    """The colour of ``colors`` (or black / white) with the highest contrast on ``background``."""
    return max([*colors, "#000000", "#FFFFFF"], key=lambda c: contrast_ratio(hex_rgb(c), hex_rgb(background)))


def _font(family: str, px: int, bold: bool) -> Any:
    """``family`` at ``px`` for Pillow: a file of the project's ``fonts/`` folder or a bundled
    one (:func:`vidgen.fonts.font_file`), an installed font of that name, else Inter / DejaVu
    (:func:`vidgen.sheets.load_font`)."""
    from vidgen.fonts import font_file
    from vidgen.sheets import load_font

    path = font_file(family, bold=bold)
    candidates = [str(path)] if path is not None else [f"{family}{' Bold' if bold else ''}.ttf", f"{family.replace(' ', '')}{'-Bold' if bold else '-Regular'}.ttf"]
    for name in candidates:
        try:
            return _at_weight(ImageFont.truetype(name, px), 700 if bold else 400)
        except OSError:
            continue
    return load_font(px, bold=bold)


def _at_weight(font: Any, weight: int) -> Any:
    """``font`` set to ``weight`` when it is a variable font with a weight axis (Pillow opens
    one at its default weight); any other font as it is."""
    try:
        axes = font.get_variation_axes()
    except (OSError, NotImplementedError):  # not a variable font, or FreeType without that support
        return font
    values = [min(max(weight, axis["minimum"]), axis["maximum"]) if _axis_name(axis) == "Weight" else axis["default"] for axis in axes]
    font.set_variation_by_axes(values)
    return font


def _axis_name(axis: dict[str, Any]) -> str:
    name = axis.get("name", "")
    return name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name)


@lru_cache(maxsize=32)
def _code_points(font_path: str) -> frozenset[int] | None:
    """The characters the font file has a glyph for; ``None`` when fontTools cannot tell."""
    from fontTools.ttLib import TTFont

    try:
        with TTFont(font_path, lazy=True, fontNumber=0) as font:
            characters = font.getBestCmap()
    except Exception:  # noqa: BLE001 - fontTools raises many types for a font only Pillow can read
        return None
    return frozenset(characters) if characters else None


def _drawn_text(text: str, family: str, bold: bool) -> tuple[str, list[str]]:
    """``text`` as the card draws it, and what that leaves out: Pillow takes no other font for a
    glyph that ``family`` lacks (:func:`vidgen.drawable.text_in_font`)."""
    if text.isascii():
        return text, []
    path = getattr(_font(family, 16, bold), "path", None)
    code_points = _code_points(path) if isinstance(path, str) else None
    known = range(sys.maxunicode + 1) if code_points is None else code_points
    return text_in_font(text, known), symbols_left_out(text, known)


def _drawn_title(project: Project, spec: ThumbnailConfig, theme: Theme) -> tuple[str, list[str]]:
    """:func:`_drawn_text` of the card's title."""
    title, left_out = _drawn_text(spec.title or project.config.title, theme.font_for("heading"), True)
    return " ".join(title.split()), left_out


def _drawn_words(words: str, theme: Theme) -> str:
    """Words to highlight, spelled as :func:`_drawn_title` spells the title."""
    return " ".join(_drawn_text(words, theme.font_for("heading"), True)[0].split())


def _word_spans(title: str, words: str) -> list[tuple[int, int]]:
    """Every place of ``words`` in ``title``, as whole words with the same capitals; an accent matches in
    either Unicode spelling (``é`` as one character, or ``e`` and a combining accent)."""
    if not words:
        return []
    spellings = (words, unicodedata.normalize("NFC", words), unicodedata.normalize("NFD", words))
    return [match.span() for match in re.finditer("|".join(map(whole_word_pattern, spellings)), title)]


def _wrap(font: Any, text: str, width: float) -> list[str]:
    """Greedy word wrap of ``text`` to ``width`` px (a word wider than that stays whole)."""
    lines: list[str] = []
    for word in text.split():
        if lines and font.getlength(f"{lines[-1]} {word}") <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def _balanced(font: Any, text: str, width: float) -> list[str]:
    """:func:`_wrap` with the narrowest width that keeps the same number of lines (even lines)."""
    lines = _wrap(font, text, width)
    best = lines
    narrower = width
    while narrower > width * 0.5:
        narrower *= 0.96
        tried = _wrap(font, text, narrower)
        if len(tried) != len(lines):
            break
        best = tried
    return best


def _fit_text(text: str, family: str, bold: bool, box_width: float, height: float, max_lines: int, sizes: range, leading: float) -> _TextBlock:
    """The largest size of ``sizes`` (descending) at which ``text`` wraps into at most
    ``max_lines`` lines of ``box_width`` px within ``height`` px; at the smallest size, the
    lines that fit (the last one cut with an ellipsis, ``cut``)."""
    px = sizes.start
    for px in sizes:
        font = _font(family, px, bold)
        lines = _balanced(font, text, box_width)
        if len(lines) <= max_lines and px * leading * len(lines) <= height and all(font.getlength(l) <= box_width for l in lines):
            return _TextBlock(font, px, lines, px * leading)
    font = _font(family, px, bold)
    lines = _wrap(font, text, box_width)
    room = max(1, min(max_lines, int(height // (px * leading))))
    cut = len(lines) > room or any(font.getlength(l) > box_width for l in lines)
    lines = lines[:room]
    if cut:
        last = lines[-1]
        while last and font.getlength(f"{last}…") > box_width:
            last = last[:-1].rstrip()
        lines[-1] = f"{last}…"
    return _TextBlock(font, px, lines, px * leading, cut)


def _icon_image(name: str, root: Path, px: int, color: str, background: str) -> Image.Image:
    """The icon drawn by Manim's camera (as in a render) on a ``px`` square of ``background``."""
    from manim import Camera, tempconfig

    from vidgen.icon_mobject import build_icon
    from vidgen.icons import available_icons, find_icon

    info = find_icon(name, available_icons(root))
    settings = {"pixel_width": px, "pixel_height": px, "frame_width": 1.0, "frame_height": 1.0, "background_color": background}
    with tempconfig(settings):
        camera = Camera()
        camera.capture_mobjects([build_icon(info, 1.0, color)])
        return camera.get_image().convert("RGB")


def _picture_behind(
    project: Project, spec: ThumbnailConfig, size: tuple[int, int], background: str, text: _Box, to_the_right: bool
) -> Image.Image:
    """``spec.image`` filling the card, under ``shade`` of ``background`` where the ``text`` is; the shade
    fades out right of it (``to_the_right``) or above it."""
    assert spec.image is not None
    backdrop = BackdropConfig(path=spec.image, shade=0, focus=spec.focus or (0.5, 0.5))
    picture = backdrop_pixels(backdrop, project.root / spec.image, background, *size, where="thumbnail.image")[..., :3]
    if to_the_right:
        distance = (np.arange(size[0]) - text.right) / (FADE_SHARE * size[0])
    else:
        distance = ((text.top - np.arange(size[1])) / (FADE_SHARE * size[1]))[:, None]
    fade = np.clip(distance, 0, 1)
    share = (_shade(spec) * (1 - fade * fade * (3 - 2 * fade)))[..., None]
    ground = np.array(hex_rgb(background)) * 255
    return Image.fromarray(np.round(picture * (1 - share) + ground * share).astype(np.uint8))


def _draw_visual(
    project: Project, spec: ThumbnailConfig, image: Image.Image, colors: Mapping[str, str], background: str, title_color: str, margin: int, side: bool
) -> None:
    """Draw the image or the icon on its disc on the card ``image``, right of the text (``side``) or above it."""
    width, height = image.size
    if spec.image is not None:
        panel = (round(0.58 * width), 0, width, height) if side else (0, 0, width, round(0.46 * height))
        picture = open_upright(project.root / spec.image).convert("RGBA")
        fitted = ImageOps.fit(picture, (panel[2] - panel[0], panel[3] - panel[1]), method=Image.Resampling.LANCZOS)
        image.paste(fitted, panel[:2], mask=fitted)  # the card shows through transparent parts
    elif spec.icon is not None:
        area = _Box(0.6 * width, margin, width - margin, height - margin) if side else _Box(margin, margin, width - margin, 0.44 * height)
        disc = round(min(area.width, area.height))
        cx, cy = (area.left + area.right) / 2, (area.top + area.bottom) / 2
        plate = colors.get("surface", background)
        ImageDraw.Draw(image).ellipse((cx - disc / 2, cy - disc / 2, cx + disc / 2, cy + disc / 2), fill=plate)
        icon_color = _readable(colors.get("primary", title_color), plate, 3.0, _strongest(plate, title_color))
        px = round(disc * 0.58)  # the square fits inside the disc
        image.paste(_icon_image(spec.icon, project.root, px, icon_color, plate), (round(cx - px / 2), round(cy - px / 2)))


def _shade(spec: ThumbnailConfig) -> float:
    return DEFAULT_SHADE if spec.shade is None else spec.shade


def _picture_contrast(color: str, lines: Sequence[_PlacedText], picture: np.ndarray) -> float:
    """The contrast of ``color`` with ``picture`` behind the worst of the ``lines`` (:data:`CONTRAST_PERCENTILE`)."""
    return min(float(np.percentile(pixel_contrasts(hex_rgb(color), line.pixels(picture)), CONTRAST_PERCENTILE)) for line in lines)


def _highlighted_title(
    title: str, block: _TextBlock, lines: list[_PlacedText], words: Sequence[str], colors: Sequence[str],
    contrast_with: Callable[[str, Sequence[_PlacedText]], float], ground_and_advice: str,
) -> tuple[list[tuple[_PlacedText, str | None]], str | None]:
    """The placed ``lines`` of the ``title``, cut so that every place of ``words`` is a part of its own with
    the first of ``colors`` that is readable there (``None``: the title's colour), and why nothing is highlighted, if so.
    ``ground_and_advice``: what is behind the title and what to change when no colour is readable there."""
    plain: list[tuple[_PlacedText, str | None]] = [(line, None) for line in lines]
    spans = [span for text in words for span in _word_spans(title, text)]
    if spans and has_rtl(title):
        return plain, "the title has right-to-left text"
    parts = [part for line, inside in zip(lines, block.line_spans(spans)) for part in (line.parts(inside) if inside else [(line, False)])]
    marked = [part for part, is_marked in parts if is_marked]
    if not marked:   # not asked for, or in the part of the title that was cut
        return plain, None
    chosen = next((color for color in colors if contrast_with(color, marked) >= MIN_CONTRAST), None)
    if chosen is None:
        return plain, f"no other colour of the theme's highlight, primary and accent reaches {MIN_CONTRAST:g}:1 on {ground_and_advice}"
    return [(part, chosen if is_marked else None) for part, is_marked in parts], None


def design_thumbnail(
    project: Project, theme: Theme, spec: ThumbnailConfig, size: tuple[int, int]
) -> tuple[Image.Image, dict[str, Any], list[ThumbnailCheck]]:
    """Draw a designed thumbnail of ``size``: the title (largest bold size that fits, at most 3
    lines; 4 in 9:16) with its ``highlight`` words in another colour, an accent bar, the subtitle, and the icon
    (on a ``surface`` disc) or image beside it (above it in portrait / square frames) or the image behind it.
    Returns the image, what it shows and the checks of its text at the small size (:data:`MIN_TITLE_SMALL_PX`,
    :data:`MIN_TEXT_SMALL_PX`), contrast (:data:`MIN_CONTRAST`), words (:data:`MAX_TITLE_WORDS`), fit,
    highlight and left-out symbols."""
    theme = _design_theme(theme, spec, project.config.format)
    missing, untranslated = _missing_highlights(project, spec, theme)
    image_problem = _image_problem(project, spec)
    problems = [*([image_problem] if image_problem is not None else []), *missing]
    if problems:
        raise VidgenError("\n".join(map(str, problems)))
    width, height = size
    short = min(width, height)
    side = width > 1.2 * height  # the visual beside the text (16:9), else above it
    behind = spec.layout == "behind"
    background = theme.color(spec.background) if spec.background is not None else theme.background
    colors = theme.colors
    title, title_left_out = _drawn_title(project, spec, theme)

    margin = round(0.075 * short)
    visual = spec.icon is not None or spec.image is not None
    if not visual:
        text = _Box(margin, margin, width - margin, height - margin)
    elif side:
        text = _Box(margin, margin, 0.58 * width - 0.6 * margin, height - margin)
    else:
        text = _Box(margin, 0.5 * height, width - margin, height - margin)

    sub_px = round(0.068 * short)
    gap = 0.045 * short
    bar_h = max(2, round(0.016 * short))
    subtitle, subtitle_left_out = None, []
    reserved = bar_h + 2 * gap
    if spec.subtitle is not None:
        subtitle_text, subtitle_left_out = _drawn_text(spec.subtitle, theme.font_for("body"), False)
        subtitle = _fit_text(subtitle_text, theme.font_for("body"), False, text.width, 2 * sub_px * 1.2 + 1, 2, range(sub_px, sub_px - 1, -1), 1.2)
        reserved += subtitle.height
    max_lines = 3 if side else 4
    title_sizes = range(round(0.2 * short), round(0.078 * short) - 1, -2)
    block = _fit_text(title, theme.font_for("heading"), True, text.width, text.height - reserved, max_lines, title_sizes, 1.08)

    if behind and not side:  # resting on the bottom margin
        y = text.bottom - block.height - reserved + (gap if subtitle is None else 0)
    else:
        y = text.top + max(0.0, (text.height - block.height - reserved) / 2)
    anchor, x = ("la", text.left) if side else ("ma", (text.left + text.right) / 2)
    title_lines = block.placed(x, y, anchor)
    bar_y = y + block.height + gap
    subtitle_lines = [] if subtitle is None else subtitle.placed(x, bar_y + bar_h + gap, anchor)

    contrast_with: Callable[[str, Sequence[_PlacedText]], float]
    if behind:
        shaded = _Box(text.left, y - gap, text.right, text.bottom)
        image = _picture_behind(project, spec, size, background, shaded, side)
        picture = np.asarray(image)
        contrast_with = lambda color, lines: _picture_contrast(color, lines, picture)  # noqa: E731
    else:
        image = Image.new("RGB", size, background)
        contrast_with = lambda color, lines: contrast_ratio(hex_rgb(color), hex_rgb(background))  # noqa: E731
    title_color = colors.get("text", "#FFFFFF")
    if contrast_with(title_color, title_lines) < MIN_CONTRAST:
        others = ("#000000", "#FFFFFF")
        title_color = max(others, key=lambda color: contrast_with(color, title_lines))
    accents = [colors[t] for t in ("highlight", "primary", "accent") if t in colors]
    subtitle_color = next((c for c in accents if subtitle_lines and contrast_with(c, subtitle_lines) >= MIN_CONTRAST), title_color)

    if not behind:
        _draw_visual(project, spec, image, colors, background, title_color, margin, side)
    marking_colors = [c for c in accents if c.upper() != title_color.upper()]
    if behind and any(contrast_ratio(hex_rgb(c), hex_rgb(background)) >= MIN_CONTRAST for c in marking_colors):
        ground_and_advice = f"the picture; raise shade (now {_shade(spec):g}) or move focus"
    else:   # more shade would not help
        ground_and_advice = f"{background}; choose another background or preset"
    title_parts, highlight_problem = _highlighted_title(
        title, block, title_lines, [_drawn_words(words, theme) for words in _highlights(spec).values()],
        marking_colors, contrast_with, ground_and_advice,
    )
    draw = ImageDraw.Draw(image)
    for part, color in title_parts:
        part.draw(draw, color or title_color)
    bar_w = round(0.22 * short)
    bar_x = x if anchor == "la" else x - bar_w / 2
    draw.rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), fill=colors.get("accent", title_color))
    for line in subtitle_lines:
        line.draw(draw, subtitle_color)

    factor = SMALL_LONG_SIDE / max(size)
    measured = {"title": contrast_with(title_color, title_lines)}
    if subtitle_lines:
        measured["subtitle"] = contrast_with(subtitle_color, subtitle_lines)
    checks = _design_checks(title, block, subtitle, title_color, subtitle_color, background, factor, (measured, _shade(spec)) if behind else None)
    checks += [ThumbnailCheck("highlight", "warning", message) for message in untranslated]
    if highlight_problem is not None:
        checks.append(ThumbnailCheck("highlight", "warning", f"the highlight is drawn in the title's colour: {highlight_problem}"))
    for what, left_out in (("title", title_left_out), ("subtitle", subtitle_left_out)):
        if left_out:
            checks.append(ThumbnailCheck("glyphs", "warning", f"the {what} is drawn without {' '.join(left_out)}, which its font cannot draw; reword it"))
    source = {
        "title": spec.title or project.config.title,
        "subtitle": spec.subtitle,
        "icon": spec.icon,
        "image": spec.image,
        "layout": spec.layout or "beside",
        "highlight": list(_highlights(spec).values()),
        "preset": spec.preset,
        "background": background,
        "title_px": block.px,
        "subtitle_px": None if subtitle is None else subtitle.px,
        "title_lines": block.lines,
    }
    return image, source, checks


def _design_checks(
    title: str, block: _TextBlock, subtitle: _TextBlock | None, title_color: str, subtitle_color: str, background: str, factor: float,
    on_picture: tuple[Mapping[str, float], float] | None = None,
) -> list[ThumbnailCheck]:
    """Text size at the small size, contrast, word count and fit of a designed thumbnail. ``on_picture``: the
    measured contrast of its ``title`` and ``subtitle`` with the picture behind them, and the ``shade`` on it."""
    checks: list[ThumbnailCheck] = []
    small = f"the small size ({SMALL_LONG_SIDE} px long side)"
    words = math.ceil(reading_words(title))
    if block.cut:
        checks.append(ThumbnailCheck("fit", "warning", f"the title does not fit in {block.px} px type and was cut ({words} words); shorten it"))
    if block.px * factor < MIN_TITLE_SMALL_PX:
        checks.append(
            ThumbnailCheck(
                "min_font", "warning",
                f"the title is {block.px * factor:.1f} px at {small} (needs {MIN_TITLE_SMALL_PX:g}); shorten it ({words} words)",
            )
        )
    if subtitle is not None and subtitle.px * factor < MIN_TEXT_SMALL_PX:
        checks.append(
            ThumbnailCheck("min_font", "warning", f"the subtitle is {subtitle.px * factor:.1f} px at {small} (needs {MIN_TEXT_SMALL_PX:g})")
        )
    texts = [("title", title_color)] + ([("subtitle", subtitle_color)] if subtitle is not None else [])
    for what, color in texts:
        ratio = contrast_ratio(hex_rgb(color), hex_rgb(background)) if on_picture is None else on_picture[0][what]
        if ratio < MIN_CONTRAST:
            message = f"the {what} {color} on {background if on_picture is None else 'the picture'}: {ratio:.2f}:1 (needs {MIN_CONTRAST:g}:1)"
            if on_picture is not None:
                message += f"; raise shade (now {on_picture[1]:g}) or move focus"
            checks.append(ThumbnailCheck("contrast", "warning", message))
    if words > MAX_TITLE_WORDS:
        checks.append(
            ThumbnailCheck("max_words", "info", f"the title has {words} words; thumbnails read best with {MAX_TITLE_WORDS} or fewer")
        )
    return checks
