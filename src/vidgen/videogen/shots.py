"""Generated video shots of a project: each beat's ``generated_shot:``
resolved into one or more :class:`~vidgen.videogen.VideoRequest` s with their inputs, and the
dry-run plan of ``vidgen generate plan``.

- **Timing**: a shot covers its beat's window on the planned timeline (:mod:`vidgen.videoplan`:
  the beat's start to the next beat's start, at the video's frame rate). The model is asked for
  the shortest length it allows that covers it (:func:`~vidgen.videogen.models.snap_duration`;
  the clip is trimmed later); a beat longer than the model's longest clip is split into equal
  parts (``<beat>_p2``...). A model without lengths (heygen/avatar-iv) follows its audio: the
  beat's length is sent as nothing and priced in whole seconds. A ComfyUI workflow's lengths
  depend on the shot's ``fps:`` (:func:`shot_durations`: at most 121 frames, 1-5 s at 24 fps,
  2-10 s in even seconds at 12 fps).
- **Inputs** (made by :mod:`vidgen.videogen.inputs` into ``build/videogen/<shot>/``): the
  beat's voice cut to the part (``audio.mp3``; ``audio: mix``: the film's sound over the part), a
  silent low-resolution render of the part (``guide.mp4``; ``guide: final``: the finished render,
  ``guide.final.mp4``) or, on a ``3d`` scene with ``guide: depth | outline | mask``, that guide pass
  of the part (``guide.<pass>.mp4``), the render's first frame
  (``first_frame.png``); pictures of approved reference sheets
  (:mod:`vidgen.videogen.sheets`) and your own pictures. The first frame goes in as a frame image
  where the model lists ``first_frame``, else as a picture reference.
- **Prompt**: the kind's framing and the shot's ``prompt``, the setting, the characters' sheet
  words, the line said, what a guide pass is (:data:`GUIDE_PROMPTS`; a mask also lists the
  stand-ins' colours), the style sheet's words and "no on-screen text". A shot with a guide video
  leaves the framing to the guide: a talking shot says
  :data:`GUIDED_TALKING_FRAMING`, and the framing instructions of the characters' sheet words are
  left out (:func:`without_framing`; the plan notes what was left out). A no-guide shot of
  vidgen's ComfyUI workflow (:func:`is_no_guide_workflow`) sends ``Reference sheet: <sheet
  words>. Generated video: <its prompt as written>`` and nothing else.
- **Blocked**: a shot whose sheets are not approved, whose inputs are not made yet or no longer
  match what they were cut from (:mod:`vidgen.videogen.freshness`; a shot already cached or with
  an earlier job is reused free and only gets a note), or whose audio / video needs a hosted URL
  (``videogen.host: none``) is planned and priced but not ready to pay for. With ``inline_media: all`` (and no host) the audio / video would go inline, which
  OpenRouter refuses: that is a problem (``run --pay`` refuses it before sending).
- **Shared** (``videogen.host: quick_tunnel``): a paid run shares the shot's audio
  / video inputs (:attr:`Shot.shared`) through a Cloudflare quick tunnel while its job runs; the
  plan lists exactly those files and the tunnel's maximum lifetime; without ``cloudflared`` the
  shot is blocked with the install hints.
- **Earlier wording**: a guided shot paid for under the earlier prompt wording is blocked, not
  paid again by itself (:data:`EARLIER_WORDING_BLOCKED`).
- **Sound** (:attr:`Shot.sound`): ``mix`` (no sound asked of the model) or
  ``model`` (``generate_audio: true``): ``generated_shot.sound``, else
  ``videogen.models.<model>.sound``, else ``videogen.sound``. A model the list says cannot make
  sound is blocked, one it says nothing about gets a note.
- **Where the starting picture goes** (:attr:`Shot.first_frame_in`): ``frame``
  (a first frame image) or ``guide`` (spliced into the guide video, ``guide_name(kind,
  opening=True)``; no frame image is sent and the prompt starts with a role sentence where the
  model has a template). A shot that would send a true first frame and references to a model
  known to separate the modes is a problem (or a note when already paid for).
- **The last frame of another shot** (``first_frame: last_of:<shot id>``): the
  picture is cut from the take that shot shows (:func:`~vidgen.videogen.takes.chosen_take`) into
  ``build/videogen/<shot>/last_of.<source>.<take>.png``. An unknown shot, the shot itself or a
  cycle is a problem; a source with no take blocks the shot, so a run never pays for it in the
  same pass as the clip it starts from.
- **Chained parts**: in a split beat with a starting picture (any ``first_frame`` but ``none``),
  part 1 uses ``first_frame`` and every later part starts from the last frame of the part before
  it, as with ``last_of:`` (:func:`_link_last_of`).
- **A restyled first frame** (``first_frame: restyled``): the render's first
  frame made photoreal on the ComfyUI server (``first_frame.restyled.png``, made by
  ``vidgen generate inputs --guide``); it needs ``videogen.provider: comfyui``.
- **A drawn starting picture** (``first_frame: drawn``): ``first_frame_prompt:`` drawn by the
  image model on the ComfyUI server (:mod:`vidgen.videogen.drawn`, ``starts/<shot>/<seed>.png``,
  made by ``vidgen generate inputs``); until the picture of its ``first_frame_seed:`` is drawn from
  its current words the shot is blocked.
- **A painted starting picture** (``first_frame: painted``): the picture
  ``vidgen generate frames`` made from ``paint_first_frame:``; until it exists the shot is blocked.
- **Size**: the plan of a ready shot gives the request's size with its inline pictures (sent as
  smaller copies, :mod:`vidgen.videogen.pictures`, made here into ``build/videogen/pictures/``);
  over :data:`~vidgen.videogen.openrouter.MAX_INLINE_BYTES` is a problem.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from vidgen.config import DRAWN_FIRST_FRAME, PAINTED_FIRST_FRAME, RESTYLED_FIRST_FRAME, BeatConfig, FileRef, FirstFrameIn, GeneratedShot, SceneConfig, SoundChoice, VideoConfig
from vidgen.errors import VidgenError
from vidgen.project import Project, require_confined
from vidgen.videogen import COMFYUI_PROVIDER, MOCK_PROVIDER, MediaInput, VideoRequest, did_you_mean, request_hash
from vidgen.videogen.chain import lead_frames
from vidgen.videogen.ledger import BudgetState, Ledger, SubmitIntent, intent_refusal, intent_text
from vidgen.videogen.models import (
    TIER_SHORT_SIDE, Catalog, Estimate, RequestCheck, VideoModel, check_request, estimate, guide_opening_template, known_first_frame_with_references, money, snap_duration,
)
from vidgen.videogen.sheets import STYLE, Sheet, character_sheet, plan_sheets, style_sheet
from vidgen.videogen.subjects import PanelSources
from vidgen.videogen.takes import Take, chosen_take, is_reusable, load_picks, showable_takes, takes_of

#: Where the cut inputs of each shot are written, relative to the project (rebuilt any time).
INPUTS_DIR = Path("build") / "videogen"
#: Words that start each kind's prompt.
FRAMING: dict[str, str] = {
    "talking": "Talking close-up of {who}, facing the camera, speaking",
    "action": "Action shot",
    "establishing": "Establishing shot",
}
#: Replaces ``FRAMING["talking"]`` when the shot has a guide video: the guide decides where the
#: speaker is and which way they face, so the prompt must not ask for a close-up.
GUIDED_TALKING_FRAMING = "{who}, speaking"
NO_TEXT = "No on-screen text, captions, subtitles or logos"
#: Words that instruct how a picture is framed. Hyphenated forms ("self-centred") do not count.
_FRAMING_WORDS = re.compile(
    r"(?<![\w-])(?:cent(?:red|ered)|(?:centre|center|middle) of the (?:picture|frame|image|shot|screen)"
    r"|(?:whole|full)[- ]body|full[- ]length|close[- ]?up|head[- ]and[- ]shoulders|from head to (?:toe|foot)"
    r"|(?:front|side|back|rear|three[- ]quarter|profile)[- ]view|front[- ]facing|fac(?:es|ing) (?:the camera|forward)"
    r"|looking (?:at|into) the camera|in (?:the )?frame|waist[- ]up|(?:medium|wide)[- ]shot)(?![\w-])",
    re.IGNORECASE,
)
#: A clause naming any of these describes the character: it is kept even with framing words in it.
_APPEARANCE_WORDS = re.compile(
    r"\b(?:hair(?:ed)?|beard(?:ed)?|moustache|mustache|eyes?|eyebrows?|skin|freckles?|scars?|tattoos?|jackets?|coats?|raincoats?|"
    r"shirts?|blouses?|sweaters?|jumpers?|hoodies?|dress(?:es)?|skirts?|trousers|pants|jeans|shorts|suits?|uniforms?|"
    r"shoes|boots|sneakers|hats?|caps?|helmets?|scar(?:f|ves)|glasses|gloves)\b",
    re.IGNORECASE,
)
#: Clauses that only make a sheet picture clean ("exactly one character", "not a split image");
#: they are left out only next to a framing clause in the same sentence.
_SHEET_ONLY_CLAUSE = re.compile(
    r"^(?:(?:exactly|only|just)\s+)?(?:a\s+|one\s+)?(?:single\s+)?(?:character|person|figure|subject)(?:\s+only)?[,;.]?$"
    r"|^(?:alone|solo)[,;.]?$|^(?:not|no|never)\s",
    re.IGNORECASE,
)
#: What a guide pass is, said in the prompt when one is sent as the guide.
GUIDE_PROMPTS: dict[str, str] = {
    "depth": "The guide video is a depth map (near is white, far is dark): follow its layout and camera motion",
    "outline": "The guide video is an outline drawing (white edges on black): follow its shapes, layout and camera motion",
    "canny": "The guide video is an edge map (white edges on black) of the computer render of this shot: follow its shapes, layout and camera motion",
    "mask": "The guide video is a colour mask (each object one flat colour on black): follow its layout and motion",
    "final": (
        "The guide video is the finished computer render of this shot: keep its layout, framing, camera motion and timing, "
        "and remake it as real camera footage, with real light, surfaces and detail instead of a computer-graphics look"
    ),
}
#: What the prompt says of the film's sound sent with ``audio: mix``.
MIX_PROMPT = "The reference audio is the shot's soundtrack (narration and music): time the movement to it"
#: A mask guide's prompt lists the stand-ins' colours when the scene has at most this many.
MASK_NAMES_MAX = 4
#: What the plan says each guide is.
GUIDE_WHAT: dict[str, str] = {
    "render": "silent draft render",
    "final": "silent finished render of the beat",
    "canny": "canny edges of the beat's finished render",
    "depth": "depth pass of the beat's scene",
    "outline": "outline pass of the beat's 3D scene",
    "mask": "mask pass of the beat's 3D scene",
}
#: The problem of a shot whose voice or guide would go inline (OpenRouter answered HTTP 400
#: "Only HTTPS URLs are allowed" for an inline audio reference, Step 296).
INLINE_AUDIO_VIDEO_PROBLEM = (
    "audio/video references must be https URLs; OpenRouter refuses inline audio/video — "
    "remove `audio:`/`guide:` from the shot or host the files (videogen: {host: quick_tunnel})"
)
#: The blocked reason of a shot with audio / video inputs and no host.
NO_HOST_BLOCKED = (
    "audio / video inputs need a hosted URL (OpenRouter refuses inline audio / video): set videogen: {host: quick_tunnel} "
    "to share only this shot's files through a Cloudflare quick tunnel while its job runs (check it first, free: "
    "`vidgen generate host-test`)"
)
#: The blocked reason of a guided shot already paid for under the earlier prompt wording.
EARLIER_WORDING_BLOCKED = (
    "this guided shot was paid for already under vidgen's earlier prompt wording (close-up words and sheet framing words are no longer "
    "sent with a guide), so a run would pay for a new clip; not paid again by itself. The earlier take stays in the film. "
    "To pay for a new take with the new wording: set or change seed: on the shot, or change its prompt:"
)
#: The problem of a shot that sends a true first frame and references to a model that separates
#: the two modes.
FIRST_FRAME_WITH_REFERENCES_PROBLEM = (
    "{model} takes a first frame or references, never both: with this shot's first frame the job would be accepted and the voice, "
    "the guide and the pictures ignored (no error, the no-reference price). Set first_frame_in: guide to put the starting picture "
    "into the guide, or leave first_frame: out to send the references alone; videogen.models.{model}.first_frame_with_references: true "
    "overrides this"
)
#: What the plan says each sound setting is.
SOUND_WHAT: dict[str, str] = {
    "mix": "the take plays under vidgen's own voice and music, if the film has any; the model is asked for no sound",
    "model": "the model makes the clip's own sound and vidgen keeps it",
}
#: The role of the clip a ``continue_frames:`` shot starts from (the last N frames of the take it continues).
START_FRAMES_ROLE = "start_frames"
#: Picture files a shot may name in ``refs`` / ``first_frame``.
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


@dataclass(frozen=True)
class ShotInput:
    """One input of a shot: its ``role`` (``first_frame``, ``reference``, ``audio``, ``guide``),
    kind, file, what it is (``what``), whether it goes in as a frame image, whose reference
    sheet or character it shows (``owner``, for the role sentence), a ``shows:`` text that names
    no character (``shows``, written as given), and whether it is a style picture (``style``)."""

    role: str
    kind: str
    path: Path
    what: str
    frame: bool = False
    owner: str | None = None
    shows: str | None = None
    style: bool = False

    @property
    def label(self) -> str | None:
        """What the picture shows, as a prompt writes it (``None``: not labelled)."""
        return display_name(self.owner) if self.owner is not None else self.shows

    @property
    def ready(self) -> bool:
        """Whether the file exists."""
        return self.path.is_file()

    def media(self) -> MediaInput:
        """The input as sent."""
        return MediaInput(self.kind, path=self.path, frame_type="first_frame" if self.frame else None)  # type: ignore[arg-type]


@dataclass
class Shot:
    """One clip of a beat's ``generated_shot`` (a part of it when the beat is split)."""

    id: str
    scene_id: str
    beat: BeatConfig
    spec: GeneratedShot
    location: str
    start: float
    offset: float
    length: float
    part: int = 1
    parts: int = 1
    speaker: str | None = None
    characters: list[str] = field(default_factory=list)
    model: VideoModel | None = None
    duration: int | None = None
    resolution: str | None = None
    aspect_ratio: str | None = None
    inputs: list[ShotInput] = field(default_factory=list)
    prompt: str = ""
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    #: Where the shot's scene starts on the planned timeline (``start - scene_start``: the shot's
    #: time in its scene's render).
    scene_start: float = 0.0
    #: Where the shot's scene ends on the planned timeline (its fade-out and hold included).
    scene_end: float = 0.0
    #: With ``videogen.host: quick_tunnel``: the tunnel's maximum lifetime in minutes (``None``:
    #: nothing is shared, no host or no audio / video input).
    share_minutes: float | None = None
    #: The mock provider gives this shot's audio / video inputs fake addresses (nothing is shared).
    fake_addresses: bool = False
    #: The shot's resolved sound setting (``mix`` or ``model``).
    sound: SoundChoice = "mix"
    #: Where the shot's starting picture goes (``frame`` or ``guide``).
    first_frame_in: FirstFrameIn = "frame"
    #: ``first_frame_in: guide``: the starting picture put into the guide, and how long it
    #: dissolves into the guide (``opening_what`` says what the picture is, for the plan).
    opening_picture: Path | None = None
    opening_what: str = ""
    opening_dissolve_seconds: float = 0.0
    #: ``first_frame: last_of:``: the shot it starts from, the take that shot shows (``None``: no
    #: take yet) and the picture cut from that take (``None``: no take yet); with ``continue_frames:``
    #: the clip of that take's last N frames instead of the picture.
    last_of: str | None = None
    last_of_take: Take | None = None
    last_of_picture: Path | None = None
    #: The film's frame rate (the frames of a chained part, :mod:`vidgen.videogen.chain`).
    fps: int = 24
    #: A guided shot's prompt under the earlier wording, when it differs from :attr:`prompt` (else
    #: empty): what a clip paid for before the wording changed was asked with.
    earlier_prompt: str = ""
    #: ``sheet:``: the stylesheet picture sent with the guide (``None``: none, or the file is missing).
    sheet: Path | None = None
    #: ``subjects:``: the sheet's panel texts, built from the subjects' views (``None``: no subjects).
    subject_prompt: str | None = None

    @property
    def lead(self) -> int:
        """Frames the take starts before the part (a chained part, :func:`vidgen.videogen.chain.lead_frames`)."""
        return lead_frames(self.part, self.spec.first_frame_source)

    @property
    def starting_picture(self) -> Path | None:
        """The picture the clip should open on: the one in the guide, or the first frame image
        (``None``: no such picture; a picture sent only as a reference is not one)."""
        if self.opening_picture is not None:
            return self.opening_picture
        return next((i.path for i in self.inputs if i.frame), None)

    @property
    def shared(self) -> list[ShotInput]:
        """The inputs a paid run would share through the host (audio and video; pictures go inline)."""
        return [i for i in self.inputs if i.kind != "image"]

    @property
    def folder(self) -> str:
        """``build/videogen/<id>`` (as written in messages)."""
        return (INPUTS_DIR / self.id).as_posix()

    def request(self) -> VideoRequest | None:
        """The clip asked of the model (``None`` when the model is unknown)."""
        if self.model is None:
            return None
        start = next((i.media() for i in self.inputs if i.role == START_FRAMES_ROLE), None)
        return VideoRequest(
            model=self.model.id, prompt=self.prompt, duration=self.duration if self.duration is not None else max(1, math.ceil(self.length - 1e-9)),
            resolution=self.resolution, size=self.spec.size, aspect_ratio=self.aspect_ratio,
            frame_images=tuple(i.media() for i in self.inputs if i.frame),
            references=tuple(i.media() for i in self.inputs if not i.frame and i.role != START_FRAMES_ROLE), seed=self.spec.seed,
            generate_audio=self.sound == "model", sheet=MediaInput("image", path=self.sheet) if self.sheet is not None else None,
            fps=generation_fps(self.spec), start_frames=start, continue_frames=self.spec.continue_frames if start is not None else None,
        )

    @property
    def priced_seconds(self) -> float | None:
        """Seconds a model without lengths is priced for (the part, rounded up), else ``None``."""
        return float(math.ceil(self.length - 1e-9)) if self.duration is None else None


