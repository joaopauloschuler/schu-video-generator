"""Tell a provider's reply without audio (an error page sent with HTTP 200) from speech."""

from __future__ import annotations

from vidgen.errors import VidgenError
from vidgen.httpapi import scrub

#: Characters of a reply without audio quoted in the error message.
QUOTED_CHARACTERS = 200


def is_markup(data: bytes) -> bool:
    """Whether ``data`` is JSON or HTML text. PCM can start with the same byte, but speech has
    small negative samples, whose high byte (0xFF) UTF-8 never has."""
    if data.lstrip()[:1] not in (b"{", b"<"):
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def media_type(content_type: str | None) -> str:
    """The ``Content-Type`` header in lower case without its parameters (empty: no header)."""
    return (content_type or "").partition(";")[0].strip().lower()


def no_audio_error(data: bytes, content_type: str | None, service: str, secret: str) -> VidgenError:
    """The error for the reply ``data`` of ``service`` that holds no audio, quoted without ``secret``."""
    quoted = scrub(data.decode("utf-8", errors="replace").strip(), secret)[:QUOTED_CHARACTERS]
    return VidgenError(f"{service} returned no audio ({media_type(content_type) or 'no content type'}): {quoted}")


def refuse_non_audio(data: bytes, content_type: str | None, service: str, secret: str) -> None:
    """Raise :func:`no_audio_error` when ``data`` is JSON or HTML, or declared as text or JSON.
    Audio of any format passes: its own header is not checked."""
    kind = media_type(content_type)
    if is_markup(data) or kind.startswith("text/") or kind.endswith(("/json", "+json")):
        raise no_audio_error(data, content_type, service, secret)
