"""``vidgen dub-track``: a language variant's narration as one audio file for the base video.

The file is as long as the rendered base video and has its music and sound effects, for a site that
plays several audio languages with one video (YouTube). The picture stays the base's, so each line
starts where the base's beat starts and must end before the next one: :func:`fit_lines` speeds up
the lines that are too long, up to a limit. Where the base's next beat overlaps a line, both are
heard, as in the video; where it interrupts it, the line may be cut there.

:func:`write_dub_track` writes the voice track, the effects track and the mix as an audio-only render
does (:mod:`vidgen.audio_only`), from the times in the video's ``timings.json``. A scene's rendered
sound holds the base narration, so a ``video_clip``'s own sound is made again from its file, and what
an extension's scene adds with ``add_sound`` is left out.
"""

from __future__ import annotations

import logging
import math
import shutil
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from vidgen import audio_encode, mix, musicfit, tts
from vidgen.audio_only import _staging, write_voice_track
from vidgen.clips import atempo_chain
from vidgen.config import AudioOutputConfig
from vidgen.errors import VidgenError
from vidgen.filelock import LOCKS_DIR, folder_lock
from vidgen.output_guard import refuse_overwriting_sources
from vidgen.overlap import VoiceShape, shape_voice
from vidgen.project import Project
from vidgen.render.ffmpeg import find_ffmpeg, run_ffmpeg
from vidgen.render.pipeline import _render_command
from vidgen.sfx import RATE, SfxEvent, SoundLibrary, decode_audio, stereo, write_track, write_wav
from vidgen.sound_design import BeatSlot, SceneSlot, clip_sound
from vidgen.speech import speech_bounds
from vidgen.staging import stage_voice
from vidgen.translated_files import record_dub_track
from vidgen.translated_subtitles import translated_video

log = logging.getLogger("vidgen.audio")

#: The highest ``--max-speed``: how much faster than recorded a line may play.
MAX_SPEED = 2.0
#: Seconds of silence kept between a line and the next beat.
LINE_GAP = 0.1


@dataclass(frozen=True)
class FittedLine:
    """How a beat's line plays in the video: from ``start`` (seconds) at ``speed`` (1: as recorded),
    cut or dipped by ``shape`` (seconds of the sped-up line)."""

    beat_id: str
    start: float
    speed: float
    shape: VoiceShape

    def heard(self, bounds: tuple[float, float]) -> tuple[float, float]:
        """Where the speech at ``bounds`` of the recording is heard (video seconds)."""
        first, last = (seconds / self.speed for seconds in bounds)
        return self.start + first, self.start + (last if self.shape.cut is None else min(last, self.shape.cut))


@dataclass
class DubTrackResult:
    """What :func:`write_dub_track` wrote: the ``file``, the ``source`` video, the ``language``, the
    length in ``seconds``, the speed of each beat that plays faster than recorded (``speeds``), the ids
    of the beats that end where the next one interrupts them (``cut``), and those of
    :class:`~vidgen.translated_subtitles.TranslatedVideo`."""

    file: Path
    source: Path
    language: str
    seconds: float
    speeds: dict[str, float]
    cut: list[str]
    untranslated: list[str]
    stale: list[str]
    outdated: list[str]


def _round_up(speed: float, digits: int) -> float:
    """``speed`` rounded so that a line that fits at it still fits."""
    return math.ceil(round(speed * 10**digits, 6)) / 10**digits


def fit_lines(base: Project, timings: Mapping[str, Any], needed: Mapping[str, float], max_speed: float) -> list[FittedLine]:
    """How each line of ``needed`` (beat id -> seconds until its speech ends) plays in the video of
    ``base`` with ``timings``. A line has until :data:`LINE_GAP` before the next beat or until its
    scene ends, one that the next beat overlaps as long as the base's own line. One that the next beat
    interrupts is cut there when ``max_speed`` is not enough; for any other line that is a
    :class:`VidgenError`, which names them all."""
    beats = [(scene["start"] + scene["duration"], beat) for scene in timings["scenes"] for beat in scene["beats"]]
    followers = {beat.id: follower for scene in base.config.scenes for beat, follower in zip(scene.beats, scene.beats[1:])}
    lines: list[FittedLine] = []
    too_long: list[dict[str, Any]] = []
    for k, (scene_end, beat) in enumerate(beats):
        if beat["id"] not in needed:
            continue
        start, end = beat["start"], scene_end
        until_next = beats[k + 1][1]["start"] - start if k + 1 < len(beats) else math.inf
        follower = followers.get(beat["id"])
        interrupted = follower is not None and follower.interrupt
        goes_on = follower is not None and beat["end"] > start + until_next + 1e-3   # under a next beat with a start:
        overlapped = follower is not None and not interrupted and (follower.overlap is not None or goes_on)
        if overlapped:
            end = min(end, beat["end"])
        else:
            end = min(end, start + until_next - (0.0 if interrupted else LINE_GAP))
        room = max(end - start, 0.001)
        wanted = needed[beat["id"]] / room
        speed = min(max(_round_up(wanted, 3), 1.0), max_speed)
        is_over = wanted > max_speed + 1e-6
        if is_over and not interrupted:
            over = needed[beat["id"]] / max_speed - room
            too_long.append({"beat": beat["id"], "needed": round(needed[beat["id"]], 3), "available": round(room, 3), "over": round(over, 3),
                             "speed": _round_up(wanted, 2)})
        lines.append(FittedLine(beat["id"], start, speed, VoiceShape(room if is_over else None, until_next if overlapped else None)))
    if too_long:
        _refuse_too_long(too_long, max_speed)
    return lines


