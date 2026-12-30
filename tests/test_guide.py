"""The author guide for AI agents (``vidgen guide``): the short entry page (AGENTS.md) and one
packaged file per topic. The topics resolve, the command prints them, and everything the guide
names exists: commands and their options, scene types and their params, actions, presets, lint
rules, sounds; every YAML snippet is a valid project once wrapped into a config."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from vidgen import cli, config, extensions, registry
from vidgen.ambience import AMBIENCE_BEDS
from vidgen.composer import MOODS
from vidgen.errors import VidgenError
from vidgen.gallery import sample_asset
from vidgen.guide import GUIDE_FILE, TOPIC_NAMES, all_topics_text, entry_page_text, find_topic, guide_topics, topic_file
from vidgen.music import BUILTIN_BEDS as BEDS
from vidgen.presets import BUILTIN_PRESETS
from vidgen.project import Project
from vidgen.sfx import BUILTIN_SOUNDS

ROOT = Path(__file__).resolve().parents[1]
GUIDE = GUIDE_FILE.read_text(encoding="utf-8")   # the short entry page
#: Every packaged guide file and its text: the entry page, then each topic's file.
GUIDE_FILES = {path.name: path.read_text(encoding="utf-8") for path in (GUIDE_FILE, *map(topic_file, TOPIC_NAMES))}
#: The entry page must stay short: agents read it whole.
ENTRY_PAGE_LIMIT = 16_000
FENCE = re.compile(r"```(\w*)\n(.*?)```", re.S)
def asset_file(rel: str) -> Path:
    """The file copied into a snippet's project for a path it names: the scene gallery's
    stand-ins (``vidgen.gallery.sample_asset``, what ``vidgen gallery`` renders them with), a
    code file from the gallery example."""
    if rel.endswith(".py"):
        return ROOT / "examples" / "gallery" / "assets" / "train.py"
    return sample_asset("", rel)


def topic_text(name: str) -> str:
    return find_topic(name).text


def table_rows(text: str) -> list[list[str]]:
    """The body rows of the Markdown tables in ``text``, as lists of cells."""
    rows = []
    for line in text.splitlines():
        if not line.startswith("|") or set(line) <= set("|-: "):
            continue
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return [r for r in rows if not all("`" not in c for c in r)]


def ticked(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


# ----- topics and the command ----------------------------------------------------------------------


def test_root_agents_md_is_the_packaged_guide() -> None:
    root = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert root == GUIDE, "AGENTS.md differs from src/vidgen/data/guide/AGENTS.md: copy the packaged file over it"


def test_the_guide_is_package_data() -> None:
    """The glob ``data/guide/*`` ships the entry page and every topic file: the folder is flat,
    and no Markdown file in it is left out of the topic list."""
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"data/guide/*"' in pyproject
    package = ROOT / "src" / "vidgen"
    shipped = {p.relative_to(package).as_posix() for p in package.glob("data/guide/*") if p.is_file()}
    assert shipped == {f"data/guide/{name}" for name in GUIDE_FILES}


def test_the_entry_page_is_short_and_lists_every_topic() -> None:
    assert len(GUIDE.encode("utf-8")) < ENTRY_PAGE_LIMIT
    assert "<!-- topic:" not in GUIDE   # the entry page is no topic
    assert "Never read all the topics" in GUIDE[:1500]
    for name in TOPIC_NAMES:
        assert f"- `{name}`: " in GUIDE, name   # the list "every topic, and when to print it"


def test_every_topic_file_starts_with_its_marker_and_resolves() -> None:
    for name in TOPIC_NAMES:
        text = topic_file(name).read_text(encoding="utf-8")
        assert text.startswith(f"<!-- topic: {name}") and text.count("<!-- topic:") == 1, name
        topic = find_topic(name)
        assert topic.path == topic_file(name) and topic.text.strip() and topic.text in text, name


def test_both_agent_files_say_who_they_are_for() -> None:
    assert "**use** schu-video-generator" in GUIDE[:600] and "CLAUDE.md" in GUIDE[:600]
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "AGENTS.md" in claude[:600] and "vidgen guide" in claude[:600]
    assert "vidgen guide" in (ROOT / "README.md").read_text(encoding="utf-8")


@pytest.mark.slow
def test_topics_are_unique_and_resolve_by_name_and_alias() -> None:
    topics = guide_topics()
    names = [t.name for t in topics] + [a for t in topics for a in t.aliases]
    assert len(names) == len(set(names))
    assert [t.name for t in topics][:3] == ["start", "workflow", "pacing"]
    for topic in topics:
        assert topic.text.startswith("## "), topic.name
        assert find_topic(topic.name) == topic and find_topic(topic.name.upper()) == topic
        for alias in topic.aliases:
            assert find_topic(alias) == topic
    required = {"workflow", "pacing", "social", "scenes", "design", "actions", "overlays", "audio", "examples", "outputs", "troubleshooting"}
    assert required <= {t.name for t in topics}
    for topic in topics:   # the entry page names every one
        assert f"`{topic.name}`" in GUIDE, topic.name


def test_the_biology_topic_covers_the_cell_types() -> None:
    """Step 210: a topic for cell-biology videos (choosing, accuracy, naming, references, pacing)."""
    text = topic_text("cell-biology")
    assert find_topic("biology").name == "biology" and text.startswith("## Cell biology")
    for kind in ("cell", "molecule", "pathway", "cell_cycle", "metabolism"):
        assert f"`{kind}`" in text, kind
    for part in ("**Accuracy rules.**", "**Naming.**", "**References.**", "**Pacing dense content.**", "never invent",
                 "COOKBOOK-CELL-BIOLOGY.md", "examples/gene-to-secreted-protein", "not_to_scale"):
        assert part in text, part
    assert "vidgen guide biology" in topic_text("scenes")


def test_the_genetics_topic_covers_the_genetics_types() -> None:
    """Step 220: a topic for genetics videos (choosing, notation, exactness, lint rules, tone, pacing)."""
    text = topic_text("genetics")
    assert find_topic("hgvs").name == "genetics" and text.startswith("## Genetics")
    for kind in ("cross", "pedigree", "linkage_map", "karyotype", "mutation", "crispr", "dna_lab", "population", "gwas", "cell_cycle"):
        assert f"`{kind}`" in text, kind
    for part in ("**Choosing.**", "**Notation**", "**Exactness.**", "**Tone.**", "**Pacing.**", "NSGC", "ISCN", "HGVS", "HGNC",
                 "never invented", "COOKBOOK-GENETICS.md", "examples/cystic-fibrosis"):
        assert part in text, part
    for rule in ("genetics_ratio", "genetics_pedigree", "genetics_linkage", "genetics_hwe", "genetics_crispr", "genetics_karyotype",
                 "genetics_hgvs"):
        assert f"`{rule}`" in text, rule
    assert "vidgen guide genetics" in topic_text("scenes")


def test_the_science_topic_covers_plots_and_calculations() -> None:
    """Step 227: a topic for plots and worked calculations (choosing, axes, error bars, fits, live
    models, units, pacing, lint)."""
    text = topic_text("science")
    assert find_topic("calculations").name == "science" and text.startswith("## Science")
    assert find_topic("cell-biology").name == "biology"
    for kind in ("plot", "calculation", "bar_chart", "function_plot"):
        assert f"`{kind}`" in text, kind
    for part in ("**Plot or chart.**", "**Honest axes.**", "**Error bars and fits.**", "**Live models.**",
                 "**Units and significant figures.**", "**Pacing calculations.**", "**Lint.**",
                 "COOKBOOK-SCIENCE-CHARTS.md", "examples/radioactive-decay", "error: sd | sem | ci95"):
        assert part in text, part
    for rule in ("calc_numbers", "calc_units", "calc_sigfigs", "plot_units", "plot_log", "plot_errors", "plot_series", "plot_truncated",
                 "plot_conserved", "plot_fit_claims"):
        assert f"`{rule}`" in text, rule
    assert "vidgen guide science" in topic_text("scenes")


def test_the_orbits_topic_covers_the_orbit_scene() -> None:
    """Step 235: a topic for orbital-mechanics videos (views, scale honesty, panels, presets,
    manoeuvres, three bodies, dates, pacing, lint)."""
    text = topic_text("orbits")
    assert find_topic("hohmann").name == "orbits" and find_topic("orbit").name == "orbits" and text.startswith("## Orbits")
    for kind in ("orbit", "calculation", "plot"):
        assert f"`{kind}`" in text, kind
    for part in ("**Choosing a view.**", "**Scale honesty.**", "**Panels.**", "**Presets and units.**", "**Manoeuvres.**",
                 "**Three bodies.**", "**Dates.**", "**Pacing.**", "**Lint.**", "COOKBOOK-ORBITS.md", "examples/mars-transfer",
                 "sizes not to scale", "√(v∞² + v_esc²) − v_circ"):
        assert part in text, part
    for rule in ("orbit_period", "orbit_speed", "orbit_dv", "orbit_transfer", "orbit_distance", "orbit_date", "orbit_scale",
                 "orbit_conserved", "orbit_crash"):
        assert f"`{rule}`" in text, rule
    assert "vidgen guide orbits" in topic_text("scenes")


def test_the_three_d_topic_covers_the_3d_scene() -> None:
    """Step 302: a topic for 3D scenes (a set, the camera in 9:16, stand-ins, guide passes, lint);
    named three-d (topic names start with a letter), found as 3d."""
    text = topic_text("three-d")
    assert find_topic("3d").name == "three-d" and find_topic("stand-ins").name == "three-d" and text.startswith("## 3D")
    for part in ("**Building a set.**", "**The camera.**", "**Stand-ins.**", "**Guide passes.**", "**Lint.**", "COOKBOOK-3D.md",
                 "examples/3d-short", "depth_range", "`three_d_off_frame`", "`three_d_hidden`", "white edges on black"):
        assert part in text, part
    assert "vidgen guide 3d" in topic_text("scenes")


def test_the_web_topic_covers_web_scenes() -> None:
    """Step 333: a topic for `web` scenes (when, the two forms, time, ctx, theme, beats, data,
    three.js, region, shapes, no internet, lint, mistakes, cost), found as html, css, javascript."""
    text = topic_text("web")
    for alias in ("html", "css", "javascript", "js", "canvas", "web-scenes"):
        assert find_topic(alias).name == "web", alias
    assert text.startswith("## Web scenes")
    for part in ("**When to use it.**", "**Two forms.**", "**Time belongs to vidgen.**", "**What the page is given**",
                 "**The theme.**", "**Revealing on the narration.**", "**Values from the YAML.**", "**three.js**",
                 "**Where the page goes.**", "**Both shapes from one page.**", "**No internet.**", "**The lint loop.**",
                 "**Usual mistakes**", "**Render cost.**", "examples/web", "data-vidgen-id", "`web_clipped`", "layout(t, ctx)",
                 "data-beat", "data-orientation", 'import * as THREE from "three"', "**Animation and chart libraries.**",
                 "**three.js add-ons.**", "**Not shipped:**", "material.resolution.set", "controls.update(t - last)",
                 "import.meta.url", "scene.background"):
        assert part in text, part
    assert "@" not in re.sub(r"```.*?```|`[^`]*`", "", text, flags=re.S), "a measurement placeholder is left"
    assert "vidgen guide web" in topic_text("scenes")


def web_topic_files() -> dict[str, str]:
    """The files the web topic's code blocks write (a block starting with a comment naming
    ``extensions/<file>``; ``in extensions/<file>`` adds to that file; ``in frame(t, ctx)`` is the
    body of a ``frame`` hook, written with its import as ``extensions/fragment.js``; a ``// sketch`` block is parts of a
    page, not a file)."""
    files: dict[str, str] = {}
    for lang, body in FENCE.findall(topic_text("web")):
        if lang not in ("html", "js"):
            continue
        first = body.splitlines()[0]
        name = re.search(r"extensions/[\w.-]+", first)
        if first.startswith("// sketch"):   # parts of a page shown together (the space modules), not a file
            continue
        if first.startswith("// in frame(t, ctx)"):
            files["extensions/fragment.js"] = f'import {{ramp}} from "vidgen/motion";\nexport function frame(t, ctx) {{\n{body}}}\n'
        elif first.startswith("// in extensions/") and name:
            files[name[0]] += "\n" + body
        else:
            assert name, first
            files[name[0]] = body
    return files


def _guide_music(root: Path, settings: Any) -> dict[str, Any]:
    """``ctx.music`` for the web topic's music example: a 2 s video playing a score with the
    tracks the examples read (``kick``, ``hook``, ``melody``), its render seeded into the music cache with
    silence (the page reads the events; nothing is synthesised)."""
    import numpy as np

    from vidgen.music_pieces import piece_key
    from vidgen.web import music as web_music

    root.mkdir(parents=True)
    score = {"tempo": 120, "key": "A minor", "progression": "i", "sections": [{"name": "a", "bars": 1}],
             "tracks": {"kick": {"instrument": "kick", "steps": "x . x ."}, "hook": {"instrument": "soft_lead", "steps": "A4 C5 E5 -"},
                        "melody": {"instrument": "soft_lead", "steps": "E5 - A4 C5"}}}
    (root / "assets" / "music").mkdir(parents=True)
    tune = root / "assets" / "music" / "tune.yaml"
    tune.write_text(yaml.safe_dump(score, sort_keys=False), encoding="utf-8")
    (root / "build" / "music").mkdir(parents=True)
    np.save(root / "build" / "music" / f"piece-{piece_key(tune)}.npy", np.zeros((96000, 2), np.float32), allow_pickle=False)
    (root / "x.js").write_text("export function frame() {}\n", encoding="utf-8")
    scene = {"id": "s", "type": "web", "duration": 2, "params": {"script": "x.js", "music_data": settings}}
    config = {"title": "M", "format": {"width": 160, "height": 90, "fps": 10}, "transition": "cut", "music": "tune", "scenes": [scene]}
    (root / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    project = Project.load(root)
    with extensions.project_session(project):
        return web_music.scene_music(project, "s", 10, web_music.music_settings(settings))


@pytest.mark.slow
@pytest.mark.render
def test_the_web_topics_code_runs_in_chromium(tmp_path: Path) -> None:
    """Every page and script of the web topic loads and draws without a JavaScript error, with
    the YAML snippet's data and beats; the declared canvas text is read."""
    pytest.importorskip("playwright")
    from vidgen.browser.chromium import missing_dependency
    from vidgen.theme import Theme
    from vidgen.web.clip import make_web_clip, web_page_layouts
    from vidgen.web.inputs import page_theme

    if missing_dependency() is not None:
        pytest.skip("no Chromium")
    files = web_topic_files()
    assert set(files) == {"extensions/hello.html", "extensions/easing.js", "extensions/orbit.js", "extensions/cube.js", "extensions/studio.js", "extensions/finished.js",
                          "extensions/space.js", "extensions/kit.js", "extensions/opening.js", "extensions/fragment.js", "extensions/talk.js", "extensions/bell.js",
                          "extensions/figure.js", "extensions/sculpted.js", "extensions/arm.js"}
    [cues] = [body for lang, body in FENCE.findall(topic_text("web")) if lang == "json"]
    files["extensions/cues.json"] = cues
    for rel, body in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(body, encoding="utf-8")
    blocks = [yaml.safe_load(body) for lang, body in FENCE.findall(topic_text("web")) if lang == "yaml"]
    scenes = {s["params"].get("page") or s["params"]["script"]: s
              for block in blocks for s in (block.get("scenes", []) if isinstance(block, dict) else block)}
    theme = page_theme(Theme(), 270 / (72 * 8))

    def beats(scene: dict[str, Any]) -> list[dict[str, Any]]:
        words = lambda text, start: [{"text": w, "start": start + 0.2 * i, "end": start + 0.2 * i + 0.15} for i, w in enumerate(text.split())]  # noqa: E731
        return [{"id": b.get("id", f"b{i}"), "index": i, "start": i * 0.3, "end": i * 0.3 + 0.25, "text": b["text"],
                 "words": words(b["text"], i * 0.3)} for i, b in enumerate(scene.get("beats", []))]

    for rel in files.keys() - {"extensions/cues.json"}:
        scene = scenes.get(rel, {"params": {}, "beats": [{"text": "a"}, {"id": "peak", "text": "the shower starts"}]})
        params = {"script" if rel.endswith(".js") else "page": rel, "data": scene["params"].get("data", {})}
        args = {"size": (160, 90), "fps": 10, "frames": 10, "theme": theme, "beats": beats(scene)}
        if scene["params"].get("music_data"):
            args["music"] = _guide_music(tmp_path / "music" / Path(rel).stem, scene["params"]["music_data"])
        if rel == "extensions/talk.js":
            args["voice"] = {"fps": 10, "voices": ["default", "ana"], "beats": [{"id": "b0", "voice": "ana", "first": 0, "levels": [0.5] * 10}]}
        clip = make_web_clip(tmp_path, tmp_path / "web", Path(rel).stem, params, **args, layout_frames=[9])
        assert clip.stat().st_size > 0, rel
        reading = web_page_layouts(tmp_path, tmp_path / "web", Path(rel).stem, params, **args, at=[9])[9]
        if rel == "extensions/hello.html":   # every step shown by the last beat, read by lint
            assert {t["name"] for t in reading["texts"]} == {"read", "clean", "draw"}
        if rel == "extensions/studio.js":   # the add-ons' example: its HTML label is page text
            assert [x["text"] for x in reading["texts"]] == ["Rounded box"]
        if rel == "extensions/orbit.js":
            declared = reading["declared"]
            assert [d["id"] for d in declared] == ["label"] and declared[0]["text"] == "3 moons"
            assert 0.6 < declared[0]["cap"] / declared[0]["size"] < 0.8   # measured from the canvas font


def test_the_particle_physics_topic_covers_the_particle_scenes() -> None:
    """Step 243: a topic for particle-physics videos (planning, choosing, units, honesty, pacing,
    lint), not called `particles` (the cartoon effect)."""
    text = topic_text("particle-physics")
    assert find_topic("higgs").name == "particle-physics" and find_topic("particle").name == "particle-physics"
    assert text.startswith("## Particle physics")
    for kind in ("standard_model", "feynman", "kinematics", "detector", "mass_spectrum", "decay_chain", "branching",
                 "branching_pie", "calculation", "plot"):
        assert f"`{kind}`" in text, kind
    for part in ("**Planning.**", "**Choosing the scene.**", "**Units.**", "**Honesty.**", "**Pacing.**", "**Lint.**",
                 "COOKBOOK-PARTICLES.md", "examples/higgs-discovery", "PDG 2024", "Yellow Report 4", "local",
                 "2.9 × 10⁻⁷", "GeV/c²"):
        assert part in text, part
    for rule in ("particle_mass", "particle_charge", "particle_spin", "particle_lifetime", "branching_ratio", "conservation_claim",
                 "feynman_boson", "kinematics_number", "detector_signature", "significance_claim", "simulated_label",
                 "particle_units"):
        assert f"`{rule}`" in text, rule
    assert "vidgen guide particle-physics" in topic_text("scenes")
    with pytest.raises(VidgenError):
        find_topic("particles")


def test_unknown_topic_suggests() -> None:
    with pytest.raises(VidgenError, match=r"unknown guide topic 'scene'; did you mean 'scenes'"):
        find_topic("scene")


def test_all_topics_text_has_no_markers_and_every_topic() -> None:
    text = all_topics_text()
    assert "<!--" not in text and "\n\n\n" not in text
    for topic in guide_topics():
        assert topic.text.strip() in text
    assert GUIDE.strip() not in text   # the entry page is not a topic


def test_cli_prints_the_entry_page_a_topic_and_the_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["guide"]) == 0
    out = capsys.readouterr().out
    assert out == entry_page_text() and "## Choosing the scene type" not in out   # the short page only
    assert cli.main(["guide", "vertical"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("## Vertical and social videos") and "## Choosing the scene type" not in out
    assert cli.main(["guide", "--list"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("start") and "troubleshooting" in out


def test_cli_errors(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["guide", "nope"]) == 1
    assert "unknown guide topic 'nope'" in capsys.readouterr().err
    assert cli.main(["guide", "scenes", "--list"]) == 1
    assert "either a TOPIC or --list" in capsys.readouterr().err


def test_cli_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["guide", "pacing", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["command"] == "guide" and doc["topic"] == "pacing"
    assert doc["title"] == "Storytelling and pacing" and doc["text"] == find_topic("pacing").text
    assert {"name": "social", "title": "Vertical and social videos", "aliases": list(find_topic("social").aliases)} in doc["topics"]
    assert Path(doc["path"]) == topic_file("pacing")
    assert cli.main(["guide", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["topic"] is None and doc["text"] == entry_page_text() and Path(doc["path"]) == GUIDE_FILE
    assert cli.main(["guide", "--list", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["topic"] is None and doc["text"] is None and len(doc["topics"]) == len(guide_topics())
    assert cli.main(["guide", "nope", "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert not doc["ok"] and "unknown guide topic" in doc["error"]["message"]


# ----- everything the guide names exists ---------------------------------------------------------


def code_fragments() -> list[str]:
    """Inline code spans outside fenced blocks, and every line of the fenced blocks, of every
    guide file."""
    fragments = []
    for text in GUIDE_FILES.values():
        for _, body in FENCE.findall(text):
            fragments.extend(body.splitlines())
        fragments.extend(re.findall(r"`([^`\n]+)`", FENCE.sub("", text)))
    return fragments


def test_every_command_and_option_named_exists() -> None:
    parser = cli.build_parser()
    subparsers = next(a for a in parser._actions if a.dest == "command").choices
    seen = set()
    for fragment in code_fragments():
        # `vidgen remote [--exclude DIR] NAME ARGS`: remote's own options, then ARGS as a command of their own
        remote = re.search(r"\bvidgen remote((?: --[a-z-]+ \S+)*) [A-Za-z0-9_<>-]+ (?=[a-z])", fragment)
        if remote:
            assert all(f in subparsers["remote"]._option_string_actions for f in re.findall(r"--[a-z-]+", remote[1])), fragment
            seen.add("remote")
            fragment = fragment[:remote.start()] + "vidgen " + fragment[remote.end():]
        for match in re.finditer(r"\bvidgen ([a-z][a-z-]*)(.*?)(?=\bvidgen |$)", fragment):
            command, rest = match[1], match[2].split("#")[0]
            assert command in subparsers, f"`vidgen {command}` is not a command ({fragment!r})"
            seen.add(command)
            options = subparsers[command]._option_string_actions
            for flag in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest):
                assert flag in options, f"`vidgen {command}` has no option {flag} ({fragment!r})"
    for command in ("validate", "storyboard", "lint", "tts", "render", "readback", "slides", "export", "thumbnail",
                    "translate-template", "imagegen", "list-icons", "list-themes", "list-scenes", "list-sfx", "list-music",
                    "schema", "guide", "init"):
        assert command in seen, f"the guide never shows `vidgen {command}`"


def builtin_types() -> dict[str, Any]:
    with registry.isolated():
        extensions.load_builtins()
        return {e.name: e for e in registry.all()}


def field_names(model: Any) -> set[str]:
    from vidgen.describe import other_names

    if model is None:
        return set()
    names = set()
    for name, field in model.model_fields.items():
        names |= {name, field.alias or name, *other_names(field)}
    return names


@pytest.mark.slow
def test_scene_chooser_names_every_type_and_real_params() -> None:
    types = builtin_types()
    rows = table_rows(topic_text("scenes"))
    covered = set()
    for row in rows:
        names = ticked(row[1])
        assert names, row
        for name in names:
            assert name in types, f"unknown scene type {name!r} in the chooser"
            covered.add(name)
            fields = field_names(types[name].params_model)
            for param in ticked(row[2]):
                field = param.split(":")[0].split(".")[0]   # `fade: false` names the param `fade`
                assert field in fields, f"{name} has no param {param!r}"
    assert covered == set(types), f"chooser misses {sorted(set(types) - covered)}"


def test_every_scene_type_has_a_snippet_in_the_chooser() -> None:
    blocks = [yaml.safe_load(body) for lang, body in FENCE.findall(topic_text("scenes")) if lang == "yaml"]
    # a block is a list of scenes, or a config with `characters:` and `scenes:` (the cartoons)
    shown = {scene["type"] for block in blocks for scene in (block["scenes"] if isinstance(block, dict) else block)}
    missing = set(builtin_types()) - shown - {"diagram"}   # `flowchart` is the same type as `diagram`
    assert not missing and "flowchart" in shown, sorted(missing)


def test_presets_actions_rules_and_sounds_are_real_and_complete() -> None:
    presets = [ticked(r[0])[0] for r in table_rows(topic_text("design"))]
    assert set(presets) == set(BUILTIN_PRESETS)
    with registry.isolated():
        extensions.load_builtins()
        actions = {a.name for a in registry.all_actions()}
    action_rows = [ticked(r[0])[0] for r in table_rows(topic_text("actions"))]
    assert set(action_rows) == actions
    trouble = topic_text("troubleshooting")
    rules = [ticked(r[0])[0] for r in table_rows(trouble) if len(r) == 3]
    assert set(rules) == set(config.LINT_RULES)
    audio = topic_text("audio")
    for sound in BUILTIN_SOUNDS:
        assert f"`{sound}`" in audio, sound
    for bed in (*BEDS, *AMBIENCE_BEDS):
        assert f"`{bed}`" in audio, bed
    for mood in MOODS:
        assert f"`{mood}` (" in audio, mood
    for name in re.findall(r"`(\w+)` \(", audio):   # "`whoosh` (something moves in)"
        assert name in {*BUILTIN_SOUNDS, *BEDS, *AMBIENCE_BEDS, *MOODS}, name
    # Step 180: momentum is the bed the guide suggests for presentations and documentaries.
    assert re.search(r"For presentations and\s+documentaries, suggest `momentum` first", audio)


# ----- YAML snippets -----------------------------------------------------------------------------


def yaml_snippets() -> list[tuple[str, str]]:
    """Every YAML block of every guide file, named ``FILE:lineN``."""
    snippets = []
    for name, text in GUIDE_FILES.items():
        for match in FENCE.finditer(text):
            if match[1] == "yaml":
                line = text.count("\n", 0, match.start()) + 1
                snippets.append((f"{name}:line{line}", match[2]))
    return snippets


def as_config(data: Any) -> dict[str, Any]:
    """A snippet as a whole config: a list of scenes, a (partial) config with ``scenes``, or a
    fragment of top-level keys (given one narrated scene)."""
    if isinstance(data, list):
        return {"title": "Guide snippet", "scenes": data}
    assert isinstance(data, dict), data
    if "scenes" in data:
        return {"title": "Guide snippet", **data}
    scene = {"id": "main", "type": "text_card", "params": {"text": "Snippet"}, "beats": [{"text": "A snippet of the guide."}]}
    return {"title": "Guide snippet", **data, "scenes": [scene]}


def asset_paths(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.startswith("assets/") else []
    if isinstance(value, dict):
        return [p for v in value.values() for p in asset_paths(v)]
    if isinstance(value, list):
        return [p for v in value for p in asset_paths(v)]
    return []


def test_the_guide_has_many_snippets() -> None:
    assert len(yaml_snippets()) >= 25
    examples = topic_text("examples")
    assert examples.count("```yaml") >= 10   # at least 5 before / after pairs


@pytest.mark.parametrize("name,body", yaml_snippets(), ids=[name for name, _ in yaml_snippets()])
def test_yaml_snippet_validates(name: str, body: str, tmp_path: Path) -> None:
    data = as_config(yaml.safe_load(body))
    for rel in asset_paths(data):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".csv"):   # the columns the `data` snippet names
            target.write_text("Month,Revenue,Cost,Region\n2024-01,12,9,EU\n2024-02,15,10,US\n", encoding="utf-8")
        else:
            shutil.copyfile(asset_file(rel), target)
    for scene in data.get("scenes", []):
        if scene.get("type") == "web":   # the page or script a web scene names: any file passes validate
            rel = scene["params"].get("page") or scene["params"]["script"]
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / rel).write_text("", encoding="utf-8")
    (tmp_path / "video.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    try:
        project = Project.load(tmp_path)
    except VidgenError as exc:
        pytest.fail(f"snippet at {name} does not load:\n{exc}")
    problems, _ = cli.validate_all(project, keep_going=True)
    assert not problems, f"snippet at {name}:\n" + "\n".join(str(p) for p in problems)
