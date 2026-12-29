"""Speech that a project's own script made (directed, paced or mixed), stored as the author's recording of a beat
(``audio/<beat>.mp3``) with its word times: :func:`save_line`."""

from __future__ import annotations

import logging
import math
import unicodedata
from collections.abc import Iterable, Sequence
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from vidgen.errors import VidgenError

if TYPE_CHECKING:
    from vidgen.project import Project
    from vidgen.pronunciation import Spoken

log = logging.getLogger("vidgen.narration_save")

#: Seconds a word's times may lie outside the samples: they were rounded.
_TOLERANCE = 0.01


def save_line(
    project: Project, beat_id: str, samples: np.ndarray, rate: int, words: Iterable[tuple[str, float, float]] | None = None
) -> Path:
    """Store ``samples`` (floats, full scale 1.0, mono ``(n,)`` or stereo ``(n, 2)``, ``rate`` per second) as the author's own
    recording of the beat, which ``vidgen tts`` leaves alone, and return its MP3. The recording it replaces is kept, except
    an earlier one of this function for the same text; the same samples again leave the MP3 as it is.

    ``words``: ``[(text, start, end), ...]`` in seconds of ``samples``, the words as the voice says them (with a
    ``pronunciation:`` entry, its spoken form); without them the words' times are estimated. Capitals and punctuation do
    not count, voice sounds (``[laugh]``) may be left out, and a word may start before the one before it has ended."""
    beat = next((beat for _, beat in project.beats() if beat.id == beat_id), None)
    if beat is None:
        from vidgen.videogen import did_you_mean

        raise VidgenError(f"save_line: unknown beat '{beat_id}'{did_you_mean(beat_id, [b.id for _, b in project.beats()])}")
    where = f"save_line: beat '{beat_id}'"
    sound = _checked_samples(where, samples)
    if not isinstance(rate, Real) or not float(rate).is_integer() or rate <= 0:
        raise VidgenError(f"{where}: rate must be a whole number of samples per second, not {rate!r}")
    seconds = len(sound) / rate
    spoken = project.spoken(beat)
    alignment = None if words is None else (spoken.spoken, _character_times(where, spoken, words, seconds))

    from vidgen.narration_import import ImportedRecording, store_recordings   # they load the voice providers
    from vidgen.tts.cache import audio_status, mp3_path
    from vidgen.tts.openrouter import convert_to_mp3
    from vidgen.tts.run import locked_audio_folder

    input_args = ["-f", "f32le", "-ar", str(int(rate)), "-ac", str(sound.shape[1])]
    audio = convert_to_mp3(sound.astype("<f4").tobytes(), input_args, source=f"the samples of {beat_id}")
    with locked_audio_folder(project, False, log.warning):
        mp3 = mp3_path(project.audio_dir, beat_id)
        statuses = {status.beat_id: status for status in audio_status(project)}
        recording = ImportedRecording(beat_id, mp3, audio, seconds, by_script=True, alignment=alignment)
        store_recordings(project, statuses, {beat_id: recording})
    return mp3


def _checked_samples(where: str, samples: np.ndarray) -> np.ndarray:
    """``samples`` as an ``(n, channels)`` array; warns when they clip."""
    sound = np.asarray(samples)
    if sound.ndim not in (1, 2) or (sound.ndim == 2 and sound.shape[1] not in (1, 2)):
        raise VidgenError(f"{where}: samples must have the shape (n,) or (n, 2), not {sound.shape}")
    if not len(sound):
        raise VidgenError(f"{where}: samples is empty")
    if not np.issubdtype(sound.dtype, np.floating):
        raise VidgenError(f"{where}: samples must be floats with a full scale of 1.0, not {sound.dtype}")
    if not np.isfinite(sound).all():
        raise VidgenError(f"{where}: samples has values that are not finite numbers (NaN or infinity)")
    peak = float(np.abs(sound).max())
    if peak > 1.0:
        log.warning("%s: the samples peak at %.2f and are clipped at 1.0; make them quieter by a factor of %.2f", where, peak, peak)
        sound = np.clip(sound, -1.0, 1.0)
    return sound.reshape(len(sound), -1)


def _said_characters(text: str) -> list[tuple[str, int]]:
    """The characters of ``text`` that a voice says, without capitals and accents, each with its place in ``text``."""
    from vidgen.speech import says_nothing

    return [(part, at) for at, ch in enumerate(text) for part in unicodedata.normalize("NFD", ch.casefold()) if not says_nothing(part)]


