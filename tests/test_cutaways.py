"""The ``cutaways`` overlay: its options and the planned times ``validate`` checks, what is drawn
when, the push, captions, fingerprints, what ``lint`` makes of the scene under it, and a render."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import av
import numpy as np
import pytest
from manim import tempconfig
from PIL import Image

from conftest import clip_frame_index, minimal_config, write_clip
from test_lint import fake_render, shape, text
from test_overlays import BULLETS, FPS, NARRATION, objects_of, render
from test_picture_in_picture import TALL, WIDE, Drawn, silent
from test_timing_lint import activity, beat, play, run
from vidgen import extensions, registry
from vidgen.activity import MotionTrack, activity_document
from vidgen.cli import _clip_names, project_problems
from vidgen.lint import lint_project
from vidgen.overlays import RESERVE_GAP, mobject_region
from vidgen.pictures import push_box
from vidgen.project import Project
from vidgen.regions import safe_area
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.worker import scene_layout_path
from vidgen.scenes.cutaways import PUSH
from vidgen.videoplan import VideoPlan

RED, GREEN, BLUE = (220, 30, 30), (30, 200, 60), (40, 60, 230)


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """2 s at 5 frames per second, frame ``n`` a grey that tells ``n`` (``clip_frame_index``)."""
    return write_clip(tmp_path_factory.mktemp("clip") / "port.mp4", seconds=2.0).read_bytes()


def talk(**extra: Any) -> dict[str, Any]:
    """Two beats of 2 s, each followed by 0.2 s of pad: one two ... at 0.25 s a word."""
    return {"id": "s", "type": "bullets", "params": BULLETS,
            "beats": [{"text": "one two three drought five six seven eight"}, {"text": "one two three doubled five six seven eight"}], **extra}


def photo(**options: Any) -> dict[str, Any]:
    return {"path": "pics/dry.png", "at": 0.5, "seconds": 1.0, **options}


def port(**options: Any) -> dict[str, Any]:
    return {"path": "pics/port.mp4", "at": 0.5, "seconds": 1.0, **options}


def cut_project(make_project: Any, items: Sequence[dict[str, Any]], scenes: Sequence[dict[str, Any]] | None = None, *, clip: bytes = b"", overlays: Sequence[dict[str, Any]] = (),
                **config: Any) -> Project:
    """A project whose last scene has the ``items``. The picture is 90 x 30: a red, a green and a blue square."""
    scenes = [dict(s) for s in (scenes or [talk()])]
    scenes[-1]["overlays"] = {"broll": {"type": "cutaways", "items": list(items)}}
    root = make_project(minimal_config(scenes=scenes, overlays=list(overlays), narration=NARRATION, **config))
    (root / "pics").mkdir(exist_ok=True)
    pixels = np.zeros((30, 90, 3), dtype=np.uint8)
    pixels[:, :30], pixels[:, 30:60], pixels[:, 60:] = RED, GREEN, BLUE
    Image.fromarray(pixels).save(root / "pics" / "dry.png")
    if clip:
        (root / "pics" / "port.mp4").write_bytes(clip)
    return Project.load(root)


def problems(project: Project) -> list[str]:
    return [str(p).removeprefix("scenes[0].overlays.broll.") for p in project_problems(project) if ".overlays.broll" in p.location]


# ----- options and times -----------------------------------------------------------------------------


@pytest.mark.parametrize(("item", "problem"), [
    (photo(), None),
    (photo(at="@drought", seconds=2.2, focus=[0.5, 0.3], caption="Minas Gerais, 2021"), None),
    (photo(at="s_b2", seconds=None, until="@doubled+0.4s"), None),
    (port(at="s_b2", seconds=None, until="@doubled", start=1), None),
    (port(seconds=2.2), None),   # its last frame holds for a moment
    (photo(at=4.0, seconds=60), None),   # it goes at the scene's end
    (photo(seconds=None), "items[0]: give seconds (how long it stays) or until (when the scene comes back)"),
    (photo(until="s_b2"), "items[0]: give seconds (how long it stays) or until (when the scene comes back), not both"),
    (photo(start=1), "items[0]: start: where a clip starts playing; a picture has none"),
    (port(motion="push"), "items[0]: motion: push zooms in on a picture; a clip moves by itself"),
    (photo(at=-1), "items[0].at: at must not be negative"),
    (photo(seconds=None, until="@"), "items[0].until: '@': which word?"),
    (photo(focus=[0.5, 30]), "items[0].focus[1]: Input should be less than or equal to 1"),
    (photo(path="pics/no.png"), "items[0].path: file not found: pics/no.png"),
    (photo(path="pics/a.svg"), "items[0].path: pics/a.svg is an .svg, and this overlay draws pixels"),
    (port(path="pics/no.mp4"), "items[0].path: file not found: pics/no.mp4"),
    (photo(at="s_b9"), "items[0].at: scene 's' has no beat 's_b9' (beats: s_b1, s_b2)"),
    (photo(at="@draught"), "items[0].at: scene 's' does not say \"draught\" (words like it: drought)"),
    (photo(seconds=None, until="@halved"), "items[0].until: scene 's' does not say \"halved\""),
    (photo(at="s_b2", seconds=None, until="@drought"), "items[0].until: @drought (0.7 s) is not after at: s_b2 (2.2 s) (estimated: no narration yet)"),
    (photo(at=30), "items[0].at: 30.0 is 30.0 s into scene 's', which lasts "),
    (port(start=2.5), "items[0].start: pics/port.mp4 is only 2.0 s long"),
    (port(start=1, seconds=2), "items[0].path: pics/port.mp4 has 1.0 s left from start: 1, but the cutaway lasts 2.0 s; make it shorter"),
])
def test_validation(make_project: Any, clip: bytes, item: dict[str, Any], problem: str | None) -> None:
    found = problems(cut_project(make_project, [item], clip=clip))
    assert found == [] if problem is None else len(found) == 1 and found[0].startswith(problem), found


def test_one_cutaway_at_a_time(make_project: Any) -> None:
    found = problems(cut_project(make_project, [photo(at="s_b2"), photo(at=1.5), photo(at=0.5)]))   # the last two follow each other
    assert found == ["items[0]: two cutaways at once: items[0] (2.2-3.2 s) starts before items[1] (1.5-2.5 s) ends (estimated: no narration yet)"]
    voiceless = problems(cut_project(make_project, [photo(), photo()], [silent("s")]))
    assert len(voiceless) == 1 and voiceless[0].endswith("ends")   # a silent scene's times are no estimate


def test_it_belongs_to_one_scene(make_project: Any) -> None:
    project = cut_project(make_project, [photo()], [silent("a"), silent("b")], overlays=[{"type": "cutaways", "items": [photo(at=1)]}])
    (found,) = [str(p) for p in project_problems(project)]
    assert found == "overlays[0]: cutaways belong to one scene, and this overlay is drawn on 2: write them under that scene's overlays:"


def test_an_unreadable_recording_is_one_problem(make_project: Any) -> None:
    project = cut_project(make_project, [photo()])
    project.audio_dir.mkdir(exist_ok=True)
    (project.audio_dir / "s_b1.mp3").write_bytes(b"no sound")
    found = project_problems(Project.load(project.root))
    assert [p.location for p in found] == ["scenes[0].beats[0]"]


def test_a_cut_leaves_out_the_cutaways_of_its_missing_beats(make_project: Any, caplog: pytest.LogCaptureFixture) -> None:
    items = [photo(at="@drought"), photo(at="s_b2"), photo(at=1.2, seconds=None, until="@drought#2")]
    base = [photo(at="@drought"), photo(at="s_b2")]
    root = cut_project(make_project, base, variants={"short": {"cut": {"scenes": [{"scene": "s", "beats": ["s_b2"]}]}}}).root
    assert problems(Project.load(root)) == problems(Project.load(root, variant="short")) == []
    with caplog.at_level(logging.WARNING, "vidgen.scenes.cutaways"):
        drawn = Drawn(Project.load(root, variant="short"), "s")
    assert drawn.overlays["broll"].hidden_spans() == [(0.0, 1.0)]
    assert len(caplog.messages) == 1 and "cutaway pics/dry.png is left out: at: scene 's' does not say \"drought\"" in caplog.messages[0]
    assert problems(cut_project(make_project, items)) == ["items[2].until: scene 's' says \"drought\" once, so there is no #2"]
    one = cut_project(make_project, base[:1], variants={"short": {"cut": {"scenes": [{"scene": "s", "beats": ["s_b2"]}]}}}).root
    assert Drawn(Project.load(one, variant="short"), "s").overlays == {}   # none left


# ----- what shows when -------------------------------------------------------------------------------


def middle(drawn: Drawn, seconds: float) -> tuple[int, ...]:
    pixels = drawn.rgba(seconds)
    return tuple(int(v) for v in pixels[pixels.shape[0] // 2, pixels.shape[1] // 2])


def test_a_picture_covers_the_frame_from_a_word_to_the_next_beat(make_project: Any) -> None:
    drawn = Drawn(cut_project(make_project, [photo(at="@drought", seconds=None, until="s_b2")]), "s")
    overlay = drawn.overlays["broll"]
    ((start, end),) = overlay.hidden_spans()
    assert 0.5 < start < 1.0 and end == pytest.approx(2.2)
    assert middle(drawn, start - 0.1)[3] == middle(drawn, 2.2)[3] == 0
    for t in (start + 0.1, 2.1):
        pixels = drawn.rgba(t)
        assert pixels[..., 3].min() == 255 and np.abs(pixels[:, 90:-90, :3].astype(int) - GREEN).max() <= 3   # the middle square, as high as the frame
    assert not overlay.reserves and Drawn(cut_project(make_project, [photo()]), "s").layer.overlays[0].config.reserve is None


def test_a_clip_plays_from_its_start_and_holds_its_last_frame(make_project: Any, clip: bytes) -> None:
    drawn = Drawn(cut_project(make_project, [port(start=1, seconds=1.2)], clip=clip), "s")
    shown = [middle(drawn, t) for t in (0.4, 0.5, 0.6, 0.7, 1.4, 1.6, 1.7)]
    assert [None if p[3] == 0 else clip_frame_index(p[0]) for p in shown] == [None, 5, 5, 6, 9, 9, None]
    drawn.layer.close()


def test_a_fade_comes_in_and_goes_but_not_into_the_next_scene(make_project: Any) -> None:
    drawn = Drawn(cut_project(make_project, [photo(at=0.5, seconds=1.5, enter="fade"), photo(at=2.2, seconds=9, enter="fade")], [silent("s")]), "s")
    opacity = [middle(drawn, t)[3] for t in (0.5, 0.6, 0.8, 1.5, 1.9, 2.0, 2.2, 2.6, 2.9)]
    assert opacity[0] == opacity[5] == opacity[6] == 0 and opacity[2] == opacity[3] == opacity[7] == opacity[8] == 255
    assert 0 < opacity[1] < 128 and 0 < opacity[4] < 128
    overlay = drawn.overlays["broll"]
    states = [drawn.layer.states(round(t * FPS))[0] for t in (0.6, 1.0)]
    assert [overlay.settled(s) for s in states] == [False, True]
    assert overlay.hidden_spans() == [pytest.approx((0.8, 1.7)), pytest.approx((2.467, 3.0), abs=1e-3)]   # a third of a short one


def test_push_box_keeps_the_focus_in_its_place() -> None:
    assert push_box((0.5, 0.3), 1.0) == (0, 0, 1, 1)
    left, top, right, bottom = push_box((0.5, 0.3), 1.25)
    assert (right - left, bottom - top) == pytest.approx((0.8, 0.8))
    assert ((0.5 - left) / 0.8, (0.3 - top) / 0.8) == pytest.approx((0.5, 0.3))
    assert push_box((0, 1), 2.0) == (0, 0.5, 0.5, 1)


@pytest.mark.parametrize("motion", ["push", "none"])
def test_a_push_moves_in_slowly(make_project: Any, motion: str) -> None:
    """The edge between two squares moves away from the focus, by less than the picture grows."""
    drawn = Drawn(cut_project(make_project, [photo(at=0, seconds=3, focus=[0.55, 0.5], motion=motion)], [silent("s")]), "s")

    def edge(t: float) -> int:
        row = drawn.rgba(t)[90].astype(int)
        return int(np.argmax(row[:, 2] > row[:, 1] + 60))

    edges = [edge(t) for t in (0.0, 1.5, 2.9)]
    if motion == "none":
        assert edges[0] == edges[1] == edges[2]
    else:
        assert edges[0] < edges[1] < edges[2] < 160 + (edges[0] - 160) * PUSH + 2


@pytest.mark.parametrize("opacity", [1.0, 0.5])
def test_the_pixels_are_what_the_posed_picture_shows(make_project: Any, opacity: float) -> None:
    drawn = Drawn(cut_project(make_project, [photo(focus=[0.4, 0.5])]), "s")
    layer, state = drawn.layer, (0, 0.5, opacity)
    with tempconfig(drawn.settings):
        fast = layer._patch(0, state, 0)
        posed = layer._draw(drawn.overlays["broll"].pose_piece(layer.mobjects[0], 0, state))
    assert fast.box == posed.box == (0, 180, 0, 320)
    assert np.abs(fast.color.astype(int) - posed.color.astype(int)).max() <= 3 and np.abs(fast.keep.astype(int) - posed.keep.astype(int)).max() <= 1  # type: ignore[union-attr]


def test_a_transparent_picture_hides_the_scene_too(make_project: Any) -> None:
    project = cut_project(make_project, [photo()], theme={"background": "#102030"})
    Image.new("RGBA", (32, 18), (255, 255, 255, 0)).save(project.root / "pics" / "dry.png")
    assert middle(Drawn(project, "s"), 1.0) == (0x10, 0x20, 0x30, 255)


@pytest.mark.parametrize(("size", "extra"), [(WIDE, {}), (TALL, {}), (TALL, {"shorts": True})])
def test_the_caption_is_above_the_bottom_captions(make_project: Any, size: tuple[int, int], extra: dict[str, Any]) -> None:
    project = cut_project(make_project, [photo(caption="Minas Gerais, 2021"), photo(at=2, caption="Santos")], overlays=[{"type": "captions"}], **extra)
    drawn = Drawn(project, "s", size)
    assert [o.id for o in drawn.layer.overlays] == ["broll", "captions"]   # captions over it
    boxes = [mobject_region(caption) for caption in drawn.layer.mobjects[0].submobjects[1].submobjects]
    for box in boxes:
        assert box is not None and box.y0 >= drawn.boxes["captions"].y1 + RESERVE_GAP - 0.05
        assert drawn.shorts.x0 - 1e-6 <= box.x0 and box.x1 <= drawn.shorts.x1 + 1e-6
    states = [drawn.layer.states(round(t * FPS))[0] for t in (1.0, 2.5)]
    assert [s[1] for s in states] == [(0, 1.0), (1, 1.0)]  # type: ignore[index]


def test_it_covers_side_pictures_and_not_the_others(make_project: Any) -> None:
    others = [{"type": "watermark", "text": "x"}, {"type": "side_picture", "image": "pics/dry.png"}, {"type": "lower_third", "name": "Ada"},
              {"type": "side_notes", "notes": ["One"]}, {"type": "progress_bar"}]
    project = cut_project(make_project, [photo()], overlays=others)
    ids = [o.id for o in Drawn(project, "s").layer.overlays]
    assert ids.index("broll") == 2 and set(ids[:2]) == {"side_picture", "side_notes"}


# ----- transitions ------------------------------------------------------------------------------------


@pytest.mark.parametrize("transition", ["crossfade", "push", "fade_color"])
def test_a_transition_takes_the_cutaway_with_the_picture(make_project: Any, tmp_path: Path, transition: str) -> None:
    """``a`` ends and ``b`` starts with one: neither scene shows through, and only the watermark stays put."""
    ending = {**silent("a"), "overlays": {"broll": {"type": "cutaways", "items": [photo(at=1, seconds=60)]}}}
    project = cut_project(make_project, [photo(at=0)], [ending, silent("b")], overlays=[{"type": "watermark", "text": "ACME"}],
                          transition={"type": transition, "duration": 0.6, **({"color": "#0000FF"} if transition == "fade_color" else {})})
    centres = {}
    with tempconfig({**Drawn(project, "a").settings, "media_dir": str(tmp_path)}):
        theme, plan = extensions.activate(project), VideoPlan(project, FPS)
        for spec in project.config.scenes:
            scene = registry.get(spec.type).cls(spec, project, theme)
            layer, seen = scene.overlay_layer, []
            scene.renderer.file_writer = SimpleNamespace(write_frame=lambda frame, seen=seen, **kw: seen.extend([frame] * kw.get("repeat", kw.get("num_frames", 1))))
            if scene.overlay_head:
                layer.split_head(scene.overlay_head, tmp_path / "head.mov")
            scene.renderer.add_frame(np.full((180, 320, 4), 128, dtype=np.uint8), round(plan.scene(spec.id).duration * FPS))
            centres[spec.id] = np.array([frame[90, 160, :3] for frame in seen]).astype(int)
    a, b = centres["a"], centres["b"]
    assert (a[:FPS] == 128).all() and (b[2 * FPS:] == 128).all()
    if transition == "fade_color":
        assert list(a[-1]) == list(b[0]) == [0, 0, 255]
        a, b = a[:-4], b[4:]
    assert np.abs(a[FPS:] - GREEN).max() <= 3 and np.abs(b[:FPS // 2] - GREEN).max() <= 3
    assert (tmp_path / "head.mov").is_file() == (transition == "push")
    if transition == "push":
        with av.open(str(tmp_path / "head.mov")) as clip:
            alpha = next(clip.decode(video=0)).to_ndarray(format="rgba")[..., 3]
        assert alpha[90, 160] == 0 and alpha.max() > 0


def test_a_callout_label_ignores_it(make_project: Any) -> None:
    """The whole frame is no place to keep clear of."""
    from vidgen.scenes.callout_action import label_avoid

    project = cut_project(make_project, [photo()], overlays=[{"type": "watermark", "text": "ACME"}])
    with tempconfig(Drawn(project, "s").settings):
        scene = registry.get("bullets").cls(project.scene("s"), project, extensions.activate(project))
        (box,) = label_avoid(scene, safe_area(), 1.0, [], None)
    assert box.width < 3


# ----- fingerprints, files, translation --------------------------------------------------------------


def fingerprints(project: Project) -> list[str]:
    with extensions.project_session(project):
        return [scene_fingerprint(project, spec.id) for spec in project.config.scenes]


def test_a_changed_picture_makes_the_render_stale(make_project: Any) -> None:
    """Of its own scene only: a crossfade into it does not draw it in the scene before."""
    project = cut_project(make_project, [photo(at=0)], [silent("a"), silent("b")], transition="crossfade")
    before = fingerprints(project)
    Image.new("RGB", (40, 40), GREEN).save(project.root / "pics" / "dry.png")
    after = fingerprints(project)
    assert before[0] == after[0] and before[1] != after[1]


def reworded(project: Project, old: str, new: str, *files: str) -> None:
    """Replace ``old`` in the project's config and ``files``."""
    for path in [project.config_file, *(project.root / name for name in files)]:
        text = path.read_text(encoding="utf-8")
        assert old in text
        path.write_text(text.replace(old, new), encoding="utf-8")


