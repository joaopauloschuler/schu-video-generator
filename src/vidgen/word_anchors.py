"""Actions timed to a spoken word: ``at: "@gradient"``.

A *word anchor* is the text ``@WORDS[#N][+S s | -S s]``: the ``N``-th time (default the first)
the beat says ``WORDS`` (one word or a few in a row, matched without case, accents, the
punctuation around them or the kind of apostrophe; in Chinese and Japanese any characters in a row, so words are looked for
in the text's :func:`~vidgen.text_units.timing_units`), moved by ``S`` seconds. :func:`parse_word_anchor` reads it,
:func:`find_words` finds it in a beat's words, :func:`anchor_fraction` turns its word's start
into the fraction of the beat's narration that a numeric ``at`` gives (of the time until the next
beat starts, when that one has ``overlap`` or ``interrupt``: an action runs at its fraction of it).
An action moved past the end of the line gets a fraction of 1 or more: it plays in the pause after
it, at most until :data:`PAUSE_MARGIN` before the next beat (:func:`latest_fraction`).

Where the word times come from: the beat's MP3 when it has one (the TTS provider's stored
alignment, else an estimate within the MP3's speech, :func:`vidgen.speech.beat_word_times`),
else the estimate from the text over the word-count length (``narration.words_per_second``),
so drafts, storyboards, ``vidgen direct`` and lint work before ``vidgen tts``. The config
resolves anchors with the estimate (:func:`time_beat_anchors`); a loaded project refines them
with its audio (:func:`retime_project_anchors`).

An overlay that starts at a word (``lower_third``'s ``at``) may name the beat first
(``intro_b2@gradient``); without it the anchor is the scene's first beat that says the word.
No manim import.
"""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple

from vidgen.text_units import CJK_LETTER, timing_units
from vidgen.textnorm import APOSTROPHES, fold

if TYPE_CHECKING:
    from vidgen.config import BeatConfig, SceneConfig, VideoConfig
    from vidgen.overlap import BeatWindow
    from vidgen.project import Project
    from vidgen.speech import WordTime

#: The largest fraction a word anchor resolves to within the line (a numeric ``at`` is below 1).
MAX_FRACTION = 0.999
#: Seconds before the next beat at which an action in the pause after the line starts at the latest.
PAUSE_MARGIN = 0.1
#: How many of a beat's words an "unknown word" message lists when none is close.
SHOWN_WORDS = 12
#: The same for Chinese and Japanese text: how many snippets, of up to how many characters.
SHOWN_SNIPPETS, SNIPPET_LENGTH = 5, 12
#: JSON-schema pattern of a word anchor as an action's ``at`` (the full check is :func:`parse_word_anchor`).
ACTION_ANCHOR_PATTERN = r"^\s*@"

_EDGE = ".,;:!?\"'()[]{}…“”‘’«»*、。，．！？：；（）「」『』【】〈〉《》〔〕［］｛｝｡､｢｣・〜～।॥—–―-"
# timing_units keeps characters around a straight quote together (型"很): the anchor may name either side.
_INNER_QUOTE = re.compile(f"(?<={CJK_LETTER.pattern})[\"']+|[\"']+(?={CJK_LETTER.pattern})")
_ANCHOR = re.compile(
    r"^(?P<beat>[A-Za-z0-9_]+)?@(?P<words>(?:[^@#]|#(?!\d))*?)(?:#(?P<occurrence>\d+))?"
    r"(?:\s*(?P<sign>[+-])\s*(?P<seconds>\d+(?:\.\d+)?|\.\d+)\s*s)?\s*$",
    re.S,
)
_EXAMPLES = '"@gradient", "@gradient#2" (its second time), "@gradient+0.3s" or "@learning rate-0.2s"'


