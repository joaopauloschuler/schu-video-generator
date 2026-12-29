"""Thumbnails and GIF / clip export, Step 50: the ``thumbnail:`` config, frame
numbers, designed cards (sizes, legibility checks, JPEG), frame thumbnails from renders (with and
without overlays), ``vidgen export gif|clip`` (palette GIF, size budget, stream copy vs encode)."""

from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from conftest import minimal_config
from vidgen import export as ex
from vidgen import thumbnail as th
from vidgen.cli import main
from vidgen.config import FormatConfig, ThumbnailConfig, parse_config
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.fingerprint import scene_fingerprint

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not found on PATH")


def silent(sid: str, seconds: float, text: str = "Card") -> dict[str, Any]:
    return {"id": sid, "type": "text_card", "params": {"text": text}, "duration": seconds}


# ----- config ------------------------------------------------------------------------------------


def test_config_kinds_and_errors() -> None:
    assert parse_config(minimal_config()).thumbnail is None
    frame = parse_config(minimal_config(thumbnail={"scene": "intro", "beat": 2, "at": 0.5, "overlays": False})).thumbnail
    assert frame is not None and (frame.kind, frame.beat, frame.at, frame.overlays) == ("frame", 2, 0.5, False)
    assert parse_config(minimal_config(thumbnail={"scene": "intro", "beat": "intro_b1"})).thumbnail.beat == "intro_b1"
    design = parse_config(minimal_config(thumbnail={"title": "Hi", "icon": "star", "jpeg": True})).thumbnail
    assert design is not None and design.kind == "design" and design.jpeg and design.auto
    assert ThumbnailConfig().kind == "design"
    bad = [
        ({"scene": "intro", "title": "x"}, "not both"),
        ({"beat": 1}, "need scene"),
        ({"icon": "star", "image": "a.png"}, "icon or an image"),
        ({"scene": "nope"}, "unknown scene 'nope'"),
        ({"scene": "intro", "beat": 3}, "has 2 beat"),
        ({"scene": "intro", "beat": "custom"}, "no beat 'custom'"),
        ({"scene": "intro", "at": -1}, "thumbnail"),
        ({"titel": "x"}, "titel"),
        ({"title": "x", "layout": "behind"}, "layout: behind needs image"),
        ({"image": "a.png", "shade": 0.5}, "shade needs layout: behind"),
        ({"image": "a.png", "layout": "beside", "focus": [0, 1], "shade": 1}, "focus and shade need layout: behind"),
        ({"image": "a.png", "layout": "behind", "shade": 2}, "thumbnail.shade"),
        ({"scene": "intro", "highlight": "x"}, "not both"),
        ({"data": {}}, "data need scene"),
        ({"title": "x", "data": {"cover": True}}, "not both"),
        ({"scene": "intro", "data": {}, "overlays": True}, "overlays: true cannot go with it"),
        ({"scene": "intro", "data": {"when": date(2026, 1, 1)}}, "data.when: 2026-01-01 is a date"),
    ]
    for value, message in bad:
        with pytest.raises(VidgenError, match=message):
            parse_config(minimal_config(thumbnail=value))
    scenes = [silent("card", 2.0), *minimal_config()["scenes"]]
    with pytest.raises(VidgenError, match="silent"):
        parse_config(minimal_config(scenes=scenes, thumbnail={"scene": "card", "beat": 1}))


@pytest.mark.slow
def test_thumbnail_does_not_change_scene_fingerprints(make_project) -> None:
    base = Project.load(make_project(minimal_config(), folder="a"))
    changed = Project.load(make_project(minimal_config(thumbnail={"scene": "main", "overlays": False}), folder="b"))
    assert scene_fingerprint(base, "intro") == scene_fingerprint(changed, "intro")


def test_sizes_paths_and_bare_project(make_project) -> None:
    assert th.thumbnail_size(FormatConfig()) == (1280, 720)
    assert th.thumbnail_size(FormatConfig(width=1080, height=1920)) == (1080, 1920)
    assert th.thumbnail_size(FormatConfig(width=1080, height=1080)) == (1080, 1080)
    assert th.small_size((1280, 720)) == (320, 180) and th.small_size((1080, 1920)) == (180, 320)
    overlays = [{"type": "watermark", "text": "W"}]
    root = make_project(minimal_config(output="out", overlays=overlays, variants={"v": {}}))
    project = Project.load(root, variant="v")
    assert project.thumbnail_path(True) == root / "output" / "out_v_preview_thumbnail.png"
    assert project.thumbnail_path(False, ".jpg") == root / "output" / "out_v_thumbnail.jpg"
    assert project.exports_dir == root / "exports" and project.export_stem(True) == "out_v_preview"
    bare = project.without_overlays()
    assert bare.bare and not project.bare and bare.render_dir(True) == root / "build" / "preview_v_bare"
    assert bare.config.overlays == [] and all(s.overlays is False for s in bare.config.scenes)
    assert project.config.overlays  # the original is unchanged


# ----- frame numbers -----------------------------------------------------------------------------


def _timings(fps: int = 10) -> dict[str, Any]:
    return {
        "duration": 7.0,
        "beats": [{"id": "intro_b1", "start": 0.0, "end": 2.0}, {"id": "intro_b2", "start": 2.4, "end": 5.45}],
        "render": {"fps": fps},
    }


def test_frame_number(make_project) -> None:
    project = Project.load(make_project(minimal_config(narration={"pad": 0.35})))
    spec = lambda **kw: ThumbnailConfig(scene="intro", **kw)  # noqa: E731
    # the beat's last frame: start + (narration + pad), capped by the next beat's start
    assert th.frame_number(project, spec(beat=1), _timings(), 0.5) == (23, "intro_b1")
    assert th.frame_number(project, spec(beat="intro_b2"), _timings(), 0.5) == (24 + 34 - 1, "intro_b2")
    assert th.frame_number(project, spec(), _timings(), 0.5) == (57, "intro_b2")  # default: the last beat's end
    assert th.frame_number(project, spec(beat=2, at=1.0), _timings(), 0.5) == (34, "intro_b2")
    assert th.frame_number(project, spec(at=1.25), _timings(), 0.5) == (12, None)
    with pytest.raises(VidgenError, match="past the end of scene 'intro'"):
        th.frame_number(project, spec(at=7.0), _timings(), 0.5)
    # a last line that ends less than the pad before the scene does: the last frame before the fade-out, or the scene's
    project.config.scenes[0].duration = 6.0
    assert th.frame_number(project, spec(), {**_timings(), "duration": 6.0}, 0.5) == (54, "intro_b2")
    project.config.scenes[0].duration = None
    assert th.frame_number(project, spec(), {**_timings(), "duration": 5.5}, 0.0) == (54, "intro_b2")
    scenes = [silent("card", 3.0), *minimal_config()["scenes"]]
    card = Project.load(make_project(minimal_config(scenes=scenes), folder="silent"))
    timings = {"duration": 3.0, "beats": [], "render": {"fps": 10}}
    assert th.frame_number(card, ThumbnailConfig(scene="card"), timings, 0.5) == (24, None)  # before the fade-out


# ----- designed thumbnails -----------------------------------------------------------------------