def generation_fps(spec: GeneratedShot) -> int | None:
    """The frame rate a shot's request asks its ComfyUI workflow to generate at: ``fps:`` when it is
    not the workflow's own (``None``: the workflow's own, so a shot with ``fps: 24`` keeps the key of one without)."""
    from vidgen.videogen.comfyui import find_workflow

    workflow = find_workflow(spec.model)
    return None if spec.fps is None or workflow is None or spec.fps == workflow.fps else spec.fps


def shot_durations(model: VideoModel, spec: GeneratedShot) -> tuple[int, ...] | None:
    """The clip lengths ``model`` makes for ``spec``: a ComfyUI workflow's at the shot's ``fps:``,
    else the model's list (``None``: it takes no length)."""
    from vidgen.videogen.comfyui import find_workflow

    workflow = find_workflow(model.id)
    return workflow.durations(spec.fps) if workflow is not None else model.durations


def guide_name(source: str, *, opening: bool = False) -> str:
    """The guide file of a shot: ``guide.mp4`` for the draft render, ``guide.<pass>.mp4`` for a
    guide pass of a ``3d`` scene; with ``opening``, the guide with the shot's starting picture
    (``guide.opening.mp4``, ``guide.<pass>.opening.mp4``, for ``first_frame_in: guide``)."""
    base = "guide" if source == "render" else f"guide.{source}"
    return f"{base}{'.opening' if opening else ''}.mp4"


