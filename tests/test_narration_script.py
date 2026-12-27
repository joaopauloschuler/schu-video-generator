"""`vidgen script`: the whole narration on one page (vidgen.narration_script); nothing is rendered or voiced."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from conftest import minimal_config

from vidgen import videoplan
from vidgen.cli import main
from vidgen.narration_script import markdown_page, markdown_text, narration_script, script_page, text_page
from vidgen.project import Project
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.translation import source_hash
from vidgen.tts import beat_providers
from vidgen.tts.cache import write_own_recording

MakeProject = Callable[..., Path]


def scene(scene_id: str, *texts: str, **keys: Any) -> dict[str, Any]:
    timing = {"beats": [{"text": text} for text in texts]} if texts else {"duration": 1}
    return {"id": scene_id, "type": "text_card", "params": {"text": "x"}, **timing, **keys}


def config(*scenes: dict[str, Any], **settings: Any) -> dict[str, Any]:
    return minimal_config(title="T", narration={"words_per_second": 2.0}, scenes=list(scenes), **settings)


@pytest.fixture
def four_states(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Beats ``talk_b1`` ... ``talk_b5``: ok, own, own of an older text, stale and missing; every recording lasts 3 s."""
    root = make_project(config(scene("talk", "One two.", "Three four.", "Five six.", "Seven eight.", "Nine ten eleven.")))
    project = Project.load(root)
    audio = project.audio_dir
    write_own_recording(audio, "talk_b2", b"mine", "Three four.")
    write_own_recording(audio, "talk_b3", b"mine too", "Five.")
    keys = {"talk_b1": beat_providers(project)["talk_b1"].cache_key("One two."), "talk_b4": "0" * 64}
    for beat_id, key in keys.items():
        (audio / f"{beat_id}.mp3").write_bytes(b"voiced")
        (audio / f"{beat_id}.hash").write_text(key, encoding="utf-8")
    monkeypatch.setattr(videoplan, "_decoded_length", lambda *file: 3.0)
    return root


def test_states_and_seconds_on_both_pages(four_states: Path) -> None:
    script = narration_script(Project.load(four_states))
    facts = {
        "talk_b1": "2 words · 3.0 s recorded",
        "talk_b2": "2 words · 3.0 s recorded by you",
        "talk_b3": "2 words · 3.0 s recorded by you, says an older text",
        "talk_b4": "2 words · 3.0 s recorded with an older text or voice",
        "talk_b5": "3 words · 1.5 s estimated, not recorded yet",
    }
    texts = {beat.id: beat.text for beat in script.beats}
    markdown, text = markdown_page(script).split("\n"), text_page(script).split("\n")
    for beat_id, fact in facts.items():
        mark = f"#{source_hash(texts[beat_id])}"
        assert f"**Narrator** · `{beat_id}` · {fact} · {mark}" in markdown
        assert f"[Narrator · {beat_id} · {fact} · {mark}]" in text
    summary = "Beats: 5 (1 recorded, 2 recorded by you, 1 recorded with an older text or voice, 1 not recorded yet)"
    speech = "Speech: about 14 s, without the pauses between the beats; estimated from the words where not recorded"
    assert {f"- {summary}", f"- {speech}", "- Words: 11"} <= set(markdown) and {summary, speech, "Words: 11"} <= set(text)


