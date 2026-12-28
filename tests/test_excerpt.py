"""Scene type ``excerpt``: marks found in the passage and their messages, ``fit_marked_text``, layouts
per frame, translated marks, and one tiny render of the whole scene."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from manim import Mobject, tempconfig

from conftest import minimal_config
from test_actions import beats, plays, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_quiz import TALL, WIDE, frame
from vidgen import extensions, registry
from vidgen.charts import mix_colors
from vidgen.config import ThemeConfig
from vidgen.layout import fit_marked_text
from vidgen.lint.color import contrast_ratio, hex_rgb
from vidgen.presets import BUILTIN_PRESETS
from vidgen.project import Project
from vidgen.theme import Theme
from vidgen.translation import TranslationEntry, TranslationFile, apply_translations, project_texts, source_hash

LAW = "Congress shall make no law abridging the freedom of speech, or of the press; or the right of the people peaceably to assemble."
OFFICE = "The first office file is final: different affluent offices find the staff offline."
JAPANESE = "日本語の文章は単語の間に空白がないので、文字と文字の間で行を折り返す必要があります。"
ARABIC = "الذكاء الاصطناعي هو قدرة الآلات على محاكاة الذكاء البشري في التعلم والاستدلال"


def excerpt(text: str, marks: list[Any]) -> Any:
    return cls_of("excerpt").validate_params({"text": text, "marks": marks}, Theme())


def load(make_project, *actions: Any, **params: Any) -> Project:
    scene = {"id": "s", "type": "excerpt", "params": {"text": LAW, "marks": ["freedom of speech", "peaceably to assemble"], **params}, "beats": beats(*actions)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


# ----- finding the marks --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "mark", "found"),
    [
        ("Free press, free\n  speech.", "free speech", ["free speech"]),                          # across a line break
        ("The cat, the category", "the category", ["the category"]),
        ("a cat, a cat", {"text": "cat", "occurrence": 2}, ["cat"]),
        ("only one cat", {"text": "cat", "occurrence": 3}, ["cat"]),                               # one match: ignored
        ("使用GPU训练模型", "训练", ["训练"]),                                                        # no spaces needed
        ("कला और कल", "कल", ["कल"]),                                                                # not inside a longer word
    ],
)
def test_marks_are_found_as_whole_words(text: str, mark: Any, found: list[str]) -> None:
    flat = " ".join(text.split())
    spans = excerpt(text, [mark]).mark_spans()
    assert [flat[a:b] for a, b in spans] == found
    if isinstance(mark, dict) and flat.count("cat") == 2:
        assert spans == [(9, 12)]


@pytest.mark.parametrize(
    ("text", "marks", "message"),
    [
        ("Free press", ["Free", "speech"], "mark2: 'speech' is not in the text; copy the words exactly (in a translation"),
        ("Free Press", ["free press"], "mark1: 'free press' is not in the text; the text has 'Free Press' (capitals, quotes, dashes and spaces as there)"),
        ("the author\u2019s 5\u202fkm", ["author's 5 km"], "mark1: \"author's 5 km\" is not in the text; the text has 'author\u2019s 5\\u202fkm'"),
        ("The category", ["cat"], "mark1: 'cat' is not in the text as whole words"),
        ("यह कला है", ["कल"], "mark1: 'कल' is not in the text as whole words"),
        ("Free press", ["\U0001f600"], "mark1: '\U0001f600' is not in the text; copy"),
        ("a cat, a cat", ["cat"], "mark1: 'cat' is in the text 2 times; add occurrence: 1 to 2, or the words beside it"),
        ("a cat, a cat", [{"text": "cat", "occurrence": 3}], "mark1: occurrence: 3, but 'cat' is in the text only 2 times"),
        ("one two three", ["one two", "two three"], "mark1 'one two' and mark2 'two three' overlap in the text"),
        ("one", [], "at least 1 item"),
        ("one", ["one"] * 13, "at most 12 items"),
        ("one " * 301, ["one"], "at most 1200 characters"),
        ("one", [{"text": "one", "occurrence": 0}], "greater than or equal to 1"),
        ("one", [{"text": "one", "style": "circle"}], "'highlight' or 'underline'"),
    ],
)
def test_marks_errors(text: str, marks: list[Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        excerpt(text, marks)
    assert message in str(caught.value)


def test_a_mark_is_translated_with_the_passage(make_project) -> None:
    params = {"text": "Free speech", "marks": ["speech"]}
    texts, references = project_texts(load(make_project, None, **params))
    assert {t.source for t in texts} >= {"Free speech", "speech"}

    def translated(**entries: str) -> dict[str, Any]:
        listed = {t.key: TranslationEntry(source=t.source, hash=source_hash(t.source), text=entries[t.key.split(".")[-1]]) for t in texts if t.key.split(".")[-1] in entries}
        return apply_translations({"scenes": [{"id": "s", "params": params}]}, TranslationFile(entries=listed, references=references))[0]["scenes"][0]["params"]

    french = {"text": "Liberté d'expression", "marks[0]": "expression"}
    assert excerpt(**(both := translated(**french))).mark_spans() == [(10, 20)] and both["marks"] == ["expression"]
    del french["marks[0]"]
    with pytest.raises(Exception, match="'speech' is not in the text.*the words of the translated text"):
        excerpt(**translated(**french))


@pytest.mark.parametrize("preset", sorted(BUILTIN_PRESETS))
def test_text_stays_readable_on_a_band(preset: str) -> None:
    theme = Theme(ThemeConfig(preset=preset))
    for color in ("highlight", "primary", "secondary", "tertiary", "accent"):
        band = mix_colors(color, theme.background, cls_of("excerpt").band_opacity, theme=theme)
        assert contrast_ratio(hex_rgb(theme.color("text")), hex_rgb(band)) >= 4.5


# ----- fit_marked_text (builds Text, no rendering) ---------------------------------------------------------


def marked(text: str, *marks: str, width: float, font: str = "Inter") -> tuple[Any, list[Any]]:
    block, _, boxes = fit_marked_text(text, [(text.index(m), text.index(m) + len(m)) for m in marks], width, size=30, line_spacing=0.9, font=font, theme=Theme())
    return block, boxes


def glyphs_in(block: Any, box: Mobject) -> int:
    """How many glyphs have their centre in ``box``."""
    x0, x1, y0, y1 = box.get_left()[0], box.get_right()[0], box.get_bottom()[1], box.get_top()[1]
    return sum(1 for line in block.chars for g in line if g.width > 1e-6 and x0 < g.get_x() < x1 and y0 < g.get_y() < y1)


@pytest.mark.slow
@pytest.mark.parametrize("font", ["Inter", "Source Serif 4"])   # Source Serif joins "ffi", "ff" and "fi"
def test_marks_are_found_among_ligatures(font: str, tmp_path: Path) -> None:
    marks = ("office file", "affluent offices")
    with tempconfig({"media_dir": str(tmp_path)}):
        assert [len(b) for b in marked("a b c d e f g h i j k l", *"abcdefghijkl", width=50, font=font)[1]] == [1] * 12
        block, boxes = marked(OFFICE, *marks, width=50, font=font)
        assert [len(b) for b in boxes] == [1, 1] and len(block.chars) == 1
        drawn = [glyphs_in(block, b[0]) for b in boxes]
        letters = [len(m.replace(" ", "")) for m in marks]
        assert (drawn == letters) if font == "Inter" else all(d < n for d, n in zip(drawn, letters))
        for box, mark in zip(boxes, marks):   # as wide as the words alone
            alone, _ = marked(mark, mark, width=50, font=font)
            assert box[0].width == pytest.approx(alone.width, rel=0.03)
        block, boxes = marked(OFFICE, *marks, width=2.6, font=font)
        assert len(block.chars) > 4 and [sum(glyphs_in(block, line) for line in b) for b in boxes] == letters
        assert len(boxes[1]) == 2 and boxes[1][0].get_y() > boxes[1][1].get_y()
        assert len({round(line.height, 6) for b in boxes for line in b}) == 1
        assert {g.get_fill_color().to_hex() for line in block.chars for g in line if g.width > 1e-6} == {Theme().color("text")}


def test_marks_break_over_lines_in_japanese_and_arabic(tmp_path: Path) -> None:
    with tempconfig({"media_dir": str(tmp_path)}):
        _, (box,) = marked(JAPANESE, "空白がないので、文字と文字", width=3.0)
        assert len(box) >= 2 and box[0].get_y() > box[1].get_y()
        _, (whole,) = marked(ARABIC, "قدرة الآلات على محاكاة الذكاء", width=50)
        _, (box,) = marked(ARABIC, "قدرة الآلات على محاكاة الذكاء", width=4.0)
        assert len(whole) == 1 and len(box) >= 2 and box[0].get_y() > box[-1].get_y()


def test_marks_are_found_where_a_line_has_fewer_glyphs_than_letters(tmp_path: Path) -> None:
    """Inter draws "->" as one glyph, and an accent typed after its letter with it, also without ligatures."""
    text = "If a -> b and b -> c then a -> c, says the re\u0301sume\u0301 of the paper on the table."
    with tempconfig({"media_dir": str(tmp_path)}):
        block, (box, last) = marked(text, "the re\u0301sume\u0301 of", "table.", width=4.0)
        assert len(block.chars) > 2 and sum(glyphs_in(block, line) for line in (*box, *last)) == len("therésuméoftable.")
        assert all(line.height < 1.6 * max(g.height for g in block.chars[0]) for line in (*box, *last))


# ----- layout and rendering --------------------------------------------------------------------------------


@pytest.mark.slow
def test_a_tall_frame_breaks_a_mark_over_more_lines_inside_the_safe_area(make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    project = load(make_project, None, text=LAW * 3 + " " + LAW, marks=["Congress shall make no law abridging the freedom of speech, or of the press; or the right of the people peaceably to assemble. Congress"], source="US Constitution")
    lines = {}
    for size in (WIDE, TALL):
        with frame(size, tmp_path):
            scene = registry.get("excerpt").cls(project.scene("s"), project, extensions.activate(project))
            passage, (bands,), source = scene._layout(scene.safe_area)
        assert all(safe_area_of(size).contains(m, tolerance=0.01) for m in (passage, bands, source))
        assert all(a.get_bottom()[1] > b.get_top()[1] for a, b in zip(bands, bands[1:]))
        lines[size] = len(bands)
    assert lines[TALL] > lines[WIDE] and not caplog.records


@pytest.mark.render
@pytest.mark.slow
def test_marks_enter_in_order_and_earlier_ones_fade(make_project, tmp_path: Path) -> None:
    """``{reveal: mark2, at: "@word"}`` draws the mark on its word, fades mark1, and leaves the last step nothing to do."""
    project = load(make_project, None, [{"reveal": "mark2", "at": "@five"}], None)
    scene = render(project, "s", tmp_path / "media")
    played = [(t.name, scene.is_shown(t)) for t in scene.targets]
    assert played == [("text", True), ("mark1", True), ("mark2", True)]
    first, second = (t.mobject for t in scene.targets[1:])
    full = scene.band_opacity
    assert [round(float(b.get_fill_opacity()), 3) for b in (*first, *second)] == [round(full * scene.dimmed_opacity, 3)] * len(first) + [full] * len(second)
    assert len(plays(scene, "s_b2")) == 2 and plays(scene, "s_b3") == []
