"""Per-beat actions: named targets, the ``Action`` base class, validation and the
runner that plays actions inside their beat.

A beat's ``actions`` (``vidgen.config.ActionConfig``) name an action type (``@action``, see
``vidgen.registry``) and targets of the scene (``item3``, ``bar:Preview 480p``). Scenes register
their targets with :meth:`NarratedScene.target <vidgen.scene.NarratedScene.target>` and declare
the names statically in ``target_names(params)`` so ``vidgen validate`` can check them.

Timing: an action is due at ``at`` x the beat's narration after the beat starts. It starts in the
first wait of the scene at or after that moment (so it never fights the scene's own animation of
the same objects) and runs for its ``run_time``, shortened so the beat never lasts longer than
its narration plus ``narration.pad``. A ``temporary`` action (``zoom``) is undone by the runner so
that it is over when the next beat (or its ``until`` beat) starts.
"""

from __future__ import annotations

import difflib
import logging
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

import numpy as np
from manim import Animation, Mobject, VMobject, config
from manim.mobject.types.image_mobject import AbstractImageMobject
from pydantic import BaseModel, ConfigDict, ValidationError

from vidgen.config import ACTION_KEYS, TARGET_NAME_PATTERN, ActionConfig, SceneConfig
from vidgen.errors import VidgenError
from vidgen.validation import validation_problems

if TYPE_CHECKING:
    from vidgen.registry import ActionType
    from vidgen.scene import NarratedScene
    from vidgen.theme import Theme

log = logging.getLogger("vidgen.actions")

#: A target name: an identifier (``heading``, ``item3``), optionally with dotted parts
#: (``col2.item3``, ``cell2.4``) and ``kind:label`` (``bar:4K``).
TARGET_NAME = re.compile(TARGET_NAME_PATTERN, re.S)


def labelled(kind: str, label: object) -> list[str]:
    """The ``kind:label`` target name for a label, or none when the label is empty (an empty
    header cell or first cell names nothing, and ``kind:`` alone is not a valid name)."""
    text = str(label)
    return [f"{kind}:{text}"] if text.strip() else []


#: How many target names an "unknown target" message lists.
_SHOWN_NAMES = 14


@dataclass(eq=False)
class Target:
    """A named part of a scene that actions can act on.

    ``names`` (the first is the main name) are what ``target:`` refers to; ``mobject`` is the
    part (it may be a group that is not itself added to the scene); ``entrance`` builds the
    scene's own animations that bring it on screen (default ``FadeIn``).
    """

    names: tuple[str, ...]
    mobject: Mobject
    entrance: Callable[[], Sequence[Animation]] | None = None
    #: What a ``highlight`` box is drawn around (default: ``mobject``), e.g. a bar and its value
    #: without the category label below the axis.
    outline: Mobject | None = None
    #: Opacity of every part when registered, by ``id`` (may be shared by a scene's targets).
    rest: dict[int, tuple[float, float]] = field(default_factory=dict, repr=False)
    #: ``(text, shape)`` pairs: text written on a filled shape of the target (a pie slice's
    #: label, a heatmap value, a callout's label on its plate). ``dim`` and ``highlight`` give
    #: such text the colour that reads on the shape's new look instead of fading or painting it
    #: with the shape.
    on_fill: tuple[tuple[Mobject, Mobject], ...] = ()
    #: The scene's own dimming of the target (a factor of its full opacity), recorded by
    #: ``dim_to``; undoing a ``dim`` action (``until``) keeps it.
    scene_dim: float | None = None
    #: The same per dimmed part, by ``id``: undoing a ``dim`` of another target that shares the
    #: part (a table's row and column) keeps it too.
    scene_dimmed_parts: dict[int, float] = field(default_factory=dict, repr=False)
    #: A solid drawing (an iso diagram's blocks): ``recolor(paint)`` gives the
    #: ``(fill, stroke)`` RGB (0-1) its members show when each of its colours is turned into
    #: ``paint(colour)`` with the drawing's shading kept, by member id. ``dim`` then mixes those
    #: colours towards the background instead of fading the members (a see-through block would
    #: show the ones behind it), and a colour ``highlight`` keeps the shading.
    recolor: Callable[[Callable[[str], str]], dict[int, tuple[np.ndarray, np.ndarray]]] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        for m in self.mobject.get_family():
            if id(m) not in self.rest:
                self.rest[id(m)] = _opacity(m)

    @property
    def name(self) -> str:
        """The main name."""
        return self.names[0]

    def rest_opacity(self, member: Mobject) -> tuple[float, float]:
        """``(fill, stroke)`` opacity of a part of the target as it was when the target was
        registered (its full, undimmed look); a part made later counts as fully opaque where it
        is visible at all."""
        if id(member) in self.rest:
            return self.rest[id(member)]
        fill, stroke = _opacity(member)
        return (1.0 if fill > 0 else 0.0, 1.0 if stroke > 0 else 0.0)


