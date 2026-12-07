"""examples/morning-drive-first-light, -the-long-dawn and -twin-dawn (Steps 468, 470): the three
"Morning Drive" music films, source only, one example each with its own score in assets/music, the
script that writes it in music/ and its own web_cut extension. Validate only: no render and no synthesis."""

from __future__ import annotations

import runpy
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

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
#: example name -> (score letter, page script, scene count)
FILMS = {"morning-drive-first-light": ("E", "morningE.js", 13),
         "morning-drive-the-long-dawn": ("F", "morningF.js", 12),
         "morning-drive-twin-dawn": ("G", "morningG.js", 13)}
BAR = Fraction(240) / Fraction("69.2307692")


def score_path(name: str) -> Path:
    return EXAMPLES / name / "assets" / "music" / f"morning_{FILMS[name][0]}.yaml"


@pytest.mark.parametrize("name", sorted(FILMS))
def test_each_example_holds_its_own_source_only(name: str) -> None:
    example = EXAMPLES / name
    letter, script, _ = FILMS[name]
    files = sorted(p.relative_to(example).as_posix() for p in example.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    extra = ["extensions/morningF_sync.js", "tools/sync_make.py"] if letter == "F" else []
    assert files == sorted([".gitignore", "README.md", "video.yaml", f"assets/music/morning_{letter}.yaml", f"extensions/{script}",
                            "extensions/webcut.py", "music/compose.py", "music/compose_helpers.py", *extra])
    ignored = (example / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "*.wav", "*.mp4"} <= set(ignored)
    config = yaml.safe_load((example / "video.yaml").read_text(encoding="utf-8"))
    assert "extensions" not in config                                       # its own extensions/ folder, nothing shared
    readme = (example / "README.md").read_text(encoding="utf-8")
    assert "one of three Morning Drive films" in readme
    assert all(f"../{other}/README.md" in readme and f"`examples/{other}`" in readme for other in FILMS if other != name)


def test_the_examples_share_identical_helper_copies() -> None:
    for relative in ("extensions/webcut.py", "music/compose_helpers.py"):
        assert len({(EXAMPLES / name / relative).read_bytes() for name in FILMS}) == 1, relative
    assert (EXAMPLES / "morning-drive-first-light" / "extensions" / "webcut.py").read_bytes() == \
        (EXAMPLES / "wormhole-drive" / "extensions" / "webcut.py").read_bytes()


@pytest.mark.parametrize("name", sorted(FILMS))
def test_each_film_validates_and_cuts_on_bars(name: str) -> None:
    letter, script, count = FILMS[name]
    project = Project.load(EXAMPLES / name)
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
    score = load_music_score(score_path(name))
    assert range_warnings(score) == []
    assert sum(section.bars for section in score.sections) == 52


@pytest.mark.parametrize("name", sorted(FILMS))
def test_each_script_writes_its_score_byte_for_byte(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "score.yaml"
    monkeypatch.syspath_prepend(str(EXAMPLES / name / "music"))
    monkeypatch.delitem(sys.modules, "compose_helpers", raising=False)
    monkeypatch.setattr(sys, "argv", ["compose.py", str(out)])
    runpy.run_path(str(EXAMPLES / name / "music" / "compose.py"), run_name="__main__")
    assert "BAR MISMATCH" not in capsys.readouterr().out
    assert out.read_bytes() == score_path(name).read_bytes()
