"""The ``map`` scene's ``route``: its geometry (``vidgen.scenes.map_route``), params, targets,
translation and drawing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from test_actions import laid_out
from test_schema import errors
from test_world_map import FPS, beat_total, load, map_scene, media, params, render  # noqa: F401
from vidgen import geo, registry, schema
from vidgen.regions import Region
from vidgen.scenes.map_route import clip_to, cut_at_edges, evenly_spaced, line_length, point_along, route_legs, unwrapped
from vidgen.theme import Theme
from vidgen.translation import extract_texts

TOKYO, LOS_ANGELES = (139.7, 35.7), (-118.2, 34.1)
PINS = [{"lon": -6.0, "lat": 37.4, "label": "Seville"}, {"lon": -43.2, "lat": -22.9, "label": "Rio"}, {"lon": 123.9, "lat": 10.3, "label": "Cebu"}]
VOYAGE = ["Seville", [-25, 5], "Rio", [-75, -56], [-170, 0], "Cebu"]


# ----- geometry -----------------------------------------------------------------------------------


def test_the_line_passes_through_every_place_and_splits_at_the_stops() -> None:
    places = [(0.0, 0.0), (10.0, 5.0), (12.0, 20.0), (40.0, 25.0)]
    legs = route_legs(places, [0, 2, 3])
    assert len(legs) == 2
    assert np.allclose(legs[0][0], places[0]) and np.allclose(legs[0][-1], places[2]) and np.allclose(legs[1][0], places[2])
    line = np.vstack(legs)
    for place in places:
        assert np.linalg.norm(line - place, axis=1).min() < 1e-9


def test_uneven_spacing_makes_no_loops() -> None:
    """Two places close together between far ones: a uniform spline would run back on itself."""
    (leg,) = route_legs([(0.0, 0.0), (50.0, 0.0), (51.0, 1.0), (100.0, 0.0)], [0, 3])
    assert (np.diff(leg[:, 0]) > 0).all()


def test_a_voyage_round_the_world_goes_on_past_180() -> None:
    lons = unwrapped([(0, 0), (-90, 0), (170, 0), (80, 0), (0, 0)])[:, 0]
    assert list(lons) == [0, -90, -190, -280, -360]


def test_tokyo_to_los_angeles_is_two_pieces_ending_on_both_edges() -> None:
    (leg,) = route_legs([TOKYO, LOS_ANGELES], [0, 1])
    east, west = cut_at_edges(leg, 0.0)
    assert np.allclose(east[0], TOKYO) and east[-1][0] == 180.0
    assert west[0][0] == -180.0 and np.allclose(west[-1], LOS_ANGELES)
    assert east[-1][1] == west[0][1]
    assert len(cut_at_edges(leg, 180.0)) == 1                               # a Pacific view: in one piece
    view = geo.MapView(geo.view_box("world"), Region(-6, -3, 6, 3))
    right, left = view.point(180.0, 0.0, wrap=False), view.point(-180.0, 0.0, wrap=False)
    assert right[0] == pytest.approx(-left[0]) and right[0] > 5
    assert np.allclose(view.point(190.0, 0.0), view.point(-170.0, 0.0, wrap=False))


def test_clipping_and_moving_along_the_pieces() -> None:
    line = np.array([[-3.0, 0.0, 0.0], [3.0, 0.0, 0.0], [3.0, 0.5, 0.0], [0.0, 0.5, 0.0]])
    pieces = [evenly_spaced(piece, 0.1) for piece in clip_to(line, Region(-1, -1, 1, 1))]
    assert [(p[0][0], p[-1][0]) for p in pieces] == [pytest.approx((-1, 1)), pytest.approx((1, 0))]
    gaps = np.linalg.norm(np.diff(pieces[0], axis=0), axis=1)
    assert np.allclose(gaps, gaps[0]) and 0.05 < gaps[0] <= 0.1 + 1e-9
    assert sum(line_length(p) for p in pieces) == pytest.approx(3.0)
    assert np.allclose(point_along(pieces, 0.5), [-0.5, 0, 0]) and np.allclose(point_along(pieces, 2.5), [0.5, 0.5, 0])
    assert np.allclose(point_along(pieces, 3.0), [0, 0.5, 0])
    assert clip_to(line, Region(5, 5, 6, 6)) == []


# ----- params, targets, translation ---------------------------------------------------------------


def test_route_params_legs_and_steps() -> None:
    p = params(pins=PINS, route=VOYAGE, steps=["France"])
    assert p.route.stops() == [0, 2, 5] and p.n_legs() == 2 and p.route.icon is None
    assert len(p.stages()) == 3 and p.stages()[2].empty()                    # a step for leg 2
    assert len(params(pins=PINS, route=VOYAGE, steps=["France", "Italy", "Spain"]).stages()) == 4
    assert params(pins=PINS, route={"through": VOYAGE, "icon": "ship"}, steps=[[], {"focus": True}]).steps[1].focus is True
    pacific = params(route=["Japan", [180, 40], "USA"], view="auto")
    box = geo.fit_view(pacific.points())
    assert box[2] > 180 and max(lat for _, lat in pacific.points()) > 39.9   # auto fits the line, over the date line


@pytest.mark.parametrize(
    ("route", "message"),
    [([[1, 2], "France"], "a route starts at a stop"),
     (["France", [1, 2]], "a route ends at a stop"),
     (["France"], "at least 2"),
     (["France", "Atlantis"], "route place 'Atlantis' is neither a pin label nor a country"),
     (["France", [200, 0], "Spain"], r"a place of a route as coordinates is \[lon, lat\]"),
     (["France", " ", "Spain"], "a place of a route cannot be empty"),
     (["France", "FR", "Spain"], "the same point"),
     (["Seville", [-6.0, 37.4], "Rio"], r"places 1 and 2\) are the same point"),
     ({"through": ["France", "Spain"], "icon": "shipp"}, "unknown icon")],
)
def test_route_errors(route: Any, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        params(pins=PINS, route=route)


def test_focus_on_a_step_without_items_or_leg_is_an_error() -> None:
    with pytest.raises(ValidationError, match=r"steps\[2\]: focus needs"):
        params(pins=PINS, route=VOYAGE, steps=[[], [], {"focus": True}])


def test_route_target_names() -> None:
    cls = registry.get("map").cls
    assert cls.target_names(params(pins=PINS[:2], route=["Seville", "Rio", "France"], steps=[[], [], "Italy"]))[-6:] == [
        "route", "leg1", "leg2", "step1", "step2", "step3"]


def test_schema_takes_a_route_and_its_list() -> None:
    doc = schema.params_schema(registry.get("map"), [Theme()])
    assert errors(doc, {"pins": PINS, "route": VOYAGE}) == []
    assert errors(doc, {"pins": PINS, "route": {"through": VOYAGE, "icon": "ship", "color": "accent"}}) == []
    assert errors(doc, {"route": "Seville"}) and errors(doc, {"route": {"icon": "ship"}})


@pytest.mark.parametrize("as_list", [True, False])
def test_stops_follow_a_translated_pin_label(as_list: bool) -> None:
    data = {"scenes": [{"id": "m", "type": "map", "params": {"pins": PINS, "route": VOYAGE if as_list else {"through": VOYAGE}}}]}
    _, references = extract_texts(data, lambda name: registry.get(name).cls.Params, lambda name: None, lambda name: None)
    assert sorted(references.values()) == [f"scenes.m.params.pins[{i}].label" for i in range(3)]
    assert all(".route" in place for place in references)


# ----- drawing ------------------------------------------------------------------------------------


@pytest.mark.parametrize("names", [["leg2", "leg3"], ["leg3", "leg2"]])
def test_legs_revealed_together_are_each_drawn_once(make_project, names: list[str]) -> None:
    """A second ``Create`` of a leg that is not on screen yet would start from its empty copy and erase it."""
    p = {"view": "world", "route": {"through": ["Japan", "USA", "Brazil", "South Africa"], "icon": "ship"}}
    scene = laid_out(load(make_project, [map_scene(p)]), "m")
    scene._apply_now([anim for name in names for anim in scene.entrance(name)])
    for leg in scene._legs:
        assert [float(line.get_arc_length()) for line in leg.lines] == pytest.approx([line_length(path) for path in leg.paths])
    assert np.allclose(scene._route_icon.tip, scene._legs[2].paths[-1][-1])
    assert scene.entrance("route") == [] and scene._step(2) == []


@pytest.mark.render
@pytest.mark.slow
def test_route_is_drawn_leg_by_leg_with_its_icon(make_project, media: Path) -> None:  # noqa: F811
    p = {"view": "world", "pins": PINS[:2], "steps": [{"focus": 2}],
         "route": {"through": ["Seville", "Rio", [-170, 0], "Philippines", "India"], "icon": "ship"}}
    acts = {"b2": [{"reveal": "leg2"}], "b3": [{"reveal": "route"}]}
    scene = render(load(make_project, [map_scene(p, n_beats=3, **acts)]), "m", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert {n for t in scene.targets for n in t.names} == set(type(scene).target_names(scene.params))
    assert all(scene.is_shown(f"leg{n}") for n in (1, 2, 3)) and scene.is_shown("route")
    assert [len(leg.lines) for leg in scene._legs] == [1, 2, 1]              # leg 2 crosses the date line
    assert [len(leg.dots) for leg in scene._legs] == [0, 1, 1]               # stops that are no pins
    assert scene._cameras[1] is not None and scene._cameras[2] is None
    assert {round(float(line.get_stroke_width()), 6) for leg in scene._legs for line in leg.lines} == {4.0}   # the camera is back
    india = scene._view.point(*geo.find_country("India").label)
    icon = scene._route_icon
    assert icon.get_center()[0] == pytest.approx(india[0]) and icon.get_bottom()[1] > india[1]
    assert icon.size == pytest.approx(1.0) and icon.picture.height == pytest.approx(icon.plate.height, rel=1e-3)
