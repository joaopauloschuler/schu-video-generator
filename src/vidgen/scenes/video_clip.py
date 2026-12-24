"""``video_clip``: a video file (B-roll, a screen recording) from the project's assets, played
inside the scene while the narration runs: full-bleed or in a layout region (optionally in a
browser / window / phone frame, with a title and a caption), trimmed, sped up or slowed down,
looped or held on its last frame, its sound mixed under the narration, and callouts drawn on top
step by step like the ``screenshot`` scene's. With ``match_previous`` a clip that continues the
clip of the scene before (a generated take made from that take's last frame) starts in its
brightness and colour and, on request, dissolves out of its last frame over a few frames;
``continues: true`` also sets the trims of such a join (``vidgen.clip_join``). Steps with ``at``
tie beats to moments of the file (``vidgen.clip_pace``).

The clip is a ``ClipMobject`` (``vidgen.api``): its frames are decoded as the render reaches
them, so stills, the layout dump, ``vidgen lint`` and beat actions see it like any picture.
"""

import logging
import tempfile
from pathlib import Path
from collections.abc import Mapping
from typing import Any, ClassVar, Literal

from manim import config as render_config
from pydantic import StrictBool

from vidgen.api import *
from vidgen.clip_join import MatchPrevious, clip_redaction, match_previous_problem, opening_treatment
from vidgen.clip_pace import PacedTiming, at_problems, paced_audio, paced_timing, warn_cuts
from vidgen.clips import FrameTreatment, clip_timing
from vidgen.redact import ClipRedaction
from vidgen.videoplan import VideoPlan

from .screenshot import CAPTION_GAP, KINDS, CalloutSpec, Screenshot, ScreenshotStep

log = logging.getLogger("vidgen.scenes")

#: A held last frame longer than this (seconds) is reported when the scene renders.
HOLD_WARNING = 2.0
#: Clip sound volume under narration when ``volume`` is not given (1.0 in a silent scene).
UNDER_NARRATION = 0.25
#: Regions the clip can take (``bleed`` = the whole frame, edge to edge).
ClipRegion = Literal["body", "full", "hero", "left", "right", "top", "bottom", "center", "bleed"]


#: A ``title_over`` title's size, the colour of its text and of its shadow.
TITLE_OVER_SIZE = "title"
TITLE_OVER_COLOR = "#FFFFFF"
SHADOW_COLOR = "#000000"
#: How far (pixels of a 1080-line frame) a ``title_over`` title's shadow lies below it.
SHADOW_OFFSET = 4.0
#: The shadow's layers, sharpest first: (stroke width around the letters, opacity); the wider
#: and fainter layers make its edge soft.
SHADOW_LAYERS = ((0.0, 0.32), (6.0, 0.12), (14.0, 0.06))
#: The colour a ``fade_out`` ends on.
FADE_OUT_COLOR = "#000000"


class TitleOver(SceneParams):
    """``title_over``: when the title shows over the footage, without a plate."""

    start: float = Field(default=0.0, ge=0.0)
    """Seconds from the scene's start when it begins to fade in."""
    end: float = Field(gt=0.0, allow_inf_nan=True)
    """Seconds from the scene's start when it has faded out."""
    fade: float = Field(default=0.7, ge=0.0)
    """Seconds of its fade in and of its fade out."""

    @model_validator(mode="after")
    def _times(self) -> SceneParams:
        if self.end - self.start < 2 * self.fade:
            raise ValueError(f"title_over: from {self.start:g} s to {self.end:g} s leaves no room for a {self.fade:g} s fade in and out")
        return self

    def opacity(self, seconds: float) -> float:
        """How much of the title shows ``seconds`` after the scene's start (0..1)."""
        if seconds <= self.start or seconds >= self.end:
            return 0.0
        if self.fade <= 0:
            return 1.0
        return min(1.0, (seconds - self.start) / self.fade, (self.end - seconds) / self.fade)


