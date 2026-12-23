"""Emoji, accents and invisible characters in code and terminal text become drawable characters."""

import logging
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import render
from vidgen import drawable
from vidgen.drawable import drawable_text, emoji_warnings, prose_text
from vidgen.errors import VidgenError
from vidgen.helpers import MT, T
from vidgen.layout import fit_text, measure_text
from vidgen.project import Project
from vidgen.render.fingerprint import _render_input
from vidgen.runtime import use_context
from vidgen.scenes import code

MIXED = "✅ ❌ 🎉 👨‍💻 e\u0301"


@pytest.mark.parametrize(("text", "drawn"), [
    ("✅❌❎", "✓✗✗"), ("⭐🌟⚡", "★★↯"), ("❗❓➕➖", "!?+-"),
    ("🔴🟠🟡🟢🔵🟣🟤⚫⚪", "●●●●●●●●○"), ("🟥🟧🟨🟩🟦🟪🟫⬛⬜", "■■■■■■■■□"),
    ("1\ufe0f\u20e3 #\u20e3", "1 #"), ("✅\ufe0f", "✓"),
    ("⚠\ufe0f ✔\ufe0f ✘ ▶\ufe0f ℹ\ufe0f ❤\ufe0f", "⚠ ✔ ✘ ▶ ℹ ❤"),
    ("cafe\u0301", "café"), ("\ufeffa\u200bb\u200dc", "abc"), ("→ ─ 日本 é", "→ ─ 日本 é"),
])
def test_characters_with_a_symbol_need_no_placeholder(text: str, drawn: str) -> None:
    assert drawable_text(text) == (drawn, [])


@pytest.mark.parametrize("emoji", [
    "🎉", "⏳", "🚀", "👍🏽", "✌🏽", "👨‍💻", "👨‍👩‍👧‍👦", "❤️‍🔥", "👁️‍🗨️", "🏃🏽‍♀️‍➡️", "🇧🇷", "🏴\U000e0067\U000e0062\U000e007f", "🏳️‍🌈", "🐈‍⬛", "🔟",
])
def test_any_other_emoji_is_one_placeholder(emoji: str) -> None:
    assert drawable_text(f"a{emoji}b") == ("a□b", [(1, emoji)])


def test_placeholders_have_their_line_and_lines_keep_their_number() -> None:
    assert drawable_text("a\n\n🎉 ✅\n🇧🇷🇵🇹\n") == ("a\n\n□ ✓\n□□\n", [(3, "🎉"), (4, "🇧🇷"), (4, "🇵🇹")])


def test_ascii_is_unchanged_and_keep_format_keeps_zero_width_characters() -> None:
    ascii_text = "".join(map(chr, range(128)))
    assert drawable_text(ascii_text) == (ascii_text, [])
    assert drawable_text("a\u200bb ✔\ufe0f 👨‍💻", keep_format=True) == ("a\u200bb ✔ □", [(1, "👨‍💻")])


def test_one_warning_names_every_placeholder_and_its_places(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, "vidgen.scenes"):
        code.warn_placeholders("s", [("code", [])])
        assert not caplog.records
        code.warn_placeholders("s", [("prompt", [(1, "🎉")]), ("steps[2].output", [(3, "🚀"), (3, "🚀"), (4, "🎉")])])
    [message] = caplog.messages
    assert "scene 's'" in message and "🎉 (prompt line 1, steps[2].output line 4); 🚀 (steps[2].output line 3)" in message


def test_a_listing_that_cannot_be_drawn_names_scene_line_and_text() -> None:
    def build(text: str) -> Any:
        if "\u0302" in text:
            raise ValueError("rendered fewer glyph(s)")
        return text

    assert code.build_code("s", build, ["a", "b"], [[0], [1]]) == "a\nb"
    with pytest.raises(VidgenError, match="scene 's': line 12 .*'x\u0302 = 1'"):
        code.build_code("s", build, ["a", "", "b", "    x\u0302 = 1"], [[0], [1], [2, 3]], first=10)

    def fail_together(text: str) -> Any:
        if "\n" in text:
            raise ValueError("only together")

    with pytest.raises(ValueError, match="only together"):
        code.build_code("s", fail_together, ["a", "b"], [[0], [1]])


