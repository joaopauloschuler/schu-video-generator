"""`vidgen schema`: the JSON Schema of video.yaml agrees with `vidgen validate`."""

from __future__ import annotations

import copy
import json
import typing
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from pydantic import BaseModel, ValidationError

from conftest import minimal_config, write_files, yaml_as_json
from vidgen import extensions, registry, schema
from vidgen.cli import main, project_problems
from vidgen.errors import VidgenError
from vidgen.project import Project, deep_merge
from vidgen.theme import Theme

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = sorted(p for p in (ROOT / "examples").iterdir() if (p / "video.yaml").is_file())
TEMPLATES = sorted((ROOT / "src" / "vidgen" / "templates").glob("*/video.yaml"))
Validator = jsonschema.Draft202012Validator


def cli_schema(argv: list[str], capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    """Run ``vidgen schema ...``; stdout must be exactly one (ASCII) JSON document."""
    assert main(["schema", *argv]) == 0
    out = capsys.readouterr().out
    assert out.isascii()
    doc = json.loads(out)
    Validator.check_schema(doc)
    return doc


def errors(doc: dict[str, Any], instance: Any) -> list[str]:
    """Schema errors as ``path: message`` lines."""
    return [
        f"{'.'.join(map(str, e.absolute_path))}: {e.message}"
        for e in Validator(doc).iter_errors(instance)
    ]


@pytest.fixture(scope="module")
def builtin_schema() -> dict[str, Any]:
    with registry.isolated():
        extensions.load_builtins()
        return schema.config_schema(registry.all(), [Theme()])


# ----- the examples validate ---------------------------------------------------------------------


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: p.name)
@pytest.mark.slow
def test_examples_validate_against_their_schema(example: Path, capsys: pytest.CaptureFixture[str]) -> None:
    doc = cli_schema([str(example)], capsys)
    data = yaml_as_json(example / "video.yaml")
    assert errors(doc, data) == []
    for name, override in data.get("variants", {}).items():
        assert errors(doc, deep_merge(data, override)) == [], name


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda p: p.parent.name)
@pytest.mark.slow
def test_template_validates_against_builtin_schema(template: Path, builtin_schema: dict[str, Any]) -> None:
    data = yaml.safe_load(template.read_text(encoding="utf-8").replace("__TITLE__", '"T"'))
    assert errors(builtin_schema, data) == []


@pytest.mark.slow
def test_shot_mapping_may_name_one_character(builtin_schema: dict[str, Any]) -> None:
    """Step 106: `shot: {kind: closeup, of: juno, move: true}` validated but the schema wanted a list."""
    beat = {"text": "Hi.", "shot": {"kind": "closeup", "of": "kit", "move": True}}
    data = {"title": "T", "scenes": [{"id": "s", "type": "stage", "params": {"characters": ["kit"]}, "beats": [beat]}],
            "characters": [{"name": "kit"}]}
    assert errors(builtin_schema, data) == []
    beat["shot"]["of"] = ["kit"]
    assert errors(builtin_schema, data) == []
    beat["shot"]["of"] = 3
    assert errors(builtin_schema, data) != []


def test_extension_types_are_not_in_builtin_schema(builtin_schema: dict[str, Any]) -> None:
    data = yaml_as_json(ROOT / "examples" / "kphi3" / "video.yaml")
    assert any("is not one of" in e for e in errors(builtin_schema, data))


# ----- schema and `vidgen validate` agree ----------------------------------------------------------


