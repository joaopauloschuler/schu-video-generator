"""``vidgen font fetch``. Nothing here downloads: ``stream_get`` is replaced by a small copy of
the google/fonts repository made of vidgen's bundled fonts."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from test_project_fonts import make_font

from vidgen import cli, font_fetch, fonts
from vidgen.errors import VidgenError
from vidgen.httpapi import NotFound
from vidgen.jsonout import SCHEMA_VERSION
from vidgen.render.fingerprint import NOT_RENDER_INPUTS

SERIF = fonts.FONTS_DIR / "SourceSerif4"
OFL = (SERIF / "OFL.txt").read_bytes()
SERIF_KEY = "ofl/sourceserif4"


def metadata(name: str, licence: str, files: list[tuple[str, int, str]], wght: tuple[int, int] | None = None) -> bytes:
    """A ``METADATA.pb`` with the fields and nesting of the real ones."""
    text = f'name: "{name}"\ndesigner: "A {{B}}"\nlicense: "{licence}"\n'
    for filename, weight, style in files:
        text += (f'fonts {{\n  name: "{name}"\n  style: "{style}"\n  weight: {weight}\n  filename: "{filename}"\n'
                 f'  copyright: "Reserved Font Name \\"{name}\\""\n}}\n')
    if wght:
        text += 'axes {\n  tag: "opsz"\n  min_value: 14.0\n  max_value: 32.0\n}\n'
        text += f'axes {{\n  tag: "wght"\n  min_value: {wght[0]}.0\n  max_value: {wght[1]}.0\n}}\n'
    return (text + 'source {\n  files {\n    source_file: "OFL.txt"\n  }\n}\n').encode()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """The files of the replaced repository by their path in it (as the URL quotes it): change them in a test."""
    variable = make_font(tmp_path / "upstream" / "v.ttf", "Wide Test", wght=(300, 900)).read_bytes()
    files = {
        f"{SERIF_KEY}/METADATA.pb": metadata("Source Serif 4", "OFL", [
            ("SourceSerif4-Regular.ttf", 400, "normal"), ("SourceSerif4-It.ttf", 400, "italic"), ("SourceSerif4-Bold.ttf", 700, "normal")]),
        f"{SERIF_KEY}/OFL.txt": OFL,
        **{f"{SERIF_KEY}/{path.name}": path.read_bytes() for path in SERIF.glob("*.ttf")},
        "ofl/widetest/METADATA.pb": metadata("Wide Test", "OFL", [("WideTest[opsz,wght].ttf", 400, "normal")], (300, 900)),
        "ofl/widetest/OFL.txt": OFL,
        "ofl/widetest/WideTest%5Bopsz%2Cwght%5D.ttf": variable,
        "apache/inter/METADATA.pb": metadata("Inter", "APACHE2", [("Inter-Regular.ttf", 400, "normal")]),
        "apache/inter/LICENSE.txt": b"  Apache License\n  Version 2.0\n",
        "apache/inter/Inter-Regular.ttf": (fonts.FONTS_DIR / "Inter" / "Inter-Regular.ttf").read_bytes(),
    }

    def stream_get(url: str, write: Callable[[bytes], None], *, max_bytes: int, **_: object) -> int:
        rel = url.removeprefix(font_fetch.BASE_URL + "/")
        if rel not in files:
            raise NotFound(f"HTTP 404 for {url}")
        write(files[rel])
        return len(files[rel])

    monkeypatch.setattr(font_fetch, "stream_get", stream_get)
    return files


@pytest.fixture
def root(make_project: Callable[..., Path]) -> Path:
    return make_project()


def in_fonts(root: Path) -> set[str]:
    """The names in ``fonts/``; also checks that no temporary folder is left."""
    assert not list(root.glob(".vidgen-font-*"))
    return {path.name for path in (root / "fonts").iterdir()} if (root / "fonts").exists() else set()


def test_a_static_family_gives_regular_bold_and_its_licence(root: Path, repo: dict[str, bytes], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["font", "fetch", "Source Serif 4", str(root)]) == 0
    out = capsys.readouterr().out
    assert in_fonts(root) == {"SourceSerif4-Regular.ttf", "SourceSerif4-Bold.ttf", "sourceserif4-OFL.txt"}
    assert (root / "fonts" / "sourceserif4-OFL.txt").read_bytes() == OFL
    assert "Source Serif 4 (SIL Open Font License)" in out and f"{font_fetch.BASE_URL}/{SERIF_KEY}/METADATA.pb" in out
    assert 'theme: {font: "Source Serif 4"}' in out and "renders every scene again" in out
    assert {font.family for font in fonts.project_fonts(root)} == {"Source Serif 4"}

    assert cli.main(["font", "fetch", "source serif 4", str(root)]) == 0
    out = capsys.readouterr().out
    assert out.count("already there: ") == 3 and "renders every scene again" not in out


def test_a_variable_font_is_one_file_for_every_weight(root: Path, repo: dict[str, bytes], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["font", "fetch", "Wide Test", str(root), "--weight", "900", "--weight", "350"]) == 0
    assert in_fonts(root) == {"WideTest[opsz,wght].ttf", "widetest-OFL.txt"}
    assert 'font: 900 80px "Wide Test"' in capsys.readouterr().out
    with pytest.raises(VidgenError, match='"Wide Test" has no upright weight 950; it has 300 to 900'):
        font_fetch.fetch_font("Wide Test", root, [950])


def test_italic_adds_the_italic_file(root: Path, repo: dict[str, bytes]) -> None:
    font_fetch.fetch_font("Source Serif 4", root, [400], italic=True)
    assert in_fonts(root) == {"SourceSerif4-Regular.ttf", "SourceSerif4-It.ttf", "sourceserif4-OFL.txt"}
    with pytest.raises(VidgenError, match='"Wide Test" has no italic files'):
        font_fetch.fetch_font("Wide Test", root, italic=True)


def test_a_family_with_only_italic_files() -> None:
    molle = font_fetch.Family("Molle", "OFL", (font_fetch.FamilyFile("Molle-Regular.ttf", (400, 400), True),))
    assert font_fetch.choose_files(molle, italic=True) == list(molle.files)
    with pytest.raises(VidgenError, match='"Molle" has only italic files: add --italic'):
        font_fetch.choose_files(molle)


def test_an_ubuntu_licence_is_saved_as_ufl(root: Path, repo: dict[str, bytes]) -> None:
    for name in ("METADATA.pb", "WideTest%5Bopsz%2Cwght%5D.ttf"):
        repo[f"ufl/widetest/{name}"] = repo.pop(f"ofl/widetest/{name}").replace(b'"OFL"', b'"UFL"')
    repo["ufl/widetest/LICENCE.txt"] = b"UBUNTU FONT LICENCE Version 1.0"
    font_fetch.fetch_font("Wide Test", root)
    assert in_fonts(root) == {"WideTest[opsz,wght].ttf", "widetest-UFL.txt"}


def test_the_nearest_weights_stand_in_for_400_and_700() -> None:
    files = tuple(font_fetch.FamilyFile(f"{weight}.ttf", (weight, weight), False) for weight in (100, 300, 800))
    assert [file.name for file in font_fetch.choose_files(font_fetch.Family("X", "OFL", files))] == ["300.ttf", "800.ttf"]


def test_a_family_of_the_apache_folder_as_json(root: Path, repo: dict[str, bytes], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["font", "fetch", "Inter", str(root), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["version"] == SCHEMA_VERSION and doc["command"] == "font" and doc["ok"] and doc["changed"] is True
    assert (doc["family"], doc["licence"]) == ("Inter", "Apache License 2.0")
    assert Path(doc["project"]) == root.resolve() and doc["source"].endswith("/apache/inter/METADATA.pb")
    folder = root.resolve() / "fonts"
    assert doc["files"] == [
        {"path": str(folder / "Inter-Regular.ttf"), "state": "written", "kind": "font", "weight": [400, 400], "italic": False},
        {"path": str(folder / "inter-LICENSE.txt"), "state": "written", "kind": "licence", "weight": None, "italic": None},
    ]


def test_refusals_write_nothing(root: Path, repo: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(match: str, family: str = "Source Serif 4", weights: tuple[int, ...] = ()) -> None:
        with pytest.raises(VidgenError, match=match):
            font_fetch.fetch_font(family, root, weights)
        assert not (root / "fonts").exists() and in_fonts(root) == set()

    refused(r'no family "Titan On" \(looked in ofl, apache, ufl\); check the name at fonts.google.com', "Titan On")
    refused("no family", "---")
    refused("has no upright weight 900; it has 400, 700", weights=(900,))
    bold = f"{SERIF_KEY}/SourceSerif4-Bold.ttf"
    whole = repo[bold]
    repo[bold] = whole[: len(whole) // 2]
    refused("SourceSerif4-Bold.ttf is cut short")
    repo[bold] = b"<html>"
    refused("SourceSerif4-Bold.ttf is not a font file")
    repo[bold] = repo["apache/inter/Inter-Regular.ttf"]
    refused('names its family "Inter", not "Source Serif 4"')
    repo[f"{SERIF_KEY}/OFL.txt"] = b"All rights reserved"
    refused("OFL.txt of .* is not the text of the SIL Open Font License")
    good = repo[f"{SERIF_KEY}/METADATA.pb"]
    repo[f"{SERIF_KEY}/METADATA.pb"] = good.replace(b'"OFL"', b'"PROPRIETARY"')
    refused("the licence 'PROPRIETARY', not one vidgen accepts")
    repo[f"{SERIF_KEY}/METADATA.pb"] = good.replace(b"SourceSerif4-Bold.ttf", b"../../evil.ttf")
    refused("a file vidgen does not take")
    repo[f"{SERIF_KEY}/METADATA.pb"] = good.replace(b"SourceSerif4-Bold.ttf", b"Nul.x.ttf")
    refused("a file vidgen does not take")
    repo[f"{SERIF_KEY}/METADATA.pb"] = good
    del repo[f"{SERIF_KEY}/OFL.txt"]
    refused('no licence text for "Source Serif 4"')
    monkeypatch.setattr(font_fetch, "MAX_FONT_BYTES", 1000)
    refused("is larger than 0.001 MB", "Inter")


def test_another_file_of_that_name_needs_force(root: Path, repo: dict[str, bytes]) -> None:
    mine = root / "fonts" / "SourceSerif4-Bold.ttf"
    mine.parent.mkdir()
    mine.write_bytes(b"mine")
    with pytest.raises(VidgenError, match="already has another SourceSerif4-Bold.ttf; nothing was written"):
        font_fetch.fetch_font("Source Serif 4", root)
    assert in_fonts(root) == {mine.name} and mine.read_bytes() == b"mine"
    states = {file.path.name: file.state for file in font_fetch.fetch_font("Source Serif 4", root, force=True).files}
    assert states == {"SourceSerif4-Regular.ttf": "written", "SourceSerif4-Bold.ttf": "replaced", "sourceserif4-OFL.txt": "written"}
    assert mine.read_bytes() == repo[f"{SERIF_KEY}/{mine.name}"]


def test_a_move_that_fails_undoes_the_ones_before(root: Path, repo: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    regular = root / "fonts" / "SourceSerif4-Regular.ttf"
    regular.parent.mkdir()
    regular.write_bytes(b"mine")
    replace = font_fetch.replace_file

    def locked(src: Path, dst: Path) -> None:
        if dst.name.endswith("OFL.txt"):
            raise VidgenError("locked")
        replace(src, dst)

    monkeypatch.setattr(font_fetch, "replace_file", locked)
    with pytest.raises(VidgenError, match="cannot write fonts/: locked"):
        font_fetch.fetch_font("Source Serif 4", root, force=True)
    assert in_fonts(root) == {regular.name} and regular.read_bytes() == b"mine"
    regular.unlink()
    regular.parent.rmdir()
    with pytest.raises(VidgenError, match="cannot write fonts/: locked"):
        font_fetch.fetch_font("Source Serif 4", root)
    assert not regular.parent.exists()


def test_a_folder_that_takes_no_files_is_a_plain_error(root: Path, repo: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object, **__: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(font_fetch.tempfile, "TemporaryDirectory", full)
    with pytest.raises(VidgenError, match="cannot write the font to .*: disk full"):
        font_fetch.fetch_font("Source Serif 4", root)


def test_the_command_is_not_a_render_input() -> None:
    assert "font_fetch.py" in NOT_RENDER_INPUTS
