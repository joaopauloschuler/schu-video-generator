"""Step 459: ``video_clip`` ``continues: true`` (``vidgen.clip_join.join_continuations``): the
trims of a join where a take made with ``continue_frames: N`` continues the take before, read
from the take's record and the clips' frame rate, the default ``match_previous``, and what
loading the project refuses. Test clips are 4 s at 5 fps (20 frames); nothing is rendered."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_clip
from vidgen.cli import check_project
from vidgen.clip_join import CONTINUES_MATCH, join_continuations
from vidgen.errors import VidgenError
from vidgen.project import Project

#: With 9 continued frames of a 20-frame clip at 5 fps the previous clip plays frames 0-11.
BEFORE_END = 12 / 5
START = 1 / 5


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_clip(tmp_path_factory.mktemp("clip") / "grey.mp4", audio=False)


def shot(scene_id: str, path: str, duration: float = 4.0, **params: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": "video_clip", "duration": duration, "params": {"path": path, "region": "bleed", "fade": False, **params}}


def project_root(make_project, clip: Path, scenes: list[dict[str, Any]], record: dict[str, Any] | None = None) -> Path:
    """A project of ``scenes`` with takes ``takes/a/1.mp4`` and ``takes/b/1.mp4`` (b's record:
    ``record``, default: it continues a's take 1 from 9 frames; ``{}``: no record)."""
    root = make_project(minimal_config(scenes=scenes))
    for name in ("a", "b"):
        folder = root / "takes" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "1.mp4").write_bytes(clip.read_bytes())
    record = {"shot": "b", "take": 1, "continues": {"shot": "a", "take": 1, "frames": 9}} if record is None else record
    if record:
        (root / "takes" / "b" / "1.json").write_text(json.dumps(record), encoding="utf-8")
    return root


def params_of(project: Project, scene_id: str) -> dict[str, Any]:
    return project.scene(scene_id).params


def test_continues_sets_both_trims_and_the_follow_match(make_project, clip: Path) -> None:
    root = project_root(make_project, clip, [shot("a", "takes/a/1.mp4", BEFORE_END), shot("b", "takes/b/1.mp4", 3.8, continues=True)])
    project = Project.load(root)
    assert params_of(project, "a")["trim"] == pytest.approx([0.0, BEFORE_END])
    assert params_of(project, "b")["trim"] == pytest.approx([START, 4.0])
    assert params_of(project, "b")["match_previous"] == CONTINUES_MATCH
    assert check_project(project) == []


def test_equal_trims_an_own_match_and_shorter_outer_ends_are_kept(make_project, clip: Path) -> None:
    root = project_root(make_project, clip, [
        shot("a", "takes/a/1.mp4", BEFORE_END - 0.4, trim=[0.4, 2.400001]),             # a shorter head
        shot("b", "takes/b/1.mp4", 2.8, trim=[0.2, 3.0], match_previous=True, continues=True),   # a shorter tail
    ])
    project = Project.load(root)
    assert params_of(project, "a")["trim"] == pytest.approx([0.4, BEFORE_END])
    assert params_of(project, "b")["trim"] == pytest.approx([START, 3.0])
    assert params_of(project, "b")["match_previous"] is True


def test_wrong_trims_and_duration_are_refused(make_project, clip: Path) -> None:
    root = project_root(make_project, clip, [
        shot("a", "takes/a/1.mp4", 4.0, trim=[0, 2.6]),
        shot("b", "takes/b/1.mp4", continues=True, trim=[0, 4]),
    ])
    with pytest.raises(VidgenError) as caught:
        Project.load(root)
    text = str(caught.value)
    assert "scenes[0].params.trim: ends at 2.6 s, but the next clip takes over at 2.400000 s" in text
    assert "scenes[0].duration: 4 s, but the clip plays 2.400000 s up to the join" in text
    assert "scenes[1].params.trim: starts at 0 s, but this clip continues the clip before from its frame 1: 0.200000 s" in text


@pytest.mark.parametrize(("record", "expected"), [
    ({}, "the take's record 1.json is not next to the clip"),
    ({"shot": "b", "take": 1}, "names no frames it continues"),
    ({"continues": {"shot": "a", "take": 1, "frames": 1}}, "names no frames it continues"),
    ({"continues": {"shot": "a", "take": 2, "frames": 9}}, "the take continues takes/a/2.mp4 (its record says so), but the scene before ('a') shows takes/a/1.mp4"),
])
def test_a_take_that_is_not_a_continuation_is_refused(make_project, clip: Path, record: dict[str, Any], expected: str) -> None:
    root = project_root(make_project, clip, [shot("a", "takes/a/1.mp4", BEFORE_END), shot("b", "takes/b/1.mp4", continues=True)], record)
    with pytest.raises(VidgenError, match="scenes\\[1\\].params.continues") as caught:
        Project.load(root)
    assert expected in str(caught.value)


def test_the_scene_before_must_be_a_clip_played_at_speed_one(make_project, clip: Path) -> None:
    card = {"id": "card", "type": "title", "duration": 2, "params": {"title": "T"}}
    for scenes, expected in (
        ([shot("b", "takes/b/1.mp4", continues=True)], "the first scene has no scene before it to continue"),
        ([card, shot("b", "takes/b/1.mp4", continues=True)], "the scene before ('card') is a title, not a video_clip"),
        ([shot("a", "takes/a/1.mp4", BEFORE_END, speed=2), shot("b", "takes/b/1.mp4", continues=True)], "scenes[0].params.speed: a clip of a continues: join plays at speed 1"),
    ):
        root = project_root(make_project, clip, scenes)
        with pytest.raises(VidgenError) as caught:
            Project.load(root)
        assert expected in str(caught.value)


def test_a_film_without_continues_is_left_as_written(make_project, clip: Path) -> None:
    root = project_root(make_project, clip, [shot("a", "takes/a/1.mp4", trim=[0, 3.0]), shot("b", "takes/b/1.mp4", trim=[0.3, 4.0], match_previous=True)])
    project = Project.load(root)
    assert join_continuations(root, project.config)[0] is project.config
    assert params_of(project, "a")["trim"] == [0, 3.0] and params_of(project, "b")["trim"] == [0.3, 4.0]
