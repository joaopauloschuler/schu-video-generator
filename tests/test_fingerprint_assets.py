"""Which files under ``assets/`` (``vidgen.render.asset_use``), voices and lint settings make which
scenes stale. No rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_files
from vidgen import extensions, registry
from vidgen.imagegen import GenerateImage, image_request
from vidgen.imagegen.received import RECEIVED_DIR
from vidgen.project import Project
from vidgen.render.asset_use import PAGE_TYPES
from vidgen.render.fingerprint import fingerprint_inputs, scene_fingerprint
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
def test_kept_image_replies_make_nothing_stale(make_project: Any, folder: str) -> None:
    project = project_with(make_project, {})
    for name in (".gitignore", "0123456789abcdef.json"):
        assert stale(project, f"assets/{folder}/{RECEIVED_DIR}/{name}") == set()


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
