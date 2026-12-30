"""``vidgen at``: what is on screen at a time of the rendered film.

:func:`look_at` names the scene and the beat of each time, the lines of the config they are written on and the
word being said, and writes the picture (with ``around``, also a sheet of the frames before and after it) to
``<project>/exports/at/``. Scenes, beats and their texts are those of the film (its ``timings.json``);
the lines are those of the config as it is now.
"""

from __future__ import annotations

import io
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from vidgen.errors import Problem, VidgenError
from vidgen.export import source_video
from vidgen.fileio import write_bytes_atomic
from vidgen.motion_check import grab_frames, probe
from vidgen.output_guard import refuse_overwriting_sources
from vidgen.project import Project
from vidgen.sheets import format_time
from vidgen.speech import beat_word_times, stored_word_times
from vidgen.text_units import word_spans
from vidgen.web.still import contact_sheet, sheet_columns

#: The longest ``--around`` (seconds), and the frames of its sheet: the default, the fewest and the most.
MAX_AROUND = 30.0
SHEET_FRAMES = 9
MIN_SHEET_FRAMES = 3
MAX_SHEET_FRAMES = 25
#: The widest tile of a sheet (pixels).
TILE_WIDTH = 480
#: Words shown on each side of the current one.
WORDS_AROUND = 4
#: The times of ``timings.json`` are rounded; a time this little before a frame, scene or beat is its start.
_ROUNDING = 1e-5


@dataclass(frozen=True)
class SceneAt:
    """A scene on screen, ``offset`` seconds after its start; ``file`` and ``line`` (``None`` when
    unknown) are where the config has it, ``in_config`` whether it still does."""

    id: str
    type: str
    offset: float
    file: str | None
    line: int | None
    in_config: bool


@dataclass(frozen=True)
class WordsAt:
    """The word being said (``None`` before the first) and the words ``around`` it, it in ``[ ]``; ``source``:
    ``audio`` (timed by the voice) or ``estimate``."""

    now: str | None
    around: str
    source: str


@dataclass(frozen=True)
class BeatAt:
    """A beat being said, as :class:`SceneAt`; ``text`` is the film's."""

    id: str
    offset: float
    text: str
    file: str | None
    line: int | None
    in_config: bool
    words: WordsAt | None


@dataclass(frozen=True)
class FilmMoment:
    """What the film shows at ``time``. Two ``scenes`` (the one coming in first) while a ``transition`` joins them;
    between beats, ``after`` and ``before`` are the ids of the beats on each side."""

    time: float
    frame: int
    transition: str | None
    scenes: list[SceneAt]
    beats: list[BeatAt]
    after: str | None
    before: str | None
    picture: Path
    sheet: Path | None


@dataclass(frozen=True)
class FilmLook:
    """The film that was looked at and its moments, in the order asked for."""

    video: Path
    duration: float
    fps: float
    moments: list[FilmMoment]


def look_at(project: Project, preview: bool, times: Sequence[float], around: float | None = None, count: int | None = None) -> FilmLook:
    """The moments of the rendered film at ``times`` (seconds), each with its picture; with ``around`` also a sheet
    of ``count`` frames (an even number is made odd) from ``around`` seconds before to ``around`` seconds after it."""
    if around is None and count is not None:
        raise VidgenError("--count: only with --around SECONDS")
    if around is not None and not 0 < around <= MAX_AROUND:
        raise VidgenError(f"--around must be more than 0 and at most {MAX_AROUND:g} seconds")
    count = SHEET_FRAMES if count is None else count
    if not MIN_SHEET_FRAMES <= count <= MAX_SHEET_FRAMES:
        raise VidgenError(f"--count must be {MIN_SHEET_FRAMES} to {MAX_SHEET_FRAMES}")
    video, timings = source_video(project, preview, "look at", "file lines are of the config as it is now")
    width, _height, fps = probe(video)
    duration = float(timings["duration"])
    for time in times:
        if time < 0:
            raise VidgenError(f"a time of the film cannot be negative: {time:g}")
        if time > duration + 0.001:   # the length as printed is rounded
            raise VidgenError(f"{format_time(time, 3)} is after the end: {video.name} lasts {format_time(duration, 3)}")
    moments = [_moment(project, preview, timings, fps, time, around) for time in times]
    refuse_overwriting_sources(project, [path for m in moments for path in (m.picture, m.sheet) if path is not None])
    for m in moments:
        _write_png(m.picture, _frame(video, fps, m.frame, width))
        if m.sheet is not None:
            tiles = [
                (_frame(video, fps, n, TILE_WIDTH), f"{'> ' if n == m.frame else ''}{_frame_label(n, fps)}  {scenes_at(timings, n / fps)[0]['id']}")
                for n in sheet_frames(m.time, around, count | 1, duration, fps)
            ]
            _write_png(m.sheet, np.asarray(contact_sheet(tiles, sheet_columns(len(tiles), None))))
    return FilmLook(video, duration, fps, moments)


