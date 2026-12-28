"""The author's own recordings: `vidgen tts` leaves them alone, `vidgen narration import` puts them in place."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import write_files
from test_tts import (  # noqa: F401 (api, lock: fixtures)
    LINES,
    FakeAPI,
    api,
    edit,
    files_of,
    lines_config,
    lock,
    printed_commands,
    put_recording,
    recorded,
    run,
    says,
    swap_in,
    translated,
    two_films,
)
from vidgen import tts
from vidgen.cli import main
from vidgen.project import Project
from vidgen.sfx import write_wav
from vidgen.speech import write_alignment
from vidgen.tts import run as tts_run
from vidgen.tts.openrouter import convert_to_mp3


def states(root: Path, **load: Any) -> list[str]:
    return [status.state for status in tts.audio_status(Project.load(root, **load))]


def audio_of(root: Path, folder: str = "audio") -> dict[str, bytes]:
    return {mp3.stem: mp3.read_bytes() for mp3 in (root / folder).glob("*.mp3")}


def marker(root: Path, beat_id: str = "talk_b1", folder: str = "audio") -> dict[str, Any]:
    return json.loads((root / folder / f"{beat_id}.own.json").read_text(encoding="utf-8"))


def set_text(root: Path, text: str) -> None:
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text=text))


# ----- vidgen tts --------------------------------------------------------------------------------


@pytest.mark.parametrize("options", [(), ("--voice", "default")])
def test_a_plain_run_keeps_and_names_the_own_recording(make_project, api: FakeAPI, capsys, options) -> None:   # noqa: F811
    root = make_project(lines_config("A.", "B."))
    put_recording(root, b"mine")
    assert run(root, *options, "--dry-run") == 0 and "own recording kept: talk_b1 (" in capsys.readouterr().out
    assert not (root / "audio" / "talk_b1.own.json").exists()
    assert run(root, *options) == 0 and "own recording kept: talk_b1 (" in capsys.readouterr().out
    assert api.texts() == ["B."] and audio_of(root) == {"talk_b1": b"mine", "talk_b2": b"MP3:B."}
    assert run(root, *options, "--json") == 0
    document = json.loads(capsys.readouterr().out)
    assert document["own"] == ["talk_b1"] and document["up_to_date"] == ["talk_b2"] and document["beats"] == []
    assert main(["validate", str(root)]) == 0 and "1 ok, 0 stale, 0 missing, 1 own" in capsys.readouterr().out


def test_no_key_is_needed_when_the_author_recorded_every_line(make_project, monkeypatch) -> None:
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    root = make_project(lines_config("A."))
    put_recording(root, b"mine")
    assert run(root) == 0 and states(root) == ["own"]


def test_naming_the_beat_voices_it_and_forgets_the_recording(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    kept = put_recording(root, b"mine")
    run(root)
    assert run(root, "--beat", "talk_b1") == 0 and recorded(root) == says("A.") and kept.read_bytes() == b"mine"
    assert not (root / "audio" / "talk_b1.own.json").exists()


def test_a_changed_text_is_warned_about_until_a_new_take(make_project, api: FakeAPI, capsys, monkeypatch) -> None:   # noqa: F811
    root = make_project(lines_config("A line\n  of text."))
    put_recording(root, b"mine")
    run(root)
    set_text(root, "A line of text.")   # only the line break went
    assert main(["validate", str(root)]) == 0 and "older text" not in capsys.readouterr().err
    set_text(root, "Another line.")
    monkeypatch.chdir(root)
    warning = "talk_b1: your recording says an older text; record it again, or run `vidgen tts --beat talk_b1` to voice it"
    for command in (["validate"], ["tts", "--dry-run"], ["tts"]):
        assert main(command) == 0 and warning in capsys.readouterr().err
    assert api.requests == [] and audio_of(root) == {"talk_b1": b"mine"}
    put_recording(root, b"a new take")
    assert run(root) == 0 and "older text" not in capsys.readouterr().err
    assert marker(root)["text"] == "Another line."


def test_render_warns_about_a_changed_text(make_project, api: FakeAPI, caplog) -> None:   # noqa: F811
    from vidgen.render.pipeline import warn_audio

    root = make_project(lines_config("A."))
    put_recording(root, b"mine")
    run(root)
    warn_audio(Project.load(root))
    assert caplog.messages == []
    set_text(root, "B.")
    warn_audio(Project.load(root))
    assert len(caplog.messages) == 1 and "talk_b1: your recording says an older text" in caplog.messages[0]


@pytest.mark.parametrize("has_record", [True, False])
def test_an_mp3_that_a_failed_force_leaves_is_not_the_authors(make_project, api: FakeAPI, lock, capsys, has_record: bool) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    api.responses = [b"old", b"new"]
    run(root)
    if not has_record:   # voiced before vidgen recorded what it writes
        (root / "audio" / ".written.json").unlink()
    with lock("talk_b1.mp3"):
        assert run(root, "--force") == 1
    assert audio_of(root) == {"talk_b1": b"old"} and states(root) == ["stale"]
    assert run(root) == 0 and recorded(root) == [b"new"] and len(api.requests) == 2


def test_an_mp3_without_its_hash_stays_vidgens_when_the_takes_are_deleted(make_project, api: FakeAPI, lock) -> None:   # noqa: F811
    root = make_project(lines_config("A.", "B."))
    run(root)
    set_text(root, "C.")
    with lock("talk_b1.mp3"):
        assert run(root) == 1
    shutil.rmtree(root / "audio" / ".takes")
    assert run(root, "--beat", "talk_b2") == 0 and states(root) == ["stale", "ok"]


def test_a_cold_open_copies_the_authors_recording_and_follows_a_new_take(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = make_project(lines_config(*LINES[:2], cold_open=["talk_b1"]))
    put_recording(root, b"mine")
    assert run(root, "--dry-run", "--json") == 0
    (copy, _) = json.loads(capsys.readouterr().out)["beats"]
    assert (copy["beat"], copy["action"], copy["characters"]) == ("cold_open_talk_b1", "copy", 0)
    run(root)
    assert api.texts() == ["Two."] and audio_of(root)["cold_open_talk_b1"] == b"mine" and states(root) == ["own", "own", "ok"]
    put_recording(root, b"a new take")
    assert states(root) == ["stale", "own", "ok"]
    run(root)
    assert audio_of(root)["cold_open_talk_b1"] == b"a new take" and len(api.requests) == 1
    run(root, "--beat", "talk_b1")   # a synthetic voice again: the opening follows without a request
    run(root)
    assert recorded(root) == says("One.", "One.", "Two.") and len(api.requests) == 2


def test_a_variant_with_its_own_folder_copies_the_authors_line(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(translated("pt", "other_voice", base=("A.", "B."), lines=("A.", "Dois.")))
    edit(root, lambda d: d["variants"]["other_voice"].update(voice={"voice_id": "someone"}))
    put_recording(root, b"mine")
    run(root)
    run(root, "--variant", "pt")
    assert api.texts() == ["B.", "Dois."] and audio_of(root, "audio/pt") == {"talk_b1": b"mine", "talk_b2": b"MP3:Dois."}
    assert states(root, variant="pt") == ["own", "ok"] and states(root) == ["own", "ok"]
    run(root, "--variant", "other_voice")
    assert api.texts()[2:] == ["A.", "Dois."]


def test_a_variants_copies_follow_the_first_run_after_a_new_take(make_project, api: FakeAPI) -> None:   # noqa: F811
    config = translated("pt", base=("A.", "B."), lines=("A.", "Dois."))
    root = make_project(config | {"cold_open": ["talk_b1"]})
    put_recording(root, b"mine")
    run(root)
    run(root, "--variant", "pt")
    put_recording(root, b"a new take")
    assert states(root, variant="pt") == ["stale", "stale", "ok"]
    (root / "audio" / "pt" / "cold_open_talk_b1.mp3").unlink()
    run(root, "--variant", "pt")
    copies = audio_of(root, "audio/pt")
    assert copies["talk_b1"] == copies["cold_open_talk_b1"] == b"a new take" and api.texts() == ["B.", "Dois."]


def test_a_variant_keeps_its_copy_when_only_the_base_text_changes(make_project, api: FakeAPI) -> None:   # noqa: F811
    config = translated("pt", base=("A.", "B."), lines=("A.", "Dois."))
    root = make_project(config | {"cold_open": ["talk_b1"]})
    put_recording(root, b"mine")
    run(root)
    run(root, "--variant", "pt")
    set_text(root, "Another line.")
    assert states(root, variant="pt") == ["own", "own", "ok"]
    put_recording(root, b"the new line")
    run(root)
    run(root, "--variant", "pt")
    assert audio_of(root, "audio/pt")["talk_b1"] == b"mine" and api.texts() == ["B.", "Dois."]
    edit(root, lambda d: d["variants"]["pt"].update(voice={"voice_id": "someone"}))   # another speaker: voiced
    assert states(root, variant="pt") == ["stale", "stale", "stale"]


def test_a_recording_put_back_from_replaced_is_the_authors(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    kept = put_recording(root, b"mine", stored_hash=tts.audio_status(Project.load(root))[0].hash_file.read_text(encoding="utf-8"))
    set_text(root, "B.")
    run(root, "--beat", "talk_b1")
    put_recording(root, kept.read_bytes())
    assert states(root) == ["own"]


def test_a_failed_voicing_leaves_the_recording_and_its_text(make_project, api: FakeAPI, lock) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    put_recording(root, b"mine")
    run(root)
    set_text(root, "B.")
    with lock("talk_b1.mp3"):
        assert run(root, "--beat", "talk_b1") == 1
    assert states(root) == ["own"] and marker(root)["text"] == "A."
    assert run(root, "--beat", "talk_b1") == 0 and recorded(root) == says("B.") and len(api.requests) == 1


def test_a_marked_recording_beside_a_left_over_hash_is_the_authors(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    old_hash = (root / "audio" / "talk_b1.hash").read_text(encoding="utf-8")
    put_recording(root, b"mine")
    set_text(root, "B.")
    run(root)
    (root / "audio" / "talk_b1.hash").write_text(old_hash, encoding="utf-8")   # vidgen remote without rsync deletes no file
    assert run(root) == 0 and audio_of(root) == {"talk_b1": b"mine"} and len(api.requests) == 1


def test_another_config_takes_the_recording_with_its_marker(make_project, api: FakeAPI) -> None:   # noqa: F811
    coffee, tea = two_films(make_project, lines_config("Coffee.", "Mine."), lines_config("Tea.", "Mine, for tea."))
    root = coffee.parent
    (root / "audio").mkdir()
    (root / "audio" / "talk_b2.mp3").write_bytes(b"mine")
    run(coffee)
    before = files_of(root / "audio")
    run(tea)
    assert audio_of(root, "audio/tea.yaml") == {"talk_b1": b"MP3:Tea.", "talk_b2": b"mine"}
    assert marker(root, "talk_b2", "audio/tea.yaml")["text"] == "Mine." and files_of(root / "audio") == before


# ----- an MP3 saved over vidgen's ----------------------------------------------------------------

NOT_VIDGENS = (
    "talk_b1: audio/talk_b1.mp3 is not the file vidgen wrote, so it counts as your recording and its word times are "
    "estimates (`vidgen tts --beat talk_b1` voices it again)"
)
OLDER_TEXT = "talk_b1: your recording says an older text"


def align(root: Path, text: str, audio: bytes, folder: str = "audio") -> Path:
    """Write the first beat's timings, of ``text``, for the MP3 ``audio``."""
    count = len(text)
    times = {"characters": list(text), "character_start_times_seconds": [0.0] * count, "character_end_times_seconds": [0.1] * count}
    path = write_alignment(root / folder, "talk_b1", text, audio, times)
    assert path is not None
    return path


