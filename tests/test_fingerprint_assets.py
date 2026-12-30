"""Which files under ``assets/`` (``vidgen.render.asset_use``), voices and lint settings make which
scenes stale. No rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_files
from vidgen import extensions, registry
from vidgen.imagegen import GenerateImage, image_request
from vidgen.imagegen import REPLACED_DIR
from vidgen.imagegen.received import RECEIVED_DIR
from vidgen.project import Project
from vidgen.render.asset_use import PAGE_TYPES
from vidgen.render.fingerprint import NOT_RENDER_INPUTS, fingerprint_inputs, scene_fingerprint
from vidgen.web.entry import is_web_type

CLAIMS = {"id": "shows", "type": "image", "params": {"path": "assets/pic.png"}, "beats": [{"text": "A picture."}]}
WATERMARK = {"type": "watermark", "image": "assets/pic.png"}


def project_with(make_project: Any, files: dict[str, str], other: dict[str, Any] | None = None, **config: Any) -> Project:
    """The scenes ``shows`` (names ``assets/pic.png``), ``other`` and a last text card."""
    card = {"type": "text_card", "duration": 2, "params": {"text": "x"}}
    scenes = [CLAIMS, {"id": "other", **card, **(other or {})}, {"id": "last", **card, **config.pop("last", {})}]
    root = make_project(minimal_config(scenes=scenes, **config))
    write_files(root, files)
    return Project.load(root)


def stale(project: Project, rel: str) -> set[str]:
    """The scenes whose fingerprint an edit to the file ``rel`` changes."""
    ids = [s.id for s in project.config.scenes]
    before = {i: scene_fingerprint(project, i) for i in ids}
    write_files(project.root, {rel: "edited"})
    return {i for i in ids if scene_fingerprint(project, i) != before[i]}


def test_a_picture_one_scene_names_makes_only_that_scene_stale(make_project: Any) -> None:
    project = project_with(make_project, {"assets/pic.png": "1"})
    assert stale(project, "assets/pic.png") == {"shows"}
    (project.root / "assets" / "pic.png").unlink()
    assert stale(project, "assets/pic.png") == {"shows"}   # a file that appears


def test_a_picture_of_a_screenshot_step_makes_its_scene_stale(make_project: Any) -> None:
    app = {"type": "screenshot", "params": {"path": "assets/app.png", "steps": [{"path": "assets/next.png"}]}}
    project = project_with(make_project, {"assets/app.png": "1", "assets/next.png": "1"}, app)
    assert stale(project, "assets/next.png") == {"other"}


@pytest.mark.parametrize(("rel", "other", "config"), [
    ("assets/pic.png", {"type": "image", "params": {"path": "assets/PIC.png"}}, {}),
    ("assets/pic.png", {"params": {"text": "x"}, "overlays": {"watermark": {"image": "assets/pic.png"}}}, {}),
    ("assets/pic.png", {}, {"last": {"overlays": {"watermark": {"image": "assets/pic.png"}}}}),
    ("assets/pic.png", {}, {"overlays": [WATERMARK]}),
    ("assets/kit.svg", {}, {"characters": [{"name": "kit", "look": {"svg": "assets/kit.svg"}}], "last": {"type": "image", "params": {"path": "assets/kit.svg"}}}),
    ("assets/pic.png", {"type": "web", "params": {"script": "page.js"}}, {}),
    ("assets/pic.png", {"type": "space", "params": {}}, {}),
    ("assets/pic.png", {"type": "3d", "params": {}}, {}),
    ("assets/pic.png", {"carry": ["image"]}, {}),
    ("assets/pic.png", {"type": "video_clip", "params": {"path": "x.mp4", "match_previous": True}}, {}),
    ("assets/unnamed.png", {}, {}),
    ("assets/icons/star.svg", {}, {"last": {"params": {"text": "assets/icons/star.svg"}}}),
    ("assets/data.csv", {}, {"last": {"params": {"text": "assets/data.csv"}}}),
    ("assets/sfx/bell.wav", {"params": {"text": "assets/sfx/bell.wav"}}, {}),
])
def test_a_file_that_may_reach_another_scene_makes_it_stale(make_project: Any, rel: str, other: dict[str, Any], config: dict[str, Any]) -> None:
    assert "other" in stale(project_with(make_project, {rel: "1"}, other, **config), rel)


@pytest.mark.parametrize(("csv", "last", "expected"), [
    ("Month,Users\na,1\nb,3\n", {}, {"other"}),
    ("Month,Users\na,5\nb,2\n", {}, set()),   # `last: 1` leaves the row out
    ("Month,Users\na,5\nb,2\n", {"params": {"text": "Source: users.csv"}}, {"last"}),
], ids=["a value", "a row left out", "a scene that mentions the file"])
def test_a_data_file_counts_by_what_a_chart_takes_from_it(make_project: Any, csv: str, last: dict[str, Any], expected: set[str]) -> None:
    pie = {"type": "pie", "duration": 2, "params": {"data": {"file": "assets/users.csv", "labels": "Month", "values": "Users", "last": 1}}}
    root = make_project(minimal_config(scenes=[
        {"id": "shows", "type": "text_card", "params": {"text": "x"}, "duration": 2}, {"id": "other", **pie},
        {"id": "last", "type": "text_card", "params": {"text": "x"}, "duration": 2, **last}]))
    write_files(root, {"assets/users.csv": "Month,Users\na,1\nb,2\n"})

    def fingerprints() -> dict[str, str]:
        project = Project.load(root)
        return {scene.id: scene_fingerprint(project, scene.id) for scene in project.config.scenes}

    before = fingerprints()
    write_files(root, {"assets/users.csv": csv})
    assert {name for name, digest in fingerprints().items() if digest != before[name]} == expected
    assert "data_files.py" in NOT_RENDER_INPUTS


def test_with_extension_code_every_file_counts_for_every_scene(make_project: Any) -> None:
    project = project_with(make_project, {"assets/pic.png": "1", "extensions/a.py": "X = 1\n"}, extensions=["extensions"])
    assert stale(project, "assets/pic.png") == {"shows", "other", "last"}


def test_an_extension_package_behind_a_link_counts_as_extension_code(make_project: Any, tmp_path: Path) -> None:
    write_files(tmp_path, {"shared/__init__.py": "X = 1\n"})
    project = project_with(make_project, {"assets/pic.png": "1", "extensions/note.txt": "1"}, extensions=["extensions"])
    assert stale(project, "assets/pic.png") == {"shows"}
    try:
        (project.root / "extensions" / "shared").symlink_to(tmp_path / "shared", target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    write_files(project.root, {"assets/pic.png": "2"})
    assert stale(project, "assets/pic.png") == {"shows", "other", "last"}


@pytest.mark.parametrize("scene_type", ["image", "stage"])
def test_a_generated_picture_makes_only_its_scene_stale(make_project: Any, scene_type: str) -> None:
    other = {"type": scene_type, "params": {"generate": "a lighthouse"}}
    project = project_with(make_project, {}, other, last={"type": "image", "params": {"generate": "a harbour"}}, cartoon_style="soft ink")
    request = image_request(project, GenerateImage(prompt="a lighthouse"), cartoon=scene_type == "stage")
    for path in (request.path, request.sidecar):
        assert stale(project, path.relative_to(project.root).as_posix()) == {"other"}
    assert stale(project, "assets/generated/0123456789abcdef.png") == set()   # of a prompt no longer used


@pytest.mark.parametrize("folder", ["generated", "sheets"])
def test_kept_image_replies_and_replaced_pictures_make_nothing_stale(make_project: Any, folder: str) -> None:
    project = project_with(make_project, {"extensions/a.py": "X = 1\n"}, extensions=["extensions"])   # every other asset counts
    for name in (f"{RECEIVED_DIR}/.gitignore", f"{RECEIVED_DIR}/0123456789abcdef.json", f"{REPLACED_DIR}/.gitignore", f"{REPLACED_DIR}/ab-0123.png"):
        assert stale(project, f"assets/{folder}/{name}") == set()


def test_the_contents_of_sounds_and_folder_files_make_nothing_stale(make_project: Any) -> None:
    project = project_with(make_project, {"assets/sfx/bell.wav": "1", "assets/Thumbs.db": "1"})
    assert stale(project, "assets/sfx/bell.wav") == stale(project, "assets/Thumbs.db") == set()
    assert "other" in stale(project, "assets/sfx/thunder.wav")   # a new file replaces the built-in sound


def test_built_in_types_that_need_a_rule_of_their_own_are_known() -> None:
    extensions.load_builtins()
    types = {name: registry.get(name).cls for name in registry.names()}
    assert {name for name in types if is_web_type(name)} | {"3d"} == PAGE_TYPES
    for name, cls in types.items():
        generates = {key for key, field in cls.Params.model_fields.items() if "GenerateImage" in str(field.annotation)}
        assert generates <= {"generate"}, name


ISO_STAGE = {"type": "stage", "params": {"iso": {"map": "a.b", "spots": {"a": "left", "b": "right"}}, "characters": [{"name": "ana", "at": "left"}, {"name": "ben", "at": "right"}]}}


def iso_scene(scene_id: str, beat: dict[str, Any], scene_type: str = "stage", **iso: Any) -> dict[str, Any]:
    params = {**ISO_STAGE["params"], "iso": {**ISO_STAGE["params"]["iso"], **iso}}
    return {"id": scene_id, "type": scene_type, "params": params, "beats": [{"text": "Hello there.", **beat}]}


def stale_after(make_project: Any, before: dict[str, Any], after: dict[str, Any]) -> set[str]:
    """The scenes of both configs whose fingerprint differs between them."""
    digests = []
    for config in (before, after):
        project = Project.load(make_project(minimal_config(**config)))
        with extensions.project_session(project):
            digests.append({s.id: scene_fingerprint(project, s.id) for s in project.config.scenes})
    return {scene_id for scene_id, digest in digests[0].items() if digests[1].get(scene_id, digest) != digest}


def test_name_tag_voices_make_only_the_places_where_they_may_speak_stale(make_project: Any, tmp_path: Path) -> None:
    write_files(tmp_path, {"proj/extensions/town.py": "from vidgen.api import scene\nfrom vidgen.scenes.stage import Stage\n\n\n@scene('town')\nclass Town(Stage):\n    pass\n"})
    flat = {"id": "flat", "type": "stage", "params": {"characters": [{"name": "ana", "at": "left"}]}, "beats": [{"text": "Hello.", "voice": "va"}]}
    scenes = [
        iso_scene("ana", {"voice": "va"}), {**iso_scene("ana_scene_voice", {}), "voice": "va"}, iso_scene("town", {"voice": "va"}, "town"),
        iso_scene("ben", {"voice": "vb"}), iso_scene("narrated", {}), iso_scene("untagged", {"voice": "va"}, name_tags=False),
        iso_scene("said", {"actions": [{"action": "say", "target": "ana"}]}), flat,
    ]
    voices = {"va": {"voice_id": "1", "label": "Ana", "color": "#FF0000"}, "vb": {"voice_id": "2"}, "unused": {"voice_id": "3"}}
    config = {"scenes": scenes, "voices": voices, "extensions": ["extensions"],
              "characters": [{"name": "ana", "voice": "va"}, {"name": "ben", "voice": "vb"}]}

    def stale_with(changed: dict[str, Any]) -> set[str]:
        return stale_after(make_project, config, {**config, "voices": changed})

    ana_speaks = {"ana", "ana_scene_voice", "town", "said"}
    assert stale_with({**voices, "va": {**voices["va"], "label": "Dr. Ana"}}) == ana_speaks
    assert stale_with({**voices, "va": {**voices["va"], "color": "#00FF00"}}) == ana_speaks
    # ben's default colour is the palette colour at his voice's position; ana's colour is her own
    assert stale_with({name: voices[name] for name in ("vb", "va", "unused")}) == {"ben", "said"}
    assert stale_with({**voices, "va": {**voices["va"], "voice_id": "other"}, "unused": {"voice_id": "3", "label": "U"}}) == set()
    project = Project.load(make_project(minimal_config(**config)))
    with extensions.project_session(project):   # the other scenes keep their fingerprints
        assert {s.id for s in project.config.scenes if "name_tags" in fingerprint_inputs(project, s.id)} == ana_speaks | {"ben"}


@pytest.mark.parametrize("body", [
    "from vidgen.api import Action, action\n\n\n@action('shout')\nclass Shout(Action):\n    def apply(self, scene, targets):\n        scene.speak(targets[0].mobject)\n        return []\n",
    "from vidgen.api import action\nfrom vidgen.scenes.acting import Say\n\n\n@action('shout')\nclass Shout(Say):\n    pass\n",
])
def test_an_extension_that_makes_characters_speak_may_show_any_name_tag(make_project: Any, tmp_path: Path, body: str) -> None:
    write_files(tmp_path, {"proj/extensions/shout.py": body})
    config = {"scenes": [iso_scene("narrated", {"actions": [{"action": "shout", "target": "ana"}]})], "extensions": ["extensions"],
              "voices": {"va": {"voice_id": "1", "label": "Ana"}}, "characters": [{"name": "ana", "voice": "va"}, {"name": "ben"}]}
    assert stale_after(make_project, config, {**config, "voices": {"va": {"voice_id": "1", "label": "Dr. Ana"}}}) == {"narrated"}


def test_the_order_of_voices_counts_where_overlays_may_colour_speakers(make_project: Any) -> None:
    """A speaker's default colour, and with it the opacity of the captions' plate, is its position's."""
    voices = {name: {"voice_id": name} for name in ("ana", "ben")}
    scenes = [{"id": "talk", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": "Hello there.", "voice": "ana"}]}]
    swapped = dict(reversed(voices.items()))
    coloured = {"scenes": scenes, "overlays": [{"type": "captions", "speakers": "color"}]}
    assert stale_after(make_project, {**coloured, "voices": voices}, {**coloured, "voices": swapped}) == {"talk"}
    assert stale_after(make_project, {"scenes": scenes, "voices": voices}, {"scenes": scenes, "voices": swapped}) == set()


def test_caption_contrast_makes_only_scenes_that_draw_captions_stale(make_project: Any, tmp_path: Path) -> None:
    write_files(tmp_path, {"proj/extensions/loud.py": "from vidgen.api import overlay\nfrom vidgen.scenes.captions import Captions\n\n\n@overlay('loud')\nclass Loud(Captions):\n    pass\n"})

    def config(ratio: float | None, **more: Any) -> dict[str, Any]:
        card = {"type": "text_card", "params": {"text": "x"}, "beats": [{"text": "Hello there."}]}
        scenes = [{"id": "shown", **card}, {"id": "off", **card, "overlays": False}, {"id": "before", **card},
                  {"id": "own", **card, "overlays": {"mine": {"type": "loud"}}}]
        lint = {} if ratio is None else {"lint": {"rules": {"contrast": {"min_ratio": ratio}}}}
        return {"scenes": scenes, "extensions": ["extensions"], "overlays": [{"type": "captions", "scenes": ["shown", "off"]}], **lint, **more}

    assert stale_after(make_project, config(None), config(12)) == {"shown", "own"}
    assert stale_after(make_project, config(None), config(4.5)) == set()
    # a crossfade draws the next scene's captions in the end of the scene before
    fades = {"transition": "crossfade"}
    assert stale_after(make_project, config(None, **fades), config(12, **fades)) == {"shown", "before", "own"}
    assert stale_after(make_project, config(None, overlays=[]), config(12, overlays=[])) == {"own"}
    assert stale_after(make_project, config(None, overlays=[{"type": "watermark", "text": "v"}]), config(12, overlays=[{"type": "watermark", "text": "v"}])) == {"own"}


def calculation(scene_id: str, *symbols: Any, title: str = "") -> dict[str, Any]:
    return {"id": scene_id, "type": "calculation", "duration": 2,
            "params": {"symbols": list(symbols), "calculations": [{"name": "v", "expr": "2*x"}], **({"title": title} if title else {})}}


def test_an_edit_to_a_scene_makes_the_scenes_that_take_its_results_stale(make_project: Any) -> None:
    def config(value: str, other_text: str = "x") -> dict[str, Any]:
        return {"scenes": [
            calculation("speed", {"name": "x", "value": value}),
            calculation("energy", {"name": "x", "from_scene": "speed.v"}),
            calculation("heat", {"name": "x", "from_scene": "energy"}),   # through energy
            calculation("own", {"name": "x", "value": "7 m"}),
            {"id": "other", "type": "text_card", "duration": 2, "params": {"text": other_text}},
        ]}

    assert stale_after(make_project, config("3 m"), config("4 m")) == {"speed", "energy", "heat"}
    assert stale_after(make_project, config("3 m"), config("3 m", other_text="y")) == {"other"}
    project = Project.load(make_project(minimal_config(**config("3 m"))))
    assert "from_scenes" not in fingerprint_inputs(project, "own")   # its renders stay current


def test_loops_and_malformed_values_from_other_scenes_do_not_stop_the_fingerprint(make_project: Any) -> None:
    scenes = [calculation("a", {"name": "x", "from_scene": "b"}), calculation("b", {"name": "x", "from_scene": "a"}),
              calculation("bad", {"name": "x", "from_scene": "gone.v"}, {"name": "y", "from_scene": 3}, "z"),
              {"id": "text", "type": "text_card", "duration": 2, "params": {"text": "x", "symbols": "a"}}]
    project = Project.load(make_project(minimal_config(scenes=scenes)))
    taken = {s.id: list(fingerprint_inputs(project, s.id).get("from_scenes", {})) for s in project.config.scenes}
    assert taken == {"a": ["b"], "b": ["a"], "bad": [], "text": []}


@pytest.mark.parametrize("transition", ["fade_color", "iris_in", "crossfade", "push"])
def test_a_scene_that_becomes_the_first_or_no_longer_is_goes_stale(make_project: Any, transition: str) -> None:
    def config(*ids: str, **own: Any) -> dict[str, Any]:
        scenes = [{"id": i, "type": "text_card", "duration": 2, "params": {"text": i}} for i in ids]
        return {"scenes": [{**s, **own} if s["id"] == "a" else s for s in scenes], "transition": transition}

    assert stale_after(make_project, config("opening", "a", "b"), config("a", "b")) == {"a"}
    assert stale_after(make_project, config("a", "b"), config("opening", "a", "b")) == {"a"}
    assert stale_after(make_project, config("opening", "a", "b"), config("a", "opening", "b")) == {"opening", "a"}
    own = {"transition": {"type": "fade_color"}}
    assert stale_after(make_project, config("opening", "a", "b", **own), config("a", "b", **own)) == set()


def test_only_the_videos_transition_records_whether_a_scene_is_the_first(make_project: Any) -> None:
    for transition in (None, "cut"):
        config = {"transition": transition} if transition else {}
        project = Project.load(make_project(minimal_config(**config)))
        assert "incoming" not in fingerprint_inputs(project, project.config.scenes[0].id)


def test_a_renamed_gene_makes_the_scenes_of_a_captioned_video_stale(make_project: Any, tmp_path: Path) -> None:
    """Captions write in italics the gene symbols any scene declares."""
    write_files(tmp_path, {"proj/extensions/loud.py": "from vidgen.api import overlay\nfrom vidgen.scenes.captions import Captions\n\n\n@overlay('loud')\nclass Loud(Captions):\n    pass\n"})

    def config(gene: str, *overlays: str) -> dict[str, Any]:
        pathway = {"nodes": [{"id": "g", "kind": "gene", "label": gene}], "edges": []}
        return {"scenes": [{"id": "talk", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": "The FOS gene."}]},
                           {"id": "path", "type": "pathway", "duration": 2, "params": pathway}],
                "extensions": ["extensions"], "overlays": [{"type": kind, **({"text": "v"} if kind == "watermark" else {})} for kind in overlays]}

    for captions in ("captions", "loud"):
        assert stale_after(make_project, config("FOS", captions), config("JUN", captions)) == {"talk", "path"}
        root = make_project(minimal_config(**config("FOS", captions)))
        outside = fingerprint_inputs(Project.load(root), "talk")
        project = Project.load(root)
        with extensions.project_session(project):
            assert fingerprint_inputs(project, "talk") == outside
        assert outside["overlays"]["genes"] == ["FOS"]
    assert stale_after(make_project, config("FOS", "watermark"), config("JUN", "watermark")) == {"path"}


def test_genes_of_an_extensions_scene_type_are_the_same_outside_a_session(make_project: Any, tmp_path: Path) -> None:
    """Also when the extension overrides a built-in type that is registered already; its code runs
    once, not once per scene."""
    write_files(tmp_path, {"proj/extensions/more.py": "from pathlib import Path\nfrom vidgen.api import scene\nfrom vidgen.scenes.pathway import PathwayScene\n\n"
                           f"with Path({str(tmp_path / 'loads')!r}).open('a', encoding='utf-8') as log:\n    log.write('x')\n\n\n"
                           "@scene('pathway', override=True)\nclass More(PathwayScene):\n    @classmethod\n"
                           "    def gene_symbols(cls, params):\n        return ['TP53']\n"})
    pathway = {"nodes": [{"id": "g", "kind": "gene", "label": "FOS"}], "edges": []}
    root = make_project(minimal_config(scenes=[{"id": sid, "type": "pathway", "duration": 2, "params": pathway} for sid in ("a", "b", "c")],
                                       extensions=["extensions"], overlays=[{"type": "captions"}]))
    extensions.load_builtins()
    project = Project.load(root)
    outside = [fingerprint_inputs(project, sid) for sid in ("a", "b", "c")]
    assert (tmp_path / "loads").read_text(encoding="utf-8") == "x"
    assert outside[0]["overlays"]["genes"] == ["TP53"]
    drawn = Project.load(root)
    with extensions.project_session(drawn):
        assert [fingerprint_inputs(drawn, sid) for sid in ("a", "b", "c")] == outside


CAPTIONS = {"type": "captions"}
LOGO = {"type": "watermark", "text": "v"}
NAME = {"overlays": {"name": {"type": "lower_third", "name": "Ada"}}}


def film(*overlays: dict[str, Any], a: str = "One two.", own: dict[str, dict[str, Any]] | None = None, **config: Any) -> dict[str, Any]:
    """The narrated scenes ``a`` (saying ``a``), ``b`` and ``c`` with captions and ``overlays``;
    ``own``: more keys of a scene, by its id."""
    texts = {"a": a, "b": "Three four.", "c": "Five six."}
    scenes = [{"id": i, "type": "text_card", "params": {"text": "x"}, "beats": [{"text": text}], **(own or {}).get(i, {})} for i, text in texts.items()]
    return {"scenes": scenes, "overlays": [CAPTIONS, *overlays], **config}


@pytest.mark.parametrize("transition", ["cut", "crossfade", "push"])
def test_an_edit_to_a_captioned_scene_leaves_the_scenes_after_it_current(make_project: Any, transition: str) -> None:
    longer = {"a": "One two three four five."}
    shared = {"transition": transition}
    assert stale_after(make_project, film(LOGO, **shared), film(LOGO, **longer, **shared)) == {"a"}
    named = {"own": {"c": NAME}}   # drawn in c, and in the end of b that a crossfade blends with it
    drawn = {"b", "c"} if transition == "crossfade" else {"c"}
    assert stale_after(make_project, film(**named, **shared), film(**longer, **named, **shared)) == {"a"} | drawn


@pytest.mark.parametrize(("transition", "drawn"), [("crossfade", {"a"}), ("push", set())])
def test_a_crossfade_draws_the_next_scenes_overlays(make_project: Any, transition: str, drawn: set[str]) -> None:
    for own, more in (({"b": NAME}, drawn), ({}, set())):   # a lower third may follow the edited scene c
        before, after = (film(own={**own, "c": c}, transition=transition) for c in ({}, {"chapter": "End"}))
        assert stale_after(make_project, before, after) == {"b", "c"} | more


def test_the_scene_after_the_next_counts_where_it_may_move_the_next_scenes_citation_card(make_project: Any) -> None:
    def config(show: str, chapter: dict[str, Any]) -> dict[str, Any]:
        own = {"b": {"references": [{"label": "X 2020", "doi": "10.1000/x"}]}, "c": chapter}
        return film(own=own, transition="crossfade", citations={"show": show})

    for show, moved in (("card", {"a"}), ("footer", set())):
        assert stale_after(make_project, config(show, {}), config(show, {"chapter": "End"})) == {"b", "c"} | moved


def test_the_speaker_before_a_scene_counts_for_its_first_tag(make_project: Any) -> None:
    voices = {name: {"voice_id": name} for name in ("ana", "ben")}
    ana, ben = ({"own": {"a": {"voice": name}, "b": {"voice": "ana"}, "c": {"voice": "ana"}}, "voices": voices} for name in ("ana", "ben"))
    assert stale_after(make_project, film(**ana), film(**ben)) == {"a", "b"}


LOUDER = "from vidgen.api import overlay\nfrom vidgen.scenes.captions import Captions\n\n\n@overlay({name})\nclass Louder(Captions):\n    pass\n"


@pytest.mark.parametrize(("overlay", "extension"), [
    ({**LOGO, "from": "a"}, ""),
    ({**LOGO, "to": 60}, ""),
    ({"type": "progress_bar"}, ""),
    ({"type": "louder"}, LOUDER.format(name="'louder'")),
    (LOGO, LOUDER.format(name="'captions', override=True")),
    ({"type": "citations"}, LOUDER.format(name="'citations'")),   # no built-in overlay type has this name
])
def test_an_overlay_that_may_follow_the_video_makes_every_scene_stale(make_project: Any, tmp_path: Path, overlay: dict[str, Any], extension: str) -> None:
    write_files(tmp_path, {"proj/extensions/louder.py": extension})
    shared = {"extensions": ["extensions"]}
    assert stale_after(make_project, film(overlay, **shared), film(overlay, a="One.", **shared)) == {"a", "b", "c"}
    extensions.load_builtins()
    root = tmp_path / "proj"
    outside = fingerprint_inputs(Project.load(root), "b")
    project = Project.load(root)
    with extensions.project_session(project):   # as the worker takes them
        assert fingerprint_inputs(project, "b") == outside


@pytest.mark.parametrize(("reads", "scenes"), [
    ("video_chapters(self.project)", {"a", "b", "c"}),
    ("film_timings(self.project)", {"a", "b", "c"}),
    ("self.project.config.scenes", {"a", "b", "c"}),
    ("self.project.voice_names()", {"a", "b", "c"}),
    ("self.project.config.theme", {"a"}),
])
def test_an_extension_that_may_read_the_whole_video_makes_every_captioned_scene_stale(
    make_project: Any, tmp_path: Path, reads: str, scenes: set[str],
) -> None:
    """Such as a scene type that lists the chapters with their start times."""
    write_files(tmp_path, {"proj/extensions/agenda.py": "from vidgen.api import *\nfrom vidgen.scenes.text_card import TextCard\n\n\n@scene('agenda')\n"
                           f"class Agenda(TextCard):\n    def construct(self):\n        self.shown = {reads}\n        super().construct()\n"})
    shared = {"extensions": ["extensions"], "own": {"b": {"type": "agenda"}}}
    assert stale_after(make_project, film(**shared), film(a="One.", **shared)) == scenes


def test_an_alignment_makes_only_its_scene_stale(make_project: Any) -> None:
    project = Project.load(make_project(minimal_config(**film(LOGO, own={"c": {"overlays": False}}))))
    assert stale(project, "audio/b_b1.align.json") == {"b"}
    assert stale(project, "audio/c_b1.align.json") == {"c"}   # an interrupting line starts by it, captions or not


SPEAKING = {"beats": [{"id": "o1", "text": "One two three."}]}


def aligned_project(make_project: Any, other: dict[str, Any], files: dict[str, str] | None = None, **config: Any) -> Project:
    """:func:`project_with` a narrated scene ``other`` whose beat ``o1`` has stored word times."""
    return project_with(make_project, {"audio/o1.align.json": "1", **(files or {})}, {"duration": None, **other}, **config)


@pytest.mark.parametrize(("before", "after", "scene", "changes"), [
    ({}, {"sfx_room": True, "room": "hall"}, {}, True),
    ({"sfx_room": True, "room": "car"}, {"sfx_room": True, "room": "hall"}, {}, True),
    ({"room": "car"}, {"room": "hall"}, {"sfx": [{"sound": "pop", "room": True}]}, True),
    ({"room": "car"}, {"room": "hall"}, {"beats": [{"text": "One.", "actions": [{"sfx": "pop", "room": True}]}]}, True),
    ({"room": "car"}, {"room": "hall"}, {"beats": [{"text": "One.", "actions": [{"gain": 1, "room": True, "sfx": "pop"}]}]}, True),   # sorted keys
    ({"room": "car"}, {"room": "hall"}, {"beats": [{"text": "One.", "actions": [{"sfx": "pop", "room": "yes"}]}]}, True),   # read as true
    ({"room": "car"}, {"room": "hall"}, {"beats": [{"text": "One.", "actions": [{"sfx": "pop", "room": "phone"}, {"sfx": "pop", "room": False}]}]}, False),
    ({}, {"sfx_room": True}, {"room": "hall"}, True),
    ({"room": "car"}, {"room": "hall"}, {"sfx": ["pop"]}, False),   # dry
    ({"room": "car"}, {"room": "hall"}, {"sfx": [{"sound": "pop", "room": "phone"}]}, False),
    ({}, {"sfx_room": True}, {"sfx": ["pop"]}, False),   # no room to sound in
    ({"sfx_room": True, "room": "car"}, {"sfx_room": True, "room": "hall"}, {"room": "phone"}, False),
])
def test_the_room_of_the_sound_effects_makes_their_scene_stale(
    make_project: Any, before: dict[str, Any], after: dict[str, Any], scene: dict[str, Any], changes: bool,
) -> None:
    configs = [{"scenes": [{"id": "s", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": "One."}], **scene}], "audio": audio} for audio in (before, after)]
    assert stale_after(make_project, *configs) == ({"s"} if changes else set())


def test_an_extension_may_play_sounds_in_the_scenes_room(make_project: Any, tmp_path: Path) -> None:
    write_files(tmp_path, {"proj/extensions/bell.py": "def ring(scene):\n    scene.sfx('bell', room=True)\n"})
    configs = [film(audio={"room": room}, extensions=["extensions"]) for room in ("car", "hall")]
    assert stale_after(make_project, *configs) == {"a", "b", "c"}


def test_a_plain_scene_records_no_rooms_and_no_word_times(make_project: Any) -> None:
    project = aligned_project(make_project, SPEAKING)
    assert not {"effect_rooms", "word_times"} & set(fingerprint_inputs(project, "other"))


@pytest.mark.parametrize(("other", "changes"), [
    ({"beats": [{"id": "o1", "text": "One two.", "actions": [{"highlight": "text", "at": "@two"}]}]}, True),
    ({"beats": [{"id": "o1", "text": "One two.", "sting": {"kind": "comic", "at": "@two"}}]}, True),
    ({"beats": [{"id": "o1", "text": "[laugh] One two."}]}, True),
    ({"beats": [{"id": "o1", "text": "One two."}, {"text": "No!", "interrupt": True}]}, True),
    ({**SPEAKING, "params": {"text": "One two", "highlight": ["two"]}}, True),
    ({**SPEAKING, "type": "web", "params": {"script": "page.js"}}, True),
    ({"beats": [{"id": "o1", "text": "One two.", "sting": {"kind": "comic", "at": 0.5}, "actions": [{"highlight": "text", "at": 0.5}]}]}, False),
    ({"beats": [{"id": "o1", "text": "One two."}, {"text": "No!", "interrupt": True, "overlap": 0.4}]}, False),
    ({"beats": [{"id": "o1", "text": "One two."}, {"text": "No!", "actions": [{"highlight": "text", "at": "@no"}]}]}, False),
])
def test_word_times_make_only_the_scene_they_time_stale(make_project: Any, other: dict[str, Any], changes: bool) -> None:
    project = aligned_project(make_project, other)
    assert stale(project, "audio/o1.align.json") == ({"other"} if changes else set())


@pytest.mark.parametrize("transition", ["cut", "crossfade"])
def test_an_interrupted_line_may_shorten_the_transition_before_its_scene(make_project: Any, transition: str) -> None:
    project = aligned_project(make_project, {"beats": [{"id": "o1", "text": "One."}, {"text": "No!", "interrupt": True}]}, transition=transition)
    assert stale(project, "audio/o1.align.json") == ({"other"} if transition == "cut" else {"shows", "other"})


@pytest.mark.parametrize(("code", "changes"), [
    ("from vidgen.api import beat_word_times\n", True),
    ("from vidgen.api import locate_word_anchor\n", True),
    ("from vidgen.api import film_timings\n", True),
    ("def mouth(scene):\n    return scene.beat_visemes(0)\n", True),
    ("WORDS = 3\n", False),
])
def test_an_extension_may_read_word_times(make_project: Any, code: str, changes: bool) -> None:
    project = aligned_project(make_project, SPEAKING, {"extensions/a.py": code}, extensions=["extensions"])
    assert stale(project, "audio/o1.align.json") == ({"other"} if changes else set())


@pytest.mark.parametrize(("config", "section"), [
    ({"overlays": [CAPTIONS]}, "overlays"),
    ({"characters": [{"name": "kit", "look": {}}]}, "visemes"),
])
def test_word_times_are_recorded_once(make_project: Any, config: dict[str, Any], section: str) -> None:
    on_word = {"beats": [{"id": "o1", "text": "One two.", "actions": [{"highlight": "text", "at": "@two"}]}]}
    project = aligned_project(make_project, on_word, **config)
    inputs = fingerprint_inputs(project, "other")
    assert "word_times" not in inputs and inputs[section]
    assert stale(project, "audio/o1.align.json") == {"other"}


def test_modules_that_only_write_files_or_sound_are_no_render_inputs() -> None:
    assert {"article.py", "audio_only.py", "player.py", "review.py", "transcripts.py"} <= NOT_RENDER_INPUTS


def test_the_limit_of_a_tts_run_makes_nothing_stale(make_project: Any) -> None:
    def fingerprints(**narration: Any) -> list[str]:
        project = project_with(make_project, {}, narration=narration)
        return [scene_fingerprint(project, scene.id) for scene in project.config.scenes]

    assert fingerprints(max_paid_chars=100) == fingerprints(max_paid_chars=0) == fingerprints()
    assert fingerprints(pad=1.0) != fingerprints()
