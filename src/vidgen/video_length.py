"""How long the video will be, and whether that is what ``length:`` asks for.

:func:`planned_length` is the length ``vidgen render`` will give the video, from the narration
MP3s there are (the word count for the other beats), the pauses and the fade-outs
(:class:`~vidgen.videoplan.VideoPlan`), or that of the sound of an audio-only project.
``vidgen validate`` prints it and warns (:func:`length_warnings`) when it is outside ``length:``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vidgen.config import LengthLimits
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.text_units import estimated_words
from vidgen.videoplan import VideoPlan, beat_seconds, scene_types

#: How many of the longest scenes the warning names.
LONGEST_SCENES = 3


@dataclass(frozen=True)
class PlannedLength:
    """The planned length: ``seconds`` of the whole, ``scenes`` as ``(id, seconds)`` in order,
    and the ``words_per_second`` of its narration (``None`` without beats). ``seconds`` is
    ``None`` when it cannot be planned: ``problem`` says why, or is empty when the project's
    extensions do not load (``vidgen validate`` reports that itself)."""

    seconds: float | None
    scenes: tuple[tuple[str, float], ...] = ()
    words_per_second: float | None = None
    problem: str = ""


def planned_length(project: Project) -> PlannedLength:
    """The length of ``project``'s final render as planned (see the module doc)."""
    try:
        with scene_types(project):
            try:
                return _planned(project)
            except VidgenError as exc:   # an audio file that cannot be read
                return PlannedLength(None, problem=str(exc))
    except VidgenError:
        return PlannedLength(None)


def _planned(project: Project) -> PlannedLength:
    from vidgen.audio_only import planned_durations

    config = project.config
    if config.audio_only:
        durations, seconds = planned_durations(project)
    else:
        plan = VideoPlan(project, config.format.fps)
        durations, seconds = [slot.duration for slot in plan.scenes], plan.duration
    beats = [beat for _, beat in project.beats()]
    spoken = sum(beat_seconds(project, beat.id, beat.text) for beat in beats)
    words = sum(estimated_words(beat.text) for beat in beats)
    rate = words / spoken if words and spoken else config.narration.words_per_second
    return PlannedLength(seconds, tuple((spec.id, length) for spec, length in zip(config.scenes, durations)), rate if beats else None)


def seconds_over(seconds: float, limits: LengthLimits) -> float:
    """By how much ``seconds`` is over the maximum, or (below 0) under the minimum; 0 inside.
    To 0.01 s, so a length on the limit is inside."""
    if seconds > limits.max:
        return round(seconds - limits.max, 2)
    if limits.min is not None and seconds < limits.min:
        return round(seconds - limits.min, 2) or 0.0   # not -0.0
    return 0.0


def length_warnings(project: Project) -> list[str]:
    """What ``vidgen validate`` warns about the planned length: an audio file it cannot be planned
    with, or a length outside ``length:``, with the words to cut or add. Over a Short's
    ``max_seconds`` that is not above the maximum of ``length:``, only
    :func:`vidgen.cuts.shorts_warnings` warns."""
    planned, limits = planned_length(project), project.config.length_limits
    if planned.seconds is None:
        return [f"duration: the length cannot be planned: {planned.problem}"] if planned.problem else []
    if limits is None:
        return []
    over = seconds_over(planned.seconds, limits)
    zones = project.config.shorts_zones
    if over == 0 or (over > 0 and zones is not None and zones.max_seconds <= limits.max):
        return []
    limit = limits.max if over > 0 or limits.min is None else limits.min
    goal = "max" if limits.target is None else f"target {limits.target:g} s ± {limits.max - limits.target:g}"
    amount = f"{abs(over):.1f}" if abs(over) >= 0.05 else f"{abs(over):.2f}"
    parts = [
        f"length: the {'audio' if project.config.audio_only else 'video'} is planned {planned.seconds:.1f} s long, "
        f"{amount} s {'over' if over > 0 else 'under'} its {limit:g} s ({goal})"
    ]
    if planned.words_per_second is not None:
        words = math.ceil(abs(over) * planned.words_per_second - 1e-6)
        parts.append(f"{'cut' if over > 0 else 'add'} about {words} word{'' if words == 1 else 's'}")
    if over > 0:
        longest = sorted(planned.scenes, key=lambda scene: -scene[1])[:LONGEST_SCENES]
        parts.append("longest scenes: " + ", ".join(f"{scene_id} {seconds:.1f} s" for scene_id, seconds in longest))
    return ["; ".join(parts)]
