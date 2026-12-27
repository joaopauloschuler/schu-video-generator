"""Actions timed to a spoken word: ``at: "@gradient"`` on beat actions (scene,
callout, stage and sound actions), ``lower_third``'s ``at``, the estimate before any audio, the
beat's audio once it exists, errors naming the beat, translations, and one tiny render."""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from conftest import minimal_config
from vidgen.audio_only import _sting_time
from vidgen.cli import main, project_problems, validate_warnings
from vidgen.config import BeatConfig, parse_config
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.fingerprint import _overlay_inputs, fingerprint_inputs, input_digests
from vidgen.render.reasons import input_changes
from vidgen.sound_design import word_offset
from vidgen.speech import beat_word_times, estimate_word_times, write_alignment
from vidgen.text_units import timing_units
from vidgen.videoplan import VideoPlan
from vidgen.word_anchors import (
    MAX_FRACTION,
    WordAnchor,
    beat_words,
    find_words,
    locate_word_anchor,
    parse_word_anchor,
    pin_translated_anchors,
    word_anchor_warnings,
)

TEXT = "Follow the gradient down; the Gradient knows the way."
BULLETS = {"heading": "Steps", "items": ["Loss", "Gradient", "Step"]}


def beat(actions: list[dict[str, Any]], text: str = TEXT, **extra: Any) -> BeatConfig:
    return BeatConfig.model_validate({"id": "b1", "text": text, "actions": actions, **extra})


def bullets_scene(actions: list[dict[str, Any]], text: str = TEXT) -> dict[str, Any]:
    return {"id": "s", "type": "bullets", "params": BULLETS, "beats": [{"text": text, "actions": actions}]}


def tone(path: Path, seconds: float, rate: int = 16000) -> Path:
    """A WAV tone (PyAV reads it whatever the file is called)."""
    t = np.arange(int(seconds * rate)) / rate
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((0.5 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16).tobytes())
    return path


def align(audio: Path, beat_id: str, text: str, seconds: float, step: float) -> None:
    """An MP3 of ``seconds`` with a stored alignment: one character every ``step`` seconds."""
    mp3 = tone(audio / f"{beat_id}.mp3", seconds)
    chars = list(text)
    alignment = {
        "characters": chars,
        "character_start_times_seconds": [k * step for k in range(len(chars))],
        "character_end_times_seconds": [(k + 1) * step for k in range(len(chars))],
    }
    write_alignment(audio, beat_id, text, mp3.read_bytes(), alignment)


