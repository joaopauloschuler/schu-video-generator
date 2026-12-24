"""The ``side_notes`` overlay: its column per format, when each note appears, its checks per scene,
translation, and a tiny render."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_overlays import BULLETS, FPS, NARRATION, objects_of, render
from test_picture_in_picture import TALL, WIDE, Drawn, silent
from vidgen import extensions
from vidgen.cli import project_problems
from vidgen.overlays import RESERVE_GAP, mobject_region
from vidgen.project import Project
from vidgen.regions import Region

THREE = ["Cost grows with size", {"text": "Quality levels off", "icon": "check"}, "Pick the middle one"]
PIXEL = 8 / 180   # units, in both frames


def own_notes(notes: Sequence[Any] = THREE, **options: Any) -> dict[str, Any]:
    """The overlay as a scene adds it for itself (it is named by its key there)."""
    return {"type": "side_notes", "notes": list(notes), **options}


def takeaways(notes: Sequence[Any] = THREE, **options: Any) -> dict[str, Any]:
    return own_notes(notes, id="takeaways", **options)


def spoken(sid: str = "b", beats: int = 3, **extra: Any) -> dict[str, Any]:
    return {"id": sid, "type": "bullets", "params": BULLETS, "beats": [{"text": f"This is line {k} for the captions."} for k in range(1, beats + 1)], **extra}


def notes_project(make_project: Any, overlays: Sequence[dict[str, Any]], scenes: Sequence[dict[str, Any]] | None = None, size: tuple[int, int] = WIDE,
                  **config: Any) -> Project:
    return Project.load(make_project(minimal_config(scenes=[spoken()] if scenes is None else list(scenes), overlays=list(overlays), narration=NARRATION,
                                                    format={"width": size[0] * 4, "height": size[1] * 4}, **config)))


def problems(project: Project) -> list[str]:
    return [str(p) for p in project_problems(project) if "overlays" in p.location]


def parts(drawn: Drawn) -> tuple[Region, Region, list[Any]]:
    """The boxes of the reserved column and of all that stands in it, and the note rows ``(marker, text)``."""
    (column, heading), *rows = drawn.layer.mobjects[drawn.layer.overlays.index(drawn.overlays["takeaways"])].submobjects
    boxes = [mobject_region(m) for m in (*heading, *rows)]
    shown = Region(min(b.x0 for b in boxes), min(b.y0 for b in boxes), max(b.x1 for b in boxes), max(b.y1 for b in boxes))
    return mobject_region(column), shown, rows   # type: ignore[return-value]


# ----- its place -------------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [WIDE, TALL])
@pytest.mark.parametrize("side", ["right", "left"])
def test_the_column_keeps_clear_of_captions_and_holds_the_notes(make_project: Any, size: tuple[int, int], side: str) -> None:
    drawn = Drawn(notes_project(make_project, [takeaways(heading="Remember", side=side), {"type": "captions"}], size=size), "b", size)
    area, captions = drawn.safe, drawn.boxes["captions"]
    column, shown, rows = parts(drawn)
    assert drawn.boxes["takeaways"] == column and drawn.overlays["takeaways"].reserves   # the whole column, from the first frame
    assert captions is not None and column.y0 >= captions.y1 + RESERVE_GAP - PIXEL and column.y1 == pytest.approx(area.y1)
    if size == WIDE:
        assert column.width == pytest.approx(0.36 * area.width)
        assert (column.x1, area.x1) == pytest.approx((area.x1, column.x1)) if side == "right" else column.x0 == pytest.approx(area.x0)
    else:
        assert (column.x0, column.x1) == pytest.approx((area.x0, area.x1)) and column.height == pytest.approx(0.36 * area.height)
    assert column.x0 - 1e-6 <= shown.x0 and shown.x1 <= column.x1 + 1e-6 and column.y0 - 1e-6 <= shown.y0 and shown.y1 <= column.y1 + 1e-6
    lefts = [text.get_left()[0] for _, text in rows]
    assert lefts == pytest.approx([lefts[0]] * 3) and all(marker.get_right()[0] < lefts[0] for marker, _ in rows)


def cap_heights(drawn: Drawn) -> list[float]:
    """The height of every note's first letter (a capital)."""
    return [text[0][0].height for _, text in parts(drawn)[2]]


