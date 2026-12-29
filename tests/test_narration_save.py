"""``vidgen.api.save_line``: speech a project's script made becomes the author's recording of a beat, with its word times.
The lines are tones."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from test_tts import FakeAPI, api, lines_config, run  # noqa: F401 (api: a fixture)
from vidgen.api import WordTime, save_line
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.sfx import RATE, decode_audio
from vidgen.speech import audio_duration, beat_word_times, speech_bounds
from vidgen.tts import audio_status

MakeProject = Callable[..., Path]
Words = Sequence[tuple[str, float, float]]
MS = 0.0011   # the times are stored in milliseconds
HELLO = [("Hello", 0.2, 0.5), ("there", 0.6, 1.0)]


def line(seconds: float = 1.2, rate: int = 24000, tone: tuple[float, float] = (0.2, 1.0), frequency: float = 440) -> np.ndarray:
    """A tone from ``tone[0]`` to ``tone[1]`` in a silent line."""
    t = np.arange(round(seconds * rate)) / rate
    return 0.3 * np.sin(2 * np.pi * frequency * t) * ((t >= tone[0]) & (t < tone[1]))


def project_of(make_project: MakeProject, *texts: str, **config: Any) -> Project:
    return Project.load(make_project(lines_config(*texts, **config)))


def word_times(project: Project, beat_id: str = "talk_b1") -> list[WordTime]:
    beat = project.beat(beat_id)
    mp3 = project.narration_mp3(beat_id)
    return beat_word_times(mp3.parent, beat_id, beat.text, 0.0, audio_duration(mp3), project.spoken(beat), project.config.language)


def said(project: Project, words: Words, seconds: float = 3.0) -> list[tuple[str, float, float]]:
    save_line(project, "talk_b1", line(seconds), 24000, words)
    return [(w.text, round(w.start, 2), round(w.end, 2)) for w in word_times(project)]


def test_a_saved_line_is_the_authors_and_has_its_word_times(make_project: MakeProject, api: FakeAPI) -> None:   # noqa: F811
    project = project_of(make_project, "Hello there.")
    mp3 = save_line(project, "talk_b1", line(), 24000, HELLO)
    assert mp3 == project.audio_dir / "talk_b1.mp3" and [s.state for s in audio_status(project)] == ["own"]
    assert word_times(project) == [WordTime("Hello", 0.2, 0.5), WordTime("there.", 0.6, pytest.approx(1.0))]
    assert run(project.root) == 0 and not api.requests and len(word_times(project)) == 2   # `vidgen tts` leaves it alone


@pytest.mark.parametrize(("rate", "channels"), [(8000, 1), (22050, 1), (24000, 2), (44100, 2), (96000, 1)])
def test_the_mp3_keeps_the_place_of_the_sound(make_project: MakeProject, rate: int, channels: int) -> None:
    project = project_of(make_project, "Hello there.")
    mono = line(rate=rate)
    mp3 = save_line(project, "talk_b1", mono if channels == 1 else np.column_stack([mono, 0 * mono]), rate)
    assert speech_bounds(mp3) == pytest.approx((0.2, 1.0), abs=0.021) and audio_duration(mp3) == pytest.approx(1.2, abs=0.002)
    decoded = decode_audio(mp3)
    middle = decoded[RATE // 2 : RATE * 3 // 4]
    assert np.abs(middle[:, 0]).max() == pytest.approx(0.3, abs=0.03)
    assert middle.shape[1] == 1 or channels == 1 or np.abs(middle[:, 1]).max() < 0.02


def test_the_same_samples_leave_the_mp3_and_other_words_replace_the_times(make_project: MakeProject) -> None:
    project = project_of(make_project, "Hello there.")
    mp3 = save_line(project, "talk_b1", line(), 24000, HELLO)
    before = mp3.stat()
    save_line(project, "talk_b1", line(), 24000, [("Hello", 0.2, 0.4), ("there", 0.4, 1.0)])
    after = mp3.stat()
    assert (after.st_mtime_ns, after.st_ino) == (before.st_mtime_ns, before.st_ino)
    assert not (project.audio_dir / ".replaced").exists() and word_times(project)[1].start == pytest.approx(0.4)


def test_what_a_line_replaces_is_kept(make_project: MakeProject, api: FakeAPI) -> None:   # noqa: F811
    project = project_of(make_project, "Hello there.")
    assert run(project.root) == 0
    save_line(project, "talk_b1", line(), 24000, HELLO)
    assert [take.read_bytes() for take in (project.audio_dir / ".takes").glob("*.mp3")] == [b"MP3:Hello there."]
    save_line(project, "talk_b1", line(), 24000)
    assert not (project.audio_dir / "talk_b1.align.json").exists()   # no words: the times are estimated again


def test_only_a_scripts_own_take_of_the_same_line_is_not_kept(make_project: MakeProject) -> None:
    from vidgen.narration_import import import_narration

    root = make_project(lines_config("Hello there.", cold_open=["talk_b1"]))
    project, mp3, kept = Project.load(root), root / "audio" / "talk_b1.mp3", root / "audio" / ".replaced"
    for frequency in (300, 350, 400):
        save_line(project, "talk_b1", line(frequency=frequency), 24000)
    assert not kept.exists()
    other = Project.load(make_project(lines_config("Hello you.", cold_open=["talk_b1"])))
    first = mp3.read_bytes()
    save_line(other, "talk_b1", line(frequency=300), 24000)
    assert {copy.read_bytes() for copy in kept.glob("talk_b1-*.mp3")} == {first}   # it says another text
    take = root / "talk_b1.mp3"
    take.write_bytes(mp3.read_bytes())
    import_narration(other, take)   # the person's now, though it is the same file
    save_line(other, "talk_b1", line(frequency=350), 24000)
    assert {copy.read_bytes() for copy in kept.glob("talk_b1-*.mp3")} == {first, take.read_bytes()}


def test_a_variant_and_a_cold_open_copy_get_the_line_in_their_places(make_project: MakeProject) -> None:
    root = make_project(lines_config("Hello there.", variants={"pt": {"scenes": lines_config("Um dois.")["scenes"]}}, cold_open=["talk_b1"]))
    base, variant = Project.load(root), Project.load(root, variant="pt")
    assert save_line(variant, "talk_b1", line(), 24000, [("um", 0.2, 0.5), ("dois", 0.6, 1.0)]) == root / "audio" / "pt" / "talk_b1.mp3"
    save_line(base, "talk_b1", line(), 24000, HELLO)
    assert [w.text for w in word_times(variant)] == ["Um", "dois."] and [w.text for w in word_times(base)] == ["Hello", "there."]
    assert word_times(base, "cold_open_talk_b1") == word_times(base) and {s.state for s in audio_status(base)} == {"own"}


def test_the_words_are_those_the_voice_says(make_project: MakeProject) -> None:
    project = project_of(make_project, "Try K-Phi-3 now.", pronunciation={"K-Phi-3": "kay fye three"})
    words = [("Try", 0, 0.3), ("kay", 0.3, 0.6), ("fye", 0.6, 0.9), ("three", 0.9, 1.2), ("now", 1.5, 1.8)]
    assert said(project, words) == [("Try", 0, 0.3), ("K-Phi-3", 0.3, 1.2), ("now.", 1.5, 1.8)]
    with pytest.raises(VidgenError, match=r"beat 'talk_b1': words\[1\] is 'K-Phi-3' where the voice says 'kay'; the voice says: Try kay fye three now\."):
        said(project, [("Try", 0, 0.3), ("K-Phi-3", 0.3, 1.2), ("now", 1.5, 1.8)])


def test_words_may_be_pieces_overlap_and_leave_out_marks(make_project: MakeProject) -> None:
    project = project_of(make_project, '"A well-known café" — really?')
    words = [("a", 0.1, 0.2), ("well", 0.2, 0.5), ("Known", 0.5, 0.9), (",", 0.9, 0.9), ("cafe", 0.9, 1.4), ("REALLY", 1.3, 2.0)]
    assert said(project, words) == [('"A', 0.1, 0.2), ("well-known", 0.2, 0.9), ('café"', 0.9, 1.4), ("—", 1.4, 1.4), ("really?", 1.3, 2.0)]


def test_a_voice_sound_may_be_left_out_or_said(make_project: MakeProject) -> None:
    from vidgen.voicesounds import beat_sound_spans

    project = project_of(make_project, "Well [laugh] no.")
    for extra in ([], [("Ha", 0.5, 0.7), ("ha", 0.7, 0.9), ("ha", 0.9, 1.2)]):
        assert said(project, [("Well", 0.1, 0.5), *extra, ("no", 1.2, 1.5)]) == [("Well", 0.1, 0.5), ("no.", 1.2, 1.5)]
        [span] = beat_sound_spans(project, project.beat("talk_b1"), 3.0)
        assert (span.start, span.end) == pytest.approx((0.5, 1.2), abs=0.01)


@pytest.mark.parametrize(("words", "message"), [
    ([("Hello", 0, 0.5), ("where", 0.5, 1)], r"words\[1\] is 'where' where the voice says 'there\.'"),
    ([("Hello", 0, 0.5)], r"words ends before 'there\.'"),
    ([*HELLO, ("again", 1, 1.1)], r"words\[2\] is 'again' after the end of the line"),
    ([("Hello", 0.5, 0.8), ("there", 0.4, 1)], r"words\[1\] \('there'\) starts at 0\.40 s, before the word before it, which starts at 0\.50 s"),
    ([("Hello", 0.5, 0.4), ("there", 0.6, 1)], r"words\[0\] \('Hello'\) ends at 0\.40 s, before its start at 0\.50 s"),
    ([("Hello", 0, 0.5), ("there", 0.6, 1.3)], r"words\[1\] \('there'\) is said from 0\.60 to 1\.30 s, but the samples last 1\.20 s"),
    ([("Hello", 0, float("nan")), ("there", 0.6, 1)], r"words\[0\] must be \(text, start, end\)"),
    (["Hello", "there"], r"words\[0\] must be \(text, start, end\)"),
])
def test_wrong_words_are_named_and_nothing_is_written(make_project: MakeProject, words: Any, message: str) -> None:
    project = project_of(make_project, "Hello there.")
    with pytest.raises(VidgenError, match=message):
        save_line(project, "talk_b1", line(), 24000, words)
    assert not (project.audio_dir / "talk_b1.mp3").exists()


@pytest.mark.parametrize(("beat_id", "samples", "rate", "message"), [
    ("talk_b2", line(), 24000, r"unknown beat 'talk_b2' \(did you mean talk_b1\?\)"),
    ("talk_b1", np.zeros(0), 24000, "samples is empty"),
    ("talk_b1", np.array([0.0, np.nan]), 24000, "not finite"),
    ("talk_b1", np.zeros((2, 500)), 24000, r"shape \(n,\) or \(n, 2\), not \(2, 500\)"),
    ("talk_b1", np.zeros(500, dtype=np.int16), 24000, "floats with a full scale of 1.0, not int16"),
    ("talk_b1", np.zeros(500), 0, "rate must be"),
    ("talk_b1", np.zeros(500), "24000", "rate must be"),
])
def test_wrong_samples_are_refused(make_project: MakeProject, beat_id: str, samples: np.ndarray, rate: int, message: str) -> None:
    with pytest.raises(VidgenError, match=message):
        save_line(project_of(make_project, "Hello there."), beat_id, samples, rate)


def test_samples_that_clip_are_named(make_project: MakeProject, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        save_line(project_of(make_project, "Hello there."), "talk_b1", 5 * line(), 24000, HELLO)
    assert "peak at 1.50 and are clipped" in caplog.text
