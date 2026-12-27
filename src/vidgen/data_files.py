"""``data:`` of a chart or table: its labels and numbers read from a CSV file when a project loads.

:func:`expand_data_files` puts the lists into ``params``, so everything after it (validation, translation,
fingerprints, drawing) sees a scene written with its numbers.
"""

from __future__ import annotations

import datetime
import math
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, field_validator, model_validator

from vidgen.errors import Problem, VidgenError
from vidgen.fileio import read_user_text
from vidgen.validation import format_location, validation_problems
from vidgen.variables import Filled
from vidgen.yamlload import changed_number_message

if TYPE_CHECKING:
    from vidgen.plotcore.data import TextTable

#: Scene types whose params may have ``data:`` -> the params its file gives.
DATA_FILE_KEYS: dict[str, tuple[str, ...]] = {
    "bar_chart": ("labels", "values", "series"), "pie": ("labels", "values"), "line_chart": ("x", "series"), "table": ("header", "rows"),
}
#: The keys of ``data:`` that name columns, by scene type.
_COLUMN_KEYS = {**DATA_FILE_KEYS, "table": ("columns",)}
_NEEDS = {"bar_chart": "labels: and values: (or series:)", "pie": "labels: and values:", "line_chart": "x: and series:"}
#: Most rows of a ``table`` scene.
MAX_TABLE_ROWS = 30
_WORKBOOKS = (".xlsx", ".xls", ".ods")
#: Most column names a message lists.
_SHOWN_COLUMNS = 16
#: The minus sign and the spaces between thousands that spreadsheets write -> the plain characters.
_PLAIN_CHARACTERS = str.maketrans({"\u2212": "-", "\u00a0": " ", "\u2009": " ", "\u202f": " "})
#: Numbers that would lose something as numbers: a part number ``007``, a change ``+5``.
_TEXT_NUMBER = re.compile(r"\+|-?0\d")


class _DataModel(BaseModel):
    model_config = ConfigDict(extra="forbid", use_attribute_docstrings=True)


class DataColumn(_DataModel):
    """A column of the file, shown under another name or in a colour."""

    column: str
    """The column's header in the file."""
    name: str | None = None
    """The name shown; default: the header."""
    color: str | None = None
    """The colour of the series (a theme token or #hex); not in a table."""


class DataFile(_DataModel):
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
            if (changed := changed_number_message(wanted)) is not None:
                raise ValueError(f"{name}: {changed}")
        return {name: str(wanted) if isinstance(wanted, datetime.date) else wanted for name, wanted in value.items()}

    @model_validator(mode="after")
    def _one_end(self) -> DataFile:
        if self.first is not None and self.last is not None:
            raise ValueError("give first: or last:, not both")
        return self


def _refuse_data(value: Any) -> Any:
    if value is not None:
        raise ValueError(f"data: is read when a project loads, in scenes of type {', '.join(DATA_FILE_KEYS)}; write the numbers in params here")
    return value


#: The ``data`` param of the types in :data:`DATA_FILE_KEYS`: for the documentation, since
#: :func:`expand_data_files` has replaced it when the params are validated.
DataParam = Annotated[DataFile | None, BeforeValidator(_refuse_data)]


def _parsed(text: str, decimal: str) -> int | float | None:
    """The number ``text`` is with that decimal mark (the other mark or spaces between thousands), else ``None``."""
    group = "." if decimal == "," else ","
    whole = rf"(?:\d+|[1-9]\d{{0,2}}(?:(?:[{group}]\d{{3}})+|(?: \d{{3}})+))"
    if not re.fullmatch(rf"[+-]?(?:{whole}(?:[{decimal}]\d+)?|[{decimal}]\d+)(?:[eE][+-]?\d+)?", text, re.ASCII):
        return None
    plain = text.replace(group, "").replace(" ", "").replace(decimal, ".")
    if math.isinf(float(plain)):
        return None
    return int(plain) if plain.lstrip("+-").isdigit() else float(plain)


