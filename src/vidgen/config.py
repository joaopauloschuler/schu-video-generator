"""Pydantic v2 models for ``video.yaml``.

These models validate *structure* only. Whether a scene ``type`` is registered and whether its
``params`` match the scene's ``Params`` model is checked later, once extensions are loaded.

Use :func:`parse_config` to turn a raw mapping into a :class:`VideoConfig`; it converts pydantic
errors into a readable :class:`~vidgen.errors.VidgenError`.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, NamedTuple, Union

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
    ModelWrapValidatorHandler,
    PlainSerializer,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    PrivateAttr,
    ValidationError,
    WithJsonSchema,
    field_serializer,
    field_validator,
    model_validator,
)

from vidgen.errors import Problem, VidgenError
from vidgen.languages import LANGUAGE_TAG_PATTERN, normalize_language
from vidgen.references import cite_index, normal_doi, normal_isbn, normal_pmid, normal_url
from vidgen.text_units import estimated_words, text_columns, timing_units
from vidgen.validation import format_location, found_errors
from vidgen.voicesounds import VoiceSound, take_out_sounds
from vidgen.word_anchors import ACTION_ANCHOR_PATTERN, MAX_FRACTION, is_word_anchor, parse_word_anchor, time_beat_anchors, time_config_anchors
from vidgen.yamlload import refuse_changed_number

ID_PATTERN = r"^[A-Za-z0-9_]+$"
HEX_COLOR_PATTERN = r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$"

#: An action target name: ``name``, ``name3``, ``name1.part2`` or ``kind:label``.
TARGET_NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*(?::.+)?$"

Identifier = Annotated[str, Field(pattern=ID_PATTERN)]
HexColor = Annotated[str, Field(pattern=HEX_COLOR_PATTERN)]
#: A theme colour token (``secondary``) or a hex colour; the token is checked by ``vidgen validate``.
ColorRef = Annotated[str, Field(pattern=r"^(?:#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})|[A-Za-z0-9_]+)$")]
#: A positive font size (pydantic would put a non-standard ``gt`` into the JSON Schema of the union).
Size = Annotated[int | float, Field(gt=0), WithJsonSchema({"type": "number", "exclusiveMinimum": 0})]
#: A font role's family: a token (``sans``, ``serif``, ``mono``) or a font family name.
FontChoice = Annotated[str, Field(min_length=1)]
#: JSON Schema hint for even pixel sizes (the check itself is ``FormatConfig._even``).
_EVEN = {"multipleOf": 2}
#: A BCP-47 language tag (``en``, ``pt-BR``), normalised to the usual case.
LanguageTag = Annotated[str, Field(pattern=LANGUAGE_TAG_PATTERN), AfterValidator(normalize_language)]
#: An ElevenLabs ``language_code`` (ISO 639-1, e.g. ``pt``), or ``false``: never send one.
LanguageCode = Annotated[str, Field(pattern=r"^[A-Za-z]{2,3}$")] | Literal[False]


class _Strict(BaseModel):
    """Base for structural models: unknown keys are an error (typo protection)."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)


class FormatConfig(_Strict):
    """Resolution and frame rate of a render."""

    width: PositiveInt = Field(default=1920, json_schema_extra=_EVEN)
    """Width in pixels (even)."""
    height: PositiveInt = Field(default=1080, json_schema_extra=_EVEN)
    """Height in pixels (even)."""
    fps: PositiveInt = 30
    """Frames per second."""

    @field_validator("width", "height")
    @classmethod
    def _even(cls, value: int) -> int:
        return _even_pixels(value)


def _even_pixels(value: int) -> int:
    # H.264 in yuv420p needs even sizes; Manim's encoder crashes on odd ones.
    if value % 2:
        raise ValueError(f"must be an even number of pixels (got {value}; H.264 video needs even sizes)")
    return value


#: A preview's shorter side in pixels and its frame rate when ``preview:`` does not set them.
PREVIEW_SHORT_SIDE = 480
PREVIEW_FPS = 15
#: How far the shapes of ``preview`` and ``format`` may differ (ratio of the aspect ratios) without a warning.
PREVIEW_SHAPE_TOLERANCE = 1.05


class PreviewConfig(FormatConfig):
    """Resolution and frame rate of a preview (`vidgen render --preview`); unset keys follow the video's format."""

    width: PositiveInt = Field(default=854, json_schema_extra=_EVEN)
    """Width in pixels (even); unset: from height at the format's shape, or 480 pixels on the shorter side when height is unset too (854x480 for 16:9, 480x854 for 9:16; never larger than the format)."""
    height: PositiveInt = Field(default=480, json_schema_extra=_EVEN)
    """Height in pixels (even); unset: from width at the format's shape, or as width says when both are unset."""
    fps: PositiveInt = PREVIEW_FPS
    """Frames per second; unset: 15 (the format's when lower)."""


def _nearest_even(pixels: float) -> int:
    return max(2, 2 * round(pixels / 2))


def _scaled_size(video: FormatConfig, short_side: int) -> tuple[int, int]:
    """Width and height at ``video``'s shape with ``short_side`` pixels on the shorter side (even sizes, never larger than ``video``)."""
    video_short, video_long = sorted((video.width, video.height))
    short = min(short_side, video_short)
    long_side = _nearest_even(short * video_long / video_short)
    return (long_side, short) if video.width >= video.height else (short, long_side)


def _filled_preview(preview: FormatConfig, video: FormatConfig) -> PreviewConfig:
    """``preview`` with the keys it does not set taken from ``video``'s shape and frame rate; they
    stay unset in ``model_fields_set``, so filling again (another format) derives them anew."""
    given = set(preview.model_fields_set)
    width, height = preview.width, preview.height
    if not given & {"width", "height"}:
        width, height = _scaled_size(video, PREVIEW_SHORT_SIDE)
    elif "width" not in given:
        width = _nearest_even(height * video.width / video.height)
    elif "height" not in given:
        height = _nearest_even(width * video.height / video.width)
    fps = preview.fps if "fps" in given else min(PREVIEW_FPS, video.fps)
    return PreviewConfig.model_construct(_fields_set=given, width=width, height=height, fps=fps)


def preview_warnings(config: VideoConfig) -> list[str]:
    """A warning when ``preview`` has another shape than ``format`` (over 5 %): previews and lint
    then lay out a frame the final video does not have."""
    video, preview = config.format, config.preview
    ratio = (preview.width * video.height) / (preview.height * video.width)
    if max(ratio, 1 / ratio) <= PREVIEW_SHAPE_TOLERANCE:
        return []
    return [
        f"preview is {preview.width}x{preview.height}, another shape than format {video.width}x{video.height}: previews and lint "
        "show a layout the final video does not have; remove `preview` (it then follows the format), or set it to the format's "
        "shape (in the variant, when the variant sets `format`)"
    ]


#: A draft's shorter side in pixels and its frame rate when ``draft:`` does not set them.
DRAFT_SHORT_SIDE = 240
DRAFT_FPS = 8


class DraftConfig(_Strict):
    """Resolution and frame rate of a draft (`vidgen render --draft`); unset keys follow the video's format."""

    width: PositiveInt | None = Field(default=None, json_schema_extra=_EVEN)
    """Width in pixels (even; give height too); default: 240 pixels on the shorter side at the format's shape (426x240 for 16:9, 240x426 for 9:16)."""
    height: PositiveInt | None = Field(default=None, json_schema_extra=_EVEN)
    """Height in pixels (even; give width too)."""
    fps: PositiveInt | None = None
    """Frames per second; default 8 (the format's when lower)."""

    @field_validator("width", "height")
    @classmethod
    def _even(cls, value: int | None) -> int | None:
        return None if value is None else _even_pixels(value)

    @model_validator(mode="after")
    def _both_sides(self) -> DraftConfig:
        if (self.width is None) != (self.height is None):
            raise ValueError("give both width and height, or neither (the draft then keeps the format's shape)")
        return self


def draft_format(video: FormatConfig, draft: DraftConfig | None = None) -> FormatConfig:
    """The format of a draft of a video in the ``video`` format: ``draft``'s size and frame rate
    where set, else :data:`DRAFT_SHORT_SIDE` pixels on the shorter side at the video's shape (even
    sizes, never larger than the video) and :data:`DRAFT_FPS` (never more than the video's)."""
    draft = draft or DraftConfig()
    fps = draft.fps if draft.fps is not None else min(DRAFT_FPS, video.fps)
    if draft.width is not None and draft.height is not None:
        return FormatConfig(width=draft.width, height=draft.height, fps=fps)
    width, height = _scaled_size(video, DRAFT_SHORT_SIDE)
    return FormatConfig(width=width, height=height, fps=fps)


class DrawingConfig(_Strict):
    """How cartoons are drawn: outline weight, shading, a paper texture; unset keys
    follow the video's ``drawing:`` (on a stage scene), else the defaults."""

    outline: Literal["thin", "normal", "bold"] | None = None
    """Outline weight of every stroke on stage scenes (characters, props, sets, effects, bubbles) and of a host: thin (0.6x, never under one pixel), normal (as drawn), bold (1.7x); default normal."""
    shading: Literal["flat", "soft"] | None = None
    """flat: filled shapes in one colour; soft: characters' and props' filled shapes lighter at the top and darker at the bottom (the outline and the silhouette unchanged); default flat; drafts draw flat."""
    texture: Literal["none", "paper", "storybook"] | None = None
    """A still grain over each stage scene's frame, under the overlays and captions: none, paper (fine grain), storybook (stronger grain, blotches and darker corners); default none; drafts have none."""
    seed: int | None = Field(default=None, ge=0)
    """Seed of the texture's grain (the same seed and frame size give the same grain); default 0."""


class ThemeConfig(_Strict):
    """Theme values from the config.

    Only the values written in the config are stored here (unset values are ``None``/empty);
    :class:`vidgen.theme.Theme` merges them over the preset and the defaults.
    """

    preset: Identifier | None = None
    """Theme preset (built-in: see `vidgen list-themes`, or a project preset); values set here win over it."""
    background: HexColor | None = None
    """Background color (hex); default: the preset's, else #0E1116."""
    font: str | None = Field(default=None, min_length=1)
    """Sans font family (body text and roles without their own); default: the preset's, else Inter (bundled)."""
    font_serif: str | None = Field(default=None, min_length=1)
    """Serif font family (font role token `serif`); default: the preset's, else Source Serif 4 (bundled)."""
    font_mono: str | None = Field(default=None, min_length=1)
    """Monospace font family (token `mono`, code listings); default: the preset's, else JetBrains Mono NL (bundled)."""
    fonts: dict[Identifier, FontChoice] = Field(default_factory=dict)
    """Font per role (heading, quote, quote_mark, code, body...): sans, serif, mono or a family name; merged over the preset's."""
    code_style: str | None = None
    """Pygments style of code listings; default: the preset's, else github-dark."""
    colors: dict[Identifier, HexColor] = Field(default_factory=dict)
    """Color tokens (name: hex) merged over the defaults; projects may add any name."""
    palette: list[HexColor] | None = Field(default=None, min_length=1)
    """Ordered series colors (charts, groups); replaces the default palette."""
    sizes: dict[Identifier, Size] = Field(default_factory=dict)
    """Font size tokens (name: points) merged over the defaults; projects may add any name."""
    scale: Literal["compact", "standard", "large", "auto"] | None = None
    """Type scale (the six built-in sizes); default: the preset's, else auto (large in portrait video, else standard)."""

    @field_validator("code_style")
    @classmethod
    def _known_style(cls, value: str | None) -> str | None:
        if value is not None:
            from vidgen.presets import check_code_style

            check_code_style(value)
        return value


class VoiceSettings(_Strict):
    """ElevenLabs ``voice_settings``."""

    stability: float = Field(default=0.55, ge=0, le=1)
    """ElevenLabs stability (0-1)."""
    similarity_boost: float = Field(default=0.75, ge=0, le=1)
    """ElevenLabs similarity boost (0-1)."""
    style: float = Field(default=0.0, ge=0, le=1)
    """ElevenLabs style exaggeration (0-1)."""
    use_speaker_boost: bool = True
    """ElevenLabs speaker boost."""


#: The built-in emotions (:data:`vidgen.emotions.EMOTIONS`; a test keeps the two equal).
EmotionName = Literal[
    "neutral", "happy", "excited", "sad", "angry", "worried", "scared", "surprised", "calm", "doubtful", "sleepy", "whisper", "shout",
]


class EmotionConfig(_Strict):
    """``emotion:`` as a mapping: a built-in emotion with some of its numbers changed."""

    like: EmotionName = "neutral"
    """The built-in emotion to start from."""
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    """Factor on the voice's speed (0.5-2); default the emotion's."""
    pitch: float | None = Field(default=None, ge=-3.0, le=3.0)
    """Pitch shift in semitones (-3 to 3; the length is kept); default the emotion's."""
    gain: float | None = Field(default=None, ge=-12.0, le=6.0)
    """Loudness change in dB (-12 to 6; a boost is soft-limited below full scale); default the emotion's."""
    pauses: float | None = Field(default=None, ge=0.25, le=3.0)
    """Factor on the pauses at commas and full stops inside the line (0.25-3; Kokoro English); default the emotion's."""


#: ``emotion:``: a built-in emotion's name or ``{like, speed, pitch, gain, pauses}``.
EmotionSetting = Union[EmotionName, EmotionConfig]

#: The voice effects (:data:`vidgen.voice_effects.VOICE_EFFECTS`; a test keeps the two equal).
VoiceEffectName = Literal["deep", "high", "robot", "radio", "chorus", "echo", "hall", "otherworldly"]


class VoiceEffectConfig(_Strict):
    """``effect:`` as a mapping: presets with their strength and a pitch of your own."""

    use: Union[VoiceEffectName, list[VoiceEffectName]] = Field(default_factory=list)
    """The preset or presets (deep, high, robot, radio, chorus, echo, hall, otherworldly); none: only the pitch."""
    pitch: float | None = Field(default=None, ge=-12.0, le=12.0)
    """Pitch shift in semitones (-12 to 12; the length is kept); default deep's -4, high's +4, otherworldly's -3, else 0."""
    amount: float | None = Field(default=None, ge=0.0, le=1.0)
    """How strong the echo, hall, chorus and robot are (0-1); default 0.5."""


#: ``effect:``: a preset's name, a list of presets, or ``{use, pitch, amount}``.
VoiceEffectSetting = Union[VoiceEffectName, list[VoiceEffectName], VoiceEffectConfig]

#: Named stereo positions of ``pan:`` (:data:`vidgen.staging.POSITIONS`; a test keeps the two equal).
PanPosition = Literal["far_left", "left", "centre", "center", "right", "far_right"]
#: ``pan:``: -1 (left) to 1 (right), or a named position.
PanSetting = Union[Annotated[float, Field(ge=-1, le=1)], PanPosition]


class PanMove(_Strict):
    """A beat's ``pan:`` as a move across its line (a speaker walking)."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    from_: PanSetting = Field(alias="from")
    """Where the voice is as the line starts: -1 (left) to 1 (right), or far_left, left, centre, right, far_right."""
    to: PanSetting
    """Where it is as the line ends (an eased move between the two)."""


#: Room presets of ``room:`` (:data:`vidgen.staging.ROOMS`; a test keeps the two equal).
RoomName = Literal["none", "small_office", "corridor", "hall", "outdoors", "car", "phone"]
#: The ambience beds a scene, a section or a beat may name (:data:`vidgen.ambience.AMBIENCE_BEDS`;
#: a test keeps the two equal).
AmbienceBedName = Literal["rain", "fire", "birdsong", "city", "room_tone", "crickets", "hum", "alarm", "crowd"]


class AmbienceConfig(_Strict):
    """A scene's ``ambience:`` as a mapping."""

    beds: list[AmbienceBedName] | dict[AmbienceBedName, Annotated[float, Field(ge=-30, le=12)]] = Field(min_length=1)
    """The beds: rain, fire, birdsong, city, room_tone, crickets, hum (a lab, a ship), alarm, crowd (many people far off); or bed -> level change in dB ({hum: 0, rain: -10}: rain heard through the walls)."""
    gain: float = Field(default=0.0, ge=-30, le=12)
    """Level change of all the beds in dB (0: their own level, well under the voices)."""
    width: float | None = Field(default=None, ge=0, le=2)
    """Stereo width of the beds here: 1 as they are, 0 mono, up to 2 wider; default audio.ambience_width."""

    def levels(self) -> dict[str, float]:
        """Each bed's level change (dB): ``gain`` plus its own."""
        own = self.beds if isinstance(self.beds, dict) else dict.fromkeys(self.beds, 0.0)
        return {name: self.gain + float(level) for name, level in own.items()}


#: ``ambience:`` of a scene or a section: a bed, a list of beds, ``{beds, gain, width}`` or false.
AmbienceSetting = Union[Literal[False], AmbienceBedName, list[AmbienceBedName], AmbienceConfig]


class AmbienceChange(_Strict):
    """A beat's ``ambience:``: beds starting or stopping during the beat (rain that starts on a
    word, a hum that stops)."""

    start: AmbienceBedName | list[AmbienceBedName] | None = None
    """Beds that start here (they fade in and play to the end of the scene unless a later beat stops them)."""
    stop: AmbienceBedName | list[AmbienceBedName] | Literal["all"] | None = None
    """Beds that stop here (they fade out), or all."""
    at: Annotated[float, Field(ge=0, lt=1)] | Annotated[str, Field(pattern=r"^\s*(@|end\s*$)")] = 0.0
    """When: a fraction of the beat's line (0 = its start), a word it says ("@rain", "@rain#2", "@rain+0.5s"), or end (when the line ends)."""
    fade: float | None = Field(default=None, gt=0, le=20)
    """Seconds of the fade in or out; default the bed's own (rain 1.5)."""
    gain: float = Field(default=0.0, ge=-30, le=12)
    """Level change of the beds that start, in dB."""

    @field_validator("at", mode="before")
    @classmethod
    def _anchor(cls, value: Any) -> Any:
        if isinstance(value, str) and is_word_anchor(value):
            parse_word_anchor(value)
            return value.strip()
        return value

    @model_validator(mode="after")
    def _something(self) -> AmbienceChange:
        if self.start is None and self.stop is None:
            raise ValueError("an ambience change starts or stops beds: give start (a bed or a list) and / or stop (a bed, a list or all)")
        return self

    def started(self) -> list[str]:
        """The beds that start here."""
        return [] if self.start is None else [self.start] if isinstance(self.start, str) else list(self.start)

    def stopped(self, playing: Iterable[str]) -> list[str]:
        """The beds of ``playing`` that stop here."""
        names = list(playing)
        if self.stop is None:
            return []
        if self.stop == "all":
            return names
        wanted = [self.stop] if isinstance(self.stop, str) else list(self.stop)
        return [n for n in names if n in wanted]


#: Text-to-speech providers ``voice.provider`` accepts (one per video).
TTS_PROVIDERS: tuple[str, ...] = ("elevenlabs", "openrouter", "kokoro")
#: Keys of ``voice:`` used only by some providers (:func:`vidgen.voices.ignored_voice_keys` reports
#: those of a provider the project does not use).
ELEVENLABS_VOICE_KEYS: tuple[str, ...] = ("voice_id", "model_id", "output_format", "settings", "context", "language_code")
OPENROUTER_VOICE_KEYS: tuple[str, ...] = ("model", "voice", "instructions", "speed")
KOKORO_VOICE_KEYS: tuple[str, ...] = ("voice", "speed", "lang", "device")
#: Provider -> the keys of ``voice:`` it uses (besides ``provider``, ``timestamps``, ``label``, ``color``).
PROVIDER_VOICE_KEYS: dict[str, tuple[str, ...]] = {
    "elevenlabs": ELEVENLABS_VOICE_KEYS,
    "openrouter": OPENROUTER_VOICE_KEYS,
    "kokoro": KOKORO_VOICE_KEYS,
}
#: Kokoro's language codes (``voice.lang``; the first letter of its voice names).
KokoroLang = Literal["a", "b", "e", "f", "h", "i", "j", "p", "z"]


class VoiceSettingsOverride(_Strict):
    """``voice_settings`` of a named voice: what is not given comes from ``voice.settings``."""

    stability: float | None = Field(default=None, ge=0, le=1)
    """ElevenLabs stability (0-1); default the base voice's."""
    similarity_boost: float | None = Field(default=None, ge=0, le=1)
    """ElevenLabs similarity boost (0-1); default the base voice's."""
    style: float | None = Field(default=None, ge=0, le=1)
    """ElevenLabs style exaggeration (0-1); default the base voice's."""
    use_speaker_boost: bool | None = None
    """ElevenLabs speaker boost; default the base voice's."""


class DubVoice(_Strict):
    """A voice in one language of ``dub:`` as a mapping: the keys given replace
    the voice's own in videos of that language."""

    voice: str | None = Field(default=None, min_length=1)
    """kokoro / openrouter: the voice in this language (pf_dora, pm_alex...; a Kokoro blend such as pf_dora+af_heart:0.3)."""
    voice_id: str | None = Field(default=None, min_length=1)
    """elevenlabs: the voice id in this language."""
    model_id: str | None = Field(default=None, min_length=1)
    """elevenlabs: the model id in this language."""
    model: str | None = Field(default=None, min_length=1)
    """openrouter: the TTS model in this language."""
    instructions: str | None = Field(default=None, min_length=1)
    """openrouter: how to speak in this language."""
    speed: float | None = Field(default=None, ge=0.25, le=4.0)
    """kokoro / openrouter: speaking speed multiplier in this language (0.25-4)."""
    lang: KokoroLang | None = None
    """kokoro: the voice's language letter; default the first letter of voice."""
    settings: VoiceSettingsOverride | None = None
    """elevenlabs: voice_settings changed in this language."""


#: A ``dub:`` value: the provider's voice (Kokoro / OpenRouter ``voice``, ElevenLabs ``voice_id``)
#: or a mapping of voice keys (:class:`DubVoice`).
DubSetting = Union[Annotated[str, Field(min_length=1)], DubVoice]


class VoiceConfig(_Strict):
    """Text-to-speech voice: ElevenLabs (default), OpenRouter or local Kokoro."""

    provider: Literal["elevenlabs", "openrouter", "kokoro"] = "elevenlabs"
    """TTS provider of the whole video: elevenlabs (ELEVENLABS_API_KEY), openrouter (many TTS models through OpenRouter; OPENROUTER_API_KEY; needs model) or kokoro (Kokoro-82M on this computer, free; Python 3.10-3.12)."""
    voice_id: str = Field(default="nPczCjzI2devNBz1zQrb", min_length=1)
    """ElevenLabs voice id."""
    model_id: str = Field(default="eleven_multilingual_v2", min_length=1)
    """ElevenLabs model id."""
    output_format: str = Field(default="mp3_44100_128", min_length=1)
    """ElevenLabs output format."""
    settings: VoiceSettings = Field(default_factory=VoiceSettings)
    """ElevenLabs voice_settings."""
    context: bool = True
    """Send the neighbouring beats' text for continuous intonation."""
    timestamps: bool = False
    """Also fetch when each character is spoken (ElevenLabs with-timestamps), stored as audio/<beat>.align.json for exact karaoke captions."""
    language_code: LanguageCode | None = None
    """ElevenLabs language_code (ISO 639-1, e.g. pt) sent with every request, or false: never; default: the video's language for models that accept one (eleven_turbo_v2_5, eleven_flash_v2_5)."""
    model: str | None = Field(default=None, min_length=1)
    """openrouter only (required there): the OpenRouter text-to-speech model id, e.g. mistralai/voxtral-mini-tts-2603 (`vidgen tts --dry-run` shows its price)."""
    voice: str | None = Field(default=None, min_length=1)
    """openrouter and kokoro: the voice name, e.g. en_paul_neutral (each OpenRouter model lists its own; default: the model's own default voice, if it has one); kokoro: af_heart, bf_emma, pf_dora... (default: a voice of voice.lang)."""
    instructions: str | None = Field(default=None, min_length=1)
    """openrouter only: how to speak, e.g. "warm, unhurried explainer; slight pause before numbers" (models that take instructions: Gemini TTS, OpenAI; others ignore it)."""
    speed: float | None = Field(default=None, ge=0.25, le=4.0)
    """openrouter and kokoro: speaking speed multiplier (0.25-4); openrouter: for models that have one, default not sent (the model's own pace); kokoro: default 1."""
    lang: KokoroLang | None = None
    """kokoro only: language of the voice: a American English, b British English, e Spanish, f French, h Hindi, i Italian, j Japanese, p Brazilian Portuguese, z Mandarin Chinese; default: the first letter of voice, else from the video's language (English: a)."""
    device: Literal["cpu", "cuda", "auto"] = "cpu"
    """kokoro only: where the model runs: cpu, cuda (an NVIDIA GPU) or auto (a GPU if PyTorch sees one); does not change the audio hash."""
    emotion: EmotionSetting | None = None
    """How this voice's beats feel unless a beat says otherwise: a built-in emotion (excited, sad, whisper...) or {like, speed, pitch, gain, pauses}; ElevenLabs and OpenRouter models with instructions use only its name; not inherited by voices:."""
    effect: VoiceEffectSetting | None = None
    """A sound effect on this voice's audio, for any provider: deep, high, robot, radio, chorus, echo, hall or otherworldly, a list of them, or {use, pitch, amount}; not inherited by voices:."""
    dub: dict[LanguageTag, DubSetting] | None = None
    """This voice in other languages, by language tag: {pt: pf_dora} or {pt: {voice: pm_alex, speed: 0.9}}; used in videos (variants) of that language; without one, a Kokoro voice of another language is replaced by one of the video's language of the same kind (feminine / masculine)."""
    label: str | None = Field(default=None, min_length=1)
    """Speaker name shown in subtitles / captions when speakers are shown (default: none for this voice)."""
    color: ColorRef | None = None
    """Speaker colour (theme token or hex) for captions that colour speakers; default the theme's text colour."""
    pan: PanSetting | None = None
    """Where this voice sounds in stereo, applied in the mix: -1 (left) to 1 (right), or far_left, left, centre, right, far_right; default centre; not inherited by voices:."""

    @model_validator(mode="after")
    def _provider_options(self) -> VoiceConfig:
        # Keys of another provider are accepted here (a variant may switch the provider while the
        # base config's keys are merged in; `Project` checks them with the variants known); only
        # openrouter's required model and a Kokoro voice blend are checked.
        if self.provider == "kokoro" and self.voice is not None:
            from vidgen.kokoro_voices import blend_weights

            blend_weights(self.voice)
        if self.provider != "openrouter":
            return self
        if self.model is None:
            raise ValueError(
                "provider openrouter needs a model, e.g. model: mistralai/voxtral-mini-tts-2603 (`vidgen tts --dry-run` shows its price)"
            )
        if "/" not in self.model.strip("/"):
            raise ValueError(f"OpenRouter model ids look like author/name (e.g. mistralai/voxtral-mini-tts-2603), not {self.model!r}")
        return self


class VoiceEntry(_Strict):
    """A named voice of ``voices:``: the base ``voice:`` with what is given here
    changed. ``label`` and ``color`` are not inherited (they name this speaker)."""

    provider: Literal["elevenlabs", "openrouter", "kokoro"] | None = None
    """TTS provider; only the base voice's (one provider per video: a variant may switch it for the whole video)."""
    voice_id: str | None = Field(default=None, min_length=1)
    """ElevenLabs voice id; default the base voice's."""
    model_id: str | None = Field(default=None, min_length=1)
    """ElevenLabs model id; default the base voice's."""
    output_format: str | None = Field(default=None, min_length=1)
    """ElevenLabs output format; default the base voice's."""
    settings: VoiceSettingsOverride | None = None
    """voice_settings; each value not given comes from the base voice's settings."""
    context: bool | None = None
    """Send neighbouring beats of the same voice as context; default the base voice's."""
    timestamps: bool | None = None
    """Fetch character timings for this voice's beats; default the base voice's."""
    language_code: LanguageCode | None = None
    """ElevenLabs language_code for this voice's beats, or false; default the base voice's."""
    model: str | None = Field(default=None, min_length=1)
    """openrouter: the TTS model of this voice's beats; default the base voice's."""
    voice: str | None = Field(default=None, min_length=1)
    """openrouter / kokoro: the voice name for this speaker; default the base voice's."""
    instructions: str | None = Field(default=None, min_length=1)
    """openrouter: how this speaker talks; default the base voice's."""
    speed: float | None = Field(default=None, ge=0.25, le=4.0)
    """openrouter / kokoro: speaking speed multiplier (0.25-4); default the base voice's."""
    lang: KokoroLang | None = None
    """kokoro: language of this speaker's voice (a, b, e, f, h, i, j, p, z); default the first letter of its voice, else the base voice's."""
    emotion: EmotionSetting | None = None
    """How this speaker's beats feel unless a beat says otherwise (excited, sad, whisper... or {like, speed, pitch, gain, pauses}); not inherited from the base voice."""
    effect: VoiceEffectSetting | None = None
    """A sound effect on this speaker's audio: deep, high, robot, radio, chorus, echo, hall or otherworldly, a list of them, or {use, pitch, amount}; not inherited from the base voice."""
    dub: dict[LanguageTag, DubSetting] | None = None
    """This speaker's voice in other languages, by language tag ({pt: pf_dora}); default: the base voice's dub when this voice keeps the base voice, else chosen automatically (Kokoro: a voice of the video's language of the same kind)."""
    label: str | None = Field(default=None, min_length=1)
    """Speaker name in subtitles / captions; default the voice's name (underscores as spaces, first letter capital)."""
    color: ColorRef | None = None
    """Speaker colour (theme token or hex) for captions; default the theme palette colour of the voice's position in voices."""
    pan: PanSetting | None = None
    """Where this speaker sounds in stereo, applied in the mix: -1 (left) to 1 (right), or far_left, left, centre, right, far_right; default centre (not inherited from the base voice)."""


def _sound_description(value: str) -> str:
    """What the subtitles call a sound: one line that fits a subtitle line with its brackets.
    Players take ``<...>`` as formatting and hide it."""
    if not value.strip() or len(value.splitlines()) > 1 or any(c in value for c in "[]<>") or text_columns(value) > 40:
        raise ValueError("write the words on one line, at most 40 characters (20 Chinese or Japanese ones), without [ ] < >; null leaves the sound out")
    return value.strip()


#: The words of a sound in ``subtitles.sound_names``.
SoundDescription = Annotated[str, AfterValidator(_sound_description)]


class SubtitlesConfig(_Strict):
    """The optional ``subtitles:`` section: what the subtitle files show besides the narration."""

    speakers: Literal["off", "name"] = "off"
    """name: put the speaker's label before a beat's first cue when the speaker changes ("Ana: ..."); also the captions' default."""
    sounds: bool = False
    """true: describe the sounds and the music in brackets ([thunder rumbles], [calm music]) for viewers who do not hear them; in the SRT and WebVTT files only."""
    sound_names: dict[str, SoundDescription | None] = Field(default_factory=dict)
    """What sounds: true calls a sound, voice sound, ambience or music bed, mood, theme or music file ({thunder: "thunder rumbles"}); null: not described; music: music files and project pieces."""
    file: str | None = Field(default=None, min_length=1)
    """An .srt file (relative to the project, times in seconds of the film) whose subtitles are added to those of the beats; vidgen.api.write_subtitles writes one from a script. A variant in another language and a cut do not use the base's."""
    one_at_a_time: bool = False
    """true: each subtitle ends where the next one begins, and those that start together become one, a line each ("- Yes!" / "- No!")."""


#: Default outline and feature colour of a character: a dark ink that reads on light and dark themes.
CHARACTER_INK = "#1F2430"


class CharacterColors(_Strict):
    """``colors`` of a character: theme tokens or hex colours of its parts."""

    skin: ColorRef = "secondary"
    """Head, ears, nose and hands (skin; an animal's fur or feathers, its muzzle and tail tints of it)."""
    clothes: ColorRef = "primary"
    """Body and legs."""
    outline: ColorRef = CHARACTER_INK
    """Outline of every part."""
    features: ColorRef = CHARACTER_INK
    """Eyes, brows, mouth and a dot nose."""
    hair: ColorRef = "accent"
    """Hair (look.hair)."""
    accessory: ColorRef = "highlight"
    """Hat, cap, bow, scarf, bag, backpack, necklace (look.accessories) and shoes (look.shoes); glasses use outline."""
    trim: ColorRef = "dim"
    """The second clothes colour (look.outfit): trousers under a coat, shorts, the shirt under overalls, an apron."""


BodyShape = Literal["round", "tall", "square", "bean", "pear", "triangle"]
EyeStyle = Literal["dot", "oval", "round", "sleepy", "bright"]
NoseStyle = Literal["none", "dot", "round", "triangle"]
HairStyle = Literal["none", "short", "spiky", "long", "wavy", "bun", "curly", "ponytail", "braids", "afro", "pompadour", "bob"]
EarStyle = Literal["none", "round", "pointy", "floppy"]
Accessory = Literal[
    "glasses", "hat", "scarf", "bag", "bow", "cap", "backpack", "necklace", "crown", "wizard_hat", "party_hat", "cape", "medal", "pendant", "fedora",
    "pillbox",
]
ProportionStyle = Literal["adult", "kid", "tall_kid"]
Outfit = Literal["plain", "dress", "overalls", "coat", "shorts", "apron", "suit", "lab_coat", "jumpsuit"]
ClothesPattern = Literal["none", "stripes", "dots"]
ShoeStyle = Literal["none", "shoes", "boots"]
FacialHair = Literal["none", "moustache", "beard"]
Species = Literal["human", "cat", "dog", "bird", "bear", "rabbit", "mouse", "fox", "owl", "frog", "turtle", "penguin", "snail", "robot"]
#: Look keys an animal or a robot (``species`` other than ``human``) draws its own way, so they
#: are not given with it; a robot has no hair either.
SPECIES_OWN_KEYS: tuple[str, ...] = ("ears", "nose", "facial_hair")
ROBOT_OWN_KEYS: tuple[str, ...] = (*SPECIES_OWN_KEYS, "hair")
#: Species drawn without a ``tail`` part.
SPECIES_WITHOUT_TAIL: frozenset[str] = frozenset({"frog", "snail", "robot"})
#: Species with a shell on the back in ``colors.hair`` (a turtle's domed one, a snail's spiral).
SHELLED_SPECIES: frozenset[str] = frozenset({"turtle", "snail"})
#: Accessories worn on the head: they make the optional ``accessory`` part
#: (the costume pieces).
HEAD_ACCESSORIES: frozenset[str] = frozenset({"glasses", "hat", "bow", "cap", "crown", "wizard_hat", "party_hat", "fedora", "pillbox"})
#: Accessories worn on top of the head: a look wears at most one of them.
TOP_OF_HEAD: tuple[str, ...] = ("hat", "cap", "crown", "wizard_hat", "party_hat", "fedora", "pillbox")
#: Accessories hanging round the neck: a look wears at most one of them.
NECK_ACCESSORIES: tuple[str, ...] = ("necklace", "medal", "pendant")
RobotHead = Literal["box", "round"]
RobotFace = Literal["eyes", "screen"]
RobotMoves = Literal["legs", "wheels"]


