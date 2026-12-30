"""POST requests to a paid web API with retries and scrubbed errors, and plain GETs (standard
library only).

Shared by the ElevenLabs text-to-speech / speech-to-text providers and the image-generation
providers (OpenAI, OpenRouter). The API key is passed in by the caller (read from an environment variable at the
moment of the request); it goes only into the request headers and is removed from every error
message.
"""

from __future__ import annotations

import http.client
import logging
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from email.message import Message

from vidgen.errors import VidgenError

log = logging.getLogger("vidgen.httpapi")

#: HTTP statuses retried by default (rate limit, server errors).
TRANSIENT_STATUS = frozenset({429, 500, 502, 503})
#: HTTP statuses of a gateway that gave up waiting: the service may still finish (and bill) the request.
NO_ANSWER_STATUS = frozenset({504, 524})
#: Characters of an error response's body quoted in the error message.
MAX_BODY_IN_ERROR = 500


class NotBilled(VidgenError):
    """A failed request that cost nothing: every attempt was refused by the service or never sent."""


class NotFound(VidgenError):
    """The service answered HTTP 404 to :func:`stream_get`."""


def scrub(text: str, secret: str) -> str:
    """``text`` with ``secret`` replaced by ``***`` (defensive: it should never be there), also
    as Python escapes it in a ``repr`` (http.client quotes a rejected header value that way)."""
    if not secret:
        return text
    forms = {secret, repr(secret)[1:-1], repr(secret.encode("utf-8", "backslashreplace"))[2:-1]}
    for form in sorted(forms, key=len, reverse=True):
        text = text.replace(form, "***")
    return text


def scrub_reply(body: bytes, secret: str) -> bytes:
    """A reply about to be written to a file, with ``secret`` replaced by ``***`` (a value too short
    to be a key stays: it could be part of a picture's base64 text)."""
    return body.replace(secret.encode("utf-8"), b"***") if len(secret) >= 8 else body


def retry_after(headers: Message | None) -> float | None:
    """The ``Retry-After`` header in seconds, or ``None`` (missing or not a number)."""
    value = headers.get("Retry-After") if headers is not None else None
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


def post_with_retries(
    url: str,
    data: bytes,
    *,
    headers: Mapping[str, str],
    service: str,
    secret: str,
    timeout: float,
    retries: int,
    resends: int = 0,
    backoff: float,
    max_wait: float,
    sleep: Callable[[float], None],
    transient: Callable[[int, str], bool] | None = None,
    response_headers: dict[str, str] | None = None,
) -> bytes:
    """POST ``data`` to ``url`` with ``headers``; the response body.

    Retried up to ``retries`` times, waiting ``backoff * 2**attempt`` seconds or the server's
    ``Retry-After``, at most ``max_wait``: a request that was never fully sent (a timeout or
    dropped connection before that) and one the service says failed (by default HTTP 429 / 5xx;
    ``transient(status, body)`` decides instead when given). A request that was sent and got no
    answer (a timeout, a dropped connection, :data:`NO_ANSWER_STATUS`) may be billed: it is sent
    again at most ``resends`` times, within ``retries``, with a logged warning.

    Every failure becomes a :class:`VidgenError` naming ``service`` without ``secret`` in it,
    which says so when a request may have been billed. It is :class:`NotBilled` only when each
    attempt was refused (HTTP 4xx, but not 408) or never fully sent: after a server error the
    service may have done the work. A ``response_headers`` dict receives the successful response's
    headers (names lower case).
    """
    is_transient = transient if transient is not None else (lambda status, body: status in TRANSIENT_STATUS)
    attempt = sent = unanswered = 0
    maybe_billed = False

    def failure(message: str) -> VidgenError:
        if unanswered:
            times = "once" if sent == 1 else f"{sent} times"
            message += (
                f"; the request was sent {times} and may have been billed: check your usage with {service} before you run this again"
            )
        return VidgenError(message) if maybe_billed else NotBilled(message)

    while True:
        wait: float | None = None
        no_answer: str | None = None
        sent += 1
        try:
            return _request(url, data, headers, timeout, service, response_headers)
        except urllib.error.HTTPError as exc:
            body = scrub(_error_body(exc), secret)
            again = is_transient(exc.code, body)
            wait = retry_after(exc.headers)
            maybe_billed = maybe_billed or exc.code == 408 or not 400 <= exc.code < 500
            if exc.code in NO_ANSWER_STATUS:
                no_answer = f"HTTP {exc.code}"
            if len(body) > MAX_BODY_IN_ERROR:
                body = body[:MAX_BODY_IN_ERROR] + "..."
            message = f"{service} returned HTTP {exc.code}: {body.strip() or '(empty body)'}"
        except urllib.error.URLError as exc:  # urllib wraps only what fails before the request is fully sent
            sent -= 1
            reason = exc.reason
            again = isinstance(reason, (TimeoutError, ConnectionError))
            what = f"{type(reason).__name__}: {reason}" if isinstance(reason, BaseException) else str(reason)
            message = f"cannot reach {service}: {scrub(what, secret)}"
        except VidgenError as exc:  # an empty HTTP 200
            maybe_billed = True
            raise failure(str(exc)) from None
        except Exception as exc:
            what = f"{type(exc).__name__}: {scrub(str(exc), secret)}"
            if _never_started(exc):
                raise failure(f"{service} request failed: {what}") from None
            maybe_billed = True
            no_answer = what
            message = f"{service} gave no answer ({what})"
        if no_answer is not None:
            unanswered += 1
            again = unanswered <= resends
        if not again or attempt >= retries:
            raise failure(message) from None
        if no_answer is not None:
            log.warning("%s gave no answer (%s); sending the request again: the first may be billed too", service, no_answer)
        delay = wait if wait is not None else backoff * 2**attempt
        sleep(min(delay, max_wait))
        attempt += 1