def test_a_word_in_another_scene_leaves_the_render_current(make_project: Any) -> None:
    other = {"id": "a", "type": "bullets", "params": BULLETS, "beats": [{"text": "Once upon a time."}, {"text": "More."}]}
    project = cut_project(make_project, [photo(at="@drought")], [other, talk()])
    before = fingerprints(project)
    reworded(project, "Once upon a time.", "Once upon a much longer time.")
    after = fingerprints(Project.load(project.root))
    assert before[0] != after[0] and before[1] == after[1]


def test_a_translated_scene_follows_the_source_word(make_project: Any) -> None:
    """The word is looked up in the source text: moving it there makes the translated render stale."""
    said = talk()["beats"][0]["text"]
    project = cut_project(make_project, [photo(at="@drought")], variants={"de": {"language": "de", "translations": "de.yaml"}})
    entries = {"scenes.s.beats.s_b1.text": {"source": said, "text": "eins zwei drei vier"}}
    (project.root / "de.yaml").write_text(json.dumps({"version": 1, "language": "de", "entries": entries}), encoding="utf-8")

    def drawn() -> list[str]:
        return fingerprints(Project.load(project.root, variant="de"))

    before = drawn()
    assert before == drawn()
    reworded(project, said, "drought one two three five six seven eight", "de.yaml")
    assert before != drawn()


