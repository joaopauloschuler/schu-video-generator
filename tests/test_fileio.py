"""vidgen.fileio: an atomic write gives the file the mode an ordinary write would."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vidgen.fileio import FILE_MODE, write_text_atomic


@pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")
def test_an_atomic_write_has_the_ordinary_file_mode(tmp_path: Path) -> None:
    path = tmp_path / "out.srt"
    write_text_atomic(path, "")
    plain = tmp_path / "plain.txt"
    plain.write_text("", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == "" and path.stat().st_mode & 0o777 == FILE_MODE == plain.stat().st_mode & 0o777
