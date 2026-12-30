"""Warnings when a ``web`` scene's page asks for a font or a weight it does not get, and a theme font named with its weight."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from test_project_fonts import FAMILY, make_font
from vidgen import fonts
from vidgen.browser import chromium
from vidgen.web import asked_fonts, clip
from vidgen.web.asked_fonts import AskedFont, AskedFonts, PageFace, canvas_font, chosen_face, element_font, family_warning, first_family, page_face, weight_warning
from vidgen.web.entry import WebEntry
from vidgen.web.page import WebPage

INTER = [PageFace("Inter", 400, 400, False), PageFace("Inter", 700, 700, False), PageFace("Inter", 400, 400, True)]


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fonts, "installed_families", lambda: ("Rubik", "Lato", "Inter"))


def theme_of(root: Path, **settings: Any) -> dict[str, Any]:
    from vidgen.config import ThemeConfig
    from vidgen.theme import Theme
    from vidgen.web.inputs import page_theme

    return page_theme(Theme(ThemeConfig(**settings)), 1080 / (72 * 8), fonts.project_fonts(root))


# ----- the comparison, without a browser ---------------------------------------------------------


@pytest.mark.parametrize("families, first", [
    ("Inter, sans-serif", "Inter"), ('"Titan One", serif', "Titan One"), ('"A, \\"B\\"", serif', 'A, "B"'), ('"serif"', "serif"),
    ("serif", None), ("Sans-Serif, Inter", None), ("ui-rounded, Inter", None), ("-apple-system, Inter", None), ("BlinkMacSystemFont", None),
    ("math", None), ("emoji", None), ("cursive", None), ("", None),
])
def test_the_first_family_of_a_list(families: str, first: str | None) -> None:
    assert first_family(families) == first


def test_what_a_canvas_and_an_element_ask_for() -> None:
    assert canvas_font('italic 900 small-caps * "Titan One", serif') == AskedFont("Titan One", 900, True)
    assert canvas_font("bold * Inter") == AskedFont("Inter", 700, False)
    assert canvas_font("* Inter") == AskedFont("Inter", 400, False)
    assert canvas_font("900 * sans-serif") is None
    assert element_font('"Lato Black", serif', "650", "oblique 10deg") == AskedFont("Lato Black", 650, True)
    assert page_face('"My Font"', "normal", "normal") == PageFace("My Font", 400, 400, False)
    assert page_face("Lato", "auto", "normal") == PageFace("Lato", 1, 1000, False)
    assert page_face("Lato", "100 900", "italic") == PageFace("Lato", 100, 900, True)


@pytest.mark.parametrize("weight, italic, faces, heaviest", [
    (900, False, INTER, 700), (800, False, INTER, 700), (799, False, INTER, None), (600, False, INTER, None), (700, False, INTER, None),
    (700, True, INTER, 400),                                             # CSS takes the style first: a smeared italic
    (600, False, INTER[:1], 400), (599, False, INTER[:1], None),
    (700, True, INTER[:1], 400),                                         # no italic face: the upright one
    (900, False, [PageFace("inter", 100, 900, False)], None), (900, False, [PageFace("Inter", 300, 700, False)], 700),
    (900, False, [*INTER, PageFace("Inter", 800, 800, False)], None),    # near enough
    (600, False, [INTER[0], PageFace("Inter", 900, 900, False)], None),  # the heavier one is drawn
    (900, False, [PageFace("Lato", 400, 400, False)], None),             # another family
])
def test_when_a_weight_is_a_warning(weight: int, italic: bool, faces: list[PageFace], heaviest: int | None) -> None:
    warning = weight_warning(AskedFont("Inter", weight, italic), faces)
    assert (warning is None) == (heaviest is None)
    if heaviest is not None:
        assert warning is not None and f" there is {heaviest}: " in warning


def test_the_face_css_picks() -> None:
    faces = [PageFace("Inter", w, w, False) for w in (400, 700, 800, 900)]
    assert chosen_face(AskedFont("Inter", 750, False), faces) == faces[2]
    assert chosen_face(AskedFont("Inter", 950, False), faces) == faces[3]


def test_the_words_of_the_warnings(tmp_path: Path, installed: None) -> None:
    make_font(tmp_path / "fonts" / "Lato Black.ttf", "Lato", weight=900, style="Black")
    reading = {"canvas": ["900 * Inter", "bold * Rubik"], "elements": [['"Lato Black"', "400", "normal"], ["Nowhere", "400", "normal"],
                                                                      ['"JetBrains Mono NL"', "400", "normal"]],
               "faces": [["Inter", "400", "normal"], ["Inter", "700", "normal"], ["Lato", "900", "normal"]]}
    theme = theme_of(tmp_path)
    said = AskedFonts()
    assert said.warnings(reading, theme, tmp_path) == [
        'the page asks for Inter 900, but the heaviest Inter there is 700: '
        'ask for 700, or, if Google Fonts has a heavier one, vidgen font fetch "Inter" --weight 900',
        'the page asks for "JetBrains Mono NL", which vidgen gives a page only when the theme names it: '
        'add it to the theme, for example theme: {fonts: {page: "JetBrains Mono NL"}}',
        'the page asks for "Lato Black", but this project has it as "Lato" 900: use that family and font-weight',
        'the page asks for "Nowhere", which is not in the project\'s fonts/, so its text is drawn in a fallback font: '
        'vidgen font fetch "Nowhere" if Google Fonts has it, else ask for a font the project has',
        'the page asks for "Rubik", which is not in the project\'s fonts/ (it is installed on this computer, so another computer draws '
        'another font): vidgen font fetch "Rubik" if Google Fonts has it, else ask for a font the project has',
    ]
    assert said.warnings(reading, theme, tmp_path) == []
    # a weight that moves is told once per hundred; an italic one is another file to fetch
    moving = {**reading, "canvas": [f"{w} * Inter" for w in range(810, 900, 10)] + ["italic 900 * Inter"]}
    assert len(said.warnings(moving, theme, tmp_path)) == 2


def test_a_family_only_the_page_declares_is_not_one_to_fetch(tmp_path: Path) -> None:
    reading = {"canvas": ["900 * Marker"], "elements": [], "faces": [["Marker", "normal", "normal"]]}
    assert AskedFonts().warnings(reading, theme_of(tmp_path), tmp_path) == [
        "the page asks for Marker 900, but the heaviest Marker the page declares is 400: "
        "ask for 400, or declare the weight its font file has (without one it is 400)"]


def test_a_family_named_by_another_warning_is_not_named_again(tmp_path: Path, installed: None) -> None:
    reading = {"canvas": ['* "Space Grotesk"', "* Nowhere"], "elements": [], "faces": []}
    assert AskedFonts().warnings(reading, {"fonts": {}, "missing_fonts": ["nowhere"]}, tmp_path, {"spacegrotesk"}) == []


# ----- a theme font named with its weight --------------------------------------------------------


def test_a_theme_font_named_with_its_weight(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    black = make_font(tmp_path / "fonts" / "black.ttf", weight=900, style="Black")
    regular = make_font(tmp_path / "fonts" / "regular.ttf")
    own = [{"family": FAMILY, "weight": "900", "style": "normal", "url": "/fonts/black.ttf"},
           {"family": FAMILY, "weight": "400", "style": "normal", "url": "/fonts/regular.ttf"}]
    assert theme_of(tmp_path)["font_files"] == theme_of(tmp_path, font=FAMILY)["font_files"] == own
    for settings in ({"font": f"{FAMILY} Black"}, {"fonts": {"heading": f"{FAMILY} black"}}):
        assert theme_of(tmp_path, **settings)["font_files"] == [*own, {**own[0], "family": f"{FAMILY} Black", "weight": "1 1000"}]
    monkeypatch.setattr(fonts, "_project_registered", {})
    fonts.register_project_fonts(tmp_path, tmp_path / "build")
    assert fonts.font_file(f"{FAMILY} Black") == fonts.font_file(f"{FAMILY} Black", bold=True) == black
    assert fonts.font_file(FAMILY) == regular and fonts.font_file(f"{FAMILY} Thin") is None


def test_a_variable_fonts_default_style_keeps_its_weight_on_a_page(tmp_path: Path) -> None:
    from vidgen.web.inputs import theme_css

    make_font(tmp_path / "fonts" / "v.ttf", weight=300, style="Light", wght=(300, 700))
    own = {"family": FAMILY, "weight": "300 700", "style": "normal", "url": "/fonts/v.ttf"}
    assert theme_of(tmp_path, font=FAMILY)["font_files"] == [own]
    theme = theme_of(tmp_path, font=f"{FAMILY} Light")
    assert theme["font_files"] == [own, {**own, "family": f"{FAMILY} Light", "weight": "1 1000", "variation": '"wght" 300'}]
    assert "font-weight: 1 1000; font-style: normal; font-variation-settings: \"wght\" 300; }" in theme_css(theme)
    assert f'this project has it as "{FAMILY}" 300: use' in family_warning(f"{FAMILY} Light", fonts.project_fonts(tmp_path), [])


# ----- in Chromium -------------------------------------------------------------------------------

SETTER_CHECK = """() => {
  const log = [];
  const attempt = (work) => { try { log.push(String(work())); } catch (error) { log.push(`${error.name}: ${error.message}`); } };
  const property = Object.getOwnPropertyDescriptor(CanvasRenderingContext2D.prototype, 'font');
  log.push([property.enumerable, property.configurable, typeof property.get, typeof property.set].join());
  for (const c of [document.createElement('canvas').getContext('2d'), new OffscreenCanvas(8, 8).getContext('2d')]) {
    let read = 0;
    const values = ['italic 900 12.5px "A, B"', 'no font', '', null, undefined, 7, 'inherit', '2em X', {toString() { read += 1; return `${10 + read}px O`; }},
                    Symbol('s'), {toString() { throw new Error('mine'); }}];
    for (const value of values) attempt(() => { c.font = value; return c.font; });
    c.font = '20px S'; c.save(); c.font = '30px T'; c.restore();
    log.push(c.font, read, Object.keys(c).length);
    for (let i = 0; i < 5000; i += 1) c.font = `${10 + i / 7}px Moving`;
    log.push(c.font, c.measureText('Ag').width);
  }
  attempt(() => { CanvasRenderingContext2D.prototype.font = '1px X'; });
  class Mine extends CanvasRenderingContext2D { set font(value) { super.font = `bold ${value}`; } get font() { return super.font; } }
  const mine = Object.setPrototypeOf(document.createElement('canvas').getContext('2d'), Mine.prototype);
  attempt(() => { mine.font = '9px M'; return mine.font; });
  Object.defineProperty(CanvasRenderingContext2D.prototype, 'font', {...property, set(value) { property.set.call(this, value.replace('Old', 'New')); }});
  const wrapped = document.createElement('canvas').getContext('2d');
  attempt(() => { wrapped.font = '9px Old'; return wrapped.font; });
  Set.prototype.has = () => { throw new Error('changed'); };
  attempt(() => { wrapped.font = '8px Late'; return wrapped.font; });
  return log;
}"""


@pytest.mark.slow
@pytest.mark.render
def test_the_watched_canvas_font_behaves_as_chromiums_own(needs_chromium: None) -> None:
    with chromium.Chromium("a test") as started:
        def answers(script: str) -> list[Any]:
            page = started.browser.new_page()
            page.add_init_script(script=script)
            page.goto("data:text/html,<p>A</p>")
            return page.evaluate(SETTER_CHECK)

        plain = answers("")
        assert plain[1] == 'italic 900 12.5px "A, B"' and plain[-1] == "8px Late"
        assert answers(asked_fonts.helper_source()) == plain
        assert answers("delete window.OffscreenCanvasRenderingContext2D;" + asked_fonts.helper_source()) == plain

PAGE = f"""<!doctype html><style>
  body {{ margin: 0; background: white; }} p {{ margin: 0; font: 900 12px Inter; }} .theme {{ font-family: "{FAMILY} Black"; }}
