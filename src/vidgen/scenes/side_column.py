"""The column (in 9:16 the band) beside a scene that ``side_picture`` and ``side_notes`` stand in."""

from collections.abc import Sequence
from typing import Any, Literal

from vidgen.api import *


def full_frame_problems(project: Any, scenes: Sequence[str], kind: str, noun: str) -> list[str]:
    """A message per scene of ``scenes`` that fills the whole frame, for the overlay type ``kind``
    (``noun``: what has no room there, e.g. "a side picture")."""
    problems = []
    for scene_id in scenes:
        scene_type = project.scene(scene_id).type
        entry = find_scene_type(scene_type)
        if entry is not None and not entry.cls.takes_host:
            problems.append(f"scene '{scene_id}' (type {scene_type}) fills the whole frame and leaves no room for {noun}; "
                            f"put {scene_id} in the overlay's exclude, or give the scene `overlays: {{{kind}: false}}` "
                            f"(when the overlay has an id, write it instead of {kind})")
    return problems


def side_column(overlay: Overlay, side: Literal["right", "left"], share: float) -> Rectangle:
    """The overlay's column, invisible: at ``side`` of the safe area, ``share`` of its width; in 9:16
    a band along its top, ``share`` of its height. Clear of the overlays that reserve room (above
    bottom captions). As part of the overlay it reserves its whole room, however little stands in it."""
    area = shorts_area(overlay.context.project)
    above = orientation() == "portrait"
    size = share * (area.height if above else area.width)

    def column_in(room: Region) -> Rectangle:
        width, height = (room.width, min(size, room.height)) if above else (min(size, room.width), room.height)
        column = Rectangle(width=width, height=height).set_fill(opacity=0).set_stroke(width=0)
        place(column, room, fit="none", align="top" if above else side)
        return column

    column = column_in(area)
    free = overlay.clear_area(area, column)
    return column if free is area else column_in(free)
