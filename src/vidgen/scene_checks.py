"""The checks of a scene's params and backdrop that need the project: its theme, icons and files.

``vidgen validate`` runs them on every scene, a render and a storyboard on the scenes they are
about to draw (:func:`check_drawn_scenes`), before the first worker starts. Call them with the
project's extensions active (:func:`vidgen.extensions.project_session`).
"""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from typing import Any

from pydantic import ValidationError

from vidgen import registry
from vidgen.backdrop import key_location, scene_backdrop
from vidgen.config import SceneConfig
from vidgen.errors import Problem, VidgenError
from vidgen.project import Project
from vidgen.registry import SceneType
from vidgen.theme import Theme
from vidgen.validation import validation_problems

#: ``validate_project`` messages start with the param they are about: ``"path: file not found"``.
_PARAM_MESSAGE = re.compile(r"^([A-Za-z_][\w.\[\]]*): (.*)$", re.DOTALL)


def themed_params(index: int, scene: SceneConfig, entry: SceneType, theme: Theme | None) -> tuple[Any, list[Problem]]:
    """The validated params of ``scene`` (``scenes[index]``), theme tokens and icons included (with a
    ``theme``), and no problems; or ``None`` and the problems."""
    try:
        return entry.cls.validate_params(scene.params, theme), []
    except ValidationError as exc:
        return None, validation_problems(exc, ("scenes", index, "params"), entry.cls.params_model())


def reveals_problems(index: int, scene: SceneConfig, entry: SceneType) -> list[Problem]:
    """The beats of ``scenes[index]`` with a ``reveals:`` its type does not take."""
    if entry.cls.takes_reveals:
        return []
    message = f"type '{scene.type}' does not take reveals (it decides itself what each beat shows); remove it"
    return [Problem(f"scenes[{index}].beats[{j}].reveals", message) for j, beat in enumerate(scene.beats) if beat.reveals is not None]


def scene_file_problems(index: int, entry: SceneType, params: Any, project: Project) -> list[Problem]:
    """What the scene type's ``validate_project`` says about the validated ``params`` of ``scenes[index]``."""
    try:
        return [_param_problem(index, message) for message in _project_checks(entry, params, project)]
    except VidgenError as exc:
        return [Problem(f"scenes[{index}]", str(exc))]


def backdrop_problems(index: int, scene: SceneConfig, entry: SceneType, params: Any, project: Project) -> list[Problem]:
    """What is wrong with the ``backdrop:`` of ``scenes[index]``, whose validated params are ``params``: one written
    on a scene that shows none, or its file."""
    from vidgen.clips import probe_clip
    from vidgen.scenes.image import check_pixel_picture
    from vidgen.scenes.video_clip import check_clip

    backdrop = scene_backdrop(project.config, scene)
    if backdrop is None:
        return []
    if not entry.cls.takes_backdrop(params):
        if scene.backdrop is None:
            return []
        return [Problem(f"scenes[{index}].backdrop", f"type '{scene.type}' fills the frame itself, so a backdrop would not show; "
                                                     "remove it (the video's backdrop: skips this scene)")]
    where = key_location(project.config, index)
    if not backdrop.is_clip:
        messages = check_pixel_picture(project, backdrop.path, where, "a backdrop")
    else:
        messages = check_clip(project, backdrop.path, where)
        if not messages and backdrop.start >= (length := probe_clip(project.root / backdrop.path).duration):
            return [Problem(key_location(project.config, index, "start"), f"{backdrop.path} is only {length:.1f} s long")]
    return [Problem(where, message.removeprefix(f"{where}: ")) for message in messages]


def drawn_scene_problems(project: Project, scene_ids: Collection[str], theme: Theme | None) -> list[Problem]:
    """The problems of the params of ``scene_ids``, placed as ``vidgen validate`` prints them;
    without a ``theme``, not those of theme tokens, icons and files."""
    problems: list[Problem] = []
    for i, scene in enumerate(project.config.scenes):
        if scene.id not in scene_ids:
            continue
        entry = registry.find(scene.type)
        if entry is None:
            problems.append(Problem(f"scenes[{i}].type", registry.unknown_type_message(scene.type)))
            continue
        problems += reveals_problems(i, scene, entry)
        params, param_problems = themed_params(i, scene, entry, theme)
        problems += param_problems
        if params is not None and theme is not None:
            problems += scene_file_problems(i, entry, params, project)
            problems += backdrop_problems(i, scene, entry, params, project)
    return [problem.in_variant(project.variant) for problem in project.attributed(problems)]


def check_drawn_scenes(project: Project, scene_ids: Collection[str], theme: Theme | None) -> None:
    """Raise one :class:`VidgenError` listing every problem of :func:`drawn_scene_problems`."""
    with each_warning_once():
        problems = project.located(drawn_scene_problems(project, scene_ids, theme))
    if problems:
        raise VidgenError("\n".join(["invalid scenes", *(f"  {problem}" for problem in problems)]), problems=problems)


def _param_problem(index: int, message: str) -> Problem:
    """A ``validate_project`` message (``"<param>: <text>"`` by convention) as a Problem."""
    match = _PARAM_MESSAGE.match(message)
    if match is None:
        return Problem(f"scenes[{index}].params", message)
    return Problem(f"scenes[{index}].params.{match[1]}", match[2])


def _project_checks(entry: SceneType, params: Any, project: Project) -> list[str]:
    """``entry.cls.validate_project(params, project)``; a scene type whose check raises or does
    not return a list of strings becomes a :class:`VidgenError` naming the type and its file."""
    where = f"validate_project of scene type '{entry.name}' ({entry.origin})"
    try:
        result = entry.cls.validate_project(params, project)
    except VidgenError as exc:
        raise VidgenError(f"{where} failed: {exc}") from None
    except Exception as exc:
        tb = exc.__traceback__.tb_next if exc.__traceback__ is not None else None
        details = "".join(traceback.format_exception(type(exc), exc, tb)).rstrip()
        raise VidgenError(f"{where} failed: {type(exc).__name__}: {exc}\n{details}") from None
    if not isinstance(result, list) or not all(isinstance(p, str) for p in result):
        raise VidgenError(f"{where} must return a list of strings, got {result!r}")
    return result


@contextmanager
def each_warning_once() -> Iterator[None]:
    """Print a log warning only the first time: a scene type's check logs the same one again for
    every scene of the type and every variant that keeps the scene."""

    def unseen() -> Callable[[logging.LogRecord], bool]:
        seen: set[str] = set()

        def keep(record: logging.LogRecord) -> bool:
            message = record.getMessage()
            new = message not in seen
            seen.add(message)
            return new

        return keep

    filters = [(handler, unseen()) for handler in logging.getLogger("vidgen").handlers]
    for handler, keep in filters:
        handler.addFilter(keep)
    try:
        yield
    finally:
        for handler, keep in filters:
            handler.removeFilter(keep)