</style><p>A</p><p class="theme">A</p><div>unstyled</div><button>unstyled</button>
<p style="font-weight: 700">A<b>A<span>A</span></b></p><p style="font-family: Hidden; display: none">A</p><p style="font-family: Clear; opacity: 0">A</p><p style="font-family: Empty"> </p>
<canvas width="64" height="36"></canvas><script>
  const c = document.querySelector("canvas").getContext("2d");
  const o = new OffscreenCanvas(8, 8).getContext("2d");
  let kept = "";
  window.vidgen = {{
    frame(t) {{
      c.clearRect(0, 0, 64, 36);
      for (let i = 0; i < 3; i += 1) {{ c.font = `italic bold ${{10 + i + t}}px Drawn, serif`; c.fillText("Ag", 4 * i, 20); }}
      c.font = "not a font";
      kept = c.font;
      o.font = "10px 'Off Screen'";
      if (Math.round(t * 5) === LATE) c.font = "10px Late";
    }},
    layout() {{ return [{{id: "x", text: kept, box: {{x: 0, y: 0, width: 9, height: 9}}, size: 9, font: "Measured"}}]; }},
  }};
</script>"""


def _write_page(root: Path, late: int) -> dict[str, Any]:
    make_font(root / "fonts" / "black.ttf", weight=900, style="Black")
    (root / "p.html").write_text(PAGE.replace("LATE", str(late)), encoding="utf-8")
    return theme_of(root, fonts={"page": f"{FAMILY} Black"})


def _asked(messages: list[str]) -> list[str]:
    return [message.split("the page asks for ")[1].partition(",")[0].strip('"') for message in messages]


@pytest.mark.slow
@pytest.mark.render
def test_a_page_is_told_and_its_pixels_stay(needs_chromium: None, tmp_path: Path, installed: None, monkeypatch: pytest.MonkeyPatch) -> None:
    theme = _write_page(tmp_path, late=2)

    def draw() -> tuple[list[np.ndarray], WebPage, dict[str, Any]]:
        with WebPage(tmp_path, WebEntry("page", "p.html"), scene_id="w", size=(64, 72), fps=5, frames=4, theme=theme) as page:
            pictures = [page.frame(0)]
            reading = page.layout(0)
            return [*pictures, *(page.frame(n) for n in (1, 2, 3))], page, reading

    pictures, page, reading = draw()
    assert _asked(page.warnings) == ["Drawn", "Inter 900", "Off Screen", "Late"]   # the last frame is looked at too
    assert page.warnings[1].startswith("scene 'w': the page asks for Inter 900, but the heaviest Inter there is 700")
    [text] = [item["text"] for item in reading["declared"]]
    assert text == "italic bold 12px Drawn, serif"
    monkeypatch.setattr(asked_fonts, "helper_source", lambda: "")
    plain, page, _ = draw()
    assert page.warnings == [] and all(np.array_equal(a, b) for a, b in zip(pictures, plain, strict=True))


@pytest.mark.slow
@pytest.mark.render
def test_several_browsers_give_each_warning_once(needs_chromium: None, tmp_path: Path, installed: None, caplog: pytest.LogCaptureFixture) -> None:
    from vidgen.web.split import MIN_PART_FRAMES

    theme = _write_page(tmp_path, late=MIN_PART_FRAMES - 2)   # asked only by the first browser, just before the join

    def warnings() -> list[str]:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vidgen.web"):
            clip.make_web_clip(tmp_path, tmp_path / "build", "w", {"page": "p.html", "split": True}, size=(64, 72), fps=5,
                               frames=2 * MIN_PART_FRAMES, theme=theme, browsers=2)
        return _asked([record.getMessage() for record in caplog.records])

    assert sorted(warnings()) == ["Drawn", "Inter 900", "Late", "Off Screen"]
    assert sorted(warnings()) == ["Drawn", "Inter 900", "Late", "Off Screen"]   # said again by the reused clip
