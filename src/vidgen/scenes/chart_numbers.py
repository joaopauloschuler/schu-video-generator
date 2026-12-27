"""The number type of chart data (also of ``stat``), and the rounding of a percent change."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from pydantic import BeforeValidator, NonNegativeFloat

from vidgen.api import *

#: Most decimals a change gets when fewer would misstate it.
MOST_DECIMALS = 10


def _refuse_changed(value: Any) -> Any:
    refuse_changed_number(value, field="number")
    return value


#: A ``float`` that refuses a number YAML changed (an unquoted ``1:45``, read as 105).
UnchangedFloat = Annotated[float, BeforeValidator(_refuse_changed)]
#: An ``UnchangedFloat`` of 0 or more. The limit is inside the validator, so that the JSON schema
#: writes it as ``minimum``.
UnchangedNonNegativeFloat = Annotated[NonNegativeFloat, BeforeValidator(_refuse_changed)]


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
