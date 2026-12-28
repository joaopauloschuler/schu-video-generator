"""``sequence``: who sends what to whom, in order: participants with lifelines, a message per step."""

import logging
from collections.abc import Callable
from typing import Any, Literal, NamedTuple

import numpy as np

from vidgen.api import *

from .actions import dim_to
from .diagram import _ARROW, _ID, _unknown, parse_edges
from .process import arrow_along

log = logging.getLogger("vidgen.scenes")

_FORMS = "write 'from -> to: text', 'from --> to: text' (a dashed reply) or 'from -> from: text' (to itself)"


def parse_message(text: str) -> dict[str, Any]:
    """The message a shorthand string means: ``"a -> b: text"``, ``"a --> b: text"`` (dashed) or
    ``"a -> a: text"``. The text is everything after the first ``:`` and may hold arrows."""
    ends, _, label = text.partition(":")
    try:
        edges = parse_edges(ends)
    except ValueError:
        raise ValueError(f"{text!r} is not a message; {_FORMS}") from None
    if len(edges) > 1:
        raise ValueError(f"{text!r} is a chain; write one message per arrow ('from -> to: text')")
    return {**edges[0], "label": label.strip()}


class SequenceParticipant(SceneParams):
    """A participant: ``{id, label?, icon?}`` (a plain string is its id and label)."""

    also_accepts = (str,)
    text_shorthand = {str: ("field", "id")}
    text_defaults = {"label": "id"}

    id: str
    """Name used by messages, highlight and targets (letters, digits, spaces, _ . -)."""
    label: TranslatableWords = ""
    """Text on the participant's box (default: the id; wrapped to fit)."""
    icon: IconName | None = None
    """Optional icon beside the label (above it where width is short)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        return {"id": data} if isinstance(data, str) else data

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        value = value.strip()
        if not _ID.match(value):
            raise ValueError(f"participant id {value!r}: use letters, digits, spaces, '_', '.' and '-' (no '->' or ':')")
        return value

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A plain string is also a participant (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "minLength": 1}, handler(core_schema)]}

    def text(self) -> str:
        """The label as shown."""
        return self.label or self.id


class SequenceMessage(SceneParams):
    """A message: ``{from, to, label?, style?}``, or the shorthand ``"a -> b: text"``."""

    also_accepts = (str,)
    text_shorthand = {str: ("after", ":")}

    source: str = Field(alias="from")
    """Id of the participant that sends it."""
    to: str
    """Id of the participant that receives it (the sender's own id: a message to itself)."""
    label: TranslatableWords = ""
    """What is sent, above the arrow."""
    style: Literal["solid", "dashed"] = "solid"
    """solid, or dashed (a reply)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        if isinstance(data, str):
            return parse_message(data)
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(key, str) and _ARROW.search(key):
                    written = f"{key}: {value if value is not None else ''}".strip()
                    raise ValueError(f'put the message in quotes: "{written}" (without them YAML reads the ":" as a mapping)')
        return data

    @field_validator("source", "to")
    @classmethod
    def _ends(cls, value: str) -> str:
        return value.strip()

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """The shorthand string is also a message (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "pattern": "->"}, handler(core_schema)]}


