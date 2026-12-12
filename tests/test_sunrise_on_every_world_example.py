"""examples/sunrise-on-every-world (Step 471): the 40 s looping film "Sunrise on Every World" as an
example, source only. One page module (`extensions/sunrise.js`, `data.world` picks the shot, `data.bar`
where it starts) draws seven worlds from song time; the score loops. Validate only: no render and
no synthesis here."""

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

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "sunrise-on-every-world"
SCORE = EXAMPLE / "assets" / "music" / "sunrise_worlds.yaml"
PAGE = EXAMPLE / "extensions" / "sunrise.js"
#: SHA-256 of the film's score file (line ends as "\n"): the example plays the score unchanged.
SCORE_SHA256 = "d7f0f0fa5b2e3bca6693a03e03ad0e9b718ba4b8226f02cacdabcbd6921f9392"
BAR = Fraction(8, 3)          # 90 BPM, four beats: 80 frames at 30 fps
LOOP_BARS = 15


def test_the_example_is_source_only_and_validates() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == [".gitignore", "README.md", "assets/music/sunrise_worlds.yaml", "extensions/sunrise.js",
                     "extensions/webcut.py", "tools/loopcheck.py", "video.yaml"]
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "exports/", "*.wav", "*.mp4"} <= set(ignored)
    project = Project.load(EXAMPLE)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems


def test_the_scenes_follow_the_bar_grid_round_the_loop() -> None:
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        scenes = project.config.scenes
        assert [s.type for s in scenes] == ["web_cut"] * 7
        assert project.config.music.loop is True
        start = Fraction(0)
        for scene in scenes:
            assert scene.params["script"] == "extensions/sunrise.js", scene.id
            assert Fraction(scene.params["data"]["bar"]) * BAR == start, scene.id      # data.bar is where the scene starts
            start += Fraction(scene.duration).limit_denominator(1000)
        assert start == LOOP_BARS * BAR                                                   # 15 bars = 40 s, the loop
    score = load_music_score(SCORE)
    assert score.loop and score.tempo == 90 and sum(s.bars for s in score.sections) == LOOP_BARS


def test_the_score_is_the_films_and_parses() -> None:
    text = SCORE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(text).hexdigest() == SCORE_SHA256
    score = load_music_score(SCORE)
    assert range_warnings(score) == []
    assert len(score.tracks) == 16


def test_the_page_draws_every_world_where_the_scene_puts_it() -> None:
    page = PAGE.read_text(encoding="utf-8")
    assert "ctx.music" in page and "fetch(" not in page
    shots = {name: (int(a or 0), int(b)) for name, a, b in
             re.findall(r"^  (\w+): \{start: (?:(\d+) \* BAR|0), dur: (\d+) \* BAR", page, flags=re.MULTILINE)}
    names = {t.name for t in load_music_score(SCORE).tracks}
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        worlds = [scene.params["data"]["world"] for scene in project.config.scenes]
        assert set(worlds) == set(shots) and len(worlds) == len(shots)    # every scene's world is drawn, none left unused
        for scene in project.config.scenes:
            start, bars = shots[scene.params["data"]["world"]]
            assert start == scene.params["data"]["bar"], scene.id                       # the page's shot starts with the scene
            assert Fraction(scene.duration).limit_denominator(1000) == bars * BAR, scene.id
            tracks = scene.params["music_data"]["tracks"]
            assert set(tracks) <= names
            for track in tracks:
                assert f'"{track}"' in page, track       # every track sent is one the page reads