SESSION = {"label": "S", "steps": [{"command": "x", "stdout": MIXED}]}


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize(("kind", "params"), [
    ("code", {"code": MIXED, "highlight": [1]}),
    ("code_morph", {"versions": [MIXED, MIXED + " x"]}),
    ("code_walkthrough", {"code": "a\n" + MIXED, "steps": [{"lines": "/✅/"}]}),
    ("terminal", {"steps": [{"command": "x", "output": MIXED}], "prompt": "🎉"}),
    ("terminal_compare", {"left": SESSION, "right": SESSION}),
])
def test_every_listing_scene_draws_emoji_and_warns_once(make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture, kind: str, params: dict[str, Any]) -> None:
    scenes = [{"id": "s", "type": kind, "duration": 2, "params": params}]
    project = Project.load(make_project(minimal_config(scenes=scenes)))
    with caplog.at_level(logging.WARNING, "vidgen.scenes"):
        render(project, "s", tmp_path / "media")
    [message] = [m for m in caplog.messages if "drawn as □" in m]
    assert "🎉 (" in message and "👨‍💻 (" in message


@pytest.mark.parametrize(("text", "drawn"), [
    ("✅ Done", "✓ Done"), ("❌", "✗"), ("⚠\ufe0f Hot", "⚠ Hot"), ("I ❤\ufe0f it", "I ❤ it"), ("1\ufe0f\u20e3 one", "1 one"),
    ("🚀 Launch", "Launch"), ("Launch 🚀", "Launch"), ("go 🚀 now", "go now"), ("go 🚀🎉 🎉 now", "go now"), ("go🚀now", "go now"),
    ("开始🚀发射", "开始发射"), ("Launch 🚀!", "Launch!"), ("Prêt 🚀 !", "Prêt !"), ("(🚀 go)", "(go)"), ("👨‍💻 devs  here", "devs  here"),
    ("🚀", "□"), ("🚀 🎉", "□"), ("🚀 ✅", "✓"), ("✌\ufe0f Hi", "Hi"), ("🂡 ace \U0001f130 🚀", "🂡 ace \U0001f130"), ("🚀\nGo 🎉\n\nnow", "Go\n\nnow"),
])
def test_prose_draws_a_similar_symbol_or_leaves_the_emoji_out(text: str, drawn: str) -> None:
    assert prose_text(text) == drawn == prose_text(drawn)


@pytest.mark.parametrize("text", ["", "  two  spaces \n\n", "é → 日本 ❤ ✓ □ cafe\u0301", "می\u200cخواهم", "a\u200b \u00a0b"])
def test_prose_without_emoji_is_the_same_object(text: str) -> None:
    assert prose_text(text) is text


def test_markup_tags_are_not_text() -> None:
    assert prose_text("<b>🚀</b>", markup=True) == "<b>□</b>"
    assert prose_text("<b>🚀</b>\nGo", markup=True) == "<b></b>\nGo"


def test_the_module_is_a_render_input() -> None:
    assert _render_input(Path(drawable.__file__))


def load(make_project: Any, scene: dict[str, Any], **extra: Any) -> Project:
    return Project.load(make_project(minimal_config(scenes=[{"id": "s", "duration": 1, **scene}], **extra)))


@pytest.mark.render
def test_text_with_emoji_draws_glyphs_and_keeps_its_highlights(make_project: Any) -> None:
    with use_context(load(make_project, {"type": "title", "params": {"title": "x"}})):
        for text, glyphs in (("🎉", 1), ("✅", 1), ("❤\ufe0f", 1), ("go 🚀 now", 5)):
            assert [len(m.family_members_with_points()) for m in (T(text), MT(text), fit_text(text, 5))] == [glyphs] * 3
        assert measure_text("go 🚀 now", 5) == measure_text("go now", 5)
        for block in (T("go 🚀 now", t2c={"🚀 now": "#FF0000"}), fit_text("go 🚀 now", 5, highlights={"🚀 now": "#FF0000"})):
            colors = [glyph.get_fill_color().to_hex().upper() for glyph in block.family_members_with_points()]
            assert [color == "#FF0000" for color in colors] == [False, False, True, True, True]


