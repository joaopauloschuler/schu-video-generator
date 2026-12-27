"""``$formula$``, `` `code` `` and ``**bold**`` inside a text: the parser, and how its lines are drawn."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from manim import DOWN, tempconfig

from vidgen import inline_text
from vidgen.drawable import prose_text
from vidgen.inline_marks import marked_text, parse, plain_text
from vidgen.introspect import _text_of
from vidgen.layout import fit_marked_text, fit_text, latex_available, measure_text, normalize_text
from vidgen.scenes.baselines import text_baseline
from vidgen.scenes.bullets import Bullets
from vidgen.scenes.text_card import TextCard
from vidgen.terms import Term, using_terms
from vidgen.theme import Theme

needs_latex = pytest.mark.skipif(not latex_available(), reason="needs LaTeX")


# ----- the parser ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, pieces",
    [
        (r"The slope $\frac{dy}{dx}$ is zero", [("plain", "The slope "), ("math", r"\frac{dy}{dx}"), ("plain", " is zero")]),
        ("Call `np.dot(a, b)` first", [("plain", "Call "), ("code", "np.dot(a, b)"), ("plain", " first")]),
        ("**Never** divide", [("bold", "Never"), ("plain", " divide")]),
        ("($x$), \"$y$\".", [("plain", "("), ("math", "x"), ("plain", "), \""), ("math", "y"), ("plain", "\".")]),
        ("`$x$ **b**`", [("code", "$x$ **b**")]),
        ("**Call `f` with $x$ now**", [("bold", "Call "), ("code", "f"), ("bold", " with "), ("math", "x"), ("bold", " now")]),
        (r"$5\%$ of \$3", [("math", r"5\%"), ("plain", " of $3")]),
        ("面积$r^2$是**重要**的", [("plain", "面积"), ("math", "r^2"), ("plain", "是"), ("bold", "重要"), ("plain", "的")]),
        ("**a **b**", [("plain", "**a "), ("bold", "b")]),
        (r"\$x\$, \`a\` and \*\*b\*\*", [("plain", "$x$, `a` and **b**")]),
        (r"10$\times$, $f$(2)", [("plain", "10"), ("math", r"\times"), ("plain", ", "), ("math", "f"), ("plain", "(2)")]),
        ("**S**tochastic", [("bold", "S"), ("plain", "tochastic")]),
        (r"don`t `x` in **C:\*.txt**", [("plain", "don`t "), ("code", "x"), ("plain", " in "), ("bold", r"C:\*.txt")]),
    ],
)
def test_pieces(text: str, pieces: list[tuple[str, str]]) -> None:
    assert parse(text) == pieces


@pytest.mark.parametrize(
    "text",
    [
        "It costs $5 to $10", "US$5 (A$7), 5$ or 10$", "$5M/$3M", "$HOME/$USER", "${A}/${B}", "'$' and '$', ($) or ($)", "$$x$$", "$ x $", "$a\nb$",
        "$5–$10", "US$5 and US$10", "$5 to 10$", "$10 million (US$)", "costs $5, not $10.", "$PATH:$HOME", "$(date)-$(id)", "price** and tax**.",
        r"C:\$Recycle.Bin\*", r"\\host\$share", "it`s and that`s", "``x``", "{**a,**b}", "2**3**4", "2 ** 3 ** 4", "f(**a, **b)", "**kwargs", "***x***", "a ` b", "``", "", "plain",
    ],
)
def test_texts_without_marks_stay_as_they_are(text: str) -> None:
    assert marked_text(text) is None and plain_text(text) == text


@pytest.mark.parametrize(
    "tex, shown",
    [
        (r"\pi r^2", "πr²"), (r"x \le \pi", "x ≤ π"), (r"\frac{dy}{dx}", "dy/dx"), (r"\frac{a+b}{2}", "(a+b)/2"), (r"\sqrt{x^2+y^2}", "√(x²+y²)"),
        (r"\lambda = 3", "λ = 3"), (r"e^{-\lambda t}", "e^(−λt)"), (r"x_{i+1}", "xᵢ₊₁"), (r"\text{loss} = 0", "loss = 0"), (r"90^\circ", "90°"), (r"\log{n}", "log n"),
        (r"\left(\mathbb{E}[X]\right)", "(E[X])"), (r"5\,\%", "5 %"), (r"f'(x)", "f′(x)"), (r"\hbar\omega", "ħω"),
    ],
)
def test_a_formula_as_characters(tex: str, shown: str) -> None:
    assert plain_text(f"${tex}$") == shown


def test_emoji_and_spaces_are_tidied_outside_code() -> None:
    marked = marked_text("go  🚀 **now 🚀** ok ✅ `🚀 a  b`")
    assert marked is not None and marked.text == "go now ok ✓ □ a \u00a0b"
    assert [(marked.text[run.start : run.end], run.kind) for run in marked.runs] == [("now ", "bold"), ("□ a \u00a0b", "code")]
    assert plain_text("**🚀**") == "□"
    assert normalize_text(prose_text(marked.text)) == marked.text   # where a scene finds its words


# ----- drawing -------------------------------------------------------------------------------------


@pytest.fixture
def text_media(tmp_path: Path) -> Iterator[None]:
    with tempconfig({"media_dir": str(tmp_path / "media"), "verbosity": "ERROR"}):
        yield


@pytest.fixture
def formulas_are_text(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No LaTeX: formulas are drawn as plain text."""
    inline_text._typeset.cache_clear()
    inline_text._warn_once.cache_clear()
    monkeypatch.setattr(inline_text, "latex_available", lambda: False)
    yield
    inline_text._typeset.cache_clear()


