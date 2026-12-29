"""``voice_data: true`` on a ``web`` scene: the levels per frame of placed, overlapping, cut and trimmed
lines, of lines without a recording and of silent scenes; vidgen's page helper in Node; the clip's key.
In Chromium (``slow``): a still draws the level, and two browsers draw what one does."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from vidgen.api import save_line
from vidgen.project import Project
from vidgen.scenes.space import Space
from vidgen.scenes.web import Web
from vidgen.sfx import RATE, write_wav
from vidgen.web import clip as web_clip
from vidgen.web.entry import WebEntry
from vidgen.web.still import Moment, make_web_stills, page_setup
from vidgen.web.voice import HELPER_FILE

from conftest import minimal_config
from test_web_still import _chromium_or_skip, _clip_frames, _png

FPS = 10
#: Black where nobody speaks; red: ana's level; green: 100 for each beat sounding.
PAGE = '''export function frame(t, ctx) {
  const [red, green] = [ctx.voice.level(t, "ana") * 200, ctx.voice.talking(t).length * 100];
  document.body.style.background = `rgb(${Math.round(red)}, ${green}, 0)`;
}
'''


def tones(*parts: tuple[float, float]) -> np.ndarray:
    """A 400 Hz tone in ``(seconds, amplitude)`` parts."""
    amplitudes = np.concatenate([np.full(round(seconds * RATE), amplitude) for seconds, amplitude in parts])
    return (amplitudes * np.sin(2 * np.pi * 400 * np.arange(len(amplitudes)) / RATE)).astype(np.float32)


def film(make_project: Any, beats: list[tuple[dict[str, Any], np.ndarray | None]], folder: str = "p", fps: int = FPS, **extra: Any) -> Project:
    """A ``web`` scene ``film`` with ``beats`` and their recordings (written as they are, not as MP3)."""
    scene = {"id": "film", "type": "web", "params": {"script": "extensions/s.js", "voice_data": True, "fade": False},
             "beats": [{"text": "one two", **keys} for keys, _ in beats], **extra.pop("scene", {})}
    config = minimal_config(scenes=[scene], voices={"ana": {}, "bo": {}}, format={"width": 32, "height": 18, "fps": fps},
                            preview={"width": 32, "height": 18, "fps": 5}, **extra)
    project = Project.load(make_project(config, folder=folder))
    (project.root / "extensions").mkdir()
    (project.root / "extensions" / "s.js").write_text(PAGE, encoding="utf-8")
    for beat, (_, samples) in zip(project.config.scenes[0].beats, beats):
        if samples is not None:
            write_wav(project.audio_dir / f"{beat.id}.mp3", samples)
    return project


def voice_of(project: Project, preview: bool = False) -> dict[str, Any]:
    return page_setup(project, preview, "film")[0]["voice"]


def heard(line: dict[str, Any]) -> tuple[int, int]:
    """The first frame of a line and the one after its last."""
    return line["first"], line["first"] + len(line["levels"])


LINES: list[tuple[dict[str, Any], np.ndarray | None]] = [
    ({"id": "loud", "voice": "ana", "start": 0.5}, tones((0.2, 0), (0.4, 0.4), (0.2, 0), (0.4, 0.1), (0.3, 0))),
    ({"id": "whisper", "voice": "bo", "start": 1.5}, tones((1.0, 0.004))),              # over the end of the line before
    ({"id": "cutting", "start": 2.0, "interrupt": True}, tones((0.5, 0.3))),
    ({"id": "unrecorded", "voice": "ana", "start": 3.0}, None),
    ({"id": "mute", "start": 5.0}, tones((0.5, 0))),
]


def test_the_param_is_true_or_false_and_not_for_space() -> None:
    assert Web.Params(page="a.html").voice_data is False and Web.Params(page="a.html", voice_data=True).voice_data is True
    for cls, value in ((Web, {"page": "a.html", "voice_data": "yes"}), (Space, {"voice_data": True})):
        with pytest.raises(ValidationError, match="voice_data"):
            cls.Params.model_validate(value)


def test_each_line_is_measured_where_it_sounds(make_project: Any) -> None:
    voice = voice_of(film(make_project, LINES))
    loud, whisper, cutting, unrecorded, mute = voice["beats"]
    assert voice["fps"] == FPS and voice["voices"] == ["default", "ana", "bo"]
    assert [line["voice"] for line in voice["beats"]] == ["ana", "bo", "default", "ana", "default"]
    assert heard(loud) == (7, 17)                                       # without the silence around its speech
    assert loud["levels"] == pytest.approx([1, 1, 1, 1, 0, 0, 0.25, 0.25, 0.25, 0.25], abs=0.01)
    assert heard(whisper) == (15, 20) and whisper["levels"] == pytest.approx([1] * 5, abs=0.01)   # cut where the next starts
    assert heard(cutting) == (20, 25)
    assert unrecorded["first"] == 30 and 0.5 < max(unrecorded["levels"]) <= 1 and min(unrecorded["levels"]) < 0.2
    assert mute["levels"] == []


def test_the_preview_has_its_own_frames_and_the_same_loudest_moment(make_project: Any) -> None:
    voice = voice_of(film(make_project, LINES[:1]), preview=True)
    assert voice["fps"] == 5 and heard(voice["beats"][0]) == (3, 8)   # starts at 0.4 s, its nearest frame
    assert voice["beats"][0]["levels"] == pytest.approx([1, 1, 0, 0.25, 0.25], abs=0.01)


def test_a_line_is_measured_as_it_is_played(make_project: Any) -> None:
    """A line stored by ``save_line``, whole and with its silence trimmed."""
    samples = tones((0.6, 0), (0.5, 0.4), (0.5, 0.2), (0.6, 0))
    found = []
    for folder, trim in (("whole", False), ("trimmed", {"lead": 0.1, "tail": 0.1})):
        project = film(make_project, [({"id": "a", "start": 1.0}, None)], folder, narration={"trim": trim})
        save_line(project, "a", samples, RATE)
        [line] = voice_of(project)["beats"]
        found.append(line)
    whole, trimmed = found
    assert whole["first"] in (15, 16) and trimmed["first"] in (10, 11)
    for line in found:
        middle = line["levels"][1:-1]
        assert len(middle) in (8, 9, 10) and middle[1] == pytest.approx(1, abs=0.05) and middle[-2] == pytest.approx(0.5, abs=0.05)


def test_a_click_or_long_pauses_do_not_change_how_far_a_line_opens(make_project: Any) -> None:
    line = tones((1.0, 0.1), (0.5, 0.05), (0.5, 0.1))
    clicked = line.copy()
    clicked[round(1.25 * RATE) : round(1.255 * RATE)] = 0.9
    paused = tones((0.2, 0.1), (3.0, 0.0002), (0.1, 0.1))   # hiss between two short words
    plain, click, pauses = (voice_of(film(make_project, [({"id": "a"}, samples)], folder))["beats"][0]["levels"]
                            for folder, samples in (("plain", line), ("click", clicked), ("pauses", paused)))
    assert plain[2:9] == pytest.approx([1] * 7, abs=0.02) and plain[11:14] == pytest.approx([0.5] * 3, abs=0.02)
    assert click[2:9] == pytest.approx(plain[2:9], abs=0.1) and click[13] == pytest.approx(plain[13], abs=0.05)
    assert max(pauses[3:31]) < 0.01


def test_no_level_is_past_the_last_frame_and_a_silent_scene_has_none(make_project: Any) -> None:
    long = film(make_project, [({"id": "a", "start": 0.5}, tones((3.0, 0.3)))], scene={"duration": 1.5})
    args = page_setup(long, False, "film")[0]
    assert heard(args["voice"]["beats"][0]) == (5, args["frames"]) and args["frames"] < 20
    silent = film(make_project, [], "silent", scene={"duration": 1.0})
    assert voice_of(silent)["beats"] == []
    off = film(make_project, [], "off", scene={"duration": 1.0, "params": {"script": "extensions/s.js"}})
    assert "voice" not in page_setup(off, False, "film")[0]


def test_an_estimated_line_opens_once_per_syllable(make_project: Any) -> None:
    levels = voice_of(film(make_project, [({"id": "a", "text": "banana"}, None)], fps=60))["beats"][0]["levels"]
    peaks = [k for k in range(1, len(levels) - 1) if levels[k - 1] < levels[k] >= levels[k + 1]]
    assert len(peaks) == 3 and min(levels[k] for k in peaks) > 0.8 and levels[0] < 0.2


def test_the_clip_key_names_the_levels_only_when_the_page_gets_them(tmp_path: Path) -> None:
    (tmp_path / "s.js").write_text(PAGE, encoding="utf-8")

    def inputs(**voice: Any) -> dict[str, Any]:
        return web_clip.clip_inputs(tmp_path, WebEntry("script", "s.js"), scene_id="w", size=(16, 9), fps=5, frames=5, **voice)

    one, other = inputs(voice={"beats": [1]}), inputs(voice={"beats": [2]})
    assert one["voice"] != other["voice"] and one["voice"]["helper"] == other["voice"]["helper"]
    assert inputs() == {k: v for k, v in one.items() if k != "voice"}


def test_the_page_helper(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    data = {"fps": 10, "voices": ["default", "ana", "bo", "zoe"], "beats": [
        {"id": "b1", "voice": "ana", "first": 3, "levels": [0.5, 1, 0]}, {"id": "b2", "voice": "bo", "first": 4, "levels": [0.2, 0.7]},
        {"id": "bo", "voice": "ana", "first": 9, "levels": [0.9]}, {"id": "b4", "voice": "default", "first": 0, "levels": []}]}
    (tmp_path / "t.cjs").write_text(
        "const fs = require('fs'); globalThis.window = globalThis; globalThis.top = globalThis; let V = null;\n"
        "globalThis.__vidgen = {start(info) { V = info.voice; }};\n"
        f"(0, eval)(fs.readFileSync({json.dumps(str(HELPER_FILE))}, 'utf8'));\n"
        f"__vidgen.start({{}}); const none = V === undefined; __vidgen.start({{voice: {json.dumps(data)}}});\n"
        "performance.now = () => 500;\nconst error = (f) => { try { f(); return null; } catch (e) { return e.message; } };\n"
        "console.log(JSON.stringify([none, [0.2, 0.3, 0.4, 0.5, 0.6, -1, 99].map((t) => V.level(t)), V.level(4 / 10, 'ana'), V.level(0.5, 'b2'),\n"
        "  V.level(0.9, 'bo'), V.level(0.4, 'zoe'), V.level(), V.talking(0.4), V.talking(0.5), V.talking(0.7), V.talking(),\n"
        "  error(() => V.level(0, 'cy'))]));\n", encoding="utf-8")
    done = subprocess.run([node, "t.cjs"], cwd=tmp_path, capture_output=True, text=True, timeout=60, check=True)
    none, levels, ana, b2, bo, zoe, now, both, still_both, nobody, talking_now, error = json.loads(done.stdout)
    assert none and levels == [0, 0.5, 1, 0.7, 0, 0, 0]
    assert (ana, b2, zoe, now) == (1, 0.7, 0, 0.7) and bo == 0   # the voice bo, not the beat of that name
    assert both == still_both == talking_now == ["b1", "b2"] and nobody == []
    assert error == "ctx.voice.level: no voice or beat 'cy' (voices: default, ana, bo, zoe; beats: b1, b2, bo, b4)"


@pytest.mark.slow
@pytest.mark.render
def test_a_still_and_two_browsers_draw_the_levels(make_project: Any, tmp_path: Path) -> None:
    _chromium_or_skip()
    beats = [({"id": "a", "voice": "ana", "start": 1.0}, tones((1.0, 0.4), (1.0, 0.2))), ({"id": "b", "voice": "bo", "start": 2.5}, tones((3.0, 0.3)))]
    project = film(make_project, beats, scene={"duration": 9.0})
    args = page_setup(project, False, "film")[0]
    one, two = (_clip_frames(web_clip.make_web_clip(**{**args, "folder": tmp_path / name, "params": {"script": "extensions/s.js", "split": split}}, browsers=browsers))
                for name, split, browsers in (("one", False, 1), ("two", True, 2)))
    assert json.loads((tmp_path / "two" / "film.json").read_text(encoding="utf-8"))["browsers"] == 2
    assert len(one) == len(two) and all(np.array_equal(a, b) for a, b in zip(one, two))
    expected = {0: (0, 0), 12: (200, 100), 22: (100, 100), 27: (100, 200), 40: (0, 100), 80: (0, 0)}   # frame: red, green
    for n, color in expected.items():
        assert one[n][9, 16, :2] == pytest.approx(color, abs=2), n
    make_web_stills(project.root, "film", moments=[Moment("at", 1.2)], out=tmp_path / "still.png")
    assert _png(tmp_path / "still.png")[9, 16, :2] == pytest.approx((200, 100), abs=2)
