"""The ``quiz`` scene's lint rule: ``quiz_answer``, an answer line that gives another option than
``answer:`` (the narration says "Mercury", the card of Venus turns green).

It reads the beat that gives the answer and reports only what is clearly said: the letter of a wrong
option ("The answer is A."), a first sentence that is only a wrong option ("Mercury."), or, in
English, a clause that answers the question with one ("The hottest planet is Mercury"). A line that
also mentions the right option is left alone, unless the letter is wrong.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from string import ascii_uppercase
from typing import TYPE_CHECKING, Any

from vidgen.cellworld.accuracy import NEGATION, plain
from vidgen.inline_marks import plain_text
from vidgen.languages import language_rules, primary_language
from vidgen.lint.narration_rule import content_stems, words_of
from vidgen.lint.rules import Issue, SceneContext, rule
from vidgen.lint.science_rule import ScienceIssue, _issues, _params
from vidgen.textnorm import normalize_text

if TYPE_CHECKING:
    from vidgen.project import Project

#: "The answer is B.", "So the right answer is: option B, ...", "It's B, ..." at the start of a sentence.
_ANSWER_LETTER = re.compile(
    r"(?:^|[.!?…]\s+)(?:(?:so|and|yes),?\s+)?(?:(?:the\s+)?(?:(?:right|correct)\s+)?answer(?:\s+(?:is|was)\b[\s:.…]*|:\s*)|it(?:['’]s|\s+is)\s+)"
    r"(?:option\s+)?[\"“(]?(?-i:([A-D]))(?=[\"”)]?(?:\s*(?:[.!:;—]|,(?![^.!]*\?)|$)|\s+(?:[-–]\s|because\b)))", re.IGNORECASE)
#: A line that starts with "B." or "Option B!"; not "C. elegans".
_LETTER_FIRST = re.compile(r"\s*(?:[Oo]ption\s+)?([A-D])[.!](?=\s+[^a-z\s]|\s*$)")
#: A letter that is a word of an option ("Vitamin C", "C++"): a spoken "C" may then mean that; not the article in "A whale".
_LETTER_IN_OPTION = re.compile(r"\b(?:[B-D]|A(?!\s+[a-z]))\b")
_ARTICLES = frozenset({"a", "an", "the"})
#: Words (as :func:`~vidgen.textnorm.normalize_text` writes them) of a clause that gives an answer, and others it may have.
_ANSWERING = frozenset("is its are thats has have answer".split())
_FILLERS = _ANSWERING | frozenset("it was were so yes and of in right correct".split())
_LEAD = re.compile(r"\W*(?:so|and|yes),?\s+", re.IGNORECASE)
_CLAUSE_END = re.compile(r"[,;]\s|(?<!answer)(?<!\bis):\s|\s[-–]\s|—|\bbecause\b")
#: "B, yeast": the letter before the option's text.
_LETTER_BEFORE_TEXT = re.compile(r"\s*(?:[Oo]ption\s+)?[A-D][,:]\s+")
#: Words of an option that stands for the others: a line may then name one of them ("The whale is a mammal. So is the bat.").
_OTHERS = frozenset("all both none neither either".split())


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
    rest = _without(_words(_CLAUSE_END.split(_LEAD.sub("", sentence, count=1))[0], None), option)
    if not rest or not plain(re.sub(r"\bno\b", "", sentence, count=1, flags=re.IGNORECASE) if option == ["no"] else sentence):
        return False
    if "answer" not in rest and not content_stems(option):   # "It has one half in the dark", "It is no surprise"
        return False
    whole_question = bool(asked) and asked <= set(content_stems(rest))   # "Yeast makes dough rise"
    return (whole_question or not _ANSWERING.isdisjoint(rest)) and all(
        word in _FILLERS or asked.intersection(content_stems([word])) for word in rest)


def said_option(line: str, question: str, options: Sequence[str], right: int, language: str | None = None) -> int | None:
    """The index of the option other than ``right`` that the answer ``line`` clearly gives, or ``None``.
    The texts are without inline marks."""
    english = primary_language(language) == "en"
    if english and not any(_LETTER_IN_OPTION.search(option) for option in options):
        first = _LETTER_FIRST.match(line)
        letters = [ascii_uppercase.index(letter) for letter in ([first[1]] if first else _ANSWER_LETTER.findall(line))]
        if letters and letters[0] < len(options):
            return None if right in letters else letters[0]
    line_words, spoken = _words(line, language), [_words(option, language) for option in options]
    if not spoken[right] or english and not _OTHERS.isdisjoint(spoken[right]):
        return None
    named = [index for index, option in enumerate(spoken) if index != right and _without(line_words, option) is not None]
    if not english and len(named) > 1:
        return None
    sentences = [line[start:end] for start, end in language_rules(language).sentence_places(line)]
    # "Which is not a planet?": "Mercury is a planet" is then no answer
    asked = set() if NEGATION.search(question) else set(content_stems(_words(question, language), language))
    for index in named:
        option = spoken[index]
        if set(option) <= set(spoken[right]) or _without(_without(line_words, option) or [], spoken[right]) is not None:
            continue
        only_right = set(content_stems(spoken[right], language)) - set(content_stems(option, language))
        if only_right & set(content_stems([*line_words, *words_of(line)], language)):   # words_of: "Venus's" is "Venus"
            continue
        first_sentence = _LETTER_BEFORE_TEXT.sub("", sentences[0], count=1)
        if english and option in (["no"], ["false"]):   # "No, it is a mammal."
            first_sentence = first_sentence.split(",")[0]
        if _words(first_sentence, language) == option and not re.search(r"[?？؟]\W*$", first_sentence):
            return index
        if english and any(_answers_with(sentence, option, asked) for sentence in sentences):
            return index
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
