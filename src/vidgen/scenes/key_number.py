"""One number set large: how it is written, drawn, compared with another value and counted up.
Shared by ``stat`` (one number) and ``stats`` (several)."""

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any, Literal

import numpy as np

from vidgen.api import *

from .baselines import text_baseline
from .chart_numbers import UnchangedFloat, rounded_percent

MINUS = "−"
#: Between a mantissa and its power of ten.
TIMES = f" {plotcore.TIMES} "
#: Space (units) between the change chip and the comparison text, side by side and stacked.
CHIP_GAP, CHIP_GAP_STACKED = 0.3, 0.22


def format_number(value: float, decimals: int, marks: NumberMarks = ENGLISH_MARKS) -> str:
    """``value`` with ``decimals`` decimals and ``marks``; negatives get a typographic minus
    (``format_number(-12345.6, 1, NumberMarks(",", "."))`` -> ``"−12.345,6"``)."""
    text = f"{abs(value):,.{decimals}f}"
    if round(abs(value), decimals) == 0:
        value = 0.0
    return (MINUS if value < 0 else "") + localized_number(text, marks)


def _unbroken(text: str) -> str:
    """``text`` with no-break spaces: Pango wraps a long line of large text at its spaces."""
    return text.replace(" ", "\u00a0")


def _is_close(value: float, decimals: int) -> bool:
    """Whether ``value`` written with ``decimals`` decimals is at most 5% off."""
    return abs(round(value, decimals) - value) <= 0.05 * abs(value)


def _mantissa(value: float, power: int | None) -> float:
    """``value`` in units of 10^``power`` (``None``: ``value`` itself), without float noise."""
    return value if power is None else float(Decimal(str(float(value))).scaleb(-power))


def _power(value: float) -> int:
    """The power of ten that leaves ``value`` a mantissa from 1 to 10 (7 digits: 9.99999999 is 10)."""
    return plotcore.exponent_of(float(f"{value:.7g}"))


def _close_decimals(values: Sequence[float], difference: float | None = None) -> int:
    """:func:`honest_decimals`, or more (up to 6) until every value is close to what is written."""
    fewest = honest_decimals(values, difference)
    return next((d for d in range(fewest, 7) if all(_is_close(v, d) for v in values)), fewest)