# ----- syntax -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "anchor"),
    [
        ("@gradient", WordAnchor(("gradient",))),
        ("  @Gradient#2 ", WordAnchor(("Gradient",), 2)),
        ("@gradient+0.3s", WordAnchor(("gradient",), 1, 0.3)),
        ("@gradient#2 - .25 s", WordAnchor(("gradient",), 2, -0.25)),
        ("@learning rate", WordAnchor(("learning", "rate"))),
        ("@K-Phi-3", WordAnchor(("K-Phi-3",))),          # a hyphen without "s" is part of the word
        ('@"loss,"', WordAnchor(("loss",))),             # punctuation around the word is dropped
    ],
)
def test_word_anchor_syntax(text: str, anchor: WordAnchor) -> None:
    assert parse_word_anchor(text) == anchor


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("@", "which word?"),
        ("@ ,", "which word?"),
        ("@—", "which word?"),
        ("@loss#0", "#N counts from 1"),
        ("b2@loss", "an action's word is in its own beat; write '@loss'"),
        ("@loss@grad", "a word anchor is @WORD"),
    ],
)
def test_word_anchor_syntax_errors(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_word_anchor(text)


def test_an_overlay_may_name_the_beat() -> None:
    assert parse_word_anchor("intro_b2@Ada#2-0.2s", beat_allowed=True) == WordAnchor(("Ada",), 2, -0.2, "intro_b2")


def test_find_words_ignores_case_accents_and_punctuation() -> None:
    words = "Você sees the gradient, then the GRADIENT; learning rate: done".split()
    assert find_words(parse_word_anchor("@gradient"), words, "b") == 3
    assert find_words(parse_word_anchor("@gradient#2"), words, "b") == 6
    assert find_words(parse_word_anchor("@voce"), words, "b") == 0
    assert find_words(parse_word_anchor("@learning rate"), words, "b") == 7
    with pytest.raises(ValueError, match=r"""beat 'b' does not say "gradiant" \(words like it: gradient\)"""):
        find_words(parse_word_anchor("@gradiant"), words, "b")
    with pytest.raises(ValueError, match=r"""beat 'b' says "gradient" 2 times, so there is no #3"""):
        find_words(parse_word_anchor("@gradient#3"), words, "b")
    with pytest.raises(ValueError, match=r"does not say \"zebra\" \(its words: Você, sees, the, gradient"):
        find_words(parse_word_anchor("@zebra"), words, "b")


@pytest.mark.parametrize(("anchor", "text", "index"), [
    ("@gradient", "It falls—gradient by gradient", 2),
    ("@gradient#2", "It falls—gradient by gradient", 4),
    ("@falls gradient", "It falls—gradient", 1),
    ("@falls gradient", "It falls — gradient", 1),
    ("@falls—gradient", "It falls — gradient", 1),
    ("@falls — gradient", "It falls—gradient", 1),
    ("@can't", "We can’t stop", 1),
    ("@can’t", "We can't stop", 1),
    ("@'tis", "Now ʼtis done", 1),
    ("@Hola", "—Hola—dijo", 0),
    ("@-5", "From 5 to (-5)", 3),
    ("@5", "From -5 to --5", 3),
])
def test_find_words_beside_dashes_and_apostrophes(anchor: str, text: str, index: int) -> None:
    assert find_words(parse_word_anchor(anchor), timing_units(text), "b") == index


def test_a_word_after_a_dash_is_timed_by_its_own_characters(tmp_path: Path) -> None:
    text = "It falls—gradient"
    align(tmp_path, "b1", text, 4.0, 0.2)
    times = beat_word_times(tmp_path, "b1", text, 0.0, 4.0, units=True)
    assert times[2].text == "gradient" and times[2].start == pytest.approx(0.2 * text.index("gradient"))


# ----- Chinese, Japanese, Korean, Hindi -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("anchor", "text", "starts_at"),
    [
        ("@模型", "我们训练模型。", "模"),
        ("@GPU", "使用GPU很快", "GPU"),
        ("@GPT-4模型", "这是GPT-4模型。", "GPT"),
        ("@“模型”", "使用“模型”很快", "“模"),
        ("@模型", "使用「模型」很快", "「模"),
        ("@很快", '用"模型"很快', '型"很'),       # one unit around a straight quote
        ("@模型", '用"模型"很快', '用"模'),
        ("@模型#2-0.1s", "模型，大模型", "模型"),
        ("@か", "がか", "か"),
        ("@データ", "テータとデータ", "デー"),
        ("@が", "それか\u3099", "か\u3099"),      # the mark as its own character
        ("@मॉडल", "यह मॉडल। है॥", "मॉडल"),
        ("@है", "यह मॉडल। है॥", "है"),
        ("@GPU는", "이 GPU는 빠르다", "GPU는"),
    ],
)
def test_find_words_in_unspaced_text(anchor: str, text: str, starts_at: str) -> None:
    units = timing_units(text)
    index = find_words(parse_word_anchor(anchor), units, "b")
    assert "".join(units[index:]).startswith(starts_at)


@pytest.mark.parametrize(
    ("anchor", "text", "message"),
    [
        ("@摸型", "我们先准备数据，然后训练模型。最后，我们测试，部署，再观察，再改进。",
         'does not say "摸型" (its text: 然后训练模型, 我们先准备数据, 最后, 我们测试, 部署, ...)'),
        ("@zebra", "使用learning rate很快", "(its text: 使用learning, rate很快)"),
        ("@GUPU", "使用GPU很快", "(words like it: GPU)"),
        ("@キ", "キャベツ", 'does not say "キ"'),
        ("@か", "それが", 'does not say "か"'),
        ("@GPU", "이 GPU는 빠르다", "(words like it: GPU는)"),
        ("@模型#3", "模型和模型", 'says "模型" 2 times, so there is no #3'),
    ],
)
def test_unspaced_text_errors(anchor: str, text: str, message: str) -> None:
    with pytest.raises(ValueError) as info:
        find_words(parse_word_anchor(anchor), timing_units(text), "b")
    assert message in str(info.value)


