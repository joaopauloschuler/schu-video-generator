"""``text_card``: one centered line (or paragraph) of text for the whole scene, whole or sentence by
sentence, whose key words may change colour as the voice says them."""

from collections.abc import Sequence
from itertools import count
from typing import Any, Literal

import numpy as np

from vidgen.api import *

from .actions import OPACITY, Repaint, dim_to, keep_when_undone
from .marked_words import MarkedWords, marked_spans

#: Seconds the text, or a sentence of it, takes to fade in.
FADE_IN = 0.8


class CardWords(MarkedWords):
    """Key words: ``{text, color?, occurrence?}`` or just the words."""

    color: ThemeColor | None = None
    """Color they turn (default: highlight; accent on a card in the highlight color)."""


def _fully_shown(target: Target, part: Mobject, dimmed: float = 0.0) -> Repaint:
    """``part`` of ``target`` at its full opacity, its colours kept; what is fainter than the factor
    ``dimmed`` of it (a ``dim`` action still holds it) stays."""

    def paint(m: VMobject, fill: np.ndarray, stroke: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        full_fill, full_stroke = target.rest_opacity(m)
        if fill[:, 3].max(initial=0.0) >= dimmed * full_fill - 1e-6:
            fill[:, 3], stroke[:, 3] = full_fill, full_stroke
        return fill, stroke

    return Repaint(part, paint)


@scene("text_card")
class TextCard(NarratedScene):
    """Fades in ``text`` (wrapped to fit the frame) and keeps it on screen while the beats are
    narrated; no fade-out at the end. The words of ``highlight`` change colour when the voice says
    them. With ``build: sentences`` one sentence appears per beat, each in its final place, and the
    ones before it dim; a closing step brings them all back.

    Silent scenes (no beats, ``duration`` set) are held for their duration.

    Action targets: ``text``, ``sentence<N>`` (with ``build: sentences``) and ``mark<N>`` (the Nth of
    ``highlight``).
    """

    takes_reveals = False   # its sentences follow the beats by themselves
    target_patterns = ("text", "sentence<N>", "mark<N>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``text``, ``sentence<N>`` with ``build: sentences``, ``mark<N>`` per entry of ``highlight``."""
        sentences = [f"sentence{i}" for i in range(1, len(params.sentence_spans()) + 1)]
        return ["text", *sentences, *(f"mark{i}" for i in range(1, len(params.highlight) + 1))]

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per sentence and the closing one, with several sentences to build."""
        sentences = params.sentence_spans()
        if len(sentences) < 2:
            return []
        return [*(RevealStep(f"sentence{i}") for i in range(1, len(sentences) + 1)), RevealStep("text", closing=True)]

    inline_marks = ("text", "highlight")

    class Params(SceneParams):
        text: TranslatableWords = Field(min_length=1)
        """The text, wrapped to fit the frame; $formula$, `code` and **bold** are drawn."""
        size: ThemeSize = "title"
        """Text size."""
        color: ThemeColor = "text"
        """Text color."""
        highlight: list[CardWords] = Field(default_factory=list, max_length=12)
        """Key words that change color when the voice says them (at most 12): the words exactly as in the text, or {text, color?, occurrence?}. Words it never says have their color from the start."""
        build: Literal["all", "sentences"] = "all"
        """all: the whole text at once; sentences: one sentence per beat, each in its final place, the ones before it dimmed."""

        @model_validator(mode="after")
        def _marks_are_in_the_text(self) -> SceneParams:
            self.mark_spans()
            return self

        def mark_spans(self) -> list[tuple[int, int]]:
            """``(start, end)`` of each entry of ``highlight`` in the text as drawn."""
            words = [mark.model_copy(update={"text": plain_text(mark.text)}) for mark in self.highlight]
            return marked_spans(plain_text(self.text), words)

        def sentence_spans(self) -> list[tuple[int, int]]:
            """``(start, end)`` of each sentence in the text as drawn; none with ``build: all``."""
            if self.build == "all":
                return []
            try:
                language = current_project().config.language
            except VidgenError:   # params checked without a project
                language = None
            return language_rules(language).sentence_places(normalize_text(prose_text(plain_text(self.text, masked=True))))

    #: Opacity (a factor) of the sentences before the newest.
    dimmed_opacity = 0.5
    #: The ids of the glyphs that are transparent until their sentence appears: the text is on
    #: screen as one block from the start, so that nothing moves.
    _waiting: frozenset[int] = frozenset()

    def construct(self) -> None:
        p = self.params
        width, height = self.safe_width * (1.0 if self.is_portrait else 0.86), self.safe_height * 0.8
        sentence_spans, mark_spans = p.sentence_spans(), p.mark_spans()
        glyphs: list[VGroup] = []
        if sentence_spans or mark_spans:
            card, _, glyphs = fit_marked_text(p.text, [*sentence_spans, *mark_spans], width, height, size=p.size, color=p.color, glyphs=True, rich=True)
        else:
            card = fit_text(p.text, width, height, size=p.size, color=p.color, rich=True)
        card.move_to(self.safe_area.center)   # not the frame's: reserved room (a host, captions) moves it
        sentences, marks = glyphs[: len(sentence_spans)], glyphs[len(sentence_spans) :]
        sentence_of_mark = [next((k for k, (_, last) in enumerate(sentence_spans) if end <= last), 0) for _, end in mark_spans]
        self._turn_when_said(marks, sentence_of_mark, len(sentences))
        if len(sentences) > 1:
            self._build_sentences(card, sentences, marks, sentence_of_mark)
            return
        if not self.beats:
            self.play(FadeIn(card), run_time=min(FADE_IN, self.spec.duration or FADE_IN))
            return
        text = self.target("text", card)
        for name, group in [*((f"sentence{i}", s) for i, s in enumerate(sentences, start=1)), *((f"mark{i}", m) for i, m in enumerate(marks, start=1))]:
            self.target(name, group, entrance=lambda: self.entrance(text))
        for i, (_, d) in enumerate(self.narrate_all()):
            entrance = self.entrance(text) if i == 0 else []
            if entrance:
                self.play(*entrance, run_time=min(FADE_IN, d))

    # ----- key words ------------------------------------------------------------------------------

    def _turn_when_said(self, marks: Sequence[VGroup], sentence_of_mark: Sequence[int], n_sentences: int) -> None:
        """Schedule a ``highlight`` action for each of the ``marks`` when the voice says it; those it never says
        get their colour now."""
        if not marks:
            return
        p = self.params
        shown = self._sentence_starts(n_sentences)
        default = "accent" if self.theme.color(p.color) == self.theme.color("highlight") else "highlight"
        actions: dict[str, list[ActionConfig]] = {}
        last_saying: dict[str, tuple[int, float]] = {}
        for i, (words, glyphs, sentence) in enumerate(zip(p.highlight, marks, sentence_of_mark), start=1):
            color = words.color or default
            first_beat, begun = shown.get(sentence, (len(self.beats), 0.0))   # a cut may leave its beat out
            key = " ".join(plain_text(words.text).split()).casefold()
            saying = self._next_saying(plain_text(words.text), first_beat, last_saying.get(key))
            if saying is None:
                glyphs.set_color(self.theme.color(color))
                continue
            last_saying[key] = saying
            beat = self.beats[saying[0]]
            at = min(saying[1] / self.beat_window(beat).body, 0.999)
            if saying[0] == first_beat:
                at = max(at, begun)
            actions.setdefault(beat.id, []).append(ActionConfig(action="highlight", target=f"mark{i}", at=at, color=color))
        self._add_beat_actions(actions)

    def _next_saying(self, words: str, first_beat: int, last: tuple[int, float] | None = None) -> tuple[int, float] | None:
        """The beat (its place) and the seconds into it where the voice says ``words`` the first time from
        ``first_beat`` on, and after the ``last`` saying; ``None``: never."""
        places = {beat.id: k for k, beat in enumerate(self.beats)}
        lines = [(beat.id, self.beat_duration(beat)) for beat in self.beats[first_beat:]]
        for occurrence in count(1):
            try:
                beat_id, seconds = locate_word_anchor(self.project, self.spec.id, WordAnchor(tuple(words.split()), occurrence), lines)
            except ValueError:
                return None
            if last is None or (places[beat_id], seconds) > last:
                return places[beat_id], seconds

    def _sentence_starts(self, n_sentences: int) -> dict[int, tuple[int, float]]:
        """The beat in which each sentence appears and a fraction of it by which its fade-in has begun."""
        if n_sentences < 2:
            return {0: (0, 0.0)}
        starts: dict[int, tuple[int, float]] = {}
        for beat, steps in enumerate(self.step_plan(n_sentences + 1, closing=1)):
            starts.update({step: (beat, 0.0) for step in steps.settled})
            starts.update({step: (beat, (slot + 0.1) / len(steps.own)) for slot, step in enumerate(steps.own)})
        return starts

    # ----- sentence by sentence ---------------------------------------------------------------------

    def _build_sentences(self, card: Mobject, sentences: Sequence[VGroup], marks: Sequence[VGroup], sentence_of_mark: Sequence[int]) -> None:
        """Narrate the scene, showing the next of the ``sentences`` of ``card`` in each beat."""
        targets: list[Target] = []

        def enter(k: int) -> list[Animation]:
            # not a sentence that fades in together with this one (a very short beat): it is still transparent
            before = [(t, part) for t in targets[:k] for part in self.on_screen_parts(t) if part.get_fill_opacity() > 0]
            hidden = self._waiting & {id(glyph) for glyph in sentences[k]}   # none: a beat action showed it early
            self._waiting -= hidden
            shown = [_fully_shown(targets[k], part) for part in self.on_screen_parts(targets[k])] if hidden else []
            return shown + [dim_to(t, part, self.dimmed_opacity) for t, part in before]

        def close() -> list[Animation]:
            dimmed = [t for t in targets if t.scene_dim is not None]
            for t in dimmed:
                t.scene_dim = None
                t.scene_dimmed_parts.clear()
            shown = [_fully_shown(t, part, self.dimmed_opacity) for t in dimmed for part in self.on_screen_parts(t)]
            for change in shown:
                keep_when_undone(self, change, OPACITY)
            return shown

        self.target("text", card, entrance=lambda: [a for t in targets for a in self.entrance(t)])
        targets += [self.target(f"sentence{k + 1}", s, entrance=lambda k=k: enter(k)) for k, s in enumerate(sentences)]
        for i, (mark, k) in enumerate(zip(marks, sentence_of_mark), start=1):
            self.target(f"mark{i}", mark, entrance=lambda k=k: self.entrance(targets[k]))
        self._waiting = frozenset(id(glyph) for s in sentences for glyph in s)
        for s in sentences:
            s.set_opacity(0)
        self.add(card)
        self.reveal([*(lambda k=k: enter(k) for k in range(len(targets))), close], cap=FADE_IN, closing=1)

    def on_screen_parts(self, target: Target | Mobject) -> list[Mobject]:
        """As for every scene, but only the glyphs of the sentences that have appeared: undoing an
        action on the others would make them transparent again."""
        shown: list[Mobject] = []
        for part in super().on_screen_parts(target):
            glyphs = part.family_members_with_points() if self._waiting else []
            appeared = [glyph for glyph in glyphs if id(glyph) not in self._waiting]
            shown += [part] if len(appeared) == len(glyphs) else appeared
        return shown

    def _claim_carried(self, target: Target) -> Animation | None:
        """A carried copy cross-fades with a sentence: its glyphs are part of the text on screen, so
        the copy cannot become them."""
        return None if self._waiting else super()._claim_carried(target)
