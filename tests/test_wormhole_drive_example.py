"""examples/wormhole-drive (Step 467): the music film "Wormhole Drive" as an example, source only.
One page module (`extensions/drive.js`, `data.mode` picks the scene) reads the score through
`ctx.music` (`music_data`). Validate only: no render and no synthesis here."""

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

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "wormhole-drive"
SCORE = EXAMPLE / "assets" / "music" / "summer_drive.yaml"
PAGE = EXAMPLE / "extensions" / "drive.js"
#: SHA-256 of the film's score file (line ends as "\n"): the example plays the score unchanged.
SCORE_SHA256 = "57271acb1411d9a92ddca80ea62755ea4d86764ab5d1e3024d645c0b0eb891ae"
BAR = Fraction(52, 30)


def test_the_example_is_source_only_and_validates() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == [".gitignore", "README.md", "assets/music/summer_drive.yaml", "extensions/drive.js", "video.yaml"]
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "*.wav", "*.mp4"} <= set(ignored)
    project = Project.load(EXAMPLE)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems
    with extensions.project_session(project):
        scenes = project.config.scenes
        assert [(s.type, s.params["fade"]) for s in scenes] == [("web", False)] * 13
        start = Fraction(0)
        for scene in scenes:
            assert abs(start / BAR - round(start / BAR)) < Fraction(1, 1000), scene.id   # every scene starts on a bar line
            assert scene.params["script"] == "extensions/drive.js", scene.id
            assert "t0" not in scene.params["data"], scene.id                               # ctx.music.t0 is worked out by vidgen
            start += Fraction(scene.duration).limit_denominator(10**6)
        assert abs(start - 104 * BAR) < Fraction(1, 1000)                                  # 104 bars, as the score


def test_the_score_is_the_films_and_parses() -> None:
    text = SCORE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(text).hexdigest() == SCORE_SHA256
    score = load_music_score(SCORE)
    assert range_warnings(score) == []
    assert len(score.tracks) == 19


def test_the_page_draws_every_mode_and_reads_every_track_sent() -> None:
    page = PAGE.read_text(encoding="utf-8")
    assert "ctx.music" in page and "fetch(" not in page
    modes = set(re.findall(r"^MODES\.(\w+) = ", page, flags=re.MULTILINE))
    names = {t.name for t in load_music_score(SCORE).tracks}
    project = Project.load(EXAMPLE)
    with extensions.project_session(project):
        used = [scene.params["data"]["mode"] for scene in project.config.scenes]
        assert set(used) == modes                    # every scene's mode is drawn, and no mode is left unused
        for scene in project.config.scenes:
            tracks = scene.params["music_data"]["tracks"]
            assert set(tracks) <= names
            for track in tracks:
                assert f'"{track}"' in page, track       # every track sent is one the page reads
