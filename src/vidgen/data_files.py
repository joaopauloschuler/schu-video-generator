"""CSV files read when a project loads: ``data:`` of a chart or table, and the values of ``vars:``.

:func:`expand_data_files` puts the lists into ``params`` and :func:`expand_variables` the values into ``vars``,
so everything after them (validation, translation, fingerprints, drawing) sees a config written with its numbers.
"""

from __future__ import annotations

import datetime
import functools
import math
import os
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError, create_model, field_validator, model_validator

from vidgen.errors import Problem, VidgenError
from vidgen.fileio import read_user_text
from vidgen.validation import format_location, validation_problems
from vidgen.variables import Filled, uses_variable_messages
from vidgen.yamlload import refuse_changed_number

if TYPE_CHECKING:
    from vidgen.config import VariableFile
    from vidgen.plotcore.data import TextTable
    from vidgen.scenes.chart_data import DataColumn, DataFile

#: Scene types whose params may have ``data:`` -> the params its file gives.
DATA_FILE_KEYS: dict[str, tuple[str, ...]] = {
    "bar_chart": ("labels", "values", "series"), "pie": ("labels", "values"), "line_chart": ("x", "series"), "table": ("header", "rows"),
}
#: The keys of ``data:`` that name columns, by scene type.
_COLUMN_KEYS = {**DATA_FILE_KEYS, "table": ("columns",)}
_NEEDS = {"bar_chart": "labels: and values: (or series:)", "pie": "labels: and values:", "line_chart": "x: and series:"}
_WORKBOOKS = (".xlsx", ".xls", ".ods")
#: Most column names a message lists.
_SHOWN_COLUMNS = 16
#: The minus sign and the spaces between thousands that spreadsheets write -> the plain characters.
_PLAIN_CHARACTERS = str.maketrans({"\u2212": "-", "\u00a0": " ", "\u2009": " ", "\u202f": " "})
#: Numbers that would lose something as numbers: a part number ``007``, a change ``+5``.
_TEXT_NUMBER = re.compile(r"\+|-?0\d")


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


class _ChosenRows:
    """The rows that ``data``, the mapping at the config location ``where``, chooses of its file ``table``, and the ``problems`` in it."""

    def __init__(self, data: DataFile | VariableFile, table: TextTable, where: str) -> None:
        self.data, self.table, self.where = data, table, where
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


class _VariableData(_ChosenRows):
    """What a mapping in ``vars:`` takes from its file."""

    data: VariableFile

    def value(self) -> Any:
        """The value of the variable; ``None`` when there are ``problems``."""
        from vidgen.plotcore.data import MISSING

        index = self._index(self.data.column, key := ".column")
        if index is None or self.problems:
            return None
        if len(self.rows) != 1:
            self._problem("", f"{self.data.file} gives {len(self.rows)} rows, a variable takes one: choose it with where:, or with last: 1")
            return None
        (line, cells), = self.rows
        if cells[index].lower() in MISSING:
            what = f"'{cells[index]}' is no value" if cells[index] else "the cell is empty"
            self._cell_problem(key, index, line, f"{what}; a variable needs a text or a number")
            return None
        return self._texts_or_numbers(index, key)[0]