def _opacity(m: Mobject) -> tuple[float, float]:
    """Largest fill and stroke opacity of ``m`` itself (an image: its pixels' alpha, twice)."""
    if isinstance(m, AbstractImageMobject):
        pixels = m.get_pixel_array()
        alpha = float(np.max(pixels[:, :, 3])) / 255 if pixels.size else 0.0
        return alpha, alpha
    if isinstance(m, VMobject):
        fill, stroke = m.get_fill_rgbas(), m.get_stroke_rgbas()
        return (float(np.max(fill[:, 3])) if len(fill) else 0.0, float(np.max(stroke[:, 3])) if len(stroke) else 0.0)
    return 0.0, 0.0


class ActionOptions(BaseModel):
    """Base class of an action type's ``Options`` model; unknown keys are an error.

    Fields may use ``ThemeColor`` / ``ThemeSize`` (checked against the project's theme). Field
    names must differ from the keys every action has (``action``, ``target``, ``at``, ``until``,
    ``run_time``).
    """

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)


class Action:
    """Base class of a per-beat action type (register with ``@action("name")``).

    One instance is made per use in the config (so it can remember state for :meth:`revert`);
    ``self.options`` is the validated ``Options`` and ``self.config`` the
    :class:`~vidgen.config.ActionConfig`. Subclasses implement :meth:`apply` (and
    :meth:`revert` when ``reversible``).
    """

    #: Options of this action (keys besides ``action``/``target``/``at``/``until``/``run_time``).
    Options: ClassVar[type[ActionOptions]] = ActionOptions
    #: Seconds the animation takes by default (``run_time:`` in the config overrides it).
    run_time: ClassVar[float] = 0.6
    #: Whether ``until:`` may undo it (then :meth:`revert` must be implemented).
    reversible: ClassVar[bool] = False
    #: Targets not on screen yet are first brought in with their entrance animation.
    needs_visible: ClassVar[bool] = True
    #: Whether it leaves out targets that were on screen and have left, instead of bringing them
    #: back with their entrance (see :meth:`NarratedScene.returns_to`).
    skips_gone_targets: ClassVar[bool] = False
    #: Whether the action needs a ``target``.
    needs_target: ClassVar[bool] = True
    #: Undone automatically so that it is over when the next beat starts (with ``until:``, when
    #: that beat starts): :meth:`revert` is played to end with the beat. Requires ``reversible``.
    temporary: ClassVar[bool] = False
    #: Whether it moves the camera (actions that do never play at the same time).
    moves_camera: ClassVar[bool] = False
    #: Whether it is built for the camera as it will be (``callout``: a label readable in a zoom):
    #: when it falls due together with a camera move, it plays after that move.
    after_camera: ClassVar[bool] = False
    #: Whether it changes its targets. ``False`` (``pan``, ``follow``): it only reads where they
    #: are, so it plays together with an action on the same targets that falls due with it (a
    #: ``follow`` and a ``walk_to``), instead of before or after it.
    alters_targets: ClassVar[bool] = True
    #: Options whose values are target names (checked like ``target``; e.g. ``into`` of
    #: ``transform``). Resolve them with :meth:`NarratedScene.find_targets`.
    target_options: ClassVar[tuple[str, ...]] = ()
    #: Whether it acts on the targets of its :attr:`target_options` as on its ``target``
    #: (``connect``: both ends of its arrow): the runner brings them on screen first and passes them
    #: to :meth:`apply` after those of ``target``.
    acts_on_target_options: ClassVar[bool] = False
    #: Without ``until:``, undone when the next beat starts (``callout``: it points at something
    #: while its beat talks about it); see :meth:`default_until`. Requires ``reversible``.
    until_next_beat: ClassVar[bool] = False
    #: Whether ``target`` names targets of the scene. ``False``: it names something else (``sfx``:
    #: a sound), is neither checked against the scene's targets nor resolved; :meth:`problems`
    #: checks it.
    scene_targets: ClassVar[bool] = True
    #: Whether its target may be written as a number (``- wind: 0.6``; the config keeps it as
    #: text and the schema accepts a number). Only with ``scene_targets = False``.
    number_target: ClassVar[bool] = False
    #: Whether it animates. ``False``: it draws nothing; when its beat starts the runner calls
    #: :meth:`cue` with the scene time it is due at (``at``), instead of playing :meth:`apply` in
    #: a wait (``sfx`` records a sound there). Such actions cannot be reversible.
    animates: ClassVar[bool] = True

    def __init__(self, options: ActionOptions, config: ActionConfig) -> None:
        self.options = options
        self.config = config

    def option_targets(self, option: str | None = None) -> list[str]:
        """The target names in ``option`` (default: in all the :attr:`target_options`)."""
        values = [getattr(self.options, name) for name in ([option] if option else self.target_options)]
        return [name for value in values for name in ([value] if isinstance(value, str) else value or [])]

    def problems(self) -> list[tuple[str, str]]:
        """Problems of this use that its ``Options`` alone cannot see (they involve ``target``,
        ``until``...), as ``(key, message)``; reported by ``vidgen validate``. Default: none."""
        return []

    def scene_problems(self, scene_cls: type[NarratedScene], params: Any) -> list[tuple[str, str]]:
        """Problems of this use in a scene of type ``scene_cls`` with validated ``params`` (``pan``:
        a place the scene does not know), as ``(key, message)``; reported by ``vidgen validate``.
        Default: none."""
        return []

    def character_needs(self) -> str | None:
        """The :data:`~vidgen.cartoon.cast.ACTION_NEEDS` entry (``"say"``, ``"look_at"``...) this
        use needs of each character it targets: ``vidgen validate`` warns when one lacks those
        parts. Default: none."""
        return None

    def alters(self, scene: NarratedScene) -> list[Mobject]:
        """Mobjects it changes besides its targets (the host actions: the scene's host), so the
        runner never plays it together with another action changing them. Default: none."""
        return []

    def run_time_for(self, scene: NarratedScene, targets: list[Target]) -> float | None:
        """The run time this use needs for ``targets`` as they are when it falls due (``walk_to``:
        the distance over the speed), or ``None`` for the class's :attr:`run_time`. A
        ``run_time:`` in the config wins. Default: ``None``."""
        return None

    def provides(self) -> list[str]:
        """Target names this use registers when it is applied (with :meth:`NarratedScene.target
        <vidgen.scene.NarratedScene.target>`), so that actions after it may name them. Default:
        none."""
        return []

    def default_until(self, later: Sequence[str]) -> str | None:
        """The beat at whose start the action is undone when the config gives no ``until``
        (``later``: the ids of the scene's beats after the action's own): the next one with
        :attr:`until_next_beat`, else ``None`` (it lasts)."""
        return later[0] if self.until_next_beat and later else None

    def is_temporary(self) -> bool:
        """Whether this use is undone by the end of its beat: the class's :attr:`temporary`,
        unless an option says otherwise (``hold`` of ``zoom``). Asked again after :meth:`apply`:
        ``False`` when that left nothing to undo. Default: :attr:`temporary`."""
        return self.temporary

    def opens_scene(self) -> bool:
        """Whether this use, due at the very start of its scene's first beat (``at: 0``), is
        applied before anything is shown, so the scene opens on its result (a ``zoom`` with
        ``cut``: the first frame already framed). It is applied instantly
        (:meth:`apply` should change the scene directly). Default: ``False``."""
        return False

    def apply(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """The animations that perform the action on ``targets`` (played together; an empty
        list means nothing to do). Build them from the targets' current state."""
        raise NotImplementedError

    def revert(self, scene: NarratedScene, targets: list[Target]) -> list[Animation]:
        """The animations that undo :meth:`apply` (for ``until:``)."""
        return []

    def take_over(self, earlier: Action) -> bool:
        """Whether undoing this action also undoes ``earlier``, a temporary one of the same type
        that is still applied and lasts no longer; asked right after :meth:`apply`. ``True``: the
        runner no longer undoes ``earlier``. Default: ``False``."""
        return False

    def cue(self, scene: NarratedScene, time: float) -> None:
        """Do a non-animating action (:attr:`animates` ``False``) due at scene ``time`` (s; on a
        frame, possibly later than now). Called when its beat starts."""
        raise NotImplementedError


def check_action_class(name: str, cls: object) -> None:
    """Raise :class:`VidgenError` unless ``cls`` is a usable action class."""
    if not (isinstance(cls, type) and issubclass(cls, Action)):
        raise VidgenError(f"@action({name!r}) must decorate a subclass of Action, got {cls!r}")
    where = f"action '{name}' ({cls.__qualname__})"
    options = cls.Options
    if not (isinstance(options, type) and issubclass(options, ActionOptions)):
        raise VidgenError(f"{where}: 'Options' must be a subclass of ActionOptions")
    clash = sorted(set(options.model_fields) & set(ACTION_KEYS))
    if clash:
        raise VidgenError(f"{where}: option names {', '.join(clash)} are reserved (every action has {', '.join(ACTION_KEYS)})")
    if not (isinstance(cls.run_time, (int, float)) and cls.run_time > 0):
        raise VidgenError(f"{where}: run_time must be a positive number of seconds")
    if cls.animates and cls.apply is Action.apply:
        raise VidgenError(f"{where}: implement apply(self, scene, targets)")
    if not cls.animates and cls.cue is Action.cue:
        raise VidgenError(f"{where}: actions that do not animate implement cue(self, scene, time)")
    if not cls.animates and cls.reversible:
        raise VidgenError(f"{where}: actions that do not animate cannot be reversible")
    if cls.reversible and cls.revert is Action.revert:
        raise VidgenError(f"{where}: reversible actions implement revert(self, scene, targets)")
    if cls.temporary and not cls.reversible:
        raise VidgenError(f"{where}: temporary actions must be reversible")
    if cls.until_next_beat and (cls.temporary or not cls.reversible):
        raise VidgenError(f"{where}: until_next_beat actions must be reversible and not temporary")
    unknown = [o for o in cls.target_options if o not in options.model_fields]
    if unknown:
        raise VidgenError(f"{where}: target_options {', '.join(unknown)} are not fields of its Options")


# ----- target names --------------------------------------------------------------------------------


def _pattern_regex(pattern: str) -> re.Pattern[str]:
    return re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern), re.S)


