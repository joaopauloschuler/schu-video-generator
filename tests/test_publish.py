"""``vidgen publish``: the upload texts, YouTube's limits and the checklist; hand-written files stand
for the renders, nothing is rendered."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_json_output import documented, run_json
from test_outdated_video import config, write_recorded_join

from vidgen import publish
from vidgen.cli import main, validate_all
from vidgen.config import parse_config
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.publish import PublishResult, tags_length, write_publish
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.translation import source_hash
from vidgen.tts import beat_providers

MakeProject = Callable[..., Path]
TEXTS = {"a": "A", "b": "B", "c": "C"}
FULL = {
    "description": "About tides.\n", "links": [{"label": "Code", "url": "https://example.org/code"}, "https://example.org"],
    "hashtags": ["tides", "#physics"], "tags": ["moon", "ocean tides"], "credits": ["Music: Jane Doe"],
}
SOURCES = {
    "references": [{"label": "Book (placeholder)", "url": "https://example.org/book"}],
    "figure_credit": {"text": "Photo: Lab", "license": "CC BY 4.0", "url": "https://example.org/photo"},
}


def film(seconds: float = 12, **settings: Any) -> dict[str, Any]:
    """A config of three chapters of ``seconds`` each, the second with sources."""
    data = config(TEXTS, **settings)
    for scene in data["scenes"]:
        scene.update(duration=seconds, chapter=f"Part {scene['id']}")
    data["scenes"][1].update(SOURCES)
    return data


def statuses(result: PublishResult, name: str) -> list[str]:
    return [check.status for check in result.checks if check.name == name]


def message(result: PublishResult, name: str) -> str:
    return " | ".join(check.message for check in result.checks if check.name == name)


def write_join_with_chapters(project: Project, *titles: str) -> None:
    """The files of a finished final render whose chapters, 60 s each, are ``titles``."""
    write_recorded_join(project, "film")
    timings_file = project.render_dir(False) / "timings.json"
    timings = json.loads(timings_file.read_text(encoding="utf-8"))
    timings["chapters"] = [
        {"title": title, "number": None, "scene": "a", "start": 60.0 * i, "end": 60.0 * (i + 1), "index": i + 1, "count": len(titles), "card": False, "intro": False}
        for i, title in enumerate(titles)]
    timings_file.write_text(json.dumps(timings), encoding="utf-8")


# ----- the texts ---------------------------------------------------------------------------------


def test_the_blocks_of_the_description_in_order(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("vidgen.videogen.compose.credit_line", lambda _project: "Includes AI-generated footage.")
    monkeypatch.setattr(publish, "footage_line", lambda _project: "Includes AI-generated footage.")
    project = Project.load(make_project(film(publish=FULL, metadata={"title": "How\ntides work"})))
    write_join_with_chapters(project, "Moon", "Sun\nand Earth", "Sea")   # the film's own chapters, not the planned ones
    result = write_publish(project)
    assert result.path == project.output_dir / "out_publish.txt" and result.path.read_bytes().decode("utf-8") == """\
=== TITLE ===
How tides work

=== DESCRIPTION ===
About tides.

Code: https://example.org/code
https://example.org

0:00 Moon
1:00 Sun and Earth
2:00 Sea

Music: Jane Doe

References
[1] Book (placeholder) https://example.org/book

Figure credits
- Photo: Lab (CC BY 4.0) https://example.org/photo

Includes AI-generated footage.

#tides #physics