class RobotLook(_Strict):
    """``look.robot``: how a ``species: robot`` is built."""

    head: RobotHead = "box"
    """box (a rounded box) or round."""
    face: RobotFace = "eyes"
    """eyes (eyes and a mouth on a light face plate) or screen (a dark screen showing glowing eyes and mouth shapes)."""
    antenna: bool = True
    """An antenna on a spring with a light on top (it wobbles, blinks while idle and trails in the wind)."""
    moves_on: RobotMoves = "legs"
    """legs (it walks), or wheels (it rolls: no steps, no footsteps)."""
#: Outfits with a skirt or coat tails hanging from the body: their ``body`` part has a second
#: shape, ``seated``, the cloth over the lap.
SKIRTED_OUTFITS: frozenset[str] = frozenset({"dress", "coat", "lab_coat"})
#: The name of that shape: a seated character shows it (``Character.seated``, the ``sitting`` pose).
SEATED_BODY_SHAPE = "seated"
#: How a generated character's arms hang: ``look.arms`` / ``cartoon_arms:``.
ArmStyle = Literal["classic", "front"]


class CharacterLook(_Strict):
    """``look`` of a character: the parameters of the character generator.
    Every value builds an original figure from primitives (circles, ellipses, rounded
    rectangles, polygons); ``seed`` varies its proportions a little. ``svg`` draws the character
    from an SVG file split into parts by element ids instead."""

    body: BodyShape = "round"
    """Body shape: round, tall, square, bean, pear (narrow shoulders, wide hips) or triangle (broad shoulders)."""
    head_size: float = Field(1.0, ge=0.6, le=1.6)
    """Head size relative to the default head (0.6 to 1.6)."""
    eyes: EyeStyle = "dot"
    """Eye style: dot, oval, round (white with a pupil), bright (a big clear white, a fine rim, a small pupil with a catchlight: friendly and readable in close-ups and at night) or sleepy."""
    nose: NoseStyle = "none"
    """Nose: none, dot, round or triangle."""
    hair: HairStyle = "none"
    """Hair: none, short, spiky, long, wavy (long waving locks past the shoulders), bun, curly, ponytail, braids, afro, pompadour (a 1950s quiff swept up over the brow) or bob (a chin-length bob flipped out at the ends) (colour: colors.hair)."""
    ears: EarStyle = "none"
    """Ears: none, round, pointy or floppy (skin colour)."""
    accessories: list[Accessory] = Field(default_factory=list)
    """Any of glasses, hat, scarf, bag, bow, cap, backpack, necklace, medal (a gold medal on a ribbon in the accessory colour), pendant (a glowing, pulsing pendant on a cord, in the accessory colour), fedora (a 1950s hat with a pinched crown and a snap brim), pillbox (a small round 1960s hat) and the costume pieces crown, wizard_hat, party_hat, cape (each at most once; one of hat, cap, crown, wizard_hat, party_hat, fedora, pillbox; one of necklace, medal, pendant)."""
    proportions: ProportionStyle = "adult"
    """adult, kid (big head, short body and legs) or tall_kid (lankier); pair a kid with the stage's scale (e.g. 0.7)."""
    outfit: Outfit = "plain"
    """plain (one colour), dress, overalls, coat, shorts, apron, suit (a jacket with lapels over a shirt in colors.trim and a tie in colors.accessory), lab_coat (a long open coat over a shirt and trousers in colors.trim, pockets and a pen) or jumpsuit (one piece with a wide collar in colors.trim, a zip, a belt in colors.accessory and a badge) (second colour: colors.trim)."""
    pattern: ClothesPattern = "none"
    """none, stripes or dots on the clothes (a lighter or darker tone of their colour)."""
    shoes: ShoeStyle = "none"
    """none, shoes or boots (colour: colors.accessory)."""
    facial_hair: FacialHair = "none"
    """none, moustache or beard (with a moustache; colour: colors.hair; hair: none for bald)."""
    species: Species = "human"
    """human, or an original animal: cat, dog, bird, bear, rabbit, mouse, fox, owl, frog, turtle, penguin, snail (its own head, ears, muzzle or beak, paws, wings or flippers, a tail but a frog's or a snail's, a turtle's or a snail's shell, a snail's feelers; fur colour: colors.skin, a shell: colors.hair); or robot (see robot; plating: colors.skin)."""
    robot: RobotLook | None = None
    """species robot only: {head: box | round, face: eyes | screen, antenna: true | false, moves_on: legs | wheels}; default a box head, eyes, an antenna, legs."""
    seed: int | None = None
    """A number that varies the proportions a little (same seed, same figure); none: no variation."""
    arms: ArmStyle | None = None
    """How the arms hang: front (both read as arms at the sides, just clear of the body; the far arm of the side view is drawn over the body) or classic (on the body's edges, the far arm behind the body); wins over the video's cartoon_arms; default front."""
    svg: str | None = Field(default=None, min_length=1)
    """An SVG file (relative to the project folder; best under assets/) drawn instead of the generator: parts by id (head, mouth, arm_left, mouth_A, ...), data-pivot="x y"."""

    @field_validator("accessories")
    @classmethod
    def _unique_accessories(cls, value: list[str]) -> list[str]:
        repeated = sorted({a for a in value if value.count(a) > 1})
        if repeated:
            raise ValueError(f"accessory listed twice: {', '.join(repeated)}")
        on_top = [a for a in TOP_OF_HEAD if a in value]
        if len(on_top) > 1:
            listed = f"{', '.join(on_top[:-1])} and {on_top[-1]} are {'both' if len(on_top) == 2 else 'all'}"
            raise ValueError(f"{listed} worn on top of the head: choose one")
        round_neck = [a for a in NECK_ACCESSORIES if a in value]
        if len(round_neck) > 1:
            raise ValueError(f"{' and '.join(round_neck)} both hang round the neck: choose one")
        return value

    @model_validator(mode="after")
    def _svg_alone(self) -> CharacterLook:
        generator_keys = sorted(self.model_fields_set - {"svg"})
        if self.svg is not None and generator_keys:
            raise ValueError(f"svg draws the character from the file; {', '.join(generator_keys)} only apply to the generator (remove them or svg)")
        if self.svg is not None and not self.svg.lower().endswith(".svg"):
            raise ValueError(f"svg must name an .svg file, not {self.svg!r}")
        if self.species == "robot":
            own = [key for key in ROBOT_OWN_KEYS if key in self.model_fields_set and getattr(self, key) != "none"]
            if own:
                raise ValueError(f"a robot draws its own head and face and has no hair; remove {', '.join(own)} (or use another species)")
            if self.robot is not None and self.robot.moves_on == "wheels" and self.shoes != "none":
                raise ValueError("a robot on wheels wears no shoes; remove shoes (or use robot: {moves_on: legs})")
            return self
        if self.robot is not None:
            raise ValueError(f"robot only applies to species: robot (this look is a {self.species}); remove robot or set species: robot")
        own = [key for key in SPECIES_OWN_KEYS if key in self.model_fields_set and getattr(self, key) != "none"]
        if self.species != "human" and own:
            raise ValueError(f"a {self.species} draws its own ears, nose and face; remove {', '.join(own)} (or use species: human)")
        return self

    def robot_look(self) -> RobotLook:
        """``robot``, or the default robot (a box head, eyes, an antenna, legs) when not given."""
        return self.robot if self.robot is not None else RobotLook()


#: How strongly characters move with the animation principles (anticipation, squash and
#: stretch, overshoot and settle, follow-through): ``cartoon_motion:``.
MotionSetting = Literal["lively", "calm", "none"]

#: Parts a pose sets (the two-segment limbs, an animal's tail); the parts of an expression
#: are :data:`ExpressionPart` (``cheeks``: a blush or tears; ``bristles``: hair or fur standing up).
PosePart = Literal[
    "body", "legs", "leg_left", "leg_left_lower", "leg_right", "leg_right_lower",
    "arm_left", "arm_left_lower", "arm_right", "arm_right_lower", "head", "accessory", "tail", "antenna", "cape",
]
ExpressionPart = Literal["eyes", "brows", "mouth", "cheeks", "bristles"]


class PartPoseEntry(_Strict):
    """How a pose or an expression sets one part of a character, relative to
    its rest drawing."""

    angle: float = 0.0
    """Degrees counterclockwise about the part's pivot, as drawn facing right (facing left mirrors it)."""
    scale: float | tuple[float, float] = 1.0
    """One factor, or [x, y], about the pivot; a negative factor flips the part (y -1 turns a smile into a frown)."""
    shift: tuple[float, float] = (0.0, 0.0)
    """[x, y] in character units (1 = the character's height)."""
    shape: str | list[str] | None = None
    """The shape shown: a name, or a list of names (the first the character has); none: the rest shape."""

    @field_validator("scale")
    @classmethod
    def _nonzero_scale(cls, value: float | tuple[float, float]) -> float | tuple[float, float]:
        if 0 in ((value,) if isinstance(value, (int, float)) else value):
            raise ValueError("a scale factor of 0 makes the part vanish; use a small number instead")
        return value

    def shape_choices(self) -> list[str]:
        """The shape names to try, in order (empty: the rest shape)."""
        return [] if self.shape is None else [self.shape] if isinstance(self.shape, str) else list(self.shape)

    def scale_xy(self) -> tuple[float, float]:
        """``scale`` as (x, y)."""
        return (float(self.scale), float(self.scale)) if isinstance(self.scale, (int, float)) else (float(self.scale[0]), float(self.scale[1]))


class HologramConfig(_Strict):
    """``hologram:`` of a character as a mapping."""

    color: ColorRef = "#5FD8FF"
    """The hologram's colour (a theme token or hex): light parts glow in it, dark parts (eyes, mouth, outline ink) are a deep shade of it."""
    opacity: float = Field(default=0.6, ge=0.2, le=1.0)
    """How solid the figure is (0.2-1): 1 hides what stands behind it, 0.2 is a faint ghost."""
    flicker: bool = True
    """Flicker now and then (short dips of its light, a few seconds apart); false: steady."""


class EchoConfig(_Strict):
    """``echo:`` of a character as a mapping."""

    color: ColorRef = "#B48CFF"
    """The echo's colour (a theme token or hex): its outlines glow in a light tint of it and its colours lean a little towards it."""
    opacity: float = Field(default=0.5, ge=0.2, le=0.9)
    """How solid the figure is (0.2-0.9): 0.2 a faint ghost, 0.9 nearly solid."""
    flicker: bool = True
    """Flicker softly now and then (as a hologram does); false: steady."""


class IridescentConfig(_Strict):
    """``iridescent:`` of a character as a mapping."""

    seconds: float = Field(default=12.0, ge=2.0, le=120.0)
    """Seconds for its colours to go once round the rainbow (slow: 8-20)."""
    strength: float = Field(default=0.8, ge=0.1, le=1.0)
    """How much of the shifting colour shows over the colours it was drawn with (0.1-1)."""
    glow: float = Field(default=0.5, ge=0.0, le=1.0)
    """How much it shines by its own light: 0 graded by the stage's light like anyone (muted at
    night or under an alarm), 1 never darkened (like a hologram); default 0.5."""


class AfterimageConfig(_Strict):
    """``afterimages:`` of a character as a mapping."""

    spacing: float = Field(default=0.12, ge=0.05, le=1.0)
    """Seconds between the copies it leaves while it moves."""
    life: float = Field(default=0.6, ge=0.2, le=3.0)
    """Seconds each copy takes to fade away."""
    opacity: float = Field(default=0.35, ge=0.05, le=0.9)
    """How strong a new copy is (a share of the figure's opacity)."""


#: Views a reference sheet can show.
SheetView = Literal["front", "three_quarter", "side", "back"]