def _number(cell: str, decimal: str | None, delimiter: str) -> int | float | None:
    """The number in ``cell``, ``None`` for another text; a ``ValueError`` when only ``decimal:`` can tell which number."""
    text = cell.translate(_PLAIN_CHARACTERS)
    if decimal is not None:
        return _parsed(text, decimal)
    with_point, with_comma = _parsed(text, "."), _parsed(text, ",")
    if with_comma is None or with_point == with_comma:
        return with_point
    if with_point is None:
        raise ValueError(f"'{cell}' is a number with a decimal comma; add decimal: \",\"")
    if "," not in text and delimiter == ",":
        return with_point
    whole, fraction = sorted((with_point, with_comma), key=abs, reverse=True)
    raise ValueError(f"'{cell}' may be {whole} or {fraction}; add decimal: \",\" or decimal: \".\"")


def _shown_text(text: str) -> str:
    """``text`` of the file as a config text whose ``${...}`` is no variable."""
    return Filled(text, text) if "${" in text else text


class _SceneData:
    """What the ``data:`` at the config location ``where`` takes from its file ``table``, and the ``problems`` in it."""

    def __init__(self, kind: str, data: DataFile, table: TextTable, where: str) -> None:
        self.kind, self.data, self.table, self.where = kind, data, table, where
        self.problems: list[Problem] = []
        self.rows = self._chosen_rows()

    def _problem(self, key: str, message: str) -> None:
        self.problems.append(Problem(f"{self.where}{key}", message))

    def _cell_problem(self, key: str, index: int, line: int, message: str) -> None:
        self._problem(key, f"{self.data.file}, line {line}, column '{self.table.header[index]}': {message}")

    def _index(self, name: str, key: str) -> int | None:
        """The position of the column ``name``: its header, else ignoring case, else without its unit."""
        from vidgen.plotcore.data import did_you_mean, split_header

        wanted, header = " ".join(name.split()), self.table.header
        folded = [text.casefold() for text in header]
        without_unit = [split_header(text)[0] for text in folded]
        for texts, looked_for in ((header, wanted), (folded, wanted.casefold()), (without_unit, wanted.casefold())):
            found = [k for k, text in enumerate(texts) if text and text == looked_for]
            if len(found) == 1:
                return found[0]
            if found:
                names = ", ".join(f"'{header[k]}'" for k in found)
                self._problem(key, f"'{name}' names {len(found)} columns of {self.data.file} ({names}); write the whole header, or rename one in the file")
                return None
        named = [text for text in header if text]
        shown = ", ".join(named[:_SHOWN_COLUMNS]) + (", ..." if len(named) > _SHOWN_COLUMNS else "")
        self._problem(key, f"{self.data.file} has no column '{name}' (columns: {shown}){did_you_mean(wanted, named)}")
        return None

    def _matches(self, key: str, index: int, line: int, cell: str, wanted: str | int | float) -> bool:
        if isinstance(wanted, str):
            return cell == wanted.strip()
        try:
            return _number(cell, self.data.decimal, self.table.delimiter) == wanted
        except ValueError as exc:
            if not self.problems:
                self._cell_problem(key, index, line, str(exc))
            return False

    def _chosen_rows(self) -> Sequence[tuple[int, list[str]]]:
        """The rows of ``where:``, then the ``first:`` or ``last:`` of them."""
        from vidgen.plotcore.data import did_you_mean

        rows, conditions = self.table.rows, ""
        for name, wanted in self.data.where.items():
            key = f".where.{name}"
            index = self._index(name, key)
            if index is None:
                continue
            before, rows = rows, [(line, cells) for line, cells in rows if self._matches(key, index, line, cells[index], wanted)]
            if not rows and not self.problems:
                self._problem(key, f"no row has {conditions}{name} = {wanted!r}{did_you_mean(str(wanted), [cells[index] for _, cells in before])}")
                break
            conditions += f"{name} = {wanted!r} and "
        return rows[: self.data.first] if self.data.last is None else rows[-self.data.last :]

    def _texts(self, index: int, key: str, needed: str) -> list[str]:
        """The cells of a column as text; ``needed``: what a blank cell lacks (``""``: it may be blank)."""
        blank = next((line for line, cells in self.rows if not cells[index]), None) if needed else None
        if blank is not None:
            self._cell_problem(key, index, blank, f"the cell is empty; every row needs {needed}")
        return [_shown_text(cells[index]) for _, cells in self.rows]

    def _numbers(self, index: int, key: str) -> list[int | float | None]:
        """The cells of a column as numbers; a missing one is ``None`` in a line chart, else a problem."""
        from vidgen.plotcore.data import MISSING

        numbers: list[int | float | None] = []
        for line, cells in self.rows:
            cell = cells[index]
            number, message = None, None
            if cell.lower() not in MISSING:
                try:
                    number = _number(cell, self.data.decimal, self.table.delimiter)
                except ValueError as exc:
                    message = str(exc)
                if number is None and message is None:
                    mark = "" if self.data.decimal is None else f' with decimal: "{self.data.decimal}"'
                    message = f"'{cell}' is not a number{mark}; write the number alone (a unit goes in unit:)"
            elif self.kind != "line_chart":
                what = f"'{cell}' is not a number" if cell else "the cell is empty"
                message = f"{what}; a {self.kind.replace('_', ' ')} needs a number in every row"
            if message is not None:
                self._cell_problem(key, index, line, message)
                break
            numbers.append(number)
        return numbers

    def _texts_or_numbers(self, index: int, key: str, needed: str = "") -> list[Any]:
        """The cells of a column: numbers when every one that is not blank is a number, else texts."""
        texts: list[Any] = self._texts(index, key, needed)
        numbers: list[Any] = []
        unclear: tuple[int, str] | None = None
        for line, cells in self.rows:
            number: Any = ""
            if cells[index]:
                try:
                    number = _number(cells[index], self.data.decimal, self.table.delimiter)
                except ValueError as exc:
                    unclear = unclear or (line, str(exc))
                if number is None or _TEXT_NUMBER.match(cells[index]):
                    return texts
            numbers.append(number)
        if unclear is not None:
            self._cell_problem(key, index, *unclear)
        return numbers

    def _named_columns(self, entries: Sequence[str | DataColumn], key: str) -> list[tuple[DataColumn, int, str]]:
        """The entries of ``series:`` or ``columns:`` that the file has, with their positions in it and locations."""
        found = []
        for k, entry in enumerate(entries):
            column = DataColumn(column=entry) if isinstance(entry, str) else entry
            index = self._index(column.column, where := f".{key}[{k}]")
            if index is not None:
                found.append((column, index, where))
        return found

    def _series(self) -> list[dict[str, Any]]:
        return [
            {"name": self._name(column, index), "values": self._numbers(index, key), **({} if column.color is None else {"color": column.color})}
            for column, index, key in self._named_columns(self.data.series or [], "series")
        ]

    def _name(self, column: DataColumn, index: int) -> str:
        return _shown_text(self.table.header[index]) if column.name is None else column.name

    def _table(self) -> dict[str, Any]:
        if len(self.rows) > MAX_TABLE_ROWS:
            self._problem("", f"{self.data.file} gives {len(self.rows)} rows, a table shows up to {MAX_TABLE_ROWS}: take some with first:, last: or where:")
            return {}
        if self.data.columns is None:
            chosen = [(DataColumn(column=name), k, "") for k, name in enumerate(self.table.header) if name]
        else:
            chosen = self._named_columns(self.data.columns, "columns")
        cells = [self._texts_or_numbers(index, key) if k else self._texts(index, key, "") for k, (_, index, key) in enumerate(chosen)]
        return {"header": [self._name(column, index) for column, index, _ in chosen], "rows": [list(row) for row in zip(*cells)]}

    def params(self) -> dict[str, Any]:
        """The params the file gives; incomplete when there are ``problems``."""
        if self.problems:
            return {}
        if self.kind == "table":
            return self._table()
        out: dict[str, Any] = {}
        for key in DATA_FILE_KEYS[self.kind]:
            name = getattr(self.data, key)
            if name is None:
                continue
            if key == "series":
                out[key] = self._series()
            elif (index := self._index(name, f".{key}")) is not None:
                out[key] = (self._numbers(index, ".values") if key == "values" else
                            self._texts(index, ".labels", "a label") if key == "labels" else self._texts_or_numbers(index, ".x", "an x value"))
        return out


