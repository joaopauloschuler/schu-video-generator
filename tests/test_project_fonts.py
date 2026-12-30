"""Step 338: the font files in a project's ``fonts/`` folder are used by the whole video:
read with fontTools, registered for Pango, declared to ``web`` pages, in the
render fingerprint; and the warning for a refused Google Fonts request names the family.
Step 650: a theme font that is not installed is a warning, and installing it makes the scenes stale.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from vidgen import fonts
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.web.entry import WebEntry
from vidgen.web.page import FONT_RECIPE, WebPage, google_font_families, google_font_message

FAMILY = "Vidgen Test Wide"
#: The advance of the test font's "A" in em: far wider than any real font's, so a text's width
#: tells whether the test font drew it.
A_ADVANCE_EM = 2.0


def make_font(path: Path, family: str = FAMILY, *, weight: int = 400, italic: bool = False, style: str | None = None,
              wght: tuple[int, int] | None = None) -> Path:
    """Write a tiny valid font at ``path`` (``.notdef`` and a box for "A"; a ``.woff`` suffix
    writes WOFF). ``style``: a typographic style such as ``Medium`` (the legacy family name is
    then ``<family> <style>``, as in real static files); ``wght``: a variable font's weight range (its default is
    ``weight``), whose "A" is 1 em wider at the heaviest end."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    pen = TTGlyphPen(None)
    for point in ((100, 0), (100, 700), (900, 700), (900, 0)):
        (pen.moveTo if point == (100, 0) else pen.lineTo)(point)
    pen.closePath()
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder([".notdef", "A"])
    builder.setupCharacterMap({ord("A"): "A"})
    builder.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "A": pen.glyph()})
    builder.setupHorizontalMetrics({".notdef": (500, 0), "A": (int(1000 * A_ADVANCE_EM), 100)})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    names = {"familyName": family, "styleName": "Bold" if weight == 700 else "Regular"}
    if style is not None:
        names = {"familyName": f"{family} {style}", "styleName": "Regular", "typographicFamily": family, "typographicSubfamily": style}
    builder.setupNameTable(names)
    builder.setupOS2(usWeightClass=weight, fsSelection=0x01 if italic else 0x40)
    builder.setupPost()
    if wght is not None:
        builder.setupFvar([("wght", wght[0], weight, wght[1], "Weight")], [])
        moved = [(0, 0)] * 5 + [(1000, 0), (0, 0), (0, 0)]   # the four points, then left, right (the advance), top and bottom
        builder.setupGvar({"A": [TupleVariation({"wght": (0, 1, 1)}, moved)]})
    if path.suffix == ".woff":
        builder.font.flavor = "woff"
    path.parent.mkdir(parents=True, exist_ok=True)
    builder.save(path)
    return path


def test_fonttools_is_a_declared_dependency() -> None:
    text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert '"fonttools>=' in text.split("dependencies = [", 1)[1].split("\n]", 1)[0]


def test_family_weight_and_style_come_from_the_file(tmp_path: Path) -> None:
    folder = tmp_path / "fonts"
    make_font(folder / "a-regular.ttf")
    make_font(folder / "sub" / "b-bold.otf", weight=700)
    make_font(folder / "c-medium-italic.ttf", weight=500, italic=True, style="Medium Italic")
    make_font(folder / "d-variable.ttf", wght=(300, 700))
    make_font(folder / "e.woff", "Other Family")
    (folder / "OFL.txt").write_text("licence", encoding="utf-8")
    read = {font.rel: (font.family, font.weight, font.italic) for font in fonts.project_fonts(tmp_path)}
    assert read == {
        "fonts/a-regular.ttf": (FAMILY, (400, 400), False),
        "fonts/sub/b-bold.otf": (FAMILY, (700, 700), False),
        "fonts/c-medium-italic.ttf": (FAMILY, (500, 500), True),   # the typographic family, not "<family> Medium Italic"
        "fonts/d-variable.ttf": (FAMILY, (300, 700), False),
        "fonts/e.woff": ("Other Family", (400, 400), False),
    }
    assert fonts.project_fonts(tmp_path / "nowhere") == []


