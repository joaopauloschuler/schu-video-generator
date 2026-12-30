"""``narration: {trim: ..., level_lines: ...}``: the lines play without the silence around their speech, or equally loud, from
copies in ``build/``, whatever reads them sees the same copy, and the recordings stay as they are. The recordings are tones with known silences."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from conftest import minimal_config

from vidgen import narration_lines
from vidgen.audio_only import _voice_samples
from vidgen.cartoon.directing import _beat_seconds
from vidgen.cartoon.visemes import REST, VisemeCue, VisemeTrack, beat_visemes, read_visemes, write_visemes
from vidgen.config import NarrationConfig, NarrationTrim
from vidgen.cues import caption_ends
from vidgen.delivery import speech_lines
from vidgen.errors import VidgenError
from vidgen.film_at import words_at
from vidgen.lint.run import _into_beat
from vidgen.loudness import integrated_loudness
from vidgen.mix import speech_spans
from vidgen.overlap import VoiceShape, beat_last_word, beat_lines
from vidgen.project import Project
from vidgen.render.fingerprint import fingerprint_inputs, scene_fingerprint
from vidgen.sfx import BUILTIN_SOUNDS, RATE, decode_audio, stereo, write_wav
from vidgen.speech import audio_duration, read_alignment, speech_bounds, write_alignment
from vidgen.speech_flags import WordFlag
from vidgen.staging import VoiceStaging
from vidgen.videogen.freshness import InputSources
from vidgen.videoplan import beat_seconds
from vidgen.voicesounds import SOUND_GAP
from vidgen.web.music import music_inputs
from vidgen.word_anchors import beat_words

TEXT = "one two"
#: Beat id -> silence before, speech, silence after (seconds).
SOUNDS = {"a": (0.45, 1.0, 0.67), "b": (0.2, 0.6, 0.5)}
LEAD, TAIL = 0.03, 0.05
STEP = 0.0101   # speech_bounds measures in steps of 10 ms


def record(folder: Path, beat_id: str, before: float, speech: float, after: float, level: float = 0.3) -> None:
    """A recording with the word times and visemes `vidgen tts` stores: "one" takes the first half of the speech, "two" the second."""
    tone = level * np.sin(2 * np.pi * 440 * np.arange(round(speech * RATE)) / RATE)
    mp3 = folder / f"{beat_id}.mp3"
    write_wav(mp3, np.concatenate([np.zeros(round(before * RATE)), tone, np.zeros(round(after * RATE))]).astype(np.float32))
    middle, end = before + speech / 2, before + speech
    starts, ends = [before] * 4 + [middle] * 3, [middle] * 4 + [end + after / 2] * 3   # the last word is stored past its sound
    times = {"characters": list(TEXT), "character_start_times_seconds": starts, "character_end_times_seconds": ends}
    write_alignment(folder, beat_id, TEXT, mp3.read_bytes(), times)
    cues = (VisemeCue(0.0, before, REST), VisemeCue(before, end, "A"), VisemeCue(end, end + after, REST))
    write_visemes(folder, beat_id, TEXT, mp3.read_bytes(), VisemeTrack(cues, "kokoro", "kokoro"))


def film(make_project: Any, trim: Any = True, beats: list[dict[str, Any]] | None = None, level_lines: Any = None, **extra: Any) -> Project:
    beats = beats if beats is not None else [{"id": beat_id, "text": TEXT} for beat_id in SOUNDS]
    scenes = [{"id": "talk", "type": "text_card", "params": {"text": "Hi"}, "beats": beats}]
    narration = {"pad": 0.4, **({} if trim is None else {"trim": trim}), **({} if level_lines is None else {"level_lines": level_lines})}
    root = make_project(minimal_config(scenes=scenes, narration=narration, **extra))
    for beat_id, sound in SOUNDS.items():
        if not (root / "audio" / f"{beat_id}.mp3").is_file():
            record(root / "audio", beat_id, *sound)
    return Project.load(root)


def flat(pairs: Any) -> list[float]:
    return [value for pair in pairs for value in pair]


def contents(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def test_a_copy_holds_the_speech_with_its_margins_and_moved_times(make_project) -> None:
    project = film(make_project)
    recordings = contents(project.audio_dir)
    folder = project.narration_dir
    assert folder == project.root / "build" / "narration" / "video.yaml"
    for beat_id, (before, speech, _) in SOUNDS.items():
        mp3 = project.narration_mp3(beat_id)
        assert mp3 == folder / f"{beat_id}.mp3" and audio_duration(mp3) == pytest.approx(LEAD + speech + TAIL, abs=STEP)
        assert speech_bounds(mp3) == pytest.approx((LEAD, LEAD + speech), abs=STEP)
        assert project.narration_cut(beat_id) == pytest.approx(before - LEAD, abs=STEP)
        times = read_alignment(folder, beat_id, TEXT)
        assert times is not None and times["starts"] == pytest.approx([LEAD] * 4 + [LEAD + speech / 2] * 3, abs=STEP)
        assert times["ends"][-1] == pytest.approx(audio_duration(mp3), abs=1e-4)   # never past the end
        track = read_visemes(folder, beat_id, TEXT)
        assert track is not None and track.source == "kokoro"
        assert flat(cue[:2] for cue in track.cues) == pytest.approx([0, LEAD, LEAD, LEAD + speech, LEAD + speech, LEAD + speech + TAIL], abs=STEP)
    assert contents(project.audio_dir) == recordings


def test_every_reader_sees_the_same_line(make_project) -> None:
    project = film(make_project, {"lead": 0.1, "tail": 0.2})
    for beat_id, (_, speech, _) in SOUNDS.items():
        beat, length = project.beat(beat_id), 0.1 + speech + 0.2
        placed: Any = SimpleNamespace(id=beat_id, shape=VoiceShape(), staging=VoiceStaging())
        lengths = [beat_seconds(project, beat_id, TEXT), beat_words(project, beat)[0], _beat_seconds(project, beat),
                   beat_visemes(project, beat_id).cues[-1].end, len(_voice_samples(project, placed, RATE * 9)) / RATE]
        assert lengths == pytest.approx([length] * len(lengths), abs=STEP)
        assert [w.start for w in beat_words(project, beat)[1]] == pytest.approx([0.1, 0.1 + speech / 2], abs=STEP)
        last_word = beat_last_word(project, beat)
        assert last_word is not None and last_word[0] == pytest.approx(0.1 + speech / 2, abs=STEP)
        shot: Any = SimpleNamespace(beat=beat)
        assert InputSources(project)._mp3(shot) == project.narration_mp3(beat_id)

    starts = {"a": 0.0, "b": 2.0}
    beats = [{"id": b, "text": TEXT, "start": starts[b], "end": starts[b] + 0.3 + SOUNDS[b][1], "source": "audio"} for b in SOUNDS]
    timings = {"scenes": [{"id": "talk", "start": 0.0, "duration": 4.0, "beats": beats}], "duration": 4.0}
    speech = [(starts[b] + 0.1, starts[b] + 0.1 + SOUNDS[b][1]) for b in SOUNDS]
    assert flat(speech_spans(project, timings)) == pytest.approx(flat(speech), abs=STEP)
    assert flat(line[2:] for line in speech_lines(project, timings)) == pytest.approx(flat(speech), abs=STEP)
    said = words_at(project, timings, beats[0], 0.1 + 0.75)
    assert said is not None and said.now == "two"
    assert caption_ends([("a", 0.0, 1.3), ("b", 0.5, 1.4)], project.narration_dir)[0] == pytest.approx(1.1, abs=STEP)


def test_only_these_modules_read_the_recordings() -> None:
    """Any other module must read the lines as they are played: ``Project.narration_dir`` or ``narration_mp3``."""
    package = Path(narration_lines.__file__).parent
    readers = {path.relative_to(package).as_posix() for path in package.rglob("*.py") if re.search(r"(project|variant|base)\.audio_dir", path.read_text(encoding="utf-8"))}
    assert {name for name in readers if not name.startswith("tts/")} == {
        "narration_lines.py", "narration_import.py", "narration_save.py", "readback.py", "jsonout.py", "publish.py",
        "mix.py", "shorts_suggest.py", "slides.py", "render/pipeline.py", "render/size_limit.py", "scenes/cutaways.py",   # whether there is audio, or its folder in a message
        "render/fingerprint.py", "web/music.py",   # whether it changed
    }


def test_pad_from_speech_measures_the_trimmed_line(make_project) -> None:
    project = film(make_project)
    project.config.narration.pad_from = "speech"
    lines = beat_lines(project, project.config.scenes[0].beats, lambda beat: beat_seconds(project, beat.id, beat.text))
    assert flat((line.speech_start, line.speech_end) for line in lines) == pytest.approx(flat((LEAD, LEAD + s) for _, s, _ in SOUNDS.values()), abs=STEP)


def test_without_trim_and_level_lines_nothing_changes(make_project) -> None:
    project = film(make_project, None)
    assert project.narration_dir == project.audio_dir and project.narration_mp3("a") == project.audio_dir / "a.mp3" and project.narration_cut("a") == 0.0
    assert beat_seconds(project, "a", TEXT) == pytest.approx(sum(SOUNDS["a"]), abs=1e-3)
    assert not (project.root / "build" / "narration").exists()
    inputs, music = fingerprint_inputs(project, "talk"), music_inputs(project, 10)
    assert not {"trim", "level_lines"} & {*inputs["config"]["narration"], *music} and "line_gains" not in inputs
    trimmed = film(make_project, True)
    assert fingerprint_inputs(trimmed, "talk")["config"]["narration"]["trim"] == {"lead": LEAD, "tail": TAIL} == music_inputs(trimmed, 10)["trim"]
    levelled = film(make_project, None, level_lines=True)
    inputs = fingerprint_inputs(levelled, "talk")
    assert inputs["config"]["narration"]["level_lines"] == -21 == music_inputs(levelled, 10)["level_lines"]
    assert "trim" not in inputs["config"]["narration"] and "line_gains" not in inputs


def test_a_copy_is_made_once_and_again_when_its_recording_or_the_margins_change(make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[str] = []
    cut = narration_lines._cut
    monkeypatch.setattr(narration_lines, "_cut", lambda *args: made.append(args[-1]) or cut(*args))

    def remade(project: Project, new_process: bool = True) -> list[str]:
        made.clear()
        if new_process:
            narration_lines._CURRENT.clear()
        assert project.narration_dir.is_dir()
        return list(made)

    project = film(make_project)
    assert remade(project) == ["a.mp3", "b.mp3"]
    assert remade(project, new_process=False) == remade(project) == []
    record(project.audio_dir, "b", 0.4, 0.9, 0.1)
    assert remade(project, new_process=False) == ["b.mp3"] and beat_seconds(project, "b", TEXT) == pytest.approx(LEAD + 0.9 + TAIL, abs=STEP)
    before, copies = scene_fingerprint(project, "talk"), contents(project.narration_dir)
    shutil.rmtree(project.build_dir)
    assert scene_fingerprint(project, "talk") == before   # nothing is rendered again
    assert remade(project, new_process=False) == ["a.mp3", "b.mp3"] and contents(project.narration_dir) == copies
    (project.narration_dir / "a.mp3").write_bytes(b"cut short")
    assert remade(project, new_process=False) == ["a.mp3"]
    wider = film(make_project, {"tail": 0.3})
    assert remade(wider, new_process=False) == ["a.mp3", "b.mp3"] and scene_fingerprint(wider, "talk") != before
    (project.audio_dir / "a.mp3").unlink()
    assert not wider.narration_mp3("a").exists() and read_alignment(wider.narration_dir, "a", TEXT) is None


def test_times_of_another_recording_are_not_copied(make_project) -> None:
    project = film(make_project)
    write_wav(project.audio_dir / "a.mp3", np.repeat([0.0, 0.3], RATE // 2).astype(np.float32))
    assert read_alignment(project.narration_dir, "a", TEXT) is None and read_visemes(project.narration_dir, "a", TEXT) is None
    assert speech_bounds(project.narration_mp3("a"))[0] == pytest.approx(LEAD, abs=STEP)


def test_a_silent_unreadable_or_tight_recording_is_copied_as_it_is(make_project) -> None:
    beats = [{"id": beat_id, "text": TEXT} for beat_id in ("silent", "unreadable", "tight")]
    project = film(make_project, beats=beats)
    write_wav(project.audio_dir / "silent.mp3", np.zeros(RATE, dtype=np.float32))
    (project.audio_dir / "unreadable.mp3").write_bytes(b"no sound")
    record(project.audio_dir, "tight", 0.02, 0.5, 0.04)
    for beat_id in ("silent", "unreadable", "tight"):
        assert project.narration_mp3(beat_id).read_bytes() == (project.audio_dir / f"{beat_id}.mp3").read_bytes()
        assert project.narration_cut(beat_id) == 0.0
    assert read_alignment(project.narration_dir, "tight", TEXT) == read_alignment(project.audio_dir, "tight", TEXT) is not None


def test_a_generated_sound_keeps_the_silence_it_plays_in(make_project) -> None:
    beats = [{"id": "a", "text": "[gasp] one two"}, {"id": "b", "text": "one two [sigh]"}]
    project = film(make_project, beats=beats, voice={"provider": "kokoro"})
    gasp, sigh = (BUILTIN_SOUNDS[name].duration + SOUND_GAP for name in ("gasp", "sigh"))
    assert speech_bounds(project.narration_mp3("a"))[0] == pytest.approx(min(gasp, SOUNDS["a"][0]), abs=STEP)
    assert beat_seconds(project, "a", TEXT) == pytest.approx(min(gasp, SOUNDS["a"][0]) + 1.0 + TAIL, abs=STEP)
    assert beat_seconds(project, "b", TEXT) == pytest.approx(LEAD + 0.6 + min(sigh, SOUNDS["b"][2]), abs=STEP)


def heard_lufs(mp3: Path) -> float:
    """The loudness of the speech in ``mp3`` on both channels, repeated because integrated loudness needs 0.4 s."""
    first, last = speech_bounds(mp3)
    return integrated_loudness(np.tile(stereo(decode_audio(mp3)[round(first * RATE):round(last * RATE)]), (20, 1)))


def test_level_lines_plays_every_line_equally_loud_and_moves_nothing(make_project) -> None:
    beats = [{"id": beat_id, "text": TEXT} for beat_id in ("quiet", "loud", "short")]
    project = film(make_project, None, beats, level_lines=True)
    record(project.audio_dir, "quiet", 0.45, 1.0, 0.67, 0.02)
    record(project.audio_dir, "loud", 0.2, 0.9, 0.3, 0.6)
    record(project.audio_dir, "short", 0.3, 0.2, 0.4, 0.05)   # too short for integrated loudness
    recordings = contents(project.audio_dir)
    assert project.narration_dir == project.root / "build" / "narration" / "video.yaml"
    for beat_id in ("quiet", "loud", "short"):
        recording, mp3 = project.audio_dir / f"{beat_id}.mp3", project.narration_mp3(beat_id)
        assert heard_lufs(mp3) == pytest.approx(-21, abs=0.3) and abs(heard_lufs(recording) + 21) > 2
        assert audio_duration(mp3) == pytest.approx(audio_duration(recording), abs=1e-3) and speech_bounds(mp3) == pytest.approx(speech_bounds(recording), abs=STEP)
        assert project.narration_cut(beat_id) == 0.0
        times, stored = read_alignment(project.narration_dir, beat_id, TEXT), read_alignment(project.audio_dir, beat_id, TEXT)
        track, shapes = read_visemes(project.narration_dir, beat_id, TEXT), read_visemes(project.audio_dir, beat_id, TEXT)
        assert times and stored and times["starts"] == pytest.approx(stored["starts"], abs=1e-3) and times["ends"] == pytest.approx(stored["ends"], abs=1e-3)
        assert track and shapes and flat(cue[:2] for cue in track.cues) == pytest.approx(flat(cue[:2] for cue in shapes.cues), abs=1e-3)
    assert contents(project.audio_dir) == recordings


def test_a_trimmed_line_keeps_the_level_of_its_recording(make_project) -> None:
    project = film(make_project)
    assert heard_lufs(project.narration_mp3("a")) == pytest.approx(heard_lufs(project.audio_dir / "a.mp3"), abs=0.1)


def test_level_lines_and_trim_make_one_copy_and_a_boost_never_clips(make_project) -> None:
    project = film(make_project, True, level_lines=-10)
    record(project.audio_dir, "a", 0.45, 1.0, 0.67, 0.02)
    mp3 = project.narration_mp3("a")
    assert audio_duration(mp3) == pytest.approx(LEAD + 1.0 + TAIL, abs=STEP) and project.narration_cut("a") == pytest.approx(0.45 - LEAD, abs=STEP)
    assert heard_lufs(mp3) == pytest.approx(-10, abs=0.3) and np.abs(decode_audio(mp3)).max() < 1
    louder = film(make_project, True, level_lines=-20)
    assert heard_lufs(louder.narration_mp3("a")) == pytest.approx(-20, abs=0.3)   # another level makes the copy again


def test_a_silent_or_unreadable_recording_is_not_levelled(make_project) -> None:
    beats = [*({"id": beat_id, "text": TEXT} for beat_id in ("silent", "unreadable")), {"id": "room", "text": "..."}]
    project = film(make_project, None, beats, level_lines=True)
    record(project.audio_dir, "room", 0.1, 1.0, 0.1, 0.002)   # the noise of a room, recorded for a beat that says nothing
    write_wav(project.audio_dir / "silent.mp3", np.zeros(RATE, dtype=np.float32))
    (project.audio_dir / "unreadable.mp3").write_bytes(b"no sound")
    for beat_id in ("silent", "unreadable", "room"):
        assert project.narration_mp3(beat_id).read_bytes() == (project.audio_dir / f"{beat_id}.mp3").read_bytes()


def test_an_emotion_plays_above_or_below_the_level(make_project) -> None:
    beats = [{"id": "a", "text": TEXT, "emotion": "whisper"}, {"id": "b", "text": TEXT, "voice": "pip"}]
    project = film(make_project, None, beats, level_lines=True, voices={"pip": {"emotion": {"like": "neutral", "gain": 2}}})
    assert [heard_lufs(project.narration_mp3(beat_id)) for beat_id in ("a", "b")] == pytest.approx([-30, -19], abs=0.3)
    assert fingerprint_inputs(project, "talk")["line_gains"] == {"a": -9.0, "b": 2.0}


def test_a_variant_trims_the_shared_recordings_its_own_way(make_project) -> None:
    base = film(make_project, variants={"calm": {"narration": {"trim": {"lead": 0.2, "tail": 0.2}}}})
    calm = Project.load(base.root, variant="calm")
    assert calm.audio_dir == base.audio_dir
    for _ in range(2):
        assert speech_bounds(calm.narration_mp3("a"))[0] == pytest.approx(0.2, abs=STEP) and speech_bounds(base.narration_mp3("a"))[0] == pytest.approx(LEAD, abs=STEP)


def test_word_flags_are_told_in_the_line_as_it_plays() -> None:
    flag = WordFlag("talk", "a", "won", "one", "unclear", ["mismatch"], 0.9, 1.2)
    moved = _into_beat(flag, 0.4)
    assert (moved.start, moved.end) == pytest.approx((0.5, 0.8)) and flag.start == 0.9


def test_the_setting(make_project) -> None:
    assert NarrationConfig().trim is False and NarrationConfig(trim=False).trim is False
    assert NarrationConfig(trim=True).trim == NarrationConfig.model_validate({"trim": {}}).trim == NarrationTrim(lead=LEAD, tail=TAIL)
    for wrong in (1, "yes", {"lead": -0.1}, {"head": 0.1}):
        with pytest.raises(VidgenError, match="narration.trim"):
            Project.load(make_project(minimal_config(narration={"trim": wrong})))
    assert NarrationConfig().level_lines is False and NarrationConfig(level_lines=True).level_lines == -21 and NarrationConfig(level_lines=-18).level_lines == -18
    for level in (0, 1, -9, -41, "loud"):
        with pytest.raises(VidgenError, match="narration.level_lines"):
            Project.load(make_project(minimal_config(narration={"level_lines": level})))
