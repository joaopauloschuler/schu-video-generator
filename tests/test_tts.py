"""TTS: ElevenLabs requests, caching, `vidgen tts`, audio status, variants. No network (urlopen mocked)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
import yaml

from conftest import minimal_config, write_files
from vidgen import tts
from vidgen.cli import main
from vidgen.config import VoiceConfig
from vidgen.errors import Interrupted, VidgenError
from vidgen.next_command import tts_command
from vidgen.project import Project, find_config_file
from vidgen.speech import write_alignment
from vidgen.tts.elevenlabs import ElevenLabsProvider
from vidgen.tts.run import TTSPlan

KEY = "sk_test_SECRET_key_1234567890"
KPHI3 = Path("/home/claude/work/kphi3_paper_video")


class FakeResponse:
    def __init__(self, body: bytes, content_type: str | None = None) -> None:
        self.body = body
        self.headers = {"Content-Type": content_type} if content_type else {}

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


def http_error(code: int, body: str, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    msg = Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError("https://api.elevenlabs.io/x", code, "err", msg, io.BytesIO(body.encode()))


class FakeAPI:
    """Replaces urllib.request.urlopen. ``responses`` is a list of exceptions/bytes/FakeResponse consumed in
    order; when exhausted, each call returns ``b"MP3:" + text``."""

    def __init__(self) -> None:
        self.requests: list[urllib.request.Request] = []
        self.timeouts: list[float] = []
        self.responses: list[Any] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.requests.append(request)
        self.timeouts.append(timeout)
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item if isinstance(item, FakeResponse) else FakeResponse(item)
        return FakeResponse(b"MP3:" + self.body(-1)["text"].encode())

    def body(self, i: int) -> dict[str, Any]:
        return json.loads(self.requests[i].data)

    def texts(self) -> list[str]:
        return [json.loads(r.data)["text"] for r in self.requests]


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeAPI:
    fake = FakeAPI()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setenv("ELEVENLABS_API_KEY", KEY)
    # the texts these tests store as MP3s stand for sound; tests/test_media_check.py tests real files
    monkeypatch.setattr("vidgen.media_check.audio_duration", lambda path: 1.0)
    return fake


@pytest.fixture
def no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)


def provider(**voice: Any) -> ElevenLabsProvider:
    return ElevenLabsProvider(VoiceConfig(**voice), sleep=lambda s: None)


def all_files_text(root: Path) -> str:
    return "".join(p.read_bytes().decode("utf-8", errors="replace") for p in root.rglob("*") if p.is_file())


# ----- provider ---------------------------------------------------------------------------------


def test_request_url_body_headers(api: FakeAPI) -> None:
    p = provider(voice_id="abc", output_format="mp3_22050_32", settings={"stability": 0.3})
    assert p.synthesize("Hello.", "Before.", "After.") == b"MP3:Hello."
    (req,) = api.requests
    assert req.full_url == "https://api.elevenlabs.io/v1/text-to-speech/abc?output_format=mp3_22050_32"
    assert req.get_method() == "POST"
    assert req.get_header("Xi-api-key") == KEY
    assert req.get_header("Content-type") == "application/json"
    assert req.get_header("Accept") == "audio/mpeg"
    assert api.timeouts == [120.0]
    assert api.body(0) == {
        "text": "Hello.",
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.3, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True},
        "previous_text": "Before.",
        "next_text": "After.",
    }


def test_context_off_and_edges(api: FakeAPI) -> None:
    provider(context=False).synthesize("A", "prev", "next")
    provider().synthesize("B", None, "next")
    assert "previous_text" not in api.body(0) and "next_text" not in api.body(0)
    assert "previous_text" not in api.body(1) and api.body(1)["next_text"] == "next"


def test_key_read_at_call_time(api: FakeAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    p = provider()
    monkeypatch.setenv("ELEVENLABS_API_KEY", "  other_key\n")
    p.synthesize("x")
    assert api.requests[0].get_header("Xi-api-key") == "other_key"
    assert "other_key" not in repr(vars(p))


def test_http_error_message_has_status_and_body_but_no_key(api: FakeAPI) -> None:
    api.responses = [http_error(401, f'{{"detail": "invalid api key {KEY}"}}' + "x" * 2000)]
    with pytest.raises(VidgenError) as info:
        provider().synthesize("x")
    msg = str(info.value)
    assert "HTTP 401" in msg and "invalid api key" in msg
    assert KEY not in msg and "***" in msg
    assert len(msg) < 700
    assert info.value.__cause__ is None and info.value.__suppress_context__
    assert len(api.requests) == 1  # 401 is not retried


def test_retry_transient_then_success() -> None:
    sleeps: list[float] = []
    p = ElevenLabsProvider(VoiceConfig(), sleep=sleeps.append)
    fake = FakeAPI()
    fake.responses = [http_error(503, "busy"), TimeoutError("timed out"), http_error(429, "slow", {"Retry-After": "7"}), b"ok"]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(urllib.request, "urlopen", fake)
        mp.setenv("ELEVENLABS_API_KEY", KEY)
        assert p.synthesize("x") == b"ok"
    assert sleeps == [2.0, 4.0, 7.0]
    assert len(fake.requests) == 4


def test_retry_gives_up(api: FakeAPI) -> None:
    sleeps: list[float] = []
    p = ElevenLabsProvider(VoiceConfig(), sleep=sleeps.append, retries=2)
    api.responses = [http_error(500, "boom") for _ in range(3)]
    with pytest.raises(VidgenError, match="HTTP 500: boom"):
        p.synthesize("x")
    assert len(sleeps) == 2 and len(api.requests) == 3


def test_network_error(api: FakeAPI) -> None:
    api.responses = [urllib.error.URLError(OSError("Name or service not known"))]
    with pytest.raises(VidgenError, match="cannot reach ElevenLabs: OSError: Name or service not known"):
        provider().synthesize("x")
    assert len(api.requests) == 1  # not transient: no retry


def test_unexpected_error_is_scrubbed(api: FakeAPI) -> None:
    api.responses = [ValueError(f"Invalid header value {KEY!r}")]
    with pytest.raises(VidgenError) as info:
        provider().synthesize("x")
    assert KEY not in str(info.value)


def test_empty_response(api: FakeAPI) -> None:
    api.responses = [b""]
    with pytest.raises(VidgenError, match="empty response"):
        provider().synthesize("x")


HTML = b"  <html><body>Service moved " + KEY.encode() + b" " + b"x" * 500 + b"</body></html>"
JSON_ERROR = json.dumps({"detail": f"no credits for {KEY}"}).encode()


@pytest.mark.parametrize("timestamps", [False, True], ids=["plain", "timestamps"])
@pytest.mark.parametrize(
    ("body", "content_type", "named"),
    [
        (HTML, "text/html; charset=utf-8", "text/html"),
        (HTML, None, "no content type"),
        (HTML, "audio/mpeg", "audio/mpeg"),
        (JSON_ERROR, "application/json", "application/json"),
        (b"Maintenance", "text/plain", "text/plain"),
    ],
)
def test_a_reply_without_audio_changes_no_file(make_project, api: FakeAPI, capsys, timestamps: bool, body: bytes, content_type, named: str) -> None:
    root = make_project(lines_config("A.", voice={"timestamps": timestamps}))
    old = FakeResponse(json.dumps({"audio_base64": base64.b64encode(b"old").decode()}).encode()) if timestamps else b"old"
    api.responses = [old, FakeResponse(body, content_type)]
    assert run(root) == 0
    before = {p: p.read_bytes() for p in (root / "audio").glob("*.*") if p.is_file()}
    assert run(root, "--force") == 1
    err = capsys.readouterr().err
    quoted = body.decode().strip().replace(KEY, "***")[:200]
    assert f"ElevenLabs returned no audio ({named}): {quoted}\n" in err and KEY not in err
    assert len(api.requests) == 2   # not sent again
    assert {p: p.read_bytes() for p in (root / "audio").glob("*.*") if p.is_file()} == before and recorded(root) == [b"old"]


@pytest.mark.parametrize("body", [HTML, JSON_ERROR], ids=["html", "json"])
def test_an_error_page_inside_the_timestamps_reply_is_refused(api: FakeAPI, body: bytes) -> None:
    api.responses = [json.dumps({"audio_base64": base64.b64encode(body).decode()}).encode()]
    with pytest.raises(VidgenError, match="ElevenLabs returned no audio") as info:
        provider().synthesize_timed("x")
    assert KEY not in str(info.value)


@pytest.mark.parametrize("audio", [b"OggS\x00\x02opus", b"<\xff\x01\x02", b"{\xfe\xff\xff"], ids=["opus", "pcm <", "pcm {"])
def test_audio_other_than_mp3_is_accepted(api: FakeAPI, audio: bytes) -> None:
    api.responses = [FakeResponse(audio, "application/octet-stream")]
    assert provider().synthesize("x") == audio


def test_cache_key_format() -> None:
    p = provider(voice_id="v", model_id="m", output_format="f")
    settings = json.dumps(
        {"stability": 0.55, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True}, sort_keys=True
    )
    assert p.cache_key("Hi") == hashlib.sha1(f"v|m|f|{settings}|Hi".encode()).hexdigest()
    legacy = hashlib.sha1(b"vmHi").hexdigest()
    assert provider(voice_id="v", model_id="m").matches("Hi", legacy + "\n")
    assert not provider(voice_id="v", model_id="m", settings={"style": 0.1}).matches("Hi", legacy)
    assert not provider(voice_id="v", model_id="m", output_format="mp3_22050_32").matches("Hi", legacy)
    assert not p.matches("Hi", "")


def test_get_provider() -> None:
    assert isinstance(tts.get_provider(VoiceConfig()), ElevenLabsProvider)
    with pytest.raises(VidgenError, match="unknown voice provider"):
        tts.get_provider(VoiceConfig.model_construct(provider="other"))


@pytest.mark.skipif(not (KPHI3 / "audio").is_dir(), reason="kphi3 reference project not available")
def test_kphi3_hash_files_are_accepted(tmp_path: Path) -> None:
    script = json.loads((KPHI3 / "script.json").read_text(encoding="utf-8"))
    data = {
        "title": "kphi3",
        "voice": {"voice_id": script["voice_id"], "model_id": script["model_id"]},
        "scenes": [
            {"id": f"s{i}", "type": "text_card", "beats": s["beats"]} for i, s in enumerate(script["scenes"], 1)
        ],
    }
    root = tmp_path / "kphi3"
    (root / "audio").mkdir(parents=True)
    (root / "video.json").write_text(json.dumps(data), encoding="utf-8")
    for h in (KPHI3 / "audio").glob("*.hash"):
        shutil.copy(h, root / "audio" / h.name)
        (root / "audio" / f"{h.stem}.mp3").write_bytes(b"x")  # status only checks that it exists
    project = Project.load(root)
    states = [s.state for s in tts.audio_status(project)]
    assert len(states) == 27 and set(states) == {"ok"}
    # a different voice setting invalidates them
    data["voice"]["settings"] = {"stability": 0.5}
    (root / "video.json").write_text(json.dumps(data), encoding="utf-8")
    assert {s.state for s in tts.audio_status(Project.load(root))} == {"stale"}


# ----- vidgen tts -------------------------------------------------------------------------------


def run(root: Path, *args: str) -> int:
    return main(["tts", str(root), *args])


def printed_commands(err: str) -> list[list[str]]:
    """The arguments of each ``vidgen`` command that an error says to go on with, as a shell reads them."""
    return [shlex.split(line.partition("vidgen ")[2]) for line in err.splitlines() if "go on with: vidgen " in line or line.startswith("  vidgen ")]


@pytest.mark.slow
def test_tts_generates_all_then_skips(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    assert run(root) == 0
    out = capsys.readouterr().out
    assert "[1/3] generated intro_b1.mp3 (12 chars)" in out
    assert "done: 3 beat(s) generated (43 characters), 0 up to date" in out
    assert api.texts() == ["Hello there.", "Second beat.", "One two three four."]
    # neighbours across scene boundaries
    assert api.body(1)["previous_text"] == "Hello there." and api.body(1)["next_text"] == "One two three four."
    assert "previous_text" not in api.body(0) and "next_text" not in api.body(2)
    audio = root / "audio"
    assert (audio / "custom.mp3").read_bytes() == b"MP3:One two three four."
    p = Project.load(root)
    assert (audio / "custom.hash").read_text(encoding="utf-8") == tts.get_provider(p.config.voice).cache_key(
        "One two three four."
    )
    assert not list(audio.glob(".*.tmp"))  # no temp files left
    assert run(root) == 0
    assert len(api.requests) == 3
    assert "nothing to do: 3 beat(s) up to date" in capsys.readouterr().out
    assert KEY not in all_files_text(root)


def edit(root: Path, fn) -> None:
    import yaml

    data = yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))
    fn(data)
    (root / "video.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def test_text_change_regenerates_only_that_beat(make_project, api: FakeAPI) -> None:
    root = make_project()
    run(root)
    edit(root, lambda d: d["scenes"][0]["beats"][1].update(text="Changed second beat."))
    run(root)
    assert api.texts()[3:] == ["Changed second beat."]  # neighbours' context changed but not regenerated


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(voice={"voice_id": "other"}),
        lambda d: d.update(voice={"model_id": "eleven_turbo_v2"}),
        lambda d: d.update(voice={"output_format": "mp3_22050_32"}),
        lambda d: d.update(voice={"settings": {"style": 0.2}}),
    ],
)
def test_voice_change_regenerates_everything(make_project, api: FakeAPI, change) -> None:
    root = make_project()
    run(root)
    edit(root, change)
    run(root)
    assert len(api.requests) == 6


def test_context_flag_does_not_invalidate(make_project, api: FakeAPI) -> None:
    root = make_project()
    run(root)
    edit(root, lambda d: d.update(voice={"context": False}))
    run(root)
    assert len(api.requests) == 3


def test_force_and_beat(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    run(root, "--beat", "custom")
    assert api.texts() == ["One two three four."]
    assert api.body(0)["previous_text"] == "Second beat."  # context from the full beat list
    run(root, "--beat", "custom")
    assert len(api.requests) == 1
    run(root, "--force", "--beat", "custom", "--beat", "intro_b1")
    assert api.texts()[1:] == ["Hello there.", "One two three four."]  # video order
    run(root, "--force")
    assert len(api.requests) == 6
    capsys.readouterr()


def test_unknown_beat(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(make_project(), "--beat", "nope") == 1
    assert "unknown beat id(s): nope" in capsys.readouterr().err
    assert api.requests == []


def test_dry_run_needs_no_key(make_project, no_key, monkeypatch, capsys: pytest.CaptureFixture[str]) -> None:
    def fail(*a: Any, **k: Any) -> None:
        raise AssertionError("network used")

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    root = make_project()
    assert run(root, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would generate intro_b1.mp3 (12 chars)" in out
    assert "dry run: 3 beat(s) to generate, 43 characters; 0 up to date" in out
    assert not (root / "audio").exists()


def test_missing_key(make_project, no_key, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    assert run(root) == 1
    err = capsys.readouterr().err
    assert "ELEVENLABS_API_KEY" in err and "setx ELEVENLABS_API_KEY" in err and "export ELEVENLABS_API_KEY=" in err
    assert "Traceback" not in err


def test_no_key_needed_when_up_to_date(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    root = make_project()
    run(root)
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    assert run(root) == 0
    capsys.readouterr()


def test_http_error_via_cli(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    api.responses = [b"first", http_error(422, f"bad request for key {KEY}")]
    assert run(root) == 1
    err = capsys.readouterr().err
    assert "beat 'intro_b2': ElevenLabs returned HTTP 422: bad request" in err
    assert "1 of 3 done before the error" in err
    assert KEY not in err
    assert (root / "audio" / "intro_b1.hash").is_file()
    assert not (root / "audio" / "intro_b2.mp3").exists()
    assert KEY not in all_files_text(root)


def test_failed_write_leaves_no_hash(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    root = make_project()
    run(root, "--beat", "intro_b1")
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="New text."))

    def broken_replace(src: Any, dst: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("vidgen.fileio.os.replace", broken_replace)
    assert run(root, "--beat", "intro_b1") == 1
    assert "disk full" in capsys.readouterr().err
    audio = root / "audio"
    assert (audio / "intro_b1.mp3").read_bytes() == b"MP3:Hello there."  # old audio intact
    assert api.texts() == ["Hello there."]   # nothing was paid for: the old recording could not be kept
    assert not list(audio.rglob(".*.tmp"))
    monkeypatch.undo()
    assert tts.audio_status(Project.load(root))[0].state == "stale"


def test_failure_after_the_mp3_is_stale_for_the_old_text_too(make_project, api: FakeAPI, monkeypatch) -> None:
    root = make_project()
    run(root, "--beat", "intro_b1")
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="New text."))

    def failing(*args: Any) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("vidgen.tts.run.write_alignment", failing)
        assert run(root, "--beat", "intro_b1") == 1
    assert (root / "audio" / "intro_b1.mp3").read_bytes() == b"MP3:New text."
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="Hello there."))
    assert tts.audio_status(Project.load(root))[0].state == "stale"


def test_failed_request_keeps_the_old_audio_current(make_project, api: FakeAPI, monkeypatch) -> None:
    root = make_project()
    run(root, "--beat", "intro_b1")

    def failing(*args: Any) -> None:
        raise VidgenError("quota")

    monkeypatch.setattr(ElevenLabsProvider, "synthesize", failing)
    assert run(root, "--beat", "intro_b1", "--force") == 1
    assert tts.audio_status(Project.load(root))[0].state == "ok"


@pytest.fixture
def lock(monkeypatch: pytest.MonkeyPatch):
    """``with lock("a.mp3", ...):`` files with these names cannot be replaced; ``with lock():`` no file can."""
    replace = os.replace

    @contextmanager
    def locked(*names: str, error: BaseException | None = None) -> Iterator[None]:
        def failing(src: Any, dst: Any) -> None:
            if not names or Path(dst).name in names:
                raise error or PermissionError(13, "Permission denied")
            replace(src, dst)

        with monkeypatch.context() as patch:
            patch.setattr("vidgen.fileio.os.replace", failing)
            patch.setattr("vidgen.fileio.RETRY_DELAYS", ())
            yield

    return locked


def timed_reply(text: str) -> bytes:
    times = [float(i) for i in range(len(text))]
    alignment = {"characters": list(text), "character_start_times_seconds": times, "character_end_times_seconds": times}
    return json.dumps({"audio_base64": base64.b64encode(f"MP3:{text}".encode()).decode(), "alignment": alignment}).encode()


@pytest.mark.parametrize("name", ["talk_b1.mp3", "talk_b1.align.json", "talk_b1.hash"])
def test_speech_whose_file_is_locked_is_not_paid_for_again(make_project, api: FakeAPI, lock, capsys, name: str) -> None:
    from vidgen.speech import read_alignment

    root = make_project(lines_config("A.", voice={"timestamps": True}))
    api.responses = [timed_reply("A."), timed_reply("B.")]
    say(root, "A.")
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="B."))
    capsys.readouterr()
    with lock(name):
        errors = [capsys.readouterr().err for _ in range(3) if run(root) == 1]
    assert len(errors) == 3 and all(name in err and "run again to continue" in err for err in errors)
    (take,) = [path for path in (root / "audio" / ".takes").glob("*.mp3") if path.read_bytes() == b"MP3:B."]
    assert f"\nThe paid speech is kept in audio/.takes/{take.name}: the next run uses it without a request\n" in errors[0]
    assert run(root) == 0 and recorded(root) == says("B.") and api.texts() == ["A.", "B."]
    stored = read_alignment(root / "audio", "talk_b1", "B.")
    assert stored is not None and stored["characters"] == ["B", "."]
    assert not (root / "audio" / ".replaced").exists()


@pytest.mark.parametrize("error", [None, KeyboardInterrupt()], ids=["locked", "interrupted"])
def test_the_command_after_a_locked_force_uses_the_new_take(make_project, api: FakeAPI, lock, capsys, error) -> None:
    root = make_project(lines_config("A.", "B."))
    api.responses = [b"old A", b"old B", b"new A", b"new B"]
    run(root)
    capsys.readouterr()
    with lock("talk_b1.mp3", error=error):
        assert run(root, "--force") == (130 if error else 1)
        err = capsys.readouterr().err
        commands = printed_commands(err)
        assert "The paid speech is kept in audio/.takes/" in err and "the command below uses it without a request" in err
        assert commands == [["tts", str(root), "--beat", "talk_b1"], ["tts", str(root), "--force", "--beat", "talk_b2"]]
        assert main(commands[0]) == (130 if error else 1)   # still locked
    assert [main(command) for command in commands] == [0, 0] and recorded(root) == [b"new A", b"new B"]
    assert len(api.requests) == 4 and not (root / "audio" / ".replaced").exists()


def test_a_locked_force_replaces_a_take_with_an_older_hash(make_project, api: FakeAPI, lock, capsys) -> None:
    root = make_project(lines_config("D."))   # its older hash sorts before the current one
    api.responses = [b"old", b"new"]
    run(root)
    (root / "audio" / "talk_b1.hash").write_text(str(ElevenLabsProvider(VoiceConfig()).legacy_cache_key("D.")), encoding="utf-8")
    capsys.readouterr()
    with lock("talk_b1.mp3"):
        assert run(root, "--force") == 1
    (command,) = printed_commands(capsys.readouterr().err)
    assert main(command) == 0 and recorded(root) == [b"new"] and len(api.requests) == 2


def test_a_force_that_cannot_remove_the_old_hash_does_not_claim_to_reuse_the_speech(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    root = make_project(lines_config("A."))
    api.responses = [b"old", b"new"]
    run(root)
    capsys.readouterr()

    def locked(path: Path) -> None:
        raise VidgenError(f"cannot write {path}")

    monkeypatch.setattr("vidgen.tts.run.remove_file", locked)
    assert run(root, "--force") == 1
    err = capsys.readouterr().err
    assert "is kept in audio/.takes/" in err and "but the command below requests the speech again" in err
    assert printed_commands(err) == [["tts", str(root), "--force", "--beat", "talk_b1"]] and recorded(root) == [b"old"]


def test_speech_that_no_file_can_keep_is_not_called_kept(make_project, api: FakeAPI, lock, capsys) -> None:
    root = make_project(lines_config("A."))
    with lock():
        assert run(root) == 1
    err = capsys.readouterr().err
    assert "cannot write" in err and "kept" not in err


def test_vidgens_mp3_whose_hash_was_deleted_is_still_kept(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    run(root)
    kept = put_recording(root, b"MP3:A.")
    api.responses = [b"new"]
    assert run(root) == 0 and recorded(root) == [b"new"] and kept.read_bytes() == b"MP3:A."


def test_hash_written_only_after_mp3(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    from vidgen.tts import cache

    root = make_project()
    real = cache.atomic_write
    calls: list[str] = []

    def spy(path: Path, data: bytes) -> None:
        calls.append(path.name)
        if path.suffix == ".mp3":
            raise OSError("cannot write")
        real(path, data)

    monkeypatch.setattr("vidgen.tts.run.atomic_write", spy)
    assert run(root) == 1
    assert calls == ["intro_b1.mp3"]
    assert not (root / "audio" / "intro_b1.hash").exists()
    capsys.readouterr()


def test_orphans_reported_not_deleted(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    write_files(root, {"audio/old_beat.mp3": "x", "audio/old_beat.hash": "y"})
    run(root, "--dry-run")
    assert "orphaned audio in audio/ (no beat with that id; not deleted): old_beat.mp3" in capsys.readouterr().out
    run(root)
    assert "old_beat.mp3" in capsys.readouterr().out
    assert (root / "audio" / "old_beat.mp3").exists()


# ----- recordings of beats whose id changed -----------------------------------------------------

LINES = ("One.", "Two.", "Three.")


def lines_config(*texts: str, scene: str = "talk", **overrides: Any) -> dict[str, Any]:
    scenes = [{"id": scene, "type": "text_card", "params": {"text": "Hi"}, "beats": [{"text": text} for text in texts]}]
    return minimal_config(scenes=scenes, **overrides)


def recorded(root: Path, **load: Any) -> list[bytes]:
    """The beats' MP3s in video order; every beat must have current audio."""
    project = Project.load(root, **load)
    assert {status.state for status in tts.audio_status(project)} == {"ok"}
    return [status.mp3.read_bytes() for status in tts.audio_status(project)]


