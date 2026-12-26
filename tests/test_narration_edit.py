"""`vidgen script --compare`: an edited script page read back (vidgen.narration_edit); nothing is written."""

from __future__ import annotations

import json
import re
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_narration_script import ESCAPED_TEXTS, config, scene

from vidgen import videoplan
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.narration_edit import BeatEdit, PageComparison, compare_page, comparison_report, load_page, read_page
from vidgen.narration_script import markdown_page, narration_script, text_page
from vidgen.project import Project
from vidgen.tts.cache import write_own_recording

MakeProject = Callable[..., Path]
Page = Callable[[Any], str]
both_formats = pytest.mark.parametrize("page", [markdown_page, text_page])

#: Texts that look like other lines of a page.
CONFUSING_TEXTS = [
    "(The voice gets: a)", "The voice gets: a", "== x ==", "Scene a (b)", "## x", "---", "a\\", "\\*b\\", "&lt;b&gt; &nbsp;x",
    "[Narrator · talk_b2 · 3 words · 1.0 s recorded · #0123456789]", "Ana · talk_b2 · 3 words · 1.0 s", "Words: 7", "“q” 'r' « s »…",
    "大きい\n箱 KV。", "Oh [laugh] no", "a *b* c",
]


@pytest.fixture(autouse=True)
def recordings_last_3_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(videoplan, "_decoded_length", lambda *file: 3.0)


def loaded(make_project: MakeProject, *texts: str, **settings: Any) -> Project:
    return Project.load(make_project(config(scene("talk", *texts), **settings)))


def compared(project: Project, page: str) -> dict[str, BeatEdit]:
    return {edit.beat: edit for edit in compare_page(project, read_page(page)).beats}


def edited(page: str, *replacements: tuple[str, str]) -> str:
    for old, new in replacements:
        assert page.count(old) == 1, old
        page = page.replace(old, new)
    return page


@both_formats
def test_an_unedited_page_changes_nothing(make_project: MakeProject, page: Page) -> None:
    texts = [*(text for text, _ in ESCAPED_TEXTS), *CONFUSING_TEXTS]
    data = config(
        scene("talk", *texts, chapter="a · b · 3 words"), cold_open=["talk_b2"], variants={"pt": {"language": "pt"}},
        pronunciation={"KV": "kay vee"}, voice={"voice_id": "a", "label": "[A] · *B*"},
    )
    data["title"] = "[a] # b"
    root = make_project(data)
    for variant in (None, "pt"):
        project = Project.load(root, variant=variant)
        read = read_page(page(narration_script(project)))
        comparison = compare_page(project, read)
        assert [edit.beat for edit in comparison.beats if (edit.state, edit.old) != ("unchanged", edit.new)] == []
        assert (len(comparison.beats), comparison.characters, comparison.ignored, read.variant) == (len(texts) + 1, 0, (), variant)


@both_formats
def test_an_editors_changes_are_no_edits(make_project: MakeProject, page: Page) -> None:
    text = 'The "KV cache" isn\'t new... It stores the keys & values of a_b for every token before this one.'
    project = loaded(make_project, text, "大きい箱です。GPU です。", pronunciation={"KV": "kay vee"})
    curled = re.sub(r'"([^"]*)"', r"“\1”", page(narration_script(project))).replace("'", "’").replace("...", "…").replace(" & ", " &amp; " if page is markdown_page else " & ")
    paragraphs = [
        textwrap.fill(block, 50, subsequent_indent="> " if block.startswith(">") else "").replace("大きい箱", "大きい\n箱")
        for block in curled.split("\n\n")
    ]
    comparison = compare_page(project, read_page("\n\n\n".join(paragraphs)))
    assert [edit.state for edit in comparison.beats] == ["unchanged", "unchanged"] and comparison.ignored == ()


@both_formats
def test_states(make_project: MakeProject, page: Page) -> None:
    before = loaded(make_project, "One a.", "Two a.", "Three a.", "Four a.", "Five a.", "Six a.", "Seven a.")
    written = page(narration_script(before))
    mark = re.search(r"talk_b5`? · .*?( · #\w+)", written)
    assert mark is not None
    text = edited(written, ("Two a.", "Two b."), ("Four a.", "Four b."), (mark[1], ""), ("Five a.", "Five b."), ("Six a.", ""), ("talk_b7", "talk_b9"))
    now = loaded(make_project, "One a.", "Two a.", "Three c.", "Four c.", "Five a.", "Six a.", "Seven a.")
    edits = compared(now, text)
    assert {beat: edit.state for beat, edit in edits.items()} == {
        "talk_b1": "unchanged", "talk_b2": "changed", "talk_b3": "edited_in_project", "talk_b4": "conflict", "talk_b5": "unmarked",
        "talk_b6": "empty", "talk_b7": "missing", "talk_b9": "unknown",
    }
    assert edits["talk_b2"] == BeatEdit("talk_b2", "changed", "Narrator", "Two a.", "Two b.", 6)
    assert [beat for beat, edit in edits.items() if edit.characters] == ["talk_b2", "talk_b4", "talk_b5"]
    assert (edits["talk_b7"].new, edits["talk_b9"].old, edits["talk_b9"].new) == (None, None, "Seven a.")


