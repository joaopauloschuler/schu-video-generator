"""examples/morning-drive (Step 468): three music films ("First Light", "The Long Dawn", "Twin Dawn"),
source only, each a project of its own with its score in assets/music; the scores are written by the
scripts in music/. Validate only: no render and no synthesis here."""

from __future__ import annotations

import importlib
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

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "morning-drive"
FILMS = {"first-light": ("E", "morningE.js", 13), "the-long-dawn": ("F", "morningF.js", 12), "twin-dawn": ("G", "morningG.js", 13)}
BAR = Fraction(240) / Fraction("69.2307692")


def test_the_example_holds_source_only() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == [
        ".gitignore", "README.md",
        "first-light/assets/music/morning_E.yaml", "first-light/extensions/morningE.js", "first-light/video.yaml",
        "music/compose_EF.py", "music/compose_G.py", "music/compose_helpers.py",
        "shared/web_cut.py",
        "the-long-dawn/assets/music/morning_F.yaml", "the-long-dawn/extensions/morningF.js",
        "the-long-dawn/extensions/morningF_sync.js", "the-long-dawn/tools/sync_make.py", "the-long-dawn/video.yaml",
        "twin-dawn/assets/music/morning_G.yaml", "twin-dawn/extensions/morningG.js", "twin-dawn/video.yaml",
    ]
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "*.wav", "*.mp4"} <= set(ignored)


@pytest.mark.parametrize("film", sorted(FILMS))
def test_each_film_validates_and_cuts_on_bars(film: str) -> None:
    letter, script, count = FILMS[film]
    project = Project.load(EXAMPLE / film)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems
    assert project.config.music.source == f"morning_{letter}"
    with extensions.project_session(project):
        scenes = project.config.scenes
        assert [s.type for s in scenes] == ["web_cut"] * count
        start = Fraction(0)
        for scene in scenes:
            assert scene.params["script"] == f"extensions/{script}", scene.id
            assert abs(Fraction(scene.params["data"]["t0"]).limit_denominator(10**7) - start) < Fraction(1, 1000), scene.id
            assert abs(start / BAR - round(start / BAR)) < Fraction(1, 1000), scene.id    # every scene starts on a bar line
            start += Fraction(scene.duration).limit_denominator(10**7)
        assert abs(start - 52 * BAR) < Fraction(1, 1000)                                  # 52 bars, as the score
    score = load_music_score(EXAMPLE / film / "assets" / "music" / f"morning_{letter}.yaml")
    assert range_warnings(score) == []
    assert sum(section.bars for section in score.sections) == 52


def test_the_scripts_write_the_scores_as_committed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(EXAMPLE / "music"))
    for name in ("compose_helpers", "compose_EF", "compose_G"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    ef = importlib.import_module("compose_EF")
    g = importlib.import_module("compose_G")
    for letter, make, film in (("E", ef.make_E, "first-light"), ("F", ef.make_F, "the-long-dawn"), ("G", g.make_G, "twin-dawn")):
        parts, tracks, _ = make()
        committed = yaml.safe_load((EXAMPLE / film / "assets" / "music" / f"morning_{letter}.yaml").read_text(encoding="utf-8"))
        assert committed["tracks"] == yaml.safe_load(yaml.safe_dump(tracks)), letter
        assert [s["name"] for s in committed["sections"]] == list(parts), letter