@pytest.mark.render
@pytest.mark.slow
@pytest.mark.parametrize(("kind", "params", "target"), [
    ("bullets", {"items": ["Fast", "🚀"]}, "item:🚀"),
    ("scatter", {"series": [{"name": "🎉", "points": [[1, 2], [2, 3], [3, 5]]}], "x_label": "🚀"}, "series:🎉"),
])
def test_a_text_of_one_emoji_builds_and_its_target_keeps_the_name(make_project: Any, tmp_path: Path, kind: str, params: dict[str, Any], target: str) -> None:
    beats = [{"text": "One.", "actions": [{"action": "highlight", "target": target}]}]
    render(Project.load(make_project(minimal_config(scenes=[{"id": "s", "type": kind, "params": params, "beats": beats}]))), "s", tmp_path / "media")


def test_validate_names_the_emoji_that_are_not_drawn(make_project: Any) -> None:
    beats = [{"id": "b", "text": "Go 🚀.", "actions": [{"action": "callout", "target": "title", "label": "✅ 🎉 yes"}]}]
    scene = {"type": "bullets", "params": {"title": "List", "items": ["🚀", "🚀 Launch", "✅ ❤\ufe0f 1\ufe0f\u20e3 Done"]}, "chapter": "🚀 Go", "beats": beats}
    hint = "; use `icon:` where the scene has one, or remove it"
    assert emoji_warnings(Project.load(make_project(minimal_config(title="🎉", scenes=[{"id": "s", **scene}])))) == [
        f"scenes.s.params.items[0]: 🚀 cannot be drawn (shown as □){hint}",
        f"scenes.s.params.items[1]: 🚀 cannot be drawn (left out){hint}",
        f"scenes.s.beats.b.actions[0].label: 🎉 cannot be drawn (left out){hint}",
    ]


@pytest.mark.parametrize(("thumbnail", "keys"), [
    (None, []),   # `vidgen render` writes no thumbnail
    ({}, ["title"]), ({"subtitle": "Go 🎉", "auto": False}, ["title", "thumbnail.subtitle"]),
    ({"title": "Go"}, []), ({"title": "🎉 Go"}, ["thumbnail.title"]), ({"scene": "s"}, []),
])
def test_validate_warns_of_the_title_a_designed_thumbnail_draws(make_project: Any, thumbnail: dict[str, Any] | None, keys: list[str]) -> None:
    extra = {} if thumbnail is None else {"thumbnail": thumbnail}
    warnings = emoji_warnings(load(make_project, {"type": "text_card", "params": {"text": "Go"}}, title="🚀 Launch ✅", **extra))
    assert [w.split(":")[0] for w in warnings] == keys
    if "title" in keys:
        assert warnings[0] == "title: 🚀 cannot be drawn on the designed thumbnail (left out); set `thumbnail.title` without the emoji"


def test_validate_reads_the_translated_title_of_a_designed_thumbnail(make_project: Any) -> None:
    variants = {"pt": {"language": "pt-BR", "translations": "pt.yaml"}}
    root = make_project(minimal_config(title="🚀 Launch", language="en", thumbnail={}, variants=variants))
    (root / "pt.yaml").write_text("version: 1\nentries: {title: 🎉 Partida}\n", encoding="utf-8")
    assert [w.split(" cannot")[0] for w in emoji_warnings(Project.load(root, variant="pt"))] == ["title: 🎉"]


def test_validate_leaves_out_the_texts_of_a_web_page(make_project: Any) -> None:
    objects = [{"id": "o", "type": "label", "text": "🚀 one"}]
    [message] = emoji_warnings(load(make_project, {"type": "3d", "params": {"title": "🚀 Go", "objects": objects}}))
    assert message.startswith("scenes.s.params.title: 🚀")
