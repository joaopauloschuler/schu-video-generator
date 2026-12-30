"""examples/sunrise-on-every-world-long (Step 473): the 3-minute landscape film "Sunrise on Every World" as an
example, source only. One page module (`extensions/sunrise.js`, `data.shot` picks the world, `data.bar` where it
starts) draws seven worlds from song time, one continuous shot each. Validate only: no render and no synthesis here."""

from __future__ import annotations

import hashlib
import re
from fractions import Fraction
from pathlib import Path

from vidgen import extensions
from vidgen.cli import validate_all
from vidgen.project import Project
from vidgen.studio import load_music_score
from vidgen.studio.render import range_warnings

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "sunrise-on-every-world-long"
SCORE = EXAMPLE / "assets" / "music" / "sunrise_long.yaml"
PAGE = EXAMPLE / "extensions" / "sunrise.js"
#: SHA-256 of the film's score file (line ends as "\n"): the example plays the score unchanged.
SCORE_SHA256 = "1942c3a95c2c7cf9e6566297ab1ad8d4befd2d98bbdb68faf9b66943de56ae21"
BAR = Fraction(8, 3)          # 90 BPM, four beats: 80 frames at 30 fps
FILM_BARS = 68


def test_the_example_is_source_only_and_validates() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == [".gitignore", "README.md", "assets/music/sunrise_long.yaml", "extensions/sunrise.js",
                     "tools/sun_cuts.mjs", "video.yaml"]
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "exports/", "*.wav", "*.mp4"} <= set(ignored)
    project = Project.load(EXAMPLE)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems


def test_the_scenes_follow_the_bar_grid_and_the_score() -> None:
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        scenes = project.config.scenes
        assert [(s.type, s.params["fade"]) for s in scenes] == [("web", False)] * 7
        assert project.config.music.loop is False
        start = Fraction(0)
        for scene in scenes:
            assert scene.params["script"] == "extensions/sunrise.js", scene.id
            assert Fraction(scene.params["data"]["bar"]) * BAR == start, scene.id      # data.bar is where the scene starts
            start += Fraction(scene.duration).limit_denominator(1000)
        assert start == FILM_BARS * BAR                                                   # 68 bars = 181.33 s
    score = load_music_score(SCORE)
    assert not score.loop and score.tempo == 90 and sum(s.bars for s in score.sections) == FILM_BARS


def test_the_score_is_the_films_and_parses() -> None:
    text = SCORE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(text).hexdigest() == SCORE_SHA256
    assert range_warnings(load_music_score(SCORE)) == []


def test_the_page_draws_every_shot_where_the_scene_puts_it() -> None:
    page = PAGE.read_text(encoding="utf-8")
    # no music data and nothing loaded at run time: the picture does not follow the score (a sunrise holds still)
    assert "ctx.music" not in page and "fetch(" not in page
    shots = {name: (int(bar), int(bars)) for name, bar, bars in
             re.findall(r"^  (\w+): +\{visit: \"\w+\", bar: (\d+), bars: (\d+),", page, flags=re.MULTILINE)}
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        keys = [scene.params["data"]["shot"] for scene in project.config.scenes]
        assert set(keys) == set(shots) and len(keys) == len(shots)        # every scene's shot is drawn, none left unused
        for scene in project.config.scenes:
            bar, bars = shots[scene.params["data"]["shot"]]
            assert bar == scene.params["data"]["bar"], scene.id                         # the page's shot starts with the scene
            assert Fraction(scene.duration).limit_denominator(1000) == bars * BAR, scene.id
            assert "music_data" not in scene.params, scene.id