class WordAnchor(NamedTuple):
    """A parsed word anchor: the words to find (as written), which time they are said (from 1),
    seconds to move from the first word's start, and the beat it is in (``None``: the action's
    own beat, or for an overlay the scene's first beat that says them)."""

    words: tuple[str, ...]
    occurrence: int = 1
    offset: float = 0.0
    beat: str | None = None

    def describe(self) -> str:
        """``"learning rate"`` (``#2``, ``+0.3 s`` when given), for messages."""
        text = f'"{" ".join(self.words)}"'
        if self.occurrence != 1:
            text += f" #{self.occurrence}"
        if self.offset:
            text += f" {self.offset:+g} s"
        return text


def is_word_anchor(value: object) -> bool:
    """Whether ``value`` is written as a word anchor (a text with ``@``)."""
    return isinstance(value, str) and "@" in value


def parse_word_anchor(text: str, *, beat_allowed: bool = False) -> WordAnchor:
    """``text`` as a :class:`WordAnchor`; ``beat_allowed``: it may start with a beat id
    (``intro_b2@gradient``, for an overlay). Raises ``ValueError`` with an example on bad syntax."""
    match = _ANCHOR.match(text.strip())
    if match is None:
        raise ValueError(f"{text!r}: a word anchor is @WORD, @WORD#N and an optional offset in seconds, e.g. {_EXAMPLES}")
    beat = match.group("beat")
    if beat is not None and not beat_allowed:
        raise ValueError(f"{text!r}: an action's word is in its own beat; write {text.strip()[len(beat):]!r} (or move the action to beat '{beat}')")
    words = tuple(w for w in (_core(w) for w in match.group("words").split()) if w)
    if not words:
        raise ValueError(f"{text!r}: which word? write the word after @, e.g. {_EXAMPLES}")
    occurrence = int(match.group("occurrence") or 1)
    if occurrence < 1:
        raise ValueError(f"{text!r}: #N counts from 1 (#1 is the first time the word is said)")
    seconds = float(match.group("seconds") or 0.0)
    return WordAnchor(words, occurrence, -seconds if match.group("sign") == "-" else seconds, beat)


def _core(word: str) -> str:
    """``word`` without the punctuation around it, but with a number's minus sign (``-5``)."""
    core = word.strip(_EDGE)
    return f"-{core}" if core[:1].isdigit() and re.search(r"(?<!-)-$", word[: word.index(core)]) else core


def _key(word: str) -> str:
    """What two words that match have in common. ``fold`` would drop the marks of kana (か = が)."""
    core = _core(word.translate(APOSTROPHES))
    return unicodedata.normalize("NFKC", core).casefold() if CJK_LETTER.search(core) else fold(core)


def _keys(units: Sequence[str]) -> list[tuple[int, str]]:
    """The :func:`_key` of every unit with the unit's index, without units of punctuation alone."""
    return [(i, key) for i, unit in enumerate(units) for piece in _INNER_QUOTE.split(unit) if (key := _key(piece))]


def _matches(anchor: WordAnchor, words: Sequence[str]) -> list[int]:
    """Indexes of ``words`` where the anchor's words start, in order."""
    want = [key for _, key in _keys(timing_units(" ".join(anchor.words)))]
    owners_and_keys = _keys(words)
    keys = [key for _, key in owners_and_keys]
    n = len(want)
    if n == 0:
        return []
    return [owners_and_keys[i][0] for i in range(len(keys) - n + 1) if keys[i : i + n] == want]


def _snippets(words: Sequence[str]) -> list[str]:
    """Timing units joined again, cut after punctuation and at :data:`SNIPPET_LENGTH` characters."""
    snippets: list[str] = []
    ended = True
    for word in words:
        spaced = snippets and not (CJK_LETTER.search(snippets[-1][-1:]) or CJK_LETTER.search(word[:1]))
        joined = f"{snippets[-1]} {word}" if spaced else (snippets[-1] + word if snippets else word)
        if ended or word[0] in _EDGE or len(joined) > SNIPPET_LENGTH:
            snippets.append(word)
        else:
            snippets[-1] = joined
        ended = word[-1] in _EDGE
    return list(dict.fromkeys(core for core in map(_core, snippets) if core))


