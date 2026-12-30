"""Replacing output files safely, also on Windows, reading the user's text files, a file's SHA-256 and vidgen's cache folder.

On Windows a file that another program has open (a video player showing the last render, an
editor, a virus scanner looking at a new file) usually cannot be replaced or deleted:
``os.replace`` raises ``PermissionError``. :func:`replace_file` retries briefly (scanners let go
quickly) and then raises a :class:`VidgenError` that says what to do.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path

from vidgen.errors import VidgenError

#: Waits (seconds) between attempts when the target is locked; about 1.5 s in total.
RETRY_DELAYS: tuple[float, ...] = (0.1, 0.2, 0.4, 0.8)
#: Environment variable that moves vidgen's cache folder.
CACHE_ENV = "VIDGEN_CACHE_DIR"


def _umask() -> int:
    """The process's umask (read once, at import, when no other thread creates files yet)."""
    mask = os.umask(0)
    os.umask(mask)
    return mask


#: The mode of a file written here, as ``open()`` would create it (``mkstemp`` alone gives 0o600).
FILE_MODE = 0o666 & ~_umask()


def locked_message(path: Path, exc: OSError) -> str:
    """The error shown when ``path`` cannot be written because another program holds it."""
    reason = exc.strerror or str(exc)
    return f"cannot write {path} ({reason}); is it open in another program, e.g. a video player? Close it and try again"


def replace_file(src: Path, dst: Path) -> None:
    """``os.replace(src, dst)``, retried for a moment while ``dst`` is locked.

    Raises :class:`VidgenError` if ``dst`` stays locked; ``src`` is left in place then.
    """
    for delay in (*RETRY_DELAYS, None):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            if delay is None:
                raise VidgenError(locked_message(dst, exc)) from None
            time.sleep(delay)


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Write ``data`` to a temporary file next to ``path``, then replace ``path`` with it.

    ``path`` is either left untouched or fully written; the temporary file is removed on failure.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if os.name != "nt":
            tmp.chmod(FILE_MODE)
        replace_file(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_text_atomic(path: Path, text: str) -> None:
    """:func:`write_bytes_atomic` for UTF-8 text (``\\n`` line endings on every platform)."""
    write_bytes_atomic(path, text.encode("utf-8"))


def git_ignored_folder(parent: Path, name: str) -> Path:
    """``<parent>/<name>``, made with a ``.gitignore`` that keeps it out of git."""
    folder = parent / name
    if not (folder / ".gitignore").is_file():
        write_bytes_atomic(folder / ".gitignore", b"*\n")
    return folder


def read_user_text(path: Path, name: str | None = None) -> str:
    """The text of a user's UTF-8 file, without its byte order mark. A file that is not UTF-8 or
    cannot be read raises :class:`VidgenError` starting with ``name``, the path as the config
    writes it (default: ``path``)."""
    shown = name if name is not None else str(path)
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        line = exc.object.count(b"\n", 0, exc.start) + 1
        raise VidgenError(f'{shown}: not UTF-8 text (line {line}); save it as UTF-8 (Excel: "CSV UTF-8")') from None
    except OSError as exc:
        raise VidgenError(f"{shown}: cannot read the file ({exc.strerror or exc})") from None


def file_stamp(path: Path) -> tuple[int, int, int]:
    """``(size, mtime_ns, inode)`` of ``path``, a cheap cache key for its content. A rewrite
    within one tick of a coarse file-system clock (Windows) keeps the mtime; a changed size, or
    the new inode every :func:`write_bytes_atomic` gives, still tells it apart (an in-place
    rewrite to the same size does not). Raises ``OSError`` when ``path`` cannot be read."""
    st = path.stat()
    return st.st_size, st.st_mtime_ns, st.st_ino


def file_sha256(path: Path) -> str:
    """The SHA-256 of ``path``'s bytes, in hex."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def cache_dir() -> Path:
    """vidgen's cache folder: ``VIDGEN_CACHE_DIR``, else ``%LOCALAPPDATA%\\vidgen`` on Windows,
    ``~/Library/Caches/vidgen`` on macOS, ``$XDG_CACHE_HOME/vidgen`` or ``~/.cache/vidgen``
    elsewhere. Only returns the path."""
    if os.environ.get(CACHE_ENV):
        return Path(os.environ[CACHE_ENV])
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "vidgen"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "vidgen"
    base = Path(os.environ["XDG_CACHE_HOME"]) if os.environ.get("XDG_CACHE_HOME") else Path.home() / ".cache"
    return base / "vidgen"


def remove_file(path: Path) -> None:
    """Delete ``path`` if it exists; a locked file becomes a :class:`VidgenError`."""
    for delay in (*RETRY_DELAYS, None):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError as exc:
            if delay is None:
                raise VidgenError(locked_message(path, exc)) from None
            time.sleep(delay)
