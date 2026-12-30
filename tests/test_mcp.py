"""Step 59: the JSON modes the MCP tools need (`init`, `tts`, `imagegen --json`, validate's images, plain
`validate` past a broken variant), the server's helpers (root folder policy, command lines,
pictures), and the MCP server itself driven by the SDK's client over stdio (skipped without the
optional `mcp` package). No network: TTS / image APIs are mocked or refused before any call."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import sys
import urllib.request
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
import yaml
from PIL import Image

from conftest import minimal_config
from test_json_output import run_json
from vidgen.cli import main
from vidgen.errors import VidgenError
from vidgen.mcp_tools import MAX_IMAGE_SIDE, MAX_IMAGES, PathOutsideRoot, RootPolicy, cli_args, cost_refusal, page_of, prepare_picture

PROMPT = "a lighthouse on a cliff at dawn"


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def png_bytes(size: tuple[int, int] = (24, 16)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (10, 200, 30)).save(out, format="PNG")
    return out.getvalue()


# ----- JSON modes of the commands the tools wrap ------------------------------------------------------


def test_init_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc, _ = run_json(["init", str(tmp_path / "new"), "--json"], capsys)
    assert code == 0 and doc["command"] == "init" and doc["example"] == "minimal"
    assert Path(doc["config_file"]).is_file() and Path(doc["project"]) == (tmp_path / "new").resolve()
    code, doc, _ = run_json(["init", str(tmp_path / "new"), "--json"], capsys)
    assert code == 1 and "not an empty directory" in doc["error"]["message"]


@pytest.mark.slow
def test_tts_json_dry_run_and_run(make_project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(pronunciation={"Hello": "Heh-low"}))
    calls: list[Any] = []

    def fake(request: urllib.request.Request, timeout: float) -> FakeResponse:
        calls.append(request)
        return FakeResponse(b"MP3:" + json.loads(request.data)["text"].encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    code, doc, err = run_json(["tts", str(root), "--dry-run", "--json"], capsys)
    assert code == 0 and doc["command"] == "tts" and doc["dry_run"] is True and calls == []
    assert [(b["scene"], b["beat"], b["action"], b["voice"]) for b in doc["beats"]] == [
        ("intro", "intro_b1", "generate", "default"), ("intro", "intro_b2", "generate", "default"), ("main", "custom", "generate", "default"),
    ]
    assert doc["beats"][0]["says"] == "Heh-low there." and doc["beats"][1]["says"] is None
    assert doc["characters"] == sum(b["characters"] for b in doc["beats"]) == len("Heh-low there.Second beat.One two three four.")
    assert doc["voices"]["default"]["beats"] == 3 and doc["generated"] == [] and doc["up_to_date"] == []
    assert "would generate intro_b1.mp3" in err  # the human lines are the progress, on stderr

    code, doc, _ = run_json(["tts", str(root), "--json"], capsys)
    assert code == 1 and "ELEVENLABS_API_KEY" in doc["error"]["message"] and calls == []
    monkeypatch.setenv("ELEVENLABS_API_KEY", "sk_test_secret_key")
    code, doc, err = run_json(["tts", str(root), "--json"], capsys)
    assert code == 0 and doc["dry_run"] is False and doc["generated"] == ["intro_b1", "intro_b2", "custom"] and len(calls) == 3
    assert "[3/3] generated custom.mp3" in err and "sk_test_secret_key" not in json.dumps(doc)
    code, doc, _ = run_json(["tts", str(root), "--json"], capsys)
    assert code == 0 and doc["beats"] == [] and doc["up_to_date"] == ["intro_b1", "intro_b2", "custom"] and len(calls) == 3


def test_tts_json_says_why_each_beat_is_billed(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc, _ = run_json(["tts", str(make_project()), "--dry-run", "--json"], capsys)
    assert code == 0 and [b["reason"] for b in doc["beats"]] == ["no_recording"] * 3 and doc["paid_characters"] == doc["characters"]


def test_imagegen_json_dry_run_and_run(make_project, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    scene = {"id": "pic", "type": "image", "params": {"generate": PROMPT}, "beats": [{"text": "A picture."}]}
    root = make_project(minimal_config(scenes=[scene]))
    body = json.dumps({"created": 1, "data": [{"b64_json": base64.b64encode(png_bytes()).decode(), "revised_prompt": "r"}]}).encode()
    calls: list[Any] = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: calls.append(request) or FakeResponse(body))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    code, doc, _ = run_json(["imagegen", str(root), "--dry-run", "--json"], capsys)
    assert code == 0 and doc["command"] == "imagegen" and doc["dry_run"] is True and calls == []
    [image] = doc["images"]
    assert image["scenes"] == ["pic"] and image["prompt"] == PROMPT and image["sent_prompt"].startswith(PROMPT)
    assert image["estimated_cost"] is not None and doc["estimated_cost"] == round(image["estimated_cost"], 4) and "pricing" in doc["price_note"]
    assert doc["generated"] == [] and not Path(image["path"]).exists()

    code, doc, _ = run_json(["validate", str(root), "--json"], capsys)
    assert doc["images"] == [{"variant": None, "generated": 0, "missing": 1, "pictures": [
        {"key": image["key"], "scenes": ["pic"], "path": image["path"], "exists": False, "prompt": PROMPT}]}]

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-secret")
    code, doc, _ = run_json(["imagegen", str(root), "--json"], capsys)
    assert code == 0 and doc["generated"] == [image["key"]] and len(calls) == 1 and Path(image["path"]).is_file()
    code, doc, _ = run_json(["validate", str(root), "--json"], capsys)
    assert (doc["images"][0]["generated"], doc["images"][0]["missing"]) == (1, 0)
    code, doc, _ = run_json(["imagegen", str(root), "--json"], capsys)
    assert doc["images"] == [] and doc["up_to_date"] == [image["key"]] and len(calls) == 1


def test_validate_json_images_empty_without_generate(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc, _ = run_json(["validate", str(make_project()), "--json"], capsys)
    assert code == 0 and doc["images"] == []


def test_human_validate_reports_every_broken_variant(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(variants={"one": {"bogus_key": 1}, "ok": {"title": "Fine"}, "two": {"other_bogus": 2}}))
    assert main(["validate", str(root)]) == 1
    err = capsys.readouterr().err
    assert "bogus_key" in err and "other_bogus" in err and "[variant one]" in err and "[variant two]" in err


def test_mcp_command_without_the_sdk(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("mcp", "mcp.server", "mcp.server.mcpserver", "mcp.server.fastmcp"):
        monkeypatch.setitem(sys.modules, name, None)
    assert main(["mcp"]) == 1
    assert "reinstall schu-video-generator" in capsys.readouterr().err


# ----- helpers (no SDK) ---------------------------------------------------------------------------


def test_root_policy(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "proj").mkdir(parents=True)
    (tmp_path / "secret").mkdir()
    policy = RootPolicy.at(root)
    assert policy.path(".") == root.resolve() and policy.path("proj") == (root / "proj").resolve()
    assert policy.path(str(root / "proj" / "new")) == (root / "proj" / "new").resolve()  # need not exist yet
    for bad in ("..", "../secret", "proj/../../secret", str(tmp_path / "secret"), "/etc/passwd"):
        with pytest.raises(PathOutsideRoot, match="outside the folder"):
            policy.path(bad)
    if hasattr(os, "symlink"):
        (root / "link").symlink_to(tmp_path / "secret", target_is_directory=True)
        with pytest.raises(PathOutsideRoot):
            policy.path("link/file.txt")
    with pytest.raises(VidgenError, match="empty path"):
        policy.path("  ")
    with pytest.raises(VidgenError, match="not a folder"):
        RootPolicy.at(tmp_path / "missing")
    assert policy.inside(root / "proj") and not policy.inside(tmp_path / "secret")


def test_cli_args() -> None:
    args = cli_args(["lint"], ["/p"], {"scene": ["a", "-b"], "final": True, "force": False, "variant": None, "jobs": 2, "rule": []})
    assert args == ["lint", "/p", "--scene=a", "--scene=-b", "--final", "--jobs=2", "--json"]
    assert cli_args(["guide"]) == ["guide", "--json"]
    assert cli_args(["render"], ["/p"], {"jobs": "auto"}) == ["render", "/p", "--jobs=auto", "--json"]
    with pytest.raises(VidgenError, match="may not start with '-'"):
        cli_args(["guide"], ["--list"])


def test_cost_refusal_explains_the_way() -> None:
    message = cost_refusal("tts", "calls the paid text-to-speech API")
    assert "dry_run=true" in message and "confirm_cost=true" in message


@pytest.mark.slow
def test_prepare_picture(tmp_path: Path) -> None:
    small = tmp_path / "small.png"
    Image.new("RGB", (320, 180), (200, 10, 10)).save(small)
    picture = prepare_picture(small)
    assert (picture.format, picture.width, picture.height) == ("png", 320, 180)
    big = tmp_path / "big.png"
    noise = Image.frombytes("RGB", (2400, 1600), os.urandom(2400 * 1600 * 3))  # incompressible: becomes a JPEG
    noise.save(big)
    picture = prepare_picture(big)
    assert (picture.format, picture.width, picture.height) == ("jpeg", MAX_IMAGE_SIDE, round(1600 * MAX_IMAGE_SIDE / 2400))
    assert Image.open(io.BytesIO(picture.data)).size == (picture.width, picture.height)


def test_page_of() -> None:
    paths = [Path(f"s{i}.png") for i in range(5)]
    chosen, note = page_of(paths, 0, 2)
    assert chosen == paths[:2] and note == {"total": 5, "offset": 0, "returned": ["s0.png", "s1.png"], "next_offset": 2}
    chosen, note = page_of(paths, 4, 3)
    assert chosen == paths[4:] and note["next_offset"] is None
    assert len(page_of([Path("x")] * 20, 0, 50)[0]) == MAX_IMAGES
    with pytest.raises(VidgenError):
        page_of(paths, -1, 1)


# ----- the server over stdio (the SDK's client) ------------------------------------------------------

TOOLS = {
    "guide", "init", "plan", "validate", "schema", "lint", "storyboard", "list_scenes", "list_icons", "list_themes", "list_sfx",
    "list_music", "render", "tts", "script", "imagegen", "readback", "slides", "thumbnail", "publish", "export", "review", "subtitles", "dub_track", "gallery", "translate_template",
    "character_sheet", "direct", "screenplay", "cast", "animatic", "music_preview", "story_draft", "shorts_suggest",
    "music_template", "music_patches", "music_render", "music_check", "music_plan", "audio_check", "motion_check", "at",
    "studio_sessions", "studio_read", "studio_check", "studio_propose", "studio_variations",
    "generate_plan", "generate_run", "generate_status", "generate_takes", "generate_pick", "generate_move_takes", "generate_host_test", "still", "parts", "space_page",
}


def tiny_project(root: Path) -> Path:
    """A two-scene project rendered at 96x54 @ 5 fps in preview."""
    config = {
        "title": "MCP test",
        "output": "out",
        "format": {"width": 160, "height": 90, "fps": 10},
        "preview": {"width": 96, "height": 54, "fps": 5},
        "narration": {"pad": 0.2, "words_per_second": 4.0},
        "scenes": [
            {"id": "intro", "type": "title", "params": {"title": "Hi"}, "beats": [{"text": "Hello there, viewers."}]},
            {"id": "card", "type": "text_card", "params": {"text": "Card"}, "beats": [{"text": "A short card here."}]},
        ],
    }
    root.mkdir(parents=True, exist_ok=True)
    (root / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return root


def attr(obj: Any, *names: str) -> Any:
    """A field of an SDK object under its 2.x (snake_case) or 1.x (camelCase) name."""
    for name in names:
        if hasattr(obj, name):
            return getattr(obj, name)
    raise AttributeError(names)


def run_session(root: Path, body: Callable[[Any], Awaitable[None]]) -> None:
    """Start ``vidgen mcp --root ROOT`` and run ``body(session)`` with an initialised client session."""
    pytest.importorskip("mcp")
    import anyio
    from mcp import ClientSession, StdioServerParameters, stdio_client

    @asynccontextmanager
    async def session() -> AsyncIterator[Any]:
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "vidgen", "mcp", "--root", str(root)], env=dict(os.environ), cwd=str(root)
        )
        with open(os.devnull, "w", encoding="utf-8") as errlog:
            async with stdio_client(params, errlog=errlog) as (read, write), ClientSession(read, write) as client:
                init = await client.initialize()
                assert attr(init, "server_info", "serverInfo").name == "schu-video-generator"
                yield client

    async def main_() -> None:
        async with session() as client:
            await body(client)

    anyio.run(main_)


def texts(result: Any) -> list[str]:
    return [c.text for c in result.content if c.type == "text"]


def doc_of(result: Any) -> dict[str, Any]:
    assert not attr(result, "is_error", "isError"), texts(result)
    return json.loads(texts(result)[0])


def error_text(result: Any) -> str:
    assert attr(result, "is_error", "isError")
    return "\n".join(texts(result))


def test_list_scenes_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: Any, cwd: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(list(args))
        return mcp_server.CommandRun(0, {"ok": True}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        for arguments in ({}, {"search": "one number"}, {"type": "stat"}, {"full": True}):
            await server.call_tool("list_scenes", arguments)
        for conflict in ({"search": "x", "type": "stat"}, {"type": "stat", "full": True}, {"search": "x", "full": True}):
            with pytest.raises(Exception, match="only one of search, type and full"):
                await server.call_tool("list_scenes", conflict)

    anyio.run(body)
    assert [args[1:-1] for args in ran] == [["--brief"], ["--search=one number"], ["--type=stat"], []]


def test_storyboard_changes_option(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        return mcp_server.CommandRun(0, {"ok": True, "sheets": []}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        await server.call_tool("storyboard", {"changes": True})
        with pytest.raises(Exception, match="no next page"):
            await server.call_tool("storyboard", {"changes": True, "image_offset": 3})

    anyio.run(body)
    assert len(ran) == 1 and "--changes" in ran[0]


def test_at_takes_only_times(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        return mcp_server.CommandRun(0, {"ok": True, "moments": []}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        await server.call_tool("at", {"times": [83.5, "1:02.5"], "around": 0.5})
        for times in (["../other"], ["--help"], [-1]):   # no project outside the root, no option
            with pytest.raises(Exception, match="not a time|may not start with"):
                await server.call_tool("at", {"times": times})

    anyio.run(body)
    assert ran == [["at", str(tmp_path.resolve()), "83.500000", "62.500000", "--preview", "--around=0.5", "--json"]]


def test_script_reads_and_writes_inside_the_root_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        return mcp_server.CommandRun(0, {"ok": True}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        await server.call_tool("script", {"variant": "pt", "format": "txt", "output": "exports/pt.txt"})
        with pytest.raises(Exception, match="outside the folder"):
            await server.call_tool("script", {"output": "../script.md"})
        await server.call_tool("script", {"compare": "exports/pt.txt"})
        with pytest.raises(Exception, match="outside the folder"):
            await server.call_tool("script", {"compare": "../script.md"})
        await server.call_tool("script", {"apply": "exports/pt.txt", "beats": ["a_b1"]})
        with pytest.raises(Exception, match="outside the folder"):
            await server.call_tool("script", {"apply": "../script.md"})

    anyio.run(body)
    root = tmp_path.resolve()
    page = root / "exports" / "pt.txt"
    assert ran == [
        ["script", str(root), "--variant=pt", "--format=txt", f"--output={page}", "--json"], ["script", str(root), f"--compare={page}", "--json"],
        ["script", str(root), f"--apply={page}", "--beat=a_b1", "--json"],
    ]


def test_the_tts_tool_passes_its_limit_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        return mcp_server.CommandRun(0, {"ok": True}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        await server.call_tool("tts", {"dry_run": False, "confirm_cost": True, "max_chars": 0})
        await server.call_tool("tts", {})
        with pytest.raises(Exception, match="max_chars"):
            await server.call_tool("tts", {"max_chars": -1})

    anyio.run(body)
    root = str(tmp_path.resolve())
    assert ran == [["tts", root, "--max-chars=0", "--json"], ["tts", root, "--dry-run", "--json"]]


def test_lint_of_all_languages_asks_before_a_paid_transcription(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        return mcp_server.CommandRun(0, {"ok": True}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    variants = {"pt": {"language": "pt", "stt": {"provider": "elevenlabs"}}}
    config = minimal_config(language="en", stt={"provider": "faster_whisper"}, variants=variants)
    (tmp_path / "video.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    server = mcp_server.build_server(tmp_path)

    async def body() -> None:
        for option in ({"readback": True}, {"rule": ["unclear_speech"]}):
            with pytest.raises(Exception, match="confirm_cost=true"):
                await server.call_tool("lint", {"all_languages": True, **option})
        assert ran == []
        await server.call_tool("lint", {"readback": True})
        await server.call_tool("lint", {"all_languages": True})
        await server.call_tool("lint", {"readback": True, "all_languages": True, "confirm_cost": True})
        (tmp_path / "video.yaml").write_text("title: [broken\n", encoding="utf-8")
        await server.call_tool("lint", {"readback": True, "all_languages": True})   # the command says what is wrong

    anyio.run(body)
    assert len(ran) == 4


def test_several_variants_in_one_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The four tools pass the names on; pictures come from each variant's document (whole-video sheets first)."""
    pytest.importorskip("mcp")
    import anyio

    from vidgen import mcp_server

    ran: list[list[str]] = []
    pictures = {name: tmp_path / f"{name}.png" for name in ("a", "a_video", "b_video")}
    for k, path in enumerate(pictures.values()):
        path.write_bytes(png_bytes((24 + k, 16)))
    sheets = [{"sheets": [{"kind": "scene", "path": str(pictures["a"])}, {"kind": "video", "path": str(pictures["a_video"])}]},
              {"sheets": [{"kind": "video", "path": str(pictures["b_video"])}]}]
    thumbnails = [{"path": str(pictures["a"]), "small": str(pictures["b_video"])}] * 5

    async def fake_run(args: list[str], root: Path, progress: Any = None) -> mcp_server.CommandRun:
        ran.append(args)
        documents = {"storyboard": sheets, "thumbnail": thumbnails if "--all-variants" in args else thumbnails[:2]}.get(args[0], [{}, {}])
        return mcp_server.CommandRun(0, {"ok": True, "variants": documents}, [])

    monkeypatch.setattr(mcp_server, "run_vidgen", fake_run)
    config = minimal_config(variants={"a": {}, "b": {"stt": {"provider": "elevenlabs"}}}, stt={"provider": "faster_whisper"})
    (tmp_path / "video.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    server = mcp_server.build_server(tmp_path)

    async def content(tool: str, **options: Any) -> list[Any]:
        result = await server.call_tool(tool, options)
        return list(result.content if hasattr(result, "content") else result)

    async def body() -> None:
        for tool in ("lint", "render"):
            await content(tool, variant=["a", "b"])
        [text, *images] = await content("storyboard", variant=["a", "b"])
        assert [Path(p).stem for p in json.loads(text.text)["mcp_images"]["returned"]] == ["a_video", "b_video", "a"] and len(images) == 3
        [text, *images] = await content("thumbnail", variant=["a", "b"])
        assert len(images) == 4 and "mcp_images" not in json.loads(text.text)
        [text, *images] = await content("thumbnail", all_variants=True)
        assert len(images) == 8 and json.loads(text.text)["mcp_images"]["total"] == 10
        for paid in ({"variant": ["a", "b"]}, {"all_variants": True}):
            with pytest.raises(Exception, match="confirm_cost=true"):
                await content("lint", readback=True, **paid)
        await content("lint", readback=True, variant=["a"])

    anyio.run(body)
    assert all(args.count("--variant=a") == args.count("--variant=b") == 1 for args in ran[:4])
    assert "--all-variants" in ran[4] and ran[5][0] == "lint" and len(ran) == 6


@pytest.mark.slow
def test_server_tools_guide_and_resources(tmp_path: Path) -> None:
    async def body(client: Any) -> None:
        tools = (await client.list_tools()).tools
        assert {t.name for t in tools} == TOOLS
        tts = next(t for t in tools if t.name == "tts")
        schema = attr(tts, "input_schema", "inputSchema")
        assert schema["properties"]["dry_run"]["default"] is True and schema["properties"]["confirm_cost"]["default"] is False
        assert "ctx" not in schema["properties"] and "COSTS MONEY" in tts.description
        jobs = attr(next(t for t in tools if t.name == "render"), "input_schema", "inputSchema")["properties"]["jobs"]
        assert jobs["default"] == 1 and "auto" in json.dumps(jobs) and '"maximum": 16' in json.dumps(jobs)

        doc = doc_of(await client.call_tool("guide", {"topic": "start"}))
        assert doc["command"] == "guide" and doc["topic"] == "start" and doc["text"].startswith("## ")
        assert "did you mean" in error_text(await client.call_tool("guide", {"topic": "pacng"}))
        assert "may not start with '-'" in error_text(await client.call_tool("guide", {"topic": "--list"}))
        assert "scene=TYPE" in error_text(await client.call_tool("schema", {}))  # the whole schema only on request
        assert "did you mean 'calm'" in error_text(await client.call_tool("music_preview", {"mood": "calmm"}))
        assert "outside the folder" in error_text(await client.call_tool("music_preview", {"mood": "calm", "out": "../x"}))
        stat = doc_of(await client.call_tool("schema", {"scene": "stat"}))
        assert stat["schema"]["properties"]["value"] and len(json.dumps(stat)) < 50_000

        resources = {str(r.uri) for r in (await client.list_resources()).resources}
        assert {"vidgen://guide", "vidgen://guide/start", "vidgen://guide/workflow", "vidgen://schema"} <= resources
        start = (await client.read_resource("vidgen://guide/start")).contents[0]
        assert start.text == doc["text"]
        from vidgen.guide import entry_page_text

        assert (await client.read_resource("vidgen://guide")).contents[0].text == entry_page_text()   # the short page only
        schema_doc = json.loads((await client.read_resource("vidgen://schema")).contents[0].text)
        assert schema_doc["$schema"].startswith("https://json-schema.org/") and "scenes" in schema_doc["properties"]

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_validate_paths_and_cost_guards(tmp_path: Path) -> None:
    root = tmp_path / "root"
    tiny_project(root / "proj")
    tiny_project(tmp_path / "outside")
    leaky = minimal_config(scenes=[{"id": "a", "type": "image", "params": {"path": "../../outside/video.yaml"}, "beats": [{"text": "Hi."}]}])
    (root / "leaky").mkdir(parents=True)
    (root / "leaky" / "video.yaml").write_text(yaml.safe_dump(leaky), encoding="utf-8")

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("validate", {"project": "proj"}))
        assert doc["ok"] and doc["scenes"] == 2 and doc["project"] == str((root / "proj").resolve())
        for bad in ("../outside", str(tmp_path / "outside")):
            assert "outside the folder" in error_text(await client.call_tool("validate", {"project": bad}))
        # a file the config names is confined too (Step 60)
        assert "outside the allowed folder" in error_text(await client.call_tool("validate", {"project": "leaky"}))
        assert "outside the folder" in error_text(await client.call_tool("init", {"dir": "../evil"}))
        assert "outside the folder" in error_text(await client.call_tool("export", {"kind": "gif", "project": "proj", "output": "/tmp/x.gif"}))

        message = error_text(await client.call_tool("tts", {"project": "proj", "dry_run": False}))
        assert "confirm_cost=true" in message and not (root / "proj" / "audio").exists()
        assert "confirm_cost=true" in error_text(await client.call_tool("imagegen", {"project": "proj", "dry_run": False}))
        doc = doc_of(await client.call_tool("tts", {"project": "proj"}))  # dry run by default: free
        assert doc["dry_run"] is True and [b["beat"] for b in doc["beats"]] == ["intro_b1", "card_b1"]

        (root / "proj" / "video.yaml").write_text("title: [broken\n", encoding="utf-8")
        failed = json.loads(error_text(await client.call_tool("validate", {"project": "proj"})))
        assert failed["ok"] is False and failed["command"] == "validate"

        doc = doc_of(await client.call_tool("init", {"dir": "fresh"}))
        assert Path(doc["config_file"]) == (root / "fresh" / "video.yaml").resolve()
        result = await client.call_tool("list_icons", {"search": "rocket", "sheet": True})
        doc = doc_of(result)
        assert doc["count"] >= 1 and doc["sheets"] == [str((root / "build" / "mcp" / "icons.png").resolve())]
        assert [c.type for c in result.content] == ["text", "image"]

    run_session(root, body)


