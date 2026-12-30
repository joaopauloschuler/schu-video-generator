"""Shared fixtures."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

#: OpenRouter's answer seen live on 2026-10-09 for an account requiring Zero Data Retention
#: (`recraft/recraft-v4.1-flash`, `black-forest-labs/flux.2-klein-4b`; Step 63).
LIVE_ZDR_404 = (
    '{"error":{"message":"0 endpoints out of 1 requested are available matching your guardrail restrictions and data policy. '
    'We removed them for the following reasons ...ZDR violation (account settings): 1 endpoint excluded; configurable at '
    'https://openrouter.ai/settings/privacy","code":404,"metadata":{"input_endpoint_count":1,"ineligibility_reasons":'
    '[{"reason":"zdr-violation-by-account","endpoint_count":1,"configure_url":"https://openrouter.ai/settings/privacy"}]}}}'
)


def _absolute_pythonpath() -> None:
    """Make relative ``PYTHONPATH`` entries absolute, so that child processes import the vidgen
    under test: a render worker runs in the project folder, where ``PYTHONPATH=src`` names nothing
    (the worker then fails, or imports another installed vidgen)."""
    entries = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if entries:
        os.environ["PYTHONPATH"] = os.pathsep.join(str(Path(p).resolve()) for p in entries)


_absolute_pythonpath()


def _named_on_command_line(nodeid: str, named: list[str]) -> bool:
    """True when ``nodeid`` is one of the tests named as ``file::test`` on the command line."""
    nodeid = nodeid.replace("\\", "/")
    for arg in named:
        file, _, rest = arg.replace("\\", "/").partition("::")
        tail = f"{Path(file).name}::{rest}"
        start = nodeid.rfind(tail)
        if start != -1 and (start == 0 or nodeid[start - 1] == "/") and nodeid[start + len(tail):][:1] in ("", "[", ":"):
            return True
    return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Leave ``slow`` tests out of the default run.

    They run when the ``-m`` expression names ``slow`` (``-m slow``; everything:
    ``-m "slow or not slow"``) or when a test is named by its node id (``file.py::test``).
    """
    if "slow" in (config.getoption("markexpr") or ""):
        return
    named = [arg for arg in config.args if "::" in arg]
    kept, left_out = [], []
    for item in items:
        slow = item.get_closest_marker("slow") is not None
        (left_out if slow and not _named_on_command_line(item.nodeid, named) else kept).append(item)
    if left_out:
        config.hook.pytest_deselected(items=left_out)
        items[:] = kept


def minimal_config(**overrides: Any) -> dict[str, Any]:
    """A small valid raw config mapping."""
    data: dict[str, Any] = {
        "title": "Test video",
        "scenes": [
            {
                "id": "intro",
                "type": "text_card",
                "params": {"text": "Hello"},
                "beats": [{"text": "Hello there."}, {"text": "Second beat."}],
            },
            {"id": "main", "type": "text_card", "params": {"text": "Main"}, "beats": [{"id": "custom", "text": "One two three four."}]},
        ],
    }
    data.update(overrides)
    return data


def yaml_as_json(path: Path) -> Any:
    """The YAML file ``path`` as an editor hands it to a JSON Schema: JSON values only (a date is text)."""
    return json.loads(json.dumps(yaml.safe_load(path.read_text(encoding="utf-8")), default=str))


@pytest.fixture
def make_project(tmp_path: Path) -> Callable[..., Path]:
    """Write a project folder with the given raw config; returns its directory."""

    def make(data: dict[str, Any] | None = None, name: str = "video.yaml", folder: str = "proj") -> Path:
        root = tmp_path / folder
        root.mkdir(parents=True, exist_ok=True)
        data = minimal_config() if data is None else data
        text = json.dumps(data) if name.endswith(".json") else yaml.safe_dump(data, sort_keys=False)
        (root / name).write_text(text, encoding="utf-8")
        return root

    return make


@pytest.fixture(autouse=True)
def _isolate_vidgen_state() -> Iterator[None]:
    """Each test starts with no extension scene types/hooks and no active project."""
    from vidgen import extensions, hooks, registry, runtime

    runtime.clear_context()
    with registry.isolated(), hooks.isolated():
        yield
    runtime.clear_context()
    for name in [n for n in sys.modules if n.startswith(extensions.PACKAGE_PREFIX)]:
        del sys.modules[name]