class StatComparison(SceneParams):
    """The value to compare with: ``{value, label?, kind?, ...}`` or just a number."""

    also_accepts = (float,)

    value: UnchangedFloat
    """The other value (same prefix, suffix and unit as the stat)."""
    label: TranslatableStr = ""
    """Words after the other value, e.g. 'last year'."""
    kind: Literal["versus", "before"] = "versus"
    """versus: 'vs 12%'; before: the stat counts up from this value ('from 12%')."""
    word: TranslatableStr | None = None
    """Word before the other value; default 'vs' (versus) or 'from' (before); '' for none."""
    delta: Literal["difference", "percent", "none"] = "difference"
    """The change shown in a coloured chip with an arrow: the difference (+19 ms; between percentages in points: +29 pp), the percent change (+158%), or none."""
    points_unit: TranslatableStr = Field(default="pp", min_length=1)
    """Unit of a difference between percentages (percentage points), after a space."""
    better: Literal["higher", "lower", "neither"] = "higher"
    """Which direction is good: colours the chip with good_color / bad_color (neither: neutral_color)."""

    @model_validator(mode="before")
    @classmethod
    def _from_number(cls, data: Any) -> Any:
        return {"value": data} if isinstance(data, (int, float)) and not isinstance(data, bool) else data

    @model_validator(mode="after")
    def _percent_of_zero(self) -> "StatComparison":
        if self.delta == "percent" and self.value == 0:
            raise ValueError("delta: percent needs a non-zero value (use delta: difference)")
        return self

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A plain number is also a comparison (JSON Schema ``anyOf`` number | object)."""
        return {"anyOf": [{"type": "number"}, handler(core_schema)]}


class KeyNumber:
    """The number ``params`` describes (``value``, ``prefix``, ``suffix``, ``unit``, ``decimals``,
    ``color``, ``comparison``), drawn with the ``theme`` and ``text`` of a scene."""

    params: Any
    theme: Any
    text: Callable[..., Text]

    #: Unit size relative to the number size.
    unit_ratio = 0.42
    #: Space before the unit, units per point of the number size.
    unit_gap = 0.004
    #: Share of the count spent fading the number in.
    fade_share = 0.25
    #: A very small value fades in when its count would start at over this many times the value.
    longest_count = 1000.0

    @property
    def look(self) -> Any:
        """The params with ``count`` and the colours and size of the comparison row."""
        return self.params

    @property
    def number_color(self) -> str:
        """Colour of the number, its prefix, suffix and unit."""
        return self.params.color

    def marks(self) -> NumberMarks:
        """The decimal mark and thousands separator: the video's."""
        return active_number_marks()

    # ----- formatting ----------------------------------------------------------------------------

    @property
    def _written_values(self) -> list[float]:
        """The value and, when there is one, the comparison value."""
        p = self.params
        return [p.value] if p.comparison is None else [p.value, p.comparison.value]

    @property
    def _needs_powers(self) -> bool:
        """Whether 6 decimals, the most ever shown, cannot show the value or the comparison value."""
        return self.params.decimals is None and not all(_is_close(v, 6) for v in self._written_values)

    @property
    def power(self) -> int | None:
        """The power of ten the value (also while counting) is written with; None: a plain number."""
        value, comparison = self.params.value, self.params.comparison
        if not self._needs_powers or value == 0:
            return None
        needed = not _is_close(value, 6) or (comparison is not None and self.shares_power)
        return _power(value) if needed else None

    @property
    def shares_power(self) -> bool:
        """Whether the comparison value is written like the value: both plain, or both with one
        power of ten (when their own powers are at most one apart)."""
        assert self.params.comparison is not None
        value, other = self._written_values
        if not self._needs_powers:
            return True
        return value != 0 and other != 0 and abs(_power(other) - _power(value)) <= 1

    @property
    def decimals(self) -> int:
        """Decimals of every number shown (given, or what the values, or their mantissas, need)."""
        p = self.params
        if p.decimals is not None:
            return p.decimals
        c = p.comparison
        if c is None or not self.shares_power:
            return _close_decimals([_mantissa(p.value, self.power)])
        difference = _mantissa(self.difference(), self.power) if c.delta == "difference" else None
        return _close_decimals([_mantissa(v, self.power) for v in (p.value, c.value)], difference)

    @property
    def _exact_decimals(self) -> int:
        """Decimals beyond which a difference is float noise: 6 (the most ever shown), and more
        when both numbers are very small."""
        largest = max(abs(v) for v in self._written_values)
        return 6 - _power(largest) if self._needs_powers and largest < plotcore.numbers.PLAIN_MIN else 6

    def difference(self) -> float:
        """The value minus the comparison value, without float noise."""
        p = self.params
        assert p.comparison is not None
        exact = self._exact_decimals
        return round(round(p.value, exact) - round(p.comparison.value, exact), exact)

    def number(self, value: float, *, alone: bool = False) -> str:
        """``value`` formatted with the scene's decimals, power of ten and separators (no
        prefix/suffix); ``alone``: with the decimals and power of ten ``value`` itself needs."""
        p = self.params
        power, decimals = self.power, self.decimals
        if alone:
            power = None if _is_close(value, 6) else _power(value)
            decimals = _close_decimals([_mantissa(value, power)])
        text = format_number(_mantissa(value, power), decimals, self.marks())
        return text if power is None else text + TIMES + plotcore.power_of_ten(power)

    def amount(self, value: float, *, alone: bool = False) -> str:
        """``value`` with the prefix and suffix, a minus before a currency sign (``−$1,200k``)."""
        p = self.params
        return minus_first(f"{p.prefix}{self.number(value, alone=alone)}") + p.suffix

    def written(self, value: float, *, alone: bool = False) -> str:
        """``value`` as a line of text: prefix, number, suffix and unit (``$1,200 users``)."""
        p = self.params
        return self.amount(value, alone=alone) + (f" {p.unit}" if p.unit else "")

    def comparison_text(self) -> str:
        """The comparison value as a line of text."""
        assert self.params.comparison is not None
        return self.written(self.params.comparison.value, alone=not self.shares_power)

    def start_value(self) -> float:
        """Where the count starts."""
        comparison = self.params.comparison
        return comparison.value if comparison is not None and comparison.kind == "before" else 0.0

    def counts(self) -> bool:
        """Whether the number counts up: asked for, and not from far above a very small value
        (the count would be a long row of digits)."""
        few_digits = self.power is None or abs(self.start_value()) <= self.longest_count * abs(self.params.value)
        return self.look.count and few_digits

    def first_value(self) -> float:
        """The value the number comes in with: the start of its count, or the value itself."""
        return self.start_value() if self.counts() else self.params.value

    def change(self) -> tuple[str, str, int]:
        """``(delta text, colour token, direction)`` of the comparison chip; direction is
        1 (up), -1 (down) or 0."""
        p = self.params
        c = p.comparison
        assert c is not None
        diff = self.difference() if c.delta == "difference" else round(p.value - c.value, self._exact_decimals + 3)
        direction = (diff > 0) - (diff < 0)
        sign = "+" if direction > 0 else MINUS if direction < 0 else ""
        if c.delta == "percent":
            value, other = Decimal(repr(p.value)), Decimal(repr(c.value))   # as typed: no float noise
            pct = 100 * abs(value - other) / abs(other) if direction else Decimal(0)
            fewest = 0 if pct >= 10 else next((d for d in range(1, 7) if round(float(pct), d) != 0), 1)
            text = format_number(*rounded_percent(pct, fewest), self.marks()) + "%"
        elif (p.suffix + p.unit).strip() == "%":
            text = f"{p.prefix}{self.number(abs(diff), alone=not self.shares_power)} {c.points_unit}"
        else:
            text = self.written(abs(diff), alone=not self.shares_power)
        good = {"higher": direction, "lower": -direction, "neither": 0}[c.better]
        look = self.look
        color = look.good_color if good > 0 else look.bad_color if good < 0 else look.neutral_color
        return sign + text, color, direction

    # ----- building ------------------------------------------------------------------------------

    def unit_size(self, size: float) -> float:
        """Font size of the unit beside a number of font size ``size``."""
        return size * self.unit_ratio

    def value_line(self, value: float, size: float) -> VGroup:
        """The number line for ``value``: ``VGroup(text, unit?)``, the unit on the text's baseline."""
        p = self.params
        main = self.text(_unbroken(self.amount(value)), size=size, color=self.number_color, weight=BOLD, role="heading")
        line = VGroup(main)
        if p.unit:
            unit = self.text(p.unit, size=self.unit_size(size), color=self.number_color, weight=BOLD, role="heading")
            unit.next_to(main, RIGHT, buff=size * self.unit_gap)
            unit.shift(UP * (self.baseline(line) - text_baseline(unit)))
            line.add(unit)
        return line

    def baseline(self, line: VGroup) -> float:
        """The y of the baseline of a :meth:`value_line`."""
        return text_baseline(self._on_baseline(line[0]))

    def _on_baseline(self, main: Mobject) -> Mobject:
        """The part of the number's text that gives its baseline: the ``10`` of a power of ten
        (most of ``5 × 10⁻¹⁹`` stands above the baseline), else all of it."""
        if self.power is None:
            return main
        before, _, _ = main.original_text.rpartition(_unbroken(TIMES))
        first = len("".join(before.split())) + 1   # Text draws no glyph for a space
        return VGroup(*main[first:first + 2])

    def comparison_words(self) -> str:
        """The text beside the change chip: 'vs 12% last year'."""
        c = self.params.comparison
        assert c is not None
        word = c.word if c.word is not None else ("vs" if c.kind == "versus" else "from")
        words = " ".join(w for w in (word, self.comparison_text(), c.label) if w)
        return words.replace(TIMES, _unbroken(TIMES))   # the number stays on one line

    def comparison_row(self, width: float, size: float | None = None, stacked: bool | None = None) -> VGroup:
        """The change chip (arrow and delta in a pill) and the :meth:`comparison_words`, side by
        side, or ``stacked`` (default: when they are wider than ``width`` side by side). ``size``:
        font size; default ``comparison_size``."""
        c = self.params.comparison
        assert c is not None
        size = float(self.theme.size(self.look.comparison_size)) if size is None else size
        row = VGroup()
        if c.delta != "none":
            delta, token, direction = self.change()
            color = self.theme.color(token)
            text = self.text(delta, size=size, color=color, weight=BOLD)
            chip = VGroup(text)
            if direction:
                cap = self.text("H", size=size).height
                arrow = Triangle().set_fill(color, opacity=1).set_stroke(width=0).scale_to_fit_height(cap * 0.85)
                if direction < 0:
                    arrow.rotate(PI)
                arrow.next_to(text, LEFT, buff=cap * 0.45).set_y(text.get_y())
                chip = VGroup(arrow, text)
            pad = self.text("H", size=size).height
            pill = RoundedRectangle(width=chip.width + 1.6 * pad, height=chip.height + 1.1 * pad, corner_radius=(chip.height + 1.1 * pad) / 2)
            # on the theme's surface, not a tint of the colour: a tint costs the delta its contrast
            pill.set_fill(self.theme.color("surface"), opacity=1).set_stroke(color, width=2.5, opacity=0.7).move_to(chip)
            row.add(VGroup(pill, *chip))
        row.add(fit_text(self.comparison_words(), width, size=size, color=self.look.comparison_color))
        row.arrange(RIGHT, buff=CHIP_GAP)
        if row.width > width if stacked is None else stacked:
            row.arrange(DOWN, buff=CHIP_GAP_STACKED)
        return row

    # ----- the count -----------------------------------------------------------------------------

    @staticmethod
    def show_value(line: VGroup, shown: VGroup, top: np.ndarray, x: float) -> None:
        """Make ``line`` look like ``shown`` (same top edge and centre ``x`` as the final value)."""
        shown.move_to(np.array([x, 0.0, 0.0]) + UP * (top[1] - shown.get_top()[1] + shown.get_y()))
        for part, new in zip(line, shown):
            part.become(new)
            part.original_text = new.original_text  # become() keeps the old string (layout dump)

    def value_entrance(self, line: VGroup, final: VGroup, start: float, size: float) -> list[Animation]:
        """The number fading in while it counts from ``start`` to the final value (``final``, as
        laid out), easing out so the last digits settle; a plain fade when there is no count."""
        end = self.params.value
        if start == end:
            return [FadeIn(line, shift=UP * 0.15, scale=0.94)]
        top, x = final.get_top(), final.get_x()

        def count(m: Mobject, alpha: float) -> None:
            eased = rate_functions.ease_out_cubic(alpha)
            shown = final.copy() if alpha >= 1 else self.value_line(start + (end - start) * eased, size)
            self.show_value(m, shown, top + DOWN * 0.15 * (1 - eased), x)
            m.set_opacity(min(1.0, alpha / self.fade_share))

        return [UpdateFromAlphaFunc(line, count, rate_func=linear)]
