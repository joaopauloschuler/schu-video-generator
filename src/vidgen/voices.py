"""Named voices: who says each beat, and how speakers are shown. No manim.

A project's base ``voice:`` narrates every beat unless a scene or a beat names another voice
from ``voices:``. A named voice is the base voice with the keys it gives changed (``settings``
merge value by value); its ``label`` and ``color`` name the speaker in subtitles and captions
and are never inherited, nor are its ``emotion`` (that speaker's default feeling)
and its ``effect``. The name ``default`` means the base voice (e.g. a beat back to the
narrator inside a scene of another voice).

The audio of a beat is hashed with its effective voice (``provider.cache_key`` of that voice),
so a beat of the base voice keeps its hash, and editing one named voice re-voices only its beats.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from vidgen import kokoro_voices
from vidgen.config import OPENROUTER_VOICE_KEYS, PROVIDER_VOICE_KEYS, VideoConfig, VoiceConfig
from vidgen.errors import Problem, VidgenError
from vidgen.languages import elevenlabs_language_code

if TYPE_CHECKING:
    from vidgen.includes import Origin
    from vidgen.theme import Theme

#: The name of the base voice (the ``voice:`` section) wherever a voice name is expected.
DEFAULT_VOICE = "default"
#: Fields of a voice that name or place the speaker and do not change its audio (``pan`` is
#: applied in the mix).
DISPLAY_FIELDS = frozenset({"label", "color", "pan"})
#: Fields of a voice that say where it runs, not what it sounds like (not compared for audio).
RUNTIME_FIELDS = frozenset({"device"})
#: Fields of a voice that belong to that speaker: a named voice does not inherit them.
SPEAKER_FIELDS = frozenset({"emotion", "effect"})
#: Fields of a voice that name other voices (``dub``): applied while resolving,
#: never part of the resolved voice.
DUB_FIELDS = frozenset({"dub"})


def voice_names(config: VideoConfig) -> list[str]:
    """Every name a scene or beat may use: ``default`` and the ``voices:`` names."""
    return [DEFAULT_VOICE, *config.voices]


def unknown_voice_message(name: str, known: Iterable[str]) -> str:
    """``unknown voice 'anna'; did you mean 'ana'? voices: default, ana, ben``."""
    known = list(known)
    close = difflib.get_close_matches(name, known, n=1, cutoff=0.6)
    hint = f"; did you mean '{close[0]}'?" if close else ""
    return f"unknown voice '{name}'{hint} voices: {', '.join(known)} (define more under voices:)"


def voice_reference_problems(config: VideoConfig) -> list[Problem]:
    """Scene, beat and character ``voice:`` names that are not in ``voices:`` (nor ``default``)."""
    known = voice_names(config)
    problems = []
    for k, character in enumerate(config.characters):
        if character.voice is not None and character.voice not in known:
            problems.append(Problem(f"characters[{k}].voice", unknown_voice_message(character.voice, known)))
    for i, scene in enumerate(config.scenes):
        if scene.voice is not None and scene.voice not in known:
            problems.append(Problem(f"scenes[{i}].voice", unknown_voice_message(scene.voice, known)))
        for j, beat in enumerate(scene.beats):
            if beat.voice is not None and beat.voice not in known:
                problems.append(Problem(f"scenes[{i}].beats[{j}].voice", unknown_voice_message(beat.voice, known)))
    return problems


#: How messages name each TTS provider.
PROVIDER_NAMES: dict[str, str] = {"elevenlabs": "ElevenLabs", "openrouter": "OpenRouter", "kokoro": "Kokoro"}
#: What a named voice of each provider may change (named in the one-provider message).
NAMED_VOICE_KEYS: dict[str, tuple[str, ...]] = {
    "elevenlabs": ("voice_id", "model_id", "settings"),
    "openrouter": OPENROUTER_VOICE_KEYS,
    "kokoro": ("voice", "speed", "lang"),
}


#: Starts of the ElevenLabs output formats without a header: stored as ``audio/<beat>.mp3``, no
#: program could tell what they are.
HEADERLESS_FORMATS = ("pcm_", "ulaw_", "alaw_")


def _owners(key: str, base: str) -> str:
    """``an OpenRouter or Kokoro`` / ``an ElevenLabs``: the other providers using ``key``."""
    names = [PROVIDER_NAMES[p] for p, keys in PROVIDER_VOICE_KEYS.items() if p != base and key in keys]
    text = " or ".join(names)
    return ("an " if text[:1] in "AEIOU" else "a ") + text


def voice_provider_problems(config: VideoConfig) -> list[Problem]:
    """One TTS provider per video: a named voice may not set another
    ``provider`` than the base voice's, nor keys only other providers use (``voice_id`` with
    openrouter or kokoro, ``instructions`` with elevenlabs or kokoro, ``lang`` with elevenlabs
    or openrouter...). Kokoro videos also need a language Kokoro speaks."""
    base = config.voice.provider
    own = set(PROVIDER_VOICE_KEYS[base])
    other_keys = [k for p, keys in PROVIDER_VOICE_KEYS.items() if p != base for k in keys if k not in own]
    own_keys = NAMED_VOICE_KEYS[base]
    problems = []
    for name, entry in config.voices.items():
        if entry.provider is not None and entry.provider != base:
            problems.append(Problem(
                f"voices.{name}.provider",
                f"one TTS provider per video: the base voice uses {base}, so '{name}' cannot use {entry.provider}; a named "
                f"voice changes {', '.join(own_keys)} only (a variant may switch the provider of the whole video)",
            ))
            continue
        for key in dict.fromkeys(other_keys):
            if getattr(entry, key, None) is not None:
                problems.append(Problem(
                    f"voices.{name}.{key}",
                    f"{key} is {_owners(key, base)} setting, but this video's voices use {base} (one provider per video): "
                    f"set {', '.join(own_keys)} instead",
                ))
    if base == "kokoro":
        problems += _kokoro_language_problems(config)
        for name, entry in config.voices.items():
            try:
                kokoro_voices.blend_weights(entry.voice or "")
            except ValueError as exc:
                problems.append(Problem(f"voices.{name}.voice", str(exc)))
    return problems + _dub_problems(config)


#: Keys that pick the voice or the model of a provider (:func:`ignored_voice_keys`) -> the key
#: that picks it for another provider.
_CHOICE_KEYS = {"voice_id": "voice", "voice": "voice_id", "model_id": "model", "model": "model_id"}


def ignored_voice_keys(config: VideoConfig, base: VideoConfig) -> tuple[list[Problem], list[Problem]]:
    """Errors and warnings about the keys ``config``'s ``voice:`` gives that belong to providers
    the project does not use. A key that picks a voice or a model is an error when the provider in
    use has its own key for that and it is not given (a default would speak instead), any other key
    a warning. Used are the providers of ``config``, of the ``base`` config
    under it and of every variant of ``base``: a variant is merged over the base's keys."""
    used = config.voice.provider
    voices = [entry.get("voice") for entry in base.variants.values() if isinstance(entry, Mapping)]
    providers = [used, base.voice.provider, *(voice.get("provider") for voice in voices if isinstance(voice, Mapping))]
    given = {key for key in config.voice.model_fields_set if getattr(config.voice, key) is not None}
    known = {key for provider, keys in PROVIDER_VOICE_KEYS.items() if provider in providers for key in keys}
    errors: list[Problem] = []
    warnings: list[Problem] = []
    for key in dict.fromkeys(key for keys in PROVIDER_VOICE_KEYS.values() for key in keys):
        if key in known or key not in given:
            continue
        message = f"{key} is {_owners(key, used)} setting, but this video uses {used}"
        switch = "set provider: " + " or ".join(provider for provider, keys in PROVIDER_VOICE_KEYS.items() if key in keys)
        own = _CHOICE_KEYS.get(key)
        if own in PROVIDER_VOICE_KEYS[used] and own not in given:
            errors.append(Problem(f"voice.{key}", f"{message}: replace it with {own}, or {switch}"))
        else:
            warnings.append(Problem(f"voice.{key}", f"{message}, which ignores it: leave it out, or {switch}"))
    return errors, warnings