def nearby_words(anchor: WordAnchor, words: Sequence[str]) -> str:
    """``words like it: ...`` (words of ``words`` that look like the anchor's first word), else
    ``its words: ...`` (the first :data:`SHOWN_WORDS` distinct words), for an "unknown word" message.
    Chinese and Japanese text: ``its text: ...``, short snippets, those most like the anchor first."""
    distinct = list(dict.fromkeys(_core(w) for w in words if _core(w)))
    by_key: dict[str, str] = {}
    for word in distinct:
        by_key.setdefault(_key(word), word)
    close = difflib.get_close_matches(_key(anchor.words[0]), list(by_key), n=5, cutoff=0.6)
    unspaced = any(CJK_LETTER.search(w) for w in words)
    if close and not (unspaced and CJK_LETTER.search(anchor.words[0])):
        return "words like it: " + ", ".join(by_key[k] for k in close)
    if unspaced:
        wanted = set("".join(map(_key, anchor.words)))
        snippets = sorted(_snippets(words), key=lambda snippet: -len(wanted & set(_key(snippet))))
        return "its text: " + ", ".join(snippets[:SHOWN_SNIPPETS]) + (", ..." if len(snippets) > SHOWN_SNIPPETS else "")
    return "its words: " + (", ".join(distinct[:SHOWN_WORDS]) + (", ..." if len(distinct) > SHOWN_WORDS else "") or "none")


def find_words(anchor: WordAnchor, words: Sequence[str], beat_id: str) -> int:
    """Index in ``words`` (the :func:`~vidgen.text_units.timing_units` of a beat's text) of the first word of the anchor's
    ``occurrence``-th match; ``ValueError`` naming the beat and listing nearby words when the
    beat does not say it (that often)."""
    found = _matches(anchor, words)
    said = f'"{" ".join(anchor.words)}"'
    if not found:
        raise ValueError(f"beat '{beat_id}' does not say {said} ({nearby_words(anchor, words)})")
    if anchor.occurrence > len(found):
        times = "once" if len(found) == 1 else f"{len(found)} times"
        raise ValueError(f"beat '{beat_id}' says {said} {times}, so there is no #{anchor.occurrence}")
    return found[anchor.occurrence - 1]


def latest_fraction(body: float, window: float) -> float:
    """The largest fraction of ``body`` seconds an action of a beat gets that lasts ``window`` seconds with
    its pause: :data:`PAUSE_MARGIN` before the window ends, but at least :data:`MAX_FRACTION`."""
    return max(MAX_FRACTION, (window - PAUSE_MARGIN) / body) if body > 0 else MAX_FRACTION


def anchor_fraction(anchor: WordAnchor, index: int, times: Sequence[WordTime], seconds: float, window: float | None = None) -> float:
    """The fraction of ``seconds`` from the beat's start (``times``: its words from there) where the word
    at ``index`` starts, moved by the anchor's offset, within 0..:data:`MAX_FRACTION`; with ``window``, the
    seconds to the next beat, a positive offset reaches into the pause (:func:`latest_fraction`)."""
    if seconds <= 0 or index >= len(times):
        return 0.0
    latest = MAX_FRACTION if window is None or anchor.offset <= 0 else latest_fraction(seconds, window)
    return min(max((times[index].start + anchor.offset) / seconds, 0.0), latest)


def estimated_times(text: str, seconds: float, language: str | None = None) -> list[WordTime]:
    """The :func:`~vidgen.text_units.timing_units` of ``text`` spread over ``seconds`` by their syllables (no audio yet)."""
    from vidgen.speech import estimate_word_times

    return estimate_word_times(timing_units(text), 0.0, seconds, language)


