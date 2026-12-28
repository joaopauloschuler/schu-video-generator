"""Dates as positions on an axis, shared by ``timeline``, ``line_chart`` and ``ranges``."""

import calendar
import datetime
import math
import re
from collections.abc import Sequence
from typing import Any

_NUMBER = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_ISO_DATE = re.compile(r"^(\d{1,4})-(\d{1,2})(?:-(\d{1,2}))?$")
_FOUR_DIGIT_YEAR = re.compile(r"\d{4}(?:-|$)")
#: Steps between the ticks of an axis of days, in days and, from one month on, in months.
_DAY_STEPS, _MONTH_STEPS = (1, 2, 7, 14), (1, 3, 6, 12, 24, 60, 120)


def date_position(date: str | int | float) -> float | None:
    """A number for a date, for proportional spacing: a number as is, ``"1969"`` -> 1969.0,
    ``"2024-07"`` -> 2024.5, ``"2024-03-15"`` -> 2024 + day of year / days in year; ``None``
    for anything else (``"Q3"``, ``"500 BC"``)."""
    if isinstance(date, (int, float)):
        return float(date)
    text = date.strip()
    if _NUMBER.match(text):
        return float(text)
    found = _ISO_DATE.match(text)
    if not found:
        return None
    year, month, day = int(found[1]), int(found[2]), int(found[3] or 1)
    try:
        when = datetime.date(year, month, day)
    except ValueError:
        return None
    days = 366 if (year % 4 == 0 and year % 100 != 0) or year % 400 == 0 else 365
    return year + (when.timetuple().tm_yday - 1) / days


def date_as_text(value: Any) -> Any:
    """``value`` with a date YAML read as text again; a time of day is a ``ValueError``."""
    if isinstance(value, datetime.datetime):  # also a datetime.date: test it first
        raise ValueError("times of day are not supported; use dates")
    return value.isoformat() if isinstance(value, datetime.date) else value


def is_date_text(text: str) -> bool:
    """Whether ``text`` has the shape ``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` (one-digit months
    and days too), whether or not that day exists."""
    text = text.strip()
    return bool(_FOUR_DIGIT_YEAR.match(text) and (_NUMBER.match(text) or _ISO_DATE.match(text)))


def increasing_date_positions(dates: Sequence[str], name: str, otherwise: str) -> list[float]:
    """The :func:`date_position` of each of ``dates`` (texts :func:`is_date_text` accepts). A
    ``ValueError`` names the item of the list ``name`` that does not exist or does not come after
    the one before it, and what to do ``otherwise``."""
    positions: list[float] = []
    for i, text in enumerate(dates):
        position = date_position(text)
        if position is None:
            raise ValueError(f"{name}[{i}] ({text!r}) is not a date that exists; correct it (or {otherwise})")
        if positions and position <= positions[-1]:
            raise ValueError(f"{name}[{i}] ({text!r}) does not come after {name}[{i - 1}] ({dates[i - 1]!r}); dates must increase (or {otherwise})")
        positions.append(position)
    return positions


def date_days(text: str) -> range | None:
    """The days of a date :func:`is_date_text` accepts, as ``date.toordinal()`` numbers: one, or
    every day of its month or year; ``None`` when it does not exist."""
    year, month, day = (*map(int, text.strip().split("-")), None, None)[:3]
    try:
        first = datetime.date(year, month or 1, day or 1)
        last = first if day else datetime.date(year, month or 12, calendar.monthrange(year, month or 12)[1])
    except ValueError:
        return None
    return range(first.toordinal(), last.toordinal() + 1)


def date_ticks(first: int, last: int, max_ticks: int) -> dict[int, str]:
    """Ticks, day -> label, for an axis from day ``first`` to ``last`` (``date.toordinal()``
    numbers): at most ``max_ticks`` (3 or more) days, weeks, months, quarters or years apart, from
    ``first`` or the month or year before it to the first one at or after ``last``."""
    for step in _DAY_STEPS:
        count = math.ceil((last - first) / step) + 1
        if count <= max_ticks:
            return {day: datetime.date.fromordinal(day).isoformat() for day in range(first, first + count * step, step) if day <= datetime.date.max.toordinal()}
    start, end = (datetime.date.fromordinal(min(day, datetime.date.max.toordinal())) for day in (first, last))
    first_month, last_month = start.year * 12 + start.month - 1, end.year * 12 + end.month - 1 + (end.day > 1)
    decades = (months * 10**power for power in range(4) for months in (240, 300, 600, 1200))
    for step in (*_MONTH_STEPS, *decades):
        months = range(first_month // step * step, last_month + step, step)
        if len(months) <= max_ticks:
            break
    ticks = {}
    for month in months:
        if month < 12 * (datetime.MAXYEAR + 1):   # no date before year 1 or after 9999
            day = datetime.date(month // 12, month % 12 + 1, 1) if month >= 12 else datetime.date.min
            ticks[day.toordinal()] = day.isoformat()[:4 if step % 12 == 0 else 7]
    return ticks
