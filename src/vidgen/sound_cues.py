"""Descriptions of sounds and music in the subtitle files (``subtitles: {sounds: true}``), so
that viewers who hear nothing can follow the story: ``[thunder rumbles]``, ``[calm music]``.

:func:`heard_sounds` reads what plays when from the combined timings (each scene's ``sfx``, the
``mix`` report's music and ambience) and the beats' voice sounds; :func:`with_sounds` puts the
descriptions among the spoken cues, whose times never change. No scene reads any of this.
"""

from __future__ import annotations

import difflib
import logging
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, NamedTuple

from vidgen.ambience import merge_spans
from vidgen.config import SceneMusic
from vidgen.languages import primary_language
from vidgen.subtitles import LINE_WIDTH, Cue
from vidgen.text_units import text_columns

if TYPE_CHECKING:
    from vidgen.config import VideoConfig
    from vidgen.project import Project

log = logging.getLogger("vidgen.subtitles")

#: The key of ``sound_names`` for music without a name of its own there (files, project pieces).
MUSIC = "music"

#: What each sound, voice sound, ambience bed, music bed and mood is called; ``None``: not
#: described (it accents the picture and tells nothing).
SOUND_TEXTS: dict[str, str | None] = {
    **dict.fromkeys(("whoosh", "swoosh", "pop", "click", "tick", "typing", "riser", "chime", "success", "error", "thud", "coin", "twinkle")),
    **dict.fromkeys(("footstep", "step_grass", "step_gravel", "step_wood", "step_stone"), "footsteps"),
    "boing": "cartoon boing",
    "bell": "bicycle bell rings",
    "engine": "engine runs",
    "brakes": "brakes squeal",
    "burner": "gas burner roars",
    "launch": "rocket launches",
    "phone": "phone rings",
    "thunder": "thunder rumbles",
    "creak": "door creaks",
    "knock": "knocking on door",
    "unlock": "lock clicks open",
    "splash": "splash",
    "sting_reveal": "triumphant fanfare",
    "sting_comic": "comic drum sting",
    "sting_sad": "sad trombone",
    "crackle": "electricity crackles",
    "drone": "eerie drone",
    "slam": "metal door slams",
    **dict.fromkeys(("slide_whistle", "slide_whistle_down"), "slide whistle"),
    "referee_whistle": "referee's whistle blows",
    # voice sounds (gasp, sigh and beep are sounds too)
    "gasp": "gasps",
    "hmm": "hmm",
    "laugh": "laughs",
    "sigh": "sighs",
    "giggle": "giggles",
    "groan": "groans",
    "beep": "beeps",
    # ambience beds (hum and alarm are sounds too)
    "rain": "rain",
    "fire": "fire crackles",
    "birdsong": "birds sing",
    "city": "city traffic",
    "room_tone": None,
    "crickets": "crickets chirp",
    "hum": "electronic hum",
    "alarm": "alarm blares",
    "crowd": "crowd murmurs",
    # music beds
    MUSIC: "music",
    "calm": "calm music",
    "pulse": "soft rhythmic music",
    "bright": "bright music",
    "cartoon": "playful music",
    "lullaby": "gentle lullaby",
    "discovery": "steady, driving music",
    "breakthrough": "music building to a high point",
    "enigma": "dark, mysterious music",
    "momentum": "energetic music",
    "lab": "modern electronic music",
    "ascent": "uplifting trance music",
    "horizon": "uplifting trance music",
    "beacon": "cosmic music",
    "neon": "synthwave music",
    "tidewater": "hopeful music",
    "skyline": "energetic dance music",
    "time_of_flight": "curious electronic music",
    # moods of composed music (calm is a bed too)
    "focused": "focused music",
    "curious": "curious music",
    "upbeat": "upbeat music",
    "playful": "playful music",
    "sleepy": "sleepy music",
    "tense": "tense music",
    "triumphant": "triumphant music",
}

#: The same description again less than this many seconds after the sound stopped is left out.
REPEAT_GAP = 5.0
#: Shortest and longest cue of descriptions alone, in seconds.
MIN_SECONDS, MAX_SECONDS = 1.0, 3.0
#: Music and ambience that start under speech wait this long for a pause to be described in.
BACKGROUND_WAIT = 10.0
#: A description that does not fit on a line with the others moves at most this many seconds on.
FULL_LINE_WAIT = 10.0
#: Sounds and music turned down to this level (dB) or lower are not heard, so not described.
INAUDIBLE_DB = -40.0


