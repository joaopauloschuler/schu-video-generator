"""Takes of generated shots: every clip a shot got is kept as
``takes/<shot>/<n>.mp4`` (n = 1, 2, ...) with ``<n>.json`` (where it came from, its cost, its QA
report) and ``<n>.contact.png`` (its contact sheet); ``takes/picks.json`` records the take picked
per shot.

Which take a shot shows (:func:`chosen_take`): the picked one; ``none`` picked: no take (vidgen's
own picture of the beat); nothing picked: the newest take without QA errors, a mock take only when
there is no other. A clip already kept as a take (same request, same provider) is never added
twice. A take is also the second copy of a paid clip: :func:`take_of_request` finds it when
``assets/generated_video/`` no longer has it.
"""

from __future__ import annotations

import filecmp
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fileio import write_bytes_atomic, write_text_atomic
from vidgen.videogen import MOCK_PROVIDER, did_you_mean
from vidgen.videogen.ledger import utc_now

log = logging.getLogger("vidgen.videogen")

#: Where takes are kept, relative to the project (kept: they are paid for; commit or back them up).
TAKES_DIR = Path("takes")
#: The picks: ``{shot id: take number | "none"}``.
PICKS_NAME = "picks.json"
#: The moves ``vidgen generate move-takes`` has begun, until they are finished (:mod:`vidgen.videogen.take_moves`).
MOVES_NAME = "moves.json"
#: What ``pick`` takes besides a number: no take for the shot, or back to the default.
NONE, AUTO = "none", "auto"


@dataclass
class Take:
    """One take of a shot: its number, the clip and what its sidecar says."""

    shot: str
    number: int
    path: Path
    info: dict[str, Any] = field(default_factory=dict)

    @property
    def contact(self) -> Path:
        """Its contact sheet ``<n>.contact.png``."""
        return self.path.with_name(f"{self.number}.contact.png")

    @property
    def qa(self) -> dict[str, Any]:
        """Its QA report (JSON; empty when not checked)."""
        return self.info.get("qa") or {}

    @property
    def qa_errors(self) -> int:
        """How many QA errors it has."""
        return sum(1 for c in self.qa.get("checks", []) if c.get("severity") == "error")

    @property
    def model(self) -> str:
        """The model that made it."""
        return str(self.info.get("model") or "?")

    @property
    def provider(self) -> str | None:
        """The provider its record names (``None``: none, an older record)."""
        return self.info.get("provider")

    @property
    def is_mock(self) -> bool:
        """Whether it is the mock provider's test clip."""
        return self.provider == MOCK_PROVIDER

    def line(self, root: Path, picked: bool = False) -> str:
        """``take 2: takes/x/2.mp4 (model, provider, $0.12[, seed 7], QA ok) [shown]``."""
        cost = self.info.get("cost_usd")
        money = f"${cost:.3f}" if isinstance(cost, (int, float)) else "cost not reported"
        mark = " [shown]" if picked else ""
        seed = f", seed {self.info['seed']}" if isinstance(self.info.get("seed"), int) else ""
        return f"take {self.number}: {self.path.relative_to(root).as_posix()} ({self.model}, {self.info.get('provider', '?')}, {money}{seed}, {self.qa.get('summary', 'not checked')}){mark}"


def take_speed(take: Take) -> dict[str, Any]:
    """The take's speed numbers (:func:`vidgen.videogen.speed.measure_speed`), measured once and kept in
    its record (``speed``; ``{"error": ...}`` when the clip cannot be measured); the record is written."""
    from vidgen.videogen.speed import SPEED_VERSION, measure_speed

    speed = take.info.get("speed")
    if not isinstance(speed, dict) or (speed.get("version") != SPEED_VERSION and "error" not in speed):
        overlap = int((take.info.get("continues") or {}).get("frames") or 1)
        try:
            speed = measure_speed(take.path, overlap)
        except VidgenError as exc:
            speed = {"error": str(exc)}
        take.info["speed"] = speed
        _write_record(take)
    return speed


def _write_record(take: Take) -> None:
    """Write ``take.info`` to its ``<n>.json``."""
    write_text_atomic(take.path.with_suffix(".json"), json.dumps(take.info, indent=1, ensure_ascii=True) + "\n")


def takes_dir(root: Path, shot_id: str) -> Path:
    """``takes/<shot>`` of the project at ``root``."""
    return root / TAKES_DIR / shot_id


