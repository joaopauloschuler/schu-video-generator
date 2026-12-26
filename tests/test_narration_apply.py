"""`vidgen script --apply`: the texts changed on a script page written into the project's YAML (vidgen.narration_apply)."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from vidgen import narration_apply, videoplan
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.narration_apply import AppliedTexts, apply_notes, apply_page, apply_report, write_beat_texts
from vidgen.narration_edit import read_page
from vidgen.narration_script import markdown_page, narration_script, text_page
from vidgen.project import Project
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.review import ReviewNote, ReviewNotes, check_notes
from vidgen.tts.cache import write_own_recording

#: ``%s``: the beats of the scene ``a``; more top-level keys may follow.
VIDEO = """title: T
scenes:
  - id: a   # the only scene
    type: text_card
    params: {text: Hi}
    beats:
%s
"""
TWO = VIDEO % "      - text: One.\n      - text: Two."
CUT = "variants:\n  v: {cut: {scenes: [{scene: a, beats: [a_b2]}]}}\n"
OWN_CUT = "variants:\n  v:\n    language: pt\n    cut:\n      scenes: [a]\n      beats:\n        a_b2: {text: Dois.}\n"


@pytest.fixture(autouse=True)
def recordings_last_3_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(videoplan, "_decoded_length", lambda *file: 3.0)


@pytest.fixture
def files(tmp_path: Path) -> Callable[..., Path]:
    """Write ``video.yaml`` and the files ``others`` of a project; returns its folder."""
    def make(video: str, **others: str) -> Path:
        root = tmp_path / "proj"
        root.mkdir(exist_ok=True)
        for name, text in {"video": video, **others}.items():
            (root / f"{name}.yaml").write_text(text, encoding="utf-8")
        return root

    return make


def applied(root: Path, *changes: tuple[str, str], variant: str | None = None, beats: tuple[str, ...] = ()) -> AppliedTexts:
    """The page of the project with each text ``old`` made ``new``, applied."""
    project = Project.load(root, variant)
    page = text_page(narration_script(project))
    for old, new in changes:
        assert f"]\n{old}\n" in page, page
        page = page.replace(f"]\n{old}\n", f"]\n{new}\n")
    return apply_page(project, read_page(page), beats)[1]


def refusal(result: AppliedTexts) -> tuple[str, str, int | None]:
    assert result.written == () and len(result.not_written) == 1
    text = result.not_written[0]
    return text.reason, text.file.name, text.line


NEW = 'It\'s "new": a, b #1 \\ {x} ção'
QUOTED = '"It\'s \\"new\\": a, b #1 \\\\ {x} ção"'

# name: (the beats before, the beats after)
STYLES = {
    "plain": ("- text: Old one.", f"- text: {QUOTED}"),
    "plain over two lines": ("- text: Old\n          one.\n        reveals: 0", f"- text: {QUOTED}\n        reveals: 0"),
    "single quotes": ("- text: 'Old ''one''.'", "- text: 'It''s \"new\": a, b #1 \\ {x} ção'"),
    "double quotes": ('- text: "Old \\"one\\".\\\n          "', f"- text: {QUOTED}"),
    "literal": ("- text: |   # why\n          Old\n          one.\n\n        # note\n        reveals: 0", f"- text: |   # why\n          {NEW}\n\n        # note\n        reveals: 0"),
    "folded": ("- text: >-\n\n          Old  \n            one.  \n\n        reveals: 0", f"- text: >-\n          {NEW}\n\n        reveals: 0"),
    "flow mapping": ("- {text: Old one., reveals: 0}   # note", f"- {{text: {QUOTED}, reveals: 0}}   # note"),
    "trailing comment": ("- text: Old one.   # it's #2", f"- text: {QUOTED}   # it's #2"),
}


@pytest.mark.parametrize("line_break, mark", [("\n", ""), ("\r\n", "\ufeff")])
@pytest.mark.parametrize("before, after", STYLES.values(), ids=STYLES)
def test_only_the_text_changes(files: Callable[..., Path], before: str, after: str, line_break: str, mark: str) -> None:
    video = "# é\n" + VIDEO.replace("%s", "      %s\n      - text: Last.") + "\n\n# end"
    root = files("")
    file = root / "video.yaml"
    file.write_bytes((mark + video % before).replace("\n", line_break).encode("utf-8"))
    beats = [beat for _, beat in Project.load(root).beats()]
    result = applied(root, (" ".join(beats[0].text.split()), NEW))
    assert [(text.beat, text.line) for text in result.written] == [("a_b1", 8)] and result.not_written == ()
    assert file.read_bytes().decode("utf-8") == (mark + video % after).replace("\n", line_break)
    assert Project.load(root).config.scenes[0].beats[0].text.rstrip("\n") == NEW


@pytest.mark.parametrize("text, written", [
    ("One, two; it's 3.", "One, two; it's 3."), ("yes", '"yes"'), ("12", '"12"'), ("- a", '"- a"'), ("a: b", '"a: b"'), ("a #b", '"a #b"'), ("@x", '"@x"'), ("&a b", '"&a b"'),
])
def test_plain_text_gets_quotes_only_when_needed(files: Callable[..., Path], text: str, written: str) -> None:
    root = files(TWO)
    write_beat_texts(Project.load(root), {"a_b1": text})
    assert (root / "video.yaml").read_text(encoding="utf-8") == TWO.replace("One.", written)
    flow = "      - {text: One.}"
    root = files(VIDEO % flow)
    write_beat_texts(Project.load(root), {"a_b1": text})
    in_flow = f'"{text}"' if "," in text else written
    assert (root / "video.yaml").read_text(encoding="utf-8") == VIDEO % flow.replace("One.", in_flow)


def beats(first: str, more: str = "") -> str:
    return VIDEO % f"      {first}\n      - text: Two." + more


# name: (video.yaml, the text on the page, the new one, the reason, the line)
REFUSED = {
    "variable": (beats("- text: In ${c}.", "\nvars: {c: Rome}\n"), "In Rome.", "In Bonn.", "uses a variable", 7),
    "alias": (beats("- text: &t One.\n        cite: []\n      - {text: *t}"), "One.", "Uno.", "alias", 7),
    "anchored scene": (TWO.replace("- id: a ", "- &s\n    id: a ") + "  - {<<: *s, id: b}\n", "One.", "Uno.", "alias", 8),
    "anchor": (beats("- text: &t One."), "One.", "Uno.", "anchor or a tag", 7),
    "tag": (beats("- text: !!str One."), "One.", "Uno.", "anchor or a tag", 7),
    "spoken credits": (TWO + "credits: {speak: true, cast: false}\n", "T.", "U.", "cannot tell for certain", 9),
    "lost marks": (beats("- text: Oh [laugh] *no*!"), "Oh no!", "Oh yes!", r"\[laugh\], \*no\*", 7),
    "new sound": (TWO, "One.", "One [laughs].", r"formatting or marks .*\(\[laughs\]\)", 7),
    "new stress": (TWO, "One.", "*One*.", r"formatting or marks .*\(\*One\*\)", 7),
    "new variable": (TWO, "One.", "One ${x}.", r"formatting or marks .*\(\$\{x\}\)", 7),
    "bold": (TWO, "One.", "**One**.", "formatting or marks", 7),
    "struck": (TWO, "One.", "~~One~~ Uno.", "formatting or marks", 7),
    "underlined": (TWO, "One.", "So _One_.", "formatting or marks", 7),
    "control character": (TWO, "One.", "One\x07.", "cannot take the new text", 7),
    "indentation given": (beats("- text: |2\n            One."), "One.", "Uno.", "cannot take the new text", 7),
}


@pytest.mark.parametrize("video, old, new, reason, line", REFUSED.values(), ids=REFUSED)
def test_an_uncertain_text_is_not_written(files: Callable[..., Path], video: str, old: str, new: str, reason: str, line: int) -> None:
    root = files(video)
    project = Project.load(root)
    beat = next(beat.id for _, beat in project.beats() if " ".join(beat.text.split()) == old)
    result = write_beat_texts(project, {beat: new})
    found, file, found_line = refusal(result)
    assert re.search(reason, found) and (file, found_line) == ("video.yaml", line), found
    assert (root / "video.yaml").read_text(encoding="utf-8") == video


def test_the_other_beats_are_written(files: Callable[..., Path]) -> None:
    root = files(TWO)
    result = applied(root, ("One.", "One\x07."), ("Two.", "Dos."))
    assert [text.beat for text in result.written] == ["a_b2"] and [text.beat for text in result.not_written] == ["a_b1"]
    assert (root / "video.yaml").read_text(encoding="utf-8") == TWO.replace("Two.", "Dos.")


def test_a_json_config_is_not_written(make_project: Callable[..., Path]) -> None:
    root = make_project(name="video.json")
    beat = next(beat.id for _, beat in Project.load(root).beats())
    assert refusal(write_beat_texts(Project.load(root), {beat: "New."})) == ("vidgen writes only YAML files; change it there", "video.json", None)


def test_sections_with_texts_alone(files: Callable[..., Path]) -> None:
    video = "title: T\naudio_only: true\nsections:\n  - title: S\n    beats:\n      - One.\n      - pause: 1\n      - Two.\n"
    root = files(video)
    assert applied(root, ("Two.", "Now: two."), ("One.", "Uno.")).not_written == ()
    assert (root / "video.yaml").read_text(encoding="utf-8") == video.replace("One.", "Uno.").replace("Two.", '"Now: two."')


def test_a_variants_texts(files: Callable[..., Path]) -> None:
    root = files(TWO + CUT)
    result = applied(root, ("Two.", "Dos."), variant="v")
    assert result.written[0].changes_base and Project.load(root).config.scenes[0].beats[1].text == "Dos."
    root = files(TWO + OWN_CUT)
    result = applied(root, ("Dois.", "Duas."), variant="v")
    assert not result.written[0].changes_base and (root / "video.yaml").read_text(encoding="utf-8") == TWO + OWN_CUT.replace("Dois.", "Duas.")
    reason, file, line = refusal(applied(root, ("One.", "Um."), variant="v"))
    assert "not translated" in reason and "translate-template" in reason and "--variant v" in reason and (file, line) == ("video.yaml", 7)
    root = files(TWO + "include: shorts.yaml\n", shorts="variants:\n  v: {cut: {scenes: [a], beats: {a_b2: {text: Dos.}}}}\n")
    reason, file, line = refusal(applied(root, ("Dos.", "Duo."), variant="v"))
    assert "included file" in reason and (file, line) == ("shorts.yaml", 2)


TRANSLATED = TWO + "cold_open: [a_b2]\nvariants:\n  pt: {language: pt, translations: pt.yaml}\n"
PT = """entries:
  scenes.a.beats.a_b1.text: {source: One., text: Um.}
  scenes.a.beats.a_b2.text:
    source: Two.
    text: Dois.
  scenes.cold_open.beats.cold_open_a_b2.text: {source: Two., text: Dois.}