TINY_SCORE = """title: Tiny
key: A minor
tempo: 120
bars: 2
progression: "i VI"
tracks:
  pad: {instrument: pad, play: chords}
  kick: {instrument: kick, steps: "x... x... x... x..."}
"""


@pytest.mark.slow
def test_server_music_tools(tmp_path: Path) -> None:
    """Step 188: music_template / music_patches / music_render / music_check."""
    (tmp_path / "assets" / "music").mkdir(parents=True)
    (tmp_path / "assets" / "music" / "tiny.yaml").write_text(TINY_SCORE, encoding="utf-8")
    (tmp_path / "assets" / "music" / "bad.yaml").write_text(TINY_SCORE.replace("instrument: pad,", "instrument: pda,"), encoding="utf-8")

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("music_template", {}))
        assert doc["action"] == "template" and len(doc["templates"]) == 17 and "path" not in doc
        doc = doc_of(await client.call_tool("music_template", {"bed": "momentum"}))
        written = tmp_path / "assets" / "music" / "momentum.yaml"
        assert Path(doc["path"]) == written.resolve() and written.read_text(encoding="utf-8").startswith("# Momentum")
        assert "exists" in error_text(await client.call_tool("music_template", {"bed": "momentum"}))
        assert "did you mean 'momentum'" in error_text(await client.call_tool("music_template", {"bed": "momentm", "out": "x.yaml"}))
        assert "outside the folder" in error_text(await client.call_tool("music_template", {"bed": "calm", "out": "../calm.yaml"}))
        doc = doc_of(await client.call_tool("music_template", {"bed": "tidewater", "out": "themes/tide.yaml"}))  # Step 190: a score bed's own score
        assert (tmp_path / "themes" / "tide.yaml").read_text(encoding="utf-8").startswith("# Tidewater: a score-file template")

        doc = doc_of(await client.call_tool("music_patches", {}))
        assert doc["action"] == "patches" and any(i["name"] == "supersaw" and "settings" not in i for i in doc["instruments"])
        doc = doc_of(await client.call_tool("music_patches", {"name": "duck"}))
        assert not doc["instruments"] and [e["name"] for e in doc["effects"]] == ["duck"]

        doc = doc_of(await client.call_tool("music_render", {"score": "assets/music/tiny.yaml"}))
        assert Path(doc["wav"]) == (tmp_path / "build" / "mcp" / "music" / "tiny.mp3").resolve() and Path(doc["wav"]).is_file()
        assert doc["key"] == "A minor" and doc["bars"] == 2 and doc["loudness"] == pytest.approx(-28, abs=0.5)
        failed = json.loads(error_text(await client.call_tool("music_render", {"score": "assets/music/bad.yaml"})))
        assert failed["ok"] is False and "did you mean 'pad'" in failed["error"]["message"]
        assert "outside the folder" in error_text(await client.call_tool("music_render", {"score": "../x.yaml"}))

        result = await client.call_tool("music_check", {"source": "assets/music/tiny.yaml", "images": 1})
        doc = doc_of(result)
        assert doc["action"] == "check" and doc["verdict"] and Path(doc["files"]["spectrogram"]).is_file()
        assert [c.type for c in result.content] == ["text", "image"]
        doc = doc_of(await client.call_tool("music_check", {"source": "assets/music/tiny.yaml", "compare": str(tmp_path / "build" / "mcp" / "music" / "tiny.mp3"), "images": 0}))
        assert doc["compare"]["table"] and Path(doc["files"]["spectrogram"]).name == "tiny-vs-tiny.png"

        # Step 286: audio_check measures any audio file (here the rendered piece)
        doc = json.loads(texts(await client.call_tool("audio_check", {"target": "build/mcp/music/tiny.mp3", "preset": "broadcast"}))[0])
        assert doc["command"] == "audio" and doc["measured"]["integrated_lufs"] == pytest.approx(-28, abs=0.7)
        assert doc["checks"][0]["preset"] == "broadcast" and doc["ok"] is False   # -28 LUFS misses -23
        assert "outside the folder" in error_text(await client.call_tool("audio_check", {"target": "../x.mp3"}))

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_parts_lists_and_returns_the_sheet(tmp_path: Path) -> None:
    """Step 369: parts lists the ready-made parts, and with a sheet returns it as a picture."""

    async def body(client: Any) -> None:
        listed = doc_of(await client.call_tool("parts", {"kind": "sky", "sheet": False}))
        assert listed["action"] == "list" and {p["kind"] for p in listed["parts"]} == {"sky"}
        result = await client.call_tool("parts", {"names": ["tesseract", "flare"], "size": "96x54"})
        doc = doc_of(result)
        assert doc["action"] == "sheet" and [p["name"] for p in doc["parts"]] == ["tesseract", "flare"]
        assert [c.type for c in result.content] == ["text", "image"]
        assert Path(doc["sheet"]) == (tmp_path / "build" / "mcp" / "parts_sheet.png").resolve()
        assert "did you mean 'flare'" in error_text(await client.call_tool("parts", {"names": ["flair"], "sheet": False}))

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_motion_check_returns_the_strips(tmp_path: Path) -> None:
    """Step 360: motion_check watches a video file under the root and returns its strips as pictures."""
    import subprocess

    import numpy as np

    frames = np.full((40, 48, 64, 3), 120, np.uint8)
    frames[:, :, :, 0] = np.arange(40, dtype=np.uint8)[:, None, None] * 3  # changing a little every frame
    frames[:, :, :, 1] = np.arange(64, dtype=np.uint8)[None, None, :] * 3  # not a flat picture
    frames[20:23] = 0  # three black frames
    command = [shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x48", "-r", "30",
               "-i", "-", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p", str(tmp_path / "clip.mp4")]
    subprocess.run(command, input=frames.tobytes(), check=True, capture_output=True)

    async def body(client: Any) -> None:
        result = await client.call_tool("motion_check", {"target": "clip.mp4", "images": 1})
        doc = doc_of(result)
        assert doc["command"] == "motion" and doc["ok"] is True and doc["counts"]["error"] == 1  # fail_on never: the strips come back
        assert [c.type for c in result.content] == ["text", "image"]
        assert Path(doc["findings"][0]["strip"]).parent == (tmp_path / "build" / "mcp" / "motion").resolve()
        assert "outside the folder" in error_text(await client.call_tool("motion_check", {"target": "../x.mp4"}))

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_music_plan_drafts_a_music_video(tmp_path: Path) -> None:
    """Step 362: music_plan proposes the scenes of a score bed and writes a draft under the root."""

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("music_plan", {"score": "tidewater"}))
        assert doc["ok"] is True and doc["action"] == "plan" and doc["scenes"] and doc["draft"] is None
        doc = doc_of(await client.call_tool("music_plan", {"score": "tidewater", "out": "mv", "max_scene": 12}))
        assert Path(doc["draft"]["config"]) == (tmp_path / "mv" / "video.yaml").resolve() and not doc["draft"]["problems"]
        assert "already exists" in error_text(await client.call_tool("music_plan", {"score": "tidewater", "out": "mv"}))
        assert "outside the folder" in error_text(await client.call_tool("music_plan", {"score": "tidewater", "out": "../mv"}))

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_space_page_writes_a_space_scene_out_as_code(tmp_path: Path) -> None:
    """Step 378: space_page writes the page of a space scene as a web scene's script, inside the project only."""
    config = {"title": "Space", "format": {"width": 320, "height": 180, "fps": 10},
              "scenes": [{"id": "rings", "type": "space", "duration": 2, "params": {"bodies": [{"name": "Saturn"}], "camera": {"move": "arc", "subject": "Saturn"}}}]}
    (tmp_path / "video.yaml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("space_page", {"scene": "rings"}))
        assert doc["ok"] is True and (tmp_path / "extensions" / "rings.js").is_file()
        assert "exists already" in error_text(await client.call_tool("space_page", {"scene": "rings"}))
        assert "in the project folder" in error_text(await client.call_tool("space_page", {"scene": "rings", "out": "../x.js"}))

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_studio_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Step 198: an agent answers a studio hand-off through the disk (studio_sessions / studio_read /
    studio_check / studio_propose); the studio picks the proposal up from the session's inbox."""
    from vidgen.studio_app.app import StudioApp
    from vidgen.studio_app.session import write_open_marker

    monkeypatch.setenv("VIDGEN_CACHE_DIR", str(tmp_path / "cache"))
    (tmp_path / "video.yaml").write_text("title: x\n", encoding="utf-8")
    app = StudioApp(tmp_path, studio=tmp_path / "build" / "studio")
    app.load(text=TINY_SCORE)
    assert app.session is not None
    write_open_marker(app.studio, "http://127.0.0.1:9/", app.session.id)
    app.add_note(None, 1.0, "the kick is too plain")
    app.ask()
    louder = TINY_SCORE.replace('steps: "x... x... x... x..."', 'steps: "x... x.x. x... x.x."')

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("studio_sessions", {}))
        [listed] = doc["sessions"]
        assert listed["id"] == app.session.id and listed["open"] and listed["open_notes"] == 1 and listed["request"]["answered"] is False
        doc = doc_of(await client.call_tool("studio_read", {}))
        assert doc["command"] == "studio_read" and doc["base"] == 1 and doc["score"] == TINY_SCORE
        assert doc["notes"][0]["id"] == "n1" and doc["notes"][0]["text"] == "the kick is too plain" and "studio_propose" in doc["how_to_answer"]
        assert "no studio session" in error_text(await client.call_tool("studio_read", {"session": "20990101-000000-abcd"}))
        doc = doc_of(await client.call_tool("studio_variations", {}))  # Step 199
        assert doc["version"] == 1 and doc["variations"] and all(v["label"] and "tracks:" in v["score"] for v in doc["variations"])
        result = await client.call_tool("studio_check", {"score": louder, "images": 1})
        doc = doc_of(result)
        assert doc["action"] == "check" and doc["verdict"] and doc["base"] == 1 and [c.type for c in result.content] == ["text", "image"]
        assert "did you mean 'kick'" in error_text(await client.call_tool("studio_propose", {
            "score": louder.replace("instrument: kick", "instrument: kik"), "explanations": {"n1": "x"}}))
        doc = doc_of(await client.call_tool("studio_propose", {
            "score": louder, "explanations": {"n1": "two off-beat kicks: it pushes forward"}, "summary": "busier kick", "agent": "test"}))
        assert doc["studio_open"] and doc["missing_notes"] == [] and Path(doc["file"]).parent.name == "inbox"

    run_session(tmp_path, body)
    polled = app.poll(None)
    assert polled["made"] == ["p1"] and polled["session"]["versions"][1]["label"] == "agent: busier kick"
    assert polled["notes"][0]["answers"][0]["text"] == "two off-beat kicks: it pushes forward"


