"""`vidgen.httpapi.post_with_retries` with a fake ``urlopen``: which failures of a paid request are
sent again, how often, and what the user is told when a request may have been billed; and how often
each caller sends a request that gets no answer."""

from __future__ import annotations

import http.client
import io
import logging
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from vidgen import httpapi
from vidgen.config import VoiceConfig
from vidgen.errors import VidgenError
from vidgen.imagegen import ImageRequest
from vidgen.imagegen.openai import OpenAIImageProvider
from vidgen.imagegen.openrouter import LookupFailure, OpenRouterImageProvider
from vidgen.stt.elevenlabs import ElevenLabsSTTProvider
from vidgen.studio_app import agent
from vidgen.tts.elevenlabs import ElevenLabsProvider
from vidgen.tts.openrouter import OpenRouterTTSProvider

KEY = "sk_test_SECRET_key_1234567890"
BILLED = "may have been billed: check your usage with Acme before you run this again"


class Response:
    """A successful response whose body is ``body``, or whose ``read`` raises it."""

    headers: dict[str, str] = {}

    def __init__(self, body: bytes | Exception) -> None:
        self.body = body

    def read(self) -> bytes:
        if isinstance(self.body, Exception):
            raise self.body
        return self.body

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class UnreadableBody(io.BytesIO):
    """The body of an error response that never arrives."""

    def read(self, *args: Any) -> bytes:
        raise TimeoutError("timed out")


class Service:
    """Replaces ``urlopen``: each request takes the next of ``answers`` (the last one repeats)."""

    def __init__(self) -> None:
        self.answers: list[Response | Exception] = [Response(b"ok")]
        self.sent = 0
        self.sleeps: list[float] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> Response:
        self.sent += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def post(self, *answers: Response | Exception, retries: int = 3, **options: Any) -> bytes:
        self.answers = list(answers)
        return httpapi.post_with_retries(
            "https://api.example.com/x", b"{}", headers={"Authorization": f"Bearer {KEY}"}, service="Acme", secret=KEY,
            timeout=1.0, retries=retries, backoff=1.0, max_wait=60.0, sleep=self.sleeps.append, **options,
        )

    def error(self, *answers: Response | Exception, **options: Any) -> str:
        with pytest.raises(VidgenError) as info:
            self.post(*answers, **options)
        return str(info.value)


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> Service:
    fake = Service()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr("time.sleep", fake.sleeps.append)
    for name in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(name, KEY)
    monkeypatch.delenv("VIDGEN_OPENROUTER_KEY_VIA_PROXY", raising=False)
    return fake


def http_error(code: int, body: io.BytesIO | bytes = b"busy", **headers: str) -> urllib.error.HTTPError:
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    stream = io.BytesIO(body) if isinstance(body, bytes) else body
    return urllib.error.HTTPError("https://api.example.com/x", code, "err", message, stream)


#: Failures of a request that was sent and got no answer, and how the error starts.
NO_ANSWER: dict[str, tuple[Callable[[], Response | Exception], str]] = {
    "timeout": (lambda: TimeoutError("timed out"), "Acme gave no answer (TimeoutError: timed out)"),
    "reset": (lambda: ConnectionResetError("reset"), "Acme gave no answer (ConnectionResetError: reset)"),
    "closed": (lambda: http.client.RemoteDisconnected("closed"), "Acme gave no answer (RemoteDisconnected: closed)"),
    "tls": (lambda: ssl.SSLError("broken"), "Acme gave no answer (SSLError: "),
    "body timeout": (lambda: Response(TimeoutError("timed out")), "Acme gave no answer (TimeoutError: timed out)"),
    "half a body": (lambda: Response(http.client.IncompleteRead(b"ab", 9)), "Acme gave no answer (IncompleteRead: "),
    "504": (lambda: http_error(504), "Acme returned HTTP 504: busy"),
    "524": (lambda: http_error(524), "Acme returned HTTP 524: busy"),
}