class ReferenceSheet(_Strict):
    """``characters[].reference_sheet``: pictures of the character made by the
    image provider (``vidgen generate sheets``) that generated video shots take as references.
    Not the drawn ``vidgen character-sheet``."""

    prompt: str = Field(min_length=1)
    """Who the character is, as the pictures show them, e.g. "a woman in her thirties, short curly dark hair, green raincoat"; also the character's words in shot prompts."""
    views: list[SheetView] = Field(default_factory=lambda: ["front", "three_quarter", "side"], min_length=1)
    """One picture per view (front, three_quarter, side, back), each with a neutral face; the first view is a talking shot's portrait."""
    expressions: list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    """More pictures, front view head and shoulders, one per expression (e.g. smiling, worried)."""
    notes: str | None = Field(default=None, min_length=1)
    """More words about the character for shot prompts only (how they move or speak), not drawn in the sheet."""
    seed: int | None = Field(default=None, ge=0)
    """Another number asks for other pictures of the same prompt (part of their cache keys)."""
    approved: bool = False
    """true once you have looked at the pictures and want shots to use them; no video job uses a sheet before (and approved pictures are never made again: set false first)."""

    @field_validator("views")
    @classmethod
    def _distinct_views(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError(f"views are listed twice: {', '.join(sorted({v for v in value if value.count(v) > 1}))}")
        return value


class CharacterEntry(_Strict):
    """One entry of ``characters:``: a cartoon character declared once and used
    by any scene."""

    name: Identifier
    """Name scenes and beats use for this character (letters, digits, _); unique."""
    voice: Identifier | None = None
    """Who speaks for this character: a name from voices (or default: the base voice); none: the character does not speak."""
    look: CharacterLook = Field(default_factory=CharacterLook)
    """How the character is drawn: body shape, head size, eyes, nose, hair, ears, accessories, proportions, outfit, pattern, shoes, facial hair, species, seed; or svg: a file split into parts."""
    colors: CharacterColors = Field(default_factory=CharacterColors)
    """Part colours {skin, clothes, outline, features, hair, accessory, trim}: theme tokens or hex (not used by an svg look)."""
    poses: dict[Identifier, dict[PosePart, PartPoseEntry]] = Field(default_factory=dict)
    """The character's own poses (name -> part -> {angle, scale, shift, shape}); a built-in name is replaced."""
    expressions: dict[Identifier, dict[ExpressionPart, PartPoseEntry]] = Field(default_factory=dict)
    """The character's own expressions (eyes, brows, mouth, cheeks, bristles), like poses."""
    idle: bool = True
    """Breathe, sway the head slightly and blink every 2 to 6 s on its own; false: hold still between actions."""
    cartoon_motion: MotionSetting | None = None
    """Animation principles for this character (anticipation, squash and stretch, overshoot and settle, follow-through): lively, calm or none; wins over the scene's and the video's; default lively."""
    hologram: Union[bool, HologramConfig] = False
    """Draw the character as a hologram: true or {color, opacity, flicker}; a translucent figure in one glowing colour with bright edges, never darkened by the stage's light, flickering now and then."""
    iridescent: Union[bool, IridescentConfig] = False
    """Its skin and clothes shift colours like oil on water, slowly (bands of hue running up the figure): true or {seconds, strength}; on a stage."""
    afterimages: Union[bool, AfterimageConfig] = False
    """While it moves it leaves faint copies of itself that fade (a shimmering trail): true or {spacing, life, opacity}; on a stage."""
    echo: Union[bool, EchoConfig] = False
    """Draw the character as an echo, its other self from another timeline or a memory: true or {color, opacity, flicker}; translucent, keeping its own colours (a uniform, a medal), its outlines glowing in the echo's colour, never darkened by the stage's light; appear with materialise."""
    reference_sheet: ReferenceSheet | None = None
    """Generated pictures of the character for generated video shots {prompt, views, expressions, notes, seed, approved} (`vidgen generate sheets`); shots use them only once approved: true."""

    @model_validator(mode="after")
    def _one_look(self) -> "CharacterEntry":
        if self.echo is not False and self.hologram is not False:
            raise ValueError("a character is a hologram or an echo, not both (remove one)")
        return self

    def hologram_look(self) -> HologramConfig | None:
        """Its hologram settings (``None``: drawn as usual)."""
        if self.hologram is False:
            return None
        return HologramConfig() if self.hologram is True else self.hologram

    def iridescent_look(self) -> IridescentConfig | None:
        """Its iridescence (``None``: none)."""
        if self.iridescent is False:
            return None
        return IridescentConfig() if self.iridescent is True else self.iridescent

    def afterimage_look(self) -> AfterimageConfig | None:
        """Its afterimages (``None``: none)."""
        if self.afterimages is False:
            return None
        return AfterimageConfig() if self.afterimages is True else self.afterimages

    def echo_look(self) -> EchoConfig | None:
        """Its echo settings (``None``: drawn as usual)."""
        if self.echo is False:
            return None
        return EchoConfig() if self.echo is True else self.echo


#: A host's height as a fraction of the frame's shorter side.
HostSize = Annotated[float, Field(gt=0, le=0.9)]


class HostConfig(_Strict):
    """``host:``: a character of ``characters:`` drawn beside the content of any
    scene type (bullets, charts, code...), whose region shrinks to make room."""

    character: Identifier
    """The character (a name from characters:)."""
    side: Literal["left", "right"] = "right"
    """Which side of the content it stands on (in 9:16, below the content: the side of the band it stands on)."""
    size: HostSize | None = None
    """Its height as a fraction of the frame's shorter side; default 0.5 in 16:9, 0.42 in 1:1, 0.36 in 9:16."""
    place: Literal["auto", "beside", "below"] = "auto"
    """beside: a column next to the content; below: a band under it; auto: below in a vertical (9:16) frame, else beside."""
    floor: bool = True
    """A plain line it stands on; false: no floor."""
    floor_color: ColorRef = "dim"
    """Colour of the floor line (a theme token or hex)."""
    facing: Literal["auto", "left", "right", "front"] = "auto"
    """Which way it looks; auto: towards the content; front: at the viewer (an SVG character keeps its side)."""
    speaks: Literal["narrator", "own"] = "narrator"
    """Whose lines move its mouth (lip sync): narrator: every beat except those in another character's voice (the host speaks for the narrator); own: only beats in its own voice."""
    pose: Identifier | None = None
    """Its pose (stand, thinking, arms_crossed... or its own); none: standing."""
    expression: Identifier | None = None
    """Its expression (happy, neutral... or its own); none: its rest face."""
    auto_direct: bool | None = None
    """Automatic host directing (look at what is highlighted, point at each new item, react to results); default: on when the video's auto_direct is (a beat's auto_direct wins)."""


class HostOverride(_Strict):
    """A scene's ``host:`` as a mapping: the keys of the video's ``host:`` that change in this
    scene (``character`` is required when the video has no host)."""

    character: Identifier | None = None
    """The character (a name from characters:)."""
    side: Literal["left", "right"] | None = None
    """left or right."""
    size: HostSize | None = None
    """Height as a fraction of the frame's shorter side."""
    place: Literal["auto", "beside", "below"] | None = None
    """auto, beside or below."""
    floor: bool | None = None
    """A floor line or not."""
    floor_color: ColorRef | None = None
    """Colour of the floor line."""
    facing: Literal["auto", "left", "right", "front"] | None = None
    """auto, left, right or front."""
    speaks: Literal["narrator", "own"] | None = None
    """narrator or own."""
    pose: Identifier | None = None
    """Its pose in this scene."""
    expression: Identifier | None = None
    """Its expression in this scene."""
    auto_direct: bool | None = None
    """Automatic host directing in this scene: true or false."""


#: A scene's ``host:``: false (none in this scene), true or unset (the video's), a character
#: name (the video's host settings with that character), or a mapping of :class:`HostOverride`.
SceneHost = bool | Identifier | HostOverride

#: A share or a place across a picture, both ends included.
UnitShare = Annotated[float, Field(ge=0, le=1)]
#: A picture file relative to the project.
PictureFile = Annotated[str, Field(min_length=1)]
#: A blur's radius in pixels of a frame 1080 pixels on its shorter side.
BackdropBlur = Annotated[float, Field(ge=0, le=100)]
#: How a picture behind the scenes moves.
BackdropMotion = Literal["none", "drift"]


class BackdropConfig(_Strict):
    """``backdrop:``: a picture or a looping clip that fills the frame behind the content of every scene."""

    path: PictureFile
    """File relative to the project: a picture (.png, .jpg, .webp..., not an .svg) or a clip (.mp4, .mov, .m4v, .webm, .mkv), which plays without its sound and starts again when it ends; cropped to fill the frame."""
    shade: UnitShare = 0.8
    """How much of the theme's background covers the picture (0-1), so that text reads on it: 0 shows the picture as it is, 1 only the background; a light theme makes the picture lighter."""
    blur: BackdropBlur = 0.0
    """Blur radius (0-100) in pixels of a frame 1080 pixels on its shorter side."""
    focus: tuple[UnitShare, UnitShare] = (0.5, 0.5)
    """[x, y] in 0-1 (0,0 = top left): the point of the picture kept nearest the middle when it is cropped, and the one motion: drift moves in on."""
    start: NonNegativeFloat = 0.0
    """Clips only: where in the file each scene starts it, and where it starts again, in seconds."""
    motion: BackdropMotion = "none"
    """Pictures only: none (still), or drift: a slow zoom in to 1.08 times over each scene."""

    @property
    def is_clip(self) -> bool:
        """Whether ``path`` is a video file."""
        from vidgen.media_check import CLIP_SUFFIXES

        return self.path.lower().endswith(CLIP_SUFFIXES)

    @property
    def moves(self) -> bool:
        """Whether its picture changes while a scene runs."""
        return self.is_clip or self.motion == "drift"

    @model_validator(mode="after")
    def _keys_of_its_kind(self) -> BackdropConfig:
        if self.start > 0 and not self.is_clip:
            raise ValueError("start: where a clip starts playing; a picture has none")
        if self.motion == "drift" and self.is_clip:
            raise ValueError("motion: drift zooms in on a picture; a clip moves by itself")
        return self


class BackdropOverride(_Strict):
    """A scene's ``backdrop:`` as a mapping: the keys of the video's ``backdrop:`` that change in
    this scene (``path`` is required when the video has none)."""

    path: PictureFile | None = None
    """Another picture or clip; the video's focus, start and motion belong to its own file and do not count for this one."""
    shade: UnitShare | None = None
    """How much of the theme's background covers the picture (0-1)."""
    blur: BackdropBlur | None = None
    """Blur radius (0-100) in pixels of a frame 1080 pixels on its shorter side."""
    focus: tuple[UnitShare, UnitShare] | None = None
    """[x, y] in 0-1: the point of the picture kept nearest the middle when it is cropped."""
    start: NonNegativeFloat | None = None
    """Clips only: where in the file it starts, in seconds."""
    motion: BackdropMotion | None = None
    """Pictures only: none (still) or drift (a slow zoom in)."""


#: A scene's ``backdrop:``: false (none in this scene), true or unset (the video's), a picture
#: file, or a mapping of :class:`BackdropOverride`.
SceneBackdrop = bool | PictureFile | BackdropOverride


class PronunciationEntry(_Strict):
    """The long form of a ``pronunciation:`` entry: how the narrator says a
    term. Applied to the text sent to the TTS only; subtitles and captions keep the term."""

    say: str
    """Spoken form sent to the TTS instead of the term (with regex: true, \\1 or \\g<name> insert a group)."""
    case_sensitive: bool = True
    """Match the term's capitals exactly (false: any case)."""
    whole_word: bool = True
    """Match only where the term is not part of a longer word (no letter, digit or _ right before or after it)."""
    regex: bool = False
    """The term is a Python regular expression (re module syntax), not plain text."""
    language: LanguageTag | list[LanguageTag] | None = None
    """Only in videos of this language (or one of these): pt matches pt-BR and pt-PT; default: every language."""


#: A ``pronunciation:`` value: the spoken form, the long form, or ``null`` (removes an entry of
#: the pronunciation file or of the base config, e.g. in a variant).
PronunciationValue = str | PronunciationEntry | None
#: The ``pronunciation:`` mapping (term -> value); also the content of a ``pronunciation_file``.
PronunciationMap = dict[Annotated[str, Field(min_length=1)], PronunciationValue]


#: The speech rate a beat's length is estimated with when it has no audio (``narration.words_per_second``).
DEFAULT_WORDS_PER_SECOND = 2.6


class NarrationTrim(_Strict):
    """The silence ``narration.trim`` keeps around the speech of each line."""

    lead: float = Field(default=0.03, ge=0, allow_inf_nan=False)
    """Seconds kept before the speech."""
    tail: float = Field(default=0.05, ge=0, allow_inf_nan=False)
    """Seconds kept after the speech."""


#: LUFS of ``narration.level_lines: true``: about what ElevenLabs lines measure in a film, the voice that ``music.MUSIC_LEVEL`` is set against.
DEFAULT_LINE_LUFS = -21.0


class NarrationConfig(_Strict):
    """Timing and level of narrated beats."""

    pad: float = Field(default=0.35, ge=0)
    """Seconds of silence after each beat."""
    pad_from: Literal["file", "speech"] = "file"
    """What pad and a beat's pause: count from: the end of the beat's MP3 (file), or the end of its speech (speech), so the silence each MP3 ends and starts with does not add to the pause."""
    trim: Annotated[bool, Field(strict=True)] | NarrationTrim = False
    """Play each line without the silence its MP3 starts and ends with: true, or the seconds to keep as {lead: 0.03, tail: 0.05}. The files in audio/ stay as they are."""
    level_lines: Annotated[bool, Field(strict=True)] | Annotated[float, Field(ge=-40, le=-10)] = False
    """Play every line equally loud: true (-21), or the loudness of a line in LUFS; an emotion's gain is added to it. The files in audio/ stay as they are."""
    words_per_second: PositiveFloat = DEFAULT_WORDS_PER_SECOND
    """Speech rate used to estimate a beat's duration when it has no audio yet."""
    max_paid_chars: int | None = Field(default=None, ge=0)
    """`vidgen tts` refuses a run that would bill more characters than this, before it sends anything (Kokoro is free and does not count); --max-chars replaces it for one run; default: no limit."""

    @field_validator("trim")
    @classmethod
    def _default_margins(cls, value: bool | NarrationTrim) -> bool | NarrationTrim:
        return NarrationTrim() if value is True else value

    @field_validator("level_lines")
    @classmethod
    def _default_loudness(cls, value: bool | float) -> bool | float:
        return DEFAULT_LINE_LUFS if value is True else value


class SttConfig(_Strict):
    """The optional ``stt:`` section: the speech-to-text provider of ``vidgen readback``."""

    provider: Literal["faster_whisper", "elevenlabs"] = "faster_whisper"
    """faster_whisper (local and free) or elevenlabs (ElevenLabs Speech to Text, paid; ELEVENLABS_API_KEY)."""
    model: str | None = Field(default=None, min_length=1)
    """Model: a Whisper size (tiny, base, small, medium, large-v3, turbo; .en for English only) or a folder with a converted model; ElevenLabs: scribe_v1. Default: small.en for English, else small; scribe_v1."""
    language: Literal["auto"] | LanguageTag | None = None
    """Language of the audio (BCP-47; its language subtag is sent), or auto: detected; default: the video's language (English without one)."""
    device: Literal["auto", "cpu", "cuda"] = "auto"
    """faster_whisper: where the model runs (auto: a CUDA GPU if there is one, else the CPU)."""


#: An image size ``WIDTHxHEIGHT`` in pixels (``1536x1024``).
ImageSize = Annotated[str, Field(pattern=r"^[1-9][0-9]{1,4}x[1-9][0-9]{1,4}$")]


class ImagegenConfig(_Strict):
    """The optional ``imagegen:`` section: the image-generation provider of ``vidgen imagegen``
    and of ``generate:`` params."""

    provider: Literal["openai", "openrouter"] = "openai"
    """Image-generation provider: openai (OpenAI Images API, paid; OPENAI_API_KEY) or openrouter (many models through OpenRouter, paid; OPENROUTER_API_KEY; needs model)."""
    model: str = Field(default="gpt-image-1", min_length=1)
    """Model: openai: gpt-image-1, dall-e-3 or dall-e-2 (another name is sent as is, with gpt-image-1's sizes); openrouter: required, an OpenRouter model id such as bytedance-seed/seedream-4.5."""
    size: Literal["auto"] | ImageSize = "auto"
    """Picture size WIDTHxHEIGHT sent to the provider, or auto: the model's landscape, portrait or square size by the video's format (or the generate: aspect); openrouter: auto sends an aspect ratio (16:9, 9:16, 1:1) instead."""
    quality: str | None = Field(default=None, min_length=1)
    """Quality sent to the provider (gpt-image-1: low, medium, high; dall-e-3: standard, hd; openrouter: auto, low, medium, high, xhigh, max where the model has it); default: medium for gpt-image models, standard for dall-e-3, none for dall-e-2 and openrouter."""
    resolution: Literal["512", "768", "1K", "1.5K", "2K", "4K"] | None = None
    """openrouter only: resolution tier (512, 768, 1K, 1.5K, 2K, 4K) where the model has it, with the aspect ratio; default: the model's own; not with a WIDTHxHEIGHT size."""
    style: str | None = Field(default=None, min_length=1)
    """Style added to every prompt for a consistent look: a preset (photo, illustration, flat, isometric, watercolor, line_art, render_3d, cinematic) or your own words; a generate: style replaces it."""
    negative: str | None = Field(default=None, min_length=1)
    """What every picture should avoid (added to each generate: negative), e.g. "text, watermarks"."""
    svg_model: str | None = Field(default=None, min_length=1)
    """openrouter only: the model of generate: pictures with format: svg (default: model), e.g. recraft/recraft-v4.1-vector, so one video can mix raster and vector pictures."""

    @model_validator(mode="after")
    def _provider_options(self) -> ImagegenConfig:
        if self.provider == "openai":
            if self.resolution is not None:
                raise ValueError("resolution is an openrouter option; with openai set size: WIDTHxHEIGHT (or auto)")
            if self.svg_model is not None:
                raise ValueError("svg_model is an openrouter option (OpenAI makes no SVG pictures); set provider: openrouter")
            return self
        if self.svg_model is not None and "/" not in self.svg_model.strip("/"):
            raise ValueError(f"OpenRouter model ids look like author/name (e.g. recraft/recraft-v4.1-vector), not svg_model {self.svg_model!r}")
        if "model" not in self.model_fields_set:
            raise ValueError("provider openrouter needs a model, e.g. model: bytedance-seed/seedream-4.5 (`vidgen imagegen --dry-run` shows its price)")
        if "/" not in self.model.strip("/"):
            raise ValueError(f"OpenRouter model ids look like author/name (e.g. openai/gpt-image-1), not {self.model!r}")
        if self.quality is not None and self.quality not in OPENROUTER_QUALITIES:
            raise ValueError(f"quality {self.quality!r} is not an OpenRouter quality; use one of {', '.join(OPENROUTER_QUALITIES)}")
        if self.resolution is not None and self.size != "auto":
            raise ValueError("set size: WIDTHxHEIGHT or resolution, not both (OpenRouter rejects a size that disagrees with the resolution)")
        return self


#: ``quality`` values OpenRouter's image API accepts (a model may take fewer).
OPENROUTER_QUALITIES: tuple[str, ...] = ("auto", "low", "medium", "high", "xhigh", "max")


#: Where a generated shot's sound comes from: mix (vidgen's voice and music; the model is asked
#: for no sound) or model (the model makes the clip's own sound and vidgen keeps it).
SoundChoice = Literal["mix", "model"]
#: Where a generated shot's starting picture goes: frame (sent as a first frame image, today's
#: behaviour) or guide (spliced into the start of the guide video; no frame image is sent).
FirstFrameIn = Literal["frame", "guide"]


class VideogenModelSettings(_Strict):
    """One video model's entry under ``videogen.models``."""

    sound: SoundChoice | None = None
    """This model's sound setting (mix or model), above videogen.sound and below a shot's own sound:; default: videogen.sound."""
    first_frame_in: FirstFrameIn | None = None
    """Where this model's shots take their starting picture (frame or guide), above videogen.first_frame_in and below a shot's own first_frame_in:; default: videogen.first_frame_in."""
    first_frame_with_references: bool | None = None
    """Whether this model uses references sent with a first frame: false blocks a shot that sends both (the plan names first_frame_in: guide), true lets it through; default vidgen's own record (false for bytedance/seedance-*, unknown and not blocked for other models)."""


class ComfyuiSettings(_Strict):
    """``videogen.comfyui``: the ComfyUI server that runs ``provider: comfyui`` shots."""

    colab: str | None = Field(default=None, min_length=1)
    """A Colab session with ComfyUI set up (tools/colab/setup_session.py): vidgen sends the inputs with the colab CLI, runs the job on the VM and downloads the clip; vidgen itself on that VM (vidgen remote) uses its ComfyUI at 127.0.0.1:8188."""
    url: str | None = Field(default=None, pattern=r"^https?://\S+$")
    """Any ComfyUI server, e.g. http://127.0.0.1:8188 (vidgen talks to it over HTTP)."""
    units_per_hour: PositiveFloat = 1.94
    """Compute units the GPU costs per hour (Colab L4: 1.94); a take records its GPU seconds and seconds x this / 3600."""
    text_encoder: Literal["cpu", "gpu"] = "cpu"
    """Where the LTX video graph runs its text encoder (gemma, node 3): cpu (in RAM, no VRAM) or gpu (ComfyUI's default device)."""
    _via: str = PrivateAttr(default="ssh")

    @property
    def via(self) -> str:
        """The route of ``colab:`` calls: the running command's ``--via`` (ssh or exec), never set in video.yaml."""
        return self._via

    def use_route(self, via: str) -> None:
        """Make this command's ``colab:`` calls go by ``via`` (``vidgen generate --via``)."""
        self._via = via

    @model_validator(mode="after")
    def _one_server(self) -> ComfyuiSettings:
        if (self.colab is None) == (self.url is None):
            raise ValueError("videogen.comfyui takes exactly one of colab: <session> (a Colab session) or url: http://host:port (a ComfyUI server)")
        return self


def _known_model_id(model: str) -> bool:
    """Whether ``model`` is an OpenRouter id (author/name) or a workflow kept with vidgen."""
    from vidgen.videogen.comfyui import find_workflow

    return "/" in model.strip("/") or find_workflow(model) is not None


class VideogenConfig(_Strict):
    """The optional ``videogen:`` section: generated video shots through OpenRouter's video API or
    a ComfyUI server. Nothing is paid without ``--pay`` and a budget."""

    provider: Literal["openrouter", "mock", "comfyui"] = "openrouter"
    """openrouter (OpenRouter's video API, paid; OPENROUTER_API_KEY or key_via_proxy), mock (a fake API: no key, nothing sent or charged; for trying the flow) or comfyui (vidgen's own workflows on a ComfyUI server, videogen.comfyui; no money is paid)."""
    comfyui: ComfyuiSettings | None = None
    """The ComfyUI server of provider: comfyui: {colab: <session>} or {url: http://host:port}."""
    budget_usd: float | None = Field(default=None, ge=0)
    """Hard cap in US dollars on what generated video may cost in this project (the ledger videogen-ledger.jsonl counts it); paying needs it."""
    key_via_proxy: bool = False
    """true: a network proxy adds the OpenRouter key (Authorization header) itself, so vidgen sends none and needs no OPENROUTER_API_KEY (also VIDGEN_OPENROUTER_KEY_VIA_PROXY=1)."""
    inline_media: Literal["images", "all"] = "images"
    """How local input files are sent: images (pictures inline as data URLs, as smaller copies; audio and video need hosted https URLs) or all (also audio and video inline: OpenRouter refuses that, so such shots are problems in the plan)."""
    poll_timeout: PositiveFloat = 900.0
    """Seconds to wait for a job before stopping (the job keeps running; a later run polls it again, never paying twice)."""
    crossfade: float = Field(default=0.25, ge=0, le=2)
    """Seconds a placed clip fades in from and out to vidgen's own picture of the beat at its edges (0: a cut); a shot's crossfade: overrides it."""
    color_match: float = Field(default=0.5, ge=0, le=1)
    """Light colour matching of placed clips (0 = as made, 1 = full): evens out colour casts (grey world) and exposure, so clips of different models sit together."""
    host: Literal["none", "quick_tunnel"] = "none"
    """How local audio / video inputs (a shot's voice, its guide render) reach the provider: none (they are not sent; such shots are blocked) or quick_tunnel (a paid run shares only that shot's files through a Cloudflare quick tunnel while its job runs, at most host_max_minutes)."""
    cloudflared: str | None = Field(default=None, min_length=1)
    """The cloudflared program for the quick tunnel that shares audio / video inputs (a path or a command name; default: cloudflared on PATH)."""
    tunnel_protocol: Literal["http2", "quic", "auto"] = "http2"
    """How cloudflared connects to Cloudflare: http2 (TCP port 443, works on most networks), quic (UDP 7844) or auto (cloudflared's choice)."""
    host_max_minutes: float = Field(default=20.0, ge=5, le=120)
    """Hard limit in minutes on how long a quick tunnel stays open, whatever happens; it must leave room for poll_timeout (a shot is blocked otherwise). A tunnel closes as soon as its job reaches a final state."""
    sound: SoundChoice = "mix"
    """Where shots get their sound: mix (vidgen's voice and music; the model is asked for none) or model (the model makes the clip's own sound, kept for a video_clip scene; a placed take still plays vidgen's mix). Above it: videogen.models.<model>.sound, then a shot's sound:."""
    first_frame_in: FirstFrameIn = "frame"
    """Where shots take their starting picture: frame (a first frame image) or guide (spliced into the guide video, for models that take a first frame or references, never both). Above it: videogen.models.<model>.first_frame_in, then a shot's first_frame_in:."""
    first_frame_dissolve: float = Field(default=0.4, gt=0, le=2)
    """Seconds the starting picture dissolves into the guide with first_frame_in: guide; the combined guide stays as long as the guide and it is the guide's dissolve, not the film's."""
    sheet_background: str = Field(default="black", min_length=1)
    """What the panels of a sheet composed from subjects: sit on: black, location (the shot's location panel, blurred, a little brighter and tinted with its own average colour, filling the sheet; black for a shot without a location subject), a colour "#rrggbb" or a picture file; a shot's sheet_background: overrides it."""
    models: dict[str, VideogenModelSettings] = Field(default_factory=dict)
    """Settings per video model, by its OpenRouter id, e.g. {"bytedance/seedance-2.0-mini": {sound: model, first_frame_in: guide}}; other models keep videogen.sound and videogen.first_frame_in."""

    @field_validator("models")
    @classmethod
    def _model_ids(cls, value: dict[str, VideogenModelSettings]) -> dict[str, VideogenModelSettings]:
        for model in value:
            if not _known_model_id(model):
                raise ValueError(f"OpenRouter model ids look like author/name (e.g. bytedance/seedance-2.0-mini), not {model!r}")
        return value

    @model_validator(mode="after")
    def _comfyui_server(self) -> VideogenConfig:
        if self.provider == "comfyui" and self.comfyui is None:
            raise ValueError("videogen.provider: comfyui needs videogen.comfyui: {colab: <session>} or {url: http://host:port}")
        return self

    def sound_for(self, model: str, shot_sound: SoundChoice | None = None) -> SoundChoice:
        """The sound setting of a shot of ``model``: its own ``shot_sound``, else this model's
        entry under ``models``, else ``sound``."""
        entry = self.models.get(model)
        return shot_sound or (entry.sound if entry is not None else None) or self.sound

    def first_frame_in_for(self, model: str, shot_first_frame_in: FirstFrameIn | None = None) -> FirstFrameIn:
        """Where a shot of ``model`` takes its starting picture: its own ``shot_first_frame_in``,
        else this model's entry under ``models``, else ``first_frame_in``."""
        entry = self.models.get(model)
        return shot_first_frame_in or (entry.first_frame_in if entry is not None else None) or self.first_frame_in


class StyleSheet(_Strict):
    """``style_sheet:``: the look of the generated video shots, in words for
    every shot prompt and in style frames made by the image provider (``vidgen generate sheets``)
    that shots take as references."""

    palette: str | list[Annotated[str, Field(min_length=1)]] | None = None
    """The colours, in words or a list (hex or names), e.g. [teal, warm orange, off-white]."""
    era: str | None = Field(default=None, min_length=1)
    """When it looks set, e.g. "present day" or "1970s"."""
    lens: str | None = Field(default=None, min_length=1)
    """How it is filmed, e.g. "35 mm, shallow depth of field, handheld"."""
    notes: str | None = Field(default=None, min_length=1)
    """Any other words about the look, e.g. "soft overcast light, gentle film grain"."""
    references: list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    """Pictures of your own (relative to the project) every shot takes as style references (approval does not apply to them)."""
    frames: int = Field(default=1, ge=0, le=4)
    """How many style frames to generate (stills that show the look; 0: none)."""
    frame_prompt: str | None = Field(default=None, min_length=1)
    """What the style frames show; default: "a representative still of the film"."""
    seed: int | None = Field(default=None, ge=0)
    """Another number asks for other style frames of the same words."""
    approved: bool = False
    """true once you have looked at the style frames and want shots to use them (without it, no video job uses them)."""

    def words(self) -> str:
        """The look in words: ``palette ...; era ...; lens ...; notes`` (``""`` when empty)."""
        palette = ", ".join(self.palette) if isinstance(self.palette, list) else self.palette
        parts = [f"palette {palette}" if palette else None, self.era, self.lens, self.notes]
        return "; ".join(" ".join(p.split()).rstrip(".") for p in parts if p)


#: ``vidgen lint`` rule names. :class:`LintRules` has one field per name and
#: :mod:`vidgen.lint` one rule per name (a test keeps the three in sync).
LINT_RULES: tuple[str, ...] = (
    "off_frame",
    "safe_area",
    "text_overlap",
    "covered_text",
    "label_spacing",
    "min_font",
    "contrast",
    "max_words",
    "overlay_overlap",
    "host_overlap",
    "walk_overlap",
    "off_stage",
    "character_overlap",
    "prop_overlap",
    "bubble_overlap",
    "facing_away",
    "hidden_speaker",
    "small_speaker",
    "offscreen_action",
    "iso_ground",
    "mouth_without_voice",
    "look_alike",
    "narration_speed",
    "dead_air",
    "animation_overrun",
    "rushed_animation",
    "cutaway_hides",
    "talked_over",
    "readback",
    "unclear_speech",
    "concept_colors",
    "said_before_shown",
    "unsaid_reveal",
    "iso_labels",
    "music_check",
    "science_scale",
    "science_location",
    "science_direction",
    "science_energy",
    "science_naming",
    "science_pathway",
    "science_counts",
    "genetics_ratio",
    "genetics_pedigree",
    "genetics_linkage",
    "genetics_hwe",
    "genetics_crispr",
    "genetics_karyotype",
    "genetics_hgvs",
    "calc_numbers",
    "calc_units",
    "calc_sigfigs",
    "plot_units",
    "plot_log",
    "plot_errors",
    "plot_series",
    "plot_truncated",
    "plot_conserved",
    "plot_fit_claims",
    "orbit_period",
    "orbit_speed",
    "orbit_dv",
    "orbit_transfer",
    "orbit_distance",
    "orbit_date",
    "orbit_scale",
    "orbit_conserved",
    "orbit_crash",
    "particle_mass",
    "particle_charge",
    "particle_spin",
    "particle_lifetime",
    "branching_ratio",
    "conservation_claim",
    "feynman_boson",
    "kinematics_number",
    "detector_signature",
    "significance_claim",
    "simulated_label",
    "particle_units",
    "shorts_safe_area",
    "overlay_face",
    "shorts_length",
    "generated_footage",
    "three_d_off_frame",
    "three_d_hidden",
    "web_clipped",
    "space_scene",
    "quiz_answer",
)
RuleName = Literal[
    "off_frame",
    "safe_area",
    "text_overlap",
    "covered_text",
    "label_spacing",
    "min_font",
    "contrast",
    "max_words",
    "overlay_overlap",
    "host_overlap",
    "walk_overlap",
    "off_stage",
    "character_overlap",
    "prop_overlap",
    "bubble_overlap",
    "facing_away",
    "hidden_speaker",
    "small_speaker",
    "offscreen_action",
    "iso_ground",
    "mouth_without_voice",
    "look_alike",
    "narration_speed",
    "dead_air",
    "animation_overrun",
    "rushed_animation",
    "cutaway_hides",
    "talked_over",
    "readback",
    "unclear_speech",
    "concept_colors",
    "said_before_shown",
    "unsaid_reveal",
    "iso_labels",
    "music_check",
    "science_scale",
    "science_location",
    "science_direction",
    "science_energy",
    "science_naming",
    "science_pathway",
    "science_counts",
    "genetics_ratio",
    "genetics_pedigree",
    "genetics_linkage",
    "genetics_hwe",
    "genetics_crispr",
    "genetics_karyotype",
    "genetics_hgvs",
    "calc_numbers",
    "calc_units",
    "calc_sigfigs",
    "plot_units",
    "plot_log",
    "plot_errors",
    "plot_series",
    "plot_truncated",
    "plot_conserved",
    "plot_fit_claims",
    "orbit_period",
    "orbit_speed",
    "orbit_dv",
    "orbit_transfer",
    "orbit_distance",
    "orbit_date",
    "orbit_scale",
    "orbit_conserved",
    "orbit_crash",
    "particle_mass",
    "particle_charge",
    "particle_spin",
    "particle_lifetime",
    "branching_ratio",
    "conservation_claim",
    "feynman_boson",
    "kinematics_number",
    "detector_signature",
    "significance_claim",
    "simulated_label",
    "particle_units",
    "shorts_safe_area",
    "overlay_face",
    "shorts_length",
    "generated_footage",
    "three_d_off_frame",
    "three_d_hidden",
    "web_clipped",
    "space_scene",
    "quiz_answer",
]
#: Severity of a lint finding; ``off`` disables a rule.
Severity = Literal["error", "warning", "info", "off"]
#: A fraction of the frame's shorter side (its height for landscape video).
Fraction = Annotated[float, Field(gt=0, lt=1)]


class RuleConfig(_Strict):
    """Settings every lint rule has."""

    severity: Severity | None = None
    """Severity of all this rule's findings (error, warning, info), or off; default: the rule's own."""


class OffFrameRule(RuleConfig):
    """``off_frame``: an object cut off by the frame edge."""

    tolerance: Fraction = 0.004
    """How far (fraction of the frame's shorter side) an object may cross the edge unflagged."""


class SafeAreaRule(RuleConfig):
    """``safe_area``: text inside the frame but outside the safe area (the scene's margins)."""

    tolerance: Fraction = 0.01
    """How far (fraction of the frame's shorter side) text may cross the safe area unflagged."""


class TextOverlapRule(RuleConfig):
    """``text_overlap``: two texts whose boxes overlap."""

    min_overlap: Fraction = 0.1
    """Overlap (fraction of the smaller box's area) from which two texts count as overlapping."""


class CoveredTextRule(RuleConfig):
    """``covered_text``: a shape or image drawn on top of text."""

    min_covered: Fraction = 0.02
    """Part of the middle of the text's box that must show the shape's colour to be reported."""


class LabelSpacingRule(RuleConfig):
    """``label_spacing``: a label on its own coloured plate (a callout label, a tag) touching
    other text."""

    min_gap: Fraction = 0.02
    """Smallest gap (fraction of the frame's shorter side) between a label's plate and other text (0.02: 7 px at 360p, 22 px at 1080p)."""


class MinFontRule(RuleConfig):
    """``min_font``: text too small for the frame (cap height, fraction of the shorter side)."""

    min_size: Fraction = 0.025
    """Warning below this cap height (0.025: 12 px at 480p, 27 px at 1080p)."""
    error_size: Fraction = 0.018
    """Error below this cap height (0.018: 8.6 px at 480p, 19.4 px at 1080p)."""

    @model_validator(mode="after")
    def _ordered(self) -> MinFontRule:
        if self.error_size > self.min_size:
            raise ValueError("error_size must not be larger than min_size")
        return self


class ContrastRule(RuleConfig):
    """``contrast``: WCAG contrast ratio of text against what is behind it."""

    min_ratio: float = Field(default=4.5, ge=1, le=21)
    """Minimum ratio for normal text (WCAG AA: 4.5)."""
    large_ratio: float = Field(default=3.0, ge=1, le=21)
    """Minimum ratio for large text (WCAG AA: 3)."""
    large_size: Fraction = 0.045
    """Cap height (fraction of the shorter side) from which text counts as large."""
    dimmed_ratio: float = Field(default=2.0, ge=1, le=21)
    """Minimum ratio for text faded on purpose (opacity below 1, e.g. a previous bullet)."""


class MaxWordsRule(RuleConfig):
    """``max_words``: too many words on screen at once."""

    max_words: PositiveInt = 40
    """Most words of visible text (not code or math) in one still."""


class OverlayOverlapRule(RuleConfig):
    """``overlay_overlap``: an overlay (lower third, watermark...) drawn over the scene's text or icons."""

    min_overlap: Fraction = 0.05
    """Part of a scene object's box an overlay must cover to be reported."""


class HostOverlapRule(RuleConfig):
    """``host_overlap``: the cartoon host (``host:``) overlapping the scene's content, a caption or another overlay."""

    min_overlap: Fraction = 0.02
    """Part of the smaller of the two boxes they must share to be reported."""


class WalkOverlapRule(RuleConfig):
    """``walk_overlap``: a character's walk (``walk_to``, ``enter``) ends on another character."""

    min_overlap: Fraction = 0.25
    """Share of the narrower character's width the two must share side by side to be reported."""


class OffStageRule(RuleConfig):
    """``off_stage``: a character partly outside the view (not while it enters or exits); in a shot, a character the shot frames."""

    min_hidden: Fraction = 0.05
    """Share of the character's box outside the view from which it is reported."""


class CharacterOverlapRule(RuleConfig):
    """``character_overlap``: two characters standing on each other (neither walked there in the beat)."""

    min_overlap: Fraction = 0.25
    """Share of the narrower character's width the two must share side by side to be reported."""


class PropOverlapRule(RuleConfig):
    """``prop_overlap``: two props standing on the floor at about the same depth drawn over each other (a door and the sofa against the wall)."""

    min_overlap: Fraction = 0.15
    """Share of the narrower prop's width the two must share side by side to be reported."""


class BubbleOverlapRule(RuleConfig):
    """``bubble_overlap``: a speech bubble covering a character's face, another bubble or an effect symbol."""

    min_overlap: Fraction = 0.1
    """Share of the face's box (or of the smaller bubble's box, or of the effect symbol's box) the bubble must cover to be reported."""


class FacingAwayRule(RuleConfig):
    """``facing_away``: a speaking character facing away from the one it talks to."""


class HiddenSpeakerRule(RuleConfig):
    """``hidden_speaker``: a speaking character whose face something in front of it hides."""

    min_hidden: Fraction = 0.5
    """Share of the face's box covered by things drawn in front from which it is reported."""
    min_hidden_features: Fraction = 0.25
    """On an iso place: share of the box of its eyes and mouth that what stands in front of it really covers (its opaque pixels) from which it is reported."""


class SmallSpeakerRule(RuleConfig):
    """``small_speaker``: a speaking character too small on screen to read its face and lip sync."""

    min_face: Fraction = 0.075
    """Smallest acceptable height of a speaking character's head on screen (its box, fraction of the frame's shorter side: 0.075 is 36 px at 480p, 81 px at 1080p; a character on a level has about 0.07 at character_size small, 0.095 at medium)."""
    max_tagged_words: NonNegativeInt = 12
    """On an iso place, a small speaker whose name tag shows (or with a speech bubble) is not reported for a line of at most this many words: the tag shows who speaks a short line; a longer one needs its face (a closer shot)."""


class OffscreenActionRule(RuleConfig):
    """``offscreen_action``: on an iso place, something a beat does (a walk, a small thing picked up, given or put down, a door, lamp or flowers changing, an object appearing or going) that the camera mostly does not show while it happens."""

    min_seen: Fraction = 0.5
    """Least share of the action's frames on which at least half of what acts (the character's box, the object's picture) is in view."""


class IsoGroundRule(RuleConfig):
    """``iso_ground``: an iso place with the fixed wide view (``wide: fixed``) on a map too small to fill the frame for its format and character size, so the background shows around it; the hint names the map size that fills it. For an outdoor place in the whole-place wide view (``auto`` / ``fill``) an info-level hint names the fixed view and that size."""

    hint: bool = True
    """The info-level hint for outdoor places in the whole-place wide view; false: only the fixed view's warning."""


class MouthWithoutVoiceRule(RuleConfig):
    """``mouth_without_voice``: a character's lip sync showing a speech shape while no narration is heard."""


class LookAlikeRule(RuleConfig):
    """``look_alike``: two generated characters of the video too alike to tell apart at a glance."""

    min_contrast: float = Field(default=0.35, ge=0, le=1)
    """Lowest acceptable contrast score of two characters (0 the same look, 1 fully different: silhouette, colours, accessories)."""


class ConceptColorsRule(RuleConfig):
    """``concept_colors``: the video's ``terms:`` colours (one colour per concept): too many, too faint on the background, or a scene colouring a term otherwise."""

    max_colors: PositiveInt = 5
    """Most different concept colours a video should use (more and none stands out)."""
    min_contrast: float = Field(default=4.5, ge=1, le=21)
    """Lowest acceptable WCAG contrast of a concept colour on the theme background (4.5: AA for normal text)."""


class SaidBeforeShownRule(RuleConfig):
    """``said_before_shown``: the narration names an on-screen label clearly before the label shows."""

    min_lead: PositiveFloat = 1.5
    """Seconds the word may come before its label shows unflagged (the label's arrival is known to the beat-end still before it, or to the action that shows it)."""
    max_words: PositiveInt = 4
    """Texts of more words are sentences, not labels, and are not checked."""


class UnsaidRevealRule(RuleConfig):
    """``unsaid_reveal``: a beat brings new labels the scene's narration never names."""

    severity: Severity | None = "off"
    """Severity of its findings (default: off; set info or warning to turn it on)."""
    max_words: PositiveInt = 4
    """Texts of more words are sentences, not labels, and are not checked."""


class IsoLabelsRule(RuleConfig):
    """``iso_labels``: an ``iso_diagram`` label covering a block it does not name, overlapping another label, hiding a connector, or far from what it names without a leader line."""

    min_cover: Fraction = 0.1
    """Share of a label's box over another block from which it is reported."""
    min_overlap: Fraction = 0.05
    """Share of the smaller of two labels' boxes they must share to be reported."""
    max_gap: Fraction = 0.06
    """Farthest a label without a leader line may stand from what it names (fraction of the frame's shorter side: 0.06 is 29 px at 480p)."""


#: Topics of ``vidgen music check`` the ``music_check`` lint rule can report.
MusicCheckTopic = Literal["voice range", "highs", "bass", "steadiness", "peaks", "loop seam", "key", "sections", "tempo"]


class MusicCheckRule(RuleConfig):
    """``music_check``: a project piece (a score file under assets/music) the video plays that `vidgen music check` finds too loud in the voice's range, too bright, boomy, unsteady, peaky or clicking at its loop; checked once per version of the file (cached in build/music)."""

    topics: list[MusicCheckTopic] = Field(default_factory=lambda: ["voice range", "highs", "bass", "steadiness", "peaks", "loop seam"])
    """The check's topics reported (what matters under a voice; add key, sections or tempo for the musical ones)."""


class ScienceScaleRule(RuleConfig):
    """``science_scale``: on a cell scene with a scale bar and without not_to_scale, an object or the cell sized far outside its textbook range; counts of one-per-cell structures far off."""

    factor: float = Field(default=1.5, ge=1.0, le=20.0)
    """How far outside the textbook range a size must be to be reported (1.5: above 1.5 × its largest or below its smallest / 1.5)."""


class ScienceLocationRule(RuleConfig):
    """``science_location``: narration placing a process or a thing where it never is (glycolysis in the mitochondria, translation in the nucleus) or where the cell scene does not show it."""


class ScienceDirectionRule(RuleConfig):
    """``science_direction``: narration giving a wrong direction: RNA or DNA made 3′ to 5′, a ribosome reading mRNA 3′ to 5′, a protein made C to N, kinesin to the minus end, dynein to the plus end, protons pumped into the matrix or stroma, Na⁺ pumped in or K⁺ out."""


class ScienceEnergyRule(RuleConfig):
    """``science_energy``: narration calling transport active (or uphill) where the picture shows passive transport, or active transport in a scene that shows no energy source."""


class ScienceNamingRule(RuleConfig):
    """``science_naming``: a scene's gene written as its protein or the other way round, in the wrong case for the species, or a gene in a label without italics."""


class SciencePathwayRule(RuleConfig):
    """``science_pathway``: narration saying a pathway node activates another where the scene's arc inhibits it, or the other way round; phosphorylates where it dephosphorylates."""


class ScienceCountsRule(RuleConfig):
    """``science_counts``: a number in the narration that contradicts the textbook (net 4 ATP from glycolysis, 2 NADH per turn of the citric acid cycle, 2 Na⁺ out per pump cycle…)."""


class GeneticsRatioRule(RuleConfig):
    """``genetics_ratio``: in a cross scene, a ratio (3 : 1 for a dihybrid) or a share of a phenotype among the offspring, sons or daughters (half the sons affected) said in the narration that does not follow from the cross."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a share said as an approximation ("about 40 %") may differ from the cross's."""


class GeneticsPedigreeRule(RuleConfig):
    """``genetics_pedigree``: a pedigree chart that does not fit its stated mode (error); narration with a dominant trait skipping a generation without reduced penetrance, father-to-son transmission of an X-linked trait, or a carrier or risk probability that differs from the chart's."""


class GeneticsLinkageRule(RuleConfig):
    """``genetics_linkage``: a recombination frequency said to be over 50 %, a distance in cM or an RF that differs from the scene's map or cross, close loci called unlinked or unlinked loci called linked."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a distance or RF said as an approximation ("about 18 cM") may differ from the scene's."""


class GeneticsHweRule(RuleConfig):
    """``genetics_hwe``: Hardy–Weinberg arithmetic in the narration: q against the incidence (q² = incidence), the carrier frequency against 2pq (≈ 2q), carriers called q², a population scene's numbers."""

    tolerance: float = Field(default=0.1, ge=0, le=0.5)
    """How far (relative) two numbers said may disagree (1 in 25 for 2pq = 1 in 25.5 is fine)."""


class GeneticsCrisprRule(RuleConfig):
    """``genetics_crispr``: narration naming a wrong PAM for the Cas (TTTV for SpCas9), a cut other than 3 bp upstream of the PAM (downstream, inside it), sticky ends for Cas9, the PAM before the protospacer or on the target strand, a spacer length the enzyme does not use."""


class GeneticsKaryotypeRule(RuleConfig):
    """``genetics_karyotype``: ISCN notation in narration or on screen that does not parse or lists its changes out of order, a karyotype or a sex-chromosome syndrome given the wrong sex (45,X male), a condition the karyotype scene does not show (trisomy 21 for 47,XY,+18)."""


class GeneticsHgvsRule(RuleConfig):
    """``genetics_hgvs``: HGVS in narration or on screen that is invalid or not the mutation scene's variant, legacy numbering (Glu6Val for HBB) without saying it is legacy; legacy shorthand (ΔF508, R553X) as info."""


class CalcNumbersRule(RuleConfig):
    """``calc_numbers``: a number in the narration or on screen (title, caption, labels, notes) that refers to a calculation's value — by its unit, its meaning or its name — and differs from what the calculation computes by more than the way it was written ("thirty kilometres per second" fits 29.8 km/s; "about" also allows rounding to one or two significant figures)."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a value said with "about" may differ from the computed one, beyond rounding it to one or two significant figures."""


class CalcUnitsRule(RuleConfig):
    """``calc_units``: a value said in a unit of another dimension than its quantity ("a speed of 30 kilometres"; a result named by its meaning with a unit of another kind), or in the right kind of unit but off by a power of 1000 (30 m/s for 29.8 km/s, mg for µg)."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """As calc_numbers: how far a value said with "about" may be off once the factor of 1000 is taken out."""


class CalcSigfigsRule(RuleConfig):
    """``calc_sigfigs``: a calculation whose sig claims more significant figures than its inputs give, or a number said for a result with more figures than it has (29.78 km/s for a result known to 3)."""


class PlotUnitsRule(RuleConfig):
    """``plot_units``: a plot axis without a unit where its quantity has one: a physical quantity named in its title without a unit (time, energy, distance, temperature...), or fit parameters given units while the axis has none."""


class PlotLogRule(RuleConfig):
    """``plot_log``: a log axis with something it cannot show: error bars, a fitted curve or its band reaching zero or below (drawn to the axis edge), a reference line or range at or below zero, or data refused when the plot is resolved (a CSV or a model)."""


class PlotErrorsRule(RuleConfig):
    """``plot_errors``: error bars without a stated meaning (error: sd, sem, ci95, range, poisson or other), or narration calling them something they are not declared to be ("standard deviation" for error: sem)."""


class PlotSeriesRule(RuleConfig):
    """``plot_series``: series a viewer cannot tell apart: several series in one panel with the legend turned off and no annotation naming them, or a placeholder name (series 1, data)."""


class PlotTruncatedRule(RuleConfig):
    """``plot_truncated``: bars that do not start at zero, which exaggerates differences: a histogram on a y axis with a break, a bar_chart with a baseline other than 0 and every bar on one side of it."""


class PlotConservedRule(RuleConfig):
    """``plot_conserved``: a quantity a plot's model declares conserved that drifts by more than tolerance over the run: use method: leapfrog (symplectic, the energy error stays bounded) or a smaller step."""

    tolerance: float = Field(default=0.01, gt=0, le=0.5)
    """The largest relative drift max |q − q₀| / max |q| accepted."""


class PlotFitClaimsRule(RuleConfig):
    """``plot_fit_claims``: narration or a note on a plot with fits stating a fitted value ("a half-life of eight days", "exponent three halves", "the peak at 126 GeV") that the fit does not give, its uncertainty considered."""

    sigmas: float = Field(default=2.0, gt=0, le=10)
    """How many standard errors of the fitted value a said value may differ by (besides its own rounding)."""
    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a value said with "about" may differ."""


class _OrbitNumbersRule(RuleConfig):
    """Settings of the orbital rules that compare said numbers with the model."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a value said with "about" may differ, beyond rounding it to one or two significant figures."""


class OrbitPeriodRule(_OrbitNumbersRule):
    """``orbit_period``: a period said or shown for a body of an orbit scene ("Mars takes three years") that its orbit does not have — Kepler's third law with the scene's masses; "Mars takes about two years" fits 1.88 yr."""


class OrbitSpeedRule(_OrbitNumbersRule):
    """``orbit_speed``: a speed against the scene's model: vis-viva at the point named (perihelion, aphelion, periapsis...), anywhere along the orbit otherwise, escape and circular speeds, a flyby's v∞ and Sun-frame speeds, the cannon's shots."""


class OrbitDvRule(_OrbitNumbersRule):
    """``orbit_dv``: a Δv said for a burn or a transfer (the first, the second, the total) that the scene does not compute, or a gravity assist's gain or turning angle."""


class OrbitTransferRule(_OrbitNumbersRule):
    """``orbit_transfer``: a transfer time, a phase angle (the lead at departure), a synodic period or the time between launch windows, or the wait, against the scene's transfer and bodies."""


class OrbitDistanceRule(_OrbitNumbersRule):
    """``orbit_distance``: a distance ("the Moon is 384,000 km away" fits; "L2 is 15 million km away" does not), an altitude, a radius or diameter, a Lagrange point's distance, or a ratio of sizes ("eleven times as wide") against the scene."""


class OrbitDateRule(RuleConfig):
    """``orbit_date``: the date of an opposition or a conjunction of a planet seen from the Earth (a day, a month, a year; a month alone against an orbit scene's event) that JPL's approximate elements do not give (1800–2050)."""

    days: float = Field(default=3.0, ge=0, le=60)
    """How many days a said day may differ from the computed event (the elements are good to a day or so)."""


class OrbitScaleRule(RuleConfig):
    """``orbit_scale``: a picture called "to scale" (true scale, real sizes) that is not: bodies drawn enlarged, a log view, the sizes picture's distances, the tides schematic."""


class SpaceSceneRule(RuleConfig):
    """``space_scene``: what a ``space`` scene's params show before anything is drawn: a world that turns more than ``degrees`` a frame under the orbit data's speed-up or its own spin (it strobes), an enlarged body that covers another, worlds standing inside each other; a scene whose parts cost more than ``seconds`` a frame at 1280x720 by the cookbook's cost table."""

    degrees: float = Field(default=12.0, gt=0, le=180)
    """The largest turn of a globe in one frame before it is reported (12: five days a second at 30 fps, as vidgen/space-bodies' own check)."""
    seconds: float = Field(default=2.0, gt=0, le=600)
    """The expected seconds a frame at 1280x720 (2 cores, software GL) from which a scene's combination of parts is reported, with the estimate and the minutes its frames take."""


class QuizAnswerRule(RuleConfig):
    """``quiz_answer``: a ``quiz`` scene whose answer line gives another option than ``answer:``: its letter ("The answer is A."), only its text ("Mercury."), or, in English, the question answered with it ("The hottest planet is Mercury")."""


class OrbitConservedRule(RuleConfig):
    """``orbit_conserved``: an n-body orbit run whose energy, angular momentum or Jacobi constant drifts (or a figure-eight that does not close) by more than tolerance: the motion shows the integrator's error; a smaller step, or leapfrog."""

    tolerance: float = Field(default=0.01, gt=0, le=0.5)
    """The largest relative drift accepted (the run's largest |ΔE/E|, |ΔL/L|, |ΔC/C|)."""


class OrbitCrashRule(RuleConfig):
    """``orbit_crash``: a periapsis inside an atmosphere (below the Earth's Kármán line, 100 km; Mars's entry interface) that validation lets through, a flyby through the air, or bodies of an n-body run passing through each other."""


class ParticleMassRule(RuleConfig):
    """``particle_mass``: a particle's mass said or shown differently from PDG 2024 ("the Z weighs about 91 GeV" fits; "the W weighs 91 GeV" does not — that is the Z's), with a did-you-mean and a MeV / GeV mix-up hint; quark masses within 30 % (the scheme)."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a mass said with "about" may differ, beyond rounding it to one or two significant figures."""


class ParticleChargeRule(RuleConfig):
    """``particle_charge``: a particle's electric charge said wrong ("the down quark has charge +2/3": −1/3; "the neutron is positively charged"); a charge said without a sign is compared by size."""


class ParticleSpinRule(RuleConfig):
    """``particle_spin``: a particle's spin said wrong ("the photon has spin 1/2", "the Higgs boson is a fermion")."""


class ParticleLifetimeRule(RuleConfig):
    """``particle_lifetime``: a mean life, half-life (τ ln 2) or width said for a particle differently from PDG 2024 ("the muon lives 2.2 microseconds" fits 2.197 µs); a moving particle's dilated life is kinematics_number's."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a value said with "about" may differ, beyond rounding it to one or two significant figures."""


class BranchingRatioRule(RuleConfig):
    """``branching_ratio``: a branching ratio said wrong ("most Higgs bosons decay to two photons": bb̄ 58 %, γγ 0.23 %; "the Z decays to hadrons 70 % of the time" fits 69.9 %), "most", "rarely", "the most common" and percentages against the tables."""

    tolerance: float = Field(default=0.1, ge=0, le=0.5)
    """How far (relative) a share said with "about" may differ."""


class ConservationClaimRule(RuleConfig):
    """``conservation_claim``: a reaction or decay called allowed that the conservation checker forbids (or forbidden that it allows), "forbidden by baryon number" for one that conserves it, "conserves charge" for one that does not; the process written with an arrow, said in words, or the scene's own ("this decay")."""


class FeynmanBosonRule(RuleConfig):
    """``feynman_boson``: the wrong boson for an interaction: a coupling the Standard Model does not have ("gluons couple to electrons", "the Higgs boson couples to photons": only through a loop), a force a particle does not feel, flavour changed by a boson other than the W ("a photon changes the quark's flavour"), a boson named as exchanged that the feynman scene's diagram does not have."""


class KinematicsNumberRule(RuleConfig):
    """``kinematics_number``: a momentum, energy, invariant mass, Q value, decay length, opening angle or γ said in a kinematics scene that it does not compute; a decay length βγcτ or dilated life γτ said with a momentum or γ ("a 5 GeV muon travels about 30 km"); a threshold said with a reaction written out."""

    tolerance: float = Field(default=0.05, ge=0, le=0.5)
    """How far (relative) a value said with "about" may differ (decay lengths: at least 10 %)."""


class DetectorSignatureRule(RuleConfig):
    """``detector_signature``: a detector signature said wrong ("photons leave tracks", "neutrinos are seen in the calorimeter", "muons stop in the ECAL", "neutrons curve in the field") against the signatures of the detector scene."""


class SignificanceClaimRule(RuleConfig):
    """``significance_claim``: a p-value said as the chance the result is wrong or the particle exists ("five sigma means 99.99994 % sure the Higgs exists"), a "one in N" or percentage that does not match the σ said, a σ said for a mass_spectrum that it does not compute."""

    sigmas: float = Field(default=0.5, ge=0, le=5)
    """How far a σ said for a spectrum may be from what it computes (plus 0.5 with "about", plus the rounding)."""


class SimulatedLabelRule(RuleConfig):
    """``simulated_label``: simulated data called real ("real collision data", "data from the LHC") in a scene that simulates them, or a plot of simulated particle data or an event display whose screen does not say "simulated"."""


class ParticleUnitsRule(RuleConfig):
    """``particle_units``: masses written both in GeV (natural units, c = 1) and GeV/c² on screen in one video (info)."""


class NarrationSpeedRule(RuleConfig):
    """``narration_speed``: a beat spoken too fast or too slow (spoken words, or characters, per second)."""

    unit: Literal["auto", "words", "characters"] = "auto"
    """What is counted: words, characters (letters and digits), or auto: words for languages schu-video-generator has a word rate for (en, pt, es, fr, de, it; also a video without language), else characters."""
    min_rate: PositiveFloat | None = None
    """Slowest acceptable rate per second in the unit; default the language's (English 1.8 words = 108 a minute; characters 8)."""
    max_rate: PositiveFloat | None = None
    """Fastest acceptable rate per second in the unit; default the language's (English 3.5 words = 210 a minute; characters 17)."""
    min_words: PositiveInt = 5
    """Beats with fewer spoken words are not checked (their rate is mostly pauses)."""

    @model_validator(mode="after")
    def _ordered(self) -> NarrationSpeedRule:
        if self.min_rate is not None and self.max_rate is not None and self.min_rate >= self.max_rate:
            raise ValueError("min_rate must be smaller than max_rate")
        return self

    def limits(self, language: str | None) -> tuple[str, float, float]:
        """``(unit, min_rate, max_rate)`` for a video in ``language``: the configured values, the
        missing ones from the language's range."""
        from vidgen.languages import CHARACTER_RATE, language_rules

        words = language_rules(language).words_per_second
        unit = ("words" if words is not None else "characters") if self.unit == "auto" else self.unit
        default = (words or (1.8, 3.5)) if unit == "words" else CHARACTER_RATE
        low = self.min_rate if self.min_rate is not None else default[0]
        high = self.max_rate if self.max_rate is not None else default[1]
        return unit, low, max(high, low + 1e-6)


class DeadAirRule(RuleConfig):
    """``dead_air``: nothing on screen changes for too long."""

    max_seconds: PositiveFloat = 6.0
    """Longest acceptable stretch without any visual change, in seconds."""
    min_change: Fraction = 0.0002
    """Part of the frame that must change between two frames to count as a change."""


class AnimationOverrunRule(RuleConfig):
    """``animation_overrun``: a beat's animations take longer than its narration (+ pad)."""

    tolerance: float = Field(default=0.1, ge=0)
    """Seconds a beat may run past its narration and pad unflagged."""


class RushedAnimationRule(RuleConfig):
    """``rushed_animation``: animations squeezed to fit a beat that is too short for them."""

    min_run_time: PositiveFloat = 0.5
    """Shortest acceptable run time (seconds) of an animation `play_steps` had to shorten."""
    max_speedup: float = Field(default=1.5, ge=1.0)
    """Fastest acceptable speed-up of a walk or a jump on a platform level, or a walk on an iso place, squeezed into its beat (its own time over the time it got)."""


class CutawayHidesRule(RuleConfig):
    """``cutaway_hides``: a step of the scene plays while a ``cutaways`` overlay covers the frame."""


class TalkedOverRule(RuleConfig):
    """``talked_over``: a beat's ``overlap`` starts so early that whole words of the line before are spoken under it,
    or its ``interrupt`` cuts that line before whole words."""


class ReadbackRule(RuleConfig):
    """``readback``: a beat whose audio, transcribed by `vidgen readback`, differs from its text."""

    max_wer: float = Field(default=0.1, ge=0, lt=1)
    """Highest acceptable word error rate (differing words / words of the text); also `vidgen readback`'s threshold."""


class UnclearSpeechRule(RuleConfig):
    """``unclear_speech``: words the speech-to-text heard with low confidence, after an unusual pause, or differently from the text (`vidgen lint --readback`; `vidgen readback`'s word flags)."""

    min_probability: float = Field(default=0.5, gt=0, le=1)
    """A word heard with a probability below this is unclear (the rule's severity)."""
    doubtful_probability: float = Field(default=0.75, gt=0, le=1)
    """A word heard with a probability below this (and not below min_probability) is doubtful (info)."""
    max_gap: PositiveFloat = 0.5
    """Seconds of silence between two words inside a sentence (not at punctuation or a voice sound) from which the pause is unclear."""

    @model_validator(mode="after")
    def _ordered(self) -> UnclearSpeechRule:
        if self.min_probability > self.doubtful_probability:
            raise ValueError("min_probability must not be larger than doubtful_probability")
        return self


class ShortsSafeAreaRule(RuleConfig):
    """``shorts_safe_area``: in a Short (``shorts:``), text or a character's face where the phone app covers the frame (its buttons and texts), or an overlay (a caption, the hook) over a face."""

    tolerance: Fraction = 0.01
    """How far (fraction of the frame's shorter side) text may reach into the covered parts unflagged."""
    min_face: Fraction = 0.25
    """Share of a face's box under the app's parts from which it is reported."""
    min_cover: Fraction = 0.1
    """Share of a face's box under an overlay (a caption, the hook) from which it is reported."""


class OverlayFaceRule(RuleConfig):
    """``overlay_face``: an overlay that keeps off faces (a ``hud``) whose text or plate covers a character's face anyway."""

    min_cover: Fraction = 0.15
    """Share of a face's box under the overlay's texts and plates from which it is reported."""


class ShortsLengthRule(RuleConfig):
    """``shorts_length``: a Short (``shorts:``) longer than its ``max_seconds``."""


class GeneratedFootageRule(RuleConfig):
    """``generated_footage``: a scene shows generated video takes: disclose AI-generated footage where the platform asks (a warning for the mock provider's test clip)."""


class ThreeDOffFrameRule(RuleConfig):
    """``three_d_off_frame``: in a ``3d`` scene, an object the beat is about (an object or camera action names it, or a stand-in says the line) mostly outside the frame or behind the camera."""

    max_off: Fraction = 0.5
    """Share of the object's sphere outside the frame from which it is reported."""


class ThreeDHiddenRule(RuleConfig):
    """``three_d_hidden``: in a ``3d`` scene, an object the beat is about mostly hidden behind nearer objects (estimated from the objects' spheres)."""

    max_hidden: Fraction = 0.7
    """Share of the object's sphere (the part in the frame) nearer objects cover from which it is reported."""


class WebClippedRule(RuleConfig):
    """``web_clipped``: in a ``web`` scene, page text cut by its own box or an ancestor's (``overflow`` other than visible), or by the page's box where the page does not reach the frame's edge."""

    tolerance: Fraction = 0.004
    """How much of the text (fraction of the frame's shorter side) may be cut unflagged."""


class LintRules(_Strict):
    """Per-rule settings of ``vidgen lint``."""

    off_frame: OffFrameRule = Field(default_factory=OffFrameRule)
    """Objects cut off by the frame edge (default: error for text, warning for other objects)."""
    safe_area: SafeAreaRule = Field(default_factory=SafeAreaRule)
    """Text outside the safe area (default: warning)."""
    text_overlap: TextOverlapRule = Field(default_factory=TextOverlapRule)
    """Overlapping texts (default: error)."""
    covered_text: CoveredTextRule = Field(default_factory=CoveredTextRule)
    """Shapes or images drawn over text (default: warning)."""
    label_spacing: LabelSpacingRule = Field(default_factory=LabelSpacingRule)
    """A label on its own coloured plate touching other text (default: warning)."""
    min_font: MinFontRule = Field(default_factory=MinFontRule)
    """Text too small (default: warning, error below error_size)."""
    contrast: ContrastRule = Field(default_factory=ContrastRule)
    """Low text contrast (default: warning)."""
    max_words: MaxWordsRule = Field(default_factory=MaxWordsRule)
    """Too many words on screen (default: warning)."""
    overlay_overlap: OverlayOverlapRule = Field(default_factory=OverlayOverlapRule)
    """Overlays covering scene text or icons (default: warning)."""
    host_overlap: HostOverlapRule = Field(default_factory=HostOverlapRule)
    """The cartoon host overlapping the scene's content, captions or other overlays (default: warning)."""
    walk_overlap: WalkOverlapRule = Field(default_factory=WalkOverlapRule)
    """A character ending its walk on another character (default: warning)."""
    off_stage: OffStageRule = Field(default_factory=OffStageRule)
    """A character partly outside the view, not entering or exiting (default: warning)."""
    character_overlap: CharacterOverlapRule = Field(default_factory=CharacterOverlapRule)
    """Two characters standing on each other (default: warning)."""
    prop_overlap: PropOverlapRule = Field(default_factory=PropOverlapRule)
    """Two props on the floor at about the same depth drawn over each other (default: warning)."""
    bubble_overlap: BubbleOverlapRule = Field(default_factory=BubbleOverlapRule)
    """A speech bubble covering a face or another bubble (default: warning)."""
    facing_away: FacingAwayRule = Field(default_factory=FacingAwayRule)
    """A speaking character facing away from its listener (default: warning)."""
    hidden_speaker: HiddenSpeakerRule = Field(default_factory=HiddenSpeakerRule)
    """A speaking character whose face is hidden by something in front of it (default: warning)."""
    small_speaker: SmallSpeakerRule = Field(default_factory=SmallSpeakerRule)
    """A speaking character too small on screen to read its face and lip sync (default: warning)."""
    offscreen_action: OffscreenActionRule = Field(default_factory=OffscreenActionRule)
    """On an iso place, an action the camera mostly does not show while it happens (default: warning)."""
    iso_ground: IsoGroundRule = Field(default_factory=IsoGroundRule)
    """An iso place whose fixed wide view shows background around a map too small for the frame, with the map size that fills it (default: warning; for an outdoor place in the whole-place wide view: info)."""
    mouth_without_voice: MouthWithoutVoiceRule = Field(default_factory=MouthWithoutVoiceRule)
    """A mouth moving with lip sync while no narration is heard (default: warning)."""
    look_alike: LookAlikeRule = Field(default_factory=LookAlikeRule)
    """Two characters of the video that look too alike (default: warning)."""
    narration_speed: NarrationSpeedRule = Field(default_factory=NarrationSpeedRule)
    """Narration too fast or too slow (default: warning; info for beats without audio)."""
    dead_air: DeadAirRule = Field(default_factory=DeadAirRule)
    """No visual change for too long (default: warning)."""
    animation_overrun: AnimationOverrunRule = Field(default_factory=AnimationOverrunRule)
    """Animations running past the narration (default: warning)."""
    rushed_animation: RushedAnimationRule = Field(default_factory=RushedAnimationRule)
    """Animations shortened to fit a too short beat (default: warning)."""
    cutaway_hides: CutawayHidesRule = Field(default_factory=CutawayHidesRule)
    """A step of the scene that plays unseen behind a cutaway (default: warning)."""
    talked_over: TalkedOverRule = Field(default_factory=TalkedOverRule)
    """Whole words of a line spoken under the next beat's overlap (default: warning)."""
    readback: ReadbackRule = Field(default_factory=ReadbackRule)
    """Audio heard differently from its text, from the transcripts `vidgen readback` stored (default: warning; nothing without them)."""
    unclear_speech: UnclearSpeechRule = Field(default_factory=UnclearSpeechRule)
    """Words heard with low confidence or after an unusual pause; runs only with `vidgen lint --readback` (default: warning; info for doubtful words)."""
    concept_colors: ConceptColorsRule = Field(default_factory=ConceptColorsRule)
    """The terms: colours: more than max_colors, below min_contrast on the background, or a scene setting colouring a term otherwise (default: warning)."""
    said_before_shown: SaidBeforeShownRule = Field(default_factory=SaidBeforeShownRule)
    """The narration naming an on-screen label more than min_lead seconds before it shows (default: warning)."""
    unsaid_reveal: UnsaidRevealRule = Field(default_factory=UnsaidRevealRule)
    """A beat bringing new labels the narration never names (default: off; info when turned on)."""
    iso_labels: IsoLabelsRule = Field(default_factory=IsoLabelsRule)
    """An iso_diagram label over a block it does not name, over another label or a connector, or far from what it names (default: warning)."""
    music_check: MusicCheckRule = Field(default_factory=MusicCheckRule)
    """A project piece the video plays that `vidgen music check` finds hard on the voice: its fixes (default: warning; its notes: info)."""
    science_scale: ScienceScaleRule = Field(default_factory=ScienceScaleRule)
    """A cell scene with a scale bar drawing something far outside its real size range, or too many of a one-per-cell structure (default: warning)."""
    science_location: ScienceLocationRule = Field(default_factory=ScienceLocationRule)
    """Narration placing a process or a thing where it never is, or where the cell scene does not show it (default: warning)."""
    science_direction: ScienceDirectionRule = Field(default_factory=ScienceDirectionRule)
    """Narration giving a wrong direction (5′/3′, N→C, motors, pumps) (default: warning)."""
    science_energy: ScienceEnergyRule = Field(default_factory=ScienceEnergyRule)
    """Narration calling passive transport active, or active transport shown without an energy source (default: warning)."""
    science_naming: ScienceNamingRule = Field(default_factory=ScienceNamingRule)
    """A scene's gene and protein names mixed up, in the wrong case for the species, or a gene without italics (default: warning)."""
    science_pathway: SciencePathwayRule = Field(default_factory=SciencePathwayRule)
    """Narration contradicting a pathway arc's effect (default: warning)."""
    science_counts: ScienceCountsRule = Field(default_factory=ScienceCountsRule)
    """A number in the narration contradicting the textbook (default: warning)."""
    genetics_ratio: GeneticsRatioRule = Field(default_factory=GeneticsRatioRule)
    """A ratio or share in a cross scene's narration that does not follow from its cross (default: warning)."""
    genetics_pedigree: GeneticsPedigreeRule = Field(default_factory=GeneticsPedigreeRule)
    """A pedigree against its stated mode (error), a mode or probability stated against the chart or the textbook (default: warning)."""
    genetics_linkage: GeneticsLinkageRule = Field(default_factory=GeneticsLinkageRule)
    """RF over 50 %, distances or RF against the scene's map, linked loci called unlinked (default: warning)."""
    genetics_hwe: GeneticsHweRule = Field(default_factory=GeneticsHweRule)
    """Hardy–Weinberg arithmetic errors in the narration (default: warning)."""
    genetics_crispr: GeneticsCrisprRule = Field(default_factory=GeneticsCrisprRule)
    """A wrong PAM, cut site, end type or spacer length for the Cas (default: warning)."""
    genetics_karyotype: GeneticsKaryotypeRule = Field(default_factory=GeneticsKaryotypeRule)
    """Karyotype notation errors, the wrong sex or condition for a karyotype (default: warning)."""
    genetics_hgvs: GeneticsHgvsRule = Field(default_factory=GeneticsHgvsRule)
    """HGVS not valid or not the scene's variant, legacy numbering unsaid (default: warning; legacy shorthand: info)."""
    calc_numbers: CalcNumbersRule = Field(default_factory=CalcNumbersRule)
    """A number said or shown for a calculation's value that differs from what it computes (default: warning)."""
    calc_units: CalcUnitsRule = Field(default_factory=CalcUnitsRule)
    """A value said in a unit of the wrong kind for its quantity, or off by a power of 1000 (default: warning)."""
    calc_sigfigs: CalcSigfigsRule = Field(default_factory=CalcSigfigsRule)
    """More significant figures than a calculation's inputs give, in its sig or in a number said for it (default: info)."""
    plot_units: PlotUnitsRule = Field(default_factory=PlotUnitsRule)
    """A plot axis of a physical quantity without its unit (default: warning)."""
    plot_log: PlotLogRule = Field(default_factory=PlotLogRule)
    """Error bars, fits, bands or reference lines at or below zero on a log axis (default: warning)."""
    plot_errors: PlotErrorsRule = Field(default_factory=PlotErrorsRule)
    """Error bars without a stated meaning, or said to mean something else (default: warning)."""
    plot_series: PlotSeriesRule = Field(default_factory=PlotSeriesRule)
    """Series that cannot be told apart: no legend and no labels, or placeholder names (default: warning)."""
    plot_truncated: PlotTruncatedRule = Field(default_factory=PlotTruncatedRule)
    """Bars not starting at zero (default: info)."""
    plot_conserved: PlotConservedRule = Field(default_factory=PlotConservedRule)
    """A model's conserved quantity drifting beyond tolerance (default: warning)."""
    plot_fit_claims: PlotFitClaimsRule = Field(default_factory=PlotFitClaimsRule)
    """A fitted value said differently from what the fit gives (default: warning)."""
    orbit_period: OrbitPeriodRule = Field(default_factory=OrbitPeriodRule)
    """A period said for an orbit scene's body that Kepler's third law does not give (default: warning)."""
    orbit_speed: OrbitSpeedRule = Field(default_factory=OrbitSpeedRule)
    """A speed against vis-viva, escape or circular speeds of the scene (default: warning)."""
    orbit_dv: OrbitDvRule = Field(default_factory=OrbitDvRule)
    """A Δv of a burn or transfer, or a gravity assist's gain or turn, that the scene does not compute (default: warning)."""
    orbit_transfer: OrbitTransferRule = Field(default_factory=OrbitTransferRule)
    """A transfer time, phase angle, synodic period or launch-window wait against the scene (default: warning)."""
    orbit_distance: OrbitDistanceRule = Field(default_factory=OrbitDistanceRule)
    """A distance, altitude, radius, Lagrange point or size ratio against the scene (default: warning)."""
    orbit_date: OrbitDateRule = Field(default_factory=OrbitDateRule)
    """An opposition or conjunction date that JPL's approximate elements do not give (default: warning)."""
    orbit_scale: OrbitScaleRule = Field(default_factory=OrbitScaleRule)
    """A picture called "to scale" that is not (default: warning)."""
    orbit_conserved: OrbitConservedRule = Field(default_factory=OrbitConservedRule)
    """An n-body run's conserved quantity drifting beyond tolerance (default: warning)."""
    orbit_crash: OrbitCrashRule = Field(default_factory=OrbitCrashRule)
    """A periapsis in an atmosphere, or n-body bodies passing through each other (default: warning)."""
    particle_mass: ParticleMassRule = Field(default_factory=ParticleMassRule)
    """A particle's mass said differently from PDG 2024 (default: warning)."""
    particle_charge: ParticleChargeRule = Field(default_factory=ParticleChargeRule)
    """A particle's charge said wrong (default: error)."""
    particle_spin: ParticleSpinRule = Field(default_factory=ParticleSpinRule)
    """A particle's spin said wrong (default: error)."""
    particle_lifetime: ParticleLifetimeRule = Field(default_factory=ParticleLifetimeRule)
    """A mean life, half-life or width said differently from PDG 2024 (default: warning)."""
    branching_ratio: BranchingRatioRule = Field(default_factory=BranchingRatioRule)
    """A branching ratio said wrong (default: warning)."""
    conservation_claim: ConservationClaimRule = Field(default_factory=ConservationClaimRule)
    """An allowed / forbidden / conserves claim the conservation checker contradicts (default: warning)."""
    feynman_boson: FeynmanBosonRule = Field(default_factory=FeynmanBosonRule)
    """The wrong boson for an interaction (default: warning)."""
    kinematics_number: KinematicsNumberRule = Field(default_factory=KinematicsNumberRule)
    """A kinematics value, decay length or threshold said differently from what is computed (default: warning)."""
    detector_signature: DetectorSignatureRule = Field(default_factory=DetectorSignatureRule)
    """A detector signature said wrong (default: warning)."""
    significance_claim: SignificanceClaimRule = Field(default_factory=SignificanceClaimRule)
    """A p-value misread, or a σ the spectrum does not compute (default: warning)."""
    simulated_label: SimulatedLabelRule = Field(default_factory=SimulatedLabelRule)
    """Simulated data called real, or not labelled simulated on screen (default: warning)."""
    particle_units: ParticleUnitsRule = Field(default_factory=ParticleUnitsRule)
    """Masses written both in GeV and GeV/c² on screen (default: info)."""
    shorts_safe_area: ShortsSafeAreaRule = Field(default_factory=ShortsSafeAreaRule)
    """In a Short (shorts:), text or a face where the app covers the frame, or an overlay over a face (default: warning)."""
    overlay_face: OverlayFaceRule = Field(default_factory=OverlayFaceRule)
    """A hud's text or plate over a character's face, outside Shorts (default: warning)."""
    shorts_length: ShortsLengthRule = Field(default_factory=ShortsLengthRule)
    """A Short (shorts:) longer than its max_seconds (default: error)."""
    generated_footage: GeneratedFootageRule = Field(default_factory=GeneratedFootageRule)
    """A scene showing AI-generated takes: a reminder to disclose it when publishing (default: info)."""
    three_d_off_frame: ThreeDOffFrameRule = Field(default_factory=ThreeDOffFrameRule)
    """In a 3d scene, an object the beat is about mostly off the frame (default: warning)."""
    three_d_hidden: ThreeDHiddenRule = Field(default_factory=ThreeDHiddenRule)
    """In a 3d scene, an object the beat is about mostly hidden behind nearer objects (default: warning)."""
    web_clipped: WebClippedRule = Field(default_factory=WebClippedRule)
    """In a web scene, page text cut by its container (overflow: hidden) or by the page's box (default: error)."""
    space_scene: SpaceSceneRule = Field(default_factory=SpaceSceneRule)
    """A space scene's globe turning too fast under its speed-up, an enlarged body covering another, worlds inside each other (default: warning)."""
    quiz_answer: QuizAnswerRule = Field(default_factory=QuizAnswerRule)
    """A quiz whose answer line gives another option than its answer: (default: warning)."""


class LintConfig(_Strict):
    """The optional ``lint:`` section: thresholds and severities of ``vidgen lint``."""

    fail_on: Literal["error", "warning", "info", "never"] = "error"
    """Lowest severity that makes `vidgen lint` fail (exit code 1); never: always exit 0."""
    min_opacity: float = Field(default=0.1, ge=0, le=1)
    """Objects fainter than this are ignored by every rule (the end of a fade)."""
    rules: LintRules = Field(default_factory=LintRules)
    """Per-rule settings (severity and thresholds)."""


class LintIgnore(_Strict):
    """A ``lint_ignore`` entry: skip a rule's findings in this scene, optionally only some."""

    rule: RuleName | Literal["all"]
    """Rule name, or all."""
    object: str | None = None
    """Only findings about objects whose name, path or text matches this pattern (* and ? wildcards)."""
    beat: Identifier | None = None
    """Only findings at this beat's end."""


#: Keys every action has; any other key of an action is an option of that action type.
ACTION_KEYS = ("action", "target", "at", "until", "run_time")
#: A target name or pattern: ``item3``, ``bar:Preview 480p``, ``bar*`` (``*``/``?`` wildcards).
TargetPattern = Annotated[str, Field(min_length=1)]


def _unshorten(data: dict[str, Any], name: str) -> dict[str, Any]:
    return {"action": name, "target": data[name], **{k: v for k, v in data.items() if k != name}}


class ActionConfig(BaseModel):
    """A per-beat action: ``{action: NAME, target: TARGET, at, until, run_time,
    ...options}`` or the shorthand ``{NAME: TARGET, ...options}`` (the action name first).

    Which actions exist, their options and the scene's targets depend on the registered action
    and scene types, so they are checked by ``vidgen validate`` (``vidgen.actions``), not here.
    """

    model_config = ConfigDict(extra="allow", use_attribute_docstrings=True)

    action: Identifier
    """Action type: reveal, dim, highlight, or a project action (`vidgen list-scenes`)."""
    target: TargetPattern | list[TargetPattern] | None = Field(default=None, min_length=1)
    """Target name(s) of the scene (item3, bar:<label>, ...); * and ? match several."""
    at: Annotated[float, Field(ge=0, lt=1)] | Annotated[str, Field(pattern=ACTION_ANCHOR_PATTERN)] = 0.0
    """When in the beat: a fraction of its narration (0 = start), or a spoken word of the beat ("@gradient", "@gradient#2" its second time, "@gradient+0.3s" moved by seconds); the action waits for the scene's own animation running then."""
    until: Identifier | None = None
    """A later beat of the scene at whose start the action is undone (dim, highlight)."""
    run_time: PositiveFloat | None = None
    """Seconds the action's animation takes (default: the action's own); shortened to fit the beat."""

    _shorthand: dict[str, Any] | None = PrivateAttr(default=None)
    _auto: bool = PrivateAttr(default=False)
    _anchor: str | None = PrivateAttr(default=None)
    _after_line: float | None = PrivateAttr(default=None)

    @field_validator("at", mode="before")
    @classmethod
    def _word_or_fraction(cls, value: Any) -> Any:
        """A word anchor's syntax is checked here (its word against the beat's text by
        :class:`BeatConfig`); a number must be a fraction 0 <= at < 1."""
        if isinstance(value, str) and is_word_anchor(value):
            parse_word_anchor(value)
            return value.strip()
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not 0 <= value < 1:
            raise ValueError(f"at {value:g}: a fraction of the beat's narration, 0 <= at < 1 (0.5 is its middle), or a word it says: \"@word\"")
        return value

    @model_validator(mode="after")
    def _keep_anchor(self) -> ActionConfig:
        if isinstance(self.at, str):
            self._anchor = self.at
        return self

    @property
    def anchor(self) -> str | None:
        """The word anchor ``at`` was written as (``"@gradient#2"``), else ``None``; ``at``
        itself is its fraction of the beat once resolved."""
        return self._anchor

    @property
    def fraction(self) -> float:
        """``at`` as a fraction of the beat's narration (a word anchor not resolved yet: 0; 1 or
        more: in the pause after the line)."""
        return self.at if isinstance(self.at, float | int) else 0.0

    def set_fraction(self, fraction: float) -> None:
        """Set ``at`` to the fraction a word anchor resolves to (the anchor is kept)."""
        self.at = fraction

    @property
    def after_line(self) -> float | None:
        """Seconds after the end of the line at which it plays, when a translated beat keeps the
        source's moment in the pause (:meth:`pin_after_line`)."""
        return self._after_line

    def pin_after_line(self, seconds: float) -> None:
        """Play it ``seconds`` after the end of the line, however long the line is."""
        self._after_line = seconds

    @property
    def follows_line(self) -> bool:
        """Whether its fraction depends on the line's length and words (:func:`~vidgen.word_anchors.time_beat_anchors` sets it)."""
        return self._anchor is not None or self._after_line is not None

    @property
    def written_at(self) -> float | str:
        """``at`` as a config can say it: the word anchor when there is one, else a fraction below 1."""
        return self._anchor if self._anchor is not None else self.at if self.fraction < 1 else MAX_FRACTION

    @field_serializer("at")
    def _serialized_at(self, value: float | str) -> float | str:
        return self.written_at

    @classmethod
    def automatic(cls, data: dict[str, Any], together_with: ActionConfig | None = None) -> ActionConfig:
        """An action that automatic directing adds (``auto_direct``), not the
        config: :attr:`auto` is true. ``together_with``: the action whose ``at`` it takes."""
        made = cls.model_validate(data if together_with is None else {**data, "at": together_with.written_at})
        if together_with is not None:
            made.set_fraction(together_with.fraction)
        made._auto = True
        return made

    @property
    def auto(self) -> bool:
        """Whether automatic directing added this action (it is not in the config)."""
        return self._auto

    @model_validator(mode="wrap")
    @classmethod
    def _from_shorthand(cls, data: Any, handler: ModelWrapValidatorHandler[ActionConfig]) -> ActionConfig:
        """``{NAME: TARGET, ...options}`` → ``{action: NAME, target: TARGET, ...options}``.

        ``NAME`` is the first key other than the common keys; :meth:`resolved` corrects the
        choice once the registered actions are known (for configs whose keys a tool sorted).
        """
        if not isinstance(data, dict) or "action" in data:
            return handler(data)
        names = [k for k in data if not (isinstance(k, str) and k in ACTION_KEYS)]
        if not names or not isinstance(names[0], str):
            keys = ", ".join(map(str, data)) or "none"
            raise ValueError(
                "an action is {action: NAME, target: TARGET, ...options} or the shorthand "
                f"{{NAME: TARGET, ...options}} (got keys: {keys}; no action name)"
            )
        if "target" in data:
            raise ValueError(f"the shorthand {{{names[0]}: TARGET}} already gives the target; remove 'target'")
        model = handler(_unshorten(data, names[0]))
        model._shorthand = dict(data)
        return model

    @field_validator("target", mode="before")
    @classmethod
    def _number_text(cls, value: Any) -> Any:
        """A number as the target (``- wind: 0.6``) is kept as its text; the action reads it."""
        return str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else value

    def resolved(self, known: Collection[str]) -> ActionConfig:
        """This action, or — for a shorthand whose first key is not a known action but exactly
        one other key is (keys sorted by a tool) — the action that key names."""
        if self._shorthand is None or self.action in known:
            return self
        names = [k for k in self._shorthand if k in known and k not in ACTION_KEYS]
        if len(names) != 1:
            return self
        made = ActionConfig.model_validate(_unshorten(self._shorthand, names[0]))
        made.at = self.at
        return made

    @property
    def options(self) -> dict[str, Any]:
        """The action-specific options (every key other than :data:`ACTION_KEYS`)."""
        return dict(self.model_extra or {})

    @property
    def own_text(self) -> str | None:
        """The words the action itself puts on screen: its ``label``, a ``mark_as``'s ``stamp``."""
        text = (self.model_extra or {}).get("stamp" if self.action == "mark_as" else "label")
        return text if isinstance(text, str) else None

    def targets(self) -> list[str]:
        """``target`` as a list (empty when there is none)."""
        if self.target is None:
            return []
        return [self.target] if isinstance(self.target, str) else list(self.target)

    def describe(self) -> str:
        """``highlight item3`` (for messages); ``look_at kit (auto)`` for an automatic action."""
        return " ".join([self.action, *self.targets(), *(["(auto)"] if self._auto else [])])

    def shorthand(self) -> dict[str, Any]:
        """The action as written in ``video.yaml``: ``{NAME: TARGET, ...options}`` (``at``,
        ``until`` and ``run_time`` only when set)."""
        data: dict[str, Any] = {self.action: self.target} if self.target is not None else {"action": self.action}
        data.update(self.options)
        if self._anchor is not None or self.at:
            data["at"] = self.written_at
        for key in ("until", "run_time"):
            if getattr(self, key) is not None:
                data[key] = getattr(self, key)
        return data


#: Keys every overlay entry has; any other key of an entry is an option of its overlay type.
OVERLAY_KEYS = ("type", "id", "scenes", "exclude", "from", "to", "reserve")
#: Keys a scene's override of a video-level overlay may set besides the type's options.
OVERLAY_OVERRIDE_KEYS = ("reserve",)
#: Where an overlay starts or ends: seconds in the video, or a scene id (its start / its end).
OverlayTime = Annotated[float, Field(ge=0)] | Identifier


class OverlayConfig(BaseModel):
    """An entry of the video-level ``overlays:`` list: ``{type, id, scenes,
    exclude, from, to, reserve, ...options}``.

    Which overlay types exist and their options depend on the registered overlay types, so they
    are checked by ``vidgen validate`` (``vidgen.overlays``), not here.
    """

    model_config = ConfigDict(extra="allow", use_attribute_docstrings=True, populate_by_name=True)

    type: Identifier
    """Overlay type: lower_third, watermark, captions, lyrics, picture_in_picture, side_picture, side_notes, cutaways..., or a project overlay (`vidgen list-scenes`)."""
    id: Identifier | None = None
    """Name for scene overrides (`overlays: {ID: false}` on a scene); default the type, or <type><n> when several entries share a type."""
    scenes: Literal["all"] | list[Identifier] = "all"
    """Scenes it is drawn on: all, or a list of scene ids."""
    exclude: list[Identifier] = Field(default_factory=list)
    """Scenes it is not drawn on."""
    from_: OverlayTime | None = Field(default=None, alias="from")
    """Where it starts: seconds in the video, or a scene id (that scene's start); default the video's start."""
    to: OverlayTime | None = None
    """Where it ends: seconds in the video, or a scene id (that scene's end); default the video's end."""
    reserve: bool | None = None
    """Keep scene layouts clear of it: the safe area of every scene it is drawn on shrinks to avoid its box (default: the type's choice, false for most; captions and lyrics at the top or bottom, picture_in_picture, side_picture and side_notes: true; no effect on cutaways, which cover the frame)."""

    @property
    def options(self) -> dict[str, Any]:
        """The type-specific options (every key other than :data:`OVERLAY_KEYS`)."""
        return dict(self.model_extra or {})


#: A scene's ``overlays:`` setting: on/off, or per overlay id ``false`` / ``true`` / a mapping
#: of option overrides (or, with ``type``, an overlay of this scene only).
SceneOverlays = bool | dict[Identifier, bool | dict[str, Any]]


#: A sound effect's name: a built-in sound or a file assets/sfx/<name>.wav.
SOUND_NAME_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9_-]*$"
SoundName = Annotated[str, Field(pattern=SOUND_NAME_PATTERN)]


