"""``quiz``: a question with two to four options, time to think, then the right answer."""

import json
import logging
import math
from collections.abc import Callable
from typing import Any, NamedTuple

import numpy as np

from vidgen.api import *
from vidgen.config import SceneConfig

from .actions import Repaint, dim_to
from .baselines import text_baseline

log = logging.getLogger("vidgen.scenes")

LETTERS = "ABCD"
#: Shortest silence (seconds) that gets a countdown.
MIN_COUNTDOWN = 1.0
#: Share of a width that text is measured for: measured lines may come out a few percent wider.
MEASURED_WIDTH = 0.96
#: Diameter of a badge (Manim units) per point of its letter's font size.
BADGE_PER_POINT = 0.027


def _measured(text: str, width: float, **font: Any) -> Any:
    """Size of ``text`` as :func:`_drawn` draws it in ``width`` (a ``TextMeasure``)."""
    return measure_text(text, width * MEASURED_WIDTH, rich=True, **font)


def _drawn(text: str, width: float, color: str, align: str = "center", **font: Any) -> Mobject:
    """``text`` in as many lines as :func:`_measured` counts for ``width``, evened out."""
    measured = _measured(text, width, balance=True, **font)
    if plain_text(text) == text:
        return fit_text("\n".join(measured.lines), width, color=color, align=align, **font)
    for share in (MEASURED_WIDTH, 1.0, 1.05, 1.1):   # its lines have no marks: broken again, in more room if that takes more lines
        drawn = fit_text(text, width * share, color=color, align=align, balance=True, rich=True, **font)
        if len(drawn) <= len(measured.lines):
            break
    return shrink_to_fit(drawn, width)


def answer_beat(spec: SceneConfig) -> str | None:
    """The id of the beat of a ``quiz`` scene that gives the answer: the last one of the full video;
    ``None`` when a cut leaves it out."""
    kept = range(len(spec.beats)) if spec.cut_places is None else spec.cut_places.kept
    return next((beat.id for beat, place in zip(spec.beats, kept) if place == spec.full_beats - 1), None)


class _Plan(NamedTuple):
    """A layout with the option cards in ``rows x cols`` (see ``Quiz._plan``): ``factor`` scales
    every requested text size, ``size`` is the options' font size at it, ``seen_size`` the size
    they end up at when a layout that does not fit is scaled down, ``lines`` the longest option's."""

    rows: int
    cols: int
    tiles: bool
    factor: float
    card_w: float
    card_h: float
    badge: float
    text_w: float
    text_h: float
    size: float
    seen_size: float
    lines: int
    fits: bool


class _Option(NamedTuple):
    """One option as drawn: its card (``VGroup(box, disc, letter, text)``), how the card looks as
    the right answer, and the check mark it then gets (not part of the card)."""

    card: VGroup
    right: VGroup
    check: Mobject