def test_unspaced_text_is_timed_by_character(make_project) -> None:
    """A stored alignment gives each character's time, also after a respelled word; without
    audio the estimates still follow the text."""
    text = "使用GPU训练模型，速度更快。"
    actions = [{"reveal": "item1", "at": "@GPU"}, {"reveal": "item2", "at": "@模型"}, {"reveal": "item3", "at": "@速度更快"}]
    scene = bullets_scene(actions, text=text)
    scene["beats"].append({"text": "模型很好。"})
    root = make_project(minimal_config(language="zh-CN", scenes=[scene], pronunciation={"GPU": "G P U"}))
    estimated = [a.at for a in Project.load(root).config.scenes[0].beats[0].actions]
    assert 0 < estimated[0] < estimated[1] < estimated[2] < 1

    spoken = text.replace("GPU", "G P U")
    align(root / "audio", "s_b1", spoken, 4.0, 0.1)
    align(root / "audio", "s_b2", "模型很好。", 1.0, 0.1)
    project = Project.load(root)
    beat_1 = project.config.scenes[0].beats[0]
    starts = [spoken.index(word) * 0.1 for word in ("G P U", "模型", "速度")]
    assert [a.at * 4.0 for a in beat_1.actions] == pytest.approx(starts)
    assert word_offset(project, beat_1, "@模型+0.2s") == pytest.approx(starts[1] + 0.2)
    beats: list[tuple[str, float | None]] = [("s_b1", None), ("s_b2", None)]
    assert locate_word_anchor(project, "s", parse_word_anchor("@模型"), beats) == ("s_b1", pytest.approx(starts[1]))
    assert locate_word_anchor(project, "s", parse_word_anchor("@模型#2"), beats) == ("s_b2", 0.0)
    assert locate_word_anchor(project, "s", parse_word_anchor("@很好"), beats) == ("s_b2", pytest.approx(0.2))


def test_ambience_and_sting_in_unspaced_text() -> None:
    timed = {"ambience": {"start": "rain", "at": "@下雨"}, "sting": {"kind": "reveal", "at": "@下雨"}}
    beat([], text="外面下雨了。", **timed)
    with pytest.raises(ValueError, match=r'ambience at .*does not say "下雪" \(its text: 外面下雨了\)'):
        beat([], text="外面下雨了。", ambience={"start": "rain", "at": "@下雪"})


# ----- the config: the estimate ------------------------------------------------------------------


def test_beat_resolves_anchors_with_the_estimate() -> None:
    b = beat([{"reveal": "item2", "at": "@gradient"}, {"dim": "item1", "at": "@gradient#2+0.5s"}, {"highlight": "item3", "at": 0.25}])
    seconds = b.estimated_duration(2.6)
    times = estimate_word_times(TEXT.split(), 0.0, seconds)
    first, second, plain = b.actions
    assert first.at == pytest.approx(times[2].start / seconds) and first.anchor == "@gradient"
    assert second.at == pytest.approx((times[5].start + 0.5) / seconds) and second.anchor == "@gradient#2+0.5s"
    assert plain.at == 0.25 and plain.anchor is None
    assert 0 < first.at < second.at < 1


def test_anchor_is_written_back_as_written() -> None:
    b = beat([{"callout": "item2", "label": "slope", "at": "@gradient#2"}])
    act = b.actions[0]
    assert act.shorthand() == {"callout": "item2", "label": "slope", "at": "@gradient#2"}
    assert act.model_dump()["at"] == "@gradient#2"
    again = beat([act.model_dump(exclude_none=True)])
    assert again.actions[0].at == act.at and again.actions[0].anchor == "@gradient#2"
    copied = act.model_copy()
    assert copied.anchor == "@gradient#2" and copied.at == act.at


def test_resolved_shorthand_keeps_the_fraction() -> None:
    b = beat([{"label": "slope", "callout": "item2", "at": "@knows"}])   # keys sorted by a tool
    act = b.actions[0]
    fixed = act.resolved({"callout"})
    assert fixed.action == "callout" and fixed.at == act.at > 0.5 and fixed.anchor == "@knows"


def test_offset_past_the_ends_is_clamped() -> None:
    b = beat([{"reveal": "item1", "at": "@Follow-3s"}, {"reveal": "item2", "at": "@way+9s"}])
    assert [a.at for a in b.actions] == [0.0, MAX_FRACTION]


@pytest.mark.parametrize(
    ("at", "message"),
    [
        ("@gradiant", "beat 's_b1' does not say \"gradiant\" (words like it: gradient)"),
        ("@gradient#3", "beat 's_b1' says \"gradient\" 2 times, so there is no #3"),
        (1.0, "at 1: a fraction of the beat's narration, 0 <= at < 1"),
        ("half", "Input should be a valid number"),
    ],
)
def test_config_errors_name_the_beat(at: Any, message: str) -> None:
    with pytest.raises(VidgenError) as info:
        parse_config(minimal_config(scenes=[bullets_scene([{"reveal": "item2", "at": at}])]))
    assert message in str(info.value)
    assert "scenes[0].beats[0]" in str(info.value.problems[0].location)