def frame_at(time: float, duration: float, fps: float) -> int:
    """The number of the frame shown at ``time``; the film's last one at its end."""
    return min(math.floor((time + _ROUNDING) * fps), round(duration * fps) - 1)


def _frame_label(frame: int, fps: float) -> str:
    """The time of a frame rounded up to 0.01 s: ``vidgen at`` with it shows this frame, not the one before."""
    return format_time(math.ceil(frame / fps * 100 - 1e-3) / 100, 2)


def sheet_frames(time: float, around: float, count: int, duration: float, fps: float) -> list[int]:
    """The frames of a sheet: ``count`` times evenly over ``time - around`` .. ``time + around``, those
    outside the film moved to its ends, each frame once."""
    spread = [time + around * (2 * k / (count - 1) - 1) for k in range(count)]
    return sorted({frame_at(min(max(t, 0.0), duration), duration, fps) for t in spread})


def scenes_at(timings: Mapping[str, Any], time: float) -> list[dict[str, Any]]:
    """The scenes of the film's ``timings`` on screen at ``time``, the one coming in first."""
    at = time + _ROUNDING
    return [scene for scene in reversed(timings["scenes"]) if scene["start"] <= at < scene["start"] + scene["duration"]]


def _moment(project: Project, preview: bool, timings: Mapping[str, Any], fps: float, time: float, around: float | None) -> FilmMoment:
    duration = float(timings["duration"])
    frame = frame_at(time, duration, fps)
    shown = min(time, duration - 2 * _ROUNDING)   # at the end of the film its last scene is on screen
    scenes = scenes_at(timings, shown)
    beats = [(scene["id"], beat) for scene in scenes for beat in scene["beats"] if beat["start"] <= shown + _ROUNDING < beat["end"]]
    after = before = None
    if not beats:
        every = [beat for scene in timings["scenes"] for beat in scene["beats"]]
        after = next((beat["id"] for beat in reversed(every) if beat["start"] <= shown), None)
        before = next((beat["id"] for beat in every if beat["start"] > shown), None)
    name = f"{project.export_stem(preview)}_{time:08.3f}s"
    folder = project.exports_dir / "at"
    return FilmMoment(
        time=time,
        frame=frame,
        transition=scenes[0].get("transition", {}).get("type") if len(scenes) > 1 else None,
        scenes=[SceneAt(scene["id"], scene["type"], _offset(shown, scene), *_place(project, scene["id"])) for scene in scenes],
        beats=[
            BeatAt(beat["id"], _offset(shown, beat), beat["text"], *_place(project, scene_id, beat["id"]), words_at(project, timings, beat, shown))
            for scene_id, beat in beats
        ],
        after=after,
        before=before,
        picture=folder / f"{name}.png",
        sheet=folder / f"{name}_around_{around:g}s.png" if around is not None else None,
    )


def _offset(time: float, part: Mapping[str, Any]) -> float:
    """Seconds from the start of a scene or beat of the film to ``time``."""
    return round(max(0.0, time - part["start"]), 3)


