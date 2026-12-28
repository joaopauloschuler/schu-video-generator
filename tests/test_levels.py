"""Scene type ``levels``: validation, targets, the order of the reveal, the rates, the widths, where the
texts stand in each frame, and one tiny render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import minimal_config
from test_actions import beats, render
from test_beat_reveals import played
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_photos import apart
from test_quiz import SQUARE, TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.cartoon.host_directing import RevealStep
from vidgen.number_marks import NumberMarks
from vidgen.project import Project
from vidgen.regions import readable_size
from vidgen.scenes.levels import MIN_WIDTH, rate_text
from vidgen.theme import Theme
from vidgen.yamlload import load_yaml

SALES: list[dict[str, Any]] = [
    {"label": "Visitors", "value": 12000},
    {"label": "Sign-ups", "value": 1800, "icon": "user"},
    {"label": "Paying", "value": 240, "text": "after the trial"},
]
NEEDS: list[dict[str, Any]] = [
    {"label": "Self-actualization"}, {"label": "Esteem"}, {"label": "Love and belonging"}, {"label": "Safety"},
    {"label": "Physiological needs", "text": "air, water, food, sleep"},
]
SEVEN: list[dict[str, Any]] = [
    {"label": label, "value": value}
    for label, value in (("Impressions", 1250000), ("Clicks", 84000), ("Visits", 61000), ("Sign-ups", 9200), ("Trials", 4100), ("Paying", 1300), ("Renewed", 910))
]
FUNNEL: dict[str, Any] = {"shape": "funnel", "heading": "From visit to sale", "levels": SALES, "rates": True}
PYRAMID: dict[str, Any] = {"shape": "pyramid", "heading": "Hierarchy of needs", "levels": NEEDS}


def params_of(**params: Any) -> Any:
    return cls_of("levels").validate_params(params, Theme())


def load(make_project: Any, scene_beats: list[dict[str, Any]] | None = None, **params: Any) -> Project:
    scene = {"id": "s", "type": "levels", "params": params, "beats": scene_beats or beats(None)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def built(project: Project, size: tuple[int, int], media: Path) -> Any:
    """The scene with every part in place, nothing played."""
    with frame(size, media):
        scene = registry.get("levels").cls(project.scene("s"), project, extensions.activate(project))
        scene.reveal = lambda *_, **__: None
        scene.finish = lambda: None
        scene.construct()
    return scene


def width_at(piece: Any, y: float) -> float:
    """The width of a level's slice at height ``y``."""
    corners = sorted(piece.get_vertices(), key=lambda corner: corner[1])
    (y0, w0), (y1, w1) = ((c[0][1], np.ptp([x for x, *_ in c])) for c in (
        [c for c in corners if abs(c[1] - edge) < 1e-6] for edge in (corners[0][1], corners[-1][1])))
    return float(np.interp(y, [y0, y1], [w0, w1]))


