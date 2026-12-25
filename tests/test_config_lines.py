"""The line and the scene a config problem names (:mod:`vidgen.config_lines`): each text marks the expected line with ``# HERE``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import write_files
from test_json_output import run_json
from vidgen import config_lines
from vidgen.cli import main, validate_all
from vidgen.config_lines import ConfigLines
from vidgen.errors import Problem, VidgenError
from vidgen.project import Project

HEAD = "title: T\noutput: o\n"
CARD = "type: text_card, params: {text: Hi}"
#: Two narrated scenes; ``{a}`` and ``{b}`` go into the first beat of each.
TWO = """scenes:
  - id: a
    type: text_card
    params: {text: A}
    beats:
      - text: One.
      - pause: 1
      - text: Two.
  - id: b
    type: text_card
    params: {text: B}
    beats:
      - text: Three.
      - text: Four.
"""


def problems_of(root: Path) -> list[Problem]:
    """What ``vidgen validate`` reports, whether the config loads or not."""
    try:
        return validate_all(Project.load(root), keep_going=True)[0]
    except VidgenError as exc:
        assert all(str(problem.in_variant(None)) in str(exc) for problem in exc.problems)
        return exc.problems


def marked(text: str) -> int | None:
    return next((n for n, line in enumerate(text.split("\n"), 1) if "# HERE" in line), None)


# name: (config text below HEAD, the problem's location, its scene id)
CASES = {
    "top-level key": ("formt: {fps: 5}   # HERE\n" + TWO, "formt", None),
    "unknown key inside a mapping": ("format:\n  fps: 5\n  fsp: 5   # HERE\n" + TWO, "format.fsp", None),
    "missing top-level key": ("format: {fps: 5}\n", "scenes", None),
    "scene key": (TWO.replace("    params: {text: B}", "    params: {text: B}\n    typ: x   # HERE"), "scenes[1].typ", "b"),
    "missing key: its mapping": (TWO.replace("params: {text: B}", "params: {}   # HERE"), "scenes[1].params.text", "b"),
    "beat after a pause item": (TWO.replace("text: Two.", "text: Two.\n        action: x   # HERE"), "scenes[0].beats[1].action", "a"),
    "beat without a text": (TWO.replace("- text: Two.", "- id: q   # HERE"), "scenes[0].beats[1].text", "a"),
    "beat whose text is a mapping": (TWO.replace("text: Two.", "text:   # HERE\n          Two: x"), "scenes[0].beats[1].text", "a"),
    "scene whose id is a list": (TWO.replace("id: b", "id: [b]   # HERE"), "scenes[1].id", None),
    "scene that is a text: no id": (TWO + "  - hello   # HERE\n", "scenes[2]", None),
    "missing list item: its list": ("characters:\n  - name: ana\n    expressions:\n      sly:\n        mouth:\n          scale: [1]   # HERE\n" + TWO,
                                    "characters[0].expressions.sly.mouth.scale[1]", None),
    "beats with one text": (TWO.replace("Three.", "Four.").replace("text: Four.\n      - text: Four.", "text: Four.\n      - text: Four.\n        action: x   # HERE"),
                            "scenes[1].beats[1].action", "b"),
    "two scenes with one id": (TWO.replace("id: b", "id: a").replace("params: {text: B}", "params: {text: B}\n    typ: x   # HERE"), "scenes[1].typ", "a"),
    "list item of a scene": (TWO + f"    sfx:\n      - {{sound: click, at: 0}}\n      - {{sound: click, att: 0}}   # HERE\n", "scenes[1].sfx[1].att", "b"),
    "key of an anchor": (TWO.replace("params: {text: A}", "params: &p\n      text: A\n      txt: B   # HERE").replace("params: {text: B}", "params: *p"),
                         "scenes[1].params.txt", "b"),
    "merge key": (TWO.replace("params: {text: A}", "params: &p\n      text: A\n      txt: B   # HERE").replace("params: {text: B}", "params: {<<: *p, text: C}"),
                  "scenes[1].params.txt", "b"),
    "line separator in a text": (TWO.replace("One.", '"One\u2028and\u0085a half."').replace("params: {text: B}", "params: {txt: B}   # HERE"), "scenes[1].params.txt", "b"),
    "value of the variant": ("format: {fps: 5}\nvariants:\n  v:\n    format:\n      fps: 0   # HERE\n" + TWO, "format.fps", None),
    "variant's scenes": (TWO + f"variants:\n  v:\n    scenes:\n      - {{id: b, {CARD}, duration: 1}}\n      - {{id: a, {CARD}, duration: 1, typ: x}}   # HERE\n", "scenes[1].typ", "a"),
    "cut changes the order": (TWO.replace("params: {text: A}", "params: {txt: A}   # HERE") + "variants:\n  v: {cut: {scenes: [b, a]}}\n", "scenes[1].params.txt", "a"),
    "a cut's own value: the scene": (TWO.replace("- id: a", "- id: a   # HERE") + "variants:\n  v: {cut: {scenes: [b, {scene: a, params: {txt: x}}]}}\n", "scenes[1].params.txt", "a"),
    "a cut's beat": (TWO.replace("text: Four.", "text: Four.\n        reveals: 1   # HERE") + "variants:\n  v: {cut: {scenes: [{scene: b, beats: [b_b2]}]}}\n", "scenes[0].beats[0].reveals", "b"),
    "a cut's beat with another text: the scene": (
        TWO.replace("- id: b", "- id: b   # HERE") + "variants:\n  v: {cut: {scenes: [{scene: b, beats: [b_b2]}], beats: {b_b2: {text: Three., action: x}}}}\n", "scenes[0].beats[0].action", "b"),
    "a scene the cut renames": (TWO + "variants:\n  v:\n    cut: {scenes: [{scene: a, id: b, typ: x}]}   # HERE\n", "scenes[0].typ", "b"),
    "the cut itself": (TWO + "variants:\n  v:\n    cut:\n      scenes:\n        - a\n        - c   # HERE\n", "cut.scenes[1]", None),
    "cold open of a scene": ("cold_open: b\n" + TWO.replace("params: {text: A}", "params: {txt: A}   # HERE"), "scenes[1].params.txt", "a"),
    "cold open of beats: its key": ("cold_open: [b_b2]   # HERE\n" + TWO.replace("text: Four.", "{text: Four., voice: nobody}"), "scenes[0].beats[0].voice", "cold_open"),
    "project's set": ("sets:\n  yard:\n    props:\n      - {prop: tree}\n      - {prop: treee}   # HERE\n"
                      "scenes:\n  - {id: a, type: stage, set: yard, params: {props: [{prop: lamp_post}]}, beats: [{text: Hi.}]}\n", "sets.yard.props[1].prop", None),
    "scene's entry after its set's": ("sets:\n  yard:\n    props:\n      - {prop: tree}\nscenes:\n  - id: a\n    type: stage\n    set: yard\n    params:\n"
                                      "      props:\n        - {prop: treee}   # HERE\n    beats: [{text: Hi.}]\n", "scenes[0].params.props[0].prop", "a"),
}


@pytest.mark.parametrize("name", CASES)
def test_the_line_and_the_scene(name: str, tmp_path: Path) -> None:
    text, location, scene = CASES[name]
    text = HEAD + text
    write_files(tmp_path, {"video.yaml": "\ufeff" + text})   # a byte order mark moves nothing
    found = [p for p in problems_of(tmp_path) if p.location == location]
    assert found, [str(p) for p in problems_of(tmp_path)]
    assert (found[0].line, found[0].scene, found[0].file) == (marked(text), scene, None)


def test_uncertain_places_get_a_parent_or_no_line(tmp_path: Path) -> None:
    write_files(tmp_path, {"video.yaml": HEAD + """terms:
  e: gold
  e.g: accent
