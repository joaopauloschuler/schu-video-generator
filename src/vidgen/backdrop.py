"""``backdrop:``: a still picture behind the content of any scene. No manim.

The video's ``backdrop:`` counts for every scene; a scene's own changes it key by key
(:func:`scene_backdrop`). :class:`vidgen.scene.NarratedScene` gives the pixels
(:func:`backdrop_pixels`) to the camera as its background.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from vidgen.config import BackdropConfig, BackdropOverride, SceneConfig, VideoConfig
from vidgen.errors import Problem, VidgenError

#: The shorter side of the frame ``blur`` is given for.
BLUR_FRAME_SIDE = 1080


def video_backdrop(config: VideoConfig) -> BackdropConfig | None:
    """The video's ``backdrop:`` as a :class:`BackdropConfig` (``None`` without one, and for ``false``)."""
    value = config.backdrop
    if isinstance(value, str):
        return BackdropConfig(path=value)
    return value or None


def _own_keys(setting: str | BackdropOverride) -> dict[str, object]:
    """The keys a scene's ``backdrop:`` gives (a file alone is its ``path``)."""
    return {"path": setting} if isinstance(setting, str) else setting.model_dump(exclude_none=True)


def scene_backdrop(config: VideoConfig, scene: SceneConfig) -> BackdropConfig | None:
    """The backdrop of ``scene``: the video's changed by the keys of the scene's (``false``: none).
    ``focus`` belongs to its picture: a scene's own picture does not take the video's.
    ``ValueError`` when the scene asks for one and no picture is named."""
    base, setting = video_backdrop(config), scene.backdrop
    if setting is False:
        return None
    if setting is None or setting is True:
        if setting is True and base is None:
            raise ValueError("true, but the video has no backdrop: (give a picture file or {path: FILE})")
        return base
    own = _own_keys(setting)
    if base is None:
        if "path" not in own:
            raise ValueError("the video has no backdrop:, so this scene's needs a path")
        return BackdropConfig.model_validate(own)
    kept = base.model_dump(exclude={"focus"} if own.get("path", base.path) != base.path else None)
    return BackdropConfig.model_validate({**kept, **own})


def backdrop_setting_problems(config: VideoConfig) -> list[Problem]:
    """The scenes whose ``backdrop:`` names no picture; ``parse_config`` runs it."""
    problems = []
    for i, scene in enumerate(config.scenes):
        try:
            scene_backdrop(config, scene)
        except ValueError as exc:
            problems.append(Problem(f"scenes[{i}].backdrop", str(exc)))
    return problems


def picture_location(config: VideoConfig, index: int) -> str:
    """The config location of the picture file behind ``scenes[index]``, which has a backdrop."""
    where, setting = f"scenes[{index}].backdrop", config.scenes[index].backdrop
    if not isinstance(setting, (str, BackdropOverride)) or "path" not in _own_keys(setting):
        where, setting = "backdrop", config.backdrop
    return where if isinstance(setting, str) else f"{where}.path"


def backdrop_pixels(backdrop: BackdropConfig, picture: Path, background: str, width: int, height: int, *, where: str = "backdrop") -> np.ndarray:
    """The file ``picture`` (``backdrop.path``) as ``width`` x ``height`` RGBA pixels: upright, cropped to fill the
    frame, blurred, under ``shade`` of the colour ``background`` (hex), which also shows through
    the picture's transparent parts. :class:`VidgenError`, starting with ``where``, when the file cannot be read."""
    from PIL import Image, ImageFilter

    from vidgen.pictures import crop_to_fill, open_upright

    try:
        source = open_upright(picture).convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise VidgenError(f"{where}: cannot read the picture {backdrop.path}: {exc}") from None
    ground = Image.new("RGB", (width, height), background).convert("RGBA")   # opaque also for a colour with an alpha
    shown = Image.alpha_composite(ground, crop_to_fill(source, width, height, backdrop.focus))
    if backdrop.blur:
        shown = shown.filter(ImageFilter.GaussianBlur(backdrop.blur * min(width, height) / BLUR_FRAME_SIDE))
    return np.array(Image.blend(shown, ground, backdrop.shade))
