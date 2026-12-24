"""Dates as positions on an axis, shared by ``timeline`` and ``line_chart``."""

import datetime
import re
from collections.abc import Sequence
from typing import Any

_NUMBER = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_ISO_DATE = re.compile(r"^(\d{1,4})-(\d{1,2})(?:-(\d{1,2}))?$")
_FOUR_DIGIT_YEAR = re.compile(r"\d{4}(?:-|$)")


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
