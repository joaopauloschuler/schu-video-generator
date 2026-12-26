"""Step 656: ``vars:``, values written once and used as ``${name}``. No rendering."""

from __future__ import annotations

import copy
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

from vidgen import cli
from vidgen.config import parse_config
from vidgen.errors import Problem, VidgenError
from vidgen.narration_text import narration_text_warnings
from vidgen.output_guard import refuse_replacing_used_file
from vidgen.project import CONFINE_ENV, Project, read_config_file
from vidgen.render.fingerprint import NOT_RENDER_INPUTS, scene_fingerprint
from vidgen.shorts_suggest import Suggestion, Suggestions, TimedBeat, Window, shorts_yaml
from vidgen.translation import source_text_beats, translation_warnings, write_template
from vidgen.variables import Filled, FilledInt, Variables, as_written, fill, variable_warnings

YOGA = """\
    title: Yoga in ${city}
    vars: {city: Bern, price: 49}
    scenes:
      - id: offer
        type: stat
        params: {value: "${price}", label: francs}
        beats: [{text: "In ${city} you pay ${price} francs."}]
      - id: end
        type: end_card
        params: {title: Bye}
        beats: [{text: See you soon.}]
    variants:
      basel: {vars: {city: Basel, price: 45}}
"""


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def _project(root: Path, text: str = YOGA, variant: str | None = None) -> Project:
    _write(root / "video.yaml", text)
    return Project.load(root, variant=variant)


def _problems(root: Path, text: str, variant: str | None = None) -> list[Problem]:
    with pytest.raises(VidgenError) as caught:
        _project(root, text, variant)
    assert all(problem.message in str(caught.value) for problem in caught.value.problems)
    return caught.value.problems


def _filled(text: str, **variables: Any) -> Any:
    return fill({"vars": variables, "text": text})["text"]


# ----- filling -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("variant", "city", "price"), [(None, "Bern", 49), ("basel", "Basel", 45)])
def test_the_values_reach_the_config(tmp_path: Path, variant: str | None, city: str, price: int) -> None:
    config = _project(tmp_path, variant=variant).config
    assert config.title == f"Yoga in {city}" and type(config.title) is str
    assert config.scenes[0].params["value"] == price and isinstance(config.scenes[0].params["value"], int)
    assert config.scenes[0].beats[0].text == f"In {city} you pay {price} francs."


def test_the_script_and_validate_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(tmp_path / "video.yaml", YOGA)
    assert cli.main(["validate", str(tmp_path)]) == 0
    assert cli.main(["script", str(tmp_path), "--variant", "basel"]) == 0
    assert "In Basel you pay 45 francs." in capsys.readouterr().out


def test_without_vars_the_same_object_is_returned() -> None:
    for data in ({"title": "${city} costs $${price}"}, {"title": "${city}", "vars": {}}, [], None):
        assert fill(data) is data


@pytest.mark.parametrize(("text", "value"), [
    ("${n}", 49), ("${yes}", True), ("${f}", 4.9), ("${city}", "Bern"),
    ("a ${n} b ${yes} ${f}", "a 49 b true 4.9"), ("$${n}", "$49"), ("${n:d}", "49"), ("${f:.2f}", "4.90"), ("${big:,.0f}!", "1,234,567!"),
    ("${HOME} ${ctx.data.n} ${:,.0f} ${other:-5}", "${HOME} ${ctx.data.n} ${:,.0f} ${other:-5}"),
])
def test_what_a_reference_becomes(text: str, value: Any) -> None:
    filled = _filled(text, n=49, yes=True, f=4.9, city="Bern", big=1234567)
    assert filled == value and isinstance(filled, type(value))


def test_filling_twice_changes_nothing_and_what_was_written_is_kept() -> None:
    data = {"vars": {"a": "${", "n": 3}, "text": "${a}n}", "list": [{"n": "${n}", "same": "${HOME}"}]}
    filled = fill(data)
    assert filled["text"] == "${n}" and fill(filled) == filled
    assert data["text"] == "${a}n}"
    assert as_written(copy.deepcopy(filled)) == data
    assert yaml.safe_load(yaml.safe_dump(filled)) == data


def test_an_alias_inside_its_own_anchor_does_not_loop() -> None:
    data = yaml.safe_load("{vars: {n: 1}, a: &x {text: '${n}', again: *x}}")
    filled = fill(data)
    assert filled["a"]["text"] == 1 and filled["a"]["again"] is filled["a"]


