"""Narration a voice would read literally: Markdown, URLs, stage directions in brackets, tags, HTML
entities and placeholders left in a beat's text. ``vidgen validate`` and ``vidgen tts`` warn; the text is
never changed. No manim import."""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import TYPE_CHECKING, NamedTuple

from vidgen.delivery import cold_open_sources
from vidgen.emotions import EMOTION_WORDS
from vidgen.languages import language_matches
from vidgen.outline import ENTITY, entity_text
from vidgen.translation import filled_beats
from vidgen.variables import REFERENCE
from vidgen.voicesounds import VOICE_SOUNDS, is_tagged_voice

if TYPE_CHECKING:
    from vidgen.config import VoiceConfig
    from vidgen.project import Project

#: Fragments named in one warning, and the characters shown of each.
MAX_FRAGMENTS = 3
MAX_FRAGMENT_CHARS = 40

_BOLD_FIX = "remove the Markdown (for feeling use `emotion:`)"
_MARKDOWN_FIX = "remove the Markdown"
_URL_FIX = "write the address as it is spoken, or add a `pronunciation:` entry"
_PAUSE_FIX = "use the beat's `pause:`"
_SOUND_FIX = f"the sounds a voice can make are {', '.join(f'[{name}]' for name in VOICE_SOUNDS)}"
_TAG_FIX = "remove the tag"
_ENTITY_FIX = "write the character itself"
_PLACEHOLDER_FIX = "write the missing words"

_VARIABLE_FIX = "`vars:` has no such variable: check the name, or write the words"

#: A ``${name}`` left by a config with ``vars:``.
_VARIABLE = re.compile(r"\$\{[^{}]*\}?")
#: Not after a letter, digit or closing bracket (``x**2``, ``Hawai`i``); Chinese and Japanese put no space there.
_OPENS = r"(?<![0-9A-Za-z\u00c0-\u024f_)\]*`])"
_HTML_TAGS = "a|b|big|br|center|code|del|div|em|font|h[1-6]|hr|i|img|ins|li|mark|ol|p|pre|small|span|strike|strong|sub|sup|table|td|tr|u|ul"
_SSML_TAGS = "audio|break|emphasis|phoneme|prosody|say-as|speak"
_SSML = re.compile(rf"</?(?:{_SSML_TAGS})(?:\s[^<>]*)?/?>")
#: The kinds of fragment, leftmost match first: a link holds its URL.
_FRAGMENT = re.compile(
    rf"(?P<bold>{_OPENS}\*\*+(?=[^\s*])[^*]*(?<=[^\s*])\*\*+)"
    rf"|(?P<code>{_OPENS}(?P<ticks>`+)(?=[^\s`])[^`]+(?P=ticks)(?!`))"
    rf"|(?P<link>{_OPENS}!?\[[^\[\]]+\]\((?P<target>[^()\s]*)[^()]*\))"
    r"|(?P<footnote>\[\^(?!(?:\w-\w)+\])[^\[\]\s]+\])"   # not [^a-z]
    rf"|(?P<reference>{_OPENS}!?\[(?=[^\[\]]*[^\W\d_])[^\[\]]+\]\[\d+\])"
    r"|(?P<checkbox>(?m:^)[ \t]*(?:[-*+][ \t]+)?\[[ xX]\](?!\S))"
    r"|(?P<url>(?:https?://|\bwww\.)[^\s<>\"“”]+)"
    r"|(?P<bracket>(?<!\w)\[(?P<cue>[Pp]ause[ :]+\d[^\[\]]*|[^\W\d_][^\[\]\d_,.;:]*)\])"
    rf"|(?P<ssml>{_SSML.pattern})"
    rf"|(?P<html></?(?:{_HTML_TAGS})(?:\s+[\w-]+=[^<>]*)?\s*/?>)"
    rf"|(?P<entity>{ENTITY})"
    r"|(?P<placeholder>\b(?:TODO|TBD)\b)"
)
#: Kokoro's own markup: ``[word](/ipa/)`` and a stress change, ``[word](+1)``.
_KOKORO_TARGET = re.compile(r"/.+/|[+-]?[\d.]+")
_PAUSE_CUE = re.compile(r"(?:(?:short|long|brief|dramatic) )?(?:pause[sd]?|silence)|pause(?: for \w+|[ :]+\d.*)|pausa")
_NOISE_CUE = re.compile(
    r"(?:clears|clearing) (?:his |her |their )?throat|(?:laugh|cough|chuckl|sniff|sneez|snor|yawn|gulp|snort|gasp|sigh|giggl|groan)(?:e?s|ing)"
    r"|cough|chuckle|sniff|sneeze|yawn|gulp|snort|applause|(?:inhales|exhales|breathes)(?: \w+)?"
)
_SENTENCE_ENDS = ".!?…。！？"
_QUOTES = "\"'“”‘’«»„"
#: ``TODO`` as the thing being talked about: "TODO comments".
_TODO_NOUN = re.compile(r"\s+(?:lists?|items?|comments?|notes?|apps?|tags?|markers?)\b", re.IGNORECASE)
_TODO_AFTER = re.compile(r"\b(?:is|are|was|were)\s+$|[\[(]$")


