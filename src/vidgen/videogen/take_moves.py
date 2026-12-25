"""Takes follow their shots.

A take is kept under its beat's id, and the id of a beat without ``id:`` changes when a beat before it
is inserted or deleted. :func:`check_takes` compares what each take was made for with the shots as they
are now: the words its record names (``made_for``, and ``kept_for``: a pick accepted it for these too), or
the prompt in the record of its clip (``assets/generated_video/<key>.json``). A take that names neither is
never reported. ``vidgen generate move-takes`` (:func:`move_takes`) puts the takes and their picks back.

Nothing is deleted. A moved take gets a number above those of its new shot, so no file is replaced; a take that
another config or variant of the folder uses is copied. ``takes/moves.json`` lists the moves before the
first file changes: until a second run has finished an interrupted one,
:func:`~vidgen.videogen.takes.load_picks` refuses, and with it ``run --pay``.
"""

from __future__ import annotations

import filecmp
import json
import re
import textwrap
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from vidgen.errors import VidgenError
from vidgen.fileio import remove_file, replace_file, write_bytes_atomic, write_text_atomic
from vidgen.project import Project
from vidgen.videogen import CLIPS_DIR
from vidgen.videogen.compose import _parts, _wants_placing
from vidgen.videogen.ledger import paid_run_lock
from vidgen.videogen.takes import MOVES_NAME, NONE, TAKES_DIR, Take, _write_record, chosen_take, load_picks, showable_takes, takes_of, write_picks

#: How a take's words agree with a shot's: all of them; the prompt, of a shot whose prompt leaves the
#: line out; not. (``None``: the shot has nothing to compare.)
_SAME, _SAME_PROMPT, _OTHER = "same", "same prompt", "other"
#: A take: its folder in ``takes/`` and its number.
_Key = tuple[str, int]
#: The words a take is for: a prompt and line, or an older take's prompt as it was sent.
_Words = Mapping[str, Any] | str


@dataclass(frozen=True)
class ShotWords:
    """What a beat's generated shot says now: its ``prompt:``, the beat's text (first as this config
    has it, last before its translation), and whether the text is in the prompt sent."""

    prompt: str
    lines: tuple[str, ...]
    says_line: bool
    #: The prompt is sent as written, after a sheet's words (a no-guide workflow shot).
    is_as_written: bool


@dataclass(frozen=True)
class Move:
    """Take ``take`` of the shot ``source`` becomes take ``number`` of ``target``: a copy when
    ``used_by`` names a config that shows it where it is."""

    source: str
    take: int
    target: str
    number: int = 0
    used_by: str = ""

    def text(self, picks: Mapping[str, int | str]) -> str:
        """What was done, for the owner (``picks``: after the move)."""
        pick = picks.get(self.target)
        picked = ", picked" if pick == self.number else ", not shown: none is picked" if pick == NONE else ""
        kept = f" ({self.used_by} still shows it there)" if self.used_by else ""
        return f"{'copied' if self.used_by else 'moved'} take {self.take} of shot {self.source} to shot {self.target} (now take {self.number}{picked}){kept}"

    def to_json(self) -> dict[str, Any]:
        """The move as JSON."""
        return {"from": self.source, "take": self.take, "to": self.target, "new_take": self.number, "copied": bool(self.used_by)}


@dataclass(frozen=True)
class MisplacedTake:
    """A take that was not made for its shot as it is now. ``made_for``: the only shot it was made for,
    if there is one, and its ``line``; ``beats``: the ids of both beats."""

    shot: str
    take: int
    made_for: str | None
    line: str
    beats: tuple[str, ...]
    is_shown: bool
    will_move: bool
    is_copied: bool = False

    def text(self) -> str:
        """The warning, with what to do."""
        if self.will_move:
            what = f"shot {self.shot} shows take {self.take}, which" if self.is_shown else f"take {self.take} of shot {self.shot}"
            return f'{what} was made for shot {self.made_for} ("{self.line}"): run `vidgen generate move-takes` (free) to put the takes back on their shots'
        keep = f"`vidgen generate pick --shot {self.shot} --take {self.take}` keeps it{' (or --take none)' if self.is_copied else ''}"
        return f"shot {self.shot} shows take {self.take}, made with another prompt or line than the shot has now: look at it; {keep}, or make a new take"

    def to_json(self) -> dict[str, Any]:
        """The take as JSON."""
        return {"shot": self.shot, "take": self.take, "made_for": self.made_for}