def test_a_text_without_marks_is_built_as_before(text_media: None) -> None:
    rich, plain = (fit_text("It costs $5 to $10 or 2**3**4", 2, theme=Theme(), rich=on) for on in (True, False))
    assert type(rich) is type(plain) and not hasattr(rich[0], "baseline_mark")
    assert [glyph.get_center().tolist() for line in rich for glyph in line] == [glyph.get_center().tolist() for line in plain for glyph in line]


def test_code_and_bold_words_share_the_line(text_media: None) -> None:
    block = fit_text("Call `area()` for **every** shape", 3, theme=Theme(), align="left", rich=True)
    plain = fit_text("Call area() for every shape", 3, theme=Theme(), align="left")
    assert _text_of(block, "text").replace("\n", " ") == "Call area() for every shape"
    assert block.width <= 3.001 and len(block) > 1
    assert text_baseline(block[0]) - text_baseline(block[1]) == pytest.approx(text_baseline(plain[0]) - text_baseline(plain[1]), abs=1e-3)
    word = {char: glyph for char, glyph in zip("Callarea()", block[0])}
    assert word["C"].get_bottom()[1] == pytest.approx(text_baseline(block[0]), abs=0.02)   # round letters reach a little below
    assert word["e"].get_bottom()[1] == pytest.approx(word["a"].get_bottom()[1], abs=0.01)
    before = text_baseline(block[1])
    assert text_baseline(block.copy().scale(2, about_point=[0, before, 0]).shift(DOWN)[1]) == pytest.approx(before - 1)


def test_short_code_does_not_break(text_media: None) -> None:
    def lines(text: str, width: float) -> list[str]:
        return measure_text(text, width, theme=Theme(), rich=True).lines

    assert lines("We call `np.dot(a, b)` first", 3.4) == ["We call", "np.dot(a, b)", "first"]
    assert len(lines("Run `python -m pytest -q --maxfail 1`", 3.4)) > 2


