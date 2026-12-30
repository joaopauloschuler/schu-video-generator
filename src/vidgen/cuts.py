"""Cuts: a shorter video made of chosen scenes and beats of a longer one.

A config's ``cut:`` (usually in a variant: one variant per Short or teaser) lists the scenes to
show, in order, each whole or with some of its beats, and what changes in this cut: a scene's
``params`` (merged like a set's: characters, props and layers by name), any other scene key, and
beats by id (``cut.beats``). A ``hook`` adds the ``hook`` overlay (a big caption over the first
seconds) and an ``end_card`` a card at the end. :func:`apply_cut` rewrites the raw config before
it is validated, so everything after it (sets, audio, rendering, lint) sees an ordinary config.

Beats keep their ids (a beat without an ``id`` gets the one it has in the full video,
``<scene>_b<n>``), so a cut reuses the full video's narration audio. A scene with only some of its
beats also gets their places in the full video (:class:`~vidgen.config.CutPlaces`), so each kept
beat shows what it shows there. Each kept scene keeps the
music it has in the full video: the cues (:func:`_cut_cues`) and the theme (:func:`_keep_theme`).
"""

from __future__ import annotations

import copy
import difflib
import itertools
import re
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from vidgen.config import CUT_PLACES_KEY, THUMBNAIL_DESIGN_KEYS, CutConfig, CutEndCard, CutPlaces, CutScene
from vidgen.data_files import DATA_FILE_KEYS
from vidgen.errors import Problem, VidgenError
from vidgen.includes import Origin, entry_names

#: Stage params whose list entries a cut's ``params`` changes by name (like a set's).
NAMED_LISTS = ("characters", "props", "layers")
#: The key of a ``characters`` / ``props`` / ``layers`` entry in a cut's ``params`` that leaves
#: the scene's entry of that name out of the cut (``{name: visitor, drop: true}``); also of a
#: scene overlay in a cut entry's ``overlays`` (``overlays: {readout: {drop: true}}``).
DROP = "drop"
#: The id of the overlay a cut's ``hook`` adds.
HOOK_ID = "hook"


