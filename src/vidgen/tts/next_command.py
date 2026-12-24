"""The ``vidgen tts`` commands that finish a run which failed part-way."""

from __future__ import annotations

import os
import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

from vidgen.errors import VidgenError
from vidgen.project import find_config_file


def _finds(path: Path, config_file: Path) -> bool:
    try:
        return find_config_file(path).resolve() == config_file
    except VidgenError:
        return False


def _project_words(config_file: Path) -> list[str]:
    """The project argument that finds ``config_file`` from the current folder: none in its own
    folder, else the folder, or the file when the folder alone does not find it."""
    config_file, here = config_file.resolve(), Path.cwd().resolve()
    if _finds(here, config_file):
        return []
    path = config_file.parent if _finds(config_file.parent, config_file) else config_file
    return [str(path.relative_to(here) if path.is_relative_to(here) else path)]


def tts_command(
    config_file: Path, *, force: bool, variant: str | None = None, beat_ids: Sequence[str] = (), voices: Sequence[str] = ()
) -> str:
    """The ``vidgen tts`` command with these options, quoted for this system's shell, to paste in
    the current folder."""
    words = ["vidgen", "tts", *_project_words(config_file)]
    if force:
        words.append("--force")
    if variant is not None:
        words += ["--variant", variant]
    for option, values in (("--beat", beat_ids), ("--voice", voices)):
        for value in values:
            words += [option, value]
    return subprocess.list2cmdline(words) if os.name == "nt" else shlex.join(words)


def commands_after_failed_force(config_file: Path, variant: str | None, remaining: Sequence[str], speech_kept: bool) -> list[str]:
    """The commands for the beats ``remaining`` of a failed ``--force`` run, the failed one first.
    ``speech_kept``: its new speech is stored, and only a run without ``--force`` uses that."""
    failed, rest = list(remaining[:1]), list(remaining)
    commands = []
    if speech_kept:
        commands.append(tts_command(config_file, force=False, variant=variant, beat_ids=failed))
        rest = rest[1:]
    if rest:
        commands.append(tts_command(config_file, force=True, variant=variant, beat_ids=rest))
    return commands


def go_on_text(commands: Sequence[str]) -> str:
    """``go on with: <command>``; several commands get a line each."""
    return f"go on with: {commands[0]}" if len(commands) == 1 else "\n  ".join(["go on with:", *commands])