@pytest.mark.slow   # list_music makes every bed's loop (about a minute and a half)
def test_server_list_music_has_every_bed(tmp_path: Path) -> None:
    """Step 190: list_music lists the beds (17 since Step 192), the score beds described like the others."""
    from vidgen.music import BUILTIN_BEDS

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("list_music", {}))
        beds = {m["name"]: m for m in doc["music"] if m["origin"] == "builtin"}
        assert list(beds) == list(BUILTIN_BEDS) and len(beds) == 17
        for name, key, tempo in (("tidewater", "E minor", 108), ("skyline", "D minor", 128), ("time_of_flight", "B minor", 108)):
            bed = beds[name]
            assert (bed["key"], bed["tempo"]) == (key, tempo) and bed["use"] and "score file" in bed["description"]
            assert bed["loudness"] == pytest.approx(-28, abs=0.1)

    run_session(tmp_path, body)


@pytest.mark.render
@pytest.mark.slow
def test_server_storyboard_and_lint_return_pictures(tmp_path: Path) -> None:
    tiny_project(tmp_path / "proj")

    async def body(client: Any) -> None:
        progress: list[Any] = []

        async def on_progress(value: float, total: float | None, message: str | None) -> None:
            progress.append((value, message))

        result = await client.call_tool("storyboard", {"project": "proj", "images": 1}, progress_callback=on_progress)
        doc = doc_of(result)
        images = [c for c in result.content if c.type == "image"]
        assert len(images) == 1 and attr(images[0], "mime_type", "mimeType") == "image/png"
        sheet = Image.open(io.BytesIO(base64.b64decode(images[0].data)))
        assert max(sheet.size) <= MAX_IMAGE_SIDE and sheet.width == doc["sheets"][0]["width"]
        assert doc["mcp_images"]["total"] == len(doc["sheets"]) and doc["mcp_images"]["returned"] == [doc["sheets"][0]["path"]]

        doc = doc_of(await client.call_tool("lint", {"project": "proj", "fail_on": "never"}))
        assert doc["command"] == "lint" and doc["stills"] == 2 and doc["rendered"] == []  # the storyboard's stills reused

        doc = doc_of(await client.call_tool("animatic", {"project": "proj", "captions": False, "no_audio": True}))  # Step 138
        assert (doc["command"], doc["rendered"], doc["captions"], doc["audio"]) == ("animatic", [], False, False)
        assert Path(doc["output"]) == (tmp_path / "proj" / "output" / "out_animatic.mp4").resolve()

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_direct_returns_the_automatic_actions(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "examples" / "cartoon"
    data = yaml.safe_load((example / "video.yaml").read_text(encoding="utf-8"))
    (tmp_path / "toon").mkdir()
    (tmp_path / "toon" / "video.yaml").write_text(yaml.safe_dump({**data, "auto_direct": True}, sort_keys=False), encoding="utf-8")

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("direct", {"project": "toon", "scene": ["hill"]}))
        assert doc["command"] == "direct" and doc["scenes"] == [{"scene": "hill", "beats": [
            {"beat": "hill_flew", "actions": [{"effect": "moss", "to": "exclaim", "at": 0.2}]},   # Step 107: moss's written surprise
            {"beat": "hill_told", "actions": [{"look_at": "moss", "to": "dot"}]},
        ]}]

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_screenplay_writes_a_project(tmp_path: Path) -> None:
    text = "# Scene: yard\nPIP: Is that a kite?\n[Kit jumps.]\nKIT (doubtful): It is a box.\n"

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("screenplay", {"screenplay_text": text, "out": "toon"}))
        assert doc["command"] == "screenplay" and doc["scenes"][0]["characters"] == ["pip", "kit"]
        assert (tmp_path / "toon" / "video.yaml").is_file()
        assert "give either" in error_text(await client.call_tool("screenplay", {"out": "toon"}))
        # Step 115: a random cast (species repeated as --species=..., seed 0 passed), then a screenplay drawing cats
        cast = doc_of(await client.call_tool("cast", {"count": 2, "species": ["cat", "dog"], "out": "shared/cast.yaml"}))
        assert cast["command"] == "cast" and cast["species"] == ["cat", "dog"] and (tmp_path / "shared" / "cast.yaml").is_file()
        assert "outside the folder" in error_text(await client.call_tool("cast", {"count": 2, "out": "../cast.yaml"}))
        cats = doc_of(await client.call_tool("screenplay", {"screenplay_text": text, "out": "cats", "species": ["cat"], "seed": 3}))
        assert cats["ok"] and "species: cat" in (tmp_path / "cats" / "video.yaml").read_text(encoding="utf-8")

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_story_draft_writes_a_project_and_report(tmp_path: Path) -> None:
    text = 'In the lab, Mara checked the console.\n\n"It is late," said Mara.\n\n"Go home," Theo replied.\n'

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("story_draft", {"story_text": text, "out": "tale", "style": "flat"}))
        assert doc["command"] == "story" and doc["ok"] and [d["speaker"] for d in doc["dialogue"]] == ["mara", "theo"]
        assert Path(doc["config"]) == (tmp_path / "tale" / "video.yaml").resolve() and "## TODO" in doc["report_text"]
        assert (tmp_path / "tale" / "story_draft.md").is_file()
        assert "give either" in error_text(await client.call_tool("story_draft", {"out": "tale"}))
        (tmp_path / "story.txt").write_text(text, encoding="utf-8")
        doc = doc_of(await client.call_tool("story_draft", {"input_path": "story.txt", "out": "tale2"}))
        assert doc["ok"] and doc["scenes"][0]["place"] == "lab"

    run_session(tmp_path, body)


