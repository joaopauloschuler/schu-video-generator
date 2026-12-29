"""The narration audio cache: ``<audio_dir>/<beat_id>.mp3`` + ``<beat_id>.hash``.

Nothing here needs an API key or the network.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from vidgen.errors import Problem, VidgenError
from vidgen.fileio import git_ignored_folder, remove_file, replace_file, write_bytes_atomic, write_text_atomic
from vidgen.project import Project, is_project_config, project_relative
from vidgen.speech import alignment_path, audio_digest, stored_alignment_text

if TYPE_CHECKING:
    from vidgen.tts import TTSProvider

log = logging.getLogger(__name__)

AudioState = Literal["ok", "own", "stale", "missing"]

#: The files ``vidgen narration import`` reads as recordings; a video plays only the MP3s.
AUDIO_SUFFIXES = (".mp3", ".wav", ".m4a", ".flac", ".ogg")

#: Folder in an audio folder that holds copies of recordings while ``vidgen tts`` moves them to
#: other beat ids. After an interrupted run it may hold the only copy of a recording.
STAGING_DIR = ".moving"

#: Folder in an audio folder that keeps replaced recordings and the speech an effect or
#: emotion is applied to (``<hash>.mp3``, one per hash, the newest), so that none is paid for twice.
#: Also speech whose conversion to MP3 has not succeeded yet (``<hash>.wav``, :func:`received_path`).
TAKES_DIR = ".takes"
#: ``vidgen tts`` deletes the oldest takes above this size of one :data:`TAKES_DIR`.
TAKES_MAX_BYTES = 200 * 1024 * 1024

#: Folder in an audio folder that keeps replaced MP3s without a valid hash or not written by
#: vidgen, which may be the user's own recordings (``<beat>-<sha1[:12]>.mp3``). Never pruned; only a
#: recording kept with its marker, whose line was deleted, is used again (:func:`own_moves`).
REPLACED_DIR = ".replaced"

#: Folder in an audio folder that keeps each take of vidgen's that ``--force`` replaced or dropped
#: (``<beat>-<sha1[:12]>.mp3`` with its hash, timings and visemes). Never pruned, and never used
#: again on its own (:func:`find_recordings`): the author copies a take back.
REJECTED_DIR = ".rejected"

#: File in :data:`REPLACED_DIR` with the moves :func:`apply_own_moves` has begun, until they are finished.
MOVES_FILE = "moves.json"

#: File in an audio folder: cache hash -> the sha1 of each MP3 vidgen wrote with that hash in the
#: folder, its :data:`STAGING_DIR`, its :data:`TAKES_DIR` or its :data:`REJECTED_DIR`.
WRITTEN_FILE = ".written.json"

#: File in an audio folder: cache hash -> the sha1 of the spoken text of the audio with that hash. It
#: only tells why a beat is voiced again (:func:`voicing_reason`).
SPOKEN_FILE = ".spoken.json"

#: Why a beat gets new audio: the code in ``vidgen tts --json`` -> how the dry run says it.
VOICING_REASONS = {
    "no_recording": "no recording",
    "voiced_again": "voiced again as asked",
    "text_changed": "what the voice says changed",
    "voice_changed": "voice or settings changed, same words",
    "unknown": "reason not recorded",
}


@dataclass(frozen=True)
class BeatAudioStatus:
    """Audio cache state of one beat.

    ``state`` is ``"ok"`` (MP3 exists and its hash matches the current spoken text — the beat's
    text with the project's pronunciation applied — and voice), ``"own"`` (the author's recording,
    :func:`is_own_recording`; ``text_changed``: it says an older text; ``replaced``: the author
    saved it over vidgen's, and no run of ``vidgen tts`` has recorded that yet), ``"stale"`` (any
    other MP3) or ``"missing"`` (no MP3, or an empty file). ``moved_from``: the author's recording
    that ``vidgen tts`` renames to this beat's (:func:`own_moves`); the state is then ``"stale"``.
    """

    scene_id: str
    beat_id: str
    text: str
    state: AudioState
    mp3: Path
    hash_file: Path
    text_changed: bool = False
    replaced: bool = False
    moved_from: Path | None = None


def mp3_path(audio_dir: Path, beat_id: str) -> Path:
    """``<audio_dir>/<beat_id>.mp3``."""
    return audio_dir / f"{beat_id}.mp3"


def hash_path(audio_dir: Path, beat_id: str) -> Path:
    """``<audio_dir>/<beat_id>.hash``."""
    return audio_dir / f"{beat_id}.hash"


def read_hash(path: Path) -> str | None:
    """The stored hash (stripped), or ``None`` if the file is missing or unreadable."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def _has_audio(mp3: Path) -> bool:
    """Whether ``mp3`` is a file that is not empty."""
    return mp3.is_file() and mp3.stat().st_size > 0


def is_up_to_date(provider: TTSProvider, audio_dir: Path, beat_id: str, text: str, written: Mapping[str, list[str]] | None = None) -> bool:
    """True if ``audio_dir`` holds an MP3 for ``beat_id`` whose hash matches ``text`` (the
    spoken text, see :meth:`vidgen.project.Project.spoken_texts`) and that nobody replaced
    (:func:`is_foreign`, also for ``written``)."""
    stored = read_hash(hash_path(audio_dir, beat_id))
    if stored is None or not _has_audio(mp3_path(audio_dir, beat_id)) or not provider.matches(text, stored):
        return False
    return not is_foreign(audio_dir, beat_id, written)


def own_folders(audio_dir: Path) -> tuple[Path, Path, Path]:
    """``audio_dir``, its :data:`STAGING_DIR` and its :data:`TAKES_DIR`."""
    return audio_dir, audio_dir / STAGING_DIR, audio_dir / TAKES_DIR


def _recording_folder(folder: Path) -> Path:
    """The audio folder that ``folder``, one of its :func:`own_folders`, belongs to."""
    return folder.parent if folder.name in (STAGING_DIR, TAKES_DIR) else folder


def _subfolders(folder: Path) -> list[Path]:
    """The folders in ``folder`` by name, without the hidden ones."""
    return sorted(path for path in folder.glob("*") if path.is_dir() and not path.name.startswith("."))


def recording_folders(audio_dir: Path, base_dir: Path) -> list[Path]:
    """The folders to search for the recordings of ``audio_dir``, in order: ``audio_dir``,
    ``base_dir``, then its subfolders by name (of a variant, also one since renamed, or of a
    config), each followed by its own subfolders (a config's in a variant's); all as :func:`own_folders`."""
    others = [path for folder in _subfolders(base_dir) for path in (folder, *_subfolders(folder))]
    return list(dict.fromkeys(path for folder in (audio_dir, base_dir, *others) for path in own_folders(folder)))


def _rejected_digests(folder: Path, stored_hash: str, files: Iterable[Path], beat_ids: Iterable[str]) -> set[str]:
    """The digests ``folder`` lists for ``stored_hash`` before the newest: ``--force`` replaced
    them. ``files``: the stored MP3s with that hash; ``beat_ids``: the beats that say its text.
    What those beats' files in ``folder`` hold is not rejected when they hold the newest too (a
    repeated line: one take per beat), or when ``folder`` no longer has the newest."""
    digests = read_written(folder).get(stored_hash, [])
    if len(digests) < 2:
        return set()
    held = {mp3: audio_digest(mp3.read_bytes()) for mp3 in files if mp3.parent in own_folders(folder)}
    in_use = {held[mp3] for mp3 in held if mp3 in {mp3_path(folder, beat_id) for beat_id in beat_ids}}
    keeps_in_use = digests[-1] in in_use or digests[-1] not in held.values()
    return set(digests[:-1]) - (in_use if keeps_in_use else set())


