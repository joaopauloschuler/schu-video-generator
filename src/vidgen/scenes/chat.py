"""``chat``: a conversation in messages: a bubble per step, left or right by person; older messages move up."""

import logging
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Literal, NamedTuple

import numpy as np

from vidgen.api import *

from .actions import Repaint, dim_to
from .diagram import _ID, _unknown

log = logging.getLogger("vidgen.scenes")

Side = Literal["left", "right"]


def parse_message(text: str) -> dict[str, Any]:
    """The message ``"bank: text"`` means: everything after the first ``:`` is the text."""
    sender, colon, words = text.partition(":")
    if not colon or not sender.strip() or not words.strip():
        raise ValueError(f"{text!r} is not a message; write 'person: text'")
    return {"from": sender, "text": words.strip()}


class ChatPerson(SceneParams):
    """A person: ``{id, label?, icon?, side?}`` (a plain string is their id and label)."""

    also_accepts = (str,)
    text_shorthand = {str: ("field", "id")}
    text_defaults = {"label": "id"}

    id: str
    """Name used by the messages (letters, digits, spaces, _ . -)."""
    label: TranslatableWords = ""
    """Name shown above their messages (default: the id)."""
    icon: IconName | None = None
    """Optional icon beside the name."""
    side: Side | None = None
    """left or right (default: the first person left, the others right)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        return {"id": data} if isinstance(data, str) else data

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        value = value.strip()
        if not _ID.match(value):
            raise ValueError(f"person id {value!r}: use letters, digits, spaces, '_', '.' and '-' (no ':')")
        return value

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A plain string is also a person (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "minLength": 1}, handler(core_schema)]}

    def text(self) -> str:
        """The name as shown."""
        return self.label or self.id


class ChatMessage(SceneParams):
    """A message: ``{from, text, typing?}``, or the shorthand ``"bank: text"``."""

    also_accepts = (str,)
    text_shorthand = {str: ("after", ":")}

    source: str = Field(alias="from")
    """Id of the person who writes it."""
    text: TranslatableStr
    """What the bubble says."""
    typing: bool = False
    """Show three dots in its place first, as if the person were typing."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        if isinstance(data, str):
            return parse_message(data)
        if isinstance(data, dict) and len(data) == 1 and not data.keys() & {"from", "source", "text", "typing"}:
            (sender, words), = data.items()
            written = f"{sender}: {words if words is not None else ''}".strip()
            raise ValueError(f'put the message in quotes: "{written}" (without them YAML reads the ":" as a mapping)')
        return data

    @field_validator("source")
    @classmethod
    def _source(cls, value: str) -> str:
        return value.strip()

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("the message is empty; write what the person says")
        return value

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """The shorthand string is also a message (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "pattern": ":"}, handler(core_schema)]}


class Slot(NamedTuple):
    """Where a message stands as if there were room for all: its ``top`` and ``bottom``, downwards
    from 0, and the free height ``above`` it that the person's name needs when it is the topmost
    message on screen (0 for the first of a run, whose name is part of it)."""

    top: float
    bottom: float
    above: float = 0.0


def view(slots: Sequence[Slot], room: float, bottom: int) -> dict[int, float]:
    """Which messages show when message ``bottom`` is the last one, and how far below the top of
    the ``room`` each begins. The stack moves up only as far as ``bottom`` needs, and a message
    that would then be cut off at the top (or leave no room for the name above it) is left out."""
    shift = max(0.0, slots[bottom].bottom - room)
    return {i: slot.top - shift for i, slot in enumerate(slots[: bottom + 1]) if slot.top - shift >= slot.above - 1e-6 or i == bottom}


@scene("chat")
class Chat(NarratedScene):
    """A conversation in messages, one per step, in bubbles at the left or the right by person.
    Step 1 shows the title and message 1. When the next message no longer fits, the older ones
    move up and leave at the top. ``highlight`` adds a last step that marks the listed messages
    and dims the rest.

    Action targets: ``title`` and ``message<N>`` (1-based); an action on a message that has left
    moves the conversation back to it.
    """

    outro = 0.5
    target_patterns = ("title", "message<N>")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """``title`` (if any), ``message<N>`` per message."""
        return (["title"] if params.title else []) + params.message_names()

    @classmethod
    def reveal_steps(cls, params: Any) -> list[RevealStep]:
        """One step per message, then the highlight."""
        steps = [RevealStep(name) for name in params.message_names()]
        return steps + ([RevealStep(params.highlight[0], closing=True)] if params.highlight else [])

    class Params(SceneParams):
        people: list[ChatPerson] = Field(min_length=1, max_length=6)
        """Who writes: a name (id and label), or {id, label?, icon?, side?} (1-6)."""
        messages: list[ChatMessage] = Field(min_length=1, max_length=30)
        """The messages in order: 'bank: text' (in quotes), or {from, text, typing?} (1-30)."""
        title: TranslatableWords = ""
        """Optional title above the conversation."""
        highlight: one_or_many(str) = Field(default_factory=list)
        """Messages to mark in a last step, message<N>; the rest dims."""
        size: ThemeSize = "body"
        """Message text size (0.86-1.3x of it where the whole conversation then fits; reduced, not below the readable minimum, when messages are long)."""

        @model_validator(mode="after")
        def _references(self) -> SceneParams:
            ids = [person.id for person in self.people]
            for i, person_id in enumerate(ids):
                if person_id in ids[:i]:
                    raise ValueError(f"people[{i}]: id {person_id!r} is used twice")
            for i, message in enumerate(self.messages):
                if message.source not in ids:
                    raise ValueError(f"messages[{i}]: {_unknown('person', message.source, ids)}")
            names = self.message_names()
            for name in self.highlight:
                if name not in names:
                    raise ValueError(f"highlight: {_unknown('target', name, names)}")
            return self

        def message_names(self) -> list[str]:
            """The target names of the messages."""
            return [f"message{i}" for i in range(1, len(self.messages) + 1)]

        def side(self, person_id: str) -> Side:
            """The side of a person's bubbles."""
            ids = [person.id for person in self.people]
            index = ids.index(person_id)
            return self.people[index].side or ("right" if index else "left")

        def starts_run(self, index: int) -> bool:
            """Whether message ``index`` begins a run of messages by one person."""
            return index == 0 or self.messages[index - 1].source != self.messages[index].source

    #: In a vertical frame text grows by this factor (as in ``bullets``).
    portrait_growth = 1.1
    #: The text takes the first of these factors at which the whole conversation fits (else 1).
    factors = (1.3, 1.2, 1.1, 1.0, 0.93, 0.86)
    #: Widest bubble, as a share of the conversation's width (wide frame, tall frame).
    bubble_shares = (0.72, 0.85)
    #: Narrowest conversation, as a share of the safe area's width (wide frame only).
    narrowest = 0.62
    #: Name size, as a share of the message size.
    name_share = 0.72
    #: How strongly ``primary`` tints the bubbles at the right.
    tint = 0.38
    #: Opacity of the rest in the highlight step (as ``diagram``).
    dimmed_opacity = 0.55
    #: Longest run time of a step, and of one that shows the dots first (seconds).
    step_cap = 1.0
    typing_cap = 2.2

    # ----- layout ----------------------------------------------------------------------------

    def construct(self) -> None:
        p = self.params
        body = self.safe_area
        title = None
        if p.title:
            heading = chart_title(p.title, area=body)
            body = body.below(heading, gap=0.45)
            title = self.target("title", heading, entrance=lambda: [FadeIn(heading, shift=DOWN * 0.15)])
        self._build(body)
        self._messages = [
            self.target(f"message{i + 1}", b.group, on_fill=[(b.text, b.plate)]) for i, b in enumerate(self._bubbles)
        ]
        self._introduced: set[int] = set()
        self._shown: dict[int, float] = {}
        self._named: int | None = None   # the topmost message, while the name stands above it again
        self._move: ChatMove | None = None
        marked = {int(name.removeprefix("message")) - 1 for name in p.highlight}
        if not marked <= self._best_view(marked).keys():
            log.warning("scene '%s': the highlighted messages do not fit this frame together; some of them are not on screen in the last step", self.spec.id)

        def step(i: int) -> list[Animation]:
            return [a for t in ([title] if i == 0 and title is not None else []) + [self._messages[i]] for a in self.entrance(t)]

        steps: list[Any] = [lambda i=i: step(i) for i in range(len(p.messages))]
        caps = [self.typing_cap if message.typing else self.step_cap for message in p.messages]
        if marked:
            steps.append(lambda: self._focus(marked))
            caps.append(self.step_cap)
        self.reveal(steps, cap=caps, closing=1 if marked else 0)
        self.finish()

    def _build(self, body: Region) -> None:
        """Build every bubble at one text size, with its place while there is room for all."""
        p = self.params
        size, readable = self._fit(body)
        if not readable:
            log.warning("scene '%s': a message does not fit this frame at the readable size; shorten it or split it into two messages", self.spec.id)
        self.text_size = size
        self._bubbles = [self._bubble(i, size, self._bubble_width(body)) for i in range(len(p.messages))]
        self._room = body.height
        self._slots = self._stack([b.height for b in self._bubbles], size)
        # short messages: the two sides move together; a short conversation: it stands in the middle
        width = body.width
        if not self.is_portrait:
            width = min(width, max(max(b.plate.width for b in self._bubbles) / self.bubble_shares[0], self.narrowest * width))
        self._top = float(body.center[1]) + min(self._slots[-1].bottom, self._room) / 2
        for i, (message, bubble) in enumerate(zip(p.messages, self._bubbles)):
            on_left = p.side(message.source) == "left"
            x = float(body.center[0]) + (-1 if on_left else 1) * width / 2
            for mob in (bubble.group, bubble.dots, bubble.again):
                mob.shift(RIGHT * x)
            self._put(i, view(self._slots, self._room, i)[i])

    def _bubble_width(self, body: Region) -> float:
        """Widest bubble in ``body``."""
        return self.bubble_shares[1 if self.is_portrait else 0] * body.width

    def _fit(self, body: Region) -> tuple[float, bool]:
        """The text size, and whether it is readable: near the one asked for where the whole conversation
        fits, else reduced until each message fits together with the one before it, or, at the
        readable size, alone."""
        asked = float(self.theme.size(self.params.size)) * (self.portrait_growth if self.is_portrait else 1.0)
        floor = min(asked, readable_size())
        for size in (asked * factor for factor in self.factors):
            slots = self._measured(body, size)
            if size >= floor and slots and slots[-1].bottom <= body.height:
                return size, True
        size = asked
        while True:
            slots = self._measured(body, size)
            together = 2 if size > floor else 1
            tops = [slot.top - slot.above for slot in slots or []]
            if slots and all(slot.bottom - tops[max(i + 1 - together, 0)] <= body.height for i, slot in enumerate(slots)):
                return size, size >= floor
            size = max(size * 0.94, floor) if size > floor else size * 0.94

    def _measured(self, body: Region, size: float) -> list[Slot] | None:
        """The slots at ``size``, measured without building the texts, or ``None`` when a word is
        wider than a bubble."""
        look = _Look(size)
        heights = []
        for i, message in enumerate(self.params.messages):
            m = look.wrapped(message.text, self._bubble_width(body))
            if not m.fits:
                return None
            heights.append(m.height + 2 * look.pad_y + (look.header if self.params.starts_run(i) else 0.0))
        return self._stack([h * 1.02 for h in heights], size)   # measured heights are within a few percent

    def _stack(self, heights: Sequence[float], size: float) -> list[Slot]:
        """The slots of messages of these heights below one another."""
        look = _Look(size)
        slots: list[Slot] = []
        for i, height in enumerate(heights):
            first = self.params.starts_run(i)
            top = slots[-1].bottom + (look.between_runs if first else look.in_run) if slots else 0.0
            slots.append(Slot(top, top + height, 0.0 if first else look.header))
        return slots

    # ----- drawing ---------------------------------------------------------------------------

    def _bubble(self, index: int, size: float, widest: float) -> "_Bubble":
        """Message ``index`` with its outer edge at x 0: a plate with the text and the person's name
        and icon above it; and the plate with three dots."""
        p = self.params
        message = p.messages[index]
        look = _Look(size)
        left = p.side(message.source) == "left"
        fill = self.theme.color("surface") if left else mix_colors("primary", self.theme.background, self.tint)
        edge = mix_colors("dim", "surface", 0.5) if left else mix_colors("primary", self.theme.background, 0.8)
        ink = text_color_on(fill)

        def plate(width: float, height: float) -> RoundedRectangle:
            shape = RoundedRectangle(width=width, height=height, corner_radius=min(look.radius, height / 2.001))
            return shape.set_fill(fill, opacity=1).set_stroke(edge, width=3.5)

        wrapped = look.wrapped(message.text, widest)
        align = "right" if reads_right_to_left(message.text) else "left"
        text = fit_text("\n".join(wrapped.lines), widest - 2 * look.pad_x, size=size, color=ink, align=align, terms=False)
        body = plate(max(text.width, look.line) + 2 * look.pad_x, max(wrapped.height, text.height) + 2 * look.pad_y)
        dots = VGroup(*[Dot(radius=0.075 * look.unit, color=ink).set_opacity(0.7) for _ in range(3)]).arrange(RIGHT, buff=0.11 * look.unit)
        waiting = plate(dots.width + 2 * look.pad_x, look.line + 2 * look.pad_y)
        inward = RIGHT if left else LEFT
        first = p.starts_run(index)
        header = look.header if first else 0.0
        name = self._name(next(q for q in p.people if q.id == message.source), look, widest, left)
        name.move_to(UP * (look.header - header - look.name_line / 2), aligned_edge=-inward).shift(inward * 0.06 * look.unit)
        for shape, content in ((body, text), (waiting, dots)):
            shape.move_to(DOWN * header, aligned_edge=UP - inward)
            content.move_to(shape)
        for mob in (text, dots, name):
            mob.set_z_index(1)
        name, again = (name, VGroup()) if first else (VGroup(), name)
        return _Bubble(VGroup(body, text, name), body, text, name, again, VGroup(waiting, dots), header + body.height, float(body.get_y()))

    def _name(self, person: ChatPerson, look: "_Look", widest: float, left: bool) -> VGroup:
        """The person's name and icon, the icon on the outer side."""
        size = look.size * self.name_share
        side = 0.38 * look.unit
        room = widest - (side + 0.1 * look.unit if person.icon else 0.0)
        parts: list[Mobject] = [fit_text(person.text(), room, look.name_line, size=max(size, min(look.size, readable_size())), color="dim", weight=BOLD, squeeze=100.0)]
        if person.icon:
            parts.insert(0, icon(person.icon, color="primary", height=side, theme=self.theme))
        return VGroup(*(parts if left else parts[::-1])).arrange(RIGHT, buff=0.1 * look.unit)

    # ----- moving ----------------------------------------------------------------------------

    def _put(self, index: int, below_top: float) -> None:
        """Move message ``index`` (with its dots and name) to ``below_top`` under the top of the conversation."""
        bubble = self._bubbles[index]
        way = UP * (self._goal(index, below_top) - float(bubble.plate.get_y()))
        for mob in (bubble.group, bubble.dots, bubble.again):
            mob.shift(way)

    def _goal(self, index: int, below_top: float) -> float:
        """The y of the middle of the plate of message ``index``, ``below_top`` under the top."""
        return self._top - below_top + self._bubbles[index].plate_y

    def _best_view(self, wanted: Iterable[int]) -> dict[int, float]:
        """The latest view of the messages so far (and the ``wanted`` ones) with the most of ``wanted``."""
        wanted = set(wanted)
        last = max(self._introduced | wanted, default=0)
        views = [view(self._slots, self._room, bottom) for bottom in range(last + 1)]
        return max(reversed(views), key=lambda shown: len(wanted & shown.keys()))

    def _name_above(self, goal: dict[int, float]) -> int | None:
        """The topmost message of the view ``goal`` when the first of its run is not in it."""
        top = min(goal)
        return top if top in self._introduced and not self.params.starts_run(top) else None

    def entrance(self, target: Target | str) -> list[Animation]:
        """As the base class, but messages that are not on screen come in one common move of the
        conversation, also when several entrances are built for the same moment."""
        anims: list[Animation] = []
        for found in self.find_targets(target) if isinstance(target, str) else [target]:
            if found not in self._messages:
                anims += super().entrance(found)
            elif not self.is_shown(found):
                anims += self._bring({self._messages.index(found)})
        return anims

    def returns_to(self, target: Target) -> bool:
        """The conversation moves back to a message that has left."""
        return target in self._messages

    def entrance_time(self, target: Target) -> float | None:
        """A ``reveal`` action gives the dots their time too."""
        typed = target in self._messages and self.params.messages[self._messages.index(target)].typing
        return self.typing_cap if typed else None

    def _bring(self, wanted: set[int]) -> list[Animation]:
        """The move to a view with the ``wanted`` messages: a new one, or none when they join a move
        that has not begun."""
        if self._move is not None:
            self._move.wanted |= wanted
            return []
        self._move = ChatMove(self, wanted)
        return [self._move]

    def _focus(self, marked: set[int]) -> list[Animation]:
        """The highlight step: the ``marked`` messages get an outline, the others dim; the
        conversation moves back when a marked one has left."""
        away = any(not self.is_shown(self._messages[i]) for i in marked)
        anims = self._bring(marked) if away else []
        goal = self._best_view(marked) if away else self._shown
        for i, target in enumerate(self._messages):
            shown = self.is_shown(target)
            if shown and i not in goal:   # it leaves
                continue
            if i in marked:
                color = np.array(ManimColor(self.theme.color("highlight")).to_rgb())
                change: Animation = Repaint(self._bubbles[i].plate, lambda _, fill, stroke, color=color: (fill, np.array([[*color, 1.0]] * len(stroke))))
            else:
                change = dim_to(target, target.mobject, self.dimmed_opacity)
            if shown:
                anims.append(change)
            else:   # it comes back with its new look
                change.begin()
                change.finish()
        top = min(goal)
        if top not in marked and self._bubbles[top].again:
            faded = np.array([1.0, 1.0, 1.0, self.dimmed_opacity])
            change = Repaint(self._bubbles[top].again, lambda _, fill, stroke: (fill * faded, stroke * faded))
            if top == self._named:
                anims.append(change)
            else:
                change.begin()
                change.finish()
        return anims