#: Target names that stand for each other when a scene has only one of them: the text in the
#: header band is ``heading`` in some scene types and ``title`` in others (as their params).
TARGET_SYNONYMS = {"heading": "title", "title": "heading"}


def match_names(pattern: str, names: Sequence[str]) -> list[str]:
    """The names ``pattern`` selects: itself (or its :data:`TARGET_SYNONYMS` name when only
    that one exists, or the name without thousands separators: ``row:2,015`` for ``row:2015``),
    or with ``*``/``?`` wildcards every match."""
    if "*" not in pattern and "?" not in pattern:
        if pattern in names:
            return [pattern]
        other = TARGET_SYNONYMS.get(pattern) or re.sub(r"(?<=\d),(?=\d{3})", "", pattern)
        return [other] if other in names else []
    regex = _pattern_regex(pattern)
    return [n for n in names if regex.fullmatch(n)]


def supported_scene_types() -> list[str]:
    """Registered scene types that declare action targets."""
    from vidgen import registry

    return [e.name for e in registry.all() if e.cls.target_patterns]


def unknown_target_message(pattern: str, scene_type: str, names: Sequence[str], patterns: Sequence[str]) -> str:
    """``unknown target 'x'`` with close matches and the scene's targets."""
    if not names:
        supported = ", ".join(supported_scene_types()) or "none"
        return f"scene type '{scene_type}' has no action targets (types with targets: {supported})"
    unique = list(dict.fromkeys(names))
    message = f"unknown target '{pattern}' for scene type '{scene_type}'"
    close = difflib.get_close_matches(pattern, unique, n=3)
    if close:
        message += f"; did you mean {' or '.join(repr(c) for c in close)}?"
    shown = ", ".join(unique[:_SHOWN_NAMES]) + (f", ... ({len(unique) - _SHOWN_NAMES} more)" if len(unique) > _SHOWN_NAMES else "")
    return message + f" (targets: {shown}; forms: {', '.join(patterns)}; * and ? match several)"


