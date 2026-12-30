"""vidgen.fileio: an atomic write gives the file the mode an ordinary write would; file stamps;
reading a user's text file; vidgen's cache folder."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vidgen.errors import VidgenError
from vidgen.fileio import CACHE_ENV, FILE_MODE, cache_dir, file_stamp, read_user_text, write_bytes_atomic, write_text_atomic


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


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_a_user_file_is_read_without_its_byte_order_mark(tmp_path: Path, encoding: str) -> None:
    path = tmp_path / "a.csv"
    path.write_bytes("größe,b\r\n1,2\r\n".encode(encoding))
    assert read_user_text(path) == "größe,b\n1,2\n"


@pytest.mark.parametrize(("encoding", "line"), [("cp1252", 2), ("utf-16", 1)])
def test_a_user_file_in_another_encoding_is_a_clear_error(tmp_path: Path, encoding: str, line: int) -> None:
    path = tmp_path / "a.csv"
    path.write_bytes("a,b\ngröße,2\n".encode(encoding))
    with pytest.raises(VidgenError) as error:
        read_user_text(path, "data/a.csv")
    assert str(error.value) == f'data/a.csv: not UTF-8 text (line {line}); save it as UTF-8 (Excel: "CSV UTF-8")'
    with pytest.raises(VidgenError) as error:
        read_user_text(path)
    assert str(error.value).startswith(f"{path}: not UTF-8 text")


def test_a_user_file_that_cannot_be_read_is_a_vidgen_error(tmp_path: Path) -> None:
    with pytest.raises(VidgenError, match="^gone.csv: cannot read the file"):
        read_user_text(tmp_path / "gone.csv", "gone.csv")


def test_the_cache_folder_follows_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path))
    assert cache_dir() == tmp_path
    monkeypatch.delenv(CACHE_ENV)
    assert cache_dir().name == "vidgen"
