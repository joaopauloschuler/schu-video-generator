"""Takes follow their shots (:mod:`vidgen.videogen.take_moves`): which takes were made for another shot,
moving or copying them with their picks, interruptions, and no payment while moves are pending. Clips are
a few bytes, except where the mock provider makes them. Nothing is sent or paid."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import minimal_config
from test_videogen_compose import CATALOG, clip

from vidgen import cli
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.pipeline import warn_takes
from vidgen.videogen import take_moves
from vidgen.videogen.mock import MockOpenRouter, MockVideoProvider
from vidgen.videogen.shots import project_shots
from vidgen.videogen.take_moves import check_takes, move_takes, take_warnings
from vidgen.videogen.takes import add_take, chosen_take, load_picks, pick_take, takes_of
from vidgen.videogen.workflow import run_shots, status_lines

MODEL = "google/veo-3.1-lite"


def beat(text: str, prompt: str = "", **shot: Any) -> dict[str, Any]:
    return {"text": text, "generated_shot": {"kind": "establishing", "model": MODEL, "prompt": prompt, **shot}}


DOOR, ROAD, SEA = beat("He opens the door.", "a man opens a red door"), beat("She walks away.", "a woman on a road"), beat("The sea is calm.", "waves at dusk.")
RAIN = beat("It rains all day.", "rain on a window")


def write(root: Path, *beats: dict[str, Any], name: str = "video.yaml", **config: Any) -> Project:
    root.mkdir(parents=True, exist_ok=True)
    data = minimal_config(format={"width": 90, "height": 160, "fps": 5}, videogen={"provider": "mock", "budget_usd": 1.0},
                          scenes=[{"id": "a", "type": "text_card", "params": {"text": "x"}, "beats": list(beats)}], **config)
    (root / name).write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return Project.load(root / name)


def keep(project: Project, shot: str, number: int = 1, *, folder: str = "", old: bool = False, **info: Any) -> Path:
    """A take of ``shot`` as it is now; ``old``: from before ``made_for``, with the prompt in the clip's record."""
    path = project.root / "takes" / (folder or shot) / f"{number}.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    key = f"{folder or shot}-{number}"
    path.write_bytes(f"clip {key}".encode())
    record: dict[str, Any] = {"shot": folder or shot, "take": number, "key": key, "model": MODEL, "provider": "openrouter", "qa": {}, **info}
    if old:
        prompt = next(s.prompt for s in project_shots(project, None) if s.id == shot)
        asset = project.root / "assets" / "generated_video" / f"{key}.json"
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_text(json.dumps({"request": {"prompt": prompt}}), encoding="utf-8")
    else:
        record["made_for"] = take_moves.made_for(project, shot)
    path.with_suffix(".json").write_text(json.dumps(record), encoding="utf-8")
    path.with_name(f"{number}.contact.png").write_bytes(b"sheet")
    return path


def clips(root: Path) -> dict[str, str]:
    """``<folder>/<n>`` -> what the clip holds."""
    return {f"{p.parent.name}/{p.stem}": p.read_text().removeprefix("clip ") for p in sorted((root / "takes").glob("*/*.mp4"))}


def shown(root: Path, *shots: str) -> list[str | None]:
    return [take.path.read_text().removeprefix("clip ") if (take := chosen_take(root, shot)) else None for shot in shots]


def moved(project: Project) -> list[str]:
    lines: list[str] = []
    move_takes(project, lines.append)
    return lines