@scene("quiz")
class Quiz(NarratedScene):
    """The first beat shows the question, then the options, undecided; the beats between hold;
    the last beat gives the answer: the right card turns ``correct_color`` with a check mark, the
    others dim and the explanation appears. A ``pause`` of at least 1 s on the beat before the
    last is thinking time: a ring runs out and counts the seconds. Needs two beats or more.

    Action targets: ``question``, ``option<N>`` (1-based) and ``explanation``.
    """

    outro = 0.5
    beat_count = (2, None)
    # reveal_steps stays at its default: it does not know the number of beats, so a host would
    # point at the answer while the viewer still thinks
    takes_reveals = False   # the beats before the last are the question, the last the answer
    target_patterns = ("question", "option<N>", "explanation")
    inline_marks = ("question", "options", "explanation")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``question``, ``option<N>`` per option, then ``explanation`` (if any)."""
        names = ["question", *(f"option{i}" for i in range(1, len(params.options) + 1))]
        return names + (["explanation"] if params.explanation else [])

    @classmethod
    def check_beat_count(cls, n: int) -> str | None:
        """The base class's message with what the beats are for."""
        problem = super().check_beat_count(n)
        return None if problem is None else f"{problem}: the question in the first beat, the answer in the last"

    class Params(SceneParams):
        question: TranslatableWords = Field(min_length=1)
        """The question, on top; $formula$, `code` and **bold** are drawn."""
        options: list[TranslatableStr] = Field(min_length=2, max_length=4)
        """Two to four different answers to choose from, shown as cards A to D; $formula$, `code` and **bold** are drawn."""
        answer: int | TextRef
        """The right option: its number, from 1 (2 is option2, card B), or its exact text, marks included."""
        explanation: TranslatableWords = ""
        """Optional line under the options, shown with the answer: why it is right; $formula$, `code` and **bold** are drawn."""
        color: ThemeColor = "text"
        """Option text color."""
        question_color: ThemeColor = "text"
        """Question color."""
        badge_color: ThemeColor = "primary"
        """Color of the letter badges and of the cards' outlines."""
        correct_color: ThemeColor = "tertiary"
        """Color of the right card in the answer."""
        explanation_color: ThemeColor = "text"
        """Explanation color."""
        countdown_color: ThemeColor = "highlight"
        """Color of the countdown."""
        size: ThemeSize = "body"
        """Option text size, the same for all (all texts: up to 1.3x with room, reduced together when space is short)."""
        question_size: ThemeSize = "subtitle"
        """Question text size."""
        explanation_size: ThemeSize = "body"
        """Explanation text size."""

        @field_validator("options")
        @classmethod
        def _different_texts(cls, value: list[str]) -> list[str]:
            texts = [text.strip() for text in value]
            for i, text in enumerate(texts):
                if not text:
                    raise ValueError(f"option{i + 1} is empty")
                if text in texts[:i]:
                    raise ValueError(f"option{texts.index(text) + 1} and option{i + 1} are both {text!r}")
            return value

        @field_validator("answer", mode="before")
        @classmethod
        def _not_a_boolean(cls, value: Any) -> Any:
            if isinstance(value, bool):
                raise ValueError("true and false name no option; write its number (answer: 1) or its text in quotes")
            return value

        @model_validator(mode="after")
        def _answer_is_an_option(self) -> SceneParams:
            self.answer_index()
            return self

        def answer_index(self) -> int:
            """0-based index of the right option."""
            ref, n = self.answer, len(self.options)
            texts = [text.strip() for text in self.options]
            if isinstance(ref, int):
                same_text = next((i for i, text in enumerate(texts) if plain_text(text).strip() == str(ref) and i != ref - 1), None)
                if same_text is not None:
                    raise ValueError(f'answer: {ref} is also the text of option{same_text + 1}; write the text of the right option in quotes (answer: {json.dumps(texts[same_text], ensure_ascii=False)})')
                if not 1 <= ref <= n:
                    raise ValueError(f"answer: {ref} is out of range (1 to {n}: option1 is A)")
                return ref - 1
            text = ref.strip()
            if text in texts:
                return texts.index(text)
            marked = next((option for option in texts if plain_text(option).strip() == text), None)
            if marked is not None:
                raise ValueError(f"answer: {ref!r} is not the text of an option; write it with its marks: {json.dumps(marked, ensure_ascii=False)}")
            number = LETTERS.find(text.upper()) + 1 if len(text) == 1 else 0
            if not number and text.isdecimal():
                number = int(text)
            hint = f"; for option{number} write answer: {number}" if 1 <= number <= n else ""
            raise ValueError(f"answer: {ref!r} is not the text of an option{hint}")

    #: All texts grow together by up to this factor when there is room, and shrink together.
    growth = 1.3
    #: Space between question, options and the place under them, Manim units (it grows up to
    #: ``max_gap`` in a tall frame).
    gap = 0.35
    max_gap = 0.9
    #: Space between two cards, and inside a card between its edge and content.
    card_gap = 0.35
    pad = 0.3
    #: Widest card of a row, Manim units, so two short options do not fill a wide frame.
    max_card_width = 5.4
    #: Diameter of the countdown ring as a share of the frame's shorter side.
    ring_share = 0.19
    #: Opacity of the wrong options in the answer (as ``icon_grid``'s).
    dimmed_opacity = 0.55

    def construct(self) -> None:
        p = self.params
        thinking_beat = self._thinking_beat()
        question, options, explanation, place_under = self._layout(thinking_beat is not None)
        ask = self.target("question", question, entrance=lambda: [FadeIn(question, shift=DOWN * 0.15)])
        cards = [
            self.target(
                f"option{i}", option.card, outline=option.card[0], on_fill=[(option.card[2], option.card[1]), (option.card[3], option.card[0])],
                entrance=lambda card=option.card: [FadeIn(card, shift=UP * 0.2)],
            )
            for i, option in enumerate(options, start=1)
        ]
        why = self.target("explanation", explanation, entrance=lambda: [FadeIn(explanation, shift=UP * 0.15)]) if explanation is not None else None

        def show_options() -> list[Animation]:
            entrances = [a for card in cards for a in self.entrance(card)]
            return [LaggedStart(*entrances, lag_ratio=0.3)] if entrances else []

        opening = [lambda: self.entrance(ask), show_options]
        ring: Mobject | None = None
        for i, d in self.timeline():   # not reveal(): with three beats it would answer in the second
            begin = float(self.renderer.time)
            if self.beat_place(i) == 0:
                self.play_steps(d, opening)
            elif i == 0:   # a cut left the question's beat out
                self.settle_steps(opening)
            if i == thinking_beat:
                self.wait_seconds(begin + d - self.renderer.time)
                ring = self._countdown(begin + self.beat_window(i).window, place_under, why)
                self.add(ring)
            if self._answers(i):
                if ring is not None:
                    self.remove(ring.clear_updaters())
                self.wait_seconds(1 / config.frame_rate)   # actions that end here (until:) are undone first, not over the answer's colours
                steps: list[Callable[[], list[Animation]]] = [self._answer(cards, options, p.answer_index())]
                if why is not None:
                    steps.append(lambda: self.entrance(why))
                self.play_steps(max(begin + d - self.renderer.time, 1 / config.frame_rate), steps)
        self.finish()

    def _answers(self, index: int) -> bool:
        """Whether beat ``index`` gives the answer: the last beat of the full video (a cut may leave it out)."""
        return self.beat_place(index) == self.full_beats - 1

    def _thinking_beat(self) -> int | None:
        """The index of the beat that ends in thinking time: the one before the answer in the full
        video, with the answer right after it, when a written ``pause`` leaves at least
        :data:`MIN_COUNTDOWN` of it (nothing is left when the last beat overlaps it)."""
        for index, beat in enumerate(self.beats[:-1]):
            if self._answers(index + 1) and self.beat_place(index) == self.full_beats - 2:
                return index if beat.pause is not None and self.beat_window(beat).rest >= MIN_COUNTDOWN - 1e-9 else None
        return None

    # ----- layout --------------------------------------------------------------------------------

    def _layout(self, thinking: bool) -> tuple[Mobject, list[_Option], Mobject | None, Mobject]:
        """The question, the options, the explanation (if any) and the place under the options
        that the countdown (with ``thinking``) and then the explanation take, all placed: a block
        centred in the safe area whose parts keep their places for the whole scene."""
        p = self.params
        area = self.safe_area
        n = len(p.options)
        grid = ((n + 1) // 2, 2)
        shapes = [(n, 1, False)] if self.is_portrait else [(1, n, True), (*grid, False), (*grid, True), (n, 1, False)]
        plans = [self._plan(area, thinking, *shape) for shape in shapes]
        largest = max(plan.seen_size for plan in plans)
        # of the layouts with about the largest text, the one with the shortest options, then the larger text, then fewer rows
        plan = min((plan for plan in plans if plan.seen_size >= 0.85 * largest), key=lambda pl: (pl.lines, -round(pl.seen_size, 3), pl.rows))
        question = _drawn(p.question, area.width, p.question_color, **self._question_font(plan.factor))
        explanation = None
        if p.explanation:
            explanation = _drawn(p.explanation, self._explanation_width(area), p.explanation_color, **self._explanation_font(plan.factor))
        under = max(self._ring_size() if thinking else 0.0, explanation.height if explanation is not None else 0.0)
        options = [self._option(i, plan) for i in range(n)]
        cards_h = plan.rows * plan.card_h + (plan.rows - 1) * self.card_gap
        gaps = 2 if under else 1
        free = area.height - question.height - cards_h - under
        gap = max(min(free / (gaps + 2), self.max_gap), self.gap)
        total = question.height + cards_h + under + gaps * gap
        question.move_to(DOWN * question.height / 2)
        top = -question.height - gap
        for i, option in enumerate(options):
            row, col = divmod(i, plan.cols)
            in_row = min(plan.cols, n - row * plan.cols)
            x = (col - (in_row - 1) / 2) * (plan.card_w + self.card_gap)
            y = top - plan.card_h / 2 - row * (plan.card_h + self.card_gap)
            VGroup(option.card, option.right, option.check).shift(np.array([x, y, 0.0]))
        place_under = Rectangle(width=area.width, height=max(under, 1e-3)).move_to(DOWN * (total - under / 2))
        if explanation is not None:
            explanation.move_to(place_under)
        block = VGroup(question, *(part for option in options for part in option), *([explanation] if explanation is not None else []), place_under)
        if not plan.fits:
            log.warning("scene '%s': the quiz does not fit this frame at the readable size; shorten the question, the options or the explanation", self.spec.id)
            shrink_to_fit(block, area.width, area.height)
        block.move_to(area.center)
        return question, options, explanation, place_under

    def _ring_size(self) -> float:
        """Diameter of the countdown ring."""
        return min(self.frame_width, self.frame_height) * self.ring_share

    def _explanation_width(self, area: Region) -> float:
        return area.width if self.is_portrait else area.width * 0.85

    def _points(self, size: str | float, factor: float) -> float:
        """Font size ``factor`` x ``size``, not below the readable minimum (or ``size``, if that is smaller)."""
        wanted = float(self.theme.size(size))
        return max(wanted * factor, min(wanted, readable_size()))

    def _question_font(self, factor: float) -> dict[str, Any]:
        return {"size": self._points(self.params.question_size, factor), "weight": BOLD, "role": "heading"}

    def _explanation_font(self, factor: float) -> dict[str, Any]:
        return {"size": self._points(self.params.explanation_size, factor)}

    @staticmethod
    def _letter_size(size: float) -> float:
        """Font size of the badge letters beside option text of font ``size``."""
        return max(size * 0.85, readable_size() * 1.15)

    def _plan(self, area: Region, thinking: bool, rows: int, cols: int, tiles: bool) -> _Plan:
        """The layout with the cards in ``rows x cols`` at the largest factor (from :attr:`growth`
        down to the readable minimum) at which everything fits ``area``. The cards are ``tiles`` (the
        badge over the text) or bars (the badge left of the text, a place for the check mark right
        of it)."""
        p = self.params
        width = (area.width - (cols - 1) * self.card_gap) / cols
        card_w = min(width, self.max_card_width) if rows == 1 else width
        factor = self.growth
        while True:
            size = self._points(p.size, factor)
            badge = self._letter_size(size) * BADGE_PER_POINT
            text_w = card_w - 2 * self.pad - (0.0 if tiles else 2.6 * badge)
            texts = [_measured(text, text_w, size=size) for text in p.options]
            text_h = max(text.height for text in texts)
            card_h = 2 * self.pad + (badge * 1.3 + text_h if tiles else max(badge, text_h))
            around = [_measured(p.question, area.width, **self._question_font(factor))]
            under = self._ring_size() if thinking else 0.0
            if p.explanation:
                around.append(_measured(p.explanation, self._explanation_width(area), **self._explanation_font(factor)))
                under = max(under, around[-1].height)
            spare = area.height - around[0].height - under - (2 if under else 1) * self.gap - rows * card_h - (rows - 1) * self.card_gap
            fits = spare >= 0 and all(text.fits for text in (*texts, *around))
            smallest = all(self._points(s, factor) == self._points(s, 0.0) for s in (p.size, p.question_size, p.explanation_size))
            if fits or smallest:
                roomier = card_h + min(max(spare, 0.0) / 2 / rows, card_h * 0.2)
                scale = min(1.0, area.height / (area.height - spare), *(text_w * MEASURED_WIDTH / text.width for text in texts))
                lines = max(len(text.lines) for text in texts)
                return _Plan(rows, cols, tiles, factor, card_w, roomier, badge, text_w, text_h, size, size * scale, lines, fits)
            factor *= 0.96

    def _option(self, index: int, plan: _Plan) -> _Option:
        """Option ``index`` drawn around the origin by ``plan``."""
        p = self.params
        badge = plan.badge
        surface, accent, correct = (self.theme.color(c) for c in ("surface", p.badge_color, p.correct_color))
        box = RoundedRectangle(width=plan.card_w, height=plan.card_h, corner_radius=0.2)
        box.set_fill(surface, opacity=1).set_stroke(accent, width=4, opacity=0.5)
        disc = Circle(radius=badge / 2).set_fill(accent, opacity=1).set_stroke(accent, width=0)
        letter = self.text(LETTERS[index], size=self._letter_size(plan.size), color=text_color_on(accent), weight=NORMAL)
        text = _drawn(p.options[index], plan.text_w, p.color, "center" if plan.tiles else "left", size=plan.size)
        cap = self.text("H", size=plan.size).height
        # over a tile's text the check mark stands beside the badge, in what its half of the card leaves
        mark = min(badge, max(plan.card_w / 2 - badge / 2 - self.pad, badge * 0.4)) if plan.tiles else badge
        check = icon("check", height=mark, color=correct, stroke_width=3.5, theme=self.theme)
        if plan.tiles:
            top = (badge * 1.3 + plan.text_h) / 2   # badge and text centred in the card, the first lines on one height
            disc.shift(UP * (top - badge / 2))
            text.shift(np.array([-text.get_x(), top - badge * 1.3 - cap - text_baseline(text[0]), 0.0]))
            check.move_to(np.array([plan.card_w / 2 - self.pad * 0.6 - mark / 2, disc.get_y(), 0.0]))
        else:
            left = -plan.card_w / 2 + self.pad
            disc.shift(RIGHT * (left + badge / 2))
            middle = (text_baseline(text[0]) + cap + text_baseline(text[-1])) / 2
            text.shift(np.array([left + badge * 1.3 - text.get_left()[0], -middle, 0.0]))
            check.move_to(RIGHT * (-left - badge / 2))
        letter.move_to(disc)
        card = VGroup(box, disc, letter, text)
        right = card.copy()
        right[0].set_fill(mix_colors(correct, surface, 0.22)).set_stroke(correct, opacity=1)
        right[1].set_fill(correct).set_stroke(correct)
        right[2].set_color(text_color_on(correct))
        return _Option(card, right, check)

    # ----- countdown and answer --------------------------------------------------------------------

    def _countdown(self, end: float, place_under: Mobject, why: Target | None) -> VGroup:
        """A ring in ``place_under`` that runs out at scene time ``end``, with the whole seconds
        left in it: ``VGroup(track, arc, number)``, redrawn from the scene's clock; not
        drawn while an action has brought the explanation (``why``), which has the same place."""
        color = self.theme.color(self.params.countdown_color)
        size = self._ring_size()
        total = end - float(self.renderer.time)
        track = Circle(radius=size / 2 * 0.92).set_stroke(color, width=9, opacity=0.2)
        arc = track.copy().set_stroke(color, opacity=1)
        number = VMobject(stroke_width=0).set_fill(color, opacity=1)
        ring = VGroup(track, arc, number).move_to(place_under)
        outlines: dict[int, np.ndarray] = {}

        def outline(seconds: int) -> np.ndarray:
            if seconds not in outlines:
                drawn = shrink_to_fit(self.text(str(seconds), size=size * 40, weight=BOLD), size * 0.6, size * 0.6).move_to(track)
                outlines[seconds] = np.concatenate([glyph.points for glyph in drawn.family_members_with_points()])
            return outlines[seconds]

        def run_out(m: Mobject, dt: float) -> None:
            if why is not None and self.is_shown(why):
                m.set_opacity(0)
                return
            left = min(max(end - float(self.renderer.time), 0.0), total)
            angle = max(TAU * left / total, 0.01)   # never an arc without length
            arc.set_points(Arc(radius=track.width / 2, start_angle=PI / 2, angle=angle, arc_center=track.get_center()).points)
            # the time left may be a frame more than a whole pause; the number stays one mobject, as
            # manim draws the parts a wait started with
            number.set_points(outline(max(1, math.ceil(left - 1 / config.frame_rate - 1e-6))))

        run_out(ring, 0.0)
        ring.add_updater(run_out)
        return ring

    def _answer(self, cards: list[Target], options: list[_Option], right: int) -> Callable[[], list[Animation]]:
        """The answer step: the right card takes its :attr:`_Option.right` look, whatever an action
        made of it before, and gets its check mark; the others dim."""
        looks = {
            id(m): (look.fill_rgbas, look.stroke_rgbas)
            for m, look in zip(options[right].card.get_family(), options[right].right.get_family())
            if isinstance(m, VMobject)
        }

        def paint(m: VMobject, fill: np.ndarray, stroke: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            return looks.get(id(m), (fill, stroke))

        def build() -> list[Animation]:
            parts = self.on_screen_parts(cards[right])   # none: transformed away
            anims: list[Animation] = [Repaint(part, paint) for part in parts]
            if parts:
                anims.append(FadeIn(options[right].check, scale=0.4))
            return anims + [dim_to(t, part, self.dimmed_opacity) for t in cards if t is not cards[right] for part in self.on_screen_parts(t)]

        return build
