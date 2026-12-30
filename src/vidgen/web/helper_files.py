"""The scripts that give a page ``ctx.music``, ``ctx.orbits``, ``ctx.flight`` and ``ctx.voice``, and the digests in the keys
of what is kept: a page's clip and the data its page is given."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from vidgen.fileio import file_sha256

_PACKAGE = Path(__file__).resolve().parent.parent
#: The script of each kind of data a page can be given.
HELPER_FILES: dict[str, Path] = {
    name: _PACKAGE / "data" / "web" / file
    for name, file in {"music": "music.js", "orbits": "orbits.js", "flights": "flight.js", "voice": "voice.js"}.items()
}


def helper_source(name: str) -> str:
    """The text of a page helper of :data:`HELPER_FILES`."""
    return HELPER_FILES[name].read_text(encoding="utf-8")


def helper_digest(name: str) -> str:
    """The SHA-256 of a page helper, for the key of the clips drawn with it."""
    return file_sha256(HELPER_FILES[name])


def json_digest(value: Any) -> str:
    """The SHA-256 of ``value`` as compact JSON with sorted keys."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def source_digest(sources: Iterable[str]) -> str:
    """The SHA-256 of vidgen's own ``sources`` (Python files, or folders of them, relative to the package), names and contents."""
    h = hashlib.sha256()
    for rel in sources:
        path = _PACKAGE / rel
        for p in sorted(path.rglob("*.py")) if path.is_dir() else [path]:
            h.update(p.relative_to(_PACKAGE).as_posix().encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


__all__ = ["HELPER_FILES", "helper_digest", "helper_source", "json_digest", "source_digest"]
