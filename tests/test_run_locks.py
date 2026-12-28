"""Stopped and overlapping runs: folder locks (``vidgen.filelock``) and scene workers that end with
their parent."""

from __future__ import annotations

import errno
import logging
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config, write_files
from vidgen import filelock
from vidgen.errors import VidgenError
from vidgen.filelock import LOCKS_DIR, folder_lock, try_lock
from vidgen.project import Project
from vidgen.render import ffmpeg as ff
from vidgen.render import pipeline
from vidgen.render.worker import PARENT_ENDED_EXIT_CODE
from vidgen.tts import get_provider
from vidgen.tts import run as tts_run
from vidgen.videogen import frames, sheets, shots, workflow
from vidgen.videogen.models import Catalog


@contextmanager
def held_by_another_run(path: Path, owner: str = "4321") -> Iterator[None]:
    """Hold the lock file as another process does: through an open file ``folder_lock`` does not know."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" + owner.encode("ascii"))
    fd = os.open(path, os.O_RDWR)
    try:
        assert try_lock(fd)
        yield
    finally:
        os.close(fd)


def is_locked(path: Path) -> bool:
    fd = os.open(path, os.O_RDWR)
    try:
        return not try_lock(fd)
    finally:
        os.close(fd)


# ----- the lock -----------------------------------------------------------------------------------


def test_lock_is_re_entrant_and_free_afterwards(tmp_path: Path) -> None:
    path = tmp_path / LOCKS_DIR / "preview.lock"
    with folder_lock(path, "x"):
        with folder_lock(path, "x"):
            assert is_locked(path)
        assert is_locked(path)
        assert path.read_bytes()[1:] == str(os.getpid()).encode("ascii")
    assert path.is_file() and not is_locked(path)
    with pytest.raises(ValueError), folder_lock(path, "x"):
        raise ValueError
    assert not is_locked(path)


@pytest.mark.parametrize(("owner", "named"), [("4321", " (process 4321)"), ("", "")])
def test_held_lock_names_folder_and_process(tmp_path: Path, owner: str, named: str) -> None:
    path = tmp_path / "preview.lock"
    with held_by_another_run(path, owner):
        with pytest.raises(VidgenError) as error, folder_lock(path, "the renders in build/preview/"):
            pytest.fail("the lock is held")
        assert str(error.value) == f"another run of vidgen{named} is writing the renders in build/preview/; wait for it to finish, or stop it"
    with folder_lock(path, "x"):   # the refused attempt left nothing behind
        assert is_locked(path)


def test_unsupported_lock_warns_and_goes_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def unsupported(fd: int) -> bool:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(filelock, "try_lock", unsupported)
    path = tmp_path / "preview.lock"
    with caplog.at_level(logging.WARNING), folder_lock(path, "x"), folder_lock(path, "x"):
        pass
    assert [r.getMessage() for r in caplog.records] == [f"cannot lock {path} (No locks available): do not start a second run of vidgen that writes x"]


def test_lock_file_that_cannot_be_opened_warns(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    (tmp_path / "build").write_text("a file", encoding="utf-8")
    with caplog.at_level(logging.WARNING), folder_lock(tmp_path / "build" / "preview.lock", "x"):
        pass
    assert len(caplog.records) == 1


# ----- who takes it -------------------------------------------------------------------------------


def test_tts_is_refused_before_it_plans_and_a_dry_run_is_not(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    project = Project.load(make_project())
    lock = project.build_dir / LOCKS_DIR / "audio.lock"
    tts_run.run_tts(project, dry_run=True, out=lambda line: None)
    assert not lock.exists()
    with held_by_another_run(lock):
        tts_run.run_tts(project, dry_run=True, out=lambda line: None)
        monkeypatch.setattr(tts_run, "plan_tts", lambda *args: pytest.fail("planned"))
        with pytest.raises(VidgenError, match=r"process 4321\) is writing the narration in audio/;"):
            tts_run.run_tts(project, out=lambda line: None)


def test_variant_audio_has_its_own_lock(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(minimal_config(variants={"es": {"voice": {"voice_id": "other"}}}))
    project = Project.load(root, variant="es")

    def plan(*args: Any) -> None:
        assert is_locked(project.build_dir / LOCKS_DIR / "audio_es.lock")
        raise VidgenError("planned")

    monkeypatch.setattr(tts_run, "plan_tts", plan)
    with pytest.raises(VidgenError, match="planned"):
        tts_run.run_tts(project)


def test_a_config_leaves_the_shared_audio_folder_only_while_no_run_writes_it(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    root = make_project(minimal_config(scenes=[{"id": "intro", "type": "text_card", "params": {"text": "Tea"}, "beats": [{"text": "Tea."}]}]), name="tea.yaml")
    coffee, tea = Project.load(make_project()), Project.load(root / "tea.yaml")
    coffee.audio_dir.mkdir()
    (coffee.audio_dir / "intro_b1.mp3").write_bytes(b"coffee")
    (coffee.audio_dir / "intro_b1.hash").write_text(get_provider(coffee.voice()).cache_key("Hello there."), encoding="utf-8")
    shared = coffee.build_dir / LOCKS_DIR / "audio.lock"
    with held_by_another_run(shared), pytest.raises(VidgenError, match="the narration in audio/;"):
        tts_run.run_tts(tea)
    assert tea.audio_dir == coffee.audio_dir

    def plan(*args: Any) -> None:
        assert is_locked(tea.build_dir / LOCKS_DIR / "audio_tea.yaml.lock") and not is_locked(shared)
        raise VidgenError("planned")

    monkeypatch.setattr(tts_run, "plan_tts", plan)
    with pytest.raises(VidgenError, match="planned"):
        tts_run.run_tts(tea)


def test_renders_of_one_folder_are_refused(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    project = Project.load(make_project())
    monkeypatch.setattr(pipeline, "_run_worker", lambda *args: pytest.fail("rendered"))
    pipeline.render_scenes(project, True, [])
    lock = project.build_dir / LOCKS_DIR / "preview.lock"
    assert not lock.exists()   # nothing to render: no lock
    with held_by_another_run(lock):
        pipeline.render_scenes(project, True, [])
        for render in (lambda: pipeline.render_scenes(project, True, ["intro"]), lambda: pipeline.render_project(project, preview=True)):
            with pytest.raises(VidgenError, match=r"process 4321\) is writing the renders in build/preview/;"):
                render()


def _pay_for_sheets(project: Project) -> None:
    sheets.run_sheets(project, pay=True, out=lambda line: None)


def _pay_for_frames(project: Project) -> None:
    frames.run_frames(project, [], pay=True, out=lambda line: None)


def _pay_for_shots(project: Project) -> None:
    workflow.run_shots(project, pay=True, out=lambda line: None, catalog=Catalog((), 0.0, "cache"))


@pytest.mark.parametrize(("pay", "planner"), [
    (_pay_for_sheets, (sheets, "plan_sheets")), (_pay_for_frames, (frames, "plan_frames")), (_pay_for_shots, (shots, "plan_shots")),
], ids=["sheets", "frames", "shots"])
def test_a_second_paid_run_is_refused_before_it_plans(
    make_project: Any, monkeypatch: pytest.MonkeyPatch, pay: Callable[[Project], None], planner: tuple[Any, str],
) -> None:
    project = Project.load(make_project())
    monkeypatch.setattr(*planner, lambda *args, **kwargs: pytest.fail("planned"))
    with held_by_another_run(project.build_dir / LOCKS_DIR / "videogen_paid.lock"), pytest.raises(VidgenError) as error:
        pay(project)
    assert str(error.value) == (
        "another run of vidgen (process 4321) is writing the paid pictures and clips (videogen-ledger.jsonl); wait for it to finish, or stop it"
    )


def test_a_dry_run_of_the_sheets_takes_no_lock(make_project: Any) -> None:
    project = Project.load(make_project())
    lock = project.build_dir / LOCKS_DIR / "videogen_paid.lock"
    sheets.run_sheets(project, out=lambda line: None)
    assert not lock.exists()
    with held_by_another_run(lock):
        sheets.run_sheets(project, out=lambda line: None)


def test_an_old_partial_video_is_removed_before_ffmpeg_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    partial = tmp_path / "film.partial.mp4"
    partial.write_bytes(b"old")

    def run_ffmpeg(ffmpeg: str, args: list[str], what: str) -> None:
        assert not partial.exists()
        Path(args[-1]).write_bytes(b"new")

    monkeypatch.setattr(ff, "run_ffmpeg", run_ffmpeg)
    ff._write_video("ffmpeg", [], tmp_path / "film.mp4", "joining")
    assert (tmp_path / "film.mp4").read_bytes() == b"new" and not partial.exists()


# ----- the worker ends with its parent ------------------------------------------------------------


@pytest.mark.slow
def test_watcher_ends_the_process_when_its_stdin_closes() -> None:
    code = (
        "import sys, time\nfrom vidgen.render.worker import watch_parent\nwatch_parent()\n"
        "print(repr(sys.stdin.read()), flush=True)\ntime.sleep(30)\n"   # stdin itself is empty now
    )
    process = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert process.stdin is not None and process.stdout is not None
    try:
        assert process.stdout.readline().strip() == b"''"
        assert process.poll() is None
        process.stdin.close()
        assert process.wait(timeout=5) == PARENT_ENDED_EXIT_CODE
    finally:
        process.kill()
        process.stdout.close()


@pytest.mark.slow
@pytest.mark.skipif(os.name == "nt", reason="SIGINT")
def test_interrupted_worker_that_does_not_end_is_ended() -> None:
    code = (
        "import signal, time\nfrom vidgen.render import worker\nworker.WORKER_END_SECONDS = 0.3\nworker.limit_interrupt()\n"
        "try:\n    print('ready', flush=True)\n    time.sleep(30)\nexcept KeyboardInterrupt:\n    print('cleaning', flush=True)\n    time.sleep(30)\n"
    )
    process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    assert process.stdout is not None
    try:
        assert process.stdout.readline() == b"ready\n"
        process.send_signal(signal.SIGINT)
        assert process.stdout.readline() == b"cleaning\n"
        assert process.wait(timeout=5) == 130
    finally:
        process.kill()
        process.stdout.close()


@pytest.mark.parametrize(("error", "steps"), [
    (ValueError, ["closed", 5.0]),
    (KeyboardInterrupt, [5.0, "closed", 5.0]),   # the worker cleans up first
])
def test_failed_render_step_closes_the_pipe_and_waits(
    make_project: Any, monkeypatch: pytest.MonkeyPatch, error: type[BaseException], steps: list[Any],
) -> None:
    calls: list[Any] = []

    class Pipe:
        def close(self) -> None:
            calls.append("closed")

        def read1(self, size: int) -> bytes:
            return b"progress: frame 1\n"

    class Process:
        stdin = stdout = Pipe()

        def wait(self, timeout: float | None = None) -> int:
            calls.append(timeout)
            raise subprocess.TimeoutExpired("worker", 5.0)

    def fail(line: str) -> None:
        raise error

    monkeypatch.setattr(pipeline.subprocess, "Popen", lambda cmd, **kwargs: Process())
    with pytest.raises(error):
        pipeline._run_worker(Project.load(make_project()), True, "intro", no_audio=True, live=False, on_progress=fail)
    assert calls == steps


@pytest.mark.slow
@pytest.mark.render
@pytest.mark.skipif(os.name == "nt", reason="SIGKILL")
def test_killed_render_takes_its_worker_with_it(make_project: Any, tmp_path: Path) -> None:
    """The scene locks a file and sleeps; the lock is free as soon as its process is gone."""
    alive, started = tmp_path / "alive.lock", tmp_path / "started"
    source = f"""
        import os, time
        from pathlib import Path
        from vidgen.api import *
        from vidgen.filelock import try_lock

        @scene("sleeper")
        class Sleeper(NarratedScene):
            def construct(self):
                assert try_lock(os.open({str(alive)!r}, os.O_RDWR | os.O_CREAT))
                Path({str(started)!r}).touch()
                time.sleep(60)
    """
    root = make_project(minimal_config(
        preview={"width": 160, "height": 90, "fps": 5}, scenes=[{"id": "a", "type": "sleeper", "beats": [{"text": "One."}]}],
    ))
    write_files(root, {"extensions/sleeper.py": source})
    log_file = tmp_path / "render.log"
    with log_file.open("wb") as log:
        render = subprocess.Popen([sys.executable, "-m", "vidgen", "render", str(root), "--preview", "--no-audio"], stdout=log, stderr=log)
    try:
        deadline = time.monotonic() + 60
        while not started.exists():
            assert render.poll() is None and time.monotonic() < deadline, log_file.read_text(encoding="utf-8")
            time.sleep(0.1)
        assert is_locked(alive)
    finally:
        render.send_signal(signal.SIGKILL)
        render.wait()
    deadline = time.monotonic() + 5
    while is_locked(alive):
        assert time.monotonic() < deadline, "the worker outlived its parent"
        time.sleep(0.1)