@pytest.mark.slow
def test_long_notes_share_one_smaller_size(make_project: Any, caplog: pytest.LogCaptureFixture) -> None:
    short = cap_heights(Drawn(notes_project(make_project, [takeaways(["He", "Ha", "Hi"])]), "b"))
    long = cap_heights(Drawn(notes_project(make_project, [takeaways(["He " + "is here again " * 8, "Ha", "Hi"], width=0.2)]), "b"))
    word = cap_heights(Drawn(notes_project(make_project, [takeaways(["Hexakosioihexekontahexa", "Ha", "Hi"], width=0.3)]), "b"))
    for heights in (short, long, word):
        assert heights == pytest.approx([heights[0]] * 3, rel=0.02)
    assert max(long[0], word[0]) < short[0] and not caplog.records


@pytest.mark.slow
@pytest.mark.parametrize(("size", "notes"), [(WIDE, ["Here we go " + "again and again " * 9] * 3), (TALL, ["Here we go"] * 6)])
def test_notes_that_cannot_fit_are_scaled_with_a_warning(make_project: Any, caplog: pytest.LogCaptureFixture, size: tuple[int, int], notes: list[str]) -> None:
    beats = [spoken(beats=6)]
    with caplog.at_level(logging.WARNING):
        drawn = Drawn(notes_project(make_project, [takeaways(notes, width=0.2, heading="Remember all of this")], beats, size, shorts=size == TALL), "b", size)
    column, shown, _ = parts(drawn)
    assert "does not fit" in caplog.text and shown.height <= column.height + PIXEL


# ----- time ------------------------------------------------------------------------------------------


def test_when_each_note_appears(make_project: Any) -> None:
    """At its position's beat, or at seconds, a beat id or a word: all from the scene's start in the video."""
    notes = ["At beat one", "At beat two", {"text": "Seconds", "at": 0.75}, {"text": "Beat", "at": "b_b3"}, {"text": "Word", "at": "b_b2@captions"}]
    overlay = Drawn(notes_project(make_project, [], [silent("a"), spoken(overlays={"takeaways": own_notes(notes)})]), "b").overlays["takeaways"]
    slot = overlay.context.scene
    one, two, seconds, beat, word = (start - slot.start for start in overlay._starts)
    starts = [b.start for b in slot.beats]
    assert slot.start == pytest.approx(3.0) and overlay.interval() == (slot.start, slot.cut)
    assert (one, two, seconds, beat) == pytest.approx((starts[0], starts[1], 0.75, starts[2]))
    assert starts[1] + 0.3 < word < slot.beats[1].end


def test_a_note_fades_in_and_stays(make_project: Any) -> None:
    drawn = Drawn(notes_project(make_project, [takeaways([{"text": "One", "at": 1.0}, {"text": "Two", "at": 2.0}], heading="Remember")]), "b")
    overlay, end = drawn.overlays["takeaways"], drawn.overlays["takeaways"].context.scene.cut
    assert overlay.pieces == 3
    before, during, after, last = (overlay.state(t) for t in (1.0, 1.2, 1.4, end - 1 / FPS))
    assert before == (1.0, None, None) and after == (1.0, 1.0, None) and last == (1.0, 1.0, 1.0)
    assert during == (1.0, pytest.approx(0.5), None)   # type: ignore[comparison-overlap]
    assert [overlay.settled(s) for s in (before, during, after, last)] == [True, False, True, True]   # type: ignore[arg-type]
    assert drawn.rgba(0.0)[:, :, 3].any() and drawn.rgba(1.4)[:, :, 3].sum() > drawn.rgba(1.2)[:, :, 3].sum() > drawn.rgba(0.0)[:, :, 3].sum()


