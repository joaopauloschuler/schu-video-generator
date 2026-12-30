"""A ``web`` scene's frames as a clip, reused while nothing that draws them changed."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from vidgen.browser.frames_clip import (
    PROGRESS_SECONDS,
    FrameProgress,
    FramesClipWriter,
    clip_serves,
    duration_text,
    join_frames_clips,
    seconds_text,
)
from vidgen.errors import VidgenError
from vidgen.fileio import write_text_atomic
from vidgen.web.asked_fonts import AskedFonts
from vidgen.web.entry import WebEntry, entry_of, entry_path
from vidgen.web.inputs import design_width_of, page_shape
from vidgen.web.loaded import current_loaded, read_record, record_path
from vidgen.web.music import helper_digest, payload_digest
from vidgen.web.flights import helper_digest as flight_helper_digest
from vidgen.web.orbits import helper_digest as orbit_helper_digest
from vidgen.web.page import WebPage, engine_id, layout_digest
from vidgen.web.split import JoinCheck, PartsState, is_split, part_path, part_ranges, remove_parts, run_parts, settled_picture
from vidgen.web.voice import helper_digest as voice_helper_digest

log = logging.getLogger("vidgen.web")
#: Version of a clip's inputs (2: the theme, ``data``, beats and the files the page loaded; 3:
#: the video's shape and frames with alpha).
CLIP_VERSION = 3


def scene_data(params: Any) -> dict[str, Any]:
    """The ``data:`` values of a ``web`` scene's params (a model or a mapping), ``{}`` when unset."""
    data = params.get("data") if isinstance(params, Mapping) else getattr(params, "data", None)
    return dict(data or {})


