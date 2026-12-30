"""examples/deep-space-flight (Step 469): the music film "Deep Space Flight" as an example, source only.
One page module (`extensions/flight.js`, `data.mode` picks the scene, `data.t0` is its start in the song)
on a drumless score written by music/compose.py. Validate only: no render and no synthesis here."""

from __future__ import annotations

import importlib
import re
import sys
from fractions import Fraction
from pathlib import Path

import pytest
import yaml

from vidgen import extensions
from vidgen.cli import validate_all
from vidgen.project import Project
from vidgen.studio import load_music_score
from vidgen.studio.render import range_warnings

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "deep-space-flight"
SCORE = EXAMPLE / "assets" / "music" / "deep_space_flight_score.yaml"
PAGE = EXAMPLE / "extensions" / "flight.js"
BAR = Fraction(52, 30)


def test_the_example_holds_source_only() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == [".gitignore", "README.md", "assets/music/deep_space_flight_score.yaml", "extensions/flight.js",
                     "music/compose.py", "video.yaml"]
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "*.wav", "*.mp4"} <= set(ignored)


def test_the_page_draws_every_mode_the_scenes_name() -> None:
    page = PAGE.read_text(encoding="utf-8")
    config = yaml.safe_load((EXAMPLE / "video.yaml").read_text(encoding="utf-8"))
    used = {scene["params"]["data"]["mode"] for scene in config["scenes"]}
    modes = set(re.findall(r"^  (\w+): \{$", page[page.index("const MODES = {"):], flags=re.MULTILINE))
    flights = set(re.findall(r"^  (\w+): +\{y: ", page, flags=re.MULTILINE))
    assert used == modes == flights and len(used) == 13
    assert config["music"]["source"] == "deep_space_flight_score"


def test_the_film_validates_and_cuts_on_bars() -> None:
    project = Project.load(EXAMPLE)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems
    with extensions.project_session(project):
        scenes = project.config.scenes
        assert [(s.type, s.params["fade"]) for s in scenes] == [("web", False)] * 13
        start = Fraction(0)
        for scene in scenes:
            assert scene.params["script"] == "extensions/flight.js", scene.id
            assert abs(Fraction(scene.params["data"]["t0"]).limit_denominator(10**7) - start) < Fraction(1, 1000), scene.id
            assert abs(start / BAR - round(start / BAR)) < Fraction(1, 1000), scene.id    # every scene starts on a bar line
            start += Fraction(scene.duration).limit_denominator(10**7)
        assert abs(start - 104 * BAR) < Fraction(1, 1000)                                  # 104 bars, as the score
    score = load_music_score(SCORE)
    assert range_warnings(score) == []
    assert sum(section.bars for section in score.sections) == 104
    assert len(score.tracks) == 10


def test_the_script_writes_the_score_as_committed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(EXAMPLE / "music"))
    monkeypatch.delitem(sys.modules, "compose", raising=False)
    compose = importlib.import_module("compose")
    committed = yaml.safe_load(SCORE.read_text(encoding="utf-8"))
    assert committed == yaml.safe_load(yaml.safe_dump(compose.make_score()))