#: The restyled first frame (``first_frame: restyled``), in the shot's folder.
RESTYLED_NAME = "first_frame.restyled.png"


def last_of_name(source: str, take: int, frames: int | None = None) -> str:
    """The picture cut from take ``take`` of shot ``source`` (in the folder of the shot using it);
    with ``frames`` (``continue_frames:``), the clip of that take's last ``frames`` frames."""
    return f"last_of.{source}.{take}.png" if frames is None else f"last_of.{source}.{take}.last{frames}.mp4"


def inputs_command(project: Project, guide: bool) -> str:
    """The command that cuts ``project``'s inputs (the free re-cut a blocked shot asks for)."""
    variant = f" --variant {project.variant}" if project.variant else ""
    return f"vidgen generate inputs{' --guide' if guide else ''}{variant}"


def _ratio(text: str) -> float:
    a, _, b = text.partition(":")
    return float(a) / float(b)


def video_ratio(config: VideoConfig) -> str:
    """The format's aspect ratio as ``9:16`` (reduced)."""
    w, h = config.format.width, config.format.height
    g = math.gcd(w, h)
    return f"{w // g}:{h // g}"


def pick_aspect(config: VideoConfig, model: VideoModel) -> str:
    """The model's listed aspect ratio nearest the video's (the video's own when none is listed)."""
    own = video_ratio(config)
    if not model.aspect_ratios:
        return own
    target = config.format.width / config.format.height
    usable = [r for r in model.aspect_ratios if ":" in r]
    return min(usable, key=lambda r: abs(math.log(_ratio(r) / target))) if usable else own


def lowest_resolution(model: VideoModel) -> str | None:
    """The model's lowest listed resolution tier (``None``: it lists none)."""
    if not model.resolutions:
        return None
    return min(model.resolutions, key=lambda r: TIER_SHORT_SIDE.get(r.lower(), 10**6))


def _speaker(config: VideoConfig, scene: SceneConfig, beat: BeatConfig) -> str | None:
    """The character whose voice says ``beat`` (the first one; ``None``: the narrator)."""
    from vidgen.voices import DEFAULT_VOICE

    voice = beat.voice or scene.voice or DEFAULT_VOICE
    return next((e.name for e in config.characters if e.voice is not None and e.voice == voice), None)


def _clean(text: str) -> str:
    return " ".join(text.split()).rstrip(".")


def display_name(name: str) -> str:
    """A character's name as a prompt writes it: ``old_tom`` -> ``Old Tom``."""
    return " ".join(w.capitalize() for w in name.split("_"))


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?", '."', '!"', '?"')) else text + "."


def quoted_line(text: str) -> str:
    """A beat's text as the prompt quotes it."""
    return '"' + " ".join(text.replace('"', "'").split()) + '"'


def without_framing(words: str) -> tuple[str, list[str]]:
    """``words`` (a character's sheet text) without its picture-framing instructions, and the
    pieces left out. A sentence with a framing clause loses its framing clauses and the clauses
    that only make the sheet picture clean; a sentence with none is kept as it is, and so is a
    clause that also describes the character, even with framing words in it."""
    kept_sentences: list[str] = []
    removed: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", words):
        clauses = re.split(r"(?<=[,;])\s+", sentence)
        if not any(_is_framing_clause(c) for c in clauses):
            kept_sentences.append(sentence)
            continue
        kept = [c for c in clauses if not _is_left_out(c)]
        removed.append(" ".join(c for c in clauses if _is_left_out(c)).rstrip(",;. "))
        if kept:
            kept_sentences.append(" ".join(kept).rstrip(",;. ") + ".")
    if not removed:
        return words, []
    return " ".join(kept_sentences).rstrip("."), removed


def _is_framing_clause(clause: str) -> bool:
    return bool(_FRAMING_WORDS.search(clause)) and not _APPEARANCE_WORDS.search(clause)


def _is_left_out(clause: str) -> bool:
    """Whether ``clause``, of a sentence with a framing clause, leaves the shot prompt."""
    return _is_framing_clause(clause) or (bool(_SHEET_ONLY_CLAUSE.search(clause.strip())) and not _APPEARANCE_WORDS.search(clause))


def shot_prompt(project: Project, shot: Shot, sheets: dict[str, Sheet | None]) -> str:
    """The prompt of ``shot`` (see the module docstring)."""
    return _prompt_text(project, shot, sheets, guided=shot.spec.guide_source is not None)


def is_no_guide_workflow(spec: GeneratedShot) -> bool:
    """Whether ``spec`` is a shot of vidgen's ComfyUI workflow with no guide (a first frame and a sheet)."""
    from vidgen.videogen.comfyui import find_workflow

    return spec.guide_source is None and find_workflow(spec.model) is not None


def _prompt_text(project: Project, shot: Shot, sheets: dict[str, Sheet | None], *, guided: bool) -> str:
    """The prompt; ``guided`` leaves framing to the guide (with ``False``, also a guided shot's
    prompt under the earlier wording: the guide sentence depends on the shot, not on this flag).
    A no-guide workflow shot's text is its ``prompt:`` as written, after the sheet's words."""
    spec = shot.spec
    sheet_prompt = spec.sheet_prompt or shot.subject_prompt
    if is_no_guide_workflow(spec):
        text = spec.prompt.strip()
        return f"{SHEET_HEAD}{_sentence(_clean(sheet_prompt))} {SHEET_TAIL}{text}" if sheet_prompt else text
    who = shot.speaker or (shot.characters[0] if shot.characters else None)
    framing = GUIDED_TALKING_FRAMING if guided and spec.kind == "talking" else FRAMING[spec.kind]
    head = framing.format(who=display_name(who) if who else "the speaker")
    parts = [f"{head}: {_clean(spec.prompt)}" if spec.prompt.strip() else head]
    if spec.setting:
        parts.append(f"Setting: {_clean(spec.setting)}")
    if shot.characters:
        described = []
        for name in shot.characters:
            sheet = sheets.get(name)
            words = (without_framing(sheet.notes)[0] if guided else sheet.notes) if sheet is not None else ""
            described.append(f"{display_name(name)} ({words})" if words else display_name(name))
        parts.append("Characters: " + "; ".join(described))
    if spec.line:
        parts.append(f"{display_name(shot.speaker) + ' says' if shot.speaker else 'Spoken over the shot'}: {quoted_line(shot.beat.text)}")
    guide = spec.guide_source
    if guide in GUIDE_PROMPTS:
        parts.append(GUIDE_PROMPTS[guide])
        if guide == "mask":
            parts += _mask_names(project, shot.scene_id)
    if spec.audio_source == "mix" and shot.first_frame_in != "guide":   # in a guide, the role sentence says it
        parts.append(MIX_PROMPT)
    style = project.config.style_sheet
    if style is not None and style.words():
        parts.append(f"Style: {style.words()}")
    parts.append(NO_TEXT)
    opening = _guide_opening_sentences(shot)
    text = " ".join(_sentence(p) for p in [*opening, *parts])
    return f"{SHEET_HEAD}{_sentence(_clean(sheet_prompt))} {SHEET_TAIL}{text}" if sheet_prompt else text


#: The start of the prompt of a shot with a ``sheet:`` (trial run T2c's format, 2026-11-25):
#: ``Reference sheet: <sheet_prompt>. Generated video: <the shot's prompt>``.
SHEET_HEAD = "Reference sheet: "
SHEET_TAIL = "Generated video: "
#: How far a sheet's aspect ratio may be from the clip's (1 %; it is scaled to the clip's size).
SHEET_ASPECT_TOLERANCE = 0.01


def _subjects_sheet(project: Project, shot: Shot, panels: PanelSources, size: tuple[int, int]) -> None:
    """Set ``shot.subject_prompt`` and, once composed from current panels, ``shot.sheet``; else
    block the shot with the command that makes what is missing. Panels not approved block it too
    (the sheet may still be composed, to look at)."""
    from vidgen.videogen.freshness import recorded_matches
    from vidgen.videogen.subjects import (
        SHEET_NAME, approve_command, background_picture, contact_path, is_approved, sheet_background, sheet_source, shot_panels, shot_sheet_prompt,
    )

    assert shot.spec.subjects is not None
    found = shot_panels(project, shot.spec.subjects)
    background = sheet_background(project, shot.spec.sheet_background, found)
    shot.subject_prompt = shot_sheet_prompt(found, *size, background)
    picture = background_picture(project, background)
    if picture is not None and not picture.is_file():
        shot.problems.append(f"{shot.location}.sheet_background: {background!r} is not black, location, a colour #rrggbb or a picture file of the project")
        return
    waiting = [f"{p.label}: {why}" for p in found if (why := panels.state(p)) is not None]
    if waiting:
        shot.blocked.append(f"sheet panels not ready ({'; '.join(waiting)}): run `vidgen generate subjects` (the image model on the ComfyUI server), "
                            f"then `{inputs_command(project, False)}` composes the sheet")
        return
    unapproved = [p for p in found if not is_approved(p)]
    if unapproved:
        names = list(dict.fromkeys(p.subject for p in unapproved))
        contacts = ", ".join(contact_path(project, n).relative_to(project.root).as_posix() for n in names)
        shot.blocked.append(f"sheet panels not approved ({', '.join(p.label for p in unapproved)}): look at {contacts}, then `{approve_command(names)}`")
    dest = project.root / INPUTS_DIR / shot.id / SHEET_NAME
    if not recorded_matches(dest, sheet_source(project, found, *size, background)):
        made = "is not composed from the current panels" if dest.is_file() else "is not composed yet"
        shot.blocked.append(f"the sheet {dest.relative_to(project.root).as_posix()} {made}: `{inputs_command(project, False)}` (free)")
        return
    shot.sheet = dest


