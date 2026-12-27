"""The active Project and Theme.

The context is set *before* extensions are imported, so module-level code in an extension may
read theme values (``C_BASE = current_theme().color("primary")``). Helpers such as ``api.T`` use
the current theme. This module does not import manim.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from vidgen.errors import VidgenError
from vidgen.number_marks import ENGLISH_MARKS, set_active_number_marks
from vidgen.terms import set_active_terms
from vidgen.theme import Theme

if TYPE_CHECKING:
    from vidgen.project import Project

_project: Project | None = None
_theme: Theme | None = None
_scene_id: str | None = None


def set_context(project: Project, theme: Theme | None = None) -> Theme:
    """Make ``project`` (and ``theme``, default: a fresh ``Theme`` from its config) current.

    Returns the active theme.
    """
    global _project, _theme, _scene_id
    _project = project
    _scene_id = None  # a scene of the project sets its own
    _theme = theme if theme is not None else Theme.for_format(project.config.theme, project.config.format)
    set_active_terms(())  # a scene of the project sets its own
    set_active_number_marks(ENGLISH_MARKS)  # so do these
    return _theme


def clear_context() -> None:
    """Unset the current project and theme (and the terms and number marks of its scene)."""
    global _project, _theme, _scene_id
    _scene_id = None
    _project = None
    _theme = None
    set_active_terms(())
    set_active_number_marks(ENGLISH_MARKS)


def set_active_scene(scene_id: str | None) -> None:
    """Make the scene ``scene_id`` the one being built (it does this when it is created), for messages."""
    global _scene_id
    _scene_id = scene_id


def active_scene() -> str | None:
    """The id of the scene being built, or of the last one; ``None`` before any."""
    return _scene_id


def current_project() -> Project:
    """The active project. Raises :class:`VidgenError` if no project is active."""
    if _project is None:
        raise VidgenError(
            "no active schu-video-generator project: current_project() is only available while a project is "
            "loaded (in extensions and scenes run by schu-video-generator)"
        )
    return _project


def current_theme() -> Theme:
    """The active theme. Raises :class:`VidgenError` if no project is active."""
    if _theme is None:
        raise VidgenError(
            "no active schu-video-generator theme: current_theme() is only available while a project is "
            "loaded (in extensions and scenes run by schu-video-generator)"
        )
    return _theme


def has_context() -> bool:
    """True if a project is active."""
    return _project is not None


@contextmanager
def use_context(project: Project, theme: Theme | None = None) -> Iterator[Theme]:
    """Temporarily make ``project``/``theme`` current; the previous context is restored on exit."""
    global _project, _theme
    saved = (_project, _theme)
    try:
        yield set_context(project, theme)
    finally:
        _project, _theme = saved