@pytest.mark.parametrize("quote, other", ["'’", "’'"])
def test_an_editors_quotes_do_not_hide_an_edit_of_the_project(make_project: MakeProject, quote: str, other: str) -> None:
    page = markdown_page(narration_script(loaded(make_project, f"It isn{quote}t new."))).replace(quote, other)
    assert compared(loaded(make_project, "It isn't old."), page)["talk_b1"].state == "edited_in_project"


@pytest.mark.parametrize("copy_text, source_text, states", [
    ("Two b.", "Two a.", ("copy", "unchanged")), ("Two b.", "Two c.", ("copy", "changed")),
    ("Two b.", "Two b.", ("changed", "changed")), ("Two a.", "Two b.", ("unchanged", "changed")),
])
def test_cold_open_copy(make_project: MakeProject, copy_text: str, source_text: str, states: tuple[str, str]) -> None:
    project = loaded(make_project, "One.", "Two a.", cold_open=["talk_b2"])
    first, second, third = text_page(narration_script(project)).split("Two a.")
    comparison = compare_page(project, read_page(first + copy_text + second + source_text + third))
    edits = {edit.beat: edit for edit in comparison.beats}
    assert (edits["cold_open_talk_b2"].state, edits["talk_b2"].state) == states
    assert comparison.characters == (6 if states[1] == "changed" else 0)   # the copy gets its source's audio
    assert ("edit talk_b2 instead" in comparison_report(comparison)) == (states[0] == "copy")


def test_characters_are_those_the_voice_gets(make_project: MakeProject) -> None:
    project = loaded(make_project, "The KV cache.", "No [laugh] way at all.", "So kay vee.", pronunciation={"KV": "kay vee"})
    write_own_recording(project.audio_dir, "talk_b3", b"mine", "So kay vee.")
    page = markdown_page(narration_script(project))
    text = edited(page, ("> The KV cache.", "> A KV cache."), ("> No way at all.", "> No."), ("> So kay vee.", "> So KV."))
    edits = compared(project, text)
    assert edits["talk_b1"].characters == len("A kay vee cache.") and not edits["talk_b1"].has_marks
    laugh = len(project.spoken_texts()["talk_b2"]) - len("No way at all.")
    assert edits["talk_b2"].characters == len("No.") + laugh and edits["talk_b2"].has_marks   # the laugh stays, in a shorter text
    assert (edits["talk_b3"].state, edits["talk_b3"].own_recording) == ("changed", False)   # the voice says the same
    edits = compared(project, edited(page, ("> So kay vee.", "> So it is.")))
    assert (edits["talk_b3"].own_recording, edits["talk_b3"].characters) == (True, 0)


def test_other_text_is_ignored_and_named(make_project: MakeProject) -> None:
    project = loaded(make_project, "One.", "Two.")
    page = markdown_page(narration_script(project))
    first, second = "> One.", "> Two."
    read = read_page(edited(page, (first, "Uno\ntwo.\n\nIs this\nright?"), (second, "> Two\nlines.\n>\n> More."), ("### Scene", "Shorter!\n\n### Scene")))
    assert [beat.text for beat in read.beats] == ["Uno two.", "Two lines. More."]
    ignored = compare_page(project, read).ignored
    assert [text.text for text in ignored] == ["Shorter!", "Is this right?"]
    lines = page.split("\n")
    assert ignored[0].line == lines.index("### Scene `talk` (`text_card`)") + 1


@both_formats
@pytest.mark.parametrize("old, new, ignored", [
    ("Chap", "Part", "Part"), ("Title", "Name", "Name"), ("Narrator", "Ana", "Ana .*talk_b1.*"), ("kay vee", "kay vay", ".*The voice gets: A kay vay.*"),
    (" · #", " · shorter, please · #", ".*talk_b1.* shorter, please .*"), ("Speech:", "Too long!\nSpeech:", "Too long!"),
    ("(## |== )Chap", r"Hm\n---\n\n\1Chap", "Hm"),
])
def test_an_edit_of_another_line_is_named(make_project: MakeProject, page: Page, old: str, new: str, ignored: str) -> None:
    data = config(scene("talk", "A KV.", "Two.", chapter="Chap"), pronunciation={"KV": "kay vee"})
    data["title"] = "Title"
    project = Project.load(make_project(data))
    written = page(narration_script(project))
    comparison = compare_page(project, read_page(re.sub(old, new, written, count=1)))
    assert [edit.state for edit in comparison.beats] == ["unchanged", "unchanged"]
    assert len(comparison.ignored) == 1 and re.fullmatch(ignored, re.sub(r"[*\[\]`]", "", comparison.ignored[0].text))