@pytest.mark.parametrize(("settings", "text"), [
    ({"language": "de"}, "1.234,5"), ({"language": "${lang}"}, "1.234,5"), ({"language": "de", "number_marks": "english"}, "1,234.5"),
    ({"number_marks": {"decimal": ",", "thousands": " "}}, "1\u202f234,5"), ({"language": "de", "number_marks": "typo"}, "1,234.5"), ({"language": 3}, "1,234.5"),
])
def test_formatted_numbers_use_the_marks_of_the_video(settings: dict[str, Any], text: str) -> None:
    assert fill({"vars": {"n": 1234.5, "lang": "de"}, "t": "${n:,.1f}", **settings})["t"] == text


def test_variables_in_the_keys_vidgen_expands(tmp_path: Path) -> None:
    text = """\
        title: t
        vars: {place: meadow, size: large, wait: 2.5, who: a, first: one}
        character_size: "${size}"
        sets: {meadow: {light: "${who}"}}
        cut: {scenes: ["${first}"]}
        scenes:
          - id: "${first}"
            type: stage
            set: "${place}"
            beats: [{text: Hello.}, {pause: "${wait}"}, {text: Bye., reveals: 1}]
          - {id: two, type: title, params: {title: x}, beats: [{text: No.}]}
    """
    config = _project(tmp_path, text).config
    assert [scene.id for scene in config.scenes] == ["one"]
    assert config.scenes[0].params == {"light": "a", "character_size": "large"}
    assert [beat.pause for beat in config.scenes[0].beats] == [2.5, None]


def test_sections_and_cold_open(tmp_path: Path) -> None:
    text = """\
        title: "${show}, part ${part}"
        vars: {show: Night, part: 3, open: later}
        audio_only: true
        cold_open: "${open}"
        sections:
          - {title: "Part ${part}", beats: ["This is ${show}."]}
          - {id: later, title: Later, beats: [{text: "${bad}"}]}
    """
    project = _project(tmp_path, text)
    assert project.section_sources == [1, 0]
    assert [(scene.id, scene.chapter) for scene in project.config.scenes] == [("later", None), ("s1", "Part 3")]
    assert _problems(tmp_path, text.replace("${bad}", "${shw}"))[0].location == "sections[1].beats[0].text"


def test_a_cut_keeps_a_variants_own_thumbnail_filled(tmp_path: Path) -> None:
    text = YOGA + """\
      short: {vars: {city: Chur}, cut: {scenes: [offer]}, thumbnail: {title: "${city}"}}
    thumbnail: {scene: end}
    """
    assert _project(tmp_path, text, "short").config.thumbnail.title == "Chur"


def test_an_include_supplies_variables_and_the_project_overrides_one(tmp_path: Path) -> None:
    _write(tmp_path / "shared.yaml", "vars: {city: Bern, price: 1}\nvoices: {anna: {label: 'Anna of ${city}'}}\n")
    project = _project(tmp_path, YOGA.replace("vars: {city: Bern, price: 49}", "include: shared.yaml\n    vars: {price: 49}"))
    assert project.config.scenes[0].beats[0].text == "In Bern you pay 49 francs."
    assert project.config.voices["anna"].label == "Anna of Bern"
    _write(tmp_path / "shared.yaml", "vars: {city: Bern, price: 1}\nvoices:\n  anna: {label: 'Anna of ${cty}'}\n")
    with pytest.raises(VidgenError) as caught:
        Project.load(tmp_path)
    problem = caught.value.problems[0]
    assert (problem.location, problem.file, problem.line) == ("voices.anna.label", "shared.yaml", 3)