def _never_started(exc: Exception) -> bool:
    """Whether ``exc``, which urllib did not wrap, came before any connection: http.client rejects a
    malformed header value or URL, or this computer cannot set up TLS (a damaged certificate in the
    Windows store, an unusable ``SSLKEYLOGFILE``), which fails the same way when tried again here."""
    if isinstance(exc, http.client.InvalidURL) or not isinstance(exc, (OSError, http.client.HTTPException)):
        return True
    try:
        ssl.create_default_context()
    except OSError:
        return True
    return False


def _error_body(exc: urllib.error.HTTPError) -> str:
    """The body of an HTTP error response, empty when it cannot be read (the status still counts)."""
    try:
        return exc.read().decode("utf-8", errors="replace")
    except (OSError, http.client.HTTPException):
        return ""


def get(url: str, *, headers: Mapping[str, str], service: str, timeout: float, secret: str = "") -> bytes:
    """GET ``url`` once (no retries: for free lookups that may fail, such as a public price
    list, or a key-authenticated record such as a generation's cost: pass the key as
    ``secret``). Raises ``urllib.error.HTTPError`` for an HTTP error status (the caller decides
    what a 404 means) and :class:`VidgenError` without ``secret`` in it when ``service`` cannot
    be reached."""
    request = urllib.request.Request(url, method="GET", headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError:
        raise
    except (TimeoutError, ConnectionError, urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        what = f"{type(reason).__name__}: {reason}" if isinstance(reason, BaseException) else str(reason)
        raise VidgenError(f"cannot reach {service}: {scrub(what, secret)}") from None


def stream_get(
    url: str, write: Callable[[bytes], None], *, service: str, timeout: float, max_bytes: int | None = None, chunk_bytes: int = 1 << 20
) -> int:
    """GET ``url`` once and pass its body to ``write`` chunk by chunk (for large files); the
    number of bytes read. Stops after more than ``max_bytes``. Every failure, an HTTP error
    status included, becomes a :class:`VidgenError` naming ``service`` (:class:`NotFound` for a 404)."""
    request = urllib.request.Request(url, method="GET")
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            while chunk := response.read(chunk_bytes):
                total += len(chunk)
                try:
                    write(chunk)
                except OSError as exc:  # the disk, not the network
                    raise VidgenError(f"cannot save the download from {service}: {exc}") from None
                if max_bytes is not None and total > max_bytes:
                    break
    except urllib.error.HTTPError as exc:
        error = NotFound if exc.code == 404 else VidgenError
        raise error(f"{service} returned HTTP {exc.code} for {url}") from None
    except (TimeoutError, ConnectionError, urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        what = f"{type(reason).__name__}: {reason}" if isinstance(reason, BaseException) else str(reason)
        raise VidgenError(f"cannot reach {service}: {what}") from None
    return total


def _request(
    url: str, data: bytes, headers: Mapping[str, str], timeout: float, service: str, got: dict[str, str] | None = None
) -> bytes:
    request = urllib.request.Request(url, data=data, method="POST", headers=dict(headers))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        received = getattr(response, "headers", None)
        if got is not None and received is not None:
            got.update({str(k).lower(): str(v) for k, v in received.items()})
    if not body:
        raise VidgenError(f"{service} returned an empty response")
    return body
