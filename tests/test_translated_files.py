"""The translated subtitles and dub tracks of a film that is joined again: unedited subtitles are written
again, everything else is only named. No render: each film is a text file with hand-written timings."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from test_render_steps import Workers, workers  # noqa: F401 - a fixture
from test_translated_subtitles import PT, config, write_translations

from vidgen.cli import log_validate_warnings, main
from vidgen.project import Project
from vidgen.publish import write_publish
from vidgen.render import pipeline
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.subtitles import write_subtitles
from vidgen.translated_files import RECORDS_FILE, _read_records, follow_film, record_dub_track
from vidgen.translated_subtitles import write_translated_subtitles

Make = Callable[..., Path]
SOUND = {"music": "m1", "ambience": "a1", "sound effects": "s1", "audio settings": "l1"}
SRT, VTT, DUB = "out.pt-BR.srt", "out.pt-BR.vtt", "out.pt-BR.m4a"
EARLIER = "and has the times of an earlier film; correct its times by hand, or run vidgen subtitles --variant pt (it replaces your edits)"


def film_timings(later: float = 0.0, **keys: Any) -> dict[str, Any]:
    """The timings of the film, whose second scene starts ``later`` than in the first film."""
    intro = [{"id": "intro_b1", "start": 1.25, "end": 3.0, "text": "Hello there."}, {"id": "intro_b2", "start": 3.5, "end": 5.0, "text": "Second beat."}]
    custom = [{"id": "custom", "start": 5.4 + later, "end": 9.0 + later, "text": "One two three four."}]
    scenes = [
        {"id": "intro", "start": 1.0, "duration": 4.5, "beats": intro}, {"id": "main", "start": 5.2 + later, "duration": 4.3, "beats": custom},
    ]
    return {"language": "en", "duration": 9.5 + later, "audio": True, "join_inputs": SOUND, "scenes": scenes, **keys}


def join(root: Path, later: float = 0.0, preview: bool = False, output_dir: Path | None = None, **keys: Any) -> tuple[Path, dict[str, Any]]:
    """Join the film again, as ``vidgen render`` does after the scenes are drawn."""
    project = Project.load(root, output_dir=output_dir)
    video, timings = project.output_path(preview), film_timings(later, **keys)
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_text(f"film {later}", encoding="utf-8")
    pipeline._record_join(project, preview, video, timings)
    follow_film(project, preview, video, timings)
    return video, timings


@pytest.fixture
def film(make_project: Make, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project with a joined film and its translated subtitles, in the current folder."""
    root = make_project(config())
    write_translations(root, PT)
    monkeypatch.setattr("vidgen.export.ff.probe", lambda video: SimpleNamespace(duration=9.5 + float(video.read_text(encoding="utf-8").split()[1])))
    monkeypatch.chdir(root)
    join(root)
    subtitles(root)
    return root


def subtitles(root: Path, **options: Any) -> None:
    preview = options.pop("preview", False)
    write_translated_subtitles(Project.load(root, **options), Project.load(root, variant="pt"), preview)


def dub(root: Path, joined: tuple[Path, dict[str, Any]], max_speed: float = 1.2, audio_format: str = "m4a") -> None:
    """The files a run of ``vidgen dub-track`` leaves."""
    file = joined[0].with_name(f"{joined[0].stem}.pt-BR.{audio_format}")
    file.write_bytes(b"sound")
    record_dub_track(Project.load(root), False, joined, "pt", file, max_speed, audio_format)


def edit(path: Path) -> bytes:
    path.write_bytes(path.read_bytes().replace("Olá".encode(), b"Oi"))
    return path.read_bytes()


def write_config(root: Path, **changes: Any) -> None:
    (root / "video.yaml").write_text(yaml.safe_dump(config(**changes)), encoding="utf-8")


