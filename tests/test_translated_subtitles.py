"""``vidgen subtitles``: a variant's translated subtitles for the base video (no render)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import minimal_config
from test_json_output import documented, run_json

from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.speech import beat_word_times, write_alignment
from vidgen.subtitles import write_subtitles
from vidgen.translated_subtitles import SubtitlesResult, translated_video, write_translated_subtitles

#: Beat id -> (start, end) in the video; the second scene overlaps the end of the first, as after
#: a crossfade.
TIMES = {"intro_b1": (1.25, 3.0), "intro_b2": (3.5, 5.0), "custom": (5.4, 9.0)}
PT = {"intro_b1": "Olá <a todos> & bem-vindos.", "intro_b2": "Segunda fala.", "custom": "Um, dois, três, quatro, " * 6 + "fim."}


def config(**overrides: Any) -> dict[str, Any]:
    data = minimal_config(output="out", language="en", variants={"pt": {"language": "pt-br", "translations": "pt.yaml"}})
    return {**data, **overrides}


def write_translations(root: Path, texts: dict[str, Any]) -> None:
    scenes = {"intro_b1": "intro", "intro_b2": "intro", "custom": "main"}
    entries = {f"scenes.{scenes[b]}.beats.{b}.text": t for b, t in texts.items()}
    (root / "pt.yaml").write_text(yaml.safe_dump({"version": 1, "entries": entries}, allow_unicode=True), encoding="utf-8")


@pytest.fixture
def rendered(make_project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Write a project with hand-written timings standing for its rendered video."""

    def make(data: dict[str, Any] | None = None, texts: dict[str, Any] | None = None) -> Path:
        root = make_project(config() if data is None else data)
        write_translations(root, PT if texts is None else texts)
        source_texts = {"intro_b1": "Hello there.", "intro_b2": "Second beat.", "custom": "One two three four."}
        beats = [{"id": b, "start": s, "end": e, "text": source_texts[b]} for b, (s, e) in TIMES.items()]
        timings = {
            "language": "en", "duration": 9.5,
            "scenes": [
                {"id": "intro", "start": 1.0, "duration": 4.5, "beats": beats[:2]},
                {"id": "main", "start": 5.2, "duration": 4.3, "beats": beats[2:]},
            ],
        }
        monkeypatch.setattr(
            "vidgen.translated_subtitles.source_video", lambda project, preview: (project.output_path(preview), json.loads(json.dumps(timings)))
        )
        (root / "output").mkdir()
        return root

    return make


def subtitles(root: Path, variant: str = "pt", preview: bool = False) -> SubtitlesResult:
    return write_translated_subtitles(Project.load(root), Project.load(root, variant=variant), preview)


