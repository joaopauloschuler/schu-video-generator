"""Composed music through the Synthesizer: :func:`render_score` hands the parts of a :class:`~vidgen.score.Score` to
its instruments (:meth:`vidgen.sound_track.SoundTrack.play_placed`), each at its level, and sets the sum to the music level.

The ``symusic_*`` functions are for writing a MIDI file (:func:`vidgen.score.write_midi`), which needs symusic; nothing here
imports it until then."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from vidgen.errors import incomplete_install, REINSTALL, VidgenError

if TYPE_CHECKING:
    from vidgen.score import Part, Score
    from vidgen.studio.render import PlacedNote

#: The symusic release pyproject.toml pins.
SYMUSIC_VERSION = "0.5.9"
#: Bumped when the sound of the same score changes (this file or the Synthesizer), so cached renders are made again.
RENDERER_VERSION = 3
#: Seconds added after the score's end for the notes' release and the reverb to die away, and the seconds at their end over
#: which they fade out.
TAIL_SECONDS = 3.0
_FADE_SECONDS = 1.0
#: The room all parts play in; a part's ``reverb`` is its ``mix``.
_ROOM = {"size": 1.6, "tone": 5000.0, "predelay": 0.012}
#: Integrated loudness (LUFS) of the part with the highest volume, before the whole is set to the music level.
_PART_LEVEL = -28.0


def symusic_version() -> str | None:
    """The installed symusic version, or ``None`` when it is not installed."""
    try:
        return importlib.metadata.version("symusic")
    except importlib.metadata.PackageNotFoundError:
        return None


def symusic_status() -> str:
    """One line on symusic: installed and usable, another version, or how to install it."""
    version = symusic_version()
    if version is None:
        return f"not installed: {REINSTALL}"
    if version != SYMUSIC_VERSION:
        return f"{version} installed, but schu-video-generator needs {SYMUSIC_VERSION}: {REINSTALL}"
    return version


def require_symusic() -> Any:
    """Import and return the ``symusic`` module; :class:`VidgenError` saying to reinstall when it is
    missing or another version than :data:`SYMUSIC_VERSION` is installed."""
    version = symusic_version()
    if version is None:
        raise VidgenError(f"a MIDI file needs symusic: {incomplete_install(f'symusic {SYMUSIC_VERSION}')}")
    if version != SYMUSIC_VERSION:
        raise VidgenError(
            f"a MIDI file needs symusic {SYMUSIC_VERSION}, and {version} is installed: {REINSTALL}"
        )
    import symusic

    return symusic


def render_key(score: Score) -> str:
    """The cache key (SHA-256 hex) of a render: the score's fingerprint, :data:`RENDERER_VERSION` and the sample rate."""
    from vidgen.sfx import RATE

    data = {"score": score.fingerprint(), "renderer": RENDERER_VERSION, "rate": RATE}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


def _placed(score: Score, part: Part) -> list[PlacedNote]:
    """The part's notes in samples and dB, a drum kit's by the names of its hits."""
    from vidgen.sfx import RATE
    from vidgen.studio.kit import hit_name
    from vidgen.studio.patterns import note_dynamic
    from vidgen.studio.render import PlacedNote

    out = []
    for note in part.notes:
        start, end = (round(score.seconds_at(beat) * RATE) for beat in (note.start, note.end))
        out.append(PlacedNote(start, max(end - start, 1), hit_name(note.pitch) if part.drums else note.pitch, note_dynamic(note.velocity)))
    return out


def _mixed(score: Score) -> np.ndarray:
    from vidgen.music import _finish
    from vidgen.sfx import RATE
    from vidgen.sound_track import SoundTrack
    from vidgen.studio.instruments import find_instrument

    track = SoundTrack(score.length_seconds + TAIL_SECONDS)
    loudest = max(part.volume for part in score.parts if part.notes)
    for part in score.parts:
        if part.notes:
            reverb = {"mix": part.reverb, **_ROOM} if part.reverb else None
            track.play_placed(find_instrument(part.instrument), _placed(score, part), _PART_LEVEL + part.volume - loudest, part.pan, reverb, dict(part.settings))
    if not track.samples.any():
        raise VidgenError("score: the rendered music is silent (are its notes too low or too high to be heard?)")
    fade = round(_FADE_SECONDS * RATE)
    track.samples[-fade:] *= (0.5 + 0.5 * np.cos(np.pi * np.arange(1, fade + 1) / fade))[:, None]
    return _finish(track.samples.astype(np.float64))


def render_score(score: Score, cache_dir: Path | None = None) -> np.ndarray:
    """``score`` played: float32 stereo ``(n, 2)`` at 48 kHz, the score's length plus :data:`TAIL_SECONDS`, at the music
    level (:data:`vidgen.music.MUSIC_LEVEL`), read-only. With ``cache_dir``, a render is kept there as
    ``score-<render_key>.npy`` and reused."""
    from vidgen.music_pieces import kept_audio

    if not any(part.notes for part in score.parts):
        raise VidgenError("score: it has no notes")
    return kept_audio(None if cache_dir is None else cache_dir / f"score-{render_key(score)}.npy", lambda: _mixed(score))
