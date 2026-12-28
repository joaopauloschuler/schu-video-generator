"""Step 27 scene type ``timeline``: events along a horizontal (16:9) or vertical (9:16) axis,
revealed per beat with a growing progress line; spacing by date, periods, ``now`` and ``highlight``."""

from __future__ import annotations

import datetime
import logging
from pathlib import Path
from typing import Any

import pytest
import yaml
from manim import tempconfig

from conftest import minimal_config
from test_actions import beat_total, beats, laid_out, plays, render
from test_builtin_scenes import cls_of, expected_duration, render_scene
from test_comparison_table import safe_area_of
from test_schema import errors
from vidgen import extensions, registry, schema
from vidgen.cli import check_project, project_problems
from vidgen.project import Project
from vidgen.render.worker import frame_size
from vidgen.scenes.timeline import _spread, date_position
from vidgen.theme import Theme

FPS = 5
NARRATION = {"pad": 0.2, "words_per_second": 4.0}
SPACE = [
    {"date": 1957, "title": "Sputnik", "text": "First satellite in orbit", "icon": "satellite"},
    {"date": 1961, "title": "Gagarin", "text": "First human in space", "icon": "user"},
    {"date": 1969, "title": "Apollo 11", "icon": "moon"},
]
STATIONS = [
    {"date": 1971, "title": "Salyut", "until": 1986},
    {"date": 1973, "title": "Skylab", "until": 1979},
    {"date": 1986, "title": "Mir", "until": "2001-03"},
    {"date": 1998, "title": "ISS", "until": "now"},
    {"date": 2026, "title": "Today"},
    {"date": 2028, "title": "Gateway", "until": 2040},
]
PLAN = [{"date": "Day 1", "title": "Draft"}, {"date": "Day 2", "title": "Review"}, {"date": "Day 3", "title": "Ship"}]


def load(make_project, scenes: list[dict[str, Any]]) -> Project:
    return Project.load(make_project(minimal_config(scenes=scenes, narration=NARRATION)))


def params(**changes: Any) -> Any:
    return cls_of("timeline").validate_params({"events": SPACE, **changes}, Theme())


def three_beats() -> list[dict[str, str]]:
    return [{"text": "one two three four five six"}, {"text": "seven eight nine ten"}, {"text": "eleven twelve thirteen"}]


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


# ----- params ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("date", "expected"),
    [(1969, 1969.0), (2.5, 2.5), ("1969", 1969.0), (" -12.5 ", -12.5), ("2024-07", 2024 + 182 / 366),
     ("2023-01-01", 2023.0), ("2023-12-31", 2023 + 364 / 365), ("2024-13", None), ("Q3 2024", None), ("500 BC", None)],
)
def test_date_position(date: Any, expected: float | None) -> None:
    got = date_position(date)
    assert got == (pytest.approx(expected) if expected is not None else None)


def test_params_defaults_dates_and_positions() -> None:
    p = params()
    assert (p.orientation, p.sides, p.spacing, p.reveal, p.now_label) == ("auto", "auto", "even", "per_beat", "Now")
    assert [e.shown() for e in p.events] == ["1957", "1961", "1969"]
    assert p.positions() == [0.0, 0.5, 1.0]
    assert params(spacing="proportional").positions() == pytest.approx([0.0, 4 / 12, 1.0])
    events = [{"date": datetime.date(2024, 3, 1), "title": "a"}, {"date": 3.0, "title": "b"}, {"date": "Later", "title": "c", "at": 9}]
    p = cls_of("timeline").validate_params({"events": events}, Theme())
    assert [e.shown() for e in p.events] == ["2024-03-01", "3", "Later"]   # YAML reads 2024-03-01 as a date
    assert [e.position() for e in p.events][1:] == [3.0, 9.0]


@pytest.mark.parametrize(
    ("wanted", "need", "expected"),
    [
        ([0.0, 0.3, 1.0], 0.2, [0.0, 0.3, 1.0]),               # room everywhere: untouched
        ([0.0, 0.5, 0.52, 1.0], 0.1, [0.0, 0.46, 0.56, 1.0]),  # only the crowded pair moves
        ([0.0, 0.01, 0.6, 1.0], 0.1, [0.0, 0.1, 0.6, 1.0]),    # the ends stay
        ([0.0, 0.6, 0.99, 1.0], 0.1, [0.0, 0.6, 0.9, 1.0]),
        ([0.0, 0.0, 1.0, 1.0], 0.2, [0.0, 0.2, 0.8, 1.0]),     # equal dates
        ([0.0, 0.01, 0.02, 1.0], 1 / 3, [0.0, 1 / 3, 2 / 3, 1.0]),
    ],
)
def test_spread_moves_only_crowded_neighbours(wanted: list[float], need: float, expected: list[float]) -> None:
    assert _spread(wanted, [need] * (len(wanted) - 1), 0.0, 1.0) == pytest.approx(expected)