def _sheet_input(project: Project, shot: Shot, panels: PanelSources | None = None) -> None:
    """Set ``shot.sheet`` from ``sheet:`` (a picture file with the clip's aspect ratio) or from
    ``subjects:`` (``panels``: their current sources), else a problem or a blocked reason."""
    from vidgen.pictures import upright_size
    from vidgen.videogen.comfyui import find_workflow

    spec, where = shot.spec, f"{shot.location}.sheet"
    workflow = find_workflow(spec.model)
    if spec.subjects is not None and workflow is not None and panels is not None:
        _subjects_sheet(project, shot, panels, workflow.size(shot.aspect_ratio, spec.size))
    if spec.sheet is None or workflow is None:
        return
    path = _picture(project, spec.sheet, where, shot.problems)
    if path is None:
        return
    try:
        sheet_w, sheet_h = upright_size(path)
    except OSError as exc:
        shot.problems.append(f"{where}: cannot read the picture {spec.sheet}: {exc}")
        return
    width, height = workflow.size(shot.aspect_ratio, spec.size)
    if abs(math.log((sheet_w / sheet_h) / (width / height))) > SHEET_ASPECT_TOLERANCE:
        shot.problems.append(
            f"{where}: {spec.sheet} is {sheet_w}x{sheet_h}, the clip {width}x{height}: make the sheet with the clip's aspect ratio "
            "(it is scaled to the clip's size; cropping would cut its panels)"
        )
        return
    shot.sheet = path



def _guide_opening_sentences(shot: Shot) -> list[str]:
    """The role sentences of a prompt, numbered by the actual order of the references
    (:attr:`ShotInput.label`, per kind). ``first_frame_in: guide``: the guide, the labelled
    pictures and the voice (none without a template or a guide). Otherwise only a shot whose
    ``refs`` label a picture (``{file, shows}``) gets a sentence, naming its labelled pictures."""
    in_guide = shot.first_frame_in == "guide"
    labelled = any(isinstance(value, FileRef) and value.shows for value in shot.spec.refs or [])
    template = guide_opening_template(shot.spec.model) if in_guide or labelled else None
    if template is None:
        return []
    video = audio = ""
    tokens: dict[str, list[str]] = {}
    images = videos = audios = 0
    for item in shot.inputs:
        if item.frame:
            continue
        if item.kind == "image":
            images += 1
            if item.label is not None:
                tokens.setdefault(item.label, []).append(template.image_token.format(n=images))
        elif item.kind == "video":
            videos += 1
            video = video or template.video_token.format(n=videos)
        elif item.kind == "audio":
            audios += 1
            audio = audio or template.audio_token.format(n=audios)
    if in_guide and not video:
        return []
    opens = template.opens_final if shot.spec.guide_source == "final" else template.opens
    sentences = [opens.format(video=video)] if in_guide else []
    shows = [template.shows.format(pictures=_joined(found), s="s" if len(found) == 1 else "", who=who) for who, found in tokens.items()]
    if shows:
        sentences.append(", ".join(shows))
    if audio and in_guide and shot.spec.audio_source == "mix":
        sentences.append(template.soundtrack.format(audio=audio))
    elif audio and in_guide:
        who = display_name(shot.speaker) if shot.speaker else "the narrator"
        sentences.append(template.voice.format(audio=audio, who=who))
    return sentences