music: {compose: calm, volume: 1}
scenes:
  - id: a
    type: stage
    set: park
    params:
      props:
        - {prop: tree}
    beats: [{text: Hi.}]
"""})
    project = Project.load(tmp_path)

    def line(location: str) -> int | None:
        return project.located([Problem(location, "x")])[0].line

    assert line("terms.e.g") == 3   # `e` or `e.g`: their mapping
    assert line("scenes[0].params.props[0].prop") == 8   # the built-in set's prop, not the one written: the scene
    assert line("scenes[0].params.props") == 8 and line("scenes[0].params.light") == 8
    assert line("scenes[0].beats[0].text") == line("scenes[0].beats") == 14
    assert [line(where) for where in ("", "assets/icons", "scenes[7].type", "overlays[0].text", "music.fade")] == [None, None, None, None, 6]
    project.source_data["music"]["volume"] = 2   # not the value of the file
    assert line("music.volume") is None
    project.config_file.write_text("a: [", encoding="utf-8")
    [problem] = project.located([Problem("scenes[0].type", "x")])
    assert (problem.line, problem.scene, str(problem)) == (None, "a", "(scene a)  scenes[0].type: x")


def test_an_include_file_and_its_variants(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shorts = "variants:\n  s:\n    format:\n      fps: 0   # HERE\n"
    write_files(tmp_path, {
        "cast.yaml": "characters:\n  - name: ana\n    voice: nobody   # HERE\n", "shorts.yaml": shorts,
        "video.yaml": HEAD + "include: [cast.yaml]\ncharacters: [{name: bo}]\n" + TWO,
    })
    assert main(["validate", str(tmp_path)]) == 1
    assert "\n  cast.yaml:3  characters[0].voice: unknown voice 'nobody'" in capsys.readouterr().err
    write_files(tmp_path, {"video.yaml": HEAD + "include: [shorts.yaml]\nformat: {fps: 5}\n" + TWO})
    code, doc, _ = run_json(["validate", str(tmp_path), "--json"], capsys)
    [problem] = doc["problems"]
    assert code == 1 and {key: problem[key] for key in ("location", "variant", "file", "line", "scene")} == {
        "location": "format.fps", "variant": "s", "file": "shorts.yaml", "line": marked(shorts), "scene": None}
    assert "\n  [variant s] shorts.yaml:4  format.fps: " in doc["error"]["message"]


@pytest.mark.parametrize(("cold_open", "section", "edit", "location", "scene"), [
    ("", 1, "voice: nobody   # HERE", "sections[1].voice", "s2"),
    ("", 1, "title: [x]   # HERE", "sections[1].title", "s2"),
    ("cold_open: s2\n", 0, "voice: nobody   # HERE", "sections[0].voice", "s1"),
])
def test_a_project_of_sections(tmp_path: Path, cold_open: str, section: int, edit: str, location: str, scene: str) -> None:
    sections = [f"  - beats:\n      - Line {n}.\n      - pause: 1\n    {edit if n == section else 'room: none'}\n" for n in range(2)]
    text = HEAD + "audio_only: true\n" + cold_open + "sections:\n" + "".join(sections)
    write_files(tmp_path, {"video.yaml": text})
    found = problems_of(tmp_path)
    assert (location, marked(text), scene) in [(p.location, p.line, p.scene) for p in found], [str(p) for p in found]


def test_a_json_config_has_no_lines(tmp_path: Path) -> None:
    scenes = [{"id": "a", "type": "text_card", "params": {"txt": "x"}, "duration": 1}]
    write_files(tmp_path, {"video.json": json.dumps({"title": "T", "output": "o", "scenes": scenes}, indent=1)})
    found = problems_of(tmp_path)
    assert found and {(p.line, p.scene, str(p).partition("[")[0]) for p in found} == {(None, "a", "(scene a)  scenes")}


def test_a_config_without_problems_is_not_read_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_files(tmp_path, {"video.yaml": HEAD + TWO + "variants:\n  v: {cut: {scenes: [b]}}\n"})
    read: list[str] = []
    monkeypatch.setattr(config_lines, "compose_yaml", read.append)
    assert problems_of(tmp_path) == [] and read == []
    ConfigLines(tmp_path / "video.yaml", (), None, {}).locate(Problem("title", "x"))
    assert len(read) == 1