def test_periods_dates_and_positions() -> None:
    p = params(events=STATIONS, spacing="proportional", now=4, now_label="Today")
    assert [e.shown_period(p.now_label) for e in p.events] == ["1971–1986", "1973–1979", "1986\u00a0– 2001-03", "1998–Today", "2026", "2028–2040"]
    assert [e.shown() for e in p.events][:2] == ["1971", "1973"]   # targets and lookups keep the date
    assert "event:1971" in cls_of("timeline").target_names(p)
    assert p.positions() == pytest.approx([(y - 1971) / 69 for y in (1971, 1973, 1986, 1998, 2026, 2028)])   # 1: the last end
    ends = [y and pytest.approx((y - 1971) / 69) for y in (1986, 1979, 2001 + 59 / 365, 2026, None, 2040)]
    assert p.ends() == ends
    named = params(events=[{"date": "500 BC", "at": -500, "until": -27, "title": "Republic"}, SPACE[0]], spacing="proportional")
    assert named.events[0].shown_period("Now") == "500 BC" and named.ends() == [pytest.approx(473 / 2457), None]
    early = params(events=[{**SPACE[0], "until": 1960}, *SPACE[1:]], spacing="proportional")
    assert early.positions() == params(spacing="proportional").positions()


def test_events_are_referenced_by_index_date_or_title() -> None:
    p = params(highlight="Apollo 11", now="1961")
    assert p.event_index(p.highlight) == 2 and p.event_index(p.now) == 1
    assert p.event_index(0) == 0 and p.event_index(1969) == 2   # an int out of range is a date


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"events": SPACE[:1]}, "at least 2 items"),
        ({"events": SPACE * 4}, "at most 10 items"),
        ({"events": [{"date": "x", "title": ""}, SPACE[0]]}, "at least 1 character"),
        ({"events": [{"date": True, "title": "a"}, SPACE[0]]}, "True is not a date"),
        ({"events": [{"date": " ", "title": "a"}, SPACE[0]]}, "date must not be empty"),
        ({"events": [{"date": "1957", "title": "a", "colour": "red"}, SPACE[0]]}, "Extra inputs are not permitted"),
        ({"events": PLAN, "spacing": "proportional"}, r"needs a position for every event: events\[0\] \('Day 1'\)"),
        ({"events": SPACE[::-1], "spacing": "proportional"}, r"in time order; events\[1\] \('1961'\) comes before events\[0\]"),
        ({"events": [{**SPACE[0], "until": 1960}, SPACE[1]]}, r"events\[0\] \('1957'\): until needs spacing: proportional"),
        ({"events": [SPACE[0], {**SPACE[1], "until": "later"}], "spacing": "proportional"}, r"events\[1\] \('1961'\): until: 'later' is not a number, a year"),
        ({"events": [{**SPACE[0], "until": "1957"}, SPACE[1]], "spacing": "proportional"}, r"events\[0\] \('1957'\): until: '1957' is not after the event \(a year or month counts from its first day"),
        ({"events": [{**SPACE[0], "until": "now"}, SPACE[1]], "spacing": "proportional"}, r"events\[0\] \('1957'\): until: now needs the timeline's now"),
        ({"events": [SPACE[0], {**SPACE[1], "until": "now"}], "spacing": "proportional", "now": 0}, r"events\[1\] \('1961'\): until: now \('1957'\) is not after"),
        ({"events": [{**SPACE[0], "until": " "}, SPACE[1]], "spacing": "proportional"}, "until must not be empty"),
        ({"events": [{**SPACE[0], "until": True}, SPACE[1]], "spacing": "proportional"}, "True is not a date"),
        ({"highlight": "Vostok"}, "highlight: 'Vostok' is not an index"),
        ({"now": 7}, "now: 7 is not an index"),
        ({"events": [{"date": "x", "title": "a"}, {"date": "x", "title": "b"}], "highlight": "x"}, "names several events"),
        ({"orientation": "diagonal"}, "'auto', 'horizontal' or 'vertical'"),
        ({"sides": "both"}, "'auto', 'alternate' or 'one'"),
        ({"now_color": "nope"}, "unknown theme color 'nope'"),
    ],
)
def test_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception, match=message):
        params(**changes)