def find_recordings(
    providers: Mapping[str, TTSProvider], texts: Mapping[str, str], audio_dir: Path, folders: Iterable[Path]
) -> dict[str, Path]:
    """Beat id -> a stored MP3, under any id, that says its text in its voice, for each beat of
    ``texts`` (beat id -> spoken text, in video order) whose own audio in ``audio_dir`` is not
    current. Looks in ``folders`` (:func:`recording_folders`); prefers a recording no other beat
    uses, then one of :func:`own_folders`, then the beat's own id, then the order of ``folders``.
    In ``audio_dir``, files no beat uses go last: they may hold the take that ``--force`` replaced.
    A recording of another folder that ``--force`` replaced in any folder is never returned, nor is
    an MP3 that is not vidgen's (:func:`is_foreign`)."""
    written = {audio_dir: read_written(audio_dir)}
    current = {beat_id for beat_id, text in texts.items() if is_up_to_date(providers[beat_id], audio_dir, beat_id, text, written[audio_dir])}
    if len(current) == len(texts):
        return {}
    order = {beat_id: i for i, beat_id in enumerate(texts)}

    def position(mp3: Path) -> tuple[int, int, str]:
        return order.get(mp3.stem, len(order)), len(mp3.stem), mp3.stem   # b2 before b10

    stored: list[tuple[Path, str]] = []
    folders, own = list(folders), own_folders(audio_dir)
    for folder in folders:
        for mp3 in sorted(folder.glob("*.mp3"), key=position):
            stored_hash = read_hash(hash_path(folder, mp3.stem))
            if stored_hash and _has_audio(mp3):
                stored.append((mp3, stored_hash))
    stored.sort(key=lambda item: item[0].parent == audio_dir and item[0].stem not in order)
    used = {mp3_path(audio_dir, beat_id) for beat_id in current}
    staged = [mp3 for mp3, _ in stored if mp3.parent.name == STAGING_DIR]
    if staged:   # a copy that already reached its beat counts as used: another take of the line goes first
        takes = {mp3.read_bytes() for mp3 in used}
        used.update(mp3 for mp3 in staged if mp3.read_bytes() in takes)
    rejected: dict[str, set[str]] = {}

    def is_rejected(mp3: Path, stored_hash: str) -> bool:
        folder = _recording_folder(mp3.parent)
        if folder not in written:
            written[folder] = read_written(folder)
        if is_foreign(mp3.parent, mp3.stem, written[folder]):
            return True
        if mp3.parent in own:
            return False
        if stored_hash not in rejected:
            files = [other for other, other_hash in stored if other_hash == stored_hash]
            saying = [beat_id for beat_id, text in texts.items() if providers[beat_id].matches(text, stored_hash)]
            listing = [folder for folder in folders if folder.name not in (STAGING_DIR, TAKES_DIR)]
            rejected[stored_hash] = set().union(*(_rejected_digests(folder, stored_hash, files, saying) for folder in listing))
        return bool(rejected[stored_hash]) and audio_digest(mp3.read_bytes()) in rejected[stored_hash]

    found: dict[str, Path] = {}
    for beat_id, text in texts.items():
        if beat_id in current:
            continue
        matching = [mp3 for mp3, stored_hash in stored if providers[beat_id].matches(text, stored_hash) and not is_rejected(mp3, stored_hash)]
        if matching:
            found[beat_id] = min(matching, key=lambda mp3: (mp3 in used, mp3.parent not in own, mp3.stem != beat_id))
            used.add(found[beat_id])
    return found


def _sidecars(folder: Path, name: str) -> tuple[Path, Path]:
    """The alignment and viseme files of ``<folder>/<name>.mp3``."""
    from vidgen.cartoon.visemes import visemes_path

    return alignment_path(folder, name), visemes_path(folder, name)


def _is_sidecar_of(sidecar: Path, digest: str) -> bool:
    """Whether the alignment or viseme file ``sidecar`` belongs to the MP3 with the sha1 ``digest``."""
    try:
        record = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(record, dict) and record.get("audio_sha1") == digest


def _copy_recording(mp3: Path, folder: Path, name: str, audio: bytes, stored_hash: str) -> Path:
    """Write ``audio`` (``mp3``'s bytes), its timings, visemes and hash as ``<folder>/<name>``."""
    atomic_write(mp3_path(folder, name), audio)
    for source, target in zip(_sidecars(mp3.parent, mp3.stem), _sidecars(folder, name)):
        if source.is_file():
            atomic_write(target, source.read_bytes())
    atomic_write(hash_path(folder, name), stored_hash.encode("utf-8"))   # last: marks a whole copy
    return mp3_path(folder, name)


def _remove_recording(folder: Path, name: str) -> None:
    for path in (own_marker_path(folder, name), hash_path(folder, name), *_sidecars(folder, name), mp3_path(folder, name)):
        remove_file(path)


def stage_recording(mp3: Path) -> Path:
    """Copy a recording (MP3, timings, hash) to the :data:`STAGING_DIR` beside it; returns the
    copy. Its name comes from its content, so it never replaces a different recording."""
    audio, stored_hash = mp3.read_bytes(), read_hash(hash_path(mp3.parent, mp3.stem)) or ""
    name = hashlib.sha1(stored_hash.encode("utf-8") + audio).hexdigest()
    return _copy_recording(mp3, mp3.parent / STAGING_DIR, name, audio, stored_hash)


def _valid_hash(audio_dir: Path, beat_id: str) -> str | None:
    """The beat's stored hash, or ``None`` when it is missing, empty or not a hash."""
    stored_hash = read_hash(hash_path(audio_dir, beat_id))
    return stored_hash if stored_hash and stored_hash.isalnum() else None


def _read_record(path: Path) -> dict[str, Any]:
    """The JSON object in ``path``; empty when the file is missing or damaged. One that cannot be
    read now (locked) raises: taken as empty, the next write would lose what it says."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return {}
    except OSError as exc:
        raise VidgenError(f"cannot read {path} ({exc.strerror or exc}); close any program that has it open and try again") from None
    return record if isinstance(record, dict) else {}


def read_written(audio_dir: Path) -> dict[str, list[str]]:
    """The :data:`WRITTEN_FILE` of ``audio_dir``; empty when it is missing or damaged."""
    record = _read_record(audio_dir / WRITTEN_FILE)
    return {key: digests for key, digests in record.items() if isinstance(digests, list) and all(isinstance(d, str) for d in digests)}


def _write_record(path: Path, record: Mapping[str, Any]) -> None:
    write_text_atomic(path, json.dumps(record, indent=1, sort_keys=True) + "\n")


def _add_written(audio_dir: Path, stored_hash: str, digests: Iterable[str]) -> None:
    """List ``digests`` for ``stored_hash``. A hash not listed before also gets what the beats with
    that hash hold: until now it was trusted, and a list without it would make it :func:`is_foreign`."""
    record = read_written(audio_dir)
    known = record.get(stored_hash, [])
    new = [digest for digest in dict.fromkeys(digests) if digest not in known]
    if new and stored_hash not in record:
        beats = [mp3 for mp3 in sorted(audio_dir.glob("*.mp3")) if read_hash(hash_path(audio_dir, mp3.stem)) == stored_hash and _has_audio(mp3)]
        new = list(dict.fromkeys([*(audio_digest(mp3.read_bytes()) for mp3 in beats), *new]))
    if new:
        _write_record(audio_dir / WRITTEN_FILE, record | {stored_hash: known + new})


def record_written(audio_dir: Path, stored_hash: str, audio: bytes) -> None:
    """Record ``audio`` as made by vidgen for ``stored_hash``. Call it before writing the MP3: an
    interruption in between then never makes vidgen's audio look like the user's."""
    _add_written(audio_dir, stored_hash, [audio_digest(audio)])


def carry_written(source: Path, audio_dir: Path, stored_hash: str) -> None:
    """Record for ``stored_hash`` in ``audio_dir`` what the folder of the recording ``source``
    records for its hash (nothing when its origin is unknown). Call it before copying ``source``."""
    source_hash = read_hash(hash_path(source.parent, source.stem)) or ""
    _add_written(audio_dir, stored_hash, read_written(_recording_folder(source.parent)).get(source_hash, []))


def _text_digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def record_spoken(audio_dir: Path, stored_hash: str, text: str) -> None:
    """Record in :data:`SPOKEN_FILE` that the audio with ``stored_hash`` says the spoken ``text``. A
    file that cannot be read or written is left as it is: no run stops for it."""
    path = audio_dir / SPOKEN_FILE
    with suppress(VidgenError, OSError):
        record = _read_record(path)
        if record.get(stored_hash) != _text_digest(text):
            _write_record(path, record | {stored_hash: _text_digest(text)})


def _recorded_text_digest(audio_dir: Path, beat_id: str, stored_hash: str) -> str | None:
    """The sha1 of the spoken text of the beat's MP3, by :data:`SPOKEN_FILE` or the MP3's own
    alignment file; ``None`` when neither tells it."""
    with suppress(VidgenError):
        if isinstance(digest := _read_record(audio_dir / SPOKEN_FILE).get(stored_hash), str):
            return digest
    if not _is_sidecar_of(alignment_path(audio_dir, beat_id), audio_digest(mp3_path(audio_dir, beat_id).read_bytes())):
        return None
    text = stored_alignment_text(audio_dir, beat_id)
    return None if text is None else _text_digest(text)


def voicing_reason(provider: TTSProvider, audio_dir: Path, beat_id: str, text: str, spoken: str, asked: bool) -> str:
    """Why the beat with ``text``, said as ``spoken``, gets new audio in ``audio_dir``: a key of
    :data:`VOICING_REASONS`. ``asked``: ``--force`` or ``--beat`` names it."""
    if not _has_audio(mp3_path(audio_dir, beat_id)):
        return "no_recording"
    if is_own_recording(audio_dir, beat_id):
        if asked:
            return "voiced_again"
        marker = read_own_marker(audio_dir, beat_id, mp3_path(audio_dir, beat_id).read_bytes())
        return "text_changed" if marker is not None and marker.text != _written_text(text) else "unknown"
    if is_up_to_date(provider, audio_dir, beat_id, spoken):
        return "voiced_again"
    stored_hash = _valid_hash(audio_dir, beat_id)
    if stored_hash is None or is_foreign(audio_dir, beat_id):
        return "unknown"
    recorded = _recorded_text_digest(audio_dir, beat_id, stored_hash)
    if recorded is None:
        return "unknown"
    return "voice_changed" if recorded == _text_digest(spoken) else "text_changed"


def drop_written(audio_dir: Path) -> None:
    """Forget the hashes (also in :data:`SPOKEN_FILE`) that no recording in ``audio_dir``, its :data:`STAGING_DIR`, its
    :data:`TAKES_DIR` or its :data:`REJECTED_DIR` has any more, except those of an MP3 that lost its hash
    (:func:`is_own_recording`); none while a hash file cannot be read (locked)."""
    record = read_written(audio_dir)
    stored = {read_hash(path) for folder in (*own_folders(audio_dir), audio_dir / REJECTED_DIR) for path in folder.glob("*.hash")}
    unhashed = {audio_digest(mp3.read_bytes()) for mp3 in audio_dir.glob("*.mp3") if not _valid_hash(audio_dir, mp3.stem)}
    kept = {key: digests for key, digests in record.items() if key in stored or unhashed.intersection(digests)}
    if None in stored:
        return
    if kept != record:
        _write_record(audio_dir / WRITTEN_FILE, kept)
    spoken = _read_record(audio_dir / SPOKEN_FILE)
    kept_spoken = {key: digest for key, digest in spoken.items() if key in stored or key in kept}
    if kept_spoken != spoken:
        _write_record(audio_dir / SPOKEN_FILE, kept_spoken)


def is_foreign(audio_dir: Path, beat_id: str, written: Mapping[str, list[str]] | None = None) -> bool:
    """True if the beat's MP3 has a valid hash but is not an MP3 vidgen wrote for it: someone
    replaced the file and left the hash. Its marker says so (:func:`read_own_marker`), or
    :data:`WRITTEN_FILE` lists the hash without this MP3 and the alignment file is of another one
    (a merge can lose a line of the list). A hash that is not listed is trusted. ``written``: the
    record, when the caller has read it (:func:`read_written`)."""
    mp3, stored_hash = mp3_path(audio_dir, beat_id), _valid_hash(audio_dir, beat_id)
    if stored_hash is None or not mp3.is_file():
        return False
    audio = mp3.read_bytes()
    if read_own_marker(audio_dir, beat_id, audio) is not None:
        return True
    digests = (read_written(_recording_folder(audio_dir)) if written is None else written).get(stored_hash)
    digest = audio_digest(audio)
    return digests is not None and digest not in digests and not _is_sidecar_of(alignment_path(audio_dir, beat_id), digest)


def _is_take(audio_dir: Path, audio: bytes) -> bool:
    """Whether :data:`TAKES_DIR` holds the same ``audio``."""
    takes = (audio_dir / TAKES_DIR).glob("*.mp3")
    return any(take.stat().st_size == len(audio) and take.read_bytes() == audio for take in takes)


@dataclass(frozen=True)
class OwnMarker:
    """What ``<beat>.own.json`` says about the author's recording beside it: the beat text it was
    recorded for, whether vidgen copied it from another beat or folder (:func:`own_sources`), and
    whether a script stored it (:func:`vidgen.api.save_line`), which can make it again."""

    text: str
    is_copy: bool
    by_script: bool = False


def own_marker_path(audio_dir: Path, beat_id: str) -> Path:
    """``<audio_dir>/<beat_id>.own.json``."""
    return audio_dir / f"{beat_id}.own.json"


def _written_text(text: str) -> str:
    """A beat's ``text`` as an :class:`OwnMarker` keeps it: line breaks in the YAML do not count."""
    return " ".join(text.split())


