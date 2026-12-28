"""``redact:`` of ``screenshot``, ``image`` and ``video_clip``: areas whose pixels are replaced
before anything draws the picture, so that zooms, magnifiers, crops, dissolves, stills and exports
never have the hidden pixels.

:class:`Redaction` and :class:`ClipRedaction` are the params, :func:`redacted_areas` checks them
and gives the :class:`RedactedArea` objects that :func:`redact_pixels` paints (still pictures:
:func:`redact_picture`; clips: ``vidgen.clips.ClipReader``).
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
from pydantic import Field, model_validator

from vidgen.errors import Problem, VidgenError
from vidgen.scene import SceneParams

if TYPE_CHECKING:
    from pathlib import Path

    from vidgen.project import Project

RedactStyle = Literal["solid", "pixelate"]

#: Most blocks of a pixelated area along its longer side.
MAX_BLOCKS = 12
#: Smallest block in pixels, so that a small area is not left as good as sharp.
MIN_BLOCK = 8.0
#: An area may pass the picture's edge by this share of it: fractions rounded to 3 decimals.
EDGE_TOLERANCE = 1e-4


class Redaction(SceneParams):
    """An area to hide: ``{area, style}``, or just the area ``[x, y, w, h]``."""

    also_accepts = (list,)

    area: list[float] = Field(min_length=4, max_length=4)
    """[x, y, w, h] from the picture's top-left corner, in the scene's units (fractions 0-1, or pixels with units: px)."""
    style: RedactStyle = "solid"
    """solid (opaque black) or pixelate (at most 12 blocks along the longer side; blocks can still be guessed from: use solid for secrets)."""

    @model_validator(mode="before")
    @classmethod
    def _from_area(cls, data: Any) -> Any:
        if isinstance(data, list):
            return {"area": data}
        if isinstance(data, (int, float, str)):
            raise ValueError("redact is a list of areas, each [x, y, w, h] or {area: [x, y, w, h], style: ...}")
        return data

    @model_validator(mode="after")
    def _has_a_size(self) -> Redaction:
        x, y, w, h = self.area
        if x < 0 or y < 0:
            raise ValueError("area: coordinates cannot be negative")
        if w <= 0 or h <= 0:
            raise ValueError("area: the width and height must be more than 0")
        return self

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """The area alone is also a redaction (JSON Schema ``anyOf``)."""
        full = handler(core_schema)
        return {"anyOf": [full, handler.resolve_ref_schema(full)["properties"]["area"]]}


class ClipRedaction(Redaction):
    """An area of a clip to hide: ``{area, style, from, to}``, or just the area (all the time)."""

    from_: float | None = Field(default=None, ge=0.0, alias="from")
    """Seconds of the file from which the area is hidden (default: the start). Every frame on screen at some moment from here to to:, and one frame more at each end, is redacted."""
    to: float | None = Field(default=None, gt=0.0)
    """Seconds of the file up to which the area is hidden (default: the end)."""

    @model_validator(mode="after")
    def _in_order(self) -> ClipRedaction:
        if self.from_ is not None and self.to is not None and self.from_ >= self.to:
            raise ValueError(f"from: {self.from_:g} s is not before to: {self.to:g} s")
        return self


@dataclass(frozen=True)
class RedactedArea:
    """An area to hide, in fractions of the upright picture, from file second ``start`` to ``end``."""

    x: float
    y: float
    w: float
    h: float
    style: RedactStyle = "solid"
    start: float = -math.inf
    end: float = math.inf


def redact_problems(
    redact: Sequence[Redaction], units: str, size: tuple[int, int], plays: tuple[float, float] | None = None, word: str = "image"
) -> list[str]:
    """What keeps ``redact`` from hiding what it names in a picture of ``size`` (width, height)
    pixels: areas outside it, and times outside ``plays``, the seconds of the clip that play."""
    limits = (1.0, 1.0) if units == "fraction" else (float(size[0]), float(size[1]))
    problems: list[str] = []
    for k, item in enumerate(redact):
        x, y, w, h = item.area
        if any(at >= limit or at + extent > limit * (1 + EDGE_TOLERANCE) for at, extent, limit in ((x, w, limits[0]), (y, h, limits[1]))):
            inside = "fractions 0-1; use units: px for pixels" if units == "fraction" else f"{size[0]} x {size[1]} px"
            problems.append(f"redact[{k}].area: {item.area} is not inside the {word} ({inside})")
        if plays is None or not isinstance(item, ClipRedaction):
            continue
        played = f"the part of the file that plays ({plays[0]:g}-{plays[1]:g} s)"
        if item.from_ is not None and item.from_ >= plays[1]:
            problems.append(f"redact[{k}].from: {item.from_:g} s is after {played}; from and to are seconds of the file")
        if item.to is not None and item.to <= plays[0]:
            problems.append(f"redact[{k}].to: {item.to:g} s is before {played}; from and to are seconds of the file")
    return problems


def redacted_areas(
    redact: Sequence[Redaction], units: str, size: tuple[int, int], plays: tuple[float, float] | None = None, word: str = "image"
) -> tuple[RedactedArea, ...]:
    """``redact`` as fractions of a picture of ``size`` pixels. Raises :class:`VidgenError` for the
    first of :func:`redact_problems`, so that no picture is shown with an area left out."""
    problems = redact_problems(redact, units, size, plays, word)
    if problems:
        raise VidgenError(problems[0])
    width, height = (1.0, 1.0) if units == "fraction" else size
    areas = []
    for item in redact:
        x, y, w, h = item.area
        start = getattr(item, "from_", None)
        end = getattr(item, "to", None)
        areas.append(RedactedArea(
            x / width, y / height, w / width, h / height, item.style, -math.inf if start is None else start, math.inf if end is None else end,
        ))
    return tuple(areas)


def redact_pixels(
    pixels: np.ndarray, areas: Sequence[RedactedArea], *, picture: tuple[int, int] | None = None, origin: tuple[int, int] = (0, 0),
    margin: float = 0.0, block: float = MIN_BLOCK,
) -> np.ndarray:
    """``pixels`` (RGBA, uint8) with ``areas`` hidden, as a new array. ``pixels`` is the part at
    ``origin`` (x, y) of a picture of ``picture`` (width, height) pixels (default: all of it);
    every area grows by ``margin`` pixels each way; ``block`` is the smallest pixelated block."""
    out = pixels.copy()
    width, height = picture or (pixels.shape[1], pixels.shape[0])
    # solid first, so that no block averages a pixel of a solid area; and last, so that none covers it
    for style in ("solid", "pixelate", "solid"):
        for area in areas:
            if area.style != style:
                continue
            x0, x1 = _covered(area.x, area.w, width, margin, origin[0])
            y0, y1 = _covered(area.y, area.h, height, margin, origin[1])
            if style == "solid":
                out[max(y0, 0) : max(y1, 0), max(x0, 0) : max(x1, 0)] = (0, 0, 0, 255)
            else:
                _pixelate(out, (x0, y0, x1, y1), max(math.ceil(max(x1 - x0, y1 - y0) / MAX_BLOCKS), math.ceil(block)))
    return out


def redact_picture(pixels: np.ndarray, redact: Sequence[Redaction], units: str = "fraction") -> np.ndarray:
    """The whole still picture ``pixels`` (RGBA, uint8) with the areas ``redact`` hidden, as a new array.
    Raises :class:`VidgenError` for an area outside it."""
    return redact_pixels(pixels, redacted_areas(redact, units, (pixels.shape[1], pixels.shape[0])))


def _covered(at: float, extent: float, length: int, margin: float, origin: int) -> tuple[int, int]:
    """The first pixel and the one after the last that an area touches along one axis, counted from ``origin``."""
    # 1e-6 of a pixel: 0.3 x 160 px is 48, not 48.000000000000007
    first = min(math.floor(max(at * length - margin, 0.0) + 1e-6), length - 1)
    after = math.ceil(min((at + extent) * length + margin, float(length)) - 1e-6)
    return first - origin, max(after, first + 1) - origin


def _pixelate(pixels: np.ndarray, box: tuple[int, int, int, int], side: int) -> None:
    """Give each block of ``side`` pixels of ``box`` (x0, y0, x1, y1; it may pass the edges of
    ``pixels``) its mean colour, weighted by opacity, in place."""
    x0, y0, x1, y1 = box
    for top in range(y0, y1, side):
        for left in range(x0, x1, side):
            block = pixels[max(top, 0) : max(min(top + side, y1), 0), max(left, 0) : max(min(left + side, x1), 0)]
            if not block.size:
                continue
            alpha = block[..., 3:].astype(np.float64)
            total = float(alpha.sum())
            block[..., :3] = np.rint((block[..., :3] * alpha).sum(axis=(0, 1)) / total) if total else 0
            block[..., 3] = round(float(alpha.mean()))


def redact_warnings(project: Project) -> list[str]:
    """One warning per place of the project that shows a redacted picture or clip without
    ``redact:``, and per clip that goes on from a redacted one with nothing redacted itself."""
    scenes = project.source_data.get("scenes") or []
    params = [scene.get("params") or {} for scene in scenes]
    hidden_in: dict[Path, str] = {}   # redacted file -> the first scene that redacts it
    redacted_at: set[str] = set()   # the config locations that show one redacted
    for k, given in enumerate(params):
        if not given.get("redact"):
            continue
        steps = given.get("steps") if isinstance(given.get("steps"), list) else []
        named = {"path": given.get("path"), **{f"steps[{j}].path": step.get("path") for j, step in enumerate(steps) if isinstance(step, dict)}}
        for where, name in named.items():
            path = project.named_file(name) if isinstance(name, str) else None
            if path is not None:
                hidden_in.setdefault(path.resolve(), str(scenes[k].get("id")))
                redacted_at.add(f"scenes[{k}].params.{where}")
    found = [
        Problem(where, f"shows the file that scene '{hidden_in[path.resolve()]}' redacts, without redact:")
        for path, where in _shown_files(project) if path.resolve() in hidden_in and where not in redacted_at
    ] if hidden_in else []
    for k in range(1, len(scenes)):
        goes_on = params[k].get("match_previous") or params[k].get("continues")
        if goes_on and params[k - 1].get("redact") and not params[k].get("redact"):
            found.append(Problem(f"scenes[{k}].params", f"goes on from the clip of scene '{scenes[k - 1].get('id')}', which has redact:, and has none itself"))
    return [str(problem) for problem in project.attributed(found)]


def _shown_files(project: Project) -> Iterator[tuple[Path, str]]:
    """The files the config names and the generated takes laid over beats, each with where."""
    from vidgen.output_guard import config_files
    from vidgen.videogen.compose import scene_placements

    yield from config_files(project)
    try:
        placements = scene_placements(project)
    except VidgenError:   # reported by the check of the shots
        return
    for placed in placements:
        yield placed.take, f"the take of shot '{placed.shot}' over scene '{placed.scene}'"
