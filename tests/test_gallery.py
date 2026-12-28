"""The scene gallery (``vidgen gallery``): every scene type has a sample (the
guide's snippet), the committed ``docs/gallery`` lists every type and shows the current
samples, and the command renders a few types at a tiny size."""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path

import pytest
from PIL import Image

from vidgen import cli, extensions, gallery, registry
from vidgen.errors import VidgenError
from vidgen.project import Project

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "gallery"
#: What the committed gallery may weigh (stills + GIFs + pages), see HANDOFF.md Steps 57 and 182
#: (8 MB until the showcases came: 16 GIFs and 16 stills, about 2.8 MB); Step 210 saved the stills
#: as palette PNGs (3.0 -> 1.2 MB) to make room for the five cell-biology showcases. Step 216:
#: the budget grows by what the entries still to come need — Phase V adds nine
#: genetics types and a showcase, each entry at most ENTRY_MAX — so 10 MB (full at Step 215) +
#: 8 entries after Step 216 × 0.36 MB ≈ 13 MB; every entry is held to ENTRY_MAX. Step 235: 13 → 15 MB for Phase X's "Orbital mechanics" section — the `orbit` entry (0.34 MB) and
#: two showcases (0.33 MB each) took the gallery to 13.6 MB; the rest is room for about three more
#: entries. Lossless GIF re-optimisation saved about 10 % on some files but is not what `vidgen
#: gallery` writes (the next regeneration would undo it), so the budget grew instead; ENTRY_MAX and
#: gallery.CLIP_MAX_BYTES are unchanged. Step 241: 15 → 16.5 MB for Phase Y — its four
#: data types (mass_spectrum, decay_chain, branching, branching_pie; 0.10–0.33 MB each) took the
#: gallery to 15.4 MB; the rest is room for Step 243's showcase and one more entry; ENTRY_MAX and the
#: GIF cap are unchanged. Step 243: the `higgs_diphoton` showcase (0.32 MB) took it to 15.7 MB, within
#: the budget. Step 378: 16.5 → 17 MB for Phase AN's `space` entry (0.31 MB: a star field under a
#: moving camera, its GIFs held to gallery.CLIP_NOISY_MAX_BYTES and its stills to gallery.STILL_MAX_BYTES);
#: ENTRY_MAX and the GIF cap are unchanged. Step 379: the entries of types drawn in
#: headless Chromium (`3d`, `web`, `space`: 0.6 MB) moved to the web gallery, docs/gallery/web, with
#: a budget of its own (WEB_BUDGET); the main gallery (16.1 MB without web/) is back to 16.5 MB. 17 MB: room for `quiz` (0.17 MB) and one or two more entries.
#: 17.5 MB: `excerpt` (Step 602) and two or three more entries.
#: 18 MB: `chat` (0.3 MB) and one more entry.
BUDGET = 18_000_000
#: The web gallery (docs/gallery/web, Step 379) and what it may weigh: 0.6 MB at Step 379, room for
#: the web entries of Phase AO and after, each held to ENTRY_MAX as the main gallery's.
WEB_DOCS = DOCS / gallery.WEB_FOLDER
WEB_BUDGET = 20_000_000
#: What one entry may weigh: its two GIFs (each at most gallery.CLIP_MAX_BYTES), two stills and its
#: page. The heaviest entries before Step 216 weighed 0.33 MB (cross, cell, rainy_evening).
ENTRY_MAX = 360_000


@functools.cache
def builtin_gallery() -> list[gallery.GalleryType]:
    with registry.isolated():
        extensions.load_builtins()
        return gallery.gallery_types(None)


@functools.cache
def web_showcases() -> frozenset[str]:
    """The showcases of the web gallery (none at Step 379)."""
    with registry.isolated():
        extensions.load_builtins()
        return frozenset(s.name for s in gallery.SHOWCASES if gallery.is_web_showcase(s))


def folder_of(web: bool) -> Path:
    """The committed gallery an entry is in."""
    return WEB_DOCS if web else DOCS


#: Built-in types whose gallery entry is still to be rendered (see tasklist.md).
GALLERY_PENDING: dict[str, str] = {"levels": "the budget of docs/gallery is spent", "ranges": "the budget of docs/gallery is spent", "waterfall": "the budget of docs/gallery is spent", "box_plot": "the budget of docs/gallery is spent", "image_compare": "the budget of docs/gallery is spent", "terminal_compare": "Step 479 follow-up"}


