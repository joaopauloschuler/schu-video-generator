"""Saved sessions stay aligned through wraps, scrolling and unequal step counts."""

import json
import os
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from manim import Text
from manim.renderer.cairo_renderer import CairoRenderer

from conftest import minimal_config, write_files
from test_actions import FPS, beat_total, render
from vidgen.cli import check_project
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.render.fingerprint import scene_fingerprint
from vidgen.scenes.terminal_compare import TerminalCompare, _row_frames, _status, _wrapped


def _params(left: dict[str, Any], right: dict[str, Any], **extra: Any) -> Any:
    return TerminalCompare.validate_params({"left": {"label": "Old", "steps": [left]},
                                            "right": {"label": "New", "steps": [right]}, **extra})


def test_wrap_preserves_spaces_and_aligns_next_pair() -> None:
    params = _params({"command": " x\ny  ", "stdout": "  1234  \n\nnext\n", "stderr": "!"}, {"command": " x", "stdout": "a\n\nnext"})
    params.left.continuation = "> "
    params.right.prompt = "# "
    rows = _wrapped(params.compare()[0], params, 4)
    assert [(r.left, r.right, r.differs) for r in rows] == [
        ("$  x", "#  x", False), ("> y ", None, True), (" ", None, True),
        ("  12", "a", True), ("34  ", None, True), ("", "", False), ("next", "next", True), ("!", None, True),
    ]


def test_control_characters_do_not_reach_pango() -> None:
    step = {"command": "x", "stdout": "a\tb\r\x00\x1b[0m\n"}
    params = _params(step, step)
    rows = _wrapped(params.compare()[0], params, 40)
    assert rows[-1].left == r"a   b\r\x00\x1b[0m"


def test_emoji_take_one_column_and_are_compared_as_written() -> None:
    params = _params({"command": "👨‍💻", "stdout": "✅ e\u0301\u200b"}, {"command": "👨‍💻", "stdout": "✓ é"})
    params.left.prompt = "🎉 "
    rows = _wrapped(params.compare()[0], params, 40)
    assert [(r.left, r.right, r.differs) for r in rows] == [("□ □", "$ □", False), (r"✓ é\u200b", "✓ é", True)]


@pytest.mark.parametrize(("exit_code", "expected", "detail"), [
    (None, None, "Exit unknown"), (0, None, "Exit 0"), (1, None, "Exit 1 (nonzero)"),
    (1, 1, "Exit 1 (expected)"), (0, 1, "Exit 0 (unexpected) · expected 1"), (None, 1, "Exit unknown · expected 1"),
])
def test_equal_text_keeps_stderr_and_exits_explicit(exit_code: int | None, expected: int | None, detail: str) -> None:
    step = {"command": "read", "stderr": "empty", "exit_code": exit_code}
    params = _params(step, step, expected_exit_codes={1: expected} if expected is not None else {})
    assert _status(params.compare()[0]) == ("Text matches", detail + " · stderr present")


def test_differences_include_missing_steps_and_unknown_exit_codes() -> None:
    params = _params({"command": "x", "stderr": "empty"}, {"command": "y", "stdout": "empty", "exit_code": 2})
    params.left.steps *= 2
    first, more = params.compare()
    assert _status(first) == ("Different command, stdout, stderr", "Exit codes · A unknown · B 2")
    assert _status(more) == ("Missing step in B", "Exit unknown · stderr present")
    assert all(r.right is None and r.differs for r in _wrapped(more, params, 10))
    params.left, params.right = params.right, params.left
    assert _status(params.compare()[1])[0] == "Missing step in A"


@pytest.mark.parametrize(("right_code", "detail"), [
    (None, "Exit codes · A 0 · B unknown · expected 0"),
    (2, "Exits differ · A 0 · B 2 · expected 0"),
])
def test_only_two_known_codes_can_show_that_exits_differ(right_code: int | None, detail: str) -> None:
    params = _params({"command": "read", "exit_code": 0}, {"command": "read", "exit_code": right_code},
                     expected_exit_codes={1: 0})
    assert _status(params.compare()[0]) == ("Text matches", detail)