@pytest.mark.parametrize("old", [False, True])
def test_takes_and_picks_follow_after_a_beat_is_inserted(tmp_path: Path, caplog: pytest.LogCaptureFixture, old: bool) -> None:
    project = write(tmp_path, DOOR, ROAD)
    keep(project, "a_b1", old=old)
    keep(project, "a_b2", old=old)
    pick_take(tmp_path, "a_b1", "1", ["a_b1"])
    assert take_warnings(project) == [] and moved(project) == []

    project = write(tmp_path, RAIN, DOOR, ROAD)
    first, second = take_warnings(project)
    assert first == ('shot a_b1 shows take 1, which was made for shot a_b2 ("He opens the door."): run `vidgen generate move-takes` (free) '
                     "to put the takes back on their shots")
    assert "made for shot a_b3" in second and first in cli.validate_warnings(project)
    warn_takes(project)   # what a render logs
    assert first in caplog.messages
    lines, doc = status_lines(project, CATALOG)
    assert f"warning: {first}" in lines and doc["misplaced_takes"][0] == {"shot": "a_b1", "take": 1, "made_for": "a_b2"}

    assert moved(project) == ["moved take 1 of shot a_b1 to shot a_b2 (now take 2, picked)", "moved take 1 of shot a_b2 to shot a_b3 (now take 1)"]
    assert clips(tmp_path) == {"a_b2/2": "a_b1-1", "a_b3/1": "a_b2-1"} and load_picks(tmp_path) == {"a_b2": 2}
    (take,) = takes_of(tmp_path, "a_b2")
    assert (take.info["shot"], take.info["take"], take.contact.is_file()) == ("a_b2", 2, True)
    assert not (tmp_path / "takes" / "a_b1").exists() and not (tmp_path / "takes" / "moves.json").exists()
    assert take_warnings(project) == [] and moved(project) == []


def test_a_deleted_lines_take_stays_and_a_renamed_id_is_followed(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, ROAD, {"id": "end", **SEA})
    for shot in ("a_b1", "a_b2", "end"):
        keep(project, shot)
    pick_take(tmp_path, "a_b1", "1", ["a_b1"])
    project = write(tmp_path, ROAD, {"id": "last", **SEA})
    texts = take_warnings(project)
    assert len(texts) == 3 and [t for t in texts if t.startswith("take 1 of shot")] == texts[1:]   # also the clips that wait under an old id
    assert any("take 1 of shot end was made for shot last" in line for line in status_lines(project, CATALOG)[0])
    moved(project)
    assert clips(tmp_path) == {"a_b1/1": "a_b1-1", "a_b1/2": "a_b2-1", "last/1": "end-1"}
    assert shown(tmp_path, "a_b1", "last") == ["a_b2-1", "end-1"] and check_takes(project).warnings == []


def test_swapped_beats_and_a_clip_paid_later(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, ROAD)
    keep(project, "a_b1")
    keep(project, "a_b2")
    project = write(tmp_path, ROAD, DOOR)
    keep(project, "a_b1", 2)   # made for the new line: it stays, and stays shown although a newer number comes
    moved(project)
    assert clips(tmp_path) == {"a_b1/2": "a_b1-2", "a_b1/3": "a_b2-1", "a_b2/2": "a_b1-1"}
    assert shown(tmp_path, "a_b1", "a_b2") == ["a_b1-2", "a_b1-1"] and load_picks(tmp_path) == {"a_b1": 2}


def test_words_decide_between_shots(tmp_path: Path) -> None:
    same = [beat("One.", "a harbour"), beat("Two.", "a harbour"), beat("Three.", "a harbour")]
    project = write(tmp_path, *same)
    keep(project, "a_b1", old=True)
    moved(project := write(tmp_path, RAIN, *same))
    assert clips(tmp_path) == {"a_b2/1": "a_b1-1"}   # a repeated prompt: the line tells them apart

    quiet = {"line": False}
    project = write(tmp_path / "quiet", beat("One.", "a quay", **quiet))
    keep(project, "a_b1")
    assert take_warnings(write(tmp_path / "quiet", beat("Edited.", "a quay", **quiet))) == []   # only the narration changed
    project = write(tmp_path / "quiet", RAIN, beat("Edited.", "a quay", **quiet))
    assert check_takes(project).moves[0].target == "a_b2"   # the only shot with its prompt
    project = write(tmp_path / "quiet", RAIN, beat("Edited.", "a quay", **quiet), beat("Edited too.", "a quay", **quiet))
    (check,) = check_takes(project).misplaced
    assert check.made_for is None and "made with another prompt or line" in check.text()


def test_unknown_mock_and_unplaced_takes(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, {**ROAD, "generated_shot": {**ROAD["generated_shot"], "place": False}})
    keep(project, "a_b1").with_suffix(".json").unlink()
    keep(project, "a_b2", provider="mock")
    project = write(tmp_path, RAIN, DOOR, ROAD)
    assert [m.target for m in check_takes(project).moves] == ["a_b3"]   # nothing is known of the other one
    project = write(tmp_path, RAIN, *({**b, "generated_shot": {**b["generated_shot"], "place": False}} for b in (SEA, ROAD)))
    assert take_warnings(project) == [] and [m.shot for m in check_takes(project).misplaced] == ["a_b2"]
    assert take_warnings(Project.load(tmp_path, draft=True)) == []


