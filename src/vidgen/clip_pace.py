"""Steps of a ``video_clip`` that name a moment of the recording (``steps: [{at: 12.5}, ...]``):
which part of the file plays from each such step's beat to the next one's, at what speed
(``pace: hold | fit``), and the sound of those parts.

:func:`paced_timing` gives the :class:`PacedTiming` of a scene from the seconds its beats start
at. The scene (whole frames of the render) and an audio-only render (the audio's beat times)
both use it, so the picture and the sound change part at the same moment.
"""

from __future__ import annotations

import logging
import tempfile
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from vidgen.clip_join import clip_params
from vidgen.clips import ClipInfo, ClipTiming, clip_audio, clip_timing, fit_speed, probe_clip
from vidgen.config import CutPlaces
from vidgen.errors import Problem, VidgenError
from vidgen.sfx import RATE, decode_audio, faded, write_wav

log = logging.getLogger("vidgen.scenes")

#: The scene's clock is a sum of frame lengths: a segment has started this close (seconds) before its start.
CLOCK_TOLERANCE = 1e-4
#: Seconds over which the sound of each part fades in and out, so that a cut does not click.
SOUND_RAMP = 0.01
#: Less than this of the file (seconds) lost to a cut is not reported.
CUT_WARNING = 0.1


@dataclass(frozen=True)
class Segment:
    """The part of the file a step with ``at`` plays: ``timing``, from ``start`` to ``until``
    seconds after the clip started. A frozen frame is a part without length."""

    start: float
    until: float
    timing: ClipTiming

    @property
    def lost(self) -> float:
        """Seconds of the file at the end of the part that there is no time to show."""
        return max(self.timing.span - (self.until - self.start) * self.timing.speed, 0.0)


@dataclass(frozen=True)
class PacedTiming:
    """The ``segments`` of a clip in order; the last one plays on after its ``until`` (the fade-out)."""

    segments: tuple[Segment, ...]

    def source_time(self, played: float) -> float:
        """The time in the file shown ``played`` seconds after the clip started."""
        index = bisect_right(self.segments, played + CLOCK_TOLERANCE, key=lambda segment: segment.start) - 1
        segment = self.segments[max(index, 0)]
        return segment.timing.source_time(played - segment.start)


def beats_problem(params: Any, beats: int) -> str | None:
    """Why the steps with ``at`` of a scene with ``beats`` beats (in the full video, for a cut) have
    no beat each (``None``: they do)."""
    if not params.paced or 0 < len(params.steps) <= beats:
        return None
    if beats == 0:
        return "steps with at: start on beats, and this scene has none; use trim: in a silent scene"
    return f"{len(params.steps)} steps on {beats} beat{'s' if beats > 1 else ''}: steps with at: need a beat each"


def at_problems(params: Any, info: ClipInfo) -> list[str]:
    """The ``at`` times outside the part of the file that can play (``trim``, or all of it)."""
    whole = clip_timing(params, info, 0.0)
    return [
        f"steps[{k}].at: {step.at:g} s is outside the part of the file that can play ({whole.start:g}-{whole.end:g} s)"
        for k, step in enumerate(params.steps) if step.at is not None and not whole.start <= step.at < whole.end
    ]


def pace_problems(config: Any) -> list[Problem]:
    """``video_clip`` scenes whose steps with ``at`` do not have a beat each."""
    problems: list[Problem] = []
    for index, spec in enumerate(config.scenes):
        params = clip_params(spec)
        problem = beats_problem(params, spec.full_beats) if params is not None else None
        if problem is not None:
            problems.append(Problem(f"scenes[{index}].params.steps", problem))
    return problems


def paced_timing(params: Any, info: ClipInfo, beat_starts: Sequence[float], cut_places: CutPlaces | None = None) -> PacedTiming:
    """What a scene with ``params`` (some step has ``at``) plays when. ``beat_starts``: seconds
    after the clip started at which each beat starts, then the end of the last beat. In a cut
    (``cut_places``) a kept beat plays the part it is in in the full video, from the part's start,
    or on from the kept beat before it when that one plays the same part."""
    places = cut_places.kept if cut_places is not None else range(len(beat_starts) - 1)
    problem = beats_problem(params, cut_places.of if cut_places is not None else len(places))
    problems = [f"steps: {problem}"] if problem is not None else at_problems(params, info)
    if problems:
        raise VidgenError(problems[0])
    whole = clip_timing(params, info, 0.0)
    # the parts of the file: the beat each starts on in the full video, and its first moment
    parts = [(k, step.at, step.freeze) for k, step in enumerate(params.steps) if step.at is not None]
    if params.steps[0].at is None:
        parts.insert(0, (0, whole.start, False))
    ends = [at for _, at, _ in parts[1:]] + [whole.end]
    played = [bisect_right(parts, place, key=lambda part: part[0]) - 1 for place in places]   # the part of each beat
    changes = [j for j, part in enumerate(played) if j == 0 or part != played[j - 1]]
    segments = []
    for j, following in zip(changes, [*changes[1:], len(played)]):
        start, until = beat_starts[j], beat_starts[following]
        (_, at, frozen), end = parts[played[j]], ends[played[j]]
        if frozen:
            timing = ClipTiming(at, at)
        elif params.pace == "fit":
            timing = ClipTiming(at, end, fit_speed(end - at, until - start, *params.fit_range))
        else:
            timing = ClipTiming(at, end, params.speed)
        segments.append(Segment(start, until, timing))
    return PacedTiming(tuple(segments))


def warn_cuts(scene_id: str, params: Any, timing: PacedTiming) -> None:
    """Log what of the file the narration leaves no time for: before the next step's ``at``, or
    (only with ``pace: fit``, which should show it) before the scene ends."""
    for segment in timing.segments:
        last = segment is timing.segments[-1]
        if segment.lost <= CUT_WARNING or (last and params.pace != "fit"):
            continue
        log.warning(
            "scene '%s': the last %.1f s of the clip's %.1f-%.1f s are not shown: %s after %.1f s at speed %.2g (%s)",
            scene_id, segment.lost, segment.timing.start, segment.timing.end, "the scene ends" if last else "the next step starts",
            segment.until - segment.start, segment.timing.speed,
            "end it earlier with trim:, or raise fit_range" if last else "raise fit_range, or say more" if params.pace == "fit" else "use pace: fit, a higher speed: or say more",
        )


def paced_audio(path: Path, out: Path, timing: PacedTiming, *, length: float, volume: float = 1.0, fade: float = 0.5) -> bool:
    """:func:`vidgen.clips.clip_audio` for a :class:`PacedTiming`: each part's sound from its start,
    silence before the first part and while a frame holds or is frozen."""
    if not probe_clip(path).audio:
        return False
    sound = np.zeros((round(length * RATE), 2), dtype=np.float32)
    with tempfile.TemporaryDirectory(prefix="vidgen_pace_") as folder:
        part = Path(folder) / "part.wav"
        for segment in timing.segments:
            until = length if segment is timing.segments[-1] else min(segment.until, length)
            seconds = min(until - segment.start, segment.timing.length)
            if seconds <= 2 * SOUND_RAMP:
                continue
            clip_audio(path, part, segment.timing, length=seconds, volume=volume, fade=0.0)
            first = round(segment.start * RATE)
            samples = decode_audio(part)[: len(sound) - first]
            sound[first : first + len(samples)] = faded(samples, SOUND_RAMP, SOUND_RAMP)
    write_wav(out, faded(sound, 0.0, fade))
    return True
