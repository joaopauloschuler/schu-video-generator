"""Locks that keep two vidgen processes from writing the same folder.

The operating system releases a lock when its owner ends, however it ends. Lock files are never
deleted: a process could then lock a new file while another still holds the deleted one.
"""

from __future__ import annotations

import errno
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from vidgen.errors import VidgenError

log = logging.getLogger("vidgen.filelock")

#: The folder of a project's lock files, in its build folder.
LOCKS_DIR = ".locks"
_HELD_ERRORS = frozenset({errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK})
#: Where the owner's process number starts: Windows lets no other process read the locked byte 0.
_OWNER_OFFSET = 1


def try_lock(fd: int) -> bool:
    """Take the lock of the newly opened file ``fd`` without waiting; False when another open
    file holds it. Raises ``OSError`` when the file cannot be locked at all."""
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in _HELD_ERRORS:
            return False
        raise
    return True


def _release(fd: int) -> None:
    """Unlock and close ``fd``. Closing alone can release the lock late: Windows says so, and a
    child process being started holds a copy of ``fd`` for a moment."""
    with suppress(OSError):
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


def _write_owner(fd: int) -> None:
    """Record this process's number in the locked file ``fd``."""
    with suppress(OSError):   # the lock holds without it
        os.ftruncate(fd, 0)
        os.lseek(fd, _OWNER_OFFSET, os.SEEK_SET)
        os.write(fd, str(os.getpid()).encode("ascii"))


def _read_owner(fd: int) -> str:
    """The process number in the lock file ``fd``; empty when it holds none."""
    try:
        os.lseek(fd, _OWNER_OFFSET, os.SEEK_SET)
        owner = os.read(fd, 32).decode("ascii", errors="replace")
    except OSError:
        return ""
    return owner if owner.isdecimal() else ""


def _acquire(path: Path, what: str) -> int | None:
    """The open, locked file ``path``; ``None`` (with a warning) when it cannot be locked."""
    fd = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o666)
        is_free = try_lock(fd)
    except OSError as exc:
        if fd is not None:
            os.close(fd)
        log.warning("cannot lock %s (%s): do not start a second run of vidgen that writes %s", path, exc.strerror or exc, what,
                    extra={"machine": True})
        return None
    if is_free:
        _write_owner(fd)
        return fd
    owner = _read_owner(fd)
    os.close(fd)
    process = f" (process {owner})" if owner else ""
    raise VidgenError(f"another run of vidgen{process} is writing {what}; wait for it to finish, or stop it")


@dataclass
class _HeldLock:
    """A lock this process holds (``fd`` ``None``: the file could not be locked), ``uses`` times."""

    fd: int | None
    uses: int = 0


_held_locks: dict[Path, _HeldLock] = {}
_held_locks_guard = threading.Lock()


@contextmanager
def folder_lock(path: Path, what: str) -> Iterator[None]:
    """Hold the lock file ``path`` (created when missing) of the folder ``what`` names; raises
    :class:`VidgenError` when another process holds it. This process may take it again while it
    holds it. Where locking does not work, warns and goes on without the lock."""
    key = path.resolve()
    with _held_locks_guard:
        lock = _held_locks.get(key)
        if lock is None:
            lock = _held_locks[key] = _HeldLock(_acquire(path, what))
        lock.uses += 1
    try:
        yield
    finally:
        with _held_locks_guard:
            lock.uses -= 1
            if not lock.uses:
                del _held_locks[key]
                if lock.fd is not None:
                    _release(lock.fd)