# ----- params ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"levels": SALES}, "shape"),
        ({**FUNNEL, "levels": SALES[:1]}, "at least 2 items"),
        ({**FUNNEL, "levels": [*SEVEN, {"label": "Eighth", "value": 1}]}, "at most 7 items"),
        ({**FUNNEL, "levels": [*SALES, {"label": " ", "value": 1}]}, "label is empty"),
        ({**FUNNEL, "levels": [*SALES, {"label": "Paying", "value": 1}]}, "levels: label 'Paying' is used twice"),
        ({**FUNNEL, "levels": [*SALES, {"label": "Loyal", "value": -1}]}, "greater than or equal to 0"),
        ({**FUNNEL, "levels": [*SALES, {"label": "Loyal"}]}, "rates: level 'Loyal' has no value"),
        ({**FUNNEL, "levels": [*SALES, {"label": "Loyal", "value": 0}]}, "rates: level 'Loyal' has the value 0"),
        ({**PYRAMID, "levels": SALES, "rates": True}, "rates needs shape: funnel"),
        ({**PYRAMID, "levels": SALES, "widths": "values"}, "widths: values needs shape: funnel"),
        ({**FUNNEL, "rates": False, "widths": "values", "levels": [*SALES, {"label": "Loyal"}]}, "widths: values: level 'Loyal' has no value"),
        ({**FUNNEL, "rates": False, "widths": "values", "levels": [{"label": "A", "value": 0}, {"label": "B", "value": 0}]}, "the first level, 'A', needs a value above 0"),
        ({**FUNNEL, "widths": "values", "levels": [*SALES, {"label": "Fans", "value": 300}]}, "level 'Fans' (300) is larger than 'Paying' above it (240)"),
        ({**FUNNEL, "highlight": True}, "highlight"),
        ({**FUNNEL, "highlight": 3}, "highlight: index 3 out of range (0..2)"),
        ({**FUNNEL, "highlight": "Buyers"}, "highlight: 'Buyers' is not one of the labels"),
        ({**FUNNEL, "value_format": "{:q}"}, "invalid number format"),
    ],
)
def test_params_errors(params: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        params_of(**params)
    assert message in str(caught.value)


def test_a_number_yaml_changed_is_refused() -> None:
    params = load_yaml("shape: funnel\nlevels:\n  - {label: A, value: 1:45}\n  - {label: B, value: 3}\n")
    with pytest.raises(Exception, match="1:45"):
        params_of(**params)


def test_targets_and_reveal_steps() -> None:
    cls = cls_of("levels")
    params = params_of(**FUNNEL, highlight="Paying")
    assert cls.target_names(params) == ["heading", "level1", "level:Visitors", "level2", "level:Sign-ups", "level3", "level:Paying", "rate1", "rate2"]
    assert cls.reveal_steps(params) == [RevealStep("level1"), RevealStep("level2"), RevealStep("level3"), RevealStep("level3", closing=True)]
    assert [step.focus for step in cls.reveal_steps(params_of(**PYRAMID))] == ["level5", "level4", "level3", "level2", "level1"]
    assert [step.focus for step in cls.reveal_steps(params_of(**{**PYRAMID, "reveal_from": "top"}))][0] == "level1"


def test_rates(monkeypatch: pytest.MonkeyPatch) -> None:
    assert params_of(**FUNNEL).rate_texts() == ["15%", "13.3%"]
    assert params_of(**{**FUNNEL, "rates": False}).rate_texts() == []
    pairs = [(3.0, 3.0), (5.0, 6.0), (400.0, 49.0), (0.3, 0.1), (1e6, 4600.0), (2000.0, 1.0), (1e8, 3.0), (1e6, 999600.0), (1e9, 999999999.0), (4.0, 50.0)]
    assert [rate_text(*pair) for pair in pairs] == ["100%", "120%", "12.3%", "33.3%", "0.46%", "0.05%", "0.000003%", "99.96%", "99.9999999%", "1,250%"]
    monkeypatch.setattr("vidgen.number_marks._active", NumberMarks(",", "."))
    assert rate_text(1800.0, 240.0) == "13,3%"


# ----- the reveal ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reveal_from", "shown"),
    [
        ("top", [["heading", "level1"], ["heading", "level1", "level2", "rate1"], ["heading", "level1", "level2", "level3", "rate1", "rate2"]]),
        ("bottom", [["heading", "level3"], ["heading", "level2", "level3", "rate2"], ["heading", "level1", "level2", "level3", "rate1", "rate2"]]),
    ],
)
def test_a_rate_comes_with_the_later_of_its_levels(make_project: Any, tmp_path: Path, reveal_from: str, shown: list[list[str]]) -> None:
    project = load(make_project, beats(None, None, None), **FUNNEL, reveal_from=reveal_from)
    assert list(played(project, tmp_path).values()) == shown


# ----- layout ----------------------------------------------------------------------------------------------


SCENES = {
    "funnel": FUNNEL, "pyramid": PYRAMID, "two": {**FUNNEL, "levels": SALES[:2], "heading": ""},
    "seven": {**FUNNEL, "levels": SEVEN}, "values": {**FUNNEL, "widths": "values"},
    "seven-pyramid": {**PYRAMID, "levels": [{"label": label} for label in ("Vision", "Mission", "Strategy", "Goals", "Projects", "Tasks", "Habits")]},
    "long-words": {"shape": "pyramid", "levels": [{"label": label} for label in (
        "Selbstverwirklichung", "Wertschätzung", "Zugehörigkeitsgefühl", "Sicherheitsbedürfnisse", "Physiologische Grundbedürfnisse")]},
    "long": {"shape": "pyramid", "levels": [
        {"label": "Systematic reviews of many trials", "text": "many trials pooled and weighed together", "icon": "book-open"},
        {"label": "Randomised trials", "text": "chance decides who gets the treatment", "icon": "users"},
        {"label": "Expert opinion and anecdotes", "text": "one person's experience"},
    ]},
}
FRAMES = {"wide": WIDE, "square": SQUARE, "tall": TALL}
#: The layouts checked in the default run.
FAST = {("funnel", "wide"), ("pyramid", "tall")}


