"""Emoji, accents and invisible characters in code and terminal text become drawable characters."""

import logging
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import render
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.scenes import code
from vidgen.scenes.drawable import drawable_text, warn_placeholders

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
        warn_placeholders("s", [("code", [])])
        assert not caplog.records
        warn_placeholders("s", [("prompt", [(1, "🎉")]), ("steps[2].output", [(3, "🚀"), (3, "🚀"), (4, "🎉")])])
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
