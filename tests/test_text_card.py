"""Scene type ``text_card`` with ``highlight`` and ``build: sentences``: sentences in several scripts,
messages, targets, the beat each sentence appears in, when a key word turns, and one tiny render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import tempconfig

from conftest import minimal_config
from test_actions import color_of, render, rgb
from test_builtin_scenes import cls_of
from test_quiz import WIDE, frame
from vidgen import extensions, registry
from vidgen.actions import ActionRunner
from vidgen.languages import language_rules
from vidgen.layout import fit_marked_text, fit_text
from vidgen.project import Project
from vidgen.runtime import use_context
from vidgen.theme import Theme

THREE = "Most weights are never used. Dr. Lee removed 77% of them. It still works."


def card(**params: Any) -> Any:
    return cls_of("text_card").validate_params({"text": THREE, **params}, Theme())


def load(make_project, *lines: Any, **params: Any) -> Project:
    beats = [line if isinstance(line, dict) else {"text": line} for line in lines]
    scene = {"id": "s", "type": "text_card", "params": {"text": THREE, **params}, **({"beats": beats} if beats else {"duration": 3})}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def built(project: Project, media: Path) -> Any:
    """The scene ``s`` with its layout and its actions, nothing narrated."""
    with frame(WIDE, media):
        scene = registry.get("text_card").cls(project.scene("s"), project, extensions.activate(project))
        scene.reveal = scene.narrate_all = scene.play = lambda *_, **__: ()
        scene.construct()
    return scene


# ----- sentences ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "language", "sentences"),
    [
        ("Dr. Lee paid 3.5 dollars. He left.", "en", ["Dr. Lee paid 3.5 dollars.", "He left."]),
        ('He said "Stop." Then he left... and came. OK', "en", ['He said "Stop."', "Then he left... and came.", "OK"]),
        ("1. Read it. 2. Do it.", "en", ["1. Read it.", "2. Do it."]),
        ("Am 3. Oktober war Ruhe, z. B. Autos. Es waren 12. Das reicht.", "de", ["Am 3. Oktober war Ruhe, z. B. Autos.", "Es waren 12.", "Das reicht."]),
        ("It grew by 3. October was calm.", "en", ["It grew by 3.", "October was calm."]),
        ("你好。世界很大！？好", "zh", ["你好。", "世界很大！？", "好"]),
        ("「はい。」そう言った。", "ja", ["「はい。」", "そう言った。"]),
        ("Он пришёл. Она ушла! в чём дело? Да.", "ru", ["Он пришёл.", "Она ушла! в чём дело?", "Да."]),
        ("كيف حالك؟ أنا بخير.", "ar", ["كيف حالك؟", "أنا بخير."]),
        ("राम घर गया। सीता आई।", "hi", ["राम घर गया।", "सीता आई।"]),
        ("One line\nand another\nand a third.", "en", ["One line", "and another", "and a third."]),
        ("A break\nends nothing. Here.", "en", ["A break\nends nothing.", "Here."]),
        ("Only one.", "en", ["Only one."]),
    ],
)
def test_sentences_of_a_text_on_screen(text: str, language: str, sentences: list[str]) -> None:
    assert [text[a:b] for a, b in language_rules(language).sentence_places(text)] == sentences


def test_the_languages_abbreviations_end_no_sentence(make_project) -> None:
    params = card(text="Das ist bzw. Es war gut. Ende.", build="sentences")
    project = Project.load(make_project(minimal_config(language="de")))
    with use_context(project):
        assert len(params.sentence_spans()) == 2
    assert len(params.sentence_spans()) == 3   # no project: the rules of English


# ----- params and targets ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"highlight": ["gradient"]}, "mark1: 'gradient' is not in the text; copy the words exactly (in a translation"),
        ({"highlight": ["never", "Weights"]}, "mark2: 'Weights' is not in the text; the text has 'weights'"),
        ({"text": "a cat, a cat", "highlight": ["cat"]}, "mark1: 'cat' is in the text 2 times; add occurrence: 1 to 2"),
        ({"highlight": ["never used", "used"]}, "mark1 'never used' and mark2 'used' overlap in the text"),
        ({"highlight": [{"text": "never", "style": "underline"}]}, "style"),
        ({"text": "one", "highlight": ["one"] * 13}, "at most 12 items"),
        ({"build": "words"}, "'all' or 'sentences'"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        card(**params)
    assert message in str(caught.value)


def test_target_names_and_reveal_steps() -> None:
    cls = cls_of("text_card")
    both = card(highlight=["never", "77%"], build="sentences")
    assert cls.target_names(both) == ["text", "sentence1", "sentence2", "sentence3", "mark1", "mark2"]
    assert [(s.focus, s.closing) for s in cls.reveal_steps(both)] == [("sentence1", False), ("sentence2", False), ("sentence3", False), ("text", True)]
    assert cls.target_names(card(highlight=["never"])) == ["text", "mark1"] and cls.reveal_steps(card()) == []
    assert cls.reveal_steps(card(text="Only one.", build="sentences")) == []


# ----- when things happen ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("n_beats", "beat_of_sentence", "closing_beat"),
    [(0, [0, 0, 0], 0), (2, [0, 0, 1], 1), (3, [0, 1, 2], 2), (5, [0, 1, 2], 3)],
)
def test_the_beat_of_each_sentence(n_beats: int, beat_of_sentence: list[int], closing_beat: int, make_project, tmp_path: Path) -> None:
    scene = built(load(make_project, *["one two three"] * n_beats, build="sentences"), tmp_path)
    starts = scene._sentence_starts(3)
    assert [starts[k][0] for k in range(3)] == beat_of_sentence and starts[3][0] == closing_beat
    assert all(starts[a] < starts[b] for a, b in zip(range(3), range(1, 4)))


def test_when_words_are_next_said(make_project, tmp_path: Path) -> None:
    scene = built(load(make_project, "The cat saw a cat.", "Cat food, for the CAT!", "One more thing."), tmp_path)
    first = scene._next_saying("cat", 0)
    second = scene._next_saying("Cat", 0, first)
    assert first[0] == second[0] == 0 and first[1] < second[1]
    assert scene._next_saying("cat", 0, second) == scene._next_saying("cat", 1) == scene._next_saying("cat food", 0) == (1, 0.0)
    assert scene._next_saying("cat", 1, (1, 0.0))[0] == 1
    assert scene._next_saying("77%", 0) is scene._next_saying("cat", 2) is scene._next_saying("one more", 3) is None


def test_words_turn_when_said_and_the_others_have_their_color(make_project, tmp_path: Path) -> None:
    lines = ["Weights are never used.", {"text": "He took seventy-seven percent, and it works.", "actions": [{"highlight": "sentence1", "at": 0.1}]}, "Yes, it works."]
    marks = ["weights", "77%", {"text": "works", "color": "tertiary"}]
    scene = built(load(make_project, *lines, highlight=marks, build="sentences"), tmp_path)
    uses = [(u.beat, u.config.target, u.config.options.get("color")) for u in scene._actions.uses]
    assert uses == [("s_b2", "sentence1", None), ("s_b1", "mark1", "highlight"), ("s_b3", "mark3", "tertiary")]   # "works" in beat 2 comes before its sentence
    fractions = [u.config.at for u in scene._actions.uses[1:]]
    assert fractions[0] == pytest.approx(0.1) and 0.5 < fractions[1] < 1   # beat 1 says "weights" at once: not before the sentence fades in
    said, unsaid = (scene.find_targets(name)[0].mobject for name in ("mark1", "mark2"))
    assert {rgb(g) for g in unsaid} == {color_of(scene.theme, "highlight")} and {rgb(g) for g in said} == {color_of(scene.theme, "text")}


def test_a_silent_card_and_a_highlight_colored_one(make_project, tmp_path: Path) -> None:
    scene = built(load(make_project, "Never.", color="highlight", highlight=["never", "77%"]), tmp_path)
    assert [u.config.options["color"] for u in scene._actions.uses] == ["accent"]
    assert {rgb(g) for g in scene.find_targets("mark2")[0].mobject} == {color_of(scene.theme, "accent")}
    silent = built(load(make_project, highlight=["never"], build="sentences"), tmp_path)
    assert silent._actions is None and {rgb(g) for g in silent.find_targets("mark1")[0].mobject} == {color_of(silent.theme, "highlight")}


@pytest.mark.parametrize("lines", [["Yes."], ["Yes, it does.", {"text": "It works.", "actions": [{"reveal": "sentence*"}]}]])
def test_sentences_that_appear_together_all_stay(lines: list[Any], make_project, tmp_path: Path) -> None:
    """A beat of one frame plays all its steps at once."""
    project = load(make_project, *lines, build="sentences")
    with frame(WIDE, tmp_path):
        scene = registry.get("text_card").cls(project.scene("s"), project, extensions.activate(project))
        scene.play = lambda *animations, **options: scene._apply_now(scene.compile_animations(*animations, **options))
        scene._wait_frames = lambda frames: None
        scene.construct()
    assert {float(g.get_fill_opacity()) for g in drawn(scene.targets[0].mobject)} == {1.0}


# ----- layout and rendering --------------------------------------------------------------------------------


def test_glyphs_of_spans_with_a_ligature_across_an_edge(tmp_path: Path) -> None:
    """Source Serif draws "ffi" as one glyph: cut after its first "f", the block that draws "f" and "fi" is taken."""
    with tempconfig({"media_dir": str(tmp_path)}):
        for font, spans, glyphs in (("Inter", [(0, 6), (3, 6), (7, 10)], [6, 3, 3]), ("Source Serif 4", [(0, 2), (2, 6), (7, 10)], [2, 3, 3])):
            block, _, groups = fit_marked_text("office air", spans, 50, size=30, font=font, theme=Theme(), glyphs=True)
            assert [len(g) for g in groups] == glyphs
            assert {rgb(glyph) for glyph in block.chars[0] if glyph.width > 1e-6} == {color_of(Theme(), "text")}
            assert all(any(glyph is own for own in block.get_family()) for group in groups for glyph in group)


def drawn(card: Any) -> list[Any]:
    return [glyph for line in card.chars for glyph in line if glyph.width > 1e-6]


@pytest.mark.render
@pytest.mark.slow
def test_a_plain_card_and_a_built_one(make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = ["Weights are never used.", {"text": "He took seventy-seven percent.", "actions": [{"highlight": "text", "until": "s_b3"}]}, "It works, it still works.", "Yes."]
    plain = render(load(make_project, *lines), "s", tmp_path / "plain")
    with frame((160, 90), tmp_path / "fit"), use_context(plain.project, plain.theme):
        fitted = fit_text(THREE, plain.safe_width * 0.86, plain.safe_height * 0.8, size="title").move_to(plain.safe_area.center)
    (text,) = (t.mobject for t in plain.targets)
    points = [glyph.points for glyph in drawn(text)]
    assert all(np.allclose(p, g.points) and rgb(q) == rgb(g) for p, q, g in zip(points, drawn(text), drawn(fitted), strict=True))

    states: list[list[float]] = []
    end_beat = ActionRunner.end_beat

    def recorded(runner: ActionRunner) -> None:
        text, *sentences = runner.scene.targets[:4]
        states.append([round(float(t.mobject[-1].get_fill_opacity()), 2) for t in sentences])
        assert all(np.array_equal(g.points, p) for g, p in zip(drawn(text.mobject), points, strict=True))
        end_beat(runner)

    monkeypatch.setattr(ActionRunner, "end_beat", recorded)
    scene = render(load(make_project, *lines, highlight=["weights", "works"], build="sentences"), "s", tmp_path / "built")
    # the highlight of beat 2 undims sentence 1; undoing it leaves sentence 3, which came later, on screen
    assert states == [[1, 0, 0], [1, 1, 0], [0.5, 0.5, 1], [1, 1, 1]]
    assert {rgb(g) for g in scene.find_targets("mark2")[0].mobject} == {color_of(scene.theme, "highlight")}
    assert [round(float(g.get_fill_opacity()), 3) for g in drawn(scene.targets[0].mobject)] == [1] * len(points)
    assert float(scene.renderer.time) == pytest.approx(float(plain.renderer.time))


@pytest.mark.render
@pytest.mark.slow
def test_undoing_an_action_keeps_what_the_card_did_since(make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A key word stays turned and the closing step's full opacity stays, whatever ``until`` undoes later;
    a sentence shown early is not dimmed before its beat."""
    beats = [
        {"text": "Weights are never used.", "actions": [{"highlight": "sentence1", "color": "tertiary", "at": 0, "until": "s_b2"}, {"reveal": "sentence3", "at": 0.8}]},
        {"text": "He took a lot of them.", "actions": [{"highlight": "sentence1", "at": 0.5, "until": "s_b4"}]},
        {"text": "It works, it still works.", "actions": [{"dim": "sentence2", "at": 0.5, "until": "s_b4"}]},
        "Yes.",
    ]
    states: list[list[float]] = []
    end_beat = ActionRunner.end_beat

    def recorded(runner: ActionRunner) -> None:
        states.append([round(float(t.mobject[-1].get_fill_opacity()), 2) for t in runner.scene.targets[1:4]])
        end_beat(runner)

    monkeypatch.setattr(ActionRunner, "end_beat", recorded)
    scene = render(load(make_project, *beats, highlight=[{"text": "never", "color": "secondary"}], build="sentences"), "s", tmp_path)
    assert states == [[0.5, 0, 1], [1, 1, 1], [0.5, 0.45, 1], [1, 1, 1]]
    assert {rgb(g) for g in scene.find_targets("mark1")[0].mobject} == {color_of(scene.theme, "secondary")}
