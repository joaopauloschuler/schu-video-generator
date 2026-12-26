"""Generated images (Step 55): requests and cache keys, prompt helpers, the OpenAI provider with a
mocked urlopen (success, errors, rate-limit retries), `vidgen imagegen`, validate warnings,
placeholders and the `image` scene's `generate:`. No network: the API is never called."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import io
import json
import logging
import shlex
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pydantic import ValidationError

from conftest import minimal_config
from test_run_locks import held_by_another_run
from vidgen import extensions, registry
from vidgen.cli import main
from vidgen.errors import Interrupted, VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.filelock import LOCKS_DIR
from vidgen.imagegen import (
    REPLACED_DIR,
    STYLE_PRESETS,
    GeneratedPicture,
    GenerateImage,
    ImageRequest,
    compose_prompt,
    generated_image,
    image_request,
    imagegen_warnings,
    scene_images,
    text_in_prompt,
)
from vidgen.imagegen import received
from vidgen.imagegen import run as imagegen_run
from vidgen.imagegen.openai import API_KEY_ENV, OpenAIImageProvider, parse_response
from vidgen.imagegen.placeholder import draw_placeholder, placeholder_path
from vidgen.imagegen.received import RECEIVED_DIR
from vidgen.imagegen.run import plan_imagegen, run_imagegen
from vidgen.project import Project
from vidgen.theme import Theme

KEY = "sk-test-secret-123"
PROMPT = "a lighthouse on a cliff at dawn"


def png_bytes(size: tuple[int, int] = (24, 16), color: tuple[int, int, int] = (10, 200, 30), fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format=fmt)
    return out.getvalue()


def api_body(data: bytes | None = None, revised: str | None = "a revised prompt") -> bytes:
    item: dict[str, Any] = {"b64_json": base64.b64encode(data if data is not None else png_bytes()).decode()}
    if revised is not None:
        item["revised_prompt"] = revised
    return json.dumps({"created": 1, "data": [item]}).encode()


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def http_error(code: int, body: str, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    msg = Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError("https://api.openai.com/v1/images/generations", code, "err", msg, io.BytesIO(body.encode()))


class FakeAPI:
    """Replaces urlopen: ``responses`` (exceptions or bodies) are used in order, then a PNG."""

    def __init__(self, responses: list[Any] | None = None) -> None:
        self.responses = list(responses or [])
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.requests.append(request)
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return FakeResponse(item)
        return FakeResponse(api_body())

    def body(self, k: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[k].data.decode())


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeAPI:
    fake = FakeAPI()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv(API_KEY_ENV, KEY)
    return fake


def provider(sleeps: list[float] | None = None) -> OpenAIImageProvider:
    return OpenAIImageProvider(sleep=(sleeps.append if sleeps is not None else lambda s: None))


def image_scene(generate: Any, scene_id: str = "pic", **params: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": "image", "params": {"generate": generate, **params}, "beats": [{"text": "A picture."}]}


@pytest.fixture
def gen_project(make_project):
    def make(scenes: list[dict[str, Any]] | None = None, **overrides: Any) -> Project:
        scenes = scenes if scenes is not None else [image_scene({"prompt": PROMPT, "negative": "people"})]
        return Project.load(make_project(minimal_config(scenes=scenes, **overrides)))

    return make


def store(request: ImageRequest, data: bytes | None = None) -> None:
    request.path.parent.mkdir(parents=True, exist_ok=True)
    request.path.write_bytes(data if data is not None else png_bytes())


# ----- prompts and requests ------------------------------------------------------------------------


def test_compose_prompt_adds_style_and_negative() -> None:
    assert compose_prompt("  a  cat ") == "a cat."
    assert compose_prompt("A cat!", "flat colours.", "dogs") == "A cat! Style: flat colours. Avoid: dogs."


def test_generate_param_shorthand_and_limits() -> None:
    assert GenerateImage.model_validate("a cat").prompt == "a cat"
    with pytest.raises(ValidationError):
        GenerateImage.model_validate({"prompt": ""})
    with pytest.raises(ValidationError):
        GenerateImage.model_validate({"prompt": "x", "aspect": "wide"})
    with pytest.raises(ValidationError, match="Extra inputs"):
        GenerateImage.model_validate({"prompt": "x", "colour": "red"})


def test_request_size_quality_and_style_from_config(gen_project) -> None:
    project = gen_project(imagegen={"style": "flat", "negative": "text, watermarks"})
    request = image_request(project, GenerateImage(prompt=PROMPT, negative="people"))
    assert (request.size, request.quality, request.model, request.provider) == ("1536x1024", "medium", "gpt-image-1", "openai")
    assert request.text == f"{PROMPT}. Style: {STYLE_PRESETS['flat']}. Avoid: people; text, watermarks."
    assert request.path == project.root / "assets" / "generated" / f"{request.key}.png"
    assert request.sidecar.name == f"{request.key}.json" and len(request.key) == 16
    assert request.estimated_cost == pytest.approx(0.063)
    # the scene's style replaces the project's; "none" drops it; own words are used as they are
    assert "Style" not in image_request(project, GenerateImage(prompt=PROMPT, style="none")).text
    assert "Style: chalk on a blackboard." in image_request(project, GenerateImage(prompt=PROMPT, style="chalk on a blackboard")).text


def test_size_follows_format_aspect_and_model(gen_project) -> None:
    gen = GenerateImage(prompt=PROMPT)
    assert image_request(gen_project(format={"width": 1080, "height": 1920}), gen).size == "1024x1536"
    assert image_request(gen_project(format={"width": 1080, "height": 1080}), gen).size == "1024x1024"
    assert image_request(gen_project(), GenerateImage(prompt=PROMPT, aspect="portrait")).size == "1024x1536"
    dalle = gen_project(imagegen={"model": "dall-e-3"})
    request = image_request(dalle, gen)
    assert (request.size, request.quality, request.estimated_cost) == ("1792x1024", "standard", pytest.approx(0.08))
    assert image_request(gen_project(imagegen={"size": "512x512", "model": "dall-e-2"}), gen).size == "512x512"
    assert image_request(gen_project(imagegen={"model": "my-model"}), gen).estimated_cost is None


def test_config_rejects_bad_imagegen(make_project) -> None:
    for bad in ({"provider": "midjourney"}, {"size": "big"}, {"modle": "x"}):
        with pytest.raises(VidgenError, match="imagegen"):
            Project.load(make_project(minimal_config(imagegen=bad)))


def test_cache_key_covers_what_changes_the_picture(gen_project) -> None:
    project = gen_project()
    base = GenerateImage(prompt=PROMPT, negative="people")
    key = image_request(project, base).key
    assert image_request(project, GenerateImage(prompt=f"  {PROMPT} ", negative="people")).key == key   # spacing only
    changed = [
        GenerateImage(prompt=PROMPT + " at night", negative="people"),
        GenerateImage(prompt=PROMPT, negative="birds"),
        GenerateImage(prompt=PROMPT, negative="people", seed=2),
        GenerateImage(prompt=PROMPT, negative="people", aspect="square"),
        GenerateImage(prompt=PROMPT, negative="people", style="photo"),
    ]
    keys = {image_request(project, g).key for g in changed}
    assert key not in keys and len(keys) == len(changed)
    for imagegen in ({"model": "dall-e-3"}, {"quality": "high"}, {"style": "photo"}, {"negative": "x"}):
        assert image_request(gen_project(imagegen=imagegen), base).key != key
    assert image_request(gen_project(format={"width": 1080, "height": 1920}), base).key != key


@pytest.mark.parametrize(
    ("prompt", "found"),
    [
        ('A shop sign that says "Open late"', "quotes text"),
        ("a poster with the title of the talk", "'title'"),
        ("a company logo on a mug", "'logo'"),
        ("a bar chart of sales", "chart"),
        ("a quiet street, no text, no logos", None),
        ("a desk without any lettering", None),
        ("a lighthouse on a cliff at dawn", None),
    ],
)
def test_text_in_prompt(prompt: str, found: str | None) -> None:
    reason = text_in_prompt(prompt)
    assert (reason is None) if found is None else (reason is not None and found in reason)


# ----- the image scene's params, validate and render warnings --------------------------------------


@pytest.mark.slow
def test_image_params_need_path_or_generate() -> None:
    extensions.load_builtins()
    cls = registry.get("image").cls
    assert cls.validate_params({"generate": "a cat"}).generate.prompt == "a cat"
    with pytest.raises(ValidationError, match="path or generate is required"):
        cls.validate_params({"caption": "x"})
    with pytest.raises(ValidationError, match="not both"):
        cls.validate_params({"path": "a.png", "generate": "a cat"})


def test_scene_images_and_validate_warnings(gen_project, capsys: pytest.CaptureFixture[str]) -> None:
    project = gen_project([image_scene({"prompt": PROMPT}), image_scene('a sign that says "Hi"', "sign"), {"id": "t", "type": "text_card", "params": {"text": "x"}, "duration": 1}])
    images = scene_images(project)
    assert [(i.scene_id, i.location) for i in images] == [("pic", "scenes[0].params.generate"), ("sign", "scenes[1].params.generate")]
    warnings = imagegen_warnings(project, images)
    assert warnings[0].startswith('scenes[1].params.generate.prompt: it quotes text ("Hi"); image generators render text poorly')
    assert warnings[1].startswith(f"generated images not made yet for pic ({images[0].request.key}.png), sign")
    assert main(["validate", str(project.root)]) == 0
    captured = capsys.readouterr()
    assert "run `vidgen imagegen`" in captured.err and "images:    0 generated, 2 missing" in captured.out
    for image in images:
        store(image.request)
    assert main(["validate", str(project.root)]) == 0
    captured = capsys.readouterr()
    assert "not made yet" not in captured.err and "images:    2 generated, 0 missing" in captured.out


def test_scene_types_without_params_model_and_extension_generate(gen_project) -> None:
    from conftest import write_files

    project = gen_project([
        {"id": "raw", "type": "raw_card", "params": {"anything": 1}, "duration": 1},
        {"id": "back", "type": "backdrop", "params": {"art": "a forest"}, "duration": 1},
    ])
    write_files(project.root, {"extensions/mine.py": """
        from vidgen.api import *

        @scene("raw_card")
        class RawCard(NarratedScene):
            def construct(self):
                self.wait(1)

        @scene("backdrop")
        class Backdrop(NarratedScene):
            class Params(SceneParams):
                art: GenerateImage

            def construct(self):
                self.wait(1)
    """})
    (image,) = scene_images(project)
    assert (image.scene_id, image.location, image.generate.prompt) == ("back", "scenes[1].params.art", "a forest")


def test_validate_lists_variant_images_that_differ(gen_project, capsys: pytest.CaptureFixture[str]) -> None:
    project = gen_project(variants={"vertical": {"format": {"width": 1080, "height": 1920}}, "light": {"theme": {"preset": "light_academic"}}})
    assert main(["validate", str(project.root)]) == 0
    out = capsys.readouterr().out
    assert "images [vertical]: 0 generated, 1 missing" in out and "images [light]" not in out


def test_render_warns_about_missing_pictures(gen_project, caplog: pytest.LogCaptureFixture) -> None:
    from vidgen.render.pipeline import warn_images

    project = gen_project()
    with caplog.at_level(logging.WARNING, logger="vidgen"), extensions.project_session(project):
        warn_images(project)
    assert "generated image not made yet for pic; a placeholder is shown" in caplog.text


# ----- the OpenAI provider (mocked) ----------------------------------------------------------------


def test_provider_request_and_response(api: FakeAPI, gen_project) -> None:
    project = gen_project()
    request = image_request(project, GenerateImage(prompt=PROMPT))
    picture = provider().generate(request)
    sent = api.requests[0]
    assert sent.full_url == "https://api.openai.com/v1/images/generations" and sent.get_method() == "POST"
    assert sent.get_header("Authorization") == f"Bearer {KEY}" and sent.get_header("Content-type") == "application/json"
    assert api.body() == {"model": "gpt-image-1", "prompt": request.text, "n": 1, "size": "1536x1024", "quality": "medium"}
    assert picture.data.startswith(b"\x89PNG") and picture.revised_prompt == "a revised prompt"
    dalle = image_request(gen_project(imagegen={"model": "dall-e-2"}), GenerateImage(prompt=PROMPT))
    provider().generate(dalle)
    assert api.body() == {"model": "dall-e-2", "prompt": dalle.text, "n": 1, "size": "1024x1024", "response_format": "b64_json"}


def test_provider_converts_other_formats_and_rejects_bad_responses() -> None:
    picture = parse_response(api_body(png_bytes(fmt="JPEG"), revised=" "))
    assert picture.data.startswith(b"\x89PNG") and picture.revised_prompt is None
    for body in (b"{}", b"not json", json.dumps({"data": [{"b64_json": "!!"}]}).encode()):
        with pytest.raises(VidgenError, match="unreadable response"):
            parse_response(body)
    with pytest.raises(VidgenError, match="not a picture"):
        parse_response(api_body(b"hello"))


def test_rate_limit_is_retried_with_retry_after(api: FakeAPI, gen_project) -> None:
    api.responses = [http_error(429, '{"error": {"code": "rate_limit_exceeded"}}', {"Retry-After": "7"}), http_error(503, "busy")]
    sleeps: list[float] = []
    request = image_request(gen_project(), GenerateImage(prompt=PROMPT))
    assert provider(sleeps).generate(request).data.startswith(b"\x89PNG")
    assert sleeps == [7.0, 8.0] and len(api.requests) == 3   # Retry-After, then backoff 4 * 2**1


def test_timeouts_retried_then_given_up(api: FakeAPI, gen_project) -> None:
    request = image_request(gen_project(), GenerateImage(prompt=PROMPT))
    api.responses = [urllib.error.URLError(TimeoutError("timed out"))] * 4
    sleeps: list[float] = []
    with pytest.raises(VidgenError, match="cannot reach OpenAI: TimeoutError"):
        provider(sleeps).generate(request)
    assert sleeps == [4.0, 8.0, 16.0] and len(api.requests) == 4


def test_quota_and_client_errors_are_not_retried_and_hide_the_key(api: FakeAPI, gen_project) -> None:
    request = image_request(gen_project(), GenerateImage(prompt=PROMPT))
    api.responses = [http_error(429, '{"error": {"code": "insufficient_quota"}}')]
    with pytest.raises(VidgenError, match="OpenAI returned HTTP 429: .*insufficient_quota"):
        provider([]).generate(request)
    api.responses = [http_error(400, f'{{"error": {{"message": "rejected by the safety system", "key": "{KEY}"}}}}')]
    with pytest.raises(VidgenError) as info:
        provider([]).generate(request)
    assert "HTTP 400" in str(info.value) and "safety system" in str(info.value) and KEY not in str(info.value)
    assert len(api.requests) == 2


def test_missing_key(monkeypatch: pytest.MonkeyPatch, gen_project) -> None:
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    calls: list[Any] = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    project = gen_project()
    with pytest.raises(VidgenError, match=f"{API_KEY_ENV} is not set"):
        run_imagegen(project, out=lambda line: None)
    assert calls == [] and not (project.root / "assets" / "generated").exists()


# ----- vidgen imagegen ---------------------------------------------------------------------------


def test_dry_run_lists_prompts_and_cost_without_a_key(monkeypatch: pytest.MonkeyPatch, gen_project, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv(API_KEY_ENV, raising=False)
    project = gen_project([image_scene({"prompt": PROMPT}), image_scene({"prompt": PROMPT}, "again"), image_scene("a red door", "door")], imagegen={"style": "photo"})
    assert main(["imagegen", str(project.root), "--dry-run"]) == 0
    out = capsys.readouterr().out.splitlines()
    first, door = scene_images(project)[0].request, scene_images(project)[2].request
    assert out[0] == f"would generate {first.key}.png for pic, again (1536x1024, gpt-image-1 medium, ~$0.063)"
    assert out[1] == f"    prompt: {first.text}" and f"Style: {STYLE_PRESETS['photo']}." in out[1]
    assert out[2].startswith(f"would generate {door.key}.png for door")
    assert out[-1].startswith("dry run: 2 picture(s) to generate, estimated $0.13 (OpenAI list prices")
    assert not (project.root / "assets" / "generated").exists()


def test_generate_store_skip_force_and_scene_filter(api: FakeAPI, gen_project) -> None:
    project = gen_project([image_scene({"prompt": PROMPT}), image_scene("a red door", "door")])
    lines: list[str] = []
    plan = run_imagegen(project, provider=provider(), out=lines.append)
    assert len(plan.todo) == 2 and len(api.requests) == 2
    request = scene_images(project)[0].request
    assert Image.open(request.path).format == "PNG"
    sidecar = json.loads(request.sidecar.read_text(encoding="utf-8"))
    assert sidecar["prompt"] == PROMPT and sidecar["sent_prompt"] == request.text and sidecar["revised_prompt"] == "a revised prompt"
    assert (sidecar["provider"], sidecar["model"], sidecar["size"], sidecar["scenes"]) == ("openai", "gpt-image-1", "1536x1024", ["pic"])
    assert len(sidecar["created"]) == 10 and KEY not in request.sidecar.read_text(encoding="utf-8")
    assert lines[0].startswith(f"[1/2] generated {request.key}.png for pic") and lines[-1].startswith("done: 2 picture(s) generated")
    # cached: nothing to do; --force and --scene make one again
    lines.clear()
    assert run_imagegen(project, provider=provider(), out=lines.append).todo == [] and lines == ["nothing to do: 2 picture(s) up to date in assets/generated/"]
    run_imagegen(project, provider=provider(), force=True, scene_ids=["door"], out=lines.append)
    assert len(api.requests) == 3 and api.body()["prompt"] == "a red door."
    with pytest.raises(VidgenError, match="unknown scene"):
        plan_imagegen(project, ["nope"])


def test_a_different_picture_that_a_new_one_replaces_is_kept(api: FakeAPI, gen_project, monkeypatch, capsys) -> None:
    project = gen_project()
    request = scene_images(project)[0].request
    argv = ["imagegen", str(project.root), "--force"]
    assert main(argv) == 0
    sidecar = request.sidecar.read_bytes()
    assert main(argv) == 0 and not (request.path.parent / REPLACED_DIR).exists()   # the same picture again
    retouched = png_bytes(color=(1, 2, 3))
    request.path.write_bytes(retouched)
    copy = request.path.parent / REPLACED_DIR / f"{request.key}-{hashlib.sha1(retouched).hexdigest()[:12]}.png"
    api.responses = [api_body(revised="another prompt")]
    capsys.readouterr()

    def disk_full(path: Path, text: str) -> None:
        write_text_atomic(path, text)
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:   # after the new sidecar, before the new picture
        patch.setattr(imagegen_run, "write_text_atomic", disk_full)
        assert main(argv) == 1
    assert main([*argv, "--json"]) == 0
    (image,) = json.loads(capsys.readouterr().out)["images"]
    assert Path(image["kept_copy"]) == copy and request.path.read_bytes() == png_bytes()
    assert copy.read_bytes() == retouched and copy.with_suffix(".json").read_bytes() == sidecar != request.sidecar.read_bytes()
    assert (copy.parent / ".gitignore").read_text(encoding="utf-8") == "*\n"
    request.path.write_bytes(retouched)
    assert main(argv) == 0
    assert f"kept a copy of the old {request.path.name}: assets/generated/{REPLACED_DIR}/{copy.name}\n" in capsys.readouterr().out


def test_scene_without_generate_and_orphans(gen_project, capsys: pytest.CaptureFixture[str]) -> None:
    project = gen_project([image_scene(PROMPT), {"id": "t", "type": "text_card", "params": {"text": "x"}, "duration": 1}])
    with pytest.raises(VidgenError, match="without a generate: param: t; scenes with one: pic"):
        plan_imagegen(project, ["t"])
    store(scene_images(project)[0].request)
    (project.root / "assets" / "generated" / "0123456789abcdef.png").write_bytes(png_bytes())
    assert main(["imagegen", str(project.root)]) == 0
    out = capsys.readouterr().out
    assert "no scene uses (not deleted): 0123456789abcdef.png" in out and "nothing to do: 1 picture(s)" in out


def test_variant_pictures_are_not_orphans(gen_project) -> None:
    project = gen_project(variants={"vertical": {"format": {"width": 1080, "height": 1920}}})
    vertical = Project.load(project.config_file, variant="vertical")
    for p in (project, vertical):
        store(scene_images(p)[0].request)
    assert plan_imagegen(project).orphans == [] and plan_imagegen(vertical).orphans == []


def test_error_midway_names_the_scene(api: FakeAPI, gen_project) -> None:
    project = gen_project([image_scene({"prompt": PROMPT}), image_scene("a red door", "door")])
    api.responses = [api_body(), http_error(400, "bad prompt")]
    with pytest.raises(VidgenError, match=r"picture for scene 'door': OpenAI returned HTTP 400: bad prompt\n\(1 of 2 done"):
        run_imagegen(project, provider=provider(), out=lambda line: None)
    assert scene_images(project)[0].request.exists and not scene_images(project)[1].request.exists


def printed_command(message: str) -> list[str]:
    """The arguments of the ``vidgen`` command that an error says to go on with."""
    (line,) = [line for line in message.splitlines() if "go on with: vidgen " in line]
    return shlex.split(line.partition("vidgen ")[2])


FOUR_PICTURES = ("a red door", "a blue door", "a green door", "a white door")


@pytest.mark.parametrize("interrupted", [False, True])
def test_the_command_after_a_stopped_force_pays_only_for_the_pictures_left(api: FakeAPI, gen_project, capsys, interrupted: bool) -> None:
    scenes = [image_scene(prompt, f"s{i}") for i, prompt in enumerate(FOUR_PICTURES, start=1)]
    root = gen_project([*scenes, image_scene(FOUR_PICTURES[2], "again")], variants={"alt": {"title": "Alt"}}).root   # again: the picture of s3
    assert main(["imagegen", str(root)]) == 0
    capsys.readouterr()
    api.responses = [api_body(), api_body(), KeyboardInterrupt() if interrupted else http_error(400, "bad prompt")]
    assert main(["imagegen", str(root), "--force", "--variant", "alt", "--json"]) == (130 if interrupted else 1)
    error = json.loads(capsys.readouterr().out)["error"]
    command = printed_command(error["message"])
    assert "2 of 4 done before the error; go on with: vidgen imagegen" in error["message"] and "run again" not in error["message"]
    assert ("picture for scene 's3': interrupted\n" in error["message"]) == interrupted
    assert command == ["imagegen", str(root), "--force", "--variant", "alt", "--scene", "s3", "--scene", "again", "--scene", "s4"]
    assert error["details"]["remaining"] == ["s3", "again", "s4"]
    assert [shlex.split(line)[1:] for line in error["details"]["commands"]] == [command]
    api.requests.clear()
    assert main(command) == 0
    assert [json.loads(r.data)["prompt"] for r in api.requests] == ["a green door.", "a white door."]


def test_an_interrupted_run_without_force_goes_on_when_run_again(api: FakeAPI, gen_project, capsys) -> None:
    root = gen_project([image_scene(PROMPT), image_scene("a red door", "door")]).root
    api.responses = [api_body(), KeyboardInterrupt()]
    assert main(["imagegen", str(root)]) == 130
    assert capsys.readouterr().err == "error: picture for scene 'door': interrupted\n(1 of 2 done before the error; run again to continue)\n"
    assert main(["imagegen", str(root)]) == 0 and len(api.requests) == 3


def fail_first_write(monkeypatch: pytest.MonkeyPatch, module: Any, exc: BaseException) -> None:
    """The first picture ``module`` writes (its ``write_bytes_atomic``) raises ``exc``."""
    write, failures = module.write_bytes_atomic, [exc]

    def write_or_fail(path: Path, data: bytes) -> None:
        if path.name != "probe.json" and failures:
            raise failures.pop()
        write(path, data)

    monkeypatch.setattr(module, "write_bytes_atomic", write_or_fail)


def kept_files(project: Project) -> list[Path]:
    return sorted((project.root / "assets" / "generated" / RECEIVED_DIR).glob("*.json"))


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("cause", [OSError(28, "No space left on device"), KeyboardInterrupt()])
def test_a_paid_picture_that_cannot_be_stored_is_stored_by_the_next_run(api: FakeAPI, gen_project, monkeypatch, capsys, force: bool, cause: BaseException) -> None:
    project = gen_project()
    request = scene_images(project)[0].request
    if force:
        store(request, b"old")
    argv = ["imagegen", str(project.root), *(["--force"] if force else [])]
    fail_first_write(monkeypatch, imagegen_run, cause)
    assert main(argv) == (130 if isinstance(cause, KeyboardInterrupt) else 1)
    message = capsys.readouterr().err
    (kept,) = kept_files(project)
    assert kept.name == f"{request.key}.json" and (kept.parent / ".gitignore").read_text(encoding="utf-8") == "*\n"
    if isinstance(cause, OSError):
        assert f"No space left on device\nThe paid picture is kept in {kept}: {'the command below' if force else 'the next run'} stores it without a request" in message
    if force:
        argv = printed_command(message)
    monkeypatch.delenv(API_KEY_ENV)   # not needed: nothing is paid
    assert main([*argv, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"would store {request.key}.png for pic from the kept reply, no request (paid already)" in out
    assert "dry run: 0 picture(s) to generate, estimated $0.00 (paid already); 1 paid already; 0 up to date" in out
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert f"[1/1] stored {request.key}.png for pic from the kept reply, no request" in out
    assert "done: 0 picture(s) generated (nothing charged), 1 stored from kept replies, 0 up to date" in out
    sidecar = json.loads(request.sidecar.read_text(encoding="utf-8"))
    assert Image.open(request.path).size == (24, 16) and sidecar["revised_prompt"] == "a revised prompt" and sidecar["cost_source"] == "estimate"
    assert len(api.requests) == 1 and kept_files(project) == []


def test_an_interruption_while_a_reply_is_kept_keeps_it(api: FakeAPI, gen_project, monkeypatch) -> None:
    project = gen_project()
    fail_first_write(monkeypatch, received, KeyboardInterrupt())
    with pytest.raises(Interrupted):
        run_imagegen(project, provider=provider(), out=lambda line: None)
    assert len(kept_files(project)) == 1
    run_imagegen(project, provider=provider(), out=lambda line: None)
    assert scene_images(project)[0].request.exists and len(api.requests) == 1


def test_an_interruption_stops_the_run_also_when_the_reply_cannot_be_kept(api: FakeAPI, gen_project, monkeypatch) -> None:
    project = gen_project([image_scene("a harbour", "one"), image_scene("a mill", "two")])
    write, failures = received.write_bytes_atomic, [KeyboardInterrupt(), OSError(28, "No space left on device")]

    def write_or_fail(path: Path, data: bytes) -> None:
        if path.name != "probe.json" and failures:
            raise failures.pop(0)
        write(path, data)

    monkeypatch.setattr(received, "write_bytes_atomic", write_or_fail)
    with pytest.raises(Interrupted):
        run_imagegen(project, provider=provider(), out=lambda line: None)
    assert len(api.requests) == 1


def test_a_reply_that_makes_the_picture_reader_fail_is_refused(api: FakeAPI, gen_project, monkeypatch) -> None:
    def broken(data: Any) -> None:
        raise RuntimeError("Failed to decode image")   # Pillow, for a broken AVIF

    project = gen_project()
    api.responses = [api_body(b"\0\0\0 ftypavif")]
    monkeypatch.setattr(Image, "open", broken)
    for _ in range(2):
        with pytest.raises(VidgenError, match=r"cannot be read \(RuntimeError: Failed to decode image\)\nThe reply, which may be billed, is kept in"):
            run_imagegen(project, provider=provider(), out=lambda line: None)
    run_imagegen(project, provider=provider(), force=True, out=lambda line: None)
    assert len(api.requests) == 2 and scene_images(project)[0].request.exists


def test_a_kept_raster_picture_is_not_stored_as_svg(api: FakeAPI, gen_project, monkeypatch) -> None:
    fail_first_write(monkeypatch, imagegen_run, OSError("disk"))
    with pytest.raises(VidgenError, match="is kept in"):
        run_imagegen(gen_project(), provider=provider(), out=lambda line: None)
    project = gen_project([image_scene({"prompt": PROMPT, "negative": "people", "format": "svg"})])
    with pytest.raises(VidgenError, match="format: svg needs imagegen.provider: openrouter"):
        run_imagegen(project, provider=provider(), out=lambda line: None)
    assert not scene_images(project)[0].request.exists and len(kept_files(project)) == 1


def test_a_reply_that_cannot_be_kept_is_still_stored(api: FakeAPI, gen_project, monkeypatch, caplog) -> None:
    project = gen_project()
    fail_first_write(monkeypatch, received, OSError(28, "No space left on device"))
    run_imagegen(project, provider=provider(), out=lambda line: None)
    assert scene_images(project)[0].request.exists and "cannot keep the paid reply" in caplog.text


def test_nothing_is_paid_when_a_reply_could_not_be_kept(api: FakeAPI, gen_project) -> None:
    project = gen_project()
    folder = project.root / "assets" / "generated"
    folder.mkdir(parents=True)
    (folder / RECEIVED_DIR).write_text("a file", encoding="utf-8")
    with pytest.raises(VidgenError, match="cannot write in .*; nothing was paid"):
        run_imagegen(project, provider=provider(), out=lambda line: None)
    assert api.requests == []


def test_a_kept_reply_has_no_key(api: FakeAPI, gen_project) -> None:
    project = gen_project()
    api.responses = [json.dumps({"error": f"bad key {KEY}"}).encode()]
    with pytest.raises(VidgenError, match="The reply, which may be billed, is kept in"):
        run_imagegen(project, provider=provider(), out=lambda line: None)
    (kept,) = kept_files(project)
    assert "bad key ***" in kept.read_text(encoding="utf-8")


def test_a_provider_with_only_generate_has_its_picture_kept(gen_project, monkeypatch) -> None:
    project = gen_project()
    picture = GeneratedPicture(png_bytes(), "revised", 0.02, {"tokens": 7.0})
    stub = StubProvider()
    monkeypatch.setattr(stub, "generate", lambda request: (stub.made.append(request.key), picture)[1])
    fail_first_write(monkeypatch, imagegen_run, OSError("disk"))
    with pytest.raises(VidgenError, match="The paid picture is kept in"):
        run_imagegen(project, provider=stub, out=lambda line: None)
    run_imagegen(project, provider=stub, out=lambda line: None)
    request = scene_images(project)[0].request
    sidecar = json.loads(request.sidecar.read_text(encoding="utf-8"))
    assert request.path.read_bytes() == picture.data and len(stub.made) == 1
    assert (sidecar["revised_prompt"], sidecar["cost_usd"], sidecar["usage"]["tokens"]) == ("revised", 0.02, 7.0)


def test_two_runs_at_once_are_refused(api: FakeAPI, gen_project) -> None:
    project = gen_project()
    with held_by_another_run(project.build_dir / LOCKS_DIR / "assets_generated.lock"):
        with pytest.raises(VidgenError, match=r"another run of vidgen \(process 4321\) is writing the pictures in assets/generated/"):
            run_imagegen(project, provider=provider(), out=lambda line: None)
        run_imagegen(project, dry_run=True, out=lambda line: None)
    assert api.requests == []


def test_an_interruption_after_the_last_picture_leaves_none(gen_project) -> None:
    def out(line: str) -> None:
        raise KeyboardInterrupt

    with pytest.raises(Interrupted) as stopped:
        run_imagegen(gen_project(), provider=StubProvider(), force=True, out=out)
    assert str(stopped.value) == "interrupted (all 1 picture(s) were generated)" and stopped.value.details == {"remaining": []}


def test_the_message_says_when_a_finished_picture_is_made_again(gen_project, monkeypatch) -> None:
    """Two pictures of one scene: ``--scene`` cannot name only the one that is left."""
    project = gen_project([image_scene(PROMPT), image_scene("a red door", "door")])
    images = scene_images(project)
    monkeypatch.setattr(imagegen_run, "scene_images", lambda project: [images[0], dataclasses.replace(images[1], scene_id="pic")])
    stub = StubProvider(fail_at=2)
    with pytest.raises(VidgenError, match=r"\(this pays again for 1 finished picture\(s\) of the same scenes\)"):
        run_imagegen(project, provider=stub, force=True, out=lambda line: None)


class StubProvider:
    name = "stub"

    def __init__(self, fail_at: int | None = None) -> None:
        self.made: list[str] = []
        self.fail_at = fail_at

    def check_credentials(self) -> None:
        return None

    def generate(self, request: ImageRequest) -> GeneratedPicture:
        self.made.append(request.key)
        if len(self.made) == self.fail_at:
            raise VidgenError("no credits")
        return GeneratedPicture(png_bytes((30, 20)))


def test_provider_seam_accepts_any_provider(gen_project) -> None:
    project = gen_project()
    stub = StubProvider()
    run_imagegen(project, provider=stub, out=lambda line: None)
    assert stub.made == [scene_images(project)[0].request.key]


# ----- placeholders and the image scene -------------------------------------------------------------


@pytest.mark.slow
def test_placeholder_card(gen_project) -> None:
    project = gen_project()
    request = image_request(project, GenerateImage(prompt=PROMPT, aspect="portrait"))
    theme = Theme()
    card = draw_placeholder(request, theme)
    assert card.size == (853, 1280)
    surface = tuple(int(theme.color("surface")[i : i + 2], 16) for i in (1, 3, 5))
    assert card.getpixel((2, 2)) == surface   # top edge of the gradient
    long_prompt = image_request(project, GenerateImage(prompt="word " * 400))
    assert draw_placeholder(long_prompt, theme).size == (1280, 853)
    path = placeholder_path(project, request, theme)
    assert path.parent == project.root / "build" / "imagegen" and path.is_file()
    mtime = path.stat().st_mtime_ns
    assert placeholder_path(project, request, theme) == path and path.stat().st_mtime_ns == mtime   # cached
    from vidgen.config import ThemeConfig

    assert placeholder_path(project, request, Theme(ThemeConfig(preset="light_academic"))) != path


@pytest.mark.slow
def test_generated_image_is_the_picture_once_made(gen_project) -> None:
    project = gen_project()
    gen = GenerateImage(prompt=PROMPT)
    placeholder = generated_image(project, gen, Theme())
    assert "build" in placeholder.parts
    store(image_request(project, gen))
    assert generated_image(project, gen, Theme()) == image_request(project, gen).path


@pytest.mark.slow
def test_fingerprint_follows_imagegen_and_the_picture(gen_project) -> None:
    from vidgen.render.fingerprint import scene_fingerprint

    project = gen_project()
    before = scene_fingerprint(project, "pic")
    store(scene_images(project)[0].request)
    made = scene_fingerprint(project, "pic")
    assert made != before
    styled = Project.load(project.root, variant=None)
    styled.config.imagegen.style = "photo"
    assert scene_fingerprint(styled, "pic") != made


def test_api_exports() -> None:
    from vidgen import api

    for name in ("GenerateImage", "generated_image"):
        assert name in api.__all__ and name in api.VIDGEN_NAMES and getattr(api, name).__doc__


@pytest.mark.slow
@pytest.mark.render
def test_image_scene_renders_placeholder_then_picture(gen_project, tmp_path: Path) -> None:
    from test_builtin_scenes import render_scene

    project = gen_project([image_scene({"prompt": PROMPT}, caption="Caption", ken_burns=True), image_scene("a red door", "door", fit="cover")])
    media = tmp_path / "media"
    for scene_id in ("pic", "door"):
        scene, duration, _ = render_scene(project, scene_id, media, 160, 90)
        assert duration > 0 and scene.mobjects == []
    assert len(list((project.root / "build" / "imagegen").glob("*.png"))) == 2
    store(scene_images(project)[0].request, png_bytes((60, 40), (250, 0, 0)))
    scene, _, _ = render_scene(project, "pic", media, 90, 160)
    assert scene.beat_log