def test_the_files_go_beside_the_video_they_are_for(rendered: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = rendered()
    from vidgen import translated_subtitles

    find = translated_subtitles.source_video
    film = tmp_path / "deliver" / "film.mp4"   # where the last render wrote it
    monkeypatch.setattr(translated_subtitles, "source_video", lambda project, preview: (film, find(project, preview)[1]))
    result = subtitles(root)
    assert (result.srt, result.vtt) == (film.with_name("film.pt-BR.srt"), film.with_name("film.pt-BR.vtt"))
    assert result.srt.is_file() and result.vtt.is_file() and list((root / "output").iterdir()) == []


def spans(srt: Path) -> list[tuple[float, float]]:
    def seconds(stamp: str) -> float:
        hours, minutes, rest = stamp.replace(",", ".").split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(rest)

    lines = [line.split(" --> ") for line in srt.read_text(encoding="utf-8").splitlines() if " --> " in line]
    return [(seconds(a), seconds(b)) for a, b in lines]


def test_cues_stay_in_the_base_beats_and_other_files_are_untouched(rendered: Callable[..., Path], caplog: pytest.LogCaptureFixture) -> None:
    root = rendered()
    dubbed = root / "output" / "out_pt.srt"
    dubbed.write_bytes(b"the dubbed variant's own\r\n")
    result = subtitles(root)
    assert result.srt == root / "output" / "out.pt-BR.srt" and result.vtt == root / "output" / "out.pt-BR.vtt"
    assert sorted(p.name for p in (root / "output").iterdir()) == ["out.pt-BR.srt", "out.pt-BR.vtt", "out_pt.srt"]
    assert dubbed.read_bytes() == b"the dubbed variant's own\r\n"
    times = spans(result.srt)
    assert len(times) == result.cues > len(TIMES)   # the long beat is cut into several cues
    assert times[:2] == [TIMES["intro_b1"], TIMES["intro_b2"]]
    assert times[2][0] == 5.4 and times[-1][1] == 9.0 and all(a[1] <= b[0] for a, b in zip(times, times[1:]))
    assert "Olá <\u2060a todos> & bem-vindos." in result.srt.read_text(encoding="utf-8")
    vtt = result.vtt.read_text(encoding="utf-8")
    assert vtt.startswith("WEBVTT\n") and "Olá &lt;a todos&gt; &amp; bem-vindos." in vtt
    assert not (result.untranslated or result.stale or result.outdated or caplog.records)
    assert subtitles(root, preview=True).srt.name == "out_preview.pt-BR.srt"


def test_the_source_narration_does_not_time_the_words(rendered: Callable[..., Path]) -> None:
    root = rendered()
    before = subtitles(root).srt.read_bytes()
    text = Project.load(root, variant="pt").beat("custom").text   # an alignment that says every word at the very end
    alignment = {"characters": list(text), "character_start_times_seconds": [3.5] * len(text), "character_end_times_seconds": [3.6] * len(text)}
    (root / "audio").mkdir()
    (root / "audio" / "custom.mp3").write_bytes(b"sound")
    write_alignment(root / "audio", "custom", text, b"sound", alignment)
    assert beat_word_times(root / "audio", "custom", text, *TIMES["custom"])[0].start == pytest.approx(8.9)
    assert subtitles(root).srt.read_bytes() == before


def test_a_line_ends_with_its_speech_when_the_next_one_starts_in_its_silent_tail(
    rendered: Callable[..., Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(TIMES, "intro_b2", (2.5, 5.0))
    root = rendered()
    audio = Project.load(root).audio_dir
    audio.mkdir(parents=True, exist_ok=True)
    (audio / "intro_b1.mp3").write_bytes(b"")
    monkeypatch.setattr("vidgen.speech.speech_bounds", lambda path: (0.0, 1.25))
    assert spans(subtitles(root).srt)[:2] == [(1.25, 2.5), (2.5, 5.0)]


def test_an_interrupted_line_ends_at_the_cut(rendered: Callable[..., Path]) -> None:
    data = config(narration={"words_per_second": 0.25})   # "Hello there." would last 8 s; it is cut after 1.75 s
    data["scenes"][0]["beats"][1] = {"text": "Second beat.", "interrupt": True}
    long = "Um, dois, três, quatro, " * 6 + "fim."
    root = rendered(data, {**PT, "intro_b1": long})
    srt = subtitles(root).srt
    assert spans(srt)[:2] == [TIMES["intro_b1"], TIMES["intro_b2"]]
    assert srt.read_text(encoding="utf-8").count("fim.") == 1   # only the other beat's


def test_speaker_names_are_the_variants(rendered: Callable[..., Path]) -> None:
    data = config(voices={"doc": {"voice_id": "x", "label": "Doctor"}}, subtitles={"speakers": "name"})
    data["scenes"][1]["voice"] = "doc"
    data["variants"]["pt"]["voices"] = {"doc": {"label": "Doutora"}}
    text = subtitles(rendered(data)).srt.read_text(encoding="utf-8")
    assert "Doutora: Um, dois" in text and "Doctor" not in text


@pytest.mark.parametrize(
    ("variant", "message"),
    [
        ({"translations": "pt.yaml"}, "variant 'pt' has no language of its own; set language: in it"),
        ({"language": "EN"}, "has no language of its own"),
        ({"language": "pt", "translations": "none.yaml"}, "none.yaml of variant 'pt' does not exist; `vidgen translate-template --variant pt`"),
        ({"language": "pt"}, "variant 'pt' translates no beat"),
        (
            {"language": "pt", "scenes": [{"id": "main", "type": "text_card", "params": {"text": "x"}, "beats": [{"id": "new", "text": "Oi."}]}]},
            r"missing: intro, intro.intro_b1, .*main.custom; extra: main.new\).*`vidgen render --variant pt`",
        ),
    ],
)
def test_refusals_write_nothing(rendered: Callable[..., Path], variant: dict[str, Any], message: str, monkeypatch: pytest.MonkeyPatch) -> None:
    root = rendered(config(variants={"pt": variant}))
    monkeypatch.chdir(root)   # the commands named need no project argument
    with pytest.raises(VidgenError, match=message):
        subtitles(root)
    assert not list((root / "output").iterdir())


def test_a_base_with_other_beats_than_the_video_must_be_rendered_again(rendered: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    data = config()
    data["scenes"][1]["beats"].append({"id": "added", "text": "New."})
    root = rendered(data)
    monkeypatch.chdir(root)
    with pytest.raises(VidgenError, match=r"out_preview.mp4 .*missing: main.added.*`vidgen render --preview` again .*never narrates"):
        subtitles(root, preview=True)
    data["scenes"] = config()["scenes"][::-1]
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(VidgenError, match="another order"):
        subtitles(root)


def test_beats_in_the_source_text_and_edited_beats_are_warned_about(rendered: Callable[..., Path], caplog: pytest.LogCaptureFixture) -> None:
    data = config()
    data["scenes"][1]["beats"][0]["text"] = "One two three four five."
    root = rendered(data, {"intro_b1": "Olá.", "custom": {"source": "One two three four.", "text": "Um dois três quatro."}})
    result = subtitles(root)
    assert (result.untranslated, result.stale, result.outdated) == (["intro_b2"], [], ["custom"])
    messages = [r.getMessage() for r in caplog.records]
    assert messages == [
        "1 beat(s) are not translated and show the source text: intro_b2",
        'translations (pt.yaml): scenes.main.beats.custom.text keeps its translation, but its source changed: "…four." -> "…four five."; '
        "check it, run `vidgen translate-template --variant pt`, then delete its `stale: true`",
        "the video still says the old text of custom; render it again",
    ]
    srt = result.srt.read_text(encoding="utf-8")
    assert "Second beat." in srt and "Um dois três quatro." in srt
    data["scenes"][1]["beats"][0]["text"] = "Something else entirely."
    caplog.clear()
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    assert subtitles(root).stale == ["custom"]
    assert "1 beat(s) show the source text because it changed since they were translated (stale): custom" in caplog.messages


def test_texts_written_in_the_variant_need_no_translation_file(rendered: Callable[..., Path]) -> None:
    scenes = config()["scenes"]
    scenes[0]["beats"][0]["text"] = "Olá."
    result = subtitles(rendered(config(variants={"pt": {"language": "pt", "scenes": scenes}})))
    assert result.untranslated == ["intro_b2", "custom"]


def test_a_translation_equal_to_the_source_counts_as_translated(rendered: Callable[..., Path]) -> None:
    assert subtitles(rendered(texts={**PT, "intro_b2": "Second beat."})).untranslated == []


def test_command_and_json_document(rendered: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    root = rendered(texts={"intro_b1": "Olá.", "custom": "Um dois."})
    code, doc, _ = run_json(["subtitles", str(root), "--variant", "pt", "--json"], capsys)
    assert code == 0 and doc["command"] == "subtitles" and doc["variant"] == "pt" and doc["preview"] is False
    assert Path(doc["srt"]).name == "out.pt-BR.srt" and Path(doc["vtt"]).name == "out.pt-BR.vtt" and Path(doc["source"]).name == "out.mp4"
    assert (doc["language"], doc["cues"], doc["untranslated"], doc["stale"], doc["outdated"]) == ("pt-BR", 3, ["intro_b2"], [], [])
    assert "intro_b2" in doc["warnings"][0]["message"]
    documented(*doc)
    assert main(["subtitles", str(root), "--variant", "pt"]) == 0
    assert "subtitles [pt-BR]: 3 cues for out.mp4" in capsys.readouterr().out


def test_a_beat_without_letters_is_no_translation(rendered: Callable[..., Path]) -> None:
    data = config()
    data["scenes"][0]["beats"][1]["text"] = "2024."
    root = rendered(data, {})
    with pytest.raises(VidgenError, match="translates no beat"):
        subtitles(root)
    write_translations(root, {"intro_b1": PT["intro_b1"]})
    assert subtitles(root).untranslated == ["custom"]


@pytest.mark.parametrize("named_in", ["the base", "the variant"])
def test_a_named_lyrics_file_is_not_replaced(rendered: Callable[..., Path], named_in: str) -> None:
    lyrics = {"overlays": [{"type": "lyrics", "file": "output/out.pt-BR.vtt"}]}
    data = config(**lyrics) if named_in == "the base" else config()
    data["variants"]["pt"].update(lyrics if named_in == "the variant" else {"overlays": []})
    root = rendered(data)
    named = root / "output" / "out.pt-BR.vtt"
    named.write_text("mine", encoding="utf-8")
    with pytest.raises(VidgenError, match="out.pt-BR.vtt is a file this project uses"):
        subtitles(root)
    assert named.read_text(encoding="utf-8") == "mine" and not named.with_suffix(".srt").exists()


def test_the_sounds_of_the_video_get_the_variants_names(rendered: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    from vidgen import translated_subtitles

    data = config(subtitles={"sounds": True})
    data["variants"]["pt"]["subtitles"] = {"sound_names": {"thunder": "trovão"}}
    root = rendered(data)
    find = translated_subtitles.source_video

    def with_effects(project: Project, preview: bool) -> tuple[Path, dict[str, Any]]:
        video, timings = find(project, preview)
        timings["scenes"][0]["sfx"] = [{"sound": "thunder", "time": 0.1}, {"sound": "knock", "time": 3.1}]
        return video, {**timings, "audio": True}

    monkeypatch.setattr(translated_subtitles, "source_video", with_effects)
    result = subtitles(root)
    srt = result.srt.read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:00,100 --> 00:00:01,250\n[trovão]\n\n2\n00:00:01,250 --> 00:00:03,000\nOlá") and srt.count("[") == 1
    assert "[trovão]" in result.vtt.read_text(encoding="utf-8")
    assert any("do not describe knock" in message for message in caplog.messages)


def test_a_variants_own_file_is_added_and_the_bases_is_not(rendered: Callable[..., Path], caplog: pytest.LogCaptureFixture) -> None:
    data = config(subtitles={"file": "film.srt"})
    root = rendered(data)
    write_subtitles(root / "film.srt", [{"at": 0.2, "text": "[thump]", "end": 0.8}])
    assert "[thump]" not in subtitles(root).srt.read_text(encoding="utf-8")
    data["variants"]["pt"]["subtitles"] = {"file": "film.pt.srt"}
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    write_subtitles(root / "film.pt.srt", [{"at": 0.2, "text": "[baque]", "end": 0.8}])
    result = subtitles(root)
    assert result.srt.read_text(encoding="utf-8").startswith("1\n00:00:00,200 --> 00:00:00,800\n[baque]\n\n2\n00:00:01,250") and not caplog.records


def test_a_variant_may_bring_only_a_file(rendered: Callable[..., Path], caplog: pytest.LogCaptureFixture) -> None:
    root = rendered(config(variants={"pt": {"language": "pt", "subtitles": {"file": "film.pt.srt"}}}))
    write_subtitles(root / "film.pt.srt", [{"at": 1, "text": "Olá.", "end": 2}])
    result = subtitles(root)
    assert result.srt.read_text(encoding="utf-8") == "1\n00:00:01,000 --> 00:00:02,000\nOlá.\n" and result.cues == 1
    assert result.untranslated == ["intro_b1", "intro_b2", "custom"]
    assert caplog.messages == ["no beat is translated, so the subtitles are only those of subtitles.file, without intro_b1, intro_b2, custom"]
    with pytest.raises(VidgenError, match="translates no beat"):   # a dub track needs beats
        translated_video(Project.load(root), Project.load(root, variant="pt"), False)
