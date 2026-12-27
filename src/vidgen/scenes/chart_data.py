"""``data:`` of ``bar_chart``, ``line_chart``, ``pie`` and ``table`` as it is written in the config: the CSV file
and its columns. The lists are read from the file when the project loads."""

from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator

from vidgen.api import *

#: Most rows of a ``table`` scene.
MAX_TABLE_ROWS = 30


class DataColumn(SceneParams):
    """A column of the file, shown under another name or in a colour."""

    column: str
    """The column's header in the file."""
    name: str | None = None
    """The name shown; default: the header."""
    color: str | None = None
    """The colour of the series (a theme token or #hex); not in a table."""


class DataFile(SceneParams):
    """The columns and rows a chart or table takes from a CSV file."""

    file: str = Field(min_length=1)
    """The CSV file (UTF-8; comma, semicolon or tab separated; its first row names the columns), relative to the project folder."""
    labels: str | None = None
    """bar_chart, pie: the column with the labels."""
    values: str | None = None
    """bar_chart, pie: the column with the values."""
    x: str | None = None
    """line_chart: the column with the x values."""
    series: list[str | DataColumn] | None = Field(default=None, min_length=1)
    """line_chart, bar_chart: the column of each series: its header or {column, name, color}."""
    columns: list[str | DataColumn] | None = Field(default=None, min_length=1)
    """table: the columns shown, in order: a header or {column, name}; default: every column."""
    where: dict[str, str | int | float] = Field(default_factory=dict)
    """Only the rows with these values, by column: {Region: EU, Year: 2024}."""
    first: int | None = Field(default=None, ge=1)
    """Only the first N of these rows."""
    last: int | None = Field(default=None, ge=1)
    """Only the last N of these rows."""
    decimal: Literal[",", "."] | None = None
    """The decimal mark of the file's numbers; needed when they can be read in two ways (1,234)."""

    @field_validator("where", mode="before")
    @classmethod
    def _where_values(cls, value: Any) -> Any:
        if not isinstance(value, Mapping):
            return value
        for name, wanted in value.items():
            if isinstance(wanted, bool):
                raise ValueError(f"{name}: YAML reads an unquoted yes, no, on, off, true or false as {str(wanted).lower()}; quote it")
            refuse_changed_number(wanted, str(name))
        return {name: str(wanted) if isinstance(wanted, datetime.date) else wanted for name, wanted in value.items()}

    @model_validator(mode="after")
    def _one_end(self) -> DataFile:
        if self.first is not None and self.last is not None:
            raise ValueError("give first: or last:, not both")
        return self


def _refuse_data(value: Any) -> Any:
    if value is not None:
        raise ValueError("data: is read when a project loads, in scenes of type bar_chart, pie, line_chart, table; write the numbers in params here")
    return value


#: The ``data`` param of these types: for the documentation, since the lists it stands for have
#: replaced it when the params are validated.
DataParam = Annotated[DataFile | None, BeforeValidator(_refuse_data)]