def committed_gallery() -> list[gallery.GalleryType]:
    """The types the committed docs/gallery shows (every built-in but those of :data:`GALLERY_PENDING`)."""
    return [t for t in builtin_gallery() if t.name not in GALLERY_PENDING]


@pytest.mark.slow
def test_every_builtin_type_has_a_sample_from_the_guide() -> None:
    types = builtin_gallery()
    with registry.isolated():
        extensions.load_builtins()
        names = registry.names()
    assert sorted(t.name for t in types) == names
    for t in types:
        if t.alias_of is not None:
            assert t.sample is None and t.alias_of in names
            continue
        assert t.sample is not None, f"{t.name} has no snippet in the guide's scenes topic"
        assert t.sample.origin == "guide" and t.sample.config["type"] == t.name
        assert t.sample.group, t.name
    assert {t.name: t.alias_of for t in types}["flowchart"] == "diagram"


def test_samples_prefer_a_real_picture_and_name_shipped_files() -> None:
    samples = gallery.guide_samples()
    assert "path" in samples["image"].config["params"]   # not the generate: placeholder snippet
    for sample in samples.values():
        for value in gallery.strings_in(sample.config.get("params", {})):
            if value.startswith("assets/"):
                assert gallery.sample_asset(sample.type, value).is_file(), value
    with pytest.raises(VidgenError, match="no sample file"):
        gallery.sample_asset("code", "assets/train.py")


@pytest.mark.slow
def test_a_config_snippet_brings_its_characters() -> None:
    stage = gallery.guide_samples()["stage"]
    assert stage.group == "cartoons" and stage.config["type"] == "stage"
    assert {c["name"] for c in stage.characters} == {c["name"] for c in stage.config["params"]["characters"]}
    assert stage.yaml.startswith("characters:") and "type: stage" in stage.yaml   # the page shows the whole config
    config = gallery.work_config(builtin_gallery(), None, None)
    assert [c["name"] for c in config["characters"]] == [c["name"] for c in stage.characters]
    assert gallery._config_snippet("# data\n- id: a\n  type: stat\n") is None


def test_snippet_items_keep_the_guide_text() -> None:
    group, items = gallery._snippet_items("# data\n- id: a\n  type: stat\n- id: b\n  type: pie\n  params: {x: 1}\n")
    assert group == "data"
    assert items == ["- id: a\n  type: stat\n", "- id: b\n  type: pie\n  params: {x: 1}\n"]


@pytest.mark.slow
def test_chooser_uses_cover_every_type() -> None:
    uses = gallery.chooser_uses()
    for t in builtin_gallery():
        assert uses.get(t.name), t.name
    assert uses["pie"].startswith("parts of a whole")


@pytest.mark.slow
def test_rendered_names() -> None:
    types = builtin_gallery()
    assert gallery.rendered_names(types, ["flowchart", "pie"]) == [n for n in (t.name for t in types) if n in ("diagram", "pie")]
    assert "flowchart" not in gallery.rendered_names(types, None)
    assert gallery.rendered_names(types, ["iso_lamp", "pie"]) == ["pie"]     # a showcase is not a type
    assert [s.name for s in gallery.rendered_showcases(["iso_lamp", "pie"])] == ["iso_lamp"]
    assert gallery.rendered_showcases(None) == list(gallery.SHOWCASES)
    with registry.isolated():
        extensions.load_builtins()
        with pytest.raises(VidgenError, match="unknown scene type 'piechart'"):
            gallery.rendered_names(types, ["piechart"])


# ----- showcases ---------------------------------------------------------------------------------


