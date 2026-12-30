"""``vidgen font fetch``: a font of Google Fonts, with its licence, into a project's ``fonts/`` folder.

The files come from the google/fonts repository: a folder per family, under the folder of its
licence, whose ``METADATA.pb`` lists the font files. Everything is downloaded and checked in a
temporary folder first; a failure leaves ``fonts/`` as it was.
"""

from __future__ import annotations

import io
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from vidgen.errors import VidgenError
from vidgen.fileio import replace_file, write_bytes_atomic
from vidgen.fonts import PROJECT_FONTS_FOLDER, _read_names
from vidgen.httpapi import NotFound, stream_get

BASE_URL = "https://raw.githubusercontent.com/google/fonts/main"
SERVICE = "GitHub (raw.githubusercontent.com)"
TIMEOUT_SECONDS = 60.0
MAX_FONT_BYTES = 30_000_000
MAX_TEXT_BYTES = 1_000_000


@dataclass(frozen=True)
class Licence:
    """A licence vidgen accepts: its folder in google/fonts, its text's file there, words that text must have,
    and the end of the file name it gets in ``fonts/``."""

    name: str
    folder: str
    file: str
    words: str
    saved_as: str


#: The accepted licences by their name in ``METADATA.pb``, in the order their folders are searched.
LICENCES: dict[str, Licence] = {
    "OFL": Licence("SIL Open Font License", "ofl", "OFL.txt", "SIL OPEN FONT LICENSE", "OFL.txt"),
    "APACHE2": Licence("Apache License 2.0", "apache", "LICENSE.txt", "Apache License", "LICENSE.txt"),
    "UFL": Licence("Ubuntu Font Licence", "ufl", "LICENCE.txt", "UBUNTU FONT LICENCE", "UFL.txt"),
}


#: File names Windows keeps for devices, whatever the suffix.
WINDOWS_DEVICES = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.IGNORECASE)


@dataclass(frozen=True)
class FamilyFile:
    """A font file ``METADATA.pb`` lists; ``weight`` is ``(lightest, heaviest)``, equal for a static font."""

    name: str
    weight: tuple[int, int]
    italic: bool


@dataclass(frozen=True)
class Family:
    """What ``METADATA.pb`` says about a family."""

    name: str
    licence: str
    files: tuple[FamilyFile, ...]


FileState = Literal["written", "replaced", "already_there"]


@dataclass(frozen=True)
class FetchedFile:
    """A file of the family in ``fonts/``; ``font`` is ``None`` for the licence."""

    path: Path
    state: FileState
    font: FamilyFile | None


@dataclass(frozen=True)
class FontFetch:
    """What :func:`fetch_font` did; ``source`` is the URL of the family's ``METADATA.pb``."""

    family: str
    licence: Licence
    source: str
    files: tuple[FetchedFile, ...]

    @property
    def is_changed(self) -> bool:
        """Whether a file in ``fonts/`` is new or replaced."""
        return any(file.state != "already_there" for file in self.files)


def family_key(family: str) -> str:
    """The family's folder name in google/fonts: ``Press Start 2P`` is ``pressstart2p``."""
    return re.sub(r"[^a-z0-9]", "", family.lower())


def parse_metadata(text: str) -> Family:
    """Read the few fields vidgen needs of a ``METADATA.pb`` (protobuf text, nested blocks indented)."""

    def field(block: str, name: str, pattern: str = r'"([^"]*)"') -> str:
        found = re.search(rf"^\s*{name}: {pattern}", block, re.MULTILINE)
        if found is None:
            raise VidgenError(f"the family's METADATA.pb has no {name}")
        return found[1]

    def blocks(name: str) -> list[str]:
        return re.findall(rf"^{name} \{{\n(.*?)^\}}", text, re.MULTILINE | re.DOTALL)

    number = r"(\d+)"
    weights = next(((int(field(axis, "min_value", number)), int(field(axis, "max_value", number)))
                    for axis in blocks("axes") if field(axis, "tag") == "wght"), None)
    files = []
    for block in blocks("fonts"):
        name, weight = field(block, "filename"), int(field(block, "weight", number))
        if not re.fullmatch(r"\w[\w ,.\[\]-]*\.(ttf|otf)", name) or WINDOWS_DEVICES.fullmatch(name.partition(".")[0].strip()):
            raise VidgenError(f"the family's METADATA.pb names a file vidgen does not take: {name!r}")
        files.append(FamilyFile(name, weights or (weight, weight), field(block, "style") == "italic"))
    if not files:
        raise VidgenError("the family's METADATA.pb lists no font file")
    return Family(field(text, "name"), field(text, "license"), tuple(files))


def choose_files(family: Family, weights: Sequence[int] = (), italic: bool = False) -> list[FamilyFile]:
    """The files for ``weights`` (none: 400 and 700, or the nearest there is), upright and, with
    ``italic``, italic too (only italic for a family that has nothing else, such as Molle). A weight
    or style the family lacks is a :class:`VidgenError`."""
    chosen: list[FamilyFile] = []
    has_upright = any(not file.italic for file in family.files)
    if not has_upright and not italic:
        raise VidgenError(f'"{family.name}" has only italic files: add --italic')
    for is_italic in (False,) if not italic else (False, True) if has_upright else (True,):
        style = "italic" if is_italic else "upright"
        files = [file for file in family.files if file.italic == is_italic]
        if not files:
            raise VidgenError(f'"{family.name}" has no {style} files')
        for weight in weights or (400, 700):
            def distance(file: FamilyFile) -> int:
                return max(file.weight[0] - weight, weight - file.weight[1], 0)

            best = min(files, key=distance)
            if weights and distance(best):
                has = sorted({f"{low}" if low == high else f"{low} to {high}" for low, high in (file.weight for file in files)})
                raise VidgenError(f'"{family.name}" has no {style} weight {weight}; it has {", ".join(has)}')
            if best not in chosen:
                chosen.append(best)
    return chosen


