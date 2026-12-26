"""Built-in overlay: ``side_notes`` — short takeaways beside (in 9:16 above) any scene, one per beat."""

import logging
import math
from collections.abc import Hashable, Sequence
from typing import Any, Literal

from vidgen.api import *

from .baselines import text_baseline
from .overlays import moment_in_scene, scene_at, scene_at_problem
from .side_column import full_frame_problems, side_column

log = logging.getLogger("vidgen.scenes.side_notes")

#: Seconds a note takes to fade in.
FADE = 0.4
#: The heading's height at most, as a share of the column's.
HEADING_SHARE = 0.3
#: Gap (units) between the heading and the first note, and between two notes at least and at most.
HEADING_GAP = 0.45
NOTE_GAP = (0.25, 0.5)
#: Room (units) kept free under the notes in 9:16, so that the last one does not look like the scene's text.
MARGIN_BELOW = 0.5
#: A bullet's diameter and the gap between the markers and the text (units per point of the text).
BULLET = 0.12 / 32
MARKER_GAP = 0.22 / 32


class SideNote(SceneParams):
    """A note: its text, or ``{text, icon?, at?}`` (a plain string is read as ``{text: ...}``)."""

    also_accepts = (str,)
    text_shorthand = {str: "text"}

    text: TranslatableStr = Field(min_length=1)
    """The note's text (a few words)."""
    icon: IconName | None = None
    """Icon left of the text (default: a small bullet)."""
    at: float | str | None = None
    """When it appears: seconds after the scene's start, a beat id of the scene, or a word its narration says ("@Ada", "intro_b2@Ada#2", "@Ada-0.2s"); default the start of the beat with the note's position (note 2: beat 2)."""

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data: Any) -> Any:
        return {"text": data} if isinstance(data, str) else data

    @field_validator("at")
    @classmethod
    def _at(cls, value: float | str | None) -> float | str | None:
        return None if value is None else scene_at(value)

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        """A plain string is also a note (JSON Schema ``anyOf`` string | object)."""
        return {"anyOf": [{"type": "string", "minLength": 1}, handler(core_schema)]}