def test_a_broken_font_file_is_named(tmp_path: Path) -> None:
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "bad.ttf").write_text("not a font", encoding="utf-8")
    with pytest.raises(VidgenError, match=r"fonts/bad\.ttf: not a font file vidgen can read .*\.ttf, \.otf or \.woff"):
        fonts.project_fonts(tmp_path)


def test_a_woff2_file_is_not_read_and_validate_says_so(make_project: Any) -> None:
    from vidgen.cli import validate_warnings

    root = make_project()
    (root / "fonts").mkdir()
    (root / "fonts" / "alone.woff2").write_bytes(b"wOF2")
    (root / "fonts" / "paired.woff2").write_bytes(b"wOF2")
    make_font(root / "fonts" / "paired.woff")
    assert [font.rel for font in fonts.project_fonts(root)] == ["fonts/paired.woff"]
    warnings = [w for w in validate_warnings(Project.load(root)) if "woff2" in w]
    assert len(warnings) == 1 and warnings[0].startswith("fonts/alone.woff2: vidgen does not read .woff2 font files")
    assert "@font-face" in warnings[0] and ".ttf, .otf or .woff" in warnings[0]


def test_fonts_are_registered_and_a_woff_through_a_copy(tmp_path: Path) -> None:
    from fontTools.ttLib import TTFont

    import manimpango

    family = "Vidgen Test Registered"
    make_font(tmp_path / "fonts" / "r.ttf", family)
    make_font(tmp_path / "fonts" / "b.woff", family, weight=700)
    build = tmp_path / "build"
    assert [font.rel for font in fonts.register_project_fonts(tmp_path, build)] == ["fonts/b.woff", "fonts/r.ttf"]
    copies = list((build / "fonts").iterdir())
    assert len(copies) == 1 and copies[0].name.startswith("b-") and copies[0].suffix == ".ttf"
    with TTFont(copies[0]) as copy:
        assert copy.flavor is None and copy["name"].getDebugName(1) == family
    assert family in manimpango.list_fonts()
    assert fonts.font_file(family) == tmp_path / "fonts" / "r.ttf" and fonts.font_file(family, bold=True) == copies[0]
    assert fonts.font_file("Inter", bold=True) == fonts.bundled_font_file("Inter", bold=True) and fonts.font_file("No Such") is None
    stamp = copies[0].stat().st_mtime_ns
    fonts.register_project_fonts(tmp_path, build)
    assert copies[0].stat().st_mtime_ns == stamp and len(list((build / "fonts").iterdir())) == 1


def test_a_variable_fonts_default_style_is_drawn_at_its_own_weight(tmp_path: Path) -> None:
    """Pango finds every weight of the file under ``X Light`` too: text in it was drawn at 400."""
    from manim import Text
    from PIL import ImageFont

    family = "Vidgen Test Moving"
    make_font(tmp_path / "fonts" / "moving.ttf", family, weight=300, style="Light", wght=(300, 700))
    make_font(tmp_path / "fonts" / "still.ttf", "Vidgen Test Still", weight=300, style="Light")
    [moving, still] = fonts.register_project_fonts(tmp_path, tmp_path / "build")
    assert (moving.style_family, moving.default_weight, still.default_weight) == (f"{family} Light", 300, None)

    def width(name: str, weight: str = "NORMAL") -> float:
        return float(Text("AA", font=name, weight=weight, font_size=48).width)

    asked = [("Vidgen Test Still Light",), (f"{family} Light",), (family, "LIGHT"), (family,), (family, "BOLD")]
    # In a new thread, which has a font map of its own: Pango reads the registered files once per map, and an
    # earlier test's text has already made this thread's. A command registers its one project's fonts before any text.
    with ThreadPoolExecutor(1) as fresh:
        light, default_style, family_light, regular, bold = fresh.submit(lambda: [width(*args) for args in asked]).result()
    assert default_style == family_light == pytest.approx(light)
    assert light * 1.05 < regular < bold                                   # the family still has every weight
    for name, advance in ((f"{family} Light", 2), (family, 2)):            # Pillow opens a variable font at its default
        assert ImageFont.truetype(str(fonts.font_file(name)), 100).getlength("A") == pytest.approx(100 * advance)
    from fontTools.ttLib import TTFont

    assert ["fvar" in TTFont(fonts.font_file(name)) for name in (f"{family} Light", family)] == [False, True]