# ----- validation ----------------------------------------------------------------------------------


@dataclass(eq=False)
class ActionUse:
    """One action of a beat, validated: its type, an instance with its options, and whether it
    has been applied (so ``until`` knows what to undo)."""

    beat: str
    location: str
    config: ActionConfig
    kind: ActionType
    action: Action
    applied: bool = False
    targets: list[Target] = field(default_factory=list)
    #: The beat at whose start it is undone: ``until``, else the action's
    #: :meth:`Action.default_until` (set by the :class:`ActionRunner`).
    until: str | None = None

    @property
    def run_time(self) -> float:
        """The configured run time, else the action type's default."""
        return float(self.config.run_time or self.kind.cls.run_time)


def beat_action_list(spec: SceneConfig, known: Collection[str]) -> list[tuple[str, str, ActionConfig]]:
    """Every action of ``spec``'s beats in order, resolved, with its beat's id and its location: each beat's
    ``shot:`` (as a ``shot`` action) first, then its written actions. A beat
    after one with a shot gets, unless it starts with a shot of its own, a ``shot`` without a
    kind first: back to the view before the shots (easing back when the last shot eased in)."""
    found: list[tuple[str, str, ActionConfig]] = []
    last_shot: ActionConfig | None = None   # of the beat before
    for j, beat in enumerate(spec.beats):
        listed = [(f"beats[{j}].actions[{k}]", act.resolved(known)) for k, act in enumerate(beat.actions)]
        if beat.shot is not None:
            listed.insert(0, (f"beats[{j}].shot", beat.shot.action()))
        shots = [act for _, act in listed if act.action == "shot"]
        if last_shot is not None and not any(act.at == 0 for act in shots):
            back: dict[str, Any] = {"action": "shot"}
            if last_shot.options.get("move"):
                back.update(move=True, run_time=last_shot.run_time)
            listed.insert(0, (f"beats[{j}].shot", ActionConfig.model_validate(back)))
        last_shot = next((act for act in reversed(shots) if act.options.get("kind") is not None), None)
        found += [(beat.id, where, act) for where, act in listed]
    return found


