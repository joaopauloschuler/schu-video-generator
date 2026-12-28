"""`vidgen render`: worker, padding, concat, --scene, variants, hooks, failures, SRT.

Rendering tests use tiny formats (160x90 @ 10 fps); each scene is a separate worker process
(~1 s each), so the projects are kept small and the main one is rendered once per module.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest
import yaml

from conftest import minimal_config, write_files
from test_json_output import run_json
from vidgen import extensions, tts
from vidgen.cli import main
from vidgen.config import VoiceConfig
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.render import pipeline, worker
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.render.pipeline import render_project
from vidgen.render.worker import frame_size, keep_warnings
from vidgen.subtitles import format_time

FPS = 10
FRAME = 1 / FPS
LONG_TEXT = "This is a deliberately long beat text that must be split into more than one cue. Ação!"


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe is None:
        pytest.skip("ffmpeg not found on PATH")
    return exe


def make_tone(path: Path, seconds: float, freq: int = 440) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
         "-c:a", "libmp3lame", str(path)],
        check=True,
        capture_output=True,
    )


def write_project(root: Path, config: dict[str, Any], files: dict[str, str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    base = {
        "title": "Render test",
        "output": "out",
        "format": {"width": 160, "height": 90, "fps": FPS},
        "preview": {"width": 96, "height": 54, "fps": 5},
        "narration": {"pad": 0.3, "words_per_second": 3.0},
        "theme": {"background": "#203040"},
    }
    (root / "video.yaml").write_text(yaml.safe_dump({**base, **config}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    write_files(root, files or {})
    return root


def decode_audio(path: Path) -> np.ndarray:
    """Mono float samples at 48 kHz."""
    with av.open(str(path)) as c:
        resampler = av.AudioResampler(format="flt", layout="mono", rate=48000)
        chunks = [g.to_ndarray().ravel() for f in c.decode(c.streams.audio[0]) for g in resampler.resample(f)]
    return np.concatenate(chunks)


def streams(path: Path) -> dict[str, Any]:
    with av.open(str(path)) as c:
        info: dict[str, Any] = {"types": [s.type for s in c.streams]}
        v = c.streams.video[0]
        info.update(width=v.codec_context.width, height=v.codec_context.height, video=float(v.duration * v.time_base))
        if c.streams.audio:
            a = c.streams.audio[0]
            info.update(audio=float(a.duration * a.time_base), rate=a.rate, channels=a.codec_context.channels)
    return info


HOOKS_EXT = """
import json
from pathlib import Path
from vidgen.api import *

@scene("dot")
class DotScene(NarratedScene):
    def construct(self):
        dot = Dot(color=self.theme.color("accent"))
        for i, (_, d) in enumerate(self.narrate_all()):
            if i == 0:
                self.play(FadeIn(dot), run_time=min(0.5, d))