@pytest.mark.parametrize(
    ("scene", "size"),
    [
        pytest.param(params, size, id=f"{name}-{shape}", marks=() if (name, shape) in FAST else pytest.mark.slow)
        for name, params in SCENES.items() for shape, size in FRAMES.items()
    ],
)
def test_layout(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture, scene: dict[str, Any], size: tuple[int, int]) -> None:
    built_scene = built(load(make_project, **scene), size, tmp_path)
    levels = [t for t in built_scene.targets if t.name.startswith("level")]
    rates = [t.mobject for t in built_scene.targets if t.name.startswith("rate")]
    heading = [t.mobject for t in built_scene.targets if t.name == "heading"]
    slices, blocks = [t.mobject[0] for t in levels], [t.mobject[-1] for t in levels]
    assert all(safe_area_of(size).contains(t.mobject, tolerance=0.03) for t in built_scene.targets)
    texts = [*heading, *(rate[1] for rate in rates), *blocks]
    assert all(apart(a, b) for i, a in enumerate(texts) for b in texts[:i])
    for i, (target, piece, block) in enumerate(zip(levels, slices, blocks)):
        if target.on_fill:   # wholly on its slice
            assert target.on_fill == ((block, piece),)
            assert piece.get_bottom()[1] <= block.get_bottom()[1] and block.get_top()[1] <= piece.get_top()[1]
            assert all(width_at(piece, y) >= block.width for y in (block.get_bottom()[1], block.get_top()[1]))
        else:   # beside every slice at its height, with the narrower levels
            assert all(block.get_left()[0] > other.get_right()[0] or apart(block, other) for other in slices)
            assert block.get_left()[0] > target.mobject[1].get_right()[0]
            narrower = levels[:i] if scene["shape"] == "pyramid" else levels[i + 1:]
            assert not any(other.on_fill for other in narrower)
    with frame(size, tmp_path):
        least = built_scene.text("H", size=readable_size()).height
    capitals = [block[0][0][0][0].height for block in blocks]   # each label begins with one
    assert max(capitals) < 1.06 * min(capitals) and min(capitals) >= 0.97 * least
    if scene is PYRAMID:
        assert not levels[0].on_fill and levels[-1].on_fill
    assert not caplog.records


def test_widths_follow_the_values(make_project: Any, tmp_path: Path) -> None:
    levels = [{"label": label, "value": value} for label, value in (("A", 1000), ("B", 400), ("C", 20), ("D", 1))]
    scene = built(load(make_project, shape="funnel", levels=levels, widths="values"), WIDE, tmp_path)
    pieces = [t.mobject[0] for t in scene.targets]
    tops = [width_at(piece, piece.get_top()[1]) / width_at(pieces[0], pieces[0].get_top()[1]) for piece in pieces]
    assert tops == pytest.approx([1, 0.4, MIN_WIDTH, MIN_WIDTH], abs=0.001)


@pytest.mark.slow
def test_texts_that_cannot_be_readable_are_warned_about(make_project: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    levels = [{"label": label, "text": "a text that goes on and on, longer than any viewer reads " * 5} for label in "ABC"]
    scene = built(load(make_project, shape="pyramid", levels=levels), WIDE, tmp_path)
    assert all(safe_area_of(WIDE).contains(t.mobject, tolerance=0.03) for t in scene.targets)
    assert "scene 's': the texts of the 3 levels do not fit this frame at the readable size" in caplog.text


# ----- rendering -------------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_the_highlight_dims_the_others_and_outlines_the_level(make_project: Any, tmp_path: Path) -> None:
    acts = beats([{"reveal": "level3", "at": 0.6}], None, None, None)   # early: beat 3 brings in its rate only
    scene = render(load(make_project, acts, **FUNNEL, highlight="Paying"), "s", tmp_path / "media")
    first, last, rate = (scene.find_targets(name)[0].mobject for name in ("level1", "level3", "rate1"))
    assert last[0].get_stroke_width() == scene.outline_width and last[0].get_stroke_color().to_hex() == scene.theme.color("highlight").upper()
    assert last[0].get_fill_opacity() == 1 and first[0].get_fill_opacity() == pytest.approx(scene.dimmed_opacity)
    assert rate[1][0][0].get_fill_opacity() == pytest.approx(scene.dimmed_opacity)