def says(*texts: str) -> list[bytes]:
    return [f"MP3:{text}".encode() for text in texts]


def test_inserted_beat_is_the_only_one_voiced(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    make_project(lines_config("New.", *LINES))
    capsys.readouterr()
    assert run(root, "--dry-run", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert [(b["beat"], b["action"], b["characters"]) for b in doc["beats"]] == [
        ("talk_b1", "generate", 4), ("talk_b2", "copy", 0), ("talk_b3", "copy", 0), ("talk_b4", "copy", 0)]
    assert doc["characters"] == 4 and Path(doc["beats"][1]["source"]).name == "talk_b1.mp3"
    assert not (root / "audio" / ".moving").exists()   # a dry run writes nothing
    run(root)
    assert api.texts()[3:] == ["New."] and recorded(root) == says("New.", *LINES)
    assert "copied talk_b2.mp3 from audio/talk_b1.mp3" in capsys.readouterr().out
    assert not (root / "audio" / ".moving").exists()


def test_moved_beats_need_no_request(make_project, api: FakeAPI, monkeypatch) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    make_project(lines_config("Two.", "One.", "Three."))   # swapped
    assert run(root) == 0 and recorded(root) == says("Two.", "One.", "Three.")
    make_project(lines_config("One.", "Three."))   # deleted
    assert run(root) == 0 and recorded(root) == says("One.", "Three.")
    make_project(lines_config("One.", "Three.", scene="speech"))   # renamed scene
    assert run(root) == 0 and recorded(root) == says("One.", "Three.")
    assert (root / "audio" / "talk_b1.mp3").read_bytes() == b"MP3:One."   # the old files stay
    assert len(api.requests) == 3


def test_repeated_lines_keep_their_own_takes(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("Yes.", "Two.", "Yes."))
    api.responses = [b"first yes", b"two"]
    run(root, "--beat", "talk_b1", "--beat", "talk_b2")
    api.responses = [b"second yes"]
    run(root, "--beat", "talk_b3", "--force")
    make_project(lines_config("New.", "Yes.", "Two.", "Yes."))
    run(root)
    assert recorded(root) == [b"MP3:New.", b"first yes", b"two", b"second yes"] and len(api.requests) == 4


def test_no_interruption_loses_a_moving_recording(make_project, api: FakeAPI, monkeypatch) -> None:
    """Killed before or after any write or delete, a run leaves every line's recording: the next
    run asks at most for the new line."""
    from vidgen.tts import cache
    from vidgen.tts import run as tts_run

    class Killed(BaseException):
        pass

    steps = {"left": 0}

    def killing(real: Any) -> Any:
        def step(*args: Any) -> None:
            if steps["left"] == 0:
                raise Killed
            steps["left"] -= 1
            real(*args)
            if steps["left"] == 0:
                raise Killed
            steps["left"] -= 1

        return step

    old, new = ("One.", "Two."), ("Two.", "New.", "One.")
    kills = 0
    while True:
        root = make_project(lines_config(*old), folder=f"p{kills}")
        project = Project.load(root)
        tts_run.run_tts(project, out=lambda line: None)
        make_project(lines_config(*new), folder=f"p{kills}")
        project = Project.load(root)
        steps["left"] = kills
        with monkeypatch.context() as patch:
            for module in (cache, tts_run):
                for name in ("atomic_write", "remove_file"):
                    patch.setattr(module, name, killing(getattr(module, name)))
            try:
                tts_run.run_tts(project, out=lambda line: None)
                killed = False
            except Killed:
                killed = True
        api.requests.clear()
        tts_run.run_tts(project, out=lambda line: None)
        assert set(api.texts()) <= {"New."}, f"killed at step {kills}"
        assert recorded(root) == says(*new) and not (project.audio_dir / ".moving").exists()
        api.requests.clear()
        kills += 1
        if not killed:
            break
    assert kills > 40   # before and after each write and delete


def test_failed_request_midway_keeps_moving_recordings(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    make_project(lines_config("New.", "One.", "Newer.", "Two.", "Three."))
    api.responses = [b"MP3:New.", http_error(401, "quota")]
    assert run(root) == 1
    assert (root / "audio" / "talk_b1.mp3").read_bytes() == b"MP3:New."
    assert run(root) == 0
    assert api.texts()[3:] == ["New.", "Newer.", "Newer."] and recorded(root) == says("New.", "One.", "Newer.", "Two.", "Three.")


def test_failed_request_midway_keeps_both_takes_of_a_repeated_line(make_project, api: FakeAPI) -> None:
    for first, second in ((b"take a", b"take b"), (b"take b", b"take a")):   # either order of the copies' names
        root = make_project(lines_config("Yes.", "Two.", "Yes."), folder=second.decode()[-1])
        api.responses = [first, b"MP3:Two.", second]
        run(root)
        make_project(lines_config("New.", "Yes.", "Two.", "Newer.", "Yes."), folder=root.name)
        api.responses = [b"MP3:New.", http_error(401, "quota")]
        assert run(root) == 1 and run(root) == 0
        assert recorded(root) == [b"MP3:New.", first, b"MP3:Two.", b"MP3:Newer.", second]


@pytest.mark.parametrize("options", [(), ("--force",)])
def test_voicing_one_beat_keeps_the_recordings_other_beats_need(make_project, api: FakeAPI, options: tuple[str, ...]) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    make_project(lines_config("New.", *LINES))
    for beat in ("talk_b1", "talk_b2"):
        run(root, "--beat", beat)
    run(root, "--beat", "talk_b1", *options)
    run(root)
    assert api.texts()[3:] == ["New."] * (1 + len(options)) and recorded(root) == says("New.", *LINES)
    assert not (root / "audio" / ".moving").exists()


def test_force_voices_moved_beats_but_a_failed_force_keeps_them(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    make_project(lines_config("New.", *LINES))
    api.responses = [b"MP3:New.", http_error(401, "quota")]
    assert run(root, "--force") == 1
    run(root)
    assert api.texts()[3:] == ["New.", "One."] and recorded(root) == says("New.", *LINES)
    make_project(lines_config(*LINES))
    run(root, "--force")
    assert api.texts()[5:] == list(LINES) and recorded(root) == says(*LINES)


@pytest.mark.parametrize("interrupted", [False, True])
@pytest.mark.parametrize("failing", [1, 2, 3])
def test_the_command_after_a_stopped_force_pays_for_no_beat_twice(make_project, api: FakeAPI, capsys, failing: int, interrupted: bool) -> None:
    root = make_project(lines_config(*LINES))
    api.responses = [b"old 1", b"old 2", b"old 3"]
    run(root)
    new = [b"new 1", b"new 2", b"new 3"]
    api.responses = [*new[: failing - 1], KeyboardInterrupt() if interrupted else http_error(422, "no credits")]
    capsys.readouterr()
    assert run(root, "--force") == (130 if interrupted else 1)
    err = capsys.readouterr().err
    (command,) = printed_commands(err)
    assert (f"error: beat 'talk_b{failing}': interrupted\n" in err) == interrupted
    ids = [f"talk_b{i}" for i in (1, 2, 3)]
    assert f"{failing - 1} of 3 done before the error; go on with: vidgen tts" in err and "run again" not in err
    assert command == ["tts", str(root), "--force", *(word for beat in ids[failing - 1:] for word in ("--beat", beat))]
    api.responses = new[failing - 1:]
    assert main(command) == 0 and recorded(root) == new
    assert len(api.requests) == 3 + 3 + 1 and api.responses == []   # one request failed


def test_a_failed_clean_up_after_force_does_not_pay_again(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    api.responses = [b"new A", b"new B"]
    capsys.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr("vidgen.tts.run.drop_takes", lambda *args: fail_check())
        assert run(root, "--force") == 1
    commands = printed_commands(capsys.readouterr().err)
    assert commands == [["tts", str(root), "--beat", "talk_b1"], ["tts", str(root), "--force", "--beat", "talk_b2"]]
    assert [main(command) for command in commands] == [0, 0] and recorded(root) == [b"new A", b"new B"] and len(api.requests) == 4


@pytest.mark.parametrize("interrupted", [False, True])
def test_a_stopped_run_lists_its_beats_in_json(make_project, api: FakeAPI, capsys, interrupted: bool) -> None:
    root = make_project(lines_config(*LINES))
    for options in ((), ("--force",)):
        api.responses = [b"1", KeyboardInterrupt() if interrupted else http_error(422, "no credits")]
        assert run(root, "--json", *options) == (130 if interrupted else 1)
        error = json.loads(capsys.readouterr().out)["error"]
        details = error["details"]
        shutil.rmtree(root / "audio")
        assert (details["generated"], details["remaining"]) == (["talk_b1"], ["talk_b2", "talk_b3"])
        assert ("run again to continue" in error["message"]) == (not options)
        assert ("commands" in details) == bool(options) and all(c in error["message"] for c in details.get("commands", []))


def test_the_command_keeps_the_variant_and_only_the_chosen_voices_beats(make_project, api: FakeAPI, capsys) -> None:
    data = lines_config(*LINES, voices={"ana": {"voice_id": "ana"}}, variants={"es": {"voice": {"voice_id": "es"}}})
    for beat in data["scenes"][0]["beats"][1:]:
        beat["voice"] = "ana"
    root = make_project(data)
    api.responses = [http_error(422, "no credits")]
    assert run(root, "--force", "--variant", "es", "--voice", "ana") == 1
    (command,) = printed_commands(capsys.readouterr().err)
    assert command == ["tts", str(root), "--force", "--variant", "es", "--beat", "talk_b2", "--beat", "talk_b3"]


def test_the_command_names_the_project_as_seen_from_the_current_folder(tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "Ana's $film"
    for name in ("video.yaml", "short.yaml"):
        write_files(folder, {name: "{}"})
    (folder / "assets").mkdir()

    def words(here: Path, name: str) -> list[str]:
        monkeypatch.chdir(here)
        command = tts_command(folder / name, force=True, beat_ids=["b1"])
        found = shlex.split(command)[2:-3]
        assert find_config_file(found[0] if found else ".").resolve() == folder / name
        return found

    assert words(folder, "video.yaml") == [] and words(folder, "short.yaml") == ["short.yaml"]
    assert words(tmp_path, "video.yaml") == [folder.name] and words(tmp_path, "short.yaml") == [str(Path(folder.name, "short.yaml"))]
    assert words(folder / "assets", "video.yaml") == [str(folder)]
    line = tts_command(folder / "video.yaml", force=True, beat_ids=["b1"])
    done = subprocess.run(["sh", "-c", line.replace("vidgen tts", "printf '%s|'", 1)], capture_output=True, check=True)
    assert done.stdout.decode() == f"{folder}|--force|--beat|b1|"


def test_a_failed_force_of_a_cold_open_copy_goes_on_with_its_source_first(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config(*LINES, cold_open=["talk_b2"]))
    run(root)
    api.responses = [b"new 1", http_error(422, "no credits")]
    capsys.readouterr()
    assert run(root, "--force") == 1
    (command,) = printed_commands(capsys.readouterr().err)
    assert command[3:] == ["--beat", "talk_b2", "--beat", "cold_open_talk_b2", "--beat", "talk_b3"]
    api.responses = [b"new 2", b"new 3"]
    assert main(command) == 0 and recorded(root) == [b"new 2", b"new 1", b"new 2", b"new 3"]


def test_the_command_keeps_the_users_own_recording_once(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    kept = swap_in(root)
    api.responses = [http_error(422, "no credits")]
    capsys.readouterr()
    assert run(root, "--force") == 1 and kept.read_bytes() == b"mine"
    (command,) = printed_commands(capsys.readouterr().err)
    assert main(command) == 0 and recorded(root) == says("A.", "B.")
    assert [p.name for p in kept.parent.glob("*.mp3")] == [kept.name] and kept.read_bytes() == b"mine"


def test_an_interrupted_run_goes_on_with_the_beats_left(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config(*LINES))
    api.responses = [b"1", KeyboardInterrupt()]
    assert run(root) == 130
    assert capsys.readouterr().err == "error: beat 'talk_b2': interrupted\n(1 of 3 done before the error; run again to continue)\n"
    assert run(root) == 0 and api.texts() == ["One.", "Two.", "Two.", "Three."]


@pytest.mark.parametrize("event", ["progress line", "post_tts"])
def test_an_interruption_after_a_finished_beat_does_not_name_it(make_project, api: FakeAPI, monkeypatch, event: str) -> None:
    from vidgen import hooks
    from vidgen.tts.run import run_tts

    def out(line: str) -> None:
        if event == "progress line" and line.startswith("[1/3]"):
            raise KeyboardInterrupt

    def dispatch(name: str, project: Project, **data: Any) -> hooks.HookContext:
        if name == event:
            raise KeyboardInterrupt
        return hooks.HookContext(project=project, event=name, data=data)

    monkeypatch.setattr(hooks, "dispatch", dispatch)
    root = make_project(lines_config(*LINES))
    with pytest.raises(Interrupted) as stopped:
        run_tts(Project.load(root), force=True, out=out)
    if event == "post_tts":
        assert str(stopped.value) == "interrupted (all 3 beat(s) were voiced)"
        assert stopped.value.details == {"generated": ["talk_b1", "talk_b2", "talk_b3"], "remaining": []}
    else:
        assert stopped.value.details["generated"] == ["talk_b1"] and stopped.value.details["remaining"] == ["talk_b2", "talk_b3"]
        (command,) = printed_commands(str(stopped.value))
        assert command[2:] == ["--force", "--beat", "talk_b2", "--beat", "talk_b3"]


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("stop", [KeyboardInterrupt(), VidgenError("no duration")], ids=["interrupted", "failed"])
def test_a_stop_while_the_visemes_are_made_keeps_the_paid_speech(
    make_project, api: FakeAPI, monkeypatch, capsys, stop: BaseException, force: bool
) -> None:
    from vidgen.tts import run as tts_run

    root = make_project(lines_config("A.", "B.", characters=[{"name": "Ana"}]))
    made: list[str] = []

    def store_visemes(project: Project, audio_dir: Path, beat_id: str, *rest: Any) -> None:
        made.append(beat_id)
        if len(made) == 1:
            raise stop

    monkeypatch.setattr(tts_run, "_store_visemes", store_visemes)
    monkeypatch.setattr(tts_run, "_store_missing_visemes", lambda project, plan, out: made.extend(plan.up_to_date))
    assert run(root, *(["--force"] if force else [])) == (130 if isinstance(stop, KeyboardInterrupt) else 1)
    commands = [["tts", str(root)]]
    if force:
        commands = printed_commands(capsys.readouterr().err)
        assert commands == [["tts", str(root), "--beat", "talk_b1"], ["tts", str(root), "--force", "--beat", "talk_b2"]]
    assert all(main(command) == 0 for command in commands)
    assert api.texts() == ["A.", "B."] and sorted(made) == ["talk_b1", "talk_b1", "talk_b2"]


def test_an_interrupted_force_for_every_language_names_the_languages_left(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    variants = {name: {"language": name, "voice": {"voice_id": name}} for name in ("es", "pt")}
    root = make_project(lines_config("A.", "B.", language="en", variants=variants))
    api.responses = [b"1", b"2", b"3", KeyboardInterrupt()]
    assert run(root, "--force", "--all-languages", "--json") == 130
    error = json.loads(capsys.readouterr().out)["error"]
    commands = printed_commands(error["message"])
    assert commands == [
        ["tts", str(root), "--force", "--variant", "es", "--beat", "talk_b2"], ["tts", str(root), "--force", "--variant", "pt"],
    ]
    assert [shlex.split(command)[1:] for command in error["details"]["commands"]] == commands
    assert [main(command) for command in commands] == [0, 0] and len(api.requests) == 6 + 1

    def interrupted_check(project: Any, plan: Any, providers: Any) -> None:
        if plan.audio_dir.name == "es":
            raise KeyboardInterrupt

    capsys.readouterr()
    monkeypatch.setattr("vidgen.tts.run._check_before_paying", interrupted_check)
    assert run(root, "--force", "--all-languages") == 130   # before the first request in es
    err = capsys.readouterr().err
    assert "error: interrupted\nlanguages not voiced yet: 2; go on with:" in err
    assert printed_commands(err) == [["tts", str(root), "--force", "--variant", name] for name in ("es", "pt")]


def test_a_failed_force_for_every_language_names_the_languages_left(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    variants = {name: {"language": name, "voice": {"voice_id": name}} for name in ("es", "pt")}
    root = make_project(lines_config("A.", "B.", language="en", variants=variants))
    api.responses = [b"1", b"2", b"3", http_error(422, "no credits")]
    assert run(root, "--force", "--all-languages") == 1
    commands = printed_commands(capsys.readouterr().err)
    assert commands == [
        ["tts", str(root), "--force", "--variant", "es", "--beat", "talk_b2"], ["tts", str(root), "--force", "--variant", "pt"],
    ]
    assert [main(command) for command in commands] == [0, 0] and len(api.requests) == 6 + 1

    capsys.readouterr()
    monkeypatch.setattr("vidgen.tts.run._check_before_paying", lambda project, plan, providers: plan.audio_dir.name == "es" and fail_check())
    assert run(root, "--force", "--all-languages", "--beat", "talk_b1") == 1   # fails before the first request in es
    assert printed_commands(capsys.readouterr().err) == [["tts", str(root), "--force", "--variant", name, "--beat", "talk_b1"] for name in ("es", "pt")]


@pytest.mark.parametrize("failing", [None, "es"])
def test_a_failed_post_tts_hook_does_not_pay_for_its_language_again(make_project, api: FakeAPI, monkeypatch, capsys, failing) -> None:
    from vidgen import hooks

    root = make_project(lines_config("A.", language="en", variants={"es": {"language": "es", "voice": {"voice_id": "es"}}}))
    monkeypatch.setattr(hooks, "dispatch", lambda event, project, **data: fail_check() if (event, project.variant) == ("post_tts", failing)
                        else hooks.HookContext(project=project, event=event, data=data))
    assert run(root, "--force", "--all-languages") == 1
    err = capsys.readouterr().err
    assert "all 1 beat(s) were voiced before the error" in err
    assert printed_commands(err) == ([["tts", str(root), "--force", "--variant", "es"]] if failing is None else [])


def fail_check() -> None:
    raise VidgenError("not possible now")


def test_changed_voice_is_voiced_and_timings_move_along(make_project) -> None:
    from vidgen.speech import read_alignment
    from vidgen.tts.run import run_tts

    class Timed(ElevenLabsProvider):
        timings_included = True
        said: list[str] = []

        def synthesize_timed(self, text: str, previous: str | None = None, following: str | None = None) -> tuple[bytes, dict[str, Any]]:
            self.said.append(text)
            times = [float(i) for i in range(len(text))]
            timings = {"characters": list(text), "character_start_times_seconds": times, "character_end_times_seconds": times}
            return text.encode(), timings

    root = make_project(lines_config(*LINES))
    run_tts(Project.load(root), provider=Timed(VoiceConfig()), out=lambda line: None)
    make_project(lines_config("New.", *LINES))
    run_tts(Project.load(root), provider=Timed(VoiceConfig()), out=lambda line: None)
    assert Timed.said == [*LINES, "New."]
    stored = read_alignment(root / "audio", "talk_b4", "Three.")
    assert stored is not None and "".join(stored["characters"]) == "Three."
    make_project(lines_config("Newer.", "New.", *LINES))
    run_tts(Project.load(root), provider=Timed(VoiceConfig(voice_id="other")), out=lambda line: None)
    assert Timed.said[4:] == ["Newer.", "New.", *LINES]


def test_cold_open_and_moved_beats(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    make_project(lines_config("New.", *LINES, cold_open=["talk_b1", "talk_b3"]))   # New., Two.
    run(root)
    assert api.texts()[3:] == ["New."] and recorded(root) == says("New.", "Two.", "New.", *LINES)


def test_variant_copies_moved_beats_from_the_base_folder(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config(*LINES))
    run(root)
    inserted = lines_config("New.", *LINES)["scenes"]
    make_project(lines_config(*LINES, variants={"longer": {"scenes": inserted}}))
    run(root, "--variant", "longer")
    assert api.texts()[3:] == ["New."] and recorded(root, variant="longer") == says("New.", *LINES)
    assert recorded(root) == says(*LINES)


# ----- paid narration is never bought twice --------------------------------------------------------


def say(root: Path, text: str, *args: str) -> list[bytes]:
    """Set the first beat's text, run ``vidgen tts`` and return the recordings."""
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text=text))
    assert run(root, *args) == 0
    return recorded(root)


def test_going_back_to_an_earlier_text_needs_no_request(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    for text in ("A.", "B.", "A.", "B."):
        assert say(root, text) == says(text)
    assert api.texts() == ["A.", "B."]
    assert (root / "audio" / ".takes" / ".gitignore").read_text(encoding="utf-8") == "*\n"
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="A."))
    capsys.readouterr()
    assert run(root, "--dry-run", "--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert (doc["beats"][0]["action"], doc["characters"], doc["estimated_cost"], doc["unknown_cost"]) == ("copy", 0, 0, 0)


def test_timings_survive_going_back(make_project, api: FakeAPI) -> None:
    from vidgen.speech import read_alignment

    root = make_project(lines_config("A.", voice={"timestamps": True}))
    api.responses = [timed_reply("A."), timed_reply("B.")]
    for text in ("A.", "B.", "A."):
        say(root, text)
    stored = read_alignment(root / "audio", "talk_b1", "A.")
    assert stored is not None and stored["characters"] == ["A", "."] and len(api.requests) == 2


def test_a_take_rejected_with_force_never_comes_back(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    api.responses = [b"rejected", b"b", b"good"]
    for text in ("A.", "B.", "A."):   # "rejected" is now also a kept take
        say(root, text)
    assert say(root, "A.", "--force") == [b"good"]
    assert say(root, "B.") == [b"b"] and say(root, "A.") == [b"good"]
    assert len(api.requests) == 3


@pytest.mark.parametrize("renamed", [True, False])
def test_a_rejected_take_in_another_file_never_comes_back(make_project, api: FakeAPI, renamed: bool) -> None:
    """The replaced take is still in the file of a beat id no longer used, or in the base folder."""
    root = make_project(lines_config("A."))
    api.responses = [b"rejected"]
    run(root)
    options: tuple[str, ...] = ()

    def text(line: str) -> None:
        if renamed:
            make_project(lines_config(line, scene="speech"))
        else:
            scenes = lines_config(line, "Only here.")["scenes"]
            make_project(lines_config("A.", variants={"other": {"scenes": scenes}}))

    if not renamed:
        options = ("--variant", "other")
    first = "speech_b1" if renamed else "talk_b1"
    text("A.")
    run(root, *options)
    api.responses = [b"good"]
    run(root, *options, "--beat", first, "--force")
    text("B.")
    run(root, *options)
    text("A.")
    count = len(api.requests)
    run(root, *options)
    assert recorded(root, variant=None if renamed else "other")[0] == b"good" and len(api.requests) == count


def test_a_repeated_line_keeps_its_takes_after_an_edit(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("Yes.", "Yes."))
    api.responses = [b"first", b"second"]
    run(root)
    say(root, "No.")
    assert say(root, "Yes.") == [b"first", b"second"]
    make_project(lines_config("New.", "Yes.", "Yes."))
    run(root)
    assert recorded(root) == [b"MP3:New.", b"second", b"first"] and len(api.requests) == 4   # neither take is lost


def test_the_oldest_takes_go_above_the_limit(make_project, api: FakeAPI, monkeypatch) -> None:
    import os

    from vidgen.tts import cache

    root = make_project(lines_config("A."))
    takes = root / "audio" / ".takes"
    for age, text in enumerate(("A.", "B.", "C."), start=1):
        say(root, text)
        for mp3 in takes.glob("*.mp3"):
            if mp3.read_bytes() == b"MP3:A.":
                os.utime(mp3, (age, age))
    assert len(list(takes.glob("*.mp3"))) == 2
    monkeypatch.setattr(cache, "TAKES_MAX_BYTES", 12)   # two takes of 6 bytes
    say(root, "D.")
    assert sorted(mp3.read_bytes() for mp3 in takes.glob("*.mp3")) == says("B.", "C.")
    assert len(list(takes.glob("*.hash"))) == 2


def test_every_provider_is_checked_before_the_first_request(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    class NotReady(ElevenLabsProvider):
        def check_credentials(self) -> None:
            raise VidgenError("second key missing")

    root = make_project(lines_config("A.", "B."))
    monkeypatch.setattr("vidgen.tts.run.beat_providers", lambda project: {"talk_b1": provider(), "talk_b2": NotReady(VoiceConfig())})
    assert run(root) == 1
    assert "second key missing" in capsys.readouterr().err and api.requests == []


# ----- a beat with nothing to say -------------------------------------------------------------------


def test_beats_with_nothing_to_say_stop_the_run_before_any_request(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("One.", "...", "♪"))
    assert run(root) == 1
    err = capsys.readouterr().err
    assert "nothing to say in talk_b2, talk_b3" in err and "`pause: S`" in err and "`vidgen narration import BEAT_ID.wav`" in err
    assert api.requests == [] and not list(root.glob("audio/*.mp3"))
    assert run(root, "--beat", "talk_b1") == 0 and api.texts() == ["One."]


def test_a_dry_run_names_the_beats_with_nothing_to_say(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("One.", "..."))
    assert run(root, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "  problem: nothing to say in talk_b2 (" in out and "(a real run refuses)" in out
    assert run(root, "--dry-run", "--json") == 0
    (problem,) = json.loads(capsys.readouterr().out)["problems"]
    assert "talk_b2" in problem and api.requests == []


def test_an_own_recording_of_a_beat_with_nothing_to_say_is_fine(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("...", "Two."))
    put_recording(root, b"silence")
    assert run(root) == 0 and api.texts() == ["Two."]
    capsys.readouterr()
    assert main(["validate", str(root)]) == 0 and "nothing to say" not in capsys.readouterr().err


def test_force_keeps_the_audio_of_beats_with_nothing_to_say(make_project, api: FakeAPI, capsys, monkeypatch) -> None:
    root = make_project(lines_config("...", "Two.", "—"))
    with monkeypatch.context() as patch:   # voiced by a version that did not refuse it
        patch.setattr(Project, "says_nothing", lambda self, beat: False)
        assert run(root, "--beat", "talk_b2", "--beat", "talk_b3") == 0
    put_recording(root, b"silence")
    api.requests.clear()
    assert run(root, "--force") == 0 and api.texts() == ["Two."]
    assert (root / "audio" / "talk_b1.mp3").read_bytes() == b"silence"
    capsys.readouterr()
    for beat in ("talk_b1", "talk_b3"):
        assert run(root, "--force", "--beat", beat) == 1 and f"nothing to say in {beat}" in capsys.readouterr().err
    assert api.texts() == ["Two."]


def test_the_emotion_tag_is_not_something_to_say(make_project) -> None:
    config = lines_config("...", "[whispers]", "...", voice={"model_id": "eleven_v3", "emotion": "excited"}, pronunciation={"—": "dash"})
    config["scenes"][0]["beats"][2]["text"] = "—"
    project = Project.load(make_project(config))
    assert project.spoken(project.beat("talk_b1")).spoken == "[excited] ..."
    assert [project.says_nothing(project.beat(f"talk_b{n}")) for n in (1, 2, 3)] == [True, False, False]


def test_validate_warns_about_a_beat_with_nothing_to_say(make_project, no_key, capsys) -> None:
    root = make_project(lines_config("One.", "...", "—"))
    assert main(["validate", str(root)]) == 0
    captured = capsys.readouterr()
    lines = [line for line in (captured.err + captured.out).splitlines() if "nothing to say" in line]
    assert len(lines) == 2 and "beat talk_b2: its text '...'" in lines[0] and "talk_b3" in lines[1]


# ----- a recording without a hash is kept -----------------------------------------------------------


def put_recording(root: Path, audio: bytes, stored_hash: str | None = None) -> Path:
    """Write ``audio`` as the first beat's MP3, as a user would; returns where a run keeps it."""
    folder = root / "audio"
    folder.mkdir(exist_ok=True)
    (folder / "talk_b1.mp3").write_bytes(audio)
    (folder / "talk_b1.hash").unlink(missing_ok=True)
    if stored_hash is not None:
        (folder / "talk_b1.hash").write_text(stored_hash, encoding="utf-8")
    return folder / ".replaced" / f"talk_b1-{hashlib.sha1(audio).hexdigest()[:12]}.mp3"


@pytest.mark.parametrize("stored_hash", [None, "", "not a hash"])
@pytest.mark.parametrize("options", [("--beat", "talk_b1"), ("--force",)])
def test_a_recording_without_a_valid_hash_is_kept(make_project, api: FakeAPI, capsys, stored_hash, options) -> None:
    root = make_project(lines_config("A."))
    kept = put_recording(root, b"\xff\x00 mine", stored_hash)
    assert run(root, *options) == 0 and recorded(root) == says("A.")
    assert kept.read_bytes() == b"\xff\x00 mine"
    assert (kept.parent / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert f"audio/.replaced/{kept.name}" in capsys.readouterr().out


def test_each_different_recording_is_kept_once(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    kept = [put_recording(root, audio) for audio in (b"one", b"two", b"one") if run(root, "--beat", "talk_b1") == 0]
    run(root)
    assert sorted(p.read_bytes() for p in kept[0].parent.glob("*.mp3")) == [b"one", b"two"]
    assert kept[0].read_bytes() == b"one" and kept[1].read_bytes() == b"two"


def test_a_recording_is_kept_when_stored_audio_replaces_it(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A.", "A."))
    run(root)
    kept = put_recording(root, b"mine")
    assert run(root, "--beat", "talk_b1") == 0 and recorded(root) == says("A.", "A.")
    assert kept.read_bytes() == b"mine" and len(api.requests) == 2   # a copy of the other beat, no request


def test_a_dry_run_says_what_it_would_keep_and_writes_nothing(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    kept = put_recording(root, b"mine")
    both = ("--beat", "talk_b1", "--beat", "talk_b2")
    assert run(root, *both, "--dry-run") == 0
    assert "would keep the old talk_b1.mp3" in (out := capsys.readouterr().out) and f"audio/.replaced/{kept.name}" in out
    documents = []
    for options in (("--dry-run", "--json"), ("--json",)):
        assert not kept.parent.exists()
        assert run(root, *both, *options) == 0
        documents.append([b["keeps"] for b in json.loads(capsys.readouterr().out)["beats"]])
    assert documents == [[kept.as_posix(), None]] * 2 and kept.read_bytes() == b"mine"


def test_a_failed_request_leaves_the_recording_and_its_copy(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    kept = put_recording(root, b"mine")
    api.responses = [http_error(401, "{}")]
    assert run(root, "--beat", "talk_b1") == 1
    assert kept.read_bytes() == (root / "audio" / "talk_b1.mp3").read_bytes() == b"mine"
    assert kept.name in capsys.readouterr().out   # printed before the request


def test_no_request_when_a_recording_cannot_be_kept(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    put_recording(root, b"mine")
    (root / "audio" / ".replaced").write_text("a file, not a folder", encoding="utf-8")
    assert run(root, "--beat", "talk_b1") == 1
    err = capsys.readouterr().err
    assert "beat 'talk_b1': cannot keep a copy of" in err and "Traceback" not in err
    assert api.requests == [] and (root / "audio" / "talk_b1.mp3").read_bytes() == b"mine"


# ----- a take that --force replaces is kept ---------------------------------------------------------


def rejected(root: Path) -> list[bytes]:
    """The takes in ``audio/.rejected/``, sorted; each has the name its content gives it."""
    copies = sorted((root / "audio" / ".rejected").glob("*.mp3"))
    assert all(copy.stem.endswith("-" + hashlib.sha1(copy.read_bytes()).hexdigest()[:12]) for copy in copies)
    return sorted(copy.read_bytes() for copy in copies)


def test_a_take_that_force_replaces_is_kept_and_can_be_copied_back(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A.", voice={"voice_id": "V", "timestamps": True}))
    api.responses = [json.dumps({**json.loads(timed_reply("A.")), "audio_base64": base64.b64encode(audio).decode()}).encode() for audio in (b"one", b"two", b"three")]
    run(root)
    audio = root / "audio"
    assert run(root, "--force", "--dry-run") == 0 and not (audio / ".rejected").exists()
    name = f"talk_b1-{hashlib.sha1(b'one').hexdigest()[:12]}"
    assert f"would keep a copy of talk_b1.mp3: audio/.rejected/{name}.mp3\n" in capsys.readouterr().out
    assert run(root, "--force") == 0 and recorded(root) == [b"two"] and rejected(root) == [b"one"]
    assert f"kept a copy of talk_b1.mp3: audio/.rejected/{name}.mp3\n" in capsys.readouterr().out
    assert run(root, "--force", "--json") == 0 and rejected(root) == [b"one", b"two"]
    (beat,) = json.loads(capsys.readouterr().out)["beats"]
    assert Path(beat["keeps"]).read_bytes() == b"two"
    assert (audio / ".rejected" / ".gitignore").read_text(encoding="utf-8") == "*\n"
    for path in audio.glob("talk_b1*"):   # also without any of its files, no run takes it back by itself
        path.unlink()
    assert run(root, "--dry-run") == 0 and "would generate talk_b1.mp3" in capsys.readouterr().out
    for path in (audio / ".rejected").glob(f"{name}.*"):
        shutil.copyfile(path, audio / path.name.replace(name, "talk_b1"))
    assert [status.state for status in tts.audio_status(Project.load(root))] == ["ok"]
    assert run(root) == 0 and recorded(root) == [b"one"] and len(api.requests) == 3


def test_a_take_copied_back_after_other_takes_of_its_text_went_is_current(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    api.responses = [b"one", b"two"]
    run(root)
    run(root, "--force")
    say(root, "B.")
    shutil.rmtree(root / "audio" / ".takes")
    say(root, "C.")
    api.responses = [b"three"]
    assert say(root, "A.") == [b"three"]
    (copy,) = (path for path in (root / "audio" / ".rejected").glob("*.mp3") if path.read_bytes() == b"one")
    shutil.copyfile(copy, root / "audio" / "talk_b1.mp3")
    assert [status.state for status in tts.audio_status(Project.load(root))] == ["ok"]


def test_force_keeps_the_takes_of_a_text_that_came_back(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    api.responses = [b"one", b"two", b"three"]
    run(root)
    say(root, "B.")
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="A."))
    copy = f"copy of an earlier take of talk_b1: audio/.rejected/talk_b1-{hashlib.sha1(b'one').hexdigest()[:12]}.mp3\n"
    capsys.readouterr()
    assert run(root, "--force", "--dry-run") == 0 and f"would keep a {copy}" in capsys.readouterr().out and rejected(root) == []
    assert run(root, "--force") == 0 and f"kept a {copy}" in capsys.readouterr().out
    assert recorded(root) == [b"three"] and rejected(root) == [b"one", b"two"]


def test_a_failed_force_and_a_plain_run_leave_the_copy(make_project, api: FakeAPI, lock) -> None:
    root = make_project(lines_config("A."))
    api.responses = [b"old", b"new"]
    run(root)
    with lock("talk_b1.mp3"):
        assert run(root, "--force") == 1
    assert run(root) == 0 and recorded(root) == [b"new"] and rejected(root) == [b"old"]


def test_a_plain_run_puts_nothing_beside_the_rejected_takes(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    run(root)
    say(root, "B.")
    assert not (root / "audio" / ".rejected").exists()


def test_no_request_when_a_take_cannot_be_kept(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    run(root)
    (root / "audio" / ".rejected").write_text("a file, not a folder", encoding="utf-8")
    assert run(root, "--force") == 1
    assert "beat 'talk_b1': cannot keep a copy of" in capsys.readouterr().err
    assert len(api.requests) == 1 and recorded(root) == says("A.")


# ----- an MP3 swapped in beside the old hash is kept ------------------------------------------------


def swap_in(root: Path, audio: bytes = b"mine", folder: str = "audio") -> Path:
    """Replace the first beat's MP3 and leave its hash; returns where a run keeps the new one."""
    (root / folder / "talk_b1.mp3").write_bytes(audio)
    return root / folder / ".replaced" / f"talk_b1-{hashlib.sha1(audio).hexdigest()[:12]}.mp3"


def test_a_swapped_in_recording_survives_force(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    run(root)
    kept = swap_in(root)
    assert run(root, "--force") == 0
    assert recorded(root) == says("A.") and kept.read_bytes() == b"mine"
    assert "kept the old talk_b1.mp3 (not the audio vidgen wrote:" in capsys.readouterr().out
    kept.unlink()
    assert run(root, "--force") == 0 and not kept.exists()   # vidgen's own audio goes to .rejected


def test_a_swapped_in_recording_is_never_a_take(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    run(root)
    kept = swap_in(root)
    assert say(root, "B.", "--beat", "talk_b1") == says("B.")
    assert kept.read_bytes() == b"mine" and say(root, "A.") == says("A.") and api.texts() == ["A.", "B.", "A."]


def test_a_recording_that_an_older_version_kept_as_a_take_is_not_reused(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    run(root)
    say(root, "B.")
    (take,) = (root / "audio" / ".takes").glob("*.mp3")
    take.write_bytes(b"mine")
    assert say(root, "A.") == says("A.") and api.texts() == ["A.", "B.", "A."] and take.read_bytes() == b"mine"


def test_a_swapped_in_recording_stays_with_its_beat_id(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    swap_in(root)
    make_project(lines_config("B.", "A."))
    run(root)
    first, second = tts.audio_status(Project.load(root))
    assert (first.state, first.text_changed, first.mp3.read_bytes()) == ("own", True, b"mine")
    assert (second.state, second.mp3.read_bytes()) == ("ok", b"MP3:A.") and api.texts() == ["A.", "B.", "A."]


def test_a_swapped_in_recording_stays_known_in_a_variant_folder(make_project, api: FakeAPI) -> None:
    scenes = lines_config("A.", "Only here.")["scenes"]
    root = make_project(lines_config("A.", "Base.", variants={"other": {"scenes": scenes}}))
    run(root)
    swap_in(root)
    run(root, "--variant", "other")
    assert [status.state for status in tts.audio_status(Project.load(root, variant="other"))] == ["own", "ok"]
    assert (root / "audio" / "other" / "talk_b1.mp3").read_bytes() == b"mine" and api.texts() == ["A.", "Base.", "Only here."]
    run(root, "--variant", "other", "--force")
    assert [p.read_bytes() for p in (root / "audio" / "other" / ".replaced").glob("*.mp3")] == [b"mine"]


@pytest.mark.parametrize("record", [None, "{", "[]", "\"x\"", "{\"a\": 1}"])
def test_without_a_usable_record_a_valid_hash_is_trusted(make_project, api: FakeAPI, record: str | None) -> None:
    root = make_project(lines_config("A."))
    run(root)
    kept = swap_in(root)
    written = root / "audio" / ".written.json"
    written.unlink()
    if record is not None:
        written.write_text(record, encoding="utf-8")
    assert run(root, "--force") == 0 and recorded(root) == says("A.") and not kept.exists()
    assert list(json.loads(written.read_text(encoding="utf-8")).values()) == [[hashlib.sha1(b"MP3:A.").hexdigest()]]


def test_a_locked_record_stops_the_run_before_any_request(make_project, api: FakeAPI, monkeypatch, capsys) -> None:
    root = make_project(lines_config("A."))
    run(root)
    kept, requests, read_text = swap_in(root), len(api.requests), Path.read_text

    def locked(path: Path, *args: Any, **kwargs: Any) -> str:
        if path.name == ".written.json":
            raise PermissionError(13, "Permission denied")
        return read_text(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", locked)
        assert run(root, "--force") == 1
    assert "cannot read" in capsys.readouterr().err and len(api.requests) == requests
    assert (root / "audio" / "talk_b1.mp3").read_bytes() == b"mine"
    assert run(root, "--force") == 0 and kept.read_bytes() == b"mine"


def test_the_record_forgets_nothing_while_a_hash_is_unreadable(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    written = root / "audio" / ".written.json"
    before = written.read_bytes()
    (root / "audio" / "talk_b2.hash").write_bytes(b"\xff")
    tts.cache.drop_written(root / "audio")
    assert written.read_bytes() == before


def test_two_takes_of_one_text_are_both_vidgens(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("Yes.", "Yes."))
    api.responses = [b"first", b"second"]
    run(root)
    run(root, "--force")
    say(root, "No.")
    assert not (root / "audio" / ".replaced").exists()


def test_an_interrupted_write_never_marks_vidgens_audio(make_project, api: FakeAPI, monkeypatch) -> None:
    from vidgen.tts import cache
    from vidgen.tts import run as tts_run

    root = make_project(lines_config("A."))
    recorded_first: list[bool] = []

    def spy(path: Path, data: bytes) -> None:
        if path.name == "talk_b1.mp3":
            written = json.loads((root / "audio" / ".written.json").read_text(encoding="utf-8"))
            recorded_first.append([hashlib.sha1(data).hexdigest()] in written.values())
        cache.atomic_write(path, data)

    monkeypatch.setattr(tts_run, "atomic_write", spy)
    assert run(root) == 0 and recorded_first == [True]


def test_the_record_forgets_hashes_without_a_recording(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    run(root)
    say(root, "B.")
    written = root / "audio" / ".written.json"
    assert len(json.loads(written.read_text(encoding="utf-8"))) == 2   # A. is a kept take
    shutil.rmtree(root / "audio" / ".takes")
    run(root)
    assert len(json.loads(written.read_text(encoding="utf-8"))) == 1


def test_a_dry_run_reports_a_swapped_in_recording(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    run(root)
    kept = swap_in(root)
    before = sorted(root.rglob("*"))
    capsys.readouterr()
    assert run(root, "--force", "--dry-run") == 0
    assert "would keep the old talk_b1.mp3 (not the audio vidgen wrote:" in capsys.readouterr().out
    assert run(root, "--force", "--dry-run", "--json") == 0
    assert json.loads(capsys.readouterr().out)["beats"][0]["keeps"] == kept.as_posix()
    assert sorted(root.rglob("*")) == before


# ----- audio status / validate ------------------------------------------------------------------


def test_audio_status_and_validate_summary(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    run(root, "--beat", "intro_b1", "--beat", "intro_b2")
    edit(root, lambda d: d["scenes"][0]["beats"][1].update(text="Edited."))
    statuses = tts.audio_status(Project.load(root))
    assert [(s.beat_id, s.state) for s in statuses] == [("intro_b1", "ok"), ("intro_b2", "stale"), ("custom", "missing")]
    assert statuses[0].mp3 == root / "audio" / "intro_b1.mp3"
    (root / "audio" / "intro_b1.hash").unlink()
    assert tts.audio_status(Project.load(root))[0].state == "stale"
    capsys.readouterr()
    assert main(["validate", str(root)]) == 0
    assert "audio:     0 ok, 2 stale, 1 missing" in capsys.readouterr().out


def test_validate_audio_summary_without_key(make_project, no_key, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    write_files(root, {"audio/gone.mp3": "x"})
    assert main(["validate", str(root)]) == 0
    assert "audio:     0 ok, 0 stale, 3 missing (1 orphaned mp3)" in capsys.readouterr().out


# ----- variants ---------------------------------------------------------------------------------


def variant_config() -> dict[str, Any]:
    scenes = minimal_config()["scenes"]
    edited = json.loads(json.dumps(scenes))
    edited[1]["beats"][0]["text"] = "Uno dos tres cuatro."
    return minimal_config(
        variants={
            "vertical": {"format": {"width": 1080, "height": 1920}},
            "spanish": {"voice": {"voice_id": "es_voice"}},
            "same_voice": {"voice": {"voice_id": "nPczCjzI2devNBz1zQrb"}},
            "edited": {"scenes": edited},
        }
    )


def test_variant_audio_dir(make_project) -> None:
    root = make_project(variant_config())
    assert Project.load(root).audio_dir == root / "audio"
    assert Project.load(root, "vertical").audio_dir == root / "audio"
    assert Project.load(root, "same_voice").audio_dir == root / "audio"  # effective voice unchanged
    assert Project.load(root, "spanish").audio_dir == root / "audio" / "spanish"
    assert Project.load(root, "edited").audio_dir == root / "audio" / "edited"
    assert Project.load(root, "spanish").base_config.voice.voice_id == "nPczCjzI2devNBz1zQrb"


def added_beat_config(**texts: str) -> dict[str, Any]:
    """Variants that each add a beat ``extra`` (not in the base) saying their own text."""
    scenes = minimal_config()["scenes"]
    added = {name: [*scenes, {"id": "more", "type": "title", "params": {"title": "More"}, "beats": [{"id": "extra", "text": text}]}] for name, text in texts.items()}
    return minimal_config(variants={name: {"scenes": value} for name, value in added.items()})


def test_variants_adding_different_beats_with_one_id_have_own_folders(make_project, api: FakeAPI) -> None:
    root = make_project(added_beat_config(short="Buy it now.", long="Read the paper."))
    for name in ("short", "long"):
        assert Project.load(root, name).audio_dir == root / "audio" / name
        run(root, "--variant", name)
    paid = len(api.requests)
    for name in ("short", "long", "short"):
        run(root, "--variant", name)
        assert {s.state for s in tts.audio_status(Project.load(root, name))} == {"ok"}
    assert len(api.requests) == paid


def test_variants_adding_the_same_beat_share_the_base_folder(make_project) -> None:
    data = added_beat_config(a="Buy it now.", b="Buy it now.")
    data["variants"]["other_voice"] = {"voice": {"voice_id": "es_voice"}, "scenes": added_beat_config(x="Compra.")["variants"]["x"]["scenes"]}
    data["variants"]["invalid"] = {"scenes": "none"}
    data["variants"]["opening"] = {"cold_open": ["intro_b1"]}
    root = make_project(data)
    for name in ("a", "b", "opening"):   # `other_voice` has its own folder already: no conflict
        assert Project.load(root, name).audio_dir == root / "audio"
    assert Project.load(root, "other_voice").audio_dir == root / "audio" / "other_voice"


def test_comparing_added_beats_reads_the_config_once(make_project, monkeypatch) -> None:
    root = make_project(added_beat_config(a="Buy it now.", b="Buy it now.", c="Read the paper."))
    project = Project.load(root, "a")
    monkeypatch.setattr("vidgen.project.read_config_file", lambda path: pytest.fail("the config was read again"))
    assert project.has_own_audio and project.without_overlays().has_own_audio


def test_conflicting_added_beats_with_word_anchors_load(make_project) -> None:
    data = added_beat_config(a="Buy it now.", b="Read the paper.")
    for variant, word in (("a", "now"), ("b", "paper")):
        data["variants"][variant]["scenes"][-1]["beats"][0]["actions"] = [{"highlight": "title", "at": f"@{word}"}]
    root = make_project(data)
    assert Project.load(root, "a").audio_dir == root / "audio" / "a"


def test_tts_variant(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(variant_config())
    run(root)
    run(root, "--variant", "vertical")
    assert len(api.requests) == 3  # shares base audio
    run(root, "--variant", "spanish")
    assert len(api.requests) == 6
    assert "/es_voice?" in api.requests[-1].full_url
    assert (root / "audio" / "spanish" / "intro_b1.mp3").is_file()
    assert (root / "audio" / "intro_b1.mp3").read_bytes() == b"MP3:Hello there."
    capsys.readouterr()
    run(root, "--variant", "edited")
    out = capsys.readouterr().out
    assert api.texts()[6:] == ["Uno dos tres cuatro."]  # unchanged beats are copied from audio/
    assert "copied intro_b1.mp3 from audio/intro_b1.mp3" in out
    assert (root / "audio" / "edited" / "intro_b2.mp3").read_bytes() == b"MP3:Second beat."
    # base audio does not report the variant folders or the shared variant beats as orphans
    assert tts.orphaned_audio(Project.load(root)) == []
    assert main(["validate", str(root)]) == 0
    out = capsys.readouterr().out
    assert "audio:     3 ok, 0 stale, 0 missing" in out
    assert "audio [spanish]: 3 ok, 0 stale, 0 missing" in out
    assert "audio [edited]: 3 ok, 0 stale, 0 missing" in out
    assert "[vertical]" not in out


def translated(*names: str, base: tuple[str, ...] = ("A.", "B."), lines: tuple[str, ...] = ("Um.", "Dois.")) -> dict[str, Any]:
    """A config whose variants ``names`` all say ``lines`` (each in a folder of its own)."""
    scenes = lines_config(*lines)["scenes"]
    return lines_config(*base, variants={name: {"scenes": scenes} for name in names})


def written_in(folder: Path) -> list[list[str]]:
    return list(json.loads((folder / ".written.json").read_text(encoding="utf-8")).values())


def test_a_variant_copies_what_another_variant_recorded(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(translated("pt", "pt_short"))
    run(root, "--variant", "pt")
    capsys.readouterr()
    run(root, "--variant", "pt_short", "--dry-run")
    assert "copy from audio/pt/talk_b1.mp3" in capsys.readouterr().out
    run(root, "--variant", "pt_short")
    assert api.texts() == ["Um.", "Dois."] and recorded(root, variant="pt_short") == says("Um.", "Dois.")


def test_a_renamed_variant_pays_for_nothing(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt"))
    run(root, "--variant", "pt")
    make_project(translated("brazil"))
    run(root, "--variant", "brazil")
    assert len(api.requests) == 2 and recorded(root, variant="brazil") == says("Um.", "Dois.")


def test_the_base_copies_what_a_variant_recorded(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt"))
    run(root, "--variant", "pt")
    make_project(translated("pt", base=("Dois.", "B.")))
    run(root)
    assert api.texts() == ["Um.", "Dois.", "B."] and recorded(root) == says("Dois.", "B.")


def test_a_new_variant_gets_the_take_force_recorded(make_project, api: FakeAPI) -> None:
    """``a_copy`` keeps the replaced take and is searched before ``pt``."""
    root = make_project(translated("a_copy", "pt", "z_new"))
    for variant in ("pt", "a_copy"):
        run(root, "--variant", variant)
    api.responses = [b"new"]
    run(root, "--variant", "pt", "--beat", "talk_b1", "--force")
    run(root, "--variant", "a_copy")
    assert recorded(root, variant="a_copy") == says("Um.", "Dois.")   # its own copy stays
    run(root, "--variant", "z_new")
    assert recorded(root, variant="z_new") == [b"new", b"MP3:Dois."] and len(api.requests) == 3


def test_a_replaced_take_left_in_another_variant_is_not_reused(make_project, api: FakeAPI) -> None:
    root = make_project(translated("a_copy", "pt", "z_new", lines=("Um.",)))
    for variant in ("pt", "a_copy"):
        run(root, "--variant", variant)
    api.responses = [b"new"]
    run(root, "--variant", "pt", "--force")
    (root / "audio" / "pt" / "talk_b1.mp3").unlink()
    run(root, "--variant", "z_new")
    assert api.texts() == ["Um."] * 3


def test_a_replaced_take_under_an_old_beat_id_is_not_reused(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt", lines=("Um.",)))
    run(root, "--variant", "pt")
    make_project(translated("pt", lines=("Dois.", "Um.")))
    run(root, "--variant", "pt", "--beat", "talk_b2")
    api.responses = [b"new"]
    run(root, "--variant", "pt", "--beat", "talk_b2", "--force")   # talk_b1.mp3 still has the replaced take
    make_project(translated("pt_short", lines=("Um.",)))
    run(root, "--variant", "pt_short")
    assert recorded(root, variant="pt_short") == [b"new"] and len(api.requests) == 2


def test_a_variant_copies_every_take_of_a_repeated_line(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt", "pt_short", lines=("Sim.", "Sim.")))
    api.responses = [b"first", b"second", b"third"]
    run(root, "--variant", "pt")
    run(root, "--variant", "pt", "--beat", "talk_b1", "--force")
    run(root, "--variant", "pt_short")
    assert recorded(root, variant="pt_short") == [b"third", b"second"] and len(api.requests) == 3


def test_deleting_the_files_of_a_repeated_line_does_not_reject_the_other_take(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt", lines=("Sim.", "Sim.")))
    api.responses = [b"first", b"second"]
    run(root, "--variant", "pt")
    for path in (root / "audio" / "pt").glob("talk_b2.*"):
        path.unlink()
    make_project(translated("pt_short", lines=("Sim.",)))
    run(root, "--variant", "pt_short")
    assert recorded(root, variant="pt_short") == [b"first"] and len(api.requests) == 2


def test_a_moved_line_keeps_the_take_of_its_own_folder(make_project, api: FakeAPI) -> None:
    root = make_project(translated("a_other", "pt", lines=("Um.",)))
    api.responses = [b"mine", b"other"]
    run(root, "--variant", "pt")
    run(root, "--variant", "a_other", "--force")
    make_project(translated("a_other", "pt", lines=("Novo.", "Um.")))
    for variant in ("a_other", "pt"):   # a_other now has "Um." as talk_b2, the id pt needs
        run(root, "--variant", variant)
    assert recorded(root, variant="a_other")[1] == b"other" and recorded(root, variant="pt")[1] == b"mine"


def test_a_swapped_in_recording_is_not_copied_to_another_variant(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt", "pt_short", lines=("Um.",)))
    run(root, "--variant", "pt")
    swap_in(root, folder="audio/pt")
    run(root, "--variant", "pt_short")
    assert recorded(root, variant="pt_short") == says("Um.") and api.texts() == ["Um.", "Um."]
    assert (root / "audio" / "pt" / "talk_b1.mp3").read_bytes() == b"mine"


def test_a_copy_for_another_variant_carries_the_record(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt", "pt_short", lines=("Um.",)))
    api.responses = [b"first", b"second"]
    run(root, "--variant", "pt")
    run(root, "--variant", "pt", "--force")
    run(root, "--variant", "pt_short")
    assert recorded(root, variant="pt_short") == [b"second"]
    assert written_in(root / "audio" / "pt_short") == written_in(root / "audio" / "pt")


def test_other_files_and_folders_in_audio_are_no_recordings(make_project, api: FakeAPI) -> None:
    root = make_project(translated("pt", lines=("Um.",)))
    for folder in ("music", ".cache"):
        (root / "audio" / folder).mkdir(parents=True)
        (root / "audio" / folder / "talk_b1.mp3").write_bytes(b"song")
    key = tts.get_provider(VoiceConfig()).cache_key("Um.")
    (root / "audio" / ".cache" / "talk_b1.hash").write_text(key, encoding="utf-8")
    (root / "audio" / "music" / ".written.json").write_text("[", encoding="utf-8")
    (root / "audio" / "notes").write_text("x", encoding="utf-8")
    assert run(root, "--variant", "pt") == 0 and recorded(root, variant="pt") == says("Um.")


# ----- several configs in one folder ------------------------------------------------------------

COFFEE, TEA = ("Coffee is black.", "Thanks."), ("Tea is green.", "Thanks.")


def two_films(make_project, coffee: dict[str, Any] | None = None, tea: dict[str, Any] | None = None) -> tuple[Path, Path]:
    """``video.yaml`` (Coffee) and ``tea.yaml``, whose beats have the same ids, in one folder."""
    root = make_project(coffee or lines_config(*COFFEE))
    make_project(tea or lines_config(*TEA), name="tea.yaml")
    return root / "video.yaml", root / "tea.yaml"


def files_of(folder: Path) -> dict[str, bytes]:
    """Every file in ``folder`` itself and in its hidden folders, by relative path."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file() and ".yaml/" not in p.as_posix()}


@pytest.mark.parametrize("options", [(), ("--force",)])
def test_a_config_leaves_the_narration_of_another_alone(make_project, api: FakeAPI, capsys, options: tuple[str, ...]) -> None:
    coffee, tea = two_films(make_project)
    audio = coffee.parent / "audio"
    run(coffee)
    before = files_of(audio)
    capsys.readouterr()
    assert run(tea, *options) == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "audio/talk_b1.mp3 is video.yaml's narration; tea.yaml's goes to audio/tea.yaml/ (lines already recorded are copied, free)\n"
    )
    assert "audio in audio/tea.yaml/" in out
    assert files_of(audio) == before and recorded(coffee) == says(*COFFEE) and recorded(tea) == says(*TEA)
    paid = [*COFFEE, TEA[0]] + ([TEA[1]] if options else [])   # the shared line costs a request only with --force
    assert api.texts() == paid
    for config in (coffee, tea):
        run(config)
    assert api.texts() == paid and "is video.yaml's narration" not in capsys.readouterr().out
    assert tts.orphaned_audio(Project.load(tea)) == []


def test_the_default_config_moves_when_it_is_voiced_second(make_project, api: FakeAPI) -> None:
    coffee, tea = two_films(make_project)
    run(tea)
    run(coffee)
    assert Project.load(tea).audio_dir.name == "audio" and Project.load(coffee).audio_dir.name == "video.yaml"
    assert recorded(tea) == says(*TEA) and recorded(coffee) == says(*COFFEE) and len(api.requests) == 3


def test_voicing_one_beat_in_a_new_folder_copies_the_other_recordings(make_project, api: FakeAPI) -> None:
    """The shared line, and the owner's own MP3 without a hash that the film already plays."""
    coffee, tea = two_films(make_project, lines_config(*COFFEE), lines_config(*TEA, "Spoken by me."))
    run(coffee)
    (coffee.parent / "audio" / "talk_b3.mp3").write_bytes(b"mine")
    run(tea, "--beat", "talk_b1")
    statuses = tts.audio_status(Project.load(tea))
    assert [s.state for s in statuses] == ["ok", "ok", "own"]
    assert [s.mp3.read_bytes() for s in statuses] == [*says(*TEA), b"mine"]
    assert api.texts() == [*COFFEE, TEA[0]]


def test_a_dry_run_names_the_new_folder_and_writes_nothing(make_project, api: FakeAPI, capsys) -> None:
    coffee, tea = two_films(make_project)
    run(coffee)
    before = files_of(coffee.parent)
    capsys.readouterr()
    assert run(tea, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "goes to audio/tea.yaml/" in out and "copy from audio/talk_b2.mp3" in out and "1 up to date" not in out
    assert files_of(coffee.parent) == before and not (coffee.parent / "audio" / "tea.yaml").exists()


def test_a_project_whose_narration_was_replaced_gets_it_back_free(make_project, api: FakeAPI) -> None:
    """``audio/`` as an older version left it: Tea's lines, Coffee's in ``.takes``."""
    root = make_project(lines_config(*COFFEE))
    run(root)
    make_project(lines_config(*TEA))
    run(root)
    coffee, tea = two_films(make_project)
    paid = len(api.requests)
    run(coffee)
    run(tea)
    assert recorded(coffee) == says(*COFFEE) and recorded(tea) == says(*TEA) and len(api.requests) == paid
    assert Project.load(coffee).audio_dir.name == "video.yaml"


def test_a_config_with_the_same_lines_or_its_own_edit_stays_in_the_shared_folder(make_project, api: FakeAPI) -> None:
    coffee, tea = two_films(make_project, tea=lines_config(*COFFEE))
    run(coffee)
    run(tea)
    assert len(api.requests) == 2
    for config in (coffee, tea):   # stale for both: nobody's current narration
        edit_config(config, "New line.")
    edit_config(tea, "Another line.")
    run(coffee, "--dry-run")
    run(coffee)
    assert not list((coffee.parent / "audio").glob("*.yaml")) and recorded(coffee) == says("New line.", "Thanks.")
    run(tea)
    assert recorded(tea) == says("Another line.", "Thanks.") and recorded(coffee) == says("New line.", "Thanks.")


def edit_config(path: Path, text: str) -> None:
    """Set the first beat's text in the config file ``path``."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["scenes"][0]["beats"][0]["text"] = text
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


def test_a_variant_in_both_configs(make_project, api: FakeAPI, capsys) -> None:
    """Both have ``pt``; Tea's ``wide`` shares its base's folder. A config named ``pt.yaml`` is no variant."""
    tea_data = translated("pt", base=TEA, lines=("Cha.", "Obrigado."))
    tea_data["variants"]["wide"] = {"format": {"width": 2560, "height": 1080}}
    coffee, tea = two_films(make_project, translated("pt", base=COFFEE, lines=("Cafe.", "Obrigado.")), tea_data)
    for config, variant in ((coffee, None), (coffee, "pt"), (tea, "pt"), (tea, "wide")):
        run(config, *(["--variant", variant] if variant else []))
    audio = coffee.parent / "audio"
    assert api.texts() == [*COFFEE, "Cafe.", "Obrigado.", "Cha.", TEA[0]]
    assert recorded(coffee) == says(*COFFEE) and recorded(coffee, variant="pt") == says("Cafe.", "Obrigado.")
    assert recorded(tea) == recorded(tea, variant="wide") == says(*TEA) and recorded(tea, variant="pt") == says("Cha.", "Obrigado.")
    assert Project.load(tea, "pt").audio_dir == audio / "pt" / "tea.yaml" and Project.load(tea, "wide").audio_dir == audio / "tea.yaml"

    third = make_project(lines_config("Cha.", "Mate."), name="pt.yaml") / "pt.yaml"
    run(third)
    assert recorded(third) == says("Cha.", "Mate.") and Project.load(third).audio_dir == audio / "pt.yaml"
    assert api.texts()[6:] == ["Mate."]   # "Cha." is copied from audio/pt/tea.yaml/
    assert recorded(coffee, variant="pt") == says("Cafe.", "Obrigado.")


def test_a_beat_that_only_a_variant_of_the_other_config_has(make_project, api: FakeAPI) -> None:
    coffee, tea = two_films(make_project, added_beat_config(short="Buy coffee."), added_beat_config(short="Buy tea."))
    run(coffee, "--variant", "short")
    run(tea, "--variant", "short")
    assert Project.load(tea).audio_dir.name == "tea.yaml" and len(recorded(tea)) == 3   # the base's lines are copied too
    assert recorded(coffee, variant="short")[-1] == b"MP3:Buy coffee." and recorded(tea, variant="short")[-1] == b"MP3:Buy tea."
    assert len(api.requests) == 5


def test_an_audio_only_config_with_sections_keeps_its_narration(make_project, api: FakeAPI) -> None:
    episode = {"title": "Episode", "audio_only": True, "sections": [{"id": "talk", "beats": [{"text": "Welcome."}]}]}
    coffee, tea = two_films(make_project, episode)
    run(coffee)
    run(tea)
    assert recorded(coffee) == says("Welcome.") and recorded(tea) == says(*TEA)


def test_a_config_that_does_not_load_is_named_and_skipped(make_project, api: FakeAPI, capsys) -> None:
    coffee, tea = two_films(make_project, tea=lines_config(*TEA, variants={"odd": {"scenes": "none"}}))
    run(coffee)
    root = coffee.parent
    (root / "a_broken.yaml").write_text("title: [\n", encoding="utf-8")
    make_project(lines_config("x", nonsense=1), name="b_invalid.yaml")
    (root / "notes.yaml").write_text("title: Notes\n", encoding="utf-8")   # not a project's config
    assert run(tea) == 0 and recorded(coffee) == says(*COFFEE)
    lines = capsys.readouterr().err.splitlines()
    assert [line.split(" does not load")[0] for line in lines] == ["warning: a_broken.yaml", "warning: b_invalid.yaml"]
    assert run(tea) == 0 and capsys.readouterr().err == ""
    edit_config(coffee, "Espresso.")   # reads tea.yaml, which has its own folder
    assert run(coffee) == 0 and "tea.yaml (variant 'odd') does not load" in capsys.readouterr().err
    assert recorded(coffee) == says("Espresso.", "Thanks.")


def test_a_config_without_outdated_audio_reads_no_other_config(make_project, api: FakeAPI, monkeypatch) -> None:
    coffee, tea = two_films(make_project, tea=lines_config(*COFFEE))
    run(coffee)
    monkeypatch.setattr(Project, "sibling_configs", lambda self: pytest.fail("the other configs were read"))
    assert run(coffee) == 0 and tts.audio_owner(Project.load(tea)) is None


@pytest.mark.parametrize(("stop", "code"), [(OSError("disk full"), 1), (KeyboardInterrupt(), 130)])
def test_a_stopped_copy_to_the_new_folder_changes_nothing(make_project, api: FakeAPI, monkeypatch, capsys, stop: BaseException, code: int) -> None:
    """Else the next run would not copy the owner's MP3 without a hash (``talk_b4``)."""
    coffee, tea = two_films(make_project, lines_config("Coffee.", "Two.", "Three."), lines_config("Tea.", "Two.", "Three.", "Spoken by me."))
    run(coffee)
    (coffee.parent / "audio" / "talk_b4.mp3").write_bytes(b"mine")
    before = files_of(coffee.parent / "audio")
    copy = tts.cache._copy_recording

    def fail_at_the_third(mp3: Path, *rest: Any) -> Path:
        if mp3.stem == "talk_b3":
            raise stop
        return copy(mp3, *rest)

    with monkeypatch.context() as patch:
        patch.setattr("vidgen.tts.cache._copy_recording", fail_at_the_third)
        assert run(tea, "--beat", "talk_b1") == code
    if code == 1:
        assert "cannot copy the recordings of tea.yaml to audio/tea.yaml/: disk full (nothing was changed; run" in capsys.readouterr().err
    assert not (coffee.parent / "audio" / "tea.yaml").exists()
    assert run(tea, "--beat", "talk_b1") == 0
    assert [s.mp3.read_bytes() for s in tts.audio_status(Project.load(tea))] == [*says("Tea.", "Two.", "Three."), b"mine"]
    assert api.texts() == ["Coffee.", "Two.", "Three.", "Tea."] and files_of(coffee.parent / "audio") == before


def test_unknown_variant(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(make_project(), "--variant", "nope", "--dry-run") == 1
    assert "unknown variant 'nope'" in capsys.readouterr().err


def test_narrated_scene_uses_variant_audio_dir(make_project) -> None:
    from types import SimpleNamespace

    from vidgen.scene import NarratedScene

    root = make_project(variant_config())
    write_files(root, {"audio/spanish/intro_b1.mp3": "x", "audio/intro_b2.mp3": "x"})
    project = Project.load(root, "spanish")
    fake = SimpleNamespace(project=project, beat=lambda b: project.beat(b))
    assert NarratedScene.beat_audio(fake, "intro_b1") == root / "audio" / "spanish" / "intro_b1.mp3"
    assert NarratedScene.beat_audio(fake, "intro_b2") is None


# ----- hooks ------------------------------------------------------------------------------------

HOOKS = """
    import json
    import os
    from vidgen.api import current_project, hook

    def log(entry):
        path = current_project().root / "hook_log.json"
        seen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        path.write_text(json.dumps(seen + [entry]), encoding="utf-8")

    @hook("pre_tts")
    def skip_custom(ctx):
        d = ctx.data
        log(["pre", list(d["beats"]), d["dry_run"], d["force"], d["audio_dir"].name])
        d["beats"].remove("custom")

    @hook("post_tts")
    def after(ctx):
        log(["post", ctx.data["generated"], sorted(ctx.data)])
        assert all(os.environ["ELEVENLABS_API_KEY"] not in str(v) for v in ctx.data.values())
"""


def test_hooks_from_extension(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    write_files(root, {"extensions/tts_hooks.py": HOOKS})
    assert run(root) == 0
    assert api.texts() == ["Hello there.", "Second beat."]
    assert json.loads((root / "hook_log.json").read_text(encoding="utf-8")) == [
        ["pre", ["intro_b1", "intro_b2", "custom"], False, False, "audio"],
        ["post", ["intro_b1", "intro_b2"], ["audio_dir", "generated"]],
    ]
    assert "done: 2 beat(s) generated" in capsys.readouterr().out
    (root / "hook_log.json").unlink()
    assert run(root, "--dry-run") == 0  # pre_tts runs on a dry run, post_tts does not
    assert json.loads((root / "hook_log.json").read_text(encoding="utf-8")) == [["pre", ["custom"], True, False, "audio"]]
    assert "dry run: 0 beat(s) to generate" in capsys.readouterr().out


def test_hook_error_aborts(make_project, api: FakeAPI, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    write_files(root, {"extensions/bad.py": "from vidgen.api import hook\n@hook('pre_tts')\ndef bad(ctx):\n    ctx.data['beats'] = ['zzz']\n"})
    assert run(root) == 1
    assert "pre_tts hook added unknown beat id(s): zzz" in capsys.readouterr().err
    assert api.requests == []


# ----- why a beat is billed, and a limit ---------------------------------------------------------


def dry_run(root: Path, capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    """The document of a dry run."""
    capsys.readouterr()
    assert run(root, "--dry-run", "--json", *args) == 0
    return json.loads(capsys.readouterr().out)


def reasons(root: Path, capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, str]:
    return {beat["beat"]: beat["reason"] for beat in dry_run(root, capsys, *args)["beats"]}


def tree(root: Path) -> dict[str, bytes | None]:
    """Every folder and file of the project."""
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def refused(root: Path, capsys: pytest.CaptureFixture[str], *args: str) -> str:
    """The error of a run that must send and write nothing."""
    folder = root if root.is_dir() else root.parent
    before = tree(folder)
    capsys.readouterr()
    assert run(root, *args) == 1
    output = capsys.readouterr()
    assert tree(folder) == before and output.out == ""
    return output.err


def test_each_reason_for_new_audio(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A.", "B.", "C."))
    assert reasons(root, capsys) == dict.fromkeys(("talk_b1", "talk_b2", "talk_b3"), "no_recording")
    run(root)
    assert reasons(root, capsys, "--beat", "talk_b2", "--force") == {"talk_b2": "voiced_again"}
    edit(root, lambda d: (d["scenes"][0]["beats"][0].update(text="New."), d.update(pronunciation={"B.": "Bee."})))
    (root / "audio" / "talk_b3.mp3").write_bytes(b"")
    assert reasons(root, capsys) == {"talk_b1": "text_changed", "talk_b2": "text_changed", "talk_b3": "no_recording"}
    make_project(lines_config("A.", "B.", "C.", voice={"voice_id": "other"}))
    assert reasons(root, capsys) == {"talk_b1": "voice_changed", "talk_b2": "voice_changed", "talk_b3": "no_recording"}
    run(root, "--dry-run")
    assert "would generate talk_b1.mp3 (2 chars): voice or settings changed, same words\n" in capsys.readouterr().out
    (root / "audio" / "talk_b1.hash").unlink()
    assert reasons(root, capsys)["talk_b1"] == "unknown"


def test_own_recordings_and_copies_have_a_reason_too(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    swap_in(root)
    assert reasons(root, capsys, "--beat", "talk_b1") == {"talk_b1": "voiced_again"}
    make_project(lines_config("A.", "New.", "B."))
    doc = dry_run(root, capsys)
    assert [(b["beat"], b["action"], b["reason"]) for b in doc["beats"]] == [("talk_b2", "generate", "text_changed"), ("talk_b3", "copy", "no_recording")]


@pytest.mark.parametrize("record", [None, "[", '{"x": 1}'])
def test_reasons_without_a_record_of_the_spoken_texts(make_project, api: FakeAPI, capsys, record: str | None) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    path = root / "audio" / ".spoken.json"
    path.unlink()
    if record is not None:
        path.write_text(record, encoding="utf-8")
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="New."))
    assert reasons(root, capsys) == {"talk_b1": "unknown"}
    write_alignment(root / "audio", "talk_b1", "A.", b"MP3:A.", {k: [] for k in ("characters", "character_start_times_seconds", "character_end_times_seconds")})
    assert reasons(root, capsys) == {"talk_b1": "text_changed"}
    assert run(root) == 0 and list(json.loads(path.read_text(encoding="utf-8")).values()) == [hashlib.sha1(b"New.").hexdigest()]
    write_alignment(root / "audio", "talk_b2", "B.", b"another MP3", {k: [] for k in ("characters", "character_start_times_seconds", "character_end_times_seconds")})
    edit(root, lambda d: d["scenes"][0]["beats"][1].update(text="New too."))
    assert reasons(root, capsys) == {"talk_b2": "unknown"}


def test_a_record_of_spoken_texts_that_cannot_be_used_stops_no_run(make_project, api: FakeAPI, monkeypatch) -> None:
    root = make_project(lines_config("A.", "B."))
    read_text = Path.read_text

    def locked(path: Path, *args: Any, **kwargs: Any) -> str:
        if path.name == ".spoken.json":
            raise PermissionError(13, "Permission denied")
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", locked)
    assert run(root) == 0 and recorded(root) == says("A.", "B.")
    edit(root, lambda d: d["scenes"][0]["beats"][0].update(text="New."))
    assert run(root) == 0 and recorded(root) == says("New.", "B.")


def test_the_record_of_spoken_texts_forgets_what_no_recording_says(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A."))
    run(root)
    say(root, "B.")
    path = root / "audio" / ".spoken.json"
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 2   # A. is a take
    shutil.rmtree(root / "audio" / ".takes")
    run(root)
    assert list(json.loads(path.read_text(encoding="utf-8")).values()) == [hashlib.sha1(b"B.").hexdigest()]


def test_a_run_over_the_limit_sends_and_writes_nothing(make_project, api: FakeAPI, capsys, monkeypatch) -> None:
    root = make_project(lines_config("One.", "Two."))
    monkeypatch.chdir(root)
    assert refused(root, capsys, "--max-chars", "7") == (
        "error: this run would bill 8 characters, more than the limit of 7 (--max-chars); none of them was sent. "
        "`vidgen tts --dry-run` lists the beats and why each is billed\n")
    doc = dry_run(root, capsys, "--max-chars", "7")
    assert doc["ok"] and doc["paid_characters"] == 8 and doc["problems"] == ["this run would bill 8 characters, more than the limit of 7 (--max-chars)"]
    run(root, "--dry-run", "--max-chars", "7")
    assert "  problem: this run would bill 8 characters, more than the limit of 7 (--max-chars) (a real run refuses)\n" in capsys.readouterr().out
    assert api.requests == []
    assert run(root, "--max-chars", "8") == 0 and api.texts() == ["One.", "Two."]   # exactly at the limit
    assert "`vidgen tts --dry-run --force --beat talk_b1`" in refused(root, capsys, "--force", "--beat", "talk_b1", "--max-chars", "3")
    assert run(root, "--max-chars", "0") == 0 and len(api.requests) == 2


def test_max_chars_wins_over_the_config(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("One.", "Two.", narration={"max_paid_chars": 5}))
    assert "more than the limit of 5 (narration.max_paid_chars in video.yaml)" in refused(root, capsys)
    assert "more than the limit of 0 (--max-chars)" in refused(root, capsys, "--max-chars", "0")
    assert api.requests == [] and run(root, "--max-chars", "100") == 0 and len(api.requests) == 2


@pytest.mark.parametrize("value", ["-1", "1.5", "many"])
def test_max_chars_is_a_whole_number(make_project, api: FakeAPI, capsys, value: str) -> None:
    assert run(make_project(lines_config("One.")), f"--max-chars={value}") == 2
    assert "--max-chars: invalid value" in capsys.readouterr().err and api.requests == []


def test_copies_and_stored_takes_are_within_any_limit(make_project, api: FakeAPI) -> None:
    root = make_project(lines_config("A.", "B."))
    run(root)
    say(root, "C.")
    make_project(lines_config("B.", "A.", "C."))
    assert run(root, "--max-chars", "0") == 0 and recorded(root) == says("B.", "A.", "C.") and len(api.requests) == 3


def test_free_voices_do_not_count(make_project) -> None:
    beats = list(Project.load(make_project(lines_config("One.", "Two!!"))).beats())
    voices = {"talk_b1": VoiceConfig(provider="kokoro", voice="af_heart"), "talk_b2": VoiceConfig()}
    plan = TTSPlan(Path("audio"), todo=[beat for _, beat in beats], beat_voices=voices)
    assert (plan.characters, plan.paid_characters) == (9, 5)


def test_a_refused_config_does_not_leave_the_shared_folder(make_project, api: FakeAPI, capsys) -> None:
    coffee, tea = two_films(make_project)
    run(coffee)
    assert reasons(tea, capsys) == {"talk_b1": "no_recording", "talk_b2": "no_recording"}
    assert reasons(tea, capsys, "--force") == {"talk_b1": "no_recording", "talk_b2": "voiced_again"}   # as a real run, which copies Thanks.
    assert "would bill 13 characters" in refused(tea, capsys, "--max-chars", "12")
    assert run(tea, "--max-chars", "13") == 0 and api.texts() == [*COFFEE, TEA[0]]
    assert (coffee.parent / "audio" / "tea.yaml").is_dir() and recorded(coffee) == says(*COFFEE) and recorded(tea) == says(*TEA)


def test_an_own_recording_to_voice_again_in_the_folder_a_config_gets_is_billed(make_project, api: FakeAPI, capsys) -> None:
    coffee, tea = two_films(make_project)
    write_files(coffee.parent, {"audio/talk_b2.mp3": "mine"})
    run(coffee)
    doc = dry_run(tea, capsys, "--beat", "talk_b2")
    assert [(b["action"], b["reason"], b["characters"]) for b in doc["beats"]] == [("generate", "voiced_again", len(TEA[1]))]
    assert "would bill" in refused(tea, capsys, "--beat", "talk_b2", "--max-chars", "0")
    assert run(tea, "--beat", "talk_b2", "--max-chars", str(len(TEA[1]))) == 0 and api.texts() == [COFFEE[0], TEA[1]]


def test_a_refused_run_moves_no_recording_of_the_authors(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("A."))
    write_files(root, {"audio/talk_b1.mp3": "mine"})
    run(root)
    make_project(lines_config("New.", "A."))
    assert "would bill 4 characters" in refused(root, capsys, "--max-chars", "3")
    assert reasons(root, capsys) == {"talk_b1": "no_recording"}
    assert run(root, "--max-chars", "4") == 0 and (root / "audio" / "talk_b2.mp3").read_bytes() == b"mine" and api.texts() == ["New."]


def test_a_hook_that_adds_beats_only_in_a_real_run_is_still_held_to_the_limit(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("One.", "Two."))
    hook = "from vidgen.api import hook\n@hook('pre_tts')\ndef skip(ctx):\n    if ctx.data['dry_run']:\n        ctx.data['beats'].remove('talk_b2')\n"
    write_files(root, {"extensions/skip.py": hook})
    assert run(root, "--max-chars", "4") == 1 and "would bill 8 characters" in capsys.readouterr().err and api.requests == []


def test_a_cold_open_copy_whose_source_a_hook_skips_counts_as_billed(make_project, api: FakeAPI, capsys) -> None:
    root = make_project(lines_config("One.", "Two.", cold_open=["talk_b2"]))
    write_files(root, {"extensions/skip.py": "from vidgen.api import hook\n@hook('pre_tts')\ndef skip(ctx):\n    ctx.data['beats'].remove('talk_b2')\n"})
    assert run(root, "--max-chars", "7") == 1 and "would bill 8 characters" in capsys.readouterr().err and api.requests == []
    assert run(root, "--max-chars", "8") == 0 and sorted(api.texts()) == ["One.", "Two."]
