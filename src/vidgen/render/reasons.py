"""Why a scene is rendered, in plain words, and how long that will take (``vidgen render`` and its
``--dry-run``). Nothing here decides which scenes are rendered: that is
:func:`vidgen.render.pipeline.scenes_to_render`."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from statistics import median
from typing import Any

from vidgen.translation import _few

#: Reasons shown on one line before ``+N more``.
SHOWN_REASONS = 3

_VIDGEN = "vidgen itself updated"
_LINT = "lint settings that rendering uses changed"
_KEPT_BY_NEXT = "what the next scene keeps of this one changed"
_CONTINUES = "the scene before, which this one continues, changed"

#: The sections of :func:`~vidgen.render.fingerprint.input_digests` in the order they are told;
#: those with named parts are followed by the names. Other sections: "other inputs changed".
_SECTIONS = {
    "fingerprint": _VIDGEN,
    "vidgen": _VIDGEN,
    "vidgen_source": _VIDGEN,
    "params": "params changed",
    "beats": "beats changed",
    "audio": "narration audio changed",
    "scene": "scene settings changed",
    "files": "files changed",
    "transcripts": "transcript files changed",
    "generated": "generated takes changed",
    "web": "the music data of its page changed",
    "film_times": "the film's times on its page changed",
    "config": "config changed",
    "readable": _LINT,
    "caption_contrast": _LINT,
    "extensions": "extensions changed",
    "next_transition": "the next scene or the transition into it changed",
    "next_carry": _KEPT_BY_NEXT,
    "next_host": _KEPT_BY_NEXT,
    "incoming": "it became, or is no longer, the first scene",
    "from_scenes": "the scenes it takes values from changed",
    "carry_from": _CONTINUES,
    "match_previous": _CONTINUES,
    "line_gains": "how loud its lines play for their emotion changed",
    "staging": "where its voices sound from changed",
    "effect_rooms": "the room its sound effects play in changed",
    "name_tags": "the voices its name tags show changed",
    "citations": "the video's citations changed",
    "overlays": "what its overlays show changed",
    "cut_places": "the beats its cut leaves out changed",
    "after_lines": "when its actions play in the pause after a line changed",
    "reveals": "how many reveal steps its beats show changed",
    "missing_fonts": "a theme font was installed or removed",
    "missing_latex": "LaTeX was installed or removed",
}
_NAMED = {"params", "beats", "audio", "scene", "files", "transcripts", "config", "from_scenes"}
#: Sections a scene has only with a param or setting that is told by name when it comes or goes.
_WITH_SETTING = {"carry_from", "film_times", "incoming", "match_previous"}


def _changed(before: Mapping[str, Any], now: Mapping[str, Any]) -> list[str]:
    """The keys whose values differ, or that only one of the two has."""
    return [key for key in {**now, **before} if key not in before or key not in now or before[key] != now[key]]


def input_changes(recorded: Any, now: Mapping[str, Any]) -> list[str]:
    """What differs between the input digests a render ``recorded`` and those the scene has ``now``,
    for a scene whose fingerprint changed: never empty."""
    if not isinstance(recorded, dict) or not recorded:
        return ["inputs changed (details not recorded)"]
    changed = _changed(recorded, now)
    reasons = []
    for section in (section for section in _SECTIONS if section in changed):
        if section in _WITH_SETTING and not (section in recorded and section in now):
            continue
        before, after = recorded.get(section, {}), now.get(section, {})
        text = _SECTIONS[section]
        if section in _NAMED and isinstance(before, dict) and isinstance(after, dict):
            names = _changed(before, after)
            if section == "audio":   # an added or removed beat is told once, by "beats"
                names = [name for name in names if name in before and name in after]
            if not names:
                continue
            text += f": {_few(names)}"
        reasons.append(text)
    others = [section.replace("_", " ") for section in changed if section not in _SECTIONS]
    if others:
        reasons.append(f"other inputs changed: {_few(others)}")
    if not reasons and list(recorded.get("beats") or ()) != list(now["beats"]):
        reasons.append("beats reordered")
    return list(dict.fromkeys(reasons)) or ["inputs changed"]


def reasons_text(reasons: Sequence[str]) -> str:
    """The reasons on one line: the first :data:`SHOWN_REASONS`, then ``+N more``."""
    more = len(reasons) - SHOWN_REASONS
    return "; ".join([*reasons[:SHOWN_REASONS], *([f"+{more} more"] if more > 0 else [])])


def is_seconds(value: Any) -> bool:
    """Whether a recorded ``value`` is a usable time (a damaged or older record may hold anything)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def estimated_seconds(
    scene_types: Mapping[str, str], last_runs: Mapping[str, tuple[Any, Any]], planned: Mapping[str, float]
) -> dict[str, float | None]:
    """Roughly how long each scene of ``planned`` (its planned seconds of video) takes to render:
    as long as its last render; else the median time per second of video of the last renders of its
    type, else of all; ``None`` when nothing was timed yet. ``last_runs``: ``(render seconds,
    seconds of video)`` as recorded, by scene id."""
    timed = {sid: run for sid, run in last_runs.items() if is_seconds(run[0])}
    rates = {sid: seconds / video for sid, (seconds, video) in timed.items() if is_seconds(video)}
    estimates: dict[str, float | None] = {}
    for sid, video_seconds in planned.items():
        if sid in timed:
            estimates[sid] = round(timed[sid][0], 1)
            continue
        same_type = [rate for other, rate in rates.items() if scene_types[other] == scene_types[sid]]
        known = same_type or list(rates.values())
        estimates[sid] = round(median(known) * video_seconds, 1) if known else None
    return estimates
