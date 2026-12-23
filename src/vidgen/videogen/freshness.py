"""Whether a shot's cut inputs still match what they were cut from.

:func:`vidgen.videogen.inputs.make_inputs` writes ``build/videogen/<shot>/inputs.json`` next to
the cut inputs: per file its SHA-256 and what it was made from. The plan
(:func:`vidgen.videogen.shots.plan_shots`) compares that with the current state, free and offline
(no render, no browser, no network):

- the voice (``audio.mp3``): the SHA-256 of the beat's narration MP3 and the part's offset and
  length;
- the film's sound (``audio.mp3`` with ``audio: mix``): the rendered film's size and modification
  time, and the part's start in it and length (a film rendered again, also only to show a new
  take, means a new cut: free);
- a ``guide: final`` input (``guide.final.mp4`` and its ``first_frame.png``): the same as a render
  input below, of the finished project without overlays or takes (its size and frame rate under
  ``draft``);
- a render input (``guide*.mp4``, ``first_frame.png``): the draft project's
  :func:`~vidgen.render.fingerprint.scene_fingerprint` (a draft ignores picked takes,
  :mod:`vidgen.videogen.compose`, so a pick never marks an input as changed), the draft's size and
  frame rate (a draft's ``draft:`` settings are not in the fingerprint), the part's offset and
  length and the guide kind; a guide with its starting picture (``first_frame_in: guide``) also
  the SHA-256 of the picture and the dissolve's length;
- a ``guide: canny`` input (``guide.canny.mp4``): a ``final`` render input plus the canny
  settings and the size the edges were found at;
- a restyled first frame (``first_frame.restyled.png``): the first frame's render source, the
  SHA-256 of ``first_frame.png`` and the edit (prompt, seed, size, model); its entry also keeps
  the GPU ``usage`` of the job that made it;
- a picture cut from a take (``first_frame: last_of:``): the shot, the take's number and the
  take's SHA-256. A different take shown means a different picture file, so a shot whose current
  picture is not cut yet but which recorded an earlier one is stale, not merely unmade.

A narration MP3 whose ``.hash`` says it no longer matches the beat's text is reported as well
(cutting it again would only cut the same old voice): ``vidgen tts`` comes first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.project import Project
from vidgen.soundfont import file_sha256
from vidgen.videogen.shots import INPUTS_DIR, RESTYLED_NAME, Shot, ShotInput, inputs_command

#: The record of a shot's cut inputs, in the shot's folder.
RECORD_NAME = "inputs.json"
RECORD_VERSION = 1
#: What differs between a recorded source and the current one, in the order it is reported.
_CHANGE_REASONS: tuple[tuple[str, str], ...] = (
    ("opening_picture_sha256", "the starting picture changed"),
    ("opening_dissolve", "the dissolve length changed"),
    ("last_of_shot", "it now starts from another shot"),
    ("last_of_take", "the take of the shot it starts from changed"),
    ("last_of_take_sha256", "the take it was cut from changed"),
    ("last_of_at", "the time it is cut at changed"),
    ("last_of_frames", "it now continues from another number of frames"),
    ("narration_sha256", "the beat's narration MP3 changed"),
    ("film", "the rendered film changed (rendered again, or removed)"),
    ("film_start", "the shot's part of the film moved"),
    ("scene_fingerprint", "the scene changed (its config, a beat's text, voice or timing, assets, or vidgen)"),
    ("draft", "the draft's size or frame rate changed"),
    ("offset", "the shot's part of the beat moved"),
    ("length", "the shot's length changed"),
    ("lead", "the frames a chained part starts before its part changed"),
    ("guide", "the guide kind changed"),
    ("canny", "the canny settings changed"),
    ("canny_size", "the canny size changed (another model or aspect ratio)"),
    ("first_frame_sha256", "the render's first frame changed"),
    ("restyle", "the restyle prompt, seed or size changed"),
)


def _part(shot: Shot) -> dict[str, float]:
    return {"offset": round(shot.offset, 6), "length": round(shot.length, 6)}


def voice_source(mp3: Path, shot: Shot) -> dict[str, Any]:
    """What ``shot``'s voice is cut from: the narration MP3 ``mp3`` and the part."""
    return {"narration_sha256": file_sha256(mp3), **_part(shot)}


