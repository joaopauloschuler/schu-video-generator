"""``vidgen storyboard --changes``: the stills that differ from the last storyboard's.

Every storyboard run keeps a copy of its stills in ``<render_dir>/storyboard_previous/<per_beat>/``
(:func:`keep_stills`), apart from ``frames/`` (which lint and render overwrite) and
``storyboard/`` (which each run clears). :func:`compare_stills` compares the current stills with
that copy, and :func:`change_scenes` lays the changed ones out as before/after pairs for
:func:`vidgen.sheets.compose_pages`.
"""

from __future__ import annotations

import filecmp
import json
import shutil
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from PIL import Image

from vidgen.fileio import remove_file
from vidgen.project import Project
from vidgen.render.worker import remove_tree, write_json
from vidgen.sheets import BEFORE, SheetScene, SheetStill, still_title


@dataclass(frozen=True)
class StillChange:
    """A changed still: the current one, the PNG it replaces and the share of pixels that differ."""

    still: SheetStill
    before: Path
    share: float


@dataclass
class StoryboardChanges:
    """What differs from the kept stills. ``baseline`` is false when there were none to compare
    with; ``compared`` counts the stills found in both; ``changed`` has the scenes with the
    largest share first, then each scene's stills by share; ``new`` and ``removed`` are stills of
    scenes that have kept ones; ``uncompared`` are the ids of the scenes without any (new or
    renamed, or left out of the storyboards so far)."""

    baseline: bool
    compared: int = 0
    changed: list[StillChange] = field(default_factory=list)
    new: list[SheetStill] = field(default_factory=list)
    removed: list[SheetStill] = field(default_factory=list)
    uncompared: list[str] = field(default_factory=list)


def previous_dir(project: Project, preview: bool, per_beat: int) -> Path:
    """``<render_dir>/storyboard_previous/<per_beat>``: the stills of the last storyboard at this count."""
    return project.render_dir(preview) / "storyboard_previous" / str(per_beat)


def _kept_stills(folder: Path, frame_size: tuple[int, int]) -> list[SheetStill]:
    """The stills kept in ``folder``; none if they have another size than ``frame_size`` or their
    ``index.json`` is missing or damaged."""
    try:
        data = json.loads((folder / "index.json").read_text(encoding="utf-8"))
        if (data["width"], data["height"]) != frame_size:
            return []
        return [
            SheetStill(
                s["scene"], s["beat"], s["k"], s["n"], s["scene_time"], None, folder / s["scene"] / s["file"], None, mid=s["mid"]
            )
            for s in data["stills"]
        ]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def keep_stills(folder: Path, scenes: Sequence[SheetScene], frame_size: tuple[int, int], whole_video: bool) -> None:
    """Copy the stills of ``scenes`` to ``folder`` for the next comparison. Other scenes kept there
    stay, unless ``scenes`` are the ``whole_video`` or the kept stills have another size."""
    ids = {scene.id for scene in scenes}
    kept = [] if whole_video else [s for s in _kept_stills(folder, frame_size) if s.scene_id not in ids]
    remove_file(folder / "index.json")  # first out, last in: an interrupted update counts as no kept stills
    if kept:
        for scene_id in ids:
            remove_tree(folder / scene_id)
    else:
        remove_tree(folder)
    stills = [still for scene in scenes for still in scene.stills]
    for still in stills:
        _copy(still.path, folder / still.scene_id)
    write_json(folder / "index.json", {
        "width": frame_size[0],
        "height": frame_size[1],
        "stills": [
            {"scene": s.scene_id, "beat": s.beat_id, "k": s.k, "n": s.n, "mid": s.mid, "scene_time": s.scene_time, "file": s.path.name}
            for s in [*kept, *stills]
        ],
    })


def _copy(png: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copyfile(png, folder / png.name))


def _by_position(stills: Iterable[SheetStill]) -> dict[tuple[str, str | None, int, int], SheetStill]:
    """The stills by scene, beat, ``k`` and position among those of the same ``k``: the mid-action
    stills of a beat all have ``k`` 0."""
    seen: Counter[tuple[str, str | None, int]] = Counter()
    found = {}
    for still in stills:
        place = (still.scene_id, still.beat_id, still.k)
        found[(*place, seen[place])] = still
        seen[place] += 1
    return found