@pytest.mark.slow
def test_designed_thumbnail_landscape_with_icon_and_jpeg(make_project) -> None:
    thumb = {"title": "Saving 77% of the parameters", "subtitle": "a short tour", "icon": "star", "jpeg": True}
    root = make_project(minimal_config(output="out", thumbnail=thumb))
    result = th.make_thumbnail(Project.load(root))
    assert result.kind == "design" and result.path == root / "output" / "out_thumbnail.png" and result.rendered == []
    with Image.open(result.path) as image:
        assert image.size == (1280, 720) and image.mode == "RGB"
    with Image.open(result.small) as small:
        assert small.size == (320, 180)
    assert result.jpeg == root / "output" / "out_thumbnail.jpg" and result.jpeg_bytes is not None and result.jpeg_bytes < th.MAX_BYTES
    assert result.source["title_px"] * 320 / 1280 >= th.MIN_TITLE_SMALL_PX
    assert [c.rule for c in result.checks] == []
    # without jpeg the old JPEG goes (it would show another thumbnail)
    th.make_thumbnail(Project.load(root), jpeg=False)
    assert not (root / "output" / "out_thumbnail.jpg").exists()


def test_designed_thumbnail_vertical_preset_and_background(make_project) -> None:
    root = make_project(
        minimal_config(
            output="out",
            format={"width": 1080, "height": 1920, "fps": 30},
            thumbnail={"title": "Short", "preset": "light_academic", "background": "#FFFFFF"},
        )
    )
    result = th.make_thumbnail(Project.load(root))
    with Image.open(result.path) as image:
        assert image.size == (1080, 1920)
        assert image.getpixel((5, 5)) == (255, 255, 255)
        dark = min(sum(image.getpixel((x, y))) for x in range(0, 1080, 9) for y in range(700, 1900, 9))
    assert dark < 200  # dark title text on the white card
    assert result.source["background"] == "#FFFFFF" and result.checks == []
    with Image.open(result.small) as small:
        assert small.size == (180, 320)


@pytest.mark.slow
def test_designed_checks_flag_long_titles_and_low_contrast(make_project) -> None:
    long_title = " ".join(["Extraordinarily"] * 14)
    root = make_project(minimal_config(thumbnail={"title": long_title, "subtitle": "x"}))
    result = th.make_thumbnail(Project.load(root))
    rules = {c.rule: c.severity for c in result.checks}
    assert rules == {"fit": "warning", "max_words": "info"}
    assert result.source["title_lines"][-1].endswith("…")
    # the checks themselves
    block = th._TextBlock(None, 40, ["a"], 44.0)
    checks = th._design_checks("one two", block, block, "#777777", "#808080", "#888888", 0.25)
    assert {(c.rule, c.severity) for c in checks} == {("min_font", "warning"), ("contrast", "warning")}
    assert len([c for c in checks if c.rule == "contrast"]) == 2


def _designed(make_project, title: str, font: str = "Inter", subtitle: str | None = None) -> tuple[Image.Image, dict[str, Any], list[th.ThumbnailCheck]]:
    from vidgen import extensions

    theme = {"fonts": {"heading": font, "body": font}}
    project = Project.load(make_project(minimal_config(title=title, theme=theme, thumbnail={"subtitle": subtitle})))
    with extensions.project_session(project) as active:
        return th.design_thumbnail(project, active, project.config.thumbnail, (320, 180))


@pytest.mark.parametrize(
    ("font", "title", "lines"),
    [
        ("Inter", "🚀 Launch", ["Launch"]),
        ("Inter", "✅ Done", ["✓ Done"]),
        ("Inter", "✔\ufe0f A ⚡ B", ["✓ A B"]),
        ("Inter", "🚀", ["□"]),
        ("Inter", "A → B", ["A → B"]),
        ("JetBrains Mono NL", "⭐ Best ❌", ["Best ✗"]),
        ("Source Serif 4", "⭐ Best", ["Best"]),
        ("Source Serif 4", "⭐ 🚀", ["■"]),   # no □ in this font either
    ],
)
def test_designed_thumbnail_draws_only_glyphs_its_font_has(make_project, font: str, title: str, lines: list[str]) -> None:
    _, source, _ = _designed(make_project, title, font)
    assert (source["title"], source["title_lines"]) == (title, lines)


def test_designed_thumbnail_leaves_out_the_subtitle_emoji_and_counts_the_drawn_words(make_project) -> None:
    title = "One two three four five six"
    image, source, checks = _designed(make_project, f"{title} 🚀 🎉", subtitle="Go 🚀 now")
    plain, _, _ = _designed(make_project, title, subtitle="Go now")
    assert image.tobytes() == plain.tobytes() and source["subtitle"] == "Go 🚀 now"
    assert "max_words" not in [check.rule for check in checks]


def test_a_font_that_only_pillow_reads_gets_no_glyph_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    unreadable = tmp_path / "font.ttf"
    unreadable.write_bytes(b"not a font")
    for path in (str(unreadable), None):   # Pillow's built-in font has no path
        monkeypatch.setattr(th, "_font", lambda *_, path=path: type("Font", (), {"path": path}))
        assert th._drawn_text("⚡ Go 🚀 ⇒", "Any", True) == ("↯ Go ⇒", ["🚀"])


def test_designed_checks_name_the_symbols_left_out(make_project) -> None:
    _, _, checks = _designed(make_project, "A ⇒ B ≤ C ⭐ ✅ ⇒ 1️⃣", "Source Serif 4", subtitle="Go 👨‍💻 → ok")
    assert [c.message.split(",")[0] for c in checks if c.rule == "glyphs"] == [
        "the title is drawn without ⭐ ⇒", "the subtitle is drawn without 👨‍💻",
    ]
    _, _, checks = _designed(make_project, "A ✔ B → C ✅", subtitle="Plain")
    assert "glyphs" not in [c.rule for c in checks]


def test_design_checks_count_chinese_characters() -> None:
    block = th._TextBlock(None, 80, ["a"], 88.0)
    for characters, rules in ((12, []), (14, ["max_words"])):
        checks = th._design_checks("心" * characters, block, None, "#FFFFFF", "#FFFFFF", "#000000", 0.25)
        assert [c.rule for c in checks] == rules


def test_thumbnail_problems(make_project) -> None:
    from vidgen import extensions

    thumb = {"title": "x", "icon": "no-such-icon", "background": "nocolor"}
    root = make_project(minimal_config(thumbnail=thumb), folder="a")
    project = Project.load(root)
    with extensions.project_session(project) as theme:
        problems = {p.location: p.message for p in th.thumbnail_problems(project, theme)}
    assert set(problems) == {"thumbnail.icon", "thumbnail.background"} and "unknown icon" in problems["thumbnail.icon"]
    root = make_project(minimal_config(thumbnail={"image": "assets/missing.png", "preset": "nope"}), folder="b")
    project = Project.load(root)
    with extensions.project_session(project) as theme:
        problems = {p.location: p.message for p in th.thumbnail_problems(project, theme)}
    assert "file not found" in problems["thumbnail.image"] and "unknown theme preset 'nope'" in problems["thumbnail.preset"]