def clip_inputs(root: Path, entry: WebEntry, *, scene_id: str, size: tuple[int, int], fps: int, frames: int,
                theme: Mapping[str, Any] | None = None, data: Mapping[str, Any] | None = None,
                beats: Sequence[Mapping[str, Any]] = (), shape: Mapping[str, Any] | None = None,
                design_width: int | None = None, music: Mapping[str, Any] | None = None,
                orbits: Mapping[str, Any] | None = None, film: Mapping[str, Any] | None = None,
                voice: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """What the clip is drawn from (stored in its record): the entry and its file's SHA-256,
    the size (the frames' pixels; the page's window too unless ``design_width`` gives its width
    in CSS pixels: then ``design_width`` is among the inputs, and left out otherwise so
    that the keys of clips without it stay as they were), frame rate and frame count, what the page is given (theme,
    data, beats, the video's shape: aspect, orientation, frame size, region), that the frames
    keep their alpha, and vidgen's page files and Playwright version. The other files the page loads are checked
    from the record (:func:`loaded_changed`). ``music`` (``ctx.music``): with it the
    inputs name its SHA-256 and the music helper's; without it they leave ``music`` out, so the
    keys of clips without music data stay as they were. ``orbits`` (``ctx.orbits``) the same way; when it
    carries flights (``orbits.flights``, ``ctx.flight``) the flight helper's SHA-256 too. ``film``
    (``ctx.film``): its SHA-256, left out without it. ``voice`` (``ctx.voice``): as ``music``."""
    path = entry_path(root, entry, scene_id)
    return {
        **({} if design_width is None else {"design_width": design_width}),
        **({} if music is None else {"music": {"data": payload_digest(music), "helper": helper_digest()}}),
        **({} if orbits is None else {"orbits": {"data": payload_digest(orbits), "helper": orbit_helper_digest(),
                                                  **({"flight_helper": flight_helper_digest()} if "flights" in orbits else {})}}),
        **({} if film is None else {"film": payload_digest(film)}),
        **({} if voice is None else {"voice": {"data": payload_digest(voice), "helper": voice_helper_digest()}}),
        "version": CLIP_VERSION, "engine": engine_id(), "scene": scene_id, "kind": entry.kind, "path": entry.posix,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "width": size[0], "height": size[1], "fps": fps, "frames": frames,
        "theme": dict(theme) if theme is not None else None, "data": dict(data or {}), "beats": [dict(b) for b in beats],
        "shape": dict(shape) if shape is not None else page_shape(size), "alpha": True,
    }


def loaded_changed(root: Path, loaded: Mapping[str, str | None]) -> list[str]:
    """The files of a record's ``loaded`` map that differ now (edited, created or removed)."""
    now = current_loaded(root, loaded)
    return [rel for rel in now if now[rel] != loaded[rel]]


def _clip_key(root: Path, scene_id: str, params: Any, *, size: tuple[int, int], fps: int, frames: int,
              theme: Mapping[str, Any] | None, beats: Sequence[Mapping[str, Any]],
              shape: Mapping[str, Any] | None, music: Mapping[str, Any] | None = None,
              orbits: Mapping[str, Any] | None = None, film: Mapping[str, Any] | None = None,
              draw_mode: str | None = None, voice: Mapping[str, Any] | None = None) -> tuple[WebEntry, dict[str, Any], dict[str, Any], str]:
    """The entry, ``data``, inputs (:func:`clip_inputs`, with ``draw_mode`` when one is given) and key of a scene's clip."""
    entry = entry_of(params)
    data = scene_data(params)
    shape = dict(shape) if shape is not None else page_shape(size)
    inputs = clip_inputs(root, entry, scene_id=scene_id, size=size, fps=fps, frames=frames, theme=theme, data=data, beats=beats,
                         shape=shape, design_width=design_width_of(params), music=music, orbits=orbits, film=film, voice=voice)
    if draw_mode is not None:
        inputs["draw_mode"] = draw_mode
    key = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return entry, data, inputs, key


def layout_record_path(folder: Path, scene_id: str) -> Path:
    """Where the page's layout readings beside a scene's clip are kept: ``<scene_id>.layout.json``."""
    return folder / f"{scene_id}.layout.json"


def _stored_layouts(folder: Path, scene_id: str, key: str) -> dict[int, dict[str, Any]]:
    """The layout readings kept for the clip of ``key`` (frame -> reading), none when the record
    is missing, of another clip or of another reader."""
    record = read_record(layout_record_path(folder, scene_id)) or {}
    if record.get("key") != key or record.get("reader") != layout_digest() or not isinstance(record.get("frames"), dict):
        return {}
    return {int(n): dict(v) for n, v in record["frames"].items()}


def _store_layouts(folder: Path, scene_id: str, key: str, layouts: Mapping[int, Mapping[str, Any]]) -> None:
    frames = {str(n): dict(layouts[n]) for n in sorted(layouts)}
    write_text_atomic(layout_record_path(folder, scene_id),
                      json.dumps({"key": key, "reader": layout_digest(), "frames": frames}, separators=(",", ":")) + "\n")


def make_web_clip(root: Path, folder: Path, scene_id: str, params: Any, *, size: tuple[int, int], fps: int, frames: int,
                  theme: Mapping[str, Any] | None = None, beats: Sequence[Mapping[str, Any]] = (),
                  shape: Mapping[str, Any] | None = None, layout_frames: Iterable[int] = (),
                  music: Mapping[str, Any] | None = None, intermediate: str = "lossless", orbits: Mapping[str, Any] | None = None,
                  draw_mode: str | None = None, end: float | None = None, film: Mapping[str, Any] | None = None,
                  browsers: int = 1, voice: Mapping[str, Any] | None = None, other_folder: Path | None = None) -> Path:
    """``folder/<scene_id>.mkv``: ``frames`` screenshots with alpha (RGBA, FFV1 ``bgra``) of the
    scene's page (``params``: its ``page`` or ``script``, a path in the project folder ``root``,
    its ``data`` and its ``design_width``) at ``fps`` and ``size`` (the frames' pixels: the page's
    window, or with ``design_width`` a window that wide in CSS pixels drawn at ``size``),
    drawn now (one Chromium) unless the clip there was drawn from the same inputs
    (:func:`clip_inputs`) and every file the page loaded then is unchanged. ``theme`` and
    ``beats`` are ``ctx.theme`` and ``ctx.beats``, ``shape`` the video's shape
    (:func:`~vidgen.web.inputs.page_shape`; default: a page filling a frame of ``size``). Writes ``folder/<scene_id>.json`` =
    ``{"key", "inputs", "loaded"}`` beside it (``loaded``: served path -> SHA-256), with the page's
    ``warnings`` when it has any: they are logged again each time the clip is reused. When it draws,
    it also reads the page's text at ``layout_frames`` (after their screenshots) into
    ``<scene_id>.layout.json`` (:func:`web_page_layouts` reads them back). ``music``:
    the scene's music data, ``ctx.music``; ``orbits`` its orbit data, ``ctx.orbits``;
    ``film`` the film's planned times, ``ctx.film``; ``voice`` its lines' levels, ``ctx.voice``.
    ``end``: ``ctx.end``, not in the key because it follows from ``frames``. ``intermediate``: how the frames are kept
    (``compact``: H.264 4:4:4 with a lossless alpha stream, the record then says
    ``"intermediate": "compact"``); it is not in the key: a lossless clip is reused for either,
    a compact one only while ``compact`` is asked for. While it draws, :class:`FrameProgress`
    logs progress lines on ``vidgen.progress``.

    ``browsers``: with ``split: true`` in ``params``, up to that many Chromiums draw the frames at
    the same time (:func:`~vidgen.web.split.part_ranges`), and their clips are joined. The key is
    the same; the record then says how many (``"browsers"``), and that clip is reused only while
    ``split`` is on. A page whose frame before a join differs in the two browsers is an error.

    ``other_folder``: another render's clips of this scene, only read: when ``folder`` has no clip to
    reuse and the clip there is this one (the same key and unchanged files), its path is returned
    and its record is copied to ``folder``.

    ``draw_mode`` ``"depth"``: the scene's depth pass instead, ``folder/<scene_id>.depth.mkv``
    (+ ``.json``), drawn with ``ctx.draw_mode`` (vidgen/three-finish packs the depth into the pixels:
    always lossless, no layout readings); a page that draws no depth frame is an error."""
    entry, data, inputs, key = _clip_key(root, scene_id, params, size=size, fps=fps, frames=frames, theme=theme, beats=beats, shape=shape,
                                         music=music, orbits=orbits, film=film, draw_mode=draw_mode, voice=voice)
    shape = inputs["shape"]
    name = scene_id if draw_mode is None else f"{scene_id}.{draw_mode}"
    if draw_mode is not None:
        intermediate, layout_frames = "lossless", ()
    clip, record = folder / f"{name}.mkv", record_path(folder, name)

    def reusable(found: Path, stored: Mapping[str, Any]) -> bool:
        """Whether the clip ``found``, of the record ``stored``, is the one asked for (its page's warnings are then logged again)."""
        if not (found.is_file() and stored.get("key") == key and clip_serves(stored.get("intermediate"), intermediate)
                and (is_split(params) or "browsers" not in stored)):
            return False
        loaded = stored.get("loaded")
        changed = loaded_changed(root, loaded if isinstance(loaded, dict) else {})
        if changed:
            log.info("%s: %s changed since the web frames were drawn", scene_id, ", ".join(changed))
            return False
        log.info("%s: reusing the web frames (%s)", scene_id, found.name)
        told = stored.get("warnings")
        for message in told if isinstance(told, list) else ():
            log.warning("%s", message)
        return True

    if reusable(clip, read_record(record) or {}):
        return clip
    if other_folder is not None:
        other, stored = other_folder / f"{name}.mkv", read_record(record_path(other_folder, name)) or {}
        if reusable(other, stored):
            clip.unlink(missing_ok=True)   # the record written now is not this old clip's
            write_text_atomic(record, json.dumps(stored, indent=1) + "\n")
            if draw_mode is None:
                _store_layouts(folder, scene_id, key, _stored_layouts(other_folder, scene_id, key))
            return other
    log.info("%s: drawing %d web frames of %s%s", scene_id, frames, entry.posix, "" if draw_mode is None else f" ({draw_mode} pass)")
    record.unlink(missing_ok=True)
    if draw_mode is None:
        layout_record_path(folder, scene_id).unlink(missing_ok=True)
    wanted = {n for n in layout_frames if 0 <= n < frames}
    layouts: dict[int, dict[str, Any]] = {}

    fonts_said = AskedFonts()

    def open_page() -> WebPage:
        return WebPage(root, entry, scene_id=scene_id, size=size, fps=fps, frames=frames,
                       theme=dict(theme) if theme is not None else None, data=data, beats=[dict(b) for b in beats], shape=shape,
                       design_width=inputs.get("design_width"), music=dict(music) if music is not None else None,
                       orbits=dict(orbits) if orbits is not None else None, film=dict(film) if film is not None else None,
                       draw_mode=draw_mode, end=end, voice=dict(voice) if voice is not None else None, asked_fonts=fonts_said)

    def check_depth(page: WebPage) -> None:
        if draw_mode == "depth" and page.depth_frames() == 0:
            raise VidgenError(f"scene '{scene_id}': guide: depth needs the page to draw through vidgen/three-finish "
                              f"(Finish.render(t) in frame(t)); {entry.posix} drew no depth frame")

    parts = part_ranges(frames, browsers) if is_split(params) else [range(frames)]
    part_clips = [part_path(clip, k) for k in range(len(parts))] if len(parts) > 1 else [clip]
    joins = JoinCheck(scene_id)
    pages: dict[int, WebPage] = {}
    shared: list[FrameProgress] = []

    def draw_part(k: int, state: PartsState) -> None:
        """Draw the frames ``parts[k]`` into ``part_clips[k]`` with a browser of its own."""
        part, opened = parts[k], time.monotonic()
        with open_page() as page:
            pages[k] = page
            if k == 0:
                shared.append(FrameProgress(frames, ready_seconds=time.monotonic() - opened, browsers=len(parts)))
            else:
                state.check()
                try:
                    page.frame(part[0] - 1)
                except VidgenError as exc:
                    raise VidgenError(f"{exc} (split: true drew this frame without the frames before it)") from None
                check_depth(page)
                joins.drawn(part[0] - 1, settled_picture(page, part[0] - 1))
            progress = shared[0]
            with FramesClipWriter(part_clips[k], fps, size, page.pixels, alpha=True, intermediate=intermediate) as writer:
                for n in part:
                    state.check()
                    started = time.monotonic()
                    page.advance(n)
                    if n == 0:
                        check_depth(page)
                    hooked = time.monotonic()
                    png = page.screenshot(n)
                    shot = time.monotonic()
                    writer.put(png)   # decoded and encoded while the next frame is drawn
                    if n in wanted:
                        layouts[n] = page.layout(n)
                    progress.drawn(hooked - started, shot - hooked)
                    if n == 0:
                        state.warmed_up()   # its baked maps are kept now, and an error of the page came once
            if k + 1 < len(parts):
                joins.drawn(part[-1], settled_picture(page, part[-1]))

    remove_parts(clip)
    if len(parts) == 1:
        draw_part(0, PartsState())
    else:
        try:
            run_parts(draw_part, len(parts))
            join_frames_clips(clip, fps, part_clips)
        finally:
            remove_parts(clip)
    [progress] = shared
    served = dict(sorted({rel: sha for k in sorted(pages) for rel, sha in pages[k].loaded.items()}.items()))
    warnings = list(dict.fromkeys(message for k in sorted(pages) for message in pages[k].warnings))
    progress.finish()
    kept: dict[str, Any] = {} if intermediate == "lossless" else {"intermediate": intermediate}
    if warnings:
        kept["warnings"] = warnings
    if len(parts) > 1:
        kept["browsers"] = len(parts)
    write_text_atomic(record, json.dumps({"key": key, "inputs": inputs, "loaded": served, **kept}, indent=1) + "\n")
    if draw_mode is None:
        _store_layouts(folder, scene_id, key, layouts)
    return clip


def web_page_layouts(root: Path, folder: Path, scene_id: str, params: Any, *, size: tuple[int, int], fps: int, frames: int,
                     theme: Mapping[str, Any] | None = None, beats: Sequence[Mapping[str, Any]] = (),
                     shape: Mapping[str, Any] | None = None, at: Iterable[int] = (),
                     music: Mapping[str, Any] | None = None, orbits: Mapping[str, Any] | None = None,
                     end: float | None = None, film: Mapping[str, Any] | None = None,
                     voice: Mapping[str, Any] | None = None) -> dict[int, dict[str, Any]]:
    """The page's text at frames ``at`` (frame -> the reading of ``data/web/layout.js``, page
    pixels), for the clip :func:`make_web_clip` makes from the same arguments: the readings kept
    beside the clip, else read now in one Chromium that steps the page frame by frame (no
    screenshots) to the last frame missing (with ``split: true`` straight to each missing frame),
    and kept for next time."""
    entry, data, inputs, key = _clip_key(root, scene_id, params, size=size, fps=fps, frames=frames, theme=theme, beats=beats, shape=shape,
                                         music=music, orbits=orbits, film=film, voice=voice)
    wanted = sorted({min(max(int(n), 0), frames - 1) for n in at})
    layouts = _stored_layouts(folder, scene_id, key)
    missing = [n for n in wanted if n not in layouts]
    if missing:
        steps = missing if is_split(params) else range(missing[-1] + 1)
        log.info("%s: reading the page's text at %d frame(s), stepping %d frames", scene_id, len(missing), len(steps))
        with WebPage(root, entry, scene_id=scene_id, size=size, fps=fps, frames=frames,
                     theme=dict(theme) if theme is not None else None, data=data, beats=[dict(b) for b in beats],
                     shape=inputs["shape"], design_width=inputs.get("design_width"),
                     music=dict(music) if music is not None else None, orbits=dict(orbits) if orbits is not None else None,
                     film=dict(film) if film is not None else None, end=end, voice=dict(voice) if voice is not None else None) as page:
            for n in steps:
                page.advance(n)
                if n in missing:
                    layouts[n] = page.layout(n)
        _store_layouts(folder, scene_id, key, layouts)
    return {n: layouts[n] for n in wanted}


def forget_web_clips(folder: Path, scene_ids: Iterable[str]) -> None:
    """Remove the records of these scenes' clips in ``folder``, so their frames are drawn again
    (``vidgen render --force``)."""
    for scene_id in scene_ids:
        record_path(folder, scene_id).unlink(missing_ok=True)


__all__ = ["CLIP_VERSION", "PROGRESS_SECONDS", "FrameProgress", "clip_inputs", "duration_text", "seconds_text", "forget_web_clips",
           "layout_record_path", "loaded_changed", "make_web_clip", "scene_data", "web_page_layouts"]
