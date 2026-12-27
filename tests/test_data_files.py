"""``data:`` of ``bar_chart``, ``line_chart``, ``pie`` and ``table``: lists read from a CSV file (:mod:`vidgen.data_files`). No rendering."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from vidgen.cli import project_problems
from vidgen.data_files import DATA_FILE_KEYS, _number
from vidgen.errors import VidgenError
from vidgen.narration_apply import apply_notes
from vidgen.project import CONFINE_ENV, Project
from vidgen.review import ReviewNote, ReviewNotes, check_notes
from vidgen.scenes.chart_data import MAX_TABLE_ROWS
from vidgen.scenes.pie import Pie

MakeProject = Callable[..., Path]

SALES = """# exported in May

Month,Revenue (EUR),Cost,Region,Note
2024-01,"1,200.50",900,EU,007
2024-02,1500,n/a,EU,
,,,,
2024-03,1400,950,US,${x} #1
"""
FILE = "assets/sales.csv"


def chart(kind: str, data: Any, **params: Any) -> dict[str, Any]:
    return {"id": "chart", "type": kind, "params": {"data": data, **params}, "beats": [{"text": "Look."}]}


def project(make_project: MakeProject, *scenes: dict[str, Any], csv: str | bytes = SALES, variant: str | None = None, **config: Any) -> Project:
    """The loaded project of ``scenes`` with ``csv`` in :data:`FILE`."""
    root = make_project(minimal_config(scenes=list(scenes), **config))
    (root / "assets").mkdir(exist_ok=True)
    (root / FILE).write_bytes(csv if isinstance(csv, bytes) else csv.encode("utf-8"))
    return Project.load(root, variant)


def params(make_project: MakeProject, kind: str, csv: str | bytes = SALES, **data: Any) -> dict[str, Any]:
    """What the params of a ``kind`` scene become."""
    loaded = project(make_project, chart(kind, {"file": FILE, **data}), csv=csv)
    assert loaded.source_data["scenes"][0]["params"] == loaded.config.scenes[0].params
    return loaded.config.scenes[0].params


def message(make_project: MakeProject, kind: str, data: Any, csv: str = SALES, **inline: Any) -> str:
    """The one problem of a ``kind`` scene, without what comes before its location."""
    with pytest.raises(VidgenError) as caught:
        project(make_project, chart(kind, data, **inline), csv=csv)
    (problem,) = caught.value.problems
    assert problem.line is not None and problem.scene == "chart"
    return f"{problem.location}: {problem.message}".removeprefix("scenes[0].params.data")


# ----- what the params become -----------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "data", "expected"), [
    ("bar_chart", {"labels": "Month", "values": "Revenue", "last": 2}, {"labels": ["2024-02", "2024-03"], "values": [1500, 1400]}),
    ("bar_chart", {"labels": "month", "series": ["Revenue (EUR)", {"column": "Revenue", "name": "Plan", "color": "accent"}], "where": {"Region": "EU"}},
     {"labels": ["2024-01", "2024-02"],
      "series": [{"name": "Revenue (EUR)", "values": [1200.5, 1500]}, {"name": "Plan", "values": [1200.5, 1500], "color": "accent"}]}),
    ("pie", {"labels": "Month", "values": "revenue", "first": 9}, {"labels": ["2024-01", "2024-02", "2024-03"], "values": [1200.5, 1500, 1400]}),
    ("line_chart", {"x": "Month", "series": ["Cost"]}, {"x": ["2024-01", "2024-02", "2024-03"], "series": [{"name": "Cost", "values": [900, None, 950]}]}),
    ("table", {"where": {"Region": "EU", "Revenue": 1500}},
     {"header": ["Month", "Revenue (EUR)", "Cost", "Region", "Note"], "rows": [["2024-02", 1500, "n/a", "EU", ""]]}),
    ("table", {"columns": ["Region", {"column": "Note", "name": "Part"}], "first": 1}, {"header": ["Region", "Part"], "rows": [["EU", "007"]]}),
], ids=["bars", "grouped bars", "pie", "lines", "whole table", "table"])
def test_the_file_gives_what_could_be_written_inline(make_project: MakeProject, kind: str, data: dict[str, Any], expected: dict[str, Any]) -> None:
    assert params(make_project, kind, **data) == expected


def test_the_other_params_stay_and_the_scene_validates(make_project: MakeProject) -> None:
    loaded = project(make_project, chart("bar_chart", {"file": FILE, "labels": "Month", "values": "Revenue"}, title="Sales", values=None))
    assert loaded.config.scenes[0].params.keys() == {"title", "labels", "values"} and project_problems(loaded) == []


def test_the_rest_of_percentages_from_a_file(make_project: MakeProject) -> None:
    scene = chart("pie", {"file": FILE, "labels": "Part", "values": "Share"}, unit="%", rest="Else")
    loaded = project(make_project, scene, csv="Part,Share\nRent,35\nFood,15\n")
    assert project_problems(loaded) == [] and Pie.Params(**loaded.config.scenes[0].params).percents() == ["35%", "15%", "50%"]


def test_other_scene_types_keep_their_data(make_project: MakeProject) -> None:
    loaded = project(make_project, chart("web", {"file": "none.csv"}, script="page.js"))
    assert loaded.config.scenes[0].params["data"] == {"file": "none.csv"} and loaded.data_files == {}


@pytest.mark.parametrize("csv", [
    "\ufeffMonth;Price\r\nMai;9,5\r\n".encode(), b"Month\tPrice\n\n Mai \t 9.5 \n", b'"Month","Price"\n"Mai","9.5"\n', b"Month, Price\nMai, 9.5",
], ids=["Excel CSV UTF-8", "tab", "quoted", "spaces"])
def test_file_forms(make_project: MakeProject, csv: bytes) -> None:
    decimal = {"decimal": ","} if b";" in csv else {}
    assert params(make_project, "table", csv, **decimal) == {"header": ["Month", "Price"], "rows": [["Mai", 9.5]]}


def test_commas_and_line_breaks_in_a_quoted_header_separate_nothing(make_project: MakeProject) -> None:
    assert params(make_project, "table", '"Month, of, 2024";"Price\n(EUR)"\n"Mai, Juni";9\n') == {"header": ["Month, of, 2024", "Price (EUR)"], "rows": [["Mai, Juni", 9]]}


def test_columns_of_numbers_and_of_text(make_project: MakeProject) -> None:
    csv = "Year,Users,Change,Mixed,,Who\n2020,1234567,+5,1,z,a\n2021,,-3,two,z,yes\n"
    assert params(make_project, "table", csv)["rows"] == [["2020", 1234567, "+5", "1", "a"], ["2021", "", "-3", "two", "yes"]]
    assert params(make_project, "line_chart", csv, x="Year", series=["Users"]) == {"x": [2020, 2021], "series": [{"name": "Users", "values": [1234567, None]}]}


def test_a_cell_with_a_variable_name_is_not_filled(make_project: MakeProject) -> None:
    loaded = project(make_project, chart("table", {"file": FILE, "columns": ["Month", "Note"], "last": 1}), vars={"x": "wrong"})
    assert loaded.config.scenes[0].params["rows"] == [["2024-03", "${x} #1"]]


def test_variables_and_variants_choose_the_file_and_the_rows(make_project: MakeProject) -> None:
    scene = chart("pie", {"file": "assets/${name}.csv", "labels": "Month", "values": "Revenue", "where": {"Region": "${region}"}})
    config = {"vars": {"name": "sales", "region": "US"}, "variants": {"eu": {"vars": {"region": "EU"}}}}
    assert project(make_project, scene, **config).config.scenes[0].params["labels"] == ["2024-03"]
    europe = project(make_project, scene, variant="eu", **config)
    assert europe.config.scenes[0].params["labels"] == ["2024-01", "2024-02"]
    assert europe.data_files == europe.without_overlays().data_files == {europe.root / FILE: "scenes[0].params.data.file"}


def test_the_config_file_keeps_its_data(make_project: MakeProject) -> None:
    loaded = project(make_project, chart("pie", {"file": FILE, "labels": "Month", "values": "Revenue"}))
    before = loaded.config_file.read_text(encoding="utf-8")
    note = ReviewNote(scene="chart", beat="chart_b1", offset=0.0, time=0.0, text="", beat_text="Look.", new_text="See.")
    apply_notes(loaded, check_notes(loaded, ReviewNotes(title="T", variant=None, preview=False, animatic=True, notes=[note]), False))
    assert loaded.config_file.read_text(encoding="utf-8") == before.replace("Look.", "See.")


def test_a_file_outside_the_allowed_folder_is_not_read(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(minimal_config(scenes=[chart("pie", {"file": "../x.csv", "labels": "a", "values": "b"})]))
    monkeypatch.setenv(CONFINE_ENV, str(root))
    with pytest.raises(VidgenError, match=r"data\.file: '\.\./x\.csv' is outside the allowed folder"):
        Project.load(root)


# ----- numbers --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("cell", "decimal", "number"), [
    ("1234", None, 1234), ("-3.5", None, -3.5), ("\u22122", None, -2), ("1e6", None, 1e6), (".5", None, 0.5), ("1 234", None, 1234), ("1\u202f234\u00a0567", None, 1234567),
    ("1,234,567", None, 1234567), ("1,234.56", None, 1234.56), ("0.234", None, 0.234), ("1.2345", None, 1.2345), ("1.234", None, 1.234),
    ("1,5", ",", 1.5), ("1.234", ",", 1234), ("1.234,5", ",", 1234.5), ("1,234", ".", 1234), ("0,234", ",", 0.234),
    ("1.5", ",", None), ("12,34", ".", None), ("12 34", None, None), ("1,23,456", None, None), ("45%", None, None), ("€5", None, None), ("5.", None, None),
    ("1e999", None, None), ("9" * 5000, None, None), ("ten", None, None), ("2024-01", None, None),
])
def test_numbers(cell: str, decimal: str | None, number: float | None) -> None:
    found = _number(cell, decimal, ",")
    assert found == number and isinstance(found, float) == isinstance(number, float)


@pytest.mark.parametrize(("cell", "delimiter", "reason"), [
    ("1,234", ",", "may be 1234 or 1.234"), ("-1.234", ";", "may be -1234 or -1.234"), ("1.234", "\t", "may be 1234 or 1.234"), ("1,5", ",", "decimal comma"), ("0,234", ",", "decimal comma"), ("1.234,5", ";", "decimal comma"),
])
def test_numbers_that_need_the_decimal_mark(cell: str, delimiter: str, reason: str) -> None:
    with pytest.raises(ValueError, match=f"'{cell}' .*{reason}.*; add decimal: \",\""):
        _number(cell, None, delimiter)


# ----- messages -------------------------------------------------------------------------------------

PIE = {"file": FILE, "labels": "Month", "values": "Revenue"}


@pytest.mark.parametrize(("kind", "data", "expected"), [
    ("pie", FILE, ": write a mapping: data: {file: assets/sales.csv, ...}"),
    ("bar_chart", {"file": FILE, "labels": "Month"}, ": bar_chart needs labels: and values: (or series:) in data"),
    ("bar_chart", {**PIE, "series": ["Cost"]}, ": give values: or series:, not both"),
    ("line_chart", {"file": FILE, "x": "Month"}, ": line_chart needs x: and series: in data"),
    ("bar_chart", {**PIE, "x": "Month"}, ".x: x is for line_chart"),
    ("table", {"file": FILE, "columns": [{"column": "Cost", "color": "accent"}]}, ".columns[0].color: a table's columns have no color; it is for the series of a chart"),
    ("pie", {**PIE, "first": 1, "last": 1}, ": give first: or last:, not both"),
    ("pie", {**PIE, "last": 0}, ".last: Input should be greater than or equal to 1"),
    ("pie", {**PIE, "where": {"Region": False}}, ".where: Region: YAML reads an unquoted yes, no, on, off, true or false as false; quote it"),
    ("pie", {**PIE, "where": {"Region": "EUU"}}, ".where.Region: no row has Region = 'EUU'; did you mean 'EU'?"),
    ("pie", {**PIE, "where": {"Region": "US", "Cost": 900}}, ".where.Cost: no row has Region = 'US' and Cost = 900; did you mean '950'?"),
    ("pie", {**PIE, "values": "Revenu"},
     ".values: assets/sales.csv has no column 'Revenu' (columns: Month, Revenue (EUR), Cost, Region, Note); did you mean 'Revenue (EUR)'?"),
    ("pie", {**PIE, "values": "Revenue (USD)"},
     ".values: assets/sales.csv has no column 'Revenue (USD)' (columns: Month, Revenue (EUR), Cost, Region, Note); did you mean 'Revenue (EUR)'?"),
    ("pie", {**PIE, "values": "Cost"}, ".values: assets/sales.csv, line 5, column 'Cost': 'n/a' is not a number; a pie needs a number in every row"),
    ("bar_chart", {**PIE, "values": "Note", "last": 2}, ".values: assets/sales.csv, line 5, column 'Note': the cell is empty; a bar chart needs a number in every row"),
    ("pie", {**PIE, "labels": "Note"}, ".labels: assets/sales.csv, line 5, column 'Note': the cell is empty; every row needs a label"),
    ("line_chart", {"file": FILE, "x": "Month", "series": ["Region"]},
     ".series[0]: assets/sales.csv, line 4, column 'Region': 'EU' is not a number; write the number alone (a unit goes in unit:)"),
    ("pie", {**PIE, "file": "assets/x.xlsx"}, '.file: assets/x.xlsx is a workbook; save the sheet as "CSV UTF-8"'),
])
def test_messages(make_project: MakeProject, kind: str, data: Any, expected: str) -> None:
    assert message(make_project, kind, data) == expected


@pytest.mark.parametrize(("csv", "expected"), [
    ("Month,Revenue\na,1\nb,\"1,234\"\n", ".values: assets/sales.csv, line 3, column 'Revenue': '1,234' may be 1234 or 1.234; add decimal: \",\" or decimal: \".\""),
    ('Month,Revenue\n"a\nb",1\nc,x\n', ".values: assets/sales.csv, line 4, column 'Revenue': 'x' is not a number; write the number alone (a unit goes in unit:)"),
    ("Month,Revenue\na,1,2\n", ".file: assets/sales.csv, line 2: 3 cells, but the header names 2 columns"),
    ('Month,Revenue\na,1\nb,"2\nc,3\n', '.file: assets/sales.csv, line 3: cannot read the row (unexpected end of data); is a quotation mark (") missing?'),
    ("Month,Revenue\n", ".file: assets/sales.csv: the file has a header but no data rows"),
    ("# nothing\n", ".file: assets/sales.csv: the file has no rows"),
    ("Month,Revenue (EUR),Revenue (USD)\na,1,2\n",
     ".values: 'Revenue' names 2 columns of assets/sales.csv ('Revenue (EUR)', 'Revenue (USD)'); write the whole header, or rename one in the file"),
])
def test_messages_about_the_file(make_project: MakeProject, csv: str, expected: str) -> None:
    assert message(make_project, "pie", PIE, csv) == expected


def test_a_missing_file_and_one_that_is_not_utf8(make_project: MakeProject) -> None:
    for name in ("assets/none.csv", "assets", "x" * 5000):
        assert message(make_project, "pie", {**PIE, "file": name}).startswith(f".file: {name}: file not found (looked for ")
    with pytest.raises(VidgenError, match=r'data\.file: assets/sales\.csv: not UTF-8 text \(line 2\); save it as UTF-8 \(Excel: "CSV UTF-8"\)'):
        project(make_project, chart("pie", PIE), csv="Month,Revenue\nMärz,1\n".encode("cp1252"))


def test_unclear_cells_and_too_many_rows_of_a_table(make_project: MakeProject) -> None:
    unclear = "Plan;Price\na;1.234\nb;\nc;5\n"
    assert message(make_project, "table", {"file": FILE}, unclear).startswith(": assets/sales.csv, line 2, column 'Price': '1.234' may be 1234 or 1.234")
    assert params(make_project, "table", unclear + "d;free\n")["rows"][0] == ["a", "1.234"]   # a column of text
    long = "n,m\n" + "a,1\n" * (MAX_TABLE_ROWS + 1)
    assert message(make_project, "table", {"file": FILE}, long) == ": assets/sales.csv gives 31 rows, a table shows up to 30: take some with first:, last: or where:"


def test_data_beside_inline_lists(make_project: MakeProject) -> None:
    assert message(make_project, "pie", PIE, labels=["a"], values=[1]) == ": data gives labels, values; remove labels: and values: from params, or data:"
    assert message(make_project, "table", {"file": FILE}, header=["a"]) == ": data gives header, rows; remove header: from params, or data:"


def test_the_problems_of_every_scene_are_one_error(make_project: MakeProject) -> None:
    scenes = [chart("pie", {**PIE, "values": "Revenu"}), {**chart("line_chart", {"file": FILE, "x": "Month", "series": ["Region", "Costs"]}), "id": "lines"}]
    with pytest.raises(VidgenError) as caught:
        project(make_project, *scenes)
    assert {problem.location for problem in caught.value.problems} == {
        "scenes[0].params.data.values", "scenes[1].params.data.series[0]", "scenes[1].params.data.series[1]"}


@pytest.mark.parametrize("kind", DATA_FILE_KEYS)
def test_params_without_a_project_refuse_data(kind: str) -> None:
    from vidgen import extensions, registry

    extensions.load_builtins()
    with pytest.raises(ValueError, match=f"data: is read when a project loads, in scenes of type {', '.join(DATA_FILE_KEYS)};"):
        registry.get(kind).cls.Params.model_validate({"data": {"file": FILE}, "labels": ["a"], "values": [1], "x": [1, 2], "series": {"a": [1, 2]}, "rows": [["a"]]})
