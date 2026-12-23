"""A key written twice in one mapping is an error in every YAML / JSON file people write."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

from vidgen.errors import VidgenError
from vidgen.icons import _project_manifest
from vidgen.includes import read_project_config
from vidgen.project import read_config_file
from vidgen.pronunciation import read_pronunciation_file
from vidgen.scoring import ThemePlay, variant_score
from vidgen.screenplay import parse_screenplay
from vidgen.studio.score_file import load_music_score
from vidgen.studio_app.app import check_text
from vidgen.translation import read_translation_file
from vidgen.yamlload import DuplicateJsonKeyError, DuplicateKeyError, load_json, load_yaml

TWICE = "title: a\ntempo: 1\ntitle: b\n"
TITLE_LINES_1_3 = "key 'title' is written twice in the same mapping (lines 1 and 3); keep one"


def _file(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (TWICE, TITLE_LINES_1_3),
        ("a:\n  - {text: x, text: y}\n", "key 'text' is written twice in the same mapping (line 2); keep one"),
        ("yes: 1\ntrue: 2\n", "keys 'yes' and 'true' are the same key, written twice in the same mapping (lines 1 and 2); keep one"),
        ("base: &b\n  k: 1\n  k: 2\nuse: {<<: *b}\n", "key 'k' is written twice in the same mapping (lines 2 and 3); keep one"),
        ("&k a: 1\n*k : 2\n", "key 'a' is written twice in the same mapping (line 1); keep one"),
        ("=: 1\n=: 2\n", "key '=' is written twice in the same mapping (lines 1 and 2); keep one"),
        (
            "p: &p {x: 1}\nq: &q {y: 2}\nr:\n  <<: *p\n  <<: *q\n",
            "key '<<' is written twice in the same mapping (lines 4 and 5); merge both with one <<: [*a, *b]",
        ),
        ("a: 1\na: 2\nb: 1\nb: 2\n", "key 'a' is written twice in the same mapping (lines 1 and 2); keep one"),
    ],
)
def test_yaml_duplicates(text: str, message: str) -> None:
    with pytest.raises(DuplicateKeyError) as err:
        load_yaml(text)
    assert str(err.value) == message
    assert isinstance(err.value, yaml.YAMLError) and err.value.problem_mark is not None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "\ufefftitle: a\n",
        "a: {text: 1}\nb: {text: 2}\n",
        "1: a\n'1': b\n",
        "=: equals\n",
        "a: &a {x: 1, y: 1}\nb: {<<: *a, x: 2}\n",
        "a: &a {x: 1}\nb: &b {x: 2, y: 3}\nc: {<<: [*a, *b], y: 4}\n",
        "a: &a {x: 1}\nb: &b {<<: *a, x: 2}\nc: {<<: *b, x: 3}\nd: {x: 4, <<: *b}\n",
        "a: &a {x: 1}\nb: {<<: *a, '<<': text}\n",
        "2020-01-01: a\nnull: b\n1.5: c\n",
    ],
)
def test_yaml_without_duplicates_loads_as_safe_load(text: str) -> None:
    assert load_yaml(text) == yaml.safe_load(text)


@pytest.mark.parametrize("text", ["[1]: a\n", "!!map k: a\n", "!!python/name:os.system k: a\n"])
def test_keys_safe_load_refuses_stay_yaml_errors(text: str) -> None:
    with pytest.raises(yaml.constructor.ConstructorError):
        load_yaml(text)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("title: 2025-02-30", "'2025-02-30' is not a valid timestamp; put it in quotes to keep it as text"),
        ("2025-02-30: a", "'2025-02-30' is not a valid timestamp; put it in quotes to keep it as text"),
        ('a: !!int "x"', "'x' is not a valid int; put it in quotes to keep it as text"),
        ('a: !!int ""', "'' is not a valid int; put it in quotes to keep it as text"),
        ('a: !!bool "x"', "'x' is not a valid bool; put it in quotes to keep it as text"),
        ('a: !!timestamp "x"', "'x' is not a valid timestamp; put it in quotes to keep it as text"),
        (r'a: "\UFFFFFFFF"', "found an escape that is not a character"),
    ],
)
def test_unreadable_values_are_yaml_errors_with_a_line(text: str, problem: str) -> None:
    with pytest.raises(yaml.MarkedYAMLError) as err:
        load_yaml(text)
    assert err.value.problem == problem and err.value.problem_mark.line == 0


@pytest.mark.skipif(not getattr(sys, "get_int_max_str_digits", int)(), reason="this Python has no limit on an integer's digits")
def test_a_huge_integer_is_a_yaml_error() -> None:
    with pytest.raises(yaml.MarkedYAMLError) as err:
        load_yaml("a: " + "9" * 5000)
    assert err.value.problem == f"'{'9' * 40}...' is not a valid int; put it in quotes to keep it as text"
    assert err.value.problem_mark.line == 0


def test_deep_nesting_is_a_yaml_error() -> None:
    with pytest.raises(yaml.YAMLError, match="nested too deeply"):
        load_yaml("a: " + "[" * 1000 + "]" * 1000)


def test_json_duplicates() -> None:
    assert load_json('{"a": {"x": 1}, "b": {"x": 2}}') == {"a": {"x": 1}, "b": {"x": 2}}
    with pytest.raises(DuplicateJsonKeyError) as err:
        load_json('[{"id": 1, "text": "x", "b": 2, "text": "y", "c": 3, "d": 4}]')
    assert str(err.value) == "key 'text' is written twice in the same object (the one with 'id', 'b', 'c'); keep one"
    with pytest.raises(DuplicateJsonKeyError, match="in the same object; keep one"):
        load_json('{"a": 1, "a": 2}')


def test_config_files(tmp_path: Path) -> None:
    with pytest.raises(VidgenError) as err:
        read_config_file(_file(tmp_path, "video.yaml", "\ufeff" + TWICE))
    assert str(err.value) == f"video.yaml: {TITLE_LINES_1_3}"
    with pytest.raises(VidgenError, match=r"^video\.json: key 'a' is written twice"):
        read_config_file(_file(tmp_path, "video.json", '{"a": 1, "a": 2}'))
    with pytest.raises(VidgenError, match=r"(?s)^video\.yaml: .*'2025-02-30' is not a valid timestamp.*line 1"):
        read_config_file(_file(tmp_path, "video.yaml", "title: 2025-02-30\n"))


def test_files_the_config_names(tmp_path: Path) -> None:
    config = _file(tmp_path, "video.yaml", "title: t\ninclude: cast.yaml\n")
    path = _file(tmp_path, "cast.yaml", TWICE)
    with pytest.raises(VidgenError) as err:
        read_project_config(config)
    assert f"cast.yaml: {TITLE_LINES_1_3}" in str(err.value)
    for read in (read_translation_file, read_pronunciation_file):
        with pytest.raises(VidgenError) as err:
            read(path, "cast.yaml")
        assert str(err.value) == f"cast.yaml: {TITLE_LINES_1_3}"


def test_score_files_and_studio_text(tmp_path: Path) -> None:
    path = _file(tmp_path, "piece.yaml", TWICE)
    with pytest.raises(VidgenError) as err:
        load_music_score(path)
    assert str(err.value) == f"{path}: {TITLE_LINES_1_3}"
    with pytest.raises(VidgenError) as err:
        variant_score(path, ThemePlay("m", "motif", tempo=90))
    assert str(err.value) == f"{path}: {TITLE_LINES_1_3}"
    assert check_text(TWICE) == (None, None, [{"where": "line 3", "message": f"not valid YAML: {TITLE_LINES_1_3}", "line": 3}])


def test_front_matter_names_the_lines_of_the_screenplay() -> None:
    with pytest.raises(VidgenError) as err:
        parse_screenplay("---\n" + TWICE + "---\n# Scene: yard\nWREN: Hi.\n")
    assert str(err.value) == "front matter: key 'title' is written twice in the same mapping (lines 2 and 4); keep one"


def test_icon_manifest(tmp_path: Path) -> None:
    _file(tmp_path, "icons.json", '{"icons": [{"name": "a", "name": "b"}]}')
    with pytest.raises(VidgenError, match=r"^assets/icons/icons\.json: key 'name' is written twice"):
        _project_manifest(tmp_path)