def _record(ctx):
    keep = {}
    for key, value in ctx.data.items():
        if key == "timings":
            value = {"duration": value["duration"], "n": len(value.get("scenes", value.get("beats", [])))}
        elif isinstance(value, Path):
            value = str(value)
        keep[key] = value
    with open(ctx.project.root / "hooks.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"event": ctx.event, "data": keep}) + "\\n")

for _event in ("pre_render", "post_scene", "post_render"):
    hook(_event)(_record)
"""


@pytest.fixture(scope="module")
def main_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 3-scene project in a folder with spaces, an apostrophe and non-ASCII characters,
    rendered once (final quality)."""
    root = tmp_path_factory.mktemp("render") / "my vídeo's dir" / "proj ç"
    write_project(
        root,
        {
            "scenes": [
                {"id": "s1", "type": "text_card", "params": {"text": "Olá"}, "beats": [{"text": "One."}, {"text": LONG_TEXT}]},
                {"id": "quiet", "type": "text_card", "params": {"text": "..."}, "duration": 1.0},
                {"id": "s3", "type": "dot", "beats": [{"text": "Last beat."}]},
            ]
        },
        {"extensions/hooks_ext.py": HOOKS_EXT},
    )
    make_tone(root / "audio" / "s1_b1.mp3", 1.0, 440)
    make_tone(root / "audio" / "s1_b2.mp3", 0.6, 660)
    make_tone(root / "audio" / "s3_b1.mp3", 0.8, 880)
    from vidgen import hooks, registry, runtime

    with registry.isolated(), hooks.isolated():
        render_project(Project.load(root))
    runtime.clear_context()
    return root


def combined_timings(root: Path, sub: str = "final") -> dict[str, Any]:
    return json.loads((root / "build" / sub / "timings.json").read_text(encoding="utf-8"))


# ----- full render --------------------------------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_full_render_outputs(main_project: Path) -> None:
    out = main_project / "output" / "out.mp4"
    info = streams(out)
    assert sorted(info["types"]) == ["audio", "video"]
    assert (info["width"], info["height"], info["rate"], info["channels"]) == (160, 90, 48000, 2)
    timings = combined_timings(main_project)
    assert [s["id"] for s in timings["scenes"]] == ["s1", "quiet", "s3"]
    assert timings["format"] == {"width": 160, "height": 90, "fps": FPS} and timings["audio"] is True
    total = sum(s["duration"] for s in timings["scenes"])
    assert timings["duration"] == pytest.approx(total)
    assert info["video"] == pytest.approx(total, abs=FRAME)
    assert info["audio"] == pytest.approx(total, abs=0.03)
    # scene offsets are cumulative; each scene lasts what its worker measured (within a frame)
    offset = 0.0
    for scene in timings["scenes"]:
        assert scene["start"] == pytest.approx(offset)
        per_scene = json.loads((main_project / "build/final/timings" / f"{scene['id']}.json").read_text(encoding="utf-8"))
        assert scene["duration"] == pytest.approx(per_scene["duration"], abs=FRAME / 2)
        assert ff.probe(main_project / "build/final/scenes" / f"{scene['id']}.mp4").duration == pytest.approx(scene["duration"])
        offset += scene["duration"]
    assert timings["scenes"][1]["duration"] == pytest.approx(1.0, abs=FRAME)
    # build layout
    build = main_project / "build" / "final"
    assert json.loads((build / "timings" / "s1.json").read_text(encoding="utf-8"))["render"]["config"] == "video.yaml"
    assert json.loads((main_project / "build" / "outputs.json").read_text(encoding="utf-8")) == {"output/out.mp4": "video.yaml"}
    assert sorted(p.name for p in (build / "padded" / "scenes").glob("*.wav")) == ["quiet.wav", "s1.wav", "s3.wav"]
    assert not (build / "scenes" / "quiet.wav").exists()  # silent scene: Manim wrote no audio


@pytest.mark.render
@pytest.mark.slow
def test_no_drift_beats_start_where_timings_say(main_project: Path) -> None:
    samples = decode_audio(main_project / "output" / "out.mp4")
    rate = 48000
    timings = combined_timings(main_project)
    beats = [b for s in timings["scenes"] for b in s["beats"]]
    assert [b["id"] for b in beats] == ["s1_b1", "s1_b2", "s3_b1"]
    for beat in beats:
        lo = max(0, int((beat["start"] - 0.1) * rate))
        window = np.abs(samples[lo : int((beat["start"] + 0.2) * rate)])
        onset = (lo + int(np.argmax(window > 0.03))) / rate
        assert onset == pytest.approx(beat["start"], abs=0.01), beat["id"]
        # silence after the narration (the pad) before the next beat
        tail = samples[int((beat["end"] + 0.05) * rate) : int((beat["end"] + 0.25) * rate)]
        assert np.abs(tail).max() < 0.01, beat["id"]
    quiet = timings["scenes"][1]
    segment = samples[int(quiet["start"] * rate) : int((quiet["start"] + quiet["duration"]) * rate)]
    assert np.abs(segment).max() < 0.002   # silent but for AAC spill of the beats around it (< -54 dBFS)


@pytest.mark.slow
@pytest.mark.render
def test_srt_from_render(main_project: Path) -> None:
    text = (main_project / "output" / "out.srt").read_text(encoding="utf-8")
    blocks = text.strip().split("\n\n")
    assert len(blocks) == 4  # One. | long text in 2 cues | Last beat.
    assert [b.split("\n")[0] for b in blocks] == ["1", "2", "3", "4"]
    assert blocks[0] == "1\n00:00:00,000 --> 00:00:01,000\nOne."
    timings = combined_timings(main_project)
    s3_start = timings["scenes"][2]["start"]
    assert blocks[3].split("\n")[1].startswith(format_time(s3_start))
    assert blocks[3].endswith("\nLast beat.") and "Ação!" in text


@pytest.mark.render
def test_hooks_dispatched_with_data(main_project: Path) -> None:
    records = [json.loads(line) for line in (main_project / "hooks.jsonl").read_text(encoding="utf-8").splitlines()]
    events = [r["event"] for r in records]
    assert events == ["pre_render", "post_scene", "post_scene", "post_scene", "post_render"]
    pre = records[0]["data"]
    assert pre["scenes"] == ["s1", "quiet", "s3"] and pre["preview"] is False and pre["variant"] is None
    assert pre["no_audio"] is False and Path(pre["render_dir"]) == main_project / "build" / "final"
    assert [r["data"]["scene_id"] for r in records[1:4]] == ["s1", "quiet", "s3"]
    assert Path(records[1]["data"]["video"]) == main_project / "build/final/scenes/s1.mp4"
    assert records[1]["data"]["timings"]["n"] == 2
    post = records[-1]["data"]
    assert Path(post["output"]) == main_project / "output" / "out.mp4" and Path(post["srt"]) == main_project / "output" / "out.srt"
    assert Path(post["timings_file"]) == main_project / "build/final/timings.json"
    assert post["timings"]["n"] == 3 and post["timings"]["duration"] > 3


@pytest.mark.render
@pytest.mark.slow
def test_scene_option_rerenders_only_that_scene(main_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    scenes_dir = main_project / "build" / "final" / "scenes"
    before = {p.name: p.stat().st_mtime_ns for p in scenes_dir.glob("*.mp4")}
    out_before = (main_project / "output" / "out.mp4").stat().st_mtime_ns
    (main_project / "hooks.jsonl").unlink()
    assert main(["render", str(main_project), "--scene", "s3"]) == 0
    after = {p.name: p.stat().st_mtime_ns for p in scenes_dir.glob("*.mp4")}
    assert after["s1.mp4"] == before["s1.mp4"] and after["quiet.mp4"] == before["quiet.mp4"]
    assert after["s3.mp4"] != before["s3.mp4"]
    assert (main_project / "output" / "out.mp4").stat().st_mtime_ns != out_before
    out = capsys.readouterr().out
    assert "[1/1] s3: rendering" in out and "rendered 1 scene(s), 2 reused" in out
    assert f"video:     {main_project / 'output' / 'out.mp4'}" in out and "duration:  0:0" in out
    records = [json.loads(line)["event"] for line in (main_project / "hooks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert records == ["pre_render", "post_scene", "post_render"]
    assert streams(main_project / "output" / "out.mp4")["video"] == pytest.approx(combined_timings(main_project)["duration"], abs=FRAME)


# ----- which scenes --scene renders (Step 337), without rendering -----------------------------------


def four_scenes(root: Path) -> Path:
    scenes = [{"id": sid, "type": "text_card", "params": {"text": sid}, "duration": 0.4} for sid in ("one", "lines", "three", "four")]
    return write_project(root, {"scenes": scenes, "variants": {"small": {"format": {"width": 128, "height": 72}}}})


def fake_render(project: Project, preview: bool, scene_id: str, audio: bool = True, **render: Any) -> None:
    """The files of a scene's render at the project's format, as :func:`pipeline._usable_render` reads them."""
    fmt = project.render_format(preview)
    video, timings = pipeline.scene_video_path(project, preview, scene_id), pipeline.scene_timings_path(project, preview, scene_id)
    video.parent.mkdir(parents=True, exist_ok=True)
    timings.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"")
    meta = {"width": fmt.width, "height": fmt.height, "fps": fmt.fps, "audio": audio, "fingerprint": "made from other inputs", **render}
    timings.write_text(json.dumps({"render": meta}), encoding="utf-8")


def store_warnings(project: Project, preview: bool, scene_id: str, stored: Any) -> None:
    """Put ``warnings`` into the timings of a scene's render."""
    path = pipeline.scene_timings_path(project, preview, scene_id)
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "warnings": stored}), encoding="utf-8")