def _changed_share(before: Path, after: Path) -> float:
    """The share of pixels whose RGB colour differs between two pictures of the same size."""
    if filecmp.cmp(before, after, shallow=False):  # most stills: spares decoding both
        return 0.0
    with Image.open(before) as old, Image.open(after) as new:
        return float(np.any(np.asarray(old.convert("RGB")) != np.asarray(new.convert("RGB")), axis=2).mean())


def compare_stills(
    folder: Path, scenes: Sequence[SheetScene], frame_size: tuple[int, int], whole_video: bool, before_dir: Path
) -> StoryboardChanges:
    """Compare the stills of ``scenes`` with those kept in ``folder``. The kept stills of scenes that
    are gone count as removed only for the ``whole_video``. A kept PNG that cannot be read counts as
    no kept stills. The kept PNG of a changed still is copied to ``before_dir/<scene>/``, as
    :func:`keep_stills` then replaces it."""
    ids = [scene.id for scene in scenes]
    kept = [s for s in _kept_stills(folder, frame_size) if whole_video or s.scene_id in ids]
    if not kept:
        return StoryboardChanges(baseline=False)
    before, after = _by_position(kept), _by_position(still for scene in scenes for still in scene.stills)
    try:
        shares = {place: _changed_share(before[place].path, after[place].path) for place in after if place in before}
    except OSError:
        return StoryboardChanges(baseline=False)
    uncompared = [scene_id for scene_id in ids if scene_id not in {still.scene_id for still in kept}]
    largest: dict[str, float] = {}
    for (scene_id, *_), share in shares.items():
        largest[scene_id] = max(share, largest.get(scene_id, 0.0))
    changed = sorted((p for p in shares if shares[p] > 0), key=lambda p: (-largest[p[0]], ids.index(p[0]), -shares[p]))
    return StoryboardChanges(
        baseline=True,
        compared=len(shares),
        changed=[StillChange(after[p], _copy(before[p].path, before_dir / p[0]), shares[p]) for p in changed],
        new=[still for place, still in after.items() if place not in before and place[0] not in uncompared],
        removed=[still for place, still in before.items() if place not in after],
        uncompared=uncompared,
    )


def _percent(share: float) -> str:
    if share < 0.001:
        return "<0.1%"
    return f"{share:.0%}" if share >= 0.01 else f"{share:.1%}"


def change_scenes(changes: StoryboardChanges, scenes: Sequence[SheetScene]) -> list[SheetScene]:
    """The scenes with changed stills, in the order of ``changes``, each with its before/after pairs as stills."""
    pairs: dict[str, list[SheetStill]] = {}
    for change in changes.changed:
        pairs.setdefault(change.still.scene_id, []).extend((
            replace(change.still, path=change.before, tag=BEFORE),
            replace(change.still, tag=f"after \u00b7 {_percent(change.share)}"),
        ))
    by_id = {scene.id: scene for scene in scenes}
    return [replace(by_id[scene_id], stills=tuple(stills)) for scene_id, stills in pairs.items()]


def changes_text(changes: StoryboardChanges) -> str:
    """The command's one-line summary."""
    if not changes.baseline:
        return "changes: nothing to compare with yet; this storyboard is kept for the next --changes"
    stills = f"{changes.compared} still{'s' if changes.compared != 1 else ''}"
    if not (changes.changed or changes.new or changes.removed or changes.uncompared):
        return f"changes: none ({stills} compared)"
    text = f"changes: {len(changes.changed)} of {stills} changed"
    if changes.changed:
        count = len({change.still.scene_id for change in changes.changed})
        text += f" in {count} scene{'s' if count != 1 else ''}"
    for what, found in (("new", changes.new), ("removed", changes.removed)):
        if found:
            text += f"; {what}: {', '.join(still_title(still) for still in found)}"
    if changes.uncompared:
        text += f"; scenes without kept stills, not compared: {', '.join(changes.uncompared)}"
    return text