def test_a_note_after_the_scenes_end_is_reported(make_project: Any, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        Drawn(notes_project(make_project, [takeaways(["One", {"text": "Two", "at": 50}])]), "b")
    (record,) = caplog.records
    assert record.getMessage().startswith("scene 'b': side note 'Two' never appears: its at: 50.0 is after the scene's end (")


# ----- validation ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("overlay", "problem"), [
    (takeaways(), None),
    (takeaways([{"text": "A", "at": "b_b2"}, {"text": "B", "at": "@line#2"}, {"text": "C", "at": 1}, {"text": "D", "at": 0}]), None),
    ({"type": "side_notes"}, "overlays[0].notes: Field required"),
    (takeaways([]), "overlays[0].notes: List should have at least 1 item"),
    (takeaways(["x"] * 7), "overlays[0].notes: List should have at most 6 items"),
    (takeaways(width=0.6), "overlays[0].width: Input should be less than or equal to 0.5"),
    (takeaways([*THREE, "Four"]), "overlays[0].notes[3]: scene 'b' has 3 beats, so this note has no beat to appear at; give it at:"),
    (takeaways(["A", {"text": "B", "at": "nope"}]), "overlays[0].notes[1].at: scene 'b' has no beat 'nope' (beats: b_b1, b_b2, b_b3)"),
    (takeaways(["A", {"text": "B", "at": "@zebra"}]), "overlays[0].notes[1].at: scene 'b' does not say \"zebra\" ("),
    (takeaways(["A", {"text": "B", "at": -1}]), "overlays[0].notes[1].at: at must not be negative"),
    (takeaways(["A", {"text": "B", "icon": "no-such-icon"}]), "overlays[0].notes[1].icon: "),
])
def test_validation(make_project: Any, overlay: dict[str, Any], problem: str | None) -> None:
    found = problems(notes_project(make_project, [overlay]))
    assert found == [] if problem is None else len(found) == 1 and found[0].startswith(problem), found


def test_each_scene_is_checked_with_its_own_notes(make_project: Any) -> None:
    def found(**one_beat: Any) -> list[str]:
        return problems(notes_project(make_project, [takeaways()], [spoken("a"), spoken("b", beats=1, **one_beat)]))

    text = "scene 'b' has 1 beat, so this note has no beat to appear at; give it at:"
    assert found() == [f"overlays[0].notes[1]: {text}", f"overlays[0].notes[2]: {text}"]
    assert found(overlays={"takeaways": {"notes": ["Only one"]}}) == found(overlays={"takeaways": False}) == []
    assert found(overlays={"takeaways": {"notes": ["One", "Two"]}}) == [f"scenes[1].overlays.takeaways.notes[1]: {text}"]
    longer = {"notes": [*THREE, "Four"]}   # fits its own scene, not the other one
    assert problems(notes_project(make_project, [takeaways()], [spoken("a"), spoken("b", beats=4, overlays={"takeaways": longer})])) == []


def test_a_word_in_a_scene_without_beats(make_project: Any) -> None:
    """The message is shared with ``lower_third``."""
    lower = {"type": "lower_third", "name": "Ada", "at": "@word"}
    scene = {**silent("a"), "overlays": {"takeaways": own_notes([{"text": "A", "at": "@word"}]), "guest": lower}}
    text = "at: scene 'a' has no beats, so nothing in it says \"word\"; give seconds from the scene's start"
    assert problems(notes_project(make_project, [], [scene])) == [f"scenes[0].overlays.takeaways.notes[0].{text}", f"scenes[0].overlays.guest.{text}"]


def test_a_full_frame_scene_type_has_no_room_for_them(make_project: Any) -> None:
    end = {"id": "end", "type": "card", "params": {"design": "minimal", "title": "The end"}, "beats": [{"text": "Bye."}]}
    (found,) = problems(notes_project(make_project, [takeaways(["One"])], [spoken(), end]))
    assert found.startswith("overlays[0]: scene 'end' (type card) fills the whole frame and leaves no room for side notes; ")
    assert "`overlays: {side_notes: false}`" in found


# ----- translation, render ---------------------------------------------------------------------------


def test_the_notes_and_the_heading_are_translated(make_project: Any) -> None:
    from vidgen.translation import project_texts

    project = notes_project(make_project, [takeaways(["Plain", {"text": "Mapping", "icon": "check", "at": "@line"}], heading="Remember")])
    with extensions.project_session(project):
        texts = {item.key: item.source for item in project_texts(project)[0] if item.key.startswith("overlays")}
    assert sorted(texts.values()) == ["Mapping", "Plain", "Remember"]


@pytest.mark.slow
@pytest.mark.render
def test_bullets_are_laid_out_beside_them(make_project: Any, tmp_path: Path) -> None:
    project = notes_project(make_project, [takeaways(["One", "Two"], heading="Remember")], [spoken(beats=2)])
    scene = render(project, "b", tmp_path / "media", size=(160, 90), per_beat=1)
    shown = [[o for o in objects_of(entry, "takeaways") if o["kind"] == "text"] for entry in scene.layout]
    assert [len(texts) for texts in shown] == [2, 3]   # the heading and a note per beat
    bullets = [o for o in scene.layout[-1]["objects"] if o["kind"] == "text" and "overlay" not in o]
    assert bullets and all(o["bbox"][2] < min(n["bbox"][0] for n in shown[-1]) for o in bullets)
