"""The charts of a PowerPoint deck as scenes, for :mod:`vidgen.pptx_outline`.

:func:`read_chart` takes the values a chart part keeps beside its workbook (which is never opened)
and gives the params of a ``bar_chart``, ``line_chart`` or ``pie``, or ``None`` for a chart these
scenes cannot show with every number right. Imports manim (the scenes check the params).
"""

from __future__ import annotations

import datetime
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Context, Decimal
from typing import Any

from vidgen.outline import Chart
from vidgen.pptx_outline import _CONTROL, _child, _children, _tag
from vidgen.scenes.bar_chart import BarChart
from vidgen.scenes.line_chart import LineChart
from vidgen.scenes.pie import Pie

#: Most values of a chart (categories x series), and most bars of a chart with one series.
MAX_POINTS = 1_000
MAX_BARS = 12

_KINDS = {"barChart": "bar_chart", "lineChart": "line_chart", "pieChart": "pie", "doughnutChart": "pie"}
_PARAMS = {"bar_chart": BarChart.Params, "line_chart": LineChart.Params, "pie": Pie.Params}
#: Where a series keeps its points: a copy of the cells, or values without cells.
_CACHES = (("strRef", "strCache"), ("numRef", "numCache"), ("strLit",), ("numLit",))
#: The digits a spreadsheet counts with: the file writes 0.29 as 0.28999999999999998.
_SPREADSHEET = Context(prec=15)
#: Text, padding, colours and languages in a number format; an elapsed time (``[h]``) stays.
_FORMAT_TEXT = re.compile(r'"[^"]*"|\\.|[_*].|\[(?!(?:h+|m+|s+)\])[^\]]*\]', re.IGNORECASE)
_MAX_FORMAT = 255
_MISSING = ("", "#N/A")


@dataclass(frozen=True)
class _Points:
    """The points of a series, or of its categories: text by index, and their number formats
    (none for texts)."""

    texts: dict[int, str]
    formats: frozenset[str]


def read_chart(root: ET.Element) -> Chart | None:
    """The chart of the chart part ``root`` as a block, its texts plain; ``None`` when no scene can
    show it (another kind, several kinds or axes, values that are missing or not understood)."""
    try:
        return _read_chart(root)
    except (ValueError, ArithmeticError):  # what the params refuse is a ValueError too
        return None