def output_format_problems(config: VideoConfig) -> list[Problem]:
    """``output_format`` values of an ElevenLabs video whose audio has no header
    (:data:`HEADERLESS_FORMATS`). Checked only for the variant that is loaded, not for the base
    config under it: another provider ignores the key."""
    if config.voice.provider != "elevenlabs":
        return []
    formats = [("voice", config.voice.output_format), *((f"voices.{name}", entry.output_format) for name, entry in config.voices.items())]
    return [
        Problem(
            f"{where}.output_format",
            f"{output_format} is raw audio without a header: it would be stored as an MP3 file that nothing can read; "
            "use an mp3_ format, e.g. mp3_44100_128",
        )
        for where, output_format in formats
        if output_format is not None and output_format.lower().startswith(HEADERLESS_FORMATS)
    ]


def _dub_problems(config: VideoConfig) -> list[Problem]:
    """``dub:`` entries with keys the video's provider does not use, or a
    malformed Kokoro blend."""
    from vidgen.dubbing import dub_fields

    base = config.voice.provider
    owners: list[tuple[str, Any]] = [("voice", config.voice), *((f"voices.{n}", e) for n, e in config.voices.items())]
    problems = []
    for where, owner in owners:
        for language, setting in (owner.dub or {}).items():
            fields = dub_fields(setting, base)
            for key in fields:
                if key not in NAMED_VOICE_KEYS[base]:
                    name = PROVIDER_NAMES[base]
                    problems.append(Problem(
                        f"{where}.dub.{language}.{key}",
                        f"{key} is not {'an' if name[:1] in 'AEIOU' else 'a'} {name} setting (this video's voices use {base}): "
                        f"a dub sets {', '.join(NAMED_VOICE_KEYS[base])}",
                    ))
            if base == "kokoro" and isinstance(fields.get("voice"), str):
                try:
                    kokoro_voices.blend_weights(fields["voice"])
                except ValueError as exc:
                    problems.append(Problem(f"{where}.dub.{language}", str(exc)))
    return problems