class _SceneData(_ChosenRows):
    """What ``data:`` of a scene of type ``kind`` takes from its file."""

    data: DataFile

    def __init__(self, kind: str, data: DataFile, table: TextTable, where: str) -> None:
        super().__init__(data, table, where)
        self.kind = kind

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

    def _named_columns(self, entries: Sequence[str | DataColumn], key: str) -> list[tuple[str, str | None, int, str]]:
        """The shown name, the color, the position and the location of each entry of ``series:`` or ``columns:`` that the file has."""
        found = []
        for k, entry in enumerate(entries):
            header, name, color = (entry, None, None) if isinstance(entry, str) else (entry.column, entry.name, entry.color)
            index = self._index(header, where := f".{key}[{k}]")
            if index is not None:
                found.append((_shown_text(self.table.header[index]) if name is None else name, color, index, where))
        return found

    def _series(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "values": self._numbers(index, key), **({} if color is None else {"color": color})}
            for name, color, index, key in self._named_columns(self.data.series or [], "series")
        ]

    def _table(self) -> dict[str, Any]:
        from vidgen.scenes.chart_data import MAX_TABLE_ROWS

        if len(self.rows) > MAX_TABLE_ROWS:
            self._problem("", f"{self.data.file} gives {len(self.rows)} rows, a table shows up to {MAX_TABLE_ROWS}: take some with first:, last: or where:")
            return {}
        if self.data.columns is None:
            chosen = [(_shown_text(name), None, k, "") for k, name in enumerate(self.table.header) if name]
        else:
            chosen = self._named_columns(self.data.columns, "columns")
        cells = [self._texts_or_numbers(index, key) if k else self._texts(index, key, "") for k, (_, _, index, key) in enumerate(chosen)]
        return {"header": [name for name, *_ in chosen], "rows": [list(row) for row in zip(*cells)]}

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
        for k, column in enumerate(data.columns or []) if not isinstance(column, str) and column.color is not None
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


class _RowChoice(BaseModel):
    """The checks of ``where``, ``first`` and ``last`` in the mapping that names a CSV file."""

    @field_validator("where", mode="before", check_fields=False)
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
    def _one_end(self) -> _RowChoice:
        if self.first is not None and self.last is not None:
            raise ValueError("give first: or last:, not both")
        return self


@functools.cache
def _checked(model: type[BaseModel]) -> type[BaseModel]:
    """``model`` with the checks of :class:`_RowChoice`."""
    return create_model(model.__name__, __base__=(_RowChoice, model))


def _read_file(file: str, root: Path) -> TextTable:
    from vidgen.plotcore.data import read_text_table
    from vidgen.project import require_confined

    path = root / file
    require_confined(path)
    if path.suffix.lower() in _WORKBOOKS:
        raise VidgenError(f'{file} is a workbook; save the sheet as "CSV UTF-8"')
    try:
        found = path.is_file()
    except (OSError, ValueError):   # cannot be a file name: too long, or has a NUL character
        found = False
    if not found:
        raise VidgenError(f"{file}: file not found (looked for {path})")
    return read_text_table(read_user_text(path, file), file)


def _opened(
    model: type[BaseModel], value: Mapping[str, Any], location: tuple[str | int, ...], read: Callable[[str], TextTable],
    check: Callable[[Any], list[Problem]] = lambda data: [],
) -> tuple[Any, TextTable | None, list[Problem]]:
    """``value`` (at ``location``) as a ``model`` that passes ``check``, and the table of its ``file:``; else ``None`` and the problems."""
    try:
        data = _checked(model).model_validate(value)
    except ValidationError as exc:
        return None, None, validation_problems(exc, location, model, noun="key")
    if problems := check(data):
        return data, None, problems
    try:
        return data, read(data.file), []
    except VidgenError as exc:
        return data, None, [Problem(f"{format_location(location)}.file", str(exc))]


def _absolute(file: str, root: Path) -> Path:
    return Path(os.path.abspath(root / file))


def _expanded(kind: str, params: Mapping[str, Any], root: Path, location: tuple[str | int, ...]) -> tuple[dict[str, Any], Path | None, list[Problem]]:
    """``params`` with the lists of its ``data:`` (at ``location``), the file they are from and the problems found."""
    from vidgen.scenes.chart_data import DataFile   # built-in scenes import only vidgen.api, so the model is theirs

    where, value = format_location(location), params["data"]
    if not isinstance(value, Mapping):
        file = value if isinstance(value, str) else "assets/sales.csv"
        return {}, None, [Problem(where, f"write a mapping: data: {{file: {file}, ...}}")]
    data, table, problems = _opened(DataFile, value, location, lambda file: _read_file(file, root), lambda data: _use_problems(kind, params, data, where))
    if table is None:
        return {}, None, problems
    scene_data = _SceneData(kind, data, table, where)
    given = scene_data.params()
    kept = {key: item for key, item in params.items() if key != "data" and key not in DATA_FILE_KEYS[kind]}
    return {**kept, **given}, _absolute(data.file, root), scene_data.problems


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