def test_clips_are_looked_at_for_hdr(make_project: Any) -> None:
    assert list(_clip_names(cut_project(make_project, [photo(), port(at=2)]))) == ["pics/port.mp4"]


def test_captions_are_translated(make_project: Any) -> None:
    from vidgen.translation import project_texts

    project = cut_project(make_project, [photo(caption="Minas Gerais, 2021")])
    with extensions.project_session(project):
        assert [item.source for item in project_texts(project)[0] if ".overlays." in item.key] == ["Minas Gerais, 2021"]


# ----- lint ------------------------------------------------------------------------------------------


def test_an_unseen_step_is_reported() -> None:
    plays = [play(0.0, 1.0, "b1", "Create"), play(3.4, 4.4, "b2", "Create"), play(4.4, 5.0, "b2", "FadeIn", "Write"), play(3.2, 3.4, "b2", wait=True),
             {**play(3.2, 3.4, "b2", "Fade"), "removes": True}, play(5.0, 6.0, "b2", "Indicate"), play(7.0, 7.4, None, "FadeIn")]
    doc = {**activity([beat("b1", 0, 3), beat("b2", 3, 7)], plays=plays), "hidden": [[3.1, 5.3], [6.5, 8.0]]}
    (issue,) = run("cutaway_hides", doc)
    assert issue.message == ("the cutaway at 3.1-5.3 s hides 2 steps of the scene (Create 3.4-4.4 s, FadeIn+Write 4.4-5.0 s): "
                             "the viewer sees only the result, when the scene comes back; move the cutaway or the step")
    assert (issue.beat, issue.time) == ("b2", 3.4)
    begun = {**doc, "hidden": [[0.3, 2.0]]}   # a cutaway that fades in at the step's start
    assert len(run("cutaway_hides", begun)) == 1 and run("cutaway_hides", {**begun, "hidden": [[0.5, 2.0], [0.0, 0.9]]}) == []
    assert run("cutaway_hides", activity([], plays=plays)) == []