def test_scene_option_renders_that_scene_and_the_scenes_never_rendered(tmp_path: Path) -> None:
    root = four_scenes(tmp_path / "p")
    final, small = Project.load(root), Project.load(root, variant="small")
    every = ["one", "lines", "three", "four"]
    plan = pipeline.scenes_to_render
    # nothing rendered yet: the join needs every scene, so every scene is rendered, and a line says so
    assert plan(final, False, ["lines"]) == every
    note = pipeline.also_rendered_note(final, False, ["lines"], every)
    assert note is not None and note.startswith("--scene lines: also rendering 3 other scene(s) (one, three, four): the video is joined from every scene")
    assert str(root / "build" / "final") in note and "160x90 at 10 fps" in note
    for sid in every:
        fake_render(final, False, sid)
    # every scene has a render (made from other inputs: not current): only the named ones, also with --force
    assert plan(final, False, ["lines"]) == ["lines"] and plan(final, False, ["lines"], force=True) == ["lines"]
    assert plan(final, False, ["four", "lines"]) == ["lines", "four"] and plan(final, False, ["lines"], no_audio=True) == ["lines"]
    assert pipeline.also_rendered_note(final, False, ["lines"], ["lines"]) is None
    assert plan(final, False, []) == every and plan(final, False, [], force=True) == every
    assert pipeline.also_rendered_note(final, False, [], every) is None
    # each quality and each variant has its own folder of renders: the first --scene there renders every scene
    for project, preview in ((small, False), (final, True), (small, True), (Project.load(root, draft=True), True)):
        assert plan(project, preview, ["lines"]) == every, project.render_dir(preview).name
        for sid in ("one", "three"):
            fake_render(project, preview, sid)
        assert plan(project, preview, ["lines"]) == ["lines", "four"], project.render_dir(preview).name
    assert str(root / "build" / "final_small") in pipeline.also_rendered_note(small, False, ["lines"], ["lines", "four"])
    # a render at another size, without sound (unless --no-audio) or without the stills asked for is not reused
    fake_render(final, False, "one", width=320)
    fake_render(final, False, "three", audio=False)
    assert plan(final, False, ["lines"]) == ["one", "lines", "three"] and plan(final, False, ["lines"], no_audio=True) == ["one", "lines"]
    fake_render(final, False, "one")
    fake_render(final, False, "three")
    assert plan(final, False, ["lines"], frames=1) == every