class SfxParams(_Strict):
    """Parameters of a built-in sound effect (`vidgen list-sfx` describes the sounds)."""

    duration: PositiveFloat | None = None
    """Seconds; default the sound's own (each sound has a range, see vidgen list-sfx)."""
    pitch: float | None = Field(default=None, ge=-24, le=24)
    """Semitones up (positive) or down (negative); default 0."""
    intensity: float | None = Field(default=None, ge=0, le=1)
    """0 to 1: brighter and up to 3 dB louder towards 1, softer towards 0; default 0.5."""


class SfxCue(_Strict):
    """A sound effect at a time of the scene (an entry of a scene's ``sfx:`` list; a plain
    string is the sound at the scene's start)."""

    sound: SoundName
    """A built-in sound (whoosh, pop, click, ...; vidgen list-sfx) or the project's assets/sfx/<sound>.wav."""
    at: float = Field(default=0.0, ge=0)
    """Seconds from the scene's start."""
    gain: float = Field(default=0.0, ge=-60, le=12)
    """Level change in dB (0: the sound's own level, about 7 dB under narration)."""
    pan: PanSetting | PanMove = 0.0
    """-1 left, 0 centre, 1 right, or far_left, left, centre, right, far_right; a repeated cue also {from, to}: its plays step across (footsteps crossing)."""
    align: Literal["start", "end"] = "start"
    """start: the sound starts at `at`; end: it ends there (a riser landing on a reveal)."""
    params: SfxParams = Field(default_factory=SfxParams)
    """duration, pitch, intensity of a built-in sound."""
    repeat: int = Field(default=1, ge=1, le=100)
    """How many times the sound plays (footsteps, knocks, rings), every `every` seconds; steps alternate feet."""
    every: float = Field(default=0.5, gt=0, le=30)
    """Seconds from one repeat to the next."""
    room: bool | RoomName | None = None
    """The room it sounds in: true its scene's room (like the voices), a room name, or false / none dry; default audio.sfx_room."""

    @property
    def pan_value(self) -> float:
        """``pan`` as a number from -1 to 1 (a move: where it starts)."""
        return self.pans[0]

    @property
    def pans(self) -> list[float]:
        """The pan of each play (:func:`vidgen.staging.repeat_pans`)."""
        from vidgen.staging import repeat_pans

        return repeat_pans(self.pan, self.repeat)

    @field_validator("at", mode="before")
    @classmethod
    def _no_word(cls, value: Any) -> Any:
        if is_word_anchor(value):
            raise ValueError(f"{value!r}: a scene's sfx list is timed in seconds; for a sound on a spoken word use the beat's sfx action: actions: [{{sfx: NAME, at: \"@word\"}}]")
        return value


def _cue(value: str | SfxCue) -> SfxCue:
    return SfxCue(sound=value) if isinstance(value, str) else value


#: An entry of a scene's ``sfx:`` list: a cue, or a sound name (that sound at the scene's start).
SfxEntry = Annotated[Union[SoundName, SfxCue], AfterValidator(_cue)]


#: The kinds of a beat's music sting (``sting:``).
StingKind = Literal["reveal", "comic", "sad"]


