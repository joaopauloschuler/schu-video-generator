"""``ctx.voice`` for ``web`` scenes with ``voice_data: true``: how loud each line of the scene is per
video frame, and when it is heard. ``data/web/voice.js`` turns the data into ``ctx.voice``."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from vidgen.errors import VidgenError

HELPER_FILE = Path(__file__).resolve().parent.parent / "data" / "web" / "voice.js"
#: Seconds of sound a level is measured over: two periods of a deep voice, so that its waves do not shake the level.
LEVEL_WINDOW = 0.04
#: Seconds between the moments a line's level 1 is looked for among, the same at every frame rate.
LEVEL_STEP = 0.01
#: Level 1 is this percentile of a line's sounding moments: a click or one hard consonant then leaves the rest of the line as open as it was.
FULL_PERCENTILE = 90
#: A moment softer than this share of the loudest is a pause, not a sounding moment.
PAUSE_SHARE = 0.05
#: A recording that never gets louder than this (RMS, 1 is full scale) is silence.
SILENT_RMS = 1e-4


def helper_source() -> str:
    """The page's voice helper (``data/web/voice.js``)."""
    return HELPER_FILE.read_text(encoding="utf-8")


def helper_digest() -> str:
    return hashlib.sha256(HELPER_FILE.read_bytes()).hexdigest()


def _rms_at(samples: np.ndarray, rate: int, seconds: np.ndarray) -> np.ndarray:
    """The RMS of mono ``samples`` over the :data:`LEVEL_WINDOW` around each of ``seconds``; silence outside them."""
    energy = np.concatenate([[0.0], np.cumsum(samples.astype(np.float64) ** 2)])
    half = LEVEL_WINDOW / 2
    first, last = (np.clip(np.round((seconds + side) * rate).astype(int), 0, len(samples)) for side in (-half, half))
    return np.sqrt(np.maximum(energy[last] - energy[first], 0.0) / (LEVEL_WINDOW * rate))


def _full_level(rms: np.ndarray) -> float:
    """The RMS that counts as level 1 among a recording's ``rms`` every :data:`LEVEL_STEP`; 0 for silence."""
    loudest = float(rms.max(initial=0.0))
    if loudest <= SILENT_RMS:
        return 0.0
    return float(np.percentile(rms[rms > PAUSE_SHARE * loudest], FULL_PERCENTILE))


def _frames_of(start: float, end: float, fps: int) -> range:
    """The video frames that show some of ``start``..``end`` (seconds), at least one."""
    first = math.floor(start * fps + 1e-6)
    return range(first, max(math.ceil(end * fps - 1e-6), first + 1))


def _recorded_line(mp3: Path, start: float, cut: float, fps: int) -> tuple[range, np.ndarray]:
    """The frames in which the speech of ``mp3``, played from the scene's second ``start`` and cut ``cut`` seconds later, is
    heard, and its level in each: 1 is :func:`_full_level` of the whole recording. No frames for a silent recording."""
    from vidgen.sfx import RATE, decode_audio
    from vidgen.speech import speech_bounds

    speech_start, speech_end = speech_bounds(mp3)
    samples = decode_audio(mp3, mono=True)[:, 0]
    full = _full_level(_rms_at(samples, RATE, np.arange(speech_start, speech_end, LEVEL_STEP)))
    if full == 0 or speech_start >= cut:
        return range(0), np.zeros(0)
    frames = _frames_of(start + speech_start, start + min(speech_end, cut), fps)
    return frames, np.minimum(_rms_at(samples, RATE, (np.array(frames) + 0.5) / fps - start) / full, 1.0)


def _estimated_line(words: Sequence[Mapping[str, Any]], end: float, fps: int, language: str | None) -> tuple[range, np.ndarray]:
    """As :func:`_recorded_line` for a line without a recording, cut at the scene's second ``end``: one opening per
    syllable of its ``words`` (of ``ctx.beats``: ``text``, ``start``, ``end``)."""
    from vidgen.speech import syllables

    if not words or words[0]["start"] >= end:
        return range(0), np.zeros(0)
    frames = _frames_of(words[0]["start"], min(words[-1]["end"], end), fps)
    middles = (np.array(frames) + 0.5) / fps
    levels = np.zeros(len(frames))
    for word in words:
        count = syllables(word["text"], language)
        length = word["end"] - word["start"]
        if count and length > 0:
            through = (middles - word["start"]) / length
            inside = (through >= 0) & (through < 1)
            levels[inside] = np.sin(np.pi * max(round(count), 1) * through[inside]) ** 2
    return frames, levels


def scene_voice(scene: Any, beats: Sequence[Mapping[str, Any]], fps: int, frames: int) -> dict[str, Any]:
    """``ctx.voice`` of a ``web`` scene (a ``NarratedScene`` being rendered) as the page is given it, ``beats`` being its
    ``ctx.beats``: ``voices``, the film's voice names, and per beat its ``id``, its ``voice``, the ``first`` of the
    ``frames`` in which it is heard and its ``levels`` from there (0 to 1, each line against its own loud moments).
    A line is measured as it is played (:attr:`~vidgen.project.Project.narration_dir`), up to where the next one cuts it."""
    from vidgen.voices import DEFAULT_VOICE, voice_names

    project = scene.project
    names, narration_dir = project.voice_names(), project.narration_dir
    lines = []
    for beat in beats:
        cut = scene.beat_window(beat["id"]).shape.cut
        heard_for = math.inf if cut is None else cut
        mp3 = narration_dir / f"{beat['id']}.mp3"
        try:
            recorded = _recorded_line(mp3, beat["start"], heard_for, fps) if mp3.is_file() else None
        except VidgenError:   # unreadable: timed as if it were not there
            recorded = None
        shown, levels = recorded or _estimated_line(beat.get("units", beat["words"]), beat["start"] + heard_for, fps, project.config.language)
        lines.append({"id": beat["id"], "voice": names[beat["id"]] or DEFAULT_VOICE, "first": shown.start,
                      "levels": [round(float(level), 3) for level in levels[:max(frames - shown.start, 0)]]})
    return {"fps": fps, "voices": voice_names(project.config), "beats": lines}


__all__ = ["HELPER_FILE", "helper_digest", "helper_source", "scene_voice"]
