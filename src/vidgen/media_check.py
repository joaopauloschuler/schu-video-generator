"""Whether a picture or sound file a project names can be read to its end, and in plain words why
not: an empty file, a web page saved under a picture's name, a Git LFS pointer, a cut-off download.

``vidgen validate`` and the checks before a render ask here. Each file is decoded once per process
and version (:func:`vidgen.fileio.file_stamp`); only the answer is kept, never pixels or samples.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from vidgen.errors import VidgenError
from vidgen.fileio import file_stamp
from vidgen.speech import audio_duration

#: File types accepted as video clips (anything PyAV decodes works; these are checked by validate).
CLIP_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
#: How a Git LFS pointer file begins.
_LFS_POINTER = b"version https://git-lfs.github.com/spec/"
#: How a web page begins, after an XML declaration and comments. An SVG's first tag is ``<svg``.
_WEB_PAGE = re.compile(rb"(?:\s|<\?xml[^>]*>|<!--(?:(?!-->).)*-->)*<(?:!doctype\s+html|html|head|body|script|meta|title)\b", re.IGNORECASE | re.DOTALL)
#: A JPEG is decoded at this fraction of its size: all its data is still read, in less time.
_DRAFT_FRACTION = 8


def disguise(path: Path) -> str | None:
    """What the file is instead of the media its name promises, with the way to get the real one;
    ``None`` when its first bytes show nothing of the kind or cannot be read."""
    try:
        with path.open("rb") as file:
            start = file.read(512)
    except OSError:
        return None
    if not start:
        return "the file is empty"
    if start.startswith(_LFS_POINTER):
        return "it is a Git LFS pointer, not the file itself: run `git lfs pull`"
    if _WEB_PAGE.match(start.removeprefix(b"\xef\xbb\xbf")):
        return "it is a web page, not the file itself (the download saved an HTML page): download it again"
    return None


@lru_cache(maxsize=1024)
def _picture_problem(path: Path, stamp: tuple[int, int, int]) -> str | None:
    from PIL import Image

    problem = disguise(path)
    if problem is not None:
        return problem
    try:
        with Image.open(path) as image:
            image.draft(None, (max(1, image.width // _DRAFT_FRACTION), max(1, image.height // _DRAFT_FRACTION)))
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:   # what Pillow raises for broken files
        return str(exc)
    return None


def picture_problem(path: Path) -> str | None:
    """Why the picture file ``path`` (not an SVG) cannot be drawn; ``None`` when all of it decodes."""
    try:
        return _picture_problem(path, file_stamp(path))
    except OSError as exc:
        return exc.strerror or str(exc)


@lru_cache(maxsize=1024)
def _read_audio(path: Path, stamp: tuple[int, int, int]) -> tuple[float, str | None]:
    problem = disguise(path)
    if problem is not None:
        return 0.0, problem
    try:
        return audio_duration(path), None
    except VidgenError as exc:
        reason = getattr(exc.__context__, "strerror", None)   # ffmpeg's, without its number and the whole path
        return 0.0, reason or str(exc).removeprefix(f"cannot read audio file {path}: ")


def read_audio(path: Path) -> tuple[float, str | None]:
    """The length in seconds of the audio file ``path`` and ``None``, or 0 and why it cannot be played."""
    try:
        return _read_audio(path, file_stamp(path))
    except OSError as exc:
        return 0.0, exc.strerror or str(exc)