def test_batches_fit_the_visible_rows_even_during_long_output() -> None:
    step = {"command": "list", "stdout": "row\n" * 25}
    params = _params(step, step)
    rows = _wrapped(params.compare()[0], params, 8)
    for frames in (7, 8, 24, 200):
        starts, active = _row_frames(rows, frames, 4)
        assert len(starts) == len(rows) and starts == sorted(starts)
        assert starts[0] == 0 and starts[-1] < active <= frames
        assert starts[1] > 0 or frames == 7  # only 7 frames means the command must share one
        assert max(Counter(starts).values()) <= 4
    with pytest.raises(VidgenError, match="at least 7 frames"):
        _row_frames(rows, 6, 4)


def test_one_frame_can_show_a_command_and_its_output_together() -> None:
    step = {"command": "read", "stdout": "a\nb"}
    params = _params(step, step)
    rows = _wrapped(params.compare()[0], params, 8)
    assert _row_frames(rows, frames=1, capacity=3) == ([0, 0, 0], 1)
    with pytest.raises(VidgenError, match="at least 2 frames"):
        _row_frames(rows, frames=1, capacity=2)


@pytest.mark.parametrize("changed", ["sessions/old.txt", "assets/new.json"])
def test_transcript_bytes_change_only_the_comparison_fingerprint(make_project: Callable[..., Path], changed: str) -> None:
    params = {"left": {"label": "Old", "path": "sessions/old.txt"}, "right": {"label": "New", "path": "assets/new.json"},
              "expected_exit_codes": {1: 0}}
    config = minimal_config()
    config["scenes"].append({"id": "compare", "type": "terminal_compare", "duration": 3, "params": params})
    root = make_project(config)
    write_files(root, {"sessions/old.txt": "$ count\n3\n", "assets/new.json": '[{"command":"count","stdout":"3","exit_code":0}]'})
    project = Project.load(root)
    original, other = scene_fingerprint(project, "compare"), scene_fingerprint(project, "intro")
    assert scene_fingerprint(project, "compare") == original
    path = root / changed
    stat = path.stat()
    path.write_bytes(path.read_bytes().replace(b"3", b"4"))
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert scene_fingerprint(project, "compare") != original
    assert scene_fingerprint(project, "intro") == other


def test_transcript_fingerprint_tracks_missing_files_and_expected_exits(make_project: Callable[..., Path]) -> None:
    params = {"left": {"label": "Old", "path": "old.json"}, "right": {"label": "New", "steps": [{"command": "count"}]},
              "expected_exit_codes": {1: 0}}
    scene = {"id": "compare", "type": "terminal_compare", "duration": 3, "params": params}
    project = Project.load(make_project(minimal_config(scenes=[scene])))
    missing = scene_fingerprint(project, "compare")
    path = project.root / "old.json"
    path.write_bytes(b"\xff")
    invalid = scene_fingerprint(project, "compare")
    path.write_text('[{"command":"count"}]', encoding="utf-8")
    present = scene_fingerprint(project, "compare")
    assert len({missing, invalid, present}) == 3
    project.scene("compare").params["expected_exit_codes"][1] = 2
    assert scene_fingerprint(project, "compare") != present


def test_saved_inventory_example() -> None:
    project = Project.load(Path(__file__).resolve().parents[1] / "examples" / "terminal-compare")
    assert check_project(project) == []
    scene = project.scene("inventory")
    assert scene.type == "terminal_compare"
    params = TerminalCompare.validate_params(scene.params)
    assert params.left.path and params.right.path and params.left.path != params.right.path
    steps = params.compare(project)
    assert [(s.differences, s.exit_status) for s in steps] == [((), "zero"), ((), "expected"), (("stdout",), "zero")]
    assert steps[1].left.stderr and steps[1].expected_exit_code == 2


