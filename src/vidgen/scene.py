"""``NarratedScene``: the base class of every scene type.

A scene is constructed with its config and the active project/theme injected::

    scene = SceneClass(spec, project, theme, audio=True)   # needs Manim's config set up
    scene.render()
    scene.timings()   # {"scene", "duration", "beats": [{"id", "start", "end", "source", "text"}]}

Params validation does not need Manim to be configured: ``SceneClass.validate_params(raw)``.
"""

from __future__ import annotations

import logging
import math
import re
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, NamedTuple, Union

from manim import DEFAULT_WAIT_TIME, NORMAL, Animation, FadeIn, MarkupText, Mobject, MovingCameraScene, Text, Wait, config
from manim.utils.iterables import list_update
from pydantic import AfterValidator, AliasChoices, BaseModel, ConfigDict, Field, GetJsonSchemaHandler, ValidationError, ValidationInfo

from vidgen import carry, helpers, regions, runtime
from vidgen.actions import TARGET_NAME, ActionRunner, ActionUse, Target, match_names, plan_actions
from vidgen.backdrop import backdrop_pixels, scene_backdrop
from vidgen.backdrop_layer import BackdropLayer, DriftingPicture, LoopingClip
from vidgen.camera import Bounds, view_center_within
from vidgen.capture import FrameCapture
from vidgen.cartoon.cast import beat_voice, find_character
from vidgen.cartoon.directing import DirectedBeat, with_auto_actions
from vidgen.cartoon.host import host_continues, host_speaks, scene_host
from vidgen.cartoon.host_directing import RevealStep, host_directions, starts_present
from vidgen.cartoon.effect_symbols import head_box
from vidgen.cartoon.visemes import VisemeTrack, beat_visemes
from vidgen.layout import BeatSteps, distribute, kept_steps, reveals_mismatch
from vidgen.generated_layer import GeneratedLayer
from vidgen.overlay_layer import OverlayLayer
from vidgen.overlap import BeatWindow, SceneWindows, VoiceShape, scene_windows, shape_voice
from vidgen.overlays import Overlay, avoid, mobject_region, scene_overlays, shorts_area
from vidgen.config import DIRECTED_TRANSITIONS, ID_PATTERN, IRIS_TRANSITIONS, ActionConfig, BeatConfig, SceneConfig, SfxCue, StingCue, TransitionConfig
from vidgen.errors import VidgenError
from vidgen.imagegen import GenerateImage, generated_image
from vidgen.picture_drawing import install_cropped_drawing
from vidgen.project import Project
from vidgen.references import draws_overlays
from vidgen.sfx import AUTO_ACTION_SFX, RATE, STING_SOUNDS, SfxEvent, SoundLibrary, decode_audio, repeated, stereo, write_wav
from vidgen.speech import audio_duration
from vidgen.staging import VoiceStaging, beat_staging, cue_room, repeat_pans, stage_voice
from vidgen.number_marks import ENGLISH_MARKS, set_active_number_marks, video_marks
from vidgen.terms import scene_terms, set_active_terms
from vidgen.theme import Theme
from vidgen.transitions import IRIS_HEAD_SCALE, ColorFade, IrisPoint, effective, has_transitions, resolve_color
from vidgen.validation import validation_error_lines
from vidgen.videoplan import TransitionSlot, VideoPlan
from vidgen.voicesounds import SOUND_GAIN_DB, VOICE_SOUNDS, beat_sound_spans

log = logging.getLogger("vidgen.scene")

#: Longest entrance, in seconds, of the heading in a first beat without a reveal step.
LEAD_IN_CAP = 1.2
#: Longest run time, in seconds, of a reveal step unless its scene says otherwise.
STEP_CAP = 1.2


class SceneParams(BaseModel):
    """Base class for a scene type's ``Params`` model; unknown keys are an error.

    A docstring under a field (or ``Field(description=...)``) documents it; ``vidgen
    list-scenes --json`` shows it as the field's ``doc``. A nested model that also accepts a
    shorthand (e.g. a plain string, converted by a ``model_validator(mode="before")``) lists
    those types in ``also_accepts``, so ``list-scenes`` shows ``str | Item`` instead of ``Item``.
    NaN and infinity are errors in every number; a model that means them (an interval's open
    end) sets ``model_config = ConfigDict(allow_inf_nan=True)``.
    """

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, allow_inf_nan=False)
    #: Other input types this model is built from (shown by ``vidgen list-scenes``).
    also_accepts: ClassVar[tuple[type, ...]] = ()
    #: Whether the text in the frame's header band answers to both names, ``heading`` and
    #: ``title`` (with ``_size`` / ``_color``): a model with only one of a pair also accepts the
    #: other (:data:`HEADER_SYNONYMS`). Off for types whose ``title`` is their main text
    #: (``title``, ``chapter``, ``end_card``).
    header_synonyms: ClassVar[bool] = True
    #: Where a shorthand written for this model holds text to translate, by the
    #: raw value's type: ``"text"`` (the string is the text), ``("field", NAME)`` (the value
    #: stands for ``{NAME: value}``), ``("after", SEP)`` (the text follows the first SEP of the
    #: string), ``("fields", (NAME, ...))`` (a list holds those fields by position), and for a
    #: mapping with none of this model's fields ``("model", OTHER)`` (it is an ``OTHER``).
    text_shorthand: ClassVar[Mapping[type, Any]] = {}
    #: Translatable fields whose text, when not given, is another field's (``{"label": "id"}``).
    text_defaults: ClassVar[Mapping[str, str]] = {}

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        if not cls.header_synonyms:
            return
        changed = False
        for a, b in HEADER_SYNONYMS:
            for name, other in ((a, b), (b, a)):
                field = cls.model_fields.get(name)
                if field is not None and other not in cls.model_fields and field.alias is None and field.validation_alias is None:
                    field.validation_alias = AliasChoices(name, other)
                    changed = True
        if changed:
            cls.model_rebuild(force=True)


#: Pairs of param names that mean the same in every scene type with a header band (the scene
#: types grew up with both: ``bullets`` has a ``heading``, the charts a ``title``).
HEADER_SYNONYMS: tuple[tuple[str, str], ...] = (("heading", "title"), ("heading_size", "title_size"), ("heading_color", "title_color"))



_HEX = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$")


def _check_theme_color(value: str, info: ValidationInfo) -> str:
    if value.startswith("#"):
        if not _HEX.match(value):
            raise ValueError(f"invalid hex color {value!r} (use #RGB, #RRGGBB or #RRGGBBAA)")
        return value
    theme = (info.context or {}).get("theme")
    if theme is not None and value not in theme.colors:
        raise ValueError(f"unknown theme color '{value}'; known colors: {', '.join(sorted(theme.colors))}")
    return value


def _check_theme_size(value: str | float, info: ValidationInfo) -> str | float:
    if isinstance(value, str):
        theme = (info.context or {}).get("theme")
        if theme is not None and value not in theme.sizes:
            raise ValueError(f"unknown theme size '{value}'; known sizes: {', '.join(sorted(theme.sizes))}")
    elif value <= 0:
        raise ValueError("size must be positive")
    return value


def _check_icon_name(value: str, info: ValidationInfo) -> str:
    from vidgen.icons import NAME_PATTERN, active_icons, resolve_icon, unknown_icon_message

    if not NAME_PATTERN.match(value):
        raise ValueError(f"invalid icon name {value!r} (letters, digits, '-' and '_')")
    if (info.context or {}).get("theme") is not None:
        icons = active_icons()
        if resolve_icon(value, icons) is None:
            raise ValueError(unknown_icon_message(value, icons))
    return value


def _check_character_name(value: str, info: ValidationInfo) -> str:
    if (info.context or {}).get("theme") is not None:
        from vidgen.cartoon.cast import check_character_name

        check_character_name(value)
    return value


class ThemeToken(NamedTuple):
    """Marker in ``ThemeColor``/``ThemeSize``/``IconName`` annotations: names resolved in the
    project (``kind`` is ``"color"``, ``"size"`` or ``"icon"``)."""

    kind: str

    def __get_pydantic_json_schema__(self, core_schema: Any, handler: GetJsonSchemaHandler) -> dict[str, Any]:
        """Mark the field's JSON Schema with ``x-vidgen-theme: <kind>`` (see ``vidgen.schema``)."""
        schema = handler(core_schema)
        schema["x-vidgen-theme"] = self.kind
        return schema


#: A ``Params`` field holding a color: a theme token (``"primary"``) or ``#hex``. Tokens are
#: checked against the project's theme by ``vidgen validate`` and when the scene is built.
ThemeColor = Annotated[str, AfterValidator(_check_theme_color), ThemeToken("color")]
#: A ``Params`` field holding a font size: a theme token (``"body"``) or a number of points.
ThemeSize = Annotated[Union[str, float], AfterValidator(_check_theme_size), ThemeToken("size")]
#: A ``Params`` field holding an icon name (built-in or the project's ``assets/icons``); checked
#: against the available icons by ``vidgen validate`` and when the scene is built.
IconName = Annotated[str, AfterValidator(_check_icon_name), ThemeToken("icon")]
#: A ``Params`` / ``Options`` field naming a character of ``characters:``; checked against the
#: project's characters by ``vidgen validate`` and when the scene is built.
CharacterName = Annotated[str, Field(pattern=ID_PATTERN), AfterValidator(_check_character_name)]


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def one_or_many(item: Any) -> Any:
    """A ``Params`` field type for a list that may also be written as a single item
    (``highlight: Lint`` means ``[Lint]``); the validated value is always a list."""
    return Annotated[Union[list[item], item], AfterValidator(_as_list)]


class BeatTiming(NamedTuple):
    """When a beat was narrated, in seconds from the start of the scene (``end = start + d``), and
    where ``d`` came from (``source``): its MP3 or, without one, the word-count estimate."""

    beat_id: str
    start: float
    end: float
    text: str
    source: Literal["audio", "estimate"]


class PlayRecord(NamedTuple):
    """One ``self.play(...)`` (``self.wait`` included) as the scene ran it: scene times
    ``start``/``end`` (s), the beat being narrated (``None`` outside ``narrate``), the
    animations' names, whether it only waited, ``requested``: the run time the caller
    wanted when :meth:`NarratedScene.play_steps` had to shorten it to fit the beat, and whether
    it only took things away (fade-outs)."""

    start: float
    end: float
    beat: str | None
    animations: tuple[str, ...]
    wait: bool
    requested: float | None = None
    removes: bool = False


def _only_removes(item: Any) -> bool:
    """Whether an animation (every part of a group) takes its mobject off the screen."""
    inner = getattr(item, "animations", None)
    return all(map(_only_removes, inner)) if inner else isinstance(item, Animation) and item.is_remover()


