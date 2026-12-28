"""``backdrop:``: a picture or a clip behind the content of any scene. No manim.

The video's ``backdrop:`` counts for every scene; a scene's own changes it key by key
(:func:`scene_backdrop`). :class:`vidgen.scene.NarratedScene` gives a still picture's pixels
(:func:`backdrop_pixels`) to the camera as its background; :mod:`vidgen.backdrop_layer` draws one
that moves.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from pydantic import ValidationError

from vidgen.config import BackdropConfig, BackdropOverride, SceneConfig, VideoConfig
from vidgen.errors import Problem, VidgenError
from vidgen.validation import validation_problems

if TYPE_CHECKING:
    from PIL import Image

#: The shorter side of the frame ``blur`` is given for.
BLUR_FRAME_SIDE = 1080
#: The keys that belong to the video's picture or clip: a scene's own file does not take them.
_KEYS_OF_THE_FILE = {"focus", "start", "motion"}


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
    A scene's own picture or clip does not take the video's :data:`_KEYS_OF_THE_FILE`.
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
    kept = base.model_dump(exclude=_KEYS_OF_THE_FILE if own.get("path", base.path) != base.path else None)
    return BackdropConfig.model_validate({**kept, **own})


def backdrop_setting_problems(config: VideoConfig) -> list[Problem]:
    """The scenes whose ``backdrop:`` names no picture or does not fit the video's; ``parse_config`` runs it."""
    problems = []
    for i, scene in enumerate(config.scenes):
        try:
            scene_backdrop(config, scene)
        except ValidationError as exc:
            problems += validation_problems(exc, ("scenes", i, "backdrop"), BackdropConfig, noun="key")
        except ValueError as exc:
            problems.append(Problem(f"scenes[{i}].backdrop", str(exc)))
    return problems


def key_location(config: VideoConfig, index: int, key: str = "path") -> str:
    """The config location of the ``key`` of the backdrop of ``scenes[index]``, which has one."""
    where, setting = f"scenes[{index}].backdrop", config.scenes[index].backdrop
    if not isinstance(setting, (str, BackdropOverride)) or key not in _own_keys(setting):
        where, setting = "backdrop", config.backdrop
    return where if isinstance(setting, str) else f"{where}.{key}"


def treated(picture: Image.Image, backdrop: BackdropConfig, background: str) -> Image.Image:
    """The RGBA ``picture``, as large as it fills the frame, blurred and under ``shade`` of the colour
    ``background`` (hex), which also shows through its transparent parts. Opaque."""
    from PIL import Image, ImageFilter

    ground = Image.new("RGB", picture.size, background).convert("RGBA")   # opaque also for a colour with an alpha
    shown = Image.alpha_composite(ground, picture)
    if backdrop.blur:
        shown = shown.filter(ImageFilter.GaussianBlur(backdrop.blur * min(picture.size) / BLUR_FRAME_SIDE))
    return Image.blend(shown, ground, backdrop.shade)


def open_picture(backdrop: BackdropConfig, picture: Path, where: str = "backdrop") -> Image.Image:
    """The file ``picture`` (``backdrop.path``), upright, RGBA. :class:`VidgenError`, starting with
    ``where``, when it cannot be read."""
    from PIL import Image

    from vidgen.pictures import open_upright

    try:
        return open_upright(picture).convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise VidgenError(f"{where}: cannot read the picture {backdrop.path}: {exc}") from None


def backdrop_pixels(backdrop: BackdropConfig, picture: Path, background: str, width: int, height: int, *, where: str = "backdrop") -> np.ndarray:
    """The picture file ``picture`` (``backdrop.path``) as ``width`` x ``height`` RGBA pixels: cropped to
    fill the frame and :func:`treated`. For ``where`` see :func:`open_picture`."""
    from vidgen.pictures import crop_to_fill

    source = open_picture(backdrop, picture, where)
    return np.array(treated(crop_to_fill(source, width, height, backdrop.focus), backdrop, background))