class StingCue(_Strict):
    """A short music sting on a beat (``sting:``): a reveal, a comic drum hit or a sad trombone,
    ducked under the narration like the music."""

    kind: StingKind
    """reveal (a "ta-da" chord), comic (ba-dum-tss) or sad (wah wah wah waaah)."""
    at: Annotated[float, Field(ge=0, lt=1)] | Literal["start", "end"] | Annotated[str, Field(pattern=r"^\s*@")] | None = None
    """start: as the beat starts; end: when its narration ends, in the pause after the line; a word the line says ("@door", "@door+0.2s"): on it; or a fraction of the line; default start for reveal, end for comic and sad."""
    gain: float = Field(default=0.0, ge=-60, le=12)
    """Level change in dB (0: about 7 dB under the narration before ducking)."""

    @field_validator("at", mode="before")
    @classmethod
    def _anchor(cls, value: Any) -> Any:
        if isinstance(value, str) and is_word_anchor(value):
            parse_word_anchor(value)
            return value.strip()
        return value

    @property
    def placed_at(self) -> float | str:
        """``at``, or the kind's default (reveal: start; comic, sad: end); a word anchor (``@door``) as written."""
        return self.at if self.at is not None else ("start" if self.kind == "reveal" else "end")


def _sting(value: str | StingCue) -> StingCue:
    return StingCue(kind=value) if isinstance(value, str) else value


#: A beat's ``sting:``: a kind, or ``{kind, at, gain}``.
StingSetting = Annotated[Union[StingKind, StingCue], AfterValidator(_sting)]


#: The framings of a beat's ``shot:`` (:data:`vidgen.cartoon.shots.SHOT_KINDS`).
ShotKind = Literal["wide", "two_shot", "medium", "over_shoulder", "closeup"]
#: How many characters each framing names: (fewest, most); fewer than the most are filled in
#: when the shot is framed (:func:`vidgen.cartoon.shots.shot_figures`).
SHOT_NAMES: dict[str, tuple[int, int]] = {"wide": (0, 0), "two_shot": (0, 2), "medium": (1, 3), "over_shoulder": (1, 2), "closeup": (1, 3)}


def _name_or_names_schema(schema: dict[str, Any]) -> None:
    """JSON Schema of a list of names that may also be written as one name (``of: kit``), which a
    model's ``before`` validator turns into a list."""
    names = {key: schema.pop(key) for key in ("type", "items") if key in schema}
    schema["anyOf"] = [names["items"], names]


class ShotConfig(_Strict):
    """A beat's camera framing on a stage (``shot:``): ``closeup kit`` or ``{kind, of, move,
    run_time}``. It cuts to the framing as the beat starts (eases with ``move: true``) and holds
    for the beat; the next beat without a shot goes back to the view before the shots."""

    kind: ShotKind
    """wide (everyone, no zoom), two_shot (two characters, whole), medium (one from the hips up), over_shoulder (one seen past another, who stands cut by the frame's edge) or closeup (head and shoulders)."""
    of: list[Identifier] = Field(default_factory=list, json_schema_extra=_name_or_names_schema)
    """The characters it frames: none for wide; two_shot two (default: the speaker and the one nearest it); medium and closeup one, or two or three framed together (all their faces, with room above the highest head); over_shoulder the one seen, then the near one (default: the one it looks at, else the nearest)."""
    move: bool = False
    """true: the camera eases to the framing (and back after the beat) instead of cutting."""
    run_time: PositiveFloat | None = None
    """Seconds of the move with move: true (default 1.0)."""
    clear: bool = False
    """true: the other characters are hidden for this shot (none standing behind or beside the framed ones clutters it); they are back with the next beat's view."""

    @model_validator(mode="before")
    @classmethod
    def _from_words(cls, data: Any) -> Any:
        """``"over_shoulder kit pip"`` -> ``{kind: over_shoulder, of: [kit, pip]}``; ``of`` may be one name."""
        if isinstance(data, str):
            kind, *names = data.split()
            return {"kind": kind, "of": names}
        if isinstance(data, dict) and isinstance(data.get("of"), str):
            return {**data, "of": [data["of"]]}
        return data

    @model_validator(mode="after")
    def _check_names(self) -> ShotConfig:
        fewest, most = SHOT_NAMES[self.kind]
        if not fewest <= len(self.of) <= most:
            wanted = "no character" if most == 0 else f"{fewest} to {most} characters" if fewest != most else f"{most} character"
            raise ValueError(f"a {self.kind} shot names {wanted}, got {len(self.of)} ({' '.join(self.of) or 'none'})")
        if len(set(self.of)) != len(self.of):
            raise ValueError(f"a {self.kind} shot names a character twice ({' '.join(self.of)})")
        if self.run_time is not None and not self.move:
            raise ValueError("run_time is for a shot with move: true (a cut takes no time)")
        return self

    def action(self) -> ActionConfig:
        """The ``shot`` action this key stands for (at the beat's start)."""
        data: dict[str, Any] = {"action": "shot", "kind": self.kind}
        if self.of:
            data["target"] = list(self.of)
        if self.move:
            data["move"] = True
        if self.run_time is not None:
            data["run_time"] = self.run_time
        if self.clear:
            data["clear"] = True
        return ActionConfig.model_validate(data)


def _shot_words_schema(schema: dict[str, Any]) -> None:
    """JSON Schema of a beat's ``shot:``: also the words form (``"two_shot kit pip"``), which
    :meth:`ShotConfig._from_words` reads but the generated schema does not list."""
    words = {"type": "string", "pattern": r"^\s*(wide|two_shot|medium|over_shoulder|closeup)(\s+\S+)*\s*$"}
    schema.setdefault("anyOf", []).insert(0, words)


#: The kinds of automatic directing (``auto_direct:``), in planning order.
DIRECTING_KINDS: tuple[str, ...] = ("looks", "reactions", "gestures", "closeups", "effects")


class AutoDirect(_Strict):
    """Which kinds of automatic directing a stage scene gets (``auto_direct: {...}``); a kind not
    given is on. Actions written in a beat always win over automatic ones."""

    looks: bool = True
    """Listeners turn and look at whoever speaks; the speaker looks at the one it talks to."""
    reactions: bool = True
    """Listeners react in the pause after a line with an expression chosen from its punctuation and words (! surprised or happy, ? thinking, a negation worried)."""
    gestures: bool = True
    """The speaker gestures on a line's stressed word (*word*, an all-capitals word, else a long one): at most one per line, from the gestures its parts allow."""
    closeups: bool = True
    """A short punchy line right after a long one gets a close-up (a zoom on the speaker, or a closeup shot when the line is too short for the zoom's moves): never two beats in a row, never during a walk, a camera move or a written shot."""
    effects: bool = True
    """A strong change of expression gets an effect symbol over the head (surprised: exclaim, thinking: question, angry: anger): at most one per line, none in a beat with a written effect."""


#: ``auto_direct:`` on the video, a stage scene or a beat: ``true`` (every kind), ``false``
#: (none) or ``{looks, reactions, gestures, closeups, effects}``; the nearest one wins.
AutoDirectSetting = Union[bool, AutoDirect]


#: ``reframe:`` on the video or a stage scene: ``speaker`` (the camera keeps
#: whoever speaks in view on a stage wider than the frame) or ``none``; not given: ``speaker``
#: when the stage's characters do not fit in one view.
ReframeSetting = Literal["speaker", "none"]
#: ``character_size:`` on the video or a stage scene: the base size of the
#: characters and of the world they stand in (``small``: a wide landscape, for cinema; ``medium``:
#: TV / YouTube, the default; ``large``: big characters, for phones and Shorts).
CharacterSize = Literal["small", "medium", "large"]


def directing_kinds(*settings: AutoDirectSetting | None) -> frozenset[str]:
    """The kinds of automatic directing on, from settings nearest first (a beat's, its scene's,
    the video's): the first one given wins; none given: off."""
    for setting in settings:
        if setting is None:
            continue
        if isinstance(setting, bool):
            return frozenset(DIRECTING_KINDS) if setting else frozenset()
        return frozenset(kind for kind in DIRECTING_KINDS if getattr(setting, kind))
    return frozenset()


class SfxConfig(_Strict):
    """Video-wide sound effect settings."""

    auto: bool = False
    """Add soft sounds to built-in animations: reveal (pop), highlight, mark_as and connect (tick), callout (click), zoom (whoosh), transform (swoosh) actions and chapter cards (whoosh)."""
    gain: float = Field(default=0.0, ge=-60, le=12)
    """Level change in dB of every sound effect of the video."""


#: Ducking presets (``duck: drama``): what each sets of :class:`DuckConfig`.
DUCK_PRESETS: dict[str, dict[str, float]] = {
    "light": {"depth": 8.0},
    "standard": {},
    "drama": {"depth": 18.0, "attack": 0.5, "release": 2.5, "hold": 1.2, "swell": 3.0},
    "deep": {"depth": 24.0, "attack": 0.6, "release": 2.0, "hold": 2.0},
}
#: The names of :data:`DUCK_PRESETS`.
DuckPreset = Literal["light", "standard", "drama", "deep"]


class DuckConfig(_Strict):
    """How music ducks under the narration, and swells into the pauses."""

    @model_validator(mode="before")
    @classmethod
    def _preset(cls, data: Any) -> Any:
        """``drama`` or ``{preset: drama, depth: 20}``: the preset's values, the keys given winning."""
        if isinstance(data, str):
            data = {"preset": data}
        if isinstance(data, dict) and "preset" in data:
            name = data["preset"]
            if name not in DUCK_PRESETS:
                close = difflib.get_close_matches(str(name), list(DUCK_PRESETS), n=1)
                hint = f"; did you mean '{close[0]}'?" if close else ""
                raise ValueError(f"unknown duck preset {name!r}{hint} (presets: {', '.join(DUCK_PRESETS)})")
            data = {**DUCK_PRESETS[name], **data}
        return data

    preset: DuckPreset | None = None
    """A preset the other keys start from: light (8 dB), standard (the defaults), drama (18 dB, slow 2.5 s release, a 3 dB swell into pauses) or deep (24 dB, for dense audiobooks); `duck: drama` alone is the preset."""
    depth: float = Field(default=12.0, ge=0, le=40)
    """dB the music drops while the narrator speaks (0: no ducking)."""
    attack: float = Field(default=0.4, ge=0, le=5)
    """Seconds the music takes to go down; it is down when the speech starts."""
    release: float = Field(default=1.0, ge=0, le=10)
    """Seconds the music takes to come back up after the speech ends."""
    hold: float = Field(default=1.5, ge=0, le=10)
    """Pauses in the speech shorter than this keep the music down (no pumping between beats and sentences)."""
    clips: bool = True
    """A video_clip scene's own sound counts as foreground too (the music ducks under it)."""
    swell: float = Field(default=0.0, ge=0, le=12)
    """dB the music rises above its level where it is not ducked (the pauses between lines of at least hold, the lead-in and the tail), following the release and the attack: a swell into a pause; 0: none."""


def _duck(value: bool | DuckConfig | str) -> DuckConfig:
    if isinstance(value, DuckConfig):
        return value
    if isinstance(value, str):
        return DuckConfig.model_validate(value)
    return DuckConfig() if value else DuckConfig(depth=0)


#: ``duck:``: a preset's name, ``{preset, depth, attack, release, hold, clips, swell}``, or true / false.
DuckSetting = Annotated[Union[DuckPreset, DuckConfig, bool], AfterValidator(_duck)]


class ComposeInstrument(_Strict):
    """One part of composed music in its long form: the instrument and its mix."""

    instrument: str | None = None
    """A friendly instrument name (piano, strings, flute, ...; vidgen list-music); default: the mood's."""
    volume: float | None = Field(default=None, ge=-60, le=12)
    """dB against the other parts (each part is first set to the same loudness); default: the mood's."""
    pan: float | None = Field(default=None, ge=-1, le=1)
    """-1 (left) to 1 (right); default: the mood's."""
    reverb: float | None = Field(default=None, ge=0, le=1)
    """Share sent to the reverb, 0-1; default: the mood's."""


def _compose_shorthand(value: Any) -> Any:
    return {"mood": value} if isinstance(value, str) else value


def _mood_name_schema(schema: dict[str, Any]) -> None:
    """JSON Schema of ``compose:``: also a mood's name alone (``compose: playful``), which
    :func:`_compose_shorthand` reads but the generated schema does not list."""
    schema.setdefault("anyOf", []).insert(0, {"type": "string", "minLength": 1})


class ComposeConfig(_Strict):
    """Music composed for the video from a mood (``compose:``), played with real
    instruments (needs the ``music`` extra; without it a built-in bed plays)."""

    mood: str
    """calm, focused, curious, upbeat (explainers), playful, sleepy, tense, triumphant (cartoons); vidgen list-music."""
    key: str | None = None
    """A note, or a note with the mood's mode (e.g. E, 'Eb major', 'F# minor'); default: the mood's."""
    tempo: float | None = Field(default=None, ge=40, le=200)
    """Quarter notes per minute; default: the mood's."""
    instruments: dict[str, str | ComposeInstrument | None] = Field(default_factory=dict)
    """Per part (melody, chords, pad, bass, drums): an instrument name, none (leave the part out), or {instrument, volume, pan, reverb}."""
    seed: int = Field(default=1, ge=0)
    """Another seed gives another piece in the same mood; the same seed always the same notes."""
    bars: int | None = Field(default=None, ge=4, le=128, multiple_of=4)
    """A piece of this many bars (a multiple of 4) that loops; default: none, the piece is composed for the video (as long as the cue, scene changes on bar lines, a cadence at the end)."""

    @model_validator(mode="after")
    def _check(self) -> ComposeConfig:
        from vidgen.composer import settings_problems

        problems = settings_problems(self.mood, self.key, self.tempo, self.instrument_settings(), self.bars)
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def instrument_settings(self) -> dict[str, Any]:
        """``instruments`` as plain data for :func:`vidgen.composer.compose`."""
        return {role: v.model_dump() if isinstance(v, ComposeInstrument) else v for role, v in self.instruments.items()}


class MusicCue(_Strict):
    """Background music (``music:``, or one entry of a list of cues): a built-in bed, a file or
    composed music, over the whole video or from one scene to another."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    source: str | None = Field(default=None, min_length=1)
    """A built-in bed (calm, pulse, bright, cartoon, lullaby, discovery, breakthrough, enigma, momentum, lab, ascent, horizon, beacon, neon, tidewater, skyline, time_of_flight; vidgen list-music), a project piece (a score file: my_theme for assets/music/my_theme.yaml) or an audio file under the project (e.g. assets/music/theme.mp3); give this or compose."""
    compose: Annotated[ComposeConfig | None, BeforeValidator(_compose_shorthand)] = Field(default=None, json_schema_extra=_mood_name_schema)
    """Music composed from a mood instead of a source: a mood name or {mood, key, tempo, instruments, seed, bars}."""
    volume: float = Field(default=0.0, ge=-60, le=12)
    """Level change in dB (0: -28 LUFS, about 7 dB under typical narration before ducking; with level: file, the file's own level)."""
    level: Literal["bed", "file"] = "bed"
    """What volume counts from: bed (the music is set to -28 LUFS) or file (an audio file only: a finished soundtrack at its own level; loop, fade_in and fade_out are then false, 0 and 0 unless given)."""
    start: float = Field(default=0.0, ge=0)
    """Seconds into the source where the music starts (a loop restarts there too)."""
    section: Identifier | None = None
    """A project piece or a score bed (tidewater, skyline, time_of_flight) only: start at this section of the piece (start then counts from it); with from, the section begins when that scene does."""
    loop: bool = True
    """Repeat the source while the cue lasts; false: it plays once and fades out at its end."""
    crossfade: float = Field(default=2.0, ge=0, le=30)
    """Seconds over which a file's end cross-fades into its start at each repeat (beds loop seamlessly)."""
    fade_in: float = Field(default=1.5, ge=0)
    """Seconds of fade-in at the cue's start."""
    fade_out: float = Field(default=3.0, ge=0)
    """Seconds of fade-out ending at the cue's end."""
    duck: DuckSetting = Field(default_factory=DuckConfig)
    """Ducking under the narration: a preset (light, standard, drama, deep) or {preset, depth, attack, release, hold, clips, swell}; false: none."""
    from_: Identifier | None = Field(default=None, alias="from")
    """First scene of the cue (from its start); default the video's first scene."""
    to: Identifier | None = None
    """Last scene of the cue (to its end); default the video's last scene."""

    @model_validator(mode="after")
    def _one_source(self) -> MusicCue:
        if (self.source is None) == (self.compose is None):
            raise ValueError("give either source (a bed or a file) or compose (a mood), not both" if self.source else "give source (a bed or a file) or compose (a mood)")
        return self

    @model_validator(mode="after")
    def _finished_soundtrack(self) -> MusicCue:
        """``level: file`` plays the file once, without fades, unless the cue gives those keys."""
        if self.level == "file":
            for key, value in (("loop", False), ("fade_in", 0.0), ("fade_out", 0.0)):
                if key not in self.model_fields_set:
                    setattr(self, key, value)
        return self

    def recorded_settings(self) -> dict[str, Any]:
        """The cue as digests record it: ``level`` only when it is not the default, so that a record made before the key existed still matches."""
        return self.model_dump(mode="json", exclude={"level"} if self.level == "bed" else None)

    @property
    def label(self) -> str:
        """The source as summaries name it: the bed or file, or ``compose: <mood>``."""
        return self.source if self.source is not None else f"compose: {self.compose.mood}"  # type: ignore[union-attr]


def _music_cue(value: str | MusicCue) -> MusicCue:
    return MusicCue(source=value) if isinstance(value, str) else value


def _no_music(value: Any) -> Any:
    return None if value is False else value


#: A music cue, or a source name (that source with the defaults).
MusicEntry = Annotated[Union[Annotated[str, Field(min_length=1)], MusicCue], AfterValidator(_music_cue)]
#: The video-level ``music:``: a source name, one cue, a list of cues, or ``false`` / null (none).
MusicSetting = Annotated[Union[MusicEntry, list[MusicEntry], Literal[False], None], AfterValidator(_no_music)]


class ThemeVariation(_Strict):
    """How a theme plays this time: another section, start, key or tempo, or
    only some of its tracks. All but ``section`` / ``start`` re-render the theme's score (a
    project piece, a score bed, or a built-in bed's score template)."""

    section: Identifier | None = None
    """Start at this section of the theme's score (e.g. lift)."""
    start: float | None = Field(default=None, ge=0)
    """Seconds into the theme (after section) where it starts."""
    transpose: int | None = Field(default=None, ge=-12, le=12)
    """Semitones up (or down) for its pitched tracks: the theme in another key."""
    tempo: float | None = Field(default=None, ge=40, le=240)
    """Another tempo (quarter notes per minute): slower and sadder, faster and urgent."""
    tracks: list[Identifier] | None = Field(default=None, min_length=1)
    """Only these tracks of its score play (e.g. [pad, melody]: a sparse version); the rest are silent."""

    @property
    def changes_score(self) -> bool:
        """Whether this re-renders the score (transpose, tempo or tracks given)."""
        return self.transpose is not None or self.tempo is not None or self.tracks is not None


class MusicTheme(ThemeVariation):
    """A named theme of ``score.themes`` in its long form: what plays and how."""

    source: str = Field(min_length=1)
    """A built-in bed (calm, enigma, lullaby...), a project piece (a score file: love for assets/music/love.yaml) or an audio file under the project."""
    volume: float = Field(default=0.0, ge=-60, le=12)
    """Level change in dB (0: -28 LUFS, the music beds' level)."""


def _music_theme(value: str | MusicTheme) -> MusicTheme:
    return MusicTheme(source=value) if isinstance(value, str) else value


#: A ``score.themes`` entry: a source (bed, project piece, file) or ``{source, volume, section, start, transpose, tempo, tracks}``.
MusicThemeSetting = Annotated[Union[Annotated[str, Field(min_length=1)], MusicTheme], AfterValidator(_music_theme)]


class SceneMusic(_Strict):
    """A scene's ``music:`` override in its long form: its level and, under composed music that
    follows the video (a ``compose:`` cue without ``bars``), other compose
    settings from this scene's first bar to its end; or the theme it plays (``score:``)."""

    @model_validator(mode="before")
    @classmethod
    def _theme_name(cls, data: Any) -> Any:
        """``music: tension`` is ``{theme: tension}``."""
        return {"theme": data} if isinstance(data, str) else data

    theme: Identifier | Literal[False] | None = None
    """A theme of score.themes (or a built-in bed or project piece by name) this scene plays from its start: it cross-fades from the theme before (score.crossfade) and plays on through the next scenes until one names another (or music: false); the same theme and variation plays on without a break. false: the theme before stops here, while a music: cue and the scene's motifs still play."""
    variation: ThemeVariation | None = None
    """How the theme plays here: {section, start, transpose, tempo, tracks}; another variation cross-fades like another theme."""
    volume: float = Field(default=0.0, ge=-60, le=12)
    """dB added to the music's volume during this scene."""
    mood: str | None = None
    """Composed music only: another mood for this scene (vidgen list-music); it starts from that mood's defaults."""
    key: str | None = None
    """Composed music only: another key for this scene (a note, or a note with the mood's mode)."""
    tempo: float | None = Field(default=None, ge=40, le=200)
    """Composed music only: another tempo for this scene (quarter notes per minute)."""
    instruments: dict[str, str | ComposeInstrument | None] = Field(default_factory=dict)
    """Composed music only: other instruments for this scene, per part (added to the cue's for the same mood)."""
    seed: int | None = Field(default=None, ge=0)
    """Composed music only: another seed for this scene."""

    @property
    def compose_keys(self) -> list[str]:
        """The compose settings this scene changes (``mood``, ``key``...), in field order."""
        return [k for k in ("mood", "key", "tempo", "seed") if getattr(self, k) is not None] + (["instruments"] if self.instruments else [])

    def instrument_settings(self) -> dict[str, Any]:
        """``instruments`` as plain data for :func:`vidgen.composer.compose`."""
        return {role: v.model_dump() if isinstance(v, ComposeInstrument) else v for role, v in self.instruments.items()}


class MotifCue(_Strict):
    """A theme heard briefly on a beat (``motif:``): it fades in at ``at``,
    plays ``length`` seconds from its start (or section) over the scene's theme, which dips under
    it, and fades out."""

    theme: Identifier
    """A theme of score.themes (or a built-in bed or project piece by name)."""
    at: Annotated[float, Field(ge=0, lt=1)] | Literal["start", "end"] | Annotated[str, Field(pattern=r"^\s*@")] = "start"
    """When it starts: start (as the line starts), end (as it ends, into the pause after it), a word the line says ("@love") or a fraction of the line."""
    length: float = Field(default=6.0, ge=1, le=60)
    """Seconds it plays, its fade-out included."""
    fade_in: float = Field(default=1.0, ge=0, le=10)
    """Seconds of its fade-in."""
    fade_out: float = Field(default=2.5, ge=0, le=20)
    """Seconds of its fade-out (ending length seconds after it starts)."""
    gain: float = Field(default=0.0, ge=-30, le=12)
    """Level change in dB of the theme's own level."""
    dip: float | None = Field(default=None, ge=0, le=40)
    """dB the scene's theme goes down while the motif plays; default score.motif_dip."""
    variation: ThemeVariation | None = None
    """How the theme plays here: {section, start, transpose, tempo, tracks}."""

    @field_validator("at", mode="before")
    @classmethod
    def _anchor(cls, value: Any) -> Any:
        if isinstance(value, str) and is_word_anchor(value):
            parse_word_anchor(value)
            return value.strip()
        return value


def _motif(value: str | MotifCue) -> MotifCue:
    return MotifCue(theme=value) if isinstance(value, str) else value


#: A beat's ``motif:``: a theme's name, or ``{theme, at, length, fade_in, fade_out, gain, dip, variation}``.
MotifSetting = Annotated[Union[Identifier, MotifCue], AfterValidator(_motif)]


class ScoreConfig(_Strict):
    """``score:``: the named themes scenes, sections and beats play, and how
    they change, duck, swell and dip."""

    themes: dict[Identifier, MusicThemeSetting] = Field(default_factory=dict)
    """Named themes: name -> a built-in bed, a project piece (a score file under assets/music) or an audio file, or {source, volume, section, start, transpose, tempo, tracks}; a scene plays one with music: NAME, a beat briefly with motif: NAME."""
    crossfade: float = Field(default=3.0, ge=0, le=20)
    """Seconds over which a scene's theme cross-fades into the next one's, centred on the scene change."""
    curve: Literal["equal_power", "linear", "smooth"] = "equal_power"
    """The shape of the cross-fades and of the themes' fades: equal_power (the loudness stays even between two different pieces), linear, or smooth (an S curve)."""
    duck: DuckSetting = Field(default_factory=lambda: DuckConfig.model_validate("drama"))
    """How the themes duck under the voices and swell in the pauses: a preset (light, standard, drama, deep) or {preset, depth, attack, release, hold, clips, swell}."""
    fade_in: float = Field(default=2.0, ge=0, le=20)
    """Seconds of the fade-in of a theme that starts the audio."""
    fade_out: float = Field(default=4.0, ge=0, le=30)
    """Seconds of the fade-out of the theme playing at the end."""
    motif_dip: float = Field(default=6.0, ge=0, le=40)
    """dB a scene's theme goes down while a beat's motif plays over it."""
    sting_dip: float = Field(default=4.0, ge=0, le=40)
    """dB a scene's theme goes down while a beat's sting sounds (a reveal reads clearly)."""
    check: bool | None = None
    """Measure the music under dense dialogue after the mix and warn when it is less than dense_lu under the voices; default on when scenes play themes, true: also for music: cues, false: off."""
    dense_lu: float = Field(default=15.0, ge=0, le=40)
    """LU (dB of loudness) the music must stay under the voices where they speak almost without pauses."""


class RoomConfig(_Strict):
    """``room:`` as a mapping."""

    use: RoomName
    """The room: small_office, corridor, hall, outdoors, car, phone or none."""
    amount: float = Field(default=1.0, ge=0, le=2)
    """How much of the room is heard (its reflections and reverberation): 1 the preset's, 0 none, up to 2."""
    narrator: bool = False
    """true: the narrator (the base voice) is in the room too; false: it stays dry."""


#: ``room:``: a preset's name or ``{use, amount, narrator}``.
RoomSetting = Union[RoomName, RoomConfig]


class AudioConfig(_Strict):
    """The final mix: loudness normalisation, stereo staging and rooms."""

    normalize: bool | Literal["auto"] = "auto"
    """Normalise the final mix to target_lufs: true, false, or auto (only when the video has music; narration-only videos keep their level)."""
    target_lufs: float = Field(default=-16.0, ge=-40, le=-5)
    """Integrated loudness (EBU R128 / BS.1770) of a normalised mix: -16 for web and social, -23 / -24 for broadcast."""
    true_peak: float = Field(default=-1.5, ge=-9, le=0)
    """Highest true peak (dBTP) of a mixed track; a limiter keeps every peak under it."""
    bitrate: Literal["128k", "160k", "192k", "256k", "320k"] = "192k"
    """AAC bitrate of the video's audio; a loud mix (a Short at -14 LUFS) keeps its true peak better at 256k or 320k (the encoder's overshoot is smaller)."""
    level_voice: bool | None = None
    """A gentle leveller on the voices before the limiter (3:1 above their usual peaks, 50 ms ramps): loud syllables come down a little, so the limiter barely works; default: on in audio-only renders with the podcast or audiobook loudness preset, off otherwise."""
    room: RoomSetting | None = None
    """The room the voices sound in, in every scene without its own room: small_office, corridor, hall, outdoors, car, phone or none, or {use, amount, narrator}; the narrator (the base voice) stays dry unless narrator: true; default none."""
    follow_stage: bool = False
    """Stage scenes: each voice sounds where its speaking character stands as its line starts (left to right of the frame); a beat's own pan wins, and this wins over the voice's pan; default false."""
    music_width: float = Field(default=1.0, ge=0, le=2)
    """Stereo width of the music: 1 as it is, 0 mono (centred), up to 2 wider."""
    ambience_width: float = Field(default=1.0, ge=0, le=2)
    """Stereo width of the ambience beds (a stage's rain, a fireplace): 1 as it is, 0 mono, up to 2 wider."""
    ambience_crossfade: float = Field(default=2.0, ge=0, le=20)
    """Seconds over which a scene's (or section's) ambience: beds cross-fade into the next scene's, centred on the change."""
    sfx_room: bool = False
    """true: sound effects (a scene's sfx, sfx actions, the sounds of an audio-only render's scenes) sound in their scene's room like its voices; a cue's own room wins; default false (dry)."""
    scene_sounds: bool = False
    """Audio-only renders: also play what scenes would sound like, worked out without pictures: a stage's set ambience and rain, footsteps of walks, doors, knocks, switches, jumps and surprised faces, a video_clip's own sound; default false (left out with a warning)."""


#: Audio file formats of an audio-only render and their default bitrates.
AUDIO_FORMATS: dict[str, str | None] = {"wav": None, "mp3": "192k", "m4a": "192k", "ogg": "96k"}
#: Those whose file carries chapters and a cover picture (:mod:`vidgen.audio_encode`).
PLAYER_FORMATS = ("mp3", "m4a")
#: Loudness presets of an audio-only render (:mod:`vidgen.audio_check`).
LOUDNESS_PRESETS = ("podcast", "audiobook", "broadcast", "custom")
#: Transcript files an audio-only render can write.
TRANSCRIPT_KINDS = ("txt", "srt", "vtt", "chapters")
#: Sample rates Opus can encode.
OPUS_RATES = (16000, 24000, 48000)


class AudioOutputConfig(_Strict):
    """The file an audio-only render writes: its format, loudness preset and
    transcripts."""

    format: Literal["wav", "mp3", "m4a", "ogg"] = "wav"
    """wav (PCM), mp3, m4a (AAC) or ogg (Opus); the file is <output>.<format>."""
    bitrate: Annotated[str, Field(pattern=r"^\d{2,3}k$")] | None = None
    """Bitrate of a compressed format, e.g. 128k; default 192k for mp3 and m4a (constant bitrate for mp3), 96k for ogg."""
    channels: Literal["mono", "stereo"] = "stereo"
    """mono: one channel (the left and right mixed); stereo: two."""
    sample_rate: Literal[16000, 22050, 24000, 32000, 44100, 48000] = 48000
    """Samples per second of the file (Opus: 16000, 24000 or 48000); ACX audiobooks want 44100."""
    bit_depth: Literal[16, 24] = 24
    """wav only: bits per sample."""
    loudness: Literal["none", "podcast", "audiobook", "broadcast", "drama", "custom"] = "none"
    """Loudness preset: podcast (-16 LUFS stereo / -19 mono, peaks under -1 dBTP), audiobook (ACX: RMS -23 to -18 dB, peaks under -3 dB, room-tone head and tail, noise floor under -60 dB), broadcast (EBU R128: -23 LUFS, -1 dBTP), drama (an audio drama: podcast loudness plus a loudness-range check for earbuds, even dialogue across lines and voices, the music well under the voices), custom (audio.target_lufs and audio.true_peak); none: the audio: settings as they are. The render measures the file and reports pass or fail (vidgen audio check)."""
    split: Literal["none", "chapters"] = "none"
    """chapters: one file per chapter (episode), <output>_01_<title>.<format>..., each at the preset's loudness, with an <output>.m3u playlist and each file's own transcripts; what comes before the first chapter (a cold open) is in the first file; none: one file."""
    room_tone: float | None = Field(default=None, ge=-90, le=-55)
    """A faint steady noise (dBFS RMS, e.g. -72) under the whole file, so pauses are not digital silence; default none."""
    transcripts: list[Literal["txt", "srt", "vtt", "chapters"]] | bool = True
    """Transcripts written next to the file from the word timings: txt (plain text with speakers and chapter titles), srt, vtt (WebVTT), chapters (a timestamp per chapter); true: all, false: none. The last three are <output>.srt, .vtt and _chapters.txt with audio_only: true, else <output>_audio.srt, ...: a video's own files stay."""
    cover: str | None = Field(default=None, min_length=1)
    """mp3 and m4a only: a JPEG or PNG file (relative to the project) that players show as the cover; copied into the file unchanged, with split into each file."""

    @model_validator(mode="after")
    def _check_cover(self) -> AudioOutputConfig:
        if self.cover is not None and self.format not in PLAYER_FORMATS:
            raise ValueError(f"cover: only an mp3 or m4a file carries a cover, not {self.format}; set format: mp3 or m4a, or remove cover")
        return self

    @model_validator(mode="after")
    def _check_opus(self) -> AudioOutputConfig:
        if self.format == "ogg" and self.sample_rate not in OPUS_RATES:
            rates = ", ".join(str(r) for r in OPUS_RATES)
            raise ValueError(f"sample_rate: Opus (format: ogg) encodes {rates} only, not {self.sample_rate}")
        return self

    @property
    def transcript_kinds(self) -> tuple[str, ...]:
        """The transcripts to write, in :data:`TRANSCRIPT_KINDS` order."""
        if self.transcripts is True:
            return TRANSCRIPT_KINDS
        if self.transcripts is False:
            return ()
        return tuple(k for k in TRANSCRIPT_KINDS if k in self.transcripts)

    @property
    def effective_bitrate(self) -> str | None:
        """The bitrate the encoder gets (``None`` for wav)."""
        return None if self.format == "wav" else self.bitrate or AUDIO_FORMATS[self.format]

    @property
    def plain(self) -> bool:
        """Whether the file is the mix as written (48 kHz stereo 24-bit WAV, no preset): copied, not encoded."""
        return (self.format, self.channels, self.sample_rate, self.bit_depth, self.loudness, self.room_tone, self.split) == (
            "wav", "stereo", 48000, 24, "none", None, "none")


class PacingConfig(_Strict):
    """How an audio-only render times the beats: from the speech and these gaps
    (seconds), or as the video's timeline."""

    timing: Literal["speech", "video"] = "speech"
    """speech: each line as long as its audio, then the gaps below; video: the video's own timeline (its pads, silent scenes and crossfades), the soundtrack of the MP4 without its pictures."""
    line: float | None = Field(default=None, ge=0, le=10)
    """Gap between two lines of the same voice; default narration.pad."""
    speaker: float = Field(default=0.6, ge=0, le=10)
    """Gap where the voice changes."""
    scene: float = Field(default=1.2, ge=0, le=30)
    """Gap between two scenes (sections)."""
    chapter: float = Field(default=2.5, ge=0, le=30)
    """Gap before a scene that starts a chapter (a section with a title)."""
    sting_before: float = Field(default=0.6, ge=0, le=10)
    """Seconds from a sting played at a line's start to that line's speech."""
    sting_after: float = Field(default=0.4, ge=0, le=10)
    """Seconds after a sting played at a line's end before the next line (the sting's own length comes first)."""
    silent: float | None = Field(default=None, ge=0, le=60)
    """Seconds every silent scene lasts (a video's title cards, pause sections); default: its own duration."""
    lead_in: float = Field(default=0.5, ge=0, le=30)
    """Silence before the first line."""
    tail: float = Field(default=1.5, ge=0, le=30)
    """Silence after the last line (music and effects play on into it)."""


class CreditsConfig(_Strict):
    """Spoken credits made from the cast: a closing scene (section) with the
    title, "Starring <actor> as <character>, ...", "Narrated by <actor>." and more lines."""

    speak: bool = False
    """true: add the closing scene with the spoken credits."""
    id: Identifier = "credits"
    """The closing scene's id (its beats are <id>_b1, ...)."""
    title: str | None = Field(default=None, min_length=1)
    """The first line; default the video's title."""
    voice: Identifier | None = None
    """Who reads the credits (a voices: name); default the base voice (the narrator)."""
    music: Identifier | Literal[False] | None = None
    """The score theme under the credits (score.themes name); default main when the score has a theme main; false: none."""
    cast: bool = True
    """Name the characters: every named voice that speaks, in the order they first speak, by its label."""
    voiced_by: dict[Identifier, Annotated[str, Field(min_length=1)]] = Field(default_factory=dict)
    """Who plays each voice (voices name, or narrator for the base voice): {mara: Ana Lima}; default for a Kokoro voice its name (af_bella: Bella); a voice without one is named without an actor."""
    lines: list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    """More lines read after the cast (music, thanks, a copyright)."""
    chapter: str | None = Field(default=None, min_length=1)
    """A chapter title of its own (with audio_output.split: chapters a file of its own); default: part of the last chapter."""


class ChaptersConfig(_Strict):
    """What the render writes about the video's chapters."""

    metadata: bool = True
    """Write the chapters into the MP4, or the MP3 or M4A of an audio-only render (players list them and jump to them)."""
    youtube: bool = True
    """Write <output>_chapters.txt, the chapter list to paste into a YouTube description, and warn when YouTube would ignore it."""
    intro: Annotated[str, Field(min_length=1)] | Literal[False] = "Intro"
    """Title of the chapter added at 0:00 when the first chapter starts later (YouTube needs one at 0:00); false: the first chapter starts at 0:00 instead."""


class MetadataConfig(_Strict):
    """Tags of the final MP4 or audio file; unset tags are not written."""

    title: str | None = Field(default=None, min_length=1)
    """The video's title in players and file browsers (default: the top-level title)."""
    artist: str | None = Field(default=None, min_length=1)
    """Author / channel."""
    album: str | None = Field(default=None, min_length=1)
    """Series or collection."""
    comment: str | None = Field(default=None, min_length=1)
    """A free comment."""
    description: str | None = Field(default=None, min_length=1)
    """A longer description."""
    copyright: str | None = Field(default=None, min_length=1)
    """Copyright notice, e.g. "© 2026 Jane Doe, CC BY 4.0"."""
    date: str | None = Field(default=None, min_length=1)
    """Release date or year, e.g. 2026 or 2026-10-07."""
    genre: str | None = Field(default=None, min_length=1)
    """Genre, e.g. Education."""


def _link_from_url(value: Any) -> Any:
    return {"url": value} if isinstance(value, str) else value


def _url_or_link_schema(schema: dict[str, Any]) -> None:
    """JSON Schema of ``publish.links``: an item may also be a URL alone, which :func:`_link_from_url` reads."""
    schema["items"] = {"anyOf": [{"type": "string"}, schema["items"]]}


def _hashtag(value: Any) -> Any:
    """A hashtag without its ``#``: one word."""
    if value is None:
        raise ValueError("this hashtag is empty: # starts a comment in YAML, so leave the # out")
    if not isinstance(value, str):
        return value
    tag = value.strip().removeprefix("#")
    if not tag or "#" in tag:
        raise ValueError(f"{value!r} is not one hashtag: write one word per entry, with or without its #")
    if len(tag.split()) > 1:
        raise ValueError(f"{value!r} has a space (a hashtag is one word)")
    return tag


def _publish_tag(value: Any) -> Any:
    """A tag on one line, without a comma (YouTube's tags field separates tags at commas)."""
    if not isinstance(value, str):
        return value
    tag = " ".join(value.split())
    if not tag:
        raise ValueError("this tag is empty")
    if "," in tag:
        raise ValueError(f"{value!r} has a comma, where YouTube starts a new tag: write one tag per entry")
    return tag


class PublishLink(_Strict):
    """A link in the video's description: ``{label, url}``, or the URL alone."""

    label: str | None = Field(default=None, min_length=1)
    """Text before the URL (Code: https://...); default: the URL alone."""
    url: str
    """An http(s) address."""

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        return normal_url(value)


class PublishConfig(_Strict):
    """The upload texts ``vidgen publish`` writes, and what its checklist lets pass; a render reads none of them."""

    title: str | None = Field(default=None, min_length=1)
    """The title on the platform (default: metadata.title, else the video's title)."""
    description: str | None = Field(default=None, min_length=1)
    """The text the description starts with (default: metadata.description)."""
    links: list[Annotated[PublishLink, BeforeValidator(_link_from_url)]] = Field(default_factory=list, json_schema_extra=_url_or_link_schema)
    """Links after the text: a URL or {label, url} each."""
    hashtags: list[Annotated[str, BeforeValidator(_hashtag)]] = Field(default_factory=list)
    """Hashtags on the description's last line, one word each, without the # (in YAML # starts a comment)."""
    tags: list[Annotated[str, BeforeValidator(_publish_tag)]] = Field(default_factory=list)
    """Search keywords for the platform's tags field; a tag may have several words, but no comma."""
    credits: list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    """Written credits in the description, one line each (the top-level credits: are the spoken ones)."""
    no_voice: bool = False
    """The film is meant to have beats without a voice (a silent or music-only film): vidgen publish does not call it an error."""


#: Keys of a thumbnail grabbed from a scene's frame, and of a designed one.
THUMBNAIL_FRAME_KEYS = ("scene", "beat", "at", "overlays", "data")
THUMBNAIL_DESIGN_KEYS = ("title", "subtitle", "icon", "image", "layout", "focus", "shade", "highlight", "preset", "background")


class ThumbnailConfig(_Strict):
    """The video's thumbnail: a frame of a scene (``scene``, ``beat``, ``at``,
    ``overlays``, ``data``) or a designed title card (``title``, ``subtitle``, ``icon`` / ``image``, ``layout``,
    ``focus``, ``shade``, ``highlight``, ``preset`` / ``background``); without either, a designed card of the video's title."""

    scene: Identifier | None = None
    """Frame thumbnail: the scene whose frame is used."""
    beat: Identifier | PositiveInt | None = None
    """Frame thumbnail: a beat of that scene (its id, or its number from 1); default: the scene's last beat."""
    at: float | None = Field(default=None, ge=0)
    """Frame thumbnail: seconds into the beat (or into the scene without beat); default: the beat's last frame."""
    overlays: bool | None = None
    """Frame thumbnail: draw the video's overlays (captions, watermark...) on the frame; default true (false renders the scene once more without them)."""
    data: dict[str, Any] | None = None
    """Frame thumbnail of a web scene: values laid over the scene's data: for this one picture ({cover: true}). The page is drawn once, alone: no title, overlays or fade, and the scene is not rendered."""
    title: str | None = Field(default=None, min_length=1)
    """Designed thumbnail: the big title (a few words); default: the video's title."""
    subtitle: str | None = Field(default=None, min_length=1)
    """Designed thumbnail: a smaller line under the title."""
    icon: str | None = Field(default=None, min_length=1)
    """Designed thumbnail: an icon (vidgen list-icons) beside the title (above it in 9:16)."""
    image: str | None = Field(default=None, min_length=1)
    """Designed thumbnail: a picture (path relative to the project, not an .svg) beside the title (above it in 9:16), or behind it (layout: behind)."""
    layout: Literal["beside", "behind"] | None = None
    """Designed thumbnail: where the image is; beside (default): in its own part of the card; behind: it fills the card, darkened or lightened under the text."""
    focus: tuple[UnitShare, UnitShare] | None = None
    """With layout: behind: [x, y] in 0-1 (0,0 = top left), the point of the image kept nearest the middle when it is cropped; default [0.5, 0.5]."""
    shade: UnitShare | None = None
    """With layout: behind: how much of the card's background colour covers the image under the text (0-1); default 0.75."""
    highlight: Annotated[str, Field(min_length=1)] | list[Annotated[str, Field(min_length=1)]] | None = None
    """Designed thumbnail: words of the title drawn in the theme's highlight colour (a text or a list; whole words, the same capitals)."""
    preset: Identifier | None = None
    """Designed thumbnail: draw it in this theme preset's colours and fonts instead of the video's theme."""
    background: ColorRef | None = None
    """Designed thumbnail: background colour (theme token or hex); default: the theme's background."""
    jpeg: bool = False
    """Also write <output>_thumbnail.jpg, under YouTube's 2 MB limit."""
    auto: bool = True
    """Write the thumbnail at the end of every `vidgen render` (false: only with `vidgen thumbnail`)."""

    @field_validator("data", mode="before")
    @classmethod
    def _json_data(cls, value: Any) -> Any:
        from vidgen.web.inputs import json_problem

        problem = json_problem(value)
        if problem is not None:
            raise ValueError(problem)
        return value

    @model_validator(mode="after")
    def _one_kind(self) -> ThumbnailConfig:
        frame = [k for k in THUMBNAIL_FRAME_KEYS if getattr(self, k) is not None]
        design = [k for k in THUMBNAIL_DESIGN_KEYS if getattr(self, k) is not None]
        if frame and design:
            raise ValueError(
                f"a thumbnail is either a scene's frame ({', '.join(frame)}) or a designed card ({', '.join(design)}), not both"
            )
        if frame and self.scene is None:
            raise ValueError(f"{', '.join(frame)} need scene: the scene whose frame becomes the thumbnail")
        if self.data is not None and self.overlays:
            raise ValueError("data draws the scene's page alone, so overlays: true cannot go with it; remove one of them")
        if self.icon is not None and self.image is not None:
            raise ValueError("a designed thumbnail shows an icon or an image, not both")
        if self.layout == "behind" and self.image is None:
            raise ValueError("layout: behind needs image: the picture behind the title")
        picture_keys = [k for k in ("focus", "shade") if getattr(self, k) is not None]
        if picture_keys and self.layout != "behind":
            raise ValueError(
                f"{' and '.join(picture_keys)} {'need' if len(picture_keys) > 1 else 'needs'} layout: behind; "
                f"to drop the base video's in a variant: {', '.join(f'{k}: null' for k in picture_keys)}"
            )
        return self

    @property
    def kind(self) -> Literal["frame", "design"]:
        """``frame`` (a scene's frame) or ``design`` (a designed title card)."""
        return "frame" if self.scene is not None else "design"


#: Transition types.
TRANSITION_TYPES = ("cut", "crossfade", "fade_color", "push", "wipe", "iris_out", "iris_in")
#: Transitions that overlap the two scenes (both pictures are on screen at once).
OVERLAPPING_TRANSITIONS = ("crossfade", "push", "wipe")
#: Transitions that move a picture or an edge in a ``direction``.
DIRECTED_TRANSITIONS = ("push", "wipe")
#: Cartoon irises: a circle closes on the scene before, then opens on the next.
IRIS_TRANSITIONS = ("iris_out", "iris_in")
#: Transitions through a colour, inside the renders: the scene before ends in it, the next
#: scene starts from it (no overlap; fade_color and the irises).
COLOR_TRANSITIONS = ("fade_color", *IRIS_TRANSITIONS)
#: Seconds of a transition when its entry gives no ``duration``.
TRANSITION_DURATIONS = {"cut": 0.0, "crossfade": 0.5, "fade_color": 1.0, "push": 0.6, "wipe": 0.6, "iris_out": 1.2, "iris_in": 1.2}
#: Directions of a push or wipe: where the pictures (push) or the edge (wipe) move.
TransitionDirection = Literal["left", "right", "up", "down"]
#: A transition's ``type`` as written.
TransitionType = Literal["cut", "crossfade", "fade_color", "push", "wipe", "iris_out", "iris_in"]


class TransitionConfig(_Strict):
    """How the video passes into a scene from the one before it."""

    type: TransitionType = "cut"
    """cut: straight to the next scene (the default: the scene before fades out by itself); crossfade: the two scenes blend; fade_color: the picture fades to a colour and the next scene fades in from it; push: the next scene slides in and pushes the previous one out; wipe: an edge sweeps across, uncovering the next scene; iris_out: a circle closes on a character or point of the scene before, then opens on the next scene; iris_in: a circle closes on the scene before, then opens on a character or point of the next scene."""
    duration: float | None = Field(default=None, gt=0, le=5)
    """Seconds of the transition (default: crossfade 0.5, fade_color 1.0 split evenly between fading out and in, push and wipe 0.6, iris_out and iris_in 1.2 split evenly between closing and opening)."""
    color: ColorRef | None = None
    """fade_color, iris_out, iris_in only: a theme colour token or hex (default: the theme's background for fade_color, black for an iris)."""
    direction: TransitionDirection | None = None
    """push / wipe only: where the pictures (push) or the edge (wipe) move: left, right, up or down (default: left in a wide or square frame, up in a tall one: the next scene comes in from the right / from below)."""
    soft: bool | None = None
    """wipe only: a soft (blurred) edge instead of a hard one (default false)."""
    character: str | None = None
    """iris_out / iris_in only: the character the circle closes on (iris_out: one of the scene before, its head as the scene ends) or opens on (iris_in: one of this scene, its head as it starts); it pauses around the head (default: the point at)."""
    at: tuple[float, float] | None = None
    """iris_out / iris_in only: the point [x, y] the circle closes on (iris_out) or opens on (iris_in), as fractions of the frame from its top-left corner (default: the centre); the other side of the iris uses the centre."""

    @model_validator(mode="after")
    def _keys_of_type(self) -> TransitionConfig:
        if self.type == "cut" and self.duration is not None:
            raise ValueError("a cut has no duration")
        if self.type not in COLOR_TRANSITIONS and self.color is not None:
            raise ValueError(f"color is only for fade_color, iris_out and iris_in, not {self.type}")
        if self.type not in DIRECTED_TRANSITIONS and self.direction is not None:
            raise ValueError(f"direction is only for push and wipe, not {self.type}")
        if self.type != "wipe" and self.soft is not None:
            raise ValueError(f"soft is only for wipe, not {self.type}")
        for key in ("character", "at"):
            if self.type not in IRIS_TRANSITIONS and getattr(self, key) is not None:
                raise ValueError(f"{key} is only for iris_out and iris_in, not {self.type}")
        if self.character is not None and self.at is not None:
            raise ValueError("an iris closes on a character or a point (at), not both")
        if self.at is not None and not all(0.0 <= v <= 1.0 for v in self.at):
            raise ValueError(f"at {list(self.at)}: x and y are fractions of the frame, from 0 to 1")
        return self

    @property
    def through_color(self) -> bool:
        """Whether the scene before ends in a colour the next one starts from (fade_color, iris)."""
        return self.type in COLOR_TRANSITIONS

    @property
    def overlaps(self) -> bool:
        """Whether the scene starts before the one before it ends (crossfade, push, wipe)."""
        return self.type in OVERLAPPING_TRANSITIONS

    @property
    def seconds(self) -> float:
        """``duration``, or the type's default."""
        return self.duration if self.duration is not None else TRANSITION_DURATIONS[self.type]


def _transition(value: str | TransitionConfig) -> TransitionConfig:
    return TransitionConfig(type=value) if isinstance(value, str) else value  # type: ignore[arg-type]


#: A ``transition:`` value: a type name, or {type, duration, color, direction, soft, character, at}.
TransitionSetting = Annotated[Union[TransitionType, TransitionConfig], AfterValidator(_transition)]

#: ``carry:`` entry: ``name`` or ``"name -> other"`` (a target of the scene before -> one of this scene).
CARRY_ARROW = "->"


class CarryEntry(BaseModel):
    """One object a scene carries over from the scene before it: the target
    ``source`` of that scene, shown where it ended, then moved into this scene's target ``dest``."""

    model_config = ConfigDict(frozen=True)

    source: str
    dest: str

    def __str__(self) -> str:
        return self.source if self.source == self.dest else f"{self.source} {CARRY_ARROW} {self.dest}"


def _carry_entry(value: str) -> CarryEntry:
    parts = [p.strip() for p in value.split(CARRY_ARROW)]
    if len(parts) > 2 or not all(parts):
        raise ValueError(f"invalid carry entry {value!r}: use NAME or 'NAME -> NAME'")
    for name in parts:
        if not re.match(TARGET_NAME_PATTERN, name, re.S):
            raise ValueError(f"invalid target name {name!r} in carry entry {value!r}")
    return CarryEntry(source=parts[0], dest=parts[-1])


def _carry_list(value: str | list[str]) -> list[CarryEntry]:
    entries = [_carry_entry(v) for v in ([value] if isinstance(value, str) else value)]
    seen: set[str] = set()
    for entry in entries:
        if entry.dest in seen:
            raise ValueError(f"two entries move into '{entry.dest}'")
        seen.add(entry.dest)
    return entries


#: A ``carry:`` value: one entry or a list (``title``, ``"title -> heading"``); validated into
#: :class:`CarryEntry` items, written back as the strings.
CarrySetting = Annotated[
    Union[str, list[str]],
    AfterValidator(_carry_list),
    PlainSerializer(lambda entries: [str(e) for e in entries], return_type=list[str]),
]


class ChapterConfig(_Strict):
    """A scene's ``chapter:`` in its long form: a new chapter starts at this scene."""

    title: str = Field(min_length=1)
    """The chapter's name (in the chapter indicator and chapter lists)."""
    number: int | Annotated[str, Field(min_length=1)] | None = None
    """Its number as shown (1, or text such as "Part II"); default its position among the chapters."""

    @field_validator("number", mode="before")
    @classmethod
    def _number(cls, value: Any) -> Any:
        refuse_changed_number(value)
        return value


class _SourceIds(_Strict):
    """The identifiers a reference or a figure credit may give (checked offline, never looked up)."""

    doi: str | None = None
    """A DOI (10.1038/…; a doi: or https://doi.org/ prefix is taken off)."""
    pmid: str | None = None
    """A PubMed ID (digits; a PMID: prefix is taken off)."""
    isbn: str | None = None
    """An ISBN-10 or ISBN-13 (hyphens allowed; its check digit is checked)."""
    url: str | None = None
    """A web address (http:// or https://)."""

    @field_validator("doi")
    @classmethod
    def _doi(cls, value: str | None) -> str | None:
        return None if value is None else normal_doi(value)

    @field_validator("pmid", mode="before")
    @classmethod
    def _pmid(cls, value: Any) -> str | None:
        return None if value is None else normal_pmid(value)

    @field_validator("isbn", mode="before")
    @classmethod
    def _isbn(cls, value: Any) -> str | None:
        return None if value is None else normal_isbn(value)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return None if value is None else normal_url(value)


class ReferenceConfig(_SourceIds):
    """A scene's reference: ``{label, doi | pmid | isbn | url, id}``; never
    invent one: copy the identifier from the source."""

    label: str = Field(min_length=1, max_length=120)
    """A short label shown on screen and in the description (Alberts et al., Molecular Biology of the Cell)."""
    id: Identifier | None = None
    """A name a beat's cite: uses (default: cite it by its place in the list, 1-based)."""

    @model_validator(mode="after")
    def _one_identifier(self) -> ReferenceConfig:
        if not any((self.doi, self.pmid, self.isbn, self.url)):
            raise ValueError(f"reference '{self.label}': give its doi, pmid, isbn or url (copied from the source, never made up)")
        return self


class FigureCreditConfig(_SourceIds):
    """Who made a real image the scene shows (a micrograph, a structure): ``{text, license,
    doi | pmid | isbn | url}`` or the text alone."""

    text: str = Field(min_length=1, max_length=160)
    """The credit as shown (Micrograph: J. Smith, Example Institute)."""
    license: str | None = Field(default=None, min_length=1, max_length=40)
    """Its licence (CC BY 4.0, public domain…)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        return {"text": data} if isinstance(data, str) else data


class CitationsConfig(_Strict):
    """How scenes' references and figure credits show on screen."""

    show: Literal["footer", "marker", "card", "none"] = "footer"
    """footer: a line at the bottom of the scene ([1] Label · [2] Label); marker: only the numbers ([1, 2]) in a corner; card: the numbers, then a card listing the references for the scene's last card_seconds; none: only in the description."""
    card_seconds: float = Field(default=4.0, gt=0, le=20)
    """How long the end-of-scene card shows (show: card; at most half the scene)."""
    description: bool = True
    """Write the numbered reference list (and the figure credits) into the description file <output>_chapters.txt."""


#: ``*word*`` (or ``*a few words*``) in a beat's text: stressed by its speaker.
EMPHASIS = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![\w*])")