def _uses_variable_problems(value: Mapping[str, Any], declared: Mapping[Any, Any], where: str) -> list[Problem]:
    """One problem for each variable that the mapping ``value`` (at ``where``) of a variable uses."""
    conditions = value.get("where")
    texts = [(f"{where}.{key}", item) for key, item in value.items()]
    for name, wanted in conditions.items() if isinstance(conditions, Mapping) else ():
        texts += [(f"{where}.where.{name}", name), (f"{where}.where.{name}", wanted)]
    return [Problem(at, message) for at, text in texts if isinstance(text, str) for message in uses_variable_messages(text, declared)]


def _has_key(value: Any, key: str) -> bool:
    """Whether the mapping ``value`` of a variable has ``key``, a problem's location in it (``.where.Year``)."""
    name, _, column = key.removeprefix(".").partition(".")
    return isinstance(value, Mapping) and name in value and (not column or (isinstance(value[name], Mapping) and column in map(str, value[name])))


def _has_variable_files(data: Any) -> bool:
    """Whether the raw config ``data`` or a variant in it has a mapping in its ``vars:``."""
    variants = data.get("variants") if isinstance(data, Mapping) else None
    configs = [data, *(variants.values() if isinstance(variants, Mapping) else ())]
    given = [config.get("vars") for config in configs if isinstance(config, Mapping)]
    return any(isinstance(value, Mapping) for own in given if isinstance(own, Mapping) for value in own.values())


def expand_variables(config: Any, root: Path, source: str) -> tuple[Any, dict[Path, str]]:
    """The raw ``config`` with each mapping in its ``vars:`` and in those of its variants replaced by the cell
    it names (``config`` itself is not changed), and the files read with the first config location of each. A
    variant's mapping is merged onto the base's first. All problems are one :class:`VidgenError` that starts
    with ``source``."""
    from vidgen.config import VariableFile, _invalid_config
    from vidgen.project import deep_merge

    declared = config.get("vars") if isinstance(config, Mapping) else None
    if not isinstance(declared, Mapping) or not _has_variable_files(config):
        return config, {}
    read = functools.cache(lambda file: _read_file(file, root))
    files: dict[Path, str] = {}

    def cell(value: Mapping[str, Any], *location: str) -> tuple[Any, list[Problem]]:
        """The value that the mapping ``value`` at ``location`` names, and the problems in it."""
        where = format_location(location)
        if problems := _uses_variable_problems(value, declared, where):
            return None, problems
        data, table, problems = _opened(VariableFile, value, location, read)
        if table is None:
            return None, problems
        files.setdefault(_absolute(data.file, root), f"{where}.file")
        rows = _VariableData(data, table, where)
        return rows.value(), rows.problems

    problems: list[Problem] = []
    base = dict(declared)
    for name, value in declared.items():
        if isinstance(value, Mapping):
            base[name], found = cell(value, "vars", str(name))
            problems += found
    in_base = {(problem.location, problem.message) for problem in problems}
    expanded = {**config, "vars": base}
    variants = config.get("variants")
    for variant, override in variants.items() if isinstance(variants, Mapping) else ():
        own = override.get("vars") if isinstance(override, Mapping) else None
        changed = {}
        for name, change in own.items() if isinstance(own, Mapping) else ():
            if not isinstance(change, Mapping) or name not in declared:   # an unknown name is reported when the variables are filled in
                continue
            value = deep_merge(declared[name], change) if isinstance(declared[name], Mapping) else change
            where = f"variants.{variant}.vars.{name}"
            changed[name], found = cell(value, "variants", str(variant), "vars", str(name))
            for problem in found:
                key = problem.location.removeprefix(where)
                if (f"vars.{name}{key}", problem.message) in in_base:
                    continue
                only_in_base = _has_key(value, key) and not _has_key(change, key)
                problems.append(Problem(where, problem.message) if only_in_base else problem)
        if changed:
            expanded["variants"] = {**expanded["variants"], variant: {**override, "vars": {**own, **changed}}}
    if problems:
        raise _invalid_config(source, problems)
    return expanded, files