def mix_source(project: Project, shot: Shot) -> dict[str, Any]:
    """What ``shot``'s ``audio: mix`` is cut from: the rendered film (size and modification time)
    and the part's start in it (the film and its timings must exist)."""
    from vidgen.videogen.inputs import film_sound

    film, start, _ = film_sound(project, shot)
    st = film.stat()
    return {"film": [film.name, st.st_size, st.st_mtime_ns], "film_start": round(start, 6), "length": round(shot.length, 6)}


def opening_source(shot: Shot) -> dict[str, Any]:
    """What ``shot``'s starting picture adds to its guide's source (the picture must exist)."""
    assert shot.opening_picture is not None
    return {"opening_picture_sha256": file_sha256(shot.opening_picture), "opening_dissolve": round(shot.opening_dissolve_seconds, 6)}


def chained_cut_at(shot: Shot) -> float | None:
    """A later part of a split beat: the time (s) in the previous part's take of the frame the
    film shows ``shot.lead`` frames before this part (:func:`vidgen.videogen.chain.picture_at`),
    else ``None`` (the take's last frame)."""
    from vidgen.videogen.chain import lead_frames, picture_at

    if shot.lead == 0:
        return None
    previous = lead_frames(shot.part - 1, shot.spec.first_frame_source)
    return round(picture_at(shot.start - shot.scene_start, shot.length, shot.lead, previous, shot.fps), 6)


def last_of_source(shot: Shot) -> dict[str, Any]:
    """What ``shot``'s ``last_of`` picture (or, ``continue_frames:``, its last frames) is cut from (the shot has a take to cut from)."""
    assert shot.last_of_take is not None
    found = {"last_of_shot": shot.last_of, "last_of_take": shot.last_of_take.number, "last_of_take_sha256": file_sha256(shot.last_of_take.path)}
    if shot.spec.continue_frames is not None:
        found["last_of_frames"] = shot.spec.continue_frames
    at = chained_cut_at(shot)
    return found if at is None else {**found, "last_of_at": at}


def canny_source(shot: Shot) -> dict[str, Any]:
    """What a ``guide: canny`` input adds to its render source: the settings and the edge size."""
    from vidgen.videogen.inputs import guide_size

    c = shot.spec.canny_settings
    return {"canny": [c.low, c.high, c.glint], "canny_size": list(guide_size(shot))}


def restyled_source(shot: Shot, render_source: dict[str, Any], frame: Path) -> dict[str, Any]:
    """What ``shot``'s restyled first frame is made from: the first frame ``frame`` (it must exist) and the edit."""
    from vidgen.videogen.comfyui import RESTYLE_MODEL
    from vidgen.videogen.inputs import guide_size, restyle_prompt, restyle_seed

    edit = {"prompt": restyle_prompt(shot), "seed": restyle_seed(shot), "size": list(guide_size(shot)), "model": RESTYLE_MODEL}
    return {**render_source, "first_frame_sha256": file_sha256(frame), "restyle": edit}


def recorded_matches(path: Path, source: dict[str, Any]) -> bool:
    """Whether ``path`` exists unchanged and its record says it was made from ``source``."""
    record = _read_record(path.parent / RECORD_NAME).get(path.name)
    return path.is_file() and isinstance(record, dict) and record.get("source") == source and record.get("sha256") == file_sha256(path)