# ----- messages ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("old", "new", "location", "message", "line"), [
    ("${price} francs.", "${prise} francs.", "scenes[0].beats[0].text",
     "${prise}: no variable 'prise'; did you mean ${price}? (variables: city, price; if the text is meant as it is, rename the variable)", 7),
    ("${price} francs.", "${City} francs.", "scenes[0].beats[0].text", "${City}: no variable 'City'; did you mean ${city}?", 7),
    ("${price} francs.", "${price:abc}", "scenes[0].beats[0].text", "'abc' is no number format (examples: ${price:,.0f}, ${price:.2f})", 7),
    ("${price} francs.", "${price:999999999}", "scenes[0].beats[0].text", "is no number format", 7),
    ("${price} francs.", "${city:.2f}", "scenes[0].beats[0].text", "${city:.2f}: city is a text; a format is for numbers", 7),
    ("label: francs", '"${city}": francs', "scenes[0].params.${city}", "${city} is in a key; variables work only in values", 6),
    ("city: Bern,", "city: 2026-01-02,", "vars.city", "give a text, a number or true/false; got a date; put it in quotes", 2),
    ("city: Bern,", "city: [Bern],", "vars.city", "give a text, a number or true/false; got a list", 2),
    ("city: Bern,", "city: ,", "vars.city", "give a text, a number or true/false; got nothing", 2),
    ("city: Bern,", "city: .nan,", "vars.city", "give a text, a number or true/false; got nan", None),
    ("city: Bern,", "city: 1" + "0" * 400 + ",", "vars.city", "the number is too large; put it in quotes", 2),
    ("city: Bern,", "city: 10:30,", "vars.city", "10:30 is read as the number 630; put it in quotes", 2),
    ("city: Bern,", "ci-ty: Bern,", "vars.ci-ty", "a variable name has only letters, digits and _", 2),
    ("city: Bern,", "3: Bern,", "vars.3", "a variable name has only letters, digits and _; put it in quotes", 2),
    ("city: Bern,", 'city: "at ${price}",', "vars.city", "a variable's value cannot use a variable (${price})", 2),
    ("{city: Bern, price: 49}", "[Bern]", "vars", "give a mapping (name: value lines); got a list", 2),
    ("{city: Basel, price: 45}", "{city: Basel, pirce: 45}", "variants.basel.vars.pirce",
     "no variable 'pirce'; did you mean 'price'? A variant changes variables; declare it in the top-level vars: first", 13),
])
def test_each_message_once_with_its_line(tmp_path: Path, old: str, new: str, location: str, message: str, line: int | None) -> None:
    assert old in YOGA
    problem, *others = _problems(tmp_path, YOGA.replace(old, new, 1))
    assert not others and (problem.location, problem.line) == (location, line)
    assert message in problem.message


def test_a_variants_mistake_is_found_on_its_own_line(tmp_path: Path) -> None:
    problem, = _problems(tmp_path, YOGA.replace("{vars: {city: Basel, price: 45}}", "\n        vars: {city: Basel}\n        title: ${citi}"), "basel")
    assert (problem.location, problem.variant, problem.line) == ("title", "basel", 15)
    problem, = _problems(tmp_path, YOGA.replace("city: Basel", "city: null"), "basel")
    assert (problem.location, problem.line) == ("vars.city", 13)


def test_an_unrelated_error_still_gets_its_line(tmp_path: Path) -> None:
    text = YOGA.replace("text: See you soon.", "text: 'See ${city}.', pause: -1").replace("id: end", 'id: "${city}_end"')
    problem, = _problems(tmp_path, text)
    assert (problem.location, problem.scene, problem.line) == ("scenes[1].beats[0].pause", "Bern_end", 11)
    problem, = _problems(tmp_path, text, "basel")
    assert (problem.scene, problem.line) == ("Bern_end", 11)
    project = _project(tmp_path, YOGA.replace('value: "${price}"', 'value: "${price}", extra: "${price}"'))
    located, = project.located([Problem("scenes[0].params.extra", "x")])
    assert (located.line, located.scene) == (6, "offer")


def test_a_number_where_a_text_is_wanted_names_the_variable() -> None:
    with pytest.raises(VidgenError, match=r'got 49 from \$\{price\}; write "\$\{price:d\}" to use it as text'):
        parse_config(fill({"vars": {"price": 49}, "title": "${price}", "scenes": []}))


def test_an_unused_variable_is_a_warning(tmp_path: Path) -> None:
    _write(tmp_path / "shared.yaml", "vars: {other: 1}\n")
    text = YOGA.replace("vars: {", "include: shared.yaml\n    vars: {spare: 1, in_basel: 1, in_german: 2, ", 1) + """\
      german: {title: "${in_basel}", translations: de.yaml}
    """
    _write(tmp_path / "de.yaml", "entries: {title: 'T ${in_german}'}\n")
    assert variable_warnings(_project(tmp_path, text)) == ["vars: 'spare' is not used"]
    assert variable_warnings(Project.load(tmp_path, variant="basel")) == []


def test_a_name_too_far_from_every_variable_is_reported_before_the_voice_reads_it(tmp_path: Path) -> None:
    text = YOGA.replace("In ${city} you", "In ${town} you")
    warning, = narration_text_warnings(_project(tmp_path, text))
    assert "'${town}'" in warning and "`vars:` has no such variable" in warning
    assert narration_text_warnings(_project(tmp_path)) == []
    assert narration_text_warnings(_project(tmp_path, "title: t\nscenes: [{id: a, type: title, beats: [{text: '${town}'}]}]\n")) == []


