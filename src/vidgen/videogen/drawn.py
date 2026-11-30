"""Starting pictures drawn from words alone (``first_frame: drawn``).

A shot's ``first_frame_prompt:`` is drawn by Z-Image-Turbo on the ComfyUI server
(:func:`vidgen.videogen.comfyui.draw_pictures`, the image route of ``vidgen generate subjects``)
at :data:`DRAW_SCALE` times the clip's size and scaled down to it (Lanczos): for a 768x448 clip,
drawn at 1536x896. Each seed is its own picture, ``starts/<shot>/<seed>.png`` (in the project,
so it is synced with ``vidgen remote``), with what it was drawn from in ``starts/<shot>/inputs.json``
(:func:`vidgen.videogen.freshness.record_input`). The shot starts from the picture of its
``first_frame_seed:`` (default :data:`DEFAULT_SEED`); other seeds are drawn to compare. A
picture is drawn again only when its words, seed, model or size changed.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vidgen.config import DRAWN_FIRST_FRAME
from vidgen.errors import VidgenError
from vidgen.project import Project

if TYPE_CHECKING:
    from vidgen.videogen.shots import Shot

#: Where drawn starting pictures are kept, relative to the project.
DRAWN_DIR = Path("starts")
#: The picture is drawn this many times the clip's width and height, then scaled down to the clip's size.
DRAW_SCALE = 2
#: The seed of a drawn picture when the shot gives no ``first_frame_seed:``.
DEFAULT_SEED = 42


def is_drawn(shot: Shot) -> bool:
    """Whether ``shot`` starts from a drawn picture of its own (not a later part, not ``last_of:``)."""
    return shot.spec.first_frame_source == DRAWN_FIRST_FRAME and shot.last_of is None and shot.spec.last_of_shot is None


def drawn_seed(shot: Shot) -> int:
    """The seed of the picture ``shot`` starts from."""
    return DEFAULT_SEED if shot.spec.first_frame_seed is None else shot.spec.first_frame_seed


def drawn_path(project: Project, shot: Shot, seed: int) -> Path:
    """``starts/<shot>/<seed>.png`` (it may not exist yet)."""
    return project.root / DRAWN_DIR / shot.id / f"{seed}.png"


def draw_sizes(shot: Shot) -> tuple[tuple[int, int], tuple[int, int]]:
    """The clip's size and the size the picture is drawn at."""
    from vidgen.videogen.inputs import guide_size

    width, height = guide_size(shot)
    return (width, height), (width * DRAW_SCALE, height * DRAW_SCALE)


def drawn_source(shot: Shot, seed: int) -> dict[str, Any]:
    """What the picture of ``shot`` with ``seed`` is drawn from."""
    from vidgen.videogen.comfyui import DRAW_MODEL

    size, drawn_at = draw_sizes(shot)
    assert shot.spec.first_frame_prompt is not None
    return {"prompt": shot.spec.first_frame_prompt, "seed": seed, "size": list(size), "drawn_at": list(drawn_at), "model": DRAW_MODEL}


def current_drawn(project: Project, shot: Shot, seed: int | None = None) -> Path | None:
    """The picture of ``shot`` with ``seed`` (default its own) when drawn from its current words, else ``None``."""
    from vidgen.videogen.freshness import recorded_matches

    seed = drawn_seed(shot) if seed is None else seed
    path = drawn_path(project, shot, seed)
    return path if recorded_matches(path, drawn_source(shot, seed)) else None


def draw_command(shot: Shot) -> str:
    """The command that draws ``shot``'s starting picture."""
    return f"vidgen generate inputs --shot {shot.id}"


def draw_starting_pictures(project: Project, shots: Sequence[Shot], seeds: Sequence[int] = (), *, out: Callable[[str], None] = print,
                           transport: Any = None) -> list[Path]:
    """Draw the pictures of the drawn shots among ``shots`` that are not current: each shot's own
    seed, or every one of ``seeds``; all in one batch on the ComfyUI server (``transport`` replaces
    it in tests). Returns the pictures drawn."""
    from vidgen.videogen.comfyui import DRAW_MODEL, draw_pictures
    from vidgen.videogen.freshness import record_input

    todo: list[tuple[Shot, int, Path]] = []
    for shot in {s.id: s for s in shots if is_drawn(s)}.values():
        for seed in dict.fromkeys(seeds or [drawn_seed(shot)]):
            path = drawn_path(project, shot, seed)
            shown = path.relative_to(project.root).as_posix()
            if current_drawn(project, shot, seed) is not None:
                out(f"{shot.id}: starting picture {shown} is current (kept, no GPU time)")
            else:
                todo.append((shot, seed, path))
    if not todo:
        return []
    settings = project.config.videogen.comfyui
    if settings is None:
        raise VidgenError(f"shot {todo[0][0].id}: first_frame: drawn is drawn on the ComfyUI server: set videogen.provider: comfyui and videogen.comfyui")
    groups: dict[tuple[tuple[int, int], tuple[int, int]], list[tuple[Shot, int, Path]]] = {}
    for item in todo:
        groups.setdefault(draw_sizes(item[0]), []).append(item)
    server = f"Colab session {settings.colab}" if settings.colab else settings.url
    written = []
    for (size, drawn_at), items in groups.items():
        out(f"drawing {len(items)} starting picture(s) on {server} with {DRAW_MODEL} at {drawn_at[0]}x{drawn_at[1]}, scaled to {size[0]}x{size[1]}")
        usages = draw_pictures(settings, [(path, shot.spec.first_frame_prompt or "", seed) for shot, seed, path in items], width=size[0], height=size[1],
                               drawn_at=drawn_at, poll_timeout=project.config.videogen.poll_timeout, say=out, transport=transport)
        for (shot, seed, path), usage in zip(items, usages):
            record_input(path, drawn_source(shot, seed), usage=dict(usage))
            written.append(path)
            gpu = usage.get("gpu_seconds")
            spent = "GPU time not reported" if gpu is None else f"{gpu:g} s GPU"
            out(f"{shot.id}: starting picture {path.relative_to(project.root).as_posix()} (seed {seed}, {spent})")
    for shot in {item[0].id: item[0] for item in todo}.values():
        if len(seeds) > 1 or (seeds and seeds[0] != drawn_seed(shot)):
            out(f"{shot.id}: look at starts/{shot.id}/*.png, then set first_frame_seed: to the seed to start from (now {drawn_seed(shot)})")
        else:
            out(f"{shot.id}: look at the starting picture before paying for the clip")
    return written


__all__ = ["DEFAULT_SEED", "DRAWN_DIR", "DRAW_SCALE", "current_drawn", "draw_command", "draw_sizes", "draw_starting_pictures", "drawn_path",
           "drawn_seed", "drawn_source", "is_drawn"]