def merge_params(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """A scene's ``params`` with a cut's changes: mappings merge key by key (recursively),
    ``characters`` / ``props`` / ``layers`` entries named like one of the scene's change it (its
    keys win; others are added; ``drop: true`` leaves the scene's entry of that name out; an
    empty list clears them), anything else is replaced."""
    merged = copy.deepcopy(dict(base))
    for key, value in override.items():
        before = merged.get(key)
        if isinstance(value, Mapping) and isinstance(before, Mapping):
            merged[key] = merge_params(before, value)
        elif key in NAMED_LISTS and isinstance(value, list) and isinstance(before, list) and value:
            merged[key] = _merge_named(key, before, value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _merge_named(key: str, base: list[Any], override: list[Any]) -> list[Any]:
    out = copy.deepcopy(base)
    names = {name: j for j, name in enumerate(entry_names(key, base)) if name is not None}
    dropped: set[int] = set()
    for entry, name in zip(override, entry_names(key, override)):
        j = names.get(name) if name is not None else None
        if isinstance(entry, Mapping) and entry.get(DROP) is True:   # left out of this cut
            if j is not None:
                dropped.add(j)
            continue
        if j is not None and isinstance(out[j], Mapping) and isinstance(entry, Mapping):
            out[j] = merge_params(out[j], entry)
        elif j is not None and isinstance(entry, Mapping):
            out[j] = copy.deepcopy(dict(entry))
        else:
            out.append(copy.deepcopy(entry))
    return [entry for j, entry in enumerate(out) if j not in dropped]


def _merge(base: Any, override: Any) -> Any:
    """Mappings merged key by key (recursively); anything else replaced."""
    if isinstance(base, Mapping) and isinstance(override, Mapping):
        out = copy.deepcopy(dict(base))
        for key, value in override.items():
            out[key] = _merge(out.get(key), value)
        return out
    return copy.deepcopy(override)


def _with_beat_ids(scene: dict[str, Any]) -> dict[str, Any]:
    """``scene`` with every beat's id written out (``<scene id>_b<n>`` where it has none), so
    the beats keep their ids (and audio) whatever the cut keeps or renames."""
    beats = scene.get("beats")
    if not isinstance(beats, list):
        return scene
    filled = []
    for n, beat in enumerate(beats, start=1):
        if isinstance(beat, Mapping) and beat.get("id") is None:
            beat = {**beat, "id": f"{scene['id']}_b{n}"}
        filled.append(beat)
    return {**scene, "beats": filled}


def _unknown(kind: str, name: str, known: Sequence[str]) -> str:
    close = difflib.get_close_matches(name, list(known), n=1, cutoff=0.6)
    hint = f"; did you mean '{close[0]}'?" if close else ""
    return f"unknown {kind} '{name}'{hint} ({kind}s: {', '.join(known) or 'none'})"


def _listed_beats(scene: Mapping[str, Any]) -> list[Any]:
    """The raw scene's ``beats``; empty when they are no list (the config check reports it)."""
    beats = scene.get("beats")
    return beats if isinstance(beats, list) else []


def _beat_ids(scene: Mapping[str, Any]) -> list[Any]:
    """The written ids of the raw scene's beats."""
    return [beat.get("id") for beat in _listed_beats(scene) if isinstance(beat, Mapping)]


def _replaces_list(params: Any) -> bool:
    """Whether a cut's ``params`` give a list other than the :data:`NAMED_LISTS`, at any depth."""
    if not isinstance(params, Mapping):
        return False
    return any(isinstance(value, list) or _replaces_list(value) for key, value in params.items() if key not in NAMED_LISTS)


def _select_beats(scene: dict[str, Any], entry: CutScene, where: str, problems: list[Problem]) -> CutPlaces | None:
    """Keep the beats ``entry.beats`` names (in place); their places in the full video, ``None``
    when they are all its beats in order."""
    if entry.beats is None:
        return None
    beats = [b for b in _listed_beats(scene) if isinstance(b, Mapping)]
    ids = [str(b.get("id")) for b in beats]
    if not beats:
        problems.append(Problem(f"{where}.beats", f"scene '{entry.scene}' has no beats to choose from"))
        return None
    if isinstance(entry.beats, list):
        missing = [b for b in entry.beats if b not in ids]
        for name in missing:
            problems.append(Problem(f"{where}.beats", _unknown("beat", name, ids).replace("beats:", f"beats of scene '{entry.scene}':")))
        if len(set(entry.beats)) != len(entry.beats):
            problems.append(Problem(f"{where}.beats", "a beat is listed twice"))
        if missing or not entry.beats:
            return None
        return _keep_beats(scene, beats, [ids.index(b) for b in entry.beats])
    first = ids.index(entry.beats.from_) if entry.beats.from_ in ids else None
    last = ids.index(entry.beats.to) if entry.beats.to in ids else None
    for key, name, found in (("from", entry.beats.from_, first), ("to", entry.beats.to, last)):
        if name is not None and found is None:
            problems.append(Problem(f"{where}.beats.{key}", _unknown("beat", name, ids)))
    first = 0 if first is None else first
    last = len(beats) - 1 if last is None else last
    if last < first:
        problems.append(Problem(f"{where}.beats", f"'to' ({ids[last]}) comes before 'from' ({ids[first]})"))
        return None
    return _keep_beats(scene, beats, range(first, last + 1))


def _keep_beats(scene: dict[str, Any], beats: Sequence[Any], kept: Sequence[int]) -> CutPlaces | None:
    """Give ``scene`` (in place) those of its ``beats`` at the places ``kept``."""
    scene["beats"] = [beats[place] for place in kept]
    if list(kept) == list(range(len(beats))):
        return None
    given = (beat.get("reveals") for beat in beats)
    reveals = tuple(count if isinstance(count, int) and not isinstance(count, bool) else None for count in given)   # the config check reports others
    return CutPlaces(tuple(kept), len(beats), reveals if any(count is not None for count in reveals) else ())


def _count_starts(scene: dict[str, Any], full: Mapping[str, Any], own: Mapping[str, Any], where: str, problems: list[Problem]) -> None:
    """Count (in place) the ``start:`` of the beats kept of ``full``'s from the first of them, unless that
    is the scene's own first or ``own`` (the cut's changes by beat id) gives the beat a ``start``: one that
    ``own`` gives the first moves the others with it; a ``pause``
    that a left-out beat followed and now a beat with a ``start`` does goes. The scene's ``duration`` is
    counted the same way, and goes when the cut leaves out the scene's last beat, or beats after which no
    ``start`` says where in the scene the others are."""
    ids = _beat_ids(full)
    beats = [dict(beat) for beat in _listed_beats(scene)]
    places = [ids.index(beat.get("id")) for beat in beats]
    timed = [beat for beat in beats if _is_seconds(beat.get("start")) and "start" not in (own.get(beat.get("id")) or {})]
    first = beats[0].get("start") if beats else None
    own_first = (own.get(beats[0]["id"]) or {}).get("start") if beats else None
    moved = first - (own_first if _is_seconds(own_first) else 0) if places[:1] != [0] and _is_seconds(first) else 0
    gap = max((k for k, place in enumerate(places) if place != (places[k - 1] + 1 if k else 0)), default=None)   # the last beat after one left out
    is_placed = gap is None or (any(beat.get("start") is not None for beat in beats[gap:]) and (places[0] == 0 or _is_seconds(first)))
    if places[-1:] != [len(ids) - 1] or not is_placed:
        scene.pop("duration", None)
    elif _is_seconds(scene.get("duration")):
        scene["duration"] = round(scene["duration"] - moved, 6)
    if timed and places[0] > 0:
        if not _is_seconds(first):
            problems.append(Problem(f"{where}.beats", f"beat '{timed[0]['id']}' has start: {timed[0]['start']:g}, a second of the whole scene, and the cut's first beat "
                                    f"'{beats[0]['id']}' has none to count it from; give '{beats[0]['id']}' a start: in the scene, or '{timed[0]['id']}' its own in cut.beats"))
            return
        if any(beat["start"] < first for beat in timed):
            problems.append(Problem(f"{where}.beats", f"beats with a start: keep their order; '{beats[0]['id']}' is not the first of those listed"))
            return
        for beat in timed:
            beat["start"] = round(beat["start"] - moved, 6)
    for before, beat, place, following in zip(beats, beats[1:], places, places[1:]):
        if beat.get("start") is not None and following != place + 1:
            before.pop("pause", None)
    scene["beats"] = beats


def _is_seconds(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _drop_overlays(scene: dict[str, Any]) -> None:
    """Leave out (in place) the scene's overlays a cut marks ``{drop: true}`` (e.g. one timed on
    a beat the cut leaves out)."""
    overlays = scene.get("overlays")
    if isinstance(overlays, Mapping):
        scene["overlays"] = {k: v for k, v in overlays.items() if not (isinstance(v, Mapping) and v.get(DROP) is True)}


def _end_card(data: Mapping[str, Any], spec: str | CutEndCard) -> dict[str, Any]:
    card = CutEndCard(text=spec) if isinstance(spec, str) else spec
    title = card.title or str(data.get("title") or "")
    params: dict[str, Any] = {"title": title, "lines": [card.text]} if card.type == "end_card" else {"text": title, "subtitle": card.text}
    scene: dict[str, Any] = {"id": card.id, "type": card.type, "params": merge_params(params, card.params), "duration": card.seconds}
    if card.transition is not None:
        scene["transition"] = copy.deepcopy(card.transition)
    return scene


def _hook(spec: str | Mapping[str, Any]) -> dict[str, Any]:
    options = {"text": spec} if isinstance(spec, str) else dict(spec)
    return {"type": HOOK_ID, "id": HOOK_ID, **options}


def _moved_origins(origins: Mapping[str, Origin], sources: Sequence[int | None]) -> dict[str, Origin]:
    """``origins`` with the locations under ``scenes[i]`` moved to where scene ``i`` is in the
    cut (``sources[j]`` is the full video's index of the cut's scene ``j``; scenes left out lose
    theirs)."""
    pattern = re.compile(r"^scenes\[(\d+)\](.*)$")
    out: dict[str, Origin] = {}
    for key, origin in origins.items():
        match = pattern.match(key)
        if match is None:
            out[key] = origin
            continue
        for j, i in enumerate(sources):
            if i == int(match[1]):
                out[f"scenes[{j}]{match[2]}"] = origin
    return out


def _cut_cues(music: Any, ids: Sequence[Any], sources: Sequence[int], names: Sequence[Any], end_card: bool) -> Any:
    """The raw ``music:`` of a cut whose scene ``j`` (id ``names[j]``) is scene ``sources[j]`` of
    the full video (scene ids ``ids``): each cue with a ``from`` / ``to`` once per run of
    neighbouring scenes it plays over in the full video, cues left without a scene dropped. A cue
    at the end of the cut plays on under the end card. ``music`` itself when a cue names an
    unknown scene or a reversed range (the config check reports it)."""
    cues = music if isinstance(music, list) else [music]
    out: list[Any] = []
    for cue in cues:
        start, stop = (cue.get("from"), cue.get("to")) if isinstance(cue, Mapping) else (None, None)
        if start is None and stop is None:   # over the whole cut
            out.append(cue)
            continue
        if any(name is not None and name not in ids for name in (start, stop)):
            return music
        first = 0 if start is None else ids.index(start)
        last = len(ids) - 1 if stop is None else ids.index(stop)
        if first > last:
            return music
        for covered, group in itertools.groupby(range(len(sources)), key=lambda j: first <= sources[j] <= last):
            if not covered:
                continue
            run = list(group)
            span = {key: value for key, value in cue.items() if key not in ("from", "to")}
            if start is not None or run[0] > 0:
                span["from"] = names[run[0]]
            if run[-1] < len(sources) - 1 or (stop is not None and not end_card):
                span["to"] = names[run[-1]]
            out.append(span)
    if isinstance(music, list) or len(out) > 1:
        return out
    return out[0] if out else None


def _theme_after(music: Any, playing: dict[str, Any] | None) -> dict[str, Any] | None:
    """The theme (``{theme, variation}``) that plays in a scene with the raw ``music:`` value
    ``music`` when ``playing`` plays before it."""
    if music is False or (isinstance(music, Mapping) and music.get("theme") is False):
        return None
    if isinstance(music, str):
        return {"theme": music}
    if isinstance(music, Mapping) and music.get("theme") is not None:
        return {key: music[key] for key in ("theme", "variation") if music.get(key) is not None}
    return playing


def _themes(scenes: Sequence[Any]) -> list[dict[str, Any] | None]:
    """The theme that plays in each of the raw ``scenes``."""
    out: list[dict[str, Any] | None] = []
    playing: dict[str, Any] | None = None
    for scene in scenes:
        playing = _theme_after(scene.get("music") if isinstance(scene, Mapping) else None, playing)
        out.append(playing)
    return out


def _keep_theme(scene: dict[str, Any], wanted: dict[str, Any] | None, playing: dict[str, Any] | None) -> None:
    """Make (in place) a scene of a cut that neither names nor stops a theme play ``wanted``, its
    theme in the full video, where the cut's scenes before it leave ``playing``."""
    music = scene.get("music")
    unnamed: dict[str, Any] = {}
    if wanted == playing or _theme_after(music, unnamed) is not unnamed:
        return
    # Not `music: false`: that would also silence the scene's music cue and motifs.
    scene["music"] = {**(music if isinstance(music, Mapping) else {}), **(wanted or {"theme": False})}


def _cut_thumbnail(
    thumbnail: Any, own: Mapping[str, Any] | None, full: Sequence[Any], ids: Sequence[Any], chosen: Sequence[dict[str, Any]], sources: Sequence[int],
) -> Any:
    """The raw ``thumbnail:`` of a cut: a frame thumbnail follows its scene and beat into the cut;
    a variant (``own``: its overrides) has none when the cut leaves them out, and only its own
    title card when it gives one. ``thumbnail`` itself when it names nothing of the full video's
    scenes ``full`` (their ids: ``ids``; the config check reports it) or the variant names the
    scene or beat."""
    given = (own or {}).get("thumbnail")
    if not isinstance(thumbnail, Mapping) or (isinstance(given, Mapping) and given.keys() & {"scene", "beat"}):
        return thumbnail
    if thumbnail.get("scene") is None or thumbnail["scene"] not in ids:
        return thumbnail
    if isinstance(given, Mapping) and given.keys() & set(THUMBNAIL_DESIGN_KEYS):
        return given
    source = ids.index(thumbnail["scene"])
    copies = [scene for scene, i in zip(chosen, sources) if i == source]
    moved = dict(thumbnail)
    beat = thumbnail.get("beat")
    if beat is not None:
        beats = _beat_ids(_with_beat_ids(full[source]))
        if isinstance(beat, int) and 1 <= beat <= len(beats):
            beat = moved["beat"] = beats[beat - 1]
        if beat not in beats:
            return thumbnail
        copies = [scene for scene in copies if beat in _beat_ids(scene)]
    if not copies:
        return thumbnail if own is None else None
    if all(scene["id"] != thumbnail["scene"] for scene in copies):
        moved["scene"] = copies[0]["id"]
    return moved


def cut_warnings(project: Any) -> list[str]:
    """What ``vidgen validate`` warns about a variant's cut: the video's frame thumbnail is not
    used, because the cut leaves its scene or beat out."""
    config, thumbnail = project.config, project.base_config.thumbnail
    if project.variant is None or config.cut is None or config.thumbnail is not None or thumbnail is None:
        return []
    if project.base_config.variants[project.variant].get("thumbnail", {}) is None:   # the variant wants none
        return []
    what = f"scene '{thumbnail.scene}'" + ("" if thumbnail.beat is None else f", beat {thumbnail.beat}")
    return [f"thumbnail: the cut leaves out {what}, so this variant has no thumbnail; give it its own (thumbnail: {{scene: ID, beat: ID}} or {{title: TEXT}})"]


def shorts_warnings(project: Any) -> list[str]:
    """What ``vidgen validate`` warns about a Short (``shorts:``): a format that is not portrait,
    and a planned length (with the narration audio there is) over ``max_seconds``, unless a
    ``length:`` with a smaller maximum is what it is over
    (:func:`vidgen.video_length.length_warnings` says that)."""
    from vidgen.scales import frame_orientation
    from vidgen.video_length import planned_length

    zones = project.config.shorts_zones
    if zones is None:
        return []
    out = []
    fmt = project.config.format
    if frame_orientation(fmt.width, fmt.height) != "portrait":
        out.append(f"shorts: the format is {fmt.width}x{fmt.height}; a Short is vertical (format: {{width: 1080, height: 1920}})")
    limits = project.config.length_limits
    if limits is not None and limits.max < zones.max_seconds:
        return out
    seconds = planned_length(project).seconds
    if seconds is not None and seconds > zones.max_seconds + 1e-6:
        out.append(f"shorts: the video is planned {seconds:.1f} s long, over its {zones.max_seconds:g} s (max_seconds); leave out beats or scenes")
    return out


def apply_cut(data: Any, origins: Mapping[str, Origin] | None = None, *, own: Mapping[str, Any] | None = None) -> tuple[Any, dict[str, Origin]]:
    """``data`` (a raw config) with its ``cut:`` applied: its scenes replaced by the cut's
    (whole or some beats, with the cut's changes), the beats changed by ``cut.beats``, the hook
    overlay added and the end card appended; ``origins`` moved with the scenes. The full video's
    ``music`` cues, scene themes, ``carry`` and frame ``thumbnail`` are fitted to the scenes kept,
    except what the variant gives itself (``own``: its overrides, already merged into ``data``).
    The full video's ``length`` is not that of a variant's own cut.
    A scene with only some of its beats holds a :class:`~vidgen.config.CutPlaces` under ``_cut_places``.
    Unchanged when there is no cut, or when ``cut:`` is malformed (the config check reports it).
    Raises :class:`VidgenError` (problems at ``cut...``) for a scene or beat the video does not have."""
    origins = dict(origins or {})
    if not isinstance(data, Mapping) or data.get("cut") is None or not isinstance(data.get("scenes"), list):
        return data, origins
    try:
        cut = CutConfig.model_validate(data["cut"])
    except ValidationError:
        return data, origins
    scenes = [s for s in data["scenes"] if isinstance(s, Mapping) and isinstance(s.get("id"), str)]
    index = {str(s["id"]): i for i, s in enumerate(data["scenes"]) if isinstance(s, Mapping) and isinstance(s.get("id"), str)}
    problems: list[Problem] = []
    chosen: list[dict[str, Any]] = []
    sources: list[int] = []
    own_music = own["music"] if own is not None and "music" in own else {}
    inherits_range = isinstance(own_music, Mapping) and not own_music.keys() & {"from", "to"}
    inherits_music = inherits_range and not own_music.keys() & {"source", "compose"}
    themes = _themes(data["scenes"])
    playing: dict[str, Any] | None = None
    for k, raw in enumerate(cut.scenes):
        where = f"cut.scenes[{k}]"
        entry = CutScene(scene=raw) if isinstance(raw, str) else raw
        if entry.scene not in index:
            problems.append(Problem(where if isinstance(raw, str) else f"{where}.scene", _unknown("scene", entry.scene, [str(s["id"]) for s in scenes])))
            continue
        source = index[entry.scene]
        changes = entry.model_extra or {}
        scene = _with_beat_ids(copy.deepcopy(dict(data["scenes"][source])))
        if not chosen:   # the way into the cut's first scene came from a scene not in the cut
            scene.pop("transition", None)
        if not sources or sources[-1] != source - 1:   # it carries objects of the scene before it
            scene.pop("carry", None)
        full = dict(scene)
        places = _select_beats(scene, entry, where, problems)
        if places is not None:
            _count_starts(scene, full, cut.beats, where, problems)
        # a cut that gives the scene lists of its own (items, values, other rows of a CSV file) has fitted them to the beats it keeps
        given = changes.get("params")
        own_lists = _replaces_list(given) or (scene.get("type") in DATA_FILE_KEYS and isinstance(given, Mapping) and given.get("data") is not None)
        if places is not None and changes.get("type", scene.get("type")) == scene.get("type") and not own_lists:
            scene[CUT_PLACES_KEY] = places
        for key, value in changes.items():
            if key == "params" and isinstance(value, Mapping) and isinstance(scene.get("params"), Mapping):
                scene["params"] = merge_params(scene["params"], value)
            else:
                scene[key] = _merge(scene.get(key), value)
        _drop_overlays(scene)
        if inherits_music and (themes[source] is not None or "music" not in changes):
            _keep_theme(scene, themes[source], playing)
        playing = _theme_after(scene.get("music"), playing)
        chosen.append(scene)
        sources.append(source)
    seen: dict[str, int] = {}
    for j, scene in enumerate(chosen):
        sid = str(scene.get("id"))
        if sid in seen:
            problems.append(Problem(f"cut.scenes[{j}]", f"scene id '{sid}' comes twice in the cut; give the second one another id (id: {sid}_2)"))
        seen[sid] = j
    beats: dict[str, dict[str, Any]] = {}
    for scene in chosen:
        for beat in _listed_beats(scene):
            if isinstance(beat, Mapping):
                if str(beat.get("id")) in beats:
                    problems.append(Problem("cut.scenes", f"beat '{beat.get('id')}' is shown twice in the cut (beat ids must be unique)"))
                beats[str(beat.get("id"))] = beat  # type: ignore[assignment]
    for beat_id, change in cut.beats.items():
        if beat_id not in beats:
            problems.append(Problem(f"cut.beats.{beat_id}", _unknown("beat", beat_id, list(beats)).replace("beats:", "beats of the cut:")))
    if problems:
        lines = ["invalid cut", *(f"  {p}" for p in problems)]
        raise VidgenError("\n".join(lines), problems=problems)
    for scene in chosen:
        if isinstance(scene.get("beats"), list):
            scene["beats"] = [_merge(b, cut.beats[b["id"]]) if isinstance(b, Mapping) and b.get("id") in cut.beats else b for b in scene["beats"]]
    out = {**data, "scenes": chosen}
    ids = [s.get("id") if isinstance(s, Mapping) else None for s in data["scenes"]]
    if inherits_range and "music" in data:
        out["music"] = _cut_cues(data["music"], ids, sources, [s.get("id") for s in chosen], cut.end_card is not None)
        if out["music"] is None and not inherits_music:   # the variant's own source: over the whole cut
            out["music"] = {key: value for key, value in data["music"].items() if key not in ("from", "to")}
    if "thumbnail" in data:
        out["thumbnail"] = _cut_thumbnail(data["thumbnail"], own, data["scenes"], ids, chosen, sources)
    if own is not None and own.get("cut") is not None and "length" not in own:
        out.pop("length", None)
    if cut.end_card is not None:
        out["scenes"] = [*chosen, _end_card(data, cut.end_card)]
    if cut.hook is not None:
        overlays = data.get("overlays") if isinstance(data.get("overlays"), list) else []
        out["overlays"] = [*overlays, _hook(cut.hook)]
    return out, _moved_origins(origins, sources)
