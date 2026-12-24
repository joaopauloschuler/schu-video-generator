"""vidgen remote (vidgen.remote, vidgen.colab, vidgen.colab_vm) with a fake `colab` CLI whose VM is a
folder: colab_vm.py's actions run for real there, and the "vidgen" it starts is a small script."""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import time
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path

import pytest

from vidgen import colab_vm, remote
from vidgen.colab import (NO_COMPILER_FLAG, Colab, ColabError, CommandResult, comfy_compiler_off, files_archive,
                          package_hash, source_archive)
from vidgen.errors import VidgenError

FAKE_VIDGEN = '''import json, pathlib, sys
print("[1/1] chase: rendering", file=sys.stderr, flush=True)
args = sys.argv[1:]
if "paid" in args:   # one paid clip: a ledger line, a take, a changed pick
    with open("videogen-ledger.jsonl", "a", encoding="utf-8") as ledger:
        ledger.write('{"event": "submit", "job_id": "vm"}\\n')
    pathlib.Path("videogen").mkdir(exist_ok=True)
    pathlib.Path("videogen/take.mp4").write_bytes(b"take")
    pathlib.Path("picks.json").write_text("the VM's")
if "fail" in args:
    print("error: something broke", file=sys.stderr)
    sys.exit(3)
root = pathlib.Path.cwd().resolve()
(root / "output").mkdir(exist_ok=True)
(root / "output" / "v.mp4").write_bytes(b"mp4")
(root / "build" / "final").mkdir(parents=True, exist_ok=True)
(root / "build" / "final" / "timings.json").write_text("{}")
(root / "build" / "final" / "frames.json").write_text("{}")
(root / "audio").mkdir(exist_ok=True)
(root / "audio" / "new.mp3").write_bytes(b"mp3")
print(json.dumps({"ok": True, "args": args, "outputs": {
    "video": str(root / "output" / "v.mp4"), "timings": str(root / "build/final/timings.json"),
    "frames": str(root / "build/final/frames.json"), "thumbnail": None}}))
'''