def takes_of(root: Path, shot_id: str, *, skip_unreadable: bool = False) -> list[Take]:
    """The shot's takes, oldest first. A take whose ``<n>.json`` cannot be read is an error, or with
    ``skip_unreadable`` left out with a warning."""
    folder = takes_dir(root, shot_id)
    if not folder.is_dir():
        return []
    out = []
    for path in folder.glob("*.mp4"):
        if not path.stem.isdigit():
            continue
        sidecar = path.with_suffix(".json")
        info: dict[str, Any] = {}
        if sidecar.is_file():
            try:
                info = json.loads(sidecar.read_text(encoding="utf-8"))
                if not isinstance(info, dict):
                    raise ValueError("expected a JSON object")
            except (OSError, ValueError) as exc:
                if not skip_unreadable:
                    raise VidgenError(f"cannot read {sidecar}: {exc}") from None
                log.warning("cannot read %s (%s): this take is not looked at for a clip already paid for", sidecar, exc)
                continue
        out.append(Take(shot_id, int(path.stem), path, info))
    return sorted(out, key=lambda t: t.number)


def is_reusable(recorded: str | None, provider: str) -> bool:
    """Whether a run with ``provider`` can use a clip already made, whose record names the provider
    ``recorded``: any but a mock clip in a run that is not mock. No provider in the record
    (``None``) counts as paid, so that no paid clip is paid for again."""
    return recorded != MOCK_PROVIDER or provider == MOCK_PROVIDER


def take_of_request(root: Path, key: str, provider: str) -> Take | None:
    """A take, of any shot, that holds the clip of request ``key`` made by ``provider`` (the key does
    not name the provider: a mock clip must not pass for a paid one); ``None``: there is none. A
    take whose record names no provider counts as paid (:func:`is_reusable`): not for a mock run."""
    makers = (provider,) if provider == MOCK_PROVIDER else (provider, None)
    folder = root / TAKES_DIR
    if not folder.is_dir():
        return None
    for shot in sorted(p.name for p in folder.iterdir() if p.is_dir()):
        for take in takes_of(root, shot, skip_unreadable=True):
            if take.info.get("key") == key and take.provider in makers and take.path.stat().st_size:
                return take
    return None


def load_picks(root: Path) -> dict[str, int | str]:
    """``takes/picks.json`` (empty when there is none). :class:`VidgenError` while takes wait to be moved
    (:data:`MOVES_NAME`): a shot could show, or a paid run start from, the wrong one."""
    if (root / TAKES_DIR / MOVES_NAME).is_file():
        raise VidgenError(f"{(TAKES_DIR / MOVES_NAME).as_posix()}: moving takes was interrupted; run `vidgen generate move-takes` to finish (free)")
    path = root / TAKES_DIR / PICKS_NAME
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise VidgenError(f"cannot read {path}: {exc}") from None
    if not isinstance(data, dict):
        raise VidgenError(f"{path}: expected {{shot: take number}}")
    return data


def write_picks(root: Path, picks: Mapping[str, int | str]) -> None:
    """Write ``picks`` to ``takes/picks.json``."""
    write_text_atomic(root / TAKES_DIR / PICKS_NAME, json.dumps(dict(sorted(picks.items())), indent=1) + "\n")


def showable_takes(takes: Sequence[Take]) -> list[Take]:
    """The ``takes`` a shot can show without a pick: those without QA errors, mock ones only when
    there is no other."""
    good = [t for t in takes if not t.qa_errors]
    return [t for t in good if not t.is_mock] or good


def chosen_take(root: Path, shot_id: str) -> Take | None:
    """The take the shot shows (see the module docstring), ``None``: vidgen's own picture."""
    takes = takes_of(root, shot_id)
    pick = load_picks(root).get(shot_id)
    if pick == NONE:
        return None
    if isinstance(pick, int):
        found = next((t for t in takes if t.number == pick), None)
        if found is not None:
            return found
    showable = showable_takes(takes)
    return showable[-1] if showable else None


def pick_take(root: Path, shot_id: str, take: str, known: list[str]) -> Take | None:
    """Record ``take`` (a number, ``none`` or ``auto``) for ``shot_id`` (one of ``known``) in
    ``takes/picks.json``; returns the take the shot now shows."""
    if shot_id not in known:
        raise VidgenError(f"no generated shot {shot_id!r}{did_you_mean(shot_id, known)}; shots: {', '.join(known) or 'none'}")
    picks = load_picks(root)
    value = take.strip().lower()
    if value == AUTO:
        picks.pop(shot_id, None)
    elif value == NONE:
        picks[shot_id] = NONE
    else:
        numbers = [t.number for t in takes_of(root, shot_id)]
        if not value.isdigit() or int(value) not in numbers:
            have = ", ".join(map(str, numbers)) or "none yet (`vidgen generate run --pay`)"
            raise VidgenError(f"shot {shot_id}: no take {take!r}; takes: {have}; or {NONE} (vidgen's own picture) / {AUTO} (the newest without QA errors)")
        picks[shot_id] = int(value)
    write_picks(root, picks)
    return chosen_take(root, shot_id)