=== TAGS ===
moon, ocean tides
"""
    assert message(result, "disclosure").startswith("the film shows AI-generated pictures; ")


def test_without_a_publish_section(make_project: MakeProject) -> None:
    result = write_publish(Project.load(make_project(config(TEXTS))))
    assert result.path.read_text(encoding="utf-8") == "=== TITLE ===\nT\n"   # empty fields are left out
    assert (statuses(result, "description"), statuses(result, "tags"), statuses(result, "thumbnail")) == (["warning"], ["warning"], ["reminder"])
    assert statuses(result, "chapters") == [] and statuses(result, "disclosure") == ["reminder"]


@pytest.mark.parametrize(("settings", "seconds", "status", "is_listed"), [
    ({}, 12, ["warning"], True),   # planned times
    ({}, 5, ["warning"] * 3, False),   # YouTube ignores chapters under 10 s
    ({"chapters": {"youtube": False}}, 12, [], False),
])
def test_the_planned_chapters_before_a_render(
    make_project: MakeProject, settings: dict[str, Any], seconds: float, status: list[str], is_listed: bool
) -> None:
    result = write_publish(Project.load(make_project(film(seconds, **settings))))
    assert statuses(result, "chapters") == status and ("0:00 Part a\n0:12 Part b" in result.texts.description) == is_listed
    assert statuses(result, "video") == ["error"]


def test_no_references_when_citations_leave_them_out(make_project: MakeProject) -> None:
    result = write_publish(Project.load(make_project(film(citations={"description": False}, chapters={"youtube": False}))))
    assert result.texts.description == ""


def test_a_variant_overrides_and_translates_the_texts(make_project: MakeProject) -> None:
    pt = {"language": "pt", "translations": "pt.yaml", "publish": {"tags": ["lua"]}}
    root = make_project(config(TEXTS, publish={**FULL, "title": "Tides"}, thumbnail={"title": "T"}, variants={"pt": pt}))
    assert main(["translate-template", str(root), "--variant", "pt"]) == 0
    entries = yaml.safe_load((root / "pt.yaml").read_text(encoding="utf-8"))
    entries["entries"]["publish.title"]["text"] = "Marés"
    entries["entries"]["publish.description"]["text"] = "Sobre as marés."
    (root / "pt.yaml").write_text(yaml.safe_dump(entries, allow_unicode=True), encoding="utf-8")
    result = write_publish(Project.load(root, variant="pt"))
    assert (result.path.name, result.texts.title, result.texts.tags) == ("out_pt_publish.txt", "Marés", ["lua"])
    assert result.texts.description.startswith("Sobre as marés.\n\nCode: ")
    for name, command in (("video", "vidgen render"), ("thumbnail", "vidgen thumbnail")):
        assert command in message(result, name) and "--variant pt`" in message(result, name)


# ----- the config --------------------------------------------------------------------------------


@pytest.mark.parametrize(("section", "text"), [
    ({"hashtags": ["two words"]}, "'two words' has a space (a hashtag is one word)"),
    ({"hashtags": [None]}, "leave the # out"),   # - #tides in YAML
    ({"hashtags": ["#a#b"]}, "is not one hashtag"),
    ({"tags": ["Paris, France"]}, "'Paris, France' has a comma"),
    ({"tags": [" "]}, "this tag is empty"),
    ({"links": ["example.org"]}, "is not a web address"),
    ({"links": [{"label": "Code"}]}, "publish.links[0].url"),
])
def test_config_errors(section: dict[str, Any], text: str) -> None:
    with pytest.raises(VidgenError) as error:
        parse_config(config(TEXTS, publish=section))
    assert text in str(error.value)


def test_publish_is_no_input_of_a_render(make_project: MakeProject) -> None:
    before = scene_fingerprint(Project.load(make_project(config(TEXTS))), "a")
    assert scene_fingerprint(Project.load(make_project(config(TEXTS, publish=FULL))), "a") == before


def test_validate_does_not_call_an_emoji_undrawable(make_project: MakeProject) -> None:
    root = make_project(config(TEXTS, publish={"title": "Tides 🌊", "description": "🌊"}))
    problems, warnings = validate_all(Project.load(root))
    assert not problems and not [w for w in warnings if "publish" in str(w)]


# ----- the checks --------------------------------------------------------------------------------


@pytest.mark.parametrize(("section", "name", "limit"), [
    (lambda n: {"title": "é" * n}, "title", 100),
    (lambda n: {"description": "é" * n}, "description", 5000),
    (lambda n: {"tags": ["x" * 100, "two words" + "x" * (n - 112)]}, "tags", 500),   # 100 + a comma + 2 quotes + the rest
])
def test_each_limit(make_project: MakeProject, section: Callable[[int], dict[str, Any]], name: str, limit: int) -> None:
    fits = write_publish(Project.load(make_project(config(TEXTS, publish=section(limit)))))
    assert statuses(fits, name)[0] == "ok"
    over = write_publish(Project.load(make_project(config(TEXTS, publish=section(limit + 1)))))
    assert statuses(over, name)[0] == "error" and f"1 over YouTube's limit of {limit:,}" in message(over, name)
    assert over.failed and over.path.is_file()   # written all the same


def test_tags_are_counted_as_youtube_counts_them() -> None:
    assert [tags_length(tags) for tags in ([], ["moon"], ["moon", "sea"], ["ocean tides", "sea"])] == [0, 4, 8, 17]


def test_characters_youtube_refuses_and_too_many_hashtags(make_project: MakeProject) -> None:
    section = {"title": "a < b", "description": "Read https://example.org/x#part\nand <b>this</b>", "hashtags": [f"t{i}" for i in range(61)]}
    result = write_publish(Project.load(make_project(config(TEXTS, publish=section))))
    assert statuses(result, "title") == statuses(result, "description") == ["error"]
    assert "'and <b>this</b>'" in message(result, "description")
    assert statuses(result, "hashtags") == ["warning"] and message(result, "hashtags").startswith("61 ")   # not the URL's #part
    fewer = write_publish(Project.load(make_project(config(TEXTS, publish={**section, "hashtags": section["hashtags"][:60]}))))
    assert statuses(fewer, "hashtags") == []


def test_the_video_and_its_files(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(config(TEXTS, publish=FULL, thumbnail={"title": "T"}))
    project = Project.load(root)
    missing = write_publish(project)
    assert [statuses(missing, name) for name in ("video", "subtitles", "thumbnail")] == [["error"], ["warning"], ["warning"]]

    write_recorded_join(project, "film")
    project.srt_path().write_text("1\n00:00:00,000 --> 00:00:01,000\nA\n", encoding="utf-8")
    project.thumbnail_path().write_bytes(b"x" * 11)
    current = write_publish(project)
    assert [statuses(current, name) for name in ("video", "subtitles", "thumbnail")] == [["ok"]] * 3 and not current.failed
    project.srt_path().write_text("", encoding="utf-8")   # a film without beats
    silent = write_publish(project)
    assert statuses(silent, "subtitles") == ["warning"] and "subtitles: {file: assets/film.srt}" in message(silent, "subtitles") and not silent.failed

    monkeypatch.setattr(publish, "MAX_THUMBNAIL_BYTES", 10)
    assert statuses(write_publish(project), "thumbnail") == ["error"]
    project.thumbnail_path(suffix=".jpg").write_bytes(b"x" * 10)   # the JPEG is the one to upload
    assert statuses(write_publish(project), "thumbnail") == ["ok"]

    edited = Project.load(make_project(config({**TEXTS, "b": "New"}, publish=FULL, thumbnail={"title": "T"})))
    outdated = write_publish(edited)
    assert statuses(outdated, "video") == ["warning"] and "is out of date" in message(outdated, "video") and not outdated.failed

    (project.render_dir(False) / "timings.json").unlink()   # build/ was deleted
    assert statuses(write_publish(project), "video") == ["warning"]


def test_a_film_joined_in_another_folder(make_project: MakeProject, tmp_path: Path) -> None:
    root = make_project(config(TEXTS))
    elsewhere = Project.load(root, output_dir=tmp_path / "films")
    write_recorded_join(elsewhere, "film")
    elsewhere.srt_path().write_text("1\n00:00:00,000 --> 00:00:01,000\nA\n", encoding="utf-8")
    result = write_publish(Project.load(root))
    assert statuses(result, "video") == ["warning"] and statuses(result, "subtitles") == ["ok"]
    assert result.path.parent == root / "output"
    other = write_publish(Project.load(root, output_dir=tmp_path / "empty"))
    assert statuses(other, "video") == ["error"] and "does not exist" in message(other, "video")


def write_voiced_join(project: Project, sources: str, **timings: Any) -> None:
    """The files of a final render whose beats took their lengths from ``sources``, a letter each:
    ``a`` audio, ``e`` estimate, and by an older vidgen, which recorded none, ``w`` as long as the word-count
    estimate and ``?`` of another length."""
    write_recorded_join(project, "film")
    timings_file = project.render_dir(False) / "timings.json"
    joined = json.loads(timings_file.read_text(encoding="utf-8")) | timings
    known = {"a": {"source": "audio"}, "e": {"source": "estimate"}, "?": {}, "w": {"end": 2 / project.config.narration.words_per_second}}
    joined["scenes"][0]["beats"] = [
        {"id": beat.id, "start": 0.0, "end": 0.1, "text": beat.text, **known[letter]} for (_, beat), letter in zip(project.beats(), sources, strict=True)]
    timings_file.write_text(json.dumps(joined), encoding="utf-8")


def write_recordings(project: Project, states: str) -> None:
    """An MP3 for each beat, by letter: ``k`` up to date, ``x`` outdated, ``o`` the owner's own,
    ``s`` the owner's saved over vidgen's, ``-`` none."""
    project.audio_dir.mkdir()
    for (_, beat), state in zip(project.beats(), states, strict=True):
        if state != "-":
            (project.audio_dir / f"{beat.id}.mp3").write_bytes(b"mp3")
        if state in "kxs":
            key = "0" * 40 if state == "x" else beat_providers(project)[beat.id].cache_key(beat.text)
            (project.audio_dir / f"{beat.id}.hash").write_text(key, encoding="utf-8")
        if state == "s":
            (project.audio_dir / ".written.json").write_text(json.dumps({key: ["the sha1 of vidgen's MP3"]}), encoding="utf-8")


OR_MEANT = ", or set publish.no_voice: true if that is meant"
BOTH = "run `vidgen tts`, then `vidgen render`"


@pytest.mark.parametrize(("sources", "recordings", "timings", "no_voice", "expected"), [
    ("aa", "kk", {}, False, ("ok", "2 beats")),
    ("aa", "ko", {}, False, ("ok", "2 beats")),   # the owner's own recording is never old
    ("aa", "ks", {}, False, ("warning", "a_b2: audio/a_b2.mp3 is not the file vidgen wrote, so it counts as your recording")),
    ("ee", "--", {}, False, ("error", f"no voice in out.mp4 for a_b1, a_b2; {BOTH}{OR_MEANT}")),
    ("ae", "k-", {}, False, ("error", f"no voice in out.mp4 for a_b2; {BOTH}{OR_MEANT}")),
    ("ae", "o-", {}, False, ("error", f"no voice in out.mp4 for a_b2; run `vidgen tts`, then `vidgen render`{OR_MEANT}")),
    ("ee", "kk", {}, False, ("error", f"no voice in out.mp4 for a_b1, a_b2; run `vidgen render`{OR_MEANT}")),   # voiced after the render
    ("e" * 10, "-" * 10, {}, False, ("error", "no voice in out.mp4 for a_b1, a_b2, a_b3, a_b4, a_b5, a_b6, a_b7, a_b8 and 2 more; ")),
    ("aa", "kk", {"audio": False}, False, ("error", f"out.mp4 was rendered with --no-audio; run `vidgen render`{OR_MEANT}")),
    ("", "", {"audio": False}, False, ("warning", f"out.mp4 was rendered with --no-audio; run `vidgen render`{OR_MEANT}")),
    ("aa", "kk", {"audio": False}, True, ("ok", "none, as publish.no_voice says; out.mp4 was rendered with --no-audio")),
    ("ee", "--", {}, True, ("ok", "none, as publish.no_voice says")),
    ("ae", "k-", {}, True, ("ok", "1 of 2 beats, as publish.no_voice says")),
    ("aa", "kx", {}, False, ("warning", f"the recording of a_b2 is of an older text or voice; {BOTH}")),
    ("??", "-k", {}, False, ("warning", f"no recording of a_b1, and out.mp4 does not say whether it has the voice; to be sure, {BOTH}")),
    ("??", "kk", {}, False, ("ok", "2 beats")),
    ("w?", "kk", {}, False, ("error", f"no voice in out.mp4 for a_b1; run `vidgen render`{OR_MEANT}")),
    ("ww", "--", {}, False, ("error", f"no voice in out.mp4 for a_b1, a_b2; {BOTH}{OR_MEANT}")),
    ("", "", {}, False, None),
])
def test_the_voice_of_the_film(
    make_project: MakeProject, monkeypatch: pytest.MonkeyPatch, sources: str, recordings: str, timings: dict[str, Any], no_voice: bool,
    expected: tuple[str, str] | None,
) -> None:
    beats = {"beats": [{"text": f"Line {i}"} for i in range(len(sources))]} if sources else {"duration": 1}
    scene = {"id": "a", "type": "text_card", "params": {"text": "A"}, **beats}
    root = make_project(config({}, scenes=[scene], publish={"no_voice": no_voice}))
    monkeypatch.chdir(root)   # the commands name no project from here
    project = Project.load(root)
    assert statuses(write_publish(project), "voice") == []   # not rendered yet
    write_recordings(project, recordings)
    write_voiced_join(project, sources, **timings)
    result = write_publish(project)
    if expected is None:
        assert statuses(result, "voice") == []
        return
    assert statuses(result, "voice") == [expected[0]] and message(result, "voice").startswith(expected[1])
    assert result.failed == (expected[0] == "error")


@pytest.mark.parametrize(("sources", "recordings", "steps"), [
    ("ee", "-k", "run `vidgen narration import audio/a_b1.wav`, then `vidgen render`"),
    ("ee", "--", "run `vidgen narration import audio/a_b1.wav`, then `vidgen tts`, then `vidgen render`"),
])
def test_a_recording_that_is_not_imported(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch, sources: str, recordings: str, steps: str) -> None:
    root = make_project(config({}, scenes=[{"id": "a", "type": "text_card", "params": {"text": "A"}, "beats": [{"text": "One"}, {"text": "Two"}]}]))
    monkeypatch.chdir(root)
    project = Project.load(root)
    write_recordings(project, recordings)
    (project.audio_dir / "a_b1.wav").write_bytes(b"wav")
    write_voiced_join(project, sources)
    result = write_publish(project)
    assert statuses(result, "voice") == ["error", "warning"] and steps + OR_MEANT in message(result, "voice")
    assert "audio/a_b1.wav is not imported, so the video does not use it" in message(result, "voice")


def test_a_variant_whose_recording_the_base_config_has_to_import(make_project: MakeProject, monkeypatch: pytest.MonkeyPatch) -> None:
    scene = {"id": "a", "type": "text_card", "params": {"text": "A"}}
    data = config({}, scenes=[scene | {"beats": [{"text": "One"}, {"text": "Two"}]}])
    root = make_project(data | {"variants": {"pt": {"scenes": [scene | {"beats": [{"text": "One"}, {"text": "Dois"}]}]}}})
    monkeypatch.chdir(root)
    project = Project.load(root, variant="pt")
    write_recordings(Project.load(root), "--")
    write_recordings(project, "-k")
    (root / "audio" / "a_b1.wav").write_bytes(b"wav")
    write_voiced_join(project, "ea")
    steps = "run `vidgen narration import audio/a_b1.wav`, then `vidgen tts --variant pt`, then `vidgen render --variant pt`"
    assert steps in message(write_publish(project), "voice")


# ----- the language of a variant -----------------------------------------------------------------

TIDES = {"title": "Tides", "scenes.a.params.text": "Sea", "scenes.a.beats.a_b1.text": "The moon pulls 2 seas.", "scenes.a.beats.a_b2.text": "The sea rises twice."}
MARES = dict(zip(TIDES, ("Marés", "Mar", "A lua puxa 2 mares.", "O mar sobe duas vezes.")))


def translated(make_project: MakeProject, texts: dict[str, str], was: dict[str, str] | None = None, **settings: Any) -> PublishResult:
    """The result for the variant ``pt`` whose file has ``texts``, made from ``TIDES`` or, by key, from the text in ``was``."""
    _, card, *beats = TIDES.values()
    scene = {"id": "a", "type": "text_card", "params": {"text": card}, "beats": [{"text": text} for text in beats]}
    pt = {"language": "pt-BR", "translations": "pt.yaml"}
    root = make_project(config({}, **{"title": TIDES["title"], "scenes": [scene], "variants": {"pt": pt}, **settings}))
    sources = TIDES | (was or {})
    entries = {key: {"source": sources[key], "hash": source_hash(sources[key]), "text": text} for key, text in texts.items()}
    (root / "pt.yaml").write_text(yaml.safe_dump({"language": "pt-BR", "entries": entries}, allow_unicode=True), encoding="utf-8")
    return write_publish(Project.load(root, variant="pt"))


@pytest.mark.parametrize(("texts", "was", "status", "said"), [
    (MARES, {}, "ok", ["all 4 texts are translated"]),
    (MARES | {"title": "Tides"}, {}, "ok", ["all 4 texts"]),   # a translation equal to its source
    ({key: MARES[key] for key in list(MARES)[:3]}, {}, "error", ["1 of 2 beats still have the source text (en)", "pt-BR: a_b2; ", "a translation equal to its source"]),
    (MARES, {"scenes.a.beats.a_b2.text": "Nothing like it at all."}, "error", ["pt-BR: a_b2; "]),   # stale
    (MARES, {"scenes.a.beats.a_b1.text": "The moon pulls 3 seas."}, "error", ["other numbers", ": scenes.a.beats.a_b1.text; "]),
    (MARES, {"scenes.a.beats.a_b2.text": "The sea rises twise."}, "warning", ["changed a little", ": scenes.a.beats.a_b2.text; "]),
    ({key: MARES[key] for key in list(MARES)[2:]}, {}, "warning", ["2 of 4 texts are still in the source language (en): title, scenes.a.params.text; "]),
])
def test_the_translation_of_a_variant(
    make_project: MakeProject, texts: dict[str, str], was: dict[str, str], status: str, said: list[str]
) -> None:
    result = translated(make_project, texts, was)
    assert statuses(result, "translation") == [status]
    shown = message(result, "translation")
    assert all(part in shown for part in said), shown
    for command in ("vidgen tts", "vidgen render"):
        assert (command in shown) == (status == "error")


def test_the_translation_of_a_film_without_a_voice_names_no_tts(make_project: MakeProject) -> None:
    shown = message(translated(make_project, {}, publish={"no_voice": True}), "translation")
    assert "after translating, run `vidgen render" in shown and "vidgen tts" not in shown


def test_texts_a_variant_writes_itself_are_translated(make_project: MakeProject) -> None:
    scenes = [{"id": "a", "type": "text_card", "params": {"text": "Mar"}, "beats": [{"text": "O mar."}]}]
    pt = {"language": "pt", "title": "Marés ${year}", "scenes": scenes}
    result = translated(make_project, {}, vars={"year": 2026}, title="Tides ${year}", variants={"pt": pt})
    assert (statuses(result, "translation"), message(result, "translation")) == (["ok"], "all 3 texts are translated")
    pt = {"language": "pt", "vars": {"year": 2027}, "scenes": scenes}   # the source text with the variant's value
    result = translated(make_project, {}, vars={"year": 2026}, title="Tides ${year}", variants={"pt": pt})
    assert statuses(result, "translation") == ["warning"] and ": title; " in message(result, "translation")


def test_source_texts_in_scenes_of_the_variants_own_are_found(make_project: MakeProject) -> None:
    for scene_id, text in (("a", "The sea rises twice."), ("b", "The moon pulls 2 seas.")):   # other beat ids than in the base config
        scenes = [{"id": scene_id, "type": "text_card", "params": {"text": "Mar"}, "beats": [{"text": text}]}]
        result = translated(make_project, {}, variants={"pt": {"language": "pt", "title": "Marés", "scenes": scenes}})
        assert statuses(result, "translation") == ["error"] and f"1 of 1 beats still have the source text (en) although this variant is in pt: {scene_id}_b1" in message(result, "translation")


def test_values_of_the_variant_translate_a_text_of_variables(make_project: MakeProject) -> None:
    scenes = [{"id": "a", "type": "text_card", "params": {"text": "${city}, ${season}"}, "beats": [{"text": "${line}"}]}]
    base = {"title": "Yoga", "vars": {"city": "Rome", "season": "Spring", "line": "Come and see."}, "scenes": scenes}
    pt = {"language": "pt", "title": "Ioga"}
    result = translated(make_project, {}, **base, variants={"pt": {**pt, "vars": {"city": "Roma", "season": "Primavera", "line": "Venha ver."}}})
    assert statuses(result, "translation") == ["ok"]
    assert statuses(translated(make_project, {}, **base, variants={"pt": pt}), "translation") == ["error", "warning"]


def test_a_beat_text_of_the_variant_replaces_its_translation(make_project: MakeProject) -> None:
    cut = {"scenes": ["a"], "beats": {"a_b1": {"text": "Marés em um minuto."}}}
    result = translated(make_project, MARES, variants={"pt": {"language": "pt-BR", "translations": "pt.yaml", "cut": cut}})
    assert statuses(result, "translation") == ["ok"]


def test_a_source_text_that_the_base_config_translates_is_found(make_project: MakeProject) -> None:
    spanish = {"language": "es", "translations": "es.yaml"}   # a file that is not written yet
    result = translated(make_project, MARES, language="pt", translations="pt.yaml", variants={"pt": spanish})
    assert statuses(result, "translation") == ["error", "warning"]
    assert "2 of 2 beats" in message(result, "translation") and "2 of 4 texts" in message(result, "translation")


def test_no_translation_line_in_the_source_language(make_project: MakeProject) -> None:
    root = make_project(config(TEXTS, language="en", variants={"gb": {"language": "en-GB"}, "wide": {"format": {"width": 1280, "height": 720}}}))
    for variant in (None, "gb", "wide"):
        assert statuses(write_publish(Project.load(root, variant=variant)), "translation") == [], variant


# ----- the warnings of the scenes -----------------------------------------------------------------


def test_the_warnings_of_the_films_scenes_are_listed(make_project: MakeProject) -> None:
    project = Project.load(make_project(film()))
    write_recorded_join(project, "film")
    assert statuses(write_publish(project), "scenes") == []
    timings_file = project.render_dir(False) / "timings.json"
    timings = json.loads(timings_file.read_text(encoding="utf-8"))
    timings["scenes"][0]["warnings"] = ["scene 'a': the page asked for x.png"]
    timings["scenes"][1]["warnings"] = "damaged"
    timings["scenes"][2]["warnings"] = ["press: too many keys", "captions: too long"]
    timings_file.write_text(json.dumps(timings), encoding="utf-8")
    result = write_publish(project)
    assert statuses(result, "scenes") == ["warning"] * 3 and result.failed == write_publish(project).failed
    assert message(result, "scenes") == "scene 'a': the page asked for x.png | scene 'c': press: too many keys | scene 'c': captions: too long"


# ----- the command -------------------------------------------------------------------------------


def test_the_command(make_project: MakeProject, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(config(TEXTS, publish=FULL))
    code, doc, _ = run_json(["publish", str(root), "--json"], capsys)
    assert code == 1 and doc["error"]["message"].startswith("not ready to upload: video: no final render out.mp4")
    assert Path(doc["file"]).is_file() and doc["title"] == "T" and doc["tags"] == FULL["tags"]
    assert {"name": "tags", "status": "ok", "message": "18 of 500 characters"} in doc["checks"]
    documented(*doc, *doc["checks"][0])

    write_recorded_join(Project.load(root), "film")
    assert main(["publish", str(root)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("publish: ") and "\nok        video: out.mp4 (0:03)\n" in printed


def test_audio_only_is_refused(make_project: MakeProject) -> None:
    with pytest.raises(VidgenError, match="this project renders only sound"):
        write_publish(Project.load(make_project(config(TEXTS, audio_only=True))))


def test_a_file_the_config_names_is_not_replaced(make_project: MakeProject) -> None:
    root = make_project(config(TEXTS, output_dir=".", pronunciation_file="out_publish.txt"))
    source = root / "out_publish.txt"
    source.write_text("{}", encoding="utf-8")
    with pytest.raises(VidgenError, match="out_publish.txt is a file this project uses"):
        write_publish(Project.load(root))
    assert source.read_text(encoding="utf-8") == "{}"