def test_lint_judges_only_what_is_seen(make_project: Any) -> None:
    """The covered scene, a side picture and the cutaway itself are left out; its caption and what is over it stay."""
    project = Project.load(make_project(minimal_config(preview={"width": 854, "height": 480, "fps": 15})))
    still = [
        text("t", [300, 300, 500, 320], "Covered", color="#101010"),
        {**shape("s", [0, 0, 400, 480], kind="image"), "overlay": "side"},
        {**shape("p", [0, 0, 854, 480], kind="image"), "overlay": "broll"},
        {**text("c", [300, 100, 400, 104], "Tiny caption", font=4), "overlay": "broll"},
        {**text("l", [300, 200, 400, 204], "Tiny name", font=4), "overlay": "name"},
    ]
    fake_render(project, "intro", [still, still])
    fake_render(project, "main", [[]])
    names = ["contrast", "covered_text", "overlay_overlap", "min_font"]

    def found() -> set[tuple[str, str]]:
        return {(f.rule, f.objects[0]["text"]) for f in lint_project(project, rules=names).findings if f.objects}

    path = scene_layout_path(project, True, "intro")
    layout = json.loads(path.read_text(encoding="utf-8"))
    for covers in (False, True):
        for frame in layout["frames"]:
            frame["overlays"] = [{"id": oid, "type": "x", "settled": True, "skip": []} for oid in ("side", "broll", "name")]
            frame["overlays"][1]["covers"] = covers
        path.write_text(json.dumps(layout), encoding="utf-8")
        rules = {what for _, what in found()}
        assert ("Covered" in rules) == (not covers) and {"Tiny caption", "Tiny name"} <= rules