class _Look:
    """Measures of the bubbles (Manim units) at a text ``size``."""

    def __init__(self, size: float) -> None:
        self.size = size
        self.unit = size / 32
        self.line = 0.32 * self.unit
        self.pad_x, self.pad_y = 0.28 * self.unit, 0.18 * self.unit
        self.radius = 0.24 * self.unit
        self.name_line = 0.36 * self.unit
        self.header = self.name_line + 0.07 * self.unit
        self.in_run, self.between_runs = 0.12 * self.unit, 0.25 * self.unit

    def wrapped(self, text: str, widest: float) -> Any:
        """``text`` measured as it wraps in a bubble at most ``widest`` wide, in lines of even length."""
        return measure_text(text, (widest - 2 * self.pad_x) * 0.94, size=self.size, balance=True)


class _Bubble(NamedTuple):
    """A message's mobjects: ``group`` = VGroup(plate, text, name) (the target; ``name`` is empty
    after the first of a run), ``again``, the name for a later one of a run while it is the topmost
    on screen, and ``dots``, the plate shown before a ``typing`` message; its ``height`` with the
    name, and the middle of the plate below its top (``plate_y``, negative)."""

    group: VGroup
    plate: VMobject
    text: Mobject
    name: VGroup
    again: VGroup
    dots: VGroup
    height: float
    plate_y: float


