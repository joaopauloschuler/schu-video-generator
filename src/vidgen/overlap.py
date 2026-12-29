"""Overlapping speech and interruptions: the timeline maths and the mix plan
of beats that start before the beat before them ends, or at a second of their scene. No manim.

A beat's ``overlap: S`` starts it ``S`` seconds before the speech of the beat before it ends
(its MP3's trailing silence cut off, :func:`~vidgen.speech.speech_bounds`); both voices are
heard, the earlier one :data:`OVERLAP_DIP_DB` lower from where the later one starts.
``interrupt: true`` cuts the earlier line where the beat starts (a :data:`INTERRUPT_FADE` fade).
Without ``overlap`` it starts inside that line's last word, :data:`INTERRUPT_WORD_SHARE` of the
way through it (the word timings stored with its MP3), so at most the word's final part is cut;
without stored timings :data:`INTERRUPT_LEAD` before that line's speech ends. Only beats after
the first of a scene may have them, so scenes still start and end as planned.

A beat's ``start: S`` starts its recording ``S`` seconds after its scene starts: later than the
line before ends, the time between is silence instead of the pad; earlier, it overlaps that line
(or cuts it, with ``interrupt``). On a scene's first beat it is the scene's lead, the time before
any line. :func:`scene_windows` gives a scene's lead and windows; whatever times beats asks it.
A scene's ``duration`` ends its last beat's window: the silence after its last line lasts until the
scene's fade-out (:func:`seconds_before_fade`).

Each beat gets a :class:`BeatWindow` (:func:`beat_windows`): a beat whose next beat neither
overlaps nor interrupts it keeps ``d`` for its own animations and ``d + narration.pad`` until
the next beat, as before; one the next beat joins gets the time until the next beat starts and
no pad. With ``narration.pad_from: speech`` the pad is the silence between the speech of two
lines: a beat nothing joins lasts until its speech ends, and the silence at the start of the next MP3
is part of the pad.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from pathlib import Path

    from vidgen.config import BeatConfig, NarrationConfig, SceneConfig, VideoConfig
    from vidgen.errors import Problem
    from vidgen.project import Project
    from vidgen.speech import WordTime

#: How far into the earlier line's last word (a share of its length) an ``interrupt`` without
#: ``overlap`` starts, when the word's times are stored with its MP3.
INTERRUPT_WORD_SHARE = 0.7
#: Seconds an ``interrupt`` without ``overlap`` starts before the earlier line's speech ends when
#: its word times are only estimated (short, so no whole word is cut).
INTERRUPT_LEAD = 0.2
#: Seconds over which an interrupted line fades out from the cut.
INTERRUPT_FADE = 0.05
#: How much (dB) the earlier line is lowered while a later one overlaps it, so the new line
#: leads and both stay audible.
OVERLAP_DIP_DB = 3.0
#: Seconds over which that dip comes in (raised cosine), from where the later line starts.
DIP_RAMP = 0.1
#: Seconds a beat keeps at least before the next one starts, however large the overlap.
MIN_WINDOW = 0.2


@dataclass(frozen=True)
class SpokenLine:
    """A beat as the timeline sees it: its narration's length ``seconds`` (``d``), where its
    speech ends (``speech_end``, seconds from its start, at most ``d``), its own ``overlap``
    and ``interrupt`` keys (how it joins the beat before it), its ``last_word`` (start, end;
    seconds from its start) when stored word times give it, ``pause``: the silence after it
    instead of the pad (its ``pause:``; ``None``: the pad), ``speech_start``: where its speech
    starts, when the pad counts from speech to speech (``None``: from its MP3's end), and ``start``:
    the scene's second it starts at (its ``start:``; ``None``: after the line before)."""

    seconds: float
    speech_end: float
    overlap: float | None = None
    interrupt: bool = False
    last_word: tuple[float, float] | None = None
    pause: float | None = None
    speech_start: float | None = None
    start: float | None = None

    @property
    def joins(self) -> bool:
        """Whether it starts before the beat before it has ended (``overlap`` or ``interrupt``)."""
        return self.overlap is not None or self.interrupt

    def lead_after(self, earlier: SpokenLine) -> float:
        """Seconds it starts before the ``earlier`` line's speech ends: its ``overlap``; for an
        interrupt without one, inside that line's last word (:data:`INTERRUPT_WORD_SHARE`), or
        :data:`INTERRUPT_LEAD` when the word's times are not stored; 0 when it does not join."""
        if self.overlap is not None:
            return self.overlap
        if not self.interrupt:
            return 0.0
        if earlier.last_word is None:
            return INTERRUPT_LEAD
        start, end = earlier.last_word
        return max(earlier.speech_end - (start + INTERRUPT_WORD_SHARE * (end - start)), 0.0)


def _rise(u: np.ndarray) -> np.ndarray:
    """Raised cosine: 0 at ``u <= 0`` rising to 1 at ``u >= 1``."""
    return 0.5 - 0.5 * np.cos(np.pi * np.clip(u, 0.0, 1.0))


@dataclass(frozen=True)
class VoiceShape:
    """The mix plan of one beat's voice, in seconds from its start: cut at ``cut`` (fading out
    over :data:`INTERRUPT_FADE`), or lowered by :data:`OVERLAP_DIP_DB` from ``dip_from`` on;
    neither: played as it is."""

    cut: float | None = None
    dip_from: float | None = None

    @property
    def plain(self) -> bool:
        """Whether the voice plays unchanged."""
        return self.cut is None and self.dip_from is None

    @property
    def length(self) -> float:
        """Seconds of the voice that are heard at all (``inf``: all of it)."""
        return math.inf if self.cut is None else self.cut + INTERRUPT_FADE

    def gain(self, seconds: np.ndarray) -> np.ndarray:
        """The linear gain at ``seconds`` from the beat's start."""
        out = np.ones(len(seconds))
        if self.dip_from is not None:
            out *= 10 ** (-OVERLAP_DIP_DB * _rise((seconds - self.dip_from) / DIP_RAMP) / 20)
        if self.cut is not None:
            out *= 1.0 - _rise((seconds - self.cut) / INTERRUPT_FADE)
        return out


def shape_voice(samples: np.ndarray, rate: int, shape: VoiceShape) -> np.ndarray:
    """``samples`` (``(n, channels)`` at ``rate``) as ``shape`` plays them: dipped, or cut with
    its fade (and the rest dropped). A plain shape returns them unchanged."""
    if shape.plain:
        return samples
    keep = len(samples) if shape.length == math.inf else min(len(samples), math.ceil(shape.length * rate))
    kept = samples[:keep]
    gain = shape.gain(np.arange(keep) / rate)
    return (kept * gain.reshape(-1, *([1] * (kept.ndim - 1)))).astype(samples.dtype)


@dataclass(frozen=True)
class BeatWindow:
    """How long a beat lasts on the scene's clock: ``body`` seconds for its own animations and
    actions (what ``narrate`` yields), ``window`` from its start to the next beat's start
    (``body`` + the pad, or ``body`` when the next beat joins it), ``heard`` seconds of its voice
    (``d``, its speech with ``pad_from: speech``, or up to the cut of an interruption; the end in the timings), its voice's
    :class:`VoiceShape` and ``next_lead``, the seconds the next beat starts before its speech
    ends (0 when the next beat does not join it)."""

    body: float
    rest: float
    heard: float
    shape: VoiceShape = VoiceShape()
    next_lead: float = 0.0

    @property
    def window(self) -> float:
        """Seconds from the beat's start to the next beat's start."""
        return self.body + self.rest

    @property
    def joined(self) -> bool:
        """Whether the next beat starts before this one has ended (overlap or interrupt)."""
        return not self.shape.plain


def beat_windows(lines: Sequence[SpokenLine], pad: float, fps: float | None = None, end: float | None = None) -> list[BeatWindow]:
    """Each beat's :class:`BeatWindow` from the scene's ``lines`` in order and
    ``narration.pad``. A beat the next one does not join: ``body = d``, ``rest = pad`` (its
    :attr:`SpokenLine.pause` when given), heard whole; with a :attr:`SpokenLine.speech_start`
    ``body`` ends with its speech and ``rest`` with the pad before the next one's speech, or for the
    last beat not before its MP3 ends. One it joins: the window ends :meth:`SpokenLine.lead_after` before its speech ends
    (at least :data:`MIN_WINDOW`; with ``fps``, in whole frames, where the next beat really
    starts), no pad; an interrupt cuts its voice there, an overlap dips it. A next one with a
    :attr:`SpokenLine.start` ends the window there (:func:`_window_until`), and ``end`` (the scene's
    second; ``None``: its rest decides) that of the last."""
    out: list[BeatWindow] = []
    clock = _on_a_frame(lines[0].start or 0.0, fps) if lines else 0.0   # where the line starts in its scene
    for k, line in enumerate(lines):
        if k:
            clock += _on_a_frame(out[-1].window, fps)
        follower = lines[k + 1] if k + 1 < len(lines) else None
        until = end if follower is None else follower.start
        if until is not None:
            window = _on_a_frame(until, fps) - clock
            if window < MIN_WINDOW - (1 / fps if fps else 1e-9):   # start_problems reports it
                window = max(round(MIN_WINDOW * fps), 1) / fps if fps else MIN_WINDOW
            out.append(_window_until(line, follower, window))
            continue
        if follower is None or not follower.joins:
            pause = pad if line.pause is None else line.pause
            if line.speech_start is None:
                out.append(BeatWindow(line.seconds, pause, line.seconds))
            else:
                rest = max(pause, line.seconds - line.speech_end) if follower is None else max(pause - (follower.speech_start or 0.0), 0.0)
                out.append(BeatWindow(line.speech_end, rest, line.speech_end))
            continue
        window = max(line.speech_end - follower.lead_after(line), MIN_WINDOW)
        if fps:
            window = max(round(window * fps), 1) / fps
        lead = line.speech_end - window
        if follower.interrupt:
            heard = min(window, line.seconds)
            out.append(BeatWindow(window, 0.0, heard, VoiceShape(cut=heard), lead))
        else:
            out.append(BeatWindow(window, 0.0, line.seconds, VoiceShape(dip_from=window), lead))
    return out


def _on_a_frame(seconds: float, fps: float | None) -> float:
    """``seconds`` as the scene's clock counts them: in whole frames at ``fps`` (``None``: exact)."""
    return round(seconds * fps) / fps if fps else seconds


def seconds_before_fade(duration: float, outro: float, fps: float | None = None) -> float:
    """Seconds a scene of ``duration`` lasts before its fade-out of ``outro`` seconds; with ``fps``, in the
    whole frames ``NarratedScene.timeline`` and ``hold`` play (at least one)."""
    if not fps:
        return max(duration - outro, 0.0)
    fade = math.ceil(outro * fps - 1e-9)
    return max(round(duration * fps) - fade, round(max(duration - outro, 1 / fps) * fps)) / fps


def _window_until(line: SpokenLine, follower: SpokenLine | None, window: float) -> BeatWindow:
    """The window of a ``line`` whose ``follower`` starts ``window`` seconds after it by its own ``start``:
    joined when the line still speaks then, else its own time and silence. Without a ``follower`` the
    scene's beats end there."""
    lead = line.speech_end - window
    if follower is None or lead <= 1e-6:
        body = min(line.seconds if line.speech_start is None else line.speech_end, window)
        return BeatWindow(body, window - body, body)
    if follower.interrupt:
        return BeatWindow(window, 0.0, window, VoiceShape(cut=window), lead)
    return BeatWindow(window, 0.0, line.seconds, VoiceShape(dip_from=window), lead)


@dataclass(frozen=True)
class SceneWindows:
    """When a scene's beats play: ``lead`` seconds from the scene's start to its first beat, then each
    beat's window."""

    lead: float
    windows: tuple[BeatWindow, ...]

    @property
    def seconds(self) -> float:
        """Seconds from the scene's start to the end of its last beat, its pad or ``pause:`` included."""
        return self.lead + sum(w.window for w in self.windows)


def scene_windows(project: Project, scene: SceneConfig, seconds: Callable[[BeatConfig], float], fps: float | None = None) -> SceneWindows:
    """The lead and the windows of ``scene``'s beats, ``seconds(beat)`` being a beat's ``d``; with
    ``fps``, starts and joins in whole frames, where the render puts them."""
    lines = beat_lines(project, scene.beats, seconds)
    lead = lines[0].start or 0.0 if lines else 0.0
    return SceneWindows(_on_a_frame(lead, fps), tuple(beat_windows(lines, project.config.narration.pad, fps, beats_end(scene, fps))))


def beats_end(scene: SceneConfig, fps: float | None = None) -> float | None:
    """The second at which ``scene``'s ``duration`` ends its last beat (its fade-out follows); ``None``
    without one, or without beats. The scene's type must be registered, else its fade-out counts as 0."""
    from vidgen.videoplan import scene_outro

    if scene.duration is None or not scene.beats:
        return None
    return seconds_before_fade(scene.duration, scene_outro(scene), fps)


def window_of(project: Project, scene: SceneConfig, k: int, seconds: Callable[[BeatConfig], float]) -> BeatWindow:
    """The window of beat ``k`` alone (not in whole frames), reading only the recordings it depends on."""
    first = _first_needed(scene, k)
    lines = beat_lines(project, scene.beats[first : k + 2], seconds)
    return beat_windows(lines, project.config.narration.pad, end=_end_of(scene, k))[k - first]


def estimated_window(scene: SceneConfig, k: int, narration: NarrationConfig) -> BeatWindow:
    """:func:`window_of` with every length estimated from the text."""
    first = _first_needed(scene, k)
    return beat_windows(_estimated_lines(scene.beats[first : k + 2], narration), narration.pad, end=_end_of(scene, k))[k - first]


def estimated_seconds(scene: SceneConfig, narration: NarrationConfig) -> float:
    """A narrated scene's rough length without its fade-out, from word counts and pauses (overlaps
    count only where a ``start:`` makes them). Its ``duration``, if any, is not read."""
    lines = _estimated_lines(scene.beats, narration)
    if any(line.start is not None for line in lines):
        return (lines[0].start or 0.0) + sum(w.window for w in beat_windows(lines, narration.pad))
    return sum(line.seconds + (narration.pad if line.pause is None else line.pause) for line in lines)


def _estimated_lines(beats: Sequence[BeatConfig], narration: NarrationConfig) -> list[SpokenLine]:
    lengths = [b.estimated_duration(narration.words_per_second) for b in beats]
    return [SpokenLine(d, d, b.overlap, b.interrupt, pause=b.pause, start=b.start) for b, d in zip(beats, lengths)]


def _end_of(scene: SceneConfig, k: int) -> float | None:
    """:func:`beats_end` when beat ``k`` is the last, else ``None``."""
    return beats_end(scene) if k + 1 == len(scene.beats) else None


def _first_needed(scene: SceneConfig, k: int) -> int:
    """The first beat whose line decides how long beat ``k`` lasts: itself, or, when a ``start:`` or the
    scene's ``duration`` ends it, the last beat up to it whose own start is known."""
    beats = scene.beats
    if (scene.duration if k + 1 >= len(beats) else beats[k + 1].start) is None:
        return k
    return max((j for j in range(k + 1) if beats[j].start is not None), default=0)


def beat_speech(audio_dir: Path | None, beat_id: str, seconds: float) -> tuple[float, float]:
    """Where a beat's speech starts and ends (seconds from its start): the speech of its MP3 in ``audio_dir``
    without the silence around it, else (no MP3, or one that cannot be read) 0 and ``seconds``."""
    from vidgen.errors import VidgenError
    from vidgen.speech import speech_bounds

    mp3 = audio_dir / f"{beat_id}.mp3" if audio_dir is not None else None
    if mp3 is None or not mp3.is_file():
        return 0.0, seconds
    try:
        start, end = speech_bounds(mp3)
    except VidgenError:
        return 0.0, seconds
    return start, min(end, seconds)


def beat_speech_end(audio_dir: Path | None, beat_id: str, seconds: float) -> float:
    """Where a beat's speech ends (:func:`beat_speech`)."""
    return beat_speech(audio_dir, beat_id, seconds)[1]


def line_seconds(project: Project, beat_id: str, seconds: float) -> float:
    """What a fraction of a line of ``seconds`` counts over: all of them, or with ``narration.pad_from: speech`` up to
    the end of its speech, unless the next beat joins it (such lines are timed the same with both settings)."""
    if project.config.narration.pad_from == "file" or _is_joined(project, beat_id):
        return seconds
    return beat_speech_end(project.narration_mp3(beat_id).parent, beat_id, seconds)


def _is_joined(project: Project, beat_id: str) -> bool:
    """Whether the beat after ``beat_id`` starts before its speech ends."""
    for scene in project.config.scenes:
        for k, beat in enumerate(scene.beats[:-1]):
            if beat.id == beat_id:
                return is_next_joining(project, scene, k)
    return False


def is_next_joining(project: Project, scene: SceneConfig, k: int) -> bool:
    """Whether the beat after beat ``k`` of ``scene`` (not its last) starts before the speech of beat ``k`` ends."""
    from vidgen.videoplan import beat_seconds

    if scene.beats[k + 1].start is None:
        return has_joins([scene.beats[k + 1]])
    return window_of(project, scene, k, lambda b: beat_seconds(project, b.id, b.text)).joined


def has_joins(beats: Sequence[BeatConfig]) -> bool:
    """Whether a beat of ``beats`` may start before the one before it has ended (``overlap``,
    ``interrupt`` or a ``start``, which the recordings decide)."""
    return any(b.overlap is not None or b.interrupt or b.start is not None for b in beats)


def beat_lines(project: Project, beats: Sequence[BeatConfig], seconds: Callable[[BeatConfig], float]) -> list[SpokenLine]:
    """The :class:`SpokenLine` of each of a scene's ``beats``, ``seconds(beat)`` being its ``d``;
    the speech is read from the MP3 only for a beat the next one joins, or for every beat with
    ``narration.pad_from: speech``; its last word only for one the next beat interrupts without an ``overlap``."""
    from_speech = project.config.narration.pad_from == "speech"
    lines = []
    for k, beat in enumerate(beats):
        d = seconds(beat)
        follower = beats[k + 1] if k + 1 < len(beats) else None
        may_join = follower is not None and has_joins([follower])
        start, end = beat_speech(project.narration_mp3(beat.id).parent, beat.id, d) if may_join or from_speech else (0.0, d)
        cut_inside = follower is not None and follower.interrupt and follower.overlap is None and follower.start is None
        last_word = beat_last_word(project, beat) if cut_inside else None
        lines.append(SpokenLine(d, end, beat.overlap, beat.interrupt, last_word, beat.pause, start if from_speech else None, beat.start))
    return lines


def beat_last_word(project: Project, beat: BeatConfig) -> tuple[float, float] | None:
    """``(start, end)`` of the last word the TTS said for ``beat`` (seconds from its start), from
    the word timings stored with its MP3; ``None`` without them."""
    from vidgen.speech import stored_word_times

    words = stored_word_times(project.narration_mp3(beat.id).parent, beat.id, project.spoken(beat).spoken)
    return (words[-1].start, words[-1].end) if words else None


def talked_over(words: Sequence[WordTime], start: float, end: float) -> list[WordTime]:
    """The ``words`` (times on any clock) spoken entirely between ``start`` (where another voice
    starts speaking over them) and ``end`` (where their own line stops): hidden by an overlap."""
    return [w for w in words if w.start >= start - 1e-6 and w.end <= end + 1e-6]


def overlap_warnings(config: VideoConfig) -> list[str]:
    """``vidgen validate`` warnings: a beat that overlaps or interrupts a line of its own voice
    (one voice cannot speak two lines at once)."""
    from vidgen.voices import beat_voice_names

    voices = beat_voice_names(config)
    out = []
    for scene in config.scenes:
        for k in range(1, len(scene.beats)):
            beat, before = scene.beats[k], scene.beats[k - 1]
            if beat.start is None and has_joins([beat]) and voices.get(beat.id) == voices.get(before.id):
                key = "interrupt" if beat.interrupt else "overlap"
                voice = voices.get(beat.id) or "default"
                out.append(
                    f"scene '{scene.id}' beat '{beat.id}': {key} on a line of the same voice '{voice}' as the beat before "
                    "(both lines would sound at once in one voice); give one of them another voice"
                )
    return out


def start_problems(project: Project) -> tuple[list[Problem], list[str]]:
    """What is wrong with the beats' ``start:``, as errors and as warnings (``vidgen validate``): a beat
    that would start before, or less than :data:`MIN_WINDOW` after, the beat before it (an error once the
    lines it follows are recorded), one that starts while its own voice still says a line before, and a line
    that goes on under later ones past the end of its scene's beats, or past its scene's ``duration`` (an
    error once the scene is recorded)."""
    from vidgen.errors import VidgenError
    from vidgen.videoplan import scene_types

    if all(scene.duration is None for scene in project.config.scenes if scene.beats):
        return _start_problems(project)
    try:
        with scene_types(project):   # a duration counts the fade-out
            return _start_problems(project)
    except VidgenError:   # an extension or a recording that cannot be read: reported by their own checks
        return [], []


def _start_problems(project: Project) -> tuple[list[Problem], list[str]]:
    from vidgen.errors import Problem
    from vidgen.videoplan import beat_seconds
    from vidgen.voices import beat_voice_names

    config = project.config
    problems: list[Problem] = []
    warnings: list[str] = []
    if config.audio_only and config.pacing.timing == "speech":   # its lines follow each other
        return problems, warnings
    voices = beat_voice_names(config)
    for i, scene in enumerate(config.scenes):
        if not scene.beats or (scene.duration is None and all(beat.start is None for beat in scene.beats[1:])):
            continue
        timed = scene_windows(project, scene, lambda b: beat_seconds(project, b.id, b.text))
        warnings += _long_lines(project, scene, timed, voices)
        late = _line_after_duration(project, scene, timed)
        if late is not None and _is_recorded(project, scene):
            problems.append(Problem(f"scenes[{i}].duration", late))
        elif late is not None:
            warnings.append(f"scene '{scene.id}': {late} (estimated: no audio yet)")
        at = timed.lead
        for k, (beat, window) in enumerate(zip(scene.beats[1:], timed.windows)):
            before, before_at, at = scene.beats[k], at, at + window.window
            if beat.start is None:
                continue
            is_too_early = at > beat.start + 1e-6
            timing_it = scene.beats[_first_needed(scene, k) : k + (not is_too_early)]
            is_guess = any(not project.narration_mp3(b.id).is_file() for b in timing_it)
            guess = " (estimated: no audio yet)" if is_guess else ""
            if is_too_early:
                message = (f"start: {beat.start:g} is too early: beat '{before.id}' starts at {before_at:.2f} s{guess}, and a beat lasts at least "
                           f"{MIN_WINDOW:g} s; give '{beat.id}' a later start: or shorten the lines before it")
                if is_guess:
                    warnings.append(f"scene '{scene.id}' beat '{beat.id}': {message}")
                else:
                    problems.append(Problem(f"scenes[{i}].beats[{k + 1}].start", message))
            elif window.joined and voices.get(beat.id) == voices.get(before.id):
                fix = f"so '{before.id}' is cut there" if beat.interrupt else "so one voice says both at once"
                warnings.append(f"scene '{scene.id}': {beat.id} starts {window.next_lead:.2f} s before {before.id} ends{guess}, {fix}; "
                                f"shorten '{before.id}' or give '{beat.id}' a later start:")
    return problems, warnings


def _is_recorded(project: Project, scene: SceneConfig) -> bool:
    return all(project.narration_mp3(beat.id).is_file() for beat in scene.beats)


def _line_after_duration(project: Project, scene: SceneConfig, timed: SceneWindows) -> str | None:
    """By how much the last line heard of ``scene`` ends after its ``duration`` (its fade-out, when it has
    one) lets it, over half a frame; ``None`` when it fits or there is no ``duration``."""
    from vidgen.videoplan import beat_seconds

    end = beats_end(scene)
    if end is None:
        return None
    at, last_end, last_id = timed.lead, 0.0, ""
    for beat, window in zip(scene.beats, timed.windows):
        if window.shape.cut is None:
            speech_end = at + beat_speech_end(project.narration_mp3(beat.id).parent, beat.id, beat_seconds(project, beat.id, beat.text))
            last_end, last_id = max((last_end, last_id), (speech_end, beat.id))
        at += window.window
    late = last_end - end
    if late <= 0.5 / project.config.format.fps:
        return None
    fade = scene.duration - end if scene.duration is not None else 0.0
    limit = f"duration: {scene.duration:g}" if fade < 1e-9 else f"the fade-out starts ({fade:g} s before the end of duration: {scene.duration:g})"
    return f"its last line ('{last_id}') ends {late:.2f} s after {limit}; shorten it, start it earlier or give the scene a longer duration"


def _long_lines(project: Project, scene: SceneConfig, timed: SceneWindows, voices: Mapping[str, str | None]) -> list[str]:
    """Warnings for the lines of ``scene`` that go on under the next beat and still speak when a later one of
    the same voice starts, or when the scene's beats are over."""
    out = []
    starts = [timed.lead]
    for window in timed.windows:
        starts.append(starts[-1] + window.window)
    for k, (beat, window) in enumerate(zip(scene.beats, timed.windows)):
        if not window.joined or window.shape.cut is not None:
            continue
        speech_end = starts[k + 1] + window.next_lead
        guess = "" if _is_recorded(project, scene) else " (estimated: no audio yet)"
        for later, at in zip(scene.beats[k + 2 :], starts[k + 2 :]):
            if at < speech_end - 1e-6 and voices.get(later.id) == voices.get(beat.id):
                out.append(f"scene '{scene.id}': {later.id} starts {speech_end - at:.2f} s before {beat.id} ends{guess}, so one voice says both at once; "
                           f"shorten '{beat.id}' or give '{later.id}' a later start:")
                break
        if scene.duration is None and starts[-1] < speech_end - 1e-6:
            out.append(f"scene '{scene.id}': {beat.id} still speaks {speech_end - starts[-1]:.2f} s after the scene's last beat is over{guess}, and is cut off where "
                       f"the scene ends; shorten '{beat.id}' or give '{scene.beats[-1].id}' a longer pause:")
    return out
