"""Warnings about text YAML drops as a comment (``We are #1 in the world``). No network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vidgen.cli import main, validate_warnings
from vidgen.project import Project
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.yaml_comments import lost_after_hash, yaml_comment_warnings
from vidgen.yamlload import load_yaml

FIX = 'Put the whole text in quotes (or, for a comment, write "# " with a space)'
CONFIG = """\
title: Demo
include: cast.yaml
pronunciation_file: say.yaml
scenes:
  - id: intro
    type: text_card
    params: {text: Hi}
    beats:
      - text: We are number #1 in the world
variants:
  pt: {translations: pt.yaml}
  short: {title: Short}
"""


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("a: We are #1 in the world  \nb: c\n", [(1, "We are", "#1 in the world")]),
        ("a: 1\ncolor: #fff\nb: c\n", [(2, "", "#fff")]),
        ("a: #1", [(1, "", "#1")]),
        ("- one #1\n- #2 two\n- three\n- #4", [(1, "one", "#1"), (2, "", "#2 two"), (4, "", "#4")]),
        ("a: one\n  two #3 four\nb: c\n", [(2, "one two", "#3 four")]),
        ("a: [red,\n  blue #1\n  ]\nb: {c: #fff\n  }\n", [(2, "blue", "#1"), (4, "", "#fff")]),
        ("\ufeffa: über #1\n", [(1, "über", "#1")]),
        ("a: 5 #seconds\n", [(1, "5", "#seconds")]),
        # quoted, a block scalar, no space before the #
        ("a: \"We are #1\"\nb: 'C #2'\nc: C#3\n", []),
        ("a: |\n  We are #1\nb: >\n  We are #2\n", []),
        ("a: \"x\" #1\nb: |  #2\n  x\n", []),
        # comments
        ("a: b # 1\nc: d ## e\nf: g #\n#h: i\n  #j\n", []),
        ("a: #list\n  - b\nc: #mapping\n  d: e\nf: #list\n- g\nh: [i, #item\n  j]\n", []),
        ("a: &x #anchor\n  b: c\nd: *x #alias\n", []),
    ],
)
def test_lost_after_hash(text: str, found: list[tuple[int, str, str]]) -> None:
    load_yaml(text)   # every case loads
    assert lost_after_hash(text) == found


@pytest.fixture
def project_folder(tmp_path: Path) -> Path:
    for name, text in {
        "video.yaml": CONFIG,
        "cast.yaml": f"variants:\n  long:\n    title: {'long ' * 20}end #{'x' * 60}\n",
        "say.yaml": "Kbit: kilobit #per second\n",
        "pt.yaml": "language: pt\nentries:\n  title: {source: Demo, text: Somos #1\n    }\n",
    }.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


BEAT = f'video.yaml line 9: YAML reads "#1 in the world" as a comment, so it is lost; the value is "We are number". {FIX}'
SAY = f'say.yaml line 1: YAML reads "#per second" as a comment, so it is lost; the value is "kilobit". {FIX}'


def test_every_yaml_file_of_the_project_is_read(project_folder: Path) -> None:
    beat, cast, say = yaml_comment_warnings(Project.load(project_folder))
    assert (beat, say) == (BEAT, SAY)
    assert cast.startswith(f'cast.yaml line 3: YAML reads "#{"x" * 38}…" as a comment') and 'the value is "…' in cast and 'long end". ' in cast
    *_, translated, _ = yaml_comment_warnings(Project.load(project_folder, variant="pt"))
    assert translated.startswith("pt.yaml line 3: ") and 'the value is "Somos"' in translated


def test_an_empty_value_and_a_translation_not_written_yet(project_folder: Path) -> None:
    (project_folder / "cast.yaml").write_text("variants:\n  long:\n    title: #1 pick\n", encoding="utf-8")
    (project_folder / "pt.yaml").unlink()
    _, cast, _ = yaml_comment_warnings(Project.load(project_folder, variant="pt"))
    assert cast == f'cast.yaml line 3: YAML reads "#1 pick" as a comment, so it is lost; the value is empty. {FIX}'


def test_a_json_config_is_not_read(project_folder: Path) -> None:
    data = load_yaml(CONFIG)
    del data["include"], data["pronunciation_file"], data["variants"]
    data["title"] = "We are #1"
    (project_folder / "video.yaml").unlink()
    (project_folder / "video.json").write_text(json.dumps(data), encoding="utf-8")
    assert yaml_comment_warnings(Project.load(project_folder)) == []


def test_validate_and_the_tts_dry_run_warn_once(project_folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert BEAT in validate_warnings(Project.load(project_folder))
    for command, translated in ((["validate"], 1), (["tts", "--dry-run"], 0)):
        assert main([command[0], str(project_folder), *command[1:], "--json"]) == 0
        messages = [w["message"] for w in json.loads(capsys.readouterr().out)["warnings"]]
        assert [sum(text in message for message in messages) for text in (BEAT, SAY, "pt.yaml line 3")] == [1, 1, translated]


def test_the_check_makes_no_render_stale() -> None:
    assert "yaml_comments.py" in NOT_RENDER_INPUTS
