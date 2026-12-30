"""Text-to-speech: the provider seam and the audio cache status.

- :func:`get_provider` returns the provider for a ``voice`` config: ElevenLabs
  (:mod:`vidgen.tts.elevenlabs`, the default), OpenRouter (:mod:`vidgen.tts.openrouter`) or
  Kokoro on this computer (:mod:`vidgen.tts.kokoro`); one provider per video.
- :func:`audio_status` tells, without an API key, which beats have up-to-date, stale or missing
  audio, or the author's own recording; ``vidgen render`` uses it to warn and ``vidgen validate`` to summarise.
- :func:`vidgen.tts.run.run_tts` is the ``vidgen tts`` command.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Protocol

from vidgen.config import TTS_PROVIDERS, VoiceConfig
from vidgen.emotions import Prosody
from vidgen.errors import VidgenError
from vidgen.voices import ignored_voice_keys

if TYPE_CHECKING:
    from vidgen.project import Project

#: What to do with a beat that gives its voice nothing to say.
NOTHING_TO_SAY_FIX = (
    "for a silence, take the beat out and set `pause: S` (seconds) on the beat before it, or use a scene without beats and with a `duration`; "
    "to keep the beat, give it a silent recording named after it (`vidgen narration import BEAT_ID.wav`)"
)


class TTSProvider(Protocol):
    """What the TTS command needs from a provider. Constructing one never needs an API key.

    A provider that can say when each character is spoken also has ``synthesize_timed(text,
    previous_text=None, next_text=None) -> (audio, alignment | None)`` (``alignment``:
    ``{characters, character_start_times_seconds, character_end_times_seconds}``); ``vidgen
    tts`` calls it when ``voice.timestamps`` is on, or always when the provider's
    ``timings_included`` is true (Kokoro: the timings cost nothing), and stores the alignment
    next to the MP3 (:func:`vidgen.speech.write_alignment`)."""

    name: str

    def cache_key(self, text: str) -> str:
        """Hash written to ``<beat_id>.hash`` after generating ``text``."""

    def matches(self, text: str, stored: str) -> bool:
        """True if a stored hash means the audio for ``text`` is up to date."""

    def check_credentials(self) -> None:
        """Raise ``VidgenError`` (with setup instructions) if the API key is not available."""

    def synthesize(self, text: str, previous_text: str | None = None, next_text: str | None = None) -> bytes:
        """Audio bytes for ``text``; neighbours are context only. Raises ``VidgenError``."""


def get_provider(voice: VoiceConfig, emotion: Prosody | None = None) -> TTSProvider:
    """The provider for ``voice.provider`` (ElevenLabs, OpenRouter, or Kokoro on
    this computer) speaking with ``emotion``, through the
    voice's ``effect`` when it has one. Constructing one loads no model and needs no key."""
    provider = _plain_provider(voice, emotion)
    if voice.effect is None:
        return provider
    from vidgen.tts.effects import EffectProvider
    from vidgen.voice_effects import voice_effect

    effect = voice_effect(voice.effect)
    return provider if effect is None else EffectProvider(provider, effect)


def _plain_provider(voice: VoiceConfig, emotion: Prosody | None) -> TTSProvider:
    if voice.provider == "elevenlabs":
        from vidgen.tts.elevenlabs import ElevenLabsProvider

        return ElevenLabsProvider(voice, emotion=emotion)
    if voice.provider == "openrouter":
        from vidgen.tts.openrouter import OpenRouterTTSProvider

        return OpenRouterTTSProvider(voice, emotion=emotion)
    if voice.provider == "kokoro":
        from vidgen.tts.kokoro import KokoroProvider

        return KokoroProvider(voice, emotion=emotion)
    raise VidgenError(f"unknown voice provider {voice.provider!r}; available: {', '.join(TTS_PROVIDERS)}")


def tts_warnings(project: Project) -> list[str]:
    """What ``vidgen validate`` warns about the voices (no network): OpenRouter models and voices
    not in the bundled list, Kokoro voices not in its list or of another language, the Kokoro
    extra not installed, ``timestamps`` with a provider or language that returns no timings, own
    recordings not imported, not renamed after their line moved, of an older text or saved over vidgen's MP3, beats without current audio that say
    nothing, ``voice`` keys of a provider the project does not use."""
    from vidgen.delivery import cold_open_sources
    from vidgen.tts import kokoro
    from vidgen.tts.openrouter import model_warnings

    used = set(project.voice_names().values())
    names = [None, *(n for n in project.config.voices if n in used)]
    out = ignored_key_warnings(project)
    seen: set[str] = set()  # a named voice inheriting the base model says the same once
    for name in names:
        voice, where = project.voice(name), "voice" if name is None else f"voices.{name}"
        for warning in [*model_warnings(voice, where), *kokoro.voice_warnings(voice, where, project.config.language)]:
            said = warning.split(": ", 1)[-1]
            if said not in seen:
                seen.add(said)
                out.append(warning)
    statuses = audio_status(project)
    copies = cold_open_sources(project)
    unvoiced = {s.beat_id for s in statuses if s.state in ("missing", "stale") and s.moved_from is None} - copies.keys() - import_sources(project, statuses).keys()
    out += [
        f"beat {beat.id}: its text {beat.text!r} gives the voice nothing to say, so `vidgen tts` does not request its audio: {NOTHING_TO_SAY_FIX}"
        for _, beat in project.beats() if beat.id in unvoiced and project.says_nothing(beat)
    ]
    out += kokoro.install_warnings(project.voice(n) for n in names) + emotion_warnings(project)
    return out + recording_warnings(project, statuses)