def test_a_variable_font_that_cannot_be_split_still_draws_its_family(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def refuse(*args: Any, **kwargs: Any) -> None:
        raise NotImplementedError("a table")

    monkeypatch.setattr("fontTools.varLib.instancer.instantiateVariableFont", refuse)
    path = make_font(tmp_path / "fonts" / "whole.ttf", "Vidgen Test Whole", weight=300, style="Light", wght=(300, 700))
    fonts.register_project_fonts(tmp_path, tmp_path / "build")
    assert fonts.font_file("Vidgen Test Whole") == fonts.font_file("Vidgen Test Whole Light") == path
    assert 'fonts/whole.ttf: text in "Vidgen Test Whole Light" is drawn at the weight asked for, not at 300: a table' in caplog.text


def test_activating_a_project_registers_its_fonts(make_project: Any) -> None:
    from vidgen import extensions

    root = make_project()
    make_font(root / "fonts" / "x.ttf", "Vidgen Test Active")
    extensions.activate(Project.load(root))
    assert fonts.font_file("Vidgen Test Active") == root / "fonts" / "x.ttf"
    other = make_project(folder="other")
    extensions.activate(Project.load(other))
    assert fonts.font_file("Vidgen Test Active") is None   # another project's file is not handed out


def test_the_text_cache_follows_how_vidgen_draws_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen.render import worker

    before = worker._text_cache_dir(tmp_path / "texts", "a", tmp_path, [])
    monkeypatch.setattr(worker, "TEXT_DRAWING", worker.TEXT_DRAWING + 1)
    assert worker._text_cache_dir(tmp_path / "texts", "a", tmp_path, []) != before


def test_the_fingerprint_and_the_text_cache_follow_the_font_files(make_project: Any) -> None:
    from vidgen.render.fingerprint import fingerprint_digest, fingerprint_inputs
    from vidgen.render.worker import _text_cache_dir

    root = make_project()
    project = Project.load(root)
    scene_id = project.config.scenes[0].id
    plain = fingerprint_inputs(project, scene_id)
    texts = root / "build" / "texts"
    assert "fonts" not in plain and "missing_fonts" not in plain
    without = _text_cache_dir(texts, scene_id, root, [])
    font = make_font(root / "fonts" / "x.ttf")
    (root / "fonts" / "OFL.txt").write_text("licence", encoding="utf-8")
    with_font = fingerprint_inputs(project, scene_id)
    assert list(with_font["fonts"]) == ["fonts/x.ttf"] and fingerprint_digest(with_font) != fingerprint_digest(plain)
    first = _text_cache_dir(texts, scene_id, root, [])
    assert first.parent == texts and first.name.startswith(f"{scene_id}.") and first != without
    first.mkdir(parents=True)
    make_font(font, weight=700)
    changed = fingerprint_inputs(project, scene_id)
    assert fingerprint_digest(changed) != fingerprint_digest(with_font)
    second = _text_cache_dir(texts, scene_id, root, [])
    assert second != first and not first.exists()   # the texts laid out with the old file are gone


# ----- a theme font that is not installed --------------------------------------------------------


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Sets the families the system has, whatever fonts this machine has."""
    def install(*families: str) -> None:
        monkeypatch.setattr(fonts, "installed_families", lambda: families)

    install("Lato", "Comic Neue")
    return install


def test_missing_families(tmp_path: Path, installed: Any) -> None:
    make_font(tmp_path / "fonts" / "x.ttf")
    known = ["lato", "Inter", "Source Serif 4", "JetBrains Mono NL", FAMILY.upper(), "Sans", "sans-serif", "serif", "Monospace", "system-ui",
             "Nowhere, Lato", "Nowhere, sans-serif"]
    assert fonts.missing_families(known, tmp_path) == []
    assert fonts.missing_families(["Nowhere", "Lato", "nowhere ", "Nowhere, Neither"], tmp_path) == ["nowhere", "Nowhere, Neither"]
    (tmp_path / "fonts" / "bad.ttf").write_text("not a font", encoding="utf-8")
    assert fonts.missing_families(["Nowhere"], tmp_path) == []   # the file is reported, its family unknown


def test_a_family_named_with_its_weight_is_not_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pango draws ``Lato Black`` but lists only ``Lato``; the same for a file in ``fonts/``."""
    from types import SimpleNamespace

    make_font(tmp_path / "fonts" / "medium.ttf", weight=500, style="Medium")
    listing = "Lato\tLato Black\t\nUndrawable\tUndrawable Black\t\n"   # Pango leaves out e.g. Type 1 fonts
    monkeypatch.setattr("manimpango.list_fonts", lambda: ["Lato", "Sans"])
    monkeypatch.setattr(fonts.sys, "platform", "linux")
    monkeypatch.setattr(fonts.shutil, "which", lambda name: name)
    monkeypatch.setattr(fonts.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=listing))
    wanted = [f"{FAMILY} Medium", "Lato Black", "Undrawable", "Undrawable Black", "Lato Bold"]
    fonts.installed_families.cache_clear()
    try:
        assert fonts.missing_families(wanted, tmp_path) == ["Undrawable", "Undrawable Black", "Lato Bold"]
        fonts.installed_families.cache_clear()
        monkeypatch.setattr(fonts.shutil, "which", lambda name: None)   # no fontconfig tools
        assert fonts.installed_families() == ("Lato", "Sans")
    finally:
        fonts.installed_families.cache_clear()


