"""No command replaces a file the config names, such as the recording a ``video_clip`` shows.

A project whose output folder also holds its sources (``output_dir: .``) may give its video the
name of one of them. ``vidgen validate`` reports that (:func:`overwrite_problems` of
:func:`possible_outputs`); every command that writes deliverables refuses it before any work
(:func:`refuse_overwriting_sources`), also with ``--force`` and ``--output-dir``. An option that names
one file (``--output``) replaces no file of the project, nor its film (:func:`refuse_replacing_used_file`).
"""

from __future__ import annotations

import copy
import os
from collections.abc import Iterable, Iterator, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from vidgen.errors import Problem, VidgenError
from vidgen.imagegen import GENERATED_DIR
from vidgen.includes import project_relative
from vidgen.project import ConfigString, Project, config_strings, deep_merge, read_config_source
from vidgen.variables import Variables
from vidgen.videogen import CLIPS_DIR
from vidgen.videogen.frames import FRAMES_DIR
from vidgen.videogen.sheets import SHEETS_DIR
from vidgen.videogen.takes import TAKES_DIR

#: Config keys whose strings are no files this render reads: a variant may show the base film.
_NOT_SOURCES = ("title", "output", "output_dir", "variants")

#: Folders whose files the project finds by beat, shot or key, so no string of the config names them -> what they hold.
_KEPT_FOLDERS = {
    Path("audio"): "narration", TAKES_DIR: "generated clips", CLIPS_DIR: "generated clips", GENERATED_DIR: "generated pictures",
    SHEETS_DIR: "generated pictures", FRAMES_DIR: "generated pictures",
}

#: Those where authors also put pictures of their own: only a picture with its sidecar beside it counts.
_SHARED_FOLDERS = (SHEETS_DIR, FRAMES_DIR)


def _free_form_strings(data: Mapping[str, Any]) -> Iterator[ConfigString]:
    """The strings of ``data`` whose keys only an extension or a web page knows: the params of
    its scenes and the options of an extension's overlays."""
    from vidgen import extensions, registry
    from vidgen.web.entry import is_web_type

    extensions.load_builtins()

    def is_free_overlay(kind: Any) -> bool:
        entry = registry.find_overlay(str(kind))
        return entry is None or not entry.builtin

    overlays = {}   # the types of the video's overlays, by the id a scene's overlays: names them with
    for k, overlay in enumerate(data.get("overlays") or []):
        overlays[overlay.get("id") or overlay["type"]] = overlay["type"]
        if is_free_overlay(overlay["type"]):
            yield from config_strings(overlay, f"overlays[{k}]")
    for k, scene in enumerate(data["scenes"]):
        entry = registry.find(scene["type"])
        if entry is None or not entry.builtin or is_web_type(scene["type"]):
            yield from config_strings(scene.get("params"), f"scenes[{k}].params")
        if isinstance(scene.get("overlays"), Mapping):
            for name, options in scene["overlays"].items():
                if isinstance(options, Mapping) and is_free_overlay(options.get("type") or overlays.get(name, name)):
                    yield from config_strings(options, f"scenes[{k}].overlays.{name}")


def config_files(project: Project) -> Iterator[tuple[Path, str]]:
    """Every existing file the config (with its variant) names, with the config location that names it.

    A string of a built-in scene or setting counts only under a key that takes a file, so a text
    on screen may say ``output/film.mp4``."""
    data = {key: value for key, value in project.source_data.items() if key not in _NOT_SOURCES}
    strings = [text for text in config_strings(data) if text.names_file]
    for text in [*strings, *_free_form_strings(data)]:
        path = project.named_file(text.value)
        if path is not None:
            yield path, text.location
    yield from project.data_files.items()


def named_files(project: Project) -> dict[Path, str]:
    """The files of :func:`config_files` -> the first config location of each."""
    files: dict[Path, str] = {}
    for path, location in config_files(project):
        files.setdefault(path, location)
    return files


def thumbnail_outputs(project: Project, preview: bool) -> list[Path]:
    """The files ``vidgen thumbnail`` writes, or removes (an old JPEG)."""
    return [project.thumbnail_path(preview), project.thumbnail_path(preview, ".jpg")]


def video_outputs(project: Project, preview: bool) -> list[Path]:
    """The files a video render writes, or removes (an old chapter list or thumbnail)."""
    thumbnail = project.config.thumbnail
    return [
        project.output_path(preview), project.srt_path(preview), project.chapters_path(preview),
        *(thumbnail_outputs(project, preview) if thumbnail is not None and thumbnail.auto else []),
    ]


def audio_outputs(project: Project, preview: bool) -> list[Path]:
    """The files an audio-only render writes."""
    from vidgen.delivery import split_outputs
    from vidgen.transcripts import transcript_paths

    settings = project.config.audio_output
    if settings.split == "chapters":
        return split_outputs(project, preview)
    transcripts = transcript_paths(project, preview)
    return [project.audio_path(preview), *(transcripts[kind] for kind in settings.transcript_kinds)]