def ignored_key_warnings(project: Project) -> list[str]:
    """One warning for each ``voice`` key (speed, instructions, lang...) of a provider the project
    does not use (:func:`vidgen.voices.ignored_voice_keys`)."""
    return [str(problem) for problem in project.attributed(ignored_voice_keys(project.config, project.base_config)[1])]


def speaks_emotion_by_name(voice: VoiceConfig) -> bool:
    """Whether ``voice`` speaks an emotion by its name only: ElevenLabs (an audio
    tag or voice settings) and OpenRouter models that take instructions (a sentence); Kokoro and
    the other OpenRouter models use its numbers."""
    from vidgen.tts.openrouter import takes_instructions

    return voice.provider == "elevenlabs" or (voice.provider == "openrouter" and takes_instructions(str(voice.model)))


def emotion_warnings(project: Project) -> list[str]:
    """What ``vidgen validate`` says about beats whose ``emotion`` their voice speaks only in
    part: numbers changed from a row where only the name counts (``narration.level_lines`` plays the
    gain with every voice), and OpenRouter models without instructions (speed, pitch and loudness only)."""
    from vidgen.emotions import EMOTIONS

    levelled = bool(project.config.narration.level_lines)
    numbers: list[str] = []
    no_instructions: dict[str, list[str]] = {}
    for beat_id, name in project.voice_names().items():
        emotion = project.beat_emotion(beat_id)
        if emotion is None:
            continue
        voice = project.voice(name)
        if speaks_emotion_by_name(voice):
            row = EMOTIONS[emotion.name]
            if emotion != (replace(row, gain=emotion.gain) if levelled else row):
                numbers.append(beat_id)
        elif voice.provider == "openrouter":
            no_instructions.setdefault(str(voice.model), []).append(beat_id)
    out: list[str] = []
    if numbers:
        out.append(
            f"emotion: ElevenLabs voices and OpenRouter models with instructions speak an emotion by its name only; "
            f"the numbers given for {_listed(numbers)} are ignored{', except the gain, which narration.level_lines plays' if levelled else ''} (Kokoro uses them)"
        )
    for model, beats in no_instructions.items():
        out.append(
            f"emotion: {model} takes no instructions, so the emotion of {_listed(beats)} changes only the speed, "
            "pitch and loudness of the audio, not its tone or pauses"
        )
    return out


def _listed(beat_ids: list[str]) -> str:
    """``a, b, c, d, e and 3 more``."""
    return ", ".join(beat_ids[:5]) + (f" and {len(beat_ids) - 5} more" if len(beat_ids) > 5 else "")


def beat_providers(project: Project) -> dict[str, TTSProvider]:
    """Beat id -> the provider of the beat's effective voice and emotion (one provider per voice and emotion), in video order."""
    made: dict[tuple[str | None, Prosody | None], TTSProvider] = {}
    out: dict[str, TTSProvider] = {}
    for beat_id, name in project.voice_names().items():
        voice = project.voice(name)
        key = (name, project.beat_emotion(beat_id))
        if key not in made:
            made[key] = get_provider(voice, key[1])
        out[beat_id] = made[key]
    return out


from vidgen.tts.cache import (  # noqa: E402
    BeatAudioStatus,
    audio_owner,
    audio_status,
    foreign_warnings,
    format_audio_summary,
    import_commands,
    import_sources,
    orphaned_audio,
    own_text_warnings,
    recording_warnings,
    voicing_commands,
)

__all__ = [
    "BeatAudioStatus",
    "TTSProvider",
    "audio_owner",
    "audio_status",
    "beat_providers",
    "foreign_warnings",
    "format_audio_summary",
    "get_provider",
    "ignored_key_warnings",
    "import_commands",
    "import_sources",
    "orphaned_audio",
    "own_text_warnings",
    "recording_warnings",
    "tts_warnings",
    "voicing_commands",
]