def test_a_missing_font_message_suggests_a_near_name(tmp_path: Path, installed: Any) -> None:
    assert fonts.missing_font_message("comic new", tmp_path) == (
        'theme font "comic new" is not installed (did you mean "Comic Neue"?), so its text is drawn in a fallback font; '
        '`vidgen font fetch "comic new"` gets a font of Google Fonts; or '
        "put its .ttf, .otf or .woff file in the project's fonts/ folder, or install it")
    assert "did you mean" not in fonts.missing_font_message("Space Grotesk", tmp_path)


def test_bundled_presets_name_only_bundled_families(tmp_path: Path, installed: Any) -> None:
    from vidgen.config import ThemeConfig
    from vidgen.presets import BUILTIN_PRESETS
    from vidgen.theme import Theme

    installed()
    for name in BUILTIN_PRESETS:
        assert fonts.missing_families(Theme(ThemeConfig(preset=name)).families(), tmp_path) == [], name


def test_installed_families_leave_out_a_projects_own_fonts(tmp_path: Path) -> None:
    make_font(tmp_path / "fonts" / "x.ttf", "Vidgen Test Other Project")
    fonts.installed_families.cache_clear()
    fonts.register_project_fonts(tmp_path, tmp_path / "build")
    assert "Vidgen Test Other Project" not in fonts.installed_families()