@pytest.mark.parametrize("resends", [0, 1])
@pytest.mark.parametrize("case", NO_ANSWER)
def test_unanswered_request_is_sent_again_only_resends_times(
    service: Service, caplog: pytest.LogCaptureFixture, case: str, resends: int
) -> None:
    make, start = NO_ANSWER[case]
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        message = service.error(make(), make(), resends=resends)
    assert service.sent == 1 + resends and len(service.sleeps) == resends
    times = "2 times" if resends else "once"
    assert message.startswith(start) and message.endswith(f"; the request was sent {times} and {BILLED}")
    assert len(caplog.messages) == resends
    if resends:
        assert caplog.messages[0].startswith("Acme gave no answer (")
        assert caplog.messages[0].endswith("); sending the request again: the first may be billed too")


@pytest.mark.parametrize("resends", [0, 1])
@pytest.mark.parametrize("reason", [TimeoutError("timed out"), ConnectionRefusedError("refused")], ids=["timeout", "refused"])
def test_request_never_sent_is_retried_without_billing_text(
    service: Service, caplog: pytest.LogCaptureFixture, reason: Exception, resends: int
) -> None:
    message = service.error(urllib.error.URLError(reason), resends=resends)
    assert service.sent == 4 and service.sleeps == [1.0, 2.0, 4.0] and not caplog.messages
    assert message == f"cannot reach Acme: {type(reason).__name__}: {reason}"


@pytest.mark.parametrize("resends", [0, 1])
@pytest.mark.parametrize("status", [429, 500, 502, 503, 529])
def test_failure_the_service_reports_is_retried_without_billing_text(
    service: Service, caplog: pytest.LogCaptureFixture, status: int, resends: int
) -> None:
    answers = [http_error(status) for _ in range(4)]
    message = service.error(*answers, resends=resends, transient=lambda code, _body: code == status)
    assert service.sent == 4 and not caplog.messages and message == f"Acme returned HTTP {status}: busy"


def test_an_unanswered_request_is_not_sent_again_by_default(service: Service) -> None:
    service.error(TimeoutError("timed out"))
    assert service.sent == 1


def test_a_resend_uses_up_retries(service: Service) -> None:
    message = service.error(http_error(503), TimeoutError("timed out"), retries=1, resends=5)
    assert service.sent == 2 and message.endswith(f"the request was sent 2 times and {BILLED}")


def test_resend_that_succeeds_waits_as_the_gateway_asks(service: Service, caplog: pytest.LogCaptureFixture) -> None:
    assert service.post(http_error(504, Retry_After="7"), Response(b"ok"), resends=1) == b"ok"
    assert service.sleeps == [7.0]
    assert caplog.messages == ["Acme gave no answer (HTTP 504); sending the request again: the first may be billed too"]


@pytest.mark.parametrize(
    ("then", "start", "times"),
    [
        (http_error(400, b"bad voice"), "Acme returned HTTP 400: bad voice", "2 times"),
        (urllib.error.URLError(OSError("no route")), "cannot reach Acme: OSError: no route", "once"),
        (Response(b""), "Acme returned an empty response", "2 times"),
    ],
    ids=["refused", "unreachable", "empty"],
)
def test_a_later_failure_still_says_the_first_may_be_billed(service: Service, then: Response | Exception, start: str, times: str) -> None:
    assert service.error(TimeoutError("timed out"), then, resends=1) == f"{start}; the request was sent {times} and {BILLED}"


def test_unreadable_error_body_keeps_the_status(service: Service) -> None:
    assert service.error(http_error(400, UnreadableBody())) == "Acme returned HTTP 400: (empty body)"
    assert service.sent == 1
    assert service.post(http_error(503, UnreadableBody()), Response(b"ok")) == b"ok"


@pytest.mark.parametrize("error", [ValueError(f"Invalid header value {KEY!r}"), http.client.InvalidURL(f"bad {KEY}")])
def test_request_that_cannot_be_made_has_no_billing_text(service: Service, error: Exception) -> None:
    message = service.error(error, resends=1)
    assert service.sent == 1 and message.startswith("Acme request failed: ") and "billed" not in message
    assert KEY not in message and "***" in message


