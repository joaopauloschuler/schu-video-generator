"""The ``quiz`` scene's lint rule: ``quiz_answer``, an answer line that gives another option than
``answer:`` (the narration says "Mercury", the card of Venus turns green).

It reads the beat that gives the answer and reports only what is clearly said: the letter of a wrong
option ("The answer is A."), a first sentence that is only a wrong option ("Mercury."), or, in
English, a clause that answers the question with one ("The hottest planet is Mercury"). A line that
names a second option too is left alone, unless the letter is wrong.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from string import ascii_uppercase
from typing import TYPE_CHECKING, Any

from vidgen.cellworld.accuracy import plain
from vidgen.inline_marks import plain_text
from vidgen.languages import language_rules, primary_language
from vidgen.lint.narration_rule import content_stems, words_of
from vidgen.lint.rules import Issue, SceneContext, rule
from vidgen.lint.science_rule import ScienceIssue, _issues, _params
from vidgen.textnorm import normalize_text

if TYPE_CHECKING:
    from vidgen.project import Project

#: "The answer is B.", "So the right answer is: option B, ..." at the start of a sentence.
_ANSWER_LETTER = re.compile(
    r"(?:^|[.!?…]\s+)(?:(?:so|and|yes),?\s+)?(?:the\s+)?(?:(?:right|correct)\s+)?answer(?:\s+(?:is|was)\b[\s:.…]*|:\s*)(?:option\s+)?"
    r"(?-i:([A-D]))(?=\s*(?:[.!:;—]|,(?![^.!]*\?)|$))", re.IGNORECASE)
#: A line that starts with "B." or "Option B!"; not "C. elegans".
_LETTER_FIRST = re.compile(r"\s*(?:[Oo]ption\s+)?([A-D])[.!](?=\s+[^a-z\s]|\s*$)")
#: A letter that is a word of an option ("Vitamin C", "C++"): a spoken "C" may then mean that; not the article in "A whale".
_LETTER_IN_OPTION = re.compile(r"\b(?:[B-D]|A(?!\s+[a-z]))\b")
_ARTICLES = frozenset({"a", "an", "the"})
#: Words (as :func:`~vidgen.textnorm.normalize_text` writes them) of a clause that gives an answer, and others it may have.
_ANSWERING = frozenset("is its are thats has have answer".split())
_FILLERS = _ANSWERING | frozenset("it that was were so yes and of in right correct".split())
_CLAUSE_END = re.compile(r"[,;]\s|\s[-–]\s|—|\bbecause\b")


def _words(text: str, language: str | None) -> list[str]:
    """The words of ``text`` as spoken (``3`` is ``three``), in English without articles."""
    words = normalize_text(text, language)
    return [word for word in words if word not in _ARTICLES] if primary_language(language) == "en" else words


def _without(words: list[str], part: list[str]) -> list[str] | None:
    """``words`` without the first run equal to ``part``; ``None`` when they do not have it."""
    size = len(part)
    return next((words[:i] + words[i + size:] for i in range(len(words) - size + 1) if words[i:i + size] == part), None)


def _answers_with(sentence: str, option: list[str], asked: set[str]) -> bool:
    """Whether the first clause of an English ``sentence`` gives ``option`` as the answer: it has no
    other words than the question's (stems ``asked``) and fillers, so a comparison is none."""
    rest = _without(_words(_CLAUSE_END.split(sentence)[0], None), option)
    return bool(rest) and plain(sentence) and not _ANSWERING.isdisjoint(rest) and all(
        word in _FILLERS or content_stems([word]) and content_stems([word])[0] in asked for word in rest)


def said_option(line: str, question: str, options: Sequence[str], right: int, language: str | None = None) -> int | None:
    """The index of the option other than ``right`` that the answer ``line`` clearly gives, or ``None``.
    The texts are without inline marks."""
    english = primary_language(language) == "en"
    if english and not any(_LETTER_IN_OPTION.search(option) for option in options):
        letter = _ANSWER_LETTER.search(line) or _LETTER_FIRST.match(line)
        said = ascii_uppercase.index(letter[1]) if letter else len(options)
        if said < len(options):
            return said if said != right else None
    line_words, spoken = _words(line, language), [_words(option, language) for option in options]
    named = [index for index, option in enumerate(spoken) if _without(line_words, option) is not None]
    if len(named) != 1 or not spoken[right] or set(spoken[named[0]]) <= set(spoken[right]):
        return None
    option = spoken[named[0]]
    only_right = set(content_stems(spoken[right], language)) - set(content_stems(option, language))
    if only_right & set(content_stems([*line_words, *words_of(line)], language)):   # words_of: "Venus's" is "Venus"
        return None
    sentences = [line[start:end] for start, end in language_rules(language).sentence_places(line)]
    if _words(sentences[0], language) == option and not re.search(r"[?？؟]\W*$", sentences[0]):
        return named[0]
    asked = set(content_stems(_words(question, language), language))
    if english and content_stems(option) and any(_answers_with(sentence, option, asked) for sentence in sentences):
        return named[0]
    return None


def quiz_issues(project: Project, scene_id: str) -> list[ScienceIssue]:
    """The ``quiz_answer`` finding of scene ``scene_id``, if any."""
    spec = project.scene(scene_id)
    if spec.type != "quiz":
        return []
    from vidgen.scenes.quiz import Quiz, answer_beat   # loads Manim

    params, beat_id = _params(spec), answer_beat(spec)
    if beat_id is None or not isinstance(params, Quiz.Params):
        return []
    line = next(beat.text for beat in spec.beats if beat.id == beat_id)
    options, right = [plain_text(option).strip() for option in params.options], params.answer_index()
    said = said_option(line, plain_text(params.question), options, right, project.config.language)
    if said is None:
        return []
    wrong_name, right_name = (f"option{i + 1} ({ascii_uppercase[i]}, \"{options[i]}\")" for i in (said, right))
    return [ScienceIssue("quiz_answer", beat_id, f"the answer line gives {wrong_name}, but answer: is {right_name}; correct the line or answer:")]


@rule("quiz_answer", scope="scene")
def quiz_answer(ctx: SceneContext, settings: Any) -> Iterator[Issue]:
    """A quiz whose answer line gives another option than its ``answer:``."""
    yield from _issues(ctx, "quiz_answer")


__all__ = ["quiz_issues", "said_option"]
