"""Layout helpers: wrapping, fitting, beat distribution, number formatting, LaTeX detection."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from manim import UP, Paragraph, Square, Text, VGroup, config, tempconfig

from vidgen import layout
from vidgen.errors import VidgenError
from vidgen.helpers import T
from vidgen.layout import (
    auto_format,
    check_format,
    distribute,
    exact_decimals,
    fit_text,
    format_value,
    honest_format,
    measure_text,
    minus_first,
    nice_ticks,
    normalize_text,
    shrink_to_fit,
    wrap_lines,
)
from vidgen.rtl_text import RtlParagraph, RtlText
from vidgen.scenes.baselines import text_baseline
from vidgen.text_canvas import text_canvas
from vidgen.text_units import split_word
from vidgen.theme import Theme

# ----- wrapping ------------------------------------------------------------------------------


def test_normalize_text_collapses_spaces_keeps_breaks() -> None:
    assert normalize_text("  a   b\t c \n\n  d  ") == "a b c\nd"


def test_wrap_lines_greedy() -> None:
    assert wrap_lines("one two three four", 9) == ["one two", "three", "four"]


def test_wrap_lines_honours_explicit_breaks() -> None:
    assert wrap_lines("a b\nc d", 10) == ["a b", "c d"]


def test_wrap_lines_never_splits_words_and_keeps_indices() -> None:
    text = "tiny supercalifragilistic word"
    lines = wrap_lines(text, 5)
    assert lines == ["tiny", "supercalifragilistic", "word"]
    assert len("\n".join(lines)) == len(normalize_text(text))


def test_wrap_lines_rejects_zero_width() -> None:
    with pytest.raises(ValueError):
        wrap_lines("x", 0)


def test_highlight_ranges_cover_every_occurrence_across_breaks() -> None:
    t2c = layout._highlight_ranges("ab cd\nab", {"ab": "#FF0000", "d ab": "#00FF00", "": "#000000"})
    assert t2c == {"[0:2]": "#FF0000", "[6:8]": "#FF0000", "[4:8]": "#00FF00"}


@pytest.mark.parametrize(
    ("word", "pieces"),
    [
        ("don’t…(“stop”),", ["don’t…(“stop”),"]),   # no CJK character: one piece
        ("使用GPU训练3.5倍", ["使", "用", "GPU", "训", "练", "3.5", "倍"]),
        ("（注）です。」と", ["（注）", "で", "す。」", "と"]),
        ("ちょっとデータ", ["ちょっ", "と", "デー", "タ"]),
        ("他说“你好”，AI,走", ["他", "说", "“你", "好”，", "AI,", "走"]),
        ("GPU，CPU（A）", ["GPU，", "CPU", "（A）"]),
        ('说"你好"', ['说"你', '好"']),
        ("か\u3099き（", ["か\u3099", "き（"]),
        ("한국어텍스트", ["한국어텍스트"]),
        ("ภาษาไทย", ["ภาษาไทย"]),
    ],
)
def test_split_word_breaks_beside_cjk_characters_only(word: str, pieces: list[str]) -> None:
    assert split_word(word) == pieces


def test_highlight_slices_move_past_breaks_inside_cjk_text() -> None:
    normalized = "春夏秋冬 ab\n東西"
    added = layout._inserted_breaks(normalized, ["春", "夏秋", "冬", "ab", "東西"])
    assert added == [1, 3]   # the space and the explicit break are replaced, not added to
    slices = {"[0:1]": "before", "[1:3]": "between", "[2:4]": "across", "[8:10]": "after"}
    assert layout._moved_slices(slices, added) == {"[0:1]": "before", "[2:4]": "between", "[3:6]": "across", "[10:12]": "after"}


@pytest.fixture
def unit_widths(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every character is 1 wide at the reference size, so wraps can be pinned without a font."""
    monkeypatch.setattr(layout, "_ink_width", lambda text, *_: float(len(text)))
    monkeypatch.setattr(layout, "_line_metrics", lambda *_: (1.0, 1.5))


@pytest.mark.parametrize(
    ("text", "width", "lines"),
    [
        ("one two three four", 9, ["one two", "three", "four"]),
        ("a “b” (c), d…\ne f", 7, ["a “b”", "(c), d…", "e f"]),
        ("tiny supercalifragilistic word", 5, ["tiny", "supercalifragilistic", "word"]),
        ("日本語の文。次の文", 5, ["日本語の", "文。次の文"]),
        ("使用 GPU 训练", 6, ["使用 GPU", "训练"]),
        ("春夏秋", 0.5, ["春", "夏", "秋"]),
    ],
)
def test_wrap_at_measured_widths(unit_widths: None, text: str, width: float, lines: list[str]) -> None:
    measured = measure_text(text, width, size=layout._REF_SIZE, theme=Theme())
    assert measured.lines == lines and measured.width == max(len(line) for line in lines)