"""


def test_a_translation(files: Callable[..., Path]) -> None:
    root = files(TRANSLATED, pt=PT)
    result = applied(root, ("Dois.", "Duas."), ("Um.", "Uma."), variant="pt")
    assert [(text.beat, text.file.name, text.line, text.changes_base) for text in result.written] == [("a_b1", "pt.yaml", 2, False), ("a_b2", "pt.yaml", 5, False)]
    assert [(text.beat, text.line) for text in result.not_written] == [("cold_open_a_b2", 6)] and "a translation of its own" in result.not_written[0].reason
    assert (root / "pt.yaml").read_text(encoding="utf-8") == PT.replace("Um.", "Uma.").replace("text: Dois.\n", "text: Duas.\n")
    assert (root / "video.yaml").read_text(encoding="utf-8") == TRANSLATED
    result = applied(root, ("One.", "First."))   # in the base video
    assert [(stale.variant, stale.file.name, stale.beats) for stale in result.stale] == [("pt", "pt.yaml", ("a_b1",))]
    reason, file, line = refusal(applied(root, ("First.", "Primeira."), variant="pt"))
    assert "older source text" in reason and (file, line) == ("pt.yaml", 2)
    root = files(TRANSLATED, pt=PT.replace("text: Um.", "text: ''"))
    assert "not translated yet" in refusal(applied(root, ("One.", "Um."), variant="pt"))[0]
    root = files(TRANSLATED, pt="entries: {}\n")
    assert "translate-template" in refusal(applied(root, ("One.", "Um."), variant="pt"))[0]


MOVED = VIDEO % "      - text: Hello.\n      - text: One line about it." + "variants:\n  pt: {language: pt, translations: pt.yaml}\n"
MOVED_PT = "entries:\n  scenes.a.beats.a_b1.text: {source: One line about it., text: Uma linha sobre isso.}\n"


def test_a_translation_whose_beat_moved(files: Callable[..., Path]) -> None:
    root = files(MOVED, pt=MOVED_PT)
    result = applied(root, ("Uma linha sobre isso.", "Uma frase sobre isso."), variant="pt")
    assert [(text.beat, text.file.name, text.line) for text in result.written] == [("a_b2", "pt.yaml", 2)]
    assert (root / "pt.yaml").read_text(encoding="utf-8") == MOVED_PT.replace("linha", "frase")
    for new in ("One sentence about it.", "Other words."):   # in the base video
        [stale] = applied(files(MOVED, pt=MOVED_PT), ("One line about it.", new)).stale
        assert (stale.variant, stale.beats) == ("pt", ("a_b2",))


def test_a_translation_still_used_after_its_source_changed(files: Callable[..., Path]) -> None:
    video = MOVED.replace("      - text: Hello.\n", "")
    root = files(video, pt=MOVED_PT)
    [stale] = applied(root, ("One line about it.", "One line about this.")).stale
    assert stale.beats == ("a_b1",) and Project.load(root, "pt").config.scenes[0].beats[0].text == "Uma linha sobre isso."
    reason, file, line = refusal(applied(root, ("Uma linha sobre isso.", "Outra."), variant="pt"))
    assert "older source text" in reason and "not used" not in reason and (file, line) == ("pt.yaml", 2)
    assert applied(root, ("One line about this.", "One line about that.")).stale == ()   # it was out of date already


def test_a_cold_open_copy_follows_its_beat(files: Callable[..., Path]) -> None:
    video = TWO + "cold_open: [a_b2]\n"
    root = files(video)
    result = applied(root, ("Two.", "Dos."))   # on the page twice
    assert [text.beat for text in result.written] == ["a_b2"] and result.not_written == () and result.characters == 4
    assert [beat.text for _, beat in Project.load(root).beats()] == ["Dos.", "One.", "Dos."]
    project = Project.load(files(video))
    page = text_page(narration_script(project)).replace("Two.", "Dos.", 1)   # only the copy
    assert "change that beat" in refusal(apply_page(project, read_page(page))[1])[0]


def test_a_beat_changed_in_both_places(files: Callable[..., Path]) -> None:
    root = files(TWO)
    page = read_page(text_page(narration_script(Project.load(root))).replace("One.", "Uno.").replace("Two.", "Dos."))
    now = TWO.replace("One.", "First.")
    project = Project.load(files(now))
    comparison, result = apply_page(project, page, ["a_b2"])
    assert result.not_written == () and [text.beat for text in result.written] == ["a_b2"]
    project = Project.load(root)
    result = apply_page(project, page)[1]
    assert "`--beat a_b1` writes the page's" in refusal(result)[0]
    assert [text.beat for text in apply_page(project, page, ["a_b1"])[1].written] == ["a_b1"]
    assert (root / "video.yaml").read_text(encoding="utf-8") == TWO.replace("One.", "Uno.").replace("Two.", "Dos.")
    with pytest.raises(VidgenError, match="unknown beat id.*x; beats: a_b1, a_b2"):
        apply_page(project, page, ["x"])


ANCHORED = beats('- text: Hear the rain.\n        ambience: {start: rain, at: "@rain"}') + "variants:\n  v: {title: V}\n"


def test_a_project_that_no_longer_loads_is_put_back(files: Callable[..., Path]) -> None:
    root = files(ANCHORED)
    with pytest.raises(VidgenError, match="nothing was written: (?s:.*)'@rain'"):
        applied(root, ("Hear the rain.", "Hear it."), ("Two.", "Dos."))
    assert (root / "video.yaml").read_text(encoding="utf-8") == ANCHORED and [path.name for path in root.iterdir()] == ["video.yaml"]


@pytest.mark.parametrize("error", [KeyboardInterrupt, OSError])
def test_every_file_is_put_back_when_it_stops(files: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, error: type[BaseException]) -> None:
    root = files(TWO)
    before = (root / "video.yaml").read_bytes()
    loads, writes = Project.load, []

    def load(*args: object, **kwargs: object) -> Project:
        if (root / "video.yaml").read_bytes() != before:
            raise error()
        return loads(*args, **kwargs)   # type: ignore[arg-type]

    def write(path: Path, data: bytes) -> None:
        writes.append(data)
        if len(writes) == 2:
            raise KeyboardInterrupt   # a second Ctrl+C
        path.write_bytes(data)

    monkeypatch.setattr(narration_apply, "write_bytes_atomic", write)
    project = loads(root)
    monkeypatch.setattr(Project, "load", load)
    with pytest.raises(KeyboardInterrupt if error is KeyboardInterrupt else VidgenError):
        write_beat_texts(project, {"a_b1": "Uno."})
    assert (root / "video.yaml").read_bytes() == before and len(writes) == 3


@pytest.mark.parametrize("error", [KeyboardInterrupt, PermissionError])
def test_the_first_file_is_put_back_when_the_second_fails(files: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, error: type[BaseException]) -> None:
    video = TWO + "variants:\n  pt: {language: pt, translations: pt.yaml, cut: {scenes: [a], beats: {a_b2: {text: Dois.}}}}\n"
    translation = "entries:\n  scenes.a.beats.a_b1.text: {source: One., text: Um.}\n"
    root = files(video, pt=translation)
    (root / "pt.yaml").chmod(0o640)
    write, written = narration_apply.write_bytes_atomic, []

    def write_one(path: Path, data: bytes) -> None:
        written.append(path.name)
        if len(written) == 2:
            raise error()
        write(path, data)

    monkeypatch.setattr(narration_apply, "write_bytes_atomic", write_one)
    changes = {"a_b1": "Uma.", "a_b2": "Duas."}
    with pytest.raises(KeyboardInterrupt if error is KeyboardInterrupt else VidgenError):
        write_beat_texts(Project.load(root, "pt"), changes)
    assert written == ["pt.yaml", "video.yaml", "pt.yaml"]
    assert ((root / "video.yaml").read_text(encoding="utf-8"), (root / "pt.yaml").read_text(encoding="utf-8")) == (video, translation)
    assert [path.name for path in write_beat_texts(Project.load(root, "pt"), changes).files] == ["pt.yaml", "video.yaml"]
    if os.name != "nt":
        assert (root / "pt.yaml").stat().st_mode & 0o777 == 0o640


def test_a_read_only_file_is_not_written(files: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = files(TWO)
    monkeypatch.setattr(narration_apply.os, "access", lambda path, mode: False)   # root may write any file
    assert refusal(write_beat_texts(Project.load(root), {"a_b1": "Uno."})) == ("the file is read-only", "video.yaml", 7)
    assert (root / "video.yaml").read_text(encoding="utf-8") == TWO


@pytest.mark.parametrize("old, page, new", [
    ("Bonjour\u00a0!", "Bonjour à tous !", "Bonjour à tous\u00a0!"),
    ("«\u00a0Il a 10\u202f000 km\u00a0» et 20\u00a0km.", "« Il a 10 000 km » ou 30 km.", "«\u00a0Il a 10\u202f000 km\u00a0» ou 30\u00a0km."),
    ("Il dit «\u00a0oui\u00a0».", "Il dit « peut-être pas ».", "Il dit «\u00a0peut-être pas\u00a0»."),
    ("Vers 10\u00a0km d'ici.", "Il court vers ici.", "Il court vers ici."),
])
def test_special_spaces_stay(files: Callable[..., Path], old: str, page: str, new: str) -> None:
    video = VIDEO % f"      - text: {old}"
    root = files(video)
    assert applied(root, (" ".join(old.split()), page)).not_written == ()
    assert (root / "video.yaml").read_text(encoding="utf-8") == video.replace(old, new)


def test_more_than_the_texts_would_change(files: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = files(TWO)
    text = narration_apply._with_texts
    monkeypatch.setattr(narration_apply, "_with_texts", lambda targets: text(targets).replace("Two.", "Dos."))
    monkeypatch.setattr(narration_apply, "_is_writable", lambda targets: True)
    with pytest.raises(VidgenError, match="nothing was written: other beats would change too: a_b2"):
        write_beat_texts(Project.load(root), {"a_b1": "Uno."})
    monkeypatch.setattr(narration_apply, "_with_texts", lambda targets: text(targets).replace("{text: Hi}", "{text: Ho}"))
    with pytest.raises(VidgenError, match="nothing was written: more than the beats' texts would change"):
        write_beat_texts(Project.load(root), {"a_b1": "Uno."})
    assert (root / "video.yaml").read_text(encoding="utf-8") == TWO


@pytest.mark.parametrize("step", ["_loaded_variants", "plan_tts"])   # before the files are written, and after
def test_what_another_program_saves_is_kept(files: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    root = files(TWO)
    project = Project.load(root)

    def save(*args: object) -> dict[str | None, Project]:
        (root / "video.yaml").write_text("mine", encoding="utf-8")
        if step == "plan_tts":
            raise VidgenError("no")
        return {None: project}

    monkeypatch.setattr(narration_apply, step, save)
    with pytest.raises(VidgenError, match="nothing was written: (.*changed meanwhile|no)"):
        write_beat_texts(project, {"a_b1": "Uno."})
    assert (root / "video.yaml").read_text(encoding="utf-8") == "mine"


def test_a_project_loaded_before_an_edit(files: Callable[..., Path]) -> None:
    root = files(TWO)
    project = Project.load(root)
    saved = files(TWO.replace("One.", "Mine.")) / "video.yaml"
    assert refusal(write_beat_texts(project, {"a_b1": "Uno."}))[2] == 3   # only its scene is found
    assert "Mine." in saved.read_text(encoding="utf-8")


def test_report(files: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = files(TWO + CUT)
    monkeypatch.chdir(root)
    project = Project.load(root, "v")
    write_own_recording(project.audio_dir, "a_b2", b"mine", "Two.")
    page = read_page(text_page(narration_script(project)).replace("Two.", "Dos."))
    assert apply_report(project, *apply_page(project, page)).split("\n")[3:] == [
        "1 beat: 1 changed", "written: a_b2 (video.yaml line 8); also changes the base video", "to voice again: 0 characters; to record again: a_b2",
        "next: vidgen tts --dry-run --variant v",
    ]
    project = Project.load(root, "v")
    assert apply_report(project, *apply_page(project, page)).endswith("\nnothing was written")


def test_command(files: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = files(TWO.replace("One.", "One [laugh]."))
    page = tmp_path / "page.md"
    page.write_text(markdown_page(narration_script(Project.load(root))).replace("> One.", "> Uno.").replace("> Two.", "> Olá: dois."), encoding="utf-8")
    command = ["script", str(root), "--apply", str(page)]
    assert main([*command, "--json", "--beat", "a_b2"]) == 0
    document = json.loads(capsys.readouterr().out)
    file = str(root.resolve() / "video.yaml")
    assert (document["ok"], document["action"], document["files"], document["not_written"], document["tts_characters"]) == (True, "apply", [file], [], len("Olá: dois."))
    assert document["written"] == [{"beat": "a_b2", "file": file, "line": 8, "changes_base": False}]
    assert (document["beats"][1]["state"], document["record_again"], document["stale_translations"]) == ("changed", [], [])
    assert main([*command, "--json"]) == 1
    document = json.loads(capsys.readouterr().out)
    assert (document["ok"], document["files"]) == (False, []) and document["not_written"][0].keys() == {"beat", "reason", "file", "line"}
    assert main(command) == 1
    assert "not written: a_b1 (video.yaml line 7): its text has marks" in capsys.readouterr().out
    for option in (["--output", "a.md"], ["--format", "md"]):
        assert main([*command, *option]) == 1
        assert f"{option[0]}: only for writing the page, not with --apply" in capsys.readouterr().err
    assert main([*command, "--compare", str(page)]) == 2
    assert main(["script", str(root), "--beat", "a_b1"]) == 1


# ----- the new words of review notes ------------------------------------------------------------------


def note(beat: str, old: str, new: str | None, scene: str = "a") -> ReviewNote:
    return ReviewNote(scene=scene, beat=beat, offset=0.0, time=0.0, text="", beat_text=old, new_text=new)


def applied_notes(root: Path, *notes: ReviewNote, variant: str | None = None) -> AppliedTexts:
    project = Project.load(root, variant)
    return apply_notes(project, check_notes(project, ReviewNotes(title="T", variant=variant, preview=False, animatic=True, notes=list(notes)), False))


def test_only_the_new_words_of_notes_are_written(files: Callable[..., Path]) -> None:
    root = files(TWO)
    notes = [note("a_b1", "One.", None), note("a_b1", "One.", "Uno: \u201cone\u201d.\n"), note("a_b1", "One.", 'Uno: "one".'), note("a_b2", "Zwei.", "Two.")]
    result = applied_notes(root, *notes)
    assert [text.beat for text in result.written] == ["a_b1"] and result.not_written == ()
    written = TWO.replace("One.", '"Uno: \u201cone\u201d."')
    assert (root / "video.yaml").read_text(encoding="utf-8") == written
    assert applied_notes(root, *notes) == AppliedTexts()   # done already
    assert (root / "video.yaml").read_text(encoding="utf-8") == written


#: name: (the beats of the project, the notes, the reason)
HELD_NOTES = {
    "text changed": (TWO, [note("a_b1", "Ein.", "Uno.")], "changed since the review"),
    "beat gone": (TWO, [note("a_b9", "One.", "Uno.")], "no such beat in the scene a"),
    "scene gone": (TWO, [note("a_b1", "One.", "Uno.", scene="b")], "no such scene b"),
    "two texts": (TWO, [note("a_b1", "One.", "Uno."), note("a_b1", "One.", "Un.")], "two notes have different words"),
    "control character": (TWO, [note("a_b1", "One.", "U\x1bno.")], "control or direction"),
    "direction character": (TWO, [note("a_b1", "One.", "\u202eUno.")], "control or direction"),
    "half a character": (TWO, [note("a_b1", "One.", "Uno \ud83d.")], "control or direction"),
    "too long": (TWO, [note("a_b1", "One.", "_a " * 100_000)], "longer than 10000 characters"),   # hours in the check for formatting
    "lost marks": (beats("- text: One [laugh]."), [note("a_b1", "One.", "Uno.")], r"\[laugh\]"),
    "variable": (beats("- text: In ${c}.", "\nvars: {c: Rome}\n"), [note("a_b1", "In Rome.", "In Bonn.")], "uses a variable"),
    "cold-open copy": (TWO + "cold_open: [a_b1]\n", [note("cold_open_a_b1", "One.", "Uno.", scene="cold_open")], "cold-open copy of a_b1"),
}


@pytest.mark.parametrize("video, notes, reason", HELD_NOTES.values(), ids=HELD_NOTES)
def test_held_notes(files: Callable[..., Path], video: str, notes: list[ReviewNote], reason: str) -> None:
    root = files(video)
    assert re.search(reason, refusal(applied_notes(root, *notes))[0])
    assert (root / "video.yaml").read_text(encoding="utf-8") == video


def test_new_words_for_an_included_file_are_held(files: Callable[..., Path]) -> None:
    root = files(TWO + "include: shorts.yaml\n", shorts="variants:\n  v: {cut: {scenes: [a], beats: {a_b2: {text: Dos.}}}}\n")
    reason, file, line = refusal(applied_notes(root, note("a_b2", "Dos.", "Zwei."), variant="v"))
    assert "included file" in reason and (file, line) == ("shorts.yaml", 2)


def test_the_other_notes_are_written(files: Callable[..., Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root, file = files(TWO), tmp_path / "notes.json"
    notes = [note("a_b2", "Two.", "Dos."), note("a\x1b_b9", "One.", "Uno.")]
    data = {"format": "vidgen-review-notes", "version": 2, "title": "T", "variant": None, "preview": False, "animatic": True}
    file.write_text(json.dumps({**data, "notes": [n.model_dump() for n in notes]}), encoding="utf-8")
    command = ["review", str(root), "--notes", str(file)]
    assert main(command) == 0 and (root / "video.yaml").read_text(encoding="utf-8") == TWO
    capsys.readouterr()
    assert main([*command, "--apply", "--json"]) == 1
    document = json.loads(capsys.readouterr().out)
    assert (document["ok"], document["written"][0]["beat"], document["not_written"][0]["line"], document["tts_characters"]) == (False, "a_b2", None, 4)
    assert (root / "video.yaml").read_text(encoding="utf-8") == TWO.replace("Two.", "Dos.")
    assert main([*command, "--apply"]) == 1
    out = capsys.readouterr().out
    assert out.endswith("not written: a\ufffd_b9 (video.yaml): the project has no such beat in the scene a\nnothing was written\n")


def test_an_edit_of_this_module_renders_nothing_again() -> None:
    assert "narration_apply.py" in NOT_RENDER_INPUTS
