"""Config models: defaults, beat ids, validation errors."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

import pytest
from pydantic import BaseModel, Field, ValidationError

from conftest import minimal_config
from vidgen import extensions, registry
from vidgen.config import BeatConfig, PreviewConfig, VideoConfig, parse_config, preview_warnings
from vidgen.errors import VidgenError
from vidgen.validation import format_location, validation_error_lines
from vidgen.yamlload import load_yaml


@pytest.mark.slow
def test_defaults() -> None:
    data = minimal_config()
    del data["scenes"][0]["params"]
    cfg = parse_config(data)
    assert cfg.output is None
    assert (cfg.format.width, cfg.format.height, cfg.format.fps) == (1920, 1080, 30)
    assert (cfg.preview.width, cfg.preview.height, cfg.preview.fps) == (854, 480, 15)
    assert cfg.variants == {}
    assert cfg.theme.preset is None and cfg.theme.code_style is None
    assert cfg.theme.background is None and cfg.theme.font is None  # Theme fills in the defaults
    assert cfg.theme.colors == {} and cfg.theme.palette is None
    assert cfg.voice.provider == "elevenlabs"
    assert cfg.voice.voice_id == "nPczCjzI2devNBz1zQrb"
    assert cfg.voice.model_id == "eleven_multilingual_v2"
    assert cfg.voice.output_format == "mp3_44100_128"
    assert cfg.voice.settings.model_dump() == {
        "stability": 0.55, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True,
    }
    assert cfg.voice.context is True
    assert cfg.narration.pad == 0.35 and cfg.narration.words_per_second == 2.6
    assert cfg.extensions == ["extensions"]
    assert cfg.scenes[0].params == {}


def test_beat_ids_default_to_scene_and_index() -> None:
    cfg = parse_config(minimal_config())
    assert [b.id for b in cfg.scenes[0].beats] == ["intro_b1", "intro_b2"]
    assert [b.id for b in cfg.scenes[1].beats] == ["custom"]


def test_beat_id_default_counts_position_including_explicit_ids() -> None:
    data = minimal_config(scenes=[{"id": "s", "type": "t", "beats": [{"id": "x", "text": "a"}, {"text": "b"}]}])
    assert [b.id for b in parse_config(data).scenes[0].beats] == ["x", "s_b2"]


def test_params_and_theme_colors_are_open() -> None:
    data = minimal_config(theme={"colors": {"k2": "#F2A541"}})
    data["scenes"][0]["params"] = {"anything": [1, 2], "nested": {"ok": True}}
    cfg = parse_config(data)
    assert cfg.theme.colors == {"k2": "#F2A541"}
    assert cfg.scenes[0].params["nested"] == {"ok": True}


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d.update(titel="x"), "titel: unknown key 'titel'; did you mean 'title'? (known: title, output, output_dir, format,"),
        (lambda d: d.update(format={"widht": 3}), "format.widht: unknown key 'widht'; did you mean 'width'? (known: width, height, fps)"),
        (lambda d: d["scenes"][1]["beats"][0].update(txt="x"), "scenes[1].beats[0].txt: unknown key 'txt'; did you mean 'text'?"),
        (lambda d: d["scenes"][1]["beats"][0].update(id="bad id"), "scenes[1].beats[0].id: String should match"),
        (lambda d: d["scenes"][0].update(id="a-b"), "scenes[0].id: String should match"),
        (lambda d: d.update(voice={"provider": "openai"}), "voice.provider: Input should be 'elevenlabs'"),
        (lambda d: d.update(scenes=[]), "scenes: List should have at least 1 item"),
        (lambda d: d.pop("title"), "title: Field required"),
        (lambda d: d.update(theme={"colors": {"x": "red"}}), "theme.colors.x: String should match"),
    ],
)
def test_structural_errors_are_readable(mutate, expected: str) -> None:
    data = minimal_config()
    mutate(data)
    with pytest.raises(VidgenError) as info:
        parse_config(data, "video.yaml")
    message = str(info.value)
    assert message.startswith("video.yaml: invalid config")
    assert expected in message


SCENE_KEYS = "(known: id, type, params, beats,"


@pytest.mark.parametrize(
    ("scene", "expected"),
    [
        ({"params": "x"}, "scenes[0].params: Input should be a valid dictionary; expected a mapping (key: value lines), got 'x'"),
        ({"beats": "x"}, "scenes[0].beats: Input should be a valid list; expected a list (- item lines), got 'x'"),
        ({"beats": [{"text": None}]}, "scenes[0].beats[0].text: Input should be a valid string; the value is empty"),
        ({"beats": [{"text": True}]}, "; got true; quote the text (YAML reads unquoted Yes, No, On, Off as true/false)"),
        ({"beats": [{"text": {"Note": "x"}}]}, '; got a mapping; quote text that contains ": "'),
        ({"beats": [{"text": date(2020, 1, 2)}]}, '; got 2020-01-02; quote it: "2020-01-02"'),
        ({"beats": [{"narration": "x"}]}, "scenes[0].beats[0].narration: unknown key 'narration'; did you mean 'text'?"),
        ({"duration": "1,000"}, "; got '1,000'; write it without separators"),
        ({"duration": "x" * 100}, "; got '" + "x" * 56 + "..."),
        ({"title": "Hi"}, "scenes[0].title: 'title' is a param of type 'title': it belongs under params:"),
        ({"title": "Hi", "type": "mine"}, f"scenes[0].title: unknown key 'title' {SCENE_KEYS}"),
        ({"title": "Hi", "type": "mine"}, "; scene content goes under params:"),
        ({"title": "Hi", "type": ["title"]}, "; scene content goes under params:"),
        ({"parms": {}}, "scenes[0].parms: unknown key 'parms'; did you mean 'params'"),
        ({3: "x"}, "scenes[0][3]: Keys should be strings"),
    ],
)
def test_errors_say_what_was_given_and_the_fix(scene: dict, expected: str) -> None:
    data = minimal_config(scenes=[{"id": "a", "type": "title", "beats": [{"text": "x"}], **scene}])
    with pytest.raises(VidgenError) as info:
        parse_config(data)
    assert expected in str(info.value)
    assert str(info.value).splitlines()[1:] == [f"  {problem}" for problem in info.value.problems]


@pytest.mark.parametrize(("written", "loaded"), [("1.10", "1.1"), ("2020-01-02T10:00:00Z", "2020-01-02 10:00:00+00:00")])
def test_text_that_yaml_changed_is_not_offered_as_the_fix(written: str, loaded: str) -> None:
    data = minimal_config(scenes=[{"id": "a", "type": "title", "beats": [{"text": load_yaml(written)}]}])
    with pytest.raises(VidgenError) as info:
        parse_config(data)
    assert f"got {loaded}; quote the text as you wrote it" in str(info.value)
    assert f'"{loaded}"' not in str(info.value)


@pytest.mark.parametrize(("written", "loaded"), [("12:30", "750"), ("0123", "83"), ("1:30.5", "90.5")])
def test_text_that_yaml_read_as_another_number_is_named_as_written(written: str, loaded: str) -> None:
    data = minimal_config(scenes=[{"id": "a", "type": "title", "beats": [{"text": load_yaml(written)}]}])
    with pytest.raises(VidgenError) as info:
        parse_config(data)
    assert info.value.problems[0].message.endswith(f"; {written} is read as the number {loaded}; put it in quotes")


def _scene_with(**keys: object) -> dict:
    return {"scenes": [{"id": "a", "type": "title", "beats": [{"text": "x"}], **keys}]}


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        # one value that fits no choice: one problem that names them all
        (_scene_with(transition="wipee"), [("scenes[0].transition", "'iris_in' or a mapping (key: value lines); got 'wipee'; did you mean 'wipe'?")]),
        (_scene_with(transition=3), [("scenes[0].transition", "'iris_in' or a mapping (key: value lines); got 3")]),
        ({"music": 3}, [("music", "Input should be text, a mapping (key: value lines), a list (- item lines) or false; got 3")]),
        ({"music": [3]}, [("music[0]", "Input should be text or a mapping (key: value lines); got 3; quote the text")]),
        ({"voice": {"language_code": 3}}, [("voice.language_code", "Input should be text or false; got 3")]),
        # the choice the author meant: only its mistakes, each of them
        (_scene_with(transition={"type": "wipee"}), [("scenes[0].transition.type", "; did you mean 'wipe'?")]),
        (_scene_with(transition={"type": "cut", "duration": 1}), [("scenes[0].transition", "a cut has no duration")]),
        ({"music": {}}, [("music", "give source (a bed or a file) or compose (a mood)")]),
        ({"music": {"volum": 3, "lop": 1}}, [("music.volum", "did you mean 'volume'?"), ("music.lop", "did you mean 'loop'?")]),
        ({"music": [{"source": "a.mp3", "volume": "x"}]}, [("music[0].volume", "got 'x'")]),
        ({"music": [{"source": "a.mp3", "fro": "a"}]}, [("music[0].fro", "did you mean 'from'?")]),
        ({"music": {"compose": {"mood": "calm", "kee": "C"}}}, [("music.compose.kee", "did you mean 'key'?")]),
        ({"voice": {"language_code": "x1"}}, [("voice.language_code", "String should match pattern")]),
        ({"thumbnail": {"scene": "intro", "beat": -1}}, [("thumbnail.beat", "Input should be greater than 0")]),
        (_scene_with(ambience={"beds": {"ran": 3}}), [("scenes[0].ambience.beds.ran", "key 'ran': Input should be 'rain'")]),
        # unclear which choice was meant: both are told
        ({"stt": {"language": "atuo!"}}, [("stt.language", "Input should be 'auto'; did you mean 'auto'? | String should match pattern")]),
        ({"thumbnail": {"scene": "intro", "beat": "b 1"}}, [("thumbnail.beat", "' | Input should be a valid integer, unable to parse")]),
        # no union: as pydantic says it, with the closest name
        ({"voice": {"provider": "kokorro"}}, [("voice.provider", "'elevenlabs', 'openrouter' or 'kokoro'; did you mean 'kokoro'?")]),
        ({"voice": {"speed": "x"}, "theme": {"colors": {"bool": 3}}}, [("theme.colors.bool", "got 3; quote"), ("voice.speed", "got 'x'")]),
    ],
)
def test_one_problem_per_mistake_at_a_real_location(config: dict, expected: list[tuple[str, str]]) -> None:
    with pytest.raises(VidgenError) as info:
        parse_config(minimal_config(**config))
    problems = info.value.problems
    assert [p.location for p in problems] == [location for location, _ in expected]
    assert all(fragment in p.message for p, (_, fragment) in zip(problems, expected)), problems


def test_locations_follow_nested_unions_dict_keys_and_tagged_unions() -> None:
    class Cat(BaseModel):
        kind: Literal["cat"]
        lives: int

    class Dog(BaseModel):
        kind: Literal["dog"]

    class Model(BaseModel):
        pet: Annotated[Cat | Dog, Field(discriminator="kind")] | None = None
        table: dict[Literal["int", "float"], int | tuple[int, bool | list[int]]] = {}

    with pytest.raises(ValidationError) as info:
        Model.model_validate({"pet": {"kind": "cat", "lives": "x"}, "table": {"int": [1, ["y"]], "flot": 1}})
    lines = validation_error_lines(info.value, (), Model)
    assert [line.split(": ")[0] for line in lines] == ["pet.lives", "table.int[1][0]", "table.flot"]
    assert lines[2].startswith("table.flot: key 'flot': Input should be") and lines[2].endswith("; did you mean 'float'?")


def test_a_scene_that_is_no_mapping() -> None:
    with pytest.raises(VidgenError, match=r"scenes\[0\]: .*; expected a mapping \(key: value lines\), got 'title'"):
        parse_config(minimal_config(scenes=["title"]))


def test_an_empty_unknown_key_is_only_unknown() -> None:
    with pytest.raises(VidgenError) as info:
        parse_config(minimal_config(titel=None))
    assert "unknown key 'titel'" in str(info.value) and "empty" not in str(info.value)


def test_duplicate_scene_ids() -> None:
    data = minimal_config()
    data["scenes"][1]["id"] = "intro"
    with pytest.raises(VidgenError, match=r"duplicate scene id 'intro' \(scenes\[0\] and scenes\[1\]\)"):
        parse_config(data)


def test_duplicate_beat_ids_across_scenes() -> None:
    data = minimal_config()
    data["scenes"][1]["beats"][0]["id"] = "intro_b2"
    with pytest.raises(VidgenError) as info:
        parse_config(data)
    assert "duplicate beat id 'intro_b2' (scenes[0].beats[1] and scenes[1].beats[0])" in str(info.value)
    assert "Value error" not in str(info.value)


def test_scene_ids_that_differ_only_in_case() -> None:
    data = minimal_config()
    data["scenes"][1]["id"] = "Intro"
    with pytest.raises(VidgenError, match=r"scene ids 'intro' and 'Intro' \(scenes\[0\] and scenes\[1\]\) differ only in letter case"):
        parse_config(data)


def test_beat_ids_that_differ_only_in_case() -> None:
    data = minimal_config()
    data["scenes"][1]["beats"][0]["id"] = "Intro_B2"   # beside the generated intro_b2
    with pytest.raises(VidgenError) as info:
        parse_config(data)
    assert "beat ids 'intro_b2' and 'Intro_B2' (scenes[0].beats[1] and scenes[1].beats[0]) differ only in letter case" in str(info.value)


def test_a_beat_may_have_its_scenes_id() -> None:
    data = minimal_config()
    data["scenes"][1]["beats"][0]["id"] = "Main"
    assert parse_config(data).scenes[1].beats[0].id == "Main"


def test_silent_scene_needs_duration() -> None:
    data = minimal_config()
    data["scenes"].append({"id": "pause", "type": "title"})
    with pytest.raises(VidgenError, match=r"scenes\[2\]: a scene without beats"):
        parse_config(data)
    data["scenes"][2]["duration"] = 2.5
    cfg = parse_config(data)
    assert cfg.scenes[2].silent and cfg.scenes[2].duration == 2.5


def test_duration_of_a_narrated_scene() -> None:
    data = minimal_config()
    scene = data["scenes"][0]
    scene["duration"] = 3
    assert parse_config(data).scenes[0].duration == 3 and not parse_config(data).scenes[0].silent
    scene["beats"] = [{"text": "One.", "start": 2.9}]
    with pytest.raises(VidgenError, match=r"duration: 3 is too short: '\w+' starts at 2.9 s"):
        parse_config(data)
    scene["beats"] = [{"text": "One."}, {"pause": 1}]
    with pytest.raises(VidgenError, match=r"beats\[0\] pause: .* waits until then, so its pause says nothing"):
        parse_config(data)


def test_top_level_must_be_mapping() -> None:
    with pytest.raises(VidgenError, match="top level must be a mapping"):
        parse_config(["not", "a", "dict"], "video.yaml")


def test_variant_must_not_nest_variants() -> None:
    with pytest.raises(VidgenError, match="must not contain 'variants'"):
        parse_config(minimal_config(variants={"v": {"variants": {}}}))


def test_format_location() -> None:
    assert format_location(("scenes", 2, "beats", 0, "id")) == "scenes[2].beats[0].id"
    assert format_location(()) == ""


def test_beat_estimated_duration() -> None:
    assert BeatConfig(id="b", text="one two three four five").estimated_duration(2.5) == 2.0


@pytest.mark.parametrize(
    ("scene_type", "params", "expected"),
    [
        ("bar_chart", {"labels": [2020, 2021], "values": [1, 2]}, 'params.labels[1]: Input should be a valid string; got 2021; quote the text as you wrote it'),
        ("bar_chart", {"labels": ["a"], "values": ["1,000"]}, "got '1,000'; write it without separators"),
        ("bullets", {"heading": True, "items": ["a"]}, "params.heading: Input should be a valid string; got true; quote the text"),
        ("bullets", {"items": [2020]}, 'got 2020; quote the text as you wrote it'),   # text or a mapping
        ("bullets", {"items": [None]}, "the value is empty"),
    ],
)
def test_param_errors_say_what_was_given_and_the_fix(scene_type: str, params: dict, expected: str) -> None:
    extensions.load_builtins()
    model = registry.get(scene_type).params_model
    with pytest.raises(ValidationError) as info:
        model.model_validate(params)
    assert expected in "\n".join(validation_error_lines(info.value, ("params",), model))


# ----- the preview follows the format -----------------------------------------------------------------


def preview_of(config: VideoConfig) -> tuple[int, int, int]:
    return config.preview.width, config.preview.height, config.preview.fps


@pytest.mark.parametrize(
    ("video", "preview", "expected"),
    [
        ({}, None, (854, 480, 15)),
        ({"width": 1280, "height": 720}, None, (854, 480, 15)),
        ({"width": 1080, "height": 1920}, None, (480, 854, 15)),
        ({"width": 1080, "height": 1080}, None, (480, 480, 15)),
        ({"width": 1080, "height": 1350}, None, (480, 600, 15)),
        ({"width": 160, "height": 90, "fps": 5}, None, (160, 90, 5)),   # never larger or faster than the format
        ({}, {}, (854, 480, 15)),
        ({"width": 1080, "height": 1920}, {"fps": 24}, (480, 854, 24)),
        ({}, {"width": 640, "height": 360}, (640, 360, 15)),
        ({}, {"width": 640}, (640, 360, 15)),
        ({"width": 1080, "height": 1920}, {"width": 360}, (360, 640, 15)),
        ({"width": 1080, "height": 1920}, {"height": 854}, (480, 854, 15)),
        ({"width": 1080, "height": 1920}, {"width": 854, "height": 480, "fps": 15}, (854, 480, 15)),   # what is given wins
        ({"width": 160, "height": 90, "fps": 5}, {"width": 640, "height": 360, "fps": 30}, (640, 360, 30)),
    ],
)
def test_unset_preview_keys_follow_the_format(video: dict[str, int], preview: dict[str, int] | None, expected: tuple[int, int, int]) -> None:
    config = parse_config(minimal_config(format=video, **({} if preview is None else {"preview": preview})))
    assert preview_of(config) == expected
    assert config.preview.model_fields_set == set(preview or {}) and ("preview" in config.model_fields_set) == (preview is not None)


def test_a_derived_preview_is_derived_again_for_another_format() -> None:
    config = parse_config(minimal_config(preview={"fps": 24}))
    vertical = {"width": 1080, "height": 1920}
    dumped = config.model_dump(mode="json", exclude_unset=True)
    assert dumped["preview"] == {"fps": 24}
    assert preview_of(parse_config({**dumped, "format": vertical})) == (480, 854, 24)
    again = VideoConfig(title="T", scenes=config.scenes, format=vertical, preview=config.preview)
    assert preview_of(again) == (480, 854, 24) and preview_of(config) == (854, 480, 24)


def test_an_invalid_format_is_the_only_problem_reported() -> None:
    with pytest.raises(VidgenError) as err:
        parse_config(minimal_config(format={"width": 1081, "height": 1920}, preview={"fps": 24}))
    assert [p.location for p in err.value.problems] == ["format.width"]


def test_preview_schema_has_the_defaults_of_a_16_9_video() -> None:
    fields = PreviewConfig.model_json_schema()["properties"]
    assert {name: field["default"] for name, field in fields.items()} == {"width": 854, "height": 480, "fps": 15}
    assert fields["width"]["multipleOf"] == 2


@pytest.mark.parametrize(
    ("video", "preview", "warns"),
    [
        ((1080, 1920), (854, 480), True),
        ((1920, 1080), (480, 854), True),
        ((1080, 1080), (854, 480), True),
        ((1080, 1920), (480, 854), False),
        ((1080, 1920), (360, 640), False),
        ((1920, 1080), (768, 448), False),    # 4 % off
    ],
)
def test_a_preview_of_another_shape_is_warned_about(video: tuple[int, int], preview: tuple[int, int], warns: bool) -> None:
    (width, height), (preview_width, preview_height) = video, preview
    config = parse_config(minimal_config(format={"width": width, "height": height}, preview={"width": preview_width, "height": preview_height}))
    warnings = preview_warnings(config)
    assert len(warnings) == warns
    if warns:
        assert f"{preview_width}x{preview_height}" in warnings[0] and f"{width}x{height}" in warnings[0] and "remove `preview`" in warnings[0]