def possible_outputs(project: Project) -> list[Path]:
    """What the project's final, preview and draft renders write, its animatic and its upload texts."""
    draft = copy.copy(project)
    draft.draft = True
    renders = ((project, False), (project, True), (draft, False))
    if project.config.audio_only:
        return [path for render, preview in renders for path in audio_outputs(render, preview)]
    return [*(path for render, preview in renders for path in video_outputs(render, preview)), project.animatic_path(), project.publish_path()]


def overwrite_problems(project: Project, outputs: Iterable[Path]) -> list[Problem]:
    """One problem, at the location that names the file, for each of ``outputs`` that is a file the config names;
    a thumbnail :func:`~vidgen.thumbnail.make_thumbnail` wrote may be shown and written again."""
    from vidgen.thumbnail import is_own_thumbnail

    existing = [(path, path.stat()) for path in outputs if path.is_file()]
    if not existing:
        return []
    # one stat per file finds links too, and another letter case on Windows and macOS
    named = [(path.stat(), location) for path, location in named_files(project).items()]
    setting = "change output: or output_dir:" if project.output_dir_override is None else "change output: or --output-dir"
    return [
        Problem(location, f"{project_relative(output, project.root)} is a file this project uses; rendering would overwrite it: {setting}")
        for output, output_stat in existing for stat, location in named
        if os.path.samestat(output_stat, stat) and not is_own_thumbnail(project, output)
    ]


def refuse_overwriting_sources(project: Project, outputs: Iterable[Path]) -> None:
    """Raise :class:`VidgenError` when one of ``outputs``, the files about to be written, is a file the config names."""
    problems = project.attributed(overwrite_problems(project, outputs))
    if problems:
        raise VidgenError("\n".join(str(problem) for problem in problems), problems=problems)


def refuse_replacing_used_file(project: Project, *outputs: Path, option: str = "--output") -> None:
    """Raise :class:`VidgenError` when one of ``outputs``, the files ``option`` names, exists and is the
    config file, a file it includes, a file in one of :data:`_KEPT_FOLDERS`, a file that any string of
    the config names, whichever variant, set or scene it is in, or a file of :func:`_written_files`."""
    existing = [output for output in outputs if output.is_file()]
    if not existing:
        return
    source = read_config_source(project.config_file)
    for output in existing:
        reason = _reason_to_keep(project, output, source.files)
        if reason is not None:
            raise VidgenError(f"{project_relative(output, project.root)} is {reason}; give {option} another name")
    # as written: before a cut: leaves scenes out
    named = ((project.named_file(text.value), text.location) for data in _every_filling(source.data) for text in config_strings(data))
    for path, location in (*source.data_files.items(), *named):
        for output in existing if path is not None else ():
            if path.samefile(output):
                raise VidgenError(f"{location}: {project_relative(output, project.root)} is a file this project uses; give {option} another name")
    for path, command in _written_files(project):
        for output in existing if path.is_file() else ():
            if path.samefile(output):
                raise VidgenError(f"{project_relative(output, project.root)} is a file vidgen {command} writes for this project; give {option} another name")


def _written_files(project: Project) -> Iterator[tuple[Path, str]]:
    """The :func:`possible_outputs` of ``project``, its base config and each variant that loads, with the
    command that writes each; with ``--output-dir`` also those in the config's own output folder."""
    def loaded() -> Iterator[Project]:
        yield project
        if project.variant is not None:
            yield project.base_project
        for variant in project.base_config.variants:
            if variant != project.variant:
                with suppress(VidgenError):   # `vidgen validate` reports a variant that does not load
                    yield Project.load(project.config_file, variant)

    for config in loaded():
        for folder in {project.output_dir_override, None}:
            placed = copy.copy(config)
            placed.output_dir_override = folder
            commands = {placed.animatic_path(): "animatic", placed.publish_path(): "publish"}
            yield from ((path, commands.get(path, "render")) for path in possible_outputs(placed))


def _reason_to_keep(project: Project, output: Path, included: Iterable[Path]) -> str | None:
    """What the existing file ``output`` is when the project needs it although no string of the config names it."""
    if output.samefile(project.config_file):
        return "the project's config file"
    if any(output.samefile(path) for path in included):
        return "a file the config includes"
    parents, has_sidecar = output.resolve().parents, output.resolve().with_suffix(".json").is_file()
    for name, kept in _KEPT_FOLDERS.items():
        if name in _SHARED_FOLDERS and not has_sidecar:
            continue
        folder = project.root / name
        # samefile: a linked folder, and another letter case on Windows and macOS
        if folder.is_dir() and any(parent.samefile(folder) for parent in parents):
            return f"in {name.as_posix()}/, where the project keeps its {kept}"
    return None


def _every_filling(data: Any) -> Iterator[Any]:
    """The raw config ``data`` with its ``vars:`` filled in, then with those of each variant."""
    variables = Variables.of(data)
    yield variables.filled_config(data)
    variants = data.get("variants") if variables.values else None
    for override in variants.values() if isinstance(variants, Mapping) else ():
        if isinstance(override, Mapping):
            merged = deep_merge(data, override)
            yield Variables.of(merged).filled_config(merged)