def _animation_name(item: Any) -> str:
    """``FadeIn``, ``animate`` (``mobject.animate...``) or ``AnimationGroup(Write, FadeIn)``."""
    if isinstance(item, Animation):
        inner = getattr(item, "animations", None)
        name = type(item).__name__
        if inner:
            parts = list(dict.fromkeys(_animation_name(a) for a in inner))
            name += "(" + ", ".join(parts[:3]) + (", …" if len(parts) > 3 else "") + ")"
        return name
    if type(item).__name__ == "_AnimationBuilder":
        return "animate"
    return type(item).__name__


def add_narration(
    scene: MovingCameraScene, path: Path, shape: VoiceShape | None = None, staging: VoiceStaging | None = None, limit: float | None = None
) -> None:
    """Add a narration file to ``scene``'s sound at the current time, at the file's own level
    (``shape``: dipped under an overlapping line or cut by an interruption;
    ``staging``: panned and in a room, its tail faded out by ``limit`` seconds).

    The file is decoded here and handed to Manim as a 48 kHz stereo WAV: a mono MP3 (what TTS
    providers return) plays on both channels unchanged, like the sound effects.
    Given the MP3 itself, Manim's conversion upmixes it with libswresample's mono → stereo
    matrix, 3 dB quieter per channel than the file.
    """
    with tempfile.TemporaryDirectory(prefix="vidgen_voice_") as folder:
        wav = Path(folder) / "narration.wav"
        samples = stereo(decode_audio(path))
        samples = samples if shape is None else shape_voice(samples, RATE, shape)
        if staging is not None and not staging.plain:
            samples = stage_voice(samples, staging, None if limit is None else round(limit * RATE))
        write_wav(wav, samples)
        scene.add_sound(str(wav))


def _beats(k: int) -> str:
    return f"{k} beat" if k == 1 else f"{k} beats"