def _refuse_too_long(too_long: Sequence[Mapping[str, Any]], max_speed: float) -> None:
    fastest = max(line["speed"] for line in too_long)
    listed = "".join(
        f"\n  {line['beat']}: needs {line['needed']:.2f} s, has {line['available']:.2f} s; {line['over']:.2f} s over at {max_speed:g}x, "
        f"fits at {line['speed']:g}x" for line in too_long
    )
    faster = f", or allow it with --max-speed {fastest:g}" if fastest <= MAX_SPEED else ""
    raise VidgenError(
        f"{len(too_long)} line(s) are too long for the video:{listed}\nshorten their translations and voice them again{faster}",
        details={"too_long": [dict(line) for line in too_long]},
    )


def _narration(variant: Project) -> dict[str, Path]:
    """Beat id -> the MP3 of ``variant``, as it plays, for each beat with something to say; a
    :class:`VidgenError` with the commands that make them when one is missing or outdated."""
    silent = {beat.id for _, beat in variant.beats() if variant.says_nothing(beat)}
    voiced = [status for status in tts.audio_status(variant) if status.beat_id not in silent or status.state == "own"]
    lacking = {state: [s.beat_id for s in voiced if s.state == state] for state in ("missing", "stale")}
    if any(lacking.values()):
        reasons = [f"{reason} {', '.join(lacking[state])}" for state, reason in
                   (("missing", "no recording of"), ("stale", "a recording of an older text or voice for")) if lacking[state]]
        commands = ", then ".join(f"`{command}`" for command in tts.voicing_commands(variant, voiced))
        raise VidgenError(f"variant '{variant.variant}' has {' and '.join(reasons)}; run {commands}")
    for message in tts.recording_warnings(variant, voiced):
        log.warning("%s", message)
    return {status.beat_id: variant.narration_mp3(status.beat_id) for status in voiced}


def _voice_clip(mp3: Path, line: FittedLine, variant: Project, limit: int, folder: Path) -> Path:
    """The line as it plays: at its speed (the pitch kept), shaped and staged as a beat of ``variant``
    (a room's tail faded out by ``limit`` samples), as a WAV in ``folder``."""
    out = folder / f"{line.beat_id}.wav"
    if line.speed > 1:
        fast = folder / f"{line.beat_id}_fast.wav"
        fast.parent.mkdir(parents=True, exist_ok=True)
        args = ["-i", str(mp3), "-vn", "-af", ",".join(atempo_chain(line.speed)), "-ar", str(RATE), "-c:a", "pcm_s16le", str(fast)]
        run_ffmpeg(find_ffmpeg(), args, f"speeding up {mp3.name}")
        mp3 = fast
    samples = shape_voice(stereo(decode_audio(mp3)), RATE, line.shape)
    spec, beat = next((scene, beat) for scene, beat in variant.beats() if beat.id == line.beat_id)
    staging = _staging(variant, spec, beat)
    write_wav(out, samples if staging.plain else stage_voice(samples, staging, limit))
    return out


def _clip_sounds(base: Project, timings: Mapping[str, Any], folder: Path) -> list[tuple[float, Path]]:
    """The own sound of each ``video_clip`` scene of the video, with the time it starts at; it fades
    out where the next scene's transition overlaps it."""
    clips = []
    overlaps = [scene.get("transition", {}).get("overlap", 0.0) for scene in timings["scenes"][1:]] + [0.0]
    for spec, scene, overlap in zip(base.config.scenes, timings["scenes"], overlaps):
        slots = [BeatSlot(beat, b["start"], b["end"], b["end"] - b["start"]) for beat, b in zip(spec.beats, scene["beats"])]
        wav = clip_sound(base, SceneSlot(spec, scene["start"], scene["duration"], slots), folder)
        if wav is not None:
            if overlap:
                samples, faded = stereo(decode_audio(wav)), round(overlap * RATE)
                samples[-faded:] *= mix._ramp(np.arange(faded) / faded)[:, None]
                write_wav(wav, samples)
            clips.append((scene["start"], wav))
    return clips