def test_target_names() -> None:
    cls = cls_of("timeline")
    assert cls.target_names(params(heading="H")) == ["heading", "axis", "event1", "event:1957", "event2", "event:1961", "event3", "event:1969"]
    assert cls.target_names(params())[:2] == ["axis", "event1"]


@pytest.mark.slow
def test_schema_accepts_numbers_and_text_as_dates() -> None:
    with registry.isolated():
        extensions.load_builtins()
        doc = schema.config_schema(registry.all(), [Theme()])
    scene = {"id": "t", "type": "timeline", "duration": 2}
    assert errors(doc, minimal_config(scenes=[{**scene, "params": {"events": SPACE, "highlight": 2, "now": "1961"}}])) == []
    assert errors(doc, minimal_config(scenes=[{**scene, "params": {"events": [{"date": [1], "title": "a"}, SPACE[0]]}}]))


def test_validate_checks_targets_and_params(make_project) -> None:
    scenes = [
        {"id": "t", "type": "timeline", "params": {"events": SPACE}, "beats": beats([{"highlight": "event:1961"}, {"dim": "axis"}], [{"zoom": "event:1970"}])},
    ]
    problems = project_problems(load(make_project, scenes))
    assert [p.location for p in problems] == ["scenes[0].beats[1].actions[0].target"]
    assert "unknown target 'event:1970' for scene type 'timeline'; did you mean" in problems[0].message and "'event:1969'" in problems[0].message
    root = make_project(minimal_config(scenes=[{"id": "a", "type": "timeline", "params": {"events": PLAN, "spacing": "proportional"}, "duration": 2}]))
    assert check_project(Project.load(root))[0].startswith("scenes[0].params: spacing: proportional needs a position")


def test_yaml_dates_load(make_project) -> None:
    """An unquoted YAML date (2024-03-15) is a date object: shown as written."""
    text = yaml.safe_dump(minimal_config(scenes=[{"id": "t", "type": "timeline", "duration": 2, "params": {"events": [
        {"date": "2024-03-15", "title": "a"}, {"date": "2024-06-01", "title": "b"}]}}]), sort_keys=False).replace("'2024-03-15'", "2024-03-15")
    root = make_project(minimal_config(scenes=[]))
    (root / "video.yaml").write_text(text, encoding="utf-8")
    p = Project.load(root).scene("t").params
    assert p["events"][0]["date"] == datetime.date(2024, 3, 15)
    assert [e.shown() for e in cls_of("timeline").validate_params(p, Theme()).events] == ["2024-03-15", "2024-06-01"]


# ----- rendering ------------------------------------------------------------------------------------


def parts(scene: Any) -> Any:
    return scene._drawing


def layout(make_project, size: tuple[int, int], **params: Any) -> Any:
    """The timeline laid out at the shape ``size``, not played."""
    root = make_project(minimal_config(format={"width": size[0] * 8, "height": size[1] * 8, "fps": 30},
                                       scenes=[{"id": "s", "type": "timeline", "duration": 2, "params": {"spacing": "proportional", **params}}]))
    fw, fh = frame_size(*size)
    with tempconfig({"pixel_width": size[0], "pixel_height": size[1], "frame_width": fw, "frame_height": fh}):
        return laid_out(Project.load(root), "s")


def is_horizontal(scene: Any) -> bool:
    """Whether the axis as drawn is (``scene.horizontal`` reads the frame of the moment)."""
    return bool(parts(scene).track.width > parts(scene).track.height)


def along(scene: Any, point: Any) -> float:
    """How far ``point`` is along the axis."""
    return float(point[0] if is_horizontal(scene) else -point[1])


@pytest.mark.parametrize(("size", "crowded"), [((160, 90), 0.6), ((90, 160), 1.0)])
def test_gaps_follow_the_years(make_project, size: tuple[int, int], crowded: float) -> None:
    events = [{"date": y, "title": f"In {y}"} for y in (1776, 1780, 1911, 1959)]
    scene = layout(make_project, size, events=events)
    at = [along(scene, m.get_center()) for m in parts(scene).markers]
    gaps = [b - a for a, b in zip(at, at[1:])]
    assert 2 * scene.radius + 0.25 - 1e-6 <= gaps[0] < crowded   # 4 years, just wide enough for its markers or texts
    assert gaps[1] / gaps[2] == pytest.approx(131 / 48, rel=0.12)