def time_beat_anchors(beat: BeatConfig, times: Sequence[WordTime] | None, seconds: float, window: BeatWindow | None = None) -> None:
    """Set ``at`` of the beat's word-anchored actions to their fraction, from the ``times`` of
    its :func:`~vidgen.text_units.timing_units` over ``seconds`` (``None``: estimated from the text over ``seconds``).
    ``window``: its ``body`` is the seconds the fractions are of, its ``window`` how far an offset can
    move them (default: ``seconds``, no pause). Actions pinned after the line (:func:`pin_after_lines`) are timed too.
    The anchor stays in :attr:`~vidgen.config.ActionConfig.anchor`. ``ValueError`` when the beat does not say a word."""
    body, whole = (seconds, seconds) if window is None else (window.body, window.window)
    for act in beat.actions:
        if act.after_line is not None and body > 0:
            act.set_fraction(min(1 + act.after_line / body, latest_fraction(body, whole)))
    anchored = [act for act in beat.actions if act.anchor is not None]
    if not anchored:
        return
    words = timing_units(beat.text)
    if times is None or len(times) != len(words):
        times = estimated_times(beat.text, seconds)
    for k, act in enumerate(anchored):
        anchor = parse_word_anchor(act.anchor or "")
        try:
            index = find_words(anchor, words, beat.id)
        except ValueError as exc:
            raise ValueError(f"actions: {act.describe()} at {act.anchor!r}: {exc}") from None
        act.set_fraction(anchor_fraction(anchor, index, times, body, whole))


def time_config_anchors(config: VideoConfig) -> None:
    """Resolve every word anchor of ``config`` with the estimate in its language and
    ``narration.words_per_second`` (:func:`time_beat_anchors`)."""
    wps, language = config.narration.words_per_second, config.language
    for scene in config.scenes:
        for k, beat in enumerate(scene.beats):
            if any(act.follows_line for act in beat.actions):
                from vidgen.overlap import estimated_window

                seconds = beat.estimated_duration(wps)
                window = estimated_window(scene, k, config.narration)
                time_beat_anchors(beat, estimated_times(beat.text, seconds, language), seconds, window)


def beat_words(project: Project, beat: BeatConfig, seconds: float | None = None, units: bool = False) -> tuple[float, list[WordTime]]:
    """A beat's narration length (``seconds``, else its MP3's, else the word-count estimate)
    and its word times from its start: the stored alignment, else estimated within the MP3's
    speech or over the length (:func:`vidgen.speech.beat_word_times`, with the beat's spoken
    form: pronunciation, voice sounds). ``units``: times of its :func:`~vidgen.text_units.timing_units`,
    which :func:`find_words` counts in, instead of its words between spaces."""
    from vidgen.speech import audio_duration, beat_word_times

    mp3 = project.narration_mp3(beat.id)
    if seconds is None:
        seconds = audio_duration(mp3) if mp3.is_file() else beat.estimated_duration(project.config.narration.words_per_second)
    spoken = project.spoken(beat)
    return seconds, beat_word_times(mp3.parent, beat.id, beat.text, 0.0, seconds, spoken, project.config.language, units)


def _audio_window(project: Project, scene: SceneConfig, k: int, seconds: float) -> BeatWindow:
    """The window of beat ``k`` of ``scene``, whose narration lasts ``seconds``: it depends on how the next
    beat joins it, not on that one's length."""
    from vidgen.overlap import window_of
    from vidgen.videoplan import beat_seconds

    near = [beat.id for beat in scene.beats[k : k + 2]]

    def length(beat: BeatConfig) -> float:   # the next beat's is not needed, so its recording is not read
        return seconds if beat.id in near else beat_seconds(project, beat.id, beat.text)

    return window_of(project, scene, k, length)


def retime_project_anchors(project: Project) -> None:
    """Re-resolve the word anchors of the project's beats that have an MP3 from that audio's
    word times (the config resolved them from the text alone)."""
    for scene in project.config.scenes:
        for k, beat in enumerate(scene.beats):
            if any(act.follows_line for act in beat.actions) and project.narration_mp3(beat.id).is_file():
                seconds, times = beat_words(project, beat, units=True)
                time_beat_anchors(beat, times, seconds, _audio_window(project, scene, k, seconds))


