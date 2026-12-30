"""Render the exported Glass Lake recording and a short trip with a parked rover."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml

from vidgen.config import parse_config
from vidgen.web.entry import WebEntry, entry_of
from vidgen.web.page import WebPage

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "glass-lake"


@pytest.mark.render
@pytest.mark.slow
def test_glass_lake_at_double_speed(needs_chromium: None) -> None:
    config = parse_config(yaml.safe_load((EXAMPLE / "video.yaml").read_text(encoding="utf-8")))
    scene = config.scenes[0]
    entry = entry_of(scene.params)
    with WebPage(EXAMPLE, entry, scene_id=scene.id, size=(192, 108), fps=5, frames=43,
                 end=scene.duration / 2, data=scene.params["data"]) as page:
        race = page.frame(0)
        lit = page.frame(38)
        shore = page.frame(40)
        dark = page.frame(32)
        assert np.array_equal(lit, page.frame(38))
        assert np.array_equal(race, page.frame(0))
        assert {"trip.json", "__vidgen__/modules/journey.js", "__vidgen__/modules/space-sea-city.js"} <= page.loaded.keys()
        assert not page.refused and not page.missing
    for land in (race, shore):
        assert land[:, :, 0].mean() > land[:, :, 2].mean()
    assert dark[:, :, 2].mean() > dark[:, :, 0].mean()
    assert lit[:, :, 0].mean() > dark[:, :, 0].mean() + 10


@pytest.mark.render
@pytest.mark.slow
def test_glass_lake_parked_rover(needs_chromium: None, tmp_path: Path) -> None:
    for script in EXAMPLE.glob("*.js"):
        shutil.copy(script, tmp_path)
    trip = json.loads((EXAMPLE / "trip.json").read_text(encoding="utf-8"))
    rover = dict(trip["frames"][0], mode="rover")
    parking_position = {key: rover[key] for key in ("mode", "x", "y", "z", "yaw", "travel")}
    hike = dict(rover, mode="hike", time=1, x=rover["x"] + 3.6, parked=parking_position)
    trip["frames"] = [rover, hike, dict(hike, time=4, cut=False)]
    (tmp_path / "trip.json").write_text(json.dumps(trip), encoding="utf-8")
    with WebPage(tmp_path, WebEntry("script", "crossing.js"), scene_id="hike",
                 size=(192, 108), fps=5, frames=20) as page:
        drive = page.frame(0)
        parked = page.frame(5)
        ahead = page.frame(19)
    # Looking back at the six dark tyres fills the lower centre. Turning away clears it.
    for frame in (drive, parked):
        assert (frame[55:98, 58:134, 0] < 55).sum() > 300
    assert (ahead[55:98, 58:134, 0] < 55).sum() < 100