@scene("sequence")
class Sequence(NarratedScene):
    """Who sends what to whom, in order (a sequence diagram): 2-5 participants across the top,
    each with a lifeline, and 1-12 messages as arrows between the lifelines, from top to bottom.
    Step 1 shows the heading, the participants and message 1; each further step adds the next
    message (``reveal: all``: everything in step 1). ``highlight`` adds a last step that marks
    the listed targets and dims the rest.

    Action targets: ``heading``, ``participant:<id>`` (its box and lifeline) and ``message<N>``
    (1-based).
    """

    outro = 0.5
    target_patterns = ("heading", "participant:<id>", "message<N>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``heading`` (if any), ``participant:<id>`` per participant, ``message<N>`` per message."""
        return (["heading"] if params.heading else []) + params.part_names()

    class Params(SceneParams):
        participants: list[SequenceParticipant] = Field(min_length=2, max_length=5)
        """Who takes part, left to right: a name (id and label), or {id, label?, icon?} (2-5)."""
        messages: list[SequenceMessage] = Field(min_length=1, max_length=12)
        """The messages in order: 'a -> b: text', 'a --> b: text' (a dashed reply), 'a -> a: text' (to itself), or {from, to, label?, style?} (1-12)."""
        heading: TranslatableWords = ""
        """Optional heading above the participants."""
        reveal: Literal["per_beat", "all"] = "per_beat"
        """per_beat: one message per step; all: everything in step 1."""
        highlight: one_or_many(str) = Field(default_factory=list)
        """Targets to mark in a last step, message<N> and participant:<id>; the rest dims."""
        participant_color: ThemeColor = "primary"
        """Participant outlines, tint and icons."""
        label_color: ThemeColor = "text"
        """Participant labels."""
        lifeline_color: ThemeColor = "dim"
        """The vertical line under each participant."""
        arrow_color: ThemeColor = "primary"
        """Message arrows."""
        message_color: ThemeColor = "text"
        """Message texts."""
        heading_color: ThemeColor = "text"
        """Heading colour."""
        highlight_color: ThemeColor = "highlight"
        """Outlines and arrows of the highlighted targets."""
        size: ThemeSize = "body"
        """Participant label size (up to 1.3x larger when there is room; reduced together with the messages, not below the readable minimum, when space is short)."""
        message_size: ThemeSize = "caption"
        """Message text size."""
        heading_size: ThemeSize = "heading"
        """Heading size."""

        @model_validator(mode="after")
        def _references(self) -> SceneParams:
            ids = [p.id for p in self.participants]
            for i, participant_id in enumerate(ids):
                if participant_id in ids[:i]:
                    raise ValueError(f"participants[{i}]: id {participant_id!r} is used twice")
            for i, message in enumerate(self.messages):
                for end in (message.source, message.to):
                    if end not in ids:
                        raise ValueError(f"messages[{i}] ({message.source} -> {message.to}): {_unknown('participant', end, ids)}")
            names = self.part_names()
            for name in self.highlight:
                if name not in names:
                    raise ValueError(f"highlight: {_unknown('target', name, names)}")
            return self

        def part_names(self) -> list[str]:
            """The target names ``highlight`` may use: ``participant:<id>`` and ``message<N>``."""
            return [f"participant:{p.id}" for p in self.participants] + [f"message{i}" for i in range(1, len(self.messages) + 1)]

    #: In a vertical frame the heading grows by this factor (as in ``bullets``).
    portrait_growth = 1.3
    #: Text grows up to this factor over the requested sizes when there is room.
    growth = 1.3
    #: Participants on two alternating levels must keep text this much larger than on one level.
    stagger_bias = 1.25
    #: Widest participant box (Manim units at the body size of 32 points; scaled with the size).
    max_box_width = 3.6
    #: Farthest two neighbouring lifelines stand apart (Manim units).
    max_pitch = 6.0
    #: Narrowest wrap width of a message text (Manim units at 24 points), used before it may take
    #: the whole width of the frame.
    message_wrap = 3.6
    #: Free height between an arrow and the next message text (Manim units at 24 points): at least,
    #: at least while text is larger than requested, and at most.
    row_gaps = (0.16, 0.4, 1.3)
    #: Between a message's text and its arrow, and the height of a loop (same unit).
    text_gap = 0.13
    loop_height = 0.34
    #: Opacity of a box's tint and of the dimmed rest (as ``diagram``).
    fill_opacity = 0.1
    dimmed_opacity = 0.55
    #: Line widths (Manim stroke widths).
    box_stroke = 3.0
    lifeline_stroke = 2.0

    # ----- layout ----------------------------------------------------------------------------

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        heading = None
        if p.heading:
            header = self.region("header")
            size = float(self.theme.size(p.heading_size)) * (self.portrait_growth if self.is_portrait else 1.0)
            heading = fit_text(p.heading, header.width, header.height, size=size, color=p.heading_color, weight=BOLD, role="heading")
            place(heading, header, fit="none", align="center")
            body = body.below(heading, gap=0.4)
        plan = self._choose(body)
        if not plan.readable:
            log.warning(
                "scene '%s': the sequence's %d messages do not fit this frame at the readable size; "
                "split it into two scenes (or shorten the labels)", self.spec.id, len(p.messages),
            )
        self.plan = plan
        self._steps(heading, self._draw(body, plan))

    def _choose(self, body: Region) -> "_Plan":
        """The plan with the largest text: participants on one level, or on two alternating
        levels (wider boxes) when that keeps the text clearly larger; icons beside the labels, or
        above them when that keeps it larger."""
        p = self.params
        best: tuple[float, ...] | None = None
        chosen = None
        for staggered in (False, True) if len(p.participants) > 2 else (False,):
            for icon_above in (False, True) if any(q.icon for q in p.participants) else (False,):
                plan = self._fit(body, staggered, icon_above)
                kept = min(plan.factor, 1.0)
                key = (round(kept / self.stagger_bias, 3), round(kept, 3)) if staggered else (round(kept, 3), round(plan.factor, 3))
                if best is None or key > best:
                    best, chosen = key, plan
        assert chosen is not None
        return chosen

    def _fit(self, body: Region, staggered: bool, icon_above: bool) -> "_Plan":
        """The plan at the largest common size factor at which everything fits ``body``. Each size
        stops at the readable size; if that is still too large, all sizes and spaces shrink on
        together (the whole drawing is scaled down) and the plan is not ``readable``."""
        p = self.params
        base = [float(self.theme.size(p.size)), float(self.theme.size(p.message_size))]
        floor = readable_size()
        lowest = min(1.0, *(floor / size for size in base))
        factor = self.growth
        while True:
            kept = max(factor, lowest)
            sizes = [max(min(size, floor), size * kept) * factor / kept for size in base]
            plan = self._plan(body, (sizes[0], sizes[1]), factor, staggered, icon_above)
            if plan is not None:
                return plan._replace(readable=factor >= lowest - 1e-9)
            step = factor * 0.94
            factor = 1.0 if factor > 1.0 > step else lowest if factor > lowest > step else step

    def _plan(self, body: Region, sizes: tuple[float, float], factor: float, staggered: bool, icon_above: bool) -> "_Plan | None":
        """The layout at ``sizes`` (participant labels, messages), or ``None`` when it does not
        fit: message texts wrap near their arrow's length, or up to the body's width when only
        that saves enough height."""
        p = self.params
        n = len(p.participants)
        u, v = sizes[0] / 32, sizes[1] / 24
        # boxes: one level, or two (a box then has the room up to its neighbours' lifelines)
        gap = 0.24 * u
        widest = (2 * body.width - (n - 1) * gap) / (n + 1) if staggered else (body.width - (n - 1) * gap) / n
        pad_x, pad_y = 0.2 * u, 0.17 * u
        for limit in (min(widest, self.max_box_width * u), widest):   # the widest only for a long word
            inner = limit - 2 * pad_x
            contents = [self._box_content(q, inner, sizes[0], icon_above) for q in p.participants]
            if all(c[2] for c in contents):
                break
        else:
            return None
        box_width = max(1.3 * u, max(c[0] for c in contents) + 2 * pad_x)
        box_height = max(c[1] for c in contents) + 2 * pad_y
        if box_width > widest + 1e-6:
            return None
        pitch = min((body.width - box_width) / (n - 1), self.max_pitch)
        xs = [(i - (n - 1) / 2) * pitch for i in range(n)]
        drop = box_height + gap if staggered else 0.0
        head = box_height + drop
        tail = 0.22 * v
        for wrap in (self.message_wrap * v, body.width):
            rows = self._rows(xs, max(wrap, 0.0), body.width, sizes[1])
            if rows is None:
                continue
            fixed = head + tail + sum(row.height for row in rows)
            row_gap = min((body.height - fixed) / len(rows), self.row_gaps[2] * v)
            if row_gap < self.row_gaps[1 if factor > 1.0 else 0] * v:
                continue
            total = fixed + row_gap * len(rows)
            top = total / 2
            y = top - head
            placed = []
            for row in rows:
                y -= row_gap + row.height
                placed.append(row._replace(y=y))
            boxes = [(x, top - box_height / 2 - (drop if i % 2 else 0.0)) for i, x in enumerate(xs)]
            return _Plan(sizes, factor, True, icon_above, inner, (box_width, box_height), boxes, -total / 2, placed)
        return None

    def _box_content(self, participant: SequenceParticipant, width: float, size: float, icon_above: bool) -> tuple[float, float, bool]:
        """Width and height of a participant's label (and icon) wrapped to ``width``, and whether
        every word fits."""
        u = size / 32
        side = self._icon_side(size) if participant.icon else 0.0
        beside = side + 0.14 * u if side and not icon_above else 0.0
        m = measure_text(participant.text(), max(width - beside, 0.1) * 0.97, size=size, weight=BOLD, balance=True)
        if side and icon_above:
            return max(m.width, side), m.height + side + 0.12 * u, m.fits
        return m.width + beside, max(m.height, side), m.fits

    @staticmethod
    def _icon_side(size: float) -> float:
        return 0.55 * size / 32

    def _rows(self, xs: list[float], wrap: float, width: float, size: float) -> "list[_Row] | None":
        """Every message's text box and arrow, with its height (``y`` still 0), or ``None`` when a
        word is wider than the body. A text stands over the middle of its arrow, moved in where
        it would leave the body; a message to itself loops to the right, at the last participant
        to the left."""
        p = self.params
        v = size / 24
        columns = {q.id: x for q, x in zip(p.participants, xs)}
        rows = []
        for message in p.messages:
            start, end = columns[message.source], columns[message.to]
            to_self = message.source == message.to
            side = -1.0 if start == xs[-1] else 1.0
            loop = (0.6 * v, self.loop_height * v) if to_self else (0.0, 0.0)
            text_width, text_height, center = 0.0, 0.0, 0.0
            if message.label:
                limit = min(max(abs(end - start) - 0.4 * v, wrap), width)
                m = measure_text(message.label, (limit - 0.2 * v) * 0.97, size=size, balance=True)
                if not m.fits:
                    return None
                text_width, text_height = m.width + 0.2 * v, m.height
                center = start + side * (text_width / 2 + 0.05 * v) if to_self else (start + end) / 2
                room = max((width - text_width) / 2, 0.0)
                center = float(np.clip(center, -room, room))
            height = loop[1] + (text_height + self.text_gap * v if message.label else 0.0)
            rows.append(_Row(start, end, side * loop[0], loop[1], center, text_width, height, 0.0))
        return rows

    # ----- drawing ---------------------------------------------------------------------------

    def _draw(self, body: Region, plan: "_Plan") -> "_Drawing":
        p = self.params
        participants = [self._participant(q, at, plan) for q, at in zip(p.participants, plan.boxes)]
        messages = [self._message(message, row, plan.sizes[1]) for message, row in zip(p.messages, plan.rows)]
        for mob in [*participants, *[m.group for m in messages], *[m.plate for m in messages if m.plate is not None]]:
            mob.shift(body.center)
        return _Drawing(participants, messages)

    def _participant(self, participant: SequenceParticipant, at: tuple[float, float], plan: "_Plan") -> VGroup:
        """``VGroup(box, lifeline, icon?, label)`` with the box centred on ``at``."""
        p = self.params
        size = plan.sizes[0]
        u = size / 32
        width, height = plan.box
        color = self.theme.color(p.participant_color)
        box = RoundedRectangle(width=width, height=height, corner_radius=min(0.16 * u, height / 3)).move_to(np.array([*at, 0.0]))
        box.set_fill(color, opacity=self.fill_opacity).set_stroke(color, width=self.box_stroke)
        lifeline = Line(box.get_bottom(), np.array([at[0], plan.bottom, 0.0]))
        lifeline.set_stroke(self.theme.color(p.lifeline_color), width=self.lifeline_stroke, opacity=0.7).set_z_index(-2)
        side = self._icon_side(size)
        beside = participant.icon is not None and not plan.icon_above
        width = (plan.inner - (side + 0.14 * u if beside else 0.0)) * 0.97   # wrapped as _box_content measured it
        label = fit_text(participant.text(), width, size=size, color=p.label_color, weight=BOLD, balance=True)
        parts: list[Mobject] = [label]
        if participant.icon:
            mark = icon(participant.icon, color=p.participant_color, height=side, theme=self.theme)
            mark.next_to(label, LEFT if beside else UP, buff=(0.14 if beside else 0.12) * u)
            parts = [mark, label]
        VGroup(*parts).move_to(box)
        for part in parts:
            part.set_z_index(1)
        return VGroup(box, lifeline, *parts)

    def _message(self, message: SequenceMessage, row: "_Row", size: float) -> "_MessageParts":
        """The arrow (``row.y`` is where its tip arrives) and the text with its plate."""
        p = self.params
        v = size / 24
        color = self.theme.color(p.arrow_color)
        start, end = np.array([row.start, row.y + row.loop_height, 0.0]), np.array([row.end, row.y, 0.0])
        out = RIGHT * row.loop_width
        points = [start, start + out, end + out, end] if row.loop_height else [start, end]
        line, tip = arrow_along(points, color, v)
        if message.style == "dashed":
            length = sum(float(np.linalg.norm(b - a)) for a, b in zip(points, points[1:]))
            line = DashedVMobject(line, num_dashes=max(3, int(length / (0.2 * v))), dashed_ratio=0.55).set_stroke(color, width=3)
        group = VGroup(line, tip).set_z_index(2)
        plate = None
        if message.label:
            text = fit_text(message.label, max(row.text_width - 0.2 * v, 0.1) * 1.06, size=size, color=p.message_color, balance=True)
            text.move_to(np.array([row.text_x, start[1] + self.text_gap * v, 0.0]), aligned_edge=DOWN).set_z_index(3)
            plate = RoundedRectangle(width=text.width + 0.16 * v, height=text.height + 0.1 * v, corner_radius=min(0.08 * v, text.height / 2))
            plate.set_fill(self.theme.background, opacity=1).set_stroke(width=0).move_to(text)
            plate.set_z_index(-1)   # over the lifelines only: a highlight's box around another message stays whole
            group.add(text)
        return _MessageParts(group, line, tip, plate)

    # ----- steps -----------------------------------------------------------------------------

    def _steps(self, heading: Mobject | None, d: "_Drawing") -> None:
        p = self.params
        self._drawing = d
        self._brought: tuple[float, set[str]] = (-1.0, set())
        top = self.target("heading", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)]) if heading is not None else None
        self._participants = {
            q.id: self.target(f"participant:{q.id}", mob, outline=mob[0], entrance=lambda mob=mob: self._participant_entrance(mob))
            for q, mob in zip(p.participants, d.participants)
        }
        self._messages = [self.target(f"message{i}", m.group, entrance=lambda m=m: self._message_entrance(m)) for i, m in enumerate(d.messages, start=1)]

        def step(messages: list[Target], first: bool) -> list[Animation]:
            lead = [a for t in ([top] if first and top is not None else []) for a in self.entrance(t)] + (self._missing_participants() if first else [])
            grown = [a for t in messages for a in self.entrance(t)]
            chain = [LaggedStart(*anims, lag_ratio=lag) for anims, lag in ((lead, 0.15), (grown, 0.4)) if anims]
            return [Succession(*chain)] if len(chain) > 1 else chain

        groups = [self._messages] if p.reveal == "all" else [[m] for m in self._messages]
        steps: list[Any] = [lambda group=group, first=i == 0: step(group, first) for i, group in enumerate(groups)]
        if p.highlight:
            steps.append(self._focus)
        self.reveal(steps, fraction=0.75, cap=1.6, closing=1 if p.highlight else 0)
        self.finish()

    def entrance(self, target: Target | str) -> list[Animation]:
        """As the base class, but a target is brought once by the entrances built at the same moment
        (several messages in one ``reveal``, the first step): nothing is on screen until they play."""
        now = float(self.renderer.time)
        if self._brought[0] != now:
            self._brought = (now, set())
        brought = self._brought[1]
        anims: list[Animation] = []
        for found in self.find_targets(target) if isinstance(target, str) else [target]:
            if found.name not in brought:
                brought.add(found.name)
                carried = len(self._carried)
                anims += super().entrance(found)
                if found in self._messages and len(self._carried) < carried:   # moved in (carry:), not grown
                    plate = self._drawing.messages[self._messages.index(found)].plate
                    anims += self._missing_participants() + ([FadeIn(plate)] if plate is not None else [])
        return anims

    def _participant_entrance(self, parts: VGroup) -> list[Animation]:
        """A participant's box appears and its lifeline grows down."""
        box, lifeline, *content = parts
        return [AnimationGroup(FadeIn(VGroup(box, *content), shift=DOWN * 0.1), Create(lifeline))]

    def _missing_participants(self) -> list[Animation]:
        """The entrances of the participants not on screen."""
        return [a for target in self._participants.values() for a in self.entrance(target)]

    def _message_entrance(self, parts: "_MessageParts") -> list[Animation]:
        """The participants not on screen yet appear, then the arrow grows from the sender and its
        head and text appear."""
        rest = [FadeIn(m) for m in (parts.tip, parts.plate, *parts.group[2:]) if m is not None]
        grow = Succession(Create(parts.line, rate_func=linear), AnimationGroup(*rest))
        missing = self._missing_participants()
        return [Succession(LaggedStart(*missing, lag_ratio=0.15), grow)] if missing else [grow]

    def _focus(self) -> list[Animation]:
        """The highlight step: the listed targets turn ``highlight_color`` (outlines, icons,
        lines; texts keep their colour), everything else dims."""
        p = self.params
        color = self.theme.color(p.highlight_color)
        anims: list[Animation] = []
        for target in [*self._participants.values(), *self._messages]:
            if target.name not in p.highlight:
                anims += [dim_to(target, part, self.dimmed_opacity) for part in self.on_screen_parts(target)]
            elif self.is_shown(target):
                mob = target.mobject
                if target in self._messages:
                    anims += [mob[0].animate.set_stroke(color, width=4.5), mob[1].animate.set_fill(color).set_stroke(color)]
                else:
                    anims += [mob[0].animate.set_fill(color, opacity=self.fill_opacity * 1.6).set_stroke(color, width=self.box_stroke * 1.5), mob[1].animate.set_stroke(color)]
                    anims += [mark.animate.set_color(color) for mark in mob[2:-1]]
        return anims


class _Row(NamedTuple):
    """A message's place: its arrow from ``start`` to ``end`` (x), arriving at ``y`` (a message to
    itself goes out by ``loop_width`` and down by ``loop_height``), its text's middle and width
    (with the plate), and the height of text and arrow together."""

    start: float
    end: float
    loop_width: float
    loop_height: float
    text_x: float
    text_width: float
    height: float
    y: float


class _Plan(NamedTuple):
    """A planned layout, centred on the origin: text sizes (participants, messages), the boxes'
    size and centres, the lifelines' lower end and the messages' rows."""

    sizes: tuple[float, float]
    factor: float
    readable: bool
    icon_above: bool
    inner: float
    box: tuple[float, float]
    boxes: list[tuple[float, float]]
    bottom: float
    rows: list[_Row]


class _MessageParts(NamedTuple):
    """A message's mobjects: ``group`` = VGroup(line, tip, text?) (the target); the text's
    background ``plate`` is apart, so that highlights do not paint it."""

    group: VGroup
    line: VMobject
    tip: VMobject
    plate: VMobject | None


class _Drawing(NamedTuple):
    participants: list[VGroup]
    messages: list[_MessageParts]