def test_crowded_dates_do_not_become_even_while_a_closer_layout_fits(make_project) -> None:
    events = [{"date": y, "title": f"The event of {y}", "text": "A detail"} for y in (1900, 1995, 1996, 1998, 2007, 2022)]
    at = [along(scene, m.get_center()) for scene in [layout(make_project, (90, 160), events=events)] for m in parts(scene).markers]
    assert at[1] - at[0] > 2 * (at[2] - at[1])


def assert_clear(scene: Any, size: tuple[int, int]) -> None:
    """The texts and bars are in the safe area, and no bar or stem touches a text."""
    d = parts(scene)
    safe = safe_area_of(size)
    for bar in d.bars.values():
        assert safe.contains(bar, tolerance=0.0)
    for card in d.cards:
        assert safe.contains(card, tolerance=0.01)
        others = [(bar, scene.bar_width / 2) for bar in d.bars.values()] + [(s, 0.0) for s in d.stems] + [(c, 0.0) for c in d.cards if c is not card]
        for other, half in others:   # apart along the axis or across it
            gaps = [abs(other.get_center()[j] - card.get_center()[j]) - (other.length_over_dim(j) + card.length_over_dim(j)) / 2 - half for j in (0, 1)]
            assert max(gaps) > 0.05


CROWD = [
    {"date": 1900, "title": "Radio wave"}, {"date": 1995, "title": "Web browser", "until": 2003}, {"date": 1996, "title": "Search"},
    {"date": 1998, "title": "Google founded", "until": 2022}, {"date": 1998, "title": "A month", "until": "1998-02"}, {"date": 2022, "title": "Chatbots"},
]


@pytest.mark.parametrize("sides", ["alternate", "one"])
@pytest.mark.parametrize("size", [(160, 90), (90, 160), (90, 90)])
def test_period_bars_span_their_dates_clear_of_the_texts(make_project, size: tuple[int, int], sides: str) -> None:
    scene = layout(make_project, size, events=STATIONS, now=4, sides=sides)
    d = parts(scene)
    assert sorted(d.bars) == [0, 1, 2, 3, 5]
    assert [bar.get_stroke_opacity() for bar in d.bars.values()] == [1.0, 1.0, 1.0, 1.0, 0.5]   # the last: after now
    assert all(any(m is bar for m in scene._events[i].mobject) for i, bar in d.bars.items())
    assert along(scene, d.track.get_end()) > along(scene, d.bars[5].get_end())   # the axis reaches past the last period
    k = 1 if is_horizontal(scene) else 0
    axis = d.track.get_start()[k]
    lanes = {i: round(abs(bar.get_center()[k] - axis), 6) for i, bar in d.bars.items()}   # Mir starts where Salyut ends
    assert lanes[0] == lanes[2] == lanes[5] and lanes[1] == lanes[3] == pytest.approx(lanes[0] + scene.lane_pitch)
    assert lanes[0] - scene.bar_width / 2 > scene.radius + 0.1   # clear of the now ring
    assert_clear(scene, size)


@pytest.mark.parametrize("events", [STATIONS, CROWD], ids=["stations", "crowd"])
@pytest.mark.parametrize("size", [(160, 90), (90, 160), (90, 90)])
def test_bars_and_markers_are_on_a_true_time_scale(make_project, size: tuple[int, int], events: list[dict[str, Any]]) -> None:
    scene = layout(make_project, size, events=events, now=4)
    d = parts(scene)
    dates = [e.position() for e in scene.params.events]
    at = [along(scene, m[0].get_center()) for m in d.markers]
    year = (at[-1] - at[0]) / (dates[-1] - dates[0])
    assert at == pytest.approx([at[0] + (date - dates[0]) * year for date in dates])
    inset = 2 * scene.bar_inset + scene.bar_width   # both ends, with the round caps
    ends = [scene.params._end(e) for e in scene.params.events]
    for i, bar in d.bars.items():
        years = ends[i] - dates[i]
        assert along(scene, bar.get_center()) == pytest.approx(at[i] + years * year / 2)
        drawn = along(scene, bar.get_end()) - along(scene, bar.get_start())
        assert drawn == pytest.approx(max(years * year - inset, 0.01))
    for i, stem in enumerate(d.stems):   # from the marker to its own text
        assert along(scene, stem.get_start()) == pytest.approx(at[i])
        k = 0 if is_horizontal(scene) else 1
        assert d.cards[i].get_critical_point([-1, -1, 0])[k] < stem.get_end()[k] < d.cards[i].get_critical_point([1, 1, 0])[k]