def word_anchor_warnings(project: Project) -> list[str]:
    """``vidgen validate`` warnings: an action whose word anchor's offset moves it past the end of its
    beat, pause included (by the beat's MP3 when there is one, else by the estimate)."""
    out = []
    for scene in project.config.scenes:
        for k, beat in enumerate(scene.beats):
            anchors = [(act, parse_word_anchor(act.anchor)) for act in beat.actions if act.anchor is not None]
            late = [(act, anchor) for act, anchor in anchors if anchor.offset > 0]
            if not late:
                continue
            seconds, times = beat_words(project, beat, units=True)
            window = _audio_window(project, scene, k, seconds)
            for act, anchor in late:
                moment = times[find_words(anchor, timing_units(beat.text), beat.id)].start + anchor.offset
                if moment <= window.window:
                    continue
                pause = math.ceil((moment + PAUSE_MARGIN - window.body) * 10) / 10
                has_set_end = k + 1 < len(scene.beats) and scene.beats[k + 1].start is not None
                longer = f"or '{scene.beats[k + 1].id}' a later start:" if has_set_end else "" if window.joined else f"or the beat a longer pause (pause: {pause:g})"
                out.append(
                    f"scene '{scene.id}' beat '{beat.id}': {act.describe()} at {act.anchor!r} falls {moment - window.window:.2f} s after the beat's end, "
                    "so it plays just before that end; give the anchor a smaller offset" + (longer and f" {longer}")
                )
    return out


def translated_beats(project: Project) -> dict[str, BeatConfig]:
    """The source beat of every beat whose text the project's ``translations:`` replaced, by id."""
    source = {beat.id: beat for scene in project.source_config.scenes for beat in scene.beats}
    return {beat.id: source[beat.id] for _, beat in project.beats() if beat.id in source and source[beat.id].text != beat.text}


def _source_fraction(anchor: WordAnchor, index: int, beat: BeatConfig, config: VideoConfig) -> float:
    """The estimated fraction of a source ``beat`` of ``config`` where its word at ``index`` starts, moved by the anchor's offset."""
    seconds = beat.estimated_duration(config.narration.words_per_second)
    return anchor_fraction(anchor, index, estimated_times(beat.text, seconds, config.language), seconds)


def locate_word_anchor(project: Project, scene_id: str, anchor: WordAnchor, beats: Sequence[tuple[str, float | None]]) -> tuple[str, float]:
    """Where a word anchor (an overlay's ``at``, say) is in a scene: ``(beat id, seconds from
    that beat's start)``. ``beats`` are the scene's beats with their narration seconds (``None``: the MP3's,
    else the estimate); the anchor's beat,
    else the first that says the words (``#N`` counts over the scene). Words only the source texts of
    translated beats say keep their moment there, as a fraction of the line. ``ValueError`` when no beat says them."""
    quoted = f'"{" ".join(anchor.words)}"'
    if not beats and anchor.beat is None:
        raise ValueError(f"at: scene '{scene_id}' has no beats, so nothing in it says {quoted}; give seconds from the scene's start")
    narration = {b: seconds for b, seconds in beats if anchor.beat is None or b == anchor.beat}
    if not narration:
        raise ValueError(f"at: scene '{scene_id}' has no beat '{anchor.beat}' (beats: {', '.join(b for b, _ in beats) or 'none'})")
    own = {beat_id: project.beat(beat_id) for beat_id in narration}
    said = _matches_in_beats(anchor, own.values())
    sources: dict[str, BeatConfig] = {}
    found = said
    if len(said) < anchor.occurrence:
        sources = {beat_id: beat for beat_id, beat in translated_beats(project).items() if beat_id in own}
        found = _matches_in_beats(anchor, {**own, **sources}.values()) if sources else said
    if len(found) >= anchor.occurrence:
        beat_id, index = found[anchor.occurrence - 1]
        seconds, times = beat_words(project, own[beat_id], narration[beat_id], units=True)
        if beat_id in sources:
            return beat_id, _source_fraction(anchor, index, sources[beat_id], project.source_config) * seconds
        start = times[index].start if index < len(times) else 0.0
        return beat_id, min(max(start + anchor.offset, 0.0), seconds)
    where = f"beat '{anchor.beat}'" if anchor.beat else f"scene '{scene_id}'"
    if said:
        raise ValueError(f"at: {where} says {quoted} {'once' if len(said) == 1 else f'{len(said)} times'}, so there is no #{anchor.occurrence}")
    words = [w for beat in own.values() for w in timing_units(beat.text)]
    raise ValueError(f"at: {where} does not say {quoted} ({nearby_words(anchor, words)})")


