"""Where every scene, beat and spoken word of the film is, before anything is rendered.

:func:`planned_timings` gives the scenes and beats in the shape the join's mix reads; the music data of ``web`` scenes
is keyed by it. :func:`film_timings` (``vidgen timings``, ``vidgen.api``) adds the speech and the words of each beat, for
scripts that time pictures and sounds by the voice.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.overlap import beat_speech
from vidgen.project import Project
from vidgen.speech import beat_word_times
from vidgen.videoplan import VideoPlan, scene_types


def planned_timings(project: Project, fps: int) -> dict[str, Any]:
    """The video's timings as planned before anything is rendered (:class:`vidgen.videoplan.VideoPlan`),
    in the shape the join's mix reads: scenes with ``id``, ``type``, ``start``, ``duration`` and
    ``beats`` (``id``, ``text``, ``start``, ``end``; video seconds), and ``duration``."""
    plan = VideoPlan(project, fps)
    scenes = [
        {"id": s.id, "type": s.type, "start": s.start, "duration": s.duration,
         "beats": [{"id": b.id, "text": b.text, "start": s.start + b.start, "end": s.start + b.end} for b in s.beats]}
        for s in plan.scenes
    ]
    return {"scenes": scenes, "duration": plan.duration}


def film_timings(project: Project, fps: int | None = None) -> dict[str, Any]:
    """The planned film at ``fps`` (default: the final format's), all times in seconds of the film: ``fps``,
    ``duration`` and ``scenes`` (``id``, ``type``, ``start``, ``duration``, ``beats``). A beat has ``id``, ``text``,
    ``start``, ``end``, ``speech`` (``[start, end]``: the voice without the silence around it), ``estimated`` (it has no
    MP3 yet, so its length is a guess) and ``words`` (``text``, ``start``, ``end``; those of an interrupted line go on
    past the beat's ``end``, the cut)."""
    if project.config.audio_only and project.config.pacing.timing == "speech":
        raise VidgenError("the timings are those of the video, and an audio_only project with pacing: {timing: speech} has none; "
                          "`vidgen render` writes its times to build/final/audio/timings.json")
    fps = fps or project.render_format(False).fps
    with scene_types(project):
        planned = planned_timings(project, fps)
    interrupted = project.interrupted_lines()
    specs = {beat.id: beat for _, beat in project.beats()}

    def timed(beat: Mapping[str, Any]) -> dict[str, Any]:
        start, end = beat["start"], beat["end"]
        mp3 = project.narration_mp3(beat["id"])
        voice_start, voice_end = beat_speech(mp3.parent, beat["id"], end - start)
        words = beat_word_times(mp3.parent, beat["id"], beat["text"], start, max(end, start + interrupted.get(beat["id"], 0.0)),
                                project.spoken(specs[beat["id"]]), project.config.language)
        return {
            "id": beat["id"], "text": beat["text"], "start": round(start, 6), "end": round(end, 6),
            "speech": [round(start + min(voice_start, voice_end), 6), round(start + voice_end, 6)],
            "estimated": not mp3.is_file(),
            "words": [{"text": w.text, "start": round(w.start, 6), "end": round(w.end, 6)} for w in words],
        }

    return {
        "fps": fps,
        "duration": round(planned["duration"], 6),
        "scenes": [
            {"id": s["id"], "type": s["type"], "start": round(s["start"], 6), "duration": round(s["duration"], 6), "beats": [timed(b) for b in s["beats"]]}
            for s in planned["scenes"]
        ],
    }


def write_film_timings(project: Project, timings: Mapping[str, Any], output: Path) -> None:
    """Write ``timings`` (:func:`film_timings`) to ``output``, a ``.json`` file, replacing older timings there or
    any file that the project does not use."""
    from vidgen.output_guard import refuse_replacing_used_file

    if output.is_dir():
        raise VidgenError(f"{output} is a folder; give --output a file name, e.g. assets/film.json")
    if output.suffix.lower() != ".json":
        raise VidgenError(f"{output.name}: give --output a name ending in .json, e.g. assets/film.json")
    if not _holds_film_timings(output):   # a scene may name the file it reads them from
        refuse_replacing_used_file(project, output)
    write_text_atomic(output, json.dumps(timings, indent=1, ensure_ascii=False) + "\n")


def _holds_film_timings(path: Path) -> bool:
    """Whether ``path`` is a file :func:`write_film_timings` wrote."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and set(data) == {"fps", "duration", "scenes"}


def film_timings_text(timings: Mapping[str, Any]) -> str:
    """What ``vidgen timings`` prints: a line per scene and per beat, in seconds of the film."""
    beats = [beat for scene in timings["scenes"] for beat in scene["beats"]]
    width = max((len(beat["id"]) for beat in beats), default=0)
    lines = [f"{timings['duration']:.3f} s at {timings['fps']} fps (seconds of the film; speech: the voice without the silence around it)"]
    for scene in timings["scenes"]:
        lines.append(f"{scene['start']:9.3f}  {scene['id']} ({scene['type']}), {scene['duration']:.3f} s")
        for beat in scene["beats"]:
            first, last = beat["speech"]
            guess = "  (estimated: no audio yet)" if beat["estimated"] else ""
            lines.append(f"{beat['start']:9.3f}    {beat['id']:<{width}}  speech {first:.3f} to {last:.3f}  {' '.join(beat['text'].split())}{guess}")
    return "\n".join(lines)


__all__ = ["film_timings", "film_timings_text", "planned_timings", "write_film_timings"]