class HeardSound(NamedTuple):
    """A described sound: ``start`` to ``end`` (seconds) and its ``text``; ``is_background``:
    music or ambience; ``line``: start and end of the spoken line it belongs to."""

    start: float
    end: float
    text: str
    is_background: bool = False
    line: tuple[float, float] | None = None


# ----- names -----------------------------------------------------------------------------------------


def _music_name(source: str) -> str:
    """The name of a bed, file (``assets/music/storm.mp3``: ``storm``) or project piece."""
    return PurePosixPath(source).stem


def config_problems(config: VideoConfig, root: Path | None) -> list[tuple[str, str]]:
    """``(location, message)`` of each name in ``subtitles.sound_names`` that the project has no sound for."""
    if not config.subtitles.sound_names:
        return []
    from vidgen.music_pieces import project_pieces
    from vidgen.sfx import project_sounds

    sources = [cue.source for cue in config.music_cues] + [theme.source for theme in config.score.themes.values()]
    music = {_music_name(source) for source in [*sources, *project_pieces(root)] if source is not None}
    known = [*SOUND_TEXTS, *project_sounds(root), *config.score.themes, *sorted(music)]
    found = []
    for name in config.subtitles.sound_names:
        if name not in known:
            close = difflib.get_close_matches(name, known, n=2)
            guess = f"; did you mean {' or '.join(repr(c) for c in close)}?" if close else ""
            found.append((f"subtitles.sound_names.{name}", f"no sound or music is called '{name}'{guess} (vidgen list-sfx, vidgen list-music)"))
    return found


@dataclass
class _Names:
    """What the sounds are called: ``given`` (``sound_names``) before :data:`SOUND_TEXTS`, which
    is English (not ``is_english``: the sounds without a given name are ``missing``)."""

    given: Mapping[str, str | None]
    is_english: bool
    missing: dict[str, None] = field(default_factory=dict)

    def text(self, names: Sequence[str], own: str | None) -> str | None:
        """The description of a sound that ``sound_names`` may call any of ``names`` (the most
        particular first); ``own``: the English one it has without a given name."""
        for name in names:
            if name in self.given:
                return self.given[name]
        if own is None or self.is_english:
            return own
        self.missing[names[0]] = None
        return None


# ----- what is heard ---------------------------------------------------------------------------------


def _effects(project: Project, timings: Mapping[str, Any], names: _Names) -> Iterator[HeardSound]:
    """The scenes' sound effects (stings and generated voice sounds too)."""
    from vidgen.sfx import BUILTIN_SOUNDS, RATE, SfxEvent, SoundLibrary

    library = SoundLibrary(project.root)
    lines = {beat["id"]: (float(beat["start"]), float(beat["end"])) for scene in timings["scenes"] for beat in scene["beats"]}
    for scene in timings["scenes"]:
        for event in map(SfxEvent.from_json, scene.get("sfx", [])):
            if event.gain + project.config.sfx.gain <= INAUDIBLE_DB:
                continue
            # a project's sound is not the bed of the same name (assets/sfx/neon.wav)
            own = SOUND_TEXTS[event.sound] if event.sound in BUILTIN_SOUNDS else event.sound.replace("_", " ").replace("-", " ")
            text = names.text([event.sound], own)
            if text is None:
                continue
            # a project's sound file may be gone since the render (vidgen subtitles)
            seconds = len(library.audio(event.sound, event.params)) / RATE if library.knows(event.sound) else 0.0
            start = max(event.time - (seconds if event.align == "end" else 0.0), 0.0)
            if start < timings["duration"]:
                yield HeardSound(start, start + seconds, text, line=lines.get(event.beat or ""))


