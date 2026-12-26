"""The number type of chart data (also of ``stat``)."""

from typing import Annotated, Any

from pydantic import BeforeValidator, NonNegativeFloat

from vidgen.api import *


def _refuse_changed(value: Any) -> Any:
    refuse_changed_number(value, field="number")
    return value


#: A ``float`` that refuses a number YAML changed (an unquoted ``1:45``, read as 105).
UnchangedFloat = Annotated[float, BeforeValidator(_refuse_changed)]
#: An ``UnchangedFloat`` of 0 or more. The limit is inside the validator, so that the JSON schema
#: writes it as ``minimum``.
UnchangedNonNegativeFloat = Annotated[NonNegativeFloat, BeforeValidator(_refuse_changed)]