class _Veil:
    """Shows a mobject at a share of its full opacity (its colours as they are now)."""

    def __init__(self, mobject: Mobject, share: Callable[[float], float]) -> None:
        #: The share at each moment of the move (0-1).
        self.share = share
        self.mobject = mobject
        self.full = [(m, m.fill_rgbas.copy(), m.stroke_rgbas.copy()) for m in mobject.get_family() if isinstance(m, VMobject)]

    def show(self, share: float) -> None:
        """Set the opacity."""
        faded = np.array([1.0, 1.0, 1.0, share])
        for m, fill, stroke in self.full:
            m.fill_rgbas, m.stroke_rgbas = fill * faded, stroke * faded


class _Slide(NamedTuple):
    """A mobject and how far up it moves, from ``start`` to ``end`` of the move."""

    mobject: Mobject
    way: float
    start: float
    end: float


def _ramp(alpha: float, start: float, end: float) -> float:
    """From 0 at ``start`` to 1 at ``end``, eased."""
    return float(smooth(min(max((alpha - start) / (end - start), 0.0), 1.0)))


class ChatMove(Animation):
    """Moves a chat to a view with the ``wanted`` messages: the ones that stay slide, the ones that
    no longer fit fade as they slide out, new and returning ones fade in at their place. It is
    worked out when it begins, so that more messages can join until then. It changes points or
    colours of a message, never both of one that stays: other actions may paint that one meanwhile."""

    #: Shares of the run time: the end of the slide, and when a message enters while others slide.
    slide_end = 0.6
    enter_start = 0.45
    #: ... when the dots of a ``typing`` message are in, when they go, and when its bubble comes.
    dots_in = (0.15, 0.3)
    dots_out = (0.64, 0.72)
    typed_in = (0.7, 0.88)
    #: ... when the name above the topmost message goes, and when it comes.
    name_out = (0.0, 0.3)
    name_in = (0.6, 1.0)
    #: A leaving message has faded after this way, a new one rises by this much (Manim units).
    fade_way = 0.45
    rise = 0.15

    def __init__(self, chat: Chat, wanted: set[int], **kwargs: Any) -> None:
        super().__init__(VGroup(), introducer=True, **kwargs)
        self.chat = chat
        self.wanted = set(wanted)
        self.gone: list[Mobject] = []   # off the scene at the end
        self.slides: list[_Slide] = []
        self.veils: list[_Veil] = []
        self.carried: list[Animation] = []
        self._alpha = 0.0

    def create_starting_mobject(self) -> Mobject:
        """No copy (nothing reads it)."""
        return Mobject()

    def _setup_scene(self, scene: Any) -> None:
        """Compare the messages on screen with the new view, and put the coming ones on the scene."""
        chat = self.chat
        chat._move = None
        on_screen = {i for i, target in enumerate(chat._messages) if chat.is_shown(target)}
        new = self.wanted - chat._introduced
        chat._introduced -= chat._shown.keys() - on_screen   # an action took them off (transform)
        chat._introduced |= on_screen
        goal = chat._best_view(self.wanted)
        chat._introduced |= self.wanted
        chat._shown = {i: y for i, y in goal.items() if i in chat._introduced}
        last = max(goal)
        for i in on_screen:
            y = chat._slots[i].top - chat._slots[last].top + goal[last]
            self._slide(i, way=chat._goal(i, y) - float(chat._bubbles[i].plate.get_y()), leaves=i not in goal)
        waits = any(abs(slide.way) > 1e-3 for slide in self.slides)
        for i in sorted(chat._shown.keys() - on_screen):
            chat._put(i, chat._shown[i])
            self._enter(i, scene, self.enter_start if waits else 0.0, typing=i in new and chat.params.messages[i].typing)
        self._change_name(scene, chat._name_above(goal))
        self.mobject = Group(*[moved.mobject for moved in (*self.slides, *self.veils, *self.carried)])

    def _slide(self, index: int, way: float, leaves: bool) -> None:
        """Message ``index``, which is on screen, moves ``way`` up."""
        group, again = self.chat._bubbles[index].group, self.chat._bubbles[index].again
        self.slides.append(_Slide(VGroup(group, again), way, 0.0, self.slide_end))
        if leaves:
            reach = max(abs(way) / self.fade_way, 1.0)
            self.gone.append(group)
            self.veils.append(_Veil(group, lambda alpha: max(1.0 - reach * _ramp(alpha, 0.0, self.slide_end), 0.0)))

    def _enter(self, index: int, scene: Any, start: float, typing: bool) -> None:
        """Message ``index``, already at its place, comes on screen."""
        bubble = self.chat._bubbles[index]
        mobject = VGroup(bubble.group, bubble.again)
        carried = self.chat._claim_carried(self.chat._messages[index])
        if carried is not None:   # a copy from the scene before moves in
            scene.add_mobjects_from_animations([carried])
            carried._setup_scene(scene)
            self.carried.append(carried)
            return
        if typing:
            self.gone.append(bubble.dots)
            self.veils += [
                _Veil(bubble.name, lambda alpha: _ramp(alpha, *self.dots_in)),
                _Veil(bubble.dots, lambda alpha: _ramp(alpha, *self.dots_in) - _ramp(alpha, *self.dots_out)),
                _Veil(VGroup(bubble.plate, bubble.text), lambda alpha: _ramp(alpha, *self.typed_in)),
            ]
            scene.add(bubble.dots)
        else:
            mobject.shift(DOWN * self.rise)
            self.veils.append(_Veil(bubble.group, lambda alpha: _ramp(alpha, start, 1.0)))
        self.slides.append(_Slide(mobject, 0.0 if typing else self.rise, start, 1.0))
        scene.add(bubble.group)

    def _change_name(self, scene: Any, index: int | None) -> None:
        """The name above the topmost message goes, and comes above message ``index`` (if any)."""
        chat = self.chat
        before, chat._named = chat._named, index
        if before == index:
            return
        if before is not None:
            again = chat._bubbles[before].again
            self.gone.append(again)
            self.veils.append(_Veil(again, lambda alpha: 1.0 - _ramp(alpha, *self.name_out)))
        if index is not None:
            again = chat._bubbles[index].again
            self.veils.append(_Veil(again, lambda alpha: _ramp(alpha, *self.name_in)))
            scene.add(again)

    def begin(self) -> None:
        """Begin the moves of carried copies too."""
        for animation in self.carried:
            animation.begin()
        super().begin()

    def interpolate_mobject(self, alpha: float) -> None:
        """Slide and fade everything to ``alpha`` of the move."""
        for slide in self.slides:
            step = _ramp(alpha, slide.start, slide.end) - _ramp(self._alpha, slide.start, slide.end)
            slide.mobject.shift(UP * slide.way * step)
        self._alpha = alpha
        for veil in self.veils:
            veil.show(veil.share(alpha))
        for animation in self.carried:
            animation.interpolate(alpha)

    def finish(self) -> None:
        """End the moves of carried copies too."""
        super().finish()
        for animation in self.carried:
            animation.finish()

    def clean_up_from_scene(self, scene: Any) -> None:
        """Take off the dots, the old name and the messages that left; the messages wait beyond the
        frame, where a highlight's box round one of them is not seen."""
        super().clean_up_from_scene(scene)
        for animation in self.carried:
            animation.clean_up_from_scene(scene)
        scene.remove(*self.gone)
        for veil in self.veils:
            veil.show(1.0)
        away = (self.chat._introduced - self.chat._shown.keys())
        for i in away:
            self.chat._put(i, -2 * self.chat.frame_height)