class LiteralFragment(NamedTuple):
    """A part of a narration the voice reads as it is written, and what to do about it."""

    text: str
    fix: str


def literal_fragments(text: str, voice: VoiceConfig, language: str | None = None) -> list[LiteralFragment]:
    """The parts of ``text`` (pronunciation applied) that ``voice`` would read literally, in order,
    each once. What the voice may understand is left out."""
    found: dict[str, LiteralFragment] = {}
    for match in _FRAGMENT.finditer(text):
        fix = _fix(match, voice, language)
        if fix is not None:
            shown = match[0].rstrip(".,;:!?)'’»") if match.lastgroup == "url" else match[0].strip()
            found.setdefault(shown, LiteralFragment(shown, fix))
    return list(found.values())


def _fix(match: re.Match[str], voice: VoiceConfig, language: str | None) -> str | None:
    """What to do about a :data:`_FRAGMENT` match; ``None``: ``voice`` does not read it literally."""
    if match["bold"]:
        return _BOLD_FIX
    if match["code"] or match["footnote"] or match["reference"] or match["checkbox"]:
        return _MARKDOWN_FIX
    if match["link"]:
        return None if voice.provider == "kokoro" and _KOKORO_TARGET.fullmatch(match["target"]) else _MARKDOWN_FIX
    if match["url"]:
        return _URL_FIX
    if match["bracket"]:
        return None if _reads_cues(voice) else _cue_fix(match)
    if match["ssml"]:
        return _TAG_FIX if voice.provider == "kokoro" else None   # the others may read SSML
    if match["html"]:
        return _TAG_FIX
    if match["entity"]:
        in_ssml = voice.provider != "kokoro" and _SSML.search(match.string)   # "&" is written "&amp;" there
        return None if in_ssml or entity_text(match["entity"]) is None else _ENTITY_FIX
    return _PLACEHOLDER_FIX if _is_placeholder(match, voice, language) else None


def _reads_cues(voice: VoiceConfig) -> bool:
    """Whether ``voice`` may act on ``[warmly]``: ElevenLabs v3 and later, and OpenRouter's voices
    (some models do)."""
    return voice.provider == "openrouter" or is_tagged_voice(voice) or (
        voice.provider == "elevenlabs" and re.match(r"eleven_v\d", voice.model_id) is not None
    )


def _cue_fix(match: re.Match[str]) -> str | None:
    """What to use instead of a bracket that is a stage direction; ``None`` for other brackets, such
    as a word added to a quotation (``[the] model``)."""
    written = match["cue"].strip()
    cue = " ".join(written.lower().split())
    before = match.string[: match.start()].rstrip().rstrip(_QUOTES)
    after = match.string[match.end() :].lstrip().lstrip(_QUOTES)
    if _PAUSE_CUE.fullmatch(cue):
        return None if re.match(r"(?:button|key)\b", after) else _PAUSE_FIX
    if _NOISE_CUE.fullmatch(cue):
        return _SOUND_FIX
    if before and before[-1] not in _SENTENCE_ENDS:
        return None
    apart = not after or after[0].isupper()   # not the first word of the sentence after it
    if cue in EMOTION_WORDS and (apart or written[0].islower()):
        return f"use `emotion: {EMOTION_WORDS[cue]}`"
    if not apart:
        return None
    if cue.endswith("ly"):
        return "use `emotion:`"
    if not written[0].islower():
        return None
    return _PAUSE_FIX if cue == "beat" else _SOUND_FIX


