"""The number type of chart data (also of ``stat``), the sign and the rounding of a change, and the
warning about values beyond a colour scale."""

import logging
import re
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from pydantic import BeforeValidator, NonNegativeFloat

from vidgen.api import *

log = logging.getLogger("vidgen.scenes")

#: Most decimals a change gets when fewer would misstate it.
MOST_DECIMALS = 10
#: How many values a warning names before "and N more".
SHOWN_VALUES = 5


def _refuse_changed(value: Any) -> Any:
    refuse_changed_number(value, field="number")
    return value


#: A ``float`` that refuses a number YAML changed (an unquoted ``1:45``, read as 105).
UnchangedFloat = Annotated[float, BeforeValidator(_refuse_changed)]
#: An ``UnchangedFloat`` of 0 or more. The limit is inside the validator, so that the JSON schema
#: writes it as ``minimum``.
UnchangedNonNegativeFloat = Annotated[NonNegativeFloat, BeforeValidator(_refuse_changed)]


def signed_value(value: float, fmt: str) -> str:
    """The change ``value`` as :func:`format_value` writes it, with a plus when it is a rise that is not
    written as 0."""
    text = format_value(value, fmt)
    has_plus = re.match(r"\D*\+", text) is not None   # from a format like {:+.1f}
    return f"+{text}" if value > 0 and re.search("[1-9]", text) and not has_plus else text


def rounded_percent(percent: Decimal, fewest: int) -> tuple[float, int]:
    """``percent`` rounded half up, and its decimals: ``fewest``, or more (up to ``MOST_DECIMALS``)
    where that would falsely read as 100."""
    if abs(float(percent)) >= 1e15:   # more digits than a float has
        return float(percent), 0
    for decimals in range(fewest, MOST_DECIMALS + 1):
        short = float(percent.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP))
        if abs(short) != 100:
            return short, decimals
    return short, fewest


def warn_clamped(scene_type: str, title: str, scale: ColorScale, values: Mapping[str, float]) -> None:
    """Warn about the ``values`` (by name) beyond ``scale_min`` / ``scale_max``, which get the
    colour of that end. The scene is named by its type and its ``title``, if any."""
    scene = f"{scene_type} '{title}'" if title else scene_type
    below = [name for name, v in values.items() if scale.clamps_low and v < scale.lo]
    above = [name for name, v in values.items() if scale.clamps_high and v > scale.hi]
    for names, param, end in ((below, "scale_min", scale.lo), (above, "scale_max", scale.hi)):
        if names:
            shown = ", ".join(f"{name} ({values[name]:,.12g})" for name in names[:SHOWN_VALUES])
            more = f" and {len(names) - SHOWN_VALUES} more" if len(names) > SHOWN_VALUES else ""
            verbs = ("lies", "has") if len(names) == 1 else ("lie", "have")
            log.warning(f"{scene}: {shown}{more} {verbs[0]} beyond {param} {end:,.12g} and {verbs[1]} its colour")