def two_configs(root: Path) -> tuple[Project, Project]:
    """``video.yaml`` and ``teaser.yaml`` (its scene ``one`` is another) of one folder and one ``output:``."""
    config = yaml.safe_load((four_scenes(root) / "video.yaml").read_text(encoding="utf-8"))
    config["scenes"][0]["params"]["text"] = "another film"
    (root / "teaser.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return Project.load(root), Project.load(root / "teaser.yaml")


def test_scene_option_does_not_reuse_another_configs_scene(tmp_path: Path) -> None:
    film, teaser = two_configs(tmp_path / "p")
    for sid in ("one", "lines", "three", "four"):   # "three" was made before renders recorded their config
        made = {} if sid == "three" else {"config": "video.yaml"}
        fake_render(film, False, sid, fingerprint=scene_fingerprint(film, sid), **made)
    # the scenes both films share have the same inputs: reused, as is a scene of unknown origin
    assert pipeline.scenes_to_render(teaser, False, ["lines"]) == ["one", "lines"]
    note = pipeline.also_rendered_note(teaser, False, ["lines"], ["one", "lines"])
    assert note is not None and "from another config in this folder" in note
    # its own out-of-date render is still reused, and so is that of a config that was renamed
    for config in ("teaser.yaml", "before.yaml"):
        fake_render(teaser, False, "one", config=config)
        assert pipeline.scenes_to_render(teaser, False, ["lines"]) == ["lines"], config


class _Checked(Exception):
    """Raised where a render goes on after the check for another config's video."""


def test_render_does_not_replace_another_configs_video(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def checked(_project: Project) -> None:
        raise _Checked

    monkeypatch.setattr(extensions, "project_session", checked)
    root = tmp_path / "p"
    film, teaser = two_configs(root)

    def goes_on(project: Project, preview: bool = False) -> None:
        with pytest.raises(_Checked):
            render_project(project, preview, force=True)

    video = film.output_path()
    video.parent.mkdir()
    video.write_bytes(b"film")
    goes_on(teaser)   # nothing recorded: made before this record existed
    pipeline._record_config(film, video)
    assert json.loads((root / "build" / "outputs.json").read_text(encoding="utf-8")) == {"output/out.mp4": "video.yaml"}
    with pytest.raises(VidgenError) as stopped:
        render_project(teaser, force=True)
    assert str(stopped.value) == (
        "output/out.mp4 was made from video.yaml, which writes the same file; "
        "give teaser.yaml its own name (output: teaser), or delete that video to replace it"
    )
    goes_on(film)
    goes_on(teaser, preview=True)
    goes_on(Project.load(root / "teaser.yaml", variant="small"))
    goes_on(Project.load(root / "teaser.yaml", output_dir=root / "output"))
    (root / "build" / "outputs.json").write_text("[", encoding="utf-8")
    goes_on(teaser)
    pipeline._record_config(film, video)
    video.unlink()
    goes_on(teaser)
    video.write_bytes(b"film")
    text = (root / "video.yaml").read_text(encoding="utf-8")
    (root / "video.yaml").write_text(text.replace("output: out", "output: film"), encoding="utf-8")
    goes_on(teaser)
    (root / "video.yaml").rename(root / "film.yaml")
    goes_on(teaser)
    pipeline._record_config(teaser, video)   # the last render's config replaces the one before
    assert pipeline._recorded_configs(teaser) == {"output/out.mp4": "teaser.yaml"}


def test_stale_scenes_and_their_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = Project.load(four_scenes(tmp_path / "p"))
    calls: list[tuple[Any, ...]] = []

    def current(_project: Project, *args: Any) -> bool:
        calls.append(args)
        return args[1] == "lines"

    monkeypatch.setattr(pipeline, "current_render", current)
    assert pipeline.stale_scenes(project, True, ["four", "lines", "one"], True, 2, ("depth",)) == ["one", "four"]
    assert [call[:-1] for call in calls] == [(True, sid, True, 2, ("depth",)) for sid in ("one", "lines", "four")]
    assert pipeline.stale_join_note([], ["lines"]) is None
    note = pipeline.stale_join_note(["one", "four"], ["lines"])
    assert note is not None and "out-of-date renders of scene(s) one, four" in note and "without --scene" in note


@pytest.mark.slow   # loads the scene types (no scene is rendered)
def test_a_scene_a_hook_left_out_is_named_without_scene_advice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                              caplog: pytest.LogCaptureFixture) -> None:
    root = four_scenes(tmp_path / "p")
    write_files(root, {"extensions/skip.py": 'from vidgen.api import *\n\n@hook("pre_render")\ndef skip(ctx):\n    ctx.data["scenes"].remove("three")\n'})
    project = Project.load(root)
    for sid in ("one", "lines", "three", "four"):
        fake_render(project, False, sid)

    def stop(*_args: Any) -> None:
        raise VidgenError("stopped at the join")

    monkeypatch.setattr(pipeline, "_render_scenes", lambda _project, _preview, ids, *_args: pipeline.SceneRuns(rendered=list(ids)))
    monkeypatch.setattr(pipeline, "join_scenes", stop)
    with pytest.raises(VidgenError, match="stopped at the join"):
        render_project(project)
    (warning,) = [r.getMessage() for r in caplog.records if "out-of-date" in r.getMessage()]
    assert "scene(s) three:" in warning and "pre_render hook" in warning and "--scene" not in warning


@pytest.mark.slow   # loads the scene types (no scene is rendered)
def test_render_with_scene_plans_only_that_scene_and_says_what_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                    capsys: pytest.CaptureFixture[str]) -> None:
    root = four_scenes(tmp_path / "p")
    small = Project.load(root, variant="small")
    planned: list[list[str]] = []

    def no_render(project: Project, preview: bool, scene_ids: list[str], *args: Any, **kwargs: Any) -> pipeline.SceneRuns:
        planned.append(list(scene_ids))
        return pipeline.SceneRuns(failed=[{"scene": scene_ids[0]}])   # stops before the join

    monkeypatch.setattr(pipeline, "_render_scenes", no_render)
    for sid in ("one", "three", "four"):
        fake_render(small, False, sid)
    with pytest.raises(VidgenError, match="1 scene.s. failed: lines"):
        render_project(small, scenes=["lines"])
    assert planned == [["lines"]] and "also rendering" not in capsys.readouterr().out
    with pytest.raises(VidgenError, match="failed"):   # the same project without the variant: nothing rendered there yet
        render_project(Project.load(root), scenes=["lines"], force=True)
    assert planned[1] == ["one", "lines", "three", "four"]
    assert "--scene lines: also rendering 3 other scene(s) (one, three, four)" in capsys.readouterr().out


