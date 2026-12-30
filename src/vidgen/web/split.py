"""Drawing one ``web`` scene with several browsers (``split: true``), each a run of its frames.

:func:`part_ranges` shares the frames out, :func:`run_parts` runs one thread per browser and
:class:`JoinCheck` compares, at each join, the frame both browsers beside it drew.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from vidgen.errors import VidgenError

#: A browser draws at least this many frames: loading the page costs as much as many frames.
MIN_PART_FRAMES = 40
#: Two browsers may draw one page state a little differently (up to 6 levels in a few pixels at a
#: device scale other than 1). A frame counts as another one when a pixel differs by more than this
#: many levels, or all of them by more than MEAN_LEVELS on average.
PIXEL_LEVELS = 8
MEAN_LEVELS = 0.5


def is_split(params: Any) -> bool:
    """Whether a ``web`` scene's params (a model or a mapping) have ``split: true``."""
    return (params.get("split") if isinstance(params, Mapping) else getattr(params, "split", None)) is True


def part_ranges(frames: int, browsers: int) -> list[range]:
    """The frames each browser draws: up to ``browsers`` runs of about equal length, none
    shorter than :data:`MIN_PART_FRAMES` (one run when there are too few frames)."""
    count = max(1, min(browsers, frames // MIN_PART_FRAMES))
    return [range(frames * k // count, frames * (k + 1) // count) for k in range(count)]


def part_path(clip: Path, k: int) -> Path:
    """Where browser ``k`` keeps its frames until they are joined: ``film.part1.mkv`` beside ``film.mkv``."""
    return clip.with_name(f"{clip.stem}.part{k}{clip.suffix}")


def remove_parts(clip: Path) -> None:
    """Remove the part files of ``clip``, also those a render that was ended has left."""
    start = f"{clip.stem}.part"
    for path in clip.parent.iterdir() if clip.parent.is_dir() else ():
        if path.name.startswith(start) and path.name[len(start):].partition(".")[0].isdigit():
            path.unlink(missing_ok=True)


def is_other_picture(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two RGBA screenshots show different pictures (:data:`PIXEL_LEVELS`,
    :data:`MEAN_LEVELS`). Colours count by their alpha: those of a clear pixel cannot be seen."""
    if a.shape != b.shape:
        return True
    if np.array_equal(a, b):
        return False

    def seen(pixels: np.ndarray) -> np.ndarray:
        alpha = pixels[..., 3:].astype(np.float32)
        return np.concatenate([pixels[..., :3] * (alpha / 255), alpha], axis=-1)

    levels = np.abs(seen(a) - seen(b)).max(axis=-1)
    return bool(levels.max() > PIXEL_LEVELS or levels.mean() > MEAN_LEVELS)


def settled_picture(page: Any, n: int) -> np.ndarray:
    """The pixels of ``page``, a :class:`~vidgen.web.page.WebPage` whose frame ``n`` had a screenshot,
    from another screenshot: in the first one after a step, Chromium's compositor may still have moving
    CSS animations a little beside their place (up to 67 levels at their edges)."""
    return page.pixels(page.screenshot(n))


class JoinCheck:
    """The frame before each join, drawn by the browser that came to it frame by frame and by the
    next one, which went straight to it: :meth:`drawn` refuses the page when they differ."""

    def __init__(self, scene_id: str) -> None:
        self.scene_id = scene_id
        self._lock = threading.Lock()
        self._waiting: dict[int, np.ndarray] = {}

    def drawn(self, n: int, pixels: np.ndarray) -> None:
        """One of the two pictures of frame ``n`` (settled: :func:`settled_picture`)."""
        with self._lock:
            other = self._waiting.pop(n, None)
            if other is None:
                self._waiting[n] = pixels
                return
        if is_other_picture(pixels, other):
            raise VidgenError(f"scene '{self.scene_id}': split: frame {n} differs when drawn without the frames before it, "
                              "so the page keeps state; draw from t alone or remove split")


class PartsStopped(Exception):
    """Another part failed (or the render was interrupted): this one gives up."""


class PartsState:
    """What the threads of :func:`run_parts` share."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._warm = threading.Event()

    def warmed_up(self) -> None:
        """The first part drew its first frame: the others may start."""
        self._warm.set()

    def wait_until_warm(self) -> None:
        """Wait for :meth:`warmed_up`; :class:`PartsStopped` when the parts were stopped."""
        self._warm.wait()
        self.check()

    def stop(self) -> None:
        self._stop.set()
        self._warm.set()

    def check(self) -> None:
        """:class:`PartsStopped` once the parts were stopped (called between two frames)."""
        if self._stop.is_set():
            raise PartsStopped


def run_parts(draw: Callable[[int, PartsState], None], count: int) -> None:
    """``draw(k, state)`` for each part ``k``, each in its own thread (a Playwright belongs to
    one); part 0 starts, the others once it called ``state.warmed_up()``. Returns when all have
    ended. The first failure, or Ctrl+C here, stops the others at their next ``state.check()`` and is raised."""
    state, lock = PartsState(), threading.Lock()
    errors: list[BaseException] = []

    def run(k: int) -> None:
        try:
            if k:
                state.wait_until_warm()
            draw(k, state)
        except PartsStopped:
            pass
        except BaseException as exc:  # noqa: BLE001 - raised by the waiting thread
            with lock:
                errors.append(exc)
            state.stop()

    threads = [threading.Thread(target=run, args=(k,), name=f"vidgen-web-part-{k}", daemon=True) for k in range(count)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            while thread.is_alive():
                thread.join(0.2)   # not one long wait: Ctrl+C would not end it on Windows
    finally:
        state.stop()
        for thread in threads:
            if thread.ident is not None:
                thread.join()
    if errors:
        raise errors[0]


__all__ = ["JoinCheck", "MIN_PART_FRAMES", "PartsState", "PartsStopped", "is_other_picture", "is_split", "part_path", "part_ranges",
           "remove_parts", "run_parts", "settled_picture"]
