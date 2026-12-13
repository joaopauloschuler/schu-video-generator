"""vidgen.fileio: an atomic write gives the file the mode an ordinary write would; file stamps."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vidgen.fileio import FILE_MODE, file_stamp, write_bytes_atomic, write_text_atomic


@pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")
def test_an_atomic_write_has_the_ordinary_file_mode(tmp_path: Path) -> None:
    path = tmp_path / "out.srt"
    write_text_atomic(path, "")
    plain = tmp_path / "plain.txt"
    plain.write_text("", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == "" and path.stat().st_mode & 0o777 == FILE_MODE == plain.stat().st_mode & 0o777


def test_file_stamp_tells_apart_rewrites_with_the_same_mtime(tmp_path: Path) -> None:
    path = tmp_path / "b.mp3"
    write_bytes_atomic(path, b"abcd")
    first = path.stat()
    stamp = file_stamp(path)
    assert stamp[:2] == (4, first.st_mtime_ns)
    write_bytes_atomic(path, b"wxyz")  # same size: only the new inode differs
    os.utime(path, ns=(first.st_atime_ns, first.st_mtime_ns))
    assert file_stamp(path) != stamp
    path.write_bytes(b"longer")  # in place: the size differs
    os.utime(path, ns=(first.st_atime_ns, first.st_mtime_ns))
    assert file_stamp(path)[0] == 6
