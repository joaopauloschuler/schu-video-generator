"""Timing and cutting narration by its units: words, and Chinese or Japanese characters; a text
without such characters keeps the times, cues and durations of its words, but for its dashes."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from manim import VGroup, VMobject

from test_captions import alignment_of, built, load, narrated
from vidgen.config import BeatConfig, PronunciationEntry
from vidgen.cues import caption_cues, segment_cues, split_cues
from vidgen.plan import WORDS_PER_SECOND, PlannedScene
from vidgen.pronunciation import Pronunciation, compile_rule
from vidgen.scenes.captions import Captions, _Cue, _glyph_map
from vidgen.speech import WordTime, beat_word_times, map_word_times, pause_after, syllables, write_alignment
from vidgen.subtitles import beat_cues, cues_from_timings, format_srt
from vidgen.text_units import estimated_words, has_rtl, reading_words, reads_right_to_left, timing_units, word_spans

CHINESE = "心脏每天跳动大约十万次，把血液送到全身。你跑步时，它会加快节奏，给肌肉带去更多氧气！为什么它从不疲倦？答案在于心肌细胞里的线粒体。"
CLOSING = "，。！？、」』）"

#: Language, text, estimated duration, word starts from 1 s, SRT cues, cuts of 22 characters / 3 words.
SPACED = [
    ('en', "First, you train Dr. Smith's model on 3.5 million images. Then the GPU, which costs $20, runs all night — and it works!",
     8.846153846153847,
     [1.0, 1.4165026375875915, 1.6247539563813873, 1.8511140855050783, 2.059365404298874, 2.3038343437524604,
      2.7112825761751043, 2.9104794898039525, 4.024171325092513, 4.449728367845052, 5.4185497204944495,
      5.635855444453193, 5.844106763246988, 6.604676797102591, 6.831036926226282, 7.0573970553499725,
      8.361231399102433, 8.578537123061176, 8.786788441854972, 9.013148570978663, 9.203291079442563,
      9.411542398236358, 9.610739311865206],
     ('1\n'
      '00:00:01,000 --> 00:00:05,419\n'
      "Ana: First, you train Dr. Smith's model\n"
      'on 3.5 million images.\n'
      '\n'
      '2\n'
      '00:00:05,419 --> 00:00:09,846\n'
      'Then the GPU, which costs $20,\n'
      'runs all night — and it works!\n'),
     [['First, you train'], ["Dr. Smith's model"], ['on 3.5'], ['million images.'], ['Then the GPU,'],
      ['which costs $20,'], ['runs all night —'], ['and it works!']]),
    ('pt-BR', 'O coração bate cem mil vezes por dia, mas ninguém percebe. Quando você corre, ele acelera e leva mais oxigênio aos músculos.',
     8.461538461538462,
     [1.0, 1.173697270471464, 1.7278742762613732, 2.0918114143920596, 2.282051282051282, 2.4722911497105042,
      2.84449958643507, 3.0347394540942925, 3.398676592224979, 3.588916459884201, 3.9776674937965253,
      4.870967741935483, 5.251447477253928, 5.615384615384614, 6.161290322580644, 6.516956162117451,
      7.236559139784945, 7.410256410256409, 7.774193548387095, 7.972704714640197, 8.70057899090157,
      8.890818858560793],
     ('1\n'
      '00:00:01,000 --> 00:00:04,871\n'
      'Ana: O coração bate cem mil vezes por dia,\n'
      'mas ninguém percebe.\n'
      '\n'
      '2\n'
      '00:00:04,871 --> 00:00:09,462\n'
      'Quando você corre, ele acelera\n'
      'e leva mais oxigênio aos músculos.\n'),
     [['O coração bate'], ['cem mil vezes'], ['por dia,'], ['mas ninguém percebe.'], ['Quando você corre,'],
      ['ele acelera e'], ['leva mais oxigênio'], ['aos músculos.']]),
    ('ko', '심장은 하루에 십만 번 뜁니다. 하지만 우리는 그 사실을 거의 느끼지 못합니다, 달릴 때는 GPU처럼 더 빨라집니다.',
     6.538461538461538,
     [1.0, 1.400313971742543, 1.800627943485086, 2.0675039246467817, 2.2009419152276295, 2.861777678104209,
      3.262091649846752, 3.662405621589295, 3.7958436121701427, 4.196157583912686, 4.463033565074381,
      4.863347536816924, 5.530537489721163, 5.797413470882859, 6.064289452044554, 6.731479404948793,
      6.86491739552964],
     ('1\n'
      '00:00:01,000 --> 00:00:05,531\n'
      'Ana: 심장은 하루에 십만 번 뜁니다.\n'
      '하지만 우리는 그 사실을 거의 느끼지 못합니다,\n'
      '\n'
      '2\n'
      '00:00:05,531 --> 00:00:07,538\n'
      '달릴 때는 GPU처럼 더 빨라집니다.\n'),
     [['심장은 하루에 십만'], ['번 뜁니다.'], ['하지만 우리는 그'], ['사실을 거의 느끼지'], ['못합니다, 달릴 때는'], ['GPU처럼 더 빨라집니다.']]),
]


@pytest.mark.parametrize(("language", "text", "seconds", "starts", "srt", "cuts"), SPACED, ids=[row[0] for row in SPACED])
def test_text_with_spaces_keeps_its_times_and_cues(
    language: str, text: str, seconds: float, starts: list[float], srt: str, cuts: list[list[str]]
) -> None:
    assert timing_units(text) == text.split()
    assert BeatConfig(id="b", text=text).estimated_duration(2.6) == seconds
    for units in (False, True):
        assert [w.start for w in beat_word_times(None, "b", text, 1.0, 1.0 + seconds, language=language, units=units)] == starts
    assert format_srt(beat_cues(1.0, 1.0 + seconds, text, speaker="Ana", language=language)) == srt
    assert split_cues(text, 22, 3, 3, language) == cuts


def test_units_and_spoken_length() -> None:
    assert timing_units("GPU很快。 K-Phi-3 「走る」") == ["GPU", "很", "快。", "K-Phi-3", "「走", "る」"]
    assert timing_units("「한국어」를 大韓民國은") == ["「한국어」를", "大韓民國은"]   # Korean words stay whole
    assert estimated_words("「한국어」를 大韓民國은") == 2
    assert estimated_words("GPU很快") == pytest.approx(1 + 2 * 0.55)
    assert estimated_words("データ、GPU，CPU") == pytest.approx(3 * 0.35 + 2)
    assert estimated_words("！") == 1 and estimated_words(" ") == 0
    assert syllables("线粒体。") == 3 and syllables("GPU很快") == 5
    assert pause_after("a―") == pause_after("a—") == pause_after("a,")
    assert pause_after("快。」") == pause_after("fast.") > pause_after("快，") == pause_after("fast,") > 0


@pytest.mark.parametrize(("text", "units"), [
    ("falls—gradient falls — gradient", ["falls—", "gradient", "falls", "—", "gradient"]),
    ("a--b a―b (ok)—“yes”", ["a--", "b", "a―", "b", "(ok)—", "“yes”"]),
    ("10–20 Paris–Dakar one-by-one", ["10–20", "Paris–Dakar", "one-by-one"]),
    ("—Hola—dijo él—. a—...—b", ["—Hola—", "dijo", "él—.", "a—", "...—b"]),
    ("한국—미국 是—对", ["한국—", "미국", "是", "—", "对"]),
])
def test_words_joined_by_an_em_dash_are_two_units(text: str, units: list[str]) -> None:
    assert timing_units(text) == units
    assert [text[a:b] for a, b in word_spans(text)] == text.split()


DASHED = "Stay hungry. The loss falls—gradient by gradient — and -- slowly — it settles. “Stay foolish.” — Steve Jobs"


@pytest.mark.parametrize("max_words", [1, 2, 3, None])
@pytest.mark.parametrize("width", [12, 22, 42])
def test_a_lone_dash_stays_beside_its_word(max_words: int | None, width: int) -> None:
    cues = split_cues(DASHED, width, 2, max_words)
    lines = [line for cue in cues for line in cue]
    assert not any(set(line) <= set("—- ") for line in lines)
    assert all(line.startswith("— Steve") for line in lines if line.startswith(("—", "--")))
    assert any("— Steve" in line for line in lines)
    joined = lines[0]
    for line in lines[1:]:
        joined += ("" if joined.endswith("falls—") else " ") + line
    assert joined == DASHED


def test_dashes_at_the_edges_of_a_text() -> None:
    assert split_cues("— Olá — disse ele. — Vamos", 42, 1, 1) == [["— Olá —"], ["disse"], ["ele."], ["— Vamos"]]
    assert split_cues("Done. —", 42, 1, 1) == [["Done. —"]]
    assert split_cues("one — — two", 42, 1, 1) == [["one — —"], ["two"]]
    assert split_cues("—", 42) == [["—"]]
    assert split_cues("supercalifragilistic — x", 20, 1) == [["supercalifragilistic"], ["— x"]]   # no room beside its word


def test_karaoke_never_highlights_a_lone_dash() -> None:
    text = "— the loss falls — and stops"
    words = [WordTime(w, float(k), k + 1.0) for k, w in enumerate(text.split())]
    (cue,) = caption_cues(text, 0.0, 7.0, words=words, prefix="Ana:")
    glyphs = "Ana: " + text
    line = VGroup(*(VMobject() for _ in glyphs))
    part = Captions._part(cue, [line], 0, "#ffffff")
    assert ["".join(glyphs[i] for i in found[1]) for found in part.glyphs if found] == ["the", "loss", "falls", "and", "stops"]
    caption = SimpleNamespace(context=SimpleNamespace(scene=SimpleNamespace(start=0.0)), _starts=[0.0], _cues=[_Cue(0.0, 7.0, [part])], karaoke=True)
    assert [Captions.state(caption, k + 0.5) for k in range(7)] == [(0, (w,)) for w in (-1, 0, 1, 2, 2, 3, 4)]  # type: ignore[arg-type]


def test_chinese_narration_lasts_and_is_cut_like_speech() -> None:
    assert len(CHINESE) == 65
    seconds = BeatConfig(id="b", text=CHINESE).estimated_duration(2.6)
    assert 12 <= seconds <= 16
    planned = PlannedScene("a", "title", {}, beats=[CHINESE]).estimated_duration
    assert planned > BeatConfig(id="b", text=CHINESE).estimated_duration(WORDS_PER_SECOND)   # the same, and its pause
    cues = beat_cues(0.0, seconds, CHINESE)
    lines = [line for cue in cues for line in cue.text.split("\n")]
    assert len(cues) >= 3 and "".join(lines) == CHINESE
    assert all(len(line) <= 21 and line[0] not in CLOSING for line in lines)
    assert all(b.start - a.start > 1 for a, b in zip(cues, cues[1:]))
    short = split_cues(CHINESE, 42, 1, max_words=3)   # two characters count as a word
    assert max(len(timing_units(line)) for cue in short for line in cue) == 6


def test_lines_keep_the_spaces_of_mixed_text() -> None:
    text = "我们用 GPU  训练K-Phi-3模型。"
    assert split_cues(text, 42) == [["我们用 GPU 训练K-Phi-3模型。"]]
    units = timing_units(text)
    assert segment_cues(["a", "b"], [5, 5], 1, 10, spaced=[True, False]) == [[(0, 2)]]   # no space to fit
    assert segment_cues(["a", "b"], [5, 5], 1, 10, max_lines=1) == [[(0, 1)], [(1, 2)]]
    assert caption_cues(text, 0, 2, widths=[1.0] * len(units))[0].words[3].text == "GPU"
    with pytest.raises(ValueError, match="timing_units"):
        caption_cues(text, 0, 2, widths=[1.0] * len(text.split()))


def test_words_a_viewer_reads() -> None:
    for text in (SPACED[0][1], "심장은 매일 약 10만 번 뛴다"):
        assert reading_words(text) == len(text.split())
    assert reading_words("使用GPU很快") == 3.0 and reading_words("ひらがな、と。") == 2.5
    assert reading_words("很快 。") == 2.0   # punctuation alone: a word
    assert reading_words("1.5 2.5", letters_only=True) == 0
    assert reading_words("共10个 – 。", letters_only=True) == 1.0 and reading_words("共10个") == 2.0


def test_an_alignment_times_each_character(tmp_path: Path) -> None:
    (tmp_path / "b1.mp3").write_bytes(b"sound")
    write_alignment(tmp_path, "b1", CHINESE, b"sound", alignment_of(CHINESE, step=0.2))
    words = beat_word_times(tmp_path, "b1", CHINESE, 10.0, 23.0, units=True)
    assert [w.text for w in words] == timing_units(CHINESE)
    assert words[1].start == pytest.approx(10.2) and words[11].text == "把" and words[11].start == pytest.approx(12.4)
    assert len(beat_word_times(tmp_path, "b1", CHINESE, 10.0, 23.0)) == 1   # anchors and mouths count words by spaces
    timings = {"scenes": [{"beats": [{"id": "b1", "text": CHINESE, "start": 10.0, "end": 23.0}]}]}
    second = cues_from_timings(timings, tmp_path)[1]
    assert second.start == pytest.approx(10.0 + 0.2 * CHINESE.index(second.text[0]))


def test_a_pronunciation_entry_inside_a_clause() -> None:
    spoken = Pronunciation([compile_rule("GPU", PronunciationEntry(say="G P U", whole_word=False))]).apply("用GPU训练，很快")
    assert spoken.spoken == "用G P U训练，很快"
    assert spoken.word_groups(units=True) == [[0], [1, 2, 3], [4], [5], [6], [7]]
    times = [WordTime(str(k), float(k), k + 1.0) for k in range(8)]
    assert map_word_times(spoken, times, units=True)[1:3] == [("GPU", 1.0, 4.0), ("训", 4.0, 5.0)]
    words = beat_word_times(None, "b", spoken.text, 0.0, 4.0, spoken, units=True)
    assert [w.text for w in words] == timing_units(spoken.text)
    assert words[1].end - words[1].start > 2 * (words[2].end - words[2].start)


def test_characters_replaced_together_share_out_their_time() -> None:
    text = "我爱重庆，很好"
    spoken = Pronunciation([compile_rule("重庆", PronunciationEntry(say="崇庆", whole_word=False))]).apply(text)
    said, plain = (beat_word_times(None, "b", text, 0.0, 4.0, s, units=True) for s in (spoken, None))
    assert [w.start for w in said] == pytest.approx([w.start for w in plain])
    joined = Pronunciation([compile_rule("New York", PronunciationEntry(say="NYC"))]).apply("In New York now")
    words = beat_word_times(None, "b", joined.text, 0.0, 4.0, joined, units=True)
    assert words == beat_word_times(None, "b", joined.text, 0.0, 4.0, joined)   # words between spaces: as before
    assert words[1].start == words[2].start


def test_glyphs_of_the_pieces_of_a_line() -> None:
    def drawn(count: int) -> Any:
        return SimpleNamespace(submobjects=[None] * count)

    line, pieces = "Ana: 用 GPU很快。", ["Ana:", "用", "GPU", "很", "快。"]
    assert _glyph_map(drawn(13), line, pieces) == [[0, 1, 2, 3], [5], [7, 8, 9], [10], [11, 12]]
    assert _glyph_map(drawn(11), line, pieces) == [[0, 1, 2, 3], [4], [5, 6, 7], [8], [9, 10]]   # spaces not drawn
    assert _glyph_map(drawn(12), line, pieces) is None


@pytest.mark.parametrize(
    ("text", "rtl", "from_the_right"),
    [
        ("GPT-4 הוא מודל גדול", True, True),
        ("العربية", True, True),
        ("The word שלום means peace", True, False),
        ("Hello, 25%", False, False),
        ("我们训练模型。", False, False),
        ("", False, False),
    ],
)
def test_direction_of_a_text(text: str, rtl: bool, from_the_right: bool) -> None:
    assert (has_rtl(text), reads_right_to_left(text)) == (rtl, from_the_right)


def test_long_chinese_text_is_cut_quickly() -> None:
    lines = [line for cue in split_cues((CHINESE * 4)[:210], 42, 3) for line in cue]
    assert "".join(lines) == (CHINESE * 4)[:210]


@pytest.mark.slow
def test_karaoke_highlights_chinese_characters(make_project) -> None:
    project = load(make_project, [narrated("a", CHINESE)], [{"type": "captions", "style": "karaoke"}], language="zh")
    (cap,) = built(project, "a")
    assert len(cap._cues) > 5  # type: ignore[attr-defined]
    glyphs = [g for cue in cap._cues for part in cue.parts for g in part.glyphs]  # type: ignore[attr-defined]
    assert len(glyphs) == len(timing_units(CHINESE))
    spoken = {cap.state(t) for t in np.arange(0, 12, 0.05)}
    assert len(spoken) > 40   # the highlight moves with the characters