@overlay("side_notes")
class SideNotes(Overlay):
    """Short takeaways in a column beside a scene (three points beside a chart), one appearing per beat.

    The column stands at the right or left of the safe area, in 9:16 in a band along its top, and
    the scene is laid out in the room left. Its whole room is kept from the first frame, so nothing
    moves when a note appears; a note stays to the scene's end. On several scenes the notes start
    again in each.
    """

    yields = True
    layer = -2   # under cutaways, the captions, lower thirds and other overlays
    checked_per_scene = True

    class Options(OverlayOptions):
        notes: list[SideNote] = Field(min_length=1, max_length=6)
        """One to six notes: text, or {text, icon, at}; without `at`, note k appears at beat k."""
        heading: TranslatableStr = ""
        """A short heading over the notes, shown from the scene's start."""
        side: Literal["right", "left"] = "right"
        """right or left of the scene (9:16: no effect, they are above the scene)."""
        width: float = Field(0.36, ge=0.2, le=0.5)
        """Width of the column as a share of the safe area's width (9:16: height of its band, as a share of the safe area's height)."""
        color: ThemeColor = "primary"
        """Icons and bullets."""

    @classmethod
    def validate_project(cls, options: Any, project: Any, scenes: Sequence[str]) -> list[str]:
        """Every note has a moment to appear at in each of the scenes, and those leave room for the column."""
        problems = full_frame_problems(project, scenes, "side_notes", "side notes")
        for scene_id in scenes:
            beats = len(project.scene(scene_id).beats)
            for k, note in enumerate(options.notes):
                if note.at is not None:
                    problem = scene_at_problem(project, scene_id, note.at)
                    if problem is not None:
                        problems.append(f"notes[{k}].{problem}")
                elif k >= beats:
                    problems.append(f"notes[{k}]: scene '{scene_id}' has {beats} beat{'' if beats == 1 else 's'}, "
                                    "so this note has no beat to appear at; give it at:")
        return problems

    def window(self) -> tuple[float, float]:
        """The scene being rendered."""
        slot = self.context.scene
        return slot.start, slot.cut

    def default_reserve(self) -> bool:
        """Scenes keep clear of it."""
        return True

    def build(self) -> Mobject:
        o = self.options
        slot = self.context.scene
        self._starts = [slot.start + (slot.beats[k].start if note.at is None else moment_in_scene(self.context.plan, slot.id, note.at))
                        for k, note in enumerate(o.notes)]
        for note, start in zip(o.notes, self._starts):
            if start >= slot.cut:
                log.warning("scene '%s': side note '%s' never appears: its at: %s is after the scene's end (%.1f s)", slot.id, note.text, note.at, slot.cut - slot.start)
        self.pieces = 1 + len(o.notes)   # the column with the heading, then the notes
        column = side_column(self, o.side, o.width)
        heading = VGroup()
        margin = MARGIN_BELOW if orientation() == "portrait" else 0.0
        room = column.height - margin
        if o.heading:
            heading.add(readable_text(o.heading, Region(0, 0, column.width, HEADING_SHARE * room), weight=BOLD, align="left", role="heading"))
            room -= heading.height + HEADING_GAP
        notes = self._notes(column.width, room)
        VGroup(*heading, notes).arrange(DOWN, aligned_edge=LEFT, buff=HEADING_GAP).move_to(column).shift(UP * margin / 2)
        return Group(Group(column, heading), *notes)

    def _notes(self, width: float, room: float) -> VGroup:
        """A row ``(marker, text)`` per note, one under the other, all at one text size: the largest
        from the theme's ``body`` down to the readable size at which they fit into ``width`` x ``room``."""
        from vidgen.layout import fit_text_sized

        notes = self.options.notes
        gaps = max(len(notes) - 1, 1)
        least_gap = min(NOTE_GAP[0], 0.3 * room / gaps)   # smaller in a very low band
        room_for_texts = room - (len(notes) - 1) * least_gap

        def heights(texts: list[Any], size: float) -> list[float]:
            """The texts' heights with the same room above and below whatever letters they have."""
            line = T("Hg", size).height
            return [text_baseline(text[0]) - text_baseline(text[-1]) + line for text in texts]

        floor = readable_size()
        size = max(float(current_theme().size("body")), floor)
        while size > floor:
            markers, lead = self._markers(size)
            fitted = [fit_text_sized(note.text, width - lead, size=size, min_size=size, align="left") for note in notes]
            texts = [text for text, _ in fitted]
            fits_width = min(used for _, used in fitted)   # a word wider than the column was scaled down on its own
            fits_height = size * math.sqrt(room_for_texts / sum(heights(texts, size)))   # wrapped text: height ~ size squared
            if fits_width > size * 0.999 and fits_height >= size:
                break
            size = max(floor, min(size * 0.95, fits_width, fits_height))
        else:
            markers, lead = self._markers(size)
            texts = [readable_text(note.text, Region(0, 0, width - lead, room), size=size, align="left") for note in notes]
            share = room_for_texts / sum(heights(texts, size))
            if share < 1:   # still too tall: all scaled alike, each with readable_text's warning
                texts = [readable_text(note.text, Region(0, 0, width - lead, text.height * share), size=size, align="left") for note, text in zip(notes, texts)]
                size *= share
        cap = T("H", size).height
        tall = heights(texts, size)
        gap = min(max((room - sum(tall)) / gaps, least_gap), NOTE_GAP[1])
        rows, top = VGroup(), 0.0
        for marker, text, height in zip(markers, texts, tall):
            text.align_to(ORIGIN + RIGHT * lead, LEFT).shift(UP * (top - cap - text_baseline(text[0])))
            marker.move_to([(lead - MARKER_GAP * size) / 2, top - cap / 2, 0])
            rows.add(VGroup(marker, text))
            top -= height + gap
        return rows

    def _markers(self, size: float) -> tuple[list[Mobject], float]:
        """Every note's icon or bullet for text of ``size`` points, and the width they and the gap
        to the text take."""
        o = self.options
        markers = [icon(note.icon, size=size, color=o.color) if note.icon else
                   Dot(radius=BULLET * size / 2, color=resolve_color(o.color)) for note in o.notes]
        return markers, max(m.width for m in markers) + MARKER_GAP * size

    def state(self, t: float) -> Hashable | None:
        """The opacity of the column with its heading (always 1) and of each note (``None``: not yet shown)."""
        opacities = (round(self.transition(t, start, math.inf, FADE, 0.0), 3) for start in self._starts)
        return 1.0, *(p if p > 0 else None for p in opacities)

    def pose_piece(self, mobject: Mobject, index: int, state: Hashable) -> Mobject:
        piece = mobject.submobjects[index]
        return piece if state == 1 else with_opacity(piece, float(state))   # type: ignore[arg-type]

    def settled(self, state: Hashable) -> bool:
        """No shown note is fading in."""
        return all(p is None or p == 1 for p in state)   # type: ignore[attr-defined]
