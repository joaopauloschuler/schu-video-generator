"""``stat``: one big number that counts up, with a label, a context line and a comparison."""

from typing import Any

from vidgen.api import *

from .chart_numbers import UnchangedFloat
from .key_number import KeyNumber, StatComparison


@scene("stat")
class Stat(KeyNumber, NarratedScene):
    """Beat 1 reveals the icon, the value (counting up) and the label; beat 2 the comparison and
    the context line (everything in beat 1 when there is only one); further beats hold.

    Action targets: ``icon``, ``value``, ``label``, ``comparison``, ``context`` (those present).
    """

    outro = 0.5
    target_patterns = ("icon", "value", "label", "comparison", "context")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """The parts the stat has, top to bottom."""
        present = {"icon": params.icon, "value": True, "label": params.label, "comparison": params.comparison, "context": params.context}
        return [name for name, there in present.items() if there]

    class Params(SceneParams):
        value: UnchangedFloat
        """The number shown."""
        label: TranslatableStr = ""
        """What the number is, under it (e.g. 'of developers use AI tools')."""
        context: TranslatableStr = ""
        """A smaller line at the bottom: period, population, source."""
        prefix: TranslatableStr = ""
        """Before the number, same size (e.g. '$')."""
        suffix: TranslatableStr = ""
        """After the number, same size (e.g. '%', 'x', 'k')."""
        unit: TranslatableStr = ""
        """After the number, smaller, on its baseline (e.g. 'ms', 'users')."""
        decimals: int | None = Field(default=None, ge=0, le=6)
        """Decimals shown (also while counting); default: what value and comparison need,
        up to 2, or up to 6 when 2 would show a false zero, whole number or equality, or be over
        5% off. A number that 6 decimals cannot show is written as 1.6 × 10⁻¹⁹ (never when this is set)."""
        thousands: TranslatableStr | None = Field(default=None, max_length=2)
        """Thousands separator: ',', '.', ' ', \"'\" or '' for none; default: the video's (number_marks, language)."""
        decimal_mark: TranslatableStr | None = Field(default=None, min_length=1, max_length=1)
        """Decimal mark: '.' or ','; default: the video's (number_marks, language)."""
        count: bool = True
        """Count up to the value in beat 1; false: the value fades in."""
        count_from: UnchangedFloat | None = None
        """Where the count starts; default 0, or the comparison value with kind: before."""
        comparison: StatComparison | None = None
        """Optional value to compare with: a number or {value, label, kind, word, delta, points_unit, better}."""
        icon: IconName | None = None
        """Optional icon above the number."""
        icon_color: ThemeColor = "primary"
        """Icon color."""
        color: ThemeColor = "primary"
        """Color of the number (prefix, suffix and unit too)."""
        label_color: ThemeColor = "text"
        """Label color."""
        context_color: ThemeColor = "dim"
        """Context line color."""
        comparison_color: ThemeColor = "dim"
        """Color of the comparison text ('vs 12% last year')."""
        good_color: ThemeColor = "tertiary"
        """Change chip color when the change goes the better way."""
        bad_color: ThemeColor = "accent"
        """Change chip color when the change goes the worse way."""
        neutral_color: ThemeColor = "dim"
        """Change chip color for no change or better: neither."""
        size: ThemeSize | None = None
        """Number size; default 3x the theme's title size (shrunk to fit the frame)."""
        label_size: ThemeSize = "subtitle"
        """Label text size."""
        context_size: ThemeSize = "caption"
        """Context line text size."""
        comparison_size: ThemeSize = "body"
        """Comparison text size."""

        @model_validator(mode="after")
        def _separators(self) -> SceneParams:
            if self.thousands and self.thousands == self.decimal_mark:
                raise ValueError(f"thousands and decimal_mark are both {self.decimal_mark!r}")
            if any(c.isdigit() for c in (self.thousands or "") + (self.decimal_mark or "")):
                raise ValueError("thousands and decimal_mark cannot be digits")
            return self

        def marks(self) -> NumberMarks:
            """The marks given, the others those of the video; a mark of the video that is the
            one given for the other place becomes ``,`` or ``.``, whichever is free."""
            decimal, thousands = active_number_marks()
            if self.decimal_mark is not None:
                decimal = self.decimal_mark
            if self.thousands is not None:
                thousands = self.thousands
            if decimal == thousands:
                free = "." if decimal == "," else ","
                decimal, thousands = (decimal, free) if self.thousands is None else (free, thousands)
            return NumberMarks(decimal, thousands)

    #: Default number size relative to the theme's ``title`` size.
    value_scale = 3.0
    #: Space above each part (Manim units; x ``portrait_growth`` in a vertical frame).
    gaps = {"value": 0.35, "label": 0.4, "comparison": 0.45, "context": 0.4}
    #: In a vertical frame the gaps grow by this factor (the frame has height to spare).
    portrait_growth = 1.3
    #: Height of the icon in Manim units (the frame's shorter side is 8).
    icon_height = 1.1

    def marks(self) -> NumberMarks:
        """The marks of the params, else the video's."""
        return self.params.marks()

    def start_value(self) -> float:
        """Where the count starts: ``count_from``, else as :meth:`KeyNumber.start_value`."""
        given = self.params.count_from
        return super().start_value() if given is None else given

    def construct(self) -> None:
        p = self.params
        area = self.safe_area
        width = area.width * (1.0 if self.is_portrait else 0.86)
        wanted = float(self.theme.size(p.size)) if p.size is not None else self.value_scale * float(self.theme.size("title"))
        start = self.first_value()
        widest = max((self.value_line(v, wanted) for v in (start, p.value)), key=lambda m: m.width)
        size = wanted * min(1.0, area.width * 0.92 / widest.width, area.height * 0.42 / widest.height)
        value = self.value_line(p.value, size)

        parts: list[tuple[str, Mobject]] = []
        if p.icon:
            parts.append(("icon", icon(p.icon, color=p.icon_color, height=self.icon_height, theme=self.theme)))
        parts.append(("value", value))
        if p.label:
            parts.append(("label", fit_text(p.label, width, area.height * 0.22, size=p.label_size, color=p.label_color)))
        if p.comparison is not None:
            parts.append(("comparison", self.comparison_row(width)))
        if p.context:
            parts.append(("context", fit_text(p.context, width, area.height * 0.14, size=p.context_size, color=p.context_color)))
        card = VGroup(*[m for _, m in parts])
        for (_, above), (name, below) in zip(parts, parts[1:]):
            below.next_to(above, DOWN, buff=self.gaps[name] * (self.portrait_growth if self.is_portrait else 1.0))
        natural = card.width
        place(card, area, max_scale=1.0)
        size *= card.width / natural if natural > 0 else 1.0
        final = value.copy()  # the layout shows the final value; the count starts elsewhere

        targets: dict[str, Target] = {}
        for name, mob in parts:
            entrance = {"icon": lambda m=mob: [FadeIn(m, scale=0.6)], "value": lambda: self.value_entrance(value, final, start, size)}.get(
                name, lambda m=mob: [FadeIn(m, shift=UP * 0.15)]
            )
            targets[name] = self.target(name, mob, entrance=entrance)
        if start != p.value:  # registered at full look; until its entrance it shows the start value
            self.show_value(value, self.value_line(start, size), final.get_top(), final.get_x())

        def lagged(names: list[str], lag: float) -> list[Animation]:  # entrance(): never twice
            anims = [AnimationGroup(*self.entrance(targets[n])) for n in names if n in targets and not self.is_shown(targets[n])]
            return [LaggedStart(*anims, lag_ratio=lag)] if anims else []

        steps: list = [lambda: lagged(["icon", "value", "label"], 0.25)]
        if "comparison" in targets or "context" in targets:
            steps.append(lambda: lagged(["comparison", "context"], 0.3))
        self.reveal(steps, fraction=0.75, cap=2.0)
        self.finish()
