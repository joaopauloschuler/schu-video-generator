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
from vidgen.text_units import CJK_LETTER, estimated_words
from vidgen.videoplan import VideoPlan, beat_seconds, scene_types

#: How many of the longest scenes the warning names.
LONGEST_SCENES = 3
#: A length this close to a limit (seconds) is on it: a frame, which one decimal does not show.
ON_THE_LIMIT = 0.05


@dataclass(frozen=True)
class PlannedLength:
    """The planned length: ``seconds`` of the whole, ``scenes`` as ``(id, seconds)`` in order,
    and the ``units_per_second`` of its narration (``None`` without beats), in words, or in
    characters (``unit``) for one written mostly in Chinese or Japanese. ``seconds`` is ``None``
    when it cannot be planned: ``problem`` says why, or is empty when the project's extensions do
    not load (``vidgen validate`` reports that itself)."""

    seconds: float | None
    scenes: tuple[tuple[str, float], ...] = ()
    units_per_second: float | None = None
    unit: str = "word"
    problem: str = ""


def planned_length(project: Project) -> PlannedLength:
    """The length of ``project``'s final render as planned (see the module doc)."""
    try:
        with scene_types(project):
            try:
                return _planned(project)
            except VidgenError as exc:   # an audio file that cannot be read, a failing outro_seconds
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
    characters = sum(len(CJK_LETTER.findall(beat.text)) for beat in beats)
    unit, count = ("character", characters) if characters > words else ("word", words)
    rate = count / spoken if count and spoken else config.narration.words_per_second
    scenes = tuple((spec.id, length) for spec, length in zip(config.scenes, durations))
    return PlannedLength(seconds, scenes, rate if beats else None, unit)


def seconds_over(seconds: float, limits: LengthLimits) -> float:
    """By how much ``seconds`` is over the maximum, or (below 0) under the minimum, to 0.01 s;
    0 inside and :data:`ON_THE_LIMIT`."""
    if seconds > limits.max:
        over = round(seconds - limits.max, 2)
    elif limits.min is not None and seconds < limits.min:
        over = round(seconds - limits.min, 2)
    else:
        return 0.0
    return over if abs(over) > ON_THE_LIMIT else 0.0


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
    parts = [
        f"length: the {'audio' if project.config.audio_only else 'video'} is planned {planned.seconds:.1f} s long, "
        f"{abs(over):.1f} s {'over' if over > 0 else 'under'} its {limit:g} s ({goal})"
    ]
    if planned.units_per_second is not None:
        count = math.ceil(abs(over) * planned.units_per_second - 1e-6)
        parts.append(f"{'cut' if over > 0 else 'add'} about {count} {planned.unit}{'' if count == 1 else 's'}")
    if over > 0:
        longest = sorted(planned.scenes, key=lambda scene: -scene[1])[:LONGEST_SCENES]
        parts.append("longest scenes: " + ", ".join(f"{scene_id} {seconds:.1f} s" for scene_id, seconds in longest))
    return ["; ".join(parts)]