def _holds(take: Take, clip: Path, key: str, provider: str) -> bool:
    """Whether ``take`` is ``clip``, made by ``provider`` for request ``key``. The key does not name the
    provider, so another provider's take (a mock one) counts only when it is the same file; a take
    whose record names no provider counts by its key."""
    if take.info.get("key") != key:
        return False
    return take.info.get("provider") in (None, provider) or filecmp.cmp(take.path, clip, shallow=False)


def add_take(
    root: Path, shot_id: str, clip: Path, *, key: str, model: str, provider: str, job_id: str | None, cost: float | None,
    length: float, width: int, height: int, sound: str = "mix", warnings: Sequence[str] = (), opening_picture: Path | None = None,
    usage: Mapping[str, Any] | None = None, sheet: Path | None = None, seed: int | None = None, continues: Mapping[str, Any] | None = None,
    made_for: Mapping[str, str] | None = None,
) -> tuple[Take, bool]:
    """Keep ``clip`` (the cached clip of request ``key``) as the shot's next take, with its QA
    report (for a ``length`` s shot in a ``width`` x ``height`` video, ``sound`` its setting),
    the job's ``warnings`` (kept in its record) and contact sheet; ``opening_picture`` is the shot's
    starting picture, for the opening-frame score; ``usage`` what a free job used (comfyui: GPU
    seconds, compute units), kept in its record, and ``sheet`` the stylesheet picture it was made
    with (``sheet:``, named in its record), ``seed`` the request's seed (``None``: the model's own),
    ``continues`` the take it continues (``{shot, take, frames}``, a ``last_of:`` shot; its speed is
    measured from the first new frame, :mod:`vidgen.videogen.speed`), ``made_for`` the shot's own words
    (:func:`vidgen.videogen.take_moves.made_for`, also added to the record of a take that is there). The take that already holds the clip when
    there is one (:func:`_holds`). Returns it and whether it is new.

    The record is written before the clip, without ``qa``, and completed last: a take left without
    ``qa`` by an interruption is finished under its number, with the job and cost of its record, and
    counts as new."""
    takes = takes_of(root, shot_id)
    for take in takes:
        if _holds(take, clip, key, provider):
            if made_for and "made_for" not in take.info:
                take.info["made_for"] = dict(made_for)
                _write_record(take)
            if "qa" in take.info:
                return take, False
            _finish_take(take, length=length, width=width, height=height, sound=sound, opening_picture=opening_picture)
            return take, True
    number = (takes[-1].number + 1) if takes else 1
    path = takes_dir(root, shot_id) / f"{number}.mp4"
    info: dict[str, Any] = {
        "shot": shot_id, "take": number, "key": key, "model": model, "provider": provider, "job_id": job_id, "cost_usd": cost,
        "source": clip.relative_to(root).as_posix() if clip.is_relative_to(root) else str(clip), "length": round(length, 3),
        "time": utc_now(),
    }
    if warnings:
        info["warnings"] = list(warnings)
    if usage:
        info["usage"] = dict(usage)
    if seed is not None:
        info["seed"] = seed
    if sheet is not None:
        info["sheet"] = sheet.relative_to(root).as_posix() if sheet.is_relative_to(root) else str(sheet)
    if opening_picture is not None:
        info["opening_picture"] = opening_picture.relative_to(root).as_posix() if opening_picture.is_relative_to(root) else str(opening_picture)
    if continues:
        info["continues"] = dict(continues)
    if made_for:
        info["made_for"] = dict(made_for)
    take = Take(shot_id, number, path, info)
    _write_record(take)
    write_bytes_atomic(path, clip.read_bytes())
    _finish_take(take, length=length, width=width, height=height, sound=sound, opening_picture=opening_picture)
    return take, True


def _finish_take(take: Take, *, length: float, width: int, height: int, sound: str, opening_picture: Path | None) -> None:
    """Check the clip of ``take`` and write its contact sheet, then its record with ``qa`` and its speed."""
    from vidgen.videogen.qa import check_clip, contact_sheet

    given = (take.info.get("continues") or {}).get("frames")
    report = check_clip(take.path, length=length, width=width, height=height, sound=sound, opening_picture=opening_picture,
                        given_frames=given if isinstance(given, int) else None)
    contact_sheet(take.path, take.contact, title=f"shot {take.shot}, take {take.number}: {take.model} ({take.info.get('provider', '?')})", report=report)
    take.info["qa"] = report.to_json()
    _write_record(take)
    take_speed(take)


__all__ = ["AUTO", "MOVES_NAME", "NONE", "TAKES_DIR", "Take", "add_take", "chosen_take", "is_reusable", "load_picks", "pick_take", "showable_takes", "take_of_request", "take_speed", "takes_of", "write_picks"]