def strip_emphasis(text: str) -> str:
    """``text`` without the asterisks of its ``*word*`` emphasis marks (words and spaces kept)."""
    return EMPHASIS.sub(r"\1", text)


#: Kinds of generated video shots.
ShotKind = Literal["talking", "action", "establishing"]
#: What a generated shot's ``guide:`` sends: the beat's draft render, its
#: finished render (``final``), the edges of the finished render (``canny``),
#: or one of the guide passes of its ``3d`` scene.
GuideChoice = Literal["render", "final", "canny", "depth", "outline", "mask"]
GUIDE_CHOICES: tuple[str, ...] = ("render", "final", "canny", "depth", "outline", "mask")
#: The guides any scene type can send (the others are guide passes of a ``3d`` scene).
GUIDES_OF_ANY_SCENE: tuple[str | None, ...] = (None, "render", "final", "canny")
#: The guide passes a three.js web scene draws too (``space``, ``web``).
GUIDES_OF_WEB_SCENES: tuple[str, ...] = ("depth",)


def is_web_scene_type(scene_type: str) -> bool:
    """Whether scenes of ``scene_type`` are pages drawn in Chromium: ``web``, ``space`` or a type built on ``web``."""
    from vidgen.web.entry import is_web_type

    return scene_type in ("web", "space") or is_web_type(scene_type)


def scene_draws_guide(scene_type: str, guide: str | None) -> bool:
    """Whether a scene of ``scene_type`` can send ``guide`` (:data:`GUIDES_OF_ANY_SCENE`; every pass
    of a ``3d`` scene; :data:`GUIDES_OF_WEB_SCENES` of a web scene, :func:`is_web_scene_type`)."""
    if guide in GUIDES_OF_ANY_SCENE or scene_type == "3d":
        return True
    return guide in GUIDES_OF_WEB_SCENES and is_web_scene_type(scene_type)
#: Strings pydantic reads as booleans (``guide: yes`` stays ``true``).
_BOOL_WORDS = frozenset({"0", "off", "f", "false", "n", "no", "1", "on", "t", "true", "y", "yes"})


#: ``generated_shot.first_frame: last_of:<shot id>``: start from the last frame of that shot's take.
LAST_OF_PREFIX = "last_of:"
#: ``generated_shot.first_frame: painted``: the picture ``vidgen generate frames`` painted for the shot.
PAINTED_FIRST_FRAME = "painted"
#: ``generated_shot.first_frame: restyled``: the render's first frame made photoreal on the ComfyUI server.
RESTYLED_FIRST_FRAME = "restyled"
#: ``generated_shot.first_frame: drawn``: the starting picture an image model draws from ``first_frame_prompt:`` alone.
DRAWN_FIRST_FRAME = "drawn"
#: The image model ``vidgen generate frames`` uses when a shot does not name one.
DEFAULT_PAINT_MODEL = "bytedance-seed/seedream-4.5"


class FileRef(_Strict):
    """A picture file of a shot's ``refs:`` with what it shows, so the prompt's role sentence can
    name it (a plain string in ``refs:`` is the same picture without a label)."""

    file: str = Field(min_length=1)
    """The picture file, relative to the project."""
    shows: str | None = Field(default=None, min_length=1)
    """What the picture shows, for the prompt's role sentence ("@image1 shows Morag"): a character's name, or your own words (written as given), e.g. "the harbour"."""


#: The most panels a shot's composed sheet holds (``generated_shot.subjects``): bigger panels carry over better.
MAX_SHEET_PANELS = 4
#: A ``sheet_background:`` colour (the other values: black, location or a picture file).
SHEET_BACKGROUND_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


class SceneMoment(_Strict):
    """A view's ``from:``: the frame of a scene's finished render at a time."""

    scene: Identifier
    """The scene id."""
    at: float = Field(ge=0)
    """Seconds from the scene's start."""


class SubjectView(_Strict):
    """One panel of a subject (``subjects.<name>.views[]``): a picture the image model draws from
    the view's ``prompt:`` alone, or a still of vidgen's own render or a picture file, made into a
    clean picture by the image model."""

    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True, populate_by_name=True)

    name: Identifier | None = None
    """The panel's name and file name (sheets/<subject>/<name>.png; not contact); default view1, view2, ... in order."""
    prompt: str | None = Field(default=None, min_length=1)
    """The picture in words: the image model (Z-Image-Turbo) draws the panel from this text alone, sent as written; no picture of yours goes in. Give prompt:, from: or image:."""
    from_: SceneMoment | None = Field(default=None, alias="from")
    """The still: {scene: chase, at: 1.5}, the frame at 1.5 s of that scene's finished render (without overlays or takes). Give prompt:, from: or image:."""
    image: str | None = Field(default=None, min_length=1)
    """The still: a picture file (relative to the project), e.g. a frame `vidgen still` drew from another camera. Never a video model's frame."""
    crop: list[Annotated[int, Field(ge=0)]] | None = Field(default=None, min_length=4, max_length=4)
    """[x, y, width, height] of the still to keep, in its pixels; default the whole still."""
    text: str | None = Field(default=None, min_length=1)
    """What the panel shows, e.g. "seen from behind and above"; in the sheet_prompt and, for a still, in the image model's prompt (needed with from: or image:)."""

    @model_validator(mode="after")
    def _one_source(self) -> SubjectView:
        given = [key for key, value in (("prompt", self.prompt), ("from", self.from_), ("image", self.image)) if value is not None]
        if len(given) != 1:
            raise ValueError("a view is drawn from prompt: (the picture in words; the image model draws it from the text alone) or made "
                             "from a still, from: {scene, at} or image: a picture file: give one of them"
                             + (f", not {' and '.join(given)}" if given else ""))
        if self.prompt is not None and self.crop is not None:
            raise ValueError("crop: cuts a still (from: or image:); a prompt: view has no still")
        if self.prompt is None and self.text is None:
            raise ValueError("a view made from a still needs text: what the panel shows, e.g. \"seen from behind and above\"")
        if self.crop is not None and (self.crop[2] < 16 or self.crop[3] < 16):
            raise ValueError(f"crop: [x, y, width, height] with width and height of at least 16 pixels, not {self.crop}")
        return self


class Subject(_Strict):
    """A subject or location of the generated shots (``subjects.<name>``): what it looks like and
    the views ``vidgen generate subjects`` makes into sheet panels with the image model."""

    look: str = Field(min_length=1)
    """What it must look like, e.g. "a grey jet glider with delta wings, red wing tips, two tail fins and two engine nozzles"."""
    location: bool = False
    """true: a place (the sea, a street); its one view shows the place itself, not an object on black."""
    views: list[SubjectView] = Field(min_length=1, max_length=MAX_SHEET_PANELS)
    """The panels: [{prompt: TEXT | from: {scene, at} | image: FILE, crop, text, name}]; a location has one."""
    seed: int | None = Field(default=None, ge=0)
    """The image model's seed (default 42); another number makes the panels again."""

    @model_validator(mode="after")
    def _views(self) -> Subject:
        if self.location and len(self.views) != 1:
            raise ValueError(f"a location has one view (the place itself), not {len(self.views)}")
        names = self.view_names
        if len(set(names)) != len(names):
            raise ValueError(f"view names must be unique: {', '.join(names)}")
        if "contact" in names:
            raise ValueError("a view cannot be named contact: sheets/<subject>/contact.png is the picture of its panels to look at")
        return self

    @property
    def view_names(self) -> list[str]:
        """Each view's name (``view1``, ``view2``, ... when not given)."""
        return [v.name or f"view{k + 1}" for k, v in enumerate(self.views)]


class PaintFirstFrame(_Strict):
    """A shot's ``paint_first_frame:``: how ``vidgen generate frames`` paints
    its starting picture from the first frame of the beat's 3D render and reference pictures."""

    prompt: str = Field(min_length=1)
    """What the finished picture shows: who stands where, the place, the light. vidgen adds that the first input picture is a plain layout whose composition, camera and positions must be kept, and which other picture shows whom."""
    refs: list[Annotated[str, Field(min_length=1)] | FileRef] | None = None
    """Reference pictures sent after the layout, as in the shot's refs: (a character, style, a picture file, or {file, shows}); default: the shot's own refs (its characters and style). At most the model's limit minus one (Seedream 4.5: 13)."""
    seed: int | None = Field(default=None, ge=0)
    """Another number asks for another picture of the same prompt (part of the cache key)."""
    model: str = Field(default=DEFAULT_PAINT_MODEL, min_length=3)
    """The OpenRouter image model that paints it; it must take input pictures (`input_references`)."""
    resolution: Literal["512", "768", "1K", "1.5K", "2K", "4K"] = "2K"
    """Resolution tier sent with the aspect ratio of the video's format (a model that lists fewer tiers is refused by the dry run)."""


class CannyGuide(_Strict):
    """A shot's ``canny:`` (with ``guide: canny``): how its edge video is made from the finished render."""

    low: int = Field(default=92, ge=0, le=1020)
    """Edges weaker than this are dropped (OpenCV Canny's low threshold, on the L1 gradient)."""
    high: int = Field(default=200, ge=0, le=1020)
    """Edges at least this strong start a line (the high threshold); weaker ones above low join a line."""
    glint: int | Literal[False] = Field(default=150)
    """Edges are removed where the frame, blurred over 41 px, is brighter than this grey level (0-255): a sun glint on water, which a video model draws as surf or foam; false keeps every edge."""

    @field_validator("glint", mode="before")
    @classmethod
    def _glint(cls, v: Any) -> Any:
        if v is True or (isinstance(v, int) and not isinstance(v, bool) and not 0 <= v <= 255):
            raise ValueError("glint: a grey level 0-255 (edges brighter than it are removed), or false (keep every edge)")
        return v

    @model_validator(mode="after")
    def _order(self) -> CannyGuide:
        if self.low > self.high:
            raise ValueError(f"canny.low ({self.low}) must not be above canny.high ({self.high})")
        return self


