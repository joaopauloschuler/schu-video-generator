"""The text files a command writes again and again (subtitles, chapter list, transcripts, upload
texts), written so that an edit made by hand is never lost.

``build/<final|preview|...>/written_texts.json`` records each file with a digest of the text vidgen
made for it and of its bytes afterwards (a ``post_render`` hook may change them). A file with other
bytes, or without a record, counts as edited.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import TypeAdapter

from vidgen.errors import VidgenError
from vidgen.fileio import locked_message, remove_file, write_bytes_atomic
from vidgen.project import Project
from vidgen.render.worker import write_json

log = logging.getLogger("vidgen.render")

#: The records of a render folder, by the file each is about.
RECORDS_FILE = "written_texts.json"


@dataclass(frozen=True)
class WrittenText:
    """The digests of the text vidgen made (``""``: none, a hook made the file) and of the file's bytes."""

    text_sha256: str
    file_sha256: str


_RECORDS = TypeAdapter(dict[str, WrittenText])


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _key(project: Project, path: Path) -> str:
    """``path`` as the records name it; a file that is a link stays the link."""
    from vidgen.render.pipeline import _recorded_path   # it imports this module

    return (Path(_recorded_path(project, path.parent)) / path.name).as_posix()


def _read_records(project: Project, preview: bool) -> dict[str, WrittenText]:
    """The records of the render folder; none when they are missing or damaged."""
    try:
        return _RECORDS.validate_json((project.render_dir(preview) / RECORDS_FILE).read_bytes())
    except (OSError, ValueError):
        return {}


def _update_records(project: Project, preview: bool, changed: Mapping[str, WrittenText | None]) -> None:
    """Record ``changed``, by :func:`_key`; ``None`` removes a record."""
    old = _read_records(project, preview)
    records = {key: record for key, record in {**old, **changed}.items() if record is not None}
    if records != old:
        write_json(project.render_dir(preview) / RECORDS_FILE, {key: asdict(record) for key, record in records.items()})


def _bytes_of(path: Path) -> bytes | None:
    """The bytes of ``path``; ``None`` when there is no such file."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise VidgenError(locked_message(path, exc)) from None


def _keep_copy(path: Path, data: bytes) -> Path:
    """The file beside ``path`` that holds its edited ``data``: ``<stem>_edited<suffix>``,
    ``<stem>_edited_2<suffix>``, ...; a copy that is there already is not made again."""
    number = 1
    while True:
        copy = path.with_name(f"{path.stem}_edited{'' if number == 1 else f'_{number}'}{path.suffix}")
        if not copy.exists():
            write_bytes_atomic(copy, data)
            return copy
        if copy.is_file() and _bytes_of(copy) == data:
            return copy
        number += 1


def write_text_keeping_edits(project: Project, preview: bool, path: Path, text: str | None) -> None:
    """Write ``text`` to ``path`` (UTF-8, ``\\n`` line endings) and record it; ``None`` removes the file.

    An edited file stays when ``text`` is what vidgen wrote before the edit; otherwise a copy of it is
    kept beside it (:func:`_keep_copy`) first. Both log a warning."""
    key, on_disk = _key(project, path), _bytes_of(path)
    record = _read_records(project, preview).get(key)
    new = None if text is None else text.encode("utf-8")
    is_edited = on_disk not in (None, new) and (record is None or _sha256(on_disk) != record.file_sha256)
    if is_edited and new is not None and record is not None and record.text_sha256 == _sha256(new):
        log.warning("%s was edited by hand, so it was not written again (its text from vidgen is the same as before the edit); "
                    "delete the file to have it written again", path.name)
        return
    if is_edited:
        copy = _keep_copy(path, on_disk)
        reason = "was edited by hand" if record is not None else "has no record in build/, so it may be edited"
        done = "removed, as there is nothing to write in it any more" if new is None else "written again with the new text"
        log.warning("%s %s; it was kept as %s, then %s", path.name, reason, copy.name, done)
    if new is None:
        remove_file(path)
    elif on_disk != new:
        write_bytes_atomic(path, new)
    _update_records(project, preview, {key: None if new is None else WrittenText(_sha256(new), _sha256(new))})


@contextmanager
def hook_changes_recorded(project: Project, preview: bool, paths: Iterable[Path]) -> Iterator[None]:
    """While hooks run: what they change in (or make as) the text files ``paths`` counts as vidgen's,
    not as an edit by hand. A file that was edited before gets its bytes back: at the next render the
    hooks would change it once more, or they replaced the edit."""
    records = _read_records(project, preview)
    texts: dict[Path, str] = {}   # the unedited files' text_sha256
    edited: dict[Path, bytes] = {}
    for path in paths:
        data, record = _bytes_of(path), records.get(_key(project, path))
        if data is None:
            texts[path] = ""
        elif record is not None and _sha256(data) == record.file_sha256:
            texts[path] = record.text_sha256
        else:
            edited[path] = data
    try:
        yield
    finally:
        after = {path: _bytes_of(path) for path in texts}
        _update_records(project, preview, {
            _key(project, path): WrittenText(texts[path], _sha256(data)) for path, data in after.items() if data is not None
        })
        for path, data in edited.items():
            if _bytes_of(path) != data:
                write_bytes_atomic(path, data)


__all__ = ["RECORDS_FILE", "WrittenText", "hook_changes_recorded", "write_text_keeping_edits"]