def scene(**fields: Any) -> dict[str, Any]:
    return {"id": "s", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": "Hi."}], **fields}


INVALID: dict[str, dict[str, Any]] = {
    "unknown type": minimal_config(scenes=[scene(type="nope")]),
    "missing required param": minimal_config(scenes=[scene(type="title", params={})]),
    "params omitted but required": minimal_config(scenes=[{"id": "s", "type": "title", "beats": [{"text": "a"}]}]),
    "wrong param type": minimal_config(scenes=[scene(params={"text": 3})]),
    "unknown param": minimal_config(scenes=[scene(params={"text": "x", "colour": "text"})]),
    "bad literal": minimal_config(scenes=[scene(type="bullets", params={"items": ["a"], "reveal": "later"})]),
    "unknown theme color": minimal_config(scenes=[scene(params={"text": "x", "color": "pink"})]),
    "bad hex color": minimal_config(scenes=[scene(params={"text": "x", "color": "#12"})]),
    "unknown theme size": minimal_config(scenes=[scene(params={"text": "x", "size": "huge"})]),
    "negative size": minimal_config(scenes=[scene(params={"text": "x", "size": -3})]),
    "nested model field": minimal_config(
        scenes=[scene(type="image", params={"path": "a.png", "ken_burns": {"start_scale": 9}})]
    ),
    "line chart with one x": minimal_config(
        scenes=[scene(type="line_chart", params={"x": [1], "series": {"a": [1]}})]
    ),
    "line chart without series": minimal_config(
        scenes=[scene(type="line_chart", params={"x": [1, 2], "series": {}})]
    ),
    "odd width": minimal_config(format={"width": 1919}),
    "silent scene without duration": minimal_config(scenes=[scene(beats=[])]),
    "unknown top-level key": minimal_config(titel="x"),
    "bad beat id": minimal_config(scenes=[scene(beats=[{"id": "a-b", "text": "x"}])]),
    "bad theme color key": minimal_config(theme={"colors": {"my-color": "#fff"}}),
    "bad variant name": minimal_config(variants={"a-b": {}}),
    "unknown key in variant": minimal_config(variants={"v": {"formatt": {}}}),
    "nested variants": minimal_config(variants={"v": {"variants": {}}}),
    "invalid scene in variant": minimal_config(variants={"v": {"scenes": [scene(type="nope")]}}),
    "pie without values or data": minimal_config(scenes=[scene(type="pie", params={"labels": ["a"]})]),
    "chart without params": minimal_config(scenes=[{"id": "s", "type": "pie", "beats": [{"text": "a"}]}]),
    "scenes and sections": minimal_config(sections=[{"beats": ["Hi."]}]),
    "neither scenes nor sections": {"title": "T"},
    "unknown section key": {"title": "T", "sections": [{"title": "A", "beets": ["Hi."]}]},
    "pause section with beats": {"title": "T", "sections": [{"pause": 1, "beats": ["Hi."]}]},
}

VALID: dict[str, dict[str, Any]] = {
    "minimal": minimal_config(),
    "beat ids omitted or null": minimal_config(scenes=[scene(beats=[{"text": "a"}, {"id": None, "text": "b"}])]),
    "silent scene": minimal_config(scenes=[scene(beats=[], duration=2)]),
    "silent scene, beats omitted": minimal_config(scenes=[{"id": "s", "type": "text_card", "params": {"text": "x"}, "duration": 1}]),
    "narrated scene with duration": minimal_config(scenes=[scene(duration=2)]),
    "narrated, duration null": minimal_config(scenes=[scene(duration=None)]),
    "theme tokens and hex": minimal_config(scenes=[scene(params={"text": "x", "color": "#FFAA00", "size": 40})]),
    "project theme color": minimal_config(
        theme={"colors": {"brand": "#123456"}, "sizes": {"big": 70}},
        scenes=[scene(params={"text": "x", "color": "brand", "size": "big"})],
    ),
    "partial variant": minimal_config(variants={"v": {"format": {"width": 1080}, "voice": {"settings": {"style": 0.2}}}}),
    "variant theme color": minimal_config(
        variants={"v": {"theme": {"colors": {"night": "#000000"}}, "scenes": [scene(params={"text": "x", "color": "night"})]}}
    ),
    "line chart": minimal_config(
        scenes=[scene(type="line_chart", params={"x": ["a", "b"], "series": [{"name": "s", "values": [1, 2]}]})]
    ),
    "palette colors": minimal_config(scenes=[scene(type="bar_chart", params={"labels": ["a"], "values": [1], "colors": "palette"})]),
    "audio sections": {"title": "T", "audio_only": True, "sections": [
        {"title": "A", "room": "hall", "beats": ["Hi.", {"text": "Yo.", "pause": 1}]}, {"pause": 1.5, "sfx": [{"sound": "chime"}]}, {"id": "b", "beats": ["Bye."]},
    ]},
}


def project_errors(tmp_path: Path, data: dict[str, Any]) -> list[str]:
    """What `vidgen validate` reports (config, scene types and params of base + variants)."""
    (tmp_path / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    try:
        project = Project.load(tmp_path)
        problems = [str(p) for p in project_problems(project)]
        for name in project.config.variants:
            problems += [str(p) for p in project_problems(Project.load(tmp_path, variant=name))]
    except VidgenError as exc:
        return [str(exc)]
    return problems


def test_a_chart_gives_its_lists_or_a_data_file(builtin_schema: dict[str, Any]) -> None:
    data = {"file": "assets/a.csv", "labels": "Month", "values": "Users", "where": {"Year": 2024}}
    for kind in ("pie", "bar_chart"):
        assert errors(builtin_schema, minimal_config(scenes=[scene(type=kind, params={"data": data})])) == []
        assert errors(builtin_schema, minimal_config(scenes=[scene(type=kind, params={"labels": ["a"], "values": [1]})])) == []
        assert errors(builtin_schema, minimal_config(scenes=[scene(type=kind, params={"title": "T"})]))
        assert errors(builtin_schema, minimal_config(scenes=[scene(type=kind, params={"data": {**data, "lables": "a"}})]))


def params_errors(scene_type: str, params: dict[str, Any]) -> list[str]:
    """What the schema of one scene type says of ``params``, once the scene type itself has taken them."""
    extensions.load_builtins()
    entry = registry.get(scene_type)
    entry.cls.validate_params(copy.deepcopy(params))
    return errors(schema.params_schema(entry, [Theme()]), params)


@pytest.mark.parametrize("extra", [
    {"camera": {"move": "arc", "subject": "Mars"}},
    {"bodies": {"name": "Mars", "world": "mars"}, "flash": {"at": 1}},
    {"flash": 1.5}, {"flash": ["bar 2", 3]}, {"sky": "rich", "sun": "orange", "title": "Mars"},
])
def test_a_space_scene_takes_the_short_forms(extra: dict[str, Any]) -> None:
    params = {"bodies": [{"name": "Mars", "world": "mars"}], "camera": [{"move": "arc", "subject": "Mars"}], **extra}
    if "bar" in str(extra):
        params["music_data"] = True
    assert params_errors("space", params) == []


def test_params_accept_what_their_model_says_it_also_accepts() -> None:
    assert params_errors("image", {"generate": "a lighthouse at dawn"}) == []
    assert params_errors("molecule", {"molecules": ["atp"]}) == []
    extensions.load_builtins()
    space = schema.params_schema(registry.get("space"), [Theme()])
    assert errors(space, {"camera": "hold"}) and errors(space, {"sun": 5})


def test_every_plain_value_a_model_takes_is_declared() -> None:
    """``also_accepts`` (what the schema and ``list-scenes`` say) keeps up with the models' ``before`` validators."""
    samples: dict[type, list[Any]] = {
        str: ["a", "rich", "orange", "fair", "breeze", "alpine", "log", "earth_moon", "a -> b", "2-4", "a: b"],
        int: [3], float: [2.5], list: [[1, 2], ["a", "b"], [[1, 2], [3, 4]], [{"at": 1}]],
    }   # not true / false: such a field says ``bool | Model`` itself
    models: set[type[BaseModel]] = set()

    def walk(kind: Any) -> None:
        if isinstance(kind, type) and issubclass(kind, BaseModel) and kind not in models:
            models.add(kind)
            for field in kind.model_fields.values():
                walk(field.annotation)
        for part in typing.get_args(kind):
            walk(part)

    def takes(model: type[BaseModel], value: Any) -> bool:
        try:
            model.model_validate(value)
        except ValidationError as exc:
            return any(error["loc"] for error in exc.errors())   # turned into a mapping, whose fields are then wrong
        return True

    extensions.load_builtins()
    for entry in registry.all():
        walk(entry.cls.Params)
    undeclared = {
        f"{model.__name__}: {kind.__name__}" for model in models for kind, values in samples.items()
        if not {kind, float if kind is int else kind} & set(getattr(model, "also_accepts", ())) and any(takes(model, v) for v in values)
    }
    assert len(models) > 200 and undeclared == set()


def test_a_date_without_quotes_is_text_in_json(tmp_path: Path) -> None:
    file = tmp_path / "rows.yaml"
    file.write_text('rows: [{label: Script, from: 2026-03-02, to: 2026-03-04}, {label: Cut, from: 2026-03-05, to: 2026-03-06}]', encoding="utf-8")
    assert params_errors("ranges", yaml_as_json(file)) == []


def test_a_variable_may_be_a_cell_of_a_file(builtin_schema: dict[str, Any]) -> None:
    cell = {"file": "assets/a.csv", "column": "Users", "where": {"Year": 2024}}
    partial = {"v": {"vars": {"users": {"where": {"Year": 2023}}, "city": "Basel"}}}
    assert errors(builtin_schema, minimal_config(vars={"users": cell, "city": "Bern"}, variants=partial)) == []
    assert errors(builtin_schema, minimal_config(vars={"users": {"file": "assets/a.csv"}}))
    assert errors(builtin_schema, minimal_config(vars={"users": cell}, variants={"v": {"vars": {"users": {"colum": "Users"}}}}))


def schema_for(tmp_path: Path, data: dict[str, Any], capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    (tmp_path / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    return cli_schema([str(tmp_path)], capsys)


@pytest.mark.parametrize("case", INVALID, ids=str)
@pytest.mark.slow
def test_invalid_configs_are_rejected_by_both(case: str, tmp_path: Path) -> None:
    data = INVALID[case]
    assert project_errors(tmp_path, data), "vidgen validate accepts it"
    with registry.isolated():
        extensions.load_builtins()
        doc = schema.config_schema(registry.all(), schema.project_themes(None, Theme()))
    assert errors(doc, data), "the schema accepts it"


@pytest.mark.parametrize("case", VALID, ids=str)
@pytest.mark.slow
def test_valid_configs_are_accepted_by_both(case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = VALID[case]
    assert project_errors(tmp_path, data) == []
    assert errors(schema_for(tmp_path, data, capsys), data) == []


@pytest.mark.slow
def test_theme_tokens_come_from_the_project(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = VALID["project theme color"]
    doc = schema_for(tmp_path, data, capsys)
    color = doc["$defs"]["scene.text_card"]["properties"]["color"]
    assert color["x-vidgen-theme"] == "color"
    assert "brand" in color["anyOf"][1]["enum"] and "primary" in color["anyOf"][1]["enum"]
    # Without the project, "brand" is unknown.
    assert errors(schema.config_schema([registry.get("text_card")], [Theme()]), data)


@pytest.mark.slow
def test_extension_theme_defaults_and_beat_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_files(
        tmp_path,
        {
            "extensions/ext.py": """
                from vidgen.api import *

                register_theme_defaults({"k2": "#F2A541"})
                print("importing ext")  # must not end up in the schema output

                @scene("pair")
                class Pair(NarratedScene):
                    beat_count = (2, 3)

                    class Params(SceneParams):
                        color: ThemeColor = "k2"

                    def construct(self):
                        pass
            """,
        },
    )
    two = [{"text": "a"}, {"text": "b"}]
    data = minimal_config(scenes=[{"id": "p", "type": "pair", "params": {"color": "k2"}, "beats": two}])
    doc = schema_for(tmp_path, data, capsys)
    assert errors(doc, data) == []
    one, four = copy.deepcopy(data), copy.deepcopy(data)
    one["scenes"][0]["beats"] = two[:1]
    four["scenes"][0]["beats"] = two * 2
    silent = copy.deepcopy(data)
    del silent["scenes"][0]["beats"]
    silent["scenes"][0]["duration"] = 1
    for bad in (one, four, silent):
        assert errors(doc, bad)
        assert project_errors(tmp_path, bad)


# ----- command line ------------------------------------------------------------------------------


def test_scene_option(capsys: pytest.CaptureFixture[str]) -> None:
    doc = cli_schema([str(ROOT / "examples" / "custom_scene"), "--scene", "gear_pair"], capsys)
    assert doc["title"] == "gear_pair params" and "Ring" in doc["$defs"]
    assert "exactly" not in doc["description"] and "2 to 3 beats" in doc["description"]
    ring = {"teeth": 44, "color": "chainring"}
    assert errors(doc, {"front": ring, "rear": ring}) == []
    assert errors(doc, {"front": {**ring, "teeth": 3}, "rear": ring})
    assert errors(doc, {"front": {**ring, "color": "nope"}, "rear": ring})


@pytest.mark.slow
def test_all_option_bundles_every_type(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # no project here: built-ins only
    doc = cli_schema(["--all"], capsys)
    with registry.isolated():
        extensions.load_builtins()
        names = [e.name for e in registry.all()]
    assert doc["properties"]["type"]["enum"] == names
    assert all(f"scene.{name}" in doc["$defs"] for name in names)
    assert errors(doc, scene()) == []
    assert errors(doc, scene(type="title", params={"text": "x"}))


@pytest.mark.slow
def test_default_is_the_whole_config(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    doc = cli_schema([], capsys)
    assert doc["title"] == "schu-video-generator video.yaml" and doc["required"] == ["title"]
    assert doc["oneOf"] == [{"required": ["scenes"]}, {"required": ["sections"]}]   # an audio-only project's sections
    assert doc["$schema"] == schema.DIALECT


@pytest.mark.slow
def test_unknown_scene_type(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema", str(ROOT / "examples" / "minimal"), "--scene", "titel"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "did you mean 'title'" in captured.err


@pytest.mark.slow
def test_json_envelope(capsys: pytest.CaptureFixture[str]) -> None:
    example = ROOT / "examples" / "minimal"
    assert main(["schema", str(example), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["command"] == "schema" and doc["ok"] and doc["project"] == str(example.resolve())
    Validator.check_schema(doc["schema"])
    assert main(["schema", str(example), "--scene", "nope", "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["error"]["kind"] == "error" and "unknown scene type 'nope'" in doc["error"]["message"]
    assert main(["schema", "--scene", "title", "--all", "--json"]) == 2
    doc = json.loads(capsys.readouterr().out)
    assert doc["error"]["kind"] == "usage"


@pytest.mark.slow
def test_invalid_config_still_gives_a_schema(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_files(
        tmp_path,
        {
            "ext/x.py": """
                from vidgen.api import *

                @scene("mine")
                class Mine(NarratedScene):
                    def construct(self):
                        pass
            """,
            "video.yaml": """
                extensions: [ext]
                theme: {colors: {brand: "#111111"}}
                scenes: [{id: a, type: mine, typo: 1}]
            """,
        },
    )
    assert main(["schema", str(tmp_path), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert "mine" in doc["schema"]["$defs"]["SceneConfig"]["properties"]["type"]["enum"]
    assert "brand" in json.dumps(doc["schema"]["$defs"]["scene.text_card"])
    assert any("is not valid" in w["message"] for w in doc["warnings"])


@pytest.mark.slow
def test_unreadable_config_falls_back_to_defaults(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "video.yaml").write_text("title: [unclosed\n", encoding="utf-8")
    doc = cli_schema([str(tmp_path)], capsys)
    assert "title" in doc["$defs"]["SceneConfig"]["properties"]["type"]["enum"]


def test_missing_project_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema", str(tmp_path / "nowhere")]) == 1
    assert "project not found" in capsys.readouterr().err


@pytest.mark.slow
def test_registry_is_restored(capsys: pytest.CaptureFixture[str]) -> None:
    before = registry.snapshot()
    cli_schema([str(ROOT / "examples" / "kphi3")], capsys)
    assert registry.snapshot() == before


def walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_only_standard_keywords_for_constraints(builtin_schema: dict[str, Any]) -> None:
    """pydantic's non-standard ``gt``/``ge`` must not leak (they would not be checked)."""
    assert not any({"gt", "ge", "lt", "le"} & set(node) for node in walk(builtin_schema) if "type" in node or "anyOf" in node)
