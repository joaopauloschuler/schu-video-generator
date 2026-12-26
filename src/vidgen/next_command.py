"""The ``vidgen`` commands a message names: what goes on after a run which stopped part-way, or makes a missing file."""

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
    config_file = config_file.resolve()
    if _finds(Path.cwd().resolve(), config_file):
        return []
    return [_from_here(config_file.parent if _finds(config_file.parent, config_file) else config_file)]


def _from_here(path: Path) -> str:
    """The absolute ``path``, relative to the current folder when it is in it."""
    here = Path.cwd().resolve()
    return str(path.relative_to(here) if path.is_relative_to(here) else path)


def _command_line(words: Sequence[str]) -> str:
    """``words`` as one line, quoted for this system's shell."""
    return subprocess.list2cmdline(words) if os.name == "nt" else shlex.join(words)


def tts_command(
    config_file: Path, *, force: bool, variant: str | None = None, beat_ids: Sequence[str] = (), voices: Sequence[str] = (), dry_run: bool = False,
    all_languages: bool = False,
) -> str:
    """The ``vidgen tts`` command with these options, quoted for this system's shell, to paste in
    the current folder."""
    words = ["vidgen", "tts", *_project_words(config_file)]
    words += [flag for flag, given in (("--dry-run", dry_run), ("--force", force), ("--all-languages", all_languages)) if given]
    if variant is not None:
        words += ["--variant", variant]
    for option, values in (("--beat", beat_ids), ("--voice", voices)):
        for value in values:
            words += [option, value]
    return _command_line(words)


def translate_template_command(config_file: Path, *, variant: str | None = None) -> str:
    """The ``vidgen translate-template`` command, quoted for this system's shell, to paste in the current folder."""
    return _command_line(["vidgen", "translate-template", *_project_words(config_file), *(["--variant", variant] if variant is not None else [])])


def import_command(config_file: Path, path: Path, *, variant: str | None = None) -> str:
    """The ``vidgen narration import`` command for the recording or folder ``path``, quoted for this
    system's shell, to paste in the current folder."""
    words = ["vidgen", "narration", "import", _from_here(path), *_project_words(config_file)]
    if variant is not None:
        words += ["--variant", variant]
    return _command_line(words)


def imagegen_command(config_file: Path, *, force: bool, variant: str | None = None, scene_ids: Sequence[str] = ()) -> str:
    """The ``vidgen imagegen`` command with these options, quoted for this system's shell, to paste in the current folder."""
    words = ["vidgen", "imagegen", *_project_words(config_file)]
    if force:
        words.append("--force")
    if variant is not None:
        words += ["--variant", variant]
    for scene_id in scene_ids:
        words += ["--scene", scene_id]
    return _command_line(words)


def render_command(
    config_file: Path, *, variant: str | None = None, preview: bool = False, draft: bool = False, output_dir: Path | None = None,
    force: bool = False, scene_ids: Sequence[str] = (), max_scenes: int | None = None, no_audio: bool = False, keep_going: bool = False,
    jobs: int = 1, frames: int = 0, guide_passes: Sequence[str] = (), intermediate: str | None = None, clean_intermediates: bool = False,
    only: Sequence[str] = (),
) -> str:
    """The ``vidgen render`` command with these options (``frames``: stills per beat), quoted for
    this system's shell, to paste in the current folder."""
    words = ["vidgen", "render", *_project_words(config_file)]
    flags = {
        "--draft": draft, "--preview": preview and not draft, "--no-audio": no_audio, "--keep-going": keep_going,
        "--frames": frames == 1, "--clean-intermediates": clean_intermediates, "--force": force,
    }
    words += [flag for flag, given in flags.items() if given]
    values = {
        "--variant": variant, "--output-dir": output_dir, "--jobs": jobs if jobs != 1 else None, "--frames-per-beat": frames if frames > 1 else None,
        "--guide-passes": ",".join(guide_passes) or None, "--intermediate": intermediate,
    }
    for option, value in [*values.items(), *(("--scene", scene_id) for scene_id in scene_ids), *(("--only", scene_id) for scene_id in only), ("--max-scenes", max_scenes)]:
        if value is not None:
            words += [option, str(value)]
    return _command_line(words)


def thumbnail_command(config_file: Path, *, variant: str | None = None, output_dir: Path | None = None) -> str:
    """The ``vidgen thumbnail`` command with these options, quoted for this system's shell, to paste in the current folder."""
    words = ["vidgen", "thumbnail", *_project_words(config_file)]
    for option, value in (("--variant", variant), ("--output-dir", output_dir)):
        if value is not None:
            words += [option, str(value)]
    return _command_line(words)


def _translated_file_words(command: str, config_file: Path, variant: str, preview: bool, output_dir: Path | None) -> list[str]:
    words = ["vidgen", command, *_project_words(config_file), "--variant", variant, *(["--preview"] if preview else [])]
    return words if output_dir is None else [*words, "--output-dir", str(output_dir)]


def subtitles_command(config_file: Path, *, variant: str, preview: bool = False, output_dir: Path | None = None) -> str:
    """The ``vidgen subtitles`` command with these options, quoted for this system's shell, to paste in the current folder."""
    return _command_line(_translated_file_words("subtitles", config_file, variant, preview, output_dir))


def dub_track_command(
    config_file: Path, *, variant: str, preview: bool = False, output_dir: Path | None = None, max_speed: float = 1.2, audio_format: str = "m4a"
) -> str:
    """The ``vidgen dub-track`` command with these options, quoted for this system's shell, to paste in the current folder."""
    words = _translated_file_words("dub-track", config_file, variant, preview, output_dir)
    if max_speed != 1.2:
        words += ["--max-speed", f"{max_speed:.12g}"]
    if audio_format != "m4a":
        words += ["--format", audio_format]
    return _command_line(words)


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