def _said_sounds(project: Project, timings: Mapping[str, Any], names: _Names) -> Iterator[HeardSound]:
    """The voice sounds the TTS says (``[laugh]``); the generated ones are sound effects."""
    from vidgen.voicesounds import beat_sound_spans

    beats = {beat.id: beat for _, beat in project.beats()}
    interrupted = project.interrupted_lines()
    for scene in timings["scenes"]:
        for timed in scene["beats"]:
            beat = beats.get(timed["id"])
            if beat is None or not beat.voice_sounds:
                continue
            start, end = float(timed["start"]), float(timed["end"])
            for span in beat_sound_spans(project, beat, max(end - start, interrupted.get(beat.id, 0.0))):
                if span.generated or (beat.id in interrupted and start + span.start >= end):   # after the cut of the line
                    continue
                text = names.text([span.kind], SOUND_TEXTS[span.kind])
                if text is not None:
                    yield HeardSound(min(start + span.start, end), min(start + span.end, end), text, line=(start, end))


def _background(project: Project, timings: Mapping[str, Any], names: _Names) -> Iterator[HeardSound]:
    """The music, scene by scene (``music: false`` is silent, a scene's ``mood`` its own), and the
    ambience beds."""
    from vidgen.music import is_bed
    from vidgen.scoring import resolve

    mix = timings.get("mix") or {}
    for entry in mix.get("ambience", []):
        text = names.text([entry["bed"]], SOUND_TEXTS[entry["bed"]])
        if text is not None:
            yield HeardSound(float(entry["start"]), float(entry["end"]), text, True)
    scenes = [(spec.music, float(scene["start"])) for spec, scene in zip(project.config.scenes, timings["scenes"])]
    ends = [start for _, start in scenes[1:]] + [float(timings["duration"])]
    for entry in mix.get("music", []):
        played = resolve(project.config, entry["theme"]).source if "theme" in entry else entry["source"]
        composed = played.startswith("compose: ")
        for (setting, scene_start), scene_end in zip(scenes, ends):
            start, end = max(float(entry["start"]), scene_start), min(float(entry["end"]), scene_end)
            level = entry.get("volume", 0.0) + (setting.volume if isinstance(setting, SceneMusic) else 0.0)
            if setting is False or end <= start or level <= INAUDIBLE_DB:
                continue
            source = _music_name(played)
            if composed:
                source = (setting.mood if isinstance(setting, SceneMusic) else None) or played.split()[1]
            has_words = composed or is_bed(played)   # a file or a project piece is just "music"
            text = names.text([*([entry["theme"]] if "theme" in entry else []), source, *([] if has_words else [MUSIC])],
                              SOUND_TEXTS[source if has_words else MUSIC])
            if text is not None:
                yield HeardSound(start, end, text, True)


def without_repeats(heard: Iterable[HeardSound]) -> list[HeardSound]:
    """``heard`` in time order, sounds with one text less than :data:`REPEAT_GAP` apart as one."""
    runs: list[HeardSound] = []
    last: dict[str, int] = {}
    for sound in sorted(heard, key=lambda h: h.start):
        k = last.get(sound.text)
        if k is not None and sound.start - runs[k].end < REPEAT_GAP:
            runs[k] = runs[k]._replace(end=max(runs[k].end, sound.end))
        else:
            last[sound.text] = len(runs)
            runs.append(sound)
    return runs


def heard_sounds(project: Project, timings: Mapping[str, Any], config: VideoConfig | None = None) -> list[HeardSound]:
    """The sounds to describe in the video with the combined ``timings``, repeats included: none
    unless ``subtitles.sounds`` is on and the video has audio. ``config`` (default the
    project's): whose settings, names and language they get (a translation's); in another language
    than English only the sounds in ``sound_names`` are described and a warning lists the others."""
    config = project.config if config is None else config
    if not config.subtitles.sounds or not timings.get("audio"):
        return []
    names = _Names(config.subtitles.sound_names, primary_language(config.language) == "en")
    heard = [*_effects(project, timings, names), *_said_sounds(project, timings, names), *_background(project, timings, names)]
    if names.missing:
        log.warning("subtitles.sounds: the subtitles do not describe %s: the built-in descriptions are English; name them in subtitles.sound_names "
                    "(language %s)", ", ".join(names.missing), config.language)
    return heard


def sounds_between(heard: Iterable[HeardSound], start: float, end: float) -> list[HeardSound]:
    """The sounds of a part ``start`` to ``end`` of the audio, at that part's times: those that
    begin in it and the music and ambience already playing."""
    return [
        HeardSound(max(h.start, start) - start, min(h.end, end) - start, h.text, h.is_background,
                   None if h.line is None else (h.line[0] - start, h.line[1] - start))
        for h in heard
        if h.start < end and (h.start >= start or (h.is_background and h.end > start))
    ]