def test_video_language_and_speech_rate_refine_the_estimate() -> None:
    scenes = [bullets_scene([{"reveal": "item2", "at": "@gradient+1s"}])]
    slow = parse_config(minimal_config(scenes=scenes, narration={"words_per_second": 1.0}))
    fast = parse_config(minimal_config(scenes=scenes, narration={"words_per_second": 4.0}))
    words = len(TEXT.split())
    times = estimate_word_times(TEXT.split(), 0.0, 1.0)
    # the word's own share is the same; the second's offset is a smaller share of a longer beat
    assert slow.scenes[0].beats[0].actions[0].at == pytest.approx(times[2].start + 1.0 / words)
    assert fast.scenes[0].beats[0].actions[0].at == pytest.approx(times[2].start + 4.0 / words)


def test_scene_sfx_list_points_to_the_sfx_action() -> None:
    scene = {**bullets_scene([]), "sfx": [{"sound": "pop", "at": "@gradient"}]}
    with pytest.raises(VidgenError, match=r"a scene's sfx list is timed in seconds; for a sound on a spoken word use the beat's sfx action"):
        parse_config(minimal_config(scenes=[scene]))


@pytest.mark.slow
def test_every_kind_of_action_validates_with_a_word(make_project) -> None:
    """Scene actions, a callout, a sound, and stage actions (moves, acting) all take a word."""
    stage = {
        "id": "st", "type": "stage", "params": {"characters": [{"name": "kit", "at": "left"}]},
        "beats": [{"text": "Kit walks over, waves and smiles at the end.", "voice": None, "actions": [
            {"walk_to": "kit", "to": "right", "at": "@walks"},
            {"gesture": "kit", "to": "wave", "at": "@waves"},
            {"emote": "kit", "to": "happy", "at": "@smiles"},
            {"sfx": "pop", "at": "@end-0.1s"},
        ]}],
    }
    data = minimal_config(
        scenes=[bullets_scene([{"reveal": "item2", "at": "@gradient"}, {"callout": "item2", "label": "slope", "at": "@knows"}]), stage],
        characters=[{"name": "kit", "look": {"species": "cat"}}],
    )
    project = Project.load(make_project(data))
    assert project_problems(project) == []
    acts = project.config.scenes[1].beats[0].actions
    assert [a.anchor for a in acts] == ["@walks", "@waves", "@smiles", "@end-0.1s"]
    assert all(isinstance(a.at, float) for a in acts) and [a.at for a in acts] == sorted(a.at for a in acts)


# ----- the project: the beat's audio ------------------------------------------------------------------


def test_audio_alignment_times_the_word(make_project) -> None:
    root = make_project(minimal_config(scenes=[bullets_scene([{"reveal": "item2", "at": "@gradient"}, {"dim": "item1", "at": "@way-0.1s"}])]))
    align(root / "audio", "s_b1", TEXT, 6.0, 0.1)
    project = Project.load(root)
    first, second = project.config.scenes[0].beats[0].actions
    assert first.at == pytest.approx(TEXT.index("gradient") * 0.1 / 6.0)
    assert second.at == pytest.approx((TEXT.index("way") * 0.1 - 0.1) / 6.0)
    # without the audio the estimate is used
    (root / "audio" / "s_b1.mp3").unlink()
    estimate = Project.load(root).config.scenes[0].beats[0].actions[0].at
    assert estimate != pytest.approx(first.at, abs=1e-3)


def test_word_said_differently_is_still_found(make_project) -> None:
    """Pronunciation changes what the TTS says; the anchor names the written word."""
    text = "Train the KPhi model now."
    data = minimal_config(scenes=[bullets_scene([{"reveal": "item2", "at": "@model"}], text=text)], pronunciation={"KPhi": "kay fye"})
    root = make_project(data)
    spoken = "Train the kay fye model now."
    align(root / "audio", "s_b1", spoken, 4.0, 0.1)
    project = Project.load(root)
    assert project.config.scenes[0].beats[0].actions[0].at == pytest.approx(spoken.index("model") * 0.1 / 4.0)