def _read_record(path: Path) -> dict[str, Any]:
    """The shot's record (``{}`` when missing, unreadable or of another version)."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc.get("inputs", {}) if isinstance(doc, dict) and doc.get("version") == RECORD_VERSION else {}


def record_input(path: Path, source: dict[str, Any], usage: dict[str, Any] | None = None) -> None:
    """Note in the record beside the cut input ``path`` that it was made from ``source`` (``usage``:
    the GPU time of the job that made it)."""
    record = path.parent / RECORD_NAME
    inputs = _read_record(record)
    inputs[path.name] = {"sha256": file_sha256(path), "source": source, **({"usage": usage} if usage is not None else {})}
    write_text_atomic(record, json.dumps({"version": RECORD_VERSION, "inputs": inputs}, indent=1, sort_keys=True, ensure_ascii=True) + "\n")


@dataclass(frozen=True)
class StaleInputs:
    """Why a shot's cut inputs no longer match, and the command that makes them again."""

    reasons: tuple[str, ...]
    command: str
    needs_tts: bool = False

    @property
    def _action(self) -> str:
        cut = f"`{self.command}` (free)"
        return f"`vidgen tts` for the beat's voice, then {cut}" if self.needs_tts else cut

    @property
    def blocked(self) -> str:
        """The shot's blocked reason."""
        return f"inputs changed since they were cut ({'; '.join(self.reasons)}): run {self._action} before paying"

    @property
    def reuse_note(self) -> str:
        """The note of a shot that would not be paid: its clip or job exists from the old inputs."""
        return (
            f"inputs changed since they were cut ({'; '.join(self.reasons)}), but this request's clip is already paid for: it is reused free. "
            f"For a clip of the new ones, run {self._action}; that is a new request, paid again"
        )