def set_record(root: Path, record: dict[str, list[str]]) -> None:
    (root / "audio" / ".written.json").write_text(json.dumps(record), encoding="utf-8")


def beat_hash(root: Path) -> str:
    return (root / "audio" / "talk_b1.hash").read_text(encoding="utf-8")


def test_an_mp3_saved_over_vidgens_is_the_authors(make_project, api: FakeAPI, monkeypatch, capsys) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    timings = align(root, "A.", b"MP3:A.")
    swap_in(root)
    monkeypatch.chdir(root)
    before = files_of(root / "audio")
    for command in (["validate"], ["tts", "--dry-run"]):
        assert main(command) == 0 and NOT_VIDGENS in (err := capsys.readouterr().err) and OLDER_TEXT not in err
    assert files_of(root / "audio") == before and states(root) == ["own"]
    assert main(["tts"]) == 0 and NOT_VIDGENS in capsys.readouterr().err
    assert marker(root)["text"] == "A." and not timings.exists() and not (root / "audio" / "talk_b1.hash").exists()
    assert main(["tts"]) == 0 and "not the file vidgen wrote" not in capsys.readouterr().err
    assert api.texts() == ["A."] and audio_of(root) == {"talk_b1": b"mine"} and states(root) == ["own"]


@pytest.mark.parametrize("has_timings", [True, False])
def test_an_mp3_saved_over_vidgens_is_not_paid_over_after_an_edit(make_project, api: FakeAPI, monkeypatch, capsys, has_timings) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    if has_timings:
        align(root, "A.", b"MP3:A.")
    swap_in(root)
    set_text(root, "B.")
    monkeypatch.chdir(root)
    assert main(["tts"]) == 0 and NOT_VIDGENS in (err := capsys.readouterr().err) and OLDER_TEXT in err
    assert marker(root)["text"] == ("A." if has_timings else "")
    assert main(["validate"]) == 0 and OLDER_TEXT in capsys.readouterr().err
    assert api.texts() == ["A."] and audio_of(root) == {"talk_b1": b"mine"}