def _kokoro_language_problems(config: VideoConfig) -> list[Problem]:
    """A Kokoro voice whose language cannot be told: no ``lang``, no voice named after a
    language and a video language Kokoro does not speak."""
    entries: list[tuple[str, str | None, str | None]] = [("voice", config.voice.voice, config.voice.lang)]
    for name, entry in config.voices.items():
        voice = entry.voice if entry.voice is not None else config.voice.voice
        lang = entry.lang if entry.lang is not None else (None if entry.voice is not None else config.voice.lang)
        entries.append((f"voices.{name}", voice, lang))
    problems = []
    for where, voice, lang in entries:
        if kokoro_voices.resolve(voice, lang, config.language)[1] is None:
            problems.append(Problem(
                f"{where}.lang",
                f"Kokoro has no voice for the video's language {config.language}: set lang (Kokoro speaks "
                f"{kokoro_voices.describe_langs()}) and a voice of it, or use another provider",
            ))
    return problems


def resolve_voice(config: VideoConfig, name: str | None) -> VoiceConfig:
    """The effective voice called ``name`` (``None`` / ``default``: the base voice): the base
    voice's audio settings with the named voice's given values over them; ``label`` / ``color``
    only from the named voice. Its ``language_code`` is the one actually sent: the
    configured code, else the video's ``language`` for a model that accepts one, else ``None``.
    In a video whose language another voice speaks, the voice's dub replaces it
    (:func:`vidgen.dubbing.voice_dubs`); the result has no ``dub``."""
    from vidgen.dubbing import voice_dubs

    key = None if name is None or name == DEFAULT_VOICE else name
    if key is not None and key not in config.voices:
        raise VidgenError(unknown_voice_message(key, voice_names(config)))
    dub = voice_dubs(config).get(key)
    if key is None and dub is None:
        base = config.voice.model_copy(update={"dub": None}) if config.voice.dub is not None else config.voice
        return _with_language(base, config.language)
    if key is None:
        data: dict[str, Any] = config.voice.model_dump(exclude=set(DUB_FIELDS))
    else:
        data = config.voice.model_dump(exclude=set(DISPLAY_FIELDS | SPEAKER_FIELDS | DUB_FIELDS))
        _merge_voice(data, config.voices[key].model_dump(exclude_none=True, exclude=set(DUB_FIELDS)))
    if dub is not None:
        _merge_voice(data, dict(dub.fields))
    return _with_language(VoiceConfig.model_validate(data), config.language)


def _merge_voice(data: dict[str, Any], given: dict[str, Any]) -> None:
    """Put the voice keys ``given`` (a named voice's, a dub's) over ``data``: ``settings`` value
    by value; a Kokoro ``voice`` without a ``lang`` takes its own language (its first letter)."""
    settings = given.pop("settings", None)
    if data["provider"] == "kokoro" and "voice" in given and "lang" not in given:
        data["lang"] = None
    data.update(given)
    if settings:
        data["settings"] = {**data["settings"], **settings}


