"""The project files a scene's Python code opens while it is drawn, seen by a Python audit hook.

The worker keeps them in the scene's timings (``render.opened``: path and SHA-256, ``None`` for a
missing file) when the project has extension code; the render fingerprint compares them with the
files as they are now. Files opened by native libraries or by other programs are not seen.
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.util import source_from_cache
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fonts import PROJECT_FONTS_FOLDER
from vidgen.includes import project_relative
from vidgen.project import CONFIG_SUFFIXES, DEFAULT_OUTPUT_DIR, Project, is_project_config, read_config_file
from vidgen.soundfont import file_sha256

_PACKAGE_DIR = Path(__file__).resolve().parent.parent
#: The flags of an ``open`` that may change the file.
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND

#: Path -> size, modification time and SHA-256 (:func:`contents_sha`).
_HASHES: dict[Path, tuple[int, int, str]] = {}


def contents_sha(path: Path) -> str | None:
    """The SHA-256 of the file at ``path`` (``None``: missing or not a readable file), hashed again only
    when its size or modification time changed: every scene of a video may read the same large file."""
    try:
        if not path.is_file():
            return None
        stat = path.stat()
        known = _HASHES.get(path)
        if known is None or known[:2] != (stat.st_size, stat.st_mtime_ns):
            known = _HASHES[path] = (stat.st_size, stat.st_mtime_ns, file_sha256(path))
    except (OSError, ValueError):
        return None
    return known[2]


def _absolute(path: Any) -> Path:
    return Path(os.path.abspath(os.fsdecode(path)))


def _config_files(project: Project) -> set[Path]:
    """The project's config with the files merged into it, the variants' too: the fingerprint has what they say."""
    configs = (project.base_config, project.config)
    names = [name for config in configs for name in (*config.pronunciation_files, config.translations)]
    for override in project.base_config.variants.values():
        listed = override.get("pronunciation_file")
        names += [override.get("translations"), *(listed if isinstance(listed, list) else [listed])]
    return {_absolute(path) for path in (project.config_file, *project.included_files, *(project.root / name for name in names if isinstance(name, str)))}


class OpenedFiles:
    """Collects the files of ``project`` and of its extension folders that Python opens while
    :func:`recording`, except those the fingerprint tracks anyway and those the code writes or deletes itself."""

    def __init__(self, project: Project) -> None:
        self._root = root = project.root
        self._extension_dirs = [_absolute(folder) for folder in project.extension_dirs]
        self._roots = [_absolute(root), *self._extension_dirs]
        written = (project.build_dir, root / (project.config.output_dir or DEFAULT_OUTPUT_DIR), project.exports_dir)
        installed = (Path(sys.prefix), _PACKAGE_DIR)
        # a folder that holds the project (output_dir: ..) leaves nothing out
        self._left_out = [folder for folder in map(_absolute, (*written, *installed)) if not self._roots[0].is_relative_to(folder)]
        self._left_out += [_absolute(root / name) for name in ("audio", "assets", PROJECT_FONTS_FOLDER)]
        self._config_files = _config_files(project)
        self._hashes: dict[Path, str | None] = {}
        self._written: set[Path] = set()

    def _counts(self, file: Path) -> bool:
        """Whether ``file`` may be a data file or module of the project."""
        if file in self._config_files or any(file.is_relative_to(folder) for folder in self._left_out):
            return False
        if file.suffix == ".py" and any(file.is_relative_to(folder) for folder in self._extension_dirs):
            return False
        inside = [file.relative_to(root).parts for root in self._roots if file.is_relative_to(root)]
        return any(not any(part.startswith(".") or part in ("__pycache__", "site-packages") for part in parts) for parts in inside)

    def note(self, event: str, args: tuple[Any, ...]) -> None:
        """Take in an audit event ``open`` or ``os.rename``."""
        if event == "os.rename":   # also os.replace
            _, target, _, folder_descriptor = args
            if folder_descriptor == -1:
                self._written.add(_absolute(target))
            return
        path, mode, flags = args
        if isinstance(path, int):   # a file descriptor
            return
        if flags & _WRITE_FLAGS:
            if mode is not None or os.path.isabs(path):
                self._written.add(_absolute(path))
            return
        if mode is None:   # os.open: the path may be relative to a folder descriptor
            return
        file = _absolute(path)
        if file.suffix == ".pyc":
            try:   # a module imported from its compiled copy
                file = Path(source_from_cache(str(file)))
            except ValueError:   # a compiled module without its source
                pass
        if file not in self._hashes and file not in self._written and self._counts(file):
            self._hashes[file] = contents_sha(file)

    def _is_other_config(self, file: Path) -> bool:
        """Whether ``file`` is another video's config beside this one."""
        if file.parent != self._roots[0] or file.suffix.lower() not in CONFIG_SUFFIXES or not file.is_file():
            return False
        try:
            return is_project_config(read_config_file(file))
        except (VidgenError, ValueError, RecursionError):
            return False

    def found(self) -> dict[str, str | None]:
        """Each file's path from the project folder -> its SHA-256 when it was first opened (``None``: missing)."""
        # a file read and gone since is a temporary one that another program wrote (ffmpeg's picture)
        return {project_relative(file, self._root): sha for file, sha in sorted(self._hashes.items())
                if file not in self._written and (sha is None or file.exists()) and not self._is_other_config(file)}


_active: OpenedFiles | None = None
_installed = False
_in_hook = threading.local()


def _audit(event: str, args: tuple[Any, ...]) -> None:
    files = _active   # another thread may end the recording meanwhile
    if files is None or event not in ("open", "os.rename") or getattr(_in_hook, "busy", False):
        return
    _in_hook.busy = True   # hashing opens files too
    try:
        files.note(event, args)
    except (OSError, ValueError, TypeError):   # an odd path must not stop the code that opens it
        pass
    finally:
        _in_hook.busy = False


@contextmanager
def recording(files: OpenedFiles | None) -> Iterator[None]:
    """Let ``files`` note what this process opens inside the block (``None``: nothing is noted); it may be
    entered again to go on with the same files."""
    global _active, _installed
    if files is not None and not _installed:
        sys.addaudithook(_audit)   # once: Python cannot remove a hook
        _installed = True
    before, _active = _active, files
    try:
        yield
    finally:
        _active = before