def test_tls_that_cannot_be_set_up_has_no_billing_text(service: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    error = ssl.SSLError("[ASN1: NOT_ENOUGH_DATA] not enough data")   # a damaged certificate in the Windows store

    def no_context() -> ssl.SSLContext:
        raise error

    monkeypatch.setattr(ssl, "create_default_context", no_context)
    message = service.error(error, resends=1)
    assert service.sent == 1 and message.startswith("Acme request failed: SSLError: ") and "billed" not in message


@pytest.mark.parametrize(("answers", "is_not_billed"), [
    ([http_error(402)], True),
    ([urllib.error.URLError(ConnectionRefusedError("refused"))], True),
    ([ValueError("bad header")], True),
    ([http_error(429), http_error(402)], True),
    ([TimeoutError("timed out")], False),
    ([http_error(408)], False),
    ([http_error(500)], False),
    ([http_error(504)], False),
    ([Response(b"")], False),
    ([http_error(500), http_error(402)], False),
    ([TimeoutError("timed out"), http_error(402)], False),
], ids=["402", "unreachable", "not made", "429 then 402", "timeout", "408", "500", "504", "empty", "500 then 402", "timeout then 402"])
def test_only_a_request_refused_or_never_sent_is_not_billed(service: Service, answers: list[Response | Exception], is_not_billed: bool) -> None:
    with pytest.raises(VidgenError) as info:
        service.post(*answers, resends=1)
    assert isinstance(info.value, httpapi.NotBilled) is is_not_billed


def test_key_is_scrubbed_from_the_warning_and_the_error(service: Service, caplog: pytest.LogCaptureFixture) -> None:
    message = service.error(ConnectionResetError(f"reset {KEY}"), resends=1)
    assert "reset ***" in message and "reset ***" in caplog.text and KEY not in message + caplog.text


# ----- the callers --------------------------------------------------------------------------------


def picture(provider: str, model: str) -> ImageRequest:
    return ImageRequest(
        provider=provider, model=model, size="1024x1024", quality=None, seed=None, prompt="A cat.", negative="", style="",
        text="A cat.", key="k", path=Path("cat.png"), sidecar=Path("cat.json"),
    )


def test_openai_picture_without_an_answer_is_requested_once(service: Service) -> None:
    service.answers = [TimeoutError("timed out")]
    with pytest.raises(VidgenError, match="OpenAI gave no answer .* sent once and may have been billed: check your usage with OpenAI"):
        OpenAIImageProvider().generate(picture("openai", "gpt-image-1"))
    assert service.sent == 1


def test_openrouter_picture_without_an_answer_is_requested_once(service: Service) -> None:
    service.answers = [TimeoutError("timed out")]
    provider = OpenRouterImageProvider(fetch=lambda *args, **kwargs: LookupFailure("offline"))
    with pytest.raises(VidgenError, match="OpenRouter gave no answer .* sent once and may have been billed"):
        provider.generate(picture("openrouter", "a/one"))
    assert service.sent == 1


def test_openrouter_data_policy_refusal_is_not_billed(service: Service) -> None:
    service.answers = [http_error(404, b"No endpoints found matching your data policy")]
    provider = OpenRouterImageProvider(fetch=lambda *args, **kwargs: LookupFailure("offline"), zdr=lambda **kwargs: None)
    with pytest.raises(httpapi.NotBilled, match="ZDR"):
        provider.generate(picture("openrouter", "a/one"))


def _transcribe(folder: Path) -> object:
    mp3 = folder / "beat.mp3"
    mp3.write_bytes(b"ID3")
    return ElevenLabsSTTProvider("scribe_v1", "en").transcribe(mp3)


@pytest.mark.parametrize(
    "call",
    [
        lambda folder: ElevenLabsProvider(VoiceConfig()).synthesize("Hello."),
        lambda folder: OpenRouterTTSProvider(VoiceConfig(provider="openrouter", model="a/one", voice="v")).synthesize("Hello."),
        _transcribe,
        lambda folder: agent.ask_openrouter("Hello.", "a/one"),
    ],
    ids=["elevenlabs speech", "openrouter speech", "transcript", "studio agent"],
)
def test_other_paid_requests_without_an_answer_are_sent_twice_with_a_warning(
    service: Service, caplog: pytest.LogCaptureFixture, tmp_path: Path, call: Callable[[Path], object]
) -> None:
    service.answers = [TimeoutError("timed out")]
    with pytest.raises(VidgenError, match="sent 2 times and may have been billed"):
        call(tmp_path)
    assert service.sent == 2 and len(caplog.messages) == 1 and "sending the request again" in caplog.text