class ClipStep(ScreenshotStep):
    """A step: ``{at, freeze, callouts, focus, previous}``, or just its callouts (a list), or one callout."""

    at: float | None = Field(default=None, ge=0.0)
    """Seconds of the file: when this step's beat starts, the clip goes to this moment and plays on from it to the next step's at (the last one to the end of trim or of the file). Later than the at before it. Steps with at need a beat each."""
    freeze: StrictBool = False
    """true: show the frame at at: still and without sound until the next step with at (which may start from the same moment)."""

    @model_validator(mode="before")
    @classmethod
    def _callouts_key(cls, data: Any) -> Any:
        kind = next((k for k in data if k in KINDS or k == "kind"), None) if isinstance(data, dict) else None
        if kind is not None and ("at" in data or "freeze" in data):
            raise ValueError(f"{kind}: a step with at: or freeze: takes its callouts under callouts: (callouts: [{{...}}])")
        return data

    @model_validator(mode="after")
    def _freeze_has_a_moment(self) -> SceneParams:
        if self.freeze and self.at is None:
            raise ValueError("freeze: needs at:, the moment of the file to show")
        return self


@scene("video_clip")
class VideoClip(Screenshot):
    """Beat 1 fades the clip in (with its title and caption) and then step 1's callouts; step *i*
    (an entry of ``steps``) draws its callouts at beat *i*, as in ``screenshot``. The clip starts
    playing when the scene starts and plays through every beat: the scene lasts as long as its
    narration (plus the fade-out), whatever the clip's length. A shorter clip holds its last
    frame (``loop: true`` starts it again; ``fit_duration: true`` changes its speed to fit); a
    longer one is cut by the fade-out. ``fade: false`` is a hard cut: no fade in, no fade-out.
    With ``at`` on steps, each such step's beat starts at that moment of the file instead, and the
    part up to the next one holds its last frame or is cut (``pace: hold``), or changes its speed to
    fit (``pace: fit``).

    Action targets: ``title``, ``clip`` (the picture with its frame), ``caption``,
    ``callout<N>``, ``callout:<label>``, ``step<N>``.
    """

    outro = 0.5
    takes_reveals = False   # the clip plays through the beats
    target_patterns = ("title", "clip", "caption", "callout<N>", "callout:<label>", "step<N>")
    picture_name: ClassVar[str] = "clip"

    @classmethod
    def outro_seconds(cls, params: Mapping[str, Any]) -> float:
        """No fade-out with ``fade: false`` (a hard cut)."""
        return 0.0 if params.get("fade") is False else float(cls.outro)

    @classmethod
    def takes_backdrop(cls, params: Any) -> bool:
        """Not behind a clip that fills the frame; bars beside a whole one show it."""
        return params.region != "bleed" or params.fit != "cover"

    class Params(Screenshot.Params):
        path: str
        """Video file relative to the project folder, e.g. assets/demo.mp4 (mp4, mov, m4v, webm, mkv)."""
        title: TranslatableStr = ""
        """Heading above the clip (on a plate over it with region: bleed; with title_over: over the footage without a plate)."""
        title_over: TitleOver | None = None
        """With region: bleed and title: {start, end, fade}: the title is drawn over the footage without a plate, white with a soft shadow, in the middle of the frame, fading in from start and out by end (seconds from the scene's start) over fade seconds (default 0.7)."""
        caption: TranslatableStr = ""
        """Line under the clip (on a plate over its bottom with region: bleed)."""
        caption_size: ThemeSize = "caption"
        """Caption text size."""
        caption_color: ThemeColor = "text"
        """Caption colour."""
        region: ClipRegion = "body"
        """Where the clip goes: a layout region (body, full, hero, left, right, top, bottom, center; below the title) or bleed (the whole frame, edge to edge)."""
        fit: Literal["auto", "contain", "cover"] = "auto"
        """contain: the whole picture, as large as fits; cover: fills the region (or the frame), cutting off what does not fit; auto: contain, except a landscape clip without callouts in a vertical frame, shown as a nearly square part from its middle (cover), not a thin strip."""
        trim: tuple[float, float] | None = None
        """[start, end] in seconds of the file: only this part plays (default: all of it)."""
        speed: float = Field(default=1.0, ge=0.25, le=4.0)
        """Playback speed (0.5 = half speed, 2 = twice as fast; the sound keeps its pitch)."""
        fit_duration: bool = False
        """Change the speed so the clip lasts as long as the narration, within fit_range."""
        fit_range: tuple[float, float] = (0.5, 2.0)
        """Slowest and fastest speed fit_duration or pace: fit may choose (0.25-4)."""
        steps: list[ClipStep] = []
        """Step i at beat i: {callouts, focus, previous}, a list of callouts, or one callout; {at: 12.5, callouts: [...]} also starts the beat at that second of the file."""
        pace: Literal["hold", "fit"] = "hold"
        """How the part from one step's at to the next fills the time between their beats. hold: at speed, then its last frame holds (cut, with a warning, when the time is shorter). fit: at the speed that fills the time, within fit_range."""
        loop: bool = False
        """Start the clip again when it ends before the scene does (else its last frame holds)."""
        volume: float | None = Field(default=None, ge=0.0, le=2.0)
        """Volume of the clip's own sound (1 = as recorded, 0 = silent); default 0.25 under narration, 1 in a silent scene."""
        mute: bool = False
        """Leave out the clip's sound."""
        fade: bool = Field(default=True, strict=True)
        """false: a hard cut. The clip is on screen from the scene's first frame (no fade in) and the scene ends with its last narrated frame (no 0.5 s fade-out), so generated takes join with a plain cut (with transition: cut, the default)."""
        fade_out: float | None = Field(default=None, gt=0.0, le=10.0)
        """With fade: false: seconds over which the scene's last frames fade to black (the end of a film), inside the scene's length; the clip's own sound fades with them (the film's music fades by music: fade_out:)."""
        match_previous: StrictBool | MatchPrevious = False
        """true or {seconds, hold, dissolve, level}: this clip continues the clip of the scene before (a take generated from its last frame). Its first frame is given that frame's brightness and colour (one gain per colour channel) and the correction eases away over seconds (default 1; hold: true keeps it for the whole clip). dissolve: N (0-12, default 0: none) also blends the clip's first N frames, counted in the render being made, with that last frame held still; level: false leaves brightness and colour alone (the dissolve only). Both scenes need fade: false and region: bleed, with a cut between them. Skipped with a warning when the two frames are not a continuation."""
        continues: StrictBool = False
        """true: this clip is a take made with continue_frames: that continues the clip of the scene before (the take its record names). vidgen sets both trims from the record's frame count and the frame rate (the previous clip ends where the repeated frames begin, this one starts at its frame 1) and match_previous: {follow: true, seconds: 2} unless this clip has its own; a written trim: must agree at the join, and the scene before must last as long as its clip plays."""
        units: Literal["fraction", "px"] = "fraction"
        """Callout and redact areas in fractions of the clip's picture (0-1, from its top-left corner, before any cover crop) or in its pixels."""
        redact: list[ClipRedaction] = []
        """Areas to hide in the clip's pixels: [x, y, w, h], or {area, style: solid | pixelate, from, to} with from and to in seconds of the file (as trim)."""
        picture_word: ClassVar[str] = "clip"

        @model_validator(mode="after")
        def _clip_checks(self) -> SceneParams:
            if self.trim is not None and not 0 <= self.trim[0] < self.trim[1]:
                raise ValueError(f"trim: {list(self.trim)} is not [start, end] with 0 <= start < end (seconds)")
            low, high = self.fit_range
            if not 0.25 <= low <= high <= 4.0:
                raise ValueError(f"fit_range: {list(self.fit_range)} is not [slowest, fastest] within 0.25-4")
            if self.fit_duration and "speed" in self.model_fields_set:
                raise ValueError("speed: fit_duration chooses the speed; give one or the other (fit_range limits it)")
            if self.region == "bleed" and self.frame != "none":
                raise ValueError("frame: a frame needs a region; region: bleed fills the whole frame")
            if self.fade_out is not None and self.fade:
                raise ValueError("fade_out: is the fade to black of a scene with fade: false (fade: true has its own 0.5 s fade-out)")
            if self.title_over is not None and (not self.title or self.region != "bleed"):
                raise ValueError("title_over: draws the title: over the footage: it needs title: and region: bleed")
            if self.url and self.frame != "browser":
                raise ValueError("url: only a browser frame has an address field")
            for k, step in enumerate(self.steps):
                for j, c in enumerate(step.callouts):
                    if c.kind == "magnifier":
                        raise ValueError(f"steps[{k}].callouts[{j}]: a magnifier needs a still picture; use a box, or focus: true to look closer")
            return self

        @property
        def paced(self) -> bool:
            """Whether a step names a moment of the file (``at``)."""
            return any(step.at is not None for step in self.steps)

        @model_validator(mode="after")
        def _pace_checks(self) -> SceneParams:
            if not self.paced:
                if "pace" in self.model_fields_set:
                    raise ValueError("pace: is for steps with at:, and no step has one")
                return self
            for name in ("loop", "fit_duration", "continues", "match_previous"):
                if getattr(self, name):
                    raise ValueError(f"{name}: does not go with steps that have at:, which say what plays when")
            if self.pace == "fit" and "speed" in self.model_fields_set:
                raise ValueError("speed: pace: fit chooses the speed; give one or the other (fit_range limits it)")
            before = None if self.steps[0].at is not None else self.trim[0] if self.trim is not None else 0.0
            frozen = False
            for k, step in enumerate(self.steps):
                if step.at is None:
                    continue
                if before is not None and (step.at < before or (step.at == before and not frozen)):
                    raise ValueError(f"steps[{k}].at: {step.at:g} s is not after {before:g} s, where the part before it starts (only after a freeze: true may it be the same moment)")
                before, frozen = step.at, step.freeze
            return self

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        problems = super(Screenshot, cls).validate_project(params, project) + check_clip(project, params.path, "path")
        if problems:
            return problems
        info = probe_clip(project.root / params.path)
        if params.trim is not None:
            start, end = params.trim
            if end > info.duration + 1.0 / info.fps:
                problems.append(f"trim: {list(params.trim)} ends after the clip ({info.duration:.2f} s)")
        problems += at_problems(params, info)
        timing = clip_timing(params, info, 0.0)
        problems += redact_problems(params.redact, params.units, (info.width, info.height), (timing.start, timing.end), "clip")
        if params.units == "px":
            for k, step in enumerate(params.steps):
                for j, c in enumerate(step.callouts):
                    a = c.area
                    if a[0] > info.width or a[1] > info.height or (len(a) == 4 and (a[0] + a[2] > info.width or a[1] + a[3] > info.height)):
                        problems.append(f"steps[{k}].callouts[{j}].area: {a} is not inside the clip ({info.width} x {info.height} px)")
        return problems

    # ----- construct ---------------------------------------------------------------------------

    def construct(self) -> None:
        p = self.params
        problems = check_clip(self.project, p.path, "path")
        if problems:
            raise VidgenError(f"scene '{self.spec.id}': {problems[0]}")
        path = self.project.asset(p.path)
        window = self._window()
        info = probe_clip(path)
        try:
            timing = paced_timing(p, info, self.beat_starts(), self.spec.cut_places) if p.paced else self._timing(info, window)
            redact = clip_redaction(p, info, clip_timing(p, info, window))
        except VidgenError as exc:
            raise VidgenError(f"scene '{self.spec.id}': {exc}") from None
        if isinstance(timing, PacedTiming):
            warn_cuts(self.spec.id, p, timing)
        self._img = clip = ClipMobject(path, timing, redact=redact)
        title, caption = self._place(clip)
        self._caption = caption
        self._cameras = [self._camera(k) for k in range(len(p.steps))]
        self._warn_cropped()
        self._callouts = self._build()
        self._register(title if p.title_over is None else None)
        if caption is not None:
            text = caption[-1] if p.region == "bleed" else caption
            self.target("caption", text, entrance=lambda: [FadeIn(caption, shift=UP * 0.1)])
        self._camera_at: tuple[float, tuple[float, float]] | None = None
        clip.set_resolution(self._magnification())
        if p.match_previous:
            clip.playback.treatment = self._match_previous()
        clip.play(self)
        if p.title_over is not None and title is not None:
            self._show_over(title, p.title_over)
        self._sound(path, timing, window)
        if not p.fade:   # on screen from the first frame: its entrance has nothing left to do
            self.add(self._picture)

        def intro() -> list[Animation]:
            anims = self.entrance("clip") + (self.entrance("title") if title is not None and p.title_over is None else [])
            return anims + (self.entrance("caption") if caption is not None else [])

        steps = [(lambda k=k: self._step(k)) for k in range(len(p.steps))]
        self.reveal(steps, fraction=0.6, cap=1.5, intro=intro)
        self.finish()

    def tear_down(self) -> None:
        """Release the clip file, then the usual tear-down."""
        img = getattr(self, "_img", None)
        if isinstance(img, ClipMobject):
            img.close()
        super().tear_down()

    # ----- timing and sound --------------------------------------------------------------------

    def _window(self) -> float:
        """Seconds the clip plays before the fade-out: until the last beat ends, or a silent
        scene's duration minus the fade-out."""
        if not self.beats:
            return max((self.spec.duration or 0.0) - self.outro, 0.1)
        return self.beat_starts()[-1]

    def _timing(self, info: ClipInfo, window: float) -> ClipTiming:
        """The trim, the speed (fitted to ``window`` with ``fit_duration``) and the loop; warns
        when the last frame would hold for long."""
        p = self.params
        timing = clip_timing(p, info, window)
        speed = timing.speed
        if not p.loop and window - timing.length > HOLD_WARNING:
            log.warning(
                "scene '%s': the clip plays %.1f s (at speed %.2g) but the scene runs %.1f s: its last frame holds for %.1f s (loop: true or fit_duration: true keep it moving)",
                self.spec.id, timing.length, speed, window, window - timing.length,
            )
        elif timing.length > window + 0.5:
            log.info("scene '%s': %.1f s of the clip's %.1f s are shown (the scene ends first)", self.spec.id, window, timing.length)
        return timing

    def end_fade(self) -> tuple[str, float] | None:
        """``fade_out``: the last frames fade to black."""
        seconds = self.params.fade_out
        return None if seconds is None else (FADE_OUT_COLOR, float(seconds))

    def _show_over(self, title: Mobject, when: TitleOver) -> None:
        """Add ``title`` (with its shadow) and fade it in and out by the scene's clock."""
        start = float(self.renderer.time)
        parts = list(title.family_members_with_points())
        full = [(m.get_fill_opacity(), m.get_stroke_opacity()) for m in parts]

        def show(mob: Mobject, dt: float) -> None:
            k = when.opacity(float(self.renderer.time) - start)
            for m, (fill, stroke) in zip(parts, full):
                m.set_fill(opacity=fill * k).set_stroke(opacity=stroke * k)

        show(title, 0.0)
        title.add_updater(show)
        self.add(title)

    def _match_previous(self) -> FrameTreatment | None:
        """The colour match and the dissolve with the clip of the scene before
        (``match_previous``); ``None``, with a warning, when the two frames at the cut are not a
        continuation."""
        cfg = self.project.config
        index = [s.id for s in cfg.scenes].index(self.spec.id)
        problem = match_previous_problem(cfg, index)
        if problem is not None:
            raise VidgenError(f"scene '{self.spec.id}': match_previous: {problem}")
        plan = self._video_plan or VideoPlan(self.project, int(render_config.frame_rate))
        treatment, measured = opening_treatment(self.project, plan, index, self.frame_width / self.frame_height)
        if treatment is None:
            log.warning("scene '%s': match_previous is skipped: %s", self.spec.id, measured)
        else:
            log.info("scene '%s': match_previous: %s", self.spec.id, measured)
        return treatment

    def _sound(self, path: Path, timing: ClipTiming | PacedTiming, window: float) -> None:
        """Mix the clip's own sound into the scene's (under the narration), unless muted."""
        p = self.params
        volume = p.volume if p.volume is not None else UNDER_NARRATION if self.beats else 1.0
        if not self.audio_enabled or p.mute or volume <= 0 or not self._img.info.audio:
            return
        with tempfile.TemporaryDirectory(prefix="vidgen_clip_") as folder:
            wav = Path(folder) / "clip.wav"
            settings: dict[str, float] = {"length": window + self.outro, "volume": volume, "fade": p.fade_out or self.outro}
            if isinstance(timing, PacedTiming):
                paced_audio(path, wav, timing, **settings)
            else:
                clip_audio(path, wav, timing, **settings)
            self.add_sound(str(wav))

    def _magnification(self) -> float:
        """How much closer than the whole frame the camera gets (focus steps, zoom actions): the
        clip is decoded that much sharper."""
        scales = [self.frame_width / cam[0] for cam in self._cameras if cam is not None]
        for beat in self.beats:
            for act in beat.actions:
                if act.action == "zoom":
                    scales.append(float((act.model_extra or {}).get("scale") or 3.0))
        return max([1.0, *scales])

    # ----- layout ------------------------------------------------------------------------------

    def _place(self, clip: ClipMobject) -> tuple[Mobject | None, Mobject | None]:
        """Lay out the clip, its title and caption; sets ``_picture``, ``_body`` (where callout
        labels may go) and ``_keep_off``. Returns the title and the caption (``None`` if absent)."""
        p = self.params
        if p.region == "bleed":
            return self._place_bleed(clip)
        area = self.safe_area
        title = None
        if p.title:
            title = chart_title(p.title, size="heading", area=self.safe_area)   # header band, 1.3x in a vertical frame
            area = area.below(title, gap=0.45)
        room = area if p.region in ("full", "body") else region(p.region, area)
        caption = None
        if p.caption:
            caption = fit_text(p.caption, room.width, room.height * 0.2, size=p.caption_size, color=p.caption_color)
            room = room.above(room.y0 + caption.height, gap=CAPTION_GAP)
        self._body = area
        fit = p.fit
        if fit == "auto":
            fit = self._auto_fit(clip)
            if fit == "cover":  # a (nearly) square part from the clip's middle, centred in the room
                side = min(room.width, room.height)
                cx, cy = room.center[0], room.center[1]
                room = Region(cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)
        self._picture = self._layout(room, fill=fit == "cover")
        clip.fit_box(clip.width, clip.height, fit)
        if caption is not None:
            caption.next_to(self._picture, DOWN, buff=CAPTION_GAP).set_x(clip.get_x())
            self._keep_off = self._keep_off + [Region(*caption.get_corner(DL)[:2], *caption.get_corner(UR)[:2]).inset(-0.1)]
        return title, caption

    def _auto_fit(self, clip: ClipMobject) -> str:
        """``fit: auto`` in a region: ``cover`` (a square crop) for a landscape clip without
        callouts in a vertical frame, else ``contain``."""
        info = clip.info
        landscape = info.width / max(info.height, 1) >= self.landscape_aspect
        return "cover" if self.is_portrait and landscape and not self.params.callouts() else "contain"

    def _place_bleed(self, clip: ClipMobject) -> tuple[Mobject | None, Mobject | None]:
        """The clip fills (``cover``) or fits (``contain``) the whole frame; the title and the
        caption sit on plates over it, inside the safe area."""
        p = self.params
        clip.fit_box(self.frame_width, self.frame_height, "contain" if p.fit == "auto" else p.fit).move_to(ORIGIN)
        self._picture = Group(clip)
        self._keep_off = []
        body = self.safe_area
        title = caption = None
        if p.title and p.title_over is not None:
            title = self._title_over_text(p.title)
        elif p.title:
            header = self.region("header")
            text = fit_text(p.title, header.width - 0.6, header.height - 0.2, size="heading", weight=BOLD, font=self.theme.font_for("heading"))
            title = self._plate(text)
            place(title, header, fit="none", align="top")
            body = body.below(title, gap=0.2)
        if p.caption:
            band = self.region("caption")
            text = fit_text(p.caption, band.width - 0.6, band.height * 1.5, size=p.caption_size, color=p.caption_color)
            caption = self._plate(text)
            place(caption, band, fit="none", align="bottom")
            body = body.above(caption, gap=0.2)
        self._body = body
        return title, caption

    def _title_over_text(self, words: str) -> Mobject:
        """``words`` in white in the middle of the frame with a soft shadow under them (no plate)."""
        safe = self.safe_area
        text = fit_text(words, safe.width * 0.8, safe.height * 0.4, size=TITLE_OVER_SIZE, color=TITLE_OVER_COLOR, font=self.theme.font_for("heading"))
        text.move_to(ORIGIN)
        below = DOWN * SHADOW_OFFSET * self.frame_height / 1080
        shadows = [text.copy().set_fill(SHADOW_COLOR, opacity=opacity).set_stroke(SHADOW_COLOR, width=width, opacity=opacity if width else 0.0).shift(below)
                   for width, opacity in reversed(SHADOW_LAYERS)]
        return Group(*shadows, text).set_z_index(3)

    def _plate(self, text: Mobject) -> Mobject:
        """``text`` on a rounded plate in the theme's surface colour (readable over any picture)."""
        return text_plate(text, self.theme.color("surface"))

    def _picture_entrance(self) -> list[Animation]:
        if self.params.region == "bleed":
            return [FadeIn(self._picture)]
        return super()._picture_entrance()

    # ----- callout areas -----------------------------------------------------------------------

    def _spec_area(self, c: CalloutSpec) -> tuple[list[float], str]:
        """Areas are written on the whole picture (fractions or pixels); the clip may show a
        crop of it (``cover``), so they are moved into the part shown, in fractions of it."""
        info = self._img.info
        area = [float(v) for v in c.area]
        if self.params.units == "px":
            area = [v / (info.width if k % 2 == 0 else info.height) for k, v in enumerate(area)]
        cx, cy, cw, ch = self._img.crop
        moved = [(area[0] - cx) / cw, (area[1] - cy) / ch]
        if len(area) == 4:
            moved += [area[2] / cw, area[3] / ch]
        return moved, "fraction"

    def _warn_cropped(self) -> None:
        """Warn about callout areas outside the part of the picture ``cover`` shows."""
        for n, (_, c) in enumerate(self.params.callouts(), start=1):
            a, _ = self._spec_area(c)
            x1, y1 = (a[0] + a[2], a[1] + a[3]) if len(a) == 4 else (a[0], a[1])
            if a[0] < -1e-3 or a[1] < -1e-3 or x1 > 1.001 or y1 > 1.001:
                log.warning("scene '%s': callout %d (%s) is partly outside the part of the clip that fit: cover shows", self.spec.id, n, c.kind)


def check_clip(project: Any, rel: str, field: str) -> list[str]:
    """Problems with a clip path param (missing file, unsupported type, not a video)."""
    path = project.root / rel
    if not path.is_file():
        return [f"{field}: file not found: {rel} (looked for {path})"]
    if path.suffix.lower() not in CLIP_SUFFIXES:
        return [f"{field}: unsupported video type {path.suffix!r} (use {', '.join(CLIP_SUFFIXES)})"]
    try:
        probe_clip(path)
    except VidgenError as exc:
        return [f"{field}: {exc}"]
    return []
