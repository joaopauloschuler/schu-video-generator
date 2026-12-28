"""`vidgen narration import reading.m4a`: one long recording cut into beats. Speech to text is faked."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from test_own_recordings import audio_of, import_from, marker, set_text, states
from test_tts import files_of, lines_config
from vidgen import narration_cut as cut
from vidgen.cli import main
from vidgen.project import Project
from vidgen.pronunciation import Spoken
from vidgen.sfx import write_wav
from vidgen.speech import audio_duration, stored_word_times
from vidgen.stt import Transcript, TranscriptWord

ONE, TWO, THREE = "Small models answer fast.", "They cost less to run.", "And they fit on a phone."
WORD, GAP, PAUSE = 0.2, 0.05, 0.6


def words_of(*said: str) -> list[TranscriptWord]:
    """The phrases ``said`` one after the other, from 0.5 s on, with a pause after each."""
    words, now = [], 0.5
    for phrase in said:
        for word in phrase.split():
            words.append(TranscriptWord(word, now, now + WORD))
            now += WORD + GAP
        now += PAUSE
    return words


def lines_of(*texts: str) -> list[cut.Line]:
    return [cut.Line(f"b{number}", Spoken(text, text)) for number, text in enumerate(texts, 1)]


def heard_at(texts: tuple[str, ...], *said: str) -> dict[str, int]:
    """Beat id -> the number (from 0) of the phrase in ``said`` that its chosen take starts with."""
    firsts = np.cumsum([0, *(len(phrase.split()) for phrase in said)]).tolist()
    chosen = cut.choose_takes(cut.find_takes(lines_of(*texts), words_of(*said), "en"))
    return {beat_id: firsts.index(chosen[beat_id].first) for beat_id in sorted(chosen)}


# ----- finding and choosing takes -----------------------------------------------------------------


@pytest.mark.parametrize("said, expected", [
    ((ONE, TWO, THREE), {"b1": 0, "b2": 1, "b3": 2}),
    ((ONE, "They cost", TWO, TWO, THREE), {"b1": 0, "b2": 3, "b3": 4}),   # a false start, a retake
    ((ONE, TWO, THREE, TWO, THREE), {"b1": 0, "b2": 3, "b3": 4}),   # started again from b2
    ((ONE, TWO, THREE, ONE), {"b1": 0, "b2": 1, "b3": 2}),   # a pickup at the end
    ((THREE, ONE, TWO), {"b1": 1, "b2": 2}),   # b3 was said out of order only
    ((ONE, "Sorry, a truck went by.", THREE), {"b1": 0, "b3": 2}),
    ((ONE, "They cost less to", THREE), {"b1": 0, "b3": 2}),   # never finished
], ids=["plain", "retake", "restart", "pickup", "out of order", "missing", "incomplete"])
def test_the_latest_take_in_order_is_chosen(said: tuple[str, ...], expected: dict[str, int]) -> None:
    assert heard_at((ONE, TWO, THREE), *said) == expected


def test_identical_short_lines_stay_in_order() -> None:
    texts = ("Yes.", ONE, "Yes.", TWO)
    assert heard_at(texts, "Yes.", ONE, "Yes.", TWO) == {"b1": 0, "b2": 1, "b3": 2, "b4": 3}
    chosen = heard_at(texts, "Yes.", ONE, TWO)   # one of them was not read
    assert chosen["b2"] == 1 and chosen["b4"] == 2 and "b3" not in chosen


def test_a_short_beat_is_not_taken_out_of_a_longer_line() -> None:
    texts = ("We tried it and it works.", "It works.")
    assert heard_at(texts, texts[0]) == {"b1": 0} and heard_at(texts, *texts) == {"b1": 0, "b2": 1}
    (_, take) = cut.find_takes(lines_of(*texts), words_of(*texts), "en")["b2"]
    assert take.usable and take.better_fit is None


def test_a_line_that_differs_in_one_word_is_not_taken_for_the_other() -> None:
    first = "The first model has ten million parameters in total and it runs well."
    second = first.replace("first", "second")
    assert heard_at((first, second), first, second, second) == {"b1": 0, "b2": 2}
    assert heard_at((first, second), second) == {"b2": 0} and heard_at((first, second), first) == {"b1": 0}


def test_an_exact_line_is_not_taken_for_a_worse_match_of_a_longer_one() -> None:
    texts = ("Then the first model wins big.", "The first model wins big.")
    assert heard_at(texts, THREE, texts[1]) == {"b2": 1}


def test_a_name_heard_as_a_similar_word_at_an_end_is_still_found() -> None:
    line = "Cortical neurons are far apart in the brain."
    (take,) = cut.find_takes(lines_of(line), words_of(line.replace("Cortical", "Cordial")), "en")["b1"]
    assert take.usable and take.ends_differ
    (take,) = cut.find_takes(lines_of(line), words_of(line.replace("Cortical", "The")), "en")["b1"]
    assert not take.usable


@pytest.mark.parametrize("text, spoken, heard", [
    ("We call it K-Phi-3.", "We call it kay fye three.", "We call it K-Phi-3."),
    ("Most large networks are over-parameterized.", "Most large networks are over-parameterized.", "Most large networks are overparameterized."),
    ("Most large networks are overparameterized.", "Most large networks are overparameterized.", "Most large networks are over parameterized."),
])
def test_a_last_word_written_otherwise_is_heard(text: str, spoken: str, heard: str) -> None:
    takes = cut.find_takes([cut.Line("b1", Spoken(text, spoken))], words_of(ONE, heard, TWO), "en")["b1"]
    assert [(take.first, take.last, take.comparison.errors) for take in takes if take.usable] == [(4, 3 + len(heard.split()), 0)]


# ----- cutting ------------------------------------------------------------------------------------


def one_take(words: list[TranscriptWord], first: int, last: int) -> cut.Take:
    text = " ".join(word.text for word in words[first : last + 1])
    (take,) = [t for t in cut.find_takes(lines_of(text), words, "en")["b1"] if t.first == first]
    return take


def test_the_cut_is_at_the_quietest_place_and_keeps_little_silence() -> None:
    words = [TranscriptWord("one", 0.0, 1.0), TranscriptWord("two", 1.4, 2.0), TranscriptWord("three", 4.0, 5.0)]
    levels = np.full(500, 0.3)
    levels[100:140] = 0.1   # noise between "one" and "two" ...
    levels[115:120] = 0.001   # ... and one quiet place
    levels[200:400] = 0.001
    start, end = cut.cut_span(one_take(words, 1, 1), words, levels)
    assert start == pytest.approx(1.175, abs=0.011) and end == pytest.approx(2.0 + cut.MARGIN, abs=0.011)
    assert not cut.is_cut_in_speech(levels, (start, end)) and cut.is_cut_in_speech(np.full(500, 0.3), (start, end))


def test_a_word_stretched_over_the_pause_does_not_bring_the_false_start_in() -> None:
    words = [TranscriptWord("wrong", 0.0, 0.5), TranscriptWord("small", 0.5, 3.2), TranscriptWord("models", 3.2, 4.0)]
    levels = np.full(400, 0.3)
    levels[60:290] = 0.001   # the wrong word ends at 0.6 s, "small" starts at 2.9 s
    assert cut.cut_span(one_take(words, 1, 2), words, levels)[0] == pytest.approx(2.9 - cut.MARGIN, abs=0.011)


def test_the_next_word_stretched_over_the_pause_does_not_cut_the_last_sound_off() -> None:
    words = [TranscriptWord("small", 0.5, 1.0), TranscriptWord("models", 1.0, 1.5), TranscriptWord("They", 1.5, 3.4)]
    levels = np.full(400, 0.001)
    levels[50:180] = levels[310:340] = 0.3   # "models" sounds until 1.8 s, "They" starts at 3.1 s
    assert cut.cut_span(one_take(words, 0, 1), words, levels)[1] == pytest.approx(1.8 + cut.MARGIN, abs=0.011)


def test_a_long_number_at_an_end_is_kept_whole() -> None:
    words = [TranscriptWord("sold", 0.5, 1.0), TranscriptWord("1,234,567.", 1.0, 4.6)]
    levels = np.full(700, 0.001)
    levels[50:460] = 0.3
    levels[285:291] = 0.0005   # a stop inside the number
    take = one_take(words, 0, 1)
    span = cut.cut_span(take, words, levels, "en")
    assert span[1] == pytest.approx(4.6 + cut.MARGIN, abs=0.011) and cut.unheard_sound(take, words, levels, span, "en") == 0


def test_sound_without_a_heard_word_is_measured() -> None:
    words = [TranscriptWord("small", 0.0, 0.5), TranscriptWord("models", 3.5, 4.0)]
    levels = np.full(400, 0.001)
    levels[:50] = levels[350:] = 0.3
    take = one_take(words, 0, 1)
    assert cut.unheard_sound(take, words, levels, (0.0, 4.0)) == 0
    levels[100:250] = 0.3
    assert cut.unheard_sound(take, words, levels, (0.0, 4.0)) == pytest.approx(1.5)


def test_word_times_come_from_the_heard_words() -> None:
    text = "They really cost less to run."
    words = words_of(ONE, TWO)
    (take,) = [t for t in cut.find_takes(lines_of(text), words, "en")["b1"] if t.usable]
    span = (words[4].start - 0.1, words[8].end + 0.1)
    times = cut.character_times("[warmly] " + text, take, words, span, "en")
    assert "".join(times["characters"]) == "[warmly] " + text
    starts = times["character_start_times_seconds"]
    at = {word: starts[("[warmly] " + text).index(word)] for word in ("They", "really", "cost", "run")}
    assert at["They"] == pytest.approx(0.1) and at["cost"] == pytest.approx(0.35) and at["run"] == pytest.approx(1.1)
    assert at["They"] < at["really"] <= at["cost"] and starts == sorted(starts)


# ----- the command --------------------------------------------------------------------------------


class FakeSTT:
    """Hears ``transcript`` in every file."""

    def __init__(self, transcript: Transcript) -> None:
        self.transcript = transcript
        self.files: list[str] = []

    def check_available(self) -> None:
        pass

    def transcribe(self, path: Path) -> Transcript:
        self.files.append(path.name)
        return self.transcript


@pytest.fixture
def read_aloud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """``read_aloud(*said)``: a recording with a tone per word, and the fake that hears its words."""

    def make(*said: str, name: str = "reading.wav") -> tuple[Path, FakeSTT]:
        words = words_of(*said)
        samples = np.zeros(int(48000 * (words[-1].end + 0.5)), dtype=np.float32)
        for word in words:
            low, high = int(48000 * word.start), int(48000 * word.end)
            samples[low:high] = 0.3 * np.sin(2 * np.pi * 300 * np.arange(high - low) / 48000)
        write_wav(tmp_path / name, np.column_stack([samples, samples]))
        fake = FakeSTT(Transcript(" ".join(said), tuple(words), "en"))
        monkeypatch.setattr("vidgen.stt.get_stt_provider", lambda project: fake)
        return tmp_path / name, fake

    return make


def test_a_reading_becomes_one_recording_per_beat(make_project, read_aloud, capsys) -> None:
    root = make_project(lines_config(ONE, TWO, THREE, cold_open=["talk_b1"]))
    reading, fake = read_aloud(ONE, TWO, TWO, THREE)
    assert import_from(root, reading, "--dry-run") == 0 and not (root / "audio").exists()
    printed = capsys.readouterr().out
    assert "with faster_whisper small.en: on this computer, free" in printed and "would import talk_b2 from reading.wav (1.5 s)" in printed
    assert import_from(root, reading) == 0
    assert fake.files == ["reading.mp3"]   # once for both runs
    project = Project.load(root)
    assert states(root) == ["own"] * 4 and marker(root, "talk_b2")["text"] == TWO
    assert audio_duration(root / "audio" / "talk_b1.mp3") == pytest.approx(4 * WORD + 3 * GAP + 2 * cut.MARGIN, abs=0.03)
    for beat_id, text in (("talk_b1", ONE), ("cold_open_talk_b1", ONE), ("talk_b3", THREE)):
        times = stored_word_times(project.audio_dir, beat_id, text)
        assert times is not None and [t.start for t in times[:3]] == pytest.approx([0.15, 0.4, 0.65], abs=0.011)


def test_a_beat_that_was_not_found_is_named_and_left_as_it_was(make_project, read_aloud, capsys) -> None:
    root = make_project(lines_config(ONE, TWO, THREE))
    (root / "audio").mkdir()
    (root / "audio" / "talk_b2.mp3").write_bytes(b"mine")
    reading, _ = read_aloud(ONE, "They cost less", THREE, "Never mind.", TWO)
    assert import_from(root, reading, "--json") == 1
    document = json.loads(capsys.readouterr().out)
    assert document["ok"] is False and [r["beat"] for r in document["recordings"]] == ["talk_b1", "talk_b3"]
    assert [(found["beat"], found["state"], found["takes"]) for found in document["cuts"]] == [
        ("talk_b1", "ok", 1), ("talk_b2", "not found", 1), ("talk_b3", "ok", 1)]
    (note,) = document["cuts"][1]["notes"]
    assert "after talk_b3" in note and "--beat talk_b2" in note
    assert audio_of(root)["talk_b2"] == b"mine"
    assert import_from(root, reading, "--beat", "talk_b2") == 0 and audio_of(root)["talk_b2"] != b"mine"
    assert [copy.read_bytes() for copy in (root / "audio" / ".replaced").glob("*.mp3")] == [b"mine"]


def test_a_doubtful_beat_is_imported_and_named(make_project, read_aloud, capsys) -> None:
    root = make_project(lines_config(ONE, THREE))
    reading, _ = read_aloud(ONE, THREE.replace("phone", "bone"))
    assert import_from(root, reading) == 0
    printed = capsys.readouterr().out
    assert 'expected "phone", heard "bone"' in printed and "doubtful, listen to them: talk_b2\n" in printed
    assert states(root) == ["own", "own"]


def test_the_same_reading_again_changes_only_the_marks(make_project, read_aloud, capsys) -> None:
    root = make_project(lines_config(ONE, TWO))
    reading, _ = read_aloud(ONE, TWO)
    assert import_from(root, reading) == 0
    before = audio_of(root)
    set_text(root, "Small models answer fast!")
    assert import_from(root, reading) == 0 and marker(root)["text"] == "Small models answer fast!"
    assert audio_of(root) == before and not (root / "audio" / ".replaced").exists()


def test_a_paid_transcription_is_announced(make_project, read_aloud, capsys) -> None:
    root = make_project(lines_config(ONE, stt={"provider": "elevenlabs"}))
    reading, fake = read_aloud(ONE)
    assert import_from(root, reading, "--dry-run") == 0 and import_from(root, reading) == 0
    assert capsys.readouterr().out.count("with elevenlabs scribe_v1: a paid request") == 1 and len(fake.files) == 1


def test_a_reading_that_cannot_be_cut_is_refused(make_project, read_aloud, capsys) -> None:
    root = make_project(lines_config(ONE))
    reading, fake = read_aloud(ONE)
    assert main(["narration", "import", str(reading), str(root), "--beat", "nobody"]) == 1 and fake.files == []
    assert "--beat nobody: no such beat" in capsys.readouterr().err
    before = files_of(root)
    fake.transcript = Transcript(ONE)
    assert import_from(root, reading) == 1 and "gave no word times" in capsys.readouterr().err
    assert set(files_of(root)) - set(before) and not (root / "audio").exists()   # only the transcript was kept