class GeneratedShot(_Strict):
    """A beat's ``generated_shot:``: the beat is shown by a clip a video model
    makes (``vidgen generate plan`` lists it with its inputs and estimated cost). Not the
    ``generate:`` param of scenes, which makes a still picture."""

    kind: ShotKind
    """talking: a close-up of the speaker lip-synced to the beat's voice (a portrait + the voice); action: characters acting, guided by their reference sheets (and optionally the voice and a render of the beat); establishing: a place, usually without characters."""
    model: str = Field(min_length=3)
    """The OpenRouter video model (`vidgen generate models`), e.g. heygen/avatar-iv (talking), bytedance/seedance-2.0-fast (action), google/veo-3.1-lite (establishing)."""
    prompt: str = ""
    """What happens in the shot, e.g. "she unfolds the map against the wind"; the style sheet, setting, characters and line are added."""
    setting: str | None = Field(default=None, min_length=1)
    """Where the shot is, e.g. "a rainy harbour at dawn"."""
    characters: list[Identifier] | None = None
    """Who is in the shot (names from characters:); default: the beat's speaker for talking and action shots, nobody for establishing shots."""
    refs: list[Annotated[str, Field(min_length=1)] | FileRef] | None = None
    """Reference pictures: a character's name (its reference sheet), style (the style sheet's frames and references), a picture file (relative to the project) or {file: path, shows: morag}: a picture file with what it shows, so the prompt's role sentence names it; default: the shot's characters and style."""
    audio: Literal["beat", "mix", "none"] | None = None
    """beat: the beat's own voice, cut to the beat's exact length, goes in as an audio reference (lip-sync); mix: the film's own sound over the shot (voice, music and effects, cut from the rendered film: `vidgen render` first); none: no audio; default beat for talking shots, none otherwise."""
    guide: bool | GuideChoice = False
    """true or render: a low-resolution silent render of the beat by vidgen (the draft format) goes in as a video reference (composition and motion); final: the beat's finished render (the video's own size and look, without overlays, captions or placed takes), silent, for the model to remake as real footage; canny: white edges on black of that finished render (same frames and timing; settings in canny:); depth, outline or mask (the beat's scene must be a 3d scene): that guide pass of the 3D picture instead, same length and size."""
    canny: CannyGuide | None = None
    """With guide: canny: the edge thresholds and the glint mask {low: 92, high: 200, glint: 150}; default those."""
    first_frame: str | None = Field(default=None, min_length=1)
    """The first frame: sheet (the character's first reference-sheet view), render (the first frame of the beat's render), restyled (that first frame made photoreal by Qwen-Image-Edit-2511 on the ComfyUI server, videogen.provider: comfyui; made by `vidgen generate inputs --guide`), drawn (drawn by Z-Image-Turbo on the ComfyUI server from first_frame_prompt: alone, videogen.provider: comfyui; made by `vidgen generate inputs`, into starts/<shot>/<seed>.png), none, a picture file, painted (the picture `vidgen generate frames` painted from paint_first_frame:), or last_of:<shot id> (the last frame of the take that shot shows; made by `vidgen generate inputs`); default sheet for talking shots, none otherwise."""
    first_frame_prompt: str | None = Field(default=None, min_length=1)
    """With first_frame: restyled: the edit instruction instead of vidgen's default (make the render a real photograph, keep everything in place, replace computer-generated patterns with real detail). With first_frame: drawn: the words the starting picture is drawn from, as written (the whole picture: who, where, framing, light, lens; positive words only)."""
    first_frame_seed: int | None = Field(default=None, ge=0)
    """With first_frame: drawn: the image model's seed of the picture the clip starts from (default 42); `vidgen generate inputs --shot ID --seed N` draws other seeds to compare, then set this to the one to use."""
    seed: int | None = Field(default=None, ge=0)
    """Seed sent to models that take one (not guaranteed to repeat a clip)."""
    resolution: str | None = Field(default=None, min_length=1)
    """Resolution tier (e.g. 480p, 720p); default: the lowest the model lists."""
    aspect_ratio: str | None = Field(default=None, pattern=r"^\d+(\.\d+)?:\d+(\.\d+)?$")
    """Aspect ratio sent (e.g. 9:16); default: the model's nearest to the video's format."""
    line: bool = True
    """Add the beat's text to the prompt as what is said (or narrated); false: leave it out."""
    place: bool = True
    """Show the picked take in the film over the beat (vidgen's overlays and captions on top); false: make takes but keep vidgen's own picture."""
    fit: Literal["cover", "contain"] = "cover"
    """How a take fills the frame: cover (scaled to fill, the overhang cut off) or contain (all of it, black bars)."""
    crossfade: float | None = Field(default=None, ge=0, le=2)
    """Seconds the take fades in and out over vidgen's picture at the beat's edges; default videogen.crossfade (0.25)."""
    sound: SoundChoice | None = None
    """mix: vidgen's voice and music (the model is asked for no sound); model: the model makes the clip's own sound and vidgen keeps it (play it with a video_clip scene; a placed take still plays vidgen's mix). Default: videogen.models.<model>.sound, then videogen.sound, then mix."""
    paint_first_frame: PaintFirstFrame | None = None
    """How `vidgen generate frames` paints this shot's starting picture from the first frame of the beat's 3D render and reference pictures; use it with first_frame: painted, or give first_frame: the painted file the command names."""
    first_frame_in: FirstFrameIn | None = None
    """frame: the first_frame: picture goes in as a first frame image; guide: it is spliced into the start of the guide video and no frame image is sent (for models that take a first frame or references, never both; needs guide: and first_frame:). Default: videogen.models.<model>.first_frame_in, then videogen.first_frame_in, then frame."""
    sheet: str | None = Field(default=None, min_length=1)
    """A stylesheet picture file (relative to the project) the video model follows together with the guide, e.g. sheets/glider.png: its panels show how things look (made by an image model); the clip follows the guide's shapes and motion and the sheet's look. With no guide (guide: false, the default) the clip follows the first_frame: picture, the sheet and the prompt; such a shot needs both first_frame: and a sheet. vidgen's ComfyUI workflow ltx-2.3-union-control only (videogen.provider: comfyui; ComfyUI started with --disable-comfy-compiler); the picture must have the clip's aspect ratio (it is scaled to the clip's size, never cropped). Needs sheet_prompt:."""
    sheet_prompt: str | None = Field(default=None, min_length=1)
    """With sheet: what each panel of the sheet shows, e.g. "top left, a grey jet glider seen from behind...; bottom right, a rough open sea"; the prompt starts with "Reference sheet: <this>. Generated video: " before the shot's own text."""
    subjects: list[Identifier] | None = Field(default=None, min_length=1)
    """Names from subjects: whose panels vidgen composes into this shot's sheet (at the clip's size, black background, a grid of at most 4 panels) and whose views' texts make its sheet_prompt; the panels come from `vidgen generate subjects`. Instead of sheet:; ltx-2.3-union-control only."""
    sheet_background: str | None = Field(default=None, min_length=1)
    """With subjects: what the sheet's panels sit on: black, location (the shot's location panel, blurred, a little brighter and tinted with its own average colour, filling the sheet: an indoor, lamp- or candle-lit scene stays lit instead of turning dark), a colour "#rrggbb" or a picture file (relative to the project). Default videogen.sheet_background (black)."""
    size: str | None = Field(default=None, pattern=r"^\d+x\d+$")
    """WIDTHxHEIGHT of the clip a ComfyUI workflow makes (multiples of 64, e.g. 768x448); the guide and the restyled first frame are made at it too. Default: the workflow's size for the aspect ratio (16:9: 960x512). Not with resolution:."""
    duration: int | None = Field(default=None, ge=1)
    """Seconds of the clip a ComfyUI workflow makes, instead of the beat part's length rounded up to a length it makes (at most 121 frames of 8k+1: 1-5 s at 24 fps, 1 s = 25 frames, 5 s = 121; 2, 4, 6, 8 or 10 s at fps: 12, 8 s = 97 frames); a shorter clip uses the start of the part's guide, a longer one holds the guide's last frame."""
    fps: int | None = None
    """Frames a second a ComfyUI workflow generates the clip at: 24 (the default) or 12 (half the frames for the same length, so up to 10 s in one clip at the cost of a 5 s one; the guide is fitted at 12 fps and the clip is doubled to 24 fps by RIFE in the same ComfyUI job, so each tick or sudden step is spread over 2 frames)."""
    continue_frames: int | None = None
    """With first_frame: last_of:<shot> on a no-guide ltx-2.3-union-control shot: start from the last 9 (recommended) or 17 frames of that shot's take instead of its last frame, so the clip keeps that take's speed and camera move; the take is that many frames longer (frames 0 to N-1 repeat them). place: false; cut the pair in a film.yaml (`vidgen guide outputs`)."""

    @field_validator("guide", mode="before")
    @classmethod
    def _guide_word(cls, v: Any) -> Any:
        if isinstance(v, str) and v not in GUIDE_CHOICES and v.strip().lower() not in _BOOL_WORDS:
            close = difflib.get_close_matches(v.lower(), GUIDE_CHOICES, n=1)
            hint = f" (did you mean {close[0]}?)" if close else ""
            raise ValueError(f"{v!r} is not true, false, {', '.join(GUIDE_CHOICES)}{hint}; final is the finished render, canny its edges; depth, outline and mask are guide passes of a 3d scene")
        return v

    @property
    def guide_source(self) -> str | None:
        """What goes in as the guide video: ``render`` (``guide: true``), ``depth``, ``outline``,
        ``mask``, or ``None`` (no guide)."""
        if self.guide is False:
            return None
        return "render" if self.guide is True else self.guide

    @model_validator(mode="after")
    def _check_shot(self) -> GeneratedShot:
        if not _known_model_id(self.model):
            raise ValueError(
                f"OpenRouter model ids look like author/name (e.g. bytedance/seedance-2.0-fast), not {self.model!r}; "
                "vidgen's ComfyUI workflows: ltx-2.3-union-control"
            )
        if self.kind == "talking" and self.audio in ("none", "mix"):
            raise ValueError("a talking shot is lip-synced to the beat's voice alone: leave audio out (or audio: beat), or make it an action shot")
        if self.first_frame is not None and self.first_frame.startswith(LAST_OF_PREFIX) and self.last_of_shot is None:
            raise ValueError(f"first_frame: {LAST_OF_PREFIX} needs a shot id, e.g. {LAST_OF_PREFIX}intro_b1")
        if self.canny is not None and self.guide_source != "canny":
            raise ValueError("canny: sets how the guide: canny edge video is made; this shot has no guide: canny")
        if self.first_frame_prompt is not None and self.first_frame not in (RESTYLED_FIRST_FRAME, DRAWN_FIRST_FRAME, "none"):
            raise ValueError(f"first_frame_prompt: is the edit instruction of first_frame: {RESTYLED_FIRST_FRAME} or the words of first_frame: {DRAWN_FIRST_FRAME}; this shot has first_frame: {self.first_frame or 'its default'}")
        if self.first_frame == DRAWN_FIRST_FRAME and self.first_frame_prompt is None:
            raise ValueError(f"first_frame: {DRAWN_FIRST_FRAME} needs first_frame_prompt: the words the image model draws the starting picture from")
        if self.first_frame_seed is not None and self.first_frame != DRAWN_FIRST_FRAME:
            raise ValueError(f"first_frame_seed: is the seed of first_frame: {DRAWN_FIRST_FRAME}; this shot has first_frame: {self.first_frame or 'its default'}")
        if self.first_frame == PAINTED_FIRST_FRAME and self.paint_first_frame is None:
            raise ValueError("first_frame: painted needs paint_first_frame: {prompt: ...} on the shot (what `vidgen generate frames` paints)")
        if self.paint_first_frame is not None and "/" not in self.paint_first_frame.model.strip("/"):
            raise ValueError(f"paint_first_frame.model: OpenRouter model ids look like author/name (e.g. {DEFAULT_PAINT_MODEL}), not {self.paint_first_frame.model!r}")
        self._check_workflow_keys()
        return self

    def _check_workflow_keys(self) -> None:
        """The keys of vidgen's ComfyUI workflows only: sheet, sheet_prompt, size, duration, fps."""
        from vidgen.videogen.comfyui import WORKFLOWS, find_workflow

        workflow = find_workflow(self.model)
        if self.subjects is not None and self.sheet is not None:
            raise ValueError("give subjects: (vidgen composes the sheet from their panels) or sheet: (your own picture), not both")
        if self.sheet_prompt is not None and self.subjects is not None:
            raise ValueError("sheet_prompt: is built from the subjects' views (their text:) on a shot with subjects:; leave it out")
        if self.sheet_prompt is not None and self.sheet is None:
            raise ValueError("sheet_prompt: describes the panels of a sheet: picture; this shot has no sheet:")
        if self.sheet is not None and self.sheet_prompt is None:
            raise ValueError('sheet: needs sheet_prompt: what each panel shows, e.g. "top left, the glider from behind; bottom right, the sea"')
        if self.sheet_background is not None and self.subjects is None:
            raise ValueError("sheet_background: is the background of the sheet vidgen composes from subjects:; this shot has no subjects:")
        for key in ("sheet", "subjects"):
            if getattr(self, key) is not None and (workflow is None or not workflow.takes_sheet):
                takers = ", ".join(w.id for w in WORKFLOWS.values() if w.takes_sheet)
                raise ValueError(f"{key}: is given to vidgen's ComfyUI workflow {takers} (videogen.provider: comfyui), not to {self.model}")
        for key in ("size", "duration", "fps"):
            if getattr(self, key) is not None and workflow is None:
                raise ValueError(f"{key}: is for vidgen's ComfyUI workflows (ltx-2.3-union-control), not {self.model}")
        if self.size is not None and workflow is not None:
            if self.resolution is not None:
                raise ValueError("give size: (WIDTHxHEIGHT) or resolution:, not both")
            width, height = (int(n) for n in self.size.split("x"))
            if width % workflow.size_step or height % workflow.size_step or not width or not height:
                raise ValueError(f"size: {self.size}: {workflow.id} needs width and height in multiples of {workflow.size_step} (e.g. 768x448, 960x512)")
        if workflow is not None and (wrong := workflow.fps_problem(self.fps)) is not None:
            raise ValueError(f"fps: {wrong}")
        if workflow is not None and (wrong := workflow.duration_problem(self.duration, self.fps)) is not None:
            raise ValueError(f"duration: {wrong}")
        if self.continue_frames is not None:
            self._check_continue_frames(workflow)

    def _check_continue_frames(self, workflow: Any) -> None:
        """``continue_frames:``: 9 or 17, on a no-guide workflow shot with ``last_of:``, ``place: false``, 24 fps, within the frame limit."""
        from vidgen.videogen.comfyui import CONTINUE_FRAMES

        n = self.continue_frames
        if n not in CONTINUE_FRAMES:
            raise ValueError(f"continue_frames: {' or '.join(map(str, CONTINUE_FRAMES))} (frame counts 8k+1 that were measured; 9 is recommended), not {n}")
        if self.last_of_shot is None:
            raise ValueError(f"continue_frames: continues the take of the shot named by first_frame: {LAST_OF_PREFIX}<shot>; this shot has first_frame: {self.first_frame or 'its default'}")
        if workflow is None or not workflow.takes_sheet:
            raise ValueError(f"continue_frames: is for vidgen's ComfyUI workflow ltx-2.3-union-control with no guide, not {self.model}")
        if self.guide_source is not None:
            raise ValueError(f"continue_frames: is for a no-guide shot (the frames take the guide's place at the start); this shot has guide: {self.guide}")
        if self.fps not in (None, workflow.fps):
            raise ValueError(f"continue_frames: needs the clip made at {workflow.fps} fps (the frames are the take's own), not fps: {self.fps}")
        if self.place:
            raise ValueError(f"continue_frames: the take's first {n} frames repeat the previous take: set place: false and join the two in a film.yaml (`vidgen guide outputs`)")
        if self.duration is not None and (wrong := workflow.continued_problem(workflow.frames(self.duration), n)) is not None:
            raise ValueError(f"continue_frames: {wrong}")

    @property
    def wants_audio(self) -> bool:
        """Whether an audio reference goes in (:attr:`audio_source` is not ``none``)."""
        return self.audio_source != "none"

    @property
    def audio_source(self) -> str:
        """What goes in as the audio reference: ``beat`` (the beat's voice; by default for talking
        shots), ``mix`` (the film's sound over the shot) or ``none``."""
        return self.audio or ("beat" if self.kind == "talking" else "none")

    @property
    def canny_settings(self) -> CannyGuide:
        """The ``canny:`` settings (the defaults when not given)."""
        return self.canny or CannyGuide()

    @property
    def first_frame_source(self) -> str:
        """``sheet``, ``render``, ``restyled``, ``drawn``, ``none``, ``painted`` or a picture file (``first_frame`` or the kind's default)."""
        return self.first_frame or ("sheet" if self.kind == "talking" else "none")

    @property
    def last_of_shot(self) -> str | None:
        """The shot named by ``first_frame: last_of:<id>``, else ``None``."""
        if self.first_frame is None or not self.first_frame.startswith(LAST_OF_PREFIX):
            return None
        return self.first_frame.removeprefix(LAST_OF_PREFIX).strip() or None


class BeatConfig(_Strict):
    """One narrated sentence/paragraph. ``id`` is filled in by :class:`SceneConfig` if omitted.
    ``text`` is what is spoken and shown: the voice sound markers (``[laugh]``,
    :mod:`vidgen.voicesounds`) are taken out of it here and kept in :attr:`voice_sounds`, then
    the ``*word*`` emphasis marks (:func:`strip_emphasis`), kept in :attr:`marked_text` for
    automatic directing."""

    id: Identifier
    """Unique in the whole video (names audio/<id>.mp3); default <scene id>_b<n> (1-based)."""
    text: str = Field(min_length=1)
    """What the narrator says; also the subtitle. *word* stresses a word (its speaker gestures on it with auto_direct); the asterisks are not spoken or shown. [gasp] [hmm] [laugh] [sigh] [giggle] [groan] are voice sounds at that point (not shown)."""

    _marked_text: str | None = PrivateAttr(default=None)
    _voice_sounds: tuple[VoiceSound, ...] = PrivateAttr(default=())

    @model_validator(mode="after")
    def _take_out_marks(self) -> BeatConfig:
        text, self._voice_sounds = take_out_sounds(self.text)
        if not text.strip():
            raise ValueError("text: has only voice sounds; a beat needs words to say besides [gasp], [laugh]...")
        plain = strip_emphasis(text)
        if plain != text:
            self._marked_text = text
        self.text = plain
        return self

    @property
    def marked_text(self) -> str:
        """The text with its ``*word*`` emphasis marks (voice sound markers taken out: the same
        words as :attr:`text`)."""
        return self._marked_text or self.text

    @property
    def voice_sounds(self) -> tuple[VoiceSound, ...]:
        """The voice sounds of the text, each after its number of words of :attr:`text`."""
        return self._voice_sounds
    actions: list[ActionConfig] = Field(default_factory=list)
    """Per-beat actions on the scene's targets (reveal, dim, highlight, ...), run during this beat."""
    reveals: int | None = Field(default=None, strict=True, ge=0, le=50)
    """How many reveal steps (items, rows, bars...) of the scene this beat shows: 0 for an intro sentence before the first item; beats without it share the other steps, one per beat."""
    voice: Identifier | None = None
    """Who says this beat: a name from voices (or default: the base voice); default the scene's voice."""
    sting: StingSetting | None = None
    """A short music sting on this beat: reveal, comic or sad, or {kind, at: start | end, gain}; ducked under the narration; played by the composed music's instruments under compose: music."""
    music_pause: bool | None = None
    """Composed music that follows the video: true pauses the music just before this beat (a punchline) until the next bar line after it; false stops the automatic pause (before a card scene, before a short last line)."""
    auto_direct: AutoDirectSetting | None = None
    """On a stage scene: automatic looks and reactions for this beat (true, false or {looks, reactions, gestures, closeups, effects}); default: the scene's, else the video's."""
    shot: ShotConfig | None = Field(default=None, json_schema_extra=_shot_words_schema)
    """On a stage scene: the camera's framing for this beat (wide, two_shot, medium KIT, over_shoulder KIT [NEAR], closeup KIT, or {kind, of, move, run_time}); a cut as the beat starts, back to the view before at the next beat without one."""
    overlap: float | None = Field(default=None, ge=0)
    """Seconds this beat starts before the previous beat's speech ends: both lines are heard (the earlier a little lower) and both mouths move; not on a scene's first beat."""
    interrupt: bool = False
    """This beat cuts the previous beat's line where it starts (a short fade; its mouth stops); starts overlap seconds (default 0.5) before that line's speech ends, or at its start:; not on a scene's first beat."""
    start: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    """Seconds from the scene's start at which this beat starts, instead of after the line before: the time between is silence, or both lines are heard (with interrupt: true the line before is cut there); on a scene's first beat, the time before any line. Not with overlap, nor after a beat with pause."""
    pause: float | None = Field(default=None, ge=0, le=60)
    """Seconds of silence after this beat's line, instead of narration.pad (or, in an audio-only render, the pacing gap); an item `- pause: 1.5` of a beats list adds it to the beat before."""
    pan: PanSetting | PanMove | None = None
    """Where this line sounds in stereo: -1 (left) to 1 (right), far_left, left, centre, right, far_right, or {from, to}: a move across the line (a speaker walking); default the voice's pan."""
    emotion: EmotionSetting | None = None
    """How the line feels: excited, happy, sad, angry, worried, scared, surprised, calm, doubtful, sleepy, whisper, shout or neutral, or {like, speed, pitch, gain, pauses}; Kokoro changes speed, pitch, loudness and pauses; ElevenLabs uses an audio tag (eleven_v3) or voice settings, OpenRouter an instruction or the audio's speed, pitch and loudness; default the voice's emotion."""
    cite: list[PositiveInt | Identifier] = Field(default_factory=list)
    """References of the scene this beat cites (their ids, or 1-based places in the scene's references): while it plays, the on-screen citation shows their numbers; default: the scene's citation shows all its references."""
    ambience: AmbienceChange | list[AmbienceChange] | None = None
    """Ambience beds that start or stop during this beat: {start: rain, at: "@rain"}, {stop: hum, at: end, fade: 3} or a list; at is a fraction of the line, a word it says or end; the scene's ambience: is what plays before."""
    motif: MotifSetting | None = None
    """A theme heard briefly on this beat (score.themes): its name, or {theme, at: start | end | "@word" | fraction, length, fade_in, fade_out, gain, dip, variation}; the scene's theme dips under it."""
    generated_shot: GeneratedShot | None = None
    """This beat shown by a generated video clip {kind: talking | action | establishing, model, prompt, setting, characters, refs, audio, guide, first_frame, seed, resolution, aspect_ratio, line}; `vidgen generate plan` lists the shots and their cost."""

    @property
    def ambience_changes(self) -> list[AmbienceChange]:
        """``ambience`` as a list."""
        return [] if self.ambience is None else [self.ambience] if isinstance(self.ambience, AmbienceChange) else list(self.ambience)

    @model_validator(mode="after")
    def _check_ambience_words(self) -> BeatConfig:
        """An ambience change, a sting or a motif at a word: the beat must say it."""
        from vidgen.word_anchors import find_words

        timed = [("ambience", change.at) for change in self.ambience_changes]
        if self.sting is not None and self.sting.at is not None:
            timed.append(("sting", self.sting.at))
        if self.motif is not None:
            timed.append(("motif", self.motif.at))
        for key, at in timed:
            if isinstance(at, str) and is_word_anchor(at):
                try:
                    find_words(parse_word_anchor(at), timing_units(self.text), self.id)
                except ValueError as exc:
                    raise ValueError(f"{key} at {at!r}: {exc}") from None
        return self

    @model_validator(mode="after")
    def _check_interrupt(self) -> BeatConfig:
        if self.interrupt and self.overlap == 0:
            raise ValueError("interrupt: true with overlap: 0 cuts nothing; give the seconds it starts before the line ends (or leave overlap out: 0.5)")
        if self.start is not None and self.overlap is not None:
            raise ValueError("start with overlap: both say when this beat starts; remove one")
        return self

    @model_validator(mode="after")
    def _time_word_anchors(self) -> BeatConfig:
        """Actions at a spoken word (``at: "@gradient"``): the beat must say it; ``at`` becomes
        its estimated fraction (the video's language and speech rate, then the beat's audio,
        refine it)."""
        if any(act.anchor is not None for act in self.actions):
            time_beat_anchors(self, None, self.estimated_duration(DEFAULT_WORDS_PER_SECOND))
        return self

    def estimated_duration(self, words_per_second: float) -> float:
        """Speech duration estimated from the word count (:func:`vidgen.text_units.estimated_words`; no padding)."""
        return estimated_words(self.text) / words_per_second


class TermConfig(_Strict):
    """A concept of ``terms:`` with more than a colour."""

    color: ColorRef
    """The concept's colour: a theme colour token (accent, primary...) or hex."""
    tex: str | list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    """TeX parts of equations that stand for the concept (e.g. 'L' or '\\nabla L'), coloured in equation and equation_derivation scenes; each whole TeX tokens with balanced braces."""

    @field_validator("tex")
    @classmethod
    def _balanced(cls, value: str | list[str]) -> str | list[str]:
        for part in [value] if isinstance(value, str) else value:
            if not part.strip():
                raise ValueError("a TeX part cannot be empty")
            depth = 0
            for char in part:
                depth += 1 if char == "{" else -1 if char == "}" else 0
                if depth < 0:
                    break
            if depth != 0:
                raise ValueError(f"the braces of {part!r} do not balance")
        return value

    def tex_parts(self) -> list[str]:
        """``tex`` as a list."""
        return [self.tex] if isinstance(self.tex, str) else list(self.tex)


#: A ``terms:`` value: a colour (theme token or hex), or {color, tex}.
TermSetting = ColorRef | TermConfig


def _is_pause_item(item: Any) -> bool:
    return isinstance(item, dict) and set(item) == {"pause"}


def merge_pause_items(beats: list[Any]) -> list[Any]:
    """A raw beats list with every ``{pause: S}`` item added to the ``pause`` of the beat before
    it. ``ValueError`` for a pause before the first beat."""
    if not any(_is_pause_item(b) for b in beats):
        return beats
    merged: list[Any] = []
    for n, item in enumerate(beats):
        if not _is_pause_item(item):
            merged.append(item)
            continue
        seconds = item["pause"]
        if not merged or not isinstance(merged[-1], dict):
            raise ValueError(
                f"beats[{n}]: a pause item adds silence after the beat before it, and there is none; "
                "start with silence in a silent scene (beats: [], duration: S) or a `- pause: S` section"
            )
        before = merged[-1].get("pause")
        numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (seconds, before or 0))
        merged[-1] = {**merged[-1], "pause": (before or 0) + seconds if numbers else seconds}
    return merged


def merge_scene_pauses(data: Any) -> Any:
    """A raw config with :func:`merge_pause_items` applied to every scene's beats, so that code
    numbering raw beats counts only real beats. ``data`` itself is not changed. A scene whose
    pauses cannot be merged stays as it is: :class:`SceneConfig` reports it."""
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        return data
    return {**data, "scenes": [_with_pauses_merged(scene) for scene in data["scenes"]]}


def _with_pauses_merged(scene: Any) -> Any:
    beats = scene.get("beats") if isinstance(scene, dict) else None
    # An empty beat (an error) would become a pause item itself, which a second merge would swallow.
    if not isinstance(beats, list) or {} in beats:
        return scene
    try:
        return {**scene, "beats": merge_pause_items(beats)}
    except ValueError:
        return scene


#: The key of a raw scene under which a cut (:func:`vidgen.cuts.apply_cut`) puts its :class:`CutPlaces`.
CUT_PLACES_KEY = "_cut_places"


@dataclass(frozen=True)
class CutPlaces:
    """Where the beats a cut keeps of a scene are in the full video: ``kept``, their 0-based places
    in the order shown, ``of`` the scene's beats there, ``reveals`` the ``reveals:`` of each of
    those (empty when none has one)."""

    kept: tuple[int, ...]
    of: int
    reveals: tuple[int | None, ...] = ()


class SceneConfig(_Strict):
    """A scene: a registered scene ``type`` plus its params and narrated beats.

    A scene normally has at least one beat. A *silent* scene has ``beats: []`` (or no ``beats``
    key) and must then give ``duration`` in seconds. A narrated scene lasts as long as its audio,
    or its ``duration`` when it gives one: its last beat waits until then.
    """

    id: Identifier
    """Scene id (letters, digits, _), unique."""
    type: Identifier
    """Scene type: a built-in or project extension type (`vidgen list-scenes`)."""
    params: dict[str, Any] = Field(default_factory=dict)
    """Parameters of the scene type."""
    beats: list[BeatConfig] = Field(default_factory=list)
    """Narrated beats in order; each animation lasts as long as its audio plus narration.pad."""
    duration: PositiveFloat | None = None
    """Seconds the whole scene lasts, its fade-out included; required on a silent scene (no beats). With beats: the last one waits until then (default: its audio plus narration.pad)."""
    lint_ignore: list[RuleName | Literal["all"] | LintIgnore] = Field(default_factory=list)
    """`vidgen lint` findings to skip in this scene: rule names, or {rule, object, beat} filters."""
    overlays: SceneOverlays = True
    """Video overlays on this scene: false for none, or per overlay id false / option overrides (with type: an overlay of this scene only)."""
    chapter: Annotated[str, Field(min_length=1)] | ChapterConfig | None = None
    """A new chapter starts at this scene: its title, or {title, number}; a `chapter` scene starts one by itself (this then renames it in chapter lists)."""
    voice: Identifier | None = None
    """Voice of this scene's beats: a name from voices (or default: the base voice); a beat's own voice wins."""
    sfx: list[SfxEntry] = Field(default_factory=list)
    """Sound effects at seconds from the scene's start ({sound, at, gain, pan, align, params}, or a sound name); for silent scenes too."""
    room: RoomSetting | None = None
    """The room this scene's voices sound in: small_office, corridor, hall, outdoors, car, phone, none, or {use, amount, narrator}; default audio.room."""
    ambience: AmbienceSetting | None = None
    """Sound beds under this scene: rain, fire, birdsong, city, room_tone, crickets, hum, alarm, crowd, a list, or {beds, gain, width}; they cross-fade into the next scene's (audio.ambience_crossfade); false or none: no bed (a stage's own foley beds still play)."""
    music: bool | SceneMusic = Field(default=True, json_schema_extra=_mood_name_schema)
    """Background music during this scene: false for none (it fades out before the scene and back in after it; a theme stops), or {volume: dB} to change its level here; under composed music also {mood, key, tempo, instruments, seed} from this scene's first bar; a theme's name (music: tension) or {theme, variation, volume}: that theme plays from here on (score:)."""
    transition: TransitionSetting | None = None
    """How the video passes into this scene from the one before: cut, crossfade, fade_color, push, wipe, iris_out, iris_in or {type, duration, color, direction, soft, character, at}; default the video's transition."""
    carry: CarrySetting = Field(default_factory=list)
    """Objects of the scene before that this scene starts with, where they were (a match cut): its target names, or 'NAME -> NAME' to move one into a target of this scene (default: the target of the same name)."""
    set: Identifier | None = None
    """A stage scene's set: a name from sets:, or a built-in set (city_street, park, beach, forest, snowy_hills; rooms: classroom, kitchen, shop, living_room, bedroom), whose params (background, layers, props, marks, light...) this scene starts from; its own params win."""
    terms: bool = True
    """false: this scene draws the video's terms (one colour per concept) in their usual colours."""
    host: SceneHost | None = None
    """The cartoon host beside this scene's content: false for none, a character name, or {character, side, size, place, floor, facing, speaks, pose, expression, auto_direct} changing the video's host here; default the video's host."""
    backdrop: SceneBackdrop | None = None
    """The picture or clip behind this scene's content: false for none, a file, or {path, shade, blur, focus, start, motion} changing the video's backdrop here; default the video's backdrop."""
    references: list[ReferenceConfig] = Field(default_factory=list, max_length=12)
    """Sources of what the scene shows ({label, doi | pmid | isbn | url, id}): numbered across the video, shown as small citations (the video's citations:) and listed in the description; never invent one."""
    figure_credit: FigureCreditConfig | None = None
    """Who made a real image the scene shows (a micrograph, a structure): its text, or {text, license, doi | pmid | isbn | url}; shown with the citations and in the description."""
    _cut_places: CutPlaces | None = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def _take_cut_places(cls, data: Any, handler: ModelWrapValidatorHandler[SceneConfig]) -> SceneConfig:
        """Take out the places a cut put on the raw scene; written in YAML, the key stays an unknown one."""
        places = data.get(CUT_PLACES_KEY) if isinstance(data, dict) else None
        if not isinstance(places, CutPlaces):
            return handler(data)
        scene = handler({key: value for key, value in data.items() if key != CUT_PLACES_KEY})
        scene._cut_places = places
        return scene

    @model_validator(mode="after")
    def _check_references(self) -> SceneConfig:
        ids = [r.id for r in self.references if r.id]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            raise ValueError(f"references: id '{twice[0]}' is used twice in scene '{self.id}'")
        for j, beat in enumerate(self.beats):
            if beat.cite and not self.references:
                raise ValueError(f"beats[{j}] cite: scene '{self.id}' has no references to cite (add references: [{{label, doi}}])")
            for cite in beat.cite:
                cite_index(self, cite)
        for j, beat in enumerate(self.beats):
            guide = beat.generated_shot.guide_source if beat.generated_shot is not None else None
            if not scene_draws_guide(self.type, guide):
                raise ValueError(
                    f"beats[{j}].generated_shot.guide: {guide} is a guide pass of a 3d scene, but scene '{self.id}' is a "
                    f"{self.type} scene; use guide: true (its draft render), final (its finished render) or, on a web or space "
                    "scene, depth; or make the scene type: 3d"
                )
        return self

    @model_validator(mode="before")
    @classmethod
    def _default_beat_ids(cls, data: Any) -> Any:
        """Give beats without an ``id`` the id ``f"{scene_id}_b{n}"`` (1-based), after adding each
        ``{pause: S}`` item to the beat before it (:func:`merge_pause_items`)."""
        if not isinstance(data, dict):
            return data
        scene_id = data.get("id")
        beats = data.get("beats")
        if not isinstance(scene_id, str) or not isinstance(beats, list):
            return data
        beats = merge_pause_items(beats)
        filled = []
        for n, beat in enumerate(beats, start=1):
            if isinstance(beat, dict) and beat.get("id") is None:
                beat = {**beat, "id": f"{scene_id}_b{n}"}
            filled.append(beat)
        return {**data, "beats": filled}

    @model_validator(mode="after")
    def _check_duration(self) -> SceneConfig:
        if not self.beats and self.duration is None:
            raise ValueError("a scene without beats (silent scene) needs a 'duration' in seconds")
        beat_ids = {beat.id for beat in self.beats}
        order = [beat.id for beat in self.beats]
        if self.beats and (self.beats[0].overlap is not None or self.beats[0].interrupt):
            key = "overlap" if self.beats[0].overlap is not None else "interrupt"
            raise ValueError(f"beats[0] {key}: the first beat of scene '{self.id}' has no beat before it to overlap or interrupt (a scene's lines overlap only within the scene)")
        self._check_starts()
        for j, beat in enumerate(self.beats):
            for action in beat.actions:
                if action.until is not None and action.until not in order[j + 1 :]:
                    raise ValueError(
                        f"beats[{j}] action '{action.describe()}': until '{action.until}' is not a later beat of "
                        f"scene '{self.id}' (later beats: {', '.join(order[j + 1:]) or 'none'})"
                    )
        for k, cue in enumerate(self.sfx):
            if self.duration is not None and cue.at >= self.duration:
                raise ValueError(f"sfx[{k}]: at {cue.at:g} s is not within the scene's duration ({self.duration:g} s)")
        for entry in self.lint_ignore:
            if isinstance(entry, LintIgnore) and entry.beat is not None and entry.beat not in beat_ids:
                raise ValueError(f"lint_ignore: scene '{self.id}' has no beat '{entry.beat}'")
        return self

    def _check_starts(self) -> None:
        """Each beat's ``start``, and the ``duration`` after the last, against the ``pause`` and the ``start``
        of the beats before it."""
        from vidgen.overlap import MIN_WINDOW

        known, known_at = 0, self.beats[0].start or 0.0 if self.beats else 0.0
        for j, beat in enumerate(self.beats):
            if j == 0 or beat.start is None:
                continue
            before = self.beats[j - 1]
            if before.pause is not None:
                raise ValueError(f"beats[{j}] start: '{beat.id}' starts at a second of the scene, so the pause of '{before.id}' says nothing; remove one of them")
            if beat.start < known_at + MIN_WINDOW * (j - known) - 1e-9:
                raise ValueError(f"beats[{j}] start: {beat.start:g} is too early: '{self.beats[known].id}' starts at {known_at:g} s "
                                 f"and every beat after it at least {MIN_WINDOW:g} s after the one before")
            known, known_at = j, beat.start
        if self.duration is None or not self.beats:
            return
        last = self.beats[-1]
        if last.pause is not None:
            raise ValueError(f"beats[{len(self.beats) - 1}] pause: '{last.id}' is the last beat of a scene with duration: {self.duration:g} and waits until then, "
                             "so its pause says nothing; remove one of them")
        if self.duration < known_at + MIN_WINDOW * (len(self.beats) - known) - 1e-9:
            raise ValueError(f"duration: {self.duration:g} is too short: '{self.beats[known].id}' starts at {known_at:g} s "
                             f"and every beat lasts at least {MIN_WINDOW:g} s")

    def lint_ignores(self) -> list[LintIgnore]:
        """``lint_ignore`` with plain rule names turned into :class:`LintIgnore` entries."""
        return [LintIgnore(rule=e) if isinstance(e, str) else e for e in self.lint_ignore]

    @property
    def silent(self) -> bool:
        """True if the scene has no narrated beats."""
        return not self.beats

    @property
    def cut_places(self) -> CutPlaces | None:
        """The places of the beats a cut keeps; ``None`` when the scene has all its beats in order,
        or when the cut fits the params to the beats it keeps."""
        return self._cut_places

    @property
    def full_beats(self) -> int:
        """How many beats the scene has in the full video (:attr:`cut_places`), else its beats."""
        return len(self.beats) if self._cut_places is None else self._cut_places.of

    @property
    def last_full_beat(self) -> BeatConfig | None:
        """The beat that is the scene's last in the full video (a ``quiz`` answers in it); ``None``
        when a cut leaves it out."""
        kept = range(len(self.beats)) if self._cut_places is None else self._cut_places.kept
        return next((beat for beat, place in zip(self.beats, kept) if place == self.full_beats - 1), None)

    @property
    def full_reveals(self) -> tuple[int | None, ...] | None:
        """The ``reveals:`` of each of the :attr:`full_beats` (a kept beat's as the cut gives it);
        ``None`` when no beat has one."""
        places = self._cut_places
        counts = [beat.reveals for beat in self.beats]
        if places is not None:
            own, counts = counts, list(places.reveals or (None,) * places.of)
            for place, count in zip(places.kept, own):
                counts[place] = count
        return tuple(counts) if any(count is not None for count in counts) else None