def scene_actions(
    scene_type: str, cls: type[NarratedScene], spec: SceneConfig, params: Any, theme: Theme | None
) -> tuple[list[ActionUse], list[tuple[str, str]]]:
    """Validate the actions of every beat of ``spec``: ``(uses, problems)``.

    Problems are ``(location, message)`` with locations relative to the scene
    (``beats[1].actions[0].target``). ``params`` are the validated params (``None`` when they
    are invalid: targets are then not checked).
    """
    from vidgen import registry

    uses: list[ActionUse] = []
    problems: list[tuple[str, str]] = []
    names = cls.target_names(params) if params is not None else None
    provided: list[str] = []  # target names registered by earlier actions (a named callout)
    known = registry.action_names()
    for beat_id, where, act in beat_action_list(spec, known):
        kind = registry.find_action(act.action)
        if kind is None:
            problems.append((f"{where}.action", registry.unknown_action_message(act.action)))
            continue
        try:
            options = kind.cls.Options.model_validate(act.options, context={"theme": theme})
        except ValidationError as exc:
            problems += [(f"{where}.{p.location}", p.message) for p in validation_problems(exc, model=kind.cls.Options, noun="option")]
            continue
        found = len(problems)
        if act.until is not None and not kind.cls.reversible:
            reversible = ", ".join(e.name for e in registry.all_actions() if e.cls.reversible) or "none"
            problems.append((f"{where}.until", f"action '{act.action}' cannot be undone; until works with: {reversible}"))
        if kind.cls.needs_target and not act.targets():
            problems.append((f"{where}.target", f"action '{act.action}' needs a target"))
        instance = kind.cls(options, act)
        problems += [(f"{where}.{key}", message) for key, message in instance.problems()]
        if params is not None:
            problems += [(f"{where}.{key}", message) for key, message in instance.scene_problems(cls, params)]
        checked = [("target", p) for p in act.targets()] if kind.cls.scene_targets else []
        checked += [(option, p) for option in kind.cls.target_options for p in instance.option_targets(option)]
        for key, pattern in checked if names is not None else []:
            if not match_names(pattern, names + provided):
                problems.append((f"{where}.{key}", unknown_target_message(pattern, scene_type, names + provided, cls.target_patterns)))
        for name in instance.provides():
            if not TARGET_NAME.match(name):
                problems.append((f"{where}.name", f"invalid target name {name!r} (use name, name3, name1.part2 or kind:label)"))
            elif names is not None and match_names(name, names + provided):
                problems.append((f"{where}.name", f"target name '{name}' is already taken in this scene; pick another"))
        if len(problems) == found:
            uses.append(ActionUse(beat_id, where, act, kind, instance))
            provided += instance.provides()
    if params is not None and not problems:
        problems += cls.action_sequence_problems(spec, params, uses)
    return uses, problems


def plan_actions(scene_type: str, cls: type[NarratedScene], spec: SceneConfig, params: Any, theme: Theme | None) -> list[ActionUse]:
    """:func:`scene_actions`, raising one :class:`VidgenError` listing every problem."""
    uses, problems = scene_actions(scene_type, cls, spec, params, theme)
    if problems:
        subject = "params" if problems[0][0].startswith("params.") else "actions"   # steps that do not fit the beats
        lines = [f"scene '{spec.id}': invalid {subject}", *(f"  {loc}: {msg}" for loc, msg in problems)]
        raise VidgenError("\n".join(lines))
    return uses


# ----- runtime -------------------------------------------------------------------------------------


def resolve_targets(scene: NarratedScene, pattern: str, location: str = "") -> list[Target]:
    """The targets ``pattern`` selects in a running scene. A plain name that several targets
    share (an equation term in several steps) selects those on screen, else the first one.
    Raises :class:`VidgenError` when nothing matches."""
    matches = scene.find_targets(pattern)
    if not matches:
        names = [n for t in scene.targets for n in t.names]
        message = unknown_target_message(pattern, scene.spec.type, names, type(scene).target_patterns)
        raise VidgenError(f"scene '{scene.spec.id}'{' ' + location if location else ''}: {message}")
    if len(matches) > 1 and "*" not in pattern and "?" not in pattern:
        matches = [t for t in matches if scene.is_shown(t)] or matches[:1]
    return matches


@dataclass(eq=False)
class _Due:
    frame: int
    use: ActionUse
    revert: bool


def _rank(due: _Due) -> int:
    """Order of actions due on one frame: undoing (``until``) first, then the beat's own
    actions, then the end-of-beat undoing of temporary ones."""
    if not due.revert:
        return 1
    return 2 if due.use.kind.cls.temporary else 0