def test_a_formula_without_latex(text_media: None, formulas_are_text: None, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        for _ in range(2):
            block = fit_text(r"The area $\pi r^2$", 9, theme=Theme(), rich=True)
    assert _text_of(block, "text") == "The area πr²"
    assert [record.getMessage() for record in caplog.records] == [r"formula $\pi r^2$ is drawn as plain text: LaTeX was not found on PATH"]


@needs_latex
@pytest.mark.slow
def test_a_formula_in_a_line(text_media: None) -> None:
    theme = Theme()
    block, _, (word, area) = fit_marked_text(
        r"So **the area** $x^2$, not $\frac{1}{2}$", [(3, 11), (13, 14)], 12, size=40, theme=theme, glyphs=True, rich=True
    )
    assert _text_of(block, "text") == "So the area x², not 1/2"
    row = [glyph for glyph in block[0] if glyph.width > 1e-6]
    x, two, comma = row[9:12]
    assert list(area) == [x, two] and list(word) == row[2:9]   # an edge in a formula takes all of it
    assert x.get_bottom()[1] == pytest.approx(text_baseline(block[0]), abs=0.02) and two.get_bottom()[1] > x.get_center()[1]
    gaps = [b.get_left()[0] - a.get_right()[0] for a, b in zip(row, row[1:])]
    assert max(gaps) < 0.25 and 0 < comma.get_left()[0] - two.get_right()[0] < 0.1   # no hole where the formula stands
    assert measure_text("$x^2$ and", 12, size=40, theme=theme, rich=True).width == pytest.approx(fit_text("$x^2$ and", 12, size=40, theme=theme, rich=True).width)
    terms = [Term("area", "#00FF00", ("x",)), Term("x²", "#0000FF"), Term("2", "#0000FF")]
    with using_terms(terms):
        colored = [glyph.get_fill_color().to_hex() for glyph in fit_text("The area $2x$", 12, color="#FFFFFF", theme=theme, rich=True)[0]]
        highlighted = fit_text("The $2x$", 12, color="#FFFFFF", theme=theme, highlights={"2": "#FF0000"}, rich=True)[0]
    assert colored[:9] == ["#FFFFFF"] * 3 + ["#00FF00"] * 4 + ["#FFFFFF", "#00FF00"]
    assert [glyph.get_fill_color().to_hex() for glyph in highlighted][3:5] == ["#FF0000"] * 2


@needs_latex
@pytest.mark.slow
def test_a_tall_or_faulty_formula(text_media: None, caplog: pytest.LogCaptureFixture) -> None:
    theme = Theme()
    pitch = text_baseline(fit_text("x\nx", 9, theme=theme)[0]) - text_baseline(fit_text("x\nx", 9, theme=theme)[1])
    deep = fit_text(r"x $\underbrace{a+b}_{n}$", 9, theme=theme, rich=True)
    assert text_baseline(deep[0]) - deep.get_bottom()[1] == pytest.approx(0.4 * pitch, abs=0.01)   # stays off the next line
    tall = fit_text(r"$\begin{pmatrix} a \\ b \\ c \end{pmatrix}$", 9, theme=theme, rich=True)
    assert tall.height == pytest.approx(0.92 * pitch, abs=0.01)
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        faulty = fit_text(r"So $\nothing{x}$", 9, theme=theme, rich=True)
    assert _text_of(faulty, "text") == "So nothing x"
    assert "Undefined control sequence" in caplog.text


# ----- scenes --------------------------------------------------------------------------------------


def test_scene_params_keep_the_marks() -> None:
    items = Bullets.Params(items=["Call `f` first"])
    assert Bullets.target_names(items) == ["item1", "item:Call `f` first"]
    card: Any = TextCard.Params(text="The area is $\\pi r^2$. **Not** `2 * r`!", highlight=["$\\pi r^2$", "Not", "2 * r"], build="sentences")
    assert plain_text(card.text) == "The area is πr². Not 2 * r!"
    assert [plain_text(card.text)[a:b] for a, b in card.mark_spans()] == ["πr²", "Not", "2 * r"]
    assert card.sentence_spans() == [(0, 16), (17, 27)]
    card = TextCard.Params(text="Call `a. B` now. $x = 1. Y$. End", build="sentences")   # no sentence ends in a mark
    assert [plain_text(card.text)[a:b] for a, b in card.sentence_spans()] == ["Call a. B now.", "x = 1. Y.", "End"]