def test_a_word_yaml_reads_as_true_or_false_is_reported_before_the_voice_reads_it(tmp_path: Path) -> None:
    text = GERMAN.replace("city: Basel", "city: NO").replace("translations: de.yaml", "translations: de.yaml, vars: {price: Yes}")
    assert narration_text_warnings(_project(tmp_path, text)) == []
    warning, = narration_text_warnings(_project(tmp_path, text, "basel"))
    assert warning == "beat offer_b1: the voice may read 'false' literally; YAML reads the value of `vars.city` as true/false: put the word in quotes"
    _write(tmp_path / "de.yaml", "entries: {" + LINE + ": 'Es kostet ${price}.'}\n")
    warning, = narration_text_warnings(_project(tmp_path, text, "de"))
    assert "'true'" in warning and "`vars.price`" in warning


def test_a_huge_number_in_another_variant_or_config_does_not_stop_the_load(tmp_path: Path) -> None:
    huge = "0x" + "f" * 5000   # str() refuses it
    _write(tmp_path / "other.yaml", "title: t\nvars: {n: " + huge + "}\noutput: 'o${n}'\nscenes: []\n")
    text = YOGA.replace("price: 45", "price: " + huge)
    assert _project(tmp_path, text).configs_sharing_output() == []
    problem, = _problems(tmp_path, text, "basel")
    assert (problem.location, problem.line, problem.message) == ("vars.price", 13, "the number is too large; put it in quotes")


# ----- files -------------------------------------------------------------------------------------


def test_a_variable_cannot_name_a_file_outside_the_allowed_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ep"
    monkeypatch.setenv(CONFINE_ENV, str(root))
    text = YOGA.replace("vars: {", "vars: {dir: assets, ", 1).replace("title: Bye", 'title: Bye, logo: "${dir}/x.png"')
    _project(root, text)
    bad = "files outside the allowed folder:\n.*scenes\\[1\\].params.logo"
    for variant, old, new in ((None, "dir: assets", "dir: ../../secret"), ("basel", "{city: Basel", "{dir: ../../secret, city: Basel"),
                              ("basel", "{city: Basel", f"{{dir: {tmp_path.as_posix()}, city: Basel")):
        with pytest.raises(VidgenError, match=bad):
            _project(root, text.replace(old, new), variant)
    _write(root / "de.yaml", 'entries: {scenes.end.params.logo: "${dir}/../../x.png"}')
    with pytest.raises(VidgenError, match=bad):
        _project(root, text + "    translations: de.yaml\n")


def test_output_does_not_replace_a_file_only_a_variant_names(tmp_path: Path) -> None:
    for name in ("Bern.png", "Basel.png", "free.png"):
        (tmp_path / name).write_bytes(b"x")
    project = _project(tmp_path, YOGA.replace("title: Bye", 'title: Bye, logo: "${city}.png"'))
    refuse_replacing_used_file(project, tmp_path / "free.png")
    for name in ("Bern.png", "Basel.png"):
        with pytest.raises(VidgenError, match=f"{name} is a file this project uses"):
            refuse_replacing_used_file(project, tmp_path / name)


def test_another_config_with_the_same_filled_output_is_found(tmp_path: Path) -> None:
    _write(tmp_path / "other.yaml", YOGA.replace("title:", "output: Yoga_${city}\n    title:", 1))
    project = _project(tmp_path, YOGA.replace("title:", "output: Yoga_Bern\n    title:", 1))
    assert Project.load(tmp_path / "video.yaml").configs_sharing_output() == project.configs_sharing_output() == ["other.yaml"]


def test_only_the_scene_that_uses_a_changed_value_is_stale(tmp_path: Path) -> None:
    before = _project(tmp_path)
    prints = {scene.id: scene_fingerprint(before, scene.id) for scene in before.config.scenes}
    after = _project(tmp_path, YOGA.replace("price: 49", "price: 50"))
    changed = {scene.id for scene in after.config.scenes if scene_fingerprint(after, scene.id) != prints[scene.id]}
    assert changed == {"offer"} and "variables.py" in NOT_RENDER_INPUTS


