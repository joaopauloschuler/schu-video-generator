"""Decimal and thousands marks of the numbers on screen (``vidgen.number_marks``)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from conftest import minimal_config
import vidgen.scenes  # noqa: F401 - registers the scene types
from vidgen import extensions, plotcore, registry
from vidgen.charts import LinearFit, short_number, tick_texts
from vidgen.config import parse_config
from vidgen.errors import VidgenError
from vidgen.layout import format_value, honest_format
from vidgen.number_marks import (
    ENGLISH_MARKS, NumberMarks, active_number_marks, localized_formula, set_active_number_marks, video_marks, written_marks,
)
from vidgen.project import Project
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.scene import NarratedScene

GERMAN, FRENCH, SWISS = written_marks("de"), written_marks("fr"), written_marks("de-CH")


@contextmanager
def in_marks(marks: NumberMarks) -> Iterator[None]:
    """As while a scene of a video with ``marks`` is built."""
    set_active_number_marks(marks)
    try:
        yield
    finally:
        set_active_number_marks(ENGLISH_MARKS)


# ----- the marks of a language and of a video -------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "marks"),
    [
        (None, ".,"), ("en", ".,"), ("en-ZA", ".,"), ("ja", ".,"), ("zh-Hant-TW", ".,"), ("ar", ".,"), ("mr", ".,"),
        ("de", ",."), ("pt-BR", ",."), ("es", ",."), ("es-AR", ",."), ("it", ",."), ("nl", ",."),
        ("fr", ",\u202f"), ("ru", ",\u202f"), ("no", ",\u202f"), ("pt-PT", ",\u202f"), ("de-AT", ",\u202f"),
        ("de-CH", ".’"), ("it-CH", ".’"), ("es-MX", ".,"), ("es-419", ".,"),
    ],
)
def test_marks_of_a_language(language: str | None, marks: str) -> None:
    assert "".join(written_marks(language)) == marks


def test_number_marks_of_a_video() -> None:
    def marks(**settings: object) -> NumberMarks:
        return video_marks(parse_config(minimal_config(**settings)))

    assert marks() == ENGLISH_MARKS
    assert marks(language="de") == GERMAN
    assert marks(language="de", number_marks="english") == ENGLISH_MARKS
    assert marks(number_marks={"decimal": ",", "thousands": ""}) == NumberMarks(",", "")
    assert marks(number_marks={"decimal": ",", "thousands": " "}) == FRENCH   # no line break inside a number
    for wrong, message in (({"decimal": ".", "thousands": "."}, "are both '.'"), ({"decimal": ".", "thousands": "1"}, "cannot be digits")):
        with pytest.raises(VidgenError, match=message):
            marks(number_marks=wrong)


def test_a_variant_and_the_fingerprint(make_project: Callable[..., Path]) -> None:
    root = make_project(minimal_config(language="de", variants={"english": {"number_marks": "english"}}))
    german, english = Project.load(root), Project.load(root, variant="english")
    assert (video_marks(german.config), video_marks(english.config)) == (GERMAN, ENGLISH_MARKS)
    before = scene_fingerprint(german, "intro")
    german.config.number_marks = "english"
    assert scene_fingerprint(german, "intro") != before


# ----- shared formatters ----------------------------------------------------------------------------


def test_format_value_changes_only_the_number() -> None:
    assert [format_value(1234.5, "{:,.1f}", marks=m) for m in (GERMAN, FRENCH, SWISS)] == ["1.234,5", "1\u202f234,5", "1’234.5"]
    assert format_value(1234.5, "ca. {:,.1f} (v2.0, est.)", " fl. oz", marks=GERMAN) == "ca. 1.234,5 (v2.0, est.) fl. oz"
    assert format_value(-1234.5, "${:,.2f}", marks=GERMAN) == "-$1.234,50"
    assert [format_value(0.5, f, marks=GERMAN) for f in ("{:.1%}", "{:g}", "{!s}", "{}")] == ["50,0%", "0,5", "0,5", "0,5"]
    assert format_value(0.0000312, honest_format([5, 0.0000312]), marks=GERMAN) == "3,12 × 10⁻⁵"
    assert format_value(-0.001, "{:.1f}", marks=GERMAN) == "0,0"
    with in_marks(GERMAN):
        assert format_value(1234.5, "{:,.1f}") == "1.234,5"
        assert format_value(1234.5, "{:,.1f}", marks=ENGLISH_MARKS) == "1,234.5"
    assert format_value(1234.5, "{:,.1f}") == "1,234.5"


def test_chart_numbers() -> None:
    assert (short_number(1500, marks=GERMAN), short_number(2.5e-8, marks=GERMAN)) == ("1,5k", "2,5 × 10⁻⁸")
    assert tick_texts([0, 2500, 5000], marks=GERMAN) == ["0", "2.500", "5.000"]
    assert tick_texts([0, 12500, 25000], marks=GERMAN) == ["0", "12,5k", "25,0k"]
    assert tick_texts([2010, 2015, 2020], years=True, marks=GERMAN) == ["2010", "2015", "2020"]
    assert tick_texts([20001, 20002], unit=" St.", marks=GERMAN) == ["20.001 St.", "20.002 St."]
    assert tick_texts([0, 1.25e-11, 2.5e-11], marks=GERMAN)[1] == "1,25 × 10⁻¹¹"
    assert tick_texts([0, 0.5], "{:.1f}", marks=GERMAN) == ["0,0", "0,5"]
    fit = LinearFit(0.52, -1234.5, 0.871)
    assert (fit.equation(5, marks=GERMAN), fit.r2_text(marks=GERMAN)) == ("y = 0,52x − 1234,5", "R² = 0,87")


def test_plot_numbers() -> None:
    def shown() -> list[object]:
        return [
            plotcore.tick_labels([0, 0.5, 1]).labels,
            plotcore.tick_labels([0.0, 2.5], "v. {:.1f}").labels,
            plotcore.tick_labels([1500.0, 2e4], "si", "Hz", scale="log").labels,
            plotcore.readout_text("v. max", 1.25, "fl. oz"),
            plotcore.value_with_error(1.234, 0.012, "a.u."),
            localized_formula("y = 0.5·max(x, 2)"),
        ]

    english = shown()
    with in_marks(GERMAN):
        assert shown() == [
            ["0,0", "0,5", "1,0"], ["v. 0,0", "v. 2,5"], ["1,5 kHz", "20 kHz"], "v. max = 1,25 fl. oz", "1,234 ± 0,012 a.u.", "y = 0,5·max(x; 2)",
        ]
    assert english == [
        ["0.0", "0.5", "1.0"], ["v. 0.0", "v. 2.5"], ["1.5 kHz", "20 kHz"], "v. max = 1.25 fl. oz", "1.234 ± 0.012 a.u.", "y = 0.5·max(x, 2)",
    ]


def test_counter_writes_the_marks_of_the_video(make_project: Callable[..., Path]) -> None:
    from manim import ValueTracker

    from vidgen.helpers import counter
    from vidgen.runtime import use_context

    with use_context(Project.load(make_project(minimal_config()))), in_marks(GERMAN):
        assert counter(ValueTracker(1234.5), "v. {:,.1f}").original_text == "v. 1.234,5"


# ----- scenes ---------------------------------------------------------------------------------------

NAMED = {
    "table": ({"header": ["n", "v"], "rows": [[12015, 0.5], [9999, 1.5]]}, "row:12,015"),
    "line_chart": ({"x": [0, 0.5, 1], "series": {"a": [1, 2.5, 3]}}, "point:a@0.5"),
    "histogram": ({"values": [500, 1500, 2500, 3500], "bin_width": 1000, "highlight": ["1,000-2,000"]}, "bin:1,000-2,000"),
}


@pytest.mark.parametrize("kind", NAMED)
def test_target_names_are_the_same_in_every_language(kind: str) -> None:
    raw, name = NAMED[kind]
    cls = registry.get(kind).cls
    english = cls.target_names(cls.Params.model_validate(raw))
    assert name in english
    with in_marks(GERMAN):
        assert cls.target_names(cls.Params.model_validate(raw)) == english


def test_table_and_line_chart_texts_drawn() -> None:
    table = registry.get("table").cls.Params.model_validate(NAMED["table"][0])
    assert table.texts(GERMAN)[0] == ["12.015", "0,5"] and table.texts()[0] == ["12,015", "0.5"]
    chart = registry.get("line_chart").cls
    params = chart.Params.model_validate({**NAMED["line_chart"][0], "x_format": "v.{:.1f}"})
    assert (chart.x_texts(params, GERMAN)[1], chart.x_texts(params)[1]) == ("v.0,5", "v.0.5")


@pytest.mark.parametrize(
    ("given", "english", "german"),
    [
        ({}, "1,234.5", "1.234,5"),
        ({"thousands": " "}, "1 234.5", "1 234,5"),
        ({"thousands": "."}, "1.234,5", "1.234,5"),
        ({"decimal_mark": ","}, "1.234,5", "1.234,5"),
        ({"decimal_mark": "."}, "1,234.5", "1,234.5"),
        ({"thousands": ",", "decimal_mark": "."}, "1,234.5", "1,234.5"),
        ({"thousands": ""}, "1234.5", "1234,5"),
    ],
)
def test_stat_marks(given: dict[str, str], english: str, german: str) -> None:
    from vidgen.scenes.key_number import format_number

    params = registry.get("stat").cls.Params.model_validate({"value": 1234.5, **given})
    assert format_number(1234.5, 1, params.marks()) == english
    with in_marks(GERMAN):
        assert format_number(1234.5, 1, params.marks()) == german


def test_a_scene_sets_the_marks_and_resets_them(make_project: Callable[..., Path]) -> None:
    class EnglishSentences(NarratedScene):
        local_numbers = False

    silent = {"id": "s", "type": "text_card", "params": {"text": "Hi"}, "duration": 0.2}
    project = Project.load(make_project(minimal_config(language="de", scenes=[silent])))
    spec = project.config.scenes[0]
    scene = registry.get("text_card").cls(spec, project)
    assert active_number_marks() == GERMAN
    scene.wait_seconds = lambda seconds, **_: None
    scene.tear_down()
    assert active_number_marks() == ENGLISH_MARKS
    set_active_number_marks(GERMAN)
    EnglishSentences(spec, project)
    assert active_number_marks() == ENGLISH_MARKS
    assert [k for k in ("orbit", "gwas", "mass_spectrum", "population") if registry.get(k).cls.local_numbers] == []


@pytest.mark.slow
@pytest.mark.render
def test_actions_find_english_names_in_a_german_video(make_project: Callable[..., Path], tmp_path: Path) -> None:
    from manim import tempconfig

    scenes = [
        {"id": kind, "type": kind, "params": raw, "beats": [{"text": "Eins."}, {"text": "Zwei.", "actions": [{"highlight": name}]}]}
        for kind, (raw, name) in NAMED.items()
    ]
    project = Project.load(make_project(minimal_config(language="de", scenes=scenes)))
    small = {"pixel_width": 160, "pixel_height": 90, "frame_rate": 5, "media_dir": str(tmp_path / "media"), "dry_run": True, "verbosity": "ERROR"}
    for spec in project.config.scenes:
        with tempconfig(small):
            scene = registry.get(spec.type).cls(spec, project, extensions.activate(project))
            scene.render()
            names = {name for target in scene._targets for name in target.names}
            assert NAMED[spec.id][1] in names