def write_files(root: Path, files: dict[str, str]) -> None:
    """Write ``{relative path: source}`` under ``root`` (sources are dedented)."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")


def write_clip(path: Path, seconds: float = 4.0, size: str = "64x36", fps: int = 5, audio: bool = True) -> Path:
    """Write a small lossless H.264 test clip with ffmpeg: frame ``n`` is a flat grey (RGB
    ``11.64 (n + 1)``, so a decoded pixel tells which frame shows), with a 440 Hz tone when
    ``audio``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    video = f"color=c=black:s={size}:r={fps}:d={seconds},format=yuv420p,geq=lum='26+10*N':cb=128:cr=128"
    inputs = ["-f", "lavfi", "-i", video] + (["-f", "lavfi", "-i", f"sine=f=440:d={seconds}"] if audio else [])
    codecs = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if audio else [])
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-y", "-v", "error", *inputs, *codecs, str(path)], check=True, capture_output=True)
    return path


def clip_frame_index(grey: float) -> int:
    """The frame number of a :func:`write_clip` clip from a decoded pixel's grey value (0-255)."""
    return round(grey * 219 / 2550) - 1


def record_line(folder: Path, beat_id: str, before: float, speech: float, after: float, *, text: str = "one two",
                level: float = 0.3, overrun: float = 0.0, mouth: bool = False) -> Path:
    """Store ``{beat_id}.mp3`` in ``folder`` as ``vidgen tts`` leaves a recording: a tone of ``speech`` seconds between
    silences, with the word times (each word of ``text`` takes an equal share of the speech; the last one is stored
    ``overrun`` seconds past its sound). ``mouth`` stores mouth shapes too: open during the speech."""
    import numpy as np

    from vidgen.sfx import RATE, write_wav
    from vidgen.speech import write_alignment
    from vidgen.cartoon.visemes import REST, VisemeCue, VisemeTrack, write_visemes

    tone = level * np.sin(2 * np.pi * 440 * np.arange(round(speech * RATE)) / RATE)
    mp3 = folder / f"{beat_id}.mp3"
    write_wav(mp3, np.concatenate([np.zeros(round(before * RATE)), tone, np.zeros(round(after * RATE))]).astype(np.float32))
    words, end = text.split(" "), before + speech
    starts, ends = [], []
    for i, word in enumerate(words):
        letters = len(word) + (i < len(words) - 1)   # with the space after it
        starts += [before + speech * i / len(words)] * letters
        ends += [end + overrun if i == len(words) - 1 else before + speech * (i + 1) / len(words)] * letters
    write_alignment(folder, beat_id, text, mp3.read_bytes(),
                    {"characters": list(text), "character_start_times_seconds": starts, "character_end_times_seconds": ends})
    if mouth:
        cues = (VisemeCue(0.0, before, REST), VisemeCue(before, end, "A"), VisemeCue(end, end + after, REST))
        write_visemes(folder, beat_id, text, mp3.read_bytes(), VisemeTrack(cues, "kokoro", "kokoro"))
    return mp3


@pytest.fixture
def needs_chromium() -> None:
    """Skip the test where Playwright's Chromium is not installed: name this fixture first in the test's arguments."""
    pytest.importorskip("playwright.sync_api")
    from vidgen.browser import chromium

    if chromium.missing_dependency() is not None:
        pytest.skip("Chromium for Playwright is not available")


def _node_error(stderr: str) -> str:
    """Node's report without its own stack frames, a long source line cut to the part its ``^`` points at."""
    lines = [line for line in stderr.splitlines() if "(node:internal/" not in line and not line.startswith("Node.js v")]
    for i in range(1, len(lines)):
        if lines[i].strip() and not lines[i].strip("^ \t"):
            start = max(0, lines[i].index("^") - 80)
            lines[i - 1:i + 1] = [lines[i - 1][start:start + 160], lines[i][start:start + 160]]
            break
    return "\n".join(lines).strip()[:3000]


def _link(link: Path, target: Path) -> None:
    """``link`` leads to the file or folder ``target``; a copy where links are not allowed (Windows without its developer mode)."""
    if link.exists():
        return
    try:
        link.symlink_to(target)
    except OSError:
        (shutil.copytree if target.is_dir() else shutil.copyfile)(target, link)


#: The end of every script :func:`run_in_node` runs: ``out`` as JSON, which would turn NaN and Infinity into null.
_PRINT_OUT = """\
console.log("[" + out.map((value, i) => JSON.stringify(value, (key, v) => {
  if (typeof v === "number" && !Number.isFinite(v)) throw new Error(`out[${i}] holds ${v}, which Python would read as None: push Number.isNaN(x) or x === Infinity instead`);
  return ArrayBuffer.isView(v) ? Array.from(v) : v;
}) ?? "null").join(",") + "]");
"""