class CutBeatRange(_Strict):
    """A run of a scene's beats in a cut (``{from, to}``, both included)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: Identifier | None = Field(default=None, alias="from")
    """The first beat kept (default: the scene's first)."""
    to: Identifier | None = None
    """The last beat kept (default: the scene's last)."""


class CutScene(BaseModel):
    """A scene of a cut: ``{scene, beats, ...}``; any other key (``params``,
    ``set``, ``id``, ``transition``, ``music``, ``overlays``...) changes the scene in this cut."""

    model_config = ConfigDict(extra="allow", use_attribute_docstrings=True)

    scene: Identifier
    """The id of a scene of the video."""
    beats: list[Identifier] | CutBeatRange | None = None
    """The beats kept: a list of beat ids (in the order shown) or {from, to}; default: all."""


class CutEndCard(_Strict):
    """The card a cut ends on."""

    text: str = Field(min_length=1)
    """The line under the title, e.g. "Full story on the channel"."""
    title: str | None = Field(default=None, min_length=1)
    """The card's title; default the video's title."""
    seconds: float = Field(3.0, gt=0, le=30)
    """How long the card shows."""
    type: Literal["end_card", "card"] = "end_card"
    """The scene type: end_card (title and line) or card (a cartoon title card: title as text, line as subtitle)."""
    id: Identifier = "cut_end"
    """The scene's id."""
    params: dict[str, Any] = Field(default_factory=dict)
    """More params of the scene (colours, style...)."""
    transition: Any = None
    """The transition into the card (default the video's)."""


class CutConfig(_Strict):
    """``cut:``: a shorter video made of chosen scenes and beats of this one —
    usually set in a variant, one variant per cut (Shorts, teasers)."""

    scenes: list[Identifier | CutScene] = Field(min_length=1)
    """The scenes shown, in order: a scene id, or {scene, beats, ...changes}; a scene may come twice with another id."""
    beats: dict[Identifier, dict[str, Any]] = Field(default_factory=dict)
    """Changes to beats of the cut by beat id (shot, actions, emotion...): mappings merge, lists replace."""
    hook: str | dict[str, Any] | None = None
    """A big caption over the first seconds (the hook overlay): its text, or {text, seconds, position, ...}."""
    end_card: str | CutEndCard | None = None
    """A card at the end: its line (title: the video's title), or {text, title, seconds, type, id, params, transition}."""


class ShortsConfig(_Strict):
    """``shorts:``: the video is a vertical Short: the parts of the frame the
    phone app covers with its own buttons and text, and the longest it may be."""

    max_seconds: float = Field(60.0, gt=0)
    """The longest the video may be (lint shorts_length, vidgen validate)."""
    bottom: float = Field(0.2, ge=0, lt=0.5)
    """Share of the frame's height at the bottom covered by the app (title, channel, description)."""
    right: float = Field(0.15, ge=0, lt=0.5)
    """Share of the frame's width at the right covered by the app (like, comment, share buttons)."""
    top: float = Field(0.0, ge=0, lt=0.5)
    """Share of the frame's height at the top to keep clear (a search or menu bar)."""
    left: float = Field(0.0, ge=0, lt=0.5)
    """Share of the frame's width at the left to keep clear."""


class LengthLimits(NamedTuple):
    """The shortest and longest the video should be, in seconds (``None``: no such limit), and the
    ``target`` they come from."""

    target: float | None
    min: float | None
    max: float


#: A length in seconds; not ``true`` or ``"90"``.
_LengthSeconds = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]


class LengthConfig(_Strict):
    """``length:`` as a mapping: a ``target`` with its ``tolerance``, or only a ``max``."""

    target: _LengthSeconds | None = None
    """How long the video should be, in seconds."""
    tolerance: _LengthSeconds | None = None
    """How far from the target it may be, in seconds; default: 10 % of the target."""
    max: _LengthSeconds | None = None
    """The longest the video should be, in seconds (instead of a target)."""

    @model_validator(mode="after")
    def _one_goal(self) -> LengthConfig:
        if (self.target is None) == (self.max is None):
            raise ValueError("give either target or max (seconds)")
        if self.tolerance is not None:
            if self.target is None:
                raise ValueError("tolerance needs a target (with max, leave it out)")
            if self.tolerance >= self.target:
                raise ValueError(f"tolerance ({self.tolerance:g} s) must be smaller than target ({self.target:g} s)")
        return self

    @property
    def limits(self) -> LengthLimits:
        """The limits this sets."""
        if self.target is None:
            assert self.max is not None
            return LengthLimits(None, None, self.max)
        tolerance = self.target / 10 if self.tolerance is None else self.tolerance
        return LengthLimits(self.target, self.target - tolerance, self.target + tolerance)


class RenderConfig(_Strict):
    """How `vidgen render` keeps what it makes on the way to the video, and the quality or size of the final MP4."""

    intermediate: Literal["lossless", "compact"] = "lossless"
    """How the frames a web or 3d scene draws are kept until the scene plays them (build/.../web/, three_d/): lossless (FFV1, about 1 byte per pixel and frame for a detailed WebGL page: 26 MB per second at 720p30) or compact (H.264 4:4:4 at CRF 12 with a lossless alpha stream, about 4.6 times smaller; one more lossy step before the scene's own H.264, which loses far more); a lossless clip serves a compact render, not the other way round; `vidgen render --intermediate`."""
    keep_intermediates: bool = True
    """false: delete a web or 3d scene's frames clip once the scene's own clip is written, and every scene's after the join (the scene clips, records and the joined video stay); the next render of a changed scene draws its frames again; `vidgen render --clean-intermediates`."""
    crf: int | None = Field(default=None, ge=23, le=35)
    """Encode the pictures of the final MP4 once more when the scenes are joined, at this H.264 quality, 23 (good) to 35 (small, coarse): a smaller file whose size follows from the pictures. Try 25 when fine texture (grain, halftone) makes the file large; no scene is drawn again. Default: the scenes are copied as they are. Previews and drafts ignore it."""
    max_mb: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    """The largest size of the final MP4 in MB (1,000,000 bytes), e.g. an upload limit: a film that fits is left as it is, else its pictures are encoded in two passes to fit (the sound stays). With crf: that quality, or less where the limit needs it. Previews and drafts ignore it."""


def _case_clash(kind: str, first: str, second: str, first_place: str, second_place: str) -> str:
    """The message for two ids that name the same files where letter case is ignored."""
    return (
        f"{kind} ids '{first}' and '{second}' ({first_place} and {second_place}) differ only in letter case: "
        "Windows and macOS keep both in one file; rename one"
    )


class NumberMarksConfig(_Strict):
    """``number_marks:`` as a mapping: the marks of the numbers vidgen writes on screen."""

    decimal: str = Field(min_length=1, max_length=1)
    """The mark before the decimals: '.' or ','."""
    thousands: str = Field(max_length=1)
    """The mark between groups of three digits: ',', '.', ' ', "’" or '' for none."""

    @model_validator(mode="after")
    def _different(self) -> NumberMarksConfig:
        if self.decimal == self.thousands:
            raise ValueError(f"decimal and thousands are both {self.decimal!r}")
        if any(mark.isdigit() for mark in (self.decimal, self.thousands)):
            raise ValueError("decimal and thousands cannot be digits")
        return self


class VariableFile(_Strict):
    """A variable's value in a CSV file: the cell of one column in one row."""

    file: str = Field(min_length=1)
    """The CSV file (UTF-8; comma, semicolon or tab separated; its first row names the columns), relative to the project folder."""
    column: str
    """The column's header in the file."""
    where: dict[str, str | int | float] = Field(default_factory=dict)
    """Only the row with these values, by column: {Region: EU, Year: 2024}."""
    first: int | None = Field(default=None, ge=1)
    """Only the first N of these rows (1: the first)."""
    last: int | None = Field(default=None, ge=1)
    """Only the last N of these rows (1: the last)."""
    decimal: Literal[",", "."] | None = None
    """The decimal mark of the file's numbers; needed when the number can be read in two ways (1,234)."""


class _OrVariableFile:
    """Adds :class:`VariableFile` to the JSON Schema of a variable; its cell has replaced it when the config is validated."""

    @staticmethod
    def __get_pydantic_json_schema__(core_schema: Any, handler: GetJsonSchemaHandler) -> dict[str, Any]:
        schema = handler(core_schema)
        return {**schema, "anyOf": [*schema["anyOf"], handler(VariableFile.__pydantic_core_schema__)]}


#: Keys of older projects that do nothing any more: a config with one still loads, and `vidgen validate` says this of it.
OBSOLETE_KEYS: dict[str, str] = {"soundfont": "this setting does nothing now and can be deleted (all music plays through the Synthesizer)"}


class VideoConfig(_Strict):
    """The whole ``video.yaml``."""

    title: str = Field(min_length=1)
    """The video's title."""
    output: str | None = Field(default=None, pattern=r"^[^/\\:*?\"<>|]+$")
    """Base name of the output files (no path separators); default: the project folder name."""
    output_dir: str | None = Field(default=None, min_length=1)
    """Folder of the rendered MP4, SRT, chapter list and thumbnail: relative to the project folder, or absolute; default: output."""
    format: FormatConfig = Field(default_factory=FormatConfig)
    """Final render resolution and frame rate."""
    preview: PreviewConfig = Field(default_factory=PreviewConfig)
    """Resolution and frame rate of `vidgen render --preview`; unset keys follow the format: 480 pixels on the shorter side at its shape, 15 fps."""
    draft: DraftConfig | None = None
    """Resolution and frame rate of `vidgen render --draft` (fast drafts without decoration); default: 240 pixels on the shorter side at the format's shape, 8 fps."""
    render: RenderConfig = Field(default_factory=RenderConfig)
    """How a render keeps its intermediate files, and the quality or largest size of the final MP4 {intermediate: lossless | compact, keep_intermediates, crf, max_mb}."""
    include: Annotated[str, Field(min_length=1)] | list[Annotated[str, Field(min_length=1)]] = Field(default_factory=list)
    """YAML / JSON files (relative to this file, e.g. cast.yaml or ../shared/sets.yaml) whose vars, characters, voices and sets this config starts from; this config's own entries win (a character of the same name: its keys win)."""
    sets: dict[Identifier, dict[str, Any]] = Field(default_factory=dict)
    """Named stage sets (name: stage params such as background, layers, props, marks, light, wind, ground_color, width) that a stage scene uses with set: NAME and may override."""
    vars: dict[Identifier, Annotated[bool | int | float | str, _OrVariableFile()]] = Field(default_factory=dict)
    """Values written once (name: text, number or true/false, or {file, column, where} for a cell of a CSV file): ${name}, or ${name:,.2f} for a formatted number, in any text of the config stands for the value; a variant changes them."""
    variants: dict[Identifier, dict[str, Any]] = Field(default_factory=dict)
    """Named overrides deep-merged onto this config (mappings merge, lists and scalars replace)."""
    theme: ThemeConfig = Field(default_factory=ThemeConfig)
    """Colors, sizes, font and background."""
    backdrop: Literal[False] | PictureFile | BackdropConfig | None = None
    """A picture or a looping, muted clip behind the content of every scene that does not fill the frame itself: a file, or {path, shade, blur, focus, start, motion}; a scene's backdrop: wins (false: none)."""
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    """Text-to-speech voice."""
    voices: dict[Identifier, VoiceEntry] = Field(default_factory=dict)
    """Named voices for dialogue (name: {voice_id, settings, label, color, ...}), each the base voice with what it sets changed; scenes and beats pick one with voice: NAME."""
    characters: list[CharacterEntry] = Field(default_factory=list)
    """Cartoon characters ({name, voice, look, colors}), declared once and used by any scene; names unique."""
    host: Identifier | HostConfig | None = None
    """A cartoon host drawn beside the content of every scene (not stage or card scenes): a character name, or {character, side, size, place, floor, floor_color, facing, speaks, pose, expression, auto_direct}; a scene's host: wins (false: none there)."""
    subtitles:SubtitlesConfig = Field(default_factory=SubtitlesConfig)
    """What the SRT shows besides the narration (speaker names)."""
    narration: NarrationConfig = Field(default_factory=NarrationConfig)
    """Beat padding and duration estimate."""
    pronunciation: PronunciationMap = Field(default_factory=dict)
    """How the narrator says terms (term: spoken form, or {say, case_sensitive, whole_word, regex}); TTS text only, subtitles keep the written words."""
    terms: dict[Annotated[str, Field(min_length=1)], TermSetting] = Field(default_factory=dict)
    """One colour per concept: {term: colour} (theme token or hex), or {term: {color, tex}}; the term is drawn in its colour wherever it is on-screen text (bullets, cards, titles, captions, chart and diagram labels, callout plates) and its tex parts in equations; whole words, any case, plurals too; a scene's terms: false turns it off there."""
    pronunciation_file: str | list[str] | None = None
    """YAML/JSON file(s) (relative to the project) with more pronunciation entries; `pronunciation:` entries win over them."""
    pronunciation_defaults: bool = True
    """Use schu-video-generator's built-in pronunciation list of each beat's TTS engine and language (e.g. kokoro-en-us: epoch, README, JSON); project entries win over it and term: null removes one; `vidgen list-pronunciation` shows it. false: only the project's entries."""
    language: LanguageTag | None = None
    """Language of the narration and on-screen text (BCP-47: en, pt-BR, es...): caption cutting, number marks on screen, narration-speed lint, ElevenLabs language_code, the MP4's audio language; default: English rules, no language sent."""
    number_marks: Literal["auto", "english"] | NumberMarksConfig = "auto"
    """Decimal and thousands marks of the numbers schu-video-generator formats on screen (chart, table and plot numbers, stat): auto: as the language writes them (1.234,5 in German), english: 1,234.5, or {decimal, thousands}."""
    translations: str | None = Field(default=None, min_length=1)
    """Translation file (YAML, relative to the project; `vidgen translate-template`) whose texts replace the beat texts and on-screen texts, usually set in a variant."""
    extensions: list[str] = Field(default_factory=lambda: ["extensions"])
    """Folders (relative to the project) whose *.py files and packages are imported."""
    web_root: str | None = Field(default=None, min_length=1)
    """The folder `web` scenes' pages are served from: the project folder (default), or a folder (relative to the project) that holds it, so that projects side by side share a page or script (`web_root: ..` with `script: ../shared/orch.js`); a page may then load any file in that folder."""
    lint: LintConfig = Field(default_factory=LintConfig)
    """Thresholds and severities of `vidgen lint`."""
    overlays: list[OverlayConfig] = Field(default_factory=list)
    """Overlays drawn on top of the scenes (lower thirds, watermark, ...), fixed to the screen."""
    sfx: SfxConfig = Field(default_factory=SfxConfig)
    """Sound effects of the whole video: automatic sounds for built-in animations, overall level."""
    music: MusicSetting = None
    """Background music: a bed name or file, {source | compose, volume, start, loop, crossfade, fade_in, fade_out, duck}, or a list of such cues with from / to scene ids; compose: {mood, ...} composes music."""
    score: ScoreConfig = Field(default_factory=ScoreConfig)
    """Music for dramas: named themes {themes, crossfade, curve, duck, fade_in, fade_out, motif_dip, sting_dip, check, dense_lu} that scenes and sections play with music: NAME (cross-fading at the changes) and beats briefly with motif: NAME."""
    audio: AudioConfig = Field(default_factory=AudioConfig)
    """The final mix: loudness normalisation {normalize, target_lufs, true_peak}."""
    audio_only: bool = False
    """true: vidgen render writes only the sound, <output>.wav (narration, voices, music, sound effects), and renders no scene; vidgen render --audio-only does that for one run."""
    audio_output: AudioOutputConfig = Field(default_factory=AudioOutputConfig)
    """The file of an audio-only render: {format: wav | mp3 | m4a | ogg, bitrate, channels: mono | stereo, sample_rate, bit_depth, loudness: none | podcast | audiobook | broadcast | drama | custom, room_tone, transcripts, split: none | chapters}."""
    pacing: PacingConfig = Field(default_factory=PacingConfig)
    """Timing of an audio-only render: {timing: speech | video, line, speaker, scene, chapter, sting_before, sting_after, silent, lead_in, tail} (seconds)."""
    credits: CreditsConfig = Field(default_factory=CreditsConfig)
    """Spoken credits from the cast {speak: true, title, voice, music, cast, voiced_by, lines, chapter}: a closing scene with the title, "Starring ... as ...", "Narrated by ...", music under."""
    cold_open: Identifier | list[Identifier] | None = None
    """A cold open: a scene (section) id, moved to the very start (before the title and theme; its chapter title dropped), or beat ids, copied in that order into a scene cold_open at the start (beats cold_open_<beat id>, their audio copied from the lines' own; the lines are heard again in their place)."""
    transition: TransitionSetting | None = None
    """Default transition between scenes (cut, crossfade, fade_color, push, wipe, iris_out, iris_in or {type, duration, color, direction, soft, character, at}); a scene's transition wins."""
    chapters: ChaptersConfig = Field(default_factory=ChaptersConfig)
    """What the render writes about the chapters: MP4 chapter entries, the YouTube list <output>_chapters.txt, the intro chapter at 0:00 {metadata, youtube, intro}."""
    citations: CitationsConfig = Field(default_factory=CitationsConfig)
    """How scenes' references: and figure_credit: show {show: footer | marker | card | none, card_seconds, description}; the numbered list also goes into the description file <output>_chapters.txt."""
    metadata: MetadataConfig = Field(default_factory=MetadataConfig)
    """Tags of the final MP4 or audio file {title, artist, album, comment, description, copyright, date, genre}; title defaults to the top-level title."""
    publish: PublishConfig = Field(default_factory=PublishConfig)
    """The upload texts `vidgen publish` writes into <output>_publish.txt {title, description, links, hashtags, tags, credits}; credits: here are written, the top-level ones spoken; no_voice: true for a film meant without a voice."""
    thumbnail: ThumbnailConfig | None = None
    """The thumbnail <output>_thumbnail.png: a scene's frame {scene, beat, at, overlays, data} or a designed card {title, subtitle, icon, image, layout, focus, shade, highlight, preset, background}, + {jpeg, auto}."""
    stt: SttConfig = Field(default_factory=SttConfig)
    """Speech to text for `vidgen readback` (the narration transcribed and compared with the text): {provider, model, language, device}."""
    imagegen: ImagegenConfig = Field(default_factory=ImagegenConfig)
    """Image generation for generate: params and `vidgen imagegen`: {provider (openai or openrouter), model, size, quality, resolution, style, negative}."""
    videogen: VideogenConfig = Field(default_factory=VideogenConfig)
    """Generated video shots (OpenRouter's video API): {provider (openrouter or mock), budget_usd, key_via_proxy, inline_media, poll_timeout}; `vidgen generate models` lists the models."""
    style_sheet: StyleSheet | None = None
    """The look of generated video shots {palette, era, lens, notes, references, frames, frame_prompt, seed, approved}: words in every shot prompt and generated style frames (`vidgen generate sheets`)."""
    subjects: dict[Identifier, Subject] = Field(default_factory=dict)
    """The subjects and locations of the generated shots, each named once {look, location, views, seed}: `vidgen generate subjects` makes each view a sheet panel with the image model on the ComfyUI server; a shot's subjects: composes its sheet from them."""
    cartoon_style: str | None = Field(default=None, min_length=1)
    """Style words added to every generate: prompt of stage scenes, so a cartoon's backgrounds look alike, e.g. "flat colours, thick outlines, soft shadows"; part of the picture's cache key."""
    foley: bool = True
    """Sounds for the characters' actions on stage scenes: footsteps on walks, a whoosh on enter / exit, a boing on jump, a pop on a surprised face, a sound with most effect symbols; false: none (a stage's foley param wins)."""
    ambience: bool = True
    """A sound bed chosen from each stage scene's set while foley is on: a room tone in a room, birdsong outdoors while the light is day or morning and it does not rain; false: none unless a stage's ambience param names one."""
    auto_direct: AutoDirectSetting = False
    """Automatic directing on stage scenes: listeners look at whoever speaks and react after lines (true, false or {looks, reactions, gestures, closeups, effects}); a stage's or a beat's setting wins; actions written in a beat always win."""
    character_size: CharacterSize | None = None
    """How big the characters are on stage scenes: small (a wide landscape, for cinema), medium (TV / YouTube) or large (big characters, for phones and Shorts); on a platform level the tiles, props, coins and stars scale with them; captions, on-screen text and speech bubbles keep their size; a stage's character_size or size param wins; default medium."""
    reframe: ReframeSetting | None = None
    """On stage scenes wider than the frame (a 9:16 variant crops the landscape stage): speaker moves the camera to whoever speaks, easing between speakers and holding during short replies; none: only the beats' own pan / follow / zoom / shot move it; default: speaker when the characters do not fit in one view (a stage's reframe param wins)."""
    cartoon_motion: MotionSetting | None = None
    """Animation principles for every character (anticipation, squash and stretch, overshoot and settle, follow-through): lively, calm or none; a stage's or a character's own setting wins; default lively."""
    cartoon_arms: ArmStyle | None = None
    """How every generated character's arms hang: front (both read as arms at the sides, just clear of the body) or classic (on the body's edges, the far arm of the side view behind the body); a character's look.arms wins; default front."""
    motion_effects: bool = True
    """Motion effects on stage scenes, added on their own while cartoon_motion is lively or calm (smaller): dust where a run sets off and stops and where a jump lands, speed lines behind runs, fast walks and thrown or blown props, impact stars on a hard landing, a whoosh arc on a big gesture; false: none (a stage's motion_effects param wins)."""
    drawing: DrawingConfig | None = None
    """How the cartoons are drawn {outline: thin | normal | bold, shading: flat | soft, texture: none | paper | storybook, seed}: stage scenes and the host; a stage's drawing param wins key by key; default: normal, flat, none (as drawn)."""
    cut: CutConfig | None = None
    """A shorter video made of chosen scenes and beats (usually in a variant): {scenes, beats, hook, end_card}; the scenes keep their beat ids (and audio)."""
    shorts: bool | ShortsConfig | None = None
    """The video is a vertical Short: true or {max_seconds, bottom, right, top, left}; overlays keep out of the app's buttons, lint checks the length and what the app covers."""
    length: _LengthSeconds | LengthConfig | None = None
    """How long the video should be, in seconds: a target (within 10 %), {target, tolerance} or {max}; `vidgen validate` warns when the planned length is outside; a variant's replaces it whole, and a variant with its own cut has none unless it gives one."""
    scenes: list[SceneConfig] = Field(min_length=1)
    """The scenes in order (at least one); scene ids and beat ids must be unique."""

    @property
    def shorts_zones(self) -> ShortsConfig | None:
        """``shorts`` as settings (``true``: the defaults), ``None`` when the video is no Short."""
        if self.shorts is True:
            return ShortsConfig()
        return self.shorts or None

    @property
    def length_limits(self) -> LengthLimits | None:
        """The limits ``length`` sets, ``None`` without one."""
        if self.length is None:
            return None
        return (self.length if isinstance(self.length, LengthConfig) else LengthConfig(target=self.length)).limits

    @field_validator("variants")
    @classmethod
    def _variants_cannot_nest(cls, value: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        for name, override in value.items():
            for key in ("variants", "include"):
                if key in override:
                    raise ValueError(f"variant '{name}' must not contain '{key}'")
        return value

    @field_validator("voices")
    @classmethod
    def _reserved_voice(cls, value: dict[str, VoiceEntry]) -> dict[str, VoiceEntry]:
        from vidgen.voices import DEFAULT_VOICE

        if DEFAULT_VOICE in value:
            raise ValueError(f"'{DEFAULT_VOICE}' is the base voice (the voice: section) and cannot be a name in voices")
        return value

    @field_validator("characters")
    @classmethod
    def _unique_character_names(cls, value: list[CharacterEntry]) -> list[CharacterEntry]:
        seen: dict[str, int] = {}
        for k, entry in enumerate(value):
            if entry.name in seen:
                raise ValueError(f"duplicate character name '{entry.name}' (characters[{seen[entry.name]}] and characters[{k}])")
            seen[entry.name] = k
        return value

    @model_validator(mode="before")
    @classmethod
    def _without_obsolete_keys(cls, data: Any) -> Any:
        return {key: value for key, value in data.items() if key not in OBSOLETE_KEYS} if isinstance(data, dict) else data

    @field_validator("pronunciation", mode="before")
    @classmethod
    def _one_form(cls, value: Any) -> Any:
        from vidgen.pronunciation import form_problems

        problems = form_problems(value) if isinstance(value, dict) else []
        if problems:
            raise ValueError("; ".join(problems))
        return value

    @field_validator("pronunciation")
    @classmethod
    def _compilable(cls, value: dict[str, Any]) -> dict[str, Any]:
        from vidgen.pronunciation import entry_problems

        problems = entry_problems(value)
        if problems:
            raise ValueError("; ".join(problems))
        return value

    @property
    def include_files(self) -> list[str]:
        """``include`` as a list (empty when unset)."""
        return [self.include] if isinstance(self.include, str) else list(self.include)

    @property
    def pronunciation_files(self) -> list[str]:
        """``pronunciation_file`` as a list (empty when unset)."""
        value = self.pronunciation_file
        return [] if value is None else [value] if isinstance(value, str) else list(value)

    @field_validator("terms")
    @classmethod
    def _check_terms(cls, value: dict[str, Any]) -> dict[str, Any]:
        seen: dict[str, str] = {}
        for term in value:
            if not re.search(r"\w", term):
                raise ValueError(f"{term!r} has no word in it (write the word as it is on screen, e.g. loss or 'learning rate')")
            key = " ".join(term.casefold().split())
            if key in seen:
                raise ValueError(f"{seen[key]!r} and {term!r} are the same term (case and spaces are ignored)")
            seen[key] = term
        return value

    @model_validator(mode="after")
    def _fill_preview(self) -> VideoConfig:
        # Not `self.preview = ...`: that would mark a preview the config does not have as set.
        self.__dict__["preview"] = _filled_preview(self.preview, self.format)
        return self

    @model_validator(mode="after")
    def _check_unique_ids(self) -> VideoConfig:
        scene_seen: dict[str, int] = {}
        scene_names: dict[str, str] = {}  # casefolded id: the id
        beat_seen: dict[str, tuple[str, str]] = {}  # casefolded id: the id, its place
        for i, scene in enumerate(self.scenes):
            if scene.id in scene_seen:
                raise ValueError(
                    f"duplicate scene id '{scene.id}' (scenes[{scene_seen[scene.id]}] and scenes[{i}])"
                )
            other = scene_names.setdefault(scene.id.casefold(), scene.id)
            if other != scene.id:
                raise ValueError(_case_clash("scene", other, scene.id, f"scenes[{scene_seen[other]}]", f"scenes[{i}]"))
            scene_seen[scene.id] = i
            for j, beat in enumerate(scene.beats):
                where = f"scenes[{i}].beats[{j}]"
                other, place = beat_seen.setdefault(beat.id.casefold(), (beat.id, where))
                if other != beat.id:
                    raise ValueError(_case_clash("beat", other, beat.id, place, where))
                if place != where:
                    raise ValueError(
                        f"duplicate beat id '{beat.id}' ({place} and {where}); "
                        "beat ids must be unique across the whole video"
                    )
        from vidgen.chapters import chapter_problems

        problems = chapter_problems(self.scenes) + self._music_problems(scene_seen) + self._subject_problems(scene_seen)
        if self.thumbnail is not None:
            problems += self.thumbnail_problems(self.thumbnail)
        first = self.scenes[0].transition
        if first is not None and (first.overlaps or first.type == "iris_out"):
            problems.append(
                f"scenes[0].transition: the first scene has no scene before it to {first.type} from "
                "(fade_color fades it in from a colour, iris_in opens on it)"
            )
        if self.scenes[0].carry:
            problems.append("scenes[0].carry: the first scene has no scene before it to carry objects from")
        if problems:
            raise ValueError("; ".join(problems))
        time_config_anchors(self)
        return self

    def thumbnail_problems(self, thumb: ThumbnailConfig) -> list[str]:
        """A frame thumbnail ``thumb`` names a scene of this video and one of its beats."""
        if thumb.scene is None:
            return []
        index = {s.id: i for i, s in enumerate(self.scenes)}
        if thumb.scene not in index:
            return [f"thumbnail.scene: unknown scene '{thumb.scene}' (scenes: {', '.join(index)})"]
        scene = self.scenes[index[thumb.scene]]
        if thumb.beat is None:
            return []
        ids = [b.id for b in scene.beats]
        if not ids:
            return [f"thumbnail.beat: scene '{scene.id}' has no beats (it is silent); use at: seconds into the scene"]
        if isinstance(thumb.beat, int):
            if thumb.beat > len(ids):
                return [f"thumbnail.beat: scene '{scene.id}' has {len(ids)} beat(s), not {thumb.beat}"]
        elif thumb.beat not in ids:
            return [f"thumbnail.beat: scene '{scene.id}' has no beat '{thumb.beat}' (beats: {', '.join(ids)})"]
        return []

    def _subject_problems(self, index: dict[str, int]) -> list[str]:
        """Views take stills of scenes of this video; a shot's ``subjects:`` names subjects of
        ``subjects:`` with at most :data:`MAX_SHEET_PANELS` panels together."""
        problems: list[str] = []
        for name, subject in self.subjects.items():
            for k, view in enumerate(subject.views):
                if view.from_ is not None and view.from_.scene not in index:
                    problems.append(f"subjects.{name}.views[{k}].from: unknown scene '{view.from_.scene}' (scenes: {', '.join(index)})")
        known = list(self.subjects)
        for i, scene in enumerate(self.scenes):
            for j, beat in enumerate(scene.beats):
                shot = beat.generated_shot
                if shot is None or shot.subjects is None:
                    continue
                where = f"scenes[{i}].beats[{j}].generated_shot.subjects"
                unknown = [n for n in shot.subjects if n not in self.subjects]
                if unknown:
                    problems.append(f"{where}: unknown subject {', '.join(map(repr, unknown))}; subjects: {', '.join(known) or 'none (add subjects: at the top)'}")
                    continue
                if len(set(shot.subjects)) != len(shot.subjects):
                    problems.append(f"{where}: a subject is named twice")
                if shot.sheet_background == "location" and not any(self.subjects[n].location for n in shot.subjects):
                    problems.append(f"{where}: sheet_background: location needs a location subject among the shot's subjects (one with location: true)")
                panels = sum(len(self.subjects[n].views) for n in shot.subjects)
                if panels > MAX_SHEET_PANELS:
                    problems.append(f"{where}: {panels} panels; a sheet holds at most {MAX_SHEET_PANELS} (bigger panels carry over better): name fewer subjects or views")
        return problems

    def _music_problems(self, index: dict[str, int]) -> list[str]:
        """Cues name existing scenes, in order (``from`` not after ``to``), without overlapping."""
        problems: list[str] = []
        spans: list[tuple[int, int, str]] = []
        listed = isinstance(self.music, list)
        for k, cue in enumerate(self.music_cues):
            where = f"music[{k}]" if listed else "music"
            bad = [f"{key} '{sid}'" for key, sid in (("from", cue.from_), ("to", cue.to)) if sid is not None and sid not in index]
            if bad:
                problems.append(f"{where}: unknown scene {', '.join(bad)} (scenes: {', '.join(index)})")
                continue
            first = index[cue.from_] if cue.from_ is not None else 0
            last = index[cue.to] if cue.to is not None else len(self.scenes) - 1
            if first > last:
                problems.append(f"{where}: from '{cue.from_}' comes after to '{cue.to}'")
                continue
            for a, b, other in spans:
                if first <= b and a <= last:
                    problems.append(f"{where} overlaps {other} (each scene can have one music cue)")
            spans.append((first, last, where))
        return problems + self._scene_compose_problems(index)

    def _scene_compose_problems(self, index: dict[str, int]) -> list[str]:
        """A scene's ``music: {mood, key, ...}`` needs a fitted ``compose:`` cue over the scene
        (no ``bars``) and must compose."""
        from vidgen.composer import settings_problems
        from vidgen.musicfit import cue_settings, is_fitted, scene_settings

        problems: list[str] = []
        cues = self.music_cues
        for i, scene in enumerate(self.scenes):
            if not isinstance(scene.music, SceneMusic) or not scene.music.compose_keys:
                continue
            where = f"scenes[{i}].music"
            covering = [c for c in cues if (index.get(c.from_, -1) if c.from_ else 0) <= i <= (index.get(c.to, -1) if c.to else len(self.scenes) - 1)]
            if not covering or not is_fitted(covering[0]):
                keys = ", ".join(scene.music.compose_keys)
                problems.append(f"{where}: {keys} change composed music that follows the video: put the scene under a music cue with compose: and no bars")
                continue
            settings = scene_settings(cue_settings(covering[0].compose), scene.music)  # type: ignore[arg-type]
            for problem in settings_problems(settings.mood, settings.key, settings.tempo, settings.instruments):
                problems.append(f"{where}: {problem}")
        return problems

    @property
    def music_cues(self) -> list[MusicCue]:
        """``music`` as a list of cues (empty without music)."""
        value = self.music
        return [] if value is None else list(value) if isinstance(value, list) else [value]


def _scene_key_message(scene: Any, key: str, message: str) -> str:
    """``message`` (about the unknown key ``key`` of the raw ``scene``), or a better one when
    ``key`` is scene content written beside ``params:`` instead of under it."""
    from vidgen import extensions, registry
    from vidgen.describe import accepts_key

    extensions.load_builtins()
    name = scene.get("type") if isinstance(scene, dict) else None
    entry = registry.find(name) if isinstance(name, str) else None
    if entry is None or entry.params_model is None:   # e.g. a project extension: they load after the config
        return f"{message}; scene content goes under params:"
    if accepts_key(entry.params_model, key):
        return f"'{key}' is a param of type '{name}': it belongs under params:"
    return message


def _config_problems(error: ValidationError, data: dict[str, Any]) -> list[Problem]:
    """The problems of the raw config ``data`` (see :func:`_scene_key_message`)."""
    problems = []
    for found in found_errors(error, VideoConfig, noun="key"):
        loc, message = found.loc, found.message
        if found.kind == "extra_forbidden" and len(loc) == 3 and loc[0] == "scenes" and isinstance(loc[2], str):
            message = _scene_key_message(data["scenes"][loc[1]], loc[2], message)
        problems.append(Problem(format_location(loc), message))
    return problems


def _invalid_config(source: str, problems: list[Problem]) -> VidgenError:
    """The error for a config with ``problems``, one per line of its message."""
    return VidgenError("\n".join([f"{source}: invalid config", *(f"  {problem}" for problem in problems)]), problems=problems)


def parse_config(data: Any, source: str = "video.yaml") -> VideoConfig:
    """Validate a raw mapping into a :class:`VideoConfig`.

    ``source`` (usually the file name) is included in error messages.
    Raises :class:`VidgenError` on any validation error; its ``problems`` give each error's
    config location.
    """
    if not isinstance(data, dict):
        raise VidgenError(f"{source}: the top level must be a mapping (key: value pairs)")
    from vidgen.sections import expand_sections, section_error

    if "sections" in data:   # problems named by the sections they come from
        try:
            return parse_config(expand_sections(data, source), source)
        except VidgenError as exc:
            raise section_error(exc) from None
    try:
        config = VideoConfig.model_validate(data)
    except ValidationError as exc:
        raise _invalid_config(source, _config_problems(exc, data)) from None
    from vidgen.backdrop import backdrop_setting_problems
    from vidgen.cartoon.host import host_problems
    from vidgen.includes import set_reference_problems
    from vidgen.voices import voice_provider_problems, voice_reference_problems

    problems = voice_reference_problems(config) + voice_provider_problems(config) + set_reference_problems(config) + host_problems(config)
    problems += backdrop_setting_problems(config)
    if problems:
        raise _invalid_config(source, problems)
    return config