def _character_times(where: str, spoken: Spoken, words: Iterable[tuple[str, float, float]], seconds: float) -> dict[str, Any]:
    """The times of the characters of ``spoken.spoken`` for :func:`vidgen.speech.write_alignment`, from the ``words`` said in it."""
    from vidgen.narration_cut import spread_over_characters

    text = spoken.spoken
    said = _said_characters(text)
    # Where a voice sound or emotion tag begins in ``said``, which ``words`` may leave out -> where it ends.
    extras = {
        sum(at < r.spoken_start for _, at in said): sum(at < r.spoken_end for _, at in said) for r in spoken.replacements if r.start == r.end
    }
    pieces: list[tuple[int, int, tuple[float, float] | None]] = []   # characters of `text` and their time, None: left out
    done = 0

    def leave_out_extra() -> bool:
        nonlocal done
        after = extras.get(done, done)
        if after == done:
            return False
        pieces.append((said[done][1], said[after - 1][1] + 1, None))
        done = after
        return True

    for number, (word, start, end) in enumerate(_checked_words(where, words, seconds)):
        letters = [part for part, _ in _said_characters(word)]
        if not letters:
            continue
        while letters != [part for part, _ in said[done : done + len(letters)]]:
            if not leave_out_extra():
                instead = f"where the voice says '{_word_at(text, said[done][1])}'" if done < len(said) else "after the end of the line"
                raise VidgenError(f"{where}: words[{number}] is '{word}' {instead}; the voice says: {text}")
        pieces.append((said[done][1], said[done + len(letters) - 1][1] + 1, (start, end)))
        done += len(letters)
    while leave_out_extra():
        pass
    if done < len(said):
        raise VidgenError(f"{where}: words ends before '{_word_at(text, said[done][1])}'; the voice says: {text}")
    return spread_over_characters(text, _with_punctuation(text, [piece[:2] for piece in pieces]), _filled([piece[2] for piece in pieces], seconds))


def _checked_words(where: str, words: Iterable[tuple[str, float, float]], seconds: float) -> list[tuple[str, float, float]]:
    """``words`` with their times inside 0 to ``seconds``; refuses times that run backwards or past the end."""
    checked: list[tuple[str, float, float]] = []
    for number, row in enumerate(words):
        try:
            word, start, end = row
            start, end = float(start), float(end)
            valid = isinstance(word, str) and math.isfinite(start) and math.isfinite(end)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise VidgenError(f"{where}: words[{number}] must be (text, start, end) with the times in seconds, not {row!r}")
        named = f"{where}: words[{number}] ('{word}')"
        if end < start:
            raise VidgenError(f"{named} ends at {end:.2f} s, before its start at {start:.2f} s")
        if checked and start < checked[-1][1]:
            raise VidgenError(f"{named} starts at {start:.2f} s, before the word before it, which starts at {checked[-1][1]:.2f} s")
        if start < -_TOLERANCE or end > seconds + _TOLERANCE:
            raise VidgenError(f"{named} is said from {start:.2f} to {end:.2f} s, but the samples last {seconds:.2f} s")
        checked.append((word, min(max(start, 0.0), seconds), min(max(end, 0.0), seconds)))
    return checked


def _word_at(text: str, at: int) -> str:
    """The word of ``text`` that its character ``at`` belongs to."""
    from vidgen.text_units import word_spans

    return next(text[start:end] for start, end in word_spans(text, units=True) if start <= at < end)


def _with_punctuation(text: str, spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """``spans`` of ``text``, each longer by the marks next to it: those after it first, then those before it."""
    wider: list[tuple[int, int]] = []
    for (start, end), limit in zip(spans, [*(start for start, _ in spans[1:]), len(text)]):
        while end < limit and not text[end].isspace():
            end += 1
        while start > (wider[-1][1] if wider else 0) and not text[start - 1].isspace():
            start -= 1
        wider.append((start, end))
    return wider


def _filled(times: Sequence[tuple[float, float] | None], seconds: float) -> list[tuple[float, float]]:
    """``times`` with each ``None`` from the end of the one before to the start of the next that is known."""
    filled: list[tuple[float, float]] = []
    for number, time in enumerate(times):
        if time is None:
            before = filled[-1][1] if filled else 0.0
            time = before, max(before, next((later[0] for later in times[number + 1 :] if later is not None), seconds))
        filled.append(time)
    return filled


__all__ = ["save_line"]
