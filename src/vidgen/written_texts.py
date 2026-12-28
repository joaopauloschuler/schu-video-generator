"""The files a command writes again and again (subtitles, chapter list, transcripts, upload texts,
thumbnail), written so that an edit made by hand is never lost.

``build/<final|preview|...>/written_texts.json`` records each file with a digest of what vidgen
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
    """The digests of what vidgen made (``""``: nothing, a hook made the file; a thumbnail's JPEG: the
    card it shows) and of the file's bytes."""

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


def recorded_digest(project: Project, preview: bool, path: Path) -> str | None:
    """The digest of what vidgen last made for ``path``; ``None`` without a record."""
    record = _read_records(project, preview).get(_key(project, path))
    return None if record is None else record.text_sha256


def is_as_recorded(project: Project, preview: bool, path: Path) -> bool:
    """Whether the file ``path`` has the bytes vidgen (or a hook) gave it."""
    data, record = _bytes_of(path), _read_records(project, preview).get(_key(project, path))
    return data is not None and record is not None and _sha256(data) == record.file_sha256


def write_keeping_edits(
    project: Project, preview: bool, path: Path, data: bytes | None, *, made_from: str | None = None, is_own: bool = False
) -> bool:
    """Write ``data`` to ``path`` and record it; ``None`` removes the file. Whether an edited file was left as it is.

    An edited file stays when vidgen made the same before the edit (``made_from``: the digest that tells,
    default that of ``data``); otherwise a copy of it is kept beside it (:func:`_keep_copy`) first. Both log
    a warning. ``is_own``: the caller knows that the file is as vidgen wrote it, whatever the records say."""
    key, on_disk = _key(project, path), _bytes_of(path)
    record = _read_records(project, preview).get(key)
    is_edited = on_disk not in (None, data) and not is_own and (record is None or _sha256(on_disk) != record.file_sha256)
    if data is not None and made_from is None:
        made_from = _sha256(data)
    if is_edited and data is not None and record is not None and record.text_sha256 == made_from:
        log.warning("%s was edited by hand, so it was not written again (what vidgen makes for it is the same as before the edit); "
                    "delete the file to have it written again", path.name)
        return True
    if is_edited:
        copy = _keep_copy(path, on_disk)
        reason = "was edited by hand" if record is not None else "has no record in build/, so it may be edited"
        done = "removed, as there is nothing to write in it any more" if data is None else "written again"
        log.warning("%s %s; it was kept as %s, then %s", path.name, reason, copy.name, done)
    if data is None:
        remove_file(path)
    elif on_disk != data:
        write_bytes_atomic(path, data)
    _update_records(project, preview, {key: None if data is None else WrittenText(made_from, _sha256(data))})
    return False


def write_text_keeping_edits(project: Project, preview: bool, path: Path, text: str | None) -> None:
    """:func:`write_keeping_edits` of ``text`` (UTF-8, ``\\n`` line endings)."""
    write_keeping_edits(project, preview, path, None if text is None else text.encode("utf-8"))


@contextmanager
def hook_changes_recorded(project: Project, preview: bool, paths: Iterable[Path]) -> Iterator[None]:
    """While hooks run: what they change in (or make as) the files ``paths`` counts as vidgen's,
    not as an edit by hand. A file that was edited before gets its bytes back: at the next render the
    hooks would change it once more, or they replaced the edit."""
    records = _read_records(project, preview)
    made: dict[Path, str] = {}   # the unedited files' text_sha256
    edited: dict[Path, bytes] = {}
    for path in paths:
        data, record = _bytes_of(path), records.get(_key(project, path))
        if data is None:
            made[path] = ""
        elif record is not None and _sha256(data) == record.file_sha256:
            made[path] = record.text_sha256
        else:
            edited[path] = data
    try:
        yield
    finally:
        for path, data in edited.items():   # first: an error while recording must not lose an edit
            if _bytes_of(path) != data:
                write_bytes_atomic(path, data)
        after = {path: _bytes_of(path) for path in made}
        _update_records(project, preview, {
            _key(project, path): WrittenText(made[path], _sha256(data)) for path, data in after.items() if data is not None
        })


__all__ = ["RECORDS_FILE", "WrittenText", "hook_changes_recorded", "is_as_recorded", "recorded_digest", "write_keeping_edits", "write_text_keeping_edits"]