@pytest.mark.slow
def test_server_shorts_suggest_reports_and_writes_variants(tmp_path: Path) -> None:
    lines = ["Who opened the gate?", "Not me! It was open at dawn!", "Then where did the goats go?", "They ran up the hill in the rain."]
    beats = [{"text": f"{line} The farm was quiet and the fields were wet after a long night of storms."} for line in lines * 2]
    config = {"title": "Goats", "narration": {"words_per_second": 2.0}, "scenes": [{"id": "farm", "type": "text_card", "params": {"text": "Farm"}, "beats": beats}]}
    (tmp_path / "farm").mkdir()
    (tmp_path / "farm" / "video.yaml").write_text(json.dumps(config), encoding="utf-8")

    async def body(client: Any) -> None:
        doc = doc_of(await client.call_tool("shorts_suggest", {"project": "farm", "count": 2, "min_seconds": 15, "max_seconds": 30}))
        assert doc["command"] == "shorts" and doc["ok"] and doc["shorts"] and doc["written"] is None
        assert doc["shorts"][0]["hook"] and doc["shorts"][0]["seconds"] <= 30
        doc = doc_of(await client.call_tool("shorts_suggest", {"project": "farm", "min_seconds": 15, "max_seconds": 30, "write": True, "end_card": "More on the channel"}))
        assert doc["ok"] and doc["written"]["config_changed"] and (tmp_path / "farm" / "shorts.yaml").is_file()
        assert doc["shorts"][0]["variant"]["cut"]["end_card"] == "More on the channel"

    run_session(tmp_path, body)