def test_validate_reports_thumbnail_problems(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(thumbnail={"icon": "no-such-icon"}))
    assert main(["validate", str(root), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert [p["location"] for p in doc["problems"]] == ["thumbnail.icon"]


def test_designed_thumbnail_with_image(make_project) -> None:
    root = make_project(minimal_config(thumbnail={"title": "Photo", "image": "assets/pic.png"}))
    (root / "assets").mkdir()
    Image.new("RGB", (400, 300), (200, 30, 30)).save(root / "assets" / "pic.png")
    result = th.make_thumbnail(Project.load(root))
    with Image.open(result.path) as image:
        assert image.getpixel((1270, 360)) == (200, 30, 30)  # the picture fills the right panel
        assert image.getpixel((5, 5)) != (200, 30, 30)


@pytest.mark.parametrize(("name", "message"), [
    ("assets/logo.svg", "assets/logo.svg is an .svg, and the designed thumbnail draws pixels; save it as a PNG"),
    ("assets/gone.png", "file not found: assets/gone.png"),
])
def test_an_image_the_card_cannot_draw_is_refused(make_project, capsys: pytest.CaptureFixture[str], name: str, message: str) -> None:
    root = make_project(minimal_config(thumbnail={"title": "Logo", "image": name}))
    (root / "assets").mkdir()
    (root / "assets" / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><path d="M0 0h9v9z"/></svg>', encoding="utf-8")
    assert main(["validate", str(root), "--json"]) == 1
    [problem] = json.loads(capsys.readouterr().out)["problems"]
    assert problem["location"] == "thumbnail.image" and problem["message"].startswith(message)
    assert main(["thumbnail", str(root)]) == 1   # it does not validate first
    assert f"thumbnail.image: {message}" in capsys.readouterr().err


# ----- the picture behind the title, and highlighted words -----------------------------------------


def _behind(make_project, size: tuple[int, int], picture: Image.Image, **thumb: Any) -> tuple[Image.Image, dict[str, Any], list[th.ThumbnailCheck]]:
    from vidgen import extensions

    root = make_project(minimal_config(thumbnail={"title": "One two", "image": "assets/p.png", "layout": "behind", **thumb}))
    (root / "assets").mkdir()
    picture.save(root / "assets" / "p.png")
    project = Project.load(root)
    with extensions.project_session(project) as theme:
        return th.design_thumbnail(project, theme, project.config.thumbnail, size)


@pytest.mark.parametrize(("size", "unshaded", "shaded"), [
    ((320, 180), (316, 90), (3, 3)), ((180, 320), (3, 3), (3, 316)), ((200, 200), (3, 3), (3, 196)),
])
def test_the_picture_fills_the_card_and_is_shaded_under_the_text(make_project, size, unshaded, shaded) -> None:
    red = (200, 30, 30)
    image, source, checks = _behind(make_project, size, Image.new("RGB", (40, 40), red))
    assert image.getpixel(unshaded) == red and max(image.getpixel(shaded)) < 100
    assert source["layout"] == "behind" and "contrast" not in [check.rule for check in checks]
    lit = [(x, y) for x in range(size[0]) for y in range(size[1]) if min(image.getpixel((x, y))) > 180]
    columns, rows = [x for x, _ in lit], [y for _, y in lit]
    if size[0] > size[1]:   # the title: left, or centred at the bottom
        assert max(columns) < 0.58 * size[0]
    else:
        assert abs(min(columns) + max(columns) - size[0]) <= 3 and min(rows) > size[1] / 2


def test_focus_chooses_the_part_of_the_picture(make_project) -> None:
    halves = Image.new("RGB", (400, 100), (0, 0, 200))
    halves.paste((0, 200, 0), (200, 0, 400, 100))
    corner = lambda folder, focus: _behind(lambda config: make_project(config, folder=folder), (180, 320), halves, focus=focus)[0].getpixel((90, 3))  # noqa: E731
    assert (corner("a", [0, 0.5]), corner("b", [1, 0.5])) == ((0, 0, 200), (0, 200, 0))


def _chequered() -> Image.Image:
    picture = Image.new("RGB", (320, 180))
    picture.putdata([(255, 255, 255) if (x // 8 + y // 8) % 2 else (0, 0, 0) for y in range(180) for x in range(320)])
    return picture


@pytest.mark.parametrize(("shade", "warned"), [(0, True), (0.9, False)])
def test_a_busy_picture_needs_shade(make_project, shade: float, warned: bool) -> None:
    _, _, checks = _behind(make_project, (320, 180), _chequered(), shade=shade, subtitle="small")
    contrast = [check.message for check in checks if check.rule == "contrast"]
    assert [message.split(" #")[0] for message in contrast] == (["the title", "the subtitle"] if warned else [])
    assert all(message.endswith("(needs 4.5:1); raise shade (now 0) or move focus") for message in contrast)


def test_a_bright_picture_without_shade_gets_a_black_title(make_project) -> None:
    image, _, checks = _behind(make_project, (320, 180), Image.new("RGB", (32, 18), (250, 250, 250)), shade=0)
    assert "contrast" not in [check.rule for check in checks] and _has_color(image, (0, 0, 0))


def test_a_picture_that_cannot_be_read_is_named(make_project) -> None:
    root = make_project(minimal_config(thumbnail={"image": "assets/p.png", "layout": "behind"}))
    (root / "assets").mkdir()
    (root / "assets" / "p.png").write_bytes(b"no picture")
    with pytest.raises(VidgenError, match="^thumbnail.image: cannot read the picture assets/p.png: "):
        th.make_thumbnail(Project.load(root))


def _marked_card(make_project, title: str, highlight: Any, theme: dict[str, Any] | None = None) -> tuple[Image.Image, dict[str, Any], list[th.ThumbnailCheck]]:
    from vidgen import extensions

    root = make_project(minimal_config(theme=theme or {}, thumbnail={"title": title, "highlight": highlight}), folder=str(highlight).strip("[]'") or "none")
    project = Project.load(root)
    with extensions.project_session(project) as active:
        return th.design_thumbnail(project, active, project.config.thumbnail, (640, 360))


def _has_color(image: Image.Image, color: tuple[int, int, int]) -> bool:
    return color in {pixel for _, pixel in image.getcolors(image.width * image.height)}


def test_highlighted_words_are_drawn_in_the_highlight_colour(make_project) -> None:
    title = "Why  networks forget everything and forget"
    marked, source, checks = _marked_card(make_project, title, ["forget everything"])
    plain, _, _ = _marked_card(make_project, title, [])
    assert source["highlight"] == ["forget everything"] and "highlight" not in [check.rule for check in checks]
    assert [_has_color(image, (0xFF, 0xD1, 0x66)) for image in (marked, plain)] == [True, False]


@pytest.mark.parametrize("anchor", ["la", "ma"])
def test_a_highlight_over_a_line_break_and_at_every_place(anchor: str) -> None:
    font = th._font("Inter", 40, True)
    block = th._TextBlock(font, 40, ["We forget", "everything, again", "and again"], 44.0)
    lines = block.placed(300, 10, anchor)
    parts, problem = th._highlighted_title(" ".join(block.lines), block, lines, ["forget everything", "again"], ["#111111", "#FFD166"],
                                           lambda color, _: 9.0 if color == "#FFD166" else 1.0, "#000000")
    assert problem is None
    assert [(part.text, color) for part, color in parts] == [
        ("We ", None), ("forget", "#FFD166"), ("everything", "#FFD166"), (", ", None), ("again", "#FFD166"), ("and ", None), ("again", "#FFD166"),
    ]
    first, second = parts[0][0], parts[1][0]
    assert first.x == (300 if anchor == "la" else 300 - font.getlength("We forget") / 2) and second.x == first.x + font.getlength("We ")
    assert [part.y for part, _ in parts] == [10, 10, 54, 54, 54, 98, 98]


def test_line_spans_follow_the_wrapped_title() -> None:
    title = "a GPU, two GPUs and a GPU"
    spans = th._word_spans(title, "GPU")
    assert [title[a:b] for a, b in spans] == ["GPU", "GPU"] and spans[1][1] == len(title)
    assert th._word_spans(title, "gpu") == th._word_spans(title, "") == []
    composed, decomposed = "Caf\u00e9", "Cafe\u0301"
    assert th._word_spans(f"{composed} noir", decomposed) == [(0, 4)] and th._word_spans(f"{decomposed} noir", composed) == [(0, 5)]
    block = th._TextBlock(None, 10, ["one two", "three four"], 11.0)
    assert block.line_spans(th._word_spans("one two three four", "two three")) == [[(4, 13)], [(0, 5)]]
    assert block.line_spans(th._word_spans("one two three four", "four")) == [[], [(6, 10)]]


@pytest.mark.parametrize(("title", "highlight", "theme", "message"), [
    ("One two", "two", {"colors": {"highlight": "#0F1115", "primary": "#0F1115", "accent": "#0F1115"}}, "no other colour of the theme's"),
    ("שלום עולם", "עולם", {}, "the title has right-to-left text"),
])
def test_a_highlight_that_cannot_show_is_drawn_plain(make_project, title: str, highlight: str, theme: dict[str, Any], message: str) -> None:
    image, _, checks = _marked_card(make_project, title, highlight, theme)
    plain, _, _ = _marked_card(make_project, title, [], theme)
    assert image.tobytes() == plain.tobytes()
    assert [message in check.message for check in checks if check.rule == "highlight"] == [True]


@pytest.mark.parametrize(("background", "advice"), [
    ("#000000", "on the picture; raise shade (now 0.1) or move focus"),
    ("#808080", "on #808080; choose another background or preset"),
])
def test_the_advice_for_an_unreadable_highlight_can_help(make_project, background: str, advice: str) -> None:
    _, _, checks = _behind(make_project, (320, 180), _chequered(), highlight="two", shade=0.1, background=background)
    assert [check.message.endswith(advice) for check in checks if check.rule == "highlight"] == [True]


def test_a_variant_that_changes_one_key_is_told_what_else_to_change(make_project) -> None:
    thumbnail = {"title": "One two", "highlight": "two", "image": "p.png", "layout": "behind", "focus": [1, 0]}
    variants = {"title": {"thumbnail": {"title": "Three"}}, "beside": {"thumbnail": {"layout": "beside"}}}
    root = make_project(minimal_config(thumbnail=thumbnail, variants=variants))
    (root / "p.png").touch()
    with pytest.raises(VidgenError, match="focus needs layout: behind; to drop the base video's in a variant: focus: null"):
        Project.load(root, variant="beside")
    with pytest.raises(VidgenError, match="a variant with its own title needs its own highlight, or highlight: null"):
        th.make_thumbnail(Project.load(root, variant="title"))


def test_a_highlight_must_be_in_the_title(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(thumbnail={"title": "🚀 The GPU  era", "highlight": ["GPU era", "🚀 The", "gpu", "era of"]}))
    assert main(["validate", str(root), "--json"]) == 1
    problems = json.loads(capsys.readouterr().out)["problems"]
    assert [p["location"] for p in problems] == ["thumbnail.highlight[2]", "thumbnail.highlight[3]"]
    assert problems[0]["message"].startswith("'gpu' is not in the title 'The GPU era'")
    assert main(["thumbnail", str(root)]) == 1
    assert "thumbnail.highlight[2]: 'gpu' is not in the title" in capsys.readouterr().err


@pytest.mark.parametrize(("texts", "problem", "warning"), [
    ({"title": "77% é peso morto", "highlight[1]": "peso morto"}, None, None),
    ({"title": "77% é peso morto"}, None, "translate thumbnail.highlight[1] too, with words of the translated title"),
    ({"highlight[1]": "peso morto"}, None, "translate thumbnail.title too"),
    ({"title": "77% é peso morto", "highlight[1]": "peso vivo"}, "thumbnail.highlight[1]", None),
])
def test_a_translated_highlight(make_project, texts: dict[str, str], problem: str | None, warning: str | None) -> None:
    from vidgen import extensions

    sources = {"title": "77% is dead weight", "highlight[1]": "dead weight"}
    thumbnail = {"title": sources["title"], "highlight": ["77%", sources["highlight[1]"]]}
    root = make_project(minimal_config(thumbnail=thumbnail, variants={"pt": {"language": "pt", "translations": "pt.json"}}))
    entries = {f"thumbnail.{key}": {"source": sources[key], "text": text} for key, text in texts.items()}
    (root / "pt.json").write_text(json.dumps({"language": "pt", "entries": entries}), encoding="utf-8")
    project = Project.load(root, variant="pt")
    with extensions.project_session(project) as theme:
        assert [p.location for p in th.thumbnail_problems(project, theme)] == ([problem] if problem else [])
        if problem is None:
            _, _, checks = th.design_thumbnail(project, theme, project.config.thumbnail, (320, 180))
            assert [c.message for c in checks if c.rule == "highlight"] == th.thumbnail_warnings(project)
    assert [message.split(": ")[1] for message in th.thumbnail_warnings(project)] == ([warning] if warning else [])


def test_cli_thumbnail_json_and_usage(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(output="out"))
    assert main(["thumbnail", str(root), "--json", "--jpeg"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["command"] == "thumbnail" and doc["ok"] and doc["kind"] == "design"
    assert (doc["width"], doc["height"]) == (1280, 720) and doc["source"]["title"] == "Test video"
    assert Path(doc["path"]) == root / "output" / "out_thumbnail.png" and Path(doc["jpeg"]).is_file() and Path(doc["small"]).is_file()
    assert doc["checks"] == [] and doc["rendered"] == []
    assert main(["thumbnail", str(root), "--beat", "2"]) == 1
    assert "add --scene" in capsys.readouterr().err
    assert main(["thumbnail", str(root), "--scene", "intro", "--beat", "5"]) == 1
    assert "has 2 beat" in capsys.readouterr().err


# ----- edited thumbnails -------------------------------------------------------------------------


class Card:
    """A project's thumbnail whose picture is one colour (nothing is drawn or rendered)."""

    def __init__(self, root: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
        self.root, self.caplog, self.color = root, caplog, (10, 20, 30)
        self.png, self.jpg = (root / "output" / f"out_thumbnail{suffix}" for suffix in (".png", ".jpg"))
        checks = [th.ThumbnailCheck("contrast", "warning", "low")]
        monkeypatch.setattr(th, "design_thumbnail", lambda _p, _t, _s, size: (Image.new("RGB", size, self.color), {"title_px": 99}, list(checks)))
        monkeypatch.setattr(th, "_frame_thumbnail", lambda *_: (Image.new("RGB", (1280, 720), self.color), {}, []))
        caplog.set_level(logging.WARNING)

    def make(self, *, variant: str | None = None, frame: bool = False, jpeg: bool = False) -> tuple[th.ThumbnailResult, str]:
        """The thumbnail made again, and what was logged."""
        self.caplog.clear()
        spec = ThumbnailConfig(scene="intro") if frame else ThumbnailConfig()
        return th.make_thumbnail(Project.load(self.root, variant=variant), spec=spec, jpeg=jpeg), self.caplog.text

    def names(self) -> list[str]:
        return sorted(path.name for path in self.png.parent.iterdir())


@pytest.fixture
def card(make_project, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> Card:
    return Card(make_project(minimal_config(output="out", variants={"tall": {}})), caplog, monkeypatch)


def paint(path: Path, color: Any, size: tuple[int, int] = (640, 360)) -> bytes:
    """The user's own picture at ``path``; its bytes."""
    Image.new("RGBA" if len(color) == 4 else "RGB", size, color).save(path)
    return path.read_bytes()


def color_of(path: Path) -> tuple[int, ...]:
    with Image.open(path) as image:
        return image.convert("RGB").getpixel((5, 5))


MINE, OTHER = (200, 0, 0), (0, 0, 200)


def test_an_edited_png_stays_while_the_card_is_the_same_and_is_copied_when_it_changes(card: Card) -> None:
    for color in ((10, 20, 30), (10, 20, 30), (90, 20, 30)):   # unedited: written again
        card.color = color
        result, logged = card.make()
        assert logged == "" and color_of(card.png) == color and not result.kept_edit and [c.rule for c in result.checks] == ["contrast"]
    mine = paint(card.png, MINE)
    for _ in range(2):
        result, logged = card.make()
        assert "out_thumbnail.png was edited by hand, so it was not written again" in logged and "delete the file" in logged
        assert card.png.read_bytes() == mine and card.names() == ["out_thumbnail.png"]
        assert (result.kept_edit, result.checks, result.bytes, result.width, result.height) == (True, [], len(mine), 640, 360)
    card.color = OTHER
    result, logged = card.make()
    assert "kept as out_thumbnail_edited.png, then written again" in logged and not result.kept_edit
    assert color_of(card.png) == OTHER and (card.root / "output" / "out_thumbnail_edited.png").read_bytes() == mine
    assert card.make()[1] == "" and card.names() == ["out_thumbnail.png", "out_thumbnail_edited.png"]


def test_a_large_edited_png_still_gets_the_size_check(card: Card, monkeypatch: pytest.MonkeyPatch) -> None:
    card.make()
    paint(card.png, MINE)
    monkeypatch.setattr(th, "MAX_BYTES", 10)
    assert [c.rule for c in card.make()[0].checks] == ["file_size"]


def test_a_thumbnail_without_a_record(card: Card) -> None:
    card.make(jpeg=True)
    records = card.root / "build" / "final" / "written_texts.json"
    records.unlink()   # made by an older vidgen
    card.color = OTHER
    assert card.make(jpeg=True)[1] == "" and card.names() == ["out_thumbnail.jpg", "out_thumbnail.png"]
    records.unlink()
    mine = paint(card.png, MINE)
    assert "out_thumbnail.png has no record in build/" in card.make()[1]
    assert (card.root / "output" / "out_thumbnail_edited.png").read_bytes() == mine and color_of(card.png) == OTHER


@pytest.mark.parametrize("content", [b"no picture", b"\x89PNG\r\n\x1a\nbroken"])
def test_a_file_that_is_no_picture_is_kept_too(card: Card, content: bytes) -> None:
    card.png.parent.mkdir()
    card.png.write_bytes(content)
    card.make()
    assert (card.root / "output" / "out_thumbnail_edited.png").read_bytes() == content
    card.png.write_bytes(content)
    result, _ = card.make(jpeg=True)
    assert result.kept_edit and result.width == 1280 and card.png.read_bytes() == content
    assert color_of(card.jpg) == pytest.approx(card.color, abs=3)   # it shows vidgen's card instead


def test_a_frame_that_differs_by_encoding_noise_is_the_same_card(card: Card) -> None:
    card.color = (100, 100, 100)
    card.make(frame=True, jpeg=True)
    mine = paint(card.png, MINE)
    card.color = (100, 100 + th.FRAME_NOISE, 100)
    result, _ = card.make(frame=True, jpeg=True)
    assert result.kept_edit and card.png.read_bytes() == mine
    own_jpeg = paint(card.jpg, OTHER)
    card.color = (100, 100, 100)
    assert card.make(frame=True, jpeg=True)[0].kept_edit and card.jpg.read_bytes() == own_jpeg
    card.color = (100, 101 + th.FRAME_NOISE, 100)
    assert not card.make(frame=True, jpeg=True)[0].kept_edit and color_of(card.png) == card.color
    assert card.names() == ["out_thumbnail.jpg", "out_thumbnail.png", "out_thumbnail_edited.jpg", "out_thumbnail_edited.png"]


def test_a_designed_card_is_compared_exactly(card: Card) -> None:
    card.make()
    paint(card.png, MINE)
    card.color = (10, 20, 31)
    assert not card.make()[0].kept_edit


def test_the_jpeg_of_an_edited_png_shows_the_edit(card: Card) -> None:
    card.make(jpeg=True)
    for color, shown in ((MINE, MINE), ((0, 0, 0, 0), (255, 255, 255)), (OTHER, OTHER)):   # transparent: on white
        paint(card.png, color)
        result, _ = card.make(jpeg=True)
        assert color_of(card.jpg) == pytest.approx(shown, abs=3) and result.jpeg_bytes == card.jpg.stat().st_size
        assert card.names() == ["out_thumbnail.jpg", "out_thumbnail.png"]
    card.png.unlink()   # vidgen's card again
    assert card.make(jpeg=True)[1] == "" and color_of(card.jpg) == pytest.approx(card.color, abs=3)


def test_an_edited_jpeg_stays_while_the_card_is_the_same(card: Card) -> None:
    card.make(jpeg=True)
    mine = paint(card.jpg, MINE)
    result, logged = card.make(jpeg=True)
    assert "out_thumbnail.jpg was edited by hand" in logged and card.jpg.read_bytes() == mine
    assert not result.kept_edit and result.jpeg_bytes == len(mine)
    card.color = OTHER
    card.make(jpeg=True)
    assert color_of(card.jpg) == pytest.approx(OTHER, abs=3) and (card.root / "output" / "out_thumbnail_edited.jpg").read_bytes() == mine


def test_an_edited_jpeg_belongs_to_the_card_not_to_its_own_bytes(card: Card) -> None:
    card.make(frame=True, jpeg=True)
    mine = paint(card.jpg, MINE)
    card.color = (card.color[0] + th.FRAME_NOISE, *card.color[1:])
    card.make(frame=True, jpeg=True)
    assert card.jpg.read_bytes() == mine and color_of(card.png) == card.color
    paint(card.png, OTHER)   # the JPEG of this edit would have other bytes too
    card.make(frame=True, jpeg=True)
    assert card.jpg.read_bytes() == mine and card.names() == ["out_thumbnail.jpg", "out_thumbnail.png"]


def test_only_vidgens_own_jpeg_is_removed(card: Card) -> None:
    card.make(jpeg=True)
    result, logged = card.make()
    assert logged == "" and card.names() == ["out_thumbnail.png"] and result.jpeg is None
    mine = paint(card.jpg, MINE)   # added by the user
    for _ in range(2):
        result, logged = card.make()
        assert "`vidgen publish` takes it before out_thumbnail.png" in logged and card.jpg.read_bytes() == mine and result.jpeg is None
    card.jpg.unlink()
    card.make(jpeg=True)
    mine = paint(card.jpg, MINE)   # edited
    assert "out_thumbnail.jpg was edited by hand or not written by vidgen" in card.make()[1] and card.jpg.read_bytes() == mine


def test_the_thumbnails_of_two_variants_are_apart(card: Card) -> None:
    card.make()
    tall = card.make(variant="tall")[0].path
    mine = paint(tall, MINE)
    card.color = OTHER
    assert card.make()[1] == "" and tall.read_bytes() == mine
    card.color = (10, 20, 30)
    assert card.make(variant="tall")[0].kept_edit


def test_cli_names_an_edited_thumbnail(card: Card, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["thumbnail", str(card.root)]) == 0
    assert "look at it" in capsys.readouterr().out
    paint(card.png, MINE)
    assert main(["thumbnail", str(card.root)]) == 0
    out = capsys.readouterr().out
    assert f"thumbnail: {card.png}  (your edited file, left as it is)" in out and "look at it" not in out
    assert main(["thumbnail", str(card.root), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["kept_edit"] is True and any("was not written again" in str(w) for w in doc["warnings"])


# ----- export: ranges, names, budget -------------------------------------------------------------


def _video_timings() -> dict[str, Any]:
    return {"duration": 10.0, "scenes": [{"id": "a", "start": 0.0, "duration": 4.0}, {"id": "b", "start": 4.0, "duration": 6.0}]}


def test_resolve_range() -> None:
    t = _video_timings()
    assert ex.resolve_range(t, "b", None, None) == (4.0, 10.0)
    assert ex.resolve_range(t, "b", 1.5, 3.0) == (5.5, 7.0)
    assert ex.resolve_range(t, "a", 1.0, 99.0) == (1.0, 4.0)  # kept within the scene
    assert ex.resolve_range(t, None, 2.0, 5.0) == (2.0, 5.0)
    assert ex.resolve_range(t, None, None, None) == (0.0, 10.0)
    for scene, start, end, message in (("c", None, None, "unknown scene 'c'"), ("a", 4.0, None, "nothing to export"), (None, 3.0, 2.0, "nothing")):
        with pytest.raises(VidgenError, match=message):
            ex.resolve_range(t, scene, start, end)
    with pytest.raises(VidgenError, match="negative"):
        ex.resolve_range(t, "b", -1.0, None)


def test_default_paths(make_project) -> None:
    project = Project.load(make_project(minimal_config(output="out")))
    assert ex.default_path(project, True, "gif", "intro", None, None) == project.root / "exports" / "out_preview_intro.gif"
    assert ex.default_path(project, False, "clip", "intro", 1.5, None).name == "out_intro_1.5-ends.mp4"
    assert ex.default_path(project, False, "clip", None, None, 4.0).name == "out_video_0-4s.mp4"


def test_next_try_lowers_fps_then_width() -> None:
    width, fps = ex.next_try(480, 12.0, 4_000_000, 1_000_000)
    assert fps < 12 and width < 480 and width**2 * fps < 0.3 * 480**2 * 12
    assert ex.next_try(ex.MIN_GIF_WIDTH, ex.MIN_GIF_FPS, 4_000_000, 1_000_000) == (ex.MIN_GIF_WIDTH, ex.MIN_GIF_FPS)
    width, fps = ex.next_try(480, float(ex.MIN_GIF_FPS), 2_000_000, 1_000_000)
    assert fps == ex.MIN_GIF_FPS and width < 480


@pytest.mark.parametrize(
    ("first", "last", "expected"),
    [
        (0.0, 3.0, 0.0),
        (3.01, 5.99, 3.0),  # within half a frame of keyframes
        (6.0, 8.0, 6.0),  # to the end of the video
        (0.0, 1.5, None),  # the end is between keyframes
        (1.0, 3.0, None),  # the start is between keyframes
        (8.0, 8.0, None),  # the video's end is no start
    ],
)
def test_copy_start_needs_keyframes_at_both_ends(first: float, last: float, expected: float | None) -> None:
    assert ex._copy_start([0.0, 3.0, 6.0], first, last, 8.0, 0.5 / 30) == expected


@pytest.mark.parametrize("kind", ["gif", "clip"])
def test_export_never_writes_over_its_source(kind: str, make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    project = Project.load(make_project(minimal_config(output="out")))
    folder = project.root / "videos"
    folder.mkdir()
    extension = "gif" if kind == "gif" else "mp4"
    video, partial = folder / "out.mp4", folder / f"clip.partial.{extension}"
    link = folder / f"link.{extension}"
    for file in (video, partial):
        file.write_bytes(b"source")
    link.hardlink_to(video)
    timings = {**_video_timings(), "format": {"width": 160, "height": 90, "fps": 10}}
    export = ex.export_gif if kind == "gif" else ex.export_clip
    monkeypatch.setattr(ex, "keyframe_times", lambda _video: [0.0])
    monkeypatch.setattr(ex.ff, "run_ffmpeg", lambda *_args: pytest.fail("ffmpeg was run"))
    monkeypatch.chdir(folder)
    cases = [(video, link), (partial, folder / f"clip.{extension}")]
    if kind == "clip":   # a GIF cannot have the video's name
        cases += [(video, video), (video, Path("..") / "videos" / "out.mp4")]
    for source, output in cases:
        monkeypatch.setattr(ex, "source_video", lambda _project, _preview, source=source: (source, timings))
        with pytest.raises(VidgenError, match="choose another --output") as error:
            export(project, output=output)
        assert str(source) in str(error.value) and source.read_bytes() == b"source"
    assert sorted(f.name for f in folder.iterdir()) == sorted([video.name, partial.name, link.name])


@pytest.mark.parametrize(("kind", "output", "message"), [
    ("gif", "out.mp4", "--output must be a .gif file for vidgen export gif, not out.mp4"),
    ("clip", "video.yaml", "--output must be an .mp4 file for vidgen export clip, not video.yaml"),
    ("gif", "used.GIF", "used.GIF is a file this project uses; give --output another name"),
    ("clip", "used.mp4", "used.mp4 is a file this project uses; give --output another name"),
])
def test_export_checks_its_output_before_any_work(kind: str, output: str, message: str, make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    scenes = [{"id": f"s{k}", "type": "video_clip", "params": {"path": name}, "duration": 1} for k, name in enumerate(("used.GIF", "used.mp4"))]
    root = make_project(minimal_config(scenes=scenes))
    for name in ("used.GIF", "used.mp4"):
        (root / name).write_bytes(b"source")
    monkeypatch.setattr(ex, "source_video", lambda *_args: pytest.fail("the video was read"))
    with pytest.raises(VidgenError, match=re.escape(message)):
        (ex.export_gif if kind == "gif" else ex.export_clip)(Project.load(root), output=root / output)
    assert (root / "used.GIF").read_bytes() == (root / "used.mp4").read_bytes() == b"source"


def test_a_failed_gif_export_leaves_no_partial_file(make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    project = Project.load(make_project(minimal_config()))
    timings = {**_video_timings(), "format": {"width": 160, "height": 90, "fps": 10}}

    def fail(_ffmpeg: str, _video: Path, path: Path, *_args: Any) -> int:
        path.write_bytes(b"half a GIF")
        raise VidgenError("ffmpeg failed")

    monkeypatch.setattr(ex, "source_video", lambda *_args: (project.root / "out.mp4", timings))
    monkeypatch.setattr(ex.ff, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(ex, "write_gif", fail)
    with pytest.raises(VidgenError, match="ffmpeg failed"):
        ex.export_gif(project)
    assert list(project.exports_dir.iterdir()) == []


def test_export_without_a_render(make_project, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(minimal_config())
    monkeypatch.chdir(root)
    assert main(["export", "gif", str(root), "--scene", "intro"]) == 1
    assert "run `vidgen render` first" in capsys.readouterr().err
    assert main(["export", "gif", str(root), "--with-audio"]) == 1
    assert "a GIF has no sound" in capsys.readouterr().err
    assert main(["export", "clip", str(root), "--max-mb", "2"]) == 1
    assert "--max-mb is for GIFs" in capsys.readouterr().err
    assert main(["export", "movie", str(root)]) == 2


# ----- rendered ----------------------------------------------------------------------------------

FPS = 10
#: A page in the colour of its data; ``cover`` makes the green full.
SHADES = """export function frame(t, ctx) {
  const c = ctx.canvas.getContext("2d"), {red, blue, cover} = ctx.data;
  c.fillStyle = `rgb(${red}, ${cover ? 255 : 100}, ${blue})`;
  c.fillRect(0, 0, ctx.width, ctx.height);
}
"""


@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A rendered preview (160x90 @ 10 fps, no audio) with a frame thumbnail of intro's beat 2."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not found on PATH")
    import yaml

    from vidgen import hooks, registry, runtime
    from vidgen.render.pipeline import render_project

    root = tmp_path_factory.mktemp("thumb") / "proj"
    root.mkdir()
    config = minimal_config(
        output="out",
        preview={"width": 160, "height": 90, "fps": FPS},
        thumbnail={"scene": "intro", "beat": 2},
        overlays=[{"type": "progress_bar", "position": "bottom"}],
    )
    (root / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    with registry.isolated(), hooks.isolated():
        result = render_project(Project.load(root), preview=True, no_audio=True)
    runtime.clear_context()
    assert result.thumbnail is not None
    (root / "result.json").write_text(
        json.dumps({"rendered": result.thumbnail.rendered, "source": result.thumbnail.source, "path": str(result.thumbnail.path)}),
        encoding="utf-8",
    )
    return root


@pytest.mark.slow
@pytest.mark.render
def test_render_writes_the_frame_thumbnail(rendered: Path) -> None:
    info = json.loads((rendered / "result.json").read_text(encoding="utf-8"))
    assert Path(info["path"]) == rendered / "output" / "out_preview_thumbnail.png"
    assert info["rendered"] == []  # the scene's render was current: reused
    timings = json.loads((rendered / "build" / "preview" / "timings" / "intro.json").read_text(encoding="utf-8"))
    beat = timings["beats"][1]
    pad = 0.35
    assert info["source"]["frame"] == round(beat["start"] * FPS) + round((beat["end"] - beat["start"] + pad) * FPS) - 1
    assert info["source"]["beat"] == "intro_b2" and info["source"]["overlays"] is True
    with Image.open(info["path"]) as image:
        assert image.size == (1280, 720)


@pytest.mark.render
@pytest.mark.slow
def test_frame_thumbnail_without_overlays(rendered: Path) -> None:
    project = Project.load(rendered)
    spec = ThumbnailConfig(scene="main", overlays=False)
    bare = th.make_thumbnail(project, preview=True, spec=spec)
    assert bare.rendered == ["main"] and (rendered / "build" / "preview_bare" / "scenes" / "main.mp4").is_file()
    assert th.make_thumbnail(project, preview=True, spec=spec).rendered == []  # current now
    with Image.open(bare.path) as image:
        without = image.crop((0, 700, 1280, 720)).convert("L").getextrema()
    drawn = th.make_thumbnail(project, preview=True, spec=ThumbnailConfig(scene="main"))
    with Image.open(drawn.path) as image:
        with_bar = image.crop((0, 700, 1280, 720)).convert("L").getextrema()
    assert with_bar[1] > without[1] + 40  # the progress bar along the bottom edge only with overlays


def _web_project(make_project, thumbnail: dict[str, Any], script: str = SHADES) -> Path:
    """A silent ``web`` scene and a card, under a progress bar, 160x90 at 5 fps."""
    web = {"id": "film", "type": "web", "duration": 2.0, "params": {"script": "film.js", "data": {"red": 40, "blue": 80}}}
    root = make_project({"title": "W", "output": "out", "format": {"width": 160, "height": 90, "fps": 5}, "preview": {"width": 160, "height": 90, "fps": 5},
                         "transition": "cut", "overlays": [{"type": "progress_bar", "position": "bottom"}], "thumbnail": thumbnail,
                         "scenes": [web, silent("card", 1.0)]})
    (root / "film.js").write_text(script, encoding="utf-8")
    return root


def test_the_thumbnails_data_goes_with_a_web_scene(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    from vidgen import extensions

    def problems(thumbnail: dict[str, Any], folder: str) -> list[str]:
        project = Project.load(_web_project(lambda config: make_project(config, folder=folder), thumbnail))
        with extensions.project_session(project) as theme:
            return [str(p) for p in th.thumbnail_problems(project, theme)]

    assert problems({"scene": "film", "at": 0.4, "data": {"cover": True}}, "a") == []
    assert problems({"scene": "film", "overlays": False}, "b") == []
    [found] = problems({"scene": "card", "data": {}}, "c")
    assert found.startswith("thumbnail.data: scene 'card' is a text_card scene; data: goes with a web scene")

    def with_wrong_data(config: dict[str, Any]) -> Path:
        config["scenes"][0]["params"]["data"] = [1, 2]
        return make_project(config, folder="d")

    root = _web_project(with_wrong_data, {"scene": "film", "data": {"cover": True}})
    assert main(["validate", str(root)]) == 1   # the scene's own data: is wrong: told once, at the scene
    err = capsys.readouterr().err
    assert "scenes[0].params.data" in err and "thumbnail" not in err


@pytest.mark.slow
@pytest.mark.render
@needs_ffmpeg
def test_a_web_scenes_thumbnail_with_its_own_data_and_without_overlays(make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    """``data``: one still, no scene rendered; ``overlays: false`` after a render: the film's frames, no page opened."""
    pytest.importorskip("playwright.sync_api")
    from vidgen.browser import chromium

    if chromium.missing_dependency() is not None:
        pytest.skip("Chromium for Playwright is not available")
    from vidgen.render.pipeline import render_project
    from vidgen.web.still import Moment, make_web_stills

    root = _web_project(make_project, {"scene": "film", "at": 1.0, "data": {"red": 200, "cover": True}})
    result = th.make_thumbnail(Project.load(root), preview=True)
    assert result.rendered == [] and not (root / "build" / "preview" / "scenes").exists()
    source = {"scene": "film", "beat": None, "at": 1.0, "frame": 5, "time": 1.0, "overlays": False, "data": {"red": 200, "cover": True},
              "render": None, "render_size": [160, 90]}
    assert result.source == source
    with Image.open(result.path) as image:
        assert image.size == (1280, 720) and image.getpixel((300, 710)) == (200, 255, 80)   # blue stays the scene's; no progress bar
    still = make_web_stills(root, "film", moments=[Moment("at", 1.0)], data={"blue": 7}, out=root / "one.png").stills[0]
    with Image.open(still.path) as image:
        assert image.getpixel((40, 40)) == (40, 100, 7)
    with pytest.raises(VidgenError, match="past the end of scene 'film'"):
        th.make_thumbnail(Project.load(root), preview=True, spec=ThumbnailConfig(scene="film", at=9, data={}))

    project = Project.load(root)
    render_project(project, preview=True, no_audio=True)
    clips, bare = root / "build" / "preview" / "web", root / "build" / "preview_bare" / "web"
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in clips.iterdir()}
    spec = ThumbnailConfig(scene="film", at=1.0, overlays=False)
    assert th.make_thumbnail(project, preview=True, spec=spec).rendered == ["film"]
    assert not (bare / "film.mkv").exists() and (bare / "film.json").read_bytes() == before["film.json"][1]   # its page was not drawn
    assert th.make_thumbnail(project, preview=True, spec=spec).rendered == []
    (root / "film.js").write_text(SHADES.replace("100", "150"), encoding="utf-8")
    assert th.make_thumbnail(project, preview=True, spec=spec).rendered == ["film"]
    assert (bare / "film.mkv").is_file()   # the film's frames are out of date: drawn in its own folder
    assert {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in clips.iterdir()} == before


@pytest.mark.slow
@pytest.mark.render
@needs_ffmpeg
def test_export_gif_palette_and_budget(rendered: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = Project.load(rendered)
    result = ex.export_gif(project, preview=True, scene="intro", width=120, fps=5)
    assert result.path == rendered / "exports" / "out_preview_intro.gif" and result.method == "palette"
    timings = json.loads((rendered / "build" / "preview" / "timings.json").read_text(encoding="utf-8"))
    intro = timings["scenes"][0]
    assert (result.start, result.end) == (0.0, intro["duration"])
    with Image.open(result.path) as gif:
        assert gif.format == "GIF" and gif.mode == "P" and gif.size == (120, 68) and gif.info.get("loop") == 0
        assert abs(gif.n_frames - intro["duration"] * 5) <= 1
    part = ex.export_gif(project, preview=True, scene="main", start=0.5, end=1.5, fps=5)
    with Image.open(part.path) as gif:
        assert gif.n_frames == 5 and gif.size[0] == 160  # never wider than the video
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        tight = ex.export_gif(project, preview=True, scene="intro", width=160, fps=10, max_mb=0.0005)
    assert len(tight.attempts) > 1 and tight.within_budget is False
    sizes = [(a["width"], a["fps"]) for a in tight.attempts]
    assert sizes[0] == (160, 10) and sizes[-1][0] <= sizes[0][0] and sizes[-1][1] < sizes[0][1]
    assert any("over --max-mb" in r.getMessage() for r in caplog.records)
    loose = ex.export_gif(project, preview=True, scene="intro", max_mb=50)
    assert len(loose.attempts) == 1 and loose.within_budget is True


@pytest.mark.slow
@pytest.mark.render
@needs_ffmpeg
def test_export_clip_copy_or_encode(rendered: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from vidgen.render.ffmpeg import probe

    project = Project.load(rendered)
    timings = json.loads((rendered / "build" / "preview" / "timings.json").read_text(encoding="utf-8"))
    main_scene = timings["scenes"][1]
    copy = ex.export_clip(project, preview=True, scene="main", audio=True)
    assert copy.method == "copy" and copy.start == pytest.approx(main_scene["start"])
    info = probe(copy.path)
    assert (info.width, info.height) == (160, 90)
    assert round(info.duration * FPS) == round(main_scene["duration"] * FPS)
    import av

    with av.open(str(copy.path)) as container:
        assert len(container.streams.audio) == 1
    encoded = ex.export_clip(project, preview=True, scene="main", start=0.35, end=1.35, width=80)
    assert encoded.method == "encode" and (encoded.width, encoded.height) == (80, 46)
    assert abs(probe(encoded.path).duration - 1.0) <= 1 / FPS
    with av.open(str(encoded.path)) as container:
        assert len(container.streams.audio) == 0
    # the CLI, absolute times without a scene
    assert main(["export", "clip", str(rendered), "--preview", "--from", "1", "--to", "2", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["kind"] == "clip" and doc["scene"] is None and (doc["start"], doc["end"]) == (1.0, 2.0)
    assert Path(doc["path"]).name == "out_preview_video_1-2s.mp4"


@pytest.mark.slow
@pytest.mark.render
@needs_ffmpeg
def test_export_clip_with_b_frames_keeps_every_frame(make_project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import av

    fps, video = 30, tmp_path / "b_frames.mp4"
    ex.ff.run_ffmpeg(
        ex.ff.find_ffmpeg(),
        [
            "-f", "lavfi", "-i", f"testsrc=size=160x90:rate={fps}:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-bf", "3", "-g", "89", "-keyint_min", "89", "-sc_threshold", "0", str(video),
        ],
        "writing the test video",
    )
    assert ex.keyframe_times(video) == pytest.approx([0.0, 89 / fps, 178 / fps], abs=1e-3)
    timings = {"duration": 6.0, "scenes": [], "format": {"width": 160, "height": 90, "fps": fps}}
    monkeypatch.setattr(ex, "source_video", lambda _project, _preview: (video, timings))
    project = Project.load(make_project(minimal_config()))
    # 2.95 s is exactly half a frame before the second keyframe
    for end, count, method in ((1.5, 45, "encode"), (2.95, 89, "encode"), (89 / fps, 89, "copy")):
        clip = ex.export_clip(project, start=0.0, end=end)
        assert clip.method == method
        with av.open(str(clip.path)) as container:
            times = [frame.time for frame in container.decode(video=0)]
        # a copy starts later by the B-frame delay: compare from the first frame
        assert [t - times[0] for t in times] == pytest.approx([n / fps for n in range(count)], abs=1e-3)
        assert method == "copy" or times[-1] < end