@pytest.mark.slow
def test_showcases_are_whole_valid_configs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import yaml

    with registry.isolated():
        extensions.load_builtins()
        types = set(registry.names())
    groups = {t.sample.group for t in builtin_gallery() if t.sample is not None}
    names = [s.name for s in gallery.SHOWCASES]
    assert len(set(names)) == len(names) and not set(names) & types
    assert sorted(p.stem for p in gallery.SHOWCASES_DIR.glob("*.yaml")) == sorted(names)
    assert {s.section for s in gallery.SHOWCASES} == {"cartoons", "isometric cartoons", "cell biology", "orbital mechanics",
                                                      "particle physics", "pictures and media"}
    assert {s.config()["scenes"][0]["type"] for s in gallery.SHOWCASES if s.section == "pictures and media"} == {"space"}   # Step 393: in the web gallery
    assert {s.config()["scenes"][0]["type"] for s in gallery.SHOWCASES if s.section == "orbital mechanics"} == {"orbit"}
    assert {s.config()["scenes"][0]["type"] for s in gallery.SHOWCASES if s.section == "particle physics"} == {"detector"}
    cell_types = {"cell", "molecule", "pathway", "cell_cycle", "metabolism"}
    assert {s.config()["scenes"][0]["type"] for s in gallery.SHOWCASES if s.section == "cell biology"} == cell_types
    for showcase in gallery.SHOWCASES:
        assert showcase.section in groups or showcase.section in gallery.SECTION_NOTES
        config = gallery.showcase_work_config(showcase, None)
        assert config["variants"][gallery.PORTRAIT_VARIANT]["preview"]["width"] == gallery.FORMATS["9:16"][0]
        root = tmp_path / showcase.name
        root.mkdir()
        (root / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        problems, _ = cli.validate_all(Project.load(root), keep_going=True)
        assert not problems, f"{showcase.name}:\n" + "\n".join(str(p) for p in problems)
    assert gallery.showcase_work_config(gallery.SHOWCASES[0], "neon")["theme"] == {"preset": "neon"}

    (tmp_path / "two.yaml").write_text("scenes: [{id: two, type: card}, {id: more, type: card}]\n", encoding="utf-8")
    monkeypatch.setattr(gallery, "SHOWCASES_DIR", tmp_path)
    with pytest.raises(VidgenError, match="one scene, id 'two'"):
        gallery.Showcase("two", "cartoons", "x", "y").config()


# ----- clips -------------------------------------------------------------------------------------


def test_clip_start_skips_the_empty_opening() -> None:
    import numpy as np

    fade = [np.full((4, 6), 10.0 * k) for k in range(6)]          # a fade-in over 6 frames, then still
    assert gallery.clip_start(fade + [fade[-1]] * 10, 6) == pytest.approx(4 / 6)   # 40 >= 0.75 * 50
    assert gallery.clip_start([np.zeros((4, 6))] * 5, 6) == 0.0     # nothing changes
    slow = [np.full((4, 6), float(k)) for k in range(60)]           # a build-up over 10 s
    assert gallery.clip_start(slow, 6) == gallery.CLIP_START_MAX


@pytest.mark.slow
def test_gif_can_open_on_its_held_end(tmp_path: Path) -> None:
    import subprocess

    from vidgen.export import write_gif
    from vidgen.render.ffmpeg import decode_gray_frames, find_ffmpeg

    ffmpeg = find_ffmpeg()
    video = tmp_path / "ramp.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=64x36:r=6:d=2",
                    "-vf", "fade=in:st=0:d=2", "-pix_fmt", "yuv420p", str(video)], check=True)
    frames = decode_gray_frames(video, 32, 6, 2.0)
    assert frames.shape[1:] == (18, 32) and frames[0].mean() < frames[-1].mean()
    gif = tmp_path / "ramp.gif"
    write_gif(ffmpeg, video, gif, 32, 6, 0.0, 2.0, colors=16, dither="none", hold=1.0, hold_first=True)
    from PIL import ImageStat

    def brightness(image: Image.Image, frame: int) -> float:
        image.seek(frame)
        return float(ImageStat.Stat(image.convert("L")).mean[0])

    with Image.open(gif) as image:
        first, last = brightness(image, 0), brightness(image, image.n_frames - 1)
        early = brightness(image, 7)                              # after the held end: the start again
    assert first > 200 and abs(first - last) < 3 and early < 100


@pytest.mark.slow
def test_project_types_take_their_first_scene(tmp_path: Path) -> None:
    project = Project.load(ROOT / "examples" / "custom_scene")
    with extensions.project_session(project):
        types = {t.name: t for t in gallery.gallery_types(project)}
    gear = types["gear_pair"]
    assert gear.sample is not None and gear.sample.origin == "video.yaml" and gear.sample.group == gallery.PROJECT_GROUP
    assert gear.sample.config["type"] == "gear_pair" and "gear_pair" in gear.sample.yaml
    assert types["bar_chart"].sample is not None and types["bar_chart"].sample.origin == "guide"
    config = gallery.work_config(list(types.values()), project, None)
    assert [Path(d).name for d in config["extensions"]] == ["extensions"]
    assert "gear_pair" in [s["id"] for s in config["scenes"]]
    assert gallery.work_config(list(types.values()), project, "neon")["theme"] == {"preset": "neon"}