def run_in_node(tmp_path: Path, script: str, data: Any = None) -> Any:
    """Run ``script``, an ES module, in Node.js and return the list ``out`` it filled; skip without Node.js.

    It imports by name what a ``web`` page can: ``three``, ``three/addons/...`` and every ``vidgen/...`` module (not
    the other shipped libraries), in ``tmp_path``, whose files it can read. Given: ``out`` (push results that JSON can
    hold; a typed array becomes a list, NaN and Infinity fail the test, undefined is ``None``), ``err(f)`` (the message
    of the error ``f()`` throws, or null) and, when it is not ``None``, ``data``. A script that fails fails the test
    with Node's message; its line numbers are those of ``script``::

        out = run_in_node(tmp_path, "import * as M from 'vidgen/motion'; out.push(M.ramp(0, 2, 1));")
    """
    from vidgen.web.loaded import ADDONS_FOLDER, MODULES_FOLDER, PARTS_FOLDER, THREE_FILES, VIDGEN_MODULES, vidgen_file

    __tracebackhide__ = True
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    three = vidgen_file(f"three/{THREE_FILES[0]}")
    modules = [vidgen_file(f"{MODULES_FOLDER}/{file}") for file in VIDGEN_MODULES.values()]
    packages = {
        "three": ([*(three.with_name(name) for name in THREE_FILES), three.with_name(ADDONS_FOLDER)],
                  {".": f"./{THREE_FILES[0]}", f"./{ADDONS_FOLDER}/*": f"./{ADDONS_FOLDER}/*",
                   "./examples/jsm/*": f"./{ADDONS_FOLDER}/*"}),
        "vidgen": ([*modules, modules[0].parents[1] / PARTS_FOLDER],
                   {f"./{PARTS_FOLDER}/*": f"./{PARTS_FOLDER}/*",
                    **{name.replace("vidgen", ".", 1): f"./{file}" for name, file in VIDGEN_MODULES.items()}}),
    }
    for name, (paths, exports) in packages.items():
        package = tmp_path / "node_modules" / name
        package.mkdir(parents=True, exist_ok=True)
        for path in paths:
            _link(package / path.name, path)
        (package / "package.json").write_text(json.dumps({"name": name, "type": "module", "exports": exports}), encoding="utf-8")
    given = "const out = [], err = (f) => { try { f(); return null; } catch (e) { return e.message; } };"
    if data is not None:
        given += f" const data = {json.dumps(data)};"
    # on the first line of the script, so that its lines keep their numbers
    (tmp_path / "script.mjs").write_text(f"{given} {script}\n{_PRINT_OUT}", encoding="utf-8")
    try:
        done = subprocess.run([node, "--preserve-symlinks", "script.mjs"], cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=240, check=False)
    except subprocess.TimeoutExpired:
        pytest.fail("the script still ran in Node after 240 s")
    if done.returncode != 0:
        pytest.fail(f"the script failed in Node:\n{_node_error(done.stderr)}")
    return json.loads(done.stdout.rstrip("\n").rpartition("\n")[2])   # what the script itself logged comes before


@pytest.fixture(scope="session", autouse=True)
def _own_manim_media_folder(tmp_path_factory: pytest.TempPathFactory) -> None:
    """This test process keeps Manim's cached text and formula SVGs in a folder of its own: in the shared ``media``
    of the current folder, two test runs at once can read each other's half-written files."""
    from manim import config

    config.media_dir = str(tmp_path_factory.mktemp("manim") / "media")


@pytest.fixture(autouse=True)
def _no_baked_maps_in_the_real_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pages drawn by tests keep no baked maps unless a test gives its own store: the user's cache folder stays untouched."""
    monkeypatch.setenv("VIDGEN_BAKED_CACHE_MB", "0")


@pytest.fixture(autouse=True)
def _no_real_colab_locks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Tests never touch the real per-session colab locks and "last call" stamps (a running keepalive reads them)."""
    monkeypatch.setattr("vidgen.colab.LOCK_DIR", tmp_path / "colab-locks")


@pytest.fixture(autouse=True)
def _no_real_ssh_to_colab(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Tests never run the real ssh of ``Colab(via="ssh")``: ``colab ssh --proxy-mode -s NAME``
    creates a missing session (it is billed), and ``~/.cache/vidgen/ssh`` stays untouched."""
    def refuse(args: list[str], *rest: object) -> object:
        raise AssertionError(f"a test ran real ssh: {args[:1]}; give Colab a fake runner or via='exec'")

    monkeypatch.setattr("vidgen.colab_ssh.run_ssh", refuse)
    monkeypatch.setattr("vidgen.colab_ssh.SOCKET_DIR", tmp_path / "colab-ssh")
    monkeypatch.setattr("vidgen.colab_ssh.KEY", tmp_path / "colab-ssh-key" / "colab_ed25519")  # ~/.ssh stays untouched


@pytest.fixture(autouse=True)
def _no_sweep_of_the_real_temp_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test never deletes real ``vidgen-share-*`` folders: tests of the sweep pass their own folder or run in a subprocess."""
    from vidgen.videogen import host_guard

    real_sweep = host_guard.sweep_stale_shares
    monkeypatch.setattr(host_guard, "sweep_stale_shares", lambda temp_root=None: real_sweep(temp_root) if temp_root is not None else [])
