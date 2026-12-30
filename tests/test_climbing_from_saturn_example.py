"""examples/climbing-from-saturn (Step 474): the 3-minute film "Climbing from Saturn" as an example, source only. One
page module (`extensions/climb.js`, `data.shot` names a part of the route, `data.bar` where it starts) draws one
continuous flight from song time; the eight scenes only split the render. Validate only: no render and no synthesis."""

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

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "climbing-from-saturn"
SCORE = EXAMPLE / "assets" / "music" / "climb.yaml"
PAGE = EXAMPLE / "extensions" / "climb.js"
#: SHA-256 of the film's score file (line ends as "\n"): the example plays the score unchanged.
SCORE_SHA256 = "3e15300e53dbd3ad70f8665fcd934267627ce4a46e0a7d7e5cddaaa5b02b20a5"
BAR = Fraction(10, 3)         # 72 BPM, four beats: 100 frames at 30 fps
FILM_BARS = 54


def test_the_example_is_source_only_and_validates() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == [".gitignore", "README.md", "assets/music/climb.yaml", "extensions/climb.js",
                     "tools/profile.mjs", "video.yaml"]
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "exports/", "*.wav", "*.mp4"} <= set(ignored)
    project = Project.load(EXAMPLE)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems


def test_the_scenes_follow_the_bar_grid_and_the_score() -> None:
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        scenes = project.config.scenes
        assert [(s.type, s.params["fade"]) for s in scenes] == [("web", False)] * 8
        assert project.config.music.loop is False
        start = Fraction(0)
        for scene in scenes:
            assert scene.params["script"] == "extensions/climb.js", scene.id
            assert Fraction(scene.params["data"]["bar"]) * BAR == start, scene.id      # data.bar is where the scene starts
            start += Fraction(scene.duration).limit_denominator(1000)
        assert start == FILM_BARS * BAR                                                   # 54 bars = 180 s
    score = load_music_score(SCORE)
    assert not score.loop and score.tempo == 72
    # one scene per section of the score, named as it and as long as it
    with extensions.project_session(project):
        assert [(s.name, s.bars) for s in score.sections] == [
            (s.id, Fraction(s.duration).limit_denominator(1000) / BAR) for s in project.config.scenes]


def test_the_score_is_the_films_and_parses() -> None:
    text = SCORE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(text).hexdigest() == SCORE_SHA256
    assert range_warnings(load_music_score(SCORE)) == []


def test_the_page_draws_every_shot_where_the_scene_puts_it() -> None:
    page = PAGE.read_text(encoding="utf-8")
    # no music data and nothing loaded at run time: the picture does not follow the score
    assert "ctx.music" not in page and "fetch(" not in page
    shots = {name: (int(bar), int(bars)) for name, bar, bars in
             re.findall(r"^  (\w+): \{bar: (\d+), bars: (\d+)\}", page, flags=re.MULTILINE)}
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        keys = [scene.params["data"]["shot"] for scene in project.config.scenes]
        assert keys == list(shots)                                         # every shot drawn once, in the route's order
        for scene in project.config.scenes:
            bar, bars = shots[scene.params["data"]["shot"]]
            assert bar == scene.params["data"]["bar"], scene.id                         # the page's shot starts with the scene
            assert Fraction(scene.duration).limit_denominator(1000) == bars * BAR, scene.id
            assert "music_data" not in scene.params, scene.id


def test_the_readme_names_the_generator_internals_the_page_touches() -> None:
    page = PAGE.read_text(encoding="utf-8")
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    for internal in ("_flashes", "rings.texture", "uRing"):
        if internal in page:
            assert internal in readme, internal
