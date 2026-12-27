"""Which files under ``assets/`` cannot reach a scene's render, so that editing a picture renders
only the scenes that show it.

A wrongly reused render is worse than a needless one: a file is left out only when it is certain
that the scene does not read it, and in a project without extension code (which may open any file).
Built-in scenes open a picture only by the path the config gives; the exceptions are icons
(``assets/icons``, found by name), generated pictures (found by their key) and pages.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from vidgen.config import SceneConfig
from vidgen.imagegen import GenerateImage, image_request
from vidgen.project import Project
from vidgen.render.fingerprint import strings_in

#: Built-in scene types that show a page: it may load any file by a relative path.
PAGE_TYPES = frozenset({"web", "space", "3d"})

#: Files that refer to no other file and are read only where they are named.
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".mp4", ".mov", ".m4v", ".webm", ".mkv")

#: Files that file managers write into folders.
_FOLDER_FILES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})

_GENERATED = re.compile(r"generated/([0-9a-f]{16})\.\w+")


def _searchable(value: Any) -> str:
    """``value`` as JSON text in which names are found whatever their letter case."""
    return unicodedata.normalize("NFC", json.dumps(value, ensure_ascii=False)).casefold()


def _generated_keys(project: Project, spec: SceneConfig) -> set[str] | None:
    """The keys the scene's ``generate:`` picture may be stored under; ``None`` when it is invalid."""
    value = spec.params.get("generate")
    if value is None:
        return set()
    try:
        generate = GenerateImage.model_validate(value)
    except ValueError:
        return None
    return {image_request(project, generate, cartoon=cartoon).key for cartoon in (False, True)}


def unused_assets(project: Project, spec: SceneConfig, files: Iterable[str]) -> set[str]:
    """Those of ``files`` (paths relative to ``assets/``) whose contents the scene ``spec`` cannot
    use, in a project without extension code:

    - sounds in ``sfx/`` (mixed when the video is joined; a scene only asks which names exist),
      generated pictures of other keys and files of file managers, unless mentioned;
    - pictures and clips that another scene's params, beats or backdrop name, unless mentioned;
    - files that ``data:`` of a chart was read from, unless mentioned: the params have what they gave.

    Mentioned: the file's name is anywhere in the scene, in a setting of the whole video, or
    elsewhere in another scene (a crossfade draws the next scene's overlays).
    """
    files = list(files)
    if spec.type in PAGE_TYPES or not files:
        return set()
    shared = project.config.model_dump(mode="json", exclude={"variants"})
    own: list[Any] = []
    named_by_scenes: set[str] = set()
    for scene in shared["scenes"]:
        content = [scene.pop("params"), scene.pop("beats"), scene.pop("backdrop")]
        named_by_scenes.update(strings_in(content))
        if scene["id"] == spec.id:
            own = content
    text = _searchable([shared, own])
    keys = _generated_keys(project, spec)

    def unused(rel: str) -> bool:
        name = rel.rsplit("/", 1)[-1]
        if _searchable(name)[1:-1] in text:
            return False
        if project.root / "assets" / rel in project.data_files:
            return True
        generated = _GENERATED.fullmatch(rel)
        if generated:
            return keys is not None and generated[1] not in keys
        if rel.startswith("sfx/") or name in _FOLDER_FILES:
            return True
        if rel.casefold().startswith("icons/") or not name.lower().endswith(PICTURE_SUFFIXES):
            return False
        return f"assets/{rel}" in named_by_scenes

    return {rel for rel in files if unused(rel)}
