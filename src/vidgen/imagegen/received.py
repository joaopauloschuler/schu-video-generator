"""Paid picture replies kept on disk until their picture is stored.

:func:`request_reply` writes a provider's reply to ``.received/<key>.json`` in the picture folder
before anything reads it. A later run finds it (:func:`find_kept`) and stores its picture without a
request; :meth:`Reply.discard` deletes the file once the picture and its sidecar are written.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from vidgen.errors import VidgenError
from vidgen.fileio import git_ignored_folder, remove_file, write_bytes_atomic
from vidgen.imagegen import GeneratedPicture, ImageProvider, ImageRequest

log = logging.getLogger("vidgen.imagegen")

#: The folder of kept replies, in the folder their pictures go to.
RECEIVED_DIR = ".received"
#: Bytes :func:`check_can_keep` writes: about a large reply, so that a full disk is noticed.
PROBE_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class Reply:
    """A paid reply kept at ``path``: the US dollars it reports and its ``picture``, or in
    ``refusal`` why it has none that can be stored."""

    path: Path
    cost: float | None
    picture: GeneratedPicture | None
    refusal: str = ""

    def refused_text(self, force: bool = False) -> str:
        """The refusal, where the reply is kept and how to get another one (``force``: the error
        ends with a command that pays for it)."""
        paid = f"The paid reply (${self.cost:.3f} reported)" if self.cost is not None else "The reply, which may be billed,"
        if not self.path.is_file():
            return f"{self.refusal}\n{paid} could not be kept"
        then = "the command below pays for a new one" if force else "this picture is not paid for again until you delete that file"
        return f"{self.refusal}\n{paid} is kept in {self.path}: {then}"

    def not_stored_text(self, cause: Exception, force: bool = False) -> str:
        """The error of a picture that ``cause`` kept from being stored, and what stores it."""
        if not self.path.is_file():
            return f"{cause}\nThe paid picture could not be kept"
        return f"{cause}\nThe paid picture is kept in {self.path}: {'the command below' if force else 'the next run'} stores it without a request"

    def discard(self) -> None:
        """Delete the kept file: its picture is stored."""
        try:
            remove_file(self.path)
        except (VidgenError, OSError) as exc:
            log.warning("the picture is stored, but its kept reply was not deleted (delete it yourself, or a later request uses it again): %s", exc)


def kept_path(request: ImageRequest, key: str | None = None) -> Path:
    """Where the reply to ``request`` (or to the one with ``key``) is kept."""
    return request.path.parent / RECEIVED_DIR / f"{key or request.key}.json"


def check_can_keep(request: ImageRequest) -> None:
    """Fail before the first paid request if its reply could not be kept."""
    probe = kept_path(request, "probe")
    try:
        git_ignored_folder(request.path.parent, RECEIVED_DIR)
        write_bytes_atomic(probe, bytes(PROBE_BYTES))
        remove_file(probe)
    except (VidgenError, OSError) as exc:
        raise VidgenError(f"cannot write in {probe.parent}: {exc}; nothing was paid") from None


def request_reply(provider: ImageProvider, request: ImageRequest) -> Reply:
    """Pay for the picture of ``request`` and keep the reply. Raises :class:`VidgenError` when no
    reply came."""
    path = kept_path(request)
    ask = getattr(provider, "request_picture", None)
    if ask is None:
        picture = provider.generate(request)
        _keep(path, _as_reply(picture))
        return Reply(path, picture.cost, picture)
    body = ask(request)
    _keep(path, body)
    return _read(provider, request, path, body)


def find_kept(provider: ImageProvider, request: ImageRequest, other_format_key: str | None = None, force: bool = False) -> Reply | None:
    """The kept reply that serves ``request``: its own, or the one received in the other format when
    that has the picture. ``force``: none that was refused."""
    own = _find(provider, request, request.key)
    if own is not None and own.picture is not None:
        return own
    other = _find(provider, request, other_format_key) if other_format_key else None
    if other is not None and other.picture is not None:
        return other
    return None if force else own


def _find(provider: ImageProvider, request: ImageRequest, key: str) -> Reply | None:
    path = kept_path(request, key)
    try:
        body = path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:   # taken as missing, the picture would be paid for again
        raise VidgenError(f"cannot read the paid reply {path} ({exc.strerror or exc}); close any program that has it open and try again") from None
    return _read(provider, request, path, body)


def _keep(path: Path, body: bytes) -> None:
    try:
        write_bytes_atomic(path, body)
    except KeyboardInterrupt:   # the reply is paid for: keep it before stopping
        _keep(path, body)
        raise
    except (VidgenError, OSError) as exc:   # the picture may still be stored
        log.warning("cannot keep the paid reply as %s: %s", path, exc)


def _read(provider: ImageProvider, request: ImageRequest, path: Path, body: bytes) -> Reply:
    parse = getattr(provider, "parse", None) or _parse_as_reply
    try:
        return Reply(path, _reported_cost(body), parse(body, request))
    except Exception as exc:  # noqa: BLE001 - also what Pillow or the XML reader raises for a broken picture
        refusal = str(exc) if isinstance(exc, VidgenError) else f"the reply cannot be read ({type(exc).__name__}: {exc})"
        return Reply(path, _reported_cost(body), None, refusal)


def _reported_cost(body: bytes) -> float | None:
    """``usage.cost`` of a reply, also of one without a picture."""
    try:
        cost = json.loads(body)["usage"]["cost"]
        return float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        return None


def _as_reply(picture: GeneratedPicture) -> bytes:
    """``picture`` of a provider without ``request_picture``, in the form of an OpenRouter reply."""
    usage = dict(picture.usage or {}) | ({"cost": picture.cost} if picture.cost is not None else {})
    item = {"b64_json": base64.b64encode(picture.data).decode("ascii"), "revised_prompt": picture.revised_prompt}
    return json.dumps({"data": [item], "usage": usage}).encode("utf-8")


def _parse_as_reply(body: bytes, request: ImageRequest) -> GeneratedPicture:
    """The picture :func:`_as_reply` wrote."""
    from vidgen.imagegen.openrouter import decode_response

    raw = decode_response(body)
    return GeneratedPicture(raw.data, raw.revised_prompt, raw.cost, raw.usage)
