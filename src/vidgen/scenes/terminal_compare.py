"""Two saved terminal sessions, played and compared one command at a time."""

from dataclasses import dataclass
from itertools import zip_longest
from math import ceil
from typing import Any

from vidgen.api import *

from .code import mono_metrics, readable_band, text_canvas, warn_placeholders
from .terminal_transcript import ComparisonParams, StepComparison, TranscriptSource


@dataclass(frozen=True)
class _Row:
    """One physical row across both panels, including padding on the shorter side."""

    field: str
    differs: bool
    left: str | None
    right: str | None


def _wrapped(step: StepComparison, params: ComparisonParams, columns: int) -> list[_Row]:
    def pieces(source: TranscriptSource, text: str | None) -> list[str]:
        if text is None:
            return []
        if row.field == "command":
            prefix = source.prompt if row.number == 1 else source.continuation or ""
            text = prefix + text
        text, _ = drawable_text(text, keep_format=True)
        # Show control characters literally, without passing a NUL or a carriage return to Pango.
        line = text.removesuffix("\n").expandtabs(4)
        line = "".join(c if c.isprintable() else repr(c)[1:-1] for c in line)
        return [line[i:i + columns] for i in range(0, len(line), columns)] or [""]

    rows = []
    for row in step.rows:
        pairs = zip_longest(pieces(params.left, row.left), pieces(params.right, row.right))
        rows.extend(_Row(row.field, row.differs, left, right) for left, right in pairs)
    return rows


def _status(step: StepComparison) -> tuple[str, str]:
    """Describe the text comparison and the independent exit evidence."""
    fields = [name for name in step.differences if name != "exit_code"]
    state = step.exit_status
    expected = step.expected_exit_code

    def code(number: int | None) -> str:
        return "unknown" if number is None else str(number)

    if step.left is None or step.right is None:
        text = "Missing step in A" if step.left is None else "Missing step in B"
        side = step.left or step.right
        detail = f"Exit {code(side.exit_code)}"
    else:
        text = "Different " + ", ".join(fields) if fields else "Text matches"
        detail = f"Exit {code(step.left.exit_code)}"
        if state == "different":
            label = "Exit codes" if None in (step.left.exit_code, step.right.exit_code) else "Exits differ"
            detail = f"{label} · A {code(step.left.exit_code)} · B {code(step.right.exit_code)}"
        elif state in ("nonzero", "expected", "unexpected"):
            detail += f" ({state})"
    if expected is not None and state != "expected":
        detail += f" · expected {expected}"
    if "stderr" not in fields and any(side and side.stderr for side in (step.left, step.right)):
        detail += " · stderr present"
    return text, detail


