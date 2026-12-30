"""Error types raised by vidgen."""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from vidgen import DIST_NAME

#: What to do when a package of vidgen's own dependencies is absent or has the wrong version.
REINSTALL = f"reinstall {DIST_NAME} with pip in this Python environment (pip install . from its folder)"


def incomplete_install(package: str) -> str:
    """The message for a missing ``package``: a plain install brings it, so vidgen is what to reinstall."""
    return f"this installation of {DIST_NAME} is incomplete ({package} is missing): {REINSTALL}"


def did_you_mean(word: str, options: Sequence[str]) -> str:
    """``"; did you mean 'x'?"`` for the closest of ``options``, else ``""``: for the message of an error."""
    close = difflib.get_close_matches(word, list(options), n=1, cutoff=0.6)
    if not close:
        lower = {o.lower(): o for o in options}
        close = [lower[c] for c in difflib.get_close_matches(word.lower(), list(lower), n=1, cutoff=0.6)]
    return f"; did you mean '{close[0]}'?" if close else ""


@dataclass(frozen=True)
class Problem:
    """One problem found in a project, tied to a config location when possible.

    ``location`` is a config path such as ``scenes[2].params.title`` (``""`` when the problem
    is not about one config value, e.g. an extension that fails to import); ``variant`` names
    the variant whose (merged) config has the problem, ``None`` for the base config; ``file`` is
    the ``include:`` file the value is written in (relative to the project),
    ``None`` for the project's own config file. ``line`` (from 1) is where it is written in
    ``line_file`` (the file's name as shown), ``scene`` the id of its scene
    (:class:`vidgen.config_lines.ConfigLines` finds them). ``merged_location`` is the location in the merged
    config when ``location`` names another place. ``str(problem)`` is the line ``vidgen validate`` prints.
    """

    location: str
    message: str
    variant: str | None = None
    file: str | None = None
    # Not compared: the same problem of the base config and of a variant is one problem.
    line: int | None = field(default=None, compare=False)
    scene: str | None = field(default=None, compare=False)
    line_file: str | None = field(default=None, compare=False)
    merged_location: str | None = field(default=None, compare=False)

    def __str__(self) -> str:
        where = f"{self.location} (in {self.file})" if self.file and self.line is None else self.location
        text = f"{where}: {self.message}" if where else self.message
        place = [f"{self.line_file}:{self.line}"] if self.line is not None else []
        place += [f"(scene {self.scene})"] if self.scene is not None else []
        text = f"{' '.join(place)}  {text}" if place else text
        return text if self.variant is None else f"[variant {self.variant}] {text}"

    def in_variant(self, variant: str | None) -> Problem:
        """This problem attributed to ``variant``."""
        return replace(self, variant=variant)

    def to_json(self) -> dict[str, Any]:
        """``{"location", "message", "variant", "file", "line", "scene"}`` (all but ``message`` may be ``null``)."""
        return {"location": self.location or None, "message": self.message, "variant": self.variant, "file": self.file,
                "line": self.line, "scene": self.scene}


class VidgenError(Exception):
    """An error the user can cause and fix (bad config, missing file, unknown name, ...).

    The CLI prints these as ``error: <message>`` without a traceback. Optional structured data
    for ``--json`` output: ``problems`` (config problems with their locations) and ``details``
    (a JSON-serialisable mapping, e.g. the scenes that failed to render).
    """

    def __init__(
        self,
        message: str,
        *,
        problems: Iterable[Problem] = (),
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.problems: list[Problem] = list(problems)
        self.details: dict[str, Any] = dict(details or {})


class UnknownVariantError(VidgenError):
    """A variant was asked for that the config does not define."""


class EmptyTextError(VidgenError):
    """A text to lay out has no characters to draw."""


class Interrupted(VidgenError):
    """The user stopped the command with Ctrl+C; the CLI exits with code 130."""

    def __init__(self, message: str = "interrupted", **data: Any) -> None:
        super().__init__(message, **data)
