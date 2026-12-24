"""The join between two clips where the second continues the first: two takes
of a video model, the second generated from the last frame of the first, shown by consecutive
``video_clip`` scenes with a plain cut.

A video model draws the picture it starts from a little darker or with another tint, so the cut
flickers. :class:`ClipJoin` is the one place that knows the previous clip's last shown frame
(:meth:`ClipJoin.reference`) and this clip's first (:meth:`ClipJoin.opening`); from them it makes
the *treatment* of this clip's opening frames (a :class:`vidgen.clips.FrameTreatment`), which
``ClipMobject`` applies to each decoded frame. :class:`GainMatch` is a gain per colour channel
that makes the first frame's mean colour the reference's, eased back to 1. :class:`JoinTreatment`
adds the dissolve asked for with ``match_previous: {dissolve: N}``: the first N frames are
blended with the reference, held still. :class:`FollowMatch` (``match_previous: {follow: true}``)
is a gain per frame instead: over ``seconds`` the clip's mean colour goes smoothly from the
reference's to the clip's own at ``seconds``, whatever its own frames do in between (a clip that
darkens by itself just after the cut, as a 9-frame LTX continuation does, then changes gradually).

:func:`join_continuations` (``continues: true``, applied when a project loads) sets the trims of
a join where the second clip is a take made with ``continue_frames: N``: its first N frames repeat
the previous take's last N, so the previous clip ends where they begin and this one starts at its
frame 1.

Nothing here reads a rendered scene: the previous clip's last shown frame is decoded from its
file at the time the planned timeline gives, so scenes still render in any order.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import Field, StrictInt, ValidationError, model_validator

from vidgen.clips import ClipInfo, ClipReader, ClipTiming, FrameTreatment, clip_timing, cover_crop, probe_clip
from vidgen.errors import Problem, VidgenError
from vidgen.redact import RedactedArea, redacted_areas
from vidgen.scene import SceneParams
from vidgen.transitions import effective
from vidgen.videoplan import VideoPlan

#: The scene type whose clips can be joined.
CLIP_SCENE = "video_clip"

#: Smallest and largest gain of a colour channel between the two frames as decoded that is still
#: a continuation; outside it nothing is corrected.
GAIN_RANGE = (0.8, 1.25)
#: Limits of the gain applied to a channel. Only a chain of held corrections reaches them (each
#: adds its own to the one before); the cut then keeps the step that is left.
APPLIED_RANGE = (0.67, 1.5)
#: Largest :func:`picture_difference` of the two frames (after the gain) that is still a
#: continuation; not asked of a join declared with ``continues: true`` (a fast camera move alone
#: makes two consecutive frames differ by more).
MAX_DIFFERENCE = 0.04
#: A channel whose mean is below this (of 255) in either frame is too dark to measure a gain.
MIN_LEVEL = 4.0
#: Size (width, height) in pixels the two frames are measured at.
MEASURE_PIXELS = (64, 64)
#: Most frames a dissolve at the cut may take (``match_previous: {dissolve: N}``).
MAX_DISSOLVE = 12
#: Largest relative difference between the shapes (width / height) of the two pictures shown
#: that a dissolve accepts: it blends them pixel on pixel.
SHAPE_TOLERANCE = 0.01

Gains = tuple[float, float, float]
Size = tuple[int, int]


class MatchPrevious(SceneParams):
    """How ``match_previous`` treats the clip: ``{seconds, hold, dissolve, level}``."""

    seconds: float = Field(default=1.0, gt=0.0, le=30.0)
    """Seconds after the cut over which the correction eases away (the clip shows its own pixels from then on)."""
    hold: bool = False
    """Keep the full correction for the whole clip (the next clip then matches this clip's corrected last frame)."""
    dissolve: StrictInt = Field(default=0, ge=0, le=MAX_DISSOLVE)
    """Frames of the render being made (preview or final) that are blended with the previous clip's last shown frame, held still (0: none)."""
    level: bool = True
    """false: no correction of brightness and colour, only the dissolve."""
    follow: bool = False
    """true: over seconds, a gain per frame takes the clip's mean colour smoothly from the previous clip's last frame to the clip's own at seconds, so a change of the clip's own brightness in that time (a continuing LTX clip darkening after its first frames) is spread over it."""

    @model_validator(mode="after")
    def _level_checks(self) -> MatchPrevious:
        if self.follow and (self.hold or not self.level):
            raise ValueError("follow: eases to the clip's own colour at seconds; it goes with neither hold: true nor level: false")
        if not self.level:
            if self.dissolve == 0:
                raise ValueError("level: false leaves nothing to do without a dissolve (give dissolve: 1 or more, or leave match_previous out)")
            given = sorted(self.model_fields_set & {"seconds", "hold"})
            if given:
                raise ValueError(f"{given[0]}: sets the correction of brightness and colour, which level: false switches off")
        return self


@dataclass(frozen=True)
class ShownClip:
    """A clip as its ``video_clip`` scene shows it: the file, the part that plays and how, the
    ``crop`` of the picture shown (``(x, y, w, h)`` fractions), ``last_played``, the seconds
    the clip has played at the scene's last frame, and the areas its scene hides (``redact``).

    ``measured=True`` gives the pictures without them: only for a mean colour, never to be shown."""

    path: Path
    timing: ClipTiming
    crop: tuple[float, float, float, float]
    last_played: float
    redact: tuple[RedactedArea, ...] = ()

    def frames(self, played: list[float], size: Size, measured: bool = False) -> list[np.ndarray]:
        """The pictures shown at each of ``played`` (increasing seconds after the clip started), as
        :meth:`frame` gives them, decoded in one pass."""
        reader = ClipReader(self.path, size, self.crop, redact=() if measured else self.redact)
        try:
            return [reader.frame(self.timing.source_time(t)).copy() for t in played]
        finally:
            reader.close()

    def frame(self, played: float, size: Size, measured: bool = False) -> np.ndarray:
        """The picture shown ``played`` seconds after the clip started, as RGBA of ``size``
        pixels (the crop stretched to it)."""
        return self.frames([played], size, measured)[0]


@dataclass(frozen=True)
class FollowMatch:
    """``match_previous: {follow: true}`` as a :class:`vidgen.clips.FrameTreatment`: frame ``k``
    after the cut (of a render at ``fps``) gets ``gains[k]``; none from the last on."""

    gains: tuple[Gains, ...]
    fps: float

    def state(self, played: float) -> Gains | None:
        k = round(played * self.fps)
        if k >= len(self.gains):
            return None
        r, g, b = (round(gain, 4) for gain in self.gains[max(k, 0)])
        return None if r == g == b == 1.0 else (r, g, b)

    def apply(self, frame: np.ndarray, state: Gains) -> np.ndarray:
        return apply_gains(frame, state)


def follow_gains(reference: np.ndarray, openings: list[np.ndarray]) -> tuple[Gains, ...]:
    """The gains of :class:`FollowMatch` for the frames ``openings`` (this clip's frames from the
    cut to ``seconds``, RGB(A) uint8) against the previous clip's last shown frame ``reference``:
    the wanted mean colour eases (:func:`correction_left`) from the reference's to the last
    opening's; each gain is kept within :data:`APPLIED_RANGE`."""
    wanted_start = reference[..., :3].reshape(-1, 3).mean(axis=0)
    own = [frame[..., :3].reshape(-1, 3).mean(axis=0) for frame in openings]
    low, high = APPLIED_RANGE
    out: list[Gains] = []
    for k, found in enumerate(own):
        left = correction_left(k, max(len(own) - 1, 1))
        wanted = wanted_start * left + own[-1] * (1.0 - left)
        r, g, b = (float(min(max(w / max(f, MIN_LEVEL), low), high)) for w, f in zip(wanted, found))
        out.append((r, g, b))
    return tuple(out)


def channel_gains(reference: np.ndarray, opening: np.ndarray) -> Gains | None:
    """The gain per colour channel (R, G, B) that gives ``opening`` the mean colour of
    ``reference`` (both RGB or RGBA, uint8); ``None`` when a channel is too dark to measure
    (:data:`MIN_LEVEL`)."""
    wanted = reference[..., :3].reshape(-1, 3).mean(axis=0)
    found = opening[..., :3].reshape(-1, 3).mean(axis=0)
    if min(wanted.min(), found.min()) < MIN_LEVEL:
        return None
    r, g, b = (float(v) for v in wanted / found)
    return (r, g, b)


def apply_gains(frame: np.ndarray, gains: Gains) -> np.ndarray:
    """``frame`` (RGB or RGBA, uint8) with each colour channel multiplied by its gain (rounded,
    cut off at 255), as a new array; alpha is kept."""
    out = frame.copy()
    levels = np.arange(256, dtype=np.float64)
    for channel, gain in enumerate(gains):
        table = np.clip(np.rint(levels * gain), 0, 255).astype(np.uint8)
        out[..., channel] = table[frame[..., channel]]
    return out


def picture_difference(reference: np.ndarray, opening: np.ndarray) -> float:
    """How much two pictures of the same size differ: the mean absolute difference of their grey
    levels as a fraction of full scale (0: the same picture, 1: black against white)."""
    grey = [picture[..., :3].astype(np.float64).mean(axis=-1) for picture in (reference, opening)]
    return float(np.abs(grey[0] - grey[1]).mean() / 255.0)


def correction_left(played: float, seconds: float) -> float:
    """The share of the correction still applied ``played`` seconds after the cut: 1 at the cut,
    0 from ``seconds`` on, a smooth step between (no jump in brightness or in its rate)."""
    u = min(max(played / seconds, 0.0), 1.0)
    return 1.0 - u * u * (3.0 - 2.0 * u)


@dataclass(frozen=True)
class GainMatch:
    """The colour match as a :class:`vidgen.clips.FrameTreatment`: ``gains`` at the cut, eased
    to 1 over ``seconds``, or kept for the whole clip with ``hold``."""

    gains: Gains
    seconds: float = 1.0
    hold: bool = False

    def state(self, played: float) -> Gains | None:
        """The gains ``played`` seconds after the cut (4 decimals; ``None`` once they are 1)."""
        left = 1.0 if self.hold else correction_left(played, self.seconds)
        r, g, b = (round(1.0 + (gain - 1.0) * left, 4) for gain in self.gains)
        return None if r == g == b == 1.0 else (r, g, b)

    def apply(self, frame: np.ndarray, state: Gains) -> np.ndarray:
        return apply_gains(frame, state)


def dissolve_weight(frame: int, frames: int) -> float:
    """The weight of the previous clip's last frame in frame ``frame`` (0 = the first after the
    cut) of a dissolve of ``frames`` frames: equal steps of ``1 / (frames + 1)`` from that frame
    (weight 1, the frame before the cut) down to 0 at frame ``frames``. Three frames: 0.75, 0.5,
    0.25, so the first frame after the cut is already a quarter this clip's."""
    return max(frames - max(frame, 0), 0) / (frames + 1)


def blend(frame: np.ndarray, reference: np.ndarray, weight: float) -> np.ndarray:
    """``frame`` with its colour channels mixed with ``reference``'s (same size, RGB or RGBA,
    uint8): ``weight`` of the reference, the rest of the frame, rounded; a new array, the
    frame's alpha kept."""
    out = frame.copy()
    mixed = frame[..., :3].astype(np.float32) * (1.0 - weight) + reference[..., :3].astype(np.float32) * weight
    out[..., :3] = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    return out


#: What a :class:`JoinTreatment` does to one frame: the gains (``None``: none) and the weight of
#: the previous clip's last frame.
JoinState = tuple[Gains | None, float]


class JoinTreatment:
    """The gain and the dissolve of one join as a :class:`vidgen.clips.FrameTreatment`: each of
    the first ``dissolve`` frames (of a render at ``fps`` frames per second) gets its gain
    (``gain``; ``None``: none) and is then blended with ``reference(size)``, the previous clip's
    last shown frame at the frame's size (width, height), by :func:`dissolve_weight`. Later
    frames get the gain alone."""

    def __init__(self, gain: GainMatch | FollowMatch | None, dissolve: int, fps: float, reference: Callable[[Size], np.ndarray]) -> None:
        self.gain = gain
        self.dissolve = dissolve
        self.fps = fps
        self._reference = reference
        self._held: tuple[Size, np.ndarray] | None = None

    def state(self, played: float) -> JoinState | None:
        """The gains and the reference's weight ``played`` seconds after the cut (``None`` once
        both do nothing)."""
        gains = self.gain.state(played) if self.gain is not None else None
        weight = round(dissolve_weight(round(played * self.fps), self.dissolve), 4)
        return None if gains is None and weight == 0.0 else (gains, weight)

    def apply(self, frame: np.ndarray, state: JoinState) -> np.ndarray:
        gains, weight = state
        if gains is not None:
            frame = apply_gains(frame, gains)
        if weight == 0.0:
            return frame
        size = (frame.shape[1], frame.shape[0])
        if self._held is None or self._held[0] != size:
            self._held = (size, self._reference(size))
        return blend(frame, self._held[1], weight)


def measure_match(
    reference: np.ndarray, opening: np.ndarray, settings: MatchPrevious, shown_reference: np.ndarray | None = None,
    declared: bool = False,
) -> tuple[GainMatch | None, str]:
    """The :class:`GainMatch` that makes ``opening`` (this clip's first frame) match the previous
    clip's last frame, and a line saying what was measured. ``reference`` is that frame as
    decoded: no match, and the reason, when the two are not a continuation (a gain outside
    :data:`GAIN_RANGE`, pictures differing by more than :data:`MAX_DIFFERENCE` after the gain, a
    frame too dark to measure). ``shown_reference`` is that frame as the film shows it when the
    previous scene corrects its own clip there (default: as decoded); the gains applied lead to
    it, kept within :data:`APPLIED_RANGE`. ``declared``: the join is declared a continuation
    (``continues: true``), so the picture difference is reported but does not refuse it."""
    gains = channel_gains(reference, opening)
    if gains is None:
        return None, "a frame at the cut is too dark to measure its colour"
    text = "gains R {:.3f} G {:.3f} B {:.3f}".format(*gains)
    low, high = GAIN_RANGE
    if min(gains) < low or max(gains) > high:
        return None, f"{text}: outside {low}-{high}, so this clip does not continue the one before"
    difference = picture_difference(reference, apply_gains(opening, gains))
    text += f", pictures differ by {difference:.3f}"
    if difference > MAX_DIFFERENCE and not declared:
        return None, f"{text}: more than {MAX_DIFFERENCE}, so this clip does not continue the one before"
    if shown_reference is not None:
        gains = channel_gains(shown_reference, opening) or gains
        low, high = APPLIED_RANGE
        wanted = gains
        r, g, b = (min(max(gain, low), high) for gain in wanted)
        gains = (r, g, b)
        text += "; with the correction held before it R {:.3f} G {:.3f} B {:.3f}".format(*gains)
        if gains != wanted:
            text += f" (limited to {low}-{high}: a step stays at this cut)"
    return GainMatch(gains, settings.seconds, settings.hold), text


class ClipJoin:
    """Where the clip ``current`` continues the clip ``previous`` at a cut. ``previous_treatment``
    is what the previous scene does to its own clip (``None``: nothing), so that
    :meth:`reference` is the frame the film shows before the cut. ``declared``: the join is
    declared with ``continues: true`` (:func:`measure_match`)."""

    def __init__(
        self, previous: ShownClip, current: ShownClip, previous_treatment: FrameTreatment | None = None, declared: bool = False
    ) -> None:
        self.previous = previous
        self.current = current
        self.previous_treatment = previous_treatment
        self.declared = declared

    def reference(self, size: Size, treated: bool = True, measured: bool = False) -> np.ndarray:
        """The previous clip's last shown frame (RGBA, ``size`` pixels) as the film shows it:
        treated as its scene treats it (``treated=False``: as decoded), without its redacted
        areas when it is only ``measured``."""
        frame = self.previous.frame(self.previous.last_played, size, measured)
        treatment = self.previous_treatment if treated else None
        state = treatment.state(self.previous.last_played) if treatment is not None else None
        return frame if treatment is None or state is None else treatment.apply(frame, state)

    def opening(self, size: Size, measured: bool = False) -> np.ndarray:
        """This clip's first shown frame (RGBA, ``size`` pixels), untreated."""
        return self.current.frame(0.0, size, measured)

    def gain_match(self, settings: MatchPrevious) -> tuple[GainMatch | None, str]:
        """:func:`measure_match` of the two frames at the cut (a black area hidden in one of them
        only would count as a darker picture)."""
        decoded = self.reference(MEASURE_PIXELS, treated=False, measured=True)
        shown = self.reference(MEASURE_PIXELS, measured=True) if self.previous_treatment is not None else None
        return measure_match(decoded, self.opening(MEASURE_PIXELS, measured=True), settings, shown, self.declared)

    def shape_problem(self) -> str | None:
        """Why the two pictures cannot be blended pixel on pixel (``None``: they can): the parts
        of the two clips shown do not have the same shape."""
        before, after = (_shown_aspect(clip) for clip in (self.previous, self.current))
        if abs(before / after - 1.0) <= SHAPE_TOLERANCE:
            return None
        return f"the previous clip shows a picture {before:.3f} times as wide as high and this one {after:.3f}, so a dissolve cannot lay one on the other (use the same fit on both scenes)"

    def treatment(self, settings: MatchPrevious, fps: float) -> tuple[FrameTreatment | None, str]:
        """What ``settings`` does to this clip's frames in a render at ``fps`` frames per second,
        and a line saying what was measured; ``None`` and the reason when the clip does not
        continue the one before (:func:`measure_match`, also for a dissolve alone)."""
        problem = self.shape_problem() if settings.dissolve else None
        if problem is not None:
            return None, problem
        measured, text = self.gain_match(settings)
        gain: GainMatch | FollowMatch | None = measured
        if measured is not None and settings.follow:
            count = max(2, round(settings.seconds * fps) + 1)
            gains = follow_gains(self.reference(MEASURE_PIXELS, measured=True), self.current.frames([k / fps for k in range(count)], MEASURE_PIXELS, measured=True))
            levels = [float(np.mean(g)) for g in gains]
            text += f"; following the clip's own colour over {settings.seconds:g} s (mean gain {min(levels):.3f}-{max(levels):.3f})"
            gain = FollowMatch(gains, fps)
        if gain is None or not settings.dissolve:
            return gain, text
        weights = ", ".join(f"{dissolve_weight(k, settings.dissolve):.2f}" for k in range(settings.dissolve))
        text += f"; dissolve over {settings.dissolve} frames (the previous frame's weights {weights})"
        if not settings.level:
            text += ", brightness and colour left as they are"
        return JoinTreatment(gain if settings.level else None, settings.dissolve, fps, self.reference), text


def _shown_aspect(clip: ShownClip) -> float:
    """Width / height of the part of ``clip`` its scene shows."""
    return probe_clip(clip.path).aspect * clip.crop[2] / clip.crop[3]


# ----- the two scenes of a join --------------------------------------------------------------------


def clip_params(spec: Any) -> Any:
    """The validated params of the ``video_clip`` scene ``spec``; ``None`` for another scene
    type or params that do not validate (reported by the params check)."""
    from vidgen import registry

    entry = registry.find(CLIP_SCENE) if spec.type == CLIP_SCENE else None
    if entry is None:
        return None
    try:
        return entry.cls.validate_params(spec.params)
    except ValidationError:
        return None


def match_previous_problem(config: Any, index: int) -> str | None:
    """Why scene ``index``, which asks for ``match_previous``, cannot match the scene before
    (``None``: it can)."""
    if index == 0:
        return "the first scene has no scene before it to match"
    before = config.scenes[index - 1]
    if before.type != CLIP_SCENE:
        return f"the scene before ('{before.id}') is a {before.type}, not a video_clip"
    transition = effective(config, index)
    if transition.type != "cut":
        return f"needs a cut from the scene before; the transition here is {transition.type}"
    for spec in (before, config.scenes[index]):
        params = clip_params(spec)
        if params is not None and params.paced:
            return f"scene '{spec.id}' has steps with at:, which cut its clip into parts"
        if params is not None and (params.fade or params.region != "bleed"):
            return f"scene '{spec.id}' needs fade: false and region: bleed (the two clips must meet at a plain cut, each filling the frame)"
    return None


def match_previous_problems(config: Any) -> list[Problem]:
    """``match_previous`` on scenes that cannot match the scene before (the first scene, after a
    scene that is not a ``video_clip``, with a transition, a fade or a region)."""
    problems: list[Problem] = []
    for index, spec in enumerate(config.scenes):
        params = clip_params(spec)
        if params is None or not params.match_previous:
            continue
        problem = match_previous_problem(config, index)
        if problem is not None:
            problems.append(Problem(f"scenes[{index}].params.match_previous", problem))
    return problems


def _match_settings(params: Any) -> MatchPrevious | None:
    """``params.match_previous`` as settings (``true``: the defaults; ``None``: off)."""
    value = getattr(params, "match_previous", False)
    if isinstance(value, MatchPrevious):
        return value
    return MatchPrevious() if value else None


def clip_redaction(params: Any, info: ClipInfo, timing: ClipTiming) -> tuple[RedactedArea, ...]:
    """The areas a ``video_clip`` scene with ``params`` hides (:func:`vidgen.redact.redacted_areas`)."""
    return redacted_areas(params.redact, params.units, (info.width, info.height), (timing.start, timing.end), "clip")


def shown_clip(project: Any, plan: VideoPlan, index: int, frame_aspect: float) -> ShownClip:
    """The clip of the ``video_clip`` scene ``index`` (``region: bleed``, ``fade: false``) as the
    scene shows it in a frame of ``frame_aspect`` (width / height), timed by the planned
    timeline ``plan``."""
    spec = project.config.scenes[index]
    params = clip_params(spec)
    path = project.asset(params.path)
    info = probe_clip(path)
    seconds = plan.scene_duration(index)
    crop = cover_crop(info.aspect, frame_aspect) if params.fit == "cover" else (0.0, 0.0, 1.0, 1.0)
    timing = clip_timing(params, info, seconds)
    try:
        redact = clip_redaction(params, info, timing)
    except VidgenError as exc:
        raise VidgenError(f"scene '{spec.id}': {exc}") from None
    return ShownClip(path, timing, crop, max(seconds - 1.0 / plan.fps, 0.0), redact)


def opening_treatment(project: Any, plan: VideoPlan, index: int, frame_aspect: float) -> tuple[FrameTreatment | None, str]:
    """What scene ``index`` does to its clip's opening frames to continue the clip of the scene
    before (``match_previous``), and a line saying what was measured or why nothing is done.
    The scene before is asked the same first when its own treatment still shows at its last
    frame (``hold``, or a scene shorter than the easing or the dissolve), so held corrections do
    not drift. A dissolve counts frames at ``plan.fps``."""
    params = clip_params(project.config.scenes[index])
    settings = _match_settings(params)
    if settings is None or match_previous_problem(project.config, index) is not None:
        return None, "match_previous is off or cannot apply here"
    previous = shown_clip(project, plan, index - 1, frame_aspect)
    before = _match_settings(clip_params(project.config.scenes[index - 1]))
    previous_treatment = None
    if before is not None and _shows_at(before, previous.last_played, plan.fps):
        previous_treatment, _ = opening_treatment(project, plan, index - 1, frame_aspect)
    declared = bool(getattr(params, "continues", False))
    join = ClipJoin(previous, shown_clip(project, plan, index, frame_aspect), previous_treatment, declared)
    return join.treatment(settings, plan.fps)


# ----- the trims of a continuation (``continues: true``) -------------------------------------------

#: The ``match_previous`` that ``continues: true`` sets when the clip has none.
CONTINUES_MATCH = {"follow": True, "seconds": 2.0}
#: Largest difference in seconds between a written trim end or duration and the join's own that
#: still counts as the same (well under a frame).
JOIN_TOLERANCE = 0.001


def _continued_take(record: Path) -> tuple[str, int, int] | str:
    """``(shot, take, frames)`` of the take the take with the record ``record`` continues, or why
    it cannot be read."""
    if not record.is_file():
        return f"the take's record {record.name} is not next to the clip (continues: reads there how many frames the take continues)"
    try:
        info = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"cannot read the take's record {record.name}: {exc}"
    continued = info.get("continues") if isinstance(info, dict) else None
    frames = continued.get("frames") if isinstance(continued, dict) else None
    if not isinstance(frames, int) or frames < 2 or not isinstance(continued.get("shot"), str) or not isinstance(continued.get("take"), int):
        return f"the take's record {record.name} names no frames it continues: continues: is for a take made with continue_frames: (cut a one-picture continuation with trim: from frame 1)"
    return continued["shot"], continued["take"], frames


def _join_cut(root: Path, config: Any, index: int) -> tuple[float, float] | str:
    """Where the join of scene ``index`` (``continues: true``) cuts: ``(start of this clip, end of
    the previous clip)`` in seconds of their files, or why it cannot; ``(nan, nan)`` when a clip
    file is missing or unreadable (the clip checks report it)."""
    from vidgen.videogen.takes import TAKES_DIR

    if index == 0:
        return "the first scene has no scene before it to continue"
    before = config.scenes[index - 1]
    if before.type != CLIP_SCENE:
        return f"the scene before ('{before.id}') is a {before.type}, not a video_clip"
    params, before_params = clip_params(config.scenes[index]), clip_params(before)
    unknown = (float("nan"), float("nan"))
    if params is None or before_params is None:
        return unknown
    if before_params.paced:
        return f"the scene before ('{before.id}') has steps with at:, which cut its clip into parts"
    clip, before_clip = root / params.path, root / before_params.path
    if not (clip.is_file() and before_clip.is_file()):
        return unknown
    continued = _continued_take(clip.with_suffix(".json"))
    if isinstance(continued, str):
        return continued
    shot, take, frames = continued
    expected = root / TAKES_DIR / shot / f"{take}.mp4"
    if before_clip.resolve() != expected.resolve():
        return f"the take continues {expected.relative_to(root).as_posix()} (its record says so), but the scene before ('{before.id}') shows {before_params.path}"
    try:
        info, before_info = probe_clip(clip), probe_clip(before_clip)
    except VidgenError:
        return unknown
    before_frames = round(before_info.duration * before_info.fps)
    # The take's frames 0..N-1 are the previous take's last N: cut at the start of that overlap,
    # the previous clip ending on its frame P-N and this one starting on its frame 1.
    return 1.0 / info.fps, (before_frames - frames + 1) / before_info.fps


def join_continuations(root: Path, config: Any) -> tuple[Any, list[Problem]]:
    """``config`` (of the project at ``root``) with the trims of each ``continues: true`` join
    set on the two ``video_clip`` scenes, and ``match_previous`` set to :data:`CONTINUES_MATCH`
    on the continuing one when it has none; and the problems found (a written trim or the
    previous scene's duration that disagrees with the join, a clip that is not such a join).
    ``config`` itself when no scene has ``continues: true``."""
    indices = [i for i, spec in enumerate(config.scenes) if spec.type == CLIP_SCENE and spec.params.get("continues") is True]
    if not indices:
        return config, []
    from vidgen.extensions import load_builtins

    load_builtins()   # the video_clip params are read through the scene type
    problems: list[Problem] = []
    starts: dict[int, float] = {}
    ends: dict[int, float] = {}
    for index in indices:
        cut = _join_cut(root, config, index)
        if isinstance(cut, str):
            problems.append(Problem(f"scenes[{index}].params.continues", cut))
        elif cut[0] == cut[0]:   # not nan
            starts[index], ends[index - 1] = cut
    scenes = list(config.scenes)
    for index in sorted(starts.keys() | ends.keys()):
        spec = scenes[index]
        params = clip_params(spec)
        written = params.trim
        start, end = written if written is not None else (0.0, probe_clip(root / params.path).duration)
        where = f"scenes[{index}].params"
        if index in starts:
            if written is not None and abs(written[0] - starts[index]) > JOIN_TOLERANCE:
                problems.append(Problem(f"{where}.trim", f"starts at {written[0]:g} s, but this clip continues the clip before from its frame 1: {starts[index]:.6f} s (or leave trim: out)"))
            start = starts[index]
        if index in ends:
            if written is not None and abs(written[1] - ends[index]) > JOIN_TOLERANCE:
                problems.append(Problem(f"{where}.trim", f"ends at {written[1]:g} s, but the next clip takes over at {ends[index]:.6f} s, where its repeated frames begin (or leave trim: out)"))
            end = ends[index]
            if spec.duration is not None and abs(spec.duration - (end - start)) > JOIN_TOLERANCE:
                problems.append(Problem(f"scenes[{index}].duration", f"{spec.duration:g} s, but the clip plays {end - start:.6f} s up to the join with the next clip: write duration: {end - start:.6f} (frames would hold or be lost at the cut)"))
        if params.speed != 1.0 or params.fit_duration:
            problems.append(Problem(f"{where}.speed", "a clip of a continues: join plays at speed 1 (no speed:, no fit_duration:), so its frames meet the other clip's"))
        update: dict[str, Any] = {"trim": [start, end]}
        if index in starts and "match_previous" not in spec.params:
            update["match_previous"] = dict(CONTINUES_MATCH)
        scenes[index] = spec.model_copy(update={"params": {**spec.params, **update}})
    return config.model_copy(update={"scenes": scenes}), problems


def _shows_at(settings: MatchPrevious, played: float, fps: float) -> bool:
    """Whether a clip treated by ``settings`` may still be treated ``played`` seconds after its
    cut."""
    levelled = settings.level and (settings.hold or played < settings.seconds)
    return levelled or round(played * fps) < settings.dissolve