class FakeColab:
    """`colab` for one VM folder: sessions and exec of colab_vm.py; also the transfers (copies)."""

    def __init__(self, vm: Path, vidgen_hash: str | None) -> None:
        self.vm = vm
        self.calls: list[list[str]] = []
        self.dropped = 0
        self.failing: set[str] = set()   # the actions (or "download") that lose their connection
        colab_vm.MARKER.parent.mkdir(parents=True, exist_ok=True)
        if vidgen_hash:
            colab_vm.MARKER.write_text(vidgen_hash, encoding="utf-8")

    def local(self, remote_path: str) -> Path:
        if remote_path.startswith(str(self.vm)):
            return Path(remote_path)
        return self.vm / remote_path.lstrip("/")

    def __call__(self, args: list[str], timeout_seconds: float) -> CommandResult:
        self.calls.append(args)
        command = args[1]
        if command == "sessions":
            return CommandResult(0, "[ltx] gpu-l4-x | Hardware: L4 | Shape: Standard")
        assert command == "exec" and Path(args[-1]).name == "colab_vm.py"
        if self.dropped:
            self.dropped -= 1
            return CommandResult(1, "RuntimeError: Connection was lost.")
        env = dict(a.split("=", 1) for a in args if "=" in a and a.startswith("VIDGEN_"))
        if env["VIDGEN_ACTION"] in self.failing:
            return CommandResult(1, "RuntimeError: Connection was lost.")
        for key in ("VIDGEN_PROJECT", "VIDGEN_ARCHIVE"):
            if env.get(key):
                env[key] = str(self.local(env[key]))
        out = io.StringIO()
        with redirect_stdout(out):
            colab_vm.main(env)
        return CommandResult(0, out.getvalue())

    def upload(self, pairs: list[tuple[Path, str]]) -> None:
        for local, remote_path in pairs:
            self.calls.append(["colab", "upload", str(local), remote_path])
            target = self.local(remote_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(local, target)

    def download(self, remote_path: str, local: Path) -> int:
        self.calls.append(["colab", "download", remote_path, str(local)])
        if "download" in self.failing:
            raise ColabError("the download broke")
        shutil.copyfile(self.local(remote_path), local)
        return local.stat().st_size

    def prestart_env(self) -> dict[str, str]:
        return {}

    def close(self) -> None:
        self.calls.append(["colab", "close"])

    def names(self) -> list[str]:
        return [c[1] if c[1] != "exec" else next(a for a in c if a.startswith("VIDGEN_ACTION")) for c in self.calls]


@pytest.fixture()
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    vm = tmp_path / "vm"
    monkeypatch.setattr(colab_vm, "MARKER", vm / "content" / ".vidgen_setup_vidgen_done")
    monkeypatch.setattr(colab_vm, "SETUP_LOG", vm / "content" / "setup_vidgen.log")
    fake_bin = tmp_path / "fake_vidgen"
    fake_bin.write_text(f"#!{sys.executable}\n{FAKE_VIDGEN}", encoding="utf-8")
    fake_bin.chmod(0o755)
    monkeypatch.setattr(remote, "VM_VIDGEN", str(fake_bin))
    monkeypatch.setattr(remote, "VM_PROJECTS", str(vm / "content" / "projects"))
    project = tmp_path / "my project"
    (project / "assets").mkdir(parents=True)
    (project / "video.yaml").write_text("title: x\n", encoding="utf-8")
    (project / "assets" / "a.png").write_bytes(b"png")
    (project / "build").mkdir()
    (project / "build" / "big.bin").write_bytes(b"cache")
    (project / "ltx-test").mkdir()
    (project / "ltx-test" / "x.mp4").write_bytes(b"x")

    def make(vidgen_hash: str | None = "c0de") -> tuple[FakeColab, Colab]:
        fake = FakeColab(vm, vidgen_hash)
        lines: list[str] = []
        colab = Colab("ltx", runner=fake, sleep=lambda s: None, say=lines.append, lock_dir=tmp_path / "locks", via="exec",
                      transfer_factory=lambda c: fake)  # type: ignore[arg-type, return-value]
        colab.lines = lines  # type: ignore[attr-defined]
        return fake, colab

    return project, make


def _run(project: Path, colab: Colab, args: list[str]) -> int:
    run = remote.RemoteRun(colab, project, args, json_commands=("render",),
                           exclude=(*remote.EXCLUDED_DIRS, "ltx-test"), local_hash="c0de")
    return run.run()


@pytest.mark.slow
def test_render_syncs_changed_files_runs_and_brings_back_outputs(setup) -> None:
    project, make = setup
    fake, colab = make()
    assert _run(project, colab, ["render"]) == 0
    vm_project = fake.vm / "content" / "projects" / "my_project"
    assert (vm_project / "video.yaml").is_file() and (vm_project / "assets" / "a.png").is_file()
    assert not (vm_project / "build" / "big.bin").exists() and not (vm_project / "ltx-test").exists()
    assert (project / "output" / "v.mp4").read_bytes() == b"mp4"
    assert (project / "build" / "final" / "timings.json").is_file()
    assert not (project / "build" / "final" / "frames.json").exists()   # build/ stays on the VM
    assert (project / "audio" / "new.mp3").is_file()                     # made by the run
    text = "\n".join(colab.lines)  # type: ignore[attr-defined]
    assert "[1/1] chase: rendering" in text and "brought back 3 file(s)" in text
    assert json.loads((vm_project / ".vidgen-remote" / "run.out").read_text())["args"] == ["render", "--json"]
    assert fake.names()[:4] == ["sessions", "VIDGEN_ACTION=state", "upload", "VIDGEN_ACTION=begin"]
    assert fake.names()[-2:] == ["download", "VIDGEN_ACTION=returned"] and fake.names().count("download") == 1   # one result tar
    # The second run asks nothing first (the VM's file list is cached) and sends no file.
    fake.calls.clear()
    assert _run(project, colab, ["render"]) == 0, "\n".join(colab.lines[-8:])  # type: ignore[attr-defined]
    names = fake.names()
    assert names[:3] == ["sessions", "upload", "VIDGEN_ACTION=begin"] and "VIDGEN_ACTION=state" not in names
    assert "0 of 3 files to send" in "\n".join(colab.lines)  # type: ignore[attr-defined]
    # The VM lost the project (a new session): begin reports the missing files, a second tar sends them.
    shutil.rmtree(vm_project)
    fake.calls.clear()
    assert _run(project, colab, ["render"]) == 0
    assert fake.names().count("upload") == 2 and (vm_project / "video.yaml").is_file()
    assert "the VM lacks 3 more file(s)" in "\n".join(colab.lines)  # type: ignore[attr-defined]


def test_failure_shows_the_log_tail_and_returns_the_exit_code(setup) -> None:
    project, make = setup
    fake, colab = make()
    fake.dropped = 1   # the first exec drops and is retried
    assert _run(project, colab, ["validate", "fail"]) == 3
    text = "\n".join(colab.lines)  # type: ignore[attr-defined]
    assert "exit code 3" in text and "error: something broke" in text.split("last lines of the log")[1]
    assert "download" not in fake.names()   # the run made nothing


def test_other_code_on_the_vm_fails_with_the_setup_command(setup) -> None:
    project, make = setup
    _, colab = make(vidgen_hash="0ld")
    with pytest.raises(ColabError, match=r"has vidgen 0ld, this computer's code is c0de.*setup_session.py.* ltx --vidgen-only"):
        _run(project, colab, ["render"])
    _, colab = make(vidgen_hash=None)
    colab_vm.MARKER.unlink()
    with pytest.raises(VidgenError, match="has no vidgen"):
        _run(project, colab, ["render"])
    # With a cached file list the check happens in the begin exec.
    run = remote.RemoteRun(colab, project, ["render"], local_hash="c0de")
    run.remember_files({})
    fake, colab = make(vidgen_hash="0ld")
    run.colab = colab
    with pytest.raises(ColabError, match="has vidgen 0ld"):
        run.run()
    assert "VIDGEN_ACTION=state" not in fake.names()


def test_unknown_session_is_an_error_without_fallback(setup) -> None:
    project, make = setup
    _, colab = make()
    colab.session = "other"
    with pytest.raises(ColabError, match="no Colab session 'other'"):
        _run(project, colab, ["render"])


def test_with_json_named_files_and_changes() -> None:
    assert remote.with_json(["render", "--preview"], ["render"]) == (["render", "--preview", "--json"], False)
    assert remote.with_json(["render", "--json"], ["render"]) == (["render", "--json"], True)
    assert remote.with_json(["studio"], ["render"]) == (["studio"], False)
    assert remote.changed_files({"a": "1", "b": "2"}, {"a": "1", "b": "3"}) == ["b"]
    assert remote.vm_name(Path("my project!")) == "my_project_"


def test_poll_sends_whole_lines_until_the_run_ends(tmp_path: Path) -> None:
    run = tmp_path / colab_vm.RUN_DIR
    run.mkdir()
    (run / "run.id").write_text("r1")
    (run / "run.pid").write_text("999999999")
    (run / "run.log").write_bytes(b"one\ntw")
    env = {"VIDGEN_PROJECT": str(tmp_path), "VIDGEN_OFFSET": "0"}
    (run / "run.rc").write_text("0")
    reply = colab_vm.poll(env)
    assert reply["done"] and reply["log"] == "one\ntw" and reply["run"]["rc"] == 0
    (run / "run.rc").unlink()
    (run / "run.pid").write_text(str(__import__("os").getpid()))
    reply = colab_vm.poll(env)
    assert not reply["done"] and reply["log"] == "one\n" and reply["offset"] == 4


def test_package_hash_and_archives(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src" / "vidgen" / "__pycache__").mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (repo / "src" / "vidgen" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "src" / "vidgen" / "__pycache__" / "a.cpython-313.pyc").write_bytes(b"cache")
    first = package_hash(repo / "src" / "vidgen")
    (repo / "src" / "vidgen" / "__pycache__" / "b.pyc").write_bytes(b"more cache")
    assert package_hash(repo / "src" / "vidgen") == first
    (repo / "src" / "vidgen" / "a.py").write_text("x = 2\n", encoding="utf-8")
    assert package_hash(repo / "src" / "vidgen") != first
    import tarfile
    with tarfile.open(source_archive(repo, tmp_path / "s.tar.gz")) as tar:
        assert sorted(tar.getnames()) == ["vidgen-src/pyproject.toml", "vidgen-src/src/vidgen/a.py"]
    with tarfile.open(files_archive(repo, ["pyproject.toml"], tmp_path / "f.tar.gz")) as tar:
        assert tar.getnames() == ["pyproject.toml"]
    with pytest.raises(ColabError, match="not vidgen's source folder"):
        source_archive(tmp_path, tmp_path / "t.tar.gz")


def test_run_env_adds_the_vm_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEEP", "1")
    assert colab_vm.run_env(tmp_path / "missing.env")["KEEP"] == "1"
    env_file = tmp_path / "vidgen.env"
    env_file.write_text("VIDGEN_WEBGL=gpu\n# note\n\nLD_LIBRARY_PATH=/a:/b=c\n", encoding="utf-8")
    env = colab_vm.run_env(env_file)
    assert env["VIDGEN_WEBGL"] == "gpu" and env["LD_LIBRARY_PATH"] == "/a:/b=c" and env["KEEP"] == "1"
    assert "# note" not in env


def test_results_are_the_named_and_the_changed_files(tmp_path: Path) -> None:
    for rel in ("output/a.mp4", "build/final/timings.json", "build/y", "audio/n.mp3"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x")
    p = str(tmp_path)
    run = tmp_path / colab_vm.RUN_DIR
    run.mkdir()
    (tmp_path / "video.yaml").write_text("sent", encoding="utf-8")
    before = {"run": "r1", "exclude": ["build", "output"], "files": colab_vm.file_stamps(tmp_path, ["build", "output", "audio"])}
    (run / colab_vm.BEFORE).write_text(json.dumps(before), encoding="utf-8")
    (run / "run.id").write_text("r1", encoding="utf-8")
    doc = json.dumps({"config": f"{p}/video.yaml", "outputs": {"video": f"{p}/output/a.mp4", "timings": f"{p}/build/final/timings.json"},
                      "other": [f"{p}/build/y", "/elsewhere/z", f"{p}/../{tmp_path.name}/video.yaml", f"{p}/output/a.mp4", f"{p}/output/gone.mp4"]})
    assert colab_vm.named_files(doc, tmp_path) == ["video.yaml", "output/a.mp4", "build/final/timings.json"]
    (run / "run.out").write_text(doc, encoding="utf-8")
    assert colab_vm.results(tmp_path) == ["output/a.mp4", "build/final/timings.json", "audio/n.mp3"]   # video.yaml did not change
    (run / "run.id").write_text("r0", encoding="utf-8")
    assert colab_vm.results(tmp_path) == []   # before.json is of another run
    packed = colab_vm.pack(tmp_path, ["output/a.mp4", "audio/n.mp3"])
    assert packed["files"] == {"output/a.mp4": 1, "audio/n.mp3": 1} and packed["size"] > 0
    assert colab_vm.pack(tmp_path, [])["archive"] is None


def test_begin_starts_a_run_once_and_checks_the_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(colab_vm, "start", lambda env, proc=None: {"started": True, "run": {"id": env["VIDGEN_RUN"]}})
    project = tmp_path / "p"
    archive = tmp_path / "sync.tar"
    want = {"a.txt": __import__("hashlib").sha256(b"A").hexdigest()}
    (tmp_path / "src").mkdir()
    remote.sync_archive(tmp_path / "src", [], want, archive)
    env = {"VIDGEN_PROJECT": str(project), "VIDGEN_RUN": "r1", "VIDGEN_ARCHIVE": str(archive), "VIDGEN_CHECK": "1"}
    assert colab_vm.begin(env) == {"started": False, "missing": ["a.txt"]} and archive.is_file()
    (tmp_path / "src" / "a.txt").write_bytes(b"A")
    remote.sync_archive(tmp_path / "src", ["a.txt"], want, archive)
    assert colab_vm.begin(env)["started"] and not archive.exists() and (project / "a.txt").read_bytes() == b"A"
    (project / colab_vm.RUN_DIR / "run.id").write_text("r1")
    assert colab_vm.begin(env)["started"] is False     # a retried begin of the same run does nothing


def test_lock_waits_for_another_call_and_takes_over_a_stale_one(tmp_path: Path) -> None:
    now = [1000.0]
    colab = Colab("ltx", runner=lambda a, t: CommandResult(0, ""), sleep=lambda s: now.__setitem__(0, now[0] + s),
                  say=lambda line: None, lock_dir=tmp_path, wall=lambda: now[0], via="exec")
    colab.lock_path.write_text(json.dumps({"pid": 1, "until": 1005.0}), encoding="utf-8")
    colab.run(["exec", "-s", "ltx"], 30)
    assert now[0] > 1005.0 and not colab.lock_path.exists()   # waited until the holder's call ended
    colab.lock_path.write_text("", encoding="utf-8")            # unreadable and old: garbage
    now[0] += 100
    __import__("os").utime(colab.lock_path, (now[0] - 50, now[0] - 50))
    colab.run(["exec", "-s", "ltx"], 30)
    assert not colab.lock_path.exists()


def test_retries_pause_longer_each_time(tmp_path: Path) -> None:
    pauses: list[float] = []
    colab = Colab("ltx", runner=lambda a, t: CommandResult(124, "(timed out after 30 s)"), sleep=pauses.append,
                  say=lambda line: None, lock_dir=tmp_path, via="exec")
    with pytest.raises(ColabError, match="kept failing"):
        colab.vm("state")
    assert pauses == [3.0, 10.0, 20.0, 30.0]


@pytest.mark.parametrize(("argv", "via"), [([], "ssh"), (["--via", "exec"], "exec")])
def test_remote_via_flag_reaches_colab(argv: list[str], via: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import cli, colab

    made: list[str] = []

    class FakeColab:
        def __init__(self, session: str, *, cli: str, via: str) -> None:
            made.append(via)

        def __enter__(self) -> FakeColab:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    class FakeRun:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def run(self) -> int:
            return 0

    monkeypatch.setattr(colab, "Colab", FakeColab)
    monkeypatch.setattr(remote, "RemoteRun", FakeRun)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["remote", *argv, "ltx", "render"]) == 0
    assert made == [via]


def _ssh_runner(fake: FakeColab):
    """The SshLink runner of a VM folder: scripts run colab_vm.main here, rsync runs for real
    (test_colab_rsync's fake `ssh` on PATH), master checks succeed."""
    import shlex
    import subprocess

    def run(args: list[str], timeout: float, stdin: object = None, stdout: object = None) -> CommandResult:
        if args[0] == "rsync":
            fake.calls.append(["colab", "rsync"])
            done = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
            return CommandResult(done.returncode, done.stdout + done.stderr)
        if "-O" in args or "-N" in args:
            return CommandResult(0, "")
        words = shlex.split(args[-1])
        if words[0] == "stat":
            path = fake.local(words[3])
            return CommandResult(0, f"{path.stat().st_size}\n{colab_vm.sha256_file(path)}  {path}")
        if words[0] == "cat":
            fake.calls.append(["colab", "download"])
            shutil.copyfile(fake.local(words[1]), stdout)  # type: ignore[arg-type]
            return CommandResult(0, "")
        env = dict(w.split("=", 1) for w in words[words.index("--") + 1:words.index("python3")])
        fake.calls.append(["colab", "exec", f"VIDGEN_ACTION={env['VIDGEN_ACTION']}"])
        out = io.StringIO()
        with redirect_stdout(out):
            colab_vm.main(env)
        return CommandResult(0, out.getvalue())

    return run


@pytest.mark.slow
@pytest.mark.skipif(shutil.which("rsync") is None or sys.platform == "win32", reason="no local rsync")
def test_ssh_route_syncs_with_rsync_deletes_there_and_brings_back_build(setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_colab_rsync import FAKE_SSH

    from vidgen.colab_ssh import SshLink

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "ssh").write_text(f"#!{sys.executable}\n{FAKE_SSH}", encoding="utf-8")
    (bin_dir / "ssh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{__import__('os').pathsep}{__import__('os').environ['PATH']}")
    monkeypatch.setenv("FAKE_SSH_LOG", str(tmp_path / "ssh.log"))
    project, _ = setup
    fake = FakeColab(tmp_path / "vm", "c0de")
    key = tmp_path / "key"
    key.write_text("k", encoding="utf-8")
    lines: list[str] = []
    colab = Colab("ltx", runner=fake, sleep=lambda s: None, say=lines.append, lock_dir=tmp_path / "locks",
                  ssh_factory=lambda c: SshLink(c.session, runner=_ssh_runner(fake), key=key, socket_dir=tmp_path / "ssh",
                                                listed=c.sessions, say=c.say, multiplex=True))
    vm_project = fake.vm / "content" / "projects" / "my_project"
    (vm_project / "build").mkdir(parents=True)
    (vm_project / "build" / "big.bin").write_bytes(b"the VM's cache")
    (vm_project / "stale.txt").write_text("deleted here", encoding="utf-8")
    assert _run(project, colab, ["render"]) == 0, "\n".join(lines[-8:])
    names = fake.names()
    assert names[:4] == ["sessions", "VIDGEN_ACTION=leftover", "rsync", "VIDGEN_ACTION=begin"]
    assert names[-4:] == ["VIDGEN_ACTION=poll", "download", "VIDGEN_ACTION=returned", "rsync"] and "upload" not in names
    assert set(names[4:-3]) == {"VIDGEN_ACTION=poll"}
    assert (vm_project / "video.yaml").is_file() and not (vm_project / "stale.txt").exists()
    assert (vm_project / "build" / "big.bin").read_bytes() == b"the VM's cache" and not (vm_project / "ltx-test").exists()
    assert (project / "output" / "v.mp4").read_bytes() == b"mp4"                 # named by the document
    assert (project / "build" / "final" / "frames.json").is_file()               # build/ comes back
    assert (project / "build" / "big.bin").read_bytes() == b"the VM's cache"     # the newer copy wins
    assert (project / "audio" / "new.mp3").is_file()
    text = "\n".join(lines)
    assert "sync (rsync over ssh)" in text and "1 deleted there" in text and "fetched output/v.mp4" in text


def test_exec_route_keeps_the_tar_sync(setup, monkeypatch: pytest.MonkeyPatch) -> None:
    from vidgen import colab_rsync

    monkeypatch.setattr(colab_rsync, "run", lambda *a, **k: pytest.fail("the exec route ran rsync"))
    monkeypatch.setattr(colab_rsync, "available", lambda: True)
    project, make = setup
    fake, colab = make()
    assert _run(project, colab, ["validate"]) == 0
    assert fake.names()[:4] == ["sessions", "VIDGEN_ACTION=state", "upload", "VIDGEN_ACTION=begin"]


def test_comfy_args_come_from_proc_and_tell_whether_the_compiler_is_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proc = tmp_path / "proc"
    for pid, argv in {"7": ["bash", "-c", "cd /content/ComfyUI; python main.py --port 8188"],
                      "9": ["python", "main.py", "--listen", "127.0.0.1", "--port", "8188", "--disable-comfy-compiler"]}.items():
        (proc / pid).mkdir(parents=True)
        (proc / pid / "cmdline").write_bytes(b"\0".join(w.encode() for w in argv) + b"\0")
    assert colab_vm.comfy_args(proc) == ["--listen", "127.0.0.1", "--port", "8188", "--disable-comfy-compiler"]
    assert colab_vm.state({}, proc)["comfy"]["args"][-1] == "--disable-comfy-compiler"
    (proc / "9" / "cmdline").write_bytes(b"python\0other.py\0")
    assert colab_vm.comfy_args(proc) is None    # a shell whose text names main.py is not ComfyUI
    replies = iter([{"comfy": {"args": ["--port", "8188", NO_COMPILER_FLAG]}}, {"comfy": {"args": ["--port", "8188"]}},
                    {"comfy": {"args": None}}])
    monkeypatch.setattr(Colab, "vm", lambda self, action, **env: next(replies))
    session = Colab("s")
    assert [comfy_compiler_off(session) for _ in range(3)] == [True, False, None]


@dataclass
class Synced:
    """A project here, its folder on the fake VM, and ``run(*args)`` of ``vidgen remote`` there."""

    project: Path
    vm_project: Path
    fake: FakeColab
    lines: list[str]
    run: Callable[..., int]

    def wait_for_the_vm(self) -> None:
        deadline = time.time() + 10
        while not (self.vm_project / colab_vm.RUN_DIR / "run.rc").is_file():
            assert time.time() < deadline
            time.sleep(0.01)


def _mirror(link: object, args: list[str], what: str) -> object:
    """``colab_rsync.run`` between two folders: up mirrors (and deletes) all but the left-out folders, down copies ``build/``."""
    from vidgen.colab_rsync import Moved

    source, dest = (Path(text.removeprefix("root@colab:")) for text in args[-2:])
    if "--delete" not in args:
        if (source / "build").is_dir():
            shutil.copytree(source / "build", dest / "build", dirs_exist_ok=True)
        return Moved()
    left_out = {arg.removeprefix("--exclude=").lstrip("/") for arg in args if arg.startswith("--exclude=")}
    dest.mkdir(parents=True, exist_ok=True)
    for folder in (dest, source):
        for entry in [entry for entry in folder.iterdir() if entry.name not in left_out]:
            if folder == source:
                (shutil.copytree if entry.is_dir() else shutil.copy2)(entry, dest / entry.name)
            else:
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    return Moved()


@pytest.fixture(params=["rsync", "tar"])
def synced(request: pytest.FixtureRequest, setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Synced:
    from vidgen import colab_rsync

    project, make = setup
    fake, colab = make()
    lines = colab.lines  # type: ignore[attr-defined]
    if request.param == "rsync":
        fake.script = lambda script, env: fake(["colab", "exec", *(f"{k}={v}" for k, v in env.items()), "-f", str(script)], 30)  # type: ignore[attr-defined]
        colab = Colab("ltx", runner=fake, sleep=lambda s: None, say=lines.append, lock_dir=tmp_path / "locks",
                      ssh_factory=lambda c: fake)  # type: ignore[arg-type, return-value]
        monkeypatch.setattr(colab_rsync, "available", lambda: True)
        monkeypatch.setattr(colab_rsync, "rsh", lambda link: "ssh")
        monkeypatch.setattr(colab_rsync, "run", _mirror)
    (project / "videogen-ledger.jsonl").write_text('{"event": "submit", "job_id": "old"}\n', encoding="utf-8")
    (project / "picks.json").write_text("sent", encoding="utf-8")
    return Synced(project, fake.vm / "content" / "projects" / "my_project", fake, lines,
                  lambda *args: _run(project, colab, list(args)))


def _ledger_jobs(project: Path) -> list[str]:
    return [json.loads(line)["job_id"] for line in (project / "videogen-ledger.jsonl").read_text(encoding="utf-8").splitlines()]


def test_a_failed_run_brings_its_results_back_and_keeps_its_exit_code(synced: Synced) -> None:
    assert synced.run("generate", "paid", "fail") == 3
    assert (synced.project / "videogen" / "take.mp4").read_bytes() == b"take"
    assert _ledger_jobs(synced.project) == ["old", "vm"] and (synced.project / "picks.json").read_text() == "the VM's"
    assert "vidgen failed on ltx (exit code 3)" in "\n".join(synced.lines)
    synced.fake.calls.clear()
    assert synced.run("generate", "paid", "fail") == 3
    assert synced.fake.names().count("download") == 1   # only the second run's results
    assert (synced.vm_project / "videogen" / "take.mp4").is_file() and _ledger_jobs(synced.vm_project)[:2] == ["old", "vm"]


def test_results_of_a_lost_run_come_back_before_the_next_upload(synced: Synced) -> None:
    synced.fake.failing = {"poll"}
    with pytest.raises(ColabError, match="the next `vidgen remote ltx` fetches its results first"):
        synced.run("generate", "paid")
    synced.wait_for_the_vm()
    synced.fake.failing = set()
    # Meanwhile, here: a paid job, a newer pick, a deleted file.
    with (synced.project / "videogen-ledger.jsonl").open("a", encoding="utf-8") as ledger:
        ledger.write('{"event": "submit", "job_id": "here"}\n')
    (synced.project / "picks.json").write_text("newer here", encoding="utf-8")
    os.utime(synced.project / "picks.json", (time.time() + 60, time.time() + 60))
    (synced.project / "assets" / "a.png").unlink()
    assert synced.run("validate", "fail") == 3
    for project in (synced.project, synced.vm_project):
        assert (project / "videogen" / "take.mp4").read_bytes() == b"take"
        assert _ledger_jobs(project) == ["old", "here", "vm"]
        assert (project / "picks.json").read_text() == "newer here"
    assert not (synced.project / "assets" / "a.png").exists()
    assert [path.read_text() for path in (synced.project / remote.UNPLACED).glob("*/picks.json")] == ["the VM's"]
    assert "kept your picks.json, changed here since the run started; the VM's is .vidgen-remote/unplaced/" in "\n".join(synced.lines)


def test_a_broken_download_keeps_the_exit_code_and_nothing_is_sent_until_the_results_are_here(synced: Synced) -> None:
    synced.fake.failing = {"download"}
    assert synced.run("generate", "paid", "fail") == 3
    assert "results not brought back (the download broke); the next `vidgen remote ltx` brings them back" in synced.lines[-1]
    (synced.project / "video.yaml").write_text("title: y\n", encoding="utf-8")
    with pytest.raises(ColabError, match="the download broke"):
        synced.run("validate", "fail")
    assert (synced.vm_project / "videogen" / "take.mp4").is_file() and _ledger_jobs(synced.vm_project) == ["old", "vm"]
    assert (synced.vm_project / "video.yaml").read_text() == "title: x\n"
    synced.fake.failing = set()
    assert synced.run("validate", "fail") == 3
    assert (synced.project / "videogen" / "take.mp4").is_file() and _ledger_jobs(synced.project) == ["old", "vm"]
    assert (synced.vm_project / "video.yaml").read_text() == "title: y\n"


def test_a_run_still_going_on_stops_the_next_one_before_the_project_changes(synced: Synced) -> None:
    run = synced.vm_project / colab_vm.RUN_DIR
    run.mkdir(parents=True)
    (run / "run.id").write_text("r1", encoding="utf-8")
    (run / "run.pid").write_text(str(os.getpid()), encoding="utf-8")
    with pytest.raises(ColabError, match="run r1 is still going on in .*my_project"):
        synced.run("validate")
    assert [path.name for path in synced.vm_project.iterdir()] == [colab_vm.RUN_DIR]


def test_a_run_whose_results_cannot_be_packed_still_reports_its_exit_code(synced: Synced, monkeypatch: pytest.MonkeyPatch) -> None:
    def full_disk(project: Path, relpaths: list[str]) -> dict[str, object]:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(colab_vm, "pack", full_disk)
    assert synced.run("generate", "paid", "fail") == 3
    assert "No space left on device" in synced.lines[-1]


def test_a_ledger_gets_the_lines_it_lacks_in_order(tmp_path: Path) -> None:
    (tmp_path / "vm.jsonl").write_text("a\nb\nc\n", encoding="utf-8")
    ledger = tmp_path / "videogen-ledger.comfyui.jsonl"
    ledger.write_text("b\nz", encoding="utf-8")   # no newline at its end
    for _ in range(2):
        assert remote.place_file(tmp_path / "vm.jsonl", tmp_path, ledger.name, tmp_path / "unplaced", 0.0)
        assert ledger.read_text(encoding="utf-8") == "b\nz\na\nc\n"


def test_a_lost_run_that_made_nothing_does_not_stop_the_next_one(synced: Synced) -> None:
    synced.fake.failing = {"poll"}
    with pytest.raises(ColabError):
        synced.run("validate", "fail")
    synced.wait_for_the_vm()
    synced.fake.failing = set()
    (synced.project / "video.yaml").write_text("title: changed\n", encoding="utf-8")
    assert synced.run("generate", "paid", "fail") == 3   # the files just sent are not the lost run's results
    assert (synced.vm_project / "video.yaml").read_text() == "title: changed\n"
    assert (synced.project / "videogen" / "take.mp4").is_file() and synced.fake.names().count("download") == 1


def test_an_edit_here_since_the_run_started_is_kept_whatever_the_vms_clock_says(tmp_path: Path) -> None:
    started = time.time() - 100
    pick, unplaced = tmp_path / "picks.json", tmp_path / "unplaced"

    def place(here: float, there: float) -> bool:
        source = tmp_path / "from_the_vm"
        source.write_text("the VM's", encoding="utf-8")
        pick.write_text("here", encoding="utf-8")
        os.utime(source, (there, there))
        os.utime(pick, (here, here))
        return remote.place_file(source, tmp_path, "picks.json", unplaced, started)

    assert not place(here=started + 10, there=started + 50)   # edited during the run, before the VM wrote its own
    assert pick.read_text() == "here" and (unplaced / "picks.json").read_text() == "the VM's"
    assert place(here=started - 1, there=started - 600)       # sent with the run; the VM's clock is behind
    assert pick.read_text() == "the VM's"
    assert place(here=started - 1, there=started + 600)       # the VM's clock is ahead
    assert pick.stat().st_mtime <= time.time()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["picks.json", "unplaced"]