class NarratedScene(MovingCameraScene):
    """A Manim scene timed by narration.

    The camera can move (``self.camera.frame``, Manim's ``MovingCameraScene``; the ``zoom`` beat
    action uses it); it starts on the whole frame, so scenes that never move it render as with a
    static camera.

    Inside ``construct()``: ``self.spec`` (``SceneConfig``), ``self.params`` (validated
    ``Params`` instance, or a dict), ``self.beats``, ``self.theme``, ``self.project``.
    Subclasses may define ``class Params(SceneParams)`` to validate their params.

    ``audio=False`` renders without adding narration sounds; durations still come from the
    audio files, so timing is identical to a render with audio.

    ``capture`` (a :class:`~vidgen.capture.FrameCapture`, set by the worker for ``vidgen
    render --frames``) takes stills at the end of / during each beat; it only observes the
    frames written, so timing is unchanged. ``self.capture`` is ``None`` otherwise.

    If you override ``tear_down``, call ``super().tear_down()`` (it pads silent scenes to their
    ``duration``).
    """

    #: Whether the shared formatters (``format_value``, plot axes...) write the scene's numbers with
    #: the decimal and thousands marks of the video. ``False``: with English marks, for a scene
    #: that also writes numbers of its own the English way.
    local_numbers: ClassVar[bool] = True

    def __init__(
        self,
        spec: SceneConfig,
        project: Project | None = None,
        theme: Theme | None = None,
        *,
        audio: bool = True,
        capture: FrameCapture | None = None,
        **scene_kwargs: Any,
    ) -> None:
        self.spec = spec
        self.project = project if project is not None else runtime.current_project()
        if theme is None:
            active = runtime.has_context() and runtime.current_project() is self.project
            theme = runtime.current_theme() if active else Theme.for_format(self.project.config.theme, self.project.config.format)
        self.theme = theme
        runtime.set_active_scene(spec.id)
        # one colour per concept: text built from here on draws the terms
        set_active_terms(scene_terms(self.project.config, spec, theme))
        set_active_number_marks(video_marks(self.project.config) if self.local_numbers else ENGLISH_MARKS)
        self.params = type(self).parse_params(spec.params, scene_id=spec.id, theme=self.theme)
        self.outro = type(self).outro_seconds(spec.params)
        spec = with_auto_actions(spec, type(self).auto_actions(self.project, spec, self.params))
        self.spec = spec  # with the actions automatic directing adds
        problem = type(self).check_beat_count(len(spec.beats))
        if problem is not None:
            raise VidgenError(f"scene '{spec.id}': {problem}")
        self.beats: list[BeatConfig] = list(spec.beats)
        #: Whether steps are being put on screen without playing (:meth:`settle_steps`).
        self.settling = False
        self._targets: list[Target] = []
        self._rest: dict[int, tuple[float, float]] = {}  # full opacity of target parts (shared)
        uses = plan_actions(spec.type, type(self), spec, self.params, self.theme)
        self._actions = ActionRunner(self, uses) if uses else None
        self.audio_enabled = audio
        self.beat_log: list[BeatTiming] = []
        #: Every ``play``/``wait`` in order (:class:`PlayRecord`); read by ``vidgen lint``.
        self.play_log: list[PlayRecord] = []
        #: Seconds each narrated beat's body took (before the wait to ``d + pad``); more than
        #: ``d + pad`` means its animations overran the narration.
        self.beat_busy: dict[str, float] = {}
        #: Seconds a silent scene's code took before being held to its ``duration``.
        self.silent_busy: float | None = None
        self._durations: dict[str, float] = {}
        self._windows: SceneWindows | None = None
        self._has_beat_plan = False   # _distributed was asked: the beats' reveals are followed
        #: Scene time until which the voice of the last beat narrated is heard (it may sound on
        #: under the next beat), and the lip syncs left running meanwhile.
        self._voice_until = 0.0
        self._lingering: list[tuple[Any, Any, float]] = []   # character, track, when its voice ends
        self._current_beat: str | None = None
        self._beat_start = 0.0  # scene time the current beat's narration started
        self._requested: float | None = None
        #: Sound effects of the scene (:class:`~vidgen.sfx.SfxEvent`, scene times), in the order
        #: they were added; the worker stores them in the timings, the pipeline mixes them.
        self.sfx_log: list[SfxEvent] = []
        self._sounds: SoundLibrary | None = None
        self._camera_follow: Callable[[], float] | None = None  # the x the camera follows (follow_with_camera)
        self._camera_listeners: list[Callable[[], None]] = []
        #: The shot on screen (``shot:``) as the layout dump records it
        #: (``{kind, subjects, near}``), ``None`` outside shots; set by the ``shot`` action.
        self.camera_shot: dict[str, Any] | None = None
        #: The camera's view before the shots and what it followed then (``(width, centre),
        #: x_of``), where the camera goes back after them; set by the ``shot`` action.
        self.shot_home: tuple[tuple[float, Any], Callable[[], float] | None] | None = None
        #: Whether the scene renders at preview quality (set by the render worker); scenes may
        #: draw less then, e.g. fewer particles.
        self.is_preview = False
        #: Whether the scene renders as a draft (its project's ``draft``): scenes
        #: leave out what only decorates (idle motion, wind, shadows, motion effects, particles,
        #: the light's grade...), never a timing, a position, an action or the lip sync.
        self.is_draft = bool(getattr(self.project, "draft", False))
        #: Guide passes asked for by ``vidgen render --guide-passes`` (set by the render worker;
        #: a ``3d`` scene draws them) and those the scene drew (recorded in
        #: its timings, so a later run knows whether its render has them).
        self.guide_passes: tuple[str, ...] = ()
        self.guide_passes_made: tuple[str, ...] = ()
        #: How many browsers may draw a ``web`` scene with ``split: true`` (set by the render worker).
        self.browsers = 1
        super().__init__(**scene_kwargs)
        #: The scene's backdrop when it moves (a clip, or a picture with ``motion: drift``), or ``None``.
        self.backdrop_layer: BackdropLayer | None = None
        self._draw_backdrop()
        install_cropped_drawing(self.renderer.camera, see_through=self.backdrop_layer is not None)
        self.capture = capture
        if capture is not None:
            capture.attach(self)
            if spec.silent:
                length = max((spec.duration or 0.0) - self.outro, 1 / config.frame_rate)
                capture.begin_segment(None, round(length * config.frame_rate), include_end=True)
        #: The planned transitions into and out of this scene, ``None`` when the
        #: video has none (the out one also for the last scene).
        self.transition_in: TransitionSlot | None = None
        self.transition_out: TransitionSlot | None = None
        self._video_plan: VideoPlan | None = None
        if has_transitions(self.project.config):
            self._video_plan = VideoPlan(self.project, int(config.frame_rate))
            i = self._video_plan.index(spec.id)
            self.transition_in = self._video_plan.transition(i)
            if i + 1 < len(self.project.config.scenes):
                self.transition_out = self._video_plan.transition(i + 1)
        #: Continuity: what the next scene carries out of this one (kept on
        #: screen in the fade-out, recorded at the end into :attr:`carry_state`), and the
        #: record of the scene before for this scene's own ``carry`` (:attr:`carried_in`, set
        #: by the worker before rendering).
        self.carry_out: list[str] = [e.source for e in carry.carried_out(self.project.config, spec.id)]
        self.carry_state: dict[str, list[dict[str, Any]]] | None = None
        self.carried_in: dict[str, list[dict[str, Any]]] | None = None
        self._carried: dict[str, Mobject] = {}  # destination name -> copy waiting to move there
        #: The video's overlays drawn on this scene, or ``None`` without any.
        self.overlay_layer: OverlayLayer | None = None
        self._reserved: list[regions.Region] = []
        self.overlay_head = 0
        overlays, following = self._build_overlays()
        if overlays or following:
            slot = self._video_plan.scene(spec.id) if self._video_plan is not None else None
            if slot is None:
                self.overlay_layer = OverlayLayer(self, overlays)
            else:
                self.overlay_layer = OverlayLayer(self, overlays, following, start=slot.start, cut=slot.cut)
            self.overlay_layer.attach()  # after the capture: stills and the layout dump see overlays
            #: frames at the start that a push / wipe moves: drawn without overlays when the
            #: worker asks for them as a separate clip
            self.overlay_head = self.transition_in.overlap if self._moving_in() else 0
            for overlay, mob in zip(self.overlay_layer.overlays, self.overlay_layer.mobjects):
                box = mobject_region(mob) if overlay.reserves and mob is not None else None
                if box is not None:
                    self._reserved.append(box)
        #: Generated video takes laid over their beats, under the overlays,
        #: or ``None`` without any.
        self.generated_layer: GeneratedLayer | None = None
        self._attach_generated()
        #: The cartoon host beside the content (``host:``), or ``None``.
        self.host: Any = None
        self._host_stays = False  # it stands on in the next scene, so it stays in the fade-out
        self._build_host()
        self._apply_drawing_style()   # after the overlays, before the colour fade: its texture lies between
        self._attach_color_fade()
        if self.backdrop_layer is not None:
            self.backdrop_layer.attach()   # last, so that all the others get whole pictures
        if self.entrance_sfx is not None and self.project.config.sfx.auto:
            sound, gain = self.entrance_sfx
            self.sfx(sound, 0.0, gain=gain)
        for k, cue in enumerate(spec.sfx):
            params = cue.params.model_dump(exclude_none=True)
            room = cue_room(self.project.config, spec, cue.room)
            for (at, given), pan in zip(repeated(cue.sound, cue.at, cue.repeat, cue.every, params), cue.pans):
                self._add_sfx(cue.sound, at, cue.gain, pan, cue.align, given, f"sfx[{k}]", room=room)

    def _build_overlays(self) -> tuple[list[Overlay], list[Overlay]]:
        """The overlays of the project drawn on this scene (none without an ``overlays:``) and,
        when a crossfade overlaps its end with the next scene, the next scene's (drawn from that
        scene's start on, so both scenes show the same overlays while they blend) but for those
        that cover the frame, which come in with that scene's picture. A push or
        wipe overlapping its end gets none there: the next scene's render draws them once over
        the moving pictures."""
        cfg = self.project.config
        if not draws_overlays(cfg):
            return [], []
        plan = self._video_plan or VideoPlan(self.project, int(config.frame_rate))
        own = scene_overlays(self.project, self.spec, self.theme, plan)
        following: list[Overlay] = []
        out = self.transition_out
        if out is not None and out.overlap and out.type not in DIRECTED_TRANSITIONS:
            after = cfg.scenes[plan.index(self.spec.id) + 1]
            following = [overlay for overlay in scene_overlays(self.project, after, self.theme, plan) if not overlay.covers_frame]
        return own, following

    #: Whether the video's ``host:`` is drawn on scenes of this type; ``stage`` and
    #: ``card`` draw characters or a full-frame design themselves and set it to ``False``.
    takes_host: ClassVar[bool] = True
    #: Whether the video's ``drawing:`` style draws every stroke of scenes of this
    #: type and lays its texture over them; ``stage`` sets it. On other scenes it draws the host only.
    uses_drawing_style: ClassVar[bool] = False
    #: Whether scenes of this type are drawn by a web page in headless Chromium:
    #: ``web`` and ``3d`` set it, so do their subclasses (``space``); ``vidgen gallery`` puts such
    #: types in its web gallery (``docs/gallery/web``).
    drawn_in_browser: ClassVar[bool] = False

    #: The params whose texts draw ``$formula$``, `` `code` `` and ``**bold**`` (``fit_text(...,
    #: rich=True)``): in the others ``vidgen validate`` warns of such marks.
    inline_marks: ClassVar[tuple[str, ...]] = ()

    #: Whether the beats of this type take ``reveals: N``: a type that shows its steps with
    #: :meth:`reveal` or :meth:`step_plan` does; one that decides itself what each beat shows sets
    #: it to ``False``, and ``vidgen validate`` then refuses the key.
    takes_reveals: ClassVar[bool] = True

    @classmethod
    def takes_backdrop(cls, params: Any) -> bool:
        """Whether a picture (``backdrop:``) is drawn behind a scene with the validated ``params``.
        A type that covers the whole frame, always or with some params, returns ``False`` then."""
        return True

    def _draw_backdrop(self) -> None:
        """Make the scene's backdrop, if any, the background the camera starts every frame from:
        no camera move or fade-out touches it. One that moves gets :attr:`backdrop_layer` and a
        transparent background, but in a draft it is its first picture."""
        backdrop = scene_backdrop(self.project.config, self.spec)
        if backdrop is None or not type(self).takes_backdrop(self.params):
            return
        path, background, size = self.project.asset(backdrop.path), self.theme.background, (config.pixel_width, config.pixel_height)
        if not backdrop.moves or (self.is_draft and not backdrop.is_clip):
            self.renderer.camera.set_background(backdrop_pixels(backdrop, path, background, *size))
            return
        if backdrop.is_clip:
            picture = LoopingClip(path, backdrop, background, size)
            if self.is_draft:
                self.renderer.camera.set_background(picture.at(0.0))
                picture.close()
                return
        else:
            plan = VideoPlan(self.project, int(config.frame_rate))
            picture = DriftingPicture(path, backdrop, background, size, plan.scene_duration(plan.index(self.spec.id)))
        self.backdrop_layer = BackdropLayer(self, picture, config.frame_rate)

    def drawing_settings(self) -> list[Any]:
        """The ``drawing:`` settings of this scene, later ones winning key by key: the video's
        (``stage`` adds its own ``drawing`` param)."""
        return [self.project.config.drawing]

    def _attach_generated(self) -> None:
        """Lay the picked takes of the scene's generated shots into its frames (inside the
        overlay layer: overlays and captions are drawn over them)."""
        from vidgen.videogen.compose import scene_placements

        placements = scene_placements(self.project, self.spec.id)
        if placements:
            self.generated_layer = GeneratedLayer(self, placements)
            self.generated_layer.attach()

    def _apply_drawing_style(self) -> None:
        """Resolve the scene's :attr:`drawing` style and install it on the camera and the renderer
        (nothing for a plain style; a draft's without shading or texture)."""
        from vidgen.cartoon.drawing_style import attach_texture, mark_outlined, mark_shaded, resolve_drawing, style_camera

        style = resolve_drawing(*self.drawing_settings())
        #: How the scene's cartoon is drawn.
        self.drawing = style.for_draft() if self.is_draft else style
        if self.drawing.is_plain:
            return
        if self.uses_drawing_style:
            style_camera(self.renderer.camera, self.drawing, every_stroke=True)
            if self.drawing.texture != "none":
                attach_texture(self.renderer, self.drawing)
        elif self.host is not None:
            mark_outlined(self.host)
            if self.drawing.shading == "soft":
                mark_shaded(self.host.character)
            style_camera(self.renderer.camera, self.drawing, every_stroke=False)

    def _build_host(self) -> None:
        """Build the scene's host (:attr:`host`) in the safe area left by the overlays and
        reserve its column or band, so the scene lays out its content beside it."""
        if not self.takes_host:
            return
        cfg = self.project.config
        try:
            setting = scene_host(cfg, self.spec)
        except ValueError as exc:
            raise VidgenError(f"scene '{self.spec.id}': {exc}") from None
        if setting is None:
            return
        from vidgen import registry
        from vidgen.cartoon.host_drawing import build_host

        area = self.safe_area
        self.host = build_host(
            setting, find_character(cfg, setting.character), theme=self.theme, area=(area.x0, area.y0, area.x1, area.y1),
            frame_width=self.frame_width, frame_height=self.frame_height, root=self.project.root, motion=cfg.cartoon_motion,
            arms=cfg.cartoon_arms,
        )
        if self.is_draft:   # no breathing, swaying or blinking
            self.host.character.stop_idle()
        self._reserved.append(regions.Region(*self.host.layout.reserve))

        def takes_host(kind: str) -> bool:
            entry = registry.find(kind)
            return entry is None or entry.cls.takes_host

        index = next(i for i, s in enumerate(cfg.scenes) if s.id == self.spec.id)
        self._host_stays = host_continues(cfg, index, takes_host)

    def _host_speak(self, beat: BeatConfig) -> Any:
        """Make the host lip-sync ``beat`` when its voice moves the host's mouth (``speaks``);
        the track it plays, or ``None``. Called inside :meth:`narrate`."""
        if self.host is None or not host_speaks(self.project.config, self.host.config, beat_voice(self.spec, beat)):
            return None
        self.speak(self.host.character)
        return self.host.character.lip_sync_track

    def _park_host(self) -> None:
        """Start the host off screen (a ``host_enter`` brings it in): beyond the
        frame's edge on its side, its floor line hidden. Its room stays reserved."""
        from vidgen.cartoon.acting import offstage_x

        host = self.host
        figure = host.character
        x = offstage_x(host.side, -self.frame_width / 2, self.frame_width / 2, host.half_reach)
        figure.shift([x - float(figure.feet()[0]), 0.0, 0.0])
        if host.floor is not None:
            host.floor.set_stroke(opacity=0.0)
        host.present = False

    def _moving_in(self) -> bool:
        """Whether a push or wipe leads into this scene (its first frames move)."""
        t = self.transition_in
        return t is not None and t.type in DIRECTED_TRANSITIONS and t.overlap > 0

    def end_fade(self) -> tuple[str, float] | None:
        """The colour and seconds this scene's own last frames fade to, when no transition out of
        it passes through a colour (``None``: none; a scene type with such a param overrides it)."""
        return None

    def _attach_color_fade(self) -> None:
        """Fade the first / last frames from / to a colour for ``fade_color`` transitions,
        or open / close them with an iris; else the scene's own :meth:`end_fade`."""
        t_in, t_out = self.transition_in, self.transition_out
        frames_in = t_in.fade_in if t_in is not None else 0
        frames_out = t_out.fade_out if t_out is not None else 0
        color_out = resolve_color(t_out.color, self.theme, t_out.type) if frames_out and t_out is not None else None
        own = self.end_fade() if not frames_out else None
        if not (frames_in or frames_out or own):
            return
        plan = self._video_plan or VideoPlan(self.project, int(config.frame_rate))
        if own is not None:
            color_out, frames_out = own[0], max(1, round(own[1] * config.frame_rate))
        i = plan.index(self.spec.id)
        fade = ColorFade(
            resolve_color(t_in.color, self.theme, t_in.type) if frames_in and t_in is not None else None,
            frames_in,
            color_out,
            frames_out,
            round(plan.scene_duration(i) * config.frame_rate),
            iris_in=self._iris_point(effective(self.project.config, i), own=True) if frames_in else None,
            iris_out=self._iris_point(effective(self.project.config, i + 1), own=False) if frames_out and own is None else None,
        )
        fade.attach(self.renderer)  # outermost: overlays are drawn over the faded picture
        if self.overlay_layer is not None:
            self.overlay_layer.fade = fade

    def _iris_point(self, transition: TransitionConfig, *, own: bool) -> Callable[[int, int], IrisPoint] | None:
        """Where an iris into (``own``) or out of this scene opens / closes, as a callable of
        the frame's pixel size: its ``character``'s head or its ``at`` point when the iris
        targets this scene (iris_in into it, iris_out out of it), else the frame's centre;
        ``None`` for a fade_color."""
        if transition.type not in IRIS_TRANSITIONS:
            return None
        targeted = (transition.type == "iris_in") == own
        name = transition.character if targeted else None
        at = transition.at if targeted and transition.at is not None else (0.5, 0.5)
        def point(width: int, height: int) -> IrisPoint:
            if name is None:
                return IrisPoint(at[0] * width, at[1] * height)
            figure = getattr(self, "cast", {}).get(name)   # looked up per frame: the cast is built in construct()
            if figure is None:
                raise VidgenError(f"scene '{self.spec.id}': the {transition.type} names '{name}', who is not on its stage")
            frame = self.camera.frame
            left, bottom, right, top = head_box(figure)
            scale = width / frame.width
            cx, cy = frame.get_center()[:2]
            x = width / 2 + ((left + right) / 2 - cx) * scale
            y = height / 2 - ((bottom + top) / 2 - cy) * scale
            return IrisPoint(x, y, IRIS_HEAD_SCALE * math.hypot(right - left, top - bottom) / 2 * scale)

        return point

    # ----- params ----------------------------------------------------------------------------

    @classmethod
    def params_model(cls) -> type[SceneParams] | None:
        """The ``Params`` model of this class (inherited ones count), or ``None``."""
        model = getattr(cls, "Params", None)
        return model if isinstance(model, type) and issubclass(model, SceneParams) else None

    @classmethod
    def validate_params(cls, params: Mapping[str, Any], theme: Theme | None = None) -> SceneParams | dict[str, Any]:
        """Validate raw params; raises ``pydantic.ValidationError``. No Manim setup needed.

        With ``theme``, :data:`ThemeColor` / :data:`ThemeSize` fields must name tokens that exist
        in it (it is passed to validators as ``info.context["theme"]``) and :data:`IconName`
        fields icons of the active project (or built-ins).
        """
        model = cls.params_model()
        if model is None:
            return dict(params)
        return model.model_validate(dict(params), context={"theme": theme})

    @classmethod
    def parse_params(
        cls, params: Mapping[str, Any], scene_id: str = "?", theme: Theme | None = None
    ) -> SceneParams | dict[str, Any]:
        """Like :meth:`validate_params` but raises a readable :class:`VidgenError`."""
        try:
            return cls.validate_params(params, theme)
        except ValidationError as exc:
            lines = validation_error_lines(exc, ("params",), cls.params_model())
            raise VidgenError("\n".join([f"scene '{scene_id}': invalid params", *(f"  {x}" for x in lines)])) from None

    @classmethod
    def validate_project(cls, params: Any, project: Project) -> list[str]:
        """Project-aware checks run by ``vidgen validate`` after params validated (no Manim setup).

        Override to check things a ``Params`` model cannot see, e.g. that an asset file exists.
        ``params`` is the validated ``Params`` instance (or dict). Return one message per
        problem, starting with the param name (``"path: file not found: assets/x.png"``); an
        empty list means no problems. Use the logger for warnings. Call ``super()`` to keep the
        checks of a parent class.
        """
        return []

    @classmethod
    def action_sequence_problems(cls, spec: SceneConfig, params: Any, uses: list[ActionUse]) -> list[tuple[str, str]]:
        """Problems of the scene's valid action ``uses`` taken in order (``stage``: a prop picked
        up by someone who stands too far from it, a prop given to someone not next to the giver),
        as ``(location, message)`` relative to the scene (``beats[1].actions[0].to``); reported by
        ``vidgen validate`` and before a render. ``params`` are validated; the active project, if
        any, is :func:`~vidgen.runtime.current_project`. Default: none."""
        return []

    @classmethod
    def auto_actions(cls, project: Project, spec: SceneConfig, params: Any) -> list[DirectedBeat]:
        """The actions automatic directing adds to the beats of ``spec`` (validated ``params``),
        appended after each beat's own before the scene plans its actions.
        Default: the host's (looks, points and reactions with ``auto_direct`` when the scene has
        a host; ``stage``: its characters' looks, reactions, gestures...). Pure for a
        given project: ``vidgen direct`` and the storyboard call it without rendering."""
        return host_directions(project, spec, cls, params)

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """What each step of the scene's own reveal (the steps it passes to :meth:`reveal`) shows,
        for host directing: the target it shows or marks and whether it shows a
        rise, a fall or an error; the steps :meth:`reveal` gets as ``closing`` are marked
        ``closing=True``. ``params`` are validated. Default: none (the host then only
        looks at written highlights)."""
        return []

    #: How many beats the scene type narrates: ``None`` (any number, the default), an ``int``
    #: (exactly that many) or ``(min, max)`` (``max`` may be ``None``). Checked by
    #: ``vidgen validate`` and when the scene is built; set it on types that narrate fixed
    #: beat indices (``self.narrate(0)``, ``self.narrate(1)``...).
    beat_count: int | tuple[int, int | None] | None = None

    @classmethod
    def beat_count_text(cls) -> str | None:
        """:attr:`beat_count` in words (``"exactly 2 beats"``, ``"at least 1 beat"``,
        ``"2 to 4 beats"``), or ``None`` when any number of beats is accepted."""
        spec = cls.beat_count
        if spec is None:
            return None
        lo, hi = (spec, spec) if isinstance(spec, int) else spec
        if lo == hi:
            return f"exactly {_beats(lo)}"
        if hi is None:
            return f"at least {_beats(lo)}"
        return f"{lo} to {hi} beats"

    @classmethod
    def check_beat_count(cls, n: int) -> str | None:
        """Why ``n`` beats do not fit :attr:`beat_count` (``"needs exactly 2 beats, got 3"``),
        or ``None`` when they do."""
        spec = cls.beat_count
        if spec is None:
            return None
        lo, hi = (spec, spec) if isinstance(spec, int) else spec
        if lo <= n and (hi is None or n <= hi):
            return None
        return f"needs {cls.beat_count_text()}, got {n}"

    # ----- beats and timing ------------------------------------------------------------------

    @property
    def pad(self) -> float:
        """Silence after each beat (``narration.pad``)."""
        return self.project.config.narration.pad

    def beat(self, beat: str | int | BeatConfig) -> BeatConfig:
        """Resolve a beat id, 0-based index or ``BeatConfig`` to this scene's ``BeatConfig``."""
        if isinstance(beat, BeatConfig):
            return beat
        if isinstance(beat, int) and not isinstance(beat, bool):
            if not 0 <= beat < len(self.beats):
                raise VidgenError(
                    f"scene '{self.spec.id}': beat index {beat} out of range (it has {len(self.beats)} beats)"
                )
            return self.beats[beat]
        for candidate in self.beats:
            if candidate.id == beat:
                return candidate
        known = ", ".join(b.id for b in self.beats) or "none"
        raise VidgenError(f"scene '{self.spec.id}': unknown beat {beat!r} (beats: {known})")

    def beat_audio(self, beat: str | int | BeatConfig) -> Path | None:
        """The beat's MP3 as it plays (``project.narration_mp3``), or ``None`` if it does not exist."""
        path = self.project.narration_mp3(self.beat(beat).id)
        return path if path.is_file() else None

    def beat_duration(self, beat: str | int | BeatConfig) -> float:
        """Audio length of the beat, or the word-count estimate when it has no audio."""
        b = self.beat(beat)
        if b.id not in self._durations:
            path = self.beat_audio(b)
            if path is not None:
                self._durations[b.id] = audio_duration(path)
            else:
                self._durations[b.id] = b.estimated_duration(self.project.config.narration.words_per_second)
        return self._durations[b.id]

    def beat_window(self, beat: str | int | BeatConfig) -> BeatWindow:
        """How long the beat lasts on the scene's clock: the seconds its
        own animations get (``body``, what :meth:`narrate` yields), until the next beat starts
        (``window``), how long its voice is heard (``heard``) and how it is mixed (``shape``).
        Without ``overlap`` / ``interrupt`` on the next beat: ``d``, ``d + pad``, ``d``, as is
        (``d`` without the MP3's trailing silence with ``narration.pad_from: speech``)."""
        ids = [x.id for x in self.beats]
        return self._timed_beats().windows[ids.index(self.beat(beat).id)]

    def _timed_beats(self) -> SceneWindows:
        if self._windows is None:
            self._windows = scene_windows(self.project, self.spec, self.beat_duration, config.frame_rate)
        return self._windows

    @property
    def beats_lead(self) -> float:
        """Seconds from the scene's start to its first beat (that beat's ``start:``, else 0)."""
        return self._timed_beats().lead

    def beat_starts(self) -> list[float]:
        """Seconds from the scene's start to the start of each beat, then to the end of
        the last (its pad or ``pause:`` included), in whole frames as :meth:`narrate` plays them."""
        fps = config.frame_rate
        frames = [round(self.beats_lead * fps)]
        for b in self.beats:
            frames.append(frames[-1] + round(self.beat_window(b).window * fps))
        return [frame / fps for frame in frames]

    def beat_visemes(self, beat: str | int | BeatConfig) -> VisemeTrack:
        """The beat's viseme track over its :meth:`beat_duration`, for
        :meth:`~vidgen.cartoon.character.Character.lip_sync` (stored by ``vidgen tts``, else
        built from the spoken text); cut where the next beat interrupts it."""
        b = self.beat(beat)
        track = beat_visemes(self.project, b.id, self.beat_duration(b))
        cut = self.beat_window(b).shape.cut
        return track if cut is None else track.until(cut)

    @property
    def current_beat(self) -> BeatConfig | None:
        """The beat being narrated now (inside :meth:`narrate`), else ``None``."""
        return self.beat(self._current_beat) if self._current_beat is not None else None

    def beat_clock(self) -> Callable[[], float]:
        """A clock for :meth:`Character.lip_sync <vidgen.cartoon.character.Character.lip_sync>`:
        called, it gives the seconds since the current beat's narration (its audio) started, from
        the scene's time, so it keeps counting while animations pause the character's updaters.
        Call it inside :meth:`narrate`."""
        start = self._beat_start
        return lambda: float(self.renderer.time) - start

    def speak(self, character: Any) -> None:
        """Make ``character``'s mouth follow the current beat's viseme track (:meth:`beat_visemes`),
        timed from the beat's start (:meth:`beat_clock`); ``character.stop_lip_sync()`` ends it.
        Call it inside :meth:`narrate`."""
        beat = self.current_beat
        if beat is None:
            raise VidgenError(f"scene '{self.spec.id}': speak() is called outside a beat")
        character.lip_sync(self.beat_visemes(beat), clock=self.beat_clock())

    def end_lip_sync(self, character: Any, track: Any) -> None:
        """End ``character``'s lip sync of ``track`` (the one a beat started; a later one is
        left alone): now, or, while that beat's voice still sounds under the next beat (an
        ``overlap``), at the end of the first beat that voice does not outlast."""
        if character.lip_sync_track is not track:
            return
        if float(self.renderer.time) < self._voice_until - 1e-6:
            self._lingering.append((character, track, self._voice_until))
        else:
            character.stop_lip_sync()

    def _stop_lingering(self, until: float = math.inf) -> None:
        """End the lip syncs left running whose voice is over at scene time ``until``."""
        for character, track, end in self._lingering:
            if end <= until + 1e-6 and character.lip_sync_track is track:
                character.stop_lip_sync()
        self._lingering = [entry for entry in self._lingering if entry[2] > until + 1e-6]

    def speaker_pan(self, beat: BeatConfig) -> float | None:
        """Where ``beat``'s speaker is as its line starts, as a pan (-1 left to 1 right of the
        frame), for ``audio.follow_stage``; ``None``: this scene does not know
        (a stage scene does: its speaking characters)."""
        return None

    def beat_action_names(self, beat: str | int | BeatConfig) -> list[str]:
        """The action types the beat's ``actions`` use (validated), in order."""
        b = self.beat(beat)
        return [u.kind.name for u in self._actions.uses if u.beat == b.id] if self._actions is not None else []

    def beat_time_left(self, next_action: bool = False) -> float | None:
        """Seconds left in the beat being narrated for an action starting now (a ``grow`` over
        the rest of its beat; with ``next_action``, until the beat's next action is due), or
        ``None`` outside a beat or without actions."""
        if self._actions is None or self._current_beat is None:
            return None
        return self._actions.time_left(next_action)

    def _add_beat_actions(self, actions: Mapping[str, Sequence[ActionConfig]]) -> None:
        """Play ``actions`` (by the id of their beat) with the beats' written ones: those the scene
        times itself (``text_card``'s key words). Call it before the first beat, with ``at`` as a fraction."""
        beats = [b.model_copy(update={"actions": list(actions.get(b.id, ())), "shot": None}) for b in self.beats]
        spec = self.spec.model_copy(update={"beats": beats})
        added = plan_actions(spec.type, type(self), spec, self.params, self.theme)
        if added:
            self._actions = ActionRunner(self, [*(self._actions.uses if self._actions is not None else []), *added])

    def action_uses(self, name: str) -> list[Any]:
        """The scene's validated uses of action type ``name``, in beat order: :class:`Action`
        objects with their ``options`` and ``config`` (e.g. a ``stage`` keeps the characters an
        ``enter`` brings in off stage until then)."""
        return [u.action for u in self._actions.uses if u.kind.name == name] if self._actions is not None else []

    def action_times(self, name: str, start: float | None = None) -> list[tuple[Any, float, float]]:
        """When each use of action type ``name`` falls due, the beats narrated one after another
        from scene time ``start`` (default: now, before the first beat): ``(action, due time,
        end of its beat)`` in seconds of the scene's clock, counted in whole frames as
        :meth:`narrate` and the action runner count them (an ``orbit`` scene times its clock to
        its ``burn`` words)."""
        if self._actions is None or not self.beats:
            return []
        fps = config.frame_rate
        begin = round((float(self.renderer.time) if start is None else start) * fps)
        frames = [round(seconds * fps) for seconds in self.beat_starts()]
        late = max(begin - frames[0], 0)   # the scene is already past its first beat's planned start
        starts = {b.id: (frame + late, self.beat_window(b)) for b, frame in zip(self.beats, frames)}
        out = []
        for u in self._actions.uses:
            if u.kind.name == name and u.beat in starts:
                first, window = starts[u.beat]
                out.append((u.action, (first + round(u.config.at * window.body * fps)) / fps, (first + round(window.window * fps)) / fps))
        return out

    @contextmanager
    def narrate(self, beat: str | int | BeatConfig) -> Iterator[float]:
        """Narrate one beat: ``with self.narrate(0) as d: ...``.

        Starts the beat's audio now (unless ``audio=False``), yields its duration ``d`` and on
        exit waits until ``d + pad`` seconds have passed since entering. Records a
        :class:`BeatTiming` in ``self.beat_log``. When the next beat overlaps or interrupts this
        one it yields and waits the time until the next beat starts instead
        (:meth:`beat_window`), and the voice is dipped or cut there. The first beat waits for its ``start:``.
        """
        b = self.beat(beat)
        if any(entry.beat_id == b.id for entry in self.beat_log):
            raise VidgenError(f"scene '{self.spec.id}': beat '{b.id}' is narrated twice")
        d = self.beat_duration(b)
        window = self.beat_window(b)
        path = self.beat_audio(b)
        if b.id == self.beats[0].id and self.beats_lead > 0:
            self.wait_seconds(self.beats_lead - float(self.renderer.time))
        if path is not None and self.audio_enabled:
            cfg = self.project.config
            staging = beat_staging(cfg, self.spec, b, self.speaker_pan(b) if cfg.audio.follow_stage else None)
            last = b.id == self.beats[-1].id
            add_narration(self, path, None if window.shape.plain else window.shape, staging, window.window if last else None)
        start = float(self.renderer.time)
        if self.capture is not None:
            self.capture.begin_segment(b.id, round(window.window * config.frame_rate), include_end=False)
        self._current_beat = b.id
        self._beat_start = start
        host_track = self._host_speak(b)
        if b.sting is not None:
            at = b.sting.placed_at
            if at in ("start", "end"):
                self.sting(b.sting, start + (window.heard if at == "end" else 0.0))
            else:   # on a word the line says, or at a fraction of it
                from vidgen.sound_design import word_offset

                self.sting(b.sting, start + word_offset(self.project, b, at))
        for span in beat_sound_spans(self.project, b, d):
            cut = window.shape.cut
            if span.generated and (cut is None or span.start < cut):   # a breath the TTS cannot say, in the silence before / after the line
                sound = VOICE_SOUNDS[span.kind].sfx or ""
                self._add_sfx(sound, max(start + span.start, 0.0), SOUND_GAIN_DB, 0.0, "start", {}, "voice sound")
        if self._actions is not None:
            self._actions.start_beat(b.id, window.body, window.rest)
        try:
            yield window.body
            self.beat_busy[b.id] = float(self.renderer.time) - start
            # to the beat's planned frame: whole frames of the window, as the video plan counts them
            # (rounding the time left instead disagreed with the plan by a frame on a half frame)
            fps = config.frame_rate
            self.wait_seconds((round(window.window * fps) - round((self.renderer.time - start) * fps)) / fps)
            if self._actions is not None:
                self._actions.end_beat()
        finally:
            self._current_beat = None
        self._stop_lingering(float(self.renderer.time))
        self._voice_until = start + window.heard
        if host_track is not None:
            self.end_lip_sync(self.host.character, host_track)
        self.beat_log.append(BeatTiming(b.id, start, start + window.heard, b.text, "estimate" if path is None else "audio"))
        if self.capture is not None:
            self.capture.end_segment(b.id)

    def narrate_all(self) -> Iterator[tuple[BeatConfig, float]]:
        """Narrate every beat in order: ``for beat, d in self.narrate_all(): ...``."""
        for i, beat in enumerate(self.beats):
            with self.narrate(i) as d:
                yield beat, d

    #: Seconds of fade-out added by :meth:`finish` (built-in scenes use 0.5). A scene whose params
    #: change it overrides :meth:`outro_seconds`; the instance then holds that scene's value.
    outro: float = 0.0

    @classmethod
    def outro_seconds(cls, params: Mapping[str, Any]) -> float:
        """Seconds of fade-out of a scene with these raw ``params`` (default: :attr:`outro`)."""
        return float(cls.outro)

    def timeline(self) -> Iterator[tuple[int, float]]:
        """Like :meth:`narrate_all` but yields ``(index, d)`` and also works for silent scenes.

        A silent scene yields one step ``(0, duration - outro)`` and holds until that time has
        passed, so the same ``construct`` code serves narrated and silent scenes; call
        :meth:`finish` afterwards to fade out within the scene's duration.
        """
        if self.beats:
            for i in range(len(self.beats)):
                with self.narrate(i) as d:
                    yield i, d
            return
        start = float(self.renderer.time)
        d = max((self.spec.duration or 0.0) - self.outro, 1 / config.frame_rate)
        yield 0, d
        # whole frames, rounded as the plan rounds them (rounding the remainder instead can lose
        # a frame when d is a half frame)
        fps = config.frame_rate
        self.wait_seconds((round(d * fps) - round((self.renderer.time - start) * fps)) / fps)

    def reveal(
        self,
        steps: Sequence[Animation | Sequence[Animation] | Callable[[], Any]],
        fraction: float = 0.7,
        cap: float | Sequence[float] = STEP_CAP,
        closing: int = 0,
        intro: Animation | Sequence[Animation] | Callable[[], Any] | None = None,
    ) -> None:
        """Narrate the whole scene, revealing ``steps`` beat by beat.

        Steps are assigned to beats with :func:`~vidgen.layout.distribute` (step ``i`` at beat
        ``i``; more steps than beats are spread evenly; extra beats hold) and each beat's steps
        are played with :meth:`play_steps`. ``closing``: how many of the last steps close the
        scene (a highlight, a verdict) instead of showing a new item; when every item has a
        beat, they push none off it. ``intro``: a step played before the first beat's (the picture
        the steps mark). ``cap``: as for :meth:`play_steps`; with one per step the intro has
        :data:`STEP_CAP`. Works for silent scenes (one step slot). In a cut each kept beat plays its
        own steps of the full video, the earlier ones already on screen (:meth:`step_plan`). A
        first beat whose ``reveals:`` leaves it no step brings in the scene's heading or title.
        Does not fade out: call :meth:`finish` afterwards.
        """
        plan = self._distributed(len(steps), closing)
        is_lead_in = intro is None and self.spec.full_reveals is not None and not plan[0]
        if is_lead_in:
            intro = self._lead_in()
        if intro is not None:
            steps = [intro, *steps]
            cap = cap if isinstance(cap, (int, float)) else [STEP_CAP, *cap]
            plan = [[k + 1 for k in beat] for beat in plan]
            plan[0].insert(0, 0)
        kept = self.kept_plan(plan)
        for i, d in self.timeline():
            self.settle_steps([steps[k] for k in kept[i].settled])
            if not isinstance(cap, (int, float)):
                step_cap = [cap[k] for k in kept[i].own]
            else:
                step_cap = min(cap, LEAD_IN_CAP) if is_lead_in and self.beat_place(i) == 0 else cap
            self.play_steps(d, [steps[k] for k in kept[i].own], fraction=fraction, cap=step_cap)

    def _lead_in(self) -> Callable[[], list[Animation]] | None:
        """What a first beat without a reveal step plays: the entrance of the scene's heading or
        title. Without one, ``None`` and a warning, unless a ``reveal`` action of the beat shows
        something or a cut leaves the beat out."""
        header = next((t for t in self.targets if not {"heading", "title"}.isdisjoint(t.names)), None)
        if header is not None:
            return lambda: self.entrance(header)
        first = next((i for i in range(len(self.beats)) if self.beat_place(i) == 0), None)
        if first is not None and "reveal" not in self.beat_action_names(first):
            log.warning(
                "scene '%s': beat '%s' shows nothing of the scene: its reveals leave it no reveal step and the scene has no heading or title",
                self.spec.id, self.beats[first].id,
            )
        return None

    # ----- beats of a cut ----------------------------------------------------------------------

    @property
    def full_beats(self) -> int:
        """How many beats the scene has in the full video; more than ``self.beats`` in a cut that
        leaves some out. Assign steps to beats with this number, then :meth:`kept_plan`."""
        return self.spec.full_beats

    def beat_place(self, index: int) -> int:
        """The place (0-based) of beat ``index`` in the full video; ``index`` itself without a cut."""
        places = self.spec.cut_places
        return index if places is None else places.kept[index]

    def kept_plan(self, plan: Sequence[Sequence[Any]]) -> list[BeatSteps]:
        """What each beat of :meth:`timeline` shows of a ``plan`` over :attr:`full_beats` (the steps
        of each beat): its ``own`` steps to play, after the ``settled`` ones (:meth:`settle_steps`)
        that beats left out by a cut show in the full video."""
        places = self.spec.cut_places
        return kept_steps(plan, range(len(plan)) if places is None else places.kept)

    def step_plan(self, n_steps: int, closing: int = 0) -> list[BeatSteps]:
        """The indices of ``n_steps`` steps each beat of :meth:`timeline` shows, as :meth:`reveal`
        maps them: :func:`~vidgen.layout.distribute` with the beats' ``reveals:``, and
        :meth:`kept_plan` for a cut."""
        return self.kept_plan(self._distributed(n_steps, closing))

    def _distributed(self, n_steps: int, closing: int) -> list[list[int]]:
        """The steps of each of the :attr:`full_beats`; warns once when the beats' ``reveals:`` do
        not fit ``n_steps`` (not in a cut: the full video tells it)."""
        reveals = self.spec.full_reveals
        if reveals is not None and self.spec.cut_places is None and not self._has_beat_plan:
            mismatch = reveals_mismatch(n_steps, reveals)
            if mismatch is not None:
                log.warning("scene '%s': %s", self.spec.id, mismatch)
        self._has_beat_plan = True
        return distribute(n_steps, self.full_beats, closing, reveals)

    def settle_steps(self, steps: Sequence[Animation | Sequence[Animation] | Callable[[], Any]]) -> None:
        """Put ``steps`` (as :meth:`play_steps` takes them) on screen as they end, one after another,
        without a frame or a sound, also when a step plays by itself: what a beat the cut leaves
        out has shown."""
        if not steps:
            return
        self.settling = True
        try:
            for step in steps:
                animations = self._step_animations(step)
                if animations:
                    self.play(*animations)
        finally:
            self.settling = False
        self._drop_camera_frame()
        self.update_mobjects(0)
        self.renderer.static_image = None   # the still background Manim keeps between plays

    def finish(self) -> None:
        """Fade out everything over :attr:`outro` seconds (no-op when ``outro`` is 0). When a
        transition other than a cut leads to the next scene, the picture is held
        for those frames instead: the transition takes it away. Targets the next scene carries
        (:attr:`carry_out`) stay on screen, and so does a host the next scene
        shows unchanged."""
        if self.outro <= 0:
            return
        if self.transition_out is not None and not self.transition_out.cut:
            self.wait_seconds(math.ceil(self.outro * config.frame_rate - 1e-9) / config.frame_rate)
            return
        kept = [self.host] if self.host is not None and self._host_stays and self.host.at_home else []
        self.clear_all(run_time=self.outro, keep=[*self._carried_parts(), *kept])

    def play_steps(
        self,
        d: float,
        steps: Sequence[Animation | Sequence[Animation] | Callable[[], Any]],
        fraction: float = 0.7,
        cap: float | Sequence[float] = STEP_CAP,
    ) -> None:
        """Spread ``steps`` evenly over ``d`` seconds (typically a beat's duration).

        Each step gets a slot of ``d / len(steps)`` seconds; its animations run for
        ``min(cap, fraction * slot)`` (``cap``: one for all, or one per step) and the rest of the
        slot is waited, so the whole call never takes longer than ``d`` (slots end at fixed times from the call's start, so a slot that a
        beat action lengthened is made up by the following waits; beat actions played in a wait
        leave the later steps their run time). A step is an animation, a list of animations
        played together,
        or a callable returning either (built lazily, after the previous steps ran); a step
        that is an empty list just waits its slot. When ``d`` is too short for one frame per
        step, consecutive steps are merged and played together.
        """
        if not steps:
            return
        frame = 1 / config.frame_rate
        groups = distribute(len(steps), min(len(steps), max(1, int(d / frame + 1e-9))))
        slot = d / len(groups)
        caps = [cap if isinstance(cap, (int, float)) else max(cap[k] for k in g) for g in groups]
        run_times = [max(min(c, fraction * slot), frame) for c in caps]
        # a group that may animate (empty lists only wait); the time the later ones need is held
        # back from beat actions played in the waits, so the beat still ends on time
        animates = [any(isinstance(steps[k], Animation) or callable(steps[k]) or len(steps[k]) for k in g) for g in groups]
        begin = float(self.renderer.time)
        try:
            for n, group in enumerate(groups):
                anims: list[Animation] = []
                for k in group:
                    anims += self._step_animations(steps[k])
                if anims:
                    self._requested = caps[n] if run_times[n] < caps[n] - 1e-9 else None
                    try:
                        self.play(*anims, run_time=run_times[n])
                    finally:
                        self._requested = None
                if self._actions is not None:  # Manim plays a run time as whole frames, rounded up
                    self._actions.held = sum(math.ceil(t / frame - 1e-6) for t, moves in zip(run_times[n + 1 :], animates[n + 1 :]) if moves) * frame
                self.wait_seconds(begin + (n + 1) * slot - self.renderer.time)
        finally:
            if self._actions is not None:
                self._actions.held = 0.0

    @staticmethod
    def _step_animations(step: Animation | Sequence[Animation] | Callable[[], Any]) -> list[Animation]:
        """The animations of a step, built now when it is a callable."""
        built = step() if callable(step) and not isinstance(step, Animation) else step
        return [built] if isinstance(built, Animation) else list(built or [])

    def _drop_camera_frame(self) -> None:
        """Take the camera's frame, which a camera move adds, off the scene: it is never drawn."""
        frame = getattr(self.camera, "frame", None)
        if frame is not None and frame in self.mobjects and not frame.updaters:
            self.remove(frame)

    def play(self, *args: Any, **kwargs: Any) -> None:
        """Manim's ``play``, also recorded in :attr:`play_log` (scene times, beat, names). While
        steps are settled (:meth:`settle_steps`) it only jumps to the end."""
        start = float(self.renderer.time)
        if self._carried:
            args = (*args, *self._carried_leftovers(args))
        if self._actions is not None:
            self._actions.record_shown()
        if self.settling:
            self._apply_now(self.compile_animations(*args, **kwargs))
            return
        super().play(*args, **kwargs)
        self._drop_camera_frame()
        waiting = bool(args) and all(isinstance(a, Wait) for a in args)
        self.play_log.append(
            PlayRecord(
                start,
                float(self.renderer.time),
                self._current_beat,
                tuple(_animation_name(a) for a in args),
                waiting,
                self._requested,
                bool(args) and all(map(_only_removes, args)),
            )
        )

    def wait_seconds(self, seconds: float) -> None:
        """Wait ``seconds`` rounded to whole frames (no-op if that is zero frames).

        Unlike Manim's ``wait``, the number of frames written is exact, so scene lengths do not
        drift by a frame per wait. Beat actions due meanwhile are played inside the wait.
        """
        frames = round(seconds * config.frame_rate)
        if frames <= 0 or self.settling:
            return
        if self._actions is not None and self._actions.pending:
            self._actions.wait(frames)
        else:
            self._wait_frames(frames)

    def wait(self, duration: float = DEFAULT_WAIT_TIME, stop_condition: Callable[[], bool] | None = None, frozen_frame: bool | None = None) -> None:
        """Manim's ``wait``; inside a beat with actions due, they are played within it (rounded to
        whole frames)."""
        if self.settling:
            return
        if stop_condition is None and self._actions is not None and self._actions.pending:
            self._actions.wait(round(duration * config.frame_rate))
            return
        super().wait(duration, stop_condition, frozen_frame)

    def _wait_frames(self, frames: int) -> None:
        """Write exactly ``frames`` frames of waiting (no actions)."""
        fps = config.frame_rate
        # Mirror Scene.should_update_mobjects: Manim writes int(t*fps) frames for a frozen wait
        # but ceil(t*fps) frames when it redraws every frame; ask for a time that gives `frames`.
        frozen = not (
            getattr(self, "always_update_mobjects", False)
            or getattr(self, "updaters", None)
            or any(m.has_time_based_updater() for m in self.get_mobject_family_members())
        )
        super().wait((frames + 0.5) / fps if frozen else (frames - 0.5) / fps, frozen_frame=frozen)

    def hold(self, until: float | None = None) -> None:
        """Wait until the scene has lasted ``until`` seconds (default: a silent scene's ``duration``).

        Silent scenes are held automatically at the end; call this to hold earlier. No-op if
        the scene is already that long or no duration applies.
        """
        target = until if until is not None else self.spec.duration if self.spec.silent else None
        if target is not None:
            fps = config.frame_rate
            self.wait_seconds((round(target * fps) - round(self.renderer.time * fps)) / fps)

    def tear_down(self) -> None:
        """Hold silent scenes to ``spec.duration`` and every scene for the planned ``hold`` of the
        transition out of it; warn about beats that were never narrated."""
        if self.spec.silent:
            self.silent_busy = float(self.renderer.time)
            self.hold()
        if self.transition_out is not None and self.transition_out.hold:
            self.wait_seconds(self.transition_out.hold / config.frame_rate)
        self._stop_lingering()
        self._record_carry()
        set_active_terms(())
        set_active_number_marks(ENGLISH_MARKS)
        narrated = {entry.beat_id for entry in self.beat_log}
        missing = [b.id for b in self.beats if b.id not in narrated]
        if missing:
            log.warning("scene '%s' never narrated beats: %s", self.spec.id, ", ".join(missing))
        if self.spec.full_reveals is not None and not self._has_beat_plan:
            log.warning("scene '%s': its type '%s' does not follow the beats' reveals", self.spec.id, self.spec.type)
        late = [f"{e.sound} at {e.time:.2f} s" for e in self.sfx_log if e.align == "start" and e.time >= self.renderer.time]
        if late:
            log.warning("scene '%s' lasts %.2f s; sound effects after its end play in the next scene: %s", self.spec.id, self.renderer.time, ", ".join(late))
        if self.capture is not None:
            self.capture.finish()
        if self.backdrop_layer is not None:
            self.backdrop_layer.close()
        if self.generated_layer is not None:
            self.generated_layer.close()
        if self.overlay_layer is not None:
            self.overlay_layer.close()
        super().tear_down()

    def timings(self) -> dict[str, Any]:
        """JSON-ready timings: scene id, total duration and the beat log (and ``sfx``, the
        :attr:`sfx_log`, when the scene has sound effects)."""
        data: dict[str, Any] = {
            "scene": self.spec.id,
            "duration": float(self.renderer.time),
            "beats": [
                {"id": t.beat_id, "start": t.start, "end": t.end, "source": t.source, "text": t.text} for t in self.beat_log
            ],
        }
        if self.sfx_log:
            data["sfx"] = [event.to_json() for event in self.sfx_log]
        if self.generated_layer is not None:
            data["generated"] = self.generated_layer.to_json()
        return data

    # ----- sound effects -------------------------------------------------------

    #: ``(sound, gain in dB)`` played at the scene's start when the video sets ``sfx: {auto:
    #: true}`` (``chapter``: a whoosh); ``None``: nothing.
    entrance_sfx: ClassVar[tuple[str, float] | None] = None

    # ----- stills ----------------------------------------------------------

    #: Action types whose uses also get a still half-way through them when stills are captured
    #: (``vidgen storyboard``, ``render --frames``; ``stage``: walks, gestures, jumps, keyframes...).
    mid_still_actions: ClassVar[frozenset[str]] = frozenset()

    # ----- generated pictures ------------------------------------------

    #: Whether the video's ``cartoon_style`` is added to this type's ``generate:`` prompts
    #: (``stage``: yes). ``vidgen imagegen`` reads it too, so both ask for the same picture.
    uses_cartoon_style: ClassVar[bool] = False

    def generated_picture(self, generate: GenerateImage) -> Path:
        """The picture of a ``generate:`` param: :func:`vidgen.imagegen.generated_image` with
        this type's :attr:`uses_cartoon_style` (the stored picture, or a placeholder card)."""
        return generated_image(self.project, generate, self.theme, cartoon=self.uses_cartoon_style)

    @property
    def sounds(self) -> SoundLibrary:
        """The sounds this scene can play: the built-ins and the project's ``assets/sfx``."""
        if self._sounds is None:
            self._sounds = SoundLibrary(self.project.root)
        return self._sounds

    def sfx(
        self, sound: str, at: float | None = None, *, gain: float = 0.0, pan: Any = 0.0, align: str = "start",
        repeat: int = 1, every: float = 0.5, room: bool | str | None = None, **params: float,
    ) -> SfxEvent:
        """Play the sound effect ``sound`` at scene time ``at`` (seconds; default: now, i.e. with
        the next ``play``). ``gain`` in dB, ``pan`` -1 (left) to 1 (right) or a named position
        (``left``...), ``align="end"`` ends the sound at ``at`` instead of starting it there;
        ``params`` (``duration``, ``pitch``, ``intensity``) shape a built-in sound; ``repeat``
        times ``every`` seconds (footsteps alternate feet; a ``pan`` move ``{from, to}`` steps
        across the plays); ``room``: ``True`` the scene's room,
        a room name, ``False`` dry, ``None`` as ``audio.sfx_room`` says.
        Unknown sounds and bad values raise :class:`VidgenError`. Returns the (first) event.

        Nothing is drawn and no time passes: the sound is recorded (:attr:`sfx_log`) and mixed
        into the video's sound by the render pipeline, sample-exact, unless rendering with
        ``--no-audio``.
        """
        time = float(self.renderer.time) if at is None else at
        placed = cue_room(self.project.config, self.spec, room)
        moves = isinstance(pan, Mapping) or hasattr(pan, "from_")
        plays = zip(repeated(sound, time, repeat, every, params), repeat_pans(pan, repeat) if moves else [pan] * repeat)
        events = [self._add_sfx(sound, t, gain, p, align, given, "sfx", room=placed) for (t, given), p in plays]
        return events[0]

    def sting(self, sting: StingCue | str, time: float) -> SfxEvent:
        """Play a music sting (a beat's ``sting:``; a ``card``'s) at scene time
        ``time``: its built-in sound (or the project's file of that name), ducked under the
        narration when mixed. ``sting``: a :class:`StingCue` or its kind (``reveal``...)."""
        cue = StingCue(kind=sting) if isinstance(sting, str) else sting  # type: ignore[arg-type]
        return self._add_sfx(STING_SOUNDS[cue.kind], time, cue.gain, 0.0, "start", {}, "sting", duck=True)

    def _add_sfx(
        self, sound: str, time: float, gain: float, pan: float | str, align: str, params: Mapping[str, Any], where: str, duck: bool = False,
        room: str | None = None,
    ) -> SfxEvent:
        try:
            cue = SfxCue.model_validate({"sound": sound, "at": time, "gain": gain, "pan": pan, "align": align, "params": dict(params)})
        except ValidationError as exc:
            lines = validation_error_lines(exc, (), SfxCue)
            raise VidgenError("\n".join([f"scene '{self.spec.id}' {where} '{sound}': invalid", *(f"  {x}" for x in lines)])) from None
        given = cue.params.model_dump(exclude_none=True)
        problems = self.sounds.problems(cue.sound, given)
        if problems:
            raise VidgenError(f"scene '{self.spec.id}' {where}: " + "; ".join(f"{key}: {message}" for key, message in problems))
        event = SfxEvent(round(cue.at, 6), cue.sound, cue.gain, cue.pan_value, cue.align, given, self._current_beat, duck, room)
        if not self.settling:   # a left-out beat's sound
            self.sfx_log.append(event)
        return event

    def auto_sfx(self, action: str) -> None:
        """When the video sets ``sfx: {auto: true}``, play the automatic sound of the built-in
        action ``action`` now (:data:`vidgen.sfx.AUTO_ACTION_SFX`; none for other names)."""
        entry = AUTO_ACTION_SFX.get(action)
        if entry is not None and self.project.config.sfx.auto:
            sound, gain, params = entry
            self.sfx(sound, gain=gain, **params)

    def action_foley(self, action: str, options: Any, animations: Sequence[Animation], start: float, seconds: float) -> None:
        """Called by the action runner when the built-in beat action ``action`` (its ``options``)
        starts playing ``animations`` at scene time ``start`` for ``seconds`` (as played, after
        any shortening): the place for sounds tied to actions. Does nothing here; ``stage`` plays
        its foley."""

    def action_motion_effects(self, action: str, options: Any, animations: Sequence[Animation], start: float, seconds: float) -> None:
        """Called by the action runner right after :meth:`action_foley`, with the same
        arguments: the place for drawings tied to how actions move. Does nothing here; ``stage``
        adds its motion effects (dust, speed lines, impact stars, whoosh arcs)."""

    def particles_started(self, field: Any, settings: Any) -> None:
        """Called by :func:`vidgen.particle_field.particle_field` with each new particle field
        (not yet added) and its settings. Does nothing here; ``stage`` grows puddles under rain
        and plays the rain sound bed."""

    # ----- frame -----------------------------------------------------------------------------

    @property
    def frame_width(self) -> float:
        """Width of the visible frame in Manim units (``config.frame_width``).

        schu-video-generator sets the shorter side to 8 units with square pixels: 16:9 gives 14.22 x 8,
        9:16 (vertical variants) gives 8 x 14.22. Lay out relative to these values rather than
        assuming Manim's landscape defaults.
        """
        return float(config.frame_width)

    @property
    def frame_height(self) -> float:
        """Height of the visible frame in Manim units (``config.frame_height``)."""
        return float(config.frame_height)

    @property
    def is_portrait(self) -> bool:
        """True when the frame is taller than wide (e.g. a 1080x1920 vertical variant)."""
        return config.pixel_height > config.pixel_width

    # ----- camera ----------------------------------------------------------------------------

    def camera_bounds(self) -> Bounds:
        """``(left, right, bottom, top)`` in Manim units: the box the camera's view stays inside
        (``zoom``, ``pan``, ``follow``). The frame; a ``stage`` wider than the frame widens it."""
        return (-self.frame_width / 2, self.frame_width / 2, -self.frame_height / 2, self.frame_height / 2)

    @classmethod
    def camera_place(cls, params: Any, place: str | float) -> float:
        """Where ``pan: {to: place}`` points the camera: an x from 0 (left) to 1 (right) of
        :meth:`camera_bounds`. A number is itself; a name raises ``ValueError`` unless the scene
        type knows it (a ``stage``'s marks)."""
        if isinstance(place, str):
            raise ValueError(f"'{place}' is not a place this scene type knows; give an x from 0 (left edge) to 1 (right edge)")
        return float(place)

    def follow_with_camera(self, x_of: Callable[[], float] | None) -> None:
        """Keep the camera's centre on the x that ``x_of()`` gives (Manim units) on every frame,
        inside :meth:`camera_bounds` at the view's current size; ``None`` stops following (the
        camera stays where it is). A later call replaces the earlier one. An ``x_of`` with a
        ``view_center(center, dt, width, height, bounds)`` method (a
        :class:`~vidgen.camera.SmoothFollow`) places the view itself, from rest (``restart``)."""
        restart = getattr(x_of, "restart", None)
        if restart is not None:
            restart()
        self._camera_follow = x_of
        self._sync_camera_updater()

    @property
    def camera_following(self) -> Callable[[], float] | None:
        """The ``x_of`` given to :meth:`follow_with_camera` while the camera follows it."""
        return self._camera_follow

    def add_camera_listener(self, callback: Callable[[], None]) -> None:
        """Call ``callback()`` on every frame after the camera has moved (also while a camera
        animation plays), e.g. to move a ``stage``'s parallax layers with it."""
        self._camera_listeners.append(callback)
        self._sync_camera_updater()

    def _sync_camera_updater(self) -> None:
        """Run :meth:`_camera_step` as a scene updater while something follows or listens."""
        active = self._camera_follow is not None or bool(self._camera_listeners)
        installed = self._camera_step in self.updaters
        if active and not installed:
            self.add_updater(self._camera_step)
        elif installed and not active:
            self.updaters = [f for f in self.updaters if f != self._camera_step]  # a bound method: not `is`

    def _camera_step(self, dt: float) -> None:
        """Scene updater (run after every mobject updater and animation of the frame): follow,
        then tell the listeners."""
        frame = self.camera.frame
        follow = self._camera_follow
        if follow is not None:
            smooth = getattr(follow, "view_center", None)
            if smooth is not None:
                x, y = smooth(frame.get_center()[:2], dt, frame.width, frame.height, self.camera_bounds())
            else:
                x, y = view_center_within(self.camera_bounds(), (follow(), frame.get_center()[1]), frame.width, frame.height)
            frame.move_to([x, y, 0.0])
        for callback in self._camera_listeners:
            callback()

    def get_moving_mobjects(self, *animations: Animation) -> list[Mobject]:
        """Manim's moving mobjects (all of them while a camera animation plays); all of them too
        while the camera follows something, since :meth:`_camera_step` may then move it on any
        frame. Otherwise the camera stays still for the whole animation, so Manim draws the
        mobjects before the first moving one once into a static image (a stage's backdrop and
        parallax layers); the camera listeners run first, so that image shows
        them where the camera is now."""
        for callback in self._camera_listeners:
            callback()
        moving = super().get_moving_mobjects(*animations)
        return list_update(self.mobjects, moving) if self._camera_follow is not None else moving

    #: Margins (Manim units) between the frame edge and the safe area (``vidgen.regions``
    #: defaults). The layout dump and ``vidgen lint``'s ``safe_area`` rule use the same values.
    margin_x: float = regions.MARGIN_X
    margin_y: float = regions.MARGIN_Y

    @property
    def safe_area(self) -> regions.Region:
        """The frame minus this scene's margins, as a :class:`~vidgen.regions.Region`, shrunk to
        stay clear of overlays drawn with ``reserve: true`` and, in a Short, of
        the parts of the frame the app covers."""
        area = regions.safe_area(self.margin_x, self.margin_y)
        if self.project.config.shorts_zones is not None:
            area = shorts_area(self.project, area)
        for box in getattr(self, "_reserved", ()):
            area = avoid(area, box)
        return area

    @property
    def safe_width(self) -> float:
        """Frame width minus the side margins: the width content should stay within."""
        return self.safe_area.width

    @property
    def safe_height(self) -> float:
        """Frame height minus the top/bottom margins."""
        return self.safe_area.height

    def region(self, name: str, gap: float = regions.GAP) -> regions.Region:
        """A named region (``header``, ``body``, ``left``...) of this scene's safe area; see
        :func:`vidgen.regions.region`."""
        return regions.region(name, self.safe_area, gap)

    # ----- targets (per-beat actions) -----------------------------------------

    #: The target names this type registers, as documentation patterns (``item<N>``,
    #: ``bar:<label>``); shown by ``vidgen list-scenes``. Empty: the type has no targets.
    target_patterns: ClassVar[tuple[str, ...]] = ()

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """Every target name the scene registers for these (validated) params; ``vidgen
        validate`` checks the ``target:`` of beat actions against it. Default: none."""
        return []

    def target(
        self,
        names: str | Sequence[str],
        mobject: Mobject,
        *,
        entrance: Callable[[], Sequence[Animation]] | None = None,
        outline: Mobject | None = None,
        on_fill: Sequence[tuple[Mobject, Mobject]] = (),
        recolor: Callable[[Callable[[str], str]], dict[int, Any]] | None = None,
    ) -> Target:
        """Register ``mobject`` as an action target under ``names`` (the first is its main name).

        Register targets before the beat whose actions use them, while the mobject has its full
        look (normally right after building the layout: ``dim`` and ``highlight`` measure "full
        opacity" from that moment). ``entrance`` builds the scene's own animations that bring it
        on screen (used by the ``reveal`` action and :meth:`entrance`; default ``FadeIn``);
        ``outline`` is what a ``highlight`` box surrounds (default: ``mobject``); ``on_fill``
        lists ``(text, shape)`` pairs of text written on a filled shape of the target, which
        ``dim`` and ``highlight`` recolour to stay readable on the shape (see ``Target.on_fill``);
        ``recolor`` makes it a solid drawing that ``dim`` and ``highlight`` recolour with its
        shading kept (see ``Target.recolor``).
        """
        names = (names,) if isinstance(names, str) else tuple(names)
        if not names:
            raise VidgenError(f"scene '{self.spec.id}': a target needs at least one name")
        for name in names:
            if not isinstance(name, str) or not TARGET_NAME.match(name):
                raise VidgenError(f"scene '{self.spec.id}': invalid target name {name!r} (use name, name3, name1.part2 or kind:label)")
        target = Target(names, mobject, entrance, outline, self._rest, tuple(on_fill), recolor=recolor)
        self._targets.append(target)
        return target

    @property
    def targets(self) -> list[Target]:
        """The registered targets, in registration order."""
        return list(self._targets)

    def find_targets(self, pattern: str) -> list[Target]:
        """The targets a name or ``*``/``?`` pattern selects (``title`` / ``heading`` stand for
        each other when the scene has only one of them)."""
        wanted = set(match_names(pattern, [n for t in self._targets for n in t.names]))
        return [t for t in self._targets if wanted.intersection(t.names)]

    def on_screen_parts(self, target: Target | Mobject) -> list[Mobject]:
        """The largest parts of the target that are on screen (its mobject itself when it was
        added whole; otherwise its submobjects that were, e.g. a bar and its labels)."""
        mob = target.mobject if isinstance(target, Target) else target
        present = {id(m) for m in self.get_mobject_family_members()}

        def walk(m: Mobject) -> list[Mobject]:
            if id(m) in present:
                return [m]
            return [part for sub in m.submobjects for part in walk(sub)]

        return walk(mob)

    def is_shown(self, target: Target | str) -> bool:
        """Whether (a part of) the target is on screen."""
        found = self.find_targets(target) if isinstance(target, str) else [target]
        return any(self.on_screen_parts(t) for t in found)

    def entrance(self, target: Target | str) -> list[Animation]:
        """The animations that bring the target on screen, or ``[]`` when it already is (so a
        target an action revealed early is not revealed twice by the scene's own steps). A copy
        carried from the scene before into this target (``carry:``) moves into it instead."""
        found = self.find_targets(target) if isinstance(target, str) else [target]
        anims: list[Animation] = []
        for t in found:
            if not self.is_shown(t):
                moved = self._claim_carried(t) if self._carried else None  # a carried copy moves in
                if moved is not None:
                    anims.append(moved)
                else:
                    anims += list(t.entrance()) if t.entrance is not None else [FadeIn(t.mobject)]
        return anims

    def returns_to(self, target: Target) -> bool:
        """Whether a ``highlight``, ``dim``, ``callout``, ``zoom``, ``mark_as`` or ``connect`` on ``target``,
        which has left the screen, brings it back (a ``chat`` moves back to the message) instead of
        leaving it out. Default: ``False``."""
        return False

    def entrance_time(self, target: Target) -> float | None:
        """Seconds the scene's own entrance of ``target`` wants when a ``reveal`` action plays it
        without a ``run_time`` (a ``terminal`` types a command at its typing speed), or ``None``
        for the action's default. Default: ``None``."""
        return None

    def _apply_now(self, animations: Sequence[Animation]) -> None:
        """Jump ``animations`` to their end state without writing frames."""
        self.add_mobjects_from_animations(list(animations))
        for anim in animations:
            anim._setup_scene(self)
            anim.begin()
        for anim in animations:
            anim.finish()
        for anim in animations:   # after all have ended: one may put its parts into another's mobject
            anim.clean_up_from_scene(self)

    # ----- drawing ---------------------------------------------------------------------------

    def text(
        self, s: str, size: str | float = "body", color: Any = "text", weight: str = NORMAL, *, role: str | None = None, **kwargs: Any
    ) -> Text:
        """A ``Text`` in the theme font; ``size``/``color`` accept theme tokens or literal values,
        ``role`` picks the theme's family for a font role (``heading``, ``quote``, ``code``...)."""
        return helpers.styled(Text, self.theme, s, size, color, weight, role=role, **kwargs)

    def markup(
        self, s: str, size: str | float = "body", color: Any = "text", weight: str = NORMAL, *, role: str | None = None, **kwargs: Any
    ) -> MarkupText:
        """A Pango ``MarkupText`` in the theme font (``<b>``, ``<sup>``, ``<span>``...); ``role`` as
        for :meth:`text`."""
        return helpers.styled(MarkupText, self.theme, s, size, color, weight, role=role, **kwargs)

    def clear_all(self, run_time: float = 0.6, keep: Sequence[Mobject] = ()) -> None:
        """Fade out every mobject on screen (vector mobjects without copying them: see
        :class:`vidgen.helpers.Fade`), except ``keep`` (and what they contain): of a group
        holding one of them, only the other parts fade."""
        kept = {id(m) for part in keep for m in part.get_family()}

        def fading(m: Mobject) -> list[Mobject]:
            if id(m) in kept:
                return []
            if not kept.intersection(id(x) for x in m.get_family()):
                return [m]
            return [p for sub in m.submobjects for p in fading(sub)]

        parts = [p for m in self.mobjects for p in fading(m)]
        if parts:
            self.play(*[helpers.fade_out(m) for m in parts], run_time=run_time)

    # ----- continuity: carried objects ----------------------------------------

    def _carried_parts(self) -> list[Mobject]:
        """The on-screen parts of the targets the next scene carries out of this one."""
        return [part for name in self.carry_out for t in self.find_targets(name) for part in self.on_screen_parts(t)]

    def _record_carry(self) -> None:
        """Record the look of the targets the next scene carries (:attr:`carry_state`)."""
        if not self.carry_out:
            return
        state: dict[str, list[dict[str, Any]]] = {}
        for name in self.carry_out:
            found = self.find_targets(name)
            parts = [part for t in found for part in self.on_screen_parts(t)]
            shapes, skipped = carry.parts_state(parts)
            if not found:
                log.warning("scene '%s' has no target '%s' for the next scene to carry", self.spec.id, name)
            elif not shapes:
                log.warning("scene '%s': target '%s' is not on screen at the end; the next scene carries nothing of it", self.spec.id, name)
            elif skipped:
                log.warning("scene '%s': %d picture part(s) of '%s' cannot be carried (only vector shapes)", self.spec.id, skipped, name)
            state[name] = shapes
        self.carry_state = state

    def setup(self) -> None:
        """Manim's setup, then the host (on screen from the first frame) and the
        objects carried from the scene before (:attr:`carried_in`), drawn where they ended there
        from the first frame on."""
        super().setup()
        if self.host is not None:
            # a foreground mobject stays last in the draw order, so while it idles or speaks Manim
            # redraws only it each frame, over a still image of the rest
            self.add_foreground_mobject(self.host)
            if self._actions is not None and not starts_present([u.config for u in self._actions.uses]):
                self._park_host()
        if not self.carried_in or not self.spec.carry:
            return
        for entry in self.spec.carry:
            shapes = self.carried_in.get(entry.source) or []
            if not shapes:
                log.warning("scene '%s': nothing of '%s' to carry from the scene before", self.spec.id, entry.source)
                continue
            copy = carry.rebuild(shapes)
            self.add(copy)
            self._carried[entry.dest] = copy

    def carry_in(self, name: str) -> Mobject | None:
        """The copy of an object carried from the scene before (``carry:``, by its destination
        name, else its source name), on screen since the scene's first frame, or ``None``. The
        scene then owns it: move or transform it, or fade it out; it is no longer moved into a
        target automatically."""
        if name not in self._carried:
            for entry in self.spec.carry:
                if entry.source == name and entry.dest in self._carried:
                    name = entry.dest
                    break
        return self._carried.pop(name, None)

    def _claim_carried(self, target: Target) -> Animation | None:
        """The move of a carried copy into ``target`` when one waits for it."""
        for dest in list(self._carried):
            if target in self.find_targets(dest):
                return carry.carry_move(self._carried.pop(dest), target.mobject)
        return None

    def _carried_leftovers(self, animations: Sequence[Any]) -> list[Animation]:
        """Fade-outs, played with ``animations``, of carried copies whose destination is not in
        the scene, or is brought on screen, whole or in part, by ``animations`` some other way
        than its entrance (the copy then cross-fades with it)."""
        if not self._carried or all(isinstance(a, Wait) for a in animations):
            return []
        families = {id(m) for a in animations if getattr(a, "mobject", None) is not None for m in a.mobject.get_family()}
        out: list[Animation] = []
        for dest in list(self._carried):
            found = self.find_targets(dest)
            if not found:
                log.warning("scene '%s' has no target '%s' to move the carried object into; it fades out", self.spec.id, dest)
            elif not any(id(m) in families for t in found for m in t.mobject.get_family()):
                continue
            out.append(helpers.fade_out(self._carried.pop(dest)))
        return out