def _effects(base: Project, timings: dict[str, Any], total: int, path: Path) -> Path | None:
    """The video's sound effects on one track, as its render places them; ``None`` without any."""
    events = [SfxEvent.from_json(event) for scene in timings["scenes"] for event in scene.get("sfx", [])]
    if not events:
        return None
    ducking = mix.sting_ducking(base, timings, total) if any(event.duck for event in events) else None
    library = SoundLibrary(base.root)
    write_track(path, events, total, library, base.config.sfx.gain, ducking, musicfit.composed_stings(base, timings, events, library))
    return path


def _work_folder(base: Project, variant: Project, preview: bool) -> tuple[Path, AbstractContextManager[None]]:
    """The folder of the tracks a run makes, and the lock that refuses another run using it."""
    render_dir = base.render_dir(preview)
    folder = render_dir / "dub" / str(variant.variant)
    lock = base.build_dir / LOCKS_DIR / f"{render_dir.name}_dub_{variant.variant}.lock"
    return folder, folder_lock(lock, f"the dub track in {folder.relative_to(base.root).as_posix()}/")


def write_dub_track(
    base: Project, variant: Project, preview: bool = False, audio_format: Literal["m4a", "mp3", "wav"] = "m4a", max_speed: float = 1.2
) -> DubTrackResult:
    """Write ``<video>.<language>.<audio_format>`` beside the rendered video of ``base`` (the same
    project without a variant): ``variant``'s narration with the video's music and effects.

    Raises :class:`VidgenError`, before writing anything, when the variant does not fit the video
    (:func:`~vidgen.translated_subtitles.translated_video`), the video was rendered without sound, a
    beat has no current recording, or a line stays too long at ``max_speed`` (:func:`fit_lines`)."""
    from vidgen import extensions

    if not 1 <= max_speed <= MAX_SPEED:
        raise VidgenError(f"--max-speed must be from 1 to {MAX_SPEED:g}")
    checked = translated_video(base, variant, preview)
    video, timings = checked.video, checked.timings
    if timings.get("audio") is False:
        raise VidgenError(f"{video.name} was rendered with --no-audio, so the times of its sounds are not known; run `{_render_command(base, preview)}`")
    checked.warn("say")
    output = video.with_name(f"{video.stem}.{checked.language}.{audio_format}")
    for project in (base, variant):
        refuse_overwriting_sources(project, [output])
    folder, lock = _work_folder(base, variant, preview)
    with extensions.project_session(base), lock:
        recordings = _narration(variant)
        bounds = {beat_id: speech_bounds(mp3) for beat_id, mp3 in recordings.items()}
        lines = fit_lines(base, timings, {beat_id: end for beat_id, (_, end) in bounds.items()}, max_speed)
        # the music ducks under these lines, not under the base's; a beat with nothing to say ducks it all along
        spoken = {line.beat_id: line.heard(bounds[line.beat_id]) for line in lines}
        dubbed = {
            **timings,
            "scenes": [
                {**scene, "beats": [{**beat, "speech": spoken.get(beat["id"], (beat["start"], beat["end"]))} for beat in scene["beats"]]}
                for scene in timings["scenes"]
            ],
        }
        total = round(timings["duration"] * RATE)
        scene_ends = {beat["id"]: scene["start"] + scene["duration"] for scene in timings["scenes"] for beat in scene["beats"]}
        try:
            clips = [
                (line.start, _voice_clip(recordings[line.beat_id], line, variant, round((scene_ends[line.beat_id] - line.start) * RATE), folder / "voice"))
                for line in lines
            ]
            voice, mixed = folder / "voice.wav", folder / "mix.wav"
            write_voice_track(voice, base, [], total, clips + _clip_sounds(base, timings, folder / "clips"))
            effects = _effects(base, dubbed, total, folder / "sfx.wav")
            mix.mix_audio(base, dubbed, [voice], effects, mixed, always_write=True)
            audio_encode.encode(mixed, output, AudioOutputConfig(format=audio_format), {})
            record_dub_track(base, preview, (video, timings), str(variant.variant), output, max_speed, audio_format)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    return DubTrackResult(
        output, video, checked.language, total / RATE, {line.beat_id: line.speed for line in lines if line.speed > 1},
        [line.beat_id for line in lines if line.shape.cut is not None], checked.untranslated, checked.stale, checked.outdated,
    )