def test_what_the_voice_got_for_an_older_text_is_no_edit(make_project: MakeProject) -> None:
    page = markdown_page(narration_script(loaded(make_project, "A KV.", pronunciation={"KV": "kay vee"})))
    comparison = compare_page(loaded(make_project, "One KV.", pronunciation={"KV": "kay vee"}), read_page(page))
    assert (comparison.beats[0].state, comparison.ignored) == ("edited_in_project", ())


@both_formats
def test_a_damaged_line_of_facts_gives_its_text_to_no_other_beat(make_project: MakeProject, page: Page) -> None:
    project = loaded(make_project, "One.", "Two.")
    comparison = compare_page(project, read_page(re.sub(r"talk_b2`? · 1 word", "talk b2", page(narration_script(project)))))
    assert [edit.state for edit in comparison.beats] == ["unchanged", "missing"]
    assert "Two." in comparison.ignored[-1].text


def test_a_line_typed_under_a_text_belongs_to_it(make_project: MakeProject) -> None:
    project = loaded(make_project, "One.", "Two.")
    for page, more in ((text_page, "More."), (markdown_page, "More."), (markdown_page, "> More.")):
        edits = compared(project, page(narration_script(project)).replace("One.", f"One.\n{more}"))
        assert (edits["talk_b1"].state, edits["talk_b1"].new) == ("changed", "One. More.")


@pytest.mark.parametrize("change", [lambda page: page.replace(" ", "\u00a0"), lambda page: page.replace("·", "•")])
def test_an_editors_spaces_and_dots(make_project: MakeProject, change: Page) -> None:
    root = make_project(config(scene("talk", "One a."), variants={"pt": {"language": "pt"}}))
    read = read_page(change(markdown_page(narration_script(Project.load(root, variant="pt")))))
    assert read.variant == "pt" and compare_page(Project.load(root, variant="pt"), read).ignored == ()


def test_report(make_project: MakeProject) -> None:
    project = loaded(make_project, "One.", "Two [laugh] a.", "Three.")
    write_own_recording(project.audio_dir, "talk_b3", b"mine", "Three.")
    page = edited(text_page(narration_script(project)), ("One.", "One\x1b[2J b."), ("Three.", "Four.\n\nA note."))
    line = page.split("\n").index("A note.") + 1
    assert comparison_report(compare_page(project, read_page(page))) == "\n".join([
        "talk_b1 (Narrator): changed; 10 characters", "  old: One.", "  new: One\ufffd[2J b.",
        "talk_b3 (Narrator): changed; your own recording: record again", "  old: Three.", "  new: Four.",
        f"line {line}: ignored: A note.",
        "3 beats: 1 unchanged, 2 changed",
        "to voice again: at most 10 characters in 1 beat; to record again: 1 beat",
    ])
    assert comparison_report(PageComparison((), ())).endswith("to voice again: at most 0 characters in 0 beats")


def test_page_errors(make_project: MakeProject, tmp_path: Path) -> None:
    root = make_project(config(scene("talk", "One."), variants={"pt": {"language": "pt"}}))
    base, variant = Project.load(root), Project.load(root, variant="pt")
    page, pt_page = (markdown_page(narration_script(project)) for project in (base, variant))
    with pytest.raises(VidgenError, match="this page is of variant 'pt'; add --variant pt"):
        compare_page(base, read_page(pt_page))
    with pytest.raises(VidgenError, match="leave out --variant"):
        compare_page(variant, read_page(page))
    with pytest.raises(VidgenError, match=r"'talk_b1' is on the page twice \(lines 9 and "):
        read_page(page + "\n" + page)
    with pytest.raises(VidgenError, match="no beat found"):
        read_page("# T\n\nHello.\n")
    with pytest.raises(VidgenError, match="save it as .md or .txt"):
        load_page(tmp_path / "script.docx")


def test_command(make_project: MakeProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(config(scene("talk", "One.", "Two.")))
    file = tmp_path / "page.md"
    file.write_text(edited(markdown_page(narration_script(Project.load(root))), ("> Two.", "> Olá.\n\nNote.")), encoding="utf-8-sig", newline="\r\n")
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    assert main(["script", str(root), "--compare", str(file)]) == 0
    assert "  new: Olá.\n" in capsys.readouterr().out
    assert main(["script", str(root), "--compare", str(file), "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert (document["command"], document["action"], document["file"], document["characters"]) == ("script", "compare", str(file), 4)
    assert document["beats"][1] == {
        "beat": "talk_b2", "state": "changed", "speaker": "Narrator", "old": "Two.", "new": "Olá.", "characters": 4,
        "own_recording": False, "copy_of": None, "has_marks": False,
    }
    assert [ignored["text"] for ignored in document["ignored"]] == ["Note."]
    for option in (["--output", "a.md"], ["--format", "md"]):
        assert main(["script", str(root), "--compare", str(file), *option]) == 1
        assert f"{option[0]}: only for writing the page, not with --compare" in capsys.readouterr().err
    assert {path: path.read_bytes() for path in root.rglob("*") if path.is_file()} == before