def test_unedited_subtitles_are_written_again(film: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture) -> None:
    files = [film / "output" / name for name in (SRT, VTT)]
    before = [file.read_bytes() for file in files]
    join(film, 1.0)
    after = [file.read_bytes() for file in files]
    assert b"00:00:06,400" in after[0] and b"00:00:05,400" in before[0] and b"00:00:06.400" in after[1]
    assert capsys.readouterr().out.splitlines() == [f"wrote {SRT} again for out.mp4", f"wrote {VTT} again for out.mp4"]
    subtitles(film)   # the command writes the same
    assert [file.read_bytes() for file in files] == after
    join(film, 1.0)
    assert not capsys.readouterr().out
    join(film)   # they still count as unedited
    assert [file.read_bytes() for file in files] == before and not caplog.records


def test_a_changed_translation_is_followed_too(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_translations(film, {"intro_b1": "Bom dia."})
    join(film)
    text = (film / "output" / SRT).read_text(encoding="utf-8")
    assert "Bom dia." in text and "Second beat." in text
    assert caplog.messages == ["variant 'pt': 2 beat(s) are not translated and show the source text: intro_b2, custom"]


def test_a_changed_subtitle_file_of_the_variant_is_named_and_followed(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    def warnings() -> list[str]:
        caplog.clear()
        log_validate_warnings(Project.load(film), {})
        return [message for message in caplog.messages if "pt-BR" in message]

    write_config(film, variants={"pt": {**config()["variants"]["pt"], "subtitles": {"file": "film.pt.srt"}}})
    write_subtitles(film / "film.pt.srt", [{"at": 0, "text": "[baque]"}])
    subtitles(film)
    assert warnings() == []
    write_subtitles(film / "film.pt.srt", [{"at": 0, "text": "[estrondo]"}])
    assert warnings() == [f"{name} was written before film.pt.srt changed; run vidgen subtitles --variant pt" for name in (SRT, VTT)]
    edit(film / "output" / SRT)   # it follows the file no more
    assert warnings() == [f"{VTT} was written before film.pt.srt changed; run vidgen subtitles --variant pt"]
    join(film)
    assert "[estrondo]" in (film / "output" / VTT).read_text(encoding="utf-8") and warnings() == []


def test_an_edited_file_is_kept_and_the_other_one_is_written_again(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    srt, vtt = film / "output" / SRT, film / "output" / VTT
    edited, unedited = edit(srt), vtt.read_bytes()
    join(film)   # the same times
    assert srt.read_bytes() == edited and not caplog.records
    for later in (1.0, 2.0):
        caplog.clear()
        join(film, later)
        assert srt.read_bytes() == edited and vtt.read_bytes() != unedited
        assert caplog.messages == [f"{SRT} was edited {EARLIER}"]
    subtitles(film)   # as the message says
    caplog.clear()
    join(film, 2.0)
    join(film)
    assert not caplog.records and vtt.read_bytes() == unedited


def shift(path: Path, old: str, new: str) -> bytes:
    """Correct a time by hand, in an editor that saves Windows line ends."""
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_bytes(text.replace(old, new).replace("\n", "\r\n").encode("utf-8"))
    return path.read_bytes()


def test_times_corrected_by_hand_are_those_of_the_film_joined_last(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    def warned(later: float | None = None) -> bool:
        caplog.clear()
        if later is None:
            log_validate_warnings(Project.load(film), {})
        else:
            join(film, later)
        return f"{SRT} was edited {EARLIER}" in caplog.messages

    srt = film / "output" / SRT
    shift(srt, "00:00:05,400", "00:00:05,300")   # for the first film
    assert not warned() and not warned(0.0) and warned(1.0) and warned()
    edit(srt)   # the words only
    assert warned() and warned(1.0)
    corrected = shift(srt, "00:00:05,300", "00:00:06,400")
    assert not warned() and not warned(1.0) and not warned()
    assert warned(2.0) and warned(2.0) and not warned(1.0)
    assert srt.read_bytes() == corrected
    warned(2.0)
    srt.write_bytes(corrected.decode("utf-8").encode("utf-16"))   # no times to read: nothing says they are right
    assert warned()


def test_a_file_whose_variant_failed_can_be_corrected_by_hand_too(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_config(film, variants={"pt": {"language": "pt-br", "scenes": "none"}})
    join(film, 1.0)
    for name, old, new in ((SRT, "00:00:05,400", "00:00:06,400"), (VTT, "00:00:05.400", "00:00:06.400")):
        shift(film / "output" / name, old, new)
    caplog.clear()
    join(film, 1.0)
    assert not caplog.records


def test_a_variant_in_another_language_is_followed_once_its_command_ran(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    dub(film, join(film))
    write_config(film, variants={"pt": {"language": "es", "translations": "pt.yaml"}})
    subtitles(film)   # writes out.es.srt; the files in Portuguese are nobody's now
    before = (film / "output" / SRT).read_bytes()
    join(film, 1.0)
    assert "00:00:06,400" in (film / "output" / "out.es.srt").read_text(encoding="utf-8") and (film / "output" / SRT).read_bytes() == before
    assert caplog.messages == [f"{DUB} does not fit the film any more; run vidgen dub-track --variant pt"]


def test_records_that_cannot_be_written_do_not_fail_the_render(film: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def locked(path: Path, data: Any) -> None:
        raise PermissionError(f"{path.name} is locked")

    monkeypatch.setattr("vidgen.translated_files.write_json", locked)
    (film / "output" / VTT).unlink()
    join(film, 1.0)
    assert caplog.messages == [f"the translated subtitles and dub tracks of out.mp4 were not checked: {RECORDS_FILE} is locked"]


def test_an_edit_made_while_the_files_are_prepared_is_kept(film: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import translated_subtitles

    make, srt = translated_subtitles.translated_cues, film / "output" / SRT
    edits: list[bytes] = []

    def slowly(*args: Any) -> Any:
        edits.append(edit(srt))
        return make(*args)

    monkeypatch.setattr(translated_subtitles, "translated_cues", slowly)
    join(film, 1.0)
    assert [srt.read_bytes()] == edits


@pytest.mark.parametrize("change", [
    lambda data: data.replace(b"\n", b"\r\n"),   # an editor that saves Windows line ends
    lambda data: b"\xef\xbb\xbf" + data,
    lambda data: b"",
])
def test_any_other_byte_is_an_edit(film: Path, change: Callable[[bytes], bytes]) -> None:
    srt = film / "output" / SRT
    srt.write_bytes(change(srt.read_bytes()))
    kept = srt.read_bytes()
    join(film, 1.0)
    assert srt.read_bytes() == kept


@pytest.mark.parametrize("records", [None, "{damaged", '{"output/out.pt-BR.srt": {"kind": "subtitles"}}'])
def test_files_without_a_record_are_left_alone(film: Path, records: str | None, caplog: pytest.LogCaptureFixture) -> None:
    file = film / "build" / "final" / RECORDS_FILE
    file.unlink()
    if records is not None:
        file.write_text(records, encoding="utf-8")
    before = (film / "output" / SRT).read_bytes()
    join(film, 1.0)
    assert (film / "output" / SRT).read_bytes() == before and not caplog.records


def test_a_deleted_file_is_not_made_again(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    (film / "output" / VTT).unlink()
    join(film, 1.0)
    assert not (film / "output" / VTT).exists() and not caplog.records
    assert list(_read_records(Project.load(film), False)) == [f"output/{SRT}"]


def test_only_the_files_of_the_joined_film_are_followed(film: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    before = (film / "output" / SRT).read_bytes()
    deliver = tmp_path / "deliver"
    join(film, 1.0, output_dir=deliver)
    join(film, 1.0, preview=True)
    assert (film / "output" / SRT).read_bytes() == before and not (deliver / SRT).exists()   # output/out.mp4 is the old film
    subtitles(film, output_dir=deliver)
    edited = edit(deliver / SRT)
    join(film, 2.0, output_dir=deliver)
    assert (deliver / SRT).read_bytes() == edited and "00:00:07.400" in (deliver / VTT).read_text(encoding="utf-8")
    assert caplog.messages == [f"{SRT} was edited and has the times of an earlier film; "
                               f"correct its times by hand, or run vidgen subtitles --variant pt --output-dir {deliver} (it replaces your edits)"]
    join(film, 1.0)
    assert "00:00:06,400" in (film / "output" / SRT).read_text(encoding="utf-8")


def test_a_file_two_variants_write_belongs_to_the_last(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_config(film, variants={name: {"language": "pt-br", "translations": f"{name}.yaml"} for name in ("pt", "pt2")})
    (film / "pt2.yaml").write_text((film / "pt.yaml").read_text(encoding="utf-8").replace("Olá", "Oi"), encoding="utf-8")
    write_translated_subtitles(Project.load(film), Project.load(film, variant="pt2"))
    join(film, 1.0)
    assert "Oi <\u2060a todos>" in (film / "output" / SRT).read_text(encoding="utf-8") and not caplog.records


@pytest.mark.parametrize(("variant", "reason"), [
    ({"language": "pt-br", "scenes": "none"}, "scenes"),   # does not load
    ({"language": "pt-br", "scenes": [{"id": "new", "type": "text_card", "params": {"text": "x"}, "duration": 1}]}, "has other scenes or beats than out.mp4"),
    ({"language": "es", "translations": "pt.yaml"}, "in another language now (es); delete the old files and run vidgen subtitles --variant pt"),
])
def test_a_broken_variant_is_a_warning(film: Path, variant: dict[str, Any], reason: str, caplog: pytest.LogCaptureFixture) -> None:
    before = (film / "output" / SRT).read_bytes()
    write_config(film, variants={"pt": variant})
    join(film, 1.0)
    assert (film / "output" / SRT).read_bytes() == before
    first, *others = caplog.messages
    assert first.startswith("the translated subtitles of variant 'pt' were not written again for out.mp4: ") and reason in first
    assert others == [f"{name} has the times of an earlier film; run vidgen subtitles --variant pt" for name in (SRT, VTT)]


def test_a_variant_that_is_gone(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_config(film, variants={})
    join(film)
    assert not caplog.records
    join(film, 1.0)
    assert caplog.messages == [f"{name} does not fit the film any more, and video.yaml has no variant 'pt' to write it again" for name in (SRT, VTT)]


def test_a_file_the_config_names_since_is_not_replaced(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_config(film, overlays=[{"type": "lyrics", "file": f"output/{VTT}"}])
    before = [(film / "output" / name).read_bytes() for name in (SRT, VTT)]
    join(film, 1.0)
    assert [(film / "output" / name).read_bytes() for name in (SRT, VTT)] == before and f"{VTT} is a file this project uses" in caplog.messages[0]


def test_a_dub_track_is_named_when_the_times_or_the_sound_changed(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    dub(film, join(film))
    join(film)
    join(film, join_inputs={**SOUND, "chapters": "c2"})
    silent = film_timings(audio=False, join_inputs={})
    join(film, **{key: silent[key] for key in ("audio", "join_inputs")})   # its own sound, not the film's
    assert not caplog.records
    message = f"{DUB} does not fit the film any more; run vidgen dub-track --variant pt"
    scenes = film_timings()["scenes"]
    scenes[0]["sfx"] = [{"sound": "knock", "time": 2.0}]
    for changes in ({"join_inputs": {**SOUND, "music": "m2"}}, {"scenes": scenes}, {"later": 1.0}):
        caplog.clear()
        join(film, **changes)
        assert caplog.messages == [message]
    caplog.clear()
    join(film, 1.0, audio=False)
    assert caplog.messages == [message.replace("run", "render the film with sound, then run")]
    assert (film / "output" / DUB).read_bytes() == b"sound"


def test_the_dub_command_has_its_options(film: Path, caplog: pytest.LogCaptureFixture) -> None:
    dub(film, join(film), 1.35, "mp3")
    dub(film, join(film))
    join(film, 1.0)
    assert caplog.messages == [
        "out.pt-BR.mp3 does not fit the film any more; run vidgen dub-track --variant pt --max-speed 1.35 --format mp3",
        f"{DUB} does not fit the film any more; run vidgen dub-track --variant pt",
    ]


def test_validate_and_publish_name_them_and_write_nothing(film: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def named() -> list[str]:
        capsys.readouterr()
        assert main(["validate", str(film)]) == 0
        return [line.removeprefix("warning: ") for line in capsys.readouterr().err.splitlines() if line.startswith("warning: out")]

    def published() -> list[str]:
        return [f"{check.status} {check.message}" for check in write_publish(Project.load(film)).checks if check.name == "translated files"]

    joined = join(film)
    dub(film, joined)
    join(film, preview=True)
    subtitles(film, preview=True)
    assert named() == published() == []
    with monkeypatch.context() as patch:   # a vidgen that does not follow the film
        patch.setitem(join.__globals__, "follow_film", lambda *args: None)
        edit(film / "output" / SRT)
        edit(film / "output" / "out_preview.pt-BR.srt")
        join(film, 1.0)
        join(film, 1.0, preview=True)
    files = {file: file.read_bytes() for file in (film / "output").glob("*.pt-BR.*")}
    records = (film / "build" / "final" / RECORDS_FILE).read_bytes()
    final = [
        f"{SRT} was edited {EARLIER}", f"{VTT} has the times of an earlier film; run vidgen subtitles --variant pt",
        f"{DUB} does not fit the film any more; run vidgen dub-track --variant pt",
    ]
    assert named() == [
        *final, f"out_preview.pt-BR.srt was edited {EARLIER.replace('pt (', 'pt --preview (')}",
        "out_preview.pt-BR.vtt has the times of an earlier film; run vidgen subtitles --variant pt --preview",
    ]
    assert published() == [f"warning {message}" for message in final]
    assert files == {file: file.read_bytes() for file in files} and (film / "build" / "final" / RECORDS_FILE).read_bytes() == records
    timings = film / "build" / "final" / "timings.json"
    timings.write_text("{damaged", encoding="utf-8")
    assert len(named()) == 2   # the preview's
    (film / "output" / "out_preview.mp4").unlink()
    assert named() == []


HOOK = """
from vidgen.api import *

@hook("post_render")
def upload(ctx):
    (ctx.project.root / "seen.srt").write_bytes((ctx.project.root / "output" / "out.pt-BR.srt").read_bytes())
"""


def test_a_render_follows_before_its_hooks(film: Path, workers: Workers, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:  # noqa: F811
    def joined(project: Project, *args: Any) -> tuple[Path, dict[str, Any]]:
        return workers.join(project, *args)[0], film_timings(1.0)

    monkeypatch.setattr(pipeline, "join_scenes", joined)
    (film / "extensions").mkdir(exist_ok=True)
    (film / "extensions" / "upload.py").write_text(HOOK, encoding="utf-8")
    edited = edit(film / "output" / VTT)
    caplog.set_level(logging.WARNING)
    pipeline.render_project(Project.load(film))
    assert "00:00:06,400" in (film / "seen.srt").read_text(encoding="utf-8")
    assert (film / "output" / VTT).read_bytes() == edited and f"{VTT} was edited {EARLIER}" in caplog.messages
    record = json.loads((film / "build" / "final" / RECORDS_FILE).read_text(encoding="utf-8"))
    assert set(record) == {f"output/{SRT}", f"output/{VTT}"}


def test_the_module_is_no_input_of_a_render() -> None:
    assert "translated_files.py" in NOT_RENDER_INPUTS