def test_shorts_are_written_with_their_variables() -> None:
    source = {"cut": {"scenes": ["offer"], "beats": {"b": {"text": "${city}!", "pause": "${n}"}}}}
    filled = Variables({"city": "Bern", "n": 2}).filled(source)
    assert isinstance(filled["cut"]["beats"]["b"]["text"], Filled) and isinstance(filled["cut"]["beats"]["b"]["pause"], FilledInt)
    short = Suggestion("short1", Window([TimedBeat("offer", 0, "stat", "b", 0, True, True, 0.0, 1.0, "x", None, False, False, (), (), True, 0)], 1.0), filled, 1)
    assert yaml.safe_load(shorts_yaml(Suggestions([short], None, 1, 1.0, 1, 1, "words"), "video.yaml"))["variants"] == {"short1": source}


# ----- translations ------------------------------------------------------------------------------

GERMAN = YOGA + """\
      de: {language: de, translations: de.yaml}
"""


def _template(root: Path, text: str = GERMAN) -> dict[str, Any]:
    write_template(_project(root, text, "de"))
    return read_config_file(root / "de.yaml")


def _translate(root: Path, texts: dict[str, str]) -> None:
    doc = read_config_file(root / "de.yaml")
    for key, text in texts.items():
        doc["entries"][key]["text"] = text
    (root / "de.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")


LINE = "scenes.offer.beats.offer_b1.text"


def test_translations_use_the_text_as_written(tmp_path: Path) -> None:
    entries = _template(tmp_path)["entries"]
    assert entries["title"]["source"] == "Yoga in ${city}" and entries[LINE]["source"] == "In ${city} you pay ${price} francs."
    _translate(tmp_path, {LINE: "In ${city} kostet es ${price:.2f} Franken."})
    assert _project(tmp_path, GERMAN, "de").config.scenes[0].beats[0].text == "In Bern kostet es 49,00 Franken."
    dearer = _project(tmp_path, GERMAN.replace("price: 49", "price: 50"), "de")
    assert dearer.config.scenes[0].beats[0].text == "In Bern kostet es 50,00 Franken." and dearer.translation.stale == []
    reworded = _project(tmp_path, GERMAN.replace("you pay", "one pays"), "de")
    assert reworded.translation.reworded == {LINE: ("In ${city} you pay ${price} francs.", "In ${city} one pays ${price} francs.", False)}
    assert reworded.config.scenes[0].beats[0].text == "In Bern kostet es 49,00 Franken."


def test_what_is_wrong_in_a_translation(tmp_path: Path) -> None:
    _template(tmp_path)
    _translate(tmp_path, {LINE: "In ${citi}.", "title": "Yoga in ${Stadt}"})
    problem, = _problems(tmp_path, GERMAN, "de")
    assert problem.location == "translations (de.yaml)" and problem.message.startswith(f"{LINE}: ${{citi}}: no variable 'citi'")
    _translate(tmp_path, {LINE: "In ${city}."})
    left_out = [w for w in translation_warnings(_project(tmp_path, GERMAN, "de")) if "leave out" in w]
    assert left_out == [f"translations (de.yaml): 2 translations leave out a variable of their source text: title, {LINE} (keep ${{city}}, ${{price}} in the text)"]


def test_an_untranslated_text_with_other_values_is_untranslated(tmp_path: Path) -> None:
    text = GERMAN.replace("language: de, translations: de.yaml", "language: de, vars: {city: Chur}")
    variant = _project(tmp_path, text, "de")
    assert source_text_beats(variant.base_project, variant) == (["offer_b1", "end_b1"], [])


def test_references_and_shorthands_follow_a_translation_with_variables(tmp_path: Path) -> None:
    text = """\
        title: t
        vars: {who: Anna, kind: fast}
        variants: {de: {language: de, translations: de.yaml}}
        scenes:
          - id: s
            type: diagram
            params: {nodes: ["${who} (you)", B], edges: ["${who} (you) -> B: ${kind} way"]}
            beats: [{text: Look., actions: [{highlight: "${who} (you)"}]}]
    """
    entries = _template(tmp_path, text)["entries"]
    label, node = "scenes.s.params.edges[0]$:", "scenes.s.params.nodes[0]=id.label"
    assert (entries[label]["source"], entries[node]["source"]) == ("${kind} way", "${who} (you)")
    _translate(tmp_path, {label: "${kind}er Weg", node: "${who} (du)"})
    scene = _project(tmp_path, text, "de").config.scenes[0]
    assert scene.params["edges"] == ["Anna (you) -> B: faster Weg"]
    assert scene.params["nodes"][0] == {"id": "Anna (you)", "label": "Anna (du)"}
    assert scene.beats[0].actions[0].target == "Anna (du)"
