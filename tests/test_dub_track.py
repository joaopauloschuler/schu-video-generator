"""``vidgen dub-track``: a variant's narration as an audio file for the base video. No render: the
video's timings are written by hand, and each recording is a WAV tone named ``.mp3`` (read by its content)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from conftest import write_clip
from test_json_output import documented, run_json
from test_run_locks import held_by_another_run

from vidgen import dub_track, mix
from vidgen.cli import main
from vidgen.config import VideoConfig
from vidgen.dub_track import DubTrackResult, FittedLine, fit_lines, write_dub_track
from vidgen.errors import VidgenError
from vidgen.filelock import LOCKS_DIR
from vidgen.overlap import VoiceShape
from vidgen.project import Project
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.sfx import RATE, decode_audio, write_wav
from vidgen.speech import audio_duration

#: The base video: beat id -> (start, end) in seconds. Scene ``one`` is 0.5-4.5 s, ``two`` 4.5-8 s.
TIMES = {"b1": (1.0, 2.0), "b2": (2.5, 4.0), "b3": (5.0, 6.5)}
SCENES = {"one": (0.5, 4.0, ("b1", "b2")), "two": (4.5, 3.5, ("b3",))}
DURATION = 8.0
PT = {"b1": "Primeira fala.", "b2": "Segunda fala.", "b3": "Terceira fala."}

Make = Callable[..., Path]


def config(**overrides: Any) -> dict[str, Any]:
    beats = {beat_id: {"id": beat_id, "text": f"This is line {beat_id}."} for beat_id in TIMES}
    scenes = [
        {"id": scene_id, "type": "text_card", "params": {"text": "Hi"}, "beats": [beats[b] for b in ids]} for scene_id, (_, _, ids) in SCENES.items()
    ]
    variants = {"pt": {"language": "pt-BR", "translations": "pt.yaml"}}
    return {"title": "Test", "output": "out", "language": "en", "audio": {"normalize": False}, "scenes": scenes, "variants": variants, **overrides}


def record(path: Path, seconds: float, silence: float = 0.0, freq: float = 440.0) -> None:
    """A recording: a tone of ``seconds``, then ``silence``."""
    tone = 0.3 * np.sin(2 * np.pi * freq * np.arange(round(seconds * RATE)) / RATE)
    write_wav(path, np.concatenate([tone, np.zeros(round(silence * RATE))]).astype(np.float32))


@pytest.fixture
def rendered(make_project: Make, monkeypatch: pytest.MonkeyPatch) -> Make:
    """Write a project with hand-written timings standing for its rendered video, and the recordings
    of its variant ``pt`` (beat id -> seconds of speech)."""

    def make(data: dict[str, Any] | None = None, seconds: dict[str, float] | None = None, sfx: list[dict[str, Any]] | None = None, **timed: Any) -> Path:
        data = config() if data is None else data
        root = make_project(data)
        texts = {b["id"]: b["text"] for s in data["scenes"] for b in s["beats"]}
        entries = {f"scenes.{scene}.beats.{b}.text": PT[b] for scene, (_, _, ids) in SCENES.items() for b in ids if b in texts}
        (root / "pt.yaml").write_text(yaml.safe_dump({"version": 1, "entries": entries}), encoding="utf-8")
        for beat_id, length in ({"b1": 0.8, "b2": 1.0, "b3": 1.2} if seconds is None else seconds).items():
            record(root / "audio" / "pt" / f"{beat_id}.mp3", length)
        timings = {
            "duration": DURATION, "audio": True,
            "scenes": [
                {"id": s["id"], "start": SCENES[s["id"]][0], "duration": SCENES[s["id"]][1], "sfx": sfx if k == 0 and sfx else [],
                 "beats": [{"id": b["id"], "start": TIMES[b["id"]][0], "end": TIMES[b["id"]][1], "text": texts[b["id"]]} for b in s["beats"]]}
                for k, s in enumerate(data["scenes"])
            ],
            **timed,
        }
        monkeypatch.setattr(
            "vidgen.translated_subtitles.source_video", lambda project, preview: (project.output_path(preview), json.loads(json.dumps(timings)))
        )
        (root / "output").mkdir()
        return root

    return make


def dub(root: Path, audio_format: Any = "wav", **options: Any) -> DubTrackResult:
    return write_dub_track(Project.load(root), Project.load(root, variant="pt"), audio_format=audio_format, **options)


def heard(sound: np.ndarray, level: float = 0.02) -> list[tuple[float, float]]:
    """The spans (seconds, in 10 ms steps) in which ``sound`` is louder than ``level``."""
    step = RATE // 100
    loud = np.abs(sound[: len(sound) // step * step]).max(axis=1).reshape(-1, step).max(axis=1) > level
    edges = np.flatnonzero(np.diff(np.concatenate([[False], loud, [False]]).astype(int)))
    return [(a / 100, b / 100) for a, b in zip(edges[::2], edges[1::2])]


# ----- fitting ---------------------------------------------------------------------------------------


def fitted(needed: dict[str, float], max_speed: float = 1.2, **second: Any) -> list[FittedLine]:
    """:func:`fit_lines` on the test video, whose second beat has the keys ``second``."""
    data = config()
    data["scenes"][0]["beats"][1].update(second)
    timings = {"scenes": [
        {"id": s, "start": start, "duration": length, "beats": [{"id": b, "start": TIMES[b][0], "end": TIMES[b][1]} for b in ids]}
        for s, (start, length, ids) in SCENES.items()
    ]}
    if "overlap" in second:   # b1 of the base goes on until 3.0 s, under b2
        timings["scenes"][0]["beats"][0]["end"] = 3.0
    base = Project(Path("."), Path("video.yaml"), VideoConfig.model_validate(data), None)
    return fit_lines(base, timings, needed, max_speed)


def test_a_line_that_fits_plays_as_recorded() -> None:
    # until 0.1 s before the next beat; until the scene's end; the last scene ends at 8 s
    assert fitted({"b1": 1.4, "b2": 2.0, "b3": 3.0}) == [
        FittedLine("b1", 1.0, 1.0, VoiceShape()), FittedLine("b2", 2.5, 1.0, VoiceShape()), FittedLine("b3", 5.0, 1.0, VoiceShape())
    ]


def test_a_longer_line_is_sped_up_just_enough() -> None:
    [line] = fitted({"b1": 1.6})
    assert 1.6 / 1.4 <= line.speed < 1.6 / 1.4 + 0.001 and line.shape.plain
    assert fitted({"b2": 2.4})[0].speed == 1.2   # exactly the limit


def test_lines_that_stay_too_long_are_listed_together() -> None:
    with pytest.raises(VidgenError) as error:
        fitted({"b1": 2.1, "b2": 1.0, "b3": 3.9})
    message = str(error.value)
    assert "2 line(s) are too long" in message and "b2" not in message and "--max-speed 1.5" in message
    assert "b1: needs 2.10 s, has 1.40 s; 0.35 s over at 1.2x, fits at 1.5x" in message and "b3: needs 3.90 s, has 3.00 s" in message
    assert error.value.details["too_long"][1] == {"beat": "b3", "needed": 3.9, "available": 3.0, "over": 0.25, "speed": 1.3}
    assert len(fitted({"b1": 2.1, "b3": 3.9}, 1.5)) == 2   # the speed it names is enough
    with pytest.raises(VidgenError) as error:
        fitted({"b1": 4.0})
    assert "--max-speed" not in str(error.value)   # it would need more than 2x


def test_a_line_the_next_beat_overlaps_may_go_on_as_long_as_the_bases() -> None:
    [line] = fitted({"b1": 1.9}, overlap=0.5)
    assert line == FittedLine("b1", 1.0, 1.0, VoiceShape(dip_from=1.5))
    assert fitted({"b1": 2.2}, overlap=0.5)[0].speed == 1.1
    with pytest.raises(VidgenError, match="b1: needs 2.60 s, has 2.00 s"):
        fitted({"b1": 2.6}, overlap=0.5)


def test_a_line_the_next_beat_interrupts_is_cut_there_only_when_it_must() -> None:
    assert fitted({"b1": 1.8}, interrupt=True)[0] == FittedLine("b1", 1.0, 1.2, VoiceShape())
    [line] = fitted({"b1": 4.0}, interrupt=True)
    assert line == FittedLine("b1", 1.0, 1.2, VoiceShape(cut=1.5))
    assert line.heard((0.12, 4.0)) == (1.1, 2.5)


# ----- the file --------------------------------------------------------------------------------------


def test_each_line_starts_at_its_beat_in_a_file_as_long_as_the_video(rendered: Make) -> None:
    root = rendered(seconds={"b1": 1.61, "b2": 1.0, "b3": 1.2})
    record(root / "audio" / "pt" / "b3.mp3", 1.2, silence=3.0)   # trailing silence needs no room
    result = dub(root)
    assert result.file == root / "output" / "out.pt-BR.wav" and result.source == root / "output" / "out.mp4"
    sound = decode_audio(result.file)
    assert sound.shape == (DURATION * RATE, 2) and result.seconds == DURATION
    assert result.speeds == {"b1": pytest.approx(1.15)} and result.cut == []
    spans = heard(sound)
    assert [a for a, _ in spans] == pytest.approx([1.0, 2.5, 5.0], abs=0.02)
    assert [b for _, b in spans] == pytest.approx([2.4, 3.5, 6.2], abs=0.04)
    fast = np.abs(np.fft.rfft(sound[round(1.2 * RATE):round(2.2 * RATE), 0]))
    assert np.argmax(fast) == pytest.approx(440, abs=3)   # the pitch is kept
    assert [p.name for p in (root / "output").iterdir()] == ["out.pt-BR.wav"] and not list((root / "build").rglob("*.wav"))


@pytest.mark.parametrize("audio_format", ["m4a", "mp3"])
def test_an_encoded_file_is_as_long_as_the_video(rendered: Make, audio_format: str) -> None:
    result = dub(rendered(), audio_format, preview=True)
    assert result.file.name == f"out_preview.pt-BR.{audio_format}"
    assert audio_duration(result.file) == pytest.approx(DURATION, abs=0.05)
    assert [a for a, _ in heard(decode_audio(result.file))] == pytest.approx([1.0, 2.5, 5.0], abs=0.05)


def test_an_interrupted_line_stops_at_the_next(rendered: Make) -> None:
    data = config()
    data["scenes"][0]["beats"][1]["interrupt"] = True
    root = rendered(data, {"b1": 3.0, "b2": 0.5, "b3": 1.0})
    record(root / "audio" / "pt" / "b2.mp3", 0.01, silence=0.5)
    result = dub(root)
    assert result.cut == ["b1"] and result.speeds == {"b1": 1.2}
    assert heard(decode_audio(result.file))[0] == pytest.approx((1.0, 2.55), abs=0.02)   # with its short fade


def test_a_line_goes_on_quieter_under_one_that_overlaps_it(rendered: Make) -> None:
    data = config()
    data["scenes"][0]["beats"][1]["overlap"] = 0.5
    times = [{"id": "b1", "start": 1.0, "end": 3.0, "text": "This is line b1."}, {"id": "b2", "start": 2.5, "end": 4.0, "text": "This is line b2."}]
    scenes = [{"id": "one", "start": 0.5, "duration": 4.0, "beats": times},
              {"id": "two", "start": 4.5, "duration": 3.5, "beats": [{"id": "b3", "start": 5.0, "end": 6.5, "text": "This is line b3."}]}]
    root = rendered(data, {"b1": 1.9, "b3": 1.0}, scenes=scenes)
    record(root / "audio" / "pt" / "b2.mp3", 0.01, silence=0.5)
    sound = decode_audio(dub(root).file)
    assert heard(sound)[0] == pytest.approx((1.0, 2.9), abs=0.02)
    before, under = (np.abs(sound[round(t * RATE):round((t + 0.1) * RATE)]).max() for t in (2.3, 2.7))
    assert 20 * np.log10(under / before) == pytest.approx(-3, abs=0.1)


def test_another_run_for_the_same_variant_is_refused(rendered: Make) -> None:
    root = rendered()
    with held_by_another_run(root / "build" / LOCKS_DIR / "final_dub_pt.lock"):
        with pytest.raises(VidgenError, match=r"another run of vidgen \(process 4321\) is writing the dub track in build/final/dub/pt/"):
            dub(root)
    assert dub(root).file.is_file()


def test_a_line_too_long_leaves_an_earlier_file_alone(rendered: Make) -> None:
    root = rendered(seconds={"b1": 3.0, "b2": 1.0, "b3": 1.0})
    earlier = root / "output" / "out.pt-BR.wav"
    earlier.write_bytes(b"earlier")
    with pytest.raises(VidgenError, match="b1: needs 3.00 s"):
        dub(root)
    assert earlier.read_bytes() == b"earlier" and list((root / "output").iterdir()) == [earlier]


def test_a_missing_or_outdated_recording_is_named_with_its_command(rendered: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    root = rendered(seconds={"b1": 0.8, "b2": 1.0})
    monkeypatch.chdir(root)
    (root / "audio" / "pt" / "b2.hash").write_text("0" * 40, encoding="utf-8")   # vidgen's, of another text
    with pytest.raises(VidgenError, match=r"variant 'pt' has no recording of b3 and a recording of an older text or voice for b2; run `vidgen tts --variant pt`"):
        dub(root)
    (root / "audio" / "pt" / "b2.hash").unlink()
    record(root / "audio" / "pt" / "b3.wav", 1.0)
    with pytest.raises(VidgenError, match=r"no recording of b3; run `vidgen narration import audio/pt/b3.wav --variant pt`$"):
        dub(root)
    assert not list((root / "output").iterdir())


def test_a_beat_with_nothing_to_say_needs_no_recording(rendered: Make) -> None:
    data = config()
    data["scenes"][0]["beats"][1]["text"] = "..."
    root = rendered(data, {"b1": 0.8, "b3": 1.0})
    translations = yaml.safe_load((root / "pt.yaml").read_text(encoding="utf-8"))
    del translations["entries"]["scenes.one.beats.b2.text"]
    (root / "pt.yaml").write_text(yaml.safe_dump(translations), encoding="utf-8")
    assert len(heard(decode_audio(dub(root).file))) == 2


def test_warnings_name_what_the_base_and_the_recordings_still_say(rendered: Make, caplog: pytest.LogCaptureFixture) -> None:
    from vidgen.tts.cache import write_own_marker

    root = rendered()
    mp3 = root / "audio" / "pt" / "b1.mp3"
    write_own_marker(mp3.parent, "b1", mp3.read_bytes(), "Outra fala.")
    data = config()
    data["scenes"][1]["beats"][0]["text"] = "Edited since."
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    assert dub(root).outdated == ["b3"]
    messages = " | ".join(caplog.messages)
    assert "the video still says the old text of b3" in messages and "b1: your recording says an older text" in messages


def test_a_video_rendered_without_audio_is_refused(rendered: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    root = rendered(audio=False)
    monkeypatch.chdir(root)
    with pytest.raises(VidgenError, match=r"out.mp4 was rendered with --no-audio.*run `vidgen render`"):
        dub(root)
    with pytest.raises(VidgenError, match="--max-speed must be from 1 to 2"):
        dub(root, max_speed=2.5)


# ----- the video's own sounds ------------------------------------------------------------------------


def test_effects_and_the_sound_of_a_clip_play_as_in_the_video(rendered: Make) -> None:
    data = config()
    data["scenes"][1] = {"id": "two", "type": "video_clip", "params": {"path": "assets/clip.mp4", "volume": 1.0}, "beats": data["scenes"][1]["beats"]}
    root = rendered(data, sfx=[{"time": 0.2, "sound": "click"}])
    write_clip(root / "assets" / "clip.mp4", seconds=2.0)
    record(root / "audio" / "pt" / "b3.mp3", 0.01, silence=1.0)
    spans = heard(decode_audio(dub(root).file))
    assert spans[0][0] == pytest.approx(0.2, abs=0.02)   # the click
    assert spans[-1] == pytest.approx((4.5, 6.5), abs=0.06)   # the clip, from its scene's start


def test_the_sound_of_a_clip_fades_out_under_the_next_scene(rendered: Make) -> None:
    data = config()
    clip = {"path": "assets/clip.mp4", "volume": 1.0, "fade": False}
    data["scenes"][0] = {"id": "one", "type": "video_clip", "params": clip, "beats": data["scenes"][0]["beats"]}
    root = rendered(data, {"b1": 0.5, "b2": 0.5, "b3": 0.5})
    write_clip(root / "assets" / "clip.mp4", seconds=5.0)
    base = Project.load(root)
    timings = {"scenes": [
        {"start": 0.5, "duration": 4.0, "beats": [{"start": TIMES[b][0], "end": TIMES[b][1]} for b in ("b1", "b2")]},
        {"start": 3.5, "duration": 4.0, "beats": [{"start": 5.0, "end": 6.5}], "transition": {"type": "crossfade", "duration": 1.0, "overlap": 1.0}},
    ]}
    [(start, wav)] = dub_track._clip_sounds(base, timings, root / "build")
    sound = decode_audio(wav)
    level = [np.abs(sound[round(t * RATE):round((t + 0.05) * RATE)]).max() for t in (2.9, 3.475, 3.94)]
    assert start == 0.5 and len(sound) == 4 * RATE
    assert level[1] == pytest.approx(level[0] / 2, rel=0.1) and level[2] < 0.05 * level[0]


def test_music_dips_under_the_variants_lines_and_is_normalised(rendered: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    music = {"source": "calm", "fade_in": 0, "fade_out": 0, "duck": {"depth": 12, "attack": 0.1, "release": 0.1, "hold": 0}}
    root = rendered(config(music=music, audio={}), {"b1": 0.5, "b2": 1.0, "b3": 2.5})
    record(root / "audio" / "b1.mp3", 1.0)   # the base's own line is longer, another one shorter
    record(root / "audio" / "b3.mp3", 1.0)
    calls: list[tuple[Any, ...]] = []
    mix_audio = mix.mix_audio

    def recorded(*args: Any, **options: Any) -> mix.MixReport:
        calls.append((*args[:2], mix_audio(*args, **options)))
        return calls[-1][2]

    monkeypatch.setattr(dub_track.mix, "mix_audio", recorded)
    dub(root)
    [(base, timings, report)] = calls
    assert mix.speech_spans(base, timings) == [pytest.approx(span, abs=0.02) for span in ((1.0, 1.5), (2.5, 3.5), (5.0, 7.5))]
    [placed] = mix.plan_music(base, timings, round(DURATION * RATE))
    level = {t: 20 * np.log10(placed.gain[round(t * 100)]) for t in (1.3, 1.8, 7.0)}
    assert level[1.3] == pytest.approx(level[1.8] - 12, abs=0.1) and level[7.0] == pytest.approx(level[1.3], abs=0.1)
    assert report.normalized   # as with the base's own recordings


def test_a_voice_sits_where_the_variant_puts_it(rendered: Make) -> None:
    data = config()
    data["variants"]["pt"]["voice"] = {"pan": "left"}
    sound = decode_audio(dub(rendered(data)).file)
    left, right = np.abs(sound[round(1.2 * RATE):round(1.7 * RATE)]).max(axis=0)
    assert left > 2 * right


# ----- the command -----------------------------------------------------------------------------------


def test_command_and_json_document(rendered: Make, capsys: pytest.CaptureFixture[str]) -> None:
    root = rendered(seconds={"b1": 1.6, "b2": 1.0, "b3": 1.0})
    code, doc, _ = run_json(["dub-track", str(root), "--variant", "pt", "--format", "wav", "--json"], capsys)
    assert code == 0 and doc["command"] == "dub-track" and doc["variant"] == "pt" and doc["preview"] is False
    assert Path(doc["file"]).name == "out.pt-BR.wav" and Path(doc["source"]).name == "out.mp4" and (doc["language"], doc["seconds"]) == ("pt-BR", 8.0)
    assert doc["speeds"] == [{"beat": "b1", "speed": pytest.approx(1.143)}]
    assert doc["cut"] == doc["untranslated"] == doc["stale"] == doc["outdated"] == []
    documented(*doc)
    [(file, made)] = json.loads((root / "build" / "final" / "translated_files.json").read_text(encoding="utf-8")).items()
    assert file == "output/out.pt-BR.wav" and (made["kind"], made["variant"], made["audio_format"]) == ("dub track", "pt", "wav")
    code, doc, _ = run_json(["dub-track", str(root), "--variant", "pt", "--max-speed", "1", "--json"], capsys)
    assert code == 1 and doc["error"]["details"]["too_long"][0]["beat"] == "b1"
    assert main(["dub-track", str(root), "--variant", "pt"]) == 0
    out = capsys.readouterr().out
    assert "dub track [pt-BR]: 8.00 s for out.mp4" in out and "sped up: b1 1.143x" in out and "out.pt-BR.m4a" in out


def test_a_file_the_config_names_is_not_replaced(rendered: Make) -> None:
    root = rendered()
    song = root / "output" / "out.pt-BR.wav"
    record(song, 1.0)
    before = song.read_bytes()
    data = yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))
    data["variants"]["pt"]["music"] = {"source": "output/out.pt-BR.wav"}
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(VidgenError, match="out.pt-BR.wav is a file this project uses"):
        dub(root)
    assert song.read_bytes() == before


def test_a_change_of_these_modules_leaves_renders_current() -> None:
    assert {"dub_track.py", "translated_subtitles.py"} <= NOT_RENDER_INPUTS