def _joined(tokens: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join(tokens) if len(tokens) < 3 else f"{', '.join(tokens[:-1])} and {tokens[-1]}"


def _left_out_notes(shot: Shot, sheets: dict[str, Sheet | None]) -> list[str]:
    """A plan note for each character of a guided shot whose sheet words lost framing instructions."""
    notes = []
    for name in shot.characters:
        sheet = sheets.get(name)
        removed = without_framing(sheet.notes)[1] if sheet is not None else []
        if removed:
            left_out = "; ".join(f'"{r}"' for r in removed)
            notes.append(f"{display_name(name)}'s sheet words left out of this prompt, because the guide decides where the character is and how the shot is framed (the sheet itself is unchanged): {left_out}")
    return notes


def _paid_under_earlier_wording(root: Path, ledger: Ledger, provider: str, shot: Shot, request: VideoRequest) -> bool:
    """Whether a clip of ``shot`` under its earlier prompt wording was paid for (a clip or a take that
    ``provider`` can use, or a job of that request; ``request``'s inputs exist)."""
    from vidgen.videogen.run import clip_path, is_clip_reusable

    if not shot.earlier_prompt:
        return False
    key = request_hash(replace(request, prompt=shot.earlier_prompt))
    if is_clip_reusable(clip_path(root, key), provider):
        return True
    if any(t.info.get("key") == key and is_reusable(t.provider, provider) for t in takes_of(root, shot.id)):
        return True
    return any(j.request_hash == key and j.status in (None, "completed") for j in ledger.jobs())


def _mask_names(project: Project, scene_id: str) -> list[str]:
    """``["Mask colours: Ana #rrggbb, Ben #rrggbb"]`` for the stand-ins of ``scene_id`` (by
    name, else id) when there are 1 to :data:`MASK_NAMES_MAX`; else nothing. The colours are
    the mask pass's own (:func:`~vidgen.three_d.passes.mask_colors`: they depend only on the ids)."""
    from vidgen.three_d.passes import mask_colors
    from vidgen.three_d.spec import FLOOR_ID, Scene3DParams

    scene = project.scene(scene_id)
    try:
        params = Scene3DParams.model_validate(scene.params)
    except ValueError:   # the scene's own problem, reported by vidgen validate
        return []
    standins = [o for o in params.objects if o.shape == "standin"]
    if not standins or len(standins) > MASK_NAMES_MAX:
        return []
    objects = ([{"id": FLOOR_ID, "shape": "plane"}] if params.floor is not None else []) + [{"id": o.id, "shape": o.shape} for o in params.objects]
    colors = mask_colors({"objects": objects})
    return ["Mask colours: " + ", ".join(f"{o.name or display_name(o.id)} {colors[o.id]}" for o in standins)]


def _picture(project: Project, value: str, where: str, problems: list[str]) -> Path | None:
    path = project.root / value
    try:
        require_confined(path)
    except VidgenError as exc:
        problems.append(f"{where}: {exc}")
        return None
    if path.suffix.lower() not in PICTURE_SUFFIXES:
        problems.append(f"{where}: {value!r} is not a character, style or a picture file ({', '.join(PICTURE_SUFFIXES)})")
        return None
    if not path.is_file():
        problems.append(f"{where}: no picture {value} in the project")
        return None
    return path


def _sheet_of(name: str, sheets: dict[str, Sheet | None]) -> Sheet | None:
    if name not in sheets:
        return None
    return sheets[name]


def _default_refs(project: Project, shot: Shot) -> list[str | FileRef]:
    """The references of a shot without ``refs:``: none for a talking model (it animates one
    portrait), else the shot's characters and the style sheet."""
    if shot.spec.kind == "talking":
        return []
    return [*shot.characters, *([STYLE] if project.config.style_sheet is not None else [])]


def reference_inputs(
    project: Project, values: Sequence[str | FileRef], sheets: dict[str, Sheet | None], used: set[Path], needs: set[str], where: str, problems: list[str],
) -> list[ShotInput]:
    """The picture references of ``values`` (a ``refs:`` list) in order, each file once (``used``
    is filled; ``needs`` collects the sheets used; ``problems`` the bad entries, at ``where``)."""
    found: list[ShotInput] = []

    def add(path: Path, what: str, *, owner: str | None = None, shows: str | None = None, style: bool = False) -> None:
        if path not in used:
            found.append(ShotInput("reference", "image", path, what, owner=owner, shows=shows, style=style))
            used.add(path)

    names = {n for n in sheets if n != STYLE}
    for value in values:
        if isinstance(value, FileRef):
            path = _picture(project, value.file, where, problems)
            if path is None:
                continue
            owner = value.shows if value.shows in names else None
            label = f", shows {display_name(owner) if owner else value.shows}" if value.shows else ""
            add(path, f"your picture{label}", owner=owner, shows=None if owner else value.shows)
        elif value == STYLE:
            sheet = sheets.get(STYLE)
            if sheet is None:
                problems.append(f"{where}: style, but the video has no style_sheet:")
                continue
            if sheet.pictures:
                needs.add(STYLE)
            for picture in sheet.pictures:
                add(picture.request.path, f"style sheet, {picture.label}", style=True)
            for ref in project.config.style_sheet.references if project.config.style_sheet else []:
                path = _picture(project, ref, "style_sheet.references", problems)
                if path is not None:
                    add(path, "style reference", style=True)
        elif value in sheets:
            sheet = sheets[value]
            if sheet is None:
                problems.append(f"{where}: character {value!r} has no reference_sheet")
                continue
            needs.add(value)
            for picture in sheet.pictures:
                add(picture.request.path, f"{value} sheet, {picture.label}", owner=value)
        elif "/" not in value and "." not in value:
            listed = [n for n in sheets if n != STYLE]
            problems.append(f"{where}: unknown character {value!r}{did_you_mean(value, [*listed, STYLE])}; characters: {', '.join(listed) or 'none'}")
        else:
            path = _picture(project, value, where, problems)
            if path is not None:
                add(path, "your picture")
    return found


def _resolve_inputs(project: Project, shot: Shot, sheets: dict[str, Sheet | None]) -> None:
    """Fill ``shot.inputs`` and its problems / blocked reasons."""
    spec, folder, where = shot.spec, project.root / INPUTS_DIR / shot.id, shot.location
    frame_ok = shot.model is not None and shot.model.frame_types is not None and "first_frame" in shot.model.frame_types
    used: set[Path] = set()
    needs: set[str] = set()   # sheets the shot uses
    source = spec.first_frame_source
    first: Path | None = None
    what = ""
    if shot.last_of is not None or spec.last_of_shot is not None:   # last_of: or a chained part
        if shot.last_of_picture is not None and shot.last_of_take is not None and spec.continue_frames:
            shot.inputs.append(ShotInput(START_FRAMES_ROLE, "video", shot.last_of_picture,
                                         f"the last {spec.continue_frames} frames of shot {shot.last_of}, take {shot.last_of_take.number}"))
        elif shot.last_of_picture is not None and shot.last_of_take is not None:
            first, what = shot.last_of_picture, f"last frame of shot {shot.last_of}, take {shot.last_of_take.number}"
    elif source == "sheet":
        owner = shot.speaker if spec.kind == "talking" and shot.speaker else (shot.characters[0] if shot.characters else None)
        sheet = _sheet_of(owner, sheets) if owner else None
        if owner is None:
            problems = "a talking shot needs a speaker: the beat's voice belongs to no character" if spec.kind == "talking" else "first_frame: sheet needs a character in the shot"
            shot.problems.append(f"{where}: {problems} (set characters:, or first_frame: a picture file)")
        elif sheet is None:
            shot.problems.append(f"{where}: first_frame: sheet, but character {owner!r} has no reference_sheet (add one, or first_frame: a picture file)")
        else:
            first, what = sheet.paths[0], f"{owner} sheet, {sheet.pictures[0].label}"
            needs.add(owner)
    elif source == "render":
        first, what = folder / "first_frame.png", "first frame of the beat's render"
    elif source == RESTYLED_FIRST_FRAME:
        first, what = folder / RESTYLED_NAME, "first frame of the beat's render, restyled as a photograph"
    elif source == DRAWN_FIRST_FRAME:
        from vidgen.videogen.drawn import current_drawn, draw_command, drawn_path, drawn_seed

        seed = drawn_seed(shot)
        first = current_drawn(project, shot)
        if first is not None:
            what = f"the starting picture drawn from first_frame_prompt: (seed {seed})"
        else:
            shown = drawn_path(project, shot, seed).relative_to(project.root).as_posix()
            made = "is not drawn yet" if not drawn_path(project, shot, seed).is_file() else "was drawn from other words or another size"
            shot.blocked.append(f"first_frame: drawn: {shown} {made}: `{draw_command(shot)}` (the image model on the ComfyUI server, about 15-30 s a picture, "
                                "no money), then look at it")
    elif source == PAINTED_FIRST_FRAME:
        from vidgen.videogen.frames import painted_picture

        painted = painted_picture(project, shot, sheets)
        if painted is not None:
            first, what = painted, "the painted starting picture"
        else:
            shot.blocked.append(f"first_frame: painted, but this shot's picture is not painted yet: `vidgen generate frames --pay --shot {shot.id}` (a dry run without --pay shows it first), then look at it")
    elif source != "none":
        first = _picture(project, source, f"{where}.first_frame", shot.problems)
        what = "your picture"
    in_guide = shot.first_frame_in == "guide"
    if in_guide:   # the picture goes into the guide video: nothing is sent as a first frame
        shot.opening_picture, shot.opening_what = first, what
        if source == "none":
            shot.problems.append(f"{where}: first_frame_in: guide needs a starting picture (first_frame: a picture file, render or sheet)")
        if spec.guide_source is None:
            shot.problems.append(f"{where}: first_frame_in: guide needs a guide video to put the picture in (guide: true, final, depth, outline or mask)")
    elif first is not None:
        role = "first_frame" if frame_ok else "portrait" if spec.kind == "talking" else "first_frame"
        shot.inputs.append(ShotInput(role, "image", first, what, frame=frame_ok))
        used.add(first)
        if not frame_ok and shot.model is not None:
            shot.notes.append(f"{shot.model.id} lists no first-frame images: the {role.replace('_', ' ')} goes in as a picture reference")
    shot.inputs += reference_inputs(project, shot.spec.refs if shot.spec.refs is not None else _default_refs(project, shot), sheets, used, needs, f"{where}.refs", shot.problems)
    if spec.wants_audio:
        heard = "the film's sound (voice, music, effects)" if spec.audio_source == "mix" else "the beat's voice"
        shot.inputs.append(ShotInput("audio", "audio", folder / "audio.mp3", f"{heard}, {shot.length:.2f} s"))
    guide = spec.guide_source
    if guide is not None:
        opening = shot.opening_picture is not None
        about = f", opening on {what}" if opening else ""
        shot.inputs.append(ShotInput("guide", "video", folder / guide_name(guide, opening=opening), f"{GUIDE_WHAT[guide]}{about}, {shot.length:.2f} s"))
    if in_guide and not any(i.kind == "image" for i in shot.inputs) and shot.characters:
        shot.notes.append("no reference pictures go in with first_frame_in: guide: the model sees the characters only through the guide's opening; add refs: to send their sheets too")
    for owner in sorted(needs):
        sheet = sheets.get(owner)
        if sheet is not None and sheet.problem():
            shot.blocked.append(sheet.problem() or "")
    made_here = [i for i in shot.inputs if i.path.is_relative_to(project.root / INPUTS_DIR)]
    if any(not i.ready for i in made_here):
        shot.blocked.append(f"inputs not made yet: `{inputs_command(project, bool(guide) or source in ('render', RESTYLED_FIRST_FRAME))}`")
    if shot.shared and project.config.videogen.provider != COMFYUI_PROVIDER:   # ComfyUI gets the files themselves
        settings = project.config.videogen
        if settings.inline_media == "all" and settings.host != "quick_tunnel":
            shot.problems.append(f"{where}: {INLINE_AUDIO_VIDEO_PROBLEM}")
        elif settings.provider == MOCK_PROVIDER:
            shot.fake_addresses = True
        elif settings.host == "quick_tunnel":
            from vidgen.videogen.host import HostSettings, find_cloudflared

            shot.share_minutes = settings.host_max_minutes
            try:
                find_cloudflared(settings.cloudflared)
            except VidgenError as exc:
                shot.blocked.append(str(exc))
            lifetime = HostSettings.from_config(settings).lifetime_problem(settings.poll_timeout)
            if lifetime:
                shot.blocked.append(lifetime)
        else:
            shot.blocked.append(NO_HOST_BLOCKED)


def _check_sound(shot: Shot) -> None:
    """Fill the blocked reason or notes of a ``sound: model`` shot (:attr:`Shot.sound`) from its model's capability."""
    if shot.sound != "model" or shot.model is None:
        return
    model = shot.model
    if model.generate_audio is False:
        shot.blocked.append(
            f"sound: model, but {model.id} cannot make sound (the model list says generate_audio false): "
            "set sound: mix, or pick a model that can (`vidgen generate models --json`)"
        )
    elif model.generate_audio is None:
        shot.notes.append(f"{model.id} does not say whether it can make sound: generate_audio true is sent; the take may have no sound of its own")
    if shot.spec.place:
        shot.notes.append("sound: model: a placed take plays vidgen's mix, not the clip's sound; to hear the clip's sound use place: false and a video_clip scene")
    if shot.spec.line and not shot.spec.wants_audio:
        shot.notes.append("sound: model and a spoken line, but no voice input: the model invents the speaker's voice; set audio: beat to send the beat's voice")


def _first_frame_with_references_problem(shot: Shot, models: dict[str, Any]) -> str | None:
    """The problem of a shot sending a true first frame and references to a model known to
    separate the modes (:data:`FIRST_FRAME_WITH_REFERENCES_PROBLEM`), else ``None``; ``models``:
    ``videogen.models`` (an entry's ``first_frame_with_references`` overrides vidgen's record)."""
    if shot.model is None or not any(i.frame for i in shot.inputs) or all(i.frame for i in shot.inputs):
        return None
    entry = models.get(shot.model.id)
    takes_both = entry.first_frame_with_references if entry is not None and entry.first_frame_with_references is not None else known_first_frame_with_references(shot.model.id)
    if takes_both is not False:
        return None
    return f"{shot.location}: " + FIRST_FRAME_WITH_REFERENCES_PROBLEM.format(model=shot.model.id)


def _windows(project: Project, scene: SceneConfig, fps: int) -> list[float]:
    """Each beat's window (seconds from its start to the next beat's start, whole frames)."""
    from vidgen.overlap import beat_lines, beat_windows
    from vidgen.videoplan import beat_seconds

    lines = beat_lines(project, scene.beats, lambda b: beat_seconds(project, b.id, b.text))
    return [round(w.window * fps) / fps for w in beat_windows(lines, project.config.narration.pad, fps)]


def project_sheet_map(project: Project) -> dict[str, Sheet | None]:
    """Each character's reference sheet by name (``None``: it has none) and the style sheet."""
    sheets: dict[str, Sheet | None] = {e.name: character_sheet(project, e.name) for e in project.config.characters}
    if project.config.style_sheet is not None:
        sheets[STYLE] = style_sheet(project)
    return sheets


def project_shots(project: Project, catalog: Catalog | None) -> list[Shot]:
    """Every generated shot of ``project`` in video order. ``catalog``: the video model list
    (``None``: models are not checked; no lengths, no prices)."""
    from vidgen import extensions, registry
    from vidgen.videoplan import VideoPlan

    config = project.config
    fps = config.format.fps
    sheets = project_sheet_map(project)
    shots: list[Shot] = []
    # scene lengths need the scene types (their fade-out); inside a session they are registered
    registered = all(registry.find(spec.type) is not None for spec in config.scenes)
    with nullcontext() if registered else extensions.project_session(project):
        plan = VideoPlan(project, fps)
        for i, scene in enumerate(config.scenes):
            if not any(b.generated_shot is not None for b in scene.beats):
                continue
            slot = plan.scene(scene.id)
            windows = _windows(project, scene, fps)
            for j, (beat, beat_slot, window) in enumerate(zip(scene.beats, slot.beats, windows)):
                if beat.generated_shot is not None:
                    found = _beat_shots(project, scene, beat, f"scenes[{i}].beats[{j}].generated_shot", slot.start + beat_slot.start, window, catalog)
                    for shot in found:
                        shot.scene_start, shot.scene_end, shot.fps = slot.start, slot.start + slot.duration, fps
                    shots += found
        _link_last_of(project, shots, parts_known=catalog is not None)
        panels = PanelSources(project) if any(s.spec.subjects for s in shots) else None
        for shot in shots:
            _fill_shot(project, shot, sheets, panels)
    return shots


def _link_last_of(project: Project, shots: Sequence[Shot], *, parts_known: bool) -> None:
    """Find the source of every ``first_frame: last_of:`` shot among ``shots``: its problems (an
    unknown shot, itself, a cycle), or the take to cut from, or why it is blocked (also a mock take
    in a run that is not mock). A beat's id means its last part; ``parts_known`` false (no model
    list): ``<beat>_p<n>`` is taken on trust. A later part of a split beat with a starting picture
    starts from the part before it."""
    ids = {s.id: s for s in shots}
    last_part = {s.beat.id: s.id for s in shots}
    sources: dict[str, str] = {}
    for shot in shots:
        name = shot.spec.last_of_shot
        if name is None:
            continue
        source = name if name in ids else last_part.get(name)
        split = re.fullmatch(r"(.+)_p\d+", name)
        if source is None and not parts_known and split is not None and split[1] in last_part:
            source = name
        where = f"{shot.location}.first_frame"
        if source is None:
            shot.problems.append(f"{where}: last_of: no shot {name!r}{did_you_mean(name, list(ids))}; shots: {', '.join(ids) or 'none'}")
        elif (ids[source].beat.id if source in ids else source.rpartition("_p")[0]) == shot.beat.id:
            shot.problems.append(f"{where}: last_of:{name}: a shot cannot start from its own last frame")
        else:
            sources[shot.id] = source
    previous: dict[str, str] = {}   # beat id -> the id of its part seen last
    for shot in shots:
        before, previous[shot.beat.id] = previous.get(shot.beat.id), shot.id
        if shot.part > 1 and before is not None and shot.spec.first_frame_source != "none":
            sources[shot.id] = before
    for shot in shots:
        source = sources.get(shot.id)
        if source is None:
            continue
        chain, at = [shot.id], source
        while at in sources and at not in chain:
            chain.append(at)
            at = sources[at]
        if at == shot.id:
            shot.problems.append(f"{shot.location}.first_frame: last_of: these shots wait for each other's last frame: {' -> '.join([*chain, at])}")
            continue
        shot.last_of = source
        if shot.part > 1:
            shot.notes.append(f"part {shot.part} of {shot.parts}: starts from the last frame of part {shot.part - 1} (shot {source})")
        take = chosen_take(project.root, source)
        if take is None:
            why = "shows no take (none is picked, or every take has QA errors)" if takes_of(project.root, source) else "has no take yet"
            shot.blocked.append(
                f"first_frame: last_of:{source}: shot {source} {why}. Make it first (`vidgen generate run --pay --shot {source}`), look at the take, "
                "then plan this shot again: a run never pays for a shot and the clip it starts from in one pass"
            )
            continue
        if not is_reusable(take.provider, project.config.videogen.provider):
            shot.blocked.append(_mock_source_blocked(project.root, source, take))
            continue
        unpicked = _unpicked_takes(project.root, source) if shot.spec.last_of_shot is not None else 0
        if unpicked:
            shot.blocked.append(
                f"first_frame: last_of:{source}: shot {source} has {unpicked} takes and none is picked, so this shot would start "
                f"from the newest. Look at them (`vidgen generate takes --shot {source}`), pick one "
                f"(`vidgen generate pick --shot {source} --take N`), then plan this shot again"
            )
            continue
        shot.last_of_take, shot.last_of_picture = take, project.root / INPUTS_DIR / shot.id / last_of_name(source, take.number, shot.spec.continue_frames)


def _mock_source_blocked(root: Path, source: str, take: Take) -> str:
    """Why a run that is not mock does not start a shot from ``take``, the mock take shot ``source`` shows."""
    if all(t.is_mock for t in takes_of(root, source)):
        fix = f"Make a real take first (`vidgen generate run --pay --shot {source}`), look at it"
    else:
        fix = (f"Look at its other takes (`vidgen generate takes --shot {source}`), pick a real one "
               f"(`vidgen generate pick --shot {source} --take N`)")
    return (f"first_frame: last_of:{source}: shot {source} shows take {take.number}, a test clip of the mock provider, "
            f"so this shot would start from a test picture. {fix}, then plan this shot again")


def _unpicked_takes(root: Path, shot_id: str) -> int:
    """How many takes shot ``shot_id`` could show (:func:`~vidgen.videogen.takes.showable_takes`) when
    there are several and none is picked in ``takes/picks.json`` (0: one take, or a pick decides)."""
    if shot_id in load_picks(root):
        return 0
    showable = len(showable_takes(takes_of(root, shot_id)))
    return showable if showable > 1 else 0


def _fill_shot(project: Project, shot: Shot, sheets: dict[str, Sheet | None], panels: PanelSources | None) -> None:
    """Fill ``shot``'s inputs, its sound checks and its prompt (every shot id is known by now)."""
    _resolve_inputs(project, shot, sheets)
    _sheet_input(project, shot, panels)
    if shot.spec.paint_first_frame is not None:
        from vidgen.videogen.frames import paint_references

        shot.problems += paint_references(project, shot, sheets)[1]
    _check_sound(shot)
    shot.prompt = shot_prompt(project, shot, sheets)
    if shot.spec.guide_source is not None:
        earlier = _prompt_text(project, shot, sheets, guided=False)
        shot.earlier_prompt = earlier if earlier != shot.prompt else ""
        shot.notes += _left_out_notes(shot, sheets)


def _beat_shots(
    project: Project, scene: SceneConfig, beat: BeatConfig, where: str, start: float, window: float, catalog: Catalog | None,
) -> list[Shot]:
    """The shot(s) of ``beat``: ids, timing and model only (:func:`_fill_shot` does the rest)."""
    spec = beat.generated_shot
    assert spec is not None
    config = project.config
    problems: list[str] = []
    model = None
    if catalog is not None:
        try:
            model = catalog.find(spec.model)
        except VidgenError as exc:
            problems.append(f"{where}.model: {exc}")
    from vidgen.videogen.comfyui import guide_problem

    mismatch = None
    if model is not None:
        from vidgen.videogen.run import provider_mismatch

        if (model.provider == COMFYUI_PROVIDER) != (config.videogen.provider == COMFYUI_PROVIDER):
            mismatch = provider_mismatch(model.id, model.provider, config.videogen.provider)
            problems.append(f"{where}.model: {mismatch}")
    has_sheet = spec.sheet is not None or spec.subjects is not None
    if mismatch is None and (guided := guide_problem(spec.model, spec.guide_source, first_frame=spec.first_frame_source != "none", sheet=has_sheet)) is not None:
        problems.append(f"{where}.guide: {guided}")   # a workflow's own rule: checked without the model list too (vidgen validate)
    elif mismatch is None and is_no_guide_workflow(spec) and not spec.prompt.strip():
        problems.append(f'{where}.prompt: a no-guide shot sends its prompt: as written and nothing else: write it, starting with a film term ("Tracking shot from behind: ...")')
    if spec.first_frame in (RESTYLED_FIRST_FRAME, DRAWN_FIRST_FRAME) and (config.videogen.provider != COMFYUI_PROVIDER or (model is not None and model.provider != COMFYUI_PROVIDER)):
        problems.append(f"{where}.first_frame: {spec.first_frame} is made on the ComfyUI server: it needs videogen.provider: comfyui and a ComfyUI workflow model (ltx-2.3-union-control)")
    for key in ("sheet", "subjects"):
        if getattr(spec, key) is not None and config.videogen.provider != COMFYUI_PROVIDER:
            problems.append(f"{where}.{key}: the sheet goes to vidgen's ComfyUI workflow: it needs videogen.provider: comfyui")
    names = [e.name for e in config.characters]
    speaker = _speaker(config, scene, beat)
    for name in spec.characters or []:
        if name not in names:
            problems.append(f"{where}.characters: unknown character {name!r}{did_you_mean(name, names)}; characters: {', '.join(names) or 'none'}")
    chosen = [n for n in spec.characters if n in names] if spec.characters is not None else ([speaker] if speaker and spec.kind != "establishing" else [])
    if spec.kind == "talking" and spec.characters:
        speaker = chosen[0] if chosen else speaker
    parts = 1
    durations = shot_durations(model, spec) if model is not None else None
    if durations:
        parts = max(1, math.ceil(window / max(durations) - 1e-9))
    length = window / parts
    shots = []
    for k in range(parts):
        shot = Shot(
            id=beat.id if parts == 1 else f"{beat.id}_p{k + 1}", scene_id=scene.id, beat=beat, spec=spec, location=where,
            start=start + k * length, offset=k * length, length=length, part=k + 1, parts=parts, speaker=speaker,
            characters=chosen, model=model, problems=list(problems), sound=config.videogen.sound_for(spec.model, spec.sound),
            first_frame_in=config.videogen.first_frame_in_for(spec.model, spec.first_frame_in), opening_dissolve_seconds=config.videogen.first_frame_dissolve,
        )
        if model is not None:
            # a chained part's take starts its lead frames early (``config.format.fps``)
            lead = lead_frames(k + 1, spec.first_frame_source) / config.format.fps
            shot.duration = spec.duration or (snap_duration(length + lead, durations) if durations else None)
            shot.resolution = None if spec.size else spec.resolution or lowest_resolution(model)
            shot.aspect_ratio = spec.aspect_ratio or pick_aspect(config, model)
            if spec.continue_frames is not None and shot.duration is not None and spec.duration is None:
                from vidgen.videogen.comfyui import find_workflow

                workflow = find_workflow(spec.model)
                if workflow is not None and (wrong := workflow.continued_problem(workflow.frames(shot.duration), spec.continue_frames)) is not None:
                    shot.problems.append(f"{where}.continue_frames: {wrong}")
            if spec.duration is not None and spec.duration < length - 1e-6:
                shot.notes.append(f"duration: {spec.duration} s is shorter than the part ({length:.2f} s): the clip follows the start of the part's guide")
            if parts > 1 and k == 0:
                longest = max(durations or [0])
                at = f" at {spec.fps} fps" if spec.fps is not None and model.provider == COMFYUI_PROVIDER else ""
                shot.notes.append(f"the beat ({window:.2f} s) is longer than {model.id}'s longest clip{at} ({longest} s): split into {parts} parts; "
                                  f"for one clip, make the beat at most {longest} s (its words plus pause:)")
        if spec.first_frame == "none" and spec.first_frame_prompt is not None and k == 0:
            shot.notes.append("first_frame_prompt: is not used with first_frame: none (kept for first_frame: restyled)")
        shots.append(shot)
    return shots


def shot_problems(project: Project) -> list[tuple[str, str]]:
    """Config errors of the project's generated shots for ``vidgen validate`` (models are not
    looked up: ``vidgen generate plan`` checks them): unknown characters and pictures, a talking
    shot without a speaker or portrait. ``(location, message)`` pairs."""
    if not any(b.generated_shot is not None for s in project.config.scenes for b in s.beats):
        return []
    out = []
    seen = set()
    for shot in project_shots(project, None):
        for problem in shot.problems:
            if problem not in seen:
                seen.add(problem)
                location, _, message = problem.partition(": ")
                out.append((location, message))
    return out


# ----- the plan ------------------------------------------------------------------------------------


@dataclass
class ShotPlan:
    """A shot as ``vidgen generate plan`` shows it: the request, the model's checks, the estimate,
    the cache / earlier job, the request's size and what the budget has left after it (in plan
    order)."""

    shot: Shot
    request: VideoRequest | None = None
    check: RequestCheck = field(default_factory=RequestCheck)
    estimate: Estimate | None = None
    cached: bool = False
    previous_job: str | None = None
    left_after: float | None = None
    over_budget: bool = False
    #: Bytes of the request body with its inline pictures (``None``: inputs not all made yet).
    request_bytes: int | None = None
    #: The shot's cut inputs no longer match what they were cut from and a run would pay for it
    #: (the same text is in ``shot.blocked``); ``run --pay`` refuses (nothing sent or paid).
    changed_inputs: str | None = None
    #: The ledger's unresolved submit intent of this request (``shot.blocked`` says what to do):
    #: ``run --pay`` refuses, and the plan counts no new cost for the shot.
    unresolved_intent: SubmitIntent | None = None

    @property
    def cost(self) -> float:
        """What the shot would cost now (0 when cached or already paid; unknown counts 0)."""
        if self.cached or self.previous_job or self.unresolved_intent or self.estimate is None or self.estimate.cost is None:
            return 0.0
        return self.estimate.cost

    def lines(self, root: Path) -> list[str]:
        """The shot's lines of the plan."""
        shot, spec = self.shot, self.shot.spec
        end = shot.start + shot.length
        part = f", part {shot.part} of {shot.parts}" if shot.parts > 1 else ""
        r = self.request
        what = [spec.model, r.size or r.resolution if r else None, r.aspect_ratio if r else None]
        if not spec.place and shot.duration is not None:   # the beat's own span does not time the clip
            span = f"a clip of {shot.duration:g} s, not placed on the beat's time"
        else:
            span = f"{_clock(shot.start)}-{_clock(end)}, {shot.length:.2f} s"
        lines = [f"shot {shot.id} ({spec.kind}, scene {shot.scene_id}, beat {shot.beat.id}{part}, {span}): {', '.join(w for w in what if w)}"]
        if shot.model is not None:
            if shot.duration is None:
                lines.append(f"  length: follows the audio ({shot.length:.2f} s; {shot.model.id} takes no duration), priced as {shot.priced_seconds:g} s")
            else:
                trim = shot.duration - shot.length
                if not spec.place:
                    lines.append(f"  length: {shot.duration} s (place: false: the take keeps its whole length)")
                else:
                    lines.append(f"  length: asks for {shot.duration} s, trimmed to {shot.length:.2f} s later" if trim > 1e-6 else f"  length: {shot.duration} s")
                if (frames := _frames_line(shot)) is not None:
                    lines.append(frames)
        lines.append(f"  sound: {shot.sound} ({SOUND_WHAT[shot.sound]})")
        if shot.first_frame_in == "guide":
            shown = _shown(shot.opening_picture, root) if shot.opening_picture is not None else "none"
            lines.append(f"  starting picture: {shown} ({shot.opening_what or 'not chosen'}) goes into the guide, {shot.opening_dissolve_seconds:g} s dissolve; no first frame image is sent")
        for item in shot.inputs:
            role = item.role + (" (frame image)" if item.frame else " (reference)" if item.role in ("portrait", "first_frame") else "")
            lines.append(f"  {role}: {_shown(item.path, root)} ({item.what}{'' if item.ready else '; not made yet'})")
        if shot.sheet is not None:
            made = f"composed from subjects {', '.join(shot.spec.subjects)}, " if shot.spec.subjects else ""
            given = "given with the guide" if spec.guide_source is not None else "no guide: the clip follows the first frame, the sheet and the prompt"
            lines.append(f"  sheet: {_shown(shot.sheet, root)} ({made}stylesheet, {given}; its panels are described at the start of the prompt)")
        if shot.fake_addresses and not self.cached and not self.previous_job:
            lines.append("  mock provider: these inputs stay on this machine (fake addresses; nothing is shared)")
        if shot.share_minutes is not None and not self.cached and not self.previous_job:
            lines.append(
                f"  would share through a public Cloudflare quick tunnel, only while this shot's job runs (at most {shot.share_minutes:g} min; "
                "copies under random names behind a secret path; pictures are not shared, they go inline):"
            )
            lines += [f"    {_shown(i.path, root)} ({share_size(i)})" for i in shot.shared]
        if self.cached:
            lines.append("  cached: the clip is already made (nothing to pay); for another take, set or change the shot's seed:")
        if self.previous_job:
            lines.append(f"  job {self.previous_job} of this request was paid already: a run downloads it (not paid again)")
        if self.request_bytes is not None:
            from vidgen.videogen.openrouter import MAX_INLINE_BYTES

            lines.append(f"  request: {self.request_bytes / 1e6:.1f} MB with its inline pictures (vidgen sends at most {MAX_INLINE_BYTES / 1e6:.0f} MB)")
        if self.estimate is not None:
            cost = money(self.estimate.cost) if self.estimate.cost is not None else "unknown"
            lines.append(f"  estimate: {cost} ({self.estimate.basis})")
        if self.left_after is not None:
            lines.append(f"  budget left after this shot: {money(self.left_after)}" + (" (over the budget: refused)" if self.over_budget else ""))
        lines += [f"  note: {n}" for n in [*shot.notes, *self.check.notes]]
        lines += [f"  problem: {p}" for p in [*shot.problems, *self.check.problems]]
        lines += [f"  blocked: {b}" for b in shot.blocked]
        lines.append(f"  prompt: {shot.prompt}")
        return lines


def _frames_line(shot: Shot) -> str | None:
    """A ComfyUI workflow shot's frames as the plan shows them (``None``: no workflow)."""
    from vidgen.videogen.comfyui import find_workflow

    workflow = find_workflow(shot.spec.model)
    if workflow is None or shot.duration is None:
        return None
    fps = shot.spec.fps or workflow.fps
    frames = workflow.frames(shot.duration, fps)
    limit = f"at most {workflow.max_frames}: {workflow.lengths_text(fps)} s at {fps} fps"
    if (n := shot.spec.continue_frames) is not None:
        return (f"  frames: {frames + n - 1} at {fps} fps: the last {n} frames of shot {shot.last_of or shot.spec.last_of_shot}'s take, then {frames - 1} new ones "
                f"({(frames - 1) / fps:g} s; the take keeps all {frames + n - 1}; at most {workflow.max_frames})")
    if fps == workflow.fps:
        return f"  frames: {frames} at {fps} fps ({limit})"
    return (f"  frames: {frames} generated at {fps} fps ({limit}), doubled by RIFE in the same ComfyUI job "
            f"to {workflow.stored_frames(frames, fps)} at {workflow.fps} fps")


def _shown(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def share_size(item: ShotInput) -> str:
    """The size of a shared input as the plan prints it (``not made yet`` while missing)."""
    if not item.ready:
        return "not made yet"
    size = item.path.stat().st_size
    return f"{size / 1e6:.2f} MB" if size >= 100_000 else f"{size:,} bytes"


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


@dataclass
class VideoGenPlan:
    """The whole dry run: every shot, the sheets' pictures still to make, the budget."""

    shots: list[ShotPlan]
    budget: BudgetState
    sheets_cost: float = 0.0
    sheets_todo: int = 0
    sheets_unknown: int = 0
    sheet_lines: list[str] = field(default_factory=list)
    #: Ledger intents with no known outcome (of any request); they count in the budget at their estimate.
    unresolved_intents: list[SubmitIntent] = field(default_factory=list)
    #: Entries of the config that have no effect (a ``videogen.models`` id OpenRouter does not list).
    warnings: list[str] = field(default_factory=list)
    #: The subjects' sheet panels and whether each is current (none without ``subjects:``).
    subject_lines: list[str] = field(default_factory=list)

    @property
    def clips_cost(self) -> float:
        """Estimated US dollars of the clips still to pay for."""
        return sum(s.cost for s in self.shots)

    @property
    def total(self) -> float:
        """Clips and sheet pictures."""
        return self.clips_cost + self.sheets_cost

    def lines(self, root: Path) -> list[str]:
        """The text of ``vidgen generate plan``."""
        out: list[str] = []
        for shot in self.shots:
            out += shot.lines(root)
        if not self.shots:
            out.append("no generated shots (add generated_shot: to a beat)")
        out += self.sheet_lines
        out += self.subject_lines
        unknown = sum(1 for s in self.shots if s.estimate is None or s.estimate.cost is None)
        extra = f" (+ {unknown} of unknown price)" if unknown else ""
        sheets = f"; sheets: {self.sheets_todo} picture(s), estimated {money(self.sheets_cost)}" + (f" (+ {self.sheets_unknown} of unknown price)" if self.sheets_unknown else "")
        out.append(f"total: {len(self.shots)} shot(s), clips estimated {money(self.clips_cost)}{extra}{sheets}; together {money(self.total)}")
        left = self.budget.remaining_usd
        after = f", {money(max(0.0, left - self.total))} after this plan" if left is not None else ""
        out.append(f"{self.budget.text()}{after}" + (" - OVER THE BUDGET" if left is not None and self.total > left + 1e-9 else ""))
        out += [f"unresolved submit: {intent_text(i)}" for i in self.unresolved_intents]
        out += [f"warning: {w}" for w in self.warnings]
        blocked = sum(1 for s in self.shots if s.shot.blocked)
        problems = sum(1 for s in self.shots if s.shot.problems or s.check.problems)
        out.append(f"dry run: nothing was sent or paid; {blocked} shot(s) blocked, {problems} with problems")
        return out


def _unlisted_models(models: Iterable[str], catalog: Catalog) -> list[str]:
    """A warning for each ``videogen.models`` id the model list does not have (a typo has no effect)."""
    known = [m.id for m in catalog.models]
    return [f"videogen.models: OpenRouter lists no video model {m!r}{did_you_mean(m, known)}: its entry has no effect" for m in models if m not in known]


def _no_sheet_warnings(project: Project, shots: Sequence[Shot]) -> list[str]:
    """A warning for each shot of a ComfyUI workflow that takes a sheet but has no ``subjects:`` and no ``sheet:``."""
    from vidgen.videogen.comfyui import find_workflow

    if project.config.videogen.provider != COMFYUI_PROVIDER:
        return []
    return [
        f"shot {s.id}: no subjects: and no sheet:, so nothing keeps its subject looking the same across shots (`vidgen guide outputs`, section Stylesheets)"
        for s in shots
        if s.spec.subjects is None and s.spec.sheet is None and (w := find_workflow(s.spec.model)) is not None and w.takes_sheet
    ]


def plan_shots(
    project: Project, *, catalog: Catalog | None = None, budget_usd: float | None = None, shot_ids: Sequence[str] = (),
    lookup: object = None,
) -> VideoGenPlan:
    """The dry run of every generated shot (``shot_ids``: only those; an unknown one is an error
    with a did-you-mean) and of the sheet pictures still to make. Free: the public model lists
    may be fetched (``catalog`` / ``lookup`` replace them in tests); nothing is sent or paid. The
    only files written are the smaller copies of ready shots' pictures in ``build/videogen/pictures/``."""
    from vidgen.videogen.freshness import InputSources
    from vidgen.videogen.models import load_catalog
    from vidgen.videogen.openrouter import MAX_INLINE_BYTES, request_bytes
    from vidgen.videogen.run import _cap, ledger_path, plan_clip

    settings = project.config.videogen
    catalog = catalog if catalog is not None else load_catalog()
    shots = project_shots(project, catalog)
    if shot_ids:
        known = [s.id for s in shots]
        for wanted in shot_ids:
            if wanted not in known and not any(s.beat.id == wanted for s in shots):
                raise VidgenError(f"no generated shot {wanted!r}{did_you_mean(wanted, known)}; shots: {', '.join(known) or 'none'}")
        shots = [s for s in shots if s.id in shot_ids or s.beat.id in shot_ids]
    ledger = Ledger(ledger_path(project.root, settings.provider))
    budget = BudgetState(_cap(settings, budget_usd), ledger.spent())
    sheets = plan_sheets(project, lookup=lookup, ledger=ledger)  # type: ignore[arg-type]
    sheet_cost, sheet_unknown = sheets.cost
    from vidgen.videogen.sheets import sheet_lines

    plan = VideoGenPlan(
        [], budget, sheet_cost, len(sheets.plan.todo), sheet_unknown, sheet_lines(sheets, project.root, prompts=False)[:-1] if sheets.sheets else [],
        ledger.unresolved_intents(), _unlisted_models(settings.models, catalog),
    )
    if project.config.subjects:
        from vidgen.videogen.subjects import panel_lines

        plan.subject_lines = panel_lines(project, PanelSources(project))
    plan.warnings += _no_sheet_warnings(project, shots)
    left = budget.remaining_usd - sheet_cost if budget.remaining_usd is not None else None
    sources = InputSources(project)
    for shot in shots:
        item = ShotPlan(shot, shot.request())
        modes_problem = _first_frame_with_references_problem(shot, settings.models)
        if item.request is not None and shot.model is not None:
            if all(i.ready for i in shot.inputs):
                clip = plan_clip(project.root, settings, item.request, catalog=catalog, budget_usd=budget_usd, duration=shot.priced_seconds)
                item.cached = clip.cached
                item.previous_job = clip.previous_job.job_id if clip.previous_job is not None else None
                item.unresolved_intent = clip.unresolved_intent
                if clip.unresolved_intent is not None:
                    shot.blocked.append(intent_refusal(clip.unresolved_intent))
                elif not clip.cached and clip.previous_job is None and _paid_under_earlier_wording(project.root, ledger, settings.provider, shot, item.request):
                    shot.blocked.append(EARLIER_WORDING_BLOCKED)
                item.check = clip.check
                item.estimate = clip.estimate or estimate(item.request, shot.model, duration=shot.priced_seconds)
                if not clip.cached and shot.model.provider != COMFYUI_PROVIDER:
                    item.request_bytes = request_bytes(item.request, project.root)
                    if item.request_bytes > MAX_INLINE_BYTES:
                        shot.problems.append(
                            f"{shot.location}: the request is {item.request_bytes / 1e6:.1f} MB with its inline pictures, more than vidgen "
                            f"sends ({MAX_INLINE_BYTES / 1e6:.0f} MB): use fewer or smaller pictures (refs:)"
                        )
            else:
                item.check = check_request(item.request, shot.model)
                item.estimate = estimate(item.request, shot.model, duration=shot.priced_seconds)
        if modes_problem is not None:
            if item.cached or item.previous_job or EARLIER_WORDING_BLOCKED in shot.blocked:   # already paid for: reused free, nothing new is lost
                shot.notes.append(f"{modes_problem} (this clip is already paid for: it is reused free)")
            else:
                shot.problems.append(modes_problem)
        stale = sources.stale(shot)
        if stale is not None and (item.cached or item.previous_job):
            shot.notes.append(stale.reuse_note)
        elif stale is not None:
            item.changed_inputs = stale.blocked
            shot.blocked.append(stale.blocked)
        if left is not None:
            left -= item.cost
            item.left_after = max(0.0, left)
            item.over_budget = left < -1e-9
        plan.shots.append(item)
    return plan


__all__ = [
    "EARLIER_WORDING_BLOCKED", "FIRST_FRAME_WITH_REFERENCES_PROBLEM", "project_sheet_map", "reference_inputs", "GUIDED_TALKING_FRAMING", "GUIDE_PROMPTS", "INPUTS_DIR", "is_no_guide_workflow", "NO_HOST_BLOCKED", "RESTYLED_NAME", "Shot", "ShotInput", "ShotPlan", "VideoGenPlan", "lowest_resolution", "guide_name", "inputs_command", "last_of_name", "pick_aspect", "plan_shots", "project_shots", "quoted_line",
    "shot_problems", "shot_prompt", "video_ratio", "without_framing",
]