@pytest.mark.parametrize("size", [(160, 90), (90, 160)])
def test_crowded_markers_shrink_and_texts_stay_apart(make_project, size: tuple[int, int]) -> None:
    scene = layout(make_project, size, events=[{**e, "icon": "globe"} for e in CROWD])
    d = parts(scene)
    assert d.radii[0] == scene.icon_radius and len(d.markers[0]) == 2
    assert d.radii[1] < scene.dot_radius and len(d.markers[1]) == 1   # a dot, its icon has no room
    assert d.radii[3] == d.radii[4] >= scene.least_radius             # one date, one place
    assert_clear(scene, size)


@pytest.mark.render
@pytest.mark.parametrize("size", [(160, 90), (90, 160)])
@pytest.mark.parametrize(
    ("p", "timing"),
    [
        ({"heading": "The space race", "events": SPACE, "highlight": "Apollo 11"}, "three"),
        ({"events": SPACE, "spacing": "proportional", "now": 1}, "one"),
        ({"events": PLAN, "reveal": "all", "sides": "one"}, "three"),
        ({"events": PLAN[:2]}, "silent"),
        pytest.param({"heading": "Ten", "events": [{"date": f"Step {i}", "title": f"Event {i}", "text": "a short detail"} for i in range(1, 11)]}, "one", marks=pytest.mark.slow),
    ],
)
@pytest.mark.slow
def test_timeline_renders_within_its_beats_and_the_safe_area(p: dict[str, Any], timing: str, size: tuple[int, int], make_project, media: Path) -> None:
    extra = {"silent": {"duration": 2.0}, "one": {"beats": three_beats()[:1]}, "three": {"beats": three_beats()}}[timing]
    project = load(make_project, [{"id": "s", "type": "timeline", "params": p, **extra}])
    scene, duration, portrait = render_scene(project, "s", media, *size)
    assert portrait == (size[1] > size[0])
    axis = {round(float(m.get_center()[0 if portrait else 1]), 6) for m in parts(scene).markers}
    assert len(axis) == 1   # one horizontal axis in 16:9, one vertical in 9:16
    assert duration == pytest.approx(expected_duration(scene), abs=1.5 / FPS)
    assert all(scene.beat_busy[b] <= scene.beat_duration(b) + scene.pad + 1e-6 for b in scene.beat_busy)
    safe = safe_area_of(size)
    for t in scene.targets:
        assert safe.contains(t.mobject, tolerance=0.05), t.name


@pytest.mark.slow
@pytest.mark.render
def test_events_alternate_sides_without_overlap_and_the_progress_line_grows(make_project, media: Path) -> None:
    project = load(make_project, [{"id": "s", "type": "timeline", "params": {"events": SPACE}, "beats": three_beats()}])
    scene = render(project, "s", media)
    d = parts(scene)
    assert d.sides == [1, -1, 1]
    axis_y = d.track.get_y()
    assert d.cards[0].get_bottom()[1] > axis_y > d.cards[1].get_top()[1]   # above, below
    assert d.cards[0].get_right()[0] < d.cards[2].get_left()[0]            # same side: apart
    xs = [m.get_x() for m in d.markers]
    assert xs == sorted(xs) and all(abs(m.get_y() - axis_y) < 1e-6 for m in d.markers)
    for i, seg in enumerate(d.segments):   # each segment ends at its event's marker
        assert seg.get_end()[0] == pytest.approx(xs[i] - scene.radius, abs=1e-6)
    assert all(plays(scene, b.id) for b in scene.beats)   # one event per beat


@pytest.mark.render
@pytest.mark.slow
def test_vertical_axis_in_portrait_and_orientation_override(make_project, media: Path) -> None:
    project = load(make_project, [
        {"id": "v", "type": "timeline", "params": {"events": SPACE}, "beats": three_beats()},
        {"id": "h", "type": "timeline", "params": {"events": SPACE, "orientation": "horizontal"}, "beats": three_beats()},
    ])
    scene = render(project, "v", media, size=(90, 160))
    d = parts(scene)
    ys = [m.get_y() for m in d.markers]
    assert ys == sorted(ys, reverse=True) and len({round(m.get_x(), 6) for m in d.markers}) == 1   # top to bottom
    axis_x = d.markers[0].get_x()
    assert all((c.get_x() - axis_x) * side > 0 for c, side in zip(d.cards, d.sides))   # each on its side
    forced = render(project, "h", media, size=(90, 160))
    assert forced.horizontal and len({round(m.get_y(), 6) for m in parts(forced).markers}) == 1