def _use_problems(kind: str, params: Mapping[str, Any], data: DataFile, where: str) -> list[Problem]:
    """What is wrong with the keys of ``data`` for a scene of type ``kind``, and with the ``params`` beside it."""
    given = [key for key in ("labels", "values", "x", "series", "columns") if getattr(data, key) is not None]
    problems = [
        Problem(f"{where}.{key}", f"{key} is for {', '.join(other for other, keys in _COLUMN_KEYS.items() if key in keys)}")
        for key in given if key not in _COLUMN_KEYS[kind]
    ]
    problems += [
        Problem(f"{where}.columns[{k}].color", "a table's columns have no color; it is for the series of a chart")
        for k, column in enumerate(data.columns or []) if isinstance(column, DataColumn) and column.color is not None
    ]
    if kind == "bar_chart" and data.values is not None and data.series is not None:
        problems.append(Problem(where, "give values: or series:, not both"))
    elif kind != "table" and not ({"labels", "x"} & {*given} and {"values", "series"} & {*given}) and not problems:
        problems.append(Problem(where, f"{kind} needs {_NEEDS[kind]} in data"))
    written = [f"{key}:" for key in DATA_FILE_KEYS[kind] if params.get(key) is not None]
    if written and not problems:
        gives = DATA_FILE_KEYS[kind] if kind == "table" else given
        problems.append(Problem(where, f"data gives {', '.join(gives)}; remove {' and '.join(written)} from params, or data:"))
    return problems


