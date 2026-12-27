"""Texts of only spaces: empty where vidgen draws none, refused by ``vidgen validate`` where a text
is required, kept where a space means something; an extension's empty text is named by the worker."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated, Any

import pytest
from manim import tempconfig
from pydantic import Field, ValidationError

from conftest import minimal_config, write_files
from vidgen import extensions, registry
from vidgen.api import SceneParams, TranslatableWords
from vidgen.cli import check_project
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.worker import render_scene
from vidgen.validation import validation_error_lines

VALUES = {"labels": ["a", "b"], "values": [1, 2]}
LINE = {"x": ["a", "b", "c"], "series": {"s": [1, 2, 1]}}
EVENTS = [{"date": 1900, "title": "One"}, {"date": 1950, "title": "Two"}]


def params_of(kind: str, params: dict[str, Any]) -> Any:
    extensions.load_builtins()
    return registry.get(kind).cls.validate_params(params)


@pytest.mark.parametrize(
    ("kind", "params", "problem"),
    [
        ("text_card", {"text": " "}, "text: String should have at least 1 character"),
        ("title", {"title": " \n"}, "title: String should have at least 1 character"),
        ("title", {"title": "A", "authors": ["Ana", " "]}, "authors[1]: String should have at least 1 character"),
        ("icon_grid", {"items": [{"icon": "cpu", "label": " "}]}, "items[0].label: String should have at least 1 character"),
        ("comparison", {"columns": [{"heading": "A", "points": ["x", " "]}, {"heading": "B", "points": ["y"]}]},
         "columns[0].points[1].text: String should have at least 1 character"),
        ("heatmap", {"rows": ["a", " "], "values": [[1], [2]]}, "rows[1]: String should have at least 1 character"),
        ("bar_chart", {"labels": ["a", " "], "series": [{"name": "x", "values": [1, 2]}, {"name": "y", "values": [1, 2]}]},
         "labels[1] is empty; with series every category needs a label"),
        ("line_chart", {**LINE, "x": ["a", " ", "c"]}, "x[1] is empty; every x needs a text"),
        ("line_chart", {**LINE, "series": {"": [1, 2, 1]}}, "series: number 1 has an empty name"),
        ("line_chart", {**LINE, "forecast_from": "b", "forecast_label": " "}, "forecast_label is empty"),
        ("timeline", {"events": EVENTS, "now": 0, "now_label": " "}, "now_label is empty"),
        ("pie", {"labels": ["a", " "], "values": [1, 2]}, "labels[1] is empty; every slice needs a name"),
        ("pie", {"labels": ["a"], "values": [30], "unit": "%", "rest": " "}, "rest is empty; every slice needs a name"),
        ("pie", {"labels": ["a", "b", "c"], "values": [96, 2, 2], "other_below": 5, "other_label": " "}, "other_label is empty"),
    ],
)
def test_a_blank_text_that_is_always_drawn_is_refused_where_it_is_written(
    kind: str, params: dict[str, Any], problem: str, make_project: Callable[..., Path]
) -> None:
    found = check_project(Project.load(make_project(minimal_config(scenes=[{"id": "s", "type": kind, "params": params, "duration": 1}]))))
    assert len(found) == 1 and found[0].endswith(problem), found


@pytest.mark.parametrize(
    ("kind", "params", "name"),
    [
        ("bar_chart", VALUES, "title"),
        ("bullets", {"items": ["a"]}, "heading"),
        ("chapter", {"title": "A"}, "number"),
        ("line_chart", LINE, "y_label"),
        ("pie", {**VALUES, "donut": True}, "center"),
        ("stat", {"value": 3}, "label"),
        ("3d", {"objects": [{"id": "crate"}]}, "title"),
    ],
)
def test_a_blank_text_that_may_be_left_out_is_an_empty_one(kind: str, params: dict[str, Any], name: str) -> None:
    assert params_of(kind, {**params, name: "  "}) == params_of(kind, {**params, name: ""})


def test_a_blank_text_that_renders_stays_as_written() -> None:
    assert params_of("stat", {"value": 1234, "thousands": " "}).thousands == " "
    assert params_of("line_chart", {**LINE, "series": {" ": [1, 2, 1]}}).series_list()[0].name == " "
    assert params_of("line_chart", {**LINE, "forecast_label": " "}).forecast_label == " "
    assert params_of("timeline", {"events": EVENTS, "now_label": " "}).now_label == " "
    assert params_of("bar_chart", {**VALUES, "reference_lines": [{"value": 1, "label": " "}]}).reference_lines[0].label == " "
    assert params_of("orbit", {"central": {"preset": "sun", "label": " "}, "bodies": [{"preset": "earth"}]}).central.label == " "
    assert params_of("pie", {"labels": ["a", " "], "values": [1, 2], "legend": True}).labels == ["a", " "]
    assert params_of("pie", {"labels": ["a", " ", "c"], "values": [96, 2, 2], "other_below": 5}).slices()[1].label == "Other"


def test_a_text_that_refuses_blanks_keeps_its_json_schema() -> None:
    extensions.load_builtins()
    properties = registry.get("title").params_model.model_json_schema()["properties"]
    assert properties["title"]["minLength"] == properties["authors"]["items"]["minLength"] == 1
    assert properties["title"]["x-vidgen-text"] == properties["authors"]["items"]["x-vidgen-text"] == "text"


def test_a_length_limit_on_an_extensions_text_is_told_in_characters() -> None:
    class Params(SceneParams):
        tags: list[Annotated[TranslatableWords, Field(min_length=2, max_length=4)]]
        note: TranslatableWords | None = Field(default=None, max_length=1)

    with pytest.raises(ValidationError) as refused:
        Params(tags=["a", "abcd", "abcde"], note="ab")
    assert validation_error_lines(refused.value, (), Params) == [
        "tags[0]: String should have at least 2 characters",
        "tags[2]: String should have at most 4 characters",
        "note: String should have at most 1 character",
    ]


def test_a_bar_or_a_slice_without_a_name_is_a_target_by_its_number() -> None:
    bars = params_of("bar_chart", {"labels": ["2019", " ", "2021"], "values": [1, 2, 3]})
    assert registry.get("bar_chart").cls.target_names(bars) == ["bar1", "bar:2019", "bar2", "bar3", "bar:2021"]
    slices = params_of("pie", {"labels": ["a", " "], "values": [1, 2], "legend": True})
    assert registry.get("pie").cls.target_names(slices) == ["slice1", "slice:a", "slice2", "legend"]


NOTES = '''
    from vidgen.api import NarratedScene, SceneParams, TranslatableStr, fit_text, scene

    @scene("notes")
    class Notes(NarratedScene):
        class Params(SceneParams):
            heading: str = ""
            notes: list[TranslatableStr] = []

        def construct(self):
            for text in [self.params.heading, *self.params.notes]:
                self.add(fit_text(text, 4))
            self.wait(0.2)
'''


@pytest.fixture
def small_project(make_project: Callable[..., Path]) -> Iterator[Callable[..., Path]]:
    """Makes a project of one scene, 160x90; restores the Manim config a render in this process changes."""

    def make(kind: str, params: dict[str, Any], **scene: Any) -> Path:
        size = {"width": 160, "height": 90, "fps": 5}
        root = make_project(minimal_config(format=size, preview=size, scenes=[{"id": "s", "type": kind, "params": params, **scene}]))
        write_files(root, {"extensions/notes.py": NOTES})
        return root

    with tempconfig({}):
        yield make


@pytest.mark.render
@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"heading": "A", "notes": ["x", " "]}, "scene 's' (type notes): a text to draw is empty; these are empty or only spaces: params.notes[1]"),
        ({}, "scene 's' (type notes): a text to draw is empty; none is empty in its params: look at its actions, overlays and code"),
    ],
)
def test_the_worker_names_the_empty_text_of_an_extensions_scene(small_project: Callable[..., Path], params: dict[str, Any], message: str) -> None:
    with pytest.raises(VidgenError) as stopped:
        render_scene(small_project("notes", params, duration=0.2), "s", True)
    assert str(stopped.value) == message


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize("extra", [{}, {"horizontal": True}, {"changes": [[3, 1, 2]], "sort": True}], ids=["vertical", "horizontal", "sorted"])
def test_a_bar_without_a_label_renders(small_project: Callable[..., Path], extra: dict[str, Any]) -> None:
    beats = [{"text": "One two."}, {"text": "Three.", "actions": [{"highlight": "bar2"}]}]
    root = small_project("bar_chart", {"labels": ["2019", "", "2021"], "values": [1, 2, 3], **extra}, beats=beats)
    assert render_scene(root, "s", True).is_file()
