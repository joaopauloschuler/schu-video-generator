"""``table``: a header and rows of cells, fitted to the frame and revealed row by row."""

import logging
import math
import re
from collections.abc import Callable, Sequence
from typing import Any, Literal, NamedTuple

import numpy as np

from vidgen.api import *

from .actions import dim_to
from .baselines import text_baseline
from .chart_data import MAX_TABLE_ROWS, DataParam

log = logging.getLogger("vidgen.scenes")

Align = Literal["auto", "left", "center", "right"]
#: Text, a number, or a mark (``yes``: a check, ``no``: an x).
Cell = TranslatableStr | int | float | bool
#: A piece of a cell that no line break divides: a narrow no-break space (U+202F) groups digits.
_WORD = re.compile(r"[\S\u202f]+")
#: A text cell that reads as a number: "84.2", "−3", "12 %".
_NUMBER = re.compile(r"[-+−±]?\d[\d.,]*\s?%?")
_HIGHLIGHT = re.compile(r"(row|col)(?:(\d+)|:(.+))", re.DOTALL)


class _Fit(NamedTuple):
    """A layout of the table at one font size (see ``Table._fit``)."""

    size: float
    widths: list[float]
    fits: bool


def is_number(value: Any) -> bool:
    """Whether a cell holds a number (``True``/``False`` do not count)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@scene("table")
class Table(NarratedScene):
    """``reveal: per_beat`` (default): the header (with title and caption) and row 1 appear at
    beat 1, row *i* at beat *i*; with more rows than beats they are spread evenly, extra beats
    hold. ``reveal: all``: the whole table in beat 1.

    The table is fitted to the space under the title: the largest text size up to ``size``
    at which it fits, wrapping text columns (numbers never wrap) before going below the
    readable minimum; a table that does not fit even then is scaled down (with a warning
    suggesting to split it).

    A cell ``yes`` / ``no`` is drawn as a check or x mark. With ``highlight`` set, a last step
    lays a band behind that row or column and dims the others; the header row and the first
    column, which name the values, stay undimmed.

    Action targets: ``title``, ``header``, ``row<N>``, ``row:<first cell>``, ``col<N>``,
    ``col:<header>``, ``cell<R>.<C>`` (1-based; rows count below the header) and ``caption``.
    """

    outro = 0.5
    inline_marks = ("title", "header", "rows", "caption")
    target_patterns = ("title", "header", "row<N>", "row:<first cell>", "col<N>", "col:<header>", "cell<R>.<C>", "caption")

    @classmethod
    def target_names(cls, params: Any) -> list[str]:
        """The targets in reading order: title, header, rows, columns, cells, caption."""
        names = ["title"] if params.title else []
        names += ["header"] if params.header else []
        texts = params.texts()
        for r, row in enumerate(texts, start=1):
            names += [f"row{r}"] + labelled("row", row[0])
        for c in range(1, params.column_count() + 1):
            names += [f"col{c}"] + (labelled("col", params.header[c - 1]) if params.header else [])
        names += [f"cell{r}.{c}" for r in range(1, len(texts) + 1) for c in range(1, params.column_count() + 1)]
        return names + (["caption"] if params.caption else [])

    class Params(SceneParams):
        rows: list[list[Cell]] = Field(min_length=1, max_length=MAX_TABLE_ROWS)
        """The body rows (up to 30), each a list of cells: text, numbers, or yes / no (a check or x mark; not in the first column, which names the rows; quoted "yes" is text); $formula$, `code` and **bold** are drawn."""
        header: list[TranslatableStr] = Field(default_factory=list)
        """Column headings (optional); sets the number of columns; $formula$, `code` and **bold** are drawn."""
        data: DataParam = None
        """Read header and rows from a CSV file instead: {file, columns: [...]} name its columns (default: all); where, first and last choose rows."""
        title: TranslatableWords = ""
        """Title above the table; $formula$, `code` and **bold** are drawn."""
        caption: TranslatableWords = ""
        """Note under the table (e.g. the source); $formula$, `code` and **bold** are drawn."""
        align: Align | list[Align] = "auto"
        """Alignment of every column or one per column: auto (numbers right, marks centred, text left), left, center, right."""
        number_format: str | list[str | None] | None = None
        """Python format for numbers ('{:,.1f}', '{:.0%}', '${:,.0f}'), one for all or one per column; default: the decimals each column needs (up to 4; longer numbers: 2, or more so that none reads as a false 0 or like a different one), with thousands separators unless all are whole numbers from 1000 to 2100 (years)."""
        reveal: Literal["per_beat", "all"] = "per_beat"
        """per_beat: header and row 1 in beat 1, then one row per beat; all: everything in beat 1."""
        highlight: TextRef | None = None
        """A row or column emphasised in a last step (a band behind it, the others dim): row<N>, row:<first cell>, col<N> or col:<header>."""
        highlight_color: ThemeColor = "highlight"
        """Colour of the highlight's band."""
        yes_color: ThemeColor = "tertiary"
        """Colour of the check marks (yes cells)."""
        no_color: ThemeColor = "accent"
        """Colour of the x marks (no cells)."""
        zebra: bool = True
        """Stripe every other row with stripe_color."""
        color: ThemeColor = "text"
        """Cell text colour."""
        header_color: ThemeColor = "primary"
        """Header text and rule colour."""
        stripe_color: ThemeColor = "surface"
        """Colour of the zebra stripes."""
        rule_color: ThemeColor = "dim"
        """Colour of the thin rule under the last row."""
        title_color: ThemeColor = "text"
        """Title colour."""
        caption_color: ThemeColor = "dim"
        """Caption colour."""
        size: ThemeSize = "body"
        """Cell text size (text columns wrap and the size is reduced, not below the readable minimum, to fit)."""
        title_size: ThemeSize = "heading"
        """Title size."""
        caption_size: ThemeSize = "caption"
        """Caption size."""

        @field_validator("rows", mode="before")
        @classmethod
        def _cells(cls, value: Any) -> Any:
            for i, row in enumerate(value if isinstance(value, list) else []):
                for j, cell in enumerate(row if isinstance(row, list) else []):
                    if isinstance(cell, bool):
                        if j == 0 and len(row) > 1:
                            raise ValueError(f"rows[{i}][0]: YAML reads unquoted yes, no, on, off, true and false as a check or x mark ({cell!r}), but the first column names the rows; quote it (\"no\") to keep it as text")
                        continue
                    if cell is None:
                        raise ValueError(f"rows[{i}][{j}]: {cell!r} is not text or a number (quote it, or use \"\" for an empty cell)")
                    refuse_changed_number(cell, f"rows[{i}][{j}]")
            return value

        @field_validator("number_format")
        @classmethod
        def _formats(cls, value: Any) -> Any:
            for fmt in value if isinstance(value, list) else [value]:
                if fmt is not None:
                    check_format(fmt)
            return value

        @model_validator(mode="after")
        def _shape(self) -> SceneParams:
            n = self.column_count()
            source = f"the header has {n}" if self.header else f"row 1 has {n}"
            if n < 1:
                raise ValueError("a table needs at least one column")
            if n > 8:
                raise ValueError(f"at most 8 columns ({source}); split the table")
            for i, row in enumerate(self.rows):
                if len(row) != n:
                    raise ValueError(f"rows[{i}] has {len(row)} cells, expected {n} ({source})")
            for name in ("align", "number_format"):
                value = getattr(self, name)
                if isinstance(value, list) and len(value) != n:
                    raise ValueError(f"{name} has {len(value)} entries, expected one per column ({n})")
            self.highlighted()
            return self

        def column_count(self) -> int:
            """Number of columns (from the header, else the first row)."""
            return len(self.header) if self.header else len(self.rows[0])

        def numeric(self, column: int) -> bool:
            """Whether every non-empty cell of a column is a number; one in marks (``**84.2**``) makes the
            texts beside it numbers too, as a CSV column with it is read as text."""
            cells = [row[column] for row in self.rows if row[column] != ""]
            texts = [c for c in cells if not is_number(c)]
            if not texts or any(isinstance(c, bool) for c in texts):
                return bool(cells) and not texts
            shown = [plain_text(c) for c in texts]
            return shown != texts and all(_NUMBER.fullmatch(text) for text in shown)

        def only_marks(self, column: int) -> bool:
            """Whether every non-empty cell of a column is a check or x mark."""
            cells = [row[column] for row in self.rows if row[column] != ""]
            return bool(cells) and all(isinstance(c, bool) for c in cells)

        def alignment(self, column: int) -> str:
            """``left``, ``center`` or ``right`` for a column (``auto``: numbers right, marks centred)."""
            a = self.align[column] if isinstance(self.align, list) else self.align
            if a != "auto":
                return a
            return "right" if self.numeric(column) else "center" if self.only_marks(column) else "left"

        def highlighted(self) -> tuple[Literal["row", "col"], int] | None:
            """The row or column ``highlight`` names, 0-based; a ``ValueError`` when it names none or several."""
            ref = self.highlight
            if ref is None:
                return None
            m = _HIGHLIGHT.fullmatch(ref)
            if m is None:
                raise ValueError(f"highlight {ref!r}: use row<N>, row:<first cell>, col<N> or col:<header>")
            kind, number, label = m.groups()
            noun = "row" if kind == "row" else "column"
            labels = [row[0] for row in self.texts()] if kind == "row" else self.header
            count = len(self.rows) if kind == "row" else self.column_count()
            found = [i for i in range(count) if (i == int(number) - 1 if number else labels[i : i + 1] == [label])]
            if not found:
                raise ValueError(f"highlight {ref!r}: no such {noun} ({noun}s: {', '.join(filter(None, labels)) or f'1..{count}'})")
            if len(found) > 1:
                raise ValueError(f"highlight {ref!r}: names several {noun}s; use {' or '.join(f'{kind}{i + 1}' for i in found)}")
            return kind, found[0]

        def texts(self, marks: NumberMarks = ENGLISH_MARKS) -> list[list[str]]:
            """Every body cell's text as shown: numbers formatted per column, ``""`` for a check
            or x mark. With English marks the first cells name the rows, in every video."""
            return [["" if isinstance(cell, bool) else cell for cell in row] for row in self.shown_cells(marks)]

        def shown_cells(self, marks: NumberMarks = ENGLISH_MARKS) -> list[list[str | bool]]:
            """Every body cell as drawn: its text (numbers formatted per column), or ``True`` /
            ``False`` for a check / x mark."""
            n = self.column_count()
            formats: list[str | None] = self.number_format if isinstance(self.number_format, list) else [self.number_format] * n
            for c in range(n):
                if formats[c] is None:
                    formats[c] = honest_format([row[c] for row in self.rows if is_number(row[c])] or [0], years=True)
            return [[format_value(cell, formats[c], marks=marks) if is_number(cell) else cell for c, cell in enumerate(row)] for row in self.rows]

    #: Cell padding as multiples of the text's cap height (horizontal, vertical).
    pad_x = 0.75
    pad_y = 0.62
    #: Body cells up to this many characters are never wrapped (longer ones wrap at spaces).
    unbroken = 16
    #: Size of a check or x mark relative to the cell text.
    mark_scale = 0.9
    #: Opacity of the highlight's band (faint enough to read the text on it) and of what it dims.
    band_opacity = 0.18
    dimmed_opacity = 0.45
    #: In a vertical frame rows get this much more vertical padding (the frame has height to spare).
    portrait_padding = 1.4
    #: Largest share of the safe width a table spreads to when its natural width is smaller.
    spread = 0.8
    #: Font sizes tried, as shares of ``size``, before falling back to the readable minimum.
    shrink_steps = (1.0, 0.92, 0.85, 0.78, 0.72, 0.66, 0.6)

    def construct(self) -> None:
        p = self.params
        area = self.safe_area
        title = None
        if p.title:
            title = chart_title(p.title, size=p.title_size, color=p.title_color, area=self.safe_area, rich=True)   # header band, 1.3x in a vertical frame
            area = area.below(title, gap=0.45)
        caption = None
        if p.caption:
            caption = fit_text(p.caption, area.width, area.height * 0.15, size=p.caption_size, color=p.caption_color, rich=True)
            place(caption, area, fit="none", align="bottom")
            area = area.above(caption, gap=0.3)
        table = self._build(area)
        if caption is not None:
            self._tuck(table["group"], caption)
        self._steps(table, title, caption)

    #: Largest gap between a table and its caption; a short table takes its caption along.
    caption_gap = 0.45

    def _tuck(self, group: Mobject, caption: Mobject) -> None:
        """Lift the caption to just under a table that does not fill its area, and centre the
        two together in the space they had (a caption at the frame's bottom, far from a short
        table, reads as a footer of the whole video)."""
        lift = (group.get_bottom()[1] - caption.get_top()[1]) - self.caption_gap
        if lift > 0.05:
            caption.shift(UP * lift)
            group.shift(DOWN * lift / 2)
            caption.shift(DOWN * lift / 2)

    # ----- fitting ---------------------------------------------------------------------------

    def _widths(self, size: float, width: float, whole_code: bool = True) -> _Fit:
        """Column widths at font ``size`` within ``width``: natural (one line per cell) when
        that fits; else columns share the width (water-filling: a column that needs less than
        its share keeps its natural width) and wrap, never narrower than their longest word or
        number (headings of number columns wrap too), nor than their longest `` `code` `` if ``whole_code``."""
        p = self.params
        cap = self.text("H", size=size).height
        pad = 2 * self.pad_x * cap
        body = p.shown_cells(active_number_marks())
        n = p.column_count()

        def cells(c: int) -> list[tuple[str | bool, bool]]:  # (cell, bold) of every cell of a column
            return ([(p.header[c], True)] if p.header else []) + [(row[c], False) for row in body]

        natural = [max(self._line_width(t, size, bold) for t, bold in cells(c)) + pad for c in range(n)]
        if sum(natural) <= width:
            return _Fit(size, natural, True)
        # headings wrap at any space; short body cells ('1920 x 1080') and numbers stay whole
        floor = [
            max(
                self._word_width(t, size, bold, whole_code) if isinstance(t, str) and (bold or len(plain_text(t)) > self.unbroken)
                else self._line_width(t, size, bold)
                for t, bold in cells(c)
            ) + pad
            for c in range(n)
        ]
        widths = list(natural)
        pool, left = set(range(n)), width
        while pool:  # water-filling: a column needing less than a fair share keeps its natural
            share = left / len(pool)  # width, one that cannot go below its floor gets the floor
            settled = {c: natural[c] for c in pool if natural[c] <= share} or {c: floor[c] for c in pool if floor[c] >= share}
            if not settled:
                for c in pool:
                    widths[c] = share
                break
            for c, w in settled.items():
                widths[c] = w
            pool -= set(settled)
            left -= sum(settled.values())
        return _Fit(size, widths, sum(widths) <= width * 1.001)

    #: Font size at which one-line widths are measured once, then scaled (widths are linear in
    #: the size; building a ``Text`` per cell, size and wrap candidate took over a minute for
    #: a 24-row table).
    measure_size = 40.0

    def _mark(self, yes: bool, size: float) -> Mobject:
        """The check (``yes``) or x mark that suits cell text of ``size``."""
        color = self.params.yes_color if yes else self.params.no_color
        return icon("check" if yes else "x", size=size * self.mark_scale, color=color, theme=self.theme)

    def _line_width(self, cell: str | bool, size: float, bold: bool = False) -> float:
        """Width of a cell's text on one line at ``size``, or of its mark."""
        if isinstance(cell, str) and not cell.strip():
            return 0.0
        cache = self.__dict__.setdefault("_widths_at", {})
        key = (cell, bold)
        if key not in cache:
            weight = BOLD if bold else NORMAL
            if isinstance(cell, bool):
                drawn = self._mark(cell, self.measure_size)
            elif plain_text(cell) == cell:
                drawn = self.text(cell, size=self.measure_size, weight=weight)
            else:
                drawn = fit_text(cell, math.inf, size=self.measure_size, weight=weight, rich=True)
            cache[key] = drawn.width
        return cache[key] * size / self.measure_size

    def _word_width(self, cell: str, size: float, bold: bool, whole_code: bool) -> float:
        """Width at ``size`` of the widest piece of ``cell`` that no line break divides: a word, a
        formula or, with ``whole_code``, a piece of code."""
        if plain_text(cell) == cell:
            return max((self._line_width(word, size, bold) for word in _WORD.findall(cell)), default=0.0)
        cache = self.__dict__.setdefault("_word_widths_at", {})
        key = (cell, bold, whole_code)
        if key not in cache:
            font: dict[str, Any] = {"size": self.measure_size, "weight": BOLD if bold else NORMAL, "rich": True}
            cache[key] = widest_piece(cell, **font) if whole_code else measure_text(cell, 0.01, **font).width   # there a line per word
        return cache[key] * size / self.measure_size

    def _fit(self, area: Region) -> tuple[_Fit, VGroup, dict[str, Any]]:
        """The largest size (from :attr:`shrink_steps`, then the readable minimum) at which the
        table fits ``area``; below that it is built at the readable size and scaled to fit."""
        wanted = float(self.theme.size(self.params.size))
        floor = min(wanted, readable_size())
        sizes = sorted({max(floor, wanted * f) for f in self.shrink_steps} | {floor}, reverse=True)
        for size, whole_code in [*((size, True) for size in sizes), (floor, False)]:   # code breaks before the text gets unreadable
            fit = self._widths(size, area.width, whole_code)
            if fit.fits:
                group, parts = self._layout(fit)
                if group.height <= area.height:
                    return fit, group, parts
        fit = self._widths(floor, area.width, whole_code=False)
        group, parts = self._layout(fit)
        before = group.width
        shrink_to_fit(group, area.width, area.height)
        shown = floor * group.width / before if before else floor
        p = self.params
        log.warning(
            "scene '%s': the table (%d rows x %d columns) does not fit this frame at the readable size; text scaled to %.0f pt "
            "(lint min_font): split it into smaller tables or drop columns",
            self.spec.id, len(p.rows), p.column_count(), shown,
        )
        return fit, group, parts

    # ----- building --------------------------------------------------------------------------

    def _build(self, area: Region) -> dict[str, Any]:
        fit, group, parts = self._fit(area)
        natural = group.width
        target = min(area.width * self.spread, area.width)
        if natural < target and not self.is_portrait:  # a narrow table: spread its columns a little
            fit = fit._replace(widths=[w * min(target / natural, 1.25) for w in fit.widths])
            group, parts = self._layout(fit)
            shrink_to_fit(group, area.width, area.height)
        group.move_to(area.center)
        return {**parts, "group": group}

    def _layout(self, fit: _Fit) -> tuple[VGroup, dict[str, Any]]:
        """Cells, stripes and rules at ``fit``; returns everything in one group (to position it)
        and the parts by role: ``header`` (cells), ``rows`` (cells per row), ``stripes`` (per
        row or ``None``), ``row_boxes``, ``col_boxes``, ``cell_boxes``, ``rules``."""
        p = self.params
        size, widths = fit.size, fit.widths
        cap = self.text("H", size=size).height
        probe = fit_text("x\nx", 100, size=size)
        pitch = probe[0].get_y() - probe[1].get_y()
        descent = cap * 0.32
        pad_x, pad_y = self.pad_x * cap, self.pad_y * cap * (self.portrait_padding if self.is_portrait else 1.0)
        n = len(widths)
        lefts = np.cumsum([0.0, *widths[:-1]])
        total_w = float(sum(widths))

        def row_cells(contents: Sequence[str | bool], top: float, header: bool) -> tuple[list[Mobject | None], float]:
            cells: list[Mobject | None] = []
            lines = 1
            baseline = top - pad_y - cap
            for c, content in enumerate(contents):
                if isinstance(content, str) and not content.strip():
                    cells.append(None)
                    continue
                align = p.alignment(c)
                if isinstance(content, bool):   # centred on the capitals of the row's first line
                    block = self._mark(content, size).set_y(baseline + cap / 2)
                    ink = VGroup(*block[1:])    # without the icon's box, wider than the mark
                else:
                    block = ink = fit_text(  # wrapping may use a little of the padding: measured widths differ slightly
                        content, max(widths[c] - 1.8 * pad_x, cap), size=size, align=align,
                        color=p.header_color if header else p.color, weight=BOLD if header else NORMAL, rich=True,
                    )
                    block.shift(UP * (baseline - text_baseline(block[0])))
                    lines = max(lines, len(block))
                x0, x1 = lefts[c] + pad_x, lefts[c] + widths[c] - pad_x
                if align == "left":
                    block.shift(RIGHT * (x0 - ink.get_left()[0]))
                elif align == "right":
                    block.shift(RIGHT * (x1 - ink.get_right()[0]))
                else:
                    block.set_x((x0 + x1) / 2)
                cells.append(block)
            return cells, top - (2 * pad_y + cap + (lines - 1) * pitch + descent)

        everything = VGroup()
        top = 0.0
        header: list[Mobject | None] = []
        rules: list[Mobject] = []
        if p.header:
            header, bottom = row_cells(p.header, top, header=True)
            rule = Line(np.array([0.0, bottom, 0.0]), np.array([total_w, bottom, 0.0]), stroke_width=2.5)
            rule.set_stroke(self.theme.color(p.header_color), opacity=0.8)
            rules.append(rule)
            everything.add(*[c for c in header if c is not None], rule)
            top = bottom
        rows: list[list[Mobject | None]] = []
        stripes: list[Mobject | None] = []
        row_boxes: list[Mobject] = []
        for r, contents in enumerate(p.shown_cells(active_number_marks())):
            cells, bottom = row_cells(contents, top, header=False)
            box = Rectangle(width=total_w, height=top - bottom).move_to(np.array([total_w / 2, (top + bottom) / 2, 0.0]))
            stripe = None
            if p.zebra and r % 2 == 1:
                stripe = box.copy().set_stroke(width=0).set_fill(self.theme.color(p.stripe_color), opacity=1).set_z_index(-1)
                everything.add(stripe)
            rows.append(cells)
            stripes.append(stripe)
            row_boxes.append(box)
            everything.add(*[c for c in cells if c is not None])
            top = bottom
        end = Line(np.array([0.0, top, 0.0]), np.array([total_w, top, 0.0]), stroke_width=1.5).set_stroke(self.theme.color(p.rule_color), opacity=0.6)
        rules.append(end)
        everything.add(end)
        col_boxes = [Rectangle(width=widths[c], height=-top).move_to(np.array([lefts[c] + widths[c] / 2, top / 2, 0.0])) for c in range(n)]
        cell_boxes = [
            [Rectangle(width=widths[c], height=box.height).move_to(np.array([lefts[c] + widths[c] / 2, box.get_y(), 0.0])) for c in range(n)]
            for box in row_boxes
        ]
        boxes = VGroup(*row_boxes, *col_boxes, *[b for row in cell_boxes for b in row])
        for b in boxes:
            b.set_stroke(opacity=0).set_fill(opacity=0)
        everything.add(boxes)  # moved with the table, never drawn
        parts = {"header": header, "rows": rows, "stripes": stripes, "row_boxes": row_boxes, "col_boxes": col_boxes, "cell_boxes": cell_boxes, "rules": rules}
        return everything, parts

    # ----- steps -----------------------------------------------------------------------------

    def _steps(self, table: dict[str, Any], title: Mobject | None, caption: Mobject | None) -> None:
        p = self.params
        texts = p.texts()
        n = p.column_count()
        rows, stripes = table["rows"], table["stripes"]
        header_rule = table["rules"][0] if p.header else None
        end_rule = table["rules"][-1]

        def inset(box: Mobject) -> Mobject:  # a highlight box (0.12 outside the outline) lands on the cell edges
            return Rectangle(width=max(box.width - 0.24, 0.05), height=max(box.height - 0.24, 0.05)).move_to(box)

        def cells_in(cells: list[Mobject | None], row_index: int | None = None) -> list[Animation]:
            anims: list[Animation] = []
            if row_index is not None and stripes[row_index] is not None and not self.on_screen_parts(stripes[row_index]):
                anims.append(FadeIn(stripes[row_index]))
            anims += [FadeIn(c, shift=UP * 0.08) for c in cells if c is not None and not self.on_screen_parts(c)]
            return anims

        def closing() -> list[Animation]:  # the rule under the last row comes with it
            return [] if self.on_screen_parts(end_rule) else [Create(end_rule)]

        def row_in(r: int) -> list[Animation]:
            return cells_in(rows[r], r) + (closing() if r == len(rows) - 1 else [])

        def group(cells: list[Mobject | None]) -> VGroup:
            return VGroup(*[c for c in cells if c is not None])

        tops: list[Target] = []
        if title is not None:
            tops.append(self.target("title", title, entrance=lambda: [FadeIn(title, shift=DOWN * 0.15)]))
        if p.header:
            head = table["header"]

            def header_in() -> list[Animation]:
                anims = cells_in(head)
                if header_rule is not None and not self.on_screen_parts(header_rule):
                    anims.append(Create(header_rule))
                return anims

            tops.append(self.target("header", group(head), entrance=header_in))
        if caption is not None:
            tops.append(self.target("caption", caption, entrance=lambda: [FadeIn(caption)]))
        row_targets: list[Target] = []
        for r, cells in enumerate(rows):
            names = [f"row{r + 1}"] + labelled("row", texts[r][0])
            row_targets.append(self.target(names, group(cells), outline=inset(table["row_boxes"][r]), entrance=lambda r=r: row_in(r)))
        col_targets: list[Target] = []
        for c in range(n):
            column = ([table["header"][c]] if p.header else []) + [cells[c] for cells in rows]
            names = [f"col{c + 1}"] + (labelled("col", p.header[c]) if p.header else [])

            def column_in(c: int = c) -> list[Animation]:
                return [a for r, cells in enumerate(rows) for a in cells_in([cells[c]], r)] + (cells_in([table["header"][c]]) if p.header else [])

            col_targets.append(self.target(names, group(column), outline=inset(table["col_boxes"][c]), entrance=column_in))
        for r, cells in enumerate(rows):
            for c in range(n):
                cell = cells[c] if cells[c] is not None else VGroup().move_to(table["cell_boxes"][r][c])
                self.target(f"cell{r + 1}.{c + 1}", cell, outline=inset(table["cell_boxes"][r][c]), entrance=lambda r=r, c=c: cells_in([rows[r][c]], r))

        def frame() -> list[Animation]:
            return [a for t in tops for a in self.entrance(t)]

        def row_step(r: int) -> Callable[[], list[Animation]]:
            def build() -> list[Animation]:
                anims = row_in(r)
                lead = frame() if r == 0 else []
                return lead + ([LaggedStart(*anims, lag_ratio=0.08)] if anims else [])

            return build

        if p.reveal == "all":

            def everything() -> list[Animation]:
                built = [cells_in(cells, r) for r, cells in enumerate(rows)]
                body = [AnimationGroup(*anims) for anims in built if anims]
                return frame() + ([LaggedStart(*body, lag_ratio=0.12)] if body else []) + closing()

            steps: list[Callable[[], list[Animation]]] = [everything]
        else:
            steps = [row_step(r) for r in range(len(rows))]
        highlighted = p.highlighted()
        if highlighted is not None:
            kind, index = highlighted
            targets, boxes = (row_targets, table["row_boxes"]) if kind == "row" else (col_targets, table["col_boxes"])
            # the first column names the rows, so a column's highlight leaves it as it is
            others = [t for i, t in enumerate(targets) if i != index and (kind == "row" or i > 0)]
            steps.append(lambda: self._emphasis(boxes[index], others))
        self.reveal(steps, fraction=0.7, cap=1.0, closing=1 if highlighted is not None else 0)
        self.finish()

    def _emphasis(self, box: Mobject, others: list[Target]) -> list[Animation]:
        """The highlight step: a band over ``box``, above the stripes and below the cells, and
        the ``others`` (rows or columns) dimmed."""
        band = box.copy().set_fill(self.theme.color(self.params.highlight_color), opacity=self.band_opacity).set_z_index(-0.5)
        return [FadeIn(band), *(dim_to(t, part, self.dimmed_opacity) for t in others for part in self.on_screen_parts(t))]