def _with_language(voice: VoiceConfig, language: str | None) -> VoiceConfig:
    """``voice`` with ``language_code`` = the code sent to the provider (or ``None``; OpenRouter
    and Kokoro take none: the language follows the text and voice); a Kokoro
    voice also gets its effective ``voice``, ``lang`` and ``speed`` (1 when not given)."""
    if voice.provider == "kokoro":
        name, lang = kokoro_voices.resolve(voice.voice, voice.lang, language)
        speed = 1.0 if voice.speed is None else voice.speed
        return voice.model_copy(update={"voice": name, "lang": lang, "speed": speed, "language_code": None})
    if voice.provider != "elevenlabs":
        return voice if voice.language_code is None else voice.model_copy(update={"language_code": None})
    code = elevenlabs_language_code(voice.language_code, voice.model_id, language)
    return voice if code == voice.language_code else voice.model_copy(update={"language_code": code})


def audio_fields(voice: VoiceConfig) -> dict[str, Any]:
    """What of ``voice`` the audio depends on (everything but the speaker's label and colour and
    where the model runs)."""
    return voice.model_dump(exclude=set(DISPLAY_FIELDS | RUNTIME_FIELDS))


def beat_voice_names(config: VideoConfig) -> dict[str, str | None]:
    """Beat id -> the name of the voice that says it (the beat's ``voice``, else its scene's;
    ``None`` for the base voice), in video order."""
    out: dict[str, str | None] = {}
    for scene in config.scenes:
        for beat in scene.beats:
            name = beat.voice if beat.voice is not None else scene.voice
            out[beat.id] = None if name == DEFAULT_VOICE else name
    return out


def speaker_label(config: VideoConfig, name: str | None) -> str | None:
    """How subtitles name the speaker of voice ``name``: its ``label``; for a named voice
    without one its name (``dr_ana`` -> ``Dr ana``); ``None`` for a base voice without a label."""
    if name is None:
        return config.voice.label
    entry = config.voices[name]
    if entry.label is not None:
        return entry.label
    text = name.replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else name


def speaker_color(config: VideoConfig, name: str | None, theme: Theme) -> str:
    """The speaker's colour as hex: its ``color``; else for a named voice the palette colour
    of its position in ``voices:``, for the base voice the theme's ``text``."""
    if name is None:
        return theme.color(config.voice.color or "text")
    entry = config.voices[name]
    if entry.color is not None:
        return theme.color(entry.color)
    return theme.palette_color(list(config.voices).index(name))


def speaker_tags(config: VideoConfig, names: Mapping[str, str | None] | None = None) -> dict[str, str]:
    """Beat id -> the speaker label to show before the beat, for every beat (video order) whose
    voice differs from the previous beat's (the first beat included) and that has a label."""
    names = beat_voice_names(config) if names is None else names
    tags: dict[str, str] = {}
    previous: object = object()
    for beat_id, name in names.items():
        if name != previous:
            label = speaker_label(config, name)
            if label:
                tags[beat_id] = label
        previous = name
    return tags


def speaker_prefix(label: str) -> str:
    """The tag before a speaker's words in subtitles and captions: ``"Ana:"``."""
    return f"{label}:"


def voice_color_problems(config: VideoConfig, theme: Theme) -> list[Problem]:
    """``color`` values of ``voice`` / ``voices`` that are not theme colours."""
    problems = []
    entries: list[tuple[str, str | None]] = [("voice.color", config.voice.color)]
    entries += [(f"voices.{name}.color", entry.color) for name, entry in config.voices.items()]
    for where, color in entries:
        if color is not None:
            try:
                theme.color(color)
            except VidgenError as exc:
                problems.append(Problem(where, str(exc)))
    return problems


def voice_warnings(config: VideoConfig, origins: Mapping[str, Origin] | None = None) -> list[str]:
    """Named voices no scene or beat uses (``vidgen validate`` warns). A voice written in an
    included file (``origins``) is not reported: a shared cast's episode may leave some out;
    nor is any in a cut (``cut:``), which leaves out the lines of some on purpose."""
    from vidgen.includes import origin_of

    if config.cut is not None:
        return []
    used = set(beat_voice_names(config).values())
    return [
        f"voices: '{name}' is not used by any scene or beat"
        for name in config.voices
        if name not in used and origin_of(f"voices.{name}", origins or {}).file is None
    ]