def fetch_font(family: str, root: Path, weights: Sequence[int] = (), italic: bool = False, force: bool = False) -> FontFetch:
    """Download ``family`` and its licence into the ``fonts/`` folder of the project at ``root``.

    A file already there with the same bytes stays; one with other bytes is a
    :class:`VidgenError` unless ``force`` replaces it.
    """
    source, metadata = _find_family(family)
    found = parse_metadata(metadata.decode("utf-8", errors="replace"))
    licence = LICENCES.get(found.licence)
    if licence is None:
        raise VidgenError(f'"{found.name}" has the licence {found.licence!r}, not one vidgen accepts ({", ".join(LICENCES)}); nothing was written')
    chosen = choose_files(found, weights, italic)
    folder_url = source.rpartition("/")[0]
    try:
        text = _download(f"{folder_url}/{licence.file}", MAX_TEXT_BYTES)
    except NotFound:
        raise VidgenError(f'google/fonts has no licence text for "{found.name}" ({folder_url}/{licence.file}); nothing was written: '
                          f"copy the font and its licence into {PROJECT_FONTS_FOLDER}/ yourself") from None
    if licence.words.casefold() not in text.decode("utf-8", errors="replace").casefold():
        raise VidgenError(f'{licence.file} of "{found.name}" is not the text of the {licence.name}; nothing was written')

    fonts = root / PROJECT_FONTS_FOLDER
    try:
        with tempfile.TemporaryDirectory(prefix=".vidgen-font-", dir=root) as tmp_name:
            tmp = Path(tmp_name)
            downloads: list[tuple[str, FamilyFile | None]] = [(file.name, file) for file in chosen]
            for file in chosen:
                data = _download(f"{folder_url}/{quote(file.name)}", MAX_FONT_BYTES)
                (tmp / file.name).write_bytes(data)
                _check_font(tmp / file.name, data, found.name)
            licence_name = f"{family_key(family)}-{licence.saved_as}"
            (tmp / licence_name).write_bytes(text)
            downloads.append((licence_name, None))
            files = tuple(FetchedFile(fonts / name, _state(tmp / name, fonts / name), font) for name, font in downloads)
            others = [file.path.name for file in files if file.state == "replaced"]
            if others and not force:
                raise VidgenError(f"{PROJECT_FONTS_FOLDER}/ already has another {', '.join(others)}; nothing was written (--force replaces it)")
            _move_in(tmp, [file.path for file in files if file.state != "already_there"])
    except OSError as exc:   # a folder or disk that takes no files
        raise VidgenError(f"cannot write the font to {fonts}: {exc}") from exc
    return FontFetch(found.name, licence, source, files)


def _find_family(family: str) -> tuple[str, bytes]:
    """The URL and the bytes of the family's ``METADATA.pb``."""
    key = family_key(family)
    for licence in LICENCES.values() if key else ():
        url = f"{BASE_URL}/{licence.folder}/{key}/METADATA.pb"
        try:
            return url, _download(url, MAX_TEXT_BYTES)
        except NotFound:
            continue
    folders = ", ".join(licence.folder for licence in LICENCES.values())
    raise VidgenError(f'Google Fonts has no family "{family}" (looked in {folders}); check the name at fonts.google.com')


def _download(url: str, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    if stream_get(url, chunks.append, service=SERVICE, timeout=TIMEOUT_SECONDS, max_bytes=max_bytes) > max_bytes:
        raise VidgenError(f"{url} is larger than {max_bytes / 1e6:g} MB; nothing was written")
    return b"".join(chunks)


def _check_font(path: Path, data: bytes, family: str) -> None:
    """Raise :class:`VidgenError` unless ``path``, which holds ``data``, is a whole font file of ``family``."""
    from fontTools.ttLib import TTFont

    try:
        # From memory: fontTools leaves a broken file open, and Windows cannot remove an open file.
        with TTFont(io.BytesIO(data), lazy=True) as font:
            is_whole = max(table.offset + table.length for table in font.reader.tables.values()) <= len(data)
        name = _read_names(path, len(data), path.stat().st_mtime_ns)[0] if is_whole else ""
    except Exception as exc:  # noqa: BLE001 - fontTools raises many types for a broken file
        raise VidgenError(f"the downloaded {path.name} is not a font file vidgen can read ({type(exc).__name__}: {exc}); nothing was written") from exc
    if not is_whole:
        raise VidgenError(f"the download of {path.name} is cut short; nothing was written: run the command again")
    if name != family:
        raise VidgenError(f'the downloaded {path.name} names its family "{name}", not "{family}"; nothing was written')


def _state(new: Path, path: Path) -> FileState:
    if not path.exists():
        return "written"
    return "already_there" if path.is_file() and path.read_bytes() == new.read_bytes() else "replaced"


def _move_in(tmp: Path, targets: Sequence[Path]) -> None:
    """Move the files of ``tmp`` to ``targets`` (same names); when one fails, undo those before it."""
    before: list[tuple[Path, bytes | None]] = []
    new_folders = {target.parent for target in targets if not target.parent.exists()}
    try:
        for target in targets:
            old = target.read_bytes() if target.exists() else None
            target.parent.mkdir(exist_ok=True)
            replace_file(tmp / target.name, target)
            before.append((target, old))
    except (OSError, VidgenError) as exc:
        for target, old in before:
            if old is None:
                target.unlink()
            else:
                write_bytes_atomic(target, old)
        for folder in new_folders:
            if folder.is_dir():
                folder.rmdir()
        raise VidgenError(f"cannot write {PROJECT_FONTS_FOLDER}/: {exc}") from exc
