"""The narration audio cache: ``<audio_dir>/<beat_id>.mp3`` + ``<beat_id>.hash``.

Nothing here needs an API key or the network.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from vidgen.errors import VidgenError
from vidgen.fileio import remove_file, write_bytes_atomic
from vidgen.project import Project

if TYPE_CHECKING:
    from vidgen.tts import TTSProvider

AudioState = Literal["ok", "stale", "missing"]
STATES: tuple[AudioState, ...] = ("ok", "stale", "missing")

#: Folder in an audio folder that holds copies of recordings while ``vidgen tts`` moves them to
#: other beat ids. After an interrupted run it may hold the only copy of a recording.
STAGING_DIR = ".moving"


@dataclass(frozen=True)
class BeatAudioStatus:
    """Audio cache state of one beat.

    ``state`` is ``"ok"`` (MP3 exists and its hash matches the current spoken text — the beat's
    text with the project's pronunciation applied — and voice),
    ``"stale"`` (MP3 exists but its hash is missing or outdated) or ``"missing"`` (no MP3).
    """

    scene_id: str
    beat_id: str
    text: str
    state: AudioState
    mp3: Path
    hash_file: Path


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


def is_up_to_date(provider: TTSProvider, audio_dir: Path, beat_id: str, text: str) -> bool:
    """True if ``audio_dir`` holds an MP3 for ``beat_id`` whose hash matches ``text`` (the
    spoken text, see :meth:`vidgen.project.Project.spoken_texts`)."""
    stored = read_hash(hash_path(audio_dir, beat_id))
    return mp3_path(audio_dir, beat_id).is_file() and stored is not None and provider.matches(text, stored)


def find_recordings(providers: Mapping[str, TTSProvider], texts: Mapping[str, str], audio_dir: Path, base_dir: Path) -> dict[str, Path]:
    """Beat id -> a stored MP3, under any id, that says its text in its voice, for each beat of
    ``texts`` (beat id -> spoken text, in video order) whose own audio in ``audio_dir`` is not
    current. Looks in ``audio_dir``, its :data:`STAGING_DIR` and ``base_dir``; prefers the beat's
    own id (in ``base_dir``), then a recording no other beat uses, in video order."""
    current = {beat_id for beat_id, text in texts.items() if is_up_to_date(providers[beat_id], audio_dir, beat_id, text)}
    if len(current) == len(texts):
        return {}
    order = {beat_id: i for i, beat_id in enumerate(texts)}

    def position(mp3: Path) -> tuple[int, int, str]:
        return order.get(mp3.stem, len(order)), len(mp3.stem), mp3.stem   # b2 before b10

    stored: list[tuple[Path, str]] = []
    for folder in dict.fromkeys((audio_dir, audio_dir / STAGING_DIR, base_dir)):
        for mp3 in sorted(folder.glob("*.mp3"), key=position):
            stored_hash = read_hash(hash_path(folder, mp3.stem))
            if stored_hash:
                stored.append((mp3, stored_hash))
    used = {mp3_path(audio_dir, beat_id) for beat_id in current}
    staged = [mp3 for mp3, _ in stored if mp3.parent.name == STAGING_DIR]
    if staged:   # a copy that already reached its beat counts as used: another take of the line goes first
        takes = {mp3.read_bytes() for mp3 in used}
        used.update(mp3 for mp3 in staged if mp3.read_bytes() in takes)
    found: dict[str, Path] = {}
    for beat_id, text in texts.items():
        if beat_id in current:
            continue
        matching = [mp3 for mp3, stored_hash in stored if providers[beat_id].matches(text, stored_hash)]
        if matching:
            found[beat_id] = min(matching, key=lambda mp3: (mp3.stem != beat_id, mp3 in used))
            used.add(found[beat_id])
    return found


def _sidecars(folder: Path, name: str) -> tuple[Path, Path]:
    """The alignment and viseme files of ``<folder>/<name>.mp3``."""
    from vidgen.cartoon.visemes import visemes_path
    from vidgen.speech import alignment_path

    return alignment_path(folder, name), visemes_path(folder, name)


def stage_recording(mp3: Path) -> Path:
    """Copy a recording (MP3, timings, hash) to the :data:`STAGING_DIR` beside it; returns the
    copy. Its name comes from its content, so it never replaces a different recording."""
    audio, stored_hash = mp3.read_bytes(), read_hash(hash_path(mp3.parent, mp3.stem)) or ""
    name = hashlib.sha1(stored_hash.encode("utf-8") + audio).hexdigest()
    folder = mp3.parent / STAGING_DIR
    atomic_write(mp3_path(folder, name), audio)
    for source, target in zip(_sidecars(mp3.parent, mp3.stem), _sidecars(folder, name)):
        if source.is_file():
            atomic_write(target, source.read_bytes())
    atomic_write(hash_path(folder, name), stored_hash.encode("utf-8"))   # last: marks a whole copy
    return mp3_path(folder, name)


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
        for path in (hash_path(folder, mp3.stem), *_sidecars(folder, mp3.stem), mp3):
            remove_file(path)
    if not any(folder.iterdir()):
        folder.rmdir()


def audio_status(project: Project, provider: TTSProvider | None = None) -> list[BeatAudioStatus]:
    """State of every beat's audio in ``project.audio_dir``, in video order. No API key needed.

    Each beat is checked with the provider of its own voice (``voices:``);
    ``provider`` replaces them all (tests)."""
    from vidgen.tts import beat_providers

    providers = beat_providers(project) if provider is None else {beat.id: provider for _, beat in project.beats()}
    audio_dir = project.audio_dir
    spoken = project.spoken_texts()  # the hash covers what the TTS says (pronunciation applied)
    result = []
    for scene, beat in project.beats():
        mp3 = mp3_path(audio_dir, beat.id)
        if not mp3.is_file():
            state: AudioState = "missing"
        elif is_up_to_date(providers[beat.id], audio_dir, beat.id, spoken[beat.id]):
            state = "ok"
        else:
            state = "stale"
        result.append(BeatAudioStatus(scene.id, beat.id, beat.text, state, mp3, hash_path(audio_dir, beat.id)))
    return result


def format_audio_summary(statuses: Iterable[BeatAudioStatus]) -> str:
    """``"18 ok, 2 stale, 1 missing"``."""
    counts = Counter(s.state for s in statuses)
    return ", ".join(f"{counts[state]} {state}" for state in STATES)


def _beat_ids_using(audio_dir: Path, project: Project) -> set[str]:
    """Beat ids of the base config and of every variant whose audio lives in ``audio_dir``."""
    ids: set[str] = set()
    base = project if project.variant is None else Project.load(project.config_file)
    candidates = [base]
    for name in base.config.variants:
        try:
            candidates.append(Project.load(project.config_file, variant=name))
        except VidgenError:
            continue  # an invalid variant is reported by `vidgen validate`
    for candidate in candidates:
        if candidate.audio_dir == audio_dir:
            ids.update(beat.id for _, beat in candidate.beats())
    return ids


def orphaned_audio(project: Project) -> list[Path]:
    """MP3s in ``project.audio_dir`` whose beat id no config sharing that folder uses (sorted).

    They are only reported, never deleted. A config without any beat (a ``film.yaml`` of
    ``video_clip`` scenes beside the ``video.yaml`` that made the voices) has no say: none.
    """
    audio_dir = project.audio_dir
    if not audio_dir.is_dir() or not any(True for _ in project.beats()):
        return []
    known = {beat.id for _, beat in project.beats()} | _beat_ids_using(audio_dir, project)
    return sorted(p for p in audio_dir.glob("*.mp3") if p.is_file() and p.stem not in known)


def atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` to a temporary file next to ``path``, then replace ``path`` with it.

    ``path`` is either left untouched or fully written (see :mod:`vidgen.fileio`).
    """
    write_bytes_atomic(path, data)
