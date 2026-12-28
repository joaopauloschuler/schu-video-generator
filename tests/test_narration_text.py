"""Warnings about narration a voice would read literally. No network (urlopen mocked)."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from vidgen.cli import main, validate_warnings
from vidgen.config import VoiceConfig
from vidgen.narration_text import literal_fragments, narration_text_warnings
from vidgen.project import Project

KOKORO = VoiceConfig(provider="kokoro", voice="af_heart")
V2, V3 = VoiceConfig(), VoiceConfig(model_id="eleven_v3")
OPENROUTER = VoiceConfig(provider="openrouter", model="some/tts", voice="x")


def texts(text: str, voice: VoiceConfig = V2, language: str | None = None) -> list[str]:
    return [fragment.text for fragment in literal_fragments(text, voice, language)]


def one_beat(make_project: Any, *beats: str, **config: Any) -> Project:
    scene = {"id": "intro", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": t} for t in beats]}
    return Project.load(make_project(minimal_config(scenes=[scene], **config)))


@pytest.mark.parametrize(
    ("text", "fragments", "fix"),
    [
        ("This is **fast**.", ["**fast**"], "remove the Markdown (for feeling use `emotion:`)"),
        ("这是**重点**内容", ["**重点**"], "remove the Markdown (for feeling use `emotion:`)"),
        ("Call `run()` now.", ["`run()`"], "remove the Markdown"),
        ("See [the docs](https://a.org/b) now.", ["[the docs](https://a.org/b)"], "remove the Markdown"),
        ("Go to https://a.org/b.", ["https://a.org/b"], "write the address as it is spoken, or add a `pronunciation:` entry"),
        ("Go to www.a.org, then stop.", ["www.a.org"], "write the address as it is spoken, or add a `pronunciation:` entry"),
        ("And then [pause] it fell.", ["[pause]"], "use the beat's `pause:`"),
        ("It fell. [beat] Then he left.", ["[beat]"], "use the beat's `pause:`"),
        ("[warmly] Welcome back.", ["[warmly]"], "use `emotion:`"),
        ("[Speak softly] Hello.", ["[Speak softly]"], "use `emotion:`"),
        ("One. [pause: 2 seconds] Two [pause 1.5s] three.", ["[pause: 2 seconds]", "[pause 1.5s]"], "use the beat's `pause:`"),
        ("[excited] we won!", ["[excited]"], "use `emotion: excited`"),
        ("Well [coughs] yes.", ["[coughs]"], None),
        ("Stop. [door slams] Who is there?", ["[door slams]"], None),
        ("This is <b>bold</b>.", ["<b>", "</b>"], "remove the tag"),
        ('A <span class="x">word', ['<span class="x">'], "remove the tag"),
        ("The speed is TBD.", ["TBD"], "write the missing words"),
        ("TODO: explain this.", ["TODO"], "write the missing words"),
        ("The speed is TODO percent.", ["TODO"], "write the missing words"),
        ("Up in 2023.[^1] Then[^my-note] down.", ["[^1]", "[^my-note]"], "remove the Markdown"),
        ("See [the docs][1] now.", ["[the docs][1]"], "remove the Markdown"),
        ("[x] Pay.\n- [ ] Ship.\n  [X] Rest.", ["[x]", "- [ ]", "[X]"], "remove the Markdown"),
        ("AT&amp;T and R&#38;D, 5&#xA0;ms.", ["&amp;", "&#38;", "&#xA0;"], "write the character itself"),
    ],
)
def test_read_literally(text: str, fragments: list[str], fix: str | None) -> None:
    found = literal_fragments(text, V2)
    assert [f.text for f in found] == fragments
    assert {f.fix for f in found} == {fix or "the sounds a voice can make are [gasp], [hmm], [laugh], [sigh], [giggle], [groan], [beep]"}


@pytest.mark.parametrize(
    "text",
    [
        "If a < b and c > d, stop (or not).",
        "x**2 and y**2, or 2 ** 3 ** 4, or f(*args, **kwargs).",
        "Hawai`i and O`ahu.",
        "In [0, 1], the value a[i] and items[index] of handlers[name](event) and citation [12].",
        'He wrote: "[We] trained [the] model [sic]."',
        "[NASA] astronauts and [Family] members.",
        "Press the [pause] button.",
        "Keep a TODO list. The tool finds TODO comments. Todo esto.",
        "TODO lists help.",
        "Visit example dot com.",
        "The pattern [^a-z] or [^a-zA-Z0-9] matches the rest.",
        "The matrix a[i][0], the entry [0][1] and sources [1][2].",
        "Let [x] be a set, and mark [ ] here.",
        "AT&T, R&D; &copy 2023, &nosuch; and &notit; stay.",
    ],
)
def test_ordinary_text(text: str) -> None:
    assert texts(text) == []


def test_what_a_voice_understands_is_left_out() -> None:
    cues = "[warmly] Hello. [pause] Bye."
    assert texts(cues, KOKORO) == texts(cues, V2) == ["[warmly]", "[pause]"]
    assert texts(cues, V3) == texts(cues, VoiceConfig(model_id="eleven_v4_turbo")) == texts(cues, OPENROUTER) == []
    assert texts("This is **fast**.", V3) == texts("This is **fast**.", OPENROUTER) == ["**fast**"]
    ssml = 'Wait <break time="1s"/> now.'
    assert texts(ssml, KOKORO) == ['<break time="1s"/>']
    assert texts(ssml, V2) == texts(ssml, OPENROUTER) == []
    ipa = "[Kyiv](/kˈiv/) is [big](+1)."
    assert texts(ipa, KOKORO) == []
    assert texts(ipa, V2) == ["[Kyiv](/kˈiv/)", "[big](+1)"]


def test_entities_belong_to_ssml_except_with_kokoro() -> None:
    ssml = 'AT&amp;T <break time="1s"/> grew.'
    assert texts(ssml, V2) == texts(ssml, OPENROUTER) == []
    assert texts(ssml, KOKORO) == ["&amp;", '<break time="1s"/>']
    assert texts("AT&amp;T <b>grew</b>.", V2) == ["&amp;", "<b>", "</b>"]


def test_two_cues_are_no_reference_link() -> None:
    assert texts("[laughs][whispers] Hello.", V3) == []
    for voice in (V3, OPENROUTER, KOKORO):
        assert texts("[x] See [it][2].[^3]", voice) == ["[x]", "[it][2]", "[^3]"]


def test_todo_is_a_word_in_spanish_and_portuguese() -> None:
    for language in ("es", "pt-BR"):
        assert texts("TODO: es posible.", language=language) == []
    assert texts("TODO: es posible.", VoiceConfig(provider="kokoro", voice="ef_dora", lang="e")) == []
    assert texts("TODO: schreiben.", language="de") == ["TODO"]


def test_one_warning_per_beat(make_project: Any) -> None:
    long = "**" + "very " * 20 + "long**"
    project = one_beat(make_project, "It is **fast**.", "[laugh] *Fine* and [sigh] done.", f"{long} `a` `b` `c` `d`")
    first, second = narration_text_warnings(project)
    assert first == "beat intro_b1: the voice may read '**fast**' literally; remove the Markdown (for feeling use `emotion:`)"
    assert second.startswith("beat intro_b3: the voice may read '**very very") and "…', '`a`', '`b`' and 2 more literally; " in second
    assert second.count("Markdown") == 1
    assert narration_text_warnings(project, {"intro_b2"}) == []
    assert first in validate_warnings(project)


def test_a_cold_open_line_is_reported_once(make_project: Any) -> None:
    project = one_beat(make_project, "Plain.", "It is **fast**.", cold_open=["intro_b2"])
    assert [w.split(":")[0] for w in narration_text_warnings(project)] == ["beat intro_b2"]


def test_pronunciation_silences_and_added_tags_are_not_the_authors(make_project: Any) -> None:
    said = one_beat(make_project, "See https://a.org.", pronunciation={"https://a.org": "a dot org"})
    assert narration_text_warnings(said) == []
    voice = {"model_id": "eleven_v3", "emotion": "excited"}
    assert narration_text_warnings(one_beat(make_project, "[laugh] Hello.", voice=voice)) == []


class _Audio:
    def read(self) -> bytes:
        return b"MP3"

    def __enter__(self) -> _Audio:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


def test_tts_warns_before_the_first_request_only_for_beats_it_voices(
    make_project: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = one_beat(make_project, "It is **fast**.", "Plain.").root
    warning = "beat intro_b1: the voice may read '**fast**' literally"
    seen: list[str] = []

    def fake(request: urllib.request.Request, timeout: float) -> _Audio:
        seen.append(capsys.readouterr().err)
        return _Audio()

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "key")
    assert main(["tts", str(root), "--dry-run", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert [w["message"].startswith(warning) for w in document["warnings"]] == [True]
    assert seen == []
    assert main(["tts", str(root)]) == 0
    assert len(seen) == 2 and f"warning: {warning}" in seen[0] and warning not in seen[1]
    capsys.readouterr()
    assert main(["tts", str(root)]) == 0   # up to date
    assert warning not in capsys.readouterr().err
    assert main(["tts", str(root), "--force", "--beat", "intro_b2"]) == 0
    assert warning not in "".join(seen[2:]) + capsys.readouterr().err