def test_an_edited_prompt_warns_until_its_take_is_picked_again(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    keep(write(tmp_path, DOOR), "a_b1", old=True)
    styled = write(tmp_path, DOOR, style_sheet={"palette": "warm"})
    assert take_warnings(styled) == []
    project = write(tmp_path, beat(DOOR["text"], "a man closes a red door"))
    assert take_warnings(project) == ["shot a_b1 shows take 1, made with another prompt or line than the shot has now: look at it; "
                                      "`vidgen generate pick --shot a_b1 --take 1` keeps it, or make a new take"]
    assert status_lines(project, CATALOG)[1]["misplaced_takes"] == [{"shot": "a_b1", "take": 1, "made_for": None}]
    assert cli.main(["generate", "move-takes", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("nothing to move\nwarning: shot a_b1 shows take 1")
    assert cli.main(["generate", "pick", str(tmp_path), "--shot", "a_b1", "--take", "1"]) == 0
    assert take_warnings(project) == []
    edited = project.config.scenes[0].beats[0]
    project = write(tmp_path, RAIN, beat(edited.text, "a man closes a red door"))
    moved(project)   # it follows the words it was kept for
    assert clips(tmp_path) == {"a_b2/1": "a_b1-1"} and load_picks(tmp_path) == {"a_b2": 1}


def test_two_variants_can_keep_the_same_take(tmp_path: Path) -> None:
    scene = {"id": "a", "type": "text_card", "params": {"text": "x"}, "beats": [beat("He opens it.", DOOR["generated_shot"]["prompt"])]}
    keep(write(tmp_path, DOOR, variants={"alt": {"scenes": [scene]}}), "a_b1")
    base, variant = Project.load(tmp_path), Project.load(tmp_path, variant="alt")
    assert take_warnings(base) == [] and len(take_warnings(variant)) == 1
    assert cli.main(["generate", "pick", str(tmp_path), "--variant", "alt", "--shot", "a_b1", "--take", "1"]) == 0
    assert take_warnings(base) == [] == take_warnings(variant)


def test_odd_files_stop_nothing_else(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR)
    keep(project, "a_b1", continues=["odd"])
    old = keep(project, "a_b1", folder="gone").with_suffix(".json")
    (tmp_path / "takes" / "picks.json").write_text('{"a_b1": [1]}', encoding="utf-8")
    old.write_text("{", encoding="utf-8")
    project = write(tmp_path, RAIN, DOOR)
    assert ["cannot read" in text for text in take_warnings(project)] == [False, True]
    lines: list[str] = []
    run_shots(write(tmp_path, DOOR), catalog=CATALOG, out=lines.append)   # that folder is of no shot
    assert lines
    assert moved(project) == ["moved take 1 of shot a_b1 to shot a_b2 (now take 1)"] and moved(project) == []
    assert old.read_text(encoding="utf-8") == "{"


def test_a_backup_of_a_take_stays_where_it_is(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR)
    keep(project, "a_b1")
    shutil.copytree(tmp_path / "takes" / "a_b1", tmp_path / "takes" / "a_b1_old")
    assert moved(project) == [] == check_takes(project).misplaced


def test_all_parts_move_or_none(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, ROAD)
    keep(project, "a_b1", folder="a_b1_p1")
    unread = keep(project, "a_b1", folder="a_b1_p2").with_suffix(".json")
    keep(project, "a_b2")
    record = unread.read_text(encoding="utf-8")
    unread.unlink()
    project = write(tmp_path, RAIN, DOOR, ROAD)
    assert [m.source for m in check_takes(project).moves] == ["a_b2"]
    unread.write_text(record, encoding="utf-8")
    moved(project)
    assert clips(tmp_path) == {"a_b2_p1/1": "a_b1_p1-1", "a_b2_p2/1": "a_b1_p2-1", "a_b3/1": "a_b2-1"}
    assert not (tmp_path / "takes" / "a_b2").exists()   # it would hide the parts


def test_parts_do_not_go_where_whole_takes_stay(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, SEA)
    keep(project, "a_b1", folder="a_b1_p1")
    keep(project, "a_b2")
    project = write(tmp_path, RAIN, DOOR)   # the sea is gone: its take has no other shot
    lines = check_takes(project).warnings
    assert check_takes(project).moves == [] and any("shot a_b2, which they were made for, would have both whole takes and parts" in line for line in lines)


def test_none_goes_along_only_with_all_takes(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, ROAD)
    keep(project, "a_b1")
    keep(project, "a_b2")
    pick_take(tmp_path, "a_b1", "none", ["a_b1"])
    project = write(tmp_path, RAIN, DOOR, ROAD)
    assert check_takes(project).picks == {"a_b2": "none"}
    keep(project, "a_b1", 2)
    assert check_takes(project).picks == {"a_b1": "none"}


def test_a_take_that_comes_to_a_shot_without_a_picture_says_so(tmp_path: Path) -> None:
    keep(write(tmp_path, DOOR, ROAD), "a_b1")
    pick_take(tmp_path, "a_b2", "none", ["a_b2"])
    assert moved(write(tmp_path, RAIN, DOOR)) == ["moved take 1 of shot a_b1 to shot a_b2 (now take 1, not shown: none is picked)"]


def test_continues_follows_the_take(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, ROAD)
    keep(project, "a_b1")
    keep(project, "a_b2", continues={"shot": "a_b1", "take": 1, "frames": 9})
    moved(write(tmp_path, RAIN, DOOR, ROAD))
    assert takes_of(tmp_path, "a_b3")[0].info["continues"] == {"shot": "a_b2", "take": 2, "frames": 9}


@pytest.mark.parametrize("user", ["config", "variant", "clip scene", "inset"])
def test_a_take_another_config_uses_is_copied_once(tmp_path: Path, user: str) -> None:
    keep(write(tmp_path, DOOR), "a_b1")
    path = "takes/a_b1/1.mp4"
    films = {"clip scene": {"scenes": [{"id": "a", "type": "video_clip", "params": {"path": path}, "beats": [{"text": "x"}]}]},
             "inset": {"overlays": [{"type": "picture_in_picture", "clips": {"a": path}}]}}
    variants = {"short": {"scenes": [{"id": "a", "type": "text_card", "params": {"text": "x"}, "beats": [DOOR]}]}} if user == "variant" else {}
    project = write(tmp_path, RAIN, DOOR, variants=variants)
    if user == "config":
        write(tmp_path, DOOR, name="video_old.yaml")
    elif user in films:
        (tmp_path / "film.yaml").write_text(yaml.safe_dump(minimal_config(**films[user])), encoding="utf-8")
    label = {"config": "video_old.yaml", "variant": "video.yaml (variant short)", "clip scene": "film.yaml", "inset": "film.yaml"}[user]
    assert moved(project) == [f"copied take 1 of shot a_b1 to shot a_b2 (now take 1) ({label} still shows it there)"]
    assert clips(tmp_path) == {"a_b1/1": "a_b1-1", "a_b2/1": "a_b1-1"}
    check = check_takes(project)
    assert moved(project) == [] == check.moves and "keeps it (or --take none), or make a new take" in check.warnings[0]


def test_a_translated_variant_shows_the_bases_takes(tmp_path: Path) -> None:
    project = write(tmp_path, DOOR, variants={"pt": {"language": "pt", "translations": "translations/pt.yaml"}})
    keep(project, "a_b1")
    (tmp_path / "translations").mkdir()
    (tmp_path / "translations" / "pt.yaml").write_text(yaml.safe_dump({"entries": {"scenes.a.beats.a_b1.text": {"source": DOOR["text"], "text": "Ele abre a porta."}}}), encoding="utf-8")
    variant = Project.load(tmp_path, variant="pt")
    assert variant.config.scenes[0].beats[0].text == "Ele abre a porta." and take_warnings(variant) == []


STEPS = ["_write_record", "replace_file", "write_picks", "remove_file"]


@pytest.mark.parametrize("copied", [False, True])
def test_an_interrupted_move_is_finished_by_the_next_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, copied: bool) -> None:
    def prepare(folder: str) -> Project:
        project = write(tmp_path / folder, DOOR, ROAD)
        keep(project, "a_b1")
        keep(project, "a_b2", continues={"shot": "a_b1", "take": 1})
        pick_take(project.root, "a_b1", "1", ["a_b1"])
        if copied:
            write(tmp_path / folder, DOOR, name="old.yaml")
        return write(tmp_path / folder, RAIN, DOOR, ROAD)

    def state(root: Path) -> dict[str, bytes]:
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "takes").rglob("*") if p.is_file()}

    whole = prepare("whole")
    moved(whole)
    stops = 0
    while True:
        project, calls = prepare(f"stop{stops}"), 0

        def stopping(real: Any) -> Any:
            def call(*args: Any, **kwargs: Any) -> Any:
                nonlocal calls
                result = real(*args, **kwargs)
                calls += 1
                if calls == stops + 1:
                    raise KeyboardInterrupt
                return result
            return call

        with monkeypatch.context() as patch:
            for name in [*STEPS, "write_bytes_atomic", "write_text_atomic"]:
                patch.setattr(take_moves, name, stopping(getattr(take_moves, name)))
            try:
                moved(project)
                break
            except KeyboardInterrupt:
                pass
        if (project.root / "takes" / "moves.json").is_file():
            with pytest.raises(VidgenError, match=r"takes/moves.json: moving takes was interrupted; run `vidgen generate move-takes` to finish \(free\)"):
                load_picks(project.root)
            assert "was interrupted" in take_warnings(project)[0]
            with pytest.raises(VidgenError, match="was interrupted"):
                run_shots(project, pay=True, catalog=CATALOG, provider=MockVideoProvider(MockOpenRouter()), out=lambda line: None)
        moved(project)
        assert state(project.root) == state(whole.root), f"stopped after file operation {stops + 1}"
        stops += 1
    assert stops > 8