def test_translated_beat_keeps_the_source_moment(make_project) -> None:
    data = minimal_config(scenes=[bullets_scene([{"reveal": "item2", "at": "@gradient"}])])
    data["variants"] = {"pt": {"language": "pt-BR", "translations": "pt.yaml"}}
    root = make_project(data)
    assert main(["translate-template", str(root), "--variant", "pt", "--output", str(root / "pt.yaml")]) == 0
    doc = yaml.safe_load((root / "pt.yaml").read_text(encoding="utf-8"))
    (key,) = [k for k in doc["entries"] if k.endswith("s_b1.text")]
    doc["entries"][key]["text"] = "Siga o gradiente para baixo; ele conhece o caminho."
    (root / "pt.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    source = Project.load(root).config.scenes[0].beats[0].actions[0].at
    translated = Project.load(root, variant="pt").config.scenes[0].beats[0]
    assert translated.text.startswith("Siga") and translated.actions[0].at == pytest.approx(source, abs=1e-4)


def test_pin_translated_anchors_only_where_the_text_changed() -> None:
    first = bullets_scene([{"reveal": "item2", "at": "@gradient"}])
    second = {**bullets_scene([{"reveal": "item1", "at": "@way"}]), "id": "t"}
    cues = {"sting": {"kind": "reveal", "at": "@gradient"}, "motif": {"theme": "calm", "at": "@gradient"}}
    first["beats"][0].update(cues, ambience=[{"start": "rain", "at": "@gradient"}, {"stop": "rain", "at": "end"}])
    first["beats"].append({"text": "The gradient falls.", "sting": "reveal", "ambience": {"start": "rain", "at": "@falls"}})
    second["beats"][0].update(cues, ambience={"start": "rain", "at": "@way"})
    raw = minimal_config(scenes=[first, second])
    config = parse_config(raw)
    translated = yaml.safe_load(yaml.safe_dump(raw))   # its aliases share the two scenes' cues
    changed, plain, kept = [b for scene in translated["scenes"] for b in scene["beats"]]
    changed["text"] = plain["text"] = "Outro texto."
    pin_translated_anchors(translated, raw, config)
    assert translated["scenes"][0]["beats"][0]["actions"][0]["at"] == round(config.scenes[0].beats[0].actions[0].at, 4)
    assert translated["scenes"][1]["beats"][0]["actions"][0]["at"] == "@way"
    moment = changed["actions"][0]["at"]
    assert (changed["sting"]["at"], changed["motif"]["at"], [c["at"] for c in changed["ambience"]]) == (moment, moment, [moment, "end"])
    assert plain["sting"] == "reveal" and 0 < plain["ambience"]["at"] < 1
    assert (kept["sting"]["at"], kept["motif"]["at"], kept["ambience"]["at"]) == ("@gradient", "@gradient", "@way")


def test_translated_variant_keeps_cues_and_overlays_on_the_source_moment(make_project) -> None:
    line = {"text": "The gradient falls slowly today.", "sting": {"kind": "reveal", "at": "@gradient"},
            "motif": {"theme": "calm", "at": "@gradient"}, "ambience": {"start": "rain", "at": "@gradient"}}
    scene = {"id": "s", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": "Hello there."}, line],
             "overlays": {"guest": {"type": "lower_third", "name": "Ada", "at": "s_b2@falls"}}}
    data = minimal_config(language="en", scenes=[scene], variants={"de": {"language": "de", "translations": "de.yaml"}},
                          overlays=[{"type": "lower_third", "name": "Ada", "at": "@gradient"}, {"type": "hud", "at": "@gradient"}])
    root = make_project(data)
    assert main(["translate-template", str(root), "--variant", "de", "--output", str(root / "de.yaml")]) == 0
    doc = yaml.safe_load((root / "de.yaml").read_text(encoding="utf-8"))
    (key,) = [k for k in doc["entries"] if k.endswith("s_b2.text")]
    doc["entries"][key]["text"] = "Das Gefälle sinkt heute langsam."
    (root / "de.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")

    base, variant = Project.load(root), Project.load(root, variant="de")
    assert project_problems(base) == [] and project_problems(variant) == []
    said = base.beat("s_b2")
    assert said.sting is not None and said.sting.at == "@gradient" and said.motif is not None and said.motif.at == "@gradient"
    pinned = variant.beat("s_b2")
    assert pinned.sting is not None and pinned.motif is not None and isinstance(pinned.sting.at, float) and 0 < pinned.sting.at < 1
    assert pinned.motif.at == pinned.ambience_changes[0].at == pinned.sting.at
    beats: list[tuple[str, float | None]] = [("s_b1", 1.0), ("s_b2", 10.0)]
    assert locate_word_anchor(variant, "s", parse_word_anchor("@gradient"), beats) == ("s_b2", pytest.approx(pinned.sting.at * 10, abs=1e-3))
    assert word_offset(variant, pinned, 0.5) == pytest.approx(pinned.estimated_duration(variant.config.narration.words_per_second) / 2)
    # a word of the translated text, or of a beat left as it is, has its own time
    assert locate_word_anchor(variant, "s", parse_word_anchor("@Gefälle"), beats)[1] != pytest.approx(pinned.sting.at * 10, abs=1e-3)
    _, hello = beat_words(variant, variant.beat("s_b1"), 1.0, units=True)
    assert locate_word_anchor(variant, "s", parse_word_anchor("@there"), beats) == ("s_b1", hello[1].start)
    with pytest.raises(ValueError, match=r"^at: scene 's' does not say \"gradiant\" \(its words: Hello, there, Das, Gefälle"):
        locate_word_anchor(variant, "s", parse_word_anchor("@gradiant"), beats)
    # the source text moves the overlay, so it is an input of the translated render
    assert _overlay_inputs(variant)["sources"] == {"s_b2": said.text} and "sources" not in _overlay_inputs(base)


def test_sting_at_a_fraction_of_the_line(make_project) -> None:
    project = Project.load(make_project(minimal_config()))
    for at in (0, 0.5):
        line = beat([], sting={"kind": "sad", "at": at})
        length = line.estimated_duration(project.config.narration.words_per_second)
        project.config.scenes[0].beats[0] = line
        assert _sting_time(project, line, 3.0, 9.0, 0.6) == pytest.approx(3.0 + at * length)
    with pytest.raises(ValueError, match="less than 1"):
        beat([], sting={"kind": "sad", "at": 1})


# ----- lower_third --------------------------------------------------------------------------------------


def test_lower_third_starts_at_a_word(make_project) -> None:
    scenes = [
        {"id": "s", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": "Hello there."}, {"text": "Meet Ada Lovelace, our guest."}]},
    ]
    good = minimal_config(scenes=scenes, overlays=[{"type": "lower_third", "name": "Ada Lovelace", "at": "@Ada"}])
    root = make_project(good)
    align(root / "audio", "s_b1", "Hello there.", 1.0, 0.05)
    align(root / "audio", "s_b2", "Meet Ada Lovelace, our guest.", 3.0, 0.1)
    project = Project.load(root)
    assert project_problems(project) == []
    from manim import tempconfig

    from vidgen import extensions
    from vidgen.overlays import scene_overlays
    from vidgen.videoplan import VideoPlan

    with tempconfig({"frame_rate": 5}):
        plan = VideoPlan(project, 5)
        (lower,) = scene_overlays(project, project.scene("s"), extensions.activate(project), plan)
    slot = plan.scene("s")
    assert lower.window()[0] == pytest.approx(slot.start + slot.beats[1].start + len("Meet ") * 0.1, abs=1e-6)
    bad = minimal_config(scenes=scenes, overlays=[{"type": "lower_third", "name": "Ada", "at": "s_b1@Ada"}])
    problems = [str(p) for p in project_problems(Project.load(make_project(bad, folder="bad")))]
    assert any("beat 's_b1' does not say \"Ada\"" in p for p in problems), problems


# ----- one tiny render --------------------------------------------------------------------------------


def rendered_scene(project: Project, tmp_path: Path, fps: int = 5) -> Any:
    """Scene ``s`` of ``project`` after a tiny render, without its fade-out."""
    from manim import tempconfig

    from vidgen import extensions, registry
    from vidgen.render.worker import frame_size

    w, h = 160, 90
    fw, fh = frame_size(w, h)
    settings = {"pixel_width": w, "pixel_height": h, "frame_width": fw, "frame_height": fh, "frame_rate": fps,
                "media_dir": str(tmp_path / "media"), "disable_caching": True, "progress_bar": "none", "verbosity": "ERROR", "output_file": "s"}
    with tempconfig(settings):
        spec = project.scene("s")
        theme = extensions.activate(project)
        scene = registry.get(spec.type).cls(spec, project, theme)
        scene.finish = lambda: None
        scene.render()
    return scene


@pytest.mark.slow
@pytest.mark.render
def test_action_plays_on_its_word(make_project, tmp_path: Path) -> None:
    root = make_project(minimal_config(scenes=[bullets_scene([{"highlight": "item1", "at": "@knows"}])], narration={"pad": 0.2}))
    align(root / "audio", "s_b1", TEXT, 5.0, 0.08)
    scene = rendered_scene(Project.load(root), tmp_path)
    (record,) = [p for p in scene.play_log if p.animations == ("Repaint",)]
    start = next(t.start for t in scene.beat_log if t.beat_id == "s_b1")
    assert record.start == pytest.approx(start + TEXT.index("knows") * 0.08, abs=0.5 / 5)


@pytest.mark.slow
@pytest.mark.render
def test_actions_play_in_the_pause(make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """One starts in the pause and one, shortened, just before the next beat, which undoes both."""
    scene = pause_scene([{"highlight": "item1", "at": "@stop+2s", "until": "s_b2"}, {"highlight": "item2", "at": "@stop+9s", "until": "s_b2"}], pause=2.0)
    played = rendered_scene(Project.load(make_project(minimal_config(scenes=[scene]))), tmp_path, fps=10)
    repaints = [p for p in played.play_log if p.animations and set(p.animations) == {"Repaint"}]
    first, second = played.beat_log[0], played.beat_log[1]
    assert first.end < first.start + STOP + 2.0 < second.start
    one, two, undone = repaints   # undone once the second line's own bullet is in
    assert [one.start, two.start] == pytest.approx([first.start + STOP + 2.0, second.start - 0.1], abs=0.06)
    assert two.end <= second.start + 1e-6 <= undone.start < second.end and "no time left" not in caplog.text


# ----- the pause after the line ------------------------------------------------------------------------

LINE = "Now stop here please."
#: Seconds of LINE without audio, and where it says "stop".
LINE_SECONDS = 4 / 2.6
STOP = estimate_word_times(LINE.split(), 0.0, LINE_SECONDS)[1].start


def pause_scene(actions: list[dict[str, Any]], pause: float | None = 5.0, **second: Any) -> dict[str, Any]:
    """A bullets scene: LINE with its ``actions`` and ``pause``, then a line with the keys ``second``."""
    scene = bullets_scene(actions, LINE)
    scene["beats"][0].update({} if pause is None else {"pause": pause})
    scene["beats"].append({"text": "We go on now.", **second})
    return scene


def moments(project: Project) -> list[float]:
    """When the first beat's actions play, seconds from its start."""
    first, second = VideoPlan(project, 1000).scenes[0].beats
    line = project.config.scenes[0].beats[0]
    body = min(beat_words(project, line)[0], second.start - first.start)
    return [act.fraction * body for act in line.actions]


@pytest.mark.parametrize("last", [False, True])
def test_an_offset_reaches_into_the_pause(make_project, last: bool) -> None:
    scene = pause_scene([{"dim": "item1", "at": at} for at in ("@stop+4.0s", "@stop+9s", "@stop", "@stop-0.2s", 0.8)])
    if last:
        scene["beats"] = [scene["beats"][1], scene["beats"][0]]
    config = parse_config(minimal_config(scenes=[scene]))
    line = config.scenes[0].beats[1 if last else 0]
    assert [act.fraction * LINE_SECONDS for act in line.actions] == pytest.approx(
        [STOP + 4.0, LINE_SECONDS + 5.0 - 0.1, STOP, STOP - 0.2, 0.8 * LINE_SECONDS])


def test_the_pad_is_a_pause_and_no_pause_is_none() -> None:
    late = [{"dim": "item1", "at": "@stop+9s"}]
    for pause, seconds in ((None, LINE_SECONDS + 0.6), (0, MAX_FRACTION * LINE_SECONDS)):
        config = parse_config(minimal_config(scenes=[pause_scene(late, pause)], narration={"pad": 0.7}))
        assert config.scenes[0].beats[0].actions[0].fraction * LINE_SECONDS == pytest.approx(seconds)


def test_the_audio_times_an_action_in_the_pause(make_project) -> None:
    root = make_project(minimal_config(scenes=[pause_scene([{"dim": "item1", "at": "@stop+4s"}, {"dim": "item2", "at": "@stop+9s"}])]))
    align(root / "audio", "s_b1", LINE, 3.0, 0.1)
    assert moments(Project.load(root)) == pytest.approx([0.4 + 4.0, 3.0 + 5.0 - 0.1])


def test_validate_warns_of_an_action_past_the_pause(make_project) -> None:
    actions = [{"dim": "item1", "at": "@stop+4s"}, {"highlight": "item2", "at": "@stop+9s"}]
    root = make_project(minimal_config(scenes=[pause_scene(actions)]))
    (warning,) = word_anchor_warnings(Project.load(root))
    assert warning in validate_warnings(Project.load(root))
    assert warning.startswith("scene 's' beat 's_b1': highlight item2 at '@stop+9s' falls 2.82 s after the beat's end")
    assert warning.endswith("or the beat a longer pause (pause: 8)")
    align(root / "audio", "s_b1", LINE, 6.0, 0.5)   # stop at 2 s, the beat ends at 11 s
    assert word_anchor_warnings(Project.load(root)) == []
    joined = make_project(minimal_config(scenes=[pause_scene([{"dim": "item1", "at": "@stop+4s"}], None, overlap=0.2)]), folder="joined")
    project = Project.load(joined)
    assert project.config.scenes[0].beats[0].actions[0].fraction == MAX_FRACTION
    (warning,) = word_anchor_warnings(project)
    assert warning.endswith("give the anchor a smaller offset")


def test_a_translated_beat_keeps_its_moment_in_the_pause(make_project) -> None:
    def load(offset: str) -> Project:
        data = minimal_config(scenes=[pause_scene([{"dim": "item1", "at": f"@stop+{offset}"}])], variants={"pt": {"language": "pt-BR", "translations": "pt.yaml"}})
        root = make_project(data, folder=offset.replace(".", "_"))
        assert main(["translate-template", str(root), "--variant", "pt", "--output", str(root / "pt.yaml")]) == 0
        doc = yaml.safe_load((root / "pt.yaml").read_text(encoding="utf-8"))
        (key,) = [k for k in doc["entries"] if k.endswith("s_b1.text")]
        doc["entries"][key]["text"] = "Agora pare aqui por favor, meu caro amigo."
        (root / "pt.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
        return Project.load(root, variant="pt")

    stop = estimate_word_times(LINE.split(), 0.0, LINE_SECONDS, "pt-BR")[1].start   # the variant's language times the source line too
    after_line = stop + 4.0 - LINE_SECONDS
    project = load("4.0s")
    beat_1 = project.config.scenes[0].beats[0]
    assert beat_1.text.startswith("Agora")
    assert moments(project) == pytest.approx([beat_1.estimated_duration(project.config.narration.words_per_second) + after_line])
    parse_config(project.config.model_dump(mode="json", by_alias=True, exclude_none=True))   # written, it is still a config
    assert beat_1.actions[0].shorthand()["at"] == MAX_FRACTION
    earlier, now = (input_digests(fingerprint_inputs(p, "s")) for p in (load("3.0s"), project))
    assert input_changes(earlier, now) == ["when its actions play in the pause after a line changed"]
    align(project.audio_dir, "s_b1", beat_1.text, 5.0, 0.1)
    assert moments(Project.load(project.root, variant="pt")) == pytest.approx([5.0 + after_line])


# ----- a beat the next one joins ----------------------------------------------------------------------

NUMBERS = "one two three four five six seven eight nine ten eleven twelve"


@pytest.mark.parametrize("stored", [False, True])
@pytest.mark.parametrize("join", [{"overlap": 2.0}, {"overlap": 2.0, "interrupt": True}])
def test_a_word_before_an_overlapping_beat_keeps_its_time(make_project, join: dict[str, Any], stored: bool) -> None:
    actions = [{"reveal": "item1", "at": "@five"}, {"reveal": "item2", "at": "@twelve"}, {"reveal": "item3", "at": 0.5}]
    scene = bullets_scene(actions, NUMBERS)
    scene["beats"].append({"text": "Stop right there.", **join})
    root = make_project(minimal_config(scenes=[scene], narration={"words_per_second": 2.0}))
    if stored:
        align(root / "audio", "s_b1", NUMBERS, 6.0, 0.09)
    project = Project.load(root)
    first, second = project.config.scenes[0].beats
    first_slot, second_slot = VideoPlan(project, 10).scenes[0].beats
    body = second_slot.start - first_slot.start
    early, late, plain = first.actions
    said = word_offset(project, first, "@five")
    assert body < 4.1 and (not stored or said == pytest.approx(NUMBERS.index("five") * 0.09))
    assert early.fraction * body == pytest.approx(said, abs=0.05)   # the plan rounds to frames
    assert late.fraction == MAX_FRACTION and plain.fraction == 0.5