@pytest.mark.render
def test_proportional_spacing_and_now(make_project, media: Path) -> None:
    events = [{"date": 2000, "title": "a"}, {"date": 2001, "title": "b"}, {"date": 2010, "title": "c"}, {"date": 2020, "title": "d"}]
    project = load(make_project, [{"id": "s", "type": "timeline", "params": {"events": events, "spacing": "proportional", "now": "c"}, "beats": three_beats()}])
    scene = render(project, "s", media)
    d = parts(scene)
    xs = [m.get_x() for m in d.markers]
    gaps = [b - a for a, b in zip(xs, xs[1:])]
    assert gaps[0] < gaps[1] and gaps[2] == pytest.approx(gaps[1] * 10 / 9, rel=0.25)
    assert gaps[0] >= 2 * scene.radius + 0.2   # pulled apart to keep the markers apart
    assert [type(s).__name__ for s in d.segments] == ["Line", "Line", "Line", "DashedLine"]   # after now: planned
    tag = d.cards[2][0]
    assert any(getattr(m, "original_text", "") == "Now" for m in tag.get_family())
    assert len(d.markers[2]) == 2   # ring around the now marker (disc + ring, no icons)


@pytest.mark.slow
@pytest.mark.render
def test_a_period_bar_grows_with_its_event_and_takes_the_highlight(make_project, media: Path) -> None:
    events = [{"date": 1914, "until": 1918, "title": "War"}, {"date": 1939, "until": 1945, "title": "War again"}]
    project = load(make_project, [{"id": "s", "type": "timeline", "params": {"events": events, "spacing": "proportional", "highlight": 1}, "beats": three_beats()}])
    scene = render(project, "s", media)
    bars = parts(scene).bars
    assert all(any(m is bar for m in scene.get_mobject_family_members()) for bar in bars.values())
    assert bars[1].get_stroke_color().to_hex().lower() == scene.theme.color("highlight").lower()
    assert bars[0].get_stroke_opacity() == pytest.approx(scene.dimmed_opacity, abs=0.02)
    assert bars[1].get_stroke_opacity() == 1.0


@pytest.mark.slow
@pytest.mark.render
def test_early_reveal_grows_the_line_but_not_the_skipped_event(make_project, media: Path) -> None:
    acts = beats([{"reveal": "event3"}], None, None)
    project = load(make_project, [{"id": "s", "type": "timeline", "params": {"events": SPACE}, "beats": acts}])
    scene = render(project, "s", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert scene.is_shown("event3") and scene.is_shown("event2")
    assert plays(scene, "s_b3") == []   # event 3 was on screen already
    seg_ids = [id(s) for s in parts(scene).segments]
    assert all(i in {id(m) for m in scene.mobjects} for i in seg_ids)


@pytest.mark.slow
@pytest.mark.render
def test_highlight_step_dims_the_others(make_project, media: Path) -> None:
    project = load(make_project, [{"id": "s", "type": "timeline", "params": {"events": PLAN, "highlight": 1}, "beats": three_beats() + [{"text": "the end"}]}])
    scene = render(project, "s", media)
    d = parts(scene)
    highlight = scene.theme.color("highlight").lower()
    assert d.cards[1][1].get_color().to_hex().lower() == highlight
    assert max(m.get_fill_opacity() for m in d.cards[0].family_members_with_points()) == pytest.approx(scene.dimmed_opacity, abs=0.02)


@pytest.mark.render
@pytest.mark.slow
def test_too_many_events_for_the_frame_warn(make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    text = "a long detail line that keeps going and going to fill the card with many words"
    events = [{"date": f"Phase {i}", "title": f"A rather long event title number {i}", "text": text} for i in range(1, 11)]
    project = load(make_project, [{"id": "s", "type": "timeline", "params": {"events": events}, "duration": 1.0}])
    with caplog.at_level(logging.WARNING):
        scene = render(project, "s", media, size=(90, 160))
    assert any("do not fit this frame at the readable size" in r.getMessage() and "split it into two timelines" in r.getMessage() for r in caplog.records)
    safe = safe_area_of((90, 160))
    assert all(safe.contains(t.mobject, tolerance=0.05) for t in scene.targets)