def read_own_marker(audio_dir: Path, beat_id: str, audio: bytes) -> OwnMarker | None:
    """The marker of the beat's recording ``audio``; ``None`` when there is none or it belongs to
    another file (the author put a new take in place)."""
    try:
        record = json.loads(own_marker_path(audio_dir, beat_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("audio_sha1") != audio_digest(audio) or not isinstance(record.get("text"), str):
        return None
    return OwnMarker(record["text"], record.get("copy") is True, record.get("script") is True)


def write_own_marker(audio_dir: Path, beat_id: str, audio: bytes, text: str, *, is_copy: bool = False, by_script: bool = False) -> None:
    """Record that the author recorded ``audio`` for the beat text ``text``."""
    record = {"audio_sha1": audio_digest(audio), "text": _written_text(text)} | ({"copy": True} if is_copy else {}) | ({"script": True} if by_script else {})
    write_text_atomic(own_marker_path(audio_dir, beat_id), json.dumps(record, indent=1, ensure_ascii=False) + "\n")


def is_own_recording(audio_dir: Path, beat_id: str, written: Mapping[str, list[str]] | None = None) -> bool:
    """Whether the beat's MP3 is the author's: its marker says so, or :data:`WRITTEN_FILE`
    (``written`` as in :func:`is_foreign`) lists it for no hash and it either replaced vidgen's
    (:func:`is_foreign`) or has no valid hash and is not in :data:`TAKES_DIR` (a failed ``--force``
    leaves such an MP3 of vidgen's without its hash) without being in :data:`REPLACED_DIR` too,
    where the author's goes."""
    mp3 = mp3_path(audio_dir, beat_id)
    if not _has_audio(mp3):
        return False
    audio = mp3.read_bytes()
    if read_own_marker(audio_dir, beat_id, audio) is not None:
        return True
    digest = audio_digest(audio)
    written = read_written(audio_dir) if written is None else written
    if any(digest in digests for digests in written.values()):
        return False
    if _valid_hash(audio_dir, beat_id):
        return is_foreign(audio_dir, beat_id, written)
    return not _is_take(audio_dir, audio) or any((audio_dir / REPLACED_DIR).glob(f"*-{digest[:12]}.mp3"))


def is_script_take(audio_dir: Path, beat_id: str, text: str) -> bool:
    """Whether a script stored the beat's MP3 for the beat text ``text`` (:class:`OwnMarker`)."""
    mp3 = mp3_path(audio_dir, beat_id)
    marker = read_own_marker(audio_dir, beat_id, mp3.read_bytes()) if mp3.is_file() else None
    return marker is not None and marker.by_script and marker.text == _written_text(text)


def own_recording_text(provider: TTSProvider, audio_dir: Path, beat_id: str, text: str, spoken: str) -> str:
    """The beat text the author's recording is taken to say while it has no marker. ``text``, said
    as ``spoken``, unless the MP3 replaced vidgen's of another text: then that one, as the alignment
    file has it, or ``""`` when nothing tells it."""
    stored_hash = _valid_hash(audio_dir, beat_id)
    replaced_text = stored_alignment_text(audio_dir, beat_id)
    if stored_hash is None or replaced_text == spoken or provider.matches(spoken, stored_hash):
        return _written_text(text)
    return _written_text(replaced_text or "")


def mark_own_recording(audio_dir: Path, beat_id: str, text: str) -> None:
    """Record the author's MP3, already in place, as the recording of the beat text ``text`` when
    it has no marker yet, then remove what vidgen's MP3 left beside it: its hash, timings and
    visemes. The marker goes first: an interruption then never makes the MP3 look like vidgen's."""
    audio = mp3_path(audio_dir, beat_id).read_bytes()
    if read_own_marker(audio_dir, beat_id, audio) is None:
        write_own_marker(audio_dir, beat_id, audio, text)
    if _valid_hash(audio_dir, beat_id):
        for path in _sidecars(audio_dir, beat_id):
            if not _is_sidecar_of(path, audio_digest(audio)):
                remove_file(path)
        remove_file(hash_path(audio_dir, beat_id))


def write_own_recording(audio_dir: Path, beat_id: str, audio: bytes, text: str, *, is_copy: bool = False, by_script: bool = False) -> None:
    """Make ``audio`` the author's recording of the beat, for the beat text ``text``. The caller
    keeps the MP3 it replaces first (:func:`keep_take`, :func:`keep_unknown_recording`)."""
    write_own_marker(audio_dir, beat_id, audio, text, is_copy=is_copy, by_script=by_script)
    for path in (hash_path(audio_dir, beat_id), *_sidecars(audio_dir, beat_id)):
        remove_file(path)
    atomic_write(mp3_path(audio_dir, beat_id), audio)


def copy_own_recording(source: Path, audio_dir: Path, beat_id: str, text: str, *, is_copy: bool = True) -> None:
    """:func:`write_own_recording` with the author's recording ``source`` and its timings; ``text``
    is the beat text when ``source`` has no marker. ``is_copy``: a new take of ``source`` replaces it."""
    audio = source.read_bytes()
    marker = read_own_marker(source.parent, source.stem, audio)
    write_own_recording(audio_dir, beat_id, audio, marker.text if marker is not None else text, is_copy=is_copy)
    for stored, target in zip(_sidecars(source.parent, source.stem), _sidecars(audio_dir, beat_id)):
        if _is_sidecar_of(stored, audio_digest(audio)):
            atomic_write(target, stored.read_bytes())


def beat_lines(project: Project) -> dict[str, tuple[str, dict[str, Any]]]:
    """Beat id -> its text and what of its voice is heard: beats with equal lines can share a recording."""
    from vidgen.voices import audio_fields

    names = project.voice_names()
    return {beat.id: (_written_text(beat.text), audio_fields(project.voice(names[beat.id]))) for _, beat in project.beats()}


def own_sources(project: Project) -> dict[str, Path]:
    """Beat id -> the author's recording for its line, where there is one: the beat's own, else the
    one ``vidgen tts`` copies: a variant with its own folder has the base config's of the same line,
    a cold-open copy its source beat's. A copy is no source (it may be of an older take) and stays
    the beat's own only once the base config no longer has the line. In a dry run, also what the
    shared folder has when the config's own folder is not made yet. Where a recording has yet to
    move to the beat that says its line (:func:`own_moves`), it counts as that beat's."""
    from vidgen.delivery import cold_open_sources

    audio_dir, base, copied_from = project.audio_dir, project.base_project, cold_open_sources(project)
    lines, base_lines = beat_lines(project), beat_lines(base)
    moves = own_moves(project)
    places = [(base.audio_dir, base_lines, own_moves(base))] if base.audio_dir != audio_dir else []
    if project.separate_audio and not audio_dir.is_dir():
        places.insert(0, (project.shared_audio_dir, lines, own_moves(project, folder=project.shared_audio_dir)))

    def original(folder: Path, moves: OwnMoves, beat_id: str) -> Path | None:
        if beat_id in moves.sources:
            return moves.sources[beat_id]
        if beat_id in moves.left or not is_own_recording(folder, beat_id):
            return None
        marker = read_own_marker(folder, beat_id, mp3_path(folder, beat_id).read_bytes())
        return mp3_path(folder, beat_id) if marker is None or not marker.is_copy else None

    def is_only_copy(beat_id: str, line: tuple[str, dict[str, Any]]) -> bool:
        """Whether the beat has a copy that says its line, and the base config has another line."""
        base_line = base_lines.get(beat_id)
        has_other_line = base_line is None or (base_line[0] != line[0] and base_line[1] == line[1])
        if not has_other_line or not is_own_recording(audio_dir, beat_id):
            return False
        marker = read_own_marker(audio_dir, beat_id, mp3_path(audio_dir, beat_id).read_bytes())
        return marker is not None and marker.text == line[0]

    found: dict[str, Path] = {}
    for beat_id in sorted(lines, key=copied_from.__contains__):   # a cold-open copy after its source
        line, source_id = lines[beat_id], copied_from.get(beat_id, beat_id)
        own = original(audio_dir, moves, beat_id)
        same = [original(folder, folder_moves, beat_id) for folder, folder_lines, folder_moves in places if folder_lines.get(beat_id) == line]
        if (recording := next(filter(None, [own, *same]), None)) is not None:
            found[beat_id] = recording
        elif source_id in found and lines[source_id] == line:
            found[beat_id] = found[source_id]
        elif is_only_copy(beat_id, line):
            found[beat_id] = mp3_path(audio_dir, beat_id)
    return found


def _take_hash(audio_dir: Path, beat_id: str) -> str | None:
    """The hash of the beat's recording when vidgen wrote it for that hash, else ``None``."""
    stored_hash = _valid_hash(audio_dir, beat_id)
    return stored_hash if stored_hash and _has_audio(mp3_path(audio_dir, beat_id)) and not is_foreign(audio_dir, beat_id) else None


def keep_take(audio_dir: Path, beat_id: str) -> None:
    """Copy the beat's recording, about to be replaced, to :data:`TAKES_DIR` (one without a valid
    hash or not written by vidgen goes to :func:`keep_unknown_recording`: nothing says what it speaks)."""
    mp3, stored_hash = mp3_path(audio_dir, beat_id), _take_hash(audio_dir, beat_id)
    if stored_hash is not None:
        _copy_recording(mp3, git_ignored_folder(audio_dir, TAKES_DIR), stored_hash, mp3.read_bytes(), stored_hash)


@contextmanager
def _keeping(mp3: Path) -> Iterator[None]:
    """An error in the block says that ``mp3`` could not be kept."""
    try:
        yield
    except (VidgenError, OSError) as exc:
        raise VidgenError(f"cannot keep a copy of {mp3}, so it was not replaced: {exc}") from None


def _keep_rejected(audio_dir: Path, beat_id: str, mp3: Path, stored_hash: str, dry_run: bool) -> Path:
    """Copy vidgen's take ``mp3`` to :data:`REJECTED_DIR` as one of the beat's; returns the copy."""
    audio = mp3.read_bytes()
    name = f"{beat_id}-{audio_digest(audio)[:12]}"
    if dry_run:
        return mp3_path(audio_dir / REJECTED_DIR, name)
    return _copy_recording(mp3, git_ignored_folder(audio_dir, REJECTED_DIR), name, audio, stored_hash)


def keep_rejected_take(audio_dir: Path, beat_id: str, *, dry_run: bool = False) -> Path | None:
    """Copy the beat's recording, which ``--force`` is about to replace, to :data:`REJECTED_DIR`;
    returns the copy (``dry_run``: writes nothing), or ``None`` when :func:`keep_take` would not keep
    the recording. Call it before the request: a failed ``--force`` removes the hash."""
    mp3 = mp3_path(audio_dir, beat_id)
    with _keeping(mp3):
        stored_hash = _take_hash(audio_dir, beat_id)
        return None if stored_hash is None else _keep_rejected(audio_dir, beat_id, mp3, stored_hash, dry_run)


def keep_dropped_takes(provider: TTSProvider, audio_dir: Path, beat_id: str, text: str, *, dry_run: bool = False) -> list[Path]:
    """Copy the takes that ``--force`` is about to drop (:func:`drop_takes`: ``text`` was voiced
    before, then the beat said something else) to :data:`REJECTED_DIR`; returns the new copies
    (``dry_run``: writes nothing). Call it after :func:`keep_rejected_take` and before the request."""
    current = mp3_path(audio_dir, beat_id)
    with _keeping(current):
        kept = [current.read_bytes()] if _take_hash(audio_dir, beat_id) else []   # by keep_rejected_take
    copies = []
    for path, stored_hash in _takes_saying(provider, audio_dir, text):
        take = path.with_suffix(".mp3")
        with _keeping(take):
            if not _has_audio(take) or (audio := take.read_bytes()) in kept:
                continue
            if not any((audio_dir / REJECTED_DIR).glob(f"*-{audio_digest(audio)[:12]}.hash")):
                copies.append(_keep_rejected(audio_dir, beat_id, take, stored_hash, dry_run))
    return copies


def keep_unknown_recording(audio_dir: Path, beat_id: str, *, dry_run: bool = False) -> Path | None:
    """Copy the beat's MP3 without a valid hash or not written by vidgen (:func:`is_foreign`),
    about to be replaced, to :data:`REPLACED_DIR`; returns the copy (``dry_run``: writes nothing),
    or ``None`` when there is no such MP3 or it is empty. One that lost its hash and is not the author's
    (:func:`is_own_recording`) is not copied when :data:`TAKES_DIR` holds the same audio, or a
    newer take of what vidgen wrote it for (a failed ``--force`` removes the hash)."""
    mp3 = mp3_path(audio_dir, beat_id)
    if not mp3.is_file():
        return None
    try:
        is_authors = is_foreign(audio_dir, beat_id) or is_own_recording(audio_dir, beat_id)
        if not is_authors and _valid_hash(audio_dir, beat_id):
            return None
        audio = mp3.read_bytes()
        if not audio or (not is_authors and _is_take(audio_dir, audio)):
            return None
        digest = audio_digest(audio)
        replaced_by = [mp3_path(audio_dir / TAKES_DIR, key) for key, digests in read_written(audio_dir).items() if digest in digests[:-1]]
        if not is_authors and any(take.is_file() for take in replaced_by):
            return None
        copy = audio_dir / REPLACED_DIR / f"{beat_id}-{digest[:12]}.mp3"
        if not dry_run and not (copy.is_file() and copy.read_bytes() == audio):
            atomic_write(git_ignored_folder(audio_dir, REPLACED_DIR) / copy.name, audio)
    except (VidgenError, OSError) as exc:
        raise VidgenError(f"cannot keep a copy of {mp3}, which may be your own recording, so it was not replaced: {exc}") from None
    return copy


def write_take(audio_dir: Path, key: str, text: str, audio: bytes, alignment: Mapping[str, Any] | None) -> None:
    """Keep ``audio``, just synthesised for ``text`` with the hash ``key``, in :data:`TAKES_DIR`."""
    from vidgen.speech import write_alignment

    folder = git_ignored_folder(audio_dir, TAKES_DIR)
    record_written(audio_dir, key, audio)
    atomic_write(mp3_path(folder, key), audio)
    write_alignment(folder, key, text, audio, alignment)
    atomic_write(hash_path(folder, key), key.encode("utf-8"))


def received_path(audio_dir: Path, key: str) -> Path:
    """Where speech received for the hash ``key`` waits for its conversion to MP3."""
    return audio_dir / TAKES_DIR / f"{key}.wav"


def write_received(audio_dir: Path, key: str, wav: bytes) -> None:
    """Keep the received speech ``wav`` at :func:`received_path`."""
    git_ignored_folder(audio_dir, TAKES_DIR)
    atomic_write(received_path(audio_dir, key), wav)


def _takes_saying(provider: TTSProvider, audio_dir: Path, text: str) -> list[tuple[Path, str]]:
    """The hash file and hash of each take in :data:`TAKES_DIR` that says ``text`` in the provider's voice."""
    hashes = [(path, read_hash(path)) for path in sorted((audio_dir / TAKES_DIR).glob("*.hash"))]
    return [(path, stored_hash) for path, stored_hash in hashes if stored_hash and provider.matches(text, stored_hash)]


def drop_takes(provider: TTSProvider, audio_dir: Path, text: str, keep: str | None = None) -> None:
    """Delete the kept takes that say ``text`` in the provider's voice (``--force`` rejected
    them), except the one with the hash ``keep``."""
    for path, stored_hash in _takes_saying(provider, audio_dir, text):
        if stored_hash != keep:
            _remove_recording(path.parent, path.stem)


def prune_takes(audio_dir: Path) -> None:
    """Delete the oldest takes while the folder's MP3s exceed :data:`TAKES_MAX_BYTES`."""
    folder = audio_dir / TAKES_DIR
    stats = {mp3.stem: mp3.stat() for mp3 in folder.glob("*.mp3")}
    size = sum(stat.st_size for stat in stats.values())
    for name in sorted(stats, key=lambda name: stats[name].st_mtime_ns):
        if size <= TAKES_MAX_BYTES:
            return
        _remove_recording(folder, name)
        size -= stats[name].st_size


def clear_staging(providers: Mapping[str, TTSProvider], texts: Mapping[str, str], audio_dir: Path, needed: Iterable[Path]) -> None:
    """Delete the copies in :data:`STAGING_DIR` that are incomplete, or not ``needed`` and spoken
    by a beat's current audio; any other copy may be the only one and stays. Removes the folder
    when empty."""
    folder = audio_dir / STAGING_DIR
    if not folder.is_dir():
        return
    keep = set(needed)
    current = [beat_id for beat_id, text in texts.items() if is_up_to_date(providers[beat_id], audio_dir, beat_id, text)]
    for mp3 in sorted(folder.glob("*.mp3")):
        stored_hash = read_hash(hash_path(folder, mp3.stem))
        if mp3 in keep or (stored_hash and not any(providers[b].matches(texts[b], stored_hash) for b in current)):
            continue
        _remove_recording(folder, mp3.stem)
    if not any(folder.iterdir()):
        folder.rmdir()


def _providers(project: Project, provider: TTSProvider | None) -> dict[str, TTSProvider]:
    """Beat id -> the provider of its own voice, or ``provider`` for every beat (tests)."""
    from vidgen.tts import beat_providers

    return beat_providers(project) if provider is None else {beat.id: provider for _, beat in project.beats()}


def audio_status(project: Project, provider: TTSProvider | None = None) -> list[BeatAudioStatus]:
    """State of every beat's audio in ``project.audio_dir``, in video order. No API key needed.

    Each beat is checked with the provider of its own voice (``voices:``);
    ``provider`` replaces them all (tests)."""
    providers = _providers(project, provider)
    audio_dir = project.audio_dir
    spoken = project.spoken_texts()  # the hash covers what the TTS says (pronunciation applied)
    written = read_written(audio_dir)
    sources: dict[str, Path] | None = None
    moves = own_moves(project, provider)
    result = []
    for scene, beat in project.beats():
        mp3 = mp3_path(audio_dir, beat.id)
        text_changed = replaced = False
        if beat.id in moves.sources or (beat.id in moves.left and _has_audio(mp3)):
            state: AudioState = "stale"
        elif not _has_audio(mp3):
            state = "missing"
        elif is_own_recording(audio_dir, beat.id, written):
            state = "own"
            audio = mp3.read_bytes()
            marker = read_own_marker(audio_dir, beat.id, audio)
            if marker is not None and marker.is_copy:   # stale when another recording took its place
                sources = own_sources(project) if sources is None else sources
                source = sources.get(beat.id)
                if source is None or source.read_bytes() != audio:
                    state = "stale"
            replaced = marker is None and is_foreign(audio_dir, beat.id, written)
            says = marker.text if marker is not None else own_recording_text(providers[beat.id], audio_dir, beat.id, beat.text, spoken[beat.id])
            text_changed = state == "own" and says != _written_text(beat.text)
        elif is_up_to_date(providers[beat.id], audio_dir, beat.id, spoken[beat.id], written):
            state = "ok"
        else:
            state = "stale"
        moved_from = moves.sources.get(beat.id)
        result.append(BeatAudioStatus(scene.id, beat.id, beat.text, state, mp3, hash_path(audio_dir, beat.id), text_changed, replaced, moved_from))
    return result


def narration_problems(project: Project) -> list[Problem]:
    """The beats whose MP3 cannot be read, so that a render could not time or play them. Without the
    MP3 a beat is only timed from its text, and ``vidgen tts`` may voice it anew: it does not ask here."""
    from vidgen.media_check import disguise, read_audio
    from vidgen.next_command import tts_command

    found = []
    for i, scene in enumerate(project.config.scenes):
        for j, beat in enumerate(scene.beats):
            mp3 = mp3_path(project.audio_dir, beat.id)
            problem = read_audio(mp3)[1] if _has_audio(mp3) else None
            if problem is None:
                continue
            message = f"{project_relative(mp3, project.root)} cannot be read: {problem}"
            if disguise(mp3) is None:   # else the problem says how to get the file
                command = tts_command(project.config_file, force=True, variant=_variant_of(project, [beat.id]), beat_ids=[beat.id])
                message += f"; record it again, or `{command}` voices it"
            found.append(Problem(f"scenes[{i}].beats[{j}]", message))
    return found


def format_audio_summary(statuses: Iterable[BeatAudioStatus]) -> str:
    """``"18 ok, 2 stale, 1 missing"``, with ``, 3 own`` when the author recorded some beats."""
    counts = Counter(s.state for s in statuses)
    own = f", {counts['own']} own" if counts["own"] else ""
    return f"{counts['ok']} ok, {counts['stale']} stale, {counts['missing']} missing{own}"


def own_text_warnings(project: Project, statuses: Iterable[BeatAudioStatus]) -> list[str]:
    """One warning naming the beats whose own recording says an older text; none without any."""
    beat_ids = [status.beat_id for status in statuses if status.text_changed]
    if not beat_ids:
        return []
    return [f"{', '.join(beat_ids)}: your recording says an older text; record it again, or run `{_voice_command(project, beat_ids)}` to voice it"]


def move_warnings(project: Project, statuses: Iterable[BeatAudioStatus]) -> list[str]:
    """One warning naming the author's recordings that ``vidgen tts`` renames to the beats that say
    their lines now (:func:`own_moves`); none without any."""
    from vidgen.next_command import tts_command

    moved = {status.beat_id: status.moved_from for status in statuses if status.moved_from is not None}
    if not moved:
        return []
    shown = [f"{moved_name(beat_id, source)} is now {beat_id}" for beat_id, source in list(moved.items())[:3]] + (["…"] if len(moved) > 3 else [])
    command = tts_command(project.config_file, force=False, variant=_variant_of(project, moved))
    return [f"your recordings moved with their lines ({', '.join(shown)}); `{command}` puts them there for free, and voices only lines without a recording"]


def foreign_warnings(project: Project, statuses: Iterable[BeatAudioStatus]) -> list[str]:
    """One warning naming the beats whose MP3 someone saved over vidgen's, until ``vidgen tts`` has
    recorded it as the author's; none without any."""
    beat_ids = [status.beat_id for status in statuses if status.replaced]
    if not beat_ids:
        return []
    folder, command = project_relative(project.audio_dir, project.root), _voice_command(project, beat_ids)
    if len(beat_ids) == 1:
        is_own = f"{folder}/{beat_ids[0]}.mp3 is not the file vidgen wrote, so it counts as your recording and its word times are estimates"
        return [f"{beat_ids[0]}: {is_own} (`{command}` voices it again)"]
    are_own = f"their MP3s in {folder}/ are not the files vidgen wrote, so they count as your recordings and their word times are estimates"
    return [f"{', '.join(beat_ids)}: {are_own} (`{command}` voices them again)"]


def _voice_command(project: Project, beat_ids: Sequence[str]) -> str:
    """The command that voices ``beat_ids``, the author's recordings, after all."""
    from vidgen.next_command import tts_command

    return tts_command(project.config_file, force=False, variant=_variant_of(project, beat_ids), beat_ids=beat_ids)


def _variant_of(project: Project, beat_ids: Iterable[str]) -> str | None:
    """The variant a command on the audio of ``beat_ids`` must name: none when it is the base config's."""
    in_base = project.audio_dir == project.base_project.audio_dir and set(beat_ids) <= {beat.id for _, beat in project.base_project.beats()}
    return None if in_base else project.variant


def unimported_recordings(project: Project, folder: Path | None = None) -> dict[str, Path]:
    """Beat id -> the author's recording that waits for ``vidgen narration import``, in video order:
    the newest file in ``folder`` (default: ``project.audio_dir``) named by the beat id that is not
    an MP3 and not empty, when the beat has no MP3 or an older one (by the file times). In a dry run, those of the shared
    folder when the config's own folder is not made yet (:func:`move_to_own_folder` copies them)."""
    if folder is None:
        folder = project.shared_audio_dir if project.separate_audio and not project.audio_dir.is_dir() else project.audio_dir
    if not folder.is_dir():
        return {}
    files: dict[str, list[Path]] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in AUDIO_SUFFIXES and path.suffix.lower() != ".mp3" and _has_audio(path):
            files.setdefault(path.stem, []).append(path)
    found = {}
    for _, beat in project.beats():
        if beat.id in files:
            newest, mp3 = max(files[beat.id], key=_modified), mp3_path(folder, beat.id)
            if not _has_audio(mp3) or _modified(newest) > _modified(mp3):
                found[beat.id] = newest
    return found


def _modified(path: Path) -> int:
    return path.stat().st_mtime_ns


def import_sources(project: Project, statuses: Iterable[BeatAudioStatus]) -> dict[str, Path]:
    """Beat id -> the file whose import gives the beat its audio: :func:`unimported_recordings`; for a
    beat without current audio (``statuses``) in a variant's own folder, the base config's file of the same
    line, which ``vidgen tts`` copies once imported; for a cold-open copy of such a beat that beat's file."""
    from vidgen.delivery import cold_open_sources

    files, base, lines = unimported_recordings(project), project.base_project, beat_lines(project)
    if base.audio_dir != project.audio_dir:
        base_files, base_lines = unimported_recordings(base), beat_lines(base)
        outdated = [status.beat_id for status in statuses if status.state in ("missing", "stale") and status.beat_id not in files]
        files |= {beat_id: base_files[beat_id] for beat_id in outdated if beat_id in base_files and base_lines[beat_id] == lines[beat_id]}
    copies = {copy_id: source_id for copy_id, source_id in cold_open_sources(project).items() if source_id in files and copy_id not in files}
    return files | {copy_id: files[source_id] for copy_id, source_id in copies.items() if lines[copy_id] == lines[source_id]}


def _by_importer(project: Project, files: Iterable[Path]) -> list[tuple[Project, list[Path]]]:
    """``files`` of :func:`import_sources`, once each, with the config that imports them: the base
    config those in its folder, ``project`` its own."""
    base, paths = project.base_project, list(dict.fromkeys(files))
    in_base = [path for path in paths if path.parent == base.audio_dir != project.audio_dir]
    return [(owner, group) for owner, group in ((base, in_base), (project, [path for path in paths if path not in in_base])) if group]


def import_commands(project: Project, files: Iterable[Path]) -> list[str]:
    """The command that imports ``files`` of :func:`import_sources`, one for each audio folder: the
    file's, or for several the folder's, which imports all that wait there."""
    from vidgen.next_command import import_command

    return [
        import_command(owner.config_file, paths[0] if len(paths) == 1 else paths[0].parent, variant=_variant_of(owner, [path.stem for path in paths]))
        for owner, paths in _by_importer(project, files)
    ]


def voicing_commands(project: Project, statuses: Sequence[BeatAudioStatus]) -> list[str]:
    """The commands that give the beats of ``statuses`` their audio: the import of the author's
    recordings that wait for it, then ``vidgen tts`` when another beat's recording is missing or
    outdated (or is copied from the base config once imported there)."""
    from vidgen.next_command import tts_command

    waiting, here = import_sources(project, statuses), unimported_recordings(project).values()
    commands = import_commands(project, waiting.values())
    if any(status.state not in ("ok", "own") and waiting.get(status.beat_id) not in here for status in statuses):
        commands.append(tts_command(project.config_file, force=False, variant=project.variant))
    return commands


def unimported_warnings(project: Project, files: Iterable[Path]) -> list[str]:
    """One warning for each audio folder that names those of ``files`` (:func:`import_sources`) in it
    and the free command that imports them; none without any."""
    warnings = []
    for _, paths in _by_importer(project, files):
        names, (command,) = ", ".join(project_relative(path, project.root) for path in paths), import_commands(project, paths)
        state = "is not imported, so the video does not use it" if len(paths) == 1 else "are not imported, so the video does not use them"
        warnings.append(f"{names} {state}; run `{command}` (free)")
    return warnings


def recording_warnings(project: Project, statuses: Sequence[BeatAudioStatus]) -> list[str]:
    """What there is to say about the author's recordings: not imported, to be renamed after their
    lines moved to other beats, saved over vidgen's MP3, of an older text. A beat whose newer recording waits for its import is named only for that. A variant
    that waits for a file of its base config repeats the base config's warning word for word."""
    waiting, files = unimported_recordings(project), list(import_sources(project, statuses).values())
    if any(owner is not project for owner, _ in _by_importer(project, files)):
        files = [*unimported_recordings(project.base_project).values(), *files]
    others = [status for status in statuses if status.beat_id not in waiting]
    return unimported_warnings(project, files) + move_warnings(project, others) + foreign_warnings(project, others) + own_text_warnings(project, others)


def _projects_using(audio_dir: Path | None, project: Project, warn: bool = False) -> list[Project]:
    """The base config of ``project`` and its variants whose audio lives in ``audio_dir`` (``None``: all).
    ``warn``: log each variant that does not load (else only ``vidgen validate`` reports it)."""
    candidates = [project.base_project]
    for name in project.base_config.variants:
        try:
            candidates.append(Project.load(project.config_file, variant=name))
        except VidgenError as exc:
            if warn:
                _warn_unchecked(f"{project.config_file.name} (variant '{name}')", exc)
    return [candidate for candidate in candidates if audio_dir is None or candidate.audio_dir == audio_dir]


def _siblings_using(audio_dir: Path | None, project: Project, warn: bool = False) -> Iterator[tuple[str, list[Project]]]:
    """The file name of each other config of the project folder that loads, and its
    :func:`_projects_using` ``audio_dir``; ``warn`` as there."""
    for path, data in project.sibling_configs():
        if data is not None and not is_project_config(data):
            continue
        try:
            yield path.name, _projects_using(audio_dir, Project.load(path), warn)
        except (VidgenError, ValueError, RecursionError) as exc:
            if warn:
                _warn_unchecked(path.name, exc)


def _warn_unchecked(config: str, exc: Exception) -> None:
    reason = (str(exc).splitlines() or [type(exc).__name__])[0]
    log.warning("%s does not load, so its narration is not told apart from this config's: %s", config, reason)


def audio_owner(project: Project, provider: TTSProvider | None = None, warn: bool = True) -> tuple[str, list[str]] | None:
    """Another config of the project folder whose lines are in ``project.audio_dir``: its file name
    and the beats whose MP3 there is current for it and not for ``project``. These include each of the
    author's recordings that :func:`own_moves` would take from its line in that config, also of a beat
    that ``project`` no longer has. ``None`` when there is no such config or ``project`` has its own
    folder. ``provider``: as in :func:`audio_status`; ``warn``: log each config that does not load."""
    folder = project.audio_dir
    if folder != project.shared_audio_dir:
        return None
    outdated = [status.beat_id for status in audio_status(project, provider) if status.state == "stale"]
    if not outdated:   # no other config is read
        return None
    moves, markers = own_moves(project, provider), _own_markers(folder)
    moved = [source.stem for source in moves.sources.values() if source.parent == folder]
    taken = [beat_id for beat_id in (*moves.sources, *sorted(moves.left), *moved) if beat_id in markers]
    for name, sharing in _siblings_using(folder, project, warn=warn):
        spoken: set[str] = set()
        for sibling in sharing:
            lines = _written_lines(sibling)
            providers, texts = _providers(sibling, provider), sibling.spoken_texts()
            spoken.update(b for b in outdated if b in texts and is_up_to_date(providers[b], folder, b, texts[b]))
            spoken.update(b for b in taken if lines.get(b) == markers[b].text)
        if spoken:
            return name, [beat_id for beat_id in dict.fromkeys([*outdated, *taken]) if beat_id in spoken]
    return None


# ----- the author's recordings follow their lines ------------------------------------------------

#: The id vidgen gives a beat without ``id:``; its number changes when a beat before it is inserted or deleted.
_NUMBERED_ID = re.compile(r"(.+)_b(\d+)")


@dataclass(frozen=True)
class OwnMoves:
    """How the author's recordings get back to their lines. ``sources``: beat id -> the recording it
    gets, in video order. ``left``: the ids whose recording goes to another beat while none comes."""

    sources: dict[str, Path] = field(default_factory=dict)
    left: frozenset[str] = frozenset()


def own_moves(project: Project, provider: TTSProvider | None = None, folder: Path | None = None) -> OwnMoves:
    """The moves of the author's recordings after a beat without ``id:`` was inserted or deleted:
    each goes to the beat with the text its marker names. Writes nothing. A deleted line's recording
    comes back from :data:`REPLACED_DIR` with its line. The recordings of a repeated line keep their order,
    and stay when there are more or fewer of them than beats. No recording goes to a beat that has a
    current MP3, one of the author's without a marker or a file to import, nor to one whose recording
    stays and has a line in this config or its variants. Another config with those lines does not count:
    :func:`audio_owner` names it, and the moves are then made in this config's own folder. ``provider``:
    as in :func:`audio_status`; ``folder``: the audio folder to look in (default: ``project.audio_dir``)."""
    audio_dir = folder or project.audio_dir
    if (begun := _begun_moves(audio_dir)) is not None:
        return OwnMoves({beat_id: copy for beat_id, copy in begun.sources.items() if copy.is_file()}, begun.left)
    lines = _written_lines(project)
    markers = _own_markers(audio_dir)
    recorded = {name: marker.text for name, marker in markers.items() if not marker.is_copy and _is_numbered(name)}
    deleted: dict[str, dict[str, Path]] = {}   # text -> sha1 -> a copy of the recording
    for name, marker in _own_markers(audio_dir / REPLACED_DIR).items():
        if not marker.is_copy:
            deleted.setdefault(marker.text, {})[name.rpartition("-")[2]] = mp3_path(audio_dir / REPLACED_DIR, name)
    if not deleted and all(lines.get(beat_id) == text for beat_id, text in recorded.items()):
        return OwnMoves()
    providers, spoken, waiting = _providers(project, provider), project.spoken_texts(), unimported_recordings(project, audio_dir)
    scene_ids = list(dict.fromkeys(scene.id for scene, _ in project.beats()))

    def can_receive(beat_id: str) -> bool:
        if beat_id in markers:
            return markers[beat_id].text != lines[beat_id]
        return not is_own_recording(audio_dir, beat_id) and not is_up_to_date(providers[beat_id], audio_dir, beat_id, spoken[beat_id])

    def position(beat_id: str) -> tuple[int, str, int]:
        scene_id, number = _NUMBERED_ID.fullmatch(beat_id).groups()   # type: ignore[union-attr]
        return scene_ids.index(scene_id) if scene_id in scene_ids else len(scene_ids), scene_id, int(number)

    moves: dict[str, Path] = {}
    for text in {*recorded.values(), *deleted}:
        there = sorted((beat_id for beat_id, said in recorded.items() if said == text), key=position)
        same = [beat_id for beat_id, line in lines.items() if line == text and _is_numbered(beat_id)]
        wanted = sorted((beat_id for beat_id in same if beat_id in there or can_receive(beat_id)), key=position)
        if there and len(there) == len(wanted):
            moves |= {beat_id: mp3_path(audio_dir, source) for beat_id, source in zip(wanted, there) if beat_id != source}
        elif len(wanted) == 1 and len(deleted.get(text, ())) == 1 and all(marker.text != text for marker in markers.values()):
            moves[wanted[0]] = next(iter(deleted[text].values()))
    if not moves:
        return OwnMoves()
    family = [user for user in _projects_using(None, project) if audio_dir in (user.audio_dir, user.shared_audio_dir)]
    used = {beat_id for user in family for beat_id, text in _written_lines(user).items() if beat_id in markers and markers[beat_id].text == text}

    def is_taken_away(beat_id: str) -> bool:
        """Whether this config or a variant that has the line of this beat's recording loses it."""
        return beat_id in used and not (beat_id in moves and lines[beat_id] == markers[beat_id].text)

    while True:   # a move that is not made can keep others from being made
        moving = {source.stem for source in moves.values()}
        blocked = {
            lines[beat_id] for beat_id, source in moves.items()
            if beat_id in waiting or is_taken_away(source.stem)
            or (beat_id not in moving and (is_taken_away(beat_id) or recorded.get(beat_id) in ("", *lines.values())))
        }
        if not blocked:
            break
        moves = {beat_id: source for beat_id, source in moves.items() if lines[beat_id] not in blocked}
    left = frozenset(beat_id for beat_id in moving if beat_id in recorded and beat_id not in moves)
    return OwnMoves({beat_id: moves[beat_id] for beat_id in lines if beat_id in moves}, left)


def _is_numbered(beat_id: str) -> bool:
    """Whether the id is one vidgen gives; a cold-open copy's is named by its source beat."""
    from vidgen.delivery import COLD_OPEN_ID

    return _NUMBERED_ID.fullmatch(beat_id) is not None and not beat_id.startswith(f"{COLD_OPEN_ID}_")


def _own_markers(folder: Path) -> dict[str, OwnMarker]:
    """Name -> marker of each recording in ``folder`` that has a valid one."""
    names = [path.name.removesuffix(".own.json") for path in folder.glob("*.own.json")]
    markers = {name: read_own_marker(folder, name, mp3_path(folder, name).read_bytes()) for name in names if _has_audio(mp3_path(folder, name))}
    return {name: marker for name, marker in markers.items() if marker is not None}


def recorded_for_other_lines(audio_dir: Path, recordings: Mapping[str, tuple[bytes, str]]) -> list[str]:
    """The ids of ``recordings`` (beat id -> MP3, beat text) whose MP3 is in ``audio_dir`` already, as
    the author's recording of other texts only."""
    said: dict[str, set[str]] = {}
    for name, marker in _own_markers(audio_dir).items():
        said.setdefault(audio_digest(mp3_path(audio_dir, name).read_bytes()), set()).add(marker.text)
    return [beat_id for beat_id, (audio, text) in recordings.items() if _written_text(text) not in said.get(audio_digest(audio), {_written_text(text)})]


def _written_lines(project: Project) -> dict[str, str]:
    """Beat id -> its text, as a marker keeps it."""
    return {beat.id: _written_text(beat.text) for _, beat in project.beats()}


def lines_in_folder(project: Project, folder: Path) -> list[dict[str, str]]:
    """Beat id -> its text, as a marker keeps it, in each config and variant of the project folder that uses the audio ``folder``."""
    return [_written_lines(user) for user in projects_in_folder(project, folder)]


def projects_in_folder(project: Project, audio_dir: Path | None = None) -> list[Project]:
    """Every config and variant of the project folder that loads (with ``audio_dir``: and uses it), the config of ``project`` first."""
    return [*_projects_using(audio_dir, project), *(user for _, sharing in _siblings_using(audio_dir, project) for user in sharing)]


def _begun_moves(audio_dir: Path) -> OwnMoves | None:
    """The moves in :data:`MOVES_FILE`, with the copies they are made from; ``None`` when it is missing or damaged."""
    record = _read_record(audio_dir / REPLACED_DIR / MOVES_FILE)
    moves, left = record.get("moves"), record.get("left")
    if not isinstance(moves, dict) or not isinstance(left, list):
        return None
    return OwnMoves({beat_id: mp3_path(audio_dir / REPLACED_DIR, name) for beat_id, name in moves.items()}, frozenset(map(str, left)))


def apply_own_moves(audio_dir: Path, moves: OwnMoves, out: Callable[[str], None]) -> None:
    """Make ``moves`` (:func:`own_moves`). First every recording that moves or is replaced is copied to
    :data:`REPLACED_DIR` and :data:`MOVES_FILE` lists the moves; only then a file in ``audio_dir``
    changes. An interrupted run thus loses nothing, and :func:`finish_own_moves` goes on with it."""
    folder = git_ignored_folder(audio_dir, REPLACED_DIR)
    copies: dict[str, str] = {}
    for beat_id, marker in _own_markers(audio_dir).items():
        if beat_id in moves.sources or beat_id in moves.left:
            mp3 = mp3_path(audio_dir, beat_id)
            copies[beat_id] = f"{beat_id}-{audio_digest(mp3.read_bytes())[:12]}"
            copy_own_recording(mp3, folder, copies[beat_id], marker.text, is_copy=marker.is_copy)
    record = {"moves": {beat_id: copies.get(source.stem, source.stem) for beat_id, source in moves.sources.items()}, "left": sorted(moves.left)}
    write_text_atomic(folder / MOVES_FILE, json.dumps(record, indent=1) + "\n")
    finish_own_moves(audio_dir, out)


def finish_own_moves(audio_dir: Path, out: Callable[[str], None]) -> dict[str, Path]:
    """Make the moves in :data:`MOVES_FILE`, also those an interrupted run left; returns their
    ``sources``. An MP3 the author has saved at one of the beats since then stays. The copy of a
    recording that no beat got stays in :data:`REPLACED_DIR`."""
    moves = _begun_moves(audio_dir)
    if moves is None:
        return {}
    for beat_id, copy in moves.sources.items():
        if not copy.is_file():   # moved before the interruption
            continue
        if not is_own_recording(audio_dir, beat_id):
            keep_take(audio_dir, beat_id)
            keep_unknown_recording(audio_dir, beat_id)
        elif not _is_in_replaced(audio_dir, beat_id):
            continue
        copy_own_recording(copy, audio_dir, beat_id, "", is_copy=False)
        out(f"moved your recording {moved_name(beat_id, copy)} to {beat_id}.mp3")
    for beat_id in sorted(moves.left):
        if _is_in_replaced(audio_dir, beat_id):
            _keep_older_files(audio_dir, beat_id, out)
            _remove_recording(audio_dir, beat_id)
    for beat_id, copy in moves.sources.items():
        mp3 = mp3_path(audio_dir, beat_id)
        if not copy.is_file() or (mp3.is_file() and mp3.read_bytes() == copy.read_bytes()):
            remove_file(copy)   # first: a copy without its marker would be moved without its text
            _remove_recording(copy.parent, copy.stem)
    remove_file(audio_dir / REPLACED_DIR / MOVES_FILE)
    return moves.sources


def moved_name(beat_id: str, source: Path) -> str:
    """How messages name ``source``, the recording ``beat_id`` gets (:func:`own_moves`): the MP3 it was
    or, when that is the beat's own, its copy in :data:`REPLACED_DIR`."""
    if source.parent.name != REPLACED_DIR:
        return source.name
    old_name = f"{source.stem.rpartition('-')[0]}.mp3"
    return old_name if old_name != f"{beat_id}.mp3" else f"{REPLACED_DIR}/{source.name}"


def _is_in_replaced(audio_dir: Path, beat_id: str) -> bool:
    """Whether :data:`REPLACED_DIR` has a copy of the beat's MP3."""
    mp3 = mp3_path(audio_dir, beat_id)
    if not mp3.is_file():
        return False
    audio = mp3.read_bytes()
    return any(copy.read_bytes() == audio for copy in (audio_dir / REPLACED_DIR).glob(f"*-{audio_digest(audio)[:12]}.mp3"))


def _keep_older_files(audio_dir: Path, beat_id: str, out: Callable[[str], None]) -> None:
    """Move the files the beat's MP3 was imported from to :data:`REPLACED_DIR`: without the MP3 they
    would wait for their import as the beat's new line (:func:`unimported_recordings`)."""
    mp3 = mp3_path(audio_dir, beat_id)
    for path in sorted(audio_dir.glob(f"{beat_id}.*")):
        if path.stem == beat_id and path.suffix.lower() in set(AUDIO_SUFFIXES) - {".mp3"} and _modified(path) <= _modified(mp3):
            kept = audio_dir / REPLACED_DIR / f"{beat_id}-{audio_digest(path.read_bytes())[:12]}{path.suffix}"
            replace_file(path, kept)
            out(f"moved {path.name}, which the beat's recording was imported from, to {REPLACED_DIR}/{kept.name}")


def move_to_own_folder(project: Project, provider: TTSProvider | None = None) -> None:
    """Give the config its own audio folder (:attr:`Project.separate_audio`), with copies of the
    recordings its base config and its variants use in the shared one: the current ones and the
    author's own, also those not imported yet. The shared folder stays as it is; when the copy stops,
    the new one is removed."""
    shared = project.audio_dir
    sharing = _projects_using(shared, project)
    own = shared / project.config_file.name
    own.mkdir()
    try:
        _copy_used_recordings(sharing, provider, shared, own)
    except BaseException:   # also Ctrl+C: with a part of the copies, the film would miss the owner's MP3s
        shutil.rmtree(own, ignore_errors=True)
        raise
    project.separate_audio = True


def _copy_used_recordings(users: Iterable[Project], provider: TTSProvider | None, shared: Path, own: Path) -> None:
    """The copies of :func:`move_to_own_folder` for ``users``, from ``shared`` to ``own``; the author's
    recordings go to the beats that say their lines (:func:`own_moves`), those of deleted lines to
    :data:`REPLACED_DIR`."""
    for user in users:
        providers, moves = _providers(user, provider), own_moves(user, provider, shared)
        texts = user.spoken_texts()
        for _, beat in user.beats():
            beat_id, text = beat.id, texts[beat.id]
            mp3, stored_hash = mp3_path(shared, beat_id), read_hash(hash_path(shared, beat_id))
            if mp3_path(own, beat_id).is_file():
                continue
            if beat_id in moves.sources:
                copy_own_recording(moves.sources[beat_id], own, beat_id, beat.text, is_copy=False)
            elif beat_id in moves.left or not mp3.is_file():
                continue
            elif is_own_recording(shared, beat_id):
                marker = read_own_marker(shared, beat_id, mp3.read_bytes())
                says = own_recording_text(providers[beat_id], shared, beat_id, beat.text, text)
                copy_own_recording(mp3, own, beat_id, says, is_copy=marker is not None and marker.is_copy)
            elif stored_hash is not None and is_up_to_date(providers[beat_id], shared, beat_id, text):
                carry_written(mp3, own, stored_hash)
                _copy_recording(mp3, own, beat_id, mp3.read_bytes(), stored_hash)
                record_spoken(own, stored_hash, text)
        for beat_id, file in unimported_recordings(user, shared).items():   # with the file times, by which it waits
            shutil.copy2(file, own / file.name)
            if mp3_path(own, beat_id).is_file():
                shutil.copystat(mp3_path(shared, beat_id), mp3_path(own, beat_id))
    _keep_deleted_lines(shared, own)


def _keep_deleted_lines(shared: Path, own: Path) -> None:
    """Copy the author's recordings in ``shared`` whose lines no beat in ``own`` says to its
    :data:`REPLACED_DIR`: each comes back when its line does (:func:`own_moves`)."""
    said = {marker.text for marker in _own_markers(own).values()}
    for folder in (shared, shared / REPLACED_DIR):   # a line's current recording goes before an earlier one
        kept = {name: marker for name, marker in _own_markers(folder).items() if not marker.is_copy and marker.text not in said}
        for name, marker in kept.items():
            mp3 = mp3_path(folder, name)
            copy = name if folder != shared else f"{name}-{audio_digest(mp3.read_bytes())[:12]}"
            copy_own_recording(mp3, git_ignored_folder(own, REPLACED_DIR), copy, marker.text, is_copy=False)
        said |= {marker.text for marker in kept.values()}


def orphaned_audio(project: Project) -> list[Path]:
    """MP3s in ``project.audio_dir`` whose beat id no config sharing that folder uses (sorted),
    without the author's recordings that move to another beat (:func:`own_moves`).

    They are only reported, never deleted. A config without any beat (a ``film.yaml`` of
    ``video_clip`` scenes beside the ``video.yaml`` that made the voices) has no say: none.
    """
    audio_dir = project.audio_dir
    if not audio_dir.is_dir() or not any(True for _ in project.beats()):
        return []
    known = {beat.id for user in (project, *_projects_using(audio_dir, project)) for _, beat in user.beats()}
    orphans = sorted(p for p in audio_dir.glob("*.mp3") if p.is_file() and p.stem not in known)
    moving = own_moves(project).left if orphans else ()
    return [p for p in orphans if p.stem not in moving]


def atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` to a temporary file next to ``path``, then replace ``path`` with it.

    ``path`` is either left untouched or fully written (see :mod:`vidgen.fileio`).
    """
    write_bytes_atomic(path, data)
