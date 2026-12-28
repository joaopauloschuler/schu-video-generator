"""Scene type ``quiz``: params and their messages, beat counts, when a countdown runs, layouts per
frame, a translated answer, and one tiny render of the whole scene."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest
from manim import tempconfig

from conftest import minimal_config
from test_actions import FPS, beats, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from vidgen import extensions, registry
from vidgen.layout import latex_available
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.render.worker import frame_size
from vidgen.runtime import use_context
from vidgen.scenes import quiz as quiz_module
from vidgen.theme import Theme
from vidgen.translation import TranslationEntry, TranslationFile, apply_translations, project_texts, source_hash

#: Nothing is drawn at these sizes; in a tiny frame Pango would break long lines on its own.
WIDE, TALL, SQUARE = (1920, 1080), (1080, 1920), (1080, 1080)
PLANETS = {"question": "Which planet is hottest?", "options": ["Mercury", "Venus", "Mars"], "answer": 2, "explanation": "Its CO2 traps heat"}
LONG = ["The metal really is at a lower temperature than the wood", "Wood makes its own heat from the moisture stored inside",
        "Metal carries the heat of your hand away much faster", "The surface of the metal reflects the warmth of the room"]


def quiz(**changes: Any) -> Any:
    return cls_of("quiz").validate_params({**PLANETS, **changes}, Theme())


def load(make_project, scene_beats: list[dict[str, Any]], **params: Any) -> Project:
    scene = {"id": "s", "type": "quiz", "params": {**PLANETS, **params}, "beats": scene_beats}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def built(project: Project) -> Any:
    """The scene object, nothing drawn (call it inside :func:`frame`)."""
    return registry.get("quiz").cls(project.scene("s"), project, extensions.activate(project))


def frame(size: tuple[int, int], media: Path) -> Any:
    fw, fh = frame_size(*size)
    return tempconfig({"pixel_width": size[0], "pixel_height": size[1], "frame_width": fw, "frame_height": fh, "frame_rate": FPS, "media_dir": str(media)})


# ----- params -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("options", "answer", "index"),
    [
        (["Mercury", "Venus", "Mars"], 2, 1),
        (["Mercury", "Venus", "Mars"], "Venus", 1),
        (["2", "3", "4"], "3", 1),           # quoted: the text
        (["1", "3", "4"], 1, 0),             # the number and the text name the same option
        (["B", "A"], "B", 0),                # a text wins over a badge letter
        (["$2$", "`f`"], "`f`", 1),          # its marks included
        (["$1$", "$3$"], 1, 0),
    ],
)
def test_answer_by_number_or_text(options: list[str], answer: int | str, index: int) -> None:
    assert quiz(options=options, answer=answer).answer_index() == index


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"answer": 4}, "answer: 4 is out of range (1 to 3: option1 is A)"),
        ({"answer": 0}, "answer: 0 is out of range (1 to 3: option1 is A)"),
        ({"answer": "B"}, "answer: 'B' is not the text of an option; for option2 write answer: 2"),
        ({"answer": "2"}, "answer: '2' is not the text of an option; for option2 write answer: 2"),
        ({"answer": "D"}, "answer: 'D' is not the text of an option"),
        ({"answer": True}, "true and false name no option"),
        ({"options": ["2", "3", "4"], "answer": 3}, 'answer: 3 is also the text of option2; write the text of the right option in quotes (answer: "3")'),
        ({"options": ["10", "20"], "answer": 20}, "answer: 20 is also the text of option2"),
        ({"options": ["$2$", "$3$", "$4$"], "answer": 3}, 'answer: 3 is also the text of option2; write the text of the right option in quotes (answer: "$3$")'),
        ({"options": ["$2$", "$3$", "$4$"], "answer": "3"}, 'answer: \'3\' is not the text of an option; write it with its marks: "$3$"'),
        ({"options": ["A"]}, "at least 2"),
        ({"options": ["1", "2", "3", "4", "5"]}, "at most 4"),
        ({"options": ["A", " "]}, "option2 is empty"),
        ({"options": ["A", "B", "A "]}, "option1 and option3 are both 'A'"),
        ({"question": ""}, "at least 1 character"),
    ],
)
def test_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        quiz(**changes)
    assert message in str(caught.value)


def test_beat_count_says_what_the_beats_are_for() -> None:
    check = cls_of("quiz").check_beat_count
    assert [check(n) for n in (0, 1)] == [f"needs at least 2 beats, got {n}: the question in the first beat, the answer in the last" for n in (0, 1)]
    assert check(2) is None and check(3) is None


def test_no_reveal_steps_so_a_host_does_not_point_at_the_answer() -> None:
    assert cls_of("quiz").reveal_steps(quiz()) == []


def test_a_text_answer_follows_the_translation_of_its_option(make_project) -> None:
    project = load(make_project, beats(None, None), answer="Venus")
    texts, references = project_texts(project)
    raw = {"scenes": [{"id": "s", "params": {**PLANETS, "answer": "Venus"}}]}
    assert {t.source for t in texts} >= {PLANETS["question"], *PLANETS["options"], PLANETS["explanation"]}
    key = "scenes.s.params.options[1]"
    file = TranslationFile(entries={key: TranslationEntry(source="Venus", hash=source_hash("Venus"), text="Vénus")}, references=references)
    params = apply_translations(raw, file)[0]["scenes"][0]["params"]
    assert params["answer"] == "Vénus" and quiz(**params).answer_index() == 1


# ----- countdown and layout (nothing rendered) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("thinking", "answering", "expected"),
    [({}, {}, False), ({"pause": 0.5}, {}, False), ({"pause": 4}, {}, True), ({"pause": 4}, {"overlap": 0.3}, False)],
)
def test_a_countdown_needs_a_pause_of_a_second(thinking: dict[str, Any], answering: dict[str, Any], expected: bool, make_project, tmp_path: Path) -> None:
    first, last = beats(None, None)
    with frame(WIDE, tmp_path):
        assert built(load(make_project, [{**first, **thinking}, {**last, **answering}]))._thinking_beat() == (0 if expected else None)


@pytest.mark.parametrize(
    ("size", "options", "rows"),
    [(WIDE, PLANETS["options"], 1), pytest.param(WIDE, LONG, 2, marks=pytest.mark.slow), (SQUARE, ["Oxygen", "Nitrogen", "Carbon dioxide", "Hydrogen"], 2), (TALL, PLANETS["options"], 3)],
)
def test_cards_stand_where_their_text_is_large_in_few_lines(size: tuple[int, int], options: list[str], rows: int, make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with frame(size, tmp_path):
        drawn = built(load(make_project, beats(None, None), options=options))._layout(True)[1]
    assert len({round(o.card.get_top()[1], 3) for o in drawn}) == rows and not caplog.records


@pytest.mark.parametrize("text", [
    "Metal **carries** the heat of your hand to `skin.temp` much `faster`", "Wood makes its own heat, plain",
    r"It costs \$5 To, V. WWW",   # only an escape: its width is estimated, and is drawn 3% wider
])
@pytest.mark.parametrize("width", [2.5, 3.7, 6.0])
def test_a_text_is_drawn_in_the_lines_measured_for_it(text: str, width: float, make_project, tmp_path: Path) -> None:
    with frame(WIDE, tmp_path), use_context(load(make_project, beats(None, None))):
        measured = quiz_module._measured(text, width, balance=True, size=30)
        drawn = quiz_module._drawn(text, width, "text", size=30)
    assert drawn.lines_text.original_text.split("\n") == measured.lines and len(drawn) == len(measured.lines)
    assert drawn.width <= width


@pytest.mark.skipif(not latex_available(), reason="needs LaTeX")
@pytest.mark.slow
@pytest.mark.parametrize("size", [WIDE, TALL])
def test_formulas_stay_in_their_cards(size: tuple[int, int], make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    options = [r"$\frac{1}{x^2}$", r"$-\frac{1}{x^2}$", r"$\sum_{n=0}^{\infty} x^n$ for **every** $x$ below one, and $\frac{1}{1-x}$ after it", "`log(x)`"]
    with frame(size, tmp_path):
        project = load(make_project, beats(None, None), question=r"What is the slope of $\frac{1}{x}$?", options=options)
        question, drawn, explanation, _ = built(project)._layout(True)
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert all(safe_area_of(size).contains(m, tolerance=0.02) for m in (question, explanation, *(o.card for o in drawn)))
    for box, disc, _, text in (o.card for o in drawn):
        assert text.get_top()[1] < box.get_top()[1] and text.get_bottom()[1] > box.get_bottom()[1] and text.get_right()[0] < box.get_right()[0]
        assert text.get_top()[1] < disc.get_bottom()[1] or text.get_left()[0] > disc.get_right()[0]


@pytest.mark.slow
@pytest.mark.parametrize("size", [WIDE, TALL])
@pytest.mark.parametrize("options", [LONG[:2], LONG])
def test_long_options_stay_readable_inside_the_safe_area(size: tuple[int, int], options: list[str], make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    with frame(size, tmp_path):
        scene = built(load(make_project, beats(None, None), options=options, question="Why does a metal spoon feel colder than a wooden one?"))
        question, drawn, explanation, place_under = scene._layout(True)
        smallest = scene.text("H", size=readable_size()).height
        letters = [o.card[2] for o in drawn]
    safe = safe_area_of(size)
    assert all(safe.contains(m, tolerance=0.02) for m in (question, explanation, place_under, *(o.card for o in drawn))) and not caplog.records
    for box, disc, _, text in (o.card for o in drawn):
        assert text.width < box.width and text.height < box.height
        assert text.get_top()[1] < disc.get_bottom()[1] or text.get_left()[0] > disc.get_right()[0]
    assert all(m.height >= smallest * 0.95 for m in letters)
    assert question.get_bottom()[1] > drawn[0].card.get_top()[1] and drawn[-1].card.get_bottom()[1] > place_under.get_top()[1]


# ----- rendering ------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_the_answer_waits_for_the_last_beat_and_survives_actions(make_project, tmp_path: Path) -> None:
    """Three beats: marks an action made on the options do not change the answer, and no frame
    before the last beat has the right card's colour."""
    first, middle, last = beats([{"highlight": "option2", "until": "s_b3"}, {"dim": "option2"}, {"reveal": "option3", "at": 0}], None, None)
    project = load(make_project, [first, {**middle, "pause": 2}, last], correct_color="#FF00FF")
    scene = render(project, "s", tmp_path / "media")
    windows = [round(scene.beat_window(i).window * FPS) for i in range(3)]
    with av.open(str(scene.renderer.file_writer.movie_file_path)) as movie:
        frames = [f.to_ndarray(format="rgb24").astype(int) for f in movie.decode(video=0)]
    assert len(frames) == sum(windows)
    magenta = [int(((f[..., 0] > 120) & (f[..., 2] > 120) & (f[..., 1] < 90)).sum()) for f in frames]
    before = sum(windows[:2])
    assert max(magenta[:before]) == 0 and magenta[-1] > 50
    counting = frames[before - 2 * FPS : before]
    assert sum(int(np.abs(a - b).max()) > 40 for a, b in zip(counting, counting[1:])) >= FPS   # the ring moves
    cards = [t.mobject for t in scene.targets if t.name.startswith("option")]
    assert [c[1].get_fill_color().to_hex() == "#FF00FF" for c in cards] == [False, True, False]
    assert [round(float(c[1].get_fill_opacity()), 2) for c in cards] == [0.55, 1.0, 0.55]
    assert scene.is_shown("explanation")
