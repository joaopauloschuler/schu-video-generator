"""Orbit data for ``web`` scenes with ``orbit_data:``: the cache and its key. The data itself is made by
:mod:`vidgen.scenes.orbit_data` (with the ``orbit`` scene's model); ``data/web/orbits.js`` turns it into ``ctx.orbits``."""

from __future__ import annotations

import json
from typing import Any

from vidgen.fileio import write_text_atomic
from vidgen.web.helper_files import json_digest, source_digest

#: Where the data is kept, under the project's build folder.
CACHE_FOLDER = "orbits"
#: The source files the data is made from (their contents are in the cache key).
_SOURCES = ("orbits", "scenes/orbit_parts.py", "scenes/orbit_sky.py", "scenes/orbit_systems.py", "scenes/orbit_data.py")


def orbit_data_key(settings: Any, fps: int, frames: int, scene_frames: int) -> str:
    """The cache key (SHA-256 hex) of a scene's orbit data: the settings
    (:class:`~vidgen.scenes.orbit_data.OrbitData`), the frame rate, the frames drawn and the
    scene's own frames, the data version, vidgen's version and the orbit code."""
    from vidgen import __version__
    from vidgen.scenes.orbit_data import ORBIT_DATA_VERSION

    inputs = {"version": ORBIT_DATA_VERSION, "vidgen": __version__, "source": source_digest(_SOURCES), "fps": fps, "frames": frames,
              "scene_frames": scene_frames, "settings": settings.model_dump(mode="json")}
    return json_digest(inputs)


def scene_orbit_data(project: Any, settings: Any, fps: int, frames: int, scene_frames: int) -> dict[str, Any]:
    """``ctx.orbits`` of a scene as the page is given it
    (:func:`vidgen.scenes.orbit_data.make_orbit_data`), kept in ``build/orbits/orbit-data-<key>.json``."""
    from vidgen.scenes import orbit_data

    key = orbit_data_key(settings, fps, frames, scene_frames)
    cached = project.build_dir / CACHE_FOLDER / f"orbit-data-{key}.json"
    if cached.is_file():
        try:
            return json.loads(cached.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass  # damaged: made again
    data = orbit_data.make_orbit_data(settings, fps, frames, scene_frames)
    write_text_atomic(cached, json.dumps(data, separators=(",", ":")) + "\n")
    return data


__all__ = ["CACHE_FOLDER", "orbit_data_key", "scene_orbit_data"]
