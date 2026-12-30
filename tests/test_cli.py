"""CLI: validate, init, stubs, error reporting."""

from __future__ import annotations

import json
import runpy
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image

from conftest import minimal_config
from vidgen import __version__, cli
from vidgen.api import decode_audio, film_timings
from vidgen.cli import main
from vidgen.config import parse_config
from vidgen.project import Project


@pytest.mark.slow
def test_validate_ok(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(variants={"vertical": {"format": {"width": 1080, "height": 1920}}}))
    assert main(["validate", str(root)]) == 0
    out = capsys.readouterr().out
    assert "title:     Test video" in out
    assert "scenes:    2" in out
    assert "beats:     3" in out
    assert "duration:  ~0:04" in out
    assert "variants:  vertical" in out


def test_validate_bad_config(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    data = minimal_config()
    data["scenes"][0]["beats"][0]["id"] = "bad id"
    root = make_project(data)
    assert main(["validate", str(root)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: video.yaml: invalid config\n")
    assert "scenes[0].beats[0].id" in captured.err
    assert "Traceback" not in captured.err


def test_validate_checks_every_variant(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(variants={"broken": {"format": {"fps": -1}}}))
    assert main(["validate", str(root)]) == 1
    assert "[variant broken] video.yaml:20  format.fps: Input should be greater than 0" in capsys.readouterr().err


def test_validate_defaults_to_cwd(make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(make_project())
    assert main(["validate"]) == 0


def test_missing_project(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", str(tmp_path / "missing")]) == 1
    assert capsys.readouterr().err.startswith("error: project not found")


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_init_scaffold(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "my_new-video"
    assert main(["init", str(target)]) == 0
    assert (target / "video.yaml").is_file()
    assert (target / "assets").is_dir()
    assert (target / "extensions").is_dir()
    assert not list((target / "extensions").glob("*.py"))  # example must not be auto-imported
    assert list((target / "extensions").glob("example.py*"))
    data = yaml.safe_load((target / "video.yaml").read_text(encoding="utf-8"))
    cfg = parse_config(data)
    assert cfg.title == "My New Video"
    assert [s.type for s in cfg.scenes] == ["title", "bullets", "end_card"]
    assert cfg.scenes[0].params["title"] == "My New Video"
    capsys.readouterr()


def test_init_scaffold_validates(tmp_path: Path) -> None:
    target = tmp_path / "scaffold"
    assert main(["init", str(target)]) == 0
    assert main(["validate", str(target)]) == 0


def test_init_web_short_is_valid_before_and_after_its_sound(tmp_path: Path) -> None:
    target = tmp_path / "film"
    assert main(["init", str(target), "--example", "web-short"]) == 0
    assert main(["validate", str(target)]) == 0
    runpy.run_path(str(target / "assets" / "make_sound.py"))
    config = target / "video.yaml"
    text = config.read_text(encoding="utf-8")
    assert text.count("\n# music:") == 1
    config.write_text(text.replace("\n# music:", "\nmusic:"), encoding="utf-8")
    assert main(["validate", str(target)]) == 0
    project = Project.load(target)
    assert project.config.music.source == "assets/soundtrack.wav"
    samples = decode_audio(target / "assets" / "soundtrack.wav")
    assert len(samples) == round(film_timings(project)["duration"] * 48000)


@pytest.mark.render
@pytest.mark.slow
def test_init_web_short_draws_a_box_that_jumps(tmp_path: Path) -> None:
    target = tmp_path / "film"
    assert main(["init", str(target), "--example", "web-short"]) == 0
    cues = json.loads((target / "extensions" / "cues.json").read_text(encoding="utf-8"))
    tops = []
    for name, at in (("down", cues["jump"]), ("up", (cues["jump"] + cues["land"]) / 2)):
        still = tmp_path / f"{name}.png"
        assert main(["still", str(target), "--scene", "film", "--at", str(at), "--size", "90x160", "--out", str(still)]) == 0
        beside_mouth = np.asarray(Image.open(still).convert("L"))[:, 33:36]
        tops.append(int(np.flatnonzero((beside_mouth > 90).all(axis=1))[0]))
    assert tops[1] < tops[0] - 10


def test_init_leaves_out_what_pip_compiled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(cli.TEMPLATES_DIR, tmp_path / "templates")
    compiled = tmp_path / "templates" / "web-short" / "assets" / "__pycache__"
    compiled.mkdir(exist_ok=True)
    (compiled / "make_sound.cpython-312.pyc").write_bytes(b"x")
    monkeypatch.setattr(cli, "TEMPLATES_DIR", tmp_path / "templates")
    cli.scaffold_project(tmp_path / "film", "web-short")
    assert [p.name for p in (tmp_path / "film" / "assets").iterdir()] == ["make_sound.py"]


def test_init_into_empty_existing_dir(tmp_path: Path) -> None:
    assert main(["init", str(tmp_path)]) == 0
    assert (tmp_path / "video.yaml").is_file()


def test_init_refuses_non_empty_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    assert main(["init", str(tmp_path)]) == 1
    assert "not an empty directory" in capsys.readouterr().err
    assert not (tmp_path / "video.yaml").exists()


def test_a_setting_and_a_command_that_are_gone(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(soundfont="gone.sf2", variants={"short": {"soundfont": None}, "plain": {}}))
    project = Project.load(root)   # it loads, and so does a variant
    assert not hasattr(project.config, "soundfont") and Project.load(root, variant="short").variant == "short"
    note = "this setting does nothing now and can be deleted (all music plays through the Synthesizer)"
    assert cli.obsolete_key_warnings(project) == [f"soundfont: {note}", f"variants.short.soundfont: {note}"]
    assert set(cli.obsolete_key_warnings(project)) <= set(cli.validate_warnings(project))
    assert main(["soundfont", "info"]) == 2
    assert capsys.readouterr().err == "error: `vidgen soundfont` is gone: all music plays through the Synthesizer, which needs no SoundFont\n"