def test_json(four_states: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["script", str(four_states), "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert (document["file"], document["variant"], document["language"]) == (None, None, None)
    assert (document["words"], document["seconds"]) == (11, 13.5)
    assert document["counts"] == {"ok": 1, "own": 2, "stale": 1, "missing": 1}
    beats = document["scenes"][0]["beats"]
    assert [beat["text_changed"] for beat in beats] == [False, False, True, False, False]
    assert beats[3]["state"] == "stale" and beats[3]["seconds_from"] == "recorded"
    assert beats[4] == {
        "beat": "talk_b5", "voice": "default", "speaker": "Narrator", "text": "Nine ten eleven.", "spoken": None, "words": 3,
        "seconds": 1.5, "seconds_from": "estimated", "state": "missing", "text_changed": False, "copy_of": None,
    }


def test_whole_markdown_and_text_page(make_project: MakeProject) -> None:
    data = config(
        scene("card", chapter={"title": "The start", "number": 1}),
        scene("silent"),
        scene("talk", "The KV cache.\nIt is fast.", "Oh?"),
        scene("end", chapter="Bye"),
        voices={"dr_ana": {"voice_id": "a"}}, pronunciation={"KV": "kay vee"},
    )
    data["scenes"][2]["beats"][1]["voice"] = "dr_ana"
    script = narration_script(Project.load(make_project(data)))
    summary = (
        "Words: 7", "Speech: about 4 s, without the pauses between the beats; estimated from the words where not recorded",
        "Beats: 2 (2 not recorded yet)",
    )
    assert markdown_page(script) == "\n\n".join([
        "# T", "\n".join(f"- {line}" for line in summary),
        "## 1 · The start",
        "### Scene `talk` (`text_card`)",
        "**Narrator** · `talk_b1` · 6 words · 3.0 s estimated, not recorded yet · #2dfad4d8b1",
        "> The KV cache. It is fast.",
        "The voice gets: The kay vee cache. It is fast.",
        "**Dr ana** · `talk_b2` · 1 word · 0.5 s estimated, not recorded yet · #0fd77a83d9",
        "> Oh?",
        "## Bye",
    ]) + "\n"
    assert text_page(script) == "\n\n".join([
        "T\n=", "\n".join(summary),
        "== 1 · The start ==",
        "Scene talk (text_card)",
        "[Narrator · talk_b1 · 6 words · 3.0 s estimated, not recorded yet · #2dfad4d8b1]\nThe KV cache. It is fast.\n(The voice gets: The kay vee cache. It is fast.)",
        "[Dr ana · talk_b2 · 1 word · 0.5 s estimated, not recorded yet · #0fd77a83d9]\nOh?",
        "== Bye ==",
    ]) + "\n"
    assert [(s.id, s.chapter, len(s.beats)) for s in script.scenes] == [("card", "The start", 0), ("talk", "The start", 2), ("end", "Bye", 0)]


def test_variant_has_its_own_texts(make_project: MakeProject, capsys: pytest.CaptureFixture[str]) -> None:
    pt = {"language": "pt-BR", "scenes": [scene("talk", "Bom dia.")]}
    root = make_project(config(scene("talk", "Good morning."), variants={"pt": pt}))
    assert main(["script", str(root), "--variant", "pt"]) == 0
    page = capsys.readouterr().out
    assert "> Bom dia." in page and "Good morning." not in page
    assert "- Language: pt-BR\n- Variant: pt\n" in page


def test_cold_open_copy_is_named(make_project: MakeProject) -> None:
    script = narration_script(Project.load(make_project(config(scene("talk", "One.", "Two."), cold_open=["talk_b2"]))))
    assert [(beat.id, beat.copy_of) for beat in script.beats] == [("cold_open_talk_b2", "talk_b2"), ("talk_b1", None), ("talk_b2", None)]
    assert "not recorded yet · copy of `talk_b2` · #55691f9051\n\n> Two." in markdown_page(script)


ESCAPED_TEXTS = [
    ("a*b* _c_ `d` ~~e~~", r"a\*b\* \_c\_ \`d\` \~\~e\~\~"),
    ("# <b> [x](y) \\ R&D &amp; z", r"\# \<b> \[x](y) \\ R&D \&amp; z"),
    ("$x$", r"\$x\$"), ("1. one", r"1\. one"), ("- one", r"\- one"), ("> one", r"\> one"), ("1.5 is 3 - 1.5.", "1.5 is 3 - 1.5."), ("One\n\n  two", "One two"),
]


@pytest.mark.parametrize("text, escaped", ESCAPED_TEXTS)
def test_markdown_shows_the_text_as_written(text: str, escaped: str) -> None:
    assert markdown_text(text) == escaped


def test_text_page_is_not_escaped(make_project: MakeProject) -> None:
    script = narration_script(Project.load(make_project(config(scene("talk", "Use a_b [now] # 1.")))))
    assert "\nUse a_b [now] # 1.\n" in text_page(script) and r"> Use a\_b \[now] \# 1." in markdown_page(script)


def test_project_without_beats(make_project: MakeProject, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(config(scene("card", chapter="Start")))
    assert main(["script", str(root)]) == 0
    assert capsys.readouterr().out == "# T\n\nThis video has no narration: none of its scenes has beats.\n"


def test_output_is_written_and_its_name_chooses_the_format(
    make_project: MakeProject, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_project(config(scene("talk", "Olá.")))
    script = narration_script(Project.load(root))
    monkeypatch.chdir(tmp_path)
    for name, options, page in (("a.txt", [], text_page), ("a.md", [], markdown_page), ("a.txt", ["--format", "md"], markdown_page)):
        assert main(["script", str(root), "--output", name, *options]) == 0
        assert capsys.readouterr().out == f"script: {tmp_path / name}\n"
        assert (tmp_path / name).read_text(encoding="utf-8") == page(script)
    assert script_page(script) == markdown_page(script)
    assert main(["script", str(root), "--output", "new/b.md", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["file"] == str(tmp_path / "new" / "b.md")
    assert main(["script", str(root), "--output", "new"]) == 1 and "is a folder" in capsys.readouterr().err


@pytest.mark.parametrize("options", [[], ["--variant", "pt"], ["--variant", "teaser"]])
@pytest.mark.parametrize("name, location", [("code.txt", "scenes[0].params.file"), ("pt.txt", "variants.pt.translations")])
def test_output_never_replaces_a_file_any_variant_names(
    make_project: MakeProject, capsys: pytest.CaptureFixture[str], name: str, location: str, options: list[str]
) -> None:
    code = {"id": "code", "type": "code", "params": {"file": "code.txt"}, "beats": [{"text": "Look."}]}
    variants = {"pt": {"language": "pt", "translations": "pt.txt"}, "teaser": {"cut": {"scenes": ["talk"]}}}
    root = make_project(config(code, scene("talk", "Hi."), variants=variants))
    (root / "code.txt").write_text("x = 1\n", encoding="utf-8")
    (root / "pt.txt").write_text("language: pt\n", encoding="utf-8")
    before = (root / name).read_bytes()
    assert main(["script", str(root), "--output", str(root / name), *options]) == 1
    assert f"{location}: {name} is a file this project uses; give --output another name" in capsys.readouterr().err
    assert (root / name).read_bytes() == before


@pytest.mark.parametrize("name", ["video.yaml", "audio/talk_b1.mp3", "script"])
def test_output_is_a_page_by_its_name(make_project: MakeProject, capsys: pytest.CaptureFixture[str], name: str) -> None:
    root = make_project(config(scene("talk", "Hi.")))
    before = (root / "video.yaml").read_bytes()
    assert main(["script", str(root), "--output", str(root / name)]) == 1
    assert "give --output a name ending in .md or .txt" in capsys.readouterr().err
    assert (root / "video.yaml").read_bytes() == before and not (root / "audio" / "talk_b1.mp3").exists()


def test_a_redirected_page_is_utf8(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(config(scene("talk", "大きい。")))
    redirected = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.stdout", redirected)
    assert main(["script", str(root)]) == 0
    redirected.flush()
    assert "> 大きい。" in redirected.buffer.getvalue().decode("utf-8")


def test_an_edit_of_the_page_renders_nothing_again() -> None:
    assert {"narration_script.py", "narration_edit.py"} <= NOT_RENDER_INPUTS
