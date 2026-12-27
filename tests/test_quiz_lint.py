"""Lint rule ``quiz_answer``: answer lines that give another option than ``answer:`` (each must be found)
and correct ones (none may be), then the rule on small projects. Nothing is rendered."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from conftest import minimal_config
from vidgen import extensions
from vidgen.lint.quiz_rule import quiz_issues, said_option
from vidgen.project import Project
from vidgen.translation import source_hash

PLANETS = ("Which planet is hottest?", ["Mercury", "Venus", "Mars"], 1)
MOONS = ("How many moons does Mars have?", ["1", "2", "3", "40"], 1)
COLD = ("Why does metal feel colder than wood?", ["It is colder", "It carries heat away faster", "Both are equally cold"], 1)
DOUGH = ("What makes dough rise?", ["Salt", "Yeast", "Sugar"], 0)
MAMMALS = ("Which of these is a mammal?", ["Whale", "Bat", "All of the above"], 2)
FISH = ("Is a whale a fish?", ["Yes", "No"], 0)
STRIKES = ("True or false: lightning never strikes twice.", ["True", "False"], 0)
WATER = ("What freezes at a lower temperature?", ["Salt", "Salt water", "Milk"], 1)


@pytest.mark.parametrize(("quiz", "line", "said"), [
    # a letter
    (PLANETS, "The answer is A.", 0),
    (PLANETS, "So, the right answer is: option C, the red one.", 2),
    (PLANETS, "And the answer is... C! It isn't close.", 2),
    (PLANETS, "Time is up. The answer: A", 0),
    (PLANETS, "A. Venus traps the heat.", 0),            # also beside the right text
    (PLANETS, "Option C.", 2),
    (PLANETS, "The answer is B, Venus.", None),
    (PLANETS, "B. It is hotter than Mercury.", None),
    (PLANETS, "The answer is D.", None),                 # no such option
    (PLANETS, "The answer is a lot of carbon dioxide.", None),
    (PLANETS, "The answer is A, right? Think again.", None),
    (PLANETS, "Many people say the answer is A. Think again.", None),
    (PLANETS, "The answer is not A.", None),
    (("Which cures scurvy?", ["Vitamin A", "Vitamin C", "Iron"], 1), "The answer is C.", None),
    (("Which is a worm?", ["C. elegans", "E. coli", "Yeast"], 0), "C. elegans is.", None),
    (("What is it?", ["A whale", "A shark", "A seal"], 0), "The answer is B.", 1),
    (DOUGH, "The answer is B, yeast. Yeast eats the sugar and breathes out gas.", 1),
    (DOUGH, "It's B, yeast.", 1),
    (DOUGH, "The answer is B because yeast eats sugar.", 1),
    (DOUGH, "The answer is \"B\".", 1),
    (PLANETS, "It's A, you may think. It's B.", None),
    # only a wrong option
    (DOUGH, "Yeast! It eats the sugar.", 1),              # also beside another wrong one
    (DOUGH, "B, yeast.", 1),
    (FISH, "No, it is a mammal.", 1),
    (FISH, "No doubt about it.", None),
    (STRIKES, "False, it strikes towers often.", 1),
    (PLANETS, "Mercury. Its orbit is the smallest.", 0),
    (PLANETS, "Mars!", 2),
    (MOONS, "Three!", 2),
    (MOONS, "Forty.", 3),
    (("What pumps blood?", ["Liver", "Heart"], 1), "The liver.", 0),
    (PLANETS, "Mercury? It is closest to the Sun. The thick air of the second planet wins.", None),
    (PLANETS, "Mercury. No, Venus!", None),
    (WATER, "Salt. It keeps the sea liquid.", None),     # inside the right option
    (WATER, "Milk.", 2),
    (("Is glass a liquid?", ["Yes", "No"], 1), "No. It is a solid.", None),
    (("What freezes later?", ["Salt", "Salt water"], 0), "Salt water.", 1),
    # the question answered with a wrong option
    (DOUGH, "The answer is yeast! It eats the sugar.", 1),
    (DOUGH, "So, it's yeast: a living fungus.", 1),
    (DOUGH, "Yeast makes dough rise.", 1),
    (DOUGH, "Yeast makes dough sticky.", None),
    (FISH, "The answer is no.", 1),
    (FISH, "The answer is no secret.", None),
    (STRIKES, "That's false.", 1),
    (("What is x + x?", ["x", "2x"], 0), "The answer is 2x.", 1),
    (("Which is not a fruit?", ["Apple", "Carrot"], 1), "An apple is a fruit. The root is not.", None),
    (MAMMALS, "The whale is a mammal. So is the rest.", None),
    (PLANETS, "The right answer is Mercury, because it is closest to the Sun.", 0),
    (PLANETS, "Time is up! It's Mars.", 2),
    (PLANETS, "The hottest planet is Mercury.", 0),
    (PLANETS, "Mercury is the hottest planet: it has no air.", None),   # a negation
    (PLANETS, "Mercury is the hottest planet.", 0),
    (MOONS, "Mars has three moons.", 2),
    (MOONS, "Mars has two moons, one of them tiny.", None),
    (MOONS, "It has one half in the dark.", None),
    (PLANETS, "The hottest one was Mercury until we measured.", None),
    (("Which are planets?", ["Mercury", "Mars", "All of them"], 2), "Mercury is a planet. Mars is a planet too.", None),
    (PLANETS, "It is hotter than Mercury.", None),
    (PLANETS, "It is not Mercury.", None),
    (PLANETS, "Is it Mercury?", None),
    (PLANETS, "Mercury is closest to the Sun, but its nights are cold.", None),
    (PLANETS, "Mercury's neighbour is the hottest.", None),
    (PLANETS, "Venus's air traps the heat. The coldest is Mars.", None),
    (WATER, "Not salt!", None),
    (COLD, "Metal takes the heat of your hand quickly.", None),
    (COLD, "It is colder, you may think. Heat leaves your hand faster.", None),
    (("How many electrons make a double bond?", ["2", "4"], 1), "Each atom shares 2 electrons.", None),
    (("What is the area?", ["2πr", "πr²"], 1), "Pi r squared.", None),
])
def test_the_option_an_english_line_gives(quiz: tuple[str, list[str], int], line: str, said: int | None) -> None:
    assert said_option(line, *quiz) == said


@pytest.mark.parametrize(("language", "options", "line", "said"), [
    ("de", ["Salz", "Zucker"], "Salz! Es löst sich schneller.", 0),
    ("de", ["Salz", "Zucker"], "Nicht Salz!", None),
    ("de", ["Honig", "Beides", "Wachs"], "Honig. Und Wachs.", None),
    ("de", ["Salz", "Zucker"], "Die Antwort ist A.", None),
    ("de", ["Salz", "Zucker"], "Zucker. Salz ist kleiner.", None),
    ("pt-BR", ["Mercúrio", "Vênus"], "Mercúrio.", 0),
    ("pt-BR", ["3", "2"], "Três!", 0),
    ("ja", ["水星", "金星"], "水星。一番近い。", 0),
    ("ja", ["水星", "金星"], "金星。水星より熱い。", None),
])
def test_other_languages_only_get_the_exact_first_sentence(language: str, options: list[str], line: str, said: int | None) -> None:
    assert said_option(line, "?", options, 1, language) == said


# ----- projects ------------------------------------------------------------------------------------------


@pytest.fixture
def issues(make_project: Callable[..., Path]) -> Callable[..., list[Any]]:
    """The findings of a quiz about planets whose beats say ``lines``."""
    def run(*lines: str, variant: str | None = None, params: dict[str, Any] | None = None, **config: Any) -> list[Any]:
        question, options, right = PLANETS
        scene = {"id": "q", "type": "quiz", "params": {"question": question, "options": options, "answer": right + 1, **(params or {})},
                 "beats": [{"id": f"b{i}", "text": text} for i, text in enumerate(lines, 1)]}
        project = Project.load(make_project(minimal_config(scenes=[scene], **config)), variant)
        with extensions.project_session(project):
            return quiz_issues(project, "q")
    return run


def test_the_finding_names_both_options(issues: Callable[..., list[Any]]) -> None:
    (issue,) = issues("Is it Mercury?", "Mercury.", params={"options": ["**Mercury**", "Venus"]})
    assert (issue.rule, issue.beat, issue.severity) == ("quiz_answer", "b2", None)
    assert issue.message == 'the answer line gives option1 (A, "Mercury"), but answer: is option2 (B, "Venus"); correct the line or answer:'


def test_only_the_beat_that_gives_the_answer_is_read(issues: Callable[..., list[Any]]) -> None:
    assert issues("Mercury.", "The answer is A.", "Venus.") == []
    cut = {"short": {"cut": {"scenes": [{"scene": "q", "beats": ["b1", "b2"]}]}}}
    lines = ("Which one?", "Mercury.", "The answer is C.")
    assert [i.beat for i in issues(*lines, variants=cut)] == ["b3"]
    assert issues(*lines, variants=cut, variant="short") == []


def test_invalid_params_are_left_to_validate(issues: Callable[..., list[Any]]) -> None:
    assert issues("Which one?", "Mercury.", params={"answer": 9}) == []


def test_a_translated_variant_is_read_in_its_language(issues: Callable[..., list[Any]], tmp_path: Path) -> None:
    german = {"scenes.q.beats.b2.text": ("The answer is A.", "Merkur! Er ist der Sonne am nächsten."), "scenes.q.params.options[0]": ("Mercury", "Merkur")}
    entries = {key: {"source": source, "hash": source_hash(source), "text": text} for key, (source, text) in german.items()}
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "de.yaml").write_text(yaml.safe_dump({"version": 1, "language": "de", "entries": entries}), encoding="utf-8")
    (issue,) = issues("Which one?", "The answer is A.", variants={"de": {"language": "de", "translations": "de.yaml"}}, variant="de")
    assert 'gives option1 (A, "Merkur")' in issue.message