@dataclass
class TakeCheck:
    """What :func:`check_takes` found: the misplaced takes that are shown or will move, the moves, the
    picks after them, and ``notes``: records that cannot be read, why takes that have another shot stay."""

    misplaced: list[MisplacedTake] = field(default_factory=list)
    moves: list[Move] = field(default_factory=list)
    picks: dict[str, int | str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def warnings(self) -> list[str]:
        """The text of every misplaced take, then the notes."""
        return [*(m.text() for m in self.misplaced), *self.notes]

    def of_shots(self, shot_ids: Collection[str]) -> list[MisplacedTake]:
        """The misplaced takes in, or made for, the beats of ``shot_ids`` (split or not)."""
        wanted = {re.sub(r"_p\d+$", "", shot_id) for shot_id in shot_ids} | set(shot_ids)
        return [m for m in self.misplaced if not wanted.isdisjoint(m.beats)]


# ----- what a take was made for ----------------------------------------------------------------------


def shot_words(project: Project) -> dict[str, ShotWords]:
    """Beat id -> the words of each beat with a ``generated_shot``, in video order."""
    from vidgen.videogen.shots import _clean, is_no_guide_workflow

    source = {beat.id: beat.text for scene in project.source_config.scenes for beat in scene.beats}
    words = {}
    for _, beat in project.beats():
        spec = beat.generated_shot
        if spec is not None:
            lines = tuple(dict.fromkeys(" ".join(text.split()) for text in (beat.text, source.get(beat.id, beat.text))))
            as_written = is_no_guide_workflow(spec)
            words[beat.id] = ShotWords(_clean(spec.prompt), lines, spec.line and not as_written, as_written)
    return words


def made_for(project: Project, beat_id: str) -> dict[str, str]:
    """What the record of a take made now for the shot of ``beat_id`` says it was made for."""
    words = shot_words(project)[beat_id]
    return {"prompt": words.prompt, "line": words.lines[0]}


def _asked(root: Path, take: Take) -> list[_Words]:
    """The words ``take`` is for: those a pick accepted it for (newest first), then those it was made
    for, else an older take's prompt. Empty: not known."""
    from vidgen.videogen.run import _record_of

    kept = take.info.get("kept_for")
    asked: list[_Words] = [words for words in (*reversed(kept if isinstance(kept, list) else []), take.info.get("made_for"))
                           if isinstance(words, Mapping) and (words.get("prompt") or words.get("line"))]
    if "made_for" in take.info:
        return asked
    for clip in (take.info.get("source"), f"{(CLIPS_DIR / str(take.info.get('key'))).as_posix()}.mp4"):
        request = _record_of(root / clip).get("request") if isinstance(clip, str) else None
        if isinstance(request, Mapping) and isinstance(request.get("prompt"), str):
            return [*asked, request["prompt"]]
    return asked


def _agreement(asked: _Words, shot: ShotWords) -> str | None:
    from vidgen.videogen.shots import SHEET_TAIL, _clean, _sentence, quoted_line

    if isinstance(asked, Mapping):
        if asked.get("prompt") != shot.prompt:
            return _OTHER
        if asked.get("line") in shot.lines:
            return _SAME
        return _OTHER if shot.says_line else _SAME_PROMPT if shot.prompt else None
    if not shot.prompt and not shot.says_line:
        return None
    sent = _clean(asked)
    if shot.is_as_written:
        return _SAME if sent == shot.prompt or sent.endswith(SHEET_TAIL + shot.prompt) else _OTHER
    has_prompt = not shot.prompt or f": {_sentence(shot.prompt)}" in sent
    has_line = not shot.says_line or any(f": {quoted_line(line)}" in sent for line in shot.lines)
    return _SAME if has_prompt and has_line else _OTHER


def _fits(asked: Iterable[_Words], shot: ShotWords) -> bool:
    return any(_agreement(words, shot) == _SAME for words in asked)


def _find_shot(asked: Sequence[_Words], beat: str, shots: Mapping[str, ShotWords], copies: Collection[str]) -> tuple[bool, str | None]:
    """Whether a take of ``beat`` is misplaced, and the only other shot it was made for (not one of the
    cold open's ``copies``, which say what their sources say); the newest words that name one decide."""
    if beat in shots and _fits(asked, shots[beat]):
        return False, None
    misplaced = True
    for words in asked:
        own = _agreement(words, shots[beat]) if beat in shots else _OTHER
        misplaced = misplaced and own == _OTHER
        others = {other: _agreement(words, said) for other, said in shots.items() if other != beat and other not in copies}
        found = [other for other, how in others.items() if how == _SAME]
        if not found and own == _OTHER:
            found = [other for other, how in others.items() if how == _SAME_PROMPT]
        if len(found) == 1:
            return True, found[0]
    return misplaced, None


# ----- which takes move ------------------------------------------------------------------------------


def _split_name(name: str, beats: Collection[str], folders: Collection[str]) -> tuple[str, str]:
    """The beat of the take folder ``name``, and ``_p<n>`` for a part of a split beat (else empty)."""
    part = re.fullmatch(r"(.+)(_p\d+)", name)
    if name not in beats and part is not None and (part[1] in beats or f"{part[1]}_p1" in folders):
        return part[1], part[2]
    return name, ""


def _takes_in(root: Path, name: str, is_shot: bool, notes: list[str]) -> list[Take]:
    """The takes in the folder ``name``. A record that cannot be read is an error in the folder of a shot;
    in another one it is added to ``notes``, and nothing is known of its takes."""
    try:
        return takes_of(root, name)
    except VidgenError as exc:
        if is_shot:
            raise
        notes.append(str(exc))
        return [Take(name, int(path.stem), path) for path in sorted((root / TAKES_DIR / name).glob("*.mp4")) if path.stem.isdigit()]


def check_takes(project: Project, placed_only: bool = False) -> TakeCheck:
    """Compare every take with the shots of ``project`` (see the module docstring); writes nothing.
    ``placed_only``: report only takes the film shows over their beats, and those that wait elsewhere
    for a beat of the film that shows no take of its own."""
    from vidgen.delivery import cold_open_sources

    root, shots = project.root, shot_words(project)
    if not shots or not (root / TAKES_DIR).is_dir() or (placed_only and not _wants_placing(project)):
        return TakeCheck()
    load_picks(root)   # refuses while moves wait to be finished
    names = [path.name for path in sorted((root / TAKES_DIR).iterdir()) if path.is_dir()]
    split = {name: _split_name(name, shots, names) for name in names}
    video_order = {beat: i for i, beat in enumerate(shots)}
    names.sort(key=lambda name: video_order.get(split[name][0], len(shots)))
    unread: list[str] = []
    takes = {(name, take.number): take for name in names for take in _takes_in(root, name, split[name][0] in shots, unread)}
    copies = cold_open_sources(project)
    asked = {key: words for key, take in takes.items() if (words := _asked(root, take))}
    placed = {key: _find_shot(words, split[key[0]][0], shots, copies) for key, words in asked.items()}
    targets = {key: only for key, (_, only) in placed.items() if only is not None}

    moves, copied, notes = _plan_moves(project, takes, asked, targets, split)
    moving = {(move.source, move.take) for move in moves}
    shown, waited_for = set(), set()
    for _, beat in project.beats():
        if beat.generated_shot is not None and (beat.generated_shot.place or not placed_only):
            here = {(take.shot, take.number) for part in _parts(root, beat.id) if (take := chosen_take(root, part)) is not None}
            shown |= here
            if not placed_only or all(key in asked and placed[key][0] for key in here):
                waited_for.add(beat.id)
    check = TakeCheck(moves=moves, notes=unread + ([] if placed_only else notes))
    for key in takes:
        if key in asked and placed[key][0] and (key in shown or (key in moving and targets[key] in waited_for)):
            own, part = split[key[0]]
            target = targets.get(key)
            line = textwrap.shorten(shots[target].lines[0], 80, placeholder="...") if target is not None else ""
            check.misplaced.append(MisplacedTake(
                *key, None if target is None else target + part, line, (own,) if target is None else (own, target), key in shown, key in moving, key in copied,
            ))
    if moves:
        check.picks = _picks_after(root, moves, takes, {key for key in asked if not placed[key][0]})
    return check


def _plan_moves(
    project: Project, takes: Mapping[_Key, Take], asked: Mapping[_Key, Sequence[_Words]], targets: Mapping[_Key, str], split: Mapping[str, tuple[str, str]],
) -> tuple[list[Move], set[_Key], list[str]]:
    """The moves of the takes with ``targets`` (a beat each), in video order; those that stay because their
    target has the same clip already (used by another config, or in the folder of no beat, as a backup is);
    and notes on takes that stay because of the folders they would share."""
    parts_of: dict[tuple[str, bool], list[str]] = {}
    for name, (beat, part) in split.items():
        parts_of.setdefault((beat, bool(part)), []).append(name)

    def goes_whole(name: str, target: str) -> bool:
        """Whether every part of the beat has a take for ``target``."""
        beat, part = split[name]
        return all(any(targets.get(key) == target for key in takes if key[0] == other) for other in parts_of[beat, bool(part)])

    moves = [Move(*key, target + split[key[0]][1]) for key, target in targets.items() if goes_whole(key[0], target)]
    if not moves:
        return [], set(), []
    moves = _with_users(project, moves, asked, split)
    beats = {beat.id for _, beat in project.beats()}
    held = {
        (move.source, move.take) for move in moves
        if (move.used_by or split[move.source][0] not in beats)
        and any(filecmp.cmp(takes[move.source, move.take].path, take.path, shallow=False) for key, take in takes.items() if key[0] == move.target)
    }
    moves = [move for move in moves if (move.source, move.take) not in held]
    notes = []
    while clashing := _whole_and_parts(project.root, moves, targets, split):
        refused = [move for move in moves if targets[move.source, move.take] in clashing]
        notes += [f"takes of shot {name} stay there: shot {target}, which they were made for, would have both whole takes and parts"
                  for name, target in dict.fromkeys((move.source, targets[move.source, move.take]) for move in refused)]
        moves = [move for move in moves if move not in refused]
    highest: dict[str, int] = {}
    for name, number in takes:
        highest[name] = max(number, highest.get(name, 0))
    for i, move in enumerate(moves):
        highest[move.target] = highest.get(move.target, 0) + 1
        moves[i] = replace(move, number=highest[move.target])
    return moves, held, notes


def _with_users(project: Project, moves: Iterable[Move], asked: Mapping[_Key, Sequence[_Words]], split: Mapping[str, tuple[str, str]]) -> list[Move]:
    """``moves`` with the config or variant of the project folder that uses each take where it is: it
    has the take's shot, or names the file (a ``video_clip`` scene; then also ``project`` itself)."""
    from vidgen.delivery import cold_open_sources
    from vidgen.tts.cache import projects_in_folder

    users = []
    for user in projects_in_folder(project):
        label = user.config_file.name + (f" (variant {user.variant})" if user.variant else "")
        is_this = (user.config_file, user.variant) == (project.config_file, project.variant)
        users.append((label, {} if is_this else shot_words(user), cold_open_sources(user), str(user.config.model_dump())))

    def used_by(key: _Key) -> str:
        beat = split[key[0]][0]
        clip = f"{TAKES_DIR.as_posix()}/{key[0]}/{key[1]}.mp4"
        return next((label for label, shots, copies, config in users if clip in config or (beat in shots and not _find_shot(asked[key], beat, shots, copies)[0])), "")

    return [replace(move, used_by=used_by((move.source, move.take))) for move in moves]


def _whole_and_parts(root: Path, moves: Iterable[Move], targets: Mapping[_Key, str], split: Mapping[str, tuple[str, str]]) -> set[str]:
    """The target beats that would have both a folder of whole takes and folders of parts after ``moves``."""
    moves = list(moves)
    leaving = {f"{move.source}/{move.take}{end}" for move in moves if not move.used_by for end in (".mp4", ".json", ".contact.png")}
    filled = {(targets[move.source, move.take], bool(split[move.source][1])) for move in moves}
    filled |= {(beat, bool(part)) for name, (beat, part) in split.items() if any(f"{name}/{path.name}" not in leaving for path in (root / TAKES_DIR / name).iterdir())}
    return {target for target, _ in filled if (target, True) in filled and (target, False) in filled} & {targets[move.source, move.take] for move in moves}


def _picks_after(root: Path, moves: list[Move], takes: Mapping[_Key, Take], fitting: Collection[_Key]) -> dict[str, int | str]:
    """The picks after ``moves``. A pick goes with its take, ``none`` only when all takes of the shot
    go to one other. A shot that shows a take made for it (``fitting``) keeps showing it; any other
    shows the take that comes. A pick is added only where the newest take would not be the one shown."""
    before = load_picks(root)
    after = dict(before)
    leaving = {(move.source, move.take) for move in moves if not move.used_by}
    for name in dict.fromkeys(move.source for move in moves):
        numbers = {key for key in takes if key[0] == name}
        goes_to = {move.target for move in moves if move.source == name}
        pick = before.get(name)
        if any(key == (name, pick) for key in leaving) or (pick == NONE and numbers <= leaving and len(goes_to) == 1):
            del after[name]
    for target in dict.fromkeys(move.target for move in moves):
        coming = [move for move in moves if move.target == target]
        now = chosen_take(root, target)
        if now is not None and (target, now.number) in fitting and (target, now.number) not in leaving:
            wanted = now.number
        elif after.get(target) == NONE:
            continue
        elif all(before.get(move.source) == NONE and {key for key in takes if key[0] == move.source} <= {(m.source, m.take) for m in coming} for move in coming):
            after[target] = NONE
            continue
        else:
            arriving = [replace(takes[move.source, move.take], number=move.number) for move in coming]
            shown = [move.number for move in coming if (take := chosen_take(root, move.source)) is not None and take.number == move.take]
            shown = shown or [take.number for take in showable_takes(arriving)]
            if not shown:
                continue
            wanted = shown[-1]
        final = [take for key, take in takes.items() if key[0] == target and key not in leaving]
        final += [replace(takes[move.source, move.take], number=move.number) for move in coming]
        newest = showable_takes(final)
        was_picked = any(move.number == wanted and before.get(move.source) == move.take for move in coming)
        if was_picked or target in after or not newest or newest[-1].number != wanted:
            after[target] = wanted
    return after


# ----- moving ----------------------------------------------------------------------------------------


def move_takes(project: Project, out: Callable[[str], None] = print) -> tuple[list[Move], TakeCheck]:
    """``vidgen generate move-takes`` (free): finish an interrupted run, then move or copy every take
    made for one other shot to it, with its pick. Returns the moves and what is misplaced after them."""
    with paid_run_lock(project):
        done = _finish_moves(project.root, out)
        check = check_takes(project)
        if check.moves:
            record = {"moves": [asdict(move) for move in check.moves], "picks": check.picks}
            write_text_atomic(project.root / TAKES_DIR / MOVES_NAME, json.dumps(record, indent=1) + "\n")
            done += _finish_moves(project.root, out)
            check = check_takes(project)
        return done, check


def _finish_moves(root: Path, out: Callable[[str], None]) -> list[Move]:
    """Make the moves in ``takes/moves.json`` (none without it), also those an interrupted run left."""
    path = root / TAKES_DIR / MOVES_NAME
    if not path.is_file():
        return []
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        moves, picks = [Move(**move) for move in record["moves"]], dict(record["picks"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise VidgenError(f"cannot read {path}: {exc}") from None
    for move in moves:
        _move_files(root, move)
    write_picks(root, picks)
    renamed = {(move.source, move.take): move for move in moves if not move.used_by}
    for folder in [folder for folder in (root / TAKES_DIR).iterdir() if folder.is_dir()]:
        for take in takes_of(root, folder.name, skip_unreadable=True):
            continued = take.info.get("continues")
            if not isinstance(continued, Mapping):
                continue
            followed = renamed.get((continued.get("shot", ""), continued.get("take", 0)))
            if followed is not None:
                take.info["continues"] = {**continued, "shot": followed.target, "take": followed.number}
                _write_record(take)
    # an empty folder of a split beat would pass for one of whole takes
    for name in {name for move in moves for name in (move.source, re.sub(r"_p\d+$", "", move.target))}:
        folder = root / TAKES_DIR / name
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    remove_file(path)
    for move in moves:
        out(move.text(picks))
    return moves


def _move_files(root: Path, move: Move) -> None:
    """Move or copy the files of one take, its clip last; again after an interruption at any point."""
    take = next((take for take in takes_of(root, move.source) if take.number == move.take), None)
    old = root / TAKES_DIR / move.source / f"{move.take}.mp4"
    if take is not None:
        new = Take(move.target, move.number, root / TAKES_DIR / move.target / f"{move.number}.mp4", {**take.info, "shot": move.target, "take": move.number})
        _write_record(new)
        for source, target in ((take.contact, new.contact), (take.path, new.path)):
            if source.is_file() and move.used_by:
                write_bytes_atomic(target, source.read_bytes())
            elif source.is_file():
                replace_file(source, target)
    if not move.used_by:
        remove_file(old.with_suffix(".json"))


# ----- for the commands ------------------------------------------------------------------------------


def take_warnings(project: Project) -> list[str]:
    """What ``vidgen validate`` and a render say about the takes the film shows (none for a draft)."""
    try:
        return check_takes(project, placed_only=True).warnings
    except VidgenError as exc:
        return [str(exc)]


def accept_pick(project: Project, shot_id: str) -> None:
    """Record that the take picked for ``shot_id`` is for the shot's words as they are now (``kept_for``),
    unless it was made or kept for them: it is then no longer reported. Earlier words stay, so configs
    and variants that share the take can each keep it."""
    shots, pick = shot_words(project), load_picks(project.root).get(shot_id)
    words = shots.get(_split_name(shot_id, shots, ())[0])
    take = next((take for take in takes_of(project.root, shot_id) if take.number == pick), None)
    if words is None or take is None:
        return
    if not _fits(_asked(project.root, take), words):
        kept = take.info.get("kept_for")
        take.info["kept_for"] = [*(kept if isinstance(kept, list) else []), {"prompt": words.prompt, "line": words.lines[-1]}]
        _write_record(take)


__all__ = ["MisplacedTake", "Move", "ShotWords", "TakeCheck", "accept_pick", "check_takes", "made_for", "move_takes", "shot_words", "take_warnings"]