def _changed(due: _Due, scene: NarratedScene) -> set[int]:
    """Ids of the mobjects ``due`` changes: its targets' families (none for an action that only
    reads them, :attr:`Action.alters_targets`) and those of :meth:`Action.alters`."""
    other = {id(m) for mob in due.use.action.alters(scene) for m in mob.get_family()}
    if not due.use.kind.cls.alters_targets:
        return other
    return other | {id(m) for t in due.use.targets for m in t.mobject.get_family()}


def _after_camera(due: _Due) -> bool:
    """An action built for the camera's coming view (not its undoing)."""
    return not due.revert and due.use.kind.cls.after_camera


class ActionRunner:
    """Plays a scene's actions inside its beats (owned by :class:`~vidgen.scene.NarratedScene`).

    ``start_beat`` schedules the beat's actions (and the undoing of earlier ones whose ``until``
    is this beat); the scene's waits call :meth:`wait`, which splits a wait at due actions and
    plays them; ``end_beat`` applies whatever found no time (without animation, logged).
    """

    #: Seconds given to bringing hidden targets on screen before an action that needs them.
    reveal_time = 0.6

    def __init__(self, scene: NarratedScene, uses: list[ActionUse]) -> None:
        self.scene = scene
        self.uses = uses
        ids = [b.id for b in scene.beats]
        for u in uses:
            later = ids[ids.index(u.beat) + 1 :] if u.beat in ids else []
            u.until = u.config.until or u.action.default_until(later)
        self._pending: list[_Due] = []
        self._temporary: list[ActionUse] = []  # temporary actions in the order they were applied
        self._built: list[tuple[_Due, list[Animation]]] = []  # what the phase being built applied
        self._skips_gone = any(u.kind.cls.skips_gone_targets for u in uses)
        self._seen: set[int] = set()  # ids of the targets that have been on screen
        self._never_made: list[str] = []  # names of targets that actions left out would have made (a callout's name)
        self._end = 0
        self._beat = ""
        #: Seconds of the beat's remaining time the scene has committed after the current wait
        #: (:meth:`NarratedScene.play_steps` sets it to its later steps' run time); actions are
        #: shortened to end that long before the beat's end.
        self.held = 0.0

    def _now(self) -> int:
        return round(float(self.scene.renderer.time) * config.frame_rate)

    @property
    def pending(self) -> bool:
        """Whether actions of the current beat are still to run."""
        return bool(self._pending)

    def time_left(self, next_action: bool = False) -> float:
        """Seconds from now to the end of the current beat, less the time the scene holds for
        its later steps (what an action may use); with ``next_action``, at most until the next
        action of the beat falls due."""
        fps = config.frame_rate
        now = self._now()
        end = self._end - round(self.held * fps)
        if next_action:
            later = [d.frame for d in self._pending if not d.revert and d.frame > now]
            end = min([end, *later])
        return max(end - now, 0) / fps

    def start_beat(self, beat_id: str, d: float, pad: float) -> None:
        """Schedule the beat's actions: undoing (``until`` = this beat) first, then its own by
        ``at``; temporary actions that must be over by the next beat are undone at its end."""
        fps = config.frame_rate
        now = self._now()
        self._beat = beat_id
        self._end = now + round((d + pad) * fps)
        due = [_Due(now, u, True) for u in self.uses if u.until == beat_id and u.applied and not u.kind.cls.temporary]
        own = {id(u): now + round(u.config.at * d * fps) for u in self.uses if u.beat == beat_id}
        if self.scene.beats and beat_id == self.scene.beats[0].id:   # the scene opens on these
            for u in self.uses:
                if own.get(id(u)) == now and u.config.at == 0 and u.action.opens_scene():
                    del own[id(u)]
                    u.targets = self._resolve(u)
                    self.scene._apply_now(u.action.apply(self.scene, u.targets))
                    self._mark_applied(u)
        for u in self.uses:
            if id(u) in own and not u.kind.cls.animates:  # e.g. a sound: at its time, whatever plays then
                u.action.cue(self.scene, own.pop(id(u)) / fps)
                u.applied = True
        due += [_Due(frame, u, False) for u in self.uses if (frame := own.get(id(u))) is not None]
        for u in self.uses:
            if u.action.is_temporary() and self._return_beat(u) == beat_id and (u.applied or id(u) in own):
                back = self._end - round(u.run_time * fps)
                due.append(_Due(max(back, own.get(id(u), now)), u, True))
        self._pending = sorted(due, key=lambda x: (x.frame, _rank(x)))

    def _return_beat(self, use: ActionUse) -> str:
        """The beat at whose end a temporary action is undone: its own, or the one before ``until``."""
        if use.config.until is None:
            return use.beat
        ids = [b.id for b in self.scene.beats]
        return ids[ids.index(use.config.until) - 1]

    def _mark_applied(self, use: ActionUse) -> None:
        """Mark ``use`` as applied and drop the undoings it makes needless: those of the actions it
        takes over (:meth:`Action.take_over`; the latest applied first), and its own when it is
        not temporary."""
        use.applied = True
        temporary = use.action.is_temporary()
        order = {b.id: k for k, b in enumerate(self.scene.beats)}
        end = order[self._return_beat(use)] if temporary else len(order)
        for earlier in reversed(self._temporary):
            if earlier.applied and earlier.kind is use.kind and order[self._return_beat(earlier)] <= end and use.action.take_over(earlier.action):
                earlier.applied = False
                self._pending = [d for d in self._pending if d.use is not earlier]
        if temporary:
            self._temporary.append(use)
        else:
            self._pending = [d for d in self._pending if d.use is not use]

    def wait(self, frames: int) -> None:
        """Wait ``frames`` frames, playing the actions that fall due meanwhile."""
        end = self._now() + frames
        while self._pending and self._pending[0].frame < end:
            now = self._now()
            if self._pending[0].frame > now:
                self.scene._wait_frames(self._pending[0].frame - now)
            self._run(self._take(self._now()), instant=False)
        remaining = end - self._now()
        if remaining > 0:
            self.scene._wait_frames(remaining)

    def end_beat(self) -> None:
        """Apply the actions that never found time in the beat, without animation."""
        if self._pending:
            left = self._take(None)
            names = ", ".join(("undo " if d.revert else "") + d.use.config.describe() for d in left)
            log.warning("scene '%s' beat '%s': no time left for actions (%s); applied without animation", self.scene.spec.id, self._beat, names)
            self._run(left, instant=True)
        self._pending = []

    def _take(self, frame: int | None) -> list[_Due]:
        due = [d for d in self._pending if frame is None or d.frame <= frame]
        self._pending = [d for d in self._pending if d not in due]
        return due

    def _resolve(self, use: ActionUse) -> list[Target]:
        """The registered targets the use's patterns select (in registration order); none when
        its ``target`` names something else (:attr:`Action.scene_targets` ``False``)."""
        found: list[Target] = []
        if not use.kind.cls.scene_targets:
            return found
        patterns = use.config.targets()
        if use.kind.cls.acts_on_target_options:
            patterns += use.action.option_targets()
        for pattern in patterns:
            if match_names(pattern, self._never_made) and not self.scene.find_targets(pattern):
                continue
            found += [t for t in resolve_targets(self.scene, pattern, use.location) if t not in found]
        return found

    def record_shown(self) -> None:
        """Remember the targets on screen now (nothing to do when no action asks what has left)."""
        unseen = [t for t in self.scene.targets if id(t) not in self._seen] if self._skips_gone else []
        if unseen:
            present = {id(m) for m in self.scene.get_mobject_family_members()}   # cheaper than is_shown for every target
            self._seen |= {id(t) for t in unseen if not present.isdisjoint(id(m) for m in t.mobject.get_family()) and self.scene.is_shown(t)}

    def is_to_come(self, target: Target) -> bool:
        """Whether ``target`` has not been on screen yet (with an action that skips gone targets)."""
        return id(target) not in self._seen and not self.scene.is_shown(target)

    def _gone(self, use: ActionUse) -> list[Target]:
        """The use's targets that were on screen and have left, when its action skips those
        (:attr:`Action.skips_gone_targets`)."""
        if not use.kind.cls.skips_gone_targets:
            return []
        return [t for t in use.targets if id(t) in self._seen and not self.scene.is_shown(t) and not self.scene.returns_to(t)]

    def _leave_out_gone(self, use: ActionUse) -> bool:
        """Take the targets that have left the screen off ``use``, with a warning; returns whether
        the action still runs (not when none of the targets it names is left)."""
        gone = self._gone(use)
        if gone:
            use.targets = [t for t in use.targets if t not in gone]
            here = {t.name for t in use.targets}   # an equation term has a target in every step
            if names := dict.fromkeys(t.name for t in gone if t.name not in here):
                log.warning(
                    "scene '%s' beat '%s': %s: %s left the screen earlier, so the action leaves it out (a reveal can bring it back)",
                    self.scene.spec.id, use.beat, use.config.describe(), ", ".join(names),
                )
        if use.targets or not use.kind.cls.scene_targets or not use.config.targets():
            return True
        self._never_made += use.action.provides()
        return False

    def _phases(self, due: list[_Due]) -> list[tuple[Callable[[], list[Animation]], float, str | None]]:
        """Hidden targets' entrances first, then batches of actions whose targets do not overlap.
        Each phase: how to build its animations, its natural run time, and the label of its
        actions that want a mid-action still (:attr:`NarratedScene.mid_still_actions`), if any."""
        scene = self.scene
        for d in due:
            d.use.targets = self._resolve(d.use)
        self.record_shown()
        late = [d for d in due if not d.revert and self._gone(d.use)]
        if all(d.use.kind.cls.skips_gone_targets for d in due):
            due = [d for d in due if d not in late or self._leave_out_gone(d.use)]
            late = []
        # else another action due now (a reveal, a swap_channel, an undoing) may bring the target back: `late` plays after it
        hidden: list[Target] = []
        for d in due:
            if not d.revert and d.use.kind.cls.needs_visible:
                gone = self._gone(d.use)
                hidden += [t for t in d.use.targets if t not in hidden and t not in gone and not scene.is_shown(t)]
        phases: list[tuple[Callable[[], list[Animation]], float, str | None]] = []
        if hidden:
            phases.append((lambda: [a for t in hidden for a in scene.entrance(t)], self.reveal_time, None))
        batch: list[_Due] = []
        batches = [batch]
        camera = id(getattr(scene.camera, "frame", scene.camera))
        if any(d.use.kind.cls.moves_camera for d in due):   # camera moves first (they start at their at), and before what is built for the view
            moves = [d for d in due if d.use.kind.cls.moves_camera]
            due = moves + [d for d in due if d not in moves and not _after_camera(d)] + [d for d in due if d not in moves and _after_camera(d)]
        late = [d for d in due if d in late]
        for d in [d for d in due if d not in late] + late:
            mobs = _changed(d, scene)
            mobs |= {camera} if d.use.kind.cls.moves_camera or _after_camera(d) else set()
            taken = {m for b in batch for m in _changed(b, scene)}
            taken |= {camera} if any(b.use.kind.cls.moves_camera for b in batch) else set()
            if mobs & taken or d in late[:1]:
                batch = []
                batches.append(batch)
            batch.append(d)
        wanted = type(scene).mid_still_actions
        for b in batches:
            if b:
                mid = [d.use.config.describe() for d in b if not d.revert and d.use.kind.name in wanted]
                phases.append((lambda b=b: self._build(b), max(self._natural(d) for d in b), ", ".join(mid) or None))
        return phases

    def _natural(self, due: _Due) -> float:
        """The run time ``due`` asks for: the config's, else the action's for its targets now
        (:meth:`Action.run_time_for`; not when undoing), else its class's."""
        if due.use.config.run_time or due.revert:
            return due.use.run_time
        wanted = due.use.action.run_time_for(self.scene, due.use.targets)
        return due.use.run_time if wanted is None else float(wanted)

    def _build(self, batch: list[_Due]) -> list[Animation]:
        """The batch's animations; records in :attr:`_built` each built-in action applied with
        the animations it made (for :meth:`NarratedScene.action_foley`)."""
        anims: list[Animation] = []
        self._built = []
        for d in batch:
            act = d.use.action
            if not (d.use.applied if d.revert else self._leave_out_gone(d.use)):
                continue
            made = act.revert(self.scene, d.use.targets) if d.revert else act.apply(self.scene, d.use.targets)
            if made and not d.revert and d.use.kind.builtin:
                self._built.append((d, made))
                if not self._has_sounds(d.use.beat):
                    self.scene.auto_sfx(d.use.kind.name)  # with sfx: {auto: true}; it plays now
            anims += made
            if d.revert:
                d.use.applied = False
            else:
                self._mark_applied(d.use)
        return anims

    def _has_sounds(self, beat_id: str) -> bool:
        """Whether the beat has non-animating actions (its own ``sfx``: no automatic sounds)."""
        return any(u.beat == beat_id and not u.kind.cls.animates for u in self.uses)

    def _run(self, due: list[_Due], instant: bool) -> None:
        """Play ``due`` within the beat's remaining time (proportionally shortened if needed)."""
        if not due:
            return
        fps = config.frame_rate
        phases = self._phases(due)
        # temporary actions still to be undone in this beat need their time too: when the beat
        # is short, these phases and those undoings are shortened alike
        reserved = sum(d.use.run_time for d in self._pending if d.revert and d.use.kind.cls.temporary)
        remaining = max(self._end - self._now() - round(self.held * fps), 0) / fps
        total = sum(p[1] for p in phases)
        factor = min(1.0, remaining / (total + reserved)) if total > 0 else 1.0
        for build, natural, mid in phases:
            self._built = []
            anims = build()
            if not anims:
                continue
            frames = int(natural * factor * fps + 1e-6)  # whole frames: the beat's end stays exact
            if instant or frames < 1:
                self.scene._apply_now(anims)
                continue
            if mid is not None and self.scene.capture is not None:
                self.scene.capture.add_mid_still(self._beat, self._now(), frames, mid)
            for d, made in self._built:  # sounds and motion effects, timed as the actions play
                self.scene.action_foley(d.use.kind.name, d.use.action.options, made, self._now() / fps, frames / fps)
                self.scene.action_motion_effects(d.use.kind.name, d.use.action.options, made, self._now() / fps, frames / fps)
            self.scene._requested = natural if factor < 1 - 1e-9 else None
            try:
                self.scene.play(*anims, run_time=frames / fps)
            finally:
                self.scene._requested = None