@pytest.mark.slow
@pytest.mark.render
def test_server_character_sheet_returns_the_sheets(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "examples" / "svg_character"
    shutil.copytree(example, tmp_path / "cast", ignore=shutil.ignore_patterns("build", "exports", "output"))

    async def body(client: Any) -> None:
        result = await client.call_tool("character_sheet", {"project": "cast", "name": "pebble"})
        doc = doc_of(result)
        images = [c for c in result.content if c.type == "image"]
        assert [s["character"] for s in doc["sheets"]] == ["pebble"] and len(images) == 1
        assert Image.open(io.BytesIO(base64.b64decode(images[0].data))).size == (doc["sheets"][0]["width"], doc["sheets"][0]["height"])
        doc = doc_of(await client.call_tool("character_sheet", {"project": "cast"}))   # every character
        assert [s["character"] for s in doc["sheets"]] == ["sprout", "pebble"] and doc["mcp_images"]["total"] == 2
        assert "unknown character" in error_text(await client.call_tool("character_sheet", {"project": "cast", "name": "nobody"}))

    run_session(tmp_path, body)


def test_gallery_resources_include_the_web_gallery(tmp_path: Path) -> None:
    """Step 379: the web gallery's pages (docs/gallery/web) are resources under their own names,
    its index as ``vidgen://gallery/web-index``."""
    from vidgen.mcp_server import _add_resources

    web = tmp_path / "docs" / "gallery" / "web"
    web.mkdir(parents=True)
    for page in (web.parent / "README.md", web.parent / "pie.md", web / "README.md", web / "space.md"):
        page.write_text(f"# {page.stem}", encoding="utf-8")
    readers: dict[str, Callable[[], Any]] = {}

    class Server:
        def resource(self, uri: str, **_: Any) -> Callable[[Callable[[], Any]], None]:
            return lambda read: readers.__setitem__(uri, read)

    _add_resources(Server(), RootPolicy.at(tmp_path))
    gallery = {uri for uri in readers if uri.startswith("vidgen://gallery/")}
    assert gallery == {f"vidgen://gallery/{n}" for n in ("index", "pie", "web-index", "space")}
    assert readers["vidgen://gallery/space"]() == "# space" and readers["vidgen://gallery/web-index"]() == "# README"