def test_validate_warns_once_per_missing_family(make_project: Any, installed: Any) -> None:
    from conftest import minimal_config
    from vidgen.cli import validate_warnings

    def warnings(theme: dict[str, Any], folder: str) -> list[str]:
        root = make_project(minimal_config(theme=theme), folder=folder)
        return [w for w in validate_warnings(Project.load(root)) if w.startswith("theme font")]

    [first, second] = warnings({"font": "Nowhere", "font_mono": "Neither", "fonts": {"heading": "Nowhere", "quote": "nowhere", "kicker": "sans"}}, "a")
    assert first.casefold().startswith('theme font "nowhere" is not installed, so') and second.startswith('theme font "Neither"')
    assert warnings({"font": "Lato"}, "b") == []


def test_a_missing_font_is_in_the_fingerprint_until_it_is_there(make_project: Any, installed: Any) -> None:
    """Also when only a project preset names it, in and outside a session of the project."""
    from conftest import minimal_config
    from vidgen import extensions
    from vidgen.render.fingerprint import fingerprint_digest, fingerprint_inputs, input_digests
    from vidgen.render.reasons import input_changes
    from vidgen.render.worker import _text_cache_dir

    root = make_project(minimal_config(theme={"preset": "house"}))
    (root / "extensions").mkdir(exist_ok=True)
    (root / "extensions" / "house.py").write_text(
        "from vidgen.api import register_theme_preset\n"
        f"register_theme_preset('house', base='dark_tech', fonts={{'heading': {FAMILY!r}}})\n", encoding="utf-8")
    scene_id = Project.load(root).config.scenes[0].id

    def inputs(in_session: bool = False) -> dict[str, Any]:
        project = Project.load(root)
        if not in_session:
            return fingerprint_inputs(project, scene_id)
        with extensions.project_session(project):
            return fingerprint_inputs(project, scene_id)

    missing = inputs()
    assert missing["missing_fonts"] == [FAMILY] and inputs(in_session=True) == missing
    installed(FAMILY)
    found = inputs()
    assert "missing_fonts" not in found and fingerprint_digest(found) != fingerprint_digest(missing)
    assert input_changes(input_digests(missing), input_digests(found)) == ["a theme font was installed or removed"]
    installed()
    make_font(root / "fonts" / "x.ttf")
    assert "missing_fonts" not in inputs()

    texts = root / "texts"
    drawn_without, drawn_with = _text_cache_dir(texts, "a", root, [FAMILY]), _text_cache_dir(texts, "a", root, [])
    assert len({texts / "a", drawn_without, drawn_with}) == 3