def _read_file(file: str, root: Path) -> TextTable:
    from vidgen.plotcore.data import read_text_table

    path = root / file
    if path.suffix.lower() in _WORKBOOKS:
        raise VidgenError(f'{file} is a workbook; save the sheet as "CSV UTF-8"')
    try:
        found = path.is_file()
    except (OSError, ValueError):   # cannot be a file name: too long, or has a NUL character
        found = False
    if not found:
        raise VidgenError(f"{file}: file not found (looked for {path})")
    return read_text_table(read_user_text(path, file), file)


def _expanded(kind: str, params: Mapping[str, Any], root: Path, location: tuple[str | int, ...]) -> tuple[dict[str, Any], Path | None, list[Problem]]:
    """``params`` with the lists of its ``data:`` (at ``location``), the file they are from and the problems found."""
    where, value = format_location(location), params["data"]
    if not isinstance(value, Mapping):
        file = value if isinstance(value, str) else "assets/sales.csv"
        return {}, None, [Problem(where, f"write a mapping: data: {{file: {file}, ...}}")]
    try:
        data = DataFile.model_validate(value)
    except ValidationError as exc:
        return {}, None, validation_problems(exc, location, DataFile, noun="key")
    if problems := _use_problems(kind, params, data, where):
        return {}, None, problems
    try:
        table = _read_file(data.file, root)
    except VidgenError as exc:
        return {}, None, [Problem(f"{where}.file", str(exc))]
    scene_data = _SceneData(kind, data, table, where)
    given = scene_data.params()
    kept = {key: item for key, item in params.items() if key != "data" and key not in DATA_FILE_KEYS[kind]}
    return {**kept, **given}, Path(os.path.abspath(root / data.file)), scene_data.problems


def expand_data_files(config: Any, root: Path, source: str) -> tuple[Any, dict[Path, str]]:
    """The raw ``config`` with the ``data:`` of its charts and tables replaced by the lists read from their
    files (``config`` itself is not changed), and those files with the first config location of each. All
    problems are one :class:`VidgenError` that starts with ``source``."""
    from vidgen.config import _invalid_config

    scenes = config.get("scenes") if isinstance(config, Mapping) else None
    files: dict[Path, str] = {}
    problems: list[Problem] = []
    expanded = list(scenes) if isinstance(scenes, list) else []
    for i, scene in enumerate(expanded):
        params = scene.get("params") if isinstance(scene, Mapping) else None
        kind = scene.get("type") if isinstance(params, Mapping) and params.get("data") is not None else None
        if not isinstance(kind, str) or kind not in DATA_FILE_KEYS:
            continue
        params, file, found = _expanded(kind, params, root, ("scenes", i, "params", "data"))
        problems += found
        expanded[i] = {**scene, "params": params}
        if file is not None:
            files.setdefault(file, f"scenes[{i}].params.data.file")
    if problems:
        raise _invalid_config(source, problems)
    return ({**config, "scenes": expanded} if files else config), files