# ----- the warnings of reused renders ---------------------------------------------------------------


def test_reused_renders_give_the_warnings_kept_with_them(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = Project.load(four_scenes(tmp_path / "p"))
    for sid in ("one", "lines", "three"):   # four has no render
        fake_render(project, True, sid)
        store_warnings(project, True, sid, [f"{sid} 1", f"{sid} 2"])
    runs = pipeline.SceneRuns(rendered=["three"], warnings=[("three", "drawn now")])
    pipeline.add_reused_warnings(project, True, runs, ["four", "three", "lines", "one"])
    assert runs.warnings == [("one", "one 1"), ("one", "one 2"), ("lines", "lines 1"), ("lines", "lines 2"), ("three", "drawn now")]
    assert capsys.readouterr().err == "warning: one 1\nwarning: one 2\nwarning: lines 1\nwarning: lines 2\n"
    for damaged in ("text", ["text", 1], {"a": 1}, None):
        store_warnings(project, True, "one", damaged)
        runs = pipeline.SceneRuns()
        pipeline.add_reused_warnings(project, True, runs, ["one"])
        assert runs.warnings == [], damaged


def test_the_worker_keeps_what_was_logged_about_the_scene() -> None:
    logger = logging.getLogger("vidgen.test")
    logger.warning("before")
    with keep_warnings() as kept:
        assert kept == []
        for message in ("the page asked", "first line\nsecond", "the page asked"):
            logger.warning(message)
        logger.warning("cannot lock", extra={"machine": True})
        logger.error("an error")
    logger.warning("after")
    assert kept == ["the page asked", "first line"]


def test_the_worker_shows_a_message_once(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    logger, progress = logging.getLogger("vidgen"), logging.getLogger("vidgen.progress")
    for each in (logger, progress):   # main() sets them up for a process of its own
        monkeypatch.setattr(each, "handlers", [])
        monkeypatch.setattr(each, "level", each.level)
        monkeypatch.setattr(each, "propagate", True)

    def draw(*_args: Any) -> None:
        for message in ("twice", "once", "twice"):
            logging.getLogger("vidgen.web").warning(message)
            progress.info("web frames 1/1")
        with keep_warnings() as kept:
            logging.getLogger("vidgen.web").warning("%d items", "wrong")   # reported, but it does not end the render
        assert kept == []

    monkeypatch.setattr(worker, "render_scene", draw)
    assert worker.main(["project", "scene"]) == 0
    lines = capsys.readouterr().err.splitlines()
    assert [line for line in lines if line.startswith("warning")] == ["warning: twice", "warning: once"]
    assert lines.count("progress: web frames 1/1") == 3 and "--- Logging error ---" in lines


WARNS_EXT = """
import logging
from vidgen.api import *

@scene("warns")
class WarnsScene(NarratedScene):
    def construct(self):
        for _ in range(2):
            logging.getLogger("vidgen.scenes").warning("the labels do not fit")
        self.add(Dot())
        self.wait(0.4)
"""


@pytest.mark.render
@pytest.mark.slow
def test_a_warning_is_listed_once_whether_the_scene_was_drawn_or_reused(small: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    root = small([{"id": "w", "type": "warns", "params": {}, "duration": 0.4}], {"extensions/warns.py": WARNS_EXT})
    expected = {"scene": "w", "message": "the labels do not fit"}
    for status in ("rendered", "reused"):
        code, doc, err = run_json(["render", str(root), "--preview", "--json"], capsys)
        assert code == 0 and doc["scenes"][0]["status"] == status
        assert doc["warnings"] == [expected] and err.count("warning: the labels do not fit\n") == 1, status
    assert combined_timings(root, "preview")["scenes"][0]["warnings"] == [expected["message"]]


# ----- single-scene projects ----------------------------------------------------------------------


@pytest.fixture
def small(tmp_path: Path) -> Callable[..., Path]:
    def make(scenes: list[dict[str, Any]] | None = None, files: dict[str, str] | None = None, **config: Any) -> Path:
        scenes = scenes or [{"id": "only", "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": "Hello."}]}]
        root = write_project(tmp_path / "small", {"scenes": scenes, **config}, files)
        if any(s["id"] == "only" for s in scenes):
            make_tone(root / "audio" / "only_b1.mp3", 0.5)
        return root

    return make


@pytest.mark.render
@pytest.mark.slow
def test_no_audio_has_silent_track(small: Callable[..., Path]) -> None:
    root = small()
    result = render_project(Project.load(root), preview=True, no_audio=True)
    assert result.output == root / "output" / "out_preview.mp4" and result.srt == root / "output" / "out_preview.srt"
    info = streams(result.output)
    assert sorted(info["types"]) == ["audio", "video"] and (info["width"], info["height"]) == (96, 54)
    assert np.abs(decode_audio(result.output)).max() < 0.001
    timings = json.loads(result.timings_file.read_text(encoding="utf-8"))
    assert timings["audio"] is False and timings["scenes"][0]["beats"][0]["end"] == pytest.approx(0.5, abs=0.05)
    assert result.timings_file == root / "build" / "preview" / "timings.json"


VARIANT_EXT = """
import json
from vidgen.api import *

@scene("probe")
class Probe(NarratedScene):
    def construct(self):
        (self.project.root / "frame.json").write_text(
            json.dumps([self.frame_width, self.frame_height, self.is_portrait]), encoding="utf-8")
        self.add(Square(side_length=min(self.frame_width, self.frame_height) * 0.8))
"""


@pytest.mark.render
@pytest.mark.slow
def test_variant_naming_resolution_and_frame(small: Callable[..., Path]) -> None:
    root = small(
        scenes=[{"id": "p", "type": "probe", "duration": 0.5}],
        files={"extensions/probe.py": VARIANT_EXT},
        variants={"vertical": {"format": {"width": 90, "height": 160}}},
    )
    result = render_project(Project.load(root, variant="vertical"))
    assert result.output == root / "output" / "out_vertical.mp4" and result.srt == root / "output" / "out_vertical.srt"
    assert result.timings_file == root / "build" / "final_vertical" / "timings.json"
    assert (root / "build" / "final_vertical" / "scenes" / "p.mp4").is_file()
    info = streams(result.output)
    assert (info["width"], info["height"]) == (90, 160)
    width, height, portrait = json.loads((root / "frame.json").read_text(encoding="utf-8"))
    assert (width, height, portrait) == (pytest.approx(8.0), pytest.approx(8.0 * 160 / 90), True)
    assert result.srt.read_text(encoding="utf-8") == ""  # silent scene: no cues


BOOM_EXT = """
from vidgen.api import *

@scene("boom")
class Boom(NarratedScene):
    def construct(self):
        self.add(Square())
        explode_here = 1 / 0

@scene("clear_error")
class ClearError(NarratedScene):
    def construct(self):
        self.project.asset("assets/missing.png")
"""


@pytest.mark.render
@pytest.mark.slow
def test_worker_failure_shows_user_traceback(small: Callable[..., Path]) -> None:
    root = small(scenes=[{"id": "b", "type": "boom", "duration": 1}, {"id": "ok", "type": "text_card", "params": {"text": "x"}, "duration": 0.4}],
                 files={"extensions/bad.py": BOOM_EXT})
    with pytest.raises(VidgenError) as info:
        render_project(Project.load(root))
    message = str(info.value)
    assert message.startswith("scene 'b' failed (worker exit code 2):")
    assert "bad.py" in message and "explode_here = 1 / 0" in message and "ZeroDivisionError" in message
    assert not (root / "build/final/scenes/ok.mp4").exists()  # stopped at the first failure
    assert not (root / "output" / "out.mp4").exists()


@pytest.mark.render
@pytest.mark.slow
def test_keep_going_reports_failures_at_end(small: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    root = small(
        scenes=[
            {"id": "b", "type": "boom", "duration": 1},
            {"id": "ok", "type": "text_card", "params": {"text": "x"}, "duration": 0.4},
            {"id": "c", "type": "clear_error", "duration": 1},
        ],
        files={"extensions/bad.py": BOOM_EXT},
    )
    assert main(["render", str(root), "--keep-going", "--jobs", "3"]) == 1
    err = capsys.readouterr().err
    assert "error: scene 'b' failed" in err and "ZeroDivisionError" in err
    assert "error: scene 'c' failed (worker exit code 1):\nerror: asset not found: assets/missing.png" in err
    assert err.rstrip().endswith("error: 2 scene(s) failed: b, c; the video was not joined (1 scene(s) rendered)")
    assert (root / "build/final/scenes/ok.mp4").is_file() and not (root / "output" / "out.mp4").exists()


@pytest.mark.render
@pytest.mark.slow
def test_max_scenes_renders_a_project_in_steps(small: Callable[..., Path], capsys: pytest.CaptureFixture[str]) -> None:
    cards = [{"id": sid, "type": "text_card", "params": {"text": sid}, "duration": 0.4} for sid in ("a", "b", "c")]
    root = small(scenes=cards)
    assert main(["render", str(root), "--no-audio", "--max-scenes", "2"]) == 1
    err = capsys.readouterr().err
    assert "rendered 2 scene(s) (a, b); 1 still to render (c): the video was not joined" in err
    assert (root / "build/final/scenes/b.mp4").is_file() and not (root / "build/final/scenes/c.mp4").exists()
    assert not (root / "output" / "out.mp4").exists()
    result = render_project(Project.load(root), no_audio=True, max_scenes=2)   # goes on: the rest fits
    assert result.rendered == ["c"] and result.reused == ["a", "b"] and result.output.is_file()
    assert main(["render", str(root), "--max-scenes", "0"]) == 1
    assert "--max-scenes must be at least 1" in capsys.readouterr().err


# ----- no rendering -------------------------------------------------------------------------------


def test_ffmpeg_missing(make_project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from vidgen.extensions import load_builtins

    load_builtins()  # imports manim now: under the patched platform, click would import msvcrt
    monkeypatch.setattr(ff.shutil, "which", lambda name: None)
    monkeypatch.setattr(ff.sys, "platform", "win32")
    assert main(["render", str(make_project())]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ffmpeg not found on PATH; install it with `winget install ffmpeg`")


def test_unknown_scene_option(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    ffmpeg_exe()
    assert main(["render", str(make_project()), "--scene", "nope", "--scene", "intro"]) == 1
    assert capsys.readouterr().err == "error: unknown scene(s): nope; scenes: intro, main\n"


def test_unknown_scene_type_fails_before_rendering(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    text = (root / "video.yaml").read_text(encoding="utf-8").replace("type: text_card", "type: text_crad", 1)
    (root / "video.yaml").write_text(text, encoding="utf-8")
    assert main(["render", str(root)]) == 1
    assert "unknown scene type 'text_crad'; did you mean 'text_card'?" in capsys.readouterr().err
    assert [path.name for path in (root / "build").iterdir()] == [".locks"]


def test_jobs_must_be_positive(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["render", str(make_project()), "--jobs", "0"]) == 1
    assert "--jobs must be at least 1" in capsys.readouterr().err


def test_audio_warning(make_project, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project()
    make_project(minimal_config(title="Tea", scenes=[{**minimal_config()["scenes"][0], "beats": [{"text": "Tea."}, {"text": "Green."}]}]), name="tea.yaml")
    monkeypatch.chdir(root)
    folder = root / "audio"
    folder.mkdir()

    def warnings() -> list[str]:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="vidgen.render"):
            pipeline.warn_audio(Project.load(root))
        return caplog.messages

    def store(beat_id: str, text: str | None) -> None:
        (folder / f"{beat_id}.mp3").write_bytes(b"x")
        if text is not None:
            (folder / f"{beat_id}.hash").write_text(tts.get_provider(VoiceConfig()).cache_key(text), encoding="utf-8")

    assert warnings() == ["audio missing for intro_b1, intro_b2, custom; timed from the text - run `vidgen tts`"]
    store("intro_b1", "Tea.")
    store("intro_b2", "Second beat.")
    store("custom", "An older text.")
    assert warnings() == [
        "audio/intro_b1.mp3 speaks tea.yaml's line, not this film's - run `vidgen tts`",
        "audio made for another text or voice: custom - run `vidgen tts`",
    ]
    store("intro_b2", "Green.")
    (folder / "custom.hash").unlink()   # the author's own recording: fine as it is
    assert warnings() == [
        "audio/intro_b1.mp3, audio/intro_b2.mp3 speak tea.yaml's lines, not this film's - run `vidgen tts`",
    ]


def test_frame_size() -> None:
    assert frame_size(1920, 1080) == (pytest.approx(14.2222222), 8.0)
    assert frame_size(1080, 1920) == (8.0, pytest.approx(14.2222222))
    assert frame_size(1080, 1080) == (8.0, 8.0)


def test_concat_quote_and_tail() -> None:
    assert ff.concat_quote("C:/Users/jp/my vídeo's dir/a.mp4") == "'C:/Users/jp/my vídeo'\\''s dir/a.mp4'"
    assert pipeline._tail("a\rb\r\nc\n\n" + "\n".join(str(i) for i in range(100)), lines=3) == "97\n98\n99"
    assert pipeline._tail("x 10%\rx 100%\ndone\n") == "x 100%\ndone"


@pytest.mark.slow
def test_worker_usage_error() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "vidgen.render.worker", "nowhere", "s"], capture_output=True, text=True, encoding="utf-8"
    )
    assert result.returncode == 1 and result.stderr.startswith("error: project not found: nowhere")