def test_lint_warns_once_also_when_every_still_is_current(make_project: Any, installed: Any, monkeypatch: pytest.MonkeyPatch,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    from conftest import minimal_config
    from vidgen import cli
    from vidgen.lint import run
    from vidgen.render.pipeline import warn_fonts

    root = make_project(minimal_config(theme={"font": "Nowhere"}))
    monkeypatch.setattr(run, "_stills_current", lambda *args: True)
    monkeypatch.setattr(run, "_scene_findings", lambda *args: ([], 0, 0))
    monkeypatch.setattr("vidgen.storyboard.scene_starts", lambda project, preview: dict.fromkeys((s.id for s in project.config.scenes), 0.0))
    for _ in range(2):   # each command says it again
        assert cli.main(["lint", str(root)]) == 0
        assert capsys.readouterr().err.count('theme font "Nowhere" is not installed') == 1
    with cli._cli_logging():   # a command that renders twice, e.g. for its thumbnail
        warn_fonts(Project.load(root))
        warn_fonts(Project.load(root))
    assert capsys.readouterr().err.count('theme font "Nowhere"') == 1


def test_a_web_page_is_told_of_a_missing_font(make_project: Any, installed: Any) -> None:
    """``missing_fonts`` is in the page's inputs, so its clip is drawn again once the font is installed."""
    from types import SimpleNamespace

    from conftest import minimal_config
    from vidgen.theme import Theme
    from vidgen.web.inputs import scene_page_inputs

    project = Project.load(make_project(minimal_config(theme={"font": "Nowhere"})))
    scene = SimpleNamespace(project=project, beats=[], theme=Theme(project.config.theme))
    assert scene_page_inputs(scene, [])[0]["missing_fonts"] == ["Nowhere"]
    installed("Nowhere")
    assert "missing_fonts" not in scene_page_inputs(scene, [])[0]


# ----- web pages ---------------------------------------------------------------------------------


def _page_theme(root: Path) -> dict[str, Any]:
    from vidgen.config import ThemeConfig
    from vidgen.theme import Theme
    from vidgen.web.inputs import page_theme

    return page_theme(Theme(ThemeConfig(font=FAMILY)), 1080 / (72 * 8), fonts.project_fonts(root))


def test_a_page_is_given_a_font_face_per_file(tmp_path: Path) -> None:
    from vidgen.web.inputs import declared_families, theme_css, theme_properties

    make_font(tmp_path / "fonts" / "Wide[wght].ttf", wght=(300, 700))
    make_font(tmp_path / "fonts" / "wide italic.woff", italic=True)
    theme = _page_theme(tmp_path)
    assert theme["font_files"] == [
        {"family": FAMILY, "weight": "300 700", "style": "normal", "url": "/fonts/Wide%5Bwght%5D.ttf"},
        {"family": FAMILY, "weight": "400", "style": "italic", "url": "/fonts/wide%20italic.woff"},
    ]
    css = theme_css(theme)
    assert f'@font-face {{ font-family: "{FAMILY}"; src: url("/fonts/Wide%5Bwght%5D.ttf"); font-weight: 300 700; font-style: normal; }}' in css
    assert 'src: url("/fonts/wide%20italic.woff"); font-weight: 400; font-style: italic;' in css
    assert theme_properties(theme)["--vidgen-font-body"] == f'"{FAMILY}", sans-serif'
    assert declared_families(theme) == {FAMILY, "Source Serif 4", "JetBrains Mono NL"}
    assert _page_theme(tmp_path / "nowhere")["font_files"] == []


def test_google_fonts_urls_name_their_families() -> None:
    assert google_font_families("https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;700&family=Lora&display=swap") == ["Space Grotesk", "Lora"]
    assert google_font_families("https://fonts.googleapis.com/css?family=Lora:400,700|Open+Sans") == ["Lora", "Open Sans"]
    assert google_font_families("https://fonts.gstatic.com/s/spacegrotesk/v16/abc.woff2") == ["spacegrotesk"]
    assert google_font_families("https://fonts.googleapis.com/icon") == []
    assert google_font_families("https://cdn.example/fonts.googleapis.com/x.css?family=Lora") is None
    message = google_font_message("hero", "Space Grotesk", False)
    assert message == ("scene 'hero': the page asks Google Fonts for \"Space Grotesk\", but the internet is off during a render, so that "
                       "text is drawn in a fallback font. Run `vidgen font fetch \"Space Grotesk\"`, which puts the font in the project's fonts/ folder, and "
                       f"remove the link to Google Fonts ({FONT_RECIPE}).")
    assert "vidgen guide web" in FONT_RECIPE and "Using another font" in FONT_RECIPE
    assert "already gives the page this family: remove the link" in google_font_message("hero", "Inter", True)
    unnamed = google_font_message("hero", None, False)
    assert "asks Google Fonts for a font," in unnamed and '`vidgen font fetch "NAME"`' in unnamed


class _Route:
    """A refused request as ``WebPage._serve`` sees it."""

    def __init__(self, url: str) -> None:
        self.request = type("Request", (), {"url": url})()
        self.aborted = False

    def abort(self, reason: str) -> None:
        self.aborted = True


def test_one_warning_per_family_asked_of_google_fonts(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    make_font(tmp_path / "fonts" / "x.ttf")
    page = WebPage(tmp_path, WebEntry("page", "p.html"), scene_id="hero", size=(64, 36), fps=5, frames=1, theme=_page_theme(tmp_path))
    urls = ["https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400&family=Vidgen+Test+Wide",
            "https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@700",
            "https://fonts.gstatic.com/s/spacegrotesk/v16/abc.woff2",
            "https://cdn.example/lib.js"]
    with caplog.at_level(logging.WARNING, logger="vidgen.web"):
        routes = [_Route(url) for url in urls]
        for route in routes:
            page._serve(route)
    messages = [record.getMessage() for record in caplog.records]
    assert all(route.aborted for route in routes) and page.refused == urls
    assert len(messages) == 3
    assert 'asks Google Fonts for "Space Grotesk", but the internet is off during a render, so that text' in messages[0]
    assert f'asks Google Fonts for "{FAMILY}"' in messages[1] and "already gives the page this family" in messages[1]
    assert messages[2].startswith("scene 'hero': refused https://cdn.example/lib.js")


@pytest.mark.slow
@pytest.mark.render
def test_a_page_draws_a_variable_fonts_default_style_at_its_weight(needs_chromium: None, tmp_path: Path) -> None:
    from vidgen.config import ThemeConfig
    from vidgen.theme import Theme
    from vidgen.web.inputs import page_theme

    make_font(tmp_path / "fonts" / "moving.ttf", weight=300, style="Light", wght=(300, 700))
    (tmp_path / "p.html").write_text("<style>span { font-size: 10px }</style>" + "".join(
        f'<span style=\'font-family: "{family}"; font-weight: {weight}\'>AAAA</span>'
        for family in (f"{FAMILY} Light", FAMILY) for weight in (300, 400, 700)), encoding="utf-8")
    theme = page_theme(Theme(ThemeConfig(font=f"{FAMILY} Light")), 1, fonts.project_fonts(tmp_path))
    with WebPage(tmp_path, WebEntry("page", "p.html"), scene_id="w", size=(320, 90), fps=5, frames=1, theme=theme) as page:
        page.frame(0)
        widths = page._page.evaluate("[...document.querySelectorAll('span')].map(e => e.getBoundingClientRect().width)")
    assert widths == [80, 80, 80, 80, 90, 120]


@pytest.mark.slow
@pytest.mark.render
def test_a_page_draws_text_in_a_project_font(needs_chromium: None, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """In Chromium: the family named in CSS and the theme's role both draw with the file from
    ``fonts/`` (the test font's "A" is 2 em wide), a ``.woff`` too; the files are recorded."""
    make_font(tmp_path / "fonts" / "wide.ttf")
    make_font(tmp_path / "fonts" / "other.woff", "Vidgen Test Woff")
    (tmp_path / "p.html").write_text(
        '<link href="https://fonts.googleapis.com/css2?family=Vidgen+Test+Wide&family=Lora" rel="stylesheet">'
        f'<style>span {{ font-size: 10px }}</style><span id="css" style=\'font-family: "{FAMILY}"\'>AAAA</span>'
        '<span id="role" style="font-family: var(--vidgen-font-body)">AAAA</span>'
        '<span id="woff" style=\'font-family: "Vidgen Test Woff"\'>AAAA</span><span id="plain">AAAA</span>', encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="vidgen.web"), \
            WebPage(tmp_path, WebEntry("page", "p.html"), scene_id="w", size=(320, 90), fps=5, frames=1, theme=_page_theme(tmp_path)) as page:
        page.frame(0)
        widths = page._page.evaluate("Object.fromEntries([...document.querySelectorAll('span')].map(e => [e.id, e.getBoundingClientRect().width]))")
        loaded = page.loaded
    wide = 4 * A_ADVANCE_EM * 10
    assert widths["css"] == widths["role"] == widths["woff"] == wide and widths["plain"] < wide / 2
    assert loaded["fonts/wide.ttf"] is not None and loaded["fonts/other.woff"] is not None
    messages = [record.getMessage() for record in caplog.records]
    assert len(messages) == 2 and "already gives the page this family" in messages[0] and 'for "Lora", but the internet is off' in messages[1]