# ----- a render --------------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_a_render_shows_it_and_comes_back_to_the_running_scene(make_project: Any, tmp_path: Path) -> None:
    size, captions = (160, 90), [{"type": "captions"}]
    plain = render(Project.load(make_project(minimal_config(scenes=[talk()], overlays=captions, narration=NARRATION))), "s", tmp_path / "plain", size)
    project = cut_project(make_project, [photo(at="s_b2", seconds=1.5, caption="Port")], overlays=captions)
    shown = render(project, "s", tmp_path / "shown", size, per_beat=2)
    first, last = round(2.2 * FPS), round(3.7 * FPS)
    assert len(shown.frames_seen) == len(plain.frames_seen)
    for k, (a, b) in enumerate(zip(shown.frames_seen, plain.frames_seen)):
        if first <= k < last:
            assert np.abs(a[:40, 50:-50, :3].astype(int) - GREEN).max() <= 12, k
        else:
            assert np.array_equal(a, b), k
    covered = next(f for f in shown.layout if first <= f["frame"] < last)
    assert next(o for o in covered["overlays"] if o["id"] == "broll")["covers"] is True
    assert {"image", "text"} <= {o["kind"] for o in objects_of(covered, "broll")}
    x0, y0, x1, y1 = (round(v) for v in objects_of(covered, "captions")[0]["bbox"])
    assert (np.abs(shown.frames_seen[covered["frame"]][y0:y1, x0:x1, :3].astype(int) - GREEN).max(axis=2) > 60).any()   # over the picture
    document = activity_document(shown, MotionTrack(), FPS)
    assert document["hidden"] == [[2.2, 3.7]]
    (issue,) = run("cutaway_hides", document)
    assert issue.beat == "s_b2"   # the second bullet appears at its start