@pytest.mark.slow
def test_cli_usage_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["gallery", "--types", "piechart", "-o", "out"]) == 1
    assert "unknown scene type 'piechart'" in capsys.readouterr().err
    assert cli.main(["gallery", "--formats", "4:3", "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert not doc["ok"] and "unknown format '4:3'" in doc["error"]["message"]
    assert not (tmp_path / "out").exists() and not (tmp_path / "build").exists()


# ----- the committed gallery ---------------------------------------------------------------------


@pytest.mark.slow
def test_committed_gallery_lists_every_type_with_current_samples() -> None:
    for t in committed_gallery():
        folder = folder_of(t.web)
        index = (folder / "README.md").read_text(encoding="utf-8")
        assert f"`{t.name}`" in index, f"{folder}/README.md misses {t.name}: run `vidgen gallery`"
        if t.alias_of is not None:
            continue
        assert t.sample is not None
        page = (folder / f"{t.name}.md").read_text(encoding="utf-8")
        assert t.sample.yaml.rstrip() in page, f"docs/gallery/{t.name}.md shows an old sample: run `vidgen gallery --types {t.name}`"
        for fmt in gallery.FORMATS:
            still = folder / "media" / gallery.media_name(t.name, fmt, ".png")
            assert still.is_file(), still
            with Image.open(still) as image:
                assert image.size == gallery.FORMATS[fmt]
            assert f"media/{still.name}" in index and f"media/{still.name}" in page
            assert gallery.preview_html(t.name, fmt, link=f"{t.name}.md") in index   # the GIF, the still for reduced motion


def test_committed_gallery_has_every_showcase() -> None:
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    assert "## 2D cartoons" in index and "## Isometric cartoons" in index and "| type | stills |" not in index
    assert index.index("## 2D cartoons") < index.index("[`stage`](stage.md)") < index.index("## Isometric cartoons")
    assert "../../examples/iso-story/video.yaml" in index and (ROOT / "examples" / "iso-story" / "video.yaml").is_file()
    assert web_showcases() == {"sunset_skim", "orbit_to_sea", "carrier_pass"}   # the space showcases are in the web gallery (Step 393)
    web_index = (DOCS / "web" / "README.md").read_text(encoding="utf-8")
    for showcase in gallery.SHOWCASES:
        web = showcase.name in web_showcases()
        page = (DOCS / ("web" if web else ".") / f"{showcase.name}.md").read_text(encoding="utf-8")
        assert showcase.text().rstrip() in page, f"docs/gallery/{showcase.name}.md is old: run `vidgen gallery --types {showcase.name}`"
        assert f"[{showcase.title}]({showcase.name}.md)" in (web_index if web else index)
        for fmt in gallery.FORMATS:
            assert gallery.preview_html(showcase.name, fmt, link=f"{showcase.name}.md") in (web_index if web else index)
            with Image.open(DOCS / ("web" if web else ".") / "media" / gallery.media_name(showcase.name, fmt, ".png")) as image:
                assert image.size == gallery.FORMATS[fmt]
    cell = index[index.index("## Cell biology"):index.index("## Data")]
    names = ["[`cell`]", "[`molecule`]", "[`pathway`]", "[`cell_cycle`]", "[`metabolism`]", "(plant_cell.md)", "(sodium_pump.md)",
             "(mek_inhibitor.md)", "(mitosis.md)", "(respiratory_chain.md)"]
    assert [cell.index(n) for n in names] == sorted(cell.index(n) for n in names)
    assert "../../examples/gene-to-secreted-protein/README.md" in cell and (ROOT / "docs" / "COOKBOOK-CELL-BIOLOGY.md").is_file()
    assert "COOKBOOK-CELL-BIOLOGY.md" in (DOCS / "mitosis.md").read_text(encoding="utf-8")
    orbital = index[index.index("## Orbital mechanics"):]
    orbital = orbital[:orbital.index("\n## ")] if "\n## " in orbital else orbital
    assert orbital.index("[`orbit`](orbit.md)") < orbital.index("(mars_hohmann.md)") < orbital.index("(jupiter_trojans.md)")
    assert "../../examples/mars-transfer/README.md" in orbital and "../COOKBOOK-ORBITS.md" in orbital
    assert "COOKBOOK-ORBITS.md" in (DOCS / "mars_hohmann.md").read_text(encoding="utf-8")
    particle = index[index.index("## Particle physics"):]
    particle = particle[:particle.index("\n## ")] if "\n## " in particle else particle
    names = ["[`standard_model`]", "[`feynman`]", "[`kinematics`]", "[`detector`]", "[`mass_spectrum`]", "[`decay_chain`]",
             "[`branching`]", "[`branching_pie`]", "(higgs_diphoton.md)"]
    assert [particle.index(n) for n in names] == sorted(particle.index(n) for n in names)
    assert "../../examples/higgs-discovery/README.md" in particle and "../COOKBOOK-PARTICLES.md" in particle
    assert "COOKBOOK-PARTICLES.md" in (DOCS / "higgs_diphoton.md").read_text(encoding="utf-8")
    section = index[index.index("## 2D cartoons"):]
    assert section.index("[`card`](card.md)") < section.index("(talk_in_a_room.md)") < section.index("## Isometric cartoons") < section.index("(iso_village.md)")


@pytest.mark.slow
def test_committed_gifs_are_light_and_open_on_their_end() -> None:
    gifs = sorted((DOCS / "media").glob("*.gif")) + sorted((WEB_DOCS / "media").glob("*.gif"))
    assert len(gifs) == 2 * (len([t for t in committed_gallery() if t.alias_of is None]) + len(gallery.SHOWCASES))
    for gif in gifs:
        assert gif.stat().st_size <= gallery.CLIP_MAX_BYTES, gif.name
        with Image.open(gif) as image:
            first = image.convert("L")
            assert first.width == gallery.CLIP_WIDTHS["16:9" if "-16x9" in gif.name else "9:16"]
            low, high = first.getextrema()
            assert high - low > 40, f"{gif.name} opens on an empty frame"


def test_committed_stills_are_palette_pngs(tmp_path: Path) -> None:
    """Step 210: stills are saved with a 256-colour palette (about 40 % of the RGB PNG), which
    made room in the budget for the cell-biology showcases."""
    for still in [*(DOCS / "media").glob("*-*x*.png"), *(WEB_DOCS / "media").glob("*-*x*.png")]:
        with Image.open(still) as image:
            assert image.mode == "P", still.name
    source = tmp_path / "rgb.png"
    Image.new("RGB", (64, 36), (12, 200, 40)).save(source)
    gallery._save_still(source, tmp_path / "still.png")
    with Image.open(tmp_path / "still.png") as image:
        assert image.mode == "P" and image.convert("RGB").getpixel((5, 5)) == (12, 200, 40)


def test_committed_gallery_is_within_its_size_budget() -> None:
    """The main gallery (docs/gallery without web/) and the web gallery each within its budget."""
    web = [p for p in WEB_DOCS.rglob("*") if p.is_file()]
    main = [p for p in DOCS.rglob("*") if p.is_file() and WEB_DOCS not in p.parents]
    for files, budget, name in ((main, BUDGET, "docs/gallery (without web/)"), (web, WEB_BUDGET, "docs/gallery/web")):
        total = sum(p.stat().st_size for p in files)
        assert total < budget, f"{name} is {total / 1e6:.1f} MB (budget {budget / 1e6:g} MB)"
        assert {p.suffix for p in files} <= {".md", ".png", ".gif"}


def test_every_gallery_entry_is_within_its_share() -> None:
    """Step 216: the budget grows by entries, so each entry (a type or a showcase: its GIFs,
    stills and page) is held to ENTRY_MAX."""
    web = web_showcases()
    names = [(t.name, t.web) for t in committed_gallery() if t.alias_of is None] + [(s.name, s.name in web) for s in gallery.SHOWCASES]
    for name, in_web in names:
        folder = folder_of(in_web)
        parts = [folder / f"{name}.md"] + [folder / "media" / gallery.media_name(name, fmt, ext) for fmt in gallery.FORMATS for ext in (".png", ".gif")]
        size = sum(p.stat().st_size for p in parts)
        assert size <= ENTRY_MAX, f"the gallery entry {name} weighs {size / 1e3:.0f} kB (at most {ENTRY_MAX / 1e3:.0f} kB)"


# ----- the two galleries (Step 379) -------------------------------------------------------------

#: Links in a gallery file: Markdown ``](target)`` and HTML ``href`` / ``src`` / ``srcset``.
_LINK = re.compile(r'\]\(([^)\s]+)\)|(?:href|src|srcset)="([^"]+)"')
#: The page an index row links its first cell to.
_ROW = re.compile(r"^\| \[[^\]]+\]\(([^)]+)\.md\) \|", re.M)


def test_web_entries_are_the_types_drawn_in_chromium() -> None:
    """An entry is in the web gallery when its scene class is drawn by a web page in
    headless Chromium (``drawn_in_browser``: ``web``, ``3d`` and their subclasses such as ``space``)."""
    from vidgen.scenes.scene_3d import Scene3D
    from vidgen.scenes.space import Space
    from vidgen.scenes.web import Web

    assert Web.drawn_in_browser and Scene3D.drawn_in_browser and Space.drawn_in_browser
    assert {t.name for t in builtin_gallery() if t.web} == {"3d", "web", "space"}
    with registry.isolated():
        extensions.load_builtins()
        assert gallery.is_web_type("space") and not gallery.is_web_type("pie") and not gallery.is_web_type("nope")


def test_each_index_lists_exactly_its_entries() -> None:
    types = committed_gallery()
    web = web_showcases()
    for in_web in (False, True):
        index = (folder_of(in_web) / "README.md").read_text(encoding="utf-8")
        expected = {t.name for t in types if t.web == in_web and t.alias_of is None and t.sample is not None}
        expected |= {s.name for s in gallery.SHOWCASES if (s.name in web) == in_web}
        assert set(_ROW.findall(index)) == expected, folder_of(in_web)
        pages = {p.stem for p in folder_of(in_web).glob("*.md")} - {"README"}
        assert pages == expected, f"{folder_of(in_web)}: pages without an index row, or rows without a page"


def test_the_two_indexes_link_each_other() -> None:
    main = (DOCS / "README.md").read_text(encoding="utf-8")
    web = (WEB_DOCS / "README.md").read_text(encoding="utf-8")
    assert "[web scene gallery](web/README.md)" in main and "(`3d`, `web`, `space`)" in main
    assert "[scene gallery](../README.md)" in web and web.startswith("# Web scene gallery\n")
    assert "## Videos on YouTube" in main and "youtube" not in web.lower()   # the YouTube section stays in the main gallery
    assert "examples/outbound/README.md" in web and "examples/outbound/README.md" not in main
    for page in WEB_DOCS.glob("*.md"):
        if page.name != "README.md":
            assert "[All web scenes](README.md) · [All scene types](../README.md)" in page.read_text(encoding="utf-8"), page.name


def test_no_broken_relative_links_in_either_gallery() -> None:
    for page in [*DOCS.glob("*.md"), *WEB_DOCS.glob("*.md")]:
        for groups in _LINK.findall(page.read_text(encoding="utf-8")):
            target = (groups[0] or groups[1]).split("#")[0]
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            assert (page.parent / target).exists(), f"{page.relative_to(ROOT)} links {target}, which is not there"


def test_entries_are_written_into_their_gallery(tmp_path: Path) -> None:
    """write_index / write_showcase_page / _remove_other_copy without rendering: a web entry's row,
    page and media are under web/, links between the galleries go up or down one folder."""
    sample = gallery.Sample("pie", {"id": "x", "type": "pie"}, "- id: x\n  type: pie\n", "data", "guide")
    types = [gallery.GalleryType("pie", None, sample), gallery.GalleryType("web", None, sample, web=True)]
    uses = {"pie": "parts", "web": "a page"}
    for name, folder in (("pie", tmp_path), ("web", tmp_path / "web")):
        (folder / "media").mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.md").write_text("x", encoding="utf-8")
        for fmt in gallery.FORMATS:
            (folder / "media" / gallery.media_name(name, fmt, ".png")).write_bytes(b"png")
    main = gallery.write_index(types, tmp_path, list(gallery.FORMATS), uses).read_text(encoding="utf-8")
    web = gallery.write_index(types, tmp_path, list(gallery.FORMATS), uses, web=True).read_text(encoding="utf-8")
    assert _ROW.findall(main) == ["pie"] and _ROW.findall(web) == ["web"]
    assert "[web scene gallery](web/README.md)" in main and "[scene gallery](../README.md)" in web
    alone = gallery.write_index(types[:1], tmp_path, list(gallery.FORMATS), uses).read_text(encoding="utf-8")
    assert "web/README.md" not in alone   # no web entry: no link to a web gallery
    assert gallery.page_link("web", True, False) == "web/web.md" and gallery.page_link("pie", False, True) == "../pie.md"
    assert gallery.page_link("pie", False, False) == "pie.md"
    assert gallery.relink_for_web("[a](../COOKBOOK.md) [b](pie.md)") == "[a](../../COOKBOOK.md) [b](pie.md)"
    # an entry that moved: its old page and media in the other gallery go
    (tmp_path / "web.md").write_text("old", encoding="utf-8")
    (tmp_path / "media" / gallery.media_name("web", "16:9", ".gif")).write_bytes(b"gif")
    gallery._remove_other_copy("web", tmp_path, True)
    assert not (tmp_path / "web.md").exists() and not (tmp_path / "media" / "web-16x9.gif").exists()
    assert (tmp_path / "web" / "web.md").is_file() and (tmp_path / "pie.md").is_file()


def test_readme_strip_links_the_gallery() -> None:
    import re

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    strip = readme[readme.index("More from the [scene gallery]"):readme.index("Everything is built around")]
    pictures = re.findall(r'<a href="([^"]+)"><picture><source media="\(prefers-reduced-motion: reduce\)" srcset="([^"]+)"><img src="([^"]+)"', strip)
    assert 3 <= len(pictures) <= 4 and strip.count("<picture>") == strip.count("</picture>") == len(pictures)
    for page, still, gif in pictures:
        assert (ROOT / page).is_file() and (ROOT / still).is_file() and (ROOT / gif).is_file()
        assert Path(still).stem == Path(gif).stem and page.startswith("docs/gallery/")


def test_readme_and_guide_point_to_the_gallery() -> None:
    assert "docs/gallery" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "vidgen gallery" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")


# ----- rendering ---------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_gallery_renders_a_few_types(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gallery, "FORMATS", {"16:9": (160, 90), "9:16": (90, 160)})
    monkeypatch.setattr(gallery, "FPS", 5)
    monkeypatch.setattr(gallery, "CLIP_WIDTHS", {"16:9": 96, "9:16": 54})
    monkeypatch.setattr(gallery, "CLIP_FPS", 5)
    assert cli.main(["gallery", "--types", "stat,flowchart", "-o", "out", "-j", "2", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["command"] == "gallery" and doc["project"] is None and doc["showcases"] == []
    assert sorted(doc["rendered"]) == ["diagram (16:9)", "diagram (9:16)", "stat (16:9)", "stat (9:16)"]
    out = tmp_path / "out"
    types = {t["name"]: t for t in doc["types"]}
    assert types["flowchart"]["alias_of"] == "diagram" and types["flowchart"]["page"] is None
    for name in ("stat", "diagram"):
        assert Path(types[name]["page"]) == (out / f"{name}.md").resolve()
        for fmt, size in gallery.FORMATS.items():
            with Image.open(types[name]["stills"][fmt]) as image:
                assert image.size == size
            with Image.open(types[name]["clips"][fmt]) as clip:
                assert clip.format == "GIF" and clip.n_frames > 3 and clip.size[0] == gallery.CLIP_WIDTHS[fmt]
    assert types["pie"]["stills"] == {} and not (out / "pie.md").exists()
    index = (out / "README.md").read_text(encoding="utf-8")
    assert "[`stat`](stat.md)" in index and "same type as [`diagram`](diagram.md)" in index
    assert "| `pie` | not rendered here yet (`vidgen gallery --types pie`) |" in index
    assert "| A cut-away room | not rendered here yet (`vidgen gallery --types iso_room`) |" in index
    assert Path(doc["web_index"]) == (out / "web" / "README.md").resolve() and types["space"]["web"] and not types["stat"]["web"]
    web_index = (out / "web" / "README.md").read_text(encoding="utf-8")
    assert "| `space` | not rendered here yet (`vidgen gallery --types space`) |" in web_index and "`stat`" not in web_index
    assert "[web scene gallery](web/README.md)" in index and "`space`" not in index.split("## Text and structure")[1]
    assert '<picture><source media="(prefers-reduced-motion: reduce)" srcset="media/stat-9x16.png">' in index
    page = (out / "diagram.md").read_text(encoding="utf-8")
    assert "type: diagram" in page and "Also available as `flowchart`" in page and "## Targets" in page and "`node:<id>`" in page
    assert "| `nodes` |" in page and "media/diagram-9x16.gif" in page
    first = {p.name: p.read_bytes() for p in (out / "media").iterdir()}
    pages = {p.name: p.read_bytes() for p in out.glob("*.md")}

    # again, without clips, for one type: nothing is rendered, the files are the same
    assert cli.main(["gallery", "--types", "stat", "-o", "out", "--no-clips", "--formats", "16:9"]) == 0
    printed = capsys.readouterr().out
    assert "rendered 0 sample(s), 1 reused" in printed
    assert {p.name: p.read_bytes() for p in (out / "media").iterdir()} == first
    assert {p.name: p.read_bytes() for p in out.glob("*.md")} == pages


def test_committed_gallery_ends_with_the_youtube_videos() -> None:
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    section = "\n".join(gallery.youtube_lines())
    assert index.endswith("|\n\n" + section), "docs/gallery/README.md: write the YouTube section as write_index does"
    for video in gallery.YOUTUBE_VIDEOS:
        vid = gallery.youtube_id(video["url"])
        thumb = f"[![{video['title']}](https://img.youtube.com/vi/{vid}/hqdefault.jpg)](https://youtu.be/{vid})"
        assert thumb in section
    assert "**[" not in section and " · " not in section, "the YouTube section shows only the thumbnails"
    shorts = section.split("\n### Shorts\n\n", 1)[1].strip()
    expected = [
        f'<a href="{s["url"]}"><img src="https://img.youtube.com/vi/{gallery.youtube_id(s["url"])}/hqdefault.jpg" height="180" alt="{s["title"]}"></a>'
        for s in gallery.YOUTUBE_SHORTS
    ]
    assert shorts == " ".join(expected), "the Shorts are one row of linked thumbnails, nothing else"
    assert [s["url"] for s in gallery.YOUTUBE_SHORTS] == [
        f"https://www.youtube.com/shorts/{vid}"
        for vid in ("gLsKCVGfdz4", "cEob9Rqooqo", "8EZThIyJKOQ", "nSDKRQBD6V4", "VIaxZaXD56Y", "y1zxGYL9OOE",
                    "TSMGYvusLXA", "CrLAV33RlIU", "78nKM7xIsRE", "rHDSSkKPzPw")
    ]
    titles = [s["title"] for s in gallery.YOUTUBE_SHORTS]
    assert titles == ["eclipse", "Ascension", "Choir of the Void", "Gate of Stars", "The Signal", "First Light",
                      "YouTube Short 7", "YouTube Short 8", "Moon of Fire", "Orchestra"]


def test_youtube_id_reads_short_and_watch_links() -> None:
    assert gallery.youtube_id("https://youtu.be/J8gljBhqtTo") == "J8gljBhqtTo"
    assert gallery.youtube_id("https://youtu.be/J8gljBhqtTo?t=30") == "J8gljBhqtTo"
    assert gallery.youtube_id("https://www.youtube.com/watch?v=tjqrvbYNbGE") == "tjqrvbYNbGE"
    assert gallery.youtube_id("https://youtube.com/watch?feature=share&v=tjqrvbYNbGE") == "tjqrvbYNbGE"
    assert gallery.youtube_id("https://www.youtube.com/shorts/gLsKCVGfdz4") == "gLsKCVGfdz4"
    assert gallery.youtube_id("https://youtube.com/shorts/y1zxGYL9OOE?feature=share") == "y1zxGYL9OOE"
    for bad in ("https://vimeo.com/123", "https://youtu.be/short", "https://www.youtube.com/watch?x=1", "https://www.youtube.com/shorts/short"):
        with pytest.raises(VidgenError, match="not a YouTube video link"):
            gallery.youtube_id(bad)


def test_a_still_of_fine_noise_gets_fewer_colours(tmp_path: Path) -> None:
    """Step 378: a star field's still is saved with a smaller palette until it weighs at most
    gallery.STILL_MAX_BYTES; a flat picture keeps its 256 colours."""
    import numpy as np

    rng = np.random.default_rng(1)
    noise = (rng.random((360, 640, 3)) ** 6 * 255).astype("uint8")
    flat = np.zeros((360, 640, 3), "uint8")
    flat[:, :, 0] = np.linspace(0, 255, 640, dtype="uint8")[None, :]
    for name, pixels in (("noise", noise), ("flat", flat)):
        Image.fromarray(pixels).save(tmp_path / f"{name}.png")
        gallery._save_still(tmp_path / f"{name}.png", tmp_path / f"{name}-out.png")
    with Image.open(tmp_path / "noise-out.png") as a, Image.open(tmp_path / "flat-out.png") as b:
        assert len(a.getcolors(256) or []) <= 64 and len(b.getcolors(256) or []) > 200
    assert (tmp_path / "flat-out.png").stat().st_size <= gallery.STILL_MAX_BYTES
