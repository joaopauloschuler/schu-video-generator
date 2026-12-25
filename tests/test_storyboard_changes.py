"""`vidgen storyboard --changes`: comparing a storyboard's stills with the kept ones (synthetic PNGs)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from vidgen import jsonout, storyboard_changes
from vidgen.render.fingerprint import NOT_RENDER_INPUTS
from vidgen.sheets import SheetScene, SheetStill, _label, compose_pages, still_title
from vidgen.storyboard_changes import StoryboardChanges, change_scenes, changes_text, compare_stills, keep_stills

SIZE = (20, 10)
GREY = (90, 90, 90)


class Board:
    """The stills of a made-up video: ``draw`` replaces ``frames/`` as a render would."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.kept = root / "storyboard_previous" / "1"

    def draw(self, stills: dict[str, int], size: tuple[int, int] = SIZE) -> list[SheetScene]:
        """``{"scene/beat-k": pixels}`` (``beat-m<frame>``: mid-action) with that many red pixels each."""
        scenes: dict[str, list[SheetStill]] = {}
        for name, red in stills.items():
            path = self.root / "frames" / f"{name}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            image = Image.new("RGB", size, GREY)
            for i in range(red):
                image.putpixel((i % size[0], i // size[0]), (91, 90, 90))  # one step of red counts
            image.save(path)
            beat, _, k = path.stem.rpartition("-")
            mid = "walk_to pip" if k.startswith("m") else None
            scene_id = path.parent.name
            scenes.setdefault(scene_id, []).append(
                SheetStill(scene_id, beat, 0 if mid else int(k), 1, 1.0, 1.0, path, f"Text of {beat}.", mid=mid)
            )
        return [SheetScene(sid, "stage", i + 1, len(scenes), 0.0, 2.0, 1, tuple(found)) for i, (sid, found) in enumerate(scenes.items())]

    def compare(self, scenes: list[SheetScene], size: tuple[int, int] = SIZE, whole_video: bool = True) -> StoryboardChanges:
        return compare_stills(self.kept, scenes, size, whole_video, self.root / "changes")


@pytest.fixture
def board(tmp_path: Path) -> Board:
    return Board(tmp_path)


def names(stills: list[SheetStill]) -> list[str]:
    return [f"{s.scene_id}/{still_title(s)}" for s in stills]


def test_first_run_has_nothing_to_compare_with(board: Board) -> None:
    changes = board.compare(board.draw({"a/b1-1": 0}))
    assert changes == StoryboardChanges(baseline=False)
    assert changes_text(changes) == "changes: nothing to compare with yet; this storyboard is kept for the next --changes"


def test_changed_new_and_removed_stills_largest_change_first(board: Board) -> None:
    keep_stills(board.kept, board.draw({"a/b1-1": 0, "a/b2-1": 0, "a/b3-1": 0, "c/d1-1": 0, "c/d2-1": 0, "gone/g1-1": 0}), SIZE, True)
    scenes = board.draw({"a/b1-1": 0, "a/b2-1": 1, "a/b3-1": 5, "c/d1-1": 40, "c/n1-1": 0})
    changes = board.compare(scenes)
    assert changes.baseline and changes.compared == 4
    assert [(c.still.beat_id, c.share) for c in changes.changed] == [("d1", 0.2), ("b3", 0.025), ("b2", 0.005)]
    assert names(changes.new) == ["c/n1"] and names(changes.removed) == ["c/d2", "gone/g1"]
    assert changes_text(changes) == "changes: 3 of 4 stills changed in 2 scenes; new: n1; removed: d2, g1"

    keep_stills(board.kept, scenes, SIZE, True)   # the kept copy moves on; the before pictures stay
    with Image.open(changes.changed[0].before) as before, Image.open(changes.changed[0].still.path) as after:
        assert before.getpixel((0, 0)) == GREY != after.getpixel((0, 0))
    again = board.compare(scenes)
    assert changes_text(again) == "changes: none (5 stills compared)" and not again.removed
    assert not (board.kept / "gone").exists()


def test_mid_action_stills_match_by_their_order_in_the_beat(board: Board) -> None:
    keep_stills(board.kept, board.draw({"a/b1-m3": 0, "a/b1-m9": 10, "a/b1-1": 0}), SIZE, True)
    changes = board.compare(board.draw({"a/b1-m4": 0, "a/b1-m12": 20, "a/b1-m15": 0, "a/b1-1": 0}))
    assert changes.compared == 3
    assert [(c.still.path.name, c.before.name) for c in changes.changed] == [("b1-m12.png", "b1-m9.png")]
    assert names(changes.new) == ["a/b1 \u00bd walk_to pip"] and changes.new[0].path.name == "b1-m15.png"


def test_another_picture_size_counts_as_no_kept_copy(board: Board) -> None:
    keep_stills(board.kept, board.draw({"a/b1-1": 0, "c/d1-1": 0}), SIZE, True)
    larger = (40, 20)
    scenes = board.draw({"a/b1-1": 0}, larger)
    assert not board.compare(scenes, larger).baseline
    keep_stills(board.kept, scenes, larger, whole_video=False)
    assert not (board.kept / "c").exists()   # the old size is not mixed with the new one


def test_a_few_scenes_are_compared_and_updated_alone(board: Board) -> None:
    keep_stills(board.kept, board.draw({"a/b1-1": 0, "a/b2-1": 0, "c/d1-1": 0}), SIZE, True)
    a, c = board.draw({"a/b1-1": 1, "c/d1-1": 1})
    changes = board.compare([a], whole_video=False)
    assert [x.still.beat_id for x in changes.changed] == ["b1"] and names(changes.removed) == ["a/b2"]
    keep_stills(board.kept, [a], SIZE, whole_video=False)
    changes = board.compare([a, c])
    assert [x.still.beat_id for x in changes.changed] == ["d1"] and not changes.removed


def test_scenes_without_kept_stills_are_not_called_new(board: Board) -> None:
    a, c = board.draw({"a/b1-1": 0, "c/d1-1": 0})
    keep_stills(board.kept, [a], SIZE, whole_video=False)
    changes = board.compare([a, c])
    assert (changes.compared, changes.new, changes.uncompared) == (1, [], ["c"])
    assert changes_text(changes) == "changes: 0 of 1 still changed; scenes without kept stills, not compared: c"


@pytest.mark.parametrize("content", ["", "{", "[]", '{"width": 20, "height": 10, "stills": [{}]}'])
def test_a_damaged_index_counts_as_no_kept_stills(board: Board, content: str) -> None:
    a, c = board.draw({"a/b1-1": 0, "c/d1-1": 0})
    keep_stills(board.kept, [a, c], SIZE, True)
    (board.kept / "index.json").write_text(content, encoding="utf-8")
    assert not board.compare([a, c]).baseline
    keep_stills(board.kept, [a], SIZE, whole_video=False)
    assert board.compare([a, c]).uncompared == ["c"]


@pytest.mark.parametrize("content", [None, b"", b"\x89PNG\r\n\x1a\n" + bytes(40)])
def test_an_unreadable_kept_picture_counts_as_no_kept_stills(board: Board, content: bytes | None) -> None:
    scenes = board.draw({"a/b1-1": 0})
    keep_stills(board.kept, scenes, SIZE, True)
    kept = board.kept / "a" / "b1-1.png"
    kept.unlink() if content is None else kept.write_bytes(content)
    assert not board.compare(scenes).baseline


@pytest.mark.parametrize("whole_video", [True, False])
@pytest.mark.parametrize("failing", ["remove_tree", "_copy"])
def test_an_interrupted_update_counts_as_no_kept_stills(
    board: Board, monkeypatch: pytest.MonkeyPatch, failing: str, whole_video: bool
) -> None:
    a, c = board.draw({"a/b1-1": 0, "c/d1-1": 0})
    keep_stills(board.kept, [a, c], SIZE, True)

    def interrupt(*_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(storyboard_changes, failing, interrupt)
        keep_stills(board.kept, [a], SIZE, whole_video)
    assert not board.compare([a, c]).baseline
    keep_stills(board.kept, [a, c], SIZE, True)
    assert changes_text(board.compare([a, c])) == "changes: none (2 stills compared)"


def test_change_pages_pair_before_and_after(board: Board) -> None:
    keep_stills(board.kept, board.draw({"a/b1-1": 0, "c/d1-m2": 0}, (1000, 2)), (1000, 2), True)
    scenes = board.draw({"a/b1-1": 1, "c/d1-m2": 240}, (1000, 2))
    changes = board.compare(scenes, (1000, 2))
    laid_out = change_scenes(changes, scenes)
    assert [scene.id for scene in laid_out] == ["c", "a"]
    (page,) = compose_pages("T", "s", laid_out, (1000, 2), detail=True)
    assert [_label(still, True) for still in page.stills] == ["before", "after \u00b7 12%", "before", "after \u00b7 <0.1%"]
    assert [still_title(still) for still in page.stills[1:3]] == ["d1 \u00bd walk_to pip", "b1"]
    assert page.stills[0].path.parent == board.root / "changes" / "c"


def test_json_shape(board: Board) -> None:
    keep_stills(board.kept, board.draw({"a/b1-1": 0, "a/b2-1": 0}), SIZE, True)
    doc = jsonout._changes_json(board.compare(board.draw({"a/b1-1": 50, "a/n1-1": 0})))
    (changed,), (new,) = doc["changed"], doc["new"]
    assert (doc["baseline"], doc["compared"]) == (True, 1)
    assert set(changed) == {"scene", "beat", "k", "n", "mid", "share", "before", "after"} and changed["share"] == 0.25
    assert (new["beat"], Path(new["path"]).name) == ("n1", "n1-1.png")
    assert doc["removed"] == [{"scene": "a", "beat": "b2", "k": 1, "mid": None}] and doc["uncompared"] == []


def test_the_module_is_not_a_render_input() -> None:
    assert "storyboard_changes.py" in NOT_RENDER_INPUTS
