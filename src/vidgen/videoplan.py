"""The video's planned timeline: where every scene and beat will be, before anything is rendered.

Overlays are drawn inside each scene's own render, but some depend on the whole
video: a lower third that runs on after a cut, a progress bar, a chapter indicator. Each scene
is rendered in its own process, so they cannot wait for the other scenes' renders; instead every
scene's length is *planned* from what fixes it:

- a narrated beat lasts ``d + narration.pad`` rounded to whole frames, ``d`` being its MP3's
  length (decoded, as the scene measures it) or, without audio, the word-count estimate; one
  the next beat overlaps or interrupts lasts until that beat starts, and a beat with a ``start:``
  starts there (:mod:`vidgen.overlap`);
- a narrated scene lasts its beats plus its type's ``outro`` (the fade-out of ``finish()``,
  Manim plays ``ceil(outro * fps)`` frames);
- a silent scene lasts its ``duration``;
- transitions (:mod:`vidgen.transitions`): a scene is held longer when the
  transition out of it needs more silent frames than its end has (``hold``), and a crossfade
  starts the next scene that many frames before the previous one ends (``overlap``). The plan is
  the one source of the scenes' start times: overlays, chapters, captions, and the join all
  follow it.

Built-in scenes keep to this exactly; a scene whose animations overrun its narration (lint
``animation_overrun``) or an extension that times itself differently ends later or earlier than
planned, and overlays timed in the video are off by that much in the scenes after it (``vidgen
render`` warns). The plan is lazy: a scene's audio is only read when a time that depends on it
is asked for.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from vidgen.chapters import chapter_marks
from vidgen.config import SceneConfig
from vidgen.errors import VidgenError
from vidgen.overlap import scene_windows
from vidgen.project import Project
from vidgen.text_units import estimated_words
from vidgen.transitions import effective, has_transitions, requested_frames, silent_tail
from vidgen.word_anchors import is_word_anchor, locate_word_anchor, parse_word_anchor


@dataclass(frozen=True)
class BeatSlot:
    """A beat as planned: ``start`` / ``end`` in seconds from its scene's start (``end`` is the
    end of its narration, ``start + d``, or where the next beat interrupts it; the pad follows,
    or the next beat starts before it), and its text."""

    id: str
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class TransitionSlot:
    """The transition into a scene as planned, in frames of the plan's fps:
    ``overlap`` frames shared by the end of the scene before and the start of this one
    (crossfade, push, wipe), ``fade_out`` frames at the end of the scene before faded to ``color`` and
    ``fade_in`` frames at the start of this one faded in from it (fade_color; an iris closes and
    opens in them), ``hold`` frames
    the scene before is held longer so the transition covers no narration. ``seconds`` is the
    duration asked for; ``color`` as written (``None``: the theme's background)."""

    type: str
    seconds: float = 0.0
    color: str | None = None
    overlap: int = 0
    fade_out: int = 0
    fade_in: int = 0
    hold: int = 0

    @property
    def cut(self) -> bool:
        """A plain cut (nothing to do)."""
        return self.type == "cut"


@dataclass(frozen=True)
class SceneSlot:
    """A scene as planned: position in the video (``start``, ``duration``, seconds), its beats,
    and the chapter it belongs to (the title of the last chapter starting at or before it: a
    ``chapter`` scene or a scene's ``chapter:``; ``None`` before the first). ``overlap_in`` /
    ``overlap_out``: seconds it shares with the scene before / after it (crossfades)."""

    index: int
    id: str
    type: str
    start: float
    duration: float
    beats: tuple[BeatSlot, ...]
    chapter: str | None
    overlap_in: float = 0.0
    overlap_out: float = 0.0

    @property
    def end(self) -> float:
        """Where the scene's own picture ends in the video (seconds)."""
        return self.start + self.duration

    @property
    def cut(self) -> float:
        """Where the video passes to the next scene: its start (``end - overlap_out``). The
        scene's overlays are drawn until then, the next scene's from then on."""
        return self.end - self.overlap_out


@dataclass(frozen=True)
class Chapter:
    """A chapter of the video: its ``title``, ``number`` as written (``None``:
    not numbered), the ``scene`` it starts at, ``start`` / ``end`` in the video (seconds; a
    chapter ends where the next starts, the last one at the video's end), its position
    ``index`` (1-based), the number of chapters ``count``, and whether it starts with a
    ``chapter`` card (``card``). ``intro``: the chapter added at 0:00 before the first one in
    published lists (MP4, YouTube), which no scene marks."""

    title: str
    number: str | None
    scene: str
    start: float
    end: float
    index: int
    count: int
    card: bool
    intro: bool = False

    @property
    def label(self) -> str:
        """The number as shown: ``number``, else ``index``."""
        return self.number if self.number is not None else str(self.index)

    @property
    def duration(self) -> float:
        """Its length in seconds."""
        return self.end - self.start


@lru_cache(maxsize=4096)
def _decoded_length(path: str, size: int, mtime: int) -> float:
    from vidgen.speech import audio_duration

    return audio_duration(Path(path))


def beat_seconds(project: Project, beat_id: str, text: str) -> float:
    """``d`` of a beat: its MP3's decoded length, else the word-count estimate."""
    path = project.narration_mp3(beat_id)
    try:
        st = path.stat()
    except OSError:
        return estimated_words(text) / project.config.narration.words_per_second
    return _decoded_length(str(path), st.st_size, st.st_mtime_ns)


def scene_outro(spec: SceneConfig) -> float:
    """Seconds of fade-out of the scene ``spec`` (0 for an unknown scene type; a scene type may
    change it by its params: ``outro_seconds``). Raises :class:`VidgenError` when an extension's
    fails (on params the config check rejects, say)."""
    from vidgen import registry

    entry = registry.find(spec.type)
    if entry is None:
        return 0.0
    by_params = getattr(entry.cls, "outro_seconds", None)
    try:
        return float(by_params(spec.params) if by_params is not None else getattr(entry.cls, "outro", 0.0))
    except Exception as exc:  # noqa: BLE001 - an extension's code
        raise VidgenError(f"scene '{spec.id}': the fade-out of scene type '{spec.type}' cannot be computed: {type(exc).__name__}: {exc}") from exc


class VideoPlan:
    """The planned timeline of ``project`` at ``fps`` frames per second (see the module doc).

    Durations are computed on first use and cached; :meth:`scene` of a scene needs the lengths of
    the scenes before it, :attr:`duration` all of them.
    """

    def __init__(self, project: Project, fps: int) -> None:
        self.project = project
        self.fps = fps
        self._specs = list(project.config.scenes)
        self._index = {spec.id: i for i, spec in enumerate(self._specs)}
        self._beats: dict[int, tuple[BeatSlot, ...]] = {}
        self._narrated: dict[int, int] = {}  # frames of a scene's beats (with their pads and the time before them)
        self._own: dict[int, int] = {}  # frames of a scene without a transition's hold
        self._transitions: dict[int, TransitionSlot] = {}
        self._starts: list[int] = [0]  # start frames of scenes 0..k, extended on demand
        self._marks = chapter_marks(self._specs)
        self._chapters: tuple[Chapter, ...] | None = None
        self._any_transition = has_transitions(project.config)

    def _frames(self, seconds: float) -> int:
        return round(seconds * self.fps)

    def _scene_beats(self, i: int) -> tuple[BeatSlot, ...]:
        if i not in self._beats:
            spec = self._specs[i]
            timed = scene_windows(self.project, spec, lambda b: beat_seconds(self.project, b.id, b.text), self.fps)
            frames = self._frames(timed.lead)
            slots = []
            for beat, window in zip(spec.beats, timed.windows):
                start = frames / self.fps
                slots.append(BeatSlot(beat.id, start, start + window.heard, beat.text))
                frames += self._frames(window.window)
            self._beats[i] = tuple(slots)
            self._narrated[i] = frames
        return self._beats[i]

    def _own_frames(self, i: int) -> int:
        """Frames of scene ``i`` from its beats / duration and fade-out (no transition hold)."""
        if i not in self._own:
            spec = self._specs[i]
            outro = scene_outro(spec)
            outro_frames = math.ceil(outro * self.fps - 1e-9) if outro > 0 else 0
            if spec.silent:
                duration = spec.duration or 0.0
                # as NarratedScene.timeline / hold round them (whole frames of each part)
                frames = max(self._frames(duration), self._frames(max(duration - outro, 1 / self.fps)) + outro_frames)
            else:
                self._scene_beats(i)
                frames = self._narrated[i] + outro_frames
            self._own[i] = frames
        return self._own[i]

    def _speech_end(self, i: int) -> float | None:
        """Where scene ``i``'s narration ends (seconds from its start; ``None`` when silent)."""
        beats = self._scene_beats(i)
        return max(b.end for b in beats) if beats else None

    def transition(self, i: int) -> TransitionSlot:
        """The planned transition into scene ``i`` (a cut for most scenes)."""
        if i not in self._transitions:
            config = self.project.config
            t = effective(config, i) if self._any_transition else None
            if t is None or t.type == "cut":
                slot = TransitionSlot("cut")
            else:
                want = requested_frames(t, self.fps)
                own = self._own_frames(i)
                overlap = min(want, own) if t.overlaps else 0
                fade_in = min(want, own) if t.through_color else 0
                fade_out = want if t.through_color and i > 0 else 0
                hold = 0
                need = overlap + fade_out
                if i > 0 and need:
                    before = self._own_frames(i - 1)
                    into = effective(config, i - 1)  # what the scene before uses of its own start
                    head = min(requested_frames(into, self.fps), before)
                    tail = silent_tail(before, self._speech_end(i - 1), head, self.fps)
                    hold = max(0, need - tail)
                slot = TransitionSlot(t.type, t.seconds, t.color, overlap, fade_out, fade_in, hold)
            self._transitions[i] = slot
        return self._transitions[i]

    def _scene_frames(self, i: int) -> int:
        """Planned frames of scene ``i``: its own and the hold of the transition out of it."""
        hold = self.transition(i + 1).hold if i + 1 < len(self._specs) else 0
        return self._own_frames(i) + hold

    def _start_frames(self, i: int) -> int:
        while len(self._starts) <= i:
            k = len(self._starts)
            self._starts.append(self._starts[k - 1] + self._scene_frames(k - 1) - self.transition(k).overlap)
        return self._starts[i]

    def scene_duration(self, i: int) -> float:
        """Planned length of scene ``i`` (seconds; with a transition's hold at its end)."""
        return self._scene_frames(i) / self.fps

    def index(self, scene_id: str) -> int:
        """Position of ``scene_id`` in the video (0-based)."""
        return self._index[scene_id]

    def scene_start(self, scene_id: str) -> float:
        """Where ``scene_id`` starts in the video (seconds; a crossfade starts it before the scene
        before it ends)."""
        return self._start_frames(self._index[scene_id]) / self.fps

    def scene(self, scene_id: str) -> SceneSlot:
        """The planned :class:`SceneSlot` of ``scene_id``."""
        i = self._index[scene_id]
        spec = self._specs[i]
        overlap_out = self.transition(i + 1).overlap if i + 1 < len(self._specs) else 0
        return SceneSlot(
            i,
            spec.id,
            spec.type,
            self.scene_start(scene_id),
            self.scene_duration(i),
            self._scene_beats(i),
            self._chapter_at(i),
            self.transition(i).overlap / self.fps,
            overlap_out / self.fps,
        )

    def moment(self, scene_id: str, at: float | str) -> float:
        """Seconds from the start of scene ``scene_id`` to ``at``: a number as it is, a beat id's
        start or a spoken word's (``"@word"``, :func:`vidgen.word_anchors.locate_word_anchor`)."""
        if not isinstance(at, str):
            return float(at)
        beats = self._scene_beats(self._index[scene_id])
        starts = {beat.id: beat.start for beat in beats}
        if not is_word_anchor(at):
            return starts.get(at, 0.0)
        anchor = parse_word_anchor(at, beat_allowed=True)
        beat_id, seconds = locate_word_anchor(self.project, scene_id, anchor, [(beat.id, beat.end - beat.start) for beat in beats])
        return starts[beat_id] + seconds

    @property
    def scenes(self) -> tuple[SceneSlot, ...]:
        """Every scene, in order."""
        return tuple(self.scene(spec.id) for spec in self._specs)

    @property
    def duration(self) -> float:
        """Planned length of the whole video (seconds)."""
        last = len(self._specs) - 1
        return (self._start_frames(last) + self._scene_frames(last)) / self.fps

    @property
    def chapters(self) -> tuple[Chapter, ...]:
        """The chapters, in order (``chapter`` scenes and scenes with a ``chapter:``)."""
        if self._chapters is None:
            marks = self._marks
            starts = [self.scene_start(m.scene) for m in marks]
            ends = [*starts[1:], self.duration]
            self._chapters = tuple(
                Chapter(m.title, m.number, m.scene, float(start), float(end), k, len(marks), m.card)
                for k, (m, start, end) in enumerate(zip(marks, starts, ends), start=1)
            )
        return self._chapters

    def chapter_of(self, scene_id: str) -> Chapter | None:
        """The chapter scene ``scene_id`` belongs to (``None`` before the first chapter)."""
        i = self._index[scene_id]
        found = None
        for mark, chapter in zip(self._marks, self.chapters):
            if mark.scene_index > i:
                break
            found = chapter
        return found

    def chapter_at(self, t: float) -> Chapter | None:
        """The chapter at video time ``t`` (``None`` before the first chapter)."""
        found = None
        for chapter in self.chapters:
            if chapter.start > t + 1e-9:
                break
            found = chapter
        return found

    def _chapter_at(self, i: int) -> str | None:
        title = None
        for mark in self._marks:
            if mark.scene_index > i:
                break
            title = mark.title
        return title

    def resolve(self, value: Any, end: bool) -> float | None:
        """A ``from`` / ``to`` value in video seconds: a number as it is, a scene id as that
        scene's start (``end``: its :attr:`SceneSlot.cut`, where the next scene takes over);
        ``None`` stays ``None``."""
        if value is None:
            return None
        if isinstance(value, str):
            return self.scene(value).cut if end else self.scene_start(value)
        return float(value)


@contextmanager
def scene_types(project: Project) -> Iterator[None]:
    """With every scene type of ``project`` registered (a scene's length needs its type's
    fade-out): when one is not (outside a render or an extension), the project's types are loaded
    for the block."""
    from vidgen import extensions, registry

    if all(registry.find(spec.type) is not None for spec in project.config.scenes):
        yield
    else:
        with extensions.project_session(project):
            yield


def video_chapters(project: Project, fps: int | None = None, intro: bool = False) -> tuple[Chapter, ...]:
    """The chapters of ``project``'s video: ``chapter`` scenes and scenes with a
    ``chapter:`` field, each with its title, number, scene, planned ``start`` / ``end`` in seconds
    (at ``fps``, default the final format's), position and count. Empty without chapters.

    ``intro``: the list as the render publishes it (MP4 chapters, YouTube list),
    starting at 0:00: when the first chapter starts later, a chapter titled ``chapters.intro``
    is added before it (``Chapter.intro``), or with ``intro: false`` the first chapter is moved
    to 0:00. Without, the list is the one overlays use (nothing before the first chapter)."""
    from vidgen.chapter_export import published_chapters

    fps = fps or project.config.format.fps
    with scene_types(project):
        chapters = VideoPlan(project, fps).chapters
    return published_chapters(project.config, chapters) if intro else chapters