def _read_chart(root: ET.Element) -> Chart:
    chart = _child(root, "chart")
    area = _child(chart, "plotArea")
    plots = [e for e in _children(area) if _tag(e).endswith("Chart")]
    if area is None or len(plots) != 1:
        raise ValueError("no chart, or several on the same or a second axis")
    plot = plots[0]
    kind = _KINDS.get(_tag(plot).replace("3D", ""), "")
    grouping = _value(plot, "grouping", "standard")
    if not kind or kind == "line_chart" and grouping != "standard":
        raise ValueError("a kind of chart without a scene")
    series = sorted((e for e in plot if _tag(e) == "ser"), key=lambda s: int(_value(s, "order", "0")))
    categories = _categories(series, area, _is_on(root, "date1904"), numbers=kind == "line_chart")
    if len(series) > (1 if kind == "pie" else MAX_POINTS // len(categories)):
        raise ValueError("too many values, or several rings")
    rows, is_percent = _values(series, len(categories))
    if kind != "line_chart" and any(None in row for row in rows):
        raise ValueError("a missing value")

    title = _title(chart, series)
    params: dict[str, Any] = {"title": title} if title else {}
    params["x" if kind == "line_chart" else "labels"] = categories
    if kind == "pie" or kind == "bar_chart" and len(rows) == 1:
        params["values"] = rows[0]
    else:
        names = [_name(s) if _child(s, "tx") is not None else f"Series {i}" for i, s in enumerate(series, start=1)]
        if "" in names:
            raise ValueError("a series whose name is not in the deck")
        params["series"] = [{"name": name, "values": row} for name, row in zip(names, rows)]
    if kind == "bar_chart":
        if len(rows) == 1 and len(categories) > MAX_BARS:
            raise ValueError("too many bars")
        if grouping not in ("standard", "clustered", "stacked", "percentStacked"):
            raise ValueError("an unknown grouping")
        if len(rows) > 1 and grouping in ("stacked", "percentStacked"):
            params["stack"] = "percent" if grouping == "percentStacked" else True
        if _value(plot, "barDir", "col") == "bar":
            params["horizontal"] = True
    elif _tag(plot) == "doughnutChart":
        params["donut"] = True
    if is_percent and params.get("stack") != "percent":  # which writes its own %
        params["unit"] = "%"
    _PARAMS[kind].model_validate(params)
    return Chart(kind, params)


def _values(series: Sequence[ET.Element], count: int) -> tuple[list[list[int | float | None]], bool]:
    """The ``count`` values of each of ``series`` (``None``: a missing one), and whether they are
    percentages (then as 29, not 0.29)."""
    read = [_points(_child(s, "val")) for s in series]
    if any(index not in range(count) for points in read for index in points.texts):
        raise ValueError("a value without a category")
    formats = frozenset().union(*(points.formats for points in read))
    if any(_date_length(code) for code in formats):
        raise ValueError("dates as values")
    percent = {"%" in _format_symbols(code) for code in formats}
    if len(percent) > 1:
        raise ValueError("percentages beside other numbers")
    is_percent = percent == {True}
    return [[_number(p.texts[i], 100 if is_percent else 1) if i in p.texts else None for i in range(count)] for p in read], is_percent


def _categories(series: Sequence[ET.Element], area: ET.Element, since_1904: bool, numbers: bool) -> list[Any]:
    """The categories of the first series, which the others share: texts, dates as ``YYYY-MM-DD``
    or as much of it as the chart shows, else ``numbers`` or their text."""
    first, *others = [_child(s, "cat") for s in series] or [None]
    points = _points(first)
    if any(other is not None and _points(other) != points for other in others):
        raise ValueError("series with categories of their own")
    count = len(points.texts)
    if not count or any(i not in points.texts for i in range(count)):
        raise ValueError("missing categories")
    texts = [points.texts[i] for i in range(count)]
    if not points.formats:
        return texts
    values = [_number(text) for text in texts]
    lengths = {_date_length(code) for code in points.formats}
    if len(lengths) > 1:
        raise ValueError("categories in several formats")
    length = lengths.pop()
    if not length and not all(1900 <= v <= 2100 for v in values):  # those are years
        on_dates = _child(area, "dateAx")
        shown = _child(on_dates if on_dates is not None else _child(area, "catAx"), "numFmt")
        if shown is not None and shown.get("sourceLinked", "0") in ("0", "false"):  # else that of the cells
            length = _date_length(shown.get("formatCode", ""))
        if not length and on_dates is not None and max(values) > 2100:  # an axis of dates also spaces numbers
            raise ValueError("dates, or numbers?")
    if length:
        return [_date(math.floor(v), since_1904).isoformat()[:length] for v in values]
    return values if numbers else [str(v) for v in values]


def _points(holder: ET.Element | None) -> _Points:
    """The points kept in ``holder`` (``c:val``, ``c:cat``), without the empty ones."""
    cache = next((found for names in _CACHES if (found := _child(holder, *names)) is not None), None)
    if cache is None:
        raise ValueError("no cached values, or categories of several levels")
    count = int(_value(cache, "ptCount", str(MAX_POINTS)))
    if count > MAX_POINTS:
        raise ValueError("too many points")
    is_number = _tag(cache).startswith("num")
    shared = _child(cache, "formatCode")
    default = (shared.text if shared is not None else None) or "General"
    texts: dict[int, str] = {}
    formats = set()
    for point in (e for e in cache if _tag(e) == "pt"):
        index, text = int(point.get("idx", "")), _plain(_child(point, "v"))
        if index in texts or index not in range(count):
            raise ValueError("two points in one place, or one outside")
        if text not in _MISSING:
            texts[index] = text
            if is_number:
                formats.add(point.get("formatCode") or default)
    return _Points(texts, frozenset(formats))


def _number(text: str, factor: int = 1) -> int | float:
    """The number ``text`` times ``factor``, an ``int`` when it is whole."""
    number = float(_SPREADSHEET.create_decimal(text) * Decimal(factor))
    if not math.isfinite(number):
        raise ValueError(f"not a number: {text}")
    return int(number) if number.is_integer() and abs(number) < 1e15 else number


def _format_symbols(code: str) -> str:
    """The number format ``code`` of positive numbers without the text it adds."""
    return _FORMAT_TEXT.sub("", code[:_MAX_FORMAT]).partition(";")[0].lower()


def _date_length(code: str) -> int:
    """How many characters of ``YYYY-MM-DD`` the number format ``code`` shows (0: it is no date)."""
    symbols = _format_symbols(code)
    if any(sign in symbols for sign in "hs["):
        raise ValueError("times of day, or how long something took")
    return next((len(date) for letter, date in (("d", "YYYY-MM-DD"), ("m", "YYYY-MM"), ("y", "YYYY")) if letter in symbols), 0)


def _date(serial: int, since_1904: bool) -> datetime.date:
    """The day a spreadsheet counts as ``serial``."""
    if since_1904 and serial >= 0:
        return datetime.date(1904, 1, 1) + datetime.timedelta(serial)
    if serial < 1 or serial == 60:  # 1900-02-29, a day spreadsheets count and that never was
        raise ValueError(f"no date: {serial}")
    return datetime.date(1899, 12, 31 if serial < 60 else 30) + datetime.timedelta(serial)


def _title(chart: ET.Element | None, series: Sequence[ET.Element]) -> str:
    """The title the chart shows, ``""`` without one: an automatic title is the name of the only series."""
    title = _child(chart, "title")
    if title is None:
        return ""
    paragraphs = [e for e in _children(_child(title, "tx", "rich")) if _tag(e) == "p"]
    written = _clean(" ".join("".join(" " if _tag(t) == "br" else t.text or "" for t in p.iter() if _tag(t) in ("t", "br")) for p in paragraphs)) or _name(title)
    return written or (_name(series[0]) if len(series) == 1 and not _is_on(chart, "autoTitleDeleted") else "")


def _name(holder: ET.Element) -> str:
    """The text ``c:tx`` of a series or title takes from cells, or holds itself."""
    cells = [_plain(_child(e, "v")) for e in _children(_child(holder, "tx", "strRef", "strCache")) if _tag(e) == "pt"]
    return " ".join(cells) or _plain(_child(holder, "tx", "v"))


def _plain(element: ET.Element | None) -> str:
    return _clean(element.text or "") if element is not None else ""


def _clean(text: str) -> str:
    return " ".join(_CONTROL.sub(" ", text).split())


def _value(element: ET.Element, name: str, default: str) -> str:
    """The attribute ``val`` of the child ``name``."""
    child = _child(element, name)
    return child.get("val", default) if child is not None else default


def _is_on(element: ET.Element | None, name: str) -> bool:
    """Whether the switch ``name`` is there and on; written without a value it is on."""
    child = _child(element, name)
    return child is not None and child.get("val", "1") in ("1", "true")