def test_timings_of_the_new_text_tell_what_a_replaced_mp3_says(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    align(root, "A.", b"MP3:A.")
    swap_in(root)
    edit(root, lambda d: d.update(voice={"voice_id": "someone"}))   # the hash no longer matches, the text does
    (status,) = tts.audio_status(Project.load(root))
    assert (status.state, status.text_changed, status.replaced) == ("own", False, True)


@pytest.mark.parametrize("options", [("--beat", "talk_b1"), ("--force",)])
def test_an_mp3_saved_over_vidgens_is_voiced_on_request(make_project, api: FakeAPI, options) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    kept = swap_in(root)
    assert run(root, *options) == 0 and recorded(root) == says("A.") and kept.read_bytes() == b"mine"
    assert not any((root / "audio" / ".takes").glob("*.mp3"))


@pytest.mark.parametrize("has_hash", [True, False])
def test_an_empty_mp3_is_missing_and_voiced(make_project, api: FakeAPI, has_hash: bool) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    swap_in(root, b"")
    if not has_hash:
        (root / "audio" / "talk_b1.hash").unlink()
    assert states(root) == ["missing"]
    assert run(root) == 0 and recorded(root) == says("A.") and not (root / "audio" / ".replaced").exists()


@pytest.mark.parametrize("evidence", ["no record", "hash not listed", "timings of the MP3"])
def test_an_mp3_that_the_record_does_not_refute_is_vidgens(make_project, api: FakeAPI, evidence: str) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    swap_in(root, b"from another computer")
    if evidence == "no record":
        (root / "audio" / ".written.json").unlink()
    elif evidence == "hash not listed":
        set_record(root, {"another": ["digest"]})
    else:   # a merge kept one side of the record
        align(root, "A.", b"from another computer")
    assert states(root) == ["ok"] and run(root) == 0 and len(api.requests) == 1


def test_vidgens_mp3_of_another_line_is_stale(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    swap_in(root, b"MP3:B.")
    set_record(root, {beat_hash(root): [hashlib.sha1(b"MP3:A.").hexdigest()], "b": [hashlib.sha1(b"MP3:B.").hexdigest()]})
    assert states(root) == ["stale"] and run(root) == 0 and recorded(root) == says("A.")


def test_a_first_record_keeps_the_same_line_of_another_beat_vidgens(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("Yes.", "Yes."))
    api.responses = [b"first", b"second", b"third"]
    run(root)
    (root / "audio" / ".written.json").unlink()   # voiced before vidgen recorded what it writes
    assert run(root, "--beat", "talk_b1", "--force") == 0 and recorded(root) == [b"third", b"second"]


def test_an_mp3_saved_over_vidgens_is_not_copied_to_the_same_line(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    swap_in(root)
    make_project(lines_config("A.", "A."))
    assert run(root) == 0 and audio_of(root) == {"talk_b1": b"mine", "talk_b2": b"MP3:A."} and api.texts() == ["A.", "A."]


def test_a_variant_and_a_cold_open_copy_an_mp3_saved_over_vidgens(make_project, api: FakeAPI) -> None:   # noqa: F811
    config = translated("pt", base=("A.", "B."), lines=("A.", "Dois."))
    root = make_project(config)
    run(root)
    align(root, "A.", b"MP3:A.")
    swap_in(root)
    make_project(config | {"cold_open": ["talk_b1"]})
    run(root, "--variant", "pt")   # the base folder is not marked yet
    assert audio_of(root, "audio/pt") == {"talk_b1": b"mine", "cold_open_talk_b1": b"mine", "talk_b2": b"MP3:Dois."}
    assert marker(root, folder="audio/pt")["text"] == "A." and not (root / "audio" / "pt" / "talk_b1.align.json").exists()
    run(root)
    assert audio_of(root)["cold_open_talk_b1"] == b"mine" and api.texts() == ["A.", "B.", "Dois."]
    assert states(root, variant="pt") == states(root) == ["own", "own", "ok"]


def test_another_config_takes_an_mp3_saved_over_vidgens(make_project, api: FakeAPI) -> None:   # noqa: F811
    coffee, tea = two_films(make_project, lines_config("Same.", "Coffee."), lines_config("Same.", "Tea."))
    root = coffee.parent
    run(coffee)
    swap_in(root)
    run(tea)
    assert audio_of(root, "audio/tea.yaml") == {"talk_b1": b"mine", "talk_b2": b"MP3:Tea."} and api.texts() == ["Same.", "Coffee.", "Tea."]
    assert marker(root, folder="audio/tea.yaml")["text"] == "Same." and not (root / "audio" / "tea.yaml" / "talk_b1.hash").exists()


def test_what_a_hook_makes_of_new_speech_stays_vidgens(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    write_files(root, {"extensions/louder.py": """
        from vidgen.api import *

        @hook("post_tts")
        def louder(ctx):
            for beat_id in ctx.data["generated"]:
                mp3 = ctx.data["audio_dir"] / f"{beat_id}.mp3"
                mp3.write_bytes(mp3.read_bytes() + b" louder")
        """})
    assert run(root) == 0 and recorded(root) == [b"MP3:A. louder"]
    set_text(root, "B.")
    assert run(root) == 0 and recorded(root) == [b"MP3:B. louder"]


@pytest.mark.parametrize("has_hook", [True, False])
def test_an_mp3_saved_over_vidgens_during_a_run_is_the_authors(make_project, api: FakeAPI, monkeypatch, has_hook: bool) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    make_project(lines_config("A.", "B."))
    if has_hook:
        write_files(root, {"extensions/idle.py": """
            from vidgen.api import *

            @hook("post_tts")
            def idle(ctx):
                pass
            """})
    request = tts_run._request_or_convert
    monkeypatch.setattr(tts_run, "_request_or_convert", lambda *args: (swap_in(root), request(*args))[1])   # while the second beat is voiced
    assert run(root) == 0 and states(root) == ["own", "ok"] and audio_of(root)["talk_b1"] == b"mine"


def test_a_copy_without_a_record_stays_vidgens_beside_a_recorded_take(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(translated("pt", base=("Yes.", "Yes."), lines=("Yes.", "Sim.")))
    api.responses = [b"first", b"second", b"sim", b"again"]
    run(root)
    (root / "audio" / ".written.json").unlink()   # voiced before vidgen recorded what it writes
    run(root, "--variant", "pt")
    run(root, "--variant", "pt", "--beat", "talk_b1", "--force")
    make_project(translated("pt", base=("Yes.", "Yes.", "No."), lines=("Yes.", "Yes.", "Nao.")))
    assert run(root, "--variant", "pt") == 0 and states(root, variant="pt") == ["ok"] * 3
    assert audio_of(root, "audio/pt") == {"talk_b1": b"again", "talk_b2": b"second", "talk_b3": b"MP3:Nao."}


def test_render_warns_about_an_mp3_saved_over_vidgens(make_project, api: FakeAPI, monkeypatch, caplog) -> None:   # noqa: F811
    from vidgen.render.pipeline import warn_audio

    root = make_project(lines_config("A.", "B."))
    run(root)
    swap_in(root)
    monkeypatch.chdir(root)
    warn_audio(Project.load(root))
    assert caplog.messages == [NOT_VIDGENS]
    (root / "audio" / "talk_b2.mp3").write_bytes(b"mine too")
    project = Project.load(root)
    (warning,) = tts.foreign_warnings(project, tts.audio_status(project))
    assert warning.startswith("talk_b1, talk_b2: their MP3s in audio/ are not the files vidgen wrote")


# ----- vidgen narration import --------------------------------------------------------------------


def wav(path: Path, seconds: float = 0.2, pitch: float = 220.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    times = np.arange(int(48000 * seconds)) / 48000
    tone = 0.3 * np.sin(2 * np.pi * pitch * times)
    write_wav(path, np.column_stack([tone, tone]).astype(np.float32))
    return path


@pytest.fixture(scope="module")
def mp3s(tmp_path_factory) -> list[bytes]:
    """Two short MP3s."""
    folder = tmp_path_factory.mktemp("mp3s")
    return [convert_to_mp3(wav(folder / f"{pitch}.wav", pitch=pitch).read_bytes(), []) for pitch in (220.0, 330.0)]


def import_from(root: Path, path: Path, *options: str) -> int:
    return main(["narration", "import", str(path), str(root), *options])


def test_import_of_a_folder(make_project, api: FakeAPI, tmp_path: Path, mp3s, capsys) -> None:   # noqa: F811
    root = make_project(lines_config("A.", "B.", "C."))
    run(root, "--beat", "talk_b1")
    write_alignment(root / "audio", "talk_b1", "A.", b"MP3:A.", {
        "characters": ["A", "."], "character_start_times_seconds": [0.0, 0.1], "character_end_times_seconds": [0.1, 0.2]})
    takes = tmp_path / "takes"
    wav(takes / "talk_b1.WAV")
    (takes / "talk_b2.mp3").write_bytes(mp3s[0])
    wav(takes / "talk_4.wav")
    (takes / "notes.txt").write_text("x", encoding="utf-8")
    before = files_of(root / "audio")
    capsys.readouterr()

    assert import_from(root, takes, "--dry-run") == 0 and files_of(root / "audio") == before
    assert "would import talk_b1 from talk_b1.WAV (0.2 s)" in capsys.readouterr().out
    assert import_from(root, takes, "--json") == 0
    document = json.loads(capsys.readouterr().out)
    assert [r["beat"] for r in document["recordings"]] == ["talk_b1", "talk_b2"]
    assert [(Path(u["file"]).name, u["suggestion"] is None) for u in document["unknown"]] == [("talk_4.wav", False)]
    audio = audio_of(root)
    assert set(audio) == {"talk_b1", "talk_b2"} and audio["talk_b2"] == mp3s[0] and tts.audio_status(Project.load(root))[0].mp3.is_file()
    assert states(root) == ["own", "own", "missing"] and marker(root)["text"] == "A."
    assert not (root / "audio" / "talk_b1.align.json").exists() and not (root / "audio" / "talk_b1.hash").exists()
    run(root)
    assert api.texts() == ["A.", "C."]   # the imported lines cost nothing
    assert run(root, "--beat", "talk_b1") == 0 and len(api.requests) == 2 and states(root)[0] == "ok"   # the take it had


def test_importing_again_keeps_the_first_recording(make_project, tmp_path: Path, mp3s, capsys) -> None:
    root = make_project(lines_config("A."))
    take = tmp_path / "talk_b1.mp3"
    for audio in (mp3s[0], mp3s[1], mp3s[1]):
        take.write_bytes(audio)
        assert import_from(root, take) == 0
    assert audio_of(root) == {"talk_b1": mp3s[1]}
    assert [copy.read_bytes() for copy in (root / "audio" / ".replaced").glob("*.mp3")] == [mp3s[0]]
    set_text(root, "B.")
    assert import_from(root, take) == 0 and marker(root)["text"] == "B."   # the author says it is the line


def test_importing_a_whole_folder_again_does_not_vouch_for_an_old_take(make_project, tmp_path: Path, mp3s, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    takes = tmp_path / "takes"
    takes.mkdir()
    for beat_id, audio in zip(("talk_b1", "talk_b2"), mp3s):
        (takes / f"{beat_id}.mp3").write_bytes(audio)
    assert import_from(root, takes) == 0
    set_text(root, "Another line.")
    capsys.readouterr()
    assert import_from(root, takes) == 0
    printed = capsys.readouterr()
    assert "talk_b1: your recording says an older text" in printed.err and "already there: talk_b1\n" in printed.out
    assert marker(root)["text"] == "A."
    assert import_from(root, takes, "--beat", "talk_b1") == 0 and marker(root)["text"] == "Another line."


def test_import_marks_vidgens_old_take_as_the_authors_choice(make_project, api: FakeAPI, tmp_path: Path, mp3s, capsys) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    api.responses = [mp3s[0], mp3s[1]]
    run(root)
    old = tmp_path / "talk_b1.mp3"
    old.write_bytes(mp3s[0])
    capsys.readouterr()
    assert import_from(root, old) == 0 and "already there: talk_b1" in capsys.readouterr().out
    assert states(root) == ["ok"]
    run(root, "--force")
    assert import_from(root, old) == 0 and run(root) == 0
    assert audio_of(root) == {"talk_b1": mp3s[0]} and len(api.requests) == 2 and states(root) == ["own"]


def test_import_serves_the_cold_open_too(make_project, api: FakeAPI, tmp_path: Path, mp3s) -> None:   # noqa: F811
    root = make_project(lines_config("A.", cold_open=["talk_b1"]))
    run(root)
    take = tmp_path / "talk_b1.mp3"
    take.write_bytes(mp3s[0])
    assert import_from(root, take) == 0 and audio_of(root) == {"talk_b1": mp3s[0], "cold_open_talk_b1": mp3s[0]}
    (root / "audio" / "cold_open_talk_b1.mp3").write_bytes(b"said another way")
    take.write_bytes(mp3s[1])
    assert import_from(root, take) == 0 and audio_of(root)["cold_open_talk_b1"] == b"said another way"
    assert len(api.requests) == 1


def test_import_into_a_variants_folder(make_project, tmp_path: Path, mp3s) -> None:
    root = make_project(translated("pt"))
    (tmp_path / "talk_b1.mp3").write_bytes(mp3s[0])
    assert import_from(root, tmp_path / "talk_b1.mp3", "--variant", "pt") == 0
    assert audio_of(root, "audio/pt") == {"talk_b1": mp3s[0]} and marker(root, folder="audio/pt")["text"] == "Um."


def test_import_refuses_before_it_writes(make_project, tmp_path: Path, mp3s, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    takes = tmp_path / "takes"
    wav(takes / "talk_b1.wav")
    (takes / "talk_b2.wav").write_bytes(b"not audio")

    def error(path: Path, *options: str) -> str:
        assert import_from(root, path, *options) == 1 and not (root / "audio").exists()
        return capsys.readouterr().err

    assert "nothing was imported:" in (broken := error(takes)) and "talk_b2.wav" in broken
    (takes / "talk_b2.wav").unlink()
    (takes / "talk_b1.mp3").write_bytes(mp3s[0])
    assert "talk_b1: more than one file: talk_b1.mp3, talk_b1.wav" in error(takes)
    assert "talk_b2: no file" in error(takes, "--beat", "talk_b2") and "no such beat" in error(takes, "--beat", "nobody")
    assert "Talk_b1.wav: no beat 'Talk_b1'; did you mean 'talk_b1'?" in error(wav(tmp_path / "Talk_b1.wav"))
    assert "no such file or folder" in error(tmp_path / "gone") and "no recording to import" in error(root)


def test_an_import_whose_old_recording_cannot_be_kept_writes_nothing(make_project, tmp_path: Path, mp3s, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    put_recording(root, b"mine")
    (root / "audio" / ".replaced").write_text("a file, not a folder", encoding="utf-8")
    for beat_id in ("talk_b1", "talk_b2"):
        (tmp_path / f"{beat_id}.mp3").write_bytes(mp3s[0])
    before = files_of(root / "audio")
    assert import_from(root, tmp_path) == 1 and "cannot keep a copy of" in capsys.readouterr().err
    assert files_of(root / "audio") == before


def test_import_of_the_mp3_already_saved_over_vidgens(make_project, api: FakeAPI, tmp_path: Path, mp3s) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    run(root)
    swap_in(root, mp3s[0])
    set_text(root, "B.")
    take = tmp_path / "talk_b1.mp3"
    take.write_bytes(mp3s[0])
    assert import_from(root, take) == 0 and marker(root)["text"] == "B."   # the author says it is the line
    (status,) = tts.audio_status(Project.load(root))
    assert (status.state, status.text_changed, status.replaced) == ("own", False, False) and not status.hash_file.exists()


# ----- a recording in the audio folder that is not imported ---------------------------------------


def set_age(path: Path, seconds: int) -> Path:
    """Set the time of ``path`` to ``seconds`` before a fixed moment."""
    os.utime(path, (1_700_000_000 - seconds,) * 2)
    return path


def warned_command(err: str, name: str) -> list[str]:
    """The arguments of the ``vidgen narration import`` command in the one warning naming ``name``."""
    (line,) = [line for line in err.splitlines() if name in line]
    return shlex.split(line.split("`")[1])[1:]


@pytest.mark.parametrize("variant", [None, "pt"])
def test_an_unimported_recording_is_named_and_not_paid_for(make_project, api: FakeAPI, monkeypatch, capsys, caplog, variant: str | None) -> None:   # noqa: F811
    from vidgen.render.pipeline import warn_audio

    root = make_project(translated("pt"))
    options = ["--variant", variant] if variant else []
    folder = "audio/pt" if variant else "audio"
    wav(root / folder / "talk_b1.wav")
    monkeypatch.chdir(root)
    command = ["narration", "import", f"{folder}/talk_b1.wav", *options]
    warning = f"{folder}/talk_b1.wav is not imported, so the video does not use it; run `{shlex.join(['vidgen', *command])}` (free)"
    assert main(["validate"]) == 0 and warning in capsys.readouterr().err
    assert main(["tts", "--dry-run", "--json", *options]) == 0
    document = json.loads(capsys.readouterr().out)
    text = "Dois." if variant else "B."
    assert document["characters"] == len(text) and [beat["beat"] for beat in document["beats"]] == ["talk_b2"]
    assert document["unimported"] == [{"beat": "talk_b1", "file": str(root / folder / "talk_b1.wav"), "command": shlex.join(["vidgen", *command])}]
    assert main(["tts", *options]) == 0 and warned_command(capsys.readouterr().err, "talk_b1.wav") == command
    assert api.texts() == [text] and states(root, variant=variant) == ["missing", "ok"]
    caplog.clear()
    warn_audio(Project.load(root, variant=variant))
    assert caplog.messages == [warning]   # no `vidgen tts` for it

    assert main(command) == 0 and states(root, variant=variant) == ["own", "ok"]
    capsys.readouterr()
    assert main(["validate"]) == 0 and "talk_b1.wav" not in capsys.readouterr().err
    assert main(["tts", *options]) == 0 and len(api.requests) == 1


@pytest.mark.parametrize("options", [("--beat", "talk_b1"), ("--force",)])
def test_an_unimported_recording_is_voiced_over_on_request(make_project, api: FakeAPI, capsys, options) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    wav(root / "audio" / "talk_b1.wav")
    assert run(root, "--voice", "default") == 0 and api.requests == []
    assert run(root, *options) == 0 and recorded(root) == says("A.")
    capsys.readouterr()
    assert main(["validate", str(root)]) == 0 and "talk_b1.wav" not in capsys.readouterr().err   # the MP3 is newer


@pytest.mark.parametrize(("state", "wav_age", "is_waiting"), [
    ("ok", 5, True), ("ok", 20, False), ("own", 5, True), ("own", 20, False), ("empty", 20, True)])
def test_a_recording_waits_while_it_is_newer_than_the_mp3(make_project, api: FakeAPI, capsys, state: str, wav_age: int, is_waiting: bool) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    if state == "ok":
        run(root)
    else:
        put_recording(root, b"mine" if state == "own" else b"")
    set_age(root / "audio" / "talk_b1.mp3", 10)
    set_age(wav(root / "audio" / "talk_b1.wav"), wav_age)
    capsys.readouterr()
    assert run(root, "--dry-run", "--json") == 0
    document = json.loads(capsys.readouterr().out)
    assert ([entry["beat"] for entry in document["unimported"]] == ["talk_b1"]) == is_waiting and document["beats"] == []


def test_files_that_do_not_wait(make_project) -> None:
    from vidgen.tts.cache import unimported_recordings

    root = make_project(lines_config("A.", "B."))
    for name in (".takes/talk_b1.wav", ".replaced/talk_b1.wav", "talk_9.wav", "talk_b1_old.wav"):
        wav(root / "audio" / name)
    (root / "audio" / "talk_b1.wav").write_bytes(b"")
    (root / "audio" / "talk_b2.txt").write_text("B.", encoding="utf-8")
    assert unimported_recordings(Project.load(root)) == {}
    newer = set_age(wav(root / "audio" / "talk_b2.WAV"), 5)
    set_age(wav(root / "audio" / "talk_b2.flac"), 10)
    assert unimported_recordings(Project.load(root)) == {"talk_b2": newer}


def test_several_recordings_are_imported_from_the_audio_folder(make_project, monkeypatch, tmp_path: Path, mp3s, capsys) -> None:
    root = make_project(lines_config("A.", "B.", "C."))
    monkeypatch.chdir(root.parent)   # the command names the project
    (root / "audio").mkdir()
    (root / "audio" / "talk_b3.mp3").write_bytes(mp3s[0])
    assert import_from(root, root / "audio") == 1
    assert "is the video's own audio folder: no .wav, .m4a, .flac, .ogg file" in capsys.readouterr().err
    for name in ("talk_b1.wav", "talk_b2.wav", "talk_b1.ogg"):
        wav(root / "audio" / name)
    set_age(root / "audio" / "talk_b1.ogg", 0)
    set_age(root / "audio" / "talk_b3.mp3", 0)
    assert import_from(root, root / "audio", "--beat", "talk_b3") == 1 and "--beat talk_b3: no recording to import" in capsys.readouterr().err
    assert main(["validate", str(root)]) == 0
    command = warned_command(capsys.readouterr().err, "audio/talk_b1.wav, audio/talk_b2.wav are not imported")
    assert command == ["narration", "import", str(Path(root.name) / "audio"), root.name]
    assert main(command) == 0 and states(root) == ["own"] * 3 and audio_of(root)["talk_b3"] == mp3s[0]
    assert not (root / "audio" / "talk_b3.own.json").exists() and import_from(root, root / "audio") == 1


def test_importing_what_is_in_place_settles_the_file_times(make_project, capsys) -> None:
    root = make_project(lines_config("A."))
    recording = wav(root / "audio" / "talk_b1.wav")
    assert import_from(root, recording) == 0
    set_age(root / "audio" / "talk_b1.mp3", 10)   # a git clone wrote the MP3 first
    assert import_from(root, recording) == 0
    capsys.readouterr()
    assert main(["validate", str(root)]) == 0 and "talk_b1.wav" not in capsys.readouterr().err


def test_a_cold_open_waits_with_its_beat(make_project, api: FakeAPI, monkeypatch, caplog) -> None:   # noqa: F811
    from vidgen.render.pipeline import warn_audio

    root = make_project(lines_config("A.", "B.", cold_open=["talk_b1"]))
    wav(root / "audio" / "talk_b1.wav")
    monkeypatch.chdir(root)
    assert run(root) == 0 and api.texts() == ["B."]
    caplog.clear()
    warn_audio(Project.load(root))
    (warning,) = caplog.messages
    assert main(warned_command(warning, "talk_b1.wav")) == 0 and states(root) == ["own", "own", "ok"]


def test_a_hook_can_have_an_unimported_beat_voiced(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    wav(root / "audio" / "talk_b1.wav")
    write_files(root, {"extensions/all.py": """
        from vidgen.api import *

        @hook("pre_tts")
        def voice_all(ctx):
            ctx.data["beats"] = ["talk_b1"]
        """})
    assert run(root, "--json") == 0 and recorded(root) == says("A.")
    assert json.loads(capsys.readouterr().out)["unimported"] == []


def test_a_newer_recording_replaces_the_advice_to_record_again(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    put_recording(root, b"mine")
    run(root)
    set_text(root, "B.")
    set_age(root / "audio" / "talk_b1.mp3", 10)
    wav(root / "audio" / "talk_b1.wav")
    capsys.readouterr()
    assert main(["validate", str(root)]) == 0
    err = capsys.readouterr().err
    assert "talk_b1.wav is not imported" in err and "older text" not in err


def test_a_config_that_moves_to_its_own_folder_takes_the_waiting_recordings_along(make_project, api: FakeAPI, monkeypatch, capsys) -> None:   # noqa: F811
    coffee, tea = two_films(make_project, tea=lines_config("Tea.", "Thanks.", "Bye."))
    audio = coffee.parent / "audio"
    assert run(coffee) == 0
    (audio / "talk_b3.mp3").write_bytes(b"mine")
    set_age(audio / "talk_b3.mp3", 10)
    for name in ("talk_b2.wav", "talk_b3.wav"):
        wav(audio / name)
    set_age(audio / "talk_b2.mp3", 10)
    set_age(audio / "talk_b2.wav", 5)
    set_age(audio / "talk_b3.wav", 5)
    monkeypatch.chdir(coffee.parent)
    paid, before = len(api.requests), files_of(audio)
    capsys.readouterr()
    assert main(["tts", "tea.yaml", "--dry-run", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert [beat["beat"] for beat in document["beats"]] == ["talk_b1"]
    assert [entry["command"] for entry in document["unimported"]] == [f"vidgen narration import audio/talk_b{n}.wav tea.yaml" for n in (2, 3)]
    assert main(["tts", "tea.yaml"]) == 0 and api.texts()[paid:] == ["Tea."] and files_of(audio) == before
    command = warned_command(capsys.readouterr().err, "talk_b2.wav")
    assert command == ["narration", "import", "audio/tea.yaml", "tea.yaml"]
    assert audio_of(coffee.parent, "audio/tea.yaml")["talk_b3"] == b"mine"   # the video plays it until the import
    assert main(command) == 0 and states(tea) == ["ok", "own", "own"] and audio_of(coffee.parent, "audio/tea.yaml")["talk_b3"] != b"mine"
    assert main(["tts", "tea.yaml"]) == 0 and len(api.requests) == paid + 1 and "not imported" not in capsys.readouterr().err


def test_a_waiting_recording_is_imported_into_the_folder_a_config_gets(make_project, api: FakeAPI, monkeypatch, capsys) -> None:   # noqa: F811
    coffee, tea = two_films(make_project)
    run(coffee)
    for name in ("talk_b1.wav", "talk_b2.wav"):
        wav(coffee.parent / "audio" / name)
    monkeypatch.chdir(coffee.parent)
    capsys.readouterr()
    assert main(["tts", "tea.yaml", "--dry-run"]) == 0
    command = warned_command(capsys.readouterr().err, "talk_b1.wav")
    assert command == ["narration", "import", "audio", "tea.yaml"]
    assert main(command) == 0 and states(tea) == ["own", "own"] and Project.load(tea).audio_dir.name == "tea.yaml"
    assert main(["tts", "tea.yaml"]) == 0 and len(api.requests) == 2


def test_a_variant_waits_for_the_recording_it_shares_with_the_base(make_project, api: FakeAPI, monkeypatch, capsys, caplog) -> None:   # noqa: F811
    from vidgen.render.pipeline import warn_audio

    root = make_project(translated("pt", base=("A.", "B.", "C."), lines=("A.", "Dois.", "C.")) | {"cold_open": ["talk_b1"]})
    monkeypatch.chdir(root)
    assert run(root, "--variant", "pt", "--beat", "talk_b3") == 0   # current: it does not wait
    for name in ("talk_b1.wav", "talk_b2.wav", "talk_b3.wav"):
        wav(root / "audio" / name)
    capsys.readouterr()
    assert main(["tts", "--variant", "pt"]) == 0 and api.texts() == ["C.", "Dois."]
    assert warned_command(capsys.readouterr().err, "talk_b1.wav is not imported") == ["narration", "import", "audio/talk_b1.wav"]
    assert main(["validate"]) == 0 and capsys.readouterr().err.count("talk_b1.wav") == 1   # not again for the variant
    caplog.clear()
    warn_audio(Project.load(root, variant="pt"))
    (warning,) = caplog.messages
    assert main(warned_command(warning, "talk_b1.wav")) == 0
    assert main(["tts", "--variant", "pt"]) == 0 and len(api.requests) == 2
    assert states(root, variant="pt") == ["own", "own", "ok", "ok"]
    assert audio_of(root, "audio/pt")["talk_b1"] == audio_of(root)["talk_b1"]


def test_a_variant_does_not_wait_for_another_line_of_the_base(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = make_project(translated("pt"))
    wav(root / "audio" / "talk_b1.wav")
    assert run(root, "--variant", "pt") == 0 and api.texts() == ["Um.", "Dois."] and "not imported" not in capsys.readouterr().err


def test_readback_and_script_name_a_waiting_recording(make_project, monkeypatch, capsys) -> None:
    from vidgen.pronunciation import Pronunciation
    from vidgen.readback import _beats_with_audio, beat_suggestions, compare_beat
    from vidgen.stt import Transcript

    root = make_project(lines_config("A.", "B."))
    wav(root / "audio" / "talk_b1.wav")
    monkeypatch.chdir(root)
    command = "vidgen narration import audio/talk_b1.wav"
    _, skipped, imports = _beats_with_audio(Project.load(root), ())
    assert skipped == [("talk_b1", f"not imported yet (run `{command}`, free)"), ("talk_b2", "no audio (run `vidgen tts`)")]
    stale = compare_beat("talk", "talk_b1", Pronunciation([]).apply("One two."), Transcript("One."), "en")
    stale.audio = "stale"
    assert f"run `{command}` and readback again" in beat_suggestions(stale, imports["talk_b1"])[0]
    assert main(["script"]) == 0
    page = capsys.readouterr().out
    assert "Beats: 2 (1 recorded by you but not imported yet, 1 not recorded yet)" in page and "estimated, recorded by you but not imported yet" in page


# ----- recordings follow their lines ---------------------------------------------------------------


def record_lines(root: Path, *audio: bytes, folder: str = "audio") -> None:
    """Put ``audio`` in place as the author's recordings of the first beats, and have them marked."""
    (root / folder).mkdir(parents=True, exist_ok=True)
    for n, recording in enumerate(audio, start=1):
        (root / folder / f"talk_b{n}.mp3").write_bytes(recording)
    render_marks(root)


def render_marks(config: Path, **load: Any) -> None:
    """Mark the new recordings, as ``vidgen render`` does."""
    tts_run.mark_new_recordings(Project.load(config, **load))


def rewrite(root: Path, *texts: str, **overrides: Any) -> None:
    edit(root, lambda d: d.update(lines_config(*texts, **overrides)))


def set_records(root: Path, folder: str = "audio") -> dict[str, str]:
    """Beat id -> the text its marker has."""
    return {path.name.removesuffix(".own.json"): marker(root, path.name.removesuffix(".own.json"), folder)["text"] for path in (root / folder).glob("*.own.json")}


@pytest.fixture
def abc(make_project, api: FakeAPI) -> Path:   # noqa: F811
    """A video whose three lines the author recorded."""
    root = make_project(lines_config("A.", "B.", "C."))
    record_lines(root, b"a", b"b", b"c")
    assert set_records(root) == {"talk_b1": "A.", "talk_b2": "B.", "talk_b3": "C."}
    return root


def test_recordings_follow_an_inserted_a_deleted_and_a_restored_line(abc: Path, api: FakeAPI, monkeypatch, capsys, caplog) -> None:   # noqa: F811
    from vidgen.render.pipeline import warn_audio

    timings = align(abc, "A.", b"a").read_bytes()
    rewrite(abc, "New.", "A.", "B.", "C.")
    monkeypatch.chdir(abc)
    before = files_of(abc / "audio")
    warning = "your recordings moved with their lines (talk_b1.mp3 is now talk_b2, talk_b2.mp3 is now talk_b3, talk_b3.mp3 is now talk_b4); `vidgen tts` puts them there for free, and voices only lines without a recording"
    assert main(["validate"]) == 0 and warning in (err := capsys.readouterr().err) and "older text" not in err
    caplog.clear()
    warn_audio(Project.load(abc))
    assert [message.partition(" - ")[0] for message in caplog.messages] == ["audio made for another text or voice: talk_b1", warning]
    assert main(["tts", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "would move your recording talk_b1.mp3 to talk_b2.mp3\n" in out and "dry run: 1 beat(s) to generate, 4 characters; 0 up to date" in out
    assert "keep" not in out and files_of(abc / "audio") == before

    assert main(["tts"]) == 0 and "moved your recording talk_b3.mp3 to talk_b4.mp3\n" in capsys.readouterr().out
    assert audio_of(abc) == {"talk_b1": b"MP3:New.", "talk_b2": b"a", "talk_b3": b"b", "talk_b4": b"c"} and states(abc) == ["ok", "own", "own", "own"]
    assert (abc / "audio" / "talk_b2.align.json").read_bytes() == timings and not (abc / "audio" / "talk_b1.align.json").exists()
    assert [path.name for path in (abc / "audio" / ".replaced").iterdir()] == [".gitignore"]

    rewrite(abc, "A.", "B.", "C.")
    assert main(["tts", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert [(move["beat"], Path(move["from"]).name) for move in document["moved"]] == [("talk_b1", "talk_b2.mp3"), ("talk_b2", "talk_b3.mp3"), ("talk_b3", "talk_b4.mp3")]
    assert audio_of(abc) == {"talk_b1": b"a", "talk_b2": b"b", "talk_b3": b"c"} and set_records(abc) == {"talk_b1": "A.", "talk_b2": "B.", "talk_b3": "C."}

    rewrite(abc, "B.", "C.")
    assert main(["tts"]) == 0 and "kept the old talk_b1.mp3 in audio/.replaced/\n" in capsys.readouterr().out
    assert audio_of(abc) == {"talk_b1": b"b", "talk_b2": b"c"}
    rewrite(abc, "A.", "B.", "C.")
    assert main(["tts"]) == 0 and "to talk_b1.mp3" in capsys.readouterr().out
    assert audio_of(abc) == {"talk_b1": b"a", "talk_b2": b"b", "talk_b3": b"c"} and api.texts() == ["New."]


def test_recordings_move_before_the_key_is_asked_for(abc: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    rewrite(abc, "New.", "A.", "B.", "C.")
    assert run(abc) == 1 and "ELEVENLABS_API_KEY" in capsys.readouterr().err
    assert audio_of(abc) == {"talk_b2": b"a", "talk_b3": b"b", "talk_b4": b"c"}


def test_an_edited_line_does_not_stop_the_others(abc: Path, api: FakeAPI) -> None:   # noqa: F811
    rewrite(abc, "New.", "A.", "Edited.", "C.")
    run(abc)
    assert audio_of(abc) == {"talk_b1": b"MP3:New.", "talk_b2": b"a", "talk_b3": b"MP3:Edited.", "talk_b4": b"c"}
    assert [copy.read_bytes() for copy in (abc / "audio" / ".replaced").glob("*.mp3")] == [b"b"]


def test_a_named_beat_is_voiced_after_the_moves(abc: Path, api: FakeAPI) -> None:   # noqa: F811
    rewrite(abc, "New.", "A.", "B.", "C.")
    assert run(abc, "--beat", "talk_b2") == 0
    assert audio_of(abc) == {"talk_b2": b"MP3:A.", "talk_b3": b"b", "talk_b4": b"c"} and api.texts() == ["A."]
    assert [copy.read_bytes() for copy in (abc / "audio" / ".replaced").glob("*.mp3")] == [b"a"]


@pytest.mark.parametrize("texts, expected", [
    (("New.", "Yes.", "B.", "Yes."), {"talk_b2": b"y1", "talk_b3": b"b", "talk_b4": b"y2"}),
    (("B.", "Yes."), {"talk_b1": b"y1", "talk_b2": b"b", "talk_b3": b"y2"}),   # which one was deleted?
    (("Yes.", "Yes.", "B."), {"talk_b1": b"y1", "talk_b2": b"y2", "talk_b3": b"b"}),
])
def test_a_repeated_line(make_project, api: FakeAPI, texts, expected) -> None:   # noqa: F811
    root = make_project(lines_config("Yes.", "B.", "Yes."))
    record_lines(root, b"y1", b"b", b"y2")
    rewrite(root, *texts)
    run(root)
    assert {beat_id: audio for beat_id, audio in audio_of(root).items() if not audio.startswith(b"MP3:")} == expected


def test_vidgens_takes_beside_moved_recordings_are_not_paid_for_again(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(lines_config("A.", "B.", "C."))
    run(root, "--beat", "talk_b2")
    for beat_id in ("talk_b1", "talk_b3"):
        (root / "audio" / f"{beat_id}.mp3").write_bytes(beat_id.encode())
    run(root)
    rewrite(root, "New.", "A.", "B.", "C.")
    run(root)
    assert audio_of(root) == {"talk_b1": b"MP3:New.", "talk_b2": b"talk_b1", "talk_b3": b"MP3:B.", "talk_b4": b"talk_b3"}
    assert api.texts() == ["B.", "New."]


def test_an_interrupted_move_is_finished_by_the_next_run(abc: Path, api: FakeAPI, monkeypatch) -> None:   # noqa: F811
    align(abc, "A.", b"a")
    (abc / "audio" / "talk_b3.wav").write_bytes(b"wav c")
    os.utime(abc / "audio" / "talk_b3.wav", (1, 1))
    rewrite(abc, "C.", "A.", "Edited.")
    start, project = files_of(abc / "audio"), Project.load(abc)
    shutil.copytree(abc / "audio", abc / "start")

    def interrupted_at(step: int) -> bool:
        """Whether the moves stopped before their file operation ``step``."""
        count = 0

        def counted(operation):
            def call(*args: Any, **kwargs: Any) -> Any:
                nonlocal count
                count += 1
                if count == step:
                    raise KeyboardInterrupt
                return operation(*args, **kwargs)
            return call

        with monkeypatch.context() as patch:
            patch.setattr("vidgen.fileio.os.replace", counted(os.replace))
            patch.setattr(Path, "unlink", counted(Path.unlink))
            try:
                with tts_run.locked_audio_folder(project, False, lambda line: None):
                    return False
            except KeyboardInterrupt:
                return True

    def moved_files() -> dict[str, bytes]:
        return {name: data for name, data in files_of(abc / "audio").items() if not name.endswith(".tmp")}

    assert not interrupted_at(0)
    final = moved_files()
    assert audio_of(abc) == {"talk_b1": b"c", "talk_b2": b"a"} and b"b" in final.values() and "talk_b2.align.json" in final
    step = 1
    while True:
        shutil.rmtree(abc / "audio")
        shutil.copytree(abc / "start", abc / "audio")
        if not interrupted_at(step):
            break
        kept = set(files_of(abc / "audio").values())
        assert {data for name, data in start.items() if name.endswith((".mp3", ".wav"))} <= kept, step
        assert not interrupted_at(0) and moved_files() == final, step
        step += 1
    assert step > 20 and api.requests == []


def test_a_recording_saved_after_an_interrupted_move_stays(abc: Path, api: FakeAPI, lock) -> None:   # noqa: F811
    rewrite(abc, "New.", "A.", "B.", "C.")
    with lock("talk_b3.mp3"):
        assert run(abc) == 1
    (abc / "audio" / "talk_b3.mp3").write_bytes(b"a new take of B")
    run(abc)
    assert audio_of(abc) == {"talk_b1": b"MP3:New.", "talk_b2": b"a", "talk_b3": b"a new take of B", "talk_b4": b"c"}
    assert [copy.read_bytes() for copy in (abc / "audio" / ".replaced").glob("*.mp3")] == [b"b"]


@pytest.fixture
def backed_up(make_project, api: FakeAPI) -> Callable[..., Path]:   # noqa: F811
    """A function that makes ``video.yaml`` with ``texts`` and its copy ``video_old.yaml``, whose first
    ``recorded`` lines the author recorded (as ``rec A.``) and vidgen voiced the others."""
    def make(*texts: str, recorded: int = 3, **overrides: Any) -> Path:
        root = make_project(lines_config(*texts, **overrides))
        make_project(lines_config(*texts, output="old", **overrides), name="video_old.yaml")
        record_lines(root, *(f"rec {text}".encode() for text in texts[:recorded]))
        run(root)
        api.requests.clear()
        return root
    return make


def voiced(root: Path, api: FakeAPI, capsys, *options: str) -> list[str]:   # noqa: F811
    """What a run bills, which is what its dry run said; the shared folder stays as it is."""
    before = files_of(root / "audio")
    capsys.readouterr()
    assert run(root, "--dry-run", "--json", *options) == 0
    planned = json.loads(capsys.readouterr().out)["paid_characters"]
    assert not (root / "audio" / "video.yaml").exists() and api.requests == []
    assert run(root, *options) == 0
    assert files_of(root / "audio") == before and planned == sum(map(len, api.texts()))
    return api.texts()


def says_each(*texts: str) -> dict[str, bytes]:
    """The audio of beats that say ``texts``: the author's, or vidgen's for a line with ``!``."""
    return {f"talk_b{n}": (b"MP3:" if "!" in text else b"rec ") + text.encode() for n, text in enumerate(texts, start=1)}


@pytest.mark.parametrize("before, after", [
    (("A.", "B.", "C."), ("A.", "New!", "B.", "C.")),
    (("A.", "B.", "C."), ("A.", "C.")),
    (("A.", "B.", "C."), ("New!", "C.", "A.")),
    (("A.", "B.", "Voiced!"), ("New!", "A.", "B.", "Voiced!")),
])
def test_recordings_follow_their_lines_when_another_config_has_them(backed_up, api: FakeAPI, capsys, before, after) -> None:   # noqa: F811
    root = backed_up(*before, recorded=sum("!" not in text for text in before))
    rewrite(root, *after)
    assert voiced(root, api, capsys) == [text for text in after if text == "New!"]
    assert audio_of(root, "audio/video.yaml") == says_each(*after) and audio_of(root) == says_each(*before)
    api.requests.clear()
    assert run(root) == run(root / "video_old.yaml") == 0 and api.requests == []
    assert audio_of(root) == says_each(*before) and not (root / "audio" / "video_old.yaml").exists()


def test_a_deleted_line_that_returns_in_the_configs_own_folder_is_free(backed_up, api: FakeAPI) -> None:   # noqa: F811
    root = backed_up("A.", "B.", "C.")
    for texts in (("A.", "C."), ("A.",), ("A.", "B.", "C.")):
        rewrite(root, *texts)
        assert run(root) == 0 and api.requests == []
    assert audio_of(root, "audio/video.yaml") == says_each("A.", "B.", "C.") == audio_of(root)


def test_validate_render_and_tts_say_where_shared_recordings_go(backed_up, monkeypatch, capsys, caplog) -> None:
    from vidgen.render.pipeline import warn_audio

    root = backed_up("A.", "B.", "C.")
    monkeypatch.chdir(root)
    rewrite(root, "A.", "C.")
    caplog.clear()
    warn_audio(Project.load(root))
    assert len(caplog.messages) == 1 and "talk_b3.mp3 is now talk_b2" in caplog.messages[0]
    rewrite(root, "A.", "New!", "B.", "C.")
    moved = "your recordings moved with their lines (talk_b2.mp3 is now talk_b3, talk_b3.mp3 is now talk_b4); `vidgen tts` puts them there for free"
    capsys.readouterr()
    assert main(["validate"]) == 0 and moved in capsys.readouterr().err
    caplog.clear()
    warn_audio(Project.load(root))
    assert [message.split(" - ")[0] for message in caplog.messages[:-1]] == ["audio/talk_b2.mp3 speaks video_old.yaml's line, not this film's"]
    assert moved in caplog.messages[-1]
    assert main(["tts"]) == 0
    assert "audio/talk_b2.mp3 is video_old.yaml's narration; video.yaml's goes to audio/video.yaml/ (lines already" in capsys.readouterr().out


def test_an_own_line_that_changes_does_not_leave_the_shared_folder(backed_up, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = backed_up("A.", "B.", "C.")
    rewrite(root, "A.", "B, reworded.", "C.")
    capsys.readouterr()
    assert run(root) == 0 and "talk_b2: your recording says an older text" in capsys.readouterr().err
    assert api.requests == [] and not (root / "audio" / "video.yaml").exists()


def test_a_new_take_of_a_cold_open_line_does_not_leave_the_shared_folder(backed_up, api: FakeAPI) -> None:   # noqa: F811
    root = backed_up("A.", "B.", recorded=2, cold_open=["talk_b2"])
    (root / "audio" / "talk_b2.mp3").write_bytes(b"a new take")
    assert run(root) == 0 and api.requests == []
    assert audio_of(root)["cold_open_talk_b2"] == b"a new take" and not (root / "audio" / "video.yaml").exists()


def test_variants_leave_the_shared_folder_together(backed_up, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = backed_up("A.", "B.", "C.", variants={"tall": {"format": {"width": 90, "height": 160}}})
    rewrite(root, "A.", "New!", "B.", "C.")
    assert voiced(root, api, capsys, "--variant", "tall") == ["New!"]
    assert run(root) == 0 and api.texts() == ["New!"]
    assert states(root) == states(root, variant="tall") == ["own", "ok", "own", "own"]


def test_a_hook_that_adds_a_shared_recording_is_billed_as_planned(backed_up, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = backed_up("A.", "B.", "C.")
    rewrite(root, "A.", "New!", "B.", "C.")
    hook = "from vidgen.api import hook\n\n\n@hook('pre_tts')\ndef add(ctx):\n    ctx.data['beats'].append('talk_b3')\n"
    write_files(root, {"extensions/add.py": hook})
    assert voiced(root, api, capsys) == ["New!", "B."]


@pytest.mark.parametrize("beat_id, text", [("talk_b2", "New!"), ("talk_b3", "B.")])
def test_a_named_beat_of_a_config_that_leaves_the_shared_folder(backed_up, api: FakeAPI, capsys, beat_id: str, text: str) -> None:   # noqa: F811
    root = backed_up("A.", "B.", "C.")
    rewrite(root, "A.", "New!", "B.", "C.")
    assert voiced(root, api, capsys, "--beat", beat_id) == [text]
    assert audio_of(root, "audio/video.yaml") == {"talk_b1": b"rec A.", "talk_b3": b"rec B.", "talk_b4": b"rec C.", beat_id: b"MP3:" + text.encode()}


def test_the_limit_counts_what_a_config_that_leaves_the_shared_folder_bills(backed_up, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = backed_up("A.", "B.", recorded=2, cold_open=["talk_b2"])
    rewrite(root, "A.", "New!", "B.", cold_open=["talk_b3"])
    assert run(root, "--max-chars", "3") == 1 and api.requests == [] and not (root / "audio" / "video.yaml").exists()
    assert voiced(root, api, capsys, "--max-chars", "4") == ["New!"]
    assert audio_of(root, "audio/video.yaml") == says_each("A.", "New!", "B.") | {"cold_open_talk_b3": b"rec B."}


def test_a_variant_copies_the_right_line_before_the_base_has_moved_it(make_project, api: FakeAPI) -> None:   # noqa: F811
    root = make_project(translated("pt", base=("A.", "B."), lines=("A.", "Dois.")))
    record_lines(root, b"a", b"b")
    edit(root, lambda d: [scene["beats"].insert(0, {"text": "New."}) for scene in (d["scenes"][0], d["variants"]["pt"]["scenes"][0])])
    run(root, "--variant", "pt")
    assert audio_of(root, "audio/pt") == {"talk_b1": b"MP3:New.", "talk_b2": b"a", "talk_b3": b"MP3:Dois."}
    run(root)
    assert audio_of(root) == {"talk_b1": b"MP3:New.", "talk_b2": b"a", "talk_b3": b"b"} and api.texts() == ["New.", "Dois."]
    assert states(root, variant="pt") == ["ok", "own", "ok"]


def test_a_cold_open_copies_its_line_after_the_move(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    root = make_project(lines_config("A.", "B.", cold_open=["talk_b2"]))
    record_lines(root, b"a", b"b")
    run(root)
    rewrite(root, "New.", "A.", "B.", cold_open=["talk_b3"])
    assert run(root, "--dry-run") == 0 and "dry run: 2 beat(s) to generate, 4 characters" in capsys.readouterr().out
    run(root)
    audio = audio_of(root)
    assert audio["talk_b3"] == audio["cold_open_talk_b3"] == b"b" and api.texts() == ["New."]


def test_a_file_the_moved_recording_was_imported_from_does_not_wait_for_the_new_line(make_project, api: FakeAPI, monkeypatch) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    wav(root / "audio" / "talk_b1.wav")
    assert import_from(root, root / "audio") == 0
    rewrite(root, "New.", "A.")
    recording = audio_of(root)["talk_b1"]
    run(root)
    assert audio_of(root) == {"talk_b1": b"MP3:New.", "talk_b2": recording} and not (root / "audio" / "talk_b1.wav").exists()
    assert len(list((root / "audio" / ".replaced").glob("talk_b1-*.wav"))) == 1


def test_importing_the_new_line_moves_the_others_first(make_project, tmp_path: Path, mp3s, capsys) -> None:
    root = make_project(lines_config("A."))
    takes = tmp_path / "takes"
    takes.mkdir()
    (takes / "talk_b1.mp3").write_bytes(mp3s[0])
    assert import_from(root, takes) == 0
    rewrite(root, "New.", "A.")
    capsys.readouterr()
    assert import_from(root, takes) == 0   # its name is that of the new line now
    assert "talk_b1.mp3 is your recording of another line, so it is not imported" in capsys.readouterr().err
    assert audio_of(root) == {"talk_b2": mp3s[0]}
    (takes / "talk_b1.mp3").write_bytes(mp3s[1])
    assert import_from(root, takes) == 0 and audio_of(root) == {"talk_b1": mp3s[1], "talk_b2": mp3s[0]}


def test_what_does_not_follow_a_line(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    """Files renamed by hand, and beats with an ``id:``."""
    root = make_project(lines_config("A.", "B."))
    record_lines(root, b"a", b"b")
    rewrite(root, "New.", "A.", "B.")
    audio = root / "audio"
    (audio / "talk_b2.mp3").rename(audio / "talk_b3.mp3")
    (audio / "talk_b1.mp3").rename(audio / "talk_b2.mp3")
    run(root)
    assert audio_of(root) == {"talk_b1": b"MP3:New.", "talk_b2": b"a", "talk_b3": b"b"} and "moved" not in capsys.readouterr().out

    def set_beats(*beats: tuple[str, str]) -> None:
        edit(root, lambda d: d["scenes"][0].update(beats=[{"id": beat_id, "text": text} for beat_id, text in beats]))

    set_beats(("one", "A."), ("two", "B."))
    for beat_id in ("one", "two"):
        (audio / f"{beat_id}.mp3").write_bytes(beat_id.encode())
    render_marks(root)
    set_beats(("one", "B."), ("two", "A."))
    assert states(root) == ["own", "own"] and tts.audio_status(Project.load(root))[0].text_changed


@pytest.mark.parametrize("record", ['{"foo": 1}', '{"moves": ["talk_b2"], "left": 3}', "{"])
def test_a_damaged_record_of_begun_moves_does_not_stop_the_next(abc: Path, api: FakeAPI, record: str) -> None:   # noqa: F811
    (abc / "audio" / ".replaced").mkdir()
    (abc / "audio" / ".replaced" / "moves.json").write_text(record, encoding="utf-8")
    rewrite(abc, "A.", "New.", "B.", "C.")
    assert main(["validate", str(abc)]) == 0 and run(abc) == 0
    assert audio_of(abc) == {"talk_b1": b"a", "talk_b2": b"MP3:New.", "talk_b3": b"b", "talk_b4": b"c"}


def test_recordings_follow_their_lines_to_the_configs_own_folder(make_project, api: FakeAPI, capsys) -> None:   # noqa: F811
    video, tea = two_films(make_project, lines_config("Hello.", scene="intro"), lines_config("A.", "B.", "C."))
    root = video.parent
    run(video)
    for beat_id, audio in {"talk_b1": b"a", "talk_b2": b"b", "talk_b3": b"c"}.items():
        (root / "audio" / f"{beat_id}.mp3").write_bytes(audio)
    render_marks(tea)
    scenes = lines_config("Hi.", scene="intro")["scenes"] + lines_config("B.", "C.")["scenes"]   # intro_b1 is video.yaml's
    make_project(lines_config() | {"scenes": scenes}, name="tea.yaml")
    capsys.readouterr()
    assert run(tea, "--dry-run") == 0 and "dry run: 1 beat(s) to generate, 3 characters" in capsys.readouterr().out
    assert run(tea) == 0 and api.texts() == ["Hello.", "Hi."]
    assert audio_of(root, "audio/tea.yaml") == {"intro_b1": b"MP3:Hi.", "talk_b1": b"b", "talk_b2": b"c"}
    assert audio_of(root) == {"intro_b1": b"MP3:Hello.", "talk_b1": b"a", "talk_b2": b"b", "talk_b3": b"c"}


def test_a_render_does_not_mark_what_a_finished_run_has_just_voiced(make_project, api: FakeAPI, monkeypatch) -> None:   # noqa: F811
    root = make_project(lines_config("A."))
    put_recording(root, b"mine")
    lock_audio = tts_run._audio_lock

    def lock_after_the_other_run(*args: Any, **kwargs: Any) -> Any:
        monkeypatch.setattr(tts_run, "_audio_lock", lock_audio)
        run(root, "--beat", "talk_b1")
        return lock_audio(*args, **kwargs)

    monkeypatch.setattr(tts_run, "_audio_lock", lock_after_the_other_run)
    render_marks(root)
    assert audio_of(root) == {"talk_b1": b"MP3:A."} and states(root) == ["ok"]


def test_a_render_marks_only_a_recording_whose_line_is_certain(make_project, api: FakeAPI) -> None:   # noqa: F811
    video, _ = two_films(make_project, lines_config("A.", "Same.", "C."), lines_config("B.", "Same.", "C."))
    root = video.parent
    run(video, "--beat", "talk_b3")
    (root / "audio" / "talk_b3.mp3").write_bytes(b"saved over vidgen's")
    record_lines(root, b"a", b"same")
    assert set_records(root) == {"talk_b2": "Same."}