def _row_frames(rows: list[_Row], frames: int, capacity: int) -> tuple[list[int], int]:
    """Choose row start frames and how long to animate. Leave a quarter of the slot for the result when possible."""
    if len(rows) > frames * capacity:
        raise VidgenError(f"{len(rows)} wrapped rows need at least {ceil(len(rows) / capacity)} frames "
                          f"({frames} available). Lengthen the beat or scene, or split the transcript.")
    inputs = sum(row.field in ("preamble", "command") for row in rows)
    outputs = len(rows) - inputs
    # Reserve time for typing even with a long output. If there is only one frame for
    # the end of the command and start of its output they share it, in that order.
    command_frames, output_frames = ceil(inputs / capacity), ceil(outputs / capacity)
    active = min(frames, max(round(frames * 0.75), command_frames + output_frames))
    if outputs and command_frames + output_frames <= active:
        split = min(active - output_frames, max(command_frames, round(active * 0.55)))
        starts = [i * split // inputs for i in range(inputs)]
        starts += [split + i * (active - split) // outputs for i in range(outputs)]
    else:
        starts = [i * active // len(rows) for i in range(len(rows))]
    return starts, active


@scene("terminal_compare")
class TerminalCompare(NarratedScene):
    """Replay two saved sessions in sync. Highlight differing lines and report recorded exits.

    Step i plays at beat i. Extra steps share beats evenly. A silent scene spreads the
    steps over its duration. The panels stack in portrait. Commands are never run.
    """

    outro = 0.5
    takes_reveals = False   # its steps are written per beat
    target_patterns = ("title", "left", "right")

    class Params(ComparisonParams):
        title: TranslatableWords = ""
        """Optional heading above the panels."""
        size: ThemeSize = "caption"
        """Terminal text size (at least the readable minimum). Long lines wrap."""

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """The optional title and the two labelled frames."""
        return (["title"] if params.title else []) + ["left", "right"]

    @classmethod
    def validate_project(cls, params: Any, project: Any) -> list[str]:
        """Read both sources and check expected step numbers in this project."""
        problems = super().validate_project(params, project)
        try:
            params.compare(project)
        except VidgenError as error:
            problems.append(str(error))
        return problems

    def construct(self) -> None:
        try:
            steps = self.params.compare(self.project)
        except VidgenError as error:
            raise VidgenError(f"scene '{self.spec.id}': {error}") from None
        self._warn_placeholders(steps)
        self._layout()
        self._history = VGroup()
        self._status = VGroup()
        self._display = VGroup(self._history, self._status)
        self.add(self._display)
        plan = self.step_plan(len(steps))
        for i, seconds in self.timeline():
            frames = max(1, round(seconds * config.frame_rate))
            self.settle_steps([lambda k=k: self._step_animation(steps[k], len(steps)) for k in plan[i].settled])
            indices = plan[i].own
            if len(indices) > frames:
                raise VidgenError(f"scene '{self.spec.id}': {len(indices)} steps in {frames} frames. "
                                  "Lengthen the beat or scene, or add beats.")
            for k, index in enumerate(indices):
                start, end = (round(j * frames / len(indices)) for j in (k, k + 1))
                self.play(self._step_animation(steps[index], len(steps), end - start, index == indices[-1]))
        self.finish()

    def _warn_placeholders(self, steps: list[StepComparison]) -> None:
        """The scene's one warning about emoji drawn as a placeholder."""
        fields = []
        for side in ("left", "right"):
            source = getattr(self.params, side)
            fields += [(f"{side}.{name}", drawable_text(getattr(source, name) or "")[1]) for name in ("prompt", "continuation")]
            for step in steps:
                for row in step.rows:
                    placeholders = drawable_text(getattr(row, side) or "")[1]
                    fields.append((f"{side} step {step.number} {row.field}", [(row.number, emoji) for _, emoji in placeholders]))
        warn_placeholders(self.spec.id, fields)

    def _layout(self) -> None:
        body = self.safe_area
        if self.params.title:
            title = chart_title(self.params.title, area=body)
            self.target("title", title)
            self.add(title)
            body = body.below(title, gap=0.35)
        self._font = self.theme.font_for("code")
        self._size = max(readable_size(self._font), float(self.theme.size(self.params.size)))
        advance, pitch = mono_metrics(self._font)
        self._advance, self._pitch = self._size * advance, self._size * pitch
        footer = body.below(body.y0 + (1.3 if self.is_portrait else 1.0))
        self._summary, self._detail = footer.rows(2, gap=0.08)
        panels = body.above(footer.y1, gap=0.25).split(2)
        self._text_areas = [self._panel(panels[0], "left", "A", "primary"), self._panel(panels[1], "right", "B", "secondary")]
        self._columns = int(self._text_areas[0].width / self._advance)
        self._capacity = int(self._text_areas[0].height / self._pitch)
        if self._columns < 1 or self._capacity < 1:
            raise VidgenError(f"scene '{self.spec.id}': no room for terminal text. Reduce size or leave more space for the panels.")

    def _panel(self, area: Region, side: str, letter: str, color: str) -> Region:
        ink = self.theme.color(color)
        frame = RoundedRectangle(width=area.width, height=area.height, corner_radius=0.15,
                                 stroke_color=ink, stroke_opacity=0.55, stroke_width=2,
                                 fill_color=self.theme.color("surface"), fill_opacity=1).move_to(area.center)
        inner = area.inset(0.2, 0.14)
        head = inner.above(inner.y1 - 0.52)
        name = getattr(self.params, side).label
        label = fit_text(f"{letter}  ·  {name}", head.width, head.height, size="body", color=color, weight=BOLD, terms=False)
        readable_band(self, [label], ink, (0.0,))
        place(label, head, fit="none", align="left")
        rule = Line(head.point("bottom_left"), head.point("bottom_right"), color=ink, stroke_width=2, stroke_opacity=0.5)
        rule.shift(DOWN * 0.1)
        panel = VGroup(frame, label, rule)
        self.target(side, panel)
        self.add(panel)
        return inner.below(rule, gap=0.12)

    def _append_row(self, row: _Row) -> list[Text]:
        if len(self._history) == self._capacity:
            # Cairo still holds references to the glyphs from the animation's first frame.
            self._history.remove(self._history[0].set_opacity(0))
            self._history.shift(UP * self._pitch)
        pair = VGroup()
        texts = []
        ink = {"command": "primary", "stderr": "accent"}.get(row.field, "text")
        band = self.theme.color("accent")
        for area, line in zip(self._text_areas, (row.left, row.right)):
            y = area.y1 - (len(self._history) + 0.5) * self._pitch
            if row.differs:
                pair.add(Rectangle(width=area.width + 0.16, height=self._pitch, stroke_width=0,
                                   fill_color=band, fill_opacity=0.16).move_to([area.center[0], y, 0]))
            if line and line.strip():
                indent = (len(line) - len(line.lstrip())) * self._advance
                with text_canvas([line], self._size):
                    text = self.text(line, self._size, ink, font=self._font, terms=False, disable_ligatures=line.isascii())
                shrink_to_fit(text, area.width - indent, self._pitch * 0.92)
                text.move_to([area.x0 + indent, y, 0], aligned_edge=LEFT)
                texts.append(text)
        readable_band(self, texts, band, (0.16 if row.differs else 0.0,))
        self._history.add(pair.add(*texts))
        return texts

    def _step_animation(self, step: StepComparison, total: int, frames: int | None = None, last: bool = True) -> Animation:
        """One step's rows typed and printed, then its result, in ``frames`` (default: as many as it has rows)."""
        rows = _wrapped(step, self.params, self._columns)
        frames = max(len(rows), 1) if frames is None else frames
        try:
            starts, active = _row_frames(rows, frames, self._capacity)
        except VidgenError as error:
            raise VidgenError(f"scene '{self.spec.id}', step {step.number}: {error}") from None
        self._status.set_opacity(0)
        self._status.remove(*self._status.submobjects)
        title, detail = _status(step)
        heading = fit_text(f"Step {step.number} / {total}  ·  {title}", self._summary.width, self._summary.height,
                           size="body", weight=BOLD, terms=False)
        note = fit_text(detail, self._detail.width, self._detail.height, size="caption", terms=False)
        result = VGroup(heading.move_to(self._summary.center), note.move_to(self._detail.center))
        shown = 0
        typing: list[Text] = []

        def advance(_display: Mobject, alpha: float) -> None:
            nonlocal shown, typing
            frame = min(active - 1, int(alpha * duration * config.frame_rate + 1e-6))
            while shown < len(rows) and starts[shown] <= frame:
                for text in typing:
                    text.set_fill(opacity=1)
                row = rows[shown]
                texts = self._append_row(row)
                typing = texts if row.field == "command" else []
                shown += 1
            if typing:
                start = starts[shown - 1]
                end = starts[shown] if shown < len(rows) else active
                for text in typing:
                    count = ceil(len(text) * (frame + 1 - start) / (end - start))
                    for index, glyph in enumerate(text):
                        glyph.set_fill(opacity=float(index < count))
            if frame == active - 1 and not self._status.submobjects:
                self._status.add(result)

        # Manim rounds play up to whole frames. Let timeline hold the final result and run actions.
        duration = max(1, (active if last else frames) - 0.01) / config.frame_rate
        return UpdateFromAlphaFunc(self._display, advance, rate_func=linear, run_time=duration)