def _place(project: Project, scene_id: str, beat_id: str | None = None) -> tuple[str | None, int | None, bool]:
    """``(file, line, in_config)`` of a scene of the film, or of one of its beats, in the config as it is now."""
    locations: dict[tuple[str, str | None], str] = {}
    for i, scene in enumerate(project.config.scenes):
        locations[scene.id, None] = f"scenes[{i}]"
        locations.update({(scene.id, beat.id): f"scenes[{i}].beats[{j}].text" for j, beat in enumerate(scene.beats)})
    location = locations.get((scene_id, beat_id))
    if location is None:
        return None, None, False
    [found] = project.located(project.attributed([Problem(location, "")]))
    return found.line_file, found.line, True


def words_at(project: Project, timings: Mapping[str, Any], beat: Mapping[str, Any], time: float) -> WordsAt | None:
    """The words said around ``time`` in a ``beat`` of the film; ``None`` for one without words. The audio and the
    pronunciation of the project count only while its text of the beat is the film's."""
    text, end, audio_dir, spoken, source = beat["text"], beat["end"], None, None, "estimate"
    spec = next((spec for _, spec in project.beats() if spec.id == beat["id"]), None)
    if spec is not None and spec.text == text:
        spoken = project.spoken(spec)
        end = max(end, beat["start"] + project.interrupted_lines().get(beat["id"], 0.0))
        if beat["source"] == "audio":
            audio_dir = project.narration_mp3(beat["id"]).parent
            if stored_word_times(audio_dir, beat["id"], spoken.spoken, units=True) is not None:
                source = "audio"
    spans = word_spans(text, units=True)
    if not spans:
        return None
    times = beat_word_times(audio_dir, beat["id"], text, beat["start"], end, spoken, timings.get("language"), units=True)
    said = sum(word.start <= time + _ROUNDING for word in times) - 1
    first, last = max(0, said - WORDS_AROUND), min(len(spans) - 1, max(0, said) + WORDS_AROUND)
    if said < 0:
        return WordsAt(None, _one_line(text[spans[first][0] : spans[last][1]]), source)
    start, stop = spans[said]
    around = f"{text[spans[first][0] : start]}[{text[start:stop]}]{text[stop : spans[last][1]]}"
    return WordsAt(text[start:stop], _one_line(around), source)


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _frame(video: Path, fps: float, number: int, width: int) -> np.ndarray:
    pixels = grab_frames(video, fps, [number], width).get(number)
    if pixels is None:
        raise VidgenError(f"could not read frame {number} of {video}")
    return pixels


def _write_png(path: Path, pixels: np.ndarray) -> None:
    from PIL import Image

    data = io.BytesIO()
    Image.fromarray(pixels).save(data, format="PNG")
    write_bytes_atomic(path, data.getvalue())


def look_text(look: FilmLook) -> str:
    """What ``vidgen at`` prints."""

    def place(part: SceneAt | BeatAt) -> str:
        if not part.in_config:
            return "  (no longer in the config)"
        return f"  {part.file}:{part.line}" if part.line is not None else ""

    blocks = []
    for m in look.moments:
        lines = [f"{format_time(m.time, 2)}  ({m.time:.3f} s, frame {m.frame})"]
        for k, scene in enumerate(m.scenes):
            leaving = f", going out ({m.transition})" if k and m.transition is not None else ""
            lines.append(f"  scene:   {scene.id} ({scene.type}), {scene.offset:.2f} s into it{leaving}{place(scene)}")
        for beat in m.beats:
            lines.append(f"  beat:    {beat.id}, {beat.offset:.2f} s into it{place(beat)}")
            if beat.words is not None:
                lines.append(f"  words:   {beat.words.around}{'  (estimated)' if beat.words.source == 'estimate' else ''}")
        if not m.beats:
            sides = ", ".join(f"{side} {beat}" for side, beat in (("after", m.after), ("before", m.before)) if beat is not None)
            lines.append(f"  beat:    none{f' ({sides})' if sides else ''}")
        lines.append(f"  picture: {m.picture}")
        if m.sheet is not None:
            lines.append(f"  sheet:   {m.sheet}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