@pytest.mark.slow
def test_validate_reads_transcripts_and_checks_step_numbers(make_project: Callable[..., Path]) -> None:
    params = {"left": {"label": "Old", "path": "old.txt"}, "right": {"label": "New", "steps": [{"command": "x"}]},
              "expected_exit_codes": {2: 1}}
    cfg = {"id": "test", "type": "terminal_compare", "duration": 3, "params": params}
    root = make_project(minimal_config(scenes=[cfg]))
    project = Project.load(root)
    assert any("left.path" in p and "old.txt" in p for p in check_project(project))
    (root / "old.txt").write_text("$ x\n", encoding="utf-8")
    assert any("expected_exit_codes: step 2" in p for p in check_project(project))
    (root / "old.txt").write_text("$ x\n$ y\n", encoding="utf-8")
    assert check_project(project) == []


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.parametrize("portrait", [False, True])
def test_paired_replay(make_project: Callable[..., Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, portrait: bool) -> None:
    first = {"command": "read <x> && echo '$'", "stderr": "empty", "exit_code": 2}
    rows = [f"line {k}" for k in range(18)]
    retry = {"command": "retry", "stdout": "\n".join(rows), "exit_code": 0}
    params = {"title": "Two versions", "left": {"label": "Old", "path": "old.json"},
              "right": {"label": "New", "steps": [first, {**retry, "stdout": "wide " * 18 + "\n" + retry["stdout"] + "!"}]},
              "expected_exit_codes": {1: 2}}
    spec = {"id": "test", "type": "terminal_compare", "params": params}
    if portrait:
        spec["duration"] = 5.3
    else:
        spec["beats"] = [{"text": "Both versions report the expected error."}, {"text": "After a retry the last line differs."}]
    size = (90, 160) if portrait else (160, 90)
    fmt = {"format": {"width": 1080, "height": 1920}} if portrait else {}
    project = Project.load(make_project(minimal_config(scenes=[spec], **fmt)))
    (project.root / "old.json").write_text(json.dumps([first, {**retry, "stdout": "short\n" + retry["stdout"]}]), encoding="utf-8")
    frames = []
    draw = CairoRenderer.render

    def observe(renderer: CairoRenderer, scene: Any, *args: Any, **kwargs: Any) -> None:
        assert all(scene.safe_area.contains(mob, tolerance=0.01) for mob in scene.mobjects)
        assert len(scene._history) <= scene._capacity
        visible = [m.original_text for pair in scene._history for m in pair if isinstance(m, Text)]
        status = [p.lines_text.original_text for result in scene._status for p in result]
        frames.append((visible, status))
        draw(renderer, scene, *args, **kwargs)

    monkeypatch.setattr(CairoRenderer, "render", observe)
    scene = render(project, "test", tmp_path, size=size)
    expected = spec["duration"] if portrait else beat_total(scene)
    assert float(scene.renderer.time) == pytest.approx(expected, abs=1 / FPS)
    assert all(scene.is_shown(t) for t in ("title", "left", "right"))
    assert [t.name for t in scene.targets] == scene.target_names(scene.params)
    left, right = scene._text_areas
    assert left.y0 > right.y1 if portrait else left.x1 < right.x0
    assert frames[0] == (["$ " + first["command"]] * 2, [])
    assert any("Exit 2 (expected) · stderr present" in status for _, status in frames)
    assert any(visible.count("line 0") == 2 for visible, _ in frames)
    assert {line for visible, _ in frames for line in visible} >= set(rows)
    visible, status = frames[-1]
    assert "line 0" not in visible and visible[-2:] == ["line 17", "line 17!"]
    assert status == ["Step 2 / 2 · Different stdout", "Exit 0"]
    assert len(scene._history[-1]) == 4  # two highlight bands and two texts