def _is_placeholder(match: re.Match[str], voice: VoiceConfig, language: str | None) -> bool:
    """Whether ``TBD`` or ``TODO`` stands for text still to write. ``todo`` is a word of Spanish and
    Portuguese; elsewhere the narration may talk about a TODO."""
    if match[0] == "TBD":
        return True
    spoken = language or (voice.language_code if isinstance(voice.language_code, str) else None)
    if any(language_matches(tag, spoken) for tag in ("es", "pt", "gl")) or (voice.provider == "kokoro" and voice.lang in ("e", "p")):
        return False
    before, after = match.string[: match.start()], match.string[match.end() :]
    if _TODO_NOUN.match(after):
        return False
    starts = not before.strip() or before.rstrip()[-1] in _SENTENCE_ENDS
    return starts or after.startswith(":") or _TODO_AFTER.search(before) is not None


def _shown(fragment: str) -> str:
    """``fragment`` on one line, shortened, in quotes."""
    line = " ".join(fragment.split())
    return f"'{line if len(line) <= MAX_FRAGMENT_CHARS else line[: MAX_FRAGMENT_CHARS - 1] + '…'}'"


def _true_false_values(project: Project) -> dict[str, list[LiteralFragment]]:
    """Beat id -> the ``true`` / ``false`` that variables put in its text, usually a word YAML did
    not read as text (``country: NO``)."""
    flags = {name: str(value).lower() for name, value in project.config.vars.items() if isinstance(value, bool)}
    if not flags:
        return {}
    written, translated = filled_beats(project), project.translation.applied if project.translation is not None else {}
    found = {}
    for scene, beat in project.beats():
        _, text = translated.get(f"scenes.{scene.id}.beats.{beat.id}.text", ("", written.get(beat.id, "")))
        names = dict.fromkeys(ref[1] for ref in REFERENCE.finditer(text) if ref[1] in flags)
        found[beat.id] = [LiteralFragment(flags[name], f"YAML reads the value of `vars.{name}` as true/false: put the word in quotes") for name in names]
    return found


def narration_text_warnings(project: Project, beat_ids: Collection[str] | None = None) -> list[str]:
    """One warning for each beat (of ``beat_ids``; ``None``: every beat but a cold open's copies)
    whose voice may read parts of its text literally."""
    if beat_ids is None:
        beat_ids = {beat.id for _, beat in project.beats()} - cold_open_sources(project).keys()
    warnings = []
    true_false = _true_false_values(project)
    for _, beat in project.beats():
        if beat.id not in beat_ids:
            continue
        # not project.spoken(): the audio tags vidgen adds are for the voice
        spoken = project.pronounced(beat).spoken
        found = literal_fragments(spoken, project.beat_voice(beat.id), project.config.language)
        if project.config.vars:
            found = [*(LiteralFragment(text, _VARIABLE_FIX) for text in dict.fromkeys(_VARIABLE.findall(spoken))), *true_false.get(beat.id, []), *found]
        if not found:
            continue
        named = found[:MAX_FRAGMENTS]
        fixes = list(dict.fromkeys(fragment.fix for fragment in named))
        if _BOLD_FIX in fixes and _MARKDOWN_FIX in fixes:
            fixes.remove(_MARKDOWN_FIX)
        more = f" and {len(found) - len(named)} more" if len(found) > len(named) else ""
        texts = ", ".join(_shown(fragment.text) for fragment in named)
        warnings.append(f"beat {beat.id}: the voice may read {texts}{more} literally; {'; '.join(fixes)}")
    return warnings