def test_a_paid_run_refuses_while_takes_wait_to_be_moved(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = write(tmp_path, DOOR)
    keep(project, "a_b1")
    pick_take(tmp_path, "a_b1", "1", ["a_b1"])
    project = write(tmp_path, RAIN, DOOR, SEA)
    api = MockOpenRouter()
    with pytest.raises(VidgenError, match=r"^not paying: these takes were made for other shots \(nothing was sent or paid\): a_b1 take 1 \(made for a_b2\); "
                                          r"run `vidgen generate move-takes` first \(free\)$"):
        run_shots(project, pay=True, catalog=CATALOG, provider=MockVideoProvider(api), shot_ids=["a_b2"], out=lambda line: None)
    assert api.requests == []
    lines: list[str] = []
    run_shots(project, catalog=CATALOG, shot_ids=["a_b1"], out=lines.append)   # a dry run says so and goes on
    assert "which was made for shot a_b2" in lines[0]
    assert "shot a_b1: take 1 is picked, so a new take shows only after `vidgen generate pick --shot a_b1 --take N` (or auto)" in lines
    after = write(tmp_path, RAIN, DOOR, {**SEA, "generated_shot": {**SEA["generated_shot"], "first_frame": "last_of:a_b1"}})
    with pytest.raises(VidgenError, match="a_b1 take 1"):   # the shot it starts from
        run_shots(after, pay=True, catalog=CATALOG, provider=MockVideoProvider(api), shot_ids=["a_b3"], out=lines.append)
    project = write(tmp_path, RAIN, DOOR, SEA)
    lines.clear()
    run_shots(project, catalog=CATALOG, shot_ids=["a_b3"], out=lines.append)
    assert not any("made for" in line or "is picked" in line for line in lines)
    assert cli.main(["generate", "move-takes", str(tmp_path), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["moves"] == [{"from": "a_b1", "take": 1, "to": "a_b2", "new_take": 1, "copied": False}] and (doc["action"], doc["warnings"]) == ("move-takes", [])
    assert cli.main(["generate", "move-takes", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "nothing to move: every take shown was made for its shot\n"
    assert cli.main(["generate", "move-takes", str(tmp_path), "--pay"]) != 0


def test_a_new_take_records_what_it_was_made_for(tmp_path: Path) -> None:
    project = write(tmp_path / "proj", DOOR)
    source = clip(tmp_path, "good", seconds=1.0)

    def add(**kwargs: Any) -> Any:
        return add_take(project.root, "a_b1", source, key="k1", model=MODEL, provider="mock", job_id=None, cost=None, length=1.0, width=90, height=160, **kwargs)[0]

    assert "made_for" not in add().info
    add(made_for=take_moves.made_for(project, "a_b1"))   # the take is there: its record gets it
    assert takes_of(project.root, "a_b1")[0].info["made_for"] == {"prompt": "a man opens a red door", "line": "He opens the door."}