def test_cjk_label_stays_whole_in_a_box_as_wide_as_its_ink(monkeypatch: pytest.MonkeyPatch) -> None:
    """A table column is as wide as the ink of its cells; "。" has far less ink than its advance."""
    monkeypatch.setattr(layout, "_ink_width", lambda text, *_: len(text) - 0.6 * text.endswith("。"))
    monkeypatch.setattr(layout, "_line_metrics", lambda *_: (1.0, 1.5))
    whole = measure_text("完了。", 2.4, size=layout._REF_SIZE, theme=Theme())
    assert whole.lines == ["完了。"] and whole.width == pytest.approx(2.4) and whole.fits
    assert measure_text("完了。", 2.3, size=layout._REF_SIZE, theme=Theme()).lines == ["完", "了。"]


def test_a_cjk_unit_counts_as_too_wide_by_its_ink(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(layout, "_ink_width", lambda text, *_: len(text) - 0.6 * text.endswith("。"))
    monkeypatch.setattr(layout, "_line_metrics", lambda *_: (1.0, 1.5))
    metrics = layout._Metrics("完了。", "font", "NORMAL", "NORMAL", 0.7)
    assert metrics.widths["了。"] == 2
    assert metrics.size_for_widest_unit(layout._REF_SIZE, 1.4) == layout._REF_SIZE
    assert metrics.size_for_widest_unit(layout._REF_SIZE, 0.7) == pytest.approx(layout._REF_SIZE / 2 * 0.998)


# ----- fitting (builds Text, no rendering) ---------------------------------------------------------


@pytest.fixture
def text_media(tmp_path: Path) -> Iterator[None]:
    with tempconfig({"media_dir": str(tmp_path / "media"), "verbosity": "ERROR"}):
        yield


def test_the_baseline_of_a_line_whatever_its_letters(text_media: None) -> None:
    """Each line drawn beside an H, whose bottom is on the baseline, and alone at another size."""
    font = Theme().font
    for text in ["a nice oar", "a gypsy quay", "gyp", "—", "東京都", "рыба", "नमस्ते दुनिया", "x -> y", "السلام عليكم"]:
        cls = layout.RtlText if layout.has_rtl(text) else Text
        beside = cls(f"H {text}", font=font, font_size=20, **({"reads_rtl": False} if cls is not Text else {}))
        rest = VGroup(*beside[1:])
        drop = beside[0].get_bottom()[1] - rest.get_bottom()[1]
        alone, row = cls(text, font=font, font_size=40), fit_text(text, 50, size=40, theme=Theme())[0]
        for line in (alone.shift(UP), row):
            assert text_baseline(line) - line.get_bottom()[1] == pytest.approx(2 * drop, abs=0.01), text


def test_the_baseline_of_a_wrapped_line_and_of_loose_glyphs(text_media: None) -> None:
    block = fit_text("a nice oar\na gypsy quay\nsix more oars", 50, size=40, theme=Theme())
    first, second, third = (text_baseline(row) for row in block)
    assert first - second == pytest.approx(second - third, abs=0.01)
    glyphs = VGroup(*block[1])   # no text known: their median bottom
    assert text_baseline(glyphs) == pytest.approx(float(np.median([glyph.get_bottom()[1] for glyph in glyphs])))


@pytest.mark.slow
def test_fit_text_wraps_to_width(text_media: None) -> None:
    block = fit_text("the quick brown fox jumps over the lazy dog " * 3, 4.0, theme=Theme())
    assert block.width <= 4.0 + 1e-6
    assert len(block.submobjects) >= 3


def test_fit_text_single_short_line_unchanged(text_media: None) -> None:
    block = fit_text("Hello", 10.0, theme=Theme())
    assert len(block.submobjects) == 1


@pytest.mark.slow
def test_fit_text_fits_height_by_shrinking(text_media: None) -> None:
    long = "word " * 120
    block = fit_text(long, 6.0, 2.0, theme=Theme())
    assert block.height <= 2.0 + 1e-6 and block.width <= 6.0 + 1e-6


def test_fit_text_long_word_is_scaled_not_split(text_media: None) -> None:
    block = fit_text("https://example.com/a/very/long/path/without/spaces", 2.0, theme=Theme())
    assert block.width <= 2.0 + 1e-6 and len(block.submobjects) == 1


@pytest.mark.parametrize("width", [6.8, 1.0])
def test_a_word_wider_than_the_block_leaves_the_other_lines_full(text_media: None, width: float) -> None:
    text = "Die Donaudampfschifffahrtsgesellschaft fährt heute mit der neuen Bahn an den See"
    block, size = layout.fit_text_sized(text, width, size=48, theme=Theme())
    lines = ["Die", "Donaudampfschifffahrtsgesellschaft", "fährt heute mit der neuen Bahn an", "den See"]
    assert [row.line_style[1] for row in block] == lines
    assert 0.99 * width < block.width <= width and size == pytest.approx(48 * width / 11.34, rel=0.01)


@pytest.mark.parametrize(
    ("height", "balance", "lines", "size"),
    [
        (None, False, ["The quick brown fox", "jumps over the lazy dog", "near the river bank"], 32.0),
        (None, True, ["The quick brown fox", "jumps over the lazy", "dog near the river bank"], 32.0),
        (1.2, False, ["The quick brown fox jumps over", "the lazy dog near the river bank"], 23.523),
    ],
)
def test_a_text_whose_words_all_fit_keeps_its_size(text_media: None, height: float | None, balance: bool, lines: list[str], size: float) -> None:
    text = "The quick brown fox jumps over the lazy dog near the river bank"
    block, used = layout.fit_text_sized(text, 5.0, height, size=32, balance=balance, theme=Theme())
    assert [row.line_style[1] for row in block] == lines and used == pytest.approx(size, abs=0.001)


def test_a_tiny_output_draws_every_letter_of_a_long_line(tmp_path: Path) -> None:
    font = (Theme().font, "NORMAL", "NORMAL")
    texts = ["W" * 63, "אבגדהוזחטי" * 6]
    drawn = []
    for width, height in ((1920, 1080), (160, 90)):
        layout._ink_width.cache_clear()
        with tempconfig({"media_dir": str(tmp_path / str(width)), "pixel_width": width, "pixel_height": height}):
            block = fit_text(texts[0], 99, size=48, theme=Theme())
            drawn.append([layout._ink_width(text, *font) for text in texts] + [block.width, len(block[0])])
    layout._ink_width.cache_clear()
    assert drawn[1] == pytest.approx(drawn[0]) and drawn[0][-1] == 63


def test_text_canvas_grows_and_is_restored_after_an_error() -> None:
    with tempconfig({"pixel_width": 160, "pixel_height": 90}):
        with pytest.raises(RuntimeError), text_canvas(["x" * 100] * 20, 48):
            assert config.pixel_width > 1600 and config.pixel_height > 500
            raise RuntimeError
        assert (config.pixel_width, config.pixel_height) == (160, 90)


def test_fit_text_squeeze_prefers_one_line(text_media: None) -> None:
    text = "a moderately long line of text"
    wrapped = fit_text(text, 4.0, theme=Theme())
    natural = fit_text(text, 100.0, theme=Theme()).width
    squeezed = fit_text(text, natural / 1.2, squeeze=1.3, theme=Theme())
    assert len(wrapped.submobjects) > 1 and len(squeezed.submobjects) == 1


def test_fit_text_balance_evens_out_lines(text_media: None) -> None:
    text = "Manual reports every single week"
    greedy = fit_text(text, 5.0, size=32, theme=Theme())
    even = fit_text(text, 5.0, size=32, theme=Theme(), balance=True)
    assert len(greedy) == len(even) == 2
    assert even.width < greedy.width and even[-1].width > greedy[-1].width   # no lone last word
    assert len(fit_text("Short", 5.0, theme=Theme(), balance=True)) == 1


@pytest.mark.slow
def test_measure_text_estimates_fit_text(text_media: None) -> None:
    theme = Theme()
    for text, width in [("the quick brown fox jumps over the lazy dog " * 2, 4.0), ("Apollo 11", 3.0), ("one two three", 1.5)]:
        for balance in (False, True):
            m = measure_text(text, width * 0.97, size=32, theme=theme, balance=balance)
            built = fit_text(text, width, size=32, theme=theme, balance=balance)
            assert len(built) <= len(m.lines) <= len(built) + 1
            assert m.height == pytest.approx(built.height, rel=0.15) and m.fits
    long = measure_text("https://example.com/a/very/long/path", 2.0, theme=theme)
    assert not long.fits and long.lines == ["https://example.com/a/very/long/path"] and long.width > 2.0
    with pytest.raises(VidgenError, match="text is empty"):
        measure_text("  ", 2.0, theme=theme)


def test_fit_text_highlight_colors_glyphs(text_media: None) -> None:
    block = fit_text("plain red plain", 20.0, highlights={"red": "#FF0000"}, theme=Theme())
    colors = [g.get_color().to_hex().upper() for g in block[0]]
    assert colors.count("#FF0000") == 3


def test_fit_text_wraps_japanese_and_colors_across_a_break(text_media: None) -> None:
    text = "日本語の文章は単語の間に空白がないので、文字と文字の間で行を折り返す必要があります。"
    block, size = layout.fit_text_sized(text, 5.0, size=32, highlights={text[5:30]: "#FF0000"}, theme=Theme())
    assert len(block) > 2 and block.width <= 5.0 + 1e-6 and size > 32 * 0.95
    # The slice Manim colours, not the glyphs: without a Japanese font a character is several shapes.
    (key,) = block.lines_text.t2c
    start, end = map(int, key[1:-1].split(":"))
    colored = block.lines_text.original_text[start:end]
    assert "\n" in colored and colored.replace("\n", "") == text[5:30]


@pytest.mark.slow
def test_fit_text_keeps_letters_on_their_line_with_ligatures(text_media: None) -> None:
    """Step 221: the serif heading font draws "fi" as one glyph; Manim splits a Paragraph's
    glyphs into lines by counting characters, so "fibrosis in" took the next line's first letter
    ("Cystic fibrosis i / n a family"). Each line's glyphs must stay at that line's height; a font
    without ligatures is built as before (spaces not counted as glyphs)."""
    from vidgen.config import ThemeConfig

    serif = Theme(ThemeConfig(preset="light_academic"))
    block = fit_text("Cystic fibrosis in a family", 4.0, 3.0, size=48, role="heading", weight="BOLD", theme=serif, balance=True)
    assert len(block) == 3
    lowest = min(line.height for line in block)
    for line in block:          # a letter taken from the next line sits a line pitch lower
        drawn = [g for g in line if g.has_points()]
        assert max(g.get_y() for g in drawn) - min(g.get_y() for g in drawn) < 0.5 * lowest
    plain = fit_text("Cystic fibrosis in a family", 4.0, 3.0, size=48, weight="BOLD", theme=Theme(), balance=True)
    assert not plain.consider_spaces_as_chars and sum(len(line) for line in plain) == len("Cysticfibrosisinafamily")


def test_right_to_left_text_keeps_every_glyph(text_media: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("vidgen.runtime._theme", Theme())
    for text in ("שלום", "العربية"):
        drawn = T(text)
        assert len(drawn) == len(text) and all(glyph.has_points() for glyph in drawn)
        assert drawn.original_text == text
    assert len(T("אבג", disable_ligatures=True)) == 3
    assert len(T("a < b & אב")) == 6
    assert type(T("Hello")) is Text and type(fit_text("Hello", 5.0, theme=Theme())) is Paragraph


def test_right_to_left_paragraph(text_media: None) -> None:
    text = "הגרדיאנט יורד לאט צעד אחר צעד עד שהוא מגיע לתחתית העמק"
    block = fit_text(text, 4.0, size=32, theme=Theme())
    lines = block.lines_text.original_text.split("\n")
    assert len(lines) > 1 and " ".join(lines) == text and block.width <= 4.0 + 1e-6
    assert [len(row) for row in block] == [len(line.replace(" ", "")) for line in lines]
    assert all(above.get_bottom()[1] > below.get_top()[1] for above, below in zip(block, block[1:]))


def test_right_to_left_line_is_coloured_and_read_from_the_right(text_media: None) -> None:
    red = "#FF0000"
    for text, needle, count in (("מודל GPT", "GPT", 3), ("מודל טוב.", ".", 1)):
        (row,) = fit_text(text, 20.0, highlights={needle: red}, theme=Theme())
        is_red = [glyph.get_color().to_hex().upper() == red for glyph in row]
        assert is_red.count(True) == count
        assert max(g.get_x() for g, on in zip(row, is_red) if on) < min(g.get_x() for g, on in zip(row, is_red) if not on)


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_right_to_left_paragraph_places_lines_like_manim(text_media: None, align: str) -> None:
    lines, size = ("Hop on", "a much longer line", "end"), 30.0
    settings = {"font": Theme().font, "weight": "NORMAL", "slant": "NORMAL", "line_spacing": 0.7}
    _, pitch = layout._line_metrics(**settings)
    ours = RtlParagraph(*lines, pitch=pitch * size / layout._REF_SIZE, font_size=size, alignment=align, **settings)
    manims = Paragraph(*lines, font_size=size, alignment=align, **settings)
    for row, expected in zip(ours, manims, strict=True):
        assert len(row) == len(expected) and row.get_center() == pytest.approx(expected.get_center(), abs=0.005)
        assert row.width == pytest.approx(expected.width, abs=0.005)


def test_right_to_left_text_does_not_share_manims_cached_drawing(text_media: None) -> None:
    ours, manims = RtlText("שלום"), Text("שלום")
    assert ours._text2hash("#FFFFFF") != manims._text2hash("#FFFFFF")


def test_fit_text_empty_is_an_error(text_media: None) -> None:
    with pytest.raises(VidgenError):
        fit_text("   ", 5.0, theme=Theme())


def test_shrink_to_fit_never_enlarges() -> None:
    sq = Square(side_length=2)
    shrink_to_fit(sq, 10, 10)
    assert sq.width == pytest.approx(2)
    shrink_to_fit(sq, 1, 10)
    assert sq.width == pytest.approx(1)
    shrink_to_fit(sq, None, 0.5)
    assert sq.height == pytest.approx(0.5)


# ----- distribution of reveal steps over beats ------------------------------------------------------


@pytest.mark.parametrize(
    ("steps", "beats", "expected"),
    [
        (3, 3, [[0], [1], [2]]),
        (2, 4, [[0], [1], [], []]),
        (5, 2, [[0, 1, 2], [3, 4]]),
        (7, 3, [[0, 1, 2], [3, 4], [5, 6]]),
        (4, 1, [[0, 1, 2, 3]]),
        (3, 0, [[0, 1, 2]]),
        (0, 2, [[], []]),
    ],
)
def test_distribute(steps: int, beats: int, expected: list[list[int]]) -> None:
    plan = distribute(steps, beats)
    assert plan == expected
    assert [i for b in plan for i in b] == list(range(steps))


def test_distribute_balanced_for_many_cases() -> None:
    for steps in range(1, 30):
        for beats in range(1, 10):
            sizes = [len(b) for b in distribute(steps, beats)]
            assert len(sizes) == beats and sum(sizes) == steps
            if steps >= beats:
                assert max(sizes) - min(sizes) <= 1 and sizes == sorted(sizes, reverse=True)


def test_distribute_rejects_negative() -> None:
    with pytest.raises(ValueError):
        distribute(-1, 2)
    with pytest.raises(ValueError, match="closing"):
        distribute(3, 2, closing=-1)


@pytest.mark.parametrize(
    ("steps", "beats", "closing", "expected"),
    [
        (5, 4, 1, [[0], [1], [2], [3, 4]]),              # as many beats as items: the last one is shared
        (5, 6, 1, [[0], [1], [2], [3], [4], []]),
        (6, 5, 2, [[0], [1], [2], [3], [4, 5]]),
        (6, 4, 2, [[0], [1], [2], [3, 4, 5]]),
        (6, 6, 3, [[0], [1], [2], [3], [4], [5]]),
        (7, 4, 1, [[0, 1], [2, 3], [4, 5], [6]]),        # more items than beats: grouped as without closing
        (2, 1, 1, [[0, 1]]),
        (3, 2, 9, [[0, 1], [2]]),                        # closing steps only
    ],
)
def test_distribute_closing_steps(steps: int, beats: int, closing: int, expected: list[list[int]]) -> None:
    assert distribute(steps, beats, closing) == expected


def test_distribute_closing_keeps_every_step_once_in_order() -> None:
    for steps, beats, closing in itertools.product(range(12), range(1, 9), range(5)):
        plan = distribute(steps, beats, closing)
        assert len(plan) == beats and [k for beat in plan for k in beat] == list(range(steps))
        content = max(0, steps - closing)
        if closing and 0 < content <= beats:
            assert all(plan[i][0] == i for i in range(content))
        else:
            assert plan == distribute(steps, beats)


PARTICIPANTS = ["app", "server"]
NODES = ["a", "b", "c"]
BARS = {"labels": ["a", "b", "c"], "values": [1, 2, 3]}
POINTS = [{"name": "ours", "points": [[1, 1], [2, 2], [3, 4]]}, {"name": "theirs", "points": [[1, 2], [2, 3], [3, 3]]}]


@pytest.mark.parametrize(
    ("kind", "params", "closing_params", "items", "closing"),
    [
        ("sequence", {"participants": PARTICIPANTS, "messages": ["app -> server: a", "server --> app: b"]}, {"highlight": ["message1"]}, 2, 1),
        ("chat", {"people": ["a", "b"], "messages": ["a: x", "b: y"]}, {"highlight": "message1"}, 2, 1),
        ("diagram", {"nodes": NODES, "edges": ["a -> b -> c"]}, {"highlight": ["a", "b"]}, 3, 1),
        ("icon_grid", {"items": [{"icon": "star", "label": label} for label in NODES]}, {"highlight": 0}, 3, 1),
        ("levels", {"shape": "pyramid", "levels": [{"label": label} for label in NODES]}, {"highlight": 0}, 3, 1),
        ("ranges", {"rows": [{"label": label, "from": 1, "to": 2} for label in NODES]}, {"highlight": 0}, 3, 1),
        ("waterfall", {"start": {"label": "a", "value": 3}, "steps": [{"label": "b", "change": 1}], "total": {"label": "c"}}, {"highlight": "b"}, 3, 1),
        ("box_plot", {"groups": [{"name": name, "values": [1, 2, 3, 4, 5]} for name in NODES]}, {"highlight": "b"}, 3, 1),
        ("timeline", {"events": [{"date": "1", "title": "a"}, {"date": "2", "title": "b"}]}, {"highlight": 0}, 2, 1),
        ("pie", {"labels": NODES, "values": [1, 2, 3], "reveal": "per_beat"}, {"highlight": 0}, 3, 1),
        ("bar_chart", {**BARS, "reveal": "per_beat"}, {"highlight": 0}, 3, 1),
        ("bar_chart", {**BARS, "changes": [[2, 3, 4]]}, {"highlight": 0}, 2, 1),
        ("heatmap", {"values": [[1, 2], [3, 4]], "reveal": "rows"}, {"highlight": ["row1"]}, 2, 1),
        ("histogram", {"values": [1, 2, 2, 3, 5], "bins": 4, "mean": True}, {"highlight": [0]}, 2, 1),
        ("process", {"stages": NODES}, {"loop": True}, 3, 1),
        ("comparison", {"columns": [{"heading": "A", "points": ["x"]}, {"heading": "B", "points": ["y"]}]}, {"verdict": "Both"}, 2, 1),
        ("scatter", {"series": POINTS}, {"trend": "all"}, 2, 1),
        ("scatter", {"series": POINTS}, {"trend": "all", "highlight": ["ours@1"]}, 2, 2),
        ("network", {"layers": [2, 3, 1], "passes": 0}, {"passes": 2, "highlight": ["1.1", "2.1"]}, 3, 3),
        ("network", {"layers": [2, 3, 1], "passes": 0}, {"passes": 1}, 3, 1),
    ],
)
def test_scene_types_count_their_closing_steps(
    kind: str, params: dict[str, Any], closing_params: dict[str, Any], items: int, closing: int, make_project, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vidgen import extensions, registry
    from vidgen.project import Project
    from vidgen.scene import NarratedScene

    seen: list[tuple[int, int]] = []
    monkeypatch.setattr(NarratedScene, "reveal", lambda self, steps, fraction=0.7, cap=1.2, closing=0: seen.append((len(steps), closing)))
    monkeypatch.setattr(NarratedScene, "finish", lambda self: None)
    beats = [{"text": "One."}]
    scenes = [{"id": f"s{n}", "type": kind, "params": p, "beats": beats} for n, p in enumerate((params, {**params, **closing_params}))]
    project = Project.load(make_project({"title": "Closing", "scenes": scenes}))
    theme = extensions.activate(project)
    for spec in project.config.scenes:
        registry.get(spec.type).cls(spec, project, theme).construct()
    assert seen == [(items, 0), (items + closing, closing)]


def test_end_card_lines_stand_at_equal_steps(text_media: None, make_project, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import extensions, registry
    from vidgen.project import Project
    from vidgen.scene import NarratedScene

    monkeypatch.setattr(NarratedScene, "reveal", lambda self, steps, **_: None)
    monkeypatch.setattr(NarratedScene, "finish", lambda self: None)
    params = {"lines": ["Sun and moon", "Any gypsy", "Sun and moon", "Sun and moon"]}
    project = Project.load(make_project({"title": "End", "scenes": [{"id": "a", "type": "end_card", "params": params, "duration": 1}]}))
    theme = extensions.activate(project)
    scene = registry.get("end_card").cls(project.config.scenes[0], project, theme)
    scene.construct()
    rows = scene._lines(12.0)
    bottoms = [row[1 if "gypsy" in row.original_text else 2].get_bottom()[1] for row in rows]   # an n each
    assert np.diff(bottoms) == pytest.approx([bottoms[1] - bottoms[0]] * 3, abs=0.01)
    assert rows[1].get_bottom()[1] - rows[2].get_top()[1] == pytest.approx(scene.line_gap, abs=0.02)


# ----- numbers -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lo", "hi", "n", "expected"),
    [
        (0, 10, 6, [0, 2, 4, 6, 8, 10]),
        (1.41, 2.25, 6, [1.4, 1.6, 1.8, 2.0, 2.2, 2.4]),
        (1.41, 2.25, 5, [1.25, 1.5, 1.75, 2.0, 2.25]),
        (-12, 30, 6, [-20, -10, 0, 10, 20, 30]),
        (5, 5, 5, [4.5, 4.75, 5.0, 5.25, 5.5]),
    ],
)
def test_nice_ticks(lo: float, hi: float, n: int, expected: list[float]) -> None:
    ticks = nice_ticks(lo, hi, n)
    assert ticks == pytest.approx(expected)
    assert ticks[0] <= lo and ticks[-1] >= hi and 2 <= len(ticks) <= n


def test_nice_ticks_swapped_bounds() -> None:
    assert nice_ticks(10, 0, 6) == nice_ticks(0, 10, 6)


@pytest.mark.parametrize(
    ("values", "fmt"),
    [([1, 2, 3], "{:,.0f}"), ([1.5, 2], "{:,.1f}"), ([0.25, 3.1], "{:,.2f}"), ([0.12345], "{:,.2f}"), ([1200.0], "{:,.0f}")],
)
def test_auto_format(values: list[float], fmt: str) -> None:
    assert auto_format(values) == fmt


@pytest.mark.parametrize(
    ("value", "fmt", "unit", "text"),
    [
        (1234.5, None, "", "1,234"),
        (12.5, "{:.1f}", " ms", "12.5 ms"),
        (0.5, "{:.0%}", "", "50%"),
        (3, "{:,.2f}", "%", "3.00%"),
        (-4.25, auto_format([-4.25]), "", "-4.25"),
        (-5, "${:,.0f}", "", "-$5"),
        (-1200, "R${:,.0f}", "", "-R$1,200"),
        (-0.4, "${:,.0f}", "", "$0"),
        (5, "${:,.0f}", "k", "$5k"),
        (-5, "T = {:.0f}", "", "T = -5"),
        (-5, "EUR {:.0f}", "", "EUR -5"),
        (-5, "{:.0f}", " €", "-5 €"),
    ],
)
def test_format_value(value: float, fmt: str | None, unit: str, text: str) -> None:
    assert format_value(value, fmt, unit) == text


@pytest.mark.parametrize(
    ("values", "texts"),
    [
        ([0.0004, 0.0012], ["0.0004", "0.0012"]),
        ([0.004, 0.012], ["0.004", "0.012"]),
        ([0.00012, 0.0345], ["0.0001", "0.0345"]),
        ([1 / 3000], ["0.000333"]),
        ([0.00012, 3], ["0", "3"]),
        ([0.003, 0.2], ["0.0", "0.2"]),
        ([0.0345], ["0.03"]),
        ([5.5e-17], ["0"]),
        ([-0.001, 3], ["0", "3"]),
        ([0, 0.0], ["0", "0"]),
        ([], []),
    ],
)
def test_auto_format_small_values(values: list[float], texts: list[str]) -> None:
    assert [format_value(v, auto_format(values)) for v in values] == texts


def test_auto_format_explicit_limit_is_hard() -> None:
    assert auto_format([0.0004], 2) == "{:,.0f}"


@pytest.mark.parametrize(
    ("values", "texts"),
    [
        ([1, 2.5], ["1.0", "2.5"]),
        ([99.999, 5], ["99.999", "5.000"]),          # not a false whole number
        ([0.004, 12], ["0.004", "12.000"]),          # not a false zero
        ([0.912, 0.914], ["0.912", "0.914"]),        # not a false equality
        ([0.995, 0.996], ["0.995", "0.996"]),        # neither 0.99 nor a false 1.00
        ([0.00012, 3], ["0.0001", "3.0000"]),
        ([1 / 3000], ["0.000333"]),                  # auto_format's own digits stay
        ([1 / 3, 2 / 3], ["0.33", "0.67"]),
        ([0.125, 0.3], ["0.125", "0.300"]),          # as written
        ([0.0625, 3], ["0.0625", "3.0000"]),
        ([1234.567, -1.125], ["1,234.567", "-1.125"]),
        ([0.125, 3.14159], ["0.12", "3.14"]),        # not all end within 4 decimals
        ([0.1 + 0.2, 1.125], ["0.300", "1.125"]),    # float noise is not a digit
        ([12345678.125, 0.5], ["12,345,678.125", "0.500"]),
        ([0.1 + 0.2 - 0.3, 1], ["0", "1"]),          # float noise beside 1
        ([2e-16, 0.8], ["2 × 10⁻¹⁶", "0.8"]),        # p-values
        ([1.23456789012e-50, 0.8], ["1.23 × 10⁻⁵⁰", "0.8"]),
        ([0.5, 0.004, 0.00001], ["0.500", "0.004", "10⁻⁵"]),   # never over 4 decimals
        ([0.00003, 0.5], ["3 × 10⁻⁵", "0.5"]),
        ([-0.0000312345, 0, 0.5], ["-3.12 × 10⁻⁵", "0.0", "0.5"]),
        ([0.00003, 0.01], ["3 × 10⁻⁵", "0.01"]),
        ([2e-12, 5e-12], ["2 × 10⁻¹²", "5 × 10⁻¹²"]),
        ([0.00004], ["0.00004"]),
        ([0.0004, 0.5], ["0.0004", "0.5000"]),
        ([], []),
    ],
)
def test_honest_format(values: list[float], texts: list[str]) -> None:
    assert [format_value(v, honest_format(values)) for v in values] == texts


def test_exact_decimals() -> None:
    assert [exact_decimals(v) for v in ([], [3], [0.1 + 0.2], [2, 1.25], [0.125], [0.0625, 0.5])] == [0, 0, 1, 2, 3, 4]
    assert exact_decimals([0.5, 1 / 3]) is exact_decimals([0.03125]) is exact_decimals([0.125], most=2) is None
    assert exact_decimals([1234567890.12]) == 2


def test_honest_format_without_the_exact_decimals() -> None:
    assert honest_format([0.125, 0.3], exact=False) == "{:,.2f}" and honest_format([0.996], exact=False) == "{:,.3f}"


def test_only_an_automatic_format_writes_powers_of_ten() -> None:
    automatic = honest_format([0.00003, 0.5])
    assert format_value(0.00003, automatic, " s") == "3 × 10⁻⁵ s"
    assert format_value(0.00003, str(automatic), " s") == format_value(0.00003, "{:.1f}", " s") == "0.0 s"
    assert format_value(0.1 + 0.2 - 0.3, honest_format([0.1 + 0.2 - 0.3], [2])) == "0"   # noise beside an unlabelled value


def test_honest_format_unlabelled_values_only_count_for_auto_format() -> None:
    assert honest_format([1, 2], [1.001, 1.002]) == "{:,.0f}"
    assert honest_format([1, 2], [1.25]) == "{:,.2f}"


def test_format_value_never_writes_negative_zero() -> None:
    assert format_value(-0.001, "{:.1%}") == "-0.1%"
    assert format_value(-0.0001, "{:.1%}", " x") == "0.0% x"
    assert format_value(-0.0, "{:.2f}") == "0.00"
    assert format_value(float("-inf")) == "-inf"


@pytest.mark.parametrize(
    ("text", "written"),
    [("$−5", "−$5"), ("US$-.5", "-US$.5"), ("€ -5", "-€ 5"), ("−$5", "−$5"), ("$5-6", "$5-6"), ("$-", "$-"), ("a $-5", "a $-5")],
)
def test_minus_first(text: str, written: str) -> None:
    assert minus_first(text) == written


def test_format_value_bad_pattern() -> None:
    with pytest.raises(VidgenError, match="invalid number format"):
        format_value(1, "{:q}")
    with pytest.raises(ValueError):
        check_format("{0} {1}")
    assert check_format("{:.1f}x") == "{:.1f}x"


# ----- LaTeX ---------------------------------------------------------------------------------------


def test_require_latex_mentions_miktex(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(layout.shutil, "which", lambda name: None)
    assert not layout.latex_available()
    assert "dvisvgm" in layout.missing_latex_tools()
    with pytest.raises(VidgenError, match="MiKTeX") as info:
        layout.require_latex("scene 'eq'")
    assert "scene 'eq' needs LaTeX" in str(info.value)


def test_require_latex_ok_when_tools_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(layout.shutil, "which", lambda name: f"/usr/bin/{name}")
    layout.require_latex("x")
    assert layout.latex_available()