def _matches_in_beats(anchor: WordAnchor, beats: Iterable[BeatConfig]) -> list[tuple[str, int]]:
    """``(beat id, index of the word)`` of every time the ``beats`` say the anchor's words, in order."""
    return [(beat.id, index) for beat in beats for index in _matches(anchor, timing_units(beat.text))]


def pin_translated_anchors(translated: dict[str, Any], source: dict[str, Any], config: VideoConfig) -> None:
    """In the raw ``translated`` config (``translations:`` applied to ``source``), replace each
    word anchor of a beat whose text was translated (its actions, sting, motif and ambience changes)
    by the fraction it has in the source ``config`` (the translated text says other words; the moment stays where it was).
    An action in the pause after the line gets the line's end here, its moment from :func:`pin_after_lines`."""
    pairs = zip(_list(translated.get("scenes")), _list(source.get("scenes")), config.scenes)
    for raw_scene, src_scene, scene in pairs:
        for raw_beat, src_beat, beat in zip(_list(_get(raw_scene, "beats")), _list(_get(src_scene, "beats")), scene.beats):
            if not isinstance(raw_beat, dict) or _get(raw_beat, "text") == _get(src_beat, "text"):
                continue
            for raw_action, action in zip(_list(raw_beat.get("actions")), beat.actions):
                if isinstance(raw_action, dict) and is_word_anchor(raw_action.get("at")):
                    raw_action["at"] = min(round(action.fraction, 4), MAX_FRACTION)
            for key in ("sting", "motif", "ambience"):
                cue = raw_beat.get(key)
                if isinstance(cue, list):
                    raw_beat[key] = [_pinned_cue(change, beat, config) for change in cue]
                elif cue is not None:
                    raw_beat[key] = _pinned_cue(cue, beat, config)


def pin_after_lines(translated: VideoConfig, source: VideoConfig) -> None:
    """Keep the actions that :func:`pin_translated_anchors` pinned as many seconds after their
    ``translated`` line as they play after the ``source`` line, and time them."""
    for scene, source_scene in zip(translated.scenes, source.scenes):
        for beat, source_beat in zip(scene.beats, source_scene.beats):
            seconds = source_beat.estimated_duration(source.narration.words_per_second)
            for action, source_action in zip(beat.actions, source_beat.actions):
                if source_action.fraction > 1 and action.anchor is None:
                    action.pin_after_line((source_action.fraction - 1) * seconds)
    time_config_anchors(translated)


def _pinned_cue(cue: Any, beat: BeatConfig, config: VideoConfig) -> Any:
    """A raw sting, motif or ambience change with its word anchor as a fraction of the source ``beat``.
    A copy: a YAML alias may share the mapping with other beats."""
    at = _get(cue, "at")
    if not is_word_anchor(at):
        return cue
    anchor = parse_word_anchor(at)
    index = find_words(anchor, timing_units(beat.text), beat.id)
    return {**cue, "at": round(_source_fraction(anchor, index, beat, config), 4)}


def _get(node: Any, key: str) -> Any:
    return node.get(key) if isinstance(node, dict) else None


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