@dataclass
class InputSources:
    """What the inputs of ``project``'s shots are made from now: the draft project's scene
    fingerprints (once per scene) and the narration MP3s."""

    project: Project
    _renders: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    _outdated_voices: set[str] | None = None

    def _mp3(self, shot: Shot) -> Path:
        return self.project.audio_dir / f"{shot.beat.id}.mp3"

    def render(self, shot: Shot, kind: str, fingerprint: str | None = None) -> dict[str, Any]:
        """The current source of a render input of ``shot``: a guide of ``kind`` or the first frame
        (``render``; ``final``: of the finished render). ``fingerprint``: the render's own record,
        when known (else computed); a ``final`` input always records the fingerprint of the render
        without overlays or takes, also when the film's own render was the same picture and was cut
        instead, so placing the shot's first take does not make it look changed."""
        from vidgen.videogen.inputs import render_kind

        made = kind if kind in ("render", "final") else render_kind(self.project, shot.scene_id, kind)
        scene = self._render_of(shot.scene_id, made)
        extra = canny_source(shot) if kind == "canny" else {}
        digest = scene["scene_fingerprint"] if made == "final" else fingerprint or scene["scene_fingerprint"]
        return {**scene, "scene_fingerprint": digest, "guide": kind, **_part(shot), **({"lead": shot.lead} if shot.lead else {}), **extra}

    def _render_of(self, scene_id: str, made: str) -> dict[str, Any]:
        if (scene_id, made) not in self._renders:
            from vidgen import extensions
            from vidgen.render.fingerprint import scene_fingerprint
            from vidgen.videogen.inputs import render_project

            source = render_project(self.project, made, scene_id)
            if made == "final":   # the film's own render or this one: the same picture, one fingerprint
                source = source if not source.takes_shown else source.without_takes()
            size = source.render_format(False)
            with extensions.project_session(source):   # as the render's own fingerprint is taken
                digest = scene_fingerprint(source, scene_id)
            self._renders[scene_id, made] = {"scene_fingerprint": digest, "draft": [size.width, size.height, size.fps]}
        return self._renders[scene_id, made]

    def voice_is_outdated(self, beat_id: str) -> bool:
        """Whether the beat's ``.hash`` says its MP3 was made for another text or voice (an MP3
        without a ``.hash`` is the owner's own and counts as current)."""
        if self._outdated_voices is None:
            from vidgen.tts.cache import audio_status

            self._outdated_voices = {s.beat_id for s in audio_status(self.project) if s.state == "stale" and s.hash_file.is_file()}
        return beat_id in self._outdated_voices

    def stale(self, shot: Shot) -> StaleInputs | None:
        """How ``shot``'s cut inputs differ from what they were cut from; ``None`` when they all
        match or some are not made yet (the plan already blocks those)."""
        folder = self.project.root / INPUTS_DIR / shot.id
        cut = [i for i in shot.inputs if i.path.parent == folder]
        recorded = _read_record(folder / RECORD_NAME)
        moved = self._last_of_moved(shot, recorded)
        if moved is not None:
            return StaleInputs((moved,), inputs_command(self.project, shot.spec.guide_source is not None))
        if not cut or any(not i.ready for i in cut):
            return None
        reasons: list[str] = []
        guide = needs_tts = False
        for item in cut:
            reason = self._change(shot, item, recorded.get(item.path.name))
            if reason is not None:
                reasons.append(f"{item.path.name}: {reason}")
                guide = guide or item.role != "audio"
            if item.role != "audio" or shot.spec.audio_source == "mix":
                continue
            outdated = self.voice_is_outdated(shot.beat.id)
            needs_tts = needs_tts or outdated or not self._mp3(shot).is_file()
            if outdated:
                reasons.append(f"{item.path.name}: the beat's narration MP3 does not match its text or voice")
        if not reasons:
            return None
        return StaleInputs(tuple(reasons), inputs_command(self.project, guide), needs_tts)

    def _last_of_moved(self, shot: Shot, recorded: dict[str, Any]) -> str | None:
        """Why a ``last_of`` shot must be cut again when the take its source shows changed: the
        current picture is not cut yet and an earlier one was; else ``None``."""
        picture, take = shot.last_of_picture, shot.last_of_take
        if picture is None or take is None or picture.is_file():
            return None
        earlier = sorted(name for name in recorded if name.startswith("last_of."))
        return f"{earlier[-1]}: the take of shot {shot.last_of} it was cut from is no longer the one shown (now take {take.number})" if earlier else None

    def _change(self, shot: Shot, item: ShotInput, record: Any) -> str | None:
        """Why ``item`` no longer matches its ``record``, else ``None``."""
        if not isinstance(record, dict):
            return "no record of what it was cut from (cut by an older vidgen, or the cut did not finish)"
        if item.role == "audio" and shot.spec.audio_source == "mix":
            try:
                source = mix_source(self.project, shot)
            except VidgenError:
                return "the rendered film or its timings are missing or older than the config"
        elif item.role == "audio":
            if not self._mp3(shot).is_file():
                return "the beat has no narration MP3 any more"
            source = voice_source(self._mp3(shot), shot)
        elif item.path == shot.last_of_picture:
            source = last_of_source(shot)
        elif item.path.name == RESTYLED_NAME:
            from vidgen.videogen.inputs import render_kind

            frame = item.path.with_name("first_frame.png")
            if not frame.is_file():
                return "the render's first frame (first_frame.png) is missing"
            source = restyled_source(shot, self.render(shot, render_kind(self.project, shot.scene_id, shot.spec.guide_source)), frame)
        else:
            from vidgen.videogen.inputs import render_kind

            frame_kind = render_kind(self.project, shot.scene_id, shot.spec.guide_source)   # the first frame is cut with the guide
            source = self.render(shot, (shot.spec.guide_source or "render") if item.role == "guide" else frame_kind)
            if item.role == "guide" and shot.opening_picture is not None:
                if not shot.opening_picture.is_file():
                    return "the starting picture is missing"
                source = {**source, **opening_source(shot)}
        wrote = record.get("source")
        if wrote != source:
            wrote = wrote if isinstance(wrote, dict) else {}
            return next((why for key, why in _CHANGE_REASONS if wrote.get(key) != source.get(key)), "it was cut from something else")
        return None if record.get("sha256") == file_sha256(item.path) else "the file was changed after it was cut"


__all__ = [
    "RECORD_NAME", "InputSources", "StaleInputs", "canny_source", "chained_cut_at", "last_of_source", "mix_source", "opening_source", "record_input", "recorded_matches",
    "restyled_source", "voice_source",
]