# ----- where the descriptions go ---------------------------------------------------------------------


def _joined(texts: list[str], text: str) -> bool:
    """Add ``text`` to the ``texts`` in one pair of brackets, unless it is there; ``False`` when it
    does not fit on their line."""
    if text in texts:
        return True
    if texts and text_columns(", ".join([*texts, text])) + 2 > LINE_WIDTH:
        return False
    texts.append(text)
    return True


@dataclass
class _Pause:
    """Time without speech; ``descriptions``: start and texts of each cue of its own in it."""

    start: float
    end: float
    descriptions: list[tuple[float, list[str]]] = field(default_factory=list)

    def add(self, sound: HeardSound) -> bool:
        """Describe ``sound`` as it starts, with one that starts within a second, else after it."""
        at = min(max(sound.start, self.start), self.end - MIN_SECONDS)
        while at <= self.end - MIN_SECONDS:   # each round starts later than the one before
            near = next(((s, texts) for s, texts in self.descriptions if abs(s - at) < MIN_SECONDS - 1e-6), None)   # (s + 1) - s may be under 1
            if near is None:
                self.descriptions.append((at, [sound.text]))
                return True
            if _joined(near[1], sound.text):
                return True
            at = near[0] + MIN_SECONDS
        return False

    def cues(self) -> list[Cue]:
        placed = sorted(self.descriptions, key=lambda d: d[0])
        ends = [start for start, _ in placed[1:]] + [self.end]
        return [Cue(start, min(start + MAX_SECONDS, end), f"[{', '.join(texts)}]") for (start, texts), end in zip(placed, ends)]


@dataclass
class _SpokenCue:
    """A spoken cue and the descriptions on its first line."""

    cue: Cue
    texts: list[str] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.cue.start

    @property
    def end(self) -> float:
        return self.cue.end

    def add(self, sound: HeardSound) -> bool:
        return _joined(self.texts, sound.text)

    def cues(self) -> list[Cue]:
        return [self.cue._replace(text=f"[{', '.join(self.texts)}]\n{self.cue.text}") if self.texts else self.cue]


def _pauses(cues: Sequence[Cue], duration: float) -> list[_Pause]:
    """The times of at least :data:`MIN_SECONDS` without a cue."""
    spoken = merge_spans(((cue.start, cue.end) for cue in cues), MIN_SECONDS)
    starts, ends = [0.0, *(end for _, end in spoken)], [*(start for start, _ in spoken), duration]
    return [_Pause(start, end) for start, end in zip(starts, ends) if end - start >= MIN_SECONDS]


def with_sounds(cues: list[Cue], heard: Sequence[HeardSound], duration: float) -> list[Cue]:
    """The spoken ``cues`` of ``duration`` seconds of audio with ``heard`` described: in a pause
    of at least :data:`MIN_SECONDS` as a cue of its own, else as the first line of the spoken cue
    it falls in (between two cues: its own line's, else the next; when that is full, a later one,
    else the one before). The spoken cues keep their times and no new cue overlaps one."""
    if not heard:
        return cues
    pauses = _pauses(cues, duration)
    slots: list[_Pause | _SpokenCue] = sorted([*pauses, *map(_SpokenCue, cues)], key=lambda slot: slot.start)
    for sound in sorted(without_repeats(heard), key=lambda h: h.is_background):   # what happens before what plays on
        at = sound.start
        latest = min(sound.end - MIN_SECONDS, at + BACKGROUND_WAIT) if sound.is_background else at
        pause = next((p for p in pauses if p.end > at and p.start <= latest), None)
        if pause is not None and pause.add(sound):
            continue
        if sound.line is not None:   # a breath just after a line belongs to that line
            at = min(max(at, sound.line[0]), sound.line[1] - 0.01)
        left = [slot for slot in slots if slot.end > at and slot.start <= at + FULL_LINE_WAIT]
        before = [slot for slot in slots if slot.end <= at][-1:]
        if not any(slot.add(sound) for slot in [*left, *before]):
            log.warning("subtitles.sounds: no room to describe '%s' at %.1f s", sound.text, sound.start)
    return sorted((cue for slot in slots for cue in slot.cues()), key=lambda cue: cue.start)
